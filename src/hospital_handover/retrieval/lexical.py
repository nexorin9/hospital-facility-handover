"""FTS5 词法召回（T24）。

中文检索口径写明可解释：入库时把中文按 **bigram 切分并以空格连接**写入 FTS5
（``unicode61`` 分词器按空白切词，直接索引中文整串则子串匹配不到）；查询时同样
切 bigram，设施名精确匹配优先，其次 bigram 命中。命中理由给出「命中词 + 命中行」，
每条结果带出处，与另两路保持同一形状。
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from ..models import Fact


@dataclass
class Candidate:
    """三路召回共用的结果形状。"""

    fact_id: str
    facility_id: str
    facility_label: str
    state: str
    score: float
    reason: str
    hit_words: list[str] = field(default_factory=list)


def bigrams(text: str) -> list[str]:
    """中文 bigram 切分：相邻两字一组；单字保留。"""
    clean = "".join(ch for ch in (text or "") if not ch.isspace())
    if len(clean) <= 1:
        return [clean] if clean else []
    return [clean[i:i + 2] for i in range(len(clean) - 1)]


def _segmented(text: str) -> str:
    """把中文串切成空格分隔的 bigram，供 unicode61 分词器索引/查询。"""
    return " ".join(bigrams(text))


def rebuild_index(conn: sqlite3.Connection, facts: list[Fact]) -> int:
    """重建 FTS5 索引（索引原文 / 设施名 / 状态词，均按 bigram 分段）。"""
    conn.execute("DELETE FROM facts_fts")
    n = 0
    for f in facts:
        text = " ".join(str(e.get("quote", "")) for e in f.episodes)
        conn.execute(
            "INSERT INTO facts_fts(fact_id, text, facility_label, state_word) VALUES (?,?,?,?)",
            (f.fact_id, _segmented(text), _segmented(f.facility_label), _segmented(f.state)),
        )
        n += 1
    conn.commit()
    return n


def _match(conn: sqlite3.Connection, query: str, limit: int) -> list[sqlite3.Row]:
    """用 bigram 短语做 FTS5 MATCH，异常时返回空（不吞异常给上层，仅容错脏查询）。"""
    tokens = bigrams(query)
    if not tokens:
        return []
    or_query = " OR ".join('"' + t + '"' for t in tokens)
    try:
        return conn.execute(
            "SELECT fact_id, facility_label, state_word, "
            "snippet(facts_fts, 1, '[', ']', '…', 16) AS snip, rank "
            "FROM facts_fts WHERE facts_fts MATCH ? ORDER BY rank LIMIT ?",
            (or_query, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []


def search(conn: sqlite3.Connection, query: str, *, limit: int = 50) -> list[Candidate]:
    """词法召回：设施名精确（bigram 全覆盖）优先 → 原文 bigram 命中，给出可解释理由。"""
    if not query or not query.strip():
        return []
    q_tokens = bigrams(query)
    exact_rows = _match(conn, query, limit * 2)
    results: dict[str, Candidate] = {}
    for r in exact_rows:
        # 设施名 bigram 覆盖率作为精确命中判据
        coverage = sum(1 for t in q_tokens if t in (r["facility_label"] or "").split())
        if coverage >= max(1, len(q_tokens) // 2):
            results[r["fact_id"]] = Candidate(
                r["fact_id"], "", r["facility_label"].replace(" ", ""), r["state_word"].replace(" ", ""),
                10.0 + coverage, f"设施名命中（覆盖 {coverage}/{len(q_tokens)} 个 bigram）", q_tokens,
            )
    for r in exact_rows:
        if r["fact_id"] in results:
            continue
        hits = [t for t in q_tokens
                if t in (r["snip"] or "").split()
                or t in (r["facility_label"] or "").split()
                or t in (r["state_word"] or "").split()]
        if hits:
            results[r["fact_id"]] = Candidate(
                r["fact_id"], "", r["facility_label"].replace(" ", ""), r["state_word"].replace(" ", ""),
                5.0 + len(hits), f"原文命中词 {hits}（片段：{r['snip']}）", hits,
            )
    return sorted(results.values(), key=lambda c: (-c.score, c.fact_id))[:limit]
