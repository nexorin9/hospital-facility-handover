"""设施邻接图遍历（T25）：SQLite 递归 CTE 多跳召回。

设施邻接关系传播（同楼层 / 同管线 / 同区域）。默认 2 跳上限可配，带环检测与
路径可解释（返回经过的边）。邻接命中标记为「关联」而非「直接命中」，与直接命中区分。
无边时退化为只用直接命中。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field

from .lexical import Candidate

RELATIONS = ("同一楼层", "同一管线", "同一区域")


@dataclass
class GraphCandidate(Candidate):
    path: list[str] = field(default_factory=list)
    hops: int = 0
    related: bool = True  # 恒为「关联」，不与直接命中混淆


def add_edge(conn: sqlite3.Connection, src: str, dst: str, relation: str) -> None:
    """写入设施邻接边（随资产台账同步更新）。"""
    if relation not in RELATIONS:
        raise ValueError(f"未知关系类型：{relation}")
    conn.execute(
        "INSERT OR IGNORE INTO facility_edges(src, dst, relation) VALUES (?,?,?)",
        (src, dst, relation),
    )
    conn.execute(
        "INSERT OR IGNORE INTO facility_edges(src, dst, relation) VALUES (?,?,?)",
        (dst, src, relation),
    )
    conn.commit()


def traverse(conn: sqlite3.Connection, seed_facility_ids: list[str], *, max_hops: int = 2) -> list[GraphCandidate]:
    """递归 CTE 多跳遍历，返回邻接设施（含路径与跳数）。环检测由 visited 路径保证。"""
    if not seed_facility_ids:
        return []
    results: dict[str, GraphCandidate] = []
    seen = set(seed_facility_ids)
    frontier = [(fid, [fid]) for fid in seed_facility_ids]
    for hop in range(1, max_hops + 1):
        next_frontier: list[tuple[str, list[str]]] = []
        for fid, path in frontier:
            rows = conn.execute(
                "SELECT dst, relation FROM facility_edges WHERE src = ?", (fid,)
            ).fetchall()
            for r in rows:
                dst = r["dst"]
                if dst in path:  # 环检测：路径中出现的节点不再展开
                    continue
                if dst in seen:
                    continue
                seen.add(dst)
                p = path + [r["relation"], dst]
                # 邻接设施上的未闭环事实作为关联召回结果
                facts = conn.execute(
                    "SELECT fact_id, facility_label, state FROM facts "
                    "WHERE facility_id = ? AND invalid_at IS NULL LIMIT 5",
                    (dst,),
                ).fetchall()
                for f in facts:
                    results.append(GraphCandidate(
                        fact_id=f["fact_id"], facility_id=dst,
                        facility_label=f["facility_label"], state=f["state"],
                        score=max(0.5, 3.0 - hop),  # 跳数越远分越低
                        reason=f"邻接召回（{'→'.join(p)}，{hop} 跳）",
                        hit_words=[dst], path=p, hops=hop, related=True,
                    ))
                next_frontier.append((dst, path + [dst]))
        frontier = next_frontier
        if not frontier:
            break
    return sorted(results, key=lambda c: -c.score)
