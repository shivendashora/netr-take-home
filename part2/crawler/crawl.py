#!/usr/bin/env python3
"""Resumable crawler for the QuickShelf mock.

    python -m crawler                       # crawl everything into data/quickshelf.db
    python -m crawler --stores S01,S10 --days 2026-11-08:2026-11-10   # a slice
    python -m crawler --retry-failed        # give permanently failed pages another go

Kill it any time and run the same command again: it carries on where it stopped.
Standard library only (Python 3.10+).

How each kind of misbehaviour is handled:
  429 rate limit    -> we pace ourselves below the limit; on a 429 all workers wait for Retry-After
  500 / 502         -> retry with backoff; a 502 that never clears is marked "not measured", not 0
  slow store        -> 3 s timeout + retry; other workers keep going meanwhile
  silent failure    -> a 200 without `total` is treated as a failure and retried
  wrong store       -> the response must echo the store/keyword/day/page we asked for
  inconsistent page -> row count, positions and has_next must agree with `total`
  store aliases     -> can't be seen per request; detected later from the data
"""
import argparse
import json
import random
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path

from crawler.db import DB

PAGE_SIZE = 8
MAX_PAGES = 3
DEFAULT_DAYS = ("2026-11-01", "2026-11-14")   # the 14 days the API serves

# How many times each kind of failure may hit one page before we give up on it.
# 429s aren't counted: they mean "come back later", not "broken".
RETRY_CAPS = {
    "timeout": 10,       # the slow store times out often, so allow more tries
    "conn_error": 6,
    "http_5xx": 5,       # random 500s are rare; 5 in a row means it's really down
    "soft_failure": 6,
    "wrong_store": 3,    # same answer every time, so don't keep hammering
    "mismatch": 3,
    "bad_shape": 3,
    "bad_json": 3,
}
MAX_FAILURES_PER_TASK = 12     # overall cap per page, all failure kinds together
MAX_429_PER_TASK = 60          # after this many 429s, leave the page for the next run
PERMANENT_NOW = {"http_4xx"}   # our request is wrong; retrying won't help


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# ----------------------------------------------------------------------------- rate limiting

class Pacer:
    """Gives every worker an evenly spaced time slot, so we never burst over the limit.
    pause() holds everyone back after a 429."""

    def __init__(self, rps):
        self.interval = 1.0 / rps
        self.next_slot = 0.0
        self.pause_until = 0.0
        self.lock = threading.Lock()

    def acquire(self, stop):
        """Wait for our slot. Returns False if the crawler is stopping."""
        while True:
            with self.lock:
                now = time.monotonic()
                slot = max(now, self.next_slot, self.pause_until)
                self.next_slot = slot + self.interval
            delay = slot - time.monotonic()
            if delay > 0 and stop.wait(delay):
                return False
            # another worker may have hit a 429 while we waited
            with self.lock:
                if time.monotonic() >= self.pause_until:
                    return not stop.is_set()

    def pause(self, seconds):
        """Push all future slots past the Retry-After window."""
        with self.lock:
            until = time.monotonic() + seconds
            self.pause_until = max(self.pause_until, until)
            self.next_slot = max(self.next_slot, until)


# ----------------------------------------------------------------------------- HTTP

class Response:
    """What came back from one HTTP call (or the error, if nothing did)."""
    __slots__ = ("status", "body", "retry_after", "latency_ms", "error")

    def __init__(self, status=None, body=None, retry_after=None, latency_ms=None, error=None):
        self.status, self.body, self.retry_after = status, body, retry_after
        self.latency_ms, self.error = latency_ms, error


def http_get(base_url, path, params, timeout):
    """One GET request. Never raises: errors come back inside the Response."""
    url = base_url.rstrip("/") + path + ("?" + urllib.parse.urlencode(params) if params else "")
    t0 = time.monotonic()
    ms = lambda: int((time.monotonic() - t0) * 1000)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "peakfuel-crawler/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return Response(r.status, r.read().decode("utf-8", "replace"), None, ms())
    except urllib.error.HTTPError as e:
        # non-200 status: keep the body and any Retry-After header
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = None
        ra = e.headers.get("Retry-After") if e.headers else None
        try:
            ra = float(ra) if ra is not None else None
        except ValueError:
            ra = None
        return Response(e.code, body, ra, ms())
    except urllib.error.URLError as e:
        kind = "timeout" if isinstance(e.reason, (socket.timeout, TimeoutError)) else "conn_error"
        return Response(None, None, None, ms(), (kind, str(e.reason)))
    except (socket.timeout, TimeoutError) as e:
        return Response(None, None, None, ms(), ("timeout", str(e) or "read timed out"))
    except (ConnectionError, HTTPException, OSError) as e:
        return Response(None, None, None, ms(), ("conn_error", repr(e)))


def classify_http(resp):
    """Label a response: ok, rate_limited, http_5xx, http_4xx, timeout... Returns (outcome, detail, json)."""
    if resp.error:
        return resp.error[0], resp.error[1], None
    if resp.status == 429:
        return "rate_limited", "retry_after=%s" % resp.retry_after, None
    if resp.status >= 500:
        return "http_5xx", "HTTP %d" % resp.status, None
    if resp.status != 200:
        return "http_4xx", "HTTP %d %s" % (resp.status, (resp.body or "")[:200]), None
    try:
        return "ok", None, json.loads(resp.body)
    except (ValueError, TypeError) as e:
        return "bad_json", str(e)[:200], None


# ----------------------------------------------------------------------------- validation

# Expected type of each field in a result row.
ROW_TYPES = {"position": int, "product_id": str, "title": str, "brand": str,
             "price": (int, float), "mrp": (int, float), "in_stock": bool, "sponsored": bool}


def validate_search(data, store, keyword, day, page):
    """Accept a 200 only if it answers what we asked and is self-consistent. Returns (outcome, detail)."""
    if not isinstance(data, dict):
        return "bad_shape", "body is not an object"
    results = data.get("results")
    if not isinstance(results, list):
        return "bad_shape", "results missing or not a list"
    # silent failure: a real response always has `total`
    if "total" not in data:
        return "soft_failure", "200 without `total` (%d results, has_next=%r)" % (len(results), data.get("has_next"))
    total = data["total"]
    if not isinstance(total, int) or isinstance(total, bool) or total < 0:
        return "bad_shape", "bad total %r" % (total,)
    # is this the store / keyword / day / page we asked for?
    if data.get("store_id") != store:
        return "wrong_store", "asked %s, got %s" % (store, data.get("store_id"))
    if data.get("keyword") != keyword or data.get("day") != day or data.get("page") != page:
        return "mismatch", "asked %s/%s/p%d, got %s/%s/p%s" % (
            keyword, day, page, data.get("keyword"), data.get("day"), data.get("page"))
    # does the number of rows match what `total` says this page should hold?
    expected_n = max(0, min(PAGE_SIZE, total - (page - 1) * PAGE_SIZE))
    if len(results) != expected_n:
        kind = "soft_failure" if not results else "bad_shape"
        return kind, "total=%d implies %d rows on page %d, got %d" % (total, expected_n, page, len(results))
    if data.get("has_next") is not (page * PAGE_SIZE < total):
        return "bad_shape", "has_next=%r inconsistent with total=%d" % (data.get("has_next"), total)
    # every row has the right fields and runs on from the previous page's positions
    first = (page - 1) * PAGE_SIZE + 1
    for i, row in enumerate(results):
        if not isinstance(row, dict):
            return "bad_shape", "row %d not an object" % i
        for k, t in ROW_TYPES.items():
            v = row.get(k)
            if not isinstance(v, t) or (t is int and isinstance(v, bool)):
                return "bad_shape", "row %d field %s=%r" % (i, k, v)
        if row["position"] != first + i:
            return "bad_shape", "row %d position %d, expected %d" % (i, row["position"], first + i)
    return "ok", None


# ----------------------------------------------------------------------------- crawler

class Crawler:
    def __init__(self, args):
        self.a = args
        Path(args.db).parent.mkdir(parents=True, exist_ok=True)
        self.db = DB(args.db)
        self.pacer = Pacer(args.rps)
        self.stop = threading.Event()   # set on Ctrl+C so every worker winds down
        self.stats = Counter()          # count of each outcome this run
        self.stats_lock = threading.Lock()
        self.run_id = None

    # -- bookkeeping -------------------------------------------------------------------------

    def bump(self, key):
        """Add one to an outcome counter."""
        with self.stats_lock:
            self.stats[key] += 1

    def log_attempt(self, c, endpoint, key, started, resp, outcome, detail, keep_body=True):
        """Record one HTTP call in the attempts table."""
        store, kw, day, page = key if key else (None, None, None, None)
        cur = c.execute(
            "INSERT INTO attempts(run_id, endpoint, store_id, keyword, day, page, started_at, latency_ms,"
            " http_status, outcome, detail, retry_after, body) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (self.run_id, endpoint, store, kw, day, page, started, resp.latency_ms, resp.status,
             outcome, detail, resp.retry_after, resp.body if keep_body else None))
        return cur.lastrowid

    def set_task(self, c, key, status, last_error=None, count_attempt=True):
        """Update a page's status in the to-do list."""
        c.execute("UPDATE tasks SET status=?, last_error=?, attempts=attempts+?, updated_at=?"
                  " WHERE store_id=? AND keyword=? AND day=? AND page=?",
                  (status, last_error, 1 if count_attempt else 0, now_iso(), *key))

    # -- metadata ----------------------------------------------------------------------------

    def fetch_meta(self, path, endpoint, list_key, required):
        """Fetch the store or keyword list, retrying a few times. Returns the list, or None."""
        for _ in range(20):
            if not self.pacer.acquire(self.stop):
                return None
            started = now_iso()
            resp = http_get(self.a.base_url, path, None, self.a.timeout)
            outcome, detail, data = classify_http(resp)
            if outcome == "ok":
                # make sure every item has the fields we need
                items = data.get(list_key) if isinstance(data, dict) else None
                if not isinstance(items, list) or not items or not all(
                        isinstance(i, dict) and all(k in i for k in required) for i in items):
                    outcome, detail = "bad_shape", "missing %s fields" % list_key
            with self.db.tx() as c:
                self.log_attempt(c, endpoint, None, started, resp, outcome, detail)
            self.bump(outcome)
            if outcome == "ok":
                return items
            if outcome == "rate_limited":
                self.pacer.pause(resp.retry_after or 1.0)
            elif outcome == "http_4xx":
                return None
            else:
                self.stop.wait(random.uniform(0.5, 2.0))
        return None

    def load_meta(self):
        """Save the store and keyword lists, then read them back from the DB."""
        stores = self.fetch_meta("/v1/stores", "stores", "stores", ("store_id", "name", "city", "lat", "lng"))
        keywords = self.fetch_meta("/v1/keywords", "keywords", "keywords", ("keyword", "monthly_searches"))
        ts = now_iso()
        with self.db.tx() as c:
            for s in stores or []:
                c.execute("INSERT OR REPLACE INTO stores VALUES (?,?,?,?,?,?)",
                          (s["store_id"], s["name"], s["city"], s["lat"], s["lng"], ts))
            for k in keywords or []:
                c.execute("INSERT OR REPLACE INTO keywords VALUES (?,?,?)",
                          (k["keyword"], k["monthly_searches"], ts))
        # reading back from the DB means an earlier run's lists still work if the server is down now
        store_ids = [r[0] for r in self.db.query("SELECT store_id FROM stores ORDER BY store_id")]
        kws = [r[0] for r in self.db.query("SELECT keyword FROM keywords ORDER BY monthly_searches DESC")]
        if not store_ids or not kws:
            sys.exit("Could not get the store/keyword lists from %s (is the mock running?)" % self.a.base_url)
        return store_ids, kws

    # -- one page ----------------------------------------------------------------------------

    def run_task(self, key):
        """Fetch one page until it's saved, given up on, or the crawler stops.
        Returns 'done', 'failed_permanent' or 'pending'."""
        store, kw, day, page = key
        with self.db.tx() as c:
            self.set_task(c, key, "in_progress", count_attempt=False)
        fails, n429, total_fails, last = Counter(), 0, 0, None
        params = {"store": store, "keyword": kw, "day": day, "page": page}
        while not self.stop.is_set():
            if not self.pacer.acquire(self.stop):
                break
            started = now_iso()
            resp = http_get(self.a.base_url, "/v1/search", params, self.a.timeout)
            outcome, detail, data = classify_http(resp)
            if outcome == "ok":
                outcome, detail = validate_search(data, store, kw, day, page)
            self.bump(outcome)

            # success: save the attempt, raw page, parsed rows and "done" in one go
            if outcome == "ok":
                with self.db.tx() as c:
                    aid = self.log_attempt(c, "search", key, started, resp, "ok", None, keep_body=False)
                    c.execute("INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?,?,?,?,?,?)",
                              (store, kw, day, page, data["total"], int(data["has_next"]),
                               len(data["results"]), aid, started, resp.body))
                    c.execute("DELETE FROM results WHERE store_id=? AND keyword=? AND day=? AND page=?", key)
                    c.executemany(
                        "INSERT OR REPLACE INTO results VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        [(store, kw, day, r["position"], page, r["product_id"], r["title"], r["brand"],
                          r["price"], r["mrp"], int(r["in_stock"]), int(r["sponsored"])) for r in data["results"]])
                    self.set_task(c, key, "done")
                return "done"

            # failure: log it and keep the page in progress
            with self.db.tx() as c:
                self.log_attempt(c, "search", key, started, resp, outcome, detail)
                if outcome != "rate_limited":
                    self.set_task(c, key, "in_progress", "%s: %s" % (outcome, detail))

            # rate limited: everyone waits, and it doesn't count as a failure
            if outcome == "rate_limited":
                n429 += 1
                self.pacer.pause(resp.retry_after if resp.retry_after is not None else 1.0)
                if n429 >= MAX_429_PER_TASK:
                    break                       # leave it for the next run, it isn't broken
                continue

            # give up once this kind of failure has hit its cap
            last = "%s: %s" % (outcome, detail)
            fails[outcome] += 1
            total_fails += 1
            if (outcome in PERMANENT_NOW or fails[outcome] >= RETRY_CAPS.get(outcome, 3)
                    or total_fails >= MAX_FAILURES_PER_TASK):
                summary = ", ".join("%s x%d" % kv for kv in fails.most_common())
                with self.db.tx() as c:
                    self.set_task(c, key, "failed_permanent", "%s (last: %s)" % (summary, last),
                                  count_attempt=False)
                return "failed_permanent"
            # otherwise wait a little longer each time, with jitter, and try again
            backoff = min(8.0, 0.4 * 2 ** (total_fails - 1)) * random.uniform(0.5, 1.5)
            if self.stop.wait(backoff):
                break

        with self.db.tx() as c:      # stopped or deferred: put it back on the to-do list
            self.set_task(c, key, "pending", last, count_attempt=False)
        return "pending"

    # -- orchestration -----------------------------------------------------------------------

    def seed_tasks(self, stores, keywords, days):
        """Add every page to the to-do list (existing rows are kept, so restarts are safe)."""
        with self.db.tx() as c:
            c.executemany("INSERT OR IGNORE INTO tasks(store_id, keyword, day, page, updated_at) VALUES (?,?,?,?,?)",
                          [(s, k, d, p, now_iso()) for s in stores for k in keywords for d in days
                           for p in range(1, MAX_PAGES + 1)])
            # pages a killed run was working on go back in the queue
            c.execute("UPDATE tasks SET status='pending' WHERE status='in_progress'")
            if self.a.retry_failed:
                c.execute("UPDATE tasks SET status='pending' WHERE status='failed_permanent'")

    def mark_not_needed(self, search=None):
        """Skip pages that can't exist: once we know a search's `total`, pages past the end are not_needed."""
        extra, params = "", [now_iso()]
        if search:
            extra = " AND store_id=? AND keyword=? AND day=?"
            params += list(search)
        self.db.execute(f"""
            UPDATE tasks SET status='not_needed', updated_at=?
            WHERE status='pending' AND page > 1{extra} AND EXISTS (
                SELECT 1 FROM pages p WHERE p.store_id=tasks.store_id AND p.keyword=tasks.keyword
                  AND p.day=tasks.day AND p.total <= (tasks.page - 1) * {PAGE_SIZE})""", params)

    def follow_ups(self, search):
        """Pages 2-3 of one search that still need fetching, once page 1 is settled."""
        self.mark_not_needed(search)
        return [tuple(r) for r in self.db.query(
            "SELECT store_id, keyword, day, page FROM tasks WHERE status='pending' AND page>1"
            " AND store_id=? AND keyword=? AND day=? ORDER BY page", search)]

    def scope_sql(self, stores, keywords, days, prefix=""):
        """SQL filter limiting queries to this run's stores, keywords and days."""
        q = lambda xs: ",".join("'%s'" % x.replace("'", "''") for x in xs)
        return "{p}store_id IN ({}) AND {p}keyword IN ({}) AND {p}day IN ({})".format(
            q(stores), q(keywords), q(days), p=prefix)

    def status_counts(self, scope):
        """How many pages are in each status."""
        return dict(self.db.query("SELECT status, COUNT(*) FROM tasks WHERE %s GROUP BY status" % scope))

    def progress_loop(self, scope, t0):
        """Print a progress line every few seconds."""
        last_n, last_t = 0, time.monotonic()
        while not self.stop.wait(self.a.progress_every):
            with self.stats_lock:
                n = sum(self.stats.values())
                s = dict(self.stats)
            t = time.monotonic()
            c = self.status_counts(scope)
            print("[%5.0fs] %4.1f req/s | done %d  pending %d  in_progress %d  failed %d  not_needed %d"
                  " | 429 %d  5xx %d  timeout %d  soft %d  wrong_store %d" % (
                      t - t0, (n - last_n) / max(t - last_t, 1e-6), c.get("done", 0), c.get("pending", 0),
                      c.get("in_progress", 0), c.get("failed_permanent", 0), c.get("not_needed", 0),
                      s.get("rate_limited", 0), s.get("http_5xx", 0), s.get("timeout", 0),
                      s.get("soft_failure", 0), s.get("wrong_store", 0)), flush=True)
            last_n, last_t = n, t

    def run(self):
        """Main loop: set up the to-do list, run the workers, report at the end."""
        a = self.a
        # a run still marked 'running' was killed before it could clean up
        self.db.execute("UPDATE runs SET status='killed' WHERE status='running'")
        cur = self.db.execute("INSERT INTO runs(started_at, args) VALUES (?,?)", (now_iso(), json.dumps(vars(a))))
        self.run_id = cur.lastrowid
        t0 = time.monotonic()

        # work out which stores, keywords and days this run covers
        stores, keywords = self.load_meta()
        if a.stores:
            stores = [s for s in stores if s in a.stores.split(",")]
        if a.keywords:
            keywords = [k for k in keywords if k in a.keywords.split(",")]
        d0, d1 = (date.fromisoformat(x) for x in a.days.split(":"))
        days = [(d0 + timedelta(i)).isoformat() for i in range((d1 - d0).days + 1)]
        self.seed_tasks(stores, keywords, days)
        scope = self.scope_sql(stores, keywords, days)
        before = self.status_counts(scope)
        print("run %d: %d stores x %d keywords x %d days | %s | %s" % (
            self.run_id, len(stores), len(keywords), len(days), a.db,
            "resuming: %d pages already done" % before.get("done", 0) if before.get("done") else "fresh start"),
            flush=True)

        threading.Thread(target=self.progress_loop, args=(scope, t0), daemon=True).start()
        pool = ThreadPoolExecutor(max_workers=a.workers)
        interrupted = False
        try:
            # Page 1 of each search goes first, because its `total` says which later pages exist.
            # Pages 2-3 are queued as soon as their page 1 is settled.
            self.mark_not_needed()
            todo = [tuple(r) for r in self.db.query(
                "SELECT t.store_id, t.keyword, t.day, t.page FROM tasks t WHERE t.status='pending' AND %s"
                " AND (t.page = 1 OR (SELECT p1.status FROM tasks p1 WHERE p1.store_id=t.store_id"
                "      AND p1.keyword=t.keyword AND p1.day=t.day AND p1.page=1) IN ('done','failed_permanent'))"
                " ORDER BY t.page, t.day, t.store_id, t.keyword"
                % self.scope_sql(stores, keywords, days, prefix="t."))]
            futures = {pool.submit(self.run_task, k): k for k in todo}
            while futures:     # check every half second so Ctrl+C is handled quickly
                done, _ = wait(futures, timeout=0.5, return_when=FIRST_COMPLETED)
                for f in done:
                    key = futures.pop(f)
                    outcome = f.result()
                    # page 1 finished: queue its pages 2-3
                    if key[3] == 1 and outcome in ("done", "failed_permanent"):
                        for k in self.follow_ups(key[:3]):
                            futures[pool.submit(self.run_task, k)] = k
        except KeyboardInterrupt:
            interrupted = True
            print("\ninterrupted: finishing in-flight requests, nothing done is lost...", flush=True)
        finally:
            # stop the workers and put any unfinished pages back on the to-do list
            self.stop.set()
            pool.shutdown(wait=True, cancel_futures=True)
            self.db.execute("UPDATE tasks SET status='pending' WHERE status='in_progress'")
            self.db.execute("UPDATE runs SET finished_at=?, status=? WHERE run_id=?",
                            (now_iso(), "interrupted" if interrupted else "finished", self.run_id))

        self.report(scope, time.monotonic() - t0, interrupted)
        # decide what can be trusted (coverage, aliases, checks) so the page is up to date
        from quality import checks
        print()
        checks.main(self.a.db)
        return 130 if interrupted else 0

    def report(self, scope, secs, interrupted):
        """Print a summary: page counts, outcomes, and which pages could not be measured."""
        c = self.status_counts(scope)
        print("\n=== run %d %s in %.0fs ===" % (self.run_id, "INTERRUPTED" if interrupted else "finished", secs))
        print("pages: " + "  ".join("%s=%d" % kv for kv in sorted(c.items())))
        print("this run's attempts: " + "  ".join("%s=%d" % kv for kv in self.stats.most_common()))
        failed = self.db.query("SELECT store_id, keyword, day, page, last_error FROM tasks"
                               " WHERE status='failed_permanent' AND %s ORDER BY day, store_id, keyword, page" % scope)
        if failed:
            by = Counter((r["day"], r["store_id"], r["last_error"].split(" ")[0]) for r in failed)
            print("permanently failed pages (reported as NOT MEASURED, never 0): %d" % len(failed))
            for (day, store, kind), n in sorted(by.items()):
                print("  %s %s  %-12s x%d" % (day, store, kind, n))
        if c.get("pending"):
            print("%d pages still pending: run the same command again to continue." % c["pending"])
        try:
            h = http_get(self.a.base_url, "/health", None, self.a.timeout)
            print("server /health:", h.body)
        except Exception:
            pass


def main():
    """Read the command-line options and start the crawl."""
    here = Path(__file__).resolve().parent.parent   # the part2 folder
    ap = argparse.ArgumentParser(prog="python -m crawler", description=__doc__.split("\n")[0])
    ap.add_argument("--base-url", default="http://127.0.0.1:8765")
    ap.add_argument("--db", default=str(here / "data" / "quickshelf.db"))
    ap.add_argument("--days", default="%s:%s" % DEFAULT_DAYS, help="FROM:TO inclusive, ISO dates")
    ap.add_argument("--stores", help="comma-separated store ids (default: all)")
    ap.add_argument("--keywords", help="comma-separated keywords (default: all)")
    ap.add_argument("--rps", type=float, default=10.0, help="client-side request rate (server limit is ~12)")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=3.0, help="per-request timeout, seconds")
    ap.add_argument("--retry-failed", action="store_true", help="re-queue pages that failed permanently")
    ap.add_argument("--progress-every", type=float, default=5.0)
    sys.exit(Crawler(ap.parse_args()).run())


if __name__ == "__main__":
    main()
