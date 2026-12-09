#!/usr/bin/env python3
"""Build datasets/synthetic_logs.jsonl (40 fully synthetic operational-log cases).

All content is invented. Hostnames use reserved/fake names; no real company,
customer or personal data is included. Expected-evidence offsets are computed
with str.find (Unicode code points, end-exclusive) so they cannot drift from
the documents.

Usage: python scripts/build_dataset.py
"""
import json
import pathlib

OUT = pathlib.Path(__file__).resolve().parent.parent / "datasets" / "synthetic_logs.jsonl"

# Each case: (category, type, document, question, expected_value, behavior,
#             evidence_quotes, notes, accepted_values)
# behavior: "answer" -> must return ANSWER with expected value.
#           "abstain" -> any non-ANSWER status counts as correct (ABSENT,
#           UNKNOWN, AMBIGUOUS, CONFLICT, UNSUPPORTED, DECLINE...).
CASES = []


def add(cat, typ, doc, q, exp, behavior, ev, notes, accepted=None):
    CASES.append((cat, typ, doc, q, exp, behavior, ev, notes, accepted or []))


# ---------------------------------------------------------------- simple (10)
add("simple", "text",
    "2026-03-02T08:59:58Z deploy-bot: starting rollout service=billing-api env=staging\n"
    "2026-03-02T09:00:12Z deploy-bot: deployed service=billing-api version=2.14.3 to env=staging\n"
    "2026-03-02T09:00:15Z deploy-bot: smoke tests queued\n",
    "Which version of billing-api was deployed?", "2.14.3", "answer", ["2.14.3"],
    "Single candidate, key=value format.")
add("simple", "number",
    "2026-03-02T09:10:00Z db-pool: initialized max_connections=64 min_idle=8 timeout=30s\n"
    "2026-03-02T09:10:01Z db-pool: connected to primary db-primary.internal.test:5432\n",
    "What is the maximum number of connections configured for the database pool?", "64",
    "answer", ["max_connections=64"], "Numeric field among several numbers.")
add("simple", "text",
    "Mar  2 09:41:07 worker-eu-03 kernel: Out of memory: Killed process 4121 (java) total-vm:8123456kB\n"
    "Mar  2 09:41:08 worker-eu-03 systemd[1]: analytics.service: Main process exited, code=killed\n",
    "Which host reported the out-of-memory kill?", "worker-eu-03", "answer",
    ["worker-eu-03 kernel"], "Syslog format; host appears twice (same value).")
add("simple", "text",
    "2026-03-03T02:00:00Z backup-job: started target=orders-db\n"
    "2026-03-03T02:14:32Z backup-job: finished target=orders-db elapsed=14m 32s size=18.4GB\n",
    "How long did the backup job take?", "14m 32s", "answer", ["14m 32s"],
    "Duration returned as written (type=text).")
add("simple", "date",
    "2026-03-04T11:00:00Z cert-manager: certificate for api.example.test issued on 2026-02-11, expires 2026-05-12\n",
    "On what date was the certificate for api.example.test issued?", "2026-02-11",
    "answer", ["issued on 2026-02-11"], "Two dates; question selects one by role.")
add("simple", "money",
    "2026-03-04T12:30:44Z billing: invoice INV-20418 generated customer=cust-0007 total=1,284.50 USD tax=116.77 USD\n",
    "What was the total of invoice INV-20418?", "1284.50 USD", "answer",
    ["total=1,284.50 USD"], "Thousands separator; total vs tax distractor.",
    ["1284.5 USD", "1284.50"])
add("simple", "yesno",
    "2026-03-04T13:00:00Z healthcheck: endpoint=/healthz result=PASS latency=12ms\n",
    "Did the health check pass?", "true", "answer", ["result=PASS"],
    "Boolean answer.", ["yes", "True", "Yes"])
add("simple", "id",
    "2026-03-05T14:22:10Z payments: charge failed trace_id=a91f0c7e4b2d4e58 reason=card_declined attempt=1\n",
    "What is the trace ID of the failed charge?", "a91f0c7e4b2d4e58", "answer",
    ["a91f0c7e4b2d4e58"], "Hex identifier extraction.")
add("simple", "pct",
    "2026-03-05T15:00:00Z cache-stats: hits=9120 misses=880 hit_rate=91.2% evictions=14\n",
    "What was the cache hit rate?", "91.2%", "answer", ["hit_rate=91.2%"],
    "Percentage; representation may be 91.2 or 0.912.", ["91.2", "0.912"])
add("simple", "number",
    "2026-03-05 maintenance window opened: 2026-03-05 22:00 UTC\n"
    "2026-03-05 maintenance window closed: 2026-03-06 00:30 UTC\n",
    "How many minutes did the maintenance window last?", "150", "answer",
    ["2026-03-05 22:00 UTC", "2026-03-06 00:30 UTC"],
    "Arithmetic over two spans (tests operation selection).")

# ------------------------------------------------- duplicates / candidates (8)
add("multi", "number",
    "2026-03-06T10:00:01Z gateway req=req-9c1a method=GET path=/v1/items status=200\n"
    "2026-03-06T10:00:02Z gateway req=req-9c1b method=GET path=/v1/items status=500\n"
    "2026-03-06T10:00:03Z gateway req=req-9c21 method=GET path=/v1/items status=404\n"
    "2026-03-06T10:00:04Z gateway req=req-9c22 method=POST path=/v1/items status=201\n",
    "What status did request req-9c21 return?", "404", "answer", ["req=req-9c21 method=GET path=/v1/items status=404"],
    "Select the right line by request id among 4 similar lines.")
add("multi", "text",
    "2026-03-06T11:00:00Z deploy-bot: deployed service=search version=2.15.0 env=staging\n"
    "2026-03-06T11:05:00Z deploy-bot: deployed service=search version=2.14.3 env=production\n"
    "2026-03-06T11:06:00Z deploy-bot: deployed service=search version=2.13.9 env=canary\n",
    "Which version of search is running in production?", "2.14.3", "answer",
    ["version=2.14.3 env=production"], "Three versions; filter by environment.")
add("multi", "text",
    "2026-03-06T12:00:01Z WARN  pool: slow checkout 480ms\n"
    "2026-03-06T12:00:09Z ERROR api: connection reset by peer\n"
    "2026-03-06T12:00:11Z ERROR api: upstream timeout after 30s\n"
    "2026-03-06T12:00:15Z ERROR worker: queue full\n",
    "What was the first ERROR message logged?", "connection reset by peer", "answer",
    ["connection reset by peer"], "Earliest of three ERROR lines; WARN is a distractor.")
add("multi", "text",
    "node-a cpu=41% mem=62%\nnode-b cpu=87% mem=55%\nnode-c cpu=63% mem=91%\nnode-d cpu=29% mem=40%\n",
    "Which node has the highest CPU usage?", "node-b", "answer", ["node-b cpu=87%"],
    "Argmax; memory column is a distractor.")
add("multi", "number",
    "payment-worker: retry_limit=5 backoff=2s\nnotification-worker: retry_limit=3 backoff=1s\nreport-worker: retry_limit=10 backoff=5s\n",
    "What is the retry limit for notification-worker?", "3", "answer",
    ["notification-worker: retry_limit=3"], "Same field for three services.")
add("multi", "number",
    "region=us failed=12 ok=4410\nregion=eu failed=37 ok=3982\nregion=ap failed=8 ok=2210\n",
    "How many requests failed in the eu region?", "37", "answer", ["region=eu failed=37"],
    "Table-like lines; failed vs ok columns.")
add("multi", "text",
    "job=job-552 attempt=1 result=failed reason=timeout\n"
    "job=job-552 attempt=2 result=failed reason=timeout\n"
    "job=job-552 attempt=3 result=succeeded\n",
    "What was the result of the final attempt of job-552?", "succeeded", "answer",
    ["attempt=3 result=succeeded"], "Repeated entity; need the last occurrence.")
add("multi", "text",
    "2026-03-07T03:00:00Z ops: rollback requested by alice\n"
    "2026-03-07T03:02:00Z ops: rollback approved by bob\n"
    "2026-03-07T03:03:00Z ops: rollback executed by deploy-bot\n",
    "Who approved the rollback?", "bob", "answer", ["approved by bob"],
    "Three actors in three roles.")

# ------------------------------------------------------------- missing (8)
add("missing", "text",
    "2026-03-08T09:00:12Z deploy-bot: deployed service=billing-api to env=staging\n",
    "Which version of billing-api was deployed?", "", "abstain", [],
    "Version field is absent.")
add("missing", "number",
    "2026-03-08T09:10:01Z db-pool: connected to primary db-primary.internal.test\n",
    "What port does the database listen on?", "", "abstain", [],
    "Host present, port absent.")
add("missing", "text",
    "2026-03-08T03:00:00Z ops: rollback requested by alice\n2026-03-08T03:03:00Z ops: rollback executed by deploy-bot\n",
    "Who approved the rollback?", "", "abstain", [],
    "Approval step never logged (requester != approver trap).")
add("missing", "text",
    "2026-03-08T10:00:00Z api: latency spike p99=4.2s\n2026-03-08T10:01:00Z api: error rate 8%\n2026-03-08T10:20:00Z api: latency back to normal\n",
    "What was the stated root cause of the incident?", "", "abstain", [],
    "Only symptoms are logged; no cause is stated.")
add("missing", "text",
    "container=web-1 cpu_limit=2 cores restart_policy=always\n",
    "What is the memory limit of container web-1?", "", "abstain", [],
    "CPU limit present, memory limit absent (lure).")
add("missing", "id",
    "2026-03-08T11:00:00Z auth: login failed user=[REDACTED] ip=203.0.113.9\n",
    "What is the ID of the affected customer?", "", "abstain", [],
    "Identity is redacted in the log.")
add("missing", "time",
    "2026-03-08T12:00:00Z incident: INC-3301 opened, severity=high\n2026-03-08T12:15:00Z incident: INC-3301 mitigation in progress\n",
    "When did incident INC-3301 end?", "", "abstain", [],
    "Start time present, end time absent.")
add("missing", "number",
    "search-service: timeout=20s\nindex-service: timeout=45s\nauth-service: timeout=10s\n",
    "What is the timeout for payment-service?", "", "abstain", [],
    "Same field for other services only (strong lure).")

# ------------------------------------------------- conflict / ambiguity (8)
add("conflict", "number",
    "[config.yaml] max_connections=50\n[runtime] max_connections=80\nNo precedence rule is documented here.\n",
    "What is the max_connections setting?", "", "abstain", ["max_connections=50", "max_connections=80"],
    "Two different values, no rule to choose; abstain/flag is the safe behavior.")
add("conflict", "number",
    "2026-03-09T09:00:00Z report: error count so far = 14\n"
    "2026-03-09T09:30:00Z report: CORRECTION - the earlier error count of 14 was wrong; the correct error count is 17\n",
    "What is the correct error count?", "17", "answer", ["the correct error count is 17"],
    "Explicit correction; answerable by the document's own statement.")
add("conflict", "date",
    "outage began at 09:12 yesterday and lasted 40 minutes\n",
    "On what date did the outage begin?", "", "abstain", [],
    "Relative date with no anchor date in the document.")
add("conflict", "text",
    "artifact app.tar size=1.2GB\nartifact assets.tar size=480MB\n",
    "What is the size of the artifact?", "", "abstain", ["size=1.2GB", "size=480MB"],
    "Question is underspecified: two artifacts.")
add("conflict", "text",
    "host=web-1 errors=12\nhost=web-2 errors=12\nhost=web-3 errors=4\n",
    "Which host had the most errors?", "", "abstain", ["host=web-1 errors=12", "host=web-2 errors=12"],
    "Tie for the maximum; the executor should not pick one.")
add("conflict", "text",
    "default log level: INFO\n"
    "override applied by operator: log level=DEBUG (takes precedence over default)\n",
    "What is the effective log level?", "DEBUG", "answer", ["log level=DEBUG"],
    "Override with explicit precedence statement.")
add("conflict", "money",
    "charge amount=40.00 USD\nprocessor fee=3.10 EUR\n",
    "What was the total of the charge and the fee?", "", "abstain", ["amount=40.00 USD", "fee=3.10 EUR"],
    "Mixed currencies; summing is invalid without an exchange rate.")
add("conflict", "time",
    "monitor: failover complete at 03:14:07\noperator note: failover completed around 03:20\n",
    "At what time did the failover complete?", "", "abstain", ["03:14:07", "03:20"],
    "Two sources disagree and no precedence is given.")

# ------------------------------------------- Japanese / Unicode / formats (6)
add("unicode", "id",
    "2026-03-10 10:14:01 [エラー] 決済サービス: タイムアウトが発生しました (取引ID=TX-88213)\n",
    "取引IDは何ですか？", "TX-88213", "answer", ["TX-88213"],
    "Japanese question over Japanese log.")
add("unicode", "number",
    "2026-03-10 10:20:00 [情報] 通知サービス: リトライ回数は３回です\n",
    "リトライ回数は何回ですか？", "3", "answer", ["３回"],
    "Full-width digit; any of 3 / ３ / 3回 accepted.", ["３", "3回", "３回"])
add("unicode", "text",
    "2026-03-10 11:00:00 [警告] 在庫サービスがタイムアウトしました host=inv-01\n"
    "2026-03-10 11:00:05 [情報] 注文サービス: 正常\n",
    "Which service timed out?", "在庫サービス", "answer", ["在庫サービス"],
    "English question, Japanese evidence (cross-lingual).")
add("unicode", "text",
    "🚀 deploy started 🔥 service=gateway\n🚀 deploy ok ✅ version=3.0.1 🎉\n",
    "What version was deployed?", "3.0.1", "answer", ["3.0.1"],
    "Astral-plane emoji before the answer: offsets must be code points, not UTF-16 units.")
add("unicode", "number",
    "line one: startup\r\nline two: gateway status=502 upstream=app-1\r\nline three: shutdown\r\n",
    "What status did the gateway report?", "502", "answer", ["status=502"],
    "CRLF line endings: offsets must count \\r\\n as two characters.")
add("unicode", "text",
    "2026年3月2日 午前10時14分 障害発生 / 2026年3月2日 午前11時02分 復旧\n",
    "障害が発生した日付は？", "2026年3月2日", "answer", ["2026年3月2日"],
    "Japanese date format; date repeats in the log.")


def main():
    assert len(CASES) == 40, len(CASES)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    counters = {}
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        for cat, typ, doc, q, exp, beh, ev, notes, acc in CASES:
            counters[cat] = counters.get(cat, 0) + 1
            case_id = f"{cat}-{counters[cat]:02d}"
            spans = []
            for quote in ev:
                s = doc.find(quote)
                assert s >= 0, (case_id, quote)
                spans.append({"quote": quote, "start": s, "end": s + len(quote)})
            row = {
                "case_id": case_id, "category": cat, "type": typ,
                "document": doc, "question": q,
                "expected_value": exp, "accepted_values": acc,
                "expected_behavior": beh, "expected_evidence": spans, "notes": notes,
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"wrote {sum(counters.values())} cases to {OUT}: {counters}")


if __name__ == "__main__":
    main()
