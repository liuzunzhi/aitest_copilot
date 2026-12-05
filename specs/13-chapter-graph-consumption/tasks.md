# 13 期 · 变更波及分析（影响面探测）+ new 实体草稿 · 任务拆分

> 配套：[spec.md](./spec.md)（验收标准）、[plan.md](./plan.md)（技术方案）。
> **本文只是任务计划，一行业务代码都还没写。**

---

## 0. 前置条件与基线

| 项 | 值 | 来源 |
|---|---|---|
| 当前期号 | 13 期（12.11 已于 2026-12-02 归档） | `PROGRESS.md:34-37` |
| 后端基线 | **1768 passed**（干净库 `aitest_copilot_clean`，**必须串行**） | `PROGRESS.md:41-45` |
| e2e 基线 | **99 passed** | `PROGRESS.md:41-45` |
| 前端基线 | `npm run build` 通过；`npm run lint` 36 warnings / 0 errors | `PROGRESS.md:41-45` |
| 迁移 head | **`0032`** | `alembic heads` |
| AC 区间 | **AC-301 ~ AC-323**（上一期最大 AC-300） | `specs/*/spec.md` 扫描 |
| 任务号区间 | **T188 ~ T203**（上一期最大 T187） | `specs/*/tasks.md` 扫描 |
| 迁移号 | **`0033`（建草稿表）+ `0034`（结论表归档）** | — |
| 工作区状态 | 干净，本地与 origin/main 一致 | 用户 2026-12-02 收盘 |
| 目录 | `specs/13-chapter-graph-consumption/` | — |

---

## 1. 执行约定

**完整约定见 [specs/验证约定.md](../../验证约定.md)，此处不复制。** 与本期强相关的三条：

1. **每个 Task 一个提交**，做完停下汇报，不攒着一起提交。
2. **严禁修改既有测试来「强行通过」**（§2 第 6 条）。
   本期**已声明**的既有测试改动只有 spec §7.1 的 3 类（7 个函数），
   **实现时若发现清单外的既有断言破了，必须先停下向用户说明原因，经同意后才改**。
3. **后端必须串行跑**（`-n auto` 会 Deadlock）；**任何测试不许产生真实 socket**。

> **全量回归命令口径见 [验证约定 §3.5](../../验证约定.md)**：
> 加 `--junitxml` 读数字、**命令行不重复给 `-q`**（`addopts` 已含 `-q`，
> 重复给会变成 `-qq` 把统计行吞掉）、**不需要 `--deselect`**。
> 数据库连不上时 `tests/conftest.py` 的 session 级守卫会**直接中断会话**
> 并给出可操作指引，不会让几百条用例各报一遍连接错误。

### 1.1 断言层级：引擎层 vs 落库层（2026-12-04 补充）

本期的引擎（`app/incremental/engine.py` / `second_pass.py`）**只算不写库**，
落库由服务层（`service.py`）负责。所以「产出对不对」要**分两层断言**，
写错层级会得到一条必然失败的用例（引擎层断言表行数 → 永远是 0）：

| 层级 | 断言对象 | 怎么调 | 典型断言 |
|---|---|---|---|
| **引擎层** | 引擎返回的**待落库对象** | 直接调 `engine.run_first_pass(...)` / `second_pass.run_point_pass(...)` | `result.new_drafts` 的条数与字段、`result.conflicts` 的类型与候选、`result.decisions` |
| **落库层** | **表里的行** | 走真实 HTTP 接口（`client.post(...)`）或服务层函数 | `select(BaselineNewDraft).where(...)` 的行数与字段、`select(IncrementalConflict)` 的行数 |

**两条路径并存时（如 T192 的 `new_points`）**：
引擎层断言「`result.new_drafts` 与 `result.conflicts` **同时**有内容」，
落库层断言「草稿表 1 行 **且** `incremental_conflicts` 也有 1 行 `conflict_type='new'`」——
只断言一边会漏掉「其中一条路径被误删」。

**写新用例前先问一句**：这条断言在**哪一层**？引擎层就用引擎函数，
落库层就用接口 + `select`。

---

## 2. 任务拆分

### T188 · 迁移 0033：建 `baseline_new_drafts` 表

**前置**：无（本期第一个 Task）。

**背景**（spec §4.1 / F19）：「AI 推出基线库里没有的功能/流程」既没有 `target_id`，
`incremental_conclusions.target_id` 是 NOT NULL + 唯一键，**插不进去** →
需要一张独立的草稿表。

**产出**（4 个文件）：
- **新建** `migrations/versions/0033_new_drafts.py`
  - `revision="0033"` / `down_revision="0032"`
  - `op.create_table`：22 列（照 spec §4.1 的字段表）
  - 4 个 CHECK：`ck_bnewd_entity_type` / `ck_bnewd_label_type` / `ck_bnewd_source` / `ck_bnewd_status`
  - 4 个索引：`idx_bnewd_project` / `idx_bnewd_analysis` / `idx_bnewd_chapter` / `idx_bnewd_status`
  - `**TABLE_OPTS`（utf8mb4 / utf8mb4_0900_ai_ci / InnoDB）
  - downgrade 直接 `op.drop_table`（索引随表一起删）
  - docstring 写清「为什么需要草稿表」与「为什么 `suspected_target_id` 不用 `target_id`」
- **新建** `app/models/baseline_new_drafts.py`
  - 常量 `NEW_DRAFT_ENTITY_TYPES` / `NEW_DRAFT_LABEL_TYPES` / `NEW_DRAFT_SOURCES` / `NEW_DRAFT_STATUSES`
  - `class BaselineNewDraft`（`__tablename__ = "baseline_new_drafts"`）
- **改** `app/models/__init__.py`
  - `from app.models.baseline_new_drafts import BaselineNewDraft`
  - （该文件明写「新增模型后必须 import，否则 autogenerate 检测不到」）
- **新建** `tests/baselines/test_new_drafts_migration.py`
  - 迁移 head == `0033`
  - 表有 22 列，列名集合断言
  - 4 个 CHECK 分别拒绝非法值（3819）
  - `status` 默认 `'pending'`

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_new_drafts_migration.py -v
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade -1
.\.venv\Scripts\python.exe -m alembic upgrade head
```

**实跑核对点**：
- [ ] 表建成功，4 个 CHECK 生效
- [ ] downgrade → upgrade 往返无报错
- [ ] `git diff --stat migrations/versions/` 只出现 `0033_*` 一个新文件

---

### T189 · 草稿服务层①：列表 / 创建 / 编辑 / 丢弃

**前置**：T188 跑绿。

**背景**（spec §3.8.3 / D15）：草稿必须支持**完整手动调整**——
改名、改描述、改归属章节、改标签，外加丢弃。

**产出**（2 个文件）：
- **新建** `app/baselines/new_drafts.py`
  - `list_drafts(session, *, project_id, analysis_id=None, status=None, page, page_size)`
  - `create_draft(session, *, project_id, actor, payload)`（引擎侧落库用）
  - `update_draft(session, *, project_id, actor, draft_id, payload)`
    - 可改：`name` / `description` / `source_chapter_id` / `label_type`
    - **只有 `status='pending'` 可改**；否则 409 `NEW_DRAFT_NOT_EDITABLE`
    - `source_chapter_id` 校验：必须属于该草稿的 `document_version_id`
  - `skip_draft(session, *, project_id, actor, draft_id)`
    - `status='skipped'`，**行不删**
    - 幂等：已跳过再跳 → 200 空操作
- **新建** `tests/baselines/test_new_drafts.py`
  - AC-318：改名 / 改描述 / 改章节 / 改标签四个字段都持久化
  - 改已采纳 / 已丢弃 → 409 `NEW_DRAFT_NOT_EDITABLE`
  - 改章节时校验版本归属（跨版本的章节 id → 忽略或报错）
  - 丢弃后**行数不变**（只改 `status`）
  - 列表分页正确

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_new_drafts.py -v
```

**实跑核对点**：
- [ ] 编辑约束生效（只有 pending 可改）
- [ ] 丢弃不删行
- [ ] `git diff --stat app/baselines/` 仍为空（新文件不算）

---

### T190 · 草稿服务层②：采纳进基线

**前置**：T189 跑绿。

**背景**（spec §3.10 / F20 / F21）：采纳要生成真实基线实体 + 写 `baseline_labels`
+ **`source_method='incremental_new'`**（正好补上 04 期至今的空洞）。

**产出**（2 个文件）：
- **改** `app/baselines/new_drafts.py`
  - `adopt_draft(session, *, project_id, actor, draft_id, parent_id=None)`
    - 三条路径（`function` / `feature_point` / `process_scenario`）
    - 功能 / 功能点：查同名 → 存在则 409 `NEW_DRAFT_DUPLICATE`；
      创建实体行（写六列追溯字段，`source_method='incremental_new'`）；
      **标签自己 insert `baseline_labels`（不写 `incremental_labels`）**，
      快照复用 `apply.resolve_revision`（理由见下方裁决）
    - **文档溯源用草稿继承来的字段**（spec §3.8.5）：
      `source_document_id = 草稿.document_id`、`source_version_id = 草稿.document_version_id`
      （不从章节反查）
    - 流程场景：创建 `process_baselines` 行，**不写 `baseline_labels`**（spec §3.9）
    - 草稿 `status='adopted'` + `adopted_entity_type` + `adopted_entity_id`
    - `write_audit("baseline.new_draft.adopt", ...)`
  - 父级校验：功能→模块，功能点→功能（必须是同项目的 active 实体；
    不合法 → 400 `ADOPT_TARGET_INVALID`，复用 04 期既有码）

> **【裁决 2026-12-03】采纳的标签不写 `incremental_labels`**：`write_labels`
> 显式拒绝 `new`（`APPLIED_LABEL_TYPES` 只有 changed/affected），
> `incremental_labels.label_type` 的 CHECK 也只允许这两个值；
> 更要紧的是写了映射会让重跑分析的 `clear_previous` 把**人工采纳**的标签
> 当成「上轮自动产出」清掉。04 期人工打标本来就是「有标签行、无映射行」。
> 详见 spec §3.10 / plan §2.8。
- **新建** `tests/baselines/test_new_drafts_adopt.py`
  - AC-319：功能草稿采纳 → `baseline_functions` 新增行 + `source_method='incremental_new'` +
    `source_analysis_id` + `source_chapter_id` 是**人工改过的那个** +
    **`source_document_id` / `source_version_id` 等于草稿继承来的值** +
    `baseline_labels` 有 `label_type='new'`（带 `source_analysis_id`）
    + **`incremental_labels` 无映射行**
  - AC-320：采纳后实体有真实 `target_id`；再编辑草稿 → 409；再采纳 → 409
  - AC-321：流程场景采纳 → `process_baselines` 新增行 + **不产生** `baseline_labels` 行
    + `source_document_id` / `source_version_id` 同样来自继承
  - 同名实体 → 409 `NEW_DRAFT_DUPLICATE`；父级缺失 / 已归档 → 400 `ADOPT_TARGET_INVALID`
  - 采纳写一条 `baseline.new_draft.adopt` 审计

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_new_drafts_adopt.py -v
```

**实跑核对点**：
- [x] **无** `incremental_labels` 映射行（2026-12-03 裁决：只写 `baseline_labels`）
- [x] `source_method='incremental_new'` 真的写进去了
- [x] 流程场景**不**产生 `baseline_labels` 行
- [x] `git diff --stat app/incremental/apply.py` 为空（只被调用）

---

### T191 · 第一遍改道：`new` 进草稿表（不再丢弃）

**前置**：T190 跑绿。

**背景**（spec §3.8.2 / D17 / D19）：`label_type='new'` 在第一遍被 `NEW_DROPPED` 丢弃。
现在它要进草稿表。**越界丢弃保持不动**。

**产出**（7 个文件；其中 3 个测试文件是**报备后**的连带修正，见 §6 第 7 条）：
- **改** `app/incremental/engine.py`
  - `ChapterResult` 加 `new_drafts: list[dict]` 字段
  - `if label_type == "new":` 分支 → 产草稿 payload（`source='first_pass'`、
    `entity_type` = 目标类型、`name` / `description` 取基线索引里的当前值、
    `suspected_target_type` / `suspected_target_id` / `source_chapter_id` = 当前章、
    `confidence` / `rationale` 原样带过来）
    **不再** `result.discarded.append(...)`
  - `OUT_OF_BASELINE` 分支**不动**
- **改** `app/incremental/service.py`
  - `_persist` 回调里把 `new_drafts` 落草稿表（`document_id` / `document_version_id`
    从 `analysis` 继承，spec §3.8.5）
  - `stats` 的 `dropped_new_count` 归零（保留字段，前端 `?? 0` 兜底）
- **改** `tests/incremental/test_discards.py`
  - `test_ac_80_new_label_discarded` → 更名 `test_ac_316_new_label_goes_to_draft`，
    改为断言「**不再丢弃，进草稿表**」（spec §7.1 第 1 条，**已声明**）
- **新建** `tests/incremental/test_new_draft_capture.py`
  - AC-316：`dropped_new_count == 0`、`discarded` 里无 `new`、
    草稿表新增 1 行（含 `suspected_target_id` / `suspected_target_type` / `source='first_pass'`）
  - 越界丢弃仍然生效（`discarded` 里有 `OUT_OF_BASELINE`）
  - **文档溯源继承**（spec §3.8.5）：草稿的 `document_id` / `document_version_id`
    等于归属分析记录的对应字段
- **改** `tests/incremental/test_match_guard.py`（连带，已报备）
  - `test_new_label_still_wins_over_guards`：意图不变（new 判定先于三条防呆），
    断言从「丢弃」改成「进草稿、`discarded` 为空」
- **改** `tests/incremental/test_llm_json_fallback.py`（连带，已报备）
  - `test_ac_120_first_pass_discards_still_work` → 更名
    `test_ac_120_first_pass_judgement_still_works`，断言同上调整
- **改** `tests/incremental/test_conclusion_target_name.py`（连带，已报备）
  - `_mixed_payloads` 第二章造数从 `new` 换成「未涉及」触发的防呆丢弃，
    AC-288 的断言与意图零改动

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_new_draft_capture.py tests\incremental\test_discards.py -v
```

**实跑核对点**：
- [x] `new` 不再进 `discarded`
- [x] 草稿表有一行，且 `suspected_target_id` 指向原 `target_id`
- [x] **越界丢弃仍然生效**（这是 D19 红线）
- [x] `git diff -U0 app/incremental/engine.py` 的删除行只涉及 `NEW_DROPPED` 分支

---

### T192 · 第二遍改道：`new_points` 同时进草稿表

**前置**：T191 跑绿。

**背景**（spec §3.8.2 / D17 / F18）：第二遍的 `new_points` 也进草稿表。
但它**没有章节归属**（`_parse_payload` 只返 name + rationale）。

**产出**（4 个文件）：
- **改** `app/incremental/second_pass.py`
  - `SecondPassResult` 加 `new_drafts: list[dict]` 字段
  - `run_point_pass` 里 `for point in points: _merge_new_point(...)` **同时**产草稿对象
    （`source='second_pass'`、`source_chapter_id=None`）
    - **草稿按名字去重**：同名新增只产一条草稿（理由保留第一条），
      否则用户要重复决策、采纳时还会撞 `NEW_DRAFT_DUPLICATE`
  - **`propagate_impacts` 零改动**（既有第二遍传播不动）
  - 既有 `new` 冲突机制**保留**（`incremental_conflicts` 里 `conflict_type='new'` 照旧）
- **改** `app/incremental/service.py`
  - 第二遍落库时把草稿一并写入（`_persist_second_pass` 增加 `actor` 形参）
  - **重跑去重**：草稿行**不许物理删除**（本期红线），所以按
    「本分析已有同名 `second_pass` 草稿」跳过，不重复建
- **新建** `tests/incremental/test_new_draft_second_pass.py`
  - **断言分层见 §1.1**：引擎层断言 `result.new_drafts`，
    落库层走真实 HTTP 接口断言草稿表行数
  - AC-317：第二遍返回 `new_points` → 草稿表新增一行（`source='second_pass'`）
  - 既有的 `new` 冲突**仍然存在**（`incremental_conflicts` 有 `conflict_type='new'`）
  - 草稿的 `source_chapter_id` 为 NULL
  - **文档溯源继承**（spec §3.8.5）：该草稿的 `document_id` / `document_version_id`
    **等于**归属分析记录的 `analysis.document_id` / `analysis.document_version_id`
    （不是 NULL）
  - 同名 `new_points` 只产一条草稿；重跑不重复建草稿

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_new_draft_second_pass.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_second_pass_*.py -v
```

**实跑核对点**：
- [x] 草稿表新增一行，既有 `new` 冲突仍在
- [x] 草稿的 `document_id` / `document_version_id` 从 analysis **继承**（非 NULL，spec §3.8.5）
- [x] `git diff -U0 app/incremental/second_pass.py` 的删除行**不涉及** `propagate_impacts`

---

### T193 · 迁移 0034：`incremental_conclusions` 加归档状态

**前置**：T192 跑绿。

**背景**（spec §4.2 / F11）：唯一键 `uk_iconclusions_unique(analysis_id, chapter_id, target_type, target_id)`
让「归档而不删除」与「后续重跑产生新行」撞键。

**产出**（8 个文件；5 处 head 断言分散在 5 个文件里，**必须与迁移同提交**才跑绿）：
- **新建** `migrations/versions/0034_incremental_conclusion_archive.py`
  - `revision="0034"` / `down_revision="0033"`
  - upgrade：`add_column(status, server_default='active')` →
    `drop_index(uk_iconclusions_unique)` → `create_unique_constraint(五列)` →
    `create_check_constraint(ck_iconclusions_status)` → `alter_column(nullable=False)`
  - downgrade：`drop_constraint(CHECK)` → `drop_index + create_unique_constraint(四列)` →
    **`DELETE FROM incremental_conclusions WHERE status='archived'`**（必须先删）→
    `alter_column(nullable=True)` → `drop_column(status)`
  - docstring 写清「为什么改唯一键」与「downgrade 为什么删数据」
  - **两处 `alter_column` 都要重复给 `comment`**（见下方「实施中调整」第 9 条）
- **改** `app/models/incremental.py`
  - 加 `CONCLUSION_STATUSES = ("active", "archived")` 常量
  - `ck_iconclusions_status` CHECK
  - `status` 列（`String(16)`, `nullable=False`, `server_default=text("'active'")`）
  - `uk_iconclusions_unique` 索引加 `status` 列
- **新建** `tests/incremental/test_incremental_conclusion_archive.py`
  - 迁移 head == `0034`
  - `status` 列存在且默认 `'active'`
  - `ck_iconclusions_status` 拒绝非法值（3819）
  - 同键不同 `status` 可共存
  - **归档后重跑不撞键**（对应 plan §8 坑 1）
  - 同键**同** `status` 仍撞 1062（唯一键没被削弱）

**同时更新既有 head 断言**（spec §7.1 第 3 条，**5 处 / 5 个文件**）：
- `tests/baselines/test_structured_description.py:86-91`
- `tests/process_baselines/test_migration.py:212-217`
- `tests/incremental/test_chapter_link_migration.py:46-51`
- `tests/incremental/test_chapter_link_review_migration.py:152-157`
- `tests/baselines/test_new_drafts_migration.py:204-209`（T188 新建的文件，也断言 head）

> 这 5 处**只改 `"0033"` → `"0034"` 一行**，断言强度不变。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_incremental_conclusion_archive.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_models.py tests\incremental\test_chapter_link_migration.py tests\incremental\test_chapter_link_review_migration.py tests\baselines\test_structured_description.py tests\baselines\test_new_drafts_migration.py tests\process_baselines\test_migration.py -v
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade -1
.\.venv\Scripts\python.exe -m alembic upgrade head
# 结构复核（验证约定 §3.6）：只报本次目标的漂移，既有历史漂移不误报
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_conclusions.status --name uk_iconclusions_unique
```

**实跑核对点**：
- [x] `status` 列存在且默认 `'active'`
- [x] downgrade → upgrade 往返无报错（先删 archived 行生效）
- [x] `test_conclusion_unique_per_target`（既有，:184-194）**仍绿**——约束名未变
- [x] **`alembic check` 对本期两项零漂移**（`status` 列注释 + `uk_iconclusions_unique` 五列）
- [x] **downgrade 确实删掉 `status='archived'` 的行**（造一条 archived + 一条 active 同四列键，验证只删 archived 那条）

---

### T194 · 引擎①：种子提取（含草稿种子通道）

**前置**：T193 跑绿。

**背景**（spec §3.3）：种子由三个通道合并——结论种子（changed/affected）、
草稿种子（有 `source_chapter_id` 的待处理草稿）、手动种子（查询参数）。

**产出**（2 个文件）：
- **新建** `app/incremental/impact.py`
  - `ImpactSeed` / `ImpactEdge` / `ImpactPath` / `ImpactEntity` / `ImpactResult` 数据结构
  - `_seed_chapters(session, *, analysis, manual_chapter_ids=(), include_history=False)`
    （签名调整见 §6 第 14 条：传 `analysis` 对象而不是 `project_id` + `analysis_id`）
    - 结论通道：`IncrementalConclusion`（`analysis_id` 匹配、`status='active'`、
      `label_type IN ('changed','affected')`）
    - 草稿通道：`BaselineNewDraft`（`analysis_id` 匹配、`status='pending'`、
      `label_type != 'unchanged'`、`source_chapter_id IS NOT NULL`）
    - 手动通道：校验 `chapter_id` 属于 `analysis.document_version_id`
    - 历史通道（`include_history=True` 时）
    - 同章节多通道命中 → `source` 优先级 `manual` > `draft` > `analysis` > `history`
  - `build_adjacency` / `traverse` / `resolve_entities` 先留空壳（T195/T196 填）
- **新建** `tests/incremental/test_impact_seeds.py`
  - AC-301：`changed`/`affected` 章节进种子，`unchanged` 章节不进
  - 草稿种子：有 `source_chapter_id` 的待处理草稿 → 章节进种子（`source='draft'`）
  - 草稿 `source_chapter_id` 为 NULL → **不进种子**
  - 手动通道：传入不在该版本的 `chapter_id` → 忽略
  - 历史通道：`include_history=False` 时不含历史章节

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_seeds.py -v
```

**实跑核对点**：
- [x] `unchanged` 章节不在种子集合里
- [x] 草稿章节进种子，且 `source='draft'`
- [x] 手动传入非法 `chapter_id` 不抛异常

---

### T195 · 引擎②：章节级 3 跳扩散

**前置**：T194 跑绿。

**背景**（spec §3.1 / plan §2.6）：沿 `approved` 边做 BFS，最多 3 跳，
全局 visited 断环，路径置信度沿路连乘（NULL 视 1.0）。

**产出**（2 个文件）：
- **改** `app/incremental/impact.py`
  - `build_adjacency(session, version_id) -> dict[int, list[ImpactEdge]]`
    - **照抄** `second_pass.py:177-189` 的过滤条件，额外取 `confidence`/`rationale`/`link_type`
    - `confidence` 为 `None` → 存 `1.0`
  - `traverse(adjacency, seeds, max_hops) -> list[ImpactPath]`
    - BFS 层序；**全局 visited**（按 `chapter_id`）；`max_hops` 钳制 1~3
    - `path_confidence = Π edge.confidence`
    - 同一章节被多条路径命中 → 保留置信度最高的那条
    - **章节标题由调用方通过 `titles=` 传入**（见 §6 第 15 条：`traverse` 保持纯函数）
  - `_strength(value) -> str`（`strong`/`medium`/`weak`）
  - **不按边来源做额外加权/折减**（spec §3.12.4）：`rule` / `manual` / `ai` 三种来源
    只要 `status='approved'` 就**同等参与**连乘
- **新建** `tests/incremental/test_impact_traverse.py`
  - AC-302：3 跳可达（`hops=3` 存在）
  - AC-303：4 跳不可达（`hops=4` 不存在）
  - AC-304：环路 A→B→A 停止，不无限递归
  - AC-305：`status='pending'` 边产生 0 条路径
  - AC-306：`link_type='mentions_entity'` 边产生 0 条路径
  - AC-307：0.85 × 0.80 = 0.68
  - AC-308：NULL 置信度边不使路径归零
  - AC-309：0.85/0.68/0.49 → strong/medium/weak
  - **来源不加权**：同置信度、不同 `source`（rule/manual/ai）的三条边，
    算出的 `path_confidence` **完全一致**

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_traverse.py -v
```

**实跑核对点**：
- [x] 环路测试**不卡死**（全局 visited 生效）
- [x] `Decimal` 精度：断言用 `Decimal` 或 `approx`，不是裸 `== 0.68`
- [x] pending 边与 `mentions_entity` 边都产生 0 条路径
- [x] `max_hops=5` 被钳制到 3

---

### T196 · 引擎③：实体级映射

**前置**：T195 跑绿。

**背景**（spec §3.2 / plan §2.11）：拿「种子章节 + 波及章节」集合映射基线实体。
通道 A（`incremental_conclusions`）优先并保留原有标签；通道 B（`source_chapter_id`）兜底，
标签恒为 `unchanged`。

**产出**（2 个文件）：
- **改** `app/incremental/impact.py`
  - `resolve_entities(session, *, project_id, version_id, chapter_ids, path_by_chapter)`
    - 签名见 §6 第 17 条（改为传 `analysis` + `paths` + `seeds` + `titles`）
    - 通道 A：`IncrementalConclusion`（`chapter_id IN (...)`、`status='active'`）→ 保留 `label_type`
    - 通道 B：`BaselineFunction.source_chapter_id IN (...)` +
      `BaselineFeaturePoint.source_chapter_id IN (...)`
      - 强制 `source_version_id == version_id`（**NULL 分布已实跑核对**，见 §6 第 16 条）
      - 只收 `status='active'`
      - **排除** `baseline_derive_candidates`
      - 标签恒为 `unchanged`，`source='fallback'`
    - 同一实体两通道都命中 → 取通道 A（`source='conclusions'`）
    - 多路径命中 → 取最高 `path_confidence` 的那条作为展示路径
    - 实体名读时联表（`target_name` 可为 None）
  - `scan_impact(...)` 主入口串起三阶段
- **新建** `tests/incremental/test_impact_entities.py`
  - AC-310：双通道（已分析章节 → `conclusions`；未分析章节 → `fallback`）
  - AC-311：通道优先级（两通道都命中 → `source='conclusions'`，只出现一次）
  - AC-312：兜底通道实体 `label_type='unchanged'`
  - 跨版本实体不进清单（`source_version_id` 过滤生效）

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_entities.py -v
```

**实跑核对点**：
- [x] 兜底通道实体标签是 `unchanged`，不是 `changed`
- [x] 归档结论（`status='archived'`）不参与映射
- [x] `source_version_id` 过滤生效，跨版本实体不出现
- [x] **「`source_version_id` 为 NULL 时是否不过滤」的假设已用真实数据核对**（见 §6 第 16 条）

---

### T197 · 接口①：扫描 + 变更实体清单 + 草稿 CRUD

**前置**：T196 跑绿。

**背景**（spec §5.2~§5.4 / F14 / F15）：把引擎暴露成只读端点；
变更实体清单必须**独立分页**（抽屉那个数组硬取 200 条、无分页）；
草稿的 4 个端点。

**产出**（4 个文件）：
- **新建** `app/incremental/impact_router.py`
  - `router = APIRouter(prefix="/api/projects/{project_id}/incremental", tags=["incremental"])`
  - `GET /analyses/{analysis_id}/impact`（`max_hops` / `chapter_ids` / `include_history`）
  - `GET /analyses/{analysis_id}/changed-entities`（`page` / `page_size` / `label_type`）
  - `GET /analyses/{analysis_id}/new-drafts`
  - `PATCH /new-drafts/{draft_id}`
  - `POST /new-drafts/{draft_id}/adopt`
  - `POST /new-drafts/{draft_id}/skip`
  - 访客拦截辅助 `_reject_guest(actor)`
- **改** `app/incremental/schemas.py`
  - 新增 `ImpactSeedOut` / `ImpactPathOut` / `ImpactEdgeOut` / `ImpactEntityOut` /
    `ImpactStatsOut` / `ImpactScanOut` / `ChangedEntityOut` / `ChangedEntityPageOut` /
    `NewDraftOut` / `NewDraftPageOut` / `NewDraftUpdateIn` / `NewDraftAdoptIn` /
    `NewDraftAdoptOut` / `ImpactReviewIn` / `ImpactReviewOut` / `ImpactSettleOut`
  - **不改**任何既有 schema；`__all__` 补上新名字
- **改** `app/main.py`
  - `from app.incremental.impact_router import router as incremental_impact_router`
  - `app.include_router(incremental_impact_router)`
- **新建** `tests/incremental/test_impact_api.py`
  - 契约：字段齐全、`strength` 取值合法、`via_chapters` 顺序正确
  - `max_hops` 越界被钳制（不 422）
  - `chapter_ids` 非法值被忽略
  - 变更实体清单分页生效（`total` 正确），**两组**（entities + drafts）
  - 草稿 4 个端点的 CRUD 契约
  - AC-313：访客 403（**全部端点**都测）
  - 权限矩阵：管理员 / 普通成员 / 访客 / 非成员

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_api.py -v
```

**实跑核对点**：
- [ ] 访客访问**全部端点**都 403 `GUEST_NOT_ALLOWED`
- [ ] 非成员 403 `NOT_PROJECT_MEMBER`（既有码，未新增）
- [ ] `git diff --stat app/incremental/router.py` 为空（既有端点零改动）

---

### T198 · 接口②：评审回写 + 访客拦截 + 新错误码

**前置**：T197 跑绿。

**背景**（spec §5.5 / §3.4 / F9 / plan §2.7）：
评审通过要回写 `baseline_labels`，**必须复用产出段**（`resolve_revision` + `write_labels`），
否则产生游离标签（无 `incremental_labels` 映射），产出段清不掉。

**产出**（4 个文件）：
- **改** `app/common/errors.py`
  - 新增 `GuestNotAllowed`（403 / `GUEST_NOT_ALLOWED`）
  - 新增 `InvalidImpactReview`（400 / `INVALID_IMPACT_REVIEW`）
  - 新增 `NewDraftNotFound`（404 / `NEW_DRAFT_NOT_FOUND`）
  - 新增 `NewDraftNotEditable`（409 / `NEW_DRAFT_NOT_EDITABLE`）
  - 新增 `NewDraftDuplicate`（409 / `NEW_DRAFT_DUPLICATE`）
  - **不改**任何既有错误码类
- **改** `app/incremental/impact.py`
  - `review_entities(session, *, project_id, analysis, actor, items) -> tuple[int, int]`
    - 标签校验：只允许 `changed` / `affected`
    - `apply.resolve_revision` 拿 `revision_id`
    - `apply.write_labels` 写标签 + 映射
    - `write_audit("incremental.impact.review", ...)`
    - 返回 `(reviewed_count, skipped_missing)`
- **改** `app/incremental/impact_router.py`
  - `POST /analyses/{analysis_id}/impact/review`
- **新建** `tests/incremental/test_impact_review.py`
  - AC-314：`baseline_labels` 新增行 **且** `incremental_labels` 新增映射行
  - **AC-323**：该标签的 `source_analysis_id` 能联查到 `incremental_analyses.document_id`，
    间接溯源到原始文档；且 `baseline_labels` 表**没有** `source_document_id` 列（零迁移）
  - 标签类型校验：传 `unchanged` / `new` → 400
  - 目标已归档 → 记入 `skipped_missing`，不报错
  - 重复评审同一目标 → 409 `DUPLICATE_LABEL`（不幂等）
  - 访客 403

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_review.py -v
```

**实跑核对点**：
- [ ] **有** `incremental_labels` 映射行（不是游离标签）——这是本 Task 的核心断言
- [ ] `git diff --stat app/incremental/apply.py` 为空（只被调用）
- [ ] `git diff --stat app/incremental/second_pass.py` 为空

---

### T199 · 接口③：【结清本轮变更】

**前置**：T198 跑绿。

**背景**（spec §5.6 / §3.5 / F10 / plan §2.10）：
结清 = 归档本轮结论（行不删）+ 逻辑清除本轮回写的标签（行不删）+ 审计留痕。
**只清有 `incremental_labels` 映射的标签**，人工/审核来源的不动。

**产出**（3 个文件）：
- **改** `app/incremental/impact.py`
  - `settle_round(session, *, project_id, analysis, actor) -> tuple[int, int]`
    - `UPDATE incremental_conclusions SET status='archived' WHERE analysis_id=? AND status='active'`
    - 定位标签：`IncrementalLabel JOIN BaselineLabel WHERE IncrementalLabel.analysis_id=? AND BaselineLabel.status='active'`
    - 逐条 `baseline_service.clear_label(..., clear_reason='requirement_done')`
    - `write_audit("incremental.impact.settle", after_data={analysis_id, settled_at, 两个计数})`
    - **不动草稿**
- **改** `app/incremental/impact_router.py`
  - `POST /analyses/{analysis_id}/settle`（**结清限管理员**）
    - 后端 `ensure_admin` 鉴权
    - 非管理员 → 403 `NOT_PROJECT_ADMIN`
    - 项目已归档 → 409 `PROJECT_ARCHIVED`
- **新建** `tests/incremental/test_impact_settle.py`
  - AC-315：结论行 `status='archived'` **且行数不变**；标签 `status='cleared'` **且行数不变**
  - 人工来源标签**不受影响**
  - 草稿**不受影响**（草稿是待人工决定的，不属本轮差异标记）
  - 非管理员 403 `NOT_PROJECT_ADMIN`
  - 归档项目 409 `PROJECT_ARCHIVED`
  - 幂等：结清两次 → 第二次返回 0/0 且 200

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_impact_settle.py -v
```

**实跑核对点**：
- [ ] 结清后**行数不变**（只改 `status`）
- [ ] 人工标签仍在 `active`
- [ ] 草稿不受影响
- [ ] `git diff --stat app/baselines/` 为空（只被调用）

---

### T200 · 前端①：API 客户端 + 枚举映射 + 错误码文案

**前置**：T199 跑绿。

**产出**（3 个文件）：
- **改** `web/src/api/index.ts`
  - 类型 `IncrementalImpactResult` / `ImpactSeed` / `ImpactPath` / `ImpactEntity` /
    `ChangedEntity` / `NewDraft` / `ImpactReviewResult` / `ImpactSettleResult`
  - 函数 `fetchIncrementalImpact` / `fetchChangedEntities` / `reviewImpactEntities` /
    `settleIncrementalRound` / `fetchNewDrafts` / `updateNewDraft` /
    `adoptNewDraft` / `skipNewDraft`
  - 路径常量 `IMPACT` / `NEW_DRAFTS`（参照 `INCREMENTAL` 在 :1203 的写法）
- **改** `web/src/pages/incrementalMeta.tsx`
  - `IMPACT_SEED_SOURCE_META` / `IMPACT_ENTITY_SOURCE_META` / `STRENGTH_META` /
    `NEW_DRAFT_SOURCE_META` / `NEW_DRAFT_STATUS_META` / `NEW_DRAFT_ENTITY_META`
  - 渲染函数 `strengthTag()` / `impactSeedSourceTag()` / `impactEntitySourceTag()` /
    `newDraftStatusTag()`
  - **不改**既有 `LABEL_META` / `labelTag()`
- **改** `web/src/api/client.ts`
  - `CODE_TEXT` 加 5 个错误码（按期分段注释）

**验证命令**：
```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：
- [ ] `npm run lint` 的 warnings 数**不增加**（基线 36 warnings / 0 errors）
- [ ] `git diff --stat web/package.json` 为空（不引入新依赖）

---

### T201 · 前端②：草稿面板 + 章节树选择器

**前置**：T200 跑绿。

**产出**（2 个文件）：
- **新建** `web/src/pages/ChapterPicker.tsx`
  - antd `Tree`（`checkable` 可选），单选 / 多选两种模式
  - 数据源 `listChapters`（返回嵌套树 → 转换 `treeData`）
  - 照 `BaselineReviewDrawer.tsx:320-344` 范式
- **新建** `web/src/pages/NewDraftPanel.tsx`
  - 表格：选择 | 名称 | 类型 | 标签 | 归属章节 | 置信度 | 来源 | 操作
  - 编辑弹窗：名称 / 描述 / **归属章节**（`ChapterPicker` 单选）/ 标签
  - 批量采纳 / 批量丢弃 / 清空选择
  - 空态：「本次分析未识别出新增基线实体。」

**验证命令**：
```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：
- [ ] 编辑弹窗四个字段都在
- [ ] 「采纳」先弹父级选择再调接口
- [ ] 空态文案与 spec §7.4 逐字一致

---

### T202 · 前端③：波及分析面板 + 实体表 + 抽屉改 Tabs

**前置**：T201 跑绿。

**背景**（spec §6.1~§6.3 / F14 / F16）：抽屉当前是纵向 `Space` 堆叠；
结论表硬取 200 条无分页 → 变更实体清单必须独立拉、独立分页。

**产出**（3 个文件）：
- **新建** `web/src/pages/IncrementalImpactPanel.tsx`
  - 种子多选树（`ChapterPicker` 多选模式）
  - 跳数上限选择器（1~3）、含历史分析开关
  - 章节链路区：antd `Collapse`，每条路径一个折叠项，逐跳展示边类型/置信度/理由
  - 受影响实体区：`<ImpactEntityTable />`
  - 空态三条（spec §7.4）
- **新建** `web/src/pages/ImpactEntityTable.tsx`
  - 列：选择 | 基线名称 | 实体标签（带释义 Tooltip） | 置信度 | 溯源章节路径 | 来源通道 | 操作（忽略）
  - `rowSelection` + 批量按钮（照 `ChapterLinkDrawer.tsx:170-173, 320-339`）
  - `label_type='unchanged'` 的行**可见但勾选框禁用**
- **改** `web/src/pages/ProjectIncrementalDrawer.tsx`
  - 外层改成 antd `Tabs`：`incremental-tab-overview` / `incremental-tab-impact`
  - Tab1 内：新增【本次变更实体清单】区（含草稿分组），置于原有结论表**之上**
  - Tab2 内：挂 `<IncrementalImpactPanel analysis={analysis} />`
  - 原有 `Descriptions` / 结论表 / 丢弃明细 / `IncrementalSecondPass` / `IncrementalApply` **原样保留**
  - 访客（`role==='guest'`）**不渲染** Tab2

**验证命令**：
```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**：
- [ ] Tab1 的原有内容**一个都没少**
- [ ] 变更实体清单是**独立分页**（不复用 200 条数组）
- [ ] 访客看不到 Tab2
- [ ] 强/中/弱 Tag 阈值与后端一致（0.8 / 0.5）

---

### T203 · 前端④ + e2e + 收官

**前置**：T202 跑绿。

**产出**（5 个文件）：
- **改** `web/src/pages/ProjectBaselineManagementTab.tsx`
  - 按钮【结清本轮变更】（`data-testid="baseline-settle-btn"`），**结清限管理员**（仅 `canManage` 可见）
  - `Popconfirm` 二次确认：「将归档本轮增量结论并清除本轮回写的基线标签，确认？」
  - 调 `settleIncrementalRound`；成功后 `message.success`
- **新建** `tests/e2e/test_incremental_impact_ui.py`
  - 抽屉 Tab 切换、链路区渲染、实体清单渲染、草稿区渲染
  - 草稿编辑 → 采纳 → 断言 `baseline_functions` 新增行 + `source_method='incremental_new'`
  - 批量评审：勾选 → 评审通过 → 断言 `baseline_labels` 新增行
  - 结清按钮：**结清限管理员**（非管理员不渲染）→ 点击 → 断言结论行 `status='archived'`
  - 评审回写后的标签能在基线侧看到文档来源（经 `source_analysis_id` 间接溯源，AC-323）
  - 访客看不到 Tab2
  - 造数：新增 `seed_impact_rows`（章节 + 边 + 结论 + 草稿），照 `tests/e2e/support.py:280-330` 的体例
- **改** `tests/common/test_audit_coverage.py`
  - `SCENARIOS` 加 3 项：`incremental.impact.review` / `incremental.impact.settle` /
    `baseline.new_draft.adopt`
  - **这是硬约定 12**（新增写操作必须登记，否则审计覆盖清单缺项）
- **改** `PROGRESS.md`
  - §2 清单加 13 期行；§3 写本期结论；§4 更新测试条数；§6 待办更新
- **新建** `specs/13-chapter-graph-consumption/收官总结.md`
  - 按 12.10 / 12.11 的体例：做了什么 / 踩了什么坑 / 数字 / 后续期

**验证命令**（收尾必跑全量）：
```powershell
.\.venv\Scripts\python.exe scripts\dev_check.py
.\.venv\Scripts\python.exe -m pytest -m "not e2e"
.\.venv\Scripts\python.exe scripts\run_e2e.py
cd web; npm run build; npm run lint
```

**实跑核对点**：
- [ ] 后端全量 **≥ 1768 passed**（本期只增不减）
- [ ] e2e **≥ 99 passed**
- [ ] `npm run lint` **0 errors**（warnings 不增加）
- [ ] 迁移 head == `0034`
- [ ] 红线自检清单（§4）**全部通过**

---

## 3. 任务依赖

```
T188 ──> T189 ──> T190 ──> T191 ──> T192 ──> T193 ──> T194 ──> T195 ──> T196
迁移0033  草稿CRUD  草稿采纳   第一遍改道  第二遍改道  迁移0034   种子提取   3跳扩散   实体映射
                                                              │
                                                              └──> T197 ──> T198 ──> T199 ──> T200 ──> T201 ──> T202 ──> T203
                                                                   接口①     接口②    接口③    API+枚举  草稿面板  波及面板  结清+e2e
```

**严格串行，无并行分支。** 理由：
- `impact.py` 是同一个文件逐步长出能力（T194~T196），并行会冲突；
- `new_drafts.py` 是同一个文件逐步长出能力（T189~T190）；
- 每个 Task 的验证依赖前一个的产出；
- 后端全量必须串行跑（`-n auto` 会 Deadlock），并行收益为负。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | `second_pass.py::propagate_impacts` 零改动 | `git diff -U0 app/incremental/second_pass.py` 的删除行逐行确认无逻辑重写 |
| 2 | `apply.py` 零改动（只被调用） | `git diff --stat app/incremental/apply.py` 为空 |
| 3 | `context.py` 零改动 | `git diff --stat app/incremental/context.py` 为空 |
| 4 | 既有 18 个增量端点零改动 | `git diff --stat app/incremental/router.py app/incremental/links_router.py` 为空 |
| 5 | `app/documents/` 零改动 | `git diff --stat app/documents/` 为空 |
| 6 | `chapter_link.py` / `baseline.py` / `process_baseline.py` 零改动 | `git diff --stat app/models/` 只出现 `baseline_new_drafts.py` 一个新文件 |
| 7 | `app/baselines/` 零改动（只被调用） | `git diff --stat app/baselines/` 为空 |
| 8 | `app/process_baselines/` 零改动（只被调用） | `git diff --stat app/process_baselines/` 为空 |
| 9 | `app/llm/mock.py` 零改动 | `git diff --stat app/llm/mock.py` 为空 |
| 10 | `web/package.json` 零改动 | `git diff --stat web/package.json` 为空 |
| 11 | `ChapterLinkDrawer.tsx` / `baselineSourceTrace.ts` 零改动 | `git diff --stat web/src/pages/ChapterLinkDrawer.tsx web/src/pages/baselineSourceTrace.ts` 为空 |
| 12 | 迁移只动 `baseline_new_drafts`（新建）+ `incremental_conclusions`（改） | `git diff --stat migrations/versions/` 只出现 `0033_*` 与 `0034_*` |
| 13 | 扩散结果不落库 | `GET /impact` 前后所有表行数不变（测试断言） |
| 14 | 不物理删除任何标签行 | 结清后 `BaselineLabel` 行数不变，只有 `status` 变 |
| 15 | 不物理删除任何结论行 | 结清后 `IncrementalConclusion` 行数不变，只有 `status` 变 |
| 16 | 不物理删除任何草稿行 | 丢弃后 `BaselineNewDraft` 行数不变，只有 `status` 变 |
| 17 | 「越界丢弃」语义不动 | `git diff -U0 app/incremental/engine.py` 的删除行只涉及 `NEW_DROPPED` 分支 |
| 18 | 评审回写必须带 `incremental_labels` 映射 | AC-314 断言映射行存在 |
| 19 | 草稿采纳**不写** `incremental_labels` 映射（写了会被重跑清掉） | AC-319 断言**无**映射行 |
| 20 | 访客**全部**端点 403 | AC-313 + e2e |
| 21 | 审计覆盖不缺项 | `SCENARIOS` 含三个新 action，`test_write_action_writes_audit` 全绿 |
| 22 | 既有测试零改动（除 spec §7.1 的 7 个函数） | `git diff tests/` 只出现 §7.1 列出的文件 + 新建文件 |
| 23 | 零真实 socket | 本期不调模型；全量 pytest 无网络请求 |
| 24 | 每个 Task 一个提交 | `git log --oneline` 每个 Task 一条 |

---

## 5. 验证记录

> 做完一个 Task 填一行（命令 + **真实数字**，不带数字的记录等于没跑）。

| Task | 命令 | 结果 | 真实数字 | 备注 |
|---|---|---|---|---|
| T188 | `pytest test_new_drafts_migration.py -v` | ✅ | **14 passed** | 表结构 23 列 / 4 CHECK / 4 索引 / 外键 CASCADE / head `0033` |
| T188 | 5 个迁移测试文件同跑（含 4 处 head 断言） | ✅ | **67 passed** | 干净库 `aitest_copilot_clean` |
| T188 | `alembic upgrade/downgrade/upgrade`（两库） | ✅ | head `0033 (head)` | `aitest_copilot_v2` + `_clean` 往返干净 |
| T188 | 后端全量（干净库，串行，deselect `test_config`） | ✅ | **1783 passed / 100 deselected** | 基线 1768 + 本期 14 + 12.11 后续补的 1 条 = 1783 |
| T189 | `pytest test_new_drafts.py -v` | ✅ | **17 passed** | 四字段持久化 / 只改传了的字段 / 409 / **同文档跨版本 + 跨文档**章节忽略 / 丢弃不删行 / 幂等 / 分页与筛选 |
| T189 | `pytest tests/baselines tests/incremental` | ✅ | **568 passed** | 干净库 `aitest_copilot_clean`，零回归 |
| T190 | `pytest test_new_drafts_adopt.py -v` | ✅ | **12 passed** | AC-319~321：三条采纳路径 / `incremental_new` / 六列溯源 / `new` 标签无映射 / 同名 409 / 父级 400 / 审计 |
| T190 | `pytest tests/baselines tests/incremental` | ✅ | **581 passed** | 干净库，串行，零回归 |
| T191 | `pytest test_new_draft_capture.py test_discards.py -v` | ✅ | **5 passed** | AC-316：new 转草稿 / 越界仍丢弃（D19）/ 文档溯源继承 / 功能点类型跟随 |
| T191 | `pytest tests/incremental tests/baselines` | ✅ | **584 passed** | 干净库，串行，零回归（T190 的 581 + 本期新增 3 条） |
| T192 | `pytest test_new_draft_second_pass.py -v` | ✅ | **6 passed** | AC-317：草稿落库 / `new` 冲突并存 / 章节为 NULL / 文档继承 / 同名去重 / 重跑不重复建 |
| T192 | `pytest tests/incremental tests/baselines` | ✅ | **590 passed** | 干净库，串行，零回归（T191 的 584 + 本期新增 6 条） |
| T192 | 后端全量（干净库，串行，deselect `test_config::test_reads_from_env_file`） | ✅ | **1821 passed / 1 deselected** | 基线 1768 + 13 期累计 53 条；唯一 deselect 是 12.10 期已登记的环境依赖缺陷 |
| T193 | `pytest test_incremental_conclusion_archive.py -v` | ✅ | **10 passed** | head `0034` / status 列默认 active / CHECK 拒非法值 / 同键异 status 共存 / 同键同 status 仍撞 1062 / 归档后重跑不撞键 |
| T193 | `pytest test_models.py + 4 个 head 断言文件` | ✅ | **60 passed** | 含 `test_conclusion_unique_per_target`（约束名未变，仍绿） |
| T193 | `alembic upgrade/downgrade/upgrade`（两库） | ✅ | head `0034` | `aitest_copilot_clean` + `aitest_copilot_v2` 往返干净；downgrade 实测**只删 archived 行、保留 active 行** |
| T193 | `alembic check` | ✅ | 本期两项零漂移 | `status` 列注释 + `uk_iconclusions_unique` 五列均无漂移；剩余条目是既有表的历史漂移（与 T188 同口径） |
| T193 | `scripts/check_migration.py --column …status --name …unique` | ✅ | exit 0 | 新增的通用结构复核脚本；变异测试（改坏列注释）能准确报 `Detected column comment 'incremental_conclusions.status'` 并 exit 1 |
| T193 | 后端全量（干净库，串行） | ✅ | **1832 passed / 99 deselected / exit 0** | 基线 1822 + 本期 10 条；**零 deselect**（§3.5 新口径） |
| T194 | `pytest test_impact_seeds.py -v` | ✅ | **17 passed** | AC-301 + 草稿 / 手动 / 历史三通道的全部边界（无章节、unchanged、已采纳/丢弃、非法 id、跨版本、失败分析、优先级合并） |
| T194 | `pytest tests/incremental tests/baselines` | ✅ | **617 passed** | 干净库串行，零回归（T193 的 600 + 本期 17） |
| T194 | 后端全量 | ✅ | **1849 passed / 99 deselected / exit 0** | 基线 1832 + 本期 17；变异测试：把 `unchanged` 加进 `SEED_LABELS` → `test_ac_301` 立刻变红 |
| T195 | `pytest test_impact_traverse.py -v` | ✅ | **22 passed** | AC-302~309 + 来源不加权 + 跨版本边不参与 + 钳制边界 |
| T195 | `pytest tests/incremental tests/baselines` | ✅ | **639 passed** | 干净库串行，零回归（T194 的 617 + 本期 22） |
| T195 | 后端全量 | ✅ | **1871 passed / 99 deselected / exit 0** | 基线 1849 + 本期 22；变异测试：① 放开 pending 边 → AC-305 红；② 去掉 visited 断环 → 环路 + 自环 2 条红 |
| T196 | `pytest test_impact_entities.py -v` | ✅ | **16 passed** | AC-310~312 + 通道 A 优先 + 跨版本 / 归档 / 手工实体过滤 + `scan_impact` 端到端 |
| T196 | `pytest tests/incremental tests/baselines` | ✅ | **655 passed** | 干净库串行，零回归（T195 的 639 + 本期 16） |
| T196 | 后端全量 | ✅ | **1887 passed / 99 deselected / exit 0** | 基线 1871 + 本期 16；变异测试：① 去掉 `source_version_id` 过滤 → 跨版本用例红；② 通道 A 标成 fallback → AC-311 + AC-310 红 |
| T197 | `pytest test_impact_api.py -v` | ✅ | **20 passed** | AC-313（6 个端点全覆盖）+ 扫描契约 + `max_hops` 三档钳制 + `chapter_ids` 非法值忽略 + 不落库 + 清单独立分页 + 草稿 4 端点 CRUD + 权限矩阵 |
| T197 | `pytest tests/incremental tests/baselines` | ✅ | **675 passed** | 干净库串行，零回归（T196 的 655 + 本期 20） |
| T197 | 后端全量 | ✅ | **1907 passed / 99 deselected / exit 0** | 基线 1887 + 本期 20；变异测试：① 摘掉访客拦截 → AC-313 + 权限矩阵 2 条红；② 摘掉 `max_hops` 钳制 → 钳制用例红；③ 清单放开 `unchanged` → 过滤用例红 |
| T198 | `pytest test_impact_review.py -v` | ✅ | **17 passed** | AC-314（标签 + **映射行**）+ AC-323（间接溯源 + 零迁移）+ 非法标签 400 + 归档跳过 + 重复 409 + 不创建实体 + 审计 + 权限 |
| T198 | `pytest tests/incremental tests/baselines` | ✅ | **692 passed** | 干净库串行，零回归（T197 的 675 + 本期 17） |
| T198 | 后端全量 | ✅ | **1924 passed / 99 deselected / exit 0** | 基线 1907 + 本期 17；变异测试：① 绕过 `write_labels` 自建标签（游离标签）→ 7 条红；② 吞掉 `skipped_missing` → 2 条红；③ 放开标签校验 → 2 条红（产出段抛 `ValueError` 而非 400） |
| T199 | `pytest test_impact_settle.py -v` | ✅ | **12 passed** | AC-315（结论 `archived` + 标签 `cleared`，**行数都不变**）+ 人工标签不受影响 + 草稿不受影响 + 只清本轮 + 审计 + 幂等 + 权限矩阵 + 结清后清单/种子为空 |
| T199 | `pytest tests/incremental tests/baselines` | ✅ | **704 passed** | 干净库串行，零回归（T198 的 692 + 本期 12） |
| T199 | 后端全量 | ✅ | **1936 passed / 99 deselected / exit 0** | 基线 1924 + 本期 12；变异测试：① 去掉 `analysis_id` 过滤 → 「只清本轮」用例红（**首轮未被抓住，补强用例后抓住，见 §6 第 24 条**）；② 物理删除结论行 → 「行数不变」用例红；③ `clear_reason` 改成 `misjudged` → 清除原因断言红 |
| T200 | `npm run build && npm run lint` | ✅ | **build 通过；lint 36 warnings / 0 errors** | 8 个 API 函数 + 12 个类型 + 6 个枚举映射 + 4 个渲染函数 + 5 个错误码文案；**warnings 数与基线一致**（未增加） |
| T200 | `python scripts/check_frontend_contract.py` | ✅ | **12 组字段 + 8 个路径全一致 / exit 0** | 新增核对脚本：前后端字段名与端点路径机器比对；变异测试（前端多字段 / 路径写错）均准确报红 |
| T201 | `npm run build && npm run lint` | ✅ | **build 通过；lint 36 warnings / 0 errors** | 新建 `ChapterPicker.tsx` + `NewDraftPanel.tsx`；warnings 与基线一致（首版多出 2 条 `react(set-state-in-effect)`，已改掉，见 §6 第 29 条） |
| T201 | 编译变异测试（未引用文件是否被 `tsc` 检查） | ✅ | **`error TS2339: Property 'not_exist_field' does not exist on type 'Chapter'`** | 两个组件此刻还没被任何页面引用，存在「`tsc` 跳过未引用文件」的风险；故意写错一个字段名确认能报红，恢复后转绿 |
| T202 | `npm run build && npm run lint` | ✅ | **build 通过；lint 36 warnings / 0 errors** | 新建 `IncrementalImpactPanel.tsx` + `ImpactEntityTable.tsx`；抽屉改 Tabs（访客不渲染 Tab2）；变更实体清单独立分页（页大小可切）；warnings 与基线一致 |
| T202 | 编译变异测试（新组件是否进编译图） | ✅ | **`error TS2339: Property 'not_exist_field' does not exist on type 'IncrementalImpactResult'`** | 故意把 `setData(scan)` 改成 `setData(scan.not_exist_field)` 确认报红，恢复后转绿——证明两个新组件确实被 `tsc` 检查（已被抽屉引用） |
| T203 | `scripts/dev_check.py` + e2e 库迁移 | ✅ | head `0034`；e2e 库 `0032 → 0034` | e2e 库原先落后两版，`dev_check` 直接 `[FAIL]` 拦下；升级后自检通过 |
| T203 | `pytest -m "not e2e"`（干净库，串行） | ✅ | **1939 passed / 105 deselected / exit 0**（551.53s） | 基线 1768 + 13 期 171（168 单测 + 3 审计覆盖） |
| T203 | `scripts/run_e2e.py` | ✅ | **105 passed / exit 0**（376.64s） | 基线 99 + 本期 6；首轮 1 红（折叠项未展开），修断言后全绿 |
| T203 | `npm run build && npm run lint` | ✅ | **build 通过；lint 36 warnings / 0 errors** | 结清卡片 + 新增 6 条 e2e；warnings 与基线一致 |
| T203 | 变异测试（结清限管理员） | ✅ | **红 → 绿** | 去掉 `canManage ? … : null` → `test_settle_entry_hidden_for_member_ui` 红；恢复后绿。**首版断言钉在异步按钮上是假绿**，改钉同步容器后才失效（见 §6 第 38 条） |

---

## 6. 实施中调整的地方

> 与本计划的偏差，写清原因。**这是收官总结的素材。**
> 执行时逐条回填。

| # | 计划说 | 实际做成 | 原因 |
|---|---|---|---|
| 1 | 4 处 head 断言在 **T193** 一次性从 `"0032"` 改成 `"0034"`（spec §7.1 第 3 条） | **T188 先改成 `"0033"`，T193 再改成 `"0034"`** | 迁移 `0033` 一落地 head 就是 `0033`；若等到 T193 才改，T188 的提交里这 4 个断言必然变红，违反「每个 Task 单独跑绿」。分两步改符合同一纪律，断言强度不变 |
| 2 | 迁移列注释由迁移脚本承载即可 | 迁移与 ORM **双向对齐同一条注释** | 既有表存在「迁移没写 / ORM 写了」的历史漂移，`alembic check` 本就报一堆既有条目；新表两侧注释一致后，`alembic check` 输出里 `baseline_new_drafts` **零条目**，不给仓库新增漂移 |
| 3 | T198 一次性新增 5 个错误码（含 `NewDraftNotFound` / `NewDraftNotEditable`） | **T189 先加这两个**，T198 再加剩余 3 个（`GuestNotAllowed` / `InvalidImpactReview` / `NewDraftDuplicate`） | T189 的编辑与丢弃约束立刻要用这两个码；若等 T198 才加，T189 的用例无法断言 404/409。T198 仍然只负责接口层的 3 个，总数不变 |
| 4 | spec §5.4「skip 流程：… → 审计 → commit」 | **skip 不写审计** | spec §2.1 / §7.2 第 11 条 / T203 三处都只登记**三个**新 action（`incremental.impact.review` / `incremental.impact.settle` / `baseline.new_draft.adopt`），且丢弃与前端「忽略」同性质（§3.4「忽略不落库」）。若要给 skip 单独记审计，需把 action 增到 4 个并同步登记 `SCENARIOS`——**留待用户裁决** |
| 5 | spec §5.4「`source_chapter_id` 校验：章节必须属于该草稿的 `document_version_id`」 | 口径**不变**（严格相等），但补了一条「**同一份文档的另一个版本**」的用例 | 用户 2026-12-03 拍板：「只接受文档的一个版本，在文档界面只允许一个版本生效，其他版本作废，**在源头处严格控制**」。`document_versions` 的 `uk_versions_active`（`IF(status='active', document_id, NULL)`）已经保证「每份文档最多一个生效版本」，激活新版时旧版自动 `archived`，已生效版本不可作废。所以「同文档跨版本」= 跨「生效/归档」，与跨文档一样拒绝。原用例只用两个不同文档造数，漏了用户真正关心的场景，已补 |
| 6 | spec §5.4 采纳流程「复用 `apply.write_labels` 写 `baseline_labels` + `incremental_labels` 映射」 | **只写 `baseline_labels`**（带 `source_analysis_id`），**不写**映射；快照仍复用 `apply.resolve_revision` | 实现时发现硬冲突：`write_labels` 第 322 行显式拒绝非 changed/affected，`incremental_labels.label_type` 的 CHECK 也只允许这两个值 —— 写 `new` 要么报错、要么要加第三个迁移（超期）。更关键的是**语义**：写了映射，重跑分析的 `clear_previous` 会把人工采纳的标签当成「上轮自动产出」清掉。04 期人工打标本就是「有标签行、无映射行」，本路径与它同构。用户 2026-12-03 拍板「只写 baseline_labels」 |
| 7 | T191 产出「4 个文件」，只改 `test_discards.py` 一处 `new` 断言（spec §7.1 第 1 条） | **7 个文件**：额外改 `test_match_guard.py` / `test_llm_json_fallback.py` / `test_conclusion_target_name.py` 三处 | 实跑发现 3 个测试函数**隐式依赖**「`new` 进 `discarded`」：`test_new_label_still_wins_over_guards`、`test_ac_120_first_pass_discards_still_work`（已更名 `…judgement_still_works`）、`test_ac_288_discarded_rows_carry_target_name` 的造数。均**先停下报备、经用户同意**后按最小改法同步（意图不变，只改「进草稿」这一事实）。因断言与实现必须同提交才跑绿，本 Task 单提交 7 文件，**超出「单个 Task ≤ 5 文件」**，属同因连带、无法拆分（拆开必有红提交） |
| 8 | T191 只写「`suspected_target_*` + 章节」 | 草稿**同时**带 `entity_type` / `name` / `description`（取基线索引当前值）、`confidence` / `rationale` | `baseline_new_drafts.name` 是 NOT NULL，`create_draft` 的 payload 必须有名字；模型不返回名字，而 `new` 的 `target_id` 指向**已存在**实体，索引里正好有当前名称与描述——取它比留空更利于人工判断是否采纳 |
| 9 | T192 只说「同时产草稿对象」，没说去重口径 | 草稿**按名字去重**（同名只一条，理由保留第一条）+ **重跑不重复建** | 两个坑：① 冲突队列里同名新增本来就只留一条，草稿列表里出现两条会让用户以为有两个新实体，采纳第二条还会撞 `NEW_DRAFT_DUPLICATE`；② 草稿行**不许物理删除**（本期红线），而第二遍重跑会清掉旧的裁决 / 冲突（`_clear_second_pass_rows`），若不按名字去重，每次重跑都会多出一条同名草稿要用户重复决策 |
| 10 | T193 迁移的 upgrade 用 `op.drop_constraint(uk_iconclusions_unique, type_="unique")`（spec §4.2 伪代码） | 改用 **`op.drop_index`** | 实测：原键是 `0013` 用 `create_index(unique=True)` 建的**唯一索引**（`SHOW CREATE TABLE` 里是 `UNIQUE KEY`），不是 unique constraint。MySQL 8.0.46 上两种都能删（都转译成 `DROP INDEX`），但 `drop_index` 与建它的 `create_index` 是**同源操作**，不依赖「唯一索引能否当 constraint 删」这个方言细节 |
| 11 | T193 迁移只写 `alter_column(nullable=False)` | 两处 `alter_column` **都重复给 `comment`** | 实测踩到：MySQL 的 `MODIFY COLUMN` 会把**未显式指定**的属性全部重置——第 ① 步 `add_column` 设的列注释被这一句清成空串，`alembic check` 随即报 `modify_comment` 漂移。与 T188「迁移与 ORM 注释逐字对齐」同一口径，本期新增项必须零漂移 |
| 12 | spec §7.1 第 3 条列了「5 处 head 断言」，tasks.md 正文只列了 4 个文件 | **5 处全改**（补上 T188 新建的 `test_new_drafts_migration.py`） | spec §7.1 的表格里本来就写了 5 处（含「新增 `test_new_drafts_migration.py`」），是 tasks.md 的文件清单漏了一处。首次全量回归因此红了 1 条（`test_migration_head_is_0033`），补改后 1832 全绿。**教训**：spec 已声明的清单要**逐条对**，不能凭印象数 |
| 13 | T193 只要求「跑 alembic 往返」，没有结构复核手段 | **新增通用脚本 `scripts/check_migration.py`** + 验证约定 §3.6「迁移改写铁律」 | T193 实际踩了两个坑：① 渲染 DDL 的探针**误连业务库真执行**，把 `uk_iconclusions_unique` 删了（报 1091）；② `alter_column` 重置了列注释（静默漂移）。两者都不是「跑通迁移」能发现的，必须有**结构层**的复核。脚本按「列 / 索引名 / 新表」三种粒度匹配，只报本次目标的漂移——既有历史漂移（`chapter_title` 等）不误报，也不需要维护基线清单。已做变异测试（改坏注释 → 准确报红 → 恢复后转绿） |
| 14 | T194 的 `_seed_chapters` 签名是 `(session, *, project_id, analysis_id, manual_chapter_ids, include_history)` | 改为 `(session, *, analysis, manual_chapter_ids=(), include_history=False)` | 种子提取需要 `document_version_id`（校验章节归属、查历史通道）和 `project_id`，两者都在 `analysis` 上。传 id 出去再查一遍不但多一次查询，还多一个「调用方可能传错 project_id」的失败面。T197 接口层本来就会先加载 `analysis`，直接传对象最自然 |
| 15 | T195 的 `traverse(adjacency, seeds, max_hops)` | 增加可选形参 **`titles: dict[int, str] \| None = None`** | 路径要填 `from_chapter_title` / `to_chapter_title`，而**波及章节的标题**只能查 `document_chapters` 拿。`traverse` 是纯函数（不碰 session），标题查询是调用方的责任——初版实现曾在 `traverse` 里放了个「占位函数」去查库，那是坏设计（纯函数被破坏 + 占位函数迟早忘删）。改成调用方预查整个版本的章节、一次查完传进来：不破坏纯函数，且只有一次查询 |
| 16 | T196 要求「实现时先查真实数据 `source_version_id` 的 NULL 分布，再定『NULL 时是否不过滤』」（plan 假设 A1） | **实跑三个库核对后，强制 `source_version_id == version_id`** | 核对结果（2026-12-04）：`aitest_copilot_v2` 的 `baseline_functions` 59 行 / `baseline_feature_points` 57 行里，`source_chapter_id IS NOT NULL` 的行**全部**有 `source_version_id`（`ch_and_null_ver = 0`）；`aitest_copilot_e2e` 同样为 0。成因：**手工建的实体（`source_method=NULL`）两个溯源列都是空的，有章节归属的（`baseline_reverse` 文档推导）必然有版本**。所以「NULL 时不过滤」这条备选口径**在本期数据下没有实际差异**——但仍按**强制等于**实现（口径更严，跨版本串味本就该挡住）。已把核对结论写进 `resolve_entities` 的 docstring |
| 17 | T196 的 `resolve_entities(session, *, project_id, version_id, chapter_ids, path_by_chapter)` | 改为 `(session, *, analysis, paths, seeds, titles=None)` | ① `project_id` / `version_id` 都在 `analysis` 上，传出去再查一遍多一次查询还多一个传错的口子；② `chapter_ids` 不由调用方给——**章节集合 = 种子 ∪ 波及章节**，由函数自己从 `paths` + `seeds` 推出来，给了就有「传漏了导致漏实体」的风险；③ `path_by_chapter`（最佳路径映射）由函数自己从 `paths` 里算（同一章节取最高 `path_confidence` 那条），传进来是重复数据源 |
| 18 | T196 的通道 B 用 `outerjoin` 一次查功能 + 功能点 | 同上，但**归档功能点的过滤放在 JOIN 条件里** | `outerjoin` 之后 `WHERE` 里的 `status='active'` 管不到由「功能命中」带出来的功能点行（那是 NULL 扩展行）。把 `BaselineFeaturePoint.status == 'active'` 放进 `ON` 条件里，归档功能点根本不会进结果集——放 `WHERE` 会漏 |
| 19 | T197 产出 4 个文件：新建 `impact_router.py` / 改 `schemas.py` / 改 `main.py` / 新建测试；`GuestNotAllowed` 等 5 个错误码**T198 才加** | 实际 **6 个文件**：额外**改 `app/common/errors.py`（只加 `GuestNotAllowed`）** 与 **改 `app/incremental/service.py`（`_load_analysis` 公开为 `load_analysis` + 新增 `list_changed_entities`）** | ① T197 的路由已经 import `GuestNotAllowed`，按 §6 第 3 条的同一逻辑（「用到就该有」）提前加，**T198 只负责剩余 4 个**（`InvalidImpactReview` / `NewDraftNotFound` / `NewDraftNotEditable` / `NewDraftDuplicate` 里尚未加的）；② 「变更实体清单」端点的数据源是 `incremental_conclusions`，而 `service.py` 里没有对应函数——放在路由里现写 SQL 会让「只读清单」和 `list_conclusions` 的口径（目标名读时联表、分页信封）各写一份、迟早漂移，故下沉到服务层；③ 跨模块调私有 `_load_analysis` 不是好口径，公开化并保留原函数体（既有 8 处调用点同步改名，行为零变化） |
| 20 | T197 的测试清单写「契约 + 分页 + 权限矩阵 + 访客 403」 | 额外断言「`GET /impact` **不写任何表**」与「`max_hops` 三档钳制（0→1 / 99→3 / 2→2）」 | 前者是 plan §5 红线 16（扩散结果不落库）的接口层证据——引擎层只证明「返回的对象对」，接口层要证明「HTTP 调用前后四张表行数不变」；后者 spec §5.2 明确「钳制在 1~3（超出取边界值，不报错）」，只测一个越界值测不出「两端都钳」 |
| 21 | T198 的 `errors.py` 要加 5 个错误码（`GuestNotAllowed` / `InvalidImpactReview` / `NewDraftNotFound` / `NewDraftNotEditable` / `NewDraftDuplicate`） | 实际只加 **1 个**（`InvalidImpactReview`） | 另 4 个在 T189 / T197 已经加好了（§6 第 3、19 条已登记提前加的理由）。T198 的「5 个」是**按 tasks 原始清单写的**，与实际状态脱节——照单全收会变成「重复定义同名类」 |
| 22 | T198 的 `review_entities` 签名是 `(session, *, project_id, analysis, actor, items)` | 同上，但**目标名服务端现查**（不采信前端传的 `target_name`） | `apply.LabelableTarget.target_name` 只用于两处：`DuplicateLabel` 的错误文案（「「<名字>」在同一快照下已有同类型生效标签」）与排查。让前端传什么就显示什么，等于让请求体决定服务端文案——**服务端现查一次更稳**（多一次联表查询，换掉一个不可信输入源） |
| 23 | T198 的测试清单写 6 项 | 实际 **9 项**（17 条用例） | 额外补了：① 「评审回写**不创建实体**」——spec §3.11 反复强调「两条路径不得混用」，不测就可能混进去（误建实体 → 基线被灌入重复实体）；② 「功能 active 但**所属模块已归档**」也要跳过——`_valid_target_ids` 的口径比「功能自己归档」更严，只测前者测不出；③ 「AC-323 的**零迁移**面」——断言 `baseline_labels` 表**没有** `source_document_id` 列，防止将来有人「顺手加一列」把间接溯源变成两份数据源 |
| 24 | T199 的测试清单写「只清有 `incremental_labels` 映射的标签」 | 拆成**三条**独立断言（人工标签 / 别的分析的标签 / 别的分析的结论） | **首轮变异测试暴露了盲区**：把 `IncrementalLabel.analysis_id = analysis.id` 这个过滤去掉后，用例**全绿**——因为「人工标签」本来就没有映射行，JOIN 本身就排除了它，测不出「过滤缺失」。真正的风险是**别的分析回写的标签**（它有映射行，只是 `analysis_id` 不同）会被误清。已补 `test_settle_only_affects_own_analysis`（让另一个分析也评审回写一条，再断言它的标签仍 `active`），补强后变异立刻转红。**教训**：「有映射」与「是本轮的映射」是两个条件，只测前者测不出后者 |
| 25 | T199 产出 3 个文件 | 实际 **4 个文件**（多改 `app/incremental/schemas.py`） | `ImpactSettleOut`（`analysis_id` / `settled_at` / 两个计数）是结清端点的响应体，属于既有 schema 文件的**新增**，按本期「不改既有 schema、只补新的」口径加在同一处。**零既有 schema 改动** |
| 26 | T199 的「结清限管理员」写「后端 `ensure_admin` 鉴权」 | 用 `permissions.ensure_writable_project` + `permissions.ensure_admin` **两个** | 只调 `ensure_admin` 的话，**归档项目**会返回 403 `NOT_PROJECT_ADMIN` 而不是 409 `PROJECT_ARCHIVED`——与全项目「先判归档再判角色」的固定顺序不一致。`app/baselines/service.py:clear_label` 内部也是这两个都调（`:1384-1385`），照抄它的顺序 |
| 27 | T200 产出 3 个文件 | 实际 **4 个文件**（新增 `scripts/check_frontend_contract.py`） | 前端类型是**手写**的、后端 schema 是 Pydantic 定义的——两边各写一份，字段名对不上要等运行时才发现（前端拿到 `undefined`）。TypeScript 编译**查不出**这个（类型是本地声明的）。加一个机器比对脚本，把「后端 schema 字段集 ↔ 前端 TS 接口字段集」与「前端调用的路径 ↔ 后端实际注册的端点」两件事变成**可复现的检查**。与 T193 的 `scripts/check_migration.py` 同一思路：结构层的漂移要在结构层查 |
| 28 | T200 的路径常量写「`IMPACT` / `NEW_DRAFTS`（参照 `INCREMENTAL` 在 :1203 的写法）」 | 额外加了 `NEW_DRAFTS` 常量，且 `IMPACT` / `NEW_DRAFTS` **复用** `INCREMENTAL` | 前缀 `/projects/{id}/incremental` 在 `INCREMENTAL` 里已经定义过；再写一遍就是**第二份**前缀常量，改一处漏一处。后端那侧也是同一个 `router = APIRouter(prefix="/api/projects/{project_id}/incremental")`——前后端各自只留**一个**前缀出处 |
| 29 | T201 未提加载态的写法 | `loading` 初值设 `true`，effect 内**只在 `await` 之后** `setState` | 首版在 effect 开头同步 `setLoading(true)` / `setError(null)`，立刻新增 2 条 `react(set-state-in-effect)` warning（基线 36 → 38）。任务要求「warnings 不增加」，故改成：初值即 `true`（挂载后必然要拉一次），effect 体只发起异步请求，所有 `setState` 都在 `await` 之后。**后人把初值改回 `false` 会立刻把 warning 带回来** |
| 30 | T201 核对点写「空态文案与 spec **§7.4** 逐字一致」 | 按 **§6.4** 的文案实现：「本次分析未识别出新增基线实体。」 | §7.4 是**波及分析面板**的三条空态（无变更种子 / 无基线资产 / 扫描无波及结果，T202 才用）；草稿面板的空态在 §6.4 明确写着「本次分析未识别出新增基线实体。」。tasks 这里引错了章节号，实现按**语义正确**的那条走 |
| 31 | T201 只要求「批量采纳 / 批量丢弃」 | 批量采纳**要求所选草稿同类型**（混合类型提示分批），且逐条调 `adopt` 接口 | 后端没有批量采纳端点（`adopt` 一次一条）；不同类型要选不同父级（功能→模块 / 功能点→功能），一个弹窗只能放一个父级选择器。混着提交必然一半失败，不如在入口就拦住并说明。逐条调时**一条失败不影响其余**，最后汇总「成功 N 条 / 失败 M 条」 |
| 32 | T202 产出 **3 个文件** | 实际 **5 个文件**：额外改 `ProjectIncrementalTab.tsx`（透传 `isGuest`）+ `ProjectDetailPage.tsx`（算出 `isGuest={!canWrite}`） | 抽屉拿不到「访客」身份：`ProjectIncrementalTab` 只收到 `canWrite={canManage}`（管理员为 true），**普通成员也是 false**，无法区分「成员」与「访客」。后端对访客在 6 个波及分析端点一律 403 `GUEST_NOT_ALLOWED`，前端必须在渲染前就知道访客身份，否则一打开抽屉就收到 403 报错。故由 `ProjectDetailPage` 把 `isGuest={!canWrite}`（那里的 `canWrite` = 管理员或成员）透传到抽屉：成员照常看 Tab2，仅访客隐藏。仍在「单 Task ≤ 5 文件」红线内 |
| 33 | T202 只说「访客不渲染 Tab2」 | Tab1 的「本次变更实体清单 + 待处理新增草稿」对访客**也隐藏**（换成一行权限说明文字） | 这两个区块的数据源 `GET changed-entities` / `GET new-drafts` 同样对访客 403。只藏 Tab2 会让访客一打开抽屉就吃到两个报错 toast。隐藏 + 说明权限边界，比「能点但报错」更符合 spec §3.6 的访客定位 |
| 34 | spec §7.4 要求「先判基线资产、再判种子」，但 `/impact` 响应里没有「项目有没有基线资产」字段 | 面板启动时并行调 `listBaselineFunctions(projectId, {status:'active', page_size:1})`，`total === 0` 即「无基线资产」 | 给 `/impact` 加字段要改既有响应体（本期口径是**新增不改既有**）；复用既有的只读列表接口、只取 `total` 代价最小，也不用新端点。三档空态的判定顺序与 §7.4 备注一致 |
| 35 | T202 未写手动种子章节的生效时机 | 勾选章节 / 改跳数 / 改「含历史分析」后**立即重扫**；`loading` 在**事件处理器**里置位，effect 只发起异步请求 | effect 体内同步 `setState` 会触发 `react(set-state-in-effect)`（与 §6 第 29 条同因）。首版把 `seeds = data?.seeds ?? []` 直接给 `useMemo` 当依赖，又多出 1 条 `react-hooks(exhaustive-deps)`（「changes every render」）——改成 `useMemo(() => data?.seeds ?? [], [data])` 后 warnings 回到 36 |
| 36 | T203 产出 **5 个文件** | 实际 **6 个**（多改 `tests/e2e/support.py`） | 造数与清理都落在 support.py：① `cleanup_e2e_data` **必须显式删 `baseline_new_drafts`**——删分析记录时外键检查是关的（`ON DELETE CASCADE` 不生效），不补 e2e 库会越跑越大；② 新增 `seed_impact_rows` / `seed_new_draft` / `conclusion_status_counts` / `function_source_method` / `label_source_analysis` 五个造数与断言辅助。与 T191「同因连带、无法拆分」同一处理，仍属收官 Task |
| 37 | T203 只说「按钮 + Popconfirm」，没写「结清哪一轮」 | 卡片自动取**最近一条 `succeeded` / `partial`** 的分析，并在卡片上写明「分析 #id · 文档 · V版本」 | `settle` 必须带 `analysis_id`，而基线管理页没有「当前分析」上下文。自动取最近一条 + 明示编号，比让用户在下拉里翻历史更直接；没有可结清的分析时**整个卡片不挂载**（连请求都不发） |
| 38 | T203 只写「非管理员不渲染」 | 外面再包一层**同步渲染**的 `incremental-settle-section` 容器，e2e 断言**容器**而不是按钮 | 首版 e2e 断言 `baseline-settle-btn`：卡片内部要异步拉分析列表，断言瞬间 `loading=true` 渲染成 `null`，`count=0` **恒成立**——变异测试（去掉 `canManage`）**没抓住**。容器是同步渲染的，权限回归必红（§8.3 已写进收官总结） |
| 39 | T203 e2e 写「链路区渲染」 | 必须先**展开**折叠项，再断言逐跳明细（边类型 / 置信度 / 理由） | `rc-collapse` 非活动面板**不渲染子节点**：`引用 / 0.85` 在展开前根本不在 DOM 里（首轮 e2e 就是这么红的）。展开用 `paths.get_by_role("button").first.click()`，不碰 antd 内部类名 |
| 40 | T203 收官要求「warnings 不增加」 | `seeds` / `paths` / `entities` 用 `useMemo(() => data?.x ?? [], [data])` 包一层；`loading` 初值 `true`、只在 `await` 之后 `setState` | 与 §6 第 29 / 35 条同因的两处新写法：`?? []` 每次渲染都是新数组会报 `exhaustive-deps`；effect 体内同步 setState 会报 `set-state-in-effect`。全程稳定 36 |
