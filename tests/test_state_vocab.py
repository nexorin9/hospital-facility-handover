"""状态三词口径映射测试（T10）：≥20 条映射 + ≥5 条反例 + ≥4 条冲突裁决。"""

from __future__ import annotations

import pytest

from hospital_handover.facts.state_vocab import (
    is_counter_example,
    map_word,
    pending_items,
    resolve_conflict,
)

MAPPINGS = [
    ("未闭环", "未闭环"), ("停水中", "未闭环"), ("故障", "未闭环"), ("渗水", "未闭环"),
    ("积水", "未闭环"), ("报警", "未闭环"), ("中断", "未闭环"), ("黑屏", "未闭环"),
    ("已派单", "已派单"), ("已接单", "已派单"), ("已报修", "已派单"), ("已报设备科", "已派单"),
    ("已通知设备科", "已派单"), ("处置中", "处置中"), ("处理中", "处置中"), ("维修中", "处置中"),
    ("抢修中", "处置中"), ("已联系", "处置中"), ("已排查", "处置中"), ("已封堵", "处置中"),
    ("已处置", "已处置"), ("维修完成", "已处置"), ("已完工", "已处置"), ("已更换", "已处置"),
    ("已恢复", "已恢复"), ("恢复正常", "已恢复"), ("复检通过", "已恢复"),
    ("通水试验合格", "已恢复"), ("供水正常", "已恢复"), ("已签认", "已签认"),
]


@pytest.mark.parametrize("word,expected", MAPPINGS)
def test_state_mappings(word, expected):
    state, _, _ = map_word(word)
    assert state == expected, f"{word} 应映射 {expected}"


def test_workorder_done_maps_to_disposed_not_restored():
    state, confirmed, basis = map_word("已完成")
    assert state == "已处置"
    assert not confirmed
    assert "待确认" in basis


COUNTERS = [
    "已复位未试运行", "已修好待观察", "已恢复待确认", "未做通水试验",
    "已封堵待观察",
]


@pytest.mark.parametrize("text", COUNTERS)
def test_counter_examples_not_restored(text):
    assert is_counter_example(text)


CONFLICTS = [
    ("未闭环", "已恢复", "已恢复"),
    ("处置中", "已派单", "处置中"),
    ("已签认", "已恢复", "已签认"),
    ("已处置", "处置中", "已处置"),
]


@pytest.mark.parametrize("a,b,winner", CONFLICTS)
def test_conflict_resolution(a, b, winner):
    got, reason = resolve_conflict(a, b)
    assert got == winner
    assert "冲突" in reason


def test_pending_list_contains_unconfirmed():
    pending = pending_items()
    assert any(m.word == "已完成" for m in pending)


def test_unknown_word_pending():
    state, confirmed, _ = map_word("某自建状态词")
    assert state is None and not confirmed
