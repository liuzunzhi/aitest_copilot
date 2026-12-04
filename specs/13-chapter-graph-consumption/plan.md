# 13 期 · 变更波及分析（影响面探测）· 技术方案

> 配套规格：[spec.md](./spec.md)。本文是实现层的方案对比、文件清单、零改动清单、
> 测试计划、验证命令与预判的坑。
> 编号：AC-301 ~ AC-323 / T188 ~ T203 / 迁移 `0033` + `0034`。

---

## 1. 【用户点名的问题】逐条回答

用户 2026-12-03 的方案提了 6 个明确要求与 3 个语义裁决，
追加的 `new` 需求又提了 1 个能力点与 4 项手动调整。逐条正面回答。

### 1.1 「主战场在增量分析，不要去动文档模块」

**已落地。** 新端点全部挂 `/api/projects/{project_id}/incremental`（与
[router.py](file:///d:/aitest_copilot/app/incremental/router.py#L36) 同前缀），
按 `analysis_id` 组织资源。前端入口在 `ProjectIncrementalDrawer`（增量分析抽屉）内。
`app/documents/` 整个目录**零改动**（plan §4 零改动清单）。

### 1.2 「入口放在结论详情页，新增 Tab【变更波及分析】」

**已落地。** `ProjectIncrementalDrawer.tsx` 从纵向 `Space` 堆叠改成 antd `Tabs`：

- Tab1「结论总览」= 原有 `Descriptions` + **新增的变更实体清单区** + 原有结论表/丢弃明细/第二遍/产出；
- Tab2「变更波及分析」= `<IncrementalImpactPanel />`。

### 1.3 「种子默认取 new/changed/affected，同时允许手动勾选」

**部分落地，有一处必须说明。**

`changed` / `affected` 从 `incremental_conclusions` 自动取（`label_type IN ('changed','affected')`，
用既有的 `_STRONG_LABELS` 常量）。手动勾选通过 `chapter_ids` 查询参数进入。

**`new` 做不到自动取**，原因是代码事实（不是实现偷懒）：

| 事实 | 位置 | 后果 |
|---|---|---|
| `label_type='new'` 在第一遍被 `NEW_DROPPED` 丢弃，**不落 `incremental_conclusions`** | [engine.py](file:///d:/aitest_copilot/app/incremental/engine.py#L425-L436) | 结论表里没有 `new` 行 |
| 第二遍的 `new` 冲突 `target_id` 为 NULL，`candidates` 不带 `chapter_id` | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L386-L404) | 无法反推章节归属 |

你已明确「不许改 12.10 的落库、不许去 `stats.discarded` 捞脏数据」——
在这两条约束下，`new` 章节**只能**由用户在多选树手动勾选。

**【2026-12-03 追加草稿机制后，此处已改】** 现在 `new` 落 `baseline_new_drafts` 表，章节归属有两条路：

| 路 | 来源 | 说明 |
|---|---|---|
| ① 第一遍的 `new` | 改道草稿表 | **有章节归属**（`chapter_id` 就在那一行里）→ 草稿的 `source_chapter_id` 非空 → **自动成为种子** |
| ② 第二遍的 `new_points` | 同时进草稿表 | **无章节归属**（`_parse_payload` 只返 name+rationale）→ 草稿的 `source_chapter_id` 为 NULL → **需用户手动指定** |

**为什么第二遍的还是不行**：F18 —— `_parse_payload`
（[second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L323-L342)）
只返回 `name` + `rationale`，**没有 `chapter_id`**。这不是实现取舍，是数据在那里就没有。

**这不影响业务完整性**：`new` 是**基线外**的新流程，它本身不产生
「牵连老基线哪些功能」的问题。用户勾上它的章节后，它就作为一个**扩散起点**参与计算。

### 1.4 「需要有单独评审/批量评审/人工修改的功能」

**已落地，两条独立的写路径**：

| 路径 | 对象 | 操作 | 落库 |
|---|---|---|---|
| **评审回写** | 受影响实体（有 `target_id`） | 单条评审 / 批量评审 / 忽略 | 评审通过 → `baseline_labels`；忽略 → 不落库 |
| **草稿调整** | 新增草稿（无 `target_id`） | 改名 / 改描述 / 改归属章节 / 改标签 / 采纳进基线 / 丢弃 | 编辑与状态变更 → `baseline_new_drafts`；采纳 → 真实基线实体 |

**为什么分两条路**：草稿**没有基线 id**，评审回写是「给已有实体打标签」，
草稿采纳是「**创建**实体」——语义完全不同，不能共用一个接口。

### 1.5 「变更波及分析为实时查询计算，扩散结果不持久化」

**已落地。** `GET /impact` 是纯只读：不写任何表、不写审计。
只有三处持久化：评审回写、草稿采纳、结清。

### 1.6 「结清本轮变更」

**已落地。** 归档 `incremental_conclusions`（`status='archived'`，行不删）
+ 逻辑清除本轮回写的 `baseline_labels`（`clear_reason='requirement_done'`，行不删）
+ 审计留痕（批次标识 = `analysis.id` + `settled_at`，写进 `after_data`，**不新建表**）。

### 1.7 「Guest 访客直接 403」

**已落地。** 新增错误码 `GUEST_NOT_ALLOWED`（403）+ 前端隐藏 Tab。
4 个端点走**同一个**拦截辅助函数，避免漏掉某一个。

### 1.8 「空态文案三条」

**已落地。** 见 spec §7.4（另加两条：未选种子、无新增草稿）。

### 1.9 追加需求：「AI 推出基线外新功能 → new，且能手动调整」

**已落地，这是本期最大的新增块。**

| 能力 | 实现 | 见 |
|---|---|---|
| new 不再丢弃 | 第一遍 `new` + 第二遍 `new_points` **两处都收**，进 `baseline_new_drafts` | spec §3.8.2 |
| 改名 / 改描述 | 草稿行 `name` / `description` 可改 | spec §3.8.3 |
| **改归属章节** | 草稿行 `source_chapter_id` 可改 → **直接影响它在图谱里的位置** | spec §3.8.3 |
| 改标签 | 草稿行 `label_type` 可改 | spec §3.8.3 |
| 采纳进基线 | 创建真实实体 + 写 `baseline_labels` + `source_method='incremental_new'` | spec §3.10 |
| 流程基线归属也能改 | `entity_type='process_scenario'` 走 `process_baselines` | spec §3.10 |

### 1.10 「扩散用的是哪些边、按不按来源打折？」

**已落地，写进 spec §3.12。**

| 问题 | 结论 |
|---|---|
| 边取自哪 | `document_chapter_links`（章节引用关系表） |
| 三种来源 | `rule`（规则）/ `manual`（人工）/ `ai`（模型） |
| 过滤条件 | `version_id` + `link_type IN ('references','depends_on')` + `to_chapter_id IS NOT NULL` + `status='approved'` |
| **是否按来源加权** | **不加权、不折减、不惩罚**——`approved` 已代表「关系经过认可」 |
| 置信语义 | `rule` 固定 0.80；`manual` 为 `NULL`；`ai` 为模型 `[0,1]`；统一「沿路连乘，NULL 视 1.0」 |

**实现上的硬要求**：邻接表构建**不读 `source` 列做分支判断**，
过滤条件与 `second_pass.py:177-189` 完全一致。

### 1.11 「new 草稿的文档溯源从哪来？」

**已落地，写进 spec §3.8.5。**

第二遍 `new_points` 产出的草稿**没有** `source_document_id` / `source_version_id`
（连 `chapter_id` 都没有）。**裁决：直接继承归属分析记录**——
`analysis.document_id` / `analysis.document_version_id`。
采纳创建实体时用继承得到的值写 `source_document_id` / `source_version_id`。

**为什么不猜**：草稿必然是某次分析产出的，那次分析必然挂在某个文档版本上——
继承是**信息完备**的，不是推断。

**另有一个相邻的溯源缺口**（评审回写的 `baseline_labels` 没有 `source_document_id`）：
本期选**方案 A 零迁移**，用 `source_analysis_id` → `incremental_analyses.document_id`
间接一跳（spec §9.2 / AC-323）。

### 1.12 两条回填路径别混用

见 §2.15 与 spec §3.11：**评审回写 = 给已有实体打标签（不建实体）**；
**草稿采纳 = 创建新实体（顺带写标签）**。混用会导致重复实体或悬空标签。

---

## 2. 技术方案（每个决策的方案对比）

### 2.1 new 的承载

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 新建 `baseline_new_drafts` 表 | 「还没进基线的新实体」是独立概念；草稿有自己的生命周期（可编辑/可跳过/可采纳） | ✅ **采纳** |
| B. 存 `analyses.stats`（已有 JSON 列） | 零迁移，但查不了、改不了，new 进不了图谱 | ❌ |
| C. 给结论表加列，`target_id` 指向占位值 `0` | `target_id=0` 是脏数据，污染所有按 `target_id` 查的地方 | ❌ |

**采纳 A**。

### 2.2 new 的产出时机

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 第一遍 + 第二遍**两处都收** | 用户拍板 | ✅ **采纳** |
| B. 只收第一遍 | 第二遍的 `new_points` 无章节归属，价值低 | ❌ 但**不删**——它仍是有价值的新增信息 |

**采纳 A**：两处都进草稿表。第二遍的草稿 `source_chapter_id` 留 NULL，
用户手动指定归属章节后即成为种子。

**既有第二遍 `new` 冲突机制保留**：草稿是**旁路**，
`incremental_conflicts` 里的 `conflict_type='new'` 仍照旧（既有裁决流程不动）。

### 2.3 草稿在图谱里的角色

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 只当种子（章节级），不进实体清单 | 草稿没有 `target_id` → 无法评审回写；语义上它不是「被牵连的老基线实体」 | ✅ **采纳** |
| B. 当种子 + 当关联实体 | 未采纳的草稿没有基线实体身份，语义勉强 | ❌ |

**采纳 A**。草稿出现在 Tab1 的变更实体清单里，作为**独立分组**。

### 2.4 草稿的编辑能力范围

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 全部启用（改名 / 改描述 / 改章节 / 改标签 / 采纳 / 丢弃） | 用户明确「全部启用」 | ✅ **采纳** |
| B. 只读 + 采纳/丢弃 | 改不了章节 → 改不了图谱位置 → 人工修正的价值大打折扣 | ❌ |

**采纳 A**。「改归属章节」是四项里最有价值的——它直接修正 AI 的挂章错误。

### 2.5 越界丢弃

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 保持丢弃 | 越界 = 模型编了不存在的 id = **幻觉**，不是「新增」 | ✅ **采纳**（用户拍板） |
| B. 也当 new 进草稿 | 把幻觉当新增，会污染草稿列表 | ❌ |

**采纳 A**。只有 `label_type='new'` 进草稿表。

### 2.6 环路切断与路径置信度

| 方案 | 说明 | 结论 |
|---|---|---|
| A. **全局 visited**（按 `chapter_id`），首次到达即固定路径 | 严格「节点级」去重，A→B→A 在第 3 层前停止 | ✅ **采纳** |
| B. 每条路径独立 visited | 允许同一节点在不同路径上重复展开 → A→B→A→C 会无限展开 | ❌ 不满足「visited 切断」 |
| C. 检测环路后跳过 | 需要维护「当前路径栈」，实现更复杂，且与「visited 集合」口径不符 | ❌ |

**采纳 A**。代价与取舍：可能错过一条置信度更高的次优路径——
BFS 层序保证**最先到达的路径跳数最少**，这是「环路必须断开」的必然取舍。

**置信度连乘**：`path_confidence = Π edge.confidence`；
边 `confidence` 为 `NULL`（人工边）时**视为 1.0**。

**为什么 NULL 视 1.0 而不是 0**：人工补链的边天然可信（人自己写的），
若视 0 会让整条路径置信度归零，等于「人工边不参与判定」——
与「人工边天然已生效」的既有语义（12.5 期 `create_link` 写 `approved`）冲突。

**强度分档在后端算**：

```python
def _strength(value: float) -> str:
    if value >= 0.8:
        return "strong"
    if value >= 0.5:
        return "medium"
    return "weak"
```

用户只给了 0.8 / 0.5 两个数字，后端算好 → 前端只渲染 Tag，
**避免前后端两套阈值漂移**。

### 2.6.1 扩散边来源：不按 source 加权（新增裁决）

| 方案 | 说明 | 结论 |
|---|---|---|
| A. **三种来源同等参与**：只要 `status='approved'`，`rule` / `manual` / `ai` 边一视同仁 | `approved` 已经代表「这条关系经过认可」；再按来源打折等于对审核结论不信任 | ✅ **采纳** |
| B. 按来源加权（如 ai 边 ×0.9、rule 边 ×0.8） | 会让「强/中/弱」分档失去可解释性；且权重取值无依据 | ❌ |
| C. 只让部分来源参与（如排除 rule 边） | 等于在计算层偷偷做准入，绕过 12.5 期的评审闸门 | ❌ |

**采纳 A**（spec §3.12.4）。实现上**没有任何 source 分支**——
邻接表构建只按 `version_id` / `link_type` / `to_chapter_id` / `status` 四个条件过滤
（照抄 `second_pass.py:177-189`），**不读 `source` 列做判断**。

**置信语义**（spec §3.12.5）：
`rule` 固定 0.80、`manual` 为 `NULL`（视 1.0）、`ai` 为模型输出的 `[0,1]`——
**全部只走同一条连乘规则**。

> **落地校验**：`tests/incremental/test_impact_traverse.py` 里加一条断言——
> 同置信度、不同 `source` 的三条边，算出的 `path_confidence` **完全一致**。

### 2.7 评审回写路径

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 复用 `apply.resolve_revision` + `apply.write_labels` | 同时写 `baseline_labels` + `incremental_labels` 映射；校验目标有效性；SAVEPOINT 处理唯一键冲突 | ✅ **采纳** |
| B. 自己 insert `baseline_labels` | 产生**游离标签**（无 `incremental_labels` 映射），产出段 `clear_previous` 清不掉 → 标签越积越多 | ❌ |
| C. 复用 `incremental_conflicts` 走产出段 | 把波及结果混进第二遍裁决队列，污染 05 期语义 | ❌ |

**采纳 A**。**关键点**：`write_labels` 的 `_valid_target_ids` 会校验
模块/功能/功能点是否仍 `active`，无效的记入 `skipped_missing` 而不是报 500。

**幂等性裁决**：评审回写**不幂等**——重复评审同一目标撞 `uk_blabels_active` →
409 `DUPLICATE_LABEL`。与 12.5 期「采纳幂等」不同：评审会改基线状态，
静默成功会掩盖重复操作。

### 2.8 草稿采纳的实现

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 复用 `apply.write_labels` 写标签 + 自建实体行 | 与产出段同源，标签有映射、可被清 | ❌ **2026-12-03 否决** |
| B. 自己 insert `baseline_labels`（不写映射）+ 复用 `apply.resolve_revision` 拿快照 | `write_labels` 显式拒绝 `new`（`APPLIED_LABEL_TYPES` 只有 changed/affected），且 `incremental_labels.label_type` 的 CHECK 也只允许这两个值；更关键的是写了映射会让重跑 `clear_previous` 把**人工采纳**的标签清掉 | ✅ **采纳** |
| C. 走 04 期的「手工新建功能」接口 | 那样 `source_method` / `source_analysis_id` 不会被写 → 丢失溯源 | ❌ |

**采纳 B**（用户 2026-12-03 拍板，详见 spec §3.10）。

**为什么 A 不行**（两条硬约束 + 一条语义问题）：

1. `apply.write_labels` 第一行就 `if target.label_type not in APPLIED_LABEL_TYPES: raise ValueError`，
   而采纳的标签是 `new`；
2. `incremental_labels` 的 `ck_ilabels_label_type` 只允许 `changed` / `affected`，
   写 `new` 会被库拒绝 —— 要放开就得加第三个迁移，超出本期；
3. **语义上更不该写**：`clear_previous` 按映射清「本分析上一轮产出」，
   人工采纳的标签被算进去就会被重跑清掉。

**关键点**：实体行自己建（`baseline_functions` / `baseline_feature_points` /
`process_baselines` 写六列溯源 + `source_method='incremental_new'`），
标签行自己 insert（`baseline_labels`，带 `source_analysis_id`），
**快照仍复用 `apply.resolve_revision`** 以免另起游离快照。
与 04 期人工打标同构 —— 那条路径本来也是「有标签行、无映射行」。

### 2.9 流程场景的标签落点

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 流程场景不写 `baseline_labels`，标签只留草稿行 | `baseline_labels.target_type` 的 CHECK 写死两级；10 期刻意独立建表就是为了避开这个 | ✅ **采纳** |
| B. 扩 CHECK 加 `process_scenario` | 污染既有 CHECK，打断 04–09 回归断言 | ❌ |

**采纳 A**。**后果必须让用户知道**：流程场景采纳后，
它的 `changed`/`affected` 标签在基线里**没有落点**（只留在草稿行上）。
「流程基线标签体系」登记为后续期（spec §11）。

### 2.10 结清实现

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 归档结论 + `clear_label(clear_reason='requirement_done')` 逻辑清除标签 | 行都在，只改状态；复用既有机制与审计 | ✅ **采纳** |
| B. `DELETE` 结论行 | 分析历史丢失，无法复盘「这轮认定了什么」 | ❌ 用户明确「归档」 |
| C. `DELETE` 标签行 | 破坏「不物理删除任何标签行」既有红线 | ❌ |
| D. 新建「迭代批次」表 | 结清是一次性动作，审计表已能完整追溯 | ❌ 过度设计 |

**采纳 A**。**为什么 `clear_reason='requirement_done'`**：
既有六类里（[constants.py](file:///d:/aitest_copilot/app/baselines/constants.py#L21-L28)）
`requirement_done`（需求完成）正是「本轮迭代结束」；
`misjudged` 是产出段重跑专用；`baseline_adjusted` 语义是「基线被调整」，
而结清是「这轮需求做完了」。

### 2.11 实体映射的双通道

| 方案 | 说明 | 结论 |
|---|---|---|
| A. `incremental_conclusions` 优先 + `baseline_*.source_chapter_id` 兜底 | 通道 A 保留实体原有标签；通道 B 标签恒为 `unchanged` | ✅ **采纳**（用户拍板） |
| B. 只用 `incremental_conclusions` | 未被分析过的下游章节无实体，清单大面积为空 | ❌ |
| C. 只用 `source_chapter_id` | 丢失「分析命中」这个更精确的信号，口径单一但不精确 | ❌ |

**采纳 A**。**关键细节**：
- 通道 B 必须加 `source_version_id == version_id` 过滤（避免跨版本串味）；
- 通道 B **排除** `baseline_derive_candidates`（候选未定稿，不算已确定实体）；
- 通道 B 的实体只收 `status='active'` 的（与 `context.baseline_index` 口径一致）；
- 同一实体两通道都命中 → 取通道 A（`source='conclusions'`）。

### 2.12 历史分析合并的默认口径

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 默认仅当前分析 + 页面开关 | 语义清楚，不越出「看某次分析」的场景语境 | ✅ **采纳**（用户拍板） |
| B. 默认合并全部历史 | 用户看某次分析时被其他分析的种子干扰 | ❌ |

**采纳 A**。

### 2.13 唯一键变更 vs 删除归档行

| 方案 | 说明 | 结论 |
|---|---|---|
| A. 加 `status` 列 + 唯一键加 `status` 列 | 归档行与新行可共存；结清后仍可重跑 | ✅ **采纳** |
| B. 结清时直接删归档行 | 历史丢失 | ❌ |

**采纳 A**。新键 `(analysis_id, chapter_id, target_type, target_id, status)`
是旧键的**超集**——旧键仍然唯一，只是允许同键不同 `status` 共存。

### 2.14 标签的文档溯源：方案 A（零迁移）

| 方案 | 说明 | 结论 |
|---|---|---|
| A. **间接一跳**：`baseline_labels.source_analysis_id` → `incremental_analyses.document_id` | 零迁移、零改表；读取时按需联查 | ✅ **采纳** |
| B. 给 `baseline_labels` 加 `source_document_id` 列 | 直连更省一次 JOIN，但要改 04 期核心表 | ❌ 本期不做 |
| C. 不提供标签的文档溯源 | 省事，但来源气泡信息退化 | ❌ |

**采纳 A**（spec §9.2）。**为什么 B 不做**：`baseline_labels` 有
`active_key` 生成列与 `uk_blabels_active` 唯一索引，加列会牵动这两处表达式，
并打断 04–09 的一批既有断言；本期主线是「波及分析 + new 草稿」，不在这里扩大 schema 面。

**实现要点**：
- 标签写入时**不做额外工作**（`apply.write_labels` 已经写好 `source_analysis_id`）；
- 需要展示文档来源的读接口**按需联查** `incremental_analyses` 取 `document_id`；
- **草稿采纳创建的实体**不走这条间接路径——实体表本身有
  `source_document_id` / `source_version_id`，草稿采纳时**直接写入**
  （从归属分析继承，spec §3.8.5）。

### 2.15 两条回填路径的分工（实现时不得混用）

| | 路径 1：评审回写 | 路径 2：草稿采纳 |
|---|---|---|
| 入口 | Tab2 变更波及分析面板 | Tab1 结论总览 → 草稿面板 |
| 对象 | **已存在**的正式基线实体 | `baseline_new_drafts` 的 `pending` 草稿 |
| 行为 | 复用 `apply.write_labels` 打差异标签 | **创建新实体** + 写标签 |
| 是否建实体 | ❌ 不建 | ✅ 建（function / feature_point / process_scenario） |
| 标签落点 | `baseline_labels` + `incremental_labels` | 功能/功能点：只写 `baseline_labels`（不写映射，见 §2.8）；流程场景：**不写**（CHECK 限制） |

详见 spec §3.11。

---

## 3. 实施顺序与依赖

```
T188 迁移 0033（建 baseline_new_drafts）
  └─> T189 草稿服务层①（列表/创建/编辑/丢弃）
        └─> T190 草稿服务层②（采纳进基线）
              └─> T191 第一遍改道（new 进草稿表）
                    └─> T192 第二遍改道（new_points 进草稿表）
                          └─> T193 迁移 0034（结论表加 status + 改唯一键）
                                └─> T194 引擎①种子提取（含草稿种子）
                                      └─> T195 引擎②章节级 3 跳扩散
                                            └─> T196 引擎③实体级映射
                                                  └─> T197 接口①扫描+清单+草稿CRUD
                                                        └─> T198 接口②评审回写+访客拦截
                                                              └─> T199 接口③结清
                                                                    └─> T200 前端①API+枚举
                                                                          └─> T201 前端②草稿面板
                                                                                └─> T202 前端③波及面板+抽屉Tabs
                                                                                      └─> T203 前端④+e2e+收官
```

**严格串行**：每个 Task 依赖前一个的产出（引擎是同一个文件，逐步长出能力）。

> **注意**：`impact.py` 在 T194~T196 是**同一个文件**被逐步扩展，
> 三个 Task 的产出文件数都是 2（引擎 + 对应测试）。这是细颗粒度红线允许的
> （每个 Task 仍是一个可独立验证的提交）。

---

## 4. 文件清单与改动量

### 4.1 后端

| 文件 | 动作 | 改动量 | 说明 |
|---|---|---|---|
| `app/models/baseline_new_drafts.py` | 新建 | ~200 行 | 草稿表 ORM + 4 个 CHECK + 4 个索引 |
| `migrations/versions/0033_new_drafts.py` | 新建 | ~90 行 | 建表 + 索引；downgrade `drop_table` |
| `app/models/incremental.py` | 改 | +8 行 | `CONCLUSION_STATUSES`、CHECK、`status` 列、唯一键加列 |
| `migrations/versions/0034_incremental_conclusion_archive.py` | 新建 | ~75 行 | 加列 + 改键 + CHECK；downgrade 先删 archived 行 |
| `app/baselines/new_drafts.py` | 新建 | ~380 行 | 草稿服务层：列表/编辑/丢弃/采纳（三条路径） |
| `app/incremental/engine.py` | 改 | +12 行 | `NEW_DROPPED` 分支改道草稿表 |
| `app/incremental/service.py` | 改 | +20 行 | 承接草稿落库 + `stats` 计数调整 |
| `app/incremental/second_pass.py` | 改 | +35 行 | `new_points` 同时落草稿表（同名去重 + 理由取第一条） |
| `app/incremental/impact.py` | 新建 | ~420 行 | 两阶段扫描引擎 |
| `app/incremental/impact_router.py` | 新建 | ~210 行 | 8 个端点 + 访客拦截辅助 |
| `app/incremental/schemas.py` | 改 | +140 行 | 12 个新 schema（不改既有） |
| `app/common/errors.py` | 改 | +34 行 | 5 个新错误码类 |
| `app/main.py` | 改 | +2 行 | `include_router(incremental_impact_router)` |
| `app/incremental/apply.py` | **不动** | 0 | 只被调用 |
| `app/incremental/second_pass.py::propagate_impacts` | **不动** | 0 | 既有传播不动 |

### 4.2 前端

| 文件 | 动作 | 改动量 | 说明 |
|---|---|---|---|
| `web/src/pages/IncrementalImpactPanel.tsx` | 新建 | ~340 行 | 面板容器 |
| `web/src/pages/ImpactEntityTable.tsx` | 新建 | ~170 行 | 实体表格 + `rowSelection` |
| `web/src/pages/NewDraftPanel.tsx` | 新建 | ~300 行 | 草稿面板 + 编辑弹窗 |
| `web/src/pages/ChapterPicker.tsx` | 新建 | ~140 行 | 章节树选择器（单选/多选） |
| `web/src/pages/ProjectIncrementalDrawer.tsx` | 改 | +110 / -25 | Tabs 化 + 变更实体清单 + 草稿区 |
| `web/src/pages/ProjectBaselineManagementTab.tsx` | 改 | +30 行 | 结清按钮 + Popconfirm |
| `web/src/api/index.ts` | 改 | +190 行 | 8 个函数 + 8 个类型 |
| `web/src/pages/incrementalMeta.tsx` | 改 | +40 行 | 6 个枚举映射 + 渲染函数 |
| `web/src/api/client.ts` | 改 | +7 行 | 5 个错误码文案 |
| `web/package.json` | **不动** | 0 | 不引入新依赖 |

### 4.3 测试

| 文件 | 动作 | 覆盖 |
|---|---|---|
| `tests/baselines/test_new_drafts_migration.py` | 新建 | 迁移 0033 + 表结构 + CHECK |
| `tests/baselines/test_new_drafts.py` | 新建 | 草稿 CRUD + 编辑约束 |
| `tests/baselines/test_new_drafts_adopt.py` | 新建 | 三条采纳路径 + `incremental_new` |
| `tests/incremental/test_new_draft_capture.py` | 新建 | AC-316 |
| `tests/incremental/test_new_draft_second_pass.py` | 新建 | AC-317 |
| `tests/incremental/test_incremental_conclusion_archive.py` | 新建 | 迁移 0034 + 归档 + 重跑不撞键 |
| `tests/incremental/test_impact_seeds.py` | 新建 | AC-301 + 草稿种子 |
| `tests/incremental/test_impact_traverse.py` | 新建 | AC-302~AC-309 |
| `tests/incremental/test_impact_entities.py` | 新建 | AC-310~AC-312 |
| `tests/incremental/test_impact_api.py` | 新建 | AC-313 + 契约 + 权限矩阵 |
| `tests/incremental/test_impact_review.py` | 新建 | AC-314 |
| `tests/incremental/test_impact_settle.py` | 新建 | AC-315 |
| `tests/e2e/test_incremental_impact_ui.py` | 新建 | UI 端到端 |
| `tests/common/test_audit_coverage.py` | 改 | `SCENARIOS` 加 3 项（硬约定 12） |
| `tests/incremental/test_models.py` | 改 | 唯一键断言补一行（spec §7.1 第 2 条） |
| `tests/incremental/test_discards.py` | 改 | `NEW_DROPPED` 断言（spec §7.1 第 1 条） |
| `tests/baselines/test_structured_description.py` | 改 | head 断言（§7.1 第 3 条） |
| `tests/process_baselines/test_migration.py` | 改 | head 断言（§7.1 第 3 条） |
| `tests/incremental/test_chapter_link_migration.py` | 改 | head 断言（§7.1 第 3 条） |
| `tests/incremental/test_chapter_link_review_migration.py` | 改 | head 断言（§7.1 第 3 条） |
| `tests/e2e/support.py` | 改 | 仅注释（唯一键列数） |

---

## 5. 红线（零改动清单）

**以下文件/文件内容一个字节都不许动。** 每条都配了验证方式。

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | `app/incremental/second_pass.py` 的 `propagate_impacts` 零改动 | `git diff -U0 app/incremental/second_pass.py` 的**删除行**逐行确认无逻辑重写 |
| 2 | `app/incremental/apply.py` 零改动（只被调用） | `git diff --stat app/incremental/apply.py` 为空 |
| 3 | `app/incremental/context.py` 零改动 | `git diff --stat app/incremental/context.py` 为空 |
| 4 | `app/incremental/router.py` / `links_router.py` 零改动（既有端点不动） | `git diff --stat app/incremental/router.py app/incremental/links_router.py` 为空 |
| 5 | `app/documents/` 整个目录零改动 | `git diff --stat app/documents/` 为空 |
| 6 | `app/models/chapter_link.py` 零改动（引用边表不动） | `git diff --stat app/models/chapter_link.py` 为空 |
| 7 | `app/models/baseline.py` 零改动（基线四张表不动） | `git diff --stat app/models/baseline.py` 为空 |
| 8 | `app/models/process_baseline.py` 零改动（流程基线四张表不动） | `git diff --stat app/models/process_baseline.py` 为空 |
| 9 | `app/baselines/` 零改动（只被调用；草稿服务层是**新文件**） | `git diff --stat app/baselines/` 为空 |
| 10 | `app/process_baselines/` 零改动（只被调用） | `git diff --stat app/process_baselines/` 为空 |
| 11 | `app/llm/mock.py` 零改动 | `git diff --stat app/llm/mock.py` 为空 |
| 12 | `web/package.json` 零改动（不引入新依赖） | `git diff --stat web/package.json` 为空 |
| 13 | `web/src/pages/ChapterLinkDrawer.tsx` 零改动 | `git diff --stat web/src/pages/ChapterLinkDrawer.tsx` 为空 |
| 14 | `web/src/pages/baselineSourceTrace.ts` 零改动（气泡已支持 `incremental_new`） | `git diff --stat web/src/pages/baselineSourceTrace.ts` 为空 |
| 15 | `document_chapter_links` / `baseline_labels` / `incremental_labels` 表零改动 | `git diff --stat migrations/versions/` 只出现 `0033_*` 与 `0034_*` 两个新文件 |
| 16 | 扩散结果不落库（`GET /impact` 不写任何表） | 扫描前后 `session.new` 为空；测试里断言表行数不变 |
| 17 | 不物理删除任何标签行 | 结清后 `BaselineLabel` 行数不变，只有 `status` 变 |
| 18 | 不物理删除任何结论行 | 结清后 `IncrementalConclusion` 行数不变，只有 `status` 变 |
| 19 | 不物理删除任何草稿行 | 丢弃后 `BaselineNewDraft` 行数不变，只有 `status` 变 |
| 20 | 「越界丢弃」语义不动 | `git diff -U0 app/incremental/engine.py` 的删除行只涉及 `NEW_DROPPED` 分支 |
| 21 | 既有测试零改动（除 spec §7.1 明确的 7 个函数） | `git diff tests/` 只出现 §7.1 列出的文件 + 新建文件 |
| 22 | 零真实 socket | 全量 pytest 无网络请求；本期不调模型 |
| 23 | 审计覆盖不缺项 | `tests/common/test_audit_coverage.py` 的 `SCENARIOS` 含三个新 action |

---

## 6. 测试计划

### 6.1 分层

| 层 | 文件 | 覆盖 AC |
|---|---|---|
| 数据层 | `test_new_drafts_migration.py` | 迁移 0033、表结构、CHECK |
| 数据层 | `test_new_drafts.py` | 草稿 CRUD + 编辑约束（AC-318） |
| 数据层 | `test_new_drafts_adopt.py` | AC-319~AC-321 |
| 采集层 | `test_new_draft_capture.py` | AC-316 |
| 采集层 | `test_new_draft_second_pass.py` | AC-317 |
| 数据层 | `test_incremental_conclusion_archive.py` | 迁移 0034、`status` 列、归档后仍可重跑 |
| 引擎层 | `test_impact_seeds.py` | AC-301 + 草稿种子（AC-322） |
| 引擎层 | `test_impact_traverse.py` | AC-302~AC-309 |
| 引擎层 | `test_impact_entities.py` | AC-310~AC-312 |
| 接口层 | `test_impact_api.py` | AC-313 + 契约 + 权限矩阵 |
| 接口层 | `test_impact_review.py` | AC-314 |
| 接口层 | `test_impact_settle.py` | AC-315 |
| e2e | `test_incremental_impact_ui.py` | 抽屉 Tab、草稿区、链路区、实体区、批量评审、结清按钮、访客不可见 |

### 6.2 引擎层测试的关键构造

**3 跳链**（AC-302/303）：造 4 个章节 + 4 条 approved 边（链式），
断言 `hops=3` 存在、`hops=4` 不存在。

**环路**（AC-304）：造 A→B→A，断言不无限递归、`paths` 长度有限。

**置信度**（AC-307）：两条边 `0.85` / `0.80` → 断言 `0.68`。
注意 `DECIMAL(3,2)` 的精度：需 `Decimal("0.85") * Decimal("0.80") = Decimal("0.6800")`，
比较时用 `Decimal("0.68")` 或 `pytest.approx`。

**NULL 置信度**（AC-308）：人工边（`confidence=None`）+ 一条 `0.80` 边 →
断言路径置信度 `0.80`（不是 `0`）。

**双通道**（AC-310）：一个章节有结论行 + 一个章节只有 `source_chapter_id` 的基线实体 →
断言 `source` 分别是 `conclusions` / `fallback`。

**草稿种子**（AC-322）：造一条 `status='pending'`、有 `source_chapter_id` 的草稿 →
断言该章节在 `seeds` 里（`source='draft'`），且草稿**不在** `entities` 里。

### 6.3 草稿层测试要点

**采集**（AC-316/317）：第一遍返回 `label_type='new'` → 草稿表有一行
（`source='first_pass'`、`suspected_target_id` 有值）；
第二遍返回 `new_points` → 草稿表有一行（`source='second_pass'`），
且 `incremental_conflicts` 里的 `new` 冲突**仍然存在**。
第二遍的草稿 `source_chapter_id` 为 NULL，但 `document_id` /
`document_version_id` 从归属分析记录继承；同名 `new_points` 只产一条草稿，
重跑不重复建。

**编辑**（AC-318）：改名称 / 描述 / 章节 / 标签 → 四个字段都持久化；
改已采纳 / 已丢弃的草稿 → 409 `NEW_DRAFT_NOT_EDITABLE`。

**采纳**（AC-319~321）：
- 功能草稿 → `baseline_functions` 新增行 + `source_method='incremental_new'` +
  `source_chapter_id` 是**人工改过的那个** + `baseline_labels` 有 `label_type='new'`
  （带 `source_analysis_id`）+ `incremental_labels` **无**映射行（§2.8 裁决）；
- 流程场景草稿 → `process_baselines` 新增行 + **不产生** `baseline_labels` 行；
- 同名实体 → 409 `NEW_DRAFT_DUPLICATE`。

### 6.4 接口层测试要点

- **权限矩阵**：管理员 / 普通成员 / 访客 / 非成员 四种身份 × **8 个**端点；
- **评审回写**：断言 `baseline_labels` 新增行 + `incremental_labels` 新增映射行（AC-314 的核心）；
- **结清**：断言结论行 `status='archived'` 且**行数不变**；标签 `status='cleared'` 且**行数不变**；
  人工标签不受影响（AC-315）。

### 6.5 e2e 要点

照 `tests/e2e/test_incremental_second_pass_ui.py` 的体例：
`tests/e2e/support.py` 的 `seed_second_pass_rows` 已有造数范式，
本期新增 `seed_impact_rows`（章节 + 边 + 结论 + 草稿）。

---

## 7. 验证命令

```powershell
# ── 单 Task 跑绿（后端，必须串行）────────────────────────────
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_new_drafts_migration.py -v
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_new_drafts.py tests\baselines\test_new_drafts_adopt.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_new_draft_capture.py tests\incremental\test_new_draft_second_pass.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_incremental_conclusion_archive.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_seeds.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_traverse.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_entities.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_api.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_review.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_settle.py -v

# ── 迁移往返（两库都要跑）────────────────────────────────────
# aitest_copilot_clean / aitest_copilot_v2
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade -1
.\.venv\Scripts\python.exe -m alembic downgrade -1
.\.venv\Scripts\python.exe -m alembic upgrade head

# ── 收尾全量 ──────────────────────────────────────────────────
.\.venv\Scripts\python.exe scripts\dev_check.py
.\.venv\Scripts\python.exe -m pytest -m "not e2e"      # ⚠ 必须串行，-n auto 会 Deadlock
.\.venv\Scripts\python.exe scripts\run_e2e.py

# ── 前端 ──────────────────────────────────────────────────────
cd web; npm run build; npm run lint
```

> ⚠️ **不能用 `-o addopts=`**（平台 addopts 含 `-m 'not e2e'`，覆盖掉会收进几十个 error，
> 见 `PROGRESS.md:606-609`）。
> ⚠️ **不能用 `-n auto`**（多 worker 压同一个 MySQL 库会 Deadlock，
> 见 `specs/验证约定.md:10`）。
> ⚠️ **迁移 downgrade 要退两级**（本期加了两个迁移）。

---

## 8. 实施中可能踩的坑（预判）

| # | 坑 | 表现 | 对策 |
|---|---|---|---|
| 1 | **改唯一键后重跑撞键** | 分析重跑报 1062 | 新键是旧键超集；重跑是「先删后插」；T193 专门写一个「归档后重跑不撞键」的测试 |
| 2 | **downgrade 撞键** | 退回 0033 时报 1062 | downgrade **先删 archived 行**（写进迁移文件注释，照 `0028` 先例） |
| 3 | **`DECIMAL` 精度** | `0.85 * 0.80 = 0.6800`，断言 `0.68` 失败 | 用 `Decimal` 比较或 `pytest.approx(rel=1e-2)` |
| 4 | **visited 写成每路径一个** | A→B→A→C 无限展开，测试卡死 | 全局 visited；T195 专门写环路测试 |
| 5 | **NULL 置信度让路径归零** | 人工边的路径置信度全是 0，强/中/弱分档全变「弱」 | NULL 视 1.0；T195 有专门断言 |
| 6 | **复用产出段时忘了带 `incremental_labels`** | 产生游离标签，结清清不掉 | 走 `apply.write_labels`（它内部同时写映射）；AC-314 断言映射行存在 |
| 7 | **评审回写撞 `uk_blabels_active`** | 报 500 | `write_labels` 内置 SAVEPOINT + 既有 `DuplicateLabel`（409），不自己处理 |
| 8 | **结清误清人工标签** | 人工打的标签被清了 | 只清「有 `incremental_labels` 映射且 `analysis_id` 匹配」的；AC-315 验证人工标签不受影响 |
| 9 | **`source_chapter_id` 兜底串到别的版本** | 清单出现无关实体 | 强制 `source_version_id == version_id`；但历史数据该列可能为 NULL → **实现时先看真实数据分布再定「NULL 时是否不过滤」**（假设 A1） |
| 10 | **章节树数据结构对不上** | `listChapters` 返回嵌套树，`Tree` 的 `treeData` 要扁平还是嵌套 | antd `Tree` 吃嵌套 `treeData`，但 `checkable` 的 `checkedKeys` 是叶子 key → 需要在组件里做转换（假设 A3） |
| 11 | **结论表 200 条上限** | 「变更实体清单」显示不全 | 新端点独立分页，**不复用**抽屉那个数组（F14） |
| 12 | **访客拦截漏端点** | 访客能调某个端点 | **8 个**端点走同一辅助函数；AC-313 覆盖 8 个端点 |
| 13 | **审计覆盖测试失败** | `test_write_action_writes_audit` 参数化失败 | `SCENARIOS` 注册表加 3 项（硬约定 12） |
| 14 | **迁移 head 断言漏改** | 4 个文件的 head 断言失败 | spec §7.1 已列出全部 4 处；T193 一次改完 |
| 15 | **`e2e/support.py` 的造数撞新键** | e2e 造数报 1062 | 造数前先 `DELETE` 该 analysis 的结论行（既有逻辑已在 :295-298 这么做，但新键多了 `status` → 需确认 DELETE 仍按 `analysis_id` 删全部） |
| 16 | **`new` 改道后 `dropped_new_count` 归零** | 分析详情的统计字段消失 | 前端 `?? 0` 兜底；T191 同步更新 `test_ac_80` |
| 17 | **草稿采纳撞同名实体** | 500 而不是 409 | 采纳前先查同名；参照 `uk_bfunctions_module_name` / `uk_pbaselines_project_name` |
| 18 | **草稿改章节后图谱位置变了** | 用户以为没生效 | 草稿面板显示该章节；改完可立即重扫（前端刷新种子） |
| 19 | **第二遍 `new_points` 没有章节** | 草稿 `source_chapter_id` 为 NULL | 用户手动指定（草稿编辑面板的「归属章节」）；不猜 |
| 20 | **流程场景采纳要写标签** | 撞 `baseline_labels` 的 CHECK | 流程场景**不写** `baseline_labels`（§2.9）；标签只留草稿行 |
| 21 | **实现时按 `source` 打折** | 同一路径在不同实现里算出不同置信度 | 邻接表构建**不读 `source`**；T195 加「同置信度不同 source → 结果一致」断言（§2.6.1） |
| 22 | **草稿的 `document_id` 留 NULL** | 来源气泡显示不出文档名（回退成「由增量分析补充」） | 创建草稿时从 `analysis.document_id` / `document_version_id` **继承**（spec §3.8.5） |
| 23 | **标签溯源误以为要加列** | 误改 `baseline_labels` 表结构 | 本期**零迁移**：用 `source_analysis_id` → `incremental_analyses.document_id` 间接一跳（spec §9.2 / AC-323） |
| 24 | **两条回填路径混用** | 评审回写误建实体 / 采纳只写标签不建实体 | 按 spec §3.11 的分工表实现；两条路径的函数分开写，不共用入口 |
| 25 | **`ensure_admin` 与访客拦截顺序** | 访客调结清时返回的码不对 | 结清走 `ensure_admin`（403 `NOT_PROJECT_ADMIN`），**不**走访客拦截；其余 7 个端点走访客拦截 |

---

## 9. 既有代码位置索引（执行时直接跳转）

| 主题 | 文件:行号 |
|---|---|
| 一跳传播实现 | `app/incremental/second_pass.py:535-623` |
| 传播边过滤口径（照抄） | `app/incremental/second_pass.py:177-189` |
| `_PROPAGATION_LINK_TYPES` | `app/incremental/second_pass.py:53` |
| `_STRONG_LABELS`（种子标签） | `app/incremental/second_pass.py:54` |
| **边的 `source` 三值（rule/manual/ai）** | `app/models/chapter_link.py:40-44` |
| **`RULE_CONFIDENCE`（规则边固定 0.80）** | `app/incremental/links.py:66-70` |
| **AI 边置信度来源** | `app/incremental/link_analyze.py` `_normalize_reference` |
| 边 `confidence` 字段 | `app/models/chapter_link.py:108-110` |
| 结论表 ORM | `app/models/incremental.py:225-276` |
| 结论唯一键（要改） | `app/models/incremental.py:240-247` |
| 结论表 `status` 列（要加） | `app/models/incremental.py:261-275` |
| **`new` 丢弃点（要改）** | `app/incremental/engine.py:425-436` |
| **`new` 丢弃码常量** | `app/incremental/engine.py:52-53` |
| **`ChapterResult` 数据结构（要加 new_drafts）** | `app/incremental/engine.py:130-140` |
| **第二遍 `new_points` 解析（要改）** | `app/incremental/second_pass.py:323-342` |
| **第二遍 `new_points` 合并（要改）** | `app/incremental/second_pass.py:386-404, 491-492` |
| 第二遍 `new` 冲突 | `app/incremental/second_pass.py:386-404` |
| 产出段回写链路 | `app/incremental/apply.py:142-353` |
| `resolve_revision` | `app/incremental/apply.py:142-172` |
| `write_labels` | `app/incremental/apply.py:301-353` |
| `LabelableTarget` 数据结构 | `app/incremental/apply.py:52-65` |
| `clear_previous`（结清参照） | `app/incremental/apply.py:180-214` |
| 标签逻辑清除 | `app/baselines/service.py:1370-1413` |
| `CLEAR_REASONS` | `app/baselines/constants.py:21-28` |
| `baseline_labels` ORM | `app/models/baseline.py:253-303` |
| **`baseline_labels.source_analysis_id`（间接溯源起点）** | `app/models/baseline.py:284` |
| **`incremental_analyses.document_id`（间接溯源落点）** | `app/models/incremental.py:178` |
| `active_key` 生成列 | `app/models/baseline.py:296-300` |
| 功能基线追溯字段（要写） | `app/models/baseline.py:126-143` |
| `source_chapter_id`（功能） | `app/models/baseline.py:134-136` |
| `source_chapter_id`（功能点） | `app/models/baseline.py:191` |
| **流程基线追溯字段（要写）** | `app/models/process_baseline.py:109-126` |
| **流程场景创建（参照）** | `app/process_baselines/service.py:529+` |
| **`process_baselines` ORM** | `app/models/process_baseline.py:60-133` |
| **草稿可编辑性参照** | `app/models/baseline_derive.py:99-180` |
| **草稿采纳的追溯字段口径** | `app/baselines/service.py:2901-2917` `_trace_kwargs` |
| 权限函数 | `app/common/permissions.py:38-84` |
| `ensure_member`（放行访客） | `app/common/permissions.py:73-78` |
| 增量路由前缀 | `app/incremental/router.py:36` |
| `decisions` 的筛选参数范式 | `app/incremental/router.py:166-168` |
| 错误码定义区 | `app/common/errors.py:480-670` |
| `write_audit` | `app/common/audit.py:17-50` |
| 路由挂载 | `app/main.py:33-34` |
| 抽屉组件 | `web/src/pages/ProjectIncrementalDrawer.tsx:97-234` |
| 结论表（200 条上限） | `web/src/pages/ProjectIncrementalDrawer.tsx:186-195` |
| 实体中文映射 | `web/src/pages/incrementalMeta.tsx:26-36` |
| `labelTag()` | `web/src/pages/incrementalMeta.tsx:104-107` |
| **来源气泡（已支持 `incremental_new`）** | `web/src/pages/baselineSourceTrace.ts:88-93` |
| 批量操作范式 | `web/src/pages/ChapterLinkDrawer.tsx:170-173, 320-339` |
| `rowSelection` 透传 | `web/src/pages/ChapterLinkTable.tsx:18-39` |
| 多选树范式 | `web/src/pages/BaselineReviewDrawer.tsx:320-344` |
| 弹窗范式 | `web/src/pages/ChapterLinkDetailModal.tsx` |
| 章节树数据源 | `web/src/api/index.ts:270-279` |
| 增量 API 客户端 | `web/src/api/index.ts:1203-1442` |
| 错误码中文表 | `web/src/api/client.ts:42-168` |
| 审计场景注册表 | `tests/common/test_audit_coverage.py:1475-1542` |
| **`NEW_DROPPED` 断言（要改）** | `tests/incremental/test_discards.py:64-100` |
| 唯一键断言（要改） | `tests/incremental/test_models.py:184-194` |
| 迁移 head 断言（要改） | `tests/baselines/test_structured_description.py:86-91`<br>`tests/process_baselines/test_migration.py:212-217`<br>`tests/incremental/test_chapter_link_migration.py:46-51`<br>`tests/incremental/test_chapter_link_review_migration.py:152-157` |
| e2e 造数 | `tests/e2e/support.py:280-330` |
