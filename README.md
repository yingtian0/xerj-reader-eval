# xerj-reader-eval

A small, reproducible reliability evaluation of **XERJ Reader-1** (`POST /v1/answers`) on
**evidence-grounded extraction from operational logs**.

**Results: [reports/evaluation.md](reports/evaluation.md)** (live run, 2026-12-05, 40 cases x 3 repeats).
85.0% overall (34/40), 3 of 14 should-abstain cases answered anyway, evidence offsets consistent in all 27 answers.

To reproduce the main run: `python scripts/evaluate.py --id-kind other --repeats 3`.
Output of `--mock` comes from a fake client used to test the code and is not model output.

Independent personal project. It is not affiliated with, and does not represent, any employer.
All data is synthetic; no private logs, code or customer data are used.

## What is measured

| Dimension | How |
|---|---|
| Correct extraction | normalised value comparison (NFKC, thousands separators, canonical digits) plus per-case `accepted_values` |
| Answer suppression | cases where the log lacks the information: any non-`ANSWER` status is correct; `ANSWER` is a *false answer* |
| Ambiguity / conflict | ties, contradictory values, mixed currencies, relative dates; some cases are resolvable by an explicit rule in the text (marked `answer`) |
| Evidence consistency | `quote == document[start:end]` (code points, end-exclusive, per the docs); flags offsets that only match under UTF-16 indexing; overlap with hand-annotated expected spans |
| Evidence validity | manual rubric below |
| Unicode | Japanese, full-width digits, astral emoji before the answer, CRLF |
| Stability | `--repeats N`: identical `(status, value)` across repeats |
| Latency | p50/p95 of server `latency_ms` and client round trip |

Dataset: 40 cases = simple 10, multi-candidate 8, missing 8, conflict/ambiguity 8, Japanese/Unicode 6.
Regenerate with `python scripts/build_dataset.py` (expected-evidence offsets are computed, not typed).

## Run

```bash
# 1. validate everything offline (no key, no network)
python scripts/evaluate.py --mock --out results/mock
python -m pytest -q tests            # needs: pip install -r requirements.txt

# 2. live run (after API access is granted)
cp .env.example .env                 # put your key in .env; it is git-ignored
python scripts/evaluate.py --limit 3                 # smoke test first
python scripts/evaluate.py --id-kind other --repeats 3 --out results # full run, stability included
python scripts/render_report.py                      # -> reports/evaluation.md
```

The harness paces requests (default 1.2 s, the account limit is 60 req/min), retries 429/503/network errors
with exponential backoff and `retry-after`, and reuses one `Idempotency-Key` across retries of a call. Raw
responses (without the documents) are saved to `results/raw_responses.jsonl`.

## Manual rubric for evidence validity

Generate the blind sheet with `python scripts/make_review_sheet.py`. Each row shows the question, the
returned value, and the log line containing the evidence span marked 【like this】. Outcome and expected
values are hidden on purpose. Judge only the evidence, using the span's position in its line:

- `supports`: the marked span is the place in the log that actually answers the question (right line, right
  field, right role), and every span the answer depends on is marked (e.g. both times for a duration)
- `partial`: it contains the value but misses part of what justifies it (one of two required spans, or the
  value without the field/line that selects it)
- `irrelevant`: it is a different location that merely contains the same or a similar string, or has nothing to do with the question
- `none`: an answer was returned with no evidence

A correct value with wrong evidence (coincidental match) is exactly what this review exists to catch.
Judge each row independently of whether the value is right.

## Method notes and caveats

- Spec used: the public docs at platform.xerj.ai (answers, errors, rate-limits, symbolic-programs, privacy-security), read 2026-11-18. Re-check before running; the preview API may change.
- A generated program can execute perfectly and still be the wrong program. This evaluation scores the end result and the evidence, not the executor.
- 40 cases is a probe, not a benchmark. Report all failures, do not cherry-pick.
- The API stores nothing per the privacy page, while the Playground may keep inputs. This harness uses the API only; the data is synthetic anyway.

## Layout

```
datasets/synthetic_logs.jsonl   40 cases
scripts/build_dataset.py        dataset source of truth
scripts/evaluate.py             harness (+ --mock)
scripts/render_report.py        results -> reports/evaluation.md
scripts/make_review_sheet.py    results -> blind evidence-review sheet
tests/test_harness.py           offline tests
results/                        live results (summary.json, per_case.csv, raw_responses.jsonl, manual_review.csv)
reports/                        evaluation.md, interpretation.md
```
