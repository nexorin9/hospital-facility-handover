"""状态生命周期测试（T7）：合法流转写新事实，非法转换被拒并记错误码。"""

from __future__ import annotations

import pytest

from hospital_handover.facts.lifecycle import (
    ERR_ILLEGAL_TRANSITION,
    ERR_SAME_STATE,
    can_transit,
    transit,
)
from hospital_handover.models import Fact

EP = {"episode_id": "e1", "source_ref": "n.xlsx", "row_no": 5, "quote": "已派单"}


def make_fact(state: str) -> Fact:
    return Fact(
        fact_id="f-" + state, facility_id="fac", facility_label="东楼男卫",
        state=state, state_label=state, valid_at="2026-11-21T22:00:00Z",
        episodes=[EP],
    )


@pytest.mark.parametrize("old,new", [
    ("未闭环", "已派单"), ("已派单", "处置中"), ("处置中", "已恢复"), ("已恢复", "已签认"),
])
def test_legal_transitions(old, new):
    assert can_transit(old, new)
    r = transit(make_fact(old), new_state=new, valid_at="2026-11-22T07:00:00Z", episode_ref=EP)
    assert r.ok and r.error_code is None
    assert r.new_fact.state == new
    assert r.new_fact.episodes[0]["row_no"] == 5


@pytest.mark.parametrize("old,new", [
    ("未闭环", "已恢复"), ("未闭环", "已签认"), ("已派单", "已签认"), ("已签认", "未闭环"),
])
def test_illegal_transitions(old, new):
    r = transit(make_fact(old), new_state=new, valid_at="2026-11-22T07:00:00Z", episode_ref=EP)
    assert not r.ok and r.error_code == ERR_ILLEGAL_TRANSITION
    assert r.new_fact is None


def test_same_state_noop():
    r = transit(make_fact("已派单"), new_state="已派单", valid_at="2026-11-22T07:00:00Z", episode_ref=EP)
    assert not r.ok and r.error_code == ERR_SAME_STATE


def test_new_fact_can_be_superseded_lookup():
    """流转后旧事实可由 superseded_by 反查（由 store 层写入该字段）。"""
    old = make_fact("处置中")
    r = transit(old, new_state="已恢复", valid_at="2026-11-22T07:00:00Z", episode_ref=EP)
    assert r.new_fact.fact_id != old.fact_id
    assert r.new_fact.valid_at > old.valid_at
