# Part 2 — QuickShelf pipeline for Peakfuel (Netr take-home)

Everything needed to work on Part 2 is here, so there is no need to re-read the brief or the mock.
**Keep the "Status" section current** whenever work lands.

Source files (read-only, from Netr) live in `../Netr — Founding Engineer take-home/`:
`quickshelf_mock.py` (server), `QUICKSHELF_API.md`, `BACKGROUND.md`, brief `.docx`.
Run the mock: `python "../Netr — Founding Engineer take-home/quickshelf_mock.py"` → `http://127.0.0.1:8765` (`--port` to change).

---

## 1. What we must deliver (from the brief)

1. **Crawler**: every store × keyword × day × page (1–3). **Resumable**: the evaluators WILL kill it and restart it.
   It must survive 429/Retry-After, 500s, persistent 502s, the slow store (timeouts), silent failures, wrong store, and store aliases.
2. **Storage**: keep the raw responses and explain the choice (SQLite).
3. **Data checks** before anything is shown: trust each slice and say clearly what was and wasn't measured.
   **Not measured is never shown as 0.** Separate real empty results (`total: 0`) from failed requests.
4. **Morning page** (a brand manager reads it in 30s):
   - visibility yesterday and its trend
   - first-screen share (positions 1–8)
   - organic and sponsored shown **separately**
   - averages **weighted by search volume**
   - where Peakfuel lost ground (keywords and stores)
   - why: competitor, ads or stock
   - anything out of stock that shouldn't be
5. **Ask-box**: an AI chat on the page that answers from our data. The key comes from an env var (`ANTHROPIC_API_KEY`).
   Prove the answers are right: tool calls/SQL shown, numbers cited, and an **eval set** of questions with known answers.
6. **README**:
   - how to run
   - main choices and why
   - what was left out
   - how to scale to 40 stores × 150 keywords × 4 crawls/day nightly
   - where we disagreed with the AI's code
7. Save the AI chat logs (they asked for them).

Evaluation: they run the code, kill and restart the crawler, and ask the ask-box their own questions. Deadline is 4 days from 2026-11-27.

## 2. API facts

| Endpoint | Returns | Notes |
|---|---|---|
| `GET /v1/stores` | `{stores:[{store_id,name,city,lat,lng}]}` | uses a rate-limit token |
| `GET /v1/keywords` | `{keywords:[{keyword,monthly_searches}]}` | uses a token |
| `GET /v1/search?store&keyword&day&page` | `{store_id,keyword,day,page,total,has_next,results:[...]}` | 8 per page, pages 1–3 |
| `GET /health` | `{ok, stats:{requests,429,errors}}` | **not** rate limited; evaluators can see our 429 count |

Result row: `position, product_id, title, brand, price, mrp, in_stock, sponsored`.
- Positions count ads and organic together. **Positions 1 and 5 are always sponsored**; everything else is organic.
- Valid response ⇔ `total` present. A real empty result = `{"total":0,"results":[]}`.
- Bad params → 400. Days run `2026-11-01`..`2026-11-14`. **"Yesterday" = 2026-11-14.**
- Brands: Peakfuel (ours), Brawn, Nutrova, Grainly, Cocobloom, FitFolk.
  Each product type has 20 products, so most SERPs have 20 or 24 rows (3 pages). Matcha has 6 (Cocobloom/FitFolk only).
- Not provided: sales, ad spend, unit counts (only an in_stock bool), daily search volume, bulk endpoints.

Keywords (monthly searches): protein bar 92000, peanut butter 71000, oats 64000, muesli 38000, whey protein 33000,
dark chocolate 29000, granola 18000, energy bar 16000, protein cookies 9000, trail mix 7000, protein shake 6500, matcha powder 2400.

Stores:
- **Bengaluru**: S01 Koramangala, S02 HSR Layout, S03 Indiranagar, S04 Whitefield, S05 Jayanagar, S06 Hebbal, S07 "Indiranagar 100ft Rd"
- **Pune**: S08 Kothrud, S09 Viman Nagar, S10 Baner, S11 Hadapsar, S12 Wakad

## 3. How the mock misbehaves (verified from its code and by live calls)

| Behaviour | Detail | Handling |
|---|---|---|
| Rate limit | Token bucket: 12/s, burst 12. 429 + `Retry-After` of a random 1–3s (not the real refill time) | Client-side shared limiter ~10 rps; honour Retry-After on a 429 |
| Random 500 | 3% of requests | Retry with backoff and jitter |
| Persistent 502 | One day, some stores, pages > 1. Fails **every** time | Capped retries, then `not_measured` (reason `http_502`). Page 1 is still fine, so first-screen share for that slice IS measurable |
| Slow store | One store sleeps 8s on 30% of its requests (sleep happens after the token is taken) | 3s timeout + retry; run requests in parallel so the sleep doesn't block others |
| Silent failure | 4%: 200 with `results:[]`, `has_next:false`, **no `total`** | Treat as a failure and retry. Never trust its `has_next` |
| Wrong store | On a "moved" day some stores return another store's data (response `store_id` ≠ requested) | Validate `store_id`, `keyword`, `day`, `page`; retry, then `not_measured` (reason `wrong_store`) |
| Alias | One store ID returns another store's data but **echoes the requested ID**, with identical lat/lng | Detect via identical coords + identical SERPs; collapse it into its canonical store for all aggregates |
| Real empty | Some keyword × city pairs are always `total:0` | `no_results`, which is different from both `not_measured` and a measured 0 share |

### Decoded hidden config (THIS copy only)

Use this only to **verify** detection and build the eval ground truth. **Never hardcode it in the pipeline**:
the evaluators may run a different seed or config.

- `alias {S07→S03}`, `slow S10`
- `bad_day 2026-11-09`, `bad_stores [S01,S02,S04,S05,S06]`
- `empty [[matcha powder, Pune]]`
- `moved null` (wrong-store is switched off here, but the handling must still exist)
- **Story 1, stock**: the hero is Peakfuel's first protein-bar product (P001 "Peakfuel … Protein Bar Small").
  It is OOS at **S04, S05 from 2026-11-11**. Background random OOS is 8% per row per day, so "shouldn't be OOS" means persistent OOS.
- **Story 2, ad push**: **Brawn**, **Bengaluru**, from **2026-11-11**, on **protein bar and energy bar**.
  Brawn takes both ad slots, and the organic ranking moves Peakfuel down and Brawn up.
- The stories **overlap** at S04/S05 × protein bar from 11-11. Attribution must separate stock from competitor;
  the other Bengaluru stores are the clean comparison.

Ground-truth oracle: import the mock and call `serp(store, keyword, day)` (applies the alias, no chaos).
Load it with `importlib`; the mock's internals are `_C`, `PRODUCTS`, `HERO`.

## 4. Crawl budget

- Up to 12 × 12 × 14 × 3 = 6,048 requests. The floor at 12 rps is about 8.4 min; expect **~9–11 min** with the design below.
- Fetch page 1 first, then only the pages implied by `total` (pages beyond `total` are recorded as `not_needed`).

## 5. Design (proposed; items marked ❓ await user confirmation)

- **Stack**: Python 3.10+, `httpx` async, SQLite (WAL), FastAPI for the page and ask-box, Anthropic SDK (Claude) for the ask-box. ❓ stack
- **Crawler**:
  - ~8 concurrent workers behind one shared token bucket (~10 rps)
  - a global pause on 429
  - timeout 3s
  - per-failure-type retry caps with exponential backoff and jitter
- **Resume**:
  - `tasks` table keyed by (store, keyword, day, page) with status `pending | in_progress | done | failed_permanent | not_needed`
  - each page's commit is atomic with its task status
  - on start, `in_progress` resets to `pending`; idempotent upserts
  - Ctrl+C is safe at any point
- **Tables**:
  - `attempts`: every HTTP attempt (status, latency, error, raw body)
  - `pages`: accepted raw JSON
  - `results`: parsed rows
  - `stores`, `keywords`
  - `store_alias`
  - `coverage`: per store × keyword × day: `measured | no_results | partial (page1 only) | not_measured` + reason
- **Metrics**:
  - **Headline**: Peakfuel share of positions 1–8, organic and sponsored separately, mean over measured canonical stores, weighted by `monthly_searches` across keywords. Unmeasured slices are excluded from numerator and denominator.
  - **Trend**: 11-14 vs the prior 7 days.
  - **"Sellable" share**: in-stock slots only. ❓
  - **Plain vs position-weighted** headline: plain share for the headline, weighted as secondary. ❓
- **Attribution of a drop** (store × keyword):
  - lost sponsored slots, and who holds them → ads/competitor
  - lost organic positions + competitor gain → competitor
  - Peakfuel product OOS → stock
- **OOS alert**: a Peakfuel product OOS at a store for ≥2–3 consecutive measured days when it was previously in stock.
- **Ask-box**:
  - Claude tool use with read-only SQL over curated views, plus metric helper tools
  - the UI shows the SQL/tool calls and the cited numbers
  - `evals/questions.jsonl` with expected answers computed from the DB/oracle, and an eval runner script
- ❓ README: disclose that we read and decoded the mock config (brief says the failure modes are "in its code"). Proposed: yes.

## 6. Conventions

- Windows machine; the shell is PowerShell, Git Bash is available. Use forward slashes in Python paths. The folder name has spaces and an em dash; quote it.
- Never show `0` for unmeasured data. Use `None`/NULL → "not measured" in the UI.
- Never hardcode facts from §3's decoded config in pipeline code. Detect everything from data.
- Keep things runnable via the README commands only.

## 7. Files (built)

- `quickshelf_mock.py`: byte-identical copy of Netr's mock. Run it from here.
- `db.py`: SQLite schema + thread-safe wrapper.
  - Tables: `runs, stores, keywords, tasks, attempts, pages, results`
  - `db.tx()` = atomic BEGIN IMMEDIATE/COMMIT
- `crawler.py`: **stdlib only** (urllib + threads, no httpx).
  - Defaults: `--rps 10 --workers 12 --timeout 3`, DB `data/quickshelf.db`
  - Filters: `--stores --keywords --days FROM:TO`, plus `--retry-failed`
  - `Pacer`: evenly spaced shared slots; a 429 pauses ALL workers for Retry-After
  - `validate_search`: checks total present, store/keyword/day/page echo, row count vs total, positions, has_next, row types
  - `RETRY_CAPS` per failure kind; 429s are not counted
  - Page 1 first; pages 2–3 are queued when page 1 settles; pages beyond `total` → `not_needed`
  - Resume: on start, `in_progress` → `pending`. The success path writes the attempt + pages + results + task status in one tx.
- `tests/verify_crawl.py`: compares every accepted page with the mock's `serp()` oracle and checks nothing is pending/orphaned and not_needed is correct.

- `tests/test_validation.py`: unit tests for the validator, incl. wrong_store, which this mock copy never triggers.
  Run with `python -m unittest discover -s tests`.

Crawl results (`data/quickshelf.db`, 18 MB), verified OK by `verify_crawl.py`:
- Totals:
  - done 5602 / failed_permanent 110 / not_needed 336 (of 6048 tasks)
  - 39,496 result rows, all matching ground truth
- Speed: ~10 rps, **0 429s**; the full crawl takes ~11 min
- Failures hit and recovered: 5xx 1288, soft 264, timeout 219
- Permanently failed: exactly 11-09 × S01,S02,S04,S05,S06 × pages 2–3 × 11 keywords (persistent 502).
  Matcha has 6 rows, so its pages 2–3 are not_needed.
- Kill test: hard-killed at 40s (358 done, 12 in_progress), restarted with the same command, finished correctly.
  The killed run is marked `killed`.
- Lesson: timeout cap 5 lost 2 S10 pages to chance, so it was raised to 10. `--retry-failed` recovered them.

## 7b. Layout (restructured 2026-11-27; run everything from part2/ with `python -m ...`)

- Folders:
  - `crawler/`: crawl.py + db.py (`python -m crawler`)
  - `quality/`: checks.py (`python -m quality`)
  - `analytics/`: metrics.py
  - `webapp/`: server.py, page.py, ask.py (`python -m webapp [--port]`, `python -m webapp.ask "q"`)
  - `evals/`: oracle.py, build_questions.py, run_evals.py (`python -m evals.run_evals`)
  - `tests/`: `python -m unittest discover -s tests -t .`, plus `python tests/verify_crawl.py`
- The old flat root files are deleted. The §7 file names above refer to these modules.
- venv: `part2/.venv` (has `anthropic` 2.14).
- **Page = React app** (2026-11-27, user's request):
  - `frontend/`: Vite 8 + React 19 + Recharts 3; `src/components/*.jsx`
  - `webapp/page.py` was deleted
  - `webapp/api.py`: JSON endpoints (`GET_ROUTES`); server.py serves the API + `frontend/dist`, with SPA fallback, default port 8010
  - `frontend/dist` is committed (its .gitignore was edited) so no Node is needed to view the page
  - `Metrics.share` is memoised per instance
  - The palette was validated with the dataviz validator (3 and 6 series, light and dark pass; light-mode contrast warn → end labels + table view)
- Port 8000 on this machine is taken by an unrelated uvicorn app, so use `--port 8010`.
- E2E retest (2026-11-27):
  - fresh DB, hard-killed at 45s (414 done), restarted; it resumed from 424
  - final done 5602 / failed 110 / not_needed 336
  - verify_crawl OK, 16 tests OK

## 8. Status

- [x] Read the brief, API, background and mock; decoded config; live-verified 429, 502, 400, empty results and the alias
- [x] ❓ decisions, made 2026-11-27:
  - stdlib server + `anthropic` SDK (no FastAPI or httpx)
  - sellable share = yes (a tile)
  - plain share for the headline
  - Messages API + manual tool loop (not Managed Agents)
  - README discloses the decoded config, which is used only in the oracle and tests
- [x] `db.py`, `crawler.py`; kill/restart tested. The crawler now runs `checks.main()` at the end.
- [x] `checks.py`:
  - tables `store_alias`, `coverage` (measured / partial / no_results / not_measured / not_crawled), `checks`
  - views `v_results`, `v_first_screen`, `v_coverage`
  - alias = identical first screen on ≥98% of searches (finds S07→S03)
- [x] `metrics.py`: everything the page and ask-box show.
  - `share()` pools slots per keyword, then weights by searches
  - `kpis`, `losses` (last 3 days vs last week, grouped by cause; stock checked first), `stock_alerts` (≥3 days in a row)
  - `competitors`, `coverage`, `headline`, `brief`
- [x] `server.py`: stdlib server. `/` page, `/api/brief`, `/api/ask`. It runs checks at startup.
  The page was screenshot-checked with headless Edge.
- [x] `ask.py`:
  - claude-opus-5-5, beta `server-side-fallback-2026-07-01` + `fallbacks="default"`, effort medium, cached system prompt
  - tools: get_visibility / get_morning_brief / get_first_screen / get_coverage / run_sql (read-only, SELECT only)
- [x] `evals/oracle.py` (truth from the mock's serp() + hidden config), `build_questions.py` → `questions.jsonl` (14 Qs),
      `run_evals.py` (code-graded: numbers ±0.6, required mentions, forbidden "0%")
- [x] `tests/test_metrics.py`: metrics == oracle exactly (72 share combos + stories). 16 tests pass.
- [x] `README.md` written
- [x] Ask-box provider (2026-11-28): there's no Anthropic key, so it uses **Groq**.
  - Key + model copied from the user's aivoa project (`~/projects/aivoa-rca/backend/.env`) into the git-ignored `part2/.env`.
  - The old aivoa key had expired; the user supplied a new one. `GROQ_MODEL=openai/gpt-oss-120b`.
  - `webapp/ask.py`: `provider()` picks anthropic if that key is set, else groq. `ask_groq` uses OpenAI-style tools.
  - `with_context()` appends an alias note to the question. `get_visibility`: a single date = that one day.
- [x] Eval on Groq gpt-oss-120b: run 1 9/14 → fixes → 14/14 → 13/14 (found the end_day bug) → fixed.
  - Re-ran `competitor_ads` after the fix: see results.json.
  - The free Groq tier is 200k tokens/day, about 4 full runs. `run_evals` merges `--only` results into results.json
    and records provider errors per question.
- [ ] Save the AI chat logs for submission
