# 15.5 期 · 增量分析「精准比对」体验补全（批次聚合 + 失败不清空 + 新增实体语义补全）· 规格

> 对齐需求：用户 2026-12-14 真实文档测试后提出 5 个核心痛点（见 §1.1），
> 方案推演稿：`.trae/documents/15.5-incremental-match-polish-draft.md`（已评审通过）。
> 上游：15 期增量分析终局重构（T229 ~ T246，head `0038`）。
> **本文是待 Review 的规格，未写任何业务代码。**

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | ① 修「分析失败/超时把已有结果清空」的前端缺陷（轮询 **60 分钟** + 失败不覆盖 + 历史批次下拉，默认选**最新 succeeded 批次**）；② 同文档多章节的**跨批次累加视图**（去重取最新 + 来源批次/**来源版本**两列，Tab ② 仍按批次并给提示）；③ 章节树标「**已分析 ×N**」；④ 新增实体质量：**图表/代码块标题清洗** + `context_text` 落库 + **AI 语义补全** + Tab ② **详情抽屉** |
| **病根** | ① 前端 `PROGRESS_POLL_TIMEOUT=180s` 把真实 LLM 的 **253 秒**判成失败，且页面永远只加载「最新一条」分析；② 每次【开始分析】都是独立批次，主表没有合并视野；③ 章节树不知道哪章跑过；④ `extract_entities` 逐行抽取**零表格防御**，表格标题/表头整行被当实体，且草稿 **description 完全为空** |
| **后端接口改不改** | **改（纯新增 3 个 + 微调 3 个）**：新增 `GET /match-batches`、`GET /match-aggregate`、`GET /match-analyzed-chapters`（**两个查询参数均可选**，不传不做该维度过滤）；微调 `POST /match-analyses`（status 语义）、`POST /scope-run`（置 `running`）、`GET /match-results/{id}`（多返回 `raw_context` / `ai_description` / `ai_status`）。**既有 22 个增量端点其余零改动** |
| **表结构改不改** | **改**：`0039`（`incremental_match_results.context_text MEDIUMTEXT NULL` + `baseline_new_drafts.source_match_result_id BIGINT NULL`）；`0040`（匹配模板 Prompt 升版，`version_no` 1→2） |
| **前端改不改** | **改**：`MatchAnalysisPanel.tsx`（轮询/批次/累加/角标挂载）、`MatchEntityTable.tsx`（两列）、`MatchChapterTree.tsx`（角标）、`MatchNewDraftPanel.tsx` + 新抽屉组件、`api/index.ts` |
| **写路径动不动** | **零新建写路径**：标签写入仍只走 `apply.write_labels` / `adopt_draft`；累加视图**只读** |
| **错误码动不动** | **零新增**：复用 `DOCUMENT_NOT_FOUND` / `PROJECT_NOT_FOUND` / `NOT_PROJECT_MEMBER` / `INCREMENTAL_ANALYSIS_NOT_FOUND` |
| **AC 编号** | **AC-399 ~ AC-432**（15 期收尾 AC-398；AC-430~432 为 2026-12-14 评审追加） |
| **任务号** | **T247 ~ T258**（15 期收尾 T246） |
| **迁移号** | **`0039` + `0040`**（本期开始前 head `0038`） |
| **裁决状态** | **7 项决策点已由用户于 2026-12-14 按建议拍板**（D1~D7，见 §3.0），同日评审追加 **D8**（来源列语义）；执行期不再征询 |

---

## 1. 背景与问题

### 1.1 用户提出的 5 个痛点（原话归纳）

| # | 痛点 | 病根（代码事实） |
|---|---|---|
| 1 | 分析 3.2 时「失败」，3.1 的表格记录**整个消失** | 实际后端**成功**（253 秒），是前端 3 分钟轮询上限判死 + 页面只认最新一条分析 |
| 2 | 同一文档不同章节的结果**不汇总** | 每次分析 = 一条独立 `incremental_analyses`，主表按单批次查询 |
| 3 | **已分析完的章节还能被勾选**，看不出来跑过 | 章节树只有标题，无任何批次痕迹 |
| 4 | 测试点分析界面如何按目标文档聚合 | **本期不做**，登记 16 期（§2.2 / §11） |
| 5 | 新增实体「**断章取义、无描述**」 | 表格标题/表头被当实体；草稿 `description` 从不写入 |

### 1.2 事故实证（来自 `aitest_copilot_v2` 真实数据）

| 分析记录 | 时间 | 结果 | 留痕 |
|---|---|---|---|
| 13360（3.1） | 02:48:57 | 5 条 `changed` + 8 条 `new`（草稿 8） | 15 次调用 / 46.7s / succeeded |
| 13369（3.2） | 创建 10:09:29，**10:13:43 落库** | 5 条 `new`，主表 0 条（全判新增） | 15 次调用 / **253.3s** / succeeded |

- 13369 的 5 条结果行里有：`表6 CB-02接口变更`、`接口名 | 方法 | 变更类型 | 说明`、整段正文当实体 —— 直接印证 §1.1 #5。
- 13369 的 5 条草稿 `description` **全为空** —— 直接印证「接口看不懂」。

### 1.3 代码事实盘点

| # | 事实 | 位置 | 含义 |
|---|---|---|---|
| F1 | 轮询上限 **180 秒** | [MatchAnalysisPanel.tsx#L63](file:///d:/aitest_copilot/web/src/pages/MatchAnalysisPanel.tsx#L63) | 与 plan §2.6「数十分钟」自相矛盾 |
| F2 | `finishRun` **失败也 `loadAnalysis`** | [MatchAnalysisPanel.tsx#L279-L304](file:///d:/aitest_copilot/web/src/pages/MatchAnalysisPanel.tsx#L279-L304) | 失败轮的空结果盖掉上一轮成功结果 |
| F3 | 轮询放弃分支也 `loadAnalysis` | [MatchAnalysisPanel.tsx#L341-L354](file:///d:/aitest_copilot/web/src/pages/MatchAnalysisPanel.tsx#L341-L354) | 同样会换掉当前树/表 |
| F4 | 页面挂载**永远加载最新一条** | [MatchAnalysisPanel.tsx#L378-L407](file:///d:/aitest_copilot/web/src/pages/MatchAnalysisPanel.tsx#L378-L407) + [service.py#L1083-L1085](file:///d:/aitest_copilot/app/incremental/service.py#L1083-L1085) | 没有「选哪一批」的能力 |
| F5 | 新链路记录**创建即 `status='succeeded'`** | [service.py#L2320-L2322](file:///d:/aitest_copilot/app/incremental/service.py#L2320-L2322) | 库里看不出「没跑 / 跑挂」 |
| F6 | 失败只写**内存进度** | [service.py#L2587-L2604](file:///d:/aitest_copilot/app/incremental/service.py#L2587-L2604) | 进程重启后失败痕迹丢失 |
| F7 | 结果表唯一键 = `(analysis_id, entity_type, entity_name, status)` | [incremental.py#L560-L567](file:///d:/aitest_copilot/app/models/incremental.py#L560-L567) | 批次内天然一行一实体 → 跨批次聚合只需按前两段去重 |
| F8 | `extract_entities` 只做行首符号清洗 + 最小 4 字 | [match_context.py#L82-L114](file:///d:/aitest_copilot/app/incremental/match_context.py#L82-L114) | 无表格/图注/代码块防御 |
| F9 | 草稿 `description` 从不赋值 | [service.py#L2840-L2853](file:///d:/aitest_copilot/app/incremental/service.py#L2840-L2853) | Tab ② 描述列恒为 `—` |
| F10 | 匹配 Prompt 模板在 `prompt_templates`（播种于 0037，`version_no=1`） | [0037 迁移](file:///d:/aitest_copilot/migrations/versions/0037_incremental_match_results.py#L124-L131) | 改 Prompt = 改数据 = 必须迁移 |
| F11 | `llm_run_logs.task_type` 有 CHECK，值集合硬编码 | [models/llm.py](file:///d:/aitest_copilot/app/models/llm.py#L157-L161) | 语义补全**复用** `incremental_match`，不新增枚举 |
| F12 | `_match_result_item` 已带 `analysis_id` | [service.py#L2881-L2907](file:///d:/aitest_copilot/app/incremental/service.py#L2881-L2907) | 累加视图的详情抽屉可直接用行自带批次号 |
| F13 | 契约脚本锚点：16 端点 / 25 组字段 | [check_frontend_contract.py#L27-L36](file:///d:/aitest_copilot/scripts/check_frontend_contract.py#L27-L36) | 本期新增 3 端点 → 必须同步 |

---

## 2. 范围

### 2.1 本期做

| 议题 | 交付物 |
|---|---|
| 1 | 轮询上限 **60 分钟**；失败/超时**不覆盖**现有数据；【刷新结果】按钮；【分析记录/批次】下拉；挂载默认选**最新 `succeeded` 批次** |
| 1' | 批次**运行状态落库**（`pending → running → succeeded / failed` + `error_code/error_message`） |
| 2 | `GET /match-aggregate` 聚合接口；主表新增【来源批次】【来源版本】两列；累加视图**只读** + 「前往该批次」；Tab ② 顶部提示「新增实体按批次查看」 |
| 3 | `GET /match-analyzed-chapters`；章节树角标「已分析 ×N」+ 轻微置灰 |
| 5.1 | `context_text` 落库（JSON 信封）；图表/代码块标题清洗（6 条规则码 + 保守回退）；Prompt 升版 |
| 5.2 | 每批 1 次**批量语义补全**调用；兜底文案；草稿 `description` 回填；Tab ② **详情抽屉** |
| 4 | `PROGRESS.md` 登记 16 期「测试点分析按目标文档聚合」 |

### 2.2 本期不做（红线，违反即返工）

| # | 不做 | 为什么 |
|---|---|---|
| N1 | 不改旧链路 3 个路由文件（`router.py` / `impact_router.py` / `links_router.py`） | 15 期红线延续；改它必然动既有 e2e 断言 |
| N2 | 不改 4 张旧结果表（`incremental_conclusions` / `decisions` / `conflicts` / `labels`） | 双轨制的核心前提 |
| N3 | **不碰测试点分析页面与接口** | 议题 4 明确划到 16 期 |
| N4 | **不做跨文档累加** | 本期聚合范围固定「同文档版本 + 同基线快照」，跨文档口径没想清楚前不做 |
| N5 | **不允许在累加视图里勾选固化** | 跨批次混选会产生「部分冲突整批 409」且归属不清（D2） |
| N6 | 不新增错误码 | 复用既有码即可，避免前端多一套映射 |
| N7 | 不新增 `llm_run_logs.task_type` 枚举 | 会牵动 CHECK 迁移；语义补全并入 `incremental_match` 的 calls |
| N8 | 不物理删除任何行 | 归档（`status='archived'`）语义不变 |
| N9 | 不把 `context_text` 复制进草稿表 | 用 `source_match_result_id` 关联，避免两份文本漂移 |
| N10 | 不改 `matcher.py` 的 L2 词表（约束词 / 运维侧词 / 入口词） | 那是**判定侧**；本期只改**抽取侧**（`run_match` 的**留痕参数**上移属唯一例外，见 §7.1）。**⚠️ 15.5 hotfix 破例**：护栏 ③「约束词强制 modify」的行为**改了**（改判 → 仅提示），**三张词表与判定顺序仍零改动**——见 tasks.md §6「15.5 hotfix」整节与 15 期 spec §3.2.2 |
| N11 | **Tab ②（新增实体）不做跨批次聚合**，仍按批次查看/采纳 | 草稿有采纳 / 丢弃的生命周期，跨批次聚合会引出「采纳归属哪一批」的语义问题；本期用顶部 Alert 明确告知，聚合能力登记 16 期 |
| N12 | 不做**跨版本 / 跨文档**聚合 | 聚合范围固定「同一 `document_version_id`」，故来源列语义定为**来源版本**（D8）；跨版本登记 16 期 |

### 2.3 与上游的兼容约束

| 约束 | 说明 |
|---|---|
| 15 期「创建即 succeeded」被修订 | 新链路记录改为 `pending`（见 §3.2）。**影响 2 条既有断言**，见 §7.1 |
| 15 期「页面只认最新一条」被修订 | 改为「默认最新，可切批次」 |
| 15 期 `stats` 的 `match_*` 键不动 | 聚合统计用**新键** `aggregate_*`，不覆盖既有键 |
| `scope-tree` 响应**不加字段** | 已分析角标走独立端点，避免动既有字段集断言 |
| 唯一键**不新增** | 聚合是派生查询，不加唯一约束 |

---

## 3. 业务语义裁决

### 3.0 用户拍板的 7 个决策点（2026-12-14）

| # | 决策 | 拍板结果 |
|---|---|---|
| D1 | 轮询上限 | **60 分钟**（3_600_000ms）+ 手动【刷新结果】兜底（原 30 分钟经评审上调，算式见 §8） |
| D2 | 累加视图能否固化 | **只读 + 跳转**（不允许跨批次勾选应用） |
| D3 | 「已分析」口径 | **B：只统计 `status='succeeded'` 的批次** |
| D4 | `context_text` 存法 | **JSON 信封**（原文 + AI 描述同列） |
| D5 | 草稿如何关联结果行 | **加列** `source_match_result_id`（可空、不建外键） |
| D6 | 是否落运行状态 | **落**（`pending → running → succeeded/failed`） |
| D7 | 补全失败是否阻断采纳 | **不阻断**（兜底文案 + 人工核实） |
| D8 | 来源列语义（2026-12-14 评审追加） | 列名改**【来源版本】**，值取 `document_versions.version_no`（展示 `V{n}`）；**不做跨版本 / 跨文档聚合**（N12） |

### 3.1 批次（batch）的定义

| 项 | 口径 |
|---|---|
| 一个批次 = | **一次【开始分析】** = 一条 `incremental_analyses`（`template_id` = 匹配模板） |
| 同批次重跑 | 旧行归档 `archived`，**不产生新批次** |
| 批次号 `batch_no` | 后端按聚合范围内 `analysis_id` **升序**编号（B1、B2…），前端不自己算 |
| 判定新旧 | 用 `analysis_id DESC`（自增即创建顺序，比时间戳稳） |

### 3.2 运行状态机（D6）

```
创建记录（POST /match-analyses）      → status='pending'     （已建、未跑）
POST /scope-run（请求线程内提交）      → status='running'
后台线程事务提交成功                   → status='succeeded'（+ finished_at）
后台线程异常（整批回滚）               → status='failed'（+ error_code / error_message / finished_at）
```

- `succeeded/failed` 的写入必须**在事务提交之后**（用独立 session），否则前端看到终态时结果还没提交（15 期已踩过）。
- `failed` 时结果行**零写入**（整批回滚语义不变）。
- 进程被杀导致的「永久 running」是已知代价（与 15 期进度快照同源），页面按「进行中」展示，用户可重跑。

### 3.3 累加视图的聚合口径（议题 2）

**口径必须分三层写，混在一起会把 `new` 行提前滤掉、让「取最新」失效**（2026-12-14 评审 P0-1）：

| 层 | 条件 | 说明 |
|---|---|---|
| ① **范围**（决定参与排名的行） | `project_id` + `document_version_id` + `baseline_revision_id` 相同；`template_id`=匹配模板；行 `status='active'`；**`category` 三值全收**（`new` / `changed` / `affected`） | **不能在这里过滤 category**：最新批次判 `new` 时，必须让 `new` 参与排名才能判出「最新是 new」 |
| ② **代表行** | 按 `(entity_type, entity_name)` 分组，`analysis_id` 最大（同批次取 `id` 最大）那一行胜出 | 类别 / 影响等级 / 置信度 / 匹配目标 / 理由全部取代表行 |
| ③ **展示过滤**（决定主表出不出） | 代表行 `category ∈ (changed, affected)` 才进主表；代表行是 `new` 则整条**不展示** | 新增类走 Tab ②（本期按批次，见 N11） |

| 项 | 口径 |
|---|---|
| 去重键 | `(entity_type, entity_name)`——**同名即合并**；`entity_name` 已按 60 字截断，截断后同名属已知代价（不再二次判重） |
| 历史轨迹 | 该实体在**①范围内所有批次**的 `(batch_no, category)`，**含 `new`**、升序 |
| 分页/计数 | **在③之后**：`total` = 代表行属于 `changed/affected` 的实体数；`deduped_from` = ①的原始行数 |
| 只读 | 行复选框禁用、【应用变更】禁用；行内「前往该批次」跳到批次视图 |

**边界规则**

1. 最新批次判 `new` → 主表**不显示**该实体（新增走 Tab ②），但轨迹里**必须能看到**该批次的 `new`（`B1 变更 → B2 新增`）。
2. 最新批次判 `changed`、上一批判 `new` → 主表显示 1 行 `changed`，轨迹 `B1 新增 → B2 变更`。
3. 只有一个批次 → 累加视图可用，提示「当前仅 1 个批次」。
4. 目标基线实体被删 → 名字回退 `功能 #id`（沿用 15 期）。

### 3.4 「已分析」口径（议题 3 · D3=B）

- 数据源：匹配模板批次的 `root_chapter_ids`，**只取 `status='succeeded'`**。
- 口径：`chapter_id` 的批次数量 = `batch_count`，`last_analyzed_at` = 最大 `created_at`。
- 失败批次（`failed`）与未跑批次（`pending/running`）**不计入**。
- 角标只标**分析根**（`is_root=true` 的节点），不标扩散命中章节。
- 勾选框**仍可点**（重复勾选 = 新批次）。

### 3.5 清洗与上下文的交互（用户钉死点 1）

> **`classify_noise(lines, index)` 返回规则码的行只「不抽实体」，绝不从 `lines` 里物理删除。**
> 所以 ±3 行上下文窗口与邻行判定（图注 / 代码块）看到的**始终是原始行**。

由此推出三条硬口径：

1. 清洗是**抽取阶段的过滤器**，不是文本预处理；
2. 被清洗行仍参与 §6.2 的上下文采集（可能会出现在别人实体的 `raw_context` 里）；
3. 邻行判定必须在**原始行数组 + 原始下标**上做（若先删行再判邻接，图注会「跳到」三行外的正文上）。

### 3.6 双防线互补（用户钉死点 2）

| 防线 | 位置 | 覆盖 | 漏了会怎样 |
|---|---|---|---|
| **前置口径** | `[MATCH_SYSTEM]` Prompt | 模型主动不产出标题 / 图注 / 代码块说明 | 模型不听话 → 垃圾进库 |
| **确定性兜底** | `classify_noise` 正则 | 无论模型怎么想，这些行**不会被抽成实体** | 规则没覆盖（如 `示例：` 后没代码块）→ 由 Prompt 兜住 |

**互补原则**：正则漏掉的由 Prompt 兜底，Prompt 漏掉的由正则兜底，**任何一条都不许单独承担**。
典型例子：`示例：` 单独出现且**后面没有代码块**时，正则**不丢**（不能凭一个词就杀），
由 Prompt 声明「不输出代码块说明行」兜住；反过来模型硬要输出时，正则仍会挡住有代码块的场景。

### 3.7 `context_text` 的 JSON 信封（D4）

```json
{
  "raw_context": "【表头】接口名 | 方法 | 变更类型 | 说明\n/file/recycle/list | POST | 新增 | 分页查询回收站，返回filelist、total",
  "context_lines": {"start": 41, "end": 43},
  "ai_description": "分页查询回收站文件列表，返回文件列表与总数，供回收站页面展示。",
  "ai_status": "generated",
  "ai_model": null
}
```

| 字段 | 口径 |
|---|---|
| `raw_context` | 命中行 ±3 行（≤2000 字）；表格行自动补最近表头并加 `【表头】` |
| `context_lines` | 起止行号（1-based），供详情抽屉定位 |
| `ai_description` | 语义补全结果（≤200 字）；`unavailable` 时固定文案「原文档未提供业务描述，建议人工核实」 |
| `ai_status` | `generated` / `unavailable` / `skipped` |
| 读侧容错 | JSON 解析失败 → 整段当 `raw_context`、`ai_description` 为空，**绝不 500** |

---

## 4. 数据模型

### 4.1 迁移 `0039`（加两列，零约束变更）

| 表 | 列 | 类型 | 可空 | 注释（中文，必须写） |
|---|---|---|---|---|
| `incremental_match_results` | `context_text` | `MEDIUMTEXT` | 是 | 抽取该实体时的原文章节上下文（JSON 信封） |
| `baseline_new_drafts` | `source_match_result_id` | `BIGINT UNSIGNED` | 是 | 来源匹配结果行 id（不建外键：结果行只是溯源快照） |

- **不建外键**（与 `draft_id` 的反向对应口径一致：结果行删了不连带草稿）。
- **不加索引**（详情抽屉按主键查；批次内按 `draft_id` 已有查询路径）。
- **只对 `category='new'` 的结果行写 `context_text`**（评审 P2-7）：只有 Tab ② 用得到，`changed/affected` 行一律 `NULL`。避免 2000 字 × 100 行 × N 批 ≈ 200KB/批 的无效膨胀。
- `downgrade`：删两列，文件头写明「会丢上下文与关联 id」。

### 4.2 迁移 `0040`（模板 Prompt 升版）

| 项 | 口径 |
|---|---|
| 目标行 | `prompt_templates.name = '增量分析·匹配助手·防呆'`（按名字精确匹配） |
| 变更 | `system_prompt` 追加【实体抽取口径】段（见 §5.6），`version_no` **1 → 2** |
| 断言 | 迁移内 `assert` 更新后的 `version_no` 确实变了（防止静默不更新） |
| `downgrade` | 还原原文 + `version_no` 回 1；同样断言 |
| 前缀锚点 | `[MATCH_SYSTEM]` **逐字不变**（`app/llm/mock.py` 按前缀分流 + parity 测试） |

### 4.3 零改动

`incremental_analyses` 表结构**零改动**（`status` 列与 CHECK 已含 `pending/running/succeeded/failed`，见 [incremental.py#L177-L179](file:///d:/aitest_copilot/app/models/incremental.py#L177-L179)）。

---

## 5. 后端接口

| # | 端点 | 改不改 | 口径 |
|---|---|---|---|
| 1 | `POST /match-analyses` | **改** | 建记录 `status='pending'`；其余字段与响应结构不变 |
| 2 | `POST /analyses/{id}/scope-run` | **改** | 请求线程内把 `status` 置 `running` 后 `commit`（先提交再起线程）；响应结构不变 |
| 3 | `GET /analyses/{id}/scope-progress` | 不动 | — |
| 4 | `GET /analyses/{id}/match-results` | 不动 | 批次视图继续用它 |
| 5 | `GET /analyses/{id}/match-results/{result_id}` | **改** | 响应**新增** `raw_context` / `ai_description` / `ai_status`（由 `context_text` 解析，容错；命名与信封内字段一致） |
| 6 | `GET /analyses/{id}/scope-tree` | 不动 | 已分析角标走端点 8 |
| 7 | `POST /analyses/{id}/match-results/apply` | 不动 | 累加视图只读 |
| 8 | `GET /analyses/{id}/run-logs` | 不动 | — |
| 9 | **`GET /match-batches`** | **新增** | `?document_version_id=&baseline_revision_id=`（**两个参数均可选**）；返回批次列表（含 `status` / `active_count` / `root_count` / `error_message`） |
| 10 | **`GET /match-aggregate`** | **新增** | 跨批次去重聚合（§3.3）+ `stats` + `batches`；`document_version_id` / `baseline_revision_id` **均可选** |
| 11 | **`GET /match-analyzed-chapters`** | **新增** | `?document_version_id=`（可选）；返回 `[{chapter_id, batch_count, last_analyzed_at}]` |
| 12 | `POST /new-drafts/{id}/adopt` | 不动 | 草稿 `description` 只是数据，不改采纳逻辑 |

**通用口径**

- 权限：三个新端点均**成员可读**；访客按既有次序「**先判成员、再判访客**」（复用 `service.ensure_readable`）。
- **查询参数可选**（评审 P0-6）：`document_version_id` / `baseline_revision_id` 未传时**不做该维度过滤，不报错**（新项目无历史批次时也能拉到空列表）。传了但**不属于本项目** → `document_version_id` 走 404 `DOCUMENT_NOT_FOUND`；`baseline_revision_id` 走 400 `BASELINE_REVISION_REQUIRED`（15 期既有码）。
- **信封统一**（评审 P1-3/P1-4）：三个新端点一律 `{items, total, page, page_size}`，与既有 `_page()` 一致；`match-analyzed-chapters` 虽不分页也带 `total/page/page_size`（`page=1`、`page_size=len(items)`），避免三套形状。
- 空结果：**200 + 空 `items` + `total=0`**（不是 404）。
- 新增 3 个端点必须同步 `scripts/check_frontend_contract.py`：`EXPECTED_ENDPOINTS` 16 → **19**；`EXPECTED_PAIRS` 25 → **31**（脚本判据是 `len(PAIRS) + len(PAGE_PAIRS)`：PAIRS **+4**、PAGE_PAIRS **+2**，只算 4 会得到 29 → 直接假红）。

### 5.1 `GET /match-batches`

```json
{"items": [{"analysis_id": 13369, "batch_no": 2, "created_at": "2026-12-14T10:09:29",
            "finished_at": "2026-12-14T10:13:43", "status": "succeeded",
            "root_chapter_ids": [52867,52871], "root_count": 5, "active_count": 5,
            "error_message": null}],
 "total": 2, "page": 1, "page_size": 50}
```

- 排序：`analysis_id desc`；`batch_no` 按**同范围**（版本 + 基线快照）内 `analysis_id` **升序**编号。
- `active_count` = 该批次 `status='active'` 的结果行数（**含 `new`**；字段名从 `entity_count` 改名，避免与聚合统计的 `deduped_count` 撞义）。
- 未传 `document_version_id` / `baseline_revision_id` → 返回该项目全部匹配模板批次（不做该维度过滤）。

### 5.2 `GET /match-aggregate`

请求：`?document_version_id=&baseline_revision_id=&category=&impact_level=&keyword=&page=&page_size=`（前两个**可选**）

```json
{
  "items": [{
    "entity_type": "function", "entity_name": "回收站列表",
    "latest_result_id": 472, "latest_analysis_id": 13369,
    "category": "changed", "impact_level": "medium", "confidence": 0.96,
    "low_confidence": false, "matched_target_type": "function",
    "matched_target_id": 10096, "matched_target_name": "回收站",
    "reasons": ["…"], "guard_note": null, "graph_path": [52867, 52870],
    "source_document_id": 812, "source_document_name": "矩阵系统需求变更说明书V1.1",
    "source_document_version_id": 53234, "source_document_version_label": "V1.0",
    "source_chapter_id": 52870, "source_chapter_title": "3.2.3 接口影响",
    "batch_count": 2,
    "batches": [{"analysis_id": 13360, "batch_no": 1, "category": "changed",
                 "created_at": "…"}, {"analysis_id": 13369, "batch_no": 2,
                 "category": "affected", "created_at": "…"}]
  }],
  "stats": {"deduped_count": 7, "changed_count": 4, "affected_count": 3,
            "low_confidence_count": 1, "batch_count": 2, "deduped_from": 15},
  "low_confidence_threshold": 0.7,
  "total": 7, "page": 1, "page_size": 50
}
```

- **来源列取【来源版本】**（D8）：`source_document_version_id` + `source_document_version_label`（`V{version_no}`）；`source_document_name` 保留（前端 Tooltip 用），但**列本身展示版本**。
- `deduped_from` = ①范围内**去重前**的原始行数（**含 `new`**，前端提示「合并了 N 行」）；`stats.deduped_count` = ③展示过滤后的实体数（= `total`）。
- **`batches` 轨迹含 `new`**（AC-412 的前提）；代表行是 `new` 的实体不进 `items`，但其轨迹可在该实体被后续批次改判后读到。
- 统计键用**新键**（不写回 `analysis.stats`，不改既有 `match_*`）。
- 分页/计数在**③展示过滤之后**（`ROW_NUMBER()` 排名 → 取 rn=1 → 过滤类别 → LIMIT，见 plan §2.2）。

### 5.3 `GET /match-analyzed-chapters`

```json
{"items": [{"chapter_id": 52867, "batch_count": 2, "last_analyzed_at": "2026-12-14T10:13:43"}],
 "total": 1, "page": 1, "page_size": 1}
```

- 只统计 `status='succeeded'` 的批次（D3=B）。
- 不校验章节是否仍在树里（前端按 id 匹配，查不到就不标）。
- 不分页，但信封与其他两个端点一致（`page=1`、`page_size=len(items)`）。

### 5.4 语义补全的留痕口径

- **不新增 `task_type`**：与匹配合并进同一次 `record_run(task_type='incremental_match')`，`calls` 包含补全调用。
- 失败不写第二条留痕（整轮仍记 succeeded，补全失败信息只落在 `ai_status`）。

---

## 6. 前端

### 6.1 组件与职责

| 文件 | 动作 | 职责 |
|---|---|---|
| `MatchAnalysisPanel.tsx` | 改 | 轮询（60 分钟/不覆盖/刷新按钮/默认最新 succeeded）、批次下拉、视图切换、角标数据、抽屉 analysis_id 修正 |
| `MatchEntityTable.tsx` | 改 | 新增【来源批次】【来源版本】两列；累加视图只读态 |
| `MatchChapterTree.tsx` | 改 | 「已分析 ×N」角标 + 轻微置灰 |
| `MatchNewDraftPanel.tsx` | 改 | 操作列加【详情】；描述列回显 AI 描述 |
| `MatchDraftDetailDrawer.tsx` | **新建** | 三段抽屉（原文上下文 / AI 语义补全 / 判定与来源） |
| `api/index.ts` | 改 | 3 个新接口 + 类型扩展（`MatchBatch` / `MatchAggregateRow` / `AnalyzedChapter` / `MatchEntity` 增字段） |

### 6.2 testid 清单（新增，全部必须落地）

| testid | 位置 | 断言用途 |
|---|---|---|
| `match-refresh-btn` | 顶部按钮链 | 轮询放弃后可手动刷新 |
| `match-batch-select` | 顶部 | 批次下拉（含历史批次） |
| `match-view-switch` | 顶部 Segmented | 批次视图 / 累加视图 |
| `match-aggregate-scope` | 顶部（累加视图时） | 聚合范围只读标签 |
| `match-aggregate-tip` | Tab ②（累加视图时） | 「新增实体按批次查看，不做跨批次聚合」提示条 |
| `match-row-batch-{id}` | 主表【来源批次】 | 批次号 + 轨迹 Tooltip（含 `new`） |
| `match-row-version-{id}` | 主表【来源版本】 | `V{n}`（来自 `document_versions.version_no`） |
| `match-go-batch-{id}` | 主表行内 | 前往该批次 |
| `match-analyzed-badge-{chapterId}` | 左树节点 | 已分析角标 |
| `match-draft-detail-{id}` | Tab ② 操作列 | 打开详情抽屉 |
| `match-draft-detail-drawer` | 抽屉容器 | 抽屉可见 |
| `match-draft-detail-raw` / `-ai` / `-judge` | 抽屉三段 | 分段可见 |
| `match-status` | 顶部状态标签 | **改为读批次真实状态**（pending/running/succeeded/failed） |

> 既有 testid（`match-entities-table` / `match-apply-btn` / `match-drafts-panel` 等）**一律不改名**。

### 6.3 交互口径

| 场景 | 行为 |
|---|---|
| 页面挂载 | 拉批次列表 → **默认选中「最新的 `succeeded` 批次」**；没有任何成功批次时才回落到最新批次，并显示「该批次尚未成功」空态 + 状态标签「未开始/进行中/失败」，**不显示「已完成」** |
| 轮询超时（**60 分钟**） | 停止轮询 + 显示【刷新结果】，**不重载**任何结果 |
| 匹配失败 | 弹错误，**不重载**；状态标签转「失败」+ Tooltip 显示 `error_message` |
| 切批次 | `loadAnalysis(选中 analysis_id)`；切回旧批次能恢复旧结果 |
| 切累加视图 | 用当前批次的 `document_version_id + baseline_revision_id` 查聚合；主表换数据源；勾选全部禁用；Tab ② 顶部显示 `match-aggregate-tip` |
| 累加视图行详情 | 抽屉用行自带 `latest_analysis_id` 查详情 |
| 已分析章节 | 角标展示、标题置灰、勾选不受影响 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单（**3 条，必须显式说明**）

| # | 文件 / 用例 | 现断言 | 改为 | 为什么必须改 |
|---|---|---|---|---|
| 1 | `tests/incremental/test_match_api.py::test_create_match_analysis_succeeds`（L70） | `payload["status"] == "succeeded"` | `"pending"` | D6 状态机：建记录=未跑 |
| 2 | `tests/incremental/test_match_api.py::test_create_match_analysis_binds_graph_snapshot`（L106） | `analysis.status == "succeeded"` | `"pending"` | 同上 |
| 3 | `tests/incremental/test_matcher_guards.py::test_run_match_writes_run_log`（L699-L718） | 传 `session=db` 给 `run_match`，断言留痕行已写 | **拆成两条**：① 同名用例改成「`run_match` **不再**写留痕」（传参去掉 `session`，断言库里无 `incremental_match` 行）；② 新增 `test_execute_match_run_writes_run_log`（在 `test_match_semantic.py`），断言 `execute_match_run` 在**补全之后**写**一条**留痕，`call_count = 匹配调用数 + 1` | P0-3：`record_run` 从 `run_match` 上移到 `execute_match_run`（否则补全的调用进不了 `call_count`） |

> 其余测试**零改动**。若实施中发现还有断言依赖「创建即 succeeded」或「`run_match` 自己写留痕」，**必须先停下汇报**，不许静默改。

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 是否受影响 | 为什么不破 |
|---|---|---|
| `test_match_scope_api` 的 `scope-run` 响应 `status == "running"` | 否 | 响应仍返回 `progress_store.STATUS_RUNNING`，语义不变 |
| `test_match_scope_api` 进度快照断言 | 否 | `scope-progress` 端点零改动 |
| `test_match_read_api` / `test_match_discarded_stats` | 否 | 结果读接口结构与筛选口径不变 |
| `test_match_run_logs_api` | 否 | `run-logs` 零改动；补全 calls 只影响新用例 |
| `test_match_drafts` | 否 | 草稿写路径口径不变（只多写一个可空列） |
| `test_match_prompt`（前缀 parity / 三段标题） | 否 | 前缀逐字不变；只追加正文 |
| `test_match_discarded_stats`（`run_match` 不传 `session`） | 否 | 该用例本来就不传 `session`，签名上移无影响 |
| `test_match_api` 的 `execute_match_run` 两处调用（L355 / L531） | 否 | 只是多写一次留痕，用例未断言留痕条数 |
| `check_frontend_contract.py` | **是（主动扩）** | 端点 16→19、字段组 25→**31**（PAIRS +4 / PAGE_PAIRS +2） |
| e2e `test_match_analysis_ui.py` / `test_match_solidify_ui.py` | 否 | 既有 testid 不改名；新增 testid 才断言 |
| 旧链路 e2e（`-k incremental_legacy`） | 否 | 旧路由与旧表零改动 |

### 7.3 AC 清单（AC-399 ~ AC-432）

**议题 1 · 前端不再误判失败**

- **AC-399**：给定一次真实 LLM 匹配运行超过 3 分钟，当用户停留在结果页，则轮询持续到 **60 分钟**上限，期间**不出现**「进度不可用」。
- **AC-400**：给定轮询到的终态为 `failed`，当 `finishRun` 执行，则**不发**任何 `scope-tree` / `match-results` 请求，且主表行数、统计条数字与失败前完全一致。
- **AC-401**：给定连续 3 次轮询失败（非 404），当放弃轮询，则**不重载**结果，显示【刷新结果】按钮；点击后才发起一次结果请求。
- **AC-402**：给定已有批次 A 的结果、且最新批次 B 为空，当用户切到批次 A，则主表恢复 A 的行数与统计。
- **AC-403**：给定最新批次 `status='pending'` 或 `'running'`，当页面挂载，则状态标签显示「未开始/进行中」，**不显示**「已完成」。

**议题 1' · 运行状态落库**

- **AC-404**：给定调用 `POST /match-analyses`，当创建成功，则记录 `status='pending'` 且响应 `status` 为 `pending`。
- **AC-405**：给定调用 `POST /scope-run`，当请求返回 200，则记录 `status='running'` 已提交（另一连接可读到）。
- **AC-406**：给定后台线程事务提交成功，当读取记录，则 `status='succeeded'` 且 `finished_at` 非空。
- **AC-407**：给定 `execute_match_run` 抛异常，当后台线程结束，则 `status='failed'`、`error_code`/`error_message` 落库，且该批次结果行数为 0。
- **AC-408**：给定某文档版本有 2 个批次，当查 `GET /match-batches`，则返回 2 条、按 `analysis_id` 倒序、每条含 `status` / `active_count` / `root_count` / `error_message`，且**不含**非匹配模板批次；响应带 `total/page/page_size` 信封。

**议题 2 · 跨批次累加视图**

- **AC-409**：给定同一实体在 B1、B2 各有一条 active 行，当查 `GET /match-aggregate`，则与 `(entity_type, entity_name)` 相同的只返回 1 行，`category/impact_level/confidence/matched_target_*` 取 B2。
- **AC-410**：给定累加视图返回行，则包含 `source_document_name`（文档名）与 `source_chapter_title`，且 `batches` 按 `batch_no` 升序、每项含 `analysis_id/category`。
- **AC-411**：给定 3 个批次共 15 行（含 `new`）、去重后代表行为 `changed/affected` 的实体 7 个，当 `page_size=5`，则 `total=7`、第 2 页 2 行（**排名在全类别上做，展示过滤与分页在其后**）。
- **AC-412**：给定某实体 B1 判 `changed`、B2 判 `new`，当查累加视图，则该实体**不出现**在 `items`（代表行是 `new`），且 `deduped_from` 把 B2 的 `new` 行也计入；同一实体在 B3 再被判回 `changed` 时，`batches` 轨迹可读为 `B1 变更 → B2 新增 → B3 变更`。
- **AC-413**：给定累加视图，当用户点【应用变更】，则按钮禁用且提示只读；点「前往该批次」后切到批次视图并定位该批次。
- **AC-414**：给定累加视图某行，当打开详情抽屉，则详情请求的 `analysis_id` = 该行 `latest_analysis_id`（不是当前树上的批次）。
- **AC-415**：给定累加视图查询前后，则 `incremental_match_results` 的行数与 `status` 完全不变（聚合只读）。

**议题 3 · 已分析章节标识**

- **AC-416**：给定某文档版本有 2 个成功批次（根章节含 52867），当查 `GET /match-analyzed-chapters`，则返回 `chapter_id=52867` 且 `batch_count=2`、`last_analyzed_at` = 较晚批次时间。
- **AC-417**：给定某章只出现在 `failed` 批次里，当查该端点，则该章**不返回**（口径 B）。
- **AC-418**：给定某章已分析 1 次，当左树渲染且用户再次勾选它发起分析，则节点显示「已分析 ×1」（勾选可点、无禁用），新批次建好后变为「×2」。

**议题 5 · 图表与代码块标题清洗**

- **AC-419**：给定行 `表6 CB-02接口变更`、`图3 回收站流程`、`图 3-1 登录时序`、`插图5`、`示意图2`、`流程图 1`、`代码块3`、`清单2 接口列表`，当调用 `classify_noise`，则全部返回 `CAPTION_NUMBERED`，且 `extract_entities` 不为它们产出实体。
- **AC-420**：给定独立成行、长度 < 20 且邻接图片占位符、**且含图类关键词**（`图`/`示意`/`流程`/`架构`/`图例`）或以「图」结尾的短文本（`图1 系统架构` / `系统架构图`），当抽取，则被清洗；而 **①不邻接占位符的 `回收站列表`** 与 **②邻接占位符但不含图类关键词的 `回收站列表`** 都**不被清洗**。
- **AC-421**：给定 `示例：` 且**下一非空行**是代码块起始（只跨空行、不跨内容行），当抽取，则被清洗（`CODE_BLOCK_LEAD`）；给定 `示例：` 但下一非空行**不是**代码块起始，则**不清洗**（由 Prompt 兜底，见 §3.6）。
- **AC-422**：给定某章全部行都被清洗（清洗后实体数 0），当抽取，则**回退**为未清洗结果，且打 `WARNING`。
- **AC-423**：给定行 `清单2如下：`，当调用 `classify_noise`，则返回 `CAPTION_NUMBERED`（规则 1 先于规则 6 命中），且该条必须作为参数化用例存在。
- **AC-424**：给定抽取出的**新增类**（`category='new'`）实体，当匹配落库，则 `context_text` 是合法 JSON 信封且 `raw_context` 含命中行 ±3 行（表格行含 `【表头】`）；`changed/affected` 行的 `context_text` 为 `NULL`；`GET /match-results/{id}` 解析失败时返回空的 `ai_description` 而**不 500**。

**议题 5 · Prompt 升版与对齐**

- **AC-425**：给定 `NOISE_RULE_CODES` 与模板 Prompt 的标题类关键词，当运行对齐单测，则**双向包含**；删掉任一规则码或任一关键词，该用例必须变红。

**议题 5 · AI 语义补全与详情抽屉**

- **AC-426**：给定新增实体是接口路径（如 `/file/share/create`）且无描述，当匹配跑完，则 `context_text.ai_status='generated'`、`ai_description` 非空，且对应草稿的 `description` = 该描述。
- **AC-427**：给定语义补全调用失败或返回非 JSON，当匹配落库，则全部待补全实体的 `ai_status='unavailable'`、`ai_description` = 固定兜底文案，且匹配结果行数与 `ai_status` 之外的其他字段**不受影响**。
- **AC-428**：给定一条新增实体草稿，当点【详情】，则抽屉三段（`-raw` / `-ai` / `-judge`）均可见；`ai_status='unavailable'` 时 AI 段显示橙色兜底提示而不是空白。

**议题 5 · 模板迁移落地**

- **AC-429**：给定执行迁移 `0040`，当 `upgrade` 完成，则模板 `version_no` 由 1 变 2 且 `system_prompt` 含【实体抽取口径】段；`downgrade` 后回到 1 且正文还原。

**评审追加（AC-430 ~ AC-432，2026-12-14）**

- **AC-430**：给定某文档版本同时存在「最新的 `failed` 批次」与「较早的 `succeeded` 批次」，当页面挂载，则默认选中**最新的 `succeeded` 批次**并展示其主表与统计，**不显示**失败批次的空表（原 Bug 在刷新后不再复现）。
- **AC-431**：给定访客（`role='guest'`），当调用 `match-batches` / `match-aggregate` / `match-analyzed-chapters` 任意一个，则返回 403 `GUEST_NOT_ALLOWED`（先判成员、再判访客）。
- **AC-432**：给定另一项目的 `document_version_id`，当调用 `match-batches` / `match-aggregate`，则返回 404 `DOCUMENT_NOT_FOUND`；给定不属于本项目的 `baseline_revision_id` → 400 `BASELINE_REVISION_REQUIRED`；**两个参数都不传时正常返回**（404 不出现）。

---

## 8. 非功能

| 项 | 约束 |
|---|---|
| 性能 | 聚合查询走单条窗口 SQL（不 N+1）；`page_size ≤ 200`；行数上限按 `MAX_ENTITIES × 批次数` 估算，不加额外上限 |
| 延迟 | 语义补全每批 **+1 次** 模型调用（约 +20~60 秒） |
| **轮询上限算式**（评审 P1-1） | 实测 **15 实体 / 253s ≈ 17s/实体**；`MAX_ENTITIES=100` → 100 × 17s ≈ **28.3 分钟**；加补全 20~60s ≈ **29.3 分钟** → **30 分钟只余 40 秒余量，不够**。故 D1 上调为 **60 分钟（3_600_000ms）**，留约 2 倍余量；慢模型（>34s/实体）也不会误判 |
| 可观测 | 清洗命中可按规则码分组进 `stats.match_cleaned_count`（只进 JSON，不改表） |
| 兼容 | 存量结果行 `context_text=NULL`：详情抽屉「原文上下文」段显示「无上下文（15.5 之前的结果）」，不报错 |
| 幂等 | 聚合与批次列表都是纯读；重复调用结果一致 |

---

## 9. 依赖与影响

| 依赖 | 说明 |
|---|---|
| 15 期结论 `status` 语义 | 本期把「创建即 succeeded」改为 `pending`，是**修订**而非新增（§2.3） |
| `progress.py` | 进度仍是内存快照；状态落库是**补充**，不是替代 |
| `prompt_templates` | Prompt 在库里 → 必须迁移（0040） |
| `llm_run_logs` | 补全复用 `incremental_match`，不扩 CHECK |
| 契约脚本 | 端点 16→19、字段组 25→**31** |
| e2e 清理清单 | `incremental_match_results` / `baseline_new_drafts` 已在清理里（15 期 L4 教训），新列不改变清理方式 |

---

## 10. 风险与规避

| 风险 | 表现 | 规避 |
|---|---|---|
| 状态机改动波及断言 | 建记录断言变红 | §7.1 只有 3 条（2 条状态 + 1 条留痕用例改写），先改这几条并**显式汇报** |
| 「永久 running」 | 进程被杀后状态卡住 | 页面按「进行中」展示并允许重跑；不引入超时兜底写库（避免第二个写路径） |
| 清洗误杀真实功能 | 某些章节实体数骤降 | 保守回退 + 反例单测 + 真实文档前后对比（§tasks T258） |
| Prompt 改版结果漂移 | 实体数量变化 | 升 `version_no` 可回溯；回归时用同一份 DOCX 对比前后实体清单 |
| 聚合分页写错 | `total` 按原始行算 | AC-411 专门钉住「去重后分页」 |
| 累加视图误点固化 | 跨批次 409 | D2 只读 + AC-413 |
| JSON 信封解析失败 | 详情抽屉空白 | 读侧容错（AC-424 后半） |
| 补全调用失败连累整轮 | 匹配全挂 | 补全失败仅兜底文案（AC-427），绝不抛出 |
| **刷新后仍显示空批次** | 原 Bug 换场景复现（挂载选中 failed 批次） | AC-430：默认选**最新 succeeded** |
| **Tab ② 与主表口径不一致** | 用户以为「新增实体没被合并」 | 累加视图 Tab ② 常显 `match-aggregate-tip`；N11 明示本期按批次 |
| **图注规则误杀真实短功能名** | 某章实体数异常下降 | AC-420 收紧（须含图类关键词）+ 反例单测 |

---

## 11. 后续期（16 期）

`PROGRESS.md`「下期规划」登记：**16 期 · 测试点分析按目标文档聚合增量结果**

- 期望：测试点分析也支持跨批次累加视图 + 来源批次/**来源版本**列；
- 前置：本期聚合查询放在 `app/incremental/aggregate.py`（不写死在 `match_router.py`），16 期可搬迁复用；
- 现状：08 期 `test_case_analysis` 与测试点仍按单次分析记录呈现；
- **本期不预留抽象层**（避免过度设计），只保证查询函数可独立搬迁。
- **同时登记 2 项 15.5 明确不做的能力**（N11 / N12）：① Tab ②【新增实体】的**跨批次聚合**（先要定「跨批次采纳归属哪一批」）；② **跨版本 / 跨文档聚合**（届时「来源版本」列可升级为「来源文档」）。
