# 18 期 · 项目 5 暴露 10 条问题闭环（spec）

> **状态**：**2026-12-30 已收官**（T295 ~ T305 + T303a/T303c/T303b 全部完成；AC-506 ~ AC-519 通过；收官总结见 `specs/18-project5-issues-closure/收官总结.md`）；方案稿已 Review 通过；全局规则已落盘 `specs/验证约定.md §8`；**13 条评审修正（4 阻塞 + 6 中风险 + 3 低风险）已落盘**。
>
> **方案稿**：`.trae/documents/18-project5-issues-closure.md`（已拍板 + 评审修订：D1=B / D2=B / B1=C / B1~B4 + M1~M6 + §0.1 模型 vs 代码分工 + §16 第二阶段前置）。
> **来源**：17 期收官（2026-12-26）后用户新建项目 5（项目 id `32533`，库 `aitest_copilot_v2`）实测暴露的 **10 条**问题。
> **登记位置**：`PROGRESS.md` → `18 期 · 候选清单（2026-12-26 · 17 期收官后项目 5 测试登记）`（A ~ D 四组，`18-A1 ~ 18-D2`）；**2026-12-30 追加第二阶段候选 8 条，拍板改由 19 期承接（E 组 `19-E1 ~ 19-E8`，原 `18-E1 ~ 18-E8`；见 `PROGRESS.md`「19 期 · 候选清单（原 18 期第二阶段）」与本目录 `收官总结.md §8`，只登记不改代码）**。
>
> **裁决状态**：**D1=B（字段级回写）、D2=B（已固化命中行数）、B1=C（apply 时 1 次模型抽取）、B2 文本比较+confirm、B3 模型主判断+代码兜底（validate_module_name 兜底）、B4 模型主判断+代码兜底（模板规则 10 主判、T300 兜底）、M1~M6 全部已拍板**；执行期不再征询，变更须用户显式提出并同步改方案稿与三件套。

---

## 0. 一句话结论表

| 问题 | 结论 |
|---|---|
| **本期做什么** | **第一阶段 10 条断点**（A 推导模板/字段、B 增量分析链路、C 模块归属/语义补全、D 呈现可读性）→ 建议任务 **T295 ~ T305**（含 **T303a / T303c / T303b** 拆分）；**第二阶段前置 3 项**（P2-1 ~ P2-3）只登记、不进入第一阶段通过条件（**已转 19 期承接**） |
| **后端接口改不改** | **改 1 个既有端点**：`POST /analyses/{analysis_id}/match-results/apply`（【应用变更】）——`ImpactReviewIn` 增 `confirm`/`confirm_fields`，`ImpactReviewOut` 追加 4 个顶层扁平字段 `writeback_written_fields` / `writeback_conflicts` / `writeback_needs_confirm` / `writeback_model_call_count`，新增 409 错误码（**T303c**）。**不碰旧链路 `POST /analyses/{id}/apply`（`ApplyResultOut` 零改动）**。其余内部行为改动不改端点（T299a/T299b / T300 / T301）；T302 复用既有 `GET /new-drafts?status=` |
| **表结构改不改** | **唯一迁移 `0045`**（零 DDL，只改推导模板正文 V4→V5，补 `function_desc` / `api_info` 示例两键）；**T303a 零迁移**（复用四字段列 + 审计 JSON，不缓存抽取结果）；不改 `0044`（R22） |
| **AC 编号** | **AC-506 ~ AC-519**（17 期收官 AC-505），**14 条连续无缺号** |
| **任务号** | **T295 ~ T305**（**T303 拆 T303a / T303c / T303b**）；17 期收官 T294 |
| **迁移号** | **`0045`**（`down_revision = "0044"`，零 DDL 只改模板正文）；head → `0045` |
| **契约锚点** | 开工基线 **21 端点 / 37 对**；**T303c 端点仍 21、字段对按实际增量登记**（只增不减），同步 `scripts/check_frontend_contract.py` + 变异（R25） |
| **既有测试波及** | 后端 `tests/incremental/test_match_semantic.py`（`test_ac_494...`、Prompt 断言）；e2e `test_match_override_ui.py` / `test_match_analysis_ui.py` / `test_readability_audit_ui.py` / 草稿 e2e（**改断言不删用例、登记偏差**，见 §7.2） |
| **泛化边界** | **第一阶段修完 10 条断点后「换文档能用」仍未达成**；需 19 期承接的 P2-1 ~ P2-3 完成后才可宣称可复用（§11，原称「第二阶段」） |

### 0.1 第一阶段范围一览（= 建议执行顺序）

| 批次 | 序 | 候选/问题 | 内容 | 优先级 | Task |
|---|---|---|---|---|---|
| 批次 1（启动快修） | 1 | **18-B1 / 3.3** | 批次下拉刷新 bug（功能坏掉，**排最前**） | P1 | T295 |
| 批次 1 | 2 | **18-D1 / 2.2** | 候选清单裸 ID 中文化（R19 存量违规） | **P0** | T296 |
| 批次 1 | 3 | **18-A1 / 1.2** | 功能描述字段 + `0045` 迁移（V5 示例补两键） | **P0** | T297 |
| 批次 2 | 4 | **18-D2 / 2.1** | 来源列拆「模型判定 + 独立提示列」，去「不改判」 | P1 | T298 |
| 批次 2 | 5 | **18-A2 / 1.1** | 推导坏 JSON 单章重试/跳过，不整次回滚 | P1 | **T299a → T299b**（后端 → 前端中文映射） |
| 批次 2 | 6 | **18-C1 / 3.1** | 模块归属：模型主判断 + 代码兜底（validate_module_name 兜底；仅原文子串校验） | P1 | T301 |
| 批次 2 | 7 | **18-A3 / 1.3** | 跳转预期下沉：模型主判断 + 代码兜底（模板规则 10 主判、T300 兜底；候选树同模块全部候选功能） | P1 | T300（依赖 T299a） |
| 批次 3 | 8 | **18-B2 / 3.2** | Tab② 采纳后可见性/结果回执 | P1 | T302 |
| 批次 3 | 9 | **18-B4 / 2.4** | 进度条 X/Y 行粒度（分子=已固化命中行数） | P1 | T304 |
| 批次 3 末尾 / 3-4 之间 | 10 | **18-B3 / 2.3** | 字段级回写（B1=C 抽取 + 文本比较/confirm + 新 revision + 审计） | P1 | **T303a → T303c → T303b** |
| 批次 4（收尾） | 11 | 全部 | 真实模型复跑 + 全量回归 + 契约 + 迁移往返 + 文档回填 | — | T305 |

> **T303a/b/c 不阻塞 T295 ~ T302 / T304 小修；T299 拆 T299a（后端）/ T299b（前端中文映射+TS 类型，可并行）**；每个 Task 代码+测试 ≤5 文件（R30）。

### 0.2 既有 18 期项处置

既有 18 期项（17-1 ~ 17-7、累加视图改判补字段、真实模型缺口 2、17-10 存量可读性其余 5 组、存量/flaky 红 7 条）**不进入第一阶段**，第二阶段按拍板排入；其中 17-10 #1（裸 ID）由 18-D1/T296 落地，真实模型缺口 1（`function_desc`/`api_info` 未填）由 18-A1/T297 落地。真实模型缺口 2（接口章模块规则/中文接口型功能）与 C 组同域，放第二阶段。

---

## 1. 背景与问题（根因证据）

| 条 | 根因（回库/回源码核对） | 组/Task |
|---|---|---|
| **1.2** | 17 期已加 `function_desc`/`api_info` 列并贯通读写，但推导模板 V4（`prompt_templates id=3 version_no=4`）JSON 示例未列两键 → 项目 5 `derive 457` 72 候选 `function_desc=0`、`api_info=8`；基线三层 `function_desc` 全 NULL；详情空行隐藏 + 奇数补 span 导致补充说明行漂移 | A / T297 |
| **1.1** | `derive.py:960` `parse_modules` 严格解析、`:897/2710-2742` 无单章重试 → 任一章坏 JSON 整次回滚；项目 5 `derive 456 failed/LLM_OUTPUT_INVALID/0 候选`，同模板同模型 `457 succeeded/72 候选` | A / T299a / T299b |
| **1.3** | 17-13 只加规则 10 + 跨章标题、无落点兜底；候选 1498 模块「登录」`expected_results` 含跳转+找回密码 → 基线模块 22434；登录功能 22774/22775 仍只有「登录成功，进入系统。」；**模型主判断 + 代码兜底（模板规则 10 主判，T300 仅兜底）** | A / T300 |
| **3.3** | `MatchAnalysisPanel.tsx:778-812` 只在挂载拉 `fetchMatchBatches`，`finishRun` 不刷新 `batches`；`Select disabled={batches.length===0}` → 首次 0 条后一直灰；库内 13393/13394 都在（13393：27 结果/7 标签/15 草稿）→ 状态刷新 bug，非单批次禁用/非数据丢失 | B / T295 |
| **3.2** | Tab② 只拉 `new-drafts?status=pending`；全选采纳成功后 15 条全 `adopted` → 空表（行未删、已入基线）；无已采纳视图/回执 | B / T302 |
| **2.3** | 【应用变更】只写 `baseline_labels(changed/affected)` + submitted revision 18652，不更新基线内容；行级「已固化」只表示目标有 active 标签；B1 查证：`diff_excerpt` 无字段级 after、需求实体无结构化四字段 → **B1=C 新增 apply 时 1 次模型抽取** | B / T303a/c/b |
| **2.4** | 分子=active 标签数（去重目标：13393 12 行→7、13394 10 行→2），分母=主表行数（12/10）；15.6 T267 只钉了 N 与 applied-labels 一致；**D2=B 改行粒度对齐** | B / T304 |
| **3.1** | 17-15 T290a prompt 加「优先复用基线已有模块名」且 `validate_module_name` 优先级 1=已有模块名直接复用；13393 15 条新增草稿全挂基线已有模块（文件传输列表×13/登录/运行环境）；**模型主判断 + 代码兜底** | C / T301 |
| **2.2** | `MatchTraceDrawer.tsx:319` 直接渲染 `[type #id]`；15.6 T263（`870274f`）存量，17-10 已登记未修；**非 17 期回归但 R19 违规**；候选清单保留不删 | D / T296 |
| **2.1** | 15.5 hotfix 起「来源」列承载护栏码；17-16 T292a 改名「建议人工确认」仍占模型判定位置；tooltip「（不改判）」为 15.5 旧措辞（`ae7ac98`） | D / T298 |

---

## 2. 范围与非目标

### 2.1 第一阶段范围
- 上述 10 条问题闭环：T295 ~ T305（含 T303a/T303c/T303b）。
- 唯一迁移 `0045`；T303a 零迁移；T303c 契约变更；第二阶段前置 P2-1 ~ P2-3 仅登记（**已转 19 期承接**）。

### 2.2 非目标 / 不做
- 不做 18 期前补丁；不改 17 期既有实现（除 T301 必须改的 `validate_module_name` 与既有测试断言、T304 既有进度断言、T298/T296 呈现断言）。
- 不做 D1-A（不回写只澄清）与 D1-C（草稿确认生效）；不做字段级回写之外的 `description`/`ui_elements` 回写。
- 不做第二阶段 P2-1 ~ P2-3；**不宣称「换文档能用」**（§11）。
- 不自动改判/自动同意基线审核；不做存量回填；不新建第二套写标签/实体写路径。

---

## 3. 决策与口径（全部已拍板）

### 3.1 D1=B · B3 固化语义四口径

| # | 口径 | 定稿 |
|---|---|---|
| **B-1** | 回写字段 + 内容来源 | 仅 `constraints` / `expected_results` / `function_desc` / `api_info`（功能命中写功能、功能点命中写功能点），只写变更涉及字段、不整条覆盖；`description`/`ui_elements` 不在范围；**来源 B1=C**：apply 时 ≤1 次模型抽取（0 变更 0 次、不重试、不按行循环、失败/非法整批不写），输入=entity_name + raw_context + diff_excerpt added/removed + 目标当前四字段，输出仅四字段 JSON |
| **B-2** | 文本比较 / 覆盖与追加 | 不做 LLM 语义等价；归一化（`\r\n→\n`、逐行 trim、去空行、行内连续空白折叠）后：相同或新值行已全部包含在已有值中→去重；不同→409/needs_confirm（不静默覆盖/追加）；`confirm=true` 后 `function_desc` 覆盖、其余三字段换行追加为主（逐行去重）；空字段直接写 |
| **B-3** | 冲突交互流程 | 首次 `POST /analyses/{analysis_id}/match-results/apply`（`ImpactReviewIn.confirm=false`）发现文本不同/需确认→**整批不写**（不写标签/回写/revision），返回 409 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED`（detail 带字段/已有值/待写值）；前端二次确认后带 `confirm=true`（可带 `confirm_fields`）重提；确认仅对本次清单有效 |
| **B-4** | revision / 事务 / 审计 | 端点走 `match-results/apply` + `ImpactReviewIn/Out`（不碰旧 `/analyses/{id}/apply` 与 `ApplyResultOut`）；回写生成**新 `baseline_revisions`（status=submitted，force_new，不复用/不覆盖 18652）**；**新 revision 的 `structure_json` 留空（与 `resolve_revision` submitted 占位一致），approve 时用回写后的基线内容冻结**；回写+标签+新 revision 同事务；**两个审计并存**：抽 `update_function` 非 commit helper（自动写 `baseline.function.update`）+ 另加 `incremental.match.writeback`（before/after + revision_id + model_call_count）；function 内容变化 `version_no += 1`（功能点无 version_no 列）；`category` 不动；不自动批准；权限沿用成员可写/访客 403 |

### 3.2 B1=C 查证依据与样例（项目 5 · 13393）
- `diff_excerpt` 键：`hunks`/`segments`/`degraded`/`degraded_reason`/`old_line_count`/`new_line_count`/`added_count`/`removed_count`/`diff_source`/`unavailable_reason`/`summary`；`hunks[].lines` 是整章原文行，**无字段级 after**。
- `incremental_match_results` 无四字段结构化列；`context_text` 仅 `raw_context`/`context_lines`/`ai_description`（changed 行 `ai_status=skipped`）→ B 不可行；基线 `baseline_functions` / `baseline_feature_points` 有四字段列可写。
- 样例：`836 登录失败 → function 22775`：raw_context「同一账号连续失败5次锁定15分钟…」→ `constraints`；`835 传输层 → feature_point 6644`：raw_context「全站启用HTTPS并强制跳转…」→ `constraints`。

### 3.3 D2=B · 进度条口径（M4）
- **行粒度对齐，不用标签去重数**；复用 `matchMeta.reviewedTargetKey(target_type,target_id)`。
- 分子 = `rows` 中目标命中 active 标签集合的行数（共享目标的 affected 行也计入）；**分母 = `snapshot.total`（changed+affected 总数，主表同源稳定定义，不用 `rows.length`——rows 为分页结果）**。
- 13393 全选应用 → **12/12=100%**；13394 → **10/10=100%**；撤销一条后同步回落；累加视图不显示该条；无契约变更。

### 3.4 其他已拍板口径
- **B3（T301）= 模型主判断 + 代码兜底**：模型判断归属是主；`validate_module_name` 是代码兜底——不再因「已有模块名」自动放行；**复用仅凭原文出现（子串匹配 `name in document_text`，沿用现口径，不改词边界）**；**不沿用 17 期 `DOMAIN_ALIAS`、不新建第二套枚举/白名单**；否则丢弃；原文有「文件分享」用原词，不在原文（如「文件共享」）丢弃。Prompt **保留「基线已有模块名」清单段**、只改标题与措辞（如 `## 基线已有模块名（仅供参考，不强制复用）`，不再出现「优先复用」），不整段删；改既有 `test_ac_494_validate_module_name_reuse_existing_or_in_document`、`test_ac_494_prompt_contains_baseline_module_names_and_wording`、`test_ac_494_complete_details_passes_module_names_and_calls_once`。
- **B4（T300）= 模型主判断 + 代码兜底**：模型按模板规则 10（V4 已写「跳转写 `expected_results`」）主判；T300 仅在模型未遵守时兜底。按 `；`/`;`/换行拆句；跳转句=含「跳转」或「进入/打开…界面/页面」；**落点选 ② `derive.py` 后处理：下沉到候选树同模块的「全部候选功能」**（不是已入库基线 active 功能；不引用已入库基线功能 id）的 `expected_results`（换行追加、去重）；非跳转句留模块级；模块级 expected_results **保留不清空**（拆分后仅剩跳转句则原样保留）；无关模块负例逐字不变。
- **M1/M2**：T303a 抽非 commit 内部 helper（`update_function` 的非 commit 版本）；`force_new` 新 revision；**新 revision 的 `structure_json` 留空**（与 `resolve_revision` 的 submitted 占位一致），**approve 时用回写后的基线内容冻结**；**两个审计并存**：helper 自动写 `baseline.function.update`，另加 `incremental.match.writeback`（before/after + revision_id + model_call_count）。
- **M3（T299a + T299b）**：只重试 `parse_modules` 的 JSON/根结构错误（`LLMOutputInvalid`）；不重试 provider 超时/鉴权/限流；重试 1 次；`skipped_chapters` 记 `{chapter_id, reason:'llm_output_invalid'}`；stats 加 `failed_chapters`/`partial_failure`（`baselines/schemas.py` + 前端 `BaselineDeriveStats`）并在进度/前端展示部分失败；**`aiProgress.ts` 的 `SKIP_REASON_LABEL` 补 `llm_output_invalid: '模型输出非法'`（R19，不露原码）**；总调用=章数+重试章数，不算 R24/R28 违反。
- **M4（T304）**：分母改为 **`snapshot.total`**（changed+affected 总数，主表同源稳定定义；`rows` 是分页结果，不能用 `rows.length`）；分子=命中 active 标签集合的行数（共享目标 affected 行也计入）；撤销同步回落。
- **M5**：T303a（后端回写+抽取+冲突/审计）→ T303c（契约+e2e）→ T303b（前端提示）；各 ≤5 文件；排 T305 前、不阻塞 T295~T302/T304。
- **M6**：T295 防轮询竞态、切批次重置勾选/已评审/选中行、B1→B2→B1、刷新持久化；**T296 兜底只加在候选清单 Tag（`MatchTraceDrawer.tsx` 本地）：词典未收录类型固定「其他 · 未知实体」，不改全局 `matchMeta.matchedTargetLabel`（它仍为 `?? targetType`，其余 5 处调用不受影响）**；展开折叠区验证；T298 提示列 1024 视口不压列/表头 + tooltip 全文扫无「不改判」与原码。

### 3.5 模型 vs 代码分工定位（方案稿 §0.1 · 验证约定 §8）

**总原则**：**模型负责语义判断与内容生成，代码负责边界/事务/可复现兜底；代码规则只做兜底，不扩为主逻辑。**

- **模型主判断**：语义判断与内容生成——字段填充（功能描述/接口信息/约束条件/预期结果/界面元素）、归属判断（接口归哪个功能/跳转归哪个功能/模块归属）、用词（文档原词）、归并（同域/同概念）。
- **代码负责**：
  - ① 把模型给出的数据显示到界面（渲染/格式化/可读化/分页/列宽/不露内部码）；
  - ② 人工操作（改判/撤销/采纳/编辑/确认/二次确认/批量/状态流转）；
  - ③ 边界校验与兜底（原文校验/不误合校验/字段白名单/长度截断/归一化比较/冲突检测）；
  - ④ 事务与可追溯（留痕/审计/版本快照/幂等/回滚/重试容错）。
- **代码不做语义主判**：不写映射表/白名单/正则替代模型语义判断——只做兜底，标注兜底定位、定期评估缩窄。
- **换文档可复用性优先**：代码规则若是「某文档专属枚举」→ 临时兜底不是终态，终态是模型主判 + 代码通用校验。
- 18 期落地：T300=**模型主判断 + 代码兜底**（模板规则 10 主判、T300 兜底）；T301=**模型主判断 + 代码兜底**（validate_module_name 校验兜底）；T303a=模型抽取+代码校验；T299a=模型输出稳定性+代码重试容错；T299b=前端中文映射/类型（R19）。
- **17 期映射表已注释兜底定位，19 期评估缩窄**（原「18 期第二阶段」，不扩为主逻辑）。
- **全局规则引用**：本节是 [specs/验证约定.md §8「模型 vs 代码职责分工（全局规则 · 2026-12-26 固化）」](file:///d:/aitest_copilot/specs/验证约定.md#L1567-L1582) 的 18 期落地；该规则**全期、全模块、全界面生效**。

---

## 4. 数据模型

| 项 | 设计 |
|---|---|
| **`0045`（唯一迁移）** | `down_revision="0044"`；**零 DDL**，只更新推导模板正文 V4→V5：输出 JSON 示例补 `function_desc`、`api_info` 两键；V4 规则 1~13 原句逐字保留；降级逐字还原 V4；按模板名（非硬编码 id）更新；不改 `0044`（R22） |
| **T303a** | **零迁移、零新列/新表**：回写目标四字段复用既有列；抽取结果仅本次 apply 内存使用并写入 `incremental.match.writeback` 审计 JSON（不缓存）；`baseline_revisions` 新 submitted 行复用既有表，**新 revision 的 `structure_json` 留空（与 `resolve_revision` submitted 占位一致），approve 时用回写后的基线内容冻结**；两个审计并存：`baseline.function.update`（helper 自动写）+ `incremental.match.writeback` |
| **存量** | 不回填存量 `function_desc`/描述；不物理删除任何对象/标签/结果行 |

---

## 5. 接口与契约

| 端点/模块 | 改动 | 备注 |
|---|---|---|
| `POST /analyses/{analysis_id}/match-results/apply`（T303a 内部 + T303c 契约） | 请求：`ImpactReviewIn` 增可选字段 `confirm?: bool`（默认 `false`）、`confirm_fields?: string[]`（原请求体保留 `items[]`）；响应：`ImpactReviewOut` 追加 4 个**顶层扁平字段**：`writeback_written_fields: list[str]`、`writeback_conflicts: list[dict]`、`writeback_needs_confirm: list[dict]`、`writeback_model_call_count: int`（保留既有 `reviewed_count`/`skipped_missing`；冲突/待确认对象形如 `{field, existing, incoming, reason}`）；新增 409 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED`（detail 带字段/已有值/待写值）；首次 `confirm=false` 有冲突整批不写。**不碰旧链路 `POST /analyses/{id}/apply` 与 `ApplyResultOut`** | **必改项**；端点总数仍 21；**契约 PAIRS 37→38**：新增 1 对 `ImpactReviewOut ↔ ImpactReviewResult` 的 4 个 `writeback_*` 字段（既有对同步补字段），`EXPECTED_PAIRS = 37 → 38` + 变异（R25）；错误码按既有 errors 约定登记；前端 `web/src/api/index.ts` 的 `ImpactReviewResult` 同步 4 字段（T303c），`web/src/api/client.ts` 的 `CODE_TEXT` 加 2 个 409 中文（T303b） |
| `GET /new-drafts?status=`（T302） | 复用既有 `status` 参数；后端零改 | 前端可查 pending/adopted 等 |
| 推导引擎（T299a/T299b/T300） | 内部行为；仅 `DeriveStats` 加 `failed_chapters`/`partial_failure`（`baselines/schemas.py` + 前端 `BaselineDeriveStats`，不在契约 PAIRS 内）；不改端点 | T299a 部分失败 stats；T299b 前端中文映射/TS 类型（R19）；T300 候选树纯后处理 |
| 语义补全（T301） | 内部 Prompt + `validate_module_name`；不改端点/契约键（R33）；每批仍 1 次调用（R24）；**仅原文出现（子串 `name in document_text`），不沿用 `DOMAIN_ALIAS`、不新建第二套枚举/白名单** | 需改既有测试 |
| 进度条（T304） | 纯前端复用 `reviewedTargetKey`；后端 `applied-labels` 不变；分母 `snapshot.total` | 无契约变更 |

---

## 6. 前端行为

| Task | 行为 |
|---|---|
| T295 | 批次下拉从 disabled 变可选；分析完成刷新 `batches`；切 B1 主表恢复 12 行 + Tab② 15 草稿；B1→B2→B1 + 刷新持久化；切批次重置勾选/已评审/选中行；防轮询竞态 |
| T296 | ③段候选清单中文标签（如「功能点 · 账号登录」），去英文枚举与 `#id`；**未知类型兜底只在候选清单 Tag 本地做：「其他 · 未知实体」；不改全局 `matchMeta.matchedTargetLabel`（它仍 `?? targetType`，其余 5 处调用不受影响）**；区块/数量/高亮保留；testid 零改名 |
| T298 | 来源列=模型判定/已人工改判；新增独立提示列（建议人工确认/置信度偏低/已人工改判）；删除「（不改判）」；1024 视口不压列/表头 |
| T299b | 进度日志中文映射：`SKIP_REASON_LABEL` 补 `llm_output_invalid: '模型输出非法'`（`aiProgress.ts`）；`BaselineDeriveStats`（`api/index.ts`）同步 `failed_chapters`/`partial_failure`；不露原码（R19） |
| T302 | Tab② 采纳成功不立即空表：顶部回执 Alert（已采纳 N/失败 M）+ 保留已采纳行（置灰/标签）或筛选；复用 `status` |
| T304 | `本轮已评审 X 条 / 共 Y 条` + `Progress` percent：X=命中 active 标签行数、**Y=`snapshot.total`（不是 `rows.length`，rows 为分页结果）**；撤销同步回落 |
| T303b | 成功提示已回写字段；409/needs_confirm 展示字段/已有值/待写值并二次确认，带 `confirm=true`（可带 `confirm_fields`）重提；`web/src/api/client.ts` 的 `CODE_TEXT` 加 `MATCH_WRITEBACK_CONFLICT`/`MATCH_WRITEBACK_CONFIRM_REQUIRED` 中文；基线详情可见回写内容；不自动批准 revision |

---

## 7. 验收标准（AC-506 ~ AC-519）

| AC | Task | 验收标准 |
|---|---|---|
| **AC-506** | T295 | 新建项目 0 批次 → 分析 1 成功 → 下拉启用；分析 2 后 B1/B2 可选；切 B1 主表恢复 12 行 + Tab② 15 草稿；B1→B2→B1 往返 + 刷新持久化；防轮询竞态；切批次重置勾选/已评审/选中行 |
| **AC-507** | T296 | 展开③段候选清单：中文类型+名称，无 `feature_point`/`function` 英文枚举、无 `#\d+`；复用 `matchMeta` 词典；**未知类型兜底只在候选清单 Tag 本地显示「其他 · 未知实体」；不改全局 `matchedTargetLabel`**；候选区块/数量/高亮保留；既有 testid 零改名 |
| **AC-508** | T297 | `0045` 零 DDL、只改模板正文；V5 含 `function_desc`/`api_info`；V4 规则 1~13 逐字保留；新库 up/down(0044)/up 往返；`0044` 零改动 |
| **AC-509** | T297 | 模型按 V5 输出两键 → 候选落库/采纳到基线三层往返逐字一致；详情接口返回；「功能描述」有值可见（空值隐藏）；「补充说明」顺序稳定 |
| **AC-510** | T298 | hint 行=来源「模型判定」+ 提示「建议人工确认」；低置信=提示「置信度偏低」；改判后=「已人工改判」；Tooltip 无「（不改判）」/原码；`guard_note` 留库；testid 零改名/新增提示 testid；1024 视口不压列/表头；tooltip 全文扫描通过 |
| **AC-511** | T299a | 单章坏 JSON → 单章重试；成功则候选落库；总调用=章数+重试章数；provider 超时/鉴权/限流不重试 |
| **AC-512** | T299a + T299b | 单章连续坏 → `skipped_chapters` 记 `{chapter_id, reason:'llm_output_invalid'}` 并继续；stats 含 `failed_chapters` + `partial_failure=true`（`DeriveStats` / `BaselineDeriveStats` 同步）；整轮不失败、已产出候选落库；**前端把 `llm_output_invalid` 映射中文「模型输出非法」并展示部分失败（R19，不露原码）**；仅全无产出/provider 故障失败；日志不含原响应 |
| **AC-513** | T300 | 模型主判断 + 代码兜底（模板规则 10 主判、T300 兜底）；**落点选 ② `derive.py` 后处理，作用于候选树同模块的「全部候选功能」**（不引用已入库基线功能 id）；候选树模块「登录」expected_results 按 `；`/`;`/换行拆句；跳转句下沉到本模块**全部候选功能**的 expected_results（换行追加去重）；非跳转句留模块级；模块级保留不清空；无关模块负例；无独立跳转功能 |
| **AC-514** | T301 | 模型主判断 + 代码兜底（validate_module_name 兜底）；分享类新实体不挂「文件传输列表」；**复用仅凭原文出现（子串匹配 `name in document_text`，不改词边界）；不沿用 17 期 `DOMAIN_ALIAS`、不新建第二套枚举/白名单**；原文有「文件分享」可用原词、不在原文（文件共享）丢弃；既有 `test_ac_494_validate_module_name_reuse_existing_or_in_document` / `test_ac_494_prompt_contains_baseline_module_names_and_wording` / `test_ac_494_complete_details_passes_module_names_and_calls_once` 更新；1 次/批；契约键相等（R24/R33） |
| **AC-515** | T302 | 全选采纳 15 条 → 成功回执 + 表格保留已采纳可见（不空表）；刷新仍可见；后端零改；e2e + 截图 |
| **AC-516** | T303a + T303c + T303b | 四口径 + B1/M1/M2：端点=`POST /analyses/{analysis_id}/match-results/apply` + `ImpactReviewIn`/`ImpactReviewOut`（旧 `/analyses/{id}/apply` 与 `ApplyResultOut` 零改动）；请求 `ImpactReviewIn` 增 `confirm`/`confirm_fields`；响应 `ImpactReviewOut` 顶层扁平字段 `writeback_written_fields`/`writeback_conflicts`/`writeback_needs_confirm`/`writeback_model_call_count`（既有 `reviewed_count`/`skipped_missing` 保留）；**PAIRS 37→38** + 锚点变异；四字段白名单/只写变更字段；抽取调用 ≤1 次/apply（0 变更 0 次、不重试、失败整批不写）；归一化相同去重、不同→409/needs_confirm；首次 confirm=false 整批不写；confirm=true 后 `function_desc` 覆盖、其余三字段换行追加；新 revision（submitted，force_new，不复用 18652，**`structure_json` 留空，approve 时用回写后的基线内容冻结**）同事务；**两个审计并存**：`baseline.function.update`（`update_function` 非 commit helper 自动写）+ `incremental.match.writeback`（before/after+revision_id+model_call_count）；**权限沿用成员可写（`ensure_match_member_writable`，访客 403），不收紧管理员**；`version_no += 1`（function）；`category` 不动；不自动批准；`web/src/api/client.ts` CODE_TEXT 加 2 个 409 中文；各 Task ≤5 文件 |
| **AC-517** | T304 | 复用 `reviewedTargetKey`；分子=命中 active 标签集合的行数（共享目标 affected 行也计入），**分母=`snapshot.total`（changed+affected 总数，不用 `rows.length`）**；13393→12/12=100%、13394→10/10=100%；撤销同步回落；多行同目标同时计入/回落；累加视图不显示；无契约变更；e2e + 截图 |
| **AC-518** | T305 | 真实模型（项目 5 / 新建 Matrix 项目）复跑推导+增量：1.2 功能描述有值、1.1 容错、1.3 跳转、3.1 不硬挂、3.3 批次可切 B1 恢复、3.2 采纳可见、2.3 回写生效、2.4 12/12、2.2/2.1 可读；**非 Matrix 文档泛化不纳入第一阶段通过条件（P2-2）** |
| **AC-519** | T305 | 全量后端 + 全量 e2e + `npm run build`/`npm run lint`（0 errors、warnings 不新增）+ 契约（T303c 必改锚点+变异）+ `0045` 新库往返 PASS；红线自检通过；文档回填完成、清单外新红 0 |

### 7.2 既有测试偏差登记（改断言不删用例）
- 后端：`tests/incremental/test_match_semantic.py` 的 `test_ac_494_validate_module_name_reuse_existing_or_in_document`（原「已有模块名即使不在原文也复用」→ 新口径仅原文出现子串匹配；不新建白名单/枚举）与 **Prompt 两个用例** `test_ac_494_prompt_contains_baseline_module_names_and_wording`、`test_ac_494_complete_details_passes_module_names_and_calls_once`（标题/措辞不再含「优先复用」，保留清单段）；**`test_ac_494_near_synonym_table_is_limited_enum` 如仍保留词表提示则不改**。
- e2e：`test_match_override_ui.py`（T298 提示列/文案）、`test_match_analysis_ui.py`（T304 进度口径；分母 `snapshot.total`）、`test_readability_audit_ui.py`（T296 展开断言；只测候选清单 Tag，不改全局 `matchedTargetLabel`）、草稿 e2e（T302 不再空表）。

---

## 8. 非功能要求

| 维度 | 要求 |
|---|---|
| 权限 | 不新增权限模型；沿用既有项目成员/访客口径；**apply 沿用「成员可写、访客 403」（`ensure_match_member_writable`），不收紧到管理员** |
| 隐私/日志 | T299a 重试日志、T303a 抽取日志不记原始响应正文；审计只存字段 before/after 摘要；T301 不把原文写日志；T299b 前端不露 `llm_output_invalid` 原码（映射中文） |
| 降级 | T299a 单章重试仍失败→跳过并标部分失败；T303a 抽取失败/非法→整批不写并报错；回写与快照同事务，失败整体回滚；T303b 提示失败不影响已成功回写 |
| 幂等 | 归一化相同去重；`confirm=true` 仅对本次 409 清单有效；同目标重复应用沿用既有 409/幂等口径；T299a 重试不重复写候选 |
| 性能/调用 | T301 仍 1 次/批（R24）；T299a 总调用=章数+重试章数；T303a 抽取 ≤1 次/apply、不计入 R24/R28（R42）；T300 纯内存兜底、零模型调用 |
| 兼容 | `0045` 可降级逐字还原 V4；不修改历史迁移；既有 testid 零改名（R29）；T303c 契约字段保留既有 `reviewed_count`/`skipped_missing`，端点 21 不变，**PAIRS 37→38**；旧链路 `POST /analyses/{id}/apply` 与 `ApplyResultOut` 零改动 |
| 可用性 | T295/T296/T298/T302/T304 e2e + 截图；T298 1024 视口断言；T296 展开验证（兜底仅候选清单 Tag）；T295 切批次重置与竞态保护 |

---

## 9. 依赖与影响

- 依赖：**T299 拆 T299a（后端）→ T299b（前端中文映射/类型，可并行）**；**T300 依赖 T299a**（同改 `derive.py`，串行）；T303c 依赖 T303a；T303b 依赖 T303c；T305 依赖 T295~T304 + T299a/b + T303a/c/b。
- 不改 `0044`；T303a 零迁移；契约仅 T303c 必改（R25；端点 `match-results/apply`，PAIRS 37→38）；既有测试偏差见 §7.2。
- 第二阶段前置 P2-1~P2-3 登记在 §11，不进入第一阶段；**2026-12-30 拍板：转 19 期承接**（ID 保留作溯源）。

---

## 10. 风险与规避（摘要）

- **B1=C 抽取失败/成本**：≤1 次/apply、不重试、失败整批不写；R42 豁免登记；单测 0/1/失败。
- **B1 映射错字段**：四字段白名单 + 非空校验 + 文本比较 + confirm；13393 样例单测。
- **B2 冲突/确认**：归一化文本比较（不做语义等价）；首次整批不写；confirm 重提；e2e 二次确认。
- **M1/M2 事务/revision**：非 commit helper（`update_function` 非 commit 版本，自动写 `baseline.function.update`）；`force_new` 新 submitted revision（**`structure_json` 留空，approve 时用回写后的基线内容冻结**）；另加审计 `incremental.match.writeback`（两个审计并存）；同事务；**权限成员可写/访客 403**。
- **T303 文件数**：T303a ≤5；契约+e2e 拆 T303c、前端拆 T303b；不阻塞前面小修。
- **T300 定位/误改**：模型主判断 + 代码兜底；模板规则 10 主判、T300 兜底；落点 `derive.py` 后处理、目标为**同模块全部候选功能**（不引用已入库基线 id）；按 `；`/`;`/换行拆句；仅跳转句下沉；模块级保留不清空；负例。
- **T301 定位/既有测试**：模型主判断 + 代码兜底；**仅原文出现子串校验**；不沿用 `DOMAIN_ALIAS`、不新建白名单/枚举；Prompt 保留清单段改标题措辞；更新 3 个 `test_ac_494*` 用例；负例（文件传输列表/文件共享丢弃）。
- **T299a/T299b 异常边界**：仅 JSON/根结构错误重试 1 次；部分失败展示；`aiProgress.ts` 中文映射防 R19 裸码；T299a 4 文件 + T299b 2 文件（均 ≤5）。
- **T295 竞态/状态**：单次完成刷新一次/在途保护；切批次重置；B1→B2→B1 + 刷新持久化。
- **T304 口径**：行粒度对齐；复用 `reviewedTargetKey`；分母 `snapshot.total`（不用 `rows.length`）；多行同目标预期；改既有断言。
- **契约 PAIRS**：37→38（新增 1 对 `writeback_*` 顶层字段）；变异删任一字段必红；旧链路 `ApplyResultOut` 零改动。

---

## 11. 第二阶段前置（通用性 / 换文档；2026-12-30 拍板：**转 19 期承接**）

> **边界声明**：18 期第一阶段修完 10 条断点后，**「换文档能用」仍未达成**；需第二阶段三项完成后才可宣称可复用。根因是跨章上下文只给标题不给功能列表 + 模型规则 10 遵守不稳定。

| # | 前置项 | 内容/验收 |
|---|---|---|
| **P2-1** | 跨章上下文给「完整功能列表（模块→功能→功能点）」vs 两次调用大模型全局归并（**19 期方案稿对比两方案**） | **方案 A（既有）**：现在跨章上下文只给「相邻章标题 + 已产出模块名清单」；第二阶段改为把**已产出的完整功能列表（模块→功能→功能点）**提供给模型（不只标题），让模型能判断跳转/归属/用词；仍不改调用次数（N 章 = N 次，R28），只改 prompt 内容；需评估 prompt 预算/截断策略。验收：上下文含模块→功能→功能点；真实模型复跑验证跳转/归属泛化；不新增调用次数（R28）。**方案 B（2026-12-30 用户提出）**：两次调用大模型——第一次分章节分析（N 次），第二次把第一次结果再交模型做全局归并 / 去重 / 模块层级重整（+1 次调用）；**增加 1 次调用需 R28 豁免**（参照 R42 登记豁免与调用数审计）+ **可复现处理**（temperature=0 / 固定 seed / 记录模型参数与输入摘要；provider 不支持时验收显式记录）；评估阶段 2 token 预算 / 截断与失败降级。**两方案由19 期方案稿对比后拍板，未拍板前不改调用次数与 R28** |
| **P2-2** | T305 真实模型复跑另测一份非 Matrix 文档（订单/支付域） | 真实模型复跑时（对齐 T305 复跑节点）**另测一份非 Matrix 文档（订单/支付域）**，验证模型主判（跳转归属、模块归属、字段抽取）是否泛化，不只看 Matrix 项目 5；第一阶段 T305 只以 Matrix 项目 5/新建 Matrix 为验收范围，非 Matrix 泛化验收归 19 期（原第二阶段）。验收：产出非 Matrix 文档真实模型记录 + 人工判定表；模型主判路径命中/兜底触发次数记录；不通过则不得宣称可复用 |
| **P2-3** | 枚举退化（模型判准后映射表/白名单/正则缩窄为兜底） | 模型在非 Matrix 文档判准后，将现有枚举/规则**缩窄为兜底**：17 期同域映射表（8 条有限枚举）、T300 跳转句正则、T303a 四字段白名单/抽取校验等；**不扩为主逻辑**（遵守 §3.5 分工定位）；17 期映射表已注释兜底定位，19 期评估缩窄。**T301 无白名单/枚举可缩窄（仅原文出现子串校验）**。验收：记录每项规则在真实模型下的命中/兜底比例；确认缩窄后仍保留兜底护栏与单测；无模型主判退化 |

> **排期归属**：P2-1 / P2-2 / P2-3 均登记 **18 期第二阶段前置**（不进入第一阶段 T295 ~ T305 的通过条件）；**2026-12-30 拍板转 19 期承接**（`P2-1 ~ P2-3` 保留原 ID 作溯源）；P2-2 可复用 T305 的真实模型复跑节点执行，但非 Matrix 泛化验收不阻塞第一阶段收官。
>
> **2026-12-30 追加登记**：项目 6/7 测试暴露 8 条 → **转 19 期承接**，编号 `19-E1 ~ 19-E8`（原 `18-E1 ~ 18-E8`，仅期号变更；P0 = 19-E6 回写覆盖；P1 = E1/E2/E3/E5/E7；P2 = E4/E8），证据与评估见 `PROGRESS.md`「19 期 · 候选清单（原 18 期第二阶段）」及本目录 `收官总结.md §8`。**只登记、只评估、不改代码**；19-E2 并入既有「真实模型缺口 2」，19-E3 归入 P2-1 两方案对比。

---

## 12. 红线（沿用 17 期 + 新增 R35 ~ R44）

| # | 红线 | 怎么验 |
|---|---|---|
| **R19** | 全界面可读性：内部枚举/机器码/裸 ID 禁止上界面；原码仅留库；Tooltip 只中文；UI 任务 e2e 断言无机器码 | e2e + 截图（AC-507/510） |
| **R20** | 零物理删除：存量对象/结果行/标签不删；存量 `description`/三字段不回填 | `git diff` 扫 delete；行数断言 |
| **R22** | 历史迁移零改动（`0044` 等） | `git diff` 迁移范围为空 |
| **R24** | 语义补全调用次数不变（每批 1 次；T303a 抽取见 R42 不计入） | 调用数断言（AC-514） |
| **R25** | 契约锚点同步（必改）：T303c 同步 `POST /analyses/{analysis_id}/match-results/apply` 请求（`ImpactReviewIn` 的 `confirm`/`confirm_fields`）/响应（`ImpactReviewOut` 四个顶层扁平字段）/409 锚点 + 变异；端点 21 不变；**PAIRS 37→38**（新增 1 对 `writeback_*` 字段比对）；不改旧链路 `ApplyResultOut` | 契约脚本 + 变异 |
| **R28** | 推导调用次数不变（N 章=N 次；T299a 重试见 R36 豁免） | `llm_run_logs` 断言（AC-511） |
| **R29** | 既有 testid 零改名；改断言不删用例 | `git diff -U0 web/src/pages` + e2e grep |
| **R30** | 单任务代码+测试 ≤5 文件（文档回填不计）；T299a/T299b/T303a/T303c/T303b 各 ≤5 | 逐提交 `git diff --stat` |
| **R33** | 契约键两处完全相等（T301） | 单测（AC-514） |
| **R35** | `0045` 单一职责：零 DDL、只改模板正文、不改 `0044`；V4 规则 1~13 逐字保留、降级逐字还原 V4 | 迁移单测 + `0044` 零 diff（AC-508） |
| **R36** | T299a/T299b 重试口径：只重试 `parse_modules` JSON/根结构错误（`LLMOutputInvalid`）；不重试超时/鉴权/限流；重试 1 次；总调用=章数+重试章数；`skipped_chapters` 记 `reason='llm_output_invalid'` + stats `failed_chapters`/`partial_failure`（`baselines/schemas.py` + `BaselineDeriveStats`）；`aiProgress.ts` 的 `SKIP_REASON_LABEL` 补 `llm_output_invalid: '模型输出非法'`，不露原码（R19）；日志不记原响应 | 单测（AC-511/512）+ 前端中文映射断言 |
| **R37** | T301 双校验（模型主判断+代码兜底）：`validate_module_name` 不再因已有模块名自动放行；**复用仅凭原文出现（子串匹配 `name in document_text`，不改词边界）**；**不沿用 17 期 `DOMAIN_ALIAS`、不新建第二套枚举/白名单**；否则丢弃；原文校验仍生效；Prompt **保留「基线已有模块名」清单段、只改标题与措辞（不再「优先复用」）**；既有 `test_ac_494_validate_module_name_reuse_existing_or_in_document` / `test_ac_494_prompt_contains_baseline_module_names_and_wording` / `test_ac_494_complete_details_passes_module_names_and_calls_once` 同步更新 | 负例/对例单测 + 偏差登记 + T305 复跑（AC-514） |
| **R38** | T295 切批次恢复真实数据：B1 主表 12 行 + Tab② 15 草稿可见；防轮询竞态；重置勾选/已评审/选中行；B1→B2→B1 + 刷新持久化 | e2e（AC-506） |
| **R39** | T296 候选清单保留不删；**未知类型兜底只加在候选清单 Tag（`MatchTraceDrawer.tsx` 本地）：「其他 · 未知实体」；不改全局 `matchMeta.matchedTargetLabel`**；复用 `matchMeta` 类型词典；无英文枚举与 `#id`；展开折叠区验证 | e2e + 截图（AC-507） |
| **R40** | T303 按 D1=B（B1=C），端点=`POST /analyses/{analysis_id}/match-results/apply` + `ImpactReviewIn/Out`：四字段只写变更字段；归一化相同去重、不同=409/needs_confirm；首次整批不写；confirm=true 后 `function_desc` 覆盖、其余三字段换行追加；新 revision（submitted，force_new，不复用 18652，**`structure_json` 留空，approve 时用回写后的基线内容冻结**）同事务；**两个审计并存**：`baseline.function.update`（`update_function` 非 commit helper 自动写）+ `incremental.match.writeback`（before/after+revision_id+model_call_count）；**权限成员可写/访客 403（`ensure_match_member_writable`）**；function `version_no += 1`；`category` 不动；不自动批准；T303a/c/b 各 ≤5；排批次 3 末尾/3-4 之间不阻塞前面小修 | 单测四口径 + 事务/审计/幂等/version_no + 契约变异 + 文件数（AC-516） |
| **R41** | T304 按 D2=B（M4）：复用 `reviewedTargetKey`；分子=命中 active 标签集合行数（共享目标 affected 行也计入），**分母=`snapshot.total`（不用 `rows.length`）**；不用标签去重数；撤销同步回落；累加视图不显示；无契约变更 | 单测/e2e 12/12、10/10、多行同目标、撤销回落（AC-517） |
| **R42** | T303a B1=C 抽取调用口径（`match-results/apply`）：≤1 次模型调用/次提交（0 变更 0 次、不重试、不按行循环）；输出仅四字段白名单；失败/非法→整批不写并返回明确错误（不静默降级）；R24/R28 豁免（仅匹配/推导主链路不计入）；日志不记原响应；调用次数记 `llm_run_logs`（stage=`match_writeback_extract`）或审计 JSON `model_call_count` | 单测调用次数（0/1/失败）/非法输出不写/豁免登记 + 日志断言（AC-516） |
| **R43** | T300 按 B4（**模型主判断 + 代码兜底**）：模型按模板规则 10 主判（模板规则 10 已写「跳转写 `expected_results`」）；T300 只在模型未遵守时兜底；**落点 `derive.py` 后处理，目标为同模块全部候选功能**；按 `；`/`;`/换行拆句；跳转句=含「跳转」或「进入/打开…界面/页面」；下沉（换行追加去重）；非跳转句留模块级；模块级保留不清空；无关模块负例；不写成代码主逻辑 | 单测候选树同模块全部候选功能均追加、模块级保留、负例（AC-513） |
| **R44** | 模型 vs 代码分工定位（全局规则：`specs/验证约定.md §8`；方案稿 §0.1；本 spec §3.5）：模型负责语义判断与内容生成；代码负责界面呈现/人工操作/边界校验与兜底/事务与可追溯；代码规则只兜底不扩为主逻辑；T300/T301 验收体现模型主判路径；17 期映射表兜底注释保留、19 期评估缩窄（原 18 期第二阶段） | 引用验证约定 §8 + 本 spec §3.5 + 单测/注释断言 + 映射表注释保留 |

---

## 13. 文档与追溯

| 主题 | 位置 |
|---|---|
| 方案稿（已 Review） | `.trae/documents/18-project5-issues-closure.md` |
| 17 期收官/18 期候选登记 | `PROGRESS.md`（18 期候选清单）、`specs/17-baseline-semantics-and-match-review/收官总结.md` |
| 17 期映射表（兜底注释） | `specs/17-baseline-semantics-and-match-review/plan.md` §同域映射表 |
| 验证约定 | `specs/验证约定.md`（铁律，引用不复制）；**§8 模型 vs 代码职责分工（全局规则）**：`specs/验证约定.md#L1567-L1582` |
