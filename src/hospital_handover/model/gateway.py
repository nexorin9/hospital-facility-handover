"""单一 ModelGateway（T31 / T33 / T36）：OpenAI-compatible 协议，端点可换。

业务层只调这一个网关，不出现厂商 SDK。``base_url / api_key / model / timeout /
max_retries`` 全部读环境变量。协议只选 OpenAI-compatible 一种：院内自建 / 本地 /
云服务共用同一配置面。

超时与错误语义（T33）：5xx 与超时按 1s/4s 指数退避重试 2 次；4xx 鉴权错不重试
直接报配置错误；解析失败重试一次后转降级。任何情况下不静默接受不完整结果，
也不偷偷推进业务状态。

测试用本地协议替身只作测试数据层；产品代码是正式 OpenAI-compatible 实现。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..config import Config, redact

ERR_CONFIG = "LLM_CONFIG_ERROR"
ERR_TIMEOUT = "LLM_TIMEOUT"
ERR_HTTP_4XX = "LLM_HTTP_4XX"
ERR_HTTP_5XX = "LLM_HTTP_5XX"
ERR_PARSE = "LLM_PARSE_ERROR"
ERR_NO_ENDPOINT = "LLM_ENDPOINT_UNSET"

RETRY_DELAY = (1.0, 4.0)


@dataclass
class CallMeta:
    """可审计调用元数据（T34）：不落原文，只落摘要与统计量。"""

    model: str = ""
    prompt_version: str = ""
    input_sha256: str = ""
    input_length: int = 0
    elapsed_ms: int = 0
    retries: int = 0
    degraded: bool = False
    schema_ok: bool = False
    error_code: str | None = None


@dataclass
class GatewayResponse:
    content: str
    meta: CallMeta = field(default_factory=CallMeta)


class GatewayError(Exception):
    def __init__(self, code: str, message: str, meta: CallMeta | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.meta = meta or CallMeta()


class ModelGateway:
    """OpenAI-compatible 客户端。可用 ``client`` 注入测试替身（只作测试数据层）。"""

    def __init__(self, config: Config | None = None, *, client: httpx.Client | None = None,
                 sleep: Any = time.sleep) -> None:
        self.config = config or Config.from_env()
        self._client = client
        self._sleep = sleep

    @property
    def endpoint(self) -> str:
        return self.config.llm_base_url.rstrip("/") + "/v1/chat/completions"

    def check_ready(self) -> None:
        if not self.config.llm_base_url:
            raise GatewayError(ERR_NO_ENDPOINT, "LLM_BASE_URL 未设置：请配置院内模型端点")
        if not self.config.llm_model:
            raise GatewayError(ERR_CONFIG, "LLM_MODEL 未设置：请配置模型名")

    def build_request(self, messages: list[dict], *, response_format: dict | None = None,
                      temperature: float = 0.0) -> dict:
        """请求体严格按 OpenAI-compatible 规范组织。"""
        body: dict[str, Any] = {
            "model": self.config.llm_model,
            "messages": messages,
            "temperature": temperature,
        }
        if response_format is not None:
            body["response_format"] = response_format
        return body

    def chat(
        self,
        messages: list[dict],
        *,
        response_format: dict | None = None,
        prompt_version: str = "",
        parse: Any = None,
    ) -> GatewayResponse:
        """发一次 chat 请求，带退避重试与错误分类。"""
        self.check_ready()
        import hashlib
        import json

        payload_str = json.dumps(messages, ensure_ascii=False, sort_keys=True)
        meta = CallMeta(
            model=self.config.llm_model, prompt_version=prompt_version,
            input_sha256=hashlib.sha256(payload_str.encode("utf-8")).hexdigest(),
            input_length=len(payload_str),
        )
        body = self.build_request(messages, response_format=response_format)
        headers = {
            "Authorization": f"Bearer {self.config.llm_api_key}",
            "Content-Type": "application/json",
        }
        start = time.monotonic()
        last_error: GatewayError | None = None
        attempts = 0
        max_attempts = self.config.llm_max_retries + 1
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self.config.llm_timeout)
        try:
            while attempts < max_attempts:
                attempts += 1
                try:
                    resp = client.post(self.endpoint, headers=headers, json=body)
                except httpx.TimeoutException as exc:
                    last_error = GatewayError(ERR_TIMEOUT, f"模型请求超时：{redact(str(exc), self.config)}")
                    if attempts < max_attempts:
                        self._sleep(RETRY_DELAY[min(attempts - 1, len(RETRY_DELAY) - 1)])
                        continue
                    break
                except httpx.ConnectError as exc:
                    last_error = GatewayError(ERR_TIMEOUT, f"模型连接失败：{redact(str(exc), self.config)}")
                    break

                if resp.status_code in (401, 403):
                    meta.retries = attempts - 1
                    raise GatewayError(
                        ERR_HTTP_4XX,
                        f"鉴权失败（{resp.status_code}）：检查 LLM_API_KEY",
                        meta,
                    )
                if 400 <= resp.status_code < 500:
                    meta.retries = attempts - 1
                    raise GatewayError(ERR_HTTP_4XX, f"请求错误（{resp.status_code}）：{redact(resp.text[:200], self.config)}", meta)
                if resp.status_code >= 500:
                    last_error = GatewayError(ERR_HTTP_5XX, f"模型服务错误（{resp.status_code}）")
                    if attempts < max_attempts:
                        self._sleep(RETRY_DELAY[min(attempts - 1, len(RETRY_DELAY) - 1)])
                        continue
                    break

                try:
                    data = resp.json()
                    content = data["choices"][0]["message"]["content"]
                    if not isinstance(content, str):
                        raise ValueError("content 不是字符串")
                except (ValueError, KeyError, IndexError) as exc:
                    last_error = GatewayError(ERR_PARSE, f"响应不可解析：{exc}")
                    if attempts < max_attempts:
                        self._sleep(RETRY_DELAY[min(attempts - 1, len(RETRY_DELAY) - 1)])
                        continue
                    break

                meta.elapsed_ms = int((time.monotonic() - start) * 1000)
                meta.retries = attempts - 1
                if parse is not None:
                    try:
                        parsed = parse(content)
                        meta.schema_ok = True
                        return GatewayResponse(content, meta)  # content 原样回传，parse 由调用方取用
                    except Exception as exc:  # noqa: BLE001
                        last_error = GatewayError(ERR_PARSE, f"结构化校验失败：{exc}")
                        if attempts < max_attempts:
                            self._sleep(RETRY_DELAY[min(attempts - 1, len(RETRY_DELAY) - 1)])
                            continue
                        break
                meta.schema_ok = True
                return GatewayResponse(content, meta)
        finally:
            if own_client:
                client.close()

        meta.elapsed_ms = int((time.monotonic() - start) * 1000)
        meta.retries = attempts - 1
        assert last_error is not None
        last_error.meta = meta
        raise last_error
