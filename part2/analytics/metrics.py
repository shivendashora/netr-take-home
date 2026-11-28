"""Every number on the morning page and in the ask-box comes from here.

Main idea: first-screen share = of the slots in positions 1-8, how many Peakfuel holds.
  - organic and sponsored slots are counted separately (ads are rented, organic is earned)
  - per keyword, slots are pooled across stores and days (each store counts equally)
  - keywords are then averaged weighted by monthly searches (big searches matter more)
  - only measured first screens count; anything not measured is left out, never counted as 0
Aliased stores are folded into their real store, and real empty searches have no slots at all.
"""
import sqlite3
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent   # the part2 folder
DEFAULT_DB = HERE / "data" / "quickshelf.db"
OUR_BRAND = "Peakfuel"
FIRST_SCREEN = 8
KINDS = ("all", "organic", "sponsored", "sellable")


def shift(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def nice_day(iso):
    """2026-11-11 -> 11 Nov"""
    return "%d %s" % (date.fromisoformat(iso).day, date.fromisoformat(iso).strftime("%b"))


def pct(x):
    return None if x is None else round(100 * x, 1)


class Metrics:
    def __init__(self, db_path=DEFAULT_DB):
        self.db_path = db_path
        self._share_cache = {}
        con = sqlite3.connect("file:%s?mode=ro" % Path(db_path).as_posix(), uri=True, check_same_thread=False)
        con.row_factory = sqlite3.Row
        self.con = con
        self.alias = {r["alias_id"]: r["canonical_id"] for r in con.execute("SELECT * FROM store_alias")}
        # real stores only (aliases are the same store under a second id)
        self.stores = {r["store_id"]: {"name": r["name"], "city": r["city"]}
                       for r in con.execute("SELECT * FROM stores") if r["store_id"] not in self.alias}
        # every name a store goes by, including alias ids and names -> real store id
        self.names = {}
        for r in con.execute("SELECT store_id, name FROM stores"):
            real = self.alias.get(r["store_id"], r["store_id"])
            self.names[r["store_id"].lower()] = real
            self.names[r["name"].lower()] = real
        self.weight = {r["keyword"]: r["monthly_searches"] for r in con.execute("SELECT * FROM keywords")}
        self.cov = {(r["store_id"], r["keyword"], r["day"]): (r["status"], r["reason"])
                    for r in con.execute("SELECT * FROM coverage") if r["store_id"] in self.stores}
        self.days = sorted({k[2] for k in self.cov})
        self.latest = self.days[-1]
        # rows by search, split into the first screen (page 1) and everything measured
        self.fs, self.rows = defaultdict(list), defaultdict(list)
        for r in con.execute("SELECT store_id, keyword, day, position, page, product_id, title, brand, price, mrp,"
                             " in_stock, sponsored FROM results ORDER BY position"):
            key = (r["store_id"], r["keyword"], r["day"])
            if key not in self.cov:
                continue
            row = dict(r)
            self.rows[key].append(row)
            if r["position"] <= FIRST_SCREEN:
                self.fs[key].append(row)

    # ------------------------------------------------------------------ filters and windows

    def pick_stores(self, stores=None, city=None):
        """Store ids for a filter. Accepts ids, store names or aliases."""
        out = set(self.stores)
        if city:
            out = {s for s in out if self.stores[s]["city"].lower() == city.lower()}
        if stores:
            out &= {self.names[s.lower()] for s in stores if s.lower() in self.names}
        return sorted(out)

    def window(self, name):
        """Named day ranges relative to the latest day ('yesterday')."""
        L = self.latest
        return {
            "yesterday": [L],
            "this_week": [shift(L, -i) for i in range(6, -1, -1)],
            "last_week": [shift(L, -i) for i in range(13, 6, -1)],
            "last_3_days": [shift(L, -i) for i in range(2, -1, -1)],
            "all": list(self.days),
        }[name]

    def days_between(self, start=None, end=None):
        return [d for d in self.days if (not start or d >= start) and (not end or d <= end)]

    # ------------------------------------------------------------------ core share

    @staticmethod
    def slot_counts(rows, brand, kind):
        """(brand's slots, total slots) on one first screen for one kind of slot."""
        if kind == "organic":
            rows = [r for r in rows if not r["sponsored"]]
        elif kind == "sponsored":
            rows = [r for r in rows if r["sponsored"]]
        mine = [r for r in rows if r["brand"] == brand]
        if kind == "sellable":
            mine = [r for r in mine if r["in_stock"]]
        return len(mine), len(rows)

    def share(self, brand=OUR_BRAND, days=None, keywords=None, stores=None, city=None, kind="all"):
        """Search-weighted first-screen share, plus what it was built from (cached: the data never changes
        for one Metrics instance; a new crawl gets a new instance)."""
        key = (brand, tuple(days or ()), tuple(keywords or ()), tuple(stores or ()), city, kind)
        if key not in self._share_cache:
            self._share_cache[key] = self._share(brand, days, keywords, stores, city, kind)
        return self._share_cache[key]

    def _share(self, brand, days, keywords, stores, city, kind):
        days = days or self.window("yesterday")
        store_ids = self.pick_stores(stores, city)
        kws = keywords or list(self.weight)
        per_kw, used, cells, missing, empty = {}, 0, 0, 0, 0
        for kw in kws:
            num = den = 0
            for s in store_ids:
                for d in days:
                    status = self.cov.get((s, kw, d), ("not_crawled",))[0]
                    if status == "no_results":
                        empty += 1
                        continue
                    if status not in ("measured", "partial"):
                        missing += 1
                        continue
                    a, b = self.slot_counts(self.fs[(s, kw, d)], brand, kind)
                    num, den, cells = num + a, den + b, cells + 1
            if den:
                per_kw[kw] = num / den
        if not per_kw:
            value = None
        else:
            w = sum(self.weight[k] for k in per_kw)
            value = sum(self.weight[k] * v for k, v in per_kw.items()) / w
        return {"value": value, "by_keyword": per_kw, "searches_measured": cells,
                "searches_not_measured": missing, "searches_with_no_results": empty,
                "stores": store_ids, "days": days}

    def series(self, brand=OUR_BRAND, kind="all", **filters):
        """Daily share for a sparkline / trend."""
        return [(d, self.share(brand, days=[d], kind=kind, **filters)["value"]) for d in self.days]

    # ------------------------------------------------------------------ headline numbers

    def kpis(self, brand=OUR_BRAND):
        out = {}
        for kind in KINDS:
            y = self.share(brand, self.window("yesterday"), kind=kind)
            lw = self.share(brand, self.window("last_week"), kind=kind)
            tw = self.share(brand, self.window("this_week"), kind=kind)
            out[kind] = {
                "yesterday": y["value"], "last_week": lw["value"], "this_week": tw["value"],
                "change_vs_last_week": None if None in (y["value"], lw["value"]) else y["value"] - lw["value"],
                "series": self.series(brand, kind),
                "searches_measured": y["searches_measured"], "searches_not_measured": y["searches_not_measured"],
            }
        return out

    # ------------------------------------------------------------------ where we lost ground

    def brand_shares(self, stores, kw, days, kind):
        """Every brand's share of one slot kind, pooled over some stores and days."""
        num, den = Counter(), 0
        for s in stores:
            for d in days:
                if self.cov.get((s, kw, d), ("",))[0] not in ("measured", "partial"):
                    continue
                rows = [r for r in self.fs[(s, kw, d)] if (kind == "sponsored") == bool(r["sponsored"])]
                den += len(rows)
                num.update(r["brand"] for r in rows)
        return {b: n / den for b, n in num.items()} if den else {}

    def stocked_out(self, store, kw, days):
        """Our products listed for this search that were out of stock on every day we saw them (2+ days)."""
        seen, oos, titles = Counter(), Counter(), {}
        for d in days:
            for p in {r["product_id"] for r in self.rows.get((store, kw, d), []) if r["brand"] == OUR_BRAND}:
                rows = [r for r in self.rows[(store, kw, d)] if r["product_id"] == p]
                titles[p] = rows[0]["title"]
                seen[p] += 1
                oos[p] += not any(r["in_stock"] for r in rows)
        return {p: titles[p] for p, n in oos.items() if n >= 2 and n == seen[p]}

    def causes(self, stores, kw, base_days, recent_days):
        """Why did our share fall here? Checks stock first, then ads, then organic ranking."""
        reasons = []
        new_oos = {}
        for s in stores:
            base_oos = self.stocked_out(s, kw, base_days)
            new_oos.update({p: t for p, t in self.stocked_out(s, kw, recent_days).items() if p not in base_oos})
        if new_oos:
            reasons.append({"cause": "our_stock", "detail": "out of stock: " + ", ".join(sorted(new_oos.values())),
                            "products": sorted(new_oos)})
        b_sp, r_sp = (self.brand_shares(stores, kw, base_days, "sponsored"),
                      self.brand_shares(stores, kw, recent_days, "sponsored"))
        gains = {b: r_sp.get(b, 0) - b_sp.get(b, 0) for b in set(b_sp) | set(r_sp) if b != OUR_BRAND}
        top_ad = max(gains, key=gains.get) if gains else None
        if top_ad and gains[top_ad] >= 0.4:
            reasons.append({"cause": "competitor_ads", "brand": top_ad,
                            "detail": "%s ad share %d%% → %d%%" % (top_ad, 100 * b_sp.get(top_ad, 0), 100 * r_sp.get(top_ad, 0))})
        elif b_sp.get(OUR_BRAND, 0) - r_sp.get(OUR_BRAND, 0) >= 0.25:
            reasons.append({"cause": "our_ads", "detail": "our ad share %d%% → %d%%" % (
                100 * b_sp.get(OUR_BRAND, 0), 100 * r_sp.get(OUR_BRAND, 0))})
        b_or, r_or = (self.brand_shares(stores, kw, base_days, "organic"),
                      self.brand_shares(stores, kw, recent_days, "organic"))
        if b_or.get(OUR_BRAND, 0) - r_or.get(OUR_BRAND, 0) >= 0.08:
            og = {b: r_or.get(b, 0) - b_or.get(b, 0) for b in set(b_or) | set(r_or) if b != OUR_BRAND}
            top = max(og, key=og.get) if og else None
            if top and og[top] >= 0.05:
                reasons.append({"cause": "competitor_organic", "brand": top,
                                "detail": "%s organic share %d%% → %d%%" % (top, 100 * b_or.get(top, 0), 100 * r_or.get(top, 0))})
            else:
                reasons.append({"cause": "organic_drop", "detail": "our organic share fell with no single winner"})
        return reasons

    def since(self, stores, kw, base_value, drop):
        """First day of the current dip: from then on, every day stayed below the midpoint."""
        mid = base_value - drop / 2
        start = None
        for d in reversed(self.window("this_week")):
            v = self.share(days=[d], keywords=[kw], stores=stores)["value"]
            if v is None:
                continue
            if v <= mid:
                start = d
            else:
                break
        return start

    def losses(self, min_drop=0.12, limit=10):
        """Biggest drops in first-screen share: last 3 days vs the week before, ranked by searches lost.
        Drops with no visible cause are kept only if large, since small ones are mostly day-to-day noise."""
        base_days, recent_days = self.window("last_week"), self.window("last_3_days")
        groups = defaultdict(list)
        for kw in self.weight:
            for s in self.stores:
                f = dict(keywords=[kw], stores=[s])
                b, r = (self.share(days=base_days, **f)["value"], self.share(days=recent_days, **f)["value"])
                bs, rs = (self.share(days=base_days, kind="sellable", **f)["value"],
                          self.share(days=recent_days, kind="sellable", **f)["value"])
                if b is None or r is None or max(b - r, bs - rs) < min_drop:
                    continue
                why = self.causes([s], kw, base_days, recent_days)
                if not why and b - r < 2 * min_drop:
                    continue
                # group by keyword, city, and cause (incl. which brand took the ad slots)
                sig = tuple(sorted((x["cause"], x["brand"] if x["cause"] == "competitor_ads" else "") for x in why))
                groups[(kw, self.stores[s]["city"], sig)].append(s)
        rows, n_stores = [], len(self.stores)
        for (kw, city, _), stores in groups.items():
            f = dict(keywords=[kw], stores=stores)
            before = {k: self.share(days=base_days, kind=k, **f)["value"] for k in KINDS}
            now = {k: self.share(days=recent_days, kind=k, **f)["value"] for k in KINDS}
            drop = max(before["all"] - now["all"], before["sellable"] - now["sellable"])
            rows.append({
                "keyword": kw, "monthly_searches": self.weight[kw], "city": city, "stores": stores,
                "store_names": [self.stores[s]["name"] for s in stores], "before": before, "now": now,
                "since": self.since(stores, kw, before["all"], drop),
                "reasons": self.causes(stores, kw, base_days, recent_days),
                # searches-weighted loss, as a share of all our stores
                "impact": drop * self.weight[kw] * len(stores) / n_stores,
            })
        return sorted(rows, key=lambda r: -r["impact"])[:limit]

    # ------------------------------------------------------------------ stock alerts

    def stock_alerts(self, min_days=3):
        """Our products out of stock at a store for min_days+ days in a row up to yesterday,
        after being in stock there earlier. One-off out-of-stock rows are normal noise."""
        status = defaultdict(dict)        # (store, product) -> {day: in stock that day?}
        titles, keywords = {}, defaultdict(set)
        for (s, kw, d), rows in self.rows.items():
            for r in rows:
                if r["brand"] != OUR_BRAND:
                    continue
                key = (s, r["product_id"])
                titles[r["product_id"]] = r["title"]
                keywords[r["product_id"]].add(kw)
                # in stock if any listing that day says so
                status[key][d] = status[key].get(d, False) or bool(r["in_stock"])
        alerts = []
        for (s, p), by_day in status.items():
            streak, start = 0, None
            for d in reversed(self.days):
                if d not in by_day:
                    continue
                if by_day[d]:
                    break
                streak, start = streak + 1, d
            had_stock = any(v for d, v in by_day.items() if start and d < start)
            if streak >= min_days and had_stock:
                alerts.append({"store": s, "product_id": p, "title": titles[p], "since": start, "days": streak})
        # one alert per product, listing its stores
        by_product = defaultdict(list)
        for a in alerts:
            by_product[a["product_id"]].append(a)
        out = []
        for p, items in by_product.items():
            in_stock_now = [s for (s, pp), by_day in status.items() if pp == p and by_day.get(self.latest)]
            kws = sorted(keywords[p], key=lambda k: -self.weight[k])
            out.append({"product_id": p, "title": items[0]["title"], "stores": sorted(a["store"] for a in items),
                        "store_names": [self.stores[a["store"]]["name"] for a in sorted(items, key=lambda a: a["store"])],
                        "since": min(a["since"] for a in items), "days": max(a["days"] for a in items),
                        "in_stock_elsewhere": len(in_stock_now), "keywords": kws,
                        "monthly_searches": sum(self.weight[k] for k in kws)})
        return sorted(out, key=lambda a: -a["monthly_searches"])

    # ------------------------------------------------------------------ competitors

    def competitors(self):
        """Each brand's first-screen share this week vs last week, and where the biggest mover gained."""
        brands = sorted({r["brand"] for rows in self.fs.values() for r in rows})
        out = []
        for b in brands:
            tw = self.share(b, self.window("this_week"))["value"]
            lw = self.share(b, self.window("last_week"))["value"]
            ads_tw = self.share(b, self.window("this_week"), kind="sponsored")["value"]
            ads_lw = self.share(b, self.window("last_week"), kind="sponsored")["value"]
            out.append({"brand": b, "this_week": tw, "last_week": lw, "change": (tw or 0) - (lw or 0),
                        "ads_this_week": ads_tw, "ads_last_week": ads_lw})
        out.sort(key=lambda r: -(r["this_week"] or 0))
        # where did the biggest gainer gain? (city x keyword, yesterday vs last week)
        mover = max((r for r in out if r["brand"] != OUR_BRAND), key=lambda r: r["change"], default=None)
        where = []
        if mover and mover["change"] > 0.01:
            for city in sorted({v["city"] for v in self.stores.values()}):
                for kw in self.weight:
                    a = self.share(mover["brand"], self.window("last_week"), keywords=[kw], city=city)["value"]
                    z = self.share(mover["brand"], self.window("yesterday"), keywords=[kw], city=city)["value"]
                    if a is not None and z is not None and z - a >= 0.15:
                        where.append({"city": city, "keyword": kw, "before": a, "now": z,
                                      "since": self.first_day_above(mover["brand"], kw, city, (a + z) / 2)})
        return {"brands": out, "top_mover": mover["brand"] if where else None, "where": where}

    def first_day_above(self, brand, kw, city, level):
        start = None
        for d in reversed(self.days):
            v = self.share(brand, days=[d], keywords=[kw], city=city)["value"]
            if v is not None and v >= level:
                start = d
            elif v is not None:
                break
        return start

    # ------------------------------------------------------------------ coverage

    def coverage(self):
        """What was and wasn't measured, grouped so it reads as a short list."""
        cnt = Counter(v[0] for v in self.cov.values())
        groups = defaultdict(lambda: {"days": set(), "stores": set(), "keywords": set(), "searches": 0})
        for (st, kw, d), (status, reason) in self.cov.items():
            if status == "measured":
                continue
            g = groups[(status, reason)]
            g["days"].add(d), g["stores"].add(st), g["keywords"].add(kw)
            g["searches"] += 1
        gaps = [{"status": k[0], "reason": k[1], "searches": g["searches"], "days": sorted(g["days"]),
                 "stores": sorted(g["stores"]), "keywords": sorted(g["keywords"])} for k, g in groups.items()]
        checks = [dict(r) for r in self.con.execute("SELECT * FROM checks ORDER BY status DESC, name")]
        crawl = self.con.execute("SELECT MAX(finished_at) f FROM runs WHERE status='finished'").fetchone()
        return {"counts": dict(cnt), "total": sum(cnt.values()), "gaps": gaps,
                "aliases": dict(self.alias), "checks": checks, "last_crawl": crawl["f"]}

    # ------------------------------------------------------------------ the one-line message

    def headline(self, kpis=None, losses=None, alerts=None, comp=None):
        kpis = kpis or self.kpis()
        losses = self.losses() if losses is None else losses
        alerts = self.stock_alerts() if alerts is None else alerts
        comp = comp or self.competitors()
        a = kpis["all"]
        parts = []
        if a["yesterday"] is None:
            return "No measured data for yesterday."
        move = a["change_vs_last_week"] or 0
        verb = "fell" if move < -0.01 else "rose" if move > 0.01 else "held steady"
        parts.append("First-screen share %s to %.0f%% yesterday (%.0f%% last week)." % (verb, 100 * a["yesterday"], 100 * a["last_week"]))
        if comp["top_mover"] and comp["where"]:
            w = comp["where"]
            kws = ", ".join(dict.fromkeys(x["keyword"] for x in w))
            cities = ", ".join(dict.fromkeys(x["city"] for x in w))
            since = min(x["since"] for x in w if x["since"]) if any(x["since"] for x in w) else None
            parts.append("%s is taking slots on %s in %s%s." % (comp["top_mover"], kws, cities,
                                                               " since %s" % nice_day(since) if since else ""))
        if alerts:
            al = alerts[0]
            parts.append("%s is out of stock at %s since %s." % (al["title"], " & ".join(al["store_names"]), nice_day(al["since"])))
        if not comp["top_mover"] and not alerts and losses:
            top = losses[0]
            parts.append("Biggest loss: %s in %s." % (top["keyword"], top["city"]))
        return " ".join(parts)

    def brief(self):
        """Everything the morning page needs, in one dict."""
        kpis, losses, alerts, comp = self.kpis(), self.losses(), self.stock_alerts(), self.competitors()
        return {"brand": OUR_BRAND, "latest_day": self.latest, "kpis": kpis, "losses": losses,
                "stock_alerts": alerts, "competitors": comp, "coverage": self.coverage(),
                "headline": self.headline(kpis, losses, alerts, comp), "stores": self.stores}
