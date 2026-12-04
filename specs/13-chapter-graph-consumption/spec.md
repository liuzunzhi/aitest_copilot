# 13 期 · 变更波及分析（影响面探测）· 规格

> 对齐需求：用户 2026-12-03 拍板的两阶段扫描方案（章节级扩散 + 实体级映射）、
> 评审回写机制、【结清本轮变更】，以及追加的
> 「**AI 推出的基线外新实体 → new 草稿 → 人工调整 → 采纳进基线**」闭环。
> 上游依赖：05 期第二期（`second_pass.py` 图传播一跳）、05 期第三期（`apply.py` 产出段）、
> 12 期（`document_chapter_links`）、12.5 期（`status='approved'` 生效边）、
> 04 期（`baseline_functions.source_method='incremental_new'` 至今**无写入方**）。
> 本文是待 review 的规格，**未写任何业务代码**。评审通过后才拆任务落地。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| 本期做什么 | ① 在**增量分析的结论详情页**新增 Tab【变更波及分析】：从「含变更实体的章节」出发，沿章节关联图谱扩散最多 3 跳，映射出**需要连带回归的基线实体清单**，支持评审回写基线标签 + 【结清本轮变更】<br>② 让「AI 分析出基线库里没有的功能/流程」不再被丢弃：进入**可编辑草稿**，人工修正后**采纳进基线** |
| 业务问题 | 测试人员跑完分析看到「新增/变更/受影响」清单时，想知道的是「这些变动到底会牵连老基线里的哪些功能需要连带回归」——本期直接回答这个问题 |
| 主战场 | **增量分析**（`ProjectIncrementalDrawer` 内新增 Tab）。**文档模块零改动** |
| 核心语义 | `new`/`changed`/`affected`/`unchanged` 是**基线实体**（功能/功能点/流程场景）的标签，**章节本身没有标签**；章节成为种子的条件是「章节内含有带该标签的实体」 |
| 种子来源 | **仅 changed / affected**（查 `incremental_conclusions`）+ **new 草稿的归属章节**（草稿未采纳，没有 `target_id`，只能贡献章节种子）；手动勾选可补充 |
| 传播规则 | 只认 `status='approved'` 的边；`link_type IN ('references','depends_on')`；最多 **3 跳**；**全局 visited** 切断环路 |
| 置信度衰减 | 沿路连乘（`Π edge.confidence`）；边置信度为 `NULL` 时视为 **1.0**；前端 Tag 分档 强≥0.8 / 中0.5~0.8 / 弱<0.5 |
| 实体映射通道 | `incremental_conclusions` **优先**（保留实体原有标签）；`baseline_*.source_chapter_id` **兜底**（标签记为 `unchanged`） |
| 结果落点 | 扩散**实时计算、不持久化**；**仅三处写操作**：评审回写 `baseline_labels`、草稿采纳进基线、结清 |
| 评审回写路径 | **复用产出段链路**（`apply.resolve_revision` + `apply.write_labels`）——不新插标签、不产生游离标签 |
| **new 草稿** | **新建 `baseline_new_drafts` 表**（迁移 `0033`）：第一遍的 `label_type='new'` 与第二遍的 `new_points` **两处都收**；支持**改名 / 改描述 / 改归属章节 / 改标签 / 采纳进基线 / 丢弃** |
| **草稿采纳** | 生成真实基线实体 + 写 `baseline_labels` + **`source_method='incremental_new'`**（正好补上 04 期至今无写入方的空洞） |
| 结清机制 | 归档本轮 `incremental_conclusions`（`status='archived'`，**行不删**）+ 逻辑清除本轮回写的 `baseline_labels`（`clear_reason='requirement_done'`，**行不删**） |
| 后端接口改不改 | **新增 8 个端点**，零既有端点改动 |
| 表结构改不改 | **新建 1 张表**（`baseline_new_drafts`）+ **改 1 张表**（`incremental_conclusions` 加 `status` + 改唯一键）。迁移 `0033` + `0034` |
| 权限 | Guest **403**（新增 `GUEST_NOT_ALLOWED`）；普通成员可看可评审可编辑草稿；**结清限管理员** |
| AC 编号区间 | **AC-301 ~ AC-323**（上一期最大 AC-300） |
| 任务号区间 | **T188 ~ T203**（上一期最大 T187） |
| 迁移号 | **`0033` + `0034`**（当前 head `0032`） |
| 既有测试改动 | **3 类 10 个函数**（唯一键断言 1 + 迁移 head 断言 5 + `new` 改道连带 4），**均需用户显式同意** |

---

## 1. 背景与问题

### 1.1 用户的真实场景（2026-12-03 原话）

> 「测试人员跑完分析后，看到系统给出的『新增 / 变更 / 受影响』清单时，
> 他心里想知道的是：『这些新东西和变动，到底会牵连老基线里的哪些功能需要连带回归？』」

现有增量分析给出的是**逐目标视角**的结论（章节 × 实体），
缺的是**跨章节的波及视角**——改动一个章节，下游引用它的章节也会受影响，
那些章节里的基线实体需要连带回归。这个视角目前**系统里完全没有**。

### 1.2 现状盘点（落到文件:行号）

| # | 事实 | 位置 | 含义 |
|---|---|---|---|
| F1 | 第二遍已有**一跳**图传播 | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L535-L623) | 只做一跳（`for from → for to` 两层），结果进冲突队列 `possible_impact`，**不直接改标签** |
| F2 | 传播边过滤口径已收口 | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L177-L189) | `version_id` + `link_type IN ('references','depends_on')` + `to_chapter_id IS NOT NULL` + `status='approved'` |
| F3 | 强标签常量已存在 | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L54) `_STRONG_LABELS = ("changed","affected")` | **正好就是本期的种子条件** |
| F4 | 边的 `confidence` 可空 | [chapter_link.py](file:///d:/aitest_copilot/app/models/chapter_link.py#L108-L110) | 人工边 `NULL`、规则边固定 `0.80`、AI 边有值 |
| F5 | 标签是**实体**的属性，不是章节的 | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L261-L272) | `incremental_conclusions` 每行 = 章节 × 实体；`label_type` 描述该行指向的实体 |
| F6 | `new` 在第一遍被丢弃 | [engine.py](file:///d:/aitest_copilot/app/incremental/engine.py#L425-L436) | 码 `NEW_DROPPED`，**不落 `incremental_conclusions`**，只记进 `stats.discarded` |
| F7 | 第二遍的 `new` 冲突无章节归属 | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L386-L404) | `target_id` 为 NULL，`candidates` 不带 `chapter_id` → **`new` 章节无法自动追溯** |
| F8 | 章节→实体有**两条**通道 | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L236-L238) / [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L134-L136) / [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L191) | ① `incremental_conclusions.chapter_id`（精确，仅覆盖被分析过的章节）；② `baseline_*.source_chapter_id`（兜底，全覆盖但无外键） |
| F9 | 产出段已有完整的标签回写链路 | [apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L142-L353) | `resolve_revision` + `write_labels` + `clear_previous`，**本期直接复用** |
| F10 | 标签逻辑清除机制已存在 | [service.py](file:///d:/aitest_copilot/app/baselines/service.py#L1370-L1413) | `clear_label`，六类 `clear_reason`（[constants.py](file:///d:/aitest_copilot/app/baselines/constants.py#L21-L28)），含 `requirement_done` |
| F11 | 结论唯一键会阻挡「归档不删除」 | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L240-L247) | `uk_iconclusions_unique(analysis_id, chapter_id, target_type, target_id)` → 必须改键 → **迁移 `0033`** |
| F12 | 访客当前能通过读权限校验 | [permissions.py](file:///d:/aitest_copilot/app/common/permissions.py#L73-L78) | `ensure_member` 放行 guest → 「访客 403」需**新增错误码** |
| F13 | 增量分析侧从未拉过章节树 | [api/index.ts](file:///d:/aitest_copilot/web/src/api/index.ts#L270-L279) | `listChapters` 存在（返回嵌套树）但本模块未用 |
| F14 | 结论表硬取 200 条、无分页 | [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L186-L195) | 「变更实体清单」必须独立分页，不能复用这个数组 |
| F15 | `conclusions` 端点无 `label_type` 筛选 | [router.py](file:///d:/aitest_copilot/app/incremental/router.py#L102-L133) | 需新增端点（`decisions` 的 `decision` 参数是现成范式，[:L166-L168](file:///d:/aitest_copilot/app/incremental/router.py#L166-L168)） |
| F16 | 抽屉是纵向堆叠，无 Tabs | [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L106-L229) | 本期改成 Tabs 结构 |
| **F17** | **`new` 的第一遍丢弃点** | [engine.py](file:///d:/aitest_copilot/app/incremental/engine.py#L425-L436) | `label_type='new'` → `NEW_DROPPED`，**不落表**。它的 `target_id` **指向基线里已存在的实体**——模型说「这个已有功能是新增的」 |
| **F18** | **第二遍 `new_points` 无章节归属** | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L323-L342) | `_parse_payload` 只返回 `name` + `rationale`，**没有 `chapter_id`** |
| **F19** | **「基线外新实体」无处可落** | 全仓库无对应表 | 「AI 推出一个基线库里没有的功能」——既没有 `target_id`（没有实体可指），也不该被丢弃 → **必须新建草稿表** |
| **F20** | **`source_method='incremental_new'` 至今无写入方** | [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L139) / [12.8 期收官总结](file:///d:/aitest_copilot/specs/12.8-baseline-ui-polish/收官总结.md) :337 | 04 期预留了字段，**至今没有任何代码写它** |
| **F21** | **前端来源气泡已支持 `incremental_new`** | [baselineSourceTrace.ts](file:///d:/aitest_copilot/web/src/pages/baselineSourceTrace.ts#L88-L93) | 「由《文档名》增量分析补充 · 时间」——只等有数据，**前端零改动** |
| **F22** | **流程基线与功能基线是两套表** | [process_baseline.py](file:///d:/aitest_copilot/app/models/process_baseline.py#L10-L14) | 10 期**刻意独立建表**（避免污染 `baseline_labels` 的 CHECK、打断 04–09 回归断言） |
| **F23** | **流程基线没有标签体系** | `process_baselines` 表**无 `label_type` 列** | 流程场景的标签**在基线里没有落点** → 见 §3.9 |
| **F24** | **流程基线有 `source_method` 列** | [process_baseline.py](file:///d:/aitest_copilot/app/models/process_baseline.py#L121-L122) | 同样支持 `incremental_new` |
| **F25** | **草稿的可编辑性有先例** | [baseline_derive.py](file:///d:/aitest_copilot/app/models/baseline_derive.py#L99-L180) | `baseline_derive_candidates` 用 `status='pending'` 表达「待用户决定」，可编辑可删除 |

---

## 2. 范围

### 2.1 本期做

| 能力 | 说明 |
|---|---|
| **两阶段扫描引擎** | 新建 `app/incremental/impact.py`：阶段 0 种子提取 → 阶段 1 章节级 3 跳扩散 → 阶段 2 实体级映射 |
| **实时扫描接口** | `GET /api/projects/{project_id}/incremental/analyses/{analysis_id}/impact` |
| **变更实体清单接口** | `GET .../analyses/{analysis_id}/changed-entities`——独立分页，含草稿分组 |
| **评审回写接口** | `POST .../analyses/{analysis_id}/impact/review`——复用产出段写 `baseline_labels` |
| **结清接口** | `POST .../analyses/{analysis_id}/settle`——归档结论 + 逻辑清除标签，**结清限管理员** |
| **new 草稿表** | **新建 `baseline_new_drafts`**（迁移 `0033`）+ ORM `app/models/baseline_new_drafts.py` |
| **第一遍 `new` 改道** | `engine.py` 的 `NEW_DROPPED` 分支 → **改落草稿表**（不再丢弃；越界仍丢弃） |
| **第二遍 `new_points` 改道** | `second_pass.py` 的 `new_points` → **同时落草稿表**（既有 `new` 冲突机制保留） |
| **草稿服务层** | 新建 `app/baselines/new_drafts.py`：列表 / 编辑（改名·改描述·改章节·改标签）/ 采纳 / 丢弃 |
| **草稿采纳** | 生成真实基线实体（功能 / 功能点 / 流程场景）+ 写 `baseline_labels` + `source_method='incremental_new'` |
| **草稿接口** | `GET .../analyses/{analysis_id}/new-drafts`、`PATCH .../new-drafts/{id}`、`POST .../new-drafts/{id}/adopt`、`POST .../new-drafts/{id}/skip` |
| **迁移 `0033`** | 建 `baseline_new_drafts` 表 |
| **迁移 `0034`** | `incremental_conclusions` 加 `status` 列（`active`/`archived`）+ CHECK + 改唯一键 |
| **访客拦截** | 新增错误码 `GUEST_NOT_ALLOWED`（403）；前端同时隐藏入口 |
| **审计** | 新增三个 action：`incremental.impact.review`、`incremental.impact.settle`、`baseline.new_draft.adopt`，并在 `tests/common/test_audit_coverage.py` 的 `SCENARIOS` 注册表登记 |
| **抽屉改 Tabs** | `ProjectIncrementalDrawer.tsx` 改成 `Tabs`：Tab1「结论总览」（含变更实体清单区 + 草稿区）、Tab2「变更波及分析」 |
| **草稿面板** | 新建 `web/src/pages/NewDraftPanel.tsx`：草稿列表 + 行内编辑 + 批量采纳 + 丢弃 |
| **波及分析面板** | 新建 `IncrementalImpactPanel.tsx` + `ImpactEntityTable.tsx`：种子多选树、跳数选择、含历史开关、章节链路区（折叠）、受影响实体清单区（勾选 + 批量评审 + 忽略） |
| **结清按钮** | `ProjectBaselineManagementTab.tsx` 加【结清本轮变更】（**结清限管理员**，非管理员不渲染） |
| **标签释义** | 四个标签的业务含义写进前端 tooltip 与 spec（见 §3.2） |

### 2.2 本期不做（红线，违反即返工）

| 不做 | 为什么 |
|---|---|
| **不改 `second_pass.py` 的 `propagate_impacts`** | 既有第二遍一跳传播行为零变化；`possible_impact` 语义与 12.5 期 e2e 不受影响 |
| **不改「越界丢弃」语义** | 用户拍板「保持丢弃」。越界 = 模型编了不存在的 id，是**幻觉**不是「新增」 |
| **不把 `new` 落进 `incremental_conclusions`** | `target_id` 是 NOT NULL 且有唯一键 → 只能塞占位 id（脏数据方案，已否决） |
| **不给 `baseline_labels.target_type` 加 `process_scenario`** | 会污染既有 CHECK，打断 04–09 的回归断言（10 期刻意独立建表的原因，见 F22） |
| **不给流程基线建标签体系** | 同上，独立成期（见 §3.9） |
| **不去 `stats.discarded` 捞 `new` 章节** | 用户明确「不许去 stats.discarded 里捞脏数据」。该数组混着「越界丢弃」，是脏数据 |
| **不改 `document_chapter_links` 的任何一列** | 复用现表，只读 `status='approved'` |
| **不放宽 pending 边参与传播** | 用户拍板「仍只认 approved」。12.10 期刚被「瞎编关联」咬过一次 |
| **不把扩散结果写进 `incremental_conflicts`** | 扩散结果**不持久化**，不污染 05 期的人工裁决队列 |
| **不引入 `react-flow` / `d3` 等布局库** | 历期红线「不引入新前端依赖」。本期做链路折叠 + 清单，**不做力导向图** |
| **不动 `baseline_derive_candidates` 通道** | 候选未定稿，不算已确定实体 |
| **不新增顶层 Tab** | 11 期刚做过 Tab 收敛（`PROGRESS.md:24`）。新 Tab 在**增量分析抽屉内部** |
| **不做「按章节筛选候选」** | 12.10 期遗留①，本期不碰（多跳走已落库结论，不受候选截断阻塞） |
| **不做「引用图改逐章/分块调用」** | 12.10 期遗留②，本期不碰 |
| **不物理删除任何标签行** | 既有红线（`apply.py` docstring 明写「不物理删除任何标签行」） |
| **不物理删除任何结论行** | 结清是**归档**（`status='archived'`），分析历史要能复盘 |
| **不物理删除任何草稿行** | 草稿是审计痕迹（AI 认定了什么），跳过用 `status='skipped'` |
| **结清不删历史沉淀标签** | 用户明确「不会删除已经评审回写的历史沉淀标签」——本方案是**逻辑清除**（`status='cleared'`），行仍在 |
| **不支持对 `new` 实体评审回写** | `new` 实体没有 `target_id`，没有基线 id 可打标（见 §3.4）——它走**草稿采纳**路径 |
| **草稿不进实体清单** | 草稿没有 `target_id`，评审回写需要 `target_id`（见 §3.8） |
| **不改既有测试的期望值**（除 §7.1 三类） | `specs/验证约定.md` §2.6 |
| **任何测试不允许产生真实 socket** | 沿用既有约定，模型一律 `MockProvider` / `httpx.MockTransport` |

### 2.3 与上游的兼容约束

1. **既有表的 schema 改动仅一处**：`incremental_conclusions` 加 `status` 列 + 改唯一键。
   其余既有表（`document_chapter_links` / `baseline_labels` / `incremental_labels` /
   `baseline_functions` / `baseline_feature_points` / `process_baselines`）**零改动**。
   新增的 `baseline_new_drafts` 是**独立新表**，不复用任何既有表。
2. **存量结论行迁移后 `status='active'`**：迁移用 `server_default=text("'active'")` 回填，
   存量行行为完全不变。
3. **唯一键变更对重跑安全**：`service.py` 的重跑路径是「先删本分析旧结论 → 再插新行」
   （先删后插），新键含 `status` 后仍不冲突；`status` 默认 `'active'`，行为等价。
4. **`app/llm/mock.py` 零改动**（12 期红线延续）：本期不调模型。
5. **第二遍的 `propagated_count` 统计不变**：`propagate_impacts` 零改动。
6. **`baseline_labels` 的 `label_type` CHECK 已允许四值**
   （[baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L268-L271)），本期**不改**该 CHECK。
7. **`incremental_labels` 的 `label_type` CHECK 只允许 `changed`/`affected`**
   （[incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L443-L445)）——
   正好匹配本期评审回写只允许这两类，无需迁移。

---

## 3. 业务语义裁决

### 3.1 核心语义：标签属于实体，不属于章节

**裁决：`new`/`changed`/`affected`/`unchanged` 是基线实体（功能/功能点）的标签；
章节是容器，本身没有标签。章节成为种子的唯一条件是「章节内含有带该标签的实体」。**

| 概念 | 载体 | 依据 |
|---|---|---|
| 四个标签 | `incremental_conclusions.label_type`（描述该行指向的实体） | F5 |
| 章节 | `document_chapters`（无任何标签列） | `app/models/document.py:99-122` |

**为什么必须先纠正这个**：如果按「章节自己被标了 new/changed」理解，
会去 `document_chapters` 找标签列（不存在），
或把 `incremental_conclusions.chapter_id` 误当成「章节的状态」——
那会导致种子集合完全错误（一个章节下有 10 个结论，标签各不相同，章节本身无标签）。

**章节作为种子的判定式**：

```
种子章节 = { c : ∃ 结论行 r, r.chapter_id = c, r.label_type ∈ ('changed','affected'), r.status = 'active' }
```

### 3.2 四个标签的业务含义（写进 spec 与前端 tooltip）

| 标签 | 业务含义 | 是否纳入本轮回归 |
|---|---|---|
| `new` | 新增实体，基线原本不存在 | ✅ 是（但无基线 id 时无法评审回写，见 §3.4） |
| `changed` | 实体自身内容发生修改 | ✅ 是 |
| `affected` | 实体自身内容**无变化**，仅被关联变更牵连、受到波及，需要回归校验 | ✅ 是 |
| `unchanged` | 不在本次增量结论内，仅图谱链路扩散连带带出的归属实体 | ❌ 否（**默认不勾选**，但可见） |

**`affected` 的语义澄清**：`affected` 不是「内容变了」，而是「**自身没变，但被牵连**」。
这与 `changed` 是两件不同的事，回归动作也不同：
`changed` 要重新核对功能描述，`affected` 要重新验证功能行为。

**`unchanged` 为什么可见但不勾选**：用户需要知道「图谱把哪些实体带出来了」，
才能判断「这个 `unchanged` 是不是漏判了」。所以展示但默认不纳入勾选范围。

### 3.3 种子来源：结论种子 + 草稿种子 + 手动种子

**裁决：种子由三个通道合并，去重后进入同一个种子集合。**

| 通道 | 来源 | 说明 |
|---|---|---|
| **结论种子** | `incremental_conclusions` 里 `label_type IN ('changed','affected')` 的章节 | 主体。用既有 `_STRONG_LABELS` 常量 |
| **草稿种子** | `baseline_new_drafts` 里 `status='pending'`、有 `source_chapter_id`、标签非 `unchanged` 的章节 | 草稿未采纳没有 `target_id`，**只能贡献章节种子**（见 §3.8） |
| **手动种子** | 前端多选树勾选的章节 | 用户显式意图，**优先级最高** |

**为什么草稿能贡献种子**：草稿是「本章新识别出的实体」——
它所在章节就是一个变更源，下游章节同样需要连带回归。
这是「new 参与波及分析」的唯一正确形态：**new 本身是扩散起点，不是被牵连实体**。

**为什么第二遍的 `new` 草稿默认不贡献种子**：它没有章节归属（F18），
`source_chapter_id` 为 NULL → 无从取章节。用户手动指定归属章节后，
它就自动进入种子集合。

**手动种子与自动种子同章时**：以 `manual` 优先展示（用户的显式意图优先）。

### 3.4 评审回写：为什么复用产出段，以及 `new` 的例外

**裁决：评审通过走 `apply.resolve_revision` + `apply.write_labels`，不自己插 `baseline_labels`。**

**理由**：
- 自插标签会产生**游离标签**（无 `incremental_labels` 映射），
  产出段 `clear_previous` 清不掉它 → 标签越积越多；
- `write_labels` 会校验目标是否仍有效（模块/功能/功能点是否归档），
  无效的记入 `skipped_missing` 而不是报 500；
- `write_labels` 内置 SAVEPOINT 处理唯一索引冲突（`uk_blabels_active`），
  撞键时抛既有 `DuplicateLabel`。

**`new` 实体的例外**：`new` 实体没有 `target_id`（它还没有基线 id），
**本期不支持对 `new` 实体评审回写**——没有 id 可打标。
它走**草稿采纳**路径（§3.10）：采纳后获得 `target_id`，
从此它是普通基线实体，下一轮分析会以 `changed`/`affected` 身份出现。

**「忽略」不落库**：仅前端把该行移出待评审列表（用户明确「忽略」是轻量动作）。

### 3.5 结清：清什么、不清什么

**裁决（用户 2026-12-03 拍板「清 conclusions + 归档」）：**

| 动作 | 对象 | 方式 | 理由 |
|---|---|---|---|
| 归档本轮差异标记 | `incremental_conclusions`（`analysis_id` = 本轮） | `status='archived'`，**行不删** | 用户明确「本轮增量差异标记归档」；分析历史要能复盘 |
| 逻辑清除本轮回写的标签 | `baseline_labels`（经 `incremental_labels` 映射到本轮） | `clear_label(clear_reason='requirement_done')`，**行不删** | 「基线恢复干净稳定状态，作为下一轮增量分析的稳固底座」 |
| **不动** | 人工/审核来源的基线标签 | — | 用户明确「不会删除已经评审回写的历史沉淀标签」——本方案是逻辑清除，行仍在且可追溯 |

**「结清批次/迭代标识」**：用 `analysis.id` + `settled_at` 组合写进审计 `after_data`，
**不新建表**。

**为什么 `clear_reason` 用 `requirement_done`**：既有六类里
`requirement_done`（需求完成）正是「本轮迭代结束」；
`misjudged`（误判）是产出段重跑专用，`baseline_adjusted`（基线已调整）
语义不对——结清不是「基线被调整了」，是「这轮需求做完了」。

**结清后必须同步过滤 `status='archived'`**：
- 「变更实体清单」端点（否则结清后清单还在显示）；
- 「种子提取」（否则结清后还能扫出种子）。

### 3.6 权限裁决

**裁决：Guest 403（新增错误码）+ 前端隐藏入口；普通成员可看可评审；结清限管理员。**

| 角色 | 看扫描结果 | 看变更实体清单 | 评审回写 | 结清本轮变更 |
|---|---|---|---|---|
| 项目管理员 | ✅ | ✅ | ✅ | ✅ |
| 普通成员 | ✅ | ✅ | ✅ | ❌ |
| **访客（Guest）** | ❌ 403 | ❌ 403 | ❌ 403 | ❌ 403 |
| 系统管理员 | ✅ | ✅ | ✅ | ✅ |

**为什么不用 `NOT_PROJECT_MEMBER` 兜底**：访客**是**项目成员
（`project_members.role='guest'`），只是角色受限。用「不是成员」的文案不准确。

**为什么「前端隐藏入口」与「后端 403」都要做**：用户明确「直接返回 403 或隐藏按钮，
不做前端脱敏」——即不做「按钮显示但点了报错」的脱敏式体验，而是
**入口根本不出现**（前端隐藏）+ **直连 URL 也进不来**（后端 403）。

> **结清的错误码与其它 7 个端点不同**：结清走 `ensure_admin`，
> 非管理员（含访客、普通成员）一律 **403 `NOT_PROJECT_ADMIN`**；
> 其余 7 个端点走访客拦截，访客得 **403 `GUEST_NOT_ALLOWED`**。
> 表中「访客 ❌ 403」是结果态，具体码按端点不同（见 §5.1 接口总表备注）。

### 3.7 历史分析合并的默认口径

**裁决：默认仅当前分析；页面提供「含历史分析」开关，显式并入。**

**理由**：用户在「某次分析」的结论详情页里看波及面，
默认种子若混入其他分析的章节，会让「这轮到底改了什么」的语义变模糊。
开关让需要「跨迭代累计视图」的场景仍可达成。

**历史通道的口径**：`document_version_id` 相同、`status IN ('succeeded','partial')`、
结论 `status='active'` 的其他分析。

### 3.8 【核心裁决】new 草稿：承载、编辑、采纳

#### 3.8.1 为什么需要草稿表

**裁决：新建 `baseline_new_drafts` 表承载「还没进基线的新实体」。**

**问题**：你说「AI 分析出一个功能模块或者流程基线，基线库中没有就是 new」——
但「基线里没有的实体」**没有 `target_id`**（没有实体可指），
而 `incremental_conclusions.target_id` 是 NOT NULL 且有唯一键，
**插不进去**。

**三条路对比**：

| 方案 | 说明 | 结论 |
|---|---|---|
| A | 新建草稿表 | ✅ **采纳**：语义干净——「待建基线的新实体」本来就是独立概念 |
| B | 存 `analyses.stats`（已有 JSON 列） | ❌ 零迁移，但查不了、改不了，new 进不了图谱 |
| C | 给结论表加列，`target_id` 指向占位值 `0` | ❌ `target_id=0` 是脏数据，污染所有按 `target_id` 查的地方 |

#### 3.8.2 三种 new 的处置（本期最容易搞混的地方）

| 类型 | 来源 | `target_id` | 现状 | 本期处置 |
|---|---|---|---|---|
| ① 基线实体被判为 new | 第一遍 `label_type='new'` | **有**（指向已存在的实体） | `NEW_DROPPED` 丢弃 | **进草稿表**，`suspected_target_id` 保留线索 |
| ② 全新功能点 | 第二遍 `new_points` | **NULL** | 落 `incremental_conflicts`（`conflict_type='new'`） | **同时进草稿表**（既有冲突机制保留） |
| ③ 越界（模型编 id） | 第一遍 `OUT_OF_BASELINE` | 编的 | 丢弃 | **保持丢弃**（用户拍板） |

**① 与 ② 的区别很重要**：① 的 `target_id` 指向一个**真实存在**的基线实体
（模型说「这个已有功能是新增的」）；② 完全没有基线 id。
草稿表用 `suspected_target_type` / `suspected_target_id` 两列**只为 ① 服务**
（保留「它可能对应哪个已有实体」的线索，供人工判断是否真该新建）。

**② 的草稿去重口径**（T192 实现时明确，spec §3.8.2 补充）：
- **同名只产一条草稿**：冲突队列里同名新增本来就只留一条（`_merge_new_point`），
  草稿列表里出现两条会让用户以为有两个新实体，采纳第二条还会撞
  `NEW_DRAFT_DUPLICATE`；
- **重跑不重复建**：草稿行**不许物理删除**（本期红线），而第二遍重跑会清掉
  旧的裁决 / 冲突（`_clear_second_pass_rows`）——若不按名字去重，
  每次重跑都会多出一条同名草稿要用户重复决策。

#### 3.8.3 草稿的六个能力（D15 全部启用）

| 能力 | 实现 | 为什么重要 |
|---|---|---|
| **改名 / 改描述** | 草稿行 `name` / `description` 可改 | 修正 AI 识别错误 |
| **改归属章节** | 草稿行 `source_chapter_id` 可改 | **直接影响它在波及图谱里的位置**——AI 挂错章时，这一改就把它挪到正确的扩散起点 |
| **改标签** | 草稿行 `label_type` 可改（`new`/`changed`/`affected`/`unchanged`） | 人工判定它到底是「新增」还是「已有功能的变更」 |
| **采纳进基线** | 创建真实实体 + 写 `baseline_labels` | 转正后获得 `target_id`，参与后续分析 |
| **丢弃** | `status='skipped'` | 不采纳，但**行仍在**（审计痕迹） |
| **查看来源** | `source` / `confidence` / `rationale` / `suspected_target_*` | AI 认定了什么，可追溯 |

**编辑约束**：只有 `status='pending'` 的草稿可改。
`adopted`（已转正，改了会与基线实体脱节）与 `skipped`（用户已明确不要）都不可改。
**参照先例**：`baseline_derive_candidates` 用 `status='pending'` 表达「待用户决定」（F25）。

#### 3.8.4 草稿在图谱里的角色：只当种子

**裁决：草稿贡献「章节种子」，但不出现在「受影响实体清单」里。**

**理由**：
- 草稿**没有** `target_id` → 它不是一个基线实体，无法被评审回写（回写需要 id）；
- 草稿的语义是「**还没进基线**的东西」→ 它不是「被牵连的老基线实体」；
- 实体清单的每一行都要能走「评审通过」这条写路径，草稿走的是「采纳」路径——**两条路径不同**。

**所以草稿出现在 Tab1 的「变更实体清单」里，作为独立分组**，与「已识别变更实体」并列。

#### 3.8.5 草稿的文档溯源：继承归属分析记录

**事实**：第二遍 `new_points` 产出的草稿，本身**没有** `source_document_id` / `source_version_id`。
原因见 §3.8.2 / F18 —— `_parse_payload` 只返回 `name` + `rationale`，
连 `chapter_id` 都没有，更不会带文档标识。

**裁决：该类草稿直接继承归属增量分析记录的文档字段。**

```
草稿.document_id         = analysis.document_id
草稿.document_version_id = analysis.document_version_id
```

**采纳创建基线实体时，使用继承得到的文档溯源字段**：

| 落点 | 写入值 |
|---|---|
| `baseline_functions.source_document_id` | 草稿继承来的 `document_id` |
| `baseline_functions.source_version_id` | 草稿继承来的 `document_version_id` |
| `baseline_feature_points.source_document_id` / `source_version_id` | 同上 |
| `process_baselines.source_document_id` / `source_version_id` | 同上 |

**为什么继承而不是留空**：
- 留空会让「由《文档名》增量分析补充」的来源气泡**显示不出文档名**
  （[baselineSourceTrace.ts](file:///d:/aitest_copilot/web/src/pages/baselineSourceTrace.ts#L88-L93)
  取不到文档名时回退成「由增量分析补充」）；
- 草稿**必然是某次分析产出的**，那次分析必然挂在某个文档版本上——
  继承是**信息完备的**，不是猜测；
- `source_chapter_id` 仍可能为 NULL（第二遍没有章节归属），
  这与 `document_id` 是否可以继承是**两件独立的事**：文档能确定，章节不能。

**第一遍产出的草稿（`source='first_pass'`）**：本身就带 `chapter_id`，
其文档/版本同样从归属分析记录继承（保证两条来源的草稿字段口径一致）。

> **实现落点**：`create_draft` 与 `_persist` 回调里统一从
> `analysis.document_id` / `analysis.document_version_id` 填这两个字段，
> 不从章节反查（章节反查会多一次查询，且结果相同）。

### 3.9 流程基线的标签缺口（必须写进 spec 的取舍）

**裁决：流程场景的 `label_type` 只存在草稿行上，采纳后不写 `baseline_labels`。**

**依据**：F22 / F23 —— 流程基线**刻意独立建表**，
`baseline_labels.target_type` 的 CHECK 写死 `('function','feature_point')`
（[baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L265-L267)）。
加 `process_scenario` 会**污染既有 CHECK**，并连带打断 04–09 的回归断言
（10 期建流程基线时**刻意**避免的就是这件事）。

**后果（必须让用户知道）**：
流程场景采纳进基线后，**它的 `changed`/`affected` 标签在基线里没有落点**。
标签只留在草稿行上（`status='adopted'` 可查、可追溯）。

**「流程基线也要有标签体系」登记为后续期**（§11）。

### 3.10 草稿采纳：正好补上 04 期至今的空洞

**裁决：采纳时写 `source_method='incremental_new'` + `source_analysis_id=<本次分析 id>`。**

**依据**：F20 —— 04 期预留了 `baseline_functions.source_method` 的
`incremental_new` 取值，但**至今无任何代码写它**（12.8 期收官总结 :337 明确登记）。
F21 —— 前端来源气泡**已支持**这个值（「由《文档名》增量分析补充 · 时间」）。

**这是本期的一个额外收益**：草稿采纳正好补上这个空洞，前端**零改动**
（气泡逻辑已存在，只等有数据）。

**三条采纳路径**：

| `entity_type` | 创建什么 | 标签落点 | 父级 |
|---|---|---|---|
| `function` | `baseline_functions` | `baseline_labels`（`label_type='new'` + `source_analysis_id`），**不写** `incremental_labels` | 模块 id |
| `feature_point` | `baseline_feature_points` | 同上 | 功能 id |
| `process_scenario` | `process_baselines` | **不写**（见 §3.9） | — |

**【裁决 2026-12-03】采纳生成的标签只写 `baseline_labels`，不写 `incremental_labels`。**

理由（三条，第二条是决定性的）：

1. `incremental_labels.label_type` 的 CHECK 只允许 `changed` / `affected`
   （[incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L443-L445)），
   写 `new` 会被库直接拒绝（3819）；要放开就得加迁移，超出本期 `0033` + `0034`。
2. `clear_previous()` 会按 `incremental_labels` 映射清除「本分析上一轮产出的标签」。
   若把人工采纳的标签写进映射，**重跑分析会把用户已确认的采纳结果清掉**——
   采纳是人工确认的正式动作，不该被重跑覆盖。**这一条决定了不能写映射。**
3. 04 期人工打标（`create_label`）本来就是「有 `baseline_labels` 行、无映射行」，
   本路径与它同构，不是游离数据。溯源由 `baseline_labels.source_analysis_id`
   → `incremental_analyses.document_id` 承担（§9.2 / AC-323）。

> **代价（必须知道）**：`apply.write_labels` 无法复用（它显式拒绝非
> `changed`/`affected`，且 `apply.py` 是本期红线零改动）。采纳路径自己 insert
> `baseline_labels`，但**仍然复用 `apply.resolve_revision`** 拿快照，
> 避免另起一份游离快照。

**同名冲突**：采纳时若目标父级下已有同名实体 → 409 `NEW_DRAFT_DUPLICATE`
（参照 `uk_bfunctions_module_name` / `uk_pbaselines_project_name` 两条唯一键）。

### 3.11 回填基线的两条独立路径（避免实现混淆）

**裁决：回填基线有两条路径，对象、行为、落点完全不同，实现时不得混用。**

| | **路径 1：【评审回写】** | **路径 2：【草稿采纳】** |
|---|---|---|
| **入口** | 变更波及分析面板（Tab2） | 结论总览 → 草稿面板（Tab1） |
| **对象** | **已经存在的**正式基线实体 | `baseline_new_drafts` 内 `status='pending'` 的新增实体草稿 |
| **行为** | 复用 `apply.write_labels`，写入 `baseline_labels` + `incremental_labels`，打上 `new`/`changed`/`affected` 差异标签 | **创建全新**正式基线实体（`function` / `feature_point` / `process_scenario`），`source_method='incremental_new'` |
| **是否创建基线实体** | ❌ **不会创建** | ✅ **会创建** |
| **标签落点** | `baseline_labels` + `incremental_labels` 映射 | 功能 / 功能点：**同步写** `baseline_labels` 标签（**不写** `incremental_labels`，见 §3.10 的裁决）<br>流程场景：**受现有表 CHECK 约束，不写** `baseline_labels`，标签**仅保存在草稿记录** |
| **复用产出段** | ✅ `apply.resolve_revision` + `apply.write_labels` | ✅ 快照复用 `apply.resolve_revision`；标签行自建（`write_labels` 拒绝 `new`） |
| **幂等性** | 不幂等（撞 `uk_blabels_active` → 409） | 不幂等（已采纳 → 409 `NEW_DRAFT_NOT_EDITABLE`） |

**为什么必须写清这个**：两条路径都叫「把变更写进基线」，
但一条是**打标签**、一条是**建实体**。
如果实现时混淆，会出现两种典型错误：
① 评审回写时误创建实体 → 基线被灌入重复实体；
② 草稿采纳时只写标签不建实体 → 标签指向一个不存在的 `target_id`（违反
`baseline_labels` 的多态外键约定）。

**流程场景为什么不能写标签**：`baseline_labels.target_type` 的 CHECK 写死
`('function','feature_point')`（[baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L265-L267)），
见 §3.9。

### 3.12 扩散边来源与置信口径

#### 3.12.1 边来自哪张表

**明确：变更波及分析扩散所使用的边，取自 `document_chapter_links`（章节引用关系表）。**

该表的既有字段（见 [chapter_link.py](file:///d:/aitest_copilot/app/models/chapter_link.py#L47-L124)）：
`id` / `version_id` / `from_chapter_id` / `to_chapter_id` / `link_type` / `entity` /
`confidence` / `source` / `status` / `rationale` / `created_by` / `created_at`。

#### 3.12.2 三种边来源

`document_chapter_links.source` 有三个取值（12.5 期扩的三值）：

| `source` | 含义 | 边的产生方式 |
|---|---|---|
| `rule` | 规则生成 | 05 期的正则抽取（`_ensure_rule_links`） |
| `manual` | 人工编辑 | 用户在引用图抽屉里手工补链 |
| `ai` | 模型识别 | 12 期的 `POST /links/analyze`（AI 分析后人工采纳） |

#### 3.12.3 过滤条件（固定四个）

```
version_id == <本次分析的 document_version_id>
AND link_type IN ('references', 'depends_on')      -- _PROPAGATION_LINK_TYPES
AND to_chapter_id IS NOT NULL
AND status = 'approved'
```

**这四条与 12.5 期 T138「图传播只读生效边」的口径完全一致**
（[second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L177-L189)），
本期**照抄，不重新发明**。`mentions_entity` 边天然不参与（无 `to_chapter_id`）。

#### 3.12.4 【裁决】不按来源做额外加权、折减、惩罚

**裁决：只要 `status='approved'`，`rule` / `manual` / `ai` 三种来源的边
全部参与多跳扩散计算，算法层不对来源做额外加权、折减或惩罚。**

**理由**：
1. `status='approved'` **本身已经代表「这条关系经过认可」**——
   12.5 期的评审闭环里，人工采纳 AI 边、用户手工补链、规则自动抽取的边，
   最终都落在同一个「已生效」状态上。**再按来源二次打折，等于对已经审核过的结论不信任。**
2. 12.10 期刚被「瞎编关联」咬过一次——那次的教训是**放宽准入**（让 pending 边参与），
   而不是**在已生效的边里挑来源**。本期保持 `approved` 这道闸门即可，
   不需要第二道来源闸门。
3. 若将来发现某类来源噪声大，**正确的做法是在评审环节把关**（不采纳那些边），
   而不是**在计算环节偷偷降权**——后者会让「强/中/弱」分档失去可解释性。

**这条裁决的直接后果**：一条 `rule` 边（置信 0.80）与一条 `ai` 边（置信 0.90）
在扩散中**只按各自的 `confidence` 参与连乘**，不再叠加任何来源系数。

#### 3.12.5 置信语义（三种来源各自的置信取值）

| 来源 | `confidence` 取值 | 说明 |
|---|---|---|
| `rule` | **固定 `0.80`** | 规则抽取的固定值（[links.py](file:///d:/aitest_copilot/app/incremental/links.py#L66-L70) `RULE_CONFIDENCE`） |
| `manual` | **`NULL`** | 人工补链**不填**置信度 |
| `ai` | **模型输出的 `[0,1]` 置信** | 12 期 AI 分析产出（[link_analyze.py](file:///d:/aitest_copilot/app/incremental/link_analyze.py)） |

**全部统一执行原有规则**：
- 路径置信度 = **沿路连乘**（`Π edge.confidence`）；
- **`confidence` 为 `NULL` 时视为 `1.0`** 参与运算。

**为什么 manual 的 NULL 视 1.0 而不是 0**：见 plan §2.6 的同款论证——
人工补链的边天然可信（人自己写的），若视 0 会让整条路径置信度归零，
等于「人工边不参与判定」，与「人工边天然已生效」的既有语义冲突。

**为什么 rule 的 0.80 如实参与**：它是规则抽取的**已知可信度**——
规则本身可能漏抽、误抽，0.80 就是这个不确定性的量化表达。
如实连乘（0.80³ = 0.51）反映的是**真实的路径可靠性衰减**，不是惩罚。

#### 3.12.6 与「强度分档」的衔接

后端算出的 `path_confidence` 按固定阈值分档（§5.2）：

| 档 | 区间 |
|---|---|
| `strong` 强 | ≥ 0.80 |
| `medium` 中 | 0.50 ~ 0.80 |
| `weak` 弱 | < 0.50 |

**这意味着**：一条纯 `rule` 边的 1 跳路径是 0.80 → **强**；
2 跳是 0.64 → **中**；3 跳是 0.51 → **中**。
含 `manual`（NULL→1.0）的路径置信度天然更高——这是**如实反映**
（人工确认过的关系不该比规则抽的更弱），**不是来源加权**。

---

## 4. 数据模型

### 4.1 新表：`baseline_new_drafts`（迁移 `0033`）

**为什么必须新建**：F19 —— 「基线外新实体」无处可落；
草稿需要自己的生命周期（可编辑 / 可跳过 / 可采纳），与「结论行」语义不同。

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | BIGINT unsigned PK | |
| `project_id` | BIGINT unsigned NOT NULL | FK → `projects.id` |
| `analysis_id` | BIGINT unsigned NULL | FK → `incremental_analyses.id`（哪个分析提出的） |
| `document_id` / `document_version_id` | BIGINT unsigned NULL | 溯源。**从归属分析记录继承**（§3.8.5）：`analysis.document_id` / `analysis.document_version_id` |
| `source_chapter_id` | BIGINT unsigned NULL | **归属章节——可人工改**（D15） |
| `source_chapter_title` | VARCHAR(255) NULL | 快照（章节改名不影响追溯） |
| `entity_type` | VARCHAR(16) NOT NULL | `function` / `feature_point` / `process_scenario`（D16） |
| `name` | VARCHAR(128) NOT NULL | **可人工改** |
| `description` | VARCHAR(500) NULL | **可人工改** |
| `parent_hint` | VARCHAR(128) NULL | 归属提示（功能→所属模块 / 场景→所属流程） |
| `label_type` | VARCHAR(16) NOT NULL | `new`/`changed`/`affected`/`unchanged`，默认 `new`；**可人工改**（D15） |
| `confidence` | DECIMAL(3,2) NULL | 模型给的置信度 |
| `rationale` | VARCHAR(1000) NULL | AI 给的理由 |
| `suspected_target_type` | VARCHAR(16) NULL | ① 型 new：指向的已有实体类型 |
| `suspected_target_id` | BIGINT unsigned NULL | ① 型 new：指向的已有实体 id |
| `source` | VARCHAR(16) NOT NULL | `first_pass` / `second_pass`（D17） |
| `status` | VARCHAR(16) NOT NULL | `pending` / `adopted` / `skipped` |
| `adopted_entity_type` | VARCHAR(16) NULL | 采纳后生成的实体类型 |
| `adopted_entity_id` | BIGINT unsigned NULL | 采纳后生成的实体 id |
| `created_by` | BIGINT unsigned NOT NULL | FK → `users.id` |
| `created_at` / `updated_at` | DATETIME(3) | |

**CHECK 约束**：
- `ck_bnewd_entity_type` CHECK (`entity_type IN ('function','feature_point','process_scenario')`)
- `ck_bnewd_label_type` CHECK (`label_type IN ('new','changed','affected','unchanged')`)
- `ck_bnewd_source` CHECK (`source IN ('first_pass','second_pass')`)
- `ck_bnewd_status` CHECK (`status IN ('pending','adopted','skipped')`)

**索引**：`idx_bnewd_project`、`idx_bnewd_analysis`、`idx_bnewd_chapter`、`idx_bnewd_status`。

**为什么 `suspected_target_id` 单独存而不是复用 `target_id`**：
它**不是**结论行——草稿有自己的生命周期（可编辑、可跳过、可采纳）。
复用 `target_id` 会让草稿看起来像「一个指向某实体的结论」，与语义不符。

**为什么 `parent_hint` 是 VARCHAR 而不是 id**：功能草稿可能归属某个模块、
场景草稿可能归属某个流程——**两套基线的父级 id 空间不通用**，存 id 会有歧义。
先用名称提示，采纳时由用户选具体父级。

**迁移写法**（照 `0014_chapter_links.py` 体例）：
`op.create_table` + `mysql.BIGINT(unsigned=True)` 打头 + `sa.PrimaryKeyConstraint` +
`sa.ForeignKeyConstraint` + `sa.CheckConstraint` + `**TABLE_OPTS`
（utf8mb4 / utf8mb4_0900_ai_ci / InnoDB）+ `op.create_index`。
downgrade 直接 `op.drop_table`（索引随表一起删）。

**ORM 侧**：`app/models/baseline_new_drafts.py` 新建，
**必须在 `app/models/__init__.py` 里 import**（该文件明写「新增模型后必须 import，
否则 autogenerate 检测不到」）。

### 4.2 变更表：`incremental_conclusions`（迁移 `0034`）

**为什么必须改**：F11 —— 唯一键 `(analysis_id, chapter_id, target_type, target_id)`
让「归档而不删除」与「后续重跑产生新行」撞键。

| 变更 | 内容 |
|---|---|
| 加列 | `status` VARCHAR(16) NOT NULL DEFAULT `'active'` —— `active` / `archived` |
| 加 CHECK | `ck_iconclusions_status` CHECK (`status IN ('active','archived')`) |
| 改唯一键 | `uk_iconclusions_unique` → `(analysis_id, chapter_id, target_type, target_id, status)` |

**迁移 `0034` 的 upgrade 顺序**（照 `0032_disable_thinking_max_tokens.py` 体例）：

```python
op.add_column("incremental_conclusions",
              sa.Column("status", sa.String(16), nullable=True,
                        server_default=sa.text("'active'")))
op.drop_index("uk_iconclusions_unique", table_name="incremental_conclusions")
op.create_unique_constraint("uk_iconclusions_unique", "incremental_conclusions",
                            ["analysis_id", "chapter_id", "target_type",
                             "target_id", "status"])
op.create_check_constraint("ck_iconclusions_status", "incremental_conclusions",
                           "status IN ('active','archived')")
op.alter_column("incremental_conclusions", "status", existing_type=sa.String(16),
                nullable=False, server_default=sa.text("'active'"))
```

> **为什么先加可空列再收紧**：`server_default` 会把存量行填成 `'active'`，
> 此时列里已无 NULL，再收紧非空约束是安全的（MySQL 1138 防护）。

> **【T193 实现修正】删唯一键用 `drop_index` 而非 `drop_constraint(type_="unique")`**：
> 原键是 `0013` 用 `create_index(unique=True)` 建的**唯一索引**
> （`SHOW CREATE TABLE` 里是 `UNIQUE KEY`），不是 unique constraint。
> MySQL 8.0.46 上两者都能删（都转译成 `DROP INDEX`），但 `drop_index`
> 与建它的 `create_index` 是**同源操作**，不依赖方言细节。
>
> **【T193 实现修正】两处 `alter_column` 都必须重复给 `comment`**：
> MySQL 的 `MODIFY COLUMN` 会把**未显式指定**的属性全部重置——
> `add_column` 设的列注释会被 `alter_column` 清成空串，
> `alembic check` 随即报 `modify_comment` 漂移（实测踩到）。
> 与 T188「迁移与 ORM 注释逐字对齐」同一口径：本期新增项必须零漂移。

**downgrade 严格反序**：
1. **`DELETE FROM incremental_conclusions WHERE status='archived'`**
   （**必须最先做**——退回四列唯一键时，归档行会与它的 `'active'` 同行撞 1062）；
2. `op.drop_constraint("ck_iconclusions_status", ...)`；
3. `op.drop_index("uk_iconclusions_unique", ...)` +
   `op.create_unique_constraint(... 4 列原版 ...)`；
4. `op.alter_column("status", nullable=True)`；
5. `op.drop_column("status")`。

> ⚠️ **downgrade 的已知代价**：第 1 步**物理删除归档行**——
> 归档行是「本轮已结清」的痕迹，降级后结清记录随之丢失。
> 这是回退到旧版本的固有代价，无法在 schema 层面绕开
> （除非把归档行挪到别的表，那是另一个设计）。
> **必须在迁移文件注释里显式警告**（参照 `0028` downgrade 先删 pending 行的先例）。

**ORM 侧同步**（`app/models/incremental.py`）：
- 加 `CONCLUSION_STATUSES = ("active", "archived")` 常量；
- `ck_iconclusions_status` CHECK；
- `status` 列（`String(16)`, `nullable=False`, `server_default=text("'active'")`）；
- `uk_iconclusions_unique` 索引加 `status` 列。

### 4.3 零表结构变更的表（明确列出）

| 表 | 变更 | 说明 |
|---|---|---|
| `document_chapter_links` | **零** | 只读 `status='approved'` |
| `baseline_labels` | **零** | 复用既有标签机制与 `active_key`；**不扩 `target_type` 的 CHECK** |
| `incremental_labels` | **零** | 复用既有映射表（评审回写写入、结清时按它定位标签） |
| `baseline_functions` / `baseline_feature_points` | **零** | 只读 `source_chapter_id`；采纳时写入追溯字段 |
| `process_baselines` / `process_baseline_steps` | **零** | 采纳流程场景时创建行 |
| `document_chapters` / `incremental_analyses` | **零** | 只读 |
| `audit_logs` | **零** | 复用既有审计表 |

### 4.4 「结清批次标识」不落新表

用 `analysis.id` + `settled_at` 写进 `audit_logs.after_data`：

```json
{"analysis_id": 42, "settled_at": "2026-12-03T10:00:00",
 "archived_conclusions": 128, "cleared_labels": 9}
```

**为什么不新建「迭代批次」表**：结清是一个**一次性动作**，
审计表已经能完整追溯（操作人 + 时间 + 内容），新建表属于过度设计。

---

## 5. 后端接口

### 5.1 零既有端点改动

`app/incremental/router.py` 的 10 个端点、`app/incremental/links_router.py` 的 8 个端点
**全部零改动**。本期新增独立路由文件 `app/incremental/impact_router.py`，
前缀复用 `/api/projects/{project_id}/incremental`（与 `router.py:36` 同），
在 `app/main.py` 新增一行 `include_router`。

**本期新增的 8 个端点总表**：

| # | 方法 | 路径（前缀省略） | 权限 | 是否写库 |
|---|---|---|---|---|
| 1 | `GET` | `/analyses/{analysis_id}/impact` | 成员 + 访客拦截 | ❌ 只读 |
| 2 | `GET` | `/analyses/{analysis_id}/changed-entities` | 成员 + 访客拦截 | ❌ 只读 |
| 3 | `POST` | `/analyses/{analysis_id}/impact/review` | 成员 + 访客拦截 | ✅ 写 `baseline_labels` + `incremental_labels` |
| 4 | `POST` | `/analyses/{analysis_id}/settle` | **结清限管理员** | ✅ 归档结论 + 清除标签 |
| 5 | `GET` | `/analyses/{analysis_id}/new-drafts` | 成员 + 访客拦截 | ❌ 只读 |
| 6 | `PATCH` | `/new-drafts/{draft_id}` | 成员 + 访客拦截 | ✅ 改草稿字段 |
| 7 | `POST` | `/new-drafts/{draft_id}/adopt` | 成员 + 访客拦截 | ✅ 创建基线实体 + 写标签 |
| 8 | `POST` | `/new-drafts/{draft_id}/skip` | 成员 + 访客拦截 | ✅ 改草稿状态 |

> **第 4 行（settle）鉴权备注**：后端使用 **`ensure_admin`** 鉴权；
> 非管理员请求返回 **403 `NOT_PROJECT_ADMIN`**；项目已归档返回 **409 `PROJECT_ARCHIVED`**。
> 前端【结清本轮变更】按钮同样**只对管理员渲染**（前后端双重把关）。

> **第 1~3、5~8 行的鉴权**：`ensure_member` + 访客拦截辅助函数
> → 访客返回 **403 `GUEST_NOT_ALLOWED`**；非成员返回 **403 `NOT_PROJECT_MEMBER`**。

### 5.2 `GET /analyses/{analysis_id}/impact`（新增，实时扫描）

**权限**：`ensure_member` + **访客拦截** → 403 `GUEST_NOT_ALLOWED`。

**Query 参数**：

| 参数 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `max_hops` | int | 3 | 钳制在 **1~3**（超出取边界值，不报错） |
| `chapter_ids` | str | 空 | 手动补充的种子章节，逗号分隔的章节 id |
| `include_history` | bool | false | 是否并入同版本历史分析的种子 |

**响应**（`ImpactScanOut`）：

```json
{
  "seeds": [
    {"chapter_id": 12, "chapter_title": "2.1 登录流程",
     "source": "analysis", "labels": ["changed"]}
  ],
  "paths": [
    {"from_chapter_id": 12, "from_chapter_title": "2.1 登录流程",
     "to_chapter_id": 30, "to_chapter_title": "3 支付回调",
     "hops": 1, "path_confidence": 0.85, "strength": "strong",
     "chain": [{"link_type": "references", "confidence": 0.85, "rationale": "..."}]}
  ],
  "entities": [
    {"target_type": "function", "target_id": 8, "target_name": "支付回调",
     "label_type": "changed", "source": "conclusions",
     "chapter_id": 30, "chapter_title": "3 支付回调",
     "hops": 1, "path_confidence": 0.68, "strength": "medium",
     "via_chapters": [12, 30]}
  ],
  "stats": {"seed_count": 3, "path_count": 5, "entity_count": 8, "max_hops": 3}
}
```

**字段语义**：

| 字段 | 说明 |
|---|---|
| `seeds[].source` | `analysis`（结论种子）/ `draft`（草稿种子）/ `manual`（手动）/ `history`（历史合并） |
| `seeds[].labels` | 该章节内命中的实体标签集合 |
| `paths[].hops` | 跳数（1~3） |
| `paths[].path_confidence` | 沿路连乘的路径置信度（2 位小数） |
| `paths[].strength` | `strong`/`medium`/`weak`（**后端算好**，见 §5.5） |
| `paths[].chain` | 路径上的边序列（边类型 / 置信度 / 理由） |
| `entities[].label_type` | 通道 A 取原有标签；通道 B 恒为 `unchanged` |
| `entities[].source` | `conclusions`（通道 A）/ `fallback`（通道 B 兜底） |
| `entities[].via_chapters` | 溯源章节路径（含种子与命中章节） |
| `entities[].hops` / `path_confidence` | 命中它的**最高置信**路径的跳数与置信度 |

**为什么强度在后端算**：避免前后端两套阈值漂移（用户只给了 0.8 / 0.5 两个数字）。

### 5.3 `GET /analyses/{analysis_id}/changed-entities`（新增）

**权限**：同 §5.2。

**Query**：`page`（默认 1）、`page_size`（默认 50，上限 200）、`label_type`（可选，枚举 `changed|affected|unchanged`）。

**响应**：`ChangedEntityPageOut`——**两组**：

```json
{
  "entities": {
    "items": [
      {"target_type": "function", "target_id": 8, "target_name": "支付回调",
       "label_type": "changed", "chapter_id": 12, "chapter_title": "2.1 登录流程",
       "confidence": 0.85, "rationale": "..."}
    ],
    "total": 12, "page": 1, "page_size": 50
  },
  "drafts": {
    "items": [
      {"id": 5, "entity_type": "function", "name": "退款审核",
       "label_type": "new", "source": "first_pass",
       "source_chapter_id": 12, "source_chapter_title": "2.1 登录流程",
       "confidence": 0.7, "rationale": "...",
       "suspected_target_type": "function", "suspected_target_id": 30,
       "status": "pending"}
    ],
    "total": 3, "page": 1, "page_size": 50
  }
}
```

**为什么需要独立端点**：F14 —— 抽屉的结论表硬取 200 条且 `pagination={false}`，
变更实体清单必须独立分页，不能复用那个数组。

**两组数据的分工**：

| 组 | 内容 | 能做什么 |
|---|---|---|
| `entities` | `incremental_conclusions` 里 `label_type IN ('changed','affected')` 的行 | **可评审回写**（有 `target_id`） |
| `drafts` | `baseline_new_drafts` 里 `status='pending'` 的行 | **可编辑 / 可采纳 / 可丢弃**（没有 `target_id`） |

> **`new` 不在 `entities` 组**：F6 —— `new` 不落 `incremental_conclusions`。
> 本期它落在 `drafts` 组（草稿），走「采纳」路径而非「评审回写」路径。
> 第二遍的 `new` 冲突（`conflict_type='new'`）**仍保留**在既有冲突队列里
> （既有裁决流程不动），但它**不在**本清单里重复出现。

### 5.4 草稿接口（4 个，新增）

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/analyses/{analysis_id}/new-drafts` | 草稿列表（分页，可按 `status` 筛） |
| `PATCH` | `/new-drafts/{draft_id}` | **编辑**：改名 / 改描述 / 改归属章节 / 改标签 |
| `POST` | `/new-drafts/{draft_id}/adopt` | **采纳进基线**（生成实体 + 写标签） |
| `POST` | `/new-drafts/{draft_id}/skip` | **丢弃**（`status='skipped'`，行不删） |

**权限**：同 §5.2（普通成员即可编辑草稿——用户明确「普通项目成员可…勾选评审实体」）。

**`PATCH` 请求体**：

```json
{"name": "退款审核流程", "description": "用户提交的退款申请进入审核",
 "source_chapter_id": 30, "label_type": "changed"}
```

**编辑约束**：只有 `status='pending'` 可改。
否则 → 409 `NEW_DRAFT_NOT_EDITABLE`。
草稿不存在或不属该项目 → 404 `NEW_DRAFT_NOT_FOUND`。

**`adopt` 请求体**：

```json
{"parent_id": 5}
```

- `entity_type='function'` → `parent_id` 是**模块 id**（必填）；
- `entity_type='feature_point'` → `parent_id` 是**功能 id**（必填）；
- `entity_type='process_scenario'` → `parent_id` 忽略（流程场景无父级）。

**`adopt` 流程**：

```
1. ensure_member + 访客拦截
2. 校验草稿存在、属该 project、status='pending'
   → 否则 404 / 409 NEW_DRAFT_NOT_EDITABLE
3. 按 entity_type 分支：
   function / feature_point：
     a. 校验父级存在且 active
     b. 查同名 → 存在 → 409 NEW_DRAFT_DUPLICATE
     c. 创建 BaselineFunction / BaselineFeaturePoint
        source_type='document_derived'
        source_document_id / source_version_id / source_chapter_id（**用草稿里人工改过的**）
        source_chapter_title
        source_method='incremental_new'        ← 补上 04 期空洞
        source_analysis_id=草稿的 analysis_id
        created_by=actor.id
     d. 复用 apply.resolve_revision 拿快照，自己 insert 一条 baseline_labels
        (label_type='new' + source_analysis_id=草稿的 analysis_id)
        ⚠️ **不写** incremental_labels（§3.10 的裁决：写了会被重跑 clear_previous 清掉，
           且它的 CHECK 只允许 changed/affected）
        ⚠️ label_type='unchanged' 时**不写标签**（与 04「没变不落标签」同口径）
   process_scenario：
     a. 查同名 → 存在 → 409 NEW_DRAFT_DUPLICATE
     b. 创建 ProcessBaseline（source_type='document_derived' + 同样的溯源六列）
     c. ⚠️ 不写 baseline_labels（流程基线无标签体系，§3.9）
3. 草稿 status='adopted' + adopted_entity_type + adopted_entity_id
4. write_audit("baseline.new_draft.adopt", ...)
5. commit → {"draft_id": 5, "entity_type": "function", "entity_id": 88}
```

**幂等性**：已采纳的草稿再采纳 → 409 `NEW_DRAFT_NOT_EDITABLE`（不幂等，
因为它会创建实体，重复创建会产生重复实体）。

**`skip` 流程**：校验同上 → `status='skipped'` → commit。
**幂等**：已跳过再跳 → 200 空操作。
**不写审计**（用户 2026-12-03 裁决）：丢弃与前端「忽略」同性质（§3.4），
不是正式基线变更；本期只登记三个新 action，见 §2.1。

### 5.5 `POST /analyses/{analysis_id}/impact/review`（新增）

**权限**：同 §5.2（普通成员即可评审）。

**请求**：

```json
{"items": [{"target_type": "function", "target_id": 8, "label_type": "affected"}]}
```

**流程**：

```
1. ensure_member + 访客拦截
2. 校验 analysis 属该 project（不属 → 404 INCREMENTAL_ANALYSIS_NOT_FOUND）
3. 标签校验：只允许 changed / affected
   （unchanged 默认不纳入；new 无基线 id）
   → 非法 → 400 INVALID_IMPACT_REVIEW
4. 复用 apply.resolve_revision(session, ...) 拿 revision_id
   （复用而非新建 —— 避免产生游离快照）
5. 复用 apply.write_labels(session, ..., targets=[LabelableTarget...],
                            analysis=analysis, actor=actor)
   → 同时写 baseline_labels + incremental_labels 映射
   → 目标已归档 → 记入 skipped_missing，不报错
   → 撞 uk_blabels_active → 既有 DuplicateLabel（SAVEPOINT 兜底）
6. write_audit("incremental.impact.review", ...)
7. commit → {"reviewed_count": N, "skipped_missing": M}
```

**新增错误码**：`INVALID_IMPACT_REVIEW`（400）。

**幂等性**：同一目标重复评审 → `write_labels` 撞 `uk_blabels_active` →
`DuplicateLabel`（既有 409 语义）。**不静默成功**（与 12.5 期「采纳幂等」不同，
因为评审回写会改基线状态，重复写应报错让用户知道）。

### 5.6 `POST /analyses/{analysis_id}/settle`（新增，结清限管理员）

**权限**：**结清限管理员** —— 后端使用 `ensure_admin` 鉴权；
非管理员请求返回 403 `NOT_PROJECT_ADMIN`；项目已归档返回 409 `PROJECT_ARCHIVED`。
前端【结清本轮变更】按钮同样只对管理员渲染。

**流程**：

```
1. ensure_admin
2. 归档本轮结论：
   UPDATE incremental_conclusions SET status='archived'
     WHERE analysis_id = ? AND status = 'active'
   ⚠️ 不 DELETE
3. 逻辑清除本轮回写的基线标签：
   目标集 = IncrementalLabel JOIN BaselineLabel
            WHERE IncrementalLabel.analysis_id = ?
              AND BaselineLabel.status = 'active'
   逐条走 baseline_service.clear_label(..., clear_reason='requirement_done')
   ⚠️ 标签行不删，只置 cleared（复用既有机制）
   ⚠️ 只清「有 incremental_labels 映射」的 —— 不碰人工/审核来源的标签
4. write_audit("incremental.impact.settle", after_data={批次标识})
5. commit → {"archived_conclusions": N, "cleared_labels": M}
```

**幂等性**：结清两次 → 第二次 `archived_conclusions=0`、`cleared_labels=0`，
**返回 200 不报错**（结清是幂等的收尾动作，第二次是空操作）。

**结清不动草稿**：草稿是「待人工决定的新实体」，与「本轮差异标记」是两回事。
草稿由用户单独采纳或丢弃。

### 5.7 错误码汇总

| 码 | HTTP | 场景 | 来源 |
|---|---|---|---|
| `GUEST_NOT_ALLOWED` | 403 | 访客访问任一波及分析端点（**8 个**） | **本期新增** |
| `INVALID_IMPACT_REVIEW` | 400 | 评审标签非法（如 `unchanged`/`new`） | **本期新增** |
| `NEW_DRAFT_NOT_FOUND` | 404 | 草稿不存在或不属该项目 | **本期新增** |
| `NEW_DRAFT_NOT_EDITABLE` | 409 | 草稿已采纳/已丢弃，不可改 | **本期新增** |
| `NEW_DRAFT_DUPLICATE` | 409 | 采纳时同名实体已存在 | **本期新增** |
| `INCREMENTAL_ANALYSIS_NOT_FOUND` | 404 | 分析不存在或不属该项目 | 既有 |
| `NOT_PROJECT_ADMIN` | 403 | 非管理员调结清 | 既有 |
| `PROJECT_ARCHIVED` | 409 | 归档项目调结清 | 既有 |
| `NOT_PROJECT_MEMBER` | 403 | 非成员 | 既有 |
| `DUPLICATE_LABEL` | 409 | 评审回写撞同键生效标签 | 既有 |

**前端文案**（`web/src/api/client.ts` 的 `CODE_TEXT`，按期分段注释）：

```
'GUEST_NOT_ALLOWED': '访客无权查看变更波及分析',
'INVALID_IMPACT_REVIEW': '评审标签只允许变更或受影响',
'NEW_DRAFT_NOT_FOUND': '新增草稿不存在或已被删除',
'NEW_DRAFT_NOT_EDITABLE': '该新增草稿已处理，不能再修改',
'NEW_DRAFT_DUPLICATE': '同名实体已存在，请先在草稿上调整名称',
```

---

## 6. 前端

### 6.1 抽屉改 Tabs（`ProjectIncrementalDrawer.tsx` 改动）

**当前结构**（F16）：`Descriptions` + `Space` 纵向堆叠
（结论表 [:186-195](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L186-L195)
→ 丢弃明细 [:198-215](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L198-L215)
→ `IncrementalSecondPass` [:217-222](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L217-L222)
→ `IncrementalApply` [:224-229](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L224-L229)）。

**改造后**：

```
┌ 分析记录 #42 ────────────────────────────────────────┐
│ [结论总览] [变更波及分析]                            │  ← antd Tabs
├─────────────────────────────────────────────────────┤
│ Tab1 结论总览：                                     │
│   Descriptions（状态/模板/章节数…，不变）            │
│   【本次变更实体清单】（新增，独立分页）              │
│     ▸ 已识别变更实体                                │
│       功能/流程 | 标签 | 章节 | 置信度 | 理由          │
│     ▸ 待处理新增草稿                                │
│       名称 | 类型 | 标签 | 章节 | [改名][改章节]       │
│       [改标签][采纳进基线][丢弃]                      │
│   局部结论表 / 丢弃明细 / 第二遍 / 产出（原样保留）    │
├─────────────────────────────────────────────────────┤
│ Tab2 变更波及分析：<IncrementalImpactPanel />        │
└─────────────────────────────────────────────────────┘
```

**「变更实体清单」放在 Tab1 而不是只放 Tab2 的理由**：
用户的要求是「增量分析主结论页，**独立展示**本次分析识别出的变更基线实体清单」，
「变更波及分析 Tab 是在此基础上进一步做图谱波及扩散分析」——
两者是**先后关系**，清单在前、扩散在后。

**`Descriptions` 放哪**：保持在 Tab1 顶部（它是分析元信息，不是实体清单）。

**草稿区放在同一区内的独立分组**：草稿是「本次识别出的新增实体」的一部分，
但它的**操作路径不同**（编辑 / 采纳 / 丢弃，而非评审回写），
所以用子标题或 `Collapse` 分组隔开。

### 6.2 波及分析面板（`IncrementalImpactPanel.tsx` 新建）

```
┌ 变更波及分析 ──────────────────────────────────────┐
│ [选择章节 ▾ 树形多选] 跳数上限:[3▾] [☑ 含历史分析]  │
│ 种子：结论 3 个 · 草稿 1 个 · 手动补充 1 个          │
├─ 【章节链路区】───────────────────────────────────┤
│ ▾ 2.1 登录流程【变更源】                            │
│    └─第1跳 3 支付回调【波及】 引用 0.85 [强]        │
│       └─第2跳 3.1 退款流程【波及】 依赖 0.80 [中]    │
│          └─第3跳 5 订单对账【波及】 引用 0.90 [弱]  │
├─ 【受影响实体清单】───────────────────────────────┤
│ ☐ 支付回调  | 变更   | 0.68 [中] | 2.1→3      | 结论通道 │
│ ☐ 退款发起  | 受影响 | 0.61 [中] | 2.1→3→3.1  | 结论通道 │
│ ☐ 订单对账  | 未变更 | 0.55 [弱] | …           | 归属兜底 │
│  [评审通过(N)] [忽略(N)] [清空选择]                │
└─────────────────────────────────────────────────────┘
```

**章节链路区**：用 antd `Collapse`，每条路径一个折叠项，
标题是「种子章节 → 终点章节」，内容是逐跳明细（边类型 / 置信度 / 理由）。
同章节多条分支分开展示（每条路径一个折叠项）。

**受影响实体清单区**：`ImpactEntityTable.tsx`，
`rowSelection` + 批量按钮（照 `ChapterLinkDrawer` 范式）。

**「未变更」实体默认不勾选**：`getCheckboxProps` 对 `label_type='unchanged'` 返回 `disabled: true`，
但行**可见**（用户要知道图谱带出了什么）。

**种子多选树**：antd `Tree checkable`（照 `BaselineReviewDrawer.tsx:320-344` 范式），
数据源 `listChapters`（F13，增量分析侧首次使用），
树数据从嵌套结构转换（`chapterNodes.tsx` 是自绘组件，不能直接用勾选）。

**章节树选择器抽成小组件**：草稿面板的【改归属章节】也要选章节 →
**`ChapterPicker.tsx` 单独抽出**（单选 / 多选两种模式），两处复用。

### 6.3 `ImpactEntityTable.tsx`（新建）

**列**：选择 | 基线名称 | 实体标签 | 置信度 | 溯源章节路径 | 来源通道 | 操作（忽略）

**批量操作范式**（照抄 [ChapterLinkDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ChapterLinkDrawer.tsx#L170-L173) + [:#L320-L339](file:///d:/aitest_copilot/web/src/pages/ChapterLinkDrawer.tsx#L320-L339)）：
`rowSelection` + 「评审通过(N)」/「忽略(N)」/「清空选择」。

**「忽略」行为**：仅前端把该行移出待评审列表（不落库，§3.4）。

### 6.4 草稿面板（`NewDraftPanel.tsx` 新建）

```
┌ 待处理新增草稿（3） ─────────────────────────────┐
│ ☐ 退款审核 | 功能 | 新增 | 2.1 登录流程 | 0.70     │
│   来源：第一遍识别 · 理由：章节提到「退款审核」…    │
│   疑似对应已有实体：功能 #30                       │
│                              [编辑][采纳][丢弃]   │
│ ☐ 短信验证 | 功能点 | 新增 | （未指定章节）          │
│   来源：第二遍识别 · 理由：模型报告新增功能点…      │
│                              [编辑][采纳][丢弃]   │
│  [批量采纳(N)] [批量丢弃(N)] [清空选择]            │
└────────────────────────────────────────────────────┘
```

**列**：选择 | 名称 | 类型 | 标签 | 归属章节 | 置信度 | 来源 | 操作（编辑 / 采纳 / 丢弃）

**编辑交互**：`Modal` 表单（照 `ChapterLinkDetailModal.tsx` 范式），含四个字段：
- **名称**（Input）
- **描述**（TextArea）
- **归属章节**（`ChapterPicker` 章节树单选）
- **标签**（Select：`new`/`changed`/`affected`/`unchanged`）

**「采纳进基线」**：先弹父级选择（功能→模块 / 功能点→功能），再调 `adopt` 接口。
成功后该行从「待处理」列表移除（草稿变 `adopted`）。

**「丢弃」**：二次确认 → 调 `skip`。

**空态**：「本次分析未识别出新增基线实体。」

### 6.5 结清按钮（`ProjectBaselineManagementTab.tsx` 改动）

**位置**：基线管理 Tab 内，**仅 `canManage`（项目管理员）可见**。
点击前弹 `Popconfirm` 二次确认（「将归档本轮增量结论并清除本轮回写的基线标签，确认？」）。

**为什么放基线管理页**：用户明确「入口：基线管理界面」——
结清是**基线维护动作**，不是分析动作。

### 6.6 其他前端改动

| 文件 | 改动 |
|---|---|
| `web/src/api/index.ts` | 新增 `fetchIncrementalImpact` / `fetchChangedEntities` / `reviewImpactEntities` / `settleIncrementalRound` / `fetchNewDrafts` / `updateNewDraft` / `adoptNewDraft` / `skipNewDraft` + 8 个类型 |
| `web/src/pages/incrementalMeta.tsx` | 新增 `IMPACT_SEED_SOURCE_META`、`IMPACT_ENTITY_SOURCE_META`、`STRENGTH_META`、`NEW_DRAFT_SOURCE_META`、`NEW_DRAFT_STATUS_META`、`NEW_DRAFT_ENTITY_META` |
| `web/src/api/client.ts` | `CODE_TEXT` 加 5 个错误码（按期分段注释） |
| `web/src/pages/ChapterPicker.tsx` | **新建**：章节树选择器（草稿改章节 + 手动选种子两处复用） |

**枚举中文映射**（`incrementalMeta.tsx` 已有 `LABEL_META` 覆盖四标签，
`labelTag()` 在 :104-107 —— **直接复用，不改**）：

```tsx
export const IMPACT_SEED_SOURCE_META = {
  analysis: '变更源',
  draft: '新增草稿',
  manual: '手动补充',
  history: '历史合并',
}
export const IMPACT_ENTITY_SOURCE_META = {
  conclusions: '结论通道',
  fallback: '归属兜底通道',
}
export const STRENGTH_META = {
  strong: '强',
  medium: '中',
  weak: '弱',
}
export const NEW_DRAFT_SOURCE_META = {
  first_pass: '第一遍识别',
  second_pass: '第二遍识别',
}
export const NEW_DRAFT_STATUS_META = {
  pending: '待处理',
  adopted: '已采纳',
  skipped: '已丢弃',
}
export const NEW_DRAFT_ENTITY_META = {
  function: '功能',
  feature_point: '功能点',
  process_scenario: '流程场景',
}
```

**标签释义的 tooltip**：实体标签列与草稿标签列都加 `Tooltip`，
内容用 §3.2 的四行释义。

### 6.7 `data-testid` 清单

| testid | 说明 |
|---|---|
| `incremental-drawer-tabs` | Tabs 容器 |
| `incremental-tab-overview` | Tab1 标签 |
| `incremental-tab-impact` | Tab2 标签 |
| `incremental-changed-entities` | 变更实体清单区 |
| `new-draft-section` | 草稿区容器 |
| `new-draft-table` | 草稿表格 |
| `new-draft-row-{id}` | 草稿行 |
| `new-draft-edit-btn-{id}` | 编辑（改名/改章节/改标签） |
| `new-draft-adopt-btn-{id}` | 采纳进基线 |
| `new-draft-skip-btn-{id}` | 丢弃 |
| `new-draft-batch-adopt-btn` | 批量采纳 |
| `new-draft-edit-modal` | 编辑弹窗 |
| `new-draft-chapter-picker` | 归属章节选择器 |
| `impact-panel` | 波及分析面板容器 |
| `impact-chapter-tree` | 章节多选树 |
| `impact-hops-select` | 跳数上限选择器 |
| `impact-history-switch` | 含历史分析开关 |
| `impact-paths-section` | 章节链路区 |
| `impact-paths-collapse` | 链路折叠面板 |
| `impact-entities-section` | 受影响实体区 |
| `impact-entity-table` | 实体表格 |
| `impact-entity-row-{targetType}-{targetId}` | 实体行 |
| `impact-review-btn` | 评审通过 |
| `impact-ignore-btn` | 忽略 |
| `impact-clear-selection-btn` | 清空选择 |
| `baseline-settle-btn` | 结清本轮变更 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单（3 类 7 个函数，需用户显式同意）

本项目红线（`specs/验证约定.md` §2 第 6 条）：
「严禁修改既有测试来强行通过……如果是老测试真的过期了，
**必须在回复中向用户显式说明原因，经用户同意后**才可修改测试期望值。」

本期**必须**改 3 类，逐条说明原因（**都不是为了让代码通过而改**，
而是本期 spec 明确改变了契约）：

| # | 位置 | 现状 | 为什么过期 | 改成 |
|---|---|---|---|---|
| 1 | `tests/incremental/test_discards.py::test_ac_80_new_label_discarded`（:64-100，已更名 `test_ac_316_new_label_goes_to_draft`） | 断言 `label_type='new'` 被丢弃：`dropped_new_count==1`、`discarded[0].code=='INCREMENTAL_LABEL_NEW_DROPPED'`、结论表为空 | 本期**明确要改 `new` 的处理**（D17）：不再丢弃，进草稿表 | 断言：`dropped_new_count==0`、`discarded` 里无 `new`、**草稿表新增 1 行**（含 `suspected_target_id` / `suspected_target_type` / `source='first_pass'`） |
| 2 | `tests/incremental/test_models.py::test_conclusion_unique_per_target`（:184-194） | 断言插入重复结论行时撞 `uk_iconclusions_unique`（1062） | 本期**明确要改唯一键**（加 `status` 列），spec §4.2 已声明 | 断言仍然撞 `uk_iconclusions_unique`（**约束名不变**），但需补一行：同一结论用**不同 `status`** 可共存（证明新键含 `status`） |
| 3 | 迁移 head 断言（5 处：`test_structured_description.py:86-91`、`test_migration.py:212-217`、`test_chapter_link_migration.py:46-51`、`test_chapter_link_review_migration.py:152-157`、新增 `test_new_drafts_migration.py`） | 断言 head == `0032` | 本期加迁移 `0033` + `0034` | 全部断言 head == `0034` |

> **合计**：3 类断言、**10 个测试函数**（唯一键 1 + head 断言分散在 **5 个文件** + `new` 改道连带 4 个，见下方补充）。
> head 断言的改动内容**只有那一行**（`"0032"` → `"0034"`），断言强度不变。

> **补充（2026-12-03 · T191 实跑发现，已报备并经用户同意）**：
> 上表第 1 条之外，还有 **3 个测试函数**隐式依赖「`new` 进 `discarded`」，
> T191 改道后必然变红，按**最小改法**同步调整（断言意图不变，只把「被丢弃」换成「进草稿」）：
> - `test_match_guard.py::test_new_label_still_wins_over_guards`：仍锁「new 判定先于三条防呆」
> - `test_llm_json_fallback.py::test_ac_120_first_pass_discards_still_work`
>   → 更名 `test_ac_120_first_pass_judgement_still_works`
> - `test_conclusion_target_name.py::_mixed_payloads`：第二章造数从 `new` 换成
>   「章节未涉及…」触发的防呆丢弃（目标仍真实存在），AC-288 断言本身不动

### 7.2 逐条核对：既有断言是否受影响

| # | 既有测试 | 受影响？ | 为什么（不）破 |
|---|---|---|---|
| 1 | `tests/incremental/test_models.py::test_conclusion_check_constraints`（:197-212） | **不受影响** | 本期**不改** `ck_iconclusions_label_type` / `ck_iconclusions_target_type`，只加新列与新 CHECK |
| 2 | `tests/incremental/test_models.py::test_conclusions_cascade_with_analysis` | **不受影响** | 外键与级联行为零改动 |
| 3 | `tests/incremental/test_chapter_link_review_propagation.py`（5 条） | **不受影响** | `second_pass.py` 的 `propagate_impacts` 零改动，一跳传播行为完全不变 |
| 4 | `tests/incremental/test_second_pass_*.py` | **大部分不受影响** | `propagate_impacts` 与 `_parse_payload` 零改动；只有 `new_points` 的**采集点**变了（落草稿表），既有 `new` 冲突断言仍成立（既有冲突机制保留） |
| 5 | `tests/incremental/test_apply_*.py` | **不受影响** | `apply.py` 零改动（本期只**调用**它） |
| 6 | `tests/e2e/test_incremental_second_pass_ui.py` | **不受影响** | `possible_impact` 语义、`IncrementalSecondPass.tsx` 均零改动 |
| 7 | `tests/e2e/test_chapter_link_review_ui.py` | **不受影响** | 引用图抽屉零改动 |
| 8 | `tests/incremental/test_discards.py::test_ac_80_new_label_discarded`（已更名 `test_ac_316_new_label_goes_to_draft`） | **受影响** | 已列入 §7.1 第 1 条 —— 本期明确要改 `new` 的处理；另有 3 处隐式依赖见 §7.1 补充 |
| 9 | `tests/incremental/test_discards.py` 的**其余**用例（越界丢弃等） | **不受影响** | 「越界丢弃」语义零改动（D19） |
| 10 | `tests/e2e/support.py:293` 的注释提到 `uk_iconclusions_unique` 四列 | **受影响（仅注释）** | 该处是 e2e 造数脚本的注释；造数逻辑仍可运行（新键是它的超集），但**注释需更新**为五列 |
| 11 | `tests/common/test_audit_coverage.py` 的 `SCENARIOS` | **需新增** | 新增**三个** action 必须登记，否则审计覆盖清单缺项（`specs/验证约定.md` 硬约定 12） |
| 12 | `tests/process_baselines/test_deferred_features.py` 的 openapi 路径断言 | **不受影响** | 该文件只检查**特定路径不存在**，不检查路径总数；本期新增的是**新路径** |
| 13 | `tests/incremental/test_models.py` 的列集合断言 | **需确认** | 勘察未发现对 `incremental_conclusions` 列集合的「恰好 N 列」断言；T193 实现时先跑一遍确认，若存在则按 §7.1 纪律停下说明 |
| 14 | `tests/baselines/test_labels.py`（`label_type='new'` 打标） | **不受影响** | `baseline_labels.label_type` 的 CHECK 本就允许 `new`，本期不改该 CHECK |
| 15 | `tests/baselines/test_feature_point_trace.py`（`source_method='incremental_new'`） | **不受影响** | 该字段的写入路径本期才补上，既有断言仍成立 |

### 7.3 AC 清单（AC-301 ~ AC-323）

**AC-301 种子只含变更类章节**
> 给定一次成功分析的结论里有 `changed`、`affected`、`unchanged` 三种标签的章节，
> 当调用 `GET /impact` 时，则 `seeds` 里只出现 `changed` 与 `affected` 的章节，
> `unchanged` 章节不在种子里。

**AC-302 三跳可达**
> 给定种子章节经 3 条 approved 边可达第 3 跳章节，
> 当扫描时，则 `paths` 里存在 `hops=3` 的路径。

**AC-303 第四跳不可达**
> 给定种子章节经 4 条 approved 边可达第 4 跳章节，
> 当扫描时，则 `paths` 里**没有** `hops=4` 的路径，第 4 跳章节不出现在结果里。

**AC-304 环路切断**
> 给定 A→B→A 的环，当扫描时，则过程在第 3 层前停止，
> `paths` 里不出现 `hops≥3` 的路径，且不发生无限递归。

**AC-305 pending 边不参与**
> 给定一条 `status='pending'` 的 `references` 边，
> 当扫描时，则它不产生任何 `paths` 记录。

**AC-306 非传播型边不参与**
> 给定一条 `link_type='mentions_entity'` 的 approved 边，
> 当扫描时，则它不产生任何 `paths` 记录。

**AC-307 路径置信度连乘**
> 给定路径上的两条边置信度分别是 `0.85` 与 `0.80`，
> 当扫描时，则该路径的 `path_confidence` 是 `0.68`。

**AC-308 NULL 置信度视为中性**
> 给定一条 `confidence` 为 `NULL` 的 approved 边（人工边），
> 当扫描时，则该边不使路径置信度归零，
> 路径置信度等于其余边置信度的乘积。

**AC-309 强度分档**
> 给定路径置信度分别是 `0.85` / `0.68` / `0.49`，
> 当扫描时，则对应的 `strength` 分别是 `strong` / `medium` / `weak`。

**AC-310 双通道映射**
> 给定一个被分析过的章节（结论表有行）与一个未被分析过的章节（但基线实体有
> `source_chapter_id` 指向它），当扫描时，
> 则前者命中的实体 `source='conclusions'`，后者命中的实体 `source='fallback'`。

**AC-311 通道优先级**
> 给定同一个实体既在结论表里、又有基线实体的 `source_chapter_id` 指向同一章节，
> 当扫描时，则该实体只出现一次，且 `source='conclusions'`。

**AC-312 兜底通道标签为未变更**
> 给定一个只通过 `source_chapter_id` 命中的实体，
> 当扫描时，则它的 `label_type` 是 `unchanged`，
> 且前端该行的勾选框是禁用的。

**AC-313 访客拦截**
> 给定一个角色为 `guest` 的项目成员，
> 当他调用任一波及分析端点（**8 个**）时，则返回 403 `GUEST_NOT_ALLOWED`；
> 且前端不渲染【变更波及分析】Tab。

**AC-314 评审回写**
> 给定一个扫描出的 `affected` 实体，
> 当提交评审通过时，则 `baseline_labels` 新增一行 `label_type='affected'`，
> 且 `incremental_labels` 新增对应映射行（**不是游离标签**）。

**AC-315 结清**
> 给定一次已产出标签的分析，
> 当执行结清时，则该分析的 `incremental_conclusions` 行全部变为 `status='archived'`
> （**行仍在**，可查），本轮回写的 `baseline_labels` 行变为 `status='cleared'`
> （**行仍在**），人工来源的标签**不受影响**，且审计表有一条
> `incremental.impact.settle` 记录。

**AC-316 第一遍 `new` 不再丢弃，进草稿表**
> 给定第一遍的模型输出里有一条 `label_type='new'` 的结论，
> 当分析跑完时，则 `stats.discarded` 里**没有** `new` 的记录
> （`dropped_new_count == 0`），且 `baseline_new_drafts` 新增一行
> （`source='first_pass'`、`suspected_target_id` 指向该 `target_id`）。

**AC-317 第二遍 `new_points` 同时进草稿表**
> 给定第二遍的模型返回了 `new_points`，
> 当第二遍跑完时，则 `baseline_new_drafts` 新增一行（`source='second_pass'`），
> 且既有的 `incremental_conflicts` 里 `conflict_type='new'` 的行**仍然存在**。
> 该草稿的 `source_chapter_id` 为 **NULL**（F18），但 `document_id` /
> `document_version_id` **从归属分析记录继承**（§3.8.5）。
> 同名 `new_points` 只产**一条**草稿；第二遍重跑**不重复建**同名草稿。

**AC-318 草稿可完整手动调整**
> 给定一条 `status='pending'` 的草稿，
> 当依次修改名称、描述、归属章节、标签时，则四个字段都被持久化；
> 当修改已 `adopted` 或 `skipped` 的草稿时，则返回 409 `NEW_DRAFT_NOT_EDITABLE`。

**AC-319 草稿采纳生成基线实体并写 `incremental_new`**
> 给定一条 `entity_type='function'` 的待处理草稿，
> 当采纳时，则 `baseline_functions` 新增一行，
> 且该行 `source_method='incremental_new'`、`source_analysis_id` 指向本次分析、
> `source_chapter_id` 是**人工改过的那个章节**；
> 同时 `baseline_labels` 新增一行 `label_type='new'`（带 `source_analysis_id`），
> 且 `incremental_labels` **没有**对应的映射行
> （写了会被重跑 `clear_previous` 清掉，且其 CHECK 只允许 `changed`/`affected`，见 §3.10）。

**AC-320 草稿采纳后有 `target_id`，已采纳不可再改**
> 给定一条已被采纳的草稿，
> 当查询基线实体时，则该实体有真实 `target_id`；
> 当再次编辑该草稿时，则返回 409 `NEW_DRAFT_NOT_EDITABLE`。

**AC-321 流程场景草稿采纳**
> 给定一条 `entity_type='process_scenario'` 的待处理草稿，
> 当采纳时，则 `process_baselines` 新增一行且 `source_method='incremental_new'`，
> 且**不产生** `baseline_labels` 行（流程基线无标签体系）。

**AC-322 草稿只当种子，不进实体清单**
> 给定一条待处理草稿且它的归属章节在图谱上有下游，
> 当扫描时，则该章节出现在 `seeds` 里（`source='draft'`），
> 但该草稿**不出现在** `entities` 列表里。

**AC-323 标签可间接溯源到原始文档**
> 给定一次评审回写产生的 `baseline_labels` 标签，
> 当通过它的 `source_analysis_id` 关联 `incremental_analyses` 时，
> 则能取到该分析的 `document_id`，从而溯源到原始文档；
> 且 `baseline_labels` 表**没有**新增 `source_document_id` 列（本期零迁移）。

### 7.4 空态文案（用户 2026-12-03 指定，三条固定文案）

| 场景 | 文案 |
|---|---|
| 无变更种子 | 「本次增量分析未找到包含new/changed/affected基线实体的章节，无法执行变更波及分析」 |
| 无基线资产 | 「当前项目暂无基线功能/流程资产，无法映射受影响实体」 |
| 扫描无波及结果 | 「图谱扩散扫描完成，未找到关联波及章节与基线实体」 |
| 未选种子（手动模式） | 「请勾选要探测的章节。」 |
| 无新增草稿 | 「本次分析未识别出新增基线实体。」 |

> **无变更种子 vs 无基线资产的判定顺序**：先判基线资产（项目有没有 `active` 的功能/功能点），
> 再判种子。前者为空时提示「无基线资产」——因为连种子从哪来都没有。

---

## 8. 非功能

- **实时性**：单次扫描 ≤ 3 跳、每跳一次邻接表查询 + 一次章节集合查询，
  章节集合用 `IN` 批量取（**不做 N+1**）。3 跳闭包在稠密图上的规模由
  「全局 visited + 每实体只留最高置信路径」双重收敛。
- **幂等**：
  - 扫描接口：天然幂等（只读）；
  - 评审回写：**不幂等**——重复评审同一目标撞 `uk_blabels_active` → 409 `DUPLICATE_LABEL`
    （评审会改基线状态，静默成功会掩盖问题）；
  - 草稿编辑：幂等（同样的值写两次无副作用）；
  - 草稿采纳：**不幂等**——重复采纳会创建重复实体 → 409 `NEW_DRAFT_NOT_EDITABLE`；
  - 草稿丢弃：**幂等**——已跳过再跳返回 200 空操作；
  - 结清：**幂等**——第二次是空操作，返回 200。
- **可追溯**：评审、结清、草稿采纳都写审计（`incremental.impact.review` /
  `incremental.impact.settle` / `baseline.new_draft.adopt`）；
  评审回写的标签有 `source_analysis_id` + `incremental_labels` 双向映射；
  草稿采纳的标签只有 `source_analysis_id`（无映射行，见 §3.10 裁决），
  溯源走 `source_analysis_id` → `incremental_analyses.document_id`；
  草稿有 `source` / `confidence` / `rationale` / `suspected_target_*`；
  结清批次标识在审计 `after_data`。
- **零真实 socket**：本期不调模型；测试不产生任何网络请求。
- **数据量安全**：`max_hops` 钳制 1~3；`page_size` 上限 200（与既有端点一致）。
- **事务一致性**：审计与业务同一事务（复用 `write_audit` 的 add+flush 语义）。

---

## 9. 依赖与影响

### 9.1 上游 schema 改动声明（本期新建 1 表 + 改 1 表）

| 位置 | 改动 | 为什么 |
|---|---|---|
| `app/models/baseline_new_drafts.py` | **新建**：草稿表 ORM | 承载「还没进基线的新实体」 |
| `migrations/versions/0033_new_drafts.py` | **新建**：建表 + 索引 | 数据层迁移 |
| `app/models/incremental.py` | 加 `status` 列 + `ck_iconclusions_status` + 改 `uk_iconclusions_unique` | 支撑「归档而不删除」 |
| `migrations/versions/0034_incremental_conclusion_archive.py` | 加列 + 改键 + CHECK | 数据层迁移 |
| `app/baselines/new_drafts.py` | **新建**：草稿服务层（CRUD + 采纳） | 本期核心 |
| `app/incremental/engine.py` | `NEW_DROPPED` 分支改道草稿表 | `new` 不再丢弃 |
| `app/incremental/service.py` | 落草稿 + `stats` 计数调整 | 承接草稿落库 |
| `app/incremental/second_pass.py` | `new_points` 同时落草稿表 | 第二处 new 收口 |
| `app/incremental/impact.py` | **新建**：两阶段扫描引擎 | 本期核心 |
| `app/incremental/impact_router.py` | **新建**：8 个端点 | 本期核心 |
| `app/incremental/schemas.py` | 追加 Pydantic schema | 契约（不改既有） |
| `app/common/errors.py` | 新增 5 个错误码类 | 访客拦截 + 评审校验 + 草稿（不改既有码） |
| `app/main.py` | 加一行 `include_router` | 路由挂载 |
| `app/incremental/apply.py` | **零改动**（被调用） | 复用产出段 |
| `web/src/pages/IncrementalImpactPanel.tsx` | **新建** | 前端核心 |
| `web/src/pages/ImpactEntityTable.tsx` | **新建** | 前端核心 |
| `web/src/pages/NewDraftPanel.tsx` | **新建** | 草稿面板 |
| `web/src/pages/ChapterPicker.tsx` | **新建** | 章节树选择器（两处复用） |
| `web/src/pages/ProjectIncrementalDrawer.tsx` | 改 Tabs + 变更实体清单区 + 草稿区 | 入口 |
| `web/src/pages/ProjectBaselineManagementTab.tsx` | 加结清按钮 | 结清入口 |
| `web/src/api/index.ts` | 加 8 个函数 + 类型 | API 客户端 |
| `web/src/pages/incrementalMeta.tsx` | 加 6 个映射 | 枚举中文 |
| `web/src/api/client.ts` | 加 5 个错误码文案 | 错误码中文 |
| `tests/common/test_audit_coverage.py` | `SCENARIOS` 加 3 项 | 审计覆盖（硬约定 12） |

### 9.2 `baseline_labels` 溯源缺口（本期方案 A：零迁移）

**缺口事实**：评审回写产生的 `baseline_labels` 记录**仅携带 `source_analysis_id`**，
**没有直接存储 `source_document_id`**。

对比：`baseline_functions` / `baseline_feature_points` / `process_baselines`
这三张实体表**都有** `source_document_id` 列（见 [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L129-L130)
与 [process_baseline.py](file:///d:/aitest_copilot/app/models/process_baseline.py#L109-L110)），
但 `baseline_labels` 表**没有**（[baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L276-L303)
只有 `source_analysis_id`）。

**本期裁决：方案 A（零迁移）——标签溯源文档采用间接一跳。**

```
baseline_labels.source_analysis_id
        ↓（一跳）
incremental_analyses.document_id
        ↓
documents.id → 文档标识（接口 / 前端通过该关联拼接文档来源信息）
```

**具体口径**：
- **本期不新增 `baseline_labels` 表字段**；
- **本期不增加额外迁移**（`0033` / `0034` 之外零迁移）；
- 接口与前端在需要展示标签的文档来源时，
  **通过 `source_analysis_id` 关联 `incremental_analyses.document_id`** 取到文档标识，
  再拼接出文档来源信息（文档名 / 版本号）。

**为什么选方案 A**：
| 方案 | 说明 | 结论 |
|---|---|---|
| **A. 间接一跳，零迁移** | 用 `source_analysis_id` → `incremental_analyses.document_id` 关联 | ✅ **采纳** |
| B. `baseline_labels` 加 `source_document_id` 列 | 直连，但要改既有表 + 加迁移 | ❌ 本期不做 |
| C. 不提供标签的文档溯源 | 最省事，但用户看不到「这条标签来自哪份文档」 | ❌ 溯源是既有能力，不该退化 |

**为什么 B 不做**：`baseline_labels` 是 04 期的核心表，
加列会牵动 `active_key` 生成列与 `uk_blabels_active` 唯一索引的表达式，
并打断 04–09 的一批既有断言；本期的主线是「波及分析 + new 草稿」，
不在这里扩大 schema 改动面。

**实现落点**：读取标签时**按需关联**——只在需要展示文档来源的接口里
（比如「变更实体清单」「本次产出的标签」）联查 `incremental_analyses`，
不在标签写入路径上做额外工作（写入时 `source_analysis_id` 已经由
`apply.write_labels` 写好）。

**不影响功能基线实体的溯源**：实体表（`baseline_functions` 等）本身就有
`source_document_id`，草稿采纳时**直接写入**（§3.10），不需要间接推导。

### 9.3 零改动清单（一个字节都不许动）

- `app/incremental/second_pass.py` 的 `propagate_impacts`（一跳传播 + 边过滤口径）
- `app/incremental/apply.py`（产出段，只被调用）
- `app/incremental/context.py`（清单渲染与目标索引）
- `app/incremental/link_analyze.py`（12 期 AI 引擎）
- `app/incremental/router.py`（既有 10 个端点）
- `app/incremental/links_router.py`（既有 8 个端点）
- `app/baselines/service.py`（标签逻辑清除、标签打标，只被调用）
- `app/baselines/constants.py`（`CLEAR_REASONS` / `LABEL_TYPES`）
- `app/baselines/approval.py`（生效集合）
- `app/process_baselines/`（整个目录，只被调用）
- `app/models/chapter_link.py`（引用边表）
- `app/models/baseline.py`（基线四张表 + `baseline_labels`）
- `app/models/document.py`（章节与文档表）
- `app/models/process_baseline.py`（流程基线四张表）
- `app/llm/mock.py`（既有六个分支行为不变，12 期红线）
- `app/documents/`（整个文档模块）
- `web/package.json`（不引入新依赖）
- `web/src/pages/ChapterLinkDrawer.tsx`（引用图抽屉）
- `web/src/pages/baselineSourceTrace.ts`（来源气泡已支持 `incremental_new`，只等有数据）

---

## 10. 风险与规避

| 风险 | 影响 | 规避 |
|---|---|---|
| 改唯一键影响既有重跑 | 分析重跑撞 1062 | 新键是旧键的**超集**（加了 `status`）；`status` 默认 `'active'`，存量行不变；重跑是「先删后插」（`service.py`），实测验证（AC-302~304 覆盖） |
| `downgrade` 时已有 archived 行 | 退回 4 列键撞 1062 | 迁移文件里 downgrade **先删 archived 行**并写显式警告注释（照 `0028` 先例） |
| 评审回写产生游离标签 | 标签越积越多，清不掉 | 强制走 `apply.write_labels`（写 `incremental_labels` 映射），AC-314 专门验证 |
| 标签撞 `uk_blabels_active` | 评审报 500 | `write_labels` 内置 SAVEPOINT + 既有 `DuplicateLabel`（409） |
| 结清误清人工标签 | 基线数据丢失 | 只清「有 `incremental_labels` 映射且 `analysis_id` 匹配」的标签；AC-315 验证人工标签不受影响 |
| `source_chapter_id` 兜底引入跨版本实体 | 清单串味 | 强制 `source_version_id == version_id`；历史数据该列为 NULL 时**不过滤**（需在实现时确认口径，见 plan.md 假设 A1） |
| 3 跳在稠密图上爆炸 | 响应过大、慢 | `max_hops` 钳制 1~3；**全局** visited 断环；每实体只留最高置信路径 |
| 规则边 0.80 连乘 3 跳 = 0.51 | 置信度普遍偏低 | 这是**真实语义**（3 跳确实弱）；用强/中/弱分档呈现，避免裸数字误导 |
| `new` 实体无基线 id | 评审回写无法打标 | 本期明确不支持对 `new` 评审（§3.4）；它走**草稿采纳**路径 |
| **改 `NEW_DROPPED` 语义破既有测试** | 4 个函数的断言失败（`test_ac_80` + 3 处隐式依赖） | 均**先报备、经用户同意**后改；断言从「被丢弃」改成「进草稿表」，语义意图不变（§7.1 第 1 条 + 补充） |
| **`dropped_new_count` 归零影响前端显示** | 分析详情的统计变化 | 该字段在 `stats` 里是可选的，前端 `?? 0` 兜底已有 |
| **草稿采纳撞同名实体** | 409 挡住用户 | 明确报错 `NEW_DRAFT_DUPLICATE`，提示先在草稿上改名称 |
| **草稿改章节后图谱位置变了** | 用户预期落空 | 草稿编辑面板**实时显示**该章节在图谱中的位置，改完可立即重扫 |
| **流程场景无标签落点** | 用户以为标签丢了 | 草稿行保留标签（`status='adopted'` 可查）；「流程基线标签体系」登记为后续期 |
| **`incremental_new` 写入触发既有 UI 断言** | 来源气泡变化 | 12.8 期的气泡逻辑**已支持**该值（只等有数据），e2e 造过 `incremental_new` 数据（`test_baseline_ui_polish_ui.py:362`） |
| 访客拦截遗漏某个端点 | 越权 | **8 个**端点走**同一个**拦截辅助函数；AC-313 + e2e 覆盖 |
| 结论表 200 条上限 | 变更实体清单不全 | 新端点独立分页（F14），不复用那个数组 |
| 「已生效」的判定与 12.5 期不一致 | 两处口径漂移 | 直接复用 `second_pass.py:177-189` 的查询条件（照抄，不重新发明） |

---

## 11. 后续期（明确不在本期）

| 能力 | 说明 |
|---|---|
| **流程基线的标签体系** | 本期流程场景的 `changed`/`affected` 只存在草稿行上；基线里没有落点（§3.9）。做它必须扩 `baseline_labels.target_type` 的 CHECK 或给流程基线独立建标签表——独立成期 |
| 力导向图谱可视化 | 需引入布局库（破「不引入新前端依赖」红线）；本期做链路折叠 + 清单 |
| 解析阶段自动产出章节关联 | 13 期提示词里的缺口 3，与本期主题无关 |
| 章节「关键实体」属性 | 需动 `document_chapters` 表结构，独立成期 |
| 按章节筛选候选（12.10 遗留①） | 真实数据 66 条目标已触发截断，**很迫切**，但与本期正交 |
| 引用图改逐章 / 分块调用（12.10 遗留②） | 与本期正交 |
| 波及结果导出 | 评审后导出回归测试点清单（下一期自然延伸） |
| 结清批次的独立管理页 | 本期只写审计，不建迭代批次表 |
| 草稿的批量编辑 | 本期草稿支持批量采纳/丢弃，但**不支持批量改名/改章节**（逐条编辑更安全） |
