"""抽取内核与混淆矩阵测试（T8 / T11）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hospital_handover.model.kernel import judge

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "tests" / "gold" / "cases.jsonl"
REPORTS = ROOT / "reports"


@pytest.fixture(scope="module")
def cases():
    return [json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_v2_meets_threshold(cases):
    tp = fp = fn = 0
    for c in cases:
        v = judge(c["input"], version="v2")
        exp = c["expected_verdict"]
        if c["is_negative"]:
            if v.verdict != "拒判":
                fp += 1
        else:
            if v.verdict == "拒判":
                fn += 1
            elif v.verdict == exp:
                tp += 1
            else:
                fp += 1
                fn += 1
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    assert precision >= 0.90, f"precision={precision}"
    assert recall >= 0.85, f"recall={recall}"


def test_all_negative_cases_rejected(cases):
    for c in cases:
        if c["is_negative"]:
            v = judge(c["input"], version="v2")
            assert v.rejected, f"{c['case_id']} 负样本未被拒判：{v.verdict}"


def test_counter_example_not_restored():
    v = judge({
        "facility_name": "东楼男卫", "state_word": "已复位未试运行",
        "raw_text": "东楼男卫已复位未试运行", "occurred_at": "2026-11-22T07:00:00Z",
        "reference_time": "2026-11-22T08:00:00Z",
    }, version="v2")
    assert v.verdict == "处置中"


def test_workorder_done_unconfirmed_rejected():
    v = judge({
        "facility_name": "东楼男卫", "state_word": "已完成",
        "raw_text": "工单已完成，口径未确认", "occurred_at": "2026-11-22T07:00:00Z",
        "reference_time": "2026-11-22T08:00:00Z",
    }, version="v2")
    assert v.rejected


def test_reports_generated_with_three_numbers():
    for name in ("gold-matrix.json", "gold-matrix-v2.json"):
        path = REPORTS / name
        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert {"precision", "recall", "reject_rate"} <= set(data)
        assert data["precision"] >= 0.90 and data["recall"] >= 0.85
    assert (REPORTS / "gold-matrix.md").exists()
    assert (REPORTS / "errors-v1.md").exists()


def test_v2_recall_not_worse_than_v1():
    v1 = json.loads((REPORTS / "gold-matrix.json").read_text(encoding="utf-8"))
    v2 = json.loads((REPORTS / "gold-matrix-v2.json").read_text(encoding="utf-8"))
    assert v2["recall"] >= v1["recall"]
    assert v2["precision"] >= v1["precision"]
