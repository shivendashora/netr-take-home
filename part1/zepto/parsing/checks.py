"""Quick sanity checks on the CSV rows."""
from collections import Counter

from ..config import ADDRESSES, KEYWORDS


def validate(rows):
    """Quick sanity checks printed after every parse."""
    if not rows:
        print("CHECK FAIL: no rows"); return

    # Did every address x keyword get data?
    per = Counter((r["locality"], r["keyword"]) for r in rows)
    missing = [(l, k) for l in ADDRESSES for k in KEYWORDS if (l, k) not in per]
    print(f"cells with data: {len(per)}/{len(ADDRESSES) * len(KEYWORDS)}; missing: {missing or 'none'}")

    # Any empty columns?
    for col in ("product", "brand", "price", "in_stock"):
        blanks = sum(1 for r in rows if r[col] in (None, ""))
        print(f"  blank {col}: {blanks}/{len(rows)}")

    # Which store served each address
    stores = Counter((r["locality"], r["store_id"]) for r in rows)
    print("  store ids:", dict(stores))

    # Do prices look like real rupee prices?
    prices = [r["price"] for r in rows if isinstance(r["price"], (int, float))]
    if prices:
        print(f"  price range Rs {min(prices)} - {max(prices)} (should look like real rupee MRPs)")
    print(f"  sponsored share: {sum(r['sponsored'] == 'yes' for r in rows) / len(rows):.0%}")

    # The same product twice in one search may mean a page was returned twice
    dup = Counter((r["locality"], r["keyword"], r["product"], r["sponsored"], r["price"]) for r in rows)
    dups = {k: n for k, n in dup.items() if n > 1}
    if dups:
        print(f"  WARN {len(dups)} products repeat within one search (pagination may be returning the same page):",
              list(dups)[:5])
    if prices and max(prices) < 5:
        print("  WARN prices look already-divided; set PRICE_DIVISOR = 1")
