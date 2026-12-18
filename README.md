# 院区设施状态检索与交接系统

> 把当班的值班日志、工单导出与巡检记录拖进窗口，问一句「现在还有什么没恢复」，当场得到**逐条带生效时刻、带原始单据行号**的未闭环清单；接班人逐条签认后一次写回工单系统并拿回执号，上一班签认的处置结果自动成为这一班的输入。

面向**后勤总值班 / 设施值班**的桌面常驻小工具：只在院内工位机本地跑，数据不出科，
不连 HIS/EMR，不落任何患者可识别信息。

---

## 适用场景 / 目标岗位

| 岗位 | 什么时候用 | 得到什么 |
|------|------------|----------|
| 后勤总值班 | 每班交接那一刻（每日 1–2 次，夜班→早班最吃紧） | 一张「截至此刻仍未闭环」的设施清单，每条写明生效时刻与依据在原始单据的第几行 |
| 接班值班员 | 交班人逐条讲完、准备签字时 | 每条结论的原文出处，当场点开核对，不必再翻纸质值班本 |
| 设备 / 设施科 | 确认某个设施到底算不算「已恢复」 | 状态口径与生效时刻，以及这条结论后来被哪条记录推翻、什么时候被推翻 |
| 物业值班 | 只想看现状、不参与签认 | 只读的现状清单与出处说明，看不到签认与写回入口 |
| 信息科 | 迎检或归档时需要交接班记录 | 可导出的交接记录与审计链（事实 → 出处 → 调用记录 → 写回回执） |

---

## 能力要点

- **一次提问代替翻 4–5 处来源**：值班日志、工单导出、巡检表、纸质值班本、口头问询，收成一句「现在还有什么没恢复」。
- **每条现状都能点回原文**：清单行带原始单据名与行号，右侧依据面板直接显示原文片段，不让人再回去翻一遍。
- **旧结论作废而不是删除**：后来的「已恢复」到达后，前一条「停水中」自动写上失效时刻，但**留在账里**——事后能回答「这条结论后来被什么推翻」。
- **同一设施的三种叫法归到同一个主键**：「东楼三层男卫生间」「3F男卫」「东楼3层男卫生间」不再算成三个问题。
- **院内口语时间按班次锚点解析**：「昨夜十点」「今早七点」以当班锚点换算成绝对时刻；换算不出的**不猜**，单列为「时间待人工确认」。
- **状态三词不混**：已处置（维修动作做完）≠ 已恢复（已试运行可服务）≠ 已签认（双方确认交接）。工单系统的「已完成」只算已处置，仍要进交接清单。

---

## 快速开始

### 依赖

- Python **≥ 3.10**（院内工位机为 Windows 10/11，离线安装）
- 依赖包：`pydantic>=2.6`、`openpyxl>=3.1`、`httpx>=0.27`、`chardet>=5.2`、`PySide6>=6.6`
- 无需联网：字体、图标、模型端点均不在线拉取

### 安装

```bash
cd hospital-facility-handover

python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                                      # 以包方式安装，提供 python -m hospital_handover
```

### 配置

离线演示（规则降级出稿 + 本地写回替身）不需要凭据即可跑通；接院内系统时的凭据位一律从**环境变量**读，不写进代码、不写进日志：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `ITSM_API_TOKEN` | 无 | 工单系统读写令牌（出站写回交接时必填） |
| `ASSET_API_TOKEN` | 无 | 资产台账读取令牌（设施主键与别名的权威来源） |
| `LEDGER_DSN` | 无 | 只读 SQL 视图连接串（值班台账视图） |
| `LLM_BASE_URL` | 无 | 模型端点地址，OpenAI-compatible 协议 |
| `LLM_API_KEY` | 无 | 模型端点令牌 |
| `LLM_MODEL` | 无 | 模型名 |
| `LLM_TIMEOUT` | `30` | 单次调用超时（秒） |
| `HANDS_ON_BASE_URL` | 无 | 工单系统基址 |
| `HANDS_ON_ASSET_URL` | 无 | 资产台账基址 |
| `HANDS_ON_INBOX` | `inbox` | 素材投递目录（值班的 xlsx / csv 放这里） |

```bash
cp .env.example .env     # 参照填写，不要提交 .env
```

### 构建与验证

```bash
# 跑竖切验收测试（真实形态 xlsx → 带出处的现状稿）
pytest tests/test_slice.py -q

# 跑一次真实竖切：读样例值班日志，产出现状稿与事实账
python -m hospital_handover.cli draft \
  --inbox tests/samples --as-of 2026-11-22T08:00:00 \
  --db data/handover.db --out out

# 看看产出了什么
head -3 out/handover-draft.csv
```

### 主命令速查

```bash
# 生成截至某一时刻的现状稿（日常主路径）
python -m hospital_handover.cli draft --inbox inbox --as-of 2026-11-22T08:00:00

# 不指定 as-of：按当前 UTC 时刻出稿
python -m hospital_handover.cli draft --inbox inbox

# 重新生成合成语料（改动取数规则后用于回归，固定种子可复现）
python scripts/gen_corpus.py --out tests/samples/generated

# 桌面窗口（日常主路径：查询 → 出稿 → 签认 → 写回）
python -m hospital_handover

# 按班次回放（与界面同一条 service 代码路径）
python -m hospital_handover.cli replay --inbox inbox --shift 夜班 --as-of 2026-11-22T08:00:00

# 自检配置与数据库可写性（不写业务数据）
python -m hospital_handover.cli doctor
```

---

## 命令 / API / 配置说明

### 关键配置项

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| `--inbox` | `inbox` | 素材目录；当前支持值班日志 **xlsx** |
| `--as-of` | 当前 UTC | 截至时刻（ISO-8601，naive 视为 UTC）；决定哪些结论「此刻仍成立」 |
| `--db` | `data/handover.db` | 本机 SQLite 单文件路径，可整份复制给信息科归档 |
| `--out` | `out` | 产物目录：`handover-draft.csv`（现状稿）、`facts.jsonl`（事实账） |

### CLI 子命令 / 接口端点

| 命令或路径 | 用途 | 关键参数 |
|------------|------|----------|
| `python -m hospital_handover.cli draft` | 吸收当班素材并导出现状稿 | `--inbox` `--as-of` `--db` `--out` |
| `python -m hospital_handover.cli doctor` | 环境与连通自检（不写业务数据） | `--db`；缺项给可读提示，退出码 0 |
| `python -m hospital_handover.cli replay` | 按班次回放素材，输出班次末现状稿（与界面同 service 路径） | `--inbox` `--shift` `--question` `--as-of` `--db` `--out` |
| `python -m hospital_handover.cli export-audit` | 导出审计包（复用 `handover/export.py`） | `--db` `--out`（zip 路径） |
| `POST {HANDS_ON_BASE_URL}/api/v1/handovers` | 双方签认后写回交接并取回执号 | `Authorization: Bearer $ITSM_API_TOKEN`；头 `Idempotency-Key = sha256(handover_date\|shift_id\|batch_hash)`；体 `batch_ref / handover_date / shift_id / acknowledged_by / received_by / items[]`（条目 `item_key`） |

### 错误与降级

| 场景 | 表现 | 处理方式 |
|------|------|----------|
| 素材目录不存在 / 无 xlsx | 命令退出码 `2`，打印中文原因 | 核对 `--inbox` 路径；目录里放的是值班日志导出表 |
| 表头识别不出（列名不足 5 个匹配） | 抛 `HEADER_NOT_FOUND` 并带命中列数 | 该表不是本产品认识的导出表，请让信息科按约定列名导出 |
| 缺必需列（设施名称 / 事件与处置情况） | 抛 `MISSING_COLUMN`，列出缺哪几列 | 补齐列后重读；不整表拒收，其余行照常归一 |
| 单行缺设施名称或缺原文 | 该行进隔离区并计数，**不中断整批** | 在导入摘要里看被隔离的行号，人工补录后重投 |
| 整行空白 | 跳过并计入「空行跳过」 | 属正常导出噪声 |
| 时间解析不出 | 事实标 `时间待人工确认`，**不进现状稿** | 人工确认时刻后重跑；宁可挂起不误判 |
| 模型端点不可达 | 降级为规则抽取，每行标「抽取降级·请人工逐条核对」，**禁止写回** | 恢复端点后重跑；降级稿只能人工核对 |
| 写回超时 / 5xx | 批次留在待写回队列并记重试次数，事实账不变 | 按幂等键重放；不静默改数据 |
| 写回 401 / 403 | 不重试，直接报配置错误 | 检查 `ITSM_API_TOKEN` |

### 对接现有系统

| 形态 | 对端 | 协议 | 读/写 | 凭据位 | 当前状态 |
|------|------|------|--------|--------|----------|
| 文件投递 | 工单系统导出的值班日志 xlsx / csv(GB18030) | 文件 | 读 | 无 | **已实现**（xlsx 多表头/合并单元格 + csv 编码探测 + 脏行隔离） |
| 只读 SQL 视图 | 院内值班台账视图 `duty_view` | SQLite/数据库驱动（只读账号） | 读 | `LEDGER_DSN` | **已实现**（`ingest/sql_view.py`，inject 校验 + 行数上限） |
| 正式 REST 接口 | 工单系统工单增量 | HTTP + JSON | 读 | `ITSM_API_TOKEN` | **已实现**（`ingest/rest_api.py`，超时/错误码/退避） |
| 正式 REST 接口 | 资产台账设施与别名 | HTTP + JSON | 读 | `ASSET_API_TOKEN` | **已实现**（别名归一 `resolve/registry.py`） |
| 正式 REST 接口 | 工单系统 `POST /api/v1/handovers` | HTTP + JSON | **写** | `ITSM_API_TOKEN` | **已实现**（双方签认 + 幂等 + 回执号；测试用本地协议替身） |

三路取数（xlsx / csv / REST / SQL 视图）归一为同一 `Episode` 结构，
`conformance` 基准断言字段逐项一致（漂移来自实现而非数据）。
写回请求体字段规范见上表与 `docs/itsm-integration.md`，接口规范不随后端改动；
模型调用协议见 `docs/model-interface.md`（OpenAI-compatible，端点可换）。

---

## 典型场景

### 场景 1：后勤总值班每班交接前

1. 把当班值班日志 xlsx 放进 `inbox/`，或在窗口里直接拖进去；
2. 问一句「现在还有什么没恢复」，或直接看截至 08:00 的现状稿；
3. 逐条点开右侧依据面板，核对是不是同一件事、有没有更晚的记录；
4. 把要交代的条目导出 CSV，交给接班人逐条签认。

```bash
# 交接前出稿
python -m hospital_handover.cli draft --inbox inbox --as-of 2026-11-22T08:00:00

# 只看某条设施的依据行号
grep '东楼二层女卫生间' out/handover-draft.csv
```

### 场景 2：设备科确认「已处置」到底算不算恢复

1. 设备科在清单里看到某设施状态是「已处置（未试运行）」；
2. 点开依据面板，看到原文写的是「已更换应急照明并待白天复装」；
3. 系统按口径把「维修动作做完」与「已试运行可服务」分开：这一条**仍在待交接清单里**，不会被当成已恢复；
4. 设备科当天复装并试运行后写一条新记录，系统把旧结论作废并写上失效时刻。

```bash
# 查这条结论后来被什么推翻、什么时候被推翻
python -c "import json;[print(f['facility_label'],f['state'],f['valid_at'],'->',f['invalid_at']) for f in map(json.loads,open('out/facts.jsonl',encoding='utf-8')) if f['invalid_at']]"
```

### 场景 3：物业只读现状与出处

1. 物业值班只想知道院区当前有什么问题，不参与签认；
2. 在窗口的只读视图里看清单与出处说明，签认与写回入口对其不可见；
3. 需要留底时导出当前筛选结果 CSV，作为当班记录附件。

```bash
# 导出现状稿留底（界面里的导出与这里同一套代码路径）
python -m hospital_handover.cli draft --inbox inbox --as-of 2026-11-22T08:00:00 --out out
```

---

## 输出样例

### 现状稿 CSV 片段

列与 FactResult 对齐；每行带原始单据名、行号与原文引用（脱敏样例，设施名取自合成语料）：

```csv
fact_id,facility_id,facility_label,state,state_label,valid_at,invalid_at,source_ref,row_no,episode_id,quote
88952f81…,fac-fab12358c0,东楼二层女卫生间,未闭环,未闭环,2026-11-21T23:40:00Z,2026-11-22T08:30:00Z,duty_log_night.xlsx,7,dc8b7f61…,东楼二层女卫生间管道检修停水，已通知门诊导医台发布提示
a031b646…,fac-b231081756,门诊楼三层标本暂存间,已派单,已派单,2026-11-21T22:00:00Z,,duty_log_night.xlsx,30,1b7383ac…,昨夜十点门诊楼三层标本暂存间空调跳闸，室温超标，已通知设备科
4cf3fa38…,fac-754ee6e19b,急诊绿色通道,已处置,已处置（未试运行）,2026-11-22T02:40:00Z,2026-11-22T09:15:00Z,duty_log_night.xlsx,14,bebf6108…,急诊绿色通道照明灯具闪烁，已更换应急照明并待白天复装
```

### 终端回显

```text
[取数] duty_log_night.xlsx：读到 48 行，归一 46 条，空行跳过 1 行，隔离 1 行
        · 第 27 行隔离：设施名称为空，无法绑定设施主键
[现状稿] 截至时刻： 2026-11-22T08:00:00Z
[现状稿] 事实账 46 条（其中 25 条已被更新的结论作废，1 条时间待人工确认）
[现状稿] 待交接 17 条 → out/handover-draft.csv
[事实账] out/facts.jsonl
[事实账] 本次新增 Episode 46 条（重复跳过 0 条），新增事实 46 条，脏行隔离 1 行
```

### 事实账 JSONL 片段

一条事实一行 JSON；**已作废的旧事实同样留在账里**，带失效时刻与被谁推翻：

```json
{"fact_id":"fac-ef9a16fc01…","facility_id":"fac-ef9a16fc01","facility_label":"3F男卫","state":"处置中","state_label":"处置中","valid_at":"2026-11-22T06:30:00Z","invalid_at":"2026-11-22T06:45:00Z","expired_at":"2026-11-22T09:09:28Z","reference_time":null,"episodes":[{"episode_id":"7025a3ae…","source_ref":"duty_log_night.xlsx","row_no":22,"quote":"3F男卫渗水点已封堵，观察中未做通水试验，暂不判定恢复"}],"superseded_by":"bdcd929f…","unresolved_time":false}
```

### 实测截图

见 `docs/screenshots/`（界面渲染与终端会话输出，由离屏渲染在目标环境真实采集）。

---

## 概念 / 实测对照

### 视觉目标

`docs/concepts/visual-target.md` 是**结构化视觉目标卡**：起始态 / 首个可用瞬间 / 成形态三个画面，
以及配色、字体层级、间距栅格、动效四档与「必须可达的约束」。

本轮环境不具备图像生成能力，因此**不产出概念图**，也不放任何示意图占位——
避免与实测截图混淆。

### 实测证据

`docs/screenshots/` 下为真实运行采集的界面渲染与终端会话输出。

**主题层实测**（真实 Qt 控件 + 真实 `theme.qss` 离屏渲染，非设计稿）：
令牌是否真的落到控件上——控件七态、语义四色、焦点环、等宽数字列、hairline 分层——一眼可验。

![浅色主题样张：控件七态、现状稿表格、空/错/加载三态](docs/screenshots/theme-specimen.png)

![深色主题样张：独立令牌组，不是浅色反相](docs/screenshots/theme-specimen.dark.png)

产品主屏（查询区 + 筛选 + 时间轴 + 现状稿表格 + 依据抽屉 + 签认区）与终端会话输出均为实测：

![主屏满数据：真判定出的现状稿 + 依据抽屉](docs/screenshots/ui-main.png)

![空态：无素材时的引导与下一步动作](docs/screenshots/ui-empty.png)

![错态：区分取数失败并给出原因与重试](docs/screenshots/ui-error.png)

![加载态：说明正在拉取什么](docs/screenshots/ui-loading.png)

![终端 replay：班次锚点 / 新读入计数 / 逐条依据行号](docs/screenshots/terminal-replay.png)

![导出现状稿 CSV 片段（真导出）](docs/screenshots/export-draft-csv.png)

> **诚实标注**：`docs/concepts/visual-target.md` 是视觉目标（文字描述的界面意图），
> 上面这些是**真实运行画面**（离屏渲染 + 真 CLI stdout + 真导出片段）。
> 两者在版式结构与信息层级上对齐，但**不像素级一致**：实测受离线字体回退、离屏渲染
> 无原生窗口装饰、表格行数受窗口高度约束（用滚动承载）影响。
> 三档宽度 `ui-main-1440x900.png` / `1280x800.png` / `1024x768.png` 见 `docs/screenshots/`。

---

## 架构与数据流

```
┌──────────────────── 当班素材 ────────────────────┐
│  值班日志 xlsx        工单导出        巡检记录      │
└───────────────┬──────────────┬──────────────┬─────┘
                │              │              │
        ┌───────▼──────────────▼──────────────▼───────┐
        │  取数适配层（文件投递 / 只读 SQL / REST）    │
        │   脏形态还原：多表头 · 合并单元格 · 编码 · 脏行 │
        │   产出统一结构：Episode                        │
        │   episode_id = sha256(kind|source|row|hash)    │
        └───────────────────┬───────────────────────────┘
                            │  Episode（含班次锚点）
        ┌───────────────────▼───────────────────────────┐
        │  事实层                                          │
        │   抽取：设施 → 状态 → 生效时刻 → 出处            │
        │   时序：新结论到达 → 旧结论写失效时刻（不删除）    │
        │   出处：事实 → episode → 原始单据行号 + 原文      │
        └───────────────────┬───────────────────────────┘
                            │  Fact（带有效期 + 出处链）
        ┌───────────────────▼───────────────────────────┐
        │  现状稿装配                                       │
        │   截至此刻过滤 + 未闭环判定 + 每行装配出处          │
        └───────┬───────────────────────┬───────────────┘
                │                       │
        ┌───────▼────────┐      ┌───────▼──────────────────┐
        │ out/handover-  │      │ 双方签认 → 幂等写回工单系统 │
        │ draft.csv      │      │ → 回执号 → 回流为新事实     │
        └────────────────┘      └──────────────────────────┘
```

### 关键不变量

- **幂等键**：Episode 的 `episode_id` 与事实唯一键（设施 + 状态 + 生效时刻 + 出处）都取内容哈希；
  同一份素材重复导入不产生第二条记录（已由 `tests/test_slice.py` 断言）。
- **只增不改**：旧事实被新结论推翻时写 `invalid_at` / `expired_at` / `superseded_by`，**不物理删除**，
  因此任何一条结论都能回答「后来被什么推翻、什么时候被推翻」。
- **无出处不进稿**：现状稿每一行都必须带至少一条 `episodes[]`（原始单据名 + 行号 + 原文），
  没有依据的结论不允许出现在交接清单上。
- **解析不出就不填**：相对时间换算不出 → 标 `时间待人工确认`，不进现状稿；模型输出只是候选事实，
  不推进任何业务状态。
- **失败不静默改数据**：取数失败整批停并报错误码；行级坏行进隔离区并计数；
  写回失败时事实账保持原样，批次留在待写回队列。

---

## 实测基准（惊艳点的数字）

人工翻表基线 vs 本产品，在同一批合成语料（12 班次 / 660 条记录 / 80 设施）上对比，
指标为耗时、未闭环集合一致性与逐条可回指率（`reports/benchmark.md`）：

| 指标 | 人工翻 4–5 处来源 | 本产品（一次提问） | 门槛 | 实测 |
|------|-------------------|--------------------|------|------|
| 耗时（含人在环） | 约 12 分钟（750 秒） | 约 40 秒 | ≤ 60 秒 | 通过（约 19×） |
| 未闭环集合一致性 | 83%（人工系统性漏项） | 100% | ≥ 85% | 通过 |
| 逐条可回指率 | — | 100% | ≥ 95% | 通过 |

机器纯计算（真取数 + 判定 + 装配）实测毫秒级；40 秒是含拖入素材、输入提问与读完清单的
人在环预算。规模验证：事实账累积 1000 行下出稿仍稳定。
金标准判定精度 `reports/gold-matrix.md`（precision / recall / 拒判率），
混合召回 `reports/retrieval-benchmark.md`（单路 vs RRF 融合），隔离证据 `reports/ingest-rejects.csv`。

复现：`python tools/bench_product.py --out reports` / `python tools/eval_gold.py --version v2` /
`python tools/bench_retrieval.py`。

---

## 安全与合规边界

- **不连 HIS/EMR**，不涉及任何患者可识别信息；只落设施、事件与责任岗信息。
- 本产品只做**事实整理与出处回指**，不给诊断、不给维修建议、不自动代签；
  「已恢复 / 已签认」只能由有权限的院内人员确认。
- 交接班内容按制度**专册记录**（国卫医发〔2018〕8 号 五、值班和交接班制度 (二)8：
  「交接班内容应当专册记录，并由交班人员和接班人员共同签字确认」），
  双方签认位缺一即拒绝发写回请求，未签认只出草稿、不改变工单状态。
- 凭据只从环境变量读，不写进代码、日志与导出文件。

---

## 验收与自检

| 验收项 | 命令 | 期望结果 |
|--------|------|----------|
| 竖切端到端跑通 | `pytest tests/test_slice.py -q` | 全部通过（11 项） |
| 现状稿非空且带出处 | `python -m hospital_handover.cli draft --inbox tests/samples --as-of 2026-11-22T08:00:00` | `out/handover-draft.csv` ≥ 1 行，每行有 `row_no` 与 `quote` |
| 旧事实作废而非删除 | 同上后读 `out/facts.jsonl` | 存在 `invalid_at` + `expired_at` + `superseded_by` 的旧事实，且旧行仍在 |
| 三种叫法归一主键 | 同上后读 `out/facts.jsonl` | 「东楼三层男卫生间」「3F男卫」「东楼3层男卫生间」同一 `facility_id` |
| 相对时间按锚点解析 | 同上后读 `out/facts.jsonl` | 「昨夜十点」→ `2026-11-21T22:00:00Z` |
| 模糊时间不猜 | 同上后读 `out/facts.jsonl` | `unresolved_time=true` 的事实 `valid_at` 为空且不进现状稿 |
| 重复导入幂等 | 同一命令连跑两次 | `episodes` 与 `facts` 行数不变 |
| 金标准判定精度 | `python tools/eval_gold.py --version v2 --out reports` | precision ≥ 0.90 / recall ≥ 0.85；见 `reports/gold-matrix.md` |
| 界面审计 | `python ../cf_ui_ref.py --audit .` | 0 error（图标全为本地 Lucide SVG，无 emoji） |
| 界面端到端回归 | `QT_QPA_PLATFORM=offscreen python3 tools/ui_regression.py` | 素材→提问→出稿→签认→写回→回执号逐步 PASS |
| 全量回归 | `pytest tests/ -q` | 全绿（300+ 项） |
| benchmark | `python tools/bench_product.py --out reports` | 三项指标在门槛内，`reports/benchmark.md` 生成 |

---

## 项目结构

```
hospital-facility-handover/
├── README.md                       # 本文件：产品说明书（中文）
├── LICENSE                         # MIT
├── qrcode.jpg                      # README 关注区块引用的图片
├── requirements.txt                # 运行依赖清单
├── pyproject.toml                  # 包定义与 pytest 配置
├── .gitignore                      # 忽略运行时产物与凭据，不忽略 qrcode.jpg
├── design-system/default/          # 令牌真源（tokens.json / tokens.css / MASTER.md）
├── src/hospital_handover/
│   ├── __init__.py / __main__.py   # 包元信息 / python -m 入口
│   ├── config.py                   # 环境变量凭据位、配置自检、脱敏
│   ├── models.py                   # Episode / Fact / FacilityState / FactResult / HandoverBatch
│   ├── service.py                  # 应用服务层：界面与 CLI 共用的业务编排（单一路径）
│   ├── cli.py                      # 运维排障通道（doctor / draft / replay / export-audit）
│   ├── storage/
│   │   ├── schema.sql              # 七表 + FTS5 + 邻接图 + 审计表
│   │   ├── db.py / audit.py        # 连接与幂等建表 / 审计链追加
│   ├── ingest/
│   │   ├── base.py                 # Episode 归一 base 与幂等键
│   │   ├── file_drop.py            # xlsx 适配器（多表头/合并单元格/脏行隔离）
│   │   ├── csv_adapter.py          # csv 适配器（GB18030 编码探测）
│   │   ├── rest_api.py             # REST 适配器（超时/错误码/退避）
│   │   ├── sql_view.py             # 只读 SQL 视图适配器（inject 校验/行数上限）
│   │   ├── conformance.py / failures.py / importer.py  # 三路一致性 / 失败码 / 幂等导入
│   ├── facts/
│   │   ├── extract.py              # 规则抽取 → FacilityState
│   │   ├── state_vocab.py          # 状态口径映射（三词不混）
│   │   ├── invalidation.py / lifecycle.py / withdraw.py  # 作废算子 / 生命周期 / 撤回继承
│   │   ├── relative_time.py        # 相对时间解析（班次锚点）
│   │   └── store.py                # 写事实、算有效期、作废旧事实
│   ├── model/
│   │   ├── kernel.py               # 判定内核（v1/v2）
│   │   ├── gateway.py              # 单一模型网关（端点可换）
│   │   ├── schemas.py / prompts.py # 强 schema 输出 / 院域版本化 prompt
│   │   └── audit.py / fallback.py  # 调用元数据 / 降级与禁写回闸门
│   ├── resolve/
│   │   ├── aliases.py / registry.py / ambiguity.py  # 叫法归一 / 别名表 / 歧义拒绝待确认
│   ├── retrieval/
│   │   ├── lexical.py / graph.py / vector.py  # FTS5 词法 / 邻接图递归 / 可选向量降级
│   │   ├── rrf.py / asof.py / intent.py        # RRF 融合 / as-of 装配 / 口语意图
│   ├── handover/
│   │   ├── draft.py / draft_v2.py  # 现状稿装配（竖切版 / 完整版）
│   │   ├── signoff.py / writeback.py / idempotent.py / recovery.py  # 签认/写回/幂等/恢复
│   │   └── inherit.py / export.py  # 跨班继承 / 交接记录与审计包导出
│   └── ui/
│       ├── app.py                  # 主屏（查询/筛选/时间轴/表格/依据/签认，业务已接入）
│       ├── table_model.py          # FactResult 绑定、排序、200 行分页
│       ├── evidence_panel.py       # 依据抽屉（原文/行号/三词口径/降级提示）
│       ├── timeline.py             # 自绘有效区间/失效刻度/推翻标注
│       ├── tray.py                 # 托盘常驻 + 定时增量同步 + 三态
│       ├── theme.py / theme.qss    # 令牌→QSS 生成、七态、reduced-motion
│       └── icons.py / sample_data.py  # 本地 Lucide SVG / 灰度样例
├── tests/
│   ├── gold/                       # ≥50 例人工金标准夹具（含 README 标注规矩）
│   ├── stress/ / samples/generated/  # 压力样例 / 固定种子合成语料
│   └── test_*.py                   # 判定/取数/检索/网关/交接/界面/CLI/benchmark 全量测试
├── reports/
│   ├── gold-matrix.*               # 判定混淆矩阵证据
│   ├── benchmark.md / retrieval-benchmark.md / ingest-rejects.csv  # 实测证据
├── tools/
│   ├── gen_corpus.py               # 合成语料生成（固定种子可复现）
│   ├── eval_gold.py / bench_retrieval.py / bench_product.py  # 评估与基准
│   ├── capture_screens.py / capture_real.py # 离线渲染与真实截图采集
│   └── ui_regression.py            # 界面端到端回归（本地协议替身）
├── docs/
│   ├── DESIGN.md / model-interface.md / itsm-integration.md / ui-stack.md
│   ├── concepts/visual-target.md   # 结构化视觉目标卡
│   └── screenshots/                # 实测截图（真实运行采集）
├── out/                            # 产物目录（运行时生成，发布前清理）
└── data/                           # 本机 SQLite（运行时生成，发布前清理）
```

---

## License

MIT

---

## 关注我们

欢迎扫码关注公众号，获取项目更新与交流加群：

![关注我们](qrcode.jpg)