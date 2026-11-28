"""Import search responses from a browser HAR recording."""
import json
import urllib.parse
from pathlib import Path

from ..config import COORDS, RAW
from ..parsing import extract_items, parse


def nearest_locality(lat, lng):
    """Which of our 3 addresses is closest to this point."""
    return min(COORDS, key=lambda k: (COORDS[k][0] - lat) ** 2 + (COORDS[k][1] - lng) ** 2)


def import_har(args):
    """Load search responses from a browser HAR recording and save them like crawl does."""
    har = json.loads(Path(args.har).read_text(encoding="utf-8"))
    lat = lng = None
    n = 0
    for e in har["log"]["entries"]:
        req, res = e["request"], e["response"]
        url = req["url"]

        # A location call tells us where the following searches were made
        if "/get_page" in url and "latitude=" in url:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            lat, lng = float(q["latitude"][0]), float(q["longitude"][0])

        # Keep only successful search calls
        if not (url.endswith("/api/v3/search") and req["method"] == "POST" and res["status"] == 200):
            continue
        text = res["content"].get("text")
        if not text or lat is None:
            continue
        if res["content"].get("encoding") == "base64":
            import base64
            text = base64.b64decode(text).decode("utf-8")

        # Work out locality, keyword and page, then save in the usual format
        data, body = json.loads(text), json.loads(req["postData"]["text"])
        hdr = {h["name"].lower(): h["value"] for h in req["headers"]}
        loc = nearest_locality(lat, lng)
        kw, page = body["query"].strip().lower(), int(body.get("pageNumber", 0))
        day = e["startedDateTime"][:10]
        items = extract_items(data)
        meta = {"locality": loc, "keyword": kw, "page": page, "store_id": hdr.get("store_id"),
                "lat": lat, "lng": lng, "request": body, "crawled_at": e["startedDateTime"][:19] + "+00:00",
                "n_items": len(items), "has_more": bool(items) and not data.get("hasReachedEnd", False),
                "source": "har:" + Path(args.har).name}
        d = RAW / day
        d.mkdir(parents=True, exist_ok=True)
        (d / f"search_{loc}_{kw.replace(' ', '-')}_p{page}.json").write_text(
            json.dumps({"_meta": meta, "response": data}, ensure_ascii=False), encoding="utf-8")
        n += 1
        print(f"  {day} {loc} {kw!r} p{page}: {len(items)} products (store {meta['store_id']})")
        args.date = day
    print(f"imported {n} search responses")
    if n:
        parse(args)
