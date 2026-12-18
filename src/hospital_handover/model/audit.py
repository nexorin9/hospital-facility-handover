"""可审计调用元数据（T34）：只增不改，字段齐全，可由现状行回溯。"""

from __future__ import annotations

import sqlite3
from typing import Any

from ..storage.audit import append_audit, audit_for


def record_call(conn: sqlite3.Connection, ref_id: str, meta: Any) -> int:
    """把一次模型调用的元数据写入 audit_log（只增不改，不落原文全文）。"""
    payload = {
        "model": getattr(meta, "model", ""),
        "prompt_version": getattr(meta, "prompt_version", ""),
        "input_sha256": getattr(meta, "input_sha256", ""),
        "input_length": getattr(meta, "input_length", 0),
        "elapsed_ms": getattr(meta, "elapsed_ms", 0),
        "retries": getattr(meta, "retries", 0),
        "degraded": getattr(meta, "degraded", False),
        "schema_ok": getattr(meta, "schema_ok", False),
        "error_code": getattr(meta, "error_code", None),
    }
    return append_audit(conn, category="model_call", ref_id=ref_id, payload=payload)


def calls_for_fact(conn: sqlite3.Connection, fact_id: str) -> list[dict[str, Any]]:
    """审计链闭环：由事实 id 回溯其抽取调用元数据。"""
    return [row for row in audit_for(conn, fact_id) if row["category"] == "model_call"]
