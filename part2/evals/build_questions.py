#!/usr/bin/env python3
"""Write evals/questions.jsonl: questions a brand manager would ask, with answers from ground truth.

    python -m evals.build_questions

Expected numbers come from the mock's own serp() via oracle.py, not from our database,
so the eval checks the whole chain: crawl -> checks -> metrics -> tools -> Claude's wording.
Each check is one of:
  {"number": [v1, v2, ...], "tol": t}   the answer must contain at least one of these numbers (+-t)
  {"text": ["a", "b"]}                  the answer must mention at least one of these (case-insensitive)
  {"not_text": ["x"]}                   the answer must not say this
"""
import json
from datetime import date
from pathlib import Path

from evals.oracle import Oracle

OUT = Path(__file__).resolve().parent / "questions.jsonl"


def day_words(iso):
    """Ways an answer might write a date: 2026-11-11, 11 Nov, Nov 11, November 11..."""
    d = date.fromisoformat(iso)
    return [iso, "%d nov" % d.day, "nov %d" % d.day, "november %d" % d.day, "%d november" % d.day,
            "%dth" % d.day, "%d/%d" % (d.day, d.month)]


def main():
    o = Oracle()
    hero, push, bad = o.hero(), o.push(), o.bad_pages()
    pb, eb = push["keywords"][1], push["keywords"][0]   # protein bar, energy bar
    city = push["city"]
    other_city = next(c for c in ("Bengaluru", "Pune") if c != city)
    hsr_top = o.first_screen("S02", "peanut butter", o.latest)[0]
    alias, canon = next(iter(o.alias.items()))
    alias_name = next(s[1] for s in o.mock.STORES if s[0] == alias)
    empty_kw, empty_city = o.empty()[0]
    hero_store = hero["store_names"][0]

    q = [
        {"id": "visibility_yesterday", "question": "How visible were we yesterday?",
         "checks": [{"number": [o.pct(days="yesterday"), o.pct(days="yesterday", kind="organic")], "tol": 0.6}]},
        {"id": "trend", "question": "Is our visibility going up or down?",
         "checks": [{"text": ["down", "fell", "declin", "drop", "lower", "slipp"]},
                    {"number": [o.pct(days="yesterday"), o.pct(days="last_week"), o.pct(days="this_week"),
                                o.pct(days="yesterday", kind="organic"), o.pct(days="last_week", kind="organic")], "tol": 0.6}]},
        {"id": "protein_bar_week", "question": "How did we do on protein bar this week?",
         "checks": [{"number": [o.pct(days="this_week", keywords=[pb]), o.pct(days="this_week", keywords=[pb], kind="organic")],
                     "tol": 0.6},
                    {"text": [push["brand"]]}]},
        {"id": "competitor", "question": "Which competitor is gaining on us, and where?",
         "checks": [{"text": [push["brand"]]}, {"text": [city]}, {"text": [pb, eb]}]},
        {"id": "out_of_stock", "question": "Is anything out of stock that shouldn't be?",
         "checks": [{"text": ["Protein Bar Small", hero["product_id"]]},
                    {"text": [hero["store_names"][0], hero["stores"][0]]},
                    {"text": [hero["store_names"][1], hero["stores"][1]]},
                    {"text": day_words(hero["since"])}]},
        {"id": "why_store", "question": "Why did we lose ground on %s in %s?" % (pb, hero_store),
         "checks": [{"text": [push["brand"]]}, {"text": ["stock"]}]},
        {"id": "sponsored_city", "question": "What was our sponsored share in %s yesterday?" % other_city,
         "checks": [{"number": [o.pct(days="yesterday", city=other_city, kind="sponsored")], "tol": 0.6}]},
        {"id": "store_keyword_day", "question": "What was our organic share for oats at Kothrud on 5 November?",
         "checks": [{"number": [o.pct(days=["2026-11-05"], keywords=["oats"], stores=["S08"], kind="organic")], "tol": 0.6}]},
        {"id": "city_compare", "question": "Compare our organic share in Bengaluru and Pune this week.",
         "checks": [{"number": [o.pct(days="this_week", city="Bengaluru", kind="organic")], "tol": 0.6},
                    {"number": [o.pct(days="this_week", city="Pune", kind="organic")], "tol": 0.6}]},
        {"id": "competitor_ads", "question": "What share of the ad slots did %s hold on %s in %s yesterday?" % (push["brand"], pb, city),
         "checks": [{"number": [o.pct(push["brand"], days="yesterday", keywords=[pb], city=city, kind="sponsored")], "tol": 0.6}]},
        {"id": "top_slot", "question": "Who was in position 1 for peanut butter at HSR Layout yesterday, and was it an ad?",
         "checks": [{"text": [hsr_top["brand"]]},
                    {"text": ["sponsored", " ad"] if hsr_top["sponsored"] else ["organic", "not an ad", "not sponsored"]}]},
        {"id": "gaps", "question": "Is there any data we couldn't measure?",
         "checks": [{"text": day_words(bad["day"])}, {"text": ["page 2", "pages 2", "deeper", "positions 9", "beyond the first screen"]}]},
        {"id": "alias_store", "question": "How did %s do yesterday?" % alias_name,
         "checks": [{"text": [canon, o.stores[canon]["name"]]}, {"text": ["same store", "duplicate", "alias", "same as"]},
                    {"number": [o.pct(days="yesterday", stores=[canon]), o.pct(days="yesterday", stores=[canon], kind="organic")],
                     "tol": 0.6}]},
        {"id": "empty_search", "question": "What's our share on %s in %s?" % (empty_kw, empty_city),
         "checks": [{"text": ["no results", "no products", "returned 0", "returns no", "nothing", "empty", "no listings",
                              "isn't sold", "not sold", "not available", "doesn't return"]},
                    {"not_text": ["share is 0%", "share was 0%", "0.0% share"]}]},
    ]
    with OUT.open("w", encoding="utf-8") as f:
        for item in q:
            f.write(json.dumps(item) + "\n")
    print("wrote %d questions -> %s" % (len(q), OUT))


if __name__ == "__main__":
    main()
