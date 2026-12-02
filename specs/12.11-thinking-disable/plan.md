# 12.11 · 技术方案

> 配套 `spec.md`（AC-296 ~ AC-300）、`tasks.md`（T183 ~ T187）。
> 本文**未写任何业务代码**，代码片段均为实施示意。

---

## 1. 【用户点名的问题】正面回答

### 1.1 为什么「章节引用图 AI 分析」会 504？

**不是模型慢，不是 prompt 太大，不是网络波动，是推理模型的思维链把超时预算烧光了。**

实测证据链（真实 API Key，输出只含耗时与长度）：

| 证据 | 数值 | 推论 |
|---|---|---|
| 最小请求 | 1.7 秒 | 模型通、网络通 |
| 15k 字输入 | **2.7 秒** | **输入再大也不慢** |
| 真实引用图 prompt（仅 3885 字符） | **54 秒**，输出 27359 字符 | **输入小、时间长 → 时间在输出上** |
| 流式：首 token | **2.1 秒** | 没卡在连接 / 排队 |
| `max_tokens=2000` 时输出内容 | 9408 字符，**100% 是 `<think>`**，JSON 一个字没写 | **思维链吃光了预算** |
| `thinking:{type:"disabled"}` + 同一 prompt | **5.7 秒**，15 条引用，JSON 完美解析 | **决定性验证** |

文档有 29 章、5273 字正文（`documents_service.list_chapters` 实测），
引用图要求模型评估 29×29 种章节关系可能 → 思维链长度爆炸。

**为什么增量分析不超时**：第一遍是**逐章调用**，每次只发几百到几千字符，
单次思维链短到能在 60 秒内烧完。引用图是**整篇一次调用**，一次性权衡所有章节关系。

### 1.2 为什么这个洞之前没被发现？

| 原因 | 说明 |
|---|---|
| 增量分析逐章调用 | 小请求 → 思维链短 → 能跑通 |
| 引用图整篇调用 | 29 章一次权衡 → 思维链爆炸 |
| Mock 时代无此问题 | 固定返回字符串，没有思维链 |
| 06 期 L2 联调文档小 | 关系简单，思维链短 |

> `app/llm/json_utils.py` 已经有「剥 `<think>` 块」的能力——
> 说明**06 期就撞见过思维链**，但当时只解决「怎么把带思维链的输出读成 JSON」，
> **没解决「思维链本身会撑爆超时」**。本期补这一层。

### 1.3 修完能有多快？

实测：**60 秒超时 → 5.7 秒**，提速约 10 倍，且输出 15 条真实引用关系。

---

## 2. 技术方案

### 2.1 决策一：思维链参数怎么注入

**方案对比见 `spec.md` §3.2**。取 **C：配置项 + 按模型族分派 + 未知模型退化为限长**。

```python
# app/llm/openai_compat.py（示意）
_THINKING_DISABLED_PARAMS = (
    # (模型名小写关键词, 注入的请求体键值)
    ("minimax", {"thinking": {"type": "disabled"}}),
    ("abab", {"thinking": {"type": "disabled"}}),
    ("qwen3", {"enable_thinking": False}),
    ("deepseek-r1", {"enable_thinking": False}),
    ("gpt-oss", {"reasoning_effort": "none"}),
)

def thinking_disabled_params(model: str) -> dict:
    """按模型族给出「关闭思维链」的请求体参数。

    **匹配不到就返回空 dict**——不注入任何思考参数。
    硬编码 `thinking` 发给 DeepSeek 会 400，这是本函数存在的全部理由。
    """
    lowered = (model or "").lower()
    for keyword, params in _THINKING_DISABLED_PARAMS:
        if keyword in lowered:
            return dict(params)
    return {}
```

**为什么不按供应商名分派而按模型名**：`base_url` 是用户自己填的（可能指向代理、
私有部署），**模型名才是模型的真实标识**。

**为什么 `qwen3` 用 `enable_thinking` 而 MiniMax 用 `thinking`**：
两者是不同厂商的不同实现，参数名不通用。**发错就是 400**——所以映射表要按族分。

### 2.2 决策二：`max_tokens` 兜底上界

```python
# app/llm/openai_compat.py（示意）
DEFAULT_MAX_TOKENS = 8000  # 供配置层 / 调用层选用，provider 自己不自动套用

payload = {"model": ..., "messages": [...]}
if self.disable_thinking:
    payload.update(thinking_disabled_params(self.model))
# **只在显式给了才带上这个键**——不传就保持原样（存量行为逐字节不变）
limit = req.max_tokens or self.max_tokens
if limit is not None:
    payload["max_tokens"] = limit
```

**为什么放在 provider 层而不是每个引擎**：14 个调用点逐个加会漏；
provider 是「所有真实调用的唯一出口」，兜底在这里才有效。

**为什么 `LLMRequest.max_tokens` 默认 `None` 不改成有值**：
`LLMRequest` 是**通用契约**，具体任务需要的 token 量各不相同
（引用关系 15 条要 2000，用例步骤列表可能要 5000）。
provider 只保证「不设就有个上界」。

> **⚠️ 12.11 期 T183 实施时的修订（用户红线）**：
> 原方案写的是 `payload["max_tokens"] = req.max_tokens or DEFAULT_MAX_TOKENS`
> ——**provider 无条件兜底**。用户明确要求「**参数是可选的，不传时保持原样**」，
> 因此改为「**provider 不自动套用** `DEFAULT_MAX_TOKENS`」：
> `DEFAULT_MAX_TOKENS` 只作为**导出的常量**存在，
> 由配置层（T185）或调用层**显式**决定要不要用、用多少。
> **硬收益**：存量请求体逐字节不变，既有断言零改动即全绿。

### 2.3 决策三：开关默认值的落地方式

| 层 | 默认 | 理由 |
|---|---|---|
| **数据库列** | `NOT NULL DEFAULT 0` | **存量行保持 0** → 存量行为逐字节不变（红线）；列默认值**不改** |
| **`ProviderCreate` 字段** | `disable_thinking: bool = True` | **新建默认关闭思维链**（2026-12-02 二次拍板）——业务调用都是结构化 JSON 抽取；普通模型匹配不到映射表，`True` 零副作用 |
| **`ProviderUpdate` 字段** | `disable_thinking: bool \| None = None` | `None` = 不修改 |

> **新建路径默认「关闭思维链」**（2026-12-02 二次拍板）：
> 接口层 `ProviderCreate` 与前端表单 `DEFAULT_VALUES.thinking_enabled=false` 一致——
> 前端提交时取反得到 `disable_thinking=true`，两处都表达「新建即关闭思维链」，
> 不存在「前端显示已关闭、直连 API 却落 0」的漂移。
> **数据库列默认值仍是 0**——那是存量行语义，改它要新迁移且改变既有数据含义，属于红线；
> 新建路径由服务层显式写 0/1，不依赖列默认值。

### 2.4 决策四：模型族映射表放哪

| 方案 | 评价 |
|---|---|
| 放 `app/llm/openai_compat.py` | ✅ 选它。**注入逻辑的归属地就是 provider**；放配置层会让 provider 反向依赖配置模块 |
| 放数据库（每个供应商配置一行 JSON） | ❌ 过度设计；映射表是**代码级知识**（厂商实现细节），不是用户配置 |
| 放 `app/common/config.py` | ❌ 全局配置是「部署级」设置（DB / Redis / Key），模型族映射是「供应商级」知识，层次不对 |

---

## 3. 文件清单与改动量

| # | 文件 | 新建/改 | 预估改动 | 归属 Task |
|---|---|---|---|---|
| 1 | `app/models/llm.py` | **改** | 加 `disable_thinking` + `max_tokens` 两列（约 18 行） | T184 |
| 2 | `migrations/versions/0032_disable_thinking_max_tokens.py` | **新建** | 两次 `add_column`（约 60 行） | T184 |
| 3 | `app/llm/openai_compat.py` | **改** | 构造器多两个**可选**参数、`thinking_disabled_params()`、`max_tokens` 条件注入（约 60 行） | **T183** |
| 4 | `app/llm/provider.py` | **改** | `from_config` 透传 `disable_thinking` / `max_tokens`（约 4 行） | T185（读配置列属配置层） |
| 5 | `app/llm_admin/schemas.py` | **改** | 3 个模型各加 2 个字段（约 10 行） | T185 |
| 6 | `app/llm_admin/provider_service.py` | **改** | `to_out` / `create_provider` / `update_provider` 透传（约 14 行） | T185 |
| 7 | `app/llm_admin/router.py` | **改** | `create` 透传 2 个参数（约 4 行） | T185 |
| 8 | `web/src/api/index.ts` | **改** | 2 个 interface 各加 2 个字段（约 8 行） | T186 |
| 9 | `web/src/pages/settings/LlmProviderPanel.tsx` | **改** | 表单开关 + 上界输入 + 表格列（约 40 行） | T186 |
| 10 | `tests/llm/test_openai_compat.py` | **改（增补）** | AC-296 ~ AC-299（约 20 条） | **T183** |
| 11 | `tests/llm/test_provider_thinking_columns.py` | **新建** | 两列形态 + 默认值往返（4 条） | **T184** |
| 12 | `tests/llm/test_disable_thinking_api.py` | **新建** | 配置 CRUD 往返（约 12 条） | T185 |

合计：**后端 7 改 + 1 新建迁移**、**前端 2 改**、**测试 1 新建 + 既有文件增补**。

> **T183 的边界（用户明确要求）**：只做 provider 层，
> **不碰数据库表、不写接口、不跑迁移**——加列与迁移是 T184，接口透传是 T185。

---

## 4. 红线（零改动清单）

| # | 零改动 | 怎么验 |
|---|---|---|
| 1 | `disable_thinking=0` 时请求体逐字节不变 | `git diff -U0 app/llm/openai_compat.py` 的 payload 构造只**新增**条件分支；新增用例断言 `thinking` 键**不存在** |
| 2 | 引用图分析引擎零改动 | `git diff --stat app/incremental/link_analyze.py` 输出为空 |
| 3 | `app/llm/json_utils.py` 零改动 | `git diff --stat app/llm/json_utils.py` 输出为空 |
| 4 | 增量分析 / 基线推导 / 测试点 / 用例引擎零改动 | `git diff --stat app/incremental/ app/baselines/ app/test_points/ app/test_cases/` 只含 `openai_compat` 之外的既有 12.10 改动 |
| 5 | `llm_run_logs` 结构零改动 | `git diff --stat app/models/llm.py` 只含 `llm_providers` 加列 |
| 6 | 既有 HTTP 错误码零新增 / 零删除 | `git diff app/common/errors.py` 为空 |
| 7 | 不引入前端测试框架 | `git diff web/package.json` 为空 |
| 8 | 审计快照不含新字段 | `_audit_snapshot` 零改动（与 `api_key` 同级的不该进审计） |
| 9 | 迁移只加 1 列 | `git diff --stat migrations/` 只含 `0032` 一个新文件 |

---

## 5. 测试计划

| 层 | 文件 | 覆盖 AC | 说明 |
|---|---|---|---|
| provider 单测 | `tests/llm/test_openai_compat.py`（增补） | 296 / 297 / 298 / 299 | 用 `httpx.MockTransport` **零真实 socket** |
| 配置 CRUD | `tests/llm_admin/test_disable_thinking.py`（新） | 300 | 新建默认 1、显式传 0 存 0、更新能改、存量读出是 0 |
| 回归 | `tests/llm/ tests/llm_admin/ tests/incremental/ tests/baselines/` | — | 既有断言零改动 |

**e2e**：本期**不加**——配置面板的开关是纯表单字段，
用 Playwright 点开关意义不大（后端单测已覆盖往返）。

---

## 6. 验证命令

```powershell
.\.venv\Scripts\python.exe -m pytest tests\llm\test_openai_compat.py tests\llm_admin\test_disable_thinking.py -q
.\.venv\Scripts\python.exe -m pytest tests\llm tests\llm_admin -q
.\.venv\Scripts\python.exe -m pytest -m 'not e2e' -q
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe -m alembic heads
```

---

## 7. 实施中可能踩的坑（预判）

| # | 坑 | 表现 | 对策 |
|---|---|---|---|
| 1 | `alter_column` 忘了 `existing_type` | MySQL 报「必须带 existing type」，且**前序 DDL 已执行**（非事务，不回滚） | **本期不需要 `alter_column`**——`disable_thinking` 是新增列且带 `server_default`，一步 `add_column` 即可（存量行被默认值回填） |
| 2 | 把 `thinking` 发给 DeepSeek | 400「unknown parameter」 | 映射表按**模型名**匹配，不匹配就**不注入** |
| 3 | `max_tokens` 影响既有断言 | `tests/llm/` 变红 | 既有断言若检查请求体全貌则需核对；T183 实跑 |
| 4 | 关闭思维链让某些任务质量下降 | 写理由 / 判歧义变差 | 开关**用户可控**，随时能关回去；本期只默认**新建**时开 |
| 5 | 存量 MiniMax 配置没开开关 | 用户以为修好了却仍超时 | 配置面板 `extra` 文案写清「什么模型要开」；且存量默认 0 是**红线**（存量行为不变） |
| 6 | 前端表单默认值与后端不一致 | 新建时没勾也存了 1，前端显示未勾 | 前端表单 `DEFAULT_VALUES` 与后端默认**都设为关** |
