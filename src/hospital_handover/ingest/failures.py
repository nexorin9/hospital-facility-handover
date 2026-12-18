"""取数失败路径与隔离区（T20）。

每类失败一个稳定错误码 + 现场信息（文件 / 视图 / 行号 / 列名）。坏行进隔离区
``reports/ingest-rejects.csv`` 而不是中断整批；批级失败（连接 / 鉴权 / 视图不存在）
才整批停。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Reject:
    source_ref: str
    row_no: int | None
    error_code: str
    raw: str
    detail: str


@dataclass
class BatchReport:
    source_ref: str
    batch_ok: bool = True
    batch_error: str | None = None
    seen: int = 0
    accepted: int = 0
    rejects: list[Reject] = field(default_factory=list)

    def add_reject(self, row_no: int | None, code: str, raw: str, detail: str) -> None:
        self.rejects.append(Reject(self.source_ref, row_no, code, raw, detail))

    def fail_batch(self, code: str, detail: str) -> None:
        self.batch_ok = False
        self.batch_error = f"[{code}] {detail}"


def write_rejects_csv(reports: list[BatchReport], path: str | Path) -> Path:
    """导出隔离区（脱敏现场证据）：每条带原始行号与原因。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["source_ref", "row_no", "error_code", "raw", "detail"])
        for report in reports:
            for r in report.rejects:
                w.writerow([r.source_ref, r.row_no or "", r.error_code, r.raw[:200], r.detail])
    return target


#: 批级失败错误码（整批停）
BATCH_FAIL_CODES = ("CONNECTION_FAILED", "AUTH_FAILED", "PERMISSION_DENIED", "ENDPOINT_NOT_FOUND", "TIMEOUT")
#: 行级隔离错误码（不中断）
ROW_REJECT_CODES = (
    "MISSING_COLUMN", "ENCODING_UNDECODABLE", "EMPTY_INPUT", "SHIFT_ANCHOR_MISSING",
    "SCHEMA_DRIFT", "ROW_LIMIT_EXCEEDED", "HEADER_NOT_FOUND",
)
