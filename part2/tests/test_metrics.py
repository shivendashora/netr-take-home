"""The numbers the page and ask-box show must equal ground truth from the mock.

    python -m unittest discover -s tests -t .     (needs a finished crawl: python -m crawler)
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from analytics.metrics import Metrics  # noqa: E402
from evals.oracle import Oracle  # noqa: E402

DB = ROOT / "data" / "quickshelf.db"


@unittest.skipUnless(DB.exists(), "no crawl database yet")
class TestMetricsMatchTruth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m, cls.o = Metrics(DB), Oracle()

    def same(self, ours, truth, label):
        self.assertIsNotNone(ours, label)
        self.assertAlmostEqual(ours, truth, places=9, msg=label)

    def test_shares(self):
        # a spread of filters: everything, one keyword, one city, one store, each kind of slot
        cases = [dict(), dict(keywords=["protein bar"]), dict(city="Pune"), dict(city="Bengaluru"),
                 dict(stores=["S04"]), dict(keywords=["oats"], stores=["S08"])]
        for f in cases:
            for kind in ("all", "organic", "sponsored", "sellable"):
                for period in ("yesterday", "this_week", "last_week"):
                    ours = self.m.share(days=self.m.window(period), kind=kind, **f)["value"]
                    self.same(ours, self.o.share(days=period, kind=kind, **f), "%s %s %s" % (f, kind, period))

    def test_competitor_share(self):
        for brand in ("Brawn", "Nutrova"):
            self.same(self.m.share(brand, self.m.window("yesterday"))["value"],
                      self.o.share(brand, "yesterday"), brand)

    def test_alias_found(self):
        self.assertEqual(self.m.alias, self.o.alias)

    def test_empty_search_is_not_zero(self):
        for kw, city in self.o.empty():
            self.assertIsNone(self.m.share(keywords=[kw], city=city)["value"])

    def test_stock_alert_is_the_real_one(self):
        alerts = self.m.stock_alerts()
        hero = self.o.hero()
        self.assertEqual([a["product_id"] for a in alerts], [hero["product_id"]])
        self.assertEqual(alerts[0]["stores"], hero["stores"])
        self.assertEqual(alerts[0]["since"], hero["since"])

    def test_competitor_push_found(self):
        comp, push = self.m.competitors(), self.o.push()
        self.assertEqual(comp["top_mover"], push["brand"])
        self.assertEqual(sorted({w["keyword"] for w in comp["where"]}), push["keywords"])
        self.assertEqual({w["city"] for w in comp["where"]}, {push["city"]})
        self.assertEqual(min(w["since"] for w in comp["where"]), push["since"])

    def test_losses_show_the_push_and_the_stockout(self):
        push, hero = self.o.push(), self.o.hero()
        losses = self.m.losses()
        # the two biggest losses are the ad push
        for row in losses[:2]:
            self.assertEqual((row["city"], row["keyword"] in push["keywords"]), (push["city"], True))
            self.assertIn(push["brand"], [r.get("brand") for r in row["reasons"] if r["cause"] == "competitor_ads"])
        # every pushed keyword appears with the competitor's ads as a cause
        pushed = {r["keyword"] for r in losses for x in r["reasons"]
                  if x["cause"] == "competitor_ads" and x.get("brand") == push["brand"] and r["city"] == push["city"]}
        self.assertEqual(sorted(pushed), push["keywords"])
        # the out-of-stock stores are blamed on stock (checked before blaming competitors)
        stock_rows = [r for r in losses if any(x["cause"] == "our_stock" and hero["product_id"] in x["products"]
                                               for x in r["reasons"])]
        self.assertTrue(stock_rows)
        for r in stock_rows:
            self.assertTrue(set(r["stores"]) <= set(hero["stores"]))

    def test_gaps_are_reported(self):
        bad = self.o.bad_pages()
        partial = [g for g in self.m.coverage()["gaps"] if g["status"] == "partial"]
        self.assertEqual(len(partial), 1)
        self.assertEqual(partial[0]["days"], [bad["day"]])
        self.assertEqual(partial[0]["stores"], [s for s in bad["stores"] if s in self.m.stores])


if __name__ == "__main__":
    unittest.main()
