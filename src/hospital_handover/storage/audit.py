"""只增不改审计链。

审计链回答内审语境下「这条结论怎么来的」：事实→原始行号、模型调用元数据、
写回请求摘要与幂等键、导出清单。任何一行写入后都不被后续写入改写。
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..models import utcnow_iso


def append_audit(
    conn: sqlite3.Connection,
    *,
    category: str,
    ref_id: str,
    payload: dict[str, Any],
) -> int:
    """追加一条审计记录，返回自增 id。只 INSERT，不 UPDATE / DELETE。"""
    cur = conn.execute(
        "INSERT INTO audit_log(category, ref_id, payload, created_at) VALUES (?, ?, ?, ?)",
        (category, ref_id, json.dumps(payload, ensure_ascii=False, sort_keys=True), utcnow_iso()),
    )
    conn.commit()
    return int(cur.lastrowid)


def audit_for(conn: sqlite3.Connection, ref_id: str) -> list[dict[str, Any]]:
    """按引用 id 取出全部审计行（按 id 升序，追加顺序可见）。"""
    rows = conn.execute(
        "SELECT id, category, ref_id, payload, created_at FROM audit_log "
        "WHERE ref_id = ? ORDER BY id ASC",
        (ref_id,),
    ).fetchall()
    return [
        {
            "id": row["id"],
            "category": row["category"],
            "ref_id": row["ref_id"],
            "payload": json.loads(row["payload"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def all_audit(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """导出整条审计链（供审计包打包）。"""
    rows = conn.execute(
        "SELECT id, category, ref_id, payload, created_at FROM audit_log ORDER BY id ASC"
    ).fetchall()
    return [
        {
            "id": row["id"],
            "category": row["category"],
            "ref_id": row["ref_id"],
            "payload": json.loads(row["payload"]),
            "created_at": row["created_at"],
        }
        for row in rows
    ]
