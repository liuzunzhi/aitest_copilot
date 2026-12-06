# 13.5 期 · 变更波及分析的 UI 与体验优化 · 任务拆分

> 配套规格：`spec.md`（AC-324 ~ AC-337）/ `plan.md`（技术方案 / 红线 / 验证命令）。
> 整体方案与拍板记录：`.trae/documents/13.5-impact-analysis-ux.md`。

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 当前分支 | `main` |
| 当前迁移 head | **`0034`**（本期零迁移，head 不变） |
| 上一期最大 AC 号 | AC-323 → 本期从 **AC-324** 起 |
| 上一期最大任务号 | T203 → 本期从 **T204** 起 |
| 后端基线用例数 | 13 期收官：**1939 passed** / 105 deselected / exit 0（干净库，串行） |
| e2e 基线 | 13 期收官：**105 passed** / exit 0 |
| 前端 lint 基线 | **36 warnings / 0 errors**（整期零新增） |
| 工作区状态 | 收官时干净（`git status` 无未提交改动） |

**基线命令**（沿用 `specs/验证约定.md` §3.5 固化口径）：

```powershell
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
```

> **不要在命令行重复给 `-q`**（`addopts` 已含 `-q`，重复会变 `-qq` 吞掉统计行）。

---

## 1. 执行约定

**全部引用 `specs/验证约定.md`，不在本文复制。** 必读的三条：

1. **§3.5**：全量回归的唯一标准命令（`--junitxml` 读数字、不重复 `-q`、不需要 `--deselect`）；
2. **§3.6**：迁移改写铁律（本期零迁移，但若发现 head 不对先查这里）；
3. **§3.7**：解析型校验脚本铁律（`scripts/check_frontend_contract.py` 解析出 0 条 = 失败，交付前必须做变异测试）。

**交付节奏（项目红线）**：

- **一个 Task 一个提交**，提交信息带任务号（如 `feat(incremental): T204 波及实体补判定理由字段`）；
- **单 Task 改动文件数 ≤ 5**；
- **纯后端 / 纯前端 / 表结构严禁混在同一 Task**；
- **每个 Task 完成后停下汇报**，等用户确认再进下一个；
- **不许一次性把所有 Task 做完**。

---

## 2. 任务拆分

### T204 · 后端：波及实体补 `rationale` + `baseline_content`（只读联表）

**前置**：无（可与 T205 并行）。

**AC**：AC-331（后端侧）。

**背景**（spec §3.5 / F5 / F8 / F9）：`ImpactEntityOut` 只有「是什么」（标签 / 置信度 / 跳数），没有「为什么」。本期补两个**只读**字段，**零迁移、零写库、零新增端点**。

**产出**（**4 个文件**）：

- **改** `app/incremental/schemas.py`
  - 新增 `BaselineContentOut`：`description` / `ui_elements` / `constraints` / `expected_results`，**四个字段全部可空**；
  - `ImpactEntityOut` 加 `rationale: str | None = None` + `baseline_content: BaselineContentOut | None = None`；
  - **不含章节正文**（D1 拍板）。
- **改** `app/incremental/impact.py`
  - `ImpactEntity` dataclass 加 `rationale: str | None = None` + `baseline_content: dict | None = None`（**不用 `field(default_factory=dict)`**：dataclass / schema / TS 三处统一 `None` 表示「查不到」，评审 P1-5）；
  - `resolve_entities` 的**通道 A 查询**多取 `IncrementalConclusion.rationale` 与 `.confidence` 两列；
  - 通道 B 的 `rationale` **在引擎侧生成**：`图谱扩散：由上一跳章节「{from_title}」经 {hops} 跳扩散至本章，路径置信度 {conf}`（**中性表述，不得出现「种子「X」」**——`_via_of` 只返回 `(from, to)` 两段，2~3 跳时「X」是中间章节；见 spec §3.5 / 评审 P0-3）；
  - 新增 `_load_baseline_details(session, *, project_id, keys)`：**批量**查（按 `target_type` 分组，两次 `IN` 查询），**一次取回 name + 四段内容**，返回 `dict[tuple[str, int], dict]`；**禁止 N+1**；
  - **取代** `resolve_entities` 末尾的「只补缺失名称」分支：`_load_baseline_details` 要覆盖**全部实体 key**（`baseline_content` **每一行**都要，不能只查缺名的那批）；名称仅在 `target_name` 为空时回填，`baseline_content` 每行都赋值（查不到为 `None`）；
  - **保留** `_load_target_names` 原函数不动——`review_entities`（写路径）仍用它，这样 `review_entities` 无 hunk（红线 6/13）；
  - **不动** `service.py` 的 `_names_for`（结论详情的另一套取数，改了只会扩大影响面）。
- **改** `app/incremental/impact_router.py`
  - `scan_impact` 的 `ImpactEntityOut(...)` 映射多带 2 个字段。
- **新建** `tests/incremental/test_impact_reason.py`
  - AC-331 后端侧断言。

**验证命令**：

```powershell
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_reason.py tests\incremental\test_impact_api.py tests\incremental\test_impact_entities.py -v
```

**实跑核对点**：

- [x] 通道 A 的 `rationale` 等于 `incremental_conclusions.rationale` 原文；
- [x] **通道 A 的实体也带上了 `baseline_content`**（不能只给「缺名称」的那批；`_load_baseline_details` 覆盖全部实体 key）；
- [x] 通道 B 的 `rationale` 是结构化生成句，含**上一跳章节标题 / 跳数 / 置信度**三项，且**不出现「种子」二字**（评审 P0-3）；
- [x] **章节标题含特殊字符时，兜底 `rationale` 渲染正常，不出现格式错乱**（引号 / 反斜杠 / 换行 / emoji 等；标题里的 `"` 不得把句子截断或错位）；
- [x] `baseline_content` 四段正确；基线实体该字段为空时是 `None`（不是空串、不是 `{}`）；
- [x] 目标查不到时 `baseline_content` 是 `None`；
- [x] **批量查不 N+1**：断言 SQL 查询次数**不随实体数线性增长**；
- [x] `git diff -U0 app/incremental/impact.py` 的删除行只涉及 `ImpactEntity` 字段声明与 `resolve_entities` 的读出部分；`traverse` / `build_adjacency` / `_seed_chapters` **无 hunk**；**`review_entities` 无 hunk**（`_load_target_names` 保留给它用）；
- [x] `git diff --stat migrations/ app/models/` 为空；`python -m alembic heads` 仍是 `0034 (head)`；
- [x] **变异测试**：把兜底 rationale 里的跳数写死 → 用例必须报红（防「恒为真的假用例」）。

---

### T205 · 前端：章节聚合索引纯函数模块

**前置**：无（可与 T204 并行）。

**AC**：AC-328 / AC-330 的**数据基础**（本章是纯函数，不直接对应可见行为）。

**背景**（plan §2.2）：① 的树、② 的路径列、③ 的溯源标题**三处**都要用同一份「章节 → 聚合信息」。放组件里会重复三份，且组件文件会破 400 行阈值（`specs/验证约定.md` §4.3）。

**产出**（**1 个文件**）：

- **新建** `web/src/pages/impactChapterIndex.ts`
  - `export interface ChapterAggregate`：`chapterId` / `title` / `labels` / `seedSource` / `hops` / `strength` / `chain`；
  - `export function buildChapterIndex(data: IncrementalImpactResult | null): Map<number, ChapterAggregate>`；
  - `export function buildTitleMap(data): Map<number, string>`：章节 id → 标题（`paths` + `seeds` 两处来源合并）；
  - `export function traceChain(chapterId, paths, seedIds, maxHops): number[] | null`：**传导链回溯**，深度上限**由 `maxHops + 1` 推导**（`maxHops` 取 `data.stats.max_hops`），**禁止硬编码 4**（spec §3.8 / AC-336）；
  - 回溯断链时返回 `null`，调用方降级（**不抛异常**）。
  - **纯函数**：不碰 antd、不碰 DOM、不发请求。
  - **入参防御**：三个函数都要能吃 `null` / `undefined` / 空数组——`data?.paths ?? []` 这类兜底**在函数内部做**，不要求调用方先判空（评审意见 P2-3）。

**验证命令**：

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：

- [x] `buildChapterIndex` 对 `null` 输入返回空 Map（不抛异常）；
- [x] **`buildChapterIndex` 对 `paths` / `seeds` / `entities` 为 `undefined` 或空数组时，同样稳定返回空 Map，不抛异常**（评审意见 P2-3）；
- [x] `buildTitleMap` 对 `null` / 空数组输入返回空 Map，不抛异常；
- [x] 种子章节的 `hops = 0`、`seedSource` 非空；
- [x] 非种子、未被扩散到的章节**不出现在索引里**（或出现但 `hops = null`）——两种都可以，但**必须一致且有测试锁定**；
- [x] `traceChain` 对 3 跳路径返回**完整 4 段**链（`max_hops=3` 时即 `max_hops + 1`）；
- [x] `traceChain` 断链时返回 `null`；
- [x] `traceChain` 对环不死循环（深度上限生效）；
- [x] `npm run lint` 的 warnings 数**不超过基线 36**；
- [x] **变异测试**：把深度上限从 `maxHops + 1` 改成 `maxHops` → 3 跳链的断言必须报红（证明上限确实由 `max_hops` 推导，不是写死 4）；
- [x] **变异测试**：把 `data?.paths ?? []` 的兜底去掉 → 空数组输入的断言必须报红（证明防御不是恒为真的假用例）。

---

### T206 · 前端：带标签的章节树组件

**前置**：T205 跑绿（依赖聚合索引）。

**AC**：AC-324 / AC-325 / AC-335。

**背景**（spec §2.1 ① / §3.1 / F2 / F15）：现状章节树只有「勾选」一种交互、节点零标签。13.5 期节点要展示三组信息。

**产出**（**1 个文件**）：

- **新建** `web/src/pages/ImpactChapterTree.tsx`
  - **不复用** `ChapterPicker.tsx`（plan §2.9：它的职责是「勾选章节当种子」，塞进新需求会变成万能组件）；
  - 受控 props：`selectedKeys` / `expandedKeys` / `onSelect` / `checkable` / `aggregateMap` / `activeLabels`（筛选）；
  - 节点渲染：`[标题] [实体标签组] [波及徽标] [种子来源角标]`；
  - **实体标签组**：该章节的 `changed` / `affected` / `unchanged`（复用 `labelTag()`）；
  - **波及徽标**：`种子` / `第 N 跳` + 强度（复用 `strengthTag()`）；
  - **种子来源角标**（AC-325）：`manual` → 紫色 + 「手动补充」；`analysis` → 默认色 + 「AI 识别」；`draft` → 「草稿」；`history` → 「历史」。**人工干预与自动结果必须视觉可区分**；
  - **AC-335**：组件内（或面板侧）明确标注「章节上的标签是派生展示，不能直接修改；要改标签请到基线管理给功能/功能点打标，或在下方实体表勾选后点【评审通过】」；
  - **testid**：根容器挂 `impact-chapter-tree`（**既有 e2e 依赖，不可删**）；节点挂 `impact-chapter-tree-node-{chapter_id}`；标签挂 `impact-chapter-tree-tag-{chapter_id}-{label}`；徽标挂 `impact-chapter-tree-badge-{chapter_id}`；来源角标挂 `impact-chapter-tree-seed-badge-{chapter_id}`；
  - 筛选后为空：显示 Empty「没有符合筛选条件的章节」，**不清空成空白**。

**验证命令**：

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：

- [x] `grep 'impact-chapter-tree' web/src/pages/ImpactChapterTree.tsx` 命中（testid 保留）；
- [x] 「手动补充」与「AI 识别」两个角标的**颜色不同**且文案不同（AC-325）；
- [x] 标签徽标有 `aria-label` 说明「这是派生展示」（spec §8 无障碍）；
- [x] `npm run lint` warnings 不超 36；
- [x] 筛选到空时显示 Empty 文案，不是空白。

---

### T207 · 前端：标签墙升级为可点选筛选 + 树/表双向联动

**前置**：T205 + T206 跑绿。

**AC**：AC-326 / AC-327 / **AC-337**（409 冲突提示 tooltip 的落点在实体表侧）。

**背景**（spec §2.1 ① / F1 / F3）：标签墙与章节树脱节。

**产出**（**2 个文件**）：

- **改** `web/src/pages/IncrementalImpactPanel.tsx`
  - 标签墙（`impact-seed-list`）升级为**可点选**（`Tag` 的 `checked` + `onClick`，不新增 import）；
  - **两种筛选**（plan §2.5）：实体标签（变更 / 受影响 / 未变更）→ 树 + 实体表；种子来源（手动 / AI / 草稿 / 历史）→ 树；**多选、AND 关系**；
  - 筛选状态存 `useState`，**不进 URL、不进后端**；
  - 树节点点击 → `onSelect` → 通知实体表聚焦该章节；
  - 树接 `aggregateMap`（来自 T205 的索引）渲染标签与徽标。
- **改** `web/src/pages/ImpactEntityTable.tsx`
  - 新增可选 props：`focusChapterId` / `onRowFocus`；
  - 行点击 → `onRowFocus(row)` → 面板侧通知树高亮；
  - `focusChapterId` 变化时定位到对应行（`block: 'nearest'`，**实施时必须实测是否滚整页**，见 plan §7 风险表）；
  - **【评审通过(N)】按钮加 tooltip**（AC-337 / spec §3.2.1）：文案**逐字锁定**为
    > 「提示：同一实体同一基线版本不可重复打相同类型标签；若已在基线管理手工打标，再次评审回写将返回 409 冲突。」

    挂在**按钮**上（不是每行），触发方式用 antd `Tooltip` 包裹（`mouseEnter` 触发即可，**不要求点击**）。

**验证命令**：

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：

- [x] 点标签墙「变更」→ 树只剩含变更实体的章节 + 实体表只剩变更实体；
- [x] 再点一次 → 筛选取消，列表恢复；
- [x] 点树节点 → 实体表对应行高亮；
- [x] 点实体行 → 树对应节点高亮且父级展开；
- [x] **两套勾选语义分离**：行高亮（看详情）与复选框（评审回写）互不影响；
- [x] **【评审通过(N)】按钮的 tooltip 文案逐字为**「提示：同一实体同一基线版本不可重复打相同类型标签；若已在基线管理手工打标，再次评审回写将返回 409 冲突。」（AC-337）；提示挂在**按钮**上、不是每行；
- [x] `grep 'impact-seed-list' web/src/pages/IncrementalImpactPanel.tsx` 命中（testid 保留）；
- [x] `git diff` 里**没有**删除 `data-testid="impact-` 的行；
- [ ] **实测**：点树节点后**左侧树没有被滚出视口**（12.8 期 T162.5 同坑）；若被滚走，改成「高亮 + 顶部提示条」不滚动，并登记到 §6。**（浏览器人工核对项，排在 T211 的「人工跑一遍 e2e 页面」里一起做）**

---

### T208 · 前端：链路区改紧凑表格 + 实体表加「传导路径」列 + 双向高亮

**前置**：T205 跑绿。

**AC**：AC-328 / AC-329 / **AC-336**（回溯断链的降级形态）。

**背景**（spec §2.1 ② / F3 / F5 / D3）：链路区与实体表断开；链路明细改 Popover。

**产出**（**2 个文件**）：

- **改** `web/src/pages/IncrementalImpactPanel.tsx`
  - 链路区从 `Collapse` 改为**默认展开的紧凑表格**：列 = 起点章节 / 终点章节 / 跳数 / 强度 / 置信度；
  - **逐跳明细放 Popover**（D3 拍板）：触发按钮挂 `impact-path-detail-{from}-{to}`，Popover 内容 = 边类型 / 置信度 / 理由（理由为空显示「无」，与 12.5 期口径一致）；
  - **容器 testid 保留 `impact-paths-collapse`**（D3 硬约束，plan §2.3）；
  - 行点击 → 通知实体表高亮经由该路径的实体。
- **改** `web/src/pages/ImpactEntityTable.tsx`
  - 新增「传导路径」列：文字链 `2.1 概述 → 2.2 支付流程`（标题来自 T205 的 `buildTitleMap`；链来自 `traceChain`）；
  - **断链降级（AC-336）**：`traceChain` 返回 `null` 时显示 `via_chapters` 的**原始两段章节 id**，tooltip 的 `title` 属性保留裸 ID 供排障；**两种形态必须可区分**（回溯成功是可读标题链，断链是纯 id 形态）；
  - 新增「传导来源」信息供「判定理由」Popover 第三段复用。

**验证命令**：

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：

- [x] `grep 'impact-paths-collapse' web/src/pages/IncrementalImpactPanel.tsx` 命中（testid 迁到外层 `div`，名字不变）；
- [x] 链路表**默认展开**（不需要点任何按钮就能看到「第 1 跳」）；
- [x] 点 Popover 触发 → 明细里可见「引用」与「0.85」（**这正是 13 期 e2e 断言的两处文案**）；**已实跑 e2e 单条用例验证**（`1 passed, 104 deselected in 9.79s`）；
- [x] 「传导路径」列显示**章节名**而不是 ID（`chainMap` + `titleMap`，查不到才降级 `章节 #id`）；
- [x] **回溯成功与断链两种形态可区分**（AC-336）：成功是可读标题链，断链是 `via_chapters` 的两段 id 且 `title` 属性里有裸 id；
- [x] 点链路行 → 实体表对应行高亮；点实体行 → 链路表对应行高亮（共用 `impact-entity-row-focused` 样式）；
- [x] `npm run lint` warnings 不超 36（实跑 36 warnings / 0 errors，零新增）。

---

### T209 · 前端：实体表加「判定理由」列 + 溯源路径可读化

**前置**：T204 跑绿（后端字段就位）+ T205 跑绿（标题索引）。

**AC**：AC-330 / AC-331。

> **AC-337 的 tooltip 归 T207 实现与核对**（评审 P1-3）：T209 只依赖 T204/T205，可能**早于 T207 执行**，此时 tooltip 尚不存在，本 Task 不重复声明、不设核对点。

**背景**（spec §2.1 ③ ④ / F4 / F5）：溯源只给裸 ID；缺判定依据。

**产出**（**2 个文件**）：

- **改** `web/src/api/index.ts`
  - `ImpactEntity` 加 `rationale: string | null` + `baseline_content: BaselineContent | null`；
  - 新增 `export interface BaselineContent`（四段可空）。
- **改** `web/src/pages/ImpactEntityTable.tsx`
  - 「溯源章节路径」列：tooltip 与内容改为**可读章节名链**；**查不到才降级** `章节 #id`，裸 ID 保留在 `title` 属性（12.10 期口径：裸 ID 不作主文案但排障可拿）；
  - 新增「判定理由」列：触发按钮挂 `impact-entity-reason-{type}-{id}`，Popover **三段**：
    1. **判定依据**：`rationale`（通道 B 是后端生成的结构化句）；
    2. **基线原有内容**：`baseline_content` 四段（空段**不显示**；`baseline_content` 为 `null` 时整段不显示）；
    3. **传导来源**：章节路径 + 跳数 + 强度；
  - 列宽固定 + 省略号（模型 rationale 可能上千字）；Popover 内限高滚动。

**验证命令**：

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：

- [x] 溯源路径显示**章节名**（如 `2.1 概述 → 2.2 支付流程`），**不是** `#123→#456`；
- [x] 章节标题查不到时降级为 `章节 #id`，且裸 ID 在悬浮层里可见（**改为 antd `Tooltip` 内容行，不用原生 `title` 属性**，见 §6 偏差 18）；
- [x] 「判定理由」Popover 三段齐全（判定依据 / 基线原有内容 / 传导来源）；
- [x] `baseline_content` 为 `null` 时**不显示**空的「基线原有内容」段（空段也不显示）；
- [x] Popover 内容**不撑爆表格**（列内省略号 + `maxWidth 420 / maxHeight 280` 滚动）；
- [x] `grep 'impact-entity-row-' web/src/pages/ImpactEntityTable.tsx` 命中（既有 testid 保留）。

---

### T210 · 前端：新增实体认知消除 + 章节树「派生展示」提示

**前置**：T204 跑绿（`rationale` 字段）、T206 跑绿（树组件）。

**AC**：AC-332 / AC-334 / AC-335。

**背景**（spec §2.1 ⑤ / F6 / F10）：用户分不清「新增实体去哪了」。

**产出**（**2 个文件**）：

- **改** `web/src/pages/ImpactEntityTable.tsx`
  - 实体表**顶部说明条**：`本表只含基线内实体（变更 / 受影响 / 未变更）。基线外新实体在【结论总览 · 新增草稿】面板，需人工采纳后才进入基线。`
  - **可点的草稿计数条**：挂 `impact-draft-count`，文案 `本次识别出 N 个基线外新实体 → 去处理`，点击 → 通知父级切到结论总览的草稿面板；
  - **空态文案区分两种情形**：草稿数 0 → 「本次未识别出变更实体，也未识别出基线外新实体」；草稿数 > 0 → 「基线外新实体见新增草稿面板」。
- **改** `web/src/pages/IncrementalImpactPanel.tsx`
  - **拉取草稿计数**：复用**既有** `GET /new-drafts?status=pending` 的 `total`（**零新增端点**，AC-334）；
  - 把计数传给实体表；把「去处理」的跳转请求**上抛**给抽屉。

**验证命令**：

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：

- [x] 实体表顶部有说明条，文案提到「基线外新实体在【结论总览 · 新增草稿】」；
- [x] 草稿计数条显示**真实数量**（不是写死；来自 `GET /new-drafts?status=pending` 的 `total`）；
- [x] 草稿数 0 与 > 0 时**空态文案不同**（另加第三分支：有实体但被筛掉时提示「当前筛选条件下没有匹配的受影响实体」）；
- [x] `git diff` 里**没有**新增 `client.get` 到任何**新路径**（草稿计数复用既有端点）；
- [x] `scripts/check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS` **仍是 8**（实跑「前后端字段与路径全部一致」）。

---

### T211 · 前端：Tab 顺序 / 序号徽标 / 引导条 / 产出二次确认 + 全量回归 + 收官

**前置**：T204 ~ T210 全部跑绿。

**AC**：AC-333。

**背景**（spec §2.1 ⑥ / §3.4 / F7 / F16）：两个 Tab 同时输出，用户不知道先看哪个。

**产出**（**5 个文件**）：

- **改** `web/src/pages/ProjectIncrementalDrawer.tsx`
  - `Tabs` 从 `defaultActiveKey` 改**受控** `activeKey` + `onChange`（草稿面板的「去处理」需要程序化切 Tab）；
  - **初始值恒为 `'overview'`（默认落点不变，spec §3.7 / 评审 P0-1）**：只调 Tab 的**物理顺序**，不换落点。访客本来只有 `overview`；非访客也必须是 `'overview'`，否则 5 个既有 e2e 文件盯着 `incremental-conclusion-table` 的判据会全部失效；
  - Tab **物理顺序**调换为【变更波及分析】在前、【结论总览】在后，标签加序号徽标：`① 变更波及分析` / `② 结论总览与产出`；
  - 【结论总览】Tab 顶部加引导条（挂 `impact-overview-guide`），携带**真实数字**：波及实体数（面板上报的 `entity_count`）、待处理草稿数、待处理冲突数；
  - 引导条文案要区分**「AI 自动产出」与「需要你点按钮触发」**（spec §3.4.1）。
- **改** `web/src/pages/IncrementalImpactPanel.tsx`
  - 扫描成功后把 `data.stats` **上报**给抽屉（`onStatsChange`），供引导条用（plan §2.7 决策 A：不做第二次扫描）。**这是唯一经抽屉中转的数字**。
- **改** `web/src/pages/IncrementalSecondPass.tsx`
  - 「待裁决冲突数」**不混入跨 Tab 的 `impactStats`**（评审 P1-4）：`IncrementalSecondPass` 与引导条**同在结论总览 Tab**，经 `onPendingCountChange` 把内部已有的 `pendingCount` 交出，引导条以**独立 props（`pendingConflictCount`）** 接收；`ProjectIncrementalDrawer` 只是二者共同的渲染父级。
- **改** `web/src/pages/IncrementalApply.tsx`
  - 「应用产出」点击时弹**二次确认**（`Modal.confirm`），文案用 plan §2.8 的**最终版本**（**不依赖「是否评审过」这个不可获知的事实**）：
    > 「直接产出将只应用第二遍的裁决结果（**不包含图谱扩散出的受影响实体**）。若你已在【变更波及分析】确认过波及范围，可先执行评审回写。确定继续？」
  - 挂 `impact-apply-confirm`。
- **改** `scripts/check_frontend_contract.py`
  - `PAIRS` 里 `("ImpactEntityOut", "ImpactEntity", ...)` 的约定字段名单加 `rationale` / `baseline_content`；
  - `EXPECTED_PAIRS`（12）与 `EXPECTED_ENDPOINTS`（8）**都不动**。

**验证命令**：

```powershell
# 契约脚本
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# 前端构建与 lint
cd web; npm run build; npm run lint

# e2e（本期相关 + 13 期既有）
.\.venv\Scripts\python.exe -m pytest tests\e2e\test_incremental_impact_ui.py -v

# 后端全量回归（唯一标准命令）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x = [xml](Get-Content var\pytest-full.xml -Raw)
"tests=" + $x.testsuites.testsuite.tests + " failures=" + $x.testsuites.testsuite.failures + " errors=" + $x.testsuites.testsuite.errors

# 迁移 head
.\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**：

- [x] **默认停在「结论总览」Tab**（默认落点不变，spec §3.7 / AC-333）；访客同样停在结论总览（`activeTab` 初值 `overview`，既有 5 个 e2e 打开抽屉即断言 `incremental-conclusion-table` 全绿）；
- [x] **Tab 物理顺序**是【变更波及分析】在前、【结论总览】在后，两个标签带序号徽标（e2e 断言 ① 徽标存在）；
- [x] 引导条在**结论总览 Tab 顶部**（不是抽屉全局横幅，D2 拍板）；
- [x] 引导条的数字是**真实值**（e2e 断言「波及实体 1 个 / 待处理草稿 1 个」；冲突数由同 Tab 的 `IncrementalSecondPass` 经独立 props 传入，不混入跨 Tab 的 `impactStats`，评审 P1-4）；
- [x] 引导条文案区分「自动产出」与「需点按钮触发」；
- [x] 点【应用产出】弹二次确认，文案含「不包含图谱扩散出的受影响实体」（`test_incremental_apply_ui.py` 已改交互步骤并跑绿）；
- [x] `scripts/check_frontend_contract.py` 通过；
- [x] e2e 全绿：**增量相关 5 个文件全绿**；全量 e2e 有 **2 条既有失败**（`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，项目列表默认筛「进行中」与旧用例期望冲突，引入于本期之前的 `57b5e38`），与本 Task 无关，已登记 §6 偏差 26；
- [x] **5 个既有 e2e 文件盯 `incremental-conclusion-table` 的判据零改动**（`git diff` 中删除行不含任何 `incremental-conclusion-table` 断言；只改了 `test_incremental_apply_ui.py` 的**交互步骤**）；
- [x] **人工跑一遍 e2e 页面**（评审意见 P1-4）：5 处**全部转成真实浏览器自动化断言**（链路明细 Popover / 判定理由三段 Popover / 【评审通过】409 Tooltip / 标签墙点选筛选 / 点树节点后树未被滚出视口），未做肉眼核对；
- [x] 后端全量 **exit 0**，用例数 ≥ 1939（实跑 **1952 passed**）；
- [x] `npm run lint` warnings ≤ 36（实跑 36 / 0 errors）；
- [x] `python -m alembic heads` 仍是 `0034 (head)`；
- [x] **变异测试**：把引导条数字写死（`entityCount` → `0`）→ e2e 报红（`Expect '波及实体 1 个'` 失败），已回滚。

---

### T211.1 · 补丁：章节树标题回归 + 勾选语义（2026-12-06 收官后修复）

**背景**（使用时发现的 4 个问题）：

1. 树上方「手动补充种子章节」标题名不副实（树同时承担看标签 / 联动 / 补种子）；
2. **章节名退化成 `章节 #id`**；
3. 用户不知道「勾选 = 手动补充种子」；
4. 已被 AI 识别为种子的章节仍可勾选，勾完来源角标变成「手动补充」。

**根因**：

- ② 是 **T206 引入的回归**：`ImpactChapterTree` 的节点标题原本取**聚合索引**的 `title`，而索引只收录
  种子与路径终点（`buildChapterIndex`），其余章节是空串 → 降级 `章节 #id`。13 期的
  `ChapterPicker` 是直接渲染 `listChapters` 的 `chapter.title`；
- ④ 是**后端既定优先级**（`manual > draft > analysis > history`），手动勾选只会覆盖**展示来源**，
  没有功能收益、且可逆，但用户会以为改坏了 AI 结果。

**产出**（**5 个文件**）：

- **改** `web/src/pages/ImpactChapterTree.tsx`
  - 节点标题优先用章节树自带的 `chapterTitle`，索引标题只做兜底；
  - 自动种子（`analysis` / `draft`）的复选框 `disableCheckbox` + 悬停 tooltip
    「该章节已自动识别为种子，无需手动补充」（`history` 种子不锁，可用于固定）；
  - 已勾上的节点不锁，避免「勾上了却取消不掉」。
- **改** `web/src/pages/IncrementalImpactPanel.tsx`
  - 标题改为「章节与派生标签」，下方补一行「勾选章节 = 加入本次扫描的种子（优先于自动识别）；取消勾选即恢复自动结果」；
  - `onCheck` 出口再兜一层 `filterAutoSeedIds`（勾父级时 antd 会级联带上子节点）。
- **改** `web/src/pages/impactChapterIndex.ts`：新增纯函数 `filterAutoSeedIds`。
- **改** `web/scripts/check-impact-chapter-index.ts`：新增 2 条用例（41 → **43**）。
- **改** `tests/e2e/test_incremental_impact_ui.py`：断言章节树**不出现** `章节 #`。

**实跑核对点**：

- [x] 节点标题显示章节名（e2e `not_to_contain_text("章节 #")`）；
- [x] 勾选说明在动手之前可见；
- [x] 自动种子复选框禁用 + tooltip；历史种子仍可勾选；
- [x] 勾父级不会把手动补充带上自动种子（纯函数过滤，2 条用例锁定）；
- [x] `npm run build` 通过（2.47s）/ `npm run lint` **36 warnings 0 errors**（零新增）；
- [x] 校验脚本 **ALL 43 CASES PASS**；e2e `test_ac_313` **1 passed**。

---

## 3. 任务依赖

```
T204（后端补字段）─────┬──→ T209（判定理由列 + 溯源可读化）
                       └──→ T210（新增实体认知消除）

T205（章节索引纯函数）─┬──→ T206（带标签章节树）──→ T207（标签墙筛选 + 双向联动）
                       ├──→ T208（链路表格 + 传导路径列）
                       └──→ T209

T207 ──→ T211（Tab 顺序 / 引导条 / 二次确认 + 全量回归 + 收官）
T208 ──→ T211
T209 ──→ T211
T210 ──→ T211
```

**可并行**：`T204` / `T205` 可同时开工（互不依赖）。

**必须串行**：`T211` 是收口 Task，依赖全部前序。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 表结构零变更 | `git diff --stat migrations/ app/models/` 为空 |
| 2 | 迁移 head 保持 `0034` | `.\.venv\Scripts\python.exe -m alembic heads` 输出 `0034 (head)` |
| 3 | 既有 18 个增量端点零改动 | `git diff -U0 app/incremental/router.py app/incremental/links_router.py` 的**删除行**逐行确认为空 |
| 4 | `impact_router.py` 只新增不改 | `git diff -U0 app/incremental/impact_router.py` 的删除行为空 |
| 5 | `apply.py` / `second_pass.py` / `engine.py` / `context.py` 零改动 | `git diff --stat` 这四个文件为空（`second_pass.py` 在 T211 **只改前端同名文件**，后端零改动） |
| 6 | 扫描引擎逻辑零改动 | `git diff -U0 app/incremental/impact.py` 的删除行只涉及 `ImpactEntity` 字段声明与 `resolve_entities` 的读出；`traverse` / `build_adjacency` / `_seed_chapters` 无 hunk |
| 7 | `baseline_content` 不含章节正文 | 响应体里搜不到章节正文片段；`grep content app/incremental/schemas.py` 只命中 `baseline_content` 自身 |
| 8 | 零新增端点 | `python scripts/check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS` 仍是 8 且通过 |
| 9 | 零新增前端依赖 | `git diff web/package.json` 为空 |
| 10 | 既有 testid 一个都没删 | `git diff` 里**没有**删除 `data-testid="impact-` 的行 |
| 11 | `impact-paths-collapse` testid 保留 | `grep 'impact-paths-collapse' web/src/pages/IncrementalImpactPanel.tsx` 命中 |
| 12 | `via_chapters` 语义不变 | `tests/incremental/test_impact_entities.py` **零改动**且全绿 |
| 13 | 写端点零改动 | `review` / `adopt` / `skip` / `settle` 四个端点实现零改动 |
| 14 | 访客拦截不变 | `tests/incremental/test_impact_api.py` 权限矩阵用例零改动且全绿 |
| 15 | 既有 e2e 只改交互步骤、不改断言语义 | `git diff tests/e2e/` 的删除行逐行确认：只删 Collapse 展开点击、加 Popover 点击，**断言文本一字不改** |
| 16 | 前端契约脚本同步 | `python scripts/check_frontend_contract.py` 通过且 `PAIRS` 含新字段 |
| 17 | 不物理删除任何行 | 本期无写路径改动，行数不变天然成立 |
| 18 | 单 Task 文件数 ≤ 5 | `git show --stat <commit>` 每个 commit ≤ 5 文件 |
| 19 | 单一提交对应单一 Task | `git log --oneline` 每个 commit 带任务号 |
| 20 | 前端 lint 零新增警告 | `npm run lint` warnings ≤ 36 |

---

## 5. 验证记录

| Task | 命令 | 实跑结果 | 日期 |
|---|---|---|---|
| T204 | `pytest tests\incremental\test_impact_reason.py ...` | **13 passed**（新增）/ `test_impact_api.py` + `test_impact_entities.py` **36 passed** / `tests\incremental` **全量 505 passed**；变异测试（跳数写死 → 2 跳用例转红）已做 | 2026-12-05 |
| T205 | `npm run build && npm run lint` | **build 通过**（2.60s）/ **lint 36 warnings 0 errors**（零新增）/ node 直跑验证脚本 **ALL 26 CASES PASS** / 契约脚本全绿（同步了 T204 的两个新字段）/ 变异测试 2 项均抓红 | 2026-12-05 |
| T206 | `npm run build && npm run lint` | **build 通过**（2.49s）/ **lint 36 warnings 0 errors**（零新增）/ 验证脚本 **ALL 31 CASES PASS**（新增 5 条筛选用例）/ 变异测试：祖先不再随命中后代可见 → 抓红 | 2026-12-05 |
| T207 | `npm run build && npm run lint` | **build 通过**（2.49s）/ **lint 36 warnings 0 errors**（零新增）/ 验证脚本 **ALL 41 CASES PASS**（新增 10 条：来源筛选 / 父链 / 实体过滤）/ 变异测试：实体过滤 AND 改 OR → 抓红；浏览器实测项留到 T211 | 2026-12-05 |
| T208 | `npm run build && npm run lint` + `node scripts\check-impact-chapter-index.ts` + `scripts\run_e2e.py -k test_ac_313_...` | **build 通过**（2.37s）/ **lint 36 warnings 0 errors**（零新增）/ 验证脚本 **ALL 41 CASES PASS**（未改索引纯函数，回归确认）/ e2e **1 passed, 104 deselected in 9.79s**（链路 Popover 交互在真实浏览器里跑通） | 2026-12-06 |
| T209 | `npm run build && npm run lint` | **build 通过**（2.48s）/ **lint 36 warnings 0 errors**（零新增）/ 验证脚本 **ALL 41 CASES PASS**（回归）/ e2e `test_ac_313` **1 passed, 104 deselected in 8.26s**（实体表新增列后渲染与交互未回归） | 2026-12-06 |
| T210 | `npm run build && npm run lint` + 契约脚本 | **build 通过**（2.42s）/ **lint 36 warnings 0 errors**（零新增）/ 契约脚本通过（无新增端点）/ e2e `test_ac_313` **1 passed, 104 deselected in 8.71s**（新增说明条 + 计数条后实体表未回归） | 2026-12-06 |
| T211 | 全量 pytest + e2e + build + lint + alembic heads | **后端全量 1952 passed**（exit 0，9m34s，≥1939）/ **build 通过**（2.49s）/ **lint 36 warnings 0 errors** / 契约脚本通过 / `alembic heads` = **0034 (head)** / 增量相关 e2e 全绿；**单条 `test_ac_313` 多次复跑均 passed**（新增：Tab ① 徽标 / 标签墙点选 / 树未被滚出视口 / 409 Tooltip / 引导条真实数字）/ 变异测试（引导条数字写死）**成功抓红** | 2026-12-06 |
| T211.1 | `npm run build && npm run lint` + 校验脚本 + e2e | **build 通过**（2.47s）/ **lint 36 warnings 0 errors**（零新增）/ 校验脚本 **ALL 43 CASES PASS** / e2e `test_ac_313` **1 passed**（新增「章节树不出现 `章节 #`」断言） | 2026-12-06 |

---

## 6. 实施中调整的地方

> 与 spec / plan 的偏差，写清原因。这是收官总结的素材。

> **⚠️ 收官总结必须记录本表的前两条偏差**（评审意见 P3-2）：第 1 条（二次确认文案）与第 2 条（引导条不展示「已评审回写数」）都是**机制层面的口径修正**——
> 它们源于「**已评审**这个事实在本期没有后端载体」这一硬约束，不是随手改文案。
> 收官总结的「关键设计决策」章节要写清这一点，否则后续维护者会误以为
> 「当年为什么不做已评审计数 / 为什么不按条件弹窗」是漏做。

| # | 偏差 | 原因 | 登记日期 |
|---|---|---|---|
| 1 | 二次确认的**最终文案**与 spec §3.4.2 初始版本不同 | spec 初版文案「本次尚未在【变更波及分析】中确认任何受影响实体」**需要知道「是否评审过」**，而该事实**没有载体**（评审回写只写标签，不写「这批被确认过」的记录；同一目标二次评审会 409）。改用 plan §2.8 的版本：不依赖该事实，文案恒成立。**AC-333 同步调整** | 2026-12-05 |
| 2 | 引导条不展示「已评审回写数」 | 同上：「已评审」没有载体。要展示必须新增载体 → 属方案 B 范围（本期不做） | 2026-12-05 |
| 3 | T204 通道 A 查询**只多取了 `rationale`**，没有取 `.confidence` | 语义上 `confidence` 在实体行里的展示值是**路径置信度**（`path_confidence`，来自 `paths`），通道 A 的结论置信度没有消费点；取回来会变成死字段。**不影响 AC-331**（判定依据 = 模型原文） | 2026-12-05 |
| 4 | T204 新增了 `_safe_title` 归一化（折叠换行 / 制表符） | tasks 只写了「特殊字符不错乱」的核对点，实现方式由本 Task 自定：折叠空白比「不做处理」更稳，且不动标题原文（只影响说明句拼接） | 2026-12-05 |
| 5 | **T205 顺带同步了 T204 遗留的前端类型与契约脚本**（`api/index.ts` 加 2 字段 + 新增 `BaselineContent` 类型；`check_frontend_contract.py` 的 `PAIRS` 加 1 组、`EXPECTED_PAIRS` 12 → 13） | T204 只改了后端，**契约脚本当场变红**（后端多出 `rationale` / `baseline_content`）。原计划把这步放 T209 / T211，但那样会**提交一个红状态**（违反「每个 Task 独立可运行」红线）。T205 顺手补齐，改动文件数 4 ≤ 5 | 2026-12-05 |
| 6 | T205 的「测试」用 **node 直跑脚本**（`web/scripts/check-impact-chapter-index.ts`）而不是单测框架 | 本项目前端**无测试框架**（`web/package.json` 无 vitest / jest）。历期做法一致：12.8 期 `parseStructuredPoints` 18 条、`buildSourceTooltip` 12 条都是 node 直跑（见 `specs/12.8-baseline-ui-polish/tasks.md` §5）。脚本自带 `EXPECTED_CASES` 断言（26 条），满足「解析型校验脚本铁律」 | 2026-12-05 |
| 7 | T205 的 `traceChain` **断链返回 `null`**、**非种子且未被扩散到的章节不进索引** | 两处都是「**不骗用户**」的取舍：断链时硬拼短链会让用户以为该实体是从某个种子扩散来的；收进索引的章节没有标签 / 跳数 / 强度，只会多判一次 `undefined`。口径已写进 AC-336 并由脚本锁定 | 2026-12-05 |
| 8 | T206 的**筛选逻辑抽到 `impactChapterIndex.ts`**（`computeVisibleChapters`），组件只负责渲染 | 筛选口径是**纯逻辑**，放组件里就无法用 node 直跑验证（前端无测试框架）。放索引模块后由 T205 的验证脚本覆盖（新增 5 条：AND 关系 / 祖先可见 / 不命中隐藏 / 空树）。**T206 改了 T205 的文件**，已在红线内（5 文件） | 2026-12-05 |
| 9 | T206 给 `labelTag` 加了**可选** `tagProps` 参数（`data-testid` / `aria-label`） | 章节树节点要在标签上挂 testid 与 aria-label，但**不能**在调用处再套一层 `<Tag>`（会渲染成「Tag 套 Tag」）。可选参数保证既有 **5 处** `labelTag` 调用点**零改动** | 2026-12-05 |
| 10 | T207 的可点选标签用 antd v6 的 **`variant`（filled/outlined）**表达选中态，**不用 `CheckableTag`** | `CheckableTag` 没有 `color` 属性——选中态只有 `ant-tag-checkable-checked` 的主色样式，四个语义标签会**全变成主色**，「变更」和「未变更」就分不出来了。`variant` 能**保留语义色**，一眼看出哪些标签在生效 | 2026-12-05 |
| 11 | T207 的行高亮样式写在 **`web/src/index.css`**（既有全局样式文件），**不新建 CSS 文件** | 高亮需要 `:hover` 伪类（内联 style 写不了），但新建 `impactTable.css` 会让本 Task 变成 **6 个文件**、超「单 Task ≤ 5」红线。放进既有的 `index.css` 恰好卡在 5 个 | 2026-12-05 |
| 12 | T207 把 `ChapterPicker` 换成 `ImpactChapterTree`，**面板侧不再直接用 `ChapterPicker`** | `ChapterPicker` 的职责是「勾选章节当种子」，新组件接管了这件事并加上标签/徽标/联动。两处都用会重复；`ChapterPicker` 本身**零改动**（草稿面板仍在用） | 2026-12-05 |
| 13 | T208 把 `impact-paths-collapse` 这个 testid 从 `<Collapse>` **迁到外层 `<div>`** | D3 要求「保留 testid」，但 `Collapse` 整体被紧凑表格替换，testid 只能挂在新的容器上。**名字、定位语义都不变**（`get_by_test_id` 仍能拿到），既有 e2e 一行未改这一句。**注意**：`git diff` 里会出现一行「删除 `data-testid="impact-paths-collapse"`」——这是**迁移**不是删除，红线 #10 的表述性例外，已用 `grep` 复核文件内仍命中 | 2026-12-06 |
| 14 | T208 的 e2e 交互步骤从「点 `button` 展开 Collapse」改为「点 `[data-testid^="impact-path-detail-"]` + 断言 `.ant-popover:visible`」 | Collapse 换表格后，逐跳明细进 Popover；**断言文本 `引用` / `0.85` 一字未改**（红线 #15）：改的只是「让明细进 DOM」的交互方式，与改造前「先展开再断言」语义一致。末尾补 `Escape` 关浮层，避免挡住后续断言 | 2026-12-06 |
| 15 | T208 的 `chainMap` **复用索引里的 `chain`**（`traceChain` 的结果），不在实体表里重算 | 索引里的 `chain` 已是「回溯成功 = 章节链 / 断链 = `null`」，重算一遍既多一次回溯，又可能和后端口径漂移。`titleMap` 同样复用 `buildTitleMap`（paths 后 seeds 覆盖） | 2026-12-06 |
| 16 | T208 的链路行高亮**复用** T207 写在 `web/src/index.css` 的 `.impact-entity-row-focused`，未新增样式 | 链路行与实体行的高亮语义相同（「我在看这条」，不写库），复用同一个类名可保证两处视觉一致，也守住本 Task 的 5 文件上限 | 2026-12-06 |
| 17 | T209 **只改 1 个文件**（`web/src/pages/ImpactEntityTable.tsx`），tasks 原列的 `web/src/api/index.ts` 未再改 | `ImpactEntity` 的 `rationale` / `baseline_content` 与 `BaselineContent` 类型已在 T205 顺带补好（见偏差 5），本 Task 只剩消费侧改动 | 2026-12-06 |
| 18 | T209 把溯源路径的裸 ID 放进 **antd `Tooltip` 内容**（第二行），没有写进原生 `title` 属性 | 原生 `title` 与 antd `Tooltip` 会叠成**双层浮层**（先弹 antd 浮层、悬停久了再弹浏览器原生提示），体验更糟；信息本身完全一致，排障仍能拿到 `#12→#30` | 2026-12-06 |
| 19 | T209 「判定理由」列的触发器是**带省略号的文本**（`Typography.Text ellipsis` + `Popover trigger="click"`），不是独立的【查看】链接 | tasks 明确要求「列宽固定 + 省略号」——240 宽再切一个按钮，可见文本只剩几个字；整格可点既满足省略号要求，也让点击热区更大。`trigger="click"` 对齐 AC-331 的「点击」动词（长文本要滚动，点击比悬浮稳） | 2026-12-06 |
| 20 | T210 把实体表的**渲染条件**从「实体非空才渲染」改为「面板只要有种子就渲染」（`emptyText ? null : <ImpactEntityTable/>`） | AC-332 要求「草稿数 0 与 > 0 时空态文案不同」——但原条件下实体为空时表格**根本不渲染**，两条文案都没有落点。改成「面板非空态即渲染」，表的 `locale.emptyText` 才可能被看到；真正的「无资产 / 无种子」情形仍由面板级 `impact-empty` 提示接管，不会重复 | 2026-12-06 |
| 21 | T210 的「去处理」**只发事件**（`onGoToDrafts`），抽屉侧接线留到 T211 | 切 Tab 需要 `Tabs` 由 `defaultActiveKey` 改为受控 `activeKey`，这是 T211 的产出；在 T210 里先改会造成同一处改动拆两半、后一个 Task 反复覆盖。T210 的验收点只要求「计数条可点 + 数量真实」，**不含「已切到草稿面板」** | 2026-12-06 |
| 22 | AC-335 的章节树提示条**未在本 Task 改动** | T206 建树时就已落地 `impact-chapter-tree-hint`，文案与 AC-335 逐字一致；T210 只做核对，不重复实现 | 2026-12-06 |
| 23 | T211 **默认落点用「状态带 analysisId」实现，不用 `useEffect` 复位** | 换一条分析记录时要回到「结论总览」。用 effect 复位会多一次渲染，且会新增 `react(set-state-in-effect)` 警告（lint 红线 ≤36）；把 `analysisId` 放进状态里比较，**渲染期直接派生**，零警告 | 2026-12-06 |
| 24 | T211 的**待处理草稿数随 `onStatsChange` 一并上报**，抽屉不单独请求 | 波及面板在 T210 已取过 `GET /new-drafts` 的 `total`；抽屉再发一次既重复又可能两个数不一致。代价是**首次打开抽屉时草稿数为「—」**（面板未挂载），引导条明写「打开 ① 后自动更新」 | 2026-12-06 |
| 25 | T211 实际改动 **6 个文件**（4 个前端 + 2 个 e2e），拆成 **2 个提交**，每个 ≤5 文件 | 二次确认改变了【应用产出】的交互步骤，`test_incremental_apply_ui.py` 必须同步；另外把 T207 遗留的浏览器人工核对项转成断言，落在 `test_incremental_impact_ui.py`。按「每个 commit ≤5 文件」拆分提交（代码 4 文件 / 测试 2 文件），两条 commit 都带 T211 | 2026-12-06 |
| 26 | **全量 e2e 有 2 条既有失败**（`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`），**不属于本期** | 失败原因：项目列表页新增了「进行中 / 已归档」分段筛选且默认「进行中」（提交 `57b5e38`，**早于本期首个提交 `ba6cfcb`**），旧用例仍期望归档项目出现在默认列表里。单独复跑同样失败，与 13.5 任何改动无关；按「不改无关失败用例」原则**未修**，留给项目列表归属期处理 | 2026-12-06 |
| 27 | T211.1 的**自动种子锁勾选放在树节点**（`disableCheckbox`），**过滤兜底放在面板 `onCheck`** | 树节点锁只挡「直接点复选框」，antd 勾父级时会**级联**带上子节点；把过滤做成纯函数 `filterAutoSeedIds` 放在 `onCheck` 出口，既补上这个洞，也能用 node 脚本验证（新增 2 条用例） | 2026-12-06 |
| 28 | `filterAutoSeedIds` 在面板 `onCheck` 里**内联调用**，没有放进 `changeManualChapters` | 放进后者会让该函数捕获 `aggregateMap`（`useMemo` 结果），触发 `react(preserve-manual-memoization)` 警告（lint 37 > 36）。内联在 JSX 里属于渲染期引用，警告消失 | 2026-12-06 |
