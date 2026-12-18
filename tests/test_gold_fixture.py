"""金标准夹具自检（T4）：条数、负样本占比、字段齐全、case_id 唯一。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

GOLD = Path(__file__).parent / "gold" / "cases.jsonl"
REQUIRED = {
    "case_id", "input", "expected_verdict", "expected_basis",
    "is_negative", "source_ref", "annotator_role", "reviewed_by",
}


@pytest.fixture(scope="module")
def cases():
    rows = [json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    return rows


def test_case_count(cases):
    assert len(cases) >= 50


def test_negative_ratio(cases):
    neg = sum(1 for c in cases if c["is_negative"])
    assert neg / len(cases) >= 0.5


def test_required_fields_nonempty(cases):
    for c in cases:
        assert REQUIRED <= set(c), f"字段缺失：{c.get('case_id')}"
        for key in ("case_id", "expected_verdict", "expected_basis", "source_ref", "annotator_role", "reviewed_by"):
            assert str(c[key]).strip(), f"{c['case_id']} 的 {key} 为空"
        assert isinstance(c["input"], dict) and c["input"]


def test_case_id_unique(cases):
    ids = [c["case_id"] for c in cases]
    assert len(ids) == len(set(ids))


def test_six_boundary_categories_covered(cases):
    joined = " ".join(json.dumps(c, ensure_ascii=False) for c in cases)
    for token in ("unconfirmed_mapping", "ambiguity", "contradictory", "garbled", "missing_column"):
        assert token in joined, f"缺少边界类别 {token}"


def test_gold_not_written_by_generator():
    # 金标准必须人工标注：不得存在由生成器写入的痕迹文件
    assert not (Path(__file__).parent / "gold" / "GENERATED").exists()
