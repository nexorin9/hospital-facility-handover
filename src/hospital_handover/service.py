"""应用服务层：桌面窗口与运维 CLI 共用的业务编排（单一代码路径）。

界面里的「读入素材 → 提问 → 出稿 → 签认 → 写回」与 CLI 的 ``replay`` /
``export-audit`` 都调到这一层，避免「界面一套、命令行另一套」造成口径漂移。

本层只编排既有模块，不重复实现取数、判定、装配、写回：

* 取数：:mod:`ingest.file_drop` → :mod:`facts.extract` → :mod:`facts.store`
* 判定与装配：:mod:`retrieval.intent` → :mod:`handover.draft_v2`
* 写回：:mod:`handover.signoff` → :mod:`handover.idempotent`

所有输出都带出处（``source_ref`` / ``row_no`` / ``quote``），失败不静默改数据。
"""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .config import Config
from .facts.extract import extract_from_episode
from .facts.store import all_facts, write_fact
from .handover.draft_v2 import build_full_draft
from .handover.idempotent import submit_once
from .handover.signoff import sign_off
from .handover.writeback import WritebackResult, post_handover
from .models import Fact, FactResult
from .retrieval.intent import Intent, parse_intent
from .storage.db import apply_schema, connect, insert_episode
from .ingest.file_drop import IngestError, read_duty_log_xlsx


# --------------------------------------------------------------------------- 取数与出稿
@dataclass
class AbsorbReport:
    """一次素材吸收的现场统计（写进状态条与审计）。"""

    sources: list[str] = field(default_factory=list)
    episodes_new: int = 0
    episodes_repeated: int = 0
    facts_new: int = 0
    invalidated: int = 0
    isolated: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def succeeded(self) -> bool:
        return not self.errors


def _absorb_one(conn: sqlite3.Connection, source: Path, report: AbsorbReport) -> None:
    """把一个 xlsx 值班日志吸收进事实账（同源同行同内容不重复抽事实）。"""
    episodes, stats = read_duty_log_xlsx(source)
    report.sources.append(source.name)
    for episode in episodes:
        if not insert_episode(conn, episode):
            report.episodes_repeated += 1
            continue  # 幂等：重复素材不重复抽事实、不重复作废旧结论
        report.episodes_new += 1
        extracted = extract_from_episode(episode)
        if extracted is None:
            continue  # 无法裁决的行隔离，不进事实账
        write_fact(conn, extracted)
        report.facts_new += 1
    report.isolated += len(stats.isolated_rows)


def absorb_inbox(
    db_path: str | Path,
    inbox: str | Path,
    *,
    conn: sqlite3.Connection | None = None,
    seen: set[str] | None = None,
) -> AbsorbReport:
    """扫描 ``inbox`` 下所有 xlsx（跳过 ``~$`` 临时文件）并增量吸收。

    :param seen: 已处理文件名集合；给出时只处理其差集（供托盘定时同步做增量）。
    """
    inbox_path = Path(inbox)
    report = AbsorbReport()
    if not inbox_path.exists():
        report.errors.append(f"素材目录不存在：{inbox_path}")
        return report
    sources = sorted(
        p for p in inbox_path.glob("*.xlsx") if not p.name.startswith("~$")
    )
    if seen is not None:
        sources = [p for p in sources if p.name not in seen]
    if not sources:
        return report

    own = conn is None
    c = conn or connect(db_path)
    if own:
        apply_schema(c)
    try:
        for source in sources:
            try:
                _absorb_one(c, source, report)
            except IngestError as exc:
                report.errors.append(f"{source.name}：{exc}")
        # 事实账里带 invalid_at 的行就是本轮被新结论作废的旧结论
        report.invalidated = sum(1 for f in all_facts(c) if f.invalid_at)
    finally:
        if own:
            c.close()
    return report


@dataclass
class DraftQuery:
    """一次提问的出稿结果：行 + 意图解释 + 是否降级。"""

    rows: list[FactResult]
    intent: Intent
    degraded: bool = False

    @property
    def explanation(self) -> str:
        return self.intent.explanation

    @property
    def actionable(self) -> bool:
        """每行都能点回原文才允许交接。"""
        return bool(self.rows) and all(
            row.episodes
            and any(e.get("source_ref") and e.get("row_no") is not None and e.get("quote")
                    for e in row.episodes)
            for row in self.rows
        )


def query_draft(
    db_path: str | Path,
    question: str,
    as_of: datetime,
    *,
    conn: sqlite3.Connection | None = None,
    degraded: bool = False,
    filter_by_intent: bool = True,
) -> DraftQuery:
    """口语提问 → 意图装配 → 现状稿（与 CLI replay 同一条代码路径）。"""
    intent = parse_intent(question)
    own = conn is None
    c = conn or connect(db_path)
    if own:
        apply_schema(c)
    try:
        facts: list[Fact] = all_facts(c)
    finally:
        if own:
            c.close()

    rows = build_full_draft(facts, as_of, degraded=degraded)
    if filter_by_intent and intent.facility_names:
        names = intent.facility_names
        rows = [
            row for row in rows
            if any(name in row.facility_label for name in names)
        ]
    return DraftQuery(rows=rows, intent=intent, degraded=degraded)


# --------------------------------------------------------------------------- 筛选 / 导出
def filter_rows(
    rows: list[FactResult],
    *,
    facility: str = "",
    state: str = "",
    moment: str = "",
) -> list[FactResult]:
    """按设施 / 状态 / 时间筛选现状稿（三者 AND，空条件不过滤）。

    纯函数：界面筛选控件与测试共用，筛完的列表直接喂给表格模型与 CSV 导出。
    """
    result = list(rows)
    if facility:
        result = [r for r in result if facility in r.facility_label or facility in r.facility_id]
    if state:
        result = [r for r in result if state == r.state or state == r.state_label]
    if moment:
        result = [r for r in result if moment in (r.valid_at or "") or moment in (r.invalid_at or "")]
    return result


def evidence_text(row: FactResult, *, include_quote: bool = True) -> str:
    """单行依据文本：出处行号 + 原文引用（一键复制，粘进值班本/班组群）。"""
    primary = row.primary_episode or {}
    source = primary.get("source_ref", "")
    row_no = primary.get("row_no", "")
    quote = primary.get("quote", "") if include_quote else ""
    head = f"{row.facility_label}｜{row.state_label}｜依据：{source} 第 {row_no} 行"
    return f"{head}\n{quote}" if quote else head


def export_rows_csv(
    rows: list[FactResult],
    path: str | Path,
    *,
    batch_ref: str,
    shift_id: str,
) -> Path:
    """导出当前筛选结果为 CSV（文件名含批次与班次，列与现状稿一致）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["批次", "班次", "设施", "状态", "生效时刻", "失效时刻", "依据单据", "行号", "原文引用"])
        for row in rows:
            ep = row.primary_episode or {}
            writer.writerow([
                batch_ref, shift_id, row.facility_label, row.state_label,
                row.valid_at or "", row.invalid_at or "",
                ep.get("source_ref", ""), ep.get("row_no", ""), ep.get("quote", ""),
            ])
    return target


def export_filename(batch_ref: str, shift_id: str) -> str:
    """导出命名规则：``draft-<批次>-<班次>.csv``（脱敏、可排序）。"""
    safe = lambda s: "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s))
    return f"draft-{safe(batch_ref)}-{safe(shift_id)}.csv"


# --------------------------------------------------------------------------- 签认写回
@dataclass
class HandoverOutcome:
    """一次签认写回的结果：签认记录、写回结果、幂等键摘要。"""

    signoff: Any
    writeback: WritebackResult | None = None
    error_code: str | None = None

    @property
    def ok(self) -> bool:
        return self.signoff.ok and self.writeback is not None and self.writeback.ok


def submit_handover(
    db_path: str | Path,
    rows: list[FactResult],
    *,
    acknowledged_by: str,
    received_by: str,
    handover_date: str,
    shift_id: str,
    batch_ref: str | None = None,
    config: Config | None = None,
    send: Callable[[list[FactResult], dict], WritebackResult] | None = None,
) -> HandoverOutcome:
    """逐条签认 → 幂等写回 → 回执号（本地 ``send`` 替身只作测试对端）。"""
    signed = sign_off(list(rows), acknowledged_by=acknowledged_by, received_by=received_by,
                      batch_ref=batch_ref)
    if not signed.ok:
        return HandoverOutcome(signoff=signed, error_code=signed.error_code)

    record = signed.record
    assert record is not None
    cfg = config or Config.from_env()

    def default_send(facts: list[FactResult], ctx: dict) -> WritebackResult:
        return post_handover(
            cfg, facts,
            handover_date=ctx["handover_date"], shift_id=ctx["shift_id"],
            acknowledged_by=acknowledged_by, received_by=received_by,
            batch_ref=ctx["batch_ref"],
        )

    c = connect(db_path)
    apply_schema(c)
    try:
        result = submit_once(
            c, list(rows),
            batch_ref=record.batch_ref, handover_date=handover_date, shift_id=shift_id,
            acknowledged_by=acknowledged_by, received_by=received_by,
            send=send or default_send,
        )
    finally:
        c.close()
    return HandoverOutcome(signoff=signed, writeback=result,
                           error_code=None if result.ok else result.error_code)
