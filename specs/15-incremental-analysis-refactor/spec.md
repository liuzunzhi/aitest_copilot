# 15 期 · 增量分析终局重构（基线精准比对 + 图扩散 + 防呆匹配闭环）· 规格

> 对齐需求：用户 2026-12-11 提出「体验了一下增量分析，发现只是对 13 期 2 个 tab 界面简单的拼接在一起，我们需要对【增量分析】模块做一次终极重构」，并要求引入「基线精准比对 + 图扩散 + 防呆匹配」的闭环逻辑。
> 整体方案（V2.0，含终局 UI 线框图）：`.trae/documents/15-incremental-analysis-refactor.md`。
> 上游：05 增量分析 → 12.10 匹配修复 → 13 波及分析 → 13.5 波及 UX → 14 章节引用图与扩散统一重构。
> 本文是**待 review 的规格**，**未写任何业务代码**。评审通过后才拆任务落地。
>
> **配套**：`plan.md`（技术裁决 + 降级方案）、`tasks.md`（T229 ~ T246）。
>
> **修订记录**：2026-12-11 第二版。依据评审意见修订了 4 个阻断级缺口与 14 个应修级问题——
> ① **C2 架构**（新链路仍用 `incremental_analyses`，不新建表，保住「零新建写路径」）；
> ② `llm_run_logs` CHECK 扩 `incremental_match`；
> ③ `MockProvider` 加 `[MATCH_SYSTEM]` 分支；
> ④ `scope-run` 改**异步 + 进度轮询**（复用 12.9 期 `app/common/progress.py`）；
> ⑤ 主表只含 `changed`/`affected`；⑥ 409 整批回滚；⑦ 唯一键去掉 `root_chapter_id`；
> ⑧ 访客整块不渲染；⑨ stats 加 `match_` 前缀；⑩ 配置键独立成 `match_config.py`；等等。
>
> **补记（2026-12-13，收官后追加）**：T229~T244 收官后，用户真实文档体验又提两批修复，登记为 **T245**（运行留痕补全 + 三按钮平铺 + 异步进度做实 + 左树独立滚动）与 **T246**（新增实体「按模块名采纳」）。本文同步补齐：迁移 `0038`（§4.1 / §4.5）、`run-logs` 端点口径（§5.6）、「按模块名采纳」业务规则（§5.7）、按钮链与契约数字（§6.3 / §7.1）。**AC 编号不新增**（验收并入 T245 / T246 的验收要点）。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | 建一条**全新的增量分析链路**：用户勾选章节 → 锚定生效基线做**行级文本 Diff** → 以勾选章节为根做**图谱双向扩散** → 调大模型做**防呆匹配** → 产出「新增 / 变更 / 受影响」三类 → 用户**确认后固化到基线**；配套一个**三层布局**的新页面（顶部按钮链 + 左侧可勾选章节树 + 右侧三大 Tab） |
| **病根** | ① 页面**臃肿**：一个抽屉里纵向平铺 8 块互不相干的内容；② 结果**没有统一主表**：变更/受影响在实体表、新增在草稿面板、局部结论在第三张表；③ 判定**不可信**：只有模型一句话，没有"基线原文 vs 文档新文"的可比对证据；④ **只读不写**：分析完还要跑第二遍裁决 + 点应用产出，链路长且概念多 |
| **架构裁决（C2）** | 新链路**仍用既有 `incremental_analyses` 表**（**不新建表**）。新增端点 `POST /match-analyses` **只建记录、不跑第一遍**，`template_id` 指向专属模板。**理由**：`incremental_labels.analysis_id` 与 `baseline_new_drafts.analysis_id` 都有外键指向 `incremental_analyses.id`——另建表会让 `apply.write_labels` / `adopt_draft` 全部撞外键，**"零新建写路径"与"表隔离"不可兼得**（详见 §1.4） |
| **后端接口改不改** | **改（纯新增）**：**新增 8 个端点**（1 建记录 + 5 分析 + 1 固化 + 1 运行留痕），另**复用 1 个既有端点**（草稿采纳）→ 前端共接 9 个。既有 22 个增量端点**零改动** |
| **表结构改不改** | **改**：两个迁移——`0037`：① 建 1 张新表 `incremental_match_results`；② `incremental_analyses` 加 1 列 `root_chapter_ids`；③ **扩 `llm_run_logs.task_type` 的 CHECK**（加 `incremental_match`）；④ 播种匹配模板。`0038`：① `incremental_match_results` 加 `target_module_name`；② `baseline_new_drafts` 加 `parent_module_name`（均为 T246 的「按模块名采纳」） |
| **既有代码动不动** | 既有 4 张增量结果表**零改动**；旧前端组件**仅一处兼容补丁**（过滤新链路记录，见 §5.4）；`graph_walk` 既有向下遍历语义**零改动**；`app/llm/mock.py` 与 `app/models/llm.py` **只加不改**（见 §2.2 第 16、17 条） |
| **写路径动不动** | **零新建写路径**：主表【应用变更】复用 `apply.write_labels`；Tab ②【采纳并写入基线】复用 `new_drafts.adopt_draft`。**既有 `errors.py` 零改动**（409 复用 `DuplicateLabel`） |
| **同步还是异步** | **异步**：`scope-run` 立即返回 `task_id`，后台线程跑匹配，前端轮询进度（复用 12.9 期 `app/common/progress.py`，**零新增基础设施**） |
| **词汇口径** | **全局废弃「评审回写」**：【应用变更 (N)】/【采纳并写入基线 (N)】，机制统称「**固化到基线**」。**本机制替代了 13 期需强依赖第二遍冲突裁决的旧流程** |
| **两个固化按钮** | **绝对不合并**：一个改已有实体状态、一个建全新实体，底层逻辑完全不同（§3.4） |
| **核心防御机制** | ① **上游扩散硬限 1~2 跳**（默认 1 跳）+ 四道防爆炸闸；② **Diff 超 2000 字降级为段落截取比对**（严禁强算字符级差异） |
| **AC 编号** | **AC-368 ~ AC-398**（14 期最后一号 AC-367） |
| **任务号** | **T229 ~ T246**（14 期收尾是 T228；T245 / T246 为收官后追加） |
| **迁移号** | **`0037` + `0038`**（本期开始前 head `0036`，收官后 head **`0038`**） |
| **裁决状态** | **九项已由用户于 2026-12-11 拍板定稿**（见 §3.0）。执行期不得再征询 |

---

## 1. 背景与问题

### 1.1 用户实际体验问题

| # | 用户原话（归纳） | 病根 |
|---|---|---|
| ① | 「只是对 13 期 2 个 tab 界面简单的拼接在一起」 | 14 期 D3 把双 Tab 拍平成单 Tab，于是"一屏看全"变成"一屏看八件事" |
| ② | 「页面臃肿」 | 单抽屉平铺 8 块 + 5 处提示条 |
| ③ | 「需要引入基线精准比对 + 图扩散 + 防呆匹配的闭环逻辑」 | 现有链路只有"章节局部结论"，没有"基线原文 vs 新文"的可比对证据 |
| ④ | 「增量分析不能只读不写」 | 分析完还要跑第二遍裁决 + 点应用产出，链路长、概念多 |

### 1.2 代码事实盘点

| # | 事实 | 位置 | 含义 |
|---|---|---|---|
| F1 | 详情抽屉宽 920，单 Tab 内**顺序平铺 8 个板块** | [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L283-L482) | 臃肿的直接来源——不是组件多，是**平铺** |
| F2 | 同一页里存在 **4 张语义重叠的表**：实体表、变更实体清单表、局部结论表、丢弃明细表 | 同上 L401-L465 | 用户分不清哪张是"最终结论" |
| F3 | 「新增」不在实体表里（`label_type` CHECK 不允许 `new`），只能走草稿面板 | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L260-L263) | 三类结果天然被拆成两处展示 |
| F4 | 判定理由列是 **Popover 悬浮**展示，列内单行省略 | [ImpactEntityTable.tsx](file:///d:/aitest_copilot/web/src/pages/ImpactEntityTable.tsx#L407-L484) | 长表格里悬浮内容一移开鼠标就消失，**不可读** |
| F5 | 章节树是**只读定位**的，无复选框（14 期 D3 删掉手动种子） | [ImpactChapterTree.tsx](file:///d:/aitest_copilot/web/src/pages/ImpactChapterTree.tsx#L150-L209) | 用户**无法表达"我只关心这几章"**的意图 |
| F6 | 页面共 **5 处提示**（引导条 / 实体表说明条 / 草稿计数条 / 树旁说明 / 截断告警） | 见 [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L287-L306) | 每处都在解释"这个表为什么没有某类数据"，是认知负担 |
| F7 | 第二遍裁决与产出直接平铺在正文底部 | [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L467-L480) | 高频动作（发起分析）被低频动作（裁决）挤到最下方 |
| F8 | 章节 diff 已存在且是**纯函数**（正文 SHA-256 指纹 + 标题路径匹配 + 六类判定） | [chapter_diff.py](file:///d:/aitest_copilot/app/incremental/chapter_diff.py) | 「基线精准比对」的**骨架已在**，但只到"变没变"，**没有行级 hunks** |
| F9 | 统一图遍历引擎已落地，支持 `global_visited` / `path_visited` 两种断环策略 | [graph_walk.py](file:///d:/aitest_copilot/app/incremental/graph_walk.py) | 「图扩散」的底座已在，但**只向下游**（`from → to`），缺**反向**（上游）遍历 |
| F10 | 12.10 期已落地通用防呆：`relation=none` / 否定式理由 / 引文对不上原文 → 丢弃 | [engine.py](file:///d:/aitest_copilot/app/incremental/engine.py#L358-L391) | 现有防呆是**通用兜底**，不是**业务匹配规则**——缺"兄弟认证方式算同一功能"这类业务语义 |
| F11 | 12.10 期已落地候选清单口径修复（`approved_entities` 语义）+ 清单规模可观测 | [context.py](file:///d:/aitest_copilot/app/incremental/context.py#L109-L126) | 候选清单可信，是"精准匹配"的前提 |
| F12 | 基线实体自带 `source_version_id` / `source_chapter_id` / `source_chapter_title` | [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L128-L140) | **旧文本的定位能力已经具备**——这是"锚定基线"的物理基础 |
| F13 | diff 基准版本的定位曾踩过"拿自己跟自己比"的坑 | [service.py](file:///d:/aitest_copilot/app/incremental/service.py#L549-L594) | 新链路的"旧文本"来源必须**换一套口径**，不能沿用 |
| F14 | 12.10 期曾发生事故：6 个无关章节全部被强行匹配到同一个目标 | [12.10 spec](file:///d:/aitest_copilot/specs/12.10-incremental-match-fix/spec.md#L43-L60) | "瞎认亲戚"是本项目**已被用户投诉过的真实事故**，新链路的防呆必须正面解决它 |
| F15 | 分析记录已绑两个图快照（`baseline_graph_snapshot_id` / `target_graph_snapshot_id`） | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L222-L239) | 图扩散可直接读快照，**可复现** |
| F16 | `baseline_new_drafts` 表已有 `entity_type` / `label_type` / `source` / `status` 全套字段与 `pending → adopted/skipped` 生命周期 | [baseline_new_drafts.py](file:///d:/aitest_copilot/app/models/baseline_new_drafts.py) | Tab ② 的数据载体**直接复用**，不新建第二张草稿表 |
| F17 | `adopt_draft` 已实现"采纳 → 建实体 + 打 `new` 标签"全流程 | [new_drafts.py](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L482-L503) | Tab ② 的固化通道**直接复用**，零改动 |
| F18 | `apply.write_labels` 同时写 `baseline_labels` + `incremental_labels` 映射，自带归档过滤与快照复用 | [apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L301-L319) | 主表的固化通道**直接复用**，零改动 |
| F19 | `llm_run_logs.task_type` 的 CHECK **硬编码 6 个值** | [models/llm.py](file:///d:/aitest_copilot/app/models/llm.py#L157-L161) | 新链路留痕**必须扩 CHECK**，否则传新枚举 → MySQL 违约 → 500 |
| F20 | `MockProvider` 只有 6 个 `startswith` 分支，**无 MATCH** | [mock.py](file:///d:/aitest_copilot/app/llm/mock.py#L158-L189) | 不加分支 → mock 返回 `{"conclusions": []}` → 无 `match` 字段 → 全被护栏丢弃 → e2e 必挂 |
| F21 | 12.9 期已有**进程内存进度**机制（`start`/`update`/`finish`/`get`） | [progress.py](file:///d:/aitest_copilot/app/common/progress.py) | 异步执行**零新增基础设施**——直接复用 |
| F22 | 既有 `GET /analyses` **按项目列出全部分析记录**，无模板过滤 | [service.py](file:///d:/aitest_copilot/app/incremental/service.py#L1049-L1064) | 新链路记录会混进旧页面列表 → 需要**前端过滤**（§5.4） |

### 1.3 为什么"精准比对"需要重新做锚定（F13 的坑）

旧链路的 diff 基准是"**同一文档的上一版本**"（`_resolve_diff_base_version`）。那是为了回答"这一版相对上一版变了什么"。

新链路要回答的是另一个问题：**"新需求实体相对【生效基线】的那个功能，改了什么"**。基准完全不同：

| 概念 | 旧链路 | 新链路 |
|---|---|---|
| 基准来源 | 同一文档的 `version_no` 更小的最大版本 | **基线实体自带的 `source_version_id` + `source_chapter_id`** 指向的那一版那一章 |
| 回答的问题 | 「这版文档相对上版改了什么」 | 「这个基线功能相对新需求改了什么」 |
| 为什么不能复用 | F13：**取"当前基线快照对应的版本"会永远是目标版本自己** → 拿自己跟自己比 → 所有章节判未变 | — |

**结论**：新链路的"旧文本"**必须**从基线实体的溯源列取，**不能**沿用 `_resolve_diff_base_version`。

### 1.4 架构裁决 C2：为什么**不**另建分析表（**本方案最重要的一条**）

**候选方案**（评审阶段提出的三个）：

| 方案 | 做法 | 判断 |
|---|---|---|
| A | 新增 `POST /match-analyses` 建记录，**仍用** `incremental_analyses` | ✅ **采纳（C2）** |
| B | `scope-run` 去掉 `{analysis_id}`，body 带全部参数，内部建记录 | ❌ 端点语义混乱（"跑匹配"与"建记录"混在一起） |
| C | **另建** `incremental_match_analyses` 表 | ❌ **与"零新建写路径"不可兼得**（见下） |

**方案 C 为什么不可行（物理约束）**：

| 约束 | 证据 |
|---|---|
| `incremental_labels.analysis_id` 有**外键**指向 `incremental_analyses.id` | [0016 迁移](file:///d:/aitest_copilot/migrations/versions/0016_incremental_apply.py#L52-L106) 建了 `fk_ilabels_analysis` |
| `baseline_new_drafts.analysis_id` 有**外键**指向 `incremental_analyses.id` | [0033 迁移](file:///d:/aitest_copilot/migrations/versions/0033_new_drafts.py#L200-L206) 建了 `fk_bnewd_analysis` |
| `apply.write_labels` 硬编码要 `IncrementalAnalysis` 对象 | [apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L301-L319) 签名 `analysis: IncrementalAnalysis` |
| `adopt_draft` 要求能查到归属分析记录 | [new_drafts.py](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L526-L530) 查不到直接抛 `AdoptTargetInvalid` |

**推论**：新链路若用独立表，其 `analysis_id`（如 5001）在 `incremental_analyses` 里**根本不存在** → 复用 `write_labels` 撞外键 1452；复用 `adopt_draft` 直接抛错。

**所以**：要么另建表 + **重写标签写入逻辑**（破 D4，还要重踩游离标签 / 快照复用 / 归档过滤三个坑），要么**保住零新建写路径**。**用户拍板选后者（C2）**。

**C2 的唯一副作用与解法**：新链路记录会出现在既有 `GET /analyses` 的列表里 → 旧页面的"分析记录"表格会显示它们 → 点【详情】打开的是旧抽屉（无结论）。**解法**：**端点零改动**，前端旧组件按 `template_id` **过滤掉**新链路记录（§5.4，**极小的兼容补丁**）。

### 1.5 `anchor` 的多版本语义（**必须写死，避免实现期误解**）

> **Diff 是「每个实体各自与自己的来源版本比」，不是「全量对同一版比」。**

同一份基线里，不同实体的来源版本**可能不同**：

| 实体 | 来源版本 | Diff 比的是 |
|---|---|---|
| 功能 A | v1 | 需求 V3 的对应章 ⟷ **v1** 的对应章 |
| 功能 B | v2 | 需求 V3 的对应章 ⟷ **v2** 的对应章 |

**为什么这是正确的**：基线是**逐步积累**的——新功能从新文档推导，老功能还挂在老版本上。拿"整个基线的统一版本"去比，只会让**老功能全部判为"已变化"**（因为它们的来源章节在旧版里根本不存在），制造大量假阳性。

**实现要求**：`anchor` 按**每个实体自己的** `(source_version_id, source_chapter_id)` 定位旧正文；**不设**"全局基准版本"这个概念。

---

## 2. 范围

### 2.1 本期做

| # | 事项 | 落点 | 说明 |
|---|---|---|---|
| 1 | 新表 `incremental_match_results` | `app/models/incremental.py` + 迁移 `0037` | 匹配结果落库，既有 4 张表零改动 |
| 2 | 分析记录加 `root_chapter_ids` | 同上 | 记录本次分析根，可复现 |
| 3 | **扩 `llm_run_logs.task_type` CHECK** | 迁移 `0037` + `app/models/llm.py` | 加 `incremental_match`（F19）；**只加不改**既有 6 个值 |
| 4 | **`MockProvider` 加 `[MATCH_SYSTEM]` 分支** | `app/llm/mock.py` | 返回匹配契约的默认 JSON（F20）；**既有 6 个分支一个字节不改** |
| 5 | **锚定生效基线** | **新建** `app/incremental/anchor.py` | 从基线实体溯源列定位"旧章节正文"（**每个实体各自**） |
| 6 | **行级文本 Diff** | **新建** `app/incremental/text_diff.py` | 纯函数（仿 `chapter_diff.py`）；**超 2000 字降级为段落截取比对** |
| 7 | **图谱反向遍历** | `app/incremental/graph_walk.py` **新增函数** | 上游扩散；**跳数硬限 1~2**；既有 `walk` 零改动 |
| 8 | 匹配 Prompt 模板入库 | 迁移 `0037` 播种 | `增量分析·匹配助手·防呆`，前缀 `[MATCH_SYSTEM]` / `[MATCH_USER]` |
| 9 | Prompt 装配 | **新建** `app/incremental/match_prompt.py` | 固定装配顺序，逐字可断言 |
| 10 | 匹配引擎 + L2 护栏 | **新建** `app/incremental/matcher.py` | 候选装配 → 逐实体调用 → 解析 → **L2 代码护栏** → 三分类 |
| 11 | **新建分析记录端点** | **新建** `app/incremental/match_router.py` | `POST /match-analyses`：只建记录（`status='succeeded'`）、**不跑第一遍**、绑图快照 |
| 12 | **异步匹配端点** | 同上 | `POST /analyses/{id}/scope-run`：立即返回 `task_id`，后台线程跑匹配 |
| 13 | 进度查询端点 | 同上 | `GET /analyses/{id}/scope-progress?task_id=`：复用 `progress.py` |
| 14 | 4 个读端点 | 同上 | 结果列表 / 单条详情 / 章节树 |
| 15 | 固化闭环【应用变更】 | 复用 `apply.write_labels` | 主表勾选 → 写 `changed` / `affected` 标签 |
| 16 | 固化闭环【采纳并写入基线】 | 复用 `new_drafts.adopt_draft` | Tab ② 采纳 → 建实体 + `new` 标签 |
| 17 | 新页面三层布局 | **新建**前端组件（新文件） | 顶部按钮链 + 左侧可勾选章节树 + 右侧三大 Tab |
| 18 | 主表 8 列 + 固定行高 + 理由截断 | 同上 | 判定理由**绝不撑爆行高** |
| 19 | 详情抽屉四段 | 同上 | 判定摘要 / 证据（diff）/ 上下文 / 传导链路 |
| 20 | 「未命中与丢弃」Tab | 同上 | 可解释性 |
| 21 | **旧页面兼容补丁** | `web/src/pages/ProjectIncrementalTab.tsx` | 过滤新链路记录（§5.4） |
| 22 | **运行留痕读端点 + 抽屉**（T245） | `app/incremental/match_router.py` / `service.py` / `schemas.py` + 新建 `web/src/pages/MatchRunLogDrawer.tsx` | `GET /analyses/{id}/run-logs`：查 `llm_run_logs`（**模型调用留痕**，不是用户审计），成员只读分页（§5.6） |
| 23 | **实时进度面板 + 三按钮平铺 + 左树独立滚动**（T245） | 新建 `web/src/pages/MatchProgressLog.tsx` + 改 `MatchAnalysisPanel.tsx` / `MatchChapterTree.tsx` | 进度终态**延后到事务提交之后**写入；结果自动重试拉取（不按 F5）；`⋯ 更多` 下拉删除（§6.3） |
| 24 | **新增实体「按模块名采纳」**（T246） | 迁移 `0038` + `app/incremental/matcher.py` / `match_prompt.py` / `app/baselines/new_drafts.py` / `impact_router.py` + `web/src/pages/MatchNewDraftPanel.tsx` | 模型可给 `target_module_name`；采纳时**同名复用 / 不存在自动新建 / 已归档拒 400**（§5.7） |

### 2.2 本期不做（红线，违反即返工）

| # | 不做什么 | 为什么不做 |
|---|---|---|
| 1 | **不新建分析记录表** | C2 裁决（§1.4）。另建表会让写路径撞外键 |
| 2 | **不动既有 4 张增量结果表**（`incremental_conclusions` / `incremental_decisions` / `incremental_conflicts` / `incremental_labels`） | 双轨制的核心前提。动了它旧链路就破，既有 e2e 全红 |
| 3 | **不动既有 22 个增量端点** | 同上。既有端点的响应体与路径一个字节不改 |
| 4 | **不改旧前端组件主体**（`ProjectIncrementalDrawer` / `IncrementalImpactPanel` / `ImpactEntityTable` / `ImpactChapterTree` / `ImpactTraceDrawer`） | 双轨制。旧轨退役是 **T244 独立提交**，不在本期 |
| 5 | **不新建第二条写路径** | 固化必须复用 `apply.write_labels` / `adopt_draft`。新建写路径会产生"游离标签"（有标签行无映射行），且清不掉 |
| 6 | **不改 `app/common/errors.py`** | 409 复用既有 `DuplicateLabel`。新增错误码会牵动前端 `client.ts` 的错误码映射 |
| 7 | **不改 `graph_walk.walk` 既有语义** | 反向能力**新增函数**。改 `walk` 会让第二遍（固定 1 跳）与波及分析（3 跳）结果漂移 |
| 8 | **不实现字符级 diff 高亮** | `difflib.SequenceMatcher` 在长文本上是 O(n²)，会**卡住请求线程**。超 2000 字一律降级为段落截取比对 |
| 9 | **不做上游扩散的"自动重扫"交互** | 上游跳数与开关走 `system_settings` 配置，前端**不提供交互入口**（本期只读配置） |
| 10 | **不做「已固化」批次的独立表** | 固化事实的载体 = `baseline_labels.status` + `incremental_labels` 映射 + 审计（14 期 L6 已确立此口径） |
| 11 | **不引入前端单测框架**（vitest） | `web/package.json` 只有 `dev/build/lint/preview`，与 14 期同口径。前端逻辑靠 e2e 锁 |
| 12 | **不新增 npm 依赖** | 14 期红线延续 |
| 13 | **不做增量分析的「结清」新语义** | 结清走既有 `impact.settle_round`，旧轨专属。新链路本期不接结清（登记为后续期） |
| 14 | **不做旧轨的第二遍 / 产出在新页面里的复用** | 新页面只提供「分析 → 固化」闭环；旧轨的【触发第二遍】**只留在旧页面** |
| 15 | **不物理删除任何行** | 既有红线延续 |
| 16 | **不改 `app/llm/mock.py` 的既有分支** | 只**新增** `[MATCH_SYSTEM]` 分支，既有 6 个分支一个字节不改（06/07/08/10/12 期同款做法） |
| 17 | **不改 `app/models/llm.py` 的既有枚举值** | 只**新增** `incremental_match`，既有 6 个值不动（08 期扩 `test_case` 同款做法） |
| 18 | **不把新链路的 `new` 结论写进 `incremental_conclusions`** | 该表 `target_id` NOT NULL，基线外新实体没有 id。走草稿通道（既有做法，13 期已定） |
| 19 | **不新增前端"旧记录可见性"开关** | 新链路记录一律在旧页面隐藏，靠 `template_id` 过滤实现 |

### 2.3 与上游的兼容约束

| 约束 | 内容 |
|---|---|
| AC-78（Prompt 前缀） | 新模板 `[MATCH_SYSTEM]` 是**独立模板**，不进入既有 `build_user_prompt` 链路，既有断言零影响 |
| 12.10 期候选口径 | 新链路**复用** `approved_entities` 修复后的口径，候选 < 3 条打 WARN |
| 14 期图快照 | 新链路读 `analysis.target_graph_snapshot_id` 指向的快照；快照缺失走降级并写 `stats` |
| 14 期 `graph_walk` | 反向遍历**新增函数**，`walk` / `build_adjacency` 一字不改 |
| 04 期标签体系 | `baseline_labels` / `create_label` / `clear_label` **零改动**；固化走 `apply.write_labels` |
| 04 期草稿体系 | `baseline_new_drafts` 表结构与 `adopt_draft` **零改动**；新链路只往既有表写草稿行 |
| 04 期引用解析器 | `app/baselines/references.py` **零改动**——它探测 `incremental_analyses` 表存在才查，新链路记录**自动被识别为"分析引用"**（这是期望行为：基线快照被新链路引用时不能删） |
| 既有 testid | 旧组件的 testid **一个都不删**（旧轨仍在用）；新组件**另起** testid 命名空间 |
| 契约脚本 | `scripts/check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS`（10 → **16**）与 `EXPECTED_PAIRS`（15 → **25**）**本期要扩**（T243 / T245）——新链路端点必须进检查范围，否则前后端字段不一致不会被发现 |

---

## 3. 业务语义裁决

### 3.0 已裁决定稿（2026-12-11 用户拍板，**执行期事实依据**）

> 本节是九项决策的**正式记录**。后续任何窗口（含上下文清空后重开）**直接照此执行，不得再问、不得改选**；需要变更必须由用户显式提出，并同步改 `plan.md` 与 `tasks.md`。

| # | 决策 | **定稿规格（确定语义，不是倾向）** |
|---|---|---|
| ① | **Prompt 输出契约** | **扩字段**：`match = modify \| depend \| null`（`has_history` 保留为派生冗余）。**不**用 `impact_level` 反推类别——那会把"低风险的参数改动（必须判变更）"系统性误归为受影响 |
| ② | **结果面板 Tab 划分** | **三分**：实体匹配结果（主表）/ 新增实体 / 未命中与丢弃。第二遍裁决与产出**收进顶部按钮链** |
| ③ | **旧代码处置** | **双轨制**：新链路独立上线，旧 `ProjectIncrementalDrawer` / `IncrementalImpactPanel` **暂留**。旧轨退役是 **T244 独立提交** |
| ④ | **固化为基线** | **显性化「分析 → 确认 → 固化」闭环**。主表走 `apply.write_labels`，Tab ② 走草稿采纳通道，**零新建写路径** |
| ⑤ | **词汇口径** | **全局废弃「评审回写」**。【应用变更 (N)】/【采纳并写入基线 (N)】，机制统称「**固化到基线**」。**本机制替代了 13 期需强依赖第二遍冲突裁决的旧流程** |
| ⑥ | **两个固化按钮** | **绝对不合并**。已有实体改状态 vs 全新实体从无到有，底层逻辑完全不同 |
| ⑦ | **架构（C2）** | 新链路**仍用 `incremental_analyses`**，不新建表；新增 `POST /match-analyses` 只建记录不跑第一遍；旧页面按 `template_id` 过滤新链路记录 |
| ⑧ | **`scope-run` 异步化** | 立即返回 `task_id`，后台线程跑匹配，前端轮询进度（复用 12.9 期 `progress.py`） |
| ⑨ | **契约脚本纳入本期** | T243（契约脚本同步）**提到本期 S2 收口内**，不再挂后续期 |

### 3.1 三类结果的判定边界（裁决 ① 的落地）

| `match` | 类别 | 含义 | 基线目标 | 出现在哪 |
|---|---|---|---|---|
| `modify` | **变更** | 修改 / 扩展同一功能（含兄弟认证方式、参数阈值次数改动） | 有 | **主表** |
| `depend` | **受影响** | 仅依赖 / 被牵连，本体未改 | 有 | **主表** |
| `null` | **新增** | 基线中无对应（全新业务领域） | 无 | **只在 Tab ②** |

**`impact_level` 与 `match` 正交**：一个 `modify` 可以是 `low`（阈值调整），一个 `depend` 不会超过 `medium`。

**主表只含 `changed` / `affected`（P1-1 裁决）**：`new` 类**不出现在主表**——主表的【应用变更】走 `write_labels`，它只接受 `changed`/`affected`（[apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L322-L323) 对其他值直接抛 `ValueError`）。把 `new` 放进主表会让用户点出一个必然 500 的按钮。

**`impact_level='none'` 的显示（P1-12 裁决）**：`match="null"` 时 `impact_level` 恒为 `none`，**后端直接入库 `none`**（不做 NULL 转换，避免两套空值语义）。**UI 对 `none` 显示 `—`**（不是「无影响」——它表示"这个判定没有影响等级"）。新增行本来就不在主表，`none` 主要出现在 Tab ②。

### 3.2 两层防呆（L1 模型语义 + L2 代码护栏）

| 层 | 承载什么 | 为什么 |
|---|---|---|
| **L1 模型语义** | 「测试基线匹配助手」规范全文（§3.3） | 归属判断、同名不同域、入口 vs 功能实体——需要**语义理解**，只能交给模型 |
| **L2 代码护栏** | 把 L1 里**可确定性判定**的规则前移到代码 | 「参数/阈值类一律 modify」「运维侧词不匹配」不需要模型——写成代码才是**真防呆**，模型不听话时也不出错 ⚠️ **「参数/阈值类一律 modify」已于 15.5 hotfix 降级为「仅提示」，见 §3.2.2** |

#### 3.2.1 L2 护栏映射表

| L1 规则 | 结构化护栏（代码强制） | 违反时的动作 |
|---|---|---|
| 参数、阈值、次数的改动 → 一律 modify | 需求实体名 / 描述命中**约束词表**（次数 / 上限 / 时长 / 阈值 / 有效期 / 频率 / 重试 / 超时 / 锁定 …）→ 强制 `category=changed`，禁止判 new | 改判 + `guard_note='forced_modify_by_constraint_keyword'` ⚠️ **已被 15.5 hotfix 推翻，见下表** |
| 同名不同域（运维侧） | 候选基线命中**运维词表**（数据库 / 口令 / 运维 / Session / 防护 / 入侵 / 漏洞 …）而需求实体属业务侧 → 该候选**直接剔除** | 剔除候选 + 留痕 |
| 功能实体 vs 入口 / 页面 | 候选名含「入口 / 页面 / 按钮 / 列表页」→ 标记为入口类；存在功能实体候选时入口类**降权剔除** | 降权 / 剔除 + 留痕 |
| 多个同类基线 → 选主功能 | 同族候选（名称 token 相似度 ≥ 阈值）时只保留**层级最高 / 最泛化**的一条（功能 > 功能点；同级取名称最短） | 收敛 + 留痕 |
| 拒答标准 → `null` | `match="null"` → `category=new`，`matched_target` 置空 | 正常落库为**新增** |
| 无理由不接受 | `reasons` 为空 → 丢弃 | 丢弃 + 留痕 |
| 自相矛盾 | `match != "null"` 且 `impact_level == "none"` → 丢弃 | 丢弃 + 留痕 |
| 越界 | 匹配到的 `matched_target_id` 不在本轮候选清单内 → 丢弃 | 丢弃 + 留痕 |
| 置信不足 | `confidence < 0.70` → 落库但标「待人工确认」，**不自动写标签** | 标记 |

**护栏判定顺序（固定，写进代码常量，不散落）**：

```
越界 → 自相矛盾 → 规则改判 → 无理由 → 低置信标记
```

> **L2 与 L1 不打架**：护栏**只在规范未覆盖的确定性场景**生效（约束词 / 运维词 / 入口类 / 同族收敛），其余一律放行。护栏命中后的动作是**改判 / 剔除候选**，**不是丢弃结论**——丢弃会丢用户可见的结果。

> ⚠️ **判定顺序里的「规则改判」已被 15.5 hotfix 改为「约束词提示」**
> （现行顺序：`越界 → 自相矛盾 → 约束词提示 → 无理由 → 低置信标记`）。
> **只有约束词这一道改了**（改判 → 仅提示），其余四道顺序不变。详见下方「3.2.2 约束词护栏的口径变更」。

### 3.2.2 约束词护栏的口径变更（**15.5 hotfix · 2026-12-16**）

> **本节是现行口径，优先于 §3.2.1 表里那一行**（那一行保留原文是为了可追溯，
> **不是**现行行为）。

**变更**：§3.2.1 的「参数、阈值、次数的改动 → 一律 modify」**从「强制改判」降级为「仅提示」**。

| 项 | 内容 |
|---|---|
| **原口径** | 实体名 / 描述命中约束词表 → **强制** `category=changed`，**禁止判 new**；`guard_note='forced_modify_by_constraint_keyword'` |
| **现行口径** | 命中约束词表 → **保持模型判定**（`null` → `new` / `modify` → `changed` / `depend` → `affected`），**并**在 `guard_note` 留 `constraint_keyword_hint` 提示（建议人工确认），**不改判** |
| **变更原因** | 真 bug：全新功能「文件分享」（链接有效期 7 天、访问上限 20 次）被模型判 `null`（新增，理由完全正确），却被护栏强改成 `changed` 并匹配到不相干的基线。根因：护栏**无条件改判**（越权），且**词表区分不了**两种语境——「约束是已有功能的规则改动」vs「约束是新功能的属性」 |
| **为什么「仅提示」而不是「加前置条件」** | 加前置条件（只在 `match != "null"` 时改判）仍留下「模型判 null 就一定是新增」的假设——但模型判 null 也可能是**漏判**（真的只是规则改动）。而**改判后用户无法纠正**（主表的 `changed` 行没法改成 `new`），那比「模型判错」更严重 |
| **代价（有意接受）** | 「真的只是规则改动、却被模型误判为 null」这类**漏判**不再被护栏兜住——由**人工确认**兜（模型判 null 时实体进 Tab ②，用户在草稿队列里能直接看到并处理）。**漏判用户能处理，越权改判用户改不回来** |
| **实现落点** | `app/incremental/matcher.py` 护栏 ③；提示码常量 `GUARD_CONSTRAINT_HINT` |
| **完整登记** | `specs/15.5-incremental-match-polish/tasks.md` §6「15.5 hotfix」整节（11 条偏差 + 规格变更登记表） |
| **AC-378 的现行口径** | 见 §7.3 C 组 AC-378 的「⚠️ 已变更」标注 |

### 3.3 L1 · Prompt 规范（入库模板，**逐字不改**）

> 模板名：`增量分析·匹配助手·防呆`；`task_type='incremental'`；
> 前缀约定 `[MATCH_SYSTEM]` / `[MATCH_USER]`（与 `[INCREMENTAL_SYSTEM]` / `[TEST_POINT_SYSTEM]` 同构）。
> **模板内容存数据库**（沿用「模板内容必须来自数据库，改文案不用发版」的既有约定）。

```
你是测试基线匹配助手。给定一个新需求中的功能实体和候选基线功能列表，判断新需求修改/扩展/依赖于哪个现有功能。

匹配规则（按优先级）：

先看功能归属，再看实现方式：兄弟认证方式视为同一功能的新增方式（如账号密码/短信/扫码登录都算「登录」，互相属于 modify）；参数、阈值、次数的改动属于同一功能的规则变更（判 modify），不同功能即使技术上有相似代码也不匹配。

功能实体 vs 入口/页面：优先匹配功能实体，而非入口（如"收藏夹入口"匹配「商品收藏」而非「用户中心」）。

候选项有多个同类基线时，选主功能那个：「登录失败次数限制」「账号锁定时长」等同类约束，必须全部指向同一条主基线，不要让它们散落到边缘基线上。

严格区分同名不同域：候选基线若出现「数据库账号口令」「Session攻击防护」等运维侧词，说明与业务用户登录不是同一件事，坚决不匹配。

参数/约束类变更判定：当新需求实体是规则（如限制次数、时效）时，一律判 modify（changed），不是 new。只有该功能本身在候选基线里不存在时，才判 new。

拒答标准：全新业务领域即使依赖现有数据模型或页面，也必须输出 null。

输出格式（只输出 JSON，不要其他内容）：
```

**输出契约**：

```json
{
  "match": "modify" | "depend" | "null",
  "has_history": true,
  "impact_level": "none" | "low" | "medium" | "high",
  "confidence": 0.0,
  "reasons": ["理由1", "理由2"]
}
```

### 3.4 固化闭环的两个入口（裁决 ④ / ⑤ / ⑥）

**机制统称：「固化到基线」——本机制替代了 13 期需强依赖第二遍冲突裁决的旧流程。**

| 维度 | ① 主表【应用变更 (N)】 | ② Tab ②【采纳并写入基线 (N)】 |
|---|---|---|
| **作用对象** | **基线已有实体** | **基线外全新实体** |
| **行为本质** | **改状态**：给已有实体打 `changed` / `affected` | **从无到有**：**创建**新功能 / 功能点行 + 打 `new` |
| **后端通道** | `apply.resolve_revision` + **`apply.write_labels`** | **`new_drafts.adopt_draft`**（`POST /new-drafts/{id}/adopt`） |
| **前置条件** | 目标在**生效基线**里存在 | 草稿行 `status='pending'` |
| **必填参数** | `(target_type, target_id, label_type)` | 草稿 id + **父级 id**（功能→模块 id、功能点→功能 id；缺父级 → 400 `ADOPT_TARGET_INVALID`） |
| **冲突语义** | 同一实体 + 同一基线版本 + 同类型标签已存在 → **409 `DUPLICATE_LABEL`** | 同名实体已存在 → 草稿重复校验失败 |
| **幂等性** | **不幂等**（重复点撞 409） | **幂等**（已采纳的草稿再采纳 → 明确报错，不重复建实体） |
| **失败后可见性** | 目标已归档 → 计入 `skipped_missing`，**不报错** | 父级缺失 → **400 报错**，必须人工补 |
| **批量失败语义** | **整批原子**：任一条 409 → **本批全部回滚**（见 §3.4.1） | 逐条独立 |

**绝对不能合并的四条理由**：① 一个改、一个建，后端无法从同一请求体推断意图；② 冲突处理完全不同（唯一键 409 vs 草稿重复）；③ 前置条件完全不同；④ 失败处理完全不同（静默跳过 vs 必报错）。

#### 3.4.1 批量固化的原子性（AC-390 的定稿口径）

**事务语义**：`write_labels` 用 SAVEPOINT 包住**单条**插入（[apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L286-L298)），单条冲突只回滚那一条——**但 SAVEPOINT 不回滚外层事务**。`get_db` 不 commit（[db.py](file:///d:/aitest_copilot/app/common/db.py#L75-L81)），异常时 `close()` → **整个事务回滚**。

**因此**：`DuplicateLabel` 异常向上抛出 → **本批已写入的标签与映射行全部消失**。

**AC-390 定稿**：返回 **409 `DUPLICATE_LABEL`**，且**本批未写入任何标签**（事务原子性）。**UI 提示**：「该实体在同一基线版本下已有同类型标签，本批未写入任何标签，请先到基线管理清除后重试。」

> **这不是 bug，是事务的正常语义**。但必须在 UI 上说清楚——否则用户会以为"我勾了 5 条，冲突那 1 条没进去，另外 4 条应该进去了"。

#### 3.4.2 词汇对照表

| 旧词汇（13 期历史包袱） | 15 期统一口径 |
|---|---|
| 评审回写 / 评审通过 | **【应用变更 (N)】** |
| 草稿采纳 | **【采纳并写入基线 (N)】** |
| （无统称） | **固化到基线** |

> **为什么必须废弃「评审」**：它让用户以为**要走审批流、要等别人批、要有第二轮**。而 15 期的固化是**直接写入**——点一下就生效。这是行为差异，不是措辞差异。

### 3.5 勾选章节的语义（**不是**"断言这章变了"）

14 期 D3 删掉的是"手动把章节标记成变更源"。本期勾选的是 **本次分析的输入范围（分析根 / roots）**。

| 概念 | 14 期已删除的"手动种子" | 15 期的"分析根" |
|---|---|---|
| 语义 | 「用户断言这章是变更源」 | 「本次分析只看这几章」 |
| 影响 | 直接决定扩散起点与标签 | 只决定**分析输入范围**与**扩散种子** |
| 变更源由谁判定 | 用户 | **diff + 模型** |

**红线**：UI 文案与代码命名必须与"手动种子"**彻底分开**。树上的徽标叫 `◉根`，**不叫"变更源"**。

### 3.6 上游扩散的防爆炸（核心防御机制之一）

| 项 | 口径 |
|---|---|
| **上游跳数上限** | **硬编码 1~2 跳**。越界取边界值，**不报错** |
| **上游跳数默认值** | **1 跳**（最保守）。1 跳 = 「直接引用了根章节的那些章节」——最确定的受影响面 |
| **下游跳数** | 沿用既有口径 **3 跳** |
| **配置开关** | `system_settings`：`incremental.match.upstream_max_hops`（默认 1，钳制 1~2）、`incremental.match.upstream_enabled`（默认 `true`） |
| **闸门 ①** | 跳数**硬上限 2**，配置值越界**钳制**不生效 |
| **闸门 ②** | 上游路径置信度 **< 0.5 直接丢弃**（弱上游边不产生受影响实体） |
| **闸门 ③** | 单个分析根的上游命中章节 **> 50 截断**并写 WARN（`stats.match_upstream_truncated`） |
| **闸门 ④** | 树节点上的上游徽标**只标跳数，不标数量** |
| **实体数上限** | 单次分析的最大实体数 **100**，超限截断并写 WARN（`stats.match_entity_truncated`），**不静默丢弃** |

> **为什么必须硬上限**：上游是**反向图遍历**——图里一个"被广泛引用的公共章节"会让**所有引用方**都命中。1 跳就能引入几十个章节，2 跳是指数级。**没有硬上限，一次分析就能把实体表撑爆**。

### 3.7 Diff 降级（核心防御机制之二）

| 项 | 口径 |
|---|---|
| **阈值** | 单段文本（章节正文或基线侧对应正文）**超过 2000 字** |
| **降级动作** | **直接降级为段落截取比对**：不计算行级 hunks，改用「**段落级摘要比对**」——取前 N 段 + 后 N 段做对照，输出**段级**差异标记（新增段 / 消失段 / 变更段），**不输出字符级高亮** |
| **禁止** | ❌ 严禁对超长文本强行计算字符级差异（`difflib.SequenceMatcher` 在长文本上是 O(n²)，会**卡住请求线程**） |
| **降级留痕** | `diff_excerpt` 写明 `degraded=true` + `degraded_reason='text_too_long'`；**`stats.match_diff_degraded_count` 计数（口径 = 降级的**章节**数，不是实体数）**；详情抽屉② 顶部显示降级提示 |
| **降级后仍要可用** | 段级比对**仍然产出结论**——只降级**展示精度**，不降级**判定能力**。匹配判定用的是「命中段落摘录」，不是 hunks |
| **阈值可配** | `system_settings`：`incremental.match.diff_text_limit`（默认 2000，最小 500） |

### 3.8 类别与 impact_level 的呈现（裁决 ② 的配套）

| 维度 | 呈现 | 理由 |
|---|---|---|
| **类别**（新增 / 变更 / 受影响） | **Tag**，固定在「类别」列 | **定性语义**，需要一眼区分；Tag 的语义色天然承载 |
| **impact_level**（none / low / medium / high） | **独立列**，列内用 Tag + **支持排序筛选**；`none` 显示 **`—`** | **有序量级**，要按影响面排序、要看"只看 high"。塞进类别列会造成两个维度挤在一格且**不可排序** |

**配色纪律**：类别用**语义色**（绿 / 橙 / 蓝）；影响等级用**中性灰阶 + high 单独标红**。两套色系必须区分。

### 3.9 判定理由不撑爆行高（硬性实现约束）

| # | 约束 | 原因 |
|---|---|---|
| 1 | 列宽**固定 260px**，不允许自适应撑开 | 列宽自适应 = 行高不可控 = 表格高度乱跳 |
| 2 | `Typography.Text ellipsis` + `maxWidth: 240px; display: inline-block; white-space: nowrap` | 单行省略 |
| 3 | **不用 Popover 悬浮**展示完整理由 | 长表格里鼠标一移开内容就消失（F4 现状） |
| 4 | **点击**单元格文字 → 打开详情抽屉 | 完整内容在抽屉里平铺 |
| 5 | 后端写入前把理由里的换行/连续空白**折叠成单行**（`" ".join(text.split())`） | 否则 `ellipsis` 对多行文本失效 |
| 6 | 理由长度上限 1000 字符 | 防止极端长文本 |

### 3.10 低置信阈值的下发（P1-8 裁决）

低置信阈值 `0.70` 做成 `system_settings` 可配 → **前端不能硬编码同一个数**，否则 UI 的「仅看待人工确认」筛选与后端的标记会不一致。

**裁决**：`scope-tree` 与 `match-results` 的响应**必须带** `low_confidence_threshold: float`，前端直接用它，**不硬编码**。

### 3.11 生效基线的口径（P1-13 裁决）

**`scope-run` 必须接收 `baseline_revision_id`**（与既有 `POST /analyses` 一致），前端**从审核通过的快照下拉里选**。

**为什么不能"自动取最新 approved"**：同一项目可能有多份 approved 快照，用户要能明确知道"我这次比的是哪一版基线"。顶部提示条会显示该版本号（§3.12）。

### 3.12 顶部提示条的信息（P1-13 / S-5 裁决）

**必须包含**：锚定基线版本 + 文档版本。例如：

> 本次锚定基线 **v1.4** · 文档 **V3**。实体的**新增 / 变更 / 受影响**由大模型按「防呆匹配规则」判定；置信度 < 0.70 的行标为待人工确认，不会自动写入基线标签。

---

## 4. 数据模型

### 4.1 新增表 `incremental_match_results`（迁移 `0037`）

```
id                BIGINT PK
analysis_id       BIGINT FK → incremental_analyses.id (CASCADE)
root_chapter_id   BIGINT FK → document_chapters.id
entity_type       VARCHAR(16)   function | feature_point
entity_name       VARCHAR(255)  需求侧实体名（新增行即新实体名）
matched_target_type VARCHAR(16)  NULL（新增时为空）
matched_target_id BIGINT        NULL
target_module_name VARCHAR(128) NULL（T246 · 迁移 0038）新增类应归属的模块名；**模型在基线里找不到对应模块时留空**，交给用户填，不许硬凑旧模块
category          VARCHAR(16)   new | changed | affected
impact_level      VARCHAR(16)   none | low | medium | high
confidence        DECIMAL(3,2)
reasons           JSON          模型逐条理由
diff_excerpt      MEDIUMTEXT    变更前后对比（详情抽屉 ②）
graph_path        JSON          传导链路（详情抽屉 ④）——**只存章节 id，不存标题**
guard_note        VARCHAR(500)  NULL  L2 护栏的改判 / 剔除留痕
draft_id          BIGINT        NULL  category='new' 时指向 baseline_new_drafts.id
status            VARCHAR(16)   active | archived
created_at        DATETIME(3)
```

**约束与索引**：

| 项 | 定义 | 理由 |
|---|---|---|
| 唯一键 | `(analysis_id, entity_type, entity_name, status)` | **按实体去重**（P1-5 裁决）：同一需求实体在多个章节被提到只留**一行**，`root_chapter_id` 取**首次出现**的章节。含 `status` 让归档行与重跑新行共存（沿用 13 期 T193 口径） |
| 普通索引 | `(analysis_id, category)` | 按类别筛 |
| 普通索引 | `(analysis_id, impact_level)` | 按等级筛 |
| CHECK | `category IN ('new','changed','affected')` | 三类枚举 |
| CHECK | `impact_level IN ('none','low','medium','high')` | 四档枚举 |
| CHECK | `entity_type IN ('function','feature_point')` | 实体类型枚举 |
| CHECK | `status IN ('active','archived')` | 结清归档 |

> **为什么唯一键去掉 `root_chapter_id`**：同一需求实体（「登录失败次数限制」）在 2.2 和 2.3 两章都可能被提到。原键会落**两行**，用户在主表看到两个"登录失败次数限制"——他会以为是两个不同的东西。去掉后按**实体名 + 类型**去重，`root_chapter_id` 记录**首次出现**的位置。
>
> **跨分析不受影响**：唯一键以 `analysis_id` 打头，不同分析互不冲突。

**`graph_path` 只存 id 不存标题**（S-2 裁决）：章节改名后，历史记录的链路标题不该被冻在旧值上。前端用 `scope-tree` 返回的章节树拼可读链（与既有 `via_chapters` 口径一致）。

**`draft_id` 不建外键**（与 `baseline_new_drafts` 里三个溯源列的既有做法一致——它们只是溯源快照，建外键会让「删文档版本」被草稿行挡住）。

**`target_module_name` 是「建议」不是「约束」**（T246）：它只对 `category='new'` 的行有意义（`changed` / `affected` 恒为 `NULL`）。它表达的是「模型认为这条新功能应该挂到哪个模块」，**可能是一个基线里根本不存在的模块名**——那正是要采集的信息。真正落到 `baseline_modules` 的动作发生在**采纳时**（§5.7），且**必须由用户确认**（前端下拉里标「将新建」）。

**迁移必须显式给中文注释**（`specs/验证约定.md` §3.6 铁律一）。

### 4.2 `incremental_analyses` 新增列

```
+ root_chapter_ids JSON NULL   本次分析根的章节 id 列表（可复现）
```

### 4.3 `llm_run_logs` 的 CHECK 扩宽（迁移 `0037`）

```
旧：task_type IN ('incremental_first','incremental_second','provider_test','test_point','test_case','chapter_link_analyze')
新：task_type IN (旧六值, 'incremental_match')
```

**必须按 0027 的既有做法**（[0027 迁移](file:///d:/aitest_copilot/migrations/versions/0027_chapter_link_ai_template.py#L109-L124)）：
1. **先 `drop_constraint` 再 `create_check_constraint`**（MySQL 不允许直接改 CHECK）；
2. **upgrade / downgrade 各写一份常量**（`OLD_` / `NEW_` 前缀），注释也必须同步退回；
3. **downgrade 必须先清残留行再重建旧 CHECK**——残留的 `task_type='incremental_match'` 留痕行会让旧 CHECK 重建失败（3819）。这是 0027 与 0023 都踩过的坑。

**ORM 侧**：`app/models/llm.py` 的 `RUN_LOG_TASK_TYPES` **只加** `incremental_match`（既有 6 个值不动）。

### 4.4 既有表零改动

`incremental_conclusions` / `incremental_decisions` / `incremental_conflicts` / `incremental_labels` / `baseline_new_drafts`（**T246 例外：加 `parent_module_name` 一列**，见 §4.5）/ `baseline_labels` / `baseline_functions` / `baseline_feature_points` / `llm_run_logs`（**除 CHECK 扩宽外**）**全部零改动**。

### 4.5 迁移 `0038`：T246 的两列

```
incremental_match_results.target_module_name VARCHAR(128) NULL
baseline_new_drafts.parent_module_name        VARCHAR(128) NULL
```

| 列 | 谁写 | 用途 |
|---|---|---|
| `incremental_match_results.target_module_name` | 匹配引擎（`matcher.evaluate_entity`） | 新增类结果的「应归属模块名」建议；`changed` / `affected` 恒空 |
| `baseline_new_drafts.parent_module_name` | `materialize_new_drafts`（结果行 → 草稿） | 把上述建议带进草稿，供 Tab ② 的「所属模块」下拉预置（用户可改、可清空） |

- 两列都是 **NULL 可空**，长度上限 `128` 与 `baseline_modules.name VARCHAR(128)` 对齐（单一出处 `app/baselines/constants.py: MODULE_NAME_MAX_LENGTH`）。
- **不建外键**：`target_module_name` 可能是基线里尚不存在的模块名，建外键会让「采集建议」这件事物理不可能；`parent_module_name` 同理（草稿阶段只是待确认的建议）。
- downgrade 删两列（MySQL 直接 `DROP COLUMN`，无 CHECK / 索引牵连）。
- 中文注释必写（`验证约定` §3.6 铁律一）。

---

## 5. 后端接口

**新增 8 个端点，既有 22 个零改动。** 全部挂在新文件 `app/incremental/match_router.py`（前缀 `/api/projects/{project_id}/incremental`）。

| # | 端点 | 方法 | 权限 | 改什么 |
|---|---|---|---|---|
| 1 | `/match-analyses` | POST | 项目管理员 | **建分析记录**（`status='succeeded'`、绑图快照、存 `root_chapter_ids`），**不跑第一遍**；返回 `analysis_id` |
| 2 | `/analyses/{analysis_id}/scope-run` | POST | 项目管理员 | **异步**跑匹配：立即返回 `task_id`，后台线程执行 |
| 3 | `/analyses/{analysis_id}/scope-progress` | GET | 成员 | 进度查询（`?task_id=`），复用 `progress.py` |
| 4 | `/analyses/{analysis_id}/match-results` | GET | 成员 | 匹配结果列表（分页，支持 `category` / `impact_level` / `chapter_id` 筛）；响应带 `low_confidence_threshold` |
| 5 | `/analyses/{analysis_id}/match-results/{result_id}` | GET | 成员 | 单条详情（含完整 `reasons` / `diff_excerpt` / `graph_path`） |
| 6 | `/analyses/{analysis_id}/scope-tree` | GET | 成员 | 章节树 + 每章的类别聚合 + 扩散徽标；响应带 `low_confidence_threshold` |
| 7 | `/analyses/{analysis_id}/match-results/apply` | POST | 成员 | **【应用变更】**：对勾选行写 `changed` / `affected` 标签（复用 `write_labels`） |
| 8 | `/analyses/{analysis_id}/run-logs` | GET | 成员 | **运行留痕**（T245）：查 `llm_run_logs`（`task_type='incremental_match'`），按 id 倒序分页；响应 `MatchRunLogPageOut`（§5.6） |
| 9 | `/new-drafts/{draft_id}/adopt`（**既有端点复用**，非新增） | POST | 成员 | **【采纳并写入基线】**（复用 `adopt_draft`；T246 起可传 `parent_module_name`，见 §5.7） |

> **端点 9 是复用既有端点**（[impact_router.py](file:///d:/aitest_copilot/app/incremental/impact_router.py#L386-L417) 已有），**不新建**。因此**真正新增的是 8 个端点**（含 T245 的 `run-logs`），加上复用的 1 个 = 前端共接 9 个。
>
> **Tab ② 的草稿列表也复用既有端点** `GET /analyses/{id}/new-drafts?status=pending`（P1-2 裁决）——它**本来就支持 `analysis_id` 过滤**（[new_drafts.py](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L107-L115)），**零新增**；前端 `fetchNewDrafts` / `adoptNewDraft` / `updateNewDraft` 也**已存在**（[api/index.ts](file:///d:/aitest_copilot/web/src/api/index.ts#L1999-L2062)），直接复用。

### 5.1 端点 7（【应用变更】）的详细口径

| 项 | 口径 |
|---|---|
| 请求体 | `{"items": [{"target_type", "target_id", "label_type"}]}`，`label_type ∈ (changed, affected)` |
| 标签校验 | 非法值 → **400 `INVALID_IMPACT_REVIEW`**（既有错误码，**不新增**） |
| 目标已归档 | 计入 `skipped_missing`，**不报错**（复用 `write_labels` 的 `_valid_target_ids`） |
| 同实体同版本同类型标签已存在 | **409 `DUPLICATE_LABEL`**（既有错误码，**不新增**）；**本批整批回滚**（§3.4.1） |
| 幂等性 | **不幂等** |
| 审计 | 复用 `impact.review_entities` 的 `incremental.impact.review` |
| 权限 | 成员可用；**访客 403 `GUEST_NOT_ALLOWED`**（既有口径） |

### 5.2 端点 2（`scope-run`）的校验顺序（固定）

```
项目 404 → 项目归档 409 → 角色 403 NOT_PROJECT_ADMIN
→ 章节不属目标文档版本 404 → 章节列表为空 400
→ 基线快照不存在 / 未审核通过 400
```

**请求体**：`{"chapter_ids": [...], "baseline_revision_id": N}`。

### 5.3 端点 2 的响应结构（**异步**）

```json
{
  "analysis_id": 123,
  "task_id": "match-37281-1730000000",
  "status": "running"
}
```

**前端拿到 `task_id` 后轮询端点 3**：

```json
{
  "task_id": "match-37281-1730000000",
  "status": "running | succeeded | failed",
  "total": 12,
  "completed": 5,
  "current_chapter_title": "2.2 登录方式",
  "error_code": null,
  "error_message": null
}
```

**终态后**用端点 4/6 拉结果与章节树。

> **为什么走 `progress.py`**：12.9 期已有完整的 `start`/`update`/`finish`/`get` 机制（[progress.py](file:///d:/aitest_copilot/app/common/progress.py)），且**已处理"进度不落业务事务"的全部坑**（进程内存、单 worker 假设、TTL 清理）。**零新增基础设施**。
>
> **已知代价**（如实继承 12.9 期的口径）：进程重启 → 快照丢失 → 前端拿到"任务不存在"；多 worker → 轮询可能落到另一个 worker。项目当前是**单进程 uvicorn**，够用。
>
> **后台线程怎么跑**：12.9 期的进度是**同步请求内的回调**（推导请求本身是同步的，只是中途写进度）。本期匹配是**逐实体调模型**，同步会占住 worker → 必须走**后台线程**（`threading.Thread`）。**后台线程自己开 session**（用 `app.common.db.session_scope()`），**不复用请求的 session**——请求 session 在响应返回后就被关闭了。

### 5.4 旧页面的兼容补丁（P0-1 裁决的落地）

**问题**：`GET /analyses` 按项目列出全部记录（[service.py](file:///d:/aitest_copilot/app/incremental/service.py#L1049-L1064)），新链路记录会混进旧页面的"分析记录"表格 → 点【详情】打开的是旧抽屉（无结论）。

**解法（端点零改动）**：

| 层 | 做法 |
|---|---|
| 后端 | **零改动**。`GET /analyses` 不加过滤参数、不改查询 |
| 前端 | `ProjectIncrementalTab.tsx` 拉列表后**过滤掉** `template_id === MATCH_TEMPLATE_ID` 的记录 |

**`MATCH_TEMPLATE_NAME` 的取值**：后端返回的 `AnalysisOut.template_name` 是**名称**不是 id（[schemas.py](file:///d:/aitest_copilot/app/incremental/schemas.py#L70-L71)）。前端按 **`template_name === '增量分析·匹配助手·防呆'`** 过滤。

> **为什么不按 id 过滤**：id 是自增的，迁移播种顺序一变就错。**名称是稳定契约**。
>
> **为什么不在后端过滤**：加了过滤参数就改了既有端点契约 → 破红线 → 既有 e2e 的字段集断言要改。**前端过滤是唯一零破坏的解法**。

**新链路记录在旧页面的可见性**：**完全不可见**（不进列表、不进统计）。

### 5.5 `scope-run` 之后的 `stats` 键（全部加 `match_` 前缀）

新链路的统计**不与旧第一遍的 `stats` 键混用**（旧链路已有 `diff_*` / `context_*` / `chunk_*`）：

| 键 | 含义 |
|---|---|
| `match_candidate_count` | 本轮候选基线条数 |
| `match_entity_count` | 产出的实体数 |
| `match_new_count` / `match_changed_count` / `match_affected_count` | 三类计数 |
| `match_low_confidence_count` | 低置信条数 |
| `match_diff_degraded_count` | **降级的章节数**（口径：不是实体数） |
| `match_upstream_truncated` | 上游命中是否被截断 |
| `match_entity_truncated` | 实体数是否被截断 |
| `match_graph_snapshot_missing` | 图快照是否缺失 |
| `match_roots` | 分析根章节 id 列表 |

### 5.6 端点 8（`run-logs`）的口径（T245）

| 项 | 口径 |
|---|---|
| 数据源 | **`llm_run_logs`**（`task_type='incremental_match'`）——**不是 `audit_logs`** |
| 回答的问题 | 「这轮匹配**调了几次模型**、耗时多久、有没有失败」；`audit_logs` 回答的是「谁在何时做了什么操作」，两者互不替代 |
| 一条 = | **一次匹配任务**（不是一次 HTTP 调用）；`call_count` 是任务内的模型调用次数（如 71 个实体 → `call_count=71`） |
| 字段 | `id` / `task_type` / `provider_name` / `model` / `template_version` / `call_count` / `latency_ms` / `status` / `error_code` / `error_message` / `created_at` |
| 排序 / 分页 | 按 `id` **倒序**；`page ≥ 1`、`page_size` 1~100（默认 20）；信封 `{items, total, page, page_size}` |
| 归属校验 | 先 `load_analysis` 校验分析归属本项目 → 跨项目 **404** |
| 空列表 | **200 + 空 `items`**（不是 404） |
| 权限 | 成员只读（`ensure_readable`）；非成员 403 |
| **不返回** | Prompt 正文 / 模型原文 / token 金额——`llm_run_logs` 表里没有，也不该有（`audit_logs` 才有「谁做了什么」） |

> **为什么不做成「实时日志流」**：实时进度由 `scope-progress`（端点 3）承担，`run-logs` 是**事后留痕**。两者数据源不同、生命周期不同，**不合并**。

### 5.7 端点 9（采纳）的 `parent_module_name` 口径（T246）

**背景（阻断级缺陷）**：Tab ② 的「所属模块」原来只能从**基线已有模块**里选——全新模块里的新功能、或模型没映射到已有模块时，**用户根本没法选**，采纳被硬卡住。

**请求体新增字段**（`NewDraftAdoptIn`）：`parent_module_name: str | None = None`，与既有 `parent_id` 并存，**`parent_id` 优先**。

| 入参 / 状态 | 后端行为（`new_drafts._resolve_or_create_module`） |
|---|---|
| `parent_id` 有值 | 走原逻辑（父级存在 + 类型匹配），**零改动** |
| `parent_id` 空、`parent_module_name` 有值 → **同名活跃**模块存在 | **复用**该模块（不新建） |
| `parent_id` 空、`parent_module_name` 有值 → **无同名**模块 | **自动新建** `baseline_modules`（`source_type='document_derived'`）后再挂载 |
| 同名模块**已归档** | **400 `ADOPT_TARGET_INVALID`**——不新建，避免出现两个同名模块 |
| 两者都空（`entity_type='function'`） | **400 `ADOPT_TARGET_INVALID`**（原逻辑不变） |
| 模块名空白 / 超过 128 字 | **400 `ADOPT_TARGET_INVALID`**（上限与 `baseline_modules.name VARCHAR(128)` 对齐） |

- **归一化**：连续空白压成单空格、首尾去空白（`" ".join(name.split())`）。
- **审计可区分「复用」与「新建」**：`after_data` 带 `parent_module_id` / `created_module_id` / `created_module_name`。
- **模型侧的初始判断**：新增类结果多一个 `target_module_name`；**模型在基线里找不到对应模块时必须给 `null`**，草稿的「所属模块」留空交给用户填，**不许硬凑旧模块**。
- **前端**：下拉支持直接敲入模块名，候选里把「不存在于基线的名字」标成「（将新建）」，同名只列一次（已有模块优先）。

---

## 6. 前端

### 6.1 组件拆分（**全部新建**，不动旧组件）

| 组件 | 文件 | 职责 |
|---|---|---|
| `MatchAnalysisPanel` | **新建** `web/src/pages/MatchAnalysisPanel.tsx` | 页面骨架：顶部区 + 左树 + 右 Tab |
| `MatchChapterTree` | **新建** `web/src/pages/MatchChapterTree.tsx` | 可勾选章节树（复选框 + 类别角标 + 扩散徽标 + 搜索） |
| `MatchEntityTable` | **新建** `web/src/pages/MatchEntityTable.tsx` | 主表（8 列 + 固定行高 + 理由截断 + 【应用变更 (N)】） |
| `MatchNewDraftPanel` | **新建** `web/src/pages/MatchNewDraftPanel.tsx` | Tab ② 新增实体队列（【采纳并写入基线 (N)】） |
| `MatchDiscardedPanel` | **新建** `web/src/pages/MatchDiscardedPanel.tsx` | Tab ③ 未命中与丢弃明细 |
| `MatchTraceDrawer` | **新建** `web/src/pages/MatchTraceDrawer.tsx` | 详情抽屉四段（摘要 / 证据 / 上下文 / 链路） |
| `MatchProgressLog` | **新建** `web/src/pages/MatchProgressLog.tsx`（T245） | 实时滚动进度面板：第 N/M 个实体 + 逐行日志，**只滚自己**（绝不 `scrollIntoView` 抢页面滚动）；`initializing` 时显示「正在初始化任务，进度稍后出现…」 |
| `MatchRunLogDrawer` | **新建** `web/src/pages/MatchRunLogDrawer.tsx`（T245） | 运行留痕抽屉（读端点 8）：任务类型 / 模型配置 / 调用次数 / 耗时 / 状态 / 错误 |
| 纯函数 | **新建** `web/src/pages/matchMeta.ts` | 标签映射、理由折叠、CSV 导出、章节树聚合 |
| **兼容补丁** | **改** `web/src/pages/ProjectIncrementalTab.tsx` | **只加一行过滤**（§5.4） |

> **组件拆分阈值**：`specs/验证约定.md` §4.3 要求单组件 ≤ 400 行、且"列表展示"与"复杂表单/抽屉"必须拆分。上表已按职责拆开。

### 6.2 testid 清单（**新命名空间**，不与旧组件冲突）

| testid | 位置 | 用途 |
|---|---|---|
| `match-panel` | 页面根容器 | 断言页面已渲染 |
| `match-create-btn` | 顶部【开始分析】 | 触发建记录 + 异步匹配 |
| `match-tree` | 左树容器 | 断言树存在 |
| `match-tree-node-{chapter_id}` | 树节点 | 定位具体章节 |
| `match-tree-checkbox-{chapter_id}` | 树复选框 | 勾选分析根 |
| `match-tree-tag-{chapter_id}-{category}` | 树上的类别角标 | 断言类别挂在正确节点 |
| `match-tree-badge-{chapter_id}` | 树上的扩散徽标 | 断言跳数 |
| `match-tree-select-all` / `match-tree-invert` / `match-tree-clear` | 树顶三个按钮 | 全选 / 反选 / 清空 |
| `match-tree-search` | 树顶搜索框 | 搜索章节 |
| `match-progress` | 进度条容器 | 断言异步进度可见 |
| `match-tabs` | 右侧 Tab 容器 | 断言三大 Tab |
| `match-tab-entities` / `match-tab-drafts` / `match-tab-discarded` | 三个 Tab | 切 Tab |
| `match-entity-table` | 主表 | 断言表存在 |
| `match-entity-row-{id}` | 主表行 | 定位具体行 |
| `match-entity-reason-{id}` | 判定理由单元格 | 断言截断与点击 |
| `match-apply-btn` | **【应用变更 (N)】** | 断言按钮文案与数量 |
| `match-adopt-btn` | **【采纳并写入基线 (N)】** | 断言按钮文案与数量 |
| `match-trace-drawer` | 详情抽屉 | 断言抽屉打开 |
| `match-trace-section-{summary\|evidence\|context\|path}` | 抽屉四段 | 断言四段都在 |

> **旧组件的 testid 一个都不删**（旧轨仍在用）。

### 6.3 词汇落地（前端文案逐字）

| 位置 | 文案 |
|---|---|
| 主表按钮 | `应用变更 (N)` |
| Tab ② 按钮 | `采纳并写入基线 (N)` |
| 顶部提示条 | "本次锚定基线 **v1.4** · 文档 **V3**。实体的**新增 / 变更 / 受影响**由大模型按「防呆匹配规则」判定；置信度 < {threshold} 的行标为待人工确认，不会自动写入基线标签。" |
| 树旁说明 | "章节上的类别是**派生展示**（来自该章节下的基线实体），不能直接改；要改请到基线管理打标，或在结果表勾选后点【应用变更】。" |
| 409 报错提示 | "该实体在同一基线版本下已有同类型标签，本批未写入任何标签，请先到基线管理清除后重试。" |
| 顶部按钮链 | **三个按钮平铺**：【开始分析】/【⬇ 导出 CSV】/【运行留痕】。~~`⋯ 更多` 下拉~~ **已删除**（T245）——下拉把高频动作（导出 / 留痕）藏进二级菜单，属于对「平铺」红线的破坏。**结清**不在本页面：它走基线管理页既有的「增量变更结清」卡片 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单

| # | 文件 | 改什么 | 为什么必改 |
|---|---|---|---|
| 1 | `tests/e2e/test_incremental_ui.py` 等 5 个 e2e 文件 | **零改动**（前端过滤是**渲染层**过滤，接口返回不变，断言不受影响） | — |
| 2 | `scripts/check_frontend_contract.py` | `EXPECTED_ENDPOINTS`（10 → **16**）+ `EXPECTED_PAIRS`（15 → **25**，含 T245 的 `MatchRunLogOut` / `MatchRunLogPageOut` 两对、`NewDraftOut` 加 `parent_module_name`）+ `PAIRS` 加新 schema 对 | 新端点必须进检查范围（裁决 ⑨） |

> **本期对既有测试的改动只有契约脚本一处**。既有 e2e 全部不破。

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 是否受影响 | 为什么不破 |
|---|---|---|
| `test_impact_api.py` 的响应字段集 | 否 | 既有端点响应体不变 |
| `test_impact_entities.py` 的 `via_chapters` / `hops` / `strength` | 否 | `graph_walk.walk` 零改动，反向能力是新增函数 |
| `test_impact_review.py` 的 `DUPLICATE_LABEL` 409 | 否 | 复用既有错误码与既有服务函数 |
| `test_impact_settle.py` 的行数不变 | 否 | 结清端点零改动 |
| `test_new_drafts_adopt.py` 的 `source_method='incremental_new'` | 否 | `adopt_draft` 零改动 |
| 5 个 e2e 文件盯 `incremental-conclusion-table` 的判据 | 否 | 旧组件与旧端点全部保留；新链路记录在旧页面**不可见**（前端过滤） |
| `graph_walk` 全部单测 | 否 | 既有 `walk` / `build_adjacency` 一字不改 |
| `chapter_diff` 全部单测 | 否 | 新建 `text_diff.py`，不改 `chapter_diff.py` |
| `mock.py` 的 6 个既有分支 | 否 | 只**新增** MATCH 分支，既有分支一个字节不改 |
| `models/llm.py` 的 6 个既有枚举值 | 否 | 只**新增** `incremental_match` |

### 7.3 AC 清单

> 编号连续：**AC-368 ~ AC-398**（14 期最后一号 AC-367）。共 31 条。

#### A 组 · 分析根与树（AC-368 ~ AC-371）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-368** | 给定一个项目与一份生效文档版本 / 当打开新页面 / 则左侧章节树列出该版本的**全部章节**，每个节点带 `match-tree-node-{id}`；树**可勾选**，勾选状态与 `root_chapter_ids` 一致 |
| **AC-369** | 给定章节树已渲染 / 当点【全选】/ 则所有章节被勾选；点【反选】则勾选与未勾选对调；点【清空】则全部取消；三个按钮各自有独立 testid |
| **AC-370** | 给定章节树已渲染 / 当在搜索框输入标题片段 / 则只显示标题匹配的章节（**已勾选的章节保持勾选状态**），清空搜索后恢复 |
| **AC-371** | 给定一次分析完成 / 当查看左树 / 则每个章节节点右侧展示该章命中实体的**类别聚合**（新增 / 变更 / 受影响），且这些角标**只读**（点击不改变勾选状态） |

#### B 组 · 判定与分类（AC-372 ~ AC-377）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-372** | 给定一个需求侧实体与一组候选基线功能 / 当模型返回 `match="modify"` / 则该行落库 `category='changed'`，`matched_target_id` 为模型选中的基线 id，`reasons` 原样保存 |
| **AC-373** | 给定同上 / 当模型返回 `match="depend"` / 则该行落库 `category='affected'` |
| **AC-374** | 给定同上 / 当模型返回 `match="null"` / 则该行落库 `category='new'`，`matched_target_id` 为 **NULL**，`impact_level='none'`，且**同时在既有 `baseline_new_drafts` 表**写一行 `status='pending'`、`label_type='new'` 的草稿 |
| **AC-375** | 给定模型返回的 `matched_target_id` **不在本轮候选清单**内 / 当落库前校验 / 则该条**不落 `incremental_match_results`**，进 `discarded` 且 `code='MATCH_TARGET_OUT_OF_CANDIDATES'` |
| **AC-376** | 给定模型返回 `reasons=[]`（无理由）/ 当落库前校验 / 则该条**不落库**，进 `discarded` 且 `code='MATCH_NO_REASON'` |
| **AC-377** | 给定模型返回 `match!="null"` 且 `impact_level="none"`（自相矛盾）/ 当落库前校验 / 则该条**不落库**，进 `discarded` 且 `code='MATCH_CONTRADICTORY'` |

#### C 组 · L2 代码护栏（AC-378 ~ AC-380）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-378** | ⚠️ **已被 15.5 hotfix 变更（2026-12-16）——原文保留供追溯，不是现行口径**。<br>**原**：给定一个**参数 / 阈值 / 次数类**需求实体（名含「次数」「上限」「时长」「阈值」「有效期」「频率」「重试」「超时」「锁定」）且模型判 `match="null"` / 当执行 L2 护栏 / 则该条被**强制改判**为 `category='changed'`，`guard_note='forced_modify_by_constraint_keyword'`，**不判为新增**。<br>**现行**：同一输入 / 则该条**保持模型判定**（`match="null"` → `category='new'`，**不改判**），**并**在 `guard_note` 留 `constraint_keyword_hint` 提示（建议人工确认）。<br>**变更原因**：真 bug——全新功能「文件分享」（有效期 7 天、访问上限 20 次）被模型判 `null`（新增，理由完全正确）却被护栏强改成 `changed` 并匹配到不相干基线；**改判后用户无法纠正**（主表的 `changed` 行没法改成 `new`）。详见 §3.2.2。 |
| **AC-379** | 给定候选基线命中**运维侧词**（数据库 / 口令 / 运维 / Session / 防护 / 入侵 / 漏洞）而需求实体属业务侧 / 当装配候选 / 则该候选**被剔除**，且 `discarded` 留有剔除痕迹 |
| **AC-380** | 给定候选中存在**入口 / 页面类**（名含「入口」「页面」「按钮」「列表页」）且同时存在功能实体候选 / 当装配候选 / 则入口类候选**被降权剔除**，最终匹配指向功能实体候选 |

#### D 组 · 图扩散与防爆炸（AC-381 ~ AC-384）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-381** | 给定勾选的根章节在引用图里**被其它章节引用** / 当跑扩散 / 则**上游**方向命中那些引用方章节，且它们在左树上有「上游 N 跳」徽标 |
| **AC-382** | 给定上游扩散配置为 `upstream_max_hops`（任意值）/ 当执行 / 则实际跳数被**钳制在 1~2**：`0 → 1`、`1 → 1`、`2 → 2`、`99 → 2`、`-1 → 1`，**不报错** |
| **AC-383** | 给定一条上游路径的**路径置信度 < 0.5** / 当执行 / 则该路径**被丢弃**，不产生受影响实体 |
| **AC-384** | 给定单个分析根的上游命中章节 **> 50** / 当执行 / 则**截断**并在 `stats.match_upstream_truncated` 标记，**不静默丢弃** |

#### E 组 · Diff 与降级（AC-385 ~ AC387）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-385** | 给定一段**不超过 2000 字**的章节正文与其基线侧对应正文 / 当比对 / 则产出**行级 hunks**（含 `+行` / `-行` / 上下文行），`diff_excerpt.degraded` 为 **false** |
| **AC-386** | 给定一段**超过 2000 字**的正文 / 当比对 / 则**降级为段落截取比对**：`diff_excerpt.degraded=true` 且 `degraded_reason='text_too_long'`，**`stats.match_diff_degraded_count` 计数（口径 = 降级的章节数）**；**不输出字符级高亮**；该条**仍然产出结论** |
| **AC-387** | 给定基线侧章节正文**定位不到**（基线实体没有 `source_version_id` / `source_chapter_id`）/ 当锚定 / 则该实体**不参与 Diff**，直接进候选清单，且在结果里标记 `diff_source='unavailable'` |

#### F 组 · 固化到基线 · 双通道（AC-388 ~ AC-394）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-388** | 给定主表勾选了 N 行 `category='changed'` / 当点【应用变更 (N)】/ 则该 N 行在 **`baseline_labels`** 各有一条 `label_type='changed'` 的**生效标签**，且在 **`incremental_labels`** 各有一条**映射行**（`analysis_id` 指向本次分析） |
| **AC-389** | 给定主表勾选了 N 行 `category='affected'` / 当点【应用变更 (N)】/ 则该 N 行在 `baseline_labels` 各有一条 `label_type='affected'` 的生效标签，且在 `incremental_labels` 各有一条映射行 |
| **AC-390** | 给定主表勾选的一行，其**同一基线版本下已有同类型生效标签** / 当点【应用变更 (N)】/ 则返回 **409 `DUPLICATE_LABEL`**，且**本批未写入任何标签**（事务原子性：已写入的同批标签全部回滚），**不得静默成功**、**不得部分成功** |
| **AC-391** | 给定 Tab ② 的一条 `status='pending'` 草稿 / 当点【采纳并写入基线 (N)】/ 则**新建**一条 `baseline_functions`（或 `baseline_feature_points`）行、`source_method='incremental_new'`，并在 `baseline_labels` 写一条 `label_type='new'` 的生效标签，草稿状态变 `adopted` |
| **AC-392** | 给定 Tab ② 的一条草稿，采纳时**缺父级 id** / 当点【采纳并写入基线 (N)】/ 则返回 **400 `ADOPT_TARGET_INVALID`**，且**不创建任何实体行**、草稿状态**不变**（仍为 `pending`） |
| **AC-393** | 给定主表与 Tab ② 各有一行 / 当查看页面 / 则两个按钮**同时存在**且 testid 不同（`match-apply-btn` / `match-adopt-btn`）；**不存在**任何同时接受"建实体 + 打已有实体标签"的接口 |
| **AC-394** | 给定主表已渲染 / 当查看类别列 / 则**只有 `changed` 与 `affected` 两类**，**不含 `new`**（新增只在 Tab ②）；`impact_level='none'` 的行**不出现**在主表（`none` 只用于新增类） |

#### G 组 · 词汇与页面结构（AC-395 ~ AC-398）

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-395** | 给定新页面 / 当查看所有可见文案 / 则**不出现**「评审回写」「评审通过」字样；主表按钮文案为 `应用变更 (N)`，Tab ② 按钮文案为 `采纳并写入基线 (N)` |
| **AC-396** | 给定主表已渲染 / 当查看「判定理由」列 / 则该单元格**单行省略**（`scrollWidth > clientWidth` 且行高 ≤ 40px），**点击**文字打开详情抽屉，**不出现** Popover 悬浮层 |
| **AC-397** | 给定详情抽屉已打开 / 当查看内容 / 则**四段都在**：判定摘要（含模型 `reasons` 原文 + 护栏留痕）、证据（diff hunks 或降级提示）、上下文（候选清单 + 命中段落）、传导链路（可读章节名链 + 逐跳置信度） |
| **AC-398** | 给定一次新链路的分析记录 / 当打开**旧页面**的「增量分析」Tab / 则该记录**不出现在分析记录列表里**（前端按 `template_name` 过滤）；`GET /analyses` 接口的响应**不变**（含这条记录） |

---

## 8. 非功能

| 维度 | 要求 |
|---|---|
| 性能 | 批量联表（按 `target_type` 分组，两次 `IN`），禁止 N+1；候选清单整轮渲染一次；章节树聚合纯函数 + `useMemo` |
| **并发** | 匹配在**后台线程**执行，**自己开 session**（`session_scope()`），不复用请求 session；**不占住 worker 线程** |
| 响应体体积 | `diff_excerpt` 单条 ≤ 2000 字；`graph_path` ≤ 10 跳（**只存 id**）；`reasons` ≤ 1000 字符 |
| 兜底 | 所有 `system_settings` 配置缺失或非法 → **回落默认值 + warning，绝不失败**（沿用 `diffusion_config` 约定） |
| 安全 | 名字查询必须带 `project_id` 过滤（跨项目 id 返回 `None`）；后台线程的 session 必须带 `project_id` 约束 |
| 兼容性 | 旧分析记录（无 `root_chapter_ids`）不受影响；新链路记录在旧页面不可见 |
| 无障碍 | 树的类别角标带 `aria-label`；复选框带 `aria-label` 说明「纳入本次分析范围」 |

---

## 9. 依赖与影响

| 依赖 | 状态 |
|---|---|
| 05 期 `apply.write_labels` / `resolve_revision` | **复用，零改动** |
| 13 期 `new_drafts.adopt_draft` / `list_drafts` | **复用，零改动**（Tab ② 的草稿列表也复用既有端点） |
| 13 期 `baseline_new_drafts` 表 | **复用，零改动** |
| 14 期 `graph_walk`（反向能力新增） | 扩一个函数 |
| 14 期 `chapter_graph_snapshots` | 复用 |
| 12.9 期 `app/common/progress.py` | **复用，零改动**（异步进度） |
| 04 期 `baseline_labels` 体系 | **复用，零改动** |
| 04 期 `app/baselines/references.py` | **零改动**（自动识别新链路记录为"分析引用"） |
| 06 期 `get_provider` / `parse_llm_json` / `record_run` | **复用** |
| `app/llm/mock.py` | **加一个分支**（既有分支不动） |
| `app/models/llm.py` | **加一个枚举值**（既有值不动） |
| `scripts/check_frontend_contract.py` | **本期要扩**（T243） |

**影响面**（修订后）：

| 层 | 新建 | 改 | 说明 |
|---|---|---|---|
| **后端** | **8** | **5** | 新建：`models/incremental.py` 的新模型、`migrations/0037`、`anchor.py`、`text_diff.py`、`match_prompt.py`、`match_context.py`、`matcher.py`、`match_config.py`、`match_router.py`（**9 项**）；改：`models/incremental.py`、`models/llm.py`、`graph_walk.py`、`service.py`、`schemas.py`、`app/llm/mock.py`（**6 项**） |
| **前端** | **9** | **3** | 新建 8 个组件（含 T245 的 `MatchProgressLog` / `MatchRunLogDrawer`）+ `matchMeta.ts`；改：`api/index.ts`、`ProjectDetailPage.tsx`、`ProjectIncrementalTab.tsx`（**兼容补丁，1 行过滤**） |
| **测试** | **10 新建** | **3 改** | 新建：`test_anchor` / `test_text_diff` / `test_graph_reverse` / `test_match_prompt` / `test_matcher_guards` / `test_match_api` / `test_match_run_logs_api`（T245）/ `test_new_drafts_adopt_by_name`（T246）/ 2 个 e2e；改：`test_impact_api`、`test_new_drafts_migration`、`test_matcher_guards`（追加 6 条护栏用例） |
| **迁移** | **2**（`0037` / `0038`） | — | `0037`：建 1 表 + 加 1 列 + 扩 1 个 CHECK + 播种 1 模板；`0038`：`incremental_match_results.target_module_name` + `baseline_new_drafts.parent_module_name`（§4.5） |

> **T245 / T246 的追加改动（收官后补记）**：后端 `matcher.py` / `match_prompt.py` / `new_drafts.py` / `impact_router.py` / `service.py` / `schemas.py` / `match_router.py` / `baselines/constants.py` + 两个模型文件；迁移 `0038`；前端 `MatchNewDraftPanel.tsx`（下拉可输入）+ 3 个页面组件（面板 / 进度 / 左树）；契约脚本 16 端点 / 25 对。

> **口径说明**：后端"新建"含 `app/models/incremental.py` 里的新模型类（与该文件的既有 4 个模型零改动并存），"改"含该文件本身——**同一文件在两列都出现**是因为它既要加新模型，又要保证既有模型不动。

---

## 10. 风险与规避

| # | 风险 | 表现 | 规避 |
|---|---|---|---|
| 1 | **候选清单再次被收窄**（12.10 期事故重演） | 模型只有 1 个候选 → 所有实体都往它身上靠 | 复用 12.10 期修复后的 `approved_entities` 口径；`stats.match_candidate_count` 暴露候选条数；**< 3 条打 WARN** |
| 2 | **上游扩散爆炸** | 根章被大量章节引用 → 受影响实体爆炸 | **四道闸**：跳数硬上限 2 / 置信度 < 0.5 丢弃 / 单根 50 章截断 / 徽标只标跳数（§3.6） |
| 3 | **超长文本卡死请求线程** | `SequenceMatcher` 在长文本上是 O(n²) | **2000 字硬阈值 → 降级为段落截取比对**；严禁强算字符级差异（§3.7） |
| 4 | **逐实体 LLM 调用量巨大** | 100 个实体 × 数十秒 = 数十分钟 | **异步 + 进度轮询**（裁决 ⑧）；实体数上限 100；后台线程**不占 worker** |
| 5 | **`llm_run_logs` CHECK 违约** | 传 `incremental_match` → MySQL 3819 → 500 | 迁移 `0037` **扩 CHECK**（§4.3）；ORM 侧同步加枚举 |
| 6 | **`MockProvider` 无 MATCH 分支** | e2e 全绿但结果全空（假绿） | 加分支（F20）；**e2e 必须断言三类清单非空**，不能只断言页面不报错 |
| 7 | 运维侧词表 / 约束词表**过宽** | 正常业务词被误判 | 词表**逐条带单测**；命中后是**改判 / 剔除候选**而非丢弃结论 —— ⚠️ **15.5 hotfix 后约束词这一路已改为「仅提示不改判」**，见 §3.2.2 |
| 8 | L2 护栏与 L1 规范**互相打架** | 模型判 modify，护栏强制 affected | 护栏**只在规范未覆盖的确定性场景生效**，其余放行 |
| 9 | 反向遍历**破坏既有 `graph_walk` 语义** | 第二遍 / 波及分析结果漂移 | 反向能力**新增函数**，不改 `walk`；既有单测逐条回归 |
| 10 | 新旧双轨**跨轨撞标签 409** | 用户困惑 | UI 明确提示；**409 精准报错 + 整批回滚语义说清**（§3.4.1） |
| 11 | 章节树勾选**被误解为"断言这章变了"** | 用户以为勾了就等于标记变更源 | 文案与命名严格区分：勾选 = **分析范围**；徽标 `◉根` 不叫"变更源" |
| 12 | 「固化」被误解成**要走审批流** | 用户等第二轮、看不到生效 | 词汇统一为【应用变更】/【采纳并写入基线】/「固化到基线」；点击后**立即落库并提示生效条数** |
| 13 | 两个固化按钮被合并成一个 | 用户意图无法表达、后端无法推断 | **硬红线**：两个独立端点 + 两个独立 testid（AC-393） |
| 14 | 匹配结果**重复运行产生重复行** | 同一次分析跑两次 → 结果翻倍 | 重跑前**清掉本轮 active 行**再重写（`status` 机制沿用结清口径） |
| 15 | 固化并发 | 【应用变更】与【采纳并写入基线】同时点 | 依赖既有 `uk_blabels_active` 唯一键兜底，后到者收到 409，**不做应用层分布式锁** |
| 16 | **e2e 清理不认新表** | `cleanup_e2e_data` 按外键顺序硬编码表清单；新表不在清单里 → 删分析记录时若 FK 非 CASCADE 就会挡住 | `incremental_match_results` 的 FK 是 **CASCADE** → 删分析记录自动级联；**但仍要在清理清单里显式加一行**（T241） |
| 17 | e2e 造数复杂 | 需要章节 + 基线 + 图边 + 快照 | 复用 `tests/e2e/support.py`；造数后**立即登记项目 ID / 用户名 / 用途** |
| 18 | 后台线程的 session 生命周期 | 复用请求 session → 响应返回后 session 已关闭 → 后台线程报错 | 后台线程**自己开 session**（`session_scope()`），**不复用请求 session**（§5.3） |

---

## 11. 后续期登记

> 任务号已占位（T245 ~ T247），下一期开工时**从 T245 起连续编号**，不重号。

| # | 任务号 | 议题 | 内容 | 状态 |
|---|---|---|---|---|
| 1 | **T245** | 新链路的「结清」 | 新链路结果也支持结清归档（当前只有旧轨有） | **阻塞中**：需要先决定新链路结果与 `incremental_labels` 的对应关系 |
| 2 | **T246** | 上游扩散的 UI 交互 | 让用户在前端直接调上游跳数 / 开关（本期只读配置） | **可直接做** |
| 3 | **T247** | 增量分析的「基线精准比对」升级到**字符级** | 长文本的字符级高亮 | **阻塞中**：需先解决 O(n²) 性能问题（分块 diff / Myers 算法） |
