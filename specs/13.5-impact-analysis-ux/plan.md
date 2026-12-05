# 13.5 期 · 变更波及分析的 UI 与体验优化 · 技术方案

> 配套规格：`spec.md`（AC-324 ~ AC-337）。整体方案与拍板记录：
> `.trae/documents/13.5-impact-analysis-ux.md`。
> 本文是**待 Review 的技术方案**，未写任何业务代码。

---

## 1. 【用户点名的问题】逐条回答

> 用户原话问的 6 条体验问题，逐条正面答。

### 1.1 「标签墙与章节树脱节」

**现状**：标签墙 = 面板顶部 `impact-seed-list` 的种子 Tag 列表（[IncrementalImpactPanel.tsx](file:///d:/aitest_copilot/web/src/pages/IncrementalImpactPanel.tsx#L259-L268)）；章节树 = `ChapterPicker` 的手动勾选树，节点只渲染 title（[ChapterPicker.tsx](file:///d:/aitest_copilot/web/src/pages/ChapterPicker.tsx#L38-L44)）。两者是**两套互不相干的数据**。

**根因**：13 期把「手动补充种子」做成了独立控件，把「扫描结果」做成了独立控件，**没做合并**。而 `GET /impact` 的响应里其实已经有全部关联信息（种子章节 + 每章节的实体标签 + 波及跳数 + 章节标题）。

**方案**：新建 `ImpactChapterTree`，把树的数据源从「只有章节列表」升级为「章节列表 + 扫描结果 join」。节点渲染三组信息：实体标签组、波及徽标、种子来源角标。标签墙升级为可点选筛选器，与树、实体表三方联动。

### 1.2 「链路区与实体表信息断开」

**现状**：链路区是 `Collapse`、实体表是独立的 `Table`，两者之间没有任何共享状态（[IncrementalImpactPanel.tsx](file:///d:/aitest_copilot/web/src/pages/IncrementalImpactPanel.tsx#L278-L299)）。

**根因**：**没有共享的「路径索引」**。实体表行里只有 `via_chapters`（两个裸 id），链路表里是 `(from, to)` 对，两边对不上。

**方案**：链路区改紧凑表格 + 实体表加「传导路径」列，两边都用**同一份**「章节 id → 标题」索引与同一份 `paths` 数组；点哪边另一边高亮。

### 1.3 「溯源章节路径只展示原始 ID」

**现状**：tooltip 拼的是 `#${row.via_chapters.join('→')}`（[ImpactEntityTable.tsx](file:///d:/aitest_copilot/web/src/pages/ImpactEntityTable.tsx#L136-L148)）。

**根因**：直接拿 id 数组 join 成字符串，没查标题。

**方案**：章节标题从 `paths` + `seeds` 里反查（同一份索引）。查不到才降级 `章节 #id`，裸 ID 保留在 `title` 属性（12.10 期「不许显示裸 ID」的口径是「不作主文案」，不是「彻底删掉」）。

### 1.4 「希望新增『理由』字段」

**现状**：`ImpactEntityOut` 无 `rationale`（[schemas.py](file:///d:/aitest_copilot/app/incremental/schemas.py#L307-L325)）。

**根因**：13 期的实体清单只带了「是什么」（标签 / 置信度 / 跳数），没带「为什么」。

**方案**：后端**只读联表**补 2 个字段（`rationale` + `baseline_content`），**零迁移、零写库、零新增端点**。完整 diff **不做**——阻塞点是数据结构缺「基线实体 ↔ 章节正文」的可靠映射，硬做会产出不可信的对照。

### 1.5 「看不到新增实体」

**现状**：实体表只有变更 / 受影响 / 未变更。

**根因**：**这是设计而非缺陷**——`incremental_conclusions.label_type` 的 CHECK 只允许那三个值（[incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L260-L263)），`new` 走 `baseline_new_drafts` 草稿通道。

**方案**：不把 `new` 塞进实体表（会撞 CHECK、破坏 13 期 D17 语义），而是用**说明条 + 可点的草稿计数条 + 区分情形的空态文案**消除误解。草稿数用**既有** `GET /new-drafts?status=pending`，**零新增端点**。

### 1.6 「两个 Tab 同时输出」

**现状**：两个 Tab 同时有内容，用户不知道先看哪个。

**根因**：两个 Tab 的内容边界不清 + 没有任何流程提示。

**关键澄清（查证结论）**：**结论总览的数据不是评审完才出现的**。第一遍跑完，变更实体清单 / 草稿 / 局部结论 / 丢弃明细就立刻可见；第二遍与产出**靠用户点按钮触发**；评审回写**完全独立**，随时可点。详见 `spec.md` §3.4.1。

**方案（方案 A，零后端）**：Tab **物理顺序**调换（波及分析在前）+ 序号徽标 + 结论总览顶部引导条 + 产出前二次确认；**默认落点仍保持「结论总览」不变**（spec §3.7 / 评审 P0-1）。二次确认是**提醒**不是**拦截依赖**——文案如实说明「直接产出将只应用第二遍的裁决结果（不包含图谱扩散出的受影响实体）」。

---

## 2. 技术方案

### 2.1 决策 1：后端只读联表补 2 个字段

| 方案 | 对比 |
|---|---|
| **A（采纳）**：`ImpactEntityOut` 加 `rationale` + `baseline_content`，读路径联表 | ✅ 零迁移、零写库、零新增端点；✅ 向前兼容（旧前端忽略新字段）；❌ 响应体变大（每实体多约 0~2KB） |
| B：新增独立端点 `GET /entities/{id}/reason` | ❌ 实体表要发 N 次请求；❌ 破坏「一次扫描拿全部」的只读模型 |
| C：把 `rationale` 写进 `incremental_conclusions` 之类的新列 | ❌ 要迁移；❌ 兜底通道的实体根本没有结论行 |

**选定 A**。实现要点：

1. `resolve_entities` 的**通道 A 查询**多取 `rationale` / `confidence` 两列（`confidence` 已有 `path_confidence`，但通道 B 需要它来生成兜底文案）；
2. 新增 `_load_baseline_details(session, *, project_id, keys)`：**批量**查（按 `target_type` 分组，两次 `IN` 查询），**一次取回 name + 四段内容**，返回 `dict[tuple[str,int], dict]`（键含 `name` / `description` / `ui_elements` / `constraints` / `expected_results`）；
   - **取代** `resolve_entities` 末尾的「只补缺失名称」分支：`_load_baseline_details` 覆盖**全部实体 key**（`baseline_content` 每行都要），名称仅在为空时回填；
   - **保留** `_load_target_names` 原函数不动——`review_entities`（评审回写，写路径）仍用它，这样 `review_entities` 无 hunk，红线 6/13 才守得住；
   - **不动** `service.py` 的 `_names_for`（那是结论详情的另一套取数，与扫描路径无关，改了只会扩大影响面）。
3. 通道 B 的 `rationale` 在引擎侧生成（前端不知道跳数与**上一跳章节**的对应关系，生成文案必须在有这些信息的地方做）；文案用**中性表述**，**不得出现「种子「X」」**——`_via_of` 只返回 `(from, to)` 两段，2~3 跳时「X」指向的是中间章节而非种子，写成种子即语义错误（spec §3.5 / 评审 P0-3）。

**为什么兜底文案在后端生成**：前端拿得到 `paths` 与 `seeds`，但「上一跳是谁」这个语义是后端的判定（优先级 `manual > draft > analysis > history`）。让后端生成文案，前端只负责渲染。

**frozen dataclass 的坑**：`ImpactEntity` 是 `@dataclass(frozen=True)`，字段只能通过 `replace()` 更新（现有代码 `impact.py` 已用 `item = replace(item, target_name=...)`）。`baseline_content` 的类型**统一为 `dict | None = None`**：dataclass、Pydantic schema、TS 接口三处一致用 `None` 表示「查不到 / 没有」，**不用 `field(default_factory=dict)`**——否则会出现「dataclass 给 `{}`、schema 给 `None`」的三层不一致，前端要同时判 `null` 和 `{}`（评审 P1-5）。

### 2.2 决策 2：章节聚合索引做成独立纯函数模块

**方案**：新建 `web/src/pages/impactChapterIndex.ts`，导出一个纯函数：

```ts
export interface ChapterAggregate {
  chapterId: number
  title: string
  /** 该章节下实体的标签集合（去重） */
  labels: string[]
  /** 种子来源：非种子为 null */
  seedSource: ImpactSeedSource | null
  /** 命中该章节的最佳路径跳数；种子为 0；未命中为 null */
  hops: number | null
  strength: ImpactStrength | null
  /** 传导链（章节 id 序列，从种子到该章节） */
  chain: number[]
}
```

**为什么独立成文件**：① 的树、② 的路径列、③ 的溯源标题**三处都要用**这份索引。放组件里会重复三份、且组件文件会破 400 行阈值（`specs/验证约定.md` §4.3）。

**传导链回溯算法**（spec §3.3 裁决 A）：

```
回溯(chapterId):
  若 chapterId 是种子 → 返回 [chapterId]
  在 paths 里找 to_chapter_id == chapterId 且 path_confidence 最大的一条
  若找不到 → 断链，返回 null（调用方降级）
  返回 [...回溯(from_chapter_id), chapterId]
```

**必须有深度上限，且由 `max_hops + 1` 推导**（`max_hops` 从 `data.stats.max_hops` 取），**不能硬编码 4**——跳数上限是后端可配参数（钳制在 1~3），写死 4 会在放开跳数后变成错误约束（spec §3.8 / AC-336）。即便有上限，也要防环：`paths` 是 DAG（引擎层 `visited` 已断环），但前端回溯仍要有兜底。

**为什么 `useMemo` 依赖要盯紧**：`data?.seeds ?? []` 每次渲染都是新数组（13 期 §8.6 的坑）。索引必须用 `useMemo(() => buildChapterIndex(data), [data])`，`data` 是唯一的真依赖。

### 2.3 决策 3：链路区改表格 + Popover 承载明细（D3）

**方案对比**：

| 方案 | 对比 |
|---|---|
| **A（采纳）**：紧凑表格 + Popover 承载逐跳明细 | ✅ 明细默认不占空间；✅ 避开 Collapse 的「非活动面板不渲染子节点」坑（13 期 §8.4）；✅ 表格行天然可点、可高亮 |
| B：保留 Collapse | ❌ 13 期已踩过：明细不在 DOM 里，e2e 必须先展开才能断言 |
| C：`expandedRowRender` 展开行 | ❌ 与 A 的 Popover 收益相同，但表格行高不可控、且「展开行」在 antd Table 里的 DOM 结构更绕 |

**testid 处理（D3 硬约束）**：新容器**沿用** `data-testid="impact-paths-collapse"`。名字与组件（Collapse）不匹配，但**改 testid 会破既有 e2e**——保留旧名是本期成本最低、风险最低的选择。在代码注释里写清「沿用 13 期旧名，勿改」。

**既有 e2e 的适配**：`test_ac_313_impact_tabs_and_entity_list_ui` 里

```python
paths.get_by_role("button").first.click()   # 旧：点 Collapse 展开
expect(paths).to_contain_text("引用")
expect(paths).to_contain_text("0.85")
```

改为

```python
paths.get_by_test_id("impact-path-detail-...").click()   # 新：点 Popover 触发
expect(visible_popover).to_contain_text("引用")
expect(visible_popover).to_contain_text("0.85")
```

**断言语义不变**（仍然在验证「逐跳明细里有边类型与置信度」）。

### 2.4 决策 4：树 ↔ 表双向联动怎么实现

**技术约束**：antd `Table` 没有官方的「滚动到某行并高亮」API。

**方案**：

| 方向 | 实现 |
|---|---|
| **树 → 表** | 树节点 `onSelect` → 记 `focusChapterId` → 实体表 `dataSource` 过滤后用 `useEffect` 找到目标行的 DOM（`document.querySelector('[data-testid="impact-entity-row-{type}-{id}"]')`）→ `scrollIntoView({ block: 'nearest' })` + 加高亮 class |
| **表 → 树** | 实体行 `onRow` 的 `onClick` → 记 `focusTarget` → 树的 `selectedKeys` 受控指向该章节节点 + `expandedKeys` 补上其父级链 |

**为什么不用 `scrollIntoView` 滚整页**：12.8 期 T162.5 踩过——`scrollIntoView` 会滚整个页面把树一起滚走。这里用 `block: 'nearest'`（只在必要时滚动最小距离）**且**目标是表格内部的滚动容器，影响面小。但**实施时必须实测**：若发现页面被整体滚走，改用「给行加高亮 + 提示条」替代滚动定位（**不引入 `scrollIntoView` 到 `window`**）。

**高亮实现**：给行加 `className`（antd Table 的 `rowClassName`），配合 CSS 变量 `--ant-color-primary-bg`。**不用** `rowSelection` 的选中态（那是复选框语义，会与「评审勾选」混淆——**两套勾选语义必须分开**：一个是「选中行看详情」，一个是「勾选要评审回写的实体」）。

### 2.5 决策 5：标签墙的可点选筛选

**方案**：`antd` 的 `Tag` 加 `onClick` + `checked` 受控属性（等价于 `CheckableTag`，但不新增 import）。

**筛选的语义**（要区分两件事）：

| 筛选项 | 作用范围 | 语义 |
|---|---|---|
| **实体标签**（变更 / 受影响 / 未变更） | 树节点可见性 + 实体表行可见性 | 「只看带这个标签的章节 / 实体」 |
| **种子来源**（手动补充 / AI 识别 / 草稿 / 历史） | 树节点可见性 | 「只看这个来源的种子」 |

**多选还是单选**：多选（AND 关系：同时选中「变更」+「受影响」→ 只看既有变更又有受影响的章节）。**理由**：用户筛「变更」后发现还漏了「受影响」，多选能表达「这两个都要看」，单选要来回切。

**筛选状态存哪**：面板组件的 `useState`（`activeLabels: string[]`），**不进 URL、不进后端**。

**筛选后树为空**：显示 Empty「没有符合筛选条件的章节」，**不**把整个树清空成空白（否则用户以为数据没了）。

### 2.6 决策 6：草稿计数怎么拿

**方案**：复用**既有** `GET /new-drafts?status=pending`（[impact_router.py](file:///d:/aitest_copilot/app/incremental/impact_router.py#L311-L340)），取 `total`。

**为什么不复用已有数据**：草稿面板（`NewDraftPanel`）在【结论总览】Tab 里，波及分析 Tab 拿不到它的状态。**同一份数据发两次请求**是可接受的（草稿表行数少、查询轻），比新增一个「计数端点」更省一个接口。

**跳转到草稿面板**：点击 → `Tabs` 的 `activeKey` 切到 `'overview'`。这需要 `IncrementalImpactPanel` **向上通知**抽屉切 Tab（`onNavigateToDrafts` 回调），由 `ProjectIncrementalDrawer` 持有 `activeKey` 状态。

**⚠️ 这是一个跨组件的改动**：`Tabs` 当前用 `defaultActiveKey`（非受控），要支持程序化切换必须改成**受控** `activeKey` + `onChange`。**既有 e2e 依赖**：`test_ac_313_...` 里 `admin_page.get_by_test_id("incremental-tab-impact").click()` 切 Tab——受控后仍工作（`onChange` 会更新状态）。**初始值必须显式给 `'overview'`**（**默认落点不变**，见 spec §3.7）：访客本来就只有 `overview` 一个 Tab；非访客也只有把它设成 `'overview'`，才能让 4 个既有 e2e 的 `_open_detail()` 等待判据（盯 `incremental-conclusion-table`）继续成立。**调的是 Tab 的物理顺序，不是默认落点**（评审 P0-1）。

### 2.7 决策 7：引导条的数字怎么算

**方案**：引导条放在【结论总览】Tab 顶部。**只有一个数字（波及实体数）需要跨 Tab 拿**，其余两个数字都在结论总览 Tab 的渲染子树内解决，**不塞进为跨 Tab 准备的 `impactStats` 状态**（评审 P1-4）。

**两种实现**：

| 方案 | 对比 |
|---|---|
| **A（采纳）**：抽屉持有「扫描统计」状态（**仅承载波及实体数**），波及分析 Tab 扫描后**上报**给抽屉 | ✅ 单一数据源；❌ 需要在 Tab 间传 state（但只此一个数字） |
| B：结论总览自己再发一次 `GET /impact` | ❌ 多一次扫描请求（扫描不便宜，要建邻接表 + BFS）；❌ 两次结果可能不一致 |

**选 A**：`IncrementalImpactPanel` 已有 `data.stats`（`seed_count` / `path_count` / `entity_count` / `max_hops`），在 `loadScan` 成功后 `onStatsChange?.(data.stats)` 上报；抽屉持有 `impactStats` state——**它只负责把 `entity_count` 交给引导条**。

**另外两个数字都在【结论总览】Tab 内，不与 `impactStats` 混用**：
- **待处理草稿数**：结论总览里的草稿面板自己就有，引导条直接读；
- **待处理冲突数**：`IncrementalSecondPass` 与引导条**同在结论总览 Tab**，由 `IncrementalSecondPass` 经 `onPendingCountChange` 交出内部已有的 `pendingCount`，引导条以**独立 props（`pendingConflictCount`）** 接收。`ProjectIncrementalDrawer` 只是二者共同的**渲染父级**，**不复用 `impactStats`、不为它新增跨 Tab 上报机制**（评审 P1-4：同 Tab 数据别绕进跨 Tab 通道，否则 props 层级与状态同步都会变复杂）。

**「已评审回写数」** 从哪来？评审回写接口返回 `{ reviewed_count, skipped_missing }`（[impact_router.py](file:///d:/aitest_copilot/app/incremental/impact_router.py#L235-L269)），**但它是本次操作的数量，不是累计**；而且「已评审」这个事实**没有载体**（见 §2.8）。

**裁决**：引导条只展示**当前可核实的三个数字**：
1. 波及实体数（`entity_count`，来自扫描，**唯一跨 Tab 经抽屉上报**）；
2. 待处理草稿数（来自 `GET /new-drafts?status=pending` 的 `total`，**Tab 内直取**）；
3. 待处理冲突数（`incremental_conflicts` 里 `status='pending'` 的数量——`IncrementalSecondPass` 已有 `pendingCount`，经 `onPendingCountChange` 交给引导条的独立 props，**不混入 `impactStats`**）。

**不展示「已评审回写数」**——要展示就必须新增载体（方案 B 范围，本期不做）。

### 2.8 决策 8：二次确认怎么实现

**方案**：`IncrementalApply` 的「应用产出」按钮 `onClick` 时，**总是**弹一次 `Modal.confirm`。

**为什么不按条件弹**：初版设计是「若本轮尚未评审过任何实体才弹」。但「是否评审过」这个事实在本期**无法可靠获知**：

- 靠「本次会话点过几次」→ 刷新页面就丢，不可信；
- 查 `GET /applied-labels` → **不行**：评审回写与产出写的是**同一张表**（`baseline_labels` + `incremental_labels`），**无法区分**哪些标签来自哪条路径。

**裁决**：**不判定，常显**，且**文案不依赖该事实**：

> 「直接产出将只应用第二遍的裁决结果（**不包含图谱扩散出的受影响实体**）。若你已在【变更波及分析】确认过波及范围，可先执行评审回写。确定继续？」

——无论用户是否评审过，这段话都成立，**零状态判定、零后端改动**，也不谎报机制依赖。

> **这一条是对 §2.7 裁决的连带修正**：spec §3.4.2 的初版文案是「本次尚未在【变更波及分析】中确认任何受影响实体」——那**需要**知道「是否评审过」，本期做不到。实施时按本节的最终文案走，AC-333 已同步调整，偏差已登记到 `tasks.md` §6 第 1 条。

### 2.9 决策 9：树的组件形态

**方案**：新建 `ImpactChapterTree.tsx`，**不复用** `ChapterPicker.tsx`。

| 方案 | 对比 |
|---|---|
| **A（采纳）**：新建专用组件 | ✅ `ChapterPicker` 的职责是「勾选章节当种子」，语义单一、接口干净；新组件要渲染标签 + 徽标 + 来源角标，还要接筛选与联动，塞进 `ChapterPicker` 会把它变成「什么都能干」的组件 |
| B：给 `ChapterPicker` 加可选的 `renderExtra` 插槽 | ❌ 插槽透传 props 层级深（标签、徽标、选中态、筛选态），TypeScript 类型会很宽泛 |

**节点渲染结构**（`title` 是一个 flex 容器）：

```
[章节标题]  [变更][受影响]  [种子·AI识别]  [第2跳·强]
```

**受控 props**：`selectedKeys` / `expandedKeys` / `onSelect` / `checkable`（是否可勾选当种子）+ `aggregateMap`。

**保留 `impact-chapter-tree` testid**：既有 e2e 断言它可见（`test_ac_313_...` 第 220 行），新组件的根容器**必须挂这个 testid**。

---

## 3. 文件清单与改动量

### 3.1 后端（3 文件）

| 文件 | 动作 | 改什么 |
|---|---|---|
| `app/incremental/schemas.py` | 改 | `ImpactEntityOut` 加 `rationale` / `baseline_content`；新增 `BaselineContentOut` 嵌套 schema |
| `app/incremental/impact.py` | 改 | `ImpactEntity` dataclass 加 2 字段（`baseline_content: dict \| None = None`）；`resolve_entities` 通道 A 查询多取 `rationale`/`confidence`；新增 `_load_baseline_details`（批量取名 + 四段内容，**取代 `resolve_entities` 的「只补缺名」分支、覆盖全部实体 key，但保留 `_load_target_names` 供 `review_entities` 写路径用**）；通道 B 生成**中性兜底** rationale（不出现「种子」） |
| `app/incremental/impact_router.py` | 改 | `scan_impact` 的响应映射多带 2 字段 |

### 3.2 前端（7 文件）

| 文件 | 动作 | 改什么 |
|---|---|---|
| `web/src/pages/impactChapterIndex.ts` | **新建** | 章节聚合索引纯函数（§2.2） |
| `web/src/pages/ImpactChapterTree.tsx` | **新建** | 带标签的章节树（§2.9） |
| `web/src/pages/ImpactEntityTable.tsx` | 改 | 「传导路径」列 + 「判定理由」列 + 溯源可读化 + 说明条 + 草稿计数 + 空态文案 + 行高亮回调 |
| `web/src/pages/IncrementalImpactPanel.tsx` | 改 | 标签墙可点选筛选 + 链路表格 + 树/表联动 + 草稿计数 + 统计上报 |
| `web/src/pages/ProjectIncrementalDrawer.tsx` | 改 | Tab **物理顺序**调换（默认落点仍 `'overview'`，不换落点）+ 受控 `activeKey` + 序号徽标 + 引导条 |
| `web/src/pages/IncrementalApply.tsx` | 改 | 产出二次确认 |
| `web/src/api/index.ts` | 改 | `ImpactEntity` 加 2 字段 + `BaselineContent` 类型 |
| `web/src/pages/incrementalMeta.tsx` | 改 | 种子来源角标映射 + 基线内容四段的展示标签 |

> 实际是 **8 个**（`api/index.ts` 与 `incrementalMeta.tsx` 也要改），拆分时按 tasks.md 的 Task 边界走。

### 3.3 既有 testid 一个都不删

```
impact-panel / impact-seed-summary / impact-seed-list / impact-seed-{chapter_id}
/ impact-chapter-tree / impact-paths-section / impact-paths-collapse
/ impact-entity-table / impact-entity-row-{type}-{id}
/ impact-review-btn / impact-ignore-btn / impact-clear-selection-btn
/ impact-row-ignore-btn-{type}-{id}
```

**新增 testid**：见 `spec.md` §6.2。

### 3.4 测试（3 文件）

| 文件 | 动作 |
|---|---|
| `tests/incremental/test_impact_api.py` | 改：字段集断言加 2 字段（spec §7.1 第 1 条） |
| `tests/e2e/test_incremental_impact_ui.py` | 改：链路明细交互步骤改点 Popover（spec §7.1 第 2 条） |
| `tests/incremental/test_impact_reason.py` | **新建**：AC-331 的后端断言（通道 A 取模型 rationale、通道 B 生成兜底句、`baseline_content` 四段正确、批量查不 N+1） |

### 3.5 零改动清单（红线）

| 文件 / 模块 | 为什么不动 |
|---|---|
| `app/incremental/router.py` | 既有 10 个端点 |
| `app/incremental/links_router.py` | 既有 8 个端点 |
| `app/incremental/apply.py` | 产出段引擎 |
| `app/incremental/second_pass.py` | 第二遍 + 图传播 |
| `app/incremental/engine.py` | 第一遍引擎 |
| `app/incremental/context.py` | 上下文组装 |
| `app/baselines/**` | 04 期基线服务与模型 |
| `app/models/**` | 零迁移 |
| `migrations/**` | 零迁移 |
| `web/src/pages/ChapterPicker.tsx` | 草稿归属章节单选，与本期无关 |
| `web/src/pages/NewDraftPanel.tsx` | 草稿面板零改动 |
| `web/package.json` | 零新增依赖 |
| `app/llm/**` | 本期不调模型 |

---

## 4. 红线自检清单（每条配验证方式）

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 表结构零变更 | `git diff --stat migrations/ app/models/` 为空 |
| 2 | 迁移 head 保持 `0034` | `python -m alembic heads` 输出 `0034 (head)` |
| 3 | 既有 18 个增量端点零改动 | `git diff -U0 app/incremental/router.py app/incremental/links_router.py` 的**删除行**逐行确认为空 |
| 4 | `impact_router.py` 只改响应映射 | `git diff -U0 app/incremental/impact_router.py` 的删除行必须为空（只允许新增） |
| 5 | `apply.py` / `second_pass.py` / `engine.py` / `context.py` 零改动 | `git diff --stat` 这四个文件为空 |
| 6 | 扫描引擎逻辑零改动 | `git diff -U0 app/incremental/impact.py` 的删除行只涉及 `ImpactEntity` dataclass 字段声明与 `resolve_entities` 的**读出**部分；`traverse` / `build_adjacency` / `_seed_chapters` 无 hunk；**`review_entities` 无 hunk**（`_load_target_names` 保留给它用） |
| 7 | `baseline_content` 不含章节正文 | 响应体里搜不到章节正文片段；`grep "content" app/incremental/schemas.py` 只命中 `baseline_content` 自身 |
| 8 | 零新增端点 | `python scripts/check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS` 仍是 8 且通过 |
| 9 | 零新增前端依赖 | `git diff web/package.json` 为空 |
| 10 | 既有 testid 一个都没删 | `git diff` 里**没有**删除 `data-testid="impact-` 的行 |
| 11 | `impact-paths-collapse` testid 保留 | `grep 'impact-paths-collapse' web/src/pages/IncrementalImpactPanel.tsx` 命中 |
| 12 | `via_chapters` 语义不变 | `tests/incremental/test_impact_entities.py` 零改动且全绿 |
| 13 | 写端点零改动 | `review` / `adopt` / `skip` / `settle` 四个端点的实现文件零改动 |
| 14 | 访客拦截不变 | `tests/incremental/test_impact_api.py` 的权限矩阵用例零改动且全绿 |
| 15 | 既有 e2e 只改交互步骤、不改断言语义 | `git diff tests/e2e/` 的删除行逐行确认：只删 Collapse 展开点击，加 Popover 点击，**断言文本一字不改** |
| 16 | 前端契约脚本同步 | `python scripts/check_frontend_contract.py` 通过，且 `PAIRS` 里含新字段 |
| 17 | 不物理删除任何行 | 本期无写路径改动，行数不变天然成立 |
| 18 | 单 Task 文件数 ≤ 5 | `git show --stat <commit>` 每个 commit ≤ 5 文件 |

---

## 5. 测试计划

| 层 | 文件 | 覆盖 |
|---|---|---|
| 后端单测 | `tests/incremental/test_impact_reason.py`（**新建**） | AC-331：通道 A 的 `rationale` = 模型原文；通道 B 的 `rationale` = 结构化生成句（含**上一跳章节标题** / 跳数 / 置信度，**不出现「种子」**）；`baseline_content` 四段正确且缺字段时为 `None`；`baseline_content` 查不到时为 `None`；**批量查不 N+1**（断言 SQL 查询次数不随实体数线性增长） |
| 后端既有 | `tests/incremental/test_impact_api.py` | 字段集断言加 2 字段（连带更新，spec §7.1 第 1 条） |
| 后端既有 | `tests/incremental/test_impact_entities.py` | **零改动**，验证 `via_chapters` 等既有语义未破 |
| 后端既有 | `tests/incremental/test_impact_review.py` / `test_impact_settle.py` / `test_new_drafts*.py` | **零改动**，验证写路径未受影响 |
| 前端契约 | `scripts/check_frontend_contract.py` | 字段集一致 + 路径一致（`EXPECTED_ENDPOINTS` 仍 8） |
| 前端 e2e | `tests/e2e/test_incremental_impact_ui.py` | 既有 6 条 + 新增：树节点标签 / 来源角标 / 标签墙筛选 / 双向联动 / 判定理由 Popover / 草稿计数条 / 引导条 / 二次确认 |
| 前端构建 | `npm run build` + `npm run lint` | 编译通过；lint warnings 不超基线 36 条 |

---

## 6. 验证命令

```powershell
# ① 后端单测（本期新增 + 受影响）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_reason.py tests\incremental\test_impact_api.py tests\incremental\test_impact_entities.py tests\incremental\test_impact_review.py tests\incremental\test_impact_settle.py -v

# ② 前端契约脚本
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# ③ 前端构建与 lint
cd web; npm run build; npm run lint

# ④ e2e（本期相关）
.\.venv\Scripts\python.exe -m pytest tests\e2e\test_incremental_impact_ui.py -v

# ⑤ 后端全量回归（唯一标准命令，不要重复加 -q）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x = [xml](Get-Content var\pytest-full.xml -Raw)
"tests=" + $x.testsuites.testsuite.tests + " failures=" + $x.testsuites.testsuite.failures + " errors=" + $x.testsuites.testsuite.errors

# ⑥ 迁移 head 确认
.\.venv\Scripts\python.exe -m alembic heads
```

---

## 7. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| **`data?.seeds ?? []` 每次渲染都变** | `useMemo` 依赖恒变，lint 报「changes every render」 | 索引统一 `useMemo(() => buildChapterIndex(data), [data])`，`data` 是唯一依赖（13 期 §8.6 同坑） |
| **`baseline_content` 类型三层不一致** | dataclass 给 `{}`、schema 给 `None`，前端要同时判两种空值 | 三处统一 `dict \| None = None`（dataclass / schema / TS）；用 `replace()` 更新 |
| **`baseline_content` 变成 N+1** | 实体多时接口明显变慢 | 批量查；**单测断言查询次数**不随实体数线性增长 |
| **`Tables` 的 `rowClassName` 与 `rowSelection` 混淆** | 用户以为高亮 = 勾选 | 两套语义分离：高亮 = 看详情（className），勾选 = 评审回写（rowSelection）；e2e 分别断言 |
| **`scrollIntoView` 把整页滚走** | 点树节点后左侧树被滚出视口（12.8 期 T162.5 同坑） | 用 `block: 'nearest'`；**实施时必须实测**；若仍滚整页，改成「高亮 + 顶部提示条」不做滚动 |
| **`defaultActiveKey` 改受控 `activeKey`** | 访客 / 非访客的初始 Tab 不对；既有 e2e 切 Tab 失效 | **初始值显式 `'overview'`（默认落点不变）**；`onChange` 更新状态；既有 e2e 切 Tab 走 `onChange` 仍工作 |
| **Popover 内容不在 DOM 里** | e2e 断言「引用 / 0.85」失败 | Popover 触发后才渲染；e2e 先点触发按钮再断言（与 13 期 Collapse 同理） |
| **二次确认文案谎报机制** | 写成「需先评审」但机制上无依赖 | 用 plan §2.8 的最终文案（不依赖「是否评审过」这个不可获知的事实） |
| **既有 e2e 断言被改绿** | 改断言让它通过而不是改实现 | 13 期 §8.3 教训：变异测试——改坏断言必须报红 |
| **lint 警告增加** | 新组件引入 `react(set-state-in-effect)` 等 | `loading` 初值设 `true`，所有 `setState` 放 `await` 之后（13 期 §8.6） |
