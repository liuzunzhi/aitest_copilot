# 17 期 · 基线语义回正与匹配可审（tasks）

> **spec**：`specs/17-baseline-semantics-and-match-review/spec.md`
> **plan**：`specs/17-baseline-semantics-and-match-review/plan.md`
> **方案稿**：`.trae/documents/17-baseline-semantics-and-match-review.md`（已拍板，REV-1 ~ REV-3）

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| **任务号区间** | **T283 ~ T294**（**其中 T289 拆 T289a / T289b**——用户 2026-12-24 拍板；16 期收官 T282） |
| **AC 区间** | **AC-483 ~ AC-505**（**23 条**，连续，**无缺号**；16 期收官 AC-482） |
| **迁移 head（本期开始前）** | **`0042`** |
| **迁移 head（本期目标）** | **`0044`**（**新增两条迁移**：<br>**`0043`** = 只加列（4 张表 × 2 列 + `incremental_match_results` × 4 列 = **12 次 `add_column`**）<br>**`0044`** = 只改模板正文（推导模板 V4 + 匹配模板 V4，**零 DDL**）） |
| **迁移的不可动文件** | **`0029` / `0030` / `0037` / `0040` / `0041` / `0042` 零改动**（R22）——它们是**历史快照**；`0042` 的降级护栏在正文升到 V4 后**会抛错**（**这是预期行为**，历史迁移只在旧版本区间内有效）→ **还原责任由 `0044` 承担** |
| **`0044` 的降级口径** | 匹配模板还原到 **V3**（`0042` 的 `MATCH_SYSTEM_PROMPT_V3` 常量，逐字）；推导模板还原到 **V3**（`0042` 的推导模板 V3 常量，逐字）。**两条断言独立写、互不合并** |
| **后端全量基线** | **2971 passed / 1 failure / 0 errors / 0 skipped**（16 期收官实跑 2026-12-24，干净库 `aitest_copilot_clean`，**串行** 15m10s；**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`——**stash 复核过**：干净树上单跑**仍红** → **非本期引入**；本期对 `app/automation/` 与 `tests/automation/` **零改动**） |
| **增量模块基线** | `tests/incremental` **1425 passed / 0 failed**（16 期 T278 收官实跑） |
| **基线模块基线** | `tests/baselines` 以 16 期收官全量为准（**本期 T285a / T285b / T286 / T287 会改它**，跑前先记基线数字） |
| **e2e 基线** | **171 条**（16 期收官实跑 **171 passed / 4 failed**；**4 条是登记在册的存量红** `ac_31_lifecycle` / `ac_33_34_archived` / `ac_194_link_case_and_run_report_ui` / `ac_194_automation_full_flow`，**已单独复跑确认**，**不新增**） |
| **前端基线** | `npm run build` 零报错；`npm run lint` **33 warnings / 0 errors**，本期**零新增** |
| **契约脚本基线** | `EXPECTED_ENDPOINTS = 20`、`EXPECTED_PAIRS = 32` —— **本期：新增 1 个端点 → 20 → 21；补进 4 对基线实体（基线三层 + `DeriveCandidateOut`）+ 1 对改判 → 32 → 37**（T285b 补 4 对 → 36；T291 补 1 对 → 37） |
| **干净库 / e2e 库** | `aitest_copilot_clean` / `aitest_copilot_e2e`（`scripts/run_e2e.py` 自动处理） |
| **已知存量红** | ① e2e `test_ac_31_lifecycle` ② e2e `test_ac_33_34_archived` ③ e2e `test_ac_194_link_case_and_run_report_ui`（环境存量） ④ e2e `test_ac_194_automation_full_flow`（并发 flaky） ⑤ 后端 `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`（**不修、不阻塞交付**） |
| **本期范围** | **10 件事**：17-11 → 17-12 → 17-13 → 17-15 → 17-14 → 17-16 → 17-17 → 17-8 → 17-9 → 17-10（**17-6 已移出 18 期，与 17-16 解耦**——评审 M-1；见 spec §0.2 / §11） |
| **用户已同意的既有测试改动** | **E-1 / E-2 / E-3**（spec §7.2）——**在 T289b 执行**，改断言不删用例、记偏差 |
| **执行前已拍板** | **D10 ~ D13**（原 plan §4 的 Q1 ~ Q4，2026-12-24 用户拍板）——**执行期不再有「待定项」**（见 spec §3.0 / §14.1） |

### 0.1 本期总红线（每个 Task 都要守）

| # | 红线 | 怎么验 |
|---|---|---|
| **R19** | **全界面可读性**：内部枚举码 / 下划线机器码 / 裸 ID **禁止上界面**；原码仅留库；Tooltip 只显中文说明；裸 ID 查不到统一显示「—」；UI 任务的 e2e 必须断言界面不出现机器码 | e2e 断言 + 逐界面截图核对（AC-500） |
| **R20** | **零物理删除**：存量对象、存量结果行、存量标签**一律不删**；存量 `description` / 三字段**不回填、不改写** | `git diff` 扫 `delete(` / `.delete()`；断言存量行数不变 |
| **R21** | **新列恒为 `NULL`**：新增的列**不带 `server_default`**、不收紧 NOT NULL、不做存量回填 | 迁移文件审查 + 新库验证 + 存量库抽样断言 |
| **R22** | **历史迁移零改动**（`0029` / `0030` / `0037` / `0040` ~ `0042`） | `git diff b10a040 HEAD` 范围为空 |
| **R23** | **归并不误合**：同域判据必须有**对例**（负例必测）；归并**不换挂功能点**；**跨模块先迁后合**（不跨模块直接合） | 单测（AC-486 / AC-487） |
| **R24** | **补全调用次数不变**：触发放宽后**每批仍是 1 次**补全调用 | `llm_run_logs` 调用数断言（AC-493） |
| **R25** | **契约锚点同步登记**：新增端点 / 新增响应字段**必须同步** `check_frontend_contract.py` 的期望数量锚点，并做**变异测试** | 契约脚本 + 变异 |
| **R26** | **改判留痕不可丢**：人工改判必须写 `overridden_from` + `incremental.match.override` 审计（**字段结构见 spec §3.6**）；**`category` 不改**；**已固化标签不动**；**目标必须同项目基线**（D10：跨项目 / 跨版本 → 400，前端过滤 + 后端校验） | 单测（AC-495 / AC-501 / AC-503） |
| **R27** | **本期不动护栏词表与判定条件**（**17-6 移出 18 期**）——护栏三张词表**逐字不变**、判定顺序**逐字不变**、**剔除条件也不动**（本期只做护栏的**呈现**可读化 + 人工改判入口） | 断言三张词表字面量未变 + `filter_candidates` 的剔除条件未变 |
| **R28** | **推导调用次数不变**：跨章上下文只改 prompt 内容，**不改调用次数**（N 章 = N 次） | `llm_run_logs` 调用数断言（AC-488） |
| **R29** | **既有 testid 零改名**（展示项删除需逐条 grep e2e 并登记偏差 —— 波及面清单见 spec §7.2，**3 文件 6 行**） | `git diff -U0 web/src/pages/**` 只应出现新增行 |
| **R30** | **单任务改动文件数 ≤ 5**（**只计代码 + 测试文件**；三件套回填**不计入**——沿用 16 期 R14 口径） | 逐提交 `git diff --stat`（剔除三件套） |
| **R31** | **迁移职责单一**：`0043` **只加列**（零模板变更）、`0044` **只改模板正文**（零 DDL）；**降级断言分开写**（`0043` 断言列没了 / `0044` 两条独立断言模板正文 == V3） | 迁移文件审查 + 往返测试（AC-504） |
| **R32** | **疑似跳转标记不加列、不进契约**：只落 `baseline_derive_candidates.rationale` 的文本前缀；**`0043` 不得为此新增任何列**；`DeriveCandidateOut` **不加字段** | **① 断言候选表列集合与 `0043` 迁移后逐项相等**（`0043` 已给候选表加 `function_desc` / `api_info`；**`0043` 之后未再因疑似跳转新增任何列**）**② 断言 `rationale` 含 `【疑似跳转】` 前缀**（命中兜底条件时前缀在、模型原文在） |
| **R33** | **契约键两处完全相等**：修复后 `output_keys == template_keys`（**零差集**）；**不得保留**「只在末尾段出现」的登记差异 | 单测（改造后的 `test_two_places_share_the_same_contract_keys`，AC-492） |
| **R34** | **模板 V3 原句逐字保留**：V4 只**追加**，规则 5 / 7 / 10 是**追加句**（不是改写）；降级必须**逐字还原到 V3** | 模板正文断言 + 迁移往返（AC-484） |

### 0.2 本期执行的特殊约定

| # | 约定 | 说明 |
|---|---|---|
| **1** | **`0043` 与 `0044` 分别独立提交** | R31：职责单一，**失败面可定位** |
| **2** | **模板正文走迁移，不手工同步五库** | 沿用 16 期 §1.3 的做法（手工改存量库 → 新装库拿到的仍是旧正文） |
| **3** | **既有 e2e 改动只在 T289b 一次做完** | E-1 / E-2 / E-3 **用户已同意**；**改断言不删用例 + 记偏差**（§6.2） |
| **4** | **17-8 必须与 T292 合并** | 两者改同一批文件（`MatchEntityTable.tsx` / `MatchTraceDrawer.tsx` / `matchMeta.ts`）→ 拆开就是同一文件改两遍 |
| **5** | **17-9 必须与 T293 合并** | 同文件（`MatchDiscardedPanel.tsx`） |
| **6** | **D10 ~ D13 已拍板，执行期不再征询** | Q1 → **D10**（目标同项目基线 / 跨项目跨版本不可选）· Q2 → **D11**（改判后自动勾选 / 撤销恢复）· Q3 → **D12**（候选抽屉纯文本提示）· Q4 → **D13**（无 approved revision 显示「待分配」）——见 spec §3.0 / §14.1 |

---

## 1. 执行约定

> **引用** `specs/验证约定.md`（铁律），**不复制**。

### 1.1 通用

1. **开跑前环境自检**：`.\.venv\Scripts\python.exe scripts\dev_check.py`（跑 e2e 加 `--expect-db e2e`）。
2. **任何连库的命令先显式设 `$env:DB_DSN`**——不设它默认连远程库。
3. **后端全量必须串行**（`-n auto` 会 Deadlock）；用 `--junitxml` 读数字；**不在命令行重复给 `-q`**。
4. **严禁修改既有测试来「强行通过」**：若是新代码导致老测试失败 → **修代码**；若是老测试真过期 → **在汇报里显式说明原因，经用户同意后**才改（spec §7.2 已登记本期**用户已同意**的 3 处）。
5. **每 Task 完成后先回填再汇报**（`tasks.md` §5 / §6 + `spec.md` / `plan.md` 按需做**事实修正**）。
6. **每个 Task = 一个提交**；**按 T 号从小到大推进**，不得跳号回头。
7. **文件数红线口径**：R30「单任务改动文件数 ≤ 5」**只计代码 + 测试文件**；三件套文档回填**不计入**红线。

### 1.2 前台验证约定（本期有前端改动 → 必做）

**三层口径，缺一不可**（`specs/验证约定.md` §4）：

| 层 | 做什么 |
|---|---|
| **① 自动 e2e** | Playwright 实跑，**不许推断** |
| **② 截图核对** | 关键界面截图到 `.screenshots/T28x/`，**逐张看过**（无折行 / 错位 / 空白） |
| **③ 人工核对** | 界面文案**读一遍**（中文表达是否说得清） |

**本期的前台 Task**：T289a / T289b / T292 / T293 / T294。

### 1.3 模板正文改动的特殊约定（本期新增迁移 `0044`）

1. **正文改动一律走 `0044`**——不手工改存量库（16 期教训）。
2. **两套模板各升一版**（推导模板 V3→V4、匹配模板 V3→V4）——**编号各自独立**（两张表的两个模板）。
3. **V4 只追加，不改写**（R34）——规则 5 / 7 / 10 是**追加句**。
4. **降级两条独立断言**（R31）：匹配模板 == `0042` 的 `MATCH_SYSTEM_PROMPT_V3`；推导模板 == `0042` 的推导模板 V3。
5. **降级到 V3 不是 V2 / V1**——`0044` 只负责 V4 ↔ V3，**不负责更早的版本**。

---

## 2. 任务拆分

### T283 · 迁移：新增 `0043`（只加列，零模板变更）

> **对应 AC**：AC-483 / AC-504 · **红线**：R21 / R22 / R31

| 项 | 内容 |
|---|---|
| **做什么** | ① **迁移 `0043`**：<br>· **结构列**：4 张表（`baseline_modules` / `baseline_functions` / `baseline_feature_points` / `baseline_derive_candidates`）各加 `function_desc` + `api_info` → **8 次 `add_column`**<br>· **改判留痕列**：`incremental_match_results` 加 `overridden_from` / `override_note` / `overridden_at` / `overridden_by` → **4 次 `add_column`**<br>合计 **12 次**；**全部可空、无 `server_default`、无 CHECK、不收紧 NOT NULL**<br>② **ORM**：3 个模型文件加列 + `comment=` 与迁移**逐字一致**<br>③ **迁移往返测试**（新建 `tests/migrations/test_0043_*.py`） |
| **改哪些文件** | `migrations/versions/0043_*.py`（新建）· `app/models/baseline.py` · `app/models/baseline_derive.py` · `app/models/incremental.py` · `tests/migrations/test_0043_*.py`（新建） |
| **不改什么** | ① **零模板变更**（`0043` 里**不得出现** `prompt_templates` 的 UPDATE）；② 零新表；③ 存量零回填；④ 历史迁移零改动 |
| **验证** | ① `alembic heads` = `0043 (head)`；② **往返**：`upgrade head` → `downgrade 0042` → **断言这 12 列都没了** → `upgrade head`；③ **新库验证**：全新空库 `upgrade head` → 12 列存在且**全为 `NULL`**；④ **存量抽样**：开发库里存量行的 12 个新列**全为 `NULL`**；⑤ `alembic check` **零漂移**（`comment=` 与 ORM 逐字一致） |
| **变异** | **M1**：给 `function_desc` 加 `server_default=''` → 存量抽样断言 → **红**<br>**M2**：`downgrade` 少删 `api_info` → 往返后列仍在 → **红** |
| **红线自检** | R21（无 `server_default`）· R22（历史迁移零改动）· **R31（零模板变更）** · R30（文件数） |

**⚠️ 注意**：`0043` 与 `0044` 是**两条独立迁移**，`0044.down_revision = "0043"` → **本 Task 结束时 head 是 `0043`，不是 `0044`**。

---

### T284 · 迁移：新增 `0044`（只改模板正文，零 DDL）

> **对应 AC**：AC-484 / AC-504 · **红线**：R22 / R31 / R34

| 项 | 内容 |
|---|---|
| **做什么** | ① **推导模板**「基线推导·文档结构抽取」V3 → **V4**：<br>· JSON 输出契约扩到 5 字段（加 `function_desc` / `api_info`）<br>· **规则 5 / 7 / 10 的追加句**（V3 原句**一字不动**）<br>· **新增规则 12**（字段分工）+ **规则 13**（接口信息 + 接口不独立成功能）——编号**接在 V3 的 11 之后**；**规则 13 写清 `api_info` 格式：四段（接口路径 / 请求方式 / 请求数据 / 返回数据）各占一行、用换行分隔、不用分号、不带编号**（评审 S-1 · 零前端改动）<br>② **匹配模板**「增量分析·匹配助手·防呆」V3 → **V4**：追加【模块名用词约束段】（含 `target_module_name` 的填法说明，**与 `OUTPUT_REQUIREMENT` 逐字同构** + 用词约束两条）<br>③ **降级两条独立断言** |
| **改哪些文件** | `migrations/versions/0044_*.py`（新建）· `tests/migrations/test_0044_*.py`（新建） |
| **不改什么** | ① **零 DDL**（`0044` 里**不得出现** `op.add_column`）；② **不改 `match_prompt.py`**（`OUTPUT_REQUIREMENT` 已有 `target_module_name`，本期只改模板正文 + 钉子测试）；③ 不改 `0043` |
| **验证** | ① `alembic heads` = `0044 (head)`；② **往返**：`upgrade head` → `downgrade 0043` → **两条独立断言**：<br>· 匹配模板正文 **== `0042` 的 `MATCH_SYSTEM_PROMPT_V3`**<br>· 推导模板正文 **== `0042` 的推导模板 V3 常量**<br>→ `upgrade head` → 正文 == V4；③ **V3 原句逐字保留**：断言 V3 的规则 5 / 7 / 10 原句**在 V4 里逐字存在**（R34）；④ **规则 12 / 13 存在**且编号接在 11 之后；⑤ **新库验证**：全新空库 `upgrade head` → 两套模板 `version_no == 4` 且正文 == V4 常量 |
| **变异** | **M3**：降级不还原到 V3（把 downgrade 常量改成 V4）→ 往返断言 → **红**<br>**M4**：V4 改写规则 10（原句被替换）→ V3 原句逐字断言 → **红** |
| **红线自检** | R22 · **R31（零 DDL）** · **R34（V3 原句逐字保留）** · R30 |

---

### T285a · 后端（4 文件）：schema + 服务层读写（新列贯通 4 层）

> **对应 AC**：AC-483 · **红线**：R20 / R21 / R29
>
> **拆分依据**（用户 2026-12-25 拍板）：原 T285 含契约脚本 + 前端 TS 共 6 文件 → **超 R30**；
> 拆 **T285a（后端 4 文件，不动契约脚本）** / **T285b（`web/src/api/index.ts` + 契约脚本 2 文件）** → 各自 ≤ 5，**不登记偏差**。

| 项 | 内容 |
|---|---|
| **做什么** | ① **schema**：`app/baselines/schemas.py` 的 10 个模型（`ModuleCreate/Update/Out`、`FunctionCreate/Update/Out`、`FeaturePointCreate/Update/Out`、`DeriveCandidateOut`）各加 `function_desc` / `api_info`（`max_length=500`）；<br>② **服务层**：`app/baselines/service.py` 的读侧（`list_modules` / `list_functions` / `list_feature_points` / `_collect_structure` 快照 / `get_derive_detail` 候选）+ 写侧（`create_*` / `update_*`）；<br>③ **router**：`app/baselines/router.py` 透传（**零新增端点**）；<br>④ **不动契约脚本**（锚点保持 32、脚本保持绿）——补 4 对 `PAIRS` 与 M18 移到 **T285b** |
| **改哪些文件** | `app/baselines/schemas.py` · `app/baselines/service.py` · `app/baselines/router.py` · `tests/baselines/test_structured_fields.py`（新建） |
| **不改什么** | ① **零新增端点**（`EXPECTED_ENDPOINTS` 不变）；② `description` 的列名与语义不动；③ 不改 `app/baselines/new_drafts.py` 写路径；④ **不动 `scripts/check_frontend_contract.py`**（T285b 才改） |
| **验证** | ① 单测：模块 / 功能 / 功能点 / 候选 四层的**新建 → 读 → 改 → 再读** 往返一致（两个新字段各自断言）；② **快照测试**：`_collect_structure` 的 `structure_json` 里含两个新字段（**历史快照不丢信息**）；③ **不传 = 不改**（与 `description` 同口径：`if ui_elements is not None` 的写法）；④ 契约脚本仍 32 对、跑绿 |
| **红线自检** | R20（零删除）· R21 · R29 · R30（4 文件） |

---

### T285b · 前端类型 + 契约锚点（2 文件）：PAIRS 补 4 对（32 → 36）+ 变异 M18

> **对应 AC**：AC-483 · **红线**：R25 / R30

| 项 | 内容 |
|---|---|
| **做什么** | ① `web/src/api/index.ts`：3 个基线 TS 类型（`BaselineModule` / `BaselineFunction` / `BaselineFeaturePoint`）各 +2 字段（`function_desc` / `api_info`）；`BaselineDeriveCandidate` 补 2 新字段 + **补齐 3 个历史字段**（`ui_elements` / `constraints` / `expected_results`）；<br>② `scripts/check_frontend_contract.py`：**扩展数据源读取 `app/baselines/schemas.py`**（当前只读 `app/incremental/schemas.py`）；**4 对基线实体**（`BaselineModule` / `BaselineFunction` / `BaselineFeaturePoint` / `DeriveCandidateOut`）补进 `PAIRS` → **`EXPECTED_PAIRS` 32 → 36**（评审 M-2；此时改判端点还没做，`EXPECTED_ENDPOINTS` 仍是 20） |
| **改哪些文件** | `web/src/api/index.ts` · `scripts/check_frontend_contract.py`（**恰好 2 个**） |
| **不改什么** | ① **零新增端点**（`EXPECTED_ENDPOINTS` 保持 20）；② 不改后端 schema / service / router |
| **验证** | ① **契约脚本跑绿**：`EXPECTED_ENDPOINTS` 仍是 20、`EXPECTED_PAIRS` 32 → **36**（+4 基线实体）；② **变异测试 M18**：故意改坏前端 TS 类型的一个字段名（如 `function_desc` → `functionDesc`）→ 契约脚本**报红**，还原后复绿（R25）；③ `npm run build` + `npm run lint` 确认无新增报错/警告 |
| **变异** | **M18**：前端 TS 类型漏改一个字段名 → 契约脚本字段比对 → **红**（补进 PAIRS 后基线三层与候选受机器保护） |
| **红线自检** | R25（契约锚点 + 变异）· R30（2 文件） |

---

### T286 · 后端：推导链路贯通（候选带新字段 + 增量候选清单）

> **对应 AC**：AC-485 · **红线**：R20 / R29

| 项 | 内容 |
|---|---|
| **做什么** | ① `app/baselines/derive.py`：`CandidateNode` 加两字段 → `_normalize_node` 读（`_clip` 规则与 `description` 一致：strip → 空串转 `None` → 截断到 500）→ `parse_modules` 契约扩到 5 字段；<br>② 候选落库：`baseline_derive_candidates` 写入两个新字段；<br>③ **采纳链路**：`service.py` 的 `adopt_derive_candidates` 把两个新字段写进结构表（与三字段同款写法）；<br>④ `app/incremental/context.py`：`BaselineTarget` 加两字段 → `_structured_parts` 渲染 → **预算比例按结构化字段降档** |
| **改哪些文件** | `app/baselines/derive.py` · `app/baselines/service.py` · `app/incremental/context.py` · `tests/baselines/test_structured_fields.py`（或新建 `test_derive_fields.py`） |
| **不改什么** | ① 不改 `normalize_name`；② 不改护栏词表；③ 不改候选清单的**字段数量**（`serialize_candidates` 仍是冻结的 9 字段格式 —— 16 期 D12 的约定） |
| **验证** | ① 单测：给定含 `function_desc` / `api_info` 的模型输出 → 候选里两字段有值；② **接口信息不落补充说明**（AC-485）：给定 `api_info` 有值的候选 → **`description` 不含接口路径**；③ 采纳后结构表的两字段**与候选逐字一致**；④ **增量候选清单**渲染含新字段（`render_baseline_brief` 的行里有「功能描述：…」「接口信息：…」） |
| **红线自检** | R20 · R29 · R30 |

---

### T287 · 后端：同域归并判据 + D7 跨模块先迁后合

> **对应 AC**：AC-486 / AC-487 · **红线**：R23

| 项 | 内容 |
|---|---|
| **做什么** | ① **同域映射表**（有限枚举）：`login`→登录、`qrlogin`→二维码登录、`file/upload`→上传、`file/download`→下载、`file/newDir`→新建文件夹、`file/movefile`→移动文件、`file/delfile`→删除文件、`file/search`→搜索文件；<br>② **判据纯函数**（三层判据 ① / ② / ③ + 步骤 1 ~ 5 的执行顺序，见 spec §3.3）；<br>③ **D7 跨模块迁移**（步骤 3）：接口型功能（+ 其功能点）迁到业务功能所在模块 + 写 `moved_from_module_id`；<br>④ **步骤 5 保险**：功能点总数变化 / 父功能改变 → **整对回滚** |
| **改哪些文件** | `app/baselines/derive.py` · `tests/baselines/test_derive_merge.py`（新建） |
| **不改什么** | ① **不改 `normalize_name` 的既有语义**（16 期 R5：幂等 + 有对例）；② **不引入额外模型调用**（16 期 R6）；③ 不改存量数据 |
| **验证** | ① **正例**：`/login` + 「账号密码登录」→ 归并后接口并入业务功能（`api_info` 追加）；② **负例**：`/login/log` **不**被合并成「登录日志」（映射表不泛化）；③ **跨模块**：接口型功能在模块 A、业务功能在模块 B → 归并后**两者同模块**且**功能点仍在接口型功能下**（**不跨模块换挂** → 16 期 R13 仍成立）；④ **保险**：构造一个会让功能点总数变化的输入 → **整对回滚**（不归并）；⑤ **幂等**：对同一棵树跑两次 → 结果一致；⑥ **`normalize_name` 的既有单测零改动通过** |
| **变异** | **M5**：映射表泛化（`/login/log` 也映射）→ 负例断言 → **红**<br>**M6**：跨模块直接合（去掉步骤 3 的迁移）→ 功能点父功能 / 模块归属断言 → **红**<br>**M7**：步骤 5 保险失效 → 功能点总数断言 → **红** |
| **红线自检** | **R23（对例必测 + 先迁后合）** · R30 |

---

### T288 · 后端：跨章上下文 + 疑似跳转标记

> **对应 AC**：AC-488 / AC-489 · **红线**：R28 / R32

| 项 | 内容 |
|---|---|
| **做什么** | ① **跨章上下文**（`build_user_prompt` 加两段，**追加在章节正文之前**，既有段落顺序不动）：<br>· 【相邻章标题】（上一章 / 本章 / 下一章，**只给标题不给正文**）<br>· 【已产出的模块名】（本次推导到目前为止，**上限 20 个**）<br>② **逐章滚动更新**（`run_derive` 每章处理完并入清单）；<br>③ **疑似跳转兜底**：三条件全满足 → 落库前给 `rationale` 加 `【疑似跳转】` 前缀（**不加列、不进契约、不自动归并 / 不丢弃**） |
| **改哪些文件** | `app/baselines/derive.py` · `tests/baselines/test_derive_context.py`（新建）—— **不含 `app/baselines/service.py`**（评审 S-3：`_MergedTree` 自带模块名，无需 service.py 传清单） |
| **不改什么** | ① **不改逐章独立调模型的架构**（仍 N 次调用）；② **不引入额外模型调用**；③ **不改章节正文的截断逻辑**（上下文从既有 `max_chars` 预算里出，**超限时先截上下文再截正文**）；④ **不加任何列**（R32） |
| **验证** | ① 单测：user prompt **含两段上下文**（相邻章标题 + 已产出模块名）；② **调用次数不变**（R28：`llm_run_logs` 断言 N 章 = N 次）；③ **疑似跳转**：三条件全满足 → `rationale` **含 `【疑似跳转】` 前缀**且**模型原文仍在**；缺任一条件 → **不打前缀**；④ **R32 两条**：**候选表列集合与 `0043` 迁移后逐项相等**（`0043` 已加 `function_desc` / `api_info`；**`0043` 之后未再因疑似跳转新增任何列**）+ **`rationale` 含前缀**；⑤ **D12 验证（零前端改动）**：既有 `web/src/pages/baselineDeriveNodes.tsx` 的 `rationaleHint`（`<Tooltip title={candidate.rationale}>`）**已直接渲染 rationale** → 前缀**自然显示**，**不加 Tag、不加 testid** |
| **变异** | **M8**：上下文段不含已产出模块名 → prompt 断言 → **红**<br>**M9**：疑似跳转条件放宽（去掉任一条件）→ 误标断言 → **红** |
| **红线自检** | **R28（调用次数不变）** · **R32（不加列 / 前缀断言）** · R30 |

---

### T289a · 前端（4 文件）：详情面板三层统一 + 表单两字段 + 下掉「第 N 版」

> **对应 AC**：AC-490 / AC-491 · **红线**：R29 · **文件数**：4（≤ R30 上限）→ **不登记偏差**
>
> **拆分依据**（用户 2026-12-24 拍板）：原 T289 涉及 5 前端 + 3 e2e = 8 文件 → 超 R30。
> **拆两个提交**：**T289a** = 前端 4 文件 / **T289b** = e2e 3 文件 → 各自 ≤ 5，**符合 R30**。
> **2026-12-25 调整**：`web/src/api/index.ts` 提前到 **T285b**（配合契约脚本 PAIRS 补 4 对），T289a 剩 4 文件。

| 项 | 内容 |
|---|---|
| **做什么** | ① `web/src/pages/BaselineDetailPanel.tsx`：三层**公共行集合统一**（功能描述 → 界面元素 → 约束条件 → 接口信息 → 预期结果 → 补充说明 → 基线版本 → 标签 → 状态 → 创建时间 → 来源类型）+ **层级专属行**（模块：功能数 / 排序；功能：所属模块 / 来自模块；功能点：所属功能）+ **下掉功能层的「版本（第 N 版）」行**；<br>② `web/src/pages/baselineTreeNodes.tsx`：**下掉功能行的「第 N 版」Tag**；<br>③ `web/src/pages/ProjectBaselineTree.tsx`：把**生效 revision** 的 `version_no` 传给详情面板（**取 `revisions[0]`**——该列表拉取时**已带 `status:'approved'` 过滤**，`ProjectBaselineTree.tsx:190-196`，**不再二次筛**，零后端改动）；**无 approved revision → 显示「待分配」**（D13，复用 `baselineShared.ts:7-9` 的 `formatSnapshotVersion`）；<br>④ `web/src/pages/ProjectBaselineTreeDialogs.tsx`：表单加 `function_desc` / `api_info` 两个 `Form.Item` + **`description` 的 placeholder 改文案** |
| **改哪些文件** | `web/src/pages/BaselineDetailPanel.tsx` · `web/src/pages/baselineTreeNodes.tsx` · `web/src/pages/ProjectBaselineTree.tsx` · `web/src/pages/ProjectBaselineTreeDialogs.tsx`（**恰好 4 个**；`web/src/api/index.ts` 已由 T285b 完成） |
| **不改什么** | ① **既有 testid 零改名**（`baseline-detail-ui-elements` / `-constraints` / `-expected-results` / `-description` 一律不改名）；② **不改 `baseline_functions.version_no` 列与行为**（API 仍返回、编辑仍 +1）；③ 不改 `app/`（**零后端改动**） |
| **验证** | ① **e2e（AC-490）**：模块 / 功能 / 功能点 三层**公共行集合一致**（各 3 个 testid）+ **三层都显示「基线版本」**（同一 `version_no`）；**无 approved revision → 「待分配」**（D13）；② **e2e（AC-491）**：功能层与树节点**都不含「第 N 版」**；③ **UI 只验「『第 N 版』不再出现」**；④ 截图：三层各一张 + 表单一组 → `.screenshots/T289a/` |
| **红线自检** | **R29（既有 testid 零改名）** · **R30（4 个文件，符合上限）** |

---

### T289b · e2e（3 文件）：E-1 / E-2 / E-3 改断言（**用户已同意 · 不删用例 · 记偏差**）

> **对应 AC**：AC-505 · **红线**：R29 · **文件数**：3（≤ R30 上限）→ **不登记偏差**

| 项 | 内容 |
|---|---|
| **做什么** | **E-1 / E-2 / E-3 三处既有 e2e 改断言**（见下表）；**不删用例**；**记偏差**（§6.2 第 1 条） |
| **改哪些文件** | `tests/e2e/test_baseline_tree_edit_ui.py`（E-1）· `tests/e2e/test_baseline_detail_ui.py`（E-2）· `tests/e2e/test_baselines_ui.py`（E-3） |
| **既有 e2e 的 3 处改动（用户已同意）** | **E-1** `test_baseline_tree_edit_ui.py:187` → 断言**功能名** + `not_to_contain_text("第 2 版")`；**把「版本号 +1」验证改到 e2e 内 API 回查**——**`_assert_created` 的 expected 加 `version_no: 2` 断言落库值**（`api.ctx.get(path)` 逐字段断言，`test_baseline_tree_edit_ui.py:76-81`）；**不改 helper 实现**、**不是删掉**<br>**E-2** `test_baseline_detail_ui.py:287` → `to_contain_text("基线版本")`（**语义更强**）<br>**E-3** `test_baselines_ui.py:459` + 4 处计数 → 改用**功能行可见性**；**必须有区分力**：**断言筛选后行数 < 筛选前行数，或具体 N 行可见**（**不能只断言「行可见」**——否则筛选前后都是可见、断言恒真、筛选没生效也测不出来） |
| **验证** | ① **AC-505**：**e2e 内 API 回查**——`_assert_created` 的 expected 加 **`version_no: 2`** 断言落库值；**不改 helper**（`_assert_created` 已是通用逐字段断言）；② **UI 只验「『第 N 版』不再出现」**（不做 UI 版本号断言）；③ 3 个文件**改后复跑全绿**；④ **不删用例**（用例数不变） |
| **红线自检** | **R29（改断言不改 testid；3 处已 grep 完整、用户已同意）** · **R30（3 个文件，符合上限）** |

---

### T290 · 后端：补全触发放宽 + 用词约束 + 契约钉子改完全相等

> **对应 AC**：AC-492 / AC-493 / AC-494 · **红线**：R24 / R33

| 项 | 内容 |
|---|---|
| **做什么** | ① **契约钉子**：`tests/incremental/test_match_prompt.py` 的 `EXPECTED_TEMPLATE_CONTRACT_KEYS` 与 `EXPECTED_OUTPUT_CONTRACT_KEYS` **合并为同一常量**（8 个键）；断言改为 **`output_keys == template_keys`**（**完全相等，零差集**）；**删除** `EXPECTED_OUTPUT_ONLY_CONTRACT_KEYS` 及其断言行；<br>② **触发放宽**：`match_semantic.should_complete` → **新增类实体全量进补全清单**（仍是整批 1 次调用）；<br>③ **用词约束**：补全 Prompt 里加**基线已有模块名清单**（优先复用）+「**必须用需求文档原词**，不得近义改写」；<br>④ **原文校验 + 丢弃**（解析侧）：模型给的模块名**在需求文档原文里不出现 → 丢弃该模块名**（`parent_module_name` 留空，交人工填）；**近义词表只做有限枚举**（`分享/共享`、`登陆/登录`、`帐号/账号`）作为**可读提示辅助**，**不做泛化**（不做通用近义词计算） |
| **改哪些文件** | `tests/incremental/test_match_prompt.py`（改钉子）· `app/incremental/match_semantic.py` · `app/incremental/service.py` · `app/incremental/match_context.py` · `tests/incremental/test_match_semantic.py` |
| **不改什么** | ① **不改 `OUTPUT_REQUIREMENT`**（它已有 `target_module_name`）；② **不改补全的调用次数**（仍 1 次 / 批）；③ 不改 `materialize_new_drafts` 的取值优先级（语义补全 > 匹配侧 > 空）；④ 不改护栏词表 |
| **验证** | ① **AC-492**：钉子断言 `output_keys == template_keys` **零差集**；且模板 V4 正文**含 `target_module_name`**（`0044` 已落正文）；② **AC-493**：`_semantic_items` 对**普通中文功能名**（如「令牌安全」）**也进清单**；**补全调用次数 = 1 / 批**（`llm_run_logs` 断言，R24）；③ **AC-494**：补全 Prompt **含基线已有模块名清单** + 「不得近义改写」；**原文校验**：模型给「文件共享」（文档原文只出现「文件分享」）→ **该模块名被丢弃**（`parent_module_name` 留空）；**近义词表只作提示辅助（不做泛化）**（断言表项是有限枚举、不参与丢弃判据）；④ **推翻 16 期 N1** 已写进 spec §2.2.1（**用户已同意**） |
| **变异** | **M10**：钉子改回差集（`==` → `<=` + 差集）→ 钉子测试 → **红**<br>**M11**：触发放宽回退 → 全量进补全清单断言 → **红**<br>**M12**：原文校验失效 → 原文不出现时丢弃断言 → **红** |
| **红线自检** | **R24（调用次数不变）** · **R33（键集合完全相等）** · R30 |

---

### T291 · 后端：人工改判端点 + 留痕 + 审计 + 撤销改判

> **对应 AC**：AC-495 / AC-496 / AC-501 / AC-502 / AC-503 / AC-504 · **红线**：R25 / R26

| 项 | 内容 |
|---|---|
| **做什么** | ① **新端点**：`POST /api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/{result_id}/override`（入参 `{target_type, target_id, note?}`）；<br>② **改判逻辑**：改 `matched_target_type/id` → 人工指定的目标；写 `overridden_from` / `override_note` / `overridden_at` / `overridden_by`；**护栏提示标记为已处理**；<br>③ **目标校验（D10）**：**目标必须属于同一项目基线**且**在本次分析锚定的基线版本内**——**跨项目 / 跨版本 → 400**；**不限于候选清单内**（D10 选 A 明确允许清单外）；<br>④ **审计** `incremental.match.override`（**字段结构见 spec §3.6**：who / when / analysis_id / result_id / from / to / note；`before_data` / `after_data` 的目标**带可读名**）；<br>⑤ **撤销改判**：还原 `matched_target_*` + 清空 4 列 + 审计 `…override.revert`；**无痕迹时撤销 → 409**；<br>⑥ **权限**：成员可写、访客 403（复用 `ensure_match_member_writable`）；<br>⑦ **不动已固化标签**（D8）；<br>⑧ **契约脚本**：`EXPECTED_ENDPOINTS` 20 → **21**、`EXPECTED_PAIRS` **36 → 37**（+1 改判 `MatchOverrideIn/Out`；T285b 已补 4 对基线实体 32 → 36） |
| **改哪些文件** | `app/incremental/match_router.py` · `app/incremental/service.py` · `app/incremental/schemas.py` · `scripts/check_frontend_contract.py` · `tests/incremental/test_match_override.py`（新建） |
| **不改什么** | ① **不改 `revoke_match_result` 的既有语义**（撤销 ≠ 改判）；② **不改 `category`**（历史事实性）；③ **不改 `apply_match_results` 的标签写入路径**；④ 不改 `errors.py` 的既有码 |
| **验证** | ① **AC-495**：改判后 `matched_target_*` = 新值 + `overridden_from` 有原值；**跨项目 / 跨版本 → 400** 的断言（**含同项目 / 同版本成功的对例**）；② **AC-496**：访客改判 → **403**；改判**不**触发标签清除；撤销的既有行为**逐字不变**（既有单测零改动通过）；③ **AC-501**：审计行**逐个字段断言**（`action` / `actor_id` / `actor_role` / `project_id` / `target_type` / `target_id` / `before_data.target`（带 name）/ `after_data.target`（带 name）/ `after_data.analysis_id` / `after_data.note` / `reason`）；④ **AC-502**：撤销改判 → 还原 + 清列；**再撤一次 → 409**；⑤ **AC-503**：改判一条**已固化**的行 → `baseline_labels` **逐字不变**；⑥ **契约脚本跑绿 + 变异测试**：`EXPECTED_ENDPOINTS` 21 / `EXPECTED_PAIRS` **37**（**并做变异测试** —— R25：改坏 `MatchOverrideOut` 前端类型字段名 → 报红，还原复绿）；⑦ `category` 不变的断言 |
| **变异** | **M13**：改判覆盖原值（不写 `overridden_from`）→ 留痕断言 → **红**<br>**M14**：审计字段缺项（去掉 `after_data["note"]`）→ 审计逐字段断言 → **红**<br>**M15**：改判同步改了标签 → AC-503 标签逐字对比 → **红** |
| **红线自检** | **R25（契约锚点 + 变异）** · **R26（留痕 + 审计 + 不动标签 + 同项目基线 D10）** · R30 |

> ✅ **Q1 / Q2 已拍板（D10 / D11，2026-12-24）**：D10 允许指向**任何本项目基线实体**（不限候选清单内），
> 附加约束 **同项目 / 同版本**（跨项目 / 跨版本 → 400）；D11 改判后**自动勾选**、撤销改判**恢复原勾选态**（前端行为）。

---

### T292 · 前端：人工改判入口 + 护栏文案可读化（**与 17-8 合并**）

> **对应 AC**：AC-497 · **红线**：R19 / R29

| 项 | 内容 |
|---|---|
| **做什么** | ① `web/src/pages/MatchEntityTable.tsx`：操作列加【改判】【撤销改判】+ 改判弹窗（选基线功能 / 功能点）；**下拉只列本项目 / 本版本的基线实体**（**D10 前端过滤**）；<br>② **改判后自动勾选该行**（**D11**；「应用变更」会把标签写到**新目标**）；**撤销改判 → 恢复原勾选状态**（D11）；<br>③ **护栏 Tag 文案**：护栏提示 → **「建议人工确认」**；低置信 → **「置信度偏低」**（**两者区分**，D8 ③）；<br>④ **改判后护栏提示标记已处理**（不再显示 Tag）；<br>⑤ **17-8（合并做）**：三处 `<Tooltip title={row.guard_note}>` → 改挂**中文说明**（不挂原码）；<br>⑥ `web/src/pages/matchMeta.ts`：护栏文案（`MATCH_GUARD_NOTE_LABEL` / `guardNoteSource`）；<br>⑦ `web/src/pages/MatchTraceDrawer.tsx`：留痕段落**去掉 `（${note.code}）`**（只显中文说明） |
| **改哪些文件** | `web/src/pages/MatchEntityTable.tsx` · `web/src/pages/matchMeta.ts` · `web/src/pages/MatchTraceDrawer.tsx` · `web/src/api/index.ts` · `tests/e2e/test_incremental_legacy_migrated_ui.py`（原码断言回溯） |
| **不改什么** | ① 既有 testid **零改名**（`match-entity-detail-{id}` / `match-entity-revoke-{id}` 等）；② 不改护栏**词表**（只改展示文案）；③ 不改 `guard_note` 的**存储值**（原码仍留库） |
| **验证** | ① **AC-497**：主表与详情面板**不出现** `constraint_keyword_hint` 等原码（e2e 断言）；护栏 Tag = 「建议人工确认」、低置信 Tag = 「置信度偏低」**两者区分**（各断言）；改判后该行**不再显示**护栏 Tag；② **D10**：改判下拉**只列本项目 / 本版本**（e2e 断言不出现别的项目 / 别的版本的实体）；③ **D11**：改判后该行**自动勾选**、撤销改判**恢复原勾选态**（e2e 断言勾选框状态）；④ **17-8**：`MatchTraceDrawer` 的留痕段落**不含原码**；⑤ e2e 实跑 + 截图 `.screenshots/T292/` |
| **红线自检** | **R19（无原码上界面）** · R29（既有 testid 零改名） · R30 |

---

### T293 · 前端：丢弃面板文案与列宽（**含 17-9 回溯**）

> **对应 AC**：AC-498 / AC-499 · **红线**：R19

| 项 | 内容 |
|---|---|
| **做什么** | ① **文案**：顶部 Alert 补解释句（「本轮丢弃 N 条（本轮无判定失败）」+「本轮过滤候选 M 次（正常过滤：候选未进入给模型看的清单，不影响结论；M = 实体数 × 每实体被剔候选数）」）；空态文案改「本轮没有判定失败的条目（本轮过滤候选 M 次属正常过滤，已折叠在下方）」；<br>② **列宽**：「目标名」列**显式 width**（如 240）+ **去掉 `inline-block` 的 `maxWidth:220`**（改由列宽约束 ellipsis，`tableLayout="fixed"` 已就位）；<br>③ **17-9（合并做）**：丢弃码 `<Tooltip title={value}>` → 改挂**中文说明**（不挂原码）；回溯 `tests/e2e/` 里 AC-465 的「悬浮可见原码」断言；<br>④ **执行前必做**：先 **grep 出确切的 e2e 文件数**（引用丢弃码原码断言的），**超过 5 个要拆 Task**（R30 / 评审 S-3） |
| **改哪些文件** | `web/src/pages/MatchDiscardedPanel.tsx` · `tests/e2e/` 里引用原码的断言（**先 grep 出确切文件数再改；超 5 要拆**） |
| **不改什么** | ① **不改后端 `stats` 的键与值**（`match_discarded` / `match_filtered` / 各自 count / truncated 全部不动）；② 不改 `MAX_DISCARDED_DETAILS = 200`；③ 不改两个表的分页（20 条 / 页）；④ **不改后端丢弃码字面量**（`matcher.py` 零改动） |
| **验证** | ① **AC-498**：界面含「正常过滤」解释句 + 「N 次 = 实体数 × 每实体被剔候选数」口径；空态文案区分「无判定失败」与「过滤候选已折叠」；② **AC-499**：目标名列**有显式 width** 且**无 `inline-block` 的 maxWidth 冲突**；**窄视口下两列文字不重叠**（e2e **视口宽度参数化** + 截图核对）；③ **17-9**：丢弃码 Tag 显中文，**Tooltip 不含原码**；④ e2e 实跑 + 截图 `.screenshots/T293/` |
| **变异** | **M16**：「目标名」列宽度去掉 → AC-499 列宽断言 → **红** |
| **红线自检** | **R19（无原码上界面）** · R30 |

---

### T294 · 收尾：全界面自查（17-10）+ 真实模型验证 + 全量回归 + 契约核对 + 文档回填

> **对应 AC**：AC-500 · **红线**：R19 / R22 / R25

| 项 | 内容 |
|---|---|
| **做什么** | ① **17-10 全界面自查**：逐界面核对主文本 / Tooltip / 详情面板 / 抽屉 / 弹窗 / 表格单元格的内部码与裸 ID → 产出整改清单（回填 `PROGRESS.md`）+ e2e 断言；<br>② **真实模型验证**：真实模型重跑一次**推导** + 一次**增量分析**，核对 17-11 ~ 17-15 的真实链路效果；<br>③ **全量回归**：后端全量（串行）+ e2e 全量 + 前端 build / lint + 契约脚本；<br>④ **迁移往返 + 新库验证**（`0043` / `0044` 各自独立往返）；<br>⑤ **文档回填**：`PROGRESS.md`（17 期进展 + 17-10 整改清单）/ `specs/验证约定.md`（R20 ~ R34 追加）+ 三件套回填 |
| **改哪些文件** | 视 17-10 的整改清单而定（**跨文件，逐项记**）+ 三件套 + `PROGRESS.md` + `specs/验证约定.md` |
| **不改什么** | ① 历史迁移零改动；② 存量数据零回填 |
| **验证** | ① **AC-500**：逐界面 e2e 断言**不出现**大写枚举 / 下划线机器码 / 裸 ID + **人工截图逐张核对**；② **真实模型**：<br>· 推导：新基线里**没有**接口型独立功能（`/login` 已并入「账号密码登录」）、**没有**「跳转类」功能（1.4 / 1.5 / 1.6 的真实链路验证）<br>· 增量：新增类草稿的 `parent_module_name` **不再是 NULL**、用词与文档原词一致（「文件分享」不是「文件共享」）（3.1 / 3.2 的真实链路验证）<br>· **D12**：推导候选抽屉的「疑似跳转」**纯文本提示**（`baselineDeriveNodes.rationaleHint` 已直接渲染 rationale）<br>· **D13**：基线详情面板在无 approved revision 时「基线版本」显示 **「待分配」**<br>· **调用次数核对**：`llm_run_logs` 与改前同量级<br>③ **后端全量**：`pytest tests/ --ignore=tests/e2e`（串行）→ 与基线对比（**清单外新红 = 0**）；④ **e2e 全量**：与基线对比；⑤ **前端**：`npm run build` ✓ · `npm run lint` **零新增 warning**；⑥ **契约**：`EXPECTED_ENDPOINTS` 21 / `EXPECTED_PAIRS` **37**，**变异测试**验证锚点真钉住；⑦ **迁移往返 + 新库**（`0043` / `0044` 各自） |
| **变异** | **M17**：Tooltip 挂回原码 → R19 的「界面无原码」断言 → **红** |
| **红线自检** | R19 · R22 · R25 · R30 |

---

## 3. 任务依赖

| Task | 依赖 | 被依赖 |
|---|---|---|
| **T283**（`0043` 加列） | — | T285a / T291 |
| **T284**（`0044` 模板） | — | T290 |
| **T285a**（schema + 服务层读写） | T283 | T285b / T286 |
| **T285b**（前端 TS 类型 + 契约脚本 32 → 36） | T285a | T286 / T289a |
| **T286**（推导链路） | T285a / T285b | T287 / T288 |
| **T287**（同域归并） | T286 | T294 |
| **T288**（跨章上下文） | T286 | T294 |
| **T289a**（前端 4 文件：详情面板 + 表单 + 基线版本） | T285b | T289b / T294 |
| **T289b**（e2e 3 文件：E-1 / E-2 / E-3 改断言） | T289a | T294 |
| **T290**（补全 + 契约钉子） | T284 | T294 |
| **T291**（改判后端） | T283 | T292 |
| **T292**（改判前端 + 17-8） | T291 | T294 |
| **T293**（丢弃面板 + 17-9） | — | T294 |
| **T294**（自查 + 收尾） | 全部 | — |

**可并行的 Task**（无共享状态）：**T283 ∥ T284**（两条独立迁移）· **T293 ∥ T285**。

---

## 4. 红线自检清单（每 Task 收尾逐条过）

| # | 红线 | 自检方式 | 结果 |
|---|---|---|---|
| R19 | 界面无内部码 / 裸 ID | e2e 断言 + 截图逐张 | ☐ |
| R20 | 零物理删除 | `git diff` 扫 `delete(` | ☐ |
| R21 | 新列恒 `NULL` | 迁移审查 + 存量抽样 | ☐ |
| R22 | 历史迁移零改动 | `git diff b10a040 HEAD` | ☐ |
| R23 | 归并不误合 + 先迁后合 | 对例单测 | ☐ |
| R24 | 补全调用次数不变 | `llm_run_logs` | ☐ |
| R25 | 契约锚点同步 + 变异 | 契约脚本 + 变异 | ☐ |
| R26 | 改判留痕 + 审计 + 不动标签 + **同项目基线（D10）** | 单测 | ☐ |
| R27 | 不动护栏词表与判定条件（17-6 移出 18 期） | 字面量断言 + 剔除条件断言 | ☐ |
| R28 | 推导调用次数不变 | `llm_run_logs` | ☐ |
| R29 | 既有 testid 零改名 | `git diff -U0 web/src/pages/**` | ☐ |
| R30 | 单任务 ≤ 5 文件 | `git diff --stat` | ☐ |
| R31 | 迁移职责单一 | 迁移文件审查 | ☐ |
| R32 | 不加列（列集合与 0043 迁移后逐项相等）/ 前缀断言 | 列集合 + rationale 断言 | ☐ |
| R33 | 契约键完全相等 | 钉子测试 | ☐ |
| R34 | V3 原句逐字保留 | 模板正文断言 + 往返 | ☐ |

---

## 5. 验证记录

> 每 Task 完成后在此登记：**命令 + 真实数字 + 结论**。**禁止写「应该通过」**。

| Task | 命令 | 数字 | 结论 | 截图 |
|---|---|---|---|---|
| T283 | `pytest tests/migrations/test_0043_field_split_and_override.py`<br>`pytest tests/migrations tests/common/test_migration_head.py tests/common/test_check_migrations.py tests/baselines/test_structured_description.py`<br>`check_migrations.py --strict migrations/versions/0043_field_split_and_override.py`<br>`check_migration.py --skip-upgrade --column ...`（12 列逐个）<br>`alembic heads` + `downgrade 0042` + `upgrade head`<br>新库验证（`aitest_copilot_t274new` 建 → `upgrade head` → 校验 → 删）+ 开发库存量抽样 | 新文件 **11 passed / 0 failed**（revision ×1 / 只加列 ×1 / 零模板 ×1 / 12 列可空+无默认+注释 ×5（按表参数化）/ 存量行 NULL ×1 / 往返 ×1 / 12 列零漂移 ×1）<br>回归 **71 passed / 0 failed**（`tests/migrations` + `test_migration_head` + `test_check_migrations` + `test_structured_description`）<br>`check_migrations.py --strict` 0043：**0 ERROR / 0 WARN**；`check_migration.py` 12 列**全部零漂移**<br>`alembic heads` = `0043 (head)`；真跑往返 `downgrade 0042` → 12 列全部消失且既有列保留 → `upgrade head` → 12 列回来（仍可空、无默认值）<br>新库（`aitest_copilot_t274new` 从 0 升到 head）：12 列 **IS_NULLABLE=YES / COLUMN_DEFAULT=NULL / 注释逐字一致**；两模板仍 `version_no=3`（0043 零模板变更）<br>开发库 `aitest_copilot_v2` 升到 0043 后存量抽样：modules 74 / functions 188 / feature_points 164 / derive_candidates 598 / match_results 765 行，**12 个新列非空计数全 0（恒 NULL）**<br>**变异 2/2 被捕获**：M1 给 `function_desc` 加 `server_default=''` → **4 条红**（4 张结构表 COLUMN_DEFAULT 检测）· M2 `downgrade` 漏删 `api_info` → 往返用例**红**（`downgrade 后 baseline_modules.api_info 仍在`）；还原后复跑 11 passed | AC-483（0043 段）：4 张表 `function_desc` / `api_info` 存在、可空、无 `server_default`、存量行恒 NULL（读写往返与 422 属 T285）<br>AC-504（0043 段）：`0043` 只加 12 列（结构 8 + 改判 4）、零模板变更、downgrade 断言列没了；`0044` 段留 T284<br>红线：R21 ✓ / R22 ✓（`git diff --diff-filter=M b10a040 HEAD -- migrations/versions` 为空）/ R30 ✓（5 文件）/ R31 ✓（0043 只加列） | — |
| T284 | `pytest tests/migrations/test_0044_templates_v4_field_split.py`<br>`pytest tests/migrations tests/common/test_migration_head.py tests/common/test_check_migrations.py tests/incremental/test_match_prompt.py`<br>`check_migrations.py --strict migrations/versions/0044_templates_v4_field_split.py`<br>`alembic heads` + `downgrade 0043` + `upgrade head`<br>四库升 0044 + 模板正文一致性核对 + 12 列存量抽样（dev/e2e/clean）<br>新库验证（`aitest_copilot_t274new` 建 → `upgrade head` → 校验 → 删） | 新文件 **25 passed / 0 failed**（迁移图 ×1 / 零 DDL ×1 / V3 副本 == `0042` ×1 / 规则 12/13 断言 ×2 / V3 原句逐字保留 ×2 / 匹配模板 V4 断言 ×3 / 纯函数升版·降级·幂等·护栏 ×12 / 库内 head=V4 ×1 / 真跑往返 ×1）<br>回归 **135 passed / 0 failed**（`tests/migrations` + `test_migration_head` + `test_check_migrations` + `test_match_prompt`）<br>`check_migrations.py --strict` 0044：**0 ERROR / 0 WARN**<br>`alembic heads` = `0044 (head)`；真跑往返 `downgrade 0043` → **两条独立断言**：匹配模板正文 == `0042` `MATCH_SYSTEM_PROMPT_V3`、推导模板正文 == `0042` `DERIVE_SYSTEM_PROMPT_V3`（均 `version_no=3`）→ `upgrade head` → 两模板 `version_no=4` 且正文 == V4 常量<br>**四库齐平**：`v2` / `test` / `e2e` / `clean` 全部 `0044 (head)`；四库两套模板均 `version_no=4` 且正文 **== V4 常量（4/4 True）**（e2e/clean 走 `0042 → 0043 → 0044`）<br>**12 列存量抽样**（e2e/clean 同款）：`v2` 74/188/164/598/765 行、`e2e` / `clean` 各表 0 行 —— **新列非空计数全 0**（无回填、无假值）<br>**新库验证**：全新空库从 0 升到 `0044` → 推导模板 `version_no=4` 正文 == V4、匹配模板 `version_no=4` 正文 == V4（临时库验后已删）<br>**变异 2/2 被捕获**：M3 把降级还原目标改成 V4（同步放宽迁移内断言使其「降级成功」）→ 往返用例**红**（`降级后匹配模板正文 != 0042 的 V3 常量`）· M4 V4 改写规则 10 原句 → `test_ac_484_derive_v3_original_sentences_preserved_verbatim` **红**（V3 原句不在 V4）；还原后 135 passed | AC-484：推导模板 V4 含规则 12 / 13（编号接 11 之后）、规则 5 / 7 / 10 为追加句（V3 原句逐字保留）、匹配模板 V4 契约键 8 个（含 `target_module_name`）与用词约束两条<br>AC-504（0044 段）：`0044` 只改 2 个模板正文（零 DDL，AST 断言 `op.*` 仅 `execute`/`get_bind`）、downgrade 两条独立断言逐字还原 V3<br>红线：R22 ✓（历史迁移零改动）/ R30 ✓（2 文件）/ R31 ✓（零 DDL）/ R34 ✓（V3 原句逐字保留） | — |
| T285a | `pytest tests/baselines/test_structured_fields.py`<br>`pytest tests/baselines`<br>`check_frontend_contract.py`（确认锚点仍 20 / 32） | 新文件 **9 passed / 0 failed**（模块往返 ×1 / 功能往返 ×1 / 功能点往返 ×1 / 不传为 None ×1 / 不传不改 ×1 / 超长 422 ×1 / 功能新字段变更 version_no+1 ×1 / 候选详情读侧 ×1 / 快照三层含两字段 ×1）<br>回归 **270 passed / 0 failed**（`tests/baselines` 全量）<br>契约脚本：**32 对 + 20 端点全部一致**（锚点未动，脚本保持绿） | AC-483（后端段）：模块 / 功能 / 功能点 / 候选四层读写往返一致；不传 = 不改；功能新字段变更算内容变更（`version_no` +1）；快照 `structure_json` 三层含两字段；超长 422<br>红线：R20 ✓（无删除）/ R21 ✓ / R29 ✓ / R30 ✓（4 文件） | — |
| T285b | `python scripts/check_frontend_contract.py`<br>`npm run build` + `npm run lint`（`web/`）<br>**M18 变异**：`BaselineModule.function_desc` → `functionDesc` → 契约脚本报红 → 还原复绿 | **契约脚本**：`EXPECTED_PAIRS = 36`、`EXPECTED_ENDPOINTS = 20`，**36 对全部 OK + 20 端点全部 OK**；新增 4 对：`ModuleOut ↔ BaselineModule`（13 字段一致）· `FunctionOut ↔ BaselineFunction`（24）· `FeaturePointOut ↔ BaselineFeaturePoint`（15）· `DeriveCandidateOut ↔ BaselineDeriveCandidate`（15）<br>**前端**：`npm run build` 成功（3236 modules / 5.05s）；`npm run lint` **33 warnings / 0 errors**（与基线一致、零新增）<br>**M18 被捕获**：改坏 `function_desc` → `[FAIL] ModuleOut ↔ BaselineModule 字段不一致`（exit 1）；还原后复跑「前后端字段与路径全部一致」<br>既有 32 对解析路径不变：`backend_fields` 先读 `app/incremental/schemas.py`，仅未命中时回退 `app/baselines/schemas.py`（`SCHEMA_SOURCES`） | AC-483（契约面）：基线三层 + 候选 4 对受契约脚本机器保护（字段集完全相等）<br>红线：R25 ✓（锚点 32→36 + 变异 M18）· R30 ✓（2 文件） | — |
| T286 | `pytest tests/baselines/test_derive_fields.py`<br>`pytest tests/baselines tests/incremental/test_structured_prompt.py tests/incremental/test_baseline_brief.py tests/incremental/test_baseline_description_context.py tests/incremental/test_prompt_constraints.py`<br>`pytest tests/incremental/test_second_pass_engine.py tests/incremental/test_new_draft_second_pass.py` | 新文件 **9 passed / 0 failed**（parse_modules 三层读两字段 ×1 / `_clip` strip·空白转 None·截断 500 ×1 / 跨章合并只补空缺 ×2 / 候选落库三层 ×1 / 采纳写结构表三层 ×1 / baseline_index 带两字段 ×1 / 清单渲染含两新字段且旧三字段顺序完整 ×1 / 预算降档下旧三字段仍完整不截断 ×1）<br>回归 **325 passed / 0 failed**（`tests/baselines` 全量 + `test_structured_prompt` + `test_baseline_brief` + `test_baseline_description_context` + `test_prompt_constraints`）<br>second_pass 回归 **13 passed / 0 failed**（`test_second_pass_engine` + `test_new_draft_second_pass`） | AC-485（T286 段）：含 `api_info` 的候选 `api_info` 有值且 `description` 不含接口路径；四层（候选落库 / 采纳结构表 / 索引 / 清单渲染）两字段逐字贯通；`_clip` 口径与 `description` 一致；跨章合并只补空缺；预算仍按结构化比例降档且原有三字段完整渲染<br>红线：R20 ✓（无删除）/ R29 ✓（前端零改动）/ R30 ✓（4 文件） | — |
| T287 | `pytest tests/baselines/test_derive_merge.py`<br>`pytest tests/baselines/test_derive_merge.py tests/baselines/test_derive_fields.py tests/baselines/test_structured_fields.py`<br>`pytest tests/baselines`（全量回归）<br>**变异**：M5 映射表前缀泛化 / M6 去掉步骤 3 迁移 / M7 步骤 5 保险失效 | 新文件 **10 passed / 0 failed**（映射表 8 条有限枚举 ×1 / AC-486 正例 `/login` 并「账号密码登录」+ 幂等 ×1 / AC-486 负例 `/login/log`+`/loginlog` 不并「登录日志」×1 / AC-487 功能点总数与父功能关系一致 ×1 / 判据①字面相同 ×1 / 判据③功能点业务词包含 ×1 / D7 跨模块先迁后合 + `moved_from_module_id` 留痕 ×1 / D7 单向业务功能不迁 ×1 / 步骤 5 功能点总数变化整对回滚 ×1 / `run_derive` 收尾自动归并 ×1）<br>新增三文件合跑 **28 passed / 0 failed**<br>回归 **289 passed / 0 failed**（`tests/baselines` 全量）<br>**变异 3/3 被捕获**：M5 映射表前缀泛化 → `test_ac_486_login_log_is_not_merged` **红**（`/login/log` 与 `/loginlog` 被合并进「登录日志」）· M6 去掉步骤 3 迁移 → `test_d7_cross_module_migrates_interface_fn_then_merges` **红**（`moved_from_module_id` 为 None）· M7 步骤 5 保险失效 → `test_step5_rolls_back_whole_pair_when_point_count_would_change` **红**（接口型功能被合并、未回滚）；均还原后 289 passed | AC-486：同域归并判据可单测——`/login` + 「账号密码登录」归并后接口并入业务功能，`/login/log` / `/loginlog` 不被合并（映射表有限枚举不泛化）<br>AC-487：归并前后功能点总数一致、每个功能点父功能关系一致（只允许接口型功能被并入 / 改名）；D7 跨模块先迁后合单向、功能点不跨模块换挂（R13）<br>红线：R23 ✓（对例必测 + 先迁后合）/ R20 ✓（无删除）/ R30 ✓（2 文件） | — |
| T288 | `pytest tests/baselines/test_derive_context.py`<br>`pytest tests/baselines/test_derive_context.py tests/baselines/test_derive_merge.py tests/baselines/test_derive_fields.py tests/baselines/test_structured_fields.py`<br>`pytest tests/baselines`（全量回归）<br>`grep rationaleHint web/src/pages/baselineDeriveNodes.tsx`（D12 零前端改动核对）<br>**变异**：M8 去掉已产出模块名段 / M9 疑似跳转条件放宽 | 新文件 **19 passed / 0 failed**（不传上下文逐字节一致 ×1 / 不传上下文旧截断一致 ×1 / 两段上下文 + 段落顺序 ×1 / 缺邻居与空模块渲染 ×1 / 已产出模块名上限 20 + 省略提示 ×1 / 预算先截上下文保正文 ×1 / 预算不足丢上下文再截正文 ×1 / `run_derive` 滚动模块名 + 调用次数不变（2 章 = 2 次） ×1 / 三条件全满足标记 ×1 / 三种跳转词 ×3 / 缺任一条件不标 ×4 / 有功能点不标 ×1 / 超长截断保留前缀 ×1 / 落库 rationale 含前缀 + R32 列集合逐项相等 ×1）<br>新增四文件合跑 **47 passed / 0 failed**<br>回归 **308 passed / 0 failed**（`tests/baselines` 全量）<br>**R32 两条**：候选表列集合 == 0043 后逐项相等（`expected_candidate_columns` 20 列，无新增列）· 三条件全满足的候选落库 rationale 以「【疑似跳转】」开头且模型原文仍在<br>**D12**：`web/src/pages/baselineDeriveNodes.tsx` 的 `rationaleHint` 已直接 `<Tooltip title={candidate.rationale}>`（行 37-40/70/106）→ **零前端改动**，前缀自然显示<br>**变异 2/2 被捕获**：M8 上下文段去掉「已产出的模块名」→ `test_ac_488_prompt_contains_two_context_sections` 与 `test_ac_488_run_derive_rolls_produced_modules_and_keeps_call_count` **红** · M9 去掉「三字段全空」条件 → `test_ac_489_not_marked_when_any_condition_missing` **3 条红**；均还原后复跑 47 passed | AC-488：user prompt 含相邻章标题 + 已产出模块名（上限 20、超出注明省略），滚动更新，调用次数 N 章 = N 次；既有段落顺序与不传上下文逐字节兼容<br>AC-489：疑似跳转三条件全满足才给 rationale 加【疑似跳转】前缀（保留模型原文），缺一不标；不加列、不进契约、不自动归并/丢弃<br>红线：R28 ✓（调用次数 2 = 2）· R32 ✓（列集合 + 前缀断言）· R20 ✓（无删除）· R30 ✓（2 文件） | — |
| T289a | `npm run build` + `npm run lint`（`web/`）<br>`python scripts/check_frontend_contract.py`<br>`python scripts/run_e2e.py -- -k "test_baseline_structured_ui or test_baseline_detail_ui or test_baseline_tree_edit_ui"`<br>`python scripts/run_e2e.py -- -k test_baseline_detail_ui` | 实际改动 **5 文件**（4 个计划页面文件 + `web/src/api/index.ts` 六个写接口请求体类型补 `function_desc`/`api_info`，否则 TS 编译报错；≤ R30 上限 5）<br>`npm run build`：成功（3236 modules / 4.34s）<br>`npm run lint`：**33 warnings / 0 errors**（与基线一致、零新增）<br>契约脚本：36 对 + 20 端点全部一致（响应契约未变）<br>e2e 基线子集（structured + detail + tree_edit）：**8 passed / 1 failed**；唯一失败为 **E-1** `test_baseline_tree_edit_ui.py:187`（`第 2 版` 已下掉 → 预期失败，**T289b 改断言**）<br>`test_baseline_detail_ui` 单跑：**2 passed**（含 E-2 的 `to_contain_text("版")` 仍成立：界面有「基线版本」）<br>既有 testid 零改名：`baseline-detail-ui-elements` / `-constraints` / `-expected-results` / `-description` 均保留；新增 `baseline-detail-function-desc` / `baseline-detail-api-info` / `baseline-detail-revision-version` | AC-490：三层公共行集合与顺序统一（功能描述→界面元素→约束条件→接口信息→预期结果→补充说明→基线版本→标签→状态→创建时间→来源类型）+ 层级专属行保留；三层共用 `revisions[0]?.version_no ?? null`，经 `formatSnapshotVersion` 显示「v1.n」/「待分配」（D13）<br>AC-491：功能层「版本（第 N 版）」行与树上「第 N 版」Tag 均已下掉；内容级 `version_no` 列/行为未动<br>红线：R29 ✓（既有 testid 零改名）/ R30 ✓（5 文件，≤5）；e2e 改动归 T289b（本轮未碰 e2e） | `.screenshots/`（沿用既有 e2e 截图） |
| T289b | `python scripts/run_e2e.py -- -k "test_baseline_tree_edit_ui or test_baseline_detail_ui or test_baselines_ui" -q --no-header`<br>定向单跑：`-k "test_ac_271_edit_function_ui or test_ac_73_filter_ui or test_baseline_detail_ui"` | 改动 **3 文件**（`tests/e2e/test_baseline_tree_edit_ui.py` / `test_baseline_detail_ui.py` / `test_baselines_ui.py`；未碰前端、未加 testid、`_assert_created` helper 未改）<br>**E-1**：`test_baseline_tree_edit_ui.py:187` 改为 `not_to_contain_text("第 2 版")`；功能编辑用例 `_assert_created` 的 `expected` 加 `"version_no": 2`（API 回查落库值，helper 本身未改）→ 通过<br>**E-2**：`test_baseline_detail_ui.py:287` 改为 `to_contain_text("基线版本")` → 通过<br>**E-3**：`test_baselines_ui.py:459` 起删掉 `version_tags` 计数，改用既有 `_node`（`baseline-node-function-{id}`）断言可见/不存在：2 行 → 1 行 → 0 行 → 1 行 → 2 行 → 0 行 → 2 行，筛选前后行数有区分力 → 通过<br>**e2e 实跑**：3 个文件全量 **15 passed / 0 failed**；定向 4 项 **4 passed / 0 failed**<br>既有 `_assert_created` helper 未改；未临时造新 testid | AC-491 / AC-505（e2e 段）：UI 不再出现「第 N 版」，API 回查确认 `version_no == 2`；「基线版本」行在有 approved revision 的详情面板可见；筛选行数变化可验证<br>红线：R29 ✓（改断言不改 testid、不删用例）/ R30 ✓（3 文件）/ 未改前端与后端 | `.screenshots/`（沿用既有 e2e 截图） |
| T290 | `pytest tests/incremental/test_match_semantic.py tests/incremental/test_match_prompt.py`（新口径 90 passed）<br>`pytest tests/incremental`（全量回归）<br>`check_frontend_contract.py` | **核心 5 文件**（T290a）：`match_semantic.py` / `service.py` / `match_context.py` / `tests/incremental/test_match_prompt.py` / `tests/incremental/test_match_semantic.py`；**同步 3 文件**（T290b）：`test_match_noise_and_context.py` / `test_match_semantic_template.py` / `test_match_prompt_alignment.py`（均为既有断言按新口径 / T284 遗留 V4 同步，改断言不删用例）<br>**AC-492**：`EXPECTED_CONTRACT_KEYS` 合并为单一 8 键常量（删除 `EXPECTED_OUTPUT_ONLY_CONTRACT_KEYS`）；`test_two_places_share_the_same_contract_keys` 断言模板 V4 `template_keys == set(EXPECTED_CONTRACT_KEYS)`、`output_keys == template_keys`（零差集）→ 通过<br>**AC-493**：`should_complete` 放宽为新增类实体全量（普通中文名 / 表格行也 True）；`_semantic_items` 3 个新增实体（含普通中文「令牌安全」）全进清单；普通中文集成用例 `ai_status=generated`；**补全调用 1 次/批**（匹配 1 + 补全 1 = 2 次；5 实体 5+1=6 次）<br>**AC-494**：Prompt 含基线已有模块名清单（`- 登录` 等）+「优先复用 / 必须用需求文档原文里的原词 / 不得近义改写」；`NEAR_SYNONYM_HINTS` 有限枚举 3 组仅作提示；`validate_module_name` 原文校验（基线已有模块名复用；否则须在**整份文档全文**出现）；集成用例：未选中章节的「文件分享」保留（`ai_suggested`），「文件共享」丢弃（`parent_module_name=None`）<br>**回归**：`tests/incremental` 全量 **1432 passed / 0 failed**；契约脚本「前后端字段与路径全部一致」<br>**变异 3/3 被捕获**：M10 模板 V4 少 `target_module_name`（契约漂移复发）→ `test_two_places_share_the_same_contract_keys` **红** · M11 `should_complete` 回退只认接口路径/表格行 → AC-493 断言 **2 条红** · M12 `validate_module_name` 去掉原文校验 → 丢弃断言 **2 条红**；均还原后复跑绿 | AC-492 契约键两处完全相等（零差集）· AC-493 触发放宽全量进清单且调用次数 1/批 · AC-494 用词约束 + 原文校验丢弃（整份文档全文范围）+ 近义词表有限枚举辅助<br>红线：R24 ✓（补全 1 次/批）· R33 ✓（`output_keys == template_keys`）· R20 ✓（无物理删除）· R30 通过拆分满足（T290a 5 文件 / T290b 3 文件，各自 ≤5） | — |
| T291 | `pytest tests/incremental/test_match_override.py`<br>`pytest tests/incremental`（全量回归）<br>`pytest tests/incremental/test_match_override.py tests/incremental/test_match_read_api.py tests/incremental/test_match_api.py tests/incremental/test_match_revoke_api.py`（定向）<br>`python scripts/check_frontend_contract.py`<br>`npm run build` + `npm run lint`（`web/`）<br>**变异**：M13 不写 `overridden_from` / M14 审计去 `after_data["note"]` / M15 改判同步清标签 / 契约变异 `MatchOverrideOut.target_name → target_title` | **T291a**（`5276067`，5 文件）：`errors.py`（+`InvalidMatchOverride` 400 / `MatchOverrideMissing` 409，既有码零改动）· `schemas.py`（`MatchOverrideIn/Out/RevertOut`）· `service.py`（`override_match_result` / `revert_match_override` + D10 校验 + 审计同事务）· `match_router.py`（`POST` 改判 / `DELETE` 撤销改判）· `tests/incremental/test_match_override.py`（新建）<br>**T291b**（`d6be3b6`，5 文件）：`schemas.py` / `service.py` 加 `overridden` / `guard_handled` 标识字段 · `web/src/api/index.ts`（`MatchEntity` +2 字段、`MatchOverrideIn/Out/RevertOut` TS 类型、`overrideMatchResult` / `revertMatchOverride` API）· `web/src/pages/matchMeta.ts`（`MatchTableRow` +2 字段、`toTableRow` 透传、累加视图恒 false）· `check_frontend_contract.py`（锚点 20→**21** / 36→**37**、`_MATCH_ANALYSIS_PATH` 收 override、`PAIRS` + `MatchOverrideOut ↔ MatchOverrideOut`）<br>**T291c**（`2d0e950`，1 文件）：`test_match_override.py` 标识字段用例（列表 + 详情 + `guard_note` 原码留库）<br>**AC-495**：改判后 `matched_target_*` = 新目标 + `overridden_from` = 原值 JSON + 4 列落库 + `category` 不变（`test_ac_495_override_rewrites_target_and_keeps_original`）；功能点目标可用 ×1；**D10** 跨项目 400 ×1 / 跨版本（冻结结构不含目标）400 ×1 / 同项目同版本 200 ×1 / 候选清单外可改判 ×1；非法类型 / 不存在 / 已归档 → 400 ×3；跨分析行 / 不存在行 404 ×2；归档项目 409 ×1<br>**AC-496**：访客改判 403 + 访客撤销改判 403 + 非成员 403 + 成员可改判/可撤销 ×1；改判**不清标签、不归档行、不写 revoke 审计** ×1；`tests/incremental/test_match_revoke_api.py` 零改动通过（撤销既有行为逐字不变）<br>**AC-501**：审计 `incremental.match.override` 逐字段断言（action / actor_id / actor_role / project_id / target_type=`incremental_match_result` / target_id=str(result_id) / `before_data.target` 带 name / `after_data.target` 带 name / `after_data.analysis_id` / `after_data.note` / `after_data.guard_handled=true` / `reason=manual_override`）；幂等（同目标重复改判 200、`overridden_from` 不变、审计仍 1 条）；连续改判到第三目标 `overridden_from` 仍为最初值、第二条审计 before=第一次的 to<br>**AC-502**：撤销改判还原 `matched_target_*` + 清空 4 列；审计 `incremental.match.override.revert` 对称（before=改判后目标 / after=还原目标 / reason=「撤销人工改判」）；再撤一次 409 `MATCH_OVERRIDE_MISSING` + 审计不重复；无痕迹撤销 409<br>**AC-503**：已固化行改判 / 撤销改判 → `baseline_labels` 全字段快照逐字不变 + 标签总数不变<br>**AC（标识字段）**：改判前 `overridden/guard_handled=false` → 改判后 `true` 且 `guard_note` 原码留库 → 撤销改判后恢复 `false`（列表 + 详情）<br>**回归**：新文件 **26 passed / 0 failed**；定向 4 文件 **120 passed / 0 failed**；`tests/incremental` 全量 **1458 passed / 0 failed**；契约脚本 **37 对 + 21 端点全部一致**（`MatchOverrideOut ↔ MatchOverrideOut` 5 字段 · `MatchEntityOut ↔ MatchEntity` 20 字段 · `MatchEntityDetailOut ↔ MatchEntityDetail` 32 字段）；`npm run build` 成功；`npm run lint` **33 warnings / 0 errors**<br>**变异 4/4 被捕获**：M13 `overridden_from` 不写 → **7 failed**（留痕断言 + 撤销还原断言红）· M14 审计缺 `after_data["note"]` → **1 failed**（`KeyError: 'note'`）· M15 改判同步清标签 → **1 failed**（AC-503 标签快照不一致）· 契约变异改坏 `MatchOverrideOut.target_name` → `[FAIL] MatchOverrideOut ↔ MatchOverrideOut 字段不一致`（exit 1）；全部还原后复跑绿 | AC-495 / AC-496 / AC-501 / AC-502 / AC-503 全通过<br>红线：R25 ✓（契约锚点 20→21 / 36→37 + 变异被捕获）· R26 ✓（留痕 4 列 + 审计 + `category` 不改 + 标签不动 + 同项目/同版本 D10）· R20 ✓（无删除）· R30 通过拆分满足（T291a 5 / T291b 5 / T291c 1，各自 ≤5）· R19 ✓（`guard_note` 原码留库） | — |
| T292 | `npm run build` + `npm run lint`（`web/`）<br>`python scripts/check_frontend_contract.py`<br>`python scripts/run_e2e.py -- -k "test_match_revoke_keeps_row_height_and_no_overflow_ui"`（T292a 点名红线）<br>`python scripts/run_e2e.py -- -k "match_revoke or hop_confidence or match_analysis_ui"`（T292a 相关回归）<br>`python scripts/run_e2e.py -- -k "match_override_ui" -q --no-header`（T292b 新用例，连跑两次） | **T292a**（`323b685`，4 文件）：`matchMeta.ts`（`MATCH_GUARD_TAG` 文案映射 + `guardNoteTooltip` 中文 + 未知码中文兜底；`toAggregateTableRow` 标注已知限制）· `MatchEntityTable.tsx`（操作列加【改判】`match-entity-override-{id}` / 【撤销改判】`match-entity-override-revert-{id}`（仅 `overridden` 时渲染、非 danger）、仅批次视图；来源列 `guard_handled` →「已人工改判」`match-entity-overridden-{id}`，其余 Tag 新文案 + Tooltip 中文；`ACTION_COLUMN_WIDTH` 150 → **260**）· `MatchTraceDrawer.tsx`（留痕段落去 `（code）` 后缀）· `MatchAnalysisPanel.tsx`（改判弹窗：`fetchBaselineRevision` 冻结 structure 下拉 + 降级本项目；提交后刷新 + **D11 自动勾选**；`selectionBeforeOverrideRef` 记原勾选态，撤销改判确认后**恢复原勾选态**；累加视图提示条 `match-aggregate-override-tip`）<br>**T292b**（`51d0ea3`，2 文件）：**新建** `tests/e2e/test_match_override_ui.py`（3 用例：`test_ac_495_497_override_flow_ui` / `test_ac_502_override_revert_and_copy_distinct_ui` / `test_ac_497_aggregate_view_no_override_ui`）；`MatchAnalysisPanel.tsx` 两处小修（T292b 实测发现）：① 撤销改判确认框正文去字面 `**`（改 `<strong>`，与既有撤销确认框的 markdown 星号瑕疵隔离，仅改新增文案）② `overrideSelectOptions` `useMemo` 固定引用（antd 虚拟列表重算导致选项闪断）<br>**AC-495 / 497（前端）**：护栏 Tag「建议人工确认」/「置信度偏低」/「模型判定」区分且页面无原码；Tooltip 纯中文不含 `constraint_keyword_hint`；抽屉 `match-trace-guard-constraint_keyword_hint` 文本无 `（constraint_keyword_hint）` 后缀；改判弹窗下拉选项**恰 3 个**（2 功能 + 1 功能点）：本版本冻结结构内的「账号密码登录 / 登录失败次数限制 / 记住密码」全在、**approve 后新建的「冻结后新建功能」与他项目的「他项目诱饵功能」都不在**（D10 前端过滤，不靠后端 400），且先经 API 断言 revision `structure` 非空且不含 `fn_after`（防假绿）；选功能点 + 填说明确认 →「已人工改判」Tag 出现、原护栏 Tag 消失、目标列变新目标名、**该行自动勾选 + `应用变更 (1)`**（D11）；API 回查 `matched_target_type=feature_point / matched_target_id / overridden=true / guard_handled=true / guard_note=constraint_keyword_hint`（**原码留库**）/ `category=affected`<br>**AC-502 + D11（原勾选态区分力）**：初始显式断言该行**未勾选** + `应用变更 (0)` 禁用 → 改判后勾选 + `应用变更 (1)` → 【撤销改判】确认弹窗（标题「撤销对…的改判」、正文「恢复为改判前的目标」「已固化的标签不受影响（不失效、不归档）」、不含「误判」）与【撤销】确认弹窗（含「匹配结论」「误判」、不含「撤销改判」）逐条区分 → 确认后恢复原目标、`match-entity-overridden-*` / `match-entity-override-revert-*` 消失、**checkbox 回到未勾选 + `应用变更 (0)`**；API 回查还原 + `overridden=false / guard_handled=false` + 原码仍在；**【撤销】既有行为回归**：已固化行点【撤销】确认后行退出主表<br>**AC-497（累加视图）**：切「累加视图」→ 先钉行数 **3**（防空表假绿）→ 提示条 `match-aggregate-override-tip` 含「改判只在批次视图可用」→ `[data-testid^='match-entity-override-']` 计数 0、`[data-testid^='match-entity-revoke-']` 计数 0<br>**实跑数字**：T292a `npm run build` 成功 / `npm run lint` **33 warnings / 0 errors** / 契约 **37 对 + 21 端点**全一致 / 红线 `test_match_revoke_keeps_row_height_and_no_overflow_ui` **1 passed** / 相关 e2e **15 passed**；T292b 新文件 **3 passed / 0 failed**（连跑两次均绿；首跑后复跑暴露 antd 虚拟列表选项闪断 → 修 `useMemo` + 用例轮询等待后稳定）<br>**截图逐张核对（`.screenshots/T292/` 9 张）**：`guard-tags`（三 Tag 文案正确，操作列 详情/改判/撤销）· `guard-tooltip`（纯中文说明、无原码）· `drawer-no-raw-code`（留痕段落仅中文、无 `（constraint_keyword_hint）`）· `override-dropdown`（弹窗标题/提示/改判前目标正确；下拉恰 3 项，无诱饵）· `override-modal-filled`（选中「功能点 · 记住密码」+ 说明已填，确认按钮可用）· `override-success`（消息「已改判」、行 checkbox 已勾、来源「已人工改判」、目标「功能点 · 记住密码」、操作列 详情/改判/撤销改判/撤销、`应用变更 (1)`）· `revert-confirm`（确认框文案区分正确、无字面 `**`；背景行 已人工改判 + 已勾选 + `应用变更 (1)`）· `revert-success`（确认框已关；目标还原「功能 · 登录失败次数限制」、来源回「建议人工确认」、checkbox 未勾、`应用变更 (0)` 禁用、撤销改判按钮消失）· `aggregate-readonly`（提示条可见、操作列仅「详情」、无改判/撤销改判/撤销）<br>（全页截图宽 1882 / 累加 2072 与 T266 基线截图**一致**——既有页面布局宽度，非本期回归；表格内无横向溢出红线用例已通过） | AC-495 / AC-497 / AC-502 前端闭环通过；D10 前端按冻结结构过滤 + D11 自动勾选与恢复原勾选态通过<br>红线：R19 ✓（页面无原码；`guard_note` 原码留库）· R29 ✓（既有 testid 零改名：`match-entity-detail-*` / `match-entity-revoke-*` / `match-entity-lowconf-*` / `match-trace-guard-*`；未改旧 e2e）· R30 ✓（T292a 4 文件 / T292b 2 文件，各自 ≤5）· 状态：**已完成** | `.screenshots/T292/`（9 张，逐张核对通过） |
| T293 | `grep` 前置统计（原码断言 e2e 文件数）<br>`npm run build` + `npm run lint`（`web/`）<br>`python scripts/check_frontend_contract.py`<br>`python scripts/run_e2e.py -- -k "discard_split_ui or test_match_analysis_t241_discarded_panel_ui" -q --no-header -s`<br>`python scripts/run_e2e.py -- -k "test_t293_ac_499" -q --no-header`（变异与还原各一次） | **前置 grep**：引用丢弃码原码断言的 e2e 文件 **2 个**（`test_match_discard_split_ui.py` L338/L349、`test_match_analysis_ui.py` L813/L823）→ 未超 5、不拆 Task<br>**3 文件**（`035be60`）：`web/src/pages/MatchDiscardedPanel.tsx` · `tests/e2e/test_match_discard_split_ui.py` · `tests/e2e/test_match_analysis_ui.py`<br>**AC-498 文案（含边界）**：顶部 Alert `本轮丢弃 N 条[（仅展示前 200 条）]` + `（本轮无判定失败）`（N=0）/`（判定失败，详见下表）`（N>0）；第二句 `本轮过滤候选 M 次（正常过滤：候选未进入给模型看的清单，不影响结论；M = 实体数 × 每实体被剔候选数）` **仅在 M>0 时渲染**（用户 2026-12-26 边界确认：M=0 不显示「0 次 = …」）；空态 `本轮没有判定失败的条目`（M>0 追加「（本轮过滤候选 M 次属正常过滤，已折叠在下方）」）；折叠条 `本轮过滤候选 M 次（正常过滤，不影响结论）`（既有子串 `本轮过滤候选 122 次` / `本轮丢弃 13 条` / `本轮丢弃 268 条（仅展示前 200 条）` 全部兼容）<br>**AC-499 列宽**：`TARGET_NAME_COLUMN_WIDTH = 240` 显式 width + 单元格 `display:block + ellipsis`（去 `inline-block maxWidth:220`）+ 表格 `maxWidth=980（四列总宽）+ overflowX:auto`（防宽屏按比例摊宽，见 6.2 #11）；新增 `match-discarded-name-{i}` testid（既有 testid 零改名）<br>**17-9 丢弃码 Tooltip**：`title` 改中文说明（`CODE_TOOLTIPS`，不露 `MATCH_*`）；未知码中文兜底（label「其他原因（未识别）」/ tooltip 中文）；原码仍留 `stats` 不动；回溯 4 处原码断言（改「悬浮中文说明 + 不含 `MATCH_`」，6.2 #10）<br>**实跑数字**：e2e 回归 **12 passed / 0 failed**（`discard_split_ui` 11：T279 原 5 + AC-498×3 + AC-499×3；`test_match_analysis_t241_discarded_panel_ui` 1）；AC-499 三视口测量一致：**目标名列宽=240px · 目标名列 cell 右=889 · 判定结果 cell 左=889**（1680 / 1280 / 1024 均不重叠，且 `colgroup col` 显式 `width: 240px`）；既有 AC-468 原因列 **320px ≤ 360 · 表格横向溢出 0px**；`npm run build` 成功；`npm run lint` **33 warnings / 0 errors**；契约 **37 对 + 21 端点**一致<br>**变异 M16（捕获）**：去掉目标名列 `width` → AC-499 三条参数化用例全红（`目标名列 col 显式 width 应为 240px，实测 ''`）；还原后复跑 3 passed<br>**截图逐张核对（`.screenshots/T293/` 6 张）**：`ac-498-zero-discard`（Alert 两行解释句含「正常过滤」+ 口径；空表文案带「已折叠在下方」；折叠条正确）· `ac-498-zero-filtered`（「本轮丢弃 2 条（判定失败，详见下表）」、无第二句、无折叠条）· `ac-498-empty-all`（空态 `本轮没有判定失败的条目`、无折叠尾巴、无 loading 残影）· `ac-499-w1680` / `ac-499-w1280` / `ac-499-w1024`（超长目标名在 240 列内省略为「超长的需求侧实体名称用于验证目…」、判定结果列 `功能「账号密码登录」` 不重叠；三视口均无文字相压）<br>（窄视口 1280/1024 下页面文档宽 1422 与本面板布局链路（左树 380 固定 + 表格最小宽）有关，非文字重叠；AC-499 只断言两列几何不重叠） | AC-498：界面含「正常过滤」解释句 + `M = 实体数 × 每实体被剔候选数` 口径；空态区分「无判定失败」与「过滤候选已折叠」；M=0 不显第二句<br>AC-499：目标名列显式 width（240）+ 无 `inline-block maxWidth` 冲突；三视口下两列不重叠 + 超长省略<br>17-9：丢弃码 Tag 中文、Tooltip 纯中文不含原码<br>红线：R19 ✓（界面无原码；`stats` 原码留库）· R30 ✓（3 文件 ≤5）· 未改后端 `stats`/丢弃码字面量/`MAX_DISCARDED_DETAILS=200`/分页 20 | `.screenshots/T293/`（6 张，逐张核对通过） |
| T294 | `pytest tests/ --ignore=tests/e2e --junitxml=var/pytest-full-17.xml`（干净库 `aitest_copilot_clean` 串行）<br>`python scripts/run_e2e.py -- -q --no-header --junitxml=var/e2e-full-17.xml`（e2e 全量）<br>`python scripts/run_e2e.py -- -k "readability_audit_ui"`（17-10 e2e 2 条）<br>`npm run build` + `npm run lint`（`web/`）<br>`python scripts/check_frontend_contract.py`<br>新库+往返（`var/_t294_newdb.py`：建 `aitest_copilot_t274new` → upgrade head → downgrade 0043 → downgrade 0042 → upgrade head → 删库）<br>真实模型（`var/_t294_real.py` + `var/_t294_real2.py`，项目 4 · MiniMax-M3）<br>**变异 M17**：`MatchDiscardedPanel` `codeTooltip(value)` → `value`（Tooltip 挂回原码） | **代码改动 0 · 测试文件 1**（`5ac6324` · 新建 `tests/e2e/test_readability_audit_ui.py`，2 用例）· 文档回填 6（spec/plan/tasks/PROGRESS/验证约定/收官总结，不计 R30）<br>**17-10 全界面自查（AC-500）**：17 期 15 个改动前端文件 + `web/src/pages` 全量静态扫 + 运行时正则扫（`[A-Z][A-Z0-9]*_[A-Z0-9_]+` / `#\d+` / `constraint_keyword_hint`）→ **17 期引入整改项 0**；存量 6 组登记整改清单（PROGRESS「17-10 全界面自查结果」）；e2e 2 passed（主表 / 详情抽屉 / 改判弹窗 / 丢弃面板 / 基线详情面板；`基线版本=待分配` 复验 D13）；截图 `.screenshots/T294/` 5 张逐张核对（弹窗截图补 400ms 等动画后复跑重拍）<br>**后端全量**：**tests=3088 / passed=3087 / failures=1 / errors=0 / skipped=0**（14m36s）；唯一失败=存量红 `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`；较 16 期 2972 **+116**<br>**e2e 全量**：**tests=187 / passed=184 / failed=3 / errors=0 / skipped=0**（625.8s）；3 红全在 §7 存量清单（`ac_31_project_lifecycle_ui` / `ac_33_34_archived_project_ui` / `ac_194_link_case_and_run_report_ui`），**清单外新红 0**；187 = 185 + 2（T294 新增）<br>**前端/契约/迁移**：`npm run build` ✓；`lint` **33 warnings / 0 errors**；契约 **37 对 + 21 端点**全一致；四库 head=`0044`（templates_v4=2）；新库 `upgrade head` 0044/12 列/V4 → `downgrade 0043`（V3 md5 变化、12 列在）→ `downgrade 0042`（12 列 0）→ `upgrade head`（0044/12 列/V4）→ 删库 **PASS**；17 期历史迁移无修改（`git diff --diff-filter=M de54031..HEAD -- migrations/versions` 空，仅新增 0043/0044）<br>**变异 M17（捕获）**：Tooltip 挂回原码 → 3 条 e2e 全红（`test_match_analysis_t241_discarded_panel_ui` / `test_t279_ac_465_ac_466_chinese_code_and_target_name` / `test_ac_500_match_surfaces_no_machine_code_ui`）；还原后复跑绿<br>**真实模型验证（项目 4=32532 · 开发库 v2 · MiniMax-M3）**：推导 `derive 455`（文档 24769/版本 25174/模板 3 V4 · 47.9s · 10 模块/24 功能/36 功能点/70 候选 · processed 18=旧轮）→ 1.4 跳转功能消失 ✅、1.5 `/login` 并入「账号密码登录」功能点 `api_info` ✅（部分）、`api_info` 8 条四段格式、`description` 不含接口路径；缺口：接口章仍抽模块「文件」+6 中文名接口功能（1.6 上传/上传文件并存）❌、`function_desc` 全空 ❌（登记 §8 → 18 期）；增量 `analysis 13391`（3.1+3.7 章 · changed 26/new 1 · 草稿 1 条 module=登录 非 NULL · call_count 28）与补验 `analysis 13392`（3.2+3.3 章 · changed 19/new 7/affected 1 · **草稿 7/7 `parent_module_name` 非 NULL**、模块=`文件`×6/`上传`×1、**无「文件共享」近义改写** ✅、call_count 28 同量级）；造数登记（derive 455 / candidates 1427~1496 / analysis 13391+13392 / results 766~792+793~819 / candidates 16+17 / drafts 2494+2495~2501 / run_logs 7339+7340，均未采纳未改基线）已写入收官总结 §5.3 | AC-500：17-10 自查 + 2 条 e2e + 5 张截图逐张核对通过；存量 6 组只登记不修（用户拍板）<br>全量回归：后端 3087/3088（1 存量红）· e2e 184/187（3 清单内红、清单外 0）· build/lint/contract/迁移往返/新库/head=0044/history 零改动全通过<br>红线：R19 ✓（原码/机器码/裸 ID 不上 17 期界面；原码留库）· R20 ✓（无物理删除）· R21 ✓ · R22 ✓（17 期迁移仅新增 0043/0044）· R23 ✓ · R24 ✓（真实 call_count 28 同量级）· R25 ✓ · R26 ✓ · R27 ✓（matcher.py 零改动）· R28 ✓ · R29 ✓（无 testid 删除）· R30 ✓（代码 0 + 测试 1）· R31 ✓ · R32 ✓ · R33 ✓ · R34 ✓；真实链路缺口如实登记（6.2 #12）→ 18 期 | `.screenshots/T294/`（5 张，逐张核对通过） |

---

## 6. 实施中调整的地方

### 6.1 任务号变更记录

| 原号 | 新号 | 原因 | 日期 |
|---|---|---|---|
| **T285** | **T285a + T285b** | 原 T285 含契约脚本 + 前端 TS 共 6 文件 → **超 R30**；**用户 2026-12-25 拍板拆两个提交**：T285a（后端 4 文件，不动契约脚本）/ T285b（`web/src/api/index.ts` + 契约脚本 2 文件，PAIRS 32 → 36 + M18）→ 各自 ≤ 5，**不登记偏差**；T289a 清单同步划掉 `web/src/api/index.ts`（变 4 文件） | 2026-12-25 |
| **T289** | **T289a + T289b** | 原 T289 涉及 5 前端 + 3 e2e = 8 文件 → **超 R30**；**用户 2026-12-24 拍板拆两个提交**：T289a（前端 5 文件）/ T289b（e2e 3 文件）→ 各自 ≤ 5，**不登记偏差** | 2026-12-24 |
| **T290** | **T290a + T290b** | T290 核心 5 文件（3 代码 + 2 计划测试）已满 R30；全量回归暴露 3 个既有测试文件需同步：`test_match_noise_and_context.py`（2 处旧 `skipped` 断言→新口径 `unavailable`）、`test_match_semantic_template.py`（AC-450 模块名需走已有基线模块名复用通路）、`test_match_prompt_alignment.py`（T284 遗留 V3/version3→V4/version4 断言）→ 拆出 T290b（3 文件）单独提交，两提交各自 ≤5 | 2026-12-25 |
| **T291** | **T291a + T291b + T291c** | 原 T291 涉及后端 3 + 新错误码 1 + 契约脚本 1 + 新建测试 1 + 前端类型 2 = 8 文件 → **超 R30**；且契约脚本改 21 / 37 **必须与前端 TS 同提交才绿**（`PAIRS` 双向比对 + `EXPECTED_ENDPOINTS` 数前端调用）→ 拆三个提交：**T291a**（后端 5：`errors.py` / `schemas.py` / `service.py` / `match_router.py` / `test_match_override.py`）· **T291b**（契约同步 5：`schemas.py` / `service.py` 标识字段 + `web/src/api/index.ts` + `web/src/pages/matchMeta.ts` + `check_frontend_contract.py`）· **T291c**（1：`test_match_override.py` 标识字段用例）→ 各自 ≤5 | 2026-12-25 |
| **T292** | **T292a + T292b** | 原 T292 清单 5 文件（`MatchEntityTable.tsx` / `matchMeta.ts` / `MatchTraceDrawer.tsx` / `web/src/api/index.ts` / 旧 e2e）；① `index.ts` 已在 T291b 完成 → 划掉；② D11 勾选态在 `MatchAnalysisPanel.tsx` 的 `selectedRowIds` → 必改（4 前端文件）；③ 新 e2e 用例新建 `test_match_override_ui.py` 会到 5 文件但「前端 4 文件 + e2e」同一提交不便定位；按用户 2026-12-26 拍板拆两提交：**T292a**（前端 4：`MatchEntityTable.tsx` / `matchMeta.ts` / `MatchTraceDrawer.tsx` / `MatchAnalysisPanel.tsx`）· **T292b**（新建 `tests/e2e/test_match_override_ui.py` + 实测小修 `MatchAnalysisPanel.tsx` 2 处 → 2 文件）→ 各自 ≤5；既有 e2e 零改动 | 2026-12-26 |

### 6.2 实施偏差

> **登记口径**：与既有测试相关的改动**必须**在此登记（**不删用例**）；
> 其他偏差（范围调整、口径变更）同样登记，并说明**用户是否同意**。

| # | 偏差 | 原因 | 用户同意 / 处置 | 日期 |
|---|---|---|---|---|
| **1** | **E-1 / E-2 / E-3 三处既有 e2e 改断言**（`test_baseline_tree_edit_ui.py:187` / `test_baseline_detail_ui.py:287` / `test_baselines_ui.py:459`+4） | 删掉树上的「第 N 版」Tag 与功能层的「版本」行后，原断言失效 | ✅ **已同意**（2026-12-24）· **T289b 执行** · 改断言不删用例 | — |
| **2** | **T289 的文件数超 R30 上限**（5 前端 + 3 e2e = 8） | 三处 e2e 改动与详情面板改动属同一逻辑单元，但文件数超限 | ✅ **已拍板：拆两个提交**（T289a 前端 5 / T289b e2e 3）→ **不登记偏差**（拆分后各 ≤ 5，符合 R30） | 2026-12-24 |
| **3** | **推翻 16 期 N1**（语义补全触发放宽） | **N1 成本前提已被证伪**——补全**整批 1 次调用**，放宽**只增 item 数、不增调用次数** | ✅ **已同意**（2026-12-24）· 理由已写进 **spec §2.2.1** | 2026-12-24 |
| **4** | **近义词表**（分享/共享、登陆/登录、帐号/账号） | 防止通用近义词计算误杀 | ✅ **已拍板**：本期做**「原文校验 + 丢弃」**（模块名不在文档原文出现 → 丢弃交人工填）；**近义词表只做有限枚举作为可读提示辅助，不做泛化** | 2026-12-24 |
| **5** | **T291 新增 2 个错误码**（`app/common/errors.py`：`INVALID_MATCH_OVERRIDE` 400 / `MATCH_OVERRIDE_MISSING` 409） | 改判目标校验失败（类型错 / 不存在 / 跨项目 / 跨版本 / 已归档）与撤销改判无痕迹需稳定 code；**既有码零改动**（AC-496） | 新码为**新增**，不改既有码语义；文件数经拆分仍 ≤5 | 2026-12-25 |
| **6** | **【撤销改判】走同路径 `DELETE .../match-results/{result_id}/override`** | spec §5.1 写「唯一新增端点」；撤销改判与改判是**同一资源**（`POST` 建立痕迹 / `DELETE` 清除痕迹）→ 端点路径唯一；契约脚本 `frontend_calls` 只抓 `client.get/post/patch`，DELETE 不计入 `EXPECTED_ENDPOINTS` → 锚点 **20 → 21** 与 spec 一致 | 端点资源唯一；契约锚点与 spec 一致 | 2026-12-25 |
| **7** | **D10「同版本」的降级口径**：revision `structure_json` 不可用（存量未冻结）→ 只校验「同项目」 | 存量 revision 没冻结结构时无从判「版本内实体」；与 `_resolve_baseline_version` 的降级口径一致（不阻断）。**结构可解析时严格按冻结 id 集合校验**（跨版本 → 400） | 降级只在无冻结结构时生效；单测覆盖冻结结构下的跨版本 400 与同版本 200 | 2026-12-25 |
| **8** | **累加视图改判标识恒 false（已知限制）**：改判 / 撤销改判只在批次视图可用 | 聚合接口 `MatchAggregateRowOut` 不下发改判标识（`toAggregateTableRow` 恒填 `overridden=false`）；且聚合行跨批次改判语义有歧义。需先给聚合接口补字段 + 契约 **37 → 38** | ✅ **用户 2026-12-26 拍板**：另登 **18 期**（需聚合接口补字段）；**T292 在累加视图加提示条**「改判只在批次视图可用」+ 代码注释标注 | 2026-12-26 |
| **9** | **T292b 顺带修 `MatchAnalysisPanel.tsx` 2 处**（T292a 已提交后的同文件小修）：① 撤销改判确认框正文去字面 `**`（改 `<strong>`）；② 下拉 options 用 `useMemo` 固定引用 | ① 截图逐张核对时发现新增确认框正文把 markdown `**` 字面渲染上屏（既有【撤销】确认框同款瑕疵未动，仅修新增文案）；② T292b e2e 复跑暴露 antd v6 虚拟列表因每渲染新建 options 数组而反复重算、可见选项闪断（一次 `all_inner_texts()` 抓到空数组） | 同文件（T292b 共 2 文件 ≤5）；修后 `build` / `lint` / e2e 连跑两次全绿；**未改既有 e2e**、未改既有 testid | 2026-12-26 |
| **10** | **既有 e2e 2 文件 4 处「悬浮可见丢弃码原码」断言改为「悬浮中文说明、不含原码」**（`test_match_discard_split_ui.py` L338/L349、`test_match_analysis_ui.py` L813/L823） | 17-9 要求丢弃码 Tooltip 不露原码（R19）；AC-465 旧断言钉的是「悬浮可见原码」 | T293 计划内「回溯 AC-465 原码断言」；**改断言不删用例**；其余断言（中文码 / 目标名 / 分页 / 截断 / 折叠）零改动通过 | 2026-12-26 |
| **11** | **丢弃面板两张表加 `maxWidth = 980（四列总宽）` + `overflowX:auto`**（任务书未写此细节） | 四列都给显式 width 后，若表格仍按 `width:100%` 铺满宽屏容器，多出的宽度会**按比例摊宽每列**（实测 1680 视口「原因」列 320 → 396，既有 AC-468 `≤360` 断言红） | **不改 AC-468 断言**；改表格 `maxWidth + overflowX`（宽屏各列恰固定、窄屏表格自身滚动）；复跑 AC-468（320px / 溢出 0px）与 AC-499 三视口全绿 | 2026-12-26 |
| **12** | **真实模型验证登记的两处真实链路缺口（未在本期扩范围修）**：① 推导模板 V4 输出 JSON 示例未列 `function_desc` / `api_info`（仅规则 12/13 正文追加）→ 真实模型 `function_desc` 填充 0 条、函数层 `api_info` 0 条；② 接口章仍抽模块「文件」+ 6 个中文名接口型功能（`is_interface_function` 只认 `/path` 形态）→ 1.6「上传 vs 上传文件」并存 | 真实模型在项目 4 重跑推导 455 暴露；修①需新迁移升版（不可改 0044，R22），修②需评估兜底判据 / 规则 13；均超 T294 零代码改动范围 | **如实登记 → 18 期评估**（收官总结 §5 / §8）；本期单元测试 AC-485/486/487 仍通过（Mock 口径） | 2026-12-26 |

### 6.3 执行前已拍板的 4 个待定项（D10 ~ D13）

| 原待定项 | 拍板 | 对应决策点 | 落点 |
|---|---|---|---|
| **Q1** 改判目标是否必须在本轮候选清单内 | **选 A**：允许指向**任何本项目基线实体**（不限候选清单内），审计留痕；**附加约束：同项目 / 同版本**（跨项目 / 跨版本 → 400） | **D10** | spec §3.6 / §5.1 / AC-495 · T291 / T292 |
| **Q2** 改判后是否自动勾选 | **选 A**：改判后**自动勾选**；撤销改判**恢复原勾选态** | **D11** | spec §3.6 / §6.1 · T292 |
| **Q3** 疑似跳转在候选抽屉的呈现 | **选 A**：**纯文本提示**（`rationale` 前缀直接渲染） | **D12** | spec §3.4 / §6.1 · T288（**零前端改动**：`baselineDeriveNodes.rationaleHint` 已直接渲染 rationale） |
| **Q4** 无 approved revision 时「基线版本」显示 | **选 A**：**「待分配」**（复用 `formatSnapshotVersion`）；取值**取 `revisions[0]`**（列表拉取时已按 `status:'approved'` 过滤，不再二次筛；不用后端 `_latest_revision`） | **D13** | spec §6.1 · T289a |
