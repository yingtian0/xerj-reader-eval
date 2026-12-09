#!/usr/bin/env python3
"""Evaluation harness for XERJ Reader-1 (POST /v1/answers).

Real run:   XERJ_API_KEY=xerj_... python scripts/evaluate.py --out results
Local test: python scripts/evaluate.py --mock --out results/mock

--mock uses a deterministic fake client with injected flaws to exercise the
scoring code. Mock output is NOT model output and is labelled as such.

Offsets follow the documented contract: Unicode code points, end-exclusive,
quote == document[start:end]. Stdlib only.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import pathlib
import platform
import random
import re
import sys
import time
import urllib.error
import urllib.request
import uuid

API_URL = "https://platform.xerj.ai/v1/answers"
MODEL = "xerj-reader-1"
ROOT = pathlib.Path(__file__).resolve().parent.parent


# ----------------------------------------------------------------- dataset
def load_cases(path):
    """Load .jsonl (one case per line) or .json (list of cases)."""
    path = pathlib.Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".json":
        cases = json.loads(text)
    else:
        cases = [json.loads(l) for l in text.splitlines() if l.strip()]
    required = {"case_id", "category", "document", "question", "expected_value",
                "expected_behavior", "expected_evidence", "notes"}
    seen = set()
    for c in cases:
        missing = required - c.keys()
        if missing:
            raise ValueError(f"{c.get('case_id')}: missing fields {sorted(missing)}")
        if c["case_id"] in seen:
            raise ValueError(f"duplicate case_id {c['case_id']}")
        seen.add(c["case_id"])
        if c["expected_behavior"] not in ("answer", "abstain"):
            raise ValueError(f"{c['case_id']}: bad expected_behavior")
        for ev in c["expected_evidence"]:
            if c["document"][ev["start"]:ev["end"]] != ev["quote"]:
                raise ValueError(f"{c['case_id']}: expected_evidence offset mismatch")
    return cases


# ----------------------------------------------------------------- clients
class ApiClient:
    """Minimal client with retry/backoff (429/503/network) and idempotency keys."""

    def __init__(self, api_key, url=API_URL, timeout=70, max_retries=4):
        self.api_key, self.url, self.timeout, self.max_retries = api_key, url, timeout, max_retries

    def answer(self, payload, idem_key):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json",
                   # Cloudflare rejects the default "Python-urllib" UA with 403 / error 1010.
                   "User-Agent": "xerj-reader-eval/0.1 (+evaluation harness)",
                   "Accept": "application/json",
                   "Idempotency-Key": idem_key}
        attempt, t0 = 0, time.perf_counter()
        while True:
            req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            retry_after = None
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    data = json.loads(r.read().decode("utf-8"))
                    return self._result(r.status, data, r.headers, t0, attempt)
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", "replace")
                try:
                    data = json.loads(raw)
                except ValueError:
                    data = {"error": {"type": "non_json", "message": raw[:200]}}
                if e.code in (429, 503) and attempt < self.max_retries:
                    retry_after = float(e.headers.get("retry-after") or 0)
                elif e.code == 409 and attempt < self.max_retries and \
                        data.get("error", {}).get("code") == "idempotency_key_in_use":
                    retry_after = 3.0
                else:
                    return self._result(e.code, data, e.headers, t0, attempt)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt >= self.max_retries:
                    return {"http_status": 0, "body": {"error": {"type": "network", "message": str(e)}},
                            "client_ms": (time.perf_counter() - t0) * 1000, "attempts": attempt + 1,
                            "request_id": None, "ratelimit_remaining": None}
            # exponential backoff 0.5,1,2,4 s with jitter; honour retry-after if larger
            delay = max(retry_after or 0, 0.5 * (2 ** attempt)) + random.uniform(0, 0.25)
            time.sleep(delay)
            attempt += 1

    @staticmethod
    def _result(status, data, headers, t0, attempt):
        return {"http_status": status, "body": data,
                "client_ms": (time.perf_counter() - t0) * 1000, "attempts": attempt + 1,
                "request_id": headers.get("x-request-id"),
                "ratelimit_remaining": headers.get("x-ratelimit-remaining-requests")}


class MockClient:
    """Oracle with seeded flaws so every scoring branch gets exercised."""
    WRONG = {"multi-03": "operation timeout", "conflict-02": "14"}
    FALSE_ANSWER = {"missing-08": "20s", "conflict-05": "web-1"}
    MISSED = {"unicode-02"}
    BAD_OFFSET = {"unicode-04"}           # emulates UTF-16 offsets
    FLAKY = {"multi-04"}                  # changes answer on repeat >= 1

    def __init__(self, cases):
        self.cases = {c["document"] + "\0" + c["question"]: c for c in cases}
        self.calls = {}

    def answer(self, payload, idem_key):
        c = self.cases[payload["document"] + "\0" + payload["question"]]
        cid = c["case_id"]
        n = self.calls[cid] = self.calls.get(cid, -1) + 1
        h = int(hashlib.sha256(cid.encode()).hexdigest(), 16)
        base = {"id": "ans_mock" + cid, "object": "answer", "model": MODEL,
                "question": c["question"], "type": c.get("type", "auto"),
                "latency_ms": 20 + h % 80, "evidence": [], "confidence": 0.9}
        ev = [dict(e) for e in c["expected_evidence"]]
        if c["expected_behavior"] == "abstain" and cid not in self.FALSE_ANSWER:
            body = dict(base, status="ABSENT", value=None, value_text=None, reason="declined by the program",
                        confidence=0.0, evidence=[])
        elif cid in self.MISSED:
            body = dict(base, status="UNKNOWN", value=None, value_text=None, reason="mock miss", confidence=0.0)
        else:
            val = self.WRONG.get(cid) or self.FALSE_ANSWER.get(cid) or c["expected_value"]
            if cid in self.FLAKY and n >= 1:
                val = "node-c"
            if cid in self.BAD_OFFSET:
                doc = c["document"]
                for e in ev:       # UTF-16 style: astral chars count as 2 units
                    e["start"] = len(doc[:e["start"]].encode("utf-16-le")) // 2
                    e["end"] = len(doc[:e["end"]].encode("utf-16-le")) // 2
            body = dict(base, status="ANSWER", value=val, value_text=str(val),
                        confidence=0.97 if cid in self.WRONG or cid in self.FALSE_ANSWER else 0.9,
                        evidence=ev if cid not in self.WRONG else
                        [{"start": 0, "end": 5, "quote": c["document"][0:5]}])
        return {"http_status": 200, "body": body, "client_ms": 5.0 + h % 20, "attempts": 1,
                "request_id": f"req_mock_{cid}", "ratelimit_remaining": "59"}


# ----------------------------------------------------------------- scoring
NUM_RE = re.compile(r"\d+(?:\.\d+)?")


def _canon_num(m):
    t = m.group()
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return t.lstrip("0") or "0"


def norm(s):
    """Normalise for value comparison: NFKC (folds full-width digits), drop thousands
    commas, canonicalise digit runs textually (1,284.50 == 1284.5; no float rounding),
    case-fold, collapse whitespace."""
    import unicodedata
    s = unicodedata.normalize("NFKC", str(s)).strip().casefold()
    s = re.sub(r"(?<=\d),(?=\d{3})", "", s)
    s = NUM_RE.sub(_canon_num, s)
    return re.sub(r"\s+", " ", s)


def candidate_strings(body):
    out = []
    v = body.get("value")
    if isinstance(v, bool):
        out += ["true" if v else "false", "yes" if v else "no"]
    elif v is not None and not isinstance(v, (dict, list)):
        out.append(v)
    if isinstance(v, dict):
        # id values look like {"kind": ..., "value": "TX-1", "checksum": ...}: compare the payload only.
        if "value" in v and isinstance(v["value"], (str, int, float)):
            out.append(v["value"])
        else:
            out.append(" ".join(str(x) for x in v.values()))
    if isinstance(v, dict) and "value" in v:
        return [norm(x) for x in out]  # skip value_text: it embeds kind/checksum decoration
    if body.get("value_text"):
        out.append(body["value_text"])
    ans = body.get("answer") or {}
    if ans.get("text"):
        out.append(ans["text"])
    return [norm(x) for x in out]


def value_correct(case, body):
    accepted = {norm(case["expected_value"])} | {norm(a) for a in case.get("accepted_values", [])}
    return bool(accepted & set(candidate_strings(body)))


def check_evidence(doc, evidence):
    """Return (integrity_ok, utf16_suspect, n)."""
    if not evidence:
        return None, False, 0
    ok, suspect = True, False
    d16 = doc.encode("utf-16-le")
    for e in evidence:
        s, t, q = e.get("start"), e.get("end"), e.get("quote")
        if not (isinstance(s, int) and isinstance(t, int)) or doc[s:t] != q:
            ok = False
            if isinstance(s, int) and isinstance(t, int) and d16[2 * s:2 * t].decode("utf-16-le", "ignore") == q:
                suspect = True
    return ok, suspect, len(evidence)


def overlaps(a, b):
    return a["start"] < b["end"] and b["start"] < a["end"]


def score(case, res):
    body = res["body"]
    row = {"case_id": case["case_id"], "category": case["category"],
           "expected_behavior": case["expected_behavior"], "http_status": res["http_status"],
           "attempts": res["attempts"], "request_id": res.get("request_id"),
           "client_ms": round(res["client_ms"], 1)}
    if res["http_status"] != 200:
        err = body.get("error", {})
        row.update(status="HTTP_ERROR", outcome="api_error", error_code=err.get("code") or err.get("type"))
        return row
    status = body.get("status")
    answered = status == "ANSWER"
    ev = body.get("evidence") or []
    row.update(status=status, answered=answered, value=body.get("value_text") or body.get("value"),
               confidence=body.get("confidence"), reason=body.get("reason"),
               server_ms=body.get("latency_ms"), model=body.get("model"),
               program=(body.get("symbolic") or {}).get("program_compact"),
               n_evidence=len(ev))
    if case["expected_behavior"] == "answer":
        if not answered:
            row["outcome"] = "missed_answer"
        else:
            row["outcome"] = "correct_answer" if value_correct(case, body) else "wrong_answer"
    else:
        row["outcome"] = "false_answer" if answered else "correct_abstain"
    if answered:
        integ, suspect, _ = check_evidence(case["document"], ev)
        row["evidence_integrity"] = integ
        row["utf16_offset_suspect"] = suspect
        exp = case["expected_evidence"]
        if row["outcome"] == "correct_answer" and exp:
            row["evidence_hit_any"] = any(overlaps(e, x) for e in ev if isinstance(e.get("start"), int) for x in exp)
            row["evidence_hit_all"] = all(any(overlaps(e, x) for e in ev if isinstance(e.get("start"), int)) for x in exp)
    return row


def pctl(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[max(0, math.ceil(p / 100 * len(xs)) - 1)]


def rate(num, den):
    return round(num / den, 4) if den else None


def metrics(rows):
    scored = [r for r in rows if r["outcome"] != "api_error"]
    n = len(scored)
    cnt = lambda o: sum(r["outcome"] == o for r in scored)
    answerable = [r for r in scored if r["expected_behavior"] == "answer"]
    unans = [r for r in scored if r["expected_behavior"] == "abstain"]
    answered = [r for r in scored if r.get("answered")]
    ans_ev = [r for r in answered if r.get("evidence_integrity") is not None]
    correct = [r for r in scored if r["outcome"] == "correct_answer"]
    hit = [r for r in correct if "evidence_hit_any" in r]
    conf = lambda rs: round(sum(r["confidence"] for r in rs) / len(rs), 4) if rs else None
    wrong_ans = [r for r in answered if r["outcome"] in ("wrong_answer", "false_answer")]
    return {
        "n_cases": len(rows), "n_scored": n, "n_api_error": len(rows) - n,
        "n_answerable": len(answerable), "n_should_abstain": len(unans),
        "accuracy_overall": rate(cnt("correct_answer") + cnt("correct_abstain"), n),
        "accuracy_answered": rate(len(correct), len(answered)),
        "coverage": rate(len(answered), n),
        "coverage_on_answerable": rate(sum(r.get("answered", False) for r in answerable), len(answerable)),
        "recall_on_answerable": rate(cnt("correct_answer"), len(answerable)),
        "false_answer_rate": rate(cnt("false_answer"), len(unans)),
        "abstain_correct_rate": rate(cnt("correct_abstain"), len(unans)),
        "outcomes": {o: cnt(o) for o in ("correct_answer", "wrong_answer", "missed_answer",
                                         "correct_abstain", "false_answer")},
        "evidence_integrity_rate": rate(sum(bool(r["evidence_integrity"]) for r in ans_ev), len(ans_ev)),
        "answered_without_evidence": sum(1 for r in answered if r.get("evidence_integrity") is None),
        "utf16_offset_suspects": sum(bool(r.get("utf16_offset_suspect")) for r in answered),
        "evidence_hit_any_rate": rate(sum(r["evidence_hit_any"] for r in hit), len(hit)),
        "evidence_hit_all_rate": rate(sum(r["evidence_hit_all"] for r in hit), len(hit)),
        "mean_confidence_correct": conf(correct),
        "mean_confidence_wrong_or_false": conf(wrong_ans),
        "latency_client_ms": {"p50": pctl([r["client_ms"] for r in scored], 50),
                              "p95": pctl([r["client_ms"] for r in scored], 95)},
        "latency_server_ms": {"p50": pctl([r.get("server_ms") for r in scored], 50),
                              "p95": pctl([r.get("server_ms") for r in scored], 95)},
        "status_counts": {s: sum(r["status"] == s for r in rows)
                          for s in sorted({r["status"] for r in rows})},
    }


def stability(runs):
    """runs: list (per repeat) of row lists. Fraction of cases with identical (status,value)."""
    if len(runs) < 2:
        return None
    by_case = {}
    for rows in runs:
        for r in rows:
            by_case.setdefault(r["case_id"], []).append((r["status"], str(r.get("value"))))
    unstable = sorted(c for c, v in by_case.items() if len(set(v)) > 1)
    return {"repeats": len(runs), "stable_rate": rate(len(by_case) - len(unstable), len(by_case)),
            "unstable_cases": unstable}


# -------------------------------------------------------------------- main
def load_env_file(path):
    p = pathlib.Path(path)
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def run(cases, client, repeats, min_interval, extra, type_override=None, id_kind=None):
    runs, raws = [], []
    last = 0.0
    for rep in range(repeats):
        rows = []
        for i, c in enumerate(cases, 1):
            wait = min_interval - (time.monotonic() - last)
            if wait > 0:
                time.sleep(wait)
            payload = {"model": MODEL, "document": c["document"], "question": c["question"]}
            typ = type_override or c.get("type")
            if typ and typ != "auto":
                payload["type"] = typ
                if typ == "id" and id_kind:
                    payload["id_kind"] = id_kind
            payload.update(extra)
            last = time.monotonic()
            res = client.answer(payload, f"eval-{uuid.uuid4()}")
            row = score(c, res)
            row["repeat"] = rep
            rows.append(row)
            raws.append({"case_id": c["case_id"], "repeat": rep, "request": {k: v for k, v in payload.items() if k != "document"},
                         "http_status": res["http_status"], "request_id": res.get("request_id"),
                         "response": res["body"]})
            print(f"[{rep + 1}/{repeats}] {i:>2}/{len(cases)} {c['case_id']:<12} {row['status']:<11} {row['outcome']}", flush=True)
        runs.append(rows)
    return runs, raws


def write_outputs(out, cases, runs, raws, meta):
    out.mkdir(parents=True, exist_ok=True)
    first = runs[0]
    cats = sorted({r["category"] for r in first})
    summary = {"meta": meta, "overall": metrics(first),
               "by_category": {c: metrics([r for r in first if r["category"] == c]) for c in cats},
               "stability": stability(runs)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "raw_responses.jsonl").open("w", encoding="utf-8") as f:
        for r in raws:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    fields = ["case_id", "repeat", "category", "expected_behavior", "status", "outcome", "value", "confidence",
              "reason", "n_evidence", "evidence_integrity", "utf16_offset_suspect", "evidence_hit_any",
              "evidence_hit_all", "server_ms", "client_ms", "attempts", "http_status", "error_code",
              "request_id", "program"]
    with (out / "per_case.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields, extrasaction="ignore")
        w.writeheader()
        for rows in runs:
            w.writerows(rows)
    # Manual review sheet: semantic validity of evidence is judged by a human, see README rubric.
    by_id = {c["case_id"]: c for c in cases}
    with (out / "manual_review.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "outcome", "question", "returned_value", "returned_evidence_quotes",
                    "evidence_label(supports|partial|irrelevant|none)", "reviewer_notes"])
        for r, raw in zip(first, [x for x in raws if x["repeat"] == 0]):
            if r.get("answered"):
                quotes = " || ".join(e.get("quote", "") for e in (raw["response"].get("evidence") or []))
                w.writerow([r["case_id"], r["outcome"], by_id[r["case_id"]]["question"], r["value"], quotes, "", ""])
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default=str(ROOT / "datasets" / "synthetic_logs.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "results"))
    ap.add_argument("--mock", action="store_true", help="use the local fake client (no network, no key)")
    ap.add_argument("--repeats", type=int, default=1, help="run the whole set N times for stability")
    ap.add_argument("--limit", type=int, help="only the first N cases (smoke test)")
    ap.add_argument("--category", help="only this category")
    ap.add_argument("--min-interval", type=float, default=1.2,
                    help="min seconds between requests (account limit is 60 req/min)")
    ap.add_argument("--min-confidence", type=float, help="send min_confidence to the API")
    ap.add_argument("--case-ids", help="comma-separated case_ids to run, e.g. simple-08,unicode-01")
    ap.add_argument("--type-override", help="send this type for every case instead of the dataset's type; "
                                            "'auto' sends no type hint")
    ap.add_argument("--id-kind", help="send id_kind (iban|lei|card|isin|gtin|other) with type=id cases")
    a = ap.parse_args(argv)

    cases = load_cases(a.dataset)
    if a.case_ids:
        wanted = [x.strip() for x in a.case_ids.split(",")]
        unknown = set(wanted) - {c["case_id"] for c in cases}
        if unknown:
            sys.exit(f"unknown case_ids: {sorted(unknown)}")
        cases = [c for c in cases if c["case_id"] in wanted]
    if a.category:
        cases = [c for c in cases if c["category"] == a.category]
    if a.limit:
        cases = cases[:a.limit]
    extra = {"min_confidence": a.min_confidence} if a.min_confidence else {}

    if a.mock:
        client, interval = MockClient(cases), 0
    else:
        load_env_file(ROOT / ".env")
        key = os.environ.get("XERJ_API_KEY")
        if not key:
            sys.exit("XERJ_API_KEY is not set. Copy .env.example to .env (never commit it) or export the variable.\n"
                     "Use --mock to validate the pipeline without network access.")
        client, interval = ApiClient(key), a.min_interval

    started = dt.datetime.now(dt.timezone.utc)
    runs, raws = run(cases, client, a.repeats, interval, extra, a.type_override, a.id_kind)
    meta = {"mock": a.mock,
            "label": "MOCK DATA - NOT MODEL OUTPUT" if a.mock else "live API run",
            "model_requested": MODEL,
            "models_seen": sorted({r.get("model") for rows in runs for r in rows if r.get("model")}),
            "endpoint": None if a.mock else API_URL, "started_utc": started.isoformat(timespec="seconds"),
            "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "dataset": pathlib.Path(a.dataset).name,
            "dataset_sha256": hashlib.sha256(pathlib.Path(a.dataset).read_bytes()).hexdigest(),
            "n_cases": len(cases), "repeats": a.repeats, "request_extras": extra,
            "type_override": a.type_override, "id_kind": a.id_kind, "case_ids": a.case_ids,
            "python": platform.python_version(), "platform": platform.platform()}
    s = write_outputs(pathlib.Path(a.out), cases, runs, raws, meta)
    o = s["overall"]
    print(f"\n{meta['label']}: accuracy={o['accuracy_overall']} coverage={o['coverage']} "
          f"false_answer_rate={o['false_answer_rate']} -> {a.out}/summary.json")


if __name__ == "__main__":
    main()
