"""文件投递取数适配器（xlsx 方向）。

院内导出的值班日志 xlsx 的脏形态集中在表头与单元格：

* **多表头**：第 3 行是分组表头（时间 / 设施位置 / 事件与处置 / 状态判定 / 登记 / 班次），
  第 4 行才是子表头（发生时间 / 记录时间 / 区域 / 设施名称 …）；
* **合并单元格**：区域列与事件列存在纵向合并，按「首行取值」还原；
* **混排**：同一文件里混着夜班与早班两段记录，按班次列分班、以各自班次锚点为准；
* **时间形态混杂**：真 datetime、文本日期、Excel 序列号三种都出现过；
* **脏行**：整行空、半行空、超长文本、生僻字。

本模块把这些行还原成 :class:`~hospital_handover.models.Episode`——**整表不拒收**，
坏行进隔离区并计数，不静默丢行。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.datetime import CALENDAR_WINDOWS_1900, from_excel

from ..models import Episode

# ---------------------------------------------------------------------------
# 错误码：每类失败一个稳定码，现场可读
# ---------------------------------------------------------------------------

ERR_FILE_UNREADABLE = "FILE_UNREADABLE"
ERR_EMPTY_SHEET = "EMPTY_SHEET"
ERR_HEADER_NOT_FOUND = "HEADER_NOT_FOUND"
ERR_MISSING_COLUMN = "MISSING_COLUMN"
ERR_SHIFT_ANCHOR_MISSING = "SHIFT_ANCHOR_MISSING"


class IngestError(Exception):
    """取数失败：带错误码与现场信息（文件名 / 表名 / 行号 / 列名）。"""

    def __init__(self, code: str, message: str, **context: Any) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.context = context


# ---------------------------------------------------------------------------
# 列名映射：表头中文名 → 内部字段
# ---------------------------------------------------------------------------

COLUMN_FIELDS: dict[str, str] = {
    "发生时间": "occurred_at",
    "记录时间": "recorded_at",
    "区域": "area",
    "设施名称": "facility_name",
    "事件与处置情况": "event",
    "当前状态": "state_word",
    "是否恢复": "restored_flag",
    "登记人": "recorder",
    "班次": "shift_name",
}

#: 缺失即无法判断状态的必需列
REQUIRED_COLUMNS = ("设施名称", "事件与处置情况")

#: 中文班次名 → 班次锚点（班次开始时刻）
_SHIFT_PATTERN = re.compile(
    r"(?P<name>[一-鿿]{1,4}班)\s*"
    r"(?P<start>\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})"
    r"\s*[—\-~－–至到]+\s*"
    r"(?P<end>\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2})"
)

_TEXT_TIME_PATTERNS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d",
    "%m月%d日 %H:%M",
)


@dataclass
class IngestStats:
    """一次取数的现场统计（写进导入清单，便于核对「有没有少读行」）。"""

    source_ref: str
    rows_seen: int = 0
    episodes: int = 0
    skipped_empty_rows: int = 0
    dirty_rows: int = 0
    isolated_rows: list[dict[str, Any]] = field(default_factory=list)

    def isolate(self, row_no: int, reason: str, detail: str) -> None:
        self.isolated_rows.append({"row_no": row_no, "reason": reason, "detail": detail})
        self.dirty_rows += 1


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------


def to_iso_z(value: datetime) -> str:
    """naive 视为 UTC，统一输出 ISO-8601 带 ``Z``。"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_datetime(value: Any) -> tuple[str | None, str | None]:
    """把单元格里的时刻归一为 ISO-8601。

    返回 ``(iso_utc, 原文)``：解析不出时 iso 为 ``None``，原文保留在 payload 里，
    绝不用「猜一个时间」的方式补齐。
    """
    if value is None:
        return None, None
    if isinstance(value, datetime):
        return to_iso_z(value), value.isoformat()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return to_iso_z(from_excel(value, epoch=CALENDAR_WINDOWS_1900)), str(value)
        except (ValueError, OverflowError):
            return None, str(value)
    text = str(value).strip()
    if not text:
        return None, None
    for pattern in _TEXT_TIME_PATTERNS:
        try:
            return to_iso_z(datetime.strptime(text, pattern)), text
        except ValueError:
            continue
    return None, text


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _detect_header(worksheet) -> tuple[int, dict[str, int]]:
    """找出子表头行与「中文列名 → 列号」映射。"""
    best_row, best_map, best_score = 0, {}, 0
    for row_idx in range(1, min(worksheet.max_row, 15) + 1):
        mapping: dict[str, int] = {}
        for col_idx in range(1, worksheet.max_column + 1):
            text = _cell_text(worksheet.cell(row=row_idx, column=col_idx).value)
            if text in COLUMN_FIELDS and text not in mapping:
                mapping[text] = col_idx
        if len(mapping) > best_score:
            best_row, best_map, best_score = row_idx, mapping, len(mapping)
    if best_score < 5:
        raise IngestError(
            ERR_HEADER_NOT_FOUND,
            "未能识别表头行（按已知列名匹配到的列不足 5 个）",
            source_ref=worksheet.title,
            matched_columns=best_score,
        )
    missing = [name for name in REQUIRED_COLUMNS if name not in best_map]
    if missing:
        raise IngestError(
            ERR_MISSING_COLUMN,
            f"缺少必需列：{'、'.join(missing)}",
            source_ref=worksheet.title,
            missing_columns=missing,
        )
    return best_row, best_map


def _vertical_merge_values(worksheet) -> dict[tuple[int, int], str]:
    """纵向合并单元格还原：非首行单元格取合并区首行的值。"""
    restored: dict[tuple[int, int], str] = {}
    for rng in worksheet.merged_cells.ranges:
        if rng.min_col != rng.max_col or rng.min_row == rng.max_row:
            continue  # 横向合并不还原：表头组名会被误当成数据
        origin = _cell_text(worksheet.cell(row=rng.min_row, column=rng.min_col).value)
        if not origin:
            continue
        for row_idx in range(rng.min_row + 1, rng.max_row + 1):
            restored[(row_idx, rng.min_col)] = origin
    return restored


def _parse_shift_anchors(worksheet, header_row: int) -> dict[str, datetime]:
    """从表头之上的说明行里解析「班次名 → 班次开始时刻」。"""
    anchors: dict[str, datetime] = {}
    for row_idx in range(1, header_row):
        for col_idx in range(1, worksheet.max_column + 1):
            text = _cell_text(worksheet.cell(row=row_idx, column=col_idx).value)
            if not text:
                continue
            for match in _SHIFT_PATTERN.finditer(text):
                try:
                    start = datetime.strptime(match.group("start").replace("T", " "), "%Y-%m-%d %H:%M")
                except ValueError:
                    continue
                anchors[match.group("name")] = start
    return anchors


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def read_duty_log_xlsx(path: str | Path, sheet_name: str | None = None) -> tuple[list[Episode], IngestStats]:
    """读一份值班日志 xlsx，归一为 Episode 列表。

    :returns: ``(episodes, stats)``
    """
    file_path = Path(path)
    source_ref = file_path.name
    if not file_path.exists():
        raise IngestError(ERR_FILE_UNREADABLE, "文件不存在", source_ref=source_ref, path=str(file_path))
    try:
        workbook = load_workbook(file_path, data_only=True, read_only=False)
    except Exception as exc:  # noqa: BLE001 - 现场只关心「打不开」这一类
        raise IngestError(
            ERR_FILE_UNREADABLE, f"无法打开 xlsx：{exc}", source_ref=source_ref, path=str(file_path)
        ) from exc

    try:
        worksheet = workbook[sheet_name] if sheet_name else workbook.worksheets[0]
        if worksheet.max_row < 3 or worksheet.max_column < 3:
            raise IngestError(ERR_EMPTY_SHEET, "工作表内容过少", source_ref=source_ref)

        header_row, column_map = _detect_header(worksheet)
        anchors = _parse_shift_anchors(worksheet, header_row)
        restored = _vertical_merge_values(worksheet)

        episodes: list[Episode] = []
        stats = IngestStats(source_ref=source_ref)

        for row_idx in range(header_row + 1, worksheet.max_row + 1):
            values: dict[str, str] = {}
            raw_values: dict[str, Any] = {}
            for header, col_idx in column_map.items():
                field_name = COLUMN_FIELDS[header]
                cell = worksheet.cell(row=row_idx, column=col_idx)
                text = _cell_text(cell.value)
                if not text and (row_idx, col_idx) in restored:
                    text = restored[(row_idx, col_idx)]
                values[field_name] = text
                raw_values[field_name] = cell.value

            stats.rows_seen += 1

            if not any(values.values()):
                stats.skipped_empty_rows += 1
                continue

            facility_name = values.get("facility_name", "")
            event_text = values.get("event", "")
            if not facility_name:
                stats.isolate(row_idx, ERR_MISSING_COLUMN, "设施名称为空，无法绑定设施主键")
                continue
            if not event_text:
                stats.isolate(row_idx, ERR_MISSING_COLUMN, "事件与处置情况为空，无原文可作依据")
                continue

            occurred_at, occurred_raw = normalize_datetime(raw_values.get("occurred_at"))
            recorded_at, recorded_raw = normalize_datetime(raw_values.get("recorded_at"))

            shift_name = values.get("shift_name", "")
            anchor = anchors.get(shift_name)
            reference_time = to_iso_z(anchor) if anchor else None

            payload: dict[str, Any] = {
                "area": values.get("area", ""),
                "facility_name": facility_name,
                "state_word": values.get("state_word", ""),
                "restored_flag": values.get("restored_flag", ""),
                "recorder": values.get("recorder", ""),
                "shift_name": shift_name,
                "recorded_at": recorded_at,
            }
            if occurred_raw and not occurred_at:
                payload["occurred_at_raw"] = occurred_raw
            if recorded_raw and not recorded_at:
                payload["recorded_at_raw"] = recorded_raw
            if reference_time is None:
                payload["shift_pending"] = True

            episode = Episode.build(
                source_kind="duty_log_file",
                source_ref=source_ref,
                row_no=row_idx,
                occurred_at=occurred_at,
                reference_time=reference_time,
                raw_text=event_text,
                payload=payload,
            )
            episodes.append(episode)
            stats.episodes += 1

        if not episodes:
            raise IngestError(
                ERR_EMPTY_SHEET, "未读到任何有效记录", source_ref=source_ref, sheet=worksheet.title
            )
        return episodes, stats
    finally:
        workbook.close()
