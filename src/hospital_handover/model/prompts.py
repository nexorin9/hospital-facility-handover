"""院域抽取 prompt 集（T32）：相对时间 / 状态边界 / 别名候选三类，带版本号与反例。

模型只产出结构化字段；每类 prompt 带院内反例（「已复位未试运行」「昨夜十点」等）。
每次调用记录所用 prompt 版本（由 gateway 的 prompt_version 参数留痕）。
"""

from __future__ import annotations

from .schemas import PROMPT_VERSION

SYSTEM = (
    "你是院区后勤交接记录的抽取助手。只输出 JSON，不输出解释文字。"
    "每条记录抽取一个 FacilityState：设施说法、状态词、生效时刻、是否时间待确认、原文证据。"
    "evidence 必须逐字引用原文，禁止改写或自造。"
)


def _with_version(body: str) -> str:
    return f"[prompt-version:{PROMPT_VERSION}]\n{body}"


def relative_time_prompt(reference_time: str) -> str:
    return _with_version(
        f"{SYSTEM}\n任务：把相对时间表达解析为绝对时刻，锚点为班次时刻 {reference_time}（ISO-8601）。\n"
        "规则：以 REFERENCE TIME 为基准；解析不出就标 unresolved_time=true，valid_at 留空，绝不猜测。\n"
        "反例：「昨夜十点」在夜班锚点下是上一自然日 22:00；「昨夜一点」两种读法都成立 → 挂起；"
        "「前些天」「时间记不清」→ 挂起。"
    )


def state_boundary_prompt() -> str:
    return _with_version(
        f"{SYSTEM}\n任务：判定设施状态三词：已处置 / 已恢复 / 已签认。\n"
        "规则：工单『已完成』只映射已处置，不等于已恢复；签认只认双方签字记录。\n"
        "反例（必须判处置中，不得判已恢复）：「已复位未试运行」「已修好待观察」「已恢复待确认」"
        "「通水前观察中」。"
    )


def alias_prompt() -> str:
    return _with_version(
        f"{SYSTEM}\n任务：给出设施说法的别名候选，供归一到资产台账主键。\n"
        "规则：只列原文出现的说法与常见等价写法，不确定的候选也要列出并交由代码判唯一性；"
        "一对多时不猜。\n"
        "例子：「东楼三层男卫生间」「3F男卫」「东楼3层男卫生间」归一到同一设施。"
    )


def all_prompts() -> dict[str, str]:
    return {
        "relative_time": relative_time_prompt("2026-11-22T08:00:00Z"),
        "state_boundary": state_boundary_prompt(),
        "alias": alias_prompt(),
    }
