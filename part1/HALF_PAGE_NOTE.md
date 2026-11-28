# Part 1: how I got the data, and how I checked it

*The full list of problems I hit, and what I did about each, is in [README.md](README.md#challenges-we-faced-and-what-we-did).*

**Brand: Yoga Bar.** 1,782 rows: 3 Bengaluru localities × 10 keywords, top 60 results each, crawled 2026-11-27.

**Endpoints** (found in DevTools):
- `GET bff-gateway.zepto.com/lms/api/v2/get_page?latitude&longitude` sets the location by returning the serving dark store.
- `POST /user-search-service/api/v3/search` returns 30 cards per page with brand, price, stock, units and a `SPONSORED` tag. Banner ads and carousels are excluded.

**Location pins:** Koramangala uses the point the Zepto app itself sent. Whitefield and Yelahanka use approximate area centres I picked, not geocoded addresses.

**Bot checks and sessions:**
- Plain Python is reset at TLS. A Chrome fingerprint (`curl_cffi`) gets an AWS WAF challenge.
- Reused browser cookies still fail, because the token is bound to its browser and each call is signed.
- I didn't bypass either. The crawler (`browser/zepto_console_crawler.js`) runs in a logged-in tab and makes every API call directly, with no clicking or DOM reading.

**Rate limits and resume:**
- Calls are 1.5–2.5 s apart, with backoff and `Retry-After` on 429/5xx.
- 60 pages, 0 failures.
- Raw pages are saved, and the CSV rebuilds from them.

**Checks:**
- All 30/30 combinations present, no blank fields, prices ₹15–₹1,782.
- **store_id:** 92–96% of cards come from each locality's primary store. The rest ship from 1–3 backup stores, so each locality shows 3–4 ids.
- Page 1→2 repeats are always an ad plus the same SKU organically: 143 cases, 0 organic repeats.
- Against the app's own response for Koramangala × protein bar: 9/10 top positions match, with the same ad slots.

**Decisions and trade-offs:**

| Decision | Rejected alternative, and why | Cost of the choice |
|---|---|---|
| Call Zepto's API, not Selenium | The brief rules out driving a browser, and the page doesn't show store_id, units or a reliable ad flag | Had to reverse-engineer the endpoints and response |
| Don't get around the bot protection | Fragile, and defeats a security control; risky for a business that depends on platform relationships | No standalone Python run today |
| Run the API calls from a logged-in tab | Copying the session into Python didn't work | Someone has to start each run, so it isn't unattended yet |
| Script-only data, no HAR import | The HAR's searches were done by hand | One more tool to maintain (the browser script) |
| Save every raw response, rebuild the CSV from it | Parsing on the fly can't be fixed or audited later | More disk, but re-parsing needs no re-crawl |
| Top 60 results (2 pages) | Deeper pages cost calls for slots shoppers rarely reach | Positions past 60 aren't captured |
| Approximate pins, not geocoding | No address-lookup call appeared in the app's traffic | An exact address could map to a different store |
| Keep ad and organic copies of a product | Removing duplicates would hide that it holds two slots | Product counts need care in analysis |
| Unknown values left blank, never 0 | A 0 looks like a real stock-out | Blanks need handling downstream |

**Not available:**
- Out of stock: search hides OOS items, so stock-outs show up as absence.
- `units` looks like a per-order cap, not inventory.
- Headless daily runs need a sanctioned token source.

**Yoga Bar:**
- Muesli #1 in Whitefield and Yelahanka, mostly paid.
- Protein bar: one organic slot (#8).
- Peanut butter: from #19.
