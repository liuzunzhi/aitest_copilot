# 15.6 期 · 增量分析「精准比对」证据与纠错闭环 · 规格

> 方案推演稿（**已定稿**）：`.trae/documents/15.6-evidence-and-remedy.md`。
> **15 条决策点已于 2026-12-17 由用户全部拍板**（见 §3.0.1）——执行期**不再征询**；
> 需要变更必须由用户显式提出并同步改方案与本文。
> 上游：15 期终局重构（T229 ~ T246）、15.5 期体验补全（T247 ~ T258），迁移 head `0040`。
> **本文是待 Review 的规格，未写任何业务代码。**

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | ① **撤销受影响**（新端点 `POST .../match-results/{id}/revoke`：标签置 `cleared` + 结果行归档，**`category` 逐字不变**）；② **证据落库**（候选清单**每轮一份**存新表 `incremental_match_candidates`；`context_text` 写入范围放宽到**所有类别**；结果行加 `hop_confidence` 逐跳置信度 + `hit_line_index` 命中行下标）；③ **抽屉③段重做**（需求侧原文 + 命中行高亮 + 候选清单折叠可展开、命中的那条高亮）/ **④段加逐跳置信度**（阈值后端下发）；④ **主表加【撤销】按钮**（二次确认弹窗）；⑤ **「已评审」前端展示**（主表顶部提示条 + 行级【已固化】Tag，接既有 `GET .../applied-labels`）；⑥ **AI 推导所属模块**（`module_name` 顺带返回 + `module_name_source` 四态 + 采纳强制确认）+ **语义补全 Prompt 进模板表**（`0041` 一条迁移吃三组）；⑦ **CSV 跨页 e2e 补强**（14-L3，纯测试） |
| **病根** | 15.5 hotfix 把 L2 护栏从「越权改判」降级为「仅提示」，理由是「改判后用户无法纠正」——**但「人工确认」的三个前提一个都没兑现**：用户看不到证据（③段无候选清单 / 无原文 / 无逐跳置信度）、不能撤销（14-L1 至今无端点）、不知道哪几行要确认（14-L4 前端零接线）。三者叠加 = **「模型判错了，用户既看不到证据、也不能撤销」** |
| **后端接口改不改** | **改**：新增 **1 个写端点** `POST .../match-results/{result_id}/revoke`；既有 `GET .../match-results/{id}` **加 5 个字段**（`candidate_snapshot` / `hit_line_index` / `hop_confidence` / `path_confidence_threshold` / **`context_lines`（评审修订 P0-1：此前根本没返回）**）。**零新增读端点**（已评审数走既有 `GET .../applied-labels`）；**既有 19 个契约端点其余零改动** |
| **表结构改不改** | **改**：**一条** `0041` 吃三组——① 新表 `incremental_match_candidates`（`analysis_id` 唯一索引 + `payload` MEDIUMTEXT + `candidate_count`）；② `incremental_match_results` 加 `hop_confidence` JSON + `hit_line_index` INT UNSIGNED，**并 `MODIFY context_text` 的列注释**；③ `baseline_new_drafts` 加 `module_name_source` VARCHAR(16)；④ 播种模板「增量分析·语义补全·防呆」（`task_type='incremental'`，**不改 CHECK**） |
| **前端改不改** | **改**：`MatchTraceDrawer.tsx`（③段重做 + ④段逐跳）、`MatchEntityTable.tsx`（操作列加【撤销】+ 行级【已固化】Tag）、`MatchAnalysisPanel.tsx`（顶部「已评审」提示条 + 撤销回调 + 批量刷新）、`MatchNewDraftPanel.tsx`（「AI 推导」灰字 + 采纳强制确认）、`api/index.ts`（类型 + 新端点） |
| **写路径动不动** | **零新建写路径**：标签写入仍只走 `apply.write_labels` / `new_drafts.adopt_draft`；撤销**只置 `cleared`**、**不写任何新标签**；新表是**只读证据存档表**，不参与基线写入（**不违反 15 期 C2 裁决**） |
| **错误码动不动** | **零新增**：复用 `LABEL_ALREADY_CLEARED` / `LABEL_NOT_FOUND` / `INCREMENTAL_ANALYSIS_NOT_FOUND` / `GUEST_NOT_ALLOWED` / `NOT_PROJECT_MEMBER` / `PROJECT_ARCHIVED` / `PROJECT_NOT_FOUND` |
| **AC 编号** | **AC-433 ~ AC-457**（15.5 期收尾 AC-432；**AC-457** 为 2026-12-17 Review 追加的「撤销同事务」断言） |
| **任务号** | **T259 ~ T271**（15.5 期收尾 T258） |
| **迁移号** | **`0041`**（一条吃三组；本期开始前 head `0040`） |
| **裁决状态** | **15 项决策点已由用户于 2026-12-17 全部按推荐拍板**（D1 ~ D14 + D3b，见 §3.0 / §3.0.1）；执行期不再征询 |

---

## 1. 背景与问题

### 1.1 七条债的登记出处（全部落到「文件:行号」级别）

| 编号 | 议题 | 登记位置 | 原始理由（原文摘录） |
|---|---|---|---|
| **15-L1** | AC-397 的候选清单 + 命中段落原文 | [PROGRESS §3.0](file:///d:/aitest_copilot/PROGRESS.md#L154) | 「候选清单是 `match_context` 的**临时结构，从未落库**。T240 的产出是纯前端 5 文件，**不能为此加后端字段**——需另开 Task」 |
| **15-L2** | AC-397 ④段的逐跳置信度 | [PROGRESS §3.0](file:///d:/aitest_copilot/PROGRESS.md#L155) | 「`graph_path` **只存章节 id 不存标题**，全表无逐跳置信度列。**不为凑 AC 编造数值**（把实体置信度冒充路径置信度会误导用户）——需 T217 快照边一并落库」 |
| **14-L1** | 「确认为受影响 / **撤销受影响**」行操作 | [PROGRESS §3.0.1](file:///d:/aitest_copilot/PROGRESS.md#L257) | 「要正确实现**需要后端新端点**：必须走 `incremental_labels` 映射才能避免**游离标签**；直接用 `POST /baselines/labels/{id}/clear` 会绕过映射。**风险大，不顺手做**」 |
| **14-L3** | 导出 CSV 的「不受分页影响」维度未真正覆盖 | [PROGRESS §3.0.1](file:///d:/aitest_copilot/PROGRESS.md#L259) | 「本期 e2e 只造了 **2 条实体**（`pageSize=10`），**分页根本没触发**」 |
| **14-L4** | 「已评审」事实的**前端展示** | [PROGRESS §3.0.1](file:///d:/aitest_copilot/PROGRESS.md#L260) | 「L6 的**后端载体**已落地；但**二次确认弹窗 / 引导条**仍是「恒显、只提醒、不阻断」——要展示「已评审数 / 已评审态」需要新增读接口（`GET .../applied-labels` 已有数据，但前端未接）」 |
| **F-1** | AI 推导新增实体的「所属模块」+ 确认锁定 | [PROGRESS「遗留问题（未排期）」](file:///d:/aitest_copilot/PROGRESS.md#L904) | 「Tab ② 的「所属模块」下拉框**支持选择已有模块，也支持手动输入新模块**，但**没有 AI 推导**——用户得逐个手动选或手动输入」 |
| **G-2** | 语义补全 Prompt 未进模板表 | [PROGRESS「技术债」](file:///d:/aitest_copilot/PROGRESS.md#L2514) | 「`MATCH_SEMANTIC_SYSTEM_PROMPT` 是**模块常量**（改文案要发版）」 |

### 1.2 15 期立下、至今未兑现的 AC-397

[15 期 spec §7.3](file:///d:/aitest_copilot/specs/15-incremental-analysis-refactor/spec.md#L837) 原文：

> **AC-397**：给定详情抽屉已打开 / 当查看内容 / 则**四段都在**：
> 判定摘要（含模型 `reasons` 原文 + 护栏留痕）、证据（diff hunks 或降级提示）、
> **上下文（候选清单 + 命中段落）**、传导链路（**可读章节名链 + 逐跳置信度**）

**今天抽屉的实际状态**（[MatchTraceDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/MatchTraceDrawer.tsx)）：

| 段 | AC-397 要求 | 实际 | 缺口 |
|---|---|---|---|
| ① 判定摘要 | 模型 `reasons` + 护栏留痕 | ✅ 有（15.5 hotfix 后还把「改判 / 提示 / 剔除」拆成三类） | — |
| ② 证据 | diff hunks 或降级提示 | ✅ 有（`diff_excerpt`） | — |
| ③ 上下文 | **候选清单 + 命中段落** | ⚠️ 只有「需求章节 / 匹配到的基线 / 本轮锚定 / 章节比对摘要」——**没有候选清单，没有命中段落** | **15-L1** |
| ④ 传导链路 | 可读章节名链 + **逐跳置信度** | ⚠️ 有可读章节名链（前端 `buildChapterChain` 拼的），**没有逐跳置信度** | **15-L2** |

### 1.3 为什么「③ 上下文」在主表行上恒为空（代码事实）

15.5 期补的 `context_text` **只对 `category='new'` 写**
（[service.py:2740](file:///d:/aitest_copilot/app/incremental/service.py#L2740) 的 `if outcome.category == "new":` +
[迁移 0039 注释](file:///d:/aitest_copilot/migrations/versions/0039_match_context_text.py#L72)），
而**主表行是 `changed` / `affected`**（[service.py:3022](file:///d:/aitest_copilot/app/incremental/service.py#L3022) 的
`_MATCH_MAIN_TABLE_CATEGORIES = ("changed", "affected")`）
→ **主表行的 `context_text` 恒为 `NULL`**。

所以**用户在主表点开任何一行，抽屉里都看不到原文上下文**。
（既有断言：[test_match_noise_and_context.py:416](file:///d:/aitest_copilot/tests/incremental/test_match_noise_and_context.py#L416)
`test_ac_424_changed_row_context_text_is_null` —— **本期要改这条断言**，见 §7.1。）

### 1.4 「撤销受影响」为什么不能用现成的 `clear_label`

[apply.py 的 docstring](file:///d:/aitest_copilot/app/incremental/apply.py#L12) 写着这条红线：

> **不物理删除任何标签行**：重跑只把本分析上一轮的生效标签置 `cleared`。

而 [impact.py 的 `review_entities`](file:///d:/aitest_copilot/app/incremental/impact.py#L1133) 写着：

> **必须复用产出段**（`apply.resolve_revision` + `apply.write_labels`），
> 否则产生**游离标签**（有 `baseline_labels` 行、无 `incremental_labels` 映射）——
> 产出段的 `clear_previous` 清不掉它们，标签会越积越多。

**「游离标签」的精确机制**：

```
写标签（正常路径）              直接 clear_label（错误路径）
─────────────────────         ─────────────────────────
baseline_labels  ← 写 1 行      baseline_labels  ← 置 cleared ✓
incremental_labels ← 写 1 映射   incremental_labels  ← 什么都没有 ✗
                                          │
                                          ▼
                          产出段 clear_previous 靠
                          「INCREMENTAL_LABEL JOIN BaselineLabel」
                          找标签 → 找不到映射行 → 清不掉
                          → 标签永远留着 → 越积越多
```

**实测依据**：[apply.py:180](file:///d:/aitest_copilot/app/incremental/apply.py#L180) 的 `clear_previous`
正是 `JOIN IncrementalLabel` 查标签 id —— 映射行不在，它就看不见这条标签。

所以 14-L1 **必须新写端点**，不能在前端调
`POST /baselines/labels/{id}/clear`（[baselines/router.py:525](file:///d:/aitest_copilot/app/baselines/router.py#L525)）。

### 1.5 「撤销受影响」在数据上长什么样（两个来源，一个端点覆盖）

`affected` 标签有**两个来源**，撤销的语义不同：

| 来源 | 怎么产生的 | 撤销语义 |
|---|---|---|
| **图扩散自动打** | [impact.py:839](file:///d:/aitest_copilot/app/incremental/impact.py#L839) 的 `DIFFUSION_SOURCE = "diffusion"` | 「这条 affected 是**扩散猜的**，我不同意」→ 撤销它 |
| **人工评审回写** | 用户勾选后 `POST .../impact/review` 写入（走 `review_entities`） | 「我评审过，**撤回评审**」→ 也是撤销，但语义更重 |

**两者都有 `incremental_labels` 映射行**（`review_entities` 走 `write_labels`，
[apply.py:341](file:///d:/aitest_copilot/app/incremental/apply.py#L341)），
所以**一个端点可以覆盖两种来源**——但**必须区分审计 action**（见 §5.4）。

---

## 2. 范围

### 2.1 本期做

| # | 项 | 归属 | 交付物 |
|---|---|---|---|
| 1 | **撤销受影响** | 14-L1 | 新端点 `POST .../match-results/{id}/revoke` + 主表行操作 + 独立审计 |
| 2 | **候选清单 + 命中段落原文落库** | 15-L1 | 新表 `incremental_match_candidates` + `context_text` 放宽 + `hit_line_index` + 详情接口返回 + 抽屉③段重做 |
| 3 | **逐跳置信度落库** | 15-L2 | 结果行加 `hop_confidence` + 抽屉④段逐跳展示（阈值后端下发） |
| 4 | **「已评审」前端展示** | 14-L4 | 前端接 `GET .../applied-labels` + 顶部提示条 + 行级 Tag |
| 5 | **导出 CSV 跨页覆盖** | 14-L3 | e2e 造 11 条 + 1 条断言（**不改产品代码**） |
| 6 | **AI 推导所属模块 + Prompt 进模板表** | F-1 + G-2 | 合并进**一条 `0041` 迁移** |
| 7 | **人工调整**——**采纳弹窗内可改** `parent_module_name` / `name` / `description` **三个字段** | **D15**（F-1 的延伸） | `adopt_draft` 加 `name` / `description` **覆盖参数**（**不碰 `update_draft`**）+ `NewDraftAdoptIn` 加字段 + 采纳弹窗 |

### 2.2 本期不做（红线，违反即返工）

| # | 不做 | 为什么 |
|---|---|---|
| N1 | **不新建基线写路径** | 撤销**只置 `cleared`**，不写任何新标签；【应用变更】仍只走 `apply.write_labels` / `impact.review_entities`；草稿采纳仍只走 `new_drafts.adopt_draft`。15 期 C2 裁决（另建表会让 `write_labels` / `adopt_draft` 撞外键 1452）——**新表是只读证据存档，不参与基线写入** |
| N2 | **不新增错误码** | 复用既有 `LABEL_ALREADY_CLEARED` / `LABEL_NOT_FOUND` / `INCREMENTAL_ANALYSIS_NOT_FOUND` / `GUEST_NOT_ALLOWED` / `NOT_PROJECT_MEMBER` |
| N3 | **不改 4 张旧结果表**（`incremental_conclusions` / `decisions` / `conflicts` / `labels`） | 15 期双轨制核心前提 |
| N4 | **不做跨批次聚合** | 16 期的活（16-1 / 16-2 / 16-3 三项） |
| N5 | **不做基线快照老化机制** | 14-L2 / 技术债——**架构决策**，不能当补丁做 |
| N6 | **不改 15 期的 L1 / L2 护栏**（三张词表 / 判定顺序 / 15.5 hotfix 的「仅提示」口径） | 15.5 hotfix 是**真 bug 修复**，不是待推翻的草案。**本期 `app/incremental/matcher.py` 零改动** |
| N7 | **不动旧链路 3 个路由文件**（`router.py` / `impact_router.py` / `links_router.py`） | 15 期红线延续（**T257 已把这条改为「意图口径」**：`impact_router.py` 允许加法式响应字段） |
| N8 | **不做「跨文档 / 跨版本」聚合** | 16 期的活（N12） |
| N9 | **不改 `app/common/errors.py`** | N2 的具体化 |
| N10 | **不物理删除任何行** | 全项目铁律：标签 / 结论 / 草稿 / 结果行一律逻辑状态 |
| N11 | **不改 `app/incremental/apply.py` 与 `app/baselines/new_drafts.py` 的写路径** | `create_draft` / `update_draft` / `skip_draft` / `adopt_draft` 的**行为**零改动；F-1 的 `module_name_source` 由**调用方赋值**（与 15 期 T254 写 `draft.source_match_result_id` 同款手法），不碰写路径函数体 |
| N12 | **不新增 `llm_run_logs.task_type` 枚举** | G-2 复用既有 `task_type='incremental'`（D11） |
| N13 | **不把「撤销」做成整批撤销** | 整批已有「结清」（`settle_round`）；本期只做**单行撤销**（D4） |
| N14 | **不把撤销做成可撤销** | 标签行 `cleared` 是终态；「可以重新分析」是唯一的回退路径 |

### 2.3 与上游的兼容约束

| 约束 | 说明 |
|---|---|
| 15.5 的 `context_text` 「仅 new 写」口径被修订 | 放宽为「**所有类别都写**」（D2）——**影响 1 条既有断言**，见 §7.1 |
| 15.5 的 `context_text` 列注释 | 「仅 category=new 写」→ 「所有类别都写；AI 两段仅新增类有值」——**`0041` 的 `MODIFY COLUMN` 要重复三个属性**（`验证约定` §3.6 铁律一） |
| 15 期 C2「零新建写路径」 | 继续守（N1）——新表是**只读证据存档表** |
| 15.5 hotfix 的护栏口径 | 不改（N6）——本期**依赖**「仅提示」这个前提，正是它让「撤销」变成必需 |
| 14 期 L6 的「已评审」载体 | 「已评审」的三件套载体（审计 + `baseline_labels.status` + `incremental_labels`）**已齐**，本期只做前端接线（**零新端点**） |
| 唯一键不新增 | 候选清单表用 `analysis_id` **唯一索引**（一轮一份，D1）；不新增结果表唯一键 |

---

## 3. 业务语义裁决

### 3.0 决策点表

| # | 决策点 | 拍板结果 | 备选 | 影响面 |
|---|---|---|---|---|
| **D1** | **候选清单落哪**：落**每行一份** vs 落**每轮一份** | **落每轮一份**（新增 `incremental_match_candidates` 表，分析级） | 落每行一份（JSON 列在结果行） | 表结构 / 端点 / 抽屉实现 |
| **D2** | **命中段落原文**：复用 `context_text` 列 vs 新加一列 | **复用 `context_text`**（把「仅 new 写」放宽到**所有类别**），**候选清单另落分析级表** | 新加 `evidence_text` 列 | 迁移 / 读侧 / 前端 |
| **D3** | **逐跳置信度**：存**逐跳数组** vs 存**整条路径的连乘值** | **存逐跳数组**（`[{chapter_id, confidence}]`），路径总置信度由前端/后端连乘 | 只存一个总置信度 | 列结构 / 抽屉④段 |
| **D3b** | **逐跳的「标红阈值」用哪一套** | **用闸②实际生效的那套**（下游=配置值或 None → 不标红；上游=0.50），**由后端下发** | 硬编码 0.5 / 用 0.70 的行级阈值 | 抽屉④段展示 |
| **D4** | **撤销的粒度**：撤销**单个实体行** vs 撤销**整个批次** | **单个实体行**（主表每行一个【撤销】按钮） | 整批撤销（已有的「结清」覆盖了这个） | 端点 / 前端交互 |
| **D5** | **撤销的清除原因**：用既有 `CLEAR_REASONS` 哪一类 | **`misjudged`（误判）** | 新增专用原因（要改 CHECK，违反 N2 精神） | `clear_label` 调用 |
| **D6** | **撤销后结果行怎么变**：`category` 改回？行归档？ | **行归档**（`status='archived'`）+ **标签置 `cleared`**；**不改 `category`** | 把 `category` 改成 `new` | 结果行语义 / 聚合口径 |
| **D7** | **撤销是否影响累加视图** | **不影响**（累加视图只收 `status='active'` 的行——撤销后该行退出聚合） | — | 聚合口径 |
| **D8** | **「已评审」展示位置** | **主表顶部提示条**（复用 15.5 的「按视图二选一显示统计条」口径）+ **行级 Tag** | 只在二次确认弹窗里 | 前端 |
| **D9** | **F-1 的模块名来源标记** | **`module_name_source` 列**：`ai_suggested` / `confirmed` / `null`（**三态**，评审修订 P2-6） | 不加列，用前端 state 记 | 迁移 / 草稿表 |
| **D10** | **F-1 采纳时是否强制确认** | **强制**：采纳前必须用户确认一次（确认后 `confirmed`） | 不强制，确认只是建议 | `adopt_draft` / 前端 |
| **D11** | **G-2 的 Prompt 模板命名与 `task_type`** | **`name='增量分析·语义补全·防呆'`、`task_type='incremental'`**（复用既有枚举，不改 CHECK） | 新增 `task_type='incremental_semantic'`（要改 CHECK + 迁移） | 迁移 / 模板表 |
| **D12** | **0041 是否合并三组列** | **合并成一条**（F-1 + G-2 + 15-L1/L2 的候选清单表） | 拆成 0041/0042/0043 | 迁移数 / 中间态风险 |
| **D13** | **15.5 的三处文档债 + 缺收官总结** | **已完成**（2026-12-17 本轮已改 3 处 + 补了收官总结，见 §11） | 单独开一个 doc 任务 | 文档一致性 |
| **D14** | **14-L3 是否本期做** | **做**（极小：e2e 造 11 条 + 1 条断言，**不改产品代码**） | 继续挂账 | 交付范围 |

### 3.0.1 拍板结果（2026-12-17，用户确认）

> **15 条决策点全部按推荐采纳。执行期不得再征询；需要变更必须由用户显式提出并同步改方案。**

| # | 决策点 | 拍板结果 | 落地要点 |
|---|---|---|---|
| **D1** | 候选清单落哪 | **每轮一份**（新表 `incremental_match_candidates`，`analysis_id` 唯一索引） | 一轮 100 实体 = 1 份清单（不是 8000 条副本）；详情接口同源 join（一次查清单表，**不 N+1**） |
| **D2** | 命中段落原文 | **复用 `context_text`**（放宽到**所有类别**都写；AI 两段对 changed/affected 恒为空） | `context_text` 列注释要改（`0041` 的 `MODIFY COLUMN`，按 `验证约定` §3.6 铁律一重复三属性）；存量行 `NULL` 读侧容错 |
| **D3** | 逐跳置信度 | **逐跳数组**（`hop_confidence` JSON 列） | `hop_confidence[i]` 与 `graph_path[i]` 一一对应；置信度是**路径连乘值**（不是单边置信度）；`NULL` 边按 1.0 参与 |
| **D3b** | 逐跳标红阈值 | **用闸②实际生效的那套**（下游=配置值或 None → 不标红；上游=0.50），**由后端下发** | 前端**不硬编码** 0.5 或 0.70 —— 后端随详情响应下发 |
| **D4** | 撤销粒度 | **单个实体行** | 主表每行一个【撤销】按钮 |
| **D5** | 撤销清除原因 | **`misjudged`** | 复用既有 `CLEAR_REASONS` 枚举 |
| **D6** | 撤销后是否改 `category` | **不改**——结果行归档（`status='archived'`），**不改 `category`** | 结果行是「模型当时判成什么」的历史事实；审计留 `before_data` |
| **D7** | 撤销是否影响累加视图 | **不影响** | 累加视图只收 `status='active'` 的行；撤销后该行退出聚合 |
| **D8** | 「已评审」展示位置 | **主表顶部提示条 + 行级 Tag** | **累加视图不显示**（跨批次无单一归属） |
| **D9** | F-1 模块名来源标记 | **`module_name_source` 列**（**三态**：`ai_suggested` / `confirmed` / `null`） | VARCHAR(16)，不加 CHECK（D9 确认不需要）；**`user_typed` 态已删**（评审修订 P2-6） |
| **D10** | F-1 采纳时强制确认 | **强制**——采纳时 `ai_suggested` → `confirmed` | 采纳成功后写 `confirmed`；**「`PATCH` 拒绝再改」这条删掉**（`PATCH` 本来就改不了模块名） |
| **D11** | G-2 Prompt 模板命名与 `task_type` | **`name='增量分析·语义补全·防呆'`、`task_type='incremental'`** | 复用既有枚举，不改 CHECK；`name` 前缀区分（vs `增量分析·匹配助手·防呆`） |
| **D12** | 0041 是否合并三组列 | **合并成一条** | 一条迁移吃三组列（F-1 + G-2 + 15-L1/L2）+ 新表；要么全上要么全不上 |
| **D13** | 15.5 文档债 + 收官总结 | **已完成**（本轮已改） | 本期不再重复——视为已完成项 |
| **D14** | 14-L3 是否本期做 | **做** | e2e 造 11 条 + 1 条断言；**不改产品代码** |
| **D15** | **人工调整**——AI 推导的字段**能不能改** | **能改**——**在采纳弹窗内**改 `parent_module_name` / `name` / `description` **三个字段**（**2026-12-20 用户拍板**） | ① **AI 推导给的是「默认值」，不是「不可改的答案」**——「大体对、细节要调」是常态；② **落点在采纳弹窗**（不是行内编辑）——采纳**是唯一必然发生的一步**，在这一步拦一次最省事；③ **`adopt_draft` 加 `name` / `description` 覆盖参数**（**默认 `None` = 不覆盖**）——**不碰 `update_draft`**（**N11 / R24 只锁 `update_draft`**，`adopt_draft` 是**加参数**不是改行为）；④ **`parent_module_name` 已经能传**（15 期 T246 就有），**本期只是把它搬进弹窗**并加**「AI 推导」灰字**提示；⑤ **`entity_type` 本期不做**——功能↔功能点变了，**基线结构与标签体系都跟着变**（`_adopt_function` / `_adopt_feature_point` 两条路径 + 标签类型），**超出「细节调整」范畴** |

**三项「拍板后必须守住」的约束**（**写进红线的 R16 / R17 / R18，执行期逐条自检**）：

1. **D1 的候选清单落每轮一份** → 详情接口的 `candidate_snapshot` 来自 `incremental_match_candidates`（**按 `analysis_id` 查，不按行查**）；
2. **D6 的不改 `category`** → 撤销**只归档结果行**，`category` 逐字不变——**用例必须断言**；
3. **D3b 的阈值由后端下发** → 前端不硬编码；**`low_confidence_threshold` 与逐跳标红阈值不是同一个数**
   （前者是**行级 0.70**，后者是**闸② 0.50 / 配置值**）——**不要在 UI 上混淆**。

### 3.1 D1 的两个方案对比（**已拍板 = 方案 B**）

**方案 A：候选清单落「每行一份」**（在结果行加一个 JSON 列）

```sql
ALTER TABLE incremental_match_results
  ADD COLUMN candidates_snapshot JSON NULL;  -- 该行那一轮的候选清单副本
```

| 优点 | 缺点 |
|---|---|
| 零新表、零新查询 | **候选清单 66~80 条 × 每行一份** → 一轮 100 实体 = **8000 条候选副本**，MEDIUMTEXT 撑不住 |
| 详情接口一次查询拿全 | **绝大多数副本逐字节相同**（同一轮所有实体共用一份清单）→ 存储浪费 ~100 倍 |
| 前端只查一个端点 | 存量行与新行的语义不一致（老行没这列） |

**方案 B：候选清单落「每轮一份」**（新增分析级表）

```sql
CREATE TABLE incremental_match_candidates (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  analysis_id     BIGINT UNSIGNED NOT NULL,
  payload         MEDIUMTEXT NOT NULL,
  candidate_count INT UNSIGNED NOT NULL,
  created_at      DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_imatchcand_analysis (analysis_id),
  KEY idx_imatchcand_count (candidate_count),
  CONSTRAINT fk_imatchcand_analysis FOREIGN KEY (analysis_id)
    REFERENCES incremental_analyses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='匹配候选清单存档（每轮一份：模型这一轮看到的候选基线）';
```

| 优点 | 缺点 |
|---|---|
| **一轮存一份** → 100 实体 = 1 份清单 | 多一张表（但**新表不等于新写路径**，见下） |
| 与「清单是**这一轮模型的输入**」的事实一致 | 详情接口要多查一次（**同源 join**，不是 N+1） |
| 候选清单**可事后回看**（模型当时看到的就是这些） | 存量行（0040 之前）没有清单 → 抽屉要显示「本批无候选清单存档」 |

> **「新增表」≠「新建写路径」**：N1 说的「不新建写路径」指的是**不新建「往基线写标签」的路径**
> （15 期的 C2 裁决：另建表会让 `apply.write_labels` / `adopt_draft` 撞外键 1452）。
> 这张表是**只读的证据存档表**，不参与任何基线写入，**不违反 C2**。

**✅ D1 已拍板 = 方案 B**。理由：**候选清单本来就是「这一轮的模型输入」，不是「某一行的证据」**——
把它按行复制 100 份是纯浪费，且会让「这行到底看到了什么」这个问题变得不可回答。

### 3.2 D2 的两个选项对比（**已拍板 = 复用 `context_text`**）

| 选项 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **复用 `context_text`** | 把「仅 new 写」放宽为「**所有类别都写**」，`ai_description` / `ai_status` 对 `changed` / `affected` 行恒为空 | 零新列；抽屉③段的「原文上下文」复用现成组件（15.5 期 T257 已做出来） | `context_text` 语义变浑（它本来是「新增类实体的原文上下文」）；**存量行（`NULL`）与新行语义不同**——但抽屉本来就为存量行准备了空态 |
| **新加 `evidence_text` 列** | 结果行加一列专放「命中段落原文」 | 语义单一；`context_text` 零改动 | **多一列**（与 `hit_line_index` 并列又多一列） |

**✅ D2 已拍板 = 复用 `context_text`**，理由：
1. **零新列**（`hit_line_index` 是定位辅助，不是内容载体）；
2. `context_text` 已经是**「这条实体的原文上下文 + AI 补全」**的 JSON 信封，
   `changed` 行填 `raw_context` / `context_lines`、`ai_description=''` / `ai_status='skipped'`
   **语义仍然自洽**（信封的 4 个字段在 `changed` 行只是 AI 两段为空）；
3. 前端抽屉③段**零改动**就能显示「原文上下文」。

> **代价登记**：`context_text` 的列注释要改（从「仅 category=new 写」改为「所有类别都写；AI 两段仅新增类有值」）。
> 迁移 `0039` 的注释**不回改**（历史记录），0041 里 `MODIFY COLUMN` 改注释——**这正是 `验证约定.md` §3.6 铁律一的场景**
> （`MODIFY COLUMN` 是全量替换语义，**必须重复给三个属性**：`existing_type` / `nullable` / `comment`）。

### 3.3 D3 的逐跳置信度结构（**已拍板 = 逐跳数组**）

> **⚠️ 评审修订（P0-3）：引擎侧「没有」逐跳置信度**——
> 原判断「引擎侧已经有了（`WalkPath.path_confidence`），只是没落到结果行」**不成立**：
> [graph_walk.py:263](file:///d:/aitest_copilot/app/incremental/graph_walk.py#L263) 的 `walk` 里
> `new_confidence = confidence * edge.confidence` **只保留终点值**，
> `WalkPath` 只有**一个** `path_confidence`（整条路径的连乘值），**没有逐跳的中间值**。
>
> **✅ 拍板方案 A**：**改 `graph_walk` 加字段**——`WalkPath` 加
> `hop_confidences: tuple[Decimal, ...]`，在 `walk` 里**顺带记录**每一跳的累计值。
> **改的是「加字段」不是「改算法」**：BFS 逻辑 / 断环计数 / 连乘语义 / 剪枝口径**零改动**
> （红线 Z6 改为「只允许加字段，不改算法」，Z21 逐行钉住）。
>
> [service.py:2778](file:///d:/aitest_copilot/app/incremental/service.py#L2778) 现在只落
> `graph_path=list(chain) if chain else None`（**纯章节 id**）。

**落库形态**：

```json
[
  {"chapter_id": 52867, "confidence": 0.85, "direction": "downstream"},
  {"chapter_id": 52870, "confidence": 0.62, "direction": "downstream"}
]
```

- **与 `graph_path` 长度一致**（一一对应）——`graph_path[i]` 是第 i 跳的章节，`hop_confidence[i]` 是第 i 跳的置信度；
- **每跳带 `direction`**（`downstream` / `upstream`）——**它是「这条链的方向」的属性**，
  后端据此取对应方向的闸② 阈值下发给前端（D3b：`downstream` → `min_path_confidence` 或 `None`；`upstream` → `0.50`）；
  **不是**把阈值塞进逐跳数组（阈值由详情响应顶层的 `path_confidence_threshold` 下发）；
- **置信度是「从根到第 i 跳」的累计连乘值**，
  **不是每一跳单边的置信度**——这点必须写进 spec，否则后人会以为是「这条边的原始置信度」；
  → **末位元素恰好等于 `WalkPath.path_confidence`**（既有语义，不新造）；
- **`NULL` 边按 1.0 参与**（`graph_walk` 的既有口径：人工补链不填置信度 → `null_confidence_as` 默认 1.0）。

> **落库来源**：`match_scope.ScopeExpansion` 现在只存 `downstream_paths` / `upstream_paths`
> （**纯 id 元组**）→ 需要**同步落逐跳置信度**。
> 改动点在 [match_scope.py:129](file:///d:/aitest_copilot/app/incremental/match_scope.py#L129) 的 `_merge_best`
> （现在只合并 id 元组 + 置信度到 `downstream_confidence` 字典，
> **而那个字典存的是「章节 → 终点连乘值」，不是逐跳，也不出到 `ScopeExpansion`**）
> → **加一个逐跳映射字段**即可，**不改遍历逻辑**。

### 3.4 D6 的语义裁决：撤销后**不改 `category`**

**结果行是「模型当时判成什么」的历史事实**，不是「当前有效的结论」。

- 撤销 = 「我不同意这个结论」→ 标签置 `cleared`（基线侧不再生效）+ **结果行归档**（`status='archived'`，退出聚合与主表）；
- **不改 `category`**：改成 `new` 等于**篡改历史**——下次有人查「这轮模型把文件分享判成了什么」会得到假答案。
- 审计留痕（`before_data` / `after_data`）记录「用户撤销了这条，模型原判 `changed`」。

> 这与 15 期的既有语义一致：`apply.clear_previous` 重跑时也只把标签置 `cleared`，**不动结论行的事实**。

### 3.5 D9 / D10 的模块名来源状态机（**评审修订 P2-6：三态**）

> **⚠️ 评审发现的架构假设错误（原四态机作废）**：
> 原方案列了四态并要求「用户手动输入模块名并**保存草稿** → `user_typed`」+
> 「`PATCH` **拒绝**改已 `confirmed` 的模块名」。
> **实读结论：这两条在当前架构里没有落点**——
> ① `update_draft`（[new_drafts.py:238](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L238)）
> **只处理 `name` / `description` / `label_type` / `source_chapter_id`**——**不处理 `parent_module_name`**；
> ② 前端（[MatchNewDraftPanel.tsx:262](file:///d:/aitest_copilot/web/src/pages/MatchNewDraftPanel.tsx#L262)）
> 是**采纳时才提交** `parent_module_name` → 模块名是「**采纳时的一次性选择**」，不是草稿行上的可编辑字段。
>
> **✅ 拍板：简化成三态**（`confirmed` 是**采纳时**产生，不是「保存草稿时」）：

| `module_name_source` | 什么时候是它 | 谁能改成别的 |
|---|---|---|
| `null` | 草稿创建时**没有**模块名（模型没给、用户也没选） | 采纳时用户选了 → `confirmed` |
| `ai_suggested` | **模型顺带返回**了 `module_name`（F-1） | 采纳时用户选了 → `confirmed` |
| `confirmed` | **用户采纳时选了 / 输入了模块名**（D10 强制确认） | **无人能改**（草稿已 `adopted`，`_ensure_pending` 拦住） |

> **「采纳强制确认」的实现口径**（D10）：前端在采纳前弹一次确认（「AI 推导的所属模块是 X，确认采纳？」）；
> 用户**取消** → **不采纳**（草稿仍 `pending`）；用户**确认** → `adopt_draft` 后 `module_name_source='confirmed'`。
> 后端**不强制**这个确认动作（前端交互）。
>
> **⇒ 「`PATCH` 拒绝改已 `confirmed` 的模块名」这条删掉**——`PATCH` 本来就改不了模块名，
> **不需要新增拒绝逻辑**（防一个不存在的漏洞）。
> **本期不给草稿新增「编辑模块名」能力**（那是产品功能新增，超出本期范围）。

---

## 4. 数据模型

### 4.1 迁移 `0041`（**一条迁移吃三组**，D12）

```sql
-- ① 新表：候选清单存档（每轮一份）
CREATE TABLE incremental_match_candidates (
  id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  analysis_id     BIGINT UNSIGNED NOT NULL,
  payload         MEDIUMTEXT NOT NULL,
  candidate_count INT UNSIGNED NOT NULL,
  created_at      DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (id),
  UNIQUE KEY uk_imatchcand_analysis (analysis_id),
  KEY idx_imatchcand_count (candidate_count),
  CONSTRAINT fk_imatchcand_analysis FOREIGN KEY (analysis_id)
    REFERENCES incremental_analyses (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='匹配候选清单存档（每轮一份：模型这一轮看到的候选基线）';

-- ② 结果行加两列（15-L2 逐跳置信度 + 15-L1 命中行下标）
ALTER TABLE incremental_match_results
  ADD COLUMN hop_confidence JSON NULL
    COMMENT '传导链逐跳置信度（[{chapter_id, confidence, direction}]；无扩散时为 NULL）',
  ADD COLUMN hit_line_index INT UNSIGNED NULL
    COMMENT '需求侧实体在原始章节正文里的命中行下标（1-based；定位不到为 NULL）';

-- ③ context_text 的注释放宽（D2：不再「仅 category=new 写」）
ALTER TABLE incremental_match_results
  MODIFY COLUMN context_text MEDIUMTEXT NULL
    COMMENT '实体的原文上下文（JSON 信封：raw_context / context_lines / ai_description / ai_status / ai_model；所有类别都写，AI 两段仅新增类有值）';

-- ④ 草稿表加一列（F-1）
ALTER TABLE baseline_new_drafts
  ADD COLUMN module_name_source VARCHAR(16) NULL
    COMMENT '所属模块名的来源：ai_suggested（模型推导） / confirmed（用户采纳时确认）；为空=未填';

-- ⑤ 播种语义补全模板（G-2）
INSERT INTO prompt_templates
  (name, task_type, description, system_prompt, user_prompt, version_no, status)
VALUES (
  '增量分析·语义补全·防呆',
  'incremental',
  '新增类实体的 AI 语义补全（15.5 期模块常量迁表）',
  '<MATCH_SEMANTIC_SYSTEM_PROMPT 原文>',
  '<固定 user 模板>',
  1, 'active'
);
```

**逐条理由**：

| 列 | 为什么这么定 |
|---|---|
| `incremental_match_candidates` | **每轮一份**（D1 方案 B）。`analysis_id` 唯一索引 → 一轮只能存一份；`payload` 用 MEDIUMTEXT（候选 80 条 × 每条约 200 字 ≈ 16000 字，TEXT 的 64KB 够但 MEDIUMTEXT 更稳） |
| `hop_confidence` JSON | **逐跳数组**（D3）：`[{"chapter_id": 52867, "confidence": 0.85, "direction": "downstream"}, ...]`。与既有 `graph_path`（章节 id 数组）**一一对应**——`graph_path[i]` 的置信度 = `hop_confidence[i].confidence`；`direction` 供后端取对应方向的闸② 阈值（D3b） |
| `hit_line_index` | 命中行在 **`raw_context` 块内**的行号（1-based，**评审修订 P0-2：不是原文行号**）。`context_text.context_lines.start/end` 是**原文**的窗口范围——**两者坐标系不同**；这列给的是**块内**位置，抽屉③段据此**高亮命中行**。**实施期修正（T261 实跑后）**：定位不到（被长度截断）落 **`NULL`** 而不是 `0`——`0` 不是合法的块内行号，前端拿 `0` 会指向「第 0 行」；前端判定 **`NULL` → 不高亮**（不猜） |
| `context_text` 的 `MODIFY COLUMN` | 注释要与 D2 的新口径一致。**必须重复三个属性**（`existing_type=MEDIUMTEXT` / `nullable=True` / `comment=...`）——`MODIFY COLUMN` 是全量替换语义，漏一个属性会把它重置掉（`验证约定` §3.6 铁律一） |
| `module_name_source` | VARCHAR(16) + **不加 CHECK**（D9 已拍板确认不需要）；**三态**（`ai_suggested` / `confirmed` / `null`，评审修订 P2-6） |
| 模板播种 | `task_type='incremental'`（D11）——**复用既有枚举，不改 CHECK**；`name` 前缀区分（`增量分析·语义补全·防呆` vs 既有的 `增量分析·匹配助手·防呆`）。**播种正文必须与 15.5 期模块常量逐字一致**（AC-454）——**内容零漂移** |

> **为什么 `hit_line_index` 单独一列而不是塞进 `context_text` 信封**：
> `context_text` 的 AI 两段是**语义补全专属**字段，塞进 `changed` 行会让它变成「大杂烩」。
> **分列更清晰**。

### 4.2 `context_text` 放宽后的写入范围（D2）

| 类别 | `raw_context` | `context_lines` | `ai_description` | `ai_status` | 语义补全 |
|---|---|---|---|---|---|
| `new` | ✅ ±3 行原文 | ✅ | ✅ 人话 / 兜底 | `generated` / `unavailable` / `skipped` | **触发**（15.5 T256） |
| `changed` | ✅ ±3 行原文 | ✅ | `''` | `skipped` | **不触发**（15.6 新增） |
| `affected` | ✅ ±3 行原文 | ✅ | `''` | `skipped` | **不触发**（15.6 新增） |

> **为什么 `changed` / `affected` 也要原文**：它们是**主表行**——用户点开抽屉就是为了看
> 「凭什么判它变更」。15.5 期只给 `new` 写，恰恰**漏掉了用户最需要证据的那两类**。

### 4.3 零改动

| 表 | 说明 |
|---|---|
| `incremental_conclusions` / `incremental_decisions` / `incremental_conflicts` / `incremental_labels` | **零改动**（N3） |
| `baseline_labels` | **零改动**（撤销只改 `status` / `cleared_by` / `cleared_at` / `clear_reason` / `clear_note`，全是既有列） |
| `prompt_templates` | **零结构改动**（只播种一行；`task_type` CHECK 不动，N12） |
| `incremental_analyses` | **零改动**（候选清单靠 `analysis_id` 关联，不加列） |

---

## 5. 后端接口

### 5.1 新增端点（**1 个写 + 0 个读**）

```
POST /api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/{result_id}/revoke
```

**为什么不需要新的读端点**：
- 候选清单 → `GET .../match-results/{id}`（既有详情端点）**加字段**即可；
- 逐跳置信度 → 同上；
- 已评审数 → `GET .../applied-labels`（**既有端点**，14 期已落地，前端未接）→ **纯前端接线**。

### 5.2 撤销端点的完整链路（**校验顺序逐条钉住**）

```
POST .../match-results/{result_id}/revoke
  ↓
service.revoke_match_result(session, project_id, analysis_id, result_id, actor)
  ↓
① 校验顺序（逐条钉住，写进 AC）
   ①a 项目不存在 → 404 PROJECT_NOT_FOUND
   ①b 项目归档 → 409 PROJECT_ARCHIVED
   ①c 权限：**成员可写、访客 403**（复用 ensure_match_member_writable 的既有口径）
   ①d 分析记录不存在 / 不属于本项目 → 404 INCREMENTAL_ANALYSIS_NOT_FOUND
   ①e 结果行不存在 / 不属于本分析 → 404 INCREMENTAL_ANALYSIS_NOT_FOUND
  ↓
② 查映射行：SELECT ... FROM incremental_labels
     WHERE analysis_id = :analysis_id
       AND target_type = :row.matched_target_type
       AND target_id   = :row.matched_target_id
       AND label_type  = :row.category        ← 与结果行的 category 一致
   → 查不到 → 404（该行没有可撤销的映射）
  ↓
③ **先归档结果行**（**不改 category**，D6）
   row.status = 'archived'          ← 退出主表 + 退出聚合（D7）
   session.flush()
   ⚠️ **必须排在 ④ 之前**——clear_label 内部会 commit，归档放后面就落进下一个事务
  ↓
④ 走既有 clear_label（D5：misjudged）
   baseline_service.clear_label(
       session, project_id=..., label_id=mapping.baseline_label_id,
       actor=actor, clear_reason='misjudged', clear_note=None,
       skip_permission_check=True,     ← 权限已在 ① 判过
   )
   → 自带：审计 baseline.label.clear / 依赖测试点「需复审」标记 / 6 类原因校验
   → 它内部的 session.commit() **把 ③ 的归档与标签清除一起提交**（同一个 session）
  ↓
⑤ 写审计（**独立 action**，与「评审回写」区分）
   action = 'incremental.match.revoke'
   before_data = {category, matched_target_*, confidence, reasons, guard_note}
   after_data  = {label_status: 'cleared', result_status: 'archived'}
   → 需要 label.status 才能填 after_data → 只能排在 ④ 之后 → 单独提交一次
  ↓
⑥ 幂等：再撤一次 → 映射行还在但标签已 cleared
   → clear_label 抛 LabelAlreadyCleared → 映射为 409（**既有错误码**）
```

> **事务边界（2026-12-17 实读确认）**：`clear_label` 的 `session.commit()` commit 的
> **就是调用方传进来的那个 session 对象** → **归档放在它之前，两者同事务提交，中间态消除**。
> 残余窗口：⑤ 的审计在 commit #1 之后单独提交 → 它失败时**业务状态仍完全正确**
> （标签已清 + 行已归档），**只丢留痕**。详见 plan §2.1.3。

> **⚠️ `clear_label` 的权限口径必须核对**：
> [baselines/service.py:1370](file:///d:/aitest_copilot/app/baselines/service.py#L1370) 的 `clear_label`
> 内部调 `_ensure_admin`（**限项目管理员**）——
> **这与「成员可写」的撤销口径冲突**。
> **本期的处理**（plan §2.1.2 决策 C）：撤销端点**不复用 `clear_label` 的权限校验**，
> 而是在**服务层先判「成员可写」**（`ensure_match_member_writable`），
> 再**绕过 `clear_label` 的 `_ensure_admin`**——但**复用 `clear_label` 的其余全部逻辑**
> （状态机 / `clear_reason` 校验 / 依赖测试点标记 / 审计）。
> **实现方式**：把 `clear_label` 的「权限校验」与「清除逻辑」**拆开**——
> `clear_label` 增加一个**内部参数** `skip_permission_check`（默认 `False`，**既有调用方零改动**），
> 撤销端点传 `True`。**这是唯一允许动 `app/baselines/service.py` 的地方**，且只加参数不改行为。

### 5.3 撤销端点**为什么不直接调 `clear_label`**（映射行口径）

| 做法 | 结果 |
|---|---|
| ❌ 前端直接调 `POST /baselines/labels/{id}/clear` | 标签清了，但**`incremental_labels` 映射行还在** → 产出段的 `clear_previous` 靠映射 JOIN 找标签 → **映射行指向一条已 cleared 的标签** → 后续重跑时 `clear_previous` 查到它、但 `BaselineLabel.status != 'active'` → 跳过 → **映射行成了僵尸**；更糟的是若有人**重新固化**同一个目标，会撞唯一键 `uk_blabels_active`（因为 `active_key` 是生成列，cleared 后为 NULL，新行能建）→ 产生**同目标两条映射行** |
| ✅ 新端点走 `incremental_labels` 映射 | 标签行与映射行**成对**变化：标签 `cleared` + 映射行**保留历史**（见下）→ 产出段清理口径一致 |

> **映射行要不要动？** 这是 D4 的**子项**（不在 15 条拍板清单内），**按推荐执行 = 选项 i**：
> - **选项 i（采纳）**：`incremental_labels` 行**不动**（保留历史），只把 `baseline_labels.status` 置 `cleared`
>   ——**与既有 `settle_round` / `clear_previous` 的口径完全一致**（它们也只置标签、不删映射行）；
> - **选项 ii（未采纳）**：给 `incremental_labels` 加一列 `revoked_at`，撤销时写时间戳
>   ——语义更清楚，但要**改表**（并入 0041）+ 改所有查询口径。
>
> **选项 i 的理由**：**零表结构变更**、与既有语义一致。映射行「在」就说明「这一轮曾经产出过这条标签」，
> 「标签是不是还生效」由 `baseline_labels.status` 回答——**这正是 14 期 L6「已评审」载体的三件套口径**
> （审计 + 标签状态 + 映射历史）。**不新增第四个载体。**
>
> ⚠️ 若要改走选项 ii，**必须由用户显式提出**（会改 0041 的列清单 + 改所有映射查询口径）。

### 5.4 409 与幂等的错误码复用

| 情形 | 复用错误码 | HTTP |
|---|---|---|
| 标签已清除（重复撤销） | `LABEL_ALREADY_CLEARED` | 409 |
| 标签不存在 | `LABEL_NOT_FOUND` | 404 |
| 该结果行不存在 / 不属于本分析 | `INCREMENTAL_ANALYSIS_NOT_FOUND`（**既有码**——[既有详情端点](file:///d:/aitest_copilot/app/incremental/service.py#L3409)就是这么用的） | 404 |
| 该结果行**没有可撤销的映射** | `INCREMENTAL_ANALYSIS_NOT_FOUND`（**同码复用**——语义偏差：实为「无可撤销的映射」） | 404 |
| **该结果行是 `category='new'`**（**评审修订 P1-5**） | `INCREMENTAL_ANALYSIS_NOT_FOUND`（**同码复用**） | 404 |
| 访客 | `GUEST_NOT_ALLOWED` | 403 |
| 非成员 | `NOT_PROJECT_MEMBER` | 403 |

> **N2「不新增错误码」能守住**：既有详情端点 [service.py:3409](file:///d:/aitest_copilot/app/incremental/service.py#L3409)
> 已经用 `INCREMENTAL_ANALYSIS_NOT_FOUND` 表达「匹配结果不存在」——撤销端点**沿用同一口径**，
> **零新增错误码**。
> **两处语义偏差**：「该行没有可撤销的映射」与「该行是新增类（new）」都用这个码，
> 错误文案要写清楚——**该偏差已登记**（属 N2「不新增错误码」的必然结果）。

> **⚠️ 类别前置校验（评审修订 P1-5）**：
> `IncrementalMatchResult.category` 的 CHECK 允许 `'new'`（[models/incremental.py:576](file:///d:/aitest_copilot/app/models/incremental.py#L576)），
> 但**主表只收 `changed` / `affected`**（新增类走 Tab ② 的草稿通道）。
> → 撤销端点**必须前置校验** `row.category in ('changed', 'affected')`，
> 否则传一条 `new` 行的 `result_id` 会一路走到「查不到映射 → 404」——**报错文案会误导用户**
> （用户以为映射丢了，实际是「这行根本不在主表」）。
> **文案**：「该行是新增类（new），不在主表，无可撤销的『受影响』映射」。

### 5.5 详情端点的加字段

`GET .../match-results/{id}`（既有端点，[match_router.py:444](file:///d:/aitest_copilot/app/incremental/match_router.py#L444)）响应**加 5 个字段**：

| 字段 | 类型 | 来源 |
|---|---|---|
| `candidate_snapshot` | `list` | 新表 `incremental_match_candidates.payload`（**按 `analysis_id` 查**，与结果行同分析） |
| `hit_line_index` | `int \| null` | 结果行新列（**`raw_context` 块内行号**，不是原文行号） |
| `hop_confidence` | `list \| null` | 结果行新列 |
| `path_confidence_threshold` | `float \| null` | **闸②实际生效值**（按 `hop_confidence[i].direction` 取对应方向） |
| **`context_lines`** | **`dict \| null`** | **`context_text` 信封（评审修订 P0-1：此前根本没返回——本期必须补上**） |
| `raw_context` | 已存在 | `context_text` 信封（**D2 放宽后 `changed` / `affected` 行也有值**） |

> **P0-1 修订说明**：`context_lines` 此前**没在详情端点返回**——
> `_match_context_fields`（[service.py:3453](file:///d:/aitest_copilot/app/incremental/service.py#L3453)）
> 只解了 `raw_context` / `ai_description` / `ai_status`，
> `MatchEntityDetailOut` 也**没有这个字段**。
> → **本期必须补**：`_match_context_fields` 加解 + `MatchEntityDetailOut` 加字段。
> **它是 `hit_line_index` 的基座**——但两者**坐标系不同**（见 plan §2.5.1 的对照表）。

> **`candidate_snapshot` 的元素形状**（前端要渲染「模型这一轮看到的候选清单」）：
> 每条 = `{target_type, target_id, name, description, function_name, module_name, source_chapter, is_entry, is_ops_side}`
> ——**与 [match_prompt.py:175](file:///d:/aitest_copilot/app/incremental/match_prompt.py#L175) 的 `MatchCandidate` 字段逐字对齐**
> （多两个 `is_entry` / `is_ops_side` 预标记，**让前端不必再判断**）。
>
> **「前端不能另写一套渲染」**：抽屉③段的候选清单展示**必须**与
> [match_prompt.py:247](file:///d:/aitest_copilot/app/incremental/match_prompt.py#L247) 的 `_render_candidate`
> **同源**——两套口径必然漂移。本期采用「**后端存结构化字段，前端按同一套字段渲染**」，
> 并用**契约脚本 + e2e 断言**锁住字段名（不在前端另写一套「Prompt 渲染逻辑」）。

> **契约脚本要同步**：`check_frontend_contract.py` 的 `EXPECTED_PAIRS` 从 **31 → 32**
> （`MatchEntityDetailOut` 加 **5 个字段**：`candidate_snapshot` / `hit_line_index` / `hop_confidence` /
> `path_confidence_threshold` / **`context_lines`（P0-1）**，**同名字段组 +1**——不是 +5）；
> `EXPECTED_ENDPOINTS` 从 **19 → 20**（新增 1 个 revoke 端点——**它挂在 `match-results/{X}/revoke` 下，
> **必须同步扩 `_MATCH_ANALYSIS_PATH` 正则**，否则前后端**都会漏收** → 集合一致但一个都没查 = **假绿**，
> 见 `验证约定` §3.7 铁律一）。
>
> **⚠️ 正则的形态（P1-4）**：revoke 端点的完整路径是
> `analyses/{X}/match-results/{X}/revoke`——**`{X}` 是数字 id**，
> 正则里要写 **`match-results/\{X\}/revoke`**（**不是** `match-results/revoke`，那样**匹配不到**）。
>
> **两处锚点分两个 Task 改**（见 tasks.md T262 / T266）：
> **T262 只改字段组**（31 → 32 字段组，端点数仍 19）；
> **T266 加前端调用时再改端点数**（→ 20）并**同步扩 `_MATCH_ANALYSIS_PATH` 正则**。
> （**为什么不是 T265**：契约脚本核对的是「**前端调用的**端点在后端存在」——
> T265 只加后端端点、前端还没调 → 端点集合仍是 19，**改锚点会假红**。）

### 5.6 G-2 的读侧改造（模板进表）

| 项 | 改动 |
|---|---|
| `match_semantic.py` | `MATCH_SEMANTIC_SYSTEM_PROMPT` **模块常量保留**（**迁移的正文来源**），但**运行期从 DB 读**；新增 `load_semantic_template(session)`；`complete_descriptions` 的 `system_prompt` 参数**默认改为 `None`** → 运行时从 DB 取 |
| 模板缺失 / 停用 | **降级**：回落模块常量 + 记 warning（**绝不抛异常**——与 `load_diffusion_config` / `load_upstream_config` 同一约定） |
| `MockProvider` | `[MATCH_SEMANTIC]` 前缀分支**零改动**（`mock.py` 的 `MATCH_SEMANTIC_SYSTEM_PREFIX` 仍是 `[MATCH_SEMANTIC]`，与模板正文前缀一致 → 分流仍生效） |

> **前缀锚点**：模板正文的**第一行必须仍是 `[MATCH_SEMANTIC] 你是需求语义补全助手。……`**——
> [mock.py:172](file:///d:/aitest_copilot/app/llm/mock.py#L172) 按 `startswith` 分流，改前缀 Mock 就分流不到。
> **与 15 期 `[MATCH_SYSTEM]` 的教训同源**（15 期 spec §7.3 已登记）。

---

## 6. 前端

### 6.1 组件与职责

| 文件 | 职责 | 改动 |
|---|---|---|
| `MatchTraceDrawer.tsx` | 详情抽屉（①②③④ 四段） | **③段重做**（原文 + 命中行高亮 + 候选清单折叠/展开/高亮）+ **④段加逐跳置信度** |
| `MatchEntityTable.tsx` | 主表 | 操作列加【撤销】+ 行级【已固化】Tag |
| `MatchAnalysisPanel.tsx` | 面板（顶部按钮链 + 三 Tab） | 顶部「已评审」提示条 + 撤销回调 + 撤销后刷新 |
| `MatchNewDraftPanel.tsx` | Tab ② 草稿队列 | 「AI 推导」灰字 + 采纳强制确认弹窗 |
| `api/index.ts` | API 客户端 | 类型加字段 + `revokeMatchResult` |

### 6.2 testid 清单（新增，全部必须落地）

| testid | 位置 | 用途 |
|---|---|---|
| `match-trace-context-raw` | 抽屉③段 | 需求侧原文块（**存在性断言**） |
| `match-trace-context-hit-line` | 抽屉③段 | **命中行高亮**（一行一个） |
| `match-trace-candidates-toggle` | 抽屉③段 | 候选清单折叠/展开按钮 |
| `match-trace-candidate-count` | 抽屉③段 | 候选条数文本 |
| `match-trace-candidate-{target_type}-{target_id}` | 抽屉③段 | 单条候选（**命中那条加 `match-trace-candidate-hit`**） |
| `match-trace-hop-confidence-{index}` | 抽屉④段 | 第 index 跳的置信度 |
| `match-entity-revoke-{row.id}` | 主表行 | 【撤销】按钮 |
| `match-entity-reviewed-{row.id}` | 主表行 | 【已固化】Tag |
| `match-reviewed-banner` | 主表顶部 | 「本轮已评审 N 条」提示条 |
| `match-draft-module-ai-suggested` | Tab ② | 「AI 推导」灰字 |
| `match-draft-adopt-confirm` | Tab ② | 采纳前的强制确认弹窗 |

> **既有 testid 一个都不许改名**（红线 R11）——只新增。

### 6.3 抽屉③段「上下文」重做

```
今天
③ 上下文
  需求章节 | 匹配到的基线 | 本轮锚定 | 章节比对摘要

15.6 之后
③ 上下文
  ┌ 需求侧原文 ─────────────────────────────┐
  │ 【表头】接口名 | 方法 | 变更类型 | 说明   │
  │ /file/recycle/list | POST | 新增 | ...   │  ← 命中行高亮
  └──────────────────────────────────────────┘
  ┌ 模型这一轮看到的候选清单（N 条）──────────┐
  │ [功能 #123] 账号密码登录 —— 描述…         │
  │   （所属功能：…；所属模块：…；入口类：否） │
  │ [功能 #456] 短信验证码登录 —— 描述…      │
  │   …                                        │
  └──────────────────────────────────────────┘
```

**关键交互**：
- 候选清单**默认折叠**（80 条全展开会把抽屉撑爆）→ 显示「模型这一轮看到的候选清单（80 条）· 展开」；
- 展开后**命中的那条高亮**（`matched_target_id` 命中 → 高亮背景）——这是用户的核心问题：
  「**模型是从这 80 条里挑了这一条**」；
- 每条显示**模型当时看到的信息**（名称 / 描述 / 所属功能 / 所属模块 / 入口类 / 运维侧词）；
- **存量批次**（没有清单存档）→ 显示「本批无候选清单存档」**空态**，**不报错**；
- **原文为空**（存量行 `context_text IS NULL`）→ 显示「无上下文（该批次之前的结果）」**空态**（AC-444）。

> **⚠️ 命中行高亮用哪个字段（评审修订 P0-1 / P0-2）**：
> **只用 `hit_line_index`**（= 命中行在 **`raw_context` 块内**的 1-based 行号）。
> **不要用 `context_lines.start` / `.end`**——那是**原文**的窗口范围，
> 与 `raw_context`（重组过的文本：表头挪到最前 + 可能被长度截断）**不是同一坐标系**。
>
> | 字段 | 坐标系 | 前端用途 |
> |---|---|---|
> | `context_lines.start` / `.end` | **原文**窗口范围 | 「这段在原章节的哪几行」（展示用） |
> | `hit_line_index` | **`raw_context` 块内**行号 | **高亮用这个** |
>
> `hit_line_index` 为 `0`（命中行被长度截断，定位不到）→ **不高亮**。
> **实施期修正（T261 实跑后）**：落库侧定位不到时落 **`NULL`**（不是 `0`）→
> 前端判定 **`null` 或越界 → 不高亮**。
>
> **实施落点补充（T263 实跑后）**：
> ① **③段「需求侧原文」块的空态**：`raw_context` 为空（存量行）→ 「无上下文（该批次之前的结果）」；
> ② **候选清单空态**：无清单存档 → 「本批无候选清单存档」——
>    **断言必须逐字相等**（`to_have_text`）：`to_contain_text` 挡不住「文案后面多几个字」
>    （变异测试实测 → **假绿**）。

### 6.4 抽屉④段「传导链路」加逐跳置信度

```
④ 传导链路
  [起点 0.85] 2.1 账号密码登录 → [第 1 跳 0.62] 2 登录模块
  ↑ 每个 Tag 后挂置信度；低于阈值的跳**标红**
```

> **阈值从后端下发**（前端**不硬编码**）。
>
> ⚠️ **阈值有两套，别混**（代码事实）：
> - **闸②（路径置信度下限）**=[`incremental.diffusion.min_path_confidence`](file:///d:/aitest_copilot/app/incremental/diffusion_config.py#L52)，
>   **下游默认值是 `None`（不设阈值）**、**上游固定 0.50**（`UPSTREAM_MIN_CONFIDENCE`）；
> - **行级置信度警告阈值**=[`matcher.LOW_CONFIDENCE_THRESHOLD = 0.70`](file:///d:/aitest_copilot/app/incremental/matcher.py#L67)。
>
> → **✅ D3b 已拍板**：用**闸② 实际生效的那套**（下游=配置值或 None → 不标红；上游=0.50），
> **由后端随详情响应下发**（前端**不硬编码 0.5**——否则配了别的值前端就漂了）。
>
> **⚠️ 两条阈值在 UI 上不要混淆**（D3b 落地要点）：
> - **`low_confidence_threshold`（0.70）** = **行级**置信度 → 主表【置信度】列的「⚠ 待人工确认」Tag；
> - **逐跳标红阈值（0.50 / 配置值）** = **路径**置信度 → 抽屉④段某跳的置信度标红。
>
> 二者**不是一个数**、**管两件不同的事**——前端两个变量名要分开（不要都叫 `threshold`）。
>
> **「下游=None → 不标红」的落地**：后端下发 `path_confidence_threshold: float | None`
> ——`None` 时前端**一律不标红**（不是标红全部）。
>
> **实施落点补充（T264 实跑后）**：
> ① **标红判据是「严格小于」**——与引擎侧闸② 的 `>=` 过滤口径一致
>    （恰好等于阈值的路径**会被保留** → 不该标红）；
> ② **逐跳明细与链逐位对应**（AC-442）：章节 id 对不上就**不给数值**，不猜；
> ③ **前端零硬编码阈值**（R17）：行级阈值未下发时**一律不标红**
>    （不拿「猜的阈值」判用户的结论）——兜底常量已清掉。

### 6.5 主表行操作加【撤销】

**今天**（[MatchEntityTable.tsx:329](file:///d:/aitest_copilot/web/src/pages/MatchEntityTable.tsx#L329)）操作列只有一个【详情】按钮。

**15.6 之后**：

| 行类别 | 操作列 | 说明 |
|---|---|---|
| `changed` | 【详情】【撤销】 | 撤销 = 「我不同意这个变更」 |
| `affected` | 【详情】【撤销】 | 撤销 = 「我不同意这个受影响」（**这正是 14-L1 的原名**） |
| `new` | 【详情】 | 新增类走 Tab ② 草稿队列，**不在主表**，主表不出现 new 行 |

- 【撤销】是**二次确认**弹窗（要填「撤销原因」→ 默认 `misjudged`）；
- 撤销成功后**该行从主表消失**（`status='archived'`）→ **前端要提示「已撤销 1 条」**；
- 撤销**不可撤销**（标签行 `cleared` 是终态）——但**可以重新分析**。

> **（✅ D4 / D5 / D6 已拍板）** 撤销粒度 = **单个实体行**（不做整批，整批已有「结清」）；
> 清除原因固定用 `misjudged`；撤销后 **`category` 逐字不变**（结果行是「模型当时判成什么」的历史事实），
> 只把行 `status` 置 `archived` + 标签置 `cleared`。

> **⚠️ 与【应用变更】的位置与文案必须分离**（红线）：
> 【撤销】在**每一行**（行级操作），【应用变更】在**表格下方**（批量）。
> 两个按钮**不得同名、不得同位置**——用户点错一个的代价完全不同
> （【撤销】会**立刻清除标签**，不可回退）。

### 6.6 「已评审」前端展示（14-L4）

**今天**：`listAppliedLabels` 在 [api/index.ts:1731](file:///d:/aitest_copilot/web/src/api/index.ts#L1731) **已定义但零调用**——
后端数据齐了，前端**一个字节都没接**。

**15.6 之后**：

| 位置 | 展示 | 数据源 |
|---|---|---|
| 主表顶部提示条 | 「本轮已评审 **N** 条 / 共 **M** 条」+ 进度 | `GET .../applied-labels` 的 `labels.length` 与 `status` |
| 行级 | 已固化的行标一个【已固化】Tag | `labels` 里的 `target_id` 与行匹配 |
| 二次确认弹窗 | 「其中 **N** 条已固化，**跳过已固化**的条目」 | 同上 |

> **「统计条必须与主表同源」**（15.5 T250 踩过的坑：两条统计条并排自相矛盾）——
> 已评审提示条**只在批次视图显示**（累加视图跨批次，「已评审」没有单一归属）。
> **（✅ D8 已拍板：主表顶部提示条 + 行级 Tag；累加视图不显示）**

> **「已固化」的判定口径**：`applied-labels` 的 `labels[].status == 'active'`（**不是** `revoked` 标志）。
> **撤销后该条的 `status` 变 `cleared`** → 【已固化】Tag **消失**（它已经不生效了），
> 但**行仍在列表里**（历史不丢，AC-436）。

### 6.7 F-1：AI 推导所属模块（Tab ②）

**今天**（[MatchNewDraftPanel.tsx:181](file:///d:/aitest_copilot/web/src/pages/MatchNewDraftPanel.tsx#L181)）：
「所属模块」下拉的候选项有**三条来源**——基线已有模块 / 模型给的 `parent_module_name`（标「将新建」）/ 用户刚敲的。

> **关键事实**：模型**已经**在给 `target_module_name`（15 期 T246 的 `MatchOutcome.target_module_name`，
> 见 [matcher.py:403](file:///d:/aitest_copilot/app/incremental/matcher.py#L403)），
> 草稿表也**已经有** `parent_module_name` 列（迁移 0038）。
> **F-1 的「AI 推导」其实只差两步**：
> ① 模型**在语义补全的那一次调用里顺带返回** `module_name`（同一次调用，**不增加调用次数**）；
> ② 草稿行记 `module_name_source='ai_suggested'`，前端标「AI 推导」灰字，采纳时**确认锁定**。
>
> **（✅ D9 / D10 已拍板 · 评审修订 P2-6）**：`module_name_source` **三态**
> （`ai_suggested` / `confirmed` / `null`）**不加 CHECK 约束**（D9）；
> 采纳前**强制用户确认一次**，采纳成功后记 `confirmed`（D10）。
>
> **⚠️ 评审修订说明（P2-6）**：原稿的**四态**与「`PATCH` 拒绝再改」**已删**——
> ① 草稿行**没有模块名编辑能力**（`update_draft` 不处理 `parent_module_name`）；
> ② 模块名是「**采纳时的一次性选择**」→ 采纳时**无法区分**「选的」还是「输入的」，
> 所以 `user_typed` 态**没有落点**；
> ③ 采纳后草稿 `status='adopted'` → `_ensure_pending` 拦住任何后续修改，
> **「`PATCH` 拒绝改」是防一个不存在的漏洞**。
>
> **（✅ D15 已拍板 · 2026-12-20）人工调整——采纳弹窗内可改三个字段**：
> | 字段 | AI 推导出处 | 「细节可能不对」的具体表现 |
> |---|---|---|
> | `parent_module_name` | **语义补全**（F-1） | 模型判错了归属模块 |
> | `name` | **实体抽取** | 措辞不对（接口路径 / 生僻命名） |
> | `description` | **语义补全** | 业务用途说错了 |
>
> **弹窗里的默认值 = 草稿行当前的 `name` / `description` / `parent_module_name`**；
> 用户**没改的字段传 `None`** → 后端**不覆盖**（保持草稿行的值）。
>
> **为什么不在行内编辑做**：
> ① 采纳**是唯一必然发生的一步**——在行内改，用户可能改了却不采纳（白改）；
> ② 「所属模块」的**行内下拉只改前端 state**（`parents[draft.id]`），**刷新就没、也不落库**——改成「弹窗内改 + 采纳时生效」才能真正落库；
> ③ **不碰 `update_draft`**（N11 / R24）——`adopt_draft` **加覆盖参数**即可。

### 6.8 G-2：Prompt 进模板表 → **前端零改动**

**今天**：Prompt 是 [match_semantic.py:122](file:///d:/aitest_copilot/app/incremental/match_semantic.py#L122) 的模块常量 → 改文案要发版。

**15.6 之后**：
- 模板进 `prompt_templates`（`name='增量分析·语义补全·防呆'`）；
- **管理员在系统设置页就能改**（既有模板管理页，**零新增 UI**）；
- `match_semantic.py` 从 DB 读（**延续 T255 的模式**，不是新发明）；
- **改文案不用发版**。

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单（**3 条，必须显式说明**）

| # | 文件 / 用例 | 现状 | 本期改成什么 | 为什么必须改 |
|---|---|---|---|---|
| 1 | [test_match_noise_and_context.py:416](file:///d:/aitest_copilot/tests/incremental/test_match_noise_and_context.py#L416) `test_ac_424_changed_row_context_text_is_null` | 断言 `changed` 行的 `context_text` **为 `NULL`** | 改成断言 `changed` 行的 `context_text` **非空**（且 `ai_status == 'skipped'`） | **D2 拍板的结果就是「放宽到所有类别」**——不改这条断言它必红。**这是语义变更，不是「为了让测试变绿」**（旧的 P2-7 裁决已被 D2 显式推翻） |
| 2 | [test_match_noise_and_context.py:441](file:///d:/aitest_copilot/tests/incremental/test_match_noise_and_context.py#L441) `test_ac_424_detail_endpoint_returns_context_fields` | 断言详情端点 `raw_context` 非空 + `ai_description == ""` + `ai_status == "skipped"` | **零改动**（该用例跑的是 `new` 行 / 或断言仍成立）→ 实际**确认零改动** | 它的断言在 D2 之后**仍然成立**（`raw_context` 非空 + AI 两段空）→ **不需要改** |
| 3 | ① [test_new_drafts_migration.py:115](file:///d:/aitest_copilot/tests/baselines/test_new_drafts_migration.py#L115) `test_ac_301_table_has_exactly_26_columns`（原 `..._25_columns`）<br>② [test_match_prompt_alignment.py:334](file:///d:/aitest_copilot/tests/incremental/test_match_prompt_alignment.py#L334) | ① 断言 `baseline_new_drafts` **恰好 25 列**<br>② 硬编码 `assert current == "0040"` | ① 列数断言 **25 → 26**（加 `module_name_source`，用例改名）<br>② 改成**「不低于」** `assert int(current) >= 40`（该文件 line 184 本来就已用 `assert_migration_at_least`） | **0041 迁移的必然连带**，不改必红：① 该用例 docstring 明写「将来给它加列，这条断言转红正是想要的效果」；② 库 head 从 0040 前移到 0041 后硬编码比较必红。**两条都是对迁移事实的断言更新，不是为了让测试变绿**（§6.2 偏差 #5） |
| 4 | **T268.1（F-1）**：既有 `test_match_evidence.py` 的 **AC-454 防漂移钉子**（3 条）<br>① `test_ac_454_template_seeded_version_1_and_verbatim_prompt`<br>② `test_ac_454_migration_constant_copy_matches_module_constant`<br>③ `test_ac_455_downgrade_drops_evidence_keeps_business_rows` | 断言「模板正文 / 迁移副本 / 模块常量**三者逐字一致**」（`== MATCH_SEMANTIC_SYSTEM_PROMPT`） | **T268.1 不改这三条用例**（**零改动**）→ 它们**当场转红**（模块常量加了 `module_name`，与迁移 `0041` 的逐字副本不再一致）<br>**由 T269 修**（把「加 `module_name` 后的正文」升版迁进 `prompt_templates`） | **不是「为了让测试变绿」的改断言，是 T269 的必然连带**：这三条钉的正是「**模板正文不许与代码漂移**」——T268 改了正文契约，T269 就必须把新正文**迁进表**，否则模板表里的正文是**旧的**（模型会按旧契约输出、没有 `module_name`）。**这正是 `T268 → T269` 顺序不可颠倒的实证**（tasks §6.2 偏差 #14） |
| 5 | **T268.1（F-1）**：[test_impact_api.py:496](file:///d:/aitest_copilot/tests/incremental/test_impact_api.py#L496) `test_new_drafts_list_pagination` | 断言草稿列表返回的**字段集** `set(item) == {...}`（**全等**，不是 `⊇`） | 加了 `module_name_source` → **多一个字段** → 转红<br>**由 T268.2 修**（3 处 payload 装配点补齐后，字段集自然一致）<br>**T268.2 实施时改法**：字段集里**加一行** `"module_name_source"`（**只加字段名，不改断言结构**） | **新增字段的必然连带**（不是「为了让测试变绿」）：`module_name_source` 要被前端读到，**3 处装配点必须都透出**（`new_drafts.py` 的列表 / `impact_router.py` 的 PATCH / SKIP）——漏一处 → 那个口径读不到这个字段。**该用例的「全等」断言恰恰是防漏装配的钉子**（若是 `⊇` 就抓不到了）。**T268.2 实测**：改完后 **24 passed**（该文件） |

| 6 | **T268.3.1（D15）**：既有采纳用例（`tests/baselines/test_new_drafts_adopt.py` **整文件** + `tests/incremental/test_impact_api.py` 的采纳段） | 断言采纳后实体名 / 描述 = **草稿行的值**、重名抛 `NewDraftDuplicate`、六列溯源、标签落点 | **零改动**（**不传覆盖参数 → 行为逐字不变**）→ 实测**确认零改动** | **覆盖参数默认 `None` = 不覆盖**（plan §2.7.2 的覆盖语义表）→ 既有调用**不传这两个字段** → 实体名 / 描述**仍是草稿行的值**。**这是 D15「既有调用零改动」的核心约束**，必须由既有用例**原样**跑绿来证明 |
| 7 | **T268.3.2（D15）**：3 条既有 e2e 的**采纳段**<br>① [test_match_analysis_ui.py:736](file:///d:/aitest_copilot/tests/e2e/test_match_analysis_ui.py#L736) `test_match_analysis_t241_tabs_drafts_adopt_ui`<br>② [test_match_solidify_ui.py:352](file:///d:/aitest_copilot/tests/e2e/test_match_solidify_ui.py#L352) `test_match_solidify_adopt_new_entity_ui`<br>③ [test_incremental_legacy_migrated_ui.py:640](file:///d:/aitest_copilot/tests/e2e/test_incremental_legacy_migrated_ui.py#L640) `test_ac_319_edit_then_adopt_draft_ui` | 点【采纳并写入基线】→ **直接采纳** → 断言「已采纳并写入基线 1 条」 | **加两步**：① 点按钮后**等采纳弹窗出现**（`match-draft-adopt-modal`）→ ② 点【确认采纳】（`match-draft-adopt-confirm`）→ **再断言原消息**。**既有断言的语义零改动**（仍断言「已采纳并写入基线 1 条」+ 草稿 adopted + 实体 `source_method='incremental_new'`） | **D15 的必然连带**：采纳**强制确认弹窗**是 D15 拍板的（D10 沿用）——点按钮**先开弹窗**（不直接采纳）→ 既有用例点完按钮等的那条消息**还没发生**（弹窗还开着）→ **必红**。**这不是「为了让测试变绿」的改断言**，是**行为真的变了**（采纳从「一步」变成「两步」）。**验证约定 §4.4.1.1** 要求「改 UI 时必须 grep e2e 里对该元素的断言」——本次正是靠 grep `match-adopt-btn` 找到这 3 条 |
| 8 | **T269（G-2）**：[test_match_evidence.py:132](file:///d:/aitest_copilot/tests/incremental/test_match_evidence.py#L132) `test_ac_454_template_seeded_version_1_and_verbatim_prompt` / [test_match_evidence.py:146](file:///d:/aitest_copilot/tests/incremental/test_match_evidence.py#L146) `test_ac_454_migration_constant_copy_matches_module_constant` / [test_match_evidence.py:270](file:///d:/aitest_copilot/tests/incremental/test_match_evidence.py#L270) `test_ac_455_downgrade_drops_evidence_keeps_business_rows` | 断言「模板正文 / 迁移副本 / 模块常量**三者逐字一致**」 | **T269 不改这三条用例**（**零改动**）→ **当场转绿**（本 Task 把迁移 `0041` 的逐字副本**升成含 `module_name` 的新版**，与模块常量一致）<br>**T269 实施期改的是「数据」不是「断言」**：迁移 `0041` 里那份**逐字副本**（**旧正文，缺 `module_name`**）→ 升成新版；**断言逐字未动** | **这 3 条红不是「为了让测试变绿」而改断言**——是**把 0041 的数据补对**：T268.1 改了模块常量（输出契约加 `module_name`），**迁表迁的正是这份正文**（tasks §3 依赖图：`T268 → T269` 顺序不可颠倒）。**断言钉的正是「模板正文不许与代码漂移」**——漂移是**真的**（库里那份是旧正文），**该修的是数据，不是钉子** |
| 9 | **T270（14-L3）**：`tests/e2e/test_incremental_legacy_migrated_ui.py` 的 `test_ac_363_export_csv_contains_only_current_rows_ui` | 断言「导出 CSV **只含当前主表的行**」（**1 行数据**——旧用例只造 1 条） | **零改动**（**逐字未动**）→ 实测**确认零改动** | **两条 AC 是不同的事**：AC-363 验「导出的是**当前主表**」（不含别的批次 / 不含草稿），**AC-449 验「导出的是**全量**，不受分页影响**」——**前者只造 1 条 → 分页根本没触发**（14-L3 登记的坑）。**T270 新建独立文件**（`test_match_csv_paging_ui.py`）**造 11 条**把分页**真触发** → **两个文件互不干扰** |
> **除上面第 1、3、4、5、6、7、8、9 条外，本期对既有测试文件的改动为零**（`git diff tests/` 只应出现 #1 + #3 的两处 + 新建文件）。
> **第 1、3 条改动前必须在本任务的汇报里说明**（`验证约定` §2 第 6 条）。
> **第 4、5 条是「转红 → 由后续 Task 修」，不是「改断言」**（T268.1 实测：后端全量 2860 passed / 4 failed，**4 条红全部是这两条**；**T268.2 已修掉 #5**，剩 #4 由 T269 修）。

### 7.2 逐条核对：既有断言是否受影响

| # | 既有断言 | 受影响？ | 为什么不破 |
|---|---|---|---|
| 1 | `test_ac_424_new_row_writes_context_envelope`（信封 5 个字段） | ❌ 不受影响 | D2 只**放宽写入范围**，`new` 行的信封**形状不变**（5 个字段逐字相同） |
| 2 | `test_ac_424_table_row_context_starts_with_header` | ❌ 不受影响 | `【表头】` 前缀逻辑在 `build_context`，**未动** |
| 3 | `test_ac_424_detail_endpoint_tolerates_broken_envelope`（坏信封不 500） | ❌ 不受影响 | 读侧容错逻辑 `_match_context_fields` **未动**（只是多几类行会带值） |
| 4 | `test_semantic_prefix_parity_with_mock`（前缀逐字一致） | ❌ 不受影响 | `MATCH_SEMANTIC_PREFIX` **逐字不动**；模板正文首行保留前缀 → Mock 分流仍生效 |
| 5 | `test_mock_semantic_branch_returns_array` | ❌ 不受影响 | `mock.py` **零改动** |
| 6 | `test_complete_descriptions_*`（10 条纯函数用例） | ❌ 不受影响 | `complete_descriptions` 的**签名**只把 `system_prompt` 的默认值从常量改成 `None`；**直接传参的用法不受影响** |
| 7 | `test_ac_426_new_row_gets_generated_description` | ⚠️ **需确认** | `complete_descriptions` 现在**默认从 DB 读**——测试里没建模板 → 走**降级路径**（回落模块常量）→ 断言仍成立。**T269 必须实跑确认仍绿；若红，修降级路径，不改用例** |
| 8 | 契约脚本 `EXPECTED_ENDPOINTS = 19` / `EXPECTED_PAIRS = 31` | ✅ **必须改** | 新增 1 端点 + **5** 字段 → 改成 **20 / 32**（§5.5；**分两个 Task 改**：T262 改字段组、**T266** 改端点数） |
| 9 | e2e `test_ac_363_export_csv_contains_only_current_rows_ui`（表头逐字 + 1 行） | ❌ 不受影响 | **CSV 表头零改动**（`downloadMatchCsv` 未动）；14-L3 是**新增**一条用例，不改旧的 |
| 10 | e2e `test_match_draft_detail_ui.py` 的 4 条 | ❌ 不受影响 | 抽屉**新增**段落，**既有段落的 testid 不改** |
| 11 | e2e `test_match_batch_view_ui.py` / `test_match_aggregate_view_ui.py` | ⚠️ **需确认** | 主表**操作列宽度**从 90px 变宽（加【撤销】）→ 可能触发「表头折行 / 行高失控」。**T266 必须看截图核对行高 ≤ 40px** |
| 12 | `incremental_match_results` 的唯一键 `(analysis_id, entity_type, entity_name, status)` | ⚠️ **存量缺陷，本期修复（T265.1）** | 4 列键只允许「同实体 1 条 active + 1 条 archived」→ **撤销那条 archived 的行 / 第三次重跑** 必撞 1062（撤销直接 500）。已**加 `id` 列**成 5 列键 `(analysis_id, entity_type, entity_name, status, id)`，见 tasks.md §6.2 偏差 #1 |
| 13 | `clear_previous` 的「靠映射 JOIN 找标签」 | ❌ 不受影响 | 撤销**保留**映射行（选项 i）→ `clear_previous` 的行为与今天一致 |
| 14 | `aggregate` 的「只收 `status='active'` 的行」 | ✅ **行为符合预期** | 撤销后行 `archived` → **自动退出累加视图**（D7 的实现就是这样，不需要额外改动） |
| 15 | **`test_complete_descriptions_*`（10 条纯函数用例）· T268.1 实测** | ✅ **确认零改动仍绿** | `complete_descriptions` 现在是 `complete_details` 的**薄包装**（只回 `description`）→ **返回形状不变**（`{index: 描述}`）。**T268.1 实跑 27 passed**。**「既有 10 条用例零改动」是 T268 的核心约束之一**（plan §2.7 的「替代方案」）——若改成直接返回 `dict[int, dict]`，这 10 条**全红**（实测：变异⑤ → 9 条红） |
| 16 | **AC-454 防漂移钉子**（3 条）· T268.1 实测 | ⚠️ **当场转红 → 由 T269 修** | 模块常量加了 `module_name` → 与迁移 `0041` 的逐字副本不再一致。**T268.1 零改动这三条用例**（不改断言）→ **T269 修**（把新正文升版迁进 `prompt_templates`）。**这是 `T268 → T269` 顺序不可颠倒的实证**（tasks §6.2 偏差 #14） |
| 17 | `test_new_drafts_list_pagination` 的**字段集全等断言** · T268.1 实测 | ⚠️ **当场转红 → 已由 T268.2 修** | `module_name_source` 是**新增字段** → 3 处 payload 装配点必须都补齐。**该用例的「全等」断言正是防漏装配的钉子**（若写成 `⊇` 就抓不到了）。**T268.2 实测**：24 passed ✅ |
| 18 | **3 处 payload 装配点的「透出真值」** · T268.2 实测 | ✅ **新增 2 条用例** | **字段集断言只验「键在不在」**——装配点写成 `module_name_source=None` 也能过，**值没透出**前端照样读不到 → 必须**逐条断言真值**（列表 / PATCH / SKIP 三条路径各断言一次）。**变异测试 A/B/C 各改一处装配点 → 3 条都被抓到** ✅ |
| 19 | **既有采纳用例**（`test_new_drafts_adopt.py` 整文件 + `test_impact_api.py` 采纳段）· T268.3.1 实测 | ✅ **零改动仍绿** | `adopt_draft` 只**加覆盖参数**（默认 `None` = 不覆盖）→ 既有调用**不传** → 实体名 / 描述 / 重名判定 / 六列溯源 / 标签落点**全部逐字不变**。**实测 260 passed**（`tests/baselines/` 全量 + `test_impact_api.py`）——**既有用例零改动仍绿是「覆盖参数不改变既有行为」的唯一证据** |
| 20 | **草稿行的 `name` / `description`** · T268.3.1 实测 | ✅ **不改** | 覆盖**不走 `update_draft`**（R24 / N11 / Z16 只锁它）→ **草稿行保留 AI 推导的原值**；**差异记在审计 `after_data`**（新增 `draft_name` + `entity_name` 两个键）→ 「AI 推的 vs 人改的」**两件事分开留痕** |
| 22 | **审计的「模块名 A → B」** · T268.3.2 实测 | ✅ **已补上** | T268.3.1 的审计只记了 `draft_name` → `entity_name`（**实体名**的差异）——**没记模块名的差异** → 用户在采纳弹窗里改了归属模块时**审计里看不出来**。**T268.3.2 补**：`draft_module_name`（草稿行的 `parent_module_name`，= 模型当时推的）+ `parent_module_name`（实际落库的）两个键。**两个值都记**（不只记新的）——「AI 推的 vs 人改的」分开留痕 |
| 24 | **AC-454 防漂移钉子**（3 条）· T269 实测 | ✅ **当场转绿** | T268.1 改了模块常量 → 与迁移 `0041` 的逐字副本不再一致 → **这 3 条红着**。**T269 把 `0041` 的逐字副本升成新版**（数据侧）→ **断言逐字未动** → **当场转绿**（`test_match_evidence.py` **29 passed**）。**同时四个库的模板正文都同步成新版**（`0041` 已跑过 → 改迁移文件**不会**自动改库） |
| 26 | **CSV 表头** · T270 实测 | ✅ **零改动** | T270 的导出断言用的是**与既有 AC-363 用例同一份 9 列表头清单**（`实体名称` / `实体类型` / `类别` / `影响等级` / `置信度` / `匹配到的基线` / `判定理由` / `所属章节` / `护栏留痕`）→ **CSV 表头零改动**这条被**两个用例同时钉住** |
| 25 | **`test_ac_426_*`（语义补全落库）** · T269 实测 | ✅ **零改动仍绿** | `complete_descriptions` 的 `system_prompt` 默认从常量改成 `None` → **纯函数用例走降级路径**（回落模块常量）→ 断言仍成立。**实测 41 passed**（`test_match_semantic.py` + `test_match_semantic_template.py`）——**「纯函数的签名不因连库而改」是这轮的核心约束**（取库放在 `service.py`） |
| 23 | **`to_have_count(0)` 的断言** · T268.3.2 实测 | ⚠️ **假绿陷阱** | Playwright 的 `to_have_count(0)` 在**计数当下就是 0 时立即通过**——**它不等消息出现** → 用来断言「没有弹出『已采纳』消息」时**恒真**。**正确写法**：断言**真正能区分两种行为的可观测差异**（本例是「**行内校验错误可见**」= 前端拦住了 = 没发请求） |
| 21 | **重名检查的查重键** · T268.3.1 实测 | ⚠️ **必须是「覆盖后的名字」** | 原实现查 `draft.name` → **改名后与既有功能重名会被漏检** → 建出**两个同名功能**。**变异实测**：查重改回 `draft.name` → 重名用例红（**失败形态是裸的 DB 1062**，不是友好的 `NewDraftDuplicate`） |

### 7.3 AC 清单（AC-433 ~ AC-458）

#### 7.3.1 撤销受影响（14-L1）

| AC | 内容 |
|---|---|
| **AC-433** | 给定一条 `affected` 结果行且它有生效的 `incremental_labels` 映射，当调用撤销端点，则该 `baseline_labels` 行 `status='cleared'`、`clear_reason='misjudged'`、**映射行仍在**、该结果行 `status='archived'`、**`category` 不变** |
| **AC-434** | 给定同一条行，当再次调用撤销端点，则返回 **409 `LABEL_ALREADY_CLEARED`**（**幂等**：不是 200，也不是 500） |
| **AC-435** | 给定访客 / 非成员 / 归档项目 / 不属于本分析的结果行，则分别返回 403 / 403 / 409 / 404（**校验顺序逐条钉住**；**普通成员可以撤销**——与【应用变更】口径一致）；**给定一条 `category='new'` 的结果行**（新增类不在主表），则返回 **404** 且文案说明「该行是新增类（new），不在主表，无可撤销的『受影响』映射」（**评审修订 P1-5 的类别前置校验**；错误码仍复用 `INCREMENTAL_ANALYSIS_NOT_FOUND`，**不新增**，N2） |
| **AC-436** | 给定撤销成功后，当查 `GET .../applied-labels`，则该条 `status='cleared'` 且**仍出现在列表里**（历史不丢） |
| **AC-437** | 给定撤销成功后，当刷新主表，则该行**消失**（`archived` 退出主表）；当查累加视图，则该行**不再参与去重**（D7） |
| **AC-438** | 给定撤销操作，则审计表新增一条 `action='incremental.match.revoke'` 的记录，`before_data` 含模型原判、`after_data` 含 `cleared` / `archived` |
| **AC-457** | 给定撤销成功，则**标签 `cleared` 与结果行 `archived` 在同一个事务里提交**（**同事务断言**）：撤销请求返回后**两个状态同时可见**——不存在「标签清了但行还 active」的中间态（plan §2.1.3 的步骤顺序：**先归档 → 再 `clear_label`**，靠 `clear_label` 内部的 `session.commit()` 一起提交） |

#### 7.3.2 证据落库（15-L1 / 15-L2）

| AC | 内容 |
|---|---|
| **AC-439** | 给定一轮匹配完成，当查 `incremental_match_candidates`，则**恰好 1 行**，`candidate_count` = 本轮候选数，`payload` 是**模型实际看到的候选清单**（含名称 / 描述 / 所属功能 / 所属模块 / 入口类 / 运维侧词） |
| **AC-440** | 给定一条 `changed` 结果行，当查 `GET .../match-results/{id}`，则 `raw_context` **非空**（±3 行原文）、`context_lines` **有起止行**（**评审修订 P0-1：此前根本没返回——本期必须补上**）、`hit_line_index` 指向**`raw_context` 块内**的命中行（**不是原文行号**；普通行与**表格行**各一条用例——表格行表头被挪到最前，偏移不同） |
| **AC-441** | 给定一条 `affected` 结果行，当查 `GET .../match-results/{id}`，则 `raw_context` **非空**（与 `changed` 同口径） |
| **AC-442** | 给定一条结果行有 `graph_path`（长度 N），当查详情，则 `hop_confidence` **长度也是 N** 且 `hop_confidence[i].chapter_id == graph_path[i]`（**一一对应**）；**引擎层**：末位元素 `hop_confidence[-1].confidence == WalkPath.path_confidence`（**评审修订 P0-3：逐跳值由 `WalkPath.hop_confidences` 提供，末位恰等于既有连乘值**） |
| **AC-443** | 给定一条结果行**没有**扩散（`graph_path` 为 NULL），当查详情，则 `hop_confidence` 为 NULL（**不是空数组**）——前端据此显示「没有经过图扩散」 |
| **AC-444** | 给定 15.5 之前的历史结果行（`context_text IS NULL`），当打开抽屉，则显示「无上下文（该批次之前的结果）」**且不报错** |
| **AC-445** | 给定前端打开抽屉③段，则候选清单**默认折叠**并显示条数；展开后**匹配到的那条被高亮** |
| **AC-446** | 给定前端打开抽屉④段，则每个跳的 Tag 后显示**该跳置信度**（后端下发阈值，低于阈值标红） |

#### 7.3.3 「已评审」展示（14-L4）

| AC | 内容 |
|---|---|
| **AC-447** | 给定本轮已固化 N 条，当打开主表，则顶部提示条显示「本轮已评审 **N** 条」，且**数字与 `applied-labels` 返回的条数一致** |
| **AC-448** | 给定已固化的行，则该行显示【已固化】Tag；累加视图下**不显示**该提示条（跨批次无单一归属） |

#### 7.3.4 CSV 跨页（14-L3）

| AC | 内容 |
|---|---|
| **AC-449** | 给定主表有 **11 条**实体（超过 `page_size=10`），当点【导出 CSV】，则 CSV 含 **11 行数据**（表头 + 11）——**证明「导出不受分页影响」**（今天的用例只造 1 条，分页根本没触发） |

#### 7.3.5 F-1 + G-2

| AC | 内容 |
|---|---|
| **AC-450** | 给定语义补全的模型输出包含 `module_name`，则草稿行的 `parent_module_name` 被预填、`module_name_source='ai_suggested'`，前端显示「AI 推导」灰字 |
| **AC-451** | 给定一条 `module_name_source='ai_suggested'` 的草稿，当用户**采纳**它，则 `module_name_source` 变 `'confirmed'`（**评审修订 P2-6**：三件套原稿里的「`PATCH` 拒绝改已确认的模块名」这条**已删**——`PATCH` 本来就改不了模块名，**不需要新增拒绝逻辑**） |
| **AC-452** | 给定用户**采纳时**选了 / 输入了模块名（不论来自 AI 推导还是用户自己填），则该草稿的 `module_name_source` 最终为 **`'confirmed'`**（**评审修订 P2-6：状态机简化为三态**，`user_typed` 态已删——**采纳时无法区分「选的」还是「输入的」**，且草稿行本就**没有模块名编辑能力**，采纳后草稿 `status='adopted'` → `_ensure_pending` 拦住任何后续修改） |
| **AC-453** | 给定 `prompt_templates` 里有「增量分析·语义补全·防呆」且管理员改了 `system_prompt`，当跑匹配，则**补全用的就是改后的 Prompt**（**不发版**） |
| **AC-454** | 给定执行迁移 `0041`，当 `upgrade` 完成，则模板 `version_no=1` 且 `system_prompt` 与 15.5 期的模块常量**逐字一致**（**内容零漂移**）；`downgrade` 后模板行消失（**实施口径：`status='disabled'` 停用、不物理删行**——与 `0037` 同款，读侧只取 `active` 等价于消失，见 tasks §6.2 偏差 #7）、三组列消失（**但草稿行与结果行仍在**） |

#### 7.3.6 迁移 0041

| AC | 内容 |
|---|---|
| **AC-455** | 给定执行 `0041` 的 `downgrade`，则三组列与新表**全部消失**，且**草稿行、结果行、批次行一个不少**（只丢证据，不丢业务数据） |
| **AC-456** | 给定 `check_migration.py --table incremental_match_candidates` / `--column incremental_match_results.hop_confidence` / `--column baseline_new_drafts.module_name_source`，则**零漂移** |
| **AC-458** | **（D15 · 2026-12-20 新增）**给定采纳弹窗打开，当用户改了 `name` / `description` / `parent_module_name` **任一个** → 确认采纳 → **实体是改后的值**（不是草稿行的旧值）+ `module_name_source='confirmed'`；**三个都没改** → **实体仍是草稿行的值**（**不覆盖**）；**改的是模块名** → **同名模块复用 / 不存在则自动新建**（15 期 T246 口径不变） |

---

## 8. 非功能

| 项 | 约束 |
|---|---|
| **存储** | `incremental_match_candidates` 每轮 1 行，`payload` 约 16KB（80 候选 × 200 字）→ 一轮约 16KB，一年 1000 轮 ≈ 16MB（**可接受**） |
| **读取** | 详情接口**同源 join**（一次查结果行 + 一次查清单表），**不是 N+1**（清单按 `analysis_id` 查，只有 1 行） |
| **写路径** | 清单表**只写不删**（分析记录删除时 CASCADE） |
| **性能** | 撤销端点**单条操作**（不批量），与既有 `clear_label` 同量级 |
| **降级** | 清单表查不到（存量批次）→ 抽屉显示「本批无候选清单存档」，**不 500** |
| **降级** | 语义补全模板缺失 / 停用 → **回落模块常量** + 记 warning，**不抛异常**（与 `load_diffusion_config` 同一约定） |
| **幂等** | 撤销重复调用 → 409（**不是** 200 空操作——理由见 AC-434） |
| **权限** | 撤销是**写操作** → **成员可写、访客 403**（复用 [`ensure_match_member_writable`](file:///d:/aitest_copilot/app/incremental/service.py#L3025) 的既有口径——与【应用变更】一致，**不是管理员专属**） |
| **兼容** | `context_text` 放宽写入范围**只影响新批次**；存量行读侧容错（AC-444） |
| **审计** | 撤销独立 action `incremental.match.revoke`，**不与「评审回写」混用** |
| **本地化** | 前端文案**中文**；新增文案不得引入英文占位符（`—` 表示空） |

---

## 9. 依赖与影响

| 依赖 | 说明 |
|---|---|
| **15.5 的 hotfix 口径** | 本期**不改**护栏行为（N6）；但**依赖**「仅提示」这个前提——正是它让「撤销」变成必需 |
| **14 期 L6 载体** | 「已评审」的三件套载体（审计 + `baseline_labels.status` + `incremental_labels`）**已齐**，本期只做前端接线 |
| **15 期 C2 架构** | 「零新建写路径」**继续守**（N1）——新表是**只读证据存档**，不参与基线写入 |
| **T255 的 Prompt 升版模式** | G-2 **延续**它（`version_no` + 拒绝改写人工编辑过的模板），**不是新发明** |
| **T256 的语义补全编排** | F-1 **顺带返回** `module_name`（**同一次调用，不增加调用次数**）——延续 T256.2 的批量设计 |
| **契约脚本** | `EXPECTED_ENDPOINTS` 19 → **20**；`EXPECTED_PAIRS` 31 → **32**（§5.5）——**T258 已把锚点钉在 19 / 31**，本期要重新数 |
| **e2e 清理清单** | 新表 `incremental_match_candidates` **必须加进 `cleanup_e2e_data`**（15 期 L4 教训：漏加 → 孤儿行；`FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效） |
| **迁移 head** | 0040 → **0041**（一条迁移吃三组，见 §4.1） |
| **`clear_label` 的权限口径** | 既有 `clear_label` 内部限**项目管理员**——与「成员可写」冲突 → **拆出权限校验**（plan §2.1.2） |
| **`graph_walk` 的逐跳置信度**（评审修订 P0-3） | 引擎**原本没有**逐跳值 → 本期**加字段**（`WalkPath.hop_confidences`）；**红线 Z6 改为「只允许加字段，不改算法」**，**Z21** 逐行钉住 |

---

## 10. 风险与规避

| 风险 | 表现 | 规避 |
|---|---|---|
| **候选清单把结果表撑爆** | 方案 A（每行一份）→ 8000 条副本 | **D1 选方案 B**（每轮一份） |
| **`context_text` 语义变浑** | 新增类专属的列现在装了变更类数据 | 信封的 AI 两段对 `changed` / `affected` 恒为空；**读侧容错**（解析失败仍整段透出） |
| **撤销留下僵尸映射行** | 映射行指向已 cleared 的标签 | **与既有 `settle_round` / `clear_previous` 口径一致**（标签状态是唯一生效判据）；**不加第四个载体** |
| **撤销把 `category` 改了** | 历史被篡改 | **D6：不改 `category`**，只归档；审计留 `before_data` |
| **`clear_label` 的管理员限制挡住普通成员** | 撤销端点 403，但【应用变更】成员可写 | **plan §2.1.2 拆出权限校验**；`clear_label` 加内部参数 `skip_permission_check`（默认 `False`） |
| **`hit_line_index` 与 `context_lines` 不是同一坐标系**（评审修订 P0-1 / P0-2） | 前端拿 `context_lines.start` 去高亮 → **高亮错行** | **两个字段用途分离**（§6.3 的对照表）：`context_lines` = 原文窗口范围；**`hit_line_index` = 块内行号**，前端**只用后者**；`build_context` **直接返回块内下标**（统一公式，无偏移判断） |
| **`graph_walk` 改动扩散到算法**（评审修订 P0-3） | BFS / 断环 / 连乘语义被动过 → 扩散结果漂 | **只加字段 + 加一行记录**（Z6 / Z21 逐行钉住）；**末位元素 == 既有 `path_confidence`** 的引擎层单测 |
| **主表操作列变宽 → 表头折行 / 行高失控** | 15 期 T239 实测踩过 3 个「e2e 全绿、页面是坏的」 | **T266 前台核对行高 ≤ 40px + 表头单行**（截图） |
| **F-1 的「AI 推导」被当成「已确认」** | 用户以为模块归属已定 | `module_name_source` **两态可见**（`ai_suggested` 灰字 / `confirmed`；评审修订 P2-6 去掉了 `user_typed`）；**采纳时才确认**（D10） |
| **G-2 改 Prompt 后模型行为漂移** | 补全质量变化 | `version_no` 升版 + **内容逐字锚定**（0041 播种的正文 = 15.5 期常量逐字） |
| **0041 合并迁移的中间态** | `module_name_source` 加了但 Prompt 还没进表 | **合并成一条**（D12）——要么全上要么全不上 |
| **「撤销」被误当成「结清」** | 用户以为整批清了 | 两个按钮**位置与文案分离**；撤销**单行**、结清在基线管理页 |
| **本期动的东西太多** | 一期塞 6 项 → 什么都做不好 | **14-L1 独立提交、独立 Review**（沿用 14 期原话「风险大，不顺手做」）；**14-L3 极小可合并** |

---

## 11. 15.5 的文档债（**已在本轮完成，视为已完成项** · D13）

| # | 项 | 状态 |
|---|---|---|
| 1 | PROGRESS §2 第 19 行「T244 旧轨退役进行中」 | ✅ 已改为「已收官（2026-12-13，T244.1 ~ T244.5 + T245 / T246）」 |
| 2 | PROGRESS §3.0 15 期遗留 L3「T244.3 + T244.4 待做」 | ✅ 已划掉 + 改为「已全部收口」 |
| 3 | 15.5 plan.md Z3「`evaluate_entity` 的 diff 必须为空」 | ✅ 已加「⚠️ 15.5 hotfix 破例」标注 + 拆开「三张词表必须为空 / `evaluate_entity` 允许落在护栏 ③」 |
| 4 | 15.5 缺 `收官总结.md` | ✅ **已补**（`specs/15.5-incremental-match-polish/收官总结.md`，8 节，格式照抄 15 期） |

> **这四项是纯文档改动**（2 files changed + 1 个新文件），**与 15.6 的代码交付无耦合**——
> **已在本轮完成**，本期不再重复。**D13：视为已完成项。**

---

## 12. 后续期（16 期）

| # | 项 | 来源 |
|---|---|---|
| 1 | 测试点分析按目标文档聚合 | 15 期登记（15.5 §11） |
| 2 | 跨批次 / 跨文档 / 跨版本聚合 | N4 / N8 |
| 3 | 基线图快照老化 / 失效机制 | 14-L2 / N5 |
| 4 | 「撤销」的反向操作（恢复标签） | N14 —— 本期只做单向撤销 |
