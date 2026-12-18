"""文件投递 csv 适配器（T16）：GB18030 生僻字与编码探测。

国内医院导出的 csv 常见 GB18030 编码与生僻字；编码判错会把「东楼卫生间渗水」
读成乱码，进而让状态词查表失效。编码探测与生僻字往返单独验收。

回退顺序固定：utf-8-sig → GB18030 → gbk，记录实际使用的编码。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .base import ERR_ENCODING, ERR_FILE_UNREADABLE, ERR_MISSING_COLUMN, build_episode_silent

try:
    import chardet
except ImportError:  # chardet 缺失时按 BOM / 顺序尝试，功能不降级
    chardet = None  # type: ignore

from ..models import Episode

ENCODING_CANDIDATES = ("utf-8-sig", "gb18030", "gbk")

HEADER_MAP = {
    "行号": "row_no", "班次": "shift_name", "区域": "area", "设施名称": "facility_name",
    "事件与处置情况": "event", "当前状态": "state_word", "发生时间": "occurred_at",
    "班次锚点": "reference_time", "是否恢复": "restored_flag",
}
REQUIRED = ("设施名称", "事件与处置情况")


@dataclass
class CsvStats:
    source_ref: str
    encoding: str = ""
    rows_seen: int = 0
    episodes: int = 0
    isolated_rows: list[dict[str, Any]] = field(default_factory=list)


def detect_encoding(data: bytes) -> tuple[str, str]:
    """返回 ``(实际编码, 探测说明)``；固定顺序回退并记录原因。"""
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", "BOM 判定 utf-8-sig"
    if chardet is not None:
        guess = chardet.detect(data)
        enc = (guess.get("encoding") or "").lower()
        if enc in ("utf-8", "ascii"):
            return "utf-8-sig", f"chardet 判定 {enc}（置信 {guess.get('confidence', 0):.2f}）"
        if enc in ("gb2312", "gbk", "gb18030"):
            return "gb18030", f"chardet 判定 {enc}（置信 {guess.get('confidence', 0):.2f}）"
    for candidate in ENCODING_CANDIDATES:
        try:
            data.decode(candidate)
            return candidate, f"按固定顺序回退命中 {candidate}"
        except UnicodeDecodeError:
            continue
    return "", "所有候选编码均解码失败"


def read_duty_csv(path: str | Path, *, source_kind: str = "inspection_file",
                  source_ref: str | None = None) -> tuple[list[Episode], CsvStats]:
    """读一份巡检/值班 csv，归一为 Episode 列表。"""
    p = Path(path)
    source_ref = source_ref or p.name
    if not p.exists():
        raise FileNotFoundError(f"[{ERR_FILE_UNREADABLE}] 文件不存在：{p}")
    data = p.read_bytes()
    encoding, note = detect_encoding(data)
    if not encoding:
        raise UnicodeDecodeError(ERR_ENCODING, b"", 0, 1, f"[{ERR_ENCODING}] {note}")
    text = data.decode(encoding)
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError(f"[{ERR_MISSING_COLUMN}] csv 无表头：{source_ref}")
    missing = [h for h in REQUIRED if h not in reader.fieldnames]
    if missing:
        raise ValueError(f"[{ERR_MISSING_COLUMN}] 缺少必需列：{'、'.join(missing)}")

    stats = CsvStats(source_ref=source_ref, encoding=encoding)
    episodes: list[Episode] = []
    for row in reader:
        stats.rows_seen += 1
        mention = (row.get("设施名称") or "").strip()
        event = (row.get("事件与处置情况") or "").strip()
        if not mention or not event:
            stats.isolated_rows.append({
                "row_no": reader.line_num,
                "reason": ERR_MISSING_COLUMN,
                "detail": "设施名称或事件为空",
            })
            continue
        payload: dict[str, Any] = {}
        for header, field_name in HEADER_MAP.items():
            value = row.get(header)
            if value not in (None, ""):
                payload[field_name] = value
        episodes.append(build_episode_silent(
            source_kind=source_kind,
            source_ref=source_ref,
            row_no=int(row.get("行号") or reader.line_num),
            occurred_at=row.get("发生时间") or None,
            reference_time=row.get("班次锚点") or None,
            raw_text=event,
            payload=payload,
        ))
        stats.episodes += 1
    return episodes, stats
