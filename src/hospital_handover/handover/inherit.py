"""签认回流为新 Episode 与跨班继承（T42）。

闭环的最后一跳：签认与回执记录回流为新 Episode（source_kind=work_order），成为
下一班的事实源；下一班现状稿自动继承上一班的遗留项与处置结果。
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..facts.relative_time import parse_reference_time
from ..facts.withdraw import inheritable
from ..models import Episode
from ..storage.db import connect, insert_episode


def signoff_to_episode(signoff: dict, receipt: str) -> Episode:
    """签认记录 → 新 Episode（episode_id 幂等键，reference_time 取签认时刻）。"""
    signed_at = signoff.get("signed_at") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw = (
        f"交接签认：{signoff.get('acknowledged_by', '')} → {signoff.get('received_by', '')}；"
        f"回执 {receipt}；条目 {len(signoff.get('fact_ids', []))} 条"
    )
    return Episode.build(
        source_kind="work_order",
        source_ref=f"handover-receipt:{receipt}",
        row_no=None,
        occurred_at=signed_at,
        reference_time=signed_at,
        raw_text=raw,
        payload={
            "work_order_no": receipt,
            "state_raw": "已签认",
            "acknowledged_by": signoff.get("acknowledged_by", ""),
            "received_by": signoff.get("received_by", ""),
        },
    )


def refill_episode(conn, signoff: dict, receipt: str) -> Episode:
    """回流并落库（episode_id 幂等，重复回流不产生第二条）。"""
    ep = signoff_to_episode(signoff, receipt)
    insert_episode(conn, ep)
    return ep


def inherited_draft(facts: list, previous_shift_anchor: str, as_of: datetime) -> dict:
    """新班现状稿：继承集合 + 滞留标注。"""
    from ..retrieval.asof import assemble

    inherited = inheritable(facts, previous_shift_anchor=previous_shift_anchor)
    # 继承集合含「已签认」的结论，装配时放宽状态过滤（仅供继承展示，非当前未闭环稿）
    rows = assemble(inherited, as_of, states=("未闭环", "已派单", "处置中", "已处置", "已签认"))
    anchor_dt = parse_reference_time(previous_shift_anchor)
    result = []
    for r in rows:
        item = r.model_dump()
        item["inherited_from_previous"] = True
        if anchor_dt and r.valid_at:
            valid = parse_reference_time(r.valid_at)
            if valid:
                hours = max(0, int((anchor_dt - valid).total_seconds() // 3600))
                item["lingering_hours"] = hours
                item["label"] = f"上一班遗留（滞留 {hours} 小时）"
        result.append(item)
    return {"items": result, "inherited_count": len(result)}
