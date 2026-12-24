# 16 期 · 基线优先的体验纠错与推导归并（tasks）

> **spec**：`specs/16-baseline-first-ux-and-derivation/spec.md`
> **plan**：`specs/16-baseline-first-ux-and-derivation/plan.md`
> **方案稿**：`.trae/documents/16-baseline-first-ux-and-derivation.md`（已拍板，REV-1 ~ REV-11）

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| **任务号区间** | **T272 ~ T282**（连续整数，**无小数号**；15.6 期收官 T271） |
| **AC 区间** | **AC-459 ~ AC-482**（**24 条**，连续，**无缺号**；15.6 期收官 AC-458）<br>（收官事实修正 2026-12-24：原写 AC-459 ~ AC-479，漏计 AC-480 ~ AC-482） |
| **迁移 head（本期开始前）** | **`0041`** |
| **迁移 head（本期目标）** | **`0042`**（**新增一条迁移**：把匹配模板正文升 V3 + 追加抽取口径段；推导模板追加「按业务概念命名」段。**零新列、零新表**） |
| **迁移的三个不可动的文件** | **`0037` / `0040` / `0041` 零改动**（C6 / Z2）——它们是**历史快照**；`0040` 的升版 / 降级护栏在正文升到 V3 后**会抛错**，所以**不能靠改 `0040` 来承载新正文**，必须**新增 `0042`** |
| **`0042` 的降级口径** | 匹配模板还原到 **V2**（`version_no=2`，**不是 V1**——V2 含 15.5 期的抽取口径段）；推导模板**去掉**追加的那段（AC-480 / Z4） |
| **后端全量基线** | **2912 passed / 1 failure / 0 errors / 0 skipped**（T273 收官实跑 2026-12-23，干净库 `aitest_copilot_clean`，**串行** 15m23s；**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`——**stash 复核过**：干净树上单跑**仍红** → **非本期引入**；本期对 `app/automation/` 与 `tests/automation/` **零改动**） |
| **增量模块基线** | `tests/incremental` **1417 passed / 0 failed**（T273 收官实跑） |
| **e2e 基线** | **165 条**（15.6 期收官实跑 **163 passed / 2 failed**；**2 条是登记在册的存量红** `ac_31_lifecycle` / `ac_33_34_archived`，**已单独复跑确认**，**不新增**） |
| **前端基线** | `npm run build` 零报错；`npm run lint` **33 warnings / 0 errors**，本期**零新增** |
| **契约脚本基线** | `EXPECTED_ENDPOINTS = 20`、`EXPECTED_PAIRS = 32` —— **本期零新增端点 → 两个锚点都不变** |
| **干净库 / e2e 库** | `aitest_copilot_clean` / `aitest_copilot_e2e`（`scripts/run_e2e.py` 自动处理） |
| **已知存量红** | ① e2e `test_ac_31_lifecycle` ② e2e `test_ac_33_34_archived` ③ 后端 `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`（**stash 复核过** → 非本期引入；**不修、不阻塞交付**） |
| **本期范围** | **6 件事**：**S6' → S5 → S1 → S4 → S2 → S3**（= 执行顺序） |

### 0.1 本期总红线（每个 Task 都要守）

| # | 红线 | 怎么验 |
|---|---|---|
| **R1** | **零新列 / 零新表** | `git diff --stat app/models/` 为空；`git diff migrations/versions/0042_*.py` **只应出现 `prompt_templates` 的 UPDATE**，**无 `op.add_column` / `op.create_table` / `op.drop_column`** |
| **R2** | **历史迁移零改动**（`0037` / `0040` / `0041`） | `git diff migrations/versions/0037_* migrations/versions/0040_* migrations/versions/0041_*` **必须为空**；只有 `0042_*.py` 是**新建** |
| **R3** | **迁移 head = `0042`**，且 `0042.down_revision == "0041"` | `alembic heads` 输出 `0042 (head)` |
| **R4** | **`0042` 的降级还原到 V2（不是 V1）** | 往返验证：降级后 `version_no == 2` 且正文 == `0040` 的 V2 常量；再升级后正文 == V3（AC-480） |
| **R5** | **护栏三张词表与判定顺序逐字不变** | `git diff -U0 app/incremental/matcher.py` 的删除行**只有 `_stats` 分组**；断言三张词表字面量未变 |
| **R6** | **丢弃码后端值逐字不变** | 断言 `matcher.py` 的 `MATCH_*` 枚举字面量未变 |
| **R7** | **旧链路 `stats["discarded"]` 逐字不变** | 既有 `test_...discarded...` 用例**零改动通过** |
| **R8** | **`[MATCH_SYSTEM]` 前缀一字不动** | 断言模板正文首行仍以 `[MATCH_SYSTEM]` 开头 |
| **R9** | **不物理删除任何行** | `git diff` 扫 `delete(` / `.delete()` |
| **R10** | **零新增端点** | `git diff app/**/router.py` 为空；契约锚点保持 **20 / 32** |
| **R11** | **不改 `app/common/errors.py`** | `git diff app/common/errors.py` 为空 |
| **R12** | **不改 `app/baselines/new_drafts.py` 写路径** | `git diff app/baselines/new_drafts.py` 为空 |
| **R13** | **既有 testid 不改名** | `git diff -U0 web/src/pages/Match*.tsx \| Select-String "data-testid"` 只应出现新增行 |
| **R14** | **单任务改动文件数 ≤ 5**（**只计代码 + 测试文件**；`spec.md` / `plan.md` / `tasks.md` 三件套回填**不计入**——2026-12-23 用户定稿） | 逐提交 `git diff --stat`（剔除三件套） |
| **R15** | **不新增 npm 依赖** | `git diff web/package.json` 为空 |
| **R16** | **顶层 Tab 仍是 8 个** | e2e 断言 `page.get_by_role("tablist").first.get_by_role("tab")` 计数 = 8 |
| **R17** | **归并后功能点数量与挂载关系不变** | 单测断言：归并前后**功能点总数**一致、每个功能点的**父功能**一致 |
| **R18** | **两页丢弃明细严格分离** | 单测断言：候选剔除**绝不**进 `match_discarded`，实体丢弃**绝不**进 `match_filtered` |

---

## 1. 执行约定

> **引用** `specs/验证约定.md`（铁律），**不复制**。

### 1.1 通用

1. **开跑前环境自检**：`.\.venv\Scripts\python.exe scripts\dev_check.py`（跑 e2e 加 `--expect-db e2e`）。
2. **任何连库的命令先显式设 `$env:DB_DSN`**——不设它默认连远程库。
3. **后端全量必须串行**（`-n auto` 会 Deadlock）；用 `--junitxml` 读数字；**不在命令行重复给 `-q`**。
4. **严禁修改既有测试来「强行通过」**：若是新代码导致老测试失败 → **修代码**；若是老测试真过期 → **在汇报里显式说明原因，经用户同意后**才改（spec §7.1 已登记本期**预期的**过期项）。
5. **每 Task 完成后先回填再汇报**（`tasks.md` §5 / §6 + `spec.md` / `plan.md` 按需做**事实修正**）。
6. **每个 Task = 一个提交**；**按 T 号从小到大推进**，不得跳号回头。
7. **文件数红线口径（2026-12-23 用户定稿，全任务生效）**：R14「单任务改动文件数 ≤ 5」**只计代码 + 测试文件**；`spec.md` / `plan.md` / `tasks.md` 三件套文档回填**不计入**红线。

### 1.2 前台验证约定（本期有前端改动 → 必做）

**三层口径，缺一不可**（`specs/验证约定.md` §4）：

| 层 | 做什么 | 落在哪 |
|---|---|---|
| ① **e2e 用例** | 断言写进 `tests/e2e/`，`shot` 夹具落截图 | **本期新建 3 个独立文件**（`test_match_discard_split_ui.py` / `test_match_module_present_ui.py` / `test_workspace_layout_ui.py`）——**不混进既有文件** |
| ② **一次性截图核对** | 起环境跑完整链路，**逐张看截图**确认无折行 / 错位 / 空白 | `.screenshots/T<号>/`，**文件名含 AC 编号** |
| ③ **红线专项** | 行高 ≤ 40px、`scrollWidth > clientWidth`、词汇零残留、两按钮不合并 | 每个 Task 的「实跑核对点」 |

**起环境命令**（**必须显式传 `DB_DSN`**，否则后端读 `.env` 连开发库、数据写错库）：

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py
.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e
```

**造数登记**：会写库的验证动作**必须先圈定数据归属**——造完隔离数据**立即**登记项目 ID / 用途，并告知用户「**这几条是我造的，请勿同时操作**」。

**清场**：本期**零新增表** → `cleanup_e2e_data` **无需改动**；但**新增的草稿 / 结果行**要确认被既有清理逻辑覆盖（`baseline_new_drafts` / `incremental_match_results` 已在清单里）。

### 1.3 模板正文改动的特殊约定（本期**新增迁移 `0042`**，不手工同步库）

| # | 约定 |
|---|---|
| 1 | **历史迁移零改动**：`0037` / `0040` / `0041` **一个字节都不许改**（C6 / R2）——它们是**历史快照** |
| 2 | **为什么不能改 `0040`**：它的**升版护栏**（正文既不是 V1 也不是 V2 → 抛错）与**降级护栏**（`version_no != 2` → 抛错）在正文升到 V3 后**都不成立** → **`0041 → 0040` 的降级链直接断** → 迁移往返验证过不了 |
| 3 | **`0042` 的降级必须还原到 V2**（**不是 V1**）——V1 **不含** 15.5 期的抽取口径段，降回 V1 会**悄悄改变匹配行为**（AC-480 / R4） |
| 4 | **迁移文件是历史快照，不许 import 别的迁移** → `0042` 里要**逐字抄一份**新正文（`0037` / `0040` 的同款做法） |
| 5 | **不手工同步五库**——**迁移自己保证**新库与老库一致（AC-482）；**逐库查 `version_no` 是「验证」，不是「同步手段」** |
| 6 | **逐字锚点用例分两类**：钉 `0040` 常量之间一致性的**应当仍绿**；只改与「当前库状态」绑定的那几条 |
| 7 | **改完迁移文件后必须重跑 `upgrade head`** 还原库（若期间做过变异测试） |
| 8 | **`[MATCH_SYSTEM]` 前缀一字不动**（Mock 按 `startswith` 分流） |

---

## 2. 任务拆分

> **按 T 号升序（= 执行顺序）**。每 Task **≤ 5 个文件**（只计代码 + 测试文件；三件套文档回填不计入，见 R14 注记）。

---

### T272 · 后端：实体短名抽取兜底纯函数

**前置**：无
**产出**：

| 文件 | 动作 |
|---|---|
| `app/incremental/match_context.py` | 改：新增短名抽取**纯函数**（剥「句号前小标题」/ 表格行取首列 / 可用性判据 / 抽不出返回 `None`） |
| `tests/incremental/test_match_context.py` | **新建**（该文件**当前不存在**）：短名抽取用例（**喂 14 个真实实体名**） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_context.py --junitxml=var/pytest-t272.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **抽法形态** | 「登录失败。同一账号连续失败5次锁定15分钟…」→ **「登录失败」**（**句号前的小标题**，**不是**「首句截断」） |
| **表格行** | 「/login \| POST \| 修改 \| …」→ **「/login」**（取首列） |
| **可用性判据** | 「变更后」/「变更前」→ **不采纳**（无动词 / 无业务名词）→ 走抽取阶段过滤或返回 `None` |
| **抽不出不猜** | 「强制HTTPS需要在部署侧配置证书与跳转规则…」→ 返回 `None`（**不产出垃圾短名**） |
| **幂等** | 同一段正文两次抽**结果相同** |
| **不丢信息** | 抽完后**整段正文仍在** `excerpt` / `context` 里 |

**变异测试**：M1（改成「首句截断 N 字」）→ AC-479 红；M2（抽不出就猜）→ AC-475 红。

✅ **已完成**（T272 · commit `ac9fea2` · 纯函数层，未接入 `extract_entities` —— 接入在 T273）

**实施口径（3 处落地决定，均可单测钉住）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **短名 = 第一个**中文**句号「。」前的那段**（不是 ASCII 句点） | 正文里「6.1」「sessionID」带 ASCII 句点；按 ASCII 切会切错 |
| 2 | **可用性判据 = 命中业务词表**（`SHORT_NAME_BUSINESS_WORDS`，79 个词）**或**本身是接口路径形态（`/login`） | 「变更前 / 变更后」**不含任何业务词** → 不采纳；接口路径**不查词表**也认 |
| 3 | **抽不出 → 返回 `None`，不猜** | 调用方据此保留原名 + 标记「未收敛」（AC-475） |

**T272 的 5 处核对点全部实跑命中**：

| 核对点 | 实跑结果 |
|---|---|
| **抽法形态** | 「登录失败。同一账号连续失败5次锁定15分钟…」→ **「登录失败」**（4 字） |
| **表格行** | 「/login \| POST \| 修改 \| …」→ **「/login」**；「/qrlogin/status \| GET \| 新增 \| …」→ **「/qrlogin/status」** |
| **可用性判据** | 「变更前。…」「变更后.…」→ **`None`**（业务词表不命中） |
| **抽不出不猜** | 「强制HTTPS需要在部署侧配置证书与跳转规则…」→ **`None`**（无小标题结构 + 超 20 字） |
| **幂等** | 14 条真实名各抽两次 → **结果全同**；短名再抽一次 → **还是它自己** |

**新增文件**：`tests/incremental/test_match_context.py`（**22 条用例**，AC-474 / AC-475 / AC-479）
**真实数据**：14 条实体名逐字取自开发库 `aitest_copilot_v2` 的 **analysis 13388**
（`incremental_analyses.stats.match_discarded[*].entity_name`，CHAR_LENGTH 35~61）

**变异测试 2/2 全部被捕获**：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **M1** | `_short_name_candidate` **不按句号切**，整串截 20 字 | **12 条红**（AC-479 的 6 条中文小标题 + 「不是首句截断」+ 「ASCII 句点不切」+ AC-475 的 4 条反例） |
| **M2** | 三处判据不通过时**都猜一个**（截前 20 字） | **7 条红**（AC-475 的 4 条反例 + 结构标记 + 空串 + 标签残留） |

> ⚠️ **M1 第一版是假变异**：最初写成「切完句号再截 20 字」——**与正确实现语义等价**
> （句号前那段本来就 ≤ 20 字）→ 只红 1 条 → 按验证约定 §3.7 铁律九**重选变异点**
> （去掉句号切分这一步）→ 12 条红。

**红线核对**：**2 个文件**（≤ 5 ✅）· `app/models/` **零改动** · `matcher.py` **零改动** · 迁移文件 **零改动**

---

### T273 · 后端：接入短名抽取 + 定稿抽取口径正文

**前置**：T272
**产出**：

| 文件 | 动作 |
|---|---|
| `app/incremental/match_context.py` | 改：`extract_entities` 接入短名抽取；短名进 `entity_name`，**整段正文进 `context_text` / `excerpt`** |
| `tests/incremental/test_match_context.py` | 改：端到端断言（落库实体名 ≤ 20 字 + 正文可查） |

> ⚠️ **模板正文不在本 Task 落**——由 **T274 的 `0042`** 统一承载（**一次升版，三处口径**：匹配模板 +2 键、抽取口径段、推导命名段）。
> 本 Task 只负责**定稿口径的正文内容**（交给 T274 落进迁移）。

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_context.py --junitxml=var/pytest-t273.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **落库粒度** | `CHAR_LENGTH(entity_name) <= 20` |
| **信息不丢** | 整段正文**可在 `context_text` 里查到**（AC-474） |
| **未收敛标记** | 抽不出的实体**保留原名 + 标记「未收敛」**（AC-475） |
| **口径正文已定稿** | 「正文长句不是实体名」的那段正文**已写好**，可交给 T274 落进 `0042`（**本 Task 不碰迁移**） |

**T273 定稿的「抽取口径」正文（交给 T274 落进 `0042` 的迁移副本，逐字使用）**：

```
【实体抽取口径】
- 需求实体是功能名，不是段落正文。
- 「小标题。正文」结构的段落（如「登录失败。同一账号连续失败5次锁定15分钟…」），
  实体名只取第一个中文句号前的小标题（「登录失败」）。
- 表格数据行的实体名取首列（如 /login、/qrlogin/status）。
- 「变更前」「变更后」等文档结构标记不是功能名。
- 抽不出短名时保留原名并标记「未收敛」，不得臆造名字。
```

✅ **已完成**（T273 · commit `bf13fcf` · 接入层）

**实施口径（2 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **只对 > 20 字的名字做收敛**（`len(name) > SHORT_NAME_MAX_LENGTH` 才调 `extract_short_name`）；≤ 20 字**原样保留** | 既有测试里的短名（「账号密码登录。」）**零改动仍绿**（增量全量 1417 passed）——避免为口径漂移改老测试 |
| 2 | **「未收敛」用 `RequirementEntity.name_converged: bool = True` 标记**（`match_prompt.py`，**带默认放末尾** → 既有构造点零改动）；抽不出时置 `False` + 保留原名 | AC-475 的「标记『未收敛』」需要有落点；不带进名字（不破坏 ≤ 20 字），不新增列 |

**T273 的 4 处核对点实跑结果**：

| 核对点 | 实跑结果 |
|---|---|
| **落库粒度** | `CHAR_LENGTH(entity_name) <= 20`：DB 级用例取落库行 `entity_name == "登录失败"`（4 字）命中 |
| **信息不丢** | `context_text` 信封的 `raw_context` 含「同一账号连续失败5次锁定15分钟」整段正文 |
| **未收敛标记** | 4 条长正文反例（「变更前…」「变更后…」「新增tbl_login_attempt…」「强制HTTPS需要…」）→ 保留原名 + `name_converged=False` |
| **口径正文已定稿** | 见上方代码块（T274 的 `0042` 直接逐字取用；本 Task 未碰迁移） |

**变异测试 2/2 全部被捕获**：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **A** | 接入点关闭（`if False`，不收敛） | **4 条红**（收敛 / 正文 / 未收敛 / DB 落库用例） |
| **B** | 抽不出时**截前 20 字猜一个** | **1 条红**（`test_t273_extract_entities_unconverged_keeps_original_name_and_marks`） |

**红线核对**：**3 个代码文件**（`match_context.py` / `match_prompt.py` / `test_match_context.py`）≤ 5 ✅ · `app/models/` 零改动 · 迁移零改动 · `matcher.py` 零改动 · `match_context.py` **零删除行**

### T274 · 迁移：新增 `0042`（匹配模板升 V3 + 两处口径追加）

**前置**：T273（抽取口径的**内容**要先定下来，`0042` 才能落正文）
**产出**：

| 文件 | 动作 |
|---|---|
| `migrations/versions/0042_match_template_v3.py` | **新建**：`revision="0042"` / `down_revision="0041"`；匹配模板正文升 V3（`version_no` 2 → 3，**输出契约 +2 键** + 填法说明）；推导模板**追加**「按业务概念命名」段；**downgrade 还原到 V2**（不是 V1） |
| `tests/migrations/test_0042_match_template_v3.py` | **新建**：升版 / 降级 / 幂等 / 往返用例（纯函数，**不碰库**） |
| `tests/incremental/test_match_prompt_alignment.py` | 改：**只改与「当前库状态」绑定的那几条**（见下方核对点） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/migrations/test_0042_match_template_v3.py --junitxml=var/pytest-t274.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt_alignment.py --junitxml=var/pytest-t274b.xml
& .\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **契约含两键** | 模板正文含 `matched_target_id` / `matched_target_type`（AC-471） |
| **版本号** | `version_no` = **3** |
| **前缀不动** | 首行仍是 `[MATCH_SYSTEM]`（R8） |
| **填法说明** | 模板里写清「**必须从候选清单里选 id，给不出就判 null**」 |
| **历史迁移零改动** | `git diff migrations/versions/0037_* 0040_* 0041_*` **为空**（R2） |
| **head 正确** | `alembic heads` = `0042 (head)`；`0042.down_revision == "0041"`（R3） |
| **往返干净** | `downgrade 0042 → 0041` 后 `version_no == 2` 且正文 == **`0040` 的 V2 常量**（**不是 V1**）；再 `upgrade → head` 回到 V3（AC-480 / R4） |
| **新库一致** | 全新库 `upgrade head` → `version_no == 3` 且正文含两个新键（AC-482） |
| **逐字锚点分类处理** | **钉 `0040` 常量之间一致性的两条**（`test_ac_429_v1_constant_matches_0037_seed` / `test_ac_429_v2_is_v1_plus_section`）**应当仍绿**（`0040` 零改动）；**只改** `test_ac_429_template_version_is_2` / `test_ac_429_db_prompt_matches_v2_constant` / `test_ac_429_downgrade_*`（改指 `0042`） |

**变异测试**：M6（模板去掉 `matched_target_id`）→ AC-471 红。

✅ **已完成**（T274 · commit `40b5129`；口径变更 commit `2a04246` · 纯迁移 Task）

**实施口径（5 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **推导模板的「人工改动护栏」= 覆盖**（一律写回 V3；匹配模板**仍是报错**） | **2026-12-23 口径变更（用户拍板「并入」）**：开发库 `aitest_copilot_v2` 的推导模板被管理员手工改过（`version_no=4`，自己加了 3 条归集规则）；**这 3 条规则已并入 V3 正文**（规则 9 未吸收的 4 句并入【命名口径】，规则 10 / 11 作为独立规则并列其后、编号顺延）→ V3 是管理员版本的**超集**，覆盖 = 升级而不是丢弃编辑；四库因此统一 `version_no=3` + 正文一致（AC-482）。原「跳过」口径作废（见 §6.2 偏差 6） |
| 2 | **upgrade / downgrade 都「先算后写」**（两个模板都算完才落库） | MySQL DDL 非事务——任一护栏抛错时若已写了一半，库会停在「升了一半」的状态（`alembic_version` 没更新、正文却改了）。`0040` 是「先写后断言」，这里收紧一步 |
| 3 | **`0042` 里逐字抄了 V1 / V2 / 推导模板 V2**（不 import 别的迁移） | 迁移文件是**历史快照**；`tests/migrations/test_0042_match_template_v3.py` 的 `test_ac_481_historical_migrations_are_untouched` 钉住「本文件的 V2 == `0040` 的 V2 常量」这条防漂移的钉子 |
| 4 | **推导模板的 V3 追加【命名口径】段**（不是改写原规则 3） | 原规则 3「名称用文档里的原词，不要改写」**方向相反**（鼓励照抄章节标题）；但改写既有规则是更大的动作 → **追加一段**澄清它（「原词」指业务概念本身的原词，不是章节标题的编号与结构描述） |
| 5 | **`version_no` 口径统一改成「不低于」**（`test_ac_248_derive_template_was_upgraded`：`== 2` → `>= 2`） | 正文变了版本号就 +1 是本项目既定口径（`0030` / `template_service.update_template`）——写死等值 = 每加一期改模板的迁移就要手改这里 |

**T274 的 9 处核对点实跑结果**：

| 核对点 | 实跑结果 |
|---|---|
| **契约含两键** | ✅ 库里的正文含 `matched_target_id` / `matched_target_type`（四个库逐库查过，全 True） |
| **版本号** | ✅ `version_no` = **3**（匹配模板 + 推导模板都是 3；**四个库全一致**——开发库的推导模板 v4 已被 V3 覆盖） |
| **前缀不动** | ✅ 首行仍是 `[MATCH_SYSTEM]`（推导模板仍是 `[DERIVE_SYSTEM]`） |
| **填法说明** | ✅ 正文含「**必须从候选清单里选 id**」与「**给不出就判 null**」两句（写死字面量断言） |
| **历史迁移零改动** | ✅ `git diff migrations/versions/0037_* 0040_* 0041_*` **为空** |
| **head 正确** | ✅ `alembic heads` = `0042 (head)`；`0042.down_revision == "0041"` |
| **往返干净** | ✅ `downgrade 0042 → 0041` 后 `version_no == 2` 且正文 **== `0040` 的 V2 常量**（≠ V1）；再 `upgrade → head` 回到 V3 且正文逐字一致。**更深一层**：`0042 → 0041 → 0040 → 0039` 全链降级 + 逐级升回也走通（`0040` 的降级护栏仍成立） |
| **新库一致** | ✅ 全新空库 `upgrade head` → `version_no == 3` 且正文含两个新键（**不手工同步五库**——迁移自己保证） |
| **逐字锚点分类处理** | ✅ 钉 `0040` 常量之间一致性的两条**仍绿**（`test_ac_429_v1_constant_matches_0037_seed` / `test_ac_429_v2_is_v1_plus_section`）；只改了「钉当前库状态」与「钉 `0040` 降级行为」的那几条 |

**口径变更（2026-12-23 · 用户拍板「并入」）**：偏差 6 由「跳过」改为「按本期标准升级覆盖」——

| 项 | 内容 |
|---|---|
| 规则 9 的 4 句（未吸收） | **并入【命名口径】段**（同业务域归集 / 语义重复只留一条 / 优先界面容器 / 跨章节合并到同一模块），与已有表述整合、不逐字重复 |
| 规则 10（结果区分） | 独立规则**并列在【命名口径】之后**，编号 **10**（措辞整理、原意保留） |
| 规则 11（同界面附属能力） | 同上，编号 **11** |
| 迁移处置 | 推导模板 `upgrade()` **无条件覆盖为 V3**（删除 `derive_is_manually_edited` 跳过分支）；匹配模板护栏**保持报错** |
| 四库核对 | 四库均 `head=0042` / 匹配 v3 == V3 / 推导 v3 == V3（len=1325）；开发库从 4 降到 3 是**迁移版本号归一**，内容已并入未丢 |

**变异测试 6/6 全部被捕获**（每个都**真的红**，跑完按铁律九**还原文件 + 重跑 `upgrade head` 还原库**；M1~M4 在口径变更后**重跑复核**，条数不变）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **M1** | 模板去掉 `matched_target_id`（改成 `target_id`） | **3 条红**（AC-471 的两键断言 + 库正文逐字比对 + 往返用例） |
| **M2** | 降级还原到 **V1**（而不是 V2） | **5 条红**（AC-480 的 `assert 1 == 2` + 往返纯函数 + 降级护栏 + 往返真跑） |
| **M3** | `0042` 的 upgrade **不带幂等保护** | **2 条红**（两个文件的幂等用例） |
| **M4** | 改 `0040` 的 V2 正文一个字 | **4 条红**（AC-481 历史一致性 + AC-480 降级目标 + `0040` 降级护栏 + 往返真跑）——**降级链断**被抓住 |
| **M5**（新口径新增） | 推导模板 V3 **丢掉【模块归属规则】段** | **5 条红**（4 条新增断言：`test_derive_v3_is_v2_plus_section` / `..._keeps_admin_rules_after_naming_section` / `..._contains_admin_result_distinction_rule` / `..._contains_admin_sub_feature_rule` + 往返真跑降级护栏） |
| **M6**（新口径新增） | 推导模板升版**退回「人工改动报错」**（旧口径回归） | **1 条红**（`test_derive_upgrade_overwrites_admin_edited_v4`） |

**红线核对**：**4 个文件**（`0042_match_template_v3.py` / `test_0042_match_template_v3.py` / `test_match_prompt_alignment.py` / `test_structured_description.py`）≤ 5 ✅ · `app/models/` **零改动** · `app/incremental/` **零改动** · 迁移文件 `0037`/`0040`/`0041` **零改动** · `0042` 里**无** `op.add_column` / `op.create_table` / `op.drop_column` · 前端 **零改动**（Playwright / e2e **不适用**）

---

### T275 · 后端：`OUTPUT_REQUIREMENT` 同步 + 防漂移钉子

**前置**：T274
**产出**：

| 文件 | 动作 |
|---|---|
| `app/incremental/match_prompt.py` | 改：`OUTPUT_REQUIREMENT`（`:101-116`）**补两个键** + 填法说明（与模板正文**同构**） |
| `tests/incremental/test_match_prompt.py` | 改：键集合断言同步 + **新增「两处同构」钉子用例**（当前**没有**任何用例钉 `OUTPUT_REQUIREMENT` ↔ 模板正文的一致性） |
| `tests/incremental/test_match_prompt_alignment.py` | 改：若需补「两处同构」的断言 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt.py tests/incremental/test_match_prompt_alignment.py --junitxml=var/pytest-t275.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **两处同构** | `OUTPUT_REQUIREMENT` 与模板正文的**键集合一致**（**新增的钉子用例**；当前**没有**用例钉这一致性 → **必须新增，不能只同步旧断言**） |
| **末尾不变** | `test_output_requirement_contract_is_tail` 仍绿（`## 输出要求` 在末尾） |
| **稳定不变** | `test_user_prompt_is_stable_across_calls` 仍绿（候选排序键不变） |
| **零模型调用增量** | 匹配仍是**每实体 1 次调用**（S5 只改契约，**不增加调用**） |

**变异测试**：M7（只改一处不同步）→ **新增的同构钉子**红。

✅ **已完成**（T275 · 本提交 · 纯后端常量 + 防漂移钉子）

**实施口径（3 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **`OUTPUT_REQUIREMENT` 的契约 JSON 补两键**：`matched_target_id` / `matched_target_type`（放在 `reasons` 之后、`target_module_name` 之前），并加「填法」四条 | 与模板正文 V3 的【输出契约补充】段**同句同构**（关键句「**必须从候选清单里选 id**」「**给不出就判 null**」）；`target_module_name` 保留原位（T246 的既有语义不变） |
| 2 | **「两处同构」钉子放 `test_match_prompt.py`**（按路径加载 `0042` 的 V3 常量，**不碰库**） | 断言同时钉「键集合」与「只改一处」两个方向；`test_match_prompt_alignment.py` 已有「DB 正文 == `0042` 的 V3 常量」（`test_ac_471_db_prompt_matches_v3_constant`）→ 传递闭包覆盖「库正文 ↔ 末尾段」，故**该文件不改**（产出表写的是「若需补」） |
| 3 | **登记一个既有差异**：`EXPECTED_OUTPUT_ONLY_CONTRACT_KEYS = ("target_module_name",)` | 15 期 T246 只把 `target_module_name` 加在末尾段，模板正文从没加过——**不是本期漂移**；钉子断言 `output_keys - template_keys == {"target_module_name"}`，**新增任何单边键必红** |

**T275 的 4 处核对点实跑结果**：

| 核对点 | 实跑结果 |
|---|---|
| **两处同构** | ✅ 新增钉子 `test_two_places_share_the_same_contract_keys` 绿：模板 V3 键集合 = **7 键**（5 基础 + 2 新键）；`OUTPUT_REQUIREMENT` 键集合 = **8 键**（7 键 + `target_module_name`）；`output_keys - template_keys == {"target_module_name"}` |
| **末尾不变** | ✅ `test_output_requirement_contract_is_tail` 仍绿（键清单同步为 8 键；`prompt.endswith(OUTPUT_REQUIREMENT)` 仍成立） |
| **稳定不变** | ✅ `test_user_prompt_is_stable_across_calls` 仍绿（候选排序键不变） |
| **零模型调用增量** | ✅ `tests/incremental/test_matcher_guards.py::test_run_match_default_mock_is_new`（`len(provider.calls) == 1`）与 `::test_run_match_caps_entities_at_100`（`calls == MAX_ENTITIES`）仍绿 |

**变异测试 M7（两方向）全部被捕获**（只跑 `test_match_prompt.py`，**不碰库**，跑完还原文件）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **M7a** | 只改末尾段：`OUTPUT_REQUIREMENT` 去掉 `matched_target_id` 键 | **3 条红**（`test_output_requirement_contract_is_tail` / `test_output_requirement_contract_keys_are_exact` / **同构钉子**） |
| **M7b** | 只改模板正文：`0042` 的 `OUTPUT_CONTRACT_SECTION` 去掉 `matched_target_type` 键 | **1 条红**（**同构钉子**——只改模板一处也被抓） |

**红线核对**：**3 个文件**（`app/incremental/match_prompt.py` / `tests/incremental/test_match_prompt.py` / `tasks.md`）≤ 5 ✅ · `app/models/`、`migrations/versions/`、`app/incremental/matcher.py`、`app/common/errors.py`、`web/package.json` **零改动** · 无 `delete(` · `check_frontend_contract.py`「前后端字段与路径全部一致」（`EXPECTED_ENDPOINTS = 20` / `EXPECTED_PAIRS = 32` 不变）· 前端 **零改动**（Playwright / e2e **不适用**）

---

### T276 · 后端：归一化纯函数 + 单测

**前置**：无（**可与 T272 并行开发**，但**执行仍按 T 号**）
**产出**：

| 文件 | 动作 |
|---|---|
| `app/baselines/derive.py` | 改：新增归一化**纯函数**（剥类型后缀 + 前缀/超集合并 + 取核心名） |
| `tests/baselines/test_derive.py` | 改：归一化用例（**含对例** + **幂等**） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/baselines/test_derive.py --junitxml=var/pytest-t276.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **主路径** | 「登录功能模块」/「登录功能界面」/「登录」→ 核心名全等「**登录**」 |
| **对例（不误合）** | 「系统设置」vs「管理后台」→ **核心名不同 → 不合并**（AC-460） |
| **前缀/超集** | 「文件分享」vs「文件分享功能」→ 合并到「**文件分享**」 |
| **只做整段剥离** | 「系统设置」**不以**「系统」结尾 → **不动**（不做「包含即剥」） |
| **幂等** | `normalize(normalize(x)) == normalize(x)`（AC-461） |

**变异测试**：M3（改成「包含即剥」）→ AC-460 红；M4（去掉幂等保护）→ AC-461 红。

✅ **已完成**（T276 · 本提交 · 纯函数层，未接入 `_MergedTree` —— 接入在 T277）

**实施口径（3 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **新纯函数 `normalize_name(name) -> str` + 常量 `TYPE_SUFFIXES`**（都放 `derive.py`，进 `__all__`） | spec B2「同文件，避免跨文件 import」；T277 直接拿它当 `_MergedTree` 的合并键（返回的即「核心名」，D3） |
| 2 | **后缀词表「长的在前」排**（`功能模块` / `功能界面` 先于 `功能` / `模块`），**循环剥离直到剥不动** | 幂等（AC-461）：「登录功能模块页面」一轮剥「页面」→「登录功能模块」，再一轮剥「功能模块」→「登录」；只剥一次 `normalize(normalize(x)) != normalize(x)`（M4 实测） |
| 3 | **第 2 层「前缀/超集」不另做「任意前缀即合并」**（其代表样例「文件分享」vs「文件分享功能」由第 1 层剥「功能」直接覆盖） | 「登录」vs「登录日志」会被任意前缀规则误合，与 spec §3.1「宁可漏合，不可错合」冲突；要放宽须先改 spec（见 §6.2 偏差 10） |

**T276 的 5 处核对点实跑结果**：

| 核对点 | 实跑结果 |
|---|---|
| **主路径** | ✅ 「登录功能模块」/「登录功能界面」/「登录」→ 核心名全等「登录」 |
| **对例（不误合）** | ✅ 「系统设置」→「系统设置」、「管理后台」→「管理后台」→ 核心名不同 → 不合并（AC-460） |
| **前缀/超集** | ✅ 「文件分享功能」→「文件分享」（与「文件分享」同一个核心名） |
| **只做整段剥离** | ✅ 「系统设置」原样（不以「系统」结尾）；「管理后台」原样（不以「管理」结尾） |
| **幂等** | ✅ 10 个样本（含「登录功能模块页面」「平台」「」）`normalize(normalize(x)) == normalize(x)`（AC-461）；「平台」「管理」这种纯后缀词不剥成空串 |

**变异测试 2/2 全部被捕获**（只改 `derive.py`，跑完还原；**不碰库**）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **M3** | 归一化改成「**包含即剥**后缀」 | **2 条红**（AC-460 对例被误剥成「设置」+「只做整段剥离」用例） |
| **M4** | 归一化**去掉幂等保护**（只剥一层、不循环） | **2 条红**（「登录功能模块页面」只到「登录功能模块」+ AC-461 幂等参数化用例） |

**新增用例**：`tests/baselines/test_derive.py` 追加 **18 条**（词表 1 / 主路径 1 / 对例 1 / 前缀超集 1 / 整段剥离 1 / 连剥 1 / 不为空 1 / 空白 1 / 幂等参数化 10）→ `test_derive.py` **30 → 48 passed**

**红线核对**：**2 个代码文件** + 3 个文档（tasks / spec / plan）**= 5 个** ≤ 5 ✅ · `app/models/`、`migrations/versions/`、`app/incremental/`、`web/` **零改动** · `derive.py` 的既有函数与 `_MergedTree` **零改动**（T277 才改合并键；`run_derive` 调模型循环未碰，R13）· 无 `delete(` · 契约锚点不变 · 前端 **零改动**（Playwright / e2e **不适用**）

---

### T277 · 后端：`_MergedTree` 合并键改归一化 + 推导命名口径定稿

**前置**：T276
**产出**：

| 文件 | 动作 |
|---|---|
| `app/baselines/derive.py` | 改：`:324` **模块键** + `:344` **功能键**改用归一化（**功能点层不动**） |
| `tests/baselines/test_derive.py` | 改：跨章同名 / 跨章功能归并用例 |

> ⚠️ **模板正文不在本 Task 落**——「按业务概念命名」那段正文由 **T274 的 `0042`** 统一承载。

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/baselines/test_derive.py --junitxml=var/pytest-t277.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **模块归并** | 三个表述 → **1 个候选**「登录」，其下功能 / 功能点**全部保留**（AC-459） |
| **功能归并** | 跨章两个「登录页」→ **1 个功能**，功能点全保留（AC-470） |
| **挂载不变** | 归并前后**功能点总数一致**、父功能关系一致（R17） |
| **写路径零改动** | `run_derive` 的调模型循环**未改**（R13 / Z13） |
| **口径正文已定稿** | 「按业务概念命名」的那段正文**已写好**，可交给 T274 落进 `0042` |

✅ **已完成**（T277 · 本提交 · 合并键改归一化 + 取核心名）

**实施口径（3 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **模块键 + 功能键改用 `normalize_name`**；新建 `CandidateNode` 的 `name` 直接写**核心名** | D3「归并后取核心名」：归一化结果**既是合并键、也是落库名**（不用先存原名再改名） |
| 2 | **功能点层不动**：点仍按原名精确去重，不归一化、不改名 | D5：功能点不参与改名（避免层级错乱）；「订单管理」保留原样 |
| 3 | **`run_derive` / `build_user_prompt` / `parse_modules` / `_fill_missing` 零改动**（只改 `_MergedTree.add` 的 3 处取值） | R13 / Z13「写路径零改动」；归一化只在合并那一刻发生，调模型循环逐字未动 |

**T277 的 5 处核对点实跑结果**：

| 核对点 | 实跑结果 |
|---|---|
| **模块归并** | ✅ 三章产出「登录功能模块」「登录功能界面」「登录」→ **1 个候选「登录」**（核心名），3 个功能 + 3 个功能点全保留，`source_chapter_id` 取第一次出现（AC-459） |
| **功能归并** | ✅ 跨章两个「登录页」→ **1 个功能**，两个功能点全保留（AC-470）；「账号密码登录功能」与「账号密码登录」→ 1 个功能「账号密码登录」 |
| **挂载不变** | ✅ 归并前 3 个功能点 → 归并后仍 3 个；每个点的父功能都还是「账号密码登录」（R17） |
| **写路径零改动** | ✅ `git diff` 的改动只落在 `normalize_name`（T276）与 `_MergedTree.add`（本 Task）；`run_derive` 的调模型循环**零改动**（R13 / Z13） |
| **口径正文已定稿** | ✅ 前置 T274 已把【命名口径】段落进 `0042`（`DERIVE_NAMING_SECTION`，含管理员 3 条归集规则）；本 Task 不再碰迁移 |

**变异测试 4/4 全部被捕获**（T277 局部编号 A~D，避开 plan §2.7 的 M8（前端）；只改 `derive.py`，跑完还原，**不碰库**）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **A** | 模块键退回精确同名 | **4 条红**（AC-459 三章不归并成 3 个候选 + AC-470 + 功能键变体 + R17） |
| **B** | 功能键退回精确同名 | **1 条红**（「账号密码登录功能」vs「账号密码登录」不合并） |
| **C** | 模块名取原名而不是核心名（键仍归一化） | **1 条红**（AC-459 的 `assert '登录功能模块' == '登录'`） |
| **D** | 功能点也做归一化 | **1 条红**（「订单管理」被剥成「订单」——D5「功能点层不动」） |

**新增用例**：`tests/baselines/test_derive.py` 追加 **5 条**（AC-459 三表述归并 / AC-470 跨章登录页 / 功能键变体 / R17 挂载不变 / 功能点不改名）→ `test_derive.py` **48 → 53 passed**；既有 `test_ac_123_same_module_across_chapters_is_merged` **零改动仍绿**（「用户登录」无后缀 → 行为不变）

**红线核对**：**2 个代码文件** + 3 个文档 = 5 个 ≤ 5 ✅ · `app/models/`、`migrations/versions/`（含 `0042`）、`app/incremental/`、`web/` **零改动** · 无 `delete(` · 契约锚点不变 · 前端 **零改动**（Playwright / e2e **不适用**）

---

### T278 · 后端：`_stats` 拆两类 + 目标名读侧补名

**前置**：无（**可与 T272 并行开发**）
**产出**：

| 文件 | 动作 |
|---|---|
| `app/incremental/matcher.py` | 改：`_stats`（`:495-510`）拆 `match_discarded` / `match_filtered`，**各带计数**；**护栏判定逻辑零改动** |
| `app/incremental/service.py` | 改：`_with_discarded_names`（`:1164-1196`）**顺带**补新链路目标名 |
| `tests/incremental/test_match_discarded_stats.py` | 改：两类分离断言（**互不串味**） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_discarded_stats.py --junitxml=var/pytest-t278.xml
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **两类分离** | `match_discarded` **只含实体丢弃**；`match_filtered` **只含候选剔除**（AC-477 / R16） |
| **各带计数** | 两个计数**各自正确**，总和 = 原来的 135 |
| **护栏零改动** | `git diff -U0` 的删除行**只有分组**，**无词表 / `evaluate_entity` 改动**（R3） |
| **码值零改动** | `MATCH_*` 枚举字面量未变（R4） |
| **旧链路不变** | `stats["discarded"]` **逐字不变**（R5） |
| **目标名可读** | 新链路的 `target_name` 被补上（查不到显示「—」） |

**变异测试**：M5（不拆两类）→ AC-477 红。

✅ **已完成**（T278 · 本提交 · `_stats` 拆两类 + 读侧补名）

**实施口径（3 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **按「丢弃码归属」拆两类**：新增常量 `CANDIDATE_FILTER_CODES = {MATCH_CANDIDATE_OPS_SIDE, MATCH_CANDIDATE_ENTRY}` 归 `match_filtered`；其余码（越界 / 自相矛盾 / 无理由 / 坏输出）归 `match_discarded` | 拆分的界线就是「正常过滤 vs 真失败」，按码判定不依赖产生位置（`filter_candidates` 与 `evaluate_entity` 的输出天然按这套码分区） |
| 2 | **三个新键与 `match_discarded*` 同构**：`match_filtered` / `match_filtered_count` / `match_filtered_truncated`，共用 `MAX_DISCARDED_DETAILS = 200` 上限 | spec §4.3 表定稿的键名；前端 T279 直接按这三个键取数 |
| 3 | **`MatchRunResult.discarded` 仍返回总列表（两类都在）**，留痕 `discarded_count` 口径不变 | 只改 `stats` 的键；`run.discarded` 是服务层留痕计数与既有单测的输入（`test_matcher_guards.py` 的 `result.discarded == []` 等零改动仍绿） |

**T278 的 6 处核对点实跑结果**：

| 核对点 | 实跑结果 |
|---|---|
| **两类分离** | ✅ 同一轮同时有候选剔除（运维侧）与实体丢弃（越界）→ `match_discarded` 只含越界那条、`match_filtered` 只含运维侧那条；两类码集合**不相交**（AC-477 / R18） |
| **各带计数** | ✅ `match_discarded_count == 1` / `match_filtered_count == 1`，两者之和 == `len(result.discarded)`（原合计 2） |
| **护栏零改动** | ✅ `git diff -U0 app/incremental/matcher.py` 的删除行**全部落在 `_stats` 分组**（`evaluate_entity` / `filter_candidates` / 三张词表零改动） |
| **码值零改动** | ✅ 7 个 `MATCH_*` 常量字面量一字未动，只新增 `CANDIDATE_FILTER_CODES` 集合常量 |
| **旧链路不变** | ✅ `stats["discarded"]` 未碰；`tests/incremental/test_conclusion_target_name.py`（AC-288）零改动仍绿 |
| **目标名可读** | ✅ 详情读侧 `match_discarded` / `match_filtered` 的 `target_name` 被补上（查不到留 `None`，前端显示「—」）；深拷贝不写回库（库里两表均无 `target_name` 键） |

**变异测试 4/4 全部被捕获**（T278 局部编号 M5a~M5d，即 M5「不拆两类」的正反方向 + 读侧补名；只改 `matcher.py` / `service.py`，跑完还原，**不碰库**）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **M5a** | `_stats` 不拆两类（`filtered = []`，候选剔除留在 `match_discarded`） | **4 条红**（AC-477 两类分离 / 明细同构 / 封顶用例 / 候选剔除落 `match_filtered`） |
| **M5b** | 反向串味（候选剔除同时进两个列表） | **3 条红**（AC-477 + 候选剔除用例 + 封顶用例） |
| **M5c** | `_with_discarded_names` 只补旧链路 `discarded` | **1 条红**（`test_ac_466_new_chain_lists_get_target_name`） |
| **M5d** | `match_filtered_truncated` 用错列表长度（拿 entity_discarded 判） | **1 条红**（封顶用例） |

**用例变动**：`tests/incremental/test_match_discarded_stats.py` **4 → 8 条**（改 2 条：候选剔除改断言 `match_filtered` / 封顶改断言 `match_filtered_truncated`；新增 4 条：AC-477 两类分离 / 明细同构 / AC-466 新链路补名 / 补名不写回库）；`tests/incremental` 全量 **1425 passed / 0 failed**（基线 1421 + 4，零回归）

**红线核对**：**3 个代码文件** + 2 个文档（tasks / spec）= 5 个 ≤ 5 ✅ · `app/models/`、`migrations/versions/`、`web/` **零改动** · 无 `delete(` · 契约锚点不变（20 / 32） · 前端 **零改动**（Playwright / e2e **不适用**）

---

### T279 · 前端：丢弃面板两类分离 + 可读性 + 分页

**前置**：T278
**产出**：

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchDiscardedPanel.tsx` | 改：默认只显示**实体丢弃** + 候选剔除**折叠汇总** + 机器码**中文化** + 原因列**省略 + Tooltip** + **分页** + 计数与行数一致 |
| `web/src/api/index.ts` | 改（**若需**）：`stats` 新键的类型 |
| `tests/e2e/test_match_discard_split_ui.py` | 新建：e2e |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| **前台路径** | `登录 admin → 我的项目 → 进项目 → 增量分析 Tab → 精准比对 → 未命中与丢弃 Tab` |
| **截图落哪** | `.screenshots/T279/`，文件名含 AC 编号 |
| **要看的具体几处** | ① **提示条**显示「本轮丢弃 13 条」（**不是 135**）② 候选剔除**折叠条**显示「本轮过滤候选 122 次」③ **默认行数 = 实体丢弃数** ④ 丢弃码显示**中文**、**悬浮可见原码** ⑤ 「判定结果」列显示**实体名**（不是裸 id） ⑥ 「原因」列**单行**、**表格宽度不被撑开** ⑦ **分页器**存在、每页 20 条 |

**实跑核对点**

| 项 | 判据 |
|---|---|
| **两类分离** | 默认只列真失败（AC-478） |
| **中文码** | 丢弃码中文 + 悬浮原码（AC-465） |
| **目标名** | 显示实体名或「—」（AC-466） |
| **分页** | 25 条 → **2 页**（AC-467） |
| **原因列** | 单行省略 + 悬浮全文 + **列宽 ≤ 阈值**（AC-468） |
| **计数一致** | 截断时提示条写「N 条（仅展示前 200 条）」，**表格行数 = 200**（AC-476） |
| **既有 testid** | `match-discarded-panel` / `match-discarded-summary` / `match-discarded-table` **全部保留**（R11） |

✅ **已完成**（T279 · 本提交 · 面板改版：两类分离 + 中文码 + 目标名 + 分页 + 原因列）

**实施口径（4 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **两类分离用 antd `Collapse` 折叠条**（`match-discarded-filtered-summary` 挂在折叠头） | 候选剔除默认不渲染（`Collapse` 未展开不挂 DOM），主表默认只列实体丢弃；展开后可看候选剔除明细（复用同一套列定义，testid 前缀 `match-filtered-` 不撞车） |
| 2 | **丢弃码中文映射表 `CODE_LABELS`（7 个码）；未知码原样显示** | AC-465 中文 + 悬浮原码；未知码原样显示不吞信息；Tooltip `title` 放原码，`match-discarded-code-{i}` 留在中文 Tag 上 |
| 3 | **「判定结果」列 = `类型「实体名」`**（`target_name` 由 T278 读侧补；查不到显示「—」） | AC-466；不再显示裸 `function #id` |
| 4 | **`tableLayout="fixed"` + 原因列固定 320px**（目标名列不设 width 吸收剩余宽度）；分页每页 20 条 | AC-468 表格不被撑开、列宽稳定；AC-467 每页 20 条 |

**T279 的 7 处核对点实跑结果**（截图 `.screenshots/T279/`，9 张逐张看过）：

| 核对点 | 实跑结果 |
|---|---|
| **两类分离** | ✅ 13 实体 + 122 候选剔除 → 提示条「本轮丢弃 13 条」；主表 13 行；候选剔除不出现在主表（AC-478） |
| **中文码** | ✅ `目标不在候选清单` / `未给出理由` / `判定自相矛盾`；悬浮 Tooltip 可见原码 `MATCH_TARGET_OUT_OF_CANDIDATES` / `MATCH_NO_REASON`（AC-465） |
| **目标名** | ✅ 判定结果列显示 `功能「账号密码登录」`；查不到目标 → `—`（AC-466） |
| **分页** | ✅ 25 条 → 每页 20 条、2 页（第 1 页 20 行 / 第 2 页 5 行，共 25 条）（AC-467） |
| **原因列** | ✅ 超长原因单行省略（实测 `scrollWidth > clientWidth` 且单行）；悬浮 Tooltip 见全文；原因列宽 ≤ 360px、表格横向溢出 ≤ 1px（AC-468） |
| **计数一致** | ✅ 截断（count 268 / items 200 / truncated=true）→ 提示条「本轮丢弃 268 条（仅展示前 200 条）」，分页「共 200 条」、第 10 页存在（10 页 × 20 = 200 行）（AC-476） |
| **既有 testid** | ✅ `match-discarded-panel` / `match-discarded-summary` / `match-discarded-table` 全部保留（R11）；新增 `match-discarded-filtered-summary` |

**变异测试 5/5 全部被捕获**（T279 局部编号 MA~ME，只改 `MatchDiscardedPanel.tsx`，跑完还原，不碰库）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **MA** | 主表混入候选剔除（`items = [...match_discarded, ...match_filtered]`） | **1 条红**（AC-478 主表行数 13 → 20） |
| **MB** | 丢弃码退回原码（`codeLabel` 直接返回 code） | **2 条红**（AC-465 新用例 + T241 旧用例） |
| **MC** | 主表去掉分页（`pagination={false}`） | **1 条红**（AC-467：25 行 ≠ 20） |
| **MD** | 原因列去掉单行省略样式 | **1 条红**（AC-468：`scrollWidth > clientWidth` 断言） |
| **ME** | 判定结果退回裸 id | **1 条红**（AC-466：`功能「账号密码登录」`） |

**用例变动**：新建 `tests/e2e/test_match_discard_split_ui.py` **5 条**；既有 `test_match_analysis_ui.py::test_match_analysis_t241_discarded_panel_ui` **按用户同意（2026-12-23）改 2 处断言**（裸码 → 中文码 + 悬浮原码），其余 0 改动。

**红线核对**：**3 个代码文件**（面板 + 新 e2e + 旧 e2e 2 处断言）+ 2 个文档 = 5 个 ≤ 5 ✅ · 既有 testid 零改名（R11）· 未新增 npm 依赖（R15）· 顶层 Tab 仍 8 个（R16）· `web/src/api/index.ts` 未改（`stats` 新键沿用面板内局部窄化类型）· e2e 全量 **165 passed / 5 failed**（2 登记存量红 + 3 干净树复核非本期红，详见 §5）

---

### T280 · 前端：新增实体「所属模块」呈现（干净名 + 独立标记 + 行内预填）

**前置**：无（**可与 T279 并行开发**）
**产出**：

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchNewDraftPanel.tsx` | 改：option label **干净名** + 「新建」/「AI 推导」**独立 Tag** + **行内下拉预填** AI 建议名 |
| `web/src/pages/MatchDraftAdoptModal.tsx` | 改：option label **干净名** + 独立 Tag |
| `tests/e2e/test_match_module_present_ui.py` | 新建：e2e |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| **前台路径** | `登录 admin → 我的项目 → 进项目 → 增量分析 Tab → 精准比对 → 新增实体 Tab` |
| **截图落哪** | `.screenshots/T280/`，文件名含 AC 编号 |
| **要看的具体几处** | ① 行内下拉**显示值 = 「文件共享」**（**不带括号**）② 下拉展开时选项 label **无「（将新建）」** ③ 「新建」与「AI 推导」是**两个独立 Tag** ④ **功能点层**的行内下拉**仍可手动输入模块名**（N1：没有 AI 建议，但**能填**） ⑤ 采纳弹窗里模块名**干净**、Tag 并列 |

**实跑核对点**

| 项 | 判据 |
|---|---|
| **干净名** | option label **不含「（将新建）」**（AC-462） |
| **独立标记** | 「新建」/「AI 推导」用**独立 `Tag`** 表达，**不拼进名字** |
| **行内预填** | 行内下拉**默认显示 AI 建议名**（AC-463） |
| **落库口径不变** | 行内只改 state；**落库仍只走弹窗**（15.6 期 D15 不动） |
| **功能点层可用** | 无 AI 建议时**仍能手动输入**（N1） |

✅ **已完成**（T280 · 本提交 · 干净名 + 独立 Tag + 行内预填）

**实施口径（5 处落地决定，2026-12-23 用户拍板）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **共享 `ModuleOptionLabel`**（定义在 `MatchDraftAdoptModal.tsx`，面板 import；面板本就 import 弹窗） | 两处呈现**同一套**：干净名 + 两个独立 `Tag`（`新建` 蓝 / `AI 推导` 紫），不各写一份防漂移；`data-testid` 由调用方传（行内 `match-draft-parent-tag-{id}` / 弹窗 `match-draft-adopt-module-tag-{id}`） |
| 2 | **option label 变 ReactNode → 搜索改按 `name` 过滤**（两处 Select 从 `optionFilterProp="label"` 改成 `optionFilterProp="name"`，option 里带纯文本 `name`） | `label` 是 ReactNode 时 antd 的 `label` 过滤会退化成字符串 `[object Object]` → 搜不到中文；按 `name` 过滤保持「输入模块名」可用 |
| 3 | **行内预填 = 显示值回退**（`currentParentValue`：手动选过的 `parents[row.id]` 优先，没有才回退 `parent_module_name`，与弹窗 `defaultModuleValue` 同序） | AC-463；**预填只是默认值**：不写 state、不锁输入，下拉仍可打开 / 改选 / 手输；行内只改 state、**落库仍只走弹窗**（15.6 D15 不动） |
| 4 | **灰字升级为独立 Tag**（方案 A，用户拍板）：删掉 `AI 推导：xxx` 灰字；「AI 推导」Tag 落在 option label 里（选中即显示值的一部分），**既有 testid `match-draft-module-ai-suggested` 挂到该 Tag 上**（不改名） | 贴合方案稿「从灰字升级为独立 Tag」；既有 testid 保留（R13）；同时删掉只为灰字服务的 `Form.useWatch` + `stillAiValue` 逻辑 |
| 5 | **核对点 ④ 口径收窄**（用户拍板）：`entity_type !== 'function'` 的 `disabled` **保持不动**；④ 按「**无 AI 建议的普通 function 行仍可手输**」核对 | feature_point 的父级是「功能」不是模块（后端 `_adopt_feature_point` 只认 `parent_id=功能 id`）；放开禁用会造出无落点的 state |

**T280 的核对点实跑结果**（截图 `.screenshots/T280/`，5 张逐张看过）：

| 核对点 | 实跑结果 |
|---|---|
| **干净名**（AC-462） | ✅ 行内 / 弹窗的 option label 均**不含「（将新建）」**；基线已有模块选项（登录模块）无后缀无 Tag |
| **独立标记**（AC-462） | ✅ AI 建议项：`新建` + `AI 推导` 是**两个独立 `Tag`**（`option.locator(".ant-tag")` 计数 = 2，文本集合 `{"新建","AI 推导"}`）；选中态同样带 |
| **行内预填**（AC-463） | ✅ 有 AI 建议名（文件共享）的 function 行：行内下拉**默认显示**「文件共享」+ 新建 / AI 推导 Tag（`parents` 未动） |
| **输入性（3a）** | ✅ 有 AI 建议的行：下拉可打开；改选「登录模块」→ 显示「登录模块」且 Tag 消失；手输「文件共享二期」→ 显示 + 新建 Tag（预填不锁输入） |
| **输入性（3b）** | ✅ 无 AI 建议的 function 行：默认显示占位「选择或输入模块名」、无 Tag；手输「账单管理」→ 显示 + 新建 Tag |
| **输入性（3c）** | ✅ feature_point 行：所属模块下拉**维持 `disabled`**（`ant-select-disabled`） |
| **落库口径不变** | ✅ 行内改选 / 手输之后草稿行仍 `pending`、`parent_module_name` 未变；采纳弹窗确认后才落库（弹窗测试采纳后新建「文件共享」模块） |

**变异测试 6/6 全部被捕获**（T280 局部编号 MA~MF，只改两个 tsx，跑完还原，不碰库）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **MA** | option label 把「（将新建）」拼回名字里 | **3 条红**（AC-463 + 行内 AC-462 + 弹窗 AC-462） |
| **MB** | 不渲染独立 Tag | **3 条红**（AC-463 + 行内 AC-462 + 弹窗 AC-462） |
| **MC** | 行内不预填（回退分支返回 undefined） | **1 条红**（AC-463：默认显示不含「文件共享」） |
| **MD** | 预填锁死输入（忽略 `parents`） | **1 条红**（AC-463：手输「账单管理」显示不出来） |
| **ME** | feature_point 的 `disabled` 放开 | **1 条红**（AC-463：`ant-select-disabled` 断言） |
| **MF** | 弹窗不挂 `aiTestId`（灰字/独立 Tag 的既有锚点消失） | **1 条红**（旧用例 `test_ac_458_adopt_modal_allows_editing_three_fields_ui`） |

**用例变动**：新建 `tests/e2e/test_match_module_present_ui.py` **3 条**（AC-463 行内预填 + 输入性 3a/3b/3c / 行内 AC-462 / 弹窗 AC-462 + 落库）；既有 `test_match_manual_adjust_ui.py::test_ac_458_adopt_modal_allows_editing_three_fields_ui` **按用户同意（2026-12-23）改 3 行断言**（灰字 `to_contain_text("账号模块")` → 断言 Tag 可见 +「账号模块」仍在 Select 内），另同步该文件 docstring 1 行；**不删用例**。

**红线核对**：**4 个代码 + 测试文件**（`MatchNewDraftPanel.tsx` / `MatchDraftAdoptModal.tsx` / 新 e2e / 旧 e2e）+ 三件套文档回填（tasks / spec，**不计入 R14**）= 4 ≤ 5 ✅ · 既有 testid 零改名（R13）· 未新增 npm 依赖（R15）· 顶层 Tab 仍 8 个（R16）· 后端零改动 · 契约锚点不变（20 / 32）

---

### T281 · 前端：工作区布局（隐藏 Sider + 返回按钮）

**前置**：无
**产出**：

| 文件 | 动作 |
|---|---|
| `web/src/layout/AppLayout.tsx` | 改：按路由派生隐藏 Sider（**零新增全局状态**） |
| `web/src/pages/ProjectDetailPage.tsx` | 改：标题区左侧放【返回我的项目】 |
| `tests/e2e/test_workspace_layout_ui.py` | 新建：e2e |

**验证命令**

```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py
```

**🖥 前台验证**

| 项 | 内容 |
|---|---|
| **前台路径** | `登录 admin → 我的项目 → 点项目行进入项目`（看 Sider 消失）→ 点【返回我的项目】（看 Sider 恢复） |
| **截图落哪** | `.screenshots/T281/`，文件名含 AC 编号 |
| **要看的具体几处** | ① 项目内**左侧导航栏不可见** ② 顶部左侧有【← 返回我的项目】 ③ 点它回到 `/projects` 且**导航栏恢复** ④ 项目内容区**宽度 +200px**（对比截图） ⑤ **顶层 Tab 仍是 8 个**（R14） |

**实跑核对点**

| 项 | 判据 |
|---|---|
| **隐藏** | `/projects/:id` 下 Sider **不可见**（AC-469） |
| **恢复** | 返回 `/projects` 后 Sider **可见**（AC-469） |
| **零新增状态** | **无新增 Context / Store**（D13）——`git diff` 只有 `AppLayout.tsx` 的条件渲染 |
| **Tab 数不变** | 顶层 tablist 计数 = **8**（R14） |
| **e2e 波及** | 6 处 `get_by_role("link")` 定位器**逐条实跑确认**（**不许推断**） |

✅ **已完成**（T281 · 本提交 · 项目内隐藏 Sider + 返回按钮）

**实施口径（3 处落地决定）**：

| # | 决定 | 为什么 |
|---|---|---|
| 1 | **`inProject = /^\/projects\/\d+(\/|$)/.test(location.pathname)`**（按路由派生、零新增全局状态） | D13；只匹配 `/projects/<数字>`——`/projects/available` 也以 `/projects/` 开头，**写宽会误伤**（e2e 有 `available` 页 Sider 仍在的对照断言钉住） |
| 2 | **Sider 加 `data-testid="app-sider"`**（antd `Sider` 把 rest props 透传到 `<aside>`）；项目内**不渲染**该节点（不是 `display:none`） | spec §6.1 新 testid；不渲染才能让「项目内 Sider 不可见」有硬断言（`count == 0`）且菜单链接不残留 DOM |
| 3 | **返回按钮放标题区 `Title` 左侧**（`Space align="center"`，`data-testid="app-back-to-projects"`，点击 `navigate('/projects')`） | D14「离内容最近」；`Typography.Title` 的 `marginBottom` 归 0、外层 `Space` 给 `marginBottom: 8` 保持原间距 |

**T281 的 5 处核对点实跑结果**（截图 `.screenshots/T281/`，4 张逐张看过）：

| 核对点 | 实跑结果 |
|---|---|
| **隐藏**（AC-469） | ✅ 进 `/projects/:id` → `app-sider` 计数 0、`link("我的项目")` 计数 0；项目内容可见（`project-overview`） |
| **恢复**（AC-469） | ✅ 点【← 返回我的项目】→ URL 回 `/projects`、`app-sider` 重新可见、菜单链接恢复 |
| **零新增状态**（D13） | ✅ 只改 `AppLayout.tsx` 的条件渲染（无 Context / Store / 新依赖） |
| **Tab 数不变**（R16） | ✅ 项目内顶层 `tablist` 的 tab 计数 = **8**（概览 / 文档 / 基线管理 / 增量分析 / 测试点 / 测试用例 / 自动化执行 / 成员） |
| **e2e 波及 + 宽度** | ✅ 逐条核查 11 个 `get_by_role("link")` 调用点：真正会破的 **2 处**（`test_applications_ui.py:55`、`test_smoke.py:65`，都在项目详情页内点 Sider 链接）→ **经用户同意改 2 处**（先点 `app-back-to-projects`，不删用例）；其余 9 处都在非项目页 → 不动 · 项目内容区宽度比列表页 **+200px**（断言 190~210 区间）· `/projects/available` 与 `/admin/settings` 的 Sider **仍在**（对照） |

**变异测试 4/4 全部被捕获**（T281 局部编号 MA~MD，只改两个 tsx，跑完还原，不碰库）：

| 变异 | 手法 | 抓到 |
|---|---|---|
| **MA** | 正则写宽成 `/^\/projects\//`（误伤 `/projects/available`） | **1 条红**（对照用例 `available_and_admin_pages_keep_sider`） |
| **MB** | 不隐藏 Sider（`inProject = false`） | **1 条红**（AC-469 主用例：`app-sider` 应为 0） |
| **MC** | 返回按钮不跳转（`onClick` 空操作） | **1 条红**（AC-469 主用例：URL 回不到 `/projects`） |
| **MD** | 隐藏条件写成 `/projects` 前缀（列表页也藏了） | **2 条红**（AC-469 主用例 + 对照用例） |

**用例变动**：新建 `tests/e2e/test_workspace_layout_ui.py` **2 条**（AC-469 主链路 / `available` + `admin` 对照）；既有 `test_applications_ui.py` 与 `test_smoke.py` **按用户同意（2026-12-23）各改 1 处**（项目内先点【返回我的项目】再走原链路，不删用例）。

**红线核对**：**5 个代码 + 测试文件**（`AppLayout.tsx` / `ProjectDetailPage.tsx` / 新 e2e / 旧 e2e ×2）+ 三件套文档回填（tasks / spec，**不计入 R14**）= 5 ≤ 5 ✅ · 既有 testid 零改名（R13）· 未新增 npm 依赖（R15）· 顶层 Tab 仍 8 个（R16）· 后端零改动 · 契约锚点不变（20 / 32）

---

### T282 · 收尾：真实模型验证 + 全量回归 + 契约核对 + 文档回填

✅ **已完成**（T282 · 本提交 · 收官：真实模型重跑 **analysis 13389**（AC-472 / AC-473 通过）+ 全量回归 + 迁移往返 / 新库 + 契约 + 三件套 + `PROGRESS.md` + 新建 `收官总结.md`）

**前置**：T273 ~ T281
**产出**：

| 文件 | 动作 |
|---|---|
| `specs/16-baseline-first-ux-and-derivation/spec.md` | 改：事实修正（AC 变更 / 既有断言更新登记） |
| `specs/16-baseline-first-ux-and-derivation/plan.md` | 改：事实修正（新变异 → §2.7 补行） |
| `specs/16-baseline-first-ux-and-derivation/tasks.md` | 改：§5 验证记录 + §6 实施偏差 |
| `PROGRESS.md` | 改：§2 / §3 / §4 回填（16 期收官） |
| `specs/16-baseline-first-ux-and-derivation/收官总结.md` | 新建：收官总结 |

**验证命令**

```powershell
# 真实模型验证（真实 MiniMax-M3，Matrix 文档 3.7 章）
# → AC-472 / AC-473：Tab ① 非空、matched_target_id 非空

# 全量后端（串行）
$env:DB_DSN='mysql+pymysql://aitest:aitestpass123@192.168.31.91:3306/aitest_copilot_clean?charset=utf8mb4'
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full-16.xml

# e2e 全量
.\.venv\Scripts\python.exe scripts\run_e2e.py

# 前端
cd web; npm run build; npm run lint; cd ..

# 契约 / 迁移
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# 迁移往返（0042 ↔ 0041，**必须跑** —— 降级必须还原到 V2 而不是 V1）
& .\.venv\Scripts\python.exe -m alembic downgrade 0041
& .\.venv\Scripts\python.exe -m alembic upgrade head
& .\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\python.exe scripts\check_migration.py --name ck_ptemplates_type_name

# 历史迁移零改动（R2）
git diff --name-only migrations/versions/0037_incremental_match_results.py migrations/versions/0040_match_prompt_extract_rules.py migrations/versions/0041_match_evidence_and_remedy.py
```

**实跑核对点**

| 项 | 判据 |
|---|---|
| **AC-472** | 真实模型判 `modify` / `depend` 时**给出目标 id** → 落库前**不再**因越界被丢弃 |
| **AC-473** | 真实链路重跑 → **Tab ①（变更 / 受影响）非空**，`changed` / `affected` 计数 > 0 |
| **全量后端** | **数量只增不减**；唯一红仍是登记在册的存量红（`test_ac_185_...`）→ **stash 复核**确认非本期引入 |
| **e2e 全量** | 新增用例全绿；存量红仍是那 **2 条**（`ac_31_lifecycle` / `ac_33_34_archived`） |
| **存量 / flaky 红清单（T282 必做 · 2026-12-23 用户提醒）** | 收官时**统一列一张清单**（写进 `收官总结.md`），把 16 期期间暴露的所有非本期引入红**逐条带上复核证据**，避免收官回归误判「新引入」：<br>**① 登记存量红**：`tests/e2e/test_smoke.py::test_ac_31_project_lifecycle_ui`（已归档文案）、`tests/e2e/test_projects_ui.py::test_ac_33_34_archived_project_ui`（已归档文案）、后端 `tests/automation/test_runner.py::test_ac_185_timeout_kills_the_child_process`（stash 复核过）<br>**② 非本期引入（e2e 全量暴露，已复核）**：`tests/e2e/test_automation_ui.py::test_ac_194_link_case_and_run_report_ui`（自动化执行未出「执行完成」——环境存量，T279 时 `git stash` 干净树复核仍红）· `tests/e2e/test_t116_closing_ui.py::test_ac_194_automation_full_flow`（T279 全量红、T280 全量通过 → 并发 flaky）· `tests/e2e/test_derive_progress_ui.py::test_ac_278_only_inner_container_scrolls`（T279 全量红、**单跑 1 passed**、T280 通过 → 并发 flaky）· `tests/e2e/test_t123_closing_ui.py::test_ac_214_process_baseline_full_flow`（T280 全量 `Locator.click` 超时、**单跑 1 passed** → 并发 flaky）<br>**③ 收官判定口径**：清单内红**不计**本期新引入；**清单外**若出现新红 → 按新引入处理、必须查因 |
| **前端** | `npm run build` 零报错；`npm run lint` **33 warnings / 0 errors**（**零新增**） |
| **契约** | **20 端点 / 32 字段组**（**零新增端点 → 锚点不变**） |
| **迁移 head** | **`0042`**（R3） |
| **迁移往返** | `downgrade 0042 → 0041` → `version_no == 2` 且正文 == **`0040` 的 V2 常量**（**不是 V1**）；再 `upgrade → head` 回到 V3（AC-480 / R4） |
| **新库一致** | 全新库 `upgrade head` → `version_no == 3` 且正文含两个新键（AC-482） |
| **历史迁移零改动** | `git diff --name-only` 对 `0037` / `0040` / `0041` **输出为空**（R2 / AC-481） |
| **红线全过** | R1 ~ R18 逐条核对 |

---

## 3. 任务依赖

```
T272 ──► T273 ──► T274 ──► T275 ──┐
                                    ├──► T282（收尾）
T276 ──► T277 ─────────────────────┤
                                    │
T278 ──► T279 ──────────────────────┤
                                    │
T280 ───────────────────────────────┤
                                    │
T281 ───────────────────────────────┘
```

**执行序列：T272 → T273 → T274 → T275 → T276 → T277 → T278 → T279 → T280 → T281 → T282**

> **可并行说明**：T276 与 T278 在**依赖上**不依赖 T272 ~ T275（可与它们并行开发），
> **但编号已按执行序列定死**（T276 / T278 在 T275 之后）→ **执行时仍只允许在轮到它的号时做**。
> T280 / T281 同理（不依赖前面任何 Task）。

---

## 4. 红线自检清单

> 完整红线见 §0.1（R1 ~ R18）。本表是**逐 Task 的执行自检**。

| # | 红线 | 怎么验 |
|---|---|---|
| **R1** | 零新列 / 零新表 | `git diff --stat app/models/` 为空；`0042` 里**无** `op.add_column` / `op.create_table` / `op.drop_column` |
| **R2** | 历史迁移零改动 | `git diff migrations/versions/0037_* 0040_* 0041_*` **必须为空**；只有 `0042_*.py` 是**新建** |
| **R3** | 迁移 head = `0042` | `alembic heads` = `0042 (head)`；`0042.down_revision == "0041"` |
| **R4** | `0042` 降级还原到 V2（不是 V1） | 往返验证：降级后 `version_no == 2` 且正文 == `0040` 的 V2 常量 |
| **R5** | 护栏词表与判定顺序逐字不变 | `git diff -U0 app/incremental/matcher.py` 的删除行**只有 `_stats` 分组**；断言三张词表字面量未变 |
| **R6** | 丢弃码后端值逐字不变 | 断言 `matcher.py` 的 `MATCH_*` 枚举字面量未变 |
| **R7** | 旧链路 `stats["discarded"]` 逐字不变 | 既有 `test_...discarded...` 用例零改动通过 |
| **R8** | `[MATCH_SYSTEM]` 前缀一字不动 | 断言模板正文首行仍以 `[MATCH_SYSTEM]` 开头 |
| **R9** | 不物理删除任何行 | `git diff` 扫 `delete(` / `.delete()` |
| **R10** | 零新增端点 | `git diff app/**/router.py` 为空；契约锚点 20 / 32 不变 |
| **R11** | 不改 `app/common/errors.py` | `git diff app/common/errors.py` 为空 |
| **R12** | 不改 `app/baselines/new_drafts.py` 写路径 | `git diff app/baselines/new_drafts.py` 为空 |
| **R13** | 不改 `app/baselines/derive.py` 写路径 | 只改 `_MergedTree` 的**合并键** + 新增纯函数；**不碰 `run_derive` 的调模型循环** |
| **R14** | 既有 testid 不改名 | `git diff -U0 web/src/pages/Match*.tsx \| Select-String "data-testid"` 只应出现新增行 |
| **R15** | 单任务改动文件数 ≤ 5 | 逐提交 `git diff --stat` |
| **R16** | 不新增 npm 依赖 | `git diff web/package.json` 为空 |
| **R17** | 顶层 Tab 仍是 8 个 | e2e 断言 `get_by_role("tablist").first.get_by_role("tab")` = 8 |
| **R18** | 两类丢弃严格分离 | 单测断言：两类列表互不串味、两个计数各自正确 |

---

## 5. 验证记录

> **按 T 号升序**，每个 Task 独占一行。**禁止**把后续 Task 的结果追加进前面 Task 的行。
> **前台部分必须写清「截图落哪、看了哪几处、看到了什么」**——只写「e2e 通过」不算。

| Task | 命令 | 实跑数字 / 结果 | 前台核对（截图落哪 · 看了哪几处 · 看到了什么） |
|---|---|---|---|
| T272 | `pytest tests/incremental/test_match_context.py --junitxml=var/pytest-t272.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t272.xml`<br>后端全量（干净库串行） | 新用例 **22 passed**（AC-479 ×13 / AC-475 ×6 / AC-474 ×3）<br>增量全量 **1412 passed / 0 failed**（基线 1390 + 新增 22，零回归）<br>后端全量 **2907 passed / 1 failed / 0 errors / 0 skipped**（13m29s，干净库 `aitest_copilot_clean`，**串行**）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**非本期引入**：本期对 `app/automation/` 与 `tests/automation/` **零改动**，`git diff` 可证；junit 对比：**2886 → 2908 = +22 条新绿**，与本 Task 的 22 条新用例**逐条对上**）<br>**变异测试 2/2 全部被捕获**：① M1 不按句号切、整串截 20 字 → **12 条红** ② M2 三处判据不通过都猜一个 → **7 条红** | **无前台改动**（纯后端纯函数，**未接入 `extract_entities`**——接入在 T273）。核对结论：① 「登录失败。同一账号连续失败5次锁定15分钟…」→「**登录失败**」（4 字，**不是**首句截断）② 「/login \| POST \| 修改 \| …」→「**/login**」、 「/qrlogin/status \| GET \| 新增 \| …」→「**/qrlogin/status**」③ 「变更前。…」「变更后。…」→ **`None`**（业务词表不命中）④ 「强制HTTPS需要在部署侧配置证书与跳转规则…」→ **`None`** ⑤ 14 条真实名抽两次 → **结果全同**，短名再抽一次还是它自己 ⑥ **纯函数不改入参**——14 条短名**全是原文子串**，整段正文仍在（信息不丢，AC-474）<br>⑦ **口径说明**：**短名抽取幂等已验**（见上 ⑤）；**「归一化纯函数 + 对例（『系统设置』vs『管理后台』）」归 T276**（`app/baselines/derive.py` 的 S1 归并），**本 Task 不适用**——T272 交付的是**短名抽取**纯函数，不是归一化纯函数 |
| T273 | `pytest tests/incremental/test_match_context.py --junitxml=var/pytest-t273.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t273.xml`<br>后端全量（干净库串行） | 本文件 **27 passed**（T272 的 22 + 新增 5）<br>增量全量 **1417 passed / 0 failed**（T272 的 1412 + 5，零回归）<br>后端全量 **2912 passed / 1 failed / 0 errors / 0 skipped**（15m23s，干净库 `aitest_copilot_clean`，**串行**）——唯一 1 条红 = 登记在册的存量红 `ac_185`（非本期引入）；junit 对比 T272 的 2908 → **2913 = +5**，与新增 5 条逐条对上<br>**变异测试 2/2 全部被捕获**：① A 关闭接入（`if False`）→ **4 条红** ② B 抽不出时截前 20 字猜 → **1 条红** | **无前台改动**（纯后端接入层）。核对结论：① 超长整段正文（14 条真实实体名）→ 收敛为短名（「登录失败」4 字 /「/login」/「/qrlogin/status」等），字符数 ≤ 20 ② `excerpt` / `context` 仍含整段正文（「同一账号连续失败5次锁定15分钟」）③ 4 条长反例保留原名 + `name_converged=False` ④ ≤ 20 字的短名（「账号密码登录。」）**原样保留**（既有口径零漂移）⑤ DB 级：落库行 `entity_name == "登录失败"` 且 `context_text` 的 `raw_context` 含整段正文 ⑥ 口径正文已定稿（见 T273 节内代码块，交 T274 逐字取用） |
| T274 | `pytest tests/migrations/test_0042_match_template_v3.py`<br>`pytest tests/incremental/test_match_prompt_alignment.py`<br>`pytest tests/incremental`<br>`pytest tests/baselines tests/migrations`<br>后端全量（干净库串行）<br>`alembic upgrade head` + `downgrade 0041` + `upgrade head`<br>`alembic heads` + `check_migrations.py` + `check_migration.py`<br>新库验证（AC-482） | 新文件 **28 passed**（AC-471 ×6 / AC-480 ×4 / AC-481 ×1 / 幂等 ×2 / 护栏 ×6 / 推导模板 ×9；**口径变更后**：删除跳过用例，新增「管理员规则并入 / 覆盖 v4」用例）<br>对齐文件 **19 passed**（含**真跑**的 `downgrade 0041` → `upgrade head` 往返）<br>增量全量 **1418 passed / 0 failed**（基线 1417 + 1，零回归）<br>`tests/baselines` + `tests/migrations` **263 passed / 0 failed**<br>后端全量 **2938 passed / 1 failed / 0 errors / 0 skipped**（14m51s，干净库 `aitest_copilot_clean`，**串行**）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**非本期引入**：本期对 `app/automation/` 与 `tests/automation/` **零改动**，`git diff` 可证）；junit 对比 T273 的 2913 → **2939 = +26**，与新增 25 + 1 条逐条对上<br>**迁移往返**：`downgrade 0042 → 0041` 后 `version_no == 2` 且正文 **== `0040` 的 V2 常量**（≠ V1）→ `upgrade head` 回到 V3 且**正文逐字一致**；更深一层 `0042 → 0041 → 0040 → 0039` 全链降级 + 逐级升回**也走通**<br>**head** = `0042 (head)`；`check_migrations.py` **0 ERROR**（17 WARN 全是历史文件，无一条来自 `0042`）；`check_migration.py --name ck_ptemplates_type_name` **零漂移**<br>**新库验证（AC-482）**：全新空库 `upgrade head` → `version_no == 3` 且正文含两个新键（**证明迁移自己保证新库与老库一致，不手工同步五库**）<br>**变异测试 6/6 全部被捕获**：① M1 模板去掉 `matched_target_id` → **3 条红** ② M2 降级还原到 V1 → **5 条红** ③ M3 upgrade 不带幂等保护 → **2 条红** ④ M4 改 `0040` 让降级链断 → **4 条红** ⑤ M5 推导模板 V3 丢掉【模块归属规则】段 → **5 条红** ⑥ M6 推导模板升版退回「人工改动报错」 → **1 条红**（每个跑完**还原文件 + 重跑 `upgrade head` 还原库**；口径变更后 M1~M4 重跑复核，条数不变） | **无前台改动**（纯迁移 Task，**零前端改动** → Playwright / e2e **不适用**）。核对结论：① 四个库的匹配模板正文全部 == `0042` 的 V3 常量、`version_no` 全为 3、正文含 `matched_target_id` / `matched_target_type` ② 推导模板正文含【命名口径】段 + 【模块归属规则】段（**2026-12-23 口径变更后**：管理员 `version_no=4` 被 V3 覆盖，3 条归集规则**已并入** V3；四库推导模板均 `version_no=3` 且正文 == V3）③ 前缀 `[MATCH_SYSTEM]` / `[DERIVE_SYSTEM]` 逐字未动 ④ 填法说明含「必须从候选清单里选 id」与「给不出就判 null」⑤ `git diff` 对 `0037`/`0040`/`0041` **输出为空** ⑥ `0042` 里**无** `op.add_column` / `op.create_table` / `op.drop_column` ⑦ `git diff` 扫 `delete(` / `.delete()` **输出为空** ⑧ `app/**/router.py` **零改动**，契约脚本 `EXPECTED_ENDPOINTS = 20` / `EXPECTED_PAIRS = 32` **锚点未变** ⑨ `web/` **零改动**（`npm run build` / `npm run lint` / e2e **不适用**——本期零前端改动） |
| T275 | `pytest tests/incremental/test_match_prompt.py tests/incremental/test_match_prompt_alignment.py --junitxml=var/pytest-t275.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t275.xml`<br>后端全量（干净库串行）<br>`check_frontend_contract.py` | 定向 **75 passed / 0 failed**（`test_match_prompt.py` **56 passed**（基线 53 + 新增 3 条）/ `test_match_prompt_alignment.py` **19 passed**（零改动仍绿））<br>增量全量 **1421 passed / 0 failed**（基线 1418 + 3，零回归）<br>后端全量 **2944 passed / 1 failed / 0 errors / 0 skipped**（13m57s，165 deselected = e2e，干净库 `aitest_copilot_clean`，**串行**）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**非本期引入**：本期对 `app/automation/` 与 `tests/automation/` **零改动**，`git diff` 可证）；junit 对比 T274 的 2939 → **2945 = +6**（= T274 口径变更 +3（25 → 28）+ T275 +3，逐条对上）<br>**变异测试 M7 两方向全部被捕获**：① M7a 只改 `OUTPUT_REQUIREMENT`（去掉 `matched_target_id`）→ **3 条红** ② M7b 只改模板 V3（去掉 `matched_target_type`）→ **1 条红**（同构钉子）<br>`check_frontend_contract.py`：**前后端字段与路径全部一致**（`EXPECTED_ENDPOINTS = 20` / `EXPECTED_PAIRS = 32` 不变） | **无前台改动**（纯后端 `OUTPUT_REQUIREMENT` 常量 + 单测 → Playwright / e2e **不适用**）。核对结论：① 两处同构——模板 V3 键集合 = **7 键**、`OUTPUT_REQUIREMENT` = **8 键**（多出 `target_module_name` = 登记在册的 T246 单边既有差异）、`output_keys - template_keys == {"target_module_name"}` ② 填法说明与模板同句（「必须从候选清单里选 id」「给不出就判 null」）③ `## 输出要求` 仍在末尾、候选排序稳定（`test_user_prompt_is_stable_across_calls` 仍绿）④ 零模型调用增量（`test_run_match_default_mock_is_new` `len(provider.calls)==1` · `test_run_match_caps_entities_at_100` `calls==MAX_ENTITIES` 仍绿） |
| T276 | `pytest tests/baselines/test_derive.py --junitxml=var/pytest-t276.xml`<br>`pytest tests/baselines --junitxml=var/pytest-baselines-t276.xml`<br>后端全量（干净库串行）<br>`check_frontend_contract.py` | 本文件 **48 passed**（基线 30 + 新增 18：词表 1 / 主路径 1 / 对例 1 / 前缀超集 1 / 整段剥离 1 / 连剥 1 / 不为空 1 / 空白 1 / 幂等参数化 10）<br>`tests/baselines` 全量 **256 passed / 0 failed**（零回归）<br>后端全量 **2962 passed / 1 failed / 0 errors / 0 skipped**（15m07s，165 deselected = e2e，干净库 `aitest_copilot_clean`，**串行**）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**非本期引入**：本期对 `app/automation/` 与 `tests/automation/` **零改动**，`git diff` 可证）；junit 对比 T275 的 2945 → **2963 = +18**，与新增 18 条逐条对上<br>**变异测试 2/2 全部被捕获**：① M3 改成「包含即剥」→ **2 条红**（AC-460 对例 + 整段剥离） ② M4 去掉幂等保护（只剥一层）→ **2 条红**（连剥用例 + AC-461 幂等参数化）<br>`check_frontend_contract.py`：**前后端字段与路径全部一致**（`EXPECTED_ENDPOINTS = 20` / `EXPECTED_PAIRS = 32` 不变） | **无前台改动**（纯后端纯函数 + 单测 → Playwright / e2e **不适用**）。核对结论：① 主路径「登录功能模块 / 登录功能界面 / 登录」→ 全为「登录」 ② 对例「系统设置」vs「管理后台」→ 核心名不同（各自原样）→ 不合并 ③ 「文件分享功能」→「文件分享」 ④ 「系统设置」「管理后台」原样不动（只做整段剥离） ⑤ 10 个样本幂等（含「登录功能模块页面」两层剥） |
| T277 | `pytest tests/baselines/test_derive.py --junitxml=var/pytest-t277.xml`<br>`pytest tests/baselines --junitxml=var/pytest-baselines-t277.xml`<br>后端全量（干净库串行）<br>`check_frontend_contract.py` | 本文件 **53 passed**（基线 48 + 新增 5：AC-459 三表述归并 / AC-470 跨章登录页 / 功能键变体 / R17 挂载不变 / 功能点不改名）<br>`tests/baselines` 全量 **261 passed / 0 failed**（零回归）<br>后端全量 **2967 passed / 1 failed / 0 errors / 0 skipped**（11m31s，165 deselected = e2e，干净库 `aitest_copilot_clean`，**串行**）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**非本期引入**：本期对 `app/automation/` 与 `tests/automation/` **零改动**，`git diff` 可证）；junit 对比 T276 的 2963 → **2968 = +5**，与新增 5 条逐条对上<br>**变异测试 4/4 全部被捕获**：① A 模块键退回精确同名 → **4 条红** ② B 功能键退回精确同名 → **1 条红** ③ C 模块名取原名而非核心名 → **1 条红** ④ D 功能点也做归一化 → **1 条红**<br>`check_frontend_contract.py`：**前后端字段与路径全部一致**（`EXPECTED_ENDPOINTS = 20` / `EXPECTED_PAIRS = 32` 不变） | **无前台改动**（纯后端合并键 + 单测 → Playwright / e2e **不适用**）。核对结论：① 三章「登录功能模块」「登录功能界面」「登录」→ **1 个候选「登录」**（核心名），3 功能 + 3 功能点全保留，`source_chapter_id` 取首次出现 ② 跨章两个「登录页」→ **1 个功能**，2 个功能点全保留 ③ 「账号密码登录功能」vs「账号密码登录」→ 1 个功能「账号密码登录」 ④ 归并前后功能点总数 3 个一致、父功能均「账号密码登录」（R17） ⑤ 功能点「订单管理」**保留原样**（不剥「管理」） |
| T278 | `pytest tests/incremental/test_match_discarded_stats.py --junitxml=var/pytest-t278.xml`<br>`pytest tests/incremental --junitxml=var/pytest-inc-t278.xml`<br>后端全量（干净库串行）<br>`check_frontend_contract.py` | 本文件 **8 passed**（基线 4 + 新增 4：AC-477 两类分离 / 明细同构 / AC-466 新链路补名 / 补名不写回库；另改 2 条：候选剔除改断言 `match_filtered` / 封顶改断言 `match_filtered_truncated`）<br>增量全量 **1425 passed / 0 failed**（基线 1421 + 4，零回归）<br>后端全量 **2971 passed / 1 failed / 0 errors / 0 skipped**（15m11s，165 deselected = e2e，干净库 `aitest_copilot_clean`，**串行**）——**唯一 1 条红是登记在册的存量红** `test_ac_185_timeout_kills_the_child_process`（**非本期引入**：本期对 `app/automation/` 与 `tests/automation/` **零改动**，`git diff` 可证）；junit 对比 T277 的 2968 → **2972 = +4**，与新增 4 条逐条对上<br>**变异测试 4/4 全部被捕获**：① M5a `_stats` 不拆两类 → **4 条红** ② M5b 反向串味（候选剔除同时进两类）→ **3 条红** ③ M5c 只补旧链路不补新链路目标名 → **1 条红** ④ M5d `match_filtered_truncated` 用错列表长度 → **1 条红**<br>`check_frontend_contract.py`：**前后端字段与路径全部一致**（`EXPECTED_ENDPOINTS = 20` / `EXPECTED_PAIRS = 32` 不变） | **无前台改动**（纯后端 `_stats` 拆分 + 读侧补名 → Playwright / e2e **不适用**）。核对结论：① 同轮「候选剔除 + 实体丢弃」→ `match_discarded` 只含越界那条、`match_filtered` 只含运维侧那条，码集合不相交 ② 两计数各为 1、之和 == 原合计 2 ③ 详情读侧 `match_discarded` / `match_filtered` 的 `target_name` 被补上（查不到留 `None`） ④ 补名是读时注入，库里两表均无 `target_name` 键 ⑤ `stats["discarded"]`（旧链路）与 `result.discarded`（总列表）零改动 |
| T279 | `cd web; npm run build; npm run lint; cd ..`<br>`.\.venv\Scripts\python.exe scripts\run_e2e.py`（全量）<br>`run_e2e.py -k "t279 or t241_discarded"`（定向） | `npm run build` ✓（仅既有 chunk-size 提示）；`npm run lint` **33 warnings / 0 errors**（与基线一致，零新增；`MatchDiscardedPanel.tsx` 单文件 **0 warnings**）<br>定向 **6 passed**（新增 5 条 + 旧 T241 用例 1 条）<br>e2e 全量 **165 passed / 5 failed**（170 条 = 基线 165 + 新增 5；13m05s）——① 2 条**登记存量红**：`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui` ② 3 条**非本期引入（`git stash` 干净树复核）**：`test_ac_194_link_case_and_run_report_ui` / `test_ac_194_automation_full_flow`（**干净树仍红**——自动化执行未出「执行完成」提示，环境存量）· `test_ac_278_only_inner_container_scrolls`（全量并发下 flaky，**单跑 1 passed**） ③ T279 新增 5 条**全部绿**<br>**变异测试 5/5 全部被捕获**：① MA 主表混入候选剔除 → **1 条红** ② MB 丢弃码退回原码 → **2 条红**（新用例 + T241 旧用例） ③ MC 主表去掉分页 → **1 条红** ④ MD 原因列去掉省略样式 → **1 条红** ⑤ ME 判定结果退回裸 id → **1 条红** | 截图落 `.screenshots/T279/`（**9 张**，文件名含 AC 编号，逐张看过）：`ac-478-default-entity-only` / `ac-478-filtered-expanded` / `ac-467-page1` / `ac-467-page2` / `ac-465-code-tooltip` / `ac-466-target-name` / `ac-468-reason-tooltip` / `ac-468-reason-ellipsis` / `ac-476-truncated`。**看了哪几处 · 看到了什么**：① 提示条「本轮丢弃 13 条」（**不是 135**）② 折叠条「本轮过滤候选 122 次」（展开后见 `运维侧候选（同名不同域）` 明细）③ 默认表格 13 行 = 实体丢弃数 ④ 丢弃码中文（`目标不在候选清单` / `未给出理由` / `判定自相矛盾`），悬浮 tooltip 显示原码 `MATCH_TARGET_OUT_OF_CANDIDATES` / `MATCH_NO_REASON` ⑤ 「判定结果」列 `功能「账号密码登录」`，查不到目标显示 `—` ⑥ 原因列单行省略不撑表，悬浮 tooltip 见全文 ⑦ 分页器存在：共 25 条、2 页（第 1 页 20 行 / 第 2 页 5 行） ⑧ 截断态提示条「本轮丢弃 268 条（仅展示前 200 条）」+ 分页「共 200 条」10 页 ⑨ 无折行 / 错位 / 空白 |
| T280 | `cd web; npm run build; npm run lint; cd ..`<br>`.\.venv\Scripts\python.exe scripts\run_e2e.py`（全量）<br>`run_e2e.py -k "t280 or test_ac_458"`（定向） | `npm run build` ✓（仅既有 chunk-size 提示）；`npm run lint` **33 warnings / 0 errors**（与基线一致，零新增；两个改动 tsx 单文件 **0 warnings**）<br>定向 **9 passed**（新增 3 条 + 旧 `test_ac_458_*` 6 条全绿）<br>e2e 全量 **169 passed / 4 failed**（173 条 = 基线 170 + 新增 3；13m53s）——① 2 条**登记存量红**：`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui` ② 2 条**非本期引入**：`test_ac_194_link_case_and_run_report_ui`（环境存量，T279 时已 `git stash` 干净树复核仍红）· `test_ac_214_process_baseline_full_flow`（全量并发下 `Locator.click` 超时 flaky，**单跑 1 passed**） ③ 上轮 T279 全量红的 `test_ac_194_automation_full_flow` / `test_ac_278_only_inner_container_scrolls` 本轮**通过**（互相印证是并发 flaky） ④ T280 新增 3 条**全部绿**<br>**变异测试 6/6 全部被捕获**：① MA option label 拼回「（将新建）」→ **3 条红** ② MB 不渲染独立 Tag → **3 条红** ③ MC 行内不预填 → **1 条红** ④ MD 预填锁死输入（忽略 parents）→ **1 条红** ⑤ ME feature_point 的 disabled 放开 → **1 条红** ⑥ MF 弹窗不挂 `aiTestId` → **1 条红**（旧用例 T268.3.2） | 截图落 `.screenshots/T280/`（**5 张**，文件名含 AC 编号，逐张看过）：`ac-463-inline-prefill` / `ac-463-inline-after-edit` / `ac-462-inline-dropdown` / `ac-462-modal` / `ac-462-modal-dropdown`。**看了哪几处 · 看到了什么**：① 行内 AI 建议行：显示值 **文件共享**（不带括号）+ 两个独立 Tag「新建」「AI 推导」 ② 行内下拉展开：选项 `文件共享 [新建][AI 推导]`、`登录模块`（干净名、无 Tag） ③ 无 AI 建议 function 行：占位「选择或输入模块名」、无 Tag；手输「账单管理」后显示 + 新建 Tag ④ feature_point 行：下拉仍灰置（disabled） ⑤ 采纳弹窗：模块名 **文件共享** 干净 + 两个独立 Tag；无「AI 推导：xxx」灰字（已升级为 Tag） ⑥ 弹窗下拉：AI 建议项干净 + 两 Tag；「登录模块」无 Tag ⑦ 无折行 / 错位 / 空白 |
| T281 | `cd web; npm run build; npm run lint; cd ..`<br>`.\.venv\Scripts\python.exe scripts\run_e2e.py`（全量）<br>`run_e2e.py -k "t281 or test_ac_41_to_44_applications_ui or test_ac_31_project_lifecycle_ui"`（定向） | `npm run build` ✓（仅既有 chunk-size 提示）；`npm run lint` **33 warnings / 0 errors**（与基线一致，零新增；两个改动 tsx 单文件各 1 warning 为既有 `set-state-in-effect`）<br>定向 **3 passed / 1 failed**（新增 2 条 + 旧 `test_ac_41_to_44_applications_ui` 绿；唯一红 = **登记存量红** `test_ac_31_project_lifecycle_ui`，失败点仍在原处 `tests/e2e/test_smoke.py:73`「已归档」，L65-67 适配处已通过）<br>e2e 全量 **170 passed / 5 failed**（175 条 = 基线 173 + 新增 2；13m29s）——① 2 条**登记存量红**：`test_ac_31_project_lifecycle_ui` / `test_ac_33_34_archived_project_ui` ② 3 条**非本期引入（存量 / flaky，已记入 T282 清单）**：`test_ac_194_link_case_and_run_report_ui`（环境存量）· `test_ac_278_only_inner_container_scrolls`（并发 flaky，单跑 1 passed）· `test_ac_194_automation_full_flow`（并发 flaky，T279 红 / T280 绿 / 本轮红） ③ T281 新增 2 条**全部绿** ④ 首次全量暴露新用例 test bug（`admin_page` 建项目前已加载列表、行陈旧）→ 补 `page.reload()` 后 `-k t281` 2 passed，重跑全量通过<br>**变异测试 4/4 全部被捕获**：① MA 正则写宽成 `/^\/projects\//` → **1 条红**（available 对照用例）② MB `inProject = false` → **1 条红**（`app-sider` 应 0）③ MC 返回按钮 `onClick={() => undefined}` → **1 条红**（URL 回不到 `/projects`）④ MD `location.pathname.startsWith('/projects')` → **2 条红**（每个跑完还原文件；还原后 `npm run build` ✓、`npm run lint` 33 warnings / 0 errors） | 截图落 `.screenshots/T281/`（**4 张**，文件名含 AC 编号，逐张看过）：`ac-469-list-with-sider` / `ac-469-project-no-sider` / `ac-469-back-restored` / `ac-469-available-keeps-sider`。**看了哪几处 · 看到了什么**：① 列表页 `/projects`：左侧导航栏在（含「我的项目」「可申请项目」「全局申请」等）② 项目详情页 `/projects/:id`：**左侧导航栏整块消失**、内容区左移占满（宽度差 +200px）、左上标题区出现【← 返回我的项目】+ 项目名、顶层 Tab 仍 **8 个** ③ 点返回后：URL 回 `/projects`、左侧导航栏恢复、标题「我的项目」可见 ④ `/projects/available` 页：左侧导航栏**仍在**（防正则写宽误伤）⑤ 无折行 / 错位 / 空白 |
| T282 | 真实模型重跑（`var/_t282_real_doc.py`，`ACCEPT_ANALYSIS_ID=13389` 核验）<br>`.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full-16.xml`（干净库串行）<br>`.\.venv\Scripts\python.exe scripts\run_e2e.py`（全量）<br>`cd web; npm run build; npm run lint; cd ..`<br>`check_frontend_contract.py`<br>`alembic heads` + `downgrade 0041` + `upgrade head` + `check_migrations.py` + `check_migration.py --name ck_ptemplates_type_name`<br>新库验证（AC-482 · `var/_t282_newdb.py`）<br>`git diff b10a040 HEAD --name-only -- migrations/versions/` | 真实模型（**MiniMax-M3**，`llm_run_logs` **7335** succeeded）：项目 32531 · 基线 18648 · roots 53479~53482 · **analysis 13389** · 14 实体 / 59 候选 → **14 行**（**changed 13 / affected 0 / new 1**、草稿 1）<br>**AC-472**：changed 13 行 `matched_target_id` **13/13 非空**且 **13/13 在候选清单内**（function 10 / feature_point 3）→ 目标 id 命中率 **100%**；越界丢弃 `MATCH_TARGET_OUT_OF_CANDIDATES` **0** 条（旧轮 13388 为 13 条、模型全没给 id）<br>**AC-473**：Tab ① 非空（**changed = 13 > 0**，changed + affected = 13 > 0；读接口 `match-results` **total = 13** = changed 13 / affected 0 / new 0，13 条均补出 `matched_target_name`）<br>丢弃码（S4 两类分离）：`match_filtered` **122**（OPS_SIDE 108 + ENTRY 14）· `match_discarded` **0** · 零串味（R18）<br>**命中率 4 比值**：① 目标 id 命中率 **100%**（13/13）② 类别分布 **13 / 0 / 1** ③ 丢弃码分布 **122 / 0** ④ 短名收敛 **10/14（71.4%）≤20 字**，4 条未收敛保留原名（`context_text` 14/14 含 `raw_context`，信息不丢）<br>后端全量 **tests=2972 / passed=2971 / failed=1 / errors=0 / skipped=0**（15m10s，175 deselected = e2e）——唯一红 = 登记存量红 `test_ac_185_timeout_kills_the_child_process`（与 15.6 收官 2886 比 **+86**；与 T278 全量 2972 逐条一致）<br>e2e 全量 **171 passed / 4 failed**（175 条 = 165 + 10；13m35s）——4 红全在存量/flaky 清单内（`ac_31` / `ac_33_34` 登记存量 + `ac_194_link_case_and_run_report_ui` 环境存量 + `ac_194_automation_full_flow` 并发 flaky）；**清单外新红 0**；本期新增 10 条全绿<br>`npm run build` ✓；`npm run lint` **33 warnings / 0 errors**（零新增）<br>契约 **20 端点 / 32 组字段**一致<br>迁移往返：e2e 库 `downgrade 0041` → 匹配 `version_no=2` 且正文 == `0040` 的 V2 常量（≠ V1）、推导 `version_no=2` → `upgrade head` → 两模板正文 == V3 常量；`alembic heads` = `0042 (head)`；`check_migrations.py` **0 ERROR / 17 WARN（全为历史文件）**；`check_migration.py --name ck_ptemplates_type_name` **零漂移**<br>新库验证（AC-482）：全新空库 `aitest_copilot_t274new`（已授权库名；建 → 跑 → 删）`upgrade head` → 匹配 v3 且含两新键、== V3 常量；推导 v3 == V3 常量 → **PASS**<br>历史迁移零改动：`git diff b10a040 HEAD --name-only -- migrations/versions/` **只有 `0042_...py`（新建）**；四库 head = `0042`、两模板均 `version_no=3`<br>红线 R1~R18 逐条通过（收官总结 §8） | **不适用**（T282 零代码 / 零测试改动——纯验证 + 文档回填；编译 / lint / 契约 / 迁移 / 真模型均已实跑）<br>**造数登记**：开发库 `aitest_copilot_v2` 项目 32531 新建 analysis **13389**（结果行 725~738 · 候选行 14 · 草稿 2480 · 留痕 7335）；未采纳草稿 / 未改基线 / 未删行 —— 已写进 `收官总结.md` §6.1 |

---

## 6. 实施中调整的地方

> 与计划的偏差，写清原因。**这是收官总结的素材。**
> **任务号变更（新增 / 拆分 / 重排 / 取消）单独一张表**：原范围 → 新范围 / 变更类型 / 原因 / 受影响的交叉引用。

### 6.1 任务号变更记录

| 原范围 | 新范围 | 变更类型 | 原因 | 受影响的交叉引用 |
|---|---|---|---|---|
| — | — | — | — | — |

### 6.2 实施偏差

| # | 偏差 | 原因 | 影响 |
|---|---|---|---|
| **1** | **M1 变异点第一版是「假变异」**（写成「切完句号再截 20 字」→ 只红 1 条） | **与正确实现语义等价**——句号前那段本来就 ≤ 20 字（验证约定 §3.7 铁律九） | **无产品影响**：按铁律九**重选变异点**（去掉句号切分这一步）→ **12 条红**；实现代码**未因此改动** |
| **2** | **「可用性判据」从「含动词或业务名词」落成「业务词表命中」** | 「动词 / 业务名词」**无法机械判定**（中文无词边界）；改成**可单测的业务词表**（79 个词）**或**接口路径形态 | 判据从**主观**变**可回归**；「变更前 / 变更后」因**不含任何业务词**被挡；spec §7.3 / plan §2.1 已做**事实修正** |
| **3** | **「变更前 / 变更后」的过滤从「抽取阶段」提前到「短名函数」** | plan §2.1 原写「在抽取阶段过滤（`LIST_INTRO` 类的近亲）」；T272 纯函数层**先不采纳**（更早、更省） | T273 接入时**两条路都留**（短名函数不产出 + 抽取阶段过滤）→ **双保险**，不冲突 |
| **4** | **T273 实际改了 3 个代码文件**（多 `app/incremental/match_prompt.py`，+5 行） | 产出表原列 2 个；但 AC-475 的「标记『未收敛』」需要落点 → `RequirementEntity` 加 `name_converged: bool = True`（带默认放末尾，既有构造点零改动） | 仍在 ≤ 5 红线内（3 代码 + tasks.md + spec.md = 5）；spec §7.3 已做事实修正（plan.md 本轮未改） |
| **5** | **短名收敛只对 > 20 字的名字生效**（原 spec 未写阈值） | 「兜底纯函数」本意是收敛**整段正文**；≤ 20 字的短名（「账号密码登录。」）本身就是可读功能名 → **原样保留** | 既有测试**零改动**（增量全量 1417 passed）；AC-474「≤ 20」仍成立（保留的短名本就 ≤ 20） |
| **6** | **推导模板的「人工改动护栏」= 覆盖**（按本期标准升级覆盖管理员的编辑；原「跳过」口径已作废；匹配模板**仍是报错**）——**管理员 `version_no=4` 被 V3 覆盖**，3 条归集规则的处置：**并入** | **2026-12-23 口径变更（用户拍板「并入」）**：开发库 `aitest_copilot_v2` 的推导模板被管理员**手工改过**（`version_no=4`，自己加了 3 条归集规则）——先按「跳过」跑通四库，后经排查确认 3 条规则与本期 S1 是**同一模板**、其中 4 句 / 规则 10 / 规则 11 **未被 V3 吸收** → **并入 V3 正文**（规则 9 的 4 句并入【命名口径】，规则 10 / 11 作为独立规则并列其后、编号顺延），再把 `0042` 的推导模板改为**无条件覆盖为 V3**、删除跳过分支（`derive_is_manually_edited` 已删） | 四库统一 `version_no=3` + 正文一致（AC-482）；**开发库从 4 降到 3 是迁移版本号归一**（内容已并入、未丢）；匹配模板的契约键护栏**照旧报错**；变异复核 M1~M6 全捕获（M5 / M6 为新口径新增） |
| **7** | **upgrade / downgrade 从「先写后断言」收紧成「先算后写」** | MySQL DDL **非事务**——任一护栏抛错时若已写了一半，库会停在「升了一半」的状态（`alembic_version` 没更新、正文却改了），后续 `upgrade head` 会因护栏抛错而**卡死** | `0040` 是「先写后断言」；本迁移**两个模板都算完才落库**——护栏抛错时**一个字都没写**；已加断言（升版 / 降级后逐字比对常量）钉住这一点 |
| **8** | **多改了 `tests/baselines/test_structured_description.py`**（产出表未列） | `0042` 把推导模板 `version_no` 2 → 3 → 该用例的 `== 2` **必然破**（与 §7.1 登记的「模板正文升版 → 版本号断言要同步」同类） | 改成「**不低于**」口径（`>= 2`）——与 `tests/common/migration_head.py` 的统一约定一致；**4 个文件**仍在 ≤ 5 红线内 |
| **9** | **`tests/migrations/` 目录**新建 | 产出表要求新测试文件放在 `tests/migrations/`；该目录**当前不存在** → 连目录一起新建（`tests/` 下其他子目录都有 `__init__.py`，但 pytest 的 rootdir 收集**不需要**它——实测不加也能正常收集与运行，故**未加**，避免多一个文件） | pytest 全量 `--collect-only` **零错误**；定向 28 条全绿 |
| **—** | **T275：无偏差** | 按产出表落地（2 个代码文件 + tasks.md / spec.md 回填）；产出表里 `tests/incremental/test_match_prompt_alignment.py` 写的是「若需补」→ **不补**：DB 正文 == `0042` 的 V3 常量已由 `test_ac_471_db_prompt_matches_v3_constant` 钉住，V3 常量 ↔ `OUTPUT_REQUIREMENT` 的键集合由新增钉子钉住（**传递闭包**已覆盖「库正文 ↔ 末尾段」） | — |
| **10** | **T276：第 2 层「前缀/超集」不另做「任意前缀即合并」** | spec §3.1 第 2 层一句「核心名相同但一个是另一个的前缀 / 超集 → 合并到较短者」**自相矛盾**（核心名相同就不存在前缀关系），且它给的代表样例「文件分享」vs「文件分享功能」**在第 1 层剥「功能」后已相等**；若按字面做「任意前缀即合并」→「登录」与「登录日志」会被误合成一个模块——与「宁可漏合，不可错合」冲突 | 实现只做**循环剥末尾类型后缀**（`normalize_name`）；第 2 层的代表样例仍成立（两条断言绿）；**无产品缺口**；要放宽成任意前缀归并，需用户显式改 spec。spec §3.1 / plan §2.3 已做事实修正。**2026-12-23 用户拍板：按当前口径执行，不做任意前缀归并** |
| **—** | **T277：无偏差** | 按产出表落地（`app/baselines/derive.py` 的 `_MergedTree.add` + `tests/baselines/test_derive.py`）；功能点层按 D5 不动、既有 `test_ac_123_same_module_across_chapters_is_merged` 零改动仍绿 | — |
| **—** | **T278：无偏差** | 按产出表落地（`matcher.py` 的 `_stats` 拆两类 + `service.py` 的 `_with_discarded_names` 扩展 + `test_match_discarded_stats.py`）；`MatchRunResult.discarded` 保持总列表、`stats["discarded"]` 逐字不变，既有 `test_matcher_guards.py` / `test_conclusion_target_name.py` 零改动仍绿 | — |
| **11** | **T279：既有 e2e `test_match_analysis_ui.py::test_match_analysis_t241_discarded_panel_ui` 改了 2 处断言**（原断言裸码文本 `MATCH_TARGET_OUT_OF_CANDIDATES` / `MATCH_NO_REASON`） | spec §7.1「零处改动」里对 `test_match_analysis_ui.py` 的 Tab ③ 断言留了「**实施期核实，不预判**」；实跑确认这 2 处断言裸码 → 改中文码后必红。**2026-12-23 用户同意**改成「中文码 + 悬浮原码」断言（与 AC-465 同口径） | 旧用例的意图（「每条都有丢弃码 + 目标名 + 原因」）不变；`tests/e2e` 其余文件 0 改动；仍为 5 个文件 ≤ 5 红线；spec §7.1 / §7.2 已做事实修正 |
| **12** | **T280：既有 e2e `test_match_manual_adjust_ui.py::test_ac_458_adopt_modal_allows_editing_three_fields_ui` 改了 3 行断言 + docstring 1 行**（原断言灰字 `match-draft-module-ai-suggested` 含「账号模块」） | 方案 A（用户拍板）：弹窗灰字「AI 推导：xxx」**升级为独立 Tag**（只标来源），模块名回到 Select 内（干净名）→ 原第 3 条断言「Tag 含账号模块」必红。**2026-12-23 用户同意**改为「断言 Tag 可见 + 「账号模块」仍在 Select 内」，**不删用例** | 旧用例意图（AI 来源标记可见 + 模块默认值 = AI 建议名）不变；既有 testid `match-draft-module-ai-suggested` 保留（挂到 Tag 上）；spec §7.1 / §7.2 已登记 |
| **13** | **R14 红线口径变更（用户定稿，2026-12-23）**：「单任务改动文件数 ≤ 5」**只计代码 + 测试文件**；`spec.md` / `plan.md` / `tasks.md` 三件套回填**不计入** | T280 若把 spec.md 算进去会变 6 个文件（> 5）——用户明确「三件套回填不算红线，只计代码 + 测试」 | 已写进 §0.1 R14 行 + §1.1 第 7 条 + §2 抬头注记；**全任务生效**（T280 起按新口径核对：4 个代码/测试文件） |
| **14** | **T281：既有 e2e 改了 2 处（各 1 处）**：`test_applications_ui.py`（点「全局申请」前先点 `app-back-to-projects` 回 `/projects`，再点 Sider 链接）与 `test_smoke.py`（`link("我的项目")` 换成点 `app-back-to-projects`） | 16 期 T281 在项目详情页内**隐藏 Sider**（D13）→ 方案稿预登记的「6 处 `get_by_role("link")` 定位器」逐条核查：11 个调用点里**只有这 2 处**在项目详情页内点 Sider 链接，会破（`applications` 绿→红、`smoke` 失败点前移）。**2026-12-23 用户同意**改成「先点返回按钮再走原链路」，不删用例 | 两处旧用例意图不变（`applications` 仍测 AC-41~44 全链路；`smoke` 仍测 AC-31/33/35/40，失败点回到原存量红「已归档」）；其余 9 个调用点零改动；5 个代码/测试文件 ≤ 5 红线；spec §7.1 / §7.2 已登记 |
| **—** | **T282：无实施偏差**（按用户 2026-12-24 开工确认执行；仅 3 处事实修正） | ① AC 区间笔误：原写 `AC-459 ~ AC-479` → 修正为 **`AC-459 ~ AC-482`（24 条）**（spec §7 抬头 + tasks §0 抬头；AC-480 ~ AC-482 本就在 spec §7.3 表内）② 新库验证（AC-482）用**已授权库名** `aitest_copilot_t274new`（建空库 → `upgrade head` → 核对 → 删库，不留痕）：`aitest` 用户**无 CREATE DATABASE 权限**，新建库名会被拒（1044）③ `incremental_analyses.provider` 列在建记录时写死 `'mock'`（`create_match_analysis` 既有逻辑，非本期引入）→ 真模型依据以 `llm_run_logs` 为准（第 7335 条 `MiniMax-M3`） | 无产品影响；不改任何代码 / 测试；除三件套外只新增 `PROGRESS.md` 与 `收官总结.md`（文档不计 R14） |
