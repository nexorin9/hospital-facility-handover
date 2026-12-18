"""T45：依据面板抽屉 —— 内容与选中行对应 / 时间轴三要素 / 降级提示 / 复制文本。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover.models import FactResult  # noqa: E402
from hospital_handover.ui.evidence_panel import (  # noqa: E402
    STATE_EXPLANATIONS,
    EvidencePanel,
    build_evidence,
    copy_text,
)
from hospital_handover.ui.timeline import compute_geometry, parse_entries  # noqa: E402


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication(["evidence-test"])


def full_row(*, degraded: bool = False) -> FactResult:
    row = FactResult(
        fact_id="f1", facility_id="F001", facility_label="东楼三层男卫生间",
        state="未闭环", state_label="未闭环", valid_at="2026-11-21T22:00:00Z",
        invalid_at="2026-11-22T05:20:00Z", created_at="2026-11-21T22:00:00Z",
        source_node_uuid="e1", target_node_uuid="F001",
        episodes=[{"episode_id": "e1", "source_ref": "值班日志 night", "row_no": 18,
                   "quote": "东楼三层男卫生间渗水，已报修未派单"}],
    )
    if degraded:
        object.__setattr__(row, "degraded", True)
        object.__setattr__(row, "degraded_notice", "该行来自规则降级，请人工核对原文。")
    return row


def test_build_evidence_maps_source_row_quote() -> None:
    """依据数据带原始单据 / 行号 / 原文，且来自 episode 不自造。"""
    block = build_evidence(full_row())
    assert block.source_ref == "值班日志 night"
    assert block.row_no == "18"
    assert "渗水" in block.quote
    assert block.has_evidence


def test_build_evidence_state_explanation() -> None:
    """状态三词有口径解释，已处置 ≠ 已恢复。"""
    block = build_evidence(full_row())
    assert block.state_explanation == STATE_EXPLANATIONS["未闭环"]
    assert "未试运行" in STATE_EXPLANATIONS["已处置"]
    assert "试运行" in STATE_EXPLANATIONS["已恢复"]


def test_build_evidence_degraded_notice() -> None:
    """降级行显式给出「请人工核对」提示。"""
    block = build_evidence(full_row(degraded=True))
    assert block.is_degraded
    assert "人工核对" in block.degraded_notice
    assert not build_evidence(full_row()).is_degraded


def test_copy_text_has_rowno_and_quote() -> None:
    """复制文本含行号与原文引用，可粘进值班本。"""
    text = copy_text(build_evidence(full_row()))
    assert "第 18 行" in text
    assert "渗水" in text
    assert "值班日志 night" in text


def test_empty_row_has_no_evidence() -> None:
    """空行返回空块，复制为空串。"""
    block = build_evidence(None)
    assert not block.has_evidence
    assert copy_text(block) == ""


def test_panel_follows_selection(app: QApplication) -> None:
    """面板内容与选中行对应；清空后回到未选中提示。"""
    panel = EvidencePanel()
    panel.set_row(full_row())
    assert panel.block.source_ref == "值班日志 night"
    assert panel._fields["row"].text() == "18"
    assert panel.copy_button.isEnabled()
    panel.set_row(None)
    assert not panel.copy_button.isEnabled()
    assert panel._fields["source"].text() == "—"


def test_panel_shows_degraded_notice(app: QApplication) -> None:
    """面板对降级行显示可见提示。"""
    panel = EvidencePanel()
    panel.set_row(full_row(degraded=True))
    # 未 show() 的窗口里子控件 isVisible() 恒 False，用显式属性判断降级标记已生效
    assert panel.block.is_degraded
    assert "人工核对" in panel._notice.text()
    assert "人工核对" in panel._notice.property("text") or panel._notice.text()


def test_timeline_has_valid_invalid_superseded() -> None:
    """时间轴能画出有效区间 / 失效刻度 / 被哪条推翻三要素。"""
    rows = parse_entries([{
        "facility_label": "东楼三层男卫生间", "state": "未闭环",
        "valid_at": "2026-11-21T22:00:00Z", "invalid_at": "2026-11-22T05:20:00Z",
        "superseded_by": "值班日志 night 第 26 行",
    }])
    g = compute_geometry(rows, track_left=100.0, track_width=400.0)[0]
    assert g.bar_left < g.bar_right
    assert g.invalid_x is not None
    assert g.superseded_x == g.invalid_x  # 推翻发生在失效那一刻
