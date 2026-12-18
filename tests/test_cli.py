"""T51：运维 CLI 三个子命令各自可跑通，与界面同代码路径、统一退出码。"""

from __future__ import annotations

import zipfile

import pytest

from hospital_handover.cli import main


@pytest.fixture
def inbox(tmp_path):
    """最小值班日志（真 xlsx）。"""
    from openpyxl import Workbook

    path = tmp_path / "inbox"
    path.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.append(["夜班 2026-11-21 22:00 — 2026-11-22 08:00"])
    ws.append(["发生时间", "区域", "设施名称", "事件与处置情况", "当前状态", "登记人", "班次"])
    ws.append(["2026-11-22 07:00", "东楼三层", "东楼三层男卫生间", "渗水未闭环", "未闭环", "张三", "夜班"])
    wb.save(path / "night.xlsx")
    return path


def test_doctor_ok(capsys, tmp_path) -> None:
    """doctor 跑通、退出 0，缺配置给可读提示。"""
    code = main(["doctor", "--db", str(tmp_path / "h.db")])
    out = capsys.readouterr().out
    assert code == 0
    assert "[doctor]" in out
    assert "配置自检" in out


def test_draft_command(capsys, inbox, tmp_path) -> None:
    """draft 吸收素材并导出现状稿 CSV。"""
    code = main([
        "draft", "--inbox", str(inbox),
        "--db", str(tmp_path / "h.db"), "--out", str(tmp_path / "out"),
        "--as-of", "2026-11-22T08:00:00Z",
    ])
    out = capsys.readouterr().out
    assert code == 0
    assert "[现状稿]" in out
    assert (tmp_path / "out" / "handover-draft.csv").exists()


def test_replay_shares_service_path(capsys, inbox, tmp_path) -> None:
    """replay 按班次回放，输出现状稿（与界面同 service 路径）。"""
    code = main([
        "replay", "--inbox", str(inbox), "--shift", "S00",
        "--db", str(tmp_path / "h.db"), "--out", str(tmp_path / "out"),
        "--as-of", "2026-11-22T08:00:00Z",
    ])
    out = capsys.readouterr().out
    assert code == 0
    assert "[replay]" in out
    assert "范围=" in out  # Intent.describe，证明走了 service.query_draft
    assert (tmp_path / "out" / "replay-S00.csv").exists()


def test_export_audit_command(capsys, inbox, tmp_path) -> None:
    """export-audit 复用 export.py 导出审计包 zip。"""
    db = tmp_path / "h.db"
    main(["draft", "--inbox", str(inbox), "--db", str(db), "--out", str(tmp_path / "out"),
          "--as-of", "2026-11-22T08:00:00Z"])
    target = tmp_path / "audit.zip"
    code = main(["export-audit", "--db", str(db), "--out", str(target)])
    out = capsys.readouterr().out
    assert code == 0 and "[export-audit]" in out
    assert target.exists()
    with zipfile.ZipFile(target) as zf:
        assert "audit-chain.json" in zf.namelist()


def test_failure_returns_nonzero(capsys, tmp_path) -> None:
    """缺素材目录 → 非 0 退出码 + 可操作提示。"""
    code = main(["draft", "--inbox", str(tmp_path / "nope")])
    err = capsys.readouterr().err
    assert code == 2
    assert "不存在" in err
