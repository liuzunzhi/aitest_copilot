# 12.11 · 任务拆分

> 配套 `spec.md`（AC-296 ~ AC-300）、`plan.md`（技术方案）。
> **本文件为待 review 的计划。**

---

## 0. 前置条件与基线

| 项 | 当前值（2026-12-02） |
|---|---|
| 后端全量 pytest | **1719 条**（干净库 `aitest_copilot_clean` 实跑 1719 passed / 100 deselected） |
| e2e | **99 条** |
| 前端 lint | **0 errors / 36 warnings** |
| 迁移 head | **`0031`** |
| 既有最大 AC 号 | **AC-295**（12.10 期 T181.5） |
| 既有最大任务号 | **T182**（12.10 收尾）+ T181.5 |
| 本期 AC 区间 | **AC-296 ~ AC-300**（5 条） |
| 本期任务区间 | **T183 ~ T187**（5 个） |
| 待用户拍板 | **无** —— 裁决点 ① **二次拍板（2026-12-02）**：接口层默认 `disable_thinking=True`（新建默认关闭思维链），DB 列仍默认 `0` |

---

## 1. 执行约定

见 `specs/验证约定.md` §2 / §3。本期追加：

| # | 约定 | 原因 |
|---|---|---|
| 1 | **禁止真实网络请求**——单测用 `httpx.MockTransport` | 本期用户额度受限；且真实调用不该进单测 |
| 2 | **真实模型验证单独跑**（改完用手工探针脚本） | 与单测分离，失败不影响 CI |
| 3 | 每个 Task 完成即停下汇报 | 用户既定节奏 |

---

## 2. 任务拆分

### T183 · provider 支持关闭思维链 + `max_tokens` 兜底

**前置**：无（纯 provider 层，**不碰数据库表 / 不写接口 / 不跑迁移**）。

**产出（2 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `app/llm/openai_compat.py` | 改 | ① 构造器加**两个可选参数** `disable_thinking: bool = False` / `max_tokens: int \| None = None`；② `_THINKING_DISABLED_PARAMS` 映射表 + `thinking_disabled_params(model)`（**匹配不到返回空 dict**）；③ payload 构造：开关开启时按模型族注入思考参数；④ `max_tokens` **只在显式给了才带上**（`req.max_tokens or self.max_tokens`，两边都没给就**不发这个键**）；⑤ 导出常量 `DEFAULT_MAX_TOKENS = 8000` 供配置层 / 调用层选用 |
| `tests/llm/test_openai_compat.py` | 改（增补） | AC-296 / 297 / 298 / 299 各 1~2 条 |

> **本 Task 的硬边界**（用户明确要求）：
> **不碰数据库表、不写接口、不跑迁移**——加列（`llm_providers.disable_thinking`）与
> 迁移 `0032` 属于 **T184**，配置接口透传属于 **T185**，**不得混进本 Task**。

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\llm\test_openai_compat.py -q
.\.venv\Scripts\python.exe -m pytest tests\llm -q
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | AC-296 | MiniMax + 开关开 → 请求体含 `thinking: {"type": "disabled"}` |
| 2 | AC-297 | DeepSeek + 开关开 → 请求体**不含** `thinking` 键，用 DeepSeek 族参数；未知模型族**什么都不注入** |
| 3 | AC-298 | 显式给了 `max_tokens` → 请求体含该值；**两边都没给 → 不含 `max_tokens` 键** |
| 4 | AC-299 | 开关关（默认）→ 请求体**不含**任何思考参数 |
| 5 | 既有断言 | `tests/llm/` 全绿，**既有断言零改动** |

---

### T184 · 数据层：加两列 + 迁移 `0032`

**前置**：T183 完成（provider 参数名定下来，迁移的列名也要跟着定）。

**产出（3 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `app/models/llm.py` | 改 | `LLMProviderConfig` 加两列：`disable_thinking`（`TINYINT(1) NOT NULL DEFAULT 0`）+ `max_tokens`（`INTEGER UNSIGNED NULL`） |
| `migrations/versions/0032_disable_thinking_max_tokens.py` | **新建** | 两次 `add_column`：`disable_thinking` 直接 `NOT NULL + server_default=0`（**不需要** 0028 那套「先可空再收紧」——那是给 `alter_column` 用的）；`max_tokens` 可空无默认 |
| `tests/llm/test_provider_thinking_columns.py` | **新建** | 两列形态 + 新建行默认「关 + 不限制」+ 显式值往返（4 条） |

**验证命令**

```powershell
# 双库升降级（开发库 + 干净库各跑一轮 升级 → 降级 → 升级）
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade 0031
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic heads
# 定向测试
.\.venv\Scripts\python.exe -m pytest tests\llm -q
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | 迁移 head | `0032 (head)` |
| 2 | 两列形态 | `disable_thinking` = `tinyint unsigned / NO / 0`；`max_tokens` = `int unsigned / YES / NULL` |
| 3 | 存量行 | `disable_thinking = 0`、`max_tokens IS NULL`（**存量行为不变**，红线） |
| 4 | downgrade | 两库都能降回 `0031`（列被删），再升级回 `0032` 正常 |
| 5 | 4 条 head 断言 | 期望值由 `0031` 跟随为 `0032`（**断言强度不变**） |

---

### T185 · 配置接口透传 + 审计不含新字段

**前置**：T184 完成。

**产出（5 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `app/llm_admin/schemas.py` | 改 | `ProviderCreate` 加 `disable_thinking: bool = True` / `max_tokens: int \| None = None`；`ProviderUpdate` 两者均 `\| None = None`；`ProviderOut` 加两字段 |
| `app/llm_admin/provider_service.py` | 改 | `to_out` 回显两字段；`create_provider` 透传；`update_provider` 处理两字段（**`max_tokens` 用 `in` 判断以区分「不传」与「传 null」**）；新增 `_validate_max_tokens`；**`_audit_snapshot` 函数体零改动** |
| `app/llm_admin/router.py` | 改 | `create` 透传 2 个参数 |
| `app/llm/openai_compat.py` | 改 | `from_config` 透传两字段（`getattr` 兜底，兼容轻量 config） |
| `tests/llm/test_disable_thinking_api.py` | **新建** | 15 条：AC-300 / 更新语义 / 审计红线 / 工厂透传 / 端到端请求体 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\llm -q
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | AC-300 | 新建不传 → 落库 **1**（默认关闭思维链）；显式传 false → 落库 **0** |
| 2 | 更新 | 传 `disable_thinking` → 能改；不传 → 不变 |
| 3 | `max_tokens` 三态 | 不传 → 不变；传 `null` → **清空**；传 `0` / `-1` → 400 |
| 4 | 审计 | `after_data` **不含** `disable_thinking` / `max_tokens`（红线 8） |
| 5 | 端到端 | DB 行 → `from_config` → 请求体（MiniMax 注入 `thinking`；DeepSeek 不注入） |

---

### T186 · 前端配置面板加开关

**前置**：T185 完成。

**产出（3 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `web/src/api/index.ts` | 改 | `LlmProvider` / `LlmProviderPayload` 各加 `disable_thinking` / `max_tokens` |
| `web/src/pages/settings/llmProviderColumns.tsx` | **新建** | 表格列定义（纯渲染子组件）——原有 7 列原样搬运 + 新增「思维链」「输出上界」两列；`data-testid` **逐字不变** |
| `web/src/pages/settings/LlmProviderPanel.tsx` | 改 | 表单加 `Switch` + `max_tokens` 数字输入；`DEFAULT_VALUES` 两字段；`openEdit` 回显；`submit` 组 payload |

> **为什么多拆一个文件**：面板已 **394 行**，加两列 + 两个表单项会破 `specs/验证约定.md` §4.4 的 400 行阈值。
> 按约定「优先拆分纯渲染子组件或常量，状态与事件编排保留在主文件」，
> 把列定义抽成 `buildProviderColumns(handlers)`——状态（`testingId` / `defaultingId`）与事件仍在主文件。
> 结果：主文件 **394 → 326 行**。

**验证命令**

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | build | 通过 |
| 2 | lint | `0 errors / 36 warnings`（零新增） |
| 3 | 表单默认值 | 与后端一致（**新建即关闭思维链**：表单 `thinking_enabled=false` → 提交 `disable_thinking=true`） |
| 4 | 组件行数 | 主文件 < 400 行（394 → 326） |
| 5 | 既有 e2e | LLM 设置页零破坏（`data-testid` 逐字不变） |

---

### T187 · 4 模块链路核对 + 真实模型验证 + 全量回归 + 文档回填

**前置**：T183 ~ T186 全部完成。

**产出（4 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `tests/llm/test_provider_single_entry.py` | **新建** | 「全局只有一个 provider 入口」结构防呆：源码扫描 + 6 个业务入口签名断言（7 条） |
| `PROGRESS.md` | 改 | §2 新增条目、§3 当前冲刺切 12.11、§4 条数更新、§5.x 收尾记录、§6 待办勾选 |
| `specs/验证约定.md` | 改 | §1 条数更新 |
| `specs/12.11-thinking-disable/收官总结.md` | **新建** | 根因复盘 / AC 矩阵 / 链路核对 / 验证记录 / 踩坑 |

**用户追加要求（2026-12-02）**：先核对「需求推导 / 增量分析 / 测试点 / 用例生成」
4 个模块是否都复用 06 期的 `get_provider()` 工厂——
只有都走工厂，配置里的开关才会全局生效。

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | **4 模块链路** | 6 个入口全是 `Depends(get_provider)`；`app/` 下除工厂外**零处**构造 provider |
| 2 | **真实模型**：引用图分析 | 关 → 复现 504（~60s）；开 → **6 秒级成功**，① 不再 504；`llm_run_logs` 里 `status='succeeded'`、`latency_ms` 从 60000 降到 **< 10000** |
| 3 | 后端全量 | ≥ 1719 且全绿 |
| 4 | e2e | ≥ 99 且全绿 |
| 5 | 迁移 head | `0032 (head)` |
| 6 | 10 条红线 | 逐条自证全过 |

> **后端全量必须串行跑**：`-n auto` 会让多个 worker 压同一个 MySQL 库，
> 出现 `(1213) Deadlock` / `(1305) SAVEPOINT does not exist`——与业务代码无关。

---

## 3. 任务依赖

```
              T183 provider 注入思维链参数 + max_tokens（**纯 provider 层**）
                    ↓
              T184 加列 + 迁移 0032
                    ↓
              T185 配置接口透传（新建默认开 / 存量保持 0）
                    ↓
              T186 前端配置面板开关
                    ↓
              T187 真实模型验证 + 全量回归 + 文档回填
```

**必须串行**：T183 → T184（参数名与列名要一致）→ T185 → T186 → T187。

> **裁决点 ①（关闭思维链默认「开」还是「关」）的拍板时机已提前到 T185**——
> 它只影响「**新建配置**的默认值」（数据库列与 `ProviderCreate` 的默认值），
> **不影响 T183**（provider 层的两个参数都是可选的，默认都是「保持原样」）。
> 因此 T183 不再被这个裁决阻塞。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | `disable_thinking=0` 时请求体逐字节不变 | 新增用例断言请求体**不含** `thinking` / `enable_thinking` / `reasoning_effort` |
| 2 | 引用图引擎零改动 | `git diff --stat app/incremental/link_analyze.py` 为空 |
| 3 | `json_utils.py` 零改动 | `git diff --stat app/llm/json_utils.py` 为空 |
| 4 | 既有引擎零改动 | `git diff --stat app/incremental/ app/baselines/ app/test_points/` 无本期新增 |
| 5 | `llm_run_logs` 结构零改动 | `git diff --stat app/models/llm.py` 只含 `llm_providers` 加列 |
| 6 | 既有错误码零增删 | `git diff app/common/errors.py` 为空 |
| 7 | 不引入前端测试框架 | `git diff web/package.json` 为空 |
| 8 | 审计快照不含新字段 | `_audit_snapshot` 函数体零改动 |
| 9 | 迁移只加 2 列 | `git status migrations/versions/` 只多 `0032` 一个文件；`git diff app/models/llm.py` 只有两处 `mapped_column` 新增 |

---

## 5. 验证记录

| Task | 命令 | 实跑结果 | 时间 | 备注 |
|---|---|---|---|---|
| **T183** | `pytest tests\llm\test_openai_compat.py -q` | **49 passed**（既有 30 + 新增 19） | 2026-12-02 | 既有断言**一行未改**就全绿 |
| **T183** | `pytest tests\llm -q` | **201 passed** / exit 0 | 2026-12-02 | 全靠 `httpx.MockTransport`，**零真实 socket** |
| **T183** | `pytest tests\llm tests\incremental -q` | **568 passed** / exit 0 | 2026-12-02 | deselect 2 条 `test_conflict_resolve` 的**全局 AuditLog 断言**——已 `git stash` 取证：**stash 后同样红**（开发库污染的既有问题，与本期无关） |
| **T183** | `git diff --stat` | `app/llm/openai_compat.py` **+71 −2**；`tests/llm/test_openai_compat.py` **+169 −1** | 2026-12-02 | 零 DB / 零接口 / 零迁移 |

**T183 红线自证**：

| # | 红线 | 怎么验 | 结果 |
|---|---|---|---|
| 1 | 不传参数时请求体逐字节不变 | `test_ac_299_default_is_off` + `test_ac_298_absent_max_tokens_means_no_key` | ✅ |
| 2 | 不碰数据库表 | `git diff --stat app/models/llm.py` | **空** |
| 3 | 不写接口 | `git diff --stat app/llm_admin/` | **空** |
| 4 | 不跑迁移 | `alembic heads` = `0031 (head)`，`git status migrations/` 只剩 12.10 的 `0031` | ✅ |
| 5 | `app/llm/provider.py` 零改动（读配置列属 T185） | `git diff --stat app/llm/provider.py` | **空** |

**T184 实跑（双库升降级）**：

| 库 | upgrade | 列形态实测 | downgrade | 再 upgrade |
|---|---|---|---|---|
| `aitest_copilot_v2`（开发库） | `0031 → 0032` ✅ | `disable_thinking` = `tinyint unsigned / NO / 0`；`max_tokens` = `int unsigned / YES / NULL` | `0032 → 0031` ✅（探针报 `Unknown column 'disable_thinking'`，证明确实删了） | 回 `0032 (head)` ✅ |
| `aitest_copilot_clean`（干净库） | `0031 → 0032` ✅ | 同上 ✅ | `0032 → 0031` ✅ | 回 `0032 (head)` ✅ |

**T184 存量行核对（开发库，1 条真实配置）**：`disable_thinking <> 0` 的行数 = **0**、
`max_tokens IS NOT NULL` 的行数 = **0** —— **存量行为逐字节不变**（红线）。

| Task | 命令 | 实跑结果 | 时间 | 备注 |
|---|---|---|---|---|
| **T184** | `pytest tests\llm\test_provider_thinking_columns.py -q` | **4 passed** | 2026-12-02 | 两列形态 + 默认关 + 显式值往返 |
| **T184** | `pytest tests\llm -q` | **205 passed** / exit 0（201 + 4） | 2026-12-02 | 纯数据层，零 HTTP |
| **T184** | `pytest tests\llm + 4 个迁移文件 -q` | **全部通过** / exit 0 | 2026-12-02 | 含 4 条 head 断言（`0031` → `0032`） |
| **T184** | `alembic heads` | **`0032 (head)`** | 2026-12-02 | 双库均同 |

**T184 红线自证**：

| # | 红线 | 怎么验 | 结果 |
|---|---|---|---|
| 1 | 不动 T185 的接口 | `git status --short app/llm_admin/ app/llm/provider.py` | **空** |
| 2 | 存量行为不变 | 开发库存量行 `disable_thinking` 全 0、`max_tokens` 全 NULL | ✅ |
| 3 | 只加两列、不删不改既有列 | `git diff app/models/llm.py` 只有两处新增 `mapped_column` | ✅ |
| 4 | 迁移可降级 | 双库 `downgrade 0031` 成功 | ✅ |
| 5 | 不引入新错误码 | `git diff app/common/errors.py` | **空** |

**T185 实跑**：

| Task | 命令 | 实跑结果 | 时间 | 备注 |
|---|---|---|---|---|
| **T185** | `pytest tests\llm\test_disable_thinking_api.py -q` | **15 passed** | 2026-12-02 | AC-300 / 更新三态 / 审计 / 工厂 / 端到端 |
| **T185** | `pytest tests\llm -q` | **220 passed** / exit 0（205 + 15） | 2026-12-02 | 既有断言的**一行未改** |
| **T185** | `pytest tests\incremental -q` | **367 passed** / exit 0 | 2026-12-02 | deselect 2 条已知开发库污染的全局 AuditLog 断言 |

**T185 红线自证**：

| # | 红线 | 怎么验 | 结果 |
|---|---|---|---|
| 1 | 审计快照不含新字段 | `test_audit_snapshot_excludes_new_fields` | ✅ |
| 2 | `_audit_snapshot` 函数体零改动 | `git diff` 只改 docstring，`return` 字典未动 | ✅ |
| 3 | 既有错误码零增删 | `git diff app/common/errors.py` | **空** |
| 4 | 不引入前端测试框架 | 未碰 `web/` | ✅ |
| 5 | 新建不传时行为与改造前一致 | `test_ac_300_create_without_field_defaults_to_off` + `test_factory_defaults_to_off_and_unlimited` | ✅ |

**T186 实跑**：

| Task | 命令 | 实跑结果 | 时间 | 备注 |
|---|---|---|---|---|
| **T186** | `npm run build` | **通过**（3228 modules，2.66s） | 2026-12-02 | 仅有既有的 chunk > 500kB 警告 |
| **T186** | `npm run lint` | **0 errors / 36 warnings** | 2026-12-02 | 与基线一致，**零新增** |
| **T186** | `python scripts/run_e2e.py` | **99 passed** / exit 0 / 385.83s | 2026-12-02 | e2e 库先升到 `0032`；全量含 `test_llm_settings_ui.py` |
| **T186** | 行数 | `LlmProviderPanel.tsx` **394 → 326** | 2026-12-02 | 拆出 `llmProviderColumns.tsx`（纯渲染） |

**T186 红线自证**：

| # | 红线 | 怎么验 | 结果 |
|---|---|---|---|
| 1 | 不引入前端测试框架 | `git diff web/package.json` | **空** |
| 2 | `data-testid` 不变 | 列定义逐字搬运，只新增 `llm-provider-thinking-*` / `llm-provider-max-tokens-*` | ✅ |
| 3 | 组件 < 400 行 | 326 行 | ✅ |
| 4 | 前后端默认值一致 | 前端 `DEFAULT_VALUES.disable_thinking = false`，后端 `bool = False` | ✅ |
| 5 | 不越界拆其它组件 | 只拆了本次要改的列定义 | ✅ |

---

## 6. 实施中调整的地方

| # | 原计划 | 实际做法 | 原因 |
|---|---|---|---|
| 1 | T183 顺带改 `app/llm/provider.py` 的 `from_config` 透传 | **T183 不改**，`from_config` 留到 T185 | 读配置列是配置层的事；T183 阶段数据库里还没有这列，提前透传会写死一个不存在的来源 |
| 2 | provider **无条件**套用 `DEFAULT_MAX_TOKENS` | 改为「**显式给了才带这个键**」，`DEFAULT_MAX_TOKENS` 只作为导出常量 | 用户红线：「参数可选，不传时保持原样」——无条件套用会让存量请求体逐字节改变，既有断言 `test_ac_111_body_has_no_temperature_or_max_tokens` 会红 |
| 3 | T183 产出 3 个文件 | 实际 **2 个文件**（`openai_compat.py` + 测试） | 范围收敛：不碰 DB / 接口 / 迁移 |
| 4 | 裁决点 ① 阻塞 T183 | 改为**只阻塞 T185** | 裁决点只影响「新建配置的默认值」，provider 层的两个参数默认都是「保持原样」，与裁决无关 |
| 5 | 用户拍板：默认值取 **A（关 / `False` / `0`）**，不是原 spec 默认立场的 B（默认开） | 三件套全部改为「默认关」：数据库列、`ProviderCreate`、前端 `DEFAULT_VALUES` 三层统一 | 普通模型本来没有思维链，默认关不改变任何既有行为；推理模型由用户主动开启，系统不替用户做质量取舍 |
| 6 | T184 只加 `disable_thinking` 一列 | 用户追加要求：**同时加 `max_tokens`（整型、可空）** | `max_tokens` 是「输出无上界」的另一半根因；两列一起加，迁移只跑一次 |
| 7 | T184 用 `add_column` + `alter_column` 收紧（沿用 0028 写法） | 改为**一步 `add_column` 直接 NOT NULL + `server_default=0`** | `alter_column` 的「先可空再收紧」是给**已有列**改非空用的；新增列带 `server_default` 时 MySQL 会用默认值回填存量行，一步即可 |
| 8 | 迁移文件名 `0032_disable_thinking.py` | 实际 `0032_disable_thinking_max_tokens.py` | 迁移做两件事（两列），文件名要如实反映 |
| 9 | 4 条 head 断言期望值 `0031` | 跟随改为 `0032`（函数名同步改名） | 加迁移的**机械伴随动作**——断言强度不变（仍是全等），docstring 里一路累加迁移层说明是既有惯例 |
| 10 | T185 产出 3 个文件 | 实际 **5 个**（多出 `openai_compat.from_config` 与测试） | `from_config` 是「配置行 → provider 实例」的唯一入口，不透传等于开关存了也不生效 |
| 11 | `max_tokens` 更新用 `payload.get()` 判断 | 改用 `if "max_tokens" in payload` | `get()` 无法区分「不传」与「显式传 null」；后者是**清空上界**这个有效动作 |
| 12 | 给 `max_tokens` 设上界 | **不设上界**，只校验正整数 | 各家模型上界 4k~128k 不等，平台侧写死会误伤大上下文模型 |
| 13 | T186 产出 2 个文件 | 实际 **3 个**（多拆 `llmProviderColumns.tsx`） | 面板已 394 行，加两列 + 两个表单项必破 400 行阈值；按 `验证约定.md` §4.4 拆纯渲染子组件 |
| 14 | 前端 `max_tokens` 清空时传 `undefined` | 改为 `values.max_tokens ?? null`（**显式传 null**） | `undefined` 会被 `JSON.stringify` 丢掉，后端当成「没传」→ 用户永远清不掉上界 |
