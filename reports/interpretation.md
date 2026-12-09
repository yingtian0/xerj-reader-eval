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
