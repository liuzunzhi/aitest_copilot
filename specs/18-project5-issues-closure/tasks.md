# 18 期 · 项目 5 暴露 10 条问题闭环（tasks）

> **状态**：**执行中**（2026-12-28 开工；**T295 ✅ / T296 ✅ / T297 ✅ / T298 ✅ / T299a ✅ / T299b ✅ / T301 ✅ / T300 ✅ / T302 ✅ / T304 ✅**，其余 `⬜ 待办`）；2026-12-28 按评审意见修订。
> **spec**：`specs/18-project5-issues-closure/spec.md`
> **plan**：`specs/18-project5-issues-closure/plan.md`
> **方案稿**：`.trae/documents/18-project5-issues-closure.md`
> **全局规则**：`specs/验证约定.md §8`（模型 vs 代码职责分工，全期生效）

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| **任务号区间** | **T295 ~ T305**（**T299 拆 T299a 后端 / T299b 前端；T303 拆 T303a / T303c / T303b**）；17 期收官 T294 |
| **AC 区间** | **AC-506 ~ AC-519**（14 条，连续无缺号；17 期收官 AC-505） |
| **迁移 head（开工前）** | `0044` |
| **迁移 head（目标）** | `0045`（唯一迁移：零 DDL、只改推导模板正文 V4→V5、降级逐字还原 V4；不改 `0044`） |
| **迁移不可动文件** | `0044` 及更早历史迁移零改动（R22）；`0045` 独立提交 |
| **契约基线** | 开工 **21 端点 / 37 对**；T303c 端点仍 21、**PAIRS 37→38**（新增 1 对 `ImpactReviewOut ↔ ImpactReviewResult` 的 4 个 `writeback_*` 顶层扁平字段）+ 变异（R25）；旧 `/analyses/{id}/apply` 与 `ApplyResultOut` 零改动 |
| **后端/e2e 基线** | **开工前实跑记录**（不沿用旧期数字；记录命令与结果，存量红不新增；执行期新增红必须归因） |
| **前端基线** | `npm run build` 0 报错；`npm run lint` 0 errors、warnings 不新增 |
| **既有测试偏差** | `tests/incremental/test_match_semantic.py`（`test_ac_494...`、Prompt 断言）；e2e `test_match_override_ui.py` / `test_match_analysis_ui.py` / `test_readability_audit_ui.py` / 草稿 e2e；**改断言不删用例、登记偏差** |
| **裁决状态** | D1=B / D2=B / B1=C / B2~B4 / M1~M6 / 模型 vs 代码分工（方案稿 §0.1 · **验证约定 §8 全局规则**）/ 第二阶段前置（方案稿 §16 / spec §11）已全部拍板；**2026-12-30 拍板：第二阶段前置与候选 8 条转 19 期承接** |
| **第一阶段边界** | 修完 10 条断点后**「换文档能用」仍未达成**；19 期承接的 P2-1 ~ P2-3 完成后才可宣称可复用 |

### 0.1 红线（每个 Task 都要守；完整定义见 spec §12）

- 沿用：R19（界面无机器码/裸 ID；T299b `llm_output_invalid` 映射中文）、R20（零物理删除/存量不回填）、R22（历史迁移零改动）、R24（语义补全 1 次/批）、R25（契约锚点+变异：**PAIRS 37→38**）、R28（推导 N 章=N 次，T299a 重试豁免）、R29（testid 零改名/改断言不删用例）、R30（单任务代码+测试 ≤5 文件；T299a/b、T303a/c/b 各 ≤5）、R33（契约键两处相等）。
- 新增：R35（0045 单一职责/V4 逐字）、R36（T299a 重试边界/部分失败；T299b 中文映射防 R19）、R37（T301 双校验/模型为主；**仅原文出现子串 `name in document_text`；不沿用 `DOMAIN_ALIAS`、不新建白名单/枚举**；Prompt 保留清单段改标题措辞）、R38（T295 切批次恢复/重置/竞态）、R39（T296 候选清单保留/未知类型本地兜底/展开验证；**不改全局 `matchedTargetLabel`**）、R40（T303 D1=B+B1=C 四口径/新 revision/**`structure_json` 留空 approve 冻结**/双审计/非 commit helper/成员可写）、R41（T304 D2=B 行粒度/复用 `reviewedTargetKey`/**分母 `snapshot.total`**）、R42（B1=C 抽取 ≤1 次/apply/R24-R28 豁免/失败不写）、R43（T300 代码兜底/模板规则 10 主判/拆句/**候选树同模块全部候选功能**/模块级保留）、R44（模型 vs 代码分工定位：**验证约定 §8 全局规则**/方案稿 §0.1/spec §3.5；17 期映射表兜底注释/第二阶段缩窄）。

### 0.2 执行约定

1. **引用** `specs/验证约定.md`（铁律），不复制；**全局规则 §8 模型 vs 代码职责分工**全期生效。
2. 每个 Task 一个提交；实现 + 回填 tasks.md 可同一提交（按项目惯例）；单任务代码+测试 ≤5 文件。
3. 执行顺序：T295 ∥ T296 ∥ T297 → T298 ∥ T299a → T299b ∥ T301 → T300（依赖 T299a）∥ T302 ∥ T304 → T303a → T303c → T303b → T305。
4. **不写代码前先跑基线**：后端定向/全量、e2e 定向、build/lint、契约；记录数字。
5. **既有测试只改断言不删用例**；偏差登记到 §5。
6. **模型 vs 代码分工**（验证约定 §8 / 方案稿 §0.1 / spec §3.5）：模型负责语义判断与内容生成（字段填充/归属判断/用词/归并）；代码负责①界面呈现②人工操作③边界校验与兜底④事务与可追溯；代码不做语义主判（映射表/白名单/正则只兜底、标注定位、定期评估缩窄）；**T300/T301 定位均为「模型主判断 + 代码兜底」**（T300 模板规则 10 主判、T300 兜底；T301 模型判断归属为主、validate_module_name 仅原文子串兜底）；T303a 模型抽取+代码校验；T299a/T299b 模型稳定性+代码重试/中文映射；换文档可复用性优先。

---

## 1. 任务总表

| Task | 候选/问题 | 优先级 | AC | 核心交付 | 依赖 | 状态 |
|---|---|---|---|---|---|---|
| **T295** | 18-B1 / 3.3 | P1（排最前） | AC-506 | 批次下拉刷新 + 切 B1 恢复 12 行/15 草稿 + 防竞态/重置/往返/刷新 | 无 | ✅ |
| **T296** | 18-D1 / 2.2 | **P0** | AC-507 | 候选清单裸 ID 中文化（复用 `matchMeta` 词典；**本地兜底「其他 · 未知实体」，不改全局 `matchedTargetLabel`**）；展开 e2e | 无 | ✅ |
| **T297** | 18-A1 / 1.2 | **P0** | AC-508 / AC-509 | 迁移 `0045`（V5 示例补两键，零 DDL，降级逐字 V4）；V4 规则 1~13 保留 | 无 | ✅ |
| **T298** | 18-D2 / 2.1 | P1 | AC-510 | 来源列「模型判定/已人工改判」+ 独立提示列；去「不改判」；1024 视口/tooltip 扫描 | 无 | ✅ |
| **T299a** | 18-A2 / 1.1 | P1 | AC-511 / AC-512 | 后端单章坏 JSON 重试 1 次/跳过继续；`skipped_chapters` reason + `DeriveStats` 部分失败字段 | 无 | ✅ |
| **T299b** | 18-A2 / 1.1 | P1 | AC-512 | 前端 `aiProgress.ts` 中文映射 `llm_output_invalid: '模型输出非法'`（R19）+ `BaselineDeriveStats` 类型同步 | T299a | ✅ |
| **T301** | 18-C1 / 3.1 | P1 | AC-514 | 模型主判断 + 代码兜底（模型判断归属为主、`validate_module_name` 仅原文子串兜底）；不沿用 `DOMAIN_ALIAS`/不新建白名单；Prompt 保留清单段改标题措辞；改既有测试 | 无 | ✅ |
| **T300** | 18-A3 / 1.3 | P1 | AC-513 | 模型主判断 + 代码兜底（模板规则 10 主判、T300 兜底下沉）；**落点 `derive.py` 后处理、目标同模块全部候选功能**；拆句/模块级保留/负例 | **T299a** | ✅ |
| **T302** | 18-B2 / 3.2 | P1 | AC-515 | Tab② 采纳后可见性/回执；复用 `status`；后端零改 | 无 | ✅ |
| **T304** | 18-B4 / 2.4 | P1 | AC-517 | 进度条行粒度（复用 `reviewedTargetKey`；**分母 `snapshot.total`**；12/12、10/10；撤销回落） | 无 | ✅ |
| **T303a** | 18-B3 / 2.3 | P1 | AC-516 | 后端字段级回写（`match-results/apply` + `ImpactReviewIn/Out`）+ B1=C 抽取 + 冲突/审计 + 非 commit helper + 新 revision（`structure_json` 留空）/双审计/成员可写 | 无（排批次 3 末尾/3-4 间） | ✅ |
| **T303c** | 18-B3 / 2.3 | P1 | AC-516 | `match-results/apply` 契约（`ImpactReviewIn` confirm + `ImpactReviewOut` 4 顶层扁平字段 + 409）+ 前端类型 + **PAIRS 37→38** + 集成 e2e | T303a | ✅ |
| **T303b** | 18-B3 / 2.3 | P1 | AC-516 | 前端回写提示（消费扁平字段）+ 409/needs_confirm 二次确认 + `client.ts` 两码中文 + 基线详情可见 | T303c | ✅ |
| **T305** | 收尾 | — | AC-518 / AC-519 | 真实模型 Matrix 复跑 + 全量回归 + 契约 + 0045 往返 + 红线自检 + 文档回填 | T295~T304 + T299a/b + T303a/c/b | ✅ |

---

## 2. 逐 Task 执行卡

### T295 · 18-B1 / 3.3（AC-506）
- **文件（≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`；新增 `tests/e2e/test_match_batches_refresh_ui.py`。
- **实现**：`startAnalysis`/`finishRun` 后重拉 `fetchMatchBatches`；选中当前 analysis；修复 `batches.length===0` 永久禁用；防轮询竞态（单次完成只刷新一次/在途保护）；切批次重载 tree/rows/已评审/章节勾选/选中行；B1→B2→B1 + 刷新持久化。
- **验证**：`npm run build`、`npm run lint`；`python scripts/run_e2e.py -- -k "match_batches_refresh" -q --no-header -s`；截图（切 B1 主表 12 行 + Tab② 15 草稿；B1→B2→B1；刷新）。
- **红线**：R38/R29/R30。
- **执行记录（2026-12-28 · ✅）**：
  - **文件清单（2 文件，≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`（改：`refreshBatches` 重拉并选中当前 analysis、`startAnalysis` 创建后 / `finishRun` 成功后刷新、轮询在途保护 `pollInFlightRef` + 单次完成 `finishHandledRef`、`selectBatch` 重载并重置选中行/详情/改判/已评审/章节勾选 + 批次加载序号丢弃过期响应、`collectRootChapterIds` 复用）；**新建** `tests/e2e/test_match_batches_refresh_ui.py`（3 用例）。文档回填不计。
  - **命令与结果**：`npm run build` ✓（3236 modules，4.37s）；`npm run lint` **33 warnings / 0 errors**（改动文件 0 warning，与基线一致）；`python scripts/run_e2e.py -- -k "match_batches_refresh" -q --no-header -s` → **3 passed / 0 failed**；相关既有回归 `test_ac_402/ac_430/ac_399/ac_400/ac_401` + poll timeout → **8 passed / 0 failed**。
  - **AC-506 逐条证据**：① 0 批次→分析 1 成功：下拉从 `ant-select-disabled` 变可选、选中「B1 · 已完成 · 4 个」；② 分析 2 后下拉两项 `['B2 · 已完成 · 4 个', 'B1 · 已完成 · 4 个']`；③ 切 B1 主表 **12 行** + Tab② **15 条草稿**（`B1草稿-01..15`）；④ B1→B2→B1 往返分别 12/2/12 行、15/0/15 草稿；reload 后默认 B2、仍可切回 B1（12 行 + 15 草稿）；⑤ 切批次重置：章节勾选按新批次分析根恢复（B1 `{章节2.1}` / B2 `{章节2.2}`）、已评审 1 条→0 条→1 条、选中行 `应用变更 (1)`→`应用变更 (0)` 且禁用；⑥ 防轮询竞态：慢进度响应（2.5s > 1s 轮询间隔）下 `scope-progress ×1`、`match-batches ×2`（创建后/完成后各 1 次）。
  - **截图核对**（`.screenshots/T295/` 7 张）：`ac506-after-analysis-1/2`（B1/B2 下拉、进度完成 4/4）、`ac506-switch-b1-12-rows`（12 行 + 已评审 1/12 + 章节勾选 2.1）、`ac506-switch-b1-15-drafts`（Tab② 15 行）、`ac506-roundtrip-b1` / `ac506-after-reload-b1`（往返与刷新后 15 行草稿）、`ac506-poll-race-single-refresh`——逐张核对无折行/错位/空白。

### T296 · 18-D1 / 2.2（AC-507，M6）
- **文件（≤5）**：`web/src/pages/MatchTraceDrawer.tsx`；`tests/e2e/test_readability_audit_ui.py`。
- **实现**：③段候选清单 Tag 中文可读名；复用 `matchMeta` 类型词典；**未知类型兜底只在本组件候选清单 Tag 本地做：「其他 · 未知实体」；不改全局 `matchMeta.matchedTargetLabel`（仍 `?? targetType`，其余 5 处调用不受影响）**；候选区块/数量/高亮保留；`match-trace-candidate-{type}-{id}` 零改名。
- **验证**：build/lint；定向 e2e 只展开候选清单断言无 `#\d+`、无英文枚举、中文名/未知类型「其他 · 未知实体」；截图。
- **红线**：R19/R39/R29/R30。
- **执行记录（2026-12-28 · ✅）**：
  - **文件清单（2 文件，≤5）**：`web/src/pages/MatchTraceDrawer.tsx`（改：新增组件本地 `candidateTargetLabel` + `CANDIDATE_UNKNOWN_TARGET_LABEL='其他 · 未知实体'`，Tag 由 `[type #id]` 改为「类型 · 名称」；去掉重复独立名称文本；**未改 `matchMeta.matchedTargetLabel`、未改候选区块/数量/高亮/testid**）；`tests/e2e/test_readability_audit_ui.py`（改断言：补写 3 条候选快照 —— `function` 命中 / `feature_point` / 未知类型 `external_target`，展开折叠区逐条断言）。文档回填不计。
  - **命令与结果**：`npm run build` ✓（3236 modules，4.17s）；`npm run lint` **33 warnings / 0 errors**（与基线一致、零新增）；`python scripts/run_e2e.py -- -k "readability_audit_ui or match_context_drawer_ui" -q --no-header -s` → **6 passed / 0 failed**（readability 2：T294 既有 + T296 展开断言；context_drawer 4：AC-440×2 / AC-445 折叠展开高亮 / 空态回归）。
  - **AC-507 逐条证据**：展开③段候选清单可见文本含「功能 · 账号密码登录」「功能点 · 记住密码」；未知类型行显示「其他 · 未知实体」（原类型 `external_target`、实体名「外部实体」均不上屏）；`candidate_text` 不含 `function` / `feature_point` / `external_target`；`_assert_clean_text` 断言无 `#\d+` / 机器码 / 原码；候选区块、`共 3 条`、`match-trace-candidate-hit` 命中高亮（恰 1 条）保留；既有 `match-trace-candidate-{type}-{id}` testid 零改名。
  - **截图核对**（`.screenshots/T294/...-ac-507-candidates-expanded.png` 1 张 + 既有 T294 截图）：抽屉③段展开后 3 条候选为中文类型·名称，未知类型兜底「其他 · 未知实体」，命中行绿色高亮；无折行/错位/裸 ID/英文枚举。

### T297 · 18-A1 / 1.2（AC-508 / AC-509）
- **文件（≤5）**：`migrations/versions/0045_*.py`；`tests/migrations/test_0045_*.py`；（如需）`tests/baselines/test_derive_fields.py`。
- **实现**：`down_revision="0044"`；零 DDL；复制 V4 正文并只改输出 JSON 示例补 `function_desc`/`api_info`；V4 规则 1~13 逐字保留；按模板名定位；`downgrade` 逐字还原 V4；不改 `0044`。
- **验证**：`pytest tests/migrations -q`（up→down 0044→up；V4 逐字）；`0044` 零 diff；V5 含两键；`pytest tests/baselines/test_derive_fields.py -q`（如涉及）。
- **红线**：R22/R35/R30。
- **执行记录（2026-12-28 · ✅）**：
  - **文件清单（4 文件，代码+测试 ≤5）**：**新建** `migrations/versions/0045_derive_template_v5_field_examples.py`（`down_revision="0044"`；逐字复制 0044 的推导 V4 常量，只替换输出 JSON 示例补 `function_desc`/`api_info` 两键，三层各一次；按模板名定位；纯函数升/降级 + 幂等/护栏；零 DDL）；**新建** `tests/migrations/test_0045_derive_template_v5_field_examples.py`（15 用例）；`tests/baselines/test_derive_fields.py`（新增 AC-509 列表/详情接口往返用例）；`tests/migrations/test_0044_templates_v4_field_split.py`（改 head 断言适配 0045，不删用例，见 §5 D-7）。文档回填不计。
  - **命令与结果**：clean 库 `alembic upgrade head`（0044→0045）成功；`pytest tests/migrations -q` → **79 passed / 0 failed**（39.1s）；`pytest tests/baselines/test_derive_fields.py tests/baselines/test_structured_fields.py tests/baselines/test_structured_description.py -q` → **36 passed / 0 failed**（11.5s）；`npm run build` ✓（3236 modules，3.62s）；`npm run lint` **33 warnings / 0 errors**（零新增）。
  - **AC-508 逐条证据**：① 零 DDL（AST 仅 `op.get_bind`/`op.execute`；无 add/drop/alter/create_table）；② V5 含 `function_desc` / `api_info`（输出 JSON 示例三层各 1 次，实测 count ×3）；③ V4 规则 1~13 逐字保留（V5 替换回 V4 示例 == V4；规则 1~13 完整行逐字在 V5；编号顺序 1→13）；④ 真跑往返 `downgrade 0044` → 推导模板 version_no=4 且正文 == `0044` V4 常量、匹配模板仍 V4 → `upgrade head` → 推导模板 version_no=5 且正文 == V5；⑤ `0044` 文件 `git diff` 零改动（R22）；⑥ 四库（clean / 本地 v2 / e2e / 远端 test）head 均升到 0045，匹配模板保持 V4。
  - **AC-509 逐条证据**：V5 输出示例指令模型产出 `function_desc`/`api_info` 两键；`test_derive_fields` 覆盖「V5 同构模型输出两键 → `parse_modules` → 候选落库 → 采纳写基线三层逐字一致 → 模块/功能/功能点读接口返回两字段且 `description`（补充说明）不丢」；`BaselineDetailPanel.commonItems` 结构化顺序固定（功能描述→界面元素→约束条件→接口信息→预期结果，空值整行隐藏、奇数补 span 后接「补充说明」）已有 e2e 既有用例约束。
  - **变异 3/3 被捕获**：M1 删 V5 示例模块层 `api_info` 键 → `test_ac_508_derive_v5_contains_two_keys_in_output_example` **红**（2 != 3）；M2 降级返回 V5 → `test_derive_downgrade_restores_v4` **红**；M3 改 V4 规则 1 一字（只抽→只抽取）→ `test_0045_v4_copy_matches_0044` + `test_ac_508_derive_v5_only_changes_output_example_and_preserves_rules` **2 条红**；均还原后复跑 test_0045 **15 passed**。

### T298 · 18-D2 / 2.1（AC-510）
- **文件（≤5）**：`web/src/pages/MatchEntityTable.tsx`、`web/src/pages/matchMeta.ts`、`tests/e2e/test_match_override_ui.py`（如需 readability e2e）。
- **实现**：来源列=模型判定/已人工改判；独立提示列（建议人工确认/置信度偏低/已人工改判）；删除「（不改判）」；`guard_note` 原码留库；新增 `match-entity-hint-{id}`（既有 testid 零改名）；1024 视口不压列/表头。
- **验证**：build/lint；定向 e2e + tooltip 全文扫描无「不改判」与原码；截图。
- **红线**：R19/R29/R30。
- **执行记录（2026-12-28 · ✅）**：
  - **文件清单（3 文件，≤5）**：`web/src/pages/MatchEntityTable.tsx`（改：来源列固定「模型判定」/改判后「已人工改判」仍用 `match-entity-overridden-{id}`；新增独立【提示】列 + `match-entity-hint-{id}`，建议人工确认/置信度偏低/已人工改判，无留痕显示 `—`；新增 `HINT_COLUMN_WIDTH=120` 并计入 `TABLE_TOTAL_WIDTH`）；`web/src/pages/matchMeta.ts`（删「（不改判）」后缀 + 注释更新，`guard_note` 原码留库）；`tests/e2e/test_match_override_ui.py`（3 既有用例改断言 + 新增 AC-510 1024 布局/工具提示扫描用例 1 条）。文档回填不计。
  - **命令与结果**：`npm run build` ✓（3236 modules，4.12s）；`npm run lint` **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "match_override_ui or readability_audit_ui or test_match_revoke_keeps_row_height_and_no_overflow_ui" -q --no-header -s` → **7 passed / 0 failed**（override 4：改判闭环 / 撤销改判 / 累加只读 / AC-510 新用例；readability 2；revoke 布局红线 1）。
  - **AC-510 逐条证据**：① hint 行来源「模型判定」+ 提示「建议人工确认」；low 行来源「模型判定」+ 提示「置信度偏低」；无留痕行提示 `—`；② 改判后来源列（`match-entity-overridden-{id}`）与提示列均「已人工改判」，原「建议人工确认」消失；撤销改判后恢复「建议人工确认」；③ Tooltip 全文扫描无「不改判」、无 `constraint_keyword_hint` / `MATCH_LOW_CONFIDENCE`、无裸 ID；页面可见文本无「不改判」与原码；④ `guard_note` 原码 API 回查仍留库（`constraint_keyword_hint`）；⑤ **1024 视口**实测：行高 **33px**、表头折行 0、列重叠 0、判定理由 **264.75px**、来源 **101.81px**、提示 **122.19px**、`scrollWidth=clientWidth=1560`；⑥ 既有 testid 零改名（`match-entity-overridden-{id}` 保留），新增 `match-entity-hint-{id}`；⑦ R19：主表/详情/改判弹窗/丢弃面板 e2e 仍洁净。
  - **截图核对**（`.screenshots/T292/` 与 `.screenshots/T298/`）：`source-hint-columns`（来源=模型判定、提示=建议人工确认/置信度偏低/—）、`guard-tooltip`（Tooltip 中文且无「（不改判）」）、`override-success`（来源/提示两列均「已人工改判」）、`ac510-1024-source-hint`（1024 视口表头单行不重叠）——逐张核对无折行/错位/空白。

### T299a · 18-A2 / 1.1 后端（AC-511 / AC-512，M4 拆分）
- **文件（≤5）**：`app/baselines/derive.py`、`app/baselines/service.py`、`app/baselines/schemas.py`（`DeriveStats` 加 `failed_chapters`/`partial_failure`）、`tests/baselines/test_derive.py`（或新增 `test_derive_retry.py`）。
- **实现**：仅捕获 `parse_modules` JSON/根结构错误（`LLMOutputInvalid`）→ 单章重试 1 次；provider 超时/鉴权/限流不重试；仍失败记 `skipped_chapters` `{chapter_id, reason:'llm_output_invalid'}` 并继续；stats 加 `failed_chapters` + `partial_failure`；总调用=章数+重试章数；日志不记原响应。
- **验证**：`pytest tests/baselines -q` 定向：重试成功/连续坏跳过/全坏失败/调用次数/provider 不重试；R36 登记。
- **红线**：R28/R36/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（5 文件，代码+测试 ≤5）**：`app/baselines/derive.py`（`LLM_OUTPUT_INVALID_REASON='llm_output_invalid'`；仅捕获 `parse_modules` 的 `LLMOutputInvalid` → 单章重试 1 次；仍失败记 `skipped_chapters` 并通知进度回调后继续；全无产出且有坏章时整次抛 `LLMOutputInvalid`）；`app/baselines/service.py`（stats 增 `failed_chapters` 计数 + `partial_failure`）；`app/baselines/schemas.py`（`DeriveStats.failed_chapters: int=0` / `partial_failure: bool=False`）；`tests/baselines/test_derive.py`（新增 AC-511/512 重试用例 9 条：重试成功/调用次数/根结构错/provider 异常不重试/连续坏跳过+候选落库/全坏失败/回调/日志不泄原响应/schema；既有坏 JSON 用例队列补双坏、回调用例改新口径断言）；`tests/baselines/test_progress.py`（stats 键集合断言补两新字段）。文档回填不计。
  - **命令与结果**：`pytest tests/baselines -q` → **318 passed / 0 failed**（62.4s，clean 库）；合并后定向 `pytest tests/baselines/test_derive.py tests/baselines/test_progress.py -q` → **75 passed / 0 failed**（9.2s）；`tests/baselines/test_progress_api.py` 纳入 87 passed 聚焦回归（0 failed）。
  - **AC-511 证据**：坏 JSON 重试 1 次成功 → 201 / succeeded / 候选落库（module+function 2 行）/ 调用 2 次；3 章中 1 章重试 → 调用 4 = 3 章 + 1 重试；根结构错同属可重试；provider 异常（鉴权/超时/限流）**不重试**（只调 1 次 502 `LLM_CALL_FAILED`）；重试时 provider 异常只多调 1 次（共 2 次）不再重试。
  - **AC-512 证据**：单章连续坏 → `skipped_chapters=[{chapter_id, reason:'llm_output_invalid'}]` 并继续，整轮 `succeeded`，已产出候选落库，stats `failed_chapters=1` + `partial_failure=true`；全章坏 → 502 `LLM_OUTPUT_INVALID` + failed + 0 候选（每章各重试 1 次，调用 4 = 2×2）；失败章回调 `skipped_reason='llm_output_invalid'`，后续章正常；原始响应正文不经日志/接口响应/stats/审计外泄（含 `RAW_BAD_RESPONSE_MUST_NOT_LEAK*` 断言）。
  - **变异 2/2 被捕获**：M1 把 provider 异常包进 try/except 也重试 → `test_ac_511_provider_error_is_not_retried` **红**（`assert 2 == 1`）；M2 重试仍坏直接 `raise` → `test_ac_512_continuous_bad_skips_and_continues` **红**（502 != 201）；还原后定向 75 passed。
  - **红线自检**：R28（总调用=章数+重试章数，重试豁免登记 R36；正常章仍 1 次）✓；R36（只重试 `LLMOutputInvalid`、1 次、provider 不重试、skipped reason、stats 两字段、日志不记原响应）✓；R30（5 文件）✓。

### T299b · 18-A2 / 1.1 前端（AC-512 / R19，M4 拆分）
- **文件（≤5）**：`web/src/pages/aiProgress.ts`（`SKIP_REASON_LABEL` 补 `llm_output_invalid: '模型输出非法'`）、`web/src/api/index.ts`（`BaselineDeriveStats` 补 `failed_chapters`/`partial_failure` 可选字段）。
- **实现**：进度/结果区展示中文原因与部分失败，不露 `llm_output_invalid` 原码；类型与后端 `DeriveStats` 同步。
- **验证**：前端中文映射/类型断言；`npm run build`、`npm run lint`；R19 扫描无原码。
- **红线**：R19/R29/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（2 文件，≤5）**：`web/src/pages/aiProgress.ts`（`SKIP_REASON_LABEL` 补 `llm_output_invalid: '模型输出非法'`，注释同步后端三常量；进度日志与结果抽屉共用该词典，跳过章节显示中文并体现部分失败）；`web/src/api/index.ts`（`BaselineDeriveStats` 补可选 `failed_chapters?: number` / `partial_failure?: boolean`）。未改组件与既有 testid；文档回填不计。
  - **命令与结果**：`npm run build` ✓（3236 modules，2.73s）；`npm run lint` **33 warnings / 0 errors**（零新增）；前端运行时断言（Node 导入 `aiProgress.ts`）：`SKIP_REASON_LABEL.llm_output_invalid === '模型输出非法'`，`formatProgressLine` 输出 `第 2/3 章 · 2.1 登录 · 跳过（模型输出非法）`，不含原码 `llm_output_invalid`；`python scripts/run_e2e.py -- -k "derive_progress_ui" -q --no-header -s` → **3 passed / 0 failed**。
  - **AC-512（前端段）证据**：`llm_output_invalid` 映射中文「模型输出非法」；进度日志（`AiProgressLog` → `formatProgressLine`）与结果抽屉（`BaselineDeriveDrawer` → `REASON_LABEL = SKIP_REASON_LABEL`）均只显中文、不露原码；`partial_failure`/`failed_chapters` 类型与后端 `DeriveStats` 同步（可选字段向后兼容）；跳过标签天然呈现部分失败。
  - **截图**：无新增（未改组件；既有 `derive_progress_ui` 3 条回归通过）。

### T301 · 18-C1 / 3.1（AC-514，**模型主判断 + 代码兜底**；B3/L2/L3）
- **文件（≤5）**：`app/incremental/match_semantic.py`、`tests/incremental/test_match_semantic.py`（+`test_match_prompt.py` 如需）。
- **实现**：**定位=模型主判断 + 代码兜底**（模型判断归属是主）；**Prompt 保留「基线已有模块名」清单段、只改标题与措辞**（如 `## 基线已有模块名（仅供参考，不强制复用）`，不再出现「优先复用」；不整段删）；按业务域判断归属（不确定/新域留空或新建）；`validate_module_name` 代码校验兜底——不再因已有模块名自动放行；**复用仅凭原文出现（子串匹配 `name in document_text`，沿用现口径不改词边界）；不沿用 17 期 `DOMAIN_ALIAS`、不新建第二套枚举/白名单**；否则丢弃；每批 1 次调用；契约键不变。
- **既有测试**：更新 `test_ac_494_validate_module_name_reuse_existing_or_in_document`、`test_ac_494_prompt_contains_baseline_module_names_and_wording`、`test_ac_494_complete_details_passes_module_names_and_calls_once`；新增负例/对例：分享类不挂「文件传输列表」、文件分享原词可用、文件共享丢弃；**删除 `/logout→登录` 对例**；登记 §5 偏差。
- **验证**：`pytest tests/incremental/test_match_semantic.py -q`；调用数/契约键断言。
- **红线**：R24/R33/R37/R44/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（3 文件，≤5）**：`app/incremental/match_semantic.py`（Prompt 标题改 `## 基线已有模块名（仅供参考，不强制复用）`，措辞改按业务域判断归属/不确定留空或按原文新建/不得因名称相近硬挂，全文不再出现「优先复用」；`validate_module_name` 删「已有模块名直接复用」分支，仅 `name in document_text` 子串匹配（不改词边界）；`existing_module_names` 参数仅保留签名兼容不参与判定；未引 `DOMAIN_ALIAS`、未建白名单/新枚举）；`tests/incremental/test_match_semantic.py`（更新 3 个 `test_ac_494*` 断言不删用例；新增 AC-514 负例流程：分享类不挂基线已有「文件传输列表」→ `parent_module_name` 留空）；`tests/incremental/test_match_semantic_template.py`（既有 AC-450/优先级用例数据适配：旧「分享模块 / 语义补全侧模块」靠已有模块名放行，改用章节标题原词「接口变更」通过原文校验；改数据不改用例，登记 D-9）。未新增 `/logout→登录` 对例（仓库原本无该对例；`test_match_context` 的 `/logout` 行抽取用例不属模块归属对例，保持不动）。文档回填不计。
  - **命令与结果**：`pytest tests/incremental/test_match_semantic.py tests/incremental/test_match_prompt.py -q` → **91 passed / 0 failed**（6.93s；含 `test_two_places_share_the_same_contract_keys` 契约键两处完全相等）；`pytest tests/incremental/test_match_semantic_template.py -q` → **20 passed / 0 failed**；`pytest tests/incremental -q` → **1459 passed / 0 failed**（384.46s，clean 库）。
  - **AC-514 逐条证据**：Prompt 保留清单段并去「优先复用」（`优先复用 not in prompt`、新标题/按业务域/原文原词/不得硬挂断言）；`登录` 不在原文即使基线已有 → `None`；`文件分享` 原文出现 → 保留；`文件共享` → 丢弃；分享类建议「文件传输列表」即使基线已有 → 草稿 `parent_module_name=None`；非字符串/空 → `None`；调用数：`complete_details` 仍 1 次/批（R24），既有 `test_semantic_completion_is_called_once_per_batch` 通过；契约键 8 个两处相等（R33）。
  - **变异 3/3 被捕获**：M1 恢复「已有模块名直接复用」→ `test_ac_494_validate_module_name_reuse_existing_or_in_document` + 新流程负例 **红**（返回 `登录`/`文件传输列表`）；M2 去掉原文校验（直接返回 name）→ 原文校验 + 近义流程 **红**；M3 引入白名单 `{文件共享, 登录}` → 原文校验 + 近义流程 **红**；还原后 91 passed。
  - **红线自检**：R24（补全仍每批 1 次，不新增调用）✓；R33（`EXPECTED_CONTRACT_KEYS` ↔ 模板 V4 两处相等测试通过，未改契约键）✓；R37（模型主判断 + `validate_module_name` 仅原文兜底，模型结果不被代码扩权放行）✓；R44（注释/实现明确模型主判断 + 代码兜底；未把枚举/白名单扩为主逻辑；`NEAR_SYNONYM_HINTS` 仅 Prompt 可读提示保留）✓；R30（3 文件）✓。

### T300 · 18-A3 / 1.3（AC-513；依赖 T299a，**模型主判断 + 代码兜底**；B2）
- **文件（≤5）**：`app/baselines/derive.py`；新增 `tests/baselines/test_derive_jump_expectations.py`。
- **实现**：**定位=模型主判断 + 代码兜底**（模型按模板规则 10 主判；T300 仅在模型未遵守时兜底）；**落点选 ② `derive.py` 后处理，作用于候选树同模块的「全部候选功能」**（不是已入库基线 active 功能，不引用已入库基线 id）；按 `；`/`;`/换行拆句；跳转句=含「跳转」或「进入/打开…界面/页面」；下沉到本模块全部候选功能 expected_results（换行追加、去重）；非跳转句留模块级；模块级保留不清空（仅剩跳转句则原样保留）；无关模块负例。
- **验证**：`pytest tests/baselines/test_derive_jump_expectations.py -q`（候选树同模块多候选功能全部追加、非跳转句留模块级、模块级不清空、无关模块负例）；注释/spec 明确「模型主判断 + 代码兜底（规则 10 主判、T300 兜底；候选树落点）」。
- **红线**：R43/R44/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（2 文件，≤5）**：`app/baselines/derive.py`（新增纯函数 `sink_jump_expectations` + 私有拆句/追加辅助；在 `merge_same_domain_functions` → `mark_suspected_jumps` 之后接线；`__all__` 导出；注释明确「模型主判（模板规则 10）+ 代码兜底」）；新建 `tests/baselines/test_derive_jump_expectations.py`（9 条：同模块全部候选功能追加、`；`/`;`/换行拆句、进入/打开…界面/页面识别、非页面「进入系统」不误判、仅剩跳转句模块级原样保留、无关模块与同轮其他模块负例逐字不变、逐行去重、无候选功能保留模块级、`run_derive` 接线且不增模型调用、分工定位注释断言）。文档回填不计。
  - **命令与结果**：`pytest tests/baselines/test_derive_jump_expectations.py -q` → **9 passed / 0 failed**（0.71s）；`pytest tests/baselines -q`（clean 库）→ **327 passed / 0 failed**（86.12s）。
  - **AC-513 逐条证据**：① 登录模块 expected_results 含跳转+找回密码 → 扫码登录 / 账号密码登录 / 验证码登录**全部**追加跳转行，原有「登录成功，进入系统。」保留在首行；非跳转「忘记密码可通过绑定手机找回」留模块级；② 仅跳转句 → 模块级原样保留（非空）；③ 仅 `；`/`;`/换行三种分隔均拆分正确；④ 跳转识别：含「跳转」或「进入/打开…界面/页面」；「进入系统」不误判；⑤ 无关模块（同轮有登录需下沉）逐字不变，功能点层不被下沉；⑥ 无独立跳转功能（功能清单/数量不变）；⑦ `run_derive` 只调 1 次模型（代码兜底零额外调用）；不查库、不引用基线 id（纯候选树）。
  - **变异 3/3 被捕获**：M1 把非跳转句也下沉（`if True`）→ 拆句/去重/run_derive/无关模块等用例 **红**；M2 模块级无条件覆盖（仅剩跳转句也清空）→ `test_ac_513_module_level_kept_verbatim_when_only_jump_sentences` **红**（`None != 原文`）；M3 下沉到所有模块（同模块外）→ `test_ac_513_unrelated_module_is_byte_for_byte_unchanged` **红**（支付模块功能被追加登录跳转）；还原后 9 passed。
  - **红线自检**：R43（模型主判模板规则 10 + T300 兜底；落点后处理；同模块全部候选功能；拆句/跳转识别/非跳转留模块级/模块级不清空/无关负例；不写代码主逻辑）✓；R44（注释/单测断言明确分工；`DOMAIN_ALIAS` 等 17 期映射表未动，仍保留在 `derive.py` 既有位置）✓；R30（2 文件）✓。

### T302 · 18-B2 / 3.2（AC-515）
- **文件（≤5）**：`web/src/pages/MatchNewDraftPanel.tsx`；草稿 e2e（新增/既有）。
- **实现**：采纳成功后顶部回执 Alert（已采纳 N/失败 M）+ 保留已采纳行（已采纳 Tag/筛选）；复用 `new-drafts?status=`；后端零改。
- **验证**：build/lint；定向 e2e 全选采纳 15 条→回执 + 不空表 + 刷新可见；截图。
- **红线**：R29/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（3 文件，≤5）**：`web/src/pages/MatchNewDraftPanel.tsx`（新增顶部采纳回执 Alert `match-draft-adopt-receipt`（`已采纳 N 条 / 失败 M 条`）+ 维度筛选「全部 / 待处理 / 已采纳」（`match-draft-filter-all/pending/adopted`，默认「全部」= `new-drafts?status=pending` 与 `status=adopted` 两次查询后按 id 合并；后端零改）；已采纳行保留并显示置灰 Tag `match-draft-adopted-{id}`，编辑/丢弃/所属模块/勾选全部禁用；既有 testid 零改名）；`tests/e2e/test_match_analysis_ui.py`（既有 T241 采纳断言改「回执 + 已采纳可见 + 操作置灰」（改断言不删用例，D-6）；`_seed_new_drafts` 支持 parent_module_name/module_name_source 造数；新增 AC-515 e2e：全选 15 条采纳 → 回执 + 15 行已采纳可见 + 操作置灰 → 待处理/已采纳筛选 → 刷新后仍可见）；`tests/e2e/test_match_solidify_ui.py`（既有采纳后 `to_have_count(0)` 改为回执 + 已采纳行可见，D-6）。文档回填不计。
  - **命令与结果**：`npm run build` ✓（3236 modules，3.98s）；`npm run lint` **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "test_ac_515_adopt_all" -q --no-header -s` → **1 passed / 0 failed**；关联既有回归 `-k "test_match_analysis_t241_tabs_drafts_adopt_ui or test_match_solidify_adopt_new_entity_ui or test_ac_458 or test_t280_ac_462_adopt_modal_clean_name_and_tags or test_ac_319_edit_then_adopt_draft_ui or test_ac_506_match_batches_refresh"` → **13 passed / 0 failed**。
  - **AC-515 逐条证据**：① Tab② 全选 15 条 → 弹窗确认 → 顶部回执 `已采纳 15 条 / 失败 0 条`；② 表格保留 15 行已采纳（「已采纳」置灰 Tag），不空表，编辑/丢弃/勾选禁用；③ 待处理筛选 0 行 + 空文案、已采纳筛选 15 行、全部 15 行；④ 刷新页面后默认「全部」自动合并 `?status=pending` + `?status=adopted`，15 条已采纳仍可见；⑤ 后端零改，直接复用既有 `GET /analyses/{id}/new-drafts?status=`；⑥ 既有 testid 零改名，新增回执/筛选/已采纳 Tag testid。
  - **截图核对**（`.screenshots/T302/`、`T241/`、`T242/`）：`ac515-adopted-retained`（回执绿色 Alert + 15 行「已采纳」置灰 Tag + 操作置灰 + 筛选按钮）、`ac515-adopted-after-reload`（刷新后 15 行仍在）、`t241-draft-adopted`、`t242-adopt-done`——逐张核对无折行/错位/空表/空白。
  - **红线自检**：R29（既有 testid 零改名，新增 `match-draft-adopt-receipt` / `match-draft-filter-*` / `match-draft-adopted-{id}`；既有草稿 e2e 改断言不删用例，D-6 登记）✓；R30（3 文件）✓。

### T304 · 18-B4 / 2.4（AC-517；M4）
- **文件（≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`；`tests/e2e/test_match_analysis_ui.py`（或新测试）。
- **实现**：复用 `reviewedTargetKey`；分子=rows 中目标命中 active 标签集合的行数（共享目标 affected 行也计入），**分母=`snapshot.total`（changed+affected 总数；不用 `rows.length`——rows 是分页结果）**；更新 `本轮已评审 X 条 / 共 Y 条` + `Progress` percent；撤销同步回落；累加视图不显示。
- **验证**：build/lint；定向 e2e 13393 12/12、13394 10/10、多行同目标、撤销回落；截图；无契约变更。
- **红线**：R41/R29/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（3 文件，≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`（新增 `snapshotTotal` state，来自 `fetchMatchResults` 分页信封 `page.total`（changed+affected 总数）；`reviewedRowCount` useMemo 复用 `reviewedTargetKey` 统计 `rows` 中目标命中 `reviewedKeys`（active 标签集合）的行数，共享目标 affected 行全部计入；提示条改为 `本轮已评审 ${reviewedRowCount} 条 / 共 ${snapshotTotal} 条` + `Progress percent` 按二者计算；累加视图仍不显示；未改契约）；`tests/e2e/test_match_analysis_ui.py`（新增 `_prepare_row_granularity_project` 造数 helper + 2 条 AC-517 e2e：12 行/7 共享目标 → 12/12=100%、累加视图不显示、撤销共享目标一行 → 两行同时回落 `10/11` 且剩余共享行【已固化】消失；10 行/2 目标 → 10/10=100%；含 `Progress aria-valuenow=100` + `.ant-progress-track width=100%` 断言）；`tests/e2e/test_match_batches_refresh_ui.py`（T295 fixture B1 12 行共享同一目标 → 旧断言「已评审 1 条」按 D2=B 改「本轮已评审 12 条 / 共 12 条」，D-4 登记）。文档回填不计。
  - **命令与结果**：`npm run build` ✓（3236 modules，4.07s）；`npm run lint` **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "test_ac_517" -q --no-header -s` → **2 passed / 0 failed**；既有回归 `-k "test_ac_447 or test_ac_448 or test_ac_506_match_batches_refresh"` → **5 passed / 0 failed**（AC-447/448 的 2/3、1/2、2/2 口径仍成立；T295 3 条含改后 12/12 断言）。
  - **AC-517 逐条证据**：① 12 行 / 7 个去重目标 → 提示条 `本轮已评审 12 条 / 共 12 条`、进度 `aria-valuenow=100` / track `100%`、12 个行级【已固化】Tag（不是 active 标签去重 7 条）；② 10 行 / 2 个去重目标 → `本轮已评审 10 条 / 共 10 条`、进度 100%（不是 2 条）；③ 多行同目标：row0/row7 共享 targets[0] 同时计入；撤销 row0 → 标签失效、row7 同时失去【已固化】，分子 12→10、分母 page.total 12→11 → `10 条 / 共 11 条`；④ 累加视图 `match-reviewed-banner` 不显示；⑤ 无契约变更（仅前端派生计算，`applied-labels` / `match-results` 零改动）；⑥ 既有 testid 零改名。
  - **变异捕获**：把 `reviewedRowCount` 改回「按目标去重标签数」→ `test_ac_517` 2 条 **红**（12 行变 `本轮已评审 7 条 / 共 12 条`、10 行变 `2 条 / 共 10 条`）；还原后 2 passed。
  - **截图核对**（`.screenshots/T304/`）：`ac517-12-of-12`（12 行已固化 + 12/12 满进度条）、`ac517-after-revoke-shared`（10/11 + 共享剩余行 Tag 消失）、`ac517-10-of-10`（10 行已固化 + 10/10 满进度条）——逐张核对无折行/错位/空表/空白。
  - **红线自检**：R41（复用 `reviewedTargetKey`、分子=命中 active 标签行数、分母=分页信封 `total` 非 `rows.length`、撤销回落、多行同目标同计同落、累加不显示、无契约）✓；R29（既有 testid 零改名；既有 e2e 改断言不删用例，D-4）✓；R30（3 文件）✓。

### T303a · 18-B3 / 2.3 后端（AC-516；B1/B4/M1/L1）
- **文件（≤5）**：`app/incremental/apply.py`、`app/incremental/impact.py`、`app/incremental/service.py`（如需新 helper 模块）+ 新增 `tests/incremental/test_match_apply_writeback.py`；**不含 router/schema/契约锚点（归 T303c）**。
- **实现**：端点=`POST /analyses/{analysis_id}/match-results/apply`（+ `ImpactReviewIn`/`ImpactReviewOut`，不碰旧 `/analyses/{id}/apply` 与 `ApplyResultOut`）；apply 时 1 次模型抽取（≤1 次/apply、0 变更 0 次、不重试、失败整批不写）；四字段白名单（`constraints`/`expected_results`/`function_desc`/`api_info`）只写变更涉及字段；归一化文本比较：相同去重、不同→409/needs_confirm；首次 confirm=false 整批不写；confirm=true 后 `function_desc` 覆盖、其余三字段换行追加为主；**抽 `update_function` 的非 commit helper**（function 内容变化 `version_no += 1`；功能点无 version_no；helper 自动写 `baseline.function.update`）；新 revision（submitted，`force_new`，不复用 18652，**`structure_json` 留空；approve 时用回写后的基线内容冻结**）与回写/标签同事务；**两个审计并存**：`baseline.function.update` + `incremental.match.writeback`（before/after+revision_id+model_call_count）；**权限沿用成员可写、访客 403（`ensure_match_member_writable`），不收紧管理员**；`category` 不动；不自动批准。
- **验证**：`pytest tests/incremental/test_match_apply_writeback.py -q`（四字段/13393 样例 836→22775 constraints、835→6644 constraints/去重/409 无写入/confirm 覆盖追加/新 revision `structure_json` 留空与 approve 冻结/事务回滚/**双审计并存**/幂等/version_no/调用次数 0/1/失败不写/权限成员可写访客 403）。
- **红线**：R40/R42/R44/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（5 文件，代码+测试 ≤5）**：`app/incremental/apply.py`（`resolve_revision(force_new=...)`；T303a 四字段回写引擎：`MatchWritebackConflict`/`MatchWritebackConfirmRequired` 409 错误码、`WRITEBACK_FIELDS` 白名单、`normalize_writeback_lines` 归一化、`plan_writeback_field`/`plan_writeback` 比较与 confirm 覆盖/追加、`extract_writeback_fields`/`parse_writeback_output` 聚合 1 次抽取与严格校验、`extract_raw_context`/`extract_diff_added_removed`、`load_active_targets`）；`app/incremental/impact.py`（`review_entities` 增可选 `revision`/`force_new`，默认行为不变）；`app/incremental/service.py`（`apply_match_results` 增 `provider`/`confirm`/`confirm_fields`，新 `MatchApplyOutcome` 保留二元组解包兼容；抽取→比较→409 整批不写→`force_new` 新 revision→非 commit helper 回写→标签→`incremental.match.writeback` 审计；`provider=None` 保留旧仅标签路径）；`app/baselines/service.py`（新增非 commit helper `_apply_function_fields`/`_apply_feature_point_fields`，四字段白名单、function 内容变更 `version_no += 1`、自动写 `baseline.function.update` / `baseline.feature_point.update` 审计，无管理员校验、无内部 commit）；**新建** `tests/incremental/test_match_apply_writeback.py`（11 用例）。文档回填不计。**未改** router/schema/契约锚点/旧 `/analyses/{id}/apply` 与 `ApplyResultOut`（归 T303c）。两个 409 错误类定义在 `app/incremental/apply.py`（T303a 文件限额内，未动 `errors.py`；T303c 可直接引用）。
  - **命令与结果**：`pytest tests/incremental/test_match_apply_writeback.py -q` → **11 passed / 0 failed**；既有回归 `tests/incremental/test_match_api.py + test_apply_engine.py + test_apply_flow.py` → **69 passed / 0 failed**；`pytest tests/incremental`（clean 库）→ **1470 collected / 1470 passed / 0 failed**（全绿，exit 0）；`pytest tests/baselines/test_functions.py + test_reviews.py` → **21 passed / 0 failed**。本任务纯后端、未改前端与契约，无需 build/lint/e2e。
  - **AC-516（后端段）逐条证据**：① 四字段白名单只写变更涉及字段：功能 + 功能点用例中 `constraints` 落库、`function_desc`/`api_info` 落库、未返回的 `expected_results` 原值「原有预期结果」保持不变，`description`/`ui_elements`/`category` 不动；② B1=C 抽取 ≤1 次/apply：两目标批量只 `len(provider.calls)==1`，prompt 含 entity_name/raw_context/diff added+removed/目标当前四字段；空清单/无有效可写目标（归档目标）→ 0 次；失败/非法输出（坏 JSON、白名单外字段、越界目标、空白值）→ 整批不写、不重试（1 次）、错误信息与日志不含原响应；③ 归一化比较：`\r\n→\n`、逐行 trim、去空行、行内连续空白折叠后相同→去重（即使 `confirmed=True` 纯函数也返回 dedupe/final=None），无字段写、无新 revision、复用既有 submitted、无回写审计；④ 文本不同→409 `MATCH_WRITEBACK_CONFIRM_REQUIRED`（`function_desc`，detail=[{field,existing,incoming,reason}]）或 `MATCH_WRITEBACK_CONFLICT`（其余三字段），整批不写（无标签/回写/revision/审计）；首次 `confirm=false` 混合批次（一条可直写 + 一条需确认）也整批不写；`confirm=true` 后 `function_desc` 覆盖、其余三字段换行追加并逐行去重（`A\nB` + `B\r\nC\nC` → `A\nB\nC`）；`confirm_fields` 未包含的冲突字段仍拦截；⑤ 新 revision：有实际回写时 `force_new=True` 不复用既有 submitted（18652 占位行保持原样），新 revision `status=submitted`、`version_no=None`、`structure_json=None`、不自动批准；approve 时冻结回写后的基线内容（`structure_json` 含「新约束内容」）；回写 + 标签 + 新 revision 同事务（写标签异常回滚后字段/审计/revision 全无，且全程无 `commit`）；⑥ 双审计并存：`baseline.function.update`（before/after、`version_no` 2）与 `baseline.feature_point.update` 由 helper 自动写，另写 `incremental.match.writeback`（revision_id、model_call_count=1、writeback_written_fields、targets before/after）；function `version_no += 1`，功能点无 `version_no`；⑦ 权限：成员可写（直接服务回写成功 + `ensure_match_member_writable` 通过）、访客 403 `GUEST_NOT_ALLOWED`。
  - **变异 6/6 被捕获**：M1 关闭归一化相同去重（`if False and ...`）→ 归一化去重用例 **红**（抛 409 / 纯函数非 dedupe）；M2 冲突静默覆盖（跳过 `not confirmed` 拦截）→ function_desc/append/首次确认 3 条用例 **红**（DID NOT RAISE）；M3 直接调 `update_function` 逐条 commit → 事务回滚用例 **红**（`AssertionError` 命中禁止 commit）；M4 回写复用既有 submitted（`force_new=False`）→ 新 revision 用例 **红**（`revision_id == old_submitted.id`）；M5 新 revision `structure_json="[]"` → 新 revision 用例 **红**（`'[]' is not None`）；M6 只写单审计（改错 `incremental.match.writeback` action）→ 双审计用例 **红**（writeback 审计 0 条）；全部还原后 80 passed。
  - **红线自检**：R40（四字段只写变更字段；归一化相同去重、不同 409/needs_confirm；首次整批不写；confirm=true 覆盖/追加；force_new 新 submitted 且 `structure_json` 留空/approve 冻结；同事务；双审计并存；成员可写/访客 403；`version_no += 1`；`category` 不动；不自动批准）✓；R42（≤1 次/apply、0 变更 0 次、不重试不按行循环；四字段白名单；失败/非法整批不写且报明确错误；日志不记原响应；`model_call_count` 入 `incremental.match.writeback` 审计 JSON，R24/R28 豁免）✓；R44（模型抽取内容、代码做白名单/归一化/事务/审计兜底；注释与单测体现分工）✓；R30（5 文件，代码+测试 ≤5）✓。

### T303c · 18-B3 / 2.3 契约+e2e（AC-516；依赖 T303a；B1/M2）
- **文件（≤5）**：`app/incremental/schemas.py`、`app/incremental/match_router.py`、`scripts/check_frontend_contract.py`、`web/src/api/index.ts`、契约/集成 e2e 1 文件。
- **实现**：`POST /analyses/{analysis_id}/match-results/apply`：`ImpactReviewIn` 增可选 `confirm?: bool`（默认 false）/`confirm_fields?: string[]`（保留 `items[]`）；`ImpactReviewOut` 追加 4 个**顶层扁平字段** `writeback_written_fields: list[str]` / `writeback_conflicts: list[dict]` / `writeback_needs_confirm: list[dict]` / `writeback_model_call_count: int`（保留既有 `reviewed_count`/`skipped_missing`；冲突/待确认对象形如 `{field, existing, incoming, reason}`）；409 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED`；`web/src/api/index.ts` 的 `ImpactReviewResult` 同步 4 字段；**不碰旧 `/analyses/{id}/apply` 与 `ApplyResultOut`**；**PAIRS 37→38**（新增 1 对 `ImpactReviewOut ↔ ImpactReviewResult` 的 4 个 `writeback_*` 字段；既有对同步补字段）+ 端点 21 不变；变异：删任一 `writeback_*` 或 `confirm` 锚点→红→还原。
- **验证**：`python scripts/check_frontend_contract.py`；契约/集成 e2e（首次 409 整批不写→confirm=true 成功；抽取失败整批不写）；变异记录。
- **红线**：R25/R40/R42/R30。
- **执行记录（2026-12-29 · ✅）**：
  - **文件清单（5 文件，代码+测试 ≤5）**：`app/incremental/schemas.py`（`ImpactReviewIn` 增 `confirm: bool = False`/`confirm_fields: list[str] | None = None`；`ImpactReviewOut` 追加 4 个顶层扁平字段 `writeback_written_fields`/`writeback_conflicts`/`writeback_needs_confirm`/`writeback_model_call_count`，并用 `@model_serializer(mode="wrap")` 在未显式传任一 `writeback_*` 时省略这 4 键，保证旧 `/impact/review` 精确 body 断言零漂移）；`app/incremental/match_router.py`（`match-results/apply` 注入 `provider=Depends(get_provider)`，透传 `confirm`/`confirm_fields`，响应显式回传全 6 键；docstring 更新 409 两码）；`scripts/check_frontend_contract.py`（`EXPECTED_PAIRS = 38`，既有 `ImpactReviewOut ↔ ImpactReviewResult` 对补 4 字段 + 末尾新增 1 对同 schema↔TS 的 4 个 `writeback_*` 字段；新增 `REQUEST_FIELDS` 与请求体锚点核对）；`web/src/api/index.ts`（新增 `WritebackConflictItem`；`ImpactReviewResult` 同步 4 字段；`applyMatchResults` 增 `options?: {confirm?: boolean; confirm_fields?: string[]}` 并透传）；**新建** `tests/e2e/test_match_apply_writeback_e2e.py`（2 用例：冲突 409→confirm 成功 / 抽取失败整批不写，进程内 `ThreadingHTTPServer` 起 OpenAI 兼容 mock，临时写 e2e 库 `llm_providers` 并在用例结束还原）。旧 `/analyses/{id}/apply`、`ApplyResultOut`、`impact_router.py` 零改动。
  - **命令与结果**：`python scripts/check_frontend_contract.py` → **全部 OK（exit 0）**：PAIRS **38 对**（33 实体/响应对 + 5 分页对，`ImpactReviewOut ↔ ImpactReviewResult` 两行均「6 个字段一致」）、端点 **21 个**、请求体锚点 3 项（`ImpactReviewIn` 含 `items/confirm/confirm_fields`；前端 `applyMatchResults` 含 `confirm`/`confirm_fields`）；后端定向 `pytest tests/incremental/test_impact_review.py tests/incremental/test_match_api.py tests/incremental/test_match_apply_writeback.py -q` → **76 passed / 0 failed**；集成 e2e `scripts/run_e2e.py -- -k "test_ac_516_apply" -q --no-header -s` → **2 passed**；相关既有 e2e 回归（`test_match_solidify_apply_persists_and_409_ui or test_match_revoke_confirm_and_row_disappears_ui or test_ac_517 or test_ac_102_guest_cannot_apply_ui`）→ **5 passed**；前端 `npm run build` ✓（3236 modules，4.23s）；`npm run lint` → **33 warnings / 0 errors**（与基线一致）。
  - **AC-516（契约段）逐条证据**：① 请求契约：`ImpactReviewIn` 保留 `items[]` 并增 `confirm`（默认 false）/`confirm_fields`，契约脚本锚点核对通过；② 响应契约：`ImpactReviewOut` 保留 `reviewed_count`/`skipped_missing` 并追加 4 个顶层扁平 `writeback_*` 字段，TS `ImpactReviewResult` 同步 4 字段，两对映射 6 字段一致；③ 409 两码：`MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_CONFIRM_REQUIRED` 由 T303a 定义、路由 docstring 与 e2e 校验（首次 409 detail 含 `field/existing/incoming/reason`）；④ 首次 409 整批不写：e2e 断言无标签/无映射/无 submitted revision/无 writeback 审计/字段未改，且 mock 调用计数只 +1；⑤ `confirm=true` 重提成功：200 响应含全 6 键、`writeback_written_fields==["constraints"]`、`writeback_model_call_count==1`、constraints 归一化追加 `"旧约束\n新增约束"`、`version_no+1`、标签/映射 1、submitted revision 1、approved 仍 1（不自动批准）、`baseline.function.update` 与 `incremental.match.writeback` 双审计、mock 共 2 次且 Prompt 含四字段；⑥ 抽取失败整批不写：HTTP500 → 502 `LLM_CALL_FAILED`、非法输出 → 502 `LLM_OUTPUT_INVALID` 且不泄漏原响应，两者均无标签/无 submitted revision/字段未改/无 writeback 审计/不重试（mock 请求 1→2）。
  - **变异 3/3 被捕获**：M1 删 `ImpactReviewOut.writeback_conflicts` → 契约脚本 **红**（两处 `ImpactReviewOut ↔ ImpactReviewResult` 字段不一致，exit 1）；M2 删 `ImpactReviewIn.confirm` → **红**（`[FAIL] ImpactReviewIn 缺少请求体锚点字段：['confirm']`，exit 1）；M3 前端 apply 路径改回 `/analyses/{id}/apply` → **红**（期望 21 端点、实际 20，exit 1）；全部还原后契约脚本全绿（exit 0）、后端定向 76 绿。
  - **红线自检**：R25（契约锚点齐全：PAIRS 37→38、端点 21、请求体锚点 3 项；变异 3/3 红→还原）✓；R40（端到端首次 409 整批不写→confirm 重提成功；抽取失败整批不写；双审计/不自动批准在 e2e 复核）✓；R30（5 文件，代码+测试 ≤5）✓。

### T303b · 18-B3 / 2.3 前端（AC-516；依赖 T303c；M3）
- **文件（≤5）**：`web/src/pages/MatchAnalysisPanel.tsx` / `MatchEntityTable.tsx`（文案/确认）、`web/src/api/client.ts`（`CODE_TEXT` 加 `MATCH_WRITEBACK_CONFLICT`/`MATCH_WRITEBACK_CONFIRM_REQUIRED` 中文）+ e2e（`test_match_analysis_ui.py` / `test_match_override_ui.py`）。
- **实现**：成功提示「已应用 N 条并回写字段 X/Y…」；消费顶层扁平 `writeback_written_fields`/`writeback_conflicts`/`writeback_needs_confirm`/`writeback_model_call_count`；409/needs_confirm 展示字段/已有值/待写值并二次确认，带 `confirm=true`（可带 `confirm_fields`）重提；基线详情可见回写内容；不自动批准 revision。
- **验证**：build/lint；定向 e2e 二次确认 + 基线详情可见 + 两 409 码中文文案；截图。
- **红线**：R29/R40/R30。
- **执行记录（2026-12-30 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`（`submitApply`/`confirmWriteback`：成功提示 `已应用 N 条变更并回写字段 X（模型调用 M 次）`，消费 4 个扁平 `writeback_*`；409 `MATCH_WRITEBACK_CONFLICT`/`MATCH_WRITEBACK_CONFIRM_REQUIRED` 或响应 `writeback_conflicts`/`writeback_needs_confirm` 非空时弹二次确认 Modal，展示字段中文名/已有值/待写值/原因，确认后带 `confirm=true` + 本次冲突字段 `confirm_fields` 重提；新增 testid `match-writeback-confirm-modal`/`-ok`/`-cancel`/`conflict-item|field|existing|incoming-{i}`）；`web/src/api/client.ts`（`CODE_TEXT` 增两 409 码中文；新增 `errorDetail(error)` 取 409 `detail`）；**新建** `tests/e2e/test_match_writeback_ui.py`（3 用例，真实后端 + 本地 OpenAI 兼容 mock 服务）。`MatchEntityTable.tsx`、`api/index.ts` 未改。
  - **命令与结果**：前端 `npm run build` ✓（3236 modules）；`npm run lint` → **33 warnings / 0 errors**（与基线一致）；`python scripts/check_frontend_contract.py` → 全 OK（exit 0，PAIRS 38/端点 21 不变）；新增 e2e `run_e2e.py -- -k "writeback_ui" -q --no-header -s` → **3 passed**；相关既有 e2e 回归（`test_match_solidify_apply_persists_and_409_ui`、`test_ac_447_reviewed_banner_matches_active_labels_ui`、`test_ac_495_497_override_flow_ui`、`test_ac_502_override_revert_and_copy_distinct_ui`）→ **4 passed**。
  - **AC-516（前端段）逐条证据**：① 成功提示：e2e 断言 `.ant-message` 含 `已应用 1 条变更并回写字段 约束条件（模型调用 1 次）`（function_desc 用例为 `功能描述`）；既有 `已应用 1 条变更` 前缀保留，既有 e2e 零改断言仍绿；② 扁平字段消费：`writeback_written_fields` 映射中文展示、`writeback_conflicts`/`writeback_needs_confirm` 进入二次确认弹窗、`writeback_model_call_count` 进入成功提示；③ 409/needs_confirm 二次确认：冲突用例弹窗显示 `约束条件` / 已有值 `旧约束` / 待写值 `新约束` + 追加说明，确认前查库无标签/无映射/无新 revision/无回写审计/字段未改（mock 仅 1 次调用），点确认后带 `confirm=true`+`confirm_fields` 重提成功（mock 2 次调用），约束追加为 `旧约束\n新约束`、`version_no+1`、标签 1、映射 1、submitted revision 1、approved 仍 1、`baseline.function.update` 与 `incremental.match.writeback` 双审计；`function_desc` 用例弹窗显示 `功能描述` / 旧描述 / 新描述 + 覆盖说明，确认后覆盖为 `新描述`；④ 两 409 码中文：无 detail 的 409 走 `CODE_TEXT` 中文（`回写内容与现有内容不同，请确认后再应用` / `回写将覆盖现有内容，请确认后再应用`），页面不露原码、不弹确认框；⑤ 基线详情可见：`baseline-detail-constraints` 可见 `旧约束`+`新约束`，`baseline-detail-function-desc` 可见 `新描述` 且不含 `旧描述`；⑥ 不自动批准：e2e 全程断言 `approved` revision 数保持 1、新 revision 为 `submitted`（基线管理页「审核中」可见）。
  - **截图核对（`.screenshots/T303b/`）**：`t303b-conflict-confirm-modal`（约束冲突弹窗：字段/已有值/待写值/追加说明）、`t303b-conflict-confirm-success`（toast `已应用 1 条变更并回写字段 约束条件（模型调用 1 次）` + 行【已固化】+ 进度 1/1）、`t303b-baseline-detail-writeback`（约束条件 1 旧约束 / 2 新约束）、`t303b-overwrite-confirm-modal`（功能描述覆盖弹窗）、`t303b-overwrite-confirm-success`、`t303b-baseline-detail-function-desc`（功能描述 新描述）、`t303b-code-text-chinese`（中文兜底提示）；逐张核对无折行/错位/空白、无原码。
  - **红线自检**：R19（字段/冲突原因/两 409 码均中文展示，未知码兜底「其他字段」，不露 `constraints`/`MATCH_WRITEBACK_*` 原码）✓；R29（既有 testid 零改名、既有 e2e 文件零改动零删用例）✓；R40（409/needs_confirm 展示字段/已有值/待写值并二次确认；带 `confirm=true`+`confirm_fields` 重提；成功提示回写字段与模型调用次数；基线详情可见；不自动批准）✓；R30（3 文件，代码+测试 ≤5）✓。

### T305 · 收尾（AC-518 / AC-519）
- **内容**：真实模型在项目 5 / 新建 Matrix 项目复跑推导+增量；全量后端 + 全量 e2e + build/lint + 契约 + `0045` 新库往返 + 红线自检；回填三件套/PROGRESS/验证约定；截图。
- **范围边界**：**非 Matrix 文档（订单/支付域）泛化测试不纳入第一阶段通过条件**（P2-2 原第二阶段前置，已转 19 期承接）；不得宣称「换文档能用」。
- **验证命令**：后端全量（开工基线同口径）；e2e 全量；`npm run build`/`npm run lint`；`python scripts/check_frontend_contract.py`；迁移往返；红线自检表；真实模型记录。
- **红线**：全部 R19~R44。
- **依赖**：T295~T304 + T299a/T299b + T303a/T303c/T303b。
- **执行记录（2026-12-30 · ✅）**：
  - **开工基线发现清单外新红 → 按规则停下报告 → 用户拍板方案 A**：后端全量（clean 库串行 `var/pytest-full-18-base.xml`）**tests=3134 / passed=3133 / failed=1 / errors=0 / skipped=0**；唯一失败 `tests/incremental/test_llm_provider.py::test_ac_84_tests_never_use_real_socket`（正则 `\b(requests\.|urlopen\(|aiohttp|socket\.socket)` 命中 T303c/T303b 两个 e2e mock 的变量 `owner.requests.`，非真实 HTTP 客户端）；不在存量红清单内。未自行修，报告后按用户拍板方案 A 执行（D-10）：仅将 `tests/e2e/test_match_apply_writeback_e2e.py`、`tests/e2e/test_match_writeback_ui.py` 中 mock 变量 `requests` 改名为 `calls`（`owner.calls` / `self.calls` / `mock.calls`），零业务代码、不动守卫用例；单独提交 `1836c62`（2 文件）。
  - **文件清单**：方案 A 2 个测试文件（`1836c62`）；文档回填 `specs/18-project5-issues-closure/spec.md` / `plan.md` / `tasks.md` / `PROGRESS.md` / `specs/验证约定.md` / 新建 `specs/18-project5-issues-closure/收官总结.md`（文档不计 R30）。T305 无业务代码改动。
  - **命令与结果（方案 A 修复后）**：后端全量 `DB_DSN=...aitest_copilot_clean pytest --junitxml=var/pytest-full-18.xml` → **tests=3134 / passed=3134 / failed=0 / errors=0 / skipped=0**（串行 728.76s；新红消失；登记存量红 `ac_185` 本次通过）；e2e 全量 `run_e2e.py -- -q --no-header --junitxml=var/e2e-full-18.xml` → **tests=199 / passed=197 / failed=2 / errors=0 / skipped=0**（679.1s；2 红均在本期存量清单：`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui`；清单内 `test_ac_194_link_case_and_run_report_ui` 本次通过；**清单外新红 0**）；`npm run build` ✓（3236 modules）；`npm run lint` **33 warnings / 0 errors**（零新增）；`check_frontend_contract.py` 全 OK（**21 端点 / 38 对**）；`0045` 新库（`aitest_copilot_t305new`）：`upgrade head`→0045/V5 → `downgrade 0044`→version 4 且正文与 `0044` V4 常量逐字相等（md5 `6459d766628c9234e8298d8e8002a8cb`）→ `upgrade head`→0045/V5 **PASS**（临时库已删）。
  - **AC-518（真实模型复跑 · 项目 5 = 32533 · MiniMax-M3 provider 1058）**：推导 `baseline_derives id=458`（succeeded · 51.1s · 模板 3 **V5** · template_version 5 · 候选 65 = module 11 / function 24 / feature_point 30 · `failed_chapters=0` / `partial_failure=false` / `processed_count=18` 与旧轮 457 同）：**1.2** `function_desc` 非空 function **24/24**、feature_point **30/30**、module **11/11**（V4 旧轮为 0），`api_info` function 8 / feature_point 8 / module 5；**1.1** 本轮无坏章（`failed_chapters=0`，未触发重试；重试/跳过/部分失败由 T299a 单测与 T299b 中文映射覆盖）；**1.3** 无独立跳转功能，登录模块 4 个候选功能（1571 扫码登录 / 1572 账号密码登录 / 1575 找回密码 / 1577 二维码登录）`expected_results` 含跳转句，模块级 `expected_results` 保留非跳转句「完成手机号验证后找回登录密码。」（模型按模板规则 10 主判生效，T300 兜底本次触发 0）。增量 `incremental_analyses id=13395`（succeeded · 95.4s · 模板 38 V4 · 基线 18651 · 版本 25177 · roots 8 章 CB-03/CB-08/3.10 · 结果 24 = changed 18 / new 6 · 草稿 6 条 id 2520~2525 · `llm_run_logs 7346` provider `minax`/MiniMax-M3/template_version 4/call_count 25 = 24 实体 + 1 补全批）：**3.1** 6/6 草稿 `parent_module_name` 为空（未硬挂基线已有模块；`module_name_source` 空），符合「原文出现才复用、不确定留空」口径；**3.3** `GET /match-batches` 三批可查（13395 B3 / 13394 B2 / 13393 B1 succeeded）；B1 `match-results total=12` + `new-drafts total=15` + `scope-tree 200`，B2 10 + 3，B3 18 + 6；UI 切批次/往返由 T295 e2e 覆盖；**3.2** 实跑产出 6 条 pending 草稿（未采纳、未改基线）；采纳回执/已采纳可见由 T302 e2e 覆盖；**2.3** 真实模型回写在事务内探针（`var/_t305_writeback_probe.py`，执行后 rollback 零落库）：行 876 → 功能 22780「文件下载」，首次 `confirm=false` → 409 `MATCH_WRITEBACK_CONFLICT`（detail：`constraints`、`expected_results` 两条 `append_conflict`），带 `confirm=true + confirm_fields` 重提 → 写出 4 字段（`constraints`/`expected_results` 换行追加、`function_desc`/`api_info` 直写），`version_no` 1→2、标签 1、回写审计 1、新 revision 18653；rollback 后字段/版本/标签/审计/revision 全部恢复原值；**2.4** 库内 active 标签覆盖：`13393` **12/12**、`13394` **10/10**（与 T304 e2e 12/12、10/10 一致）；**2.2 / 2.1** 由 T296/T298/readability e2e 覆盖（全量 e2e 绿）；**非 Matrix 文档泛化不纳入第一阶段通过条件（P2-2），不得宣称「换文档能用」**。
  - **造数登记（开发库 `aitest_copilot_v2` · 项目 32533）**：`baseline_derives id=458` + 候选 65 行；`incremental_analyses id=13395` + 结果 24 行 + 候选 + 草稿 6 行（id 2520~2525，pending）+ `llm_run_logs id=7346`；**未采纳草稿、未改基线、未删任何行**；2.3 探针写入全部 rollback（库内无残留）。原始结果 `var/t305_real_result.json` / `var/t305_writeback_probe.json`。
  - **AC-519 证据**：后端全量 **3134 passed / 0 failed**；e2e 全量 **199 tests / 197 passed / 2 failed（均清单内）/ 清单外新红 0**；build ✓ / lint 33 warnings 0 errors；契约 21 端点 / 38 对（T303c 3/3 变异捕获）；`0045` 新库往返 PASS；红线 R19~R44 逐条自检通过（见收官总结 §6）；三件套 + PROGRESS + 验证约定 + 收官总结回填完成。
  - **红线自检**：R19（e2e 可读性 + T303b 两 409 码中文/未知字段兜底）✓；R20（零物理删除；真实造数只增不删、探针 rollback）✓；R22（18 期仅新增 `0045`，`0044` 及更早零改动）✓；R24/R28（语义补全 1 次/批：13395 call_count 25 = 24 实体 + 1 补全；推导 V5 不增调用 `processed_count=18`）✓；R25（21 端点 / 38 对 + 变异）✓；R29（既有 testid 零改名、改断言不删用例）✓；R30（各 Task 代码+测试 ≤5；T305 仅 2 测试文件）✓；R33/R35/R36/R37/R38/R39/R40/R41/R42/R43/R44（各 Task 单测/e2e/变异/真实运行证据见收官总结 §6）✓。

---

## 3. 变异测试清单（关键）

| 变异 | 预期 |
|---|---|
| 0045 去掉 `function_desc` 或 `api_info` 示例键 | AC-508 单测红 |
| 0045 降级不还原 V4 / 改动 V4 原句 | AC-508 单测红 |
| T299a 对 provider 异常也重试 / 连续坏仍整次抛 | AC-511/512 红 |
| T299b 不映射 `llm_output_invalid` 中文（露原码） | R19 / AC-512 红 |
| T300 把非跳转句也下沉 / 清空模块级 / 下沉到同模块外或非候选功能 | AC-513 红 |
| T301 恢复「已有模块名直接复用」/ 去掉原文校验 / 引入白名单或 `DOMAIN_ALIAS` | AC-514 红 |
| T295 只改下拉值不重载数据 | AC-506 红 |
| T296 恢复 `[type #id]` | AC-507 红 |
| T304 改回标签去重数（7/12） | AC-517 红 |
| T303a 归一化相同仍重复追加 / 不同值静默覆盖 / 直接调 `update_function` 逐条 commit / 复用 18652 / `structure_json` 非空 / 只写单审计 | AC-516 红 |
| T303c 删除任一 `writeback_*` 顶层扁平字段或 `confirm` body 锚点 / 改回错误端点 `/analyses/{id}/apply` | 契约脚本 + 变异红 |

---

## 4. 文档回填约定（每个 Task 完成时）

1. 在 tasks.md 本 Task 状态改为 `✅`，补：文件清单、实际命令与结果、AC 验收证据（含截图/库数据）、偏差/新发现。
2. 同步 spec.md 若有口径变更（需用户同意）；同步方案稿 §若需要；更新 PROGRESS.md 进度（按项目惯例）。
3. 实现 + 回填可同一提交；如需记录 commit hash，提交后 `git commit --amend` 补入同一提交。

---

## 5. 既有测试偏差登记（执行时填结果）

| # | 文件 | 原断言 | 新口径 | Task | 状态 |
|---|---|---|---|---|---|
| D-1 | `tests/incremental/test_match_semantic.py` `test_ac_494_validate_module_name_reuse_existing_or_in_document` | 已有模块名即使不在原文也复用 | 模型主判断 + 代码兜底；**仅原文出现子串匹配（`name in document_text`）**；不沿用 `DOMAIN_ALIAS`、不新建白名单/枚举；否则丢弃（新增分享类不挂「文件传输列表」流程负例） | T301 | ✅ |
| D-2 | `tests/incremental/test_match_semantic.py` `test_ac_494_prompt_contains_baseline_module_names_and_wording`、`test_ac_494_complete_details_passes_module_names_and_calls_once` | 含「优先复用基线已有模块名」 | **保留清单段、改标题与措辞**（`## 基线已有模块名（仅供参考，不强制复用）`，不再含「优先复用」）；按业务域判断、不确定/新域留空或按原文新建 | T301 | ✅ |
| D-3 | `tests/e2e/test_match_override_ui.py` | 来源列显示「建议人工确认」+「（不改判）」 | 来源=模型判定/已人工改判 + 独立提示列；无「不改判」 | T298 | ✅ |
| D-4 | `tests/e2e/test_match_analysis_ui.py`（新增 AC-517 行粒度断言）、`tests/e2e/test_match_batches_refresh_ui.py`（T295 B1 12 行共享目标用例） | 进度条 7/12 等旧口径；T295 断言「已评审 1 条」 | D2=B 行粒度：新增 12/12、10/10、撤销回落、多行同目标 e2e；T295 断言改「已评审 12 条 / 共 12 条」（改断言不删用例） | T304 | ✅ |
| D-5 | `tests/e2e/test_readability_audit_ui.py` | 未展开候选清单 | 展开后断言中文标签、无裸 ID/英文枚举 | T296 | ✅ |
| D-6 | 草稿 e2e | 采纳后空表 | 回执 + 已采纳可见（`test_match_analysis_ui` T241 采纳用例、`test_match_solidify_ui` 采纳用例改为断言回执 + 已采纳行可见 + 操作置灰；不删用例） | T302 | ✅ |
| D-7 | `tests/migrations/test_0044_templates_v4_field_split.py`（`templates_at_head_are_v4` / round-trip 末段） | head 上推导模板必须 == V4 / version 4 | `0045` 后 head 为 V5 / version 5：改为断言匹配模板仍 V4 + 推导模板保留 V4 规则段；精确 V4 由 T297 的 `downgrade 0044` 往返钉住 | T297 | ✅ |
| D-8 | `tests/baselines/test_derive.py`（坏 JSON 单章用例 / 回调用例）、`tests/baselines/test_progress.py`（stats 键集合） | 单次坏 JSON 即整次失败；失败前不调回调；stats 键集合仅 7 个 | T299a 新口径：坏 JSON 单章重试 1 次，连续两次坏且全无产出才整次失败；失败章回调 `skipped_reason=llm_output_invalid`；stats 增 `failed_chapters`/`partial_failure`（改断言不删用例，坏输入补双坏） | T299a | ✅ |
| D-9 | `tests/incremental/test_match_semantic_template.py`（AC-450 预填 / 模块名优先级用例） | 示例模块名「分享模块」「语义补全侧模块」靠基线已有模块名自动复用 | 新口径需原文出现：改用章节标题原词「接口变更」通过原文校验（改测试数据不改用例断言） | T301 | ✅ |
| D-10 | `tests/e2e/test_match_apply_writeback_e2e.py`、`tests/e2e/test_match_writeback_ui.py`（mock 变量） | mock 变量 `owner.requests` / `self.requests` / `mock.requests` 被 `test_ac_84_tests_never_use_real_socket` 正则 `\brequests\.` 误判为真实 HTTP 客户端 | 改名为 `calls`（`owner.calls` / `self.calls` / `mock.calls`），非业务代码、不删用例、不改守卫用例（T305 方案 A，提交 `1836c62`） | T305 | ✅ |

---

## 6. 第二阶段前置登记（不进入第一阶段；**2026-12-30 拍板：转 19 期承接**，`P2-1 ~ P2-3` 保留原 ID 作溯源）

| # | 前置项 | 内容/验收 | 排期归属 | 状态 |
|---|---|---|---|---|
| P2-1 | 跨章上下文给「完整功能列表（模块→功能→功能点）」vs 两次调用大模型全局归并 | **方案 A（既有）**：不只标题；仍不改调用次数（N 章=N 次，R28）；评估 prompt 预算/截断；验收：单测上下文含模块→功能→功能点 + 真实模型复跑验证泛化。**方案 B（2026-12-30 追加候选）**：第一次分章节分析（N 次）+ 第二次把第一次结果整体交模型全局归并 / 去重 / 模块层级重整（+1 次）；增加 1 次调用需 **R28 豁免 + 可复现处理**（temperature=0 / 固定 seed / 记录模型参数与输入摘要）；两方案在 **19 期方案稿**对比后拍板 | 19 期（原 18 期第二阶段） | ⬜ |
| P2-2 | T305 真实模型复跑另测一份非 Matrix 文档（订单/支付域） | 验证模型主判（跳转归属/模块归属/字段抽取）泛化，不只看 Matrix 项目 5；验收：非 Matrix 文档真实模型记录 + 人工判定表；不通过不得宣称可复用；第一阶段 T305 仅以 Matrix 项目 5/新建 Matrix 为通过条件 | 19 期（原 18 期第二阶段；可对齐 T305 复跑节点；不阻塞第一阶段收官） | ⬜ |
| P2-3 | 枚举退化（映射表/白名单/正则缩窄为兜底） | 模型判准后将 17 期同域映射表（8 条）、T300 跳转句正则、T303a 四字段白名单/抽取校验等缩窄为兜底；不扩为主逻辑；**T301 无白名单/枚举可缩窄（仅原文出现子串校验）**；记录命中/兜底比例；保留兜底单测 | 19 期（原 18 期第二阶段） | ⬜ |

> **边界声明**：第一阶段修完 10 条断点后「换文档能用」仍未达成；需 19 期承接的 P2-1 ~ P2-3 完成后才可宣称可复用。
>
> **2026-12-30 追加（转 19 期）**：项目 6/7 测试暴露 8 条 → **`19-E1 ~ 19-E8`**（原 `18-E1 ~ 18-E8`，仅期号变更；P0 = `19-E6` 回写覆盖；P1 = E1/E2/E3/E5/E7；P2 = E4/E8），只登记、只评估、不改第一阶段代码；完整证据见 `PROGRESS.md`「19 期 · 候选清单（原 18 期第二阶段）」与 `收官总结.md §8`。
