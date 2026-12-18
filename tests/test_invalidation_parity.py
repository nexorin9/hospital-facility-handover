"""作废判定与源实现对照测试（T7）。

≥12 组输入序列（跨零点、同刻竞争、反复复发、窗口不相交、同时两条相反结论），
断言本实现 ``decide_invalidation`` 与源算子转写 ``source_reference_invalidation``
给出的 invalid_at **逐条相同**。
"""

from __future__ import annotations

import pytest

from hospital_handover.facts.invalidation import (
    decide_invalidation,
    source_reference_invalidation,
    windows_overlap,
)
from hospital_handover.models import Fact

NOW = "2026-11-22T09:00:00Z"


def fact(fid: str, valid_at: str | None, invalid_at: str | None = None) -> Fact:
    return Fact(
        fact_id=fid, facility_id="fac", facility_label="东楼男卫",
        state="未闭环", state_label="未闭环", valid_at=valid_at, invalid_at=invalid_at,
        episodes=[{"episode_id": "e", "source_ref": "n.xlsx", "row_no": 1, "quote": "停水"}],
    )


# (名称, 现有事实[(id, valid_at, invalid_at)], 新事实(valid_at))
SEQUENCES = [
    ("单条更早被作废", [("a", "2026-11-21T22:00:00Z", None)], "2026-11-22T07:00:00Z"),
    ("多条更早全部作废", [("a", "2026-11-21T20:00:00Z", None), ("b", "2026-11-21T22:00:00Z", None)], "2026-11-22T07:00:00Z"),
    ("同刻竞争不作废", [("a", "2026-11-22T07:00:00Z", None)], "2026-11-22T07:00:00Z"),
    ("更晚新事实不作废旧", [("a", "2026-11-22T08:00:00Z", None)], "2026-11-22T07:00:00Z"),
    ("空时刻不参与", [("a", None, None)], "2026-11-22T07:00:00Z"),
    ("已失效不重复作废", [("a", "2026-11-21T22:00:00Z", "2026-11-22T06:00:00Z")], "2026-11-22T07:00:00Z"),
    ("跨零点昨夜", [("a", "2026-11-20T23:00:00Z", None)], "2026-11-21T22:00:00Z"),
    ("反复复发-第三次", [("a", "2026-11-21T20:00:00Z", "2026-11-21T22:00:00Z"), ("b", "2026-11-21T22:00:00Z", None)], "2026-11-22T07:00:00Z"),
    ("窗口不相交-并存", [("a", "2026-11-21T20:00:00Z", "2026-11-21T21:00:00Z")], "2026-11-22T07:00:00Z"),
    ("同时两条相反结论-取较晚", [("a", "2026-11-22T06:00:00Z", None), ("b", "2026-11-22T07:00:00Z", None)], "2026-11-22T07:30:00Z"),
    ("新事实空时刻整体跳过", [("a", "2026-11-21T22:00:00Z", None)], None),
    ("混合-部分作废", [("a", "2026-11-21T20:00:00Z", None), ("b", "2026-11-22T07:00:00Z", None), ("c", None, None)], "2026-11-22T07:30:00Z"),
    ("同刻两条均不作废", [("a", "2026-11-22T07:00:00Z", None), ("b", "2026-11-22T07:00:00Z", None)], "2026-11-22T07:00:00Z"),
    ("严格小于边界", [("a", "2026-11-22T06:59:59Z", None)], "2026-11-22T07:00:00Z"),
]


@pytest.mark.parametrize("name,existing,new_valid", SEQUENCES, ids=[s[0] for s in SEQUENCES])
def test_invalidation_parity(name, existing, new_valid):
    existing_facts = [fact(fid, v, inv) for fid, v, inv in existing]
    new_fact = fact("new", new_valid)
    mine = decide_invalidation(existing_facts, new_fact, now=NOW)
    source = source_reference_invalidation(existing_facts, new_fact, now=NOW)
    assert [(d.old_fact_id, d.invalid_at) for d in mine] == [
        (d.old_fact_id, d.invalid_at) for d in source
    ], f"序列「{name}」的 invalid_at 与源实现不一致"


def test_invalidation_sets_expired_at_and_superseded_by():
    old = fact("a", "2026-11-21T22:00:00Z")
    new = fact("new", "2026-11-22T07:00:00Z")
    d = decide_invalidation([old], new, now=NOW)[0]
    assert d.invalid_at == "2026-11-22T07:00:00Z"
    assert d.expired_at == NOW
    assert d.superseded_by == "new"


def test_windows_overlap():
    a = fact("a", "2026-11-21T20:00:00Z", "2026-11-21T23:00:00Z")
    b = fact("b", "2026-11-21T22:00:00Z", None)
    c = fact("c", "2026-11-22T06:00:00Z", None)
    assert windows_overlap(a, b)
    assert not windows_overlap(a, c)
