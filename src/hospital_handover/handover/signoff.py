"""双方签认（T38）。

交接班内容应当专册记录并由交班人和接班人共同签字确认
（国卫医发〔2018〕8 号 五、值班和交接班制度 (二)8）。签认位缺一或两人相同 →
不发写回请求并给明确错误码。签认是人的动作，模型不代签，系统也不代签。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..models import Fact, utcnow_iso

ERR_MISSING_SIGNOFF = "E_MISSING_SIGNOFF"
ERR_SAME_SIGNER = "E_SAME_SIGNER"
ERR_EMPTY_ITEMS = "E_EMPTY_SIGNOFF_ITEMS"


@dataclass
class SignoffRecord:
    """签认记录内容：签认人、签认时刻、被签认行集合、签认批次号。"""

    batch_ref: str
    acknowledged_by: str
    received_by: str
    signed_at: str
    fact_ids: list[str] = field(default_factory=list)
    basis: str = "国卫医发〔2018〕8号 五、值班和交接班制度 (二)8：交接内容专册记录并由双方签字确认"


@dataclass
class SignoffResult:
    ok: bool
    record: SignoffRecord | None
    error_code: str | None


def validate_signoff(acknowledged_by: str, received_by: str) -> tuple[bool, str | None]:
    """签认位校验：缺一或两人相同 → 拒绝。"""
    if not acknowledged_by or not received_by:
        return False, ERR_MISSING_SIGNOFF
    if acknowledged_by.strip() == received_by.strip():
        return False, ERR_SAME_SIGNER
    return True, None


def sign_off(
    rows: list[Fact],
    *,
    acknowledged_by: str,
    received_by: str,
    signed_at: str | None = None,
    batch_ref: str | None = None,
) -> SignoffResult:
    """逐条核对后双方签认；缺签认位不发写回请求。"""
    ok, code = validate_signoff(acknowledged_by, received_by)
    if not ok:
        return SignoffResult(False, None, code)
    if not rows:
        return SignoffResult(False, None, ERR_EMPTY_ITEMS)

    ids = [getattr(r, "fact_id", "") for r in rows]
    digest = hashlib.sha256(
        "|".join([acknowledged_by, received_by, signed_at or utcnow_iso(), *ids]).encode("utf-8")
    ).hexdigest()[:12]
    record = SignoffRecord(
        batch_ref=batch_ref or f"HO-{digest}",
        acknowledged_by=acknowledged_by, received_by=received_by,
        signed_at=signed_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        fact_ids=ids,
    )
    return SignoffResult(True, record, None)
