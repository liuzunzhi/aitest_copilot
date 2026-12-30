# 18 期 · 项目 5 暴露 10 条问题闭环（plan）

> **状态**：**2026-12-30 已收官**（T295 ~ T305 + T303a/T303c/T303b 全部完成；AC-506 ~ AC-519 通过；收官总结见 `specs/18-project5-issues-closure/收官总结.md`）；方案稿已 Review 通过；全局规则已落盘 `specs/验证约定.md §8`。
> **spec**：`specs/18-project5-issues-closure/spec.md`
> **方案稿**：`.trae/documents/18-project5-issues-closure.md`
> **全局规则**：`specs/验证约定.md §8`（模型 vs 代码职责分工，全期生效）
> **任务号**：T295 ~ T305（T303 拆 T303a / T303c / T303b）· **AC**：AC-506 ~ AC-519（14 条）· **迁移**：`0045`（head 0044 → 0045）

---

## 1. 总体设计与执行顺序

```text
阶段 0：三件套 Review（D1=B / D2=B / B1=C / M1~M6 / §0.1 分工 / §11 第二阶段前置 已定）
   │
   ├─ 批次 1（启动快修）：T295（3.3） ∥ T296（2.2） ∥ T297（1.2，0045）
   │
   ├─ 批次 2：T298（2.1） ∥ T299a（后端）→ T299b（前端） ∥ T301（3.1）
   │              │
   │              └─ T300（1.3）                 ← 依赖 T299a（同改 derive.py）
   │
   ├─ 批次 3：T302（3.2） ∥ T304（2.4）
   │
   ├─ 批次 3 末尾 / 3-4 之间：T303a（后端回写+抽取+冲突/审计）
   │                          → T303c（契约+e2e）
   │                          → T303b（前端提示+二次确认）
   │
   └─ 批次 4：T305 收尾（真实模型 + 全量回归 + 契约 + 0045 往返 + 文档回填）
```

- 所有 Task 代码+测试 ≤5 文件（R30）；T299a/T299b/T303a/T303c/T303b 各 ≤5；不阻塞前面小修。
- 模型 vs 代码分工（方案稿 §0.1 · 验证约定 §8）：**模型负责语义判断与内容生成**（字段填充、归属判断、用词、归并/抽取/归类/跳转归属/模块归属）；**代码负责**① 界面呈现（渲染/格式化/可读化/分页/列宽/不露内部码）、② 人工操作（改判/撤销/采纳/编辑/确认/二次确认/批量/状态流转）、③ 边界校验与兜底（原文校验/不误合校验/字段白名单/长度截断/归一化比较/冲突检测）、④ 事务与可追溯（留痕/审计/版本快照/幂等/回滚/重试容错）；**代码不做语义主判（映射表/白名单/正则只做兜底，标注兜底定位、定期评估缩窄）**；**换文档可复用性优先**（某文档专属枚举只是临时兜底，终态为模型主判+代码通用校验）。

---

## 2. 分组设计

### 2.1 A 组：推导模板/字段（T297 / T299a / T299b / T300）

#### 2.1.1 T297 · 0045 迁移（1.2 功能描述字段）
- **迁移**：新增 `migrations/versions/0045_*.py`，`down_revision="0044"`，**零 DDL**；只更新推导模板正文 V4 → V5。
- **做法**：参照 0044 的写法——在迁移文件内**复制 V4 正文常量并只改输出 JSON 示例**，补 `function_desc` / `api_info` 两键；V4 规则 1~13 原句逐字保留（R35）；按模板名称/类型定位（不硬编码 id）；`downgrade` 逐字还原 V4。
- **测试**：新增 `tests/migrations/test_0045_*.py`：新库 `upgrade head → downgrade 0044 → upgrade head`；断言 V5 含两键、V4 原句保留、降级正文 == 0044 常量；`0044` 零 diff（R22）。
- **前端**：无需改 `BaselineDetailPanel`（已有 `function_desc` 行）；AC-509 确认有值时可见、空值隐藏、补充说明顺序稳定。

#### 2.1.2 T299a / T299b · 单章坏 JSON 容错（1.1，拆两 Task 防超 5 文件 + R19）
**T299a · 后端单章重试 / 部分失败统计（AC-511 / AC-512）**
- **文件（≤5）**：`app/baselines/derive.py`、`app/baselines/service.py`、`app/baselines/schemas.py`（`DeriveStats` 加 `failed_chapters`/`partial_failure`）、`tests/baselines/test_derive.py`（或新增 `test_derive_retry.py`）。
- **定位**：模型输出稳定性 + 代码单章重试容错。
- **实现**：
  - `derive.py` 逐章解析 `parse_modules`：捕获 JSON/根结构错误（`LLMOutputInvalid`）→ 该章重试 1 次；
  - **只重试** JSON/根结构错误；provider 超时/鉴权/限流不重试；
  - 重试仍失败：记 `skipped_chapters.append({chapter_id, reason:'llm_output_invalid'})`，继续其余章；不整次回滚、不丢已产出候选；
  - `service.py` stats 增加 `failed_chapters` 计数与 `partial_failure=true`；`DeriveStats` 同步新增两字段；日志不记原始响应正文；
  - 总调用 = 章数 + 重试章数（spec 登记 R36 豁免，不算 R24/R28 违反）。
- **测试**：坏 JSON→重试成功；连续坏→跳过+其余落库；全坏→失败；调用次数；provider 异常不重试。

**T299b · 前端中文映射 + TS 类型（AC-512 / R19）**
- **文件（≤5）**：`web/src/pages/aiProgress.ts`（`SKIP_REASON_LABEL` 补 `llm_output_invalid: '模型输出非法'`）、`web/src/api/index.ts`（`BaselineDeriveStats` 补 `failed_chapters`/`partial_failure` 可选字段）。
- **实现**：进度/结果区只展示中文原因，不露 `llm_output_invalid` 原码；类型与后端 `DeriveStats` 同步。
- **验证**：前端中文映射单测/断言 + `npm run build`/`npm run lint`；R19 扫描无原码。

#### 2.1.3 T300 · 跳转预期下沉（1.3，模型主判断 + 代码兜底；落点选 ② `derive.py` 后处理）
- **定位**：**模型主判断 + 代码兜底**——模型按模板规则 10（V4 已写「跳转写 `expected_results`」）判断跳转归属并写 `expected_results`；T300 只在模型未遵守时做确定性兜底，不写成代码主逻辑（R43/R44）。
- **落点（B2 拍板选 ②）**：`derive.py` 后处理，作用于**候选树同模块的「全部候选功能」**（不是已入库基线 active 功能；**不引用已入库基线功能 id**）。
- **后处理**（`derive.py`，归并/疑似跳转后）：
  1. 对模块级 `expected_results` 按 `；`/`;`/换行拆句；
  2. 跳转句识别：含「跳转」或匹配「进入/打开…界面/页面」；
  3. 下沉到本模块**全部候选功能**的 `expected_results`（换行追加、逐行去重；保留原有「登录成功，进入系统。」）；
  4. 非跳转句留模块级；模块级 expected_results 保留不清空（若拆分后仅剩跳转句则原样保留）；
  5. 无关模块逐字不变（负例）。
- **测试**：新增 `tests/baselines/test_derive_jump_expectations.py`：构造候选树同模块多候选功能（如登录模块的扫码登录、账号密码登录候选），断言全部候选功能均追加、非跳转句留模块级、模块级不清空、无关模块负例、无独立跳转功能。

### 2.2 B 组：增量分析链路（T295 / T302 / T304 / T303a/c/b）

#### 2.2.1 T295 · 批次下拉刷新（3.3）
- `MatchAnalysisPanel.tsx` 抽出/复用批次刷新函数：`startAnalysis` 创建后与 `finishRun` 成功后重拉 `fetchMatchBatches`，更新 `batches` 并选中当前 analysis；修复 `batches.length===0` 永久禁用。
- 防轮询竞态：单次完成只刷新一次/在途保护；失败轮不破坏已有列表。
- 切批次：重载 tree/rows/已评审/章节勾选/选中行（复用既有加载逻辑），不是只改下拉值；B1→B2→B1 往返 + 刷新持久化。
- e2e：新增 `tests/e2e/test_match_batches_refresh_ui.py`：0 批次→分析 1→分析 2→下拉两项；切 B1 主表 12 行 + Tab② 15 草稿；往返/刷新/重置。

#### 2.2.2 T302 · 采纳后可见性/回执（3.2）
- `MatchNewDraftPanel.tsx`：采纳成功后顶部回执 Alert（已采纳 N/失败 M）+ 保留已采纳行（「已采纳」Tag 置灰）或增加「待处理/已采纳」筛选；复用 `new-drafts?status=`，后端零改。
- e2e：全选采纳 15 条→回执 + 表格不空；刷新仍可见；改既有草稿 e2e 断言不删用例。

#### 2.2.3 T304 · 进度条行粒度（2.4，D2=B / M4）
- `MatchAnalysisPanel.tsx` 复用 `matchMeta.reviewedTargetKey(target_type,target_id)`：
  - `reviewedKeys = new Set(appliedLabels.map(l => reviewedTargetKey(l.target_type, l.target_id)))`；
  - `reviewedRows = rows.filter(r => reviewedKeys.has(reviewedTargetKey(r.matched_target_type, r.matched_target_id)))`；
  - 分子 = `reviewedRows.length`（共享目标 affected 行也计入）；**分母 = `snapshot.total`（changed+affected 总数，主表同源稳定定义；不用 `rows.length`——rows 是分页结果）**；
  - 更新 `本轮已评审 X 条 / 共 Y 条` + `Progress` percent；撤销一条后同步回落；累加视图不显示该条。
- 13393 全选应用 → 12/12=100%；13394 → 10/10=100%；多行同目标同时计入/回落。
- e2e：更新 `test_match_analysis_ui.py` 断言 + 截图；无契约变更。

#### 2.2.4 T303a · 后端字段级回写 + B1=C 抽取 + 冲突/审计
**端点与响应（B1 拍板）**：全部走 `POST /analyses/{analysis_id}/match-results/apply` + `ImpactReviewIn` / `ImpactReviewOut`；**不碰旧链路 `POST /analyses/{id}/apply` 与 `ApplyResultOut`**。

**数据来源 B1=C**（已实证 A/B 不可行）：
- apply 时对 changed/affected 行聚合 **1 次模型调用**（≤1 次/apply、0 变更 0 次、不重试、不按行循环）；输入=entity_name + raw_context + diff_excerpt added/removed + 目标当前四字段；输出仅 `{target_type,target_id,fields:{constraints?,expected_results?,function_desc?,api_info?}}`；失败/非法整批不写并返回明确错误；R24/R28 豁免（R42）。
- 零迁移：不缓存抽取结果；调用次数记 `llm_run_logs`（stage=`match_writeback_extract`）或审计 JSON `model_call_count`。

**回写事务（M1/M2）**：
- 扩展 `apply_match_results` / `review_entities`（`apply.py` / `impact.py` / `service.py`）；抽非 commit helper `_apply_function_fields(..., commit=False)` / `_apply_feature_point_fields(...)`（**`update_function` 的非 commit 版本；helper 自动写 `baseline.function.update`**）；
- 文本比较（B-2/B-3）：归一化（`\r\n→\n`、逐行 trim、去空行、行内连续空白折叠）；空字段直写；相同或新值行已全部包含→去重；不同→**整批不写**并返回 409 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED`（detail 带字段/已有值/待写值）；`confirm=true`（可带 `confirm_fields`）后 `function_desc` 覆盖、其余三字段换行追加为主（逐行去重）；不做 LLM 语义等价；
- 只写四字段白名单中变更涉及字段；`category` 不动；`description`/`ui_elements` 不写；
- 每次有实际回写生成**新 `baseline_revisions`（status=submitted）**：`resolve_revision` 加 `force_new`（或等价参数），不复用/不覆盖 18652；**新 revision 的 `structure_json` 留空（与 `resolve_revision` 的 submitted 占位一致），approve 时用回写后的基线内容冻结**；回写+标签+新 revision 同一事务；
- **两个审计并存**：helper 自动写 `baseline.function.update`，另加 `incremental.match.writeback`（target、fields before/after、revision_id、model_call_count）；function 内容变化 `version_no += 1`（功能点无该列）；不自动批准；**权限沿用成员可写、访客 403（`ensure_match_member_writable`），不收紧到管理员**。
- 测试：新增 `tests/incremental/test_match_apply_writeback.py`：四字段映射（13393 样例 836→22775 constraints、835→6644 constraints）；归一化去重；文本不同→409 且无任何写入；confirm=true 覆盖/追加；新 revision（`structure_json` 留空）与 approve 冻结口径/事务回滚/双审计并存/幂等/`version_no`/抽取调用 0/1/失败不写。

#### 2.2.5 T303c · 契约 + e2e（必改）
- **端点**：`POST /analyses/{analysis_id}/match-results/apply`（`app/incremental/match_router.py` 传入 `confirm`/`confirm_fields`；**不改旧 `/analyses/{id}/apply`**）：
  - `ImpactReviewIn` 增可选字段 `confirm?: bool`（默认 `false`）、`confirm_fields?: string[]`（保留 `items[]`）；
  - `ImpactReviewOut` 追加 4 个**顶层扁平字段**：`writeback_written_fields: list[str]`、`writeback_conflicts: list[dict]`、`writeback_needs_confirm: list[dict]`、`writeback_model_call_count: int`（保留既有 `reviewed_count`/`skipped_missing`；冲突/待确认对象形如 `{field, existing, incoming, reason}`）；
  - 409 错误码 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED`，detail 带字段/已有值/待写值。
- **前端类型**：`web/src/api/index.ts` 的 `ImpactReviewResult` 同步 4 个字段（`web/src/api/client.ts` 错误码文案归 T303b）。
- `scripts/check_frontend_contract.py`：端点仍 21；**PAIRS 37→38**（新增 1 对 `ImpactReviewOut ↔ ImpactReviewResult` 的 4 个 `writeback_*` 字段；既有对同步补字段）；变异：删任一 `writeback_*` 字段 → 红 → 还原（R25）。
- 集成/契约 e2e：首次 409 整批不写→confirm=true 重提成功；抽调用失败整批不写。
- **文件（≤5）**：`app/incremental/schemas.py`、`app/incremental/match_router.py`、`scripts/check_frontend_contract.py`、`web/src/api/index.ts`、契约/集成 e2e 1 文件。

#### 2.2.6 T303b · 前端提示 + 二次确认
- `MatchAnalysisPanel.tsx` / `MatchEntityTable.tsx`（文案/确认）/ `web/src/api/client.ts`（`CODE_TEXT` 加 `MATCH_WRITEBACK_CONFLICT`、`MATCH_WRITEBACK_CONFIRM_REQUIRED` 中文）：
  - 成功提示「已应用 N 条并回写字段 X/Y…」；消费顶层扁平 `writeback_written_fields`/`writeback_conflicts`/`writeback_needs_confirm`/`writeback_model_call_count`；
  - 409/needs_confirm 展示字段/已有值/待写值清单并二次确认，带 `confirm=true`（可带 `confirm_fields`）重提；
  - 基线详情可见回写内容；不自动批准 revision。
- e2e：新增/更新 `test_match_analysis_ui.py` / `test_match_override_ui.py`；截图。
- **文件（≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`、`web/src/pages/MatchEntityTable.tsx`（如需）、`web/src/api/client.ts`、e2e 1 文件。

### 2.3 C 组：模块归属/语义补全（T301）

- **定位**：**模型主判断 + 代码兜底**（模型判断归属是主，`validate_module_name` 是代码校验兜底；§0.1 / R37）。
- **Prompt（L2 拍板）**：**保留「基线已有模块名」清单段、不整段删**；**改标题与措辞**（如 `## 基线已有模块名（仅供参考，不强制复用）`，不再出现「优先复用」）；改为按业务域判断：业务归属明确且与已有模块同域才复用；新业务领域/不确定→留空或新建，不得因名称相近硬挂；原文有「文件分享」可用原词，不在原文丢弃；每批仍 1 次调用（R24），输出契约键不变（R33）。
- **`validate_module_name` 改优先级（B3/L3 拍板）**：新实体/语义补全不再因「已有模块名」自动放行；**复用仅凭「原文出现」（子串匹配 `name in document_text`，沿用现口径，不改词边界）**；**不沿用 17 期 `DOMAIN_ALIAS`、不新建第二套枚举/白名单**；否则丢弃（`parent_module_name` 留空）。
- **既有测试**：更新 `tests/incremental/test_match_semantic.py` 的 `test_ac_494_validate_module_name_reuse_existing_or_in_document`（L708-736）、`test_ac_494_prompt_contains_baseline_module_names_and_wording`、`test_ac_494_complete_details_passes_module_names_and_calls_once`（Prompt 标题/措辞不再含「优先复用」，保留清单段）；新增负例/对例：分享类不挂「文件传输列表」、文件分享原词可用、文件共享丢弃；**不再保留 `/logout→登录` 对例**；登记偏差。

### 2.4 D 组：呈现可读性（T296 / T298）

#### 2.4.1 T296 · 候选清单裸 ID（2.2，M6 拍板）
- `MatchTraceDrawer.tsx`：候选清单 Tag 由 `[type #id]` 改为中文可读名（如「功能点 · 账号登录」）；复用 `matchMeta` 现有类型词典；**未知类型兜底只加在候选清单 Tag（本地）：词典未收录类型固定显示「其他 · 未知实体」；不改全局 `matchMeta.matchedTargetLabel`（它仍为 `?? targetType`，其余 5 处调用不受影响）**；候选区块/数量/命中高亮保留；`match-trace-candidate-{type}-{id}` testid 零改名。
- e2e：`tests/e2e/test_readability_audit_ui.py` 展开③段折叠区断言无 `#\d+`、无英文枚举、含中文名；**只断言候选清单，不波及其他界面**；截图。

#### 2.4.2 T298 · 来源列语义拆分（2.1）
- `MatchEntityTable.tsx` + `matchMeta.ts`：
  - 来源列固定显示「模型判定」（人工改判后按口径「已人工改判」）；
  - 新增独立「提示」列：`建议人工确认` / `置信度偏低` / `护栏改判`；新增 `match-entity-hint-{id}` testid（既有 testid 零改名）；
  - 删除 tooltip「（不改判）」旧措辞，仅保留中文说明；`guard_note` 原码仍留库不展示；
  - 1024 视口不压列/表头断言；tooltip 全文扫描无「不改判」与原码。
- e2e：更新 `test_match_override_ui.py`（+ readability e2e 如需）；截图。

---

## 3. 测试与验证策略

| 层 | 内容/命令 |
|---|---|
| 后端单测 | `pytest tests/baselines -q`（T297/T299a/T300）；`pytest tests/incremental -q`（T301/T303a）；`pytest tests/migrations -q`（0045 往返） |
| 契约 | `python scripts/check_frontend_contract.py`（T303c：端点 `match-results/apply`，`ImpactReviewIn/Out` 四个顶层扁平字段，**PAIRS 37→38**；变异：删/改任一 `writeback_*` 字段或 `confirm` body 锚点 → 必红 → 还原；旧 `/analyses/{id}/apply` 与 `ApplyResultOut` 零改动） |
| 前端 | `web/` 下 `npm run build`、`npm run lint`（0 errors、warnings 不新增） |
| e2e | `python scripts/run_e2e.py -- -k "..." -q --no-header`（按 Task 定向；T305 全量） |
| 真实模型 | T305 在项目 5 / 新建 Matrix 项目复跑推导+增量；**非 Matrix（订单/支付域）文档不纳入第一阶段通过条件（P2-2）** |
| 迁移 | 新库 `upgrade head`（0045）→ `downgrade 0044`（V4 逐字）→ `upgrade head`；`0044` 零 diff |
| 红线自检 | R19/R20/R22/R24/R25/R28/R29/R30/R33/R35~R44 逐条核对；单任务文件数 ≤5 |

---

## 4. 关键风险与规避

| 风险 | 规避 |
|---|---|
| B1=C 抽取失败/成本/映射错字段 | ≤1 次/apply、不重试、失败整批不写；四字段白名单+非空校验；文本比较+confirm；13393 样例单测；R42 豁免登记 |
| B2 冲突不可判定/静默覆盖 | 不做 LLM 语义等价；归一化文本比较；首次 confirm=false 整批不写；confirm=true 重提；e2e 二次确认 |
| M1/M2 事务/revision/审计不一致 | 抽非 commit helper（`update_function` 非 commit 版本；自动写 `baseline.function.update`）+ 另加 `incremental.match.writeback`（两审计并存）；`force_new` 新 submitted revision（**`structure_json` 留空，approve 时用回写后的基线内容冻结**）；同事务；权限成员可写/访客 403（`ensure_match_member_writable`）；不自动批准 |
| T303 文件数超 R30 | T303a 后端回写+抽取+冲突/审计 ≤5；契约+e2e 拆 T303c；前端拆 T303b；T303b 含 `web/src/api/client.ts`（CODE_TEXT 两码） |
| T300 定位跑偏/误改 | 模型主判断 + 代码兜底（模板规则 10 主判、T300 兜底）；落点 `derive.py` 后处理；**目标为同模块全部候选功能（不引用已入库基线 id）**；按 `；`/`;`/换行拆句；仅跳转句下沉；模块级保留不清空；负例 |
| T301 定位跑偏/既有测试红 | 模型主判断 + 代码兜底；**仅原文出现子串校验（`name in document_text`）**；不沿用 `DOMAIN_ALIAS`、不新建白名单/枚举；Prompt 保留清单段改标题/措辞；更新 3 个 `test_ac_494*` 用例；负例单测 |
| T299a/T299b 异常误重试/部分失败被当成功/超 5 文件/R19 | 拆 **T299a 后端（4 文件）+ T299b 前端（2 文件）**；只重试 `parse_modules` JSON/根结构错误；provider 异常不重试；stats/skipped_chapters 展示部分失败；`aiProgress.ts` 中文映射 `llm_output_invalid: '模型输出非法'` 防 R19 裸码 |
| T295 竞态/状态残留 | 单次完成刷新一次/在途保护；切批次重置勾选/已评审/选中行；B1→B2→B1+刷新持久化 |
| T304 口径歧义/既有断言红 | 复用 `reviewedTargetKey`；**分母改 `snapshot.total`（不用 `rows.length`）**；多行同目标预期；登记 AC-447 口径变更；改断言不删用例 |
| T296 未知类型影响全局 | **兜底只加候选清单 Tag（本地「其他 · 未知实体」）；不改全局 `matchedTargetLabel`**；只测候选清单 |

---

## 5. 第二阶段前置（只登记，不在第一阶段实现；2026-12-30 拍板：**转 19 期承接**）

- **P2-1（19 期方案稿对比两方案，2026-12-30 追加方案 B）**：
  - **方案 A（既有）**：跨章上下文给「完整功能列表（模块→功能→功能点）」（不只给「相邻章标题 + 已产出模块名清单」；仍不改调用次数 N 章=N 次，R28；评估 prompt 预算/截断策略；单测：上下文含模块→功能→功能点 + 真实模型复跑验证泛化）。
  - **方案 B（用户提出）**：两次调用大模型——第一次分章节分析（N 次），第二次把第一次结果整体再交模型做全局归并 / 去重 / 模块层级重整（+1 次调用）。**增加 1 次调用需 R28 豁免 + 可复现处理**（temperature=0 / 固定 seed / 记录模型参数与输入摘要；provider 不支持时验收显式记录）；评估阶段 2 输入 token 预算 / 截断、失败或非法输出的降级策略。
  - 两方案均在**19 期方案稿对比后拍板**；未拍板前不改调用次数与 R28。
- **P2-2**：T305 真实模型复跑（对齐 T305 复跑节点）**另测一份非 Matrix 文档（订单/支付域）**，验证模型主判（跳转归属/模块归属/字段抽取）是否泛化，不只看 Matrix 项目 5；第一阶段 T305 仅以 Matrix 项目 5/新建 Matrix 为通过条件；非 Matrix 泛化验收归 **19 期**（原「第二阶段」）（产出真实模型记录 + 人工判定表；不通过不得宣称可复用）。
- **P2-3**：枚举退化（模型在非 Matrix 文档判准后，将 17 期同域映射表 8 条、T300 跳转句正则、T303a 四字段白名单/抽取校验等**缩窄为兜底**；不扩为主逻辑；17 期映射表已注释兜底定位，**19 期**评估缩窄（原「第二阶段」）；**T301 无白名单/枚举可缩窄（仅原文出现子串校验）**；记录命中/兜底比例并保留兜底单测）。
- **排期归属**：三项均登记原 18 期第二阶段前置，**2026-12-30 拍板转 19 期承接**（`P2-1 ~ P2-3` 保留原 ID 作溯源），不进入第一阶段 T295 ~ T305 通过条件；P2-2 可复用 T305 复跑节点，但非 Matrix 泛化验收不阻塞第一阶段收官。
- **2026-12-30 追加登记**：项目 6/7 测试暴露 8 条 → **转 19 期承接**，编号 `19-E1 ~ 19-E8`（P0 = `19-E6` 回写覆盖；P1 = E1/E2/E3/E5/E7；P2 = E4/E8；原登记为 `18-E1 ~ 18-E8`，仅期号变更），登记在 `PROGRESS.md`「19 期 · 候选清单（原 18 期第二阶段）」与本文件同目录 `收官总结.md §8`；**只登记、只评估、不改代码**；其中 19-E3 归 P2-1 两方案对比，19-E2 并入既有「真实模型缺口 2」。
- **边界**：第一阶段修完 10 条断点后「换文档能用」仍未达成；需 19 期承接的 P2-1 ~ P2-3 完成后才可宣称可复用。
