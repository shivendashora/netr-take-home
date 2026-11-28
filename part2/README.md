# Part 2: Peakfuel morning brief on QuickShelf

A crawler that survives a misbehaving platform, checks that decide what can be trusted, a one-page morning brief,
and an ask-box that answers questions from the same numbers and shows its working.

## How to run

Python 3.10+. Run every command from this `part2` folder. Only the ask-box needs a package and an API key.
Node is only needed to change the page (`frontend/`); the built page is included.

```bash
python -m venv .venv                            # one-time setup
.venv\Scripts\activate                          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt                 # `anthropic` and `groq`, for the ask-box

python quickshelf_mock.py                       # terminal 1: the platform (http://127.0.0.1:8765)
python -m crawler                               # terminal 2: crawl everything (~11 min), then run the data checks
# ask-box model key: put ONE of these in part2/.env (git-ignored) or the environment
#   ANTHROPIC_API_KEY=...   -> Claude (claude-opus-5-5)
#   GROQ_API_KEY=...        -> Groq (GROQ_MODEL, default llama-3.3-70b-versatile)
python -m webapp                                # open http://127.0.0.1:8010 (API + the React page)
```

**Kill the crawler at any time** (Ctrl+C, closing the window, `kill -9`) and run `python -m crawler` again. It carries
on from where it stopped. `python -m crawler --retry-failed` gives pages that failed for good another try.

Checking that it's right:

```bash
python -m unittest discover -s tests -t .       # validator + every metric vs the mock's ground truth (no API key)
python tests/verify_crawl.py                    # every saved page vs the mock's true results
python -m evals.run_evals                       # ask-box: 14 questions, graded against ground truth (needs the key)
python -m webapp.ask "how did we do on protein bar this week?"   # one question from the terminal
```

## How the code is organised

The data flows through four steps, one folder each:

```
quickshelf_mock.py      the platform (Netr's file, unchanged)
crawler/   step 1  fetch   crawl.py (resumable crawler), db.py (SQLite tables)
quality/   step 2  trust   checks.py (coverage, store aliases, data checks, read-only views)
analytics/ step 3  numbers metrics.py (every number on the page and in the ask-box)
webapp/    step 4  serve   api.py (JSON API), server.py (HTTP + serves the page), ask.py (the ask-box)
frontend/  step 4  show    React + Recharts page (src/components/...), built into frontend/dist
evals/     ask-box eval    oracle.py (ground truth from the mock), build_questions.py, questions.jsonl, run_evals.py
tests/     checks          test_validation.py, test_metrics.py, verify_crawl.py
data/      quickshelf.db   created by the crawler
```

| File | What it does |
|---|---|
| `crawler/crawl.py` | resumable crawl into SQLite (standard library only) |
| `crawler/db.py` | tables: tasks (the to-do list), attempts (every HTTP call), pages (raw JSON), results (parsed rows) |
| `quality/checks.py` | coverage per search, store-alias detection, trust checks, read-only views for the ask-box |
| `analytics/metrics.py` | every number on the page and in the ask-box |
| `webapp/api.py` | JSON API: `/api/meta`, `/api/summary`, `/api/trend`, `/api/losses`, `/api/stock-alerts`, `/api/competitors`, `/api/coverage`, `/api/brief`, `POST /api/ask` |
| `webapp/server.py` | standard-library HTTP server: the API, plus the built React page from `frontend/dist` |
| `frontend/` | the morning page in React with Recharts charts (see `frontend/README.md`) |
| `webapp/ask.py` | the ask-box: Claude plus tools over `analytics/metrics.py` and read-only SQL |
| `evals/` | `oracle.py` (ground truth from the mock), `build_questions.py`, `questions.jsonl`, `run_evals.py` |
| `tests/` | validator unit tests, metrics vs ground truth, crawl vs ground truth |

## What the page says (this dataset)

> First-screen share fell to 26% yesterday (30% last week). Brawn is taking slots on protein bar, energy bar in
> Bengaluru since 11 Nov. Peakfuel Chocolate Protein Bar Small is out of stock at Whitefield & Jayanagar since 11 Nov.

Below that headline:
- **Three share tiles**, each with a 14-day sparkline: organic, sponsored and sellable (in-stock) share.
- **A 14-day trend chart** with keyword / city / store filters and a table view.
- **A "where we lost ground" table** with a cause per row: our stock, competitor ads, competitor organic or our ads.
- **The out-of-stock alert.**
- **Competitor shares.**
- **The ask-box.**
- **What was and wasn't measured.**

All of it is found from the data. Nothing about this mock's stories is written into the pipeline.

## Main choices and why

**Crawler**
- **A shared pacer instead of reacting to 429s.** It requests at 10 per second, below the server's limit of 12, with
  evenly spaced slots. The full crawl got **0** 429s. If one does arrive, every worker pauses for `Retry-After`, and
  429s don't count against a page's retry budget.
- **Retry caps per failure kind, not one global count.**
  - Random 500s and the slow store's timeouts get several tries.
  - A 502 that never clears ends as `failed_permanent` and is shown as *not measured*.
  - A 4xx means our request is wrong, so we stop at once.
- **A 200 isn't trusted until it checks out.** `total` must be present, which catches the silent failures. The
  response must echo the store, keyword, day and page we asked for, which catches wrong-store responses. Row count,
  positions and `has_next` must agree with `total`. Unit tests cover the cases this copy of the mock never triggers.
- **Page 1 first.** Its `total` says which later pages exist, so pages beyond it are marked `not_needed` instead of
  spending rate limit on them. Pages 2–3 are queued the moment their page 1 settles, so there's no barrier where
  workers sit idle.
- **Resumable by construction.** Each page's raw JSON, parsed rows and "done" status are written in one SQLite
  transaction. On start, anything left `in_progress` by a killed run goes back to `pending`. It was tested by
  hard-killing the process mid-crawl and restarting, then verifying every page against ground truth.
- **Standard library only.** Threads and `urllib` are plenty at 10 requests per second, and the evaluators run it with
  nothing to install.

**Storage: SQLite (one file, WAL mode).** It has real transactions, which is what resume relies on, needs no server,
and lets the page read while a crawl writes. The data is kept at three levels:
- every HTTP attempt with its raw body (`attempts`)
- the accepted raw page (`pages`)
- parsed rows (`results`)

So any number can be traced back to the response it came from.

**Checks: decide trust before showing anything.**
- **Coverage per store × keyword × day:**
  - `measured`
  - `partial` (first screen fine, pages 2–3 missing, as with 9 Nov's 502s)
  - `no_results` (a real empty search, like matcha in Pune)
  - `not_measured`
- **Unmeasured data is left out of every average and labelled "not measured", never counted as 0.** An empty search
  has no slots, so it isn't a 0% share either.
- **Store aliases are detected from the data:** two ids with identical first screens on 98% or more of searches.
  S07 matched S03 on 168 of 168 and is counted once.

**Metrics**
- **Headline = first-screen share**, the share of positions 1–8, because that's what shoppers see.
- **Organic and sponsored are always separate**, since rented visibility disappears when the budget does.
- **Sellable share** counts in-stock products only, which separates "we're invisible" from "we're visible but can't sell".
- **Averaging:** slots are pooled across stores and days per keyword (every store counts equally; we have no store
  traffic), then keywords are averaged weighted by monthly searches.
- **I chose plain share over position-weighted for the headline.** It's explainable in 30 seconds.
- **Losses** compare the last 3 days against the week before. Three days rather than one damps day-to-day ranking
  noise. Causes are checked in a fixed order:
  1. our stock, since the background notes say to check stock before blaming competitors
  2. a competitor's ads
  3. organic ranking
- **Stock alerts** need 3 or more days in a row out of stock after being in stock. Single days are normal noise:
  about 8% of rows are out of stock at random.

**The page: React + Recharts, fed by a JSON API.**
- The Python side only serves JSON (`webapp/api.py`), so the numbers have one source and the page is just a view.
- Recharts is the most widely used React charting library: composable, SVG, with tooltips and legends built in.
- `frontend/dist` (the built page) is committed, so `python -m webapp` shows the page without Node.
  To change the page: `cd frontend && npm install && npm run dev`.
- Chart colours come from a palette checked for colour-blind separation in light and dark mode. Lines are
  also labelled by name, and the trend chart has a table view.

**Ask-box**
- **Either Claude or Groq**, whichever key is set. Claude (`claude-opus-5-5`, Messages API) is preferred; Groq
  (`llama-3.3-70b-versatile`, OpenAI-style function calling) is the fallback. Both use the same tools and the same prompt.
- **Claude (`claude-opus-5-5`) on the Messages API with tools.** I didn't use Managed Agents, because the tools read a
  local SQLite file and the evaluators should be able to run it with just a key.
- **Tools call the same `analytics/metrics.py` functions as the page**, plus read-only SQL over curated views (real stores only,
  measured rows only).
- **Every answer shows its tool calls and the data they returned** ("How I got this").
- **Refusal fallback is on** (`fallbacks: "default"`).

**How I know the answers are right: three layers.**
1. **`tests/test_metrics.py`.** `evals/oracle.py` recomputes the numbers straight from the mock's `serp()` (its true
   results), written separately from `analytics/metrics.py`. 72 share combinations match exactly. The alias, the empty search,
   the stock-out (product, stores, start day), the competitor push (brand, city, keywords, start day) and the 9 Nov gaps
   all match the mock's hidden truth.
2. **`tests/verify_crawl.py`.** Every saved page equals the true results, and nothing is pending, orphaned or wrongly
   skipped.
3. **`python -m evals.run_evals`.** 14 brand-manager questions, with expected numbers taken from the oracle rather than our
   database. Each answer is graded by plain code: the numbers must match within ±0.6 points, the key facts must be
   named, and an empty search must not be called "0%". Results and tool calls are saved to `evals/results.json`.

**Eval history** (Groq, `openai/gpt-oss-120b`, 2026-11-28):

| Run | Result | What it showed, and what I changed |
|---|---|---|
| 1 | 9/14 | Two answers were right but written "protein‑bar" with a non-breaking hyphen. **Fix:** the grader now treats hyphen and space variants alike; the facts are still required. Three answers were missing context: no trend or cause, no start date, no "same store" for an alias. **Fix:** prompt rules plus an alias note attached to the question. |
| 2 | 14/14 | |
| 3 | 13/14 | A real bug: the model sent `period=yesterday` plus `end_day`, and the tool treated a lone `end_day` as "everything up to that day". It answered 42.9% for 14 days instead of 100% for yesterday. **Fix:** one date alone now means that single day, and the tool description says so. |

The answers vary from run to run, which is why the eval exists. Run it after any prompt or tool change. The free
Groq tier allows about 4 full runs a day (200k tokens).

I read the mock's source, including its encoded config, to learn the failure modes. The brief says they're in the
code. That knowledge is used **only** in `evals/oracle.py` and the tests, as ground truth. The pipeline detects
everything from data.

## What I left out
- Logins and sharing for the page, multiple brands, email or Slack alerts, and history beyond the 14 days.
- Position-weighted share (a slot-1 listing is worth more than slot 8). It's easy to add as a secondary number.
- Price and discount tracking. The data has `price` and `mrp`, but the brief's questions are about visibility and stock.
- Real daily search volume. Only monthly volumes exist, so every day is weighted the same.
- An LLM judge for the evals. Plain-code grading is stricter and free, at the cost of some brittleness to wording.
- Grouping the losses table across cities, and a statistical significance test on small single-store drops. The page
  flags "no clear cause" rows instead.

## Running this nightly for 40 stores × 150 keywords × 4 times a day

That's 6,000 searches per crawl, about 15,000 requests with pages, and about 60,000 a day.
- **Crawl budget:** at one session's ~10 requests a second, a crawl takes about 25 minutes, which fits 4 a day.
  Real platforms limit per account and per IP, though, so I'd shard stores across a few sessions or egress IPs, each
  with its own pacer. I'd fetch page 1 (the first screen) on every crawl, and pages 2–3 once a day.
- **Queue and workers:** move `tasks` from SQLite to Postgres (or a queue such as SQS) keyed by `crawl_id`. Run
  stateless workers under a scheduler (cron, Airflow, or a k8s CronJob). Resume stays the same idea: idempotent task
  rows, with leases instead of `in_progress`.
- **Storage:** raw JSON compressed in object storage, partitioned by `crawl_id/day/store`. Parsed rows go in a column
  store (ClickHouse, BigQuery, or Parquet with DuckDB). At about 2M rows a day, SQLite would be the bottleneck.
- **Metrics:** precompute the per store × keyword × crawl share table right after each crawl, so the page and
  ask-box read small aggregates. The page would gain an intraday view ("since this morning").
- **Monitoring:** coverage per crawl, rates of 429s, 5xx and silent failures per store, and a page or alert when
  coverage drops below a threshold. The trust banner must never claim more than was measured.
- **Ask-box:** the same tools over the aggregate tables. I'd cache the system prompt (already marked cacheable), cap
  SQL cost with row limits and timeouts, and log every question with its tool calls to grow the eval set.

## Where I disagreed with the AI's code

I built this with Claude Code. These are the places I pushed back or changed what it produced:
- **The timeout retry cap.** It started at 5. The slow store times out on 30% of calls, so 5 in a row happened by
  pure chance and lost 2 pages in testing. I raised it to 10 and recovered them with `--retry-failed`.
- **Async httpx vs threads.** The first design proposed `httpx` async. I chose standard-library threads so the
  crawler has nothing to install.
- **Grouping losses by "who gained organically".** The first version split one Brawn ad push into several rows,
  because the brand gaining organic slots varies randomly by store. Rows are now grouped by cause first, then the
  stores in each group are pooled.
- **Stock causes.** "Out of stock on most recent days" blamed stock for random one-day stock-outs. It now has to be
  out of stock on every day it was seen, 2 or more days.
- **A test that was wrong, not the code.** A generated test said the top 3 losses must all be the ad push. The third
  was a real single-store drop on peanut butter, which has 4× energy bar's searches. I rewrote the test to check what
  actually matters: the push tops the list, every pushed keyword is caught, and the stock-out stores are blamed on stock.
- **The ask-box's date handling.** The first tool version let a lone `end_day` mean "from the start of the data". The
  eval caught a wrong answer that this caused (see eval history above), and a single date now means that one day.
- **Trusting the model to mention aliases.** Prompt rules alone weren't followed: the model quietly answered for S03
  when asked about "Indiranagar 100ft Rd" (S07). The fix is deterministic: a data note is attached to any question
  that names an alias store.
- **A server crash.** The SQLite connection was opened in one thread and used in request threads. It was fixed
  (`check_same_thread=False`, reads only), and the page now shows an error instead of dropping the connection.
- **Part 1, bot protection (for context).** Imitating a browser from Python with my own session cookies was blocked
  by Zepto. I stopped there rather than solve the WAF challenge or reverse-engineer the request signature. The
  crawler runs inside a normal logged-in browser tab instead (see `part1/HALF_PAGE_NOTE.md`).
