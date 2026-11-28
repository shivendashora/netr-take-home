"""The JSON API the React page reads. One function per endpoint; shares are 0-1 fractions (null = not measured).

  GET  /api/meta           brand, days, keywords (with searches), stores, cities, aliases
  GET  /api/summary        headline + the four KPI numbers, each with a 14-day series
  GET  /api/trend          daily share for a filter: ?brand=&keyword=&city=&store=
  GET  /api/losses         where we lost ground, with causes
  GET  /api/stock-alerts   our products out of stock 3+ days in a row
  GET  /api/competitors    every brand this week vs last week, daily series, and where the top mover gained
  GET  /api/coverage       what was and wasn't measured, and the data checks
  GET  /api/brief          everything above in one response
  POST /api/ask            {"question", "history"} -> answer + the tool calls behind it
"""
from analytics.metrics import KINDS, OUR_BRAND


def meta(m, q):
    return {
        "brand": OUR_BRAND, "latest_day": m.latest, "days": m.days,
        "keywords": [{"keyword": k, "monthly_searches": w} for k, w in sorted(m.weight.items(), key=lambda kv: -kv[1])],
        "stores": [{"id": s, "name": v["name"], "city": v["city"]} for s, v in sorted(m.stores.items())],
        "cities": sorted({v["city"] for v in m.stores.values()}),
        "aliases": m.alias,
    }


def as_points(series):
    return [{"day": d, "value": v} for d, v in series]


def summary(m, q):
    k = m.kpis()
    for v in k.values():
        v["series"] = as_points(v["series"])
    alerts = m.stock_alerts()
    return {"brand": OUR_BRAND, "latest_day": m.latest, "headline": m.headline(kpis=k, alerts=alerts),
            "kpis": k, "out_of_stock": {"products": len(alerts), "stores": len({s for a in alerts for s in a["stores"]})}}


def trend(m, q):
    """Daily share for every slot kind, for one filter (all filters optional)."""
    brand = q.get("brand") or OUR_BRAND
    f = {"keywords": [q["keyword"]] if q.get("keyword") else None,
         "city": q.get("city") or None,
         "stores": [q["store"]] if q.get("store") else None}
    if f["keywords"] and f["keywords"][0] not in m.weight:
        return {"error": "unknown keyword"}
    rows = []
    for d in m.days:
        row = {"day": d}
        for kind in KINDS:
            row[kind] = m.share(brand, days=[d], kind=kind, **f)["value"]
        rows.append(row)
    return {"brand": brand, "filters": {k: v for k, v in q.items() if v}, "points": rows}


def losses(m, q):
    return {"rows": m.losses(), "window": {"before": m.window("last_week"), "now": m.window("last_3_days")}}


def stock_alerts(m, q):
    return {"alerts": m.stock_alerts()}


def competitors(m, q):
    c = m.competitors()
    brands = [b["brand"] for b in c["brands"]]
    series = []
    for d in m.days:
        row = {"day": d}
        for b in brands:
            row[b] = m.share(b, days=[d])["value"]
        series.append(row)
    c["series"] = series
    return c


def coverage(m, q):
    return m.coverage()


def brief(m, q):
    return {"meta": meta(m, q), "summary": summary(m, q), "losses": losses(m, q), "stock_alerts": stock_alerts(m, q),
            "competitors": competitors(m, q), "coverage": coverage(m, q)}


def ask(m, body):
    question = str(body.get("question", "")).strip()[:1000]
    if not question:
        return {"error": "empty question"}
    from webapp.ask import ask as run_ask, provider
    if not provider():
        return {"error": "The ask-box needs a model key: set ANTHROPIC_API_KEY or GROQ_API_KEY "
                         "(environment or part2/.env) and restart the server."}
    history = [h for h in body.get("history", []) if isinstance(h, dict) and h.get("role") in ("user", "assistant")
               and isinstance(h.get("content"), str)][-8:]
    try:
        return run_ask(question, metrics=m, history=history)
    except Exception as e:
        if type(e).__name__ in ("AuthenticationError", "PermissionDeniedError"):
            return {"error": "The model key was rejected (expired or invalid). Put a fresh key in part2/.env "
                             "(GROQ_API_KEY or ANTHROPIC_API_KEY) and restart the server."}
        if type(e).__name__ == "RateLimitError":
            return {"error": "The model provider's rate limit was reached. Try again in a few minutes."}
        raise


GET_ROUTES = {"/api/meta": meta, "/api/summary": summary, "/api/trend": trend, "/api/losses": losses,
              "/api/stock-alerts": stock_alerts, "/api/competitors": competitors, "/api/coverage": coverage,
              "/api/brief": brief}
