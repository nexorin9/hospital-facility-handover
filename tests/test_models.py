"""数据模型契约测试（T5）。

校验 spec.md「最小数据格式与字段要求」逐项对齐：必填字段、幂等键稳定性、
状态三词口径、FactResult 形状、HandoverBatch 字段。
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from hospital_handover.models import (
    DRAFT_STATES,
    STATE_LABELS,
    Episode,
    Fact,
    FacilityState,
    FactResult,
    HandoverBatch,
    sha256_hex,
)


def test_episode_build_idempotent_key():
    kw = dict(
        source_kind="duty_log_file",
        source_ref="night.xlsx",
        row_no=12,
        occurred_at="2026-11-21T22:00:00Z",
        reference_time="2026-11-22T08:00:00Z",
        raw_text="东楼三层男卫生间停水",
        payload={"area": "东楼"},
    )
    a = Episode.build(**kw)
    b = Episode.build(**kw)
    assert a.episode_id == b.episode_id
    c = Episode.build(**{**kw, "raw_text": "东楼三层男卫生间已恢复供水"})
    assert c.episode_id != a.episode_id


def test_episode_id_formula():
    from hospital_handover.models import sha256_hex as h

    assert Episode.build(
        source_kind="work_order", source_ref="W1", row_no=1,
        occurred_at=None, reference_time=None, raw_text="x", payload={},
    ).episode_id == h("work_order", "W1", "1", h("x", "{}"))


def test_episode_requires_core_fields():
    with pytest.raises(ValidationError):
        Episode(episode_id="e", source_kind="x")  # 缺 source_ref / raw_text


def test_facility_state_fields():
    s = FacilityState(raw_mention="东楼3F男卫", state_word="已恢复", unresolved_time=False)
    assert s.facility_id is None
    assert s.alias_candidates == []
    assert s.evidence == ""


def test_fact_is_open_and_invalidated():
    base = dict(
        fact_id="f", facility_id="fac", facility_label="东楼男卫", state="未闭环",
        state_label="未闭环", episodes=[{"episode_id": "e", "source_ref": "n.xlsx", "row_no": 3, "quote": "停水"}],
    )
    open_fact = Fact(**base)
    assert open_fact.is_open
    old = Fact(**{**base, "invalid_at": "2026-11-22T08:00:00Z", "superseded_by": "f2"})
    assert not old.is_open


def test_fact_result_shape():
    fr = FactResult(
        fact_id="f", facility_id="fac", facility_label="东楼男卫", state="未闭环",
        state_label="未闭环", created_at="2026-11-22T08:00:00Z",
        source_node_uuid="e1", target_node_uuid="fac",
        episodes=[{"episode_id": "e1", "source_ref": "n.xlsx", "row_no": 3, "quote": "停水"}],
    )
    assert fr.primary_episode["row_no"] == 3
    assert fr.primary_episode["episode_id"] == "e1"


def test_handover_batch_fields():
    b = HandoverBatch(
        batch_ref="B1", handover_date="2026-11-22", shift_id="night",
        acknowledged_by="张三", received_by="李四", items=[{"facility_id": "fac"}],
    )
    assert b.degraded is False
    assert len(b.items) == 1


def test_state_vocab_three_words():
    assert STATE_LABELS["已处置"] == "已处置（未试运行）"
    assert "已恢复" in STATE_LABELS and "已签认" in STATE_LABELS
    assert set(DRAFT_STATES) == {"未闭环", "已派单", "处置中", "已处置"}
