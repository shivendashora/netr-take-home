"""Import the file downloaded by browser/zepto_console_crawler.js."""
import glob
import json
import sys
from pathlib import Path

from ..config import COORDS, HERE, RAW
from ..crawling.storage import save_atomic
from ..parsing import extract_items, parse


def import_browser(args):
    """Load the file downloaded by browser/zepto_console_crawler.js and build the CSV."""
    # Find the downloaded crawl files
    pats = args.files or [str(HERE / "browser_dumps" / "zepto_crawl_*.json"),
                          str(Path.home() / "Downloads" / "zepto_crawl_*.json")]
    files = sorted({f for p in pats for f in glob.glob(p)})
    if not files:
        sys.exit("no zepto_crawl_*.json in part1/browser_dumps/ or ~/Downloads (or pass --files)")

    dates = set()
    for fp in files:
        dump = json.loads(Path(fp).read_text(encoding="utf-8"))
        print(f"{Path(fp).name}: {len(dump['pages'])} pages")

        # Save which store each locality was served by
        for loc, info in dump.get("localities", {}).items():
            print(f"   {loc}: store {info.get('store_id')} {info.get('store_name') or ''} {info.get('error') or ''}")
            day = dump["started_at"][:10]
            if info.get("store_id"):
                (RAW / day).mkdir(parents=True, exist_ok=True)
                (RAW / day / f"location_{loc}.json").write_text(json.dumps({"resolved": info}, indent=1), encoding="utf-8")

        # Save each search page; failed pages are reported, not filled with zeros
        for pg in dump["pages"]:
            if not pg.get("response"):
                print(f"   FAILED {pg['locality']} {pg['keyword']!r} p{pg['page']}: {pg.get('error')} -> not measured")
                continue
            day = pg["crawled_at"][:10]
            dates.add(day)
            items = extract_items(pg["response"])
            lat, lng = COORDS[pg["locality"]]
            meta = {"locality": pg["locality"], "keyword": pg["keyword"], "page": pg["page"],
                    "store_id": pg.get("store_id"), "lat": lat, "lng": lng, "request": pg["request"],
                    "crawled_at": pg["crawled_at"][:19] + "+00:00", "n_items": len(items),
                    "total_products": pg["response"].get("totalProductCount"),
                    "has_more": bool(items) and not pg["response"].get("hasReachedEnd", False),
                    "source": "browser:" + Path(fp).name}
            save_atomic(RAW / day / f"search_{pg['locality']}_{pg['keyword'].replace(' ', '-')}_p{pg['page']}.json",
                        {"_meta": meta, "response": pg["response"]})

    # Build one CSV per crawl day
    for day in sorted(dates):
        args.date = day
        parse(args)
