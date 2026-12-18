"""撤回语义与跨班继承（T12）。

撤回 = 写入一条新事实（状态=撤回/更正）+ 使原事实失效；原事实行保留可查。
继承规则：可继承集合 = 「已签认且未失效的结论」+「未闭环遗留项」；
已签认且失效的不继承。跨班继承只取上一班锚点之前写入、且未失效的事实。

写入权限位：仅签认岗可写撤回事实；物业只读岗写入被拒并记错误码。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Fact, STATE_LABELS, sha256_hex, utcnow_iso

ERR_READONLY_WRITE = "READONLY_ROLE_WRITE_DENIED"
SIGNER_ROLES = {"后勤总值班", "设备/设施科", "接班值班"}
READONLY_ROLES = {"物业"}


@dataclass(frozen=True)
class WithdrawResult:
    ok: bool
    withdraw_fact: Fact | None
    invalidated_id: str | None
    error_code: str | None


def withdraw(
    original: Fact,
    *,
    reason: str,
    valid_at: str,
    episode_ref: dict,
    role: str,
) -> WithdrawResult:
    """撤回一条事实：写新事实并作废原事实（调用方负责落库）。"""
    if role in READONLY_ROLES:
        return WithdrawResult(False, None, None, ERR_READONLY_WRITE)
    new_fact = Fact(
        fact_id=sha256_hex(original.facility_id, "撤回", valid_at, str(episode_ref.get("episode_id", ""))),
        facility_id=original.facility_id,
        facility_label=original.facility_label,
        state="撤回",
        state_label="撤回/更正：" + reason,
        valid_at=valid_at,
        invalid_at=None,
        expired_at=None,
        reference_time=original.reference_time,
        episodes=[episode_ref],
        superseded_by=None,
        created_at=utcnow_iso(),
    )
    return WithdrawResult(True, new_fact, original.fact_id, None)


def inheritable(
    facts: list[Fact],
    *,
    previous_shift_anchor: str,
    as_of: str | None = None,
) -> list[Fact]:
    """计算可跨班继承的事实集合。

    条件：① 未失效（``is_open``）；② 状态为「已签认」或「未闭环 / 已派单 / 处置中 / 已处置」；
    ③ ``created_at`` 或 ``valid_at`` 不晚于上一班锚点（只继承上一班之前写入的）。
    已签认且失效的不继承。
    """
    cutoff = as_of or previous_shift_anchor
    result: list[Fact] = []
    for f in facts:
        if not f.is_open:
            continue
        if f.state not in {"已签认", "未闭环", "已派单", "处置中", "已处置"}:
            continue
        written = f.created_at or f.valid_at or ""
        if written and written > cutoff:
            continue
        result.append(f)
    return result
