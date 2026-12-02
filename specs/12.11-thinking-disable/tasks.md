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
| 待用户拍板 | **裁决点 ①**：关闭思维链默认「开」还是「关」（`spec.md` §3.1，默认立场 = **B：新建默认开**）—— **只影响 T185**，不阻塞 T183 |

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

### T184 · 数据层：加列 + 迁移 `0032`

**前置**：T183 完成（provider 参数名定下来，迁移的列名也要跟着定）。

**产出（2 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `app/models/llm.py` | 改 | `LLMProviderConfig` 加 `disable_thinking` 列（`TINYINT(1) NOT NULL DEFAULT 0`） |
| `migrations/versions/0032_disable_thinking.py` | **新建** | `add_column`（带 `server_default` 回填存量）+ `alter_column` 收紧（**必须给 `existing_type`**） |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | 迁移 head | `0032 (head)` |
| 2 | 存量行 | `disable_thinking = 0`（**存量行为不变**，红线） |
| 3 | downgrade | 能降回 `0031`，不报错 |

---

### T185 · 配置接口透传 + 审计不含新字段

**前置**：T184 完成。

**产出（3 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `app/llm_admin/schemas.py` | 改 | `ProviderCreate.disable_thinking: bool = True`（**新建默认开**）、`ProviderUpdate.disable_thinking: bool \| None = None`、`ProviderOut.disable_thinking: bool` |
| `app/llm_admin/provider_service.py` | 改 | `to_out` / `create_provider` / `update_provider` 透传；**`_audit_snapshot` 零改动** |
| `app/llm_admin/router.py` | 改 | `create` 透传 1 个参数 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\llm_admin -q
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | AC-300 | 新建不传 → 落库 **1**；显式传 0 → 落库 **0** |
| 2 | 更新 | 传 `disable_thinking` → 能改；不传 → 不变 |
| 3 | 审计 | `after_data` **不含** `disable_thinking`（红线 8） |

---

### T186 · 前端配置面板加开关

**前置**：T185 完成。

**产出（2 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `web/src/api/index.ts` | 改 | `LlmProvider` / `LlmProviderPayload` 各加 `disable_thinking` |
| `web/src/pages/settings/LlmProviderPanel.tsx` | 改 | 表单加 `Switch`；`extra` 说明「推理模型（MiniMax-M3 / DeepSeek-R1 等）做结构化抽取时建议开启，否则思维链会撑爆超时」；表格加一列；`DEFAULT_VALUES.disable_thinking = true` |

**验证命令**

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | build | 通过 |
| 2 | lint | `0 errors / 36 warnings`（零新增） |
| 3 | 表单默认值 | 与后端一致（**都默认开**） |

---

### T187 · 真实模型验证 + 全量回归 + 文档回填

**前置**：T183 ~ T186 全部完成。

**产出（3 个文件）**

| 文件 | 动作 | 内容 |
|---|---|---|
| `PROGRESS.md` | 改 | §2 新增条目、§3 当前冲刺切 12.11、§4 条数更新、§5.x 收尾记录、§6 待办勾选 |
| `specs/验证约定.md` | 改 | §1 条数更新 |
| `specs/12.11-thinking-disable/收官总结.md` | **新建** | 根因复盘 / AC 矩阵 / 验证记录 / 踩坑 |

**验证命令**

```powershell
# 真实模型验证（手工，用开发库的 MiniMax 配置）
.\.venv\Scripts\python.exe scripts\probe_thinking.py    # 临时脚本，跑完删
# 后端全量（干净库）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest -m 'not e2e' --tb=no -q --deselect tests/test_config.py::test_reads_from_env_file
Remove-Item Env:\DB_DSN
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py
.\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**

| # | 核对 | 期望 |
|---|---|---|
| 1 | **真实模型**：引用图分析 | **不再 504**；`llm_run_logs` 里 `status='succeeded'`、`latency_ms` 从 60000 降到 **< 10000** |
| 2 | 后端全量 | ≥ 1719 且全绿 |
| 3 | e2e | ≥ 99 且全绿 |
| 4 | 迁移 head | `0032 (head)` |
| 5 | 9 条红线 | 逐条自证全过 |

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
| 9 | 迁移只加 1 列 | `git status migrations/versions/` 只多 `0032` 一个文件 |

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

---

## 6. 实施中调整的地方

| # | 原计划 | 实际做法 | 原因 |
|---|---|---|---|
| 1 | T183 顺带改 `app/llm/provider.py` 的 `from_config` 透传 | **T183 不改**，`from_config` 留到 T185 | 读配置列是配置层的事；T183 阶段数据库里还没有这列，提前透传会写死一个不存在的来源 |
| 2 | provider **无条件**套用 `DEFAULT_MAX_TOKENS` | 改为「**显式给了才带这个键**」，`DEFAULT_MAX_TOKENS` 只作为导出常量 | 用户红线：「参数可选，不传时保持原样」——无条件套用会让存量请求体逐字节改变，既有断言 `test_ac_111_body_has_no_temperature_or_max_tokens` 会红 |
| 3 | T183 产出 3 个文件 | 实际 **2 个文件**（`openai_compat.py` + 测试） | 范围收敛：不碰 DB / 接口 / 迁移 |
| 4 | 裁决点 ① 阻塞 T183 | 改为**只阻塞 T185** | 裁决点只影响「新建配置的默认值」，provider 层的两个参数默认都是「保持原样」，与裁决无关 |
