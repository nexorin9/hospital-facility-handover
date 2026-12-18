"""院域抽取强 schema 与响应解析（T32）。

模型只产出结构化字段，不产出自由文本；证据字段必须引用 Episode.raw_text 的
原文片段，不允许模型自造原文（校验时对照 raw_text）。校验失败抛显式错误。
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field, ValidationError

from ..models import FacilityState

PROMPT_VERSION = "v1.2.0"


class ExtractionResponse(BaseModel):
    """模型响应：FacilityState 候选列表（无自由文本字段）。"""

    states: list[FacilityState] = Field(default_factory=list)


class SchemaError(Exception):
    pass


def parse_extraction(content: str, *, raw_text: str) -> ExtractionResponse:
    """解析模型响应为强 schema；evidence 必须出现在原文中。"""
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError) as exc:
        raise SchemaError(f"响应不是合法 JSON：{exc}") from exc
    try:
        resp = ExtractionResponse.model_validate(data)
    except ValidationError as exc:
        raise SchemaError(f"响应不合 FacilityState schema：{exc}") from exc
    for state in resp.states:
        evidence = (state.evidence or "").strip()
        if evidence and evidence not in raw_text:
            raise SchemaError(f"evidence 不在原文中（不允许模型自造原文）：{evidence[:40]}")
    return resp


def response_format() -> dict:
    """OpenAI-compatible structured output 的 response_format（强 schema）。"""
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "facility_state_extraction",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "states": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "raw_mention": {"type": "string"},
                                "state_word": {"type": "string"},
                                "valid_at": {"type": ["string", "null"]},
                                "unresolved_time": {"type": "boolean"},
                                "evidence": {"type": "string"},
                            },
                            "required": ["raw_mention", "state_word", "unresolved_time", "evidence"],
                        },
                    }
                },
                "required": ["states"],
            },
        },
    }
