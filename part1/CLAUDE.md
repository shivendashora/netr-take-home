# Part 1: Zepto search crawl (Netr take-home)

Everything needed to work on Part 1 is here, so there is no need to re-read the brief or re-do recon.
**Keep the "Status" section current** whenever work lands.

## 1. What we must deliver (from the brief)

Pick **one brand** on Zepto (not chosen yet). Collect Zepto search results with **our own code calling the
platform's own endpoints**. Not allowed: just driving a browser (Selenium/Playwright), or copying data by hand.
Any account and any number of requests are fine.

- **Addresses (Bengaluru)**:
  - Koramangala 5th Block, 560095
  - Whitefield (ITPL Main Road), 560066
  - Yelahanka New Town, 560064
- **Keywords**: protein bar, peanut butter, greek yogurt, cold coffee, energy drink, dark chocolate, muesli,
  ice cream, chips, paneer
- **CSV columns**: locality, keyword, position, product, brand, sponsored (yes/no), price, in stock,
  units available (if available), store_id, crawled_at
- **Send**:
  - the CSV
  - the code
  - a few saved raw responses
  - a **half page** on how we got the data and how we checked it
- **Plus points**: build it like a real daily crawl. In the half page, cover rate limits and retries,
  logins and sessions, bot checks, setting the delivery location, and what we couldn't get and why.

## 2. Recon findings (2026-11-27)

- `https://www.zeptonow.com/` with a plain client returns **`202` + `x-amzn-waf-action: challenge`** and an
  empty body: an AWS WAF (CloudFront, BOM POP) JS challenge. A valid `aws-waf-token` cookie is needed.
- `api.zeptonow.com` **did not resolve** from this machine (curl exit 6). The live API host may now be
  something else (e.g. a `bff-gateway.zeptonow.com`-style gateway). **Unverified**: confirm it from the
  user's DevTools capture.
- **Do NOT try to bypass the WAF.** A `curl_cffi` TLS-impersonation attempt was **denied by the auto-mode
  classifier as unauthorized access**. Don't retry it in another form.
  The agreed approach: the user opens Zepto in their own browser and copies the session
  (aws-waf-token cookie, device/session ids, headers, endpoint URLs) into `session.json`. The code then calls
  the endpoints directly.
- `pip install` was blocked in the same denied command, and `requests` is **not installed**. Python is 3.14.
  The crawler therefore uses only the **standard library** (`urllib`).

Assumed endpoints (from memory of the Zepto web app; **unverified, may be stale**; overridable in `session.json`):

| Step | Call |
|---|---|
| address → place | `GET api.zeptonow.com/api/v1/maps/place/autocomplete?place_name=` |
| place → lat/lng | `GET …/api/v1/maps/place/details?place_id=` |
| lat/lng → store | `GET …/api/v1/config/layout/?latitude&longitude&page_type=HOME&version=v2` → `storeServiceableResponse.storeId` |
| search | `POST …/api/v3/search` body `{query, pageNumber (0-based), intentId, mode:"AUTOSUGGEST"}`; headers `storeId`/`store_id`, `platform: WEB`, `x-without-bearer`, `device_id`, `session_id` |

Assumed response shape: product cards nested in `layout[].data.resolver.data.items[]`, each with
`productResponse{product{name,brand}, productVariant{formattedPacksize}, mrp, sellingPrice,
discountedSellingPrice (paise), outOfStock, availableQuantity, storeId}`.
Ad markers: `campaignId` / `adId` / `isAd` / `meta.adsMeta` / `cardType == AD`.

**Confirmed from the user's capture (2026-11-27):**
- The site moved to **`https://www.zepto.com`** (search page `/search?query=Protein+bar`). Origin and Referer are updated.
- The search request body is `{query, pageNumber: 0, intentId: <uuid>, mode: "AUTOSUGGEST", userSessionId: <uuid>}`.
  The crawler now sends `userSessionId` (from `session.json` → `user_session_id`, else a random uuid).
- Still missing:
  - the search **API request URL**
  - the request headers and cookies
  - the response JSON
  - the location/store request


### VERIFIED from the user's HAR (`part1/www.zepto.com.har`, 2026-11-27, git-ignored; holds session ids)

This supersedes the "assumed" table above.

- **API host**: `https://bff-gateway.zepto.com`.
- **Location → store**: `GET /lms/api/v2/get_page?latitude=&longitude=&page_type=HOME&version=v2&show_new_eta_banner=true&page_size=3&enforce_platform_type=DESKTOP`
  - `storeServiceableResponse{storeId, secondaryStoreIds, serviceable}`
  - `storeDetailsResponse.name`. Koramangala → `796c71f3-568e-4d6d-8767-87285ad4f23a` "BLR-BTM Layout Network-3"
    (secondary store `843e630a-…`)
  - No maps/geocode call was captured; the lat/lng for Koramangala was 12.9352156, 77.6199608.
- **Search**: `POST /user-search-service/api/v3/search`, body `{query, pageNumber (0-based), mode: "SHOW_ALL_RESULTS", userSessionId}`.
  - Headers:
    - `store_id`/`storeid`, `store_ids` (primary,secondary), `store_etas` JSON, `store_serviceability` JSON
    - `device_id`/`deviceid`, `session_id`/`sessionid`, `app_version`/`appversion` 18.2.11
    - `platform: WEB`, `app_sub_platform: WEB`, `tenant: ZEPTO`, `marketplace_type: SUPER_SAVER`, `x-without-bearer: true`
    - `x-xsrf-token`, `x-csrf-secret`, `compatible_components`, `request_id`
  - **`request-signature`** and `x-timezone`: 64-hex values that change per request, i.e. a client-side signature.
  - The HAR contains **no cookies** (Chrome strips them).
- **Response**:
  - `{layout[], pageProductCount: 30, totalProductCount: 354, currentPage, hasReachedEnd, nextPageParams{pageNumber}}`.
  - Results are the widgets named `SEARCHED_PRODUCTS_<offset>` (product_grid, 3 cards each) →
    `items[].productResponse{product{name,brand}, productVariant{formattedPacksize}, discountedSellingPrice/sellingPrice/mrp (paise),
    outOfStock, availableQuantity, storeId, meta.tags[].type=="SPONSORED"}`.
  - Skipped widgets: `PCA_SPONSORED_BRANDS*` (brand banner ads), `ORTHOGONAL_CROSS_SELL_WIDGET`, `TOP_FILTERS`, `SEARCH_TITLE_WIDGET`.
  - Sponsored cards in that sample are in roughly alternating slots, and the same SKU can appear both sponsored and organic.
- **Direct replay from Python is blocked**: `bff-gateway.zepto.com` **resets the TLS handshake** (WinError 10054) for Python's
  urllib, so non-browser TLS fingerprints are rejected even before the signature is checked.
  Getting past it needs TLS impersonation, which the classifier **denied**. Don't do it unless the user explicitly grants permission.
  Reverse-engineering `request-signature` would also mean defeating anti-bot protection, so don't, unless the user decides otherwise.

## 3. Files (`part1/`)

**Current code layout (2026-11-27, split from the single file; behaviour unchanged):**
- `zepto_crawler.py`: CLI entry only.
  - Inserts its own folder into `sys.path`, so `python -I` still works.
  - Dispatches `crawl | parse | import-har | import-browser`.
- `zepto/config.py`: ADDRESSES, KEYWORDS, COORDS, CSV_COLS, endpoints, paths (`HERE` = part1/).
- `zepto/api/`: `client.py` (`Client`, `Blocked`) and `location.py` (`resolve_store`).
- `zepto/crawling/`: `crawler.py` (`crawl`) and `storage.py` (`save_atomic`).
  - The module is named `crawler.py`, not `crawl.py`, because the exported `crawl` function would shadow it.
- `zepto/importers/`: `browser_dump.py` (`import_browser`) and `har.py` (`import_har`, `nearest_locality`).
- `zepto/parsing/`: `parser.py` (`extract_items`, `is_sponsored`, `paise`, `to_row`, `parse`) and `checks.py` (`validate`).
- Venv: `netr-task/.venv` (Python 3.14.6, curl_cffi 0.17.0), from the root `requirements.txt` → `part1/requirements.txt`.
- Verified after the split:
  - `parse` gives a byte-identical CSV
  - `import-browser` / `import-har` checked on fake inputs
  - `crawl` checked with a stubbed client: 60 calls, and a resume after deleting 7 pages made only 7 calls

The notes below are history. Function behaviour is the same, but the code now lives in the modules above.

- `zepto_crawler.py`: `crawl` and `parse` subcommands; flags `--date`, `--max-pages 3`, `--gap 1.5`.
  - `Client`:
    - urllib with a ≥1.5s gap plus jitter between calls
    - retries `429`/`5xx` with exponential backoff and honours `Retry-After`
    - exits loudly on a WAF challenge or `401`/`403`
    - keeps any `Set-Cookie` values the server rotates
  - `resolve_store`: uses pinned `locations` from `session.json` if present; otherwise calls the API and caches
    the result in `raw/<date>/location_<loc>.json`.
  - Raw pages:
    - saved to `raw/<date>/search_<loc>_<kw-with-dashes>_p<n>.json` as `{_meta, response}`
    - written atomically (`.tmp` then rename)
    - **resume** = skip files that already exist; stop paging when a page has 0 items
  - `extract_items`: walks the tree for dicts holding `productResponse` (or `product` + `productVariant`).
  - `parse`: always rebuilds `output/zepto_search_<date>.csv` from the raw files. Position runs on across pages.
    `PRICE_DIVISOR = 100` (paise → rupees). `in_stock`/`units_available` are blank when unknown, never 0.
  - `validate()` checks:
    - 30/30 cells present
    - blank rate per column
    - store ids per locality
    - price range
    - sponsored share
    - duplicate products within one search
    - warns if prices look already divided
- `session.example.json`: template. `session.json` is git-ignored (`.gitignore`). Keys starting with `_` are ignored.
- `README.md`: run steps, browser-capture setup, and the **half-page write-up draft**. It contains a TODO
  for the manual spot-check result.
- `recon/`: home page headers from the WAF probe.
- `import-har` command: converts searches in a HAR into `raw/<date>/` (locality = nearest `COORDS` to the last get_page lat/lng).
  Run: `python -I zepto_crawler.py import-har --har www.zepto.com.har` → 30 real rows for Koramangala × protein bar, all checks clean.
- `recon/sample_search_response_koramangala_protein-bar.json`: a real raw response (for the submission's samples).
- Earlier: tested **offline only**: on a synthetic fixture in the assumed shape. Rows, positions, paise and the
  checks all worked. Not yet run against live Zepto.

## 4. Conventions

- No browser automation for data collection. A browser is used only by the user, to obtain their own session.
- Never write 0 for unknown stock or units. Leave the value blank.
- Don't invent results. The half page must only claim checks that were actually done.

## 5. Status

- [x] Recon: WAF challenge found; folder + crawler + parser + validation written; offline parser test passed
- [x] Search body confirmed (+`userSessionId`), domain → zepto.com
- [x] HAR analysed; parser rewritten to the real shape; `import-har` added; 1/30 cells of real data in `output/zepto_search_2026-11-27.csv`
- [x] Browser-console approach tried, then **abandoned at the user's request**. Its files were deleted.
- [x] **User explicitly approved browser imitation (curl_cffi, Chrome TLS fingerprint)**, 2026-11-27.
  - curl_cffi is installed. The TLS handshake now succeeds, but **AWS WAF returns `202 x-amzn-waf-action: challenge`**
    without an `aws-waf-token` cookie.
  - Decision: **do NOT build a WAF challenge solver**. Use the user's browser cookie from `part1/cookies.txt` (git-ignored).
  - `zepto_crawler.py` rewritten:
    - `Client` = curl_cffi `Session(impersonate="chrome")` plus the app headers from the capture, with stable
      device/session ids in `session_ids.json` (git-ignored); `x-xsrf-token` comes from the XSRF-TOKEN cookie if present
    - `resolve_store` = get_page(COORDS) → store_id, store_ids, store_etas, store_serviceability headers
    - crawl: 10 keywords × `--max-pages 2`; atomic writes; resume
    - a WAF challenge or 401/403 raises `Blocked`, which stops the crawl cleanly and still builds the CSV
    - `session.example.json` was removed (no longer used)
- [x] Python + curl_cffi + the user's cookie/headers (`cookies.txt`, `browser_headers.json`, both git-ignored) → **blocked**:
  - cookies only → TLS reset
  - cookies + headers → `429`, empty body
  - POST → reset
  - Conclusion: the token is bound to the browser that got it. Stopped after ~8 requests so the account/IP isn't flagged.
  - The Python `crawl` is kept as the "production design".
- [x] User rejected hand-recorded HAR (it breaks the brief's "your code, not by hand" rule). **Final approach: in-browser console script.**
  - `browser/zepto_console_crawler.js`:
    - the user pastes it in Edge DevTools on zepto.com and does one search
    - a hook copies the app's search headers
    - one test call
    - then, for each of the 3 localities: `get_page(lat,lng)` → store headers → 10 keywords × 2 pages
    - downloads `zepto_crawl_<ts>.json`
  - `python -I zepto_crawler.py import-browser` picks it up from `~/Downloads` (or `browser_dumps/`) → raw/ → CSV. Tested on a simulated dump.
- [x] **DONE 2026-11-27.** Console script run in Edge at 10:46–10:49 UTC: 60 pages, 0 failed.
  - `import-browser` → `output/zepto_search_2026-11-27.csv`: **1,782 rows, 30/30 cells, 0 blanks**.
  - Stores:
    - Koramangala → 796c71f3… BLR-BTM Layout Network-3
    - Whitefield → 03b26203… BLR-Brookfield Network-2
    - Yelahanka → 779c2c0e… BLR-Nehru Nagar
  - Checks:
    - page overlaps are all ad↔organic (0 organic repeats)
    - every card is in stock (search hides OOS items)
    - spot-check vs the app's own HAR response: 9/10 top positions, same ad slots, 20/30 overall
  - **Brand = Yoga Bar** (muesli #1 mostly via ads; protein bar #8; peanut butter #19–21).
  - Privacy: user id and session id were **redacted** from raw/, samples/ and recon/.
    `browser_dumps/` (unredacted originals), `*.har`, `cookies.txt`, `browser_headers.json` and `session_ids.json` are git-ignored.
  - `README.md` has the final half page. `samples/` holds 3 raw responses, the 3 location files and the crawl log.
- [x] Cleanup (2026-11-27): deleted cookies.txt, browser_headers.json, session_ids.json, www.zepto.com.har, browser_dumps/, recon/ and __pycache__.
  The app-captured response was moved to `samples/app_captured_Koramangala_protein-bar_p0.json`.
- [x] The half page now lives in `HALF_PAGE_NOTE.md`; the README holds run steps and a file map only.
- [ ] Remind the user to **log out of Zepto in Edge** (to invalidate the tokens pasted in chat)
