# 设计规范：院区设施状态检索与交接系统

> 本文件是界面层的**落地契约**：颜色、字号、间距、圆角、时长只能来自令牌，
> 界面代码里出现裸值即视为不合格。硬约束见 `uis/UI_BASELINE.md`。

---

## 一、令牌真源与生成链

```
design-system/default/tokens.json     ← 唯一真源（DTCG 结构，浅色/深色两套）
        │  src/hospital_handover/ui/theme.py
        ├──────────────→ design-system/default/tokens.css      （CSS 变量导出）
        ├──────────────→ src/hospital_handover/ui/theme.qss     （浅色，Qt 装载）
        └──────────────→ src/hospital_handover/ui/theme.dark.qss（深色，Qt 装载）
```

改令牌的唯一正确姿势：改 `tokens.json` → 重跑

```bash
python -m hospital_handover.ui.theme --write
```

`tests/test_theme.py` 会比对**落盘产物与生成器输出是否逐字一致**，忘了重新生成会红。
`design-system/default/tokens.json` 由 `cf_ui_ref.py --design-system` 生成骨架后按
`uis/UI_BASELINE.md` 逐项改写；**重跑那个生成器会覆盖改写结果**，改完须重新核对基线。

### 令牌键 ↔ 代码对应

| 令牌键 | 取值示例 | 代码入口 | 用在哪 |
|---|---|---|---|
| `color.*` | `color.brand` | `theme.resolve_tokens()` → QSS 注入 | 全部控件配色 |
| `font.family.sans` | 中文系统字体栈 | `theme.QSS_TEMPLATE` | 全局正文字体 |
| `font.family.mono` | 等宽字体栈 | `theme.tabular_font()` | 表格数字列、时间列 |
| `font.size.*` | `font.size.base` = 14 | QSS `font-size` | 四级文字层级 |
| `font.weight.*` | `font.weight.medium` = 500 | QSS `font-weight` | 标题、状态标签 |
| `space.*` | `space.4` = 16 | QSS `padding` / `margin` | 8px 栅格 |
| `radius.*` | `radius.md` = 6 | QSS `border-radius` | 控件圆角 |
| `shadow.*` | card / overlay / modal | CSS 变量导出 | Web 面板（Qt 侧见 §七） |
| `duration.*` | `duration.3` = 240ms | `theme.motion_duration_ms()` | 动效三处 |
| `size.*` | `size.control` = 36 | QSS `min-height` / `max-height` | 控件与表格尺寸 |

---

## 二、色板

主色**深青**（机构识别色方向），只用于主按钮、选中态、关键数据，不作大面积背景。
中性层先建立，卡片靠 hairline 边框 + surface 层级区分，不靠大色块。

### 浅色（默认）

| 角色 | 令牌 | 值 | 用途 |
|---|---|---|---|
| 页面背景 | `color.page` | `#F7F8F8` | 比纯白柔和，长时间看不刺眼 |
| 卡片背景 | `color.surface` | `#FFFFFF` | 表格、卡片、弹出层 |
| 弱底 | `color.surface-muted` | `#F1F4F5` | 表头、次级区块 |
| 分隔线 | `color.border` | `#E3E7EA` | 1px hairline |
| 控件边框 | `color.border-strong` | `#CFD6DA` | 输入框、按钮描边 |
| 主文字 | `color.text` | `#1A1F24` | 不用纯黑 |
| 次要文字 | `color.text-secondary` | `#5B6670` | 说明、时间、来源 |
| 占位文字 | `color.text-placeholder` | `#98A2AC` | placeholder 与禁用态 |
| 主色 | `color.brand` | `#0F6E6A` | 深青：主按钮、选中态、焦点环 |
| 主色悬停 | `color.brand-hover` | `#0B5B58` | |
| 主色按下 | `color.brand-active` | `#084846` | |
| 主色浅底 | `color.brand-subtle` | `#E4F1F0` | 选中行底色 |

### 语义四色（状态专用，不得挪作装饰）

| 语义 | 令牌 | 值 | 场景 |
|---|---|---|---|
| danger | `color.danger` | `#B42318` | 违规、失败、必须处理 |
| warning | `color.warning` | `#B54708` | 待确认、临界 |
| success | `color.success` | `#067647` | 通过、已闭环 |
| info | `color.info` | `#175CD3` | 提示、说明 |

> 状态**同时带文字**（「未闭环 / 处置中 / 已处置 / 已恢复」），不靠颜色单独承载含义
> （WCAG 1.4.1）；色觉障碍用户读得懂。

### 深色（独立令牌组，不是浅色反相）

| 角色 | 令牌 | 值 |
|---|---|---|
| 页面背景 | `color.page` | `#12181A` |
| 卡片背景 | `color.surface` | `#1A2225` |
| 主文字 | `color.text` | `#E6EDEF` |
| 次要文字 | `color.text-secondary` | `#A3B1B6` |
| 主色 | `color.brand` | `#2AA39D`（暗底可读变体） |
| danger / warning / success / info | 同名令牌 | `#F97066` / `#FDB022` / `#47CD89` / `#53B1FD` |

深浅两组的**令牌键完全一致**（`tests/test_theme.py` 断言），切换配色只换值不换结构。

### 对比度（WCAG 2.2）

正文与次要文字在页面底色上、主按钮文字在主色上、语义四色在卡片底色上，
**均 ≥ 4.5:1**，由 `tests/test_theme.py` 按 WCAG 相对亮度公式逐条计算断言。

---

## 三、字体层级

中文字体栈（**不引入需联网加载的中文字体**，院内网通常出不去）：

```
-apple-system, BlinkMacSystemFont, "PingFang SC", "HarmonyOS Sans SC",
"Source Han Sans SC", "Microsoft YaHei", system-ui, sans-serif
```

数字列等宽字体栈：`ui-monospace, "SF Mono", Menlo, Consolas, "Courier New", monospace`。

| 层级 | 令牌 | 值 | 用途 | 代码挂点 |
|---|---|---|---|---|
| L1 页面主标题 | `font.size.xl` | 20px | 主屏标题 | `QLabel[role="title"]` |
| L2 区块标题 | `font.size.lg` | 16px | 卡片标题 | `QLabel[role="heading"]` |
| L3 正文 | `font.size.base` | 14px | 正文、表单、按钮 | `QWidget` 默认 |
| L4 表格正文 | `font.size.sm` | 13px | 表格单元格 | `QTableView` |
| L5 辅助 | `font.size.xs` | 12px | 表头、说明、标签 | `QHeaderView::section`、`QLabel[role="caption"]` |
| L6 标记 | `font.size.2xs` | 11px | 单位、轴标签 | 状态栏 |

字号阶梯 11 / 12 / 13 / 14 / 16 / 20 / 26 / 32 递增（`font.size.2xl`、`3xl` 留给概览数字）。
字重只用 400 / 500 / 600——中文里 700 以上会糊。

**数字对齐**：QSS 不支持 `font-variant-numeric: tabular-nums`，Qt 侧用
`theme.tabular_font()`（等宽字体）达到同样效果；表格的时间列、计数列必须走它，
否则数字会跳字。

---

## 四、间距栅格与尺寸

基数 4、8 为主格；全部间距是 4 的倍数（`tests/test_theme.py` 断言）。

| 令牌 | 值 | 用途 |
|---|---|---|
| `space.1` | 4px | 图标与文字间距 |
| `space.2` | 8px | 相邻控件、紧凑单元格 |
| `space.3` | 12px | 表单行内间距 |
| `space.4` | 16px | 卡片内边距、区块间距 |
| `space.5` | 20px | 宽松内边距 |
| `space.6` | 24px | 区块之间 |
| `space.8` | 32px | 大区块之间 |
| `space.10` | 40px | 页面顶部留白 |

| 尺寸令牌 | 值 | 用途 |
|---|---|---|
| `size.control-sm` | 32px | 小按钮、滚动条把手 |
| `size.control` | 36px | 按钮、输入框标准高 |
| `size.control-lg` | 44px | 主操作触达目标 |
| `size.row` | 36px | 表格标准行高 |
| `size.row-compact` | 32px | 紧凑行 |
| `size.row-action` | 44px | 可点击行 |
| `size.header` | 40px | 表头高 |
| `size.sidebar` | 240px | 左侧栏固定宽 |
| `size.content-max` | 1280px | 内容区最大宽 |

圆角三档：`radius.sm` 4px（标签、进度条）、`radius.md` 6px（按钮、输入框、卡片）、
`radius.lg` 8px（浮层）。阴影三级：card / overlay / modal，**不超过三级**。

---

## 五、动效

| 令牌 | 值 | 用途 |
|---|---|---|
| `duration.1` | 120ms | 按钮、开关、勾选 |
| `duration.2` | 180ms | 悬停、展开、tooltip |
| `duration.3` | 240ms | 面板、抽屉、弹窗 |
| `duration.4` | 320ms | 路由切换、视图过渡 |

**动效只保留三处**（`theme.MOTION_PLAN`）：按钮按下位移 1px（`duration.1`）、
面板进出（`duration.3`）、视图切换（`duration.4`）。其余保持静态。

降级：Web 端用 `@media (prefers-reduced-motion: reduce)`；Qt 侧对应
`theme.reduced_motion_enabled()`（读环境变量 `HH_REDUCED_MOTION`），
开启后 `theme.motion_duration_ms()` 返回 0——**动效关闭但信息不丢失**
（进度条改为静态色块，提示改为直接显示文案）。

---

## 六、控件状态表（七态齐备）

| 状态 | 触发 | QSS 规则 | 视觉 |
|---|---|---|---|
| 默认 | 常态 | 基础选择器 | 白底、1px 控件边框、主文字色 |
| 悬停 | 鼠标悬停 | `:hover` | 底色转 `row-hover`，边框转 `brand-border` |
| 按下 | 鼠标按下 | `:pressed` | 底色转 `surface-muted`，边框转 `brand-active`，位移 1px |
| 焦点可见 | 键盘聚焦 | `:focus` | 2px `ring` 描边（**禁止 outline:none 了事**） |
| 禁用 | 不可用 | `:disabled` | `surface-muted` 底 + `text-placeholder` 字 |
| 加载 | 正在处理 | `[state="loading"]` | 进度条 + 「正在拉取…」文案，不给笼统转圈 |
| 空 | 无数据 | `[state="empty"]` | 引导文案 + 下一步动作（拖入文件 / 扫描 inbox） |
| 错 | 出错 | `[state="error"]` | `danger` 描边 + `danger-subtle` 底 + 具体原因与重试动作 |

状态切换用 `theme.set_state(widget, "error")`——Qt 的动态属性选择器要求属性变更后
**重新抛光控件**（`style.unpolish()` → `style.polish()`），该函数已经做了。

### 已覆盖的控件类（≥10 类，基线硬指标）

`QWidget` · `QMainWindow` · `QLabel` · `QPushButton` · `QToolButton` · `QLineEdit` ·
`QTextEdit` · `QPlainTextEdit` · `QSpinBox` · `QDoubleSpinBox` · `QDateTimeEdit` ·
`QComboBox` · `QCheckBox` · `QRadioButton` · `QTableView` · `QHeaderView` ·
`QTableCornerButton` · `QScrollBar` · `QTabWidget` · `QTabBar` · `QMenuBar` ·
`QMenu` · `QStatusBar` · `QToolTip` · `QProgressBar` · `QGroupBox` · `QSplitter` ·
`QListWidget` · `QTreeWidget` · `QFrame` · `QStackedWidget`

---

## 七、QSS 的三条先天限制与替代做法

| QSS 不支持 | 本项目的做法 |
|---|---|
| `box-shadow` | 卡片分层用 hairline 边框 + `surface` 层级表达；阴影令牌只用于 CSS 导出 |
| `font-variant-numeric: tabular-nums` | `theme.tabular_font()` 等宽字体，数字列不跳字 |
| `transition` / `@media` | `QPropertyAnimation` + `theme.motion_duration_ms()`；降级走 `HH_REDUCED_MOTION` |

> QSS 无 `rem`，字号一律 `px`（基线的 rem 规则是 Web 端约束）；所有字号仍来自
> `font.size.*` 令牌，代码里没有裸字号。

---

## 八、图标清单

图标一律用 **Lucide SVG**，本地打包在 `src/hospital_handover/ui/assets/icons/`，
**禁止 emoji 当图标**（这是「像 demo」的最强信号）。图标与文字并排留 `space.1`（4px），
尺寸随字号走（14 / 16 / 20）。

| 图标（Lucide 名） | 用途 | 出现位置 |
|---|---|---|
| `refresh-cw` | 拉取当班素材 | 托盘菜单、查询区 |
| `file-search` | 生成现状稿 | 主操作按钮 |
| `send` | 写回交接 | 依据面板 |
| `log-out` | 退出 | 托盘菜单 |
| `circle-alert` | 错态 | 错态区块 |
| `loader-circle` | 加载态 | 加载区块 |
| `circle-check` | 已恢复 / 已签认 | 状态标签 |
| `clock` | 生效时间 | 表格时间列 |
| `file-text` | 依据原文 | 依据面板 |
| `search` | 查询入口 | 查询区 |
| `chevron-right` | 层级/路径 | 依据链 |

---

## 九、视觉验收

```bash
python3 ../cf_ui_ref.py --audit .          # 机检，error 必须清零
python3 -m pytest tests/test_theme.py -q   # 令牌一致性、对比度、裸色值
python3 tools/capture_theme_specimen.py    # 离屏渲染主题样张
```

主题样张落 `docs/screenshots/theme-specimen.png`（浅色）与 `theme-specimen.dark.png`（深色），
是**真实 Qt 控件 + 真实 theme.qss 的离屏渲染**，用于核对令牌确实落到控件上；
产品主屏截图在界面骨架与收尾任务里补。
