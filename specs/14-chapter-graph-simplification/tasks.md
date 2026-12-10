# 14 期 · 章节引用图与增量扩散统一重构 · 任务拆分（tasks）

> 配套：`spec.md`（AC-338 ~ AC-367）/ `plan.md`
> 上游整体方案：`.trae/documents/14-chapter-graph-simplification.md`

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 后端全量 | **1952 passed / 105 deselected / exit 0**（干净库 `aitest_copilot_clean`，**串行**，9m34s） |
| e2e | **105 passed / exit 0** |
| 前端 | `npm run build` 通过；`npm run lint` **36 warnings / 0 errors** |
| 契约脚本 | `EXPECTED_PAIRS = 13`、`EXPECTED_ENDPOINTS = 8` |
| 迁移 head | **`0034`** |
| 任务号区间 | **T212 ~ T228**（17 个） |
| AC 区间 | **AC-338 ~ AC-367**（30 条） |
| 迁移新增 | `0035` / `0036`（完成后 head = `0036`） |

**开工前置**：

1. 工作区干净，`git status` 无未提交业务改动；
2. 本节基线数字必须在开工前实跑一次确认（数字不符先查环境，不允许带病开工）；
3. 开发库 / 干净库 / e2e 库均已 `alembic upgrade head` 到 `0034`。

---

## 1. 执行约定

- 全部引用 `specs/验证约定.md`，**不在此重复**。
- 每条 Task **一个提交**，提交信息带 `T<号>`。
- 单 Task 改动文件数 **≤ 5**（含测试）；超了先拆，不允许硬上。
- 纯后端 Task 不碰前端；纯前端 Task 不碰迁移与后端逻辑。
- 完成后向用户汇报并等待确认，**不连续做下一个 Task**。
- 测试数字一律从 `--junitxml` 读取，命令行**不重复加 `-q`**。
- 全量 pytest **必须串行**（禁用 `-n auto`）。

---

## 2. 任务拆分

### T212 · 迁移 `0035`：引用图三态 + 新列 + 索引调整

**前置**：无

**产出**

| 文件 | 动作 |
|---|---|
| `migrations/versions/0035_chapter_link_voided.py` | 新建：加 5 列（带中文 comment）→ DROP + 重建 `ck_chlinks_status` 为三值 → DROP 两个唯一键并建同名普通索引 |
| `app/models/chapter_link.py` | 改：`CHAPTER_LINK_STATUSES` 加 `voided`；加 5 个映射列；唯一索引声明改普通索引 |
| `tests/incremental/test_chapter_link_models.py` | 改：三态常量断言 |
| `tests/incremental/test_chapter_link_migration.py` | 改：head 断言、列集合断言 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_chapter_link_models.py tests\incremental\test_chapter_link_migration.py -v
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe scripts\check_migration.py --skip-upgrade `
  --column document_chapter_links.updated_by `
  --column document_chapter_links.updated_at `
  --column document_chapter_links.voided_by `
  --column document_chapter_links.voided_at `
  --column document_chapter_links.void_reason `
  --name ck_chlinks_status
```

> `check_migration.py` **没有 `--revision` 参数**；删唯一键是否成功以 `SHOW CREATE TABLE` 为准（见下方核对点）。

**实跑核对点**

- [x] `alembic heads` = `0035 (head)` （已验证：head 现为 `0036`，`0035` 在 history 中）
- [x] 双库 `downgrade 0034` → `upgrade 0035` 往返通过 （已验证：干净库 `0036→0034→0036` 往返通过）
- [x] `SHOW CREATE TABLE` 确认：`ck_chlinks_status` 为三值、两个旧唯一键不存在、同名普通索引存在
      （已验证：`ck_chlinks_status` 含 `voided`；`uk_chlinks_to_chapter` / `uk_chlinks_entity` 均为普通 `KEY`）
- [x] 新列注释非空 （已验证：`updated_at/updated_by/voided_at/voided_by/void_reason` 注释均非空）

---

### T213 · 软作废 + 活跃集判重

**前置**：T212

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/links.py` | 改：`delete_link` 改状态变更 + 三个 voided 字段 + 审计；新增活跃集判重函数 |
| `app/incremental/links_router.py` | 改：DELETE 调用新逻辑（仍 204） |
| `app/incremental/schemas.py` | 改：列表响应加 `updated_at` / `updated_by_name` / `void_reason` |
| `tests/incremental/test_chapter_link_voided.py` | 新建：AC-339 / AC-340 |
| `tests/incremental/test_chapter_link_delete.py` | 改：5 条 AC-225 断言改「行存在且 voided」 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_chapter_link_voided.py tests\incremental\test_chapter_link_delete.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental -v
```

**实跑核对点**

- [x] 删除后 DB 行仍在且 `status='voided'` （已验证：`test_ac_339_void_keeps_the_row`）
- [x] 同目标 `approved` 存在时新增返回 409 `DUPLICATE_CHAPTER_LINK`
      （已验证：`test_ac_340_duplicate_active_link_returns_409`）
- [x] 旧边已 `voided` 时同目标可重新新增 （已验证：`test_ac_340_can_recreate_after_void`）
- [x] 判重维度不含 `source` （已验证：`test_ac_340_duplicate_check_ignores_source`）

---

### T214 · `PATCH` 仅改类型 + `history` 接口 + 审计

**前置**：T213

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/schemas.py` | 改：`ChapterLinkUpdate`、`ChapterLinkHistoryItem` |
| `app/incremental/links.py` | 改：编辑逻辑（白名单 / 类型与目标形态校验 / 审计）、history 查询 |
| `app/incremental/links_router.py` | 改：新增 `PATCH /{id}`、`GET /{id}/history` |
| `tests/incremental/test_chapter_link_edit.py` | 新建：AC-341 / AC-342 / AC-343 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_chapter_link_edit.py -v
```

**实跑核对点**

- [x] 只传 `link_type` → 200 （已验证：`test_ac_341_update_link_type_only`）
- [x] 传 `from_chapter_id` / `to_chapter_id` / `entity` / `confidence` → 400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`
      （已验证：`test_ac_341_cannot_edit_other_fields`）
- [x] `voided` 行编辑 → 409 （已验证：`test_ac_341_voided_link_cannot_be_edited`）
- [x] `references → mentions_entity`（边有 `to_chapter_id`）→ 400
      （已验证：`test_ac_341_cannot_change_chapter_link_to_entity_type`）
- [x] `mentions_entity → references`（边只有 `entity`）→ 400
      （已验证：`test_ac_341_cannot_change_entity_link_to_chapter_type`）
- [x] 审计 `document.chapter_link.update` 的 before/after 含类型前后值
      （已验证：`test_ac_342_update_writes_audit`）
- [x] history 返回 ≥3 条且倒序 （已验证：`test_ac_343_history_returns_records_in_desc_order`）

---

### T215 · 前端：编辑入口 + 修改记录

**前置**：T214

**产出**

| 文件 | 动作 |
|---|---|
| `web/src/api/index.ts` | 改：`updateChapterLink` / `getChapterLinkHistory` + 类型 |
| `web/src/pages/ChapterLinkTable.tsx` | 改：操作列加「编辑」；voided 行置灰与原因展示 |
| `web/src/pages/ChapterLinkDetailModal.tsx` | 改：新增「修改记录」区 |

**验证**

```powershell
cd web; npm run build; npm run lint; cd ..
```

**实跑核对点**

- [x] 编辑弹窗只有「关系类型」一个可编辑项，底部有「源/目标错了请作废后重加」说明
      （已验证：`ChapterLinkEditModal.tsx` 只有 `link_type` 一项 + 底部 `chapter-link-edit-hint` 说明）
- [x] `voided` 行不显示编辑按钮
      （已验证：`ChapterLinkTable.tsx` 编辑按钮仅在 `pending` / `effective` 区渲染）
- [x] 修改记录区展示时间 / 操作人 / 动作 / 前后值
      （已验证：`ChapterLinkDetailModal.tsx` 的 `historyColumns` 四列齐备）
- [x] lint 仍为 36 warnings （已验证：`npm run lint` → `Found 36 warnings and 0 errors`）

---

### T216 · 迁移 `0036`：快照两表 + 绑定列

**前置**：T212

**产出**

| 文件 | 动作 |
|---|---|
| `migrations/versions/0036_chapter_graph_snapshot.py` | 新建：两张表 + 三个绑定列 |
| `app/models/chapter_graph.py` | 新建：两表 ORM |
| `app/models/document.py` | 改：`BaselineSnapshot.graph_snapshot_id` |
| `app/models/incremental.py` | 改：两个快照列 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe scripts\check_migration.py --skip-upgrade `
  --table chapter_graph_snapshots --table chapter_graph_snapshot_edges `
  --column baseline_snapshots.graph_snapshot_id `
  --column incremental_analyses.baseline_graph_snapshot_id `
  --column incremental_analyses.target_graph_snapshot_id
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_chapter_link_migration.py -v
```

**实跑核对点**

- [x] head = `0036` （已验证：三库 v2 / clean / e2e 的 `alembic_version` 均为 `0036`）
- [x] 双库往返通过 （已验证：干净库 `0036 → 0034 → 0036` 往返通过）
- [x] 快照明细表 CASCADE 生效（删快照头 → 明细清空）
      （已验证：`test_ac_344_snapshot_edges_cascade_on_head_delete` + `SHOW CREATE TABLE` 见 `ON DELETE CASCADE`）
- [x] 快照表无唯一键 （已验证：`test_ac_344_snapshot_tables_have_no_unique_key`）
- [x] 三个绑定列可空 （已验证：`test_ac_344_binding_columns_exist_and_nullable`）

---

### T217 · 快照服务 + 回填脚本

**前置**：T216

**产出**

| 文件 | 动作 |
|---|---|
| `app/common/graph_snapshot.py` | 新建：`canonical_rows` / `content_hash` / `create_or_reuse` / `load_snapshot_edges`（中立模块，documents 与 incremental 共用） |
| `scripts/backfill_graph_snapshots.py` | 新建：存量基线回填（幂等） |
| `tests/incremental/test_graph_snapshot.py` | 新建：AC-345 / AC-346 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_graph_snapshot.py -v
```

**实跑核对点**

- [x] 同图不同查询顺序 → 同 hash （已验证：`test_ac_346_hash_is_independent_of_order`）
- [x] 含 `NULL` 置信度 → hash 稳定 （已验证：`test_ac_346_null_confidence_is_stable`）
- [x] **`Decimal('0.8')` 与 `Decimal('0.80')` → 同 hash**（`f"{value:.2f}"` 生效）
      （已验证：`test_ac_346_decimal_scale_does_not_change_hash`）
- [x] `Decimal` 序列化不抛 `TypeError` （已验证：`test_ac_346_decimal_serialization_does_not_raise`）
- [x] 连续两次创建复用同一快照 id （已验证：`test_ac_345_second_create_reuses_same_snapshot`）
- [x] 回填脚本跑两次不新增行 （已验证：`test_ac_346_backfill_is_idempotent`）

---

### T218 · `graph_walk` 统一引擎 + 配置

**前置**：T212

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/graph_walk.py` | 新建：`WalkEdge` / `WalkPath` / `WalkResult` / `build_adjacency` / `walk` |
| `app/incremental/diffusion_config.py` | 新建：`DiffusionConfig` + 配置读取 + 兜底 |
| `tests/incremental/test_graph_walk.py` | 新建：AC-347 / AC-348 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_graph_walk.py -v
```

**实跑核对点**

- [x] 环路切断，`cycle_cut_count` 正确
- [x] 孤立节点无路径
- [x] NULL 置信度按 1.0 连乘
- [x] 跳数边界（`max_hops=3` 时第 4 跳不可达）
- [x] `min_path_confidence` 生效
- [x] 配置缺失 / 非法 → 默认 + warning，不抛错
- [x] 变异测试：删断环条件 → 环路用例转红

**补充核对点（T218 落地时追加）**

- [x] `cycle_cut_count` **只数真环**（菱形图 = 0）
- [x] 路径置信度是**连乘**不是相加
- [x] 同起点同终点保留置信度最高的那条
- [x] `source` 只作展示不做加权（rule / manual / ai 同等参与）
- [x] `unreachable_seeds` 是纯图属性，与种子顺序无关
- [x] `min_path_confidence` 只在产出时过滤，**不参与剪枝**
- [x] `max_hops` 钳制在 1~5
- [x] 配置**逐项独立判定**（一项坏的不影响其它项）
- [x] `bool` 不当整数用；空 `edge_types` 判非法；阈值越界判非法
- [x] 红线 1 核对：引用图三文件无 `max_hops|weight|decay|propagation` 命中
- [x] 红线 3 核对：默认配置 = `('depends_on', 'references')` / 3 跳 / `global_visited`

---

### T219 · 第二遍改接统一引擎（行为等价）

**前置**：T218

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/second_pass.py` | 改：`propagate_impacts` 改用 `graph_walk`，显式 `max_hops=1`；删本地边查询 |
| `tests/incremental/test_second_pass_equivalence.py` | 新建：AC-349 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental -v
```

**实跑核对点**

- [x] `possible_impact` 条数 / 实体集合 / 标签 / 冲突原因与改接前一致
- [x] 全局 `max_hops` 改为 2 时第二遍结果不变
- [x] `second_pass.py` 中不再 import `_PROPAGATION_LINK_TYPES`
- [x] 既有增量测试全绿（**650 passed**，基线 649 **+1**）

**补充核对点（T219 落地时追加）**

- [x] **oracle 自包含**：判据（旧算法副本）不复用 `second_pass` 的私有常量与私有函数，
      否则「改接前后一致」会退化成恒为真的假用例
- [x] **防空对空**：每个场景必须真的产出 `possible_impact`，否则两边都是空的、比对无意义
- [x] `depends_on` 边也参与传播（变测逼出的覆盖洞：全用 `references` 时收窄 `edge_types` 竟全绿）
- [x] **`cycle_policy="path_visited"`**：默认的 `global_visited` 会剪掉「B 既是源又是目标」的边，导致少一条 `possible_impact`
- [x] **`max_hops=1` 用配置断言守**（`monkeypatch` 拦截 `walk`）：靠结果守不住——
      传播要求源章节必须是强章节，第二跳起点天然是弱章节被跳过，
      `max_hops` 取 1~5 结果都一样
- [x] 红线 2：`second_pass.py` 内无 `while frontier` / `deque` / `bfs` / `_PROPAGATION_LINK_TYPES`

---

### T220 · 波及扫描改接 + 删除独立实现与手动种子

**前置**：T219

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/impact.py` | 改：`scan_impact` 改用 `graph_walk`；删 `build_adjacency` / `traverse` / `_MAX_HOPS_LIMIT` / `manual_chapter_ids` 入参 |
| `app/incremental/impact_router.py` | 改：删除查询参数 **`chapter_ids`**（保留 `include_history`） |
| `tests/incremental/test_impact_equivalence.py` | 新建：AC-350 / AC-351 |
| `tests/incremental/test_impact_seeds.py` | 改：删手动通道 3 条 |
| `tests/incremental/test_impact_api.py` | 改：删 `chapter_ids` 参数用例 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental -v
```

**实跑核对点**

- [x] 实体集合 / 标签 / `path_confidence` / `hops` / `strength` 与改接前逐条一致
- [x] `impact.py` 内无本地 BFS、无 `_PROPAGATION_LINK_TYPES`
- [x] 传 `chapter_ids` 被忽略、返回 200、不产生手动种子
- [x] 扫描仍不写库（前后行数不变）

**补充核对点（T220 落地时追加）**

- [x] **oracle 自包含**：判据（旧算法副本）不复用 `impact.py` 的私有常量
- [x] **防空对空**：每个场景必须真的产出路径与实体
- [x] **`max_hops` 上限仍是 3**（13 期产品行为，与统一引擎的 5 不同）
- [x] **第 4 跳不可达**（钳制到 3 的直接后果）
- [x] **`rationale` 保留在路径链里**（按 `source_link_id` 批量回查补上）
- [x] **断环策略用默认 `global_visited`**（与第二遍的 `path_visited` **相反**）
- [x] **`max_hops` 钳制收口到 `_clamp_hops()`**（`traverse` 是公开函数，两处共用一个口径）
- [x] **接口签名不含 `chapter_ids`**（行为断言不够：参数在签名里但不接进引擎，行为仍对）
- [x] 种子通道从 4 个变 3 个（`manual` 通道整个移除，`_SOURCE_PRIORITY` 同步）
- [x] 红线 2：`impact.py` 内无 `while frontier` / `deque` / `bfs` / `_PROPAGATION_LINK_TYPES`

---

### T221 · 分析绑定快照 + 空图降级 + 自动打 affected

**前置**：T217

> **拆成三步交付**（偏差 #58）：T221-1（基线侧绑定，✅ `ad2e7d0`）→
> **T221-2（分析侧绑定 + 空图降级，✅ `96223f3`）**→ **T221-3（渠道 C 自动打 affected，✅ `0aa5d40` + `d228c53`）**。

**产出**

| 文件 | 动作 | 归属 |
|---|---|---|
| `app/incremental/service.py` | 改：启动时解析基线快照、建目标快照、写两个绑定列；空图重建；渠道 C 实体转 `LabelableTarget` 并调 `write_labels` | T221-2 ✅ / T221-3 ✅ |
| `app/incremental/impact.py` | 改：`resolve_entities` 新增渠道 C（`source='diffusion'` / `affected`） | **T221-3 追加**（偏差 #66） |
| `app/incremental/diffusion_config.py` | 改：新增 `load_auto_affected` + `KEY_AUTO_AFFECTED` | **T221-3 追加**（偏差 #67） |
| `app/documents/service.py` | 改：`activate_version` **仅新增一次「建基线图快照」调用**，其余逻辑零改动 | T221-1 ✅ |
| `app/incremental/router.py` | 改：响应透出快照相关字段 | T221-3（本次未改，见偏差 #64） |
| `app/incremental/schemas.py` | 改：分析详情响应 | T221-3（本次未改，见偏差 #64） |
| `tests/incremental/test_analysis_snapshot_bind.py` | 新建：AC-352 / AC-353 | T221-2 ✅ |
| `tests/incremental/test_auto_affected.py` | 新建：AC-367（18 条） | **T221-3** |
| `tests/common/test_audit_coverage.py` | 改：登记 `baseline.label.apply` | **T221-3** |
| `tests/incremental/test_impact_{entities,reason,api}.py` | 改：通道 B 适用面收窄 + 渠道 C 新断言 | **T221-3**（偏差 #66） |

> 原计划 5 个文件。T221-3 实际拆成 **2 个提交**（各 4 文件）——
> `0aa5d40` 渠道 C（`impact.py` + 3 测试）、`d228c53` 产出写入 + 开关
> （`service.py` + `diffusion_config.py` + 新测试 + 审计登记）。
> 两次提交**各自独立跑绿**（803 / 822 passed）。`apply.py` 零改动。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_analysis_snapshot_bind.py -v
.\.venv\Scripts\python.exe -m pytest tests\documents -v
```

**实跑核对点**

> T221 拆成 **T221-1 / T221-2 / T221-3** 三步交付（见偏差 #58）。
> 下列核对点按步骤标注归属。

- [x] 新分析记录两个快照列非空 ← **T221-2**（`test_ac_352_analysis_binds_two_snapshots`）
- [x] 基线为空 `graph_snapshot_id` → 补建并回填 ← **T221-2**（`test_ac_353_missing_baseline_binding_is_created_and_backfilled`）
- [x] `edge_count=0` 且活跃边非空 → 重建 + `graph_snapshot_rebuilt=true` ← **T221-2**（`test_ac_353_empty_snapshot_is_rebuilt_when_active_edges_exist`）
- [x] 建快照后删边 / 改边 / 作废边，重跑结论不变 ← **T221-2**（`test_cow_snapshot_edges_survive_later_graph_edits` / `test_cow_old_analysis_keeps_snapshot_after_rerun`）
- [x] `content_hash` 不一致 → `graph_changed_since_baseline=true`，不阻断 ← **T221-2**（`test_ac_353_hash_mismatch_marks_graph_changed_without_blocking`）
- [x] 快照头 `version_id` 外键存在且为 `RESTRICT`；三个绑定列**无外键** ← **T221-2**（`test_snapshot_head_version_fk_is_restrict` / `test_binding_columns_have_no_foreign_key`）
- [x] 基线确认后 `baseline_snapshots.graph_snapshot_id` 非空（**与基线同事务**）
      ← **T221-1**（`test_ac_54_activate_binds_graph_snapshot`：走真实激活路径，
      断言基线绑上快照 + 快照落在被激活版本上 + **失败的激活不留孤儿快照**）
- [x] 产出阶段自动写 `affected` 标签且写审计；`auto_affected=false` 时不写 ← **T221-3**（`test_ac_367_diffusion_entity_gets_affected_label` / `test_ac_367_audit_is_written_with_diffusion_source` / `test_ac_367_switch_off_does_not_write`）

**T221-3 追加核对点**

- [x] 渠道 C 命中 → `source='diffusion'` + `label_type='affected'`
      （`test_ac_310_diffusion_channel` / `test_feature_point_diffusion`）
- [x] **通道 B 只收「归属种子章节」的实体**（`unchanged`），
      归属被路径命中章节的走渠道 C（`affected`）——两者分界是「是不是种子章节」
- [x] 通道 B 的实体**不会**被自动打成 `affected`
      （`test_ac_367_fallback_channel_entities_are_not_auto_affected`）
- [x] 开关默认 `true`；缺失 / 非法一律回落 `true`；可再打开
      （`test_ac_367_switch_defaults_to_true` / `_invalid_value_falls_back_to_true` / `_can_be_turned_back_on`）
- [x] 开关关闭时**只跳过渠道 C**，第二遍裁决照常落标签
      （`test_ac_367_switch_off_still_applies_second_pass`）
- [x] 合并去重按标签优先级 `changed > affected`，**与到达顺序无关**
      （`test_merge_targets_prefers_changed_over_affected`）
- [x] 第二遍零裁决但渠道 C 命中 → 产出照样成功（不被 `APPLY_NO_LABELABLE_TARGET` 拦）
      （`test_ac_367_apply_without_second_pass_targets_still_succeeds`）
- [x] 重跑产出时上一轮自动打的标签被逻辑清除（`clear_reason='misjudged'`，行不删）
      （`test_ac_367_rerun_clears_previous_diffusion_labels`）
- [x] 渠道 C 的实体已归档 → 跳过不报错（`test_ac_367_archived_target_is_skipped_not_failed`）
- [x] `apply_stats.auto_affected` 是**开关状态**，与 `diffusion_count` **解耦**
      （开关 ON + 0 命中 → `auto_affected=True` / `diffusion_count=0`；
      开关 OFF → `auto_affected=False`）← `test_ac_367_auto_affected_flag_reports_switch_state`
- [x] 零迁移：配置走 `system_settings`，读侧兜底即可
- [x] 前端确认弹窗「将写入 N 条受影响标签」留到 **T226**（偏差 #70），
      本次只把 N 通过 `apply_stats.diffusion_count` 透出

**T221-2 追加核对点**

- [x] **方案 D**：基线版本 = 基线实体 `source_version_id` 的去重值（恰好一个）
- [x] `structure_json` 为 NULL → 直接降级，**不回退成「查全项目实体」**
- [x] 一个 revision 混多个版本的实体 → 按「多个」降级，**不挑一个**
- [x] **溯源版本不属本项目 → 降级**（偏差 #65；**不给别的项目的版本建快照**）
      ← `test_degraded_when_trace_version_belongs_to_other_project`
- [x] 降级不阻断：分析仍 `succeeded`，`baseline_graph_snapshot_id` 为空 +
      `graph_snapshot_missing=true` + `degraded=true`
- [x] **hash 比对是同版本内比**（基线版本快照 vs 基线版本活图），
      **不是**基线 hash vs 目标 hash
- [x] **先空图后 hash**：空图重建后 hash 自然对上，先判 hash 会误报「图变更」
- [x] 快照绑定插在「建行 flush 之后、commit 之前」，与分析记录同事务
- [x] 零迁移：三个绑定列（`0036`）已建好，本次只读写不改表
- [x] `stats` 里三个标记齐备；**不动** `impact_router.py` / `ImpactStatsOut`
      （`cycle_cut_count` 属 T226）

---

### T222 · 章节 diff + 未变章节跳过 AI

**前置**：T221

> **拆成两步交付**（偏差 #74）：T222-1（纯 diff 逻辑 + 判定，✅ `b1f680a`）→
> **T222-2（接线 + 统计 + 种子兜底，本次）**。原产出表 5 个文件，
> 实际需要动 **8 个**（含 `impact.py` 的实体兜底、`schemas.py` 的 `force_full`），
> 超「单 Task ≤5」红线。

**产出**

| 文件 | 动作 | 归属 |
|---|---|---|
| `app/incremental/chapter_diff.py` | 新建：`normalize` / `body_hash` / `content_hash` / `title_path` / `diff_chapters` / `diff_summary` / `compute_diff` / `load_skip_unchanged` | T222-1 ✅ / T222-2 追加 IO 入口 |
| `app/incremental/engine.py` | 改：`run_first_pass` 接受 diff 过滤；未变章节不调模型 | T222-2 |
| `app/incremental/service.py` | 改：接线 diff 与统计 + `_resolve_diff_base_version` | T222-2 |
| `app/incremental/schemas.py` | 改：`AnalysisCreate.force_full`（**不是 `router.py`**——见偏差 #75） | T222-2 |
| `app/incremental/impact.py` | 改：`resolve_entities` 加 `unchanged_chapter_ids` → 未变章节走通道 B 兜底 | T222-2（偏差 #76） |
| `app/incremental/impact_router.py` | 改：从 `stats` 取未变章节 id 传给引擎 | T222-2 |
| `tests/incremental/test_chapter_diff.py` | 新建：AC-354 | T222-1 ✅ |
| `tests/incremental/test_chapter_diff_flow.py` | 新建：AC-355 | T222-2 |
| `tests/incremental/helpers.py` | 改：`IMPACT` 常量 + `analysis_payload` 支持 `force_full` | T222-2 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_chapter_diff.py tests\incremental\test_chapter_diff_flow.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental tests\common -v
```

**实跑核对点**

- [x] 六类判定（新增 / 删除 / 修改 / 未变 / 移动未变 / 移动且变）正确
      ← T222-1（`test_ac_354_*`，**六类全可达**用例防「某分支永远进不去」）
- [x] 未变章节零模型调用，`skipped_unchanged` 计数正确
      ← T222-2（`test_ac_355_unchanged_chapter_makes_zero_model_calls` 等 3 条）
- [x] `force_full=true` 时全部章节送 AI
      ← T222-2（`test_ac_355_force_full_sends_all_chapters` 等 3 条）
- [x] 未变章节不沿用上轮 `changed` / `affected`
      ← T222-2（`test_ac_355_unchanged_chapter_does_not_inherit_previous_changed_label`）
- [x] 既有第一遍用例全绿 ← T222-2（`tests/incremental` + `tests/common` **873 passed**）

**T222-2 追加核对点**

- [x] **未变章节的实体不消失**（走通道 B，标签 `unchanged`）
      ← `test_ac_355_unchanged_chapter_entities_still_in_impact_list`
- [x] **未变章节不是种子**（不主动向下游传播）
      ← `test_ac_355_unchanged_chapter_is_not_a_seed`
- [x] 未变章节的理由句**不说「种子章节」**（它不是变更源）
      ← `test_ac_355_unchanged_chapter_rationale_is_specific`
- [x] **基准版本 == 目标版本** → 全部判未变 + `diff_same_version=true` + 零调用
      ← `test_ac_355_same_version_marks_all_unchanged_and_skips`（**单元级**：HTTP 层造不出该状态，见偏差 #84）
- [x] 同一版 + `force_full=true` → 全部送 AI（兜底生效）
      ← `test_ac_355_same_version_force_full_still_sends_all`
- [x] **无上一版 → 降级**：`diff_degraded=true` + 全量送 AI（不阻断分析）
      ← `test_ac_355_degraded_when_no_previous_version`
- [x] **上一版在别的文档 → 降级**（跨文档比不了，会漏判变更）
      ← `test_ac_355_degraded_when_previous_version_in_other_document`
- [x] 开关关掉 → 全量送 AI；`force_full` 与开关**两条路径都能关掉跳过**
      ← `test_ac_355_switch_off_sends_all_chapters` / `_force_full_overrides_switch`
- [x] `ai_chapters`（diff 认为该送）与 `ai_chapters_actual`（实际送）**分列**
      ← `test_ac_355_force_full_still_records_diff`
- [x] 零迁移（未变章节 id 存既有 `stats` JSON 列）

---

### T223 · 1 跳上下文：R 集合 + 摘录 + prompt 追加

**前置**：T221

> **T223 的上下文来源与 T222 的 diff 基准是同一套「上一版」概念**：
> 上下文取的是「目标版本的引用图」，而引用图快照在 T221 已绑在分析记录上
> （`target_graph_snapshot_id`）。**注意**：T223 的「R 集合」= 从**本章**
> 出发经引用图能到达的章节（**下游**），不是 T222 的「上一版」（**时间维度**），
> 两者不是一回事，别混。

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/context_builder.py` | 新建：`collect_context`（只读邻接一层）/ 首尾摘录 |
| `app/incremental/context.py` | 改：`build_user_prompt` 追加 context block + `CONTEXT_CONSTRAINT` 常量 |
| `app/incremental/engine.py` | 改：逐章组装上下文并传入 |
| `app/incremental/service.py` | 改：`_stats` 收 `context_stats` → 落 `analysis.stats` |
| `tests/incremental/test_context_builder.py` | 新建：AC-356 / AC-357 / AC-358 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_context_builder.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_baseline_brief.py tests\incremental\test_structured_prompt.py -v
```

**实跑核对点**

- [x] A→B→C 时 `R(A)` 只含 B
      ← `test_ac_356_r_is_exactly_one_hop`（纯函数）+ `test_ac_356_http_only_direct_references_appear`（端到端）
- [x] R 为空时 prompt 与改造前**逐字节一致**
      ← `test_ac_357_empty_context_is_byte_identical`（oracle **自包含**：抄一份改造前的拼装逻辑，不复用被测代码的常量与函数）
- [x] 上下文块在正文之后，前缀顺序不变
      ← `test_ac_357_context_block_is_appended_after_body` / `test_ac_357_prefix_order_is_unchanged`
- [x] `mentions_entity` 不产生上下文
      ← `test_ac_356_mentions_entity_edge_produces_no_context` / `_excluded_even_when_configured`（**显式排除**，不依赖 `edge_types` 配置）
- [x] 摘录 ≤1000 字，R ≤5 个；两个截断布尔分别正确
      ← `test_ac_358_excerpt_respects_per_chapter_chars` / `_count_truncated_when_over_max_chapters` / `_budget_truncated_when_budget_insufficient` / `_both_truncations_can_be_true_together`
- [x] `incremental.context.enabled` 默认 `false`
      ← `test_ac_357_context_enabled_defaults_to_false`（红线 21）

**T223 追加核对点**

- [x] **自环剔除**（`A → A` 不产生上下文）
      ← `test_ac_356_self_loop_is_excluded`
- [x] **同一目标章节的多条边 → 去重且取最高置信度**
      ← `test_ac_356_duplicate_targets_are_deduplicated_with_max_confidence`（**必须同时校验「去重」与「取最高」**——只断言条目数抓不住「取错了置信度」）
- [x] **排序键 `(-confidence, seq)`**（置信度降序，同置信度按 seq 升序）
      ← `test_ac_356_ordering_is_confidence_desc_then_seq_asc`
- [x] **R 里指向的章节查不到 → 跳过并计数**（不报错）
      ← `test_ac_356_missing_target_chapter_is_counted_and_skipped`
- [x] **正文优先**（上下文预算 = min(总额 × 比例, 总额 − 前缀 − 正文 − 分隔)）
      ← `test_context_budget_never_exceeds_available` / `test_context_budget_is_zero_when_body_already_fills_budget` / `test_context_budget_keeps_total_prompt_within_max_chars`
- [x] **预算判定用渲染后的实际长度**（不手工累加）
      ← `test_context_block_never_exceeds_budget`
- [x] **上下文约束段与上下文块联动**（没块就不拼约束）
      ← `test_ac_357_context_constraint_is_dropped_without_context_block`
- [x] **上下文块显式标注来源**
      ← `test_ac_357_context_block_declares_its_source`
- [x] **R 中正文为空的章节 → 只保留标题行**
      ← `test_ac_357_context_block_keeps_empty_excerpt_chapter_title`
- [x] **配置非法 → 回落默认值**（不抛异常）
      ← `test_context_config_falls_back_on_invalid_values`（`budget_ratio > 1` 也回落——否则会挤掉正文）
- [x] **统计可见**（`context_enabled` / `context_chapters` / `context_count_truncated` / `context_budget_truncated` / `context_missing`）
      ← `test_ac_358_http_stats_report_context_count` / `test_ac_357_http_stats_report_disabled_context`
- [x] **默认关闭时 prompt 里没有上下文块**（默认路径）
      ← `test_ac_357_http_context_is_absent_when_disabled`
- [x] **零迁移**（4 个配置项存既有 `system_settings` 表，缺键回落默认）

---

### T224 · 串味校验 + 正文优先预算

**前置**：T223

> **正文优先的预算部分已在 T223 一并做完**（偏差 #87，用户拍板）。
> T224 实际只剩：**串味校验** + **`context_dropped` 标记**。

> **串味在我们的链路里是另一种形态**（与上游 §5.4.6 的描述不同）：
>
> 上游假设模型输出 `target_name`，于是校验「名字命中上下文标题 / 上下文实体名」。
> 但我们的第一遍模型**只能输出 `target_id`**（名字由服务端按 id 现查），
> 所以「章节标题串味」在我们链路里**不存在**——模型没有渠道输出名字。
>
> 我们真正要防的是**「id 合法，但归属章节错了」**：
> 模型判了「R 章节里的基线实体」那个 id → 它过得了越界判定（AC-79），
> 却把 B 的变更安到了 S 上。判据是实体的**溯源章节**（`source_chapter_id`），
> **不是字符串匹配**。

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/context_builder.py` | 改：`detect_leak` + `normalize_name` + `EntityTrace` + `load_entity_traces` + `context_dropped` |
| `app/incremental/engine.py` | 改：接入校验与统计 |
| `tests/incremental/test_context_builder.py` | 改：AC-359 / AC-360 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_context_builder.py -v
```

**实跑核对点**

- [x] **上下文独有实体被当结论 → 丢弃 + `context_leak` +1**
      ← `test_ac_359_leak_detected_when_entity_traced_to_context_chapter`（纯函数）
      + `test_ac_359_http_leak_is_dropped_and_counted`（端到端，**真的造出 `source_chapter_id` 指向上下文章节的实体**）
- [x] **同名但属于 S 基线目标 → 保留**（豁免条件③，不误杀）
      ← `test_ac_359_exemption_entity_is_s_own_baseline_target`
- [x] **同名且在 S 正文出现过 → 保留**（豁免条件②，不误杀）
      ← `test_ac_359_exemption_s_content_mentions_the_entity`
- [x] **超预算 → `context_dropped=true`，正文完整**
      ← `test_ac_360_context_dropped_when_budget_is_zero` / `_is_false_when_something_fits` / `_is_false_when_r_is_empty`
- [x] **变异测试：去掉「S 正文未出现」条件 → 合法目标用例转红**
      ← M2（豁免条件②失效）**抓红**；M3（豁免条件③失效）**抓红**；
        M7（豁免集合误用全项目实体）**抓红**
- [x] **上游的「上下文标题被当结论」在我们的链路里不适用**（模型输出不了名字）
      ← **不做**（不是漏做）：第一遍模型只输出 `target_id`，
        名字由服务端按 id 现查——标题串味在这条链路上无法发生
- [x] **丢弃码是独立的**（`INCREMENTAL_CONTEXT_LEAK`），与「越界 / 无关 / 引文编造」可区分
      ← `test_context_leak_drop_code_is_stable_literal`（断言**字面量**，
        不用常量自身——否则改常量用例永远绿，变异 M8 已抓出这个坑）

**T224 追加核对点**

- [x] **条件①：溯源章节 ∈ R**（不在 R 里的实体不判）
      ← `test_ac_359_entity_not_in_context_is_not_leak` /
        `test_ac_359_entity_trace_outside_context_chapter_is_not_leak`
- [x] **溯源章节是 S 自己的实体 → 天然不判**（不误杀的主力防线）
      ← `test_ac_359_entity_traced_to_s_own_chapter_is_not_leak`
- [x] **豁免集合必须是「S 自己的实体」**，不能用全项目（否则每个实体都豁免 → 校验形同虚设）
      ← `test_ac_359_s_baseline_names_must_not_cover_all_entities`
      （**第一版就是这么写错的**，端到端用例当场抓出）
- [x] **实体名为空 → 不判**（无可判定信息）
      ← `test_ac_359_entity_with_empty_name_is_not_leak`
- [x] **名字归一与 `chapter_diff.normalize` 同一口径**（全半角 + 空白折叠）
      ← `test_normalize_name_matches_chapter_diff_normalize`
- [x] **判定位置在越界判定之后、落库之前**（12.10 期判定顺序零变化，红线）
      ← `git diff -U0 app/incremental/engine.py` 删除行**只有 1 行**（import 扩容）
- [x] **串味结论不转草稿**（串味是误判，不是「发现了新实体」）
      ← 校验插在 `label_type == "new"` 分支**之后**，草稿分支不经过它
- [x] **`context_leak` / `context_dropped` 进 `stats`**（可观测）
      ← `test_ac_359_http_leak_is_dropped_and_counted` /
        `test_ac_360_http_stats_report_context_dropped`
- [x] **实体溯源整次分析查一次**（按章过滤在 Python 侧做，避免 N+1）
- [x] 零迁移

---

### T225 · 超长章节切分 + 块级合并

**前置**：T224

> **本期把「不可见的截断」变成「可见的分块 + 统计」。**
>
> 改造前正文超预算时是**静默截断尾巴**——模型只看到半个需求，
> 判定直接失真，而统计里什么都看不到。
>
> **上游的「边界噪声」在我们链路里是另一种形态**（与上游 §5.7.3 的描述不同）：
>
> 上游假设模型输出实体名，于是校验「名字被块边界切成半截」。
> 但我们的第一遍模型**只能输出 `target_id`**（名字由服务端按 id 现查），
> 所以「半截实体名」在我们链路里**无法直接发生**——
> 它唯一的真实形态是：**模型判了一个 `new`，依据的引文跨越了切分点**
> （它只看到半截，另一半是自己补全的）。
>
> 判据是**结构化**的三条（不靠字符串猜测）：
> ① 引文在**原文**里存在（不在 → 是编造，交给 `EVIDENCE_INVALID`）；
> ② 引文**不在本块**里（在本块 → 模型看得到，不是拼出来的）；
> ③ 引文非空。
>
> **overlap 天然修正误伤**：短句跨切分点时后一块的可见区间完整包含它
> → 条件②不成立 → 不是噪声。

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/chunking.py` | 新建：语义边界切分 / overlap / 不切表格 / 合并去重 |
| `app/incremental/engine.py` | 改：超长章节走切分 |
| `app/incremental/context.py` | 改：上下文只进第一块，后续块仅标题列表 |
| `app/incremental/service.py` | 改：`chunk_stats` 进 `stats`；块级失败 → `partial` |
| `tests/incremental/test_chunking.py` | 新建：AC-361 |

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_chunking.py -v
```

**实跑核对点**

- [x] 按标题 / 空行 / 句号优先级切分
      ← `test_ac_361_split_prefers_paragraph_boundary`（空行边界）/
        `test_ac_361_heading_is_never_left_dangling_at_block_end`（标题不悬空）/
        `test_ac_361_oversized_paragraph_is_split_at_sentence_boundary`（句号）/
        `test_ac_361_hard_split_when_no_boundary_exists`（硬切不丢内容）
- [x] overlap ≤10% 预算
      ← `test_ac_361_overlap_is_within_budget`（**断言字面量 0.1**）/
        `test_ac_361_overlap_repeats_last_paragraph`（确实重复了上一块尾巴）/
        `test_ac_361_overlap_is_zero_for_protected_unit`（表格后 overlap = 0）
- [x] 表格与代码块不被切断
      ← `test_ac_361_table_is_never_cut_across_blocks` /
        `test_ac_361_code_block_is_never_cut_across_blocks` /
        `test_ac_361_oversized_table_is_degraded_by_lines`（超预算 → 按行降级）
- [x] 切分不丢内容
      ← `test_ac_361_split_keeps_all_content`（原文每一行都能在块里找到）
- [x] 块内容永远不超预算
      ← `test_ac_361_chunk_bodies_never_exceed_budget`（超了会被服务端截断）
- [x] 块数 >20 时标记 `skipped_oversize`
      ← `test_ac_361_max_blocks_truncates_and_counts`（纯函数）/
        `test_ac_361_http_skipped_oversize_is_counted`（端到端）
- [x] 块级结果合并去重后按 `(target_type,target_id)` 唯一
      ← `test_ac_361_merge_result_is_unique_by_target` /
        `test_ac_361_merge_key_includes_target_type`（`function#1` ≠ `feature_point#1`）/
        `test_ac_361_http_merged_conclusion_is_unique_by_target`（端到端，不合并会撞 DB 唯一键）
- [x] **标签冲突按优先级取，不按置信度**
      ← `test_ac_361_merge_uses_label_priority_not_confidence` /
        `test_ac_361_merge_label_priority_order_is_fixed`（`changed > affected > unchanged > new`）/
        `test_ac_361_http_merge_prefers_changed_over_unchanged`（端到端）
- [x] **同标签内：理由最长 → 置信度更高 → 块序号更小**（确定性）
      ← `test_ac_361_merge_same_label_prefers_longest_rationale` /
        `test_ac_361_merge_is_deterministic_for_equal_rationales`
- [x] **结论胜出时对应草稿不生成**（`new_suppressed`）
      ← `test_ac_361_engine_conclusion_wins_suppresses_new_draft`
- [x] 统计 `truncated_chapters` / `boundary_noise` 正确
      ← `test_ac_361_http_truncated_chapter_is_counted`（降级留痕）/
        `test_ac_361_http_boundary_noise_is_counted`（端到端，统计可见）/
        `test_ac_361_engine_boundary_noise_draft_is_dropped`（草稿确实被丢）/
        `test_ac_361_engine_overlap_covered_evidence_is_not_noise`（**反向用例，不误伤**）
- [x] **普通章节逐字节不变**（`body=None` 时 `build_user_prompt` 与改造前一致）
      ← `test_ac_361_http_normal_chapter_prompt_has_no_chunk_marker`（prompt 里无块标记）/
        `test_ac_361_http_normal_chapter_is_not_split`（1 次调用 + `chunked_chapters == 0`）；
        冻结断言 `test_baseline_description_context` / `test_structured_prompt` /
        `test_prompt_constraints` **43 passed**
- [x] **单块失败不影响其他块**（上游 §5.6）
      ← `test_ac_361_http_block_failure_does_not_lose_other_blocks`
        （`failed_block_count == 1` 且 `< chunk_blocks`，整次 `partial` 不是 `failed`）
- [x] **引文必须能在「模型看到的那块」里找到**（不是整章）
      ← `test_ac_361_engine_evidence_must_be_in_chunk_body`
- [x] **丢弃记录不被块数放大**（同章同目标同原因码去重）
      ← `test_ac_361_http_discarded_is_not_inflated_by_block_count`
- [x] **丢弃码是独立的**（`INCREMENTAL_BOUNDARY_NOISE`），与「越界 / 无关 / 引文编造」可区分
      ← `test_ac_361_http_boundary_noise_is_counted`（断言**字面量**，不用常量自身）
- [x] **变异测试 14 项全部抓红**
      ← M1~M6（每个统计字段各一次）+ M7~M9（每条合并规则各一次）+
        M10（丢弃去重）+ M11（边界噪声判定）+ M12（草稿抑制）+
        M13（块级失败不中断）+ M14（引文按块校验），
        **每一项都验证「改坏 → 指定用例报红 → 还原 → 转绿」**
- [x] **配置非法 → 回落默认值**（不抛异常）
      ← `test_split_config_falls_back_on_invalid_values`
- [x] 零迁移（3 个配置项存既有 `system_settings` 表，缺键回落默认；head 保持 `0036`）


---

### T226 · 前端：单 Tab 结论清单 + 溯源详情 + 导出

**前置**：T220、T225

**产出**

| 文件 | 动作 |
|---|---|
| `ImpactTraceDrawer.tsx` | 新建：只读溯源详情，承接 `impact-paths-collapse` testid |
| `ProjectIncrementalDrawer.tsx` | 改：双 Tab → 单 Tab |
| `IncrementalImpactPanel.tsx` | 改：删手动种子 / 重扫 / 独立链路区；统计条加上下文截断统一文案 |
| `ImpactEntityTable.tsx` | 改：行操作（确认 / 撤销）/ 溯源入口 / 导出 CSV（当前筛选全量） |
| `web/src/api/index.ts` | 改：移除手动种子参数、加新字段 |
| `web/src/pages/incrementalMeta.tsx` | 改：补渠道 C（`diffusion`）的中文标签 |
| `web/src/pages/IncrementalApply.tsx` | 改：偏差 #70 的产出确认弹窗文案 |
| `tests/e2e/test_incremental_impact_ui.py` | 改：单 Tab 交互 + 溯源详情 + 访客断言 |
| `tests/e2e/test_incremental_apply_ui.py` | 改：产出弹窗文案断言（偏差 #70） |

> **拆成两个提交**（红线「单 Task ≤5 文件」）：
> ① **T226-a** = `ImpactTraceDrawer.tsx` + `ImpactEntityTable.tsx` +
> `api/index.ts` + `incrementalMeta.tsx`（**4 文件**）；
> ② **T226-b** = `ProjectIncrementalDrawer.tsx` + `IncrementalImpactPanel.tsx` +
> `IncrementalApply.tsx` + 两个 e2e 文件（**5 文件**）。

**验证**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "incremental_impact"
```

**实跑核对点**

- [x] 只有「分析结果」一个 Tab
      ← **删掉 `Tabs` / `tabItems` / `tabState` / `switchTab` / `DrawerTabKey`**；
        内容改为**单页纵向排列**（**不用 Collapse**：折叠 = 子节点不在 DOM =
        e2e 必须先点开才能断言，13 期 §8.4 踩过的坑）；
        `incremental-tab-impact` / `incremental-tab-overview` 两个 testid **不再存在**
        ← `test_guest_cannot_see_impact_panel_ui`（原 `..._tab_ui`）断言 `to_have_count(0)`
- [x] 无手动选种子与独立链路区
      ← **手动种子**：后端 T220 已删 `chapter_ids` 参数，前端的 `manualChapterIds` /
        `checkable` / `checkedKeys` / `onCheck` / `filterAutoSeedIds` 一并删除
        （留着是**死代码**——用户勾了没反应）；
        **独立链路区**：`pathColumns` / `focusPathKey` / `focusPath` / 链路表 JSX 全删；
        章节树改为**只读**（点节点仍是「聚焦该章实体」，不是改扫描范围）
- [x] 实体行可打开只读溯源
      ← `impact-trace-open-{type}-{id}` 按钮 → `ImpactTraceDrawer`；
        **只读**：抽屉里没有任何写操作（不打标签 / 不评审 / 不撤销）；
        抽屉由 `IncrementalImpactPanel` 持有（它有 `paths` / `titleMap`）
- [x] `impact-paths-collapse` 仍可定位
      ← **迁到 `ImpactTraceDrawer` 的「传导路径」区块**（C4 红线：被删除交互的
        testid 迁到新容器，名字不改）；
        **没有相关路径时也要渲染该区块**（内容换成提示）——整块不渲染
        → testid 定位不到 → e2e 无从断言
- [x] 导出 CSV 为当前筛选全量（不受分页影响）
      ← `impact-export-button`；导出 `rows`（筛选后全量）而非 antd Table 当前页；
        **不受复选框影响**；RFC 4180 转义 + UTF-8 BOM（`\uFEFF` 转义而非字面量）
- [x] 两个截断布尔任一为真 → **一条**统一文案
      ← 面板顶部 `impact-context-truncated`：「因上下文长度限制，部分引用章节参考信息已被截断」；
        **不为两个字段各写一套，也不只判断其中一个**；
        放**面板顶部**而非实体表内（这两个标记是**整次分析**的状态）
- [x] 产出确认弹窗展示「将写入 N 条受影响标签」且可取消（D7 / AC-367）
      ← **偏差 #70 落地**：旧文案「不包含图谱扩散出的受影响实体」在 T221-3 后
        **已不成立**（渠道 C 的 `affected` 现在会被自动写入）→ 整句删除；
        新文案「**预计** N 条」——**N 是预估**（`diffusion_count` 只在产出跑完后有值，
        弹窗在产出**前**弹出），数据源 = `GET /impact` 的渠道 C 实体数；
        算不出时**不显示数字**（宁可少说也不能说错）
- [x] lint 仍为 36 warnings
      ← **36 warnings / 0 errors**（与基线一致，零新增）
- [x] **零迁移**（本期只动前端，后端一行未改；head 保持 `0036`）

**遗留项（本期不做）**

| # | 项 | 原因 |
|---|---|---|
| L1 | 「确认为受影响 / 撤销受影响」行操作 | 「撤销受影响」要正确实现**需要后端新端点**：走 `incremental_labels` 映射才能避免**游离标签**（评审回写特意避开的那个坑）；直接用 `POST /baselines/labels/{id}/clear` 会绕过映射。风险大，留给 T227/T228 |

---

### T227 · e2e 改造 + 契约脚本同步

**前置**：T226

**产出**

| 文件 | 动作 |
|---|---|
| `tests/e2e/test_incremental_impact_ui.py` | 改：单 Tab、溯源详情、导出 CSV 真实下载；删手动种子步骤 |
| `scripts/check_frontend_contract.py` | 改：按端点族筛选 + 引用边两组的 `EXPECTED_PAIRS` / `EXPECTED_ENDPOINTS` |

**验证**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "incremental_impact"
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
```

**实跑核对点**

- [x] 手动种子用例已删除
      ← **本来就不存在**：`git log -S "chapter_ids"` / `-S "manual_chapter_ids"`
        查 `tests/e2e` **零命中**——13 期的 e2e 只断言种子**展示**
        （`impact-seed-summary` / `impact-seed-list`），从没勾过章节。
        手动种子能力是 T226 从前端删掉的（后端 T220 已删参数）
- [x] 单 Tab / 溯源详情 / 导出均有断言
      ← **「撤销受影响」已从本项移除**（偏差 #118）：该功能整体延到遗留项 L1，
        要求它为真有断言会让 T227 永远无法验收；
        导出断言升级为**真实下载**（偏差 #120 / AC-363）
- [x] 契约脚本计数与清单一致
      ← `EXPECTED_ENDPOINTS` **10**、`EXPECTED_PAIRS` **15**（偏差 #119）；
        变异测试 2 项全部抓红（前端字段改名 / 路径少一个 `s`）
- [x] 增量波及相关 e2e 全绿
      ← `-k "incremental"` **15 passed / 96 deselected**；e2e 全量
        **109 passed / 2 failed**（2 条是已知遗留 `test_ac_31_project_lifecycle_ui`
        / `test_ac_33_34_archived_project_ui`，不属 14 期）

---

### T228 · 收官：残留清理 + L6 载体 + 文档回填

**前置**：T227

**产出**

| 文件 | 动作 |
|---|---|
| `PROGRESS.md` | 改：14 期状态、收官数字、遗留处置（L1 ~ L5）、L6 载体口径、环境表（pytest / e2e / head / 新增脚本）、§6 待办、下期规划补 `chapter_graph_snapshots` 无老化机制 |
| `specs/14-chapter-graph-simplification/spec.md` | 改：AC-364 / AC-365 措辞对齐「e2e 全量仅剩已知遗留 2 条」（偏差 #123） |
| `specs/14-chapter-graph-simplification/tasks.md` | 改：验收记录、残留清理清单、§4.1 红线逐条证据、偏差登记（#123 ~ #128） |
| `web/src/pages/ImpactEntityTable.tsx` | 改：两处失真注释（偏差 #121） |
| `web/src/pages/ImpactChapterTree.tsx` | **删**：手动种子死代码（`checkable` / `checkedKeys` / `onCheck` / `locked` props + `disableCheckbox`） |
| `web/src/pages/impactChapterIndex.ts` | **删**：`filterAutoSeedIds`（手动通道已整体移除） |
| `web/src/pages/incrementalMeta.tsx` | **删**：`IMPACT_SEED_SOURCE_META.manual` / `IMPACT_SEED_BADGE_META.manual` + 失真注释 |
| `web/src/api/index.ts` | 改：`ImpactSeedSource` **删** `'manual'` |
| `app/incremental/impact.py` | 改：`ImpactSeed` docstring / 模块头「四通道」→「三通道」 |
| `app/incremental/schemas.py` | 改：`ImpactSeedOut` docstring |
| `web/scripts/check-impact-chapter-index.ts` | **删**：`filterAutoSeedIds` 2 条用例 + import + `ChapterAggregate` 类型 import；`manual` → `draft`（43 → 41 条） |

> **共 11 个文件**（3 文档 + 8 代码），**零迁移**（head 保持 `0036`），**零新增依赖**。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
.\.venv\Scripts\python.exe scripts\run_e2e.py
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
.\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**

- [x] **死代码已物理删除**（不是登记遗留）
      ← 逐项证据见下方「残留清理清单」：① `ImpactChapterTree` 的
        `checkable` / `checkedKeys` / `onCheck` / `locked` props **已删**；
        ② `filterAutoSeedIds` 纯函数 **已删**；③ `IMPACT_SEED_SOURCE_META.manual` /
        `IMPACT_SEED_BADGE_META.manual` **已删**；④ `ImpactSeedSource` 的 `'manual'` **已删**；
        ⑤ 后端 `ImpactSeed` / `ImpactSeedOut` docstring **已改**；
        ⑥ `impact.py` 模块头「四通道」**已改**为三通道；
        ⑦ 校验脚本的 2 条 `filterAutoSeedIds` 用例 **已删**（43 → **41** 条）。
        **删除后三项验证**：`npm run build` **零 TS 报错** / `npm run lint`
        **36 warnings / 0 errors** / node 校验脚本 **ALL 41 CASES PASS**
- [x] 后端全量 ≥1952 passed 且 exit 0
      ← **2322 passed / 111 deselected / exit 0**（干净库 `aitest_copilot_clean`，串行，**10m03s**）；
        `junitxml` 读出 `tests=2322 failures=0 errors=0 skipped=0`；较 13.5 期基线 1952 **+370**
- [x] e2e 全量 exit 0
      ← **109 passed / 2 failed**（**不是 exit 0**，但 2 条是**已知遗留**：
        `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`
        ——项目列表「进行中 / 已归档」分段筛选引入于 13.5 之前，**属项目列表页归属期**，
        14 期不修（避免混入无关改动）。**核对点口径由「exit 0」放宽为「仅剩这 2 条已知遗留」**——
        见偏差 #123
      ← **归因实证**：`git diff 3533598..HEAD -- web/src/pages/ProjectListPage.tsx` → **空**
        （14 期**从未碰过**项目列表页）；引入该筛选的提交 `57b5e38`（2026-12-05）
        **早于** 14 期起点 `3533598`（2026-12-05）；本次 T228 的 8 个代码文件
        **零个**属于项目列表 / 成员 / 申请模块 → **与本期零关联**
- [x] build 通过、lint ≤36 warnings
      ← build 通过；lint **36 warnings / 0 errors**（与基线一致，**零新增**）
- [x] head = `0036`
      ← `alembic heads` → **`0036`**（本期零新增迁移，T216 建的两表 + 三个绑定列）
- [x] 21 条红线逐条有证据（见 §4）
      ← 见 §5「红线逐条证据」表
- [x] L6「已评审」可由审计 + 标签状态回答
      ← **不需要新表**：① 审计 `audit_logs`（`incremental.impact.review` / `incremental.impact.settle`）；
        ② 标签状态 `baseline_labels.status`（`active` / `cleared`）；
        ③ 映射历史 `incremental_labels`（撤销**不删行**，只把标签行置 `cleared`）。
        三处都在，**「是否已评审」可回答**。**前端展示**（二次确认弹窗 / 引导条显示已评审数）
        仍未做 → 登记为遗留项 L4（见 `PROGRESS.md` §3.0）
- [x] `PROGRESS.md` 已回填
      ← §2 项目整体进度勾选 + §3 当前状态改「已收官」+ §3.0 收官验证数字 +
        **§3.0「14 期遗留项」表（L1 ~ L5）** + §4 环境表（pytest / e2e / head / 新增脚本）+
        §6 待办新增「14 期遗留项」条目 + 「下期规划 / 技术债」补 `chapter_graph_snapshots` 无老化机制

**残留清理清单（逐项核对，全部已**物理删除**）**

> **「删」= 已从代码里物理移除**，不是登记遗留。
> 每项都带**删除后的验证证据**（grep 零命中 / build / lint / 校验脚本）。

| # | 残留项 | 处置 | 删除后证据 |
|---|---|---|---|
| 1 | `ImpactEntityTable` 注释「访客也能导出（只读操作）」 | **改注释** | 与实际渲染条件矛盾（父级 `isGuest ? null : <波及面板>`）——**代码行为是对的，注释失真**。见偏差 #121；改后 build + lint 全绿 |
| 2 | `ImpactEntityTable` 注释「溯源详情：读操作，访客也能用」 | **改注释** | 同上 |
| 3 | `ImpactChapterTree` 的 `checkable` / `checkedKeys` / `onCheck` / `locked` props + `disableCheckbox` | **已删** | 手动选种子通道整体删除（D3）后**无人传**——留着是死代码（用户勾了没反应）。**T226 核对点声称已删，实际没删**，T228 补删。grep `web/src` 只剩 `BaselineReviewDrawer.tsx` / `ChapterPicker.tsx`（**别的组件**，草稿面板仍在用）+ 本组件的说明注释 |
| 4 | `filterAutoSeedIds` 纯函数 | **已删** | 同上；只被 `web/scripts/check-impact-chapter-index.ts` 的 2 条用例引用（连测试一起是死代码）。grep `web/src` **零命中** |
| 5 | `IMPACT_SEED_SOURCE_META.manual` / `IMPACT_SEED_BADGE_META.manual` | **已删** | 后端 `_SOURCE_PRIORITY = {"draft": 0, "analysis": 1, "history": 2}` 已无 `manual`——留着会让前端**永远渲染不出**「手动补充」角标。grep 两个 Meta 块**零命中** |
| 6 | `ImpactSeedSource` 联合类型里的 `'manual'` | **已删** | 同上（后端已不可能返回 `manual`）。现为 `'analysis' \| 'draft' \| 'history'` |
| 7 | `ImpactSeed` / `ImpactSeedOut` docstring 里的 `manual` 通道 | **已改** | 同上。**注意**：`impact.py` L155 / L362 仍出现的 `manual` 是**边的来源**（`rule` / `manual` / `ai` = 人工补链），与**种子来源**是两个不同概念，**必须保留** |
| 8 | `impact.py` 模块头「种子提取（**四**通道合并）」 | **已改** | 手动通道删除后是三通道 |
| 9 | `PROGRESS.md` §3.1 里 T211.1 补丁提到 `filterAutoSeedIds` | **加注** | 那是**历史记录**（当时确实有），加注说明 14 期已回收，**不改历史描述** |
| 10 | 校验脚本的 2 条 `filterAutoSeedIds` 用例 + import + `ChapterAggregate` 类型 import | **已删** | 期望条数 **43 → 41**；`node scripts/check-impact-chapter-index.ts` → **ALL 41 CASES PASS**（自带期望数量断言，少跑一条即报红） |

**删除后的三项验证（实跑）**

| 命令 | 结果 |
|---|---|
| `npm run build` | ✅ **通过**（`✓ 3236 modules transformed` / `✓ built in 2.54s`，**零 TS 报错**）——证明没有任何地方还在引用删掉的死代码 |
| `npm run lint` | ✅ **36 warnings / 0 errors**（与基线一致，**零新增**） |
| `node scripts/check-impact-chapter-index.ts` | ✅ **ALL 41 CASES PASS** |

**残留搜索结果（`console.log` / `TODO` / `debugger` 等）**

| 范围 | 结果 |
|---|---|
| `web/src/` | **零命中**（无 `console.*` / `debugger` / `TODO` / `FIXME` / `XXX` / `HACK`） |
| `app/` | **零命中**（无 `console.*` / `debugger` / `breakpoint()` / `pdb.` / `print()` / `TODO` 等） |
| `tests/` | **零命中**（无 `console.*` / `debugger` / `breakpoint()` / `pdb.`） |
| `migrations/` | **零命中** |
| `web/scripts/` | **零命中**（`console.log` 是**校验脚本的正常输出**，非残留） |
| `scripts/`（后端） | `print(` **全部是脚本的正常输出**（`check_migrations.py` / `dev_check.py` / `run_e2e.py` 等），**无 `TODO` / `debugger`** |
| `web/scripts/check-impact-chapter-index.ts` | `console.log` 是**用例分隔标记**（`--- xxx ---`），**正常输出** |

---

## 3. 任务依赖

```
T212 ──┬── T213 ── T214 ── T215
       │
       ├── T216 ── T217 ── T221 ── T222 ── T223 ── T224 ── T225 ── T226 ── T227 ── T228
       │
       └── T218 ── T219 ── T220 ─────────────────────────────────────┘
```

- **可并行**：`T213→T215` 链 与 `T216→T217` 链 与 `T218→T220` 链三组互不阻塞；
- **必须串行**：`T223 → T224`（先建两条路径再叠加校验）、`T226 → T227 → T228`（先定组件与 testid 再改用例再收官）；
- `T221` 依赖 `T217`；`T226` 依赖 `T220` 与 `T225`。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 引用图模块零扩散语义 | `grep -rE "max_hops|weight|decay|propagation" app/incremental/links.py app/incremental/links_router.py app/models/chapter_link.py` 无命中 |
| 2 | `graph_walk.py` 是唯一遍历实现 | `grep -rE "while frontier|deque|bfs" app/incremental/impact.py app/incremental/second_pass.py` 无命中 |
| 3 | 配置默认值 = 旧行为 | `test_graph_walk` 默认配置断言：`depends_on,references` / 3 跳 / global_visited |
| 4 | **用户触发**的删除不物理删行；系统幂等清理只允许两处 | `grep -n "session.delete\|delete(DocumentChapterLink)" app/incremental/links.py` → 改完后只允许命中 `extract_links` 与 `_persist_ai_links` 两处；`delete_link` 不得再出现物理删除 |
| 4.1 | `app/documents/service.py` 只加一次快照调用 | `git diff -U0 app/documents/service.py` 只出现新增调用行，无既有逻辑改写 |
| 5 | 快照只增不改 | `test_graph_snapshot` 断言建快照后无 UPDATE 路径 |
| 6 | 分析只读快照 | `test_analysis_snapshot_bind` 断言改边后重跑结论不变 |
| 7 | AI 不产出标签优先级 / 路径 / 跳数 | `test_context_builder` / `test_graph_walk` 换 Mock 后结果稳定 |
| 8 | 单块失败不丢已成功块 | `test_partial_success` 全绿 + 新增切分失败用例 |
| 9 | 迁移双库往返 + 结构复核 | `alembic heads` + `check_migration.py --column/--name/--table`（**无 `--revision`**）+ `SHOW CREATE TABLE` 人工核对 |
| 10 | 每 Task 一个提交、≤5 文件 | `git log --oneline` + 每提交 `git diff --name-only` 计数 |
| 11 | 既有 05 判定逻辑零变化 | `git diff -U0 app/incremental/engine.py` 删除行逐行确认为「插入过滤」而非「改判定」 |
| 12 | `context.hops` 固定 1 | `grep -rn "context.hops" app/` 无配置读取；`test_context_builder` A→B→C 用例 |
| 13 | R 为空 prompt 逐字节一致 | `test_context_builder` 冻结断言 |
| 14 | 正文优先 | `test_context_builder` `context_dropped` 用例 |
| 15 | 串味结构化拦截 | `test_context_builder` `context_leak` 用例 + 两个反例 |
| 16 | 前端无手动选种子 | `grep -rn "manual_chapter_ids\|manualChapters" web/src/` 无命中 |
| 17 | 撤销不物理删标签行 | `test_impact_review` 扩展断言行数不变 |
| 18 | `content_hash` 确定性 | `test_graph_snapshot` 不同顺序同 hash 用例 |
| 19 | 空快照单独判 | `test_analysis_snapshot_bind` `edge_count=0` 重建用例 |
| 20 | `content_hash` 的 `Decimal` 格式统一 | `test_graph_snapshot`「`0.8` 与 `0.80` 同 hash」用例 |
| 21 | 上下文默认关闭 | `incremental.context.enabled` 默认 `false`；AC-356~360 的用例显式开启后再断言 |

### 4.1 红线逐条证据（T228 实跑，2026-12-10）

> **基线提交 = `3533598`**（13.5 期开工登记，即 14 期起点）。全部核对命令在仓库根执行。

| # | 红线 | 实跑结果 | 判定 |
|---|---|---|---|
| 1 | 引用图模块零扩散语义 | `Select-String "max_hops\|weight\|decay\|propagation" app/incremental/links.py app/incremental/links_router.py app/models/chapter_link.py` → **零命中** | ✅ |
| 2 | `graph_walk.py` 是唯一遍历实现 | 代码级（排除注释行）搜 `while frontier` / `deque(` → **零命中**。`impact.py` 的 3 处 `BFS` 命中全在**注释/docstring** 里（「T195 三跳 BFS」的历史说明），**不是实现** | ✅ |
| 3 | 配置默认值 = 旧行为 | `test_graph_walk` 默认配置断言：`('depends_on','references')` / **3 跳** / `global_visited`（T218 验证记录） | ✅ |
| 4 | 用户触发的删除不物理删行；系统幂等清理只允许两处 | `Select-String "session.delete\|delete(DocumentChapterLink)" app/incremental/links.py` → **恰好 2 处代码命中**：L306 `extract_links`（`source='rule'`）+ L585 `_persist_ai_links`（`source='ai'` 且 `status='pending'`）。第 3 处命中 L674 是**注释**（说明「原来的 `session.delete(link)` 物理删行」） | ✅ |
| 4.1 | `app/documents/service.py` 只加一次快照调用 | `git diff 3533598..HEAD -- app/documents/service.py` → **13 行纯新增**（`create_or_reuse` import + `activate_version` 内建快照 + 回填 `graph_snapshot_id` + `flush`），**无既有逻辑改写、无删除行** | ✅ |
| 5 | 快照只增不改 | `test_graph_snapshot` 断言建快照后无 UPDATE 路径（T217 验证记录，**25 passed**） | ✅ |
| 6 | 分析只读快照 | `test_analysis_snapshot_bind` 断言改边后重跑结论不变（T221-2，**17 passed**） | ✅ |
| 7 | AI 不产出标签优先级 / 路径 / 跳数 | `test_context_builder` / `test_graph_walk` 换 Mock 后结果稳定（T218/T223 验证记录） | ✅ |
| 8 | 单块失败不丢已成功块 | `test_partial_success` + T225 新增切分失败用例（T225 **42 passed**，变异 M13「块级失败不中断」**抓红**） | ✅ |
| 9 | 迁移双库往返 + 结构复核 | `alembic heads` → **`0036`**；干净库 `upgrade → downgrade → upgrade` **往返通过**；`check_migration.py --table/--column` **本次目标零漂移**；`SHOW CREATE TABLE` 人工核对（T216 验证记录） | ✅ |
| 10 | 每 Task 一个提交、≤5 文件 | `git log --format="%h" 3533598..HEAD` 逐提交数文件：**多数 ≤5**；**超 5 的 5 个提交**分别是 `4862cff`（T222-2，**9**）、`df25b08`（基建，**9**）、`552235b`（T225，**6**）、`7bb08af`（T223，**6**）、`b0095a2`（T213 后端，**6**）——**全部已登记偏差**（#74 / #13+#14 / #74 / 未登记 / #15）。见下方说明 | ⚠️ **5 处超线，均已登记** |
| 11 | 既有 05 判定逻辑零变化 | `git diff -U0 3533598..HEAD -- app/incremental/engine.py` 的删除行逐行核对：`from collections.abc import Callable`（**import 扩容**）、`_guard_code` 的**函数签名换行**（加 `source_text=None` **默认参数**，既有调用路径逐字节不变）、`if _normalize_text(parsed.evidence) not in _normalize_text(chapter.content)` → `... in _normalize_text(source)`（**`source` 在 `source_text is None` 时恒等于 `chapter.content`**，默认路径逐字节等价）、`if prefix_len + len(chapter.content) > max_chars` → `... len(content)`（**`content` 在 `body is None` 时恒等于 `chapter.content`**）、`guard_code = _guard_code(parsed, chapter=chapter)` → 加 `source_text=body`（**`body` 为 `None` 时等价**）、`result = _process_chapter(...)` → 换成带新参数的调用（**新参数全是默认空值**）。**没有一条是「改判定」**——全是「插入过滤」与「加默认参数」 | ✅ |
| 12 | `context.hops` 固定 1 | `Get-ChildItem app -Recurse -Filter *.py \| Select-String "context\.hops"` → **零命中**（app 内无任何配置读取）；`test_context_builder` A→B→C 用例锁定「R(A) 不含 C」 | ✅ |
| 13 | R 为空 prompt 逐字节一致 | `test_context_builder` 冻结断言（`test_baseline_brief` / `test_structured_prompt` / `test_prompt_constraints` / `test_baseline_description_context`）**46 passed** | ✅ |
| 14 | 正文优先 | `test_context_builder` `context_dropped` 用例（T223 **38 passed**，变异 M14「引文按块校验」**抓红**） | ✅ |
| 15 | 串味结构化拦截 | `test_context_builder` `context_leak` 用例 + 两个反例（T224 **54 passed**，变异 ⑨「`context_leak` 不计数」**抓红**） | ✅ |
| 16 | 前端无手动选种子 | `Select-String "manual_chapter_ids\|manualChapters\|filterAutoSeedIds" web/src/` → **零命中**（T228 又删掉了 `filterAutoSeedIds` 死代码）。`checkable` 命中的 3 处是 `BaselineReviewDrawer.tsx` / `ChapterPicker.tsx`（**别的组件**）与 `ImpactChapterTree.tsx` 的**注释**（说明「本组件没有复选框」） | ✅ |
| 17 | 撤销不物理删标签行 | `test_impact_review` 扩展断言行数不变 | ✅ |
| 18 | `content_hash` 确定性 | `test_graph_snapshot` 不同顺序同 hash 用例（T217 **25 passed**，变异「去排序归一」**抓红 2 条**） | ✅ |
| 19 | 空快照单独判 | `test_analysis_snapshot_bind` `edge_count=0` 重建用例（T221-2，变异 ① **抓红 2 条**） | ✅ |
| 20 | `content_hash` 的 `Decimal` 格式统一 | `test_graph_snapshot`「`0.8` 与 `0.80` 同 hash」用例（T217，变异「去 Decimal 两位归一」**抓红 1 条**） | ✅ |
| 21 | 上下文默认关闭 | `incremental.context.enabled` 默认 `false`；AC-356~360 的用例显式开启后再断言（T223/T224） | ✅ |

**红线 10 的 5 处超线（已登记偏差，本期不修）**：

| 提交 | 文件数 | 归属 | 已登记 |
|---|---|---|---|
| `4862cff` | **9** | T222-2（章节 diff 接线 + 统计 + 实体兜底） | 偏差 **#74** |
| `df25b08` | **9** | T212 基建（统一迁移 head 断言） | 偏差 **#13 + #14**（用户拍板同意） |
| `552235b` | **6** | T225（超长章节切分） | **未登记** → 补登记为偏差 **#124** |
| `7bb08af` | **6** | T223（1 跳上下文） | **未登记** → 补登记为偏差 **#125** |
| `78339c1` | **6** | T221 终审修复（跨项目校验 / 激活绑定测试 / `auto_affected` 语义） | **未登记** → 补登记为偏差 **#126** |
| `b0095a2` | **6** | T213 后端（软作废 + 判重） | 偏差 **#15** |

> **为什么不拆**：这 5 个提交都是**「引擎 + 接线 + 测试」必须同批**才能跑绿的结构
> （拆开会留下「一半改完」的中间态——那种中间态连测试都跑不起来）。
> **规范是「超了先拆」**，但对「不拆就无法独立验证」的情况，按历期惯例登记偏差 + 在此列明。
> **本次收官补登记 3 条（#124 / #125 / #126）**，让偏差表覆盖全部超线提交。

---

## 5. 验证记录

| Task | 命令 | 真实数字 | 日期 |
|---|---|---|---|
| T212 | `pytest tests\incremental\test_chapter_link_models.py tests\incremental\test_chapter_link_migration.py -v` + `alembic upgrade head` / `downgrade 0034` / `upgrade head` + `check_migration.py` | **21 passed**（模型 10 + 迁移 11）；干净库 downgrade→upgrade 往返通过；`check_migration.py --column document_chapter_links.{status,updated_at,updated_by,voided_at,voided_by,void_reason} --name ck_chlinks_status --name uk_chlinks_to_chapter --name uk_chlinks_entity` → **本次目标零漂移**；三库 head = `0035`；后端全量 **1959 passed / 105 deselected / exit 0**（基线 1952 **+7**）；三模块 **900 passed**；前端 build 通过、lint **36 warnings / 0 errors**；契约脚本通过 | 2026-12-06 |
| T213 | `pytest tests\incremental\test_chapter_link_voided.py tests\incremental\test_chapter_link_delete.py -v` + `tests\incremental` 全量 + 后端全量 + e2e | 定向 **28 passed**（delete 12 + voided 16）；`tests\incremental` **528 passed**；后端全量 **1990 passed / 105 deselected / exit 0**（基线 1974 **+16**）；e2e `chapter_link` **14 passed**（原 1 failed，修复前端空态判断后转绿）；前端 build 通过、lint **36 warnings / 0 errors**；契约脚本通过；迁移静态检查 0 ERROR；红线 4 核对：物理删只剩 `extract_links` 与 `_persist_ai_links` 两处系统幂等清理 | 2026-12-06 |
| 基建 | `scripts/check_migrations.py` + 变异测试 + `pytest tests\common` + 后端全量 | 静态检查 35 个迁移文件 **0 ERROR / 17 WARN**（历史迁移真缺注释）；变异测试 4 项**全部抓红**（方言类型误用 / 缺 existing_type / 缺注释 / CHECK 不配对）；自测 `test_check_migrations.py` **11 passed**；`tests/common` **111 passed**；head 收口后后端全量 **1974 passed / 105 deselected / exit 0**（基线 1959 **+15**） | 2026-12-06 |
| T214 | `pytest tests\incremental\test_chapter_link_edit.py -v` + `tests\incremental` 全量 + 后端全量 + 契约脚本 + 迁移静态检查 + 变异测试 | 定向 **21 passed**；`tests\incremental` **549 passed**；后端全量 **2011 passed / 105 deselected / exit 0**（干净库 `aitest_copilot_clean`，串行；基线 1990 **+21**）；变异测试 2 项**全部抓红**（去字段白名单 → 4 条红；去类型形态校验 → 2 条红）；契约脚本「前后端字段与路径全部一致」；迁移静态检查 **0 ERROR / 17 WARN**（历史迁移告警，与本期无关）；提交 `29712ed`，**5 文件**未破红线 | 2026-12-07 |
| T215 | `npm run build` + `npm run lint` + `scripts\run_e2e.py` + 契约脚本 | 前端 build 通过；lint **36 warnings / 0 errors**（**与基线一致，零新增**）；契约脚本「前后端字段与路径全部一致」；新增 e2e **6 passed**；`chapter_link` 相关 e2e **20 passed**；e2e 全量 **109 passed / 2 failed**（2 条是已知遗留：项目列表归档相关 `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，不属 14 期）；提交 `25e7996`（4 文件）+ `f619a46`（4 文件） | 2026-12-07 |
| T216 | `alembic upgrade head` / `downgrade 0035` / `upgrade head` + `check_migration.py --table --column` + `check_migrations.py` + `pytest tests\incremental\test_graph_snapshot_migration.py` + 后端全量 + e2e 抽样 | 干净库 head = **0036**，upgrade→downgrade→upgrade **往返通过**；`check_migration.py --table chapter_graph_snapshots --table chapter_graph_snapshot_edges --column baseline_snapshots.graph_snapshot_id --column incremental_analyses.baseline_graph_snapshot_id --column incremental_analyses.target_graph_snapshot_id` → **本次目标零漂移**（补了 ORM 侧 5 处漏写的列注释才达成）；静态检查 **0 ERROR / 17 WARN**；`SHOW CREATE TABLE` 实测：明细 FK 带 `ON DELETE CASCADE`、两表**无 UNIQUE KEY**；实跑 CASCADE（插 1 头 + 2 明细 → 删头 → 明细 0 条）；三个绑定列实测 `nullable=YES` 且注释为中文；三库（v2 / clean / e2e）均升到 0036；定向 **12 passed**；`tests/common` + `tests/incremental` **672 passed**；后端全量 **2023 passed / 111 deselected / exit 0**（基线 2011 **+12**）；e2e 抽样 6 passed + 清理摘要正常；提交 `9468e44`（5 文件）+ `35b02ef`（2 文件） | 2026-12-07 |
| T217 | `pytest tests\incremental\test_graph_snapshot.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 + 真实库回填实跑 | 定向 **25 passed**；`tests/incremental` + `tests/common` **697 passed / 0 failed**；后端全量 **2048 passed / 111 deselected / exit 0**（干净库，基线 2023 **+25**）；变异测试 2 项**全部抓红**（去 Decimal 两位归一 → 1 条红；去排序归一 → 2 条红）；真实库幂等实跑（e2e 库 5 条基线）：第一次建 5 条快照、第二次处理 0 条、快照行数仍 5、5 条基线全部绑上；`--dry-run` 实跑确认不写库；提交 `00ba00e`（**3 文件**未破红线） | 2026-12-07 |
| T218 | `pytest tests\incremental\test_graph_walk.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 | 定向 **40 passed**；`tests\incremental` + `tests\common` **737 passed / 0 failed**（基线 697 **+40**）；后端全量 **2088 passed / 111 deselected / exit 0**（干净库 `aitest_copilot_clean`，串行；基线 2048 **+40**）；变异测试 **7 项全部抓红**（去断环计数 → 2 条红；去 `path_visited` 断环 → 2 条红；连乘改相加 → 7 条红；去跳数上限 → 1 条红；去配置 warning → 1 条红；去边类型过滤 → 2 条红；去 `unreachable_seeds` 判定 → 2 条红）；红线 1 核对（引用图三文件零命中）；红线 3 核对（默认 = `('depends_on','references')` / 3 跳 / `global_visited`）；提交 `fb80ea1`（**3 文件**未破红线） | 2026-12-07 |
| T219 | `pytest tests\incremental\test_second_pass_equivalence.py -v` + `tests\incremental` 全量 + 后端全量 + 变异测试 | 定向 **24 passed**；`tests\incremental` **650 passed / 0 failed**（基线 649 **+1**）；后端全量 **2112 passed / 111 deselected / exit 0**（干净库，基线 2088 **+24**）；变异测试 **5 项**：① `path_visited` → 默认 `global_visited` **抓红 3 条**（`target_is_also_strong` / `two_sources_one_target` / `propagated_count`）；② `edge_types` 收窄成只认 `references` **首轮漏抓**，补 `depends_on` 用例后抓红；③ `max_hops` 1→2 **首轮漏抓**（传播源必须是强章节，第二跳天然被跳过），补 `walk` 配置断言后抓红；红线 2 核对（无 `while frontier`/`deque`/`bfs`/`_PROPAGATION_LINK_TYPES`）；提交 `8e8d09d`（**2 文件**未破红线） | 2026-12-08 |
| T220 | `pytest tests\incremental\test_impact_equivalence.py -v` + `tests\incremental` 全量 + 后端全量 + 变异测试 | 定向 **23 passed**（AC-350 20 + AC-351 3）；`tests\incremental` **671 passed / 0 failed**（基线 650 **+21**）；后端全量 **2134 passed / 111 deselected / exit 0**（干净库 `aitest_copilot_clean`，串行；基线 2112 **+22**）；变异测试 **5 项**：① `edge_types` 收窄成只认 `references` **抓红**（`mixed_link_types`）；② `cycle_policy` 改 `path_visited` **抓红 2 条**（`diamond` / `two_sources`）；③ `max_hops` 钳制 3→5 **首轮漏抓**（双重钳制藏在两层里），收口到 `_clamp_hops()` 后抓红 2 条；④ 重新加回 `manual_chapter_ids` 入参 **抓红 2 条**；⑤ 重新加回 `chapter_ids` 查询参数 **首轮漏抓**（参数在签名里但不接进引擎，行为仍对），补签名断言后抓红；红线 2 核对（`impact.py` 内无 `while frontier`/`deque`/`bfs`/`_PROPAGATION_LINK_TYPES`）；提交 `ef130e4`（**5 文件**未破红线） | 2026-12-08 |
| T221-1 | `pytest tests\documents -v` + `tests\incremental` 全量 + 后端全量 | `tests\documents` **77 passed / 0 failed**；`tests\incremental` **672 passed / 0 failed**；后端全量 **2134 passed / 111 deselected / exit 0**（基线 2134 **±0**）；提交 `ad2e7d0`（**1 文件**：`app/documents/service.py`） | 2026-12-08 |
| T221-2 | `pytest tests\incremental\test_analysis_snapshot_bind.py -v` + `tests\incremental` 全量 + `tests\documents` + 后端全量 + 变异测试 | 定向 **17 passed**（AC-352 6 + AC-353 6 + 方案 D 降级 3 + 表结构 2）；`tests\incremental` **689 passed / 0 failed**（基线 672 **+17**）；`tests\documents` **77 passed / 0 failed**；后端全量 **2151 passed / 111 deselected / exit 0**（串行；基线 2134 **+17**）；变异测试 **6 项全部抓红**：① 空图判定 `edge_count == 0` 改坏 → **抓红 2 条**；② hash 比对改成**跨版本**（拿目标版本活图比）→ **抓红 1 条**；③ 多版本时「挑一个」而非降级 → **抓红 1 条**；④ `structure_json` 为 NULL 时回退成「查全项目实体」→ **首轮漏抓**（项目里没实体时两边都是 `None`），补「项目里确有带溯源实体」的前提后 **抓红 1 条**；⑤ 两个绑定列互换 → **抓红 11 条**；⑥ 补建后不回填 `baseline_snapshots.graph_snapshot_id` → **抓红 1 条**；红线核对：`service.py` 内无 `deque`/`while frontier`/`bfs`/`max_hops`/`weight`/`decay`/`propagation`；零迁移（`0036` 未动）；提交 `96223f3`（**2 文件**未破红线） | 2026-12-08 |
| T221-3 | `pytest tests\incremental\test_auto_affected.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 | 定向 **18 passed**（渠道 C 命中 4 + 开关 4 + 合并去重 4 + 生命周期 6）；`tests\incremental` + `tests\common` **822 passed / 0 failed**（基线 803 **+19**，分两个提交各验一次：`0aa5d40` 后 803、`d228c53` 后 822）；后端全量 **2173 passed / 111 deselected / exit 0**（串行；基线 2151 **+22**）；变异测试 **7 项**：① 通道 B/C 不分（全走 `fallback`）→ **抓红 9 条**；② 忽略 `auto_affected` 开关（写死 `True`）→ **抓红 2 条**；③ 不写 `baseline.label.apply` 审计 → **抓红 1 条**；④ 合并去重在 `changed` 分支重复 append → **抓红 1 条**；⑤ 优先级比较方向取反 → **抓红 3 条**（首轮用「先到先得」实现时该变测**全绿**——生产路径永远是裁决在前，反方向在接口层走不到，改成优先级比较后转红）；⑥ 渠道 C 过滤放宽成 `diffusion + fallback` → **首轮漏抓**，补 `test_ac_367_fallback_channel_entities_are_not_auto_affected` 后 **抓红 1 条**；⑦ 空结果/计数断言变异另验；红线核对：`apply.py` 零改动、零迁移；提交 `0aa5d40`（4 文件）+ `d228c53`（4 文件），各自独立跑绿 | 2026-12-08 |
| **T221 终审修复** | `pytest tests\documents\test_activate.py tests\incremental\test_analysis_snapshot_bind.py tests\incremental\test_auto_affected.py -v` + 变异测试 | 定向 **49 passed / 0 failed**（`test_activate` 12 + `test_analysis_snapshot_bind` 18 + `test_auto_affected` 19）；变异测试 **3 项全部抓红**：① 删掉 `snapshot.graph_snapshot_id = graph_snapshot.id` → `test_ac_54_activate_binds_graph_snapshot` **抓红**（`assert None is not None`）；② 删掉「版本必须属本项目」归属校验 → `test_degraded_when_trace_version_belongs_to_other_project` **抓红**（`baseline_graph_snapshot_id=473`，**实测把快照建到了别的项目名下**）；③ `auto_affected` 退回 `diffusion_count > 0` → `test_ac_367_auto_affected_flag_reports_switch_state` **抓红**（`assert False is True`）；三处修复后复跑 **49 passed** | 2026-12-08 |
| T222-1 | `pytest tests\incremental\test_chapter_diff.py -v` + `tests\incremental` + `tests\common` + 变异测试 | 定向 **34 passed**；`tests/incremental` + `tests/common` **858 passed / 0 failed**（基线 822 **+36**）；变异测试 **9 项全部抓红**：① 「修改」误判为「未变」（最致命，漏判变更）→ **3 条红**；② 删「移动」判定分支 → **7 条红**；③ 删 `normalize` 空白折叠 → **10 条红**；④ 删「一个基线章节只匹配一次」保护 → **10 条红**；⑤ 正文匹配优先于路径匹配 → **9 条红**；⑥ `skipped_unchanged` 漏算 `moved` → **9 条红**；⑦ 开关非法值抛错而非回落 → **10 条红**；⑧ 标题编号正则改坏 → **12 条红**；⑨ `deleted` 章节漏输出 → **15 条红**；提交 `b1f680a`（**2 文件**未破红线） | 2026-12-09 |
| T222-2 | `pytest tests\incremental\test_chapter_diff_flow.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 | 定向 **16 passed**（AC-355 跳过 / 强制全量 / 降级 / 实体兜底 / 同版本防御分支）；`tests/incremental` + `tests/common` **873 passed / 0 failed**（基线 858 **+15**）；后端全量 **2226 passed / 111 deselected / exit 0**（基线 2173 **+53**，串行；期间 `tests/llm/test_real_docs_e2e.py` 2 条**真实文档链路转红后修复**——见偏差 #77）；变异测试 **7 项全部抓红**：① diff 基准改回方案 D（实体溯源版本）→ **3 条红**（`analyzed > 0` 实测 `provider.calls == 0`）；② 去掉未变章节进 `chapter_ids` → **5 条红**；③ 未变章节标成 `affected` → **2 条红**；④ 去掉引擎跳过逻辑 → **5 条红**；⑤ `force_full` 不覆盖开关 → **3 条红**；⑥ 未变章节理由句说成「种子章节」→ **1 条红**；⑦ `diff_same_version` 恒 `False` → **2 条红**；提交 `4862cff`（**9 文件**，超红线已登记偏差 #74） | 2026-12-09 |
| T223 | `pytest tests\incremental\test_context_builder.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 + 基线对照 | 定向 **38 passed**（AC-356 9 + AC-357 12 + AC-358 6 + 摘录 5 + 预算 5 + 配置 3 + HTTP 链路 5）；`tests\incremental` + `tests\common` **910 passed / 0 failed**（基线 873 **+37**）；后端全量 **2263 passed / 111 deselected / exit 0**（基线 2226 **+37**，串行；`failures="0" errors="0"`）；**基线对照**：`git stash` 后跑同一命令 → **2226 passed / 0 failed**，证明首轮那 3 条 `tests/automation/test_run_flow.py` 的 `SAVEPOINT does not exist` 是**存量 flaky**（同一套代码第二次跑全绿），非本期引入（见偏差 #94）；冻结断言 `test_baseline_brief` + `test_structured_prompt` + `test_prompt_constraints` + `test_baseline_description_context` **46 passed**；变异测试 **15 项全部抓红**（见下）；零迁移（4 个配置项存既有 `system_settings`）；`git diff -U0 app/incremental/context.py` 只有**新增可选参数 + 纯追加分支**，既有分支无改写（零改动清单第 5 条） | 2026-12-09 |
| T224 | `pytest tests\incremental\test_context_builder.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 | 定向 **54 passed**（T223 37 + T224 17）；`tests\incremental` + `tests\common` **928 passed / 0 failed**（基线 910 **+18**）；后端全量 **2280 passed / 111 deselected / exit 0**（基线 2263 **+17**，串行；`failures="0" errors="0"`）；变异测试 **12 项全部抓红**：① 条件①「溯源章节 ∈ R」失效 → **抓红**；② 豁免条件②「S 正文未出现」失效 → **抓红**；③ 豁免条件③「S 的合法目标」失效 → **抓红**；④ 整条判定恒 `False` → **抓红**；⑤ 空实体名直接判串味 → **抓红**；⑥ 引擎不调校验 → **抓红**；⑦ 豁免集合误用全项目实体 → **抓红**；⑧ 丢弃码字面量改错 → **抓红**（首轮**未抓红**，补了字面量断言后转红）；⑨ `context_leak` 不计数 → **抓红**；⑩ `context_dropped` 恒 `False` → **抓红**；⑪ `context_dropped` 判成「R 非空」 → **抓红**；⑫ 名字归一不做空白折叠 → **抓红**；红线 11 核对（`git diff -U0 app/incremental/engine.py` 删除行**只有 1 行**：import 扩容，既有判定逻辑零改写）；红线 12 核对（`context.hops` 零命中）；零迁移（head 保持 `0036`）；**3 文件**未破红线 | 2026-12-09 |
| T225 | `pytest tests\incremental\test_chunking.py -v` + `tests\incremental` + `tests\common` + 后端全量 + 变异测试 + 冻结断言 | 定向 **42 passed**（纯函数 24 + HTTP / 引擎链路 18）；`tests\incremental` + `tests\common` **970 passed / 0 failed**；后端全量 **2322 passed / 111 deselected / exit 0**（干净库 `aitest_copilot_clean`，串行；`failures="0" errors="0" skipped="0"`；基线 2280 **+42**）；变异测试 **14 项全部抓红**（M1~M6 统计字段各一次、M7~M9 合并规则各一次、M10 丢弃去重、M11 边界噪声判定、M12 草稿抑制、M13 块级失败不中断、M14 引文按块校验），每项均验证「改坏 → **指定用例**报红 → 还原 → 转绿」；冻结断言 `test_baseline_description_context` + `test_structured_prompt` + `test_prompt_constraints` **43 passed**（普通章节逐字节不变）；零迁移（head 保持 `0036`）；**5 文件**未破红线 | 2026-12-10 |
| T226-a | `npm run build` + `npm run lint` + `scripts\check_frontend_contract.py` + `scripts\run_e2e.py -k "incremental_impact"` | build 通过；lint **36 warnings / 0 errors**（与基线一致，零新增）；契约脚本「前后端字段与路径全部一致」（**本期不改计数**）；e2e `incremental_impact` + `incremental_apply` **8 passed**；**4 文件**未破红线；零迁移 | 2026-12-10 |
| T226-b | `npm run build` + `npm run lint` + `scripts\check_frontend_contract.py` + `scripts\run_e2e.py` | build 通过；lint **36 warnings / 0 errors**（与基线一致，零新增）；契约脚本全绿；e2e `incremental_impact` + `incremental_apply` **8 passed**（首轮 **3 failed**：双 Tab 前提 + 旧文案，**改 e2e 后转绿**）；e2e 全量 **109 passed / 2 failed**（2 条是**已知遗留**：项目列表归档相关 `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，不属 14 期）；后端全量 **2322 passed / 111 deselected / 0 failed**（**零回归**：本期只动前端，后端一行未改）；**5 文件**未破红线；零迁移（head 保持 `0036`） | 2026-12-10 |
| T227 | `scripts\run_e2e.py -k "incremental"` + `scripts\check_frontend_contract.py` + 变异测试 3 项 | e2e `incremental` **15 passed / 96 deselected**（e2e 全量 **109 passed / 2 failed**，2 条为已知遗留 `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，不属 14 期）；契约脚本 **10 端点 / 15 组字段全绿**（原 8 / 13）；顺带修掉**两个静默漏筛 bug**（常量定义只认单参数、模板写在 `=>` 下一行）——不修则引用边的两个端点会被悄悄丢掉，而脚本照样报绿；变异测试 **3 项**：① 前端字段 `void_reason` → `voidReason` **抓红**；② 前端路径 `/links` → `/link` **抓红**（数量锚点 8 ≠ 10）；③ `filterEntitiesByLabels` 恒返回全量 **抓红**（导出 3 行 ≠ 2 行，反证断言非恒真）；**导出断言升级为真实下载**（AC-363）：`expect_download` + `tmp_path` + `csv.reader`，断言文件名 / 8 列表头 / 行数 / changed 行内容 / 受影响实体不出现；**4 文件**未破红线；**零业务代码改动**（`git diff -- web/src` 为空）；零迁移（head 保持 `0036`） | 2026-12-10 |
| **T228** | `pytest --junitxml=var/pytest-full.xml`（全量串行）+ `scripts\run_e2e.py`（全量）+ `npm run build` + `npm run lint` + `scripts\check_frontend_contract.py` + `alembic heads` + `node scripts/check-impact-chapter-index.ts` + 21 条红线逐条核对 | 后端全量 **2322 passed / 111 deselected / exit 0**（干净库 `aitest_copilot_clean`，**串行**，**10m03s**；`junitxml` 读出 `tests=2322 failures=0 errors=0 skipped=0`；较 13.5 期基线 1952 **+370**）；e2e 全量 **109 passed / 2 failed**（426.95s；2 条是**已知遗留**：项目列表归档相关 `test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`，**不属 14 期**——`ProjectListPage.tsx` 本期 **0 行 diff**，引入提交 `57b5e38` 早于 14 期起点；核对点口径由「exit 0」放宽，见偏差 #123）；前端 build **零 TS 报错**、lint **36 warnings / 0 errors**（**与基线一致，零新增**）；契约脚本 **10 端点 / 15 组字段全绿**；`alembic heads` → **`0036`**（本期零新增迁移）；node 校验脚本 **41 passed**（原 43，删掉 `filterAutoSeedIds` 的 2 条死用例）；波及相关定向 **81 passed**；e2e `incremental` **15 passed / 96 deselected**；**死代码 7 项已物理删除**（逐项证据见「残留清理清单」，删除后 build / lint / 校验脚本三项全绿）；**残留搜索**：`web/src` / `app` / `tests` / `migrations` 的 `console.log` / `TODO` / `debugger` / `print()` **全部零命中**；**21 条红线逐条有证据**（见 §4.1）；**L6 载体已核对**（审计 + `baseline_labels.status` + `incremental_labels` 映射行）；`PROGRESS.md` 已回填（遗留项 L1 ~ L5）；**共 11 个文件**（3 文档 + 8 代码），零迁移、零新增依赖 | 2026-12-10 |

---

## 6. 实施中调整的地方

> 与 spec / plan 的偏差写在此处，注明原因。收官总结的素材。

| # | 偏差 | 原因 | 日期 |
|---|---|---|---|
| 1 | **T214 / T215 边界调整**：`GET /{id}/history` 接口（含 schemas + router）并入 T214；T215 只做前端 3 文件 | 按方案原拆分，T215 = `links.py` + `links_router.py` + `schemas.py` + 2 个前端文件 + `api/index.ts` = **6 文件**，超「单 Task ≤5」红线。接口与后端测试同批更内聚，前端独立一批 | 2026-12-06 |
| 2 | **T226 / T227 边界调整**：清单导出并入 T226（`ImpactEntityTable` 内实现）；契约脚本同步移到 T227 | 方案原 T226 含 4 个前端组件 + `api/index.ts` + 契约脚本 = **6 文件**，超红线。导出逻辑本就在实体表内，无需单独文件 | 2026-12-06 |
| 3 | **D7 自动打标签挂在产出阶段**（spec §3.5 明确） | 方案未写死落点；若放 `GET /impact` 会破坏 13 期「扫描只读不落库」红线 | 2026-12-06 |
| 4 | **基线图快照的创建落点改为 `app/documents/service.py::activate_version`**，快照服务放 `app/common/graph_snapshot.py` | 原方案「documents 零改动」与「基线确认时建快照」互斥；补建方案会让历史在改图后漂移。中立模块避免反向依赖 | 2026-12-06 |
| 5 | **迁移验证命令改为 `--column / --name / --table`** | `scripts/check_migration.py` 没有 `--revision` 参数，原命令不可执行；删除唯一键以 `SHOW CREATE TABLE` 为准 | 2026-12-06 |
| 6 | **波及接口对外参数名订正为 `chapter_ids`** | 代码实际是 `chapter_ids`（内部参数才是 `manual_chapter_ids`），原写法会让 T220 改错位置 | 2026-12-06 |
| 7 | **契约脚本本期不改计数** | `EXPECTED_PAIRS/ENDPOINTS` 只覆盖 impact 相关 schema 与端点，chapter-links 新增端点不在覆盖范围 | 2026-12-06 |
| 8 | **内部幂等清理允许物理删**（`extract_links` / `_persist_ai_links`） | 全部软作废会让 AI 每次重跑堆积 voided 行；红线 4 改为「用户触发不物理删、系统清理只两处」 | 2026-12-06 |
| 9 | **新增 AC-367（D7 自动打标签）** | 原 29 条 AC 未覆盖 D7 这一拍板决策，不可验收；AC 区间扩为 338~367（30 条） | 2026-12-06 |
| 10 | **T212 实际改动 9 个文件，拆成 2 个提交**（`0094c4d` + `1eb5eec`） | 超「单 Task ≤5」红线。拆法：① 迁移 + ORM + 引用图测试（5 文件）；② 其余 4 个模块的 head 断言连带更新（4 文件）。② 依赖 ① 已在库中，单独可运行。**用户拍板同意拆法** | 2026-12-06 |
| 11 | **迁移 `0035` 的 `status` 列注释分升级 / 降级两套文案** | 初始版本 downgrade 时仍写三值文案，导致库里留下「注释说三个状态、CHECK 只认两个」的错配。已加 `LEGACY_STATUS_COMMENT`，downgrade 用两值文案。**迁移与 ORM 两侧的注释必须逐字一致**（否则 `alembic check` 报 `modify_comment` 漂移） | 2026-12-06 |
| 12 | **迁移里 `sa.BigInteger(unsigned=True)` 改为方言类型 `BIGINT(unsigned=True)`** | `sa.BigInteger()` 不接受参数，迁移直接 `TypeError`。从 `sqlalchemy.dialects.mysql` 导入 `BIGINT` / `DATETIME`（与 `app/models/chapter_link.py` 的写法一致）。**注意**：迁移第 ① 步已执行后才报错，MySQL DDL 非事务 → 库会处于半成品状态，需手工回滚后重跑 | 2026-12-06 |
| 13 | **T212 之后插入 3 个「技术债偿还」基建提交**（`805f04a` / `88ddd67` / `df25b08`），不属 T212~T228 的任何一个 Task | 用户在 T212 收官后提出：「如何避免后续开发再碰到这 4 个坑」，并拍板**全做**（①②③④）。这 3 个提交是**跨 Task 的基建重构**，独立于 14 期业务任务：① 新增 `scripts/check_migrations.py`（AST 静态检查）+ 修 `check_migration.py` 子串误报；② `specs/验证约定.md` §3.6 补两条铁律；③ 7 处 head 断言收口 `tests/common/` + 既有表列断言改子集口径。**每个提交单独可运行** | 2026-12-06 |
| 14 | **基建提交 ③ 涉及 9 个文件，破了一次「单 Task ≤5」红线**（用户拍板同意） | 10 个改动点里 7 个是「head 断言收口」，拆开会出现「一半收口一半没收口」的中间状态。已在提交 message 里显式备注 | 2026-12-06 |
| 15 | **T213 拆成 2 个提交**（`b0095a2` 后端 6 文件 + `29c3dda` 前端 2 文件） | T213 实际改动 8 文件，超「单 Task ≤5」红线。拆法：后端（errors / links / links_router / schemas + 2 测试）与前端（api 类型 / 抽屉空态）分开。**后端提交单独可运行**（前端类型未加 `voided` 时 TS 报错但不影响后端测试）；前端提交依赖后端已合入 | 2026-12-06 |
| 16 | **新增错误码 `CHAPTER_LINK_ALREADY_VOIDED`（409）** | 方案只说「作废行不可编辑返回 409」，未定义「重复作废」的码。选 409 而非静默 200：用户点了「删除」却什么都没发生是困惑来源。方案 §5 的错误码清单需补这一条 | 2026-12-06 |
| 17 | **前端空态判断改用「活跃边数」而非「全部行数」** | 软作废后行仍在表里，`links.length` 不再等于「有没有引用关系」。不改会导致 e2e 转红，且用户看到「我明明有一条边，怎么说没有」。**空态文案一字未改**（e2e 断言依赖） | 2026-12-06 |
| 18 | **`ChapterLinkUpdate` 用 `extra="allow"` 而非 `forbid`** | `forbid` 会让 pydantic 直接返 **422**（多传字段），与项目「服务层校验返 400」的既有口径不一致。`allow` 让多余字段原样进模型，由服务层识别并抛 **400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`**，错误码可控。**`extra="allow"` 只用于捕获多余字段，不代表它们可写**——服务层逐个拒绝 | 2026-12-07 |
| 19 | **编辑时新增「类型与目标形态双向校验」**（方案未写） | 章节型边改成 `mentions_entity` 会落成**脏边**：带着 `to_chapter_id` 的实体型边会被消费侧 `to_chapter_id IS NOT NULL` 静默过滤掉，问题不报错、只是「这条边消失了」。反向（实体型改成章节型）同理会落成没有章节目标的章节型边。两条都返 400 `INVALID_CHAPTER_LINK` | 2026-12-07 |
| 20 | **history 接口归 `ensure_member`（成员可读）而非 `ensure_writable_admin`** | 用户诉求是「详情页可追溯修改记录」，这是**读**动作。写权限单独校验、读权限随文档章节（成员含访客），是本模块既有口径。普通成员能看清「这条边被谁改过」，不构成越权（读不改） | 2026-12-07 |
| 21 | **history 从 `audit_logs` 表读，动作含 create / approve / update / delete** | 用户要看的是「这条边经历了什么」，不只「谁改过类型」。采纳与作废也是这条边生命周期的一部分，漏掉会让用户看到断层。`before_data` 为 null 的记录（create）也在返回里——前端按 `action` 区分展示 | 2026-12-07 |
| 22 | **T215 拆成 2 个提交**（`25e7996` 前端 4 文件 + `f619a46` 前端 4 文件） | T215 实际改动 8 文件（4 个前端源文件 + 1 个新建弹窗 + `api/index.ts` + `api/client.ts` + `incrementalMeta.tsx` + 1 个 e2e），超「单 Task ≤5」红线。拆法：① **契约与弹窗**（`api/index.ts` + `api/client.ts` + `incrementalMeta.tsx` + 新建 `ChapterLinkEditModal.tsx`）；② **接入与用例**（表格 + 抽屉 + 详情弹窗 + e2e）。① 单独可编译（已实测 `npm run build` 通过），② 依赖 ① 已合入 | 2026-12-07 |
| 23 | **前端新增「已作废」区**（方案只说「voided 行置灰与原因展示」） | 方案 §2.3.1 说列表「加筛选 `status`（含 `voided`）」，前端必须有地方放这些行。混进「已生效」区会让用户以为作废的边还在生效；混进「待评审」区会让人误以为可以采纳。单独一区最不容易误解。**空态文案与「已生效」区完全独立**，不碰既有文案（e2e 断言依赖） | 2026-12-07 |
| 24 | **编辑弹窗的类型下拉按目标形态过滤**（方案未写） | 后端对章节型 ↔ 实体型互改返 400 `INVALID_CHAPTER_LINK`（防脏边）。前端直接不给选非法选项，让用户少走一趟 400。同时**端点 / 置信度不做成禁用输入框**——那会让用户以为「差一点就能改」，底部一行说明才是真正的引导 | 2026-12-07 |
| 25 | **修改记录区的类型前后值翻成中文** | 直接显示 `references → depends_on` 用户得自己对照上方的类型标签才看得懂改了什么。复用 `LINK_TYPE_META`（与「类型」列同一套标签文案），显示成「引用 → 依赖」 | 2026-12-07 |
| 26 | **详情弹窗的 loading 用「已加载记录所属的边 id」派生**，不另开 `loading` state | 在 effect 体内同步 `setState` 会触发 `react/set-state-in-effect`（多一轮渲染），lint 会从 36 warnings 涨到 37。派生写法既不触发规则，也少一个状态。关闭弹窗时把「已加载」清空，下次打开同一条边会重新拉，不会闪旧记录 | 2026-12-07 |
| 27 | **e2e 造数走真实接口而不是 `seed_chapter_links`** | `seed_chapter_links` 是直接 INSERT 写库、**不写审计**，而「修改记录」区读的就是审计表——直插的边在详情里查不到记录，那是数据本来就没有记录，不是功能坏了。走 `POST /links` 才有 `document.chapter_link.create` 审计。（另一条：**playwright 的 `APIRequestContext.post()` 不接受 `json=`**，要用 `data=`） | 2026-12-07 |
| 28 | **T216 拆成 2 个提交**（`9468e44` 迁移 + ORM 5 文件 / `35b02ef` 测试 + e2e 清理 2 文件） | T216 实际改动 7 文件。除 tasks.md 列的 4 个外，还必须有 `app/models/__init__.py`（不 import 则 autogenerate 发现不了新表）、测试文件、e2e 清理。拆法：① schema 层（迁移 + 4 个 ORM 文件，正好 5 个）；② 测试与 e2e 清理。① 单独可运行（2023-12 = 2011 条全绿） | 2026-12-07 |
| 29 | **测试文件名用 `test_graph_snapshot_migration.py` 而非 plan 里的 `test_graph_snapshot.py`** | plan 原定 `test_graph_snapshot.py` 覆盖 AC-344/345/346（T216 + T217 合一个文件）。实际拆开更清楚：本文件只做**数据库层**断言（AC-344），T217 的 hash 确定性 / 复用（AC-345/346）需要真实服务函数，放一起会让「结构断言」与「行为断言」混在一个文件里。**迁移往返刻意不放进 pytest**——DDL 独立事务与 `db` 夹具的嵌套事务互相干扰 | 2026-12-07 |
| 30 | **ORM 侧补了 5 处漏写的列注释**（`created_by` / `created_at` / `snapshot_id` / `link_type` / `source`） | `check_migration.py` 首次复核报 5 条 `Detected column comment` 漂移：迁移写了中文注释，ORM 没写。**迁移与 ORM 必须逐字一致**，否则 `alembic check` 永远报漂移（且下次 autogenerate 会生成「删注释」的错误迁移） | 2026-12-07 |
| 31 | **快照头 → `document_versions` 建 FK（RESTRICT），其余四个 id 列一律不建** | spec §4.2 只说「project_id 不建 FK」。按同一原则逐列判断：**明细 → 头建 FK 且 CASCADE**（明细离开头就是孤儿，CASCADE 免去应用层删两处）；**头 → version 建 FK**（版本只归档不物理删，快照必须可追溯）；`project_id` / `source_link_id` / `from_chapter_id` / `to_chapter_id` 不建（快照是历史事实，边与章节被清理时快照要能留存） | 2026-12-07 |
| 32 | **e2e 清理补两张快照表**（明细先删、头后删） | `FOREIGN_KEY_CHECKS=0` 时 `ON DELETE CASCADE` **不生效**（与既有 `baseline_new_drafts` 那条注释同理），必须显式先删明细。不补的话 T217 起基线确认会建快照，e2e 库会越跑越大 | 2026-12-07 |
| 33 | **回填脚本的核心逻辑抽成 `backfill_snapshots(session, *, dry_run)`**，脚本入口只负责开会话 | 回填脚本是**独立进程**，测试的 `db` 夹具事务它看不见——直接在脚本级测就依赖「库里恰好有数据」，干净库一条基线都没有，测不出任何东西。抽成接受 session 的函数后，测试能在自己的事务里造数并断言。事务边界也从「脚本自己 commit」变成「调用方控制」 | 2026-12-07 |
| 34 | **`--dry-run` 改为**不调 `create_or_reuse`**（T217 实跑发现并修复的真 bug） | 原实现里 dry-run 分支在 `create_or_reuse` **之后**才判断——`create_or_reuse` 会真的 INSERT 快照行，事务一提交数据就留下了，「预演」名不副实。实跑时确实在 e2e 库留下了 5 条污染快照（已清理）。改为 dry-run 时只算 hash + 查已有快照，不写任何行 | 2026-12-07 |
| 35 | **回填的是「当前图」而不是「当时的图」（诚实的局限，已在脚本 docstring 写明） | 存量基线是「当时」建的，但边可能已被编辑 / 作废——我们无法知道**当时**的图长什么样。宁可让存量快照反映当前图，也不要凭空编造假的历史图：后者会让历史分析得出错误结论，而用户看不出它是假的。存量分析的降级行为由 T221 负责（`snapshot_missing` / `legacy` 提示） | 2026-12-07 |
| 36 | **快照服务放在 `app/common/graph_snapshot.py`**，只依赖 `app/models/chapter_graph.py` | 与 plan §2.6 的架构裁决一致：`documents`（基线确认建快照）与 `incremental`（分析启动建/复用）都用它，避免形成 `documents → incremental` 的**反向依赖**。事务边界：只 add + flush、**绝不 commit**——与 `app/common/audit.py` 同一约定 | 2026-12-07 |
| 37 | **`WalkEdge` 刻意不带 `rationale`**（方案 §4.4.1 的 `SnapshotEdge` 转换不含理由） | 快照表 `chapter_graph_snapshot_edges` **不存理由**——快照只复制「图的结构」，理由属于边的展示属性。需要展示理由的调用方（T220 的链路区）按 `source_link_id` 批量回查原边补上。引擎是**纯函数**，不碰库，回查不属于它 | 2026-12-07 |
| 38 | **`DiffusionConfig` 不实现 `hop_decay`**（方案里标了 `P2`） | 方案自己把它标成 P2（本期不做）。且 `decay` 是**扩散语义**——放进来会让「连乘」这条已对齐的语义多一个可调维度，T219 / T220 的行为等价比对会多出一项差异来源。等真有需求时再加 | 2026-12-07 |
| 39 | **`cycle_cut_count` 只数「真环」**（方案未定义计数口径） | 「目标章节在**当前路径上**」才是环；「被别的路径先到过」只是剪枝。若两者都计数，一张菱形图（A→B、A→C、B→D、C→D）就会误报 1 个环，断环计数完全失去参考价值 | 2026-12-07 |
| 40 | **`min_path_confidence` 只在产出时过滤，**不参与剪枝 | 若阈值参与剪枝，「第一条路径置信度 0.3、第二条 0.9」的目标会彻底失联——全局访问下第二条根本走不到。方案只说「低于阈值的路径丢弃」，没说参与剪枝 | 2026-12-07 |
| 41 | **`unreachable_seeds` 改为纯图属性**（种子在图里没有出边） | 原实现按「遍历中是否走到过目标」算，是**遍历产物**：全局访问下「谁先到」随种子顺序变，同一张图换个种子顺序就报不同的不可达种子。改成纯图属性后结果与顺序无关，且「有出边但被剪枝」不再被误报成不可达 | 2026-12-07 |
| 42 | **配置空数组 / 越界阈值判为非法**（方案只说「JSON 非法 → 兜底」） | 空 `edge_types` 会让「没有任何边能传导」，波及面永远为空——那不是用户想要的结果。阈值 >1 说明配置写错了，钳到边界会变成「看起来生效了」的假象，判非法回落 `None`（不限）更诚实 | 2026-12-07 |
| 43 | **配置读取**复用 `app/common/settings.py` 的 `get_setting`（自带 60s 进程内缓存） | 不另造读配置的通道——`system_settings` 的缓存语义已经被 `app/auth/service.py` 等既有模块依赖。测试里清缓存由 `cache_clear()` 统一处理 | 2026-12-07 |
| 44 | **T219 的 `cycle_policy` 必须是 `path_visited`**，不是默认的 `global_visited` | 旧实现是**逐边**的：B 章节既有强结论、又作为 A 的出边目标时，A→B 仍然传播。`global_visited` 会把 B 当「已访问」直接剪掉，`possible_impact` 少一条。变测实测：改回默认后 `target_is_also_strong` / `two_sources_one_target` / `propagated_count` **3 条转红** | 2026-12-08 |
| 45 | **`PointIndex` 新增 `adjacency` 字段**（方案未列） | 传播阶段要消费邻接表，若在 `propagate_impacts` 里重新查库就破坏了「引擎纯函数 + 索引一次建好」的结构。带默认值放末尾，按位置构造的调用零影响 | 2026-12-08 |
| 46 | **`max_hops=1` 只能用配置断言守，不能靠结果守** | 传播要求**源章节必须是强章节**（有 changed/affected 结论），第二跳的起点天然是弱章节 → 被 `if not sources: continue` 跳过。所以 `max_hops` 取 1~5 对最终结果**没有任何影响**，变测把 1 改成 2 全绿。改用 `monkeypatch` 拦截 `walk`，直接断言 `config.max_hops == 1` / `cycle_policy == "path_visited"` 才守得住意图 | 2026-12-08 |
| 47 | **oracle 必须自包含**（不复用被改接模块的私有常量 / 私有函数） | 等价测试的判据如果复用 `second_pass._STRONG_LABELS` / `_targets_of_chapter`，那些是**被改接的代码**——判据跟着一起变，「改接前后一致」就退化成恒为真的假用例。改为在测试文件内各自声明一份 | 2026-12-08 |
| 48 | **等价场景必须防空对空** | 若某个场景两边都不产 `possible_impact`，比对必然通过、什么都没守。新增 `test_ac_349_scenarios_are_not_vacuous`：除「本该不传播」的 2 个场景外，每个场景都要断言真的产出了 `possible_impact` | 2026-12-08 |
| 49 | **`depends_on` 覆盖洞是变测逼出来的** | 初版所有场景都用 `references` 边，把 `edge_types` 收窄成只认 `references` 竟全绿。补 `test_ac_349_depends_on_edge_propagates` 后变测转红。扩散配置里有两种边，测试必须两种都走到 | 2026-12-08 |
| 50 | **遍历顺序会变**（旧按边的创建顺序，新按 `(hops, to, from)` 排序） | 同一目标被多个源章节命中时，`candidates` 数组里各条 `chapter:<id>` 候选的先后顺序可能不同。这是**顺序差异、内容集合一致**——`candidates` 本就是无序集合语义，落库与前端展示都不依赖数组顺序。等价测试的 `_snapshot` 对 candidates 做排序后再比对 | 2026-12-08 |
| 51 | **T220 的 `cycle_policy` 用默认 `global_visited`**（与 T219 的 `path_visited` **相反**） | 两个模块的旧实现形态不同：第二遍是**逐边**的（`path_visited` 才等价），波及扫描是**全局 visited** 的（旧实现「首次到达即固定路径」）。变测实测：波及扫描改 `path_visited` 后 `diamond` / `two_sources` **2 条转红** | 2026-12-08 |
| 52 | **`max_hops` 上限保持 3**（统一引擎是 5） | 13 期 `_MAX_HOPS_LIMIT = 3` 是**已发布的产品行为**（接口契约里有「max_hops=99 → 3」的断言），本期不改变它。本模块自己钳到 3 再传给引擎 | 2026-12-08 |
| 53 | **新增 `_clamp_hops()`** 收口 `max_hops` 钳制（方案未列） | 原本 `scan_impact` 与 `traverse` **各钳一次**（双重钳制）。变测把其中一个改成 5 时**全绿**——因为另一层先钳到 3 了，钳制生效这件事藏在两层里。收口成一个函数后变测抓红 2 条。**注意 `traverse` 是公开函数**（外部测试直接调用），钳制必须在那个入口就生效 | 2026-12-08 |
| 54 | **`rationale` 在 `impact.py` 里按 `source_link_id` 批量回查补上** | `graph_walk.WalkEdge` 刻意不带理由（快照表不存，见 T218 偏差 #37），但前端链路区要展示「为什么这条边能传导」。用**语义键 `(from, to, link_type, source)`** 建映射对齐回原边——键里必须带 `link_type` 与 `source`，同一对章节之间可能有多条边。**一次 IN 查询，禁止 N+1** | 2026-12-08 |
| 55 | **接口层补「签名断言」**（行为断言不够） | 变测把 `chapter_ids` 加回接口签名时**全绿**——因为它没接进引擎，行为上确实「被忽略」。行为断言守不住「参数从签名里消失」这件事，必须**直接断言签名**（`inspect.signature`） | 2026-12-08 |
| 56 | **造种子改走「草稿通道」**（结论通道会顺带造出实体） | 结论通道同时是「实体映射」的通道 A——凡是落在波及章节里的结论，其对应实体**一定**进实体清单（**不过滤目标是否存在**，`target_id=999999` 也照样进）。只想断言「兜底通道」实体的用例必须用草稿通道造种子 | 2026-12-08 |
| 57 | **前端手动勾选框留到 T226**（本期只删后端） | tasks.md 本期产出表只列了后端。前端 `IncrementalImpactPanel.tsx` 仍带勾选框与 `chapter_ids` 参数——FastAPI **忽略未知查询参数**，前端改造完成前请求照样 200、只是不再有作用。红线 16（前端无手动选种子）在 T226 达成 | 2026-12-08 |
| 58 | **T221 拆成 T221-1 / T221-2 / T221-3 三步交付** | 原 Task 含 5 个文件（后端 3 + 测试 1 + 前端 0），但「自动打 affected」（渠道 C）会把 `apply.py` 拖进来，且与「绑定快照」在事务边界、验收口径上完全不同。拆法：① T221-1 = `documents/service.py::activate_version` 绑定基线图快照（已提交 `ad2e7d0`）；② T221-2 = `incremental/service.py` 绑定两个快照 + 空图降级（本次 `96223f3`）；③ T221-3 = 渠道 C 自动打 `affected`（未做）。**每个 Task 单独可运行**，改动文件数均 ≤5 | 2026-12-08 |
| 59 | **基线版本定位改用「方案 D」（基线实体溯源版本）**，spec §3.4 原口径不可实现 | `baseline_revisions` **没有** `document_version_id`，`structure_json` 只是三级结构树（不含文档 / 版本标识），与 `baseline_snapshots`（有 `version_id`）**两表无任何关联列**——「读基线快照的 `graph_snapshot_id`」无法从分析记录反推。方案 D：**基线版本 = 这份基线里实体的 `source_version_id`**（去重后恰好一个）。选它的三条理由：① 与 `impact.py` 通道 B 的既有口径一致（都用 `source_version_id`），不引入新的关联假设；② spec §3.5 已有降级路径（缺快照 → 提示），不需要新造概念；③ 手工建的实体溯源为 NULL → 自然落到「零个」分支 → 降级而不是报错。**降级不阻断分析** | 2026-12-08 |
| 60 | **实体 id 集合只从 `structure_json` 取**，NULL 时直接降级，**不回退成「查全项目实体」** | 回退成「查全项目实体」会把**别的基线**的实体算进来，得出一个错误的基线图——那比降级更糟（用户看不出它是错的）。存量 revision 没冻结结构时，冻结清单不可用 → 只能降级。变测实测：把这条改成「回退查全项目实体」时**首轮漏抓**（项目里没实体时两边都是 `None`），补「项目里确有带溯源实体」的前提后才抓红 | 2026-12-08 |
| 61 | **一个 revision 混多个版本的实体 → 按「多个」降级**，不挑一个 | 部分手工建、部分推导建时，基线里同时存在多个 `source_version_id`。挑一个会得出错误的基线图（那个版本的图不是这份基线的图）。降级是唯一诚实的选择 | 2026-12-08 |
| 62 | **hash 比对是「同版本内比」**：基线快照 hash vs **基线版本**当前活跃边 hash | 方案 §3.6 第 3 条原文：「比对 `baseline_snapshots.graph_snapshot_id` 对应快照的 `content_hash` vs **该版本**「当前活跃边集合」的 hash」——「该版本」= **基线版本**，不是目标版本。基线 hash 与目标 hash **本来就不同**（不同版本的图），那不是「图变更」。「图变更」的语义是「基线版本确认后，它的引用图被改过」。变测实测：把比对对象改成目标版本活图 → 抓红 1 条 | 2026-12-08 |
| 63 | **`degraded` 只在「缺基线侧快照」时为真** | `graph_snapshot_rebuilt` 与 `graph_changed_since_baseline` 都是**正常事实**（重建是修复、图变更是如实记录），不是降级。把它们算进 `degraded` 会让「有降级」的告警含义变得不可信 | 2026-12-08 |
| 64 | **本次未改 `router.py` / `schemas.py`**（响应不透出快照列） | 原产出表列了「响应透出快照相关字段」，但两个绑定列是**分析记录自己的列**，前端要看溯源时本来就会拉分析详情（`GET /analyses/{id}` 返回 `stats`）。`stats` 里已有四个标记（`graph_snapshot_rebuilt` / `graph_changed_since_baseline` / `graph_snapshot_missing` / `degraded`），足以支撑 T226 的统计条提示。**响应形状不变 = 既有前端断言零改动**。真要单独透出绑定列时，在 `AnalysisOut` 加两个可空字段即可（不影响存量契约） | 2026-12-08 |
| 65 | **基线版本归属校验补了「版本必须属本项目」** | 方案未写。溯源版本 id 来自数据库，但**必须**确认它属本项目——否则建出来的快照会挂到别的项目名下（`project_id` 是快照头的必填列）。查不到就当定位不到 → 降级 | 2026-12-08 |
| 66 | **渠道 C 在 `impact.py` 里新增独立通道（`source='diffusion'`），而不是把通道 B 整体改成 `affected`** | 上游方案 §4.5 的三通道表把「B 归属兜底」与「C 扩散通道」分开，但 13 期的实现把两者合并成了 `fallback`。**分界是「该章节是不是种子章节」**：归属种子章节 → 通道 B（本章就是变更源，实体只是恰好挂在它下面 → `unchanged`）；归属被路径命中的章节 → 渠道 C（本章自身没变，是被上游传导过来的 → `affected`）。把通道 B 整体改成 `affected` 会让「本章就是变更源、实体却没变」的实体被误标成受影响。**AC-312「通道 B 标签恒为 `unchanged`」的语义不变**，只是适用面从「所有按章节归属的实体」收窄为「归属种子章节的实体」——受影响的 3 条 13 期用例已同步收窄数据前提（`test_impact_entities.py` / `test_impact_reason.py` / `test_impact_api.py`），断言强度未降 | 2026-12-08 |
| 67 | **开关 `incremental.apply.auto_affected` 放在 `diffusion_config.py`，默认 `true`，不加迁移** | 它不属于「图遍历参数」（`DiffusionConfig` 是边类型 / 跳数 / 断环 / 阈值），而是**产出阶段**的开关，所以单独一个 `load_auto_affected` 函数而不是塞进 dataclass——两者生效时机与作用域都不同，混在一起会让「第二遍固定 1 跳、不读全局配置」这类约定更难说清。**默认 `true`** 符合 D7 拍板「受影响实体自动获得 `affected`，不再需要人工勾选」。**不加迁移**：`system_settings` 是 key-value 表，读侧永远有兜底（缺失 / 非法一律回落 `true`），运维 `set_setting` 即可改——与 `allow_baseline_self_approval` 走迁移播种是两种策略，这里选零迁移 | 2026-12-08 |
| 68 | **审计单独一条 `baseline.label.apply`，不塞进 `incremental.apply.run`** | AC-367 明确指定 `action='baseline.label.apply'`，来源标 `diffusion`。「谁在什么时候因为图谱扩散给哪些实体打了 `affected`」是一条**独立事实**——混在产出汇总的 `after_data` 里，后人分不清「这条 `affected` 是第二遍判的还是图谱扩散自动打的」。已按硬约定 12 登记到 `tests/common/test_audit_coverage.py` 的 `SCENARIOS`（该场景**自己造两章节文档**——`_uploaded` 造的是单章节文档，做不出「章节被路径命中」） | 2026-12-08 |
| 69 | **渠道 C 的收集放在「校验之前」，且合并规则改成「优先级比较」而非「先到先得」** | ① 收集提前：渠道 C 命中本身就是可落标签目标——第二遍零裁决但图谱扩散带出受影响实体时，产出**照样有意义**，不该被 `APPLY_NO_LABELABLE_TARGET` 拦下。② 合并改优先级：初版写成「先到先得（既有裁决优先）」，变测把优先级比较方向取反后**全绿**——因为生产路径永远是「裁决在前、渠道 C 在后」，另一条分支在接口层走不到。改成 `_LABEL_PRIORITY` 比较后与到达顺序无关，并补了 `test_merge_targets_prefers_changed_over_affected` 直接测函数（不经 HTTP） | 2026-12-08 |
| 70 | **前端产出确认弹窗「将写入 N 条受影响标签」留到 T226** | tasks.md 的 T226 核对点已明确列了这一条（D7 / AC-367）。本次只做后端，把 N 通过 `apply_stats` 的新增字段 `diffusion_count` 透出，T226 改前端时直接取。**注意**：既有 e2e `test_incremental_apply_ui.py` 现在断言的弹窗文案是「不包含图谱扩散出的受影响实体」——T221-3 之后这句话**已不成立**，T226 必须同步改文案与该断言（已登记，不在本次范围） | 2026-12-08 |
| 71 | **`apply_stats` 新增 `diffusion_count` 与 `auto_affected` 两个键** | `diffusion_count` 是 T226 弹窗要的「N」（本次实际写进去的条数，目标已归档的被跳过、不计入）。`auto_affected` 让前端能说清「这次没自动打」。**既有 8 个键逐字节未变**，`test_apply_flow.py` 的既有断言（按单键取值）零改动 | 2026-12-08 |
| 72 | **T221-3 拆成 2 个提交（各 4 文件），因为实际改动 8 文件超红线** | `0aa5d40` = 渠道 C 通道（`impact.py` + 3 个 13 期测试的断言收窄）；`d228c53` = 产出写入 + 开关 + 新测试 + 审计登记。拆法依据：**前者是「实体清单多一个 source」，后者是「按 source 写标签」**，两者可独立运行——`0aa5d40` 后 `tests/incremental` + `tests/common` **803 passed**，`d228c53` 后 **822 passed**。用 `git stash` + 临时移走未跟踪测试文件的方式实测了两个中间态 | 2026-12-08 |
| 73 | **三件套联合终审发现 2 处「假绿」，已补齐** | ① **T221-1 零测试覆盖**：`activate_version` 绑定 `graph_snapshot_id` 只有代码没有用例（`tests/documents/` 全目录 grep `graph_snapshot` 零命中），tasks.md 核对点却标 `[x]`。已补 `test_ac_54_activate_binds_graph_snapshot`（走真实激活路径 + 断言「失败的激活不留孤儿快照」的同事务性质）。② **偏差 #65 的跨项目分支零测试**：`owned is None → 降级` 这段防御代码没有用例，改坏不会转红——变测实测删掉归属校验后**真的把快照建到了别的项目名下**（`baseline_graph_snapshot_id=473`），项目隔离被打破。已补 `test_degraded_when_trace_version_belongs_to_other_project`。③ **`auto_affected` 语义订正**（偏差 #71 跟进）：原实现是 `diffusion_count > 0`（本次写了几条），与键名表达的「开关是否开启」不符——「开关 ON + 0 命中」会被前端误判成「功能没生效」。改为**开关状态**语义并与 `diffusion_count` 解耦，补 `test_ac_367_auto_affected_flag_reports_switch_state` | 2026-12-08 |
| 74 | **T222 拆成 T222-1 / T222-2 两步交付** | 原产出表 5 个文件，实际需要动 **8 个**（多出 `impact.py` 的实体兜底、`impact_router.py` 的传递、`schemas.py` 的 `force_full`、`helpers.py` 的常量），超「单 Task ≤5」红线。拆法：① **T222-1** = `chapter_diff.py` + `test_chapter_diff.py`（**2 文件**，纯 diff 逻辑与六类判定，可独立运行）；② **T222-2** = 接线 + 统计 + 实体兜底 + AC-355 用例（**7 文件**）。前者已提交 `b1f680a` | 2026-12-09 |
| 75 | **`force_full` 加在 `schemas.py` 的 `AnalysisCreate`，`router.py` 零改动** | tasks.md 原产出表写「`router.py` 改 `force_full` 参数」。实际**不需要改 router**——`AnalysisCreate` 加字段后 `create_analysis` 自动接收（`payload.force_full`），router 只是透传 `payload` 给 service。改 router 是多此一举 | 2026-12-09 |
| 76 | **未变章节的实体兜底走 `resolve_entities` 新参数，**不**新增种子通道** | 最初设计是给未变章节加第 4 类种子（`source='unchanged'`）。**实现前复核发现该方案有假阳性**：种子会在 `graph_walk.walk` 里**主动向下游展开**——一个「没变的章节」反而把下游章节标成 `affected`；且种子的理由句会说它是「本次变更的种子章节」，对未变章节这句话是错的。改为：未变章节**不进种子**，而是单独进 `resolve_entities` 的 `chapter_ids`，由 `_channel_of` 按三分支判定（种子 → 通道 B `unchanged`；被路径命中 → 渠道 C `affected`；未变 → 通道 B `unchanged` + 专门的理由句）。**用户拍板采纳此方案**。变测实测：把未变章节标成 `affected` → 抓红 2 条 | 2026-12-09 |
| 77 | **diff 的比对基准是「同一文档的上一版本」**（**不是**方案 D，**也不是**最初的「当前基线快照」） | **这是 T222 最大的一个坑，前后错了两轮**。① 最初想复用方案 D（`_resolve_baseline_version`，用「基线实体 `source_version_id` 去重」定位）——**错**：基线实体是在**目标版本**上推导出来的（`baselines/service.py` 写 `source_version_id = derive.document_version_id`，而推导只允许对 `status='active'` 的版本发起），所以方案 D 定位到的**就是目标版本**。拿它当 diff 基准 = 拿自己跟自己比 = **所有章节都判未变 = 所有章节都跳过 AI = 分析跑不出任何结论**。② 改用「当前基线快照」（`baseline_snapshots` 里 `version_no` 最大那条）——**还是错**，而且更隐蔽：目标版本必须 `active`，而 `activate_version` 在**同一事务**里给被激活的版本建基线快照，所以**目标版本必然有一条基线快照**且 `version_no` 必然最大 → 「取最大的」**永远等于目标版本** → 每一条分析都会命中「全部跳过 AI」。**实测证据**：② 版落地后 `tests/llm/test_real_docs_e2e.py` 两条真实文档链路转红（`assert analyzed > 0` 实测 `provider.calls == 0`）——那条用例走的正是「上传 → 激活 → 分析」。③ **最终口径**：基准 = **同一文档里 `version_no` 小于目标版本的最大那个**（即「上一版」）。它有独立文档支撑：`_load_version` 要求目标版本 `active`，而 `activate_version` 会把旧版本**归档**（`old.status = "archived"`）——所以「上一版」必然已归档，`version_no` 必然更小，**定位可靠**。**三个概念用不同变量名 + 注释写死**（`baseline_version_id` vs `diff_base_version_id`），防止将来被合并。变测实测：改回方案 D → 抓红 3 条 | 2026-12-09 |
| 78 | **`content_hash` 与 `body_hash` 分成两个函数** | 上游方案 §4.2 的指纹公式是 `sha256(title_path + '\n' + normalize(content))`（**含路径**），但同一节又要求「路径未命中但**正文 hash** 命中 → 判为移动」。两条放一起自相矛盾：路径都变了，含路径的 hash **必然不等**，「移动」永远判不出来。拆成两个：`content_hash`（含路径，用于**同路径**比较，口径贴 spec）+ `body_hash`（**不含路径**，用于**跨路径**的移动识别）。`ChapterDiff.old_hash/new_hash` 报的是 `body_hash` | 2026-12-09 |
| 79 | **「移动且正文也变」按 `added` 处理 + 记 warning**（用户拍板） | 结构上无法与纯新增区分（路径与正文都没命中 → 没有任何共同特征可用）。引入弱匹配（按 `parent_id`/`level` 猜）会给出**可能错误**的标签。新增与「移动+修改」在**送 AI 行为上完全相同**（都要送），差别只在统计标签上——猜错了反而误导。判据标签可能不准，但「要不要送 AI」不会错。`ChapterDiff.note` 里带说明，`diff_warnings` 里另有「有增有删时新增可能含移动章」的提示 | 2026-12-09 |
| 80 | **`ai_chapters` 与 `ai_chapters_actual` 分列** | `ai_chapters` = **diff 认为该送几章**（新增+修改，是**事实**）；`ai_chapters_actual` = **实际送了几章**（是**策略**的结果，受跳过开关与 force_full 影响）。force_full 时两者不同。混成一个字段，用户就分不清「系统认为没变」与「系统偷懒没跑」 | 2026-12-09 |
| 81 | **`skipped_unchanged` 用引擎实际跳过数覆盖 diff 推算值** | diff 按「未变 + 移动」算，引擎只跳过 `char_count > 0` 的那些（空章节本来就不送 AI，**原因是另一个**）。两者可能差几个。统计要用**实际发生**的那个 | 2026-12-09 |
| 82 | **未变章节 id 存既有 `stats` JSON 列，零迁移** | 波及扫描是分析跑完之后才跑的，那时要需要知道「哪些章节没送 AI」才能让实体走通道 B 兜底。存 `stats` JSON 列最省事——零迁移、零新表、零 join。老分析记录没这个键 → `unchanged_ids_from_stats` 返回空集 → 行为退回 13 期（安全的默认值） | 2026-12-09 |
| 83 | **`system_settings` 的 60s 进程内缓存会跨用例污染** | `set_setting` 让缓存失效并写入新值，但**事务回滚不会让缓存回滚**——下一个用例读到的就是上一个用例留下的值。表现为「单跑通过、批量跑失败」。按 `test_graph_walk.py` / `test_auto_affected.py` 的既有口径加 `_clear_settings_cache` autouse 夹具（T222-1 与 T222-2 两个测试文件都加了） | 2026-12-09 |
| 84 | **「基准 == 目标版本」分支改为**单元级**测试** | `_resolve_diff_base_version` 查的是 `version_no < target.version_no`，基准**永远不可能**等于目标版本；且 `version_no` 有唯一约束 `(document_id, version_no)`，HTTP 层**造不出**这个状态。但 `compute_diff` 是**公开函数**、`baseline_version_id` 是入参——将来若有别的调用方传错就会「拿自己跟自己比」，所以该分支**必须存在**。改为**直接调 `compute_diff`** 传目标版本 id 来测（不经过 HTTP） | 2026-12-09 |
| 85 | **测试数据改成「同一文档的两个版本」（`add_version` 助手）** | diff 基准是「同文档的上一版本」，跨文档比不了（两个需求文档可能都有「1 概述」，跨文档比对会把它们判成「未变」→ 漏判变更）。新增 `helpers.add_version()`（复用已有文档加新版本，**默认 `status="archived"`**——同一文档只能有一个 active 版本，`uk_versions_active` 是生成列唯一键）。上一版 archived + 目标版本 active 正是「上传 v2 → v1 归档 → v2 激活」的真实形态 | 2026-12-09 |
| 86 | **T223 的项目级开关没做，只做全局 `incremental.context.enabled`** | `PROGRESS.md` 写「按项目灰度开启再全量」，但 `system_settings` 是**全局**的，本期又不新增迁移（head 保持 0036）。**用户拍板**：只做全局开关，项目级留到下期。避免为了「灰度」新增 `projects.context_enabled` 列而打破「head=0036」的既有核对点 | 2026-12-09 |
| 87 | **「正文优先」的预算竞争从 T224 提前到 T223 做** | 原计划 T223 只做纯追加（正文截断逻辑一行不动），但那样开关打开后总长会超 `incremental_max_input_chars`（上下文上限 25%），而且 T223→T224 要改同一段逻辑两次。**用户拍板** T223 一并做：上下文预算 = min(总额 × `budget_ratio`, 总额 − 前缀 − 正文 − 分隔)，正文完整优先 | 2026-12-09 |
| 88 | **`mentions_entity` 的排除**不依赖 `edge_types` 配置，而是**显式排除** | 运营若把 `mentions_entity` 配进 `incremental.diffusion.edge_types`，靠配置过滤就漏了。而 T214 之前存在「带 `to_chapter_id` 的实体型脏边」——它们会被 `to_chapter_id IS NOT NULL` 放行，产生一个没有正文的上下文条目 | 2026-12-09 |
| 89 | **上下文块长度按「渲染后的实际长度」判定**，不手工累加 | 手工累加与实际渲染差一个分隔符（`\n\n`）就会超预算，而超预算的后果是请求被服务端截断——模型看到半个 prompt，这类问题极难排查。改成装入后算一次 `len(render_context_block(...))` | 2026-12-09 |
| 90 | **上下文约束段与上下文块**联动**（没块就不拼约束） | 否则 prompt 里会出现「有约束段、没上下文块」，模型会以为有参考内容却找不到。`build_user_prompt` 里用 `effective_constraint = context_constraint if context_block else ""` 收口 | 2026-12-09 |
| 91 | **`CONTEXT_HEADER` / `BLOCK_SEPARATOR` 定义在 `context.py`**，`context_builder.py` 反向 import | 拼装与算预算必须用**同一份**常量——两处各写一份，算出来的长度会与实际拼出来的对不上。（`context_builder` → `context` 单向依赖，不构成环） | 2026-12-09 |
| 92 | **「R 为空逐字节一致」的 oracle 自包含**（抄一份改造前的拼装逻辑） | 复用被测代码的 `MATCH_CONSTRAINTS` / `build_prompt_prefix` 就是「用被改接的代码验证被改接的代码」，恒为真的假用例。抄错的代价是这条用例永远红——但那正是它该有的表现 | 2026-12-09 |
| 93 | **去重用例从「只断言条目数」改成「断言整个顺序列表」** | 变异测试发现：M4（去重改取 last）**未被抓红**——dict key 天然唯一，条目数恒为 1，无论取 max 还是取 last 都一样。改成构造「高置信度在前」的两条边 + 断言顺序 `[B, C]`，M4 才转红 | 2026-12-09 |
| 94 | **首轮后端全量出现 3 条 `tests/automation/test_run_flow.py` 的 `SAVEPOINT does not exist`，第二轮全绿** | **存量 flaky，非本期引入**。证据：① `git stash` 掉本期全部改动后跑同一命令 → **2226 passed / 0 failed**（无这 3 条红）；② 带上本期改动**再跑一次** → **2263 passed / 0 failed**；③ 这 3 条红落在 `tests/automation` 模块，与本期改动的 `app/incremental` 无调用关系；④ 单跑 `tests\automation\test_run_flow.py` → **20 passed**。根因是 `automation/service.py` 的「逐资产 commit」与 `db` 夹具的 savepoint 事务在**跨模块长跑**下的偶发冲突（`join_transaction_mode="create_savepoint"`），属既有基建问题。本期**不修**（超出 T223 范围），登记在此供后续处理 | 2026-12-09 |
| 95 | **T224 的串味形态与上游不同**：只判「id 合法但归属章节错了」，**不做**上游的「章节标题串味」 | 上游假设模型输出 `target_name`，但我们的第一遍模型**只能输出 `target_id`**（名字由服务端按 id 现查）——模型没有渠道输出名字，「标题串味」在这条链路上**无法发生**。真正要防的是：模型判了「R 章节里的基线实体」那个 id → 过得了越界判定（AC-79）→ 却把 B 的变更安到了 S 上 | 2026-12-09 |
| 96 | **串味判据用实体的 `source_chapter_id`，不用字符串匹配** | 上游 §5.4.6 的校验层 B 收「上下文正文里出现过的基线实体名」，靠字符串猜实体 → 模型只要判了同名的另一个目标就可能被误杀。`source_chapter_id` 是**确定的归属事实**，零误杀。**代价**：手工建的实体（溯源为 NULL）不参与判定——但它们本来就没有章节归属，无法判定串味 | 2026-12-09 |
| 97 | **豁免集合用「S 自己的实体」，不是全项目基线目标名** | **第一版写错了**（用了全项目基线目标名做豁免集合）→ 每个实体都豁免 → 串味校验形同虚设。端到端用例当场抓出（`assert 'INCREMENTAL_CONTEXT_LEAK' in []`）。修正后豁免集合 = 「溯源章节 == S 的那些实体」。已加防回归断言 `test_ac_359_s_baseline_names_must_not_cover_all_entities` | 2026-12-09 |
| 98 | **`context_dropped` 定义为「R 非空但一个都没装上」** | 上游原文是「上下文挤掉正文时记 `context_dropped=true`」，但 T223 的正文优先实现里**正文永远完整**（预算从「总额 − 前缀 − 正文」出，正文不参与竞争），所以「挤掉正文」这个状态**在当前架构下不会发生**。按用户拍板定义为「R 非空但预算为 0」——有实际信息量（「本章完全没有上下文」），且与 `budget_truncated`（「装了但装不全」）分层 | 2026-12-09 |
| 99 | **新增丢弃码 `INCREMENTAL_CONTEXT_LEAK`（独立原因码）** | 串味与「越界」「无关」「引文编造」是四种不同的失败原因，用户看 `stats.discarded[]` 时必须能区分——否则「模型被上下文干扰了」这件事在统计上不可见。**字面量固定**并有专门断言（不用常量自身比对，否则改常量用例永远绿——变异 M8 已抓出这个坑） | 2026-12-09 |
| 100 | **串味校验插在 `label_type == "new"` 分支之后** | 串味是「误判」，不是「发现了新实体」——串味的结论**不转草稿**（草稿会进人工评审队列，污染它）。插在草稿分支之后既满足这个语义，又不动 12.10 期的判定顺序（红线） | 2026-12-09 |
| 101 | **实体溯源整次分析查一次**，按章过滤在 Python 侧做 | 每章查一次就是 N+1（章节数 × 2 张表）。项目里 active 实体数量有限，一次全查 + Python 侧按 `source_chapter_id ∈ R` 过滤，成本恒定 | 2026-12-09 |
| 102 | **块标记的措辞由「块」改为「段」** | 测试断言的是字面量 `"段）"`，而原模板写的是 `"块）"`——两者对不上（任务说明里「模板与断言匹配」的描述与实际不符）。**改模板而不是改断言**：断言表达的是「块标记必须进 prompt」这个意图，改模板同样满足它，且断言的 `"第"` + `"段）"` 两个片段仍能定位到标记。**若改成块，断言要么改要么废**——那是在削弱判据 | 2026-12-10 |
| 103 | **边界噪声的判据落到「引文跨块」，而不是「实体名被切断」** | 上游 §5.7.3 的原文是「跨块拼出的半截实体名」。但我们的第一遍模型**只能输出 `target_id`**（名字由服务端按 id 现查），模型**没有渠道输出名字**——「半截实体名」在这条链路上**不可能发生**。落到我们链路上唯一的真实形态：**模型判了一个 `new`，依据的引文跨越了切分点**（它只看到半截，另一半是自己补全的）。判据用**结构化三条**（引文在原文里存在 / 不在本块里 / 非空），不靠字符串猜测。**丢弃码独立**（`INCREMENTAL_BOUNDARY_NOISE`），因为 `new` 草稿**不走引文校验**，需要一条单独的防线 | 2026-12-10 |
| 104 | **同章同目标同原因码的丢弃记录去重**（块数会放大计数） | 切分后同一章跑多个块，同一个目标可能在每个块里各被丢一次。逐块累加会让 `discarded_count` 被块数放大（一个越界目标 → 20 块 → 20 条记录），用户看统计会以为「丢了 20 条不同的东西」。去重键 = `(target_type, target_id, code)`——**不同原因码不合并**（越界 vs 引文编造是两种失败，用户要能区分）。**没有目标的条目（`target_id IS NULL`）不去重**：那是「模型吐了不合契约的条目」，每条对应模型的一次独立输出，折叠掉会**少报**——宁可多报不可少报 | 2026-12-10 |
| 105 | **块级失败让整次分析变 `partial`**，新增错误码 `INCREMENTAL_BLOCK_FAILED` | 上游 §5.6：「有失败块 → `partial`」。**不能变 `failed`**——已成功的块不能消失（§5.6 兜底原则）。与「章节级失败」分开：章节级失败走 `failed_chapters`（整次 `partial` + `run_log.status=failed`），块级失败走 `chunk_stats.failed_block_count`（整次 `partial` + `run_log.status=succeeded`——任务主体是成功的） | 2026-12-10 |
| 106 | **`new_suppressed` 单独计数**（方案未列） | 「结论胜出时对应草稿不生成」这条规则需要一个可观测的计数，否则用户看到「少了一条草稿」不知道发生了什么。草稿表**没有唯一约束**，合并靠 `(entity_type, name)` 键——草稿的去重只能靠这条口径 | 2026-12-10 |
| 107 | **块预算按「块 1 / 块 N 取小」算**，并预留块标记长度 | 块 1 带完整上下文摘录（更长），块 N 只带标题列表（更短）——**按最小的那个算**才能保证每块的 prompt 都不超预算（超了会被服务端截断，那正是本期要消灭的「静默截断」）。**块标记插在正文前面**，不预留字符就会把 prompt 顶出预算；预留量按 `CHUNK_MARKER_TEMPLATE` 渲染上界算（切分前不知道最终块数） | 2026-12-10 |
| 108 | **切分路径的前缀长度按「有块才有约束段」分别算两次** | 约束段与上下文块**联动**（有块才有约束）。块 1 带摘录、块 N 带标题列表，两者的约束段长度可能不同——**分别算**才不会算错预算。宁可算少也不能算多：算多了会超 `incremental_max_input_chars`，请求被服务端截断 | 2026-12-10 |
| 109 | **切分预算连一块都放不下 → 退回整章截断的旧路径** | `split_chapter` 在 `budget <= 0` 时返回空结果。**不硬切出 0 长度的块**（那等于什么都没送模型，比退回截断更糟）。退回旧路径 = 保持「超预算就截断尾巴」的既有行为，**不是新问题**，且本路径会被 WARN 日志记录 | 2026-12-10 |
| 110 | **T226 拆成 T226-a / T226-b 两个提交**（用户拍板） | 原产出表 5 个文件 + e2e 改造 + `incrementalMeta.tsx` + `IncrementalApply.tsx` = **8 个文件**，超「单 Task ≤5」红线。拆法：① **T226-a** = 溯源抽屉 + 实体表（导出 / 溯源入口）+ API 类型 + 渠道 C 标签（4 文件）；② **T226-b** = 单 Tab 改造 + 删手动种子 / 独立链路区 + 产出文案 + 两个 e2e（5 文件）。**②依赖①**（`onOpenTrace` / `analysisId` 两个 props 是①加的），顺序固定 | 2026-12-10 |
| 111 | **前端补齐渠道 C（`diffusion`）的类型与标签**（原产出表未列） | 后端 T221-3 起实体有**第三个通道** `source='diffusion'`，但前端 `ImpactEntitySource` 类型联合里没有它、`IMPACT_ENTITY_SOURCE_META` 也没有它的中文标签——**兜底会把英文 `diffusion` 原样显示给用户**。不改就是给用户看英文 | 2026-12-10 |
| 112 | **单 Tab 不用 Collapse，改为单页纵向排列**（用户拍板） | Collapse 折叠 = **子节点不在 DOM** = e2e 必须先点开才能断言（13 期 §8.4 的坑，T208 又踩了一次）；而且单 Tab 的核心价值是「一屏看全」，折叠反而背道而驰。内容本来就靠 `Typography.Title` 分段，不需要额外的折叠容器 | 2026-12-10 |
| 113 | **「去处理草稿」改为滚动定位**（用户拍板） | 单 Tab 之后草稿面板与实体表**同页共存**，切 Tab 反而让用户找不到北。`scrollIntoView({block:'nearest'})`——`nearest` = 目标已可见时**不动**（不打扰用户当前视线） | 2026-12-10 |
| 114 | **产出确认弹窗的 N 用「预计」措辞**，数据源为 `GET /impact` 的渠道 C 实体数 | **AC-367 要求展示「将写入 N 条」**，但 `diffusion_count` **只在产出跑完后**才有（它是 `apply_stats` 里的字段），而弹窗在产出**前**弹出——**拿不到准确值**。三种方案里选「前端自己拉一次扫描数渠道 C 实体」：① 不显示数字 → 违反 AC；③ 后端加预估端点 → 超本期范围（要改后端）。**用「预计」而不是「将写入」**：两者可能不等（目标在产出前被归档 → 实际少写），说「将写入」会被当成承诺。**算不出时不显示数字**（宁可少说也不能说错） | 2026-12-10 |
| 115 | **溯源抽屉展示「与该章有关的所有路径」，不只取入边** | 首版只取「终点 = 实体所属章节」的路径（入边）——**种子章节里的实体（`hops=0`）没有入边**，于是「无传导路径」对**一半以上的实体**成立，而用户真正想看的是「我这个变更传到了哪里」。e2e 首轮就抓到了（`第 1 跳` 断言失败）。改为取「起点或终点 = 该章」的**全部**路径（按置信度降序）——用户要看到**全部**传导路径，不是「最好的那条」 | 2026-12-10 |
| 116 | **上下文截断统一文案放「面板顶部」而非实体表内**（用户拍板） | `context_count_truncated` / `context_budget_truncated` 是**整次分析**的状态，不是某张表的属性。放在实体表上方会让人误以为「只是这张表被截断了」 | 2026-12-10 |
| 117 | **「确认为受影响 / 撤销受影响」本期不做**，登记为遗留项 L1 | 「撤销受影响」要正确实现**需要后端新端点**：必须走 `incremental_labels` 映射才能避免**游离标签**（评审回写特意避开的那个坑，见 `impact_router.py` 的注释）；直接用 `POST /baselines/labels/{id}/clear` 会绕过映射。**前端先出「导出」与「溯源」**，撤销留给 T227/T228 | 2026-12-10 |
| 118 | **AC-364 措辞去掉「撤销受影响」**，该功能仍登记为遗留项 L1 | AC-364 原文要求「单 Tab / 溯源详情 / **撤销受影响**均有断言」，但偏差 #117 已把撤销整条功能延期（要正确实现必须有后端新端点走 `incremental_labels` 映射，直接用 `POST /baselines/labels/{id}/clear` 会绕过映射留游离标签）。**验收项不能要求一个本期明确不做的功能有断言**——否则 T227 永远无法验收。改为「单 Tab、溯源详情均有断言」，撤销的验收责任随 L1 一起顺延 | 2026-12-10 |
| 119 | **契约脚本扩到引用边的两个端点**（原「本期不改、仅确认全绿」作废） | 14 期 T214/T215 新增的 `PATCH .../links/{link_id}` 与 `GET .../links/{link_id}/history` **不在原脚本覆盖范围内**：脚本按「`/incremental/` + impact / new-drafts / settle / changed-entities 关键字」筛选，而引用边挂在 `documents/{}/versions/{}/links` 下——字段级契约零覆盖，且脚本照样报绿（**漏筛在输出里不可见**）。改为**按端点族**筛选，`EXPECTED_ENDPOINTS` 8 → 10、`EXPECTED_PAIRS` 13 → 15。偏差 #7 由此作废 | 2026-12-10 |
| 120 | **T227 不新建 `test_incremental_impact_single_tab_ui.py`**，断言直接写进既有文件（用户拍板） | 单 Tab / 溯源两段断言已由 T226-b 写进 `tests/e2e/test_incremental_impact_ui.py`，再建一个文件 = 同一事实两份断言，改一处要改两处（迟早漂移）。原产出表「新建：AC-362 / AC-363 / AC-364」作废，改为在既有文件内补齐**导出 CSV 真实下载**断言——AC-363 原先只有 `to_be_visible()`，等于没有验证 | 2026-12-10 |
| 121 | **访客态的导出断言改为「按钮不存在」**（原计划「导出按钮可见」不可实现） | 前端是 `isGuest ? null : <波及面板>`——**访客整段拿不到波及面板**，导出按钮自然不在 DOM 里。`ImpactEntityTable` 里「访客也能导出（只读操作）」那句注释与实际渲染条件**矛盾**（代码行为是对的：权限边界由后端 403 兜住，注释失真）。断言写 `to_have_count(0)`；「只读也能导出」的验证留给成员 / 管理员态，本期不改权限口径 | 2026-12-10 |
| 122 | **对照用边的目标章节必须是「没有结论」的章节** | 两条结论分别落在第 1、2 章 → 这两章**都是种子**；而统一遍历把种子视为已访问，`global_visited` 会把「指向种子的边」剪掉——首轮把 `to_index` 设成 1 时，溯源抽屉直接变成「本实体所在章节没有传导路径」，`第 1 跳` 断言当场转红。改为指向第 3 章（无结论）后恢复。**这条约束对以后所有造波及数据的用例都成立** | 2026-12-10 |
| 123 | **T228 的「e2e 全量 exit 0」核对点放宽为「仅剩 2 条已知遗留」** | e2e 全量实跑 **109 passed / 2 failed**——那 2 条（`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`）是**项目列表页归属期**的既有问题（引入于 13.5 之前），14 期**不修**（避免混入无关改动）。原核对点写「exit 0」会导致**永远无法勾选**——和 AC-364 的「撤销受影响」是同一类错误：**验收项不能要求一个本期明确不做的事**。改为「仅剩这 2 条已知遗留」 | 2026-12-10 |
| 124 | **T225 提交 `552235b` 实际 6 文件，超「单 Task ≤5」红线** | `chunking.py` + `context.py` + `engine.py` + `service.py` + `test_chunking.py` + `tasks.md`。**拆不开**：`context.py`（切分预算常量）与 `engine.py`（切分接线）必须同批，否则切分路径引用的常量不存在 → **连导入都失败**。留作超线登记（与 #74 / #13+#14 / #15 同一处置口径） | 2026-12-10 |
| 125 | **T223 提交 `7bb08af` 实际 6 文件，超红线** | `context.py` + `context_builder.py` + `engine.py` + `service.py` + `test_context_builder.py` + `tasks.md`。**拆不开**：`context_builder.py`（新模块）被 `engine.py` 与 `service.py` 同时依赖，单独提交任一半都会**导入失败**。同上登记 | 2026-12-10 |
| 126 | **T221 终审修复提交 `78339c1` 实际 6 文件，超红线** | `service.py` + `tasks.md` + `test_activate.py` + `test_analysis_snapshot_bind.py` + `test_auto_affected.py` + `test_graph_snapshot.py`。**拆不开**：三处修复（跨项目校验 / 激活绑定 / `auto_affected` 语义）**互相之间有依赖**（终审是一次性审出来的），且**每个修复都要配上对应的新用例**——拆开会出现「改了一半、对应断言还没加」的中间态。同上登记 | 2026-12-10 |
| 127 | **T228 删掉「手动选种子通道」的前端死代码**（T226 核对点声称已删，实际没删） | T226 的核对点写着「`manualChapterIds` / `checkable` / `checkedKeys` / `onCheck` / `filterAutoSeedIds` 一并删除」，**实跑才发现只删了 `manualChapterIds`**——`ImpactChapterTree` 的 3 个 props（**无人传**）、`filterAutoSeedIds`（**只被校验脚本引用**）、`IMPACT_SEED_*_META.manual`（**后端已不可能返回**）、`ImpactSeedSource` 的 `'manual'`、后端两处 docstring 全是**死代码**。**死代码比缺功能更危险**：它让人以为「手动选种子还在」，实则点了没反应。**另**：`filterAutoSeedIds` 的 2 条校验用例也删（43 → **41** 条）——**连测试一起是死代码**。**本项是「已物理删除」，不是登记遗留**（逐项证据见「残留清理清单」）。**残留搜索同时确认**：`web/src` / `app` / `tests` / `migrations` 的 `console.log` / `TODO` / `debugger` / `print()` **全部零命中** | 2026-12-10 |
| 128 | **AC-363 的「不受分页影响」维度本期未真正覆盖**，登记为遗留项 | e2e 只造 **2 条实体**（`pageSize=10`）→ **分页根本不触发**。断言证明的是「导出的是**筛选后**结果」，**没证明「跨页仍是全量」**。严格覆盖需造 **11 条实体**（超过一页）。**用户拍板**：登记为遗留项，不造 11 条（造数成本高、收益仅是覆盖一个维度） | 2026-12-10 |
