"""灰度骨架用的本地样例数据。

骨架阶段（任务 3）**不接业务逻辑**：这里给一组脱敏的 :class:`FactResult` 形状数据，
只用来把表格、时间轴、依据面板渲染出来看版式。真实装配由后续任务把
``handover.draft.build_draft`` 的结果接进 :class:`~hospital_handover.ui.table_model.StatusTableModel`。

数据全部是**占位类目**（设施用类目名、单据用「值班日志第 N 行」），不写具体院区名、
不写真实工单号、不写患者标识。
"""

from __future__ import annotations

from ..models import FactResult

#: 灰度样例：设施 / 状态 / 生效时刻 / 失效时刻 / 出处单据 / 行号 / 原文
SAMPLE_ROWS = (
    ("东楼三层男卫生间", "未闭环", "2026-11-21T22:00:00Z", None, "值班日志 night", 18,
     "东楼三层男卫生间 渗水，已报修，未派单"),
    ("3F 男卫", "处置中", "2026-11-22T01:30:00Z", None, "工单 WO-20261122-014", 7,
     "3F 男卫 更换角阀，等材料"),
    ("南楼二层配电间", "已处置", "2026-11-22T03:10:00Z", None, "工单 WO-20261122-021", 11,
     "南楼二层配电间 复位完成，未试运行"),
    ("西楼消防通道", "处置中", "2026-11-22T04:05:00Z", None, "值班日志 night", 26,
     "西楼消防通道 门禁故障，已派单"),
    ("北楼一层门诊大厅", "未闭环", "2026-11-21T23:40:00Z", None, "巡检记录", 3,
     "北楼一层门诊大厅 照明跳闸，夜间未修复"),
    ("东楼三层男卫生间", "未闭环", "2026-11-22T05:20:00Z", None, "巡检记录", 9,
     "东楼3层卫生间 渗水面积扩大，未闭环"),
)


def _episode(source_ref: str, row_no: int, quote: str, facility_id: str) -> dict:
    """按 FactResult 的出处形状构造一条 episode。"""
    return {
        "episode_id": f"episode-{source_ref}-{row_no}",
        "source_ref": source_ref,
        "row_no": row_no,
        "quote": quote,
        "facility_id": facility_id,
    }


def sample_rows() -> list[FactResult]:
    """一组灰度样例行（每次调用返回新对象，避免被调用方改坏）。"""
    rows: list[FactResult] = []
    for index, (facility, state, valid_at, invalid_at, source_ref, row_no, quote) in enumerate(SAMPLE_ROWS):
        facility_id = f"F-{index:03d}"
        state_label = {
            "未闭环": "未闭环",
            "处置中": "处置中",
            "已处置": "已处置（未试运行）",
        }.get(state, state)
        rows.append(
            FactResult(
                fact_id=f"fact-{index:03d}",
                facility_id=facility_id,
                facility_label=facility,
                state=state,
                state_label=state_label,
                valid_at=valid_at,
                invalid_at=invalid_at,
                created_at=valid_at,
                expired_at=None,
                source_node_uuid=f"episode-{source_ref}-{row_no}",
                target_node_uuid=facility_id,
                episodes=[_episode(source_ref, row_no, quote, facility_id)],
            )
        )
    return rows


def sample_timeline_entries() -> list[dict]:
    """时间轴用的灰度样例（含一条「被新记录推翻」与一条已失效）。"""
    return [
        {
            "facility_label": "东楼三层男卫生间",
            "state": "未闭环",
            "valid_at": "2026-11-21T22:00:00Z",
            "invalid_at": "2026-11-22T05:20:00Z",
            "superseded_by": "值班日志 night 第 26 行",
        },
        {
            "facility_label": "3F 男卫",
            "state": "处置中",
            "valid_at": "2026-11-22T01:30:00Z",
            "invalid_at": None,
            "superseded_by": None,
        },
        {
            "facility_label": "南楼二层配电间",
            "state": "已处置",
            "valid_at": "2026-11-22T03:10:00Z",
            "invalid_at": None,
            "superseded_by": None,
        },
    ]
