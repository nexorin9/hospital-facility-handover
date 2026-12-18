"""取数适配层骨架测试（T14）。"""

from __future__ import annotations

import pytest

from hospital_handover.ingest.base import (
    ERROR_CODES, PAYLOAD_WHITELIST, build_episode, episode_id_stable, normalize_payload,
)


def test_episode_id_stable():
    kw = dict(source_kind="duty_log_file", source_ref="n.xlsx", row_no=3,
              occurred_at=None, reference_time="2026-11-22T08:00:00Z",
              raw_text="东楼停水", payload={"area": "东楼"})
    a, b = build_episode(**kw), build_episode(**kw)
    assert a.episode_id == b.episode_id == episode_id_stable(a)
    c = build_episode(**{**kw, "raw_text": "东楼恢复"})
    assert c.episode_id != a.episode_id


def test_source_kind_validated():
    with pytest.raises(ValueError):
        build_episode(source_kind="unknown", source_ref="x", row_no=1,
                      occurred_at=None, reference_time=None, raw_text="x", payload={})


def test_error_codes_at_least_8():
    assert len(ERROR_CODES) >= 8
    assert len(set(ERROR_CODES)) == len(ERROR_CODES)


def test_payload_whitelist():
    cleaned = normalize_payload({"facility_name": "男卫", "junk_col": "x", "area": "东楼", "state_word": "停水"})
    assert cleaned == {"facility_name": "男卫", "area": "东楼", "state_word": "停水"}
    assert "junk_col" not in cleaned
    assert set(cleaned) <= set(PAYLOAD_WHITELIST)
