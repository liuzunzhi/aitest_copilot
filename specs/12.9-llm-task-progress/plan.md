# 12.9 · 长耗时 AI 任务的进度反馈 · 技术方案

> 配套 `spec.md`（AC-272 ~ AC-278）与 `tasks.md`（T169 ~ T175）。
> 三件套未 Review 通过前**不写一行业务代码**。
>
> **本文 §6 有 3 个待裁决项，需要用户拍板**。本文给出方案对比与推荐，但**不替用户下结论**。

---

## 1. 【用户点名的问题】逐条回答

### 1.1 「P0 前置：给 `run_derive()` 补 `on_chapter` 回调，风险是签名变化会碰既有单测的 Mock 调用点——你要评估具体影响面。」

**结论：影响面比预想的小得多。实测评估如下。**

#### 事实核对

| 项 | 实读结果 |
|---|---|
| `app/baselines/derive.py:377` 的 `run_derive()` 签名 | 8 个**关键字参数**（全 keyword-only）：`provider` / `template` / `document_name` / `version_no` / `chapters` / `existing_brief` / `max_chars` |
| 既有调用点 | **只有 1 个**：`app/baselines/service.py:2569`（`run_document_derive()` 内） |
| 既有测试是否直接调 `app.baselines.derive.run_derive` | **没有**。`tests/baselines/test_derive.py` 走的是 **HTTP 接口**（`BASE = "/api/projects/{project_id}/baselines/derive"`），**22 条用例全部经由路由 → 服务层 → 引擎** |
| 既有测试是否用 `inspect.signature` 断言 04 期引擎签名 | **没有**。`tests/process_baselines/test_derive.py:210` 的那条断言针对的是 **10 期**的 `app/process_baselines/derive.py`（`from app.process_baselines import derive as derive_engine`，`:61`）——**不是 04 期的模块** |

#### 影响面逐条拆解

| 受影响的东西 | 是否受影响 | 原因 |
|---|---|---|
| `tests/baselines/test_derive.py` 22 条 | ❌ **零影响** | 经 HTTP 链路；引擎加的是**带默认值**的可选参数，路由不传时 `on_chapter=None` → 守卫跳过 → 行为逐字节一致 |
| `tests/process_baselines/test_derive.py:205` 的签名精确断言 | ❌ **零影响** | 断言的是 `app.process_baselines.derive.run_derive` 的 `set(params)`。**本期不改 10 期模块** → 该断言不受影响 |
| `app/baselines/service.py:2569` 的调用 | ⚠️ **要改 1 处** | 加一个 `on_chapter=...` 实参 |
| Mock 调用点 | ❌ **不存在** | 04 期引擎**没有被 mock**。`MockProvider`（`app/llm/mock.py:143`）是**模型供应商的 mock**，不是引擎的 mock——它在引擎内部被调用，引擎签名变化对它无影响 |
| `tests/process_baselines/test_derive.py:541` 的 `monkeypatch.setattr` | ❌ **零影响** | 改的是 10 期模块的某个属性 |

#### 因此 P0 的真实风险是「**零**」——但有一个必须注意的点

**必须注意**：`run_derive()` 的参数**全是 keyword-only**（签名里有 `*`）。
这意味着：

```python
# ✅ 正确：加在末尾，带默认值
def run_derive(*, provider, template, ..., max_chars=None,
               on_chapter: Callable[[ChapterProgress], None] | None = None): ...

# ❌ 错误：插在中间且无默认值 → 所有既有调用点直接 TypeError
def run_derive(*, provider, ..., on_chapter, max_chars=None): ...
```

**加在末尾 + 默认 `None`** 是唯一安全的做法。

#### 还有一个设计约束（必须守住）

**回调里绝不能碰业务 `Session`。**

`app/baselines/derive.py` 的模块 docstring 明确写着「**纯逻辑 + provider 注入**：不查默认配置、不建记录、不落库」。
10 期的 `tests/process_baselines/test_derive.py:205` 更是把「引擎签名里没有 `session`」
当成**结构化断言**来守（`assert "session" not in params`）。

**04 期应该守同一个口径**：`on_chapter` 回调**只传数据**（章节 + 计数），
**不传 session**。进度写进 `app/common/progress.py`（自己管存储），**不需要 session**。

> 这也是「进度与业务事务解耦」的**结构性保证**——不是靠自觉，是靠签名守出来的。

---

### 1.2 「P1：进度快照放哪？进程内存 dict + 新增 GET 接口，还是别的？代价（进程重启丢失、多 worker 失效）请如实写进 spec 的非功能小节。」

**结论：推荐「进程内存 dict（主）+ Redis（备）」的混合方案，但本期默认只开内存。代价已在 `spec.md` §8.2 如实登记。**

#### 三种存储的对比

| 维度 | 进程内存 dict | Redis | 业务表加列 |
|---|---|---|---|
| **写的事务** | **不进事务** ✅ | **不进事务** ✅ | ⚠️ **进业务事务**（要么读不到，要么改语义） |
| 进程重启 | ❌ 丢失 | ✅ 保留 | ✅ 保留 |
| 多 worker | ❌ 失效 | ✅ 有效 | ✅ 有效 |
| 表结构改动 | 零 | 零 | **要迁移**（撞红线） |
| 跨机器 | ❌ | ✅ | ✅ |
| 实现复杂度 | **最低**（一个模块级 dict + 锁） | 中（复用 `app/common/captcha.py:30` 的 `get_redis()` 模式） | 高（要改既有事务） |
| 与「失败整批回滚」语义的关系 | **零影响** ✅ | **零影响** ✅ | ❌ **破坏性** |

#### 推荐方案：内存为主、Redis 为可选旁路

```
app/common/progress.py
├── _snapshots: dict[str, ProgressSnapshot]   # 进程内，主存储
├── _lock = threading.Lock()                    # 保护并发写
├── start(task_id, ...)                          # 写初始快照
├── update(task_id, ...)                         # 每章更新
├── finish(task_id, status, error=...)           # 写终态
├── get(task_id) -> ProgressSnapshot | None      # 读
└── （可选）get_redis()                          # 复用 captcha.py 的模式
```

**关键设计点**：

| 点 | 理由 |
|---|---|
| **写操作加锁** | 推导在 worker 线程写、轮询在另一个 worker 线程读。CPython 的 dict 单个操作是原子的，但「读-改-写」不是。**必须用 `threading.Lock`** |
| **快照对象用不可变替换，而非原地改** | 读的时候直接拿整个快照，不需要读-改-写锁。`update()` = 加锁构造新对象 + 替换引用。**读操作无锁** |
| **Redis 写入**异步、不阻塞主流程 | Redis 写失败**不能影响推导**。用 try/except 包住，失败只记 log |
| **TTL 清理** | 快照不能无限积累。写完终态后设 TTL（如 30 分钟）或用「总数超过 N 条时淘汰最老的」 |

#### 为什么「内存为主、Redis 为可选」而不是「直接上 Redis」

1. **本期是单进程**（`scripts/run_e2e.py:96` / `start_dev.bat:64` 都没有 `--workers`），内存完全够用；
2. **Redis 会给 e2e 增加一个外部依赖**——`tests/common/test_captcha.py` 已经在真连 Redis 跑，
   但那是**专门测 Redis 的用例**；如果进度存储强依赖 Redis，
   那么**每个跑推导的后端用例都要 Redis 在线**，这会让后端测试对环境更敏感；
3. **Redis 留作接口**：把存储层抽象出来（`get` / `update` / `finish`），
   内部实现换成 Redis 只需改一个文件——**裁决项 ① 选 C 时**直接切换，不需要动调用方。

#### 代价（如实写进 `spec.md` §8.2）

| 代价 | 缓解 |
|---|---|
| 进程重启丢失 | 前端降级文案「进度已丢失，正在等待结果」；推导本身不受影响 |
| 多 worker 失效 | 当前单进程；多 worker 场景切 Redis |

---

### 1.3 「前端：三处弹窗复用同一个『进度日志窗口』组件，日志行格式建议『第 3/12 章 · 4.2 登录失败次数限制 → 抽取 1 模块 2 功能』。」

**结论：格式基本可用，但「抽取」二字建议改成「新增」——因为引擎算不出「本章抽出」，只能算「本章新增」。这是语义问题，不是措辞问题。**

#### 为什么必须改「抽取」→「新增」

`app/baselines/derive.py` 的 `_MergedTree`（`:282`）是**跨章节合并器**：

```
「同名模块 / 功能 / 功能点按名字合并，source_chapter_id 取第一次出现的章节」
```

`_fill_missing()`（`:359`）的语义是「**合并时只补空缺，不改已有值——第一次出现的内容优先**」。

所以如果第 1 章抽到了「登录模块」，第 3 章也抽到了「登录模块」：

| 用户以为 | 实际情况 |
|---|---|
| 第 3 章「抽取 1 模块 2 功能」 | 第 3 章的模型**返回了**「登录模块」（含 3 个功能），但其中 1 个模块 + 2 个功能**在第 1 章已经出现过** → **新增 0 模块 0 功能** |

**用户看到「新增 0 模块 0 功能」会以为这一章啥也没干**，但实际上这一章的模型是出了货的。
反过来写「抽取 1 模块 2 功能」又与「新增 0」的计数矛盾。

**两种解法**：

| 方案 | 实现 | 代价 |
|---|---|---|
| **A. 用「新增」语义**（推荐） | 合并前后 size 差 | 引擎改 **约 3 行**（只读 size，不改 `add()`） |
| B. 用「抽出」语义 | 逐章保留候选结构副本 | 引擎要给 `_MergedTree` 加「逐章历史」概念，**改动大、风险高** |

**推荐 A**，文案定为：

```
第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能
```

「新增」在中文里恰好也符合直觉——「这一章新增了 1 个模块」，跨章重复的不重复计数。

#### 章节标题的层级前缀**不需要前端拼**

用户给的示例 `4.2 登录失败次数限制` 里的 `4.2` 是**原始标题自带**的，
不是层级号。`app/documents/parser.py:205` 的 `_clean_heading()` 只做 `re.sub(r"\s+", " ", text).strip()`，
**保留原始编号文本**。

所以后端 `title` 字段**直接就是** `4.2 登录失败次数限制`，前端**原样显示**即可。
**不要**用 `level` 字段去拼 `1.1` / `1.2` 这样的编号——那会和原文标题里的编号重复。

> `level` 字段仍要传（`DocumentChapter.level` 里有，`app/documents/service.py:212` 的 dict 带了），
> 但**只用于前端做缩进 / 字号分级**，不参与标题拼接。

#### 三处复用的形态

| 阶段 | 做法 |
|---|---|
| **本期** | 组件 `AiProgressLog.tsx` **建好**，只在 `BaselineDeriveModal.tsx` **挂上**（04 期） |
| 后续期（10 期） | `ProcessBaselineDeriveModal.tsx` 加一个 `<AiProgressLog>`——**组件零改动** |
| 后续期（12 期） | `ChapterLinkDrawer.tsx` 加一个 `<AiProgressLog>`——**组件零改动**（但 12 期的「进度单位」要重新定义） |

**「三处复用」在代码结构上是成立的**（同一个组件、同一个 props 契约），
但**本期只有一处会真正挂上**。这一点在 `spec.md` §2.2 已明确列为红线。

---

### 1.4 「要不要做 SSE？我调研的结论是推荐轮询、不推荐 SSE……但你可能有别的判断，请给出方案对比表让我裁决。」

**结论：完全同意你的调研结论——推荐轮询。补充两点你没提到的关键事实，以及一个你没考虑到的第三选项。**

#### 完整对比表

| 维度 | **轮询（推荐）** | **SSE（`EventSource`）** | **SSE（`fetch` + `ReadableStream`）** | **WebSocket** |
|---|---|---|---|---|
| 鉴权 | ✅ 走既有 axios 拦截器，`Authorization` 头正常带 | ❌ **`EventSource` 不能自定义 header** → 只能把 token 放进 query 参数 → **凭证进 URL → 进 access log / 浏览器历史 / Referer** | ✅ 可用 `fetch` 带 header | ✅ 可带 header |
| 同步 `Session` 跨线程 | ✅ **无此问题**（每个请求独立 session，`get_db` 是依赖注入） | ❌ 有问题：SSE 是长连接，要在一个连接上多次查库 → 要么开新 session，要么跨线程共享 | 同左 | 同左 |
| 现有 worker 模型 | ✅ 无感 | ❌ 长连接占住一个 worker（默认 40 线程的 1 个） | ❌ 同左 | ❌ 同左 |
| 多 worker | ⚠️ 内存方案失效（但 Redis 可解） | ❌ **内存广播在 `--workers > 1` 时必然失效**（连接在 worker A，进度在 worker B） | ❌ 同左 | ❌ 同左（除非做 Redis pub/sub） |
| 断线重连 | ✅ 天然（下次轮询就恢复） | ⚠️ `EventSource` 会自动重连，但要处理「重连后错过的事件」 | ⚠️ 要自己写重连 | ⚠️ 要自己写重连 |
| 用户关弹窗 | ✅ 停轮询即可 | ⚠️ 要处理服务端检测到断连后的行为 | ⚠️ 同左 | ⚠️ 同左 |
| 前端复杂度 | **最低**（`setInterval` + `clearInterval`） | 中 | **高**（手写 chunk 解析、手写重连） | 高（要引新依赖） |
| 后端复杂度 | **最低**（一个普通 GET） | 中（`StreamingResponse` + 异步生成器 + 队列） | 中 | **高**（要引 `websockets` 依赖 + 生命周期管理） |
| 引入新依赖 | **无** | 无 | 无 | **有**（`websockets`） |
| 延迟 | 2 秒 | 实时 | 实时 | 实时 |
| **用户诉求是否够** | ✅ **够**（「看得见在动」，日志本就一章几秒） | 过度设计 | 过度设计 | 过度设计 |

#### 我补充的两点关键事实

**补充 1：同步 `Session` 跨线程的问题在「轮询」下**根本不存在**——这比你的调研结论更强。**

你的原话是「同步 Session 跨线程不安全」。这个判断**完全正确**，但它的影响范围要精确界定：

| 场景 | 是否有跨线程 Session 问题 |
|---|---|
| **轮询**：每次 GET 独立一个请求 → FastAPI 的 `get_db` 依赖为**每个请求新建一个 session**（`app/common/db.py:75-81`） | ❌ **无问题**。每次轮询是一个全新的独立 session |
| **SSE**：一个长连接内要反复查库 | ⚠️ **有问题**。要么每次查询开新 session（复杂），要么跨线程共享（不安全） |

**结论**：轮询不仅「代价更低」，而且**在架构上完全绕开了**这个问题。

**补充 2：SSE 在这个技术栈里还有一个「异步生成器 + 同步 Session」的隐性冲突。**

FastAPI 的 `StreamingResponse` 用的是**异步**生成器。而本项目的 DB 访问是**同步** SQLAlchemy。
在异步生成器里调同步 DB 会**阻塞事件循环**。要么用 `run_in_threadpool` 包起来
（那就在 SSE 的异步生成器里开了个线程 → 又回到「同步 Session 跨线程」的问题），
要么改成全异步 DB（推翻整个 `app/common/db.py`）。

**这条比「EventSource 不能带 header」更硬**——header 问题有 workaround（`fetch` + `ReadableStream`），
事件循环阻塞问题没有低成本 workaround。

#### 你没考虑到的第三选项：**「短轮询 + 进度落库」的组合**

其实还有一个中间态：

> **前端轮询一个「已经算好的进度列表」**——即推导**不是**同步返回，
> 而是返回一个任务 id，前端轮询任务状态。

这就是「异步任务化」。但本期**不做**（`spec.md` §2.2 第 10 条）：
它需要任务表 + 状态机 + 后台执行，是**架构级**改造，不是体验优化。

**但它值得登记**：如果未来要做「用户关掉页面也能跑」，
异步任务化是必经之路，届时进度落库是自然的一部分。

#### 裁决建议

**推荐轮询**（2 秒间隔），理由：
1. 用户诉求就是「看得见在动」，2 秒延迟完全够；
2. 轮询**完全绕开**同步 Session 跨线程问题与事件循环阻塞问题；
3. 前端零新依赖、后端零新依赖、鉴权走既有链路；
4. SSE 的实时性优势在「一章几秒」的场景下**没有实际价值**。

---

## 2. 技术方案

### 2.1 整体架构

```
┌─────────────────────────────────────────────────────────┐
│ 前端                                                     │
│                                                          │
│  BaselineDeriveModal                                      │
│    ├─ 生成 progressTaskId (crypto.randomUUID)             │
│    ├─ POST /baselines/derive  { ..., progress_task_id }    │
│    ├─ setInterval(2s) → GET /baselines/derive/progress    │
│    └─ <AiProgressLog logs={...} status={...} />          │
│           ↑                                               │
│           └─ 行格式化：aiProgress.ts（纯逻辑）              │
└─────────────────────────────────────────────────────────┘
                            │ HTTP
┌───────────────────────────▼─────────────────────────────┐
│ 后端                                                     │
│                                                          │
│  router.py  GET /baselines/derive/progress               │
│    └─ ensure_readable + 校验 project_id 归属              │
│    └─ service.get_progress(task_id, project_id)            │
│                                                          │
│  service.py  run_document_derive()                        │
│    ├─ progress.start(task_id, project_id, total=N)         │
│    ├─ derive.run_derive(..., on_chapter=_on_chapter)      │
│    │     └─ 每章 → _on_chapter(ChapterProgress)           │
│    │            └─ progress.update(task_id, ...)  ← 不碰 session│
│    └─ progress.finish(task_id, "succeeded"/"failed")      │
│                                                          │
│  derive.py  run_derive(..., on_chapter=None)  ← 纯加法      │
│                                                          │
│  common/progress.py  ← 新建                               │
│    _snapshots: dict[str, ProgressSnapshot] + Lock         │
│    （可选 Redis 旁路）                                     │
└─────────────────────────────────────────────────────────┘
```

**数据流的关键点**：进度数据**从服务层流向 `common/progress.py`，全程不经过数据库**。
业务 `Session` 只在「读进度」这条路径上被使用（而且是**只读**的独立 session）。

### 2.2 SSE vs 轮询（详见 §1.4）

**采纳：轮询。**

### 2.3 覆盖范围的复用成本评估

用户建议「先做『从文档推导基线』一条」。我**同意**，以下是复用成本评估：

| 链路 | 引擎 | 天然进度单位 | 已有 `on_chapter`？ | 接入动作 | 新增代码量 | 额外风险 |
|---|---|---|---|---|---|---|
| **04 从文档推导基线** | `app/baselines/derive.py:377` | 章 | ❌ | **补回调 + 接进度** | 引擎 ~30 行 + 服务 ~25 行 | **零** |
| 10 流程基线反推 | `app/process_baselines/derive.py:443` | 章 | ❌ | 同 04（**照抄**） | 引擎 ~30 行 + 服务 ~25 行 | 零（引擎结构同构，只是候选是「场景」） |
| 05 增量分析第一遍 | `app/incremental/engine.py:257` | 章 | ✅ **有**（`:263`） | **改回调**（`_persist` 已有，改为「落库 + 写进度」） | ~15 行 | ⚠️ **中**：`_persist`（`service.py:293`）在**业务事务内**写库。加进度写入**不能**让它进事务 → 回调里同时做两件事（一件事务内、一件事务外），**认知负担高** |
| 12 章节引用 AI 分析 | `app/incremental/link_analyze.py:548` | **无** | ❌ | **要重新定义进度** | 大 | ⚠️ **高**：整篇一次调用 or 分块并发（`max_workers=4`）。没有「逐章」这个单位 |

**结论**：

1. **04 与 10 是同构的**，先做 04 把模式定下来，10 期照抄，**边际成本极低**；
2. **05 期的难点不在引擎**（回调已有），而在「回调里既要写库（事务内）又要写进度（事务外）」——
   这是**同一个回调干两件生命周期不同的事**，容易写错。**建议单独一期**，
   且届时很可能要先裁决「flush vs commit」；
3. **12 期根本没有进度单位**，必须先定义「进度」是什么（阶段？块？百分比？）——
   **建议明确后置**。

**因此本期的覆盖范围建议：只做 04 期。** 这也是用户在需求里建议的。

### 2.4 进度展示粒度的实现方案

| 粒度 | 引擎改动 | 结论 |
|---|---|---|
| ① 「第 N/M 章」+ 标题 | **零** | — |
| ② 加上「新增 x 模块 y 功能」 | **约 3 行**（合并前后 size 差） | **推荐** |
| ③ 加上模块**名字** | 需逐章快照候选结构 | **不做** |

**② 的实现（零侵入）**：

```python
# 在 derive.py 里加两个只读 helper
def _tree_size(tree: _MergedTree) -> tuple[int, int, int]:
    """合并树的当前规模：模块数 / 功能数 / 功能点数。**只读，不改树。**"""
    modules = len(tree.modules)
    functions = sum(len(m.children) for m in tree.modules.values())
    points = sum(len(f.children) for m in tree.modules.values() for f in m.children)
    return modules, functions, points
```

```python
# run_derive 的循环里（tree.add 前后各取一次 size）
before = _tree_size(tree)
tree.add(modules, chapter_id=chapter["id"], chapter_title=chapter["title"])
after = _tree_size(tree)
new_modules = after[0] - before[0]
new_functions = after[1] - before[1]
new_points = after[2] - before[2]
```

**`_MergedTree.add()` 的函数体一个字节都不改**——合并语义（`_fill_missing` 只补空缺、
第一次出现优先）完全不动。size 差只是**读取**当前状态。

### 2.5 轮询的节流与生命周期

| 项 | 决定 | 理由 |
|---|---|---|
| 间隔 | **2000 ms** | 「一章几秒」的节奏下，2 秒足够 |
| 首次轮询时机 | **POST 发出后立刻开始**（不等 POST 返回） | 进度是**服务端产生**的，不依赖 POST 返回 |
| 停止条件 | ① 轮询拿到 `status` 是终态；② POST 返回（成功或失败）；③ 组件卸载 | 三者任一 |
| 清理 | `useEffect` 的 cleanup 里 `clearInterval` | **StrictMode 双跑必须幂等** |
| 请求失败 | 静默重试，**连续 3 次失败**才放弃 | 网络抖动不该让进度条消失 |
| 404 | 显示「进度不可用」，**停止轮询**（但 POST 继续等） | 404 意味着任务不存在或后端重启了 |
| 组件卸载后仍轮询？ | **不允许** | 会造成「关掉弹窗还在发请求」 |

**⚠ 一个必须注意的并发细节**：

前端 `POST`（推导）和 `GET`（轮询）是**两个并发请求**。后端的推导是**同步阻塞**的
（`def` 路由 → FastAPI 跑在 threadpool）。所以：

- 推导占住 **1 个** worker 线程；
- 轮询请求由 **另一个** worker 线程处理；
- FastAPI 默认 threadpool 是 **40 线程** → **不会饿死**。

**这是「推荐轮询」的一个额外理由**（SSE 会占住一个线程整整 1–2 分钟）。

### 2.6 前端组件的严格模式处理

`web/src/main.tsx:12` 有 `<StrictMode>`。React 18 StrictMode 在开发模式下会
**挂载 → 卸载 → 再挂载**（effect 跑两次）。

**因此**：

| 陷阱 | 对策 |
|---|---|
| `useEffect` 里 `setInterval` 会创建**两个**定时器 | cleanup 必须 `clearInterval`；用 `useRef` 存 timer id，cleanup 里清 |
| 轮询的 `setState` 在 effect 里被同步调用 | **不违反** `react(set-state-in-effect)`——那是「effect 函数体同步 setState」，轮询的 setState 在**异步回调**里。12.8 期 T162.5 第一版栽在这（36 → 37） |
| 自动滚动的 `useEffect` 里 setState | 用 `useRef` 直接写 `scrollTop`（**不 setState**），参考 T162.5 定稿做法 |

---

## 3. 文件清单与改动量

### 3.1 后端（5 个文件）

| 文件 | 动作 | 改动量 | 说明 |
|---|---|---|---|
| `app/common/progress.py` | **新建** | ~130 行 | 进度快照存储：`ProgressSnapshot` dataclass + 模块级 dict + `Lock` + `start/update/finish/get` + TTL 淘汰 |
| `app/baselines/derive.py` | **改** | ~+45 / −0 | 加 `ChapterProgress` dataclass、`_tree_size()` helper、`on_chapter` 参数与调用、`ChapterProgress` 构造 |
| `app/baselines/service.py` | **改** | ~+35 / −0 | `run_document_derive()` 加 `progress_task_id` 参数；构造 `on_chapter` 回调；`progress.start/update/finish` |
| `app/baselines/schemas.py` | **改** | ~+18 / −0 | `DeriveRunRequest` 加 `progress_task_id`（可选）；新增 `ProgressOut` / `ProgressLogOut` 响应模型 |
| `app/baselines/router.py` | **改** | ~+22 / −0 | 新增 `GET /{project_id}/baselines/derive/progress` 路由 |

**后端零改动清单**：

```
app/incremental/**            ❌ 零改动
app/process_baselines/**      ❌ 零改动
app/models/**                 ❌ 零改动
app/common/errors.py          ❌ 零改动
app/common/permissions.py     ❌ 零改动
app/llm/**                    ❌ 零改动
app/common/db.py              ❌ 零改动
migrations/**                 ❌ 零改动
```

### 3.2 前端（4 个文件）

| 文件 | 动作 | 改动量 | 说明 |
|---|---|---|---|
| `web/src/pages/aiProgress.ts` | **新建** | ~70 行 | **纯逻辑**：`formatProgressLine()`、`SKIP_REASON_LABEL`（两个既有常量的映射）、`isTerminalStatus()` |
| `web/src/pages/AiProgressLog.tsx` | **新建** | ~110 行 | **纯展示**：滚动窗口 + 自动滚底 + 用户上滚暂停 + 底部状态条 |
| `web/src/pages/BaselineDeriveModal.tsx` | **改** | ~+55 / −6 | 生成 taskId、随 POST 带上、轮询、渲染 `<AiProgressLog>`、替换静态提示语 |
| `web/src/api/index.ts` | **改** | ~+26 / −0 | `runBaselineDerive` 加 `progress_task_id` 可选参数；新增 `fetchDeriveProgress()`；新增类型 `DeriveProgress` / `DeriveProgressLog` |

**前端零改动清单**：

```
web/src/pages/ProcessBaselineDeriveModal.tsx   ❌ 零改动（10 期，后续期）
web/src/pages/ChapterLinkDrawer.tsx             ❌ 零改动（12 期，后续期）
web/src/pages/ProjectBaselineTree.tsx           ❌ 零改动
web/src/pages/BaselineDeriveDrawer.tsx          ❌ 零改动
web/package.json                                ❌ 零改动（不引入 vitest / 新依赖）
```

### 3.3 测试（3 个文件）

| 文件 | 动作 | 说明 |
|---|---|---|
| `tests/baselines/test_derive.py` | **改（只加不改）** | 新增 ~8 条（AC-272 / AC-273 / AC-274） |
| `tests/baselines/test_progress_api.py` | **新建** | ~7 条（AC-275 / AC-276） |
| `tests/e2e/test_derive_progress_ui.py` | **新建** | ~3 条（AC-277 / AC-278） |

**合计后端新增 ~15 条**，e2e 新增 ~3 条。

### 3.4 总量估算

| 层 | 文件数 | 行数 |
|---|---|---|
| 后端 | 5（1 新 + 4 改） | ~250 |
| 前端 | 4（2 新 + 2 改） | ~260 |
| 测试 | 3（1 新 + 2 改） | ~400 |
| **合计** | **12** | **~910** |

---

## 4. 红线（零改动清单）

> 每条都必须能被一条命令或一个断言证明。写不出验证方式的红线就是口号。

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | **表结构零改动** | `git diff --stat migrations/ app/models/` **输出为空** |
| 2 | **迁移 head 仍为 `0030`** | `.\.venv\Scripts\python.exe -m alembic heads` → `0030 (head)` |
| 3 | **「推导失败整批回滚」语义零变化** | `git diff -U0 app/baselines/service.py` 的**删除行逐行确认**：`_mark_derive_failed` 的 `session.commit()` 仍在、`session.commit()` 的位置仍在 `:2621` 附近、**没有任何位置新增 `commit`**（除进度存储内部，**进度存储不碰业务 session**） |
| 4 | **05 期判定逻辑与错误码零改动** | `git diff --stat app/incremental/` **输出为空** |
| 5 | **10 期判定逻辑零改动** | `git diff --stat app/process_baselines/` **输出为空** |
| 6 | **既有错误码零改动** | `git diff --stat app/common/errors.py` **输出为空**；`git diff app/common/errors.py | Select-String "^\+"` 为空 |
| 7 | **既有测试零改动** | `git diff tests/` **只应出现新建文件** + `tests/baselines/test_derive.py` 的改动**只有新增函数**（`git diff -U0 tests/baselines/test_derive.py` 的**删除行为 0**） |
| 8 | **既有接口响应体逐字节不变** | `POST /baselines/derive` 的响应模型 `DeriveDetailOut` **未改**（`git diff app/baselines/schemas.py` 中 `DeriveDetailOut` 零改动）；既有 e2e 三处 `_derive_and_adopt()` **全绿** |
| 9 | **`run_derive()` 的 `on_chapter` 有默认值 `None`** | 新增用例断言 `inspect.signature(run_derive).parameters["on_chapter"].default is None` |
| 10 | **引擎签名里没有 `session`** | 新增用例断言 `"session" not in inspect.signature(run_derive).parameters`（照抄 10 期 `tests/process_baselines/test_derive.py:211` 的口径） |
| 11 | **引擎的合并语义零改动** | `git diff -U0 app/baselines/derive.py` 中 `_MergedTree.add` 与 `_fill_missing` **删除行为 0** |
| 12 | **零新增错误码** | `git diff app/common/errors.py` 为空；新接口只用既有的 `NOT_PROJECT_MEMBER` |
| 13 | **零新增依赖** | `git diff web/package.json pyproject.toml` **输出为空** |
| 14 | **e2e 不依赖 antd 内部类名、不爬 DOM** | `git diff tests/e2e/` 中**不出现** `.ant-tree-switcher` / `.ant-select-dropdown` / `locator(">` |
| 15 | **e2e testid 全部动态** | 新增 testid 中的数字来自 API 返回的真实值，脚本里**无写死 id** |
| 16 | **前端只滚日志容器，绝不碰 `window`** | `git diff web/src/` 中**不出现** `scrollIntoView` / `window.scrollTo` / `document.body.scrollTop` |
| 17 | **进度不进业务表、不进审计** | `git diff --stat migrations/ app/models/` 为空；`after_data` 零改动 |
| 18 | **`doc/` 与 `.trae/` 不入库** | `git status --short` 中**不出现**这两个目录 |
| 19 | **每个 Task 的代码文件数 ≤ 5** | 见 `tasks.md` §2 每个 Task 的「产出（逐文件）」表 |
| 20 | **进度日志文案与既有 `REASON_LABEL` 字面量一致** | e2e 断言「空章节」「无结构化内容」两个词**逐字**出现 |

---

## 5. 测试计划

### 5.1 后端（pytest）

| 文件 | 用例 | AC | 覆盖 |
|---|---|---|---|
| `tests/baselines/test_derive.py`（新增） | ① 不传 `on_chapter` → 行为一致（`processed_count` / 候选与既有口径相同） | AC-272 | 默认值守卫 |
| | ② 传 `on_chapter` → 每章调用一次，参数含 `index`/`total`/`title`/`level` | AC-273 | 回调触发 |
| | ③ 空章节也触发回调（带 `skipped_reason="empty_content"`） | AC-273 | 跳过分支 |
| | ④ 无结构化内容也触发回调（带 `skipped_reason="no_structured_content"`） | AC-273 | 跳过分支 |
| | ⑤ 坏 JSON → 回调**不被调用**（失败前就抛了） | AC-272 | 失败路径 |
| | ⑥ 12 章文档 → 回调 12 次，`index` 从 1 到 12，`total` 恒为 12 | AC-274 | 序号 |
| | ⑦ 跨章同名模块 → 第二章 `new_modules == 0` | AC-274 | 增量语义 |
| | ⑧ `inspect.signature` 断言 `on_chapter` 默认 `None` 且无 `session` | AC-272 | 结构性红线 |
| `tests/baselines/test_progress_api.py`（新建） | ① 正常进度 → 200，响应体字段齐全 | AC-275 | 接口 |
| | ② 未知 `task_id` → 404 | AC-275 | 契约 |
| | ③ 非成员 → 403 `NOT_PROJECT_MEMBER` | AC-276 | 权限 |
| | ④ 成员（含访客）→ 200 | AC-276 | 权限 |
| | ⑤ 跨项目读别人的 task_id → 404（**不是** 403，避免泄露存在性） | AC-276 | 隔离 |
| | ⑥ 终态后快照仍可读（`status` 为 `succeeded`/`failed`） | AC-275 | 终态 |
| | ⑦ 失败的 task → 快照里 `error_code` / `error_message` 有值 | AC-275 | 失败态 |
| | ⑧ 进度**不落业务表**（`baseline_derives` 行数与 `stats` 零变化） | 红线 17 | 隔离 |

### 5.2 前台（Playwright e2e）

| 文件 | 用例 | AC | 覆盖 |
|---|---|---|---|
| `tests/e2e/test_derive_progress_ui.py`（新建） | ① 发起推导 → 进度窗口出现，行数 ≥ 1，底部显示「已完成 N/M 章」 | AC-277 | 组件挂载 |
| | ② 旧静态提示语**不再出现** | AC-277 | 替换彻底 |
| | ③ 新行出现 → 日志容器 `scrollTop` 变化，**页面 `window.scrollY` 不变** | AC-278 | 只滚容器 |

**e2e 的难点与对策**：推导在 e2e 环境用的是 `MockProvider`（**零延迟**），
所以「进度窗口」在真实操作里**一闪而过**，e2e 很难稳定地抓到中间态。

**对策（两条）**：

| 对策 | 说明 |
|---|---|
| **后端单元测试覆盖进度逻辑** | §5.1 的 15 条才是进度行为的主战场。e2e 只验证「组件挂上了、文案对了、滚动行为对了」 |
| **e2e 用 `page.route` 拦截 GET 进度接口** | 返回构造的进度快照 → 前端渲染出确定的行 → 断言文案与行数。`tests/e2e/test_chapter_link_review_ui.py:237` 已有 `page.route` 的先例 |

**动态 testid 要求**（`.trae/rules.md` §4）：

| testid | 断言方式 |
|---|---|
| `derive-progress-log` | `to_have_count(1)`（**不是** `to_be_visible()`） |
| `derive-progress-log-line-{index}` | `to_have_count(n)` |
| `derive-progress-status` | `to_have_count(1)` + `to_contain_text("已完成")` |

**项目 id / 文档 id 必须走 API 造数**（`tests/e2e/support.py`），**禁止写死**。

### 5.3 前端构建与 lint

```powershell
cd web; npm run build; npm run lint
```

**lint 基线**：当前 **36 warnings / 0 errors**（12.8 期收官值）。
本期**零新增 warning**（`react(only-export-components)` → 逻辑与组件分文件；
`react(set-state-in-effect)` → 轮询的 setState 在异步回调里）。

### 5.4 全量回归（收官任务 T175）

按 `.trae/rules.md` §3 第 3 条（**任务收尾必须跑全量**）：

```powershell
.\.venv\Scripts\python.exe -m pytest            # 全量后端
.\.venv\Scripts\python.exe scripts\run_e2e.py  # 全量 e2e
cd web; npm run build; npm run lint
```

---

## 6. 验证命令（可直接复制）

```powershell
# 0. 环境自检（必做）
.\.venv\Scripts\python.exe scripts\dev_check.py
.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e

# 1. 迁移 head（必须仍是 0030）
& .\.venv\Scripts\python.exe -m alembic heads

# 2. 本期定向用例
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_derive.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_progress_api.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "derive_progress"

# 3. 前端
cd web; npm run build; npm run lint

# 4. 红线 diff 复核
git diff --stat migrations/ app/models/            # 必须为空
git diff --stat app/incremental/                   # 必须为空
git diff --stat app/process_baselines/             # 必须为空
git diff --stat app/common/errors.py               # 必须为空
git diff --numstat tests/baselines/test_derive.py  # 删除列必须为 0
git diff -U0 app/baselines/derive.py | Select-String "^-|^\+" | Select-Object -First 60

# 5. 全量（收尾）
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts\run_e2e.py
```

---

## 7. 实施中可能踩的坑（预判）

| # | 坑 | 表现 | 对策 |
|---|---|---|---|
| 1 | **`on_chapter` 插在参数中间** | 所有既有调用点 `TypeError`，测试全线飘红 | 加在**末尾** + 默认 `None` |
| 2 | **回调里传了 `session`** | 破坏「引擎纯函数」结构，且与业务事务纠缠 | 回调**只传数据**；加结构性断言用例守住 |
| 3 | **改了 10 期的引擎** | `tests/process_baselines/test_derive.py:205` 的 `set(params) == {...}` 精确断言飘红 | **本期不改 10 期** |
| 4 | **`progress_task_id` 被 Pydantic 静默丢弃** | `DeriveRunRequest` 没有 `extra="allow"` → 默认 `ignore` → 后端收不到 id → 进度全丢，且**不报错** | `DeriveRunRequest` **显式加该字段**；e2e 必须覆盖（AC-275） |
| 5 | **用 `scrollIntoView` 自动滚底** | 12.8 期 T162.5 翻车重演：整页被拽回顶部、左树跟着滚走 | **只写 `container.scrollTop`**，**绝不** `scrollIntoView` |
| 6 | **用 `to_be_visible()` 断言** | 取到 0 个元素也算「可见」→ 假通过 | 一律 `to_have_count(n)` |
| 7 | **StrictMode 下两个定时器** | 轮询频率翻倍，请求量 ×2 | cleanup 里 `clearInterval`；timer id 存 `useRef` |
| 8 | **轮询不清理** | 关弹窗后还在发请求 → 后端日志噪音、e2e 干扰 | `useEffect` cleanup 必须 `clearInterval` |
| 9 | **轮询 404 判定为「任务不存在」就放弃等待** | 后端 `--reload` 重启后前端直接报错，用户以为失败 | 404 → 显示「进度不可用」但**继续等 POST** |
| 10 | **`new_modules` 语义误解** | 用户以为「这章啥也没干」 | 文案用「**新增**」；e2e 用跨章同名模块场景钉死语义 |
| 11 | **层级前缀与原文标题重复** | `1.1 引言` 变成 `1.1 1.1 引言` | **不拼层级号**，标题原样显示；`level` 只用于缩进 |
| 12 | **`_tree_size` 遍历开销** | 每章遍历整棵树 → O(chapters × nodes) | 章节数是几十量级，可接受；**但不要**在每章都重算 `points`（用增量计数）。实现时优先用增量：维护三个计数器 |
| 13 | **日志条数无上界** | 极端文档（上千章）打满内存 | **保留最近 500 条**（`spec.md` §8.1） |
| 14 | **改了后端没重启 8000** | 跑的还是旧代码，接口 404 | 12.8 期踩过；改后端必重启 |
| 15 | **`REASON_LABEL` 两份字面量不一致** | 前端日志显示「空章节」，抽屉显示「空章节」——**一样**；但若不一致，用户会看到两种说法 | e2e 断言两个词**逐字**出现（红线 20） |
| 16 | **推理线程池被占满** | 推导占 1 个 + 轮询占 1 个 → 40 线程的默认值够用；但若未来并发多，会饿死 | 本期单任务，**不做**并发限制；后续期评估 |
| 17 | **把「进度」写进 `baseline_derives.stats`** | 撞「业务表零改动」红线，且事务语义被污染 | 进度**只进** `app/common/progress.py` |

---

## 8. 待裁决项（**需要用户拍板，本文档不代替决定**）

### 8.1 裁决项 ①：进度快照的存储与「逐章提交」

**这是本期最硬的取舍。**

| 选项 | 做法 | 进度可见性 | 「失败整批回滚」语义 | 进程重启 | 多 worker | 表结构 | 实现量 |
|---|---|---|---|---|---|---|---|
| **A. 保持整批回滚 + 进程内存** | 进度写内存 dict，**完全不碰业务事务** | ✅ | ✅ **零变化** | ❌ 丢失 | ❌ 失效 | **零** | **最低** |
| **B. 改成逐章提交 + 落库** | 每章 `commit()`，进度写 `baseline_derives` 新列 | ✅ | ❌ **变了**（已提交章节会留下） | ✅ | ✅ | **要迁移** | 中（且要处理「逐章提交后失败」的清理逻辑） |
| **C. 折中：进度走独立短事务** | 业务事务**完全不动**；进度用**独立连接 / 独立表**写 | ✅ | ✅ **零变化** | ✅ | ✅ | 零（Redis）或要迁移（独立表） | 中 |

**技术事实补充**（供裁决参考）：

1. **选项 B 会连带影响既有业务行为**：`run_document_derive()` 目前在推导成功后
   **一次性**写候选表（`_persist_candidates`，`service.py:2588`）。改成逐章提交后，
   **候选表也要逐章写**——否则进度提交了但候选还没写，语义更乱。
   这意味着选项 B 的改动面**远大于**「加个 progress 字段」。
2. **选项 C 的两种实现**：
   - **C1（Redis）**：进度写 Redis，**不碰任何数据库事务**。改动最小，语义最干净。
     本机已有 Redis（`aitest-redis` 容器，端口 6380，`.env` 已配 `REDIS_URL`）。
   - **C2（独立表 + 独立 session）**：要加表 + 加迁移，**撞「本期零迁移」红线**。
3. **选项 A 的最大风险**是「进程重启 / 多 worker」——但**本项目当前是单进程 uvicorn**
   （`scripts/run_e2e.py:96`、`start_dev.bat:64` 都没有 `--workers`），
   这个风险**在当前部署形态下不会发生**。

**我的推荐**：**选项 A**，理由：

- 本期是「体验改善期」，不是「架构改造期」；
- 选项 B 触碰的是用户明确点名「不能顺手改」的**业务语义**；
- 选项 A 的代价（重启丢失、多 worker 失效）在**当前单进程部署下不会发生**，
  且前端已有明确降级路径；
- 如果将来要支持多 worker，**把 `app/common/progress.py` 的存储实现换成 Redis 即可**
  （本期把存储层抽象好），**不需要返工业务层**。

**但如果用户看重「多 worker / 重启不丢」**，**选项 C1（Redis）** 是我的第二选择——
它同样**不碰业务事务**，代价只是多一个 Redis 依赖（且 e2e 已经在真连 Redis 跑）。

### 8.2 裁决项 ②：覆盖哪几条链路

| 选项 | 范围 | 理由 | 风险 |
|---|---|---|---|
| **A. 只做 04 期**（**推荐**） | 从文档推导基线 | 用户「最常遇到、最痛」的那条；且是唯一「补回调即可、不碰既有事务」的 | 无 |
| B. 04 + 10 期 | 加流程基线反推 | 与 04 同构，照抄即可 | 无（但本期变大） |
| C. 04 + 10 + 05 | 加增量分析 | 05 的「回调已有但 flush 不 commit」需要额外设计 | **中**：回调里同时干「事务内写库」+「事务外写进度」两件事 |
| D. 四条全上 | 加章节引用 AI 分析 | — | **高**：12 期**没有天然进度单位**，要重新定义「进度」是什么 |

**我的推荐**：**选项 A**。
理由：① 04 期跑通后，10 期是**照抄**；② 05 期的难点不在引擎而在事务边界，
和裁决项 ① 是同一个问题；③ 12 期要重新定义进度语义，是**独立的设计问题**。
把三条一起做会让本期变成大杂烩，违反细颗粒度红线。

### 8.3 裁决项 ③：进度展示粒度

| 选项 | 行格式 | 引擎改动 | 信息量 |
|---|---|---|---|
| A. 只到「第 N/M 章」 | `第 3/12 章 · 4.2 登录失败次数限制` | **零** | 低 |
| **B. 加「新增 x 模块 y 功能」**（**推荐**） | `第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能` | **~3 行**（合并前后 size 差） | 中 |
| C. 加模块**名字** | `第 3/12 章 · 4.2 登录失败次数限制 → 登录模块（扫码登录、密码登录）` | 需逐章快照候选结构 | 高 |

**我的推荐**：**选项 B**。

理由：
- 用户在需求里写的示例是「`第 3/12 章 · 4.2 登录失败次数限制 → 抽取 1 模块 2 功能`」——
  **用户想要的就是 B**；
- B 的引擎改动约 3 行且**不触碰 `_MergedTree` 的合并语义**（只读 size）；
- C 要给引擎加「逐章历史快照」概念，改动大、风险高，
  而名字信息带来的增量价值不足以抵消复杂度上升。

**但 B 的文案必须用「新增」而不是「抽出」**（§1.3 已论证）。
若用户坚持「抽出」二字，则需要改为选项 C 的实现方式。

---

## 9. 实施顺序建议

```
T169  引擎补 on_chapter（纯加法）           ─┐
T170  服务层接进度 + 进度存储模块             ├─ 可并行（T170 依赖 T169 的类型）
T171  进度读接口                             ─┘
T172  前端进度组件（AiProgressLog + aiProgress）
T173  推导弹窗接入轮询
T174  e2e 前台核对
T175  收尾（全量回归 + 红线复核 + 文档回填）
```

**每个 Task 完成后停下汇报，等用户确认**（`specs/验证约定.md` §2.6）。
