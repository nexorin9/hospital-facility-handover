# 实测截图（真实运行采集）

本目录的截图全部来自**目标环境的真实运行**，不是设计稿、示意图或概念图。

| 文件 | 采集方式 | 说明 |
|------|----------|------|
| `ui-main.png` | PySide6 离屏渲染真控件 + 真 `theme.qss` | 主屏满数据：查询区 / 筛选 / 自绘时间轴 / 现状稿表格 / 依据抽屉 / 签认区；表格数据经 `service.absorb_inbox` → `service.query_draft` 真判定产出 |
| `ui-empty.png` | 同上 | 空态：无素材时的引导文案与「读入 inbox / 拉取工单增量」下一步动作 |
| `ui-error.png` | 同上 | 错态：区分取数失败，给出原因与重试动作 |
| `ui-loading.png` | 同上 | 加载态：说明正在拉取什么，不用笼统转圈 |
| `ui-main-1440x900.png` / `ui-main-1280x800.png` / `ui-main-1024x768.png` | 同上 | 三档宽度，验证布局不塌（表格滚动、抽屉滚动） |
| `terminal-replay.png` | 真跑 `cli replay` 的 stdout 转图 | 终端会话：班次锚点 / 新读入计数 / 意图 / 现状稿逐条带依据行号 |
| `terminal-doctor.png` | 真跑 `cli doctor` 的 stdout 转图 | 终端会话：配置自检与数据库可写性 |
| `export-draft-csv.png` | 真导出的现状稿 CSV 片段 | 输出报告：批次 / 班次 / 设施 / 状态 / 依据单据与行号 |
| `export-audit.png` | 真导出审计包内 `audit-chain.json` 片段 | 输出报告：事实 → 出处 → 写回 → 回执的审计链 |
| `theme-specimen*.png` / `_skeleton/` | 主题令牌样本与灰度骨架 | 视觉目标参照（令牌与版式骨架），非业务实测 |

采集脚本：`tools/capture_real.py`（`QT_QPA_PLATFORM=offscreen python3 tools/capture_real.py`）。
采集前金标准与全量回归必须全绿，否则截的是没跑通的界面。

## 视觉目标 vs 实测

`docs/concepts/visual-target.md` 是**视觉目标**（对标商业项目的克制与数据密度），
本目录 `ui-*.png` 是**实测渲染**。两者在版式结构与信息层级上对齐；差异在于：实测受
离线字体回退、离屏渲染无原生窗口装饰、以及表格行数受窗口高度限制（用滚动承载）影响，
不声称像素级一致。
