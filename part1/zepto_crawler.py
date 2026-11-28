#!/usr/bin/env python3
"""Zepto search crawler (Part 1 of the Netr take-home): the command you run.

Calls Zepto's own JSON API directly (no browser automation):
  1. get_page  - turns a delivery location (lat/lng) into the store that serves it
  2. search    - returns the search results for a keyword at that store

Every raw response is saved to raw/<date>/, and the CSV is rebuilt from those files.
The code lives in the zepto/ folder (see zepto/__init__.py for the map).

Usage:
  python zepto_crawler.py crawl            # crawl, then build the CSV
  python zepto_crawler.py parse            # rebuild the CSV from saved files only
  python zepto_crawler.py import-har --har x.har
  python zepto_crawler.py import-browser   # load the file made by browser/zepto_console_crawler.js
"""
import argparse
import datetime as dt
import sys
from pathlib import Path

# Make the zepto/ package importable even with `python -I` (which drops this folder from the path)
sys.path.insert(0, str(Path(__file__).resolve().parent))

from zepto.crawling import crawl                       # noqa: E402
from zepto.importers import import_browser, import_har  # noqa: E402
from zepto.parsing import parse                         # noqa: E402

# Command line: pick a command and run it
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["crawl", "parse", "import-har", "import-browser"])
    ap.add_argument("--files", nargs="*", help="files for import-browser (default: browser_dumps/ and ~/Downloads)")
    ap.add_argument("--har", help="HAR file for import-har")
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--max-pages", type=int, default=2, help="30 products per page")
    ap.add_argument("--gap", type=float, default=1.5, help="min seconds between requests")
    a = ap.parse_args()
    {"crawl": crawl, "parse": parse, "import-har": import_har, "import-browser": import_browser}[a.cmd](a)
