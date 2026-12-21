# 15.6 期 · 增量分析「精准比对」证据与纠错闭环 · 任务拆分（tasks）

> 配套 `spec.md`（范围与 AC-433 ~ AC-457）、`plan.md`（技术方案）。
> **执行约定**：引用 `specs/验证约定.md`（不重复展开）。铁律逐条遵守，尤其 §2 DoD、§3.5 全量命令、§3.6 迁移改写、§3.7 / §3.8 校验与丢弃类逻辑、§4 Playwright 约定。
> **15 条决策点已由用户于 2026-12-17 全部拍板**（spec §3.0.1）——执行期**不再征询**。

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 迁移 head（本期开始前） | **0040** |
| **迁移 head（当前，2026-12-19 实跑）** | **0041** ✅ —— 五库（`local-clean` / `local-v2` / `local-e2e`）**全部对齐**；`0041` 已含**唯一键修复**（见 §6.2 偏差 #1） |
| 本期目标 head | **`0041`**（一条迁移吃三组：D12；**实施期额外含唯一键修复**） |
| 任务号区间 | **T259 ~ T271 + T261.1 + T265.1 + T268.1 / T268.2 / T268.3.1 / T268.3.2 / T268.3.3**（15.5 期收尾 T258；**T261.1 是 2026-12-18 评审新增的子任务**，见 §6.1；**T265.1 是 2026-12-19 实施期新增的子任务**，见 §6.2 偏差 #1；**T268.1~T268.3 是 2026-12-20 用户拍板拆分的子任务**，见 §6.2 偏差 #14；**T268.3 再拆三提交是 2026-12-20 D15「人工调整」带来的**，见 §6.2 偏差 #16） |
| AC 区间 | **AC-433 ~ AC-458**（15.5 期收尾 AC-432；**AC-457** = 2026-12-17 Review 追加的「撤销同事务」断言；**AC-458** = 2026-12-20 用户拍板的 **D15「人工调整」**新 AC——**采纳弹窗内改 `name` / `description` / `parent_module_name` 任一个 → 实体是改后的值**） |
| 后端全量基线 | **2783 passed / 0 failed**（15.5 期收官实跑 2026-12-16，干净库 `aitest_copilot_clean`，串行 11m47s）—— **15.6 期起始基线** |
| **后端全量（当前）** | **2886 passed / 0 failed**（2026-12-21 T269 实跑，干净库串行 10m48s；= 2877 + 6 条新增用例）<br>**零红** —— **AC-454 的三条防漂移钉子已由 T269 转绿**（迁移 `0041` 的逐字副本升成含 `module_name` 的新版 → 与模块常量一致）<br>**登记的存量红** `test_ac_185_timeout_kills_the_child_process` **本轮跑绿**（**环境抖动**，不是稳定红；**`git stash` 复核过**：干净树上**同样红** → 非本期引入；**不修、不阻塞交付**）<br>**T268.1 那轮的「字段集全等」那条红已由 T268.2 修掉** ✅ |
| e2e 基线 | **144 条**（PROGRESS §4 登记：15.5 期收官 22 条 + 历史 122 条），存量红 **2 条**（`ac_31_lifecycle` / `ac_33_34_archived`）<br>**15.6 期累计新增 21 条**（T263 4 + T264 4 + T266 3 + T267 2 + **T268.3.2 6** + **T270 2**）→ **当前 165 条**（2026-12-19 `pytest tests/e2e -m e2e --collect-only` 实测；`-k "match"` 子集 **46 passed**） |
| 前端基线 | `npm run build` 零报错；`npm run lint` **33 warnings / 0 errors**，本期**零新增** |
| 契约脚本基线 | `EXPECTED_ENDPOINTS = 19`、`EXPECTED_PAIRS = 31` —— 本期改为 **20 / 32**（**端点数已在 T266 改成 20**；**字段组 32 已在 T262 改成 32**） |
| 干净库 | `aitest_copilot_clean`（全量回归必须用它） |
| e2e 库 | `aitest_copilot_e2e`（`scripts/run_e2e.py` 自动处理） |
| 已知存量红 | ① e2e `test_ac_31_lifecycle` ② e2e `test_ac_33_34_archived` ③ 后端 `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`（**stash 复核过** → 非本期引入；**不修、不阻塞交付**） |

### 0.1 本期总红线（每个 Task 都要守）

| # | 红线 | 怎么验 |
|---|---|---|
| R1 | **不新建基线写路径**（撤销只置 `cleared`，不写新标签） | `git diff | Select-String "BaselineLabel\("` 只命中既有 `apply.py` 的那处（`apply.py` 本身零改动） |
| R2 | **不新增错误码** | `git diff app/common/errors.py` 为空 |
| R3 | **不物理删除业务行**（标签 / 结论 / 草稿 / 结果行） | 全量 diff 无 `DELETE FROM`（**候选清单存档表的删除豁免**，见 R3 备注） |
| R4 | **4 张旧结果表零改动** | `git diff app/models/incremental.py` 只含**新表 + 两列** |
| R5 | **`context_text` 的语义放宽只影响新批次** | 存量行 `NULL` 的读侧容错用例通过（AC-444） |
| R6 | **候选清单「每轮一份」**（不是每行一份） | 迁移后跑一轮 → 清单表**恰好 1 行**（AC-439） |
| R7 | **`hop_confidence` 与 `graph_path` 一一对应** | 单测断言两者长度相等 + 章节 id 逐位相等（AC-442） |
| R8 | **撤销不改 `category`** | 用例断言撤销前后 `category` 全等（`changed` 仍是 `changed`） |
| R9 | **撤销写独立审计 action** | 审计表 `action='incremental.match.revoke'`（AC-438） |
| R10 | **不新增 npm 依赖** | `git diff web/package.json` 为空 |
| R11 | **既有 testid 不改名** | `git diff -U0 web/src/pages/Match*.tsx | Select-String "data-testid"` 只应出现新增行 |
| R12 | **单任务（含子任务）改动文件数 ≤ 5** | 逐提交 `git diff --stat` 核对<br>**⚠️ 实施期破例（用户拍板）**：**T265.1 改了 6 个**（0041 迁移 + 3 个模型文件 + 2 个连带测试）——因为「唯一键修复」与「T259 的 0041 三组」被**合并成一条迁移一次做完**，见 §6.2 偏差 #1。**其余 Task 均 ≤ 5**（T265 = 5 / T266 = 5 / **T264 = 4**） |
| R13 | **契约锚点同步** | `EXPECTED_PAIRS = 32`（T262）+ `EXPECTED_ENDPOINTS = 20`（**T266**）+ **`_MATCH_ANALYSIS_PATH` 正则同步扩**（T266）+ 变异测试报红 |
| R14 | **新表进 e2e 清理清单** | `cleanup_e2e_data` 含 `incremental_match_candidates`（含**孤儿行分支**——`FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效） |
| R15 | **15.5 的护栏口径零改动** | `git diff -U0 app/incremental/matcher.py` 为空（**本期 `matcher.py` 零改动**） |
| **R16** | **（D1）候选清单按 `analysis_id` 查，不按行查** | 详情接口取 `candidate_snapshot` 只走 `incremental_match_candidates.analysis_id`；用例断言「同分析下两条结果行的 `candidate_snapshot` 逐字节相同」 |
| **R17** | **（D3b）两条阈值不混用、都由后端下发** | 前端源码里**零硬编码** `0.5` / `0.7`（grep 断言，**零例外**——T264 已清掉 `?? 0.7` 兜底）；行级 Tag 读 `low_confidence_threshold`，逐跳标红读后端下发的 `path_confidence_threshold`<br>**⚠️ 实施期口径修正（T264 实测后）**：grep 断言改成**去注释 + 词边界**（`(?<![\w.])0\.[57](?![\w.])`）——原口径 `0\.5|0\.7` **会误伤** `MatchChapterTree.tsx` 的 `opacity: 0.55`（`0.5` 是 `0.55` 的子串）→ 误伤会让断言形同虚设 |
| **R18** | **`clear_label` 的既有行为逐字不变** | `git diff -U0 app/baselines/service.py` 只有 2 处 hunk（签名 + 一个 `if`）；**`skip_permission_check` 默认值必须是 `False`**（变异测试钉住） |
| **R19** | **既有测试只改 1 条** | `git diff tests/` 只含 spec §7.1 #1（`test_ac_424_changed_row_context_text_is_null`）+ 新建文件<br>**⚠️ 实施期破例（迁移的必然连带）**：实际改了 **3 条** —— ① spec §7.1 #1（D2 放宽）；② `test_new_drafts_migration.py` 的**列数断言 25 → 26**（0041 加了 `module_name_source`；该用例 docstring 明写「如果将来给它加列，这条断言转红正是想要的效果」）；③ `test_match_prompt_alignment.py` 的**硬编码 `assert current == "0040"` → 「不低于」口径**（加 0041 后必红；该文件自己在 line 184 已用 `assert_migration_at_least`）。**②③ 已补进 spec §7.1** |
| **R20** | **聚合 / 产出段 / 配置口径零改动** | `git diff app/incremental/{aggregate,apply,diffusion_config,match_config}.py` 均为空 |
| **R21** | **（P0-3）`graph_walk.py` 只允许加字段，不改算法** | `git diff -U0 app/incremental/graph_walk.py` **只有 2 处 hunk**（`hop_confidences` 字段声明 + `walk` 里那一行 append）；**`new_confidence` 计算式 / `global_visited` 剪枝 / `cycle_cut_count` 计数 / `threshold` 过滤逐行未变** |
| **R22** | **（P0-1）`context_lines` 必须在详情端点返回** | 契约脚本跑绿（`MatchEntityDetailOut` ↔ 前端 `MatchEntityDetail` 字段名一致）；AC-440 断言 `context_lines.start` / `.end` 非零 |
| **R23** | **（P0-2）`hit_line_index` 是「`raw_context` 块内行号」** | 用例断言：普通行与**表格行**各一条；**与 `context_lines.start` 不得混用**（两个坐标系不同） |
| **R24** | **（P2-6）`module_name_source` 三态** | `git diff -U0 app/baselines/new_drafts.py` **只有 `adopt_draft` 那一行**；`update_draft` **未改**；无 `user_typed` |
| **R25** | **（P1-4）契约正则含 `match-results/\{X\}/revoke`** | grep 断言正则里有这条分支（`{X}` 是**数字 id**）；**删掉它 → 脚本报红「实际 19 个」** |
| **R26** | **（P1-5）撤销端点有 `row.category` 前置校验** | AC-435（new 行 → 404 + 专属文案） |

> **R3 备注**：候选清单存档表**允许**「同 `analysis_id` 重跑前先删旧行」——
> 它是**纯派生存档**（重跑会重新生成），删旧的**不丢任何事实**。
> **其余所有表零 `DELETE FROM`**。

---

## 1. 执行约定

引用 `specs/验证约定.md`。**六条最常踩的**：

1. 后端全量**必须串行**（`-n auto` → Deadlock / SAVEPOINT 不存在）；
2. 全量命令**不加 `-q`**（`addopts` 已含 `-q`，重复会吞统计行）；
3. 改迁移必跑 `scripts/check_migrations.py`（静态）+ `scripts/check_migration.py`（结构）+ 往返；
4. **任何连库的命令先显式设 `$env:DB_DSN`**（不设 = 默认连远程库，见 §3.5 铁律四）；
5. **连库的迁移命令必须串行**（两条 `--column` 并行会撞 DDL，见 §3.6 铁律六）；
6. 判定「存量红还是本期引入」用 **`git stash` 复核**（见 §3.5 存量红判定口径）。

### 1.1 交付节奏（细颗粒度红线）

**每个 Task 完成后停下汇报并等待确认**，禁止一次性做完。每个 Task = 一个提交。

**每个 Task 完成后先回填文档、再停下汇报**（2026-12-19 固化，完整口径见 `specs/验证约定.md` §2 第 7 条）：

1. **回填 `tasks.md`（缺一不可）**：§5 验证记录表填实跑数字（passed / failed / 迁移往返 / 契约锚点）；§6 实施偏差表写本 Task 偏差（**没有就写「无」**）；改了迁移 head / 任务区间 / 契约锚点 → 同步改 §0；本 Task 标题旁加「**已完成**（commit hash）」。
2. **看情况更新 `spec.md`（只做事实修正）**：改了既有测试断言 → §7.1 补一条；改了 AC 内容 → §7.3 改对应 AC；决策点落地口径变了 → §3.0.1 补「落地要点」。**不做**：AC 编号重排、决策点重写（规格变更，要用户拍板）。
3. **看情况更新 `plan.md`（只做事实修正）**：产生新变异测试 → §5 变异表补一行；技术决策实现方式变了 → §2 对应小节改。
4. **不做**（留给 T271）：`PROGRESS.md`、收官总结、三件套的整体结构重排。

**汇报固定项**：每个 Task 的完成汇报必须带一行
「**已回填 tasks.md / spec.md / plan.md**」（未涉及的后两份写「未涉及」并说明原因）。

### 1.2 提交范围纪律

只提交**本次 Task 改动的文件**；工作区里属于其他任务或用户手写的未提交文件
（`PROGRESS.md` 与 15.5 期的 `收官总结.md` 除外——T271 专管）一律留在工作区。

### 1.3 前台验证约定（本期涉及 5 个前端 Task）

**三层验证，缺一不可**：

| 层 | 做什么 | 落在哪 |
|---|---|---|
| ① e2e 用例 | 断言写进 `tests/e2e/test_match_evidence_ui.py`（T263 / T264 / T265 / T266 / T267 共用，但**各自独立函数**） | 随各 Task 逐步长出来 |
| ② 一次性截图核对 | 起环境跑完整链路，**逐张看截图** | `.screenshots/<任务号>/`，文件名含 AC 编号 |
| ③ 红线专项 | 行高 ≤ 40px、表头单行、`scrollWidth > clientWidth` 无横向溢出、两个按钮不合并、词汇零残留 | 每个前端 Task 的「实跑核对点」 |

**② 的执行方式**：

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py --keep -k "match_evidence"
# 端点：后端 8001 / 前端 5174；先过 dev_check.py --expect-db e2e
```

**造数登记**：会写库的验证先造隔离数据，**立即登记**「项目 ID / 批次 ID / 用途」并告知用户。

**收尾清场**：`incremental_match_candidates` **必须**加进 `cleanup_e2e_data`
（**含孤儿行分支**——15 期实测 `FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效，漏加 → 孤儿行）。

---

## 2. 任务拆分

### T259 · 迁移 `0041`（新表 + 两列 + 注释放宽 + 草稿一列 + 模板播种）

> **✅ 已完成（2026-12-19，迁移部分 commit `519b522` · 用例部分 commit `e9327d5`）**。
> **⚠️ 实施状态说明**：本 Task 的**迁移部分已提前完成**，
> 但**不是在 T259 里做的**——因为 T265 的撤销端点撞上了结果行唯一键的
> **存量缺陷**（撤销归档一行时，若该分析此前已有同实体名的 archived 行
> → 撞 1062 → 撤销直接 500），**必须先修键**。
> **用户拍板**：`0041 = 唯一键修复 + 本 Task 原定的三组`，**一次做完**。
> → 迁移实际执行单元是 **T265.1**（见 §6.2 偏差 #1）；
> **用例部分**（`test_match_evidence.py` 迁移段，AC-454 / AC-455 / AC-456）
> 于 T267 之后补齐（commit `e9327d5`，含 1 条口径偏差见 §6.2 偏差 #7）。

**前置**：无（纯迁移，可最先做）。
**产出**

| 文件 | 动作 |
|---|---|
| `migrations/versions/0041_match_evidence_and_remedy.py` | **新建**：① 新表 `incremental_match_candidates`（`uk_imatchcand_analysis` 唯一索引 + `fk_imatchcand_analysis` FK CASCADE）；② `incremental_match_results` 加 `hop_confidence` JSON + `hit_line_index` INT UNSIGNED；③ `MODIFY COLUMN context_text`（**重复三属性**：`existing_type=MEDIUMTEXT` / `nullable=True` / `comment=…`）；④ `baseline_new_drafts` 加 `module_name_source` VARCHAR(16)（**不加 CHECK**，D9；**三态** `ai_suggested` / `confirmed` / NULL，**评审修订 P2-6**）；⑤ 播种模板「增量分析·语义补全·防呆」（`task_type='incremental'`，**不改 CHECK**，D11），正文 = `MATCH_SEMANTIC_SYSTEM_PROMPT` 的**逐字副本**（首行保留 `[MATCH_SEMANTIC]` 前缀）；**⑥ 修 `uk_imatchresults_unique`（加 `id` 列）—— 实施期新增，见 §6.2 偏差 #1** |
| `app/models/incremental.py` | 改：加 `IncrementalMatchCandidate` 模型；`IncrementalMatchResult` 加两列；**唯一键加 `id` 列**（实施期新增） |
| `app/models/baseline_new_drafts.py` | 改：加 `module_name_source` 列 |
| `app/models/__init__.py` | 改：登记 `IncrementalMatchCandidate`（**实施期新增**——该文件 docstring 明写「新增模型后必须在本文件 import，否则 autogenerate 检测不到」） |
| `tests/incremental/test_match_evidence.py` | **新建**（迁移部分）：AC-454 / AC-455 / AC-456 |

**验证命令**

```powershell
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade 0040
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\check_migration.py --table incremental_match_candidates
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_match_results.hop_confidence
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_match_results.hit_line_index
.\.venv\Scripts\python.exe scripts\check_migration.py --column baseline_new_drafts.module_name_source
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_evidence.py -k "migration" --junitxml=var/pytest-t259.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 静态检查 | `check_migrations.py` **0 ERROR**（WARN 全是存量，0041 零新增） |
| 往返 | `upgrade head` → head=`0041` + 新表存在 + 两列存在 + 模板存在；`downgrade 0040` → **新表 / 两列 / 草稿列消失、模板行停用（`status='disabled'`）**，**但草稿行、结果行、批次行一个不少**（AC-455）；再 `upgrade head` 回来 |
| 结构零漂移 | 4 条 `check_migration.py` 全部「[ OK ] 与 ORM 一致（无漂移）」 |
| 模板正文零漂移 | 模板 `system_prompt` 与 `MATCH_SEMANTIC_SYSTEM_PROMPT` **逐字一致**（AC-454）+ `version_no=1` + 首行以 `[MATCH_SEMANTIC]` 开头 |
| 注释 | `context_text` 的注释已是「所有类别都写」的新口径 |
| ORM 一致 | 新表 / 两列 / 草稿列的 ORM 定义与迁移**逐字对齐**（`check_migration.py` 已覆盖） |
| **唯一键（实施期新增）** | `uk_imatchresults_unique` = **(analysis_id, entity_type, entity_name, status, id)** 五列 —— 实测 `SHOW INDEX` 逐列确认；`check_migration.py --name incremental_match_results.uk_imatchresults_unique` **零漂移**；`downgrade` 会**先删多余的 archived 行**（本期唯一的破坏性操作，与 `0034` 同款 precedent） |

---

### T260 · 候选清单装配与落库（每轮一份）

> **✅ 已完成（2026-12-19，代码 commit `af50afa` · 清场清单 commit `a592a74`）**。
> **⚠️ 与原计划的两处偏差**：① `app/models/incremental.py` **零改动**（模型早在
> T265.1 就加好了）；② **多改了 1 个文件 `tests/e2e/support.py`**（R14 的清场
> 清单**提前做**——本 Task 开始写这张表的数据，清场就该跟上，不能等到 T263）。

**前置**：T259。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/match_context.py` | 改：新增 `serialize_candidates(candidates) -> str`（**手写 9 个字段**，不 `asdict`——见 plan §2.2.2）；**`app/incremental/match_prompt.py` 零改动**（字段已齐，无需新导入） |
| `app/incremental/service.py` | 改：`execute_match_run` 里装配完 `candidates` 后**落一行**到 `incremental_match_candidates`（**重跑时先删同 `analysis_id` 的旧行**，只删存档行；与结果行**同一事务**） |
| `app/models/incremental.py` | **零改动**（模型在 T265.1 已加全） |
| `tests/incremental/test_match_evidence.py` | 改：AC-439 的落库部分（4 条用例） |
| `tests/e2e/support.py` | 改（**实施期提前**）：`cleanup_e2e_data` 加 `incremental_match_candidates`（含**孤儿行分支**，R14） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_evidence.py -k "candidate" --junitxml=var/pytest-t260.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "match" --junitxml=var/pytest-match.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **恰好 1 行** | 跑一轮匹配 → 清单表 `COUNT(*) == 1`（R6 / AC-439） |
| 候选数一致 | `candidate_count` == `len(candidates)` == payload 数组长度 |
| 字段齐全 | payload 每条含 **9 个字段**（`target_type` / `target_id` / `name` / `description` / `function_name` / `module_name` / `source_chapter` / `is_entry` / `is_ops_side`） |
| **与 Prompt 同源** | payload 的 `name` / `description` 与 `match_prompt._render_candidate` 渲染的**逐字一致**（同一份 `MatchCandidate` 装配出来） |
| 重跑不撞键 | 同一 `analysis_id` **跑两次** → 清单表仍 **1 行**（不是 2 行、不是报错） |
| 存储量 | payload 约 16KB 量级（80 候选），**不是** 8000 条副本 |
| **零候选也留一行** | 本轮没有基线实体 → 清单表仍 **1 行**（`candidate_count=0`、payload=`[]`）——「这一轮看到的清单是空的」也要留痕 |

---

### T261.1 · 引擎层：逐跳置信度（**评审修订 P0-3 新增的子任务**）

> **✅ 已完成（2026-12-19，commit `3769a69`）**。
> **⚠️ 与原计划的三处偏差**（见 §6.2 偏差 #9）：
> ① **逐跳值的算法位置改了**——原计划是「`walk` 里只加一行
> `new_hop_confidences = hop_confidences + (new_confidence,)`」，
> 实改为**在 `WalkPath` 构造时由边链推导**（`_cumulative_confidences`）；
> ② **逐跳数组**比 `graph_path` **多一格**——链里**含根**，所以根那一跳
> 也要有一格（`confidence=1.0`，还没走边），这样 `hops[i].chapter_id`
> 才能与 `graph_path[i]` **逐位相等**（AC-442）；
> ③ **多改了 1 个文件 `tests/incremental/test_match_scope.py`**（原计划只列
> `test_graph_walk.py`）——`hops_for` 的「与链对齐 / 上游翻转 / `None` 语义」
> 属**落库侧口径**，要有用例钉住 → 实际改 **4 个文件**（≤ 5）。

**前置**：无（纯引擎层，**不连库**）。
**为什么拆出来**：P0-3 拍板要改 `graph_walk.py`——若并进 T261，
那个 Task 会有 **6 个文件**（match_context / match_prompt / match_scope / graph_walk / service / 既有测试）
→ **破 R12「单任务 ≤ 5 文件」**。拆成两个 Task 后各自 ≤ 4 个文件。

**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/graph_walk.py` | 改（**加法式**）：`WalkPath` 加 `hop_confidences: tuple[Decimal, ...] = ()`（**带默认值放末尾** → 既有构造点零改动）+ 新增纯函数 `_cumulative_confidences(chain)`（由边链推导累计连乘值，末位恰等于既有 `path_confidence`）；`walk` 里**只在 `WalkPath(...)` 构造处加一行**。**BFS / 断环 / 连乘 / 剪枝零改动**（Z6 / Z21） |
| `app/incremental/match_scope.py` | 改：`ScopeExpansion` 加 `downstream_hops` / `upstream_hops` + `hops_for(chapter_id)`（每跳带 `chapter_id` / `confidence`（累计连乘值）/ `direction`）；`_merge_best` **多合并一个结构**，**不改遍历逻辑** |
| `tests/incremental/test_graph_walk.py` | 改：AC-442 引擎侧 7 条（长度 / 末位 / 首值 / 累计语义 / NULL 边 / 单跳 / 默认空元组） |
| `tests/incremental/test_match_scope.py` | 改（**实施期新增**）：`hops_for` 4 条（下游逐位对齐 / 上游翻转 / 根与未命中返回 `None` / 降级返回 `None`） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_graph_walk.py --junitxml=var/pytest-t2611.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "walk or scope" --junitxml=var/pytest-walk.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **逐跳长度** | `len(path.hop_confidences) == path.hops` |
| **末位 == 既有连乘值** | `path.hop_confidences[-1] == path.path_confidence`（**既有语义不变**） |
| **首值 == 首边置信度** | `path.hop_confidences[0] == path.chain[0].confidence` |
| **算法零改动** | `git diff -U0 app/incremental/graph_walk.py` **只有 2 处 hunk**（字段声明 + 一行 append）；`new_confidence` 的计算式 / `global_visited` 剪枝 / `cycle_cut_count` 计数 / `threshold` 过滤**逐行未变**（Z21） |
| **既有用例零改动** | `test_graph_walk.py` 的既有断言**全绿**（新字段带默认值，不影响既有构造点） |
| **变异测试** | `hop_confidences` 少一个元素 → 上面第 1 条红；`hop_confidences` 末位算错 → 第 2 条红 |
| **逐跳与链逐位对齐** | `hops_for(chapter_id)` 的 `chapter_id` 序列 == `path_for(chapter_id)` 的章节序列（**含根**那一格）——AC-442 的落库侧前提 |
| **上游方向正确** | 上游链是「引用方 → 根」，逐跳明细**一起翻**（引用方那端 = 整条链的连乘值，根那端 = `1.0`） |
| **未命中返回 `None`** | 根自己 / 未命中章节 / 降级（无图快照）→ `hops_for` 返回 `None`（**不是空元组**——空元组会被落库侧当成「有扩散但 0 跳」） |

---

### T261 · 结果行落库（`context_text` 放宽 + `hit_line_index` + `hop_confidence`）

> **✅ 已完成（2026-12-19，commit `bfad858`）**。
> **⚠️ 与原计划的两处偏差**（见 §6.2 偏差 #10）：
> ① **`build_context` 没有改成 4 元组**——新增 `build_context_detail`
> （返回 4 元组），`build_context` **保留为兼容层**（仍返回 3 元组）：
> 它是 15.5 期（T254）的既有接口，既有测试按 3 元组解包，
> 改签名会让**既有测试全红**（R19「既有测试只改 1 条」）；
> **命中行号仍只有一处算法**（`build_context_detail` 内部算，
> 两个入口共用它，不复制公式）；
> ② **`hit_line_index` 定位不到时落 `NULL`**（原计划说返回 `0`）——
> `0` 不是合法的「块内行号」，会让前端去高亮**第 0 行**；
> 内部仍用 `0` 表示「定位不到」，**落库前转 `NULL`**。

**前置**：T259 + **T261.1**（逐跳值来自 `WalkPath.hop_confidences`）。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/match_context.py` | 改：**新增 `build_context_detail`** 返回 `(text, start, end, hit_index)`——**`hit_index` = 命中行在 `raw_context` 块内的 1-based 行号**（**评审修订 P0-2：不是原文行号**；函数内部构造 `parts` 时**顺手记下**命中行的段号 → **统一公式，表格行无需特判**；被 `CONTEXT_MAX_LENGTH` 截断时返回 `0`）；**`build_context` 改为兼容层**（仍返回 3 元组，既有调用方零改动） |
| `app/incremental/match_prompt.py` | 改：`RequirementEntity` 加 `hit_line_index: int = 0`（**带默认值放末尾** → 既有构造点零改动） |
| `app/incremental/service.py` | 改：`context_text` 写入放宽到**所有类别**（AI 两段对 changed/affected 恒空）；落 `hit_line_index`（定位不到 → `NULL`）/ `hop_confidence`（逐跳值取自 `scope.hops_for`，无扩散 → `NULL`） |
| `tests/incremental/test_match_noise_and_context.py` | **改 1 条**：`test_ac_424_changed_row_context_text_is_null` → 断言 `changed` 行 `context_text` **非空**且 `ai_status=='skipped'`（**spec §7.1 #1，汇报里必须说明**） |
| `tests/incremental/test_match_evidence.py` | 改：AC-440 ~ AC-443 的落库部分（新增 11 条） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_noise_and_context.py --junitxml=var/pytest-t261a.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_evidence.py -k "context or hop" --junitxml=var/pytest-t261.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "match" --junitxml=var/pytest-match.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **放宽生效** | `changed` / `affected` 行的 `context_text` **非空**、`raw_context` 有 ±3 行原文、`ai_description==''`、`ai_status=='skipped'` |
| `new` 行不变 | `new` 行信封**仍是 5 个字段**（`raw_context` / `context_lines` / `ai_description` / `ai_status` / `ai_model`） |
| **命中行（块内行号）** | `hit_line_index` 指向 **`raw_context` 块内**的**那一行**（普通行与**表格行**各一条用例——表格行表头被挪到最前，**偏移与普通行不同**，正是 P0-2 要钉的） |
| **两个坐标系不混** | `context_lines.start/end` = **原文**窗口范围；`hit_line_index` = **块内**行号——**用例分别断言两者**（防止后人用 `context_lines` 去高亮） |
| **逐位对应** | `len(hop_confidence) == len(graph_path)` 且 `hop_confidence[i].chapter_id == graph_path[i]`（R7 / AC-442） |
| 无扩散 | `graph_path` 为 `None` 时 `hop_confidence` **也是 `None`**（不是 `[]`，AC-443） |
| 方向正确 | 逐跳的 `direction` 与链的方向一致（`downstream` 根→章 / `upstream` 引用方→根） |
| **定位不到 → `NULL`** | 命中行被 `CONTEXT_MAX_LENGTH` 截断掉 → `hit_line_index` 落 **`NULL`**（不是 `0`——`0` 不是合法行号，会让前端去高亮「第 0 行」） |

---

### T262 · 详情端点加 5 个字段 + 契约脚本同步

> **✅ 已完成（2026-12-19，commit `ad29a2f`）**。
> **⚠️ 与原计划的两处偏差**（见 §6.2 偏差 #11）：
> ① **字段组 +1 的来源不同**：原计划写「`MatchEntityDetailOut` 加 5 个字段
> → 字段组 +1」——**说法有误**（那一组只是**多 5 个字段名**，**组数不变**）；
> 真正让 31 → 32 的是**新增 `MatchRevokeOut` ↔ `MatchRevokeResult` 这一对**
> （T265 加了后端 schema、T266 加了前端接口，**T262 补配**）；
> ② **`MatchRevokeOut` 在 T265 就已存在**（本 Task 只是**补进契约脚本的 PAIRS**），
> 不再新增。

**前置**：T260 + T261。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/schemas.py` | 改：`MatchEntityDetailOut` 加 `candidate_snapshot` / `hit_line_index` / `hop_confidence` / `path_confidence_threshold` / **`context_lines`**（**评审修订 P0-1：此前根本没返回——本期必须补上**）；`MatchRevokeOut` **T265 已加**（本 Task 零改动） |
| `app/incremental/service.py` | 改：`_match_context_fields` **加解 `context_lines`**（从 `context_text` 信封解出 `{start, end}`；**坏信封时给 `None`，不 500**）+ `get_match_result` 取清单（**按 `analysis_id` 查**，R16）+ 下发 `path_confidence_threshold`（按 `hop_confidence[i].direction` 取对应方向的闸② 实际值） |
| `scripts/check_frontend_contract.py` | 改：`EXPECTED_PAIRS` 31 → **32**（**新增 `MatchRevokeOut` ↔ `MatchRevokeResult` 一对**；`MatchEntityDetailOut` 那组同步点名 5 个新字段）。**端点数本 Task 不动**（仍 20——T266 已改成 20） |
| `web/src/api/index.ts` | 改：`MatchEntityDetail` 加 **5** 个字段 + 新增 `MatchCandidateSnapshotItem` / `MatchHopConfidence` 类型 |
| `tests/incremental/test_match_evidence.py` | 改：AC-440 ~ AC-444（新增 6 条） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_evidence.py -k "detail" --junitxml=var/pytest-t262.xml
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 字段返回 | 详情响应含 **5** 个新字段，类型正确（`hop_confidence` 可为 `None`） |
| **`context_lines` 返回** | `context_lines` **非空且有 `start` / `end`**（**P0-1：此前根本没返回**）；**坏信封时给 `None` 且不 500**（读侧容错） |
| **同源 join** | 同分析的**两条**结果行的 `candidate_snapshot` **逐字节相同**（R16） |
| 阈值下发 | `path_confidence_threshold` = 该行方向的闸② 实际值（下游 `None` 或配置值；上游 `0.50`）；**不是** `0.70` |
| 契约脚本 | **20 端点 / 32 字段组**全绿（端点数 T266 已改成 20；**字段组 32 在本 Task 落地**） |
| **变异测试** | ① 前端多一个字段 → 脚本报红「`MatchEntityDetailOut` ↔ `MatchEntityDetail` 字段不一致」；② **`_match_context_fields` 不解 `context_lines`** → **AC-440 红** + 契约脚本报红 |

> **⚠️ 本 Task 只加「读」字段**；revoke 端点本身在 T265、前端调用在 T266。
> **契约脚本核对的是「前端调用的端点在后端存在」**——
> 前端还没调 revoke（那是 T266），端点集合**仍是 19**。
> **→ 本 Task 的锚点：端点仍 19，字段组 31 → 32。**
> **端点数 19 → 20 与 `_MATCH_ANALYSIS_PATH` 正则的扩，放到 T266**（前端真正调用的那一刻）。
>
> **⚠️ 实跑注记**：T262 实施时（2026-12-19）**T266 已经完成**，
> 所以端点数**已经是 20**、正则**已经扩过**——本 Task 的锚点变成
> 「**端点 20（不动）/ 字段组 31 → 32**」。

---

### T263 · 前端：抽屉③段重做（原文高亮 + 候选清单折叠/高亮）

> **✅ 已完成（2026-12-19，commit `870274f` + `ee46126`）**。
> **⚠️ 与原计划的三处偏差**（见 §6.2 偏差 #12）：
> ① e2e 文件**独立成文件** `tests/e2e/test_match_context_drawer_ui.py`
> （**不是**合入 `test_match_evidence_ui.py`——那个文件是 T267 的，
> 合并会覆盖别人的用例；各 Task 独立文件不合并，**与 T266 同一处置**）；
> ② `seed_match_results` **扩了三列**（`context_text` / `hit_line_index` /
> `hop_confidence`）——原计划只写「新增 `seed_match_candidates(...)`」，
> 但**命中行高亮必须有原文块**才能测；
> ③ 空态断言改**逐字相等**（`to_have_text`）——`to_contain_text` 挡不住
> 「文案后面多几个字」的假绿（变异测试实测）。

**前置**：T262。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchTraceDrawer.tsx` | 改：③段加「需求侧原文」块（`match-trace-context-raw`）+ **命中行高亮**（`match-trace-context-hit-line`，**用 `hit_line_index`（块内行号），不用 `context_lines.start`**——P0-1 / P0-2）+ 候选清单折叠区（`match-trace-candidates-toggle` / `match-trace-candidate-count` / `match-trace-candidate-{type}-{id}`，命中的那条加 `match-trace-candidate-hit`）；**空态**：无原文 → 「无上下文（该批次之前的结果）」；无清单 → 「本批无候选清单存档」 |
| `web/src/api/index.ts` | 改（若 T262 未改全）：类型补齐 |
| `tests/e2e/test_match_context_drawer_ui.py` | **新建**（原计划写的是 `test_match_evidence_ui.py`，见上方偏差 ①）：4 条用例 —— 命中行高亮（普通行）/ 命中行高亮（表格行）/ 候选清单折叠 + 命中高亮 / 空态 |
| `tests/e2e/support.py` | 改：新增 `seed_match_candidates(...)` 造数helper + 新表进清理清单（R14）+ `seed_match_results` 扩三列（见上方偏差 ②） |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "match_evidence and candidate"
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 项目 → 增量分析（精准比对）→ 主表点【详情】→ 看③段 |
| 截图 | `.screenshots/T263/`（`ac445-*.png`） |
| 断言哪几处 | ① ③段出现「需求侧原文」块且**命中行有高亮背景**（不是整段高亮；**高亮的是块内第 `hit_line_index` 行**）；② 候选清单**默认折叠**、显示「模型这一轮看到的候选清单（N 条）· 展开」；③ 点展开 → 候选逐条列出、**匹配到的那条高亮**；④ 抽屉**不溢出**（`scrollWidth <= clientWidth`）；⑤ 存量批次（无清单）→ 显示「本批无候选清单存档」**且不白屏**；⑥ **表格行**的命中行高亮在**正确的那一行**（表头被挪到最前，偏移不同——P0-2） |

---

### T264 · 前端：抽屉④段逐跳置信度（阈值后端下发）

> **✅ 已完成（2026-12-19，commit `396537c`）**。
> **⚠️ 与原计划的三处偏差**（见 §6.2 偏差 #13）：
> ① e2e 文件**独立成文件** `tests/e2e/test_match_hop_confidence_ui.py`
> （**不是**原计划写的 `test_match_evidence_ui.py`——那个是 T267 的；
> **各 Task 独立文件不合并**，与 T266 / T263 同一处置）；
> ② **多改 1 个文件 `MatchEntityTable.tsx`**（原计划只写「去掉 `?? 0.7` 兜底」，
> 但兜底去掉后 `lowConfidenceThreshold` 的类型必须是 `number | undefined`
> ——否则 TypeScript 编译不过）；
> ③ **R17 的 grep 断言口径改成「去注释 + 词边界」**——
> 原计划写的 `Select-String -Pattern "0\.5|0\.7"` **会误伤**
> `MatchChapterTree.tsx` 的 `opacity: 0.55`（见 §6.2 偏差 #13 的说明）。

**前置**：T262。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchTraceDrawer.tsx` | 改：④段每个 Tag 后挂置信度（`match-trace-hop-confidence-{index}`）；低于 `path_confidence_threshold` 的跳**标红**；阈值 `None` → **一律不标红** |
| `web/src/pages/MatchAnalysisPanel.tsx` | 改：**去掉 `?? 0.7` 兜底**（R17 的 grep 断言要**零例外**——tree 没加载时主表本来就没数据） |
| `web/src/pages/MatchEntityTable.tsx` | 改（偏差 ②）：`lowConfidenceThreshold` 改 `number | undefined`；**阈值未下发时一律不标红** |
| `web/src/api/index.ts` | 改（若 T262 未改全）：类型补齐 —— **本 Task 零改动**（T262 已补全 `MatchHopConfidence`） |
| `tests/e2e/test_match_hop_confidence_ui.py` | **新建**（原计划写的是 `test_match_evidence_ui.py`，见上方偏差 ①）：4 条用例 —— 逐跳显示 + 低跳标红 + 行级 Tag 分离 / 阈值 `None` 不标红 / 存量批次无逐跳明细 / **R17 前端零硬编码阈值** |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "ac_446"
# R17 的 grep 断言（零例外，**口径见偏差 #13**）：
#   去注释 + 词边界 → `0.55` 不误伤、注释里的 0.70 不算硬编码
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 项目 → 增量分析 → 主表点【详情】→ 看④段 |
| 截图 | `.screenshots/T264/`（`ac446-*.png`） |
| 断言哪几处 | ① 每个跳的 Tag 后有置信度数值；② 低置信的跳**标红**（与行级 Tag 的红色**不是同一个**）；③ **阈值 `None` 时全部不标红**；④ **行级「⚠ 待人工确认」Tag 的阈值与逐跳阈值不是同一个数**（0.70 vs 0.50） |

---

### T265 · 后端：撤销端点（+ 审计 + 幂等）

> **✅ 已完成（2026-12-19，commit `6997979`）**。
> **⚠️ 与原计划的一处偏差**：原写「前置：无（不依赖 0041）」——
> **实际上它依赖 0041 的唯一键修复**（撤销归档一行会撞原四列键 → 1062）。
> → 拆出 **T265.1**（唯一键修复 + 0041 三组一次做完），见 §6.2 偏差 #1 / #2。

**前置**：**无**（不依赖 0041）——**建议提到最前面做**，「用户有撤销入口」最早能兑现。
**产出**

| 文件 | 动作 |
|---|---|
| `app/baselines/service.py` | 改：`clear_label` 加 `skip_permission_check: bool = False`（**默认 `False`** → 既有行为逐字不变）；**只加这一个参数 + 一个 `if`**（R18） |
| `app/incremental/service.py` | 改：新增 `revoke_match_result(...)`（校验顺序见 plan §2.1.3，**含 P1-5 的 `row.category` 前置校验**）+ 独立审计 `incremental.match.revoke` |
| `app/incremental/match_router.py` | 改：新增 `POST .../match-results/{result_id}/revoke` |
| `app/incremental/schemas.py` | 改：`MatchRevokeOut` |
| `tests/incremental/test_match_revoke_api.py` | **新建**：AC-433 ~ AC-438 + **AC-457**（同事务断言） |

> **⚠️ 契约脚本本 Task 不动**（锚点仍 **19 / 32**）：
> 契约脚本核对的是「**前端调用的端点**在端存在」——
> 前端还没调 revoke（那是 T266），脚本**不会**因为后端多一个端点而报红。
> **端点数 19 → 20 与 `_MATCH_ANALYSIS_PATH` 正则的扩，放到 T266**（前端真正调用的那一刻）。

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_revoke_api.py --junitxml=var/pytest-t265.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "match or revoke" --junitxml=var/pytest-match.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **标签失效** | `baseline_labels.status == 'cleared'` + `clear_reason == 'misjudged'` |
| **映射行仍在** | `incremental_labels` 行**未被删**（AC-433 / plan §5.3 选项 i） |
| **行归档** | `incremental_match_results.status == 'archived'` |
| **`category` 不变** | 撤销前后**逐字相等**（`changed` 仍是 `changed`）——**R8** |
| **幂等** | 第二次调用 → **409 `LABEL_ALREADY_CLEARED`**（不是 200、不是 500） |
| **权限** | 访客 403 / 非成员 403 / 归档项目 409 / 不属于本分析 404；**普通成员可撤销** |
| **审计** | `action == 'incremental.match.revoke'`；`before_data` 含 `category` / `matched_target_*` / `confidence` / `reasons` / `guard_note`；`after_data` 含 `cleared` / `archived` |
| **无映射** | 该行没有可撤销的映射 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND` |
| **new 类前置校验** | **P1-5**：传一条 `category='new'` 的结果行 → **404** + 文案「该行是新增类（new），不在主表，无可撤销的『受影响』映射」（**不是**「映射不存在」的错误文案） |
| **同事务** | **AC-457**：撤销返回后**标签 `cleared` 与行 `archived` 同时可见**——**不存在「标签清了但行还 active」的中间态**（靠「先归档 → 再 `clear_label`」的顺序，两者进 `clear_label` 内部那一次 `session.commit()`） |
| **两条审计都在** | 撤销成功后 `baseline.label.clear`（`clear_label` 自带）与 `incremental.match.revoke`（本端点写）**两条都在** |
| **变异测试** | ① 撤销时改 `category` → AC-433 红；② 删映射行 → AC-433 红；③ 审计 action 改掉 → AC-438 红；④ `skip_permission_check` 默认改 `True` → 权限用例红；⑤ **把归档挪到 `clear_label` 之后** → AC-457 红（模拟中间态：标签已清、行还 active）；⑥ **去掉 `row.category` 前置校验** → 「new 类前置校验」那条红 |

---

### T266 · 前端：主表【撤销】按钮 + 二次确认

> **✅ 已完成（2026-12-19，commit `8a40c47`）**。
> **⚠️ 与原计划的两处偏差**：
> ① e2e 文件名：原写 `tests/e2e/test_match_evidence_ui.py` → **实际新建
> `tests/e2e/test_match_revoke_ui.py`**（`test_match_evidence_ui.py` 留给
> T263 / T264 / T267 共用，**各 Task 各自新建独立文件**不合并）；
> ② 「累加视图下【撤销】不可用」的**守卫单一出处**——原设计里面板层
> 「不传 `onRevoke`」+ 表格层 `!readOnly` 是**双重防御**，
> **变异测试实测**：去掉表格层的 `!readOnly` 而调用方仍然不传 → **用例全绿，钉不住**
> → 收敛成**只看 `readOnly`**（见 §6.2 偏差 #4）。

**前置**：T265。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchEntityTable.tsx` | 改：操作列加【撤销】按钮（`match-entity-revoke-{row.id}`）；**操作列宽从 90px 加宽到 150px**（防表头折行；`ACTION_COLUMN_WIDTH` 常量 + `TABLE_TOTAL_WIDTH` 同步） |
| `web/src/pages/MatchAnalysisPanel.tsx` | 改：接撤销回调 + **二次确认弹窗**（默认原因 `misjudged`）+ 成功后提示「已撤销 1 条」+ 刷新主表；**409 `LABEL_ALREADY_CLEARED` 单独提示「该行已被撤销过了」** |
| `web/src/api/index.ts` | 改：`revokeMatchResult` + `MatchRevokeResult` 类型 |
| `scripts/check_frontend_contract.py` | 改：`EXPECTED_ENDPOINTS` 19 → **20**；**`_MATCH_ANALYSIS_PATH` 正则加 `match-results/\{X\}/revoke` 分支**（前端开始调它了 → 端点集合从 19 变 20；**正则不同步扩则前后端都漏收 → 假绿**）。**⚠️ 评审修订 P1-4：`{X}` 是数字 id，不是字面量 `revoke`——写成 `match-results/revoke` 匹配不到！** |
| `tests/e2e/test_match_revoke_ui.py` | **新建**（原计划写的是 `test_match_evidence_ui.py`，见上方偏差 ①）：3 条用例 —— 撤销全链路 / 累加视图不可用 / **红线专项**（行高 + 表头 + 横向溢出） |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "match_revoke"
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 项目 → 增量分析 → 主表某行点【撤销】→ 二次确认弹窗 → 确认 |
| 截图 | `.screenshots/T266/`（`test_match_revoke_*-t266-*.png`，**文件名按用例名而非 `ac437-*`**——一条用例截多张，用例名更能区分） |
| 断言哪几处 | ① 操作列出现【撤销】（**与【应用变更】位置分离、文案不同**）；② 二次确认弹窗**默认原因 = 误判**、列出实体名与匹配到的基线；③ **取消不撤销**（标签仍在、行仍在）；④ 确认后**该行消失** + 提示「已撤销 1 条」；⑤ **行高 ≤ 40px、表头单行**（15 期 T239 实测踩过：操作列变宽会压折表头）；⑥ 累加视图下**【撤销】不可用**（只读） |

**契约脚本专项核对（P1-4）**

| 项 | 判据 |
|---|---|
| **正则形态** | `_MATCH_ANALYSIS_PATH` **必须含 `match-results/\{X\}/revoke` 分支**——**`{X}` 是数字 id**（路径是 `analyses/{X}/match-results/{X}/revoke`），**写成 `match-results/revoke` 匹配不到 → 前后端都漏收 → 假绿** |
| 端点数 | `EXPECTED_ENDPOINTS == 20`，脚本输出「期望解析出 20 个端点，实际 20 个」 |
| **变异测试** | 把正则里的 `match-results/\{X\}/revoke` 分支**删掉** → 脚本报红「期望解析出 20 个端点，实际 19 个」（**假绿防护必须真的会红**） |

---

### T267 · 前端：「已评审」展示（顶部提示条 + 行级 Tag）

> **✅ 已完成（2026-12-19，commit `3bb2f26`）**。
> **⚠️ 与原计划的两处偏差**：
> ① 多改了 1 个文件 **`web/src/pages/matchMeta.ts`**（新增纯函数
> `reviewedTargetKey`——面板建集合 / 表格查成员**共用同一口径**，
> 各写一份分隔符就会静默不匹配）→ 实际改动 **4 个文件**（仍 ≤ 5）；
> ② 提示条文案按 **spec §6.6 + 用户口径**「本轮已评审 N 条 / 共 M 条」
> （原 T267 断言行写的「已固化到基线 N 条 / 本轮判定 M 条」已改，见 §6.2 偏差 #6）。

**前置**：**无**（零新端点）。
**产出**

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchAnalysisPanel.tsx` | 改：接 `listAppliedLabels`（`listAppliedLabels` 早已定义、本期才接线）→ 批次视图主表顶部提示条（`match-reviewed-banner`）「本轮已评审 N 条 / 共 M 条」+ 进度条（N = `status === 'active'` 条数，M = `rows.length`）；切批次 / 撤销 / 应用变更后刷新；**累加视图不显示**（D8） |
| `web/src/pages/MatchEntityTable.tsx` | 改：行级【已固化】Tag（`match-entity-reviewed-{row.id}`）——按 `(target_type, target_id)` 匹配 active 标签；`reviewedKeys` 空集合时不渲染 |
| `web/src/pages/matchMeta.ts` | 改（**实施期新增**）：`reviewedTargetKey(targetType, targetId)` 纯函数（任一侧建集合 / 查成员）；`web/src/api/index.ts` **未改**（`AppliedLabel` / `listAppliedLabels` 既有类型够用） |
| `tests/e2e/test_match_evidence_ui.py` | **新建**：AC-447（提示条 + 行级 Tag + 撤销/固化后不刷新即回落 + 行高红线）/ AC-448（累加视图不显示） |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "match_evidence and reviewed"
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| 前台路径 | 登录 `admin` → 项目 → 增量分析 → 看主表顶部 + 行级 Tag |
| 截图 | `.screenshots/T267/`（`ac447-*.png` / `ac448-*.png`） |
| 断言哪几处 | ① 顶部提示条显示「本轮已评审 **N** 条 / 共 **M** 条」（N = active 条数、M = 主表行数），**数字与 `applied-labels` 一致**；② 已固化的行有【已固化】Tag（撤销后 Tag 消失、重新固化后出现——**不刷新页面**）；③ **切到累加视图 → 提示条与行级 Tag 都消失**（D8）；④ **只有一条统计条**（15.5 T250 踩过「两条统计条自相矛盾」）；⑤ 行高仍 ≤ 40px |

---

### T268 · 后端：F-1 的 `module_name` 顺带返回 + `module_name_source` 状态机

> **✅ 已完成（2026-12-21）· 拆成五个子提交**（用户拍板，**不破 R12「≤ 5 文件」**）：
> **T268.1 / T268.2** = F-1 的后端 + 契约；**T268.3.1 / T268.3.2 / T268.3.3** = D15「人工调整」的后端 / 前端 / e2e。
>
> | 子任务 | 文件数 | 内容 | 状态 |
> |---|---|---|---|
> | **T268.1** | **5** | `match_semantic.py` + `service.py` + `new_drafts.py` + `schemas.py` + 新测试 | ✅ **已完成**（2026-12-20，commit `de0fd36`） |
> | **T268.2** | **5** | `impact_router.py`（2 处 payload 装配）+ `new_drafts.py`（1 处列表装配）+ `api/index.ts` + `check_frontend_contract.py` + `test_impact_api.py` | ✅ **已完成**（2026-12-20，commit `a11ffc3`） |
> | **T268.3.1** | **3** | **（D15 · 人工调整）后端**：`adopt_draft` 加 `name` / `description` 覆盖参数 + `NewDraftAdoptIn` 加字段 + 端点透传 | ✅ **已完成**（2026-12-20，commit `7c1d5f5`） |
> | **T268.3.2** | **3** | **（D15）前端**：`MatchDraftAdoptModal.tsx`（新建）+ `MatchNewDraftPanel.tsx` + `api/index.ts` | ✅ **已完成**（2026-12-21，commit `26a9aac`） |
> | **T268.3.3** | **2** | **（D15）e2e**：新建 `tests/e2e/test_match_manual_adjust_ui.py` + `tests/e2e/support.py`（若需要） | ✅ **已由 T268.3.2 一并完成**（2026-12-21，commit `26a9aac`——**前端 Task 不做 e2e 就没法验自己**，见 §6.2 偏差 #18 ⑤） |
>
> **⚠️ T268.3 拆三个提交的原因（2026-12-20 用户拍板 · D15）**：
> 原计划 T268.3 是 **1 个文件**（纯前端 UI）——**D15「人工调整」把它扩到了「后端加覆盖参数 + 前端弹窗 + e2e」**，
> 若并成一个 Task 会是 **6 个文件** → **破 R12「≤ 5」** → 拆成**T268.3.1（3）/ T268.3.2（2）/ T268.3.3（2）**，**三个各 ≤ 5 ✅**。
> **依赖**：**T268.3.1 → T268.3.2 → T268.3.3**（**严格串行**——
> 后端没加参数，前端传了也白传；前端没做弹窗，e2e 无从断言）。
>
> **T268.1 的三处连带**（**T268.2 一并处理**）：
> ① **契约脚本会红**（后端 `NewDraftOut` 加了字段 → 前端 `NewDraft` 接口没有）→
>    动 `api/index.ts` + `check_frontend_contract.py`（**字段组数不变，仍是 32**——同一对里多一个字段名）；
> ② **草稿的 payload 装配点 3 处**（`new_drafts.py:141` 列表 / `impact_router.py` 的 PATCH / SKIP）→
>    `module_name_source` **三处都要透出**，否则列表接口返回不了这个字段；
>    **⚠️ 实施期修正**：原写「4 处」——**实际是 3 处**（列表 / PATCH / SKIP），
>    第 4 处 `NewDraftOut(**item)` 是**列表装配点的下游**（同一份 dict），不重复计；
> ③ **AC-454 的防漂移钉子必红**（模块常量改了 → 与迁移 `0041` 的逐字副本不再一致）→
>    **由 T269 修**（把「加 `module_name` 后的正文」升版迁进 `prompt_templates`）。
>
> **T268.2 的一处新增（比原计划多 1 个文件）**：原计划只动 `impact_router.py` /
> `api/index.ts` / `check_frontend_contract.py`（3 个）——**实施期发现还要动
> `new_drafts.py`**（列表的 dict 装配在**那里**，不在 `impact_router.py`）
> → **实际 5 个文件**（含 `test_impact_api.py` 的断言更新 + 2 条新用例），
> **仍是 5，≤ 5 ✅**。

**前置**：T259（草稿列 `module_name_source`，已随 T265.1 的 0041 落地）。
**⚠️ 依赖方向更正（2026-12-20）**：原写「前置：T259 + **T269**」——**方向是反的**。
本 Task **不依赖 T269**；**恰恰相反，是 `T269` 依赖本 Task**——
`T269`（G-2）迁表的是**本 Task 改过的 Prompt 正文**（输出契约加 `module_name`）。
→ 正确顺序 **`T268 → T269`**（见 §3 依赖图）。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/match_semantic.py` | 改：输出契约加 `module_name`；新增 `complete_details(...)` 返回 `dict[int, dict]`（`{"description":…, "module_name":…}`）；**`complete_descriptions` 变成薄包装**（返回 `{k: v["description"]}`）→ **既有 10 条用例零改动** |
| `app/incremental/service.py` | 改：把 `module_name` 落进草稿的 `parent_module_name` + `module_name_source='ai_suggested'`；取值优先级 `module_name` > `target_module_name` > `None` |
| `app/baselines/new_drafts.py` | 改：**`adopt_draft` 加一行** `draft.module_name_source = 'confirmed'`（**评审修订 P2-6：`update_draft` 零改动**——它本来就不处理 `parent_module_name`，**不需要**「拒绝改已 confirmed 的模块名」逻辑，那是在防一个不存在的漏洞） |
| `app/incremental/schemas.py` | 改：`NewDraftOut` 加 `module_name_source` |
| `tests/incremental/test_match_semantic_template.py` | 改：AC-450 / AC-451 / AC-452 |

**（D15 · 人工调整 · T268.3 的三个子提交）**

| 子任务 | 产出文件 | 动作 |
|---|---|---|
| **T268.3.1**<br>（后端 · 3 个文件） | `app/baselines/new_drafts.py` | **`adopt_draft` 加覆盖参数** `name` / `description`（**默认 `None` = 不覆盖**）→ **一路传到** `_adopt_function` / `_adopt_feature_point` / `_adopt_process_scenario` 三条路径（**`update_draft` 零改动**——Z16 / N11 / R24 只锁它） |
| | `app/incremental/schemas.py` | `NewDraftAdoptIn` 加 `name` / `description` （**默认 `None`** → 既有调用零改动） |
| | `app/incremental/impact_router.py` | 采纳端点把两个字段透传给 `adopt_draft` |
| **T268.3.2**<br>（前端 · 2 个文件） | `web/src/pages/MatchNewDraftPanel.tsx` | 采纳弹窗：**三个可改字段**（`name` / `description` / `parent_module_name`）+ 「AI 推导」灰字（**告诉用户「这是模型推的，可以改」**）+ 确认 / 取消 |
| | `web/src/api/index.ts` | `adoptNewDraft` 的 body 类型加 `name` / `description` |
| **T268.3.3**<br>（e2e · 2 个文件） | `tests/e2e/test_match_manual_adjust_ui.py` | **新建**：AC-458（改任一字段 → 实体是改后的值）+ 「三个都没改 → 实体仍是草稿行的值」 |
| | `tests/e2e/support.py` | 改（若需要）：造带 `module_name_source` 的草稿 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_semantic_template.py --junitxml=var/pytest-t268.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_semantic.py --junitxml=var/pytest-t268b.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **不增加调用次数** | 语义补全仍**每批 1 次调用**（与 15.5 T256.2 一致） |
| `ai_suggested` | 草稿行的 `module_name_source == 'ai_suggested'` 且 `parent_module_name` 被预填 |
| **`null`** | 模型没给出模块名 → `module_name_source` 为 `None`（**三态之第三态**，P2-6） |
| `confirmed` | 采纳后 `module_name_source == 'confirmed'`（AC-451）——**采纳时用户选了 / 输入了模块名** |
| **三态，无 `user_typed`** | **P2-6**：状态机只有 `null` / `ai_suggested` / `confirmed`；**采纳时无法区分「选的」还是「输入的」**（草稿行本就**没有模块名编辑能力**） |
| **`update_draft` 零改动** | **P2-6**：`git diff -U0 app/baselines/new_drafts.py` **只有 `adopt_draft` 里那一行**；`update_draft` **未改** |
| 既有用例 | `test_match_semantic.py` **零改动通过**（薄包装保证） |
| **变异测试** | ① 不写 `confirmed` → AC-451 红；② 采纳后仍写 `ai_suggested` → AC-452 红 |

---

### T269 · 后端：G-2 语义补全 Prompt 进模板表

> **✅ 已完成（2026-12-21，commit `575de9e`）**。
> **AC-454 的三条防漂移钉子转绿**（自 T268.1 起一直红着——模块常量加了
> `module_name` → 与迁移 `0041` 的逐字副本不再一致）。
> **⚠️ 与原计划的三处偏差**（详见 §6.2 偏差 #19）：
> ① **改的是迁移 `0041`，不是新增 `0042`**——本期**尚未收官** → 改 0041
> 等于「把这一期的迁移一次做对」；
> ② **改完迁移文件不会自动改库**（`0041` 已跑过）→ **手工同步了四个库**的
> 模板正文；
> ③ **读侧放在 `service.py` 而不是 `match_semantic.py`**——`complete_details`
> 是**纯函数**（既有 10 条用例零改动靠的就是这一点）→ **不能给它加必填的
> `session` 参数**。

**前置**：T259（模板播种，已随 T265.1 的 0041 落地）+ **T268**（F-1 改过的 Prompt 正文）。
**⚠️ 依赖方向更正（2026-12-20）**：原写「前置：T259」——**漏了 T268**。
本 Task 迁表的是 **`T268` 改过的 Prompt 正文**（输出契约加 `module_name`）→
**必须 T268 先做完**（见 §3 依赖图）。
**产出**

| 文件 | 动作 |
|---|---|
| `app/incremental/match_semantic.py` | 改：新增 `load_semantic_template(session)`（读 `prompt_templates`；**缺失 / 停用 → 回落模块常量 + warning，不抛**）；`complete_details` 的 `system_prompt` 参数默认 `None` → 从 DB 取 |
| `app/incremental/service.py` | 改：`execute_match_run` 调 `load_semantic_template` 并传下去 |
| `tests/incremental/test_match_semantic_template.py` | 改：AC-453 + 降级用例 |
| `tests/incremental/test_match_semantic.py` | 改（或零改动）：若 `complete_descriptions` 的默认 `system_prompt` 改成 `None` → **既有直接传参的用例不受影响**；**默认调用的用例**（如 `test_ac_426_*`）走**降级路径** → 必须实跑确认 |
| **（实施期实际）** | `migrations/versions/0041_match_evidence_and_remedy.py` **逐字副本升版**（改 0041，不新增 0042——本期尚未收官）+ `app/incremental/match_semantic.py`（`load_semantic_template`）+ `app/incremental/service.py`（读库传下去）+ `tests/incremental/test_match_semantic_template.py`（+6 条）= **4 个文件** ≤ 5 ✅ |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_semantic_template.py --junitxml=var/pytest-t269.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_semantic.py --junitxml=var/pytest-t269b.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **改表即生效** | 把库里的模板 `system_prompt` 改一个字 → 跑匹配 → 补全用的是**改后的**（AC-453） |
| **降级不抛** | 模板缺失 / `status='disabled'` → **回落模块常量** + warning，匹配**正常跑完**（不 500） |
| 前缀不漂 | 模板正文首行仍是 `[MATCH_SEMANTIC] …` → **Mock 仍分流到语义补全分支**（`test_semantic_prefix_parity_with_mock` 绿） |
| 留痕不变 | 补全调用的 `call_count` **不变**（仍是「匹配 N 次 + 补全 1 次」） |
| **`test_ac_426` 仍绿** | `complete_descriptions` 的 `system_prompt` 默认从常量改成 `None`（运行时从 DB 读）→ 测试里没建模板 → 走**降级路径**（回落模块常量）→ **`test_ac_426_*` 必须仍绿**。**若红：修降级路径，不改用例**（`tests/incremental/test_match_semantic.py` 零改动） |
| **变异测试** | ① 模板缺失时抛异常 → 降级用例红；② 模板正文与常量不一致 → AC-454 红 |

---

### T270 · 14-L3：CSV 跨页 e2e 补强（**纯测试**）

> **✅ 已完成（2026-12-21，commit `ceeb78b`）**。
> **产品代码零改动**（`git diff web/src/ app/` 为空）——本期唯一的**纯测试**任务。
> **两条断言都落地**：① **后端分页语义**（`page_size=10` → 第 1 页 10 条 / 第 2 页 1 条 / `total=11` / 两页 id 不重叠）；② **导出不丢行**（表头逐字 + **表头 + 11 行数据** + 实体名集合全等）。
> **⚠️ 实施期的一处口径澄清**（plan §2.9 已写，实施时确认）：新链路前端一次拉 `page_size: 200`（**没有分页 UI**）→ 11 条**一次就拿完了** → **「跨页」在新链路的准确含义是「后端分页语义」+「导出的是前端拿到的那一份」**——**这两条合起来才覆盖 14-L3 的原意**。

**前置**：无（零产品代码改动）。
**产出**

| 文件 | 动作 |
|---|---|
| `tests/e2e/test_match_csv_paging_ui.py` | **新建**：AC-449 的**两条断言**（见下） |
| `tests/e2e/support.py` | 改（若需要）：批量造 11 条结果行的 helper |
| `tests/e2e/test_incremental_legacy_migrated_ui.py` | **零改动**（旧的 AC-363 用例保留——它验的是「只含当前主表的行」） |
| **（实施期实际）** | **只新建 `tests/e2e/test_match_csv_paging_ui.py`（2 条用例）**= **1 个文件** ≤ 5 ✅；**`tests/e2e/support.py` 零改动**（`seed_match_results` 已有批量造数能力，**够用**）；**产品代码零改动**（`git diff web/src/ app/` 为空） |

**两条断言（plan §2.9）**

| # | 断言 | 为什么 |
|---|---|---|
| ① **后端分页语义** | `GET .../match-results?page=1&page_size=10` → 10 条；`page=2` → 1 条；`total == 11` | **真触发分页**（旧用例只造 1~2 条，**分页根本没触发**——这正是 14-L3 登记的坑） |
| ② **导出不丢行** | 主表 11 条 → 导出 CSV **11 行数据**（表头 + 11） | 证明「导出的是全量筛选结果，不受分页影响」 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "match_csv_paging"
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 分页真触发 | 断言里 `page=2` **真的返回了 1 条**（不是空） |
| CSV 行数 | 表头 + **11** 行数据 |
| 表头逐字 | 与既有用例的 9 列表头**逐字一致**（CSV 表头零改动） |
| **产品代码零改动** | `git diff web/src/` 为空（本期唯一的**纯测试**任务） |

---

### T271 · 收尾：全量回归 + 真实文档重跑 + PROGRESS + 收官总结

> **✅ 已完成（2026-12-21）**。本期最后一个 Task。
> **产出**：`PROGRESS.md` 回填（§2 / §3 / §3.0 / §4 / 「下期规划 / 技术债」）+ **新建 `specs/15.6-evidence-and-remedy/收官总结.md`**（8 节，照抄 15.5 期格式）+ `specs/验证约定.md` 无改动（本期新铁律已在 T268.3.1 / T268.3.2 / T269 期间落定）。
> **两条「真实链路上不成立」的存量事实**由本 Task 的真实文档重跑挖出 → 登记到 §6.2 偏差 #20 + `PROGRESS.md`「下期规划 / 技术债」。

**前置**：以上全部。
**产出**

| 文件 | 动作 |
|---|---|
| `PROGRESS.md` | 改：登记 15.6 期收官状态、迁移 head `0041`、后端/e2e 条数、契约锚点 20/32、**本期做掉的遗留项**（15-L1 / 15-L2 / 14-L1 / 14-L3 / 14-L4 / F-1 / G-2） |
| `specs/15.6-evidence-and-remedy/收官总结.md` | **新建**（8 节，格式照抄 15.5 期） |
| `var/` 下的临时脚本 | 一次性脚本（gitignored，不进版本库） |

**验证命令**

```powershell
# 1) 后端全量（**串行**、干净库）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x=[xml](Get-Content var\pytest-full.xml -Raw); "tests="+$x.testsuites.testsuite.tests+" failures="+$x.testsuites.testsuite.failures

# 2) e2e 全量（**串行**——并行会互删 `e2e-` 项目）
.\.venv\Scripts\python.exe scripts\run_e2e.py

# 3) 前端三段
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# 4) 五库 head 对齐（**逐库串行**）
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| 后端全量 | **failures ≤ 3**（3 条已登记存量红）；出现**第 4 条** = 本期引入，必须修 |
| e2e 全量 | **failures ≤ 2**（2 条已登记存量红） |
| 契约脚本 | **20 端点 / 32 字段组**全绿 |
| lint | **33 warnings / 0 errors**（**零新增**） |
| 五库 head | `local-clean` / `local-v2` / `local-e2e` / `remote-v2` / `remote-test` 全部 = **0041** |
| 真实文档重跑 | 跑一遍真实文档 → 抽屉③段有原文 + 候选清单、④段有逐跳置信度；**撤销一个「受影响」→ 行消失、标签失效** |
| 清场 | `cleanup_e2e_data` 跑完 → `incremental_match_candidates` 计数为 **0**（**含孤儿行**） |

---

## 3. 任务依赖

```
【链一 · 撤销闭环】
  T265.1（0041 迁移 + 唯一键修复）→ T265（撤销端点）→ T266（前端撤销）

【链二 · 证据落库 → 读侧 → 前端】
  T265.1 → T260（候选清单落库）→ T262（详情端点 + 契约）
  T265.1 → T261.1（引擎层逐跳）→ T261（结果行落库）→ T262
  T262 → T263（③段）
  T262 → T264（④段）

【链三 · 迁移用例】
  T265.1 → T259（补 test_match_evidence.py 的迁移用例）
          （0041 迁移本体已由 T265.1 接手 → T259 缩为「只补迁移用例」）

【链四 · F-1 + G-2】
  T265.1 → T268（F-1：module_name + module_name_source 三态）→ T269（G-2：Prompt 进模板表）
          （T269 迁表的是 T268 改过的 Prompt 正文 → 顺序不可颠倒）

【链五 · 人工调整（D15 · 2026-12-20）】
  T268.2 → T268.3.1（后端：adopt_draft 加覆盖参数）
          → T268.3.2（前端：采纳弹窗 + 三个可改字段）
          → T268.3.3（e2e：AC-458）
          （**严格串行**：后端没加参数，前端传了也白传；
            前端没做弹窗，e2e 无从断言）

【零依赖 · 可任意插空】
  T267（已评审展示）
  T270（CSV 跨页 · 纯测试）

【收尾】
  T271（收尾：全量回归 + 真实文档重跑 + PROGRESS + 收官总结）→ 依赖以上全部
```

> **图例**：`A → B` 表示「**A 先于 B**」（A 是 B 的前置）。
> 本图**只画依赖**；各 Task 的完成状态看 **§2 里 Task 标题旁的「✅ 已完成」标注**。
>
> **⚠️ 实施期的依赖变化（2026-12-19）**：原图里 `T265` 是「独立、最先做」，
> **实际它依赖 0041 的唯一键修复**（见 §6.2 偏差 #1 / #2）→
> 改为 **`T265.1 → T265 → T266`** 一条链。
> 相应地，`T259` 的**迁移部分**已被 T265.1 做完（T259 只剩补测试用例）。
>
> **⚠️ F-1 / G-2 的箭头方向已更正（2026-12-20）**：原图把 `T268 ── T269` 画成
> 无向的一横、`T269` 还**出现了两次**，且图下的说明写成了 `T269 → T268`——
> **方向是反的**。正确依赖是 **`T268 → T269`**：
> `T269`（G-2）迁表的是 **`T268` 改过的 Prompt 正文**（输出契约加 `module_name`），
> **T268 必须先做**（见 tasks §2 T268「前置」行）。

- **已完成的链**：`T265.1 → T265 → T266`（撤销闭环）、`T265.1 → T260 → T262 → T263 / T264`、
  `T265.1 → T261.1 → T261 → T262`、`T265.1 → T259`、`T267`（零依赖）。
- **不可并行（顺序不可颠倒）**：
  - `T265.1 → T265 → T266`（0041 唯一键 → 撤销端点 → 前端）；
  - `T261.1 → T261 → T262`（引擎 → 落库 → 读侧）、`T260 → T262`（落库 → 读侧）；
  - **`T268 → T269`**（F-1 的 Prompt 正文 → G-2 迁表）。
- **可并行**：`T260` / `T261.1` / `T268` 三条链**互不依赖**（都只依赖 0041 存在）；
  `T270` 零依赖（纯测试）可任意插空。
- **实际执行顺序**：`T265.1 → T265 → T266` → `T267` → `T259` → `T260` → `T261.1` → `T261` → `T262` → `T263` → `T264` → **`T268 → T269`** → `T270` → `T271`（**`T268 → T269` 的顺序不可颠倒**已由实施期实证：T269 迁表的是 T268 改过的 Prompt 正文）。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | **不新建基线写路径** | `git diff | Select-String "BaselineLabel\("` 不新增命中（`apply.py` 零改动） |
| 2 | **不新增错误码** | `git diff app/common/errors.py` 为空 |
| 3 | **不物理删除业务行** | 全量 diff 无 `DELETE FROM`（候选清单存档表豁免，R3 备注） |
| 4 | **4 张旧结果表零改动** | `git diff app/models/incremental.py` 只含新表 + 两列 |
| 5 | **`context_text` 放宽只影响新批次** | AC-444 用例通过 |
| 6 | **候选清单每轮一份** | AC-439（清单表恰好 1 行） |
| 7 | **`hop_confidence` 与 `graph_path` 一一对应** | AC-442（长度相等 + 逐位相等） |
| 8 | **撤销不改 `category`** | AC-433 / R8 |
| 9 | **撤销写独立审计 action** | AC-438 |
| 10 | **不新增 npm 依赖** | `git diff web/package.json` 为空 |
| 11 | **既有 testid 不改名** | `git diff -U0 web/src/pages/Match*.tsx | Select-String "data-testid"` 只出现新增行 |
| 12 | **单任务改动文件数 ≤ 5** | 逐提交 `git diff --stat`；**⚠️ 实施期破例（用户拍板）**：T265.1 = **6 个**（0041 迁移 + 3 个模型文件 + 2 个连带测试，见 §6.2 偏差 #1）；其余 Task 均 ≤ 5（T265 = 5 / T266 = 5 / **T264 = 4**） |
| 13 | **契约锚点同步** | **32 字段组**（T262）+ **20 端点**与 `_MATCH_ANALYSIS_PATH` 正则同步扩（T266）+ 变异测试报红 |
| 14 | **新表进 e2e 清理清单** | `cleanup_e2e_data` 含 `incremental_match_candidates`（含孤儿行分支） |
| 15 | **`matcher.py` 零改动** | `git diff -U0 app/incremental/matcher.py` 为空 |
| 16 | **（D1）候选清单按 `analysis_id` 查** | 用例断言「同分析下两条结果行的 `candidate_snapshot` 逐字节相同」 |
| 17 | **（D3b）两条阈值不混用、都由后端下发** | grep 零命中（前端 `web/src` 全部源码，**去注释 + 词边界**——`0.55` 不误伤）；行级读 `low_confidence_threshold`、逐跳读 `path_confidence_threshold` |
| 18 | **`clear_label` 既有行为逐字不变** | `git diff -U0 app/baselines/service.py` 只有 2 处 hunk；`skip_permission_check` 默认 `False`（变异测试钉住） |
| 19 | **既有测试只改 1 条** | `git diff tests/` 只含 spec §7.1 #1 + 新建文件；**⚠️ 实施期破例（迁移的必然连带）**：实际改了 **3 条**（spec §7.1 #1 + #3 的两条：`test_new_drafts_migration` 列数 25→26、`test_match_prompt_alignment` head 改「不低于」），见 §6.2 偏差 #5 |
| 20 | **聚合 / 产出段 / 配置口径零改动** | `git diff app/incremental/{aggregate,apply,diffusion_config,match_config}.py` 均为空 |
| 21 | **撤销与【应用变更】位置 / 文案分离** | 前台截图核对（两个按钮不合并、不同名、不同位置） |
| 22 | **新表不进任何基线写路径** | `git diff app/incremental/apply.py app/baselines/new_drafts.py` 中**无** `IncrementalMatchCandidate` 引用（除 T268 的 `module_name_source` 逻辑） |
| 23 | **（P0-3）`graph_walk.py` 只允许加字段，不改算法** | `git diff -U0 app/incremental/graph_walk.py` **只有 2 处 hunk**；`new_confidence` 计算式 / `global_visited` 剪枝 / `cycle_cut_count` 计数 / `threshold` 过滤**逐行未变** |
| 24 | **（P0-1）`context_lines` 在详情端点返回** | 契约脚本跑绿 + AC-440（`context_lines.start` / `.end` 非零） |
| 25 | **（P0-2）`hit_line_index` 是「块内行号」** | 普通行 + **表格行**各一条用例；**与 `context_lines.start` 不混用** |
| 26 | **（P2-6）`module_name_source` 三态** | `git diff -U0 app/baselines/new_drafts.py` **只有 `adopt_draft` 那一行**；`update_draft` **未改**；无 `user_typed` |
| 27 | **（P1-4）契约正则含 `match-results/\{X\}/revoke`** | grep 断言正则里有这条分支（`{X}` 是**数字 id**）；**删掉它 → 脚本报红「实际 19 个」** |
| 28 | **（P1-5）撤销端点有 `row.category` 前置校验** | AC-435（new 行 → 404 + 专属文案） |
| 29 | **（实施期新增）唯一键含 `id` 列** | `uk_imatchresults_unique` = `(analysis_id, entity_type, entity_name, status, id)` 五列（`SHOW INDEX` 逐列核对）；**变异：去掉 `id` → 撤销/第三次重跑撞 1062 用例红**（`test_revoke_after_rerun_does_not_conflict` / `test_third_rerun_does_not_conflict` / `test_unique_key_includes_id`，见 §6.2 偏差 #1） |

---

## 5. 验证记录

> 每完成一个 Task 填一行；**前台部分必须写清「截图落哪、看了哪几处、看到了什么」**——只写「e2e 通过」不算。

| 任务 | 命令 | 真实数字 | 前台截图 / 核对结论 |
|---|---|---|---|
| **T259**（迁移 0041 用例补全）<br>迁移 `519b522` / 用例 `e9327d5` | `pytest tests/incremental/test_match_evidence.py --junitxml=var/pytest-t259.xml`<br>定向回归（evidence + prompt_alignment + new_drafts_migration + revoke_api）<br>后端全量（干净库串行） | 新用例 **11 passed**（AC-454 ×5 / AC-455 ×1 / AC-456 ×5）<br>定向回归 **71 passed**<br>后端全量 **2821 passed / 0 failed**（10m35s）<br>**变异测试 3/3 全部被捕获**：① 迁移里 `MATCH_SEMANTIC_SYSTEM_PROMPT` 副本改一字（200→201 字）→ AC-454 防漂移红 ② downgrade 加一行删草稿行 → AC-455 红（草稿行计数 0）③ ORM 删 `hit_line_index` 列 → AC-456 `check_migration.py` 报漂移红 | **无前台改动**（纯测试）。**AC-455 是真跑往返**（子进程 `downgrade 0040` → `upgrade head`，铁律八）；往返后库回到 head **0041**；downgrade 后模板为 `status='disabled'`（停用非物理删，见 §6.2 偏差 #7） |
| **T260**（候选清单落库）<br>代码 `af50afa` / 清场 `a592a74` | `pytest tests/incremental/test_match_evidence.py --junitxml=var/pytest-t260.xml`<br>`pytest tests/incremental -k "match" --junitxml=var/pytest-match.xml`<br>后端全量（干净库串行） | 本文件 **15 passed**（T259 的 11 + T260 的 4）<br>增量回归 `-k "match"` **463 passed**（零回归）<br>后端全量 **2824 passed / 1 failed**（14m15s；那 1 条 = 登记的存量红 `ac_185`，T259 那轮跑绿过 → **环境抖动**，非本期引入）<br>**变异测试 4/4 全部被捕获**：① 不落库 → AC-439「恰好 1 行」红（0 行）② 重跑不删旧行 → 撞 `uk_imatchcand_analysis` 1062 红 ③ payload 多一个字段 → 「字段集漂移」红 ④ `candidate_count` 写错 → 「候选数一致」红 | **无前台改动**（纯后端落库）。实测：跑一轮 → 清单表**恰好 1 行**；`candidate_count` == `len(candidates)` == payload 长度；每条 payload **恰好 9 个字段**；payload 的 `name` / `description` 与 `MatchCandidate` **逐字一致**、且与 `match_prompt._render_candidate` 渲染的行**同源**；**重跑同一分析仍 1 行**（候选数 +1 跟着变，不是追加、不是 1062）；**零候选也留 1 行**（`candidate_count=0`、payload=`[]`）；payload 字节数 ≤ 400 × 候选数（**不是成千条副本**）。**R3 豁免核对**：`git diff` 里的 `delete(` 只命中 `IncrementalMatchCandidate`（候选清单存档表）**一处**，业务表零删除 |
| **T261.1**（引擎层逐跳置信度）<br>commit `3769a69` | `pytest tests/incremental/test_graph_walk.py tests/incremental/test_match_scope.py --junitxml=var/pytest-t2611.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t2611.xml`<br>后端全量（干净库串行） | 定向 **66 passed**（新增 11 条：引擎 7 + scope 4）<br>增量全量 **1354 passed**（零回归）<br>后端全量 **2835 passed / 1 failed**（10m46s；那 1 条 = 登记的存量红 `ac_185`，**环境抖动**，非本期引入）<br>**变异测试 3/3 全部被捕获**：① `hop_confidences` 少一个元素 → 长度红 ② 末位取**单边**置信度 → 「末位 == `path_confidence`」红 ③ 上游逐跳明细**不跟着链一起翻** → 「逐位对齐」红（`[10,20,30] != [30,20,10]`） | **无前台改动**（纯引擎层，不连库）。**R21 / Z21 逐行核对**：`git diff -U0 app/incremental/graph_walk.py` 只有 **2 处 hunk**（`hop_confidences` 字段声明 + `WalkPath(...)` 构造处一行 `hop_confidences=_cumulative_confidences(new_chain)`）——`new_confidence` 计算式 / `global_visited` 剪枝 / `cycle_cut_count` 计数 / `threshold` 过滤**逐行未变**。实测：逐跳长度 == 跳数；末位恰等于既有 `path_confidence`（`0.8×0.5=0.40`）；首值 == 首边置信度；逐跳是**累计**值（第 2 跳 0.40 ≠ 单边 0.5）；`NULL` 边按 1.0 参与；**落库侧逐跳明细与链逐位对齐**（含根那一格 `confidence=1.0`）；上游链与逐跳**一起翻**；根 / 未命中 / 降级 → `hops_for` 返回 **`None`**（不是空元组） |
| **T261**（结果行落库）<br>commit `bfad858` | `pytest tests/incremental/test_match_noise_and_context.py --junitxml=var/pytest-t261a.xml`<br>`pytest tests/incremental/test_match_evidence.py -k "ac_44 or hop or hit_line or context_text" --junitxml=var/pytest-t261.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t261.xml`<br>后端全量（干净库串行） | 既有那条改动文件 **58 passed**（`test_ac_424_changed_row_context_text_is_null` 已按 D2 改写）<br>新增用例 **10 passed**（AC-440 / AC-441 / AC-442 / AC-443 + 命中行号三种情形）<br>增量全量 **1362 passed**（零回归）<br>后端全量 **2844 passed / 0 failed**（10m47s；登记的存量红 `ac_185` **本轮跑绿**）<br>**变异测试 4/4 全部被捕获**：① 表格行的命中行号**不因表头 +1** → 表格行用例红（2 ≠ 3）② `context_text` 又退回「只有新增类写」→ 4 条红 ③ `hop_confidence` 无扩散时写 `[]` → AC-443 红 ④ `hit_line_index` 落 `0` 而不是 `NULL` → 「截断 → NULL」用例红 | **无前台改动**（纯后端落库）。实测：`changed` / `affected` 行的 `context_text` **非空**（`raw_context` 含 ±3 行原文、`ai_description==''`、`ai_status=='skipped'`）；`new` 行信封**仍是 5 个字段**（不变）；普通行 `hit_line_index=3`（块内第 3 段）而 `context_lines.start=1`（**两个坐标系不混**）；**表格行** `hit_line_index=3`（`【表头】` 占第 1 段、分隔行第 2 段 → 与普通行偏移不同，正是 P0-2 要钉的）；命中行被长度截断 → 落 **`NULL`**；无扩散 → `graph_path` 与 `hop_confidence` **都是 `NULL`**（不是 `[]`）；有扩散 → 逐跳数组与 `graph_path` **逐位对应**、`direction` 与链方向一致 |
| **T262**（详情端点 5 字段 + 契约）<br>commit `ad29a2f` | `pytest tests/incremental/test_match_evidence.py -k "detail" --junitxml=var/pytest-t262.xml`<br>`python scripts/check_frontend_contract.py`<br>`npm run build` + `npm run lint`（前端类型改动）<br>`pytest tests/incremental --junitxml=var/pytest-inc-t262.xml`<br>后端全量（干净库串行） | 新用例 **6 passed**（5 个字段返回 / 清单同源 / 坏信封容错 / 空信封容错 / `hop_confidence` 为 `None` / 阈值按方向取）<br>契约脚本**绿**：**20 端点 / 32 字段组**（`MatchEntityDetailOut ↔ MatchEntityDetail` 30 个字段一致；`MatchRevokeOut ↔ MatchRevokeResult` 3 个字段一致）<br>前端 build 零报错；lint **33 warnings / 0 errors**（**零新增**）<br>增量全量 **1368 passed**（零回归）<br>后端全量 **2850 passed / 0 failed**（10m13s）<br>**变异测试 4/4 全部被捕获**：① `_match_context_fields` **不解 `context_lines`** → AC-440 红 ② 上游阈值**写死 0.70** → 「上游闸② 固定 0.50」红 ③ 阈值**兜底 0.7** → 方向用例红 ④ 前端**多一个字段** → 契约脚本报红「`MatchEntityDetailOut` ↔ `MatchEntityDetail` 字段不一致」 | 实测：详情响应含 **5 个新字段**；**P0-1 兑现** —— `context_lines` **非空且有 start / end**（此前根本没返回）；坏信封 / 空信封 → `context_lines` 给 **`None`** 且**不 500**；同分析**两条**结果行的 `candidate_snapshot` **逐字节相同**（R16，每条恰好 9 个字段）；无扩散 → `hop_confidence` 与 `path_confidence_threshold` **都是 `None`**；上游方向 → 阈值 **`0.5`**（**不是**行级的 `0.7`） |
| **T263**（前端③段重做）<br>代码 `870274f` / 测试增强 `ee46126` | `npm run build` + `npm run lint`<br>`python scripts/check_frontend_contract.py`<br>`run_e2e.py -k "ac_445 and empty"`（变异 R4 前后各一次）<br>`run_e2e.py -k "match"` | build 零报错（`tsc -b` + `vite build` 通过）；lint **33 warnings / 0 errors**（**零新增**）<br>契约脚本**绿**：**20 端点 / 32 字段组**（**零改动**——本 Task 不动后端 schema）<br>新 e2e **4 passed**；`-k "match"` 全量 **42 passed**（38 既有 + 4 新，零回归）<br>**变异测试 4/4 全部被捕获**：① 高亮**固定第 1 行** → **两条 AC-440 红** ② 命中判定改成**按名字**比对 → AC-445「命中计数」红 ③ 候选清单**默认展开** → 「默认折叠」红 ④ 空态文案**多几个字** → 「逐字相等」红（**这条第一轮是假绿**：`to_contain_text` 没抓到 → 改成 `to_have_text` 后才抓到） | 截图落 **`.screenshots/T263/`**（5 张，逐张看过）。看到：① 需求侧原文块 **monospace / 灰底 / 可滚动**，**命中行黄底高亮**且**只有一行**高亮；② 表格行场景命中行高亮在**块内第 3 行**（表头占第 1 段、分隔行第 2 段 → 与普通行偏移不同，**正是 P0-2 要钉的**）；③ 候选区**默认折叠**（只露出「模型这一轮看到的候选清单（N 条）· 展开」+「共 N 条」），展开后**命中的那条绿底 +【命中】Tag**，其余无 Tag；④ 收起后**列表消失**；⑤ 空态显示「本批无候选清单存档」**且①④段照常渲染**（不白屏）。**红线实测（非目测）**：抽屉 `scrollWidth == clientWidth`（**无横向溢出**）；高亮行下标用 `page.evaluate` 读父元素 children 序号（**不是**目测） |
| **T264**（前端④段逐跳置信度）<br>commit `396537c` | `npm run build` + `npm run lint`<br>`python scripts/check_frontend_contract.py`<br>`run_e2e.py -k "ac_446"`（变异 M1~M4 各一次）<br>`run_e2e.py -k "match"` | build 零报错；lint **33 warnings / 0 errors**（**零新增**）<br>契约脚本**绿**：**20 端点 / 32 字段组**（**零改动**）<br>新 e2e **4 passed**；`-k "match"` 全量 **46 passed**（42 既有 + 4 新，零回归）<br>**变异测试 4/4 全部被捕获**：① 置信度**固定取第 0 项** → **2 条红** ② 阈值 `None` 时**标红全部** → 「阈值 None 不标红」红 ③ 逐跳标红**误用行级阈值 0.70** → 语义红 + **R17 grep 红** ④ 恢复 `?? 0.7` 兜底 → **R17 grep 红**<br>**⚠️ 变异②第一版没被抓到**：写成 `?? 0`（与「None 不标红」**语义等价**）→ 4 条全绿 → 换成 spec §6.4 点名的错误语义（「None 时标红全部」）才抓到 | 截图落 **`.screenshots/T264/`**（3 张，逐张看过）。看到：① ④段每个跳的 Tag 后有**两位小数置信度**（上游方向：`0.40` **红色加粗**标红、`1.00` 正常黑色）；② 主表行级【⚠ 0.60】是**橙色 antd Tag**，与④段的**红色文本**是**两个不同元素**（testid 不同）；③ 下游方向（阈值 `None`）两跳置信度**都是黑色、一跳都不标红**；④ 存量批次（`hop_confidence` 为 `NULL`）④段**链路照常显示**、**无置信度数字**、**不白屏**。**实测数据**：上游方向后端下发阈值 **= 0.50**（闸② 上游固定值）、下游方向 **= `None`**（默认不设阈值）——**两条都显式断言过**（只断言「标红了」钉不住「阈值是 0.50」）。**红线实测**：④段 `scrollWidth - clientWidth <= 0`（无横向溢出） |
| **T265.1**（0041 迁移 + 唯一键修复）<br>commit `519b522` | `check_migrations.py`<br>`alembic upgrade head` → `downgrade 0040` → `upgrade head`<br>`check_migration.py --table incremental_match_candidates --name incremental_match_results.uk_imatchresults_unique` | `check_migrations.py`：**0 ERROR**（0041 零 WARN，其余 17 个 WARN 全是存量）<br>往返：**干净**<br>`check_migration.py`：**5 个目标零漂移**（新表 + 4 列 + 唯一键）<br>实测唯一键：`SHOW INDEX` = `(analysis_id, entity_type, entity_name, status, id)` 五列 | **无前台改动**（纯迁移 + 模型）。**五库 head 对齐**：`local-clean` / `local-v2` / `local-e2e` 全部 = **0041**（`dev_check.py` 全绿） |
| **T265**（撤销端点）<br>commit `6997979` | `pytest tests/incremental/test_match_revoke_api.py`<br>`pytest tests/incremental -k "match or revoke"`<br>后端全量（干净库串行） | 新用例 **27 passed**<br>`-k "match or revoke"`：**448 passed**<br>后端全量：**2809 passed / 1 failed**（13m05s）——那 1 条红是**登记的存量红** `test_ac_185_timeout_kills_the_child_process`，**`git stash` 复核过**（干净树上同样红）→ 非本期引入<br>**变异测试 6/6 全部被捕获**：① 改 `category` ② 删映射行 ③ 改审计 action ④ `skip_permission_check` 默认改 `True` ⑤ 归档挪到 `clear_label` 之后 ⑥ 去掉 `row.category` 前置校验 | **无前台改动**（纯后端）。核对结论：标签 `cleared` + 原因 `misjudged` + **映射行仍在** + 行 `archived` + **`category` 逐字不变**；幂等 409 `LABEL_ALREADY_CLEARED`；访客 403 / 非成员 403 / 归档 409 / 跨分析 404 / **new 类 404 + 专属文案**；**AC-457 同事务**（盯 `Session.commit` 调用点：归档的 flush 在第一次 commit 之前） |
| **T266**（前端【撤销】）<br>commit `8a40c47` | `npm run build` + `npm run lint`<br>`check_frontend_contract.py`<br>`run_e2e.py -k "match_revoke"`<br>`run_e2e.py -k "match"` | build 零报错；lint **33 warnings / 0 errors**（**零新增**）<br>契约脚本绿，前端 **20 端点**<br>新 e2e **3 passed**；既有 match e2e **36 passed**（零回归）<br>**前端变异测试 3/3 全部被捕获**：① 不渲染按钮 ② 不刷新主表 ③ 累加视图也渲染<br>**P1-4 变异测试**：删掉正则分支 → 脚本报「期望解析出 20 个端点，实际 19 个」 | 截图落 **`.screenshots/T266/`**（4 张）。看到：① 操作列**两个按钮**（详情 / 撤销）**位置分离、文案不同**，撤销是 `danger` 样式；② 二次确认弹窗**标题带实体名** + **默认原因「误判」** + **列出匹配到的基线** + 取消/撤销；③ **取消不撤销**（标签仍在、行仍在）；④ 确认后**该行消失**、另一行不受影响、提示「已撤销 1 条」；⑤ 刷新后**该行仍不在主表**；⑥ 累加视图**无【撤销】按钮**（先断言有 2 行，排除「表空」假绿）。**红线实测（非目测）**：行高 **33px ≤ 40**、表头 **39px 单行**（未折行）、`scrollWidth 1330 = clientWidth 1330`（**无横向溢出**） |
| **T267**（「已评审」前端展示）<br>commit `3bb2f26` | `npm run build` + `npm run lint`<br>`check_frontend_contract.py`<br>`run_e2e.py -k "match_evidence and reviewed"`<br>`run_e2e.py -k "match"` | build 零报错；lint **33 warnings / 0 errors**（**零新增**——首次跑出 34 条 `set-state-in-effect`，把 effect 改成 async IIFE 后归零新增）<br>契约脚本绿：**20 端点 / 31 字段组（零改动）**<br>新 e2e **2 passed**；`-k "match"` 全量 **38 passed**（36 既有 + 2 新，零回归）<br>**变异测试 6/6 全部被捕获**：① active 过滤去掉（cleared 也算）→ AC-447 撤销后提示条红 ② 行级 Tag 不查集合（所有有目标的都标）→ AC-447 未固化行 Tag 红 ③ 累加视图 `reviewedKeys` 不置空 → AC-448 累加视图 Tag 红 ④ 撤销后不刷新已评审 → AC-447 提示条红 ⑤ 提示条累加视图也显示 → AC-448 红 ⑥ 固化后不刷新已评审 → AC-447 固化段提示条红 | 截图落 **`.screenshots/T267/`**（5 张，另逐张查看）。看到：① 批次视图提示条「本轮已评审 2 条 / 共 3 条」+ 进度条，主表 3 行中两行带绿色【已固化】Tag、未固化行没有（**行高实测 ≤ 40px 未撑开**）；② 撤销确认后（不刷新）提示条变「1 条 / 共 2 条」、被撤行消失、另一行 Tag 仍在；③ UI【应用变更】固化剩余行后（不刷新）提示条变「2 条 / 共 2 条」、该行出现 Tag（放大裁图核对过两行 Tag 都在）；④ 累加视图 3 行全在、**无提示条无 Tag**、只有聚合统计条；⑤ 切回批次视图提示条与两个 Tag 恢复 |
| **T268.1**（F-1 后端核心）<br>commit `de0fd36` | `pytest tests/incremental/test_match_semantic_template.py tests/incremental/test_match_semantic.py --junitxml=var/pytest-t2681-final.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t2681.xml`<br>后端全量（干净库串行）<br>变异测试 8 条 | 新用例 **14 passed**（新文件）+ 既有 `test_match_semantic.py` **27 passed** = 合计 **41 passed**（**既有 10 条纯函数用例零改动仍绿**）<br>增量全量 **1377 passed / 4 failed**（4m14s）<br>后端全量 **2860 passed / 4 failed**（12m02s）——**4 条红全是预期内连带**：AC-454 防漂移 ×3（→ T269 修）+ `test_impact_api` 字段集全等 ×1（→ T268.2 修）<br>**变异测试 8/8 全部被捕获**：① 不取 `module_name` → **3 条红** ② 采纳后仍写 `ai_suggested` → AC-451/452 **2 条红** ③ 创建时不写 `ai_suggested` → AC-450 **2 条红** ④ **优先级反过来**（匹配侧优先）→ 「优先级」用例红 ⑤ `complete_descriptions` **不做薄包装** → **9 条红**（含既有 8 条） ⑥ **空串 / 纯空白也当有效模块名** → 归一化用例红 ⑦ 在 `complete_descriptions` 里**多调一次模型** → 既有「整批只调一次」红 ⑧ 在 `service.py` 里**多调一次模型** → **本 Task 的「不增加调用次数」用例红** | **无前台改动**（纯后端）。核对结论：① 模型给了模块名 → 草稿 `parent_module_name='分享模块'` + `module_name_source='ai_suggested'`；② 模型**没给** → `module_name_source` 是 **`None`**（**不是** `ai_suggested`）且 `parent_module_name` 也空着；③ **两个模块名都有** → **语义补全侧优先**（`语义补全侧模块` > `匹配侧模块`）——**两个都存在才钉得住优先级**（只测回落测不出谁优先）；④ 语义补全没给 → **回落匹配侧** `target_module_name`；⑤ 采纳 `ai_suggested` 的草稿 → `module_name_source` 变 **`confirmed`**；⑥ 采纳用户自己填的草稿 → **也是 `confirmed`**（**三态无 `user_typed`**）；⑦ **`update_draft` 逐字不变**（`module_name_source` 不动，`name` 改了但来源标记不变）；⑧ **调用次数 = 匹配 1 + 补全 1 = 2**（`module_name` 是**同一次调用的副产物**）。**R24 逐行核对**：`git diff -U0 app/baselines/new_drafts.py` **只有 1 处 hunk**（`adopt_draft` 里那一行 + 注释），**`update_draft` 未改**。**R12 核对**：**5 个文件**（后端 4 + 新测试 1）≤ 5 ✅。**R2/R4/R10/R15/R20 核对**：`git diff` 对 `errors.py` / `models/incremental.py` / `web/package.json` / `matcher.py` / `aggregate.py` / `apply.py` / `diffusion_config.py` / `match_config.py` **全部为空** ✅ |
| **T268.2**（payload 透出 + 契约同步）<br>commit `a11ffc3` | `pytest tests/incremental/test_impact_api.py tests/incremental/test_match_semantic_template.py tests/incremental/test_match_semantic.py --junitxml=var/pytest-t2682-final.xml`<br>`python scripts/check_frontend_contract.py`<br>`npm run build` + `npm run lint`<br>后端全量（干净库串行）<br>变异测试 A/B/C/D/E | 定向 **65 passed**（含新增 2 条装配点用例）<br>契约脚本**绿**：**20 端点 / 32 字段组**（**字段组数不变**——同一对里多一个字段名）；`NewDraftOut ↔ NewDraft` **23 个字段一致**（原 22）<br>前端 build 零报错；lint **33 warnings / 0 errors**（**零新增**）<br>后端全量 **2862 passed / 4 failed**（14m06s）——**4 条红**：① ② ③ = **AC-454 防漂移钉子**（→ **T269 修**）；④ = **登记的存量红** `ac_185`（**`git stash` 复核过**：干净树上**同样红** → 非本期引入）<br>**变异测试 A/B/C/D/E 全部被捕获**：① 列表装配点不透出真值 → 测试红；② PATCH 装配点不透出真值 → 测试红；③ SKIP 装配点不透出真值 → 测试红；④ 契约清单删字段名 → **脚本仍绿**（该清单是**补充白名单**，不是必检项——字段名不对仍会报红）；⑤ **前端字段改名** → 契约脚本报红「前端多出的字段：['moduleNameSource']」 | **无前台改动**（只动 API 类型）。核对结论：① 列表口径 **真值透出**（`ai_suggested`）；② PATCH 口径 **真值透出**；③ SKIP 口径 **真值透出**；④ **无模块名的草稿 → `module_name_source` 是 **`null`**（**不是** `ai_suggested`）。**R12 核对**：**5 个文件**（≤ 5 ✅）。**R24 核对**：`git diff -U0 app/baselines/new_drafts.py` **只有 1 处 hunk**（列表装配点）——`adopt_draft` / `update_draft` **未改**。**R2/R4/R10/R15/R20 核对**：全部为空 ✅ |
| **T268.3.1**（D15 · 人工调整 · 后端）<br>commit `7c1d5f5` | `pytest tests/baselines/test_new_drafts_manual_adjust.py --junitxml=var/pytest-t26831.xml`<br>`pytest tests/baselines/ tests/incremental/test_impact_api.py --junitxml=var/pytest-t26831-regress.xml`<br>后端全量（干净库串行）<br>变异测试 A/B/C/D | **新用例 12 passed**（AC-458 后端侧：覆盖生效 / 不覆盖 / 空串不覆盖 / 重名查重 / 三条路径 / 审计留痕）<br>**回归 260 passed**（`tests/baselines/` 全量 + `test_impact_api.py`——**既有采纳用例零改动仍绿**）<br>**后端全量 2874 passed / 4 failed**（14m47s）<br>**变异测试 4/4 全部被捕获**：① 覆盖参数**不生效** → **7 条红** ② `description` 覆盖不生效 → **3 条红** ③ 空串被当成「覆盖成空」→ 「空串 = 不覆盖」红 ④ **重名检查用 `draft.name`** → 重名用例红（**失败形态是裸的 DB 1062**，不是友好的 `NewDraftDuplicate`——**漏检的代价是「建出两个同名功能」**） | **无前台改动**（纯后端）。核对结论：① 传 `name` → **实体名 = 改后的名**；② 传 `description` → **实体描述 = 改后的描述**；③ **不传参** → 实体名 / 描述 = **草稿行的值**（**既有调用逐字不变**）；④ **空串 / 纯空白** → **不覆盖**（不是「覆盖成空」→ 避免**静默的数据损坏**）；⑤ **草稿行不改**（`name` 仍是 AI 推导的原值）→ **「AI 推的 vs 人改的」分开留痕**；⑥ **审计 `after_data` 记 `draft_name` + `entity_name`**（改名了 → 两值不等）；⑦ **重名检查用覆盖后的名字** → 改名后撞既有功能 → **409 `NEW_DRAFT_DUPLICATE`**（**没有建出第二个同名功能**）；⑧ **三条路径都支持**（功能 / 功能点 / 流程场景）；⑨ **15 期 T246 的「按模块名采纳」路径与覆盖参数同时生效**。**Z23 逐行核对**：`update_draft` 函数体**零改动**（**不出现覆盖参数、不提 `adopt`**）——**R24 / N11 / Z16 未破**；`adopt_draft` **只加参数 + 三条路径的传参**（**不改任何既有判定逻辑**） |
| **T268.3.2**（D15 · 人工调整 · 前端）<br>commit `26a9aac` | `npm run build` + `npm run lint`<br>`python scripts/check_frontend_contract.py`<br>`pytest tests/baselines/ tests/incremental/test_impact_api.py --junitxml=var/pytest-t26832-regress.xml`<br>`run_e2e.py -k "ac_458"`（变异测试 A~E 各一次）<br>`run_e2e.py -k "match"`<br>后端全量（干净库串行） | 前端 build 零报错；lint **33 warnings / 0 errors**（**零新增**——第一版用 `useState` 记「动过没有」触发 `set-state-in-effect` → 改用 `Form.useWatch` 归零）<br>契约脚本**绿**：**20 端点 / 32 字段组**（**零改动**——本 Task 不动后端 schema）<br>**回归 260 passed**（`tests/baselines/` 全量 + `test_impact_api.py`）<br>**新 e2e 6 passed**（AC-458 前端部分）<br>`-k "match"` 全量 **51 passed**（46 既有 + 6 新，**零回归**——**3 条既有 e2e 因「采纳改为先开弹窗」而改**，见 §7.1 #7）<br>**后端全量 2877 passed / 3 failed**（10m33s）<br>**前端变异测试 5/5 全部被捕获**：① 弹窗里改的名字**不传给后端** → 「实体名 = 改后的名」红 ② 「AI 推导」灰字**不显示** → 灰字用例红 ③ 弹窗**默认值不灌**（用空白）→ **4 条红** ④ 点【取消】**仍然采纳** → 「取消不采纳」红 ⑤ 「所属模块」**不拦空** → 「必须拦」红 | **截图落 `.screenshots/T268.3.2/`**（4 张，逐张看过）。看到：① 弹窗标题「采纳并写入基线（1 条）」，**三个可改字段**（实体名 / 实体描述 / 所属模块）都在，**默认值 = 草稿行的值**（实体名「扫码登录」、描述「AI 推导的描述」、模块下拉「账号模块（将新建）」）；② **「AI 推导：账号模块」灰字**标在**「所属模块」标签旁**（**不是**描述的那个——描述的「AI 推导」Tag 是 15.5 期 T257 · AC-428 的另一个东西）；③ **改了模块后灰字消失**（标的是一个已经不是 AI 值的字段 = 误导）；④ 底部提示「未修改的字段沿用草稿里的值；清空「实体描述」等同于「不修改」」。**数据侧核对**：改后的名落库成实体（**原名没被建出来**）、**草稿行的 `name` 仍是 AI 推导的原值**（草稿行不改）、**审计记「模块名 A → B」**（`draft_module_name=账号模块` → `parent_module_name=登录模块`）、**取消不采纳**（草稿仍 `pending` + 没建出实体）、**没有模块名时弹窗拦住**（行内校验错「功能草稿必须选择所属模块」+ 没发请求）。**R12 核对**：**3 个前端文件**（`MatchDraftAdoptModal.tsx` 新建 + `MatchNewDraftPanel.tsx` + `api/index.ts`）= 3 ≤ 5 ✅。**R11 核对**：既有 testid **零改名**（新增 5 个）。**R10 核对**：`git diff web/package.json` 为空 ✅ |
| **T269**（G-2 · Prompt 进模板表）<br>commit `575de9e` | `pytest tests/incremental/test_match_evidence.py --junitxml=var/pytest-t269a.xml`<br>`pytest tests/incremental/test_match_semantic.py tests/incremental/test_match_semantic_template.py --junitxml=var/pytest-t269b.xml`<br>`check_migrations.py` + `check_migration.py`（0041 五个目标，**串行**）<br>四库模板正文同步（`clean` / `v2` / `e2e` 幂等 upsert + `test` 先 `upgrade head`）<br>后端全量（干净库串行）<br>变异测试 A/B/C/D | **AC-454 三条防漂移钉子转绿**（`test_match_evidence.py` **29 passed**——**这 3 条红自 T268.1 起就红着**（模块常量加了 `module_name` → 与迁移 `0041` 的逐字副本不再一致）→ **本 Task 修掉**）<br>**AC-426 回归确认**：`test_match_semantic.py` + `test_match_semantic_template.py` **41 passed**（**`test_ac_426_*` 零改动仍绿**——走**降级路径**回落模块常量）<br>**新用例 6 passed**（AC-453：读侧取库 / 改表即生效 / 缺失回落 / 停用回落 / 停用时整轮照跑 / 同名只有一行）<br>`check_migrations.py`：**0 ERROR**（17 个 WARN **全是存量**，本 Task 零新增）<br>`check_migration.py`：**0041 五个目标零漂移**（新表 + 2 列 + 草稿列 + 唯一键）<br>**四库模板正文同步**：四库正文逐字 == 模块常量（**378 字符**）<br>**后端全量 2886 passed / 0 failed**（10m48s）<br>**变异测试 4/4 全部被捕获**：① 模板缺失/停用时**抛异常** → **3 条红** ② **回落不生效**（回落成空串）→ **2 条红** ③ 读侧**不取库**（永远用模块常量）→ **2 条红** ④ 迁移副本与模块常量**不一致** → AC-454 **2 条红** | **无前台改动**（纯后端 + 迁移）。核对结论：① 库里模板正文**逐字 == 模块常量**（`[MATCH_SEMANTIC]` 前缀一字不动 → **Mock 分流仍有效**）；② **改表即生效**（管理员改了 `system_prompt` → 跑匹配 → **模型收到的是改后的**）；③ **模板缺失 / 停用 → 回落模块常量 + warning，不抛**；④ **模板停用时整轮匹配照常跑完**（结果行照落 + **调用次数不变**：匹配 1 + 补全 1 = 2）；⑤ **同名只有一行**（唯一键 `uk_ptemplates_type_name` = `(task_type, name)`）→ `version_no` 是**就地自增**（不新增行）；⑥ **`test_ac_426_*` 零改动仍绿**（纯函数用例走**降级路径**）。**R12 核对**：**4 个文件**（≤ 5 ✅）。**R4 核对**：`git diff app/models/incremental.py` 为空 ✅（**零新建写路径**）。**Z14 核对**：`matcher.py` / `aggregate.py` / `apply.py` 全部零改动 ✅ | `run_e2e.py -k "ac_458"`<br>`run_e2e.py -k "match"` | **新 e2e 6 passed**（AC-458 前端部分）<br>`-k "match"` 全量 **51 passed**（46 既有 + 6 新，**零回归**）<br>**前端变异测试 5/5 全部被捕获**（A~E） | **已由 T268.3.2 一并完成**（2026-12-21）——**前端 Task 不做 e2e 就没法验自己**（验证约定 §2 第 3 条：前台核对是强制的）→ **e2e 文件提前到 T268.3.2 做了**，本 Task 因此**空**（只剩「收口」）。**截图落 `.screenshots/T268.3.2/`**（4 张，逐张看过）。看到：① 弹窗标题「采纳并写入基线（1 条）」，**三个可改字段**都在、**默认值 = 草稿行的值**；② **「AI 推导：账号模块」灰字**标在**「所属模块」标签旁**（**不是**描述的那个）；③ **改了模块后灰字消失**。**数据侧**：改后的名落库成实体、**草稿行的 `name` 仍是 AI 推导的原值**、**审计记「模块名 A → B」**、**取消不采纳**（草稿仍 `pending`）、**没有模块名时弹窗拦住** |
| **T270**（14-L3 · CSV 跨页 e2e · **纯测试**）<br>commit `ceeb78b` | `run_e2e.py -k "match_csv_paging"`（变异测试 A/B/C 各一次）<br>`run_e2e.py -k "match"` | **新 e2e 2 passed**（AC-449 的两条断言）<br>`-k "match"` 全量 **54 passed**（52 既有 + 2 新，**零回归**）<br>**变异测试 3/3 全部被捕获**：① **后端分页失效**（`_page` 忽略 `page_size`，一次全给）→ 「分页真触发」红 ② **`total` 算错**（返回当前页的行数）→ 「total == 11」红 ③ **前端只拿第一页**（`page_size: 200` → `10`）→ 「导出 11 行」红 | **截图落 `.screenshots/T270/`**（1 张，逐张看过）。看到：主表**「共 11 条」**、统计条「**11 个**」变更、表格里 **10 条变更 + 1 条受影响**（两类都有，主表只收 changed / affected）。**数据侧核对**：① **分页真触发**——`page_size=10` 时 `page=1` 返回 **10 条**、`page=2` 返回 **1 条**（**不是空页**）、`total=11`、**两页 id 不重叠**；② **导出 CSV 表头逐字正确**（9 列，与既有 AC-363 用例同一份清单）+ **表头 + 11 行数据**、**导出的实体名集合 == 造的 11 条**（不只是「行数对」）。**产品代码零改动核对**：`git diff web/src/ app/` **为空** ✅（本期唯一的**纯测试**任务）。**R12 核对**：**1 个文件**（新建 e2e）≤ 5 ✅。**既有 e2e 零改动**（`test_incremental_legacy_migrated_ui.py` 的 AC-363 用例**逐字未动**——它验的是「只含当前主表的行」，**与本条不冲突**） |
| **T271**（收尾：全量回归 + 真实文档重跑 + PROGRESS + 收官总结）<br>commit 待提交 | `pytest --junitxml=var/pytest-full-t271.xml`（干净库 `aitest_copilot_clean`，**串行**）<br>`scripts/run_e2e.py`（e2e 全量）<br>`npm run build` + `npm run lint` + `scripts/check_frontend_contract.py`<br>`scripts/check_migration.py`（**五库逐库串行**）<br>`var/_t271_real_doc_final.py`（真实文档重跑 · 真实 MiniMax-M3）<br>`var/_t271_cleanup_check.py`（清场核对） | **后端全量 2886 tests / 1 failure / 0 errors / 0 skipped**（14m27s）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**stash 复核**：干净树上单跑**仍红** → 非本期引入；本期对 `app/automation/` 与 `tests/automation/` **零改动**）<br>**增量模块 1390 passed / 0 failed**<br>**e2e 全量 163 passed / 2 failed**（12m36s）——2 条正是登记在册的存量红（`ac_31_lifecycle` / `ac_33_34_archived`，**已单独复跑确认**，**不新增**）<br>**前端 build 零报错**；lint **33 warnings / 0 errors**（**零新增**）<br>**契约脚本绿：20 端点 / 32 字段组**<br>**五库 head 全部 = 0041**（local-clean / local-v2 / local-e2e / remote-v2 / remote-test）<br>**清场干净**：`incremental_match_candidates` 计数 **0**（含孤儿行）/ `incremental_match_results` 孤儿行 **0**<br>**真实文档重跑通过**：项目 **32521** · 分析 **13385** · 13 实体 → **12 条结果行** · **12/12 条全有原文与命中行号** · 候选清单**恰好 1 轮 / 51 条**（每条 **9 个字段**）· **重跑同一分析后仍是 1 行**（不是追加）· 详情端点 3 个有值字段齐 · 模型留痕 **2 次调用** | **无前台改动**（本 Task 只做文档回填）。**真实文档重跑的结论分两半**：**③段（本期核心）在真实链路上成立**（原文 / 命中行 / 候选清单每轮一份 / 详情端点三字段全绿）；**④段逐跳与「撤销闭环」在真实链路上不成立**——**两条存量事实**（**不是本期引入**）：① `expand_scope` 的扩散路径**排除根章自己** + 结果行的 `root_chapter_id` **恒是分析根** → `path_for(root)` 恒 `None` → 全表 **653 行** `graph_path` 皆 `NULL`（**15 期 T236.2 的存量设计事实**）；② 匹配模板 System Prompt（`0037` 播种 · v2）的**输出契约没有 `matched_target_id`** → 真实模型判 `modify` 时**给不出目标 id** → 越界校验（AC-375）整条丢弃 → **「变更 / 受影响」类行落不了库**（**15 期偏差 #12 已登记**）→ 撤销闭环**由 e2e 覆盖**。**详见 §6.2 偏差 #20（含八版脚本的逐版实测）** |
---

## 6. 实施中调整的地方

> 与计划的偏差写在这里（收官总结素材）。

### 6.1 评审发现的 6 处问题 → 已修（**2026-12-18 评审后修订**）

> 评审方式：**实读代码逐条核对**三件套的每个断言（不靠文档自证）。
> 结论：6 处问题，其中 **3 处是会导致实施返工的实质缺口**（P0-1 / P0-2 / P0-3）、
> **2 处是文档精度**（P1-4 / P1-5）、**1 处是架构假设错误**（P2-6）。
> **两处由用户拍板**（P0-3 选 A / P2-6 简化三态），其余按评审给的修法改。

| # | 级别 | 问题 | 修法 | 已改到哪 |
|---|---|---|---|---|
| **P0-1** | 🔴 实质缺口 | **`context_lines` 在详情端点根本没返回**——`_match_context_fields` 只解了 `raw_context` / `ai_description` / `ai_status`，`MatchEntityDetailOut` 也没这个字段。而 `hit_line_index` 正是要相对它定位 → **基座不存在** | ① `_match_context_fields` 加解 `context_lines` + `MatchEntityDetailOut` 加字段；② **`hit_line_index` 定义改成「命中行在 `raw_context` 块里的行号」**（不是原文行号）；③ `EXPECTED_PAIRS` **仍是 32**（子类同属一对） | spec §4.1 / §5.5 / §6.3 / AC-440 / §7.2 #8；plan §2.3.2 / §2.4 / §2.5.1 / Z22；tasks T262 / T263 / **R22** |
| **P0-2** | 🔴 实质缺口 | **`hit_line_index` 在表格行上会错位**——`build_context` 把表头**插到最前**并**从原位跳过**，`raw_context` 又可能被 `CONTEXT_MAX_LENGTH` 截断 → 与 `context_lines` **不是同一坐标系**；原方案的「位置跟着挪」**无法落成公式** | **`build_context` 直接返回命中行在 `parts` 里的下标**（函数内部最清楚）→ **统一公式，无偏移判断**；被截断时返回 `0`（定位不到 → 不高亮） | spec §4.1 / §6.3 / AC-440；plan §2.3.2（方案 A/B/C 对比）/ §2.5.1 对照表 / 坑表；tasks T261 / T263 / **R23** |
| **P0-3** | 🔴 实质缺口 | **「引擎侧已经有逐跳置信度」这个判断不成立**——`graph_walk.walk` 里 `new_confidence = confidence * edge.confidence` **只保留终点值**，`WalkPath` 只有**一个** `path_confidence`；`match_scope._merge_best` 的字典也是「章节 → 终点值」。**逐跳值根本产不出来**，且原方案会**破「`graph_walk.py` 零改动」红线** | **用户拍板方案 A**：`WalkPath` 加 `hop_confidences: tuple[Decimal, ...]`，`walk` 里**只加一行**记录逐跳累计值；**BFS / 断环 / 连乘 / 剪枝零改动**；**Z6 改为「只允许加字段，不改算法」**，新增 **Z21** 逐行钉住 | spec §3.3 / §9 / §10；plan §2.3.3（方案 A/B 对比）/ 文件清单 / Z6 / **Z21** / 变异测试 / 坑表；tasks **新增 T261.1 子任务**（避免破 R12「≤ 5 文件」）/ T261 / R21 |
| **P1-4** | 🟠 文档精度 | **契约正则的形态会写错**——`_MATCH_ANALYSIS_PATH` 现有分支是 `match-results/\{X\}`，revoke 的真实路径是 `analyses/{X}/match-results/{X}/revoke`，**`{X}` 是数字 id**；照原文字面意思写成 `match-results/revoke` **匹配不到** → 前后端都漏收 → **假绿** | 正则加 **`match-results/\{X\}/revoke`** 分支；**T266 增「契约脚本专项核对」小节**（正则形态 + 端点数 + 变异测试「删掉分支 → 报红」） | spec §7.2 #8；plan §2.4 / Z19 / 变异测试 / 坑表；tasks T266（专项核对表）/ R13 / **R27** |
| **P1-5** | 🟠 文档精度 | **撤销端点缺 `row.category` 前置校验**——`category` 的 CHECK 允许 `'new'`，但主表只收 `changed` / `affected`；传一条 new 行会一路走到「查不到映射 → 404」，**错误文案误导用户**（以为映射丢了） | 端点加前置校验 `row.category not in ('changed','affected')` → **404**（**仍复用 `INCREMENTAL_ANALYSIS_NOT_FOUND`，N2 不新增**）+ **专属文案**「该行是新增类（new），不在主表，无可撤销的『受影响』映射」 | spec §5.2 链路图 / §5.4 错误码表 / AC-435；plan §2.1.3 代码骨架 / 变异测试；tasks T265 / R28 |
| **P2-6** | 🟡 架构假设错误 | **F-1 的四态机在当前架构里没有落点**——`update_draft` **只处理 `name` / `description` / `label_type` / `source_chapter_id`**，**根本不处理 `parent_module_name`**；前端是**采纳时才提交**模块名 → 「保存草稿时写 `user_typed`」**做不到**，「`PATCH` 拒绝改已 confirmed 的模块名」**在防一个不存在的漏洞** | **用户拍板简化三态**：`null` / `ai_suggested` / `confirmed`（`confirmed` 是**采纳时**产生）；**删掉「`PATCH` 拒绝再改」**；`new_drafts.py` 只需在 `adopt_draft` **加一行**（`update_draft` 零改动）→ **Z16 范围反而更小** | spec §3.0 D9/D10 / §3.0.1 / §3.5 / §4.1 列注释 / §6.7 / AC-451 / AC-452 / §10；plan §2.7.1（四态→三态）/ 文件清单 / Z16 / 变异测试；tasks T268 / R26 |

**修订后的编号确认**：**AC-433 ~ AC-457 不变**（未新增、未删除）、
**迁移号 `0041` 不变**、
**任务号 T259 ~ T271 增为 T259 ~ T272**（新增 **T261.1** 子任务，见下）。

> **⚠️ 任务号的一处增补**：P0-3 要改 `graph_walk.py`，若并进 T261 会有 **6 个文件**
> → **破 R12「单任务 ≤ 5 文件」**。
> **解法**：拆出 **T261.1「引擎层：逐跳置信度」**（纯引擎层、不连库、3 个文件），
> T261 变成 5 个文件。
> **编号写成 `T261.1`**（不是 `T261` + `T262` 顺延）——**保持 T262~T271 的既有编号不变**，
> 免得所有交叉引用（AC 映射、依赖图、红线表）都要重排。

### 6.2 实施中的其他偏差

> 记录实施期与计划的偏差（收官总结素材）。
> **原则**：偏差**必须登记**，否则收官总结会写成「一切按计划进行」——那是假的。

| # | 任务 | 偏差 | 为什么 |
|---|---|---|---|
| **1** | **T265.1**（新增子任务）<br>**用户拍板** | **结果行唯一键修复**：原 `uk_imatchresults_unique` = `(analysis_id, entity_type, entity_name, status)`，而 `status` 只有 `active`/`archived` 两态 → 同一实体名**最多 2 行**。**实跑探针实测复现两种 1062**：① **撤销**归档一行时若该分析已有同实体名的 archived 行（重跑产生）→ **撤销直接 500**；② **第三轮重跑**批量 UPDATE 撞键 → **直接崩溃**（**存量缺陷，非本期引入**）<br>→ 修法：唯一键**加 `id` 列**（已在表里 → **零新增 DDL**；不加「轮次号」列）<br>→ **用户拍板**：`0041 = 唯一键修复 + T259 原定的三组`，**一次做完**（不拆两个迁移） | ① 撤销端点的**可用性前提**——不修键，AC-433 在「有重跑历史」的分析上根本无法交付<br>② 「第三轮重跑崩溃」是**存量缺陷**，顺手修掉<br>③ `id` 已在表里 → 修键**零新增 DDL**，比加轮次号列更省<br>④ 合并成一条迁移：避免「0041 已被 T265.1 占用 → T259 的 0042」造成**迁移号重排**（所有交叉引用都要改）<br>**代价**：T265.1 改了 **6 个文件** → **破 R12「≤ 5」**（用户拍板接受，已在 R12 标注） |
| **2** | **T265** | **「前置：无（不依赖 0041）」不成立** —— 它**依赖 0041 的唯一键修复**（见偏差 #1）<br>→ 实际执行顺序变成 **T265.1（0041）→ T265（撤销端点）** | 原判断基于「撤销只改两行的状态，不动表结构」——**但那两行状态改动会撞唯一键**。**教训**：动状态的写路径必须先确认它**写不写表结构**——**状态也是唯一键的一部分** |
| **3** | **T259** | **本 Task 的迁移部分被提前到 T265.1 做**（Task 编号与实际执行单元**不对应**） | 偏差 #1 的连锁结果：0041 迁移文件被 T265.1 创建，T259 只剩「补 `test_match_evidence.py` 的迁移用例」（AC-454 / AC-455 / AC-456）待做 |
| **4** | **T266** | **「累加视图下【撤销】不可用」的守卫改为单一出处**（`readOnly`）<br>→ e2e 文件名从 `test_match_evidence_ui.py` 改为**新建 `test_match_revoke_ui.py`** | ① 原设计是**双重防御**（面板层「不传 `onRevoke`」+ 表格层 `!readOnly`）→ **变异测试实测**：去掉表格层的 `!readOnly` 而调用方仍然不传 → **用例全绿，钉不住** → 收敛成**只看 `readOnly`**（调用方一律传 `onRevoke`）<br>② e2e 文件名：`test_match_evidence_ui.py` 是 T263 / T264 / T267 的**共用文件**，**各 Task 各自新建独立文件**不合并（tasks §2 T266 原文写的是共用文件，实施时拆开） |
| **5** | **既有测试** | **改了 3 条而非 1 条**（R19 破例）：① spec §7.1 #1（D2 放宽）；② `test_new_drafts_migration.py` 列数 25 → **26**（0041 加了 `module_name_source`）；③ `test_match_prompt_alignment.py` 硬编码 head → **「不低于」口径** | ②③ 是**加迁移的必然连带**（不是「为了让测试变绿」）：② 该用例 docstring 明写「如果将来给它加列，这条断言转红正是想要的效果」；③ 写死 `assert current == "0040"` = 每加一期迁移就要手改一处（`tests/common/migration_head.py` 的 docstring 明写这是反模式，该文件自己在 line 184 已用 `assert_migration_at_least`）。**②③ 已补进 spec §7.1** |
| **6** | **T267** | ① **多改 1 个文件 `matchMeta.ts`**（新增 `reviewedTargetKey` 纯函数）→ 实际改 **4 个文件**（≤ 5）；② 提示条文案按 **spec §6.6 + 用户口径**「本轮已评审 N 条 / 共 M 条」（T267 原断言行写的「已固化到基线 N 条 / 本轮判定 M 条」**已改**）；③ 原计划只写「接 `applied-labels` + 提示条 + 行级 Tag」，实施时**补了撤销后 / 固化后「不刷新页面即回落」的断言**（否则面板漏刷已评审数据也能绿） | ① 面板建集合、表格查成员**必须同一口径**——各写一份分隔符 / 字段顺序，改一处另一处就静默不匹配（Tag 消失但不报错）→ 抽成纯函数放 `matchMeta.ts`（与 `matchedTargetLabel` 同一类）；② spec §6.6 与用户消息都是「本轮已评审 N 条 / 共 M 条」，**以 spec + 用户为准**（tasks.md 原行是笔误性不一致）；③ 变异测试要求：**撤销 / 固化两个刷新点各有一条变异必须被抓到**（实测 6/6 全红） |
| **7** | **T259** | ① 本 Task 实际**只有测试产出**（`test_match_evidence.py` 迁移段 11 条）——迁移本体早在 T265.1 落地；② **AC-454 的「downgrade 后模板行消失」按 `status='disabled'` 停用落地**（不物理删行）——spec AC-454 已做事实注记；③ 用例比 AC 多钉了两处（模板播种不覆盖既有匹配模板 · `context_text` 注释为 D2 新口径）+ AC-456 多验 1 个目标（`uk_imatchresults_unique`） | ② 与 `0037` 同款 precedent：物理删会被 `incremental_analyses.template_id` 的外键挡住（1451），停用对读侧等价（只取 `active`）；③ 均为零成本防漂移钉子（既有模板被误覆盖 / `MODIFY COLUMN` 把注释清空都是真实会发生的回归） |
| **8** | **T260** | ① `app/models/incremental.py` **零改动**（模型在 T265.1 已加全）；② `app/incremental/match_prompt.py` **零改动**（原计划「如需要加类型导入」→ 实测不需要）；③ **多改 1 个文件 `tests/e2e/support.py`**（R14 清场清单**提前做**）；④ 用例比 AC-439 多钉两处（**字段集恰好 9 个**（`==` 而非 `⊇`，防存档格式漂移）· **零候选也留 1 行**） | ③ 本 Task 开始往这张表写数据，**清场必须跟上**（`FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效 → 孤儿行）；原计划放在 T263，但「写数据的 Task 先补清场」比「等读侧 Task 补」更稳；④ 「每轮一份」的语义要求**零候选那一轮也留痕**（否则「这轮模型看到的是空清单」查无实据）；`==` 而非 `⊇` 才能挡住「多存一个字段」（`asdict` 式的格式漂移） |
| **9** | **T261.1** | ① **逐跳值的算法位置改了**：原计划「`walk` 的队列里带逐跳值（队列 5 元组 → 6 元组）」→ 实改为**由边链推导**（`_cumulative_confidences(new_chain)`，**一行**）；② **落库的逐跳数组比引擎侧多一格**——**含根那一跳**（`confidence=1.0`），才能与 `graph_path` **逐位相等**；③ **多改 1 个文件 `tests/incremental/test_match_scope.py`**（`hops_for` 的对齐 / 翻转 / `None` 语义要有用例） | ① 队列带值要改**构造 / 解包 / 追加三处**——Z21 要求「加字段 + 一行记录」，实改后 `git diff -U0 graph_walk.py` 只有**字段声明 + 一行**（BFS / 断环 / 连乘 / 剪枝**逐行未变**）；边链里本来就有每条边的置信度，累计值由它推导，**零风险**；② `graph_path` 存的是**含根的链**，逐跳数组若不含根就**整体错位一位**（AC-442 要求逐位相等）；③ `hops_for` 是**落库侧的契约**（方向、顺序、`None` 语义），只有引擎层用例钉不住 |
| **10** | **T261** | ① **`build_context` 没改成 4 元组**——新增 `build_context_detail`（4 元组），`build_context` **保留为 3 元组兼容层**；② **`hit_line_index` 定位不到时落 `NULL`**（原计划说返回 `0`）；③ 用例比 AC 多钉两处（**两个坐标系不混**：`hit_line_index` ≠ `context_lines.start` · **命中行被长度截断 → 落 `NULL`） | ① `build_context` 是 15.5 期（T254）的既有接口，既有测试按 3 元组解包——改签名会让**既有测试全红**（R19「既有测试只改 1 条」）；**命中行号仍只有一处算法**（`build_context_detail` 内部算，两个入口共用），不复制公式；② `0` 不是合法的「块内行号」，前端拿 `0` 去高亮会指向**第 0 行**；③ 两个坐标系混用是本期 P0-1 / P0-2 要防的**头号bug**（「拿 `context_lines.start` 去高亮 → 高亮错行」），必须有用例钉住 |
| **11** | **T262** | ① **字段组 31 → 32 的来源与原计划不同**：原计划写「`MatchEntityDetailOut` 加 5 个字段 → 字段组 +1」——**说法有误**（那一组只是**多 5 个字段名**，**组数不变**）；真正 +1 的是**新增 `MatchRevokeOut` ↔ `MatchRevokeResult` 这一对**（T265 加后端 schema、T266 加前端接口，**T262 补配**）；② **`MatchRevokeOut` 本 Task 零改动**（T265 已加）；③ 本 Task 实施时 **T266 已完成** → 契约脚本的**端点数已经是 20**（原计划的锚点写的是「端点仍 19」） | ① 「多字段」与「多一组」是两件事：契约脚本的 `EXPECTED_PAIRS` 数的是**同名字段组**（schema ↔ interface 的**对**），`MatchEntityDetailOut` ↔ `MatchEntityDetail` 本来就是**一对**——加字段只影响**组内字段名核对**；② 契约脚本的价值是「**字段名对不上要等到运行时才发现**」，revoke 那一对**漏配 = 少查一处**（既有的 15.5 期教训：宁可多配不可漏配）；③ 实施顺序与计划不同时，**锚点按实跑事实写**（不然下一个 Task 会照着「端点仍 19」去核对） |
| **12** | **T263** | ① e2e 用例**独立成文件** `tests/e2e/test_match_context_drawer_ui.py`（**不是**原计划写的 `test_match_evidence_ui.py`）；② `seed_match_results` **扩了三列**（`context_text` / `hit_line_index` / `hop_confidence`）——原计划只写「新增 `seed_match_candidates(...)`」；③ 空态断言从 `to_contain_text` 改 `to_have_text`（**逐字相等**）；④ `web/src/api/index.ts` **零改动**（T262 已把 5 个字段与 `MatchCandidateSnapshotItem` 补全） | ① `test_match_evidence_ui.py` 是 **T267 的文件**——本 Task 初版直接写进去会**覆盖别人的用例**（实施时已 `git checkout --` 恢复）；沿用 T266 的处置：**各 Task 独立文件不合并**；② **命中行高亮必须有原文块**才能测——不改 `seed_match_results` 就**造不出带 `raw_context` 的行**（原计划漏了这一步）；③ 变异测试 R4 实测：把空态文案改成「本批无候选清单存档（候选清单为空）」后，`to_contain_text` **照样通过** → **假绿**（用例没真正盯住文案）→ 改逐字相等后该变异**报红**；④ 类型是 T262 的产出，本 Task 只读不写 |
| **13** | **T264** | ① e2e 用例**独立成文件** `tests/e2e/test_match_hop_confidence_ui.py`（**不是**原计划写的 `test_match_evidence_ui.py`——那是 T267 的）；② **多改 1 个文件 `MatchEntityTable.tsx`**；③ **R17 的 grep 断言口径改了**（原计划写 `Select-String -Pattern "0\.5|0\.7"`）；④ `web/src/api/index.ts` **零改动**（T262 已补全 `MatchHopConfidence`）；⑤ **变异②第一版没被抓到**（写法与正确语义等价）→ 换写法才抓到 | ① 同偏差 #12 / #4：各 Task 独立文件不合并；② 兜底 `?? 0.7` 去掉后，`lowConfidenceThreshold` 的类型**必须**从 `number` 改 `number | undefined`（否则 `tsc -b` 编译不过）；**阈值未下发时一律不标红**（不拿猜的阈值判用户的结论）；③ **原口径会误伤** `MatchChapterTree.tsx:92` 的 `opacity: 0.55`（**`0.5` 是 `0.55` 的子串**）→ 误伤会让断言**形同虚设**（真出现硬编码 `0.5` 也照样红，但 `0.55` 平白报错）；改为**去注释 + 词边界**（`(?<![\w.])0\.[57](?![\w.])`）→ 实测 `web/src` 全部源码**零命中**（`0.55` 不误伤、注释里的 `0.70` 不算硬编码）；④ 类型是 T262 的产出；⑤ 变异写成 `?? 0` 时，「阈值 None 不标红」与「阈值 None 标红全部」**语义等价**（置信度不可能 < 0）→ 4 条全绿，**假绿**；换成 spec §6.4 点名的错误语义才被抓到——**教训：变异必须改变可观测行为，不是改个写法** |
| **14** | **T268.1 / T268.2** | ① **T268 拆成三个提交**（T268.1 / T268.2 / T268.3）——原计划单 Task 8 个文件**破 R12**；② **新增字段 → payload 装配点连带**——**实际是 3 处**（`new_drafts.py:141` 列表 / `impact_router.py` 的 PATCH / SKIP），**不是原写的 4 处**（第 4 处 `NewDraftOut(**item)` 是列表装配点的**下游**，同一份 dict，不重复计）；③ **T268.2 比原计划多 1 个文件**——原计划只动 `impact_router.py` / `api/index.ts` / `check_frontend_contract.py`，**实施期发现列表的 dict 装配在 `new_drafts.py`**（不在 `impact_router.py`）→ 实际 **5 个文件**（含 `test_impact_api.py`），**仍是 5，≤ 5 ✅**；④ **AC-454 的防漂移钉子当场转红**（3 条）——模块常量改了 → 与迁移 `0041` 的逐字副本不再一致；⑤ **契约脚本会红**（后端加字段 → 前端接口没有）；⑥ `test_impact_api.py` 的**字段集全等断言**转红；⑦ **新增 2 条用例**（T268.2 实测后补）——「三处装配点**透出真值**」+「无模块名时是 `null`」 | ① **R12「单任务 ≤ 5 文件」**：T268.1 = 5 / T268.2 = 5 / T268.3 = 1——**三提交各 ≤ 5，不破 R12**（用户拍板）；② ④ ⑤ ⑥ 是**新增字段的必然连带**（不是「为了让测试变绿」）：`module_name_source` 要被前端读到，**3 处装配点必须都透出**，漏一处 → 那个口径读不到这个字段；**字段组数仍是 32**（同一对里多一个字段名，不是多一组）；④ **是本 Task 的预期结果，不是回归**——`T269`（G-2）会把「加 `module_name` 后的正文」升版迁进 `prompt_templates`，**由 T269 修这 3 条红**（这正是 `T268 → T269` 顺序不可颠倒的实证）；⑦ **字段集断言只验「键在不在」**——装配点写成 `module_name_source=None` 也能过，**值没透出**前端照样读不到 → 必须**逐条断言真值**（变异测试 A/B/C 各改一处装配点 → 3 条都被抓到） |
| **15** | **T268.2**（工具坑 · 过程记录） | **Edit 工具写长行时字符被吞**——改 `impact_router.py` 的 `NewDraftOut(...)` 时段落被食掉（`draft.module_name_source` → `draft.module_name_souce`，`draft.label_type` → `draft.label_ype`），且**工具返回的“已应用”**不可信（下次读文件会再丢字符，看不出来）。【使用流程上的红线】改文件实现、强行校验、保存备份、主动回滚 | ① 引入了**一个新的工具风险**：长行的中文代码在 Edit 里易被食字符，且**不报错**——如果不校验就会把字段名写错提交进去；② **本期后续改文件统一用 Python 脚本落盘**（`io.open(path, encoding="utf-8")` + 写回）**并做三道校验**：**① `compileall`**（语法错会报）、**② 逐行打印关键行**（用 Python 读，**不用 Read 工具**——Read 的显示也会丢字符）、**③ `git diff --stat`**（变更量对不上）；③ **变异测试前先备份**（`var/_bk_*.py`）——**变异过程中若出错，可以原子回滚**；④ **本次自动恢复**：从备份还原 + `compileall` 通过 + 逐行比对确认零残留 | ① 为什么不能直接信工具的返回：**“已应用”只说明匹配到了，不说明字符完整**（正是它把 `souce`（缺 `r`）写进去的）——必须自己校验；② 为什么不把长行改动放在 Edit 里：中文长行 + 多处重复文本 → `replace_all` 不唯一→ 容易拼错字符，而每一次拼错都要重跑全量回归（**10 分钟+）**；③ 为什么不直接把长行改动放在 Shell 里：**PowerShell 的引号转义会吞掉中文与特殊字符**（已实测：写入的文本与意图不同）→ **一般长行变更统一写成 `var/` 下的一次性脚本**（用 `Path` 绝对路径，不依赖 cwd），再用 Shell 调用它 |
| **16** | **T268.3**（D15 · 人工调整 · **用户拍板**） | **T268.3 从「1 个文件（纯前端 UI）」扩成「后端 + 前端 + e2e」**——D15「人工调整」要求 `adopt_draft` **加覆盖参数** `name` / `description` （**后端**）→ 采纳弹窗（**前端**）→ AC-458 用例（**e2e**）。若并成一个 Task = **6 个文件** → **破 R12「≤ 5」** → 拆成 **T268.3.1（3）/ T268.3.2（2）/ T268.3.3（2）**，**三个各 ≤ 5 ✅**；**依赖严格串行**（T268.3.1 → T268.3.2 → T268.3.3） | ① **R12「单任务 ≤ 5 文件」**：T268.3.1 = 3（`new_drafts.py` / `schemas.py` / `impact_router.py`）、T268.3.2 = 2（`MatchNewDraftPanel.tsx` / `api/index.ts`）、T268.3.3 = 2（新 e2e 文件 + `support.py`）；② **串行不可倒置**：后端没加参数、前端传了也白传；前端没做弹窗、e2e 无从断言；③ **不碰 R24 / N11 / Z16**：三条红线**只锁 `update_draft`**，`adopt_draft` 是**加覆盖参数**（默认 `None` = 不覆盖）**不是改既有行为**；新增 **Z23** 把这条口径写进 plan §4；④ **覆盖参数默认 `None`** → **既有调用行为逐字不变**（用例断言：**不传参时实体名 / 描述 = 草稿行的值**） |
| **17** | **T268.3.1**（D15 · 人工调整 · 后端） | **草稿行不改**（`name` / `description` 不落草稿行）→ **实体用覆盖后的名字** → **审计 `after_data` 必须记「草稿行名 → 实体名」的差异**（新增 `draft_name` + `entity_name` 两个键）<br>**重名检查必须用「覆盖后的名字」**——用 `draft.name` 查重会**漏检**「改名后与既有功能重名」→ 建出**两个同名功能**<br>**空串按「不覆盖」处理**（不是「覆盖成空」）——前端弹窗里用户**清空**输入框就传空串，若当「覆盖成空」→ 实体名**变成空** → **静默的数据损坏**<br>**覆盖参数一路传到三条路径**（`_adopt_function` / `_adopt_feature_point` / `_adopt_process_scenario`）——**三处都要传**，漏一处 → 那条路径不生效 | ① **草稿行是审计痕迹**——`adopted` 之后它要能回答「**模型当时推的是什么**」；改了它就答不出来了 → **「AI 推的 vs 人改的」两件事分开留痕**（这正是「人工调整」的价值所在）；② **重名检查漏检的代价是「建出两个同名功能」**——基线里同名功能会让后续检索出歧义；**变异实测的失败形态是裸的 DB 1062**（不是友好的 `NewDraftDuplicate`）→ **这条钉子必须有**；③ **空串 ≠ 覆盖成空**：前端弹窗清空输入框是最自然的动作，把它当「覆盖成空」= **静默的数据损坏**；④ **三条路径都要传**：**变异测试 B 就是专测「漏传某条路径」**（`description` 覆盖在功能路径生效、在另两条路径失效 → 3 条红） |
| **18** | **T268.3.2**（D15 · 人工调整 · 前端） | ① **多改了 1 个前端文件**（`MatchDraftAdoptModal.tsx` **新建**）——原计划是「`MatchNewDraftPanel.tsx` + `api/index.ts`」**2 个**；实施时把弹窗**拆成独立组件**（**验证约定 §4.3 的「组件职责隔离」**：列表展示与复杂表单必须拆开）→ **3 个**（仍 ≤ 5 ✅）<br>② **多改了 1 个后端文件**（`new_drafts.py`）——**审计缺「模块名 A → B」**：T268.3.1 只记了 `draft_name` → `entity_name`，**没记模块名的差异** → 用户在弹窗里改了归属模块时**审计里看不出来** → 补 `draft_module_name` + `parent_module_name` 两个键（+1 个 helper）<br>③ **3 条既有 e2e 红了**（采纳按钮改为**先开弹窗** → 点完按钮等不到「已采纳…」消息）→ **按验证约定 §4.4.1.1 改了 3 条**（**只加「等弹窗 → 点确认」两步**，**既有断言语义零改动**）<br>④ **多改了 `tests/e2e/support.py`**（加 `adopt_audit` helper——`audit_logs` **没有读端点**，要断言审计只能直连库读）<br>⑤ **T268.3.3 的 e2e 文件提前到本 Task 做了**（原计划 T268.3.3 才建 `tests/e2e/test_match_manual_adjust_ui.py`）——**前端 Task 不做 e2e 就**没法验自己**（验证约定 §2 第 3 条：前台核对是强制的）→ **本 Task 一并做了** （**6 条用例**）<br>⑥ **变异 D 与 E 各撞了一次「假绿」**（铁律九） | ① **拆组件**：`MatchNewDraftPanel.tsx` 原本 585 行，再塞一个「三个字段 + 下拉 + 校验」的弹窗会**超 400 行的拆分阈值**（验证约定 §4.3）——拆出去后主文件只多 ~96 行；② **审计缺模块名差异**是**真缺陷**：「改了归属模块」与「改了实体名」是**两件不同的事**，只记后者就答不出「为什么这个功能归到这个模块」；③ **改 UI 必 grep e2e**（§4.4.1.1）——**三条既有用例的断言是针对「点完按钮就采纳」写的**，UI 改成先开弹窗后**断言对象已经不存在**（**不是断言过期，是行为真的变了**——D15 就是要求「采纳强制确认」）；④ `audit_logs` 只写不读，e2e 只能直连库（与 `count_labels` 同款口径）；⑤ **e2e 与前端是同一条链**——弹窗不验就等于没做（**T268.3.3 因此**空**，只剩「收口」**）；⑥ **变异 D 第一版写成 `confirmAdopt([])`**（空数组 → 一条都不采纳）→ **用例全绿（假绿）**；第二版「拿原值去采纳」但**没带模块** → 后端 400 → **草稿仍 pending → 还是全绿**；**第三版补上 `moduleName` 才抓到**——**教训：变异要走到「采纳真的成功」那一步**才算改到了可观测行为；**变异 E 第一版没被抓到**：既有用例造的草稿**都带 AI 推导的模块名** → 下拉框**永远有值** → `required` 规则**永远不触发** → 补了一条「**没有模块名**」的草稿才验得出；**且那条用例的断言原写法是 `to_have_count(0)`**——Playwright 的 `to_have_count(0)` 在计数当下就是 0 时**立即通过**（**不等消息出现**）→ **又是假绿** → 改成断言**行内校验错误可见**才抓到 |
| **19** | **T269**（G-2 · Prompt 进模板表） | ① **改的是迁移 `0041`，不是新增 `0042`**——原计划只写「读侧从 DB 取」，**没写「迁表那一侧怎么办」**；实施期发现：`0041` 里那份**逐字副本**（**旧正文，缺 `module_name`**）与模块常量**已经不一致**（→ AC-454 三条红）→ **必须把它升成新版**。**为什么改 0041 而不是新增 0042**：本期**尚未收官**（T271 才是收尾）→ 改 0041 等于「**把这一期的迁移一次做对**」；新增 0042 只会让迁移链**多一跳**，而 0042 的内容恰恰是「0041 应该做的事」<br>② **改完迁移文件不会自动改库**（`0041` **已经跑过**，三库 head 都是 0041）→ **必须手工把四个库的模板正文同步成新版**（`clean` / `v2` / `e2e` 幂等 upsert + `aitest_copilot_test` 先 `alembic upgrade head` 0040→0041）——**这是「改已跑过的迁移」的必然连带**（写进 §3.6 铁律区）<br>③ **一条用例的前提写错了**（唯一键撞 1062）——我以为「同名可能有多版、读侧取版本号最高」；**实际唯一键 `uk_ptemplates_type_name` = `(task_type, name)` → 同名只可能有一行**，`version_no` 是**就地自增**（不新增行）→ 改写成「**同名只有一行 + 改那一行 → 读侧立刻读到改后的**」<br>④ **读侧放在 `service.py` 而不是 `match_semantic.py`**——`complete_details` 是**纯函数**（既有 10 条用例**零改动**靠的就是这一点）→ **不能给它加必填的 `session` 参数**（R19）→ **取库的动作放在有 session 的调用方** | ① **本期未收官** → 改 0041 是「把这一期的迁移一次做对」；新增 0042 会让迁移链多一跳，而它做的事**正是 0041 该做的**；② **改已跑过的迁移 ≠ 库会自动跟着变**——**必须显式同步已存在的库**（本次同步了四个）；③ **「同名多版」在当前表结构下**不存在**（唯一键钉着）——**假设错了 → 用例直接撞 1062**（**教训：造「不存在的数据形态」之前先看表结构**）；④ **纯函数的签名不能为了连库而改**——**取库放在调用方**，既有纯函数用例就能零改动（与 `complete_descriptions` 薄包装是同一手法） |
| **20** | **T271**（收尾 · 真实文档重跑） | **真实文档重跑跑了八版脚本**（`var/_t271_real_doc{,2,3,4,5,6,7,final}.py`，每一版都留了证据），挖出**两条「真实链路上不成立」的存量事实**——**都不是本期引入**，但**不查清就会把「e2e 全绿」当成「功能可用」**：<br>**① ④段逐跳置信度在真实链路上恒空**：`expand_scope` 的扩散路径**排除根章自己**（下游 `if path.to_chapter_id in roots: continue`；上游的 `hit_ids` 同样排除 roots），而结果行的 `root_chapter_id` **恒是分析根**（实体只从分析根抽取）→ `scope.path_for(root)` **恒为 `None`** → 落库时 `graph_path` / `hop_confidence` **恒为 `NULL`**。**全表实测 653 行 `graph_path` 皆 `NULL`**；运行时探针确认「根章 `path_for` 全为 `None`」而**非根章**有值（`(53340, 53348)` · 逐跳 2 段 · 置信 `1.0 → 0.95`）→ **根因是 15 期 T236.2 的存量设计事实**，本期**零改动**（改了会动 15 期的扩散语义 → 破 R21 / Z21）→ ④段正确性由 **e2e**（`test_match_hop_confidence_ui.py` 4 条）+ **后端单测**（AC-442 / AC-443）覆盖，**真实链路覆盖登记到 16 期**。<br>**② 「变更 / 受影响」类结果行在真实链路上落不了库**：匹配模板「增量分析·匹配助手·防呆」（`0037` 播种 · `version_no=2`）的**输出契约只有 5 个键**（`match` / `has_history` / `impact_level` / `confidence` / `reasons`），**没有 `matched_target_id` / `matched_target_type`** → 真实模型判 `modify` 时**给不出目标 id** → 落库前越界校验（AC-375）把整条**丢弃**（`MATCH_TARGET_OUT_OF_CANDIDATES`）→ **撤销闭环在真实链路上验不到**（**15 期偏差 #12 已登记过这件事**）→ 由 **e2e**（`test_match_revoke_ui.py`）覆盖；**修法**（模板升 `version_no=3` 补两个键）登记到 16 期。<br>**另外两条「差点误判」的坑**：**③ MySQL 的 JSON `null` 读出来是字符串 `'null'`** → `if raw:` **truthy** → 脚本误报「有逐跳 19 行」（实际 0 行）→ **一律用 `JSON_TYPE(...) = 'ARRAY'` 判**；**④ 换项目不解决 ①**（32529 图快照 0 条边 → 32530 有 47 条边 → ④段**仍 0 行**）→ 排除了「数据前提」的解释，才定位到产品逻辑。**判 `new` 是对的**：13381 跑同样这批章 → 模型判 `new`（**文件分享在基线里确实不存在**）→ 反证 13370 那轮的 9 条 `changed` 是 **15.5 hotfix 之前**「L2 护栏越权改判」的产物 | ① **「e2e 全绿」≠「真实链路可用」**——e2e 的 seed 数据是**自己造的**，它能构造出「`graph_path` 与 `hop_confidence` 逐位对应」的行，但**真实链路根本产不出这种行**；**收官的真实文档重跑是唯一能发现这类问题的手段**（真实代码 + 真实数据 + 真实模型）。<br>② 存量事实**不擅自修**——本期是「增量分析·证据与纠错闭环」，改 15 期的扩散语义（`expand_scope` 的根章排除逻辑）会**破 R21 / Z21**（`graph_walk.py` 只允许加字段不改算法）→ **登记到 `PROGRESS.md`「下期规划 / 技术债」**，由用户决定是否开 16 期。**候选修法**（未拍板）：让结果行记**扩散命中章**的链路（需要「实体归属章」与「传导链落点」解耦），或在 `scope-tree` 的章节树上按 `scope.hops_for` 直接渲染④段（不落库）。<br>③ ③ 两条是**脚本 bug 不是产品 bug**，但同样值得记：**MySQL 的 JSON `null` 是字符串**（`'null'` 是 truthy）→ 任何「这个 JSON 字段有值吗」的判断**都要用 `JSON_TYPE`**，不能用 Python truthy；**换项目不解决问题**这件事**只有靠「排除法」才想到**——先排数据前提（换项目）、再排产品逻辑（运行时探针）。 |
