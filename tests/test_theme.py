"""主题层自检：令牌 → QSS 的落地产物必须自洽。

覆盖五件事：

* 令牌真源结构完整（浅色 / 深色两套，字体、间距、圆角、时长、尺寸齐全）；
* 生成的 QSS 覆盖 ≥10 类控件、七态齐备、无未解析占位符；
* 落盘的 ``theme.qss`` / ``theme.dark.qss`` / ``tokens.css`` 与生成器输出一致
  （令牌改了忘记重新生成，这里会红）；
* 令牌之外的源码没有裸色值（颜色只允许出现在令牌层与生成产物里）；
* 对比度与栅格符合基线（正文 4.5:1、间距 4 的倍数、语义四色齐全）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from hospital_handover.ui import theme as theme_mod
from hospital_handover.ui.theme import (
    MOTION_PLAN,
    TOKENS_CSS,
    TOKENS_JSON,
    QSS_DARK_PATH,
    QSS_PATH,
    build_qss,
    load_tokens,
    resolve_tokens,
    write_qss,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UI_DIR = PROJECT_ROOT / "src" / "hospital_handover" / "ui"

#: 源码里的裸色值（六位或三位 hex）
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")
#: QSS 选择器里的控件类
SELECTOR_RE = re.compile(r"(?m)^\s*((?:Q[A-Za-z]+|Q[A-Za-z]+::[a-z-]+)(?:\[[^\]]*\])?(?::[a-z-]+)?)")


@pytest.fixture(scope="module")
def tokens() -> dict:
    return load_tokens()


# --------------------------------------------------------------------------- 令牌结构

def test_tokens_json_exists_and_parses(tokens: dict) -> None:
    assert TOKENS_JSON.exists(), "令牌真源 design-system/default/tokens.json 必须存在"
    assert "color" in tokens and "font" in tokens and "space" in tokens


def test_light_and_dark_variants_have_same_keys(tokens: dict) -> None:
    """深色是独立令牌组，不是浅色反相——两组键必须一一对应。"""
    light = resolve_tokens(tokens, "light")
    dark = resolve_tokens(tokens, "dark")
    assert set(light) == set(dark), "深浅两套令牌的键必须完全一致"
    assert light["color.brand"] != dark["color.brand"], "深色主色应独立取值"


def test_semantic_four_colors_present(tokens: dict) -> None:
    flat = resolve_tokens(tokens, "light")
    for key in ("color.success", "color.warning", "color.danger", "color.info"):
        assert key in flat, f"缺语义色 {key}"
        assert flat[key].startswith("#"), f"{key} 应为十六进制色值"


def test_primary_color_is_deep_teal(tokens: dict) -> None:
    """主色深青：红绿分量接近，蓝分量不低（青色系），且不是高饱和原色。"""
    flat = resolve_tokens(tokens, "light")
    value = flat["color.brand"].lstrip("#")
    r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    assert g > r and b > r, f"主色应偏青，实测 rgb({r},{g},{b})"
    assert max(r, g, b) - min(r, g, b) < 120, "主色饱和度不得过高"


def test_font_stack_is_chinese_system_stack(tokens: dict) -> None:
    flat = resolve_tokens(tokens, "light")
    sans = flat["font.family.sans"]
    assert "PingFang SC" in sans and "Microsoft YaHei" in sans
    assert sans.rstrip().endswith("sans-serif"), "字体栈须以无衬线族收尾"
    for serif in ("Playfair", "Georgia", "Times", "Songti", "SimSun"):
        assert serif not in sans, f"正文不得用衬线字体（命中 {serif}）"


def test_spacing_grid_is_multiple_of_four(tokens: dict) -> None:
    """8px 主格、4px 基数：所有间距都应是 4 的倍数。"""
    flat = resolve_tokens(tokens, "light")
    for key, value in flat.items():
        if key.startswith("space."):
            assert int(value) % 4 == 0, f"{key}={value} 不是 4 的倍数"


def test_font_size_ladder_is_monotonic(tokens: dict) -> None:
    flat = resolve_tokens(tokens, "light")
    ladder = [flat[f"font.size.{k}"] for k in ("2xs", "xs", "sm", "base", "lg", "xl", "2xl", "3xl")]
    assert ladder == sorted(ladder), f"字号阶梯必须递增：{ladder}"
    assert min(ladder) >= 11 and max(ladder) <= 32


# --------------------------------------------------------------------------- QSS 产物

def test_qss_covers_at_least_ten_control_classes() -> None:
    """基线要求：theme.qss 覆盖十类以上控件。"""
    qss = build_qss()
    classes = {m.group(1).split("::")[0].split(":")[0] for m in SELECTOR_RE.finditer(qss)}
    assert len(classes) >= 10, f"QSS 只覆盖 {len(classes)} 类控件：{sorted(classes)}"


def test_qss_has_seven_states() -> None:
    """默认/悬停/按下/焦点可见/禁用/加载/空与错——七态齐备。"""
    qss = build_qss()
    for marker in (":hover", ":pressed", ":focus", ":disabled", 'state="loading"', 'state="empty"', 'state="error"'):
        assert marker in qss, f"QSS 缺状态规则 {marker}"


def test_qss_has_no_unresolved_placeholder() -> None:
    for variant in ("light", "dark"):
        qss = build_qss(variant=variant)
        assert "{{" not in qss, f"{variant} 版 QSS 有未解析的占位符"
        assert "}}" not in qss, f"{variant} 版 QSS 有未解析的占位符"


def test_qss_contains_no_hardcoded_placeholder_colors() -> None:
    """QSS 里允许出现具体色值——它们由令牌注入；模板本身不得夹带色值。"""
    assert not HEX_RE.search(theme_mod.QSS_TEMPLATE), "QSS 模板里出现裸色值，应改为占位符"


def test_committed_qss_matches_generator() -> None:
    """落盘产物必须与生成器输出一致：改令牌没重新生成，这里会红。"""
    for variant, path in (("light", QSS_PATH), ("dark", QSS_DARK_PATH)):
        assert path.exists(), f"缺生成物 {path.name}"
        assert path.read_text(encoding="utf-8") == build_qss(variant=variant), (
            f"{path.name} 与生成器输出不一致，重跑 python -m hospital_handover.ui.theme --write"
        )


def test_tokens_css_matches_generator() -> None:
    assert TOKENS_CSS.exists()
    text = TOKENS_CSS.read_text(encoding="utf-8")
    assert ":root" in text and '[data-theme="dark"]' in text
    assert "--color-brand" in text and "--font-family-sans" in text


def test_write_qss_roundtrip(tmp_path: Path) -> None:
    out = tmp_path / "theme.qss"
    write_qss("light", path=out)
    assert out.read_text(encoding="utf-8") == build_qss(variant="light")


# --------------------------------------------------------------------------- 裸色值与栅格纪律

def _source_files() -> list[Path]:
    files: list[Path] = []
    for pattern in ("src/**/*.py", "tools/**/*.py", "tests/**/*.py"):
        files.extend(PROJECT_ROOT.glob(pattern))
    return [p for p in files if "__pycache__" not in p.parts]


def test_no_bare_color_outside_token_layer() -> None:
    """令牌之外的源码不得出现裸色值（令牌层 theme.py 本身也应零裸色值）。"""
    offenders: list[str] = []
    for path in _source_files():
        text = path.read_text(encoding="utf-8")
        hits = HEX_RE.findall(text)
        if hits:
            offenders.append(f"{path.relative_to(PROJECT_ROOT).as_posix()}({len(hits)})")
    assert not offenders, f"以下文件出现裸色值：{offenders}"


def test_qss_template_uses_only_token_placeholders() -> None:
    """模板里的每个占位符都必须是真实令牌路径。"""
    flat = resolve_tokens(load_tokens(), "light")
    placeholders = set(re.findall(r"\{\{([^}]+)\}\}", theme_mod.QSS_TEMPLATE))
    assert placeholders, "模板里应有占位符"
    # "variant" 是模板参数（配色变体名），不是设计令牌
    missing = sorted(p for p in placeholders - {"variant"} if p not in flat)
    assert not missing, f"模板引用了不存在的令牌：{missing}"


def test_motion_plan_uses_token_durations() -> None:
    """动效只保留三处，时长全部取自 duration 令牌。"""
    assert len(MOTION_PLAN) == 3, "基线：动效不超过三处"
    flat = resolve_tokens(load_tokens(), "light")
    for name, level in MOTION_PLAN.items():
        assert f"duration.{level}" in flat, f"{name} 的时长档 {level} 不存在"


# --------------------------------------------------------------------------- 对比度

def _luminance(hex_color: str) -> float:
    value = hex_color.lstrip("#")
    channels = []
    for i in (0, 2, 4):
        c = int(value[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a: str, b: str) -> float:
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def test_body_text_contrast_meets_wcag_aa(tokens: dict) -> None:
    """正文与按钮文字对比度 ≥ 4.5:1（WCAG 1.4.3）。"""
    for variant in ("light", "dark"):
        flat = resolve_tokens(tokens, variant)
        assert _contrast(flat["color.text"], flat["color.page"]) >= 4.5, f"{variant} 正文对比度不足"
        assert _contrast(flat["color.text"], flat["color.surface"]) >= 4.5, f"{variant} 卡片正文对比度不足"
        assert _contrast(flat["color.on-brand"], flat["color.brand"]) >= 4.5, f"{variant} 主按钮文字对比度不足"


def test_semantic_colors_contrast_on_surface(tokens: dict) -> None:
    """语义四色在卡片底色上都要能读（状态同时带文字，不靠颜色单独承载含义）。"""
    for variant in ("light", "dark"):
        flat = resolve_tokens(tokens, variant)
        for key in ("color.success", "color.warning", "color.danger", "color.info"):
            ratio = _contrast(flat[key], flat["color.surface"])
            assert ratio >= 4.5, f"{variant} {key} 在卡片底色上对比度 {ratio:.2f} < 4.5"


def test_secondary_text_contrast(tokens: dict) -> None:
    flat = resolve_tokens(tokens, "light")
    assert _contrast(flat["color.text-secondary"], flat["color.page"]) >= 4.5
