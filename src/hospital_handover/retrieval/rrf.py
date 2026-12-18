"""RRF 融合排序（T27）。

三路召回按 RRF（Reciprocal Rank Fusion）融合：``score = Σ 1/(k + rank_i)``，
k 与各路权重可配（写配置不硬编码在调用处）。每条结果带各路排名与贡献分，
说清是哪一路把它排上来的；缺一路不崩，权重按剩余路归一。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .lexical import Candidate

DEFAULT_K = 60
DEFAULT_WEIGHTS = {"lexical": 1.0, "graph": 1.0, "vector": 1.0}


@dataclass
class FusedResult:
    fact_id: str
    score: float
    ranks: dict[str, int] = field(default_factory=dict)
    contributions: dict[str, float] = field(default_factory=dict)
    candidate: Candidate | None = None


def fuse(
    ranked_lists: dict[str, list[Candidate]],
    *, k: int = DEFAULT_K,
    weights: dict[str, float] | None = None,
) -> list[FusedResult]:
    """RRF 融合：缺一路时按剩余路权重归一；每条带排名与贡献分。"""
    w = {name: (weights or DEFAULT_WEIGHTS).get(name, 1.0) for name in ranked_lists}
    total_weight = sum(w.values()) or 1.0
    scores: dict[str, FusedResult] = {}
    for name, candidates in ranked_lists.items():
        for rank, cand in enumerate(candidates, start=1):
            contribution = w[name] / (k + rank)
            if cand.fact_id not in scores:
                scores[cand.fact_id] = FusedResult(
                    cand.fact_id, 0.0, candidate=cand,
                )
            fr = scores[cand.fact_id]
            fr.score += contribution
            fr.ranks[name] = rank
            fr.contributions[name] = round(contribution, 6)
            if fr.candidate is None:
                fr.candidate = cand
    # 归一化（缺一路时不崩，相对排序不变；绝对分按剩余权重缩放）
    for fr in scores.values():
        fr.score = round(fr.score * total_weight, 6)
    return sorted(scores.values(), key=lambda r: (-r.score, r.fact_id))
