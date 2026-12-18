"""模型网关层测试（T31 / T32 / T33 / T34 / T35 / T36）。"""

from __future__ import annotations

import json

import httpx
import pytest

from hospital_handover.config import Config
from hospital_handover.model.audit import calls_for_fact, record_call
from hospital_handover.model.fallback import (
    DEGRADED_NOTICE, assert_writeback_allowed, degraded_vs_normal_report, rule_extract,
)
from hospital_handover.model.gateway import (
    ERR_HTTP_4XX, ERR_HTTP_5XX, ERR_NO_ENDPOINT, ERR_PARSE, ERR_TIMEOUT,
    CallMeta, GatewayError, ModelGateway,
)
from hospital_handover.model.prompts import all_prompts
from hospital_handover.model.schemas import SchemaError, parse_extraction, response_format
from hospital_handover.models import Episode, HandoverBatch
from hospital_handover.storage.db import connect


def make_config(**kw) -> Config:
    base = dict(
        llm_base_url="https://llm.local", llm_api_key="SECRET", llm_model="hospital-llm",
        llm_timeout=5.0, llm_max_retries=2,
    )
    base.update(kw)
    return Config(**base)


# ---------- 协议替身（只作测试数据层） ----------
class StubTransport(httpx.BaseTransport):
    def __init__(self, responder):
        self.responder = responder
        self.requests: list[httpx.Request] = []

    def handle_request(self, request):
        self.requests.append(request)
        return self.responder(request)


def ok_response(content: str = '{"states":[]}') -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"role": "assistant", "content": content}}]
    })


# ---------- T31 配置与端点可换 ----------
def test_gateway_request_shape():
    gw = ModelGateway(make_config())
    body = gw.build_request([{"role": "user", "content": "x"}], response_format={"type": "json_object"})
    assert body["model"] == "hospital-llm" and body["temperature"] == 0.0
    assert body["response_format"] == {"type": "json_object"}


def test_endpoint_switchable():
    gw1 = ModelGateway(make_config(llm_base_url="https://a.local"))
    gw2 = ModelGateway(make_config(llm_base_url="https://b.local"))
    assert gw1.endpoint == "https://a.local/v1/chat/completions"
    assert gw2.endpoint == "https://b.local/v1/chat/completions"


def test_no_endpoint_error():
    with pytest.raises(GatewayError) as ei:
        ModelGateway(make_config(llm_base_url="")).chat([{"role": "user", "content": "x"}])
    assert ei.value.code == ERR_NO_ENDPOINT


def test_no_vendor_sdk_in_business_layer():
    """业务层除 gateway.py 外不 import 厂商 SDK。"""
    import ast
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / "src" / "hospital_handover"
    vendor = ("openai", "anthropic", "litellm")
    for file in src.rglob("*.py"):
        if file.name == "gateway.py":
            continue
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not any(a.name.split(".")[0] in vendor for a in node.names), file
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in vendor, file


# ---------- T33 错误与退避 ----------
def test_401_no_retry():
    calls = []

    def responder(req):
        calls.append(req)
        return httpx.Response(401, json={})

    gw = ModelGateway(make_config(), client=httpx.Client(transport=StubTransport(responder)), sleep=lambda s: None)
    with pytest.raises(GatewayError) as ei:
        gw.chat([{"role": "user", "content": "x"}])
    assert ei.value.code == ERR_HTTP_4XX
    assert len(calls) == 1  # 401 不重试


def test_500_retries_twice():
    calls = []

    def responder(req):
        calls.append(req)
        return httpx.Response(500, json={})

    gw = ModelGateway(make_config(), client=httpx.Client(transport=StubTransport(responder)), sleep=lambda s: None)
    with pytest.raises(GatewayError) as ei:
        gw.chat([{"role": "user", "content": "x"}])
    assert ei.value.code == ERR_HTTP_5XX
    assert len(calls) == 3  # 初次 + 2 次重试


def test_timeout_retries():
    calls = []

    def responder(req):
        calls.append(req)
        raise httpx.TimeoutException("boom")

    gw = ModelGateway(make_config(), client=httpx.Client(transport=StubTransport(responder)), sleep=lambda s: None)
    with pytest.raises(GatewayError) as ei:
        gw.chat([{"role": "user", "content": "x"}])
    assert ei.value.code == ERR_TIMEOUT
    assert len(calls) == 3


def test_success_with_meta():
    def responder(req):
        return ok_response()

    gw = ModelGateway(make_config(), client=httpx.Client(transport=StubTransport(responder)), sleep=lambda s: None)
    r = gw.chat([{"role": "user", "content": "东楼停水"}], prompt_version="v1.2.0")
    assert r.meta.schema_ok and r.meta.input_sha256 and r.meta.prompt_version == "v1.2.0"
    assert r.meta.input_length > 0


# ---------- T36 协议兼容 ----------
def test_protocol_request_headers_and_path():
    stub = StubTransport(lambda req: ok_response())
    gw = ModelGateway(make_config(), client=httpx.Client(transport=stub), sleep=lambda s: None)
    gw.chat([{"role": "user", "content": "x"}])
    req = stub.requests[0]
    assert req.url.path == "/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer SECRET"
    body = json.loads(req.content)
    assert {"model", "messages", "temperature"} <= set(body)


def test_protocol_free_text_not_treated_as_structured():
    def responder(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": "这是一句自由文本"}}]})

    gw = ModelGateway(make_config(), client=httpx.Client(transport=StubTransport(responder)), sleep=lambda s: None)
    r = gw.chat([{"role": "user", "content": "x"}])
    with pytest.raises(SchemaError):
        parse_extraction(r.content, raw_text="原文")


# ---------- T32 schema 与 prompt ----------
def test_parse_extraction_valid():
    content = json.dumps({"states": [{"raw_mention": "东楼男卫", "state_word": "已恢复",
                                       "unresolved_time": False, "evidence": "东楼男卫已恢复供水"}]})
    resp = parse_extraction(content, raw_text="东楼男卫已恢复供水")
    assert resp.states[0].state_word == "已恢复"


def test_parse_extraction_fabricated_evidence_rejected():
    content = json.dumps({"states": [{"raw_mention": "东楼男卫", "state_word": "已恢复",
                                       "unresolved_time": False, "evidence": "凭空捏造的原文"}]})
    with pytest.raises(SchemaError) as ei:
        parse_extraction(content, raw_text="东楼男卫停水")
    assert "自造原文" in str(ei.value)


def test_parse_extraction_bad_schema_rejected():
    with pytest.raises(SchemaError):
        parse_extraction('{"states": "not a list"}', raw_text="x")


def test_prompts_have_version_and_counterexamples():
    prompts = all_prompts()
    assert set(prompts) == {"relative_time", "state_boundary", "alias"}
    assert all("prompt-version:" in v for v in prompts.values())
    assert "已复位未试运行" in prompts["state_boundary"]
    assert "昨夜一点" in prompts["relative_time"]


def test_response_format_json_schema():
    r = response_format()
    assert r["type"] == "json_schema" and r["json_schema"]["strict"] is True


# ---------- T34 审计 ----------
def test_model_audit_traceable(tmp_path):
    conn = connect(tmp_path / "a.db")
    meta = CallMeta(model="m", prompt_version="v1", input_sha256="abc", input_length=10,
                    elapsed_ms=12, retries=1, degraded=False, schema_ok=True)
    record_call(conn, "fact-1", meta)
    calls = calls_for_fact(conn, "fact-1")
    assert len(calls) == 1
    assert {"model", "prompt_version", "input_sha256", "elapsed_ms", "retries", "schema_ok"} <= set(calls[0]["payload"])
    assert "原文" not in json.dumps(calls[0]["payload"], ensure_ascii=False)


# ---------- T35 降级 ----------
def test_fallback_rule_extract():
    ep = Episode.build(source_kind="duty_log_file", source_ref="n.xlsx", row_no=3,
                       occurred_at="2026-11-22T07:00:00Z", reference_time="2026-11-22T08:00:00Z",
                       raw_text="东楼三层男卫生间停水中", payload={"facility_name": "东楼三层男卫生间", "state_word": "停水"})
    facts = rule_extract([ep])
    assert len(facts) == 1 and facts[0].state == "未闭环"


def test_degraded_writeback_blocked():
    batch = HandoverBatch(batch_ref="B", handover_date="2026-11-22", shift_id="night",
                          acknowledged_by="a", received_by="b", degraded=True)
    with pytest.raises(PermissionError) as ei:
        assert_writeback_allowed(batch)
    assert "禁止写回" in str(ei.value)


def test_degraded_notice_and_report():
    assert "人工逐条核对" in DEGRADED_NOTICE
    report = degraded_vs_normal_report(30, 50)
    assert "下降" in report and "40.0%" in report
