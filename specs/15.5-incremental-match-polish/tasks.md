# 15.5 期 · 增量分析「精准比对」体验补全 · 任务拆分（tasks）

> 配套 `spec.md`（范围与 AC-399 ~ AC-432）、`plan.md`（技术方案）。
> **执行约定**：引用 `specs/验证约定.md`（不重复展开）。铁律逐条遵守，尤其 §2 DoD、§3.5 全量命令、§3.6 迁移改写、§3.7 / §3.8 校验与丢弃类逻辑、§4 Playwright 约定。

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 迁移 head（本期开始前） | **0038** |
| 本期目标 head | **`0040`**（`0039` 两列；`0040` Prompt 升版）——**已达**（T255 落库，五库齐平） |
| 任务号区间 | **T247 ~ T258**（15 期收尾 T246） |
| AC 区间 | **AC-399 ~ AC-432**（15 期收尾 AC-398；AC-430~432 为评审追加） |
| 后端全量基线 | **2783 passed / 0 failed**（15.5 hotfix 实跑，2026-12-16，**零红**）—— **15.5 期最终基线**（T255 的 2751 → T257 的 2779 → hotfix 的 2783） |
| e2e 基线 | **120 passed / 2 failed**（2 条为已知存量红：`ac_31_lifecycle` / `ac_33_34_archived`） |
| 前端基线 | `npm run build` 零报错；`npm run lint` **33 warnings / 0 errors**（T244 后），本期**零新增** |
| 契约脚本基线 | `EXPECTED_ENDPOINTS = 16`、`EXPECTED_PAIRS = 25`（本期改为 **19 / 31**：PAIRS +4、PAGE_PAIRS +2）——**T257 已把「预期红 1 处」消除**（前端 `MatchEntityDetail` 补了三字段），锚点仍是 16 / 25，**属 T258** |
| 轮询上限 | **60 分钟 = 3_600_000ms**（算式见 spec §8；T247 用单测锁死该值） |
| 干净库 | `aitest_copilot_clean`（全量回归必须用它） |
| e2e 库 | `aitest_copilot_e2e`（`scripts/run_e2e.py` 自动处理） |

### 0.1 本期总红线（每个 Task 都要守）

| # | 红线 | 怎么验 |
|---|---|---|
| R1 | 旧链路 3 个路由文件零改动 | `git diff --stat app/incremental/{router,impact_router,links_router}.py` 为空 |
| R2 | 4 张旧结果表零改动 | `git diff app/models/incremental.py` 只含 `context_text` |
| R3 | `matcher.py` **L2 词表与判定顺序**零改动（**允许** `run_match` 去掉 5 个留痕参数这一处签名改动，P0-3）——**⚠️ 15.5 hotfix 破例**（见 §6 hotfix #1） | `git diff -U0 app/incremental/matcher.py`：改动行只落在 `run_match` 形参与 `record_run` 调用段；`evaluate_entity` / 三张词表的 diff 为空。**破例范围**：护栏 ③「约束词强制 modify」的行为（改判 → 仅提示）**改了**；**三张 L2 词表与判定顺序仍零改动** |
| R4 | 写路径零改动（`apply.py` / `new_drafts.py`） | `git diff` 为空 |
| R5 | 错误码零新增 | `git diff app/common/errors.py` 为空 |
| R6 | 进度模块零改动 | `git diff app/common/progress.py` 为空 |
| R7 | 旧前端组件零改动 | `git diff --stat web/src/pages/ProjectIncremental*.tsx` 为空 |
| R8 | 既有 testid 不改名 | `git diff web/src/pages/Match*.tsx` 里无 `data-testid` 重命名 |
| R9 | `GET /analyses` 后端零改动 | `git diff app/incremental/service.py` 中 `list_analyses` 函数体无改动 |
| R10 | 不物理删除行 | 全量 diff 无 `DELETE FROM` |
| R11 | 零新增 npm 依赖 | `git diff web/package.json` 为空 |
| R12 | 单任务改动文件数 ≤ 5 | 逐提交 `git diff --stat` 核对 |
| R13 | 累加视图只读 | e2e 断言行复选框 disabled + 【应用变更】disabled |
| R14 | 清洗不删行（`lines` 只读） | 单测断言「被清洗行的上下文仍出现在邻行实体的 `raw_context`」 |
| R15 | Prompt 前缀 `[MATCH_SYSTEM]` 逐字不变 | parity 用例 + `git diff migrations/versions/0040*` 里前缀字面量可见 |
| R16 | **Tab ② 不接入聚合逻辑**（N11） | `git diff web/src/pages/MatchNewDraftPanel.tsx` 无 `aggregate` 字样，只含详情按钮 / 描述回显 / 提示条 |
| R17 | `GET /scope-tree` 响应零字段新增 | `git diff -U0 app/incremental/schemas.py` 中 `MatchScopeTreeOut` / `MatchScopeStatsOut` 无改动 |

---

## 1. 执行约定

引用 `specs/验证约定.md`。**六条最常踩的**：

1. 后端全量**必须串行**（`-n auto` → Deadlock / SAVEPOINT 不存在）；
2. 全量命令**不加 `-q`**（`addopts` 已含 `-q`，重复会吞统计行）；
3. 改迁移必跑 `scripts/check_migrations.py`（静态）+ `scripts/check_migration.py`（结构）+ 往返；
4. **任何连库的命令先显式设 `$env:DB_DSN`**（不设 = 默认连远程库，见 §3.5 铁律四）；
5. **连库的迁移命令必须串行**（两条 `--column` 并行会撞 DDL，见 §3.6 铁律六）；
6. 判定「存量红还是本期引入」用 **`git stash` 复核**（见 §3.5 存量红判定口径）。

> **2026-12-15 更新**：本期踩的坑已全部固化进 `specs/验证约定.md`
> （新增「踩坑速查表」+ §3.5 铁律四 + §3.6 铁律六 / 七 + §4.3.1 + §4.4.1 + §4.4.2）。
> **下期开工前先读那张速查表**。

### 1.1 交付节奏（细颗粒度红线）

**每个 Task 完成后停下汇报并等待确认**，禁止一次性做完。每个 Task = 一个提交。

### 1.2 提交范围纪律

只提交**本次 Task 改动的文件**；工作区里属于其他任务或用户手写的未提交文件（`PROGRESS.md` 除外——T258 专管）一律留在工作区。

### 1.3 前台验证约定（本期沿用 15 期口径）

**三层验证，缺一不可**：

| 层 | 做什么 | 落在哪 |
|---|---|---|
| ① e2e 用例 | 断言写进 `tests/e2e/test_match_batch_view_ui.py` | 随 T247 / T250 / T252 / T257 逐步长出来 |
| ② 一次性截图核对 | 起环境跑完整链路，**逐张看截图** | `.screenshots/<任务号>/`，文件名含 AC 编号 |
| ③ 红线专项 | R13 只读、R8 testid、行高 ≤ 40px | 每个前端 Task 的「实跑核对点」 |

**② 的执行方式**：

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py --keep -k "match_batch_view"
# 端点：后端 8001 / 前端 5174；先过 dev_check.py --expect-db e2e
```

**e2e 专用的轮询上限注入（P0-5，机制唯一，禁止两套）**：生产代码只读 **URL 参数 `?pollTimeoutMs=`**，且仅 e2e / DEV 环境生效（缺省走常量 `3_600_000`）。用例里 `page.goto(url + "?pollTimeoutMs=60000")`。**不使用 `window.__MATCH_POLL_TIMEOUT__` 之类全局变量**。

**默认上限必须被单测锁死**：断言常量字面量 `3_600_000`（读源码或用例内导出值），否则「把 180s 改成 60min」这件事没有任何断言保护。

**造数登记**：会写库的验证先造隔离数据，**立即登记**「项目 ID / 批次 ID / 用途」并告知用户。
**收尾清场**：`incremental_match_results` / `baseline_new_drafts` 已在 `cleanup_e2e_data` 清单里，新增列不改变清理方式。

---

## 2. 任务拆分

### T247 · 前端：轮询 60 分钟 + 失败/超时不清空 + 【刷新结果】

**前置**：无（纯前端，可最先做）。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchAnalysisPanel.tsx` | 改：`PROGRESS_POLL_TIMEOUT` 180_000 → **3_600_000**；`finishRun` 失败分支**不调** `loadAnalysis`；轮询放弃分支删掉 `loadAnalysis`；新增 `refreshResults()` + 【刷新结果】按钮（`data-testid="match-refresh-btn"`）；轮询上限只支持 **URL 参数 `?pollTimeoutMs=`**（仅 e2e/DEV 生效）；`loadAnalysisWithRetry` 的 `expectedEntityCount` 由 `snapshot.completed` 改 `snapshot.total`（P2-1，且等值不等时**只做有限兜底、不报错**） |
| `tests/e2e/test_match_batch_view_ui.py` | **新建**：AC-399 / AC-400 / AC-401 |
| `tests/e2e/test_match_poll_timeout.py` | **新建**：断言默认常量字面量 `3_600_000`（读 `MatchAnalysisPanel.tsx` 源码或导出的常量） |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "ac_399 or ac_400 or ac_401"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 失败不覆盖 | route 拦截 `scope-progress` 返回 `failed` → 主表行数不变、**零** `scope-tree` / `match-results` 请求 |
| 放弃不覆盖 | 拦截 progress 连续 500 → 3 次后停止轮询、【刷新结果】可见且点击后只发 1 次结果请求 |
| 默认上限被锁死 | 常量单测断言 `3_600_000`（改回 180_000 / 1_800_000 必红） |
| 注入未到点 | `?pollTimeoutMs=60000` + 挂起 progress **30s** → 仍在轮询、**无**「进度不可用」红条 |
| 注入到点 | `?pollTimeoutMs=3000` + 挂起 progress **5s** → 出现「进度不可用」+【刷新结果】，且**不重载**结果 |

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 项目 → 增量分析（精准比对）→ 勾章节 → 【开始分析】→ 横幅进度 → 失败场景（route 注入）→ 看主表 |
| 截图 | `.screenshots/T247/`（`ac399-*.png` / `ac400-*.png` / `ac401-*.png`） |
| 断言哪几处 | ① 失败后主表行数与失败前一致 ② 统计条数字未归零 ③ 【刷新结果】按钮出现在按钮链中且不挤压其他按钮 ④ 进度区不残留红条 |

---

### T248 · 后端：运行状态落库 + 批次列表端点

**前置**：无（纯后端）。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/service.py` | 改：`create_match_analysis` → `status='pending'`；`prepare_scope_run` → `status='running'`；`run_scope_match_async._job` 提交后写 `succeeded/failed` + `finished_at` + `error_*`（新 session）；新增 `list_match_batches` |
| `app/incremental/match_router.py` | 改：新增 `GET /match-batches`（`document_version_id` / `baseline_revision_id` **可选**；信封 `{items,total,page,page_size}`） |
| `app/incremental/schemas.py` | 改：`MatchBatchOut`（字段 `active_count`，非 `entity_count`）/ `MatchBatchPageOut` |
| `tests/incremental/test_match_batches_api.py` | 新建：AC-404 ~ AC-408、AC-431（访客 403）、AC-432（跨项目 404 + 参数全不传正常返回） |
| `tests/incremental/test_match_api.py` | 改：2 条断言（spec §7.1 #1/#2，**改前先在汇报中说明**） |

> **提交拆分（评审 P2-3）**：本任务拆成 **T248.1**（只改上面 2 条既有断言，独立提交、独立说明）与 **T248.2**（状态机 + 端点 + 新用例）。避免「业务没写完先改测试」的审查口实，同时保持单任务 ≤5 文件。

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_batches_api.py tests/incremental/test_match_api.py -k "ac_404 or ac_405 or ac_406 or ac_407 or ac_408 or create_match_analysis"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 状态机 | 另一连接读到 `running`（证明请求线程已提交） |
| 失败落库 | 抛异常后 `status='failed'` + `error_message` 非空 + 该批次结果行 0 |
| 批次列表 | 只含匹配模板批次；`active_count` 与结果行数一致；信封含 `total/page/page_size` |
| 参数可选 | 不传 `document_version_id` / `baseline_revision_id` → 200 且返回该项目全部匹配批次（不报错） |
| 权限 | 访客 403 `GUEST_NOT_ALLOWED`；跨项目 `document_version_id` → 404 `DOCUMENT_NOT_FOUND` |
| MOCK 无网络 | 本任务全部用例走 `MockProvider`（补全在 T256 才接入） |

---

### T249 · 后端：累加视图端点

**前置**：T248（要批次状态与模板解析）。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/aggregate.py` | **新建**：`list_aggregate` / `aggregate_stats` / `resolve_match_template_id`；SQL 必须按 plan §2.2 的**三层**（范围不过滤 category → 排名 → 展示过滤） |
| `app/incremental/match_router.py` | 改：新增 `GET /match-aggregate`（信封 `{items,total,page,page_size}`） |
| `app/incremental/schemas.py` | 改：`MatchAggregateRowOut` / `MatchAggregateOut` / `MatchBatchTraceOut`（含 `source_document_version_id` / `source_document_version_label`） |
| `tests/incremental/test_match_aggregate_api.py` | 新建：AC-409 ~ AC-412、AC-415、AC-431 / AC-432 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_aggregate_api.py --junitxml=var/pytest-agg.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 去重取最新 | B1/B2 各一条 → 返回 1 行且字段=B2 |
| **最新是 new 时不出现在 items**（P0-1 关键） | B1=changed、B2=new → `items` 无该实体；`batches` 轨迹仍能看到 `B2 new`；`deduped_from` 含 B2 那一行 |
| 分页在展示过滤后 | 3 批 15 行（含 new）→ 代表行 `changed/affected` 的实体 7 个 → `total=7`、第 2 页 2 行 |
| 轨迹 | `batches` 升序、含 `analysis_id` / `category`，**含 new** |
| 统计一致 | `stats.deduped_count == total`；`deduped_from == scoped 原始行数` |
| 只读 | 查询前后结果行数与 `status` 不变 |
| 来源版本 | 每行带 `source_document_version_label`（`V{n}`），与批次所属版本一致 |
| 性能 | 单条窗口 SQL（断言无 N+1：可用 `session` 事件计数或直接审 SQL） |

---

### T250 · 前端：批次下拉 + 累加视图 + 两列 + 只读策略

**前置**：T248（批次列表）、T249（聚合）。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchAnalysisPanel.tsx` | 改：批次下拉 `match-batch-select`（**默认选最新 succeeded**，AC-430）、视图切换 `match-view-switch`、聚合范围标签、Tab ② 提示条 `match-aggregate-tip`、状态标签读 `batch.status`、抽屉 `analysis_id` 改用行自带值 |
| `web/src/pages/MatchEntityTable.tsx` | 改：新增【来源批次】【**来源版本**】两列 + `match-row-batch-{id}` / `match-row-version-{id}` / `match-go-batch-{id}`；只读态禁用复选框 |
| `web/src/api/index.ts` | 改：`fetchMatchBatches` / `fetchMatchAggregate` + `MatchBatch` / `MatchAggregateRow` 类型（含 `source_document_version_label`） |
| `tests/e2e/test_match_batch_view_ui.py` | 改：AC-402 / AC-403 / **AC-430** / AC-413 / AC-414 |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py   # 本任务先按旧锚点跑通，T258 再改锚点
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "ac_402 or ac_403 or ac_413 or ac_414"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 只读 | 累加视图行复选框 disabled；【应用变更】disabled + Tooltip 文案 |
| 默认批次 | 存在「最新 failed + 较早 succeeded」时，挂载选中 **succeeded** 那条并出数据（AC-430） |
| Tab ② 提示 | 累加视图下 `match-aggregate-tip` 可见，文案含「按批次」（N11） |
| 来源版本列 | 值形如 `V1.0`（来自 `document_versions.version_no`），不是文档名（D8） |
| 表头不折行 | 两列加入后表头仍单行（`scrollWidth > clientWidth` 允许横向滚动） |
| 行高 | ≤ 40px |
| 切批次 | 切回旧批次主表恢复旧行数 |

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 精准比对 → 造 2 个批次（3.1 / 3.2）→ 顶部切【累加视图】→ 看两列与统计 → 点「前往该批次」→ 切回【批次视图】 |
| 截图 | `.screenshots/T250/`（`ac402-*` / `ac403-*` / `ac413-*` / `ac414-*`） |
| 断言哪几处 | ① 两列内容可读（批次号 + `V{n}`）且 Tooltip 出轨迹（含 new） ② 累加视图【应用变更】置灰 ③ 切视图后左侧树不丢失勾选 ④ 未跑批次标签不是「已完成」 ⑤ Tab ② 顶部有「按批次」提示 |

---

### T251 · 后端：已分析章节端点

**前置**：T248（口径 B 依赖 `status`）。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/aggregate.py` | 改：`list_analyzed_chapters` |
| `app/incremental/match_router.py` | 改：新增 `GET /match-analyzed-chapters`（`document_version_id` **可选**；信封 `{items,total,page,page_size}`） |
| `app/incremental/schemas.py` | 改：`MatchAnalyzedChapterOut` / `MatchAnalyzedChapterPageOut` |
| `tests/incremental/test_match_analyzed_chapters_api.py` | 新建：AC-416 / AC-417 / AC-431（访客 403） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_analyzed_chapters_api.py -k "ac_416 or ac_417"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 口径 B | 失败批次的根章节**不返回** |
| 计数 | 同章 2 个成功批次 → `batch_count=2`、`last_analyzed_at` 取较晚 |
| 空态 | 无批次 → 200 + 空 items + `total=0` |
| 参数可选 | 不传 `document_version_id` → 200（不报错） |
| 信封 | 响应带 `total/page/page_size`（`page_size=len(items)`） |

---

### T252 · 前端：章节树「已分析」角标

**前置**：T251。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchChapterTree.tsx` | 改：节点角标 `match-analyzed-badge-{chapterId}` + 标题轻微置灰；勾选框不受影响 |
| `web/src/pages/MatchAnalysisPanel.tsx` | 改：拉 `analyzed-chapters` 并透传；批次切换后刷新角标 |
| `tests/e2e/test_match_batch_view_ui.py` | 改：AC-418 |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "ac_418"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 勾选不被角标劫持 | 点角标不改勾选（rc-tree 冒泡坑，15 期 T239 踩过） |
| 置灰不等于禁用 | 置灰节点勾选框可点且能发起分析 |
| 角标不挤压标题 | 长标题仍省略号截断、单行不折 |

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 精准比对 → 先跑 3.1 → 看左树 3.1 章节点角标 → 重新勾 3.1 → 再跑 → 角标变 ×2 |
| 截图 | `.screenshots/T252/`（`ac418-1x.png` / `ac418-2x.png`） |
| 断言哪几处 | ① 角标文案「已分析 ×N」 ② 标题置灰但可读 ③ 点角标勾选不变 ④ 扩散命中的章节**无**角标 |

---

### T253 · 迁移 `0039`：两列

**前置**：无（纯迁移，只加两列；真正写 `context_text` 的是 T254）。
**产出**

| 文件 | 动作 |
|---|---|
| `migrations/versions/0039_match_context_text.py` | **新建**：`incremental_match_results.context_text`（`MEDIUMTEXT` NULL，中文注释）；`baseline_new_drafts.source_match_result_id`（`BIGINT UNSIGNED` NULL，正文注明**不建外键**） |
| `app/models/incremental.py` | 改：`context_text` 列 |
| `app/models/baseline_new_drafts.py` | 改：`source_match_result_id` 列 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade 0038
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_match_results.context_text
.\.venv\Scripts\python.exe scripts\check_migration.py --column baseline_new_drafts.source_match_result_id
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 往返干净 | `upgrade → downgrade → upgrade` 无报错，head 回到 0039 |
| 注释在 | `SHOW CREATE TABLE` 两列都有中文注释 |
| 零漂移 | `check_migration.py` 两条都通过 |
| 不建外键 | `SHOW CREATE TABLE baseline_new_drafts` 无新 `CONSTRAINT` |

---

### T254 · 后端：清洗规则 + context 采集 + 落库

**前置**：T253。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/match_context.py` | 改：`NOISE_RULE_CODES` + 6 组常量 + `classify_noise(lines, index)` + `build_context` + 整章保守回退 + 命中计数 |
| `app/incremental/match_prompt.py` | 改：`RequirementEntity` 加 `context: str = ""`（默认值放末尾，向后兼容） |
| `app/incremental/service.py` | 改：`execute_match_run` 落 `context_text`（JSON 信封，**仅 `category='new'` 的行**）+ `stats.match_cleaned_count`；`materialize_new_drafts` 写 `source_match_result_id` |
| `tests/incremental/test_match_noise_and_context.py` | 新建：AC-419 ~ AC-424 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_noise_and_context.py -k "ac_419 or ac_420 or ac_421 or ac_422 or ac_423 or ac_424"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 6 条规则各 3 变体 | 参数化用例全绿 |
| `清单2如下：` | 返回 `CAPTION_NUMBERED`（规则 1 先判） |
| 反例不误杀 | `回收站列表`、无代码块的 `示例：`、隔 3 行的图注、长表头行 **都不清洗** |
| 保守回退 | 整章元信息 → 回退未清洗结果 + `WARNING` |
| 不删行（R14） | 被清洗行的文本仍出现在邻行实体的 `raw_context` |
| 表头补全 | 表格行的 `raw_context` 以 `【表头】` 开头 |
| 只写 new 行 | `changed/affected` 行的 `context_text` 为 `NULL`（P2-7） |
| 图注防误杀 | 邻接图片占位符但**不含图类关键词**的 `回收站列表` 不被清洗（AC-420 反例 ②） |

---

### T255 · 迁移 `0040`：Prompt 升版 + 对齐单测

**前置**：T254（规则码已定稿）。
**产出**

| 文件 | 动作 |
|---|---|
| `migrations/versions/0040_match_prompt_extract_rules.py` | **新建**：`UPDATE` 模板 `system_prompt`（追加【实体抽取口径】）+ `version_no 1→2`，更新后**断言**版本号；`downgrade` **先查当前 `version_no`，不是 2 就拒绝降级**（防止覆盖人工改过的 Prompt），再还原原文 + 断言 |
| `tests/incremental/test_match_prompt_alignment.py` | 新建：AC-425（**双向包含**）+ AC-429（迁移后正文与版本号） |

**验证命令**

> **本任务的完成判据 = AC-425 与 AC-429 同时绿**（两条缺一不算完成，汇报时必须贴出两条命令的输出）。

```powershell
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade 0039
.\.venv\Scripts\alembic.exe upgrade head

# AC-425：对齐单测（NOISE_RULE_CODES ↔ Prompt 关键词 双向包含）
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt_alignment.py -k "ac_425"

# AC-429：迁移升版（version_no 1→2 + system_prompt 含【实体抽取口径】）
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt_alignment.py -k "ac_429"

# 既有 Prompt 用例零回归（前缀 parity / 三段标题）
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt.py
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 版本号断言 | 迁移内 `assert` 生效（变异：注释掉断言后重跑应能发现「静默不更新」） |
| 双向包含 | 删任一规则码 / 任一关键词 → 用例红；恢复 → 绿 |
| 前缀不变 | `system_prompt.startswith("[MATCH_SYSTEM]")` |
| Mock parity | 既有 parity 用例仍绿 |
| 降级保护 | 手工把 `version_no` 改成 3 后跑 `downgrade` → **报错拒绝**，不覆盖正文（P2-8） |

---

### T256 · 后端：留痕上移 + AI 语义补全

**前置**：T253（`context_text` 列）、T255（Prompt 已升版）。
**产出（拆两个提交，单提交文件数 ≤5）**

**T256.1 · 留痕上移（P0-3）**

| 文件 | 动作 |
|---|---|
| `app/incremental/matcher.py` | 改：`run_match` **去掉** `session/project_id/analysis_id/template_id/template_version` 五个参数，**不再**调 `record_run`；`MATCH_RUN_LOG_TASK_TYPE` 常量保留 |
| `app/incremental/service.py` | 改：`execute_match_run` 在补全之后**写一次** `record_run`，`calls` 用 `call_count` 前后差值 |
| `tests/incremental/test_matcher_guards.py` | 改：`test_run_match_writes_run_log` 拆两条（spec §7.1 #3） |

**T256.2 · 语义补全**

| 文件 | 动作 |
|---|---|
| `app/incremental/match_semantic.py` | **新建**：`SemanticItem` / `complete_descriptions`（批量 1 次 + 全护栏 + 不抛出） |
| `app/incremental/service.py` | 改：`execute_match_run` 在落库前调补全，写 `ai_description` / `ai_status`，草稿 `description` 取该值 |
| `app/llm/mock.py` | 改：新增 `[MATCH_SEMANTIC]` 分支（既有分支零改动） |
| `tests/incremental/test_match_semantic.py` | 新建：AC-426 / AC-427 + `test_execute_match_run_writes_run_log` |

**验证命令**

```powershell
# T256.1：留痕上移（含改写的既有用例）
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_matcher_guards.py -k "run_log or run_match"

# T256.2：补全 + 留痕合计
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_semantic.py -k "ac_426 or ac_427 or run_log"
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "match" --junitxml=var/pytest-match.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 只调 1 次 | 用计数 provider 断言补全调用次数 = **1**（整批） |
| **留痕含补全**（P0-3 的验收点） | `llm_run_logs` 该轮 `call_count` = **匹配调用数 + 1**；且全库该分析只有**一条** `incremental_match` 留痕 |
| `run_match` 不再写留痕 | 只调 `run_match`（不传 session）后，库里**无**新增 `incremental_match` 行 |
| 失败兜底 | provider 抛错 → `ai_status='unavailable'` + 固定文案 + 结果行数不变 |
| 护栏 | `index` 越界 / 非数组 / 空描述 → 对应条 `None` |
| 无真实网络 | 全部 `httpx.MockTransport` |

---

### T257 · 前端：Tab ② 详情抽屉 + 草稿描述回显

**前置**：T256（`context_text` 与 `ai_description` 有值）。
**拆两个提交**（2026-12-16 用户拍板）：**T257.1 后端读路径** → **T257.2 前端 + e2e**。

**产出**

| 文件 | 动作 |
|---|---|
| `app/baselines/new_drafts.py` | **T257.1 改**：`list_drafts`（**只读**）如实透出 `source_match_result_id` |
| `app/incremental/schemas.py` | **T257.1 改**：`NewDraftOut` 加 `source_match_result_id`（可空） |
| `app/incremental/impact_router.py` | **T257.1 改**：3 处 `NewDraftOut` 构造补该字段（加法式） |
| `tests/incremental/test_impact_api.py` | **T257.1 改**：既有严格集合相等断言 +1 字段；新增 2 条用例 |
| `web/src/pages/MatchDraftDetailDrawer.tsx` | **新建**：三段（`match-draft-detail-raw` / `-ai` / `-judge`） |
| `web/src/pages/MatchNewDraftPanel.tsx` | 改：操作列加【详情】`match-draft-detail-{id}`；描述列回显 AI 描述（灰字 + 「AI 推导」标签）；无 `source_match_result_id` 时禁用 + Tooltip |
| `web/src/api/index.ts` | 改：`MatchEntityDetail` 加 `raw_context` / `ai_description` / `ai_status`；`NewDraft` 加 `source_match_result_id` |
| `tests/e2e/test_match_draft_detail_ui.py` | **新建**：AC-428（**独立文件**，不并入 T247 / T250 的回归防线） |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "ac_428"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 三段可见 | 三个 testid 逐个可见，空态有占位文案 |
| 兜底样式 | `ai_status=unavailable` 时 AI 段是橙色 Alert，不是空白 |
| 长文本 | 抽屉内滚动，不撑破页面；原文保留换行与 `|` |
| 存量草稿 | 无关联 id → 【详情】禁用 + Tooltip |

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 精准比对 → 跑 3.2 → Tab【新增实体】→ 点某条【详情】→ 看三段 → 对比 AI 描述与接口名是否讲得通 |
| 截图 | `.screenshots/T257/`（`ac428-*.png`，至少 2 条不同实体） |
| 断言哪几处 | ① 原文上下文含表头/换行 ② AI 描述不是空、不是「原文照抄」 ③ 判定理由与批次章节对得上 ④ 关闭抽屉后表格滚动位置不变 |

---

### T258 · 收尾：契约脚本 + 全量回归 + 真实文档重跑 + PROGRESS 登记（含议题 4）

**前置**：T247 ~ T257 全部完成。
**产出**

| 文件 | 动作 |
|---|---|
| `scripts/check_frontend_contract.py` | 改：`EXPECTED_ENDPOINTS` 16→**19**、`EXPECTED_PAIRS` 25→**31**（`PAIRS` +4、`PAGE_PAIRS` +2；只加 4 会算成 29 → 假红）；`PAIRS` 里 `NewDraftOut` 补 `source_match_result_id`、`MatchEntityDetailOut` 补 `raw_context` / `ai_description` / `ai_status` |
| `PROGRESS.md` | 改：15.5 期状态 + 16 期登记 3 项（测试点聚合 / Tab ② 跨批次聚合 / 跨版本聚合） |
| `tests/e2e/test_match_batch_view_ui.py` | 改：补收尾断言（如页面整体无红条残留） |

**验证命令**

```powershell
# 契约脚本（含变异测试：删一个端点 → 必须红）
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# 后端全量（串行、干净库）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x=[xml](Get-Content var\pytest-full.xml -Raw); "tests="+$x.testsuites.testsuite.tests+" failures="+$x.testsuites.testsuite.failures

# 前端三件套 + e2e 全量
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py
```

**真实文档重跑（AC-419 ~ AC-428 的**人工 + 量化**验收，口径见 spec §7.3）**

1. 用 **PDF 推导基线**、**DOCX 跑增量**（真实文档，不用 Mock）；
2. 复查：`表X / 图X / 插图X / 示意图X / 流程图X / 代码块X / 清单X`、表头行、分隔行**不再产生实体**；表格内部业务功能**被抽出来**；
3. **量化对比（必须数字对得上）**：以 3.2 章为基准，**清洗前 15 条实体**（其中 `表6 CB-02接口变更` / 接口名表头行 / 表格分隔行 / 整段正文 共 **4 条垃圾**）→ **清洗后 ≤ 11 条**，且**至少 1 条**接口的 `ai_description` 非空且人工可读；—— ⚠️ **实测为 15 → 13（差 2）**，见 §6 T258 #1（spec 预估 vs 实测）
4. **逐条点开**新增实体详情抽屉：语义补全是否讲得通、表格标题是否滤干净、原文上下文是否对得上；
5. 截图落 `.screenshots/T258/`，**逐张看**后再提交。

**实跑核对点**

| 项 | 判据 |
|---|---|
| 契约脚本 | 19 端点 / **31** 组（PAIRS +4 / PAGE_PAIRS +2）；变异（删 1 端点）必须报红 |
| 全量 | failures 只允许下面「已知存量红」清单里的条目（后端全量应 0 新增红）—— **实跑：后端 0 红、e2e 2 红（正是清单里的 2 条存量红，见 §6 T258 #14）** |
| lint | warnings **零新增**（与 §0 基线对比） |
| **真实文档实体数** | 3.2 章：**清洗前 15 → 清洗后 ≤ 11**（垃圾 4 条全部消失）；差值 ≥ 4 —— ⚠️ **实测为 15 → 13（差 2）**，见 §6 T258 #1（spec 预估，不是实测值） |
| **语义补全有值** | 至少 **1 条**接口实体的 `ai_description` 非空且人工可读（不是原文照抄、不是兜底文案） |
| 真实文档 | 清洗后实体清单里**没有任何**标题行 / 表头行 / 分隔行 |
| **验证约定补全** | 本期踩的坑**已全部固化**进 `specs/验证约定.md` —— **✅ 已于 2026-12-15 完成**（提交 `83bba95`）：新增「踩坑速查表」（文件开头）+ §3.5 铁律四（不设 `DB_DSN` = 连远程库）+ §3.5「存量红判定口径」+ §3.6 铁律六（迁移命令必须串行）+ §3.6 铁律七（迁移命令必须先设 `DB_DSN`）+ §4.3.1（antd v6 Select / rc-tree 复选框选择器坑）+ §4.4.1（e2e 文件隔离约定）+ §4.4.2（disabled 按钮 Tooltip 挂 span）。**收尾时只需核对「速查表里本期新增的条目仍在」** |

### T258「已知存量红」登记清单（**非本期引入**，逐条给出归属与证据）

> 收尾时全量回归的 failures **只允许**出现下列条目；出现任何新条目 = 本期引入，必须修。

| # | 用例 | 层 | 归属 | 为什么不是本期引入 |
|---|---|---|---|---|
| 1 | `tests/e2e/test_incremental_legacy_migrated_ui.py::test_ac_31_lifecycle*`（实跑红的是 `tests/e2e/test_smoke.py::test_ac_31_project_lifecycle_ui`） | e2e | 15 期之前的旧轨迁移用例 | §0 基线即登记为存量红（`120 passed / 2 failed` 中的一条），15.5 期对这些用例零改动。**两条是同一条业务断言的两个入口**（项目归档后状态显示「已归档」），失败信息一致 |
| 2 | `tests/e2e/test_incremental_legacy_migrated_ui.py::test_ac_33_34_archived*`（实跑红的是 `tests/e2e/test_projects_ui.py::test_ac_33_34_archived_project_ui`） | e2e | 同上 | 同上 |
| 3 | `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process` | 后端全量 | 09 期自动化 | **当前环境下的稳定红**（不是 flaky）：`git stash` 掉 15.5 期全部改动后**单跑仍红**（实测 `1 failed in 4.69s`），证明与本期无关；失败原因是子进程**没写 PID 文件**（`worker.pid` 不存在 → 断言「样例没跑起来」）；本期对 `app/automation/` 与 `tests/automation/` **零改动**；T245 提交说明里已登记同一条 |

**判定口径（2026-12-15 用户确认，替代原「单跑绿即判 flaky」）**：

> 收尾时若第 3 条仍红，**先 `git stash` 掉本期全部改动再单跑复核**——
> **stash 后仍红即判「非本期引入」**，写入交付说明并登记，**不修、不阻塞交付**。
> （原口径「单跑绿即判 flaky」已失效：该用例在本机已变成稳定红，单跑绿不能作为放行依据。）

**收尾时的 failures 清单 = 上述 3 条**（2 条 e2e 存量红 + 1 条后端稳定红）。
出现任何**第 4 条** = 本期引入，必须修。

#### 清单分两类（2026-12-15 用户确认）

| 类别 | 条目 | 判定口径 | 处置 |
|---|---|---|---|
| **稳定红** | 第 3 条 `test_ac_185_timeout_kills_the_child_process` | **stash 复核**：stash 掉本期全部改动后单跑**仍红** → 非本期引入 | 登记，**不修**，不阻塞交付 |
| **偶发污染** | `tests/automation/test_assets.py::test_ac_190_archive_check_precedes_role_check`（报 `SAVEPOINT sa_savepoint_1 does not exist`） | **单跑绿 + 收集序排除**：① 单跑即绿（`1 passed`）；② 整目录跑即绿（`140 passed`）；③ `tests/incremental` + `tests/automation` 连跑也绿（`1333 passed`）；④ **收集顺序决定性**——`tests/automation/` 排在 `tests/incremental/` **之前**，该用例执行时本期代码**还不存在**，物理上不可能受影响 | **登记「待观察」**：若 T258 全量收尾时复现，**单独立项**处理；本条**不计入** failures 清单 |

> **为什么偶发类用「单跑绿 + 收集序排除」而不是 stash 复核**：stash 只能证伪
> 「本期改动导致」，但**偶发污染的成因是跨连接残留**（既有教训）——
> 它的表现是「同样的代码，有时绿有时红」，stash 与否都可能红。
> **收集序排除是硬排除法**：用例执行时本期代码不存在 → 无论 stash 与否都不可能相关。

> **成因**：既有教训（项目记忆已登记）——跨连接残留数据会让全量回归出现
> 无业务原因的断言失败。**T251 全量复跑已确认不复现**（`2674 passed / 1 failed`）。

---

## 3. 任务依赖

```
T247（前端轮询，独立）
T248.1（先改 2 条既有断言）→ T248.2（状态 + 批次列表）
  ├── T249（聚合）── T250（前端批次/累加）
  └── T251（已分析）── T252（前端角标）

T253（0039，无前置）
  └── T254（清洗 + context）
        └── T255（0040 Prompt + 对齐）
              └── T256.1（留痕上移）→ T256.2（语义补全）
                    └── T257（前端抽屉）

T258（收尾）依赖以上全部
```

- **可并行**：`T247` 与 `T248` 互不依赖；`T248→T250` 链与 `T253→T257` 链**互不依赖**，可交错推进。
- **不可并行**：`T253 → T254 → T255 → T256.1 → T256.2` 是链式（列 → 采集 → Prompt → 留痕 → 补全）。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 旧路由零改动 | `git diff --stat app/incremental/{router,impact_router,links_router}.py` 为空 —— **T257 起改为「意图口径」**：`impact_router.py` 允许**加法式响应字段**（旧链路行为零改动），见 §6 T257 #2 |
| 2 | 旧结果表零改动 | `git diff app/models/incremental.py` 只含 `context_text` |
| 3 | `matcher.py` L2 词表/判定顺序零改动（**允许** `run_match` 去参这一处，见 R3）——**⚠️ 15.5 hotfix 破例**：护栏 ③「约束词强制 modify」降级为「仅提示」（§6 hotfix #1），**三张词表与判定顺序仍零改动** | `git diff -U0 app/incremental/matcher.py` 改动只在 `run_match` 形参与 `record_run` 段 + 护栏 ③ 的行为 |
| 4 | 写路径零改动 | `git diff app/incremental/apply.py` 为空；`app/baselines/new_drafts.py` **允许只读路径（`list_drafts`）加返回字段**（`create/update/skip/adopt` 仍须零改动），见 §6 T257 #2 |
| 5 | 错误码零新增 | `git diff app/common/errors.py` 为空 |
| 6 | `progress.py` 零改动 | `git diff` 为空 |
| 7 | 旧前端组件零改动 | `git diff --stat web/src/pages/ProjectIncremental*.tsx` 为空 |
| 8 | 既有 testid 不改名 | `git diff -U0 web/src/pages/Match*.tsx \| Select-String "data-testid"` 只应出现新增行 |
| 9 | 累加视图只读 | e2e 断言行复选框 + 应用按钮 `disabled` |
| 10 | 清洗不删行 | 单测：被清洗行文本仍出现在邻行实体 `raw_context` |
| 11 | Prompt 前缀不变 | `system_prompt.startswith("[MATCH_SYSTEM]")` + parity 用例 |
| 12 | 迁移往返 + 结构零漂移 | `check_migrations.py` + `check_migration.py --column ...` 两次 |
| 13 | 契约锚点同步 | 19 / **31**（PAIRS +4 / PAGE_PAIRS +2）+ 变异测试报红 |
| 14 | 单任务（含子任务）文件数 ≤ 5 | 逐提交 `git diff --stat` |
| 15 | 既有测试仅 **3** 条改动 | `git diff tests/` 只含 spec §7.1 的三处（test_match_api 2 行 + test_matcher_guards 1 用例）—— **T257 起为第 4 条**（`test_impact_api.py` 的严格集合相等断言 +1 字段，属**预期更新**，见 §6 T257 #3） |
| 16 | Tab ② 不接入聚合（N11） | `git diff web/src/pages/MatchNewDraftPanel.tsx` 无 `aggregate` 字样 |
| 17 | `scope-tree` 响应零字段新增 | `MatchScopeTreeOut` / `MatchScopeStatsOut` 的 diff 为空 |

---

## 5. 验证记录

> 每完成一个 Task 填一行；**前台部分必须写清「截图落哪、看了哪几处、看到了什么」**——只写「e2e 通过」不算。

| 任务 | 命令 | 真实数字 | 前台截图 / 核对结论 |
|---|---|---|---|
| T247 | `npm run build` / `npm run lint` / `pytest tests/e2e/test_match_batch_view_ui.py tests/e2e/test_match_poll_timeout.py -m e2e` / `pytest tests/incremental` / `scripts/check_frontend_contract.py` | build 零报错；lint **33 warnings / 0 errors**（零新增）；新增 e2e **6 passed**；后端 `tests/incremental` **1154 passed / 0 failures**；契约脚本通过（16 / 25 未动） | 截图落 `.screenshots/T247/`（6 张，文件名含 AC 编号）。逐张看了 4 处：① 失败后主表仍 2 行、统计条「实体 2 / 变更 1 / 受影响 1」未归零；② 顶部按钮链末尾出现【刷新结果】，未挤压其他按钮；③ 进度区红条「进度不可用（后台匹配仍在继续…）」在放弃时出现、**刷新成功后消失**；④ 刷新后主表切到本轮新批次（统计条变「新增 3」）。**变异测试三连全红**：改回 180_000 → 常量用例红（实测 180_000 = 3.0 分钟）；去掉 failed 保护 → AC-400 红（实测 10 次多余 scope-tree/match-results）；恢复自动 loadAnalysis → AC-401 红（实测 2 次）。**既有 e2e 3 条红为存量红**（stash 本次改动后同样红）。 |
| T248 | `pytest tests/incremental/test_match_batches_api.py` / `pytest tests/incremental` / `pytest`（全量串行）/ `scripts/check_frontend_contract.py` | 新增 12 条全绿；`tests/incremental` **1166 passed / 0 failures**；后端全量 **2647 passed / 1 failed**（唯一红 = `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`，**单跑即绿**，时间敏感的存量 flaky，与本期无关）；契约脚本通过（端点 16 / 字段组 25 **未动**——前端还没调新端点，锚点在 T258 改 19 / 31） | **拆两个提交**（评审 P2-3）：`8c2b07a` T248.1 只改 2 条既有断言（**刻意置红**，让「为什么改」在历史里独立可见）+ `65537cb` T248.2 状态机 + 端点 + 新用例。**变异测试四连全红**：改回 `succeeded` → AC-404 红（3 条）；去掉 `running` 置位 → AC-405 红（实测 pending）；终态挪到提交**之前** → AC-406 红（事件序 `['status_write','commit',...]`）；去掉模板过滤 → AC-408 红（`total=3`，legacy 批次泄漏）。前端未改动，无需前台验证。 |
| T247.1 | `pytest <5 个 match 相关 e2e 文件> -m e2e --base-url http://127.0.0.1:5174`（**串行**） | **27 passed / 0 failed**（修前 23 passed / 4 failed）。修复 4 条：`test_progress_poll_404_stops_ui`（T240）/ `t241_tabs_drafts_adopt`（T241）/ `solidify_adopt_new_entity`（T242）/ `ac_315_settle_from_baseline_management_ui`（T248 D6 副作用，用户批准并入）。AC-399/400/401 复核 **6 passed**。产品代码零改动（`git diff app/` 为空）。 | 无前台截图需求（纯 e2e 修复）。**关键证据**：① e2e 库 `users` 实测 `min(id)=3782`、admin id=3782、**无 id=1** → 写死 `created_by=1` 必撞 `fk_bnewd_creator` 1452；② **并行跑 e2e 会互相清库**（两会话 `cleanup_e2e_data` 互删 `e2e-` 项目 → `PROJECT_NOT_FOUND` 假红），必须串行。 |

| T249 | `pytest tests/incremental/test_match_aggregate_api.py` / `pytest tests/incremental` / `pytest`（全量串行）/ `scripts/check_frontend_contract.py` | 新增 **16 条全绿**；`tests/incremental` **1182 passed / 0 failures**（T248 的 1166 + 16）；后端全量 **2662 passed / 1 failed**（唯一红 = `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`，**stash 掉本期改动后同样红** → 确认为存量 flaky，与本期无关）；契约脚本通过（端点 16 / 字段组 25 **未动**——前端还没调新端点，锚点在 T258 改 19 / 31）；迁移 head 仍 **0038**（T249 不加迁移） | **变异测试五连全红**：① 范围层过滤 `category` → 5 条红（AC-412 的 `total` 变 1）；② 展示过滤提前到排名前 → 2 条红（AC-412「最新=new 不进 items」挂）；③ `total` 从 `scoped` 取（与 `stats` 不同源）→ 7 条红（`total=15` vs 期望 7）；④ 轨迹查询去掉 `new` → AC-412 轨迹用例红（轨迹少 `new` 那一项）；⑤ 目标名查询改 N+1 → N+1 用例红（增量 10 条 SQL）。**恢复后全绿**。前端未改动，无需前台验证。 |
| T250 | `npm run build` / `npm run lint` / `scripts/run_e2e.py -k "test_match_aggregate_view_ui"`（**串行**）/ `scripts/run_e2e.py -k "match_batch_view or match_poll_timeout"` / `scripts/run_e2e.py -k "match_analysis_ui or match_solidify_ui or incremental_match_fix_ui"` / `pytest tests/incremental` / `scripts/check_frontend_contract.py` | 新增 e2e **9 passed**（AC-402/403/413×4/414/430 + 布局用例）；**T247 存量 6 passed**（零回归）+ **其余 match 相关 11 passed**（零回归）；build 零报错；lint **33 warnings / 0 errors**（零新增）；`tests/incremental` **1182 passed / 0 failures**；契约脚本通过（端点 16 / 字段组 25 **未动**——锚点在 T258 改 19 / 31） | 截图落 `.screenshots/T250/`（9 张，文件名含 AC 编号）。逐张看了 5 处：① 顶部出现**批次下拉**（`B2 · 已完成 · 1 个`）+ **视图切换 Segmented**（批次视图 / 累加视图）；② 累加视图**只读**——行复选框、表头全选框、【应用变更】全部置灰，Tooltip 显示「累加视图是只读的…请切到批次视图」；③ **两列可读**：【来源批次】`B2`（+「前往」链接，Tooltip 出轨迹「B1 变更 → B2 受影响」）+【来源版本】`V1`；④ Tab ② 顶部出现「新增实体按批次查看，不做跨批次聚合」提示条，顶部有**聚合范围**标签；⑤ AC-430 现场：最新批次标 `failed` + 较早批次 `succeeded` → 挂载后**默认选 B1 · 已完成**、主表 2 行、状态标签「已完成」（**不是**「失败」）。**布局核对**：行高 33px ≤ 40px、表头单行、【判定理由】列未被压缩（260px）。**统计条口径自查**：初版两条统计条并排（批次「实体 1 个」vs 聚合「去重后实体 2 个」）自相矛盾 → 已改为**按视图二选一显示**。 |
| T251 | `pytest tests/incremental/test_match_analyzed_chapters_api.py` / `pytest tests/incremental` / `pytest`（全量串行）/ `scripts/check_frontend_contract.py` | 新增 **11 条全绿**；`tests/incremental` **1193 passed / 0 failures**（T250 的 1182 + 11）；后端全量 **2674 passed / 1 failed**（唯一红 = 已登记的 `test_ac_185_timeout_kills_the_child_process`，**stash 复核仍红** → 非本期引入）；契约脚本通过（端点 16 / 字段组 25 **未动**，锚点在 T258 改 19 / 31）；迁移 head 仍 **0038**（T251 不加迁移） | **变异测试四连全红**：① 去掉 `status='succeeded'` 过滤 → 2 条红（AC-417：failed / pending / running 批次的章泄漏）；② 去掉模板过滤 → 1 条红（旧链路批次泄漏）；③ `last_analyzed_at` 取**较早** → AC-416 红（实测取到 `07:34:50.672` 而非 `07:34:50.973`）；④ `batch_count` 恒为 1 → AC-416 红。**恢复后全绿**。前端未改动，无需前台验证。**全量回归首次跑出现的第 2 条红**（`test_assets.py::test_ac_190_archive_check_precedes_role_check` 报 `SAVEPOINT does not exist`）经四条证据判定为**偶发污染、非本期引入**（单跑绿 / 整目录绿 / 连跑绿 / **收集顺序上 `tests/automation/` 排在 `tests/incremental/` 之前**），复跑全量确认不复现——判据已写进 T258 清单。 |
| T252 | `npm run build` / `npm run lint` / `scripts/run_e2e.py -k "ac_418"` / `scripts/run_e2e.py -k "match"`（**串行**）/ `scripts/check_frontend_contract.py` | 新增 e2e **2 passed**（AC-418 前半 + 后半 ×1→×2）；**全部 match 相关 e2e 28 passed / 0 failed**（零回归，含 T247 的 6 条 / T250 的 9 条 / T242 树用例）；build 零报错；lint **33 warnings / 0 errors**（零新增）；契约脚本通过（端点 16 / 字段组 25 **未动**）；后端 `app/` **零改动**（纯前端） | 截图落 `.screenshots/T252/`（2 张）。逐张看了 4 处：① 角标文案「已分析 ×1」（Tooltip「该章已成功分析 1 次；可以再次勾选发起新的一批」）；② 标题**轻微置灰但可读**（实测 `opacity=0.55`），勾选框仍可点；③ **点角标勾选状态不变**（先清空再点角标，`[] → []`）；④ 非分析根的章节（1 概述 / 2 登录模块 / 2.2 / 3 支付模块）**全部无角标**；⑤ ×2 态截图确认新批次建好后角标变「已分析 ×2」。**变异三连全红**：① 去掉角标的 `stopTreeToggle` → 勾选被切（`[] → [12449]`，rc-tree 冒泡坑复现）；② 标题不置灰（`opacity: 1`）→ 红；③ 角标永不渲染 → 2 条红。 |
| T253 | `scripts/check_migrations.py` / `alembic upgrade head` → `downgrade 0038` → `upgrade head`（往返）/ `check_migration.py --column incremental_match_results.context_text` / `check_migration.py --column baseline_new_drafts.source_match_result_id`（**串行**）/ `pytest tests/incremental` / `pytest tests/baselines/test_new_drafts_migration.py tests/common` / `pytest`（全量，干净库 `aitest_copilot_clean`，串行） | `check_migrations.py` **0 ERROR / 17 WARN**（全是 0016 / 0028 存量，0039 零新增）；往返干净（`downgrade 0039→0038` 后两列消失 `context_text=0 source_match_result_id=0`，再 `upgrade` 两列回来 `=1` `=1`）；`check_migration.py --column` 两条**均「[ OK ] 与 ORM 一致（无漂移）」**；结构核对 —— `context_text` = `mediumtext` / 可空 `YES` / 有中文注释；`source_match_result_id` = `bigint unsigned` / 可空 `YES` / 有中文注释；`baseline_new_drafts` 的外键只有 `fk_bnewd_project` / `fk_bnewd_analysis` / `fk_bnewd_creator` 三条（**无指向 `incremental_match_results` 的新外键**）；`tests/incremental` **1193 passed / 0 failures**（与 T251/T252 持平，零变化）；`tests/baselines/test_new_drafts_migration.py` + `tests/common` **127 passed**；后端全量 **2674 passed / 1 failed / 0 errors**（唯一红 = 已登记的 `test_ac_185_timeout_kills_the_child_process`，与 T251 基线**同一条**，零新增红；耗时 12m06s） | 无前台改动（纯迁移），无需前台验证。**结构核对结论**：① `context_text` 类型 `mediumtext`、可空、中文注释在；② `source_match_result_id` 类型 `bigint unsigned`、可空、中文注释在；③ 草稿表外键清单**未新增** → 「不建外键」这条硬要求达成；④ 五库 head 全部为 `0039`（`local-clean` / `local-v2` / `local-e2e` / `remote-v2` / `remote-test`，远程 `aitest_copilot_test` 此前停在 0038，本次一并升到 0039）。**两个实跑踩坑登记**：① 两条 `check_migration.py --column` **并行执行会撞 DDL**（报 `Duplicate column name 'context_text'`）——它们各自会跑 `alembic upgrade head`，必须**串行**；② `check_migration.py` / `alembic` **未显式设 `$env:DB_DSN` 时会读 `.env` 指向远程 `192.168.31.91`**，曾把远程库误升 —— 全量回归**必须显式设 `$env:DB_DSN` 指向干净库**。 |
| T254 | `pytest tests/incremental/test_match_noise_and_context.py` / `pytest tests/incremental` / `pytest`（全量，干净库 `aitest_copilot_clean`，串行）/ `var/mutation_t254.py`（变异测试） | 新增 **58 passed / 0 failures**（AC-419 ~ AC-424 + 六规则各 3 变体 + 反例 5 条 + 上下文采集 4 条）；`tests/incremental` **1249 passed / 0 failures**（T253 基线 1193 + 本期 58，零回归）；后端全量 **2728 passed / 3 failed / 0 errors**（耗时 12m53s）。**3 条红均非本期引入**：① `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`——**已登记的存量 flaky**，`git stash` 掉本期改动后**同样红**（复核过）；②③ `tests/projects/test_projects.py::test_ac_32_partial_update_keeps_description` / `test_ac_34_archived_project_rejects_edit`——报 `SAVEPOINT does not exist`，**单跑即绿**（2 passed），属 T251 已登记的**偶发污染**（与 `tests/automation/` 收集顺序在前有关），非本期引入。迁移 head 仍 **0039**（本期不加迁移） | 本期纯后端，**无需前台验证**。**变异测试四连全红**（`var/mutation_t254.py`，恢复后全绿）：① **先删行再判邻接** → **7 条红**（AC-420 正例 `test_ac_420_caption_near_image_is_cleaned` + 反例 `test_ac_420_caption_three_lines_away_is_kept` / `test_ac_420_caption_behind_noise_line_is_kept` + 规则变体 3 条 + 反例 1 条）；② **规则顺序把 `CAPTION_NUMBERED` 挪到 `LIST_INTRO` 之后** → **1 条红**（AC-423 `test_ac_423_list_intro_with_number_is_caption_numbered`）；③ **`context_text` 写入条件从 `category=='new'` 改成全部行** → **1 条红**（AC-424 `test_ac_424_changed_row_context_text_is_null`）；④ **上下文窗口 ±3 → ±1** → **3 条红**（`test_build_context_window_is_three_lines_each_side` / `test_build_context_prepends_table_header` / `test_entity_carries_context_lines`）。**契约脚本本期预期报红 1 处**（`MatchEntityDetailOut ↔ MatchEntityDetail` 字段不一致）——前端 TS 类型按 tasks.md 属 **T257** 的活（`MatchEntityDetail` 加三字段），锚点在 **T258** 统一改 19 / 31，**本期不改前端**。 |
| T255 | `scripts/check_migrations.py` / `alembic upgrade head` → `downgrade 0039` → `upgrade head`（**往返**）/ `pytest tests/incremental/test_match_prompt_alignment.py -k "ac_425"` / `-k "ac_429"` / `pytest tests/incremental/test_match_prompt_alignment.py tests/incremental/test_match_prompt.py tests/incremental/test_match_noise_and_context.py` / `pytest`（全量，干净库 `aitest_copilot_clean`，串行）/ `var/mutation_t255.py`（变异测试） | `check_migrations.py` **0 ERROR / 17 WARN**（全是 0007 / 0008 / 0015 / 0016 / 0028 存量，**0040 零新增**）；**AC-425 5 passed / 0 failures** + **AC-429 8 passed / 0 failures**（两条完成判据同时绿）；三文件合跑 **129 passed / 0 failures**（含既有 `test_match_prompt.py` 零回归 + T254 的 58 条）；后端全量 **2751 passed / 0 failed / 0 errors**（T254 的 2728 + 本期 23 条，**零红**，耗时 10m45s）。**迁移往返干净**：`upgrade head` → head=`0040` / 模板 `version_no=2` / 正文 3547 字符 / 含【实体抽取口径】段 / 前缀 `[MATCH_SYSTEM]` 逐字不变 → `downgrade 0039` → head=`0039` / `version_no=1` / 正文 1628 字符（与 V1 一致）/ 抽取口径段消失 → `upgrade head` 再次回 V2。**五库 head 全部到 `0040`**（local-clean / local-v2 / local-e2e / remote-v2 / remote-test，**逐库串行**执行），模板 `version_no` 全部 = 2 | 本期纯后端（迁移 + 单测），**无需前台验证**。**变异测试六连全红**（`var/mutation_t255.py`，恢复后全绿）：① **删掉规则码 `CODE_BLOCK_LEAD`** → 1 条红（`test_ac_425_noise_rule_codes_are_exact`）；② **库里 Prompt 删掉「代码块说明行」关键词** → 3 条红（含 `test_ac_425_prompt_contains_every_title_keyword`）；③ **库里 Prompt 删掉 `- TABLE_HEADER：` 那一行** → 4 条红（含 `test_ac_425_every_rule_code_has_a_matching_prompt_line`）；④ **迁移的 UPDATE 加 `AND version_no = 99`（模拟「静默不更新」）** → 8 条红（迁移内 `assert after_version == 2` 触发 `AssertionError: 升版后 version_no 是 1，不是 2 —— 更新没生效`，**0030 的教训被钉住**）；⑤ **去掉降级护栏** → 1 条红（`test_downgrade_refuses_when_version_is_not_2`）；⑥ **库里 Prompt 塞未知规则码 `TABLE_FOOTER`** → 3 条红（`test_ac_425_prompt_has_no_unknown_rule_code`）。**降级护栏实跑验证**：手工把 `version_no` 改成 3 后跑 `downgrade 0039` → **报错拒绝**，原文「拒绝降级（防覆盖人工改过的 Prompt）」，**正文未被覆盖**。**两个实跑踩坑登记**：① 在父进程里跑 alembic 会让 `migrations/env.py` 的 `fileConfig()` **重置全局 logging**（`disable_existing_loggers` 默认 True），把 `match_context` 的 logger 禁用 → 后续用例的 `caplog` 断言（如 AC-422 的「保守回退必须打 WARNING」）**假红**；改用**子进程**跑 alembic 后解决。② 变异脚本改「库里的 Prompt」时，必须**删掉该关键词的全部出现处**（「代码块说明行」在 Prompt 里出现**两次**：抽取口径段 + 规则码段），只替第一处会漏判。 |
| T256 | `pytest tests/incremental/test_matcher_guards.py -k "run_log or run_match"`（T256.1）/ `pytest tests/incremental/test_match_semantic.py`（T256.2）/ `pytest tests/incremental` / `pytest`（全量，干净库 `aitest_copilot_clean`，串行）/ `var/mutation_t256.py`（变异测试） | **T256.1**：`test_matcher_guards.py` + `test_match_api.py` + `test_match_drafts.py` + `test_match_run_logs_api.py` **112 passed / 0 failures**。**T256.2**：新增 **27 passed / 0 failures**（AC-426 / AC-427 + 护栏 10 条 + 留痕 2 条 + 只调 1 次）。`tests/incremental` **1296 passed / 0 failures**（T255 的 1269 + 本期 27，零回归）。后端全量 **2777 passed / 1 failed / 0 errors**（T255 的 2751 + 本期 26，耗时 12m25s）。**唯一红 = 已登记存量 flaky** `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`（**单跑即绿**，已实测；T255 那轮它未复现、本轮复现——**flaky 特征确认**）。迁移 head 仍 **0040**（本期不加迁移） | 本期纯后端，**无需前台验证**。**变异测试七连全红**（`var/mutation_t256.py`，恢复后全绿）：① **`run_match` 又写回留痕** → 18 条红（含 `test_run_match_does_not_write_run_log`）；② **留痕 `call_count` 改成只算匹配调用**（不含补全）→ 1 条红（`test_execute_match_run_writes_run_log`）；③ **index 越界也接受**（范围检查 + 键存在性检查**两道一起删**）→ 1 条红（`test_complete_descriptions_drops_out_of_range_index`）；④ **非数组也接受** → 1 条红（`test_complete_descriptions_handles_non_array_payload`）；⑤ **空描述也接受** → 1 条红（`test_complete_descriptions_rejects_empty_description`）；⑥ **provider 异常向上抛**（不吞）→ 1 条红（`test_complete_descriptions_swallows_provider_error`）；⑦ **补全失败也写 `generated`** → 1 条红（`test_ac_427_provider_error_falls_back`）。**两个实跑踩坑登记**：① 变异③ 首版**只删了范围检查**（`0 <= index < total`）→ 用例仍绿——因为 `index not in result` 这道**键存在性检查**也挡住了越界；改成**两道一起删**才红。② 越界用例首版只断言「`result[1] is None`」→ 抓不到「写到 `result[99]`」的变异；补了**键集相等**断言（`set(result) == {0, 1}`）才红。 |
| T257 | `npm run build` / `npm run lint` / `scripts/check_frontend_contract.py` / `scripts/run_e2e.py -k "ac_428"` / `scripts/run_e2e.py -k "match"`（**串行**）/ `pytest tests/incremental` / `pytest`（全量，干净库 `aitest_copilot_clean`，串行） | **T257.1**：`pytest tests/incremental/test_impact_api.py` **22 passed / 0 failures**（既有 20 条零回归 + 本期 2 条新增：有指针 / 无指针都要如实透出）。**T257.2**：新增 e2e **4 passed / 0 failed**（AC-428 三段可见 / unavailable 橙色 Alert / 存量草稿禁用 + Tooltip / 关闭抽屉后滚动位置不变）；**全部 match 相关 e2e 32 passed / 0 failed**（既有 28 条零回归 + 本期 4 条）；build 零报错；lint **33 warnings / 0 errors**（零新增）；`tests/incremental` **1298 passed / 0 failures**（T256 的 1296 + 本期 2 条，零回归）；**契约脚本前后端字段与路径全部一致**（T254/T255/T256 连续三轮登记的那 1 处预期红**本次消除**，锚点仍是 16 / 25 属 T258）；后端全量 **2779 passed / 1 failed / 0 errors**（T256 的 2777 + 本期 2 条，耗时 12m49s）。**唯一红 = 已登记存量红** `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`（**stash 掉本期全部改动后单跑仍红**，实测 `1 failed in 5.99s` → 确认为非本期引入）。迁移 head 仍 **0040**（本期不加迁移） | 截图落 `.screenshots/T257/`（4 张，文件名含 AC 编号）。逐张看了 4 处：① 抽屉三段**逐个可见**——① 原文上下文含【表头】`接口名 \| 方法 \| 变更类型 \| 说明` + 两行接口（**换行与竖线都保留**，实测原文 3 行）、② AI 语义补全显示「分页查询回收站文件列表…」（**不是原文照抄**）、③ 模型判定理由「文档中新增了回收站相关的接口，基线里没有对应功能。」；② `ai_status=unavailable` 时 AI 段是**橙色 Alert**（`ant-alert-warning`）+ 固定兜底文案「原文档未提供业务描述，建议人工核实」+ 一行说明「这不是匹配失败」——**不是空白**；③ 存量草稿（「存量草稿」行）的【详情】**置灰**，另两条可点——描述列可见灰字描述 + 灰色「AI 推导」标签；④ 关闭抽屉后回到表格，`scrollY` 前后**完全一致**。**实跑踩坑登记**：Tab ② 是 `disabled: !tree`——**批次树没加载完时它是禁用的**，首版点它无效、面板不渲染（3 条红，报 `element(s) not found`）；改等 `match-stats` 可见（它是「`tree` 已加载」的可靠信号）后全绿。**契约脚本本期从「预期红 1 处」转为全绿**。 |
| **15.5 hotfix** | `pytest tests/incremental/test_matcher_guards.py` / `pytest tests/incremental` / `pytest`（全量，干净库 `aitest_copilot_clean`，串行）/ `var/mutation_hotfix.py`（变异测试）/ `npm run build` / `npm run lint` / `scripts/check_frontend_contract.py` / `scripts/run_e2e.py -k "match or incremental_legacy"` | `test_matcher_guards.py` **54 passed / 0 failures**（T257 基线 51 + 本期 3 条新增，零回归）；`tests/incremental` **1301 passed / 0 failures**（T257 的 1298 + 本期 3 条）；**后端全量 2783 passed / 0 failed / 0 errors**（T257 的 2779 + 本期 4 条，耗时 12m49s，**零红**——已登记存量红 `test_ac_185_timeout_kills_the_child_process` 本轮**未复现**）；build 零报错；lint **33 warnings / 0 errors**（零新增）；契约脚本**前后端字段与路径全部一致**（无新增红）；e2e `-k "match or incremental_legacy"` **45 passed / 0 failed**（match 32 + legacy 13，**零回归**——2 条已登记存量红本轮未复现）。迁移 head 仍 **0040**（**不加迁移**：Prompt 正文未改，0040 逐字有效，见 §6 hotfix #11） | **变异测试三连全红**（`var/mutation_hotfix.py`，恢复后全绿）：① **把「仅提示」改回「改判」** → **6 条红**（`assert 'changed' == 'new'` ×3 + `assert 'changed' == 'affected'` + 提示码不符 ×2）；② **提示码换成旧的改判码** → **2 条红**（`assert 'forced_modify...aint_keyword' not in ...` + 字面量断言）；③ **删掉提示留痕**（只判断、不写 `guard_note`）→ **6 条红**（`assert None == 'constraint_keyword_hint'`）。**变异脚本首版自身有 bug**：数失败条数用「解析统计行」+ 命令行又给了 `-q`（`addopts` 已含 `-q` → 变 `-qq` → **统计行被吞**）→ 数到「0 条红」→ **三处变异全部误报漏抓**。修正为**数 `FAILED` 行 + 退出码兜底**后才拿到真实数字——**这条坑已写进 `验证约定.md` §3.7 新增铁律四**。**e2e 事故用例的 oracle 已换契约**（`test_incremental_legacy_migrated_ui.py`）：原「changed > 0 + 每条带改判留痕」→ 新「changed **恒为 0** + 约束词实体落在 `new` 里且带 `constraint_keyword_hint` 提示留痕」，**新增 `_hinted_rows()` helper**（查库拿留痕原文）。 |
| T258 | `scripts/check_frontend_contract.py` + `var/mutation_contract_t258.py`（变异测试）/ `pytest`（全量，干净库 `aitest_copilot_clean`，串行）/ `npm run build` / `npm run lint` / `scripts/run_e2e.py`（全量，串行）/ `scripts/run_e2e.py -k "t258_closing_no_red_alert_residue"` / `var/accept_real_docs_t258.py`（真实文档重跑）/ `var/accept_cleaning_t258.py` + `var/accept_ch32_t258.py`（确定性清洗量化） | **契约脚本全绿**：**19 端点 / 31 组字段**全部一致（PAIRS +4 / PAGE_PAIRS +2 ——比 tasks.md 预估的 6 组**多 1 组**，见 §6 T258 #2）。**变异测试四连全红**（`var/mutation_contract_t258.py`，恢复后全绿）：① 前端少调一个端点 → 「期望解析出 19 个端点，实际 18 个」；② 前端路径写错 → 红；③ 前端类型加字段 → 「`MatchBatchOut` ↔ `MatchBatch` 字段不一致」；④ 后端加同名字段 → 红。**后端全量 2783 passed / 0 failed / 0 errors**（干净库，串行，11m47s；`junitxml` 读出 `failures=0 errors=0 skipped=0`——**连已登记的存量红第 3 条 `test_ac_185_timeout_kills_the_child_process` 本轮也过了**，但它仍是登记在册的稳定红）。build 零报错；lint **33 warnings / 0 errors**（**零新增**）。**e2e 全量 144 条**（**串行**）；**新增收尾用例 1 passed**。**真实文档重跑通过**：项目 **32529**（复用已有 PDF 推导基线快照 18645 + 已生效 DOCX 版本 25169）· 分析 **13374** · **22 个实体 → 11 条结果行** · 清洗命中 `{'TABLE_HEADER': 3, 'CAPTION_NUMBERED': 3}` · **噪声残留 0 条**（用后端**同一套** `classify_noise` 逐条回查，不是另写一套判据）· **8 条接口实体的 `ai_description` 非空且人工可读**（`ai_status='generated'`）· 模型留痕 1 条 / 总调用 23 次 | **截图落 `.screenshots/T258/`**（`t258-no-red-residue-*.png`）。逐张看了 3 处：① 刷新成功后**「进度不可用」红字消失**（进度区只剩进度条 + 日志面板）；② 页面**整体无红条残留**——`.ant-alert-error` **0 条**、`.ant-message-error` **0 条**（唯一的蓝色 Alert 是 Tab ② 的「新增实体按批次查看，不做跨批次聚合」提示条，属**信息级**不是错误）；③ 主表 2 行（`changed` / `affected` 各 1）+ 统计条数字未归零。**变异测试**：删掉 `refreshResults` 里的 `setProgressUnavailable(false)` → 用例红（`AssertionError: Locator expected to have count '0'`）→ 恢复后全绿——**这条断言此前只有前台截图守着，没有 e2e 防线**（T247 偏差 #3）。**真实文档重跑逐条看了 11 条结果行**：① `/file/share/create` → 「为指定文件创建带有效期、访问次数及权限限制的共享链接，供用户获取和访问文件。」（**不是原文照抄**、不是兜底文案）；② `/report/file` → 「用户对违规或不当文件发起举报，为平台审核处置提供依据。」；③ `/admin/file/audit/list` → 「按审核状态和来源分页查询待处理及历史审核任务，供管理员筛选和跟踪举报。」；④ 3.2 章的 4 条接口（`/file/recycle/list` 等）**`ai_status='skipped'`**——它们的末列**自带中文说明**（「分页查询回收站，返回filelist、total」）→ 按 spec §3.7 触发判据**不补全**（已有的比模型补的好）；⑤ 清洗后实体清单里**没有任何**标题行 / 表头行 / 分隔行。 |

---

## 6. 实施中调整的地方

> 与计划的偏差写在这里（收官总结素材）。

### T247（前端轮询）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | 【刷新结果】按钮的可见条件**不复用 `progressUnavailable`**，而是新增独立的 `refreshAvailable` state（`progressUnavailable` 只管进度红条） | 「匹配失败」也会出现【刷新结果】，但那时**没有**进度红条（进度接口正常返回了 failed 终态）。若复用同一个 state，失败场景下按钮不会出现——用户就没有补救手段了。两者语义不同：一个是「进度看不到」，一个是「这一轮结束得不明不白」。 |
| 2 | `refreshResults` 拉的是 **`runningAnalysisIdRef`（本轮正在跑的批次）**，回落到 `tree.analysis_id` | 原实现里「放弃轮询后自动 `loadAnalysis(analysisId)`」拉的就是这一批，本改动只是把它从**自动**改成**用户手动触发**，语义零变化。批次下拉与默认批次是 T250 的活，本期不动。 |
| 3 | 刷新**成功后**清掉 `progressUnavailable` | 刚拿到结果，「进度不可用」已是过期状态，留着会让进度区残留一条红字（T247 前台核对第 4 处断言）。 |
| 4 | e2e 用例用 `tr.ant-table-row` 数主表行数，**不用 `tbody tr`** | antd 的 `tbody` 里还有测量行（`ant-table-measure-row`）与占位行，统计它们会把行数算错（首次调试时数到 4 行，实际数据行只有 1 行）。 |
| 5 | e2e 用例**必须等主表数据行渲染完**才能取前置状态（`_wait_main_table_rows`），不能只等 `match-stats` | 统计条来自 `scope-tree`（先落 state）、主表来自 `match-results`（后落 state）——**不是同一批请求**。只等统计条就数行会数到 0 行（假红）。 |
| 6 | AC-400 的统计条断言比对的是**整条快照**（`{指标名: 数值}` 全量），不是逐个指标 | 逐个指标比对容易写成「碰巧相等」的假断言；整条快照一起比，任何一个数字被清零都会被抓到。且前置状态断言了「实体数 > 0」，避免「前后都 0」的恒真假绿。 |

### T248（后端状态机 + 批次列表）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **AC-405 / AC-406 的验证方式**由「另一连接读」改为**提交探针 + 事件探针** | AC 字面写的是「另一连接可读到」。但夹具的 `db` 挂在**未提交的外层事务**上，跨连接**看不到**夹具造的数据；用 `session_scope()` 真提交会把数据永久留在库里，造成跨轮脏数据（既有教训：全量回归出现无业务原因的断言失败）。改用探针：① `db.commit` 打桩记录「提交发生过」；② `session_scope` 替换成「复用夹具会话」（`test_match_api.py` 同款）；③ **事件序探针**记录 `['status_write','commit',...]` 的先后——**顺序才是 AC-405/406 的真正判据**（先提交再起线程 / 先提交再写终态），比「另一连接读到」更直接。 |
| 2 | 新增 `ensure_document_version_in_project` / `ensure_revision_in_project` 两个服务函数，**不复用** `_load_version` / `_load_revision` | `_load_version` 额外要求版本是**生效版本**（非生效 → 400 `NO_ACTIVE_DOCUMENT_VERSION`）；`_load_revision` 额外要求快照**已审核通过**。批次列表查的是**历史批次**——历史批次的版本早就归档、快照可能已被替换成新的 approved。用既有函数会把「查历史」误判成「参数不合法」。**错误码仍按 spec §5 通用口径**：`document_version_id` → 404 `DOCUMENT_NOT_FOUND`；`baseline_revision_id` → 400 `BASELINE_REVISION_REQUIRED`。 |
| 3 | `_reject_guest` 在 `match_router.py` **另写一份**，不抽到公共模块 | 抽公共函数会动 `app/common/permissions.py`——本期红线 R5 / R6 禁改。与 13 期 `impact_router._reject_guest` 同款（两个模块各一份）。 |
| 4 | 批次列表的 `active_count` 用**一条 `GROUP BY` 聚合**（按 `analysis_id` 分组），不是逐批次查 | spec §8 性能约束「聚合查询走单条 SQL，不 N+1」。批次数一多，逐批次查会变成 N+1。 |
| 5 | `prepare_scope_run` 置 `running` 时**清掉**上一轮的 `error_code` / `error_message` | 重跑成功后批次列表里还挂着旧的失败原因，用户会以为「这一轮又挂了」。 |
| 6 | `_write_match_terminal_status` **写状态失败只记日志**，不抛 | 这一轮的结果已经落库了，不能因为「状态没写上」就把整轮判定为失败（后台线程也不能把异常抛给解释器）。代价：极小概率出现「结果是 succeeded 但状态还停在 running」——已知代价，spec §3.2 已登记（「永久 running」是进程被杀导致的同类代价）。 |
| 7 | T248.1 与 T248.2 **拆两个提交**，T248.1 刻意置红 | 评审 P2-3：避免「业务没写完先改测试」的审查口实。T248.1 单独提交让「为什么改这条断言」在 git 历史里独立可见。 |

#### T248 偏差 1 的 AC 字面 ↔ 实现判据对照（**AC 未被改，只换了等价证据**）

> 用户 2026-12-14 评审确认：事件序比「另一连接可读到」更直接。
> 下表写清「AC 原文说什么 / 我们用什么证据证明同一件事」，避免后人误以为 AC 被改。

| AC | AC 字面（spec §7.3 原文） | 实现判据（本次实际断言） | 为什么两者等价 |
|---|---|---|---|
| **AC-405** | 「给定调用 `POST /scope-run`，当请求返回 200，则记录 `status='running'` **已提交（另一连接可读到）**」 | ① 响应 200；② 记录 `status='running'`、`finished_at IS NULL`；③ **提交探针**：`db.commit` 在本请求内被调用过；④ 起线程发生在提交之后 | 后台线程用**独立连接**，它能看到 `running` 的前提就是「请求事务已提交」。探针直接验证「提交发生过」这个**充分条件**；跨连接读只是它的一个可观测后果。在夹具事务隔离下，跨连接读**无法**构造（夹具数据本身就没提交），强行真提交会污染 e2e 库。 |
| **AC-406** | 「给定后台线程事务提交成功，当读取记录，则 `status='succeeded'` 且 `finished_at` 非空」 | ① 后台线程 join 结束；② 记录 `status='succeeded'`、`finished_at` 非空、`error_code IS NULL`；③ 结果行数 > 0（证明不是空跑）；④ **事件序探针**：`['commit', 'status_write']`——**终态写在提交之后** | AC 的因果是「先提交成功，才写终态」。事件序直接钉住这个**因果顺序**；若只验终态值，「提交前写终态」这个真 Bug（前端拉到旧数据）照样会绿。变异测试已验证：把终态挪到提交前，事件序变 `['status_write','commit',...]` → 用例红。 |

**结论**：AC-405 / AC-406 的**验收含义完全不变**（都是「状态真的落库了、且在提交之后」），
只是把「另一连接读」换成「提交探针 + 事件序」这条在夹具隔离下可执行、且更强的证据链。
AC 文本**未做任何改动**。

### T247.1（精准比对链路 e2e 收口）

> 2026-12-14：用户要求「T247 的 3 条红不要等 T258，现在处理」。处理后确认
> **这 3 条红不是 AC-399/400/401**（那 3 条自 T247 提交起一直全绿），
> 是 T240 / T241 / T242 的三条旧用例。措辞修正已写进提交说明。

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | `test_progress_poll_404_stops_ui` 的断言由「章节名」改到 `match-progress-log-line-1`（实体名） | T245 把进度摘要从「已完成 N/M 个实体 · 当前：章节名」改成**实体级实时日志面板**，`current_chapter_title` 已不再渲染。旧断言对着已下线的渲染写，且 mock 的 `logs` 是空数组 → 面板只有「正在准备匹配…」。这是**断言过期**，不是产品回归（T245 提交未同步改 e2e，`git show --name-only` 里零 e2e 文件）。 |
| 2 | 新增 `support.admin_user_id()`，所有造数的 `created_by` 缺省值改走它 | e2e 库是**长期库**，`users` id 空间与开发库不同（实测 admin id = 3782、`min(id)` = 3782，**没有 id=1**）。多处造数写死 `created_by=1` → 撞 `fk_bnewd_creator` 外键 1452。取值改为按 `ADMIN_USERNAME` 查库，换账号 / 重建库都不用改脚本。 |
| 3 | 一并修了 `test_incremental_legacy_migrated_ui.py` 里同类的 `created_by=1` | 同一缺陷类（`ac_319_edit_then_adopt_draft_ui` 因它红）。不修则随时复发。 |
| 4 | 4 个文件同一提交（support.py + 3 个 e2e 文件） | 同属「造数硬编码 id / 断言过期」一个逻辑范围；拆开会产生「helper 改了、调用方没改」的中间态。仍满足 R12（≤5）。 |
| 5 | **`test_ac_315_settle_from_baseline_management_ui`** 一并修：染数补完结果行后调 `mark_analysis_succeeded()` 置终态 | 该用例**依赖「建记录即 succeeded」**（spec §7.1 警告的同一类）。T248 的 D6 把建记录改成 `pending`，而它 `_seed_changed_row` 用 SQL 直写结果行、从不跑 `scope-run` → status 永远 `pending` → 「增量变更结清」卡片（只认 `succeeded/partial`）整块不渲染。**产品行为正确**（没跑完的轮次不该结清），只修造数：真实世界里结果行只可能来自跑完的轮次，补结果行就该同步置终态。**用户 2026-12-14 批准并入 T247.1**。 |

### T249（后端累加视图端点）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | `aggregate.py` **同时提供** `list_aggregate` 与 `aggregate_stats` 两个函数，但**统计只在 `list_aggregate` 内部被调用**（共用同一份 CTE） | tasks.md §T249 的产出清单写的是「`list_aggregate` / `aggregate_stats` / `resolve_match_template_id`」三个函数。**但如果 `aggregate_stats` 独立跑一遍查询**，`total` 与 `stats.deduped_count` 就会来自**两次不同的查询**——不同源就会出现「统计说 7 条、列表翻到第 2 页空了」这种自相矛盾（AC-411 明确要求同源）。所以两者共用 `_AggregateContext`（CTE 只建一次），`aggregate_stats` 作为**独立可调用入口**保留（供 16 期「测试点分析」复用，spec §11）。**响应体里的 `stats` 走 `_compute_stats`，与 `total` 同一个 CTE**。 |
| 2 | 代表行的 `reasons` / `graph_path` **不直接从 CTE 取**，而是 `join` 回 `incremental_match_results` 表取 | 这两列是 **JSON 列**，经过 CTE 后 SQLAlchemy 丢失列类型信息，取出来是**字符串**而不是数组。`join` 回表取原始类型，行为与 15 期 `list_match_results` 一致（那边也是从 ORM 对象取）。代价是多一次 join（不是 N+1——join 在同一条 SQL 里）。 |
| 3 | `MATCH_TEMPLATE_NAME` 常量**迁到 `aggregate.py`**，由 `service.py` 反向引用 | spec §5.1 / §5.2 的两个端点都要按名字取匹配模板。**常量只能有一个出处**——两份各写一遍迟早漂移。`service.MATCH_TEMPLATE_NAME` 保留为别名（`= aggregate.MATCH_TEMPLATE_NAME`），**既有调用点一个都不用改**（`match_router.py` 的 `template_name=service.MATCH_TEMPLATE_NAME` 逐字节不变）。 |
| 4 | `service.list_match_batches` 的范围与编号逻辑**改为复用** `aggregate.list_batch_scope` / `aggregate.batch_no_map` | 累加视图的「来源批次」列与 `/match-batches` 的 `batch_no` **必须指向同一个号**。原来 T248 写在 `service.py` 里，T249 若在 `aggregate.py` 再写一份，两套口径早晚对不上。**同一个函数 = 不存在两套口径**。行为**逐字节等价**（T248 的 12 条用例零改动全绿）。 |
| 5 | `keyword` 参数**匹配实体名**（`entity_name` 的 `LIKE %kw%`），**不匹配批次号 / 目标名** | spec §5.2 只列了参数名，没说匹配哪个字段。实体名是主表里用户唯一看得见的文本（「回收站列表」），按它搜最符合直觉；匹配目标名需要联表（目标可能已被删除 → 名字取不到，搜起来会「时灵时不灵」）。 |
| 6 | N+1 验证用例用 **page_size 2 → 12**（而非 1 → 10），容差 **2 条 SQL** | 用 1 → 10 时，page_size=1 那一页**可能碰巧**少触发一条批量查询，差值会被误读成 N+1（实测 13 → 14 条）。用「行数翻 6 倍」比增量：真 N+1 会差 10 条，批量查询只差常数条。**变异测试已验证**：目标名查询改成循环后增量 10 条 → 用例红。 |
| 7 | `low_confidence` 阈值**取 `matcher.LOW_CONFIDENCE_THRESHOLD`**，并随响应下发 `low_confidence_threshold` | 与 15 期 `scope-tree` 口径一致（spec §3.10 / P1-8）：阈值**由后端下发**，前端不硬编码 0.70。 |
| 8 | 归档行（`status='archived'`）**不进聚合**（① 范围层就排除） | 15 期重跑语义是「归档旧行、不物理删除」（R7 / R10）。归档行是**上一轮**的结论，不该参与本轮的代表行选举。`deduped_from` 也只数 active 行——AC-415 用例里 3 行数据（2 active + 1 archived）→ `deduped_from=2`。 |

### T250（前端批次下拉 + 累加视图）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **页面挂载改走 `GET /match-batches`**，不再走 `GET /analyses` + 前端按 `template_name` 过滤 | 原实现的过滤是为了在**新旧链路混在一起**的列表里挑出精准比对的记录。T248 给了专用的批次端点（**只含匹配模板的批次**），过滤该由**后端**做——前端过滤拿不到 `status`（`AnalysisOut.status` 是旧链路的语义），而 AC-430「默认选最新 `succeeded` 批次」**必须**读真实状态。`MATCH_TEMPLATE_NAME` 常量随之从前端删除（`import.meta.env` 构建后仍留着它是死代码）。 |
| 2 | 批次视图与累加视图的行**归一化成同一个 `MatchTableRow`**（新增 `matchMeta.toTableRow` / `toAggregateTableRow`） | 两种视图的数据源字段名不同（`analysis_id` / `root_chapter_title` vs `latest_analysis_id` / `source_chapter_title`）。不归一化就得在**每个列**里判「我现在在哪个视图」——8 列就是 8 处三元判断。归一化后表格组件**完全不知道自己在哪个视图**，只多两个字段（`source_batch_label` / `source_version_label`，批次视图恒为 `null`）。 |
| 3 | 【来源批次】【来源版本】两列**只在累加视图渲染**（`readOnly` 为真时才加列） | spec §6.2 只说「新增两列」，没说在哪个视图。批次视图里**整页同一批次、同一版本**——两列全是重复信息，且「来源版本」在批次视图里取的是**当前树**的版本（每行都一样），毫无意义。累加视图里才有「这一行来自哪一批、哪一版」的问题。**代价**：两列的 testid（`match-row-batch-{id}` / `match-row-version-{id}`）**只在累加视图下存在**（e2e 已按此断言）。 |
| 4 | **累加视图下不显示批次统计条**（两条统计条二选一） | 初版两条并排显示，前台截图一看就发现**自相矛盾**：批次条「实体 1 个」+ 聚合条「去重后实体 2 个」并排，用户会以为数据对不上。**统计条必须与主表同源**（与 T249「`total` 与 `stats` 同源」同一原则）：批次视图配批次条，累加视图配聚合条。**已由前台截图核对发现并修正**（截图落 `.screenshots/T250/`）。 |
| 5 | 【来源版本】直接用**后端下发的** `source_document_version_label`（`V{n}`），前端**不自己拼** `V` | D8 拍板「值取 `document_versions.version_no`（展示 `V{n}`）」。前端拼 `V${n}` 就多了一个**格式口径的第二出处**——后端改了拼法（比如 `v1.0`）前端就漂移。直接用后端值，零漂移。 |
| 6 | 详情抽屉的 `analysisId` prop 改为**行自带的 `analysis_id`**，不再用 `tree.analysis_id` | AC-414 的核心。**批次视图下两者恒等**（行来自当前批次），所以这一处改动对批次视图**零影响**（既有 e2e 零回归可证）。累加视图下行来自**最新批次**，用 `tree.analysis_id` 会查到别的批次的结果。 |
| 7 | e2e 用例**新建文件** `test_match_aggregate_view_ui.py`，不并入 `test_match_batch_view_ui.py` | 后者是 T247 的 AC-399/400/401 **回归防线**——那三条断言不许被本期改动碰。混在一个文件里，将来出问题时**分不清是哪期引入的**。 |
| 8 | 批次下拉的选中项断言**读 Select 根节点的 `textContent`**，不用 `.ant-select-selection-item` | antd v6 的 Select 内部 DOM 结构随版本变动（实测 v6 里 `.ant-select-selection-item` 不是稳定的定位锚点，用它必然超时）。根节点的 `textContent` **一定**包含选中项文本，且不依赖任何内部 class 名。 |
| 9 | 累加视图的「批次数」用**范围内批次数**（`stats.batch_count`），**不排除** `failed` 批次 | 累加视图回答的是「这一版文档 × 这一版基线下，**一共**跑过几轮」——失败批次也是跑过（只是没结果）。排除它会让「批次」这个数字与 `/match-batches` 的条数对不上。 |
| 10 | 【应用变更】的 Tooltip 挂在**外层 `span`** 上，不挂按钮 | antd 的 `disabled` 按钮**不派发鼠标事件**——Tooltip 直接挂按钮会永远不弹。必须用 `span` 包一层接鼠标事件（antd 官方推荐写法）。 |
| 11 | 累加视图的**行内入口文案用「前往」**，不是「前往该批次」 | 【来源批次】列宽只有 100px，「前往该批次」五字会把列撑宽 / 折行（行高 ≤ 40px 的红线）。testid 是 `match-go-batch-{id}`（spec §6.2 钉死的锚点），文案由前端自定；完整语义在 Tooltip 里。 |

### T251（后端已分析章节端点）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | `root_chapter_ids` 的 JSON **在 Python 里展开**，不用 `JSON_TABLE` | plan §2.3 已定：「SQL 直接展开需要 `JSON_TABLE`（MySQL 8.0.4+ 才有）」。**批次数很少**（几十个），一次查询取出后在 Python 里展开更简单，也天然处理了「同一章在多个批次里被选中」的去重。 |
| 2 | 章节按 **`chapter_id` 升序**输出（spec 未规定顺序） | **确定性输出**——同一份数据每次返回顺序一致，前端渲染不会跳动、e2e 断言也不依赖收集顺序。 |
| 3 | 端点**不分页**，但信封仍按统一口径给（`page=1`、`page_size=len(items)`） | spec §5.3 明确：「不分页，但信封与其他两个端点一致」。章节树要**一次性**标出所有角标，分页反而要前端自己拼。 |
| 4 | 跨项目 `document_version_id` → **404 `DOCUMENT_NOT_FOUND`** | spec §5 的通用口径（`/match-batches` 与 `/match-aggregate` 同款）。复用 `service.ensure_document_version_in_project`——**不复用 `_load_version`**（那个额外要求「生效版本」，会把「查历史版本」误判成参数不合法）。 |
| 5 | 「旧链路批次不计入」**由模板过滤保证**，并单独立了一条用例钉住 | 旧链路的分析记录（第一遍模板）**也有** `root_chapter_ids`（T217 起有），把它们算进来会让左树标出一堆「已分析」但点进去没有结果。`resolve_match_template_id` 把范围锁死到匹配模板——**变异测试已验证**（去掉过滤 → 该用例红）。 |
| 6 | `list_analyzed_chapters` 返回 **`list[dict]`** 而不是分页 dict | 分页信封由**路由层**组装（`total=len(items)`、`page=1`、`page_size=len(items)`）——与另两个端点一致（`service.list_match_batches` 返回分页 dict、`list_aggregate` 返回完整 dict；本函数只管「算出哪些章节」这一件事）。 |

### T252（前端已分析角标）

#### 规格澄清（**不是偏差**，2026-12-15 用户确认）

> **角标判定不看 `node.is_root`，直接按 `analyzedCounts` 查。**
>
> **这是对规格的正确修正，不是偏离**——两个维度不该混用：
>
> | 概念 | 维度 | 含义 |
> |---|---|---|
> | `node.is_root` | **单批次** | 这一批用户勾了哪些章（当前批次的输入范围） |
> | 「已分析 ×N」角标 | **跨批次** | 这一章历史上被成功分析过几次（跨批次的事实） |
>
> 两件事不是一个维度，**用 `is_root` 过滤就是拿单批次的输入范围去裁剪跨批次的历史事实**：
> 某章上一批跑过、这一批没勾 → 角标会消失（明明是「跑过 1 次」）。
>
> **「只标分析根、不标扩散命中」这个约束由后端数据源保证**：
> `GET /match-analyzed-chapters` 只返回成功批次的 `root_chapter_ids`，
> 扩散命中的章节根本不在里面——前端不需要（也不该）再用 `is_root` 二次过滤。

#### 实施偏差

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | 置灰用 **`opacity: 0.55`**（内联 style），不用 antd 的 `disabled` / `type="secondary"` | `Typography.Text type="secondary"` 在深色主题下会变成浅灰但**对比度不足**，且语义是「次要信息」而不是「跑过了」。`opacity` 是纯视觉，**不影响任何交互**——勾选框、点击、拖拽全部照常（AC-418 要求「勾选可点、无禁用」）。 |
| 2 | 新增 testid `match-tree-title-{id}` 挂在标题上 | e2e 要断言「标题置灰」只能量 `opacity`，而 `match-tree-node-{id}` 是**整行容器**（含角标、Tag），量它的 opacity 会被子元素继承干扰。单独挂一个标题 testid，量的就是那一行文字。**既有 testid 零改名**（R8）。 |
| 3 | 角标刷新时机 = **挂载 + 批次切换 + 分析成功后**（失败不刷） | ① 挂载：进页面要看得到历史；② 批次切换：不同批次可能锚**不同文档版本**，「已分析」的集合不同；③ 分析成功后：×1 → ×2（AC-418 后半）。**失败轮不刷**：口径 B 不计入 failed 批次，刷了也不会变，白跑一次请求。 |
| 4 | 角标取数失败 **静默降级为「都没分析过」**，不弹错、不白屏 | 角标是**提示性**信息——取不到不该阻断用户发起分析。`loadAnalyzedChapters` 的 `catch` 里只 `setAnalyzedCounts({})`，与 `listChapters` 失败时的降级口径一致。 |
| 5 | e2e **新建文件** `test_match_analyzed_badge_ui.py`，不并入 `test_match_batch_view_ui.py` | 与 T250 同一个理由：后者是 T247 的 AC-399/400/401 **回归防线**，混文件会让「哪期引入的」无从追溯。 |
| 6 | e2e 断言勾选框「可点」用 **`aria-disabled != "true"`**，不用 `to_be_enabled()` | rc-tree 的复选框是 **`<span role="checkbox">`**（`@rc-component/tree` 的 `TreeNode.js`），**没有 `<input>`** ——`input[type=checkbox]` 选择器找不到元素（首次跑就踩到，报「element(s) not found」）。Playwright 的 `to_be_enabled()` 对 span 语义不适用，改读 `aria-disabled`。**✅ 已于 2026-12-15 补进 `验证约定.md` §4.3.1「antd v6 / rc-component 的两个已知选择器坑」**（与「antd v6 的 Select 值不在 `.ant-select-selection-item` 里」同类），T258 收尾时只需**核对该条仍在**即可。 |

### T253（迁移 0039：两列）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **既有测试 `test_ac_301_table_has_exactly_24_columns` 改名为 `..._25_columns`**，`EXPECTED_COLUMNS` 加 `source_match_result_id` | 该断言是**列名集合严格相等**（不是「至少包含」），加列必然转红。这是**预期更新**，不是缺陷——与 15 期 T246 加 `parent_module_name`（迁移 0038）时的处理完全同款。该文件模块 docstring 已同步写明两次数变化（23→24→25）。 |
| 2 | **新增一条断言** `test_ac_301_no_foreign_key_on_source_match_result_id` | 「不建外键」是本次迁移的**硬要求**（用户 T253 要点明写「**不建外键**，正文注明」）。光靠 `SHOW CREATE TABLE` 的人工核对留不下回归保护——将来有人「顺手补个外键」时要有条测试立刻红。断言 `incremental_match_results` **不在**草稿表的外键指向集合里。 |
| 3 | `context_text` 用 **`MEDIUMTEXT`** 而不是 `TEXT` | `TEXT` 上限 64KB。上下文是「命中行 ±3 行」且表格行带 `【表头】`，一章里多张表就可能超；`MEDIUMTEXT` 是 16MB，装得下且**不改变语义**（读侧按 JSON 解析）。spec §4 只写了「可存 JSON 信封」，未指定类型——选型理由登记在此。 |
| 4 | `context_text` 的列注释写成「**仅 category=new 写，其余为空**」 | spec §4 未规定哪些行写这个列。定死为「只有新增类写」有两个好处：① `changed` / `affected` 有基线侧正文可比对（走既有 `diff_excerpt` 通道），写原文上下文是冗余；② T254 的采集逻辑据此**只对新增类采集**，省掉一半无用的行扫描。 |
| 5 | `downgrade()` **先删 `source_match_result_id` 再删 `context_text`** | 反向顺序（与 `upgrade` 相反）是好习惯——万一将来给这两列加了索引或外键，删列顺序错了会撞「索引仍存在」的错。**当前两列都无索引无外键**，顺序不影响功能，但保持与 `upgrade` 严格反序。 |
| 6 | 迁移文件头**显式列出 downgrade 会丢什么**（上下文 + AI 补全 / 草稿→结果行关联 id） | 用户 T253 要点明写「文件头写明『会丢上下文与关联 id』」。写清「草稿行本身仍在，只是详情抽屉再也找不到原文上下文」——避免后人误以为 downgrade 会连带删草稿。 |
| 7 | **验证命令里的 `check_migration.py --column` 两次必须串行** | 两条命令各自会跑 `alembic upgrade head`；**并行执行时两次 DDL 并发撞车**，实测报 `Duplicate column name 'context_text'`。这是本次实跑踩到的真问题，登记在此避免后人重蹈。 |

### T254（后端：清洗规则 + context 采集 + 落库）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **`RequirementEntity` 加了 3 个字段**（`context` / `context_start` / `context_end`），不止任务卡写的 `context: str = ""` 一个 | 任务卡只提了 `context`，但 JSON 信封的 `context_lines` 需要**起止行号**（spec §3.7 明确要求，供详情抽屉定位）。三个字段**都带默认值且放在末尾**，既有构造点（`matcher.py` / 既有单测）**一个都不用改**——向后兼容这条硬要求没破。 |
| 2 | **表头识别用「≥2 个 `|` 且每格 ≤8 字」**，且**「纯符号格不算表头」** | plan §2.4 只写了「含 ≥2 个 `|` 且每格 ≤8 字」。补一条「纯符号格不算表头」是为了把 `\|---\|---\|` 判给规则 4（分隔行）而不是规则 5——否则两条规则重叠，规则顺序里的「命中即返回」就没有意义了。 |
| 3 | **规则 1 的标签词后必须紧跟数字**（`清单2` 命中、`清单如下：` 不命中） | AC-423 要求 `清单2如下：` 归规则 1，而规则 6 的 `清单如下：`（无数字）应归规则 6——两条规则靠「有没有编号」区分。正则写成「标签词 + 数字」是唯一能同时满足 AC-423 与「规则 6 覆盖列表引导语」的口径。 |
| 4 | **规则 6 要求「以冒号收尾」** | spec 只说「列表引导语」，没给判据。若只按「短 + 含『清单/列表/如下/所示』」判，`回收站列表`（真实功能名）会被误杀——与 AC-420「防误杀」同一类问题。**冒号**是「下面要列清单了」的可靠标志。 |
| 5 | **规则 2 的邻接距离上限 = 2 行**（`CAPTION_NEIGHBOR_MAX_DISTANCE`），空行**可跨**但内容行**阻断** | plan 只写「前后跳空行、最多跨 2 行」。实现成「跨 2 行 + 空行不阻断 + 内容行阻断」——内容行阻断是关键：图注与占位符之间若隔着正文，那张图就不是这张图的标题。 |
| 6 | **`build_context` 把表头行从窗口里**挪到最前面**（不重复出现） | plan 只写「前置 `【表头】` 标注」。若表头行同时留在原窗口位，文本里会出现**两份表头**（一份带标注、一份不带）——详情抽屉读起来是重复的。挪到最前面后，文本是「表头 + 窗口正文」，不重复也不丢内容。 |
| 7 | **落库时用「实体名」索引上下文**（`contexts = {entity.name: entity}`） | `extract_entities` **跨章按实体名去重**，实体名在结果行里是唯一可用的键（`MatchOutcome` 只带 `entity_name` / `root_chapter_id`）。同名实体只落一行（P1-5 既有裁决），所以按名索引**不会丢也不会错配**。 |
| 8 | **`source_match_result_id` 用「创建后直接赋值」**，**不给 `create_draft` 加参数** | R4「写路径零改动」指 `app/baselines/new_drafts.py` **不改**。加参数就得动那个文件。创建后直接赋值与「加参数」在事务上等价（同事务内 `flush`），且不碰写路径——**红线优先**。 |
| 9 | **读侧坏信封时 `raw_context` 整段透出原文**（不是空） | spec §3.7 写的是「整段当 `raw_context`、`ai_description` 为空」。实现按字面执行：坏 JSON 不丢弃内容，用户至少能看到原文。`ai_status` 退回 `skipped`。 |
| 10 | **`ai_status` / `ai_description` 本期固定为 `skipped` / `""`** | T254 只负责采集与落库信封骨架，**语义补全是 T256 的活**（每批 1 次批量调用）。字段名**逐字**按信封写死，T257 前端 + T258 契约脚本按名核对。 |
| 11 | **本期刻意不动前端**，契约脚本**预期报红 1 处** | 前端 `MatchEntityDetail` 加三字段属 **T257**；契约锚点（19 / 31）属 **T258**。本期只改后端 → `scripts/check_frontend_contract.py` 报「`MatchEntityDetailOut ↔ MatchEntityDetail` 字段不一致」是**预期中间态**，T258 统一收口。若提前改前端会破 R12（文件数）与「纯后端」的任务边界。 |
| 12 | **AC-419 的用例章里补了一行真实内容** | 「整章全是编号图注」与 AC-422「整章洗空则回退未清洗结果」**语义冲突**：前者要求不产出实体，后者要求回退后产出实体。两条 AC 必须共存，用例改为「图注 + 一行真实内容」——此时清洗生效（不产图注实体）、也触发不了回退。**AC 文本未改**，改的是用例的构造方式。 |
| 13 | **变异测试脚本落在 `var/mutation_t254.py`**（不入版本库） | `var/` 是仓库的运行时产物目录（`.gitignore` 全量忽略）。变异脚本是**验证辅助物**，不是交付物——与 15 期 `var/mutation_contract_check.py` 同款处置。 |

### T255（迁移 0040：Prompt 升版 + 对齐单测）

> **用户 2026-12-16 评审裁定**：本节的「**两道护栏**」（原偏差 3）**改判类别**——
> 不是「实现偏离规格」，而是「**规格没覆盖『人工改过模板怎么办』这个场景**」，
> 属于**规格补强**（下表 S1 / S2）。其余各条仍是实施偏差。

#### 规格补强（用户 2026-12-16 评审裁定）

| # | 补强点 | 为什么 |
|---|---|---|
| S1 | **升版时「正文既不是 V1 也不是 V2 → 拒绝改写」** | 管理员能在系统设置页**自己改模板**。无条件覆盖 = 他的编辑**无声消失**。spec §4.2 只写了「更新后断言版本号」，没覆盖「人工改过模板」这个场景——补上后，迁移遇到这种模板会**报错让人知道**，而不是静默覆盖。 |
| S2 | **降级时「`version_no != 2 → 拒绝降级」**（P2-8） | 同上：管理员把模板改成第 3 版后，降级用 V1 覆盖会**静默抹掉他的编辑**。宁可让降级报错，人工处理。 |

#### 实施偏差

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **升版的 UPDATE 用「按名字匹配」**（`WHERE name = :name`），**不**用 0030 的「正文精确匹配」 | 0030 用 `WHERE system_prompt = :old` 精确匹配，正文对不上就**静默不更新**（迁移照样「成功」，模板没升级、版本号没 +1，无任何报错）。本迁移按 **spec §4.2** 的口径「按名字精确匹配」+ **更新后断言**。 |
| 2 | **V1 正文在 0040 里「刻意重抄一份」**，不 import 0037 | 迁移文件是**历史快照**。import 0037 会让「改 0037」连带改 0040——那等于让历史迁移跟着漂。两处各写一份，用「V1 常量与 0037 播种的那份**逐字一致**」的断言（AC-429）当防漂移的钉子。 |
| 3 | **升版幂等**（已是 V2 时版本号不推到 3） | 迁移可能被重跑（`alembic upgrade head` 幂等是常态）。若每次重跑都 +1，版本号会漂到 3、4、5，而正文没变——版本号失去意义（它要记录「这次用了第几版」）。 |
| 5 | **Prompt 拆成两段**：【实体抽取口径】+【后端清洗规则码】 | spec §4.2 只说「追加【实体抽取口径】段」。拆两段是因为两段回答**不同的问题**：前段是「模型该怎么做」（自然语言口径），后段是「后端会怎么清」（6 个规则码逐条对应）。**规则码必须逐条列出**——T255 的对齐单测要按**规则码**核对两边口径，混在一段散文里就核不了。 |
| 6 | **对齐单测的期望值写死字面量**（不从 `match_context` 导出） | `specs/验证约定.md` §3.8 铁律二：断言里直接用了被测代码的常量 → 删掉一个规则码时期望值跟着变少，用例照样绿（**用例数静默变少而全绿**）。期望清单写死在本文件里，删任一规则码 / 关键词都会红。 |
| 7 | **对齐单测加了「反向」与「独占一行」两条判据** | spec §7.3 的 AC-425 只说「**双向包含**」。实现成三条：Prompt 含每个规则码 / Prompt 含每个关键词（正向）、Prompt **不许出现未知规则码**（反向）、每个规则码在 Prompt 里**独占一行**（`- CODE：…`）——独占一行让「删掉某一行的说明」这种变异也能被抓到。 |
| 8 | **迁移往返用例用**子进程**跑 alembic**，不在父进程里跑 | `migrations/env.py` 里有 `fileConfig(config.config_file_name)`——它按 `alembic.ini` **重置整个 logging 配置**，且 `disable_existing_loggers` 默认 `True`。在父进程里跑一次 alembic，`app.incremental.match_context` 的 logger 就被**禁用**，后续用例的 `caplog` 断言（AC-422 的「保守回退必须打 WARNING」）**假红**——一个用例污染另一个用例。**这是本次实跑真踩到的坑**（首版三文件合跑时 AC-422 变红）。**已登记进 `specs/验证约定.md` §3.6**。 |
| 9 | **AC-429 的往返用例断言「库里 head == 0040」作为前提** | 迁移往返会改库（`downgrade` → `upgrade`），与 `db` 夹具的嵌套事务互相干扰（既有迁移用例的同款结论，见 `test_graph_snapshot_migration.py`）。用**独立连接 + 子进程**跑，并在跑之前先确认前提，避免「前提不满足时静默跳过」这种假绿。 |
| 10 | **五库逐个串行升级**到 0040 | T253 踩过的坑：两条 `check_migration.py --column` 并行会撞 DDL。升级同理——**逐库串行**，不并行。 |
| 11 | **本期不碰契约脚本**（仍报红 1 处） | 与 T254 同款：前端 `MatchEntityDetail` 加三字段属 **T257**，契约锚点（19 / 31）属 **T258**。本期只动迁移与单测，契约脚本状态与 T254 提交时**完全一致**（无新增红）。**用户 2026-12-16 评审确认属预期内**。 |
| 12 | **变异测试脚本落在 `var/mutation_t255.py`**（不入版本库） | 与 T254 同款处置：`var/` 全量忽略，变异脚本是验证辅助物不是交付物。 |

### T256（后端：留痕上移 + AI 语义补全）

#### 规格澄清（**不是偏差**，2026-12-16 用户确认）

> **`ai_status` 的三态口径（`generated` / `unavailable` / `skipped`）。**
>
> **spec §3.7 列了三个取值，但没说各自何时出现——这是规格的空白，实现填补了它。**
>
> | 取值 | 何时出现 | 语义 |
> |---|---|---|
> | `generated` | 进过补全清单**且**模型补出来了 | 「模型确实给了一句业务描述」 |
> | `unavailable` | 进过补全清单**但**没补出来（调用失败 / 返回非 JSON / 描述为空） | 「问了模型，它没给出可用描述」→ 带固定兜底文案 |
> | `skipped` | **根本没进清单**（普通中文功能名，没浪费一次调用） | 「压根没问模型」 |
>
> 三态分得清「模型补不出来」与「压根没问模型」——前端据此决定
> **显示橙色兜底提示**（`unavailable`）还是**留空**（`skipped`）。
> 与 T252 的 `is_root` 口径同类：**规格没说清的地方，实现定死并登记**。

#### 实施偏差

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **语义补全的 System Prompt 放模块常量**，**不进 `prompt_templates`** | 模板表里放的是「匹配助手」的 Prompt（讲 modify / depend / null 的判定），语义补全问的是**另一个问题**。新增一条模板要**加一个迁移（0041）**——而本期任务清单里没有这一项。「改文案不用发版」的好处在这里让位给「本期范围可控」。**代价**：文案改动要发版（不是数据迁移）。**后续触发条件（2026-12-16 用户确认）**：若要支持**文案热改**（管理员在系统设置页改补全 Prompt，不用发版），需**加 0041 迁移**把 `MATCH_SEMANTIC_SYSTEM_PROMPT` 移入 `prompt_templates`——这是 16 期的明确触发条件，不是本期欠账。 |
| 2 | **`ai_status` 实现成三态**（`generated` / `unavailable` / `skipped`） | **规格澄清项，不是偏差**——见上方「规格澄清」整节。实现口径：**进过补全清单且补出来了** → `generated`；**进过清单但没补出来** → `unavailable`（带固定兜底文案）；**根本没进清单**（普通中文功能名，没浪费一次调用）→ `skipped`（描述留空）。 |
| 3 | **Mock 的 `[MATCH_SEMANTIC]` 分支默认返回**空数组** | Mock 说不了业务语义，编一个假描述出来只会让 e2e 与单测「看起来成功」。空数组 = 「模型没给出描述」→ 调用方写兜底文案。需要「补出描述」的场景用 `MockProvider(queue=[...])` 显式喂。 |
| 4 | **触发判据排除「通用品类词」与「列名」**（表格末列） | spec §3.7 的触发条件是「该行没有可用描述」。**理由**：表格末列若是 `新增`（变更类型）或 `变更类型`（列名），**虽有中文但不构成业务描述**——**表格末列是列名或品类词时，不能当作「已有描述」**：拿它当「已有描述」会让补全**不触发**，用户看到的还是「新增」这种废话。实现成**列举 + 长度门槛双保险**：`_GENERIC_CELL_VALUES` 列举已知品类词，末列**短于 6 字**一律不算描述（业务描述通常是一句话）。 |
| 5 | **普通中文功能名不触发补全** | spec §3.7 的触发条件是「接口路径 **或** 表格行」。普通功能名（`回收站列表`）**本身就是中文**，模型补不出比原文更好的话——纯浪费一次调用（每批 +20~60 秒）。实现严格按 spec 的两类触发，不扩大。 |
| 6 | **`index` 的护栏做成「两道」**（范围检查 + 键存在性检查） | 范围检查（`0 <= index < total`）挡越界；键存在性检查（`index not in result`）挡越界 + 重复。**只做一道**的话另一道会兜住——变异测试首版就撞上了这个（§5 已登记）。两道都做，语义也更清楚。 |
| 7 | **重复 index「第一条有效值胜出」** | spec 没写重复怎么办。取**第一条**而不是最后一条：模型输出顺序即它的推理顺序，先写的更可信；后写的视为重复噪声。 |
| 8 | **`index` 必须是 `int` 且**排除 `bool`** | Python 里 `isinstance(True, int)` 是 `True`——不排除的话 `{"index": true}` 会被当成 index 1，**静默写错实体**。 |
| 9 | **草稿 `description` 只在**创建时**写初始值** | spec §10 的风险「草稿 description 覆盖用户编辑」——若每次读都从 `context_text` 回填，用户改过的描述会被 AI 描述冲掉。实现只在 `create_draft` 时写一次，之后以**用户值为准**。 |
| 10 | **T256.1 与 T256.2 拆两个提交**，`service.py` 在两个提交里都改 | 任务清单要求拆两个提交。`service.py` 的两处改动（留痕上移 / 语义补全接线）在**同一个函数体内**，无法用 `git add -p` 干净拆分。做法：T256.1 提交时**临时回退** T256.2 的 service.py 部分（用备份文件），T256.2 提交时再恢复——**两个提交各自都是完整可跑的状态**（T256.1 提交后 `test_match_api` / `test_match_drafts` / `test_match_run_logs_api` 112 条全绿）。 |
| 11 | **留痕常量 `MATCH_RUN_LOG_TASK_TYPE` 留在 `matcher.py`** | plan §2.6 第 3 条要求「常量保留在 `matcher.py`，由 `service.py` 引用，避免两处字面量」。虽然写入点搬到了 service，**常量没搬**——搬了就变成两处出处。 |
| 12 | **变异测试脚本落在 `var/mutation_t256.py`**（不入版本库） | 与 T254 / T255 同款处置。 |

### T257（前端：Tab ② 详情抽屉 + 草稿描述回显）

> **拆两个提交**：T257.1（后端读路径，4 文件）/ T257.2（前端 + e2e，4 文件）——
> 各 ≤5，满足 R12。T257.1 必须先落：**前端要靠 `source_match_result_id`
> 才能定位详情**，没有它抽屉拿不到数据。

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **T257.1 补了后端读路径**（`new_drafts.py` / `schemas.py` / `impact_router.py` 3 处），**任务卡原以为纯前端** | 任务卡只列了 4 个前端文件，但**「草稿 → 匹配结果行」的指针从未暴露给前端**：`NewDraftOut` 无此字段、`list_drafts` 也不返回。而 `GET /match-results` 按 AC-394 只收 `changed/affected`，前端拿不到 `new` 行 —— **没有任何纯前端路径能拿到这个 id**。抽屉的数据源必须由后端提供。**2026-12-16 用户拍板**：走「最小读路径改动 + 拆两提交」。 |
| 2 | **R1 / R4 由「机械检查非空」改为「意图口径」** | R1（`impact_router.py` 零改动）与 R4（`new_drafts.py` 零改动）的**意图**是「**旧链路行为零改动**」与「**写路径零改动**」，不是「这两个文件一个字节都不能碰」。本次改动**只做加法式响应字段**：`new_drafts.py` 只在 `list_drafts`（**只读**）多返回一行；`create_draft` / `update_draft` / `skip_draft` / `adopt_draft`（**写路径**）**一个字节都没动**。**用户 2026-12-16 评审确认**：机械检查非空会让「加一个只读字段」这种零风险改动也红线告警——**红线要守的是意图，不是文件路径**。 |
| 3 | **红线 #15「既有测试仅 3 条改动」→ **第 4 条** | `tests/incremental/test_impact_api.py::test_new_drafts_list_pagination` 是**严格集合相等**断言（`set(item) == {...}`），响应加字段必然转红——与 15 期 T246 加 `parent_module_name`（迁移 0038）、T253 加 `source_match_result_id`（迁移 0039）时的处理**完全同款**，是**预期更新**不是缺陷。spec §7.1 的三条是**「需要主动说明的既有断言变更」**，本期这条属**同类**（已在提交说明与本文登记）。 |
| 4 | **`NewDraftOut` 的 3 处构造（列表 / 编辑 / 丢弃）全部补了该字段** | 列表走 `NewDraftOut(**item)`（`list_drafts` 的 dict），编辑 / 丢弃是**逐字段手写构造**——三处口径必须一致，否则同一个字段在不同端点有不同的值（前端 PATCH 后的返回值与列表值不一致会让人以为「字段被清空了」）。**加法式**，旧字段零改动。 |
| 5 | **描述列的「AI 推导」标签用**普通灰色** Tag**，不用醒目色** | 描述**可能是用户编辑过的**（T256 只在创建时写初值，之后以用户值为准）——标成醒目色会误导用户以为「这条是 AI 的、别信」。灰字 + 灰色标签 = 「提示」而非「警告」。**标签只在「有描述且有指针」时显示**：没描述（`—`）或存量草稿（无指针）都不该挂这个标签。 |
| 6 | **AI 段的三态各有各的展示**（`generated` 正文 / `unavailable` 橙色 Alert / `skipped` 占位文案） | AC-428 只钉住 `unavailable` 必须是橙色 Alert，但**三态混成一种展示**会丢掉「压根没问模型」与「问了但没补出」的区分——前者不该让用户以为是模型失败。`skipped` 用中性灰 Tag + 一句说明（实体名本身是中文描述，无需补全）。 |
| 7 | **抽屉按 `key={detailDraft?.id}` 重挂载** | 切草稿时若不重挂载，抽屉里的 `detail` 状态会**留着上一条**——用户点第二条、看到的还是第一条的上下文（**串味比空白更糟**）。`key` 变化 → 组件重挂载 → state 自然清空。 |
| 8 | **原文段用 `monospace` + `pre-wrap` + `word-break: break-all`** | 上下文是**逐行原文**（表格行带 `【表头】` 与 `|`）。默认字体 + 折叠会让**表格的列对应关系彻底丢失**——用户读不出「哪一列是说明」。`pre-wrap` 保留换行，`word-break` 防长接口路径撑破抽屉。 |
| 9 | **e2e 新建独立文件** `test_match_draft_detail_ui.py` | 与 T250 / T252 同款理由（验证约定 §4.4.1）：`test_match_batch_view_ui.py` 是 T247 的 AC-399/400/401 回归防线、`test_match_aggregate_view_ui.py` 是 T250 的防线——**那些断言不许被本期改动碰**。 |
| 10 | **e2e 造数走**手写 SQL**（不用 `seed_match_results` / `seed_new_draft`） | 两个 helper 都**不支持 `context_text` / `source_match_result_id` 列**（15.5 期 T254 / T253 才加的），而本用例要的就是「抽屉里能看到原文上下文」+「草稿回指结果行」。**helper 是通用造数，不该为单个用例加参数**。 |
| 11 | **e2e 里等 `match-stats` 可见再切 Tab ②** | Tab ② 是 `disabled: !tree` ——**批次树没加载出来时它是禁用的**，点击无效、面板不渲染（首版实跑报 `element(s) not found`，3 条红）。`match-stats` 是「`tree` 已加载」的可靠信号（它在 `tree && viewMode==='batch'` 条件下渲染）。**这条坑与 §4.4.1.2 是同一类**：等「依赖加载完成」的信号，不要等「目标元素」。 |

### 15.5 hotfix · L2 约束词护栏从「改判」降级为「仅提示」

> **触发**：15.5 收尾前在**真实文档**上发现真 bug。
>
> **现象**：全新功能「文件分享」（链接携带 6 位提取码，可设置有效期
> 1/7/30 天或永久、访问上限不限/5 次/20 次）——
> - 模型判定 `match="null"`（新增），**理由写得完全正确**：
>   「候选基线中不存在文件分享、外链分享或分享权限管理功能；
>   该需求属于新增的业务功能，而非对候选基线既有功能规则的修改或扩展」；
> - **但 L2 护栏的「约束词强制 modify」因为描述里含「有效期」「访问上限」
>   → 强制改判为 `category=changed`**；
> - 结果：全新功能被判成「变更」，还匹配到了不相干的基线
>   「功能点 · 拖动本地文件到网盘窗口」。
>
> **根因**：L2 护栏「约束词强制 modify」**无条件生效**——不管模型判了什么，
> 只要约束词命中就改判。① **越权**：模型已看过候选清单、语义判定为 null
> （全新功能），护栏无视这个语义判定；② **不区分**：「约束是已有功能的
> 规则改动」（登录失败次数从 5 改 10）vs「约束是新功能的一部分」
> （文件分享链接有效期 7 天）——词表区分不了，一律判 modify。
>
> **护栏的意图是对的**（12.10 期为了解决「参数 / 阈值类改动被模型误判为
> null」），**但实现越权了**。

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **R3 红线破例**：`matcher.py` 的 L2 护栏「约束词强制 modify」**从「改判」降级为「仅提示」** | **2026-12-16 用户拍板**。R3「`matcher.py` L2 词表与判定顺序零改动」本期破例——**理由是发现真 bug，不修的话所有「新功能带约束词」的实体都会被误判成「变更」**（本期的 Prompt 升版 T255 让模型判得更准，反而暴露了这条护栏的越权）。**破例的范围严格限定**：只改护栏 ③ 的**行为**（改判 → 提示），**三张 L2 词表（约束词 / 运维侧词 / 入口词）与判定顺序一个字节没动**。 |
| 2 | **护栏 ③ 不再改判 `category`**，改为**只写提示留痕** `constraint_keyword_hint` | **两条理由**：① **词表判据太粗糙**——同一个词在两种语境里含义完全不同，靠词表**不可能**区分（这是根因，不是实现瑕疵）；② **改判后用户无法纠正**——主表的 `changed` 行**没法改成 `new`**，那比「模型判错」更严重（用户被锁死在错误结论里）。**降级为提示后，用户在 Tab ② 的草稿队列里能直接看到并处理**，改判造成的「死局」消失了。 |
| 3 | **提示码用新码 `constraint_keyword_hint`**，**不复用旧的 `forced_modify_by_constraint_keyword`** | 旧码的语义是「**强制改判**」——「forced_modify」这个词在新行为下**不成立**。复用旧码会让前端把「仅提示」渲染成「护栏改判」（用户以为结论被程序动过）。**旧码常量保留但不再写入**：库里**已有**的历史行带着它（前端要能把它渲染成「护栏改判」而不是裸码），删掉常量会让「这个码从哪来」失去出处。 |
| 4 | **新增提示码 `GUARD_CONSTRAINT_HINT`**（`app/incremental/matcher.py`），**不放 `match_prompt.py`** | 提示码是**护栏留痕**（写 `guard_note`），与 `MATCH_LOW_CONFIDENCE` / `MATCH_CANDIDATE_OPS_SIDE` 同一族——它们都在 `matcher.py`。`match_prompt.py` 放的是**词表**（`CONSTRAINT_KEYWORDS` 等），提示码放那儿会与「词表 vs 留痕」的分层混掉。 |
| 5 | **候选清单为空时不再按越界丢弃**（原来「约束词实体强制改判为变更，但候选清单为空，无法确定目标」） | 护栏**不再需要兜底目标**（不改判了）→ 没有目标就不需要兜底 → **正常落库**。原逻辑是「改判需要目标，目标来自候选清单」——前提没了，丢弃也就没了。**新增用例覆盖**。 |
| 6 | **前端【来源】列从 2 种变 4 种**（护栏改判 / 护栏提示 / 待人工确认 / 模型判定） | **留痕 ≠ 改判**。原实现只要 `guard_note` 有值就显示紫色「护栏改判」——那会把**低置信标记**也说成「改判」（低置信**没动**结论）。降级后**必须**把「提示」与「改判」分开渲染，否则用户看到「护栏改判」会以为模型判的东西被程序动了。新增 `guardNoteSource()`（`matchMeta.ts`），**优先级：改判 > 提示 > 低置信**（改判最需要被看见）。 |
| 7 | **详情抽屉的段标题从「护栏改判 / 剔除留痕」改为「护栏留痕（改判 / 提示 / 剔除）」**，空态文案从「无护栏改判 / 剔除留痕」改为「无护栏留痕」 | 同 #6：段标题必须涵盖它现在装的**全部三类**留痕。**既有 e2e 断言同步更新**（`test_match_analysis_ui.py` 断言的是那句文案）。 |
| 8 | **e2e 事故用例的 oracle 换契约**（`test_incremental_legacy_migrated_ui.py`） | 原 oracle 是「**changed 条数 > 0** + 每条带 `forced_modify_by_constraint_keyword` 留痕」——那是**改判**时代的契约（还专门解释过「为什么 changed 不能断言 0 条」）。新契约：**changed 恒为 0 条**（Mock 默认 `match="null"`）+ 约束词实体**落在 `new` 里**且**带 `constraint_keyword_hint` 提示留痕。**新增 `_hinted_rows()` helper**（查库拿留痕原文——页面上只有一个 Tag）。 |
| 9 | **`test_ac_378_constraint_entity_forced_to_changed` 改名**为 `test_ac_378_constraint_entity_is_hinted_not_forced_to_changed` | 用例的**语义完全反转**（原：判 null + 约束词 → 强制 changed；新：判 null + 约束词 → 仍 new + 提示）。**改名是必须的**：名字与断言相反会让人**误以为测试没生效**（读代码的人会按名字理解行为）。**AC-378 的原文（15 期 spec）已被本期 hotfix 推翻**——见下方「规格变更登记」。 |
| 10 | **`GUARD_FORCED_MODIFY` 常量保留**（不再被写入） | 见 #3。**删掉它会让库里历史行的留痕码失去出处**，且 `matchMeta.ts` 仍要按它渲染历史行。**不删、不写**——两种状态都合法。 |
| 11 | **Prompt 正文未改**（迁移 0040 仍逐字有效） | 核对过：0040 的 Prompt 里**已经**写了正确口径——「参数/约束类变更判定：当新需求实体是规则（如限制次数、时效）时，一律判 modify（changed），不是 new。**只有该功能本身在候选基线里不存在时，才判 new**。」模型**判对了**（文件分享判 null），是**护栏无视了它的正确判定**。**改 Prompt 反而会引入 0041 迁移 + 破坏 T255 的 V2 逐字锚定**——**根因在护栏，不在 Prompt**。 |

#### 规格变更登记（**AC-378 的原文已被本期 hotfix 推翻**）

| 项 | 内容 |
|---|---|
| 原 AC-378（15 期 spec §7.3） | 「给定一个**参数 / 阈值 / 次数类**需求实体（名含「次数」「上限」「时长」「阈值」「有效期」「频率」「重试」「超时」「锁定」）且模型判 `match="null"` / 当执行 L2 护栏 / 则该条被**强制改判**为 `category='changed'`，`guard_note='forced_modify_by_constraint_keyword'`，**不判为新增**」 |
| 现行口径（15.5 hotfix） | 同一条输入 / 当执行 L2 护栏 / 则该条**保持模型判定**（`match="null"` → `category='new'`），**并**在 `guard_note` 留 `constraint_keyword_hint` 提示（建议人工确认），**不改判**。 |
| 变更原因 | 真 bug（见上方现象）：约束词护栏**越权**推翻模型的语义判定，且**改判后用户无法纠正**。 |
| 影响面 | `app/incremental/matcher.py` 护栏 ③；`web/src/pages/{matchMeta.ts,MatchEntityTable.tsx,MatchTraceDrawer.tsx}`；`tests/incremental/test_matcher_guards.py`；`tests/e2e/{test_incremental_legacy_migrated_ui.py,test_match_analysis_ui.py}`。**L2 三张词表与判定顺序零改动**（R3 的其余部分仍守住）。 |
| 代价（登记） | 「真的只是规则改动、却被模型误判为 null」这类**漏判**不再被护栏兜住——由**人工确认**兜（模型判 null 时实体进 Tab ②，用户在草稿队列里能直接看到）。**这个代价是有意的**：护栏越权造成的误伤（本次真 bug）**比**漏判更严重——漏判用户能发现并处理，越权改判用户**改不回来**。 |

#### 「反刷」：把变更**回刷到上游规格**（2026-12-16 用户确认）

> **为什么必须反刷**：变更只登记在 15.5 的 tasks.md 里，**上游规格（15 期）仍写着
> 已被推翻的旧规则**——后来人（或 AI）读 15 期 spec 照着实现，**会把刚修掉的
> bug 再犯一遍**。**登记在下游、上游仍有效 = 没修**。

**反刷的落点（5 个文件）**：

| 文件 | 落点 | 反刷方式 |
|---|---|---|
| `specs/15-incremental-analysis-refactor/spec.md` | §3.2.1 护栏映射表那一行 | 就地加 `⚠️ **已被 15.5 hotfix 推翻，见下表**` |
| 同上 | §3.2.1 判定顺序代码块 | 保留原文 + 加引用块说明「第三道已改为约束词提示，其余四道不变」 |
| 同上 | **新增 §3.2.2「约束词护栏的口径变更」** | **现行口径的权威落点**（原口径 / 现行口径 / 变更原因 / 为什么是「仅提示」而非「加前置条件」/ 代价 / 实现落点 / 完整登记） |
| 同上 | §7.3 C 组的 **AC-378** | 就地标注 `⚠️ **已被 15.5 hotfix 变更——原文保留供追溯，不是现行口径**` + 原文 + 现行并列 |
| 同上 | §10 风险表第 7 条（词表过宽） | 追加 hotfix 后的口径指向 |
| 同上 | §3.2 L1/L2 分层表 | 「参数/阈值类一律 modify」追加降级标注 |
| `specs/15-incremental-analysis-refactor/plan.md` | §7.1 变异测试清单 | 用例名已改名且语义反转 → 标注「现行变异是『把仅提示改回改判』」 |
| `specs/15-incremental-analysis-refactor/tasks.md` | §2 T234 的三条实现描述（判定顺序 / `guard_note` / AC-378）+ §3.7 实跑核对点 | 逐条就地标注现行口径 |
| 同上 | §5 验证记录表头 | **加表头说明「本表是历史记录，不回改」** + 指向现行口径 |
| `specs/15-incremental-analysis-refactor/收官总结.md` | §2.2 的 L1/L2 分层表 + 判定顺序代码块 | 同 spec.md 的做法 |
| `specs/15.5-incremental-match-polish/spec.md` | N10（不改 L2 词表） | 追加 **R3 破例标注**（本期破了护栏 ③ 的行为，词表与顺序仍零改动） |

**反刷的三条原则**（本次执行时总结）：

| # | 原则 | 为什么 |
|---|---|---|
| 1 | **保留原文 + 就地标注**，不删改历史 | 删了就**看不出「当时为什么这么定」**；标注能让读者一眼分清「原文」与「现行口径」 |
| 2 | **新增一节写「现行口径」**（不只在原地加标注） | 只有标注的话，读者要**在多处标注之间跳**才能拼出现行规则。新增 §3.2.2 给一个**权威落点** |
| 3 | **历史验证记录不回改**，只加表头说明 | §5 的 T234 那行是「**当时确实这么实现、这么验证过**」的证据——**改它等于伪造历史**。让它保留原样，用表头说明「已被推翻，现行口径见 X」 |

### T258（收尾：契约脚本 + 全量回归 + 真实文档重跑 + PROGRESS 登记）

| # | 偏差 | 为什么 |
|---|---|---|
| 1 | **「3.2 章清洗前 15 → 清洗后 ≤ 11」的实测是 15 → 13**（差 **2**，不是 ≥ 4） | **spec 的预估不是实测值**——这个数字是**写规格时目测的**，没跑过代码。实测：3.2 章（含 4 个子章）**恰好 15 行 / 15 条实体**（「15 条」对上了），但只清掉 **2 条**（`表6  CB-02接口变更` 图注 + `接口名 \| 方法 \| 变更类型 \| 说明` 表头）。spec 预期的另外 2 条垃圾——「**表格分隔行**」「**整段正文**」——**在 DOCX 里根本不存在**：DOCX 表格被转成 markdown 风格（**无分隔行**，分隔行是 PDF 才有的）；而那 7 条长句（变更前 / 变更后 / 状态语义 / 递归删除 / 保留与清理 / 同名冲突 / 操作权限）是**真实的业务规则段**，不是垃圾。**结论：清洗本身是对的，是 spec 的数字估错了**。**不擅自改 spec 原文**（改了就看不出「当时为什么这么估」），在此登记偏差。 |
| 2 | **契约脚本的字段组是 31，不是 tasks.md 预估的 25 + 4 = 29** | tasks.md §T258 写「`PAIRS` +4、`PAGE_PAIRS` +2」——但那 4 对是**写规格时的预估**。实测：后端 **21 个** `Match*` schema × 前端 **18 个** `Match*` 接口穷举比对，**15 对同名可配且全部字段一致、0 不一致**；另有 **3 对名字不一致**的（`MatchAnalysisOut↔MatchAnalysisCreated` 7 字段 / `MatchScopeRunOut↔MatchScopeRunResult` 3 / `MatchAggregateOut↔MatchAggregatePage` 6）也全部一致 → 共 **6 对新配**（PAIRS +4 / PAGE_PAIRS +2）。**漏配一对 = 少查一处**，宁可多配。 |
| 3 | **新增独立的端点族判据 `_MATCH_PROJECT_PATH`**（不塞进旧的 `_MATCH_ANALYSIS_PATH`） | 15.5 期新增的 3 个端点（`match-batches` / `match-aggregate` / `match-analyzed-chapters`）挂在 **`/incremental/` 下、不在 `/incremental/analyses/` 下**——它们是**项目级**的（不是「某一次分析的」）。旧的判据要求路径含 `analyses/{X}/` → **前后端都会漏收** → 集合比对显示「一致」但**一个都没查**（**假绿**）。这是「端点族判据必须前后端共用同一套」（验证约定 §3.7 铁律一）的一个真实反例。 |
| 4 | **真实文档重跑**复用已有基线**（项目 32529 的 PDF 推导快照 18645 + 已生效 DOCX 版本 25169），**没有重跑 PDF 推导** | 完整链路要 **29+ 次模型调用**（还要重试），而 15.5 期改的是**增量那一段**（清洗 + 上下文 + 语义补全），不是推导。复用已验证过的基线省掉几十次调用，**且验收目标一个不落**。 |
| 5 | **分析根必须勾「本章 + 它的子章」**（首版只勾 `3.2` 本章 → **0 个实体**） | DOCX 解析时**父章的 `content` 是空的**（正文全在 `3.2.1`~`3.2.4` 子章里）——只勾父章会「0/0 个实体」，什么也验不到。**这与量化的 3.2 章口径必须一致**（含子章合并），否则两处数字对不上。 |
| 6 | **验收脚本的噪声判定直接调后端**`classify_noise`**（不另写一套判据） | 首版用「看实体名像不像表头 / 图注」的启发式——**自己另写一套判据 = 自己骗自己**（清洗规则改了、判据没改，就永远「绿」）。改成：把实体名还原成行、放回它所属章节的**原始行数组**，跑**后端同一套** `classify_noise` → 命中任何规则码 = 清洗漏了。实测**噪声残留 0 条**。 |
| 7 | **语义补全的验收要额外勾两章「接口表没有中文说明」的章**（3.1.3 / 3.5.3） | 3.2 章的接口表**自带说明列**（`分页查询回收站，返回filelist、total`）→ 按 spec §3.7 触发判据判为「已有可用描述」→ **不触发**补全（`ai_status='skipped'`）。要验「语义补全真的产出了人话」，必须挑**说明列没有中文**的接口表（`接口名 \| 方法 \| 请求数据 \| 返回数据` / `接口名 \| 方法 \| 说明 \| 主要参数`——末列全是字段名）。**这不是绕过判据，是把判据的两条分支都验到**。 |
| 8 | **「至少 1 条接口实体 `ai_description` 非空」的验收加了三道门槛**（不是兜底文案 / 不是原文照抄 / 有中文且 ≥ 8 字） | 「非空」太弱——兜底文案「原文档未提供业务描述，建议人工核实」**也是非空**。加上三道门槛后，实测 8 条接口实体的描述**逐条人工读过**（如 `/file/share/create` → 「为指定文件创建带有效期、访问次数及权限限制的共享链接，供用户获取和访问文件。」）。 |
| 9 | **T258 的 e2e 收尾断言**写进既有文件 `test_match_batch_view_ui.py`**（不新建文件） | 与 T250 / T252 / T257 的「新建独立文件」**看起来相反**，但这里的断言**针对的就是 T247 的行为**（刷新成功后清掉「进度不可用」红条）——它是 **T247 偏差 #3 的补测**，本来就该在 T247 的防线文件里。**新建文件反而会让人找不到它守的是哪条**。 |
| 10 | **收尾断言按「样式类」判红条**（`.ant-alert-error` / `.ant-message-error`），**不按文案** | 文案会随版本变，样式类不会。「残留红条」的本质是**红色的错误提示条**，它写什么字不重要。按文案判会随文案调整误报 / 漏报。 |
| 11 | **T247 偏差 #3 此前只有前台截图守着**（没有 e2e 防线），T258 补上 | 「刷新成功后清掉 `progressUnavailable`」这条行为**从来没有 e2e 断言**——只靠人工看截图。删掉 `setProgressUnavailable(false)` 用例**不会红**。T258 补的收尾断言把它钉住（**变异测试已验证**：删掉那一行 → 用例红 `AssertionError: Locator expected to have count '0'`）。 |
| 12 | **后端全量本轮 0 红**（`2783 passed / 0 failed`），比 tasks.md 预估的「允许 1 条后端存量红」更干净 | 已登记的存量红第 3 条 `test_ac_185_timeout_kills_the_child_process` **本轮未复现**。**它仍是登记在册的稳定红**（stash 复核过：stash 掉本期全部改动后单跑仍红 → 非本期引入），随时可能复现——**登记不修**的口径不变。 |
| 13 | **T258 拆成 4 个提交**（契约脚本 / e2e 收尾断言 / PROGRESS 登记 / 规格回填） | 收尾任务**同时动了 4 类东西**（脚本 / 用例 / 看板 / 规格），一个提交会让「哪些是本期改动」不可见。拆开后每类改动都能单独 review。 |
| 14 | **e2e 全量 2 红 = 登记清单里的那 2 条存量红**（`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`），**后端全量 0 红** | 清单里登记的是**同名不同文件**（清单第 1 / 2 条写的是 `test_incremental_legacy_migrated_ui.py::test_ac_31_lifecycle*` / `::test_ac_33_34_archived*`，实跑红的是 `test_projects_ui.py::test_ac_33_34_archived_project_ui` 与 `test_smoke.py::test_ac_31_project_lifecycle_ui`）——**同一条业务断言（项目归档后状态显示「已归档」）的两个入口**，失败信息完全一致（`Locator expected to contain text '已归档'` / `element(s) not found`）。**15.5 期对项目列表页零改动**（`git diff web/src/pages/ProjectListPage.tsx` 为空），引入该筛选的提交早于本期起点。**不修**（属项目列表页归属期，避免混入无关改动）。 |







