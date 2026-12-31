# 19 期 · 推导全局归并 · 回写 provenance 与修正 · 体验组（plan）

> **spec**：`specs/19-baseline-writeback-and-derive-merge/spec.md`
> **tasks**：`specs/19-baseline-writeback-and-derive-merge/tasks.md`
> **方案稿**：`.trae/documents/19-baseline-writeback-and-derive-merge.md`（定稿，D1 ~ D15 已拍板）
> **基线**：18 期收官（T305；AC-519；迁移 head `0045`；契约 21 端点 / 38 对；后端 3134 passed；e2e 199 tests / 197 passed / 2 存量红；lint 33 warnings / 0 errors）

---

## 1. 【用户点名的问题】逐条回答

| 用户原话（要求） | 本三件套怎么落 |
|---|---|
| **按方案稿落 `specs/19-*/` spec.md / plan.md / tasks.md** | 已落盘 `specs/19-baseline-writeback-and-derive-merge/` 三件套；方案稿 §1 ~ §15 全部映射到 spec §1 ~ §11 与 tasks §2（每个 Task 标对应 AC / 红线 / 归属） |
| **决策点 D1 ~ D15 标「已拍板」** | spec §3.0 表 **15 行全部标「✅ 已拍板」**（D1 ~ D15，含 D1 = A+B、D2 = R45、D3 = 保留+追加、D4 = 只收四段、D5 = 代码侧校验、D6 = 新表 provenance、D7 = 事件刷新、D8 = 已应用+已回写、D9 = 功能节点迁移、D10 = 丢弃与过滤、D11 = 17-1/17-7 + 17-10 做、D12 = P2-2 进门槛、D13 = temperature 默认 None/推导传 0、D14 = merge_skipped 降级、D15 = A 最小闭环）；tasks §6.3 记「执行期无待定项」 |
| **AC-520 ~ AC-543 连续** | spec §7.3 收录 **24 条连续 AC**（520 .. 543，无缺号无跳号），每条「给定 / 当 / 则」；tasks §0 记 AC 区间；AC 与 Task 的映射见 spec §0.1 与各 Task 卡 |
| **T306 ~ T324 + T325a / T325b** | tasks §2 含 **T306 ~ T324 + T313a/T313b + T316a/T316b + T325a/T325b**；**T325a / T325b 按方案稿 §12 约定在 T324 收官前执行**（已确认）；另：**按「单任务代码+测试 ≤ 5 文件」规划期拆分** T310 → **T310a/T310b**、T321 → **T321a ~ T321e**（方案稿估算 T310/T321 实际跨 7 / 14 文件；**拆分口径已确认**，登记见 tasks §6.1） |
| **红线 R19 ~ R49** | spec §0 / tasks §0.1 / §4 列 **R19 ~ R49**（沿用 18 期 + 新增 R45 ~ R49）；**R49（D13 可复现口径）已确认保留**（2026-12-30 用户拍板，不做收窄） |
| **迁移 0046（provenance 新表 + 推导模板 V6）** | spec §4.1 / plan §2.5 / tasks T309：**一条 0046 吃三组**（provenance 表 + `baseline_derives.call_count` 列 + 模板 V5→V6 两处追加，降级逐字还原 V5 / `version_no=5`）；**落地细化（已确认）**：`ck_bfp_field` 增补 `'description'`（为 D15-2 功能点合并写旧点 `description` + provenance，方案稿 §4.1 原列四字段） |
| **每任务代码+测试 ≤ 5 文件** | tasks §2 每个 Task 的「产出」文件数逐个标注 ≤ 5；超 5 的任务已在规划期拆分（T310a/b、T321a ~ T321e，**已确认**）；T308 / T311 ~ T315 / T318 / T325a / T325b 均带「🖥 前台验证」块（涉及前端） |

---

## 2. 技术方案（关键决策对比）

### 2.1 回写规则（D3 / D4 / D5）

| 方案 | 做法 | 结论 |
|---|---|---|
| **A. 三处一起改（✅ 采用）** | ① 抽取后纯函数校验 `_is_api_info_block`（四段：接口路径 / 请求方式 / 请求数据 / 返回数据）；不合法 → 整批 409 `MATCH_WRITEBACK_FIELD_MISMATCH`、整批不写、不静默转 `constraints`；② 四字段统一「保留原值 + 换行追加 + 逐行去重」；③ 500 截断保原值优先 + `writeback_truncated_fields` | 原值永不丢；校验在比较之前；与 R42「失败整批不写 + 明确报错」一致 |
| B. 只改 `function_desc` 保留 + 弹窗警告 | 改动最小，但 `api_info` 语义错配仍在 | ❌ 不满足 D4 / D5 |
| C. 抽 prompt 加约束 + 不校验 | 软约束不可靠 | ❌ 方案稿已否决（D5） |

**实现要点**：
- `app/incremental/apply.py`：新增 `MatchWritebackFieldMismatch(AppError)`（409 / `MATCH_WRITEBACK_FIELD_MISMATCH`，明细进 `detail`）；**同文件同步把 `api_info` 四段结构写进 `WRITEBACK_SYSTEM_PROMPT`（L112-124）——抽取契约与校验判据同源**（否则模型自由输出 → 校验大面积不过 → 整批 409 整批不写）；`MatchWritebackConfirmRequired` 退役（删除或不再抛出）；`plan_writeback_field` 删 `function_desc` 覆盖分支，统一 `base + "\n" + appended`（逐行去重），截断 `_clip_keep_head(field, final)`：原值行全部保留、追加部分从尾部截到 500；`WritebackFieldPlan` / `plan_writeback` 增加 `truncated_fields` 收集；`MatchWritebackConflict` 沿用。
- `app/incremental/service.py`：`apply_match_results` 在 `plan_writeback` 前调校验（按 target 逐字段），失败直接抛 `MatchWritebackFieldMismatch`（不写库、不写标签、不建 revision）；`MatchApplyOutcome` 增加 `writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields`。

### 2.2 409 两码分支与前端弹窗（B5 / T308）

| 方案 | 做法 | 结论 |
|---|---|---|
| **A. 两码两形态（✅ 采用）** | `FIELD_MISMATCH` → 单列说明块（列出被拦字段 / 原因 / 原句，不弹二次确认，不显示「确认写入」）；`CONFLICT` → 二次确认弹窗（新增行 `+` 前缀 + 浅色底、原值区显式「保留」） | 与 D5 一致；避免「拦截项进二次确认」误导；`CONFIRM_REQUIRED` 退役 |
| B. 单弹窗混合呈现 | 实现简单，但拦截项会被误认为可确认覆盖 | ❌ 违反 D5「不静默 / 单列说明」 |

**实现要点**：`MatchAnalysisPanel.tsx` 的 `writebackConfirm` 仅由 `MATCH_WRITEBACK_CONFLICT` / `writeback_conflicts` 触发；新增 `writebackMismatch` state 渲染说明块；`client.ts CODE_TEXT` 删除 `CONFIRM_REQUIRED` 映射、加 `FIELD_MISMATCH`；既有 testid `match-writeback-confirm-modal/cancel/ok` 零改名。

### 2.3 provenance 载体与读端点（D6 / B6）

| 方案 | 做法 | 结论 |
|---|---|---|
| **A. 新表 `baseline_field_provenance` + 新读端点（✅ 采用）** | 独立表 + 按实体单查端点；只写 `source_type='incremental_writeback'`；读端点纳入契约（21→22 / 38→39） | 可按实体查、不污染四字段纯文本、可扩展到 derive/manual；列表接口不膨胀 |
| B. 复用 `audit_logs` JSON | 零迁移但无按实体索引、无法表达逐行来源 | ❌ 方案稿否决 |
| C. `baseline_functions` 加 JSON 列 | 行宽膨胀、混排易乱 | ❌ 方案稿否决 |

**实现要点**：
- 写入：`app/baselines/service.py` 新增 `record_field_provenance(session, *, project_id, target_type, target_id, field_name, content_fragment, source_document_id, source_document_version_id, source_analysis_id)`（只 INSERT，不删改）；`app/incremental/service.py` 在写基线字段后按「本次实际追加的片段（截断后）」逐字段调用（每字段每片段一行；只写实际新增的行，不写原有行）。
- 读取：`app/baselines/service.py` `list_field_provenance(session, *, project_id, target_type, target_id)`；`_ensure_member` 口径（成员含访客可读）；`app/baselines/router.py` 新增 `GET /{project_id}/baselines/field-provenance`（`target_type` Query pattern `^(function|feature_point)$`，`target_id` int）；响应 `list[FieldProvenanceOut]`（9 键，按 `written_at, id` 升序）。
- 契约：`scripts/check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS` 21→22、`EXPECTED_PAIRS` 38→39、`is_tracked_endpoint` 识别 `GET /projects/{project_id}/baselines/field-provenance`、`PAIRS` 新增 `FieldProvenanceOut ↔ FieldProvenance`；`ImpactReviewOut ↔ ImpactReviewResult` 字段对补 3 键（不新增对）。
- 详情面板（T311）：`BaselineDetailPanel.tsx` 按当前选中实体（function / feature_point）拉 provenance，按 `field_name` 分组；`StructuredPointList.tsx` 支持逐行 annotation（行文本与 `content_fragment` 行匹配 → 高亮 + 来源标）；推导 / 无 provenance 不标；来源标文本「来自《文档名》· 分析 #<id>」（hover 补版本/时间），**不显示裸 id**（R19）。

### 2.4 基线自动刷新（D7 / S2）

| 方案 | 做法 | 结论 |
|---|---|---|
| **A. 自定义事件订阅（✅ 采用）** | 回写成功后 `window.dispatchEvent(new CustomEvent('baseline:writeback-applied', ...))`；`ProjectBaselineTree` `useEffect` 订阅：`setPoints({})` + `reload()`（重取 modules / functions / points），已展开功能点重新拉取；不 remount、不 reload、不轮询 | 保滚动位置与展开状态；修掉 `points[fnId]` 缓存命中；不引入全局状态库 |
| B. `baselineKey` 递增传参 | 触发 `ProjectBaselineTree` 重挂载（丢滚动/展开） | ❌ 方案稿否决（S2） |
| C. 切 Tab 时重取 / 轮询 | 滞后 / 浪费 | ❌ 方案稿否决 |

**实现要点**：`ProjectBaselineTree.tsx` 现有 `useEffect`（L198-201）保留；新增事件订阅 effect（`projectId` 依赖），回调内 `setPoints({})`、`reload()`；注意 `points` 刷新后已展开功能点重新请求；`MatchAnalysisPanel.tsx` 在 apply 成功分支（含 confirm 成功）派发事件，仅 `window` 事件名常量字符串（不新增文件）。

### 2.5 迁移 0046（D2 / B3 / S6 / B2）

- **一条迁移三组**：新表 `baseline_field_provenance`（ORM `BaselineFieldProvenance` 放 `app/models/baseline.py`，避免新增模型文件 → 4 文件任务）；`baseline_derives.call_count` 列（ORM `app/models/baseline_derive.py`）；模板 V6 正文（`prompt_templates id=3`，`version_no` 5→6）。
- **模板 V6 构造**：照 `0045` 做法，在迁移文件内独立定义 `DERIVE_SYSTEM_PROMPT_V5`（从 `0045` 逐字复制一份，单测断言 == `0045` 常量）+ `compute_derive_upgrade/ downgrade` 纯函数；V6 = V5 + 规则 13 追加句 + 【空模块禁止】段（只追加，不删 V5 任何原句）。
- **降级**：`downgrade` 删除 provenance 表 + `call_count` 列 + 模板逐字还原 V5 + `version_no=5`；`check_migrations.py --strict` 零 ERROR/WARN；`check_migration_roundtrip` 通过。
- **落地细化（已确认）**：`ck_bfp_field` 含 `'description'`（D15-2）。

### 2.6 推导全局归并（D1 = A+B / D13 / D14 / S7）

| 方案 | 做法 | 结论 |
|---|---|---|
| **A+B 组合（✅ 已拍板）** | 阶段 1：上下文给三层完整列表 + 预算分账（上下文 25% / 正文保底），N 章 = N 次；阶段 2：+1 次结构摘要全局归并，只合并/重命名、功能数 ≤ 阶段 1、失败保留阶段 1 + `merge_skipped` | 解决「跨章看不见」+「各章各判」；调用数可核（R45） |
| A 单独 / B 单独 | 方案稿 §3.1 已对比，分别只解决一半 | ❌ 已拍板 A+B |

**实现要点**：
- **T316a**：`app/llm/schemas.py` `temperature: float | None = None`；`app/llm/openai_compat.py` payload 构造仅在 `temperature is not None` 时写入 `payload["temperature"]`（默认 body 不变）；**并在 `openai_compat.py` docstring 注明例外范围 = 仅推导链路**（该文件 L12-13「不传 temperature」是 12.11 期设计取舍，D13 是局部例外，避免后人改回全局默认）；`tests/llm/test_openai_compat.py` 改断言 + 新增显式 0 断言。
- **T316b**：`derive.py` `run_derive` 每章 `LLMRequest(model=..., temperature=0, ...)`；`service.py` 的 `baseline.derive.run` 审计 JSON 增 `model` / `temperature` / `max_tokens`；`provider` 能力不回显时由审计记录实际传入值。
- **T317**：`_render_chapter_context` 改为完整三层渲染（模块 → 功能 → 功能点；每行短名）；`build_user_prompt` 预算分账：`context_cap = int(total * 0.25)`；先按上限截上下文（尾部截断 + 「已省略 N 项」），再把剩余预算给章节正文；`total = max_chars` 参数（默认配置 8000）；新增可选 stats 字段（如 `context_truncated`）落审计 / stats；**正文优先口径保持现状不变**（`derive.py:309-362` 已是正文优先：先保完整正文、再压上下文）——本期只新增上下文独立上限，不改正文截断逻辑。
- **T318**：`derive.py` 新增阶段 2：`build_merge_prompt(stage1_candidates, cap)`（输入结构摘要，上限 `int(total * 0.40)`，超限按模块先省功能点再省尾部模块 + 省略说明）、`parse_merge_output`（结构化，校验合法 + 功能数 ≤ 阶段 1）、调用 `provider`（`temperature=0`，不重试）；失败 → 保留阶段 1 + `DeriveStats.merge_skipped=True` + `merge_skip_reason`（`function_count_exceeded` / `llm_output_invalid` / `provider_error` / `input_truncated` 等枚举中文映射）；成功 → 用归并结果替换阶段 1 候选结构；阶段 2 在 `merge_same_domain_functions` 等服务之前；`service.py` 落 `derive.call_count = chapter_count + 1`（无论阶段 2 成功/失败）+ 审计 JSON `model_call_count = call_count`；前端 `BaselineDeriveDrawer.tsx` 在 stats 区**新增** `merge_skipped` Tag + `merge_skip_reason` 中文（与「已处理章节」同行；不露原码）；**前端本期不展示 `partial_failure`**——与章节失败的区分只在后端 stats / API 层。
- **T319**：`derive.py` 新增 `prune_empty_modules(candidates)` 悬挂于阶段 2 之后、既有后处理之前：完全空模块（无功能且模块级四字段全空）不落库；有模块级内容的空模块先尝试下沉到同域 / 同名目标功能（按字段追加去重），找不到目标则保留模块并标记 `description` 或候选 `rationale` 前缀「【空模块待处理】」；同模块同名/明确映射窄兜底仅合并同名功能（复用既有 `merge_same_domain_functions` 判据，**不扩 `is_interface_function`**）。

### 2.7 E4 / E7 / E8（D8 / D9 / D10）

- **T313a**：`MatchEntityTable.tsx` Tag 文案改「已应用」+ Tooltip（中文）；`BaselineDetailPanel.tsx` 字段行当该字段有 provenance 时显示「已回写」小标（复用 T311 的 provenance 数据 / 字段）。
- **T314**：`baselineTreeNodes.tsx` 功能节点菜单新增「迁移到…」（菜单 key `migrate-function`，testid `baseline-op-migrate-function-{id}`）；`ProjectBaselineTreeDialogs.tsx` 的 `MigrateModal` 增加单功能模式（传入 `presetFunction`，只渲染目标模块 Select，标题含功能名与原模块名；提交走既有 `migrateFunctions(projectId, sourceModuleId, {function_ids:[id], target_module_id})`）；复用既有后端端点与审计。
- **T315**：`MatchAnalysisPanel.tsx` Tab label 改「丢弃与过滤」；`MatchDiscardedPanel.tsx` 主表数据 = `[...match_discarded.map(type='实体丢弃'), ...match_filtered.map(type='候选过滤')]`（保持现有 200 截断与计数）；新增「类型」列 Tag；空态文案 = `本轮无实体丢弃；候选过滤 ${filteredCount} 条` + 折叠展开入口；truncated 提示「仅展示前 200 条」。

### 2.8 D15（T325a / T325b）

- **T325a（后端最小扩展 + 前端三选一）**：
  - 后端：`app/baselines/new_drafts.py` `adopt_draft(..., merge_target_point_id: int | None = None)`；当 `entity_type='feature_point'` 且 `merge_target_point_id` 非空：校验目标点同项目、同父功能、`status='active'`、名字 == `final_name`（同名）或用户显式指定（明确映射）；按 19 期回写规则把 `draft.description` 追加到旧点 `description`（逐行去重、500 保原值截断），写 provenance（`field_name='description'`、`source_type='incremental_writeback'`、`source_document_id/version` 取 draft 继承、`source_analysis_id=draft.analysis_id`）；草稿 `status='adopted'`、`adopted_entity_type='feature_point'`、`adopted_entity_id=target.id`；标签按 `changed` 写（`_write_new_label(... label_type='changed')`）；不新建点；审计沿用 `baseline.new_draft.adopt`（after_data 标 `merge_target_point_id`）。
  - 路由：`app/incremental/impact_router.py` `adopt_new_draft` 增加可选 query `merge_target_point_id: int | None = None`（**不改 `NewDraftAdoptIn` 模型文件**，控文件数）；透传 service；**该端点 docstring 改一行注明 19 期新增可选 query**（文件头「既有端点零改动」注释需就地说明这是**向后兼容的可选参数**，避免实施者被注释误导或误判红线）。
  - 前端：`web/src/api/index.ts` `adoptNewDraft` 增加可选 `mergeTargetPointId`（通过 query 传）；`MatchNewDraftPanel.tsx` 在 `confirmAdopt` 前对每个 `feature_point` 草稿用既有 `listBaselineFeaturePoints` 检查同功能 active 同名点（或草稿 `suspected_target_id` 明确映射）→ 有三选一弹窗：合并（调 `adoptNewDraft(..., { mergeTargetPointId })`）/ 仍新建（既有调用）/ 取消（不写）；弹窗 testid `match-draft-dup-modal` 等。
  - 测试：`tests/e2e/test_d15_point_adopt_merge_ui.py`（新建；含 API 级断言合并 = 不新建 + 旧点 description 追加 + provenance + draft adopted 指向旧点 + 标签 changed；仍新建 / 取消行为；不自动归档）。
- **T325b（纯前端 + e2e）**：
  - `baselineTreeNodes.tsx` 功能点节点菜单新增「归档（标记失效）」/「取消归档」（依据 `point.status`，testid `baseline-op-archive-point-{id}` / `baseline-op-unarchive-point-{id}`）。
  - `ProjectBaselineTree.tsx` 新增 `confirmArchivePoint(point)`：用 `modal.confirm` 展示影响提示（先查 `listBaselineLabels(projectId, { target_type:'feature_point', target_id: point.id, status:'active' })` 取实数 N，失败则只显示行为说明）+「下游测试点/用例将不再引用该功能点」；确认后调既有 `updateFeaturePoint(projectId, point.id, { status:'archived' })`；取消归档调 `status='active'`；删除确认框同样补影响提示（保留既有删除行为）；默认「在用」视图隐藏 archived 点（既有 `status` filter 已过滤；若某视图展示则置灰 + 标签）；archived 不作为回写 active 目标（后端已有 `load_active_targets` 过滤，前端无需改）。
  - `tests/e2e/test_d15_point_archive_ui.py`（新建）：菜单项可见、确认框含 N 个生效标签 + 下游说明、确认后 PATCH 落库 archived + 行/provenance/审计/标签保留、取消归档恢复、删除独立且确认框提示、无自动归档/自动删除路径。

---

## 3. 文件清单与改动量（精确到路径，按 Task；每任务代码+测试 ≤ 5）

| Task | 文件（新建 / 改） | 文件数（代码+测试） |
|---|---|---|
| **T306** | 改：`app/incremental/apply.py` · `app/incremental/service.py` · `tests/incremental/test_match_apply_writeback.py` | 3 |
| **T307** | 改：`app/incremental/apply.py` · `app/incremental/service.py` · `tests/incremental/test_match_apply_writeback.py` | 3 |
| **T308** | 改：`web/src/pages/MatchAnalysisPanel.tsx` · `web/src/api/client.ts` · `tests/e2e/test_match_writeback_ui.py` | 3 |
| **T309** | 新建：`migrations/versions/0046_baseline_field_provenance_and_derive_v6.py` · `tests/migrations/test_0046_baseline_field_provenance_and_derive_v6.py`；改：`app/models/baseline.py`（+`BaselineFieldProvenance`）· `app/models/baseline_derive.py`（+`call_count`） | 4 |
| **T310a** | 改：`app/incremental/service.py`（写 provenance + outcome 3 字段）· `app/baselines/service.py`（record/list）· `app/baselines/schemas.py`（`FieldProvenanceOut`）· `app/baselines/router.py`（GET 端点）；新建：`tests/baselines/test_field_provenance.py` | 5 |
| **T310b** | 改：`app/incremental/schemas.py`（`ImpactReviewOut` +3）· `app/incremental/match_router.py`（透传 3 字段）· `scripts/check_frontend_contract.py`（锚点 21→22 / 38→39 + is_tracked + PAIRS）· `web/src/api/index.ts`（`ImpactReviewResult` +3；`FieldProvenance` + fetch）· `tests/incremental/test_match_apply_writeback.py`（响应字段断言） | 5 |
| **T311** | 改：`web/src/pages/BaselineDetailPanel.tsx` · `web/src/pages/StructuredPointList.tsx`；新建：`tests/e2e/test_baseline_provenance_ui.py` | 3 |
| **T312** | 改：`web/src/pages/MatchAnalysisPanel.tsx`（成功派发事件）· `web/src/pages/ProjectBaselineTree.tsx`（订阅 + 清 points + reload）；新建：`tests/e2e/test_baseline_refresh_after_writeback_ui.py` | 3 |
| **T313a** | 改：`web/src/pages/MatchEntityTable.tsx` · `web/src/pages/BaselineDetailPanel.tsx`（「已回写」标） | 2 |
| **T313b** | 改：`tests/e2e/test_match_evidence_ui.py`（改断言 + 新断言） | 1 |
| **T314** | 改：`web/src/pages/baselineTreeNodes.tsx` · `web/src/pages/ProjectBaselineTreeDialogs.tsx` · `web/src/pages/ProjectBaselineTree.tsx`；新建：`tests/e2e/test_baseline_function_migrate_ui.py` | 4 |
| **T315** | 改：`web/src/pages/MatchDiscardedPanel.tsx` · `web/src/pages/MatchAnalysisPanel.tsx`（Tab 名）· `tests/e2e/test_match_discard_split_ui.py` | 3 |
| **T316a** | 改：`app/llm/schemas.py` · `app/llm/openai_compat.py` · `tests/llm/test_openai_compat.py` | 3 |
| **T316b** | 改：`app/baselines/derive.py`（推导请求 temp=0）· `app/baselines/service.py`（审计模型参数）；新建：`tests/baselines/test_derive_reproducibility.py` | 3 |
| **T317** | 改：`app/baselines/derive.py`；新建：`tests/baselines/test_derive_context_budget.py` | 2 |
| **T318** | 改：`app/baselines/derive.py` · `app/baselines/service.py`（call_count/审计）· `web/src/pages/BaselineDeriveDrawer.tsx`（merge_skipped 中文）；新建：`tests/baselines/test_derive_global_merge.py` · `tests/e2e/test_derive_merge_skipped_ui.py` | 5 |
| **T319** | 改：`app/baselines/derive.py`；新建：`tests/baselines/test_derive_empty_module_prune.py` | 2 |
| **T320** | 改：`app/incremental/match_scope.py` · `app/incremental/matcher.py` · `app/incremental/service.py`；新建：`tests/incremental/test_graph_path_decouple.py` | 4 |
| **T321a** | 改：`web/src/pages/MatchTraceDrawer.tsx` · `web/src/pages/matchMeta.ts` · `web/src/pages/MatchNewDraftPanel.tsx` · `web/src/pages/ProjectDetailPage.tsx` · `tests/e2e/test_match_analysis_ui.py` | 5 |
| **T321b** | 改：`web/src/pages/MatchEntityTable.tsx` · `web/src/pages/MatchTraceDrawer.tsx` · `web/src/pages/MatchAnalysisPanel.tsx` · `tests/e2e/test_readability_audit_ui.py` | 4 |
| **T321c** | 改：`web/src/pages/TestCaseDrawer.tsx` · `web/src/pages/TestPointDrawer.tsx` · `web/src/pages/testCaseMeta.tsx` · `web/src/pages/testPointMeta.tsx` | 4 |
| **T321d** | 改：`web/src/pages/AutomationReportDrawer.tsx` · `web/src/pages/ProcessBaselineDrawer.tsx` · `web/src/pages/baselineDeriveNodes.tsx` · `web/src/pages/AutomationLinkModal.tsx` · `web/src/pages/ChapterLinkDetailModal.tsx` | 5 |
| **T321e** | 改：`web/src/pages/ProjectTestPointsTab.tsx` · `web/src/pages/ProjectTestCasesTab.tsx` | 2 |
| **T322** | 记录产出（非代码，不计 R30）：`specs/19-baseline-writeback-and-derive-merge/p2-2-generalization.md`（新建）+ 截图 / 真实模型记录 | — |
| **T323** | 记录产出（非代码，不计 R30）：`specs/19-baseline-writeback-and-derive-merge/p2-3-enum-evaluation.md`（新建） | — |
| **T325a** | 改：`app/baselines/new_drafts.py` · `app/incremental/impact_router.py` · `web/src/api/index.ts` · `web/src/pages/MatchNewDraftPanel.tsx`；新建：`tests/e2e/test_d15_point_adopt_merge_ui.py` | 5 |
| **T325b** | 改：`web/src/pages/baselineTreeNodes.tsx` · `web/src/pages/ProjectBaselineTree.tsx`；新建：`tests/e2e/test_d15_point_archive_ui.py` | 3 |
| **T324** | 文档回填（非代码，不计 R30）：`specs/19-.../spec.md` / `plan.md` / `tasks.md` / `收官总结.md` · `PROGRESS.md` · `specs/验证约定.md`（R45/R49）· `README.md` | — |

**不动的文件（零改动清单）**：
- `migrations/versions/0045_*.py` 及以前**全部历史迁移**（R22）。
- 旧链路 `POST /analyses/{id}/apply` 与 `ApplyResultOut`、`app/incremental/impact_router.py` 旧 apply 路径（除 T325a 的 adopt 可选参数）。
- `app/baselines/service.py` 的 `migrate_functions`、既有 migrate 端点（E7 复用，后端零改）。
- `app/baselines/service.py` 的 `update_feature_point` / `delete_feature_point` 既有 PATCH/DELETE 语义（D15-3 复用，后端零改）。
- 既有标签表结构、`baseline_labels` 命中口径、进度条 X/Y 计算（D8 只改文案）。
- `app/incremental/matcher.py` 的 `match_discarded` / `match_filtered` 分桶逻辑（E8 不改后端）。
- 既有 testid（R29 零改名）。
- `web/src/pages/aiProgress.ts` 等 18 期已验收渲染逻辑（除 T318 的 `BaselineDeriveDrawer.tsx` 新增 merge_skipped 展示）。
- 无新增运行时依赖（N5）。

---

## 4. 红线（零改动清单 / 本期总红线）

> 完整红线表见 `spec.md` §0 与 `tasks.md` §4（每条配「怎么验」）。零改动清单见 §3 末。

| # | 红线 | 怎么验 |
|---|---|---|
| **R19** | 全界面可读性：内部枚举 / 机器码 / 裸 ID 禁上界面（来源标注、分析批次 id 同样适用） | e2e + 截图（AC-525 / AC-528 / AC-530） |
| **R20** | 零物理删除、存量不回填：provenance 只增不改；不批量回填存量四字段 | `git diff` 扫 delete + 行数断言 |
| **R22** | 历史迁移零改动（`0045` 及以前） | `git diff` 迁移范围为空 |
| **R24** | 语义补全调用次数不变 | 调用数断言 |
| **R25** | 契约锚点同步：apply 响应 3 具名字段 + 新读端点 `field-provenance` 纳管（21→22 端点 / 38→39 对）+ 变异 | 契约脚本 + 变异 |
| **R28** | 推导调用次数不变（阶段 1：N 章 = N 次） | `baseline_derives.call_count` / `llm_run_logs` 断言（AC-531 / AC-533） |
| **R29** | 既有 testid 零改名；改断言不删用例 | `git diff -U0 web/src/pages` + e2e grep |
| **R30** | 单任务代码+测试 ≤ 5 文件 | 逐提交 `git diff --stat` |
| **R33** | 契约键两处完全相等 | 单测 |
| **R42** | 回写抽取调用口径：≤1 次/apply、不重试、不按行循环；失败/非法整批不写并明确报错 | 单测（AC-522） |
| **R44** | 模型 vs 代码分工：模板规则强化 + 阶段 2 全局归并 = 模型主判；代码兜底仅空模块剪枝 + 同名/明确映射（不扩中文接口功能归并、不引入相似度枚举） | 单测 + 注释断言 + AC-535 + AC-537 |
| **R45** | （D2 / B3）阶段 2 全局归并调用豁免：固定 +1 次，总调用 = 章数 + 1，`baseline_derives.call_count` 与 `baseline.derive.run` 审计 JSON `model_call_count` 两处对照；R28 本条不动 | 调用数断言（AC-533） |
| **R46** | （D3 / D4）回写不丢信息：`function_desc` 不整段替换；`api_info` 只接受四段结构；原值逐字保留；`CONFIRM_REQUIRED` 退役 | 单测（AC-520 / 521 / 522 / 523 / 540） |
| **R47** | （D6 / B1）provenance 只记录本次写入片段（截断后），不写字段全量；19 期只写回写来源；不物理删除 | 单测（AC-524） |
| **R48** | （D7 / S2）基线刷新不整页 reload、不轮询、不 remount：不 `location.reload()`；事件订阅重取 + 清空 points 缓存并重取已展开功能点 | e2e（AC-527） |
| **R49** | （D13 / B4，**已确认保留**）模型可复现口径：`LLMRequest.temperature` 默认 `None` 不传；仅推导链路显式传 0；模型参数写进审计 JSON；既有 `test_openai_compat.py` 改断言不删用例；provider 不支持固定时验收记录显式标注「不可复现」，禁止假绿 | 单测 + 审计 JSON 断言（AC-541）+ AC-532 判定记录 |

---

## 5. 测试计划

| 层 | 文件（新建 / 改） | 覆盖 AC / 红线 |
|---|---|---|
| 后端单测 · 回写 | `tests/incremental/test_match_apply_writeback.py`（改） | AC-520 / 521 / 522 / 523 / 524（响应段）/ 540 / R42 / R46 / R47 |
| 后端单测 · provenance | `tests/baselines/test_field_provenance.py`（新建） | AC-524 / 525 / 526 / 540；权限（成员/访客/非成员）；R47 |
| 迁移测试 | `tests/migrations/test_0046_baseline_field_provenance_and_derive_v6.py`（新建） | AC-534 / 538 / 539；R22；往返 / 新库 / V5 逐字常量钉子 |
| 后端单测 · LLM | `tests/llm/test_openai_compat.py`（改断言不删用例） | AC-541；R49 |
| 后端单测 · 推导 | `tests/baselines/test_derive_reproducibility.py`（新建）· `test_derive_context_budget.py`（新建）· `test_derive_global_merge.py`（新建）· `test_derive_empty_module_prune.py`（新建） | AC-531 / 532（前置审计）/ 533 / 535 / 541；R28 / R44 / R45 / R49 |
| 后端单测 · 既有项 | `tests/incremental/test_graph_path_decouple.py`（新建） | 17-1 / 17-7（spec §7.4） |
| 后端单测 · D15 | `tests/e2e/test_d15_point_adopt_merge_ui.py` 内的 API 断言（e2e 环境） | AC-542 / D15-1 |
| 集成 / e2e | `tests/e2e/test_match_writeback_ui.py`（改）· `test_baseline_provenance_ui.py`（新建）· `test_baseline_refresh_after_writeback_ui.py`（新建）· `test_match_evidence_ui.py`（改）· `test_baseline_function_migrate_ui.py`（新建）· `test_match_discard_split_ui.py`（改）· `test_derive_merge_skipped_ui.py`（新建）· `test_d15_point_adopt_merge_ui.py`（新建）· `test_d15_point_archive_ui.py`（新建）· `test_match_analysis_ui.py`（改）· `test_readability_audit_ui.py`（改） | AC-520 ~ 530 / 533（前端）/ 542 / 543；R19 / R29 / R48 |
| 契约 | `scripts/check_frontend_contract.py`（T310b 改 + 变异） | R25 / R33；22 端点 / 39 对 |
| 真实模型 | T322（非 Matrix 真实复跑 + 人工判定表）· T324（Matrix 双文档 + 两次推导 AC-532） | AC-532 / AC-536 / AC-541（provider 不支持标注） |
| 迁移往返 / 静态检查 | `check_migrations.py --strict` · `check_migration.py` · `check_migration_roundtrip.py` | AC-538 / AC-539；R22 |

**变异测试（关键，随各 Task 做，逐项还原）**：
- M1 T306：删掉 `_is_api_info_block` 校验 → AC-522 用例红（约束句写进 `api_info`）。
- M2 T307：恢复 `function_desc` 整段替换 → AC-520 红；截断改为截头 → AC-540 红。
- M3 T310：契约脚本锚点不改（仍 21/38）→ 脚本红（端点/PAIR 缺失）；改坏 TS `FieldProvenance.content_fragment` 字段名 → 契约红。
- M4 T312：`ProjectBaselineTree` 去掉 `setPoints({})` → AC-527 e2e 红（已展开功能点旧值）。
- M5 T316a：provider 无条件写 `temperature` → `test_ac_111...`（默认不含）红；T316b 去掉推导 `temperature=0` → AC-541 请求体断言红。
- M6 T317：**去掉上下文 25% 独立上限** → 上限断言红（正文优先断言现状即绿，只做回归）；T318：阶段 2 失败标 `partial_failure` → AC-533 区分断言红；功能数校验去掉 → 超出用例红。
- M7 T319：跳过内容下沉直接删空模块 → AC-535 内容不丢用例红。
- M8 T325a：合并分支改为新建 → AC-542「不新建」断言红；provenance 不写 → 红。
- M9 T325b：归档菜单改回物理删除或调错 status → AC-543 断言红。
- M10 T303? 不适用；T308：把 `FIELD_MISMATCH` 走二次确认弹窗 → e2e 单列说明块断言红。

---

## 6. 验证命令

### 6.1 环境与迁移（任何连库命令先显式设 `$env:DB_DSN`）

```powershell
# 环境自检（e2e 库加 --expect-db e2e）
& .\.venv\Scripts\python.exe scripts\dev_check.py

# 迁移 head / 往返（T309、T324）
& .\.venv\Scripts\python.exe -m alembic heads
& .\.venv\Scripts\python.exe scripts\check_migrations.py --strict migrations/versions/0046_baseline_field_provenance_and_derive_v6.py
& .\.venv\Scripts\python.exe scripts\check_migration_roundtrip.py
```

### 6.2 后端定向与全量（全量必须串行；用 --junitxml 读数字；不重复 -q）

```powershell
# 定向（各 Task 按卡执行）
& .\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_apply_writeback.py tests/baselines/test_field_provenance.py tests/migrations/test_0046_baseline_field_provenance_and_derive_v6.py
& .\.venv\Scripts\python.exe -m pytest tests/llm/test_openai_compat.py tests/baselines/test_derive_reproducibility.py tests/baselines/test_derive_context_budget.py tests/baselines/test_derive_global_merge.py tests/baselines/test_derive_empty_module_prune.py
# 全量（T324，干净库，串行）
& .\.venv\Scripts\python.exe -m pytest tests/ --ignore=tests/e2e --junitxml=var/pytest-full-19.xml
```

### 6.3 契约与前端（涉及前端 → **三段缺一不可**）

```powershell
# ① 契约脚本（T310b 后为 22 端点 / 39 对；改动前先变异）
& .\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# ② 前端构建 + lint（web 目录）
npm run build
npm run lint

# ③ 起 e2e 环境（run_e2e.py 自动设 --expect-db e2e）+ 定向用例
& .\.venv\Scripts\python.exe scripts\run_e2e.py -- -k "test_match_writeback_ui or baseline_provenance or baseline_refresh_after_writeback or match_evidence"
& .\.venv\Scripts\python.exe scripts\run_e2e.py -- -k "match_discard_split_ui or baseline_function_migrate or derive_merge_skipped or d15_point"
# 全量（T324）
& .\.venv\Scripts\python.exe scripts\run_e2e.py -- -q --no-header --junitxml=var/e2e-full-19.xml
```

- **一次性截图核对**：每个前端 Task 跑完链路后截图落 `.screenshots/T<n>/`（文件名含 AC 编号），**逐张看过**无折行 / 错位 / 空白；screenshot 不只看 e2e 绿。
- **造数登记**：会写库的验证先圈定数据并登记项目 ID / 用途，告知用户「这几条是我造的，请勿同时操作」；`cleanup_e2e_data` 需补 `baseline_field_provenance` 清理（T309 / T324 检查；`FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效）。
- **e2e 数据隔离**：`run_e2e.py` 自动设 `DB_DSN` 指向 e2e 库并用 `dev_check.py --expect-db e2e` 断言隔离。

### 6.4 真实模型（T322 / T324）

```powershell
# 使用真实 provider（minimax / MiniMax-M3）；无凭据 → 记录「无法执行」，不得假绿
# T322：非 Matrix 文档（订单/支付域）推导 + 增量 → 产出 p2-2-generalization.md + 人工判定表
# T324：Matrix 文档连续两次推导（AC-532：记录差异表 / provider 不支持固定时显式标注「不可复现」）
```

---

## 7. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| T306/T307 改同一测试文件冲突 | 两个 Task 都改 `test_match_apply_writeback.py`，交叉提交易混 | 按 T 号顺序各自提交；T306 只加语义校验用例，T307 追加保留+追加/截断用例，禁止回改 T306 断言 |
| T310a 未暴露响应字段前 e2e 断言 3 字段失败 | T310a 后端 outcome 已有字段但 API schema 未加 | T310a 只做后端单测 / 路由读端点；响应字段断言放 T310b；T308 e2e 不依赖 3 新字段 |
| 契约脚本在 T310a 变红 | 新读端点已存在但 `is_tracked_endpoint` 未纳管 / 锚点未加 | T310a 不改契约（端点未纳管、前端未调用 → 仍 21/38）；T310b 同时改端点纳管 + PAIRS + TS + 锚点，一次提交保绿 |
| `LLMRequest.temperature` 默认 `None` 影响既有 mock / 其他任务 | 其他任务若依赖默认 0.0 会行为变化 | 仅 `temperature is not None` 写 body；检查所有 `LLMRequest(` 构造，确认只有推导链路显式传 0；跑 `tests/llm` + `tests/incremental` 回归 |
| T306 只加校验、不动抽取契约 | 模型自由输出 `api_info` → 校验大面积不过 → 整批 409 整批不写（把 P0 缺陷变成不可用） | 同一文件（`app/incremental/apply.py`）**同步**把四段结构写进 `WRITEBACK_SYSTEM_PROMPT`，契约与校验同源；先用真实样本验判据误杀率，误杀高则放宽判据（只判「非四段且含约束句」） |
| `baseline_field_provenance` 外键/清理 | 新表未入 `cleanup_e2e_data` → e2e 留数据 | T309 把新表加入 e2e 清理清单（或 T324 核对）；不加外键到 baseline 实体 |
| 阶段 2 输入超预算 / 输出非法 | 阶段 2 抛错影响整轮 | 严格走 D14：捕获 → 保留阶段 1 + `merge_skipped=true` + reason；不重试；`call_count` 仍记 章数 + 1 |
| 阶段 2 归并结果功能数变多 | 结构变差 | 功能数 ≤ 阶段 1 硬校验，超出丢弃阶段 2 并标 `merge_skipped`（reason=function_count_exceeded） |
| 上下文变长挤正文 | 章节正文被截，抽取质量降 | 预算分账：先按 `int(total*0.25)` 截上下文，正文保底；单测钉住正文优先；超过上限注明省略数量 |
| `points` 缓存清不干净 | 切回基线 Tab 功能点仍旧 | 事件回调必须 `setPoints({})` 后再 `reload()`，且重取已展开功能点（不能只 reload 树） |
| 事件派发时机 | apply 成功但 confirm 分支未派发 / 失败也派发 | 仅在成功写入（含 confirmed 成功）派发 `baseline:writeback-applied`；失败 / 409 不派发 |
| `已固化` 文案波及 e2e | 只改了 `MatchEntityTable`，漏改 `test_match_evidence_ui.py` L262 | T313b 专门改断言不删用例；`MatchAnalysisPanel` 注释不改（非渲染文本） |
| Tab 改名漏改 | `MatchAnalysisPanel.tsx` L1787 / L1942 两处 Tab label 有一处残留 | T315 grep 全仓「未命中与丢弃」确认无残留（测试 / 注释按需） |
| 非管理员迁移 403 | 菜单对非管理员也渲染 → 点击后 403 无提示 | T314 e2e 覆盖 403 中文提示；前端按 `canManage` 隐藏或提示（沿用既有页面权限口径） |
| D15-2 功能点草稿缺父级 | 功能点草稿采纳需要 `parent_id`（功能 id），前端现有表单只有模块选择 | T325a 在三选一弹窗 / 采纳前明确选择所属功能（或复用 row parent）；后端校验缺父级 → 400 `ADOPT_TARGET_INVALID` |
| D15-2 `field_name` CHECK | provenance 写 `description` 若被 0046 CHECK 拦住 | 0046 `ck_bfp_field` 已含 `'description'`（§2.5 落地细化）；单测覆盖 |
| D15-3 归档点仍展示 / 仍可回写 | archived 点在默认视图仍可见或被回写 | 既有 `status` filter 默认 active 隐藏；回写 `load_active_targets` 已只加载 active；e2e 断言归档后不再可回写，取消归档恢复 |
| 17-10 回退格式断言 | 改裸 id 兜底为「—」会破 `test_match_analysis_ui.py` L521 | T321a 同步改断言不删用例；服务层数据不动 |
| 文件数超 R30 | 实施中顺手多改文件 | 每 Task 开始前列文件清单；超 5 先停手按 `specs-planning` 拆分规则登记 §6.1 再继续 |
| 变异测试还原不彻底 | 改坏文件忘了还原 / 库数据残留 | 变异后立即还原并复跑；连库变异按「铁律九」还原库（见 `specs/验证约定.md`） |


