# 13.5 期 · 变更波及分析的 UI 与体验优化 · 规格

> 对齐需求：用户 2026-12-05 提出的 6 条 UI / 体验问题（标签墙脱节、链路与实体断开、
> 溯源裸 ID、缺判定理由、看不到新增实体、两 Tab 同时输出），及 4 项拍板决策。
> 上游：13 期（章节关联图谱的多跳下游消费，T188 ~ T203，已归档）。
> 整体方案：`.trae/documents/13.5-impact-analysis-ux.md`（拍板记录见其 §9）。
> 本文是待 Review 的规格，**未写任何业务代码**。评审通过后才拆任务落地。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| 本期做什么 | 把 13 期的「变更波及分析」从「能跑通」升级为「业务用户看得懂、愿意用」：① 章节树节点直接打标签 + 标签墙升级为可点选聚合筛选 + 双向联动；② 链路区与实体表双向对照；③ 溯源路径显示可读章节名；④ 实体表新增「判定理由」列；⑤ 消除「新增实体去哪了」的认知误解；⑥ 调整两个 Tab 的流程叙事（**方案 A，零后端流程改动**） |
| 业务问题 | 13 期把能力做出来了，但**业务用户看不懂**：标签与章节树脱节、链路与实体断开、溯源只给裸 ID、缺判定依据、找不到新增实体、两个 Tab 同时输出让人不知道先看哪个 |
| 主战场 | **前端**（6 个问题里 5 个纯前端）；后端只做「只读联表补 2 个字段」这一件事 |
| 后端接口改不改 | **改 1 个既有响应**（`ImpactEntityOut` 加 2 个只读字段），**零新增端点**，**零写库**，**零迁移** |
| 表结构改不改 | **零变更**。迁移 head 保持 `0034` |
| 权限 | **零改动**（沿用 13 期：访客 403 `GUEST_NOT_ALLOWED`；结清限管理员） |
| AC 编号区间 | **AC-324 ~ AC-337**（上一期最大 AC-323） |
| 任务号区间 | **T204 ~ T211**（上一期最大 T203） |
| 迁移号 | **无**（本期零迁移） |
| 既有测试改动 | **2 处**（① 后端 `test_impact_api.py` 字段集断言因响应新增字段连带更新；② 13 期 e2e `test_ac_313_...` 的链路明细交互步骤改点 Popover），**均需报备** |

### 0.1 四项拍板（2026-12-05，用户确认）

| # | 议题 | 拍板结论 |
|---|---|---|
| **D1** | ④ 的字段粒度 | **只做 `rationale` + `baseline_content`，不取章节 `content`**；完整 diff 留 P3 后续期 |
| **D2** | ⑥ 引导条位置 + 状态机 | **引导 Alert 放【结论总览】Tab 顶部**（不做抽屉全局横幅）；**仅前端二次确认**，不实现方案 B 状态机 |
| **D3** | ② 链路明细形态 | **链路明细放 Popover**，**保留 `impact-paths-collapse` testid**，适配既有 e2e |
| **D4** | 交付形态 | **输出三件套** `spec.md` / `plan.md` / `tasks.md`，**单 Task 文件数 ≤ 5** |

---

## 1. 背景与问题

### 1.1 用户实际体验问题清单

| # | 用户原话（归纳） | 优先级 | 后端改动 | 量级 |
|---|---|---|---|---|
| ① | 「标签墙与章节树脱节，直观性差；希望标签直接打在章节树对应节点上，保留标签墙做聚合筛选，支持双向联动」 | **P1** | 无 | 前端中 |
| ② | 「章节链路区域和下方受影响实体表格信息断开，无法把实体和传播链路做关联对照，链路面板价值感知弱」 | **P1** | 无 | 前端小偏中 |
| ③ | 「受影响实体表格悬浮【溯源章节路径】只展示原始 ID，业务用户无法识别」 | **P0** | 无 | 前端小 |
| ④ | 「希望新增『理由』字段，说明判定依据，理想是展示基线原有内容 + 本次文档变更内容」 | **P0**（理由）/ **P3**（完整 diff） | **有**（只读联表补 2 字段） | 后端小 + 前端小 |
| ⑤ | 「只能看到变更 / 受影响 / 未变更，看不到新增实体，不确定是没分析出来还是 UI 没展示」 | **P0** | 无 | 前端极小 |
| ⑥ | 「两个 Tab 同时输出结果；期望先在变更波及分析确认，再产出结论总览，又担心两步太复杂」 | **P1** | 无（方案 A） | 前端小 |

> **优先级口径**：P0 = 业务用户「看不懂 / 用不了」，不修会误判数据；P1 = 明显影响效率与信任；P2 = 锦上添花；P3 = 成本高、收益待验证。

### 1.2 现状事实盘点（落到文件:行号）

| # | 事实 | 位置 | 含义 |
|---|---|---|---|
| F1 | 「标签墙」= 波及面板顶部 `impact-seed-list` 的种子 Tag 列表，每颗 Tag = 一个种子章节 + 来源标签 | [IncrementalImpactPanel.tsx](file:///d:/aitest_copilot/web/src/pages/IncrementalImpactPanel.tsx#L259-L268) | 用户说的「标签墙」就是它 |
| F2 | 旁边的「章节树」= `ChapterPicker` 的手动种子多选树，**节点只渲染 title，零标签** | [ChapterPicker.tsx](file:///d:/aitest_copilot/web/src/pages/ChapterPicker.tsx#L38-L44) | ① 的根因：树与标签是两套数据、零关联 |
| F3 | 链路区（Collapse）与实体表是**两个独立板块**，实体表拿不到链路上下文 | [IncrementalImpactPanel.tsx](file:///d:/aitest_copilot/web/src/pages/IncrementalImpactPanel.tsx#L278-L299) | ② 的根因：没有共享的「路径索引」 |
| F4 | 实体表「溯源章节路径」tooltip 拼的是 `#${via_chapters.join('→')}` —— 纯裸 ID | [ImpactEntityTable.tsx](file:///d:/aitest_copilot/web/src/pages/ImpactEntityTable.tsx#L136-L148) | ③ 的根因 |
| F5 | `ImpactEntityOut` **无 rationale 字段**；`via_chapters` 只有 `(from, to)` 两个 id，**不是完整祖先链** | [schemas.py](file:///d:/aitest_copilot/app/incremental/schemas.py#L307-L325) | ④ 的根因（数据层缺字段） |
| F6 | 结论表 CHECK 只允许 `changed/affected/unchanged` —— **`new` 永远进不了实体表** | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L260-L263) | ⑤ 的根因：**这是设计而非缺陷** |
| F7 | 「结论总览」Tab 里同时挂着：变更实体清单 + 草稿面板 + 局部结论 + 丢弃明细 + 第二遍 + 产出 | [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L298-L376) | ⑥ 的根因：两个 Tab 的内容边界不清 |
| F8 | 基线实体有 `description / ui_elements / constraints / expected_results` 四段内容 | [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L104-L115) | ④「基线原有内容」的现成数据源 |
| F9 | `incremental_conclusions.rationale` 与 `.confidence` 都已落库 | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L282-L283) | ④「判定依据」的现成数据源 |
| F10 | 草稿表 `baseline_new_drafts` 已有 `status='pending'` 索引与 `GET /new-drafts?status=pending` 端点（**13 期 AC-316 / AC-317 / AC-319**） | [baseline_new_drafts.py](file:///d:/aitest_copilot/app/models/baseline_new_drafts.py#L158-L163) | ⑤ 草稿计数可**零新增端点**取得 |
| F11 | 抽屉宽度固定 920px | [ProjectIncrementalDrawer.tsx](file:///d:/aitest_copilot/web/src/pages/ProjectIncrementalDrawer.tsx#L407) | ② 决定**不**做左右双栏同屏 |
| F12 | 波及扫描全程只读不落库；写操作只有评审回写 / 草稿采纳 / 结清 | [impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L667-L710) | ⑥ 方案 B 需要新增「确认状态」载体 |
| F13 | `baseline_labels` 唯一键 `active_key` = `revision_id : target_type : target_id : label_type` | [baseline.py](file:///d:/aitest_copilot/app/models/baseline.py#L34-L37) | 手工打标与评审回写**互斥**的根因 |
| F14 | 评审回写复用 `apply.resolve_revision`（取项目内已有 `submitted` 快照，否则新建一份） | [impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L825-L827) | F13 的另一半：同版本同目标同类型 → 409 `DUPLICATE_LABEL` |
| F15 | 章节**本身没有标签**——标签是基线实体的属性 | 13 期 spec §3.1 | ① 的语义基础：章节树标签是**派生展示** |
| F16 | 结论总览的 6 块内容来自 4 个不同接口，触发时机各不相同 | 见 §3.4 | ⑥ 的机制事实：两条线**互相独立** |

### 1.3 关键判断：为什么 ① ② ③ ⑤ 能纯前端解

`GET /impact` 的响应里已经包含了做联动所需的**全部信息**，只是前端没用起来：

| 需要什么 | 响应里已有 | 字段 |
|---|---|---|
| 章节树结构 | `listChapters` 返回嵌套树（前端已有） | [api/index.ts](file:///d:/aitest_copilot/web/src/api/index.ts#L270-L279) |
| 每个章节的实体标签 | `entities[].label_type` + `entities[].chapter_id` | `ImpactEntityOut` |
| 每个章节的波及状态 | `paths[].from/to_chapter_id` + `hops` + `strength` | `ImpactPathOut` |
| 哪些章节是种子、来源是什么 | `seeds[].chapter_id` + `source` + `labels` | `ImpactSeedOut` |
| 章节标题（反查用） | `paths[].from/to_chapter_title` + `seeds[].chapter_title` | — |

**结论**：前端拿这三个数组做一次「章节 → 聚合信息」的 join，就能得到树节点的标签与徽标、链路与实体的对应关系、溯源路径的可读标题。**后端一行代码都不用改。**

---

## 2. 范围

### 2.1 本期做

| 能力 | 说明 | 落点 |
|---|---|---|
| **带标签的章节树** | 节点标题右侧挂「实体标签组」（变更/受影响/未变更）+「波及徽标」（种子 / 第 N 跳 + 强度） | ① |
| **种子来源角标** | 种子节点额外标注来源：**手动补充**（紫，醒目）/ **AI 识别**（默认）/ **草稿** / **历史** —— 区分人工干预与自动结果 | ① |
| **标签墙升级为聚合筛选** | 顶部 Tag 墙每颗变可点选：点「变更」→ 章节树只保留含变更实体的章节 + 实体表同步过滤；再点取消 | ① |
| **树 ↔ 表双向联动** | 点树节点 → 实体表滚动定位 + 高亮对应行；点实体行 → 树上对应节点高亮 + 自动展开父级 | ① |
| **「标签是派生展示」提示** | 章节树旁明确写：章节上的标签**不能直接改**，要改请到基线管理给功能/功能点打标，或在实体表勾选后点【评审通过】 | ①（AC-335） |
| **链路区改紧凑表格** | 列 = 起点章节 / 终点章节 / 跳数 / 强度 / 置信度；**逐跳明细放 Popover**；**保留 `impact-paths-collapse` testid** | ② |
| **【评审通过】按钮 tooltip 警示** | 逐字锁定文案：「提示：同一实体同一基线版本不可重复打相同类型标签；若已在基线管理手工打标，再次评审回写将返回 409 冲突。」 | ②（§3.2.1 / AC-337） |
| **实体表加「传导路径」列** | 文字链 `2.1 概述 → 2.2 支付流程`（章节标题从 `paths` + `seeds` 反查） | ② |
| **链路 ↔ 实体双向高亮** | 点链路行 → 实体表对应实体行高亮 + 滚动定位；点实体行 → 链路表对应行高亮 | ② |
| **「传导路径」列的双形态** | 回溯成功 → 完整可读标题链（段数**不超过 `max_hops + 1`**，默认 3 跳即 4 段）；回溯断链 → `via_chapters` 原始两段 id（裸 id 保留在 `title`），**两种形态必须可区分** | ②（AC-336） |
| **溯源路径可读化** | 【溯源章节路径】tooltip 与列内容改为章节标题链；查不到才降级 `章节 #id`，裸 ID 保留在 `title` 属性 | ③ |
| **实体表加「判定理由」列** | 后端补 `rationale` + `baseline_content` 两个只读字段；前端 Popover 显示三段：判定依据 / 基线原有内容 / 传导来源 | ④ |
| **新增实体认知消除** | 实体表顶部说明条「本表只含基线内实体」+ 可点的待处理草稿计数条 + 空态文案区分有无草稿两种情形 | ⑤ |
| **Tab 顺序与徽标** | 【变更波及分析】排在前（序号 ①），【结论总览】排在后（序号 ②）；**默认落点仍是「结论总览」**（见 §3.7） | ⑥ |
| **结论总览引导条** | Tab 顶部固定 Alert，带真实数字（波及实体数 / 待处理草稿数 / 待处理冲突数） | ⑥ |
| **产出前二次确认** | 「应用产出」**恒弹**一次二次确认，**提醒语义**（如实说明两条线独立，**不依赖「是否评审过」**） | ⑥ |
| **后端只读联表** | `ImpactEntityOut` 加 `rationale` + `baseline_content`；通道 A 查询多取 `rationale`/`confidence`；新增批量 `_load_baseline_details`（一次取名 + 四段内容） | ④ |

### 2.2 本期不做（红线，违反即返工）

| 不做 | 为什么 |
|---|---|
| **不做「基线原文 vs 文档变更原文」的完整 diff**（D1） | 没有「基线实体 ↔ 章节正文」的可靠映射，也没有跨版本章节 diff 产物；强行做要靠 LLM 二次比对，成本高且不确定。登记为 P3 后续期 |
| **不取章节 `content` 进响应体**（D1） | `baseline_content` 只含四段结构化字段；带 `MEDIUMTEXT` 正文会让响应体积失控 |
| **不新增「波及评审批次」表、不做流程状态机**（D2） | 本期走方案 A（纯前端叙事 + 前端二次确认提醒）。方案 B 跨表结构 + 三个写接口 + 迁移，单独排期 |
| **不做抽屉全局横幅**（D2） | 引导条只放【结论总览】Tab 顶部 |
| **不改后端写接口的校验逻辑** | ④ 只需读路径补字段；`review` / `adopt` / `skip` / `settle` 四个写端点零改动 |
| **不改 `incremental_conclusions` / `baseline_new_drafts` 表结构**（草稿表见 13 期 AC-316 ~ AC-319） | 本期零迁移，迁移 head 保持 `0034` |
| **不改 13 期的扫描引擎逻辑** | `impact.py` 的种子四通道 / 三跳扩散 / 双通道映射零改动，只加读字段 |
| **不引入 `react-flow` / `d3` 等布局库** | 13 期红线延续。链路区用表格 + 文字链表达 |
| **不把 `new` 标签放进实体表** | 结论表 CHECK 不允许，且 `new` 的载体是草稿表（13 期 D17 / D19，见 AC-316 ~ AC-319） |
| **不物理删除任何标签行 / 结论行 / 草稿行** | 既有红线延续 |
| **不新增顶层 Tab** | 11 期 Tab 收敛红线延续。本期只调整抽屉内两个 Tab 的顺序与文案 |
| **不改变访客拦截与结清权限** | 13 期口径延续：访客 403 `GUEST_NOT_ALLOWED`；结清限管理员 |
| **不做自动滚动定位的动效** | 只做瞬时定位 + 高亮，不引入动画库 |
| **不新增草稿写通道** | 草稿面板零改动（已有编辑 / 采纳 / 丢弃） |

### 2.3 与上游的兼容约束

1. **`GET /impact` 的响应是既有契约**：新增 2 个字段属于**向前兼容的增量**（老前端忽略新字段仍可工作），既有字段**一个都不改**、不删、不改语义。
2. **`impact.py` 的四个扫描阶段（种子 → 扩散 → 映射 → 评审回写 / 结清）逻辑零改动**，只在 `resolve_entities` 的**读出**部分多取两列 + 一次批量联表。
3. **既有前端 testid 一个都不删**：13 期 e2e 的定位全部依赖它们（清单见 plan.md §3.3）。
4. **`via_chapters` 语义不变**：仍是 `(from, to)` 两段；「完整祖先链」由**前端**从 `paths` 回溯拼出，不改后端字段语义。
5. **既有端点零改动**：`router.py`（10 个）、`links_router.py`（8 个）、`impact_router.py`（8 个）的**路径与权限校验**均不动；`impact_router.py` 只在 `scan_impact` 的响应映射里多带 2 个字段。
6. **访客行为不变**：访客仍看不到「变更波及分析」Tab（`isGuest` 条件下不渲染），本期新增的引导条 / 徽标也在访客不可见的抽屉里。
7. **默认落点不变**：抽屉默认仍停在「结论总览」Tab（§3.7 裁决 A）。Tab 的**物理顺序**调换不改变任何既有 e2e 的等待判据。

---

## 3. 业务语义裁决

### 3.1 章节树上的标签是「派生展示」，不是可写字段（裁决：只读 + 筛选）

**裁决**：13.5 期的章节树节点标签 = **该章节下实体的标签聚合**，**只读**；点它 = **筛选**，不是打标。

| 方案 | 对比 |
|---|---|
| **A（采纳）**：只读展示 + 可点选筛选 | 符合 F15「标签属于实体不属于章节」的既有语义；不新增写入通道；不与「评审回写」抢写入权；零后端 |
| B：让章节树可打标 | 要新增章节标签表 + 写入接口 + 与实体标签的同步语义；且**违反 13 期已确立的语义**（标签是实体的属性）；两套标签体系必然分裂 |

**为什么必须写清这条**：用户在评审中提出「在章节树上人工打标签之后，后面怎么操作」——现状是**章节树根本不能打标签**，只有「勾选章节当种子」一种交互。若不写清，用户会一直以为「勾了章节 = 打了标签」。

**真正的写入通道只有两条**（必须在 UI 上明示）：

| 通道 | 入口 | 写什么 | 落库 |
|---|---|---|---|
| ① 手工打标 | 基线管理 → 左侧树选中功能/功能点 → ... 菜单 → 标签 | 给**已存在的基线实体**打 `new/changed/affected/unchanged` | `baseline_labels`（挂项目内最新一份基线版本） |
| ② 评审回写 | 增量分析 → 详情抽屉 → 变更波及分析 → 实体表勾选 → 【评审通过(N)】 | 给**已存在的基线实体**打 `changed/affected` | `baseline_labels` + `incremental_labels` 映射 |

### 3.2 通道 ① 与 ② 互斥（裁决：文案必须警示）

**裁决**：同一实体、同一基线版本、同一标签类型，**不能既手工打标又评审回写**。

- F13：`active_key` = `revision_id : target_type : target_id : label_type`，同一实体同一版本同类型只能有一条**生效**标签；
- F14：评审回写复用的 `resolve_revision` 取「项目内已有 `submitted` 的快照，否则新建一份 `submitted`」——**可能与手工打标所在的 `approved` 快照不是同一份**，但只要最终落在同一 `revision_id` 上就撞唯一索引；
- 撞了就是 **409 `DUPLICATE_LABEL`**，文案 `该对象在同一基线版本下已有同类型生效标签`（[client.ts](file:///d:/aitest_copilot/web/src/api/client.ts#L68)）。

**为什么必须写进 UI**：这是 13 期上线后一个**必然会被踩**的坑——两条路都写同一张表，用户在两个 Tab 之间来回操作很容易撞上。

#### 3.2.1 提示的**具体落点**（评审意见 P1-1，必须落地）

**落点：【评审通过】按钮的 tooltip**（`ImpactEntityTable.tsx` 的 `impact-review-btn`）。

**tooltip 完整文案**（逐字锁定，实施时不得改写）：

> 提示：同一实体同一基线版本不可重复打相同类型标签；若已在基线管理手工打标，再次评审回写将返回 409 冲突。

**为什么落在按钮 tooltip 而不是只写在文档里**：409 是**点击后才会发生**的错误，用户在点之前没有机会读到文档。而这个冲突**完全可以预判**（同实体 + 同版本 + 同类型），所以提示必须**前置到动作发生前**。

**配套约束**：

| 约束 | 说明 |
|---|---|
| **文案逐字锁定** | 上面那句是 AC 的一部分，改写即视为不满足 AC |
| **挂在按钮上而非行上** | 按钮是「写」动作的入口，提示跟着动作走；每行都挂会变成视觉噪音 |
| **不隐藏错误提示** | 真的撞了 409 时，`message.error` 照常显示后端文案 `该对象在同一基线版本下已有同类型生效标签`（既有 `client.ts` 错误码映射零改动） |
| **引导条也带一句** | 结论总览的引导条在「路径选择」层面提示「手工打标与评审回写二选一」（详见 §3.2.2） |

#### 3.2.2 引导条里的**路径选择**提示

引导条（§2.1 ⑥ 第 3 条）在数字之外，还要带一句**路径选择**提示：

> 「同一实体不要既在基线管理手工打标、又用【评审通过】评审回写——同一基线版本下同类型标签只能有一条。」

**为什么两处都要写**：tooltip 是**局部**提示（用户正要点按钮时看到），引导条是**全局**提示（用户还没进波形分析时先知道有这条规则）。两处覆盖不同的认知时刻。

### 3.3 链路 ↔ 实体的对应关系（裁决：前端回溯，不改字段语义）

**裁决**：「传导路径」列由**前端**从 `paths` 逐跳回溯拼出，`via_chapters` 字段语义保持不变。

| 方案 | 对比 |
|---|---|
| **A（采纳）**：前端回溯 | 零后端改动；`paths` 已覆盖全部扩散边，回溯可行；回溯断链时降级两段 + tooltip 保留 ID |
| B：后端把 `via_chapters` 改成完整链 | 改既有字段语义 → 既有测试 `test_impact_entities.py::test_entity_carries_path_info` 断言 `via_chapters == (first.id, second.id)` 会红；且 `via_chapters` 是 13 期已交付契约 |

**回溯算法**（前端）：从 `entities[].chapter_id` 出发，在 `paths` 里找 `to_chapter_id == 当前章节` 且 `path_confidence` 最高的那条，取其 `from_chapter_id` 作为上一步，递归到种子章节。

### 3.4 两条线互相独立（裁决：二次确认是「提醒」不是「拦截」）

**裁决**：⑥ 的二次确认文案必须**如实说明两条线独立**，不得暗示「需先完成波及评审才能产出」。

**机制事实**（F16，展开见 §3.4.1）：

| 线 | 触发动作 | 产出 | 依赖 |
|---|---|---|---|
| 第一遍（章节局部） | 发起分析 | `incremental_conclusions` | 无 |
| 第二遍（全局裁决） | 点【触发第二遍】 | `incremental_decisions` + `incremental_conflicts` | 第一遍成功 |
| 产出（落标签） | 点【应用产出】 | `baseline_labels` + `incremental_labels` | 第二遍成功 + 无待裁决冲突 |
| **评审回写** | 点【评审通过(N)】 | `baseline_labels` + `incremental_labels` | **只依赖扫描结果**，与上面三者无关 |
| 草稿采纳 | 点【采纳】 | 新基线实体 + `baseline_labels` | 与第二遍 / 产出无关 |

#### 3.4.1 「结论总览的数据什么时候出现」（用户提问的正面回答）

| 区块 | 数据来源 | 何时可见 | 依赖波及评审吗 |
|---|---|---|---|
| 分析元信息 | `GET /analyses/{id}` | 分析跑完即有 | 否 |
| **本次变更实体清单** | `GET /changed-entities` | **第一遍跑完就有** | 否 |
| **新增草稿面板** | `GET /new-drafts` | **第一遍跑完就有**（13 期 T191/T192 改道） | 否 |
| 局部结论表 | `GET /conclusions` | 第一遍跑完就有 | 否 |
| 丢弃明细 | `analysis.stats.discarded` | 第一遍跑完就有 | 否 |
| **第二遍区块** | `GET /decisions` / `GET /conflicts` | **点了【触发第二遍】之后** | 否 |
| **应用产出区块** | `GET /applied-labels` | **点了【应用产出】之后** | 否 |

**结论**：结论总览的数据**不是**评审完才出现。第一遍跑完，变更实体清单 / 草稿 / 局部结论 / 丢弃明细**立刻可见**；第二遍与产出**靠用户点按钮触发**；评审回写**完全独立**，随时可点。

#### 3.4.2 二次确认的最终文案

> 「直接产出将只应用第二遍的裁决结果（**不包含图谱扩散出的受影响实体**）。若你已在【变更波及分析】确认过波及范围，可先执行评审回写。确定继续？」

**为什么这么写**：保留了用户想要的心智顺序（先确认波及，再产出），但**不谎报**机制依赖。

**关键约束**：文案**不能**写成「本次尚未在【变更波及分析】中确认任何受影响实体」——那个措辞**需要知道「是否评审过」**，而这个事实**没有载体**（评审回写只写标签，不写「这批被确认过」的记录；同一目标二次评审直接 409 `DUPLICATE_LABEL`）。要展示「已评审数」就必须新增载体，那是方案 B 的范围（本期不做，见 §11 第 2 条）。

**所以最终文案不依赖任何不可获知的状态**——无论用户是否评审过，这段话都成立。

### 3.5 ④ 的「判定理由」两个字段的语义边界（裁决：只读、零迁移、不取章节正文）

| 字段 | 通道 A（结论通道） | 通道 B（归属兜底通道） |
|---|---|---|
| `rationale` | `incremental_conclusions.rationale` 原样带出（模型给的判定依据） | 结构化生成句：`图谱扩散：由上一跳章节「{from_title}」经 {hops} 跳扩散至本章，路径置信度 {conf}` |
| `baseline_content` | 读时联表 `baseline_functions` / `baseline_feature_points` 的四段 | 同左 |

**⚠️ 兜底文案**不能**写「种子「X」」**（这是 P0 级语义错误，见下）：

`ImpactEntity.via_chapters` 只存**最佳路径的 `(from, to)` 两段**（[impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L522-L527)），其中 `from_chapter_id` 是**倒数第二跳的起点**，**不是种子**。当被波及章节在第 2 / 第 3 跳时，若文案写成「种子「{from_title}」经 N 跳到达本章」，那个标题指向的是**中间章节**——用户会误以为中间章节就是变更源头，这是最需要准确的场景（3 跳扩散的判定依据）。

**裁决**：兜底文案用**中性表述**「由上一跳章节「{from_title}」经 {hops} 跳扩散至本章」，**不出现「种子」二字**。若将来要写真正的种子标题，须让引擎侧从 `paths[].chain` **回溯出完整边链**（`traverse` 已把每条边存进 `chain`），那是额外工作，本期不做。

**`baseline_content` 的结构**（Pydantic schema 定义，**不落库**）：

```
{
  "description":      str | None,
  "ui_elements":      str | None,
  "constraints":      str | None,
  "expected_results": str | None,
}
```

**为什么完整 diff 做不了**（硬约束，不是偷懒）：

1. **没有可靠的实体 ↔ 章节正文映射**：基线实体只有 `source_chapter_id`（溯源章节），同一章节可能对应多个实体；
2. **没有「上一版基线 ↔ 新版章节」的对应关系**：`document_chapters` 是不可变快照，跨版本不做内容比对，也没有章节级 diff 产物；
3. **强行做要靠 LLM 二次比对**：成本高、不确定，且违背 13 期「扫描只读不落库、结果阅后即焚」的定位。

### 3.6 ⑤ 「新增实体」的认知纠偏（裁决：文案消除误解，零新增端点）

**裁决**：**不把 `new` 放进实体表**（F6：结论表 CHECK 不允许），而是用**文案 + 草稿计数**消除误解。

- 实体表顶部说明条：`本表只含基线内实体（变更 / 受影响 / 未变更）。基线外新实体在【结论总览 · 新增草稿】面板，需人工采纳后才进入基线。`
- 可点的草稿计数条：`本次识别出 N 个基线外新实体 → 去处理`（数据来自**既有** `GET /new-drafts?status=pending`）。
- 空态文案区分两种情形（草稿数 0 / > 0）。

### 3.7 Tab 顺序与**默认落点**的分离（裁决：调顺序，不换落点）

**裁决**：**Tab 的物理顺序调换**（【变更波及分析】在前、【结论总览】在后），**但默认落点仍然是「结论总览」**。

| 方案 | 对比 |
|---|---|
| **A（采纳）**：调顺序 + 序号徽标，**默认落点不变** | ✅ 流程叙事完整（① ② 一眼看清）；✅ **5 个既有 e2e 文件的判据全部不破**（见下）；✅ 零风险；❌ 用户仍需自己点一次 Tab |
| B：调顺序 + 默认落点改「变更波及分析」 | ❌ **破坏 5 个既有 e2e 文件**的判据（见 §7.1）；❌ 收益与 A 相同（叙事已由序号徽标表达） |

**为什么 B 会破坏既有 e2e**（事实核查结论）：

「`incremental-conclusion-table` 可见 = 抽屉已打开」这个判据出现在 **5 个 e2e 文件**里（3 个封装在 `_open_detail()` 里，2 个直接断言）：

| 文件 | 行 | 形态 |
|---|---|---|
| `tests/e2e/test_incremental_impact_ui.py` | L169 / L389 | `_open_detail()` + 直接断言 |
| `tests/e2e/test_incremental_second_pass_ui.py` | L154 | `_open_detail()` |
| `tests/e2e/test_incremental_apply_ui.py` | L139 | `_open_detail()` |
| `tests/e2e/test_incremental_ui.py` | L186 | 直接断言 |
| `tests/e2e/test_incremental_match_fix_ui.py` | L161 | 直接断言 |

而 `incremental-conclusion-table` 在**结论总览** Tab 内。方案 B 让抽屉默认落在「变更波及分析」后：

- 这些断言要等的内容在**非活动 Tab** 里；
- antd `Tabs` 默认**同时挂载所有 panel**（`destroyOnHidden` 默认 false），所以内容**在 DOM 里但不可见** → `to_be_visible()` 行为取决于 antd 的隐藏态实现；
- **两种结果都不可接受**：要么 5 个文件**集体变红**（而 §7.1 只登记了 1 处），要么断言变成**恒为真的假用例**（静默失去保护）。

**方案 A 怎么满足用户诉求**：用户要的是「**知道先看哪个**」，不是「**被强制先看哪个**」。序号徽标 `① 变更波及分析` / `② 结论总览与产出` + 结论总览顶部的引导条，已经把「先确认波及、再产出」的心智顺序表达清楚。**落地在哪一步由用户自己选，叙事由 UI 负责**。

**默认落点保持「结论总览」的另一个理由**：`结论总览` 是**信息更全**的一侧（变更实体清单 / 草稿 / 局部结论 / 丢弃明细 / 第二遍 / 产出全在这一侧），用户打开抽屉第一眼看到它，信息密度更高；默认落在「变更波及分析」会让用户以为「结论总览」里没有本次分析的产出。

### 3.8 「传导路径」列的段数上限由 `max_hops` 推导，不写死

**裁决**：AC-336 的「段数」**不写死 4**，改成「**不超过 `max_hops + 1` 段**」。

**为什么**：跳数上限是**后端可配参数**（`GET /impact` 的 `max_hops`，钳制在 1~3）。若将来放开到 5 跳，写死「最多 4 段」就变成一条**错误约束**——实现会被迫截断真实路径。

**当前默认值**：`max_hops` 默认 3 → 段数上限 4 → 「种子 → 1 跳 → 2 跳 → 3 跳」共 4 段。

**前端实现约束**：`traceChain` 的**深度上限**同样按 `max_hops + 1` 推导，**不是**硬编码常量。`max_hops` 从 `data.stats.max_hops` 取（`ImpactStatsOut.max_hops` 已有该字段）。

---

## 4. 数据模型

**本期零变更。** 迁移 head 保持 `0034`（`0033_new_drafts` / `0034_incremental_conclusion_archive`）。

| 表 | 变更 | 说明 |
|---|---|---|
| `baseline_new_drafts`（13 期 AC-316 ~ AC-319） | **无** | 草稿读写零改动 |
| `incremental_conclusions` | **无** | 只读多取 `rationale` / `confidence` 两列 |
| `baseline_functions` / `baseline_feature_points` | **无** | 只读联表四段内容 |
| `baseline_labels` | **无** | 写路径零改动 |

---

## 5. 后端接口

**零新增端点。** 唯一改动是 `GET /analyses/{analysis_id}/impact` 的**响应体**多 2 个字段。

| 端点 | 改不改 | 改什么 |
|---|---|---|
| `GET /analyses/{id}/impact` | **改响应** | `entities[].rationale` + `entities[].baseline_content`；既有字段一个不动 |
| `POST /analyses/{id}/impact/review` | 不改 | 评审回写零改动 |
| `GET /analyses/{id}/changed-entities` | 不改 | — |
| `GET /analyses/{id}/new-drafts` | 不改 | — |
| `PATCH /new-drafts/{id}` | 不改 | — |
| `POST /new-drafts/{id}/adopt` | 不改 | — |
| `POST /new-drafts/{id}/skip` | 不改 | — |
| `POST /analyses/{id}/settle` | 不改 | 结清零改动 |
| `router.py` 的 10 个 / `links_router.py` 的 8 个 | 不改 | — |

### 5.1 `ImpactEntityOut` 的新字段

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `rationale` | `str \| None` | `None` | 判定依据；通道 B 是结构化生成句 |
| `baseline_content` | `dict \| None`（嵌套 schema） | `None` | 基线原有内容四段；查不到时为 `None` |

**注意**：字段名 `baseline_content` 用**下划线小写**，与既有 `target_type` / `path_confidence` 的命名风格一致（不用 camelCase）。

---

## 6. 前端

### 6.1 组件拆分

| 组件 | 文件 | 职责 |
|---|---|---|
| `ImpactChapterTree` | **新建** `web/src/pages/ImpactChapterTree.tsx` | 带标签的章节树：节点渲染（实体标签组 + 波及徽标 + 种子来源角标）、选中受控、展开受控 |
| `ImpactEntityTable` | 改 `web/src/pages/ImpactEntityTable.tsx` | 加「传导路径」列、「判定理由」列；溯源路径可读化；说明条 + 草稿计数条；空态文案 |
| `IncrementalImpactPanel` | 改 `web/src/pages/IncrementalImpactPanel.tsx` | 标签墙升级为可点选筛选；章节聚合索引；链路区改紧凑表格；树/表双向联动 |
| `ProjectIncrementalDrawer` | 改 `web/src/pages/ProjectIncrementalDrawer.tsx` | Tab 顺序调换 + 序号徽标；结论总览顶部引导条 |
| `IncrementalApply` | 改 `web/src/pages/IncrementalApply.tsx` | 产出前二次确认（提醒语义） |
| 章节聚合索引 | **新建** `web/src/pages/impactChapterIndex.ts` | 纯函数：`paths` + `seeds` + `entities` → 「章节 id → 标题 / 标签 / 跳数 / 强度 / 种子来源 / 传导链」 |
| `ChapterPicker` | **不动** | 服务「草稿归属章节单选」，与本期诉求不同，另建组件避免耦合 |

### 6.2 testid 清单

**既有 testid 一个都不删**（13 期 e2e 依赖）：

`impact-panel` / `impact-seed-summary` / `impact-seed-list` / `impact-seed-{chapter_id}` / `impact-chapter-tree` / `impact-paths-section` / `impact-paths-collapse` / `impact-entity-table` / `impact-entity-row-{type}-{id}` / `impact-review-btn` / `impact-ignore-btn` / `impact-clear-selection-btn` / `impact-row-ignore-btn-{type}-{id}`

**新增 testid**（13.5 期）：

| testid | 位置 | 用途 |
|---|---|---|
| `impact-chapter-tree-node-{chapter_id}` | 树节点 | e2e 定位具体节点 |
| `impact-chapter-tree-tag-{chapter_id}-{label}` | 树节点上的实体标签 | 断言标签挂在正确节点上 |
| `impact-chapter-tree-badge-{chapter_id}` | 树节点上的波及徽标 | 断言跳数 / 强度 |
| `impact-chapter-tree-seed-badge-{chapter_id}` | 种子来源角标 | 断言「手动补充 vs AI 识别」 |
| `impact-filter-tag-{label}` | 标签墙的可点选标签 | 断言筛选交互 |
| `impact-path-table` | 新的链路表格 | 断言链路区渲染 |
| `impact-path-row-{from}-{to}` | 链路表行 | 断言双向高亮 |
| `impact-path-detail-{from}-{to}` | 逐跳明细 Popover 触发按钮 | 适配 e2e（取代 Collapse 展开） |
| `impact-entity-reason-{type}-{id}` | 「判定理由」列的 Popover 触发按钮 | 断言理由弹层 |
| `impact-draft-count` | 草稿计数条 | 断言计数与跳转 |
| `impact-overview-guide` | 结论总览引导条 | 断言引导文案 |
| `impact-apply-confirm` | 产出二次确认弹窗 | 断言提醒语义 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单

| # | 文件 | 改什么 | 为什么必改 |
|---|---|---|---|
| 1 | `tests/incremental/test_impact_api.py` | `test_impact_entities_contract_and_via_chapters` 的字段集断言加 `rationale` / `baseline_content` | 响应契约新增字段，既有断言逐字段核对会红 |
| 2 | `tests/e2e/test_incremental_impact_ui.py` | `test_ac_313_impact_tabs_and_entity_list_ui` 里「点 Collapse 展开 → 断言 `引用` / `0.85`」改为「点 Popover 触发 → 断言同样文案」 | D3 拍板：链路明细改 Popover，**断言语义不变** |

**其余既有测试零改动**——包括 **5 个 e2e 文件盯 `incremental-conclusion-table` 的判据**（`test_incremental_impact_ui.py` / `test_incremental_second_pass_ui.py` / `test_incremental_apply_ui.py` / `test_incremental_ui.py` / `test_incremental_match_fix_ui.py`），因为 §3.7 裁决 A **保持默认落点为「结论总览」**，这些判据盯的 `incremental-conclusion-table` 仍在默认可见的 Tab 里。

> **⚠️ 这一点是 §3.7 裁决 A 的直接收益**：若当初选 B（默认落点改「变更波及分析」），这 5 个文件的判据都要改，§7.1 会从 2 处膨胀到 6 处，且改的是「等待判据」——极易把恒为真的假用例放过去。选 A 避开了这个风险。

特别地：
- `tests/incremental/test_impact_entities.py` 的 `via_chapters == (first.id, second.id)` 断言**不受影响**（§3.3 裁决 A 不改字段语义）；
- `tests/incremental/test_impact_review.py` / `test_impact_settle.py` / `test_new_drafts*.py` **零改动**；
- `app/incremental/apply.py` / `second_pass.py` / `context.py` / `engine.py` **零改动**。

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 是否受影响 | 为什么不破 |
|---|---|---|
| `test_impact_api.py` 的 `via_chapters` 顺序断言 | 否 | 该字段语义不变（§3.3） |
| `test_impact_api.py` 的**逐字段核对**断言 | **是** | 新增 2 字段 → §7.1 第 1 条 |
| `test_impact_entities.py` 的 `hops` / `strength` / `via_chapters` | 否 | 映射逻辑零改动，只多读两列 |
| `test_impact_review.py` 的 `DUPLICATE_LABEL` 409 | 否 | 评审回写端点零改动 |
| `test_impact_settle.py` 的行数不变 | 否 | 结清端点零改动 |
| `test_new_drafts_adopt.py` 的 `source_method='incremental_new'` | 否 | 草稿路径零改动 |
| e2e `test_ac_313_...` 的链路区断言 | **是** | §7.1 第 2 条（改交互步骤，语义不变） |
| e2e `test_ac_314_323_...` 的评审回写 | 否 | 评审回写零改动 |
| e2e `test_ac_315_...` 的结清 | 否 | 结清零改动 |
| e2e `test_guest_cannot_see_impact_tab_ui` | 否 | 访客不渲染波及分析 Tab 的逻辑零改动；引导条在结论总览 Tab 内，访客可见但内容无害 |
| e2e `test_settle_entry_hidden_for_member_ui` | 否 | 结清入口零改动 |
| `scripts/check_frontend_contract.py` | **是** | `PAIRS` 里 `ImpactEntityOut ↔ ImpactEntity` 要加 2 个约定字段；`EXPECTED_PAIRS`（12）与 `EXPECTED_ENDPOINTS`（8）**都不动** |

### 7.3 AC 清单

| AC | 给定 / 当 / 则 |
|---|---|
| **AC-324** | 给定一次已完成的增量分析 / 当打开【变更波及分析】Tab / 则章节树每个节点右侧展示该章节下实体的标签（变更 / 受影响 / 未变更）与波及徽标（种子 / 第 N 跳 + 强弱） |
| **AC-325** | 给定一个种子章节 / 当渲染其树节点 / 则节点带来源角标，且「手动补充」与「AI 识别」（及草稿 / 历史）**视觉可区分** |
| **AC-326** | 给定标签墙有「变更」标签 / 当点击它 / 则章节树只保留含变更实体的章节、实体表只显示变更实体；再点一次取消筛选 |
| **AC-327** | 给定一次扫描结果 / 当点击章节树某节点 / 则实体表定位到该章节的实体行并高亮；当点击某实体行 / 则树上对应章节节点高亮且自动展开其父级。**当滚动定位会造成页面整体偏移时，允许仅高亮、不执行滚动**（见 plan §7 风险表） |
| **AC-328** | 给定一次扫描结果 / 当查看链路区 / 则它是一张**默认展开**的紧凑表格（起点 / 终点 / 跳数 / 强度 / 置信度），容器仍带 testid `impact-paths-collapse`，逐跳明细在点 Popover 后可见 |
| **AC-329** | 给定一次扫描结果 / 当点击链路表某行 / 则实体表中经由该路径到达的实体行高亮；当点击某实体行 / 则链路表对应行高亮 |
| **AC-330** | 给定一次扫描结果 / 当悬浮实体表【溯源章节路径】/ 则显示可读章节名链（如 `2.1 概述 → 2.2 支付流程`）；**章节标题查不到时**降级为 `章节 #id` 且裸 ID 保留在 `title` 属性里 |
| **AC-331** | 给定一次扫描结果 / 当点击实体表「判定理由」/ 则 Popover 含三段：判定依据（通道 A 为模型原文、通道 B 为结构化生成句）、基线原有内容（`baseline_content` 四段，空段不显示）、传导来源（章节路径 + 跳数 + 强度） |
| **AC-332** | 给定一次扫描结果 / 当查看受影响实体表 / 则顶部有「本表只含基线内实体」说明条 + 一条可点的待处理草稿计数条；草稿数为 0 与 > 0 时**空态文案不同** |
| **AC-333** | 给定打开分析详情抽屉 / 当非访客 / 则**默认停在【结论总览】Tab**、但【变更波及分析】排在**前面**且两个 Tab 标签带序号徽标（① / ②）；【结论总览】顶部有带真实数字的引导条；点【应用产出】时**恒弹**一次二次确认，文案说明「只应用第二遍的裁决结果（不包含图谱扩散出的受影响实体）」，且**不依赖「是否评审过」这个不可获知的事实**。<br>**注（为何不做状态判断）**：本期后端**没有**任何载体记录「本轮是否已评审过」——评审回写只写 `baseline_labels` + `incremental_labels`，不写「这批被确认过」的记录，且同一目标二次评审直接 409 `DUPLICATE_LABEL`。因此弹窗**恒显**、**仅做提示**、**不做逻辑阻断**；文案必须写成「无论是否评审过都成立」的形态 |
| **AC-334** | 给定一次扫描 / 当统计草稿数 / 则数据来自**既有** `GET /new-drafts?status=pending`，本期**零新增端点** |
| **AC-335** | 给定章节树已渲染 / 当查看树旁提示 / 则明确写明「章节上的标签是派生展示，不能直接修改；要改标签请到基线管理给功能/功能点打标，或在下方实体表勾选后点【评审通过】」 |
| **AC-336** | 给定一条实体行 / 当渲染「传导路径」列 / 则**回溯成功**时渲染**完整可读章节标题链**（种子 → … → 命中章节，段数**不超过 `max_hops + 1`**，`max_hops` 默认 3 时即最多 4 段）；**回溯断链**时降级显示 `via_chapters` 的**原始两段章节 id**，且裸 id 保留在 `title` 属性里供排障。两种情况**必须可区分**（断链时文案形态与成功时不同） |
| **AC-337** | 给定受影响实体表已渲染 / 当悬浮【评审通过(N)】按钮 / 则 tooltip 显示「提示：同一实体同一基线版本不可重复打相同类型标签；若已在基线管理手工打标，再次评审回写将返回 409 冲突。」（**文案逐字锁定**） |

---

## 8. 非功能

| 维度 | 要求 |
|---|---|
| **性能** | `baseline_content` 必须**批量查**（按 `target_type` 分组，两次 `IN` 查询），禁止 N+1；章节聚合索引必须是纯函数 + `useMemo`，不得在渲染期重算 |
| **响应体体积** | 不含章节 `content`（D1）；`baseline_content` 只含四段、各 ≤ 500 字 |
| **兼容性** | `GET /impact` 新增字段是向前兼容增量；老前端忽略新字段仍可工作 |
| **无障碍** | 树节点的标签徽标要有 `aria-label` 说明「这是派生展示」；Popover 触发按钮用 `aria-label` |
| **零新增依赖** | 不引入任何 npm 包（13 期红线延续） |

---

## 9. 依赖与影响

| 依赖 | 状态 |
|---|---|
| 13 期 T194~T199（种子 / 扩散 / 映射 / 接口 / 评审回写 / 结清） | **已上线**，本期不改其逻辑 |
| 13 期 T200~T203（前端 API / 草稿面板 / 波及面板 / 结清入口） | **已上线**，本期在其基础上改 UI |
| 04 期基线标签体系（`baseline_labels` / `create_label` / `clear_label`） | **零改动** |
| 06 期 `GET /impact` 的前端契约脚本 | **需同步**（加 2 个约定字段） |

**影响面**：后端 **3 文件**（`schemas.py` / `impact.py` / `impact_router.py`），前端 **7 文件**（2 新建 + 5 改），测试 **3 文件**（2 改 + 1 新建）。

---

## 10. 风险与规避

| 风险 | 表现 | 对策 |
|---|---|---|
| **`impact-paths-collapse` testid 丢失** | 13 期 e2e 断言它可见且含「第 1 跳」 | D3 拍板：新链路容器**必须挂这个 testid**；实施时先跑既有 e2e 验证 |
| **既有 e2e 的交互步骤失效** | 「点 Collapse 展开」的元素不再存在 | 改为「点 Popover 触发按钮」，**断言语义不变**（仍断言 `引用` / `0.85`） |
| **`via_chapters` 不是完整祖先链** | 「传导路径」列可能只显示两段 | 前端从 `paths` 逐跳回溯拼链；断链时降级两段 + tooltip 保留 ID |
| **`baseline_content` 联表 N+1** | 实体多时接口变慢 | **批量查**（按类型分组，两次 `IN`），不逐行查 |
| **「理由」文案长度失控** | 模型给的 rationale 可能上千字，撑爆表格 | 列宽固定 + 省略号；Popover 内完整展示并限高滚动 |
| **二次确认文案谎报机制依赖** | 用户以为「不评审就不能产出」 | §3.4.2 的最终文案已固化，AC-333 明确断言 |
| **`baseline_content` 类型三层不一致** | `ImpactEntity` 是 `@dataclass(frozen=True)`，可变默认值会报错；若 dataclass 给 `{}`、schema 给 `None`，前端要判两种空值 | 三处统一 `dict \| None = None`（dataclass / schema / TS 接口），用 `replace()` 更新 |
| **13 期 e2e 的既有断言被打破** | 既有 6 条 e2e 里有关于链路区、实体表列的断言 | 实施时逐条核对；**不得直接改断言让它变绿**，须先说明原因 |

---

## 11. 后续期登记

> **任务号已占位（T212 ~ T217）**，下一期开工时**从 T212 起连续编号**，不重号。
> **状态分两类**：「可直接做」= 无前置依赖，下一期可立即开工；「阻塞中」= 有硬阻塞，需先解除。
> 阻塞的两条**不要重新论证**——阻塞点已查清，直接按「解除阻塞的前提」开工。
> 与 `.trae/documents/13.5-impact-analysis-ux.md` §6 是**同一张表**（那边是方案侧镜像）。

| # | 任务号 | 议题 | 内容 | 状态 | 阻塞点 / 前置 |
|---|---|---|---|---|---|
| 1 | **T212** | **完整 diff**（P3） | 「基线原文 vs 文档变更内容」的逐条对照 | **阻塞中** | 缺「基线实体 ↔ 章节正文」的可靠映射；缺跨版本章节 diff 产物。**前置：先做 T216**（§3.5） |
| 2 | **T213** | **波及评审批次表 + 流程状态机**（方案 B） | 让「已确认波及范围」成为可持久化事实，未确认时阻断第二遍 / 产出 / 结清 | **阻塞中** | 需要一张新表承载「本轮已确认」这个事实；与 **13 期遗留项 ①**（结清批次无独立表）指向**同一张缺失的表**，建议合并做（§11 第 2 条同源） |
| 3 | **T214** | **波及面板防抖** | 手动勾选章节目前是即时重扫 | **可直接做** | 无（13 期遗留项 ②） |
| 4 | **T215** | **草稿「合并到已有实体」第四条路径** | `suspected_target_id` 目前只展示不跳转 | **可直接做** | 无（13 期遗留项 ⑤） |
| 5 | **T216** | **章节级 diff 产物** | 文档版本之间产出章节级 diff | **可直接做** | 无——但它是 **T212 的硬前置**，建议先于 T212 做 |
| 6 | **T217** | **按章节筛选候选** | 05 期第一遍的候选按章节筛选（12.10 遗留） | **可直接做** | 无——但真实数据 66 条目标**已触发截断**，优先级应高于 T214 / T215 |

**本期新增的实现性遗留**（实施时若发现，登记到 `tasks.md` §6 并同步本表）：

| 议题 | 说明 |
|---|---|
| 「已评审」这个事实无后端载体 | 本期只能做前端二次确认（恒显、仅提示、不阻断），引导条也只能展示「可核实」的三个数字。要做「按评审状态驱动流程」必须先有 T213 的批次表 |
