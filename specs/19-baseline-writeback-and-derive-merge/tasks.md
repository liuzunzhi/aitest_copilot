# 19 期 · 推导全局归并 · 回写 provenance 与修正 · 体验组（tasks）

> **spec**：`specs/19-baseline-writeback-and-derive-merge/spec.md`
> **plan**：`specs/19-baseline-writeback-and-derive-merge/plan.md`
> **方案稿**：`.trae/documents/19-baseline-writeback-and-derive-merge.md`（定稿；D1 ~ D15 已拍板）
> **红线**：R19 ~ R49（**R49 已确认保留**，2026-12-30 用户拍板）

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| **任务号区间** | **T306 ~ T324 + T313a/T313b + T316a/T316b + T325a/T325b**（18 期收官 T305）；规划期按 ≤5 文件追加拆分：**T310a/T310b**、**T321a ~ T321e**（见 §6.1）；**T325a / T325b 在 T324 收官前执行**（方案稿 §12 约定） |
| **AC 区间** | **AC-520 ~ AC-543**（**24 条，连续无缺号**；18 期收官 AC-519） |
| **迁移 head（开始前）** | **`0045`** |
| **迁移 head（目标）** | **`0046`**（一条迁移三组：provenance 新表 + `baseline_derives.call_count` 列 + 推导模板 V5→V6） |
| **迁移不可动文件** | `0045` 及以前全部历史迁移**零改动**（R22） |
| **后端全量基线** | **3134 passed / 0 failed**（18 期收官实跑 2026-12-30，干净库 `aitest_copilot_clean` 串行 12m08s） |
| **e2e 基线** | **199 tests / 197 passed / 2 failed**（2 红为登记在册存量红：`ac_31_project_lifecycle_ui` / `ac_33_34_archived_project_ui`） |
| **前端基线** | `npm run build` ✓；`npm run lint` **33 warnings / 0 errors**（本期零新增） |
| **契约基线** | `EXPECTED_ENDPOINTS = 21`、`EXPECTED_PAIRS = 38` → 目标 **22 / 39**（T310b） |
| **干净库 / e2e 库** | `aitest_copilot_clean` / `aitest_copilot_e2e`（`scripts/run_e2e.py` 自动处理） |
| **已知存量红** | e2e：`test_ac_31_project_lifecycle_ui` · `test_ac_33_34_archived_project_ui`（不修、不阻塞交付）；后端 18 期全量为 0 failed |
| **决策状态** | **D1 ~ D15 全部 ✅ 已拍板**（spec §3.0 / §3.0.1）；执行期无待定项 |

### 0.1 本期总红线（每个 Task 都要守；完整定义见 spec §0 / plan §4）

| # | 红线 | 怎么验 |
|---|---|---|
| **R19** | 全界面可读性：内部枚举 / 机器码 / 裸 ID 禁上界面（来源标注、分析批次 id 同样适用） | e2e + 截图（AC-525 / 528 / 530） |
| **R20** | 零物理删除、存量不回填：provenance 只增不改；不批量回填存量四字段 | `git diff` 扫 delete + 行数断言 |
| **R22** | 历史迁移零改动（`0045` 及以前） | `git diff` 迁移范围为空 |
| **R24** | 语义补全调用次数不变 | 调用数断言 |
| **R25** | 契约锚点同步：apply 响应 3 具名字段 + 新读端点 `field-provenance` 纳管（21→22 / 38→39）+ 变异 | 契约脚本 + 变异 |
| **R28** | 推导调用次数不变（阶段 1：N 章 = N 次） | `baseline_derives.call_count` / 调用数断言（AC-531 / AC-533） |
| **R29** | 既有 testid 零改名；改断言不删用例 | `git diff -U0 web/src/pages` + e2e grep |
| **R30** | 单任务代码+测试 ≤ 5 文件 | 逐提交 `git diff --stat` |
| **R33** | 契约键两处完全相等 | 单测 |
| **R42** | 回写抽取调用口径：≤1 次/apply、不重试、不按行循环；失败/非法整批不写并明确报错 | 单测（AC-522） |
| **R44** | 模型 vs 代码分工：模板规则强化 + 阶段 2 全局归并 = 模型主判；代码兜底仅空模块剪枝 + 同名/明确映射（不扩中文接口功能归并、不引入相似度枚举） | 单测 + 注释断言 + AC-535 + AC-537 |
| **R45** | （D2 / B3）阶段 2 全局归并调用豁免：固定 +1 次，总调用 = 章数 + 1，`baseline_derives.call_count` 与 `baseline.derive.run` 审计 JSON `model_call_count` 两处对照；R28 本条不动 | 调用数断言（AC-533） |
| **R46** | （D3 / D4）回写不丢信息：`function_desc` 不整段替换；`api_info` 只接受四段结构；原值逐字保留；`CONFIRM_REQUIRED` 退役 | 单测（AC-520 / 521 / 522 / 523 / 540） |
| **R47** | （D6 / B1）provenance 只记录本次写入片段（截断后），不写字段全量；19 期只写回写来源；不物理删除 | 单测（AC-524） |
| **R48** | （D7 / S2）基线刷新不整页 reload、不轮询、不 remount：不 `location.reload()`；事件订阅重取 + 清空 points 缓存并重取已展开功能点 | e2e（AC-527） |
| **R49** | （D13 / B4；**已确认保留**）`LLMRequest.temperature` 默认 `None` 不传；仅推导链路显式传 0；模型参数写进审计 JSON；既有 `test_openai_compat.py` 改断言不删用例；provider 不支持固定时验收记录显式标注「不可复现」，禁止假绿 | 单测 + 审计 JSON 断言（AC-541）+ AC-532 判定记录 |

### 0.2 本期执行的特殊约定

| # | 约定 | 说明 |
|---|---|---|
| 1 | **按 T 号顺序逐个推进**，每个 Task 一个提交 | 例外：T325a / T325b 按方案稿 §12 约定在 T324 收官前执行（执行序列见 §3）；不得跳号回头 |
| 2 | **先回填再汇报** | 每 Task 完成先回填 tasks §5 / §6，按需事实修正 spec / plan，再停下汇报 |
| 3 | **文件数口径** | R30 只计代码 + 测试文件；三件套 / 记录文档回填不计入 |
| 4 | **0046 一条迁移吃三组** | provenance 表 + `call_count` 列 + 模板 V6 全在 T309；**T317 不再改模板**（S6）；降级逐字还原 V5 |
| 5 | **模板正文改动走迁移** | 不手工改存量库；V5 常量逐字抄自 `0045` 并单测钉住 |
| 6 | **既有断言修改** | 按 spec §7.1 登记清单执行（不删用例，逐条记偏差）；清单外若遇既有断言红 → 先停手汇报 |
| 7 | **契约变更集中在 T310b** | T310a 不改契约（端点未纳管）；T310b 一次改锚点 + is_tracked + PAIRS + TS，保绿 |
| 8 | **既有 testid 零改名** | 新增 testid 只增不改；展示项删除需逐条 grep e2e 并登记 |
| 9 | **无新增运行时依赖**（N5） | 不引入向量库 / 编排框架 / 新 npm 包 |
| 10 | **真实模型不可假绿** | T322 / T324 必须如实记录；provider 不支持固定 / 无凭据时显式标注，不伪造通过 |

---

## 1. 执行约定

> **引用** `specs/验证约定.md`（铁律），不复制。

### 1.1 通用

1. 开跑前环境自检：`.\.venv\Scripts\python.exe scripts\dev_check.py`（跑 e2e 加 `--expect-db e2e`）。
2. 任何连库 / 迁移命令先显式设 `$env:DB_DSN`（不设默认连开发库 / 远程库）；迁移命令串行。
3. 后端全量必须串行（`-n auto` 会 Deadlock）；用 `--junitxml` 读数字；不在命令行重复给 `-q`。
4. 严禁修改既有测试来「强行通过」；清单外既有断言红 → 先停手向用户说明。
5. 每 Task 完成后先回填 `tasks.md` §5 / §6 + `spec.md` / `plan.md` 按需事实修正，再停下汇报。
6. 推进顺序：**只按 §2 的 T 号升序（= 执行序列）**，每 Task 一个提交；T325a/T325b 在 T324 收官前。
7. 单任务改动文件数 ≤ 5（代码 + 测试）；超 5 先停手，按 `specs-planning` 拆分规则登记 §6.1。

### 1.2 前台验证约定（本期有前端改动 → 必做）

**三层口径，缺一不可**（`specs/验证约定.md` §4）：

| 层 | 做什么 | 落哪 |
|---|---|---|
| ① **e2e 用例** | 断言写进 `tests/e2e/`，实跑不许推断 | `tests/e2e/test_*.py`（入库） |
| ② **一次性截图核对** | 起 e2e 环境跑完整链路，**逐张看截图**确认无折行 / 错位 / 空白 | `.screenshots/T<n>/`（文件名含 AC 编号） |
| ③ **红线专项** | 行高 ≤ 40px、`scrollWidth > clientWidth`、界面无裸 id / 原码、testid 零改名 | 每个 Task 的「实跑核对点」 |

**起环境 / 清场**：
- 启动 e2e 环境：`& .\.venv\Scripts\python.exe scripts\run_e2e.py -- -k "<用例关键字>"`（脚本自动设 `DB_DSN` 指向 e2e 库并断言隔离；手工起服务必须显式设 `$env:DB_DSN`）。
- 造数登记：会写库的验证先圈定数据并登记项目 ID / 用途，告知用户「这几条是我造的，请勿同时操作」。
- 收尾清场：新表 `baseline_field_provenance` 需在 `cleanup_e2e_data` 清理清单内（T309 / T324 核对；`FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效）。

**本期带的「🖥 前台验证」Task**：T308 · T311 · T312 · T313a/T313b（e2e 在 T313b）· T314 · T315 · T318 · T321a ~ T321e（e2e 在 T321a / T321b 及既有回归）· T325a · T325b。

### 1.3 迁移 0046 的特殊约定（T309）

1. 转运维口径：按 `check_migrations.py --strict` 要求逐列中文 COMMENT，新表整表检查、既有表加列用 `--skip-upgrade` 定点核。
2. 模板 V6 只追加两处，**V5 常量逐字复制并在单测钉住 == `0045` 常量**；`downgrade` 逐字还原 V5 + `version_no=5`。
3. 遵守迁移铁律：同一口径升/降用两个常量；连库命令串行；pytest 内跑 alembic 用子进程。
4. 降级断言独立写：`baseline_field_provenance` 表消失 + `call_count` 列消失 + 模板正文 == V5 + `version_no == 5` + 其余表结构不变。
5. 变更后跑 `check_migrations.py --strict` + `check_migration_roundtrip.py`。

---

## 2. 任务拆分（按执行顺序；`### T<n> · 标题`）

### T306 · 回写字段语义校验（`api_info` 四段结构 + 409 `FIELD_MISMATCH`）

> **对应 AC**：AC-522 · **红线**：R42 / R46 / R30 · **归属**：19-E6 / D5

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（3 文件）** | 改：`app/incremental/apply.py` · `app/incremental/service.py` · `tests/incremental/test_match_apply_writeback.py` |
| **做什么** | ① `apply.py` 新增纯函数 `_is_api_info_block(text)`：判断是否四段结构（接口路径 / 请求方式 / 请求数据 / 返回数据；容忍顺序/全半角标点，但必须四段齐全且非约束类句子）；**同文件同步**把 `api_info` 四段结构写进 `WRITEBACK_SYSTEM_PROMPT`（`apply.py:112-124`）——**抽取契约与校验判据同源**（否则模型自由输出 → 校验大面积不过 → 整批 409 整批不写，把 P0 缺陷变成不可用）；新增 `MatchWritebackFieldMismatch(AppError)`（409 / `MATCH_WRITEBACK_FIELD_MISMATCH`，`detail` 含被拦字段 / 原因 / 原句）；② `service.py` `apply_match_results`：在 `plan_writeback` 之前对本次抽取的 `api_info` 做语义校验，任一条不通过 → 抛 `MatchWritebackFieldMismatch`（**整批不写**：不写字段 / 标签 / revision，不静默转落 `constraints`）；③ 校验只作用于本次新写入值（不校验存量）；④ 单测：抽取 prompt 含四段结构定义（**契约与校验同源**）；约束句进 `api_info` → 409 + 零写入；合法四段 → 通过；存量自由文本不校验；调用次数仍 ≤1（R42） |
| **不改什么** | 不改 `WRITEBACK_FIELDS` 白名单；不改抽取 prompt 以外逻辑；不新增端点；不做四字段追加规则（T307） |
| **验证命令** | `.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_apply_writeback.py`；`check_frontend_contract.py`（仍 21 / 38） |
| **实跑核对点** | 新增用例全绿；旧有 apply 用例（若有）按新错误码更新断言不删用例；变异 M1（删 `_is_api_info_block` 调用）→ AC-522 用例红后还原 |
| **红线自检** | R42（整批不写 + 明确报错）· R46（不丢信息）· R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`app/incremental/apply.py`（新增 `API_INFO_SEGMENTS` 四段常量 → **同时**喂给 prompt 与判据；`_API_INFO_CONTRACT_LINES` 由同一常量生成 prompt 的四段示例行；纯函数 `_is_api_info_block(text)`（四段齐全 / 顺序不限 / 全半角标点容忍 / 段外有别的文字即判否）；`WRITEBACK_SEMANTIC_RULES` 字段级规则表（**只对 `api_info` 有结构判据**，其余三字段是自由文本 → 代码不做语义主判）；`find_writeback_field_mismatches(extracted)` 逐 target 逐字段收集被拦明细（`field` / `reason` / `text`）；`MatchWritebackFieldMismatch(AppError)` 409 / `MATCH_WRITEBACK_FIELD_MISMATCH`；`WRITEBACK_REASON_FIELD_MISMATCH` 原因文案（中文整句，前端单列说明块直接展示）；`WRITEBACK_SYSTEM_PROMPT` **同文件同步**写明四段结构（**F2 契约与判据同源**）；`__all__` 同步）；`app/incremental/service.py`（`apply_match_results` 在 `plan_writeback` **之前**调 `find_writeback_field_mismatches`，任一条不过 → 抛 `MatchWritebackFieldMismatch`；抛点在**任何写操作之前** → 天然零写入）；`tests/incremental/test_match_apply_writeback.py`（新增 6 用例 + 既有 AC-516 用例的 `api_info` 夹具改为四段结构，见 §6.2 D-1）。未改 router / schema / 契约锚点 / `WRITEBACK_FIELDS` 白名单 / `plan_writeback` 比较逻辑（T307）。
  - **命令与结果**：`pytest tests/incremental/test_match_apply_writeback.py` → **17 passed / 0 failed**（改动前 11 passed / 0 failed）；相关回归 `pytest tests/incremental` → **1476 passed / 0 failed**（exit 0）；`python scripts/check_frontend_contract.py` → **全部 OK（exit 0）**，端点 **21** / PAIRS **38** 不变（本任务零契约变更）。纯后端、未改前端与契约，无需 build / lint / e2e。
  - **AC-522 逐条证据**：① 抽取把约束句「登录失败响应应包含剩余失败次数」写进 `api_info` → 抛 `MatchWritebackFieldMismatch`（`code == "MATCH_WRITEBACK_FIELD_MISMATCH"`、`status_code == 409`）；② detail 含被拦字段 / 原因 / 原句：`detail[0]["field"] == "api_info"`、`detail[0]["text"] == 原句`、`detail[0]["reason"]` 为中文原因整句；③ **整批不写**：同批另一目标那条**完全合法**的 `constraints` 也没写（`function.constraints` 保持原值、`point.constraints is None`、`version_no` 不变）、标签 0 条、revision 数不变（**不建 revision**）、`baseline.function.update` / `baseline.feature_point.update` / `incremental.match.writeback` 三类审计全 0 条；④ **不静默转落 `constraints`**：约束句没被写进任何字段；⑤ R42：模型**只调 1 次**、不重试（`len(provider.calls) == 1`）；⑥ **校验顺序不可颠倒**：存量 `api_info` 与待写值**内容也不同**时，报的是 `FIELD_MISMATCH` 而**不是** `CONFLICT`（用例 `test_ac_522_semantic_check_runs_before_comparison`）；⑦ **只校验本次新写入值**（D5 ③）：存量自由文本 `api_info`（`登录接口 POST /api/auth/login`）+ 待写合法四段 → 报的是 `MATCH_WRITEBACK_CONFLICT`（内容不同）而**不是** `FIELD_MISMATCH`，存量自由文本不被打回；⑧ **合法四段通过**（AC-521 后端段）：四段各占一行写入 `function.api_info`，`writeback_written_fields == ["api_info"]`；⑨ **F2 同源**：prompt 含四段全部段名（逐段断言）、判据认的四段 == `API_INFO_SEGMENTS`（同一常量）、prompt 里给模型看的示例格式本地判据也认。
  - **变异 M1 被捕获**：删掉 `_is_api_info_block` 校验（把 `WRITEBACK_SEMANTIC_RULES` 的 `api_info` 规则摘掉）→ AC-522 两条用例**红**（`test_ac_522_constraint_sentence_in_api_info_blocks_whole_batch`：`DID NOT RAISE MatchWritebackFieldMismatch`；`test_ac_522_semantic_check_runs_before_comparison`：误报成 `MatchWritebackConflict`）→ **还原后 17 passed**。
  - **红线自检**：R42（≤1 次/apply、不重试、不按行循环；语义校验不过 → 整批不写 + 明确报错 409 + 零模型调用）✓；R46（`api_info` 只收四段结构；不静默转落 `constraints`；原值逐字保留不受影响——存量不校验）✓；R30（**3 文件**，代码+测试 ≤5）✓；R19 / R29（本任务零前端改动：未动 `web/src/**`，无 testid 改名；后端 409 码与中文原因文案不进界面，界面呈现归 T308）✓；R44（模型负责语义判断与内容生成 → prompt 四段契约；代码只做**结构边界校验**与兜底，不做语义主判，`WRITEBACK_SEMANTIC_RULES` 只对 `api_info` 有结构判据）✓。

---

### T307 · 四字段统一「保留 + 追加」+ 500 保原值截断

> **对应 AC**：AC-520 / AC-521 / AC-523 / AC-540（后端计算段） · **红线**：R46 / R42 / R30 · **归属**：19-E6 / D3

| 项 | 内容 |
|---|---|
| **前置** | T306 |
| **产出（3 文件）** | 改：`app/incremental/apply.py` · `app/incremental/service.py` · `tests/incremental/test_match_apply_writeback.py` |
| **做什么** | ① `plan_writeback_field`：删除 `function_desc` 整段替换分支（`final = "\n".join(incoming_lines)`），四字段统一为 `原有行 + 新增行（逐行去重）`；空现有时直接写；相同去重；不同且未确认 → `confirm`（`reason=append_conflict`）；确认后追加；② 截断：`_clip_keep_original(existing, appended)` —— 原值行逐字保留，追加行从**尾部**截到 500；收集 `truncated_fields`（字段名）；③ `MatchWritebackConfirmRequired` 退役（不再抛出；保留类可删则删）；`MatchApplyOutcome` 增 `writeback_truncated_fields`（内部字段，API 暴露在 T310b）；④ 单测：`function_desc` 原值保留 + 追加；同值去重；超限截断保原值；四段 `api_info` 合法追加；AC-523 确认后追加 |
| **不改什么** | 不改语义校验（T306）；不改响应 schema / 契约（T310b）；不改标签 / revision / 审计骨架 |
| **验证命令** | `.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_apply_writeback.py` |
| **实跑核对点** | AC-520/521/523 断言全绿；变异 M2（恢复整段替换 / 截头）→ 对应用例红后还原；确认分支不再出现 `CONFIRM_REQUIRED` |
| **红线自检** | R46（原值逐字保留）· R42（≤1 次调用、整批语义）· R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`app/incremental/apply.py`（`plan_writeback_field` 删掉 `function_desc` 整段替换分支 → 四字段统一「保留原值 + 换行追加 + 逐行去重」；`WritebackFieldPlan` 增 `truncated: bool`；新增 `_clip_keep_original(existing_text, appended_lines)`（**原值逐字保留、只从追加尾部截到 500**；原值已占满 500 时追加整段丢弃、原值仍逐字保留）；`plan_writeback` 改为返回 `(待写, 冲突, 被截断字段名)`，`conflicts` 的 `reason` 统一 `append_conflict`；删除 `WRITEBACK_REASON_OVERWRITE` / `MatchWritebackConfirmRequired` 类（`__all__` 同步移除））；`app/incremental/service.py`（`plan_writeback` 3 元组解包；删掉 `MatchWritebackConfirmRequired` 抛错分支 → 冲突一律 `MatchWritebackConflict`；`MatchApplyOutcome` 增 `writeback_truncated_fields`（**内部字段**，API 暴露归 T310b）并在两处 return 传入）；`tests/incremental/test_match_apply_writeback.py`（新增 6 用例；2 条 T303a 既有用例按新口径改断言**不删用例**，见 §6.2 D-3；**T306 的 6 条用例一字未改**）。未改：`WRITEBACK_FIELDS` 白名单、语义校验（T306）、响应 schema / 路由 / 契约锚点、标签 / revision / 审计骨架。
  - **命令与结果**：`pytest tests/incremental/test_match_apply_writeback.py` → **23 passed / 0 failed**（改动前 17：+6 新增用例）；相关回归 `pytest tests/incremental` → **1482 passed / 0 failed**（exit 0，较 T306 的 1476 +6）；`python scripts/check_frontend_contract.py` → **exit 0**（端点 21 / PAIRS 38 不变）。纯后端、未改前端与契约，无需 build / lint / e2e。
  - **AC-520 逐条证据**：① 给定 `function_desc` = 「用户输入账号和密码完成登录。」、待写 = 「处理账号密码登录失败，返回剩余可尝试次数提示。」 → **首次 409 `MATCH_WRITEBACK_CONFLICT`**（detail `{"field":"function_desc","existing":原句,"incoming":新句,"reason":"append_conflict"}`），**不再是 `CONFIRM_REQUIRED` / `function_desc_overwrite`**；未确认零写入（字段不变、version_no 不变、无标签）；② `confirm=true` + `confirm_fields=["function_desc"]` → 字段值 == **原值 + `\n` + 新句**，原值逐字不变（`split("\n")[0] == 原句`），`version_no` +1，`writeback_written_fields == ["function_desc"]`，`writeback_truncated_fields == []`，`writeback_needs_confirm == []`；③ 归一化同值去重：`function_desc` 与存量相同（带前后空白/CRLF）→ 不写字段、`version_no` 不变、不建新 revision（复用既有 submitted）、无 `baseline.function.update` / `incremental.match.writeback` 审计。
  - **AC-540 逐条证据**：① 原值 480 字 + 追加两行（`10 + 1 + 10 = 21` 字）→ 确认后 `final[:480] == 原值`（原值逐字保留、一个字符未动）、`len(final) == 500`、`final == 原值 + "\n" + 追加[:19]`（**只从追加尾部截**）、`outcome.writeback_truncated_fields == ["constraints"]`、`writeback_written_fields == ["constraints"]`；② 原值已占满 500 + 追加 6 字 → `final == 原值`（追加整段丢弃、原值逐字保留）、`writeback_truncated_fields == ["expected_results"]`；③ 未超限（四段 `api_info` 追加，见 AC-523）→ `writeback_truncated_fields == []`。
  - **AC-523（后端段）逐条证据**：① 存量 `api_info` = 四段 A、待写 = 另一段四段 B（内容全不同）→ 409 `MATCH_WRITEBACK_CONFLICT`（detail `field=api_info` / `existing=A` / `incoming=B` / `reason=append_conflict`），零写入；② `confirm=true` + `confirm_fields=["api_info"]` → `api_info == A + "\n" + B`（**原四段逐字保留在前**，`split("\n")[:4] == A`）、`writeback_written_fields == ["api_info"]`；③ 全链路不出现 `MATCH_WRITEBACK_CONFIRM_REQUIRED`（`apply.py` 已无该错误类，模块内 `AppError` 子类码集合不含它）。
  - **AC-521（回归）**：`api_info` 为空 + 合法四段 → 写入成功且四段各占一行（T306 用例 `test_ac_522_api_info_four_segment_block_passes` 仍绿，未改）。
  - **变异 M2 被捕获**：**M2a** 恢复 `function_desc` 整段替换（`final = "\n".join(incoming_lines)`）→ **3 条用例红**（`test_ac_520_function_desc_keeps_original_and_appends`：`'新句' == '原句\n新句'` 不成立；两条 T303a 既有用例同步红）→ 还原；**M2b** 截断改为**截头**（`combined[-500:]`，丢弃原值头部）→ **2 条 AC-540 用例红**（原值首位被丢、`final[:480] != 原值`）→ 还原；还原后 **23 passed**。① 注：首版变异点写成 `combined[:500]`，与正确实现等价（本来就是「保留头部」）→ **假绿**（无效变异点），已按「变异点必须能真触发错误路径」改用 `combined[-500:]` 后捕获，见 §6.2 D-4。
  - **红线自检**：R46（`function_desc` 不再整段替换；四字段一律「保留原值 + 追加」；500 截断保原值优先、原值逐字保留；`CONFIRM_REQUIRED` 已退役）✓；R42（≤1 次/apply、不重试、不按行循环；冲突整批不写 + 明确 409；模型调用次数不变）✓；R30（**3 文件**，代码+测试 ≤5）✓；R19 / R29（本任务零前端改动；后端错误码与 `detail.reason` 为中文整句，界面呈现归 T308）✓；R44（四字段「保留 + 追加」是代码侧**写入规则**，不替代模型语义判断；未新增语义主判）✓。

---

### T308 · 二次确认弹窗重做 + 两码分支 + `CONFIRM_REQUIRED` 退役（前端）

> **对应 AC**：AC-520 / AC-522 / AC-523（前端段） · **红线**：R29 / R19 / R30 · **归属**：19-E6 / D3 / B5

| 项 | 内容 |
|---|---|
| **前置** | T306 · T307 |
| **产出（3 文件）** | 改：`web/src/pages/MatchAnalysisPanel.tsx` · `web/src/api/client.ts` · `tests/e2e/test_match_writeback_ui.py` |
| **做什么** | ① `MatchAnalysisPanel.tsx`：`writebackConfirm` 只在 `MATCH_WRITEBACK_CONFLICT` / `writeback_conflicts` 时弹**二次确认弹窗**，每字段展示「新增 N 行（`+` 前缀 + 浅色底）+ 原有内容保留」；不再有「确认覆盖」文案；② 新增 `writebackMismatch` state：收到 `MATCH_WRITEBACK_FIELD_MISMATCH` → 单列说明块（列出被拦字段 / 原因 / 原句；不显示「确认写入」、不弹二次确认）；③ `client.ts` `CODE_TEXT`：删除 `MATCH_WRITEBACK_CONFIRM_REQUIRED` 中文映射，新增 `MATCH_WRITEBACK_FIELD_MISMATCH` 中文；未知码中文兜底；④ e2e 更新 `test_match_writeback_ui.py`：改断言不删用例（弹窗标题/文案改新口径；`CONFIRM_REQUIRED` 不再出现；新增 FIELD_MISMATCH 单列说明块用例） |
| **不改什么** | 既有 testid `match-writeback-confirm-modal/cancel/ok` **零改名**；不改 apply 成功回执字段；不改后端 |
| **验证命令** | `python scripts/check_frontend_contract.py`；`npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_match_writeback_ui"` |
| **实跑核对点** | e2e 全绿（改断言不删用例）；`npm run lint` 33 warnings / 0 errors（零新增）；变异 M10（FIELD_MISMATCH 走二次确认弹窗）→ e2e 红后还原 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 增量分析 Tab → 应用变更 → 触发 CONFLICT → 弹二次确认弹窗`；另构造 FIELD_MISMATCH → 单列说明块。<br>**截图落哪**：`.screenshots/T308/`（文件名含 AC-520 / AC-522 / AC-523）。<br>**断言哪几处**：`match-writeback-confirm-modal` 可见、新增行 `+` 前缀与「原有内容保留」文案可见、旧「确认覆盖」文案不存在；`match-writeback-mismatch-block` 可见且无确认写入按钮；页面无 `MATCH_WRITEBACK_*` 原码；弹窗 1024 视口不折行不溢出。 |
| **红线自检** | R29（testid 零改名 / 改断言不删用例）· R19（无原码）· R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`（① `PendingWritebackConfirm` 去掉 `code` 字段 → 弹窗标题恒为「确认追加回写内容并应用？」，**删掉「确认覆盖现有内容并应用？」标题分支**；② 弹窗重做：每字段展示「原有内容保留」标签（`match-writeback-confirm-keep-original`）+ 原值 + 「新增 N 行」块（`match-writeback-confirm-added-{i}`，每行 `+ ` 前缀 + 浅绿底 `#f6ffed`），新增 `writebackAddedLines()`（归一化口径与后端 `normalize_writeback_lines` 一致、逐行去重、剔除已有行）；③ **新增 `writebackMismatch` state + 单列说明块**（`Alert` warning，`match-writeback-mismatch-block`，列被拦字段 / 原因 / 原句 + 「知道了」`match-writeback-mismatch-block-ok`，**不弹二次确认、无「确认写入」**）；④ `submitApply` 两码分支：`MATCH_WRITEBACK_CONFLICT` → 二次确认；`MATCH_WRITEBACK_FIELD_MISMATCH` → 单列说明块；**删掉 `MATCH_WRITEBACK_CONFIRM_REQUIRED` 分支**；`WRITEBACK_REASON_LABEL` 删 `function_desc_overwrite`）；`web/src/api/client.ts`（`CODE_TEXT` **删** `MATCH_WRITEBACK_CONFIRM_REQUIRED`、**加** `MATCH_WRITEBACK_FIELD_MISMATCH: '回写内容不符合字段要求，本次未写入任何内容'`；未知码仍走 `errorMessage` 中文兜底「请求失败」，不露原码）；`tests/e2e/test_match_writeback_ui.py`（3 条既有用例改断言不删用例，见 §6.2 D-6/D-7；新增 3 条 T308 用例，`@pytest.mark.task("T308")`）。**未改**：`match-writeback-confirm-modal/cancel/ok` 与 `conflict-item/field/existing-{i}` testid 零改名；apply 成功回执文案/字段零改；后端零改；`api/index.ts` 零改（T310b）。
  - **命令与结果**：`python scripts/check_frontend_contract.py` → **exit 0**（端点 21 / PAIRS 38 不变）；`npm run build` → **✓**（3236 modules）；`npm run lint` → **33 warnings / 0 errors**（与基线一致，零新增）；`python scripts/run_e2e.py -- -k "test_match_writeback_ui" -q --no-header` → **6 passed / 0 failed**（改前 3 + 新增 3）；相关 e2e 回归 `-k "test_match_writeback_ui or test_ac_516_apply"` → **8 passed / 0 failed（exit 0）**（含 `test_match_apply_writeback_e2e.py` 2 条）。
  - **🖥 前台验证（实跑截图）**：`.screenshots/T308/` 6 张 —— `test_ac_520_...-AC-520-confirm-modal.png`（弹窗：标题「确认追加回写内容并应用？」/ 字段「功能描述」/ 「原有内容保留」+ 原值 / 「新增 1 行：+ 处理账号密码登录失败，返回剩余可尝试次数提示。」/ 无「确认覆盖」）、`...-AC-520-confirm-modal-1024.png`（1024 视口弹窗不溢出：包围盒在视口内 + `scrollWidth <= clientWidth`）、`...-AC-520-confirm-appended.png`、`...-AC-523-api-info-confirm.png` / `...-AC-523-api-info-appended.png`、`...-AC-522-mismatch-block.png`（单列说明块：被拦字段「接口信息」/ 中文原因 / 原句 / 「知道了」；页面无 `MATCH_WRITEBACK_*`、无 `api_info` 原码字段名）。
  - **AC-522（前端段）逐条证据**：① 抽取把约束句写进 `api_info` → 409 `MATCH_WRITEBACK_FIELD_MISMATCH` → **单列说明块** `match-writeback-mismatch-block` 可见，含被拦字段（「接口信息」，中文，不露 `api_info`）/ 原因（中文整句，含「四段结构」）/ 原句（「登录失败响应应包含剩余失败次数」）；② **不弹二次确认**：`match-writeback-confirm-modal` 计数 0；**不显示「确认写入」**：`get_by_role("button", name="确认写入")` 计数 0；③ **整批不写**：`api_info` 仍为 `null`、`constraints` 仍「旧约束」、标签 0、映射 0、submitted revision 0（approved 仍 1）、`incremental.match.writeback` 审计 0；④ 页面可见文本无 `MATCH_WRITEBACK` 原码、无 `api_info` 字段名（R19）；⑤ 点「知道了」后说明块消失；⑥ 无 detail 的 `FIELD_MISMATCH` 不弹说明块，走 `CODE_TEXT` 中文兜底（既有 `code_text` 用例第 ② 步）。
  - **AC-520（前端段）逐条证据**：① 409 `MATCH_WRITEBACK_CONFLICT` → 二次确认弹窗：标题「确认追加回写内容并应用？」，**不再出现「确认覆盖」/「覆盖现有」文案**；② 每字段展示「原有内容保留」（`match-writeback-confirm-keep-original` 可见且文案为「原有内容保留」）+ 原值「用户输入账号和密码完成登录。」+ 「新增 1 行」块（`match-writeback-confirm-added-0` 含 `+ 处理账号密码登录失败，返回剩余可尝试次数提示。`，`+` 前缀 + 浅绿底）；③ 未确认前整批不写（字段未变、标签 0）；④ 确认后字段值 = 原值 + `\n` + 新句（**原值逐字保留**），成功提示「已应用 1 条变更并回写字段 功能描述（模型调用 1 次）」；⑤ 1024 视口弹窗包围盒在视口内且无横向溢出。
  - **AC-523（前端段）逐条证据**：① 存量 `api_info` = 四段 A、待写 = 另一段四段 B（全不同）→ 409 `MATCH_WRITEBACK_CONFLICT` → 弹窗字段「接口信息」、「原有内容保留」+ 原四段、「新增 4 行」块含 `+ 接口路径：/api/auth/login/v2` / `+ 请求方式：PUT`；② 未确认零写入（`api_info == A`、标签 0）；③ 确认后 `api_info == A + "\n" + B`（原四段逐字保留在前）；④ 全链路无 `MATCH_WRITEBACK_CONFIRM_REQUIRED`（`client.ts` 已删该码映射；既有 `code_text` 用例第 ③ 步把该码当未知码断言中文兜底「请求失败」且不露原码）。
  - **变异 M10 被捕获**：把 `MATCH_WRITEBACK_FIELD_MISMATCH` 也路由到二次确认弹窗（改成 `setWritebackConfirm(...)`）→ `-k test_ac_522_writeback_ui_field_mismatch_block` **红**（`match-writeback-mismatch-block` element not found，exit 1）→ 还原后 e2e **8 passed**、lint 33/0、build ✓。
  - **红线自检**：R29（`match-writeback-confirm-modal` / `-cancel` / `-ok` **零改名**；3 条既有 e2e 用例改断言不删用例；`conflict-incoming-{i}` 的删除已逐条 grep e2e 并登记 §6.2 D-6）✓；R19（界面只出中文：字段中文名 / 中文原因 / 「知道了」；无 `MATCH_WRITEBACK_*`、无 `api_info`、无 `constraints` 原码——e2e 逐条断言）✓；R30（**3 文件**，代码+测试 ≤5）✓；R46（确认弹窗明示「原有内容保留」，新增行 `+` 前缀；无从「覆盖」入口）✓。

---

### T309 · 迁移 `0046`（provenance 新表 + `baseline_derives.call_count` + 推导模板 V6）

> **对应 AC**：AC-534 / AC-538 / AC-539 · **红线**：R22 / R20 / R30 · **归属**：19-E5 · 19-E2 / D6 / B3 / S6

| 项 | 内容 |
|---|---|
| **前置** | 无（可与 T306 ~ T308 并行；按号顺序执行） |
| **产出（4 文件）** | 新建：`migrations/versions/0046_baseline_field_provenance_and_derive_v6.py` · `tests/migrations/test_0046_baseline_field_provenance_and_derive_v6.py`；改：`app/models/baseline.py`（+`BaselineFieldProvenance` ORM，comment 逐字一致）· `app/models/baseline_derive.py`（+`call_count`） |
| **做什么** | ① 新表 `baseline_field_provenance`（spec §4.1 全字段 + 索引 + 三 CHECK，`ck_bfp_field` 含 `'description'`）；② `ALTER TABLE baseline_derives ADD COLUMN call_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '...'`；③ 模板 `prompt_templates id=3` V5→V6：只追加规则 13 追加句 + 【空模块禁止】句（V5 原句逐字保留），`version_no` 5→6；迁移内逐字抄 V5 常量（单测断言 == `0045` 常量）；④ `downgrade`：删表 + 删列 + 正文逐字还原 V5 + `version_no=5`；⑤ 迁移测试：revision 链 / DDL 断言 / V5 常量相等 / V6 追加句 / V5 原句保留 / 往返 / 新库 / 存量不回填；⑥ 检查 e2e `cleanup_e2e_data` 是否需补新表（补在测试清理清单或由 T324 统一核对，登记） |
| **不改什么** | 不改 `0045` 及更早迁移；**零变更既有表其它列**；T317 不再改模板；不批量回填存量 |
| **验证命令** | `alembic heads`（= `0046 (head)`）；`check_migrations.py --strict migrations/versions/0046_baseline_field_provenance_and_derive_v6.py`；`pytest tests/migrations/test_0046_baseline_field_provenance_and_derive_v6.py`；`pytest tests/migrations tests/common/test_migration_head.py tests/common/test_check_migrations.py`；真跑往返 `upgrade head → downgrade 0045 → upgrade head` |
| **实跑核对点** | 新库 `upgrade head`：表存在 + `call_count` 默认 0 + 模板 `version_no=6` 含两句追加；`downgrade 0045`：表消失 / 列消失 / 模板 == V5 / `version_no=5`；`0045` 文件零 diff；`check_migrations --strict` 0 ERROR / 0 WARN；变异（downgrade 不还原 V5 / 改写 V5 原句）→ 测试红后还原 |
| **红线自检** | R22（历史迁移零改动）· R20（存量不回填）· R30（4 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（5 文件，代码+测试 ≤5）**：**新建** `migrations/versions/0046_baseline_field_provenance_and_derive_v6.py`（rev `0046` / down `0045`；upgrade 三组：① 建表 `baseline_field_provenance`（11 列逐列中文 COMMENT + 表注释 + 主键 + `idx_bfp_target` / `idx_bfp_analysis` + 三 CHECK `ck_bfp_target_type` / `ck_bfp_field`（含 `'description'`）/ `ck_bfp_source_type`；**无外键、无软删列、不绑 `revision_id`**）→ ② `baseline_derives` 加 `call_count INT UNSIGNED NOT NULL DEFAULT 0`（comment 逐字）→ ③ 模板 V5→V6（`version_no` 5→6）；迁移内**逐字抄 V5 正文链路**（`DERIVE_SYSTEM_PROMPT_V5 == 0045` 的 V5）+ `compute_derive_upgrade/downgrade` 纯函数（幂等 / 拒绝手工改过的正文 / 拒绝版本不匹配）；downgrade 严格反序：模板逐字还原 V5 + `version_no=5` → 删列 → 删表）；**新建** `tests/migrations/test_0046_baseline_field_provenance_and_derive_v6.py`（19 用例）；改 `app/models/baseline.py`（+`BaselineFieldProvenance` ORM：11 列 comment 与迁移逐字一致、表 comment 一致、两索引 + 三 CHECK，`__all__` 同步）；改 `app/models/baseline_derive.py`（+`call_count`：`INTEGER(unsigned=True)` / `nullable=False` / `server_default=text("0")` / comment 逐字）；改 `tests/migrations/test_0045_derive_template_v5_field_examples.py`（head 断言适配，见 §6.2 D-9）。**未改**：`0045` 及更早迁移（`git diff -- migrations/` 空）、既有表其它列、T317 不改模板、未回填存量。
  - **命令与结果**：`alembic heads` → **`0046 (head)`**；`check_migrations.py --strict migrations/versions/0046_….py` → **0 ERROR / 0 WARN**；`pytest tests/migrations/test_0046_….py` → **19 passed / 0 failed**；`pytest tests/migrations tests/common/test_migration_head.py tests/common/test_check_migrations.py` → **113 passed / 0 failed**；`check_migration.py --table baseline_field_provenance --column baseline_derives.call_count` → **零漂移**（列与整表均 OK）；`pytest tests/baselines`（ORM 改动的相关回归）→ **327 passed / 0 failed**；`pytest tests/migrations/test_0046_… + test_0045_…`（还原后复跑）→ **34 passed**；`alembic current` → `0046 (head)`。
  - **AC-534 逐条证据**：① V5 常量逐字一致：`m0046.DERIVE_SYSTEM_PROMPT_V5 == m0045.DERIVE_SYSTEM_PROMPT_V5`（防漂移钉子）；② V6 **只追加两处**：`V6.replace(规则13追加句, "").replace(【空模块禁止】段, "") == V5`（证明除两处追加外 V5 原句一字不动）；规则 13 追加句接在原句「不要拿它当模块。」之后（同一行）；`【空模块禁止】` 在 V5 中不存在；V5 规则 1~13 锚点逐条在 V6 中；③ 规则 1~13 编号连续顺序不变（V6）；④ 纯函数：`5→6` 正确、`6→6` 幂等、正文被改 → 拒绝、版本不是 5 → 拒绝；⑤ head 模板 `version_no == 6` 且正文 == V6（含两句追加）。
  - **AC-538 逐条证据**：真跑 `downgrade 0045` → `baseline_field_provenance` 表**消失**（`information_schema.TABLES` 0 行）、`baseline_derives.call_count` 列**消失**、模板正文与 `0045` 的 V5 常量**逐字相等**、`version_no == 5`；再 `upgrade head` → 表回来、列回来、模板 == V6 且 `version_no == 6`（往返 PASS）；`compute_derive_downgrade(6, V6) == (5, m0045.DERIVE_SYSTEM_PROMPT_V5)`；降级拒绝错误版本 / 被改正文。
  - **AC-539 逐条证据**：① 新库验证（临时库 `aitest_copilot_t309_new`，root 建库 + 授权 → `alembic upgrade head` rc=0）：`baseline_field_provenance` 表存在、3 条 CHECK、索引 5 行（PRIMARY id + idx_bfp_target 3 列 + idx_bfp_analysis 1 列）、`baseline_derives.call_count` = `int unsigned / NO / 默认 '0' / comment 逐字`、模板 `version_no=6`、正文含规则 13 追加句与【空模块禁止】（验证后已 DROP 临时库）；② head 库上列/可空/类型/注释逐列与 11 列写死期望相等（`bigint unsigned` / `varchar(16|32|500)` / `datetime(3)`）；③ 无外键（`TABLE_CONSTRAINTS` FK 0 条）、无 `revision_id` / 软删列；④ 三 CHECK 名与子句：`ck_bfp_field` 含 `constraints/expected_results/function_desc/api_info/description`；⑤ ORM 与迁移一致（`check_migration.py` 零漂移）；⑥ 存量不回填：`call_count` 列 `DEFAULT 0` + ORM `server_default=0`（历史行读 0，无 UPDATE 语句）。
  - **变异（2/2 被捕获）**：**M-a**「downgrade 不还原 V5」（注释掉 downgrade 的 `_write_template`）→ `test_ac_538_round_trip_restores_v5_and_drops_ddl` **红**（`推导模板降级后 version_no 是 6，不是 5 —— 还原没生效`，exit 1）→ 还原；**M-b**「改写 V5 原句」（把副本里 `**接口本身不独立成功能**` 改成 `**接口本身可独立成功能**`）→ **5 条红**（V5 副本 != 0045 钉子 / V6 只追加断言缺锚点 / 降级还原 V5 / head == V6 / 往返）→ 还原；还原后 34 passed、`alembic current` = `0046 (head)`。
  - **红线自检**：R22（`0045` 及更早迁移**零改动**——`git diff --stat -- migrations/` 无既有迁移文件；`0045` 的 V5 未被改，改的只是 `test_0045` 的 head 断言）✓；R35（同源精神：迁移内 V5 副本与 0045 逐字相等、单测钉住；升/降各一份常量）✓；R20（零物理删除；存量 `call_count` 不回填、默认 0；provenance 只建表不灌数据）✓；R30（**5 文件**，代码+测试 ≤5——4 个产出文件 + `test_0045` 断言适配）✓；R31（迁移职责：本迁移为结构 + 模板合一条，按 T309 卡拍板，非「单一职责拆分」场景；降级断言分开写：模板 / 列 / 表逐条独立）✓。

---

### T310a · 回写写 provenance + provenance 读端点（后端）

> **对应 AC**：AC-524（写入段）/ AC-525（读接口段）/ AC-540（片段段） · **红线**：R47 / R20 / R19 / R30 · **归属**：19-E5 / D6

| 项 | 内容 |
|---|---|
| **前置** | T307 · T309 |
| **产出（5 文件）** | 改：`app/baselines/service.py`（`record_field_provenance` / `list_field_provenance`）· `app/baselines/schemas.py`（`FieldProvenanceOut` 9 键）· `app/baselines/router.py`（`GET /{project_id}/baselines/field-provenance`）· `app/incremental/service.py`（apply 写 provenance + outcome 3 字段）；新建：`tests/baselines/test_field_provenance.py` |
| **做什么** | ① `record_field_provenance(...)`：只 INSERT（`source_type='incremental_writeback'`，`content_fragment` = 本次实际追加的截断后片段，`source_analysis_id` = 本次分析，`source_document_id/version` 取分析关联文档）；不改不删；② `apply_match_results`：写基线字段后逐字段逐片段写 provenance（每字段每片段一行；只写新增片段，不写原有行）；outcome 增加 `writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields`；③ `list_field_provenance`（`_ensure_member` 口径：成员含访客可读，非成员 403 `NOT_PROJECT_MEMBER`；目标不存在 404）；④ 路由 Query `target_type` pattern `^(function|feature_point)$`、`target_id` int，响应 `list[FieldProvenanceOut]`；⑤ 单测：写入行数 / 片段截断一致 / 只写片段不写全量 / 读排序 / 权限（成员 / 访客 / 非成员） / 404 / 重提幂等不重复写 |
| **不改什么** | **不动契约脚本**（端点此时未纳管、前端未调用，契约仍 21 / 38）；不改 `ImpactReviewOut` / TS 类型（T310b）；不改 `audit_logs` 既有审计；不改 `matcher` / 标签 |
| **验证命令** | `pytest tests/baselines/test_field_provenance.py tests/incremental/test_match_apply_writeback.py`；`pytest tests/baselines`（回归） |
| **实跑核对点** | AC-524 写入行与片段逐字段断言绿；AC-540 截断片段 == 字段新增段；访客 200 / 非成员 403；契约脚本仍 21 / 38 绿 |
| **红线自检** | R47（只记片段 + 只写回写来源 + 不删）· R20（零物理删除）· R19（无裸 id 相关文案由 T311 验）· R30（5 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（5 文件，代码+测试 ≤5）**：`app/baselines/service.py`（`+PROVENANCE_SOURCE_WRITEBACK = "incremental_writeback"`；`+record_field_provenance(...)`：**只 INSERT**（`source_type` 固定回写来源），不改不删；`+list_field_provenance(...)`：先按 `target_type` 抛既有 404（`_load_function` / `_load_feature_point`），再按 `project_id + target_type + target_id` 过滤、`written_at, id` 升序，不套分页信封）；`app/baselines/schemas.py`（`+FieldProvenanceOut` **9 键**：`target_type/target_id/field_name/content_fragment/source_type/source_document_id/source_document_version_id/source_analysis_id/written_at`）；`app/baselines/router.py`（`+GET /{project_id}/baselines/field-provenance`：`target_type` Query `pattern="^(function|feature_point)$"`、`target_id: int`，`ensure_readable`（`_ensure_member`：成员含访客可读、非成员 403 `NOT_PROJECT_MEMBER`）→ 返回 `list[FieldProvenanceOut]`）；`app/incremental/service.py`（`MatchApplyOutcome` 增 `writeback_provenance_count` / `writeback_source_analysis_id`；`+_appended_writeback_fragment(existing, final)`；apply 写字段后逐字段写 provenance（`after != before` 才写、`fragment` 为空跳过）、`source_document_id/version` 与 `source_analysis_id` 取分析关联文档与分析 id；`writeback_provenance_count` 计数、`writeback_source_analysis_id = analysis.id if count else None`；`writeback_truncated_fields` 沿用 T307）；**新建** `tests/baselines/test_field_provenance.py`（7 用例）。**未改**：契约脚本 / `ImpactReviewOut` / TS 类型（T310b）、旧 `/analyses/{id}/apply`、审计骨架、`plan_writeback` 签名（见 §6.2 D-12）。
  - **命令与结果**：`pytest tests/baselines/test_field_provenance.py` → **7 passed / 0 failed**；`pytest tests/baselines/test_field_provenance.py tests/incremental/test_match_apply_writeback.py` → **30 passed / 0 failed**；回归 `pytest tests/baselines tests/incremental/test_match_apply_writeback.py` → **357 passed / 0 failed**（baselines 334 = 原 327 + 新 7，含 `test_match_apply_writeback.py` 23）；`pytest tests/incremental/test_match_api.py` → **48 passed / 0 failed**；`python scripts/check_frontend_contract.py` → **exit 0**（端点 21 / PAIRS 38 不变，本任务零契约变更）。
  - **AC-524 逐条证据**：① 写入行数：apply（function `constraints` 追加 + `function_desc` 直写 + feature_point `expected_results` 直写）→ `baseline_field_provenance` **3 行**、`outcome.writeback_provenance_count == 3`、`writeback_source_analysis_id == analysis.id`；且未确认（409 CONFLICT）时 **0 行**；② 每行 9 字段齐：`project_id` / `target_type` / `target_id` / `field_name` / `content_fragment` / `source_type == 'incremental_writeback'` / `source_document_id == analysis.document_id` / `source_document_version_id == analysis.document_version_id` / `source_analysis_id == analysis.id` / `written_at` 非空；③ **只写片段不写全量**：`constraints` 的 `content_fragment == "新增约束"`（字段全量是「原有约束\n新增约束」，两者不等）；直写字段 `content_fragment == 新值`；④ `version_no` +1（1→2）、双审计仍在（`baseline.function.update` 1 + `baseline.feature_point.update` 1 + `incremental.match.writeback` 1）、`category` 仍 `changed`、标签 2 条；⑤ **重提幂等不重复写**：同一批 confirm 再提 → 字段去重不再写 + 标签已存在 `DuplicateLabel`（既有 409 口径，SAVEPOINT 回滚）→ provenance 仍 **1 行**；⑥ outcome 3 字段齐（`writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields`）；⑦ 端到端：apply 后用读端点按 function / feature_point 分别读回 1 行，`content_fragment` 与 `source_analysis_id` 等一致。
  - **AC-540（片段段）逐条证据**：原值 480 字 + 追加两行超限 → 字段终值 500 字（原值逐字保留）；provenance 唯一一行 `content_fragment == 实际写入的追加段 == final[481:] == 追加文本[:19]`；`outcome.writeback_truncated_fields == ["constraints"]`、`writeback_provenance_count == 1`。
  - **AC-525（读接口段）逐条证据**：① 响应**直接是 list**（不套分页信封）；每项恰好 **9 键**（`set(item) == PROVENANCE_KEYS`）；② 排序：4 行按 `written_at` 升序（较早→较晚），同刻两行按 `id` 升序（`api_info` 在 `expected_results` 前）；③ 权限：项目管理员 / 成员 / **访客** 三身份均 **200** 且读到 1 行；**非成员 403 `NOT_PROJECT_MEMBER`**；④ 404：function 不存在 → `FUNCTION_NOT_FOUND`、feature_point 不存在 → `FEATURE_POINT_NOT_FOUND`；⑤ 422：`target_type=module` → 422。
  - **变异被捕获**：把 `record_field_provenance(... content_fragment=fragment)` 改成 `content_fragment=new_value`（写字段全量，违反 R47）→ **3 条红**（`test_ac_524_apply_writes_provenance_only_for_appended_fragments`：`'原有约束\n新增约束' == '新增约束'`；`test_ac_540_truncated_fragment_matches_written_appended_part`；`test_ac_524_http_read_after_apply_returns_rows`）→ 还原后复跑 **357 passed**、契约 exit 0。
  - **红线自检**：R47（只记追加片段、不写全量；只写 `incremental_writeback` 来源；只 INSERT 不删不改）✓；R20（零物理删除；只增 provenance 行；未回填存量）✓；R19（读端点只回机器值字段，界面文案 / 来源标注归 T311；无新增 UI）✓；R29（本任务零前端改动，无 testid 变动）✓；R30（**5 文件**，代码+测试 ≤5）✓。

---

### T310b · apply 响应 3 字段 + 契约锚点 21→22 / 38→39 + 前端类型

> **对应 AC**：AC-523（响应段）/ AC-524（响应段）/ AC-540（响应段） · **红线**：R25 / R33 / R30 · **归属**：19-E5 / B6 / S3

| 项 | 内容 |
|---|---|
| **前置** | T310a |
| **产出（5 文件）** | 改：`app/incremental/schemas.py`（`ImpactReviewOut` +3 字段）· `app/incremental/match_router.py`（构造响应透传 3 字段）· `scripts/check_frontend_contract.py`（`EXPECTED_ENDPOINTS 21→22`、`EXPECTED_PAIRS 38→39`、`is_tracked_endpoint` 纳管 `GET /projects/{project_id}/baselines/field-provenance`、`PAIRS` + `FieldProvenanceOut ↔ FieldProvenance`、`ImpactReviewOut` 字段对补 3 键）· `web/src/api/index.ts`（`ImpactReviewResult` +3 字段；`FieldProvenance` 类型 9 键 + `fetchFieldProvenance`）· `tests/incremental/test_match_apply_writeback.py`（响应 3 字段断言） |
| **做什么** | ① `ImpactReviewOut` 增 `writeback_provenance_count: int = 0`、`writeback_source_analysis_id: int | None = None`、`writeback_truncated_fields: list[str] = []`；`match_router` 透传 outcome；② 契约脚本：锚点 21→22 / 38→39；`is_tracked_endpoint` 增加 field-provenance 端点（**只按项目路径，不是 incremental**）；`PAIRS` 新增 `FieldProvenanceOut ↔ FieldProvenance`（9 键）；既有 `ImpactReviewOut ↔ ImpactReviewResult` 字段集自动校验（+3 键）；③ 前端 TS：`FieldProvenance` 9 字段 + `fetchFieldProvenance(projectId, targetType, targetId)`（调用 `GET /baselines/field-provenance`，路径与后端一致）；④ 后端测试断言 apply 响应含 3 字段且值正确；⑤ **变异**：改坏 TS `content_fragment` 字段名 → 契约红；改回锚点 21/38 → 脚本红（还原后复绿） |
| **不改什么** | 不改 apply 请求体；不改旧 `/analyses/{id}/apply` / `ApplyResultOut`；不改既有响应 4 字段名；不改其它 PAIRS |
| **验证命令** | `python scripts/check_frontend_contract.py`（期望 22 端点 / 39 对全 OK）；`pytest tests/incremental/test_match_apply_writeback.py tests/baselines/test_field_provenance.py`；`npm run build`；`npm run lint` |
| **实跑核对点** | 契约脚本输出 22 / 39 且 0 FAIL；变异被捕获并还原；`ImpactReviewResult` 与后端字段集完全相等；`FieldProvenance` 9 键完全相等；lint 零新增 |
| **红线自检** | R25（锚点 + 变异）· R33（契约键两处完全相等）· R30（5 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（5 文件，代码+测试 ≤5）**：`app/incremental/schemas.py`（`ImpactReviewOut` 追加 **3 个具名字段**：`writeback_provenance_count: int = 0` / `writeback_source_analysis_id: int | None = None` / `writeback_truncated_fields: list[str] = Field(default_factory=list)`；`_IMPACT_REVIEW_WRITEBACK_FIELDS` 同步加这 3 键 → 旧 `/impact/review` 仍按原口径省略 `writeback_*`，既有精确 body 断言零漂移）；`app/incremental/match_router.py`（apply 透传 outcome 的 3 个新字段；docstring 更新为「409 `MATCH_WRITEBACK_CONFLICT` / `MATCH_WRITEBACK_FIELD_MISMATCH`；`CONFIRM_REQUIRED` 已退役」）；`scripts/check_frontend_contract.py`（`EXPECTED_ENDPOINTS 21 → 22`、`EXPECTED_PAIRS 38 → 39`；新增 `_FIELD_PROVENANCE_PATH` 正则 + `is_tracked_endpoint` 纳入 `GET /api/projects/{X}/baselines/field-provenance`；`PAIRS` 新增 `FieldProvenanceOut ↔ FieldProvenance`（9 键锚点全列）；`ImpactReviewOut ↔ ImpactReviewResult` 两处登记对的锚点各补 3 键，见 §6.2 D-14）；`web/src/api/index.ts`（`ImpactReviewResult` +3 字段；新增 `FieldProvenance` 9 键 + `fetchFieldProvenance(projectId, targetType, targetId)`（调 `GET .../baselines/field-provenance`，`BASELINES` 路径常量）；**清理 D-8**：`applyMatchResults` JSDoc 的 `MATCH_WRITEBACK_CONFIRM_REQUIRED` 改为 `MATCH_WRITEBACK_FIELD_MISMATCH`）；`tests/incremental/test_match_apply_writeback.py`（新增 2 条 HTTP 级用例：3 新字段值 + 响应键集 9 键 / 截断字段名回报）。**未改**：apply 请求体、旧 `/analyses/{id}/apply` / `ApplyResultOut`、既有响应 4 字段名、其它 PAIRS。
  - **命令与结果**：`python scripts/check_frontend_contract.py` → **exit 0**（端点 **22** / PAIRS **39**，`FieldProvenanceOut ↔ FieldProvenance（9 个字段一致）`、两行 `ImpactReviewOut ↔ ImpactReviewResult（9 个字段一致）`，`[ OK ] GET /api/projects/{X}/baselines/field-provenance`）；`pytest tests/incremental/test_match_apply_writeback.py tests/baselines/test_field_provenance.py` → **32 passed / 0 failed**（writeback 25 = 原 23 + 新 2；provenance 7）；相关回归 `pytest tests/incremental/test_impact_review.py tests/incremental/test_match_api.py tests/incremental/test_match_apply_writeback.py tests/baselines/test_field_provenance.py` → **97 passed / 0 failed**；`npm run build` → **✓**（3236 modules）；`npm run lint` → **33 warnings / 0 errors**（与基线一致，零新增）。
  - **AC-524（响应段）逐条证据**：① 真实 HTTP 调 `POST /analyses/{id}/match-results/apply`（`confirm=true` + `confirm_fields=["constraints"]`）→ 200，响应 **恰好 9 键**（原 6 键 + `writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields`）；② `writeback_provenance_count == 1`（写 1 个字段 → 1 行 provenance）、`writeback_source_analysis_id == analysis.id`、`writeback_truncated_fields == []`；③ 既有字段仍正确：`writeback_written_fields == ["constraints"]`、`writeback_model_call_count == 1`、`writeback_conflicts == []`、`writeback_needs_confirm == []`，字段值「原有约束\n新增约束」；④ **AC-540（响应段）**：原值 480 字 + 追加超限 → `writeback_truncated_fields == ["constraints"]`、`writeback_provenance_count == 1`、`writeback_source_analysis_id == analysis.id`、字段终值 500 字；⑤ 旧 `/impact/review` 响应仍只返回前两键（`_IMPACT_REVIEW_WRITEBACK_FIELDS` 含 3 新键 → 序列化器照旧省略；`test_impact_review.py` 全绿）；⑥ 三处命名一致：后端 `ImpactReviewOut` ↔ TS `ImpactReviewResult` 字段集完全相等（9 键，契约脚本两行一致）。
  - **AC-523 / AC-525（契约段）**：`FieldProvenanceOut ↔ FieldProvenance` 新对 9 键逐字相等（`target_type / target_id / field_name / content_fragment / source_type / source_document_id / source_document_version_id / source_analysis_id / written_at`）；端点 `GET /api/projects/{X}/baselines/field-provenance` 在前端（`fetchFieldProvenance` 调 `${BASELINES(projectId)}/field-provenance`）与后端（router）双侧可解析并相认。
  - **变异（3/3 被捕获）**：**M1** 改坏 TS `FieldProvenance.content_fragment` → `content_fragment_x` → 契约脚本 **`[FAIL] FieldProvenanceOut ↔ FieldProvenance 字段不一致`（exit 1）** → 还原；**M2** 锚点改回 `EXPECTED_ENDPOINTS = 21` → **`[FAIL] 期望解析出 21 个端点，实际 22 个`（exit 1）** → 还原；**M3** 摘掉 `is_tracked_endpoint` 的 field-provenance 纳管（`if False and ...`）→ **`[FAIL] 期望解析出 22 个端点，实际 21 个`（exit 1）** → 还原；还原后契约脚本 **exit 0**（64 条 `[ OK ]`）、build ✓、lint 33/0。
  - **红线自检**：R25（锚点 21→22 / 38→39 同步 + 变异 3/3 捕获）✓；R33（契约键两处完全相等：`ImpactReviewOut ↔ ImpactReviewResult` 9 键、`FieldProvenanceOut ↔ FieldProvenance` 9 键）✓；R30（**5 文件**，代码+测试 ≤5）✓；R29（既有 `writeback_*` 4 字段名 / `ImpactReviewResult` 既有字段 / 其它 PAIRS 零改名；旧端点行为不变）✓。

---

### T311 · 基线详情面板：回写行级来源标注（B1）

> **对应 AC**：AC-525 / AC-526 · **红线**：R19 / R29 / R30 · **归属**：19-E5 / B1

| 项 | 内容 |
|---|---|
| **前置** | T310b |
| **产出（3 文件）** | 改：`web/src/pages/BaselineDetailPanel.tsx` · `web/src/pages/StructuredPointList.tsx`；新建：`tests/e2e/test_baseline_provenance_ui.py` |
| **做什么** | ① `BaselineDetailPanel` 选中实体（function / feature_point）时调用 `fetchFieldProvenance`，按 `field_name` 分组；② `StructuredPointList` 接受逐行 annotation（`Map<line, {documentName, analysisId, writtenAt}>`）：行文本 == `content_fragment` 的某行 → 高亮（绿底 + 左侧竖线）+ 来源标；来源标默认显示文档名 + 类型，hover 展示版本 / 分析批次 / 时间；**不显示裸 id**（文本「分析 #13396」可读）；③ 推导来源 / 人工 / 存量无 provenance → **不做行级标**、不显示「未知来源」；推导来源沿用实体级 `baselineSourceTrace.ts` 气泡；④ 新增 e2e `test_baseline_provenance_ui.py`：造带 provenance 的功能 → 打开详情 → 断言回写行高亮 + 来源标 + 无裸 id；造无 provenance 字段 → 无行级来源标；推导来源仍显示实体级气泡 |
| **不改什么** | 不改后端；不改既有 `baseline-detail-*` testid；不动推导来源气泡；不做「当前值已被人工编辑」提示（方案稿 §10 明确本期不做） |
| **验证命令** | `python scripts/check_frontend_contract.py`；`npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_baseline_provenance_ui"` |
| **实跑核对点** | e2e 绿；lint 33 warnings / 0 errors；页面无 `#\d+` 裸 id（来源标文案除外规则：分析批次用「分析 #<id>」按 18 期口径可接受，断言无 `[function #` / 无 `target_id` 裸值）；行高 ≤ 40px、无横向溢出 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 基线管理 Tab → 选中带回写字段的功能 → 右侧详情面板看接口信息 / 功能描述`；再选一个推导来源字段对照。<br>**截图落哪**：`.screenshots/T311/`（`ac-525-provenance-lines.png` / `ac-526-no-provenance.png`）。<br>**断言哪几处**：回写新增行带绿底/左侧竖线且来源标可见（hover 可见版本/分析批次/时间）；推导 / 无来源字段无行级标且不出现「未知来源」；详情面板无裸 id / 无英文枚举；窄视口 1024 不折行。 |
| **红线自检** | R19 · R29（既有 testid 零改名）· R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`web/src/pages/BaselineDetailPanel.tsx`（选中 function / feature_point 时调 `fetchFieldProvenance(projectId, targetType, targetId)`（`projectId` 由 `useParams()` 从路由 `/projects/:id` 取——**不改 Props / 不改父组件**，保持 3 文件）；按 `field_name` 分组行级标注 `ProvenanceByField`（键 = `content_fragment` 逐行 trim）；只处理 `source_type === 'incremental_writeback'`；provenance 里出现的文档 id 在父组件 `documentNames` 查不到时**本地补查一次 `listDocuments`**（手工功能 + 回写 provenance 的组合下 `documentNames` 为空，见 §6.2 D-17）；把 `annotations` + `field` 透传给每个结构化字段；`commonItems / moduleItems / functionItems / pointItems` 增 `provenanceByField` 形参）；`web/src/pages/StructuredPointList.tsx`（新增 `ProvenanceLineAnnotation` 类型；接受 `annotations` + `field`；命中行 → **浅绿底 `#f6ffed` + 左侧 3px 绿竖线**（`WRITEBACK_LINE_STYLE`）+ 来源标 `ProvenanceBadge`（默认「《文档名》· 回写」，查不到文档名只显示「回写」；hover 显示「分析 #<id> · 时间」）；单行分支（`items.length < 2`）与分点分支都支持，行号 1-based；**无 `annotations` 时渲染与旧版逐字一致**）；**新建** `tests/e2e/test_baseline_provenance_ui.py`（3 用例）。**未改**：后端、既有 `baseline-detail-*` testid、实体级来源气泡（`BaselineSourceTraceButton` / `baselineSourceTrace.ts`）、不做「当前值被人工编辑」提示（方案稿 §10）。
  - **命令与结果**：`npm run build` → **✓**（3236 modules）；`npm run lint` → **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "test_baseline_provenance_ui"` → **3 passed / 0 failed（exit 0）**；相关 e2e 回归 `-k "test_baseline_provenance_ui or baseline_structured_ui or baseline_ui_polish_ui or test_match_writeback_ui"` → **16 passed / 0 failed（exit 0）**；`check_frontend_contract.py` → exit 0（22 端点 / 39 对不变）。环境注记：跑 e2e 前把 e2e 库与**开发库 `aitest_copilot_v2`** 都从 `0045` 升到 `0046`（`dev_check` 要求开发库 == 迁移 head；同一条 0046 三组变更）。
  - **AC-525 逐条证据**：① 功能（`constraints` 2 行 + `function_desc` 单行 + `api_info` 4 行 + `ui_elements`）：provenance 只覆盖 `constraints` 的「新增约束」与 `function_desc` 整句 → 命中行 `baseline-detail-point-constraints-2` 背景 `rgb(246, 255, 237)`（#f6ffed）、左边框 `rgb(82, 196, 26)`、行高 ≤ 40px；`baseline-provenance-line-constraints-2` 文本 ==「新增约束」；**原有行 `constraints-1` 无 `baseline-provenance-line-1` / 无来源标**（count 0）；② 来源标 `baseline-provenance-badge-constraints-2` 文本 ==「《T311需求文档》· 回写」（文档名来自 provenance 的 `source_document_id`）；③ hover 来源标 → 气泡含「分析 #13396」且含 `MM-DD HH:mm` 时间，气泡里 `#\d+` **只有**「分析 #13396」（`re.findall(r'#\d+', tooltip) == ['#13396']`）；④ **不露裸 id / 原码**：详情面板 inner_text 无 `#\d+`、无 `incremental_writeback`、无 `api_info` / `constraints` 原码、无「未知来源」；⑤ 单行字段 `function_desc`：`baseline-provenance-line-function_desc-1` == 整句且高亮 + `badge-function_desc-1`；⑥ **功能点**（feature_point）：同款行级高亮 + 来源标（`baseline-provenance-line-constraints-2` ==「新约束」、badge ==「《T311需求文档》· 回写」），原有行不标；⑦ 1024 视口下详情面板 `scrollWidth <= clientWidth`（不横向溢出）。
  - **AC-526 逐条证据**：① 无 provenance 的字段（`api_info` / `ui_elements`）：`baseline-provenance-line-*-1` 与 `badge-*` 均 **count 0**；② 面板不出现「未知来源」；③ **推导来源**（`document_derived`，真实推导 + 采纳链路）：面板内 `[data-testid^="baseline-provenance-"]` **count 0**（无任何行级标）、面板文本无「回写」；实体级来源气泡仍显示「文档推导生成」（hover「来源」按钮）；④ 无 provenance（存量 / 人工）同 ① ②。
  - **截图核对**：`.screenshots/T311/` 4 张 —— `...-ac-525-provenance-lines.png`（目检：功能描述行绿底+左竖线+「《T311需求文档》· 回写」标；约束条件第 2 行高亮、第 1 行不标；接口信息 4 行无标；界面元素无标）、`...-ac-525-provenance-lines-1024.png`、`...-ac-525-feature-point-provenance.png`、`...-ac-526-no-provenance.png`。
  - **红线自检**：R19（界面只出中文：字段中文名 / 「回写」/「分析 #<id>」可读写法 / 时间；无英文枚举、无字段原码、无 `#<数字>` 裸 id —— e2e 逐条正则断言）✓；R29（既有 `baseline-detail-*` testid **零改名**；新增 `baseline-provenance-line-{field}-{i}` / `baseline-provenance-badge-{field}-{i}`；既有 3 套 e2e 回归 16 passed）✓；R30（**3 文件**，代码+测试 ≤5）✓。

---

### T312 · 基线页随回写自动刷新（事件订阅 + points 缓存）

> **对应 AC**：AC-527 · **红线**：R48 / R29 / R30 · **归属**：19-E5 / D7 / S2

| 项 | 内容 |
|---|---|
| **前置** | T308 |
| **产出（3 文件）** | 改：`web/src/pages/MatchAnalysisPanel.tsx`（成功派发事件）· `web/src/pages/ProjectBaselineTree.tsx`（订阅 + 清 points + reload）；新建：`tests/e2e/test_baseline_refresh_after_writeback_ui.py` |
| **做什么** | ① `MatchAnalysisPanel.tsx`：apply 成功（含 confirm 后成功）派发 `window.dispatchEvent(new CustomEvent('baseline:writeback-applied', { detail: { projectId, analysisId } }))`；失败 / 409 不派发；② `ProjectBaselineTree.tsx`：新增 `useEffect` 订阅该事件（按 `projectId` 过滤；清理监听）：`setPoints({})` + `reload()`，已展开功能点重新拉取；**不 remount、不 `location.reload()`、不轮询**；静默刷新；③ e2e `test_baseline_refresh_after_writeback_ui.py`：打开基线 Tab 展开一个功能点并记录滚动/展开 → 切增量 Tab 回写 → 切回基线 Tab：断言不 reload（页面导航计数 / `performance.navigation` 或注入标记不变）、树内容已更新、**已展开功能点详情是新值**（缓存已清） |
| **不改什么** | 不改后端；不改首次进入 / 手动刷新行为；不新增全局状态库；既有 testid 零改名；不改 `ProjectBaselinesTab` 的 `refreshKey` 用法 |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_baseline_refresh_after_writeback_ui"` |
| **实跑核对点** | e2e 断言不 reload + 功能点详情更新；手动刷新仍可用；展开状态 / 滚动位置保留；变异 M4（去掉 `setPoints({})`）→ e2e 红后还原 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 基线管理 Tab → 展开功能点（看旧值）→ 增量分析 Tab → 应用变更 → 切回基线管理 Tab`。<br>**截图落哪**：`.screenshots/T312/`（`ac-527-before-writeback.png` / `ac-527-after-writeback.png`）。<br>**断言哪几处**：切回后基线树新增/变更内容直接可见（无 F5）；已展开功能点详情显示新值；页面未整页刷新（滚动/展开仍在）；无轮询请求刷屏；无「已刷新」提示。 |
| **红线自检** | R48（不 reload / 不轮询 / 不 remount）· R29 · R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`（+8 行：`submitApply` 成功路径在 `message.success(text)` 之后、`setSelectedRowIds([])` 之前 `window.dispatchEvent(new CustomEvent('baseline:writeback-applied', { detail: { projectId, analysisId } }))`；**409 冲突 / 未确认**（`conflicts.length` 分支 return）与**失败**（catch）不派发；确认重提走同一函数 → 含 confirmed 成功也派发）；`web/src/pages/ProjectBaselineTree.tsx`（+65 行：常量 `BASELINE_WRITEBACK_EVENT = 'baseline:writeback-applied'` + `BaselineWritebackDetail`；`refreshAfterWriteback` = ① `setPoints({})` 清空功能点缓存 → ② `await reload()` 重取模块/功能 → ③ 仅对 `expandedKeys` 里 `f-{id}` 前缀的**已展开功能**重取 `listBaselineFeaturePoints`，回填时只填缺失（`if (!next[id])`，避免旧响应盖掉新值）；`useEffect` 订阅事件（按 `detail.projectId !== projectId` 过滤）并在卸载/切项目时 `removeEventListener`；**不 remount、不 `location.reload()`、不轮询**）；**新建** `tests/e2e/test_baseline_refresh_after_writeback_ui.py`（1 用例，`@pytest.mark.task("T312")`；自带本地 mock provider，与 `test_match_writeback_ui.py` 同款，不跨测试模块 import）。**未改**：后端、既有 `baseline-detail-*` 等 testid、首次进入/手动刷新逻辑、`ProjectBaselinesTab` 的 `refreshKey` 用法。
  - **命令与结果**：`npm run build` → **✓**（built in 2.48s）；`npm run lint` → **33 warnings / 0 errors**（零新增；首版曾 34：`message` 放进 `useCallback` deps 多一条 `react-hooks(exhaustive-deps)` 建议，已移除）；`.venv\Scripts\python.exe scripts\run_e2e.py -- -k "test_baseline_refresh_after_writeback_ui"` → **1 passed / 0 failed（exit 0，14.10s）**；相关 e2e 回归 `-k "test_baseline_refresh_after_writeback_ui or test_baseline_provenance_ui or baseline_structured_ui or baseline_ui_polish_ui or test_match_writeback_ui"` → **17 passed / 0 failed（exit 0，82.47s）**。环境注记：本机默认 `python`（`C:\Program Files\Python311`）缺 `pdfplumber`，e2e 须用仓库 `.venv\Scripts\python.exe`（`run_e2e.py` 的 `PYTHON = sys.executable`）。
  - **AC-527 逐条证据**：① **成功才派发**：增量分析勾 2 行（`function` 约束条件 + `feature_point` 功能描述）→【应用变更】→ 409 二次确认弹窗出现时断言 `window.__t312Events.length == 0`（未确认 = 本批未写 → 不派发）；点确认成功 → 事件**恰好 1 次**，`detail = {projectId, analysisId}` 与造数一致；② **不整页刷新**：切回基线管理后 `window.__t312Marker === 'kept'`、`performance.getEntriesByType('navigation').length === 1`；③ **树内容已更新**：功能节点由「无变更标签」→ 出现「变更」（`fn_node` 回写前断言无「变更」、切回后 `to_contain_text("变更")`），功能点节点同样出现「变更」；④ **已展开功能点详情是新值**：`baseline-detail-title` 仍「传输层」，`baseline-detail-function-desc` 回写前仅「旧功能点描述」（且无「新功能描述」）→ 切回后含「新功能描述」（追加后两行：1 旧功能点描述 / 2 新功能描述）；⑤ **清缓存 + 仅重取已展开**：`/functions/{fid}/feature-points` 请求数 ≥ 2（首次展开 1 次 + 事件刷新 1 次；本用例只展开 1 个功能 → 只发 1 次重取）；⑥ **展开/选中保留**：功能节点 `aria-expanded="true"`、功能点节点仍可见（不需重新展开）、面板仍是刚才选中的功能点；⑦ **无轮询**：稳定后 1.5s 内 `/baselines/` 请求数不变；⑧ **静默**：无「已刷新」提示（`.ant-message` 无该文案）。**变异**：M-a 去掉 `setPoints({})` → **红**（`baseline-detail-function-desc` 不含「新功能描述」，旧缓存未清）→ 还原；M-b 去掉事件订阅（订阅换到不存在的 `__t312_unsubscribed__`）→ **红**（功能节点不含「变更」，树未 reload）→ 还原后 17 passed。
  - **截图核对**：`.screenshots/T312/` 2 张 —— `...-ac-527-before-writeback.png`（目检：功能点详情「功能描述：旧功能点描述」，树节点无任何标签）、`...-ac-527-after-writeback.png`（目检：成功 toast「已应用 2 条变更并回写字段 约束条件、功能描述（模型调用 1 次）」；树仍展开、功能与功能点节点均带「变更」标签；详情「1 旧功能点描述 / 2 新功能描述」、标签「变更」）。
  - **红线自检**：R48（无 `location.reload()`、无 `setInterval` 轮询、无 remount；事件订阅 + 清 points 缓存 + 重取已展开功能点；e2e 钉住 marker / navigation / 展开态 / 无轮询）✓；R29（既有 testid 零改名；本任务未新增/删除任何前端 testid）✓；R30（**3 文件**，代码+测试 ≤5）✓。

---

### T313a · 「已固化」→「已应用」+ Tooltip + 详情面板「已回写」标

> **对应 AC**：AC-528（实现段） · **红线**：R19 / R29 / R30 · **归属**：19-E4 / D8

| 项 | 内容 |
|---|---|
| **前置** | T310b（详情面板「已回写」需 provenance 数据） |
| **产出（2 文件）** | 改：`web/src/pages/MatchEntityTable.tsx` · `web/src/pages/BaselineDetailPanel.tsx` |
| **做什么** | ① `MatchEntityTable.tsx`：行级 Tag 文案「已固化」→「**已应用**」，包 `Tooltip` 文案「匹配结论已应用（标签生效）；字段内容是否回写见基线详情」；**命中口径（`status==='active'`）与进度条 X/Y 不变**；② `BaselineDetailPanel.tsx`：字段行有 provenance 记录 → 字段标签旁显示「**已回写**」小标（testid `baseline-detail-written-back-{field}`）；无 provenance 不显示 |
| **不改什么** | 不改 `applied-labels` 数据口径；不改进度条分子分母；不改标签表；不改其他页面「已固化」注释文案（仅渲染文案与 Tooltip） |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/check_frontend_contract.py` |
| **实跑核对点** | 构建 / lint 零新增；grep 渲染文本无残留「已固化」；既有 testid 零改名；详情「已回写」仅在有 provenance 字段出现 |
| **🖥 前台验证** | 本 Task 前端实现；e2e 断言在 **T313b** 一起跑并截图（`.screenshots/T313b/`）。 |
| **红线自检** | R19（Tooltip 中文无原码）· R29 · R30（2 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（代码 3 文件 + 既有 e2e 断言适配 1 文件 = 4 文件，≤5；经用户确认扩围，见 §6.2 D-22）**：`web/src/pages/MatchEntityTable.tsx`（行级 Tag 文案「已固化」→「**已应用**」，外包 `<Tooltip title="匹配结论已应用（标签生效）；字段内容是否回写见基线详情">`；testid `match-entity-reviewed-{row.id}` 与命中口径 `reviewedKeys` 一字未改）；`web/src/pages/BaselineDetailPanel.tsx`（`commonItems`：`Boolean(provenanceByField[meta.key])` 为真时在字段标签旁渲染 `<span style={{ whiteSpace: 'nowrap' }}>{meta.label}<Tag color="success" data-testid="baseline-detail-written-back-{field}">已回写</Tag></span>`；无 provenance 仍渲染纯字符串 `meta.label`；复用 T311 `provenanceByField`，未新增请求）；`web/src/pages/MatchAnalysisPanel.tsx`（用户确认扩围：3 处 JSX 渲染文案「已固化」→「已应用」——撤销确认弹窗「已应用的标签**失效**」/ 撤销改判确认弹窗「已应用的标签不受影响」/ 改判弹窗底部提示「不影响已应用的标签」；**未改**任何数据口径与逻辑）。另适配 `tests/e2e/test_match_override_ui.py`（D-22：L601 断言 `to_contain_text("已固化的标签")` → `"已应用的标签"` + 文件头说明同步，**改断言不删用例**，为第 4 文件，仍 ≤5）。**未改**：`applied-labels` 数据口径 / 命中条件（`status === 'active'`）/ 进度条 X/Y / 标签表 / 后端 / testid。
  - **命令与结果**：`npm run build` → **✓**（built in 3.93s）；`npm run lint` → **33 warnings / 0 errors**（零新增）；`check_frontend_contract.py` → **exit 0**（22 端点 / 39 对、前后端字段与路径全部一致）。**额外回归**（因改了详情面板字段标签与既有 e2e 断言）：`run_e2e.py -- -k "test_baseline_provenance_ui"` → **3 passed / 0 failed**；`-k "test_baseline_provenance_ui or test_baseline_detail_ui or test_baseline_structured_ui"` → **9 passed / 0 failed**；`-k "test_ac_502_override_revert_and_copy_distinct_ui"` → **1 passed / 0 failed**（被改断言的用例仍绿）。**未跑** `test_match_evidence_ui`（其 L262 仍断言「已固化」→ 按计划由 **T313b** 改断言，本任务登记不掩盖）。
  - **AC-528（前端段）逐条证据**：① 行级 Tag 渲染文案 ==「已应用」（`MatchEntityTable` 唯一渲染点；grep `已固化` 在 `web/src` 仅剩 13 处**注释**，JSX 文本节点 + Tooltip 文案**零残留**）；② hover/文案：`Tooltip` 标题逐字为「匹配结论已应用（标签生效）；字段内容是否回写见基线详情」（纯中文、无原码，R19）；③ **命中口径不变**：`reviewedKeys`（`applied-labels` 里 `status === 'active'`）与 `reviewed` 判定逻辑未动；进度条 X/Y 分子分母未动；④ 详情面板字段行：有 provenance 的字段标签旁显示「已回写」（testid `baseline-detail-written-back-{field}`），无 provenance（界面元素 / 接口信息 / 推导来源 / 人工 / 存量）不显示、无「未知来源」；⑤ 既有 testid 零改名（`match-entity-reviewed-{id}`、`baseline-detail-*` 等全保留）。**界面目检**（回归刷新的 T311 截图 `.screenshots/T311/...-ac-525-provenance-lines.png`）：功能描述 / 约束条件 标签旁为「已回写」绿标（一行不折行），界面元素 / 接口信息 无标。
  - **红线自检**：R29（既有 testid 零改名；既有 e2e 仅「改断言不删用例」1 处（D-22），用例函数名保留）✓；R19（Tooltip / 标签 / 弹窗文案全中文，无原码、无裸 id）✓；R30（代码 3 文件 + 既有 e2e 断言适配 1 文件 = 4 文件，≤5）✓。

---

### T313b · 既有 e2e 断言适配 + AC-528 新 e2e

> **对应 AC**：AC-528（e2e 段） · **红线**：R29 / R19 / R30 · **归属**：19-E4 / D8

| 项 | 内容 |
|---|---|
| **前置** | T313a |
| **产出（1 文件）** | 改：`tests/e2e/test_match_evidence_ui.py`（改断言不删用例 + 新增候选 AC-528 断言） |
| **做什么** | ① 把 L256-270 等行级 Tag 断言从「已固化」改为「已应用」（改断言不删用例）；② 新增断言：hover 行级 Tag 显示中文 Tooltip；Tag 命中口径不变（仍随 active 标签出现 / 撤销消失）；进度条 X/Y 断言保持原样通过；详情面板有 provenance 字段显示「已回写」标（可用 API 造数 / 复用 T311 造数模式） |
| **不改什么** | 不删用例；不改 testid；不改前端代码（除实测小修需登记 §6.2，且文件数仍 ≤5） |
| **验证命令** | `python scripts/run_e2e.py -- -k "test_match_evidence_ui or match_evidence"` |
| **实跑核对点** | 改后该文件全绿；diff 仅断言行变更（不删 `def test_`）；页面无「已固化」渲染文本 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 增量分析 Tab → 勾选并应用变更 → 主表行看 Tag → hover → 基线管理详情看字段「已回写」标`。<br>**截图落哪**：`.screenshots/T313b/`（`ac-528-tag-tooltip.png` / `ac-528-written-back.png`）。<br>**断言哪几处**：行级 Tag 为「已应用」且 hover 中文说明可见；进度条 X/Y 数值不变；详情字段「已回写」标仅在 provenance 字段出现；无「已固化」残留。 |
| **红线自检** | R29（改断言不删用例）· R19 · R30（1 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（1 文件，代码+测试 ≤5）**：`tests/e2e/test_match_evidence_ui.py` —— ① 原 `test_ac_447_reviewed_banner_matches_active_labels_ui` 行级 Tag 断言 `to_have_text("已固化")` → `to_have_text("已应用")`（**改断言不删用例，函数名保留**；命中口径断言不变：仅两条 active 行有标、第三行 `to_have_count(0)`；提示条「本轮已评审 2 条 / 共 3 条」与撤销后「1 条 / 共 2 条」、固化后「2 条 / 共 2 条」的 X/Y 断言一字未改）；② 新增独立用例 `test_ac_528_applied_tag_tooltip_and_written_back_mark_ui`（`@pytest.mark.task("T313b")`，见 §6.2 D-23）+ 文件内 helper `_seed_writeback_provenance`（直写 `baseline_field_provenance`，与 T311 同款，**不跨文件 import**）；③ 两处既有用例的 `print` 文案「已固化」→「已应用」同步。**未改**：前端代码、testid、`test_match_override_ui.py`（D-22 已在 T313a 完成）。
  - **命令与结果**：`.venv\Scripts\python.exe scripts\run_e2e.py -- -k "test_match_evidence_ui or match_evidence"` → **3 passed / 0 failed（exit 0，15.83s）**（改前该文件 2 条，改后 2 条既有 + 1 条新增，全绿）。
  - **AC-528（e2e 段）逐条证据**：① 行级 Tag 文案 ==「已应用」：`match-entity-reviewed-{row_x}` / `{row_y}` `to_have_text("已应用")`（原断言「已固化」已改，用例保留）；② **hover 中文 Tooltip**：`reviewed_x.hover()` 后 `.ant-tooltip:visible` 含逐字文案「匹配结论已应用（标签生效）；字段内容是否回写见基线详情」，`re.search(r"MATCH_WRITEBACK|#\d+", tooltip_text)` 为 `None` 且无 `incremental_writeback`（无原码 / 无裸 id）；③ **命中口径不变**：仅 active 两行有标、未固化第三行 `to_have_count(0)`；撤销后 Tag 消失 / 固化后出现由原 `test_ac_447` 继续断言并全绿；④ **进度条 X/Y 不变**：新用例同样断言「本轮已评审 2 条 / 共 3 条」；⑤ **详情面板「已回写」标**：功能「账号密码登录」PATCH `constraints="旧约束\n新约束"` + `function_desc="登录功能描述"`，仅 `constraints` 写 provenance → `baseline-detail-written-back-constraints` 可见且文本 ==「已回写」；`baseline-detail-written-back-function_desc` / `-api_info` `to_have_count(0)`；面板无「未知来源」；⑥ **无「已固化」渲染文本**：增量分析页与基线详情页 `locator("body").inner_text()` 均断言不含「已固化」。
  - **截图核对**：`.screenshots/T313b/` 2 张 —— `...-ac-528-tag-tooltip.png`（目检：主表前两行「已应用」绿标、第三行无标；hover 黑底中文 Tooltip「匹配结论已应用（标签生效）；字段内容是否回写见基线详情」）、`...-ac-528-written-back.png`（目检：基线详情「约束条件 已回写」绿标；功能描述 / 补充说明等无「已回写」；约束条件第 2 行绿底 +「《会员中心需求》· 回写」T311 badge）。
  - **红线自检**：R29（**改断言不删用例**——既有 2 条 `def test_` 函数名保留，仅 Tag 文案断言改「已应用」+ 新增 1 条用例；testid 零改动）✓；R19（Tooltip 与页面文案全中文，正则扫 `MATCH_WRITEBACK` / `#\d+` / `incremental_writeback` 零命中）✓；R30（**1 文件**，≤5）✓。

---

### T314 · 功能节点「迁移到…」入口（复用既有 migrate 端点，后端零改）

> **对应 AC**：AC-529 · **红线**：R29 / R19 / R30 · **归属**：19-E7 / D9

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（4 文件）** | 改：`web/src/pages/baselineTreeNodes.tsx` · `web/src/pages/ProjectBaselineTreeDialogs.tsx` · `web/src/pages/ProjectBaselineTree.tsx`；新建：`tests/e2e/test_baseline_function_migrate_ui.py` |
| **做什么** | ① `baselineTreeNodes.tsx` 功能节点菜单加「迁移到…」（key `migrate-function`，testid `baseline-op-migrate-function-{id}`）；② `ProjectBaselineTreeDialogs.tsx` `MigrateModal` 支持单功能模式（`presetFunction` → 标题显示功能名 + 原模块，表单只选目标模块；提交走既有 migrate API `function_ids=[fn.id]`）；③ `ProjectBaselineTree.tsx` 接线 `onMigrateFunction` 并成功后 `reload()`；④ e2e：功能节点菜单可见「迁移到…」→ 选目标模块 → 提交 → API 回查 `module_id` 变目标、`moved_from_module_id` 记原模块、审计 `baseline.module.migrate` 存在；**非管理员 403 提示**（e2e 用只读 / 访客或普通成员账号验证 403 中文提示） |
| **不改什么** | **后端零改**（复用 `POST /{project_id}/baselines/modules/{module_id}/migrate`）；不改模块级迁移弹窗既有行为与 testid；不做功能点层级迁移（20-A4） |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/check_frontend_contract.py`；`python scripts/run_e2e.py -- -k "test_baseline_function_migrate_ui"` |
| **实跑核对点** | e2e 全绿（含 403 提示）；既有模块迁移 e2e 回归通过；审计与 `moved_from_module_id` 回查通过；无新增后端接口 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 基线管理 Tab → 功能节点 ⋯ 菜单 → 迁移到… → 选目标模块 → 提交`；再以非管理员账号点迁移看 403 中文提示。<br>**截图落哪**：`.screenshots/T314/`（`ac-529-menu.png` / `ac-529-modal.png` / `ac-529-moved.png` / `ac-529-403.png`）。<br>**断言哪几处**：功能节点菜单「迁移到…」可见；弹窗只选目标模块且标题带原模块 / 功能名；提交后功能出现在目标模块下；403 提示为中文可读（无原码 / 无裸 id）；1024 视口不折行。 |
| **红线自检** | R29（既有 testid 零改名）· R19（403 中文提示）· R30（4 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（4 文件，代码+测试 ≤5）**：`web/src/pages/baselineTreeNodes.tsx`（`BaselineTreeNodeOptions` 增 `onMigrateFunction`；`OpAction` 增 `'migrate-function'`；**功能节点菜单**在「编辑」与「标签」之间加「迁移到…」（key `migrate-function`、icon `SwapOutlined`、testid `baseline-op-migrate-function-{id}`——写法 `opLabel('migrate','function',id,'迁移到…')`，见 §6.2 D-24）；`onAction` 分支调 `onMigrateFunction(fn)`）；`web/src/pages/ProjectBaselineTreeDialogs.tsx`（`MigrateDialogState` 增可选 `presetFunction?: BaselineFunction`；`MigrateModal` 单功能模式：标题 `迁移功能 · {功能名}（来自「{原模块名}」）`、提示行 `baseline-migrate-single-hint`、**只渲染「目标模块」**（`baseline-migrate-functions` 多选框不渲染）、目标选项排除源模块、`handleOk` 固定提交 `function_ids: [presetFunction.id]`；**批量模式标题/表单/testid 一字未改**）；`web/src/pages/ProjectBaselineTree.tsx`（`openMigrateFunctionModal(fn)`：按 `fn.module_id` 找源模块 `setMigrateModal({ open: true, module: source, presetFunction: fn })`；`buildBaselineTreeData` 传 `onMigrateFunction` 并进 deps；`submitMigrate` 复用既有 `migrateBaselineFunctions(projectId, module.id, target, values.function_ids)`（**位置参数**）与成功提示「功能已迁移」+ `reload()`，未改）；**新建** `tests/e2e/test_baseline_function_migrate_ui.py`（2 用例，`@pytest.mark.task("T314")`）。**未改**：后端零改、既有模块级迁移弹窗行为与 testid、`helpers.py` 等 3 文件外任何代码。
  - **命令与结果**：`npm run build` → **✓**（built in 2.58s；首版因 `OpAction` 未含 `migrate-function` TS2345/TS2367 已补类型）；`npm run lint` → **33 warnings / 0 errors**（零新增）；`check_frontend_contract.py` → **exit 0**（22 端点 / 39 对、前后端一致）；`run_e2e.py -- -k "test_baseline_function_migrate_ui"` → **2 passed / 0 failed（13.55s）**；相关回归 `-k "test_baseline_function_migrate_ui or test_ac_65_migrate_functions_ui or test_ac_64 or test_ac_270_ops_menu_and_readonly or test_ac_240_241_244_detail_panel_ui"` → **6 passed / 0 failed（31.82s）**（既有模块迁移 / 页签菜单项集合 / 既有多项菜单断言均绿，菜单仅**新增**一项未破坏既有断言）。
  - **AC-529 逐条证据**：① 功能节点 `⋯` 菜单出现「**迁移到…**」（`baseline-op-migrate-function-{fid}` 可见且文本逐字「迁移到…」）；② 单功能弹窗：标题逐字「迁移功能 · 要迁移的功能（来自「源模块」）」、提示行含「原模块：源模块」、`baseline-migrate-target-module` 可见、`baseline-migrate-functions` `to_have_count(0)`（只选目标模块）；目标下拉选项含「目标模块」且**不含**「源模块」；弹窗文本无 `#\d+` 裸 id；③ 提交 → toast「功能已迁移」、弹窗关闭；④ 树刷新：功能节点出现在目标模块下并带「来自源模块」标记；⑤ API 回查 `module_id == 目标模块`、`moved_from_module_id == 源模块`；⑥ 审计 `baseline.module.migrate` 存在且 `target_type='baseline_function'`、`before.module_id=源模块`、`after.module_id=目标模块`、`after.moved_from_module_id=源模块`；⑦ **非管理员 403**：member 账号（`page_as`）进基线管理 → 功能节点可见但 `[data-testid^='baseline-ops-']` count 0（与既有模块迁移口径一致：`canWrite=false` 隐藏整个 `⋯`）；非管理员令牌直调既有 migrate 端点 → **403** `code=NOT_PROJECT_ADMIN`、`message=「只有项目管理员可以修改功能基线」`（中文，不含原码）、功能未被迁移；⑧ **前端 403 中文映射**：`page.route` 拦截迁移 POST 返回 403 `NOT_PROJECT_ADMIN` → 界面 toast 显示中文（CODE_TEXT「只有项目管理员可以操作」），toast 文本无 `NOT_PROJECT_ADMIN`，失败不关闭弹窗（见 §6.2 D-25）。
  - **截图核对**：`.screenshots/T314/` 4 张 —— `...-ac-529-menu.png`（目检：功能节点 `⋯` 菜单 5 项，含「迁移到…」）、`...-ac-529-modal.png`（目检：标题含功能名与原模块；仅「目标模块」下拉，选项只列「目标模块」）、`...-ac-529-moved.png`（目检：toast「功能已迁移」；目标模块 1 个功能带「来自源模块」紫标；源模块 0 个功能）、`...-ac-529-403.png`（目检：member 账号可见树但无任何 `⋯` 按钮、无「新增模块」按钮）。
  - **红线自检**：R29（既有 testid 零改名；既有 e2e 零改动——旧菜单断言只验「这些项可见」不验「仅这些项」，新增项不破坏）✓；R19（弹窗 / 下拉 / toast / 403 message 全中文，无原码、无裸 id）✓；R30（**4 文件**，≤5）✓。

---

---

### T315 · Tab ③「丢弃与过滤」+ 类型列 + 空态摘要与截断提示

> **对应 AC**：AC-530 · **红线**：R19 / R29 / R30 · **归属**：19-E8 / D10

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（3 文件）** | 改：`web/src/pages/MatchDiscardedPanel.tsx` · `web/src/pages/MatchAnalysisPanel.tsx` · `tests/e2e/test_match_discard_split_ui.py` |
| **做什么** | ① `MatchAnalysisPanel.tsx` Tab ③ 名「未命中与丢弃」→「**丢弃与过滤**」（一处真实 label `MatchAnalysisPanel.tsx:1942` + 一处注释文案 `:1787` 同步）；② `MatchDiscardedPanel.tsx` 主表合并两类（实体丢弃 + 候选过滤），新增「**类型**」列 Tag；保留 200 条截断与计数（`match_filtered_truncated` 显示「仅展示前 200 条」）；空态文案 = 「本轮无实体丢弃」+「候选过滤 N 条（已折叠，展开查看）」+ 展开入口；③ e2e 更新：Tab 名、类型列、空态摘要、展开、截断提示；**后端口径不改**（`match_filtered` 仍 200 上限） |
| **不改什么** | **后端零改**（`matcher.py` 分桶不动）；既有 `match-discarded-*` testid 零改名；不改过滤原因中文映射 |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_match_discard_split_ui"` |
| **实跑核对点** | e2e 全绿（改断言不删用例）；类型列两类均可见；截断提示出现时不误导为总数；既有 AC-465 / 468 回归通过（若文案变更按新口径改断言并登记）；1024 / 1280 视口不重叠 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 增量分析 Tab → Tab ③ 丢弃与过滤`（空 `match_discarded` + 非空 `match_filtered` 场景）；再构造 >200 条过滤候选看截断提示。<br>**截图落哪**：`.screenshots/T315/`（`ac-530-empty-summary.png` / `ac-530-merged-table.png` / `ac-530-truncated.png`）。<br>**断言哪几处**：Tab 标题「丢弃与过滤」；类型列出现「实体丢弃 / 候选过滤」；空态有摘要 + 展开入口；truncated 有「仅展示前 200 条」；无裸 id / 原码。 |
| **红线自检** | R19 · R29 · R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`web/src/pages/MatchAnalysisPanel.tsx`（Tab ③ 真实 label `match-tab-discarded` 文案「未命中与丢弃」→「**丢弃与过滤**」+ Tab 区注释同步；**不改** testid / 逻辑）；`web/src/pages/MatchDiscardedPanel.tsx`（新增「**类型**」列（第一列，宽 104，`Tag`：实体丢弃=volcano / 候选过滤=default，testid `match-discarded-type-tag-{i}` / `match-filtered-type-tag-{i}`，见 §6.2 D-27）；`DISCARDED_TABLE_MAX_WIDTH` 加 `TYPE_COLUMN_WIDTH`；行模型 `DiscardedRow = MatchDiscardedItem & { kind?: 'discarded' \| 'filtered' }` + `withKind`；**合并口径（用户拍板「混合」，见 §6.2 D-26）**：有实体丢弃时主表 `dataSource = [...实体丢弃, ...候选过滤追加]`，实体丢弃为 0 时主表 `[]` 呈空态；空态 `match-discarded-empty`：「本轮无实体丢弃；候选过滤 {filteredCount} 条（已折叠，展开查看）」（`filteredCount` 与折叠区同源）+ 展开按钮 `match-discarded-filtered-expand`（点开受控 `Collapse.activeKey` 展开折叠区既有明细）；折叠区保留，`filteredTruncated` 时空态摘要与折叠条均带「（仅展示前 200 条）」；顶部 Alert「本轮丢弃 N 条」**只算实体丢弃**未动）；`tests/e2e/test_match_discard_split_ui.py`（既有 5 个用例按新口径**改断言不删用例**：AC-478 主表合并 20 行/第 1 页 13 实体丢弃 + 第 14 行起候选过滤、共 135 条、类型列 tag；AC-468 原因列头索引 3→4；AC-498 空态文案改「本轮无实体丢弃；候选过滤 13 条…」+ 展开入口点开可见折叠区明细；AC-498 全空态改「本轮无实体丢弃」且无展开按钮；AC-499 列序索引 +1（目标名列 1→2、col 240px、单元格 2/3）；**新增 3 条 `@pytest.mark.task("T315")` AC-530 用例**：空态摘要 + 展开入口（0 丢弃 / 175 过滤）、类型列合并两类（2+3=5 行 + 丢弃计数 2）、过滤截断提示（200 明细 / 计数 268 / 截断））。**未改**：后端零改（`matcher.py` 分桶不动）、过滤原因中文映射、既有 `match-discarded-*` testid；其他测试文件零改动。
  - **命令与结果**：`npm run build` → **✓**（built in 2.59s）；`npm run lint` → **33 warnings / 0 errors**（零新增）；`run_e2e.py -- -k "test_match_discard_split_ui"` → **14 passed / 0 failed（45.11s）**（既有 11 + 新增 3）；相关回归 `-k "test_match_discard_split_ui or test_match_analysis_t241_discarded_panel_ui or test_ac_500_match_surfaces_no_machine_code_ui or test_ac_286_289_incident_scenario_ui"` → **17 passed / 0 failed（58.05s）**。**变异**：M-a 去掉「类型」列 → **红**（2 failed：AC-478 与 AC-530 合并表类型 tag 断言）→ 还原；M-b 去掉截断提示（空态摘要 + 折叠条两处 `filteredTruncated` 文案）→ **红**（1 failed：`仅展示前 200 条` 断言）→ 还原后 17 passed。
  - **AC-530 逐条证据**：① Tab ③ 标题 ==「丢弃与过滤」（`match-tab-discarded` `to_have_text`）；② **类型列合并两类**：2 实体丢弃 + 3 候选过滤 → 主表 5 行，`match-discarded-type-tag-0/1` ==「实体丢弃」、`-2/-4` ==「候选过滤」，分页「共 5 条」；同时顶部 `match-discarded-summary` 仍「本轮丢弃 2 条」（**不混进丢弃计数**，不含「本轮丢弃 5」）；③ **空态摘要 + 展开入口**：`match_discarded_count=0` + `match_filtered_count=175`（共 175 条明细）→ `match-discarded-empty` 含「本轮无实体丢弃」「候选过滤 175 条」「已折叠，展开查看」，主表 0 行；折叠条 `match-discarded-filtered-summary` 含「本轮过滤候选 175 次」（与空态摘要**同源** `filteredCount`），默认 `match-filtered-table` count 0；点 `match-discarded-filtered-expand` → 折叠表可见、含「运维侧候选（同名不同域）」、折叠内分页「共 175 条」；④ **截断提示**：`match_filtered_truncated=true` + 200 条明细 / 计数 268 → 空态摘要与折叠条均含「仅展示前 200 条」；展开后折叠表「共 200 条」、10 页、首屏 20 行（**明细行数 ≠ 总数不矛盾**）；⑤ **无原码 / 无裸 id**：面板文本 `MATCH_` 与 `#\d+` 均为 0 命中；⑥ 后端口径未改（零后端文件改动）。
  - **截图核对**：`.screenshots/T315/` 3 张 —— `...-ac-530-empty-summary.png`（目检：Tab「丢弃与过滤」；Alert「本轮丢弃 0 条（本轮无判定失败）」+ 过滤说明 175 次；5 列表头含「类型」；空态「本轮无实体丢弃；候选过滤 175 条（已折叠，展开查看）展开查看」；折叠条「本轮过滤候选 175 次（正常过滤，不影响结论）」）、`...-ac-530-merged-table.png`（目检：Alert「本轮丢弃 2 条」；主表 5 行：前 2 行类型「实体丢弃」橙标、后 3 行「候选过滤」灰标；分页「共 5 条」；折叠条 3 次）、`...-ac-530-truncated.png`（目检：空态摘要与折叠条均带「（仅展示前 200 条）」）。
  - **红线自检**：R19（类型 / 空态 / 截断 / 折叠文案全中文，无原码 / 无裸 id）✓；R29（既有 `match-discarded-*` / `match-filtered-*` / `match-tab-discarded` testid 零改名；既有用例**改断言不删用例**——5 个函数名全部保留，新增 3 条 AC-530 用例）✓；R30（**3 文件**，≤5）✓。

---

### T316a · D13 第一部分：`LLMRequest.temperature` 默认 `None` + provider 仅显式传时写 body

> **对应 AC**：AC-541（默认不传段） · **红线**：R49 / R29 / R30 · **归属**：19-E3 / D13 / B4

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（3 文件）** | 改：`app/llm/schemas.py` · `app/llm/openai_compat.py` · `tests/llm/test_openai_compat.py` |
| **做什么** | ① `LLMRequest.temperature: float | None = None`（原 `float = 0.0`）；② `openai_compat.py` payload 构造：仅当 `request.temperature is not None` 才写 `payload["temperature"]`（默认请求体与现状逐字节一致）；③ `tests/llm/test_openai_compat.py`：既有 `:133-143`（body 不含 temperature）与约 `:480`（body keys）**改断言不删用例**；新增「显式传 `temperature=0` → body 含 `temperature: 0`」断言；④ **docstring 注明例外范围**：`app/llm/openai_compat.py:12-13` 现有设计取舍是「**不传 `temperature`**：不同供应商默认值差异大，传固定值反而制造行为不一致」（12.11 期刻意取舍）→ D13 是**局部例外**（仅推导链路显式传 0），需在该文件 docstring 注明例外范围，避免后人把全局默认改回去；⑤ 检查全部 `LLMRequest(` 构造点确认未传 temperature 的调用方行为不变 |
| **不改什么** | 不改 `max_tokens` / `thinking_disabled_params` 逻辑；不改其他任务调用参数；不改 `app/baselines/derive.py`（T316b） |
| **验证命令** | `pytest tests/llm/test_openai_compat.py`；`pytest tests/llm`（回归） |
| **实跑核对点** | 默认 body 不含 `temperature`；显式 0 时含 `temperature: 0`；既有用例无删除（diff 仅断言改）；变异 M5（无条件写 temperature）→ 默认不含断言红后还原 |
| **红线自检** | R49（默认不传）· R29（改断言不删用例）· R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（4 文件 = 代码 3 + 测试 1，≤5；经用户拍板扩 1 个调用点文件，见 §6.2 D-28）**：`app/llm/schemas.py`（`LLMRequest.temperature: float | None = None`（原 `float = 0.0`）+ 注释说明默认不传口径）；`app/llm/openai_compat.py`（① 文件头 docstring 原「不传 temperature」改为「**默认不传**（12.11 期取舍）+ **19 期 T316a（AC-541 / D13）局部例外**：仅文档推导链路（逐章分析 + 阶段 2 全局归并）显式传 `temperature=0` 换可复现（R49），其余调用方保持 `None`，**不要把全局默认改回固定值**」（F6）；② `chat()` 构造 body 后加 `if req.temperature is not None: payload["temperature"] = req.temperature` —— 默认不发该键，请求体与 12.11 期现状逐字节一致）；`app/incremental/apply.py`（删掉回写抽取 `LLMRequest(..., temperature=0.0)` 的显式实参 + 注释：默认 `None` 不传，回写抽取请求体与改造前逐字节一致——**调用点核对发现**它原本显式写死 0.0，provider 改为「显式给值就写」后会让回写抽取 body 冒出 `temperature: 0`，与 D13「仅推导链路显式传 0」矛盾 → 征询后用户拍板删除）；`tests/llm/test_openai_compat.py`（既有 `test_ac_111_body_has_no_temperature_or_max_tokens` **改断言不删用例**：补 `request.temperature is None` 契约断言 + 更新说明；既有 `test_ac_297_no_thinking_params_means_no_400`（`set(body) == {"model","messages"}`）补说明并保留；**新增** `test_ac_541_explicit_temperature_zero_is_sent`：显式 `temperature=0` → `body["temperature"] == 0`）。**未改**：`max_tokens` / `thinking_disabled_params` 逻辑、其他调用点参数、`app/baselines/derive.py`（T316b）、`MockProvider`。
  - **命令与结果**：`pytest tests/llm/test_openai_compat.py` → **57 passed / 0 failed**（改前 56 + 新增 1）；`pytest tests/llm`（回归）→ **235 passed / 0 failed**；额外回归 `pytest tests/incremental/test_match_apply_writeback.py`（回写抽取调用方）→ **25 passed / 0 failed**；**变异 M5**（provider 去掉 `if req.temperature is not None` 守卫，无条件 `payload["temperature"] = req.temperature`）→ **2 failed**（`test_ac_111_body_has_no_temperature_or_max_tokens`：`'temperature' not in {... 'temperature': None}`；`test_ac_297_no_thinking_params_means_no_400`：body keys 多出 `temperature`）→ 还原后 57 passed。**环境注记**：跑 writeback 回归时发现测试库 `aitest_copilot_test` 停在 `0045`（缺 `baseline_field_provenance` 表，与本任务改动无关），按 conftest 提示用 `TEST_DB_DSN` 执行 `alembic upgrade head` 升到 `0046` 后 25 passed。
  - **AC-541（请求体段）逐条证据**：① **默认 `LLMRequest.temperature is None`** → 请求体**不含** `temperature`（`test_ac_111_body_has_no_temperature_or_max_tokens` 断言 `request.temperature is None` + `"temperature" not in body`；`test_ac_297...` 仍断言默认 body 仅 `{"model","messages"}`）；② **显式传 0 → body 含 `temperature: 0`**（新增用例断言 `"temperature" in body and body["temperature"] == 0`）；③ **其余调用方行为不变**：全仓 `LLMRequest(` 构造点核对（13 处）只有 `apply.py` 曾显式传 0.0（已删，回默认）；其余 12 处未传 `temperature` → 默认 `None` → body 不变；无任何代码读 `request.temperature` 做审计/日志；`apply.py` 显式 0.0 删除后回写抽取请求体与改造前逐字节一致；④ docstring 已注明**局部例外范围**（F6：仅推导链路显式传 0，12.11 期「全局不传」取舍不被推翻）。
  - **红线自检**：R49（默认不传、仅推导例外显式 0——本任务只打地基）✓；R29（既有用例改断言不删用例——2 条函数名保留，新增 1 条）✓；R30（代码 3 文件 + 测试 1 文件 = 4 文件，≤5）✓。

---

---

### T316b · D13 第二部分：推导链路显式 `temperature=0` + 审计模型参数

> **对应 AC**：AC-541（推导段） · **红线**：R49 / R30 · **归属**：19-E3 / D13 / S4

| 项 | 内容 |
|---|---|
| **前置** | T316a · T309（无关但编号在前；call_count 落 T318） |
| **产出（3 文件）** | 改：`app/baselines/derive.py`（`LLMRequest` 显式 `temperature=0`）· `app/baselines/service.py`（`baseline.derive.run` 审计 JSON 增 `model` / `temperature` / `max_tokens`）；新建：`tests/baselines/test_derive_reproducibility.py` |
| **做什么** | ① `derive.py` `run_derive` 每章构造 `LLMRequest` 时显式传 `temperature=0`（阶段 2 请求在 T318 同步补 `temperature=0`）；② `service.py` 写 `baseline.derive.run` 审计 `after_data` 增 `model`（实际模型名）/ `temperature`（0）/ `max_tokens`（实际上限或 null）；③ 单测：mock provider 捕获请求 `temperature == 0`；审计 JSON 含三参数；非推导任务调用（如增量语义补全）不传 → 用假 provider 断言 body 无 temperature（可复用 `test_openai_compat` 口径）；④ 验收记录中标注 provider 是否支持固定温度（如 MiniMax-M3 支持 / 不支持则记「不可复现」） |
| **不改什么** | 不改 `LLMRequest` 默认值（T316a 已改）；不改非推导链路调用；不改 prompt 正文 / 模板 |
| **验证命令** | `pytest tests/baselines/test_derive_reproducibility.py tests/llm/test_openai_compat.py`；`pytest tests/baselines`（回归） |
| **实跑核对点** | 每章请求 `temperature=0` 断言绿；审计 JSON 三参数存在且值正确；其他任务请求 body 无 temperature；既有 derive 测试全绿 |
| **红线自检** | R49（审计可核 + 不假绿）· R30（3 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（3 文件，代码+测试 ≤5）**：`app/baselines/derive.py`（新增常量 `DERIVE_TEMPERATURE = 0`（注释说明是 `openai_compat.py`「默认不传」的局部例外，join `__all__`）；`run_derive` 每章 `LLMRequest(..., temperature=DERIVE_TEMPERATURE)`；**单章坏 JSON 重试（R36）复用同一个 `request` 对象**（`retry_response = provider.chat(request)` 未改）——重试也带 `temperature=0`）；`app/baselines/service.py`（`baseline.derive.run` 审计 `after_data` 增 3 键：`model`（`getattr(provider,'model',None) or getattr(provider,'name',None)`——MockProvider 回退 `"mock"`）、`temperature`（`derive_engine.DERIVE_TEMPERATURE` = 0）、`max_tokens`（`getattr(provider,'max_tokens',None)`，无则 `None`），既有键 `document_id / document_version_id / template_id / provider / stats` 全部保留）；**新建** `tests/baselines/test_derive_reproducibility.py`（3 用例）。**未改**：`LLMRequest` 默认值、非推导链路调用、prompt 正文 / 模板、阶段 2 请求（按卡片归 T318）。
  - **命令与结果**：`pytest tests/baselines/test_derive_reproducibility.py tests/llm/test_openai_compat.py` → **60 passed / 0 failed**（57 + 新增 3）；`pytest tests/baselines`（回归）→ **337 passed / 0 failed**（既有 `baseline.derive.run` 审计断言仅查 `secret not in after_data` / action 集合，无键集合断言，**零破坏**）。**变异**：M-a 去掉推导 `temperature=DERIVE_TEMPERATURE` → **3 failed**（每章 `[None, None] != [0, 0]` / 重试 `None != 0` / 协议层 `KeyError: 'temperature'`）→ 还原；M-b 审计 `after_data` 去掉 `model` → **2 failed**（`KeyError: 'model'`，Mock 与协议层审计断言红）→ 还原后 60 passed。
  - **AC-541（推导段 / 审计段）逐条证据**：① **每章请求显式 `temperature=0`**：`MockProvider.calls` 两章 `[0, 0]`；② **单章重试复用同一 request**（R36）：坏 JSON 首轮 + 重试 `len(calls)==2` 且 `calls[0] is calls[1]`、`temperature == 0`；③ **协议层真发出**：`OpenAICompatProvider` + `httpx.MockTransport` 跑真实 `/derive` 接口（零真实 socket），请求体 `temperature == 0`、`model == "deepseek-chat"`、`max_tokens == 4096`；④ **审计 `after_data` 三参数**：Mock 场景 `model="mock"` / `temperature=0` / `max_tokens=None`；协议层场景 `model="deepseek-chat"` / `temperature=0` / `max_tokens=4096`（provider 不回显能力时也按实际传入值记账）；既有 5 键保留；⑤ **非推导调用不带**：同一真实 provider `chat(LLMRequest(system="s", user="u"))` → 请求体 `"temperature" not in body`（T316a 口径回归，绿）；⑥ **验收记录标注（R49 不假绿）**：自动化只证明「协议层实际发出 `temperature: 0`」；真实供应商是否支持/忽略固定温度**未在自动化内验证**，待 T322 真实模型验收时按供应商标注（若供应商忽略/拒绝该参数须显式记「不可复现」，见 §6.2 D-29）。
  - **红线自检**：R49（审计可核 + 不假绿：审计三参数可查、真实供应商支持性未验证处显式留待标注）✓；R30（**3 文件**，≤5）✓。

---

---

### T317 · 推导上下文完整三层功能列表 + 预算分账（P2-1-A）

> **对应 AC**：AC-531 · **红线**：R28 / R44 / R30 · **归属**：19-E3 / P2-1-A / S7

| 项 | 内容 |
|---|---|
| **前置** | T316b |
| **产出（2 文件）** | 改：`app/baselines/derive.py`；新建：`tests/baselines/test_derive_context_budget.py` |
| **做什么** | ① `_render_chapter_context` 升级为「相邻章标题 + 完整功能列表（模块 → 功能 → 功能点）」三层渲染；② `build_user_prompt` 预算分账：`total = max_chars`（默认配置 8000）；`context_cap = int(total * 0.25)`；先按上限截上下文（先截完整功能列表尾部并注明「已省略 N 项」，相邻章标题优先保留），剩余 `total - context_cap` 保底给章节正文；**正文优先口径保持现状不变**（`derive.py:309-362` 已是正文优先：先保完整正文、再压上下文；上下文让位后正文才截）——本期**不改**这段逻辑，只新增上下文独立上限；③ `DeriveStats` / 审计可选记录 `context_truncated`（截断与否，不破坏既有字段）；④ 单测：三层结构渲染、**上下文 25% 独立上限**、正文保底（现状已满足，回归钉住）、超限省略标注、相邻章标题优先、空模块/空功能渲染、旧接口兼容（不传上下文时行为不变）、调用次数仍 N 章 = N 次（R28） |
| **不改什么** | **不改模板正文**（V6 已在 T309，S6）；不改调用次数（阶段 1 = N 章）；不加代码枚举/相似度（R44）；不改阶段 2（T318） |
| **验证命令** | `pytest tests/baselines/test_derive_context_budget.py tests/baselines/test_derive_reproducibility.py`；`pytest tests/baselines`（回归） |
| **实跑核对点** | 新增用例全绿；旧上下文相关断言按 AC-531 更新（改断言不删用例，登记 §6.2）；变异 M6（**去掉上下文 25% 独立上限**）→ 上限断言红后还原；另回归断言「正文保底」在现状下即绿（本期不改正文优先逻辑） |
| **红线自检** | R28（调用次数不变）· R44（信息给模型、不写代码规则）· R30（2 文件） |

- **执行记录（2026-12-31 · ✅）**：
  - **文件清单（6 文件：代码 3 + 测试 3；超 R30 1 个，已征询用户拍板并登记 §6.2 D-30）**：改 `app/baselines/derive.py`（常量 `MAX_CONTEXT_MODULE_NAMES = 20` → `CONTEXT_BUDGET_RATIO = 0.25`，`__all__` 同步删旧加新；新增 `_render_produced_items(structure)`（模块 / 功能 / 功能点三层短名行，空名跳过）与 `_render_chapter_context(..., max_chars=None) -> tuple[str, bool]`（`## 相邻章标题` + `## 已产出的功能结构（模块 → 功能 → 功能点；本次推导到目前为止）`；条目 `- 模块：X` / `  - 功能：Y` / `    - 功能点：Z`；空结构 `- （无）`；超 `max_chars` 按条目贪心保留并尾部追加 `- （其余 N 项已省略）`，相邻章标题优先保留）；`build_user_prompt` 公开签名 `produced_module_names: Sequence[str] | None` → `produced_structure: Sequence[dict] | None`（薄包装内部 `_build_user_prompt(...) -> tuple[str, bool]`）；`_build_user_prompt`：`context_cap = int(max_chars * CONTEXT_BUDGET_RATIO) if max_chars is not None else None`，上下文按 cap 渲染；整段不超 `max_chars` 直接返回；超限走**原「正文优先」逻辑一行未改**（先 `room` 压上下文保完整正文 → 上下文让位 → 正文截断），返回 `context_truncated=True`；`DeriveResult` 新增 `context_truncated: bool = False`；新增 `_produced_structure(tree)` 投影三层；`run_derive` 删 `produced_module_names` / `seen_module_names`，改每章 `_build_user_prompt(..., produced_structure=_produced_structure(tree))` 并累加 `context_truncated`，返回 `DeriveResult(..., context_truncated=context_truncated)`）；改 `app/baselines/service.py`（`run_document_derive` 的 `stats` 增 `"context_truncated": result.context_truncated`）；改 `app/baselines/schemas.py`（`DeriveStats` 增 `context_truncated: bool = False`，否则 API 响应丢该字段）；改 `tests/baselines/test_derive_context.py`（**改断言不删用例**：6 处 `produced_module_names=[...]` → `produced_structure=[...]`；`test_ac_488_prompt_contains_two_context_sections` 改断言三层行与 `## 已产出的功能结构`；`test_ac_488_produced_module_names_capped_at_20_with_omitted_note`（函数名保留）改断言 25% 上限（`max_chars=800` → cap=200，`已省略`、`- 业务域24` 不在、`context_len <= cap`）；`test_ac_488_run_derive_rolls_produced_modules_and_keeps_call_count` 改断言三层行 + 第二章不含 `- 模块：上传` + 调用次数仍 2 次（R28））；改 `tests/baselines/test_progress.py`（`test_progress_does_not_touch_business_table` 的 `set(derive.stats)` 精确键集合断言加 `"context_truncated"`，**改断言不删用例**）；**新建** `tests/baselines/test_derive_context_budget.py`（7 用例：三层渲染 / 空结构 `（无）` / 25% 上限尾部截断 + `已省略` / 相邻章标题优先 / 正文保底 `total - context_cap` / stats + 审计 `context_truncated=True`（120 模块、2 章 2 次调用）/ 未超限 `False` 且无 `已省略`）。
  - **命令与结果**：定向 `pytest tests/baselines/test_derive_context_budget.py tests/baselines/test_derive_context.py tests/baselines/test_derive_reproducibility.py` → **29 passed / 0 failed**；`python scripts/check_frontend_contract.py` → exit 0；回归 `pytest tests/baselines` → **344 passed / 0 failed**。**变异**：M6 去掉 25% 上下文上限（`context_cap = None`）→ **3 failed**（`上下文长度 918 应 ≤ 250` / 相邻章优先断言 `'项已省略）' not in` / `context_truncated` 断言 `False is True`）→ 还原；M7 破坏正文优先（去掉「先压缩上下文保完整正文」分支，直接按剩余预算截正文）→ **2 failed**（`test_ac_488_budget_trims_context_before_body` / `test_ac_488_context_dropped_before_body_is_truncated`）→ 还原后 29 passed。
  - **AC-531 逐条证据**：① **三层完整功能列表**：`test_ac_531_context_renders_full_three_layers`（`- 模块：登录` / `  - 功能：账号密码登录` / `    - 功能点：错误次数限制`，层级顺序 + 空名跳过）+ `test_ac_488_prompt_contains_two_context_sections`；② **预算分账（上下文上限 `int(total*0.25)`、正文保底 `total - 上下文上限`）**：`test_ac_531_context_cap_is_25_percent_and_trims_tail_with_omitted_note`（`total=1000` → cap=250，`context_len <= 250`，`len(prompt) <= total`，正文完整保留）；`test_ac_531_body_keeps_budget_total_minus_context_cap`（上下文吃满 cap 时正文仍完整）；③ **超上限先截上下文尾部并标注省略数量**：`- 模块：业务域00` 在、`- 模块：业务域39` 不在、`项已省略）` 在；`test_ac_531_adjacent_titles_prioritized_on_tight_context_budget`（cap=120 时相邻章标题仍保住）；④ **正文优先口径与现状一致（本期不改）**：`test_ac_488_budget_trims_context_before_body` / `test_ac_488_context_dropped_before_body_is_truncated` 零改动即绿；⑤ **stats / 审计**：`test_ac_531_stats_and_audit_record_context_truncated_true`（`body["stats"]["context_truncated"] is True` + 审计 `after_data["stats"]["context_truncated"] is True`，`len(provider.calls) == 2` = 章数）；`test_ac_531_stats_context_truncated_false_when_fits`；⑥ **不传上下文参数时行为不变**：`test_build_user_prompt_without_context_is_byte_identical` / `test_build_user_prompt_without_context_keeps_legacy_truncation` 原样通过；⑦ **R44**：只把信息给模型（三层短名），不加代码枚举 / 相似度规则。
  - **红线自检**：R28（调用次数不变：`run_derive` 2 章 = 2 次，`test_ac_488_run_derive_rolls_produced_modules_and_keeps_call_count` + `test_ac_531_stats_and_audit_record_context_truncated_true`）✓；R44（信息给模型、不写代码规则）✓；R30（**6 文件 > 5**，超 1 个，已征询用户拍板并登记 §6.2 D-30）⚠已登记。

---

### T318 · 阶段 2 全局归并 + `merge_skipped` 降级 + `call_count` / 审计 + R45

> **19 期执行期拆分（2026-12-31 用户拍板，见 §6.2 D-31）**：实际需改 13 文件超 R30，拆为
> **T318a**（阶段 2 核心，2 文件：`derive.py` + 新建 `test_derive_global_merge.py`）→
> **T318b**（stats/审计/契约 + 2 个测试，4 文件：`service.py` · `schemas.py` · `test_progress.py` · `test_derive.py`）→
> **T318c**（4 个既有测试改断言，4 文件：`test_derive_context.py` · `test_derive_context_budget.py` · `test_derive_reproducibility.py` · `test_derive_jump_expectations.py`）→
> **T318d**（前端，3 文件：`BaselineDeriveDrawer.tsx` · `web/src/api/index.ts` · 新建 `test_derive_merge_skipped_ui.py`）。
> 顺序 T318a → T318b → T318c → T318d；全量 `pytest tests/baselines` 在 T318c 改完断言后才绿。

> **对应 AC**：AC-533 · **红线**：R45 / R28 / R44 / R19 / R30 · **归属**：19-E1 / 19-E3 / P2-1-B / S5 / B3

| 项 | 内容 |
|---|---|
| **前置** | T317 · T309（`call_count` 列） |
| **产出（5 文件）** | 改：`app/baselines/derive.py`（阶段 2）· `app/baselines/service.py`（`call_count` 落库 + 审计 `model_call_count`）· `web/src/pages/BaselineDeriveDrawer.tsx`（merge_skipped 中文展示）；新建：`tests/baselines/test_derive_global_merge.py` · `tests/e2e/test_derive_merge_skipped_ui.py` |
| **做什么** | ① `derive.py`：阶段 2 归并调用（+1 次，`temperature=0`、不重试）：输入阶段 1 结构摘要，上限 `int(total * 0.40)`（超限按模块逐级截断：先省功能点，再省尾部模块 + 省略说明，仍调用）；输出只合并/重命名，**不允许新增功能**；解析非法 / provider 异常 / 功能数 > 阶段 1 → 保留阶段 1 + `DeriveStats.merge_skipped=True` + `merge_skip_reason`（与 `partial_failure` 区分）；成功 → 替换候选结构；阶段 2 放在既有代码兜底（`merge_same_domain_functions` 等）**之前**；② `service.py`：`derive.call_count = 章数 + 1`（阶段 2 失败也记 1）；审计 `baseline.derive.run` JSON 增 `model_call_count`（与 `call_count` 一致）；③ 前端 `BaselineDeriveDrawer.tsx`：在 stats 区**新增** `merge_skipped` Tag + 原因中文映射（与「已处理章节」同行；不露原码）；**前端本期不展示 `partial_failure`**（两者区分只在后端 stats / API 层）；④ 单测：调用数 == 章数 + 1、降级保留阶段 1 且不标 `partial_failure`、功能数超限丢弃阶段 2、阶段 2 输入截断仍调用、归并结果替换、代码兜底仍在阶段 2 之后；⑤ e2e `test_derive_merge_skipped_ui.py`：mock provider 让阶段 2 失败 → 抽屉展示「全局归并已跳过」中文提示且阶段 1 候选仍在 |
| **不改什么** | 不改 `partial_failure` / `failed_chapters` 既有语义；不改重试口径（R42）；不改模板正文；不改 `llm_run_logs` 表结构（`call_count` 只在 `baseline_derives` 与审计 JSON 两处对照） |
| **验证命令** | `pytest tests/baselines/test_derive_global_merge.py tests/baselines/test_derive_context_budget.py`；`pytest tests/baselines`（回归）；`npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_derive_merge_skipped_ui"` |
| **实跑核对点** | `call_count == 章数 + 1` 与审计 `model_call_count` 一致；降级不标 `partial_failure`（**后端 stats / API 层断言**）；前端只见 `merge_skipped` 中文 Tag；变异 M6（失败标 partial_failure / 去掉功能数校验）→ 对应断言红后还原；前端无原码；lint 零新增 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 文档推导 → 选文档跑推导（mock 阶段 2 失败场景）→ 打开推导记录抽屉 → 看统计与归并状态`。<br>**截图落哪**：`.screenshots/T318/`（`ac-533-merge-skipped.png` / `ac-533-merged-count.png`）。<br>**断言哪几处**：`baseline-derive-merge-skipped` 可见且文案中文（无 `merge_skipped` 原码 / 无英文枚举）；阶段 1 候选 / 模块功能点统计仍显示；失败原因中文可读；1024 视口不折行。 |
| **红线自检** | R45（+1 次、两处对照）· R28（阶段 1 N 章 = N 次）· R44（归并靠模型）· R19（中文展示）· R30（5 文件） |

- **T318a 执行记录（2026-12-31 · ✅）**：
  - **文件清单（2 文件，≤5）**：改 `app/baselines/derive.py`（新增常量 `MERGE_SYSTEM_PROMPT`（前缀 `[DERIVE_MERGE_SYSTEM]`，与 `[DERIVE_SYSTEM]` 区分；MockProvider 无此分支 → 默认响应判非法 → 走 D14 降级，既有默认单测/e2e 阶段 1 结果不受影响）、`MERGE_INPUT_BUDGET_RATIO = 0.40`、`MERGE_SKIP_LLM_OUTPUT_INVALID` / `MERGE_SKIP_PROVIDER_ERROR` / `MERGE_SKIP_FUNCTION_COUNT_EXCEEDED`（均进 `__all__`）；新增 `MergeFunctionCountExceeded(LLMOutputInvalid)`、`build_merge_prompt(modules, *, max_chars=None)`（阶段 1 三层结构摘要，不含章节正文；上限 `int(total*0.40)`；超限先省功能点并注明「功能点已省略」→ 再省尾部模块 + 「其余 N 个模块已省略」→ 仍调用）、`parse_merge_output(content, *, stage1_function_count)`（复用 `parse_modules` 校验合法 + 功能数 ≤ 阶段 1，超出抛 `MergeFunctionCountExceeded`；阶段 1 有功能而归并结果清空全部功能 → `LLMOutputInvalid`）、`_merge_candidates` / `_inherit_missing`（归并结果转候选树；同名节点从阶段 1 继承字段与章节来源）；`DeriveResult` 增 `merge_skipped: bool = False` / `merge_skip_reason: str | None = None`；`run_derive` 阶段 2 位于「全无产出失败」判定之后、`merge_same_domain_functions` 等代码兜底之前：`LLMRequest(system=MERGE_SYSTEM_PROMPT, user=merge_prompt, temperature=DERIVE_TEMPERATURE)` **不重试**；provider 异常 → `provider_error`、`LLMOutputInvalid` → `llm_output_invalid`、功能数超 → `function_count_exceeded`，均保留阶段 1；成功 → 替换阶段 1 候选结构）；**新建** `tests/baselines/test_derive_global_merge.py`（12 用例）。
  - **命令与结果**：定向 `pytest tests/baselines/test_derive_global_merge.py` → **12 passed / 0 failed**（按用户指令本轮**不跑**全量 `tests/baselines`——6 个既有测试的调用数 / stats 键集合断言未改，归 T318b/T318c）。**变异**：M-1 去掉功能数校验 → **2 failed**（`parse_merge_output` 不抛 `MergeFunctionCountExceeded` / 超限用例 `merge_skipped` `False is True`）→ 还原；M-2 阶段 2 失败不标降级（`merge_skipped=False`）→ **4 failed**（功能数超限 / 非法输出 / provider 异常 / 输入截断四条降级断言红）→ 还原后 12 passed。
  - **AC-533（阶段 2 引擎段）逐条证据**：① **固定 +1 次调用（R45）**：`test_ac_533_run_derive_adds_one_merge_call_with_fixed_temperature_and_summary`（2 章 → `len(provider.calls) == 3`，第 3 次 `system == MERGE_SYSTEM_PROMPT`、`temperature == 0`、输入为结构摘要且不含章节正文）；② **输入上限 40% + 逐级截断后仍调用**：`test_ac_533_merge_prompt_caps_input_at_40_percent_and_drops_points_first`（`total=1000` → cap=400，先省功能点）、`test_ac_533_merge_prompt_drops_tail_modules_with_omitted_note_on_tight_budget`（cap=120 省尾部模块 + 省略数量）、`test_ac_533_stage2_input_truncated_still_calls_and_keeps_stage1`（3 章 + 1 次阶段 2，输入截断仍调用、阶段 1 的 12 模块全保留）；③ **成功 → 替换候选结构**：`test_ac_533_stage2_success_replaces_stage1_structure_and_inherits_fields`（2 模块归并为 1 模块 2 功能，同名节点继承 `description` / `function_desc` / `source_chapter_title`）；④ **功能数 > 阶段 1 → 丢弃阶段 2**：`test_ac_533_stage2_function_count_exceeded_discards_stage2_and_keeps_stage1`（`merge_skipped=True`、reason=`function_count_exceeded`、保留阶段 1、`len(calls)==2` 不重试）；⑤ **非法输出 / provider 异常 → 保留阶段 1 + 降级（不重试、不整轮失败）**：`test_ac_533_stage2_invalid_output_degrades_without_retry`（`llm_output_invalid`）、`test_ac_533_stage2_provider_error_degrades_and_keeps_stage1`（`provider_error`）；⑥ **阶段 2 在代码兜底之前**：`test_ac_533_code_fallback_runs_after_stage2`（阶段 2 把模块改名「账号」后，`/login` 仍被 `merge_same_domain_functions` 并入业务功能「登录」）；⑦ **解析硬校验**：`test_ac_533_parse_merge_output_valid_and_invalid_and_exceeded`。
  - **红线自检**：R45（阶段 2 固定 +1 次，R28 阶段 1 N 章 = N 次不变）✓；R44（归并靠模型，未加代码枚举 / 相似度）✓；R29（本轮不改既有用例，T318b/T318c 改断言不删用例）✓；R30（2 文件，≤5；拆分已登记 D-31）✓。
  - **待 T318b/T318c/T318d**：`call_count` 落库 + 审计 `model_call_count` + `DeriveStats` 两字段 + `test_progress.py`/`test_derive.py` 改断言（T318b）；其余 4 个既有测试改断言（T318c）；前端 `BaselineDeriveDrawer.tsx` + `web/src/api/index.ts` + e2e（T318d）。

- **T318b 执行记录（2026-12-31 · ✅）**：
  - **文件清单（4 文件，≤5）**：改 `app/baselines/service.py`（`derive.call_count = result.chapter_count + 1`（阶段 2 失败也记 1 次）；`stats` 增 `merge_skipped` / `merge_skip_reason`（放 `context_truncated` 后，既有键不动；`partial_failure` / `failed_chapters` 语义不动——阶段 2 降级不标 `partial_failure`）；审计 `baseline.derive.run` `after_data` 增 `model_call_count`（== `derive.call_count`，与 `baseline_derives.call_count` 两处对照 R45））；改 `app/baselines/schemas.py`（`DeriveStats` 增 `merge_skipped: bool = False` / `merge_skip_reason: str | None = None`）；改 `tests/baselines/test_progress.py`（`set(derive.stats)` 精确键集合加两键，改断言不删用例）；改 `tests/baselines/test_derive.py`（**9 处 `len(provider.calls)` 中 8 处 +1**：L139 / L355 / L871 / L1239 / L1262 / L1279 / L1322 / L1367（逐处核对均属「走完阶段 1 的推导」）；**L1398 保持 4**（全章坏输出在阶段 2 之前整轮失败，不产生阶段 2 调用）；**另发现第 10 处** `test_ac_123_blank_chapters_are_skipped_without_calls` 的 `provider.calls == []` → 改断言为「无章节调用、仅阶段 2 归并 1 次」（`len(provider.calls) == 1` 且 `system` 以 `[DERIVE_MERGE_SYSTEM]` 开头，函数名保留、不删用例）；**追加 2 条 AC-533 用例**：`test_ac_533_stats_and_audit_record_merge_skipped_and_call_count`、`test_ac_533_stats_and_audit_record_merge_success_call_count`）。
  - **命令与结果**：定向 `pytest tests/baselines/test_progress.py tests/baselines/test_derive.py` → **77 passed / 0 failed**；`check_frontend_contract.py` → **exit 0**（`DeriveStats` 不在 PAIRS 锚点清单内，字段加法零破坏）；按指令**不跑全量**（其余 4 个既有测试归 T318c）。**变异**：M-a `partial_failure` 改成 `failed_chapters > 0 or result.merge_skipped` → **2 failed**（`test_ac_511_bad_json_retry_succeeds_and_persists_candidates` 与新增降级用例的 `partial_failure is False` 断言红）→ 还原；M-b `call_count` 不 +1（只记章数）→ **2 failed**（两条新增 AC-533 用例 `assert 2 == 3`）→ 还原后 77 passed。
  - **AC-533（stats / 审计段）逐条证据**：① **阶段 2 降级**：`stats["merge_skipped"] is True` + `merge_skip_reason == "llm_output_invalid"` + `partial_failure is False` + `failed_chapters == 0` + 阶段 1 的 2 模块 / 2 功能保留（`test_ac_533_stats_and_audit_record_merge_skipped_and_call_count`）；② **阶段 2 成功**：`merge_skipped is False` + `merge_skip_reason is None` + 归并后 `module_count == 1` / `function_count == 2`（`test_ac_533_stats_and_audit_record_merge_success_call_count`）；③ **两处对照（R45）**：两条用例均断言 `derive.call_count == 3`（2 章 + 1）、`len(provider.calls) == 3`、审计 `after_data["model_call_count"] == derive.call_count == 3`；④ **与章节失败区分**：降级场景 `partial_failure` 为 `False`（仅 `failed_chapters > 0` 才为 `True`，既有 AC-512 用例回归绿）；⑤ **API 响应带字段**：`DeriveStats` 两字段进响应 JSON（否则 Pydantic 丢弃）。
  - **红线自检**：R45（+1 次、`call_count` 与审计 `model_call_count` 两处对照）✓；R29（改断言不删用例：test_progress 键集合、test_derive 8 处 +1 + L1398 注释 + 第 10 处改断言，既有函数名全部保留；新增 2 条）✓；R30（4 文件，≤5）✓。

- **T318c 执行记录（2026-12-31 · ✅）**：
  - **文件清单（4 文件，≤5）**：改 `tests/baselines/test_derive_context.py`（`test_ac_488_run_derive_rolls_produced_modules_and_keeps_call_count`：调用数 2 → 3（2 章 + 1 次阶段 2，R45），并断言第 3 次 `system == MERGE_SYSTEM_PROMPT`）；改 `tests/baselines/test_derive_context_budget.py`（`test_ac_531_stats_and_audit_record_context_truncated_true` 与 `test_ac_531_stats_context_truncated_false_when_fits`：调用数 2 → 3，前者断言第 3 次为阶段 2）；改 `tests/baselines/test_derive_jump_expectations.py`（`test_ac_513_run_derive_applies_sink_without_extra_model_call`：1 章 + 1 次阶段 2 = 2，原「代码兜底不增加模型调用」口径改为「代码兜底不增加模型调用，阶段 2 固定 +1 次」）；改 `tests/baselines/test_derive_reproducibility.py`（`test_ac_541_derive_chapter_requests_fix_temperature_zero`：2 → 3 次调用且三次 `temperature` 全 0、第 3 次为阶段 2；`test_ac_541_derive_retry_reuses_same_request_with_temperature_zero`：2 → 3 次（首轮 + 重试 + 阶段 2），R36「重试复用同一 request」断言不变（`calls[0] is calls[1]`），补阶段 2 `temperature == 0`；`test_ac_541_derive_body_sends_temperature_zero_and_non_derive_omits`：协议层请求体 1 → 2 条，**两条都显式 `temperature: 0`**，第 2 条 `messages[0].content` 含 `MERGE_SYSTEM_PROMPT`——补齐 AC-541「阶段 2 请求体 `temperature=0`」断言）。全部为**改断言不删用例**（既有函数名保留）。
  - **命令与结果**：改前全量 `pytest tests/baselines` → 7 failed / 351 passed（恰好上面 4 文件的 7 处调用数断言，无其它破坏）；定向 `pytest tests/baselines/test_derive_context.py tests/baselines/test_derive_context_budget.py tests/baselines/test_derive_reproducibility.py tests/baselines/test_derive_jump_expectations.py` → **38 passed / 0 failed**；全量 `pytest tests/baselines` → **358 passed / 0 failed**（T318 拆分后第一次全量绿）。
  - **AC-541（阶段 2 请求体段）逐条**：① 阶段 2 请求体显式带 `temperature: 0`（协议层两条请求体均 `== 0`，MockProvider 三次 `[0, 0, 0]`）；② 阶段 2 `system` 为 `MERGE_SYSTEM_PROMPT`（`[DERIVE_MERGE_SYSTEM]` 前缀，非推导调用请求体仍不含 `temperature`，T316a 口径回归绿）；③ R36 单章重试仍复用同一 request 对象。
  - **红线自检**：R45（阶段 1 N 章 = N 次不变，阶段 2 固定 +1 次；全量绿）✓；R29（4 文件共 7 处断言更新，全为改断言不删用例，函数名全部保留）✓；R30（4 文件，≤5）✓。

- **T318d 执行记录（2027-01-01 · ✅）**：
  - **文件清单（3 文件，≤5）**：改 `web/src/pages/BaselineDeriveDrawer.tsx`（新增 `MERGE_SKIP_REASON_LABEL`：`llm_output_invalid`→「模型输出非法」/ `provider_error`→「模型服务异常」/ `function_count_exceeded`→「归并后功能数超限」/ `input_truncated`→「归并输入已截断」+ `mergeSkipReasonLabel` 未知原因中文兜底「原因未知」（R19 不露原码）；stats 区「已处理章节」Tag 后新增 `baseline-derive-merge-skipped` Tag（`stats.merge_skipped` 为真时渲染，文案「全局归并已跳过 · <中文原因>」，color orange）；既有 testid 零改名；前端不展示 `partial_failure`）；改 `web/src/api/index.ts`（`BaselineDeriveStats` 增 `merge_skipped?: boolean` / `merge_skip_reason?: string | null`）；**新建** `tests/e2e/test_derive_merge_skipped_ui.py`（2 用例：真实 MockProvider 阶段 2 降级 + 路由造数阶段 2 归并成功）。
  - **命令与结果**：`npm run build` ✓；`npm run lint` → **33 warnings / 0 errors**（与改动前一致，零新增）；`python scripts/run_e2e.py -- -k "test_derive_merge_skipped_ui"` → **2 passed / 0 failed**；`python scripts/check_frontend_contract.py` → exit 0（`DeriveStats` 不在 PAIRS 锚点清单内，字段加法零破坏）。**变异 M-A**（`mergeSkipReasonLabel` 直接回显 `merge_skip_reason` 原码）→ **1 failed**（Tag 显示 `llm_output_invalid`，「模型输出非法」断言红）→ 还原后 2 passed。
  - **AC-533（前端段）逐条证据**：① **阶段 2 降级 → 中文 Tag**：真实后端（MockProvider）POST 响应 `stats.merge_skipped is True` / `merge_skip_reason == "llm_output_invalid"` / `partial_failure is False`，抽屉 `baseline-derive-merge-skipped` 可见且文案含「全局归并已跳过」「模型输出非法」；② **与「已处理章节」同行、1024 视口不折行**：1024×768 下两 Tag 纵坐标差 ≤6px、Tag 高度 ≤32px（单行）、右边界 ≤1024；③ **阶段 1 候选 / 统计仍在**：树含候选（`derive-name-*` 值「示例」/「示例功能点」），抽屉含「模块 N / 功能 N / 功能点 N / 已处理章节 N/M」；④ **R19 不露原码**：Tag 文案无 `[a-zA-Z_]{2,}`，抽屉文本无 `merge_skipped` / `llm_output_invalid` / `partial_failure` 等原码与机器码；⑤ **F3 口径**：`partial_failure` 前端不展示（抽屉无「部分失败」文案；路由造数 `partial_failure=true` 场景同样不展示）；⑥ **归并成功 → 归并后计数**：路由造数 `merge_skipped=false` + 1 模块 2 功能 2 功能点 → 抽屉无跳过 Tag，显示「模块 1 / 功能 2 / 功能点 2」与归并后候选（账号模块 → 登录 / 退出登录 → 两个功能点）。
  - **截图核对（`.screenshots/T318/` 2 张）**：`test_ac_533_merge_skipped_ui[chromium]-ac-533-merge-skipped.png`（目检：1024 视口；stats 行「模块 1 / 功能 1 / 功能点 1 / 已处理章节 2/3 / 全局归并已跳过 · 模型输出非法 / 跳过 1 章：空章节」同一行不折行；候选树 模块「示例」→ 功能「示例」→ 功能点「示例功能点」仍在）；`test_ac_533_merged_count_ui[chromium]-ac-533-merged-count.png`（目检：stats 行「模块 1 / 功能 2 / 功能点 2 / 已处理章节 2/2」、无跳过 Tag；候选树「账号模块」→ 登录 / 退出登录 → 错误次数限制 / 会话清理）。
  - **红线自检**：R19（全中文，Tag 与抽屉无原码 / 机器码，未知原因中文兜底「原因未知」）✓；R29（既有 testid 零改名，只新增 `baseline-derive-merge-skipped`；未改任何既有 e2e 断言）✓；R30（**3 文件**，≤5）✓。

---

### T319 · 代码兜底：空模块剪枝（内容先下沉）+ 同名/明确映射窄兜底

> **对应 AC**：AC-535 · **红线**：R44 / R20 / R30 · **归属**：19-E1 / 19-E2 / B2 / S1

| 项 | 内容 |
|---|---|
| **前置** | T318 |
| **产出（2 文件）** | 改：`app/baselines/derive.py`；新建：`tests/baselines/test_derive_empty_module_prune.py` |
| **做什么** | ① `derive.py` 新增空模块剪枝（阶段 2 之后、既有后处理之前）：完全空模块（无功能且模块级 `function_desc`/`api_info`/`constraints`/`expected_results`/`description` 全空）→ 不落库；有模块级内容的空模块 → 先尝试下沉到同域 / 同名目标功能（按字段换行追加去重），成功则剪枝；找不到承接目标 → 保留模块并标「空模块待处理」（`description` 或候选 rationale 前缀），**不静默丢内容**；② 同名 / 明确映射窄兜底：仅复用既有 `merge_same_domain_functions` 判据做同名功能合并，**不扩 `is_interface_function` 判中文接口功能**、不引入相似度枚举（B2）；③ 单测：完全空模块不落库；有内容空模块内容不丢（下沉 / 保留待处理两种）；同名合并窄兜底正例 / 负例；代码兜底在阶段 2 之后；不扩 `is_interface_function` 的负例（中文名接口功能**不**被代码归并） |
| **不改什么** | 不改 `is_interface_function` 判据；不改 DOMAIN_ALIAS 映射；不改既有 `merge_same_domain_functions` 的显式路径归并逻辑；不新增枚举 / 白名单（R44） |
| **验证命令** | `pytest tests/baselines/test_derive_empty_module_prune.py`；`pytest tests/baselines`（回归） |
| **实跑核对点** | AC-535 两种情形断言绿；变异 M7（跳过下沉直接删空模块）→ 内容不丢用例红后还原；中文接口功能归并负例保持不归并（登记 P2-3） |
| **红线自检** | R44（代码只兜底、不扩主逻辑）· R20（不静默丢内容 / 不物理删）· R30（2 文件） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（2 文件，≤5）**：改 `app/baselines/derive.py`（新增常量 `EMPTY_MODULE_PENDING_PREFIX = "【空模块待处理】"`、`_EMPTY_MODULE_CONTENT_FIELDS`（`description` / `ui_elements` / `function_desc` / `api_info` / `constraints` / `expected_results`，`ui_elements` 一并纳入防静默丢内容；均进 `__all__`）；新增 `_module_has_content`、`_find_module_sink_target`（判据 ① 同名：`normalize_name(module.name) == normalize_name(fn.name)`；判据 ② 明确映射：模块名按 `_path_key` 查既有 `DOMAIN_ALIAS`，命中业务名与 `normalize_name(fn.name)` 包含匹配——复用 `merge_same_domain_functions` 判据，不新造相似度枚举）、`_sink_module_content`（模块级字段逐字段写入目标功能同名字段，走既有 `_append_unique_lines` 换行追加逐行去重）、`prune_empty_modules`（有功能模块逐字不变；无功能且模块级字段全空 → 剪掉不落库；无功能有内容 → 先找同域/同名目标功能下沉，成功即剪掉；找不到 → 保留并加 `rationale` 前缀「【空模块待处理】」（幂等，超长按 `MAX_RATIONALE_LEN` 截断，前缀优先）；接入 `run_derive`：阶段 2 定稿之后、`merge_same_domain_functions` 之前；**未改** `is_interface_function` / `DOMAIN_ALIAS` / `merge_same_domain_functions` 既有判据与显式路径归并逻辑，未改模板 V6）；**新建** `tests/baselines/test_derive_empty_module_prune.py`（9 用例）。
  - **命令与结果**：定向 `pytest tests/baselines/test_derive_empty_module_prune.py` → **9 passed / 0 failed**；回归 `pytest tests/baselines` → **367 passed / 0 failed**（T318c 的 358 + 新增 9，零破坏）。**变异**：**M-a**（跳过内容下沉直接删空模块）→ **3 failed**（同名下沉 / 明确映射下沉 / 阶段 2 后下沉三条用例红：目标字段未长出新内容）→ 还原；**M-b**（去掉 `run_derive` 里的 `prune_empty_modules` 调用）→ **2 failed**（服务层「完全空模块不落库」`module_count 2 != 1` + 阶段 2 之后剪枝用例 `['登录','认证'] != ['认证']`）→ 还原后 9 passed / 367 passed。
  - **AC-535 逐条证据**：① **完全空模块不落库**：`test_ac_535_fully_empty_module_is_pruned`（无字段 / 仅空白两类均剪掉，有功能模块逐字不变）+ `test_ac_535_fully_empty_module_is_not_persisted`（真 HTTP 落库后 `baseline_derive_candidates` 无「空壳」行、`stats.module_count == 1`）；② **有内容空模块内容不丢（下沉）**：`test_ac_535_empty_module_content_sinks_to_same_name_function_and_prunes`（同名判据 ①：6 个模块级字段逐字段下沉 + 逐行去重 `已有说明\n共享行\n模块级说明`，空模块剪掉）、`test_ac_535_empty_module_content_sinks_via_domain_alias_mapping`（明确映射判据 ②：`/file/upload` → 「上传」→ 功能「文件上传」、`/login` → 「登录」→ 功能「账号密码登录」，空模块剪掉）；③ **找不到承接目标 → 保留 + 标待处理**：`test_ac_535_empty_module_without_target_is_kept_and_marked_pending`（模块保留、`description`/`function_desc`/`api_info` 原样、`rationale == "【空模块待处理】"`；近似名「登录」vs「登录日志」不误下沉；重复剪枝幂等不重复加前缀）；④ **同名/明确映射窄兜底正负例**：`test_ac_535_same_name_and_explicit_mapping_merge_positive_and_negative`（`/login` 并入「登录」正例；`/login/log` 不并入「登录日志」负例，走既有 `merge_same_domain_functions` 零改动）；⑤ **不扩中文接口功能归并（B2）**：`test_ac_535_chinese_named_interface_function_is_not_merged_by_code`（`is_interface_function("上传文件" + api_info + 功能点) is False`；直接归并与 `run_derive` 全链路均保留「上传」与「上传文件」两条、`api_info` 不并入）；⑥ **代码兜底在阶段 2 之后**：`test_ac_535_prune_runs_after_stage2_global_merge`（1 章 + 1 次阶段 2 共 2 调用；阶段 2 改名后的功能「登录」承接空模块「登录」下沉的 `function_desc`，模块「登录」被剪掉，结果仅 1 模块「认证」）；⑦ **R44 / R20 定位**：`test_ac_535_positioning_is_code_fallback_only_and_no_physical_delete`（`prune_empty_modules` 源码无 provider / session / `.delete`，`DOMAIN_ALIAS` 仍 8 条，定位注释「不扩 `is_interface_function`」「不引入相似度枚举」保留）。
  - **红线自检**：R44（代码只兜底：零模型调用、只复用既有同名/明确映射判据，不扩中文接口功能归并、不加枚举/相似度；中文接口功能负例登记 P2-3）✓；R20（零物理删除：完全空模块「不落库」= 候选树剪掉不产生候选行，有内容模块保留标待处理 / 下沉后内容仍在，`prune_empty_modules` 无任何 DB 删除调用）✓；R30（**2 文件**，≤5）✓。

---

### T320 · 既有项：17-1 / 17-7 `graph_path` 落点解耦

> **对应 AC**：既有遗留（spec §7.4，不占 AC-520 ~ AC-543） · **红线**：R30 · **归属**：既有 17-1 / 17-7（D11）

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（4 文件）** | 改：`app/incremental/match_scope.py` · `app/incremental/matcher.py` · `app/incremental/service.py`；新建：`tests/incremental/test_graph_path_decouple.py` |
| **做什么** | ① **根因链**（PROGRESS 15.6 技术债第 3 条）：`expand_scope` 的扩散路径**排除根章自己** + 结果行 `root_chapter_id` **恒为分析根** → `path_for(root)` 恒 `None` → 全表 **653 行 `graph_path` 皆 `NULL`** → ④段逐跳置信度在真实链路上无数据；② 结果行落点从「恒为分析根」解耦为**实际命中章**（扩散命中章的 `root_chapter_id` = 命中章；实体归属章与传导链落点分开；写入点 `app/incremental/service.py:2876`、赋值点 `app/incremental/matcher.py:470`、取链 `app/incremental/match_scope.py:106-116`）；③ `graph_path` 记录命中章的传导链路（含根到命中章的有序章 id），与 `hop_confidence[i].chapter_id` 对齐；④ 既有 `expand_scope` 的扩散路径规则不变（不重新发明图遍历）；⑤ 单测：扩散命中章的结果行 `root_chapter_id` == 命中章、`graph_path` 非空且逐跳对齐 `hop_confidence`；直接命中根章的行仍正确；无扩散场景 / 断链降级不破坏既有断言 |
| **不改什么** | 不改 14 期扩散图遍历规则；不改聚合 / 视图既有展示口径（如前端章节链显示不改）；不改既有结果表列（无需迁移）；`root_chapter_id` 语义变更**会影响章节过滤查询**（`app/incremental/service.py:4102` 用 `root_chapter_id == chapter_id`）→ 章节维度查询 / 章节详情 e2e **须回归** |
| **验证命令** | `pytest tests/incremental/test_graph_path_decouple.py`；`pytest tests/incremental`（回归） |
| **实跑核对点** | 新用例绿；既有 match 相关测试全绿（若旧断言依赖「root 恒为分析根」按新口径改断言不删用例并登记 §6.2）；真实数据抽样确认 `graph_path` 不再恒 NULL；**影响面回归**：`app/incremental/service.py:4102` 的章节过滤（`root_chapter_id == chapter_id`）随新口径变化 → 章节维度查询 / 章节详情 e2e 必须回归 |
| **红线自检** | R30（4 文件；若实际超 5 按 §6.1 拆分登记） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（5 文件，≤5）**：改 `app/incremental/match_scope.py`（`ScopeExpansion` 新增 `hit_chapters_for_root(root_chapter_id)`：下游链首 == 根 / 上游链尾 == 根，顺序先下游再上游、各自按（跳数、章节 id）升序；**`expand_scope` 的扩散遍历与路径规则一字未改**，根仍不在 `downstream_paths` / `upstream_paths`）；改 `app/incremental/matcher.py`（`MatchOutcome` 新增 `entity_chapter_id: int | None = None`（实体归属章，与结果行落点 `root_chapter_id` 解耦；`to_dict` 同步带出）；`evaluate_entity` 赋值点同时写 `entity_chapter_id=entity.chapter_id` 与默认落点 `root_chapter_id=entity.chapter_id`）；改 `app/incremental/service.py`（`execute_match_run` 写行前取本版本真实章节集合 `valid_chapter_ids`；每个 outcome 先算 `entity_chapter_id = outcome.entity_chapter_id or outcome.root_chapter_id`，落点列表 = 直接命中根章行（归属章）+（`category != 'new'` 时）`scope.hit_chapters_for_root(entity_chapter_id)` 的每个命中章（过滤与归属章相同、过滤本版本查不到的断链命中章）；证据 `diff_excerpt` / `context_text` / `hit_line_index` / 语义补全仍按归属章算，命中章行共用；每个落点行的 `root_chapter_id=落点`、`graph_path=scope.path_for(落点)`、`hop_confidence=scope.hops_for(落点)`）；改 `tests/incremental/test_match_evidence.py`（**2 处旧 fake-scope 断言按新口径改断言不删用例**、函数名保留：`test_ac_442_hop_confidence_aligns_with_graph_path` 改为真实「命中章」key + 链 `(根, 命中章)` 并断言命中章行 `root_chapter_id == 命中章` + 直接命中根章行 `graph_path/hop_confidence is None`；`test_ac_443_detail_threshold_follows_direction` 上游 fake 改为命中章 key `(引用方, 根)`）；**新建** `tests/incremental/test_graph_path_decouple.py`（9 用例）。**未改**：`app/incremental/aggregate.py`、`app/incremental/service.py` 读侧 4 处读取逻辑、14 期图遍历、结果表列 / 迁移。
  - **命令与结果**：定向 `pytest tests/incremental/test_graph_path_decouple.py tests/incremental/test_match_evidence.py tests/incremental/test_match_scope.py` → **57 passed / 0 failed**；全量 `pytest tests/incremental` → **1492 passed / 1 failed**（唯一失败为**存量**：`test_ac_84_tests_never_use_real_socket` 扫到 T312 新增的 `tests/e2e/test_baseline_refresh_after_writeback_ui.py:335` 变量名 `requests` 命中 `requests\.` 正则——该文件本轮未改、与 T320 无关；修复需动第 6 个文件超 R30，本轮未改，建议单列小修或并入 T324）；影响面 e2e 回归 `run_e2e.py -- -k "test_match_analysis_ui or test_match_hop_confidence_ui"` → **15 passed / 0 failed**。**变异**：**M-a**（`graph_path` / `hop_confidence` 恒 `NULL`）→ **4 failed**（下游 / 上游 / 多跳 / 章节维度四条用例红：`None != [root, hit]`）→ 还原；**M-b**（`root_chapter_id` 仍为归属章/分析根、不展开命中章落点）→ **4 failed**（多跳 `[root] != [root, hop1, hop2]`、章节维度 `total 0 != 1` 等）→ 还原后定向 57 passed。
  - **17-1 / 17-7 逐条证据**：① **match_scope 规则不变 + 取命中章**：`test_t320_hit_chapters_for_root_uses_existing_paths_rules`（`path_for(根) is None` / `hops_for(根) is None` 原样；`hit_chapters_for_root(根) == (命中章,)`；`path_for(命中章) == (根, 命中章)` 与 `hops_for` 逐位对齐；无关根返回空）；② **下游命中章落点**：`test_t320_downstream_hit_chapter_lands_row_with_chain`（行数 2：根行 `graph_path/hop_confidence is None` + 命中章行 `root_chapter_id == 命中章`、`graph_path == [根, 命中章]`、`hop_confidence` 长度/章节 id 逐位相等、`[1.0, 0.9]`、direction `downstream`；命中章行 `diff_excerpt`/`context_text` 与根行相同 = 仍取归属章）；③ **上游命中章落点**：`test_t320_upstream_hit_chapter_lands_row_with_chain`（`root_chapter_id == 引用方章`、`graph_path == [引用方, 根]`、`hop_confidence[0] == 0.8` / `[-1] == 1.0`、direction `upstream`）；④ **多跳 / 多命中 + 直接命中根章**：`test_t320_multi_hop_hits_ordered_and_direct_root_row_kept`（顺序 `[根, 1 跳章, 2 跳章]`；`graph_path` 分别 `None` / `[根, 1 跳]` / `[根, 1 跳, 2 跳]`；末位连乘 `0.72`；逐位对齐）；⑤ **无扩散 / 降级**：`test_t320_no_diffusion_keeps_direct_root_rows`（只 1 行、`graph_path/hop is None`）、`test_t320_missing_snapshot_degrades_to_root_rows`（`match_graph_snapshot_missing is True`、仅根行）、`test_t320_broken_hit_chapter_is_skipped`（fake 命中章 999999 不存在 → 跳过该落点、仅根行、不撞 `fk_imatchresults_chapter`）；⑥ **新增类不扩散**：`test_t320_new_category_stays_on_entity_chapter_without_fanout`（仅归属章 1 行、草稿 `source_chapter_id == 根章`，避免同一新增实体多份草稿）；⑦ **章节维度读侧意图确认（用户提醒的 4 处）**：`test_t320_chapter_dimension_queries_follow_hit_chapter`——`list_match_results(chapter_id=命中章)` 返回命中章落点行（`root_chapter_title` = 命中章标题、带 `graph_path`）、`chapter_id=根章` 返回直接命中根章行（`graph_path None`）、`scope-tree` 章节树根章与命中章类别聚合均含 `changed` 且命中章徽标 `downstream 1 跳`；读侧语义由「归属章」变为「行落点（命中章）」，章节维度查询结果相应变化但「该章有哪些结果行 / 标题 / 徽标」意图不破；`materialize_new_drafts` 因新增类不扩散，草稿溯源仍为实体归属章；`aggregate.py` 既有展示口径未改（`source_chapter_id` 随行落点读命中章）。
  - **红线自检**：R29（无前端改动、既有 testid 零改名；既有 2 个 fake-scope 用例改断言不删用例、函数名保留）✓；R30（**5 文件** ≤5：3 代码 + 1 既有测试适配 + 1 新建测试）✓。

---

### T321a · 17-10 其余 5 组（a）：裸 ID 兜底（章节 / 目标 / 直开项目）改「—」

> **对应 AC**：既有 17-10（spec §7.4） · **红线**：R19 / R29 / R30 · **归属**：既有 17-10（D11）

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（5 文件）** | 改：`web/src/pages/MatchTraceDrawer.tsx`（④段跳点 `title="章节 #id"` 兜底改「—」）· `web/src/pages/matchMeta.ts`（目标 / 章节名查不到回退「—」，去 `功能 #123` / `章节 #123`）· `web/src/pages/MatchNewDraftPanel.tsx`（章节回退「—」）· `web/src/pages/ProjectDetailPage.tsx`（直开顶栏「项目 #id」改「—」/ 可读名）· `tests/e2e/test_match_analysis_ui.py`（L501-522 断链断言改「—」，改断言不删用例） |
| **做什么** | 把 17-10 存量组 ②③④ 的裸 `#id` 兜底统一改为「**—**」（查不到名称时不拼 `#id`）；保留可读名称正常展示路径；同步改已锁 `章节 #999999` 格式的 e2e 断言（不删用例） |
| **不改什么** | 不改 API 字段（`target_id` 等仍返回）；不删数据；不改其他界面正常名称展示；不引入新依赖 |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_match_analysis_ui or readability"` |
| **实跑核对点** | e2e 全绿；界面正则扫无 `#\d+` 裸 id（分析批次「分析 #<id>」为 18 期既定可读写法，按 spec §3.3 允许）；既有 testid 零改名 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 增量分析 Tab → 点详情 → 抽屉④段看断链跳点`；`直接打开项目详情 URL（无 route state）看顶栏`。<br>**截图落哪**：`.screenshots/T321a/`（`readability-trace-fallback.png` / `readability-project-header.png`）。<br>**断言哪几处**：断链处显示「—」非 `章节 #xxx`；顶栏无 `项目 #id`；正常命名行不变；1024 视口不折行。 |
| **红线自检** | R19（无裸 id）· R29（改断言不删用例）· R30（5 文件） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（5 文件，≤5）**：改 `web/src/pages/matchMeta.ts`（`matchedTargetLabel`：目标名缺失 / 空白 → 回退「—」（去 `功能 #id`），有名字仍 `类型 · 名称`；`buildChapterChain`：断链 `title` → 「—」（去 `章节 #id`）并保留 `fallback` 标记）；改 `web/src/pages/MatchTraceDrawer.tsx`（④段跳点 `title` 由 `章节 #id` 改为 `hop.fallback ? '—' : hop.title`；③段需求章节标题查不到 → 「—」（去 `章节 #id`）；两处注释同步）；改 `web/src/pages/MatchNewDraftPanel.tsx`（草稿归属章节查不到 → 「—」，去 `章节 #id`）；改 `web/src/pages/ProjectDetailPage.tsx`（`projectName = routeState?.name?.trim() || undefined`；顶栏 `项目 #id` → 「—」，有项目名仍显示项目名；新增 testid `project-detail-title`）；改 `tests/e2e/test_match_analysis_ui.py`（既有断链断言 `章节 #999999` → 「—」+ 无 `#\d+`，改断言不删用例；**新增 3 条 T321a 用例**：断链兜底 + 正常命名链不变 + 1024 视口不折行 / 目标名缺失回退「—」/ 直开顶栏「—」且正常带名显示项目名）。**未改**：API 字段（`target_id` 等仍返回）、数据、其他界面正常名称展示、其他 T321 组的裸 id 文件。
  - **命令与结果**：`npm run build` ✓；`npm run lint` → **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "test_match_analysis_ui or readability"` → **16 passed / 0 failed**（既有改断言用例 + 3 条新增 T321a 用例 + readability 回归全绿）。
  - **17-10 该组（②③④）逐条证据**：② **断链跳点**：`test_t321a_broken_chain_fallback_dash_ui`——正常命名链仍显示「2 登录模块」（title 同章节名，不拼 `章节 #id`）；断链跳点显示「—」、`title == "—"`、④段全文无 `#\d+`；1024 视口下跳点高度 ≤40、右边界 ≤1024；既有 `test_ac_397_drawer_four_sections_ui` 改断言不删用例后绿；③ **目标 / 章节名缺失**：`test_t321a_missing_target_name_fallback_dash_ui`（`matched_target_id=999999` 目标名查不到 → 匹配列文本纯「—」，无 `功能 #`/裸 id）；`buildChapterChain` / `MatchNewDraftPanel` 回退「—」由代码与断链用例覆盖；④ **直开顶栏**：`test_t321a_direct_open_project_header_dash_ui`（直开 URL 无 route state → 顶栏「—」，无 `项目 #id`/裸 id；从列表点【详情】（有项目名）→ 顶栏仍显示真实项目名）。
  - **截图核对（`.screenshots/T321a/` 2 张）**：`test_t321a_broken_chain_fallback_dash_ui[chromium]-readability-trace-fallback.png`（目检：1024 视口；抽屉滚到④段「传导链路」——`起点 2.2 登录失败次数限制 → 第 1 跳 —`，断链跳点显示「—」、无 `章节 #999999`、不折行）；`test_t321a_direct_open_project_header_dash_ui[chromium]-readability-project-header.png`（目检：1024 视口直开项目详情，顶栏「← 返回我的项目 —」，无 `项目 #id`；概览 Tab 正常）。
  - **红线自检**：R19（裸 `#id` 兜底全改「—」，正常名称路径不变）✓；R29（既有断链断言改断言不删用例（`test_ac_397_drawer_four_sections_ui` 保留）；既有 testid 零改名，仅新增 `project-detail-title`）✓；R30（**5 文件**，≤5）✓。

---

### T321b · 17-10 其余 5 组（b）：枚举未识别兜底中文化（匹配侧）

> **对应 AC**：既有 17-10（spec §7.4） · **红线**：R19 / R29 / R30 · **归属**：既有 17-10（D11）

| 项 | 内容 |
|---|---|
| **前置** | T321a |
| **产出（4 文件）** | 改：`web/src/pages/MatchEntityTable.tsx` · `web/src/pages/MatchTraceDrawer.tsx` · `web/src/pages/MatchAnalysisPanel.tsx` · `tests/e2e/test_readability_audit_ui.py` |
| **做什么** | ① 匹配侧枚举映射 `?? 原值` 的未识别兜底改为中文（如 `matchMeta` 标签兜底「其他」/ 不露英文下划线码；具体按各文件现有映射表补 `?? '其他'` 类中文兜底）；② `test_readability_audit_ui.py` 增补未知值兜底断言（或保留既有正则扫不回归）；③ 现有可识别枚举中文不变 |
| **不改什么** | 不改后端枚举码（原码仍留库）；不改 `matchMeta` 既有已识别映射文案；不改 testid |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "readability_audit_ui"` |
| **实跑核对点** | e2e 绿；界面不出现大写枚举 / 下划线机器码（正则扫）；未知值显示中文兜底 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 增量分析 Tab 主表 / 详情抽屉 / 抽屉区`（与 `test_readability_audit_ui.py` 同路径）。<br>**截图落哪**：`.screenshots/T321b/`（`readability-match-side.png`）。<br>**断言哪几处**：页面无 `[A-Z][A-Z0-9]*_[A-Z0-9_]+` 原码；未知兜底为中文；既有中文枚举不变。 |
| **红线自检** | R19 · R29 · R30（4 文件） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（4 文件，≤5）**：改 `web/src/pages/MatchEntityTable.tsx`（3 处 `?? 原值` 兜底改中文：实体类型 → 「其他」、类别 → 「未知类别」、影响等级 → 「未知等级」）；改 `web/src/pages/MatchTraceDrawer.tsx`（①段判定摘要 3 处：`MATCH_ENTITY_TYPE_LABEL[...] ?? data.entity_type` → 「其他」、`MATCH_CATEGORY_META[...]?.label ?? data.category` → 「未知类别」、`MATCH_IMPACT_META[...]?.label ?? data.impact_level` → 「未知等级」；候选清单既有「其他 · 未知实体」与证据降级既有中文兜底未动）；改 `web/src/pages/MatchAnalysisPanel.tsx`（2 处 `MATCH_BATCH_STATUS_LABEL[...] ?? batch.status` → 「未知状态」：批次下拉选项 + 顶部当前批次状态 Tag）；改 `tests/e2e/test_readability_audit_ui.py`（既有 2 条机器码 / 裸 ID 正则扫描保留作回归（改断言不删用例）；**新增** `test_t321b_unknown_enum_chinese_fallback_ui`（`@pytest.mark.task("T321b")`）：先用 API 预取真实 `match-batches` / `match-results` / `match-results/{id}` 响应并改写为未知枚举（`mystery_*`）再 `page.route` 返回（DB CHECK 约束无法落未知值；不用 `route.fetch()`——本环境会报 Route is already handled），断言主表与抽屉实体类型「其他」/ 类别「未知类别」/ 影响等级「未知等级」、批次 Tag 与下拉「未知状态」，未知英文原值不上屏）。**未改**：`matchMeta.ts` 已识别映射文案、后端枚举码、既有 testid。
  - **命令与结果**：`npm run build` ✓；`npm run lint` → **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "readability_audit_ui"` → **3 passed / 0 failed**（既有 2 条回归 + 新增 1 条 T321b）。
  - **17-10 该组（枚举未识别兜底中文化 · 匹配侧）逐条证据**：① 未知枚举中文兜底：`test_t321b_unknown_enum_chinese_fallback_ui` 主表两行实体类型 Tag「其他」、类别「未知类别」、影响等级「未知等级」；抽屉①段同样三项中文兜底；批次状态 Tag 与批次下拉选项「未知状态」；② 不露原值 / 原码：主面板与抽屉文本不含 `mystery_entity_kind` / `mystery_category_kind` / `mystery_level_kind` / `mystery_batch_status`，既有 `_assert_clean_text` 正则扫无大写枚举 / 下划线机器码 / 裸 ID；③ 既有可识别枚举中文不变：既有 `test_ac_500_match_surfaces_no_machine_code_ui` / `test_ac_500_baseline_detail_no_machine_code_ui` 原样绿；既有 testid 零改名。
  - **截图核对（`.screenshots/T321b/` 1 张）**：`test_t321b_unknown_enum_chinese_fallback_ui[chromium]-readability-match-side.png`（目检：顶部批次 Tag「未知状态」、批次下拉「B1 · 未知状态 · 2 个」；主表两行实体类型 Tag「其他」、类别「未知类别」、影响等级「未知等级」；无英文原值 / 机器码）。
  - **红线自检**：R19（未知枚举全中文兜底，不露英文原值 / 机器码 / 裸 id）✓；R29（既有 testid 零改名；既有 2 条用例保留作回归）✓；R30（**4 文件**，≤5）✓。

---

### T321c · 17-10 其余 5 组（c）：用例 / 测试点抽屉与名称兜底去 `#id`

> **对应 AC**：既有 17-10（spec §7.4） · **红线**：R19 / R30 · **归属**：既有 17-10（D11）

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（4 文件）** | 改：`web/src/pages/TestCaseDrawer.tsx` · `web/src/pages/TestPointDrawer.tsx` · `web/src/pages/testCaseMeta.tsx` · `web/src/pages/testPointMeta.tsx` |
| **做什么** | 抽屉标题 / 来源标签 / 下拉项中的 `测试点 #id` / `用例 #id` / `名称（#id）` 等裸 id 兜底统一改为「—」或可读名称；查不到名称时显示「—」（R19） |
| **不改什么** | 不改后端；不改既有 testid；不改正常可读名称 |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/run_e2e.py -- -k "test_points or test_cases"`（既有回归，若相关） |
| **实跑核对点** | 构建 / lint 零新增；grep 四文件无 `#${` / `#${\|` 裸 id 兜底；既有 e2e 回归通过（若断言旧兜底按新口径改并登记） |
| **红线自检** | R19 · R30（4 文件） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（5 文件，≤5）**：改 `web/src/pages/TestCaseDrawer.tsx`（抽屉标题 `测试用例 #id` → `测试用例 · <用例标题>`，标题空回退「—」；「生成记录」裸 `#analysis_id` → 既定可读写法 `分析 #<id>`（用字符串拼接避免出现 `#${` 裸 id 模式））；改 `web/src/pages/TestPointDrawer.tsx`（抽屉标题 `测试点 #id` → `测试点 · <名称>`，名称空回退「—」；「来源标签」「来源增量结论」只有裸 `#id`、无可读名称字段 → 统一「—」）；改 `web/src/pages/testCaseMeta.tsx`（`testPointText(_pointId, pointName)` 去 `#id · ` 前缀，只输出可读测试点名，空白回退「—」；保留签名不改 4 文件外调用方）；改 `web/src/pages/testPointMeta.tsx`（`targetText(targetType, _targetId, targetName)` 去 `#targetId`，改为 `类型 · 名称`，名称空回退「—」）；改 `tests/e2e/test_test_cases_ui.py`（旧断言 `to_contain_text(f"#{point_id}")` **改断言不删用例**：断言含名称 + 不含 `#{point_id}` + 无 `#`；第 5 文件，仍 ≤5 R30）。**未改**：后端 / 既有 testid / 正常可读名称路径 / `ProjectTestCasesTab.tsx`（见 §6.2 D-33）。
  - **命令与结果**：`npm run build` ✓；`npm run lint` → **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "test_points or test_cases"` → **7 passed / 0 failed**（含 `test_test_points_ui` / `test_test_cases_ui` / `test_tabs_ui` 命中项）。**grep 核对**：四文件 `#\$\{` / `#\$\{.*\}\s*·` 模式 **0 命中**（无裸 id 兜底拼接）。
  - **17-10 组 ⑤（用例 / 测试点抽屉与名称）逐条证据**：① 用例抽屉：`test_ac_178_tab_generate_list_detail_review_ui` 绿（标题改为 `测试用例 · 用例名`；来源测试点仅显示「扫码登录连续失败 5 次锁定」无 `#id`；生成记录显示「分析 #86」）；② 测试点抽屉：`test_test_points_ui` 绿（标题 `测试点 · 名称`；目标 `功能 · 扫码登录` 无 `#id`；来源标签/来源增量结论显示「—」）；③ 名称缺失回退「—」：`testPointText` / `targetText` 空白名返回「—」；④ 既有 testid 零改名（`test-case-source-point` / `test-case-drawer` / `test-point-drawer` 等原样）；⑤ **ProjectTestCasesTab 依赖确认（用户提醒）**：`test_test_cases_ui.py:212` 的 `has_text=f"#{point_id}"` 依赖的是 `ProjectTestCasesTab.tsx` 自己内联的下拉 `label: \`#${point.id} · ${point.name}\``（**不是** `testPointText`），本轮未改该文件 → 仍绿；该文件属 T321e 产出范围，其下拉裸 id 与主表来源 `#analysis_id` 留待 T321e 顺带收口（D-33 登记）。
  - **截图核对**：本卡无专属 `.screenshots/T321c/` 目录；查看既有 e2e 生成截图 `.screenshots/T109/test_ac_178_tab_generate_list_detail_review_ui[chromium]-detail.png` —— 目检抽屉「所属测试点」仅「扫码登录连续失败 5 次锁定」、无 `#id`；「生成记录」为「分析 #86」（既定可读写法）；无裸 id 兜底。
  - **红线自检**：R19（裸 `#id` 兜底全改「—」/可读名称/既定 `分析 #` 写法；正常名称展示不变）✓；R29（既有 testid 零改名；旧 e2e 断言改断言不删用例，函数名保留）✓；R30（**5 文件**，≤5）✓。

---

### T321d · 17-10 其余 5 组（d）：其余抽屉 / 弹窗 / 下拉裸 id 兜底

> **对应 AC**：既有 17-10（spec §7.4） · **红线**：R19 / R30 · **归属**：既有 17-10（D11）

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（5 文件）** | 改：`web/src/pages/AutomationReportDrawer.tsx` · `web/src/pages/ProcessBaselineDrawer.tsx` · `web/src/pages/baselineDeriveNodes.tsx` · `web/src/pages/AutomationLinkModal.tsx` · `web/src/pages/ChapterLinkDetailModal.tsx` |
| **做什么** | 上述文件的抽屉标题 / 来源标签 / 下拉项裸 `#id` 兜底统一改「—」/可读名称（优先可读名，查不到「—」；不拼 `#id`）；`baselineDeriveNodes.tsx` 中枚举未识别兜底中文化一并处理 |
| **不改什么** | 不改后端；不改既有 testid；不改正常名称渲染 |
| **验证命令** | `npm run build`；`npm run lint`；既有自动化 / 流程基线 / 推导相关 e2e 回归 |
| **实跑核对点** | 构建 / lint 零新增；grep 五文件无裸 `#id` 拼接；既有 e2e 回归通过 |
| **红线自检** | R19 · R30（5 文件） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（5 文件，≤5）**：改 `web/src/pages/AutomationReportDrawer.tsx`（文件列 `file_path` 缺失回退 `资产 #asset_id` → 「—」；抽屉标题 `执行报告 #runId` → 固定「执行报告」（无可用可读名））；改 `web/src/pages/ProcessBaselineDrawer.tsx`（标题 `流程基线场景 #id` → `流程基线场景 · <场景名>`，名称空回退「—」）；改 `web/src/pages/baselineDeriveNodes.tsx`（复用模块下拉 label `名称（#id）` → 仅可读名称、空回退「—」；`simpleTitle` 的 `TYPE_META[candidate.entity_type]` 改安全兜底 `?? { label: '其他', color: 'default' }`——未知类型不再崩、已知三种映射不变）；改 `web/src/pages/AutomationLinkModal.tsx`（用例下拉 label `#id · 标题` → 仅用例标题、空回退「—」）；改 `web/src/pages/ChapterLinkDetailModal.tsx`（源章节 / 目标章节标题缺失的 `章节 #id` → 「—」；`actionLabel` / `linkTypeText` 未知值原样显示 → 中文兜底「其他动作」「其他类型」）。**未改**：后端、既有 testid、正常名称渲染。
  - **命令与结果**：`npm run build` ✓；`npm run lint` → **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "automation or process_baseline or derive or chapter_link"` → **39 passed / 0 failed**。**grep 核对**：五文件 `#${` / `#\d` / `资产 #` / `执行报告 #` / `流程基线场景 #` / `章节 #` / `（#` 模式 **0 命中**。
  - **17-10 该组（自动化 / 流程基线 / 推导节点 / 自动化关联 / 章节关联详情）逐条证据**：① 自动化报告：`test_ac_194_link_case_and_run_report_ui` 绿（标题固定「执行报告」无 `#id`；文件列 `file_path` 正常显示，缺失回退「—」；追溯链用例/测试点/目标/章节仍为可读名）；② 流程基线：`test_ac_213_*` / `test_ac_214_process_baseline_full_flow` 绿（标题 `流程基线场景 · <场景名>`，无 `#id`）；③ 推导节点：`test_derive_progress_ui` / `test_derive_merge_skipped_ui` 绿（复用模块下拉仅显示模块名；`TYPE_META` 未知类型兜底「其他」不崩，模块/功能/功能点既有中文不变）；④ 自动化关联：`test_ac_194_*` 关联用例下拉仅显示用例标题（既有 e2e `has_text="连续输错密码 5 次后账号锁定"` 仍绿）；⑤ 章节关联详情：`test_chapter_link_edit_ui` / `test_chapter_link_review_ui` / `test_chapter_link_ai_ui` 等回归绿（源/目标章节标题正常时不变、缺失回退「—」；未知审计动作 / 关系类型中文兜底）。
  - **截图核对**：本卡无专属 `.screenshots/T321d/` 目录；查看既有 e2e 生成截图 —— `.screenshots/T115/test_ac_194_link_case_and_run_report_ui[chromium]-report.png`（抽屉标题「执行报告」、无 `#id`；文件列显示真实路径、追溯链全可读名）；`.screenshots/T122/test_ac_213_create_scenario_and_edit_steps_ui[chromium]-detail-readonly.png`（流程基线标题含场景名、无 `场景 #id`）。
  - **红线自检**：R19（裸 `#id` 兜底改「—」/可读名；未知类型 / 动作 / 关系类型中文兜底；正常名称不变）✓；R29（既有 testid 零改名；既有 e2e 断言原样通过未删用例）✓；R30（**5 文件**，≤5）✓。

---

### T321e · 17-10 其余 5 组（e）：测试点 / 用例 Tab 枚举未识别兜底

> **对应 AC**：既有 17-10（spec §7.4） · **红线**：R19 / R30 · **归属**：既有 17-10（D11）

| 项 | 内容 |
|---|---|
| **前置** | 无 |
| **产出（2 文件）** | 改：`web/src/pages/ProjectTestPointsTab.tsx` · `web/src/pages/ProjectTestCasesTab.tsx` |
| **做什么** | 两个 Tab 的枚举映射 `?? 原值` 未识别兜底改中文（如「其他」/「未知状态」），不露英文 / 下划线机器码；不改已识别映射 |
| **不改什么** | 不改后端枚举码 / 数据结构；不改 testid |
| **验证命令** | `npm run build`；`npm run lint`；既有测试点 / 用例 e2e 回归 |
| **实跑核对点** | 构建 / lint 零新增；界面无英文机器码；既有回归通过 |
| **红线自检** | R19 · R30（2 文件） |

- **执行记录（2027-01-01 · ✅）**：
  - **文件清单（5 文件，≤5；扩围经开工确认，登记 D-34）**：改 `web/src/pages/ProjectTestPointsTab.tsx`（来源列 `SOURCE_LABELS[...] ?? point.source_type` → 「未知来源」；来源后缀 ` #analysis_id` → ` · 分析 #<id>`（字符串拼接，避免 `#${`）；分析记录下拉 `分析 #<id> · 文档名` 改为字符串拼接保持既定可读写法）；改 `web/src/pages/ProjectTestCasesTab.tsx`（**D-33 顺带**：`pointOptions` / `allPointOptions` label `#id · 测试点名` → 仅可读测试点名、空白回退「—」；来源列 `CASE_SOURCE_LABELS[...] ?? testCase.source_type` → 「未知来源」；来源后缀 ` #analysis_id` → ` · 分析 #<id>`）；改 `web/src/pages/testPointMeta.tsx`（仅改枚举兜底、保留 T321c 去裸 id 分支：`priorityTag` 未知优先级 → 「未知优先级」、`pointStatusTag` / `analysisStatusTag` 未知状态 → 「未知状态」、`targetText` 未知目标类型 → 「其他」）；改 `web/src/pages/testCaseMeta.tsx`（仅改枚举兜底、保留 T321c `testPointText` 去裸 id：`casePriorityTag` → 「未知优先级」、`caseStatusTag` → 「未知状态」、`caseTypeTag` → 「未知类型」、`caseAnalysisStatusTag` → 「未知状态」）；改 `tests/e2e/test_test_cases_ui.py`（L213 下拉选择器 `has_text=f"#{point_id}"` → `has_text="验证码错误提示"`，**改断言不删用例**）。**未改**：后端、既有 testid、已识别枚举中文、正常可读名称路径、T321c 去裸 id 逻辑。
  - **命令与结果**：`npm run build` ✓；`npm run lint` → **33 warnings / 0 errors**（零新增）；`python scripts/run_e2e.py -- -k "test_points or test_cases"` → **7 passed / 0 failed**。**grep 核对**：四代码文件 `#${` **0 命中**、`?? 原值` 枚举兜底（`?? priority` / `?? status` / `?? type` / `?? source_type` / `?? { label: 原值 }`）**0 命中**（仅剩 `?? detail.cases.length` 等非枚举数据兜底）。
  - **17-10 该组（测试点 / 用例 Tab）逐条证据**：① 裸 id（D-33）：`test_ac_178_manual_case_and_step_reorder_ui` 绿（所属测试点下拉仅显示「验证码错误提示」，无 `#id`）；用例/测试点主表来源为「来源中文 · 分析 #id」既定可读写法，无裸 `#id`；② 未知枚举中文兜底：来源类型未知 → 「未知来源」；优先级未知 → 「未知优先级」；状态 / 分析状态未知 → 「未知状态」；用例类型未知 → 「未知类型」；目标类型未知 → 「其他」；③ 既有可识别映射中文不变：`test_ac_157_*` / `test_ac_171_*` / `test_ac_178_*` / `test_points` 全套回归绿；④ 既有 testid 零改名（`test-point-status-*` / `test-case-status-*` 等原样）；⑤ T321c 去裸 id 分支未回退（`testPointText` 仍只输出名称 / 空白「—」；`targetText` 仍 `类型 · 名称` / 空白「—」）。
  - **截图核对**：本卡无专属 `.screenshots/T321e/` 目录；沿用既有 e2e 截图（`.screenshots/T109/...-detail.png` / `.screenshots/T103/...-generated.png`）目检主表与抽屉：所属测试点仅可读名、来源无裸 id、既有枚举中文不变；下拉选项改由更新后的 e2e 选择断言（`has_text="验证码错误提示"`）覆盖。
  - **红线自检**：R19（裸 `#id` 去净 / 来源 `分析 #` 可读写法；未知枚举全中文兜底，不露英文 / 下划线机器码）✓；R29（既有 testid 零改名；旧 e2e 下拉断言改断言不删用例）✓；R30（**5 文件**，≤5）✓。

---

### T322 · P2-2 非 Matrix 文档真实模型复跑 + 人工判定表（门槛）

> **对应 AC**：AC-536 · **红线**：无（记录类） · **归属**：P2-2 / D12

| 项 | 内容 |
|---|---|
| **前置** | T318 · T319 |
| **产出（非代码记录）** | 新建：`specs/19-baseline-writeback-and-derive-merge/p2-2-generalization.md`（真实模型记录 + 人工判定表）；截图 / 运行记录按需落 `var/` 或文档内引用 |
| **做什么** | ① 用一份**非 Matrix** 文档（订单 / 支付域）真实模型跑推导 + 增量；② 产出人工判定表：跳转归属 / 模块归属 / 字段抽取三项逐条判定（每项给「通过 / 不通过 / 记录」+ 证据）；③ 记录所用 provider / model / temperature / 解析结果；④ **不通过则明确写「19 期不得宣称换文档能用」**（不假绿） |
| **不改什么** | 不修功能（本 Task 仅评估记录）；不改代码；不调整判定表以凑通过 |
| **验证命令** | 真实模型链路由现有 UI / API 执行；核对 `p2-2-generalization.md` 三项判定逐条有证据 |
| **实跑核对点** | 记录文档落盘且含真实模型输出摘要 / 判定表；AC-536 结论明确（通过 / 不通过均有留痕）；若 provider 不可用则显式记录「无法执行，AC-536 未通过」 |
| **红线自检** | —（记录类非代码） |

---

### T323 · P2-3 枚举退化评估（命中 / 兜底比例 + 缩窄清单）

> **对应 AC**：AC-537 · **红线**：R44（只评估不扩主逻辑） · **归属**：P2-3

| 项 | 内容 |
|---|---|
| **前置** | T318 · T319 · T320（可复用 T322 真实模型记录） |
| **产出（非代码记录）** | 新建：`specs/19-baseline-writeback-and-derive-merge/p2-3-enum-evaluation.md` |
| **做什么** | ① 统计 17 期映射表（8 条）/ T300 跳转句正则 / T303a 四字段白名单 / `is_interface_function` 等兜底在真实模型下的**命中 vs 兜底比例**；② **中文接口功能归并的命中/兜底比例**一并记录（B2）；③ 产出缩窄清单（哪些枚举可缩为兜底 / 哪些保留 / 哪些待下期评估）；④ 只记录不改主逻辑（不新增枚举 / 白名单） |
| **不改什么** | 不改代码；不扩展枚举 / 正则；不宣称已缩窄 |
| **验证命令** | 核对评估文档含各兜底项比例与缩窄清单；抽样可复算（数据来源注明记录 / 脚本） |
| **实跑核对点** | AC-537 记录完整；「只缩窄为兜底，不扩主逻辑」口径明确 |
| **红线自检** | R44（不扩主逻辑） |

---

### T325a · 功能点采纳同名防护（D15-2）

> **对应 AC**：AC-542 · **红线**：R19 / R20 / R29 / R30 · **归属**：D15 / AC-542

| 项 | 内容 |
|---|---|
| **前置** | T310a（provenance 写 helper）· T309（`ck_bfp_field` 含 `description`） |
| **产出（5 文件）** | 改：`app/baselines/new_drafts.py` · `app/incremental/impact_router.py` · `web/src/api/index.ts` · `web/src/pages/MatchNewDraftPanel.tsx`；新建：`tests/e2e/test_d15_point_adopt_merge_ui.py` |
| **做什么** | ① 后端 `adopt_draft(..., merge_target_point_id=None)`：feature_point 且传 `merge_target_point_id` → 校验目标点同项目 / 同父功能 / `status='active'` / 同名或用户显式指定（明确映射）；不新建点；把 `draft.description` 按 19 期回写规则（逐行去重、500 保原值截断）追加到旧点 `description`；写 provenance（`field_name='description'`、`source_type='incremental_writeback'`、来源文档/版本取 draft 继承、`source_analysis_id=draft.analysis_id`）；草稿 `status='adopted'` / `adopted_entity_type='feature_point'` / `adopted_entity_id=target.id`；标签按 `changed` 写；审计 `baseline.new_draft.adopt` after_data 标 `merge_target_point_id`；② 路由 `POST /new-drafts/{draft_id}/adopt` 增加可选 query `merge_target_point_id`（不传 = 既有行为逐字不变）；**该端点 docstring 改一行注明 19 期新增可选 query**（`app/incremental/impact_router.py` 文件头现写「既有端点零改动」，需就地说明这是**向后兼容的可选参数**，避免实施者被注释误导或误判红线）；③ 前端 `MatchNewDraftPanel.tsx`：feature_point 草稿采纳前用既有 `listBaselineFeaturePoints`（+ 草稿 `suspected_target_id` 明确映射）查同功能 active 同名点 → 有三选一弹窗 `match-draft-dup-modal`：**合并到已有点**（调 `adoptNewDraft` 带 `merge_target_point_id`）/ **仍新建**（既有调用，可改名，同名仍受既有 409）/ **取消**（无写入）；④ `web/src/api/index.ts` `adoptNewDraft` 增可选 `mergeTargetPointId`；⑤ e2e/API 断言：合并 = 不新建 + 旧点 description 追加 + provenance 行 + 草稿指向旧点 + 标签 `changed`（非 `new`）；仍新建 = 新建成功（不同名）/ 同名 409；取消 = 无任何变更；无自动归档 / 自动删除 |
| **不改什么** | 不改 `NewDraftAdoptIn` 模型文件（用 query 参数）；不改既有 function / process_scenario 采纳路径（默认不传参数逐字不变）；不自动失效（D15-1）；不做完整结构合并（20-A3）；既有 `match-draft-adopt-*` testid 零改名 |
| **验证命令** | `pytest tests/baselines`（草稿采纳回归）；`npm run build`；`npm run lint`；`python scripts/check_frontend_contract.py`；`python scripts/run_e2e.py -- -k "d15_point_adopt_merge"` |
| **实跑核对点** | e2e（含 API 断言）全绿；变异 M8（合并分支改为新建 / 不写 provenance）→ 断言红后还原；既有草稿采纳 e2e 回归通过；lint 零新增 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 增量分析 Tab → Tab ② 新增实体 → 勾选同功能同名功能点草稿 → 采纳 → 三选一弹窗选「合并到已有点」→ 基线管理看旧点描述追加 + 详情来源标`；再测「仍新建」「取消」。<br>**截图落哪**：`.screenshots/T325a/`（`ac-542-dup-modal.png` / `ac-542-merged-detail.png` / `ac-542-still-new.png`）。<br>**断言哪几处**：三选一弹窗三个按钮可见；合并后功能点数不增加且旧点描述追加；详情有 provenance 来源标；草稿状态已采纳指向旧点；无裸 id / 原码；1024 视口不折行。 |
| **红线自检** | R19（无裸 id / 原码）· R20（零物理删除 / 不自动失效）· R29（既有 testid 零改名）· R30（5 文件） |

---

### T325b · 功能点归档入口 + 影响提示（D15-3 / D15-4）

> **对应 AC**：AC-543 · **红线**：R19 / R20 / R29 / R30 · **归属**：D15 / AC-543

| 项 | 内容 |
|---|---|
| **前置** | T325a（同 D15 链路，按方案稿 T325a → T325b） |
| **产出（3 文件）** | 改：`web/src/pages/baselineTreeNodes.tsx`（功能点菜单归档项）· `web/src/pages/ProjectBaselineTree.tsx`（归档 / 取消归档确认框 + 影响提示 + 删除确认提示）；新建：`tests/e2e/test_d15_point_archive_ui.py` |
| **做什么** | ① 功能点菜单加「**归档（标记失效）**」/「取消归档」（按 `point.status`；testid `baseline-op-archive-point-{id}` / `baseline-op-unarchive-point-{id}`）；② `ProjectBaselineTree.tsx` `confirmArchivePoint(point)`：`modal.confirm` 展示「被 N 个生效标签引用 + 下游测试点 / 用例将不再引用该功能点」；N 由既有 `GET /{project_id}/baselines/labels?target_type=feature_point&target_id={id}&status=active` 查询（失败则只显示行为说明，不阻塞）；确认 → 既有 `PATCH /baselines/feature-points/{id}` `status='archived'`（取消归档 → `'active'`）→ `reload()`；③ 删除确认框补同样影响提示（删除仍独立，显式删除才物理删 + 清 active 标签，既有后端不改）；④ 默认「在用」视图隐藏 archived 点（既有 status filter）；若「全部」视图显示则置灰 + 状态 Tag；archived 不作为回写 active 目标（后端 `load_active_targets` 已过滤）；⑤ e2e `test_d15_point_archive_ui.py`：菜单项可见 → 确认框含「被 N 个生效标签引用」+ 下游说明 → 确认后 API 回查 `status='archived'`、行 / provenance / 审计 / 历史标签仍在 → 取消归档恢复 active → 删除确认框提示存在且删除独立 → 扫无自动归档 / 自动删除路径（D15-1） |
| **不改什么** | **后端零改、零迁移**（PATCH 已支持 `status='archived'`）；不改删除既有行为（仅加确认框提示）；不自动归档 / 不自动删除；不改回写 active 目标逻辑（既有已正确过滤） |
| **验证命令** | `npm run build`；`npm run lint`；`python scripts/check_frontend_contract.py`；`python scripts/run_e2e.py -- -k "d15_point_archive"` |
| **实跑核对点** | e2e 全绿；变异 M9（归档改物理删 / status 传错）→ 断言红后还原；既有基线树 e2e 回归通过；lint 零新增；无「已固化」类遗留文案 |
| **🖥 前台验证** | **路径**：`登录 admin → 项目 → 基线管理 Tab → 功能节点展开功能点 → ⋯ 菜单 → 归档（标记失效）→ 看确认框 → 确认 → 筛选「全部 / 在用」看状态 → 取消归档`；再点「删除」看确认框影响提示。<br>**截图落哪**：`.screenshots/T325b/`（`ac-543-archive-menu.png` / `ac-543-confirm-impact.png` / `ac-543-archived-view.png` / `ac-543-delete-confirm.png`）。<br>**断言哪几处**：菜单含「归档（标记失效）」；确认框含「被 N 个生效标签引用」实数与「下游测试点 / 用例将不再引用」；归档后默认视图隐藏（或置灰 + Tag）且可取消归档；删除确认框含影响提示且删除独立；全程无自动归档 / 自动删除；无裸 id / 原码；1024 视口不折行。 |
| **红线自检** | R19 · R20（零物理删除：归档优先，删除仅显式）· R29 · R30（3 文件） |

---

### T324 · 收尾：全量回归 + 真实模型双文档复跑 + 红线自检 + 文档回填

> **对应 AC**：AC-519 之后本期完结（覆盖全部 AC-520 ~ AC-543 的收官核对） · **红线**：全部 · **归属**：收官

| 项 | 内容 |
|---|---|
| **前置** | 全部未完成项：T306 ~ T323 · T325a · T325b（**T325a/T325b 在 T324 收官前执行**） |
| **产出（文档回填，不计 R30）** | 回填：`specs/19-baseline-writeback-and-derive-merge/spec.md` / `plan.md` / `tasks.md`（§5 验证记录 + §6 调整）· 新建 `specs/19-baseline-writeback-and-derive-merge/收官总结.md` · 更新 `PROGRESS.md`（19 期状态 / 候选回填 / 20 期候选）· 更新 `specs/验证约定.md`（R45 / R49 落盘，R44 缩窄评估引用）· 更新 `README.md`（期号 / 能力 / 迁移 head / 测试规模） |
| **做什么** | ① 后端全量（干净库串行，`--junitxml`）；② e2e 全量（`run_e2e.py`）；③ `npm run build` / `npm run lint` / 契约脚本（22 / 39）；④ `0046` 新库往返 + 四库 head 齐平；⑤ 真实模型双文档复跑：Matrix（AC-532 两次推导结构一致；provider 不支持固定时显式标注「不可复现」）+ 复核 T322 非 Matrix 记录（AC-536）；⑥ 红线 R19 ~ R49（R49 已确认保留）逐条自检；⑦ 文档回填 + 20 期候选核对（20-A1 ~ 20-A4） |
| **不改什么** | 本 Task 不改业务代码（仅文档；如需小修须登记并 ≤5 文件） |
| **验证命令** | `pytest tests/ --ignore=tests/e2e --junitxml=var/pytest-full-19.xml`（干净库串行）；`python scripts/run_e2e.py -- -q --no-header --junitxml=var/e2e-full-19.xml`；`npm run build`；`npm run lint`；`python scripts/check_frontend_contract.py`；`alembic heads`；`check_migration_roundtrip.py` |
| **实跑核对点** | 后端全量 0 failed（较 3134 增长并记录数字）；e2e 全量仅存量红（清单外新红 0）；lint 33 warnings / 0 errors；契约 22 端点 / 39 对；`0046` 往返 PASS；四库 head `0046`；AC-520 ~ AC-543 逐条通过表（收官总结）；AC-532 / AC-536 结论明确且不假绿；红线自检表完整；PROGRESS / 验证约定 / README 回填完成 |
| **红线自检** | R19 ~ R49（R49 已确认保留）逐条过；R30 上期 / 本期拆分核对 |

---

## 3. 任务依赖

```
T306 ─┐
T307 ─┼→ T308 ─────────────────────────────┐
      │                                   │
T309 ─┼→ T310a → T310b → T311 ─┐          │
      │                         │          │
      └→ T316a → T316b → T317 → T318 → T319 → T322 → T323 → T324
                                │          │
T312 ────────────────────────────┴──────────┤
T313a → T313b ──────────────────────────────┤
T314 ───────────────────────────────────────┤
T315 ───────────────────────────────────────┤
T320 ───────────────────────────────────────┤
T321a → T321b → T321c → T321d → T321e ──────┤
T325a → T325b ──────────────────────────────┴→ T324（收官；T325a/T325b 在收官前）
```

| Task | 依赖（前置，只写更小号 / 无） | 被依赖 |
|---|---|---|
| T306 | 无 | T307 · T308 |
| T307 | T306 | T308 · T310a |
| T308 | T306 · T307 | T312 |
| T309 | 无 | T310a · T316b（无关但同号段）· T318 · T325a |
| T310a | T307 · T309 | T310b · T325a |
| T310b | T310a | T311 · T313a |
| T311 | T310b | T313a（详情面板）· T324 |
| T312 | T308 | T324 |
| T313a | T310b | T313b |
| T313b | T313a | T324 |
| T314 | 无 | T324 |
| T315 | 无 | T324 |
| T316a | 无 | T316b |
| T316b | T316a | T317 · T324 |
| T317 | T316b | T318 |
| T318 | T317 · T309 | T319 · T322 · T324 |
| T319 | T318 | T322 · T324 |
| T320 | 无 | T324 |
| T321a | 无 | T321b |
| T321b | T321a | T321c → T321d → T321e（链式顺序；依赖上可并行，按号执行） |
| T321c | T321b | T321d |
| T321d | T321c | T321e |
| T321e | T321d | T324 |
| T322 | T318 · T319 | T323 · T324 |
| T323 | T322 | T324 |
| T325a | T310a · T309 | T325b |
| T325b | T325a | T324 |
| T324 | 全部（含 T325a / T325b，收官例外） | — |

**可并行的 Task**（依赖上可交换，规划期已定序编号，执行仍按 T 号）：T306 / T309 / T314 / T315 / T316a / T320 / T321a 组之间无共享状态（但按序推进）。

执行序列：T306 → T307 → T308 → T309 → T310a → T310b → T311 → T312 → T313a → T313b → T314 → T315 → T316a → T316b → T317 → T318 → T319 → T320 → T321a → T321b → T321c → T321d → T321e → T322 → T323 → T325a → T325b → T324

> **编号例外说明**：T325a / T325b 按方案稿 §12 约定「插在 T324 收官前执行」，因此执行序列中位于 T324 之前（唯一不按纯数字升序的一对）；其余任务严格按号序。若 Review 要求严格升序，可把收官改为 T326 并重排（见 §6.1）。

---

## 4. 红线自检清单（每 Task 收尾逐条过）

| # | 红线 | 怎么验 | 结果 |
|---|---|---|---|
| R19 | 全界面可读性：无内部枚举 / 机器码 / 裸 ID | e2e 正则扫（`[A-Z][A-Z0-9]*_[A-Z0-9_]+` / 裸 `#\d+`）+ 截图逐张核对（AC-525 / 528 / 530） | ☐ |
| R20 | 零物理删除、存量不回填；provenance 只增不改 | `git diff` 扫 `delete(` / `.delete()` + 断言存量行数不变 / 无回填 | ☐ |
| R22 | 历史迁移零改动（`0045` 及以前） | `git diff` 迁移范围仅新增 `0046` | ☐ |
| R24 | 语义补全调用次数不变 | `llm_run_logs` / 调用数断言 | ☐ |
| R25 | 契约锚点同步：apply 响应 3 字段 + `field-provenance` 纳管 21→22 / 38→39 + 变异 | `python scripts/check_frontend_contract.py` + 变异（改 TS 字段名 / 改锚点） | ☐ |
| R28 | 推导调用次数不变（阶段 1：N 章 = N 次） | `baseline_derives.call_count` / `llm_run_logs` 断言（AC-531 / 533） | ☐ |
| R29 | 既有 testid 零改名；改断言不删用例 | `git diff -U0 web/src/pages` 扫改名 + e2e diff 无删除 `def test_` | ☐ |
| R30 | 单任务代码+测试 ≤ 5 文件 | 逐提交 `git diff --stat`（剔除三件套 / 记录文档） | ☐ |
| R33 | 契约键两处完全相等 | 契约脚本 + 单测（`output_keys == template_keys`） | ☐ |
| R42 | 回写抽取调用口径：≤1 次/apply、不重试、不按行循环；失败/非法整批不写 + 明确报错 | 单测（AC-522） | ☐ |
| R44 | 模型 vs 代码分工：不扩 `is_interface_function` / 不加相似度枚举 / 不加白名单 | 单测 + 注释断言 + AC-535 负例 + AC-537 比例 | ☐ |
| R45 | 阶段 2 调用豁免：固定 +1 次，总调用 = 章数 + 1，两处对照；R28 本条不动 | `baseline_derives.call_count == 章数 + 1` + 审计 JSON `model_call_count` 对照（AC-533） | ☐ |
| R46 | 回写不丢信息：`function_desc` 不整段替换；`api_info` 只收四段；原值逐字保留；`CONFIRM_REQUIRED` 退役 | 单测（AC-520 / 521 / 522 / 523 / 540）+ grep 后端无 `CONFIRM_REQUIRED` 抛出 | ☐ |
| R47 | provenance 只记录本次写入片段（截断后）、不写全量、只写回写来源、不物理删除 | 单测（AC-524）+ `git diff` 无 delete | ☐ |
| R48 | 基线刷新不整页 reload、不轮询、不 remount；事件订阅 + 清 points 缓存并重取已展开功能点 | e2e（AC-527）+ grep 无 `location.reload` 新增 | ☐ |
| R49 | 模型可复现口径（**已确认保留**）：默认不传 temperature；仅推导显式 0；参数进审计；改断言不删用例；provider 不支持标注不假绿 | 单测 + 审计 JSON 断言（AC-541）+ AC-532 判定记录 | ☐ |

---

## 5. 验证记录

> 每 Task 完成后在此登记：**命令 + 真实数字 + 结论**。**禁止写「应该通过」**；本表按执行序列（T 号升序，T325a/T325b 在 T324 前）每 Task 独占一行。

| Task | 命令 | 数字 / 结论 | 截图 |
|---|---|---|---|
| T306 | `pytest tests/incremental/test_match_apply_writeback.py`（17 passed / 0 failed，改动前 11）+ `pytest tests/incremental`（1476 passed / 0 failed）+ `check_frontend_contract.py`（exit 0，端点 21 / PAIRS 38 不变）+ 变异 M1（2 条 AC-522 用例红 → 还原 17 passed） | 17 passed / 0 failed；1476 passed / 0 failed；契约 exit 0；M1 捕获 | — |
| T307 | `pytest tests/incremental/test_match_apply_writeback.py`（23 passed / 0 failed，改动前 17）+ `pytest tests/incremental`（1482 passed / 0 failed）+ `check_frontend_contract.py`（exit 0，端点 21 / PAIRS 38 不变）+ 变异 M2（M2a 整段替换 → 3 条红；M2b 截头 → 2 条红；均还原后 23 passed） | 23 passed / 0 failed；1482 passed / 0 failed；契约 exit 0；M2a/M2b 均捕获 | — |
| T308 | `check_frontend_contract.py`（exit 0，21/38 不变）+ `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_match_writeback_ui"`（6 passed / 0 failed）+ 相关回归 `-k "test_match_writeback_ui or test_ac_516_apply"`（8 passed / 0 failed）+ 变异 M10（FIELD_MISMATCH 走二次确认 → AC-522 e2e 红 → 还原后 8 passed） | 6 passed / 0 failed（改前 3 + 新增 3）；8 passed / 0 failed；lint 33/0；M10 捕获 | `.screenshots/T308/` 6 张（AC-520×3 / AC-522×1 / AC-523×2） |
| T309 | `alembic heads`（`0046 (head)`）+ `check_migrations.py --strict 0046`（0 ERROR / 0 WARN）+ `pytest tests/migrations/test_0046_*`（19 passed）+ `pytest tests/migrations tests/common/test_migration_head.py tests/common/test_check_migrations.py`（113 passed）+ `check_migration.py --table baseline_field_provenance --column baseline_derives.call_count`（零漂移）+ `pytest tests/baselines`（327 passed）+ 新库 `upgrade head` 验证（临时库，验证后已 DROP）+ 真跑往返 `downgrade 0045 → upgrade head`（PASS）+ 变异 2/2（M-a 降级不还原 V5 → 红；M-b 改写 V5 原句 → 5 条红；均还原后 34 passed） | 19 passed；113 passed；327 passed；heads=`0046 (head)`；strict 0/0；零漂移；新库 PASS；往返 PASS；变异 2/2 捕获 | — |
| T310a | `pytest tests/baselines/test_field_provenance.py`（7 passed）+ `pytest tests/baselines/test_field_provenance.py tests/incremental/test_match_apply_writeback.py`（30 passed）+ `pytest tests/baselines tests/incremental/test_match_apply_writeback.py`（357 passed）+ `pytest tests/incremental/test_match_api.py`（48 passed）+ `check_frontend_contract.py`（exit 0，21/38 不变）+ 变异（content_fragment 写全量 → 3 条红 → 还原 357 passed） | 7 passed；30 passed；357 passed；48 passed；契约 exit 0；变异捕获 | — |
| T310b | `check_frontend_contract.py`（exit 0，22 端点 / 39 对）+ `pytest tests/incremental/test_match_apply_writeback.py tests/baselines/test_field_provenance.py`（32 passed）+ 相关回归（97 passed）+ `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ 变异 3/3（M1 TS 字段名改坏 → 红；M2 锚点 21 → 红；M3 端点未纳管 → 红；均还原后 exit 0） | 22 端点 / 39 对 exit 0；32 passed；97 passed；build ✓；lint 33/0；变异 3/3 捕获 | — |
| T311 | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_baseline_provenance_ui"`（3 passed）+ 相关 e2e 回归 `-k "test_baseline_provenance_ui or baseline_structured_ui or baseline_ui_polish_ui or test_match_writeback_ui"`（16 passed）+ `check_frontend_contract.py`（exit 0，22/39 不变） | 3 passed / 0 failed；相关回归 16 passed；lint 33/0；contract exit 0 | `.screenshots/T311/` 4 张（ac-525-provenance-lines / -1024 / feature-point / ac-526-no-provenance） |
| T312 | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_baseline_refresh_after_writeback_ui"`（1 passed）+ 相关 e2e 回归 `-k "test_baseline_refresh_after_writeback_ui or test_baseline_provenance_ui or baseline_structured_ui or baseline_ui_polish_ui or test_match_writeback_ui"`（17 passed）+ 变异 2/2（M-a 去掉 `setPoints({})` → 详情仍旧值红；M-b 去掉事件订阅 → 功能节点无「变更」红；均还原后 17 passed） | 1 passed / 0 failed；相关回归 17 passed；lint 33/0；M-a / M-b 均捕获 | `.screenshots/T312/` 2 张（ac-527-before-writeback / ac-527-after-writeback） |
| T313a | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `check_frontend_contract.py`（exit 0，22/39 一致）+ 额外回归 `run_e2e.py -- -k "test_baseline_provenance_ui"`（3 passed）+ `-k "test_baseline_provenance_ui or test_baseline_detail_ui or test_baseline_structured_ui"`（9 passed）+ `-k "test_ac_502_override_revert_and_copy_distinct_ui"`（1 passed） | build ✓；lint 33/0；契约 exit 0；grep `web/src` 的「已固化」仅剩 13 处注释（JSX 文本/Tooltip 零残留）；额外回归 3 / 9 / 1 passed | 复用 T311 截图目检「已回写」标（本任务不单独落截图，AC-528 截图在 T313b） |
| T313b | `run_e2e.py -- -k "test_match_evidence_ui or match_evidence"`（3 passed / 0 failed：改前 2 条既有 + 新增 1 条 AC-528） | 3 passed / 0 failed；改断言不删用例（既有 2 条函数名保留）；Tooltip 正则无原码 / 裸 id；页面无「已固化」渲染文本 | `.screenshots/T313b/` 2 张（ac-528-tag-tooltip / ac-528-written-back） |
| T314 | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `check_frontend_contract.py`（exit 0，22/39 一致）+ `run_e2e.py -- -k "test_baseline_function_migrate_ui"`（2 passed）+ 相关回归 `-k "test_baseline_function_migrate_ui or test_ac_65_migrate_functions_ui or test_ac_64 or test_ac_270_ops_menu_and_readonly or test_ac_240_241_244_detail_panel_ui"`（6 passed） | build ✓；lint 33/0；契约 exit 0；定向 2 passed；相关回归 6 passed；后端零改 | `.screenshots/T314/` 4 张（ac-529-menu / ac-529-modal / ac-529-moved / ac-529-403） |
| T315 | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_match_discard_split_ui"`（14 passed：既有 11 改断言 + 新增 3）+ 相关回归 `-k "test_match_discard_split_ui or test_match_analysis_t241_discarded_panel_ui or test_ac_500_match_surfaces_no_machine_code_ui or test_ac_286_289_incident_scenario_ui"`（17 passed）+ 变异 2/2（M-a 去掉类型列 → 2 failed；M-b 去掉截断提示 → 1 failed；均还原后 17 passed） | 14 passed / 0 failed；相关回归 17 passed；lint 33/0；后端零改；M-a / M-b 均捕获 | `.screenshots/T315/` 3 张（ac-530-empty-summary / ac-530-merged-table / ac-530-truncated） |
| T316a | `pytest tests/llm/test_openai_compat.py`（57 passed，改前 56 + 新增 1）+ `pytest tests/llm`（235 passed）+ 额外回归 `pytest tests/incremental/test_match_apply_writeback.py`（25 passed）+ 变异 M5（无条件写 temperature → 2 failed → 还原后 57 passed） | 57 passed / 0 failed；235 passed；25 passed；M5 捕获（2 条默认不含断言红） | — |
| T316b | `pytest tests/baselines/test_derive_reproducibility.py tests/llm/test_openai_compat.py`（60 passed：57 + 新增 3）+ `pytest tests/baselines`（337 passed）+ 变异 2/2（M-a 去推导 temperature=0 → 3 failed；M-b 审计缺 model → 2 failed；均还原后 60 passed） | 60 passed / 0 failed；337 passed；M-a / M-b 均捕获；既有审计断言零破坏 | — |
| T317 | `pytest tests/baselines/test_derive_context_budget.py tests/baselines/test_derive_context.py tests/baselines/test_derive_reproducibility.py`（29 passed）+ `check_frontend_contract.py`（exit 0）+ `pytest tests/baselines`（344 passed）+ 变异 2/2（M6 去掉 25% 上下文上限 → 3 failed；M7 破坏正文优先 → 2 failed；均还原后 29 passed） | 29 passed / 0 failed；344 passed；M6 / M7 均捕获；`test_progress.py` 改断言不删用例 | — |
| T318a | `pytest tests/baselines/test_derive_global_merge.py`（12 passed）+ 变异 2/2（M-1 去功能数校验 → 2 failed；M-2 失败不标降级 → 4 failed；均还原后 12 passed） | 12 passed / 0 failed；本轮按指令不跑全量 baselines（6 个既有断言归 T318b/T318c） | — |
| T318b | `pytest tests/baselines/test_progress.py tests/baselines/test_derive.py`（77 passed）+ `check_frontend_contract.py`（exit 0）+ 变异 2/2（M-a partial_failure 含 merge_skipped → 2 failed；M-b call_count 不 +1 → 2 failed；均还原后 77 passed） | 77 passed / 0 failed；契约 exit 0；M-a / M-b 均捕获；未跑全量（归 T318c） | — |
| T318c | 改前全量（7 failed / 351 passed）→ 4 文件定向（38 passed）+ 全量 `pytest tests/baselines`（358 passed）+ 补 AC-541 阶段 2 请求体 `temperature=0` 断言（两条请求体均 0） | 38 passed / 0 failed；358 passed / 0 failed；改断言不删用例（7 处，函数名保留） | — |
| T318d | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_derive_merge_skipped_ui"`（2 passed / 0 failed）+ `check_frontend_contract.py`（exit 0）+ 变异 M-A（回显原码 → 1 failed → 还原后 2 passed） | 2 passed / 0 failed；lint 33/0（零新增）；契约 exit 0；M-A 捕获 | `.screenshots/T318/` 2 张（ac-533-merge-skipped / ac-533-merged-count） |
| T319 | `pytest tests/baselines/test_derive_empty_module_prune.py`（9 passed）+ `pytest tests/baselines`（367 passed）+ 变异 2/2（M-a 跳过下沉直接删空模块 → 3 failed；M-b 去掉剪枝调用 → 2 failed；均还原后 9 / 367 passed） | 9 passed / 0 failed；367 passed / 0 failed；M-a / M-b 均捕获；中文接口功能归并负例保持不归并（登记 P2-3） | — |
| T320 | `pytest tests/incremental/test_graph_path_decouple.py + test_match_evidence.py + test_match_scope.py`（57 passed）+ `pytest tests/incremental`（1492 passed / 1 failed 存量 T312 正则误报）+ e2e 回归 `-k "test_match_analysis_ui or test_match_hop_confidence_ui"`（15 passed）+ 变异 2/2（M-a graph_path 恒 NULL → 4 failed；M-b 落点仍归属章 → 4 failed；均还原后 57 passed） | 定向 57 passed / 0 failed；全量 1492 passed / 1 failed（存量 `test_ac_84_tests_never_use_real_socket` 误报，非 T320）；e2e 回归 15 passed；M-a / M-b 均捕获 | — |
| T321a | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_match_analysis_ui or readability"`（16 passed / 0 failed） | build ✓；lint 33/0（零新增）；e2e 16 passed（既有改断言不删用例 + 新增 3 条 T321a + readability 回归） | `.screenshots/T321a/` 2 张（readability-trace-fallback / readability-project-header） |
| T321b | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "readability_audit_ui"`（3 passed / 0 failed） | build ✓；lint 33/0（零新增）；e2e 3 passed（既有 2 条回归 + 新增 T321b 未知枚举中文兜底 1 条） | `.screenshots/T321b/` 1 张（readability-match-side） |
| T321c | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_points or test_cases"`（7 passed / 0 failed）+ grep 四文件 `#${` 0 命中 | build ✓；lint 33/0（零新增）；e2e 7 passed；grep 无裸 id 拼接；5 文件（含 test_test_cases_ui 改断言不删用例） | 复用既有 e2e 截图 T109 detail（所属测试点仅名称 / 生成记录「分析 #86」/ 无裸 id） |
| T321d | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "automation or process_baseline or derive or chapter_link"`（39 passed / 0 failed）+ grep 五文件无裸 id | build ✓；lint 33/0（零新增）；e2e 39 passed；grep 0 命中；5 文件 | 复用既有 e2e 截图 T115 report / T122 detail-readonly（标题与字段无裸 id） |
| T321e | `npm run build` ✓ + `npm run lint`（33 warnings / 0 errors）+ `run_e2e.py -- -k "test_points or test_cases"`（7 passed / 0 failed）+ grep 四代码文件 `#${` / `?? 原值` 0 命中 | build ✓；lint 33/0（零新增）；e2e 7 passed；grep 0 命中；5 文件（含 2 meta + 1 e2e 断言适配，D-34 登记）；D-33 收口 | 复用既有 e2e 截图 T109/T103（主表 / 抽屉无裸 id、既有枚举不变） |
| T322 | 待执行：非 Matrix 真实模型复跑 + 人工判定表 | 待填（不通过须显式写「不得宣称换文档能用」） | — |
| T323 | 待执行：P2-3 评估记录（命中/兜底比例 + 缩窄清单） | 待填 | — |
| T325a | 待执行：`pytest tests/baselines` + build/lint + 契约 + `run_e2e.py -k d15_point_adopt_merge` | 待填 | `.screenshots/T325a/` 待补 |
| T325b | 待执行：build/lint + 契约 + `run_e2e.py -k d15_point_archive` | 待填 | `.screenshots/T325b/` 待补 |
| T324 | 待执行：后端全量（干净库串行）+ e2e 全量 + build/lint + 契约 22/39 + `0046` 往返 + 真实模型双文档 + 红线自检 + 文档回填 | 待填 | — |

---

## 6. 实施中调整的地方（规划期预登记 + 执行期追加）

### 6.1 任务号变更记录（规划期已定，**2026-12-30 用户已确认**）

| 原范围 | 新范围 | 变更类型 | 原因 | 受影响的交叉引用 |
|---|---|---|---|---|
| 方案稿 T310（单任务：写入 provenance + 读端点 + 契约 + apply 响应 3 字段 + 类型） | **T310a**（后端 provenance 写入 + 读端点，5 文件）+ **T310b**（apply 响应 3 字段 + 契约 21→22 / 38→39 + 前端类型，5 文件） | 规划期拆分（≤5 文件）· **已确认** | 方案稿 T310 实际跨 `incremental/service.py`、`incremental/schemas.py`、`incremental/match_router.py`、`baselines/service.py`、`baselines/schemas.py`、`baselines/router.py`、`check_frontend_contract.py`、`web/src/api/index.ts` ≥ 8 文件，超 R30；按依赖拆为后端（a）→ 契约/类型（b）两个提交，各自 ≤5 | spec §0.1 / §5 / plan §3 / tasks §2 / §3 / §5 |
| 方案稿 T321（单任务：17-10 其余 5 组） | **T321a ~ T321e**（a 裸 id 章节/目标/直开项目 + e2e；b 匹配侧枚举兜底 + e2e；c 用例/测试点抽屉与名称；d 其余抽屉/弹窗/下拉；e 测试点/用例 Tab 枚举兜底） | 规划期拆分（≤5 文件）· **已确认** | 17-10 存量清单涉及 ~14 个前端文件（`PROGRESS.md` 17-10 清单组 ②~⑥），单任务无法满足 ≤5；按文件组拆 5 个连续后缀块，各自 ≤5 | spec §0.1 / §7.4 / plan §3 / tasks §2 / §3 / §5 |
| 方案稿 T325a / T325b（在 T324 收官前执行） | **保持 T325a / T325b**（执行序列位于 T324 之前） | 编号沿用方案稿（不重排）· **已确认** | 方案稿 §12 明确 T325a/T325b 插在 T324 收官前；**2026-12-30 用户已确认**（不改为 T326） | tasks §2 / §3 执行序列 |
| 方案稿红线「R19 ~ R48」 | 三件套列 **R19 ~ R49**（含方案稿 §13 的 R49） | 口径**已确认：保留 R49**（R19 ~ R49） | 方案稿 §13 与 AC-541（D13）引用 R49 → **2026-12-30 用户已确认保留**，不做收窄 | spec §0 / plan §4 / tasks §0.1 / §4 |
| 方案稿 §4.1 `ck_bfp_field` 四字段 | 0046 改为含 **`'description'`** | 落地细化·**已确认** | 功能点草稿只有 `name/description`，D15-2「合并到已有点」需写旧点 `description` + provenance；否则 provenance 无法记录该字段（**2026-12-30 用户已确认**） | spec §3.5 / §4.1 / plan §2.5 / tasks T309 / T325a |

### 6.2 实施偏差（执行时逐条登记；与既有测试相关必须登记，不删用例）

| # | 偏差 | 原因 | 用户同意 / 处置 | 日期 |
|---|---|---|---|---|
| 1 | 待执行登记 | — | — | — |
| D-1 | 既有 AC-516 用例 `test_ac_516_writeback_four_fields_only_changed_and_both_audits` 的 `api_info` **夹具数据**由 `"POST /api/auth/login"` 改为合法四段结构（`接口路径：/api/auth/login\n请求方式：POST\n请求数据：username、password\n返回数据：code、data`），对应断言同步；**用例不删、断言语义不变**（仍验「四字段只写变更字段 + 双审计并存 + version_no+1」） | T306 起 `api_info` 只收四段结构（spec D4/D5）：旧夹具是自由文本，按新契约会被 409 `MATCH_WRITEBACK_FIELD_MISMATCH` 拦下 → 该用例的**抽取数据**必须改成契约允许的形态（不是断言口径变更） | 直接处置（改测试数据不改用例断言，符合「不删用例」） | 2026-12-31 |
| D-2 | 409 `MATCH_WRITEBACK_FIELD_MISMATCH` 的 `detail` 明细用 **`field` / `reason` / `text`** 三键（`reason` 是**中文整句**原因，不是机器码） | spec §5.1 / §5.2.1 只写了「字段 / 原因 / 原句」三要素，未规定键名与编码；R19 要求机器码不上界面 → 原因直接用中文整句，前端 T308 单列说明块无需再维护一张码表 | 直接处置（后端契约口径，T308 按此消费） | 2026-12-31 |
| D-3 | 两条 T303a 既有用例按 T307 新口径**改断言不删用例**：`test_ac_516_function_desc_different_needs_confirm_then_overwrites`（`CONFIRM_REQUIRED` → `MATCH_WRITEBACK_CONFLICT`、`reason: function_desc_overwrite` → `append_conflict`、确认后「新描述」→「旧描述\n新描述」）；`test_ac_516_first_confirm_false_blocks_whole_batch`（同上，确认后「旧功能点描述\n新功能点描述」）。**T306 新增的 6 条用例一字未改** | D3 拍板「`function_desc` 保留原值 + 追加」+ §3.2「`CONFIRM_REQUIRED` 退役」：旧断言正是被本期推翻的「覆盖确认」语义，不改必红 | 直接处置（改断言不删用例，用例函数名保留） | 2026-12-31 |
| D-4 | ① `plan_writeback` 返回值由 3 元组 `(待写, 冲突, 待确认)` 改为 **`(待写, 冲突, 被截断字段名)`**——`needs_confirm` 不再产生（`MatchApplyOutcome.writeback_needs_confirm` 保留恒空，**响应 schema 未动**，清理由 T308/T310b）；② 原值已占满 500 时：追加整段丢弃、**原值逐字保留**（`final == 原值`），字段名仍进 `writeback_truncated_fields`（`_apply_function_fields` 判定「内容未变」故不 bump `version_no`、不写审计）；③ 截断按**字符**（Python `len`，与 MySQL `VARCHAR(500)` 字符口径一致）从追加尾部切，不在行边界回退 | ① 任务卡要求「`truncated_fields` 收集」；② R46「原值逐字保留优先」+ AC-540「回报被截断字段」；③ 与原 `_clip_writeback_value` 的字符切片口径一致、结果长度确定（== 500） | 直接处置（① `plan_writeback` 唯一调用方 `service.py` 同任务内同步；T310b 再暴露 API） | 2026-12-31 |
| D-5 | 变异 M2b 首版写成 `combined[:500]`（等价于「保留头部」→ **假绿**），改用 `combined[-500:]`（真截头）后 2 条 AC-540 用例红 | 变异点必须是「语义差异」且能「真触发错误路径」（验证约定 §3.7 铁律九 / 铁律十） | 直接处置（已改用真变异点并记录） | 2026-12-31 |
| D-6 | 回写弹窗重做后，T303b 的展示项 testid **`match-writeback-conflict-incoming-{i}` 移除**（由新增的 `match-writeback-confirm-added-{i}` 承接「新增 N 行 + `+` 前缀」）；`match-writeback-confirm-modal/cancel/ok` 与 `match-writeback-conflict-item/field/existing-{i}` **零改名**。逐条 grep e2e：仅 `test_match_writeback_ui.py` L394 / L482 命中，均已在 T308 改为断言 `match-writeback-confirm-added-{i}`（改断言不删用例） | spec §6 testid 清单：T308 新增 `match-writeback-confirm-added-{i}` / `match-writeback-confirm-keep-original` / `match-writeback-mismatch-block` / `-ok`；「待写值」被「新增 N 行（`+` 前缀 + 浅色底）」取代（同一信息换个表达），旧 testid 不再有元素可挂 → 按 R29「展示项删除需逐条 grep e2e 并登记偏差」登记 | 直接处置（已 grep 全量 e2e 并同步断言） | 2026-12-31 |
| D-7 | 两条 T303b 既有 e2e 用例按新口径**改断言不删用例**：`test_ac_516_writeback_ui_function_desc_overwrite_confirm`（`function_desc` 确认后「新描述」→「旧描述\n新描述」；弹窗断言 `追加` 且 `not 确认覆盖`；基线详情「旧描述」「新描述」均可见；截图标签改名 `t303b-function-desc-append-*`）；`test_ac_516_writeback_ui_code_text_chinese`（响应列表改为 `CONFLICT` / `FIELD_MISMATCH` / **退役的 `CONFIRM_REQUIRED`（按未知码→中文兜底「请求失败」）**，各断言不露原码）；用例名保留 | T307「`function_desc` 保留原值 + 追加」+ T308「`CONFIRM_REQUIRED` 退役 / 新增 `FIELD_MISMATCH` 中文映射」：旧断言正是被本期推翻的口径，不改必红 | 直接处置（改断言不删用例，用例函数名保留） | 2026-12-31 |
| D-8 | `web/src/api/index.ts` L2723 的 JSDoc 仍提到 `MATCH_WRITEBACK_CONFIRM_REQUIRED`（仅注释，无代码引用） | 该文件属 T310b 产出清单（契约/TS 类型同步），T308 文件限额 3 文件不含它 → 留待 T310b 一并更新（不影响运行与契约脚本） | 登记待 T310b 清理 | 2026-12-31 |
| D-9 | `tests/migrations/test_0045_derive_template_v5_field_examples.py` 两处 **head 断言**按 `0046` 适配（**改断言不删用例**）：`test_ac_508_db_head_derive_is_v5_and_match_template_unchanged`（head 推导模板 `version_no >= 5` + `V5_OUTPUT_EXAMPLE` 与规则 12/13 段保留，不再断言 `== V5`）；`test_ac_508_round_trip_restores_v4_then_v5`（`upgrade head` 改为 `upgrade 0045` 做精确 V5 断言，再 `upgrade head` 断言 `>= 5` 且 V5 成果保留）。精确 V5 逐字由 `test_0046` 的 `downgrade 0045` 往返钉住 | 19 期 T309 新增 `0046`（推导模板 V5→V6）后 head 是 V6/6，与 18 期同类先例 `test_0044` 被 `0045` 适配（D-7）一模一样：`head == V5` 的旧断言必红 | 直接处置（改断言不删用例，用例名保留；文件数 4 产出 + 本文件 = 5，仍 ≤5） | 2026-12-31 |
| D-10 | e2e `cleanup_e2e_data`（`tests/e2e/support.py`）**暂未补** `baseline_field_provenance` 的清理语句（新表有 `project_id`，需按 `project_id IN (SELECT id FROM projects WHERE name LIKE :prefix)` 删） | T309 产出 4 文件 + `test_0045` 断言适配 = **已满 5 文件上限**（R30）；任务卡 ⑥ 已允许「补在测试清理清单**或**由 T324 统一核对，登记」→ 登记待 **T324** 统一补（T310a 开始写 provenance 后 e2e 才会有行） | 登记待 T324 处理 | 2026-12-31 |
| D-11 | 指引外顺带：`tests/migrations/test_0046_*.py` 的 DDL 静态断言用「全文件 `op.*` 调用集合」而非「仅 `upgrade()` 函数体」 | 建表抽成了 `_create_provenance_table()` 辅助函数（同一文件内），`upgrade()` 直接调用只有 `add_column` / `execute` / `get_bind` | 直接处置（测试判据不变，仍是「create_table/create_index/add_column/drop_column/drop_table 都在 + 无 alter_column」） | 2026-12-31 |
| D-12 | 「本次实际追加的片段」由 `app/incremental/service.py` 的 `_appended_writeback_fragment(existing, final)` 从**写入前 / 写入后**反推（`final` 去掉原值前缀 + 一个换行分隔），**不改** `apply.py`（`plan_writeback` 返回值不动） | T310a 产出 5 文件已满（R30），`app/incremental/apply.py` 不在产出清单内；T307 起 `final` 恒为「原值逐字保留 + `\n` + 追加（截断后）」，反推结果与 `_clip_keep_original` 写入的追加段逐字一致（AC-540 用例已钉住）；边界：`final == 原值`（原值占满 500、追加整段丢弃）→ `fragment` 为空 → **不写 provenance 行**（本次无新增片段，字段名仍进 `writeback_truncated_fields`） | 直接处置（仅片段反推落 service；若后续要「一条 provenance 多片段」再回头调整） | 2026-12-31 |
| D-13 | `writeback_source_analysis_id` = `analysis.id`（当 `writeback_provenance_count > 0`），无写入时 `None` | spec §5.1 只给了类型 `int | None`，未写空值口径；按「本次回写有来源才报来源批次」取最直觉语义 | 直接处置（T310b 响应断言按此） | 2026-12-31 |
| D-14 | `PAIRS` 里 `ImpactReviewOut ↔ ImpactReviewResult` 在 18 期 T303c 被**登记了两次**（一次在原位置补锚点，一次在末尾显式加对）；T310b 把**两处**的锚点都补上 3 个新键，`EXPECTED_PAIRS` 只按**新增的 1 对**（`FieldProvenanceOut ↔ FieldProvenance`）从 38 → 39 | 两条登记指向同一 schema 对，属于 18 期「同一对分两处写」的既成事实；只改一处会让另一处锚点漏掉 3 个新键（「删新字段仍报绿」）。合并为一条超出 T310b 允许范围（规格未要求） | 直接处置（两处锚点同步补 3 键；是否去重留给后续清理） | 2026-12-31 |
| D-15 | **D-8 已关闭**：`web/src/api/index.ts` 的 `applyMatchResults` JSDoc 已把 `MATCH_WRITEBACK_CONFIRM_REQUIRED` 改为 `MATCH_WRITEBACK_FIELD_MISMATCH`（并补「响应 7 个 `writeback_*` 字段」说明） | T310b 产出清单包含 `web/src/api/index.ts`（本任务顺手清理，零额外文件） | 已清理（D-8 关闭） | 2026-12-31 |
| D-16 | 来源标 hover 气泡**不含「版本」项**，只显示「分析 #<id> · 时间」 | provenance 只回 `source_document_version_id`（文档版本**内部 id**，R19 禁裸 id），本期前端（3 文件范围）拿不到版本号（`documentNames` 只有文档名，无版本号映射）；按 R19「不显示裸 id」优先省略版本项。AC-525 只要求「文档名 + 分析批次」，版本展示待后续期补可读版本号（或后端 ProvenanceOut 增可读版本字段） | 直接处置并登记（hover 断言改为「分析 #id · 时间」+ 无其它 `#数字`） | 2026-12-31 |
| D-17 | ① `BaselineDetailPanel` 用 `useParams()` 从路由取 `projectId`（**不改 Props、不改父组件 `ProjectBaselineTree.tsx`**）；② provenance 的 `source_document_id` 在父组件 `documentNames` 查不到时，面板**本地补查一次 `listDocuments(projectId)`** | ① T311 3 文件限额不含 `ProjectBaselineTree.tsx`；面板只挂在该路由下，`useParams` 取 id 无额外契约变更；② 父组件只在「存在文档推导来源」时才拉 `documentNames` → **手工建的功能 + 回写 provenance** 时它是空的（实测 badge 只剩「回写」）；补查只在缺名时发生（正常推导来源场景零新增请求），查不到就只显示「回写」（不显示裸 id / 不显示「未知文档」） | 直接处置（e2e 已钉住文档名解析结果） | 2026-12-31 |
| D-18 | `BaselineDetailPanel.tsx` 行数由 ~430 增至 ~560（超 `specs/验证约定.md` §4.3 的 400 行注释软阈值） | T311 3 文件限额：provenance 取数 + 分组 + 文档名补查必须落在该面板（或另建文件 = 第 4 文件）；注释软阈值非硬门禁，无脚本强制校验 | 登记（如需瘦身可在后续任务把 provenance 取数拆到新文件 `baselineProvenance.ts`） | 2026-12-31 |
| D-19 | T312 卡片「记录滚动/展开」：e2e **不断言 `window.scrollY`**，改以「注入 `window` 标记仍在 + `navigation` 计数 == 1 + 功能节点 `aria-expanded="true"` + 功能点节点仍可见/仍选中」证明未 reload、未 remount、展开/选中保留 | 切换顶层 Tab 后内容高度不同，`scrollY` 会被浏览器按新文档高度钳制、**不可比**；抗 reload 的硬证据是注入标记与 navigation 计数 | 直接处置并登记 | 2026-12-31 |
| D-20 | 事件名 `'baseline:writeback-applied'` 在 `MatchAnalysisPanel.tsx`（派发）与 `ProjectBaselineTree.tsx`（订阅常量）各写一份字面量，**不新建共享模块** | T312 3 文件限额：新增 `baselineWritebackEvent.ts` 即第 4 文件；两处注释互相指认，e2e 用事件 spy 钉住名字与 `detail` 结构 | 直接处置并登记 | 2026-12-31 |
| D-21 | 新 e2e `test_baseline_refresh_after_writeback_ui.py` **自带**本地 mock provider 工具（约 110 行，与 `test_match_writeback_ui.py` 同款），不 `from tests.e2e.test_match_writeback_ui import ...` | `tests/e2e` 现状无跨测试模块 import（grep 零命中）；跨 import 测试模块会让用例收集顺序/副作用互相牵连 | 直接处置并登记（后续如抽公共 mock 可提到 `tests/e2e/support.py`，本任务 3 文件限额不含它） | 2026-12-31 |
| D-22 | T313a **产出由 2 文件扩到 3 文件**：`MatchAnalysisPanel.tsx` 3 处 JSX 渲染文案「已固化」→「已应用」（撤销确认弹窗 / 撤销改判确认弹窗 / 改判弹窗底部提示）；并适配 `tests/e2e/test_match_override_ui.py` L601 断言 `已固化的标签` → `已应用的标签`（改断言不删用例，文件头说明同步）= 共 **4 文件**（仍 ≤5 R30） | grep 发现渲染文本零残留不能只改 2 文件：3 处 JSX 在 `MatchAnalysisPanel.tsx`（卡片清单外）；其中「已固化的标签」被 `test_match_override_ui.py:601` 断言钉住，不改必红。**已用 AskUserQuestion 征询，用户拍板「扩到 3 文件一起改文案」** | 用户拍板扩围；e2e 断言适配已在 T313a 完成并实跑 1 passed | 2026-12-31 |
| D-23 | T313b 在 `test_match_evidence_ui.py` **新增独立用例** `test_ac_528_applied_tag_tooltip_and_written_back_mark_ui`（`@pytest.mark.task("T313b")`）+ 文件内 helper `_seed_writeback_provenance`，而不是把 Tooltip / 「已回写」断言塞进既有 `task("T267")` 用例 | ① `shot` fixture 按 `task` marker 落目录——塞进 T267 用例截图会落 `.screenshots/T267/`，无法满足卡片「截图落 `.screenshots/T313b/`」；② 既有 T267 用例职责是 AC-447/448，新增 AC-528 用例独立更清晰；③ 改断言不删用例（既有 2 条 `def test_` 保留） | 直接处置并登记 | 2026-12-31 |
| D-24 | T314 功能节点「迁移到…」的 testid 写成 `baseline-op-migrate-function-{id}`（`opLabel('migrate', 'function', fn.id, '迁移到…')`），菜单 **key 仍是 `migrate-function`** | `opLabel` 的模板是 `baseline-op-${action}-${type}-${id}`：传 `action='migrate-function'` 会拼出 `baseline-op-migrate-function-function-{id}`（实测踩到，e2e 定位不到）；卡片要求 testid `baseline-op-migrate-function-{id}` 与 key `migrate-function` 两者并存只能这样写（与模块迁移 `baseline-op-migrate-module-{id}` 同模板、不冲突） | 直接处置并登记（e2e 已钉住 testid） | 2026-12-31 |
| D-25 | 非管理员 403 的**两段中文文案不同**：后端 migrate 端点 `message` 为「只有项目管理员可以修改功能基线」；前端 `errorMessage` 优先 `client.ts` 的 `CODE_TEXT['NOT_PROJECT_ADMIN']` = 「只有项目管理员可以操作」，界面 toast 用后者 | 后端既有文案（19 期未改）；`CODE_TEXT` 映射是既有前端口径。两者都是中文整句、都不露原码（R19）。e2e 对 API 断言后端原文、对界面 toast 断言映射文案 | 直接处置并登记（不改后端文案、不改 CODE_TEXT） | 2026-12-31 |
| D-26 | T315 主表「合并两类」与 AC-530「0 实体丢弃 → 空态摘要 + 展开入口」的**共存口径**：**混合模式**——有实体丢弃时主表 = 实体丢弃行 + 候选过滤行追加（类型列区分；顶部「本轮丢弃 N 条」只算实体丢弃）且折叠区保留；实体丢弃为 0 且候选过滤 >0 时主表不追加、呈空态摘要「本轮无实体丢弃；候选过滤 N 条（已折叠，展开查看）」+ 展开入口（点开展开折叠区既有明细）；`match_filtered_truncated` 在空态摘要与折叠条均显示「仅展示前 200 条」 | 卡片只说「主表合并两类」，AC-530 又要求 0 丢弃时给空态摘要 + 展开入口；若恒合并则 0 丢弃时主表有 175 行、空态永远不出现。**已用 AskUserQuestion 征询，用户拍板「混合：有丢弃则追加 / 0 丢弃走空态（推荐）」**。既有 T279/T293 用例按新口径改断言不删用例（函数名保留），登记于执行记录 | 用户拍板口径；既有用例改断言不删用例 | 2026-12-31 |
| D-27 | 「类型」列 Tag 的 testid 为**按行下标**：主表 `match-discarded-type-tag-{i}`、折叠表 `match-filtered-type-tag-{i}`（沿用 `tidPrefix` 规则） | spec §7 清单里只写基名 `match-discarded-type-tag`；既有同行列 testid（`-code-{i}` / `-name-{i}` / `-reason-{i}`）都是「前缀 + 列 + 行号」，类型列同口径才能逐行断言且不重名 | 直接处置并登记 | 2026-12-31 |
| D-28 | T316a **产出由 3 文件扩到 4 文件**：额外删掉 `app/incremental/apply.py:588`（回写抽取）显式传入的 `temperature=0.0`（改回默认 `None`）；代码 3 + 测试 1 = 4 文件（仍 ≤5 R30） | 调用点核对发现：以前 provider 从不写 `temperature`，所以 apply 的显式 0.0 一直「形同虚设」；T316a 改为「provider 显式给值就写」后，回写抽取请求体将冒出 `temperature: 0`，与 D13「**仅推导链路显式传 0**」矛盾且改变回写抽取请求体。**已用 AskUserQuestion 征询，用户拍板「删 apply 的 temperature=0.0」**；删后 13 个构造点仅回写抽取 1 处曾显式传值，其余 12 处与改造前逐字节一致 | 用户拍板扩围；已跑 `test_match_apply_writeback.py` 25 passed | 2026-12-31 |
| D-29 | T316b 的「验收记录标注 provider 是否支持固定温度」**本轮只做到协议层**：自动化用 `OpenAICompatProvider` + `httpx.MockTransport` 证明请求体发出 `temperature: 0`；**未接真实供应商验证**是否真的接受/遵循固定温度 | 自动化测试断网红线（零真实 socket）；真实模型验收归 **T322**（非 Mock 真实模型复跑 + 人工判定表）。按 R49「不假绿」：真实供应商若忽略/拒绝该参数，须在 T322 判定表显式记「不可复现」 | 登记待 T322 补标注 | 2026-12-31 |
| D-30 | T317 **产出由 2 文件扩到 6 文件**（代码 3 + 测试 3，超 R30 1 个）：+ `app/baselines/service.py`（`stats` 增 `context_truncated`）· `app/baselines/schemas.py`（`DeriveStats` 增 `context_truncated: bool = False`，否则 API 响应丢该字段）· `tests/baselines/test_derive_context.py`（既有 T288 断言改断言不删用例：`produced_module_names` → `produced_structure` + 三层行 / 25% 上限断言）· `tests/baselines/test_progress.py`（`test_progress_does_not_touch_business_table` 的 `set(derive.stats)` 精确键集合断言加 `"context_truncated"`，改断言不删用例） | ① 卡片 ③ 要求「`DeriveStats` / 审计可选记录 `context_truncated`」——`DeriveStats` 是 Pydantic schema（`extra` 默认 ignore），不加字段 API 响应就丢掉该字段；`service.py` 写 `stats` 才能进审计；② T288 既有断言对「相邻章标题 + 已产出模块名」期望文本在改三层后必红，同任务改断言不带红进下一任务；③ `test_progress.py` 的 `set(derive.stats) == {...}` 精确键集合断言在 `stats` 加键后必红。**已用 AskUserQuestion 征询，用户拍板「6 文件：保留 DeriveStats + 改 test_progress」** | 用户拍板扩围；改断言不删用例（既有用例函数名全部保留）；超 R30 1 个已登记 | 2026-12-31 |
| D-31 | T318 **执行期拆分为 T318a / T318b / T318c / T318d**（每任务 ≤5 文件）：T318a（阶段 2 核心：`derive.py` + 新建 `test_derive_global_merge.py`，2 文件）→ T318b（`service.py` + `schemas.py` + `test_progress.py` + `test_derive.py`，4 文件）→ T318c（`test_derive_context.py` + `test_derive_context_budget.py` + `test_derive_reproducibility.py` + `test_derive_jump_expectations.py`，4 文件）→ T318d（`BaselineDeriveDrawer.tsx` + `web/src/api/index.ts` + 新建 `test_derive_merge_skipped_ui.py`，3 文件） | 卡片 5 文件实际需改 **13 文件**（+ 必带 `schemas.py`（`DeriveStats` 两字段，否则 API 丢字段）· `web/src/api/index.ts`（`BaselineDeriveStats` 两字段，否则 `npm run build` 红）· 6 个既有测试：阶段 2 固定 +1 次调用使 `len(provider.calls)==N` 与 `set(derive.stats)` 断言必红）→ 超 R30；**已用 AskUserQuestion 征询，用户拍板「拆 T318a + T318b」并进一步细化为四段**（T318a 只跑定向绿，全量 baselines 归 T318c 改完断言后绿） | 用户拍板拆分；D-31 已登记；T318a 已完成 | 2026-12-31 |
| D-32 | T320 落点展开口径：**每个 outcome 保留直接命中根章行**（`root_chapter_id=实体归属章`、`graph_path/hop None`）+ **变更 / 受影响类**再为 `scope.hit_chapters_for_root(归属章)` 的每个扩散命中章各落一行（`root_chapter_id=命中章`、`graph_path/hop_confidence` 取命中章）；**新增类不展开**（影响等级恒 none，避免同一新增实体多份草稿）；证据 / 上下文 / 草稿溯源仍取实体归属章；命中章过滤 `valid_chapter_ids` 断链降级；读侧 4 处（草稿 source / item 标题 / `list_match_results` 章节筛选 / `scope-tree` 类别聚合）统一按行落点（命中章）读（语义从归属章变为命中章，章节维度查询结果变化，意图不破）；适配 `test_match_evidence.py` 2 处旧 fake-scope 断言（改断言不删用例，文件数 3 代码 + 1 既有测试 + 1 新建 = 5，≤5 R30） | 任务卡 ②「结果行落点从恒为分析根解耦为实际命中章（扩散命中章 root_chapter_id = 命中章；实体归属章与传导链落点分开）」+ ⑤「直接命中根章的行仍正确」→ 根行与命中章行并存；「唯一键按实体去重」约束下新增类若展开会生成多份草稿 → 新增类不展开；既有 fake-scope 用「根当 key」的旧假设与真实 `expand_scope` 不符（根被排除），按新口径改断言并保留 `path_for(根) is None` 的既有扩散规则断言 | 直接处置并登记（5 文件 ≤5）；**存量红 `test_ac_84_tests_never_use_real_socket`（T312 `test_baseline_refresh_after_writeback_ui.py:335` 变量名 `requests` 撞守卫）按用户拍板并入 T324 收官统一处理**（改 `requests` 变量名，与 18 期 T305 的 `owner.calls` 同款改法；不单列小修） | 2027-01-01 |
| D-33 | T321c **产出由 4 文件扩到 5 文件**：+ `tests/e2e/test_test_cases_ui.py`（既有断言 `to_contain_text(f"#{point_id}")` 按新口径改断言不删用例：断言含测试点名 + 不含 `#{point_id}` + 无 `#`）；`TestPointDrawer` 的「来源标签 / 来源增量结论」API 只有裸 id 无名称字段 → 统一显示「—」；`ProjectTestCasesTab.tsx` **未改**（不在本卡 4 文件内）：其内联下拉 `#id · name` 与主表来源 `#analysis_id` 既有裸 id 留待 T321e（该文件属 T321e 产出）顺带收口——用户提醒的既有 e2e 依赖 `has_text=f"#{point_id}"` 来自该文件内联 label（非 `testPointText`），本轮不破（7 passed） | ① 旧断言锁 `#{point_id}` 不改必红，改断言不删用例符合卡片「若断言旧兜底按新口径改并登记」；+1 文件仍 ≤5 R30；② 无名称字段的裸 id 只能按「查不到名称显示「—」」落；③ 避免超 R30 不动 `ProjectTestCasesTab`，并已核实 `testPointText` 去前缀不影响其既有下拉断言 | 直接处置并登记（5 文件 ≤5）；`ProjectTestCasesTab` 裸 id 留 T321e 顺带 | 2027-01-01 |
| D-34 | T321e **产出由 2 文件扩到 5 文件**（用户开工确认接受）：+ `testPointMeta.tsx` / `testCaseMeta.tsx`（Tag 函数 `?? 原值` 的未知枚举兜底所在；只改 `?? 原值` 为中文兜底，保留 T321c 已改的去裸 id 分支）+ `tests/e2e/test_test_cases_ui.py`（D-33 去下拉裸 id 后旧断言 `has_text=f"#{point_id}"` 改断言不删用例）；D-33 收口：`ProjectTestCasesTab` 内联下拉 label 去 `#id`，主表/测试点主表来源 ` #analysis_id` → ` · 分析 #<id>`（字符串拼接避免 `#${`） | 仅改 2 个 Tab 文件无法覆盖 优先级 / 状态 / 用例类型 / 分析状态 的未知枚举兜底（映射在 meta 文件）；D-33 去下拉裸 id 必使 `test_test_cases_ui.py:213` 旧选择器失效 | 用户开工确认接受 5 文件；5 ≤5 R30 | 2027-01-01 |

### 6.3 执行前已拍板的决策点（D1 ~ D15）

| 决策点 | 拍板结果 | 落点 |
|---|---|---|
| D1 / D2 | A+B 组合；R45 豁免（+1 次，两处对照） | spec §3.0 / §5.3；T309 · T316a/b · T317 · T318 |
| D3 / D4 / D5 | 四字段保留 + 追加；`api_info` 只收四段；代码侧校验 + 409 `FIELD_MISMATCH` 整批不写 | spec §3.2 / §5.1 / §5.2.1；T306 · T307 · T308 |
| D6 / D7 | 新表 provenance（只写回写来源）；事件驱动刷新 + 清 points 缓存 | spec §3.3 / §4.1 / §5.2；T309 · T310a/b · T311 · T312 |
| D8 | 「已应用」+ Tooltip + 「已回写」标；口径不动 | spec §3.4；T313a · T313b |
| D9 / D10 | 功能节点迁移到…（复用端点）；Tab ③ 丢弃与过滤 + 类型列 | spec §3.4；T314 · T315 |
| D11 / D12 | 17-1/17-7 + 17-10 做；17-2~17-4 / 17-5 不做；P2-2 进门槛 | spec §0.1 / §2.2 / §7.4；T320 · T321a~e · T322 |
| D13 / D14 | temperature 默认 None + 推导显式 0 + 审计；阶段 2 降级 merge_skipped | spec §3.1 / §5.3；T316a · T316b · T318 |
| D15 | A 最小闭环：不自动失效 + 采纳同名防护 + 归档入口 + 影响提示 | spec §3.5；T325a · T325b |

> **执行期不得再征询已拍板的 D1 ~ D15**；需要变更必须由用户显式提出并同步改方案稿与三件套。


