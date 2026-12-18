"""写回客户端与字段规范（T39）。

闭环的真实外发路径：`POST {itsm_base_url}/api/v1/handovers`，请求头
`Authorization: Bearer $ITSM_API_TOKEN` 与 `Idempotency-Key`；请求体含
`batch_ref / handover_date / shift_id / acknowledged_by / received_by / items[]`
（`facility_id / state / effective_from / effective_to / evidence_refs[] / item_key`）。
凭据只从 ITSM_API_TOKEN 环境变量读，代码与日志中不出现凭据字面量。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import httpx

from ..config import Config, redact
from ..models import FactResult, HandoverBatch, sha256_hex

ERR_NO_RECEIPT = "E_NO_RECEIPT"
ERR_CONFIG = "E_WRITEBACK_CONFIG"


def batch_hash(facts: list[FactResult]) -> str:
    """批次内容摘要：逐条 item_key 排序后哈希，与顺序无关。"""
    keys = sorted(item_key(f) for f in facts)
    return sha256_hex(*keys)


def item_key(fact: FactResult) -> str:
    """条目级幂等键 = sha256(facility_id|state|effective_from|batch_hash-of-episodes)。"""
    ep_hash = sha256_hex(*[str(e.get("episode_id", "")) for e in fact.episodes])
    return sha256_hex(fact.facility_id, fact.state, fact.valid_at or "", ep_hash)


def idempotency_key(handover_date: str, shift_id: str, hash_value: str) -> str:
    """批次级 Idempotency-Key = sha256(handover_date|shift_id|batch_hash)。"""
    return sha256_hex(handover_date, shift_id, hash_value)


def build_body(
    batch_ref: str, handover_date: str, shift_id: str,
    acknowledged_by: str, received_by: str, facts: list[FactResult],
) -> dict:
    """严格按字段规范组装请求体。"""
    bh = batch_hash(facts)
    items = []
    for f in facts:
        items.append({
            "facility_id": f.facility_id,
            "state": f.state,
            "effective_from": f.valid_at,
            "effective_to": f.invalid_at,
            "evidence_refs": [
                {"episode_id": e.get("episode_id"), "source_ref": e.get("source_ref"),
                 "row_no": e.get("row_no"), "quote": e.get("quote")}
                for e in f.episodes
            ],
            "item_key": item_key(f),
        })
    return {
        "batch_ref": batch_ref,
        "handover_date": handover_date,
        "shift_id": shift_id,
        "acknowledged_by": acknowledged_by,
        "received_by": received_by,
        "batch_hash": bh,
        "items": items,
    }


@dataclass
class WritebackResult:
    ok: bool
    receipt: str | None
    error_code: str | None = None
    request_body: dict | None = None
    error_text: str = ""


def post_handover(
    config: Config,
    facts: list[FactResult],
    *,
    handover_date: str,
    shift_id: str,
    acknowledged_by: str,
    received_by: str,
    batch_ref: str,
    client: httpx.Client | None = None,
) -> WritebackResult:
    """发出写回请求；缺回执号视为失败（不当作成功）。"""
    if not config.hands_on_base_url or not config.itsm_api_token:
        return WritebackResult(False, None, ERR_CONFIG, None,
                               "ITSM 端点或令牌未配置（HANDS_ON_BASE_URL / ITSM_API_TOKEN）")
    body = build_body(batch_ref, handover_date, shift_id, acknowledged_by, received_by, facts)
    idem = idempotency_key(handover_date, shift_id, body["batch_hash"])
    headers = {
        "Authorization": f"Bearer {config.itsm_api_token}",
        "Idempotency-Key": idem,
        "Content-Type": "application/json",
    }
    url = config.hands_on_base_url.rstrip("/") + "/api/v1/handovers"
    own = client is None
    c = client or httpx.Client(timeout=10.0)
    try:
        resp = c.post(url, headers=headers, json=body)
    except httpx.HTTPError as exc:
        return WritebackResult(False, None, "E_WRITEBACK_NETWORK", body, redact(str(exc), config))
    finally:
        if own:
            c.close()

    if resp.status_code >= 400:
        return WritebackResult(False, None, f"E_HTTP_{resp.status_code}", body,
                               redact(resp.text[:200], config))
    try:
        data = resp.json()
        receipt = data.get("handover_receipt") or data.get("receipt")
    except ValueError:
        receipt = None
    if not receipt:
        return WritebackResult(False, None, ERR_NO_RECEIPT, body, "响应缺回执号，不能当作成功")
    return WritebackResult(True, str(receipt), None, body, "")


def request_summary(body: dict) -> str:
    """写回请求摘要（供审计）：只落字段与哈希，不落凭据。"""
    return json.dumps({
        "batch_ref": body.get("batch_ref"),
        "shift_id": body.get("shift_id"),
        "batch_hash": body.get("batch_hash"),
        "items": len(body.get("items", [])),
    }, ensure_ascii=False, sort_keys=True)
