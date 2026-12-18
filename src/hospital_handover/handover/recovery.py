"""写回失败恢复（T41）：待写回队列 + 事务边界不静默改数据。

写回超时或 5xx 时，事实账不能被写回失败污染：状态留在待写回队列并记重试次数。
4xx 鉴权错不重试、直接报配置错误并提示检查 ITSM_API_TOKEN。
"""

from __future__ import annotations

import sqlite3

from .idempotent import (
    STATUS_FAILED, STATUS_QUEUED, STATUS_SENDING, get_cached_receipt,
    insert_handover, set_status,
)

RETRYABLE = ("E_WRITEBACK_NETWORK", "E_HTTP_500", "E_HTTP_502", "E_HTTP_503", "E_HTTP_504", "E_TIMEOUT")
MAX_RETRIES = 2


def enqueue_failed(conn: sqlite3.Connection, batch_ref: str, *, error: str) -> bool:
    """失败批次入队并记错误码；可重试错误递增重试计数。"""
    row = conn.execute("SELECT retry_count FROM handovers WHERE batch_ref = ?", (batch_ref,)).fetchone()
    if row is None:
        return False
    set_status(conn, batch_ref, STATUS_QUEUED, error=error, retry_inc=error in RETRYABLE)
    return True


def should_retry(conn: sqlite3.Connection, batch_ref: str) -> bool:
    row = conn.execute(
        "SELECT retry_count, last_error FROM handovers WHERE batch_ref = ?", (batch_ref,)
    ).fetchone()
    if row is None or row["retry_count"] is None:
        return False
    return row["retry_count"] < MAX_RETRIES and (row["last_error"] or "") in RETRYABLE


def replay_queue(conn: sqlite3.Connection, *, send: callable) -> list[str]:
    """按批次幂等键重放队列；命中幂等缓存直接写回执，零出站。"""
    rows = conn.execute(
        "SELECT batch_ref, handover_date, shift_id, acknowledged_by, received_by, items, idempotency_key "
        "FROM handovers WHERE status = ? ORDER BY created_at",
        (STATUS_QUEUED,),
    ).fetchall()
    done = []
    for r in rows:
        cached = get_cached_receipt(conn, r["idempotency_key"])
        if cached:
            set_status(conn, r["batch_ref"], "receipted", receipt=cached)
            done.append(r["batch_ref"])
            continue
        if not should_retry(conn, r["batch_ref"]):
            continue
        result = send(None, {"batch_ref": r["batch_ref"], "idempotency_key": r["idempotency_key"]})
        if result.ok and result.receipt:
            from .idempotent import save_receipt

            save_receipt(conn, r["idempotency_key"], result.receipt)
            set_status(conn, r["batch_ref"], "receipted", receipt=result.receipt)
            done.append(r["batch_ref"])
        else:
            enqueue_failed(conn, r["batch_ref"], error=result.error_code or "unknown")
    return done


def config_error_no_retry(error_code: str) -> bool:
    """4xx 鉴权错不重试。"""
    return error_code in ("E_HTTP_401", "E_HTTP_403", "E_WRITEBACK_CONFIG")
