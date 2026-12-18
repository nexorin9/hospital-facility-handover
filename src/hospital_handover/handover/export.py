"""交接记录与审计包导出（T43）。

交接班内容应当专册记录（国卫医发〔2018〕8 号 五、值班和交接班制度 (二)8），
导出成一页纸供存档迎检；另导出审计包（事实→出处→模型调用元数据→写回请求与幂等键
→回执号的完整链条）。只含设施、事件与责任岗，不导出凭据。
"""

from __future__ import annotations

import csv
import json
import sqlite3
import zipfile
from pathlib import Path

from ..storage.audit import all_audit, append_audit
from ..config import redact


def export_handover_sheet(path: str | Path, *, batch_ref: str, handover_date: str,
                          shift_id: str, acknowledged_by: str, received_by: str,
                          signed_at: str, items: list[dict]) -> Path:
    """交接记录专册（一页纸 CSV）：交班人/接班人/班次/条目/签认时刻。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["交接批次", "交接日期", "班次", "交班人", "接班人", "签认时刻"])
        w.writerow([batch_ref, handover_date, shift_id, acknowledged_by, received_by, signed_at])
        w.writerow([])
        w.writerow(["设施", "状态", "生效时刻", "依据文件", "行号"])
        for it in items:
            ep = (it.get("episodes") or [{}])[0]
            w.writerow([it.get("facility_label", ""), it.get("state_label", it.get("state", "")),
                        it.get("valid_at", ""), ep.get("source_ref", ""), ep.get("row_no", "")])
    return p


def export_audit_package(conn: sqlite3.Connection, path: str | Path) -> Path:
    """审计包 zip：审计链完整（事实→出处→模型元数据→写回→回执）。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    append_audit(conn, category="export", ref_id=p.name, payload={"files": ["audit-chain.json"]})
    snapshot = {
        "audit_log": all_audit(conn),
        "facts": [dict(r) for r in conn.execute("SELECT * FROM facts").fetchall()],
        "handovers": [dict(r) for r in conn.execute("SELECT * FROM handovers").fetchall()],
        "idempotency": [dict(r) for r in conn.execute("SELECT * FROM idempotency").fetchall()],
    }
    text = redact(json.dumps(snapshot, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("audit-chain.json", text)
        zf.writestr("README.txt", "院区设施状态检索与交接系统 · 审计包\n审计链：事实→出处→模型调用元数据→写回请求与幂等键→回执号\n")
    return p
