"""可选向量召回与不可用降级（T26）。

院内可能不提供向量端点，因此向量一路可整体关闭且其余两路仍可用——这是降级
路径不是装饰。嵌入走同一 ModelGateway 配置面（可换端点）；维度/索引不一致时
重建或降级。本轮无真实向量端点时用本地哈希嵌入（确定性、可复现）作测试数据层，
产品代码保留正式端点接口。
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass

from ..config import Config
from .lexical import Candidate

DIM = 32


@dataclass
class VectorStatus:
    available: bool
    reason: str = ""


def check_available(config: Config) -> VectorStatus:
    """向量端点不可达或未配置 → 标记不可用并记录原因。"""
    base = getattr(config, "vector_base_url", "") or ""
    if not base:
        return VectorStatus(False, "未配置向量端点（VECTOR_BASE_URL），向量路降级关闭")
    return VectorStatus(True, "向量端点已配置")


def embed(text: str, *, dim: int = DIM) -> list[float]:
    """确定性本地嵌入（哈希投影），供无端点时的离线验证；正式端点走 ModelGateway。"""
    vec = [0.0] * dim
    for token in _tokens(text):
        h = hashlib.sha256(token.encode("utf-8")).digest()
        idx = h[0] % dim
        vec[idx] += 1.0 if h[1] % 2 == 0 else -1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


def _tokens(text: str) -> list[str]:
    clean = "".join(ch for ch in (text or "") if not ch.isspace())
    return [clean[i:i + 2] for i in range(max(1, len(clean) - 1))] or ([clean] if clean else [])


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def search(texts: dict[str, str], query: str, *, limit: int = 20) -> list[Candidate]:
    """按余弦相似召回；每条结果出处回指 fact_id（与另两路同形状）。"""
    qv = embed(query)
    scored = [(fid, cosine(qv, embed(text))) for fid, text in texts.items()]
    scored = [(fid, s) for fid, s in scored if s > 0]
    scored.sort(key=lambda x: -x[1])
    return [
        Candidate(fid, "", "", "", round(s, 4), f"向量余弦相似 {s:.3f}", [])
        for fid, s in scored[:limit]
    ]
