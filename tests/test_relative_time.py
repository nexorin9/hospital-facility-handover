"""相对时间解析测试（T9）：≥15 条用例，含跨零点、模糊表达、错误锚点。

底线：解析不出就 unresolved_time 挂起，绝不猜。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from hospital_handover.facts.relative_time import (
    cn_number,
    parse_reference_time,
    resolve_relative,
    to_iso_z,
)

ANCHOR = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)  # 早班锚点

# (表达, 是否可解析, 期望 ISO 时刻)
CASES = [
    ("昨夜十点东楼停水", True, "2026-11-21T22:00:00Z"),
    ("昨晚八点维修", True, "2026-11-21T20:00:00Z"),
    ("今早七点恢复", True, "2026-11-22T07:00:00Z"),
    ("早上七点恢复", True, "2026-11-22T07:00:00Z"),
    ("凌晨两点停水", True, "2026-11-22T02:00:00Z"),
    ("傍晚六点停水", True, "2026-11-21T18:00:00Z"),
    ("晚上八点恢复", True, "2026-11-21T20:00:00Z"),
    ("交班前已完成", True, "2026-11-22T08:00:00Z"),
    ("今夜十点计划停水", True, "2026-11-21T22:00:00Z"),
    ("昨儿十点停水", True, "2026-11-21T22:00:00Z"),
    ("昨夜一点停水", False, None),   # 夜间 1-5 点挂起
    ("昨夜三点停水", False, None),
    ("前些天停水", False, None),      # 模糊表达挂起
    ("时间记不清", False, None),
    ("具体时刻不详", False, None),
    ("这是一条没有任何时间词的记录", False, None),
]


@pytest.mark.parametrize("text,resolvable,expected", CASES)
def test_relative_cases(text, resolvable, expected):
    m = resolve_relative(text, ANCHOR)
    if resolvable:
        assert not m.unresolved and m.valid_at is not None
        assert to_iso_z(m.valid_at) == expected
    else:
        assert m.unresolved and m.valid_at is None
        assert m.note  # 给出可读的挂起原因


def test_cross_midnight_previous_day():
    m = resolve_relative("昨夜十点停水", ANCHOR)
    assert m.valid_at.date().isoformat() == "2026-11-21"  # 落在上一自然日


def test_missing_anchor_hangs():
    m = resolve_relative("昨夜十点停水", None)
    assert m.unresolved and m.valid_at is None


def test_parse_reference_time_iso_conventions():
    assert to_iso_z(parse_reference_time("2026-11-22T08:00:00Z")) == "2026-11-22T08:00:00Z"
    # naive 视为 UTC
    assert to_iso_z(parse_reference_time("2026-11-22T08:00:00")) == "2026-11-22T08:00:00Z"
    assert parse_reference_time("not a time") is None


def test_cn_number():
    assert cn_number("十") == 10
    assert cn_number("十一") == 11
    assert cn_number("二十三") == 23
    assert cn_number("二") == 2
    assert cn_number("abc") is None
