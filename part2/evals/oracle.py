"""Ground truth straight from the mock, for testing only.

Calls the mock's own serp() (the true result list, no errors) and works out the same numbers our
pipeline reports, written separately from metrics.py so a bug in one shows up as a mismatch.
Also reads the mock's hidden config to know the real stories (which store is an alias, which
product goes out of stock, who runs an ad push). The pipeline itself never does this.
"""
import importlib.util
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
BRAND = "Peakfuel"


def load_mock():
    spec = importlib.util.spec_from_file_location("qs_mock_oracle", HERE / "quickshelf_mock.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Oracle:
    def __init__(self):
        self.mock = load_mock()
        cfg = self.mock._C
        self.cfg = cfg
        self.alias = dict(cfg["alias"])
        self.stores = {s[0]: {"name": s[1], "city": s[2]} for s in self.mock.STORES if s[0] not in self.alias}
        self.all_names = {s[1].lower(): self.alias.get(s[0], s[0]) for s in self.mock.STORES}
        self.weight = dict(self.mock.KEYWORDS)
        self.days = list(self.mock.DAYS)
        self.latest = self.days[-1]
        self._cache = {}

    def first_screen(self, store, kw, day):
        k = (store, kw, day)
        if k not in self._cache:
            self._cache[k] = self.mock.serp(store, kw, day)[:8]
        return self._cache[k]

    def window(self, name):
        L = date.fromisoformat(self.latest)
        back = lambda a, b: [(L - timedelta(days=i)).isoformat() for i in range(a, b, -1)]
        return {"yesterday": [self.latest], "this_week": back(6, -1), "last_week": back(13, 6),
                "last_3_days": back(2, -1)}[name]

    def share(self, brand=BRAND, days=("yesterday",), keywords=None, stores=None, city=None, kind="all"):
        if isinstance(days, str):
            days = self.window(days)
        sids = [s for s in self.stores if (not city or self.stores[s]["city"] == city)
                and (not stores or s in stores)]
        total_w = total = 0.0
        for kw in (keywords or self.weight):
            mine = slots = 0
            for s in sids:
                for d in days:
                    for r in self.first_screen(s, kw, d):
                        if kind == "organic" and r["sponsored"]:
                            continue
                        if kind == "sponsored" and not r["sponsored"]:
                            continue
                        slots += 1
                        if r["brand"] == brand and (kind != "sellable" or r["in_stock"]):
                            mine += 1
            if slots:
                total += self.weight[kw] * mine / slots
                total_w += self.weight[kw]
        return None if not total_w else total / total_w

    def pct(self, *a, **k):
        v = self.share(*a, **k)
        return None if v is None else round(100 * v, 1)

    # the hidden stories, as facts to check against
    def hero(self):
        h = self.mock.HERO
        return {"product_id": h["product_id"], "title": h["title"], "stores": sorted(self.cfg["hero_out"]),
                "store_names": [self.stores[s]["name"] for s in sorted(self.cfg["hero_out"])],
                "since": self.cfg["hero_from"]}

    def push(self):
        return {"brand": self.cfg["push_brand"], "city": self.cfg["push_city"],
                "keywords": sorted(self.cfg["push_kws"]), "since": self.cfg["push_from"]}

    def bad_pages(self):
        return {"day": self.cfg["bad_day"], "stores": sorted(self.cfg["bad_stores"])}

    def empty(self):
        return [tuple(x) for x in self.cfg["empty"]]
