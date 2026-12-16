# 15 期 · 增量分析终局重构 · 任务拆分（tasks）

> 配套 `spec.md`（范围与 AC）、`plan.md`（技术方案 + 降级方案）。
> 整体方案（V2.0，含终局 UI 线框图）：`.trae/documents/15-incremental-analysis-refactor.md`。
>
> **执行约定**：引用 `specs/验证约定.md`（不重复展开）。**铁律逐条遵守，尤其是 §2 DoD、§3.5 全量命令、§3.6 迁移改写、§3.8 丢弃类逻辑。**
>
> **修订记录**：2026-12-11 第二版。C2 架构（不新建分析表）、`llm_run_logs` CHECK 扩宽、`MockProvider` 加分支、`scope-run` 异步化、旧页面兼容补丁、契约脚本并入 S2。
>
> **补记（2026-12-13，收官后追加）**：T229~T244 全部完成后，用户真实文档体验又提两批修复，登记为 **T245**（运行留痕补全 + 三按钮平铺 + 异步进度做实 + 左树独立滚动）与 **T246**（新增实体「按模块名采纳」，含迁移 `0038`）。两者**合并为一个代码提交**（共用 `schemas.py` / `service.py` / `api/index.ts` / 契约脚本，拆开会产出编译不过的中间提交），文档仍按两个 Task 记录。

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 迁移 head（本期开始前） | **0036** |
| 本期目标 head | **`0038`**（`0037` 新表 / 留痕 CHECK / 播种模板；`0038` 为 T246 的两列） |
| 任务号区间 | **T229 ~ T246**（14 期收尾 T228；T245 / T246 收官后追加） |
| AC 区间 | **AC-368 ~ AC-398**（14 期收尾 AC-367） |
| 后端全量基线 | 2322 passed / 111 deselected（14 期 T228 实跑） |
| e2e 基线 | 109 passed / 2 failed（**2 条是 14 期前的已知遗留**，不属本期） |
| 前端基线 | `npm run build` 零报错；`npm run lint` **36 warnings / 0 errors** |
| 契约脚本基线 | `EXPECTED_ENDPOINTS` = 10；`EXPECTED_PAIRS` = 15（本期**要扩**，见 T243） |
| 干净库 | `aitest_copilot_clean`（全量回归必须用它） |
| e2e 库 | `aitest_copilot_e2e`（`scripts/run_e2e.py` 自动处理） |

### 0.1 本期总红线（**每个 Task 都要守**）

| # | 红线 | 怎么验 |
|---|---|---|
| R1 | 既有 4 张增量结果表**零改动** | `git diff --stat app/models/incremental.py` 只含新增模型定义 |
| R2 | 既有 22 个增量端点**零改动** | `git diff app/incremental/{router,impact_router,links_router}.py` 无实质变更 |
| R3 | 旧前端组件**零改动** | `git diff --stat web/src/pages/{ProjectIncrementalDrawer,IncrementalImpactPanel,ImpactEntityTable,ImpactChapterTree,ImpactTraceDrawer}.tsx` 为空 |
| R4 | `ProjectIncrementalTab.tsx` **只加 2 处过滤补丁**（记录列表 + 模板下拉） | `git diff web/src/pages/ProjectIncrementalTab.tsx` 只含两处 `filter`（详见 §6 偏差 #1） |
| R5 | 既有测试**零改动** | `git diff --stat tests/` 只应出现新建文件（契约脚本除外） |
| R6 | `graph_walk` 既有 `walk` / `build_adjacency` **零改动** | 既有 `graph_walk` 单测全绿 + 新增反向测试不修改既有断言 |
| R7 | 不物理删除任何行 | `git diff` 中不出现 `DELETE FROM` |
| R8 | 标签写入**只有一条通道** | 新代码不直接写 `baseline_labels`，只调 `apply.write_labels` / `adopt_draft` |
| R9 | 访客 403 与结清限管理员口径**不变** | 新端点权限校验复用 `permissions`，单测断言 |
| R10 | **零新增 npm 依赖** | `git diff web/package.json` 为空 |
| R11 | 判定理由**不撑行高** | e2e 断言行高 ≤ 40px 且理由单元格 `scrollWidth > clientWidth` |
| R12 | 每个 Task 改动文件数 **≤ 5** | `git diff --stat` 逐提交核对 |
| R13 | **「评审回写」词汇零残留** | `grep -rn "评审回写\|评审通过" web/src/pages/Match*.tsx web/src/pages/matchMeta.ts web/src/api/index.ts` **零命中**（**只查新代码**——三件套里必然出现该词作为"废弃说明"） |
| R14 | **两个固化按钮不合并** | 两按钮同时存在、testid 不同；后端**两个独立端点** |
| R15 | **上游跳数硬上限 2** | 单测断言 `0→1` / `1→1` / `2→2` / `99→2` / `-1→1` |
| R16 | **超长文本禁止字符级 diff** | 单测断言 2500 字输入走段级降级，`degraded=true`，**不调 `SequenceMatcher`** |
| R17 | 409 **不新增错误码** | `git diff app/common/errors.py` 为空 |
| R18 | **`llm_run_logs` CHECK 已扩** | 迁移往返后 `SHOW CREATE TABLE llm_run_logs` 含 `incremental_match`；`git diff app/models/llm.py` 只含枚举新增 |
| R19 | **`MockProvider` 既有分支未动** | `git diff app/llm/mock.py` 只含新增常量与新增 `elif` 分支 |
| R20 | 改动文件数超 5 时**事前拦截拆分** | 见 `验证约定` §2 第 5 条 |

---

## 1. 执行约定

引用 `specs/验证约定.md`。**三条最常踩的**：

1. **后端全量必须串行**（`pytest -n auto` 会让多 worker 压同一个 MySQL 库 → Deadlock）；
2. **全量命令不加 `-q`**（`pyproject.toml` 的 `addopts` 已含 `-q`，重复给会变 `-qq` 吞掉统计行）；
3. **改迁移必跑** `scripts/check_migrations.py`（静态）+ `scripts/check_migration.py`（结构复核）+ 往返。

### 1.1 交付节奏（细颗粒度红线）

**每个 Task 完成后停下汇报并等待用户确认**，禁止一次性把一批任务做完。每个 Task = 一个提交。

### 1.2 提交范围纪律

只提交**本次 Task 改动的文件**。工作区里属于其他任务或用户手写的未提交文件（如 `PROGRESS.md`、其他期的 `收官总结.md`）**一律留在工作区**，不混入本提交。

### 1.3 前台验证约定（15 期新增，2026-12-12）

> **为什么单列一节**：T239 的前台验证暴露了三个「写代码时想不到、只有打开页面才看得见」
> 的问题（rc-tree 勾选冒泡 / 分析前拿不到章节 / 列宽压缩架空硬约束）——
> **前台验证不是「跑一遍 e2e」，而是「把页面真的打开看一眼」**。
> 本节把口径写死，避免每个 Task 重新踩。

**三层验证，缺一不可**：

| 层 | 做什么 | 落在哪 |
|---|---|---|
| ① **e2e 用例** | 断言写在 `tests/e2e/test_match_analysis_ui.py`（T240 建）/ `test_match_solidify_ui.py`（T242 建） | 随对应 Task 落地 |
| ② **一次性截图核对** | 用脚本跑完整链路并**逐张看截图**，确认视觉上没有折行 / 错位 / 空白 | `.screenshots/T240/` 等 |
| ③ **红线专项** | R11（行高 ≤ 40px + `scrollWidth > clientWidth`）、R13（词汇零残留）、R14（两按钮不合并） | 每个 Task 的「实跑核对点」 |

**② 一次性截图核对的执行方式**（T239 已验证可行，照抄）：

```powershell
# 起 e2e 环境（**必须显式传 DB_DSN**——否则后端读 .env 连开发库）
.\.venv\Scripts\python.exe var\serve_e2e.py     # 后台起 8001/5174 并保活
.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e   # 断言连的是 e2e 库
# 跑一次性核对脚本 → 截图落 .screenshots/<任务号>/
.\.venv\Scripts\python.exe var\verify_t2XX_ui.py
# 收尾：清 e2e 造数 + 停服务
```

> ⚠️ **`serve_e2e.py` 要「起完保活」**：子进程在父进程退出后会被一起收掉，
> 上线前用 `Start-Process`（PowerShell）传不进 `DB_DSN`，后端会读 `.env` 的开发库——
> **前端看着是通的，数据却写错库**（`scripts/dev_check.py --expect-db e2e` 就是查这个）。

> 📌 **`var/serve_e2e.py` 与 `var/verify_t2XX_ui.py` 是 gitignored 的一次性工具**
> （`var/*` 在 `.gitignore` 里），**不进版本库**——它们是「执行时手上用的」，
> 不是交付物。**持久证据是两样**：
> ① `tests/e2e/test_match_*.py` 里的断言（**入库**）；
> ② e2e 的 `shot` 夹具落盘的截图（`.screenshots/<任务号>/`，文件名含 AC 编号）。
> 一次性脚本只补「e2e 还没覆盖到的视觉核对」，**能写成 e2e 的必须写成 e2e**。

**每个 Task 的「实跑核对点」必须显式写出三件事**：

| 项 | 写法示例 |
|---|---|
| **前台路径** | `登录 admin → 项目详情 → 增量分析 Tab → 点判定理由 → 抽屉四段都在` |
| **截图落哪** | `.screenshots/T240/`（**文件名含 AC 编号**） |
| **断言哪几处** | 写清「看什么」——「抽屉四段都在」太笼统，要写「四段的 testid 逐个可见 + ②段在降级场景显示提示而非空白」 |

**造数登记**（`验证约定` §4.6 铁律一）：造完隔离数据**立即**登记项目 ID / 分析 ID / 用途，
并明确告知用户「这几条是我造的，请勿同时操作」。

**收尾清场**：`cleanup_e2e_data` **清不掉 `incremental_match_results`**——
它用 `FOREIGN_KEY_CHECKS=0` 删 `incremental_analyses`，CASCADE 在这个状态下**不生效**
（与 13 期草稿表同坑）。**T242 会把这条 DELETE 加进清理清单**；在 T242 之前，
每次前台验证后要手动清一次孤儿行。

---

## 2. 任务拆分

### T229 · 三件套定稿（规格）

**前置**：无。

**产出（逐文件）**：
1. `specs/15-incremental-analysis-refactor/spec.md`
2. `specs/15-incremental-analysis-refactor/plan.md`
3. `specs/15-incremental-analysis-refactor/tasks.md`

**验证**：人工 Review。确认 §0 的编号区间、AC 清单、任务映射与本文一致。

**实跑核对点**：AC 编号连续（AC-368 ~ AC-398，共 31 条）；任务号连续（T229 ~ T246，共 18 个）；红线清单 ≥ 20 条且每条有验证方式；**C2 架构在 spec §1.4 有完整论证**。

---

### T230 · 迁移 `0037`：新表 + 加列 + 扩 CHECK + 播种模板

**前置**：T229 通过 Review。

**产出（逐文件）**：
1. `migrations/versions/0037_incremental_match_results.py`
2. `app/models/incremental.py`（**仅新增** `IncrementalMatchResult` 模型 + `root_chapter_ids` 列，既有 4 个模型零改动）
3. `app/models/llm.py`（**仅新增** `RUN_LOG_TASK_TYPES` 的 `incremental_match`，既有 6 个值不动）
4. `app/models/__init__.py`（**仅追加** 新模型的 import——**不 import 则 alembic 检不到新表**，§6 偏差 #2）

**迁移内容（4 件事，顺序不可换）**：
1. 建表 `incremental_match_results`（字段见 `spec.md` §4.1），**每列显式给中文注释**；唯一键 `(analysis_id, entity_type, entity_name, status)`（**不含 `root_chapter_id`**）；
2. `incremental_analyses` 加 `root_chapter_ids JSON NULL`；
3. **扩 `llm_run_logs.task_type` 的 CHECK**：先 `drop_constraint` 再 `create_check_constraint`，加 `incremental_match`。**upgrade / downgrade 各写一份常量**（`OLD_` / `NEW_` 前缀），注释同步退回；
4. **播种**匹配模板 `增量分析·匹配助手·防呆`，`task_type='incremental'`，`system_prompt` = `spec.md` §3.3 的 L1 规范全文。

> **顺序约束**：扩 CHECK **必须先于**播种模板与写留痕（否则 MySQL 3819）。
> **downgrade 必须先清残留行**（`task_type='incremental_match'` 的留痕行 + 模板行）再重建旧 CHECK——这是 0027 与 0023 都踩过的坑。
> **downgrade 删模板行还会被外键挡住**：`incremental_analyses.template_id` → `prompt_templates.id` 是 `NO ACTION`，新链路的分析记录引用着匹配模板 → 必须**先删新表行 + 新链路分析记录**，再删模板行（实测 FK 清单）。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\check_migration.py --table incremental_match_results
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_analyses.root_chapter_ids
.\.venv\Scripts\alembic.exe downgrade -1
.\.venv\Scripts\alembic.exe upgrade head
```

> ⚠️ **`check_migration.py --name ck_llmlogs_task_type` 不作为 CHECK 扩宽的判据**——实测 alembic **检不出 CHECK 约束漂移**（CHECK 比对是 opt-in 插件，`migrations/env.py` 未启用），该命令恒报 `[ OK ]`，是**假绿**。CHECK 扩宽改用下面的 `SHOW CREATE TABLE` 实测断言（§6 偏差 #3）。

**实跑核对点**：
- 迁移往返干净（up → down → up 无残留）；
- `check_migration.py --table incremental_match_results` **零漂移**；
- `SHOW CREATE TABLE llm_run_logs` 的 CHECK **含 `incremental_match`**（**唯一的 CHECK 判据**）；
- 模板播种后 `prompt_templates` 新增 1 行，`system_prompt` 含「你是测试基线匹配助手」；
- `git diff app/models/llm.py` **只含枚举新增**（既有 6 个值逐字未变）。

**红线自检**：R1 / R18。

---

### T231 · `text_diff.py`：行级 hunks + 2000 字降级

**前置**：T230 完成。

**产出（逐文件）**：
1. `app/incremental/text_diff.py`（**新建**）
2. `tests/incremental/test_text_diff.py`（**新建**）

**实现要点**：
- 纯函数（**不碰 session、不读库、不写库**），仿 `chapter_diff.py` 的形态；
- 输入：基线侧旧正文 + 目标侧新正文；输出：`DiffHunk[]`（`+行` / `-行` / 上下文行）；
- 算法：**行级 LCS**（`difflib.SequenceMatcher.get_opcodes`），**只在 `text_diff.py` 内 import `difflib`**；
- **降级**：单段文本 **> 2000 字** → **不调用 `SequenceMatcher`**，改走「段落截取比对」（前 N 段 + 后 N 段，输出段级差异标记），返回 `degraded=True` + `degraded_reason='text_too_long'`；
- 阈值从 `system_settings` 读（`incremental.match.diff_text_limit`，默认 2000，最小 500），**读侧永远有兜底**（非法 → 回落 2000 + warning）。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_text_diff.py -v
```

**实跑核对点**：
- **AC-385**：短文本 → 行级 hunks，`degraded=False`；
- **AC-386**：2500 字 → `degraded=True` + `degraded_reason='text_too_long'`；**断言降级路径没有调用 `SequenceMatcher`**（可用 monkeypatch 让它抛异常来证明未被调用）；
- **变异测试**（必做）：把降级阈值从 2000 改成 999999 → `test_..._long_text_degrades` **必须变红**；恢复后转绿；
- 纯函数性：同一个输入调两次结果**逐字节相同**。

**红线自检**：R16（超长文本禁字符级 diff）、R7（不删行）。

---

### T232 · `graph_walk` 反向遍历 + 上游跳数硬上限 + `match_config.py`

**前置**：T231 完成。

**产出（逐文件）**：
1. `app/incremental/graph_walk.py`（**仅新增** `build_reverse_adjacency`；既有 `walk` / `build_adjacency` **一字不改**）
2. `app/incremental/match_config.py`（**新建**：3 个新配置键 + 读侧兜底 + `_clamp_upstream_hops`）
3. `tests/incremental/test_graph_reverse.py`（**新建**）

**实现要点**：
- `build_reverse_adjacency(edges, config)`：把边**反过来**建邻接表（`to → from`），**过滤口径与 `build_adjacency` 完全一致**（边类型白名单 / `to_chapter_id IS NOT NULL` / `confidence IS NULL` 按 `null_confidence_as` 归一）；
- 反向路径在**装配响应时换回来**（用户看到的是"根章 ← 引用方"）；
- `_clamp_upstream_hops(value)`：**硬钳制在 1~2**，越界取边界值，**不报错**；
- 配置键（**新建 `match_config.py`，不改 `diffusion_config.py`**）：`incremental.match.upstream_max_hops`（默认 1）、`incremental.match.upstream_enabled`（默认 `true`）、`incremental.match.diff_text_limit`（默认 2000）——**缺失 / 非法一律回落默认值 + warning，绝不失败**。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_graph_reverse.py -v
.\.venv\Scripts\python.exe -m pytest tests/incremental/ -k graph_walk -v
```

**实跑核对点**：
- **AC-382**：`0→1` / `1→1` / `2→2` / `99→2` / `-1→1`，**不报错**；
- **AC-381**：A←B←C 的图里，以 A 为根向上游走能命中 B、C；
- **AC-383**：置信度 0.3 的上游路径**被丢弃**；
- **既有 `graph_walk` 单测全绿**（R6）；
- **变异测试**（必做）：把钳制改成 `1~5` → `test_..._upstream_hops_clamped` **必须变红**；恢复后转绿。

**红线自检**：R6（`walk` / `build_adjacency` 零改动）、R15（硬上限 2）。

---

### T233 · 匹配模板装配 + `MockProvider` 分支

**前置**：T232 完成。

**产出（逐文件）**：
1. `app/incremental/match_prompt.py`（**新建**）
2. `app/llm/mock.py`（**改**：**只加** `[MATCH_SYSTEM]` 分支与默认响应常量，**既有 6 个分支一个字节不改**）
3. `tests/incremental/test_match_prompt.py`（**新建**）

**实现要点**：
- `build_match_user_prompt(...)` 的装配顺序**固定**（`plan.md` §2.9）：`## 新需求实体` → `## 候选基线功能列表` → `## 输出要求`；
- 候选清单每条带：名称 / 描述 / 所属功能·模块 / 溯源章节 / **是否入口类** / **是否运维侧词**（后两个是 L2 护栏的预标记，在装配阶段就算好）；
- 需求侧实体从**命中段落摘录 + diff hunks 摘要**抽取；
- Prompt 前缀约定 `[MATCH_SYSTEM]` / `[MATCH_USER]`（与 `[INCREMENTAL_SYSTEM]` / `[TEST_POINT_SYSTEM]` 同构）；
- **`mock.py` 新增分支**：`MATCH_SYSTEM_PREFIX = "[MATCH_SYSTEM]"` + `MATCH_DEFAULT_RESPONSE`（`{"match": "null", "has_history": False, "impact_level": "none", "confidence": 0.5, "reasons": [...]}`），在 `chat()` 的 `elif` 链里**追加**一条。

> **为什么必须加这个分支**（F20）：不加 → mock 落到 `else` 返回 `{"conclusions": []}` → 无 `match` 字段 → L2 护栏三条全命中 → 结果全丢弃 → e2e 断言「三类清单非空」**必挂**。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt.py -v
.\.venv\Scripts\python.exe -m pytest tests/llm/ -v
```

**实跑核对点**：
- 装配结果**逐字断言**（段落标题与顺序）；
- `user_prompt` **以 `[MATCH_USER]` 开头**；
- 候选清单里入口类 / 运维侧标记**确实打上了**（供 T234 的护栏用）；
- 候选清单**按确定性顺序**渲染（避免 Prompt 漂移）；
- **`mock.py` 的既有 6 个分支的默认响应逐字未变**（`git diff` 只含新增）。

**红线自检**：R13（新代码无「评审回写」字样）、R19（`mock.py` 既有分支未动）。

---

### T234 · `matcher.py`：候选装配 → 调用 → 解析 → L2 护栏 → 三分类

**前置**：T233 完成。

**产出（逐文件）**：
1. `app/incremental/matcher.py`（**新建**）
2. `app/incremental/match_context.py`（**新建**：需求侧实体抽取 + 候选基线清单装配）
3. `tests/incremental/test_matcher_guards.py`（**新建**）

**实现要点**：
- 逐实体调用模型（复用 `get_provider` / `parse_llm_json` / `record_run`）；
- 解析输出契约 `{match, has_history, impact_level, confidence, reasons}`；
- **L2 护栏判定顺序固定**：`越界 → 自相矛盾 → 规则改判 → 无理由 → 低置信标记` —— ⚠️ **15.5 hotfix 后第三道改为「约束词提示」**（现行：`越界 → 自相矛盾 → 约束词提示 → 无理由 → 低置信标记`），**其余四道不变**；
- 三分类：`modify→changed` / `depend→affected` / `null→new`；
- **词表定义在 `match_prompt.py`**（与护栏**同源**——两份各自维护必然漂移），护栏从那里 import；
- 丢弃码（**不是 HTTP 错误码**，不进 `errors.py`）：`MATCH_TARGET_OUT_OF_CANDIDATES` / `MATCH_CONTRADICTORY` / `MATCH_NO_REASON` / `MATCH_LOW_CONFIDENCE`；
- `guard_note` 记录改判 / 剔除留痕（如 `forced_modify_by_constraint_keyword`）—— ⚠️ **15.5 hotfix 后约束词这一路写的是提示码 `constraint_keyword_hint`（仅提示、不改判）**，旧码只留在**历史行**里；
- 复用 06 期 `get_provider` / `parse_llm_json` / `record_run` 基础设施，**不修改 `app/llm/` 既有行为**；
- 实体数上限 **100**，超限截断 + `stats.match_entity_truncated`；
- **留痕用 `task_type='incremental_match'`**（T230 已扩 CHECK）；
- **新链路的统计键全部加 `match_` 前缀**（`plan.md` §2.10）。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_matcher_guards.py -v
```

**实跑核对点**：
- **AC-372 / AC-373 / AC-374**：`modify` / `depend` / `null` 三类落库正确；
- **AC-375 / AC-376 / AC-377**：越界 / 无理由 / 自相矛盾三条各自丢弃；
- **AC-378**：约束词实体被**强制改判**为 `changed`（不是 `new`），`guard_note` 有值 —— ⚠️ **15.5 hotfix 后此项口径已变**：约束词实体**保持模型判定**（判 `null` 仍 `new`），`guard_note` 留**提示码** `constraint_keyword_hint`（仅提示、不改判）；
- **AC-379**：运维侧候选被剔除；
- **AC-380**：入口类候选被降权剔除；
- **丢弃类断言按 §3.8 铁律写**（① 该丢的确实丢了 ② 丢的是那条 ③ 不该丢的没丢）；
- **变异测试**（必做，5 处）：去掉约束词强制 modify / 去掉运维词剔除 / 去掉入口类降权 / 去掉越界丢弃 / 去掉无理由丢弃 —— 每处**必须变红**；恢复后转绿 —— ⚠️ **第一处的变异方向已于 15.5 hotfix 反转**：现行是「把「仅提示」**改回**「改判」」（见 `var/mutation_hotfix.py`，三处变异先红后绿）；
- **判据解耦**：断言里出现丢弃码常量时，**同时断言字面量**（`assert CODE == "MATCH_NO_REASON"`），避免"改常量也全绿"的假绿。

**红线自检**：R17（`errors.py` 未动）、R13。

---

### T235 · `anchor.py` + 服务层 + 建记录端点

**前置**：T234 完成。

> ⚠️ **本 Task 按 R12 拆成三步执行**（tasks.md 原列 5 个文件，但**漏算了
> `app/main.py`**——新路由必须注册，否则端点 404；合起来 6 个文件破红线）：
>
> | 步骤 | 文件 | 内容 |
> |---|---|---|
> | **T235.1** | `app/incremental/anchor.py`（新建）+ `tests/incremental/test_anchor.py`（新建） | 基线侧旧章节定位 + AC-387 |
> | **T235.2** | `app/common/errors.py`（改：加 2 个码）+ `app/incremental/schemas.py`（改：加 2 个模型）+ `app/incremental/service.py`（改：加 `create_match_analysis`） | 服务层与契约 |
> | **T235.3** | `app/incremental/match_router.py`（新建）+ `app/main.py`（改：注册路由）+ `tests/incremental/test_match_api.py`（新建） | 建记录端点 |
>
> **每个步骤 = 一个提交**（R12）。

**产出（逐文件）**：
1. `app/incremental/anchor.py`（**新建**）
2. `app/incremental/service.py`（**改**：加 `create_match_analysis`；**既有函数零改动**）
3. `app/incremental/schemas.py`（**改**：加新 Pydantic 模型；**既有模型零改动**）
4. `app/incremental/match_router.py`（**新建**：`POST /match-analyses`）
5. `tests/incremental/test_match_api.py`（**新建**）
6. `app/main.py`（**改**：注册新路由——**原 tasks.md 漏列**）

**实现要点**：
- `anchor.py`：从基线实体溯源列（`source_version_id` + `source_chapter_id`）定位「基线侧旧章节正文」，**每个实体各自定位**（`spec.md` §1.5 的多版本语义）；**不使用** `_resolve_diff_base_version`（F13）；定位不到 → 不参与 Diff，标 `diff_source='unavailable'`（AC-387）；
- `create_match_analysis`：**只建记录不跑第一遍**——`status='succeeded'`、`template_id` 指向匹配模板、绑两个图快照（复用 `_bind_graph_snapshots`）、存 `root_chapter_ids`；
- 端点 `POST /match-analyses`：请求体含 `baseline_revision_id` + `chapter_ids`；校验顺序 `项目 404 → 归档 409 → 角色 403 → 章节属版本 404 → 章节空 400 → 基线快照 400`；返回 `analysis_id`；
- 权限：限**项目管理员**；访客 403 `GUEST_NOT_ALLOWED`。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_api.py -v
.\.venv\Scripts\python.exe -m pytest tests/incremental/ -v
```

**实跑核对点**：
- **AC-387**：基线实体无溯源列 → 不参与 Diff，结果标 `diff_source='unavailable'`；
- 建记录**不产生任何 `incremental_conclusions`**（`status='succeeded'` 且未跑第一遍）；
- 校验顺序：归档项目 → 409；访客 → 403；空章节 → 400；章节不属于目标版本 → 404；
- **既有增量接口的既有单测全绿**（R2）。

**红线自检**：R1 / R2 / R7 / R9 / R12 / R20。

> **R17 的适用范围**：R17（`errors.py` 不新增错误码）针对的是 **409 语义**——
> 固化通道的 409 复用既有 `DUPLICATE_LABEL`（R17 覆盖 T237 / T238）。
> **T235 新增的是两个 400 / 404 码**（`MATCH_INPUT_EMPTY` / `MATCH_CHAPTER_NOT_FOUND`），
> 与 R17 不冲突；已在 §6 偏差登记。

---

### T236 · 异步匹配端点 `scope-run` + 进度端点

**前置**：T235 完成。

> ⚠️ **本 Task 按 R12 拆成三步执行**（tasks.md 原列 5 个文件，但 **`match_scope.py` 这个范围扩散模块漏列**——
> 上游 / 下游扩散 + 闸②③ 的落点需要独立纯函数模块，否则 `service.py` 会膨胀且无法单测）：
>
> | 步骤 | 文件 | 内容 |
> |---|---|---|
> | **T236.1** | `app/incremental/match_scope.py`（新建）+ `tests/incremental/test_match_scope.py`（新建） | 范围扩散 + 闸②③ |
> | **T236.2** | `app/incremental/service.py`（改：`execute_match_run` / `prepare_scope_run` / `run_scope_match_async`）+ `app/incremental/schemas.py`（改）+ `tests/incremental/test_match_api.py`（改） | 执行体 + 契约 + 用例 |
> | **T236.3** | `app/incremental/match_router.py`（改）+ `tests/incremental/test_match_scope_api.py`（新建） | 两个端点 + 端点用例 |

**产出（逐文件）**：
1. `app/incremental/service.py`（**改**：加 `run_scope_match`——后台线程执行体）
2. `app/incremental/match_router.py`（**改**：加 `POST /scope-run` + `GET /scope-progress`）
3. `app/incremental/schemas.py`（**改**：加请求 / 响应模型）
4. `app/incremental/matcher.py`（**改**：加进度回调）
5. `tests/incremental/test_match_api.py`（**改**：加异步与进度用例）
6. `app/incremental/match_scope.py`（**新建**：范围扩散——**原 tasks.md 漏列**）

**实现要点**：
- `POST /scope-run`：请求体 `{"chapter_ids": [...], "baseline_revision_id": N, "progress_task_id": "..."}`；**立即返回** `{analysis_id, task_id, status: "running"}`；
- **后台线程**：`threading.Thread(daemon=True)` 启动，**自己开 session**（`app.common.db.session_scope()`），**不复用请求 session**（请求 session 在响应返回后就 close 了）；
- 进度写 `app/common/progress.py`（**进程内存，不碰业务事务**）：每处理完一个实体 `progress.update(...)`，结束时 `progress.finish(...)`；
- `GET /scope-progress?task_id=`：读进度；任务不存在 → 404（前端显示「进度不可用」并**停止轮询**，**不中断正在进行的匹配**）；
- 事务边界：后台线程是**独立事务**，写结果前不 commit，失败则**整批不落库**（与"推导失败整批回滚"同构）；
- `progress_task_id` **由前端生成**（12.9 期既有做法，`BaselineDeriveModal.tsx` 用 `crypto.randomUUID()`），后端只按它写。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_api.py -k "scope_run or progress" -v
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_scope.py -v
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_scope_api.py -v
```

**实跑核对点**：
- `scope-run` **立即返回**（不等待匹配完成）——断言响应耗时 < 1 秒；
- 进度从 `running` 走到 `succeeded` / `failed`；
- **后台线程失败 → 该批结果零落库**（事务原子性）；
- **轮询 404 → 前端显示「进度不可用」且停止轮询**（12.9 期既有口径）；
- 后台线程的 session **独立**（请求返回后不报错）。

**红线自检**：R7（不删行）、R9（权限口径）、R12。

---

### T237 · 固化通道①：主表【应用变更】端点

**前置**：T236 完成。

**产出（逐文件）**：
1. `app/incremental/match_router.py`（**改**：加 `POST /match-results/apply`）
2. `app/incremental/service.py`（**改**：加 `apply_match_results`）
3. `app/incremental/schemas.py`（**改**：加请求模型）
4. `tests/incremental/test_match_api.py`（**改**：加固化用例）
5. `tests/incremental/test_match_drafts.py`（**新建**：新增实体落草稿的用例）

**实现要点**：
- 【应用变更】**直接复用 `impact.review_entities`**（它已串好「标签校验 + 名字现查 + `resolve_revision` + `write_labels` + 审计」）——**零新增写逻辑**；
- 标签校验：`label_type ∈ (changed, affected)`，非法 → **400 `INVALID_IMPACT_REVIEW`**（既有码）；
- 目标已归档 → 计入 `skipped_missing`，**不报错**；
- 同一实体同版本同类型标签已存在 → **409 `DUPLICATE_LABEL`**（既有码，**不新增**），**本批整批回滚**（`plan.md` §4.2）；
- 新增类结果（`category='new'`）→ **写一行 `baseline_new_drafts`**：`entity_type` / `name` / `description` / `label_type='new'` / `confidence` / `rationale` / `source_chapter_id` / `source_chapter_title` / `source='first_pass'` / `status='pending'`，并**继承**归属分析记录的 `document_id` / `document_version_id`。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_api.py -k apply -v
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_drafts.py -v
```

**实跑核对点**：
- **AC-388**：勾选 `changed` 行 → `baseline_labels` 有 `label_type='changed'` 生效标签 **且** `incremental_labels` 有映射行；
- **AC-389**：勾选 `affected` 行 → 同上，`label_type='affected'`；
- **AC-390**：重复固化同一行 → **409 `DUPLICATE_LABEL`**，且**本批已写入的标签全部回滚**（断言库里**零**新增 `baseline_labels` 行）；
- **AC-374**：新增类结果 → `baseline_new_drafts` 有一行 `status='pending'` / `label_type='new'`；
- **变异测试**（必做）：把固化改成**直接 INSERT `baseline_labels`（不写映射）** → `test_..._apply_writes_mapping_row` **必须变红**（映射行缺失）；恢复后转绿。

**红线自检**：**R8（标签写入只有一条通道）**、R17、R7。

---

### T238 · 固化通道②：Tab ②【采纳并写入基线】（复用既有端点）

**前置**：T237 完成。

**产出（逐文件）**：
1. `tests/incremental/test_match_api.py`（**改**：加采纳用例）
2. `tests/e2e/test_match_solidify_ui.py`（**新建**：采纳链路 e2e）
3. `web/src/api/index.ts`（**改**：**零新增函数**——前端已有 `fetchNewDrafts` / `adoptNewDraft` / `updateNewDraft`（[api/index.ts](file:///d:/aitest_copilot/web/src/api/index.ts#L1999-L2062)）**直接复用**，本 Task 只是在新组件里调用它们）

**实现要点**：
- **采纳本身复用既有端点** `POST /new-drafts/{draft_id}/adopt`（`impact_router.py` 已有）——**本 Task 不改它**；
- **草稿列表复用既有端点** `GET /analyses/{id}/new-drafts?status=pending`（**本来就支持 `analysis_id` 过滤**，P1-2 裁决）——**零新增后端代码**；
- 前端**零新增 API 函数**：`fetchNewDrafts` / `adoptNewDraft` / `updateNewDraft` 已在 [api/index.ts](file:///d:/aitest_copilot/web/src/api/index.ts#L1999-L2062) 里，**直接调用**；
- 缺父级 id → **400 `ADOPT_TARGET_INVALID`**（既有码），**不创建实体**、草稿状态**不变**。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_api.py -k adopt -v
.\.venv\Scripts\python.exe scripts\run_e2e.py -k match_solidify
```

**实跑核对点**：
- **AC-391**：采纳 → 新建 `baseline_functions` 行（`source_method='incremental_new'`）+ `baseline_labels` 写 `label_type='new'` + 草稿状态 `adopted`；
- **AC-392**：缺父级 → **400** + **无实体行** + 草稿**仍为 `pending`**；
- **AC-393**：两个按钮**同时存在**、testid 不同；后端**两个独立端点**；
- **变异测试**（必做）：把采纳改成**不复用 `adopt_draft`**（自己建实体但不写 `new` 标签）→ `test_..._adopt_creates_entity_with_new_label` **必须变红**；恢复后转绿。

**红线自检**：**R8**、**R14（两个按钮不合并）**、R17、R2（既有端点未动）。

---

### T239 · 新页面骨架：顶部按钮链 + 左树 + 右主表

**前置**：T238 完成。

> ⚠️ **本 Task 按 R12 拆成三步执行**（tasks.md 原列 5 个文件，但**三个读端点
> 原任务里没有归属**——spec §5 与 plan §3.1 都写了「本阶段 7 个新端点」，
> T235~T238 只建了 4 个；T239 的页面（主表 / 左树 / 详情抽屉）**完全依赖
> 那 3 个读端点**，不做就没有数据来源）：
>
> | 步骤 | 文件 | 内容 |
> |---|---|---|
> | **T239.1** | `app/incremental/{schemas,service,match_router}.py`（改）+ `tests/incremental/test_match_read_api.py`（新建） | 补齐 `GET /match-results` / `GET /match-results/{id}` / `GET /scope-tree` |
> | **T239.2** | `web/src/pages/{matchMeta,MatchChapterTree,MatchEntityTable}.ts(x)`（新建）+ `web/src/api/index.ts`（改） | 纯函数 + 左树 + 主表 + API 层 |
> | **T239.3** | `web/src/pages/MatchAnalysisPanel.tsx`（新建）+ `web/src/pages/ProjectDetailPage.tsx`（改）+ 5 个既有 e2e（改） | 页面装配 + 并列新增顶层 Tab + 既有 e2e 的 Tab 清单同步 |

**产出（逐文件）**：
1. `web/src/pages/MatchAnalysisPanel.tsx`（**新建**：页面骨架）
2. `web/src/pages/MatchChapterTree.tsx`（**新建**：可勾选章节树）
3. `web/src/pages/MatchEntityTable.tsx`（**新建**：主表 8 列）
4. `web/src/pages/matchMeta.ts`（**新建**：纯函数）
5. `web/src/api/index.ts`（**改**：加剩余 API 函数 + TS 接口）

**实现要点**：
- **顶部**：标题 + `《文档名》V3 ⟷ 生效基线 v1.4` + 状态 Tag + **按钮链** `【开始分析】` `【⬇ 导出 CSV】` `【运行留痕】`——**三个按钮平铺**（T245 删掉了原设计的 `【⋯ 更多 ▾】` 下拉：下拉把高频动作藏进二级菜单，与「平铺」红线冲突）；**结清**不在本页面，走基线管理页既有的「增量变更结清」卡片；
- **基线快照选择**：**必须让用户选**（§3.11）——从审核通过的快照下拉里选，**不自动取最新**；
- **统计条**：分析根 N 章 / 扩散命中 M 章 / 实体 K 个 / 三类计数 / 低置信 d 条（**数字全部来自后端**）；
- **提示条**：**只有一条** Alert，含**锚定基线版本 + 文档版本**（§3.12）；
- **左树**：复选框（分析根）+ **只读**类别角标 + 扩散徽标（`◉根` / 下游 N 跳 / 上游 N 跳）+ 搜索框 + **【全选】【反选】【清空】** 三按钮；
- **单击节点标题 = 单选**（只选这一章），与复选框**两个手势分开**；
- **主表 8 列**：实体名称 / 类别(Tag，**只有 changed/affected**) / 影响等级(独立列，Tag，可排序，`none` 显示 `—`) / 置信度 / 匹配到的基线 / **判定理由（单行截断）** / 来源 / 操作(【详情】)；
- **判定理由的 6 条硬约束**（`spec.md` §3.9）；
- 表尾：`【应用变更 (N)】` `【忽略 (N)】` `【清空选择】`；
- **组件行数 ≤ 400**（`验证约定` §4.3）。

**验证命令**：
```powershell
cd web; npm run build; npm run lint; cd ..
```

**实跑核对点**：
- `npm run build` **零 TS 报错**；
- `npm run lint` **不新增 warning**（基线 36 warnings / 0 errors）；
- 判定理由单元格**单行截断**（DOM 检查 `scrollWidth > clientWidth`）；
- **树上的类别角标点击不改变勾选状态**（AC-371）；
- **「评审回写」零出现**（R13）；按钮文案是 `应用变更 (N)`（AC-395）。
- **左树在「分析前」就要能勾选章节**（分析根是「分析**之前**要选的东西」——
  用 `scope-tree` 会死循环：要选章节 → 先分析 → 才能看章节）；
- **页面能载入历史分析**（按 `template_name` 过滤），否则每次打开都是空白页。

**🖥 前台验证（必做，§1.3 三层 — 本节是 T239 实跑后回填的模板）**：

| 层 | 内容 |
|---|---|
| ① e2e 用例 | 本 Task 只建页面骨架，e2e 在 T240 建（`test_match_analysis_ui.py`）；本 Task 的核对走 ② |
| ② 一次性截图核对 | `var/verify_t239_ui.py` → `.screenshots/T239/`（**已实跑，22 项断言全过**） |
| ③ 红线专项 | **R11**（理由 `scrollWidth 716 > clientWidth 240` + 行高 22px）/ **R13**（词汇零出现）/ **R10**（零新增 npm 依赖） |

**② 已核对的具体几处（实测值，作为后续 Task 的模板）**：

| 看什么 | 实测 |
|---|---|
| 顶层 Tab | **9** 个（并列新增新链路 Tab；**T244.5 已改名回「增量分析」**、T244 退役后为 **8** 个） |
| 分析前左树 | 已列**全部 6 章**（不是等分析完才有） |
| 基线快照 | **必须用户选**，不自动取最新 |
| 主表类别 | 只有 **{变更, 受影响}**，无「新增」（AC-394） |
| 判定理由 | `scrollWidth 716 > clientWidth 240`、**行高 22px ≤ 40**（R11） |
| 类别角标 | 点击后勾选数 **6 → 6 不变**（AC-371） |
| 搜索 / 全选 / 反选 / 清空 | 6 → 4 / 6 / 0 / 0 |
| 词汇 | 「评审回写」「评审通过」**零出现**（R13） |

**红线自检**：R3 / R10 / R13。

---

### T240 · 详情抽屉四段 + 异步进度轮询

**前置**：T239 完成。

**产出（逐文件）**：
1. `web/src/pages/MatchTraceDrawer.tsx`（**新建**）
2. `web/src/pages/MatchEntityTable.tsx`（**改**：接上抽屉打开事件）
3. `web/src/pages/MatchAnalysisPanel.tsx`（**改**：进度条 + 轮询）
4. `web/src/pages/matchMeta.ts`（**改**：补纯函数）
5. `tests/e2e/test_match_analysis_ui.py`（**新建**）

**实现要点**：
- 抽屉四段**全部平铺**（不折叠）：**① 判定摘要**（模型 `reasons` 原文 + 护栏改判 / 剔除留痕）、**② 证据**（diff hunks，**降级时显示降级提示**）、**③ 上下文**（候选基线清单 + 需求章节命中段落）、**④ 传导链路**（可读章节名链 + 逐跳置信度，**断链时降级 `章节 #id`**，裸 id 进 `title`）；
- 点击主表判定理由**文字**打开抽屉（**不是**悬浮 Popover）；
- **进度轮询**：`useRef` 存定时器 id，`useEffect` cleanup 里 `clearInterval`（12.9 期红线：保证 React StrictMode 双跑幂等）；
- **轮询返回 404 → 显示「进度不可用」并停止轮询**，**绝不中断正在进行的匹配请求**（12.9 期既有口径）；
- `data-testid`：`match-trace-drawer` / `match-trace-section-{summary|evidence|context|path}` / `match-progress`。

**验证命令**：
```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k match_analysis
```

**实跑核对点**：
- **AC-396**：判定理由**单行省略** + **点击**打开抽屉 + **不出现** Popover 悬浮层；
- **AC-397**：四段**都在**（逐段断言 testid 可见）；
- 降级场景：diff 降级时②段显示降级提示而非空白；
- **进度轮询**：能看到进度条；404 后停止轮询且匹配**仍在后台跑完**。

**🖥 前台验证（必做，§1.3 三层）**：

| 层 | 内容 |
|---|---|
| ① e2e 用例 | `tests/e2e/test_match_analysis_ui.py` **新建**：AC-396（点理由开抽屉 + 无 Popover）/ AC-397（四段逐个可见）/ 降级场景 / 进度 404 后停轮询 |
| ② 一次性截图核对 | `var/verify_t240_ui.py` → `.screenshots/T240/`（**文件名含 AC 编号**） |
| ③ 红线专项 | **R11**（抽屉打开前后主表**行高仍 ≤ 40px**）、**R13**（抽屉内零「评审回写」） |

**前台路径（② 的操作序列）**：

```
登录 admin → 项目详情 → 增量分析 Tab → 点主表某行的「判定理由」文字
  → 抽屉打开（match-trace-drawer）
  → 逐段确认 ①判定摘要 ②证据 ③上下文 ④传导链路 四段都在
  → 切到一条「diff 降级」的行 → ②段显示降级提示（不是空白）
  → 关闭抽屉 → 点【开始分析】→ 进度条出现（match-progress）
  → 截图
```

**② 要看的具体几处**（不是「看起来正常」就过）：

| 看什么 | 判据 |
|---|---|
| 抽屉四段 | `match-trace-section-{summary,evidence,context,path}` **逐个**可见 |
| ②段降级 | 降级行打开后 ②段有**降级提示文案**，**不是空白** |
| ④段链路 | 章节名链**可读**（不是裸 id）；断链时降级 `章节 #id` |
| 判定理由 | 主表行高 **≤ 40px**（R11），抽屉打开后**仍然** ≤ 40px |
| Popover | 点理由后**不出现**悬浮层（`.ant-popover` 零可见） |
| 进度 | 跑分析时进度条可见；404 后**进度不可用**文案出现且匹配**仍在后台跑完** |

**造数登记**：造完立即登记项目 ID / 分析 ID / 用途，并告知用户「这几条是我造的，请勿同时操作」。

**红线自检**：R11 / R13。

---

### T241 · Tab ② 新增实体 / Tab ③ 未命中与丢弃 + 旧页面兼容补丁

**前置**：T240 完成。

**产出（逐文件）**：
1. `web/src/pages/MatchNewDraftPanel.tsx`（**新建**：Tab ②）
2. `web/src/pages/MatchDiscardedPanel.tsx`（**新建**：Tab ③）
3. `web/src/pages/MatchAnalysisPanel.tsx`（**改**：三大 Tab 装配）
4. `web/src/pages/ProjectIncrementalTab.tsx`（**改**：**兼容补丁 —— 2 处过滤**，§2.8 + §6 偏差 #1）
5. `tests/e2e/test_match_analysis_ui.py`（**改**：加 Tab 断言 + 兼容断言）

**实现要点**：
- Tab ② 表尾按钮 = **`采纳并写入基线 (N)`**（调既有 `POST /new-drafts/{id}/adopt`，**不改既有端点**）；草稿列表调既有 `GET /new-drafts?status=pending`；
- Tab ② 行内可编辑草稿名 / 描述 / 归属章节（复用既有 `PATCH /new-drafts/{id}`）；
- Tab ③ 展示：`discarded[]` 的逐条明细（丢弃码 + 目标名 + 原因）；
- 三大 Tab testid：`match-tab-entities` / `match-tab-drafts` / `match-tab-discarded`；
- **旧页面兼容补丁**：`ProjectIncrementalTab.tsx` 拉列表后**过滤掉** `template_name === '增量分析·匹配助手·防呆'` 的记录（后端 `GET /analyses` **零改动**）；
- **模板下拉也要过滤**（§6 偏差 #1）：匹配模板 `增量分析·匹配助手·防呆` 与第一遍模板**同属 `task_type='incremental'`**，而旧下拉只按「不含『第二遍』」过滤 → 匹配模板会漏进旧页面的「发起分析」下拉，用户选它会跑出 `{"conclusions":[]}` 的空分析（旧链路引擎只认 `conclusions` 根结构）。**T241 一并过滤掉**（模板下拉 + 记录列表共 2 处）。

**验证命令**：
```powershell
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k match_analysis
```

**实跑核对点**：
- 三大 Tab 可切换，**testid 各自独立**；
- Tab ② 按钮文案**逐字**是 `采纳并写入基线 (N)`；
- Tab ③ 能看到丢弃码与原因；
- **AC-398**：旧页面的分析记录列表里**看不到**新链路记录，而 `GET /analyses` 的接口响应**仍然含**它（用 API 直查断言）；
- **旧页面的模板下拉里看不到** `增量分析·匹配助手·防呆`（§6 偏差 #1）；
- **`git diff web/src/pages/ProjectIncrementalTab.tsx` 只含两处过滤**（R4）；
- **「评审回写」零出现**（R13）。

**🖥 前台验证（必做，§1.3 三层）**：

| 层 | 内容 |
|---|---|
| ① e2e 用例 | `tests/e2e/test_match_analysis_ui.py` **改**：三大 Tab 切换 + Tab ② 按钮文案逐字 + Tab ③ 丢弃码 + AC-398（旧页面看不到新链路记录）+ 模板下拉过滤 |
| ② 一次性截图核对 | `var/verify_t241_ui.py` → `.screenshots/T241/` |
| ③ 红线专项 | **R14**（`match-apply-btn` 与 `match-adopt-btn` **同时存在**且 testid 不同）、**R4**（`git diff ProjectIncrementalTab.tsx` 只含两处 `filter`）、**R13** |

**前台路径（② 的操作序列）**：

```
登录 admin → 项目详情 → 增量分析 Tab
  → 切到 Tab ②（match-tab-drafts）→ 看到新增实体队列
  → 行内编辑草稿名 / 描述 / 归属章节 → 保存后列表即时刷新
  → 勾选一行 → 点【采纳并写入基线 (N)】→ 提示生效条数 → 草稿状态变「已采纳」
  → 切到 Tab ③（match-tab-discarded）→ 看到逐条丢弃明细（丢弃码 + 目标名 + 原因）
  → 切回 Tab ①（match-tab-entities）→ 【应用变更 (N)】仍在（**两个按钮不合并**，R14）
  → 切到旧「增量分析」Tab → 分析记录列表里看不到新链路记录
  → 旧页面的「模板」下拉 → 看不到 `增量分析·匹配助手·防呆`
  → 截图
```

**② 要看的具体几处**：

| 看什么 | 判据 |
|---|---|
| Tab 切换 | 三个 Tab 的 testid **各自独立**、内容区随之切换 |
| Tab ② 按钮文案 | **逐字**是 `采纳并写入基线 (N)`（不是「采纳」「应用」） |
| Tab ② 行内编辑 | 改名 / 改描述 / 改归属章节后**列表即时刷新**（不刷新页面） |
| 采纳结果 | 提示生效条数；草稿状态变「已采纳」；**基线里出现新实体** |
| Tab ③ | **每条**都有丢弃码 + 目标名 + 原因（不是只有条数） |
| R14 | 主表【应用变更 (N)】与 Tab ②【采纳并写入基线 (N)】**同时可见** |
| 旧页面过滤 | 分析记录列表**看不到**新链路记录；模板下拉**看不到**匹配模板 |

**造数登记**：造完立即登记项目 ID / 草稿 ID / 用途，并告知用户「这几条是我造的，请勿同时操作」。

**红线自检**：R4（只加 2 处过滤）、R13、R14。

---

### T242 · 新链路 e2e 全跑（含固化闭环 + 409 冲突）

**前置**：T241 完成。

**产出（逐文件）**：
1. `tests/e2e/test_match_analysis_ui.py`（**改**：补全断言）
2. `tests/e2e/test_match_solidify_ui.py`（**改**：补全断言）
3. `tests/e2e/support.py`（**改**：**e2e 清理清单加新表** + 新链路造数辅助）

**实现要点**：
- **清理清单必须加新表**（P1-7）：`cleanup_e2e_data` 按外键顺序硬编码表清单 → 在**删 `incremental_analyses` 之前**加一条 `DELETE FROM incremental_match_results WHERE analysis_id IN (...)`。虽然它的 FK 是 CASCADE（会自动级联），但**显式加更稳**（不依赖级联行为）；
- 新链路造数辅助：需要章节 + 基线实体（带 `source_version_id` / `source_chapter_id`）+ 图边 + 快照。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k match
```

**实跑核对点**：
- **AC-368 ~ AC-371**（树 / 全选反选清空 / 搜索 / 类别角标）；
- **AC-394 ~ AC-398**（主表只有两类 / 词汇 / 行高 / 抽屉四段 / 旧页面过滤）；
- 固化全链路：勾选 → 【应用变更 (N)】 → 提示生效条数 → **刷新后标签仍在**（持久化验证）；
- Tab ② 全链路：采纳 → 新实体出现在基线 → 草稿状态 `adopted`；
- **409 冲突**：重复点【应用变更】→ 收到 409 且**页面明确提示「本批未写入任何标签」**；
- **变异测试**（必做）：把断言改成恒真 → 用例**必须变红**（如把"按钮文案是 应用变更"改成"按钮存在"）；
- **必须断言三类清单非空**（防"mock 无 MATCH 分支"的假绿）；
- **造数登记**：造完数据**立即登记**项目 ID / 用户名 / 用途，并告知用户「这几条是我造的，请勿同时操作」。

**🖥 前台验证（必做，§1.3 三层）**：

| 层 | 内容 |
|---|---|
| ① e2e 用例（**本 Task 是 e2e 的收口**） | `test_match_analysis_ui.py` + `test_match_solidify_ui.py` **补全断言**：AC-368~371 / AC-394~398 / 固化全链路 / 409 冲突 |
| ② 一次性截图核对 | `var/verify_t242_ui.py` → `.screenshots/T242/`（**两张固化截图**：应用变更前后、409 提示） |
| ③ 红线专项 | **R11**（行高 + 理由截断）/ **R13**（词汇）/ **R14**（两按钮不合并）/ **R7**（零 `DELETE FROM`） |

**前台路径（② 的操作序列）**：

```
登录 admin → 项目详情 → 增量分析 Tab → 勾选两行 changed/affected
  → 点【应用变更 (2)】→ 提示「已应用 2 条变更」→ **刷新页面** → 标签仍在（持久化）
  → 再点一次【应用变更】→ **409 提示「本批未写入任何标签」** → 截图
  → 切到 Tab ② → 采纳一条草稿 → 基线里出现新实体 → 草稿变「已采纳」→ 截图
  → 切到**旧轨**的「增量分析」Tab（T244 已退役；新链路 Tab 已改用同名）→ 分析记录列表里看不到新链路记录 → 截图
```

**② 要看的具体几处**：

| 看什么 | 判据 |
|---|---|
| 固化生效 | 提示条数正确；**刷新后**标签仍在（不是只在内存里） |
| 409 提示 | 文案**明确说「本批未写入任何标签」**（spec §6.3 逐字），不是通用报错 |
| Tab ② 采纳 | 基线里出现新实体；草稿状态 `adopted`；**可刷新验证** |
| 旧页面过滤 | 分析记录列表**看不到**新链路记录（而 `GET /analyses` 接口仍含它） |
| 三类清单非空 | changed / affected / new **都有行**（防「mock 无 MATCH 分支」的假绿） |

**清场（**本 Task 的重点**）**：`cleanup_e2e_data` 必须加 `DELETE FROM incremental_match_results`
（**在删 `incremental_analyses` 之前**）——`FOREIGN_KEY_CHECKS=0` 下 CASCADE 不生效，
不加就会留孤儿行（**T239 前台验证实测留了 90 行孤儿**）。加完跑一次全量 e2e，
结束后 `SELECT COUNT(*) FROM incremental_match_results` 应为 **0**。

**红线自检**：R5（既有 e2e 零改动）、R11。

---

### T243 · 契约脚本同步 + 全量回归 + 收官总结

**前置**：T242 完成。

**产出（逐文件）**：
1. `scripts/check_frontend_contract.py`（**改**：`EXPECTED_ENDPOINTS` 10 → **16**（T245 补 `run-logs`）；`EXPECTED_PAIRS` 15 → **25**；`PAIRS` 加新 schema 对）
2. `specs/15-incremental-analysis-refactor/收官总结.md`（**新建**）
3. `PROGRESS.md`（**改**：§3 当前冲刺 + §4 环境与验证现状数字）
4. `specs/15-incremental-analysis-refactor/tasks.md`（**改**：填 §5 验证记录 + §6 偏差记录）

> **契约脚本并入本期**（裁决 ⑨）：新链路端点必须进检查范围，否则前后端字段不一致不会被发现。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x = [xml](Get-Content var\pytest-full.xml -Raw)
"tests=" + $x.testsuites.testsuite.tests + " failures=" + $x.testsuites.testsuite.failures + " errors=" + $x.testsuites.testsuite.errors
.\.venv\Scripts\python.exe scripts\run_e2e.py
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_migration.py --table incremental_match_results
.\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**：
- **`check_frontend_contract.py` 通过**（`EXPECTED_ENDPOINTS` 与实际解析数**一致**——§3.7 铁律二：脚本自带期望数量锚点）；
- 后端全量：**failures=0 errors=0**，条数较 2322 **只增不减**；
- e2e 全量：新链路用例全绿；**2 条已知遗留失败仍是那 2 条**（不新增）；
- `npm run build` 零报错；`npm run lint` **不新增 warning**；
- `check_migration.py --table incremental_match_results` **零漂移**；
- `alembic heads` = **`0038`**（T243 执行时为 `0037`；T246 追加迁移 `0038` 后推进到 `0038`）；
- **变异测试**（必做，契约脚本）：把前端某个新接口的字段删掉 → 脚本**必须报红**（§3.7 铁律三）。

**🖥 前台验证（必做，§1.3 三层）**：

| 层 | 内容 |
|---|---|
| ① e2e 用例 | **全量跑** `run_e2e.py`（不带 `-k`）：新链路用例全绿 + **2 条存量红仍是那 2 条**（不新增） |
| ② 一次性截图核对 | `var/verify_t242_ui.py` 复跑一遍（确认收官时页面仍正常）+ `.screenshots/T243/` |
| ③ 红线专项 | **R11 / R13 / R14** + 契约脚本变异测试 |

**② 要看的具体几处**：

| 看什么 | 判据 |
|---|---|
| 存量红 | e2e 全量只有**那 2 条**失败（`ac_33_34_archived` / `ac_31_lifecycle`），**不新增** |
| 契约脚本 | `EXPECTED_ENDPOINTS` 从 10 → **16**（新链路分析端点 + T245 的 `run-logs` 进检查范围）、`EXPECTED_PAIRS` 15 → **25**，脚本**报绿** |
| 契约变异测试 | 删掉前端某个新接口的字段 → 脚本**必须报红**（§3.7 铁律三） |
| 页面 | 复跑截图确认收官时新页面**仍能打开、仍能跑通** |
| 迁移 | `alembic heads` = `0038`（`0037` 由 T230 建、`0038` 由 T246 建）；`check_migration.py --table incremental_match_results` 零漂移 |

> **收官总结**（`specs/15-incremental-analysis-refactor/收官总结.md`）里要**附上前台核对结论**
> ——与 `specs/前台核对记录.md` 的既有格式一致（AC 逐条 + 通过/未覆盖）。

**红线自检**：全部 20 条。

---

### T244 · 旧轨退役（独立提交，独立 Review）

**前置**：T243 完成，**且用户单独确认**。

**产出（逐文件）**：
1. 删除 `web/src/pages/ProjectIncrementalDrawer.tsx`
2. 删除 `web/src/pages/IncrementalImpactPanel.tsx`
3. 删除 `web/src/pages/ImpactEntityTable.tsx`
4. 删除 `web/src/pages/ImpactChapterTree.tsx`
5. 删除 `web/src/pages/ImpactTraceDrawer.tsx`

> **本 Task 会超过 5 个文件**——按 `验证约定` §2 第 5 条，**必须拆成两个 Task**（T244.1 删 3 个 / T244.2 删 2 个 + 迁移 e2e）。
> **拆分在实施时确定，并记入 §6 偏差。**

**拆分方案（实施时确定，见 §6 偏差 #52）**——实际拆成 **4 步**，每步 ≤ 5 文件：

| 步 | 内容 | 文件数 | 验证口径 |
|---|---|---|---|
| **T244.1** | 旧入口下线（`ProjectDetailPage` 摘掉「增量分析」Tab）+ 删 3 个旧组件 | 4 | `npm run build` 零 TS 报错 |
| **T244.2** | 删剩余 5 个旧组件（3 个波及组件 + 第二遍 + 产出段） | 5 | `npm run build` 零 TS 报错 + 死代码 grep |
| **T244.3** | 补齐**功能无丢失**的两处缺口（草稿「丢弃」入口 + `incrementalMeta` 清理） | ≤ 5 | build + lint + e2e |
| **T244.4** | e2e 迁移（helper 上移 + 旧用例改写 + Tab 名单同步）+ 全量验证 | ≤ 5 | 全量 e2e + 截图对照 |
| **T244.5** | **顶层 Tab 名回归「增量分析」**（`精准比对` → `增量分析`）+ 连带改判据（§6 偏差 #57） | ≤ 5 | 全量 e2e + 截图对照 + build/lint |

> **为什么多出第 5 步**：T244.4 完成后复核发现，**顶层 Tab 名「精准比对」是
> T239.3 实现时自起的名字，规格从未定过**。双轨制只是**过渡期手段**，
> 过渡期结束、新链路成为唯一入口后，入口名**必须回归「增量分析」**
> （详见 §6 偏差 #57）。本步**只改 1 处生产代码**（`ProjectDetailPage` 的 `label`），
> 其余全是 e2e 断言与文档的同步。

> **为什么比原计划的 2 步更细**：实施时发现旧轨**不止 5 个文件**——
> `IncrementalSecondPass` / `IncrementalApply` / `NewDraftPanel` / `ChapterPicker`
> 这 4 个文件在删掉 5 个主组件后**全部变成孤儿**（零 import），
> 且 `NewDraftPanel` 承载的**草稿「丢弃」能力**在 Tab ② 里**没有对应物**——
> 直接删掉就是**功能丢失**（违反本 Task 的核心判据）。
> 故拆成 4 步，且把「补齐功能缺口」单独成步。

**迁移内容**：
- `web/src/pages/ProjectIncrementalTab.tsx`：旧入口下线（新入口已在 `ProjectDetailPage.tsx` 并列）；
- `tests/e2e/` 下依赖旧组件的 e2e：**迁移到新链路**（或删除已无对应功能的用例）；
- `web/src/pages/incrementalMeta.tsx` 里旧轨专用的映射表：随旧组件一起清理（**仍在用的保留**）。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
.\.venv\Scripts\python.exe scripts\run_e2e.py
cd web; npm run build; npm run lint; cd ..
```

**实跑核对点**：
- 旧组件的 testid 在新链路里**没有对应物**（已确认迁移）；
- e2e 全量条数**不减少**（旧用例已迁移，不是删除）；
- 后端**零改动**（本 Task 只动前端 + e2e）。

> **本 Task 是唯一的例外**：它会破坏既有 e2e 断言，属**预期**（旧轨下线）。所有断言改动**必须逐条说明原因**，不得静默删用例。

**🖥 前台验证（必做，§1.3 三层）**：

| 层 | 内容 |
|---|---|
| ① e2e 用例 | **全量跑** `run_e2e.py`：迁移后的用例全绿；**条数不减少**（旧用例已迁移，不是删除） |
| ② 一次性截图核对 | `var/verify_t244_ui.py` → `.screenshots/T244/`（**退役前 / 退役后对照**） |
| ③ 红线专项 | **R3 解除**（旧组件删除）、**R13**、**R14**；确认**没有功能丢失** |

**前台路径（② 的操作序列）**：

```
【退役前】登录 admin → 项目详情 → 旧「增量分析」Tab
  → 截图（记录退役前旧入口长什么样）
【退役后】登录 admin → 项目详情
  → 顶层 Tab 从 9 → 8，**「增量分析」仍在**（新链路沿用同名，见 §6 偏差 #57）→ 截图
  → 进「增量分析」→ 逐条核对：旧轨的每个能力在新链路**都有对应入口**
      · 分析记录列表 → 新一代「分析记录」/ 自动载入最近一次
      · 结论表 → 主表（changed/affected）
      · 变更波及分析 → 主表传导链路（只读，抽屉④段）
      · 草稿区 → Tab ②
      · 评审回写 → 【应用变更】
      · 结清 → 基线管理页「增量变更结清」卡片（本页面不放结清入口）
  → 截图对照表（旧入口 → 新入口）
```

**② 要看的具体几处**：

| 看什么 | 判据 |
|---|---|
| 旧入口消失 | 顶层 Tab 从 **9 个变 8 个**；「增量分析」Tab **恰好 1 个**（旧轨下线后新链路**沿用同名**，§6 偏差 #57） |
| 新入口可用 | 「增量分析」Tab 能打开、能跑通全链路（不是只剩空壳） |
| **功能无丢失** | 旧轨 6 项能力（见上）在新链路**逐条有对应入口**——这是本 Task 的核心判据 |
| 失效 testid 清理 | 前端 `grep` 旧 testid（`incremental-analysis-table` 等）**零命中**（除迁移后的新组件） |
| 死代码清理 | 旧组件的 import / 路由引用**零残留** |

> ⚠️ **「功能无丢失」是硬判据**：退役不是「删掉就算完」——必须**逐条**证明
> 旧轨的每个能力在新链路都有对应入口。**做不到的功能不许静默删除**，
> 要么在新链路补上，要么在收官总结里**显式登记为已知缺失并说明原因**。

**造数登记**：造完立即登记项目 ID / 用途，并告知用户「这几条是我造的，请勿同时操作」。

**红线自检**：R3（解除）/ R13 / R14。

---

### T245 · 运行留痕补全 + 三处交互做真（收官后追加）

**前置**：T244 完成（新链路已是唯一入口）。**与 T246 同一个提交**（见本 Task 末的说明）。

**用户原话（归纳）**：① 【查看运行留痕】是**死按钮**——点了没反应，后端也没有读接口；② 「⋯ 更多」把高频动作藏进二级菜单，要**彻底干掉**；③ 异步进度是**假的**——跑完必须手动 F5 才看到结果；④ 左侧章节树太长，要**自己滚**，不要拖着整页滚。

**产出（逐文件）**：

| 文件 | 动作 | 说明 |
|---|---|---|
| `app/incremental/service.py` | **改** | ① 新增 `list_match_run_logs`（查 `LLMRunLog`，先 `load_analysis` 校验归属，按 id 倒序分页）；② `execute_match_run(..., finish_progress_on_success=True)` 新增该参数 |
| `app/incremental/match_router.py` | **改** | 新增 `GET /analyses/{analysis_id}/run-logs`（`response_model=MatchRunLogPageOut`，成员可读） |
| `app/incremental/schemas.py` | **改** | `MatchRunLogOut`（11 字段）+ `MatchRunLogPageOut`（**字段直写**，不继承 `Page[...]`） |
| `web/src/pages/MatchAnalysisPanel.tsx` | **改** | 删 `Dropdown` / `moreItems` → **三按钮平铺**；`MatchProgressLog` 替换原进度文案；`loadAnalysisWithRetry`；404 → 「初始化中」继续轮询 |
| `web/src/pages/MatchProgressLog.tsx` | **新建** | 实时滚动进度面板（**只滚自己**，`maxHeight: 220`） |
| `web/src/pages/MatchRunLogDrawer.tsx` | **新建** | 运行留痕抽屉（Table：任务类型 / 模型配置 / 调用次数 / 耗时 / 状态 / 错误） |
| `web/src/pages/MatchChapterTree.tsx` | **改** | 树容器 `maxHeight: calc(100vh - 320px)` + `overflowY: auto`（`data-testid="match-tree-scroll"`） |
| `web/src/api/index.ts` | **改** | `MatchRunLog` / `MatchRunLogPage` / `fetchMatchRunLogs` |
| `scripts/check_frontend_contract.py` | **改** | `EXPECTED_ENDPOINTS` 15 → **16**、`EXPECTED_PAIRS` 23 → **25**；`_MATCH_ANALYSIS_PATH` 加 `run-logs` |
| `tests/incremental/test_match_run_logs_api.py` | **新建** | 8 条：归属过滤 / 空列表非 404 / 仅返回本分析 / 失败行带错误 / 成员可读 / 非成员 403 / 跨项目 404 / 无密钥泄露 |

**「假进度 + 手动 F5」的真因与修法（本 Task 最关键的一处）**：

| 环节 | 现状（缺陷） | 修法 |
|---|---|---|
| 进度终态 | 在**事务提交之前**写入 `succeeded` | `run_scope_match_async` 传 `finish_progress_on_success=False`，在 `session_scope` **提交之后**才 `_finish_match_progress(STATUS_SUCCEEDED)` |
| 前端拉结果 | 一看到 `succeeded` 就拉一次，读到**上一轮旧数据** | `loadAnalysisWithRetry(analysisId, expectedEntityCount)`：按实体数比对重试（5 次 × 400ms） |
| 轮询遇 404 | 直接停轮询 + 抛红字 | 404 → `progressInitializing=true` 且 **return 继续轮询**；连续 3 次失败才放弃（`pollFailureRef`） |

**验收要点（不新增 AC，逐条可断言）**：

1. 顶部**恰好三个按钮**平铺（`match-create-btn` / `match-export-btn` / `match-run-log-btn`），`match-more-btn` **零命中**；
2. 分析运行中按钮 `disabled`；进度面板日志**逐行递增**（1 → N），文案「第 N/M 个实体 · 名称」；
3. 轮询 404 时显示「正在初始化任务，进度稍后出现…」并**继续轮询**，**不抛红字**；
4. 终态后结果**自动出现**（不按 F5）；`match-results` 与 `scope-tree` 都刷新到本轮数据；
5. 进度面板**只滚自己**——页面滚动位置不变（绝不用 `scrollIntoView`）；
6. 左树固定高度独立滚动，章节多时页面不出现长滚动条；
7. 运行留痕抽屉：一条留痕的 `call_count` = 本轮实体数、`latency_ms` 可见；空列表显示「暂无留痕」而不是报错。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_match_run_logs_api.py -v
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
cd web; npm run build; npm run lint; cd ..
```

**实跑核对点**：
- 契约脚本 **16 端点 / 25 对**报绿；**变异测试 4 处**全部先红后绿（删 `call_count` / 路径写错 / 后端加多余字段 / 删 `NewDraft.parent_module_name`）；
- 真实文档端到端：PDF 基线 29 章 → 80 候选 → 14 模块 / 29 功能 / 37 功能点；目标 DOCX **71 个实体**，日志 **1 → 71** 逐行递增，**终态后未按 F5 即出结果**；运行留痕 **1 条**（71 次调用 / 184953ms）；
- `npm run lint` **33 warnings / 0 errors**（= T244 后的基线，零新增）。

**🖥 前台验证（§1.3 三层）**：① e2e 全量（新链路用例全绿、2 条存量红仍是那 2 条）；② 截图 `.screenshots/T245/`（三按钮 / 进度滚动 / 留痕抽屉 / 左树滚动）；③ 红线专项 R11 / R13 / R14 + **契约变异**。

**红线自检**：R2（既有端点零改动）/ R3（不恢复旧组件）/ R10 / R13 / R14。

---

### T246 · 新增实体「按模块名采纳」（收官后追加）

**前置**：T245 完成（同一提交）。

**用户原话（归纳）**：「在【新增实体】Tab 采纳新增功能时，**所属模块下拉只能选基线里已有的模块**。如果是全新模块里的新功能，或者 AI 没有正确映射到已有模块，用户根本没法选！——允许输入全新模块名；后端采纳时要自动创建同名 `baseline_modules` 再挂载；AI 判断属于全新模块时应**留空**让用户填，**而不是硬凑旧模块**。」

**产出（逐文件）**：

| 文件 | 动作 | 说明 |
|---|---|---|
| `migrations/versions/0038_match_target_module_name.py` | **新建** | `incremental_match_results.target_module_name` + `baseline_new_drafts.parent_module_name`（均 `VARCHAR(128) NULL`，无外键，带中文注释） |
| `app/models/incremental.py` / `app/models/baseline_new_drafts.py` | **改** | 各加一个 `Mapped[str \| None]` 列（既有列零改动） |
| `app/baselines/constants.py` | **改** | 新增 `MODULE_NAME_MAX_LENGTH = 128`（单一出处，matcher 与 new_drafts 都从这里导） |
| `app/incremental/matcher.py` | **改** | `MatchOutcome.target_module_name` + `_as_module_name()`（空白归一 / 超长丢弃 / 非字符串→None）；**只有 `category='new'` 才带** |
| `app/incremental/match_prompt.py` | **改** | 输出契约加 `target_module_name`，并写明「基线里没有对应模块时**必须给 null**，不许硬凑旧模块」 |
| `app/baselines/new_drafts.py` | **改** | 新增 `_resolve_or_create_module`（同名活跃 → 复用；无 → 自动新建 `source_type='document_derived'`；已归档 → 抛 `AdoptTargetInvalid`）；`_adopt_function(parent_module_name=...)`；`adopt_draft` / `create_draft` / `list_drafts` 全链路透传；审计加 `parent_module_id` / `created_module_id` / `created_module_name` |
| `app/incremental/impact_router.py` | **改** | `adopt_new_draft` 透传 `parent_module_name`；两处 `NewDraftOut` 构造带上该字段 |
| `app/incremental/service.py` | **改** | `materialize_new_drafts` 把结果行的 `target_module_name` 写进草稿的 `parent_module_name` |
| `app/incremental/schemas.py` | **改** | `NewDraftOut` / `NewDraftAdoptIn` 各加 `parent_module_name: str \| None` |
| `web/src/pages/MatchNewDraftPanel.tsx` | **改** | 「所属模块」`Select` 改 `showSearch` + `onSearch`，支持敲入全新名字；候选里新名字标「（将新建）」（`new:<name>` 编码，同名只列一次） |
| `web/src/api/index.ts` | **改** | `NewDraft.parent_module_name`；`adoptNewDraft` body 加 `parent_module_name` |
| `tests/baselines/test_new_drafts_adopt_by_name.py` | **新建** | 11 条：新模块自动创建 / 同名复用 / 空白归一 / 归档拒 / 重名冲突（并验无孤儿模块）/ 父级缺失 400 / 空白模块名 400 / 审计留痕（新建 vs 复用）/ 草稿带名 / 草稿留空 |
| `tests/incremental/test_matcher_guards.py` | **改** | +6 条：`target_module_name` 保留 / 缺失为 None / 显式 null / 空白 / `changed` 类忽略 / 超长丢弃 |

**业务规则（与 spec §5.7 逐条对齐）**：

| 入参 / 状态 | 行为 |
|---|---|
| `parent_id` 有值 | 原逻辑（**优先**） |
| `parent_module_name` 同名**活跃**模块存在 | **复用**，不新建 |
| `parent_module_name` 无同名模块 | **自动新建**后挂载 |
| 同名模块**已归档** | **400 `ADOPT_TARGET_INVALID`**（不新建，避免两个同名模块） |
| 两者都空（function） | **400 `ADOPT_TARGET_INVALID`** |
| 空白 / 超 128 字 | **400 `ADOPT_TARGET_INVALID`** |

**验收要点（不新增 AC）**：

1. 前端可敲入全新模块名，下拉出现「XXX（将新建）」项；
2. 采纳后 `baseline_modules` 出现同名活跃模块（`source_type='document_derived'`），功能挂在其下，审计 `after_data` 含 `created_module_id`；
3. 同名活跃模块**复用**（模块总数不增，审计只有 `parent_module_id`）；
4. 同名**归档**模块 → 400 且**不新建**；
5. 模型判「新增」而在基线里找不到模块时 → 结果行与草稿的模块名**都为空**，前端留空待填，**不硬凑旧模块**；
6. 既有 `parent_id` 路径**零回归**；两个固化通道仍是独立端点（R14）。

**验证命令**：
```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_new_drafts_adopt_by_name.py -v
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_matcher_guards.py -v
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
```

**实跑核对点**：
- 迁移 `0038` 在测试库 / 干净库都 `upgrade head`（否则报 `Unknown column 'parent_module_name'`）；
- 按模块名采纳 **4 条路径全过**：新模块自动建（实测 id=22394）、同名复用、归档拒（400）、前端输入新建（实测 id=22395）；
- **前端截图**：`.screenshots/T246/01-typed-new-module.png`（下拉可见「前端输入模块-xxx（将新建）」）；
- 契约脚本仍 **16 端点 / 25 对**报绿（`NewDraftOut ↔ NewDraft` 多了 `parent_module_name`）。

**红线自检**：R8（标签写入仍只走 `adopt_draft`）/ R14 / R17（400 复用 `ADOPT_TARGET_INVALID`，零新增错误码）。

> **为什么 T245 与 T246 合并为一个提交**：两者共用 `app/incremental/schemas.py`、`service.py`、`web/src/api/index.ts`、`scripts/check_frontend_contract.py` 四个文件，且契约脚本的**期望数量**必须一次改到位（16 / 25）——按 Task 拆 hunk 会产出**编译不过的中间提交**（前端契约与后端字段对不上）。文档仍按两个 Task 记录，提交信息里两个都写。

---

## 3. 任务依赖

```
T229（三件套）
  ↓
T230（迁移 0037 + 扩 CHECK + 播种模板）
  ↓
  ├── T231（text_diff）──┐
  │                      ├──► T235（anchor + 服务层 + 建记录端点）
  ├── T232（反向遍历 + match_config）┤        ↓
  │                      │             T236（异步 scope-run + 进度）
  ├── T233（Prompt + mock 分支）──┤        ↓
  │                      │        T237（固化① 应用变更）
  └── T234（matcher + L2 护栏）─┘        ↓
                                   T238（固化② 采纳）
                                        ↓
                                   T239（页面骨架）
                                     ↓
                                   T240（详情抽屉 + 进度轮询）
                                     ↓
                                   T241（Tab②/Tab③ + 旧页面兼容补丁）
                                     ↓
                                   T242（e2e 全跑）
                                     ↓
                                   T243（契约脚本 + 全量 + 收官）
                                     ↓
                                   T244（旧轨退役 · 需用户单独确认）
                                     ↓
                                   T245（运行留痕 + 三处交互做真）
                                     ↓
                                   T246（新增实体按模块名采纳 · 迁移 0038）
```

**可并行**：T231 / T232 / T233 互不依赖（都只依赖 T230 的迁移），可并行推进。
**不可并行**：T234 依赖 T233；T235 依赖 T231~T234；其余严格串行。

---

## 4. 红线自检清单（逐 Task 勾）

| # | 红线 | 怎么验 | 覆盖任务 |
|---|---|---|---|
| 1 | 既有 4 张增量结果表零改动 | `git diff --stat app/models/incremental.py` 只含新增模型定义 | T230 ~ T244 |
| 2 | 既有 22 个增量端点零改动 | `git diff app/incremental/{router,impact_router,links_router}.py` 无实质变更 | T235 ~ T244 |
| 3 | 旧前端组件零改动 | `git diff --stat web/src/pages/{ProjectIncrementalDrawer,IncrementalImpactPanel,ImpactEntityTable,ImpactChapterTree,ImpactTraceDrawer}.tsx` 为空 | T239 ~ T243（**T244 例外**） |
| 4 | `ProjectIncrementalTab.tsx` 只加 2 处过滤（记录列表 + 模板下拉） | `git diff` 只含两处 `filter`（§6 偏差 #1） | T241 |
| 5 | 既有测试零改动 | `git diff --stat tests/` 只应出现新建文件（契约脚本除外） | T231 ~ T243（**T244 例外**） |
| 5b | **例外**：并列新增顶层 Tab → 5 个既有 e2e 的「顶层 Tab 清单 + 末位下标」**允许同步更新**（§6 偏差 #30） | `git diff tests/e2e/` 只含 `TAB_NAMES` / `TAB_ANCHORS` 加一项与 `nth(...)` 下标跟着清单长度走；**断言意图不变** | **T239** |
| 6 | `graph_walk` 既有语义不变 | 既有单测全绿 + 新增反向测试不改既有断言 | T232 ~ T244 |
| 7 | 不物理删除任何行 | `git diff` 中不出现 `DELETE FROM` | 全部 |
| 8 | 标签写入只有一条通道 | 不直接写 `baseline_labels`，只调 `apply.write_labels` / `adopt_draft` | T237 / T238 |
| 9 | 访客 403 与结清限管理员口径不变 | 权限校验复用 `permissions`，单测断言 | T235 ~ T238 |
| 10 | 零新增 npm 依赖 | `git diff web/package.json` 为空 | T239 ~ T244 |
| 11 | 判定理由不撑行高 | e2e 断言行高 ≤ 40px 且 `scrollWidth > clientWidth` | T239 / T240 / T242 |
| 12 | 图扩散可复现 | 分析记录绑 `target_graph_snapshot_id`，缺失走降级并写 `stats` | T235 |
| 13 | 每个 Task 改动文件数 ≤ 5 | `git diff --stat` 逐提交核对 | 全部（**T244 需拆分**） |
| 14 | 「评审回写」词汇零残留 | `grep -rn` 在新代码**零命中**（只查新代码） | T233 ~ T244 |
| 15 | 两个固化按钮不合并 | 两按钮同时存在、testid 不同；两个独立端点 | T237 / T238 / T239 / T241 |
| 16 | **上游跳数硬上限 2** | 单测断言 `0→1` / `1→1` / `2→2` / `99→2` / `-1→1` | T232 |
| 17 | **超长文本禁止字符级 diff** | 单测断言 2500 字走段级降级、`degraded=true`、**不调 `SequenceMatcher`** | T231 |
| 18 | 409 不新增错误码 | `git diff app/common/errors.py` 为空 | T237 / T238 |
| 19 | **`llm_run_logs` CHECK 已扩** | 迁移往返后 `SHOW CREATE TABLE` 含 `incremental_match` | T230 |
| 20 | **`MockProvider` 既有分支未动** | `git diff app/llm/mock.py` 只含新增常量与 `elif` | T233 |
| 21 | **新增行 `impact_level='none'` 入库且 UI 显示 `—`** | 单测断言入库值为 `none`；e2e 断言显示 `—` | T234 / T239 |
| 22 | **实体按名去重（唯一键不含 `root_chapter_id`）** | 单测：同实体在两章出现 → 只落一行 | T230 / T234 |
| 23 | **低置信阈值由后端下发** | 响应带 `low_confidence_threshold`；前端不硬编码 0.70 | T236 / T239 |
| 24 | **新链路端点与 schema 进契约检查范围** | `check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS` = **16**、`EXPECTED_PAIRS` = **25**，脚本报绿；**变异测试**：删前端字段 / 改前端路径 / 加后端字段 → 三种都必须报红 | T243 / T245 |
| 25 | **409 提示逐字含「本批未写入任何标签」** | e2e 断言页面提示**完整逐字**匹配 spec §6.3；**变异**：改走通用报错分支 → 必须报红 | T242 |
| 26 | **固化是整批原子（不是部分成功）** | e2e 同批勾「1 条冲突 + 1 条不冲突」→ 409 后**两条都没写进去**；**变异**：改成逐条独立提交 → 必须报红 | T242 |

---

## 5. 验证记录

> 做完一个 Task 填一行。**命令 + 真实数字**，不写"应该没问题"。
>
> **T240 起，每行必须含「前台」部分**（§1.3 三层）：① e2e 用例结果 ② 一次性截图核对
> （路径 + 逐张看过的结论）③ 红线专项（R11 / R13 / R14 等）的实测值。
> 只写「e2e 通过」不算——**必须写清截图落哪、看了哪几处、看到了什么**。
>
> ⚠️ **本表是历史记录，不回改**——T234 那行的「AC-378 强制改判」是**当时**的
> 实跑结果，**已被 15.5 hotfix 推翻**（约束词护栏降级为「仅提示」）。
> **现行口径见 spec.md §3.2.2 与 15.5 期 tasks.md §6「15.5 hotfix」。**
> 历史记录照旧保留——**它证明的是「当时确实这么实现、这么验证过」**。

| Task | 命令 | 真实结果 | 日期 |
|---|---|---|---|
| T229 | 人工 Review | 三件套 V3.0 终审通过（九项裁决定稿） | 2026-12-11 |
| T230 | `check_migrations.py` + 迁移往返 + `check_migration.py` + 全量 pytest + e2e | **静态**：0 ERROR / 17 WARN（全是历史迁移的，0037 未新增）；**往返**：clean 库 up → down → up 干净，e2e 库带残留数据 down → up 也干净；**结构**：`--table incremental_match_results` + `--column incremental_analyses.root_chapter_ids` **零漂移**；**DB 断言**：CHECK 含 `incremental_match`、模板恰好 1 行 active 且含 L1 规范全文、新表 17 列齐备（列注释全有）、唯一键 = `(analysis_id, entity_type, entity_name, status)` 且实测同实体重复插入撞 **1062**、4 条 CHECK + 2 个 FK（analysis 为 CASCADE、draft_id 无 FK）齐备；**全量**：2328 passed / 111 deselected / 0 failures / 0 errors（基线 2322 → **+6**，只增不减） | 2026-12-11 |
| T231 | `pytest tests/incremental/test_text_diff.py -v` | **35 passed**（0.92s）；**AC-385**：短文本出行级 hunks（`+行`/`-行`/上下文行齐备）、`degraded=False`、恰好等于阈值不降级、超 1 字降级；**AC-386**：超 2000 字降级为段落比对、`degraded_reason='text_too_long'`、**降级路径经 monkeypatch 证明未调用 `SequenceMatcher`**、降级后仍产出结论、段级计数口径正确；**确定性**：同输入两次结果逐字节相同；**增量模块全量**：893 passed；**变异测试 2 处**：① 阈值 2000→999999 → **9 条变红**（7 条 `test_ac_386_*` + 常量字面量断言）；② 在降级路径里插入 `SequenceMatcher` 调用 → **3 条 `test_ac_386_*_never_calls_sequence_matcher` 变红**；两处恢复后转绿。**红线自检**：**R16 通过**——全模块 `SequenceMatcher` 只有 1 处真实调用（`text_diff.py:290`，行级 LCS 路径），降级路径零调用（3 条 `never_calls_sequence_matcher` 用例守护，复跑 `-k ac_386` **8 passed**）；**R7 通过**——本提交 `git show --unified=0` 中**零新增 `DELETE FROM`** | 2026-12-11 |
| T232 | `pytest tests/incremental/test_graph_reverse.py -v` | **34 passed**（0.59s）；**AC-381**：A←B←C 图里以 A 为根上游命中 B(1 跳)/C(2 跳)，跳数取自 `WalkPath.hops`，且同组边正向从 A 出发**无路径**（方向未搞反）；**AC-382**：钳制 `0→1`/`1→1`/`2→2`/`99→2`/`-1→1`，垃圾输入不抛异常，硬上限就是 2（不是 `graph_walk` 的 5）；**AC-383**：0.3 上游路径 `paths` 为空、0.6 保留、`0.8×0.5=0.40` 连乘后丢弃、阈值取 `max(base,0.50)`；**AC-384**：60 个引用方截断到 50 且 `truncated=True`、恰好 50 不截断、保留跳数更近的；**过滤口径等价**：反向表与正向表筛出**镜像等价**边集（4 条边含 2 条应过滤）；**读侧兜底**：缺失/非法回落默认、越界钳制、`diff_text_limit` 越下限按 500；**回归**：既有 `graph_walk` + `second_pass_equivalence` + `impact_entities` 共 **117 passed**。**变异测试**：`MAX_UPSTREAM_HOPS` 2→5 → **4 条变红**（含参数化 `99→2`、`test_ac_382_hard_ceiling_is_two_not_five`、读侧越界用例），恢复后 34 passed 转绿。**后端全量**：2397 passed / 111 deselected / **0 failures / 0 errors**（T231 的 2363 → **+34**，正好等于新增用例数）。**红线自检**：**R6 通过**——`graph_walk.py` diff **0 删除行**（67 insertions），既有 `test_graph_walk.py` **0 diff**；**R15 通过**——`MAX_UPSTREAM_HOPS = 2`，5 组边界值逐一断言 | 2026-12-11 |
| T233 | `pytest tests/incremental/test_match_prompt.py -v` + `pytest tests/llm/ -v` | **53 passed**（1.26s）+ **234 passed**（34.83s）；**装配**：以 `[MATCH_USER]` 开头、三段标题（`## 新需求实体` → `## 候选基线功能列表` → `## 输出要求`）顺序固定且各出现 1 次、`## 输出要求` 在**末尾**；实体段 5 字段齐备，无 diff 摘要时整行不出现、无摘录显示 `（无）`、无章节标题降级 `章节 #id`；候选行含名称 / 描述 / 所属功能 / 所属模块 / 溯源章节 / **入口类：是·否** / **运维侧词：是·否**，空候选出占位 `- （无候选基线）`；**词表**：约束词 9 条 / 运维侧词 7 条 / 入口词 4 条逐条参数化命中，`SESSION` 大小写不敏感，描述里提「页面」不判入口，运维词可只出现在描述里，正常业务候选（账号密码登录）不误标；**确定性**：同输入两次逐字节相同、倒序输入与正序**逐字节相同**（排序键 `(target_type, target_id)`）；**截断**：描述 200 字 + `…`（实测 201）、摘录 500 字 + `…`、多行空白压平成单空格；**Mock**：`[MATCH_SYSTEM]` → `match=null` / `has_history=false` / `impact_level=none` / `confidence=0.5` / `reasons=["mock 默认结果"]`，`queue` 优先于分支，既有 6 个分支默认响应**逐字节不变**，未知前缀仍回落 `{"conclusions": []}`；**变异测试 4 处**：① 前缀改 `[MATCH_SYSTEM_X]` + ② 删掉 `mock.py` 的 `elif` → **3 条变红**；③ 段顺序改成「实体 → 输出要求 → 候选」→ **2 条变红**；④ 删运维词「漏洞」→ **首版仅 6 passed 全绿（假绿：参数化取自被测常量，删词=删证据）**，改为测试内自包含 oracle + `test_word_lists_are_exact` 后复验 → **2 条变红**；4 处恢复后 53 / 234 转绿。**后端全量**：**2450 passed / 111 deselected / 0 failures / 0 errors**（T232 的 2397 → **+53**，等于新增用例数）。**红线自检**：**R19 通过**——`git diff --numstat app/llm/mock.py` = **25 insertions / 0 deletions**，既有 6 个 `elif`、既有常量、既有 docstring 段落逐字未动（只追加了第八套说明与 `__all__` 两项）；**R13 通过**——`评审回写` 在新代码（`match_prompt.py` / `test_match_prompt.py`）**零命中** | 2026-12-11 |
| T234 | `pytest tests/incremental/test_matcher_guards.py -v` | **45 passed**（1.14s）；**三分类**：`modify→changed`（目标 id + `reasons` 原样）、`depend→affected`、`null→new`（目标置空、`impact_level` 恒 `none`，模型给 `high` 也被压回 `none`）；**三条硬丢弃**（三段式断言 + 码字面量）：越界 `999` 丢弃且合法 `12` 不误报、`reasons=[]` 丢弃、`impact_level=none` 自相矛盾丢弃；**判定顺序**：同时命中「越界 + 无理由」报越界、同时命中「自相矛盾 + 无理由」报自相矛盾；**AC-378**：`登录失败次数限制` 被模型判 null → 强制 `changed` + `guard_note='forced_modify_by_constraint_keyword'`、目标落在真实候选上、`impact=none` 抬到 `low`；候选为空时不硬造目标（按越界丢）；无约束词实体 null 仍是 `new`；**AC-379**：运维侧候选（数据库账号口令）剔除且留痕、业务候选保留；需求实体自身是运维侧时**不剔除**；**AC-380**：入口类候选（收藏夹入口）在存在功能候选时剔除、功能候选保留；全为入口类时保留；**低置信**：0.69 标 `MATCH_LOW_CONFIDENCE`（不丢弃）、0.70 不标（`<` 边界）、与强制改判留痕共存为 `forced…;MATCH_LOW_CONFIDENCE`、`confidence=1.8` 判坏输出；**实体抽取**：剥 `## 2.1` / `1.` / `-` / `（2）` / `三、`、短行跳过、跨章同名只留首现章（`root_chapter_id`）；**候选装配（DB）**：结构化三字段优先于 description、溯源章节查不到降级 `章节 #id`、功能点带所属功能 + 模块、入口 / 运维标记打上、排序确定；**编排**：Mock 默认 null → 全 `new`（F20 回归防线）、queue modify → `changed`、坏 JSON 只丢该条其余继续、101 实体截断到 100 且 `match_entity_truncated=True`（实调 100 次）、stats 三类计数正确、`LLMRunLog` 落 `task_type='incremental_match'` 且 `call_count=1`、进度回调 `(1,3)(2,3)(3,3)`、运维侧候选在**调模型前**就被剔除（Prompt 里不出现）；**增量模块全量**：**1025 passed / 0 failures**；**变异测试 5 处**：① 去掉约束词改判 → `test_ac_378_constraint_entity_forced_to_changed` 红；② 去掉运维侧剔除 → `test_ac_379_ops_candidate_removed` 红；③ 去掉入口类剔除 → `test_ac_380_entry_candidate_downgraded` 红；④ 去掉越界判定 → `test_ac_375_out_of_candidates_discarded` 红；⑤ 去掉无理由判定 → `test_ac_376_no_reason_discarded` 红；五处恢复后 **45 passed** 转绿。**后端全量**：**2495 passed / 111 deselected / 0 failures / 0 errors**（T233 的 2450 → **+45**，等于新增用例数）。**红线自检**：**R8 通过**——`matcher.py` 零 DB 写入（不出现 `baseline_labels` / INSERT，落库归 T236）；**R13 通过**——新代码「评审回写」零命中；**R17 通过**——`git diff app/common/errors.py` 为空（丢弃码是 `discarded[]` 明细码，不进错误码表）；**R5 通过**——`git status` 只有 3 个新建文件，既有 `tests/` 零 diff；**R7 通过**——新代码零 `DELETE FROM` | 2026-12-11 |
| T235 | `pytest tests/incremental/test_match_api.py -v` + `pytest tests/incremental/test_anchor.py -v` | **32 passed**（8.80s，anchor 13 + api 19）；**T235.1 anchor**：**AC-387**——基线实体无溯源列 → `diff_source='unavailable'` + 原因 `no_source_version`、**仍然进候选清单**（长度不变）；三种原因分开标（`no_source_version` / `no_source_chapter` / `baseline_chapter_missing`）；**多版本语义**——功能来自 v1、功能点来自 v2 **各找各的**（实测取到 v1 与 v2 两版不同正文）；**脏数据防假证据**——溯源列版本与章节不匹配 → 判定位不到；diff 证据段：定位得到有 hunks + summary，定位不到**零 hunks**；超长文本走降级（`degraded=True`）；**T235.3 建记录端点**：`status='succeeded'`、`root_chapter_ids` 按勾选顺序、`target_graph_snapshot_id` 已绑定、模板按名字取（`增量分析·匹配助手·防呆`）、写审计 `incremental.match.analysis.create`、`incremental_conclusions` **零行**（三段式断言：①无结论 ②记录建成 ③stats 无「跑过第一遍」标记）；**校验顺序逐条钉住**：项目 404 → 归档 409 → 角色 403 → 章节 404 → 空章节 400 → 基线快照 400（归档先判用「归档项目 + 普通成员 → 409」证；角色先判用「普通成员 + 非法章节 → 403」证）；**权限**：管理员 201 / 普通成员 403 / 访客 403 / 非成员 403（`NOT_PROJECT_ADMIN`，与既有 `ensure_admin` 口径一致）；**校验失败不留脏记录**。**增量模块全量**：**1057 passed / 0 failures**。**变异测试 4 处**：① 调换「归档 / 角色」判定顺序 → **2 条变红**（`test_missing_project_returns_404` 403≠404、`test_archived_project_check_precedes_role_check` 403≠409）；② `status` 改 `running` → **2 条变红**；③ 在 stats 里塞「跑过第一遍」标记 → **1 条变红**（三段式判据的第三段生效）；④ anchor 的「定位不到」判据短路（两处 `and False`）→ **3 条变红**（缺章节 / 脏数据版本不匹配 / diff 证据段空）；四处恢复后 **32 passed** 转绿。**后端全量**：**2527 passed / 111 deselected / 0 failures / 0 errors**（T234 的 2495 → **+32**，等于新增用例数）。**红线自检**：**R1 通过**——既有 4 张结果表零改动；**R2 通过**——`router.py` / `impact_router.py` / `links_router.py` 零 diff（新增端点走**独立** `match_router.py`）；**R7 通过**——新代码零 `DELETE FROM`；**R9 通过**——权限复用 `permissions.ensure_admin`（非自写判定）；**R12 通过**——拆成三步，每步 ≤ 6 文件且实际每提交 ≤ 4 文件；**R13 通过**——新代码「评审回写」零命中 | 2026-12-11 |
| T236 | `pytest tests/incremental/test_match_api.py -k "scope_run or progress" -v` + `test_match_scope.py` + `test_match_scope_api.py` | **37 passed**（scope 15 + service/progress 11 + 端点 11）；**AC-381**：根章被引用 → 上游命中引用方（`(99, 10)` 事实方向）；**AC-382**：默认 1 跳（2 跳引用方不命中）、显式配 2 跳才命中（钳制在 `match_config` 层）；**AC-383**：0.30 上游路径丢弃、0.80 保留、`0.8×0.5=0.40` 的 2 跳路径丢弃而**同一章节的 1 跳路径（0.50 恰等阈值）保留**（闸② 过滤路径不过滤章节）；**AC-384**：60 个引用方截断到 50 且 `upstream_truncated=True`、恰好 50 不截断、截断保留跳数更近的；**方向**：下游链 `根→章`、上游链 `引用方→根`（翻转）；**降级**：图快照缺失 → `graph_snapshot_missing=True` 且两个 paths 为空；**范围聚合**：`(根, 下游, 上游)` 确定性顺序、根去重、`mentions_entity` 不算图边；**执行体**：Mock 默认 null → 全 `new`（目标置空、`impact_level=none`）、跨章同名实体只落一行、modify 命中写 `diff_excerpt`（手工基线无溯源 → `diff_source=unavailable`）、**重跑把上一批 UPDATE 成 archived**（不 DELETE、不撞唯一键）、stats 全部 `match_` 前缀 + `match_roots` / `match_scope_chapter_count` / `match_diff_degraded_count`；**进度**：`start→update→finish` 走到 `succeeded` 且 `completed==total`，失败 → `failed` + `error_code=LLM_CALL_FAILED` 且**该批零落库**；**请求内校验**：`chapter_ids` 改写分析根、`baseline_revision_id` 不一致 → 400；**端点**：`scope-run` 立即返回（<1s）带 task_id、成员 403、归档 409、空章节 400、不一致 400；`scope-progress` 任务不存在 404、字段透传（total/completed/logs/error）、成员可读、非成员 403、跨项目 404。**变异测试 4 处**：① 上游链不翻转方向 → **3 条变红**；② 闸③ 上限 ×100 → **2 条变红**；③ 成功态写成 failed → **2 条变红**；④ 去掉基线一致性校验 → **2 条变红**；四处恢复后转绿。**增量模块全量**：**1094 passed / 0 failures**。**后端全量**：**2564 passed / 111 deselected / 0 failures / 0 errors**（T235 的 2527 → **+37**，等于新增用例数）。**红线自检**：**R7 通过**——重跑用 UPDATE 归档，零 `DELETE FROM`（测试里的清理语句仅存在于测试文件）；**R9 通过**——写端点走 `prepare_scope_run`（`ensure_writable_project` + `ensure_admin`），读端点 `ensure_readable`；**R12 通过**——拆成三步，每步 ≤ 3 文件 | 2026-12-11 |
| T237 | `pytest tests/incremental/test_match_api.py -k apply -v` + `pytest tests/incremental/test_match_drafts.py -v` | **16 passed**（apply 11 + drafts 5）；**AC-388**：勾选 `changed` → `baseline_labels` 有 `changed` 生效标签**且** `incremental_labels` 有映射行（断言 `baseline_label_id` 对齐）；**AC-389**：`affected` 同理；**AC-390**：重复固化 → **409 `DUPLICATE_LABEL`** 且标签数不变；**整批原子**：`[已写过的一条, 新一条]` → 抛 `DuplicateLabel` 后模拟请求边界 `rollback()` → 新目标**标签与映射都为 0**；**400 四类**：`label_type='new'`、目标不在本次结果、类别与标签不一致、空 items（全部 `INVALID_IMPACT_REVIEW`，既有码）；**skipped_missing**：目标归档 → `reviewed_count=0 / skipped_missing=1` 不报错；**权限**：普通成员 200、访客 403 `GUEST_NOT_ALLOWED`、非成员 403 `NOT_PROJECT_MEMBER`；**草稿**：Mock 默认 null → 每条新增结果一行 `pending`/`label_type='new'`、继承 `document_id`/`document_version_id`、结果行 `draft_id` 回填草稿 id、`materialize_new_drafts` 幂等（再调返回 0）、`changed` 行**不产草稿**。**变异测试 3 处**：① `write_labels` 不写映射行 → **`test_ac_388_*` 变红**（映射缺失）；② 不调用 `materialize_new_drafts` → **3 条草稿用例变红**；③ 去掉类别一致性校验 → **`test_apply_rejects_category_mismatch` 变红**（200≠400）；三处恢复后 **47 passed** 转绿。**增量模块全量**：**1111 passed / 0 failures**。**后端全量**：**2581 passed / 111 deselected / 0 failures / 0 errors**（T236 的 2564 → **+17**，等于新增用例数）。**红线自检**：**R8 通过**——`service.py` 新代码**零 `BaselineLabel(` 直接插入**，全部走 `impact.review_entities`（`resolve_revision` + `write_labels` + 审计）；**R17 通过**——`git diff app/common/errors.py` 为空（400/409 全复用既有码）；**R7 通过**——零 `DELETE FROM`；**R12 通过**——4 个代码文件 + tasks.md | 2026-12-11 |
| T238 | `pytest tests/incremental/test_match_api.py -k "ac_391 or ac_392 or draft_list or ac_393 or adopt_" -v` | **6 passed**；**AC-391**：采纳 → 新建 `baseline_functions`（`source_method='incremental_new'`）+ `baseline_labels` 写 `new` + 草稿 `adopted` + `adopted_entity_id` 回指新实体；**AC-392**：缺父级 → **400 `ADOPT_TARGET_INVALID`**、实体数不变、草稿仍 `pending`；**Tab ② 列表复用**：`GET /analyses/{id}/new-drafts?status=pending` 返回该草稿（**零新增后端**）；**AC-393**：`apply` 与 `adopt` 是**两个独立端点**（OpenAPI 路径集合断言）；**权限**：访客 403 `GUEST_NOT_ALLOWED`；**重复采纳** → 409（既有码 `NEW_DRAFT_NOT_EDITABLE`，以既有实现为准）；**变异测试 1 处**：`_write_new_label` 短路（模拟「自建实体但不写 new 标签」）→ **`test_ac_391_*` 变红**（`0 == 1`），恢复后转绿。**增量模块全量**：**1117 passed / 0 failures**。**后端全量**：**2587 passed / 111 deselected / 0 failures / 0 errors**（T237 的 2581 → **+6**）。**红线自检**：**R8 通过**——采纳走既有 `adopt_draft`，后端**零改动**；**R2 通过**——`impact_router.py` / `new_drafts.py` 零 diff；**R14 通过**——两个固化通道端点独立；**R7 通过**——零 `DELETE FROM` | 2026-12-11 |
| T239 | `pytest tests/incremental/test_match_read_api.py -v` + `npm run build` + `npm run lint` + 前台截图验证 | **19 passed**（读端点）；**前端 build 零 TS 报错**、**lint 36 warnings / 0 errors**（= 基线，零新增）；**前台验证 22 项断言全过**（`.screenshots/T239/`）：顶层 Tab **9** 个 / 「精准比对」可进 / 顶部按钮链齐（开始分析 + 导出 CSV + ⋯更多 + 基线快照 + 文档版本）/ 分析前左树已列**全部 6 章** / 基线快照**必须用户选**（不自动取最新）/ 统计条 + **一条**提示条 / 主表 **8 列** / 主表类别**只有 {变更, 受影响}**（无「新增」）/ 判定理由 `scrollWidth 716 > clientWidth 240` **单行截断**且**行高 22px ≤ 40** / 类别角标点击**勾选数 6 → 6 不变**（AC-371）/ 应用变更按钮文案 `应用变更 (1)` / 搜索「登录」→ 6 章剩 4 章 / 全选 6、反选 0、清空 0 / 「评审回写」「评审通过」**零出现**（R13）；**后端全量**：**2606 passed / 111 deselected / 0 failures / 0 errors**（T238 的 2587 → **+19**，等于新增用例数）；**e2e 全量**：**109 passed / 2 failed**（2 条是**存量红**——`test_projects_ui::ac_33_34_archived` 与 `test_smoke::ac_31_lifecycle`，把本次改动 stash 后**同样失败**，与本期无关）；**增量模块全量**：**1136 passed / 0 failures**（1117 → +19）；**变异测试 5 处**全部先红后绿（M1 主表混入 new / M2 详情 404 被吞 / M3 类别聚合恒空 / M4 阈值硬编码 / M5 图快照缺失不降级）。**红线自检**：**R3 通过**（5 个旧前端组件 `git diff --stat` 为空）；**R10 通过**（`git diff web/package.json` 为空）；**R13 通过**（新代码「评审回写」零命中，命中全是既有行）；**R2 / R1 通过**（既有端点与既有 4 张结果表零改动）；**R7 通过**（零 `DELETE FROM`）；**R12 通过**（拆成 3 个提交：4 + 4 + 7 文件，其中 7 个是「1 个新组件 + 1 个页面挂载 + 5 个既有 e2e 清单」这一组不可分） | 2026-12-12 |
| T240 | ① `scripts\run_e2e.py -k match_analysis -s`（**新建** `test_match_analysis_ui.py`，3 条）② 截图逐张核对 `.screenshots/T240/`（8 张）③ `npm run build` + `npm run lint` | **e2e：3 passed / 111 deselected**（20.26s）。**AC-396**：判定理由 `scrollWidth 1262 > clientWidth 240`、单元格高 **22px**；主表行高 **33px ≤ 40**（R11），**抽屉打开后仍 33px**；点理由打开 `match-trace-drawer`，`.ant-popover:visible` **0 个**；关掉后重新打开一次仍正常。**AC-397**：`match-trace-section-{summary,evidence,context,path}` **四段逐个可见**；①段含模型理由原文；④段可读链 `2.1 账号密码登录 → 2 登录模块`（无「章节 #」）。**降级**：`match-trace-evidence-degraded` 提示「正文超过阈值，已降级为段落比对」+ 段级差异 `match-trace-segment-0` 可见（**不是空白**）；护栏留痕 `forced_modify_by_constraint_keyword` 文案逐字正确；断链第 2 跳降级 `章节 #999999` 且 `title="章节 #999999"`。**定位不到**：`match-trace-evidence-unavailable` 显示「没有来源版本」；④段「没有经过图扩散」。**进度**：第一次轮询 `200 running` → 进度条可见「已完成 1/6 个实体 · 当前：2.1 账号密码登录」；第二次 `404` → `match-progress-unavailable` 出现，**2.5s 内请求数恒为 2**（停止轮询）；后台匹配**仍跑完**（`scope-tree.stats.entity_count = 4`）。**截图逐张看过**（`.screenshots/T240/`，文件名含 AC 编号）：`ac-396-drawer-open` 抽屉完整在视口内、四段标题齐、hunk 三色行级标记无字符级高亮；`ac-397-degraded-and-broken-path` 降级条 + 护栏留痕 + 断链 `章节 #999999` 同一屏可见；`ac-397-unavailable-evidence` ②段蓝色提示非空白、④段无扩散；`progress-running` 进度条 17% + 当前章节文案；`progress-404-unavailable` 进度不可用文案可见。**前端**：`npm run build` 零 TS 报错；`npm run lint` **36 warnings / 0 errors = 基线**（零新增）。**红线自检**：**R11 通过**（33px + `scrollWidth 1262 > clientWidth 240`）；**R13 通过**（新代码零「评审回写 / 评审通过」文案；e2e 里仅有断言用字面量与既有 `matchMeta.ts` 既有注释）；**R3 通过**（5 个旧前端组件零 diff）；**R10 通过**（`package.json` 零 diff）；**R7 通过**（零 `DELETE FROM`）；**R12 通过**（5 个代码文件 + tasks.md） | 2026-12-12 |
| T241 | ① `scripts\run_e2e.py -k match_analysis -s`（**改**：3 条 T240 + **新增 3 条 T241**）② 截图逐张核对 `.screenshots/T241/`（6 张）③ `npm run build` + `npm run lint` ④ `pytest tests/incremental`（含新增 `test_match_discarded_stats.py`） | **e2e：6 passed / 111 deselected**（29.08s）。**三 Tab**：`match-tab-entities` / `match-tab-drafts` / `match-tab-discarded` testid 各自独立，内容区随切换变化。**R14**：切到 Tab ② 后 `match-apply-btn=1` / `match-adopt-btn=1` **同时存在**且 testid 不同；按钮文案逐字 `采纳并写入基线 (1)`。**Tab ② 行内编辑**：改名「扫码登录 → 扫码登录（改）」+ 改描述 + 保存 → 列表即时刷新（未刷新页面，顶部出现「已保存」）；选所属模块「登录模块」→ 勾选 → 采纳 → 提示「已采纳并写入基线 1 条」→ 待处理队列里消失；**API 直查**草稿 `status='adopted'`，`function_source_method('扫码登录（改）')='incremental_new'`（基线里真的出现新实体）。**Tab ③**：`本轮丢弃 2 条`，两条分别 `MATCH_TARGET_OUT_OF_CANDIDATES` / `MATCH_NO_REASON`，目标名 `扫码登录` / `登录风控策略`、原因逐字可见（不是只有条数）。**AC-398**：`GET /analyses` 仍含新链路记录 `id=711`（`template_name=增量分析·匹配助手·防呆`）；旧「增量分析」Tab 的记录列表显示「还没有增量分析记录」且 `incremental-detail-btn-{id}` **0 个**；旧模板下拉只含「增量分析·第一遍·章节局部」，`匹配助手` **零出现**。**截图逐张看过**（`.screenshots/T241/`，文件名含 testid 语义）：`t241-tab-entities` 三 Tab 齐、Tab① 主表与【应用变更】在；`t241-draft-edited` 行内编辑后名称/描述即时更新；`t241-draft-selected` 父级模块已选、按钮计数 `(1)`、两按钮同屏；`t241-draft-adopted` 已采纳行消失、按钮回落 `(0)`；`t241-discarded` 四列（丢弃码 / 目标名 / 被判目标 / 原因）内容齐全、无折行错位；`t241-legacy-filter` 旧页面空态 + 模板下拉只有第一遍。**后端**：**1140 passed**（T240 的 1136 → **+4**，等于新增用例数）；新文件 `test_match_discarded_stats.py` **4 passed**（明细落库 / 候选侧剔除也落 / 无丢弃为空表 / 超 200 条截断 + `match_discarded_truncated=True`）。**前端**：`npm run build` 零 TS 报错；`npm run lint` **36 warnings / 0 errors = 基线**（零新增；新组件均 ≤ 400 行：356 / 146）。**红线自检**：**R4 通过**——`git diff ProjectIncrementalTab.tsx` = 1 个常量 + 记录列表 filter + 模板下拉 filter（两处过滤，别无改动）；**R14 通过**（见上）；**R13 通过**（生产代码零「评审回写 / 评审通过」，仅 e2e 断言字面量）；**R7 通过**（新代码零 `DELETE FROM`，Tab ③ 数据源为 `stats` JSON，不删行）；**R12 通过**——按偏差 #41 拆成 T241.1（2 文件）/ T241.2（5 文件）两次提交 | 2026-12-12 |
| T242 | ① `scripts\run_e2e.py -k match -s`（**全链路 e2e 收口**，12 条）② 截图逐张核对 `.screenshots/T242/`（9 张）③ 变异测试 5 处 + 清场核对 | **e2e：12 passed / 110 deselected**（62.87s；T241 的 6 条 → **+6**，其中 T242.1 新建 3 条 + T242.2 新增 2 条 + T241 遗留竞态修复 1 条）。**AC-388/389**：勾选 → 【应用变更 (1)】→ 提示「已应用 1 条变更」→ `baseline_labels` 生效标签 1 条 + `incremental_labels` 映射 1 行（**成对**）。**持久化**：**刷新页面后**标签仍在（DB 计数 1 + `GET /baselines/labels` 接口 1 条 `changed`，双查）。**AC-390 整批原子**：第二批勾**2 条**（1 条已固化冲突 + 1 条同批不冲突）→ 409 → 提示**逐字**「该实体在同一基线版本下已有同类型标签，**本批未写入任何标签**，请先到基线管理清除后重试。」→ 冲突行标签数 **1 → 1**、映射数 **1 → 1**、**同批不冲突行标签数 0 → 0**（真·整批回滚，不是部分成功）；接口侧同样 **409 `DUPLICATE_LABEL`**。**AC-391**：Tab ② 选所属模块 → 勾选 → 【采纳并写入基线 (1)】→ 提示「已采纳并写入基线 1 条」→ 草稿消失 → API 直查 `status='adopted'` + `function_source_method('扫码登录')='incremental_new'` + 基线 **new** 标签 1 条。**AC-368**：左树列出**全部 6 章**、节点 testid 齐备、**初始勾选与 `root_chapter_ids` 一致（6 章）**。**AC-369**：清空 → 全选（6）→ 反选（0）→ 全选（6）→ 清空（0），三按钮 testid 独立。**AC-370**：搜索「登录」**6 → 4 章**，**可见的 4 个已勾选章节保持勾选**；清空搜索恢复 6 章。**AC-371**：类别角标点击后勾选数 **6 → 6 不变**（只读）。**AC-394**：主表类别集合**恰好 {变更, 受影响}**（角标 testid 集合逐字比对），`match-entity-category-new` **0 个**，新增行不在主表。**AC-395**：按钮文案「应用变更 (N)」；「评审回写」「评审通过」**零出现**。**三类清单非空**：`changed=2 / affected=1 / new=1`（防「mock 无 MATCH 分支」的假绿）。**截图逐张看过**（`.screenshots/T242/`，9 张）：`t242-apply-before` 主表两行已勾、按钮「应用变更 (1)」；`t242-apply-success` 固化成功提示 + 统计条；`t242-apply-409` **顶部 409 提示逐字可见**；`t242-adopt-before` 父级模块已选、按钮「采纳并写入基线 (1)」；`t242-adopt-done` 草稿队列空「还没有待处理的新实体」；`t242-legacy-filter` 旧页面记录列表空态 + 模板下拉**只有第一遍**；`t242-tree-search` 搜索框有「登录」、树**只剩 4 章**且全勾；`t242-tree-category-tag` 全树 6 章带「变更/受影响」角标、全勾；`t242-main-table-categories` 主表三类里**只有变更/受影响**两列标签、新增行不在主表。**变异测试 5 处全部先红后绿**：① `apply.py` 不写映射行 → `assert 0 == 1` 变红；② 409 走通用报错分支 → 提示变成「该对象在同一基线版本下已有同类型生效标签」（**缺「本批未写入任何标签」**）变红；③ `impact.py` 改成逐条独立提交 → 「同批不冲突的行也必须回滚」`assert 1 == 0` 变红；④ 去掉类别角标的 `stopPropagation` → 勾选数 **6 → 3** 变红；⑤ `filterTree` 搜索失效 → `assert 6 < 6` 变红；5 处恢复后 12 passed 转绿。**清场核对**：跑完全量 e2e 后 `SELECT COUNT(*) FROM incremental_match_results` = **0**（T242 前是 **59**，全是 T239 遗留的孤儿行——见偏差 #46）。**后端**：`pytest tests/incremental` **1140 passed / 0 failures**（与 T241 持平，零新增用例、零回归）。**前端**：`npm run build` 零 TS 报错；`npm run lint` **36 warnings / 0 errors = 基线**（零新增）。**红线自检**：**R11 通过**（判定理由 `scrollWidth 1262 > clientWidth 240`、单元格高 22px、主表行高 33px ≤ 40）；**R13 通过**（生产代码零「评审回写 / 评审通过」，仅 e2e 断言字面量）；**R14 通过**（`match-apply-btn` / `match-adopt-btn` 同时存在、testid 不同、两个独立端点）；**R7 通过**（生产代码零 `DELETE FROM`，清理逻辑只在 e2e 的 `support.py`）；**R3 通过**（5 个旧前端组件零 diff）；**R10 通过**（`package.json` 零 diff）；**R5 通过**（既有 e2e **零断言改动**：`test_match_analysis_ui.py` 只**追加** 2 条用例 + 修 1 处竞态（模板下拉等待，**断言内容不变**）；`support.py` 只追加清理项与造数辅助）；**R12 通过**——按偏差 #47 拆成 T242.1（5 文件）/ T242.2（1 文件）两次提交 | 2026-12-12 |
| T243 | ① `scripts\check_frontend_contract.py` + **契约变异测试** ② 后端全量 `pytest --junitxml` ③ `scripts\run_e2e.py`（**全量**）④ `npm run build` + `npm run lint` ⑤ `alembic heads` + `check_migration.py` ⑥ 收官总结 + `PROGRESS.md` + 本表 | **契约脚本**：**`EXPECTED_ENDPOINTS` 10 → 15**（新链路 5 个分析端点进检查范围）、**`EXPECTED_PAIRS` 15 → 23**（新链路 8 对 schema），脚本报绿「前后端字段与路径全部一致」；8 对新 schema 逐对字段数一致（建记录 7 / 启动 3 / 进度 11 / 统计 13 / 主表行 18 / 详情 22 / 树节点 8 / 章节树 11）；15 个端点逐条 `[ OK ]`。**解析器两处补强**：`backend_fields` 支持**继承**（`MatchEntityDetailOut(MatchEntityOut)`）、`frontend_fields` 支持 **`extends`**（`MatchEntityDetail extends MatchEntity`）——不合并父类字段的话那对**永远报红**、脚本就废了。**契约变异测试 3 处全部先红后绿**：① 删前端 `MatchStats.graph_snapshot_missing` → 报「`MatchStatsOut ↔ MatchStats` 字段不一致」；② 前端路径写错（`scope-tree` → `scope-tree-typo`）→ 报「期望解析出 **15** 个端点，实际 **14** 个」；③ 后端加一个前端没有的字段 → 报「后端多出的字段：`['mutation_probe_field']`」；3 处恢复后脚本报绿。**后端全量**：**2609 passed / 122 deselected**（干净库 `aitest_copilot_clean`，**串行**，11m56s；`junitxml` 读出 `errors=0 skipped=0`）；**唯一 1 条失败是 09 期自动化执行的 `test_ac_185_timeout_kills_the_child_process`**（「样例没跑起来，超时测试的前提不成立」）——**已做基线对照**：把工作区 stash 掉、checkout 到**本期起点 `532ba54`**，该用例**连续 3 次同样失败** → **确认是存量红，不是本期引入的回归**；且本期对 `app/automation/` 与 `tests/automation/` **零改动**（`git diff --stat 532ba54..HEAD -- app/automation/ tests/automation/` 为空）。增量模块 **1140 passed / 0 failures**。**e2e 全量**：**120 passed / 2 failed**（7m12s）——失败的**正是那 2 条已知存量红**（`test_ac_33_34_archived_project_ui` / `test_ac_31_project_lifecycle_ui`，均为「Locator expected to contain text '已归档'」），**不新增**；**已核实归属**：两条用例的引入提交是 `f970720`（2026-11-25，`git merge-base --is-ancestor` 确认**早于本期起点 `532ba54`**），且本期对 `web/src/pages/ProjectListPage.tsx` **零改动**（`git diff --stat` 为空）。新链路单独跑 `-k match` → **12 passed / 110 deselected**。**清场**：跑完全量后 `SELECT COUNT(*) FROM incremental_match_results` = **0**。**前端**：`npm run build` **零 TS 报错**；`npm run lint` **36 warnings / 0 errors = 基线**（整期零新增）。**迁移**：`alembic heads` = **`0037`**；`check_migration.py --table incremental_match_results` → 「整表与 ORM 一致（无漂移）」；`--column incremental_analyses.root_chapter_ids` → 「列与 ORM 一致（无漂移）」。**红线自检**：**R2 通过**（既有 `router.py` / `impact_router.py` / `links_router.py` 零 diff，新链路全在独立 `match_router.py`）；**R3 通过**（5 个旧前端组件零 diff）；**R10 通过**（`package.json` 零 diff）；**R13 通过**（生产代码零「评审回写 / 评审通过」）；**R7 通过**（生产代码零 `DELETE FROM`）；**R17 通过**（`app/common/errors.py` 只加 **T235 的 2 个码**——`MATCH_INPUT_EMPTY`（400）/ `MATCH_CHAPTER_NOT_FOUND`（404），**409 复用既有 `DUPLICATE_LABEL`、零新增 409 条目**，与红线「409 不新增错误码」一致）；**R5 通过**（既有测试零改动，本期只新建 `test_match_analysis_ui.py` / `test_match_solidify_ui.py` / `test_match_discarded_stats.py`）；**R12 通过**——按偏差 #49 拆成 T243.1（契约脚本 1 文件）/ T243.2（收官总结 + `PROGRESS.md` + 本表 3 文件）两次提交 | 2026-12-12 |
| T244 | ① `scripts\run_e2e.py`（**全量**，迁移后用例全绿）② `var/verify_t244_ui.py` → `.screenshots/T244/`（退役前后对照）③ `npm run build` + `npm run lint` + 死代码 grep + **Tab 名回归核对** | **已完成（T244.1 ~ T244.5 全部收口）**。**已落地**：① 顶层 Tab **9 → 8**（旧轨「增量分析」Tab 已从 `ProjectDetailPage` 摘除）；② 删 **10 个旧轨前端文件**（`ProjectIncrementalTab` / `ProjectIncrementalDrawer` / `IncrementalImpactPanel` / `ImpactEntityTable` / `ImpactChapterTree` / `ImpactTraceDrawer` / `IncrementalSecondPass` / `IncrementalApply` / `NewDraftPanel` / `ChapterPicker`）；③ **T244.5 顶层 Tab 名从「精准比对」回归「增量分析」**（`ProjectDetailPage` 的 `label`，**唯一一处生产代码改动**；页面内标题保留「增量分析 · 精准比对」，偏差 #57）；④ `npm run build` **零 TS 报错**（`✓ built in 2.50s`）；⑤ `npm run lint` **33 warnings / 0 errors**（36 → 33，**减 3 条**——删掉的组件自带 3 条既有 warning，**零新增**）；⑥ 契约脚本仍报绿（**15 端点 / 23 组字段**）。**e2e 全量**：**120 passed / 2 failed**（7m49s）——失败的正是那 **2 条存量红**（`test_ac_33_34_archived_project_ui` / `test_ac_31_project_lifecycle_ui`，均为 `Locator expected to contain text '已归档'`，**与 15 期无关，不新增**；单独复跑复现同样 2 条红）。新链路 `-k match` 相关用例全绿。**截图验证**：`var/verify_t244_ui.py` **13 项判据全过**（顶层 Tab=8、**「增量分析」Tab 数=1**、旧 testid 零命中、旧组件文件零残留、R13 词汇零出现）；**4 张截图逐张看过**：`01-after-retire-tabs` 顶层 8 个 Tab 第 4 个是「增量分析」、无「精准比对」；`03-after-run` 页面内标题「增量分析 · 精准比对」+ 统计条 / 提示条 / 左树 / 三 Tab / 按钮链齐全（主表空属正常——2 个实体均为「新增」，按 AC-394 只进 Tab ②）；`04-after-tab-drafts` Tab ② 面板已渲染；`05-after-settle-entry` 基线管理页「增量变更结清」卡片在位（分析 #978 · V1）。**连带改判据**：T244 原写的两条「唯一入口」断言（`test_match_analysis_ui.py` / `test_match_solidify_ui.py`）判据由「旧『增量分析』不存在」**翻转**为「『增量分析』存在且只有 1 个」。**后端零改动**：`git diff --stat app/ migrations/` 为空。**偏差**：本次改动 **13 个文件**（1 生产 + 9 e2e + 3 文档）超过 ≤5 红线，按用户明确要求「一个独立 commit」未拆分，原因见偏差 #57 | 2026-12-13 |
| T245 | ① `pytest tests\incremental\test_match_run_logs_api.py -v` ② `scripts\check_frontend_contract.py` + **变异测试 4 处** ③ 真实文档端到端（前台） ④ `npm run build` + `npm run lint` | **留痕端点**：8 条用例（归属过滤 / 空列表非 404 / 仅返回本分析 / 失败行带错误 / 成员可读 / 非成员 403 / 跨项目 404 / 无密钥泄露），全量回归内通过。**契约脚本**：**`EXPECTED_ENDPOINTS` 15 → 16**、**`EXPECTED_PAIRS` 23 → 25**（`MatchRunLogOut ↔ MatchRunLog` 11 字段 / `MatchRunLogPageOut ↔ MatchRunLogPage`），脚本报绿；**变异 4 处全部先红后绿**：① 删前端 `call_count` → 字段不一致报红；② 前端路径写成 `run-log` → 「期望 16 个端点、实际 15 个」报红；③ 后端加多余字段 → 报红；④ 删 `NewDraft.parent_module_name` → 报红。**真实文档端到端（前台）**：基线 PDF《Matrix系统说明书_基础需求文档》29 章 → 80 候选 → 14 模块 / 29 功能 / 37 功能点；目标 DOCX《需求变更说明书V1.1》**71 个实体**，进度日志 **1 → 71 逐行递增**，进度面板**只滚自己**（页面滚动位置不变），**终态后未按 F5 即出结果**（`match-results` + `scope-tree` 自动刷新）；运行留痕 **1 条**（**71 次调用 / 184953ms**）。**三按钮**：`match-more-btn` 零命中，`match-create-btn` / `match-export-btn` / `match-run-log-btn` 平铺。**前端**：`npm run build` 零 TS 报错；`npm run lint` **33 warnings / 0 errors = 基线**（零新增）。**红线自检**：R2 / R3 / R10 / R13 / R14 通过 | 2026-12-13 |
| T246 | ① `alembic upgrade head`（测试库 + 干净库）② `pytest tests\baselines\test_new_drafts_adopt_by_name.py -v` ③ `pytest tests\incremental\test_matcher_guards.py -v` ④ 真实文档前台 4 条路径 ⑤ 后端全量回归 | **迁移**：`0038` 两列（`incremental_match_results.target_module_name` / `baseline_new_drafts.parent_module_name`），`alembic heads` = **`0038`**；测试库未升级时首轮报 `Unknown column 'parent_module_name'`（**环境问题，非代码缺陷**），补跑后转绿。**按模块名采纳 11 条用例**：新模块自动建（`source_type='document_derived'`）/ 同名复用（模块数不增）/ 空白归一 / 归档拒 400 / 重名冲突且无孤儿模块 / 父级缺失 400 / 空白模块名 400 / 审计区分新建与复用 / 草稿带名 / 草稿留空。**护栏 +6 条**：`target_module_name` 保留 / 缺失为 None / 显式 null / 空白归一 / `changed` 类忽略 / 超长丢弃。**真实前台 4 条路径全过**：新模块自动建（**id=22394**）、同名复用、归档拒（400）、前端敲入新名新建（**id=22395**）；截图 `.screenshots/T246/01-typed-new-module.png` 可见下拉「前端输入模块-xxx（将新建）」。**既有测试连带更新 2 处**（见偏差 #59）：`test_new_drafts_migration`（23 → **24 列**）、`test_impact_api`（断言集加 `parent_module_name`）。**后端全量**：**tests=2635 failures=1 errors=0 skipped=0**——唯一失败是 09 期存量的 `test_ac_185_timeout_kills_the_child_process`（`git diff --stat -- app/automation/ tests/automation/` 为空，零改动）。**红线自检**：R8 / R14 / R17 通过 | 2026-12-13 |

---

## 6. 实施中调整的地方

> 与计划的偏差，写清原因。这是收官总结的素材。

| # | Task | 偏差 | 原因 |
|---|---|---|---|
| 1 | T230 / T241 | **`ProjectIncrementalTab.tsx` 的兼容补丁从 1 处扩为 2 处**（R4 同步更新）：除「分析记录列表」外，**「模板下拉」也要过滤掉** `增量分析·匹配助手·防呆` | 匹配模板与第一遍模板**同属 `task_type='incremental'`**（spec §2.9 裁决 A），而旧下拉只按「不含『第二遍』」过滤 → 匹配模板会漏进旧页面的「发起分析」下拉。用户选它会走旧链路引擎，而旧引擎只认 `{"conclusions": [...]}` 根结构 → 跑出**空分析**（模型返回的 `{"match": ...}` 被判为「缺少 conclusions 字段」，整章失败）。T230 播种模板后该下拉即出现匹配模板，**不能等到 T241 才堵**。经用户 2026-12-11 裁决选方案 C（T230 只播种模板，前端统一在 T241 处理），T241 实施时按 2 处过滤落地 |
| 2 | T230 | **T230 产出文件数 3 → 4**：追加 `app/models/__init__.py` | 新模型必须在本文件 import，否则 **alembic 的 `target_metadata` 检不到新表** → `alembic check` 漏检、`check_migration.py --table incremental_match_results` 假绿。经用户 2026-12-11 裁决计入 T230（4 个文件，仍 ≤ 5 红线） |
| 3 | T230 | **`check_migration.py --name ck_llmlogs_task_type` 标注为「已知不覆盖 CHECK 漂移」**，不作为 CHECK 扩宽的判据 | 实测（只读探针，`compare_metadata` 把 ORM 的 `ck_llmlogs_task_type` 改成明显不同的值）：**alembic 检不出 CHECK 约束漂移**——CHECK 比对是 **opt-in 插件** `alembic.ext.checkconstraint_byname`，而 `migrations/env.py` 只开了 `compare_type` / `compare_server_default`，**没启用它**。该命令无论 CHECK 扩没扩都会报 `[ OK ]`（假绿）。CHECK 扩宽改用 `SHOW CREATE TABLE llm_run_logs` 实测断言（tasks.md T230 核对点里本来就有这一条） |
| 4 | T230 | **downgrade 采用「停用模板」而非「物理删除模板」**（与 0023 的物理删除做法不同） | `incremental_analyses.template_id` → `prompt_templates.id` 的 FK 是 **NO ACTION**（实测 FK 清单）→ 物理删模板报 **1451**。要物理删就得连带删分析记录 → 再连带删 `test_point_analyses`（同样 NO ACTION）→ 再连带删 `test_points`——**代价是删掉用户的测试点**。改为 `status='disabled'`：旧下拉只取 active（`readonly_templates`）、旧链路 `_load_template` 也拒绝非 active → **效果等价**（既看不到也用不了），数据却不丢；回滚到 15 期时 `upgrade` 的 upsert 会重新激活它。**已实测**：带残留分析记录 + 匹配结果行 + `incremental_match` 留痕行做 downgrade → 不撞 1451 / 3819，旧分析记录未被连带删除 |
| 5 | T230 | **模板播种用 `INSERT ... ON DUPLICATE KEY UPDATE`（upsert）**，不用 0013 / 0027 的 `bulk_insert` | 0027 的 `bulk_insert` 在「先 downgrade（模板被停用、行仍在）再 upgrade」时会撞 **1062**（唯一键 `uk_ptemplates_type_name (task_type, name)`）。upsert 让迁移**可重复执行**：行不存在就插入，已存在就重置为 active + 还原正文 + `version_no=1`。**已实测**：down → up 后模板仍是**恰好 1 行**且 `status='active'` |
| 6 | T231 | **`diff_text_summary` 增加「每行字符数上限」截断**（`max_chars_per_line`，默认 120），plan 只提了「行数上限」 | 只按行数截断**不够**：需求文档里「一行写完整个规格」是常态（一行几百字）。prompt 预算是**按字符**算的，只截行数等于没截——一行 5000 字就能把预算吃光。实现时补了这个维度（`max_chars_per_line`），并补一条单测断言「本行共 N 字」标记 |
| 7 | T231 | **独立测试库 `aitest_copilot_test`（192.168.31.91）需手动 `alembic upgrade head`** | 14 期 T226 引入「单测切独立测试库」后，`TEST_DB_DSN` 指向的库**不随主库自动升级**。T231 首次跑增量模块时整片报 `Unknown column 'incremental_analyses.root_chapter_ids'`——**环境未升级，不是代码缺陷**。已在该库执行 `alembic upgrade head` → 0037，893 条增量用例转绿。**后续每期新增迁移都要记得同步升级这个库** |
| 8 | T232 | **闸②③ 的常量与纯函数放在 `match_config.py`**（tasks.md 原只写「3 个配置键 + 读侧兜底 + `_clamp_upstream_hops`」） | 四道闸的 ②（置信度 < 0.5 丢弃）与 ③（单根 > 50 截断）**必须有落点**，否则 AC-383 / AC-384 无处可测。`graph_walk.py` 受 R6 约束只能加 `build_reverse_adjacency` 一个函数，所以闸② 落成 `UPSTREAM_MIN_CONFIDENCE` + `upstream_walk_config()`（把 0.5 **映射进** `DiffusionConfig.min_path_confidence`，**不新增过滤代码**，直接复用 `walk` 已验证的「产出时过滤、不剪枝」语义），闸③ 落成 `cap_upstream_chapters()` 纯函数。 |
| 9 | T232 | **闸② 通过后 `WalkResult.visited` 仍含弱路径终点**——调用方**必须用 `.paths` 派生实体** | `walk` 的阈值过滤发生在「产出路径」这一步（14 期 T218 既有语义：阈值**不参与剪枝**，否则「第一条路径弱、第二条强」的目标会彻底失联）。这不是缺陷，是既有语义的必然结果，但**用 `visited` 派生实体等于让闸② 形同虚设**。已在 `match_config.py` 模块 docstring 与 `graph_walk.build_reverse_adjacency` docstring 双处警示，并用 `test_ac_383_weak_upstream_path_is_dropped` **同时断言「paths 为空」与「visited 仍含该章节」**把这个坑钉进测试。 |
| 10 | T233 | **L2 词表的参数化用例改为「测试文件内写死字面量」+ 新增 `test_word_lists_are_exact`** | 首版参数化直接 `@pytest.mark.parametrize("keyword", OPS_SIDE_KEYWORDS)`（从**被测模块**导入）。变异测试删掉 `"漏洞"` 时**用例数从 7 变 6、整组全绿**——删词等于删证据，是典型的假绿。改为测试文件里独立维护三份期望元组（oracle 自包含），并逐字断言常量元组相等；复验删 `"漏洞"` → **2 条变红**（`test_word_lists_are_exact` + `test_each_ops_side_keyword_hits[漏洞]`） |
| 11 | T233 | **`mock.py` 除新增常量与 `elif` 外，另追加 5 行 docstring 与 `__all__` 两项**（纯新增，**0 删除行**） | R19 的要求是「既有 6 个分支一个字节不改」。实际改动为 **25 insertions / 0 deletions**：模块 docstring **追加**一段说明（第八套响应），`__all__` **追加** `MATCH_SYSTEM_PREFIX` / `MATCH_DEFAULT_RESPONSE`。既有常量、既有 `elif`、既有 `else`、既有 docstring 段落**逐字未动**（`git diff` 无 `-` 行） |
| 12 | T234 | **模型输出契约补 `matched_target_id` / `matched_target_type`**（spec §3.3 的输出契约只列了 5 个键） | AC-372「`matched_target_id` 为模型选中的基线 id」与 AC-375「不在候选清单内 → 丢弃」**必须有目标 id 才可判定**，而 §3.3 的契约里没有它——契约与 AC 自相矛盾。实现按「**AC 优先**」：解析层接受 `matched_target_id` / `matched_target_type`（兼容别名 `target_id` / `target_type`），仅 `match != "null"` 时要求；缺失或解析不到候选 → 按越界丢弃（`MATCH_TARGET_OUT_OF_CANDIDATES`）。模板 System Prompt（迁移 0037 播种的 L1 规范）**未改动**——真实模型漏给 id 的条会被越界丢弃并留痕，属于可解释的失败而非静默错配 |
| 13 | T234 | **约束词改判时的「兜底目标」与影响等级口径由实现定义**（spec 只写「强制 category=changed」） | 模型判 `null` 时不带目标，但 AC-378 要求「不判为新增」——没有目标就无法落 `changed`（主表【应用变更】必须有 `target_id`）。实现取**过滤后候选清单的第一条**（按 `(target_type, target_id)` 确定性排序）作为兜底目标，并把 `impact_level` 从 `none` 抬到 `low`（参数 / 阈值类改动属低风险变更，plan §3.1）；候选清单为空则**不硬造目标**，按越界丢弃。同理「需求实体属业务侧」的口径定为「名称与摘录**都**未命中运维侧词」（spec 未明说看哪个字段），已写进 `filter_candidates` docstring 并有用例钉住（`test_ops_entity_keeps_ops_candidate`） |
| 14 | T234 | **需求侧实体抽取算法由实现定义**（spec/tasks 只写「从命中段落摘录 + diff hunks 摘要抽取」） | 新链路只有「匹配」一类 Prompt 契约，**不存在「实体抽取」的模型调用**，所以抽取必须是确定性规则：按行切 → 剥行首列表符号 / 编号 / 标题井号（`2.1.3` / `（2）` / `三、` / `##`）→ 少于 4 字或纯符号的行跳过 → 跨章按名字去重（首次出现的章节即 `root_chapter_id`，P1-5 口径）→ 实体类型统一 `function`、`diff_summary` 取所在章节的摘要。为什么不额外加一次模型抽取：多一类 Prompt 契约 = 多一条 Mock 分支 + 多一轮失败面，而匹配本身已是逐实体调用 |
| 15 | T235 | **T235 拆成三步执行**（tasks.md 原列 5 个文件，**漏算 `app/main.py`**——新路由必须注册，否则端点 404；合起来 6 个文件破 R12） | ① **T235.1**：`anchor.py` + `test_anchor.py`；② **T235.2**：`errors.py` + `schemas.py` + `service.py`；③ **T235.3**：`match_router.py` + `main.py` + `test_match_api.py`。每个步骤 = 一个提交（R12 / R20 的事前拦截） |
| 16 | T235 | **新增 2 个错误码**（`MATCH_INPUT_EMPTY` 400 / `MATCH_CHAPTER_NOT_FOUND` 404），`errors.py` 有 diff | R17 约束的是 **409 语义**（固化通道复用既有 `DUPLICATE_LABEL`，覆盖 T237 / T238）；这两个是 **400 / 404**，与 R17 不冲突。spec §5.4 要求「章节不属目标版本 → 404」「章节列表为空 → 400」，而既有码里没有语义匹配的（`DocumentVersionNotFound` 是「版本」不是「章节」，`TestPointInputEmpty` 是「测试点」的）——复用它们会让前端文案指不到真因 |
| 17 | T235 | **非成员返回 `NOT_PROJECT_ADMIN`（不是 `NOT_PROJECT_MEMBER`）**；访客同样返回 `NOT_PROJECT_ADMIN` | tasks.md 原写「访客 403 `GUEST_NOT_ALLOWED`」，但建记录端点**限管理员**（与旧链路 `POST /analyses` 同口径），走 `permissions.ensure_admin` → 非管理员一律 `NOT_PROJECT_ADMIN`。`GUEST_NOT_ALLOWED` 是**波及分析**（13 期）的口径（那里访客可读、只拦写操作）。与既有 `ensure_admin` 保持一致（区分「不是成员」与「不是管理员」会泄露项目成员结构） |
| 18 | T235 | **`anchor.py` 的「目标侧正文」不由本模块定位**——目标侧就是**实体所在根章节**的正文（需求实体本来就是从那里抽出来的） | spec 说的「基线侧旧章节定位」只指**基线侧**；目标侧天然配对。本模块因此只产出「基线侧正文 + `diff_source`」，配对由调用方（匹配引擎）按实体所在根章节完成 |
| 19 | T236 | **新增 `app/incremental/match_scope.py`**（tasks.md 原产出清单漏列）：范围扩散 + 闸②③ 的落点 | 上游 / 下游扩散是纯计算（只读快照 + 配置），塞进 `service.py` 会让它继续膨胀且无法脱离数据库测闸②③。拆出后：`expand_scope` 只依赖 `graph_walk` / `match_config`，13 条单测覆盖方向、闸② 路径过滤、闸③ 逐根截断、快照缺失降级 |
| 20 | T236 | **端点测试放新文件 `test_match_scope_api.py`**（tasks.md 原写「改 `test_match_api.py`」） | `test_match_api.py` 已承载 T235 建记录 + T236 执行体共 30 条；再加 11 条端点用例会让单文件过大、定位困难。拆成独立文件后 **T236 每步 ≤ 3 文件**（仍守 R12），且执行体用例与端点用例职责分明 |
| 21 | T236 | **`scope-run` 的 `chapter_ids` / `baseline_revision_id` 设计成可选**（spec §5.2 写的是必填 body） | 分析记录在 T235 已存下分析根与基线快照，重跑时前端不必重复传。省略 → 沿用记录上的值；给了 `chapter_ids` → 改写分析根（换范围重跑）；给了 `baseline_revision_id` 且与记录不一致 → **400 `BASELINE_REVISION_REQUIRED`**（基线口径不能被一次请求悄悄改掉） |
| 22 | T236 | **重跑用 `UPDATE ... status='archived'` 归档旧结果**，不做物理删除 | R7 禁止物理删行；唯一键 `(analysis_id, entity_type, entity_name, status)` 含 `status`，归档行与新 active 行天然共存。这也让「上一轮结论」可追溯（与 13 期结清口径一致） |
| 23 | T236 | **`scope-progress` 的 404 复用 `INCREMENTAL_ANALYSIS_NOT_FOUND`**（不新增「进度不存在」错误码） | 与 R17 精神一致（少加码）；前端对 404 的处理是**统一的**——显示「进度不可用」并停止轮询，不按 code 分支。若为进度单开一个码，前端要多一条映射且没有行为差异 |
| 24 | T236 | **执行体测试把 `session_scope` 替换成夹具会话** | 真线程会开独立连接做**真提交**——夹具事务看不到、还会把数据留进库（既有教训：跨连接残留会导致全量回归出现无业务原因的断言失败）。执行体用例测「编排 + 进度接线」用夹具会话；「独立连接」由 `session_scope` 既有实现保证（12.9 期基线推导同款），端到端由 T242 e2e 覆盖 |
| 25 | T237 | **草稿落库在 `execute_match_run` 里同事务完成**（tasks.md 把「新增类结果落草稿」列在 T237 的实现要点里，但没说是哪个时机） | 若只在【应用变更】时落草稿，用户不点固化就永远看不到 Tab ②。改为「跑完匹配立即落」：`execute_match_run` 写完结果行后 flush → `materialize_new_drafts` → 回填 `draft_id`，同事务提交。**幂等**由 `draft_id IS NULL` 过滤保证；重跑会把旧 active 行归档、新建行重新落草稿（草稿是队列，重复待办可人工 `skip`，登记为已知代价） |
| 26 | T237 | **`apply` 端点复用既有 `ImpactReviewIn` / `ImpactReviewOut`**（tasks.md 写「schemas.py 加请求模型」） | 请求体形状（`items[{target_type,target_id,label_type}]`）与响应（`reviewed_count` / `skipped_missing`）与 13 期评审回写**完全一致**，再造一套模型只会让前端多一份类型。本次 `schemas.py` **零改动**，文件数从 5 降到 4 |
| 27 | T237 | **`apply` 增加「目标必须在本次结果中 + 类别与标签一致」两道校验**（spec §5.1 只写标签取值） | 不加这两道，「应用变更」就成了「给任意基线实体打任意标签」的通用后门（绕过 AI 判定）。校验顺序：标签合法 → 目标在 active 结果中 → 类别一致 → 非空；全部 400 `INVALID_IMPACT_REVIEW`（不新增码） |
| 28 | T238 | **T238 只交付后端复用链路的验证用例**；`tests/e2e/test_match_solidify_ui.py` 与前端 `api/index.ts` 的调用**顺延到 T239 / T242** | tasks.md 把 e2e 与前端接线列在 T238，但**新页面组件在 T239 才创建**（T238 时无 UI 可测）；且 tasks.md 自己在 T242 写明「`test_match_solidify_ui.py`（**改**：补全断言）」——说明该文件本就计划在 T239 骨架落地后建立。本轮把「后端复用闭环」用单测钉死（AC-391/392/393 + 访客 + 重复采纳），e2e 在 T242 一次写全。**前端 `api/index.ts` 零改动**（`fetchNewDrafts` / `adoptNewDraft` 已存在） |
| 29 | T239 | **补齐 3 个读端点**（`GET /match-results` / `GET /match-results/{id}` / `GET /scope-tree`）——**tasks.md 与 plan §3.1 都漏列了** | spec §5 列了本阶段 **7 个**新端点，plan §3.1 也写「`match_router.py`：**7 个新端点**」；但 T235~T238 只建了 4 个（建记录 / scope-run / scope-progress / apply）。**T239 要做的页面（主表 / 左树 / 详情抽屉）完全依赖这 3 个读端点**——不做就没有数据来源。实现按 plan 的口径补齐（`match_router.py` 独立文件，既有端点零改动），拆成 T239.1 单独提交（4 文件） |
| 30 | T239 | **新增顶层 Tab「精准比对」**（plan §3.2 / R17 要求）**→ 5 个既有 e2e 的顶层 Tab 计数与末位下标必须同步** | **R5「既有测试零改动」与 R17「并列新增顶层 Tab」在 V3.0 评审时没被同时校验到**：既有 e2e 有 5 处断言「顶层 Tab 恰为 8 个」+「末位下标是 7」。经用户 2026-12-12 裁决选**方案 A**（顶层并列新增 + 更新既有 e2e 清单）。改的只是**清单项与下标**（断言意图「每个 Tab 都能点开、内容区真的渲染了、顺序没乱」完全不变），且把写死的 `nth(7)` 改成 `nth(len(TAB_NAMES) - 1)`——**下标跟着清单长度走**，以后再加 Tab 不会再忘改 |
| 31 | T239 | **左树章节在「分析前」用既有 `listChapters` 端点渲染**，分析后才切到 `scope-tree` | `scope-tree` 是**按 analysis_id** 查的——**分析还没建时根本拿不到章节**，但「分析根」正是「分析**之前**要选的东西」，用 scope-tree 会出现死循环（要选章节 → 先分析 → 才能看章节）。实现：分析前按**用户选的文档版本**拉 `GET /documents/{id}/versions/{id}/chapters`（**既有端点，零新增后端**），分析跑完再换成 `scope-tree` 的节点（含类别聚合与扩散徽标）。**组件零分支**：两套数据转成同一个 `MatchChapterNode` 结构 |
| 32 | T239 | **页面自动载入「最近一次新链路分析」**（按 `template_name` 过滤） | spec §5.4 只规定旧页面要过滤掉新链路记录，**没规定新页面怎么进**。若不自动载入，用户每次打开新页面都是空白（历史结果看不到），只能靠「分析前勾选 + 跑一次」才能看到数据。实现按 `template_name === '增量分析·匹配助手·防呆'` 过滤 `GET /analyses`（**名称是稳定契约，不按 id**——同 §5.4 的口径），取最近一条载入。**后端零改动** |
| 33 | T239 | **类别角标必须 `stopPropagation`**（AC-371 的实现细节） | rc-tree 把**勾选处理挂在标题容器上**（`TreeNode.js` 的 `onSelectorClick` 绑在 `.ant-tree-title`），所以点标题里的任何元素——包括**只读的类别角标**——都会冒泡到容器把复选框切掉。实测：点角标后勾选数 **6 → 4**，直接违反 AC-371「类别角标**只读**，点击不改变勾选状态」。实现：角标与徽标上 `stopPropagation`（**只挡角标，不挡标题**——点标题 = 单选是另一个手势）。修复后实测 **6 → 6** |
| 34 | T239 | **主表加 `scroll.x` 固定总宽**；「影响等级」列宽 90 → 110 | ① 列宽自适应压缩会让「实体名称」「匹配到的基线」折行、行高失控，而「判定理由」列必须**恰好 260px**（spec §3.9 第 1 条）——压缩等于把这条约束架空。② 「影响等级」四字 + 排序图标放不进 90px，表头**折成两行**（截图可见）。两处都是**视觉缺陷**，前台截图核对时发现 |
| 35 | T239 ~ T244 | **tasks.md 新增 §1.3「前台验证约定」**，并给 T239~T244 每个 Task 补「🖥 前台验证」三层块（e2e 用例 / 一次性截图核对 / 红线专项）+ 逐条前台路径 | **原 tasks.md 只写「验证命令」(`npm run build` / `run_e2e.py`)，没有「打开页面逐张看截图」这一步**。T239 实跑暴露了 3 个「写代码时想不到、只有打开页面才看见」的问题（rc-tree 勾选冒泡 → 点角标改变勾选 / 分析前拿不到章节 → 空树 / 列宽压缩 → 表头折两行）。**只跑 e2e 会全绿，但页面是坏的**。故把「一次性截图核对」固化为必做项，且要求 §5 验证记录**逐条写清截图落哪、看了哪几处、看到了什么**（只写「e2e 通过」不算）|
| 36 | T240 | **抽屉③段「候选基线清单 + 命中段落」降级为「本轮上下文」**：展示需求章节 / 匹配到的基线 / 本轮锚定（文档版本 ⟷ 基线版本）/ 章节比对摘要 | `GET /match-results/{id}` 只透传 `reasons` / `diff_excerpt` / `graph_path` 与锚定版本，**没有候选清单**（候选清单是 `match_context` 在调模型前装配的临时结构，从未落库），也**没有命中段落原文**（`RequirementEntity.excerpt` 同样未落库）。T240 的产出清单是纯前端 5 文件、R12 上限 5，**不能为此加后端字段**。故③段以**当前可得的事实**呈现；候选清单与命中段落原文需另开 Task 补后端字段（登记为待办，不在 T240 擅自扩表） |
| 37 | T240 | **④段「逐跳置信度」不展示**：链路只显示 `起点 / 第 N 跳 + 章节标题`，断链降级 `章节 #id` | spec §4.1 明确 `graph_path` **只存章节 id 不存标题**，全表也没有逐跳置信度列——AC-397 写的「逐跳置信度」在数据模型里没有落点。**不为凑 AC 编造数值**（把实体置信度冒充路径置信度会误导用户），改为展示跳数序号 + 可读章节名链；逐跳置信度需 T217 快照边一并落库才可得（登记为偏差） |
| 38 | T240 | **主表行高从 41px 压到 33px**：`MatchEntityTable` 内注入**表级** CSS（`.match-entity-table .ant-table-tbody > tr > td { padding-top/bottom: 4px !important }`） | `size="small"` 单元格上下各 8px + 「操作」列 small 按钮 24px = **41px**，刚好越过 R11 的 40px 红线（首轮 e2e 实测 41 变红）。把上下内边距收到 4px → **33px**；选择器限定 `.match-entity-table`，不影响其它表格，且不改 antd 主题与全局样式 |
| 39 | T240 | **修复 T239 遗留缺陷：自动载入历史分析时 `checkedIds` 只取顶层章节**（未递归 children） | `scope-tree` 的 `chapters` 是**嵌套结构**，顶层通常只有文档标题那一章（正文全在子章节）。T239 的 `filter(node => node.is_root)` 只扫顶层 → 分析根只剩 1 章 → 新分析抽不到实体（T240 进度用例首轮 `entity_count` 恒为 0 的真因）。改为**递归收集** `is_root`，修复后后台匹配实体数 = 4 |
| 40 | T240 | **e2e 视口放宽到 1680×950**，并在抽屉截图前 `wait_drawer_settled`（以①段为锚点） | 默认 1280 视口下主表 8 列被裁到操作列外、抽屉 920px 截图只剩半截；antd Drawer 滑入动画期间 Playwright 已判「可见」，直接截图会拍到**半截抽屉**（首轮截图实测）。改为宽视口 + 等①段完整落在视口内再截图，8 张截图逐张核对通过 |
| 41 | T241 | **T241 拆成两步执行**：**T241.1**（`matcher.py` + 新建 `tests/incremental/test_match_discarded_stats.py`，2 文件）；**T241.2**（2 个新面板 + `MatchAnalysisPanel` + `ProjectIncrementalTab` + e2e，5 文件）。两次提交，每次 ≤ 5 文件 | tasks.md 原产出清单是纯前端 5 文件，但 **T234 只把「丢弃条数」写进 `stats`**（`matcher._stats()` 只有 `match_discarded_count`），Tab ③ 的「逐条明细（码 + 目标名 + 原因）」**没有任何数据源**。不加后端字段只能显示条数，无法满足 AC/实跑核对点。故先做 T241.1：`stats.match_discarded` 落 `DiscardRecord.to_dict()`（上限 200 条 + `match_discarded_truncated`），读侧复用既有 `GET /analyses/{id}`（**端点零改动**） |
| 42 | T241 | **Tab ② 增加「所属模块」列**（tasks 原只写草稿名 / 描述 / 归属章节可编辑） | `adopt_draft` 对 `entity_type='function'` 的草稿**强制要求 `parent_id`**（缺 → 400 `ADOPT_TARGET_INVALID`，`new_drafts._adopt_function`）。没有父级选择，【采纳并写入基线】必然全量失败。实现为**每行一个模块下拉**（同一批新增可能属于不同模块），未选模块时前端先行拦截并提示 |
| 43 | T241 | **Tab ③ 的「目标名」列展示需求实体名**（`DiscardRecord.entity_name`），另设「被判目标」列显示 `type #id` | 候选侧剔除（运维侧词 / 入口类）的目标名**没有落库**（`DiscardRecord` 只存 `target_type` / `target_id`），越界时 id 还可能是模型瞎编的。强行联表查名字会为「不存在的 id」做无意义反查；改为：需求实体名（用户真正在看的那个）作主列，被判目标显示 `function #id` 供排障 |
| 44 | T241 | **新增的 3 条 e2e 用例名统一带 `match_analysis` 前缀**（`test_match_analysis_t241_*`） | tasks 的验证命令固定是 `-k match_analysis`（`-k` 匹配**用例名**，不匹配文件名）。若命名为 `test_t241_*`，同一条命令会**漏跑**新增用例且看起来全绿。命名对齐后 `-k match_analysis` 一次选中全部 6 条（3 条 T240 + 3 条 T241） |
| 45 | T242 | **修复真实缺陷：左树的「分析根勾选」与主表的「待固化行勾选」共用同一个 `checkedIds` state** | 两者 **id 空间不同**（章节 id vs 匹配结果行 id），共用一个 state 有两个后果：① `applyChanges` 用 `rows.filter(row => checkedIds.includes(row.id))` 过滤——章节 id 永远不匹配行 id，**【应用变更】恒为 0 条**，固化闭环根本走不通；② 勾主表一行会把左树的勾选冲掉（`setCheckedIds` 被主表覆盖），左树「全选」又会把主表勾选清空。**这是 T242 写固化 e2e 时才发现的**（T239~T241 只验展示，从未点过【应用变更】）。已拆成 `checkedChapterIds`（章节）/`selectedRowIds`（行）两个 state，**前后端语义各自清晰** |
| 46 | T242 | **清理清单除「按项目删」外，另加「按孤儿删」**（`analysis_id NOT IN (SELECT id FROM incremental_analyses)`） | tasks §T242 只要求「在删 `incremental_analyses` **之前**加一条 `DELETE FROM incremental_match_results WHERE analysis_id IN (...)`」。但实测发现 e2e 库里**还躺着 59 行 T239 遗留的孤儿行**——它们的分析记录早已被删，`FOREIGN_KEY_CHECKS=0` 下 CASCADE 不生效，**光加「按项目删」永远清不掉它们**，清场核对的「计数为 0」永远达不到。故补上孤儿删除分支（一条 DELETE 的 OR 条件），实测清完 **59 → 0** |
| 47 | T242 | **T242 拆成两步执行**：**T242.1**（5 文件：3 前端 + `support.py` + 新建 `test_match_solidify_ui.py`）；**T242.2**（1 文件：`test_match_analysis_ui.py` 追加用例） | 原 tasks 的产出清单是 3 文件，但「固化闭环 + 409 冲突」需要**改前端**（拆勾选 state + 409 文案），而「AC-368~371 补断言」是**纯 e2e 追加**——两者改动面与验证口径都不同，混在一个提交里会让「这次提交到底改了什么」说不清。拆开后每次提交 ≤ 5 文件（R12），且 T242.1 的前端改动必须**连带** T242.2 的树 testid 才能验证 |
| 48 | T242 | **左树节点容器新增 `data-testid="match-tree-item-{id}"`**（rc-tree 把 treeData 节点上的 `data-*` 透传到 `.ant-tree-treenode` 根节点） | spec §6.2 的 testid 清单里有 `match-tree-checkbox-{chapter_id}`，但 **rc-tree 不提供「给复选框单独挂 testid」的能力**（复选框是它内部渲染的 `span[role=checkbox]`，业务侧拿不到）。而**勾选状态只体现在节点根的 `aria-checked` 上**——没有节点级 testid 就只能爬 `.ant-tree-treenode` 这类 antd 内部类名找节点，违反「定位只用 testid」的约定。实测确认 `data-testid` 会透传到节点根节点，断言改用它（`aria-checked` 读勾选态、`data-testid` 取章节 id） |
| 49 | T243 | **T243 拆成两步执行**：**T243.1**（契约脚本 1 文件）；**T243.2**（收官总结 + `PROGRESS.md` + 本表 3 文件） | 原 tasks 的产出清单是 4 文件，但「契约脚本改造」与「文档回填」的**验证口径完全不同**（前者是**脚本报绿 + 变异抓红**，后者是**数字与截图核对**），混在一个提交里会让「这次提交验证了什么」说不清。拆开后每次提交 ≤ 5 文件（R12） |
| 50 | T243 | **契约脚本的字段解析器补强：支持后端 `class X(Y)` 继承与前端 `interface X extends Y`** | tasks 只说「`PAIRS` 加新 schema 对」，但**不补这个能力新链路那对根本过不了**：`MatchEntityDetailOut(MatchEntityOut)` 只声明 4 个增量字段、`MatchEntityDetail extends MatchEntity` 同理——原解析器只取**本层声明的字段**，比对结果是「前端多出 18 个字段」，**永远报红**。补上继承合并后，那对实测 **22 个字段一致** |
| 51 | T243 | **tasks.md §T243 的验证命令里的 DSN 主机写的是 `127.0.0.1`，实际 MySQL 在 `192.168.31.91`** | 该命令是**照抄 14 期的**，而本机 MySQL 的实际地址与 `.env` 一致（`192.168.31.91`）。照抄会报 `Access denied for user 'aitest'@'localhost'`（连接到了本机不存在的 MySQL）。实跑时改用 `.env` 的真实地址。**不改 tasks.md**（它是规格不是环境配置），登记在此避免后人再踩 |
| 52 | T244 | **T244 拆成 4 步**（T244.1 入口下线 + 删 3 个 / T244.2 删剩余 5 个 / T244.3 补功能缺口 / T244.4 e2e 迁移 + 全量验证），而非原计划的 2 步 | 原计划按「5 个主组件」估算文件数，**实施时发现旧轨实际有 10 个前端文件**：删掉 5 个主组件后，`IncrementalSecondPass`（第二遍）/ `IncrementalApply`（产出段）/ `NewDraftPanel`（旧草稿面板）/ `ChapterPicker`（旧章节选择器）**全部变成零 import 的孤儿**。加上入口下线、`incrementalMeta` 清理与 e2e 迁移，实际改动文件数 **远超 5**，必须再拆（见 §T244 的拆分方案表） |
| 53 | T244 | **旧轨退役连带删除 `NewDraftPanel` / `ChapterPicker` / `IncrementalSecondPass` / `IncrementalApply` 4 个「级联孤儿」文件**（tasks 的产出清单只列了 5 个） | 这 4 个文件**只被删掉的旧组件引用**，主组件一删它们就成了零 import 的死代码——留着就是「死代码零残留」红线不达标。且 `ChapterPicker` 只服务 `NewDraftPanel`，`NewDraftPanel` 只服务 `ProjectIncrementalDrawer`，`IncrementalSecondPass` / `IncrementalApply` 只服务 `ProjectIncrementalDrawer`。**注意**：旧草稿面板的**「丢弃」能力**（`skipNewDraft`）在 Tab ② 里没有对应物——见偏差 #54，**能力不丢** |
| 54 | T244 | **Tab ②【新增实体】补「丢弃」入口**（复用既有 `POST /new-drafts/{id}/skip`） | **本 Task 的核心判据是「功能无丢失」**：旧轨草稿面板有「编辑 / 采纳 / **丢弃**」三个动作，Tab ② 只有「编辑 / 采纳」。直接删掉旧面板 = **丢弃能力丢失**（用户无法把误判的新增实体标成已跳过，草稿会永远挂在待处理队列里）。既有 `skipNewDraft` 端点**零改动**复用，前端只加一个按钮（**零新增后端端点**，符合「既有端点零改动」红线） |
| 55 | T244 | **旧轨「结清」入口**（`ProjectBaselineManagementTab` 的「增量变更结清」卡片）**保留不动**，但它现在会命中**新链路**的分析记录 | 结清走既有 `impact.settle_round`（**只归档 `incremental_conclusions` + 清除有 `incremental_labels` 映射的标签**）。新链路的固化**同样写 `incremental_labels` 映射**（复用 `apply.write_labels`），所以结清对**新链路固化出去的标签**同样有效——这是**期望行为**，不是 bug。但结清**不归档新链路的匹配结果行**（`incremental_match_results`），已登记为 T245 的议题（spec §9「后续期」表里「新链路的结清」是**阻塞中**项）。**本 Task 不改后端**，只在前端结清卡片的文案里说明作用范围 |
| 56 | T244 | **`incrementalMeta.tsx` 的旧轨专用映射表随旧组件一并清理**（`TEMPLATE_LABEL` / `GRANULARITY_LABEL` / `STATUS_META` / `SECOND_PASS_STATUS_META` / `CONFLICT_*` / `DISCARD_LABELS` / `IMPACT_*` / `STRENGTH_META` / `NEW_DRAFT_*` 等） | tasks §T244「迁移内容」已写明「旧轨专用的映射表：随旧组件一起清理（**仍在用的保留**）」。保留的是**仍在用的**：`LINK_TYPE_META` / `LINK_SOURCE_META` / `LINK_STATUS_META` / `LINK_AUDIT_ACTION_META` / `linkTypeTag` / `linkSourceTag` / `linkStatusTag`（**12.5 期章节引用图在用**，三个消费方：`ChapterLinkTable` / `ChapterLinkDetailModal`）。**旧组件独有的**映射表零消费方 → 一并删除，避免留下「看起来还在用、实际没人用」的死映射 |
| 57 | T244 | **顶层 Tab 名从「精准比对」回归「增量分析」**（页面内标题保留「增量分析 · 精准比对」） | **「精准比对」是 T239.3 实现时自己起的名字，规格里从来没定过**（起因是 spec 反复用「基线精准比对」这个术语）。双轨制（旧「增量分析」Tab + 新「精准比对」Tab 并存）只是**过渡期的技术手段**——让旧 e2e 不破、能回滚。过渡期结束、旧轨退役（T244）后，新链路成为**唯一入口**，此时入口名**必须回归「增量分析」**：用户找的入口名字不该因为一次重构就变了。故改 `ProjectDetailPage.tsx` 的 `label`（**唯一一处生产代码改动**）。**页面内标题保留「增量分析 · 精准比对」**——既说明「入口没变」，又点明现在的核心能力（行级比对 / 图扩散 / 防呆匹配）。「精准比对」作为**特性词**继续保留（CSV 文件名 `精准比对-分析{id}.csv`、`api/index.ts` 与 `matchMeta.ts` 的代码注释、spec 的能力描述）。**连带改判据**：T244 写的两条「唯一入口」断言原本断言「旧『增量分析』Tab **不存在**」，改名后**语义反了**——「增量分析」现在是唯一入口，应**存在且只有 1 个**，两条断言的判据与文案一并翻转（`test_match_analysis_ui.py` / `test_match_solidify_ui.py`）。**7 个 e2e 文件**的 Tab 名清单 / 定位器同步从「精准比对」改回「增量分析」（`test_tabs_ui` / `test_t116_closing_ui` / `test_t123_closing_ui` / `incremental_helpers.open_match_panel` / `test_incremental_legacy_migrated_ui`（3 处）/ `test_process_baseline_ui` 与 `test_automation_ui` 的**注释**）。**后端零改动**。**⚠ 改动文件数 13 > 5 红线**：1 个生产文件（`ProjectDetailPage.tsx`）+ 9 个 e2e 文件（`test_tabs_ui` / `test_t116_closing_ui` / `test_t123_closing_ui` / `incremental_helpers` / `test_incremental_legacy_migrated_ui` / `test_match_analysis_ui` / `test_match_solidify_ui` / `test_process_baseline_ui` / `test_automation_ui`）+ 3 个文档（`tasks.md` / `PROGRESS.md` / `README.md`）。**按用户明确要求「一个独立 commit」未拆分**——这是一次**单一语义的改名传播**（1 处生产常量 + 其下游断言/文档），拆开反而会让「e2e 断言指向旧名 → 测试变红」的中间提交存在 |
| 58 | T245 / T246 | **两个 Task 合并为一个代码提交**，改动 **23 个文件**（+1922 / −92），**超 R12 的 ≤5 红线** | 两者共用 `app/incremental/schemas.py` / `service.py` / `web/src/api/index.ts` / `scripts/check_frontend_contract.py`，且契约脚本的**期望数量（16 端点 / 25 对）必须一次改到位**——按 Task 拆 hunk 会产出「前端引用了后端还没有的字段」「契约脚本期望数与实际数对不上」的中间提交（编译/脚本必红）。经用户确认走**一个独立提交**，文档仍按 T245 / T246 分别记录 |
| 59 | T246 | **既有测试连带改动 2 处**（R5「既有测试零改动」的例外）：`tests/baselines/test_new_drafts_migration.py`（`EXPECTED_COLUMNS` 加 `parent_module_name`，**23 → 24 列**，测试名同步改）、`tests/incremental/test_impact_api.py`（草稿列表断言集加 `parent_module_name`） | 加列必然改变「列集合严格相等」与「响应字段集」两类断言——**这两条转红正是想要的效果**（提醒同步 spec §4.1）。改法是**跟着事实更新期望值**，不是放宽断言：`test_new_drafts_migration` 仍保持**严格集合相等**，没有退化成子集口径 |
| 60 | T246 | **模型给的超长模块名在 `matcher._as_module_name` 里丢弃（→ `None`）**，不截断到 128 字；**用户手输的超长模块名在采纳时直接 400** | 两种处理语义不同：模型侧**宁可留空**（截断会产生「名字对不上」的模块，如两个不同长名被截成同一串），用户侧**必须报错**（他明确输入了东西，静默丢字符等于骗人）。上限统一取 `baselines/constants.MODULE_NAME_MAX_LENGTH = 128`，与 `baseline_modules.name VARCHAR(128)` 对齐 |
