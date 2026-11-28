"""The crawl: for each address find its store, then search every keyword page by page."""
import datetime as dt
import json

from ..api import Blocked, Client, resolve_store
from ..config import ADDRESSES, KEYWORDS, RAW, SEARCH
from ..parsing import extract_items, parse
from .storage import save_atomic


def crawl(args):
    """For each address: find its store, then search every keyword page by page."""
    client = Client(min_gap=args.gap)
    day_dir = RAW / args.date
    day_dir.mkdir(parents=True, exist_ok=True)
    try:
        for locality in ADDRESSES:
            loc = resolve_store(client, locality, day_dir)
            print(f"[{locality}] store {loc['store_id']} ({loc['store_name']})", flush=True)
            for kw in KEYWORDS:
                for page in range(args.max_pages):
                    f = day_dir / f"search_{locality}_{kw.replace(' ', '-')}_p{page}.json"

                    # Already saved on an earlier run: skip it (this is how resume works)
                    if f.exists():
                        if not json.loads(f.read_text(encoding="utf-8"))["_meta"]["has_more"]:
                            break
                        continue

                    # Ask Zepto for this page of results
                    body = {"query": kw, "pageNumber": page, "mode": "SHOW_ALL_RESULTS",
                            "userSessionId": client.ids["session_id"]}
                    data = client.call("POST", SEARCH, headers=loc["headers"], json=body)
                    items = extract_items(data)

                    # Save the raw response with a note of what we asked for
                    meta = {"locality": locality, "keyword": kw, "page": page, "store_id": loc["store_id"],
                            "lat": loc["lat"], "lng": loc["lng"], "request": body,
                            "crawled_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                            "n_items": len(items), "total_products": data.get("totalProductCount"),
                            "has_more": bool(items) and not data.get("hasReachedEnd", False)}
                    save_atomic(f, {"_meta": meta, "response": data})
                    print(f"   {kw!r} p{page}: {len(items)} products", flush=True)

                    # No more pages for this keyword
                    if not meta["has_more"]:
                        break
    except Blocked as e:
        print("STOPPED:", e)
    # Always build the CSV from whatever we have so far
    parse(args)
