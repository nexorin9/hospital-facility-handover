"""取数适配层契约（T14）。

三条取数路（只读 SQL 视图 / 文件投递 / 正式 REST）共用一套契约，统一产出
:class:`~hospital_handover.models.Episode`。``episode_id`` 在取数层生成，
作幂等去重键；错误码集中在常量表，业务侧只见 Episode。
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Protocol

from ..models import SOURCE_KINDS, Episode, sha256_hex

# 错误码常量（≥8 类）
ERR_MISSING_COLUMN = "MISSING_COLUMN"
ERR_HEADER_NOT_FOUND = "HEADER_NOT_FOUND"
ERR_ENCODING = "ENCODING_UNDECODABLE"
ERR_CONNECTION = "CONNECTION_FAILED"
ERR_PERMISSION = "PERMISSION_DENIED"
ERR_TIMEOUT = "TIMEOUT"
ERR_AUTH = "AUTH_FAILED"
ERR_NOT_FOUND = "ENDPOINT_NOT_FOUND"
ERR_FILE_UNREADABLE = "FILE_UNREADABLE"
ERR_EMPTY_SHEET = "EMPTY_INPUT"
ERR_SHIFT_ANCHOR_MISSING = "SHIFT_ANCHOR_MISSING"
ERR_SCHEMA_DRIFT = "SCHEMA_DRIFT"
ERR_OVERSIZE = "ROW_LIMIT_EXCEEDED"

ERROR_CODES = (
    ERR_MISSING_COLUMN, ERR_HEADER_NOT_FOUND, ERR_ENCODING, ERR_CONNECTION,
    ERR_PERMISSION, ERR_TIMEOUT, ERR_AUTH, ERR_NOT_FOUND, ERR_FILE_UNREADABLE,
    ERR_EMPTY_SHEET, ERR_SHIFT_ANCHOR_MISSING, ERR_SCHEMA_DRIFT, ERR_OVERSIZE,
)

#: payload 白名单：只取与设施状态判定有关的字段
PAYLOAD_WHITELIST = (
    "area", "facility_name", "state_word", "restored_flag", "recorder", "shift_name",
    "recorded_at", "occurred_at_raw", "recorded_at_raw", "work_order_no",
    "facility_id", "state_raw", "source_time", "shift_pending",
)


class Adapter(Protocol):
    """取数适配器协议：``fetch`` 产出 Episode 流。"""

    def fetch(self) -> Iterable[Episode]: ...


def normalize_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """只保留白名单字段，丢弃无关列。"""
    return {k: raw[k] for k in PAYLOAD_WHITELIST if k in raw and raw[k] not in (None, "")}


def build_episode(
    *,
    source_kind: str,
    source_ref: str,
    row_no: int | None,
    occurred_at: str | None,
    reference_time: str | None,
    raw_text: str,
    payload: dict[str, Any] | None = None,
) -> Episode:
    """Episode 归一统一入口：校验来源类别、过滤 payload、按公式生成 episode_id。"""
    if source_kind not in SOURCE_KINDS:
        raise ValueError(f"未知 source_kind：{source_kind}（必须属于 {SOURCE_KINDS}）")
    return Episode.build(
        source_kind=source_kind,
        source_ref=source_ref,
        row_no=row_no,
        occurred_at=occurred_at,
        reference_time=reference_time,
        raw_text=raw_text,
        payload=normalize_payload(payload or {}),
    )


#: 兼容别名：部分适配器历史命名
build_episode_silent = build_episode


def episode_id_stable(episode: Episode) -> str:
    """同源同行同内容恒等；内容不同必不同。"""
    content_hash = sha256_hex(
        episode.raw_text, json.dumps(episode.payload, ensure_ascii=False, sort_keys=True)
    )
    return sha256_hex(episode.source_kind, episode.source_ref, str(episode.row_no), content_hash)
