"""撤回与跨班继承测试（T12）。"""

from __future__ import annotations

from datetime import timedelta

import pytest

from hospital_handover.facts.withdraw import (
    ERR_READONLY_WRITE,
    inheritable,
    withdraw,
)
from hospital_handover.models import Fact

EP = {"episode_id": "e1", "source_ref": "n.xlsx", "row_no": 9, "quote": "原文"}


def fact(fid: str, state: str, *, valid_at=None, invalid_at=None, created_at=None, superseded_by=None) -> Fact:
    return Fact(
        fact_id=fid, facility_id="fac-" + fid, facility_label="设施" + fid,
        state=state, state_label=state, valid_at=valid_at,
        invalid_at=invalid_at, created_at=created_at or "2026-11-21T23:00:00Z",
        superseded_by=superseded_by, episodes=[EP],
    )


def test_withdraw_creates_new_fact_and_marks_original():
    original = fact("a", "已签认", valid_at="2026-11-22T07:00:00Z")
    r = withdraw(original, reason="接班人否认已恢复", valid_at="2026-11-22T08:30:00Z", episode_ref=EP, role="接班值班")
    assert r.ok and r.withdraw_fact is not None
    assert r.withdraw_fact.state == "撤回"
    assert r.withdraw_fact.valid_at > original.valid_at
    assert r.invalidated_id == original.fact_id
    # 原事实仍在库中（本测试只验证不物理删除的语义：返回 id 供上层写 invalid_at）


def test_readonly_role_write_denied():
    original = fact("a", "已签认", valid_at="2026-11-22T07:00:00Z")
    r = withdraw(original, reason="x", valid_at="2026-11-22T08:30:00Z", episode_ref=EP, role="物业")
    assert not r.ok and r.error_code == ERR_READONLY_WRITE


def test_inheritable_set():
    anchor = "2026-11-22T08:00:00Z"
    signed_open = fact("s1", "已签认", valid_at="2026-11-22T07:00:00Z", created_at="2026-11-22T00:00:00Z")
    signed_invalid = fact("s2", "已签认", valid_at="2026-11-22T07:00:00Z", invalid_at="2026-11-22T07:30:00Z", created_at="2026-11-22T00:00:00Z")
    open_item = fact("o1", "未闭环", valid_at="2026-11-22T06:00:00Z", created_at="2026-11-22T00:00:00Z")
    restored = fact("r1", "已恢复", valid_at="2026-11-22T07:00:00Z", created_at="2026-11-22T00:00:00Z")
    late = fact("l1", "未闭环", valid_at="2026-11-22T09:00:00Z", created_at="2026-11-22T09:00:00Z")
    got = {f.fact_id for f in inheritable([signed_open, signed_invalid, open_item, restored, late], previous_shift_anchor=anchor)}
    assert "s1" in got
    assert "o1" in got
    assert "s2" not in got  # 已签认且失效 → 不继承
    assert "r1" not in got  # 已恢复不在继承集合定义里
    assert "l1" not in got  # 越班（锚点之后写入）不继承


def test_withdraw_fact_history_preserved():
    original = fact("a", "已恢复", valid_at="2026-11-22T07:00:00Z")
    r = withdraw(original, reason="更正", valid_at="2026-11-22T08:00:00Z", episode_ref=EP, role="后勤总值班")
    assert r.ok
    assert original.state == "已恢复"  # 原对象未被改写
