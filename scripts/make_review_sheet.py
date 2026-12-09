#!/usr/bin/env python3
"""Build a blind manual-review sheet from a finished run (no API calls).

For each ANSWER (repeat 0) it shows the question, the returned value, and the
log line containing each evidence span with the span marked 【like this】.
Outcome and expected values are deliberately NOT shown, so labels are not
biased by correctness. Join with per_case.csv afterwards.

Usage: python scripts/make_review_sheet.py [--results results]
"""
import argparse
import csv
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def mark(doc, s, e):
    a = doc.rfind("\n", 0, s) + 1
    b = doc.find("\n", e)
    b = len(doc) if b < 0 else b
    return (doc[a:s] + "【" + doc[s:e] + "】" + doc[e:b]).replace("\r", "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=str(ROOT / "results"))
    ap.add_argument("--dataset", default=str(ROOT / "datasets" / "synthetic_logs.jsonl"))
    a = ap.parse_args()
    res = pathlib.Path(a.results)
    cases = {}
    for l in open(a.dataset, encoding="utf-8"):
        c = json.loads(l)
        cases[c["case_id"]] = c
    out = res / "manual_review.csv"
    n = 0
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "question", "returned_value", "evidence_in_context",
                    "label(supports|partial|irrelevant|none)", "reviewer_notes"])
        for l in open(res / "raw_responses.jsonl", encoding="utf-8"):
            r = json.loads(l)
            b = r["response"]
            if r["repeat"] != 0 or b.get("status") != "ANSWER":
                continue
            doc = cases[r["case_id"]]["document"]
            ctx = " ⏎ ".join(mark(doc, e["start"], e["end"]) for e in b.get("evidence") or []
                             if doc[e["start"]:e["end"]] == e["quote"]) or "(no evidence)"
            w.writerow([r["case_id"], b.get("question"), b.get("value_text"), ctx, "", ""])
            n += 1
    print(f"wrote {n} rows to {out}")


if __name__ == "__main__":
    main()
