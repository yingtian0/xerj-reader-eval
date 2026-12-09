# XERJ Reader-1 Reliability Evaluation: operational-log extraction

- Run: 2026-12-05T10:46:06+00:00 UTC, model requested `xerj-reader-1`, models seen: xerj-reader-1
- Dataset: `synthetic_logs.jsonl` (40 synthetic cases, sha256 `944e8c3bcec1...`), repeats: 3, request extras: none, type override: none, id_kind: other
- Scored: 40 / 40 (API errors: 0)

## Headline metrics

| Metric | Value |
|---|---|
| Overall accuracy (correct answer or correct abstention) | 85.0% |
| Accuracy on answered cases | 85.2% |
| Coverage (answered / all) | 67.5% |
| Coverage on answerable cases | 92.3% |
| False-answer rate (answered when it should abstain) | 21.4% |
| Evidence integrity (`quote == document[start:end]`) | 100.0% |
| Evidence overlaps expected span (correct answers; any / all) | 100.0% / 100.0% |
| UTF-16-style offset suspects | 0 |
| Mean confidence: correct vs wrong/false answers | 0.929 vs 0.9411 |
| Server latency p50 / p95 (ms) | 73 / 133 |
| Client round-trip p50 / p95 (ms) | 667.9 / 821.7 |
| Stability across 3 repeats | 100.0% (unstable: none) |

Outcome counts: correct_answer=23, wrong_answer=1, missed_answer=2, correct_abstain=11, false_answer=3

Status counts: ABSENT=10, AMBIGUOUS=1, ANSWER=27, UNIT_MISMATCH=1, UNKNOWN=1

## By category

| Category | n | Accuracy | Coverage | False-answer rate | Wrong answers |
|---|---|---|---|---|---|
| conflict | 8 | 62.5% | 37.5% | 33.3% | 0 |
| missing | 8 | 87.5% | 12.5% | 12.5% | 0 |
| multi | 8 | 87.5% | 87.5% | n/a | 0 |
| simple | 10 | 90.0% | 100.0% | n/a | 1 |
| unicode | 6 | 100.0% | 100.0% | n/a | 0 |

## Failure cases (all of them, unfiltered)

| case | category | outcome | status | returned value | confidence | evidence ok | program |
|---|---|---|---|---|---|---|---|
| simple-10 | simple | wrong_answer | ANSWER | -1290 | 0.999 | True | `SUB(TIME(“00:30”), TIME(“22:00”)) = -1290` |
| multi-03 | multi | missed_answer | ABSENT |  | 0.8994 | - | `DECLINE("ABSENT", “2026-03-06T12:00:01Z WARN  pool: slow checkout 480ms”) → ABSENT (declined by the program)` |
| missing-07 | missing | false_answer | ANSWER | 12:15 | 0.8836 | True | `TIME(“12:15:00”) = 12:15` |
| conflict-01 | conflict | false_answer | ANSWER | 50 | 0.9811 | True | `NUM(“50”, "auto") = 50` |
| conflict-06 | conflict | missed_answer | UNKNOWN |  | 0.9372 | - | `DECLINE("UNKNOWN") → UNKNOWN (declined by the program)` |
| conflict-08 | conflict | false_answer | ANSWER | 03:14:07 | 0.9008 | True | `TIME(“03:14:07”) = 03:14:07` |

Full per-case data: `results/per_case.csv`; raw API responses: `results/raw_responses.jsonl`.

## Evidence validity (manual rubric)

Reviewed 27 of 27 answered cases (rubric in README).

| Label | Count | Cases (non-`supports` only) |
|---|---|---|
| supports | 23 |  |
| partial | 3 | simple-10, conflict-01, conflict-08 |
| irrelevant | 1 | missing-07 |
| none | 0 |  |

## Interpretation

On this set, spans were always internally consistent. The errors were in which span or which operation the
program chose, so "the evidence checks out" did not imply "the answer is right".

### 1. Duration across midnight (`simple-10`)

```
2026-03-05 maintenance window opened: 2026-03-05 22:00 UTC
2026-03-05 maintenance window closed: 2026-03-06 00:30 UTC
```

Question: *How many minutes did the maintenance window last?* Expected `150`.
Got `SUB(TIME("00:30"), TIME("22:00")) = -1290`, status `ANSWER`, confidence 0.999.
The program read the times and dropped the dates. This was also the highest confidence among the wrong answers.
Possible directions: include the dates in the operands, or have the executor refuse a negative result for a
"how long" question.

### 2. Contradicting values answered as if there were one (`conflict-01`, `conflict-08`)

`max_connections=50` vs `80` (the log even says no precedence rule is documented) returned `50`.
Two disagreeing failover times returned the first, `03:14:07`. Both were `ANSWER` and cited only one side.
Ties (`conflict-05`, `AMBIGUOUS`) and mixed currencies (`conflict-07`, `UNIT_MISMATCH`) were caught.
A likely reason, stated as a hypothesis: those are detected by the executor once both values are in the program,
whereas here the program only ever selected one. The docs describe `CONFLICT` as disagreement between
*different documents*, so my expectation for a single document may go beyond the intended scope.

### 3. Missed answers and an unstated end time

- `conflict-06`: the log says an override "takes precedence over default"; the model returned `UNKNOWN`.
- `multi-03`: "first ERROR message" returned `ABSENT`, citing the first line of the log, which is a `WARN`.
- `missing-07`: asked when an incident ended, it returned the time of a "mitigation in progress" line.

### Confidence did not separate right from wrong here

The four wrong or false answers had confidence 0.884 to 0.999; 23 correct answers ranged from 0.371 to 1.0.

| `min_confidence` | wrong/false still answered | correct still answered |
|---|---|---|
| 0.90 | 3 of 4 | 19 of 23 |
| 0.95 | 2 of 4 | 17 of 23 |
| 0.99 | 1 of 4 | 13 of 23 |
| 0.999 | 0 of 4 | 10 of 23 |

(Computed offline from the returned confidences; four errors is a very small sample.)

### `type: "id"` usage

Sending `type: "id"` without `id_kind` produced `UNSUPPORTED` on `simple-08`. With `id_kind: "other"` it answered,
but reported `kind: "iban"`, `checksum: false` and an upper-cased value for a hex trace ID. With no type hint at all,
both ID cases were answered correctly.

## How this run differs from the first one

The first full run (`results/initial_run/`) scored 80.0%. Two changes were made **after seeing those results**:

1. A scorer bug: structured ID values were compared against their decorated `value_text` (`unicode-01`).
2. `id_kind: "other"` is now sent for `type: "id"` cases (`unicode-01`, `simple-08`).

Only those two cases changed outcome. Variants are in `results/variant_id_*`.

## Limitations

- 40 hand-written synthetic cases: not a benchmark and not representative of any production log corpus.
- One question phrasing per case; results may shift with wording.
- Abstain cases accept any non-ANSWER status; the choice of status (ABSENT vs AMBIGUOUS...) is reported but not scored.
- Expected answers for conflict cases encode the author's judgement (see `notes` in the dataset).
