"""运维排障通道（命令行）。

日常路径是桌面窗口；本 CLI 只承担**运维排障**与**批量回放**，与界面走同一套代码
（都调 :mod:`hospital_handover.service`，不另做一套实现）：

    python -m hospital_handover.cli doctor
    python -m hospital_handover.cli draft   --inbox tests/samples --as-of 2026-11-22T08:00:00
    python -m hospital_handover.cli replay  --inbox tests/samples --shift S00 --as-of 2026-11-22T08:00:00
    python -m hospital_handover.cli export-audit --db data/handover.db --out out/audit.zip

统一退出码：0 成功 / 2 失败（错误信息含可操作提示）。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from . import service
from .config import doctor_report
from .facts.extract import extract_from_episode
from .facts.relative_time import parse_reference_time
from .facts.store import all_facts, write_fact
from .handover import export as export_mod
from .handover.draft import build_draft, write_draft_csv, write_facts_jsonl
from .ingest.file_drop import IngestError, read_duty_log_xlsx
from .storage.db import apply_schema, connect, insert_episode

DEFAULT_DB = "data/handover.db"
DEFAULT_OUT = "out"


def _parse_as_of(value: str | None) -> datetime:
    """``--as-of``：ISO-8601，naive 视为 UTC；缺省取当前 UTC。"""
    if not value:
        return datetime.now().replace(microsecond=0)
    parsed = parse_reference_time(value)
    if parsed is None:
        raise SystemExit(f"--as-of 不是可解析的 ISO-8601 时刻：{value}")
    return parsed


def _fail(msg: str) -> int:
    print(f"[失败] {msg}", file=sys.stderr)
    return 2


def cmd_draft(args: argparse.Namespace) -> int:
    """把当班素材吸收进事实账，并导出现状稿（竖切原路径，保留）。"""
    inbox = Path(args.inbox)
    if not inbox.exists():
        return _fail(f"素材目录不存在：{inbox}")
    sources = sorted(p for p in inbox.glob("*.xlsx") if not p.name.startswith("~$"))
    if not sources:
        return _fail(f"{inbox} 下没有可读入的 xlsx 值班日志")

    conn = connect(args.db)
    apply_schema(conn)
    new_episodes = repeated = new_facts = isolated = 0
    try:
        for source in sources:
            try:
                episodes, stats = read_duty_log_xlsx(source)
            except IngestError as exc:
                return _fail(f"取数失败：{exc}")
            for episode in episodes:
                if not insert_episode(conn, episode):
                    repeated += 1
                    continue
                new_episodes += 1
                extracted = extract_from_episode(episode)
                if extracted is None:
                    continue
                write_fact(conn, extracted)
                new_facts += 1
            isolated += len(stats.isolated_rows)
            print(f"[取数] {stats.source_ref}：读到 {stats.rows_seen} 行，归一 {stats.episodes} 条，"
                  f"空行跳过 {stats.skipped_empty_rows} 行，隔离 {len(stats.isolated_rows)} 行")
            for row in stats.isolated_rows:
                print(f"        · 第 {row['row_no']} 行隔离：{row['detail']}")

        facts = all_facts(conn)
        as_of = _parse_as_of(args.as_of)
        draft = build_draft(facts, as_of)
        out_dir = Path(args.out)
        draft_path = write_draft_csv(draft, out_dir / "handover-draft.csv")
        facts_path = write_facts_jsonl(facts, out_dir / "facts.jsonl")
        expired = [f for f in facts if f.invalid_at]
        pending = [f for f in facts if f.unresolved_time]
        print("[现状稿] 截至时刻：", as_of.strftime("%Y-%m-%dT%H:%M:%SZ"))
        print(f"[现状稿] 事实账 {len(facts)} 条（其中 {len(expired)} 条已被新结论作废，"
              f"{len(pending)} 条时间待人工确认）")
        print(f"[现状稿] 待交接 {len(draft)} 条 → {draft_path}")
        print(f"[事实账] {facts_path}")
        print(f"[事实账] 新增 Episode {new_episodes} 条（重复跳过 {repeated}），"
              f"新增事实 {new_facts} 条，脏行隔离 {isolated} 行")
        return 0
    finally:
        conn.close()


def cmd_doctor(args: argparse.Namespace) -> int:
    """自检配置与连通（不写业务数据、不发端点请求）。"""
    report = doctor_report(args.db)
    print("[doctor] 配置自检：")
    if report.missing:
        for item in report.missing:
            print(f"  - {item}")
    else:
        print("  - 凭据与端点配置齐全")
    print(f"[doctor] 本机数据库可写：{'是' if report.db_writable else '否'}（{args.db}）")
    print(f"[doctor] 结论：{'通过' if report.ok else '未通过（纯离线演示可忽略端点缺项）'}")
    # 端点缺项在纯离线演示里不是致命错误（降级路径可用），doctor 仍返回 0 但明确提示。
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    """按班次锚点回放素材，输出班次末现状稿（与界面同一条代码路径）。"""
    inbox = Path(args.inbox)
    if not inbox.exists():
        return _fail(f"素材目录不存在：{inbox}")
    as_of = _parse_as_of(args.as_of)

    report = service.absorb_inbox(args.db, inbox)
    if not report.succeeded:
        return _fail("；".join(report.errors))
    result = service.query_draft(args.db, getattr(args, "question", "") or "", as_of)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = service.export_rows_csv(
        result.rows, out_dir / f"replay-{args.shift}.csv",
        batch_ref=as_of.strftime("%Y-%m-%d"), shift_id=args.shift,
    )
    print(f"[replay] 班次 {args.shift} · 锚点 {as_of.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    print(f"[replay] 新读入 Episode {report.episodes_new} 条 / 新事实 {report.facts_new} 条 / "
          f"隔离 {report.isolated} 行")
    print(f"[replay] {result.intent.describe()}")
    print(f"[replay] 现状稿 {len(result.rows)} 条 → {csv_path}")
    for row in result.rows[:20]:
        ep = row.primary_episode or {}
        print(f"  · {row.facility_label}｜{row.state_label}｜"
              f"依据 {ep.get('source_ref', '')} 第 {ep.get('row_no', '')} 行")
    return 0


def cmd_export_audit(args: argparse.Namespace) -> int:
    """导出审计包（复用 handover/export.py，不做第二套实现）。"""
    db = Path(args.db)
    if not db.exists():
        return _fail(f"数据库不存在：{db}（先跑 draft / replay 生成）")
    conn = connect(db)
    apply_schema(conn)
    try:
        target = export_mod.export_audit_package(conn, args.out)
    except OSError as exc:
        conn.close()
        return _fail(f"导出失败：{exc}")
    conn.close()
    print(f"[export-audit] 审计包 → {target}（{target.stat().st_size} 字节）")
    print("[export-audit] 含事实 → 出处 → 模型元数据 → 写回请求与幂等键 → 回执号")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hospital-handover",
        description="院区设施状态检索与交接系统 · 运维排障通道",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="配置与连通自检（不写业务数据）")
    doctor.add_argument("--db", default=DEFAULT_DB, help=f"本机数据库路径（默认 {DEFAULT_DB}）")
    doctor.set_defaults(func=cmd_doctor)

    draft = sub.add_parser("draft", help="吸收当班素材并导出现状稿")
    draft.add_argument("--inbox", default="inbox", help="素材目录（值班日志 xlsx）")
    draft.add_argument("--as-of", dest="as_of", default=None,
                       help="截至时刻（ISO-8601，naive 视为 UTC）；缺省取当前 UTC")
    draft.add_argument("--db", default=DEFAULT_DB)
    draft.add_argument("--out", default=DEFAULT_OUT)
    draft.set_defaults(func=cmd_draft)

    replay = sub.add_parser("replay", help="按班次回放素材，输出班次末现状稿（与界面同路径）")
    replay.add_argument("--inbox", default="inbox")
    replay.add_argument("--shift", default="夜班", help="班次标识（用于导出命名）")
    replay.add_argument("--question", default="", help="提问（空则全院未闭环清单）")
    replay.add_argument("--as-of", dest="as_of", default=None)
    replay.add_argument("--db", default=DEFAULT_DB)
    replay.add_argument("--out", default=DEFAULT_OUT)
    replay.set_defaults(func=cmd_replay)

    export = sub.add_parser("export-audit", help="导出审计包")
    export.add_argument("--db", default=DEFAULT_DB)
    export.add_argument("--out", default="out/audit.zip", help="审计包 zip 路径")
    export.set_defaults(func=cmd_export_audit)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
