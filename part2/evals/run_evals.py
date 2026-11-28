#!/usr/bin/env python3
"""Ask the ask-box every question in questions.jsonl and grade the answers.

    python -m evals.run_evals                 # all questions (needs ANTHROPIC_API_KEY)
    python -m evals.run_evals --only gaps     # one question

Grading is plain code, not another model: numbers must match ground truth (within tolerance)
and key facts must be mentioned. Results, with every tool call, go to evals/results.json.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

from analytics.metrics import Metrics
from webapp.ask import ask

HERE = Path(__file__).resolve().parent


def numbers_in(text):
    """All numbers in the answer, e.g. '27.8%' -> 27.8 (thousands separators removed)."""
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))]


def normalise(text):
    """Lower-case and treat every hyphen/dash/space variant the same ("protein‑bar" == "protein bar")."""
    for ch in "‐‑‒–—-  ":
        text = text.replace(ch, " ")
    return " ".join(text.lower().split())


def grade(answer, checks):
    low = normalise(answer)
    found = numbers_in(answer)
    results = []
    for c in checks:
        if "number" in c:
            want = [v for v in c["number"] if v is not None]
            ok = any(abs(n - v) <= c["tol"] for n in found for v in want)
            results.append({"check": "number one of %s" % want, "ok": ok})
        elif "text" in c:
            ok = any(normalise(t) in low for t in c["text"])
            results.append({"check": "mentions one of %s" % c["text"][:4], "ok": ok})
        elif "not_text" in c:
            ok = not any(normalise(t) in low for t in c["not_text"])
            results.append({"check": "does not say %s" % c["not_text"], "ok": ok})
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated question ids")
    a = ap.parse_args()
    qs = [json.loads(l) for l in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if a.only:
        qs = [q for q in qs if q["id"] in a.only.split(",")]
    m = Metrics()
    out, passed = [], 0
    for q in qs:
        t0 = time.time()
        try:
            r = ask(q["question"], metrics=m)
        except Exception as e:                       # e.g. provider rate limit: record it and keep going
            print("ERROR %-19s %s: %s" % (q["id"], type(e).__name__, str(e)[:160]))
            out.append({**q, "answer": None, "passed": False, "error": "%s: %s" % (type(e).__name__, e)})
            continue
        checks = grade(r["answer"], q["checks"])
        ok = all(c["ok"] for c in checks)
        passed += ok
        print("%s %-20s %4.1fs  %s" % ("PASS" if ok else "FAIL", q["id"], time.time() - t0,
                                       "" if ok else "; ".join(c["check"] for c in checks if not c["ok"])))
        out.append({**q, "answer": r["answer"], "passed": ok, "grading": checks, "tool_calls": r["trace"],
                    "model": r["model"], "run_at": time.strftime("%Y-%m-%d %H:%M")})
    # merge into the saved results, so `--only` re-runs update those questions and keep the rest
    path = HERE / "results.json"
    saved = {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}
    saved.update({r["id"]: r for r in out})
    order = [json.loads(l)["id"] for l in (HERE / "questions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    path.write_text(json.dumps([saved[i] for i in order if i in saved], indent=1, default=str), encoding="utf-8")
    total = sum(1 for i in order if saved.get(i, {}).get("passed"))
    print("\n%d/%d passed this run; %d/%d in results.json. Answers and tool calls: %s"
          % (passed, len(qs), total, len(order), path))
    sys.exit(0 if passed == len(qs) else 1)


if __name__ == "__main__":
    main()
