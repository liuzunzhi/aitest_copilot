# 15.5 期 · 增量分析「精准比对」体验补全 · 技术方案（plan）

> 配套 `spec.md`（范围与 AC-399 ~ AC-432）、`tasks.md`（T247 ~ T258）。
> 方案推演稿：`.trae/documents/15.5-incremental-match-polish-draft.md`。
> **本文只讲技术落地，不写业务代码。**

---

## 1. 【用户点名的问题】逐条正面回答

### 1.1 为什么 3.2「失败」却把 3.1 的记录清空了？

| 环节 | 事实 | 修复 |
|---|---|---|
| 后端 | 13369 **成功**（253.3 秒，`llm_run_logs` succeeded） | 无需修；但把运行状态**落库**，让前端能看到 running/failed |
| 前端轮询 | `PROGRESS_POLL_TIMEOUT=180_000` 先到点 → 判「进度不可用」→ 停轮询 | **60 分钟**（D1，算式见 spec §8） |
| 前端结果 | `finishRun` 失败也 `loadAnalysis` → 空结果覆盖 | 失败**只弹错不重载** |
| 前端选批 | 页面只加载最新一条 → 13369 的空结果顶掉 13360 | 批次下拉，默认最新、可切回 |

### 1.2 用户钉死的 4 点，本方案怎么落

| # | 钉死点 | 落点（文件 / 函数 / 用例） |
|---|---|---|
| 1 | `classify_noise(lines, index)` 返回命中**只不抽实体**，不物理删行 | `match_context.extract_entities` 里 `if code := classify_noise(lines, i): continue`；`lines` 全程只读（§2.4） |
| 2 | `示例：` 无后继代码块时**不丢** | `CODE_BLOCK_LEAD` 判据要求「下一非空行是代码块起始」（§2.4）；双防线互补写在 spec §3.6，用例 AC-421 |
| 3 | `清单2如下：` 双重命中取规则 1 | 规则顺序固定 `CAPTION_NUMBERED` 先判；参数化用例 AC-423 |
| 4 | Prompt 关键词 ↔ `NOISE_RULE_CODES` **双向包含**写成正式单测 | `tests/incremental/test_match_prompt_alignment.py`（T255，AC-425） |

### 1.3 为什么「已分析」口径必须是 B（只算 succeeded）？

- 若只看 `root_chapter_ids`：**建了记录就跑挂**的批次也会把章节标成「已分析」→ 用户看到角标不再重跑 → 问题被掩盖。
- 落库状态（D6）之后，`status='succeeded'` 是唯一可信的「跑完了」信号。
- 未跑（`pending`）/跑挂（`failed`）都不算已分析——语义正确，且与 AC-417 一致。

---

## 2. 技术方案

### 2.1 决策一：运行状态落库（D6）

**方案对比**

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| A（否决） | 不落库，页面靠进度快照猜 | 零改动 | 进程重启/换页就丢失；「已分析」无从判断 |
| **B（采纳）** | `pending → running → succeeded/failed` 写 `incremental_analyses.status` | 复用既有列与 CHECK；批次列表/角标都有据可依 | 改 2 条既有断言（§spec 7.1） |

**写入点（三处，各一次）**

```
create_match_analysis        status='pending'      （请求事务内）
prepare_scope_run / router   status='running'      （请求事务内，先 commit 再起线程）
run_scope_match_async._job   status=succeeded/failed（**提交之后**，独立 session_scope）
```

**关键实现约束（必须照做）**

1. `succeeded/failed` **不能在 `execute_match_run` 的事务里写**——异常会回滚掉 failed 本身。
2. 后台线程里更新状态要用**新的 `session_scope()`**（`_job` 里已有成功后的收尾段，把状态写在那里）。
3. `failed` 时的 `error_code/error_message`：`AppError` 取 `exc.code/exc.message`；其他异常固定 `LLM_CALL_FAILED` + `匹配执行失败：{exc}[:200]`。
4. **不新增字段**：`finished_at` 已存在，成功/失败都更新。

### 2.2 决策二：累加视图用 SQL 窗口函数（D2）

**方案对比**

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| A | Python 拉全量后 dict 去重再分页 | 代码短 | 分页/计数在内存做；筛选要全表扫；批次一多就慢 |
| **B（采纳）** | `ROW_NUMBER() + COUNT()` 单条窗口 SQL | 计数正确、可下推筛选、能分页 | SQL 稍长，必须防「先分页再合并」 |

```sql
-- ① 范围：**不过滤 category**（new 必须参与排名，否则「最新是 new」判不出来 → AC-412 必挂）
WITH scoped AS (
  SELECT r.*, a.id AS batch_id
  FROM incremental_match_results r
  JOIN incremental_analyses a ON a.id = r.analysis_id
  WHERE a.project_id = :pid
    AND (:vid IS NULL OR a.document_version_id = :vid)     -- 可选
    AND (:rev IS NULL OR a.baseline_revision_id = :rev)    -- 可选
    AND a.template_id = :template_id
    AND r.status = 'active'
),
-- ② 代表行：全类别上排名
ranked AS (
  SELECT s.*,
         ROW_NUMBER() OVER (PARTITION BY entity_type, entity_name
                            ORDER BY batch_id DESC, id DESC) AS rn,
         COUNT(*)     OVER (PARTITION BY entity_type, entity_name) AS batch_count,
         MAX(batch_id) OVER (PARTITION BY entity_type, entity_name) AS latest_analysis_id
  FROM scoped s
),
representative AS (SELECT * FROM ranked WHERE rn = 1)
-- ③ 展示过滤：排在排名之后
SELECT * FROM representative
WHERE category IN ('changed','affected')
ORDER BY latest_analysis_id DESC, id DESC
LIMIT :limit OFFSET :offset;
```

- **总行数**（`total`）：`SELECT COUNT(*) FROM representative WHERE category IN ('changed','affected')`——**必须复用同一个 `representative` CTE**，否则「先分页再去重」会算错（AC-411）。
- **轨迹**：`SELECT entity_type, entity_name, analysis_id, category FROM scoped WHERE entity_type/entity_name IN (本页 keys)`，**含 `new`**（AC-412 要求轨迹能读到 `B2 新增`）；按 `(entity_name, analysis_id)` 升序。不塞 `GROUP_CONCAT`（难解析、易截断）。
- **来源版本**（D8）：按本页 `latest_analysis_id` 批量查 `analyses.document_version_id → document_versions.version_no`（一次 `IN`，不 N+1），前端拼 `V{n}`。
- **统计**：对 `representative` **过滤后**的行做 `SELECT category, impact_level, confidence, COUNT(*) ... GROUP BY`；`deduped_from = SELECT COUNT(*) FROM scoped`（含 `new` 的原始行数）。
- **`stats.deduped_count`** 必须等于 `total`（同一口径，两者不符即为 bug）。
- **信封**：`{items, total, page, page_size}`，复用既有 `_page()`。

**新模块**：`app/incremental/aggregate.py`

| 函数 | 职责 |
|---|---|
| `resolve_match_template_id(session)` | 按名字取模板 id（带 `lru_cache`? 不——session 绑定，直接查，成本是一次主键级查询） |
| `list_batches(session, *, project_id, document_version_id, baseline_revision_id)` | 批次列表 |
| `list_aggregate(...)` | 去重分页 + 轨迹 + 文档名 |
| `aggregate_stats(...)` | 统计 |
| `list_analyzed_chapters(session, *, project_id, document_version_id)` | 已分析章节 |

> 放独立模块（不是 `match_router.py`）：16 期测试点聚合要搬这套查询（spec §11）。

### 2.3 决策三：已分析章节单开端点（而不是扩 `scope-tree`）

| 方案 | 结论 |
|---|---|
| 扩 `scope-tree` 加 `analyzed_chapters` | ❌ 该响应被 e2e 与契约脚本逐字段断言，动它牵一片 |
| **单开 `GET /match-analyzed-chapters`** | ✅ 只读、结构简单、前端一次请求两处复用（角标 + 批次糖） |

SQL：`SELECT json 里的 root_chapter_ids` 无法直接展开 → 用 `analyses` 行取 `root_chapter_ids` 后在 Python 里展开（批次数很少，一次查询即可）。

```python
rows = session.execute(select(IncrementalAnalysis.id, IncrementalAnalysis.root_chapter_ids,
                              IncrementalAnalysis.created_at)
                       .where(... document_version_id=..., template_id=..., status='succeeded'))
# 展开：chapter_id -> [ (analysis_id, created_at) ]
```

### 2.4 决策四：清洗函数签名与判定细节

**为什么要 `(lines, index)`**：图注要看邻行、代码块说明要看后继行。**单行输入做不到**。

```python
def classify_noise(lines: Sequence[str], index: int) -> str | None:
    ...

def extract_entities(chapters, *, min_name_length=MIN_ENTITY_NAME_LENGTH):
    for chapter in chapters:
        lines = (chapter.text or "").splitlines()   # 原始行，**全程不删**
        for i, raw in enumerate(lines):
            code = classify_noise(lines, i)
            if code is not None:
                cleaned[(chapter.chapter_id, code)] += 1   # 仅计数（stats）
                continue                                    # 不抽实体，但行仍留在 lines 里
            name = normalize_entity_name(raw)
            ...
            context = build_context(lines, i)               # 见下
```

**`build_context(lines, index)`**

1. 取 `index-3 … index+3`（**原始行**，含被清洗行），拼成文本，总长 ≤ 2000；
2. 命中行含 `|` → 向上找最近「含 ≥2 个 `|` 且每格 ≤8 字」的表头行，前置 `【表头】` 标注；
3. 返回 `(raw_context, start_line, end_line)`（1-based）。

**规则顺序（固定，命中即返回）**

```
CAPTION_NUMBERED → CAPTION_NEAR_IMAGE → CODE_BLOCK_LEAD
→ TABLE_SEPARATOR → TABLE_HEADER → LIST_INTRO
```

**两条依赖上下文的规则，判据在评审后收紧**（P1-6 / P1-7）

| 规则 | 判据 | 反例（**不清洗**） |
|---|---|---|
| `CAPTION_NEAR_IMAGE` | 长度 < `CAPTION_MAX_LENGTH`(20) **且** 邻接图片占位符（前后跳空行、最多跨 2 行）**且**（含图类关键词 `图`/`示意`/`流程`/`架构`/`图例` **或** 以「图」结尾） | 邻接图片的 `回收站列表`（无图类关键词）→ 保留 |
| `CODE_BLOCK_LEAD` | 以 `代码块`/`示例`/`示例如下`/`如下代码`/`代码示例如下` 开头 **且下一非空行**是代码块起始（**只跨空行，不跨内容行**） | `示例：` 后接正文段落 → 保留（交 Prompt 兜底，见 spec §3.6） |

> 收紧理由：原来「任意 <20 字 + 邻接图片」会把紧挨示意图的真实短功能名（如 `回收站列表`）当图注丢掉，属**误杀**；加「图类关键词」约束后，只丢真正的图注。

**保守回退的位置**：对**每个章节**先收集清洗后的实体；若该章实体数 0 且原始行曾经产出过实体 → 重新用「不清洗」再跑一遍，并 `logger.warning`。

**`context_text` 只对 `category='new'` 的行写**（评审 P2-7）：`build_context` 的结果先挂在 `RequirementEntity.context` 上，落库时**仅对新增类**写进 `context_text`；`changed/affected` 行写 `NULL`（Tab ② 之外无消费方，避免 MEDIUMTEXT 无谓膨胀）。

**计数留痕**：`execute_match_run` 把 `cleaned` 计数并入 `analysis.stats["match_cleaned_count"]`（按规则码分组）。

### 2.5 决策五：Prompt 升版走迁移 `0040`

| 项 | 做法 |
|---|---|
| 更新方式 | `UPDATE prompt_templates SET system_prompt=:new, version_no=2 WHERE name='增量分析·匹配助手·防呆'`（精确匹配） |
| 断言 | 更新后 `SELECT version_no` 必须 = 2，否则 `raise RuntimeError`（历史教训：精确匹配失败静默不更新） |
| 参数 | **用 `sa.text()` + 绑定参数**（Prompt 正文含大量引号/换行，字符串拼接必炸） |
| `downgrade` | 还原 `MATCH_SYSTEM_PROMPT_V1` + `version_no=1`，同样断言 |
| 正文常量 | 新正文写成模块级常量 `MATCH_SYSTEM_PROMPT_V2`（与 0037 的 V1 同构），**前缀 `[MATCH_SYSTEM]` 逐字不变** |

### 2.6 决策六：语义补全的编排（每批 1 次调用）

**方案对比**

| 方案 | 次数 | 优点 | 缺点 |
|---|---|---|---|
| A（否决） | 逐实体调 | 上下文最全 | 100 实体 = +100 次调用，必超时 |
| **B（采纳）** | 批次 1 次，返回 `[{index, description}]` | 成本可控 | 需要护栏（index 越界 / 非数组） |

**位置**：`run_match` 之后、落库之前（`execute_match_run` 内），新模块 `app/incremental/match_semantic.py`。

```python
def complete_descriptions(*, provider, items: list[SemanticItem], system_prompt: str) -> dict[int, str | None]
```

- `SemanticItem`：`index` / `entity_name` / `raw_context`（表格行含表头）；
- Prompt 前缀 **`[MATCH_SEMANTIC]`**（新增 `MockProvider` 分支，parity 测试同步）；
- 护栏：解析不是 `list` → 全部 `None`；`index` 不在 0..n-1 → 丢该条；`description` 非字符串 / 空 → `None`；截断 200 字；
- 失败（调用抛错 / 解析失败）：全部 `None` → 统一写兜底文案 `原文档未提供业务描述，建议人工核实`，`ai_status='unavailable'`；
- **不抛出**：任何异常都在这里吞掉并降级（与「单实体失败不拖垮整轮」同构）。

**触发集合**：`category='new'` 且（`entity_name` 命中 `^/[A-Za-z0-9_\-{}/]+$` 或 `raw_context` 里命中表格行）且 `excerpt` 里没有可用中文描述。

**留痕（评审 P0-3 修正——原方案是错的）**

原方案写「`record_run` 在 `run_match` 里，`calls` 自然含补全」，**不成立**：`record_run` 在 `run_match` **返回前**就执行了（[matcher.py#L556-L568](file:///d:/aitest_copilot/app/incremental/matcher.py#L556-L568)），补全发生在其后，那次调用**进不了** `call_count`。改为：

| # | 动作 |
|---|---|
| 1 | `run_match` **去掉** `session` / `project_id` / `analysis_id` / `template_id` / `template_version` 五个留痕参数，回归「纯匹配」职责 |
| 2 | `execute_match_run` 在**补全之后**统一写**一次** `record_run(task_type='incremental_match')`，`calls` 仍用 `run_log.call_count` 的前后差值（差值天然含「匹配 N 次 + 补全 1 次」） |
| 3 | `MATCH_RUN_LOG_TASK_TYPE` 常量保留在 `matcher.py`（对外导出），由 `service.py` 引用，避免两处字面量 |
| 4 | 既有用例影响见 spec §7.1 第 3 条（`test_run_match_writes_run_log` 拆成两条） |

### 2.7 决策七：草稿关联结果行（D5）+ 描述回填

| 项 | 做法 |
|---|---|
| 关联 | `materialize_new_drafts` 创建草稿时写 `source_match_result_id=row.id`（与 `row.draft_id=draft.id` 互为反向指针） |
| 描述 | 草稿 `description` 初始值 = `context_text.ai_description`（`unavailable` 时为兜底文案；`skipped` 时为空） |
| 抽屉 | Tab ② 点【详情】→ 用 `source_match_result_id` 调 `GET /match-results/{id}`（该接口新增返回 `raw_context/ai_description/ai_status`） |
| 兼容 | 存量草稿 `source_match_result_id=NULL` → 【详情】按钮禁用 + Tooltip「该草稿来自 15.5 之前，无上下文」 |

> **为什么不把 context 复制进草稿表**：同一份文本两处存 → 必然漂移；且 15.5 之前的草稿没有也不需要。

### 2.8 决策八：前端视图切换与只读

| 状态 | 数据源 | 勾选 | 应用按钮 |
|---|---|---|---|
| 批次视图 | `GET /match-results`（既有） | 可用 | 可用（既有逻辑） |
| 累加视图 | `GET /match-aggregate`（新增） | 全部禁用 | 禁用 + Tooltip |

- 组件状态：`viewMode: 'batch' | 'aggregate'` + `batchId`（选中批次）+ `aggregateRows`。
- **两套数据分开存**（`rows` / `aggregateRows`），切视图不清空另一侧 → 来回切不重复请求（除非用户点刷新）。
- **默认批次 = 最新 `succeeded`**（AC-430）：`batches` 里从新到旧找第一个 `status==='succeeded'`；全无成功批次才回落到最新一条并显示「该批次尚未成功」空态（否则 F5 之后原 Bug 原样复现）。
- 详情抽屉：`analysis_id` 改为「行自带 `analysis_id`（累加）或当前批次（批次视图）」。
- 状态标签：由「`tree` 非空就显示已完成」改为读 `batch.status` 映射。
- 轮询放弃：保留 `progressUnavailable` 但删掉 `loadAnalysis`。
- **累加视图下 Tab ② 常显提示条** `match-aggregate-tip`：「新增实体按批次查看，不做跨批次聚合」——避免用户以为「新增没被合并」（N11）。
- **来源列是【来源版本】**：`source_document_version_label`（`V{n}`），不是文档名（D8）。
- **等提交重试的口径**（P2-1）：`loadAnalysisWithRetry` 的期望值从 `snapshot.completed` 改为 **`snapshot.total`**（统一为「本轮实体总数」）。**注意**：有丢弃时结果行数天然小于 `total`，等值判定不能作为「已提交」的唯一信号——提交保证来自 D6「`status` 在提交后写」+ 15 期「进度终态在提交后写」，因此重试只做**有限的兜底**（最多 5 次 × 400ms，取最后一次读到的结果，不因不等而报错）。

---

## 3. 文件清单与改动量

### 3.1 后端（2 新建 + 9 改）

| 文件 | 动作 | 说明 |
|---|---|---|
| `app/incremental/aggregate.py` | **新建** | 批次列表 / 累加聚合 / 已分析章节 |
| `app/incremental/match_semantic.py` | **新建** | 语义补全（批量 1 次 + 护栏） |
| `app/incremental/match_context.py` | 改 | `classify_noise` + 常量 + `build_context` + 保守回退 |
| `app/incremental/match_prompt.py` | 改 | `RequirementEntity` 加 `context: str = ""`（默认值，向后兼容） |
| `app/incremental/service.py` | 改 | 状态机、context_text 落库（**仅 new 行**）、草稿关联、聚合读侧接线、`record_run` 上移 |
| `app/incremental/match_router.py` | 改 | 3 个新端点 + 详情多 3 字段 |
| `app/incremental/matcher.py` | 改（**仅一处**） | `run_match` 去掉 5 个留痕参数 + 不再写 `record_run`；**L2 词表与判定顺序零改动**（R3 已按此放宽措辞） |
| `app/incremental/schemas.py` | 改 | 新 schema 7 个：`MatchBatchOut` / `MatchBatchPageOut` / `MatchAggregateRowOut` / `MatchBatchTraceOut` / `MatchAggregateOut` / `MatchAnalyzedChapterOut` / `MatchAnalyzedChapterPageOut`；`MatchEntityDetailOut` 加 `raw_context` / `ai_description` / `ai_status` |
| `app/llm/mock.py` | 改 | 新增 `[MATCH_SEMANTIC]` 分支（既有分支零改动） |
| `app/models/incremental.py` | 改 | 加 `context_text` 列 |
| `app/models/baseline_new_drafts.py` | 改 | 加 `source_match_result_id` 列 |

### 3.2 迁移（2 新建）

| 文件 | 内容 |
|---|---|
| `migrations/versions/0039_match_context_text.py` | 两列（带中文注释） |
| `migrations/versions/0040_match_prompt_extract_rules.py` | Prompt 升版 + 断言 |

### 3.3 前端（1 新建 + 5 改）

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchDraftDetailDrawer.tsx` | **新建** |
| `web/src/pages/MatchAnalysisPanel.tsx` | 改 |
| `web/src/pages/MatchEntityTable.tsx` | 改 |
| `web/src/pages/MatchChapterTree.tsx` | 改 |
| `web/src/pages/MatchNewDraftPanel.tsx` | 改 |
| `web/src/api/index.ts` | 改 |

### 3.4 测试（7 新建 + 3 改）

| 文件 | 动作 |
|---|---|
| `tests/incremental/test_match_batches_api.py` | 新建（状态机 + 批次列表 + 权限/跨项目） |
| `tests/incremental/test_match_aggregate_api.py` | 新建（去重 / 分页 / 轨迹含 new / 只读 / 权限） |
| `tests/incremental/test_match_analyzed_chapters_api.py` | 新建（口径 B + 权限） |
| `tests/incremental/test_match_noise_and_context.py` | 新建（6 规则 + 回退 + context 采集 + 图注反例） |
| `tests/incremental/test_match_prompt_alignment.py` | 新建（双向包含） |
| `tests/incremental/test_match_semantic.py` | 新建（补全成功 / 失败兜底 / 留痕合计） |
| `tests/e2e/test_match_batch_view_ui.py` | 新建（批次下拉 / 累加只读 / 刷新按钮 / 抽屉 / 默认批次） |
| `tests/e2e/test_match_poll_timeout.py` | 新建（断言默认常量 `3_600_000`，不依赖浏览器也能跑） |
| `tests/incremental/test_match_api.py` | 改（2 条断言，见 spec §7.1 #1/#2） |
| `tests/incremental/test_matcher_guards.py` | 改（1 条：`test_run_match_writes_run_log` 拆两条，见 spec §7.1 #3） |
| `scripts/check_frontend_contract.py` | 改（16→**19** / 25→**31**：PAIRS +4、PAGE_PAIRS +2） |

---

## 4. 红线（零改动清单）

| # | 一个字节都不许动 | 怎么验 |
|---|---|---|
| Z1 | `app/incremental/router.py` / `impact_router.py` / `links_router.py` | `git diff --stat` 为空 |
| Z2 | 4 张旧结果表模型（`incremental_conclusions` / `decisions` / `conflicts` / `labels`） | `git diff app/models/incremental.py` 只含 `context_text` |
| Z3 | `app/incremental/matcher.py` 的 **L2 词表与判定顺序**（**允许** `run_match` 去掉 5 个留痕参数这一处签名改动）——**⚠️ 15.5 hotfix 破例**：护栏 ③「约束词强制 modify」**改了 `evaluate_entity` 的行为**（改判 → 仅提示），**三张词表与判定顺序仍零改动** | `git diff -U0 app/incremental/matcher.py` 的改动行**只能**落在 `run_match` 的形参列表与 `record_run` 调用段；`CONSTRAINT_KEYWORDS` / `OPS_SIDE_KEYWORDS` / `ENTRY_KEYWORDS` 的 diff 必须为空；**`evaluate_entity` 的 diff 允许落在护栏 ③ 的行为上**（hotfix 实跑 hunk：`@@ -392,17 +427,15 @@ def evaluate_entity`）——**破例范围严格限定为护栏 ③**，见 tasks.md §6「15.5 hotfix」#1 与 15 期 spec §3.2.2 |
| Z4 | `app/incremental/apply.py` / `app/baselines/new_drafts.py` 的写路径 | `git diff` 为空 |
| Z5 | `app/common/errors.py`（零新增错误码） | `git diff` 为空 |
| Z6 | `app/common/progress.py` | `git diff` 为空 |
| Z7 | 旧前端组件（`ProjectIncrementalTab.tsx` 等） | `git diff --stat` 为空 |
| Z8 | 既有 testid 不改名 | `git diff web/src/pages/Match*.tsx` 中无 `data-testid` 重命名 |
| Z9 | `GET /analyses` 后端加过滤 | `git diff app/incremental/service.py` 中 `list_analyses` 无改动 |
| Z10 | 不物理删除行 | 全量 diff 无 `DELETE FROM` |
| Z11 | 不新增 npm 依赖 | `git diff web/package.json` 为空 |
| Z12 | 每个 Task 改动文件数 ≤ 5 | 逐提交 `git diff --stat` 核对 |
| Z13 | `GET /scope-tree` 响应**零字段新增/改名** | `git diff -U0 app/incremental/schemas.py` 里 `MatchScopeTreeOut` / `MatchScopeStatsOut` 无改动 |
| Z14 | **Tab ② 不接入聚合逻辑** | `MatchNewDraftPanel.tsx` 的 diff 只含「详情按钮 / 描述回显 / 提示条」；无 `aggregate` 字样 |

---

## 5. 测试计划

| 层 | 文件 | 覆盖 AC |
|---|---|---|
| 单测（纯函数） | `test_match_noise_and_context.py` | AC-419 ~ AC-424 |
| 单测（对齐） | `test_match_prompt_alignment.py` | AC-425 |
| 单测（补全） | `test_match_semantic.py` | AC-426 / AC-427（MockTransport，**绝不真连网**） |
| API 单测 | `test_match_batches_api.py` | AC-404 ~ AC-408、AC-432（跨项目 404）、AC-431（访客 403） |
| API 单测 | `test_match_aggregate_api.py` | AC-409 ~ AC-412、AC-415、AC-431 / AC-432 |
| API 单测 | `test_match_analyzed_chapters_api.py` | AC-416 / AC-417、AC-431 |
| 迁移 | `alembic` 往返 + `check_migration.py` | AC-429 |
| 单测（前端常量） | `tests/e2e/test_match_poll_timeout.py` | AC-399（`PROGRESS_POLL_TIMEOUT === 3_600_000`） |
| e2e | `test_match_batch_view_ui.py` | AC-399 ~ AC-403、AC-413 / AC-414、AC-418、AC-428、**AC-430** |

**变异测试（必做，按 `验证约定` §3.7 / §3.8）**

| 变异 | 期望变红的用例 |
|---|---|
| 把 `PROGRESS_POLL_TIMEOUT` 改回 180_000 / 1_800_000 | AC-399（常量断言 + e2e 挂起链路） |
| 删掉 `finishRun` 的 `status==='failed'` 分支保护 | AC-400 |
| 把聚合 SQL 的 category 过滤挪回 `scoped` CTE | AC-412（实体错误地出现在 items） |
| 把聚合 SQL 改成「先 LIMIT 再去重」 | AC-411 |
| 把 `CAPTION_NEAR_IMAGE` 的长度上限改成 200 | AC-420 反例 |
| 去掉图注规则的「图类关键词」约束 | AC-420 反例 ②（`回收站列表` 被误杀） |
| 在 `NOISE_RULE_CODES` 里删掉 `CODE_BLOCK_LEAD` | AC-425 |
| 把 `record_run` 挪回 `run_match` 内部 | AC-426（`call_count` 少 1） |
| 把 `ai_status` 兜底文案改成空串 | AC-427 |

---

## 6. 验证命令（可直接复制）

```powershell
# 0) 环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 1) 迁移静态检查 + 往返 + 结构复核
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade 0038
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_match_results.context_text
.\.venv\Scripts\python.exe scripts\check_migration.py --column baseline_new_drafts.source_match_result_id

# 2) 局部用例
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "match" --junitxml=var/pytest-match.xml

# 3) 后端全量（**串行**，不加 -q，不 deselect）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x=[xml](Get-Content var\pytest-full.xml -Raw); "tests="+$x.testsuites.testsuite.tests+" failures="+$x.testsuites.testsuite.failures

# 4) 前端三段（缺一不可）
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "match_batch_view or match_analysis or match_solidify"
```

**前台核对（第 ② 层）**：`scripts/run_e2e.py --keep` 起 8001/5174 → 浏览器按 `tasks.md` 各任务的「前台路径」逐条点 → 截图落 `.screenshots/<任务号>/`（文件名含 AC 编号）→ 逐张看「不折行 / 不错位 / 不空白」。

---

## 7. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| 在 `execute_match_run` 里写成功状态 | 事务回滚后状态还停在 running | 状态写在 `_job` 的 `session_scope` **之后**，用新 session |
| 窗口 SQL 先分页 | `total` 小于实际、某些实体永远看不到 | AC-411 钉住；SQL 结构照抄 §2.2 |
| `ROW_NUMBER()` 排序键写成 `created_at` | 同毫秒写入时新旧错乱 | 只按 `analysis_id DESC, id DESC` |
| `IN` 分页轨迹查询参数过大 | MySQL `max_allowed_packet` 或 IN 超 1000 | 按页查（≤200 行），不会超 |
| `classify_noise` 先删行再判邻接 | 图注「跳到」三行外的正文 | `lines` 只读（钉死点 1） |
| 图注长度阈值写成 `<= 20` | 与 spec「< 20」不一致 | 常量语义写清；单测钉边界 |
| 迁移 0040 用字符串拼接 Prompt | 引号/换行炸 SQL | `sa.text()` + 绑定参数 |
| `MockProvider` 前缀漏同步 | parity 测试红 | 新分支与 `match_prompt` 同改（15 期已有 parity 用例） |
| 语义补全没走过 `MockProvider` | e2e 真连网 | 测试一律 `httpx.MockTransport` |
| 草稿 `description` 覆盖用户编辑 | 用户改完又被 AI 描述冲掉 | 只在**创建草稿时**写初始值，`PATCH` 后以用户值为准 |
| 累加视图复用 `selectedRowIds` | 批次视图勾选状态串到累加视图 | 两套 state 分开，切视图清空勾选 |
| 详情抽屉拿 `tree.analysis_id` | 累加视图查错批次 404 | 用行自带 `analysis_id`（AC-414） |
| e2e 挂起 60 分钟 | 用例跑不完 | route 拦截 + **唯一**注入机制：生产代码只读 URL 参数 `?pollTimeoutMs=`（仅 `import.meta.env.DEV` 或 e2e 端口下生效），**不放 `window.__xxx__` 全局**、不改默认常量 |
| 注入上限与挂起时长写反 | 判据自相矛盾（注入 60s 却挂起 65s，必然超时） | 拆成两条：① 注入 60s、挂起 30s → 无红条；② 断言默认常量 `3_600_000` |
| `record_run` 上移 | `test_run_match_writes_run_log` 变红 | spec §7.1 #3 已登记改写；先改测试再动 service |
| 图注规则误杀真实短功能名 | 某章实体数异常下降 | AC-420 要求含图类关键词；单测补「邻接图片的 `回收站列表` 不清洗」 |
| `expectedEntityCount` 用等值判定 | 有丢弃时永远不等 → 每次成功白等 5 次重试 | 口径改 `snapshot.total`；**只做有限兜底**，不因不等报错（提交保证来自 status/进度后置写） |
| `stats.deduped_count` 与 `total` 不一致 | 统计条数字与表格行数对不上 | 两者必须由**同一个** `representative` CTE 派生，单测断言相等 |
| 契约 `EXPECTED_PAIRS` 只加 4 | 脚本按 `len(PAIRS)+len(PAGE_PAIRS)` 判 → 实际 31、期望 29 → **假红** | 同步改 **31**，并在提交信息写明 `PAIRS +4 / PAGE_PAIRS +2` |
| 状态标签与 tree 耦合 | 未跑批次显示「已完成」 | 标签读 `batch.status`（AC-403） |
| `check_frontend_contract.py` 忘改锚点 | 脚本报红 / 假绿 | 端点 **19**、字段组 **31**，交付前跑一次 |

---

## 8. 交付节奏

- 一个 Task = 一个提交；**每个 Task 完成后停下汇报并等待确认**（细颗粒度红线）。
- 按 `tasks.md` §3 依赖图顺序执行；`T253 → T254 → T255 → T256` 是链式依赖，不可并行。
