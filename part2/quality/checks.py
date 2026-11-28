#!/usr/bin/env python3
"""Data checks: decide what can be trusted before anything is shown.

    python -m quality           # rebuild coverage + aliases, print the trust report (the crawler runs this too)

Builds three tables the page and ask-box read from:
  store_alias  stores that are really another store under a second id (collapsed into one)
  coverage     one row per store x keyword x day: measured / partial / no_results / not_measured
  checks       a list of pass/warn findings shown at the bottom of the page
Nothing here is hardcoded to this mock: aliases, gaps and empty searches are all found from the data.
"""
import math
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent   # the part2 folder
DEFAULT_DB = HERE / "data" / "quickshelf.db"
PAGE_SIZE = 8

SCHEMA = """
CREATE TABLE IF NOT EXISTS store_alias (
    alias_id TEXT PRIMARY KEY, canonical_id TEXT NOT NULL, evidence TEXT
);
CREATE TABLE IF NOT EXISTS coverage (
    store_id TEXT, keyword TEXT, day TEXT,
    status   TEXT NOT NULL,     -- measured | partial | no_results | not_measured | not_crawled
    total    INTEGER,           -- results the platform said exist (NULL if unknown)
    pages_ok INTEGER, pages_needed INTEGER,
    reason   TEXT,              -- why something is missing
    PRIMARY KEY (store_id, keyword, day)
);
CREATE TABLE IF NOT EXISTS checks (
    name TEXT PRIMARY KEY, status TEXT, detail TEXT
);
"""

# Clean, read-only views for the ask-box: real stores only, measured searches only.
VIEWS = """
DROP VIEW IF EXISTS v_results;
CREATE VIEW v_results AS
  SELECT r.store_id, s.name AS store_name, s.city, r.keyword, k.monthly_searches, r.day, r.page, r.position,
         r.position <= 8 AS first_screen, r.product_id, r.title, r.brand, r.price, r.mrp, r.in_stock, r.sponsored
  FROM results r
  JOIN stores s USING (store_id)
  JOIN keywords k USING (keyword)
  JOIN coverage c ON c.store_id = r.store_id AND c.keyword = r.keyword AND c.day = r.day
  WHERE r.store_id NOT IN (SELECT alias_id FROM store_alias) AND c.status IN ('measured', 'partial');
DROP VIEW IF EXISTS v_first_screen;
CREATE VIEW v_first_screen AS SELECT * FROM v_results WHERE first_screen = 1;
DROP VIEW IF EXISTS v_coverage;
CREATE VIEW v_coverage AS
  SELECT c.store_id, s.name AS store_name, s.city, c.keyword, c.day, c.status, c.total, c.reason
  FROM coverage c JOIN stores s USING (store_id);
"""


def find_aliases(con):
    """Two store ids are the same store if their first screens are identical on (nearly) every day
    and keyword we measured. Real neighbouring stores differ in ranking, prices and stock."""
    rows = con.execute("SELECT store_id, keyword, day, group_concat(product_id || ':' || price || ':' || in_stock, ',')"
                       " FROM (SELECT * FROM results WHERE page = 1 ORDER BY position)"
                       " GROUP BY store_id, keyword, day").fetchall()
    serp = defaultdict(dict)                     # store -> {(keyword, day): fingerprint}
    for store, kw, day, fp in rows:
        serp[store][(kw, day)] = fp
    stores = sorted(serp)
    coords = {s: (lat, lng) for s, lat, lng in con.execute("SELECT store_id, lat, lng FROM stores")}
    aliases = {}
    for i, a in enumerate(stores):
        for b in stores[i + 1:]:
            if b in aliases:
                continue
            common = set(serp[a]) & set(serp[b])
            if len(common) < 10:
                continue
            same = sum(serp[a][k] == serp[b][k] for k in common)
            if same / len(common) >= 0.98:
                note = "identical first screen on %d/%d searches" % (same, len(common))
                if coords.get(a) == coords.get(b):
                    note += "; same lat/lng"
                aliases[b] = (a, note)            # keep the lower id as the real store
    return aliases


def build_coverage(con):
    """Turn task statuses into per-search coverage. Page 1 = the first screen (positions 1-8)."""
    tasks = defaultdict(dict)
    for store, kw, day, page, status, err in con.execute(
            "SELECT store_id, keyword, day, page, status, last_error FROM tasks"):
        tasks[(store, kw, day)][page] = (status, err)
    totals = {(s, k, d): t for s, k, d, t in con.execute("SELECT store_id, keyword, day, total FROM pages WHERE page = 1")}
    out = []
    for key, pages in tasks.items():
        p1_status, p1_err = pages.get(1, ("pending", None))
        if p1_status == "done":
            total = totals[key]
            needed = max(1, math.ceil(total / PAGE_SIZE))
            ok = sum(1 for p in range(1, needed + 1) if pages.get(p, ("",))[0] == "done")
            if total == 0:
                out.append((*key, "no_results", 0, 1, 1, "platform returned 0 results"))
            elif ok == needed:
                out.append((*key, "measured", total, ok, needed, None))
            else:
                errs = sorted({(pages[p][1] or "?").split(" ")[0] for p in pages if pages[p][0] == "failed_permanent"})
                out.append((*key, "partial", total, ok, needed,
                            "pages %d-%d not measured (server error: %s); first screen is fine" % (ok + 1, needed, ", ".join(errs))))
        elif p1_status == "failed_permanent":
            out.append((*key, "not_measured", None, 0, None, (p1_err or "?").split(" ")[0]))
        else:
            out.append((*key, "not_crawled", None, 0, None, "crawl has not reached this page yet"))
    return out


def run_checks(con, aliases):
    """Plain-English trust checks, each pass or warn."""
    found = []

    def add(name, ok, detail):
        found.append((name, "pass" if ok else "warn", detail))

    cov = dict(con.execute("SELECT status, COUNT(*) FROM coverage GROUP BY status").fetchall())
    n = sum(cov.values()) or 1
    first_screen = cov.get("measured", 0) + cov.get("partial", 0) + cov.get("no_results", 0)
    add("first_screen_coverage", first_screen == n,
        "%d of %d searches have their first screen measured" % (first_screen, n))
    add("full_depth_coverage", cov.get("partial", 0) == 0,
        "%d searches are missing pages 2-3 (shown as not measured)" % cov.get("partial", 0))
    add("not_crawled", cov.get("not_crawled", 0) == 0,
        "%d searches not crawled yet" % cov.get("not_crawled", 0))
    for alias, (canon, note) in aliases.items():
        add("alias_" + alias, True, "%s is the same store as %s (%s); counted once" % (alias, canon, note))
    empty = con.execute("SELECT c.keyword, s.city, COUNT(*) FROM coverage c JOIN stores s USING(store_id)"
                        " WHERE c.status='no_results' GROUP BY 1, 2").fetchall()
    for kw, city, k in empty:
        add("no_results_%s_%s" % (kw, city), True,
            "'%s' in %s returned no products (%d searches): a real empty result, not a failure" % (kw, city, k))
    # every first screen should have the same layout of ad slots; flag if it varies
    layouts = con.execute("SELECT COUNT(DISTINCT pos) FROM (SELECT store_id, keyword, day,"
                          " group_concat(position) pos FROM results WHERE sponsored=1 AND page=1"
                          " GROUP BY 1,2,3)").fetchone()[0]
    add("ad_slot_layout", layouts <= 1, "ad slots sit in the same positions on every first screen" if layouts <= 1
        else "%d different ad-slot layouts seen" % layouts)
    days = [d for (d,) in con.execute("SELECT DISTINCT day FROM coverage ORDER BY day")]
    add("days_present", len(days) >= 2, "%d days of data (%s to %s)" % (len(days), days[0], days[-1]) if days else "no data")
    return found


def main(db_path=DEFAULT_DB, quiet=False):
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    con.executescript(VIEWS)
    aliases = find_aliases(con)
    cov = build_coverage(con)
    with con:
        con.execute("DELETE FROM store_alias")
        con.executemany("INSERT INTO store_alias VALUES (?,?,?)", [(a, c, n) for a, (c, n) in aliases.items()])
        con.execute("DELETE FROM coverage")
        con.executemany("INSERT INTO coverage VALUES (?,?,?,?,?,?,?,?)", cov)
    found = run_checks(con, aliases)
    with con:
        con.execute("DELETE FROM checks")
        con.executemany("INSERT INTO checks VALUES (?,?,?)", found)
    if not quiet:
        print("Trust report")
        for name, status, detail in found:
            print("  [%s] %s" % (status.upper(), detail))
    con.close()
    return found


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB)
