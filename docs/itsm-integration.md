# 工单系统对接说明

## 出站写回端点

`POST {HANDS_ON_BASE_URL}/api/v1/handovers`

| 请求头 | 值 |
|--------|-----|
| `Authorization` | `Bearer $ITSM_API_TOKEN` |
| `Idempotency-Key` | `sha256(handover_date\|shift_id\|batch_hash)` |
| `Content-Type` | `application/json` |

## 请求体字段

| 字段 | 说明 |
|------|------|
| `batch_ref` | 交接批次号 |
| `handover_date` | 交接日期 |
| `shift_id` | 班次 id |
| `acknowledged_by` | 交班人（签认位一） |
| `received_by` | 接班人（签认位二） |
| `items[]` | 条目：见下 |

每个 `item`：`facility_id` / `state` / `effective_from` / `effective_to` /
`evidence_refs[]`（`episode_id` + `source_ref` + `row_no` + `quote`）/ `item_key`。

- 批次幂等键：`sha256(handover_date|shift_id|batch_hash)`；
- 条目幂等键：`item_key = sha256(facility_id|state|effective_from|episodes-hash)`；
- 同批次重复提交返回同一回执号（`handover_receipt`），零出站请求。

## 签认制度依据

交接内容须专册记录并由交班人与接班人共同签字确认——国卫医发〔2018〕8 号
《医疗质量安全核心制度要点》五、值班和交接班制度 (二)8。签认位缺一或两人相同
→ 拒绝发请求（错误码 `E_MISSING_SIGNOFF` / `E_SAME_SIGNER`）。模型与系统不代签。

## 错误码语义

| 错误码 | 含义 | 处理 |
|--------|------|------|
| `E_WRITEBACK_CONFIG` | 端点或令牌未配置 | 报配置错误，不重试 |
| `E_HTTP_401/403` | 鉴权失败 | 不重试，检查 ITSM_API_TOKEN |
| `E_HTTP_5xx` | 服务错误 | 退避重试 2 次 → 入待写回队列 |
| `E_WRITEBACK_NETWORK` | 连接失败 / 超时 | 同上 |
| `E_NO_RECEIPT` | 响应缺回执号 | 视为失败，不当成功 |
| `E_DEGRADED_WRITEBACK_BLOCKED` | 降级稿禁止写回 | 闸门拒绝，不产生签认与回执 |

## 对接方式

本轮实现正式对接规范（端点、字段、幂等头、错误码语义），测试用本地协议替身只作
测试数据层；真实工单系统端点与令牌需由院方提供环境变量后接入，无需改代码。
签认回执落 `handovers` 表并回流为新 Episode，下一班自动继承遗留项。
