"""只读 SQL 视图适配器（T18）。

院内常用 Oracle 视图或存储过程导出值班台账，只读账号连接。本模块用
``$LEDGER_DSN`` 以只读账号连接，按视图名取当班视图。失败模式与接口不同——
字段改名、编码非 UTF-8、只读账号无权限、连接超时，每种都给现场可读报错。

本地 SQLite 作为被测数据层（DSN 形如 ``sqlite:////abs/path.db``）。
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .base import (
    ERR_CONNECTION, ERR_ENCODING, ERR_OVERSIZE, ERR_PERMISSION,
    ERR_SCHEMA_DRIFT, ERR_TIMEOUT, build_episode_silent,
)

#: 视图列名 → Episode 字段（字段改名时按映射表落地）
COLUMN_MAP = {
    "row_no": "row_no", "shift_id": "shift_name", "shift_name": "shift_name", "area": "area",
    "facility_name": "facility_name", "event": "event", "state_word": "state_word",
    "occurred_at": "occurred_at", "reference_time": "reference_time",
}
#: 兼容别名（字段改名场景）
COLUMN_ALIASES = {
    "rn": "row_no", "shift": "shift_id", "region": "area",
    "facility": "facility_name", "description": "event", "status": "state_word",
    "occ_time": "occurred_at", "anchor": "reference_time",
}
REQUIRED_FIELDS = ("facility_name", "event")


class SqlViewError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code


@dataclass
class SqlStats:
    view: str
    rows: int = 0
    warnings: list[str] | None = None


def _dsn_to_path(dsn: str) -> Path:
    if dsn.startswith("sqlite:///"):
        return Path(dsn[len("sqlite:///"):])
    return Path(dsn)


def _decode_cell(value: Any) -> str:
    """编码非 UTF-8：读出字节后按探测结果解码，失败抛显式错误码。"""
    if isinstance(value, bytes):
        for enc in ("utf-8", "gb18030", "gbk"):
            try:
                return value.decode(enc)
            except UnicodeDecodeError:
                continue
        raise SqlViewError(ERR_ENCODING, "字段字节按 utf-8/gb18030/gbk 均无法解码")
    return "" if value is None else str(value)


def fetch_view(
    dsn: str, view: str = "duty_view", *, timeout: float = 5.0,
    max_rows: int = 10000, inject_check: Any = None,
    source_kind: str = "facility_ledger", source_ref: str | None = None,
) -> tuple[list, SqlStats]:
    """从只读视图取当班记录。

    :param inject_check: 测试替身回调，签名 ``(dsn, view, timeout, max_rows)``；
        若给出则直接调用（本地协议替身只作测试数据层），产品代码不依赖它。
    """
    if inject_check is not None:
        return inject_check(dsn, view, timeout, max_rows)

    path = _dsn_to_path(dsn)
    if not path.exists():
        raise SqlViewError(ERR_CONNECTION, f"数据库连不上（文件不存在）：{path}")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)
    except sqlite3.OperationalError as exc:
        msg = str(exc).lower()
        if "unable to open" in msg or "no such" in msg:
            raise SqlViewError(ERR_PERMISSION, f"只读账号无权限或视图不存在：{view}（{exc}）") from exc
        if "locked" in msg:
            raise SqlViewError(ERR_TIMEOUT, f"连接超时：{view}") from exc
        raise SqlViewError(ERR_CONNECTION, f"连接失败：{exc}") from exc

    try:
        # 只读校验：尝试写操作必须被拒（区分权限错误）
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS _probe (x INTEGER)")
            conn.rollback()
            raise SqlViewError(ERR_PERMISSION, "连接具备写权限，非只读账号——拒绝以读写身份取数")
        except sqlite3.OperationalError:
            pass  # 只读账号正确：写操作被拒
        except SqlViewError:
            raise

        try:
            cur = conn.execute(f"SELECT * FROM {view} LIMIT {int(max_rows)}")
        except sqlite3.OperationalError as exc:
            raise SqlViewError(ERR_PERMISSION, f"视图不存在或无权限：{view}（{exc}）") from exc
        columns = [d[0] for d in cur.description]
        stats = SqlStats(view=view, warnings=[])
        mapped: dict[str, str] = {}
        for col in columns:
            field = COLUMN_MAP.get(col) or COLUMN_ALIASES.get(col)
            if field:
                mapped[col] = field
            else:
                stats.warnings.append(f"未映射列 {col} 已忽略")
        missing = [f for f in REQUIRED_FIELDS if f not in mapped.values()]
        if missing:
            raise SqlViewError(ERR_SCHEMA_DRIFT, f"字段改名后仍缺必需列：{'、'.join(missing)}；实际列：{columns}")

        episodes = []
        for row in cur.fetchall():
            values = {mapped[col]: _decode_cell(row[i]) for i, col in enumerate(columns) if col in mapped}
            if not values.get("facility_name") or not values.get("event"):
                continue
            episodes.append(build_episode_silent(
                source_kind=source_kind, source_ref=source_ref or view,
                row_no=int(values["row_no"]) if values.get("row_no", "").isdigit() else None,
                occurred_at=values.get("occurred_at") or None,
                reference_time=values.get("reference_time") or None,
                raw_text=values["event"],
                payload={k: v for k, v in values.items() if k != "event"},
            ))
            stats.rows += 1
        return episodes, stats
    finally:
        conn.close()
