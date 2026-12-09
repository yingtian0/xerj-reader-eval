import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import evaluate as ev  # noqa: E402

DATASET = pathlib.Path(__file__).resolve().parent.parent / "datasets" / "synthetic_logs.jsonl"


def test_dataset_shape():
    cases = ev.load_cases(DATASET)
    counts = {}
    for c in cases:
        counts[c["category"]] = counts.get(c["category"], 0) + 1
    assert counts == {"simple": 10, "multi": 8, "missing": 8, "conflict": 8, "unicode": 6}
    assert all(len(c["question"]) <= 300 for c in cases)       # API limit
    assert any(ord(ch) > 0xFFFF for c in cases for ch in c["document"])  # astral coverage
    assert any("\r\n" in c["document"] for c in cases)


def test_norm_equivalences():
    assert ev.norm("1,284.50 USD") == ev.norm("1284.5 USD")
    assert ev.norm("３回") == ev.norm("3回")
    assert ev.norm("Yes") == "yes"
    assert ev.norm("12345678") != ev.norm("12345679")


def test_id_dict_value_is_compared_by_payload():
    case = {"expected_value": "TX-88213", "accepted_values": []}
    body = {"value": {"kind": "other", "value": "TX-88213", "checksum": None},
            "value_text": "OTHER TX-88213 (checksum FAIL)"}
    assert ev.value_correct(case, body)
    body["value"]["value"] = "TX-99999"
    assert not ev.value_correct(case, body)


def test_evidence_check_detects_utf16():
    doc = "🚀 ok version=3.0.1"
    s = doc.index("3.0.1")
    ok, sus, _ = ev.check_evidence(doc, [{"start": s, "end": s + 5, "quote": "3.0.1"}])
    assert ok and not sus
    s16 = s + 1  # one astral char before
    ok, sus, _ = ev.check_evidence(doc, [{"start": s16, "end": s16 + 5, "quote": "3.0.1"}])
    assert not ok and sus


def test_percentile_nearest_rank():
    assert ev.pctl([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    assert ev.pctl([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10


def test_mock_end_to_end(tmp_path):
    ev.main(["--mock", "--repeats", "2", "--out", str(tmp_path)])
    s = json.loads((tmp_path / "summary.json").read_text())
    assert s["meta"]["mock"] is True and "NOT MODEL OUTPUT" in s["meta"]["label"]
    o = s["overall"]
    # Seeded flaws in MockClient: 2 wrong, 1 missed, 2 false answers, 1 UTF-16 offset bug, 1 flaky case
    assert o["outcomes"] == {"correct_answer": 23, "wrong_answer": 2, "missed_answer": 1,
                             "correct_abstain": 12, "false_answer": 2}
    assert o["utf16_offset_suspects"] == 1
    assert s["stability"]["unstable_cases"] == ["multi-04"]
    for name in ("raw_responses.jsonl", "per_case.csv", "manual_review.csv"):
        assert (tmp_path / name).exists()
