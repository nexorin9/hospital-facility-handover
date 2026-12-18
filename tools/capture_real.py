"""T52：采集**真实运行截图**到 docs/screenshots/。

全部来自真实代码路径，不用设计稿 / 概念图：

* 主屏四态（满数据 / 空 / 错 / 加载）——离屏渲染真 Qt 控件 + 真 QSS，表格喂的是
  经 ``service.absorb_inbox`` → ``service.query_draft`` 真判定出来的现状稿；
* 三档宽度（1440×900 / 1280×800 / 1024×768）验证不塌；
* 终端会话输出——真跑 CLI ``replay`` / ``doctor`` 的 stdout，用等宽字体转成图片；
* 导出报告片段——真导出的现状稿 CSV 与审计包内容片段。

前置：金标准与全量回归必须全绿（截图前跑 ``pytest tests/ -q``）。

用法::

    QT_QPA_PLATFORM=offscreen python3 tools/capture_real.py
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT / "tools"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover import cli, service  # noqa: E402
from hospital_handover.config import Config  # noqa: E402
from hospital_handover.ui.app import HandoverWindow, _anchor_datetime  # noqa: E402
from hospital_handover.ui.theme import apply_theme  # noqa: E402

OUT = PROJECT_ROOT / "docs" / "screenshots"
WIDTHS = ((1440, 900), (1280, 800), (1024, 768))
STATES = (("default", "main"), ("empty", "empty"), ("error", "error"), ("loading", "loading"))


def _make_workspace(work: Path):
    """生成真 xlsx 值班日志（多个设施、多状态）。"""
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
        ("2026-11-22 05:00", "门诊", "门诊二层配电间", "复位完成未试运行", "已处置", "李四", "夜班"),
        ("2026-11-22 04:00", "住院一部", "住院一部电梯", "已派单待维修", "已派单", "李四", "夜班"),
    ]
    for r in rows:
        ws.append(list(r))
    wb.save(inbox / "night.xlsx")
    return inbox


def capture_ui(out: Path, work: Path) -> list[Path]:
    """离屏渲染主屏四态 + 三档宽度（主屏满数据用真判定结果）。"""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app, "light")
    inbox = _make_workspace(work)
    db = work / "data" / "h.db"
    cfg = Config(llm_base_url="", hands_on_inbox=str(inbox), db_path=str(db),
                 out_dir=str(work / "out"))
    out.mkdir(parents=True, exist_ok=True)

    window = HandoverWindow(db_path=str(db), inbox=str(inbox), config=cfg)
    window.ask_input.setText("现在还有什么没恢复")
    window.on_read_and_draft()  # 真取数 + 真判定 → 表格满数据
    app.processEvents()
    assert window.view_state == "default" and window.model.rowCount() >= 2, "满数据态未就绪"

    paths: list[Path] = []
    # 四态用 1440×900
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    for state, name in STATES:
        if state == "default":
            window._show_rows(service.query_draft(db, "现在还有什么没恢复", _anchor_datetime(0)).rows)
        else:
            window.set_view_state(state)
        app.processEvents()
        p = out / f"ui-{name}.png"
        window.grab().save(str(p))
        paths.append(p)

    # 三档宽度（都用满数据态）
    window.set_view_state("default")
    window._show_rows(service.query_draft(db, "现在还有什么没恢复", _anchor_datetime(0)).rows)
    for width, height in WIDTHS:
        window.resize(width, height)
        app.processEvents()
        p = out / f"ui-main-{width}x{height}.png"
        window.grab().save(str(p))
        paths.append(p)

    window.close()
    return paths


def _text_to_png(text: str, target: Path, *, title: str, width: int = 1000) -> Path:
    """把真实终端输出 / CSV 片段用等宽字体转成可读 PNG（PIL，不是伪造内容）。"""
    from PIL import Image, ImageDraw, ImageFont

    # 用覆盖 CJK 的字体（Menlo 无中文字形，会把中文渲染成方框）
    candidates = (
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "/System/Library/Fonts/Menlo.ttc",
    )
    font_path = next((p for p in candidates if Path(p).exists()), candidates[-1])
    font = ImageFont.truetype(font_path, 15)
    lines = text.splitlines()
    line_h = 22
    pad = 20
    title_h = 40
    height = pad * 2 + title_h + line_h * len(lines)
    img = Image.new("RGB", (width, height), (24, 28, 33))
    draw = ImageDraw.Draw(img)
    draw.text((pad, pad), title, font=font, fill=(120, 200, 190))
    y = pad + title_h
    for line in lines:
        draw.text((pad, y), line.rstrip(), font=font, fill=(210, 220, 230))
        y += line_h
    target.parent.mkdir(parents=True, exist_ok=True)
    img.save(target)
    return target


def capture_terminal(out: Path, work: Path) -> list[Path]:
    """真跑 CLI，把 stdout 转成图片。"""
    import contextlib
    import io

    paths: list[Path] = []
    _make_workspace(work)  # 独立工作区要有自己的 inbox
    db = work / "data" / "h.db"
    # replay 的终端输出
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(["replay", "--inbox", str(work / "inbox"), "--shift", "夜班",
                         "--db", str(db), "--out", str(work / "out"),
                         "--as-of", "2026-11-22T08:00:00Z"])
    assert code == 0, "replay 未成功"
    paths.append(_text_to_png(buf.getvalue(), out / "terminal-replay.png",
                              title="$ python -m hospital_handover.cli replay --shift 夜班"))
    # doctor 的终端输出
    buf2 = io.StringIO()
    with contextlib.redirect_stdout(buf2):
        cli.main(["doctor", "--db", str(db)])
    paths.append(_text_to_png(buf2.getvalue(), out / "terminal-doctor.png",
                              title="$ python -m hospital_handover.cli doctor"))
    return paths


def capture_export(out: Path, work: Path) -> list[Path]:
    """真导出的现状稿 CSV 与审计包内容片段。"""
    paths: list[Path] = []
    csv_file = work / "out" / "replay-夜班.csv"
    if csv_file.exists():
        text = "\n".join(csv_file.read_text(encoding="utf-8-sig").splitlines()[:12])
        paths.append(_text_to_png(text, out / "export-draft-csv.png",
                                  title="现状稿 CSV（真导出片段）"))
    zip_file = work / "audit.zip"
    cli.main(["export-audit", "--db", str(work / "data" / "h.db"), "--out", str(zip_file)])
    if zip_file.exists():
        import zipfile
        with zipfile.ZipFile(zip_file) as zf:
            audit = zf.read("audit-chain.json").decode("utf-8")
        paths.append(_text_to_png("\n".join(audit.splitlines()[:12]), out / "export-audit.png",
                                  title="审计包 audit-chain.json（真导出片段）"))
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="采集真实运行截图")
    parser.add_argument("--out", default=str(OUT))
    parser.add_argument("--work", default=".tmp_pytest/capture")
    args = parser.parse_args(argv)
    out = Path(args.out)
    if not out.is_absolute():
        out = PROJECT_ROOT / out
    work = Path(args.work).resolve()
    work.mkdir(parents=True, exist_ok=True)

    # 终端 / 导出用独立工作区，replay 才会显示真实的新读入计数（不复用 UI 已吸收的库）
    work_cli = work / "cli"
    work_cli.mkdir(parents=True, exist_ok=True)
    paths = (capture_ui(out, work)
             + capture_terminal(out, work_cli)
             + capture_export(out, work_cli))
    for p in paths:
        print(f"[截图] {p.name}（{p.stat().st_size} 字节）")
    print(f"共 {len(paths)} 张真实截图 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
