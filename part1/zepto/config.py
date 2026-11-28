"""Settings: what to crawl, where Zepto's API lives, and where files go."""
from pathlib import Path

# Folders and private files (the private ones are git-ignored)
HERE = Path(__file__).resolve().parent.parent   # the part1/ folder
RAW = HERE / "raw"
OUT = HERE / "output"
COOKIE_FILE = HERE / "cookies.txt"     # cookie header copied from your browser
IDS_FILE = HERE / "session_ids.json"   # device/session ids we reuse between runs

# What to crawl: the 3 addresses and 10 keywords from the brief
ADDRESSES = {
    "Koramangala": "Koramangala 5th Block, Bengaluru 560095",
    "Whitefield": "ITPL Main Road, Whitefield, Bengaluru 560066",
    "Yelahanka": "Yelahanka New Town, Bengaluru 560064",
}
KEYWORDS = ["protein bar", "peanut butter", "greek yogurt", "cold coffee", "energy drink",
            "dark chocolate", "muesli", "ice cream", "chips", "paneer"]
# Map point for each address. Zepto picks the store from lat/lng.
COORDS = {"Koramangala": (12.9352156, 77.6199608), "Whitefield": (12.9860, 77.7300),
          "Yelahanka": (13.1005, 77.5960)}
CSV_COLS = ["locality", "keyword", "position", "product", "brand", "sponsored", "price",
            "in_stock", "units_available", "store_id", "crawled_at"]

# Zepto API endpoints (found in the browser's network tab)
API = "https://bff-gateway.zepto.com"
GET_PAGE = API + "/lms/api/v2/get_page"
SEARCH = API + "/user-search-service/api/v3/search"
APP_VERSION = "18.2.11"
