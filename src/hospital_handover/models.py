"""核心数据模型。

字段口径见 ``spec.md``「最小数据格式与字段要求」：

* :class:`Episode` —— 三条取数路（只读 SQL 视图 / 文件投递 / 正式 REST）共同的内部结构；
  ``episode_id = sha256(source_kind|source_ref|row_no|content_hash)`` 作幂等去重键。
* :class:`Fact` —— 带有效期窗口（``valid_at`` / ``invalid_at`` / ``expired_at``）与出处链
  （``episodes[]`` 回指原始行号与原文）的状态事实。旧事实**作废而非删除**。
* :class:`FactResult` —— 现状稿的一行，形状对齐检索服务的 FactResult DTO。

时序字段的口径（``valid_at`` 事实成立时刻、``invalid_at`` 事实不再成立时刻、
``expired_at`` 事实被作废的时刻、``reference_time`` 产出该事实的班次锚点）
与源产品实体边上的同名字段一一对应。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

#: 取数形态归一后的来源类别
SOURCE_KINDS = ("work_order", "facility_ledger", "duty_log_file", "inspection_file")

#: 状态三词口径（交接语境）：已处置（维修动作做完）≠ 已恢复（已试运行可服务）≠ 已签认（双方确认交接）
STATE_LABELS = {
    "未闭环": "未闭环",
    "已派单": "已派单",
    "处置中": "处置中",
    "已处置": "已处置（未试运行）",
    "已恢复": "已恢复",
    "已签认": "已签认",
}

#: 现状稿收录的状态：未闭环 / 已派单 / 处置中 / 已处置。
#: 「已处置」仍需交接——维修动作做完不等于已试运行可服务；只有「已恢复」「已签认」才不进货。
DRAFT_STATES = ("未闭环", "已派单", "处置中", "已处置")


def sha256_hex(*parts: str) -> str:
    """按 ``|`` 连接各段后取 sha256 十六进制摘要。"""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def utcnow_iso() -> str:
    """当前 UTC 时刻，ISO-8601 带 ``Z``。"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Episode(BaseModel):
    """一条外部记录归一后的内部结构（三条取数路产出同一形状）。"""

    episode_id: str
    source_kind: str
    source_ref: str
    row_no: int | None = None
    occurred_at: str | None = None
    reference_time: str | None = None
    raw_text: str
    payload: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def build(
        cls,
        *,
        source_kind: str,
        source_ref: str,
        row_no: int | None,
        occurred_at: str | None,
        reference_time: str | None,
        raw_text: str,
        payload: dict[str, Any] | None = None,
    ) -> "Episode":
        """按统一规则生成 :attr:`episode_id`（同源同行同内容恒等，内容不同必不同）。"""
        payload = payload or {}
        content_hash = sha256_hex(raw_text, json.dumps(payload, ensure_ascii=False, sort_keys=True))
        episode_id = sha256_hex(source_kind, source_ref, str(row_no), content_hash)
        return cls(
            episode_id=episode_id,
            source_kind=source_kind,
            source_ref=source_ref,
            row_no=row_no,
            occurred_at=occurred_at,
            reference_time=reference_time,
            raw_text=raw_text,
            payload=payload,
        )


class FacilityState(BaseModel):
    """模型/规则抽取的结构化输出：一条「设施—事件—起止—处置—是否恢复」候选。

    模型不产出自由文本，只产出这些字段；``evidence`` 必须引用 ``Episode.raw_text``
    的原文片段（不允许模型自造原文）。本对象是**候选事实**，不推进任何业务状态。
    """

    facility_id: str | None = None
    raw_mention: str
    event: str = ""
    state_word: str
    valid_at: str | None = None
    invalid_at: str | None = None
    unresolved_time: bool = False
    alias_candidates: list[str] = Field(default_factory=list)
    evidence: str = ""


class Fact(BaseModel):
    """一条状态事实：设施在某个时间窗内的状态，带出处链。"""

    fact_id: str
    facility_id: str
    facility_label: str
    state: str
    state_label: str
    valid_at: str | None = None
    invalid_at: str | None = None
    expired_at: str | None = None
    reference_time: str | None = None
    episodes: list[dict[str, Any]] = Field(default_factory=list)
    superseded_by: str | None = None
    unresolved_time: bool = False
    created_at: str = Field(default_factory=utcnow_iso)

    @property
    def is_open(self) -> bool:
        """是否仍是当前结论（未被更新的事实推翻）。"""
        return self.invalid_at is None and self.superseded_by is None


class FactResult(BaseModel):
    """现状稿的一行：设施 + 状态 + 起止 + 出处。

    字段名与检索服务 FactResult DTO 对齐（``valid_at`` / ``invalid_at`` / ``created_at`` /
    ``expired_at`` / ``episodes[]``）；``source_node_uuid`` / ``target_node_uuid`` 在源产品里
    是图两端的节点，本产品事实只有设施一端，故 ``target_node_uuid`` 取设施主键，
    ``source_node_uuid`` 取出处记录（episode_id）。
    """

    fact_id: str
    facility_id: str
    facility_label: str
    state: str
    state_label: str
    valid_at: str | None = None
    invalid_at: str | None = None
    created_at: str
    expired_at: str | None = None
    source_node_uuid: str
    target_node_uuid: str
    episodes: list[dict[str, Any]] = Field(default_factory=list)

    @property
    def primary_episode(self) -> dict[str, Any] | None:
        """主出处（最早的一条），用于回指原始单据行号。"""
        return self.episodes[0] if self.episodes else None


class HandoverBatch(BaseModel):
    """一批交接签认（写回工单系统的请求体）。"""

    batch_ref: str
    handover_date: str
    shift_id: str
    acknowledged_by: str
    received_by: str
    items: list[dict[str, Any]] = Field(default_factory=list)
    degraded: bool = False
