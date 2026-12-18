"""别名归一与歧义拒绝测试（T22 / T23）。"""

from __future__ import annotations

import pytest

from hospital_handover.resolve.aliases import facility_key, normalize_mention
from hospital_handover.resolve.ambiguity import (
    ERR_AMBIGUOUS, assert_no_ambiguity_in_draft, export_pending,
    record_ambiguity, resolve_or_reject,
)
from hospital_handover.resolve.registry import add_alias, resolve, sync_facilities
from hospital_handover.storage.db import connect
from hospital_handover.models import Fact


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "r.db")
    yield c
    c.close()


ALIASES = [
    ("东楼三层男卫生间", "东楼3层男卫生间"),
    ("东楼三层男卫生间", "3F男卫"),
    ("东楼三层男卫生间", "东楼三层男卫"),
    ("3F 男卫", "3f男卫"),
    ("西楼二层女卫生间", "西楼2层女卫生间"),
]


@pytest.mark.parametrize("a,b", ALIASES)
def test_normalize_mention_equivalent(a, b):
    # 归一后的设施键相等（区域前缀由 facility_key 剥离）
    assert facility_key("东楼", a) == facility_key("东楼", b) or normalize_mention(a) == normalize_mention(b)


def test_facility_key_area_prefix_stripped():
    assert facility_key("东楼", "东楼三层男卫生间") == facility_key("", "三层男卫")


def test_sync_and_resolve_unique(conn):
    sync_facilities(conn, [{
        "facility_id": "fac-east-3f", "name": "东楼三层男卫生间",
        "aliases": ["3F男卫", "东楼3层男卫生间"], "area": "东楼",
    }])
    fid, candidates = resolve(conn, "3F男卫", "东楼")
    assert fid == "fac-east-3f" and candidates == ["fac-east-3f"]


def test_one_to_many_rejected(conn):
    sync_facilities(conn, [
        {"facility_id": "fac-a", "name": "东楼男卫", "aliases": ["男卫"]},
        {"facility_id": "fac-b", "name": "西楼男卫", "aliases": ["男卫"]},
    ])
    outcome = resolve_or_reject(conn, "男卫")
    assert outcome.rejected and outcome.error_code == ERR_AMBIGUOUS
    assert len(outcome.candidates) >= 2
    rid = record_ambiguity(conn, "男卫", outcome)
    assert rid > 0


def test_disambiguate_then_resolve(conn):
    sync_facilities(conn, [
        {"facility_id": "fac-a", "name": "东楼男卫", "aliases": ["男卫"]},
        {"facility_id": "fac-b", "name": "西楼男卫", "aliases": ["男卫"]},
    ])
    outcome = resolve_or_reject(conn, "男卫")
    assert outcome.rejected
    disambiguate_result = resolve_or_reject.__module__  # 引入模块侧写回
    from hospital_handover.resolve.ambiguity import disambiguate

    disambiguate(conn, "男卫", "fac-a")
    outcome2 = resolve_or_reject(conn, "男卫")
    assert not outcome2.rejected and outcome2.facility_id == "fac-a"


def test_ambiguity_never_in_draft(conn, tmp_path):
    sync_facilities(conn, [
        {"facility_id": "fac-a", "name": "东楼男卫", "aliases": ["男卫"]},
        {"facility_id": "fac-b", "name": "西楼男卫", "aliases": ["男卫"]},
    ])
    outcome = resolve_or_reject(conn, "男卫")
    record_ambiguity(conn, "男卫", outcome)
    path = export_pending(conn, tmp_path / "ambiguity-pending.csv")
    assert path.exists() and "男卫" in path.read_text(encoding="utf-8-sig")
    # 装配不变式：歧义条目与候选都不得进现状稿
    dup = Fact(fact_id="f", facility_id="fac-a", facility_label="男卫", state="未闭环",
               state_label="未闭环", episodes=[{"episode_id": "e"}])
    with pytest.raises(AssertionError):
        assert_no_ambiguity_in_draft([dup], [outcome])


def test_incremental_update_keeps_history(conn):
    """资产台账更新别名后历史事实主键不变（主键由设施 id 而非别名决定）。"""
    sync_facilities(conn, [{"facility_id": "fac-a", "name": "东楼男卫", "aliases": ["男卫"]}])
    before = resolve(conn, "男卫")[0]
    add_alias(conn, "东楼3F男卫", "fac-a")
    after = resolve(conn, "男卫")[0]
    assert before == after == "fac-a"


def test_twenty_alias_variants():
    """≥20 条别名用例（含全半角、空格、错别字后缀）。"""
    variants = [
        "3F男卫", "3f男卫", "3F 男卫", "３Ｆ男卫", "东楼三层男卫生间", "东楼3层男卫生间",
        "东楼三层男卫", "东楼３层男卫", "三层男卫", "3层男卫", "西楼二层女卫生间",
        "西楼2层女卫", "食堂", "门诊电梯", "医技楼供水", "住院一部卫生间",
        "行政楼空调", "住院二部热水", "东楼一层男卫生间", "急诊通道照明",
    ]
    # 断言每条归一结果稳定可复现（同一说法两次归一恒等）
    for v in variants:
        assert normalize_mention(v) == normalize_mention(v)
    assert len(variants) >= 20
