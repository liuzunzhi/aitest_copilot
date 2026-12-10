# 14 期 · 章节引用图与增量扩散统一重构 · 规格说明（spec）

> 状态：**待评审**
> 上游整体方案：`.trae/documents/14-chapter-graph-simplification.md`（D1 ~ D7 已拍板）
> 上游模块：05 增量分析 / 12 + 12.5 章节引用图 / 13 多跳消费 / 13.5 波及分析 UX

---

## 0. 一句话结论

| 问题 | 结论 |
|---|---|
| 本期做什么 | 把「章节引用图」削成**纯事实存储**；把两套各写一遍的扩散逻辑收成**唯一**的 `graph_walk` 配置化遍历器；分块升级为「正文 + 严格 1 跳引用章节摘要」；波及链路收敛为结论清单的只读溯源详情 |
| 后端接口改不改 | **改**：引用图新增 `PATCH` + `GET /{id}/history`，`DELETE` 改软作废，列表加筛选与字段；波及接口**删除手动种子查询参数 `chapter_ids`**（内部 `manual_chapter_ids` 入参一并删）；分析接口加 `force_full` 与快照绑定 |
| 表结构改不改 | **改**：`document_chapter_links` 加三态与新列；新建 `chapter_graph_snapshots` / `chapter_graph_snapshot_edges`；`baseline_snapshots` 与 `incremental_analyses` 各加绑定列 |
| 额外改动 | **`app/documents/service.py` 的 `activate_version` 新增一次图快照创建调用**（基线确认时绑定图快照）；此外 `app/documents/` 其余文件零改动 |
| 迁移号 | **`0035`**（图三态 + 软作废 + 唯一键改普通索引）、**`0036`**（快照两表 + 三个绑定列） |
| 任务号 | **T212 ~ T228**（17 个 Task，分 P0 / P1 / P2） |
| AC 编号 | **AC-338 ~ AC-367**（30 条） |
| 当前基线 | 后端 **1952 passed / 105 deselected**（串行、干净库）；e2e **105 passed**；迁移 head **`0034`**；lint **36 warnings / 0 errors** |
| 风险等级 | **高**：动迁移、动两套既有扩散实现、删前端工作台；靠「先行为等价、后配置化」+ 分批次可独立上线控制 |

---

## 1. 背景与问题

### 1.1 现状事实（文件:行号）

| # | 事实 | 位置 | 影响 |
|---|---|---|---|
| F1 | 边表 `status` 只有 `pending` / `approved` 两值 | [chapter_link.py](file:///d:/aitest_copilot/app/models/chapter_link.py#L40-L45) | 没有「已作废」，只能物理删 |
| F2 | 删除边是 `session.delete(link)` | [links.py](file:///d:/aitest_copilot/app/incremental/links.py#L657-L716) | 历史链路断，无法解释「当初为什么这么判」 |
| F3 | 引用图接口无 `PATCH` | [links_router.py](file:///d:/aitest_copilot/app/incremental/links_router.py#L42-L228) | 关系类型写错只能删了重建 |
| F4 | 第二遍自查边，条件写死 `link_type IN ('references','depends_on')` + `status='approved'` | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L181-L198) | 规则硬编码 #1 |
| F5 | 波及分析自查边，条件与 F4 逐字重复，`max_hops` 钳死 1~3 | [impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L311-L368)、[impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L386-L457) | 规则硬编码 #2，第二份实现 |
| F6 | 第二遍是单层循环，波及是 BFS 队列 | [second_pass.py](file:///d:/aitest_copilot/app/incremental/second_pass.py#L571-L659)、[impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L386-L457) | 同一概念两种语义 |
| F7 | 波及扫描带手动种子 `manual_chapter_ids` | [impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L714-L757) | 前端长出「可交互工作台」 |
| F8 | 基线快照只绑 `version_id` | [document.py](file:///d:/aitest_copilot/app/models/document.py#L125-L154) | 删改边后历史重跑结果漂移 |
| F9 | 分析记录无图快照字段 | [incremental.py](file:///d:/aitest_copilot/app/models/incremental.py#L176-L193) | 无法复现「当时用的哪一版图」 |
| F10 | 第一遍逐章节送模型并配字符截断，但未变章节也跑 AI | [engine.py](file:///d:/aitest_copilot/app/incremental/engine.py#L490-L555) | 成本与上下文浪费 |
| F11 | prompt 是「前缀 + 正文」拼接，截断只砍正文 | [context.py](file:///d:/aitest_copilot/app/incremental/context.py#L331-L353) | 上下文块只能追加在正文之后 |
| F12 | 硬约束段由 `MATCH_CONSTRAINTS` 常量拼接 | [context.py](file:///d:/aitest_copilot/app/incremental/context.py#L294-L328) | 新约束必须加在代码常量，不进模板 |
| F13 | 已有 `system_settings` 键值配置表与 `audit_logs` | [system.py](file:///d:/aitest_copilot/app/models/system.py#L19-L67) | 配置与审计有现成落点 |

### 1.2 四个结构性问题

| 编号 | 问题 | 表现 | 后果 |
|---|---|---|---|
| P1 | 规则硬编码 | 边类型 / 跳数 / 状态过滤散落 2 文件 3 处 | 改规则必须改代码发版 |
| P2 | 实现重复 | 邻接构建 + 遍历写 2 份，语义不一致 | 修一处漏一处，两条链路结论对不上 |
| P3 | 边界渗透风险 | 消费侧两处各自硬编码 `_PROPAGATION_LINK_TYPES` | 「哪条边能传导」没有唯一出处，易反向沉淀进图模块 |
| P4 | 历史不稳定 | 边可物理删、可改类型，基线只绑文档版本 | 三个月后重跑结论不同，无法复盘 |

### 1.3 本期要达成的目标形态

```
章节引用图（事实层）：CRUD + 审核 + 编辑 + 快照，零扩散语义
        ↓ 图快照（只读、COW）
增量分析（策略层）：diff → 上下文组装（1 跳）→ AI 第一遍 → graph_walk（多跳）→ 映射聚合
```

---

## 2. 范围

### 2.1 本期做

| # | 内容 | 归属 Task |
|---|---|---|
| 1 | 引用图三态 `pending/approved/voided` + `updated_*` / `voided_*` + CHECK 重建 + 唯一键改普通索引 | T212 |
| 2 | `DELETE` 改软作废（行不删）+ 活跃集服务层判重 409 | T213 |
| 3 | `PATCH /chapter-links/{id}` 仅改 `link_type` + 其他字段 400 + 审计 | T214 |
| 4 | `GET /chapter-links/{id}/history` + 前端编辑入口与修改记录弹窗 | T215 |
| 5 | 图快照两表 + 基线 / 分析三个绑定列 | T216 |
| 6 | 快照创建 / 复用 / 确定性 hash + 存量回填脚本 | T217 |
| 7 | 唯一 `graph_walk` 纯函数 + `DiffusionConfig` + 配置读取兜底 | T218 |
| 8 | 第二遍改接统一引擎（行为等价，固定 1 跳） | T219 |
| 9 | 波及扫描改接 + 删除本地邻接/遍历实现与手动种子 | T220 |
| 10 | 分析记录绑定基线 / 目标快照 + 缺失与空图降级 + **渠道 C 自动打 `affected`（D7）** | T221 |
| 11 | 章节 diff（指纹 + 路径匹配）+ 未变章节跳过 AI + `force_full` | T222 |
| 12 | 1 跳上下文：R 集合 + 首尾摘录 + prompt 追加 | T223 |
| 13 | 上下文串味校验 + 「正文 > 上下文」预算优先级 + 两个截断布尔 | T224 |
| 14 | 超长章节切分 + 块级合并去重 + 截断/降级统计 | T225 |
| 15 | 前端单 Tab 结论清单 + 溯源详情浮层 + 清单导出 | T226 |
| 16 | e2e 改造（删手动种子用例、迁 testid、补单 Tab 断言） | T227 |
| 17 | 收官：残留清理、L6 载体、PROGRESS 回填、红线核对 | T228 |

### 2.2 本期不做（红线，违反即返工）

| # | 不做 | 为什么不做 |
|---|---|---|
| N1 | 不在引用图模块新增任何扩散语义（权重 / 跳数 / 开关 / 阈值） | 本期核心约定：图只存事实 |
| N2 | 不恢复 `voided → approved` | D2 拍板；恢复会引入活跃集冲突，收益低 |
| N3 | 不做「完整逐条 diff（基线原文 vs 文档变更原文）」 | 缺「基线实体 ↔ 章节正文」可靠映射，属 P3 |
| N4 | 不做波及评审批次表 / 流程状态机 | D3 删除波及工作台、D7 审计承载「已处理」事实，批次表失去前提 |
| N5 | 不保留手动选种子扫描 | D3 拍板彻底删除 |
| N6 | 不新增前端依赖（不引入 react-flow / d3 / 图表库） | 沿用 13 / 13.5 红线 |
| N7 | 不改第二遍的 1 跳语义（不跟随全局 `max_hops`） | 跟随配置会悄悄改变第二遍业务语义 |
| N8 | 不让 AI 参与上下文选择 / 标签优先级 / 图遍历 | 见 §3.6 与方案 §6 |
| N9 | 不在只读的 `GET /impact` 扫描里写库 | 13 期「扫描只读不落库」红线；D7 自动打标签放在**分析产出阶段**（见 §3.5） |
| N10 | **用户触发**的删除不物理删任何引用边 / 标签 / 结论 / 草稿行 | 沿用 13 期红线。**例外（明确允许物理删）**：系统幂等清理只有两处——`extract_links` 按 `source='rule'` 先删后插、`_persist_ai_links` 删上一轮 `status='pending'` 的 AI 边；它们不产生 `voided` 行，避免每次重算把历史行数越堆越大 |

### 2.3 与上游的兼容约束

| 约束 | 说明 |
|---|---|
| C1 | 既有「逐字节相同」冻结断言（AC-78 / AC-280 / AC-281 / 12.6 / 12.7）**零改动**：R 为空时 `build_user_prompt` 输出与改造前逐字节一致 |
| C2 | 既有 05 期判定逻辑与错误码在「行为等价」阶段**零变化** |
| C3 | 既有 13 期波及的实体集合 / 标签 / `path_confidence` / `hops` / `strength` 在改接后**逐条一致** |
| C4 | 既有 testid 一个不删；被删除交互对应的 testid 迁到新容器 |
| C5 | 权限口径不变：写接口项目管理员、读接口项目成员、访客拦截顺序「先判成员再判访客」 |
| C6 | `specs/` 入库，`.trae/` 与 `doc/` 不入库 |
| C7 | `app/documents/service.py` **只允许新增「建基线图快照」这一次调用**，既有激活 / 归档 / 审计逻辑一行不动；快照服务放在中立模块（见 §3.4），避免 `documents → incremental` 反向依赖 |

---

## 3. 业务语义裁决

### 3.1 D1 唯一键处置：删唯一键 + 服务层判重

| 方案 | 做法 | 缺点 | 结论 |
|---|---|---|---|
| A | 把 `status` 纳入唯一键 | 只能容纳「一条 approved + 一条 voided」，二次作废重建会撞键 | ❌ |
| B | 删除唯一键，服务层校验「活跃集唯一」 | 失去 DB 级最终防线，但语义正确 | ✅ |

**判重维度**：`(version_id, from_chapter_id, link_type, to_chapter_id)` 与 `(version_id, from_chapter_id, link_type, entity)`，**不含 `source`**（与旧唯一键一致，不得放宽）。

### 3.2 D2 作废即终态

`pending → approved → voided` 单向；本期不提供恢复接口。作废行不可编辑（409）。

### 3.3 D3 删除波及工作台

删除：手动种子参数、章节树勾选、独立链路区、双 Tab。保留：结清、草稿采纳/丢弃、评审回写（入口改为结论清单勾选）、受影响撤销。

### 3.4 D4 快照同 hash 复用 + 基线侧创建落点

同一版本同 `content_hash` 的快照直接复用（分析记录仍新写 `target_graph_snapshot_id` 指向该快照行）。快照表**不加唯一键**。

**基线侧创建落点（已裁决）**：

| 方案 | 做法 | 问题 | 结论 |
|---|---|---|---|
| A 基线确认时创建 | 在 `app/documents/service.py::activate_version` 写完 `BaselineSnapshot` 后，同事务调快照服务 | 需改 `documents/service.py` 一行调用 | ✅ 语义正确，历史最稳 |
| B 分析启动时补建 | 不碰 documents | 基线确认后若改过图，补建拿到的是**新图**，历史仍会漂移 | ❌ 违背 Q2 |

**裁决**：采用 A。快照服务放在**中立模块** `app/common/graph_snapshot.py`（只依赖 `app/models/chapter_graph.py`），`documents` 与 `incremental` 都只依赖它，**不形成 `documents → incremental` 反向依赖**。
`activate_version` 只新增一次调用，不改变既有事务边界与审计顺序。

### 3.5 D7 自动打标签挂在「产出阶段」，不挂在扫描

| 方案 | 做法 | 问题 | 结论 |
|---|---|---|---|
| A | `GET /impact` 扫描时写 `affected` 标签 | 破坏「扫描只读不落库」红线，读接口产生写副作用 | ❌ |
| B | 分析跑完的**产出阶段**（apply）写 `affected` 标签 + 审计，撤销走 `clear_label` | 与既有产出段同生命周期，可幂等、可回溯 | ✅ |

**裁决**：D7 的「自动打标签」在**分析结果产出**时执行；`GET /impact` 仍严格只读。撤销复用 04 期 `clear_label`（`clear_reason='misjudged'`），行不删。

**实施路径（钉死，避免 T221 无从下手）**：

1. 渠道 C 命中的实体由 `service.py` 转成 `apply.LabelableTarget(target_type, target_id, label_type='affected', rationale=...)`；
2. 与既有 `collect_labelable(decisions, conflicts)` 的结果**合并去重后**一起传给 `apply.write_labels`；
3. `apply.py` **零改动**（`write_labels` 本就接受 `affected`）；
4. **产品提示**：产出确认弹窗必须显示「本次将写入 N 条受影响标签」，用户可取消；取消则不写、不审计；
5. 开关：`incremental.apply.auto_affected=true`，关闭时退回「人工勾选后回写」的旧行为。

### 3.6 D5/D6 两个开关

- `incremental.split.skip_unchanged=true`：未变章节默认跳过 AI；接口 `force_full=true` 可覆盖（同一链路参数，不是第二条路径）。
- 图驱动局部校验（S4）默认关闭；开启只产 `possible_impact` 候选进冲突队列。

### 3.7 未变章节的结论沿用口径

未变章节**不写新的 `incremental_conclusions` 行**，映射阶段由其**渠道 B（基线实体归属）兜底为 `unchanged`**。

- 若基线上轮该章节有 `unchanged` 结论，也不复制新行——避免同一实体每个版本堆一条重复结论；
- 若上轮是 `changed` / `affected`，**不沿用**，同样走渠道 B 重新判定，避免把上一轮变更标签带进本轮造成假阳性；
- 该口径直接决定 AC-354 / AC-355 的断言：**「未变」= 无新结论行 + 实体标签为 `unchanged`**。

### 3.8 空快照 ≠ 缺失快照

基线确认时引用边可能尚未抽取，会得到 `edge_count=0` 的空快照。分析启动时若 `edge_count=0` 且当前活跃边非空 → 判定「基线确认时图未就绪」，**重建基线图快照并回填**，记 `graph_snapshot_rebuilt=true`，不计入「图变更」。

### 3.9 上下文串味的判据

标题 / 实体名命中上下文集合，**且**该名称在 S 正文未出现，**且**不在 S 的基线目标索引 → 才算串味，整条丢弃并计 `context_leak`。三个条件缺一不可（防止误杀同名合法目标）。

### 3.10 第二遍固定 1 跳

`propagate_impacts` 调 `walk` 时显式传 `max_hops=1`，**不读** `incremental.diffusion.max_hops`。只有波及扫描跟随配置。

---

## 4. 数据模型

### 4.1 迁移 `0035`：`document_chapter_links`

| 变更 | 内容 |
|---|---|
| 新增列 | `updated_by BIGINT NULL`、`updated_at DATETIME(3) NULL`、`voided_by BIGINT NULL`、`voided_at DATETIME(3) NULL`、`void_reason VARCHAR(200) NULL`（均带中文 comment） |
| CHECK | `ck_chlinks_status` DROP 后重建为 `('pending','approved','voided')` |
| 索引 | DROP `uk_chlinks_to_chapter` / `uk_chlinks_entity`；新增同名普通索引（保留查询性能） |
| 不变 | `ck_chlinks_target`、`ck_chlinks_link_type`、`ck_chlinks_source`、三个 FK |

### 4.2 迁移 `0036`：图快照

**`chapter_graph_snapshots`**

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | BIGINT PK | |
| `project_id` | BIGINT | 项目 |
| `version_id` | BIGINT | 文档版本 |
| `edge_count` | INT | 冗余计数 |
| `content_hash` | CHAR(64) | 确定性 SHA-256 |
| `created_by` | BIGINT | |
| `created_at` | DATETIME(3) | |

索引：`(version_id, created_at)`、`(project_id, version_id)`；**无唯一键**。
**外键**：`version_id` → `document_versions.id`，`ON DELETE RESTRICT`（文档版本只归档不物理删，快照必须能追溯）；`project_id` **不建 FK**（与既有审计表同口径，避免删除项目阻塞）。

**`chapter_graph_snapshot_edges`**

| 列 | 类型 | 说明 |
|---|---|---|
| `id` | BIGINT PK | |
| `snapshot_id` | BIGINT | FK → 快照头，`ON DELETE CASCADE` |
| `source_link_id` | BIGINT NULL | 来源边 id，**不建 FK** |
| `from_chapter_id` | BIGINT | 不建 FK |
| `to_chapter_id` | BIGINT NULL | |
| `entity` | VARCHAR(128) NULL | |
| `link_type` | VARCHAR(24) | |
| `confidence` | DECIMAL(3,2) NULL | 原样复制 |
| `source` | VARCHAR(16) | |

索引：`(snapshot_id, from_chapter_id)`、`(snapshot_id, to_chapter_id)`。
**刻意不含**：`status`（只复制 approved）、`rationale`、`created_at`。

**外键口径（T216 落地时逐列定死）**：

| 列 | 外键 | 理由 |
|---|---|---|
| `chapter_graph_snapshot_edges.snapshot_id` → `chapter_graph_snapshots.id` | **建，`ON DELETE CASCADE`** | 明细离开快照头就是孤儿；CASCADE 免去应用层「记得删两处」 |
| `chapter_graph_snapshots.version_id` → `document_versions.id` | **建，RESTRICT（默认）** | 版本只归档不物理删，快照必须可追溯 |
| `chapter_graph_snapshots.project_id` | **不建** | 与 `audit_logs` 同口径，避免删项目被快照阻塞 |
| `chapter_graph_snapshot_edges.source_link_id` | **不建** | 边可能被系统幂等清理，快照要能独立留存 |
| `chapter_graph_snapshot_edges.from_chapter_id` / `to_chapter_id` | **不建** | 快照是历史事实，章节被删不该让快照消失 |

**绑定列**

| 表 | 新列 |
|---|---|
| `baseline_snapshots` | `graph_snapshot_id BIGINT NULL` |
| `incremental_analyses` | `baseline_graph_snapshot_id BIGINT NULL`、`target_graph_snapshot_id BIGINT NULL` |

**三个绑定列的 FK 口径**：**一律不建外键**。理由：快照表只增不删，但历史分析 / 基线记录需要允许「快照被清理」后仍可读（读侧缺失即走 `snapshot_missing` 降级）；建 FK 会让快照清理阻塞业务记录。

### 4.3 `content_hash` 确定性口径（硬要求）

| 项 | 要求 |
|---|---|
| 排序 | 语义键升序 `(from_chapter_id, link_type, to_chapter_id, entity)`，空值归一（`to_chapter_id=None → -1`、`entity=None → ""`）；**不得**用 `id` 或查询返回顺序 |
| 空值 | 统一 JSON `null`，不得混用 `"NULL"` / 空串 / 缺字段 |
| 序列化 | `json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))`，再对 UTF-8 字节算 SHA-256 |
| 字段范围 | `from_chapter_id` / `to_chapter_id` / `entity` / `link_type` / `confidence` / `source`；不含 id / 时间戳 / 标题 |
| 版本 | 格式上线后不得静默修改；必须改时加 `v2:` 前缀 |

---

## 5. 后端接口

| 接口 | 变更 | 权限 |
|---|---|---|
| `GET /chapter-links` | 新增查询参数 `status`（含 `voided`）、`link_type`；响应新增 `updated_at` / `updated_by_name` / `void_reason` | 项目成员 |
| `POST /chapter-links` | 新增「活跃集唯一」校验，冲突 409 `DUPLICATE_CHAPTER_LINK` | 项目管理员 |
| `PATCH /chapter-links/{id}` | **新增**：仅接受 `link_type`；出现 `from_chapter_id` / `to_chapter_id` / `entity` / `confidence` → 400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`；作废行 409；类型与目标形态不匹配 → 400 | 项目管理员 |
| `DELETE /chapter-links/{id}` | 改为软作废：`status='voided'` + 三个 voided 字段 + 审计；仍返回 **204** | 项目管理员 |
| `GET /chapter-links/{id}/history` | **新增**：返回该边审计记录（时间 / 操作人 / 动作 / 前后值），按 `created_at DESC` | 项目成员 |
| `POST /chapter-links/extract` / `analyze` / `approve*` | 不变 | 不变 |
| `GET /api/projects/{project_id}/incremental/analyses/{analysis_id}/impact` | **删除查询参数 `chapter_ids`**（内部 `manual_chapter_ids` 入参一并删）；**保留 `include_history`**；`stats` 增 `cycle_cut_count` / `graph_snapshot_rebuilt` / `graph_changed_since_baseline`；**仍只读** | 项目成员（访客 403） |
| `POST /api/projects/{project_id}/incremental/...`（分析启动） | 新增 `force_full: bool = false`；写 `baseline_graph_snapshot_id` / `target_graph_snapshot_id` | 项目管理员 |
| 产出 / 结清 / 草稿 | 接口不变；**D7 自动打标签在产出阶段**（受 `incremental.apply.auto_affected` 控制） | 不变 |

**新增错误码**：
- `DUPLICATE_CHAPTER_LINK`（409）—— 活跃集判重冲突（**既有错误码，语义不变**：原先靠唯一键撞 1062，现改为服务层判重，HTTP 码与 code 均不变）
- `CHAPTER_LINK_ALREADY_VOIDED`（409）—— 对已作废的边再次作废（**T213 落地时新增**，方案原只说「作废行不可编辑返回 409」，未定义重复作废的码）
- `CHAPTER_LINK_FIELD_NOT_EDITABLE`（400）—— 编辑时试图改不可编辑字段（**T214 落地时新增**）

**不变错误码**：`CHAPTER_LINK_NOT_FOUND`（404）、`GUEST_NOT_ALLOWED`（403）、`NOT_PROJECT_ADMIN`（403）、`PROJECT_ARCHIVED`（409）、`INVALID_CHAPTER_LINK`（400，**T214 复用**：非法 `link_type` 与「类型与目标形态不匹配」均走这个既有码）。

---

## 6. 前端

| 组件 | 变更 |
|---|---|
| `ChapterLinkTable.tsx` | 操作列新增「编辑」（仅 `link_type` 下拉）；作废行不可编辑；`voided` 行展示作废原因与置灰 |
| `ChapterLinkDetailModal.tsx` | 新增「修改记录」区，消费 `GET /{id}/history` |
| `ChapterLinkEditModal.tsx`（新增） | 编辑弹窗：**只有「关系类型」**一个可编辑项；类型下拉按目标形态过滤（章节型只给引用 / 依赖，实体型只给相关）；底部说明「源/目标错了请作废后重加」 |
| `ChapterLinkDrawer.tsx` | 新增「已作废」区（`voided` 单独一区，不混进「已生效」）；接编辑弹窗 |
| `ProjectIncrementalDrawer.tsx` | 双 Tab → **单 Tab「分析结果」** |
| `IncrementalImpactPanel.tsx` | 删除手动种子 / 重扫按钮 / 独立链路表格；保留统计条与实体表 |
| `ImpactEntityTable.tsx` | 行操作新增「确认为受影响 / 撤销受影响」；行点击打开溯源详情；新增「导出 CSV」 |
| `ImpactTraceDrawer.tsx`（新增） | 只读溯源详情，承接原链路区内容与 `impact-paths-collapse` testid |

**testid 契约**：`impact-paths-collapse` 迁到 `ImpactTraceDrawer` 容器；实体行 / 判定理由 / 章节树既有 testid 全部保留；新增 `impact-trace-open-{type}-{id}`、`impact-export-button`。

**14 期 T215 落地时新增的 testid**：`chapter-link-edit-btn-{id}`（编辑按钮）、
`chapter-link-edit-modal`（编辑弹窗）、`chapter-link-edit-type-select`（类型下拉）、
`chapter-link-edit-confirm-btn`（保存按钮）、`chapter-link-edit-hint`（底部说明）、
`chapter-link-history-table`（修改记录表）、`chapter-link-voided-section` /
`chapter-link-voided-table`（已作废区）。既有 `chapter-link-detail-btn-{id}` 保留。

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单（**不做就是红**）

| # | 文件 | 现有断言 | 本期为什么必须改 |
|---|---|---|---|
| 1 | `tests/incremental/test_chapter_link_delete.py` | `_rows(db, version) == []`（物理删除） | 软作废后行仍在；改为「行存在且 `status='voided'`，活跃集不含它」 |
| 2 | `tests/incremental/test_chapter_link_models.py` | `CHAPTER_LINK_STATUSES == ("pending","approved")` | 三态后必须扩为三值 |
| 3 | `tests/incremental/test_chapter_link_migration.py` | 迁移 head / 列集合断言 | 新增 `0035` / `0036` 后 head 断言更新 |
| 4 | `tests/incremental/test_impact_api.py` | 请求带 `chapter_ids` 查询参数 | 参数删除，相关用例改为「传了被忽略、返回 200」或删除 |
| 5 | `tests/incremental/test_impact_seeds.py` | `_seeds(..., manual_chapter_ids=[...])` 3 条 | 手动通道删除，3 条用例删除或改为「四通道 → 三通道」 |
| 6 | `scripts/check_frontend_contract.py` | `EXPECTED_PAIRS = 13`、`EXPECTED_ENDPOINTS = 8` | **本期不需要改**：该脚本只覆盖 impact / review / new-drafts 等 8 个**波及相关**端点与 13 组 impact 相关 schema；chapter-links 的新端点（`PATCH` / `history`）与列表新字段**不在其覆盖范围**。T227 只做「确认仍全绿」，不调计数 |
| 7 | `tests/e2e/test_incremental_impact_ui.py` | 依赖双 Tab / 手动选种子 | 单 Tab + 详情浮层，交互步骤改写（T227） |
| 8 | `tests/test_config.py` 等迁移 head 断言 | `0034` | 升级后断言 `0036` |

> 其余既有测试**零改动**。若实施中发现必须改，先停下来说明，不得直接改断言。

### 7.2 既有断言是否受影响（逐条核对）

| 断言 | 是否受影响 | 为什么 |
|---|---|---|
| AC-78 / AC-280 / AC-281 的 prompt 逐字节冻结 | **否** | 上下文块只在 R 非空时追加；R 为空输出不变 |
| 12.6 / 12.7 基线清单逐字节冻结 | **否** | 前缀段落顺序不动 |
| 05 期第一遍判定 / 越界丢弃 | **否** | 只增加「送不送 AI」的过滤，判定逻辑不动 |
| 05 期第二遍冲突结构与错误码 | **否** | 改接统一引擎以「对外可观测结果等价」为准 |
| 13 期波及实体集合 / 标签 / 置信度 / 跳数 | **否** | `graph_walk` 复现原 BFS 语义；改接前先跑等价性比对 |
| 13 期「扫描不落库」 | **否** | D7 自动打标签放在产出阶段，扫描仍只读 |
| 13.5 章节聚合索引 41 条 node 校验 | **否** | 纯前端索引逻辑不动 |
| 访客 403 / 管理员鉴权 | **否** | 权限口径零改动 |
| 标签行 / 结论行不物理删除 | **否** | 软作废新增，旧删除路径改为状态变更 |

### 7.3 AC 清单

#### 引用图（T212 ~ T215）

**AC-338 三态落库**
- 给定：迁移 `0035` 已执行
- 当：查询 `document_chapter_links` 的 CHECK 与列
- 则：`status` 允许 `pending` / `approved` / `voided`；存在 `updated_by` / `updated_at` / `voided_by` / `voided_at` / `void_reason`；两个旧唯一键已删除且同名普通索引存在

**AC-339 软作废**
- 给定：一条 `approved` 边
- 当：调用 `DELETE /chapter-links/{id}`
- 则：返回 204；数据库该行仍存在且 `status='voided'`、`voided_at` / `voided_by` 非空；活跃集查询不再包含它

**AC-340 活跃集判重**
- 给定：同版本同源同类型同目标已有一条 `approved` 边
- 当：再新增一条同样的边
- 则：返回 409 `DUPLICATE_CHAPTER_LINK`；若旧边已 `voided`，新增成功

**AC-341 仅改关系类型**
- 给定：一条 `pending` 或 `approved` 边
- 当：`PATCH` 传 `link_type`
- 则：200 且类型更新；请求体携带 `from_chapter_id` / `to_chapter_id` / `entity` / `confidence` 任一 → 400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`；对 `voided` 行编辑 → 409
- 追加（T214 落地）：`link_type` 非法 → 400 `INVALID_CHAPTER_LINK`；类型与目标形态不匹配（章节型 ↔ 实体型互改）→ 400 `INVALID_CHAPTER_LINK`（防脏边）；改成与既有活跃边重复 → 409 `DUPLICATE_CHAPTER_LINK`；编辑只改类型，**不改状态**（`pending` 仍是 `pending`）

**AC-342 编辑审计**
- 给定：一条边被编辑类型
- 当：查询审计
- 则：存在 `action='document.chapter_link.update'`，`before_data` 与 `after_data` 均含 `link_type` 的前后值
- 追加（T214 落地）：`before_data` 与 `after_data` 的端点（`from_chapter_id` / `to_chapter_id` / `entity`）与 `status` **相同**——证明只改了类型

**AC-343 修改记录可追溯**
- 给定：一条边经历采纳、编辑、作废
- 当：`GET /chapter-links/{id}/history`
- 则：返回 ≥3 条记录，含时间、操作人、动作、字段前后值，按时间倒序
- 追加（T214 落地）：**成员可读**（不限于管理员）；返回项含 `actor_name`（操作人用户名）；不存在的边 → 404 `CHAPTER_LINK_NOT_FOUND`；记录覆盖 `create` / `approve` / `update` / `delete` 四类动作

#### 快照（T216 ~ T217）

**AC-344 快照两表与绑定列**
- 给定：迁移 `0036` 已执行
- 当：检查表结构
- 则：两表存在且字段与 §4.2 一致；`baseline_snapshots.graph_snapshot_id` 与 `incremental_analyses` 两个快照列存在且可空
- 追加（T216 落地）：两表**无唯一键 / 无唯一索引**（D4）；明细 → 头的 FK 带 `ON DELETE CASCADE`（实跑：删头后明细 0 条）；三个绑定列**不建外键**；表头 → `document_versions` 的 FK 为 RESTRICT

**AC-345 快照创建与复用**
- 给定：某版本有 N 条 `approved` 边
- 当：连续两次请求创建该版本快照（中间不改图）
- 则：第二次复用第一条快照（同 id），`edge_count=N`，`content_hash` 两次相同
- 追加（T217 落地）：查复用按 **`(version_id, content_hash)`**（不是「该版本最新的快照」）；**只快照 `approved` 边**（`pending` / `voided` 不进快照）；明细**原样保留置信度**（NULL 不归一）；`load_snapshot_edges` **单条 SELECT**（禁 N+1）且按 `id` 排序；**图变了 → 建新快照**且旧快照明细不受影响（COW）

**AC-346 hash 确定性与回填幂等**
- 给定：同一份边集合以不同查询顺序读取、含 NULL 置信度
- 当：计算 `content_hash`
- 则：结果一致；回填脚本重复执行两次不新增快照行（复用同 hash）
- 追加（T217 落地）：`Decimal('0.8')` 与 `Decimal('0.80')` → **同 hash**（固定 `f"{value:.2f}"`）；`Decimal` 序列化不抛 `TypeError`；**空图也有 hash**（空快照 ≠ 缺失快照）；hash **不含 id / 时间戳 / 标题**；回填只处理 `graph_snapshot_id IS NULL` 的行（已有绑定的跳过）

#### 引擎（T218 ~ T220）

**AC-347 统一引擎语义**
- 给定：A→B→C→A 的环、D 为孤立节点、一条 `confidence=NULL` 的边
- 当：`walk(max_hops=3)`
- 则：环路被切断且 `cycle_cut_count≥1`；孤立节点不出路径；NULL 置信度按 1.0 参与连乘；第 4 跳不可达；`min_path_confidence` 生效
- 追加（T218 落地）：`cycle_cut_count` **只数真环**（目标在当前路径上），「被别人先到过」的剪枝不算环（菱形图 A→B、A→C、B→D、C→D 的 `cycle_cut_count == 0`）；路径置信度是**连乘**不是相加（0.8 × 0.5 = 0.40）；同起点同终点**保留置信度最高**的那条；路径排序 `(hops, to_chapter_id, from_chapter_id)`；`source` **只作展示不做加权**（rule / manual / ai 同等参与）；`unreachable_seeds` 是**纯图属性**（种子在图里没有出边），与种子顺序无关；`min_path_confidence` 只在**产出时**过滤、**不参与剪枝**；`max_hops` 钳制在 1~5（越界取边界值）

**AC-348 配置兜底**
- 给定：`system_settings` 缺失或 JSON 非法
- 当：读取扩散配置
- 则：回落默认（`depends_on, references` / 3 跳 / `global_visited`）并记 warning；分析不失败
- 追加（T218 落地）：**逐项独立判定**——一项坏的不影响其它项；`bool` 不当整数用（`True` 不等于 1 跳）；**空数组是非法值**（空 `edge_types` 会让波及面永远为空）；阈值越界（>1）判非法而非钳制；越界的 `max_hops` 钳制到 1~5 但仍记 warning；JSON 字符串形式（`"2"` / `'["depends_on"]'`）也认；显式存 `None` 的阈值 = 不限（不是非法）

**AC-349 第二遍行为等价**
- 给定：同一份分析数据
- 当：改接前后的第二遍各跑一次
- 则：`possible_impact` 的条数、实体集合、标签、冲突原因逐条一致；第二遍固定 1 跳（全局 `max_hops` 改为 2 时第二遍结果不变）
- 追加（T219 落地）：**`cycle_policy` 必须是 `path_visited`**（默认 `global_visited` 会剪掉「B 既是源又是目标」的边，少一条 `possible_impact`）；`depends_on` 与 `references` **两种边都参与传播**；等价判据（oracle）**自包含**、不复用被改接模块的私有常量；每个等价场景**必须真的产出** `possible_impact`（防空对空）；`max_hops=1` 通过**直接断言传给 `walk` 的配置**来守（因传播源必须是强章节，第二跳天然被跳过，靠结果守不住）

**AC-350 波及扫描行为等价**
- 给定：同一份分析数据
- 当：改接前后各跑一次波及扫描
- 则：实体集合、标签、`path_confidence`、`hops`、`strength` 逐条一致
- 追加（T220 落地）：**`max_hops` 上限仍是 3**（13 期已发布的产品行为，与统一引擎的 5 不同）；**断环策略用默认的 `global_visited`**（与第二遍的 `path_visited` **相反**——旧实现是全局 visited，首达即固定）；第 4 跳不可达；**`rationale` 保留在路径链里**（按 `source_link_id` 批量回查原边补上，`graph_walk.WalkEdge` 刻意不带理由）；等价判据（oracle）**自包含**、每个场景**必须真的产出**路径与实体（防空对空）；`max_hops` 钳制**收口到一个函数**（`traverse` 是公开函数，外部测试直接调用）

**AC-351 手动种子入口移除**
- 给定：波及接口
- 当：请求携带 `chapter_ids`（原手动种子参数）
- 则：FastAPI 忽略该未知查询参数、**返回 200 不报错**；结果中不出现任何手动种子（种子只来自结论 / 草稿 / 历史三通道）
- 追加（T220 落地）：**接口签名与 `_seed_chapters` / `scan_impact` 签名都不含 `chapter_ids` / `manual_chapter_ids`**（行为断言不够——参数在签名里但不接进引擎时，行为仍对）；种子通道从 4 个变 **3 个**（`manual` 通道整个移除，`_SOURCE_PRIORITY` 同步）

#### 流程与分块（T221 ~ T225）

**AC-352 分析绑定两个快照**
- 给定：存在基线快照与目标版本
- 当：启动一次分析
- 则：分析记录的两个快照列非空；基线图快照与基线记录指向同一 id

**AC-353 快照缺失与空图降级**
- 给定：基线记录 `graph_snapshot_id IS NULL`，或快照 `edge_count=0` 而当前活跃边非空
- 当：启动分析
- 则：前者补建并回填；后者重建基线图快照并记 `graph_snapshot_rebuilt=true`；分析不失败

**AC-354 章节 diff 判定**
- 给定：目标版本与基线版本
- 当：执行 diff
- 则：新增 / 删除 / 修改 / 未变 / 移动（正文未变）/ 移动（正文变）六类判定正确；未变章节不进入 AI 队列

**AC-355 未变章节跳过与强制全量**
- 给定：未变章节
- 当：默认分析
- 则：该章节不调用模型，`skipped_unchanged` 计数 +1；`force_full=true` 时全部章节送 AI

**AC-356 R 集合严格 1 跳**
- 给定：A→B→C 链
- 当：计算 `R(A)`
- 则：`R(A)={B}`，不含 C；`mentions_entity` 边不产生上下文；自环被剔除

**AC-357 上下文 prompt 追加与向后兼容**
- 给定：R 非空 / R 为空两种章节
- 当：组装 prompt
- 则：R 非空时上下文块追加在正文之后且含来源提示；R 为空时输出与改造前**逐字节一致**；前缀段落顺序逐字不变

**AC-358 摘录与截断计数**
- 给定：R 有 8 个章节、总长度超预算
- 当：组装上下文
- 则：摘录每章 ≤ `per_chapter_chars`；数量按 `max_chapters` 截断记 `context_count_truncated`；预算不足记 `context_budget_truncated`；两者可同时为真

**AC-359 上下文串味拦截**
- 给定：模型把上下文标题 / 上下文独有实体名当作本章节结论；另有一条同名但属于 S 基线目标的结论
- 当：校验
- 则：前者整条丢弃且 `context_leak` +1；后者保留（三条件豁免生效）

**AC-360 正文优先**
- 给定：正文 + 上下文超预算
- 当：组装
- 则：先砍上下文（记 `context_dropped=true`），正文保持完整；上下文全砍仍超预算才切正文

**AC-361 超长章节切分与合并**
- 给定：单章超过预算、含表格、含空章节
- 当：切分与合并
- 则：按语义边界切分并带 overlap；块级结果按规则合并去重；`truncated_chapters` / `skipped_oversize` / `boundary_noise` 统计正确

#### 前端与收官（T226 ~ T228）

**AC-362 单 Tab 与只读溯源**
- 给定：分析记录详情
- 当：打开抽屉
- 则：只有一个「分析结果」Tab；不存在手动选种子入口与独立链路区；实体行可打开只读溯源详情；`impact-paths-collapse` testid 仍可定位

**AC-363 清单导出**
- 给定：实体清单已筛选
- 当：点击导出
- 则：下载 CSV 仅含当前筛选结果（不受分页影响）

**AC-364 e2e 改造**
- 给定：既有波及相关 e2e
- 当：执行 e2e 全量
- 则：手动种子用例已删除；单 Tab、溯源详情均有断言；**全量仅剩已知遗留失败**（项目列表归档相关的 2 条，**不属本期**）

**AC-365 收官与遗留载体**
- 给定：本期全部 Task 完成
- 当：收官核对
- 则：红线 **21 条**逐条有证据；L6「已评审」载体可由审计与标签状态回答；`PROGRESS.md` 已回填；全量 pytest / build / lint 通过（**e2e 全量的已知遗留 2 条见 AC-364**）

**AC-366 上下文截断文案统一**
- 给定：`context_count_truncated` 或 `context_budget_truncated` 任一为 true
- 当：渲染统计条
- 则：只出现一条统一文案「因上下文长度限制，部分引用章节参考信息已被截断」；不得出现两套文案，也不得只判断其中一个字段

**AC-367 受影响实体自动打标签（D7）**
- 给定：一次分析完成，渠道 C 命中 N 个基线实体
- 当：执行产出（confirm）
- 则：这 N 个实体自动写入 `affected` 标签并写审计（`action='baseline.label.apply'`，来源标 `diffusion`）；`incremental.apply.auto_affected=false` 时**不自动写**；产出确认弹窗展示「将写入 N 条受影响标签」且允许取消；撤销走 `clear_label`，行不物理删
- **落地拆分**：后端部分（自动写入 + 审计 + 开关 + `apply_stats.diffusion_count`）由 **T221-3** 完成（`0aa5d40` + `d228c53`）；前端弹窗的「N」与文案修正由 **T226** 完成

---

## 8. 非功能

| 项 | 要求 |
|---|---|
| 性能 | 快照边一次性查询（禁止 N+1）；R 集合计算 O(出边数)；hash 计算只遍历一次 |
| 数据量 | `max_hops` 钳制 1~5；`max_blocks_per_chapter=20`；实体每只留最高置信展示路径 |
| 可观测 | `stats` 覆盖 §4.6 全部指标，前端统计条可见 |
| 安全 | 写接口项目管理员；读接口项目成员；访客 403；编辑 / 作废 / 撤销全写审计 |
| 兼容 | 存量分析标记 `legacy`，溯源回退读活图并提示 `snapshot_missing` |
| 回滚 | 开关 `context.enabled=false`、`split.skip_unchanged=false`、`diffusion.*` 默认值即等价旧行为 |

---

## 9. 依赖与影响

| 方向 | 内容 |
|---|---|
| 上游依赖 | 05 第一遍/第二遍、12 + 12.5 引用图与评审、13 波及、13.5 前端组件 |
| 下游影响 | 07 测试点 / 08 用例分析读取基线标签时不受影响（标签结构不变） |
| 迁移影响 | 开发库 / 干净库 / e2e 库均需升级到 `0036` |
| 测试影响 | 见 §7.1 的 8 处主动更新 |

---

## 10. 风险与规避

| # | 风险 | 等级 | 规避 |
|---|---|---|---|
| R1 | 迁移改唯一键 + CHECK，非事务 DDL 半成品 | 高 | 分 `0035`/`0036`；先加可空列→回填→收紧；`SHOW CREATE TABLE` 确认；双库往返 + `check_migration.py` |
| R2 | 软作废破坏既有删除语义 | 高 | 路径与 204 不变；更新 5 条 AC-225 断言为「行存在且 voided」 |
| R3 | 第二遍改接行为漂移 | 高 | 先行为等价、后配置化；用现有增量全量测试回归 |
| R4 | 删除工作台破坏 e2e | 中 | 保留 testid；被删交互用例同批次删除并登记 |
| R5 | 上下文串味 | 高 | 提示层 + 结构化校验 + 统计（三条件豁免） |
| R6 | 上下文挤掉正文 | 高 | 硬优先级「正文 > 上下文」 |
| R7 | hash 不确定导致假阳性 | 高 | 语义键排序 + `sort_keys` + NULL 统一 + 字段范围固定 |
| R8 | 空快照被误判为「无受影响」 | 高 | `edge_count=0` 单独判、单独重建并记 `graph_snapshot_rebuilt` |
| R9 | 未变章节跳过导致漏判 | 中 | `force_full` 兜底 + S4 可选开关 |
| R10 | 分块合并出错 | 中 | 语义边界切分 + 专项用例 |
| R11 | **并发判重 TOCTOU**：删唯一键后，两个管理员同时新增同一条边可能都通过服务层检查 | 中 | 已知取舍（D1 无 DB 兜底）；登记风险，上线后观察；必要时对 `(version_id, from_chapter_id)` 加行锁 |
| R12 | **`content_hash` 的 `Decimal` 格式漂移**：`str(Decimal('0.8'))` ≠ `str(Decimal('0.80'))` | 中 | 固定 `f"{value:.2f}"`，并加「0.8 与 0.80 同 hash」单测 |
| R13 | **D7 自动打标签改变既有产品语义**：跑一次分析就自动改基线标签 | 中 | 产出确认弹窗明示条数并可取消；`auto_affected` 开关可关，退回人工勾选 |

---

## 11. 后续期

| 项 | 说明 |
|---|---|
| 完整逐条 diff | 需先建「基线实体 ↔ 章节正文」映射（P3） |
| 草稿合并到已有实体 | 第四条采纳路径（P2） |
| `voided → approved` 恢复 | 需校验活跃集唯一（P2-2） |
| AI 摘要（T3） | `summary_enabled` 开启后的质量评估 |
| 图驱动局部校验（S4） | 默认关，评估后再考虑开 |
| pytest 专用测试库 | 全量断言与开发库隔离（长期挂账） |
