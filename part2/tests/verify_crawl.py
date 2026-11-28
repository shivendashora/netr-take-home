#!/usr/bin/env python3
"""Check a finished crawl against the mock's own true answers.

    python tests/verify_crawl.py [--db data/quickshelf.db]

The mock's serp() returns the real result list with no errors added. Every saved page must match it,
every skipped page must really be past the end, and nothing may be left pending or orphaned.
Testing only: the pipeline itself never uses the mock's internals.
"""
import argparse
import importlib.util
import sqlite3
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
PAGE = 8


def load_mock():
    """Import quickshelf_mock.py as a module so we can call serp()."""
    spec = importlib.util.spec_from_file_location("qs_mock", HERE / "quickshelf_mock.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(HERE / "data" / "quickshelf.db"))
    a = ap.parse_args()
    mock = load_mock()
    con = sqlite3.connect(a.db)
    con.row_factory = sqlite3.Row
    problems = []

    # 1. nothing should be left unfinished
    status = Counter(dict(con.execute("SELECT status, COUNT(*) FROM tasks GROUP BY status").fetchall()))
    print("tasks:", dict(status))
    for s in ("pending", "in_progress"):
        if status.get(s):
            problems.append("%d tasks still %s" % (status[s], s))

    # true results per search, cached so each is computed once
    truth_cache = {}

    def truth(store, kw, day):
        k = (store, kw, day)
        if k not in truth_cache:
            truth_cache[k] = mock.serp(store, kw, day)
        return truth_cache[k]

    # 2. every saved page must match the true results exactly
    n_rows = 0
    for p in con.execute("SELECT store_id, keyword, day, page, total, n_results FROM pages"):
        rows = truth(p["store_id"], p["keyword"], p["day"])
        if p["total"] != len(rows):
            problems.append("total mismatch %s/%s/%s p%d: %d vs truth %d" % (
                p["store_id"], p["keyword"], p["day"], p["page"], p["total"], len(rows)))
        want = rows[(p["page"] - 1) * PAGE: p["page"] * PAGE]
        got = con.execute("SELECT position, product_id, brand, price, mrp, in_stock, sponsored FROM results"
                          " WHERE store_id=? AND keyword=? AND day=? AND page=? ORDER BY position",
                          (p["store_id"], p["keyword"], p["day"], p["page"])).fetchall()
        n_rows += len(got)
        got_t = [(g["position"], g["product_id"], g["brand"], g["price"], g["mrp"], bool(g["in_stock"]),
                  bool(g["sponsored"])) for g in got]
        want_t = [(w["position"], w["product_id"], w["brand"], w["price"], w["mrp"], w["in_stock"],
                   w["sponsored"]) for w in want]
        if got_t != want_t:
            problems.append("rows differ %s/%s/%s p%d" % (p["store_id"], p["keyword"], p["day"], p["page"]))

    # 3. pages we skipped as not_needed must really be past the end of the list
    for t in con.execute("SELECT store_id, keyword, day, page FROM tasks WHERE status='not_needed'"):
        if len(truth(t["store_id"], t["keyword"], t["day"])) > (t["page"] - 1) * PAGE:
            problems.append("not_needed but page exists: %s/%s/%s p%d" % tuple(t))

    # 4. tables must agree with each other: no result rows without a page, no 'done' task without one
    orphan = con.execute("SELECT COUNT(*) FROM results r WHERE NOT EXISTS (SELECT 1 FROM pages p WHERE"
                         " p.store_id=r.store_id AND p.keyword=r.keyword AND p.day=r.day AND p.page=r.page)").fetchone()[0]
    if orphan:
        problems.append("%d result rows without a page" % orphan)
    mism = con.execute("SELECT COUNT(*) FROM tasks t WHERE (t.status='done') <> EXISTS (SELECT 1 FROM pages p WHERE"
                       " p.store_id=t.store_id AND p.keyword=t.keyword AND p.day=t.day AND p.page=t.page)").fetchone()[0]
    if mism:
        problems.append("%d tasks whose done-status disagrees with the pages table" % mism)

    # summary of what was checked and what could not be measured
    failed = con.execute("SELECT day, store_id, page, COUNT(*) n, MIN(last_error) e FROM tasks"
                         " WHERE status='failed_permanent' GROUP BY day, store_id, page").fetchall()
    print("pages checked against ground truth: %d (%d rows)" % (
        con.execute("SELECT COUNT(*) FROM pages").fetchone()[0], n_rows))
    print("permanently failed (not measured):")
    for f in failed:
        print("  %s %s p%d x%d  %s" % (f["day"], f["store_id"], f["page"], f["n"], f["e"][:70]))
    att = dict(con.execute("SELECT outcome, COUNT(*) FROM attempts GROUP BY outcome").fetchall())
    runs = con.execute("SELECT run_id, status FROM runs ORDER BY run_id").fetchall()
    print("all attempts:", att)
    print("runs:", [tuple(r) for r in runs])

    if problems:
        print("\nFAIL (%d problems)" % len(problems))
        for p in problems[:30]:
            print("  -", p)
        sys.exit(1)
    print("\nOK: every accepted page matches ground truth; nothing pending, duplicated or orphaned.")


if __name__ == "__main__":
    main()
