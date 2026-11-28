# Part 1: Zepto search crawl (brand: Yoga Bar)

- **CSV:** [`output/zepto_search_2026-11-27.csv`](output/zepto_search_2026-11-27.csv) has 1,782 rows covering
  3 localities × 10 keywords, top 60 results each.
- **Half-page note:** [`HALF_PAGE_NOTE.md`](HALF_PAGE_NOTE.md) covers how I got the data, how I checked it, and what I
  couldn't get.

| File | What it is |
|---|---|
| `browser/zepto_console_crawler.js` | the crawler: sets each delivery location and runs every search by calling Zepto's JSON API directly, from inside a logged-in browser tab |
| `zepto_crawler.py` | the command you run. `import-browser` turns the crawl download into `raw/` and builds the CSV with checks. `parse` rebuilds the CSV from `raw/`. `crawl` is the same crawl in pure Python (blocked by Zepto's WAF today) |
| `zepto/config.py` | what to crawl (addresses, keywords, map points), API endpoints, file locations |
| `zepto/api/` | `client.py`: HTTP client (pacing, retries, stops on bot check). `location.py`: sets the delivery location (lat/lng → store) |
| `zepto/crawling/` | `crawler.py`: the crawl loop with resume. `storage.py`: safe file writes |
| `zepto/importers/` | `browser_dump.py`: loads the console script's download. `har.py`: loads a browser HAR recording |
| `zepto/parsing/` | `parser.py`: raw response → CSV rows. `checks.py`: sanity checks printed after every build |
| `raw/2026-11-27/` | all 60 raw search responses + 3 store lookups (account ids redacted) |
| `samples/` | 3 raw responses, the 3 store lookups, the app's own response used for the spot-check, and the crawl log |

## Setup (once)
From the repo root (`netr-task/`):
```
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```
Only `crawl` needs the installed package (`curl_cffi`); `parse` and `import-browser` use the standard library.

## How to run
1. Open https://www.zepto.com and log in. Open DevTools → **Console**, paste `browser/zepto_console_crawler.js`, and
   press Enter. Then search anything in Zepto's own search box.
   About 3 minutes later the script downloads `zepto_crawl_<timestamp>.json` and `zepto_log_<timestamp>.txt`.
2. Run `python -I zepto_crawler.py import-browser`. It reads from `~/Downloads` and writes
   `raw/<date>/` and `output/zepto_search_<date>.csv`, then prints the checks.

Rebuild the CSV from the saved raw responses only: `python -I zepto_crawler.py parse --date 2026-11-27`.

## Challenges we faced, and what we did

**1. Finding the right endpoints**
- The old Zepto domain and API host no longer worked: the host didn't resolve, and the site had moved to `zepto.com`.
- Endpoints remembered from older versions of the app were out of date.
- *What we did:* recorded the live web app in DevTools and took the real endpoints from there:
  `get_page` for the location and `v3/search` for results, both on `bff-gateway.zepto.com`.

**2. Access from a standalone script was refused**
- Zepto's bot protection (AWS WAF) refused requests that came from our Python script instead of a real browser.
  This happened even when the request matched what the browser sent.
- A session copied from my browser into the script didn't work there either.
- *What we did:* stopped after about 8 test requests, so the account and IP weren't flagged.
  We decided **not** to try to get around the bot protection.
- The crawler now runs inside a normal logged-in browser tab instead. Our code still makes every API call directly,
  with no clicking or reading of the page.
- *Trade-off:* someone has to start the run, so it can't yet run unattended every night.
  The pure-Python `crawl` command is kept, ready for sanctioned access (brand-portal data, a partnership or a licensed feed).

**3. Keeping it "our code, not by hand"**
- We first imported a browser network recording (a HAR file). We dropped it, because the searches in it were done by hand.
- The final data comes only from the script's own API calls.

**4. Setting the delivery location**
- Zepto picks the store from a map point (lat/lng), not from the address text, and no address-lookup call appeared in the traffic.
- *What we did:* Koramangala uses the point the app itself sent. Whitefield and Yelahanka use approximate area
  centres, picked by hand.

**5. Reading the response correctly**
- Results are mixed in with brand banner ads, cross-sell carousels and filters. Only the `SEARCHED_PRODUCTS` widgets
  are search results; the rest are excluded.
- The same product can appear twice, once as an ad and once organically. We kept both, because both take up a slot.
- Prices arrive in paise and are divided by 100.
- Some products ship from backup stores, so each locality has 3–4 store ids (92–96% of cards come from the main store).

**6. Data we couldn't get**
- *Out of stock:* search seems to hide out-of-stock products, so every card is in stock and a stock-out shows up as absence.
- *Units available:* looks like a per-order limit, not real inventory.

**7. Privacy**
- Raw responses contained my account and session ids, and we redacted them.
- Cookies, copied headers and the browser recording were deleted, and they're excluded from git.
