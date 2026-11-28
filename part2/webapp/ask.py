"""The ask-box: an LLM answers questions in plain English using tools that read our data.

The model never sees raw tables up front. It calls tools (the same metrics the page uses, plus read-only SQL)
and every call is returned with the answer, so you can see exactly where each number came from.

    python -m webapp.ask "how did we do on protein bar this week?"     # try it from the terminal

Model, picked from whichever key is set (environment or part2/.env):
  ANTHROPIC_API_KEY -> Claude (claude-opus-5-5)
  GROQ_API_KEY      -> Groq (GROQ_MODEL, default llama-3.3-70b-versatile), same setup as the aivoa app
"""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

from analytics.metrics import KINDS, OUR_BRAND, Metrics, pct

MODEL = "claude-opus-5-5"
GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"
ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_env():
    """Read KEY=value lines from part2/.env into the environment (real environment variables win)."""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.partition("=")
            if sep and k.strip() and not k.strip().startswith("#"):
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def provider():
    """Which model the ask-box will use: 'anthropic', 'groq', or None if no key is set."""
    load_env()
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "anthropic"
    if os.environ.get("GROQ_API_KEY"):
        return "groq"
    return None

MAX_TOOL_ROUNDS = 8
MAX_SQL_ROWS = 200

SYSTEM = """You are the analyst inside {brand}'s morning dashboard for QuickShelf, a quick-commerce app.
Brand managers ask short questions; answer from the data only, using the tools.

Data you can reach through tools:
- 14 days of search results ({first} to {latest}). "Yesterday" means {latest}. "This week" = the 7 days ending {latest}; "last week" = the 7 days before that.
- Stores: {stores}. Cities: Bengaluru and Pune.
- Keywords with monthly searches: {keywords}.
- Each search shows up to 24 results over 3 pages; the first screen is positions 1-8. Some slots are sponsored (paid ads), the rest organic.

How to measure (the tools already do this):
- "Visibility" / "share" means first-screen share: of the slots in positions 1-8, the fraction held by the brand.
- Keep organic and sponsored separate when it matters; "sellable" counts only in-stock products.
- Across keywords, numbers are weighted by monthly searches. Stores count equally.
- Data that was not measured is excluded, never treated as 0. A search with no results has no slots (it is not a 0% share).

Rules for answers:
- Always get numbers from a tool; never estimate or invent one. If the tools can't answer, say so.
- Give percentages with one decimal and say what they cover (days, stores, keywords), e.g. "27.8% (this week, all stores)".
- If any part was not measured, say so plainly. But a search that returned no results was measured: the platform
  simply lists no products there. Say "no results / not sold there", never "not measured" and never "0%".
- When asked how something did over a period, also compare it with the period before and say whether it went up or
  down. If it changed, say why if the data shows it (use get_morning_brief for causes): our stock, a competitor's ads,
  or organic ranking, and name the competitor.
- Always say when things happened: when a problem started ("since 11 Nov"), which days had gaps.
- If a store id or name is an alias of another store, say they are the same store and that its data is counted once.
- Be brief: 2-5 sentences, plain English, no tables unless asked. Lead with the answer.
"""

TOOLS = [
    {
        "name": "get_visibility",
        "description": "First-screen share (positions 1-8) for a brand, weighted by monthly searches. Returns all-slot, "
                       "organic, sponsored and sellable (in-stock) share, plus how much data it is based on. Use breakdown "
                       "to split by day, keyword or store. Omit filters to cover everything.",
        "input_schema": {
            "type": "object",
            "properties": {
                "brand": {"type": "string", "description": "Brand name, default Peakfuel."},
                "keywords": {"type": "array", "items": {"type": "string"}},
                "stores": {"type": "array", "items": {"type": "string"}, "description": "Store ids (S01) or names."},
                "city": {"type": "string", "enum": ["Bengaluru", "Pune"]},
                "period": {"type": "string", "enum": ["yesterday", "this_week", "last_week", "last_3_days", "all"],
                           "description": "Named period. Use this OR dates, not both; dates win if given."},
                "start_day": {"type": "string", "description": "YYYY-MM-DD. With end_day: a range. Alone: that one day."},
                "end_day": {"type": "string", "description": "YYYY-MM-DD. With start_day: a range. Alone: that one day."},
                "breakdown": {"type": "string", "enum": ["none", "day", "keyword", "store"]},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_morning_brief",
        "description": "The morning page's findings: headline, KPIs vs last week, biggest losses with causes "
                       "(stock / competitor ads / organic), out-of-stock alerts, competitor shifts.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_first_screen",
        "description": "The actual first-screen results (positions 1-8) for one store, keyword and day: brand, product, "
                       "price, in stock, sponsored. Use for 'who is #1' or 'what did shoppers see' questions.",
        "input_schema": {
            "type": "object",
            "properties": {"store": {"type": "string"}, "keyword": {"type": "string"}, "day": {"type": "string"}},
            "required": ["store", "keyword", "day"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_coverage",
        "description": "What was and wasn't measured: per-day gaps with reasons, store aliases, searches with no "
                       "results, and the data checks.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "run_sql",
        "description": "Read-only SQLite SELECT for anything the other tools can't answer. Views: "
                       "v_results(store_id, store_name, city, keyword, monthly_searches, day, page, position, first_screen, "
                       "product_id, title, brand, price, mrp, in_stock, sponsored) - measured rows, real stores only; "
                       "v_first_screen (same, positions 1-8); v_coverage(store_id, store_name, city, keyword, day, status, "
                       "total, reason) - status is measured | partial | no_results | not_measured. in_stock/sponsored are 0/1. "
                       "Max %d rows returned." % MAX_SQL_ROWS,
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
]


def round_shares(obj):
    """Turn 0-1 shares into percentages with one decimal, recursively, so Claude reads clean numbers."""
    if isinstance(obj, float):
        return pct(obj)
    if isinstance(obj, dict):
        return {k: round_shares(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_shares(v) for v in obj]
    return obj


class Tools:
    """Runs the tools Claude asks for. Every result is plain JSON."""

    def __init__(self, metrics):
        self.m = metrics

    def call(self, name, args):
        try:
            return getattr(self, name)(**args)
        except Exception as e:                       # bad input from the model -> tell it, don't crash
            return {"error": "%s: %s" % (type(e).__name__, e)}

    def get_visibility(self, brand=OUR_BRAND, keywords=None, stores=None, city=None, period=None,
                       start_day=None, end_day=None, breakdown="none"):
        m = self.m
        unknown = [k for k in (keywords or []) if k not in m.weight]
        if unknown:
            return {"error": "unknown keywords %s; valid: %s" % (unknown, sorted(m.weight))}
        # both dates = a range; one date alone = that single day; no dates = the named period (default yesterday).
        # (A model once sent period="yesterday" plus end_day only; treating that as "everything up to end_day"
        # silently returned 14 days - the eval caught it.)
        if start_day and end_day:
            days = m.days_between(start_day, end_day)
        elif start_day or end_day:
            days = m.days_between(start_day or end_day, start_day or end_day)
        else:
            days = m.window(period or "yesterday")
        if not days:
            return {"error": "no data in that date range; data covers %s to %s" % (m.days[0], m.latest)}
        if (stores or city) and not m.pick_stores(stores, city):
            return {"error": "no matching store; stores: %s" % {s: v["name"] for s, v in m.stores.items()}}

        def one(**f):
            res = {k: m.share(brand, days=f.get("days", days), keywords=f.get("keywords", keywords),
                              stores=f.get("stores", stores), city=city, kind=k) for k in KINDS}
            base = res["all"]
            return {"share_pct": {k: pct(v["value"]) for k, v in res.items()},
                    "searches_measured": base["searches_measured"],
                    "searches_not_measured": base["searches_not_measured"],
                    "searches_with_no_results": base["searches_with_no_results"]}

        out = {"brand": brand, "days": [days[0], days[-1]], "filters": {"keywords": keywords, "stores": stores, "city": city},
               "total": one()}
        notes = self.alias_notes(stores)
        if notes:
            out["note"] = notes
        if breakdown == "day":
            out["by_day"] = {d: one(days=[d])["share_pct"] for d in days}
        elif breakdown == "keyword":
            out["by_keyword"] = {k: one(keywords=[k]) for k in (keywords or m.weight)}
        elif breakdown == "store":
            out["by_store"] = {"%s %s" % (s, m.stores[s]["name"]): one(stores=[s])["share_pct"]
                               for s in m.pick_stores(stores, city)}
        return out

    def alias_notes(self, stores):
        """Explain when a requested store is really another store under a second id or name."""
        notes = []
        for s in stores or []:
            sid = next((a for a in self.m.alias if s.lower() in (a.lower(),)), None)
            if not sid:
                sid = next((a for a in self.m.alias
                            if self.m.names.get(s.lower()) == self.m.alias[a] and s.lower() not in
                            (self.m.alias[a].lower(), self.m.stores[self.m.alias[a]]["name"].lower())), None)
            if sid:
                c = self.m.alias[sid]
                notes.append("'%s' (%s) is the same store as %s %s: identical results, so its data is counted once "
                             "under %s." % (s, sid, c, self.m.stores[c]["name"], c))
        return " ".join(notes)

    def get_morning_brief(self):
        b = self.m.brief()
        for v in b["kpis"].values():
            v.pop("series", None)
        b.pop("coverage", None)
        return round_shares(b)

    def get_first_screen(self, store, keyword, day):
        sid = (self.m.pick_stores([store]) or [None])[0]
        if not sid:
            return {"error": "unknown store %r" % store}
        status = self.m.cov.get((sid, keyword, day))
        if not status:
            return {"error": "no such search (check keyword and day %s..%s)" % (self.m.days[0], self.m.latest)}
        rows = [{k: r[k] for k in ("position", "brand", "title", "price", "in_stock", "sponsored")}
                for r in self.m.fs.get((sid, keyword, day), [])]
        return {"store": sid, "store_name": self.m.stores[sid]["name"], "keyword": keyword, "day": day,
                "coverage": status[0], "note": " ".join(x for x in (status[1], self.alias_notes([store])) if x) or None,
                "results": rows}

    def get_coverage(self):
        return self.m.coverage()

    def run_sql(self, sql):
        if not re.match(r"^\s*(with|select)\b", sql, re.I) or ";" in sql.strip().rstrip(";"):
            return {"error": "only a single SELECT statement is allowed"}
        con = sqlite3.connect("file:%s?mode=ro" % Path(self.m.db_path).as_posix(), uri=True)
        try:
            cur = con.execute(sql)
            cols = [c[0] for c in cur.description]
            rows = cur.fetchmany(MAX_SQL_ROWS + 1)
            return {"columns": cols, "rows": [list(r) for r in rows[:MAX_SQL_ROWS]],
                    "truncated": len(rows) > MAX_SQL_ROWS}
        finally:
            con.close()


def system_prompt(m):
    return SYSTEM.format(
        brand=OUR_BRAND, first=m.days[0], latest=m.latest,
        stores=", ".join("%s %s (%s)" % (s, v["name"], v["city"]) for s, v in m.stores.items())
        + "; " + ", ".join("%s is the same store as %s" % (a, c) for a, c in m.alias.items()),
        keywords=", ".join("%s %d" % kv for kv in sorted(m.weight.items(), key=lambda kv: -kv[1])))


def with_context(question, m):
    """If the question names a store that is an alias of another, say so right next to the question,
    so the answer explains it (models tend to quietly swap in the real store and not mention it)."""
    low = question.lower()
    notes = []
    for alias, real in m.alias.items():
        names = [alias] + [n for n, sid in m.names.items() if sid == real and n not in (real.lower(),
                 m.stores[real]["name"].lower())]
        hit = next((n for n in names if re.search(r"(?<![\w])%s(?![\w])" % re.escape(n.lower()), low)), None)
        if hit:
            notes.append("(Data note: '%s' is store %s, the same store as %s %s. Its results are identical, so it is "
                         "counted once under %s. Tell the user this.)" % (hit, alias, real, m.stores[real]["name"], real))
    return question + ("\n\n" + " ".join(notes) if notes else "")


def ask(question, metrics=None, history=None, client=None, use=None):
    """Answer one question. Returns {answer, trace: [{tool, input, output}], model}."""
    m = metrics or Metrics()
    question = with_context(question, m)
    use = use or provider()
    if use == "groq":
        return ask_groq(question, m, history, client)
    if use != "anthropic":
        raise RuntimeError("no model key: set ANTHROPIC_API_KEY or GROQ_API_KEY (environment or part2/.env)")
    return ask_claude(question, m, history, client)


def ask_claude(question, m, history=None, client=None):
    """Claude via the Messages API, looping until it stops asking for tools."""
    import anthropic

    tools = Tools(m)
    client = client or anthropic.Anthropic()
    messages = list(history or []) + [{"role": "user", "content": question}]
    trace = []
    for _ in range(MAX_TOOL_ROUNDS):
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",   # retry on another model if declined
            output_config={"effort": "medium"},
            system=[{"type": "text", "text": system_prompt(m), "cache_control": {"type": "ephemeral"}}],
            tools=TOOLS, messages=messages,
        )
        if resp.stop_reason == "refusal":
            return {"answer": "Sorry, I can't answer that one.", "trace": trace, "model": resp.model}
        messages.append({"role": "assistant", "content": resp.content})   # keep every block, incl. thinking
        if resp.stop_reason != "tool_use":
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            return {"answer": text, "trace": trace, "model": resp.model}
        # run every tool Claude asked for, and send all results back in one message
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            out = tools.call(block.name, dict(block.input or {}))
            trace.append({"tool": block.name, "input": block.input, "output": out})
            results.append({"type": "tool_result", "tool_use_id": block.id,
                            "content": json.dumps(out, default=str)[:60000], "is_error": "error" in out})
        messages.append({"role": "user", "content": results})
    return {"answer": "I couldn't finish that within %d tool rounds." % MAX_TOOL_ROUNDS, "trace": trace, "model": MODEL}


def ask_groq(question, m, history=None, client=None):
    """Groq (OpenAI-style chat with function calling), the same provider the aivoa app uses."""
    import groq

    model = os.environ.get("GROQ_MODEL") or GROQ_DEFAULT_MODEL
    tools = Tools(m)
    client = client or groq.Groq(api_key=os.environ["GROQ_API_KEY"])
    schema = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                "parameters": t["input_schema"]}} for t in TOOLS]
    messages = ([{"role": "system", "content": system_prompt(m)}] + list(history or [])
                + [{"role": "user", "content": question}])
    trace = []
    for _ in range(MAX_TOOL_ROUNDS):
        for attempt in range(3):                 # Llama sometimes writes a malformed tool call; just ask again
            try:
                resp = client.chat.completions.create(model=model, messages=messages, tools=schema,
                                                      tool_choice="auto", temperature=0.1, max_tokens=2048)
                break
            except groq.BadRequestError as e:
                if "tool" not in str(e).lower() or attempt == 2:
                    raise
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return {"answer": (msg.content or "").strip(), "trace": trace, "model": "groq/" + model}
        messages.append({"role": "assistant", "content": msg.content or "",
                         "tool_calls": [{"id": c.id, "type": "function",
                                         "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                        for c in msg.tool_calls]})
        for c in msg.tool_calls:
            try:
                args = json.loads(c.function.arguments or "{}") or {}
            except ValueError:
                args = {}
            # drop empty/null optional fields the model sometimes fills in
            args = {k: v for k, v in args.items() if v not in (None, "", [])}
            out = tools.call(c.function.name, args)
            trace.append({"tool": c.function.name, "input": args, "output": out})
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(out, default=str)[:20000]})
    return {"answer": "I couldn't finish that within %d tool rounds." % MAX_TOOL_ROUNDS, "trace": trace,
            "model": "groq/" + model}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")          # Windows consoles default to a narrower encoding
    q = " ".join(sys.argv[1:]) or "How visible were we yesterday?"
    r = ask(q)
    print(r["answer"])
    print("\n-- tool calls --")
    for t in r["trace"]:
        print("%s %s" % (t["tool"], json.dumps(t["input"])))
