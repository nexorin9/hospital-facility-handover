"""T49：界面端到端回归 —— 注入素材 → 提问 → 出稿 → 逐条签认 → 写回 → 回执号。

走**真实代码路径**：取数用真 xlsx，判定/装配用真内核，写回用本地协议替身（只当
写回对端，不替代任何业务判定）。逐步断言，任何一步失败即非零退出。

用法::

    QT_QPA_PLATFORM=offscreen python3 tools/ui_regression.py --work /tmp/hh-reg
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover.handover.writeback import WritebackResult  # noqa: E402
from hospital_handover.ui.app import HandoverWindow  # noqa: E402
from hospital_handover.ui.theme import apply_theme  # noqa: E402


def make_inbox(work: Path) -> Path:
    """生成一个最小值班日志（真实 xlsx，供真取数路径读）。"""
    from openpyxl import Workbook

    inbox = work / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = "夜班"
    ws.append(["夜班 2026-11-21 22:00 — 2026-11-22 08:00"])
    ws.append(["发生时间", "区域", "设施名称", "事件与处置情况", "当前状态", "登记人", "班次"])
    rows = [
        ("2026-11-22 07:00", "东楼三层", "东楼三层男卫生间", "渗水，已报修未派单", "未闭环", "张三", "夜班"),
        ("2026-11-22 06:00", "西楼", "西楼消防通道", "门禁故障，处置中", "处置中", "张三", "夜班"),
    ]
    for r in rows:
        ws.append(list(r))
    wb.save(inbox / "night.xlsx")
    return inbox


def local_send(facts, ctx) -> WritebackResult:
    """本地协议替身：只回一个稳定的回执号，不参与判定。"""
    return WritebackResult(True, f"RC-{ctx['batch_ref']}-{ctx['shift_id']}",
                           request_body={"items": len(facts)})


def run(work: Path) -> dict:
    """逐步回归，返回每步的可读结果。"""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app, "light")
    inbox = make_inbox(work)
    db = work / "data" / "h.db"
    out = work / "out"

    from hospital_handover.config import Config

    cfg = Config(llm_base_url="", hands_on_inbox=str(inbox), db_path=str(db), out_dir=str(out))

    from hospital_handover import service

    # 通过构造参数把窗口指向本地工作区（真代码路径，不替换全局类）
    window = HandoverWindow(db_path=str(db), inbox=str(inbox), config=cfg)
    steps: dict[str, object] = {}

    # 1) 读入素材 → 出稿（真取数 + 真判定）
    window.ask_input.setText("现在还有什么没恢复")
    window.on_read_and_draft()
    steps["draft_rows"] = len(window.model.rows())
    assert steps["draft_rows"] >= 2, f"出稿行数异常：{steps['draft_rows']}"
    assert window.view_state == "default", f"出稿后应回默认态，实为 {window.view_state}"

    # 2) 每行都能点回原文
    assert service is not None
    assert all(r.episodes and r.episodes[0].get("row_no") is not None for r in window.model.rows()), \
        "每行必须有依据行号"

    # 3) 逐条核对：选中第一行 → 依据面板显示原文
    index = window.model.index(0, 0)
    sm = window.table.selectionModel()
    sm.select(index, sm.SelectionFlag.Select | sm.SelectionFlag.Rows)
    assert window.evidence.block.has_evidence, "依据面板应显示原文出处"
    steps["evidence"] = window.evidence.block.source_ref

    # 4) 筛选 + 导出
    window.filter_facility.setText("东楼")
    filtered = window.model.rowCount()
    steps["filtered_rows"] = filtered
    assert filtered >= 1, "筛选后应有行"
    window.on_export()

    # 5) 双方签认 → 写回（本地替身）→ 回执号
    window.filter_facility.setText("")
    window.ack_input.setText("交班张三")
    window.recv_input.setText("接班李四")
    window.on_writeback(send=local_send)
    assert window.receipt and window.receipt.startswith("RC-"), f"未拿到回执号：{window.receipt}"
    steps["receipt"] = window.receipt
    assert "回执号" in window.receipt_label.text()

    window.close()
    return steps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="界面端到端回归（真实代码路径 + 本地写回替身）")
    parser.add_argument("--work", default="out/ui-regression", help="工作目录（临时数据落点）")
    args = parser.parse_args(argv)
    work = Path(args.work).resolve()
    steps = run(work)
    for key, value in steps.items():
        print(f"[PASS] {key}: {value}")
    print("界面端到端回归：全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
