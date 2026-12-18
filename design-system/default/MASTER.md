# Design System Master File

**Project:** 院区设施状态检索与交接系统
**Token files:** `tokens.json`（DTCG 结构，真源）/ `tokens.css`（CSS 变量导出）
**Qt 产物:** `src/hospital_handover/ui/theme.qss`（浅色）、`theme.dark.qss`（深色）
**硬约束:** `uis/UI_BASELINE.md`（冲突时以基线为准）
**完整规范:** `docs/DESIGN.md`

---

> **注意：** 本文件原由 `cf_ui_ref.py --design-system` 自动生成，其中的绿色暗色主调
> 与衬线正文字体**已按 `uis/UI_BASELINE.md` 整体改写**（主色改深青、正文改中文系统
> 字体栈、补齐语义四色与字号阶梯 / 间距栅格 / 圆角 / 时长四组令牌）。
> 重跑生成器会覆盖 `tokens.json`，改完须重新按基线核对。

**Design Dials:** 主色深青 `#0F6E6A` | 动效 4 档（120/180/240/320ms，只用三处） | 密度 7/10（核查类表格工作台）

---

## Global Rules

### 1. 令牌先行

颜色、字号、间距、圆角、时长一律来自 `tokens.json`，经 `ui/theme.py` 注入 QSS。
代码里除 `0`、`1px`、`100%` 外不得出现裸值。**QSS 模板里不夹带任何具体色值**，
只有 `{{令牌路径}}` 占位符。

### 2. 一屏一个主角

每个屏幕只指定一个主任务：主屏主角是**现状稿表格**，其余（查询区、依据面板、状态条）
按「侧栏 / 顶栏 + 主内容区」的中后台布局退居次级。两枚同权重主按钮视为未设计。

### 3. 七态齐备

默认、悬停、按下、焦点可见、禁用、加载、空与错。核查类产品的实际场景是
「数据脏、网络抖、用户点错」，只做默认态等于只做了演示。状态用 QSS 动态属性
（`[state="loading"|"empty"|"error"]`）落地，切换走 `theme.set_state()`。

### 4. 语义四色不得挪用

danger `#B42318` / warning `#B54708` / success `#067647` / info `#175CD3`，
只用于状态，不得当装饰色。状态同时带文字，不靠颜色单独承载含义。

### 5. 数字列等宽

时间列、计数列必须走 `theme.tabular_font()`（QSS 无 `font-variant-numeric`），
否则数字跳字，一眼就像随手写的。

---

### 三条红线

1. 代码里除 `0`、`1px`、`100%` 外不得出现裸值，一律走令牌。
2. 每个可交互元素必须有焦点可见样式（`:focus` 2px 焦点环），禁止 `outline: none` 了事。
3. Web 端必须有 `prefers-reduced-motion` 降级；Qt 端必须有 `theme.qss` 覆盖十类以上控件。

### 验收

```bash
python3 cf_ui_ref.py --audit <项目根>
python3 -m pytest tests/test_theme.py -q
```

未通过项逐条修，不通过的交付视为未完成。
