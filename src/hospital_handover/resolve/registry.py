"""别名表与设施实体归一（T22）；权威主键来自资产台账同步。

别名 → facility_id 映射，权威来源是资产台账同步的 ``alias_map`` 表。
精确匹配优先，其次归一化匹配（去空格、全半角、大小写、常见错字后缀）；
归一规则写死且可解释。未命中进待确认区，不做近似猜测。
资产台账同步后别名表增量更新，历史事实的主键不被改写。
"""

from __future__ import annotations

import sqlite3

from ..models import utcnow_iso
from .aliases import facility_id_for, facility_key, normalize_mention


def sync_facilities(conn: sqlite3.Connection, facilities: list[dict]) -> int:
    """资产台账同步：设施主数据 + 别名增量写入（不改历史事实主键）。"""
    n = 0
    for fac in facilities:
        fid = str(fac.get("facility_id") or "").strip()
        if not fid:
            continue
        conn.execute(
            "INSERT OR REPLACE INTO facilities(facility_id, name, area, floor, pipeline, synced_at) "
            "VALUES (?,?,?,?,?,?)",
            (fid, str(fac.get("name") or ""), fac.get("area"), fac.get("floor"),
             fac.get("pipeline"), utcnow_iso()),
        )
        names = [fac.get("name")] + list(fac.get("aliases") or [])
        for mention in names:
            if not mention:
                continue
            key = normalize_mention(mention)
            conn.execute(
                "INSERT OR IGNORE INTO alias_map(alias_key, facility_id, raw_mention, source, confirmed, created_at) "
                "VALUES (?,?,?,?,?,?)",
                (key, fid, str(mention), "asset_ledger", 1, utcnow_iso()),
            )
            n += 1
    conn.commit()
    return n


def resolve(conn: sqlite3.Connection, mention: str, area: str = "") -> tuple[str | None, list[str]]:
    """别名归一：返回 ``(facility_id, 候选列表)``。

    精确匹配优先，其次归一化匹配（含区域剥离）。一对多时返回多个候选，
    由 :mod:`ambiguity` 层拒绝并挂起。
    """
    key = facility_key(area, mention)
    rows = conn.execute(
        "SELECT facility_id FROM alias_map WHERE alias_key = ?", (key,)
    ).fetchall()
    ids = sorted({r["facility_id"] for r in rows})
    if len(ids) == 1:
        return ids[0], ids
    if len(ids) > 1:
        return None, ids
    # 未命中权威别名表：保留占位主键（历史行为），但标记为未确认候选
    return facility_id_for(key), []


def add_alias(conn: sqlite3.Connection, alias: str, facility_id: str, *,
              source: str = "manual", confirmed: bool = True) -> None:
    """人工消歧结果写回别名表（增量，不改历史事实主键）。"""
    key = normalize_mention(alias)
    # 人工消歧是权威选择：先移除该说法的其他候选，再写入选定主键
    conn.execute("DELETE FROM alias_map WHERE alias_key = ? AND facility_id != ?", (key, facility_id))
    conn.execute(
        "INSERT INTO alias_map(alias_key, facility_id, raw_mention, source, confirmed, created_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(alias_key, facility_id) DO UPDATE SET "
        "confirmed=excluded.confirmed, raw_mention=excluded.raw_mention",
        (key, facility_id, alias, source, 1 if confirmed else 0, utcnow_iso()),
    )
    conn.commit()
