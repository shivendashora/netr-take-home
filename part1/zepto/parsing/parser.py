"""Reading Zepto search responses and writing the CSV."""
import csv
import json

from ..config import CSV_COLS, OUT, RAW
from .checks import validate


def extract_items(resp):
    """Pull the product cards out of a search response, in on-screen order.
    Results sit in widgets named SEARCHED_PRODUCTS_*; banners and carousels are skipped."""
    out = []
    for w in resp.get("layout") or []:
        if not str(w.get("widgetName", "")).startswith("SEARCHED_PRODUCTS"):
            continue
        for it in ((((w.get("data") or {}).get("resolver") or {}).get("data") or {}).get("items") or []):
            if isinstance(it, dict) and it.get("productResponse"):
                out.append(it)
    return out


def is_sponsored(pr):
    """True if the card carries Zepto's SPONSORED tag (the 'Ad' badge)."""
    meta = pr.get("meta") or {}
    tags = [t.get("type") for t in meta.get("tags") or [] if isinstance(t, dict)]
    tags += [t.get("tagType") for t in (meta.get("tagsV2") or {}).values() if isinstance(t, dict)]
    return "SPONSORED" in tags


PRICE_DIVISOR = 100  # Zepto sends prices in paise


def paise(v):
    """Convert paise to rupees."""
    return None if v is None else round(float(v) / PRICE_DIVISOR, 2)


def to_row(card, meta, position):
    """Turn one product card into one CSV row. Unknown values stay blank, never 0."""
    pr = card["productResponse"]
    prod = pr.get("product") or {}
    var = pr.get("productVariant") or {}
    name, size = prod.get("name"), var.get("formattedPacksize")
    oos, qty = pr.get("outOfStock"), pr.get("availableQuantity")
    return {
        "locality": meta["locality"], "keyword": meta["keyword"], "position": position,
        "product": f"{name} ({size})" if name and size else name,
        "brand": prod.get("brand"),
        "sponsored": "yes" if is_sponsored(pr) else "no",
        "price": paise(pr.get("discountedSellingPrice") or pr.get("sellingPrice")),  # price the shopper pays
        "in_stock": "" if oos is None else ("no" if oos else "yes"),
        "units_available": "" if qty is None else qty,
        "store_id": pr.get("storeId") or meta["store_id"],
        "crawled_at": meta["crawled_at"],
    }


def parse(args):
    """Rebuild the CSV for one day from the saved raw files."""
    day_dir = RAW / args.date
    # Read pages in order (page 0, 1, ...) so positions count up correctly
    files = sorted(day_dir.glob("search_*.json"), key=lambda f: (f.name.rsplit("_p", 1)[0], int(f.stem.rsplit("_p", 1)[1])))
    rows, pos = [], {}
    for f in files:
        rec = json.loads(f.read_text(encoding="utf-8"))
        meta = rec["_meta"]
        key = (meta["locality"], meta["keyword"])
        # Position keeps counting across pages (page 2 starts at 31)
        for card in extract_items(rec["response"]):
            pos[key] = pos.get(key, 0) + 1
            rows.append(to_row(card, meta, pos[key]))
    OUT.mkdir(exist_ok=True)
    out = OUT / f"zepto_search_{args.date}.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows -> {out}")
    validate(rows)
