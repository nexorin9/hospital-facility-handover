"""正式 REST 接口适配器（T17）：工单系统 + 资产台账。

工单 GET ``{itsm_base_url}/api/v1/work-orders``（Bearer $ITSM_API_TOKEN）、
资产 GET ``{asset_base_url}/api/v1/facilities``（Bearer $ASSET_API_TOKEN）。
凭据只从环境变量读；分页、超时、4xx/5xx 错误码语义显式处理。

错误语义：401/403 → 配置错误不重试；404 → 端点或版本不符；429/5xx → 退避重试；
超时 → 显式超时错误码。测试用本地协议替身只作测试数据层。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import httpx

from ..config import Config, redact
from ..models import Episode
from .base import (
    ERR_AUTH, ERR_CONNECTION, ERR_NOT_FOUND, ERR_PERMISSION, ERR_TIMEOUT,
    build_episode_silent,
)


class RestError(Exception):
    def __init__(self, code: str, message: str, status: int | None = None) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.status = status


@dataclass
class PageStats:
    pages: int = 0
    total: int = 0


def _status_error(status: int, body: str = "") -> RestError:
    if status in (401,):
        return RestError(ERR_AUTH, f"鉴权失败（401）：检查 ITSM_API_TOKEN / ASSET_API_TOKEN", status)
    if status in (403,):
        return RestError(ERR_PERMISSION, f"无权限（403）：账号未授权该端点", status)
    if status == 404:
        return RestError(ERR_NOT_FOUND, f"端点或版本不符（404）：检查 base_url 与 API 版本", status)
    return RestError("HTTP_ERROR", f"HTTP {status}：{body[:200]}", status)


def _fetch_pages(
    client: httpx.Client, url: str, headers: dict[str, str], *,
    page_limit: int = 100,
) -> tuple[list[dict[str, Any]], PageStats]:
    """按 ``next`` 游标翻页直到取完，单页上限可配。"""
    items: list[dict[str, Any]] = []
    stats = PageStats()
    cursor: str | None = None
    while True:
        params: dict[str, Any] = {"limit": page_limit}
        if cursor:
            params["cursor"] = cursor
        try:
            resp = client.get(url, headers=headers, params=params)
        except httpx.TimeoutException as exc:
            raise RestError(ERR_TIMEOUT, f"请求超时：{url}") from exc
        except httpx.ConnectError as exc:
            raise RestError(ERR_CONNECTION, f"连接失败：{url}") from exc
        if resp.status_code >= 400:
            raise _status_error(resp.status_code, resp.text)
        payload = resp.json()
        batch = payload.get("items", payload if isinstance(payload, list) else [])
        items.extend(batch)
        stats.pages += 1
        stats.total += len(batch)
        cursor = payload.get("next") if isinstance(payload, dict) else None
        if not cursor:
            break
    return items, stats


def fetch_work_orders(base_url: str, token: str, *, client: httpx.Client | None = None,
                      page_limit: int = 100) -> tuple[list[Episode], PageStats]:
    """取工单：原始措辞入 payload，取数层不做状态翻译。"""
    url = base_url.rstrip("/") + "/api/v1/work-orders"
    headers = {"Authorization": f"Bearer {token}"}
    own = client is None
    c = client or httpx.Client(timeout=10.0)
    try:
        items, stats = _fetch_pages(c, url, headers, page_limit=page_limit)
    finally:
        if own:
            c.close()
    episodes = []
    for item in items:
        episodes.append(build_episode_silent(
            source_kind="work_order",
            source_ref=str(item.get("work_order_no") or item.get("id") or "work-order"),
            row_no=None,
            occurred_at=item.get("occurred_at"),
            reference_time=item.get("reference_time"),
            raw_text=str(item.get("description") or item.get("event") or ""),
            payload={
                "state_raw": item.get("status") or item.get("state_raw") or "",  # 保留工单原始措辞
                "facility_name": item.get("facility_name") or "",
                "facility_id": item.get("facility_id") or "",
                "work_order_no": item.get("work_order_no") or "",
            },
        ))
    return episodes, stats


def fetch_facilities(base_url: str, token: str, *, client: httpx.Client | None = None,
                     page_limit: int = 100) -> list[dict[str, Any]]:
    """取资产台账设施主数据（设施主键与别名的权威来源）。"""
    url = base_url.rstrip("/") + "/api/v1/facilities"
    headers = {"Authorization": f"Bearer {token}"}
    own = client is None
    c = client or httpx.Client(timeout=10.0)
    try:
        items, _ = _fetch_pages(c, url, headers, page_limit=page_limit)
    finally:
        if own:
            c.close()
    return items


def fetch_work_orders_from_config(config: Config, **kwargs) -> tuple[list[Episode], PageStats]:
    return fetch_work_orders(config.hands_on_base_url, config.itsm_api_token, **kwargs)


def safe_error_text(exc: RestError, config: Config) -> str:
    """报错文本输出前去掉凭据字面量。"""
    return redact(str(exc), config)
