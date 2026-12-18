"""幂等写回与回执状态机（T40）。

同批次重复提交必须返回同一回执号且不产生第二份交接记录：批次级
Idempotency-Key = sha256(handover_date|shift_id|batch_hash)，条目级 item_key 去重。
回执号是本轮闭环终点凭证，也是下一班继承的事实源。
"""

from __future__ import annotations

import json
import sqlite3

from ..models import FactResult, utcnow_iso
from .writeback import WritebackResult, batch_hash, idempotency_key

STATUS_PENDING = "pending"
STATUS_SENDING = "sending"
STATUS_RECEIPTED = "receipted"
STATUS_FAILED = "failed"
STATUS_QUEUED = "queued"


def get_cached_receipt(conn: sqlite3.Connection, idem: str) -> str | None:
    """命中幂等键 → 直接返回既有回执号，零出站请求。"""
    row = conn.execute("SELECT receipt FROM idempotency WHERE idem_key = ? AND receipt IS NOT NULL", (idem,)).fetchone()
    return row["receipt"] if row else None


def save_receipt(conn: sqlite3.Connection, idem: str, receipt: str) -> None:
    conn.execute(
        "INSERT INTO idempotency(idem_key, receipt, kind, created_at) VALUES (?,?,?,?) "
        "ON CONFLICT(idem_key) DO UPDATE SET receipt=excluded.receipt",
        (idem, receipt, "writeback", utcnow_iso()),
    )
    conn.commit()


def insert_handover(
    conn: sqlite3.Connection, *, batch_ref: str, handover_date: str, shift_id: str,
    acknowledged_by: str, received_by: str, items: list[dict], idem: str,
    status: str = STATUS_PENDING,
) -> int:
    cur = conn.execute(
        "INSERT OR IGNORE INTO handovers(batch_ref, handover_date, shift_id, acknowledged_by, "
        "received_by, items, receipt, status, retry_count, idempotency_key, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,0,?,?)",
        (batch_ref, handover_date, shift_id, acknowledged_by, received_by,
         json.dumps(items, ensure_ascii=False), None, status, idem, utcnow_iso()),
    )
    conn.commit()
    return cur.rowcount


def set_status(conn: sqlite3.Connection, batch_ref: str, status: str, *,
               receipt: str | None = None, error: str | None = None, retry_inc: bool = False) -> None:
    fields = ["status = ?"]
    params: list = [status]
    if receipt is not None:
        fields.append("receipt = ?")
        params.append(receipt)
    if error is not None:
        fields.append("last_error = ?")
        params.append(error)
    if retry_inc:
        fields.append("retry_count = retry_count + 1")
    params.append(batch_ref)
    conn.execute(f"UPDATE handovers SET {', '.join(fields)} WHERE batch_ref = ?", params)
    conn.commit()


def submit_once(
    conn: sqlite3.Connection,
    facts: list[FactResult],
    *,
    batch_ref: str, handover_date: str, shift_id: str,
    acknowledged_by: str, received_by: str,
    send: callable,  # (facts, body_ctx) -> WritebackResult
) -> WritebackResult:
    """一次幂等写回：先查幂等表，命中直接返回；否则落批次→发送→写回执。"""
    bh = batch_hash(facts)
    idem = idempotency_key(handover_date, shift_id, bh)
    cached = get_cached_receipt(conn, idem)
    if cached:
        return WritebackResult(True, cached, None, None, "命中幂等缓存，零出站请求")

    insert_handover(
        conn, batch_ref=batch_ref, handover_date=handover_date, shift_id=shift_id,
        acknowledged_by=acknowledged_by, received_by=received_by,
        items=[f.model_dump() for f in facts], idem=idem, status=STATUS_SENDING,
    )
    result = send(facts, {"batch_ref": batch_ref, "handover_date": handover_date,
                          "shift_id": shift_id, "idempotency_key": idem})
    if result.ok and result.receipt:
        save_receipt(conn, idem, result.receipt)
        set_status(conn, batch_ref, STATUS_RECEIPTED, receipt=result.receipt)
    else:
        set_status(conn, batch_ref, STATUS_FAILED, error=result.error_text or result.error_code)
    return result


def state_of(conn: sqlite3.Connection, batch_ref: str) -> str | None:
    row = conn.execute("SELECT status FROM handovers WHERE batch_ref = ?", (batch_ref,)).fetchone()
    return row["status"] if row else None
