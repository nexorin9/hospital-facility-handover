"""混合召回测试（T24 FTS5 / T25 图 / T26 向量 / T27 RRF / T28 asof / T30 intent）。"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from hospital_handover.facts.relative_time import to_iso_z
from hospital_handover.models import Fact
from hospital_handover.retrieval.asof import as_of_filter, assemble
from hospital_handover.retrieval.graph import add_edge, traverse
from hospital_handover.retrieval.intent import parse_intent
from hospital_handover.retrieval.lexical import bigrams, rebuild_index, search
from hospital_handover.retrieval.rrf import fuse
from hospital_handover.retrieval.vector import check_available, cosine, embed, search as vsearch
from hospital_handover.storage.db import connect
from hospital_handover.config import Config

NOW = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)


def make_fact(fid, facility, label, state, valid_at, *, invalid_at=None, episodes=None) -> Fact:
    return Fact(
        fact_id=fid, facility_id=facility, facility_label=label, state=state,
        state_label=state, valid_at=valid_at, invalid_at=invalid_at,
        created_at=valid_at,
        episodes=episodes or [{"episode_id": "e" + fid, "source_ref": "n.xlsx", "row_no": 3, "quote": "东楼卫生间渗水"}],
    )


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "r.db")
    yield c
    c.close()


# ---------- T24 FTS5 ----------
def test_bigrams():
    assert bigrams("东楼卫生间") == ["东楼", "楼卫", "卫生", "生间"]


def test_fts_exact_and_bigram(conn):
    facts = [make_fact("f1", "fac1", "东楼三层男卫生间", "未闭环", "2026-11-21T22:00:00Z")]
    rebuild_index(conn, facts)
    hits = search(conn, "东楼卫生间")
    assert hits
    assert any(h.fact_id == "f1" for h in hits)
    assert all(h.reason for h in hits)


def test_fts_state_filter_via_bigram(conn):
    facts = [make_fact("f1", "fac1", "东楼男卫", "停水", "2026-11-21T22:00:00Z")]
    rebuild_index(conn, facts)
    hits = search(conn, "停水")
    assert any(h.fact_id == "f1" for h in hits)


# ---------- T25 graph ----------
def test_graph_multihop_and_cycle(conn):
    facts = [make_fact("f1", "a", "A", "未闭环", "2026-11-21T22:00:00Z"),
             make_fact("f2", "b", "B", "未闭环", "2026-11-21T22:00:00Z"),
             make_fact("f3", "c", "C", "未闭环", "2026-11-21T22:00:00Z")]
    from hospital_handover.storage.db import insert_fact
    for f in facts:
        insert_fact(conn, f)
    add_edge(conn, "a", "b", "同一楼层")
    add_edge(conn, "b", "c", "同一管线")
    add_edge(conn, "c", "a", "同一区域")  # 环
    got = traverse(conn, ["a"], max_hops=3)
    ids = {c.facility_id for c in got}
    assert "b" in ids and "c" in ids
    assert all(c.related and c.path and c.hops >= 1 for c in got)


def test_graph_no_edges_degrades(conn):
    assert traverse(conn, ["a"]) == []


def test_graph_hop_limit(conn):
    from hospital_handover.storage.db import insert_fact
    insert_fact(conn, make_fact("f1", "a", "A", "未闭环", "2026-11-21T22:00:00Z"))
    insert_fact(conn, make_fact("f2", "b", "B", "未闭环", "2026-11-21T22:00:00Z"))
    insert_fact(conn, make_fact("f3", "c", "C", "未闭环", "2026-11-21T22:00:00Z"))
    add_edge(conn, "a", "b", "同一楼层")
    add_edge(conn, "b", "c", "同一楼层")
    assert {c.facility_id for c in traverse(conn, ["a"], max_hops=1)} == {"b"}
    assert "c" in {c.facility_id for c in traverse(conn, ["a"], max_hops=2)}


# ---------- T26 vector ----------
def test_vector_available_degrade():
    assert not check_available(Config()).available
    assert "降级" in check_available(Config()).reason


def test_vector_cosine_and_search():
    a, b = embed("东楼卫生间渗水"), embed("东楼卫生间停水")
    assert 0 < cosine(a, b) <= 1
    hits = vsearch({"f1": "东楼三层男卫生间渗水停水中", "f2": "门诊电梯已恢复"}, "东楼卫生间")
    assert hits and hits[0].fact_id == "f1"


def test_vector_dimension_mismatch():
    assert cosine([1.0, 0.0], [1.0, 0.0, 0.0]) == 0.0


# ---------- T27 RRF ----------
def test_rrf_manual():
    from hospital_handover.retrieval.lexical import Candidate

    lex = [Candidate("a", "", "", "", 0, "", []), Candidate("b", "", "", "", 0, "", [])]
    graph = [Candidate("b", "", "", "", 0, "", []), Candidate("c", "", "", "", 0, "", [])]
    fused = fuse({"lexical": lex, "graph": graph}, k=60)
    scores = {r.fact_id: r.score for r in fused}
    assert scores["b"] > scores["a"] and scores["b"] > scores["c"]
    assert fused[0].ranks["lexical"] == 2 and fused[0].ranks["graph"] == 1
    assert "lexical" in fused[0].contributions


def test_rrf_missing_path():
    from hospital_handover.retrieval.lexical import Candidate

    fused = fuse({"lexical": [Candidate("a", "", "", "", 0, "", [])]})
    assert len(fused) == 1 and fused[0].score > 0


# ---------- T28 asof ----------
def test_asof_boundaries():
    facts = [
        make_fact("f1", "a", "A", "未闭环", "2026-11-22T08:00:00Z"),  # 恰好等于 as_of
        make_fact("f2", "b", "B", "未闭环", "2026-11-22T09:00:00Z"),  # 未来
        make_fact("f3", "c", "C", "未闭环", "2026-11-21T22:00:00Z", invalid_at="2026-11-22T07:00:00Z"),  # 已失效
        make_fact("f4", "d", "D", "已签认", "2026-11-21T22:00:00Z"),  # 已闭环
    ]
    rows = assemble(facts, NOW)
    ids = {r.fact_id for r in rows}
    assert "f1" in ids and "f2" not in ids and "f3" not in ids and "f4" not in ids
    assert all(r.episodes for r in rows)


def test_asof_invalid_after_cutoff_kept():
    facts = [make_fact("f1", "a", "A", "未闭环", "2026-11-21T22:00:00Z", invalid_at="2026-11-23T08:00:00Z")]
    rows = assemble(facts, NOW)
    assert len(rows) == 1


# ---------- T30 intent ----------
QUESTIONS = [
    ("现在还有什么没恢复", "全院", "未闭环"),
    ("昨晚东楼是不是还没修好", "东楼", "未闭环"),
    ("三号楼卫生间现在能用吗", "三号楼", "已恢复"),
    ("全院还有哪些未闭环项", "全院", "未闭环"),
    ("东楼3F男卫现在是什么状态", "东楼", "未闭环"),
    ("查一下门诊电梯的依据", "门诊", "未闭环"),
]


@pytest.mark.parametrize("q,scope,state", QUESTIONS)
def test_intent_parsing(q, scope, state):
    it = parse_intent(q)
    assert it.facility_scope == scope
    assert it.state_scope == state
    assert it.explanation.startswith("本次理解")


def test_intent_fallback():
    it = parse_intent("")
    assert not it.understood
    assert it.facility_scope == "全院" and it.state_scope == "未闭环"
