# 模型接口说明

## 协议

本轮实现的是**正式的 OpenAI-compatible 协议**：`POST {LLM_BASE_URL}/v1/chat/completions`，
请求体含 `model` / `messages` / `temperature` / `response_format`，响应解析
`choices[].message.content`。院内自建推理端点、本地模型与云服务共用同一配置面。

业务层只调用单一 `ModelGateway`（`src/hospital_handover/model/gateway.py`），
不直接依赖任何厂商 SDK。协议只选 OpenAI-compatible 一种。

## 配置项

| 环境变量 | 含义 | 缺省 |
|----------|------|------|
| `LLM_BASE_URL` | 模型服务根地址 | 空（模型抽取走规则降级） |
| `LLM_API_KEY` | Bearer 凭据 | 空 |
| `LLM_MODEL` | 模型名 | 空 |
| `LLM_TIMEOUT` | 请求超时（秒） | 30 |
| `LLM_MAX_RETRIES` | 最大重试次数 | 2 |

## 错误与降级

- 5xx / 超时：按 1s / 4s 指数退避重试 2 次；
- 4xx 鉴权错（401/403）：不重试，直接报配置错误并检查 `LLM_API_KEY`；
- 响应不可解析 / schema 校验失败：重试一次后转规则降级；
- 模型不可达：规则抽取 + 关键词 + FTS5，稿上每行标「抽取降级·请人工逐条核对」，
  **降级稿禁止写回**（闸门错误码 `E_DEGRADED_WRITEBACK_BLOCKED`）。

每次调用写入 `audit_log`：模型名、prompt 版本、输入摘要 sha256（不落原文）、耗时、
重试次数、是否降级、schema 校验结果。可由任一现状行经事实 id 回溯到调用元数据。

## 测试替身与真实端点

`tests/test_model.py` 用本地协议替身（`httpx.BaseTransport`）验证请求体形状、
响应解析、错误语义与端点可换。**替身只作测试数据层**；产品代码是正式协议实现，
未针对替身做任何特殊分支。

**真实院内模型端点本轮未实连**：院内推理服务地址与凭据需由信息科提供后，
设置 `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` 即可接入，无需改代码。
未实连期间产品以规则降级路径运行，降级稿的可读性与禁止写回闸门已覆盖测试。
