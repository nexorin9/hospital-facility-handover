"""SQLite 连接与持久化辅助。

本机单文件数据库：路径由配置给出（默认 ``data/handover.db``），
可整份复制给信息科归档。建表语句幂等，重复执行不产生副作用。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from ..models import Episode, Fact, utcnow_iso

SCHEMA_FILE = Path(__file__).with_name("schema.sql")

#: 当前结构版本（迁移时递增）
SCHEMA_VERSION = "1"


def connect(db_path: str | Path) -> sqlite3.Connection:
    """打开（必要时创建）本机数据库并确保结构就绪。"""
    path = Path(db_path)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    apply_schema(conn)
    return conn


def apply_schema(conn: sqlite3.Connection) -> None:
    """执行幂等建表并登记结构版本。"""
    conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )
    conn.commit()


def schema_version(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()
    return row["value"] if row else ""


def insert_episode(conn: sqlite3.Connection, episode: Episode) -> bool:
    """写入一条 Episode；已存在（episode_id 相同）时跳过。

    返回 True 表示新写入，False 表示重复跳过——同一份素材重复导入不得产生第二条记录。
    """
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO episodes
            (episode_id, source_kind, source_ref, row_no, occurred_at,
             reference_time, raw_text, payload, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            episode.episode_id,
            episode.source_kind,
            episode.source_ref,
            episode.row_no,
            episode.occurred_at,
            episode.reference_time,
            episode.raw_text,
            json.dumps(episode.payload, ensure_ascii=False, sort_keys=True),
            utcnow_iso(),
        ),
    )
    conn.commit()
    return cur.rowcount > 0


def insert_fact(conn: sqlite3.Connection, fact: Fact) -> bool:
    """写入一条事实；fact_id 相同则覆盖（同一条事实重复抽取不产生第二条）。"""
    cur = conn.execute(
        """
        INSERT OR REPLACE INTO facts
            (fact_id, facility_id, facility_label, state, state_label, valid_at, invalid_at,
             expired_at, reference_time, episodes, superseded_by, unresolved_time, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            fact.fact_id,
            fact.facility_id,
            fact.facility_label,
            fact.state,
            fact.state_label,
            fact.valid_at,
            fact.invalid_at,
            fact.expired_at,
            fact.reference_time,
            json.dumps(fact.episodes, ensure_ascii=False),
            fact.superseded_by,
            1 if fact.unresolved_time else 0,
            fact.created_at,
        ),
    )
    conn.commit()
    return cur.rowcount > 0


def load_facts(conn: sqlite3.Connection) -> list[Fact]:
    """读出全部事实（含已作废的——旧事实留在账里可回溯）。"""
    rows = conn.execute(
        "SELECT * FROM facts ORDER BY COALESCE(valid_at, '9999') ASC, facility_id ASC"
    ).fetchall()
    return [
        Fact(
            fact_id=row["fact_id"],
            facility_id=row["facility_id"],
            facility_label=row["facility_label"],
            state=row["state"],
            state_label=row["state_label"],
            valid_at=row["valid_at"],
            invalid_at=row["invalid_at"],
            expired_at=row["expired_at"],
            reference_time=row["reference_time"],
            episodes=json.loads(row["episodes"]),
            superseded_by=row["superseded_by"],
            unresolved_time=bool(row["unresolved_time"]),
            created_at=row["created_at"],
        )
        for row in rows
    ]
