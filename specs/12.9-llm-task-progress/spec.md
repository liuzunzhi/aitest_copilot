# 12.9 · 长耗时 AI 任务的进度反馈 · 规格

> 对齐需求：用户 2026-12-01 提出「从文档推导基线 / 增量分析 / 流程基线反推都是同步长耗时请求，
> 前端只能干等 1–2 分钟，静态提示语无法缓解焦虑，用户很可能误以为死机，
> 希望改造为能看到实时进度——正在解析第几章、抽出了哪个模块」。
> 上游依赖：04-baseline（文档推导）、05-incremental-analysis（第一遍）、10-process-baseline（反推）。
> 本文是待 review 的规格，**未写任何业务代码**。评审通过后才拆任务落地。
>
> **配套**：`plan.md`（技术裁决 + 待裁决项）、`tasks.md`（T169 ~ T175 任务拆分）。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | 把「从文档推导基线」这一条链路的同步长请求，改造成**可观测的进度反馈**：后端在推导过程中按章推进进度快照，前端弹窗下方开一个**进度日志窗口**（滚动显示「第 N/M 章 · 章节标题 → 抽取 x 模块 y 功能」），替代现在的静态提示语 |
| **后端接口改不改** | **要改**：① `app/baselines/derive.py` 的 `run_derive()` 加 `on_chapter` 回调（**纯加法，默认 `None`**）；② 新增 `GET /api/projects/{pid}/baselines/derive/progress` 读接口；③ 新增 `app/common/progress.py` 进度存储（进程内存 + Redis 双写）。**零表结构、零迁移、零业务判定逻辑改动、零既有错误码改动** |
| **表结构改不改** | **不改**。迁移 head 保持 **`0030`**，本期**零迁移文件** |
| **既有事务边界动不动** | **不动**。`run_document_derive()` 整次推导仍是**一个事务**，commit 仍在最后（`service.py:2621`）。本期**不做逐章提交**，因此**「推导失败整批回滚」语义零变化** |
| **AC 编号** | **AC-272 ~ AC-278**（12.8 期最后一号是 AC-271，必须连续） |
| **任务号** | **T169 ~ T175**（12.8 期收尾是 T168） |
| **迁移号** | **无**（`alembic heads` 仍为 `0030`） |
| **本期覆盖几条链路** | **只做 1 条**：「从文档推导基线」（04 期）。增量分析 / 流程基线反推 / 章节引用 AI 分析**后续期做**（见 §2.2） |
| **需用户拍板** | **3 个待裁决项**（见 `plan.md` §6）：① 事务语义取舍；② 覆盖范围；③ 进度展示粒度 |

---

## 1. 背景与问题

### 1.1 静态提示语的三处重复

用户点名的三处提示语，实读确认**行号全部准确**：

| 文件:行号 | 文案 | 宿主 UI |
|---|---|---|
| `web/src/pages/BaselineDeriveModal.tsx:164` | `正在调用模型分析文档，可能需要 1–2 分钟…` | Modal（从文档推导基线） |
| `web/src/pages/ProcessBaselineDeriveModal.tsx:314` | `正在调用模型分析文档，可能需要 1–2 分钟…` | Modal（流程基线反推） |
| `web/src/pages/ChapterLinkDrawer.tsx:293` | `正在调用模型分析章节引用关系，可能需要 1–2 分钟…` | Drawer（章节引用 AI 分析） |

三处**文案完全同质**（前两处一字不差），没有任何「现在到哪一步」的信息。
用户的原话是「**用户很可能误以为死机**」——这是真实的体验缺陷，不是锦上添花。

### 1.2 后端三条链路都是同步阻塞

实读确认（用户盘点**全部准确**）：

| 事实 | 位置 | 实读结论 |
|---|---|---|
| `LLMProvider.chat(req)` 是**同步阻塞** `def` | `app/llm/provider.py:43` | ✅ 准确。`Protocol` 里的同步方法，`OpenAICompatProvider` 与 `MockProvider`（`app/llm/mock.py:158`）都是同步实现 |
| 文档推导**已经是逐章串行调模型** | `app/baselines/derive.py:398` 的 `for chapter in flat:` | ✅ 准确。`flatten_chapters()`（`:88`）前序展平后逐章调用 `provider.chat()` |
| 但推导**没有** `on_chapter` 回调 | 对比 `app/incremental/engine.py:263`、`app/test_points/engine.py:295` | ✅ 准确。`app/baselines/derive.py:377` 的 `run_derive()` 签名里**没有** `on_chapter` |
| 增量分析有 `on_chapter=_persist`，但只 `session.flush()` | `app/incremental/service.py:293-311` | ✅ 准确。`session.flush()` 在 `:310`，**没有** `commit()` |
| 整次分析**一个事务**，commit 在最后 | `app/incremental/service.py:288` / `:351` / `:400` | ✅ 准确（比用户描述多一处：失败路径 `:351` 也会 commit，**成功的 commit 在 `:400`**） |
| 测试点分析同样有 `on_chapter` 模式 | `app/test_points/engine.py:295` | ✅ 准确 |

### 1.3 真正的拦路虎是「事务边界」，不是「流式传输」

用户的判断**完全正确**，这是本期最关键的技术认知：

> `flush()` 不是 `commit()`。整次分析从头到尾一个事务，commit 在最后。
> 所以即使给表加一个 `progress` 字段，轮询接口也读不到任何进度。

**实测复核**（本机 MySQL 8.x，InnoDB）：

```
@@global.transaction_isolation = REPEATABLE-READ
```

在 REPEATABLE-READ 下，另一个连接（轮询接口的请求会话）**读不到**未提交事务里写入的行。
所以「给 `baseline_derives` 加一列 `progress`，每章 update 一次」这条看似最直观的路线，
**在本期是走不通的**——除非把整次推导拆成逐章提交，那会直接动「失败整批回滚」语义。

### 1.4 但「进度」本身并不需要落库

关键区分：**业务数据**需要「失败整批回滚」，**进度**不需要。

进度是**过程性、只读、事后即弃**的信息：

- 推导成功 → 进度没有价值（前端直接拿最终结果）；
- 推导失败 → 进度只用于「让用户看到卡在哪一章」，**不需要可追溯、不需要审计、不需要跨进程**。

把它塞进业务表并绑定同一个事务，等于**用一个只读观测需求去换一个破坏性事务语义**——
本末倒置。**进度必须有独立的生命周期**：独立的存储、独立的事务、独立于业务回滚。

### 1.5 「用户关掉弹窗后后端是否继续跑」——现状已经是「继续跑」

前端三个宿主**当前就已经锁死弹窗**，用户**关不掉**：

| 位置 | 锁定方式 |
|---|---|
| `BaselineDeriveModal.tsx:109-115` | `confirmLoading={loading}` + `maskClosable={!loading}` + `closable={!loading}` |
| `ProcessBaselineDeriveModal.tsx:246-252` | 同上 |
| `ChapterLinkDrawer.tsx:282` | `ConfigProvider componentDisabled={analyzing}` |

即：**当前架构下「关弹窗后端是否继续跑」根本不是问题——用户关不掉**。
本期若引入轮询，**必须保持这个既有行为**（不改成可关闭），否则会引入一个新的语义问题
（后端继续跑但前端已不再接收进度 → 用户以为失败了又重跑一次 → 重复消耗模型额度）。

---

## 2. 范围

### 2.1 本期做

| # | 事项 | 落点 | 说明 |
|---|---|---|---|
| 1 | 推导引擎补 `on_chapter` 回调 | `app/baselines/derive.py` | **纯加法**：`on_chapter: Callable[[ChapterResult], None] \| None = None`，默认 `None` 时行为与今天**逐字节一致**。对齐 `incremental/engine.py:263` / `test_points/engine.py:295` 的既有范式 |
| 2 | 进度快照存储 | `app/common/progress.py`（**新建**） | 进程内存 dict（主）+ Redis（备，用于多 worker 场景）。**零表结构、零迁移** |
| 3 | 进度读接口 | `GET /api/projects/{pid}/baselines/derive/progress` | 成员可读（`ensure_readable`），非成员 403。**零新错误码** |
| 4 | 进度日志窗口组件 | `web/src/pages/AiProgressLog.tsx`（**新建**） | 三处复用。滚动窗口 + 自动滚底 + 终态行 |
| 5 | 推导弹窗接入进度窗口 | `web/src/pages/BaselineDeriveModal.tsx` | 替换静态提示语；**保持弹窗锁死语义不变** |
| 6 | 进度日志格式统一 | `web/src/pages/aiProgress.ts`（**新建**） | 纯逻辑：`第 3/12 章 · 4.2 登录失败次数限制 → 抽取 1 模块 2 功能` |
| 7 | e2e 前台核对 | `tests/e2e/test_derive_progress_ui.py`（**新建**） | 动态 testid，截图落 `.screenshots/T169~T175/` |

### 2.2 本期不做（红线，违反即返工）

| # | 不做什么 | 为什么不做 |
|---|---|---|
| 1 | **不改「推导失败整批回滚」语义** | 这是用户明确要求「需要拍板、不能顺手改」的项。详见 `plan.md` §6 待裁决项 ① |
| 2 | **不改表结构、不加迁移** | 进度是过程性信息，落库的收益远小于它对事务语义的破坏。迁移 head 保持 `0030` |
| 3 | **不覆盖增量分析（05 期）** | 05 期的 `on_chapter=_persist` 已经**逐章 `flush()`**，看起来「只差一个 commit」——但那恰恰是要动的事务语义。本期先在 04 期验证整条链路跑通，成本更低、风险更小。复用成本评估见 `plan.md` §2.3 |
| 4 | **不覆盖流程基线反推（10 期）** | 10 期 `app/process_baselines/derive.py:443` 是**另一个** `run_derive()`（同名不同模块），引擎结构相似但候选语义不同（场景 vs 三级结构）。本期做完 04 期后，它的接入是**照抄**而非重新设计 |
| 5 | **不覆盖章节引用 AI 分析（12 期）** | `app/incremental/link_analyze.py:548` 的 `analyze()` 是**两阶段**结构：整篇一次调用，或分块并发（`ThreadPoolExecutor(max_workers=4)`）+ 全局目录比对。**它没有「逐章」这个天然进度单位**——要接进度得先定义「进度」是什么（块？阶段？），是另一个设计问题 |
| 6 | **不做 SSE / WebSocket** | `plan.md` §2.2 有完整对比表。核心：同步 `Session` 跨线程不安全、`EventSource` 不能带 `Authorization` 头（凭证只能进 query 参数 → 进日志）、多 worker 下内存广播失效 |
| 7 | **不做「用户可关闭弹窗后端继续跑」** | 现状就是锁死（§1.5）。本期**保持**这个语义，不引入新问题 |
| 8 | **不引入前端单测框架** | `web/package.json` 只有 `dev/build/lint/preview`。**不引入 vitest** |
| 9 | **不改 05 期 / 04 期 / 10 期的既有判定逻辑与错误码** | 红线。`app/incremental/`、`app/process_baselines/`、`app/common/errors.py` 本期**零改动**（除非用户在裁决项 ① 选 B） |
| 10 | **不做异步任务队列 / 后台任务** | 需要 Celery/RQ/arq 一类的基础设施 + 任务表 + 状态机。本期目标是「看得见进度」，不是「不阻塞请求」。异步化是后续期的事 |
| 11 | **不改造 04 期推导的接口返回结构** | `POST /baselines/derive` 的响应体**逐字节不变**。进度是**旁路观测**，不污染主链路契约 |

### 2.3 与上游的兼容约束

| 约束 | 内容 |
|---|---|
| 04 期引擎纯函数性 | `run_derive()` 的签名里**没有 `session`**（10 期的 `tests/process_baselines/test_derive.py:205` 用 `inspect.signature` 结构化断言了这一点，04 期同口径）。补 `on_chapter` **不引入 `session`**——回调只传「已处理完的章节 + 本章产出」，不传会话 |
| 04 期服务层事务边界 | `run_document_derive()`（`app/baselines/service.py:2508`）整次推导一个事务，commit 在 `:2621`。**本期不动** |
| 04 期失败语义 | 坏 JSON → `LLMOutputInvalid` 向上抛 → `_mark_derive_failed()`（`:2426`）→ `session.commit()`。**本期不动** |
| 既有 e2e 断言 | `tests/e2e/test_baseline_detail_ui.py:186` / `test_baselines_ui.py:540` / `test_baseline_ui_polish_ui.py:271` 三处 `_derive_and_adopt()` 都**直调 API** 推导，不走前端。**前端弹窗改造不影响它们** |
| 10 期引擎签名断言 | `tests/process_baselines/test_derive.py:214-223` 用 `set(params) == {...}` 精确断言了 10 期 `run_derive()` 的参数集合。**本期若改 10 期引擎，这条会红**——本期不改 10 期，零影响 |

---

## 3. 业务语义裁决

> 用户明确要求「三个必须由我拍板的点列成待裁决项，不要自己定」。
> 因此本节只陈述**技术事实与后果**，**不代替用户下结论**。
> 完整的方案对比表与推荐见 `plan.md` §6。

### 3.1 裁决点 ①：进度快照的存储与事务边界

**事实基础**（实读确认）：

| 事实 | 证据 |
|---|---|
| 04 期推导整次一个事务，commit 在最后 | `app/baselines/service.py:2621`（成功路径唯一 commit） |
| 失败路径**也** commit（把 failed 状态落库） | `app/baselines/service.py:2435`（`_mark_derive_failed` 内） |
| 每章只 `flush()` 不 `commit()` 的模式确实存在 | `app/incremental/service.py:310` |
| 该模式下轮询读不到进度 | MySQL `REPEATABLE-READ`（本机实测）下未提交数据对其它连接不可见 |

**关键区分**（这是本期的核心洞察）：

> **业务数据**要「失败整批回滚」，**进度**不要。

进度是「过程性、只读、事后即弃」的信息。让它与业务数据共用事务边界，
是**用只读观测需求去换一个破坏性事务语义**。

**三个选项的技术后果**：

| 选项 | 进度可见性 | 「失败整批回滚」语义 | 进程重启后 | 多 worker |
|---|---|---|---|---|
| A. 保持整批回滚，进度放**进程内存** | ✅ 可见 | ✅ **零变化** | ❌ 丢失（前端显示「进度已丢失」） | ❌ 失效 |
| B. 改成**逐章提交** | ✅ 可见（落库） | ❌ **变了**（已提交章节留下） | ✅ 保留 | ✅ |
| C. 进度走**独立短事务**（独立连接 / 独立表） | ✅ 可见 | ✅ **零变化** | ✅ 保留 | ✅ |

**裁决权在用户**（`plan.md` §6.1）。

**本 spec 的默认立场**：**选项 A**（进程内存 + 零事务改动）。
理由：本期是「体验改善期」，不是「架构改造期」；选项 C 虽然技术上最优雅，
但它引入「第二条独立写路径」，与 04 期「整次一个事务」的既有设计产生**认知分裂**——
后续维护者会困惑「为什么进度能提交、业务数据不能」。

### 3.2 裁决点 ②：覆盖哪几条链路

**事实基础**：

| 链路 | 引擎 | 天然进度单位 | 引擎是否已有 `on_chapter` | 接入成本 |
|---|---|---|---|---|
| 04 从文档推导基线 | `app/baselines/derive.py:377` | **章**（`flatten_chapters` 前序展平） | ❌ 无 | **最低**（补回调即可） |
| 05 增量分析第一遍 | `app/incremental/engine.py:257` | **章** | ✅ 有（`:263`） | **中**（回调已有，但 `flush` 不 commit → 要么走 A 要么改事务） |
| 10 流程基线反推 | `app/process_baselines/derive.py:443` | **章** | ❌ 无 | **低**（与 04 同构，照抄） |
| 12 章节引用 AI 分析 | `app/incremental/link_analyze.py:548` | **无天然单位**（整篇一次 or 分块并发） | ❌ 无 | **高**（要重新定义进度语义） |

**裁决权在用户**（`plan.md` §6.2）。

**本 spec 的默认立场**：**只做 04 期一条**。
理由：04 期是用户「最常遇到、最痛」的那条；且它是**唯一一条「补回调即可、不碰既有事务」的**。
把 04 期跑通后，10 期是照抄，05 期是「回调已有但要碰事务」——后两者各自有独立的设计问题，
塞进同一期会让本期变成大杂烩。

### 3.3 裁决点 ③：进度展示粒度

**事实基础**：

「本章抽出了哪些模块」这个信息，04 期引擎**已经算出来了**——`tree.add(modules, ...)`（`derive.py:427`）把本章抽出的模块合并进 `_MergedTree`。但：

- `tree.add()` 是**合并**语义：同名模块跨章只留一条，`_fill_missing()`（`:359`）只补空缺；
- 因此「本章**新增**了几个模块」≠「本章抽出了几个模块」——第 3 章抽到的「登录」模块
  如果第 1 章已经抽过，**本章是 0 新增**；
- 而 `_MergedTree` **不记录每章的贡献**——它只有合并后的最终态。

**三个粒度**：

| 粒度 | 信息量 | 引擎改动 | 用户能看到什么 |
|---|---|---|---|
| ① 只到「第 N/M 章」+ 章节标题 | 低 | **零** | 「正在解析第 3 章：4.2 登录失败次数限制」 |
| ② 加上「本章**新增**几个模块/功能」 | 中 | `_MergedTree` 加一个「本章前后的 size 差」计数（**约 3 行**） | 「第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能」 |
| ③ 加上「本章抽出的模块**名字**」 | 高 | 需要**逐章快照**候选结构（`_MergedTree` 要按章留副本） | 「第 3/12 章 · 4.2 登录失败次数限制 → 登录模块（扫码登录、密码登录）」 |

**裁决权在用户**（`plan.md` §6.3）。

**本 spec 的默认立场**：**粒度 ②**。
理由：粒度 ② 的「新增计数」可以用**合并前后 size 差**算出来，引擎改动约 3 行，
**不触碰 `_MergedTree` 的合并语义**（这是 04 期的核心逻辑，改它风险高）。
粒度 ③ 需要保留逐章副本，等于给引擎加一整套「历史快照」概念，收益（名字），
不足以抵消复杂度上升。

---

## 4. 数据模型

### 4.1 表结构

**本期零变更。迁移 head 保持 `0030`。**

理由（详见 §3.1）：进度落库必须绑定独立事务，否则要么读不到（选项 B 的必然结果），
要么破坏业务回滚语义。**进度不进业务表**。

### 4.2 进度快照的数据结构（进程内存 / Redis 值，非表）

```python
@dataclass
class ProgressSnapshot:
    """一次长耗时任务的进度快照。**只读观测，不是业务数据。**"""

    task_id: str              # 任务唯一标识（本期是 derive 的进度键）
    task_type: str            # 本期固定 "baseline_derive"
    project_id: int           # 用于权限校验与隔离
    status: str               # "running" | "succeeded" | "failed"
    total: int                # 总章节数
    completed: int            # 已完成章节数
    current_chapter_title: str | None   # 当前/最近一章的标题
    logs: list[dict]          # 每章一行：{index, total, title, level, new_modules, new_functions, new_points, skipped_reason}
    error_code: str | None
    error_message: str | None
    started_at: str | None    # ISO8601
    finished_at: str | None
```

**字段说明**：

| 字段 | 语义 | 依赖裁决项 ③ |
|---|---|---|
| `completed` / `total` | 「第 N/M 章」——**粒度 ① 必需** | ① |
| `current_chapter_title` | 章节标题（含层级号前缀）——**粒度 ① 必需** | ① |
| `logs[].new_modules` 等 | 本章**新增**的模块/功能/功能点数——**粒度 ② 必需** | ② |
| `logs[].title` | 章节标题的**快照**（进度行要按顺序展示，不能只留最新） | ① |

**`logs` 的长度上界**：一个文档的章节数（`documents.list_chapters` 取回的章节树展平后）
在实践中是几十到几百量级。每条日志约 100 字节 → 上界约 30 KB。
**需要设上界**（如保留最近 500 条）防止极端文档把内存打满。这条**与裁决项 ③ 无关**，
无论选哪个粒度都要做。

---

## 5. 后端接口

### 5.1 接口清单

| # | 接口 | 方法 | 改动 | 权限 | 状态码 |
|---|---|---|---|---|---|
| 1 | `GET /api/projects/{project_id}/baselines/derive/progress` | GET | **新增** | 成员可读（`ensure_readable`） | 200 / 403（非成员）/ 404（无此任务） |
| 2 | `POST /api/projects/{project_id}/baselines/derive` | POST | **不改**（响应体逐字节不变） | 项目管理员 | 201 |

**接口 1 的响应结构**：

```json
{
  "task_id": "derive-7-1718...",
  "task_type": "baseline_derive",
  "status": "running",
  "total": 12,
  "completed": 3,
  "current_chapter_title": "4.2 登录失败次数限制",
  "logs": [
    {
      "index": 1,
      "total": 12,
      "title": "1.1 引言",
      "level": 2,
      "new_modules": 1,
      "new_functions": 2,
      "new_points": 3,
      "skipped_reason": null
    }
  ],
  "error_code": null,
  "error_message": null,
  "started_at": "2026-12-01T10:00:00.000",
  "finished_at": null
}
```

**设计要点**：

| 要点 | 理由 |
|---|---|
| **不带任务 id 的查询返回 404** | 没有 id 就不知道查哪个任务。**不是**返回空快照 |
| **任务 id 由前端生成**（`crypto.randomUUID()`） | 前端发起推导时生成，**写进请求体**；后端用它做进度键。**零新增后端 id 生成逻辑** |
| 响应**不含** `project_id` | 项目 id 已在路径里，重复返回是冗余 |
| 进度**不含**候选内容 | 进度是观测，不是数据。候选走既有的 `GET /baselines/derive/{id}` |
| **路由必须声明在** `/{project_id}/baselines/derive/{derive_id}` **之前** | **实测**：FastAPI 按声明顺序匹配路径。若 `progress` 排在 `{derive_id}` 之后，`progress` 会被 `int` 类型的路径参数先匹配 → 返回 **422 `int_parsing`**，既不是 404、也永远拿不到进度 |

### 5.2 `DeriveRunRequest` 的改动

**⚠ 这是一个必须显式说明的破坏性改动**：

`app/baselines/schemas.py:355` 的 `DeriveRunRequest` 目前是：

```python
class DeriveRunRequest(BaseModel):
    document_id: int
    document_version_id: int
    template_id: int
```

**它没有 `extra="allow"`**（`schemas.py` 里只有 `ModuleUpdate` / `FunctionCreate` /
`FunctionUpdate` / `FeaturePointCreate` / `FeaturePointUpdate` 这 5 个写模型配了
`model_config = ConfigDict(extra="allow")`）。

Pydantic 默认 `extra="ignore"` → **多传 `progress_task_id` 会被静默丢弃**。
所以本期必须**显式加这个字段**（`progress_task_id: str | None = None`）。

**为什么不用 query 参数**：`DeriveRunRequest` 是**入参模型**，加一个可选字段是**纯加法**，
不破坏任何既有调用方（既有 e2e 直调 API 的三处 `_derive_and_adopt()` 不传这个字段即可）。

**为什么不用 header**：header 语义不清晰，且 e2e / 调试时不好带。

**为什么不用「后端自己生成 id 返回给前端」**：那样需要**两次 HTTP 往返**才能开始轮询
（先 POST 拿 id，再 GET 查进度）——前端在第一次 POST 期间是**完全黑盒**的。
前端先生成 id 并随请求带上，**一次往返就开始轮询**，这是最快的路径。

### 5.3 引擎签名改动（`app/baselines/derive.py`）

```python
def run_derive(
    *,
    provider: LLMProvider,
    template: PromptTemplate,
    document_name: str,
    version_no: int,
    chapters: list[dict],
    existing_brief: str,
    max_chars: int | None = None,
    on_chapter: Callable[[ChapterProgress], None] | None = None,   # ← 新增
) -> DeriveResult:
```

**性质**：**纯加法 + 默认 `None`**。不传时**行为逐字节一致**（`if on_chapter is not None:` 守卫）。

**新增的数据类**（同文件，`@dataclass`）：

```python
@dataclass
class ChapterProgress:
    """单章处理完后的进度快照。**只读观测，不含业务语义。**"""
    index: int          # 第几章（1-based）
    total: int          # 总章数
    title: str          # 章节标题
    level: int          # 章节层级（1-based）
    new_modules: int    # 本章**新增**的模块数
    new_functions: int  # 本章**新增**的功能数
    new_points: int     # 本章**新增**的功能点数
    skipped_reason: str | None   # 跳过原因（空章节 / 无结构化内容）
```

**关于 `new_*` 计数**（粒度 ② 的实现方式）：

`_MergedTree.add()`（`derive.py:288`）是**合并**语义。为了不改它，本期用
**合并前后的 size 差**：

```python
before = (len(tree.modules), _count_functions(tree), _count_points(tree))
tree.add(modules, chapter_id=..., chapter_title=...)
after = (len(tree.modules), _count_functions(tree), _count_points(tree))
new_modules = after[0] - before[0]
```

**这是零侵入的**——`tree.add()` 的函数体**一个字节都不改**，只是在调用前后各取一次 size。
`_MergedTree` 的合并语义（`_fill_missing` 只补空缺、第一次出现优先）**完全不动**。

**⚠ 语义说明**：这个计数是「**本章新增**」，不是「本章抽出」。
跨章同名模块只在**首次出现的章节**计数。这正是我们想要的语义
（「这一章带来了哪些新东西」），但**必须在前端文案里说清楚**——不能说「本章抽出 1 模块」，
那会与用户的直觉不符（用户看到的是「这一章列出了 5 个模块」）。
文案定稿见 §6.1。

### 5.4 服务层改动（`app/baselines/service.py`）

`run_document_derive()`（`:2508`）需要：

1. 接收 `progress_task_id`（可选）；
2. 构造 `on_chapter` 回调，把进度写进 `app/common/progress.py`；
3. 推导**开始前**写一条初始快照（`status="running"`, `completed=0`, `total=N`）；
4. 推导**成功/失败后**写终态快照（`status="succeeded"/"failed"`）。

**关键约束**：进度写入**绝不能碰业务 session**。
`app/common/progress.py` 内部自己管理存储（进程内存 dict / Redis），
**不接收、不使用业务 `Session`**。这是「进度与业务事务解耦」的**结构性保证**。

### 5.5 零改动清单（后端）

以下文件本期**一个字节都不许动**（除非用户在裁决项 ① 选 B）：

```
app/incremental/**            # 05 期判定逻辑与错误码
app/process_baselines/**      # 10 期判定逻辑
app/models/**                 # 表结构
app/common/errors.py          # 既有错误码
app/llm/**                    # LLM 协议与供应商
migrations/**                 # 迁移
```

---

## 6. 前端

### 6.1 进度日志行格式

**建议格式**（用户给的示例，经裁决项 ③ 调整）：

```
第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能
```

| 部分 | 来源 | 说明 |
|---|---|---|
| `第 3/12 章` | `index` / `total` | `index` 是**已完成**的序号 |
| `4.2 登录失败次数限制` | `title` + `level` | **层级前缀由标题自带**——文档解析器（`app/documents/parser.py`）保留原始标题文本（`第一章 引言`、`4.2 登录失败次数限制`），**不需要前端拼层级号** |
| `新增 1 模块 2 功能` | `new_modules` / `new_functions` | 粒度 ② 的产物。**「新增」而非「抽出」**——见 §5.3 的语义说明 |

**变体**（按状态分三种行样式）：

| 情形 | 行内容 | 样式 |
|---|---|---|
| 正常 | `第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能` | 默认 |
| 跳过 | `第 5/12 章 · 附录 A · 跳过（空章节）` | 灰色 / 次要 |
| 无结构化内容 | `第 5/12 章 · 附录 A · 跳过（无结构化内容）` | 灰色 / 次要 |

**跳过原因的映射**（复用 04 期既有常量，**不新造**）：

| 后端常量 | 前端文案 |
|---|---|
| `EMPTY_CHAPTER_REASON`（`derive.py:38` = `"empty_content"`） | 空章节 |
| `NO_STRUCTURE_REASON`（`derive.py:39` = `"no_structured_content"`） | 无结构化内容 |

> 这两个映射值在前端 `BaselineDeriveDrawer.tsx:36-39` 的 `REASON_LABEL` 里**已经存在**。
> 本期新建的 `aiProgress.ts` 里要**再写一份**（不同模块不能互相 import 页面级组件，
> 跨页面 import 抽屉文件是坏味道）。**两份字面量必须一致**——
> 这条要写进 e2e 断言（§7.3 AC-275）。

### 6.2 组件拆分

**`web/src/pages/AiProgressLog.tsx`**（新建，**纯展示**）：

| Props | 说明 |
|---|---|
| `logs: AiProgressLogLine[]` | 已完成的行（按顺序） |
| `status: 'running' \| 'succeeded' \| 'failed'` | 终态决定末尾是否显示结论行 |
| `total: number` | 总章数 |
| `completed: number` | 已完成章数 |
| `errorMessage?: string \| null` | 失败时的原因 |
| `testId?: string` | 动态 testid 挂载点 |

**渲染结构**：

```
┌─ 进度日志 ────────────────────────────┐
│ 第 1/12 章 · 1.1 引言 → 新增 1 模块 0 功能 │
│ 第 2/12 章 · 2.1 登录 → 新增 1 模块 2 功能 │
│ 第 3/12 章 · 4.2 登录失败次数限制 → 新增 0 模块 1 功能 │
│ ...                                   │
│ ──────────────────────────────       │
│ 已完成 3/12 章                        │  ← 底部状态条
└──────────────────────────────────────┘
```

**关键交互**：

| 要求 | 理由 |
|---|---|
| **自动滚到底** | 新行出现时把滚动容器滚到最底。**只滚这个容器，绝不碰 `window`**（12.8 期 T162.5 就是用 `scrollIntoView` 把整页拽回顶部被用户当场打回） |
| **固定高度 + `overflowY: auto`** | 12.8 期 T162.5 的定稿做法：`maxHeight` + `overflowY` 三者缺一不可 |
| **用户手动上滚后暂停自动滚动** | 否则用户想看第 2 章时会被强行拽回底部。检测「用户主动滚动了」→ 暂停自动滚动 → 用户回到底部 → 恢复 |
| 空状态显示「准备中…」 | 首次轮询可能还没有任何行 |

### 6.3 testid 清单

**全部动态拼接，数字是真实主键**（`.trae/rules.md` §4）：

| testid | 挂载位置 | 说明 |
|---|---|---|
| `derive-progress-log` | 进度日志窗口容器 | 容器是唯一的，**不需要 id 后缀** |
| `derive-progress-log-line-{index}` | 每一行日志 | `index` 是**行序号**（从 1 起），不是数据库主键——但它来自后端返回的 `index`，是真实章节序号 |
| `derive-progress-status` | 底部状态条 | 显示「已完成 N/M 章」 |
| `derive-progress-error` | 失败时的错误行 | 仅失败时渲染 |
| `process-derive-progress-log` | 10 期弹窗里的同款窗口（**本期不做**，见 §2.2） | 预留 |

**e2e 断言用 `to_have_count(n)` 而不是 `to_be_visible()`**——
12.8 期踩过两次这个坑：按 testid 取到 0 个元素时 `to_be_visible()` 也会「通过」。

### 6.4 三个宿主的接入方式

| 宿主 | 接入点 | 本期 |
|---|---|---|
| `BaselineDeriveModal.tsx` | 替换 `:162-166` 的静态提示语 | ✅ 本期做 |
| `ProcessBaselineDeriveModal.tsx` | 替换 `:312-316` | ❌ 后续期 |
| `ChapterLinkDrawer.tsx` | 替换 `:291-295` | ❌ 后续期 |

**「三处复用同一个组件」在 04 期落地后的形态**：
组件是共用的（`AiProgressLog.tsx`），**但只有 04 期这一处会挂上去**。
10 期和 12 期后续接入时是**纯复用**——不改组件，只在各自宿主里加一个 `<AiProgressLog>`。

**轮询生命周期**（在 `BaselineDeriveModal` 里）：

```
用户点【开始推导】
  → 生成 progressTaskId（crypto.randomUUID()）
  → POST /baselines/derive（带上 progress_task_id）
  → 轮询开始：每 2 秒 GET /baselines/derive/progress?task_id=...
  → 进度到达 completed === total 或 status 变成终态 → 停止轮询
  → POST 返回（成功）→ 关闭弹窗 → 打开推导结果抽屉
  → POST 返回（失败）→ 停止轮询 → message.error
```

**必须处理的边界**：

| 边界 | 处理 |
|---|---|
| **组件卸载 / 弹窗关闭** | `useEffect` 的清理函数里 `clearInterval`。**React 18 StrictMode 下 effect 会跑两次**（`web/src/main.tsx:12`），清理必须幂等 |
| **轮询请求失败**（网络抖动） | **不终止轮询**，静默重试；连续失败 N 次才放弃 |
| **轮询返回 404**（任务不存在 / 后端重启丢了） | 显示「进度已丢失，正在等待结果」，**停止轮询但保留 POST 的等待** |
| **POST 先返回、轮询后到** | 进度接口在推导开始前就写了初始快照，所以**不会 404**（除非后端重启） |
| **轮询与 POST 并发** | 两者是**独立请求**，后端是同步阻塞的推导请求占用一个线程，**轮询请求由 FastAPI 的其它线程处理**。见 `plan.md` §5 关于线程池的说明 |

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单

| # | 文件 | 改什么 | 为什么必须改 |
|---|---|---|---|
| 1 | `tests/baselines/test_derive.py` | **零改动** | 引擎加的是**带默认值**的可选参数，既有 22 条用例的调用方式全部不变 |
| 2 | `tests/process_baselines/test_derive.py` | **零改动** | 本期不改 10 期引擎，那条 `inspect.signature` 精确断言**不受影响** |
| 3 | `tests/e2e/test_baseline_detail_ui.py` | **零改动** | `_derive_and_adopt()` 直调 API，不传 `progress_task_id` |
| 4 | `tests/e2e/test_baselines_ui.py` | **零改动** | 同上 |
| 5 | `tests/e2e/test_baseline_ui_polish_ui.py` | **零改动** | 同上 |
| 6 | `tests/baselines/test_derive.py` | **新增**（不动既有） | 本期新行为的用例 |

**结论：既有测试零改动**（唯一可能受影响的 `tests/process_baselines/test_derive.py:205`
是 10 期的断言，本期不动 10 期 → 不受影响）。

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 位置 | 是否受影响 | 为什么 |
|---|---|---|---|
| `run_derive()` 的调用参数集合 | `tests/process_baselines/test_derive.py:214` | ❌ **不受影响** | 该断言针对 **10 期**的 `derive_engine.run_derive`（`app/process_baselines/derive.py`），本期不改那个模块 |
| 推导成功后候选落库 | `tests/baselines/test_derive.py:92` | ❌ **不受影响** | `on_chapter` 默认 `None` → 守卫跳过 → 引擎逻辑逐字节一致 |
| 坏 JSON → 整次 failed | `tests/baselines/test_derive.py:137` | ❌ **不受影响** | 失败路径不经过 `on_chapter` |
| 空章节跳过不调模型 | `tests/baselines/test_derive.py:253` | ❌ **不受影响** | 跳过分支**也会**触发 `on_chapter`（带 `skipped_reason`），但不调模型、不改 `processed_count` |
| 跨章节同名模块合并 | `tests/baselines/test_derive.py:220` | ❌ **不受影响** | `_MergedTree.add()` 函数体**零改动**，size 差只是**读取** |
| 成员不能发起推导 | `tests/baselines/test_derive.py:660` | ❌ **不受影响** | 权限判定在服务层，未动 |
| 审计 `baseline.derive.run` 落库 | `tests/baselines/test_derive.py:728` | ❌ **不受影响** | `after_data` 不变（**进度不进审计**——进度是过程性观测，审计要留的是事实结论） |
| 前端 `POST /baselines/derive` 响应体 | `tests/e2e/test_baseline_detail_ui.py:207-209` | ❌ **不受影响** | 响应体**逐字节不变**（§2.2 第 11 条） |
| 前端 `POST /baselines/derive` 请求体 | `tests/e2e/test_baselines_ui.py:552` | ❌ **不受影响** | 新字段是**可选**的，不传即默认值 |

### 7.3 AC 清单

> 编号连续：AC-272 ~ AC-278（12.8 期最后一号 AC-271）。

| AC | 给定 | 当 | 则 | 对应 Task |
|---|---|---|---|---|
| **AC-272** | 推导引擎 `run_derive()` | 被调用时**不传** `on_chapter` | 行为与本期改动前**逐字节一致**（既有 22 条 `tests/baselines/test_derive.py` 全绿，条数一条不少） | T169 |
| **AC-273** | 推导引擎 `run_derive()` | 被调用时**传**了 `on_chapter` | 回调**每章调用一次**，参数含 `index` / `total` / `title` / `level`；**空章节与无结构化内容的章节也调用**（带 `skipped_reason`）；章节序号从 1 起、总数为展平后的章节数 | T169 |
| **AC-274** | 一次 12 章的文档推导 | 服务层接入进度回调 | 进度快照的 `total == 12`；`completed` 随章节推进；`logs` 长度 == 12；**每行 `new_modules` 等于该章对合并树的实际增量**（跨章同名模块只在首次出现计数） | T170 |
| **AC-275** | 进度快照 | 被 `GET /baselines/derive/progress` 读取 | 响应体含 `task_id` / `status` / `total` / `completed` / `logs`；**跳过原因文案为「空章节」「无结构化内容」**（与 `BaselineDeriveDrawer.tsx:36-39` 的既有 `REASON_LABEL` **字面量一致**） | T171 |
| **AC-276** | 进度读接口 | 非项目成员调用 | 返回 **403** `NOT_PROJECT_MEMBER`（复用既有错误码，**零新增错误码**）；项目成员调用返回 200 | T171 |
| **AC-277** | 「从文档推导基线」弹窗 | 点【开始推导】且推导未结束 | 弹窗下方出现 `derive-progress-log` 容器；**行数随进度增长**；底部 `derive-progress-status` 显示「已完成 N/M 章」；**旧静态提示语「正在调用模型分析文档，可能需要 1–2 分钟…」不再出现** | T172 / T173 |
| **AC-278** | 进度日志窗口 | 新行出现 | 滚动容器**自动滚到底**（只滚该容器，`window.scrollY` **不变**）；用户**手动上滚后**不再被拽回底部 | T173 |

---

## 8. 非功能

### 8.1 性能

| 项 | 指标 | 依据 |
|---|---|---|
| 进度写入开销 | **每章 1 次内存写**（选 A）或 **1 次 Redis 写**（选 C） | 章节数是几十量级，开销可忽略 |
| 轮询频率 | **2 秒** | 用户诉求只是「看得见在动」。2 秒延迟与「一章几秒」的节奏匹配；更频繁是浪费 |
| 轮询请求量 | 一次 1–2 分钟的推导 = **30–60 次** GET | 可接受 |
| **日志条数上界** | **保留最近 500 条** | 防止极端文档（上千章）把内存打满 |
| 轮询的线程占用 | 每次轮询 = **1 个 FastAPI 工作线程**，约 10 ms | 见 `plan.md` §5 的线程池说明 |

### 8.2 进度存储的已知代价（**必须如实记录**）

| 代价 | 影响面 | 缓解 |
|---|---|---|
| **进程重启丢失** | 后端重启（`--reload` 触发、改配置、崩溃）→ 进度快照清空 → 轮询拿到 404 → 前端显示「进度已丢失，正在等待结果」 | ① 前端**降级文案明确**；② 用户可重新发起推导；③ **推导本身不受影响**（后端重启会中断正在跑的推导，这是既有行为） |
| **多 worker 失效** | `--workers > 1` 时，推导在 worker A、轮询可能落到 worker B → B 的内存里没有这个任务 → 404 | ① 本项目**当前是单进程 uvicorn**（`scripts/run_e2e.py:96` / `start_dev.bat:64` 都是单进程，**没有 `--workers`**）；② 若要支持多 worker，选 Redis 存储即可（**裁决项 ① 的选项 C**） |
| **不跨机器** | 同上 | 同上 |

> **这几条是本期的真实代价，不粉饰**。选项 C（Redis）能把后两条消掉，
> 但会引入「第二条写路径」的认知成本（§3.1）。

### 8.3 安全

| 项 | 措施 |
|---|---|
| 任务 id 不可枚举 | `crypto.randomUUID()`（前端生成），**不是自增 id** |
| 越权读取 | 进度接口**必须**做 `ensure_readable`（成员可读、非成员 403）+ 校验 `project_id` 归属 |
| 跨项目读取 | 进度快照存 `project_id`，读取时**必须**校验与路径里的 `project_id` 一致 |
| 日志内容 | 只存**章节标题**与**计数**，**不存章节正文、不存候选内容**（候选走既有接口，有权限控制） |
| 进度不进审计 | 进度是过程性观测，不是需要追溯的业务事实 |

### 8.4 可观测性

进度日志**只进前端**，**不写日志文件、不写数据库**。
理由：这是「给用户看的实时反馈」，不是运维数据。写文件会引入日志轮转问题，
写库会撞 §2.2 第 2 条红线。

### 8.5 兼容性

| 项 | 影响 |
|---|---|
| 旧前端 + 新后端 | 旧前端不传 `progress_task_id` → 后端**不写进度** → 旧行为**完全不变**（向后兼容） |
| 新前端 + 旧后端 | 新前端轮询会拿到 404 → 降级显示「进度不可用」→ **不阻塞推导**（推导本身照常） |
| 移动端 | 进度窗口在弹窗内，窄屏下**日志区横向不滚动**（长章节标题用 `text-overflow: ellipsis` 截断，完整标题走 `title` 属性 tooltip） |

---

## 9. 依赖与影响

### 9.1 依赖

| 依赖 | 类型 | 状态 |
|---|---|---|
| 04 期文档推导链路 | 上游 | ✅ 已落地 |
| `app/common/progress.py` | **本期新建** | — |
| `crypto.randomUUID()` | 浏览器原生 | ✅ 现代浏览器全支持，**无需 polyfill** |
| Redis（仅裁决项 ① 选 C 时） | 基础设施 | ✅ 本机已有（`aitest-redis` 容器，端口 6380），**`.env` 已配 `REDIS_URL`** |

### 9.2 影响面

| 维度 | 影响 |
|---|---|
| 后端文件 | **1 新建 + 3 改**：`app/common/progress.py`（新）、`app/baselines/derive.py`、`app/baselines/service.py`、`app/baselines/schemas.py`、`app/baselines/router.py` —— **共 5 个** |
| 前端文件 | **2 新建 + 2 改**：`web/src/pages/AiProgressLog.tsx`（新）、`web/src/pages/aiProgress.ts`（新）、`web/src/pages/BaselineDeriveModal.tsx`、`web/src/api/index.ts` —— **共 4 个** |
| 表结构 | **零变更** |
| 迁移 | **零新增** |
| 既有接口 | **零变更**（响应体与请求体都是**加可选字段**） |
| 新增错误码 | **零** |
| 新增路由 | **1 个**（`GET .../derive/progress`） |

---

## 10. 风险与规避

| # | 风险 | 表现 | 规避 |
|---|---|---|---|
| 1 | **后端改了没重启 8000 端口** | 跑的还是旧代码，接口 404 | 12.8 期踩过。**每改后端必重启**，`scripts/dev_check.py` 验连通性 |
| 2 | **轮询请求被推导请求饿死** | 推导是同步阻塞的，占住一个工作线程 | FastAPI 的同步 `def` 路由跑在 **threadpool**（默认 40 线程）。推导占 1 个，轮询占 1 个，**不会饿死**。见 `plan.md` §5 |
| 3 | **StrictMode 下 effect 双跑 → 两个定时器** | 轮询频率翻倍 | `useEffect` 清理函数**幂等**（`clearInterval`）+ 用 ref 存 timer id |
| 4 | **自动滚动把整页拽回顶部** | 12.8 期 T162.5 就是这么翻车的，用户当场打回 | **只滚日志容器**，**绝不 `scrollIntoView`、绝不碰 `window`** |
| 5 | **用户手动上滚被强行拽回底部** | 想看第 2 章却一直被拖走 | 检测用户主动滚动 → 暂停自动滚动 |
| 6 | **`to_be_visible()` 对 0 个元素也通过** | 12.8 期**连续踩到两次** | 一律用 `to_have_count(n)` |
| 7 | **进度存储是进程内存 → 后端重启后 404** | 前端轮询拿到 404 | 降级文案明确；**推导本身不受影响** |
| 8 | **`new_modules` 语义被误解** | 用户以为「这一章列了 5 个模块」但看到「新增 1 模块」 | 文案用「**新增**」而非「抽出」；e2e 断言用**跨章同名模块**的场景验证语义 |
| 9 | **`progress_task_id` 被 Pydantic 静默丢弃** | 后端收不到 id，进度全丢 | `DeriveRunRequest` **显式加这个字段**（§5.2）。**必须有 e2e 用例覆盖**（AC-275） |
| 10 | **oxlint `react(only-export-components)`** | 逻辑与组件混在一个文件 → warn | 逻辑放 `aiProgress.ts`（camelCase），组件放 `AiProgressLog.tsx`（PascalCase）—— **与 12.8 期 `structuredPoints.ts` 同款拆法** |
| 11 | **oxlint `react(set-state-in-effect)`** | 轮询的 `setState` 触发额外 warning | 轮询的 `setState` **在异步回调里**，不属于 effect 同步体。12.8 期 T162.5 第一版就是栽在这（36 → 37） |
| 12 | **`BaselineDeriveModal.tsx` 破 400 行阈值** | 违反 `验证约定` §4.3 | 进度逻辑**全部外提**到 `AiProgressLog.tsx` / `aiProgress.ts`，弹窗只加**少量胶水代码**。实测该文件现 169 行 |

---

## 11. 后续期（本期不做，登记备查）

| # | 事项 | 阻塞条件 |
|---|---|---|
| 1 | 10 期流程基线反推接入进度 | 本期 04 期跑通后**照抄**（`app/process_baselines/derive.py:443` 与 04 期同构） |
| 2 | 05 期增量分析接入进度 | 需先裁决「`flush` 不 `commit` 怎么办」——**与裁决项 ① 是同一个问题** |
| 3 | 12 期章节引用 AI 分析接入进度 | 需先定义「进度」是什么（整篇 vs 分块 vs 阶段）——**无天然进度单位** |
| 4 | 进度落库（可跨进程 / 可追溯） | 裁决项 ① 选 B 或 C |
| 5 | 异步任务（后端不阻塞请求） | 需要任务表 + 队列 + 状态机，是**架构级**改造 |
| 6 | SSE / WebSocket | 见 `plan.md` §2.2 对比表 |
| 7 | 进度历史回看（上次推导跑到哪了） | 需要进度落库 |

---

## 12. 文档回填（收尾时做）

| 文件 | 改什么 |
|---|---|
| `PROGRESS.md` §2 | 12.9 期勾选 + 任务号范围 |
| `PROGRESS.md` §3 | 当前冲刺任务切到 12.9 |
| `PROGRESS.md` §5.x | 12.9 期收尾记录 |
| `PROGRESS.md` §6 | 首条「长耗时 AI 任务的进度反馈」标记为已落地 / 拆解为后续项 |
| `specs/验证约定.md` §1 | 后端 / e2e 条数更新 |
| `specs/12.9-llm-task-progress/收官总结.md` | 新建（交付清单 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑） |
