"""Unit tests for the response checks, including cases this mock never triggers (like wrong store).

    python -m unittest discover -s tests -t .
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from crawler.crawl import validate_search  # noqa: E402


def row(pos, **kw):
    """A fake result row at a given position."""
    r = {"position": pos, "product_id": "P%03d" % pos, "title": "t", "brand": "Peakfuel",
         "price": 80, "mrp": 90, "in_stock": True, "sponsored": pos in (1, 5)}
    r.update(kw)
    return r


def body(store="S01", kw="oats", day="2026-11-05", page=1, total=20, n=None, **over):
    """A fake, valid search response; pass arguments to break one part of it."""
    first = (page - 1) * 8 + 1
    n = max(0, min(8, total - (page - 1) * 8)) if n is None else n
    b = {"store_id": store, "keyword": kw, "day": day, "page": page, "total": total,
         "has_next": page * 8 < total, "results": [row(first + i) for i in range(n)]}
    b.update(over)
    return b


ASK = ("S01", "oats", "2026-11-05")   # what the crawler "asked" for in every test


class TestValidate(unittest.TestCase):
    def check(self, b, page=1):
        return validate_search(b, *ASK, page)[0]

    def test_good_pages(self):
        self.assertEqual(self.check(body()), "ok")
        self.assertEqual(self.check(body(page=3), page=3), "ok")              # last page has only 4 rows

    def test_real_empty_is_ok(self):
        # total=0 is a genuine "no results", not a failure
        self.assertEqual(self.check(body(total=0)), "ok")

    def test_silent_failure(self):
        # 200 with empty results and no `total`
        b = body(n=0)
        del b["total"]
        b["has_next"] = False
        self.assertEqual(self.check(b), "soft_failure")

    def test_empty_results_but_total_says_otherwise(self):
        self.assertEqual(self.check(body(n=0)), "soft_failure")

    def test_wrong_store(self):
        self.assertEqual(self.check(body(store="S03")), "wrong_store")

    def test_echo_mismatch(self):
        # response is about a different keyword, day or page than we asked for
        self.assertEqual(self.check(body(kw="granola")), "mismatch")
        self.assertEqual(self.check(body(day="2026-11-06")), "mismatch")
        self.assertEqual(self.check(body(page=2), page=1), "mismatch")

    def test_inconsistent_page(self):
        self.assertEqual(self.check(body(n=5)), "bad_shape")                   # page cut short
        self.assertEqual(self.check(body(has_next=False)), "bad_shape")       # has_next disagrees with total
        b = body()
        b["results"][2]["position"] = 9                                       # position out of order
        self.assertEqual(self.check(b), "bad_shape")
        b = body()
        b["results"][0]["in_stock"] = "yes"                                   # wrong field type
        self.assertEqual(self.check(b), "bad_shape")

    def test_garbage(self):
        self.assertEqual(self.check([]), "bad_shape")
        self.assertEqual(self.check(body(total=-1)), "bad_shape")
        self.assertEqual(self.check(body(total=True)), "bad_shape")


if __name__ == "__main__":
    unittest.main()
