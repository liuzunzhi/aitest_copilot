# 12.11 · 推理模型思维链导致超时 · 规格

> 对齐需求：用户 2026-12-02 实测「章节引用图 AI 一键分析」报 **504 Gateway Timeout**，
> 截图显示后端日志 `POST .../links/analyze HTTP/1.1" 504 Gateway Timeout`。
> 上游依赖：06-real-llm（provider 与配置管理）、12-chapter-link-ai（引用图分析引擎）。
> 本文是待 review 的规格，**未写任何业务代码**。
>
> **配套**：`plan.md`（技术裁决）、`tasks.md`（T183 ~ T187）。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | 让**推理模型**（MiniMax-M3 / DeepSeek-R1 / Qwen3 等）在做**结构化 JSON 任务**时能关掉思维链，从根上消除「输出爆炸 → 超时」。落点：大模型配置新增 `disable_thinking` 开关 → provider 按开关注入 `thinking:{type:"disabled"}` → 前端配置面板加开关 |
| **根因** | **不是**模型慢、**不是**prompt 太大、**不是**网络波动。实测：15k 字输入 2.7 秒返回；真实引用图 prompt 仅 **3885 字符** 却跑满 **60 秒**，输出 **27359 字符**，`<think>` 占 **99%**。MiniMax-M3 是推理模型，思维链烧光了整个超时预算，JSON 答案根本没开始写 |
| **后端接口改不改** | **改**：大模型配置的读写接口各加 1 个字段 `disable_thinking`（**纯加法**）；`llm_providers` 表加 1 列 + 迁移 `0032` |
| **表结构改不改** | **改**：**加 2 列**——`disable_thinking TINYINT(1) NOT NULL DEFAULT 0` 与 `max_tokens INTEGER UNSIGNED NULL`。这是本期唯一的表结构变更 |
| **AC 编号** | **AC-296 ~ AC-300**（12.10 期最后一号 AC-295，必须连续） |
| **任务号** | **T183 ~ T187**（12.10 期收尾是 T182 + T181.5） |
| **迁移号** | **`0032`**（`0031` 是 12.10 期的「部分成功」状态） |
| **需用户拍板** | **0 个**：裁决点 ① 已二次拍板——**接口层默认关闭思维链（`disable_thinking=True`）**，DB 列仍默认 `0`，见 §3.1 |

---

## 1. 背景与问题

### 1.1 现象

用户在项目 152464 导入《Matrix系统说明书_基础需求文档》，点【AI 一键分析引用】，
转圈后报错。后端日志：

```
127.0.0.1:14940 - "POST /api/projects/152464/documents/70865/versions/74910/links/analyze HTTP/1.1" 504 Gateway Timeout
```

`llm_run_logs` 留痕（`task_type='chapter_link_analyze'`）连续 8 次同样失败：

| id | 状态 | error_code | call_count | latency_ms |
|---|---|---|---|---|
| 19625 | failed | `LLM_TIMEOUT` | 1 | 61109 |
| 19624 | failed | `LLM_TIMEOUT` | 1 | 60405 |
| 19623 | failed | `LLM_TIMEOUT` | 1 | 60500 |
| 19622 | failed | `LLM_TIMEOUT` | 1 | 60563 |
| 19176 | failed | `LLM_TIMEOUT` | 1 | 60766 |
| 18060 | failed | `LLM_CALL_FAILED` | 1 | 60468 |

**每次都是 `call_count=1` + `latency ≈ 60s`**——卡在**第一次**调用，不是并发堆积。

> 注：12.10 期 T181.5 之前，超时被收敛成 `LLM_CALL_FAILED`（18057~18060 那几条）；
> T181.5 之后变成 `LLM_TIMEOUT`。**同一条故障，两个错误码**——正好证明 T181.5 的
> 降级改造生效了（前端现在能看到「请稍后重试」而不是裸崩），但**根因没解决**。

### 1.2 排除法：不是模型慢，不是 prompt 大，不是网络

用真实 API Key 直接压测（只输出耗时与长度，**不打印 Key**）：

| # | 场景 | 输入 | 耗时 | 结果 |
|---|---|---|---|---|
| 1 | 最小请求 | 15 字符 | **1.7 秒** | ✅ OK |
| 2 | 中等请求 | 4921 字符 | **2.4 秒** | ✅ OK |
| 3 | 大请求 | 14721 字符 | **2.7 秒** | ✅ OK（8604 tokens in） |

**15k 字输入 2.7 秒返回**——模型很快，网络也通。
而真实引用图 prompt 只有 **3885 字符**，反而跑满 60 秒。

> **矛盾点**：输入小得多，时间长得多 → **时间不在输入上，在输出上**。

### 1.3 流式观测：首 token 2.1 秒，总耗时 54 秒

用 `stream=True` 观测：

| 场景 | 首 token | 总耗时 | chunk 数 | 输出字符 |
|---|---|---|---|---|
| 真实引用图 prompt | **2.1 秒** | **54.0 秒** | 461 | **27359** |
| 同 prompt + 极简 system | 1.4 秒 | 98.7 秒 | 871 | 50876 |

**首 token 2.1 秒**（模型立刻开始响应，没卡在连接或排队），
但**输出了 2.7 万字符**才停——每 token 约 50ms，2.7 万字符就是 54 秒。

### 1.4 决定性证据：思维链占 99%

加 `max_tokens=3000` 看输出内容：

| 参数 | 耗时 | finish_reason | 输出字符 | `<think>` 占比 |
|---|---|---|---|---|
| `max_tokens=2000` | 17.3 秒 | `length`（被截断） | 9408 | **100%** |
| `max_tokens=8000` | 63.2 秒 | `length`（被截断） | 33868 | **100%** |

**输出全是 `<think>…</think>`，JSON 答案一个字都没写出来就被 max_tokens 截断。**

而加上 `thinking: {type: "disabled"}`：

| 参数 | 耗时 | finish_reason | 输出字符 | 结果 |
|---|---|---|---|---|
| `thinking:{type:"disabled"}` + `max_tokens=3000` | **5.7 秒** | `stop` | 2150 | ✅ **解析出 15 条引用关系** |

**同一份 prompt、同一份模型，5.7 秒 vs 60 秒超时。**

### 1.5 为什么这个洞一直没被发现

| 原因 | 说明 |
|---|---|
| **增量分析是逐章调用** | 第一遍每章只发一小段（几百到几千字符），单次输出小，思维链也烧不完 → 能跑通 |
| **引用图是整篇一次调用** | 29 章一次性塞进去（3885 字符），模型要权衡 29×29 种引用可能 → 思维链爆炸 |
| **Mock 时代完全没有这个问题** | `MockProvider` 返回固定字符串，没有思维链 |
| **06 期 L2 联调用的是小文档** | 章节少、关系简单，思维链短到能在预算内烧完 |

> **教训**：`app/llm/json_utils.py` 已经处理过「剥 `<think>` 块」，
> 说明**这个洞在 06 期就被撞见过一次**——但当时只解决了「怎么把带思维链的输出读成 JSON」，
> **没解决「思维链本身会把输出撑到超时」**。本期补上这一层。

---

## 2. 范围

### 2.1 本期做

| # | 事项 | 落点 | 说明 |
|---|---|---|---|
| 1 | 大模型配置新增 `disable_thinking` 开关 | `app/models/llm.py`、迁移 `0032` | 默认 **0**（保持现状，不影响存量行为） |
| 2 | provider 按开关注入关闭思维链的参数 | `app/llm/openai_compat.py` | **供应商无关**的注入策略，见 §3.2 |
| 3 | 配置读写接口透传该字段 | `app/llm_admin/schemas.py`、`provider_service.py`、`router.py` | 纯加法 |
| 4 | 前端配置面板加开关 | `web/src/pages/settings/LlmProviderPanel.tsx` | 一个 `Switch`，带说明文案 |
| 5 | 防呆：开关开启但供应商不支持时给出可读提示 | `app/llm/openai_compat.py` | 不静默吞掉 400 |
| 6 | 用例 | `tests/llm/test_openai_compat.py`、`tests/llm_admin/*`（新） | 见 §7 |

### 2.2 本期不做（红线，违反即返工）

| # | 不做什么 | 为什么不做 |
|---|---|---|
| 1 | **不改引用图分析引擎**（`app/incremental/link_analyze.py`） | 引擎逻辑是对的：3885 字符的 prompt 本该 5.7 秒返回。问题在 provider 层，不在引擎 |
| 2 | **不硬编码 MiniMax 的参数名到所有供应商** | `thinking` 是 MiniMax 特有参数，DeepSeek / 通义千问会报 400。必须按供应商分派，见 §3.2 |
| 3 | **不改 `timeout_seconds` 的默认值与校验范围** | 超时该由用户按任务复杂度配；本期解决的是「不该烧这么久」，不是「烧多久」 |
| 4 | **不改 `app/llm/json_utils.py`** | 剥 `<think>` 的能力已有且正确（本期实测 `thinking` 关闭后 content 里本来就没有 think 块） |
| 5 | **不动增量分析 / 基线推导 / 测试点 / 用例生成的引擎** | 它们都是逐章 / 逐目标小请求，本次不动 |
| 6 | **不做流式（SSE）改造** | 不是本期目标；关掉思维链后同步调用完全够用 |
| 7 | **不引入「按任务类型分别配置思维链」** | 一刀切的全局开关够用；分任务配置是过度设计 |
| 8 | **不改 `llm_run_logs` 结构** | 留痕已经记了 `error_code` / `latency_ms`，够排查 |

### 2.3 与上游的兼容约束

| 约束 | 内容 |
|---|---|
| 存量配置 | `disable_thinking` 默认 0 → **存量行为逐字节不变**（DeepSeek 等非推理模型本来就没思维链） |
| 连通性测试 | `POST /llm-providers/{id}/test` 也走同一个 provider → 开关对测试同样生效 |
| 前端表单 | 编辑时开关要能回显；`is_default` 等既有字段不动 |

---

## 3. 业务语义裁决

### 3.1 裁决点 ①：开关的默认值（**二次裁决：接口层默认关闭思维链**）

| 方案 | 默认 | 优点 | 缺点 |
|---|---|---|---|
| A（初版，已废弃） | `ProviderCreate.disable_thinking = False` | 存量行为不变；DeepSeek / 通义千问用户无感 | 推理模型用户**需手工打开**，第一次用还会踩 60 秒超时；且**前端默认关思维链、直连 API 却落 0**，同一动作两条路径结果相反 |
| **B（最终采纳）** | **`ProviderCreate.disable_thinking = True`** | 新建配置默认就是「能跑的结构化抽取配置」；与前端表单默认值一致，无漂移 | 若把同一配置复用于「需要思维链」的问答场景，要手工打开 |
| C | 按模型名自动判断（名字含 `M3`/`R1`/`thinking` 就自动关） | 零配置 | **隐式魔法**，模型改名就失效；不可解释 |

**最终裁决（2026-12-02 二次裁决）：取 B——接口层默认 `True`（新建默认关闭思维链）。**

理由：本系统 4 个业务模块做的都是**结构化 JSON 抽取**，思维链在这里只会烧掉超时预算；
普通模型（`deepseek-chat` / `gpt-4o`）在映射表里匹配不到，
`disable_thinking=True` 对它们**不注入任何参数**，零副作用。
更关键的是：前端新建时本就默认「思维链关闭」（提交 `disable_thinking=true`），
接口层若仍默认 `False`，就会出现「**同一动作、两条路径、结果相反**」的漂移。

> **DB 列默认值保持 `0` 不动**（红线）：
> `llm_providers.disable_thinking` 的列默认值属于**存量行语义**，
> 改它需要新迁移并改变既有数据的含义。新建路径由服务层显式写入 `0/1`，
> 因此「新建默认关闭思维链」由接口层保证，不依赖列默认值。
>
> **存量配置零影响**：已存在的配置仍是 `0`（思维链开启），请求体逐字节不变。
>
> **前端表单默认值**（`DEFAULT_VALUES.thinking_enabled = false`）与接口层一致：
> 两处都表达「新建即关闭思维链」，不存在前后端漂移。

### 3.2 裁决点 ②：参数怎么注入（**本 spec 直接定**）

`thinking` 不是 OpenAI 标准参数，**硬编码发给所有供应商会 400**。
但本项目只有一种 provider 类型（`openai_compat`），而「OpenAI 兼容」阵营里
**推理模型与非推理模型对「关思维链」的参数名不统一**：

| 模型族 | 关闭思维链的参数 |
|---|---|
| MiniMax（M2/M3/M1…） | `thinking: {"type": "disabled"}` |
| DeepSeek-V3.2 / Qwen3（`enable_thinking`） | `enable_thinking: false` |
| Qwen3（`thinking`） | `thinking: {"type": "disabled"}` |
| GPT-OSS | `reasoning_effort: "none"` 或 `reasoning_effort: "low"` |

**方案对比**：

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| A | 硬编码 `thinking:{"type":"disabled"}` | 简单 | **DeepSeek / 通义千问会 400**（它们不认这个键）→ 不可接受 |
| B | 按模型名猜参数名 | 零配置 | **隐式魔法**，模型改名就失效；不可解释 |
| **C（推荐）** | **「关思维链」是配置项，注入时按模型名分派参数名；分派不到就退化为「只加 `max_tokens` 上界」** | 对已知模型族精准生效；未知模型不报错（退化为限长） | 需要维护一张模型族 → 参数名的映射表 |

**本 spec 取 C**，映射表：

| 模型名包含 | 注入 |
|---|---|
| `minimax` / `abab`（MiniMax 全系） | `thinking: {"type": "disabled"}` |
| `qwen` 且含 `3`（Qwen3） | `enable_thinking: false`（Qwen3 的 `vLLM` 口径） |
| `deepseek` 含 `r1` | `enable_thinking: false` |
| `gpt-oss` | `reasoning_effort: "none"` |
| **都不匹配** | **不注入思考参数**，只加 `max_tokens` 上界（见 §3.3） |

> **「只加 max_tokens」是兜底而非修复**：它只是防止无限输出，
> 但 3000 token 的思维链仍可能写不完 → 仍会超时。
> 所以**开关要配对使用**：模型名在映射表里 → 精准关闭；不在表里 → 退化为限长 + 可能仍超时。

### 3.3 裁决点 ③：`max_tokens` 要不要设上界（本 spec 直接定）

**要设**。理由：没有上界时，一次失控的输出就能烧掉 60 秒；
有了上界，最坏情况是「被截断 → JSON 不完整 → 报 `LLM_OUTPUT_INVALID`」——
**失败得快、错得清楚**，比「转圈 60 秒然后超时」好得多。

**但默认不设死值**：`max_tokens` 由**各调用点按任务需要**决定，
provider 层只提供一个**全局兜底上界**（防止「没设 max_tokens 的调用点」失控）。

| 层级 | 职责 |
|---|---|
| provider 层 | 导出常量 `DEFAULT_MAX_TOKENS = 8000`；**只有被显式配置/传入时才带上这个键** |
| 调用点层 | 需要更精细时，自己在 `LLMRequest.max_tokens` 里指定 |
| 配置层 | 后续 T185 由配置项把上界喂给 provider |

> **为什么 provider 层要有兜底**：`LLMRequest.max_tokens` 默认是 `None`，
> 而 `openai_compat.py` 现在**根本不传** `max_tokens` 给供应商 → 输出无上界。
> 兜底上界是「所有调用点的最后一道防线」。
>
> **但 provider 不自动套用它**——「不传就保持原样」是硬要求，
> 存量请求体必须逐字节不变。要不要用、用多少，由配置层 / 调用层**显式**决定。

---

## 4. 数据模型

| 项 | 变更 |
|---|---|
| `llm_providers` | **加 2 列**：① `disable_thinking TINYINT(1) NOT NULL DEFAULT 0`（关闭推理模型的思维链）；② `max_tokens INTEGER UNSIGNED NULL`（输出上界，NULL = 不限制） |
| 迁移 | **`0032`**，`down_revision='0031'` |
| 迁移方式 | 两条 `op.add_column`：`disable_thinking` 直接 `NOT NULL + server_default=0`（MySQL 会用默认值回填存量行，**不需要** 0028 那套「先可空再收紧」——那套是给 `alter_column` 用的）；`max_tokens` 可空、无默认 |
| 其它表 | **零变更** |

---

## 5. 后端接口

| # | 接口 | 改动 | 说明 |
|---|---|---|---|
| 1 | `GET /api/admin/llm-providers` | 响应加 `disable_thinking: bool` | 纯加法 |
| 2 | `POST /api/admin/llm-providers` | 请求加 `disable_thinking: bool = True`（**新建默认关闭思维链**，见 §3.1 方案 B） | 可选字段，不传用默认 |
| 3 | `PUT /api/admin/llm-providers/{id}` | 请求加 `disable_thinking: bool \| None = None` | `None` = 不修改 |
| 4 | `POST /api/admin/llm-providers/{id}/test` | **响应体不变**，但**行为变**：开关生效 | 连通性测试也走同一个 provider |
| 5 | 其余接口 | **零改动** | — |

**未新增 HTTP 错误码。**

---

## 6. 前端

| 文件 | 改动 |
|---|---|
| `web/src/api/index.ts` | `LlmProvider` / `LlmProviderPayload` 各加 `disable_thinking` |
| `web/src/pages/settings/LlmProviderPanel.tsx` | 表单加一个 `Switch`（`disable_thinking`，**默认不勾**），`extra` 写清「推理模型（MiniMax-M3 / DeepSeek-R1 等）做结构化抽取时建议开启，否则思维链会撑爆超时」；表格加一列展示 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单

| # | 文件 | 改什么 | 为什么 |
|---|---|---|---|
| 1 | `tests/llm/test_openai_compat.py` | **新增**用例，**零改动**既有断言 | 新增字段是纯加法，既有断言不碰 `max_tokens` / 请求体结构的地方不受影响 |

> **本期既有测试零改动**——新增字段全部有默认值，且既有断言不检查请求体全貌。

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 位置 | 是否受影响 | 为什么 |
|---|---|---|---|
| provider 请求体只有 `model` + `messages` | `tests/llm/test_openai_compat.py` | ⚠️ **可能** | 新增 `max_tokens` 兜底会进请求体 → T183 实跑核对 |
| 超时 → `LLMTimeout` | `tests/llm/test_openai_compat.py` | ❌ | 不变 |
| 401 / 403 → `LLMCallFailed` | 同上 | ❌ | 不变 |
| 配置 CRUD | `tests/llm_admin/*` | ❌ | 新字段有默认值 |
| 审计快照字段集 | `tests/llm_admin/*` | ❌ | 不加进 `_audit_snapshot`（与 `api_key` 同级的不该进审计） |

### 7.3 AC 清单

> 编号连续：AC-296 ~ AC-300（12.10 期最后一号 AC-295）。

| AC | 给定 | 当 | 则 | 对应 Task |
|---|---|---|---|---|
| **AC-296** | 一条 `disable_thinking=1` 的 MiniMax 配置 | 调 provider | 请求体含 `thinking: {"type": "disabled"}`；**不含** `max_tokens`（除非调用点显式指定） | T183 |
| **AC-297** | 一条 `disable_thinking=1` 的 **DeepSeek** 配置 | 调 provider | 请求体**不含** `thinking` 键（DeepSeek 不认），改用 DeepSeek 族对应的参数；**不报 400** | T183 |
| **AC-298** | 任何配置 | 调 provider | 调用点**或 provider 配置**显式给了 `max_tokens` → 请求体含该值；**两边都没给 → 请求体不含 `max_tokens` 键**（存量行为逐字节不变）。provider 层另导出常量 `DEFAULT_MAX_TOKENS = 8000`，供配置层 / 调用层选用，**provider 自己不自动套用** | T183 |
| **AC-299** | 一条 `disable_thinking=0` 的配置 | 调 provider | 请求体**不含**任何思维链参数（存量行为逐字节不变） | T183 |
| **AC-300** | 新建一条大模型配置 | 不传 `disable_thinking` | 落库值 = **1**（接口层默认关闭思维链）；显式传 0 则落 0；存量配置读出来仍是 `0` | T184 / T185 |

---

## 8. 非功能

| 项 | 要求 |
|---|---|
| 性能 | 关闭思维链后单次调用 60 秒 → **5.7 秒**（实测），提速约 10 倍 |
| 兼容性 | `disable_thinking=0` 时请求体与改造前**逐字节一致**（AC-299） |
| 安全 | 不在日志 / 审计 / 响应里出现任何 Key 相关内容（既有约束不变） |
| 可观测性 | 连通性测试的 `latency_ms` 能直接反映开关效果；留痕 `latency_ms` 同理 |

---

## 9. 依赖与影响

| 维度 | 影响 |
|---|---|
| 后端文件 | **0 新建 + 5 改**：`app/models/llm.py`、`app/llm/openai_compat.py`、`app/llm_admin/schemas.py`、`app/llm_admin/provider_service.py`、`app/llm_admin/router.py` |
| 迁移 | **1 新建**：`migrations/versions/0032_disable_thinking.py` |
| 前端文件 | **2 改**：`web/src/api/index.ts`、`web/src/pages/settings/LlmProviderPanel.tsx` |
| 测试文件 | **1 新建**（`tests/llm_admin/test_disable_thinking.py`）+ `tests/llm/test_openai_compat.py` 增补 |
| 表结构 | **加 1 列**（本期唯一的表结构变更） |

---

## 10. 风险与规避

| # | 风险 | 表现 | 规避 |
|---|---|---|---|
| 1 | **关闭思维链降低模型质量** | 某些任务需要推理（写理由、判歧义）时质量下降 | 开关**由用户按配置决定**，默认只在**新建**时开启；存量配置行为不变，用户可随时关回去 |
| 2 | **模型族映射表漏了新模型** | 未知模型退化为「只加 max_tokens」→ 仍可能超时 | 退化解法已在 §3.2 写明；`max_tokens` 兜底至少让失败更快、错误更清楚 |
| 3 | **供应商拒绝未知参数返回 400** | 关闭思维链后调用直接失败 | §3.2 的分派表只对**已知族**注入；不匹配时**不注入任何思考参数**（AC-297） |
| 4 | **加了 `max_tokens` 后输出被截断** | JSON 不完整 → `LLM_OUTPUT_INVALID` | 兜底上界 8000 对结构化 JSON 足够；真被截断时**错误明确**，比超时好定位 |
| 5 | **迁移在 MySQL 上失败** | `alter_column` 报「必须带 existing_type」 | 0028 期已踩过，`0032` 显式给 `existing_type=sa.TINYINT(unsigned=True)` |
| 6 | **改了 `max_tokens` 影响既有 provider 断言** | `tests/llm/` 变红 | T183 实跑核对；既有断言不检查请求体全貌时应无影响 |
| 7 | **真实模型手工联调仍失败** | 开关没打开 | 配置面板的 `extra` 文案写清「什么模型要开」；连通性测试能当场验证 |

---

## 11. 后续期（本期不做，登记备查）

| # | 事项 | 阻塞条件 |
|---|---|---|
| 1 | 按任务类型分别配置思维链（分析要思考、抽取不要） | 需要 `LLMRequest` 带任务类型 → 引擎层改造 |
| 2 | 引用图分析改**逐章 / 分块**调用（像增量分析那样） | 需要改 `link_analyze.py` 的两阶段策略 |
| 3 | 流式输出 + 前端增量渲染 | 需要 SSE / WebSocket（12.9 期已论证过取舍） |
| 4 | 思维链长度上限可配置 | 供应商差异大，需要按供应商分别测 |

---

## 12. 文档回填（收尾时做）

| 文件 | 改什么 |
|---|---|
| `PROGRESS.md` §2 / §3 / §5.x / §6 | 12.11 期条目与收尾记录 |
| `specs/验证约定.md` §1 | 后端 / e2e 条数更新 |
| `specs/12.11-thinking-disable/收官总结.md` | 新建 |
