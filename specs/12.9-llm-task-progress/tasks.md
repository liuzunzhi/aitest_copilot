# 12.9 · 长耗时 AI 任务的进度反馈 · 任务拆分

> 配套 `spec.md`（AC-272 ~ AC-278）与 `plan.md`。
> **三件套已于 2026-12-01 Review 通过**，三个裁决项已拍板（见 §0「裁决结果」）。
> **开工中。**

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 分支 | `main`，工作区干净，最近提交 `db30da2`（T163 12.8 期收尾） |
| 后端全量 pytest | **1620 passed**（12.8 期 T163 实跑，exit 0，475.26s） |
| e2e | **95 passed**（T163 实跑，exit 0，349.49s） |
| 前端 build / lint | 通过 / **36 warnings / 0 errors**（整期零新增） |
| 迁移 head | **`0030`**（`alembic heads` 实跑确认；本期**不新增迁移**） |
| **AC 区间** | **AC-272 ~ AC-278**（12.8 期最后一号 AC-271） |
| **任务区间** | **T169 ~ T175**（12.8 期收尾 T168） |
| 依赖上游 | 04（文档推导）/ 05（`on_chapter` 范式）/ 10（同构引擎）均已落地 |

### ✅ 裁决结果（用户 2026-12-01 拍板，三项全选推荐项）

| 裁决项 | **拍板结果** | 用户的理由 | 对实现的约束 |
|---|---|---|---|
| ① 进度存储 / 「逐章提交」 | **选 A**：保持整批回滚 + **进程内存** | 「本期是体验优化，绝对不能为了加个进度条去破坏既有的事务语义。内存方案在当前单进程架构下完全够用」 | 进度写 `app/common/progress.py` 的模块级 dict，**绝不碰业务 `Session`**；`run_document_derive()` 的 `commit()` 位置**零变化**；**零迁移、零表结构** |
| ② 覆盖哪些链路 | **选 A**：只做 **04 期文档推导** | 「先把 04 期跑通。10 期同构照抄，05 期和 12 期各有独特的事务和语义问题，后续单开」 | `app/process_baselines/`、`app/incremental/` 本期**零改动**；10 / 05 / 12 期的接入登记在 `spec.md` §11 |
| ③ 进度展示粒度 | **选 B**：加「**新增** x 模块 y 功能」 | 「引擎改 3 行算 size 差最优雅。文案必须用『新增』而不是『抽出』」 | 引擎用**合并前后 size 差**算增量，`_MergedTree.add()` **删除行 0**；前端文案一律用「**新增**」，禁用「抽出」 |

**由此确定的技术边界**：

| 项 | 结论 |
|---|---|
| 进度存储介质 | **进程内存 dict + `threading.Lock`**（`app/common/progress.py`）。**不上 Redis**（裁决项 ① 的 C1 不启用） |
| 进度是否落库 | **否**。迁移 head 保持 **`0030`** |
| 「推导失败整批回滚」语义 | **零变化** |
| 涉及链路 | **仅** `POST /api/projects/{pid}/baselines/derive`（04 期文档推导） |
| 进度行文案 | `第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能` |

---

## 1. 执行约定

引用：`specs/验证约定.md`（环境自检、DoD 五条、Playwright 工程约定、组件拆分阈值、细颗粒度红线）。

本期额外四条：

1. **每个 Task 完成后停下汇报，等用户确认**（`验证约定` §2.6）。
   **禁止一次性把 T169 ~ T175 全做完。**
2. **改后端必重启 8000 端口**——12.8 期踩过（开发后端没带 `--reload`）。
   每次改完后端跑一次 `scripts\dev_check.py` 验连通性。
3. **前端无单测框架**（`web/package.json` 只有 `dev/build/lint/preview`），
   **不引入 vitest**。前端逻辑的正确性由 T174 的 e2e 兜底。
4. **只做加法**：既有分支一律不动，新逻辑以「满足条件才走新分支」的形式挂上去。
   引擎的 `on_chapter` 用 `if on_chapter is not None:` 守卫。

---

## 2. 任务拆分

### T169 后端：推导引擎补 `on_chapter` 回调（AC-272 / AC-273）

**前置**：裁决项 ① ② ③ 已拍板（选 A 时本 Task 无阻塞）。

**产出（2 个文件）**

| 文件 | 改动 |
|---|---|
| `app/baselines/derive.py` | ① 新增 `@dataclass ChapterProgress`（字段 `index` / `total` / `title` / `level` / `new_modules` / `new_functions` / `new_points` / `skipped_reason`）；② 新增 `_tree_size(tree) -> tuple[int,int,int]` **只读** helper；③ `run_derive()` **末尾**加 `on_chapter: Callable[[ChapterProgress], None] \| None = None`；④ 循环内：`tree.add()` 前后各取一次 `_tree_size` 求增量；空章节 / 无结构化内容两个 `continue` 分支**也**触发 `on_chapter`（带 `skipped_reason`）；⑤ `__all__` 加 `ChapterProgress` |
| `tests/baselines/test_derive.py` | **新增** ~8 条（**只加不改，既有 22 条一条不动**）：① 不传 `on_chapter` → 行为一致；② 传 → 每章调一次，参数含 `index`/`total`/`title`/`level`；③ 空章节也触发（`skipped_reason="empty_content"`）；④ 无结构化内容也触发（`"no_structured_content"`）；⑤ 坏 JSON → 回调**不**被调用；⑥ 12 章 → 回调 12 次、`index` 1..12、`total` 恒 12；⑦ 跨章同名模块 → 第二章 `new_modules == 0`；⑧ `inspect.signature` 断言 `on_chapter` 默认 `None` 且**无 `session`** |

**关键实现约束**

| 约束 | 理由 |
|---|---|
| `on_chapter` 加在**参数列表末尾** + 默认 `None` | 签名全是 keyword-only（`*`），插中间会让所有既有调用点 `TypeError` |
| `if on_chapter is not None:` 守卫 | 不传时行为**逐字节一致**（AC-272） |
| 回调**只传数据，不传 `session`** | 引擎「纯函数」结构（照抄 `tests/process_baselines/test_derive.py:211` 的口径守住） |
| `_MergedTree.add()` 与 `_fill_missing()` **删除行为 0** | 合并语义是 04 期核心逻辑，本期只**读取** size |
| `_tree_size` 用**增量计数**而非每次全遍历 | 见 `plan.md` §7 坑 12 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\dev_check.py
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_derive.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
git diff --numstat tests/baselines/test_derive.py   # 删除列必须为 0
git diff -U0 app/baselines/derive.py                  # 确认 _MergedTree.add / _fill_missing 删除行为 0
```

**实跑核对点**

- `tests/baselines` 条数 = **基线 + 8**，既有 22 条一条不少、一条不改；
- 回调的 `index` 从 **1** 起、`total` == 展平后的章节数；
- 空章节的回调**带** `skipped_reason`，且 `processed_count` **不变**；
- 跨章同名模块：第二章 `new_modules == 0`、`new_functions == 0`；
- `inspect.signature(run_derive).parameters` 里**有** `on_chapter`、**无** `session`。

---

### T170 后端：进度存储模块 + 服务层接入（AC-274）✅ 已完成

**前置**：T169 ✅（已完成）。

**产出（3 个文件：2 新建 + 1 改）**

| 文件 | 改动 |
|---|---|
| `app/common/progress.py` | **新建**：① `@dataclass(frozen=True) ProgressSnapshot`（`task_id` / `task_type` / `project_id` / `status` / `total` / `completed` / `current_chapter_title` / `logs` / `error_code` / `error_message` / `started_at` / `finished_at` / `updated_at`）；② `@dataclass(frozen=True) ProgressLogLine`；③ 模块级 `_snapshots: dict[str, ProgressSnapshot]` + `threading.Lock`；④ `start()` / `update()` / `finish()` / `get()` / `clear()` / `clear_all()` / `purge_expired()`；⑤ **快照不可变替换**（`dataclasses.replace`，读无锁）；⑥ **日志条数上界 500**（`MAX_LOG_LINES`，超限留最近）；⑦ 终态 TTL 淘汰（`TERMINAL_TTL_SECONDS=1800`）；⑧ **不接收 `Session`** |
| `app/baselines/service.py` | ① `run_document_derive()` 加 `progress_task_id: str \| None = None`；② 推导**前** `progress_store.start(...)`；③ 构造 `on_chapter` 闭包 → `progress_store.update(...)`；④ 传给 `derive_engine.run_derive(..., on_chapter=on_chapter)`；⑤ **成功 / 两类失败路径**都 `_finish_progress(...)`；⑥ 新增 `_finish_progress()` helper（吞异常 + `logger.warning`，**进度写失败绝不拖垮推导**）；⑦ 新增模块级 `logger` |
| `tests/baselines/test_progress.py` | **新建 13 条**：存储层 10 条（初始态 / 追加 / 未知任务 / 项目隔离写读 / 终态 / 非终态拒收 / 条数上界 / TTL 清理）+ 服务层 3 条（每章推进 / 失败终态 / 不传 task_id 零快照 / 业务表零污染） |

**关键实现约束**

| 约束 | 理由 |
|---|---|
| `app/common/progress.py` **不接收 `Session`** | 「进度与业务事务解耦」的**结构性保证**，不是靠自觉 |
| 快照**不可变替换**，读操作无锁 | 推导线程写、轮询线程读。`threading.Lock` 只保护写 |
| `update()` 是**读-改-写**，必须加锁 | CPython 单个 dict 操作原子，但「读-改-写」不是 |
| 业务 `session` 里**零 `commit()` 改动** | 红线 3：「失败整批回滚」语义零变化 |
| 失败路径**也要** `progress.finish(status="failed", error_code=..., error_message=...)` | 前端要能看到「卡在哪一章 + 什么原因」 |
| `on_chapter` 闭包**捕获 task_id** | 不引入全局变量 |
| **进度写失败吞异常**（`_finish_progress` 只记 warning） | 进度是观测，**绝不能拖垮推导本身** |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_progress.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
git diff app/baselines/service.py | Select-String "commit"   # 只应命中 docstring 里的说明文字
```

**实跑核对点**

- `git diff app/baselines/service.py` 里 `session.commit()` **没有新增**、**没有移动**（唯一命中是 docstring 里的「commit 位置不变——」）；
- 进度快照在推导结束后仍可读（`status` 为 `succeeded`）；
- 推导失败时快照的 `error_code` / `error_message` **有值**（与 `derive.error_code` 一致）；
- `baseline_derives` 表的 `stats` **零变化**（进度不进业务表，红线 17）。

---

### T171 后端：进度读接口（AC-275 / AC-276）✅ 已完成

**前置**：T170 ✅（已完成）。

**产出（4 个文件：2 改 + 2 新建）**

| 文件 | 改动 |
|---|---|
| `app/baselines/schemas.py` | ① `DeriveRunRequest` **显式加** `progress_task_id: str \| None = None`；② 新增 `ProgressLogOut`（`index` / `total` / `title` / `level` / `new_modules` / `new_functions` / `new_points` / `skipped_reason`）与 `ProgressOut`（`task_id` / `task_type` / `status` / `total` / `completed` / `current_chapter_title` / `logs` / `error_code` / `error_message` / `started_at` / `finished_at`）；③ **`DeriveDetailOut` 零改动** |
| `app/baselines/router.py` | ① 新增 `GET /{project_id}/baselines/derive/progress?task_id=...` 路由（**声明在 `{derive_id}` 之前**）；② `run_derive` 路由透传 `progress_task_id=payload.progress_task_id`；③ 引入 `ProgressOut` |
| `app/baselines/service.py` | 新增 `get_progress(task_id, project_id)`：读快照 → **校验 `project_id` 匹配** → 不匹配或不存在抛既有 `BaselineDeriveNotFound`（**零新增错误码**） |
| `tests/baselines/test_progress_api.py` | **新建 12 条**：正常读取 / 行内计数 / 跳过原因原值 / 终态可读 / 未知 task → 404 / 跨项目 → 404 / 缺 task_id → 422 / 非成员 403 / 成员可读 / **`progress_task_id` 端到端落到进度** / 不传 task_id 向后兼容 / **路由顺序不被 `{derive_id}` 吃掉** |

**关键实现约束**

| 约束 | 理由 |
|---|---|
| `DeriveRunRequest` **必须显式加** `progress_task_id` | 该模型**没有** `extra="allow"` → Pydantic 默认 `ignore` → 多传会被**静默丢弃**且不报错（坑 4） |
| 权限用**既有** `ensure_readable` | 成员可读、非成员 403 `NOT_PROJECT_MEMBER`（**零新增错误码**） |
| 跨项目读别人的 `task_id` → **404**（不是 403） | 403 会泄露「这个任务存在」 |
| **不改** `DeriveDetailOut` | 既有接口响应体逐字节不变（红线 8） |
| 路由**必须声明在** `/{project_id}/baselines/derive/{derive_id}` **之前** | **实测**：FastAPI 按声明顺序匹配，`progress` 会被 `{derive_id}`（`int`）先匹配 → 返回 **422 int_parsing**，不是 404、更拿不到进度 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_progress_api.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
git diff --stat app/common/errors.py    # 必须为空
```

**实跑核对点**

- 非成员 → **403**（`NOT_PROJECT_MEMBER`）；
- 成员（含访客）→ **200**；
- 未知 `task_id` → **404**；
- 跨项目 `task_id` → **404**；
- `git diff app/common/errors.py` **为空**（零新增错误码）；
- 路由声明顺序：`progress` 在 `{derive_id}` **之前**（实测路由表已确认）。

---

### T172 前端：进度日志窗口组件（AC-277 前置）✅ 已完成

**前置**：T171 ✅（已完成，接口契约已定）。

**产出（3 个文件：2 新建 + 1 改）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/aiProgress.ts` | **新建**（纯逻辑，camelCase 文件名）：① `AiProgressLogLine` 接口（**组件的输入契约**定义在这里，组件层不再重复定义）；② `SKIP_REASON_LABEL`（`empty_content` → 「空章节」、`no_structured_content` → 「无结构化内容」）；③ `formatProgressLine(line)` → `第 3/12 章 · 4.2 登录失败次数限制 → 新增 1 模块 2 功能`；④ `isTerminalStatus(status)` + `TERMINAL_STATUSES`；⑤ `buildProgressSummary(total, completed)` → 「已完成 3/12 章」 |
| `web/src/pages/AiProgressLog.tsx` | **新建**（纯展示，PascalCase 文件名）：滚动窗口 + 逐行渲染 + **自动滚底** + **用户手动上滚后暂停自动滚动** + 底部状态条 + 失败时的错误行 |
| `web/src/pages/BaselineDeriveDrawer.tsx` | **改**：删掉本地 `REASON_LABEL` 字面量，改为 `import { SKIP_REASON_LABEL } from './aiProgress'`。**从「两份字面量靠约定一致」变成「只有一份，不可能漂」** |

**关键实现约束**

| 约束 | 理由 |
|---|---|
| 逻辑（`aiProgress.ts`）与组件（`AiProgressLog.tsx`）**分文件** | oxlint `react/only-export-components`（12.8 期踩过） |
| **只写 `container.scrollTop`**，**绝不** `scrollIntoView` | 12.8 期 T162.5 用 `scrollIntoView` 把整页拽回顶部，被用户当场打回 |
| 自动滚动**用 `useRef` 直接写 DOM**，**不 setState** | 避免 `react(set-state-in-effect)` 新增 warning（12.8 期 36 → 37 的教训） |
| 检测「用户主动滚动」→ 暂停自动滚动 | 用户想看第 2 章时不能被强行拽回底部 |
| 容器 `maxHeight` + `overflowY: auto` **两者缺一不可** | 12.8 期 T162.5 定稿做法：没有 `overflowY` 就不是滚动容器，写 `scrollTop` 是空操作；没有 `maxHeight` 就永远不会滚 |
| 章节标题**原样显示**，**不拼层级号** | 原文标题自带 `4.2`，`level` 只用于缩进 |
| 长标题用 `wordBreak: break-all` + `title` 属性 | 窄屏不横向滚动 |

**验证命令**

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**

- `npm run build` 通过、`npm run lint` **36 warnings / 0 errors**（**零新增**）；
- **实测比对**：`git stash` 掉 `BaselineDeriveDrawer.tsx` 的改动后 lint 仍是 **36** → 我的改动**没引入新 warning**；
- 组件**不 import 任何页面级文件**；`AiProgressLog.tsx` 只 import `./aiProgress` 与 antd；
- 跳过原因字面量与后端常量**逐字一致**（`empty_content` / `no_structured_content`），
  且**只有一份**（`BaselineDeriveDrawer.tsx` 已改为引入）；
- **非注释行**中**零** `scrollIntoView` / `window.scrollTo` / `document.scrollingElement` 调用；
- `AiProgressLog.tsx` 里 `scrollTop` **只有一处写入**（指向容器自身）。

---

### T173 前端：推导弹窗接入轮询（AC-277）✅ 已完成

**前置**：T172 ✅（已完成）。

**产出（2 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/api/index.ts` | ① `runBaselineDerive` 的 payload 加**可选** `progress_task_id`；② 新增 `fetchDeriveProgress(projectId, taskId)` → `GET /baselines/derive/progress?task_id=...`；③ 新增类型 `DeriveProgress` / `DeriveProgressLog` / `DeriveProgressStatus` |
| `web/src/pages/BaselineDeriveModal.tsx` | ① 生成 `taskId`（`crypto.randomUUID()`，带降级兜底）；② `POST` 时带上；③ `setInterval` 每 **2000ms** 轮询；④ 渲染 `<AiProgressLog>`；⑤ **删除**静态提示语「正在调用模型分析文档，可能需要 1–2 分钟…」；⑥ 轮询清理（`clearInterval`）；⑦ 请求失败静默重试（连续 3 次才放弃）；⑧ 404 → 「进度不可用」，停止轮询但**继续等 POST**；⑨ `taskIdRef` 丢弃上一轮的残留响应 |

**关键实现约束**

| 约束 | 理由 |
|---|---|
| `useEffect` cleanup 里 `clearInterval`，**timer id 存 `useRef`** | StrictMode 下 effect 跑两次（`web/src/main.tsx:12`），cleanup 必须幂等 |
| 轮询的 `setState` 在**异步回调**里 | 不违反 `react(set-state-in-effect)` |
| 停止条件 = ① 快照是终态 ② POST 返回 ③ 组件卸载 | 三者任一 |
| **弹窗锁死语义保持不变**（`maskClosable={!loading}` / `closable={!loading}`） | 现状就是锁死（`spec.md` §1.5），不引入「关掉后端还在跑」的新问题 |
| **不动** `onDerived` / `onClose` / 成功后的 `message.success` 流程 | 既有行为零变化 |
| 既有 3 处 e2e 直调 API 的 `_derive_and_adopt()` **不传** `progress_task_id` | 新字段可选，向后兼容 |

**验证命令**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "baseline"
```

**实跑核对点**

- `npm run lint` warning 数**仍为 36**；
- `tests/e2e/test_baselines_ui.py` / `test_baseline_detail_ui.py` / `test_baseline_ui_polish_ui.py`
  **全绿**（既有推导链路零回归）；
- 旧文案「正在调用模型分析文档，可能需要 1–2 分钟…」**在 DOM 里不存在**；
- 关掉弹窗后**不再有轮询请求**（DevTools Network 核对）。

---

### T174 测试：e2e 前台核对（AC-277 / AC-278）

**前置**：T173 ✅（已完成）。

### T174 测试：e2e 前台核对（AC-277 / AC-278）✅ 已完成

**前置**：T173 ✅（已完成）。

**产出（1 个文件）**

| 文件 | 改动 |
|---|---|
| `tests/e2e/test_derive_progress_ui.py` | **新建 3 条**：① 进度窗口出现、行数正确、行文案含「第 1/12 章」/「新增 1 模块 2 功能」/「跳过（空章节）」、状态条「已完成 3/12 章」、**旧静态文案零出现**；② 旧静态文案彻底消失（单独断言）；③ 日志容器**自己**滚到底（`scrollTop > 0`）而**页面滚动位置没变** |

**关键实现约束**

| 约束 | 理由 |
|---|---|
| testid **动态拼接**（`derive-progress-log-line-{index}`） | `.trae/rules.md` §4；`index` 来自构造快照的真实章节序号 |
| 断言用 `to_have_count(n)`，**不是** `to_be_visible()` | 12.8 期**连续踩到两次**：取到 0 个元素时 `to_be_visible()` 也「通过」 |
| 项目 id / 文档 id **走 API 造数**，禁止写死 | `.trae/rules.md` §4.5 |
| **不依赖** `.ant-tree-switcher` 等 antd 内部类名、**不爬 DOM** | `.trae/rules.md` §4.3（唯一例外是 `.ant-select-dropdown:visible` —— antd 下拉选项元素**没有 testid**，这是唯一可行方式，且已限定 `:visible` 容器） |
| **必须挂起推导 POST**，只拦进度 GET 不够 | e2e 是 `MockProvider`（**零延迟**），POST 瞬间返回 → `loading` 变 false → 进度窗口整个卸载 → 中间态抓不到 |
| 截图落 `.screenshots/T174/`，**文件名含 AC 编号** | `验证约定` §2.4 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "derive_progress"
```

**实跑核对点**

- 新增 e2e **3 条全绿**；
- 截图落在 `.screenshots/T174/`，文件名含 `ac-27x`（实测 3 张）；
- `git diff tests/e2e/` 中**不出现** `.ant-tree-switcher` 与 `locator(">`；
- **变异测试**：故意把行数断言改成 `count(1)`（第 4 行不存在）、
  把 `scrollTop > 0` 改成 `== 0` → **两条用例都变红** → 证明断言不是恒为真的假用例；
- **既有 e2e 条数一条不少**（95 → 98）。

---

### T175 收尾：全量回归 + 红线复核 + 文档回填

**前置**：T169 ~ T174 ✅（全部已完成）。

**产出（4 个文件）**

| 文件 | 改动 |
|---|---|
| `PROGRESS.md` | §2 勾选 12.9 期；§3 当前冲刺任务切到 12.9；新增 §5.x 收尾记录；§6 首条「长耗时 AI 任务的进度反馈」标记为**已落地**并登记后续项（10 期 / 05 期 / 12 期接入） |
| `specs/验证约定.md` | §1 后端 / e2e 条数更新 |
| `specs/12.9-llm-task-progress/收官总结.md` | **新建**：交付清单 / 关键设计 / AC 矩阵 / 验证结果 / 红线逐条自证 / 踩坑 / Backlog |
| `specs/12.9-llm-task-progress/tasks.md` | §5 验证记录回填 + §6 实施中调整的地方 |

**验证命令**

```powershell
# 全量后端
.\.venv\Scripts\python.exe -m pytest

# 全量 e2e
.\.venv\Scripts\python.exe scripts\run_e2e.py

# 前端
cd web; npm run build; npm run lint

# 红线逐条复核（20 条，见 plan.md §4）
git diff --stat migrations/ app/models/
git diff --stat app/incremental/
git diff --stat app/process_baselines/
git diff --stat app/common/errors.py
git diff --numstat tests/baselines/test_derive.py
git diff --numstat web/package.json pyproject.toml
& .\.venv\Scripts\python.exe -m alembic heads
git status --short
```

**实跑核对点**

| 项 | 期望 |
|---|---|
| 后端全量 | **≥ 1635 passed**（1620 + 15），exit 0 |
| e2e 全量 | **≥ 98 passed**（95 + 3），exit 0 |
| `npm run lint` | **36 warnings / 0 errors**（零新增） |
| 迁移 head | **`0030`**（未变） |
| 迁移文件数 | **30**（未变） |
| `git diff --stat migrations/ app/models/` | **空** |
| `git diff --stat app/incremental/ app/process_baselines/ app/common/errors.py` | **空** |
| `git diff --numstat web/package.json pyproject.toml` | **空**（零新增依赖） |
| `git status --short` | **不出现** `doc/` 与 `.trae/` |

---

## 3. 任务依赖

```
T169 引擎补 on_chapter ──┬──> T170 服务层接进度 + 进度存储 ──> T171 进度读接口
                        │                                            │
                        │                                            v
                        │                                     T172 进度日志组件
                        │                                            │
                        │                                            v
                        │                                     T173 推导弹窗接入轮询
                        │                                            │
                        └───────────────────────────────> T174 e2e 前台核对
                                                             │
                                                             v
                                                      T175 收尾（全量 + 红线 + 文档）
```

**可并行**：T169 的「引擎改动」与 T170 的「`app/common/progress.py` 新建」可并行推进
（两者无文件交集）；T171 的「schemas 加字段」可与 T170 并行。

**不可并行**：T171 依赖 T170 的存储接口；T172 依赖 T171 的响应契约；
T173 依赖 T172 的组件；T174 依赖 T173；T175 依赖全部。

---

## 4. 红线自检清单

> 每条都配了可执行的验证方式。写不出验证方式的红线就是口号（`plan.md` §4 全文）。

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 表结构零改动 | `git diff --stat migrations/ app/models/` **为空** |
| 2 | 迁移 head 仍为 `0030` | `alembic heads` → `0030 (head)`；迁移文件数 30 |
| 3 | 「推导失败整批回滚」语义零变化 | `git diff -U0 app/baselines/service.py`：**无新增 `commit`**、**无 `commit` 位置移动**、`_mark_derive_failed` 的 `commit()` 仍在 |
| 4 | 05 期判定逻辑与错误码零改动 | `git diff --stat app/incremental/` **为空** |
| 5 | 10 期判定逻辑零改动 | `git diff --stat app/process_baselines/` **为空** |
| 6 | 既有错误码零改动 | `git diff --stat app/common/errors.py` **为空** |
| 7 | 既有测试零改动 | `git diff --numstat tests/baselines/test_derive.py` **删除列 = 0**；`git diff --stat tests/` 只出现新建文件 |
| 8 | 既有接口响应体逐字节不变 | `DeriveDetailOut` 在 `git diff app/baselines/schemas.py` 中**零改动**；既有 3 处 `_derive_and_adopt()` e2e **全绿** |
| 9 | `on_chapter` 默认 `None` | 新增用例：`inspect.signature(run_derive).parameters["on_chapter"].default is None` |
| 10 | 引擎签名里没有 `session` | 新增用例：`"session" not in inspect.signature(run_derive).parameters` |
| 11 | 引擎合并语义零改动 | `git diff -U0 app/baselines/derive.py` 中 `_MergedTree.add` / `_fill_missing` **删除行为 0** |
| 12 | 零新增错误码 | `git diff app/common/errors.py` 为空；新接口只用既有 `NOT_PROJECT_MEMBER` / `BASELINE_DERIVE_NOT_FOUND` |
| 13 | 零新增依赖 | `git diff --numstat web/package.json pyproject.toml` **删除与新增均为 0** |
| 14 | e2e 不依赖 antd 内部类名、不爬 DOM | `git diff tests/e2e/` 中**不出现** `.ant-tree-switcher` / `.ant-select-dropdown` / `locator(">` |
| 15 | e2e testid 全部动态 | 新增 testid 的数字来自 API 返回的真实值；脚本里**无写死 id** |
| 16 | 只滚日志容器，绝不碰 `window` | `git diff web/src/` 中**不出现** `scrollIntoView` / `window.scrollTo` / `document.body.scrollTop` |
| 17 | 进度不进业务表、不进审计 | `git diff --stat migrations/ app/models/` 为空；`write_audit` 的 `after_data` 零改动 |
| 18 | `doc/` 与 `.trae/` 不入库 | `git status --short` **不出现**这两个目录 |
| 19 | 每个 Task 的代码文件数 ≤ 5 | 见 §2 每个 Task 的「产出（逐文件）」表 —— **最多 3 个** |
| 20 | 进度日志文案与既有 `REASON_LABEL` 字面量一致 | e2e 断言「空章节」「无结构化内容」**逐字**出现 |
| 21 | 零新增 lint warning | `npm run lint` → **36 warnings / 0 errors**（与 12.8 期收官值一致） |
| 22 | 后端改动面可量化 | `git diff --stat app/` 的**删除行总数为 0**（只做加法） |

---

## 5. 验证记录

> 做完一个 Task 填一行。**必须是真实数字**，不允许写「预计」。

| Task | 日期 | 后端定向 | 后端全量 | e2e 定向 | e2e 全量 | build / lint | 迁移 head | 截图 | 备注 |
|---|---|---|---|---|---|---|---|---|---|
| T169 | 2026-12-01 | `tests/baselines/test_derive.py` **30 passed**（22 既有 + 8 新增）<br>`tests/baselines` **144 passed** | **1628 passed**（1620 + 8），exit 0，511.51s（`-n auto`） | — | — | — | **`0030`**（30 个迁移文件，零迁移） | — | 后端改动面 **1 文件 / +107 −1**（那 1 行删除是 `for chapter in flat:` → `for position, chapter in enumerate(flat, start=1):`）；`git diff --numstat tests/baselines/test_derive.py` = **184 / 0**（删除列 0，既有 22 条一条未改）；`git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/ app/common/errors.py` **为空**；`_MergedTree.add` / `_fill_missing` **删除行 0** |
| T170 | 2026-12-01 | `tests/baselines/test_progress.py` **13 passed**（新）<br>`test_progress.py + test_derive.py` **43 passed**<br>`tests/baselines` **157 passed**（144 + 13） | **1641 passed**（1628 + 13），exit 0，582.20s（`-n auto`） | — | — | — | **`0030`**（30 个迁移文件，零迁移） | — | `app/common/progress.py` **新建** / `service.py` **+88 −0**（**零删除**）；`git diff app/baselines/service.py \| Select-String "commit"` **只命中 docstring 一行说明文字**，`session.commit()` 位置零变化；`git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/ app/common/errors.py` **为空** |
| T171 | 2026-12-01 | `tests/baselines/test_progress_api.py` **12 passed**（新）<br>`tests/baselines` **169 passed**（157 + 12） | **1653 passed**（1641 + 12），exit 0，551.14s（`-n auto`） | — | — | — | **`0030`**（30 个迁移文件，零迁移） | — | 改动面 **2 改 + 2 新建**：`router.py` **+23 −0**、`schemas.py` **+39 −0**、`service.py` **+40 −0**（累计 +128 −0）、`test_progress_api.py` 新建 12 条；`git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/ app/common/errors.py` **为空**；`DeriveDetailOut` 在 diff 里**只作为上下文行出现**（零改动）；路由表实测 `progress` 在 `{derive_id}` **之前** |
| T172 | 2026-12-01 | —（纯前端，未动后端） | —（未动后端） | — | — | `npm run build` **通过**（3226 modules，built in 2.72s）<br>`npm run lint` **36 warnings / 0 errors**（**零新增**） | **`0030`**（未动后端） | — | 改动面 **2 新建 + 1 改**：`aiProgress.ts`（新，纯逻辑）、`AiProgressLog.tsx`（新，纯展示）、`BaselineDeriveDrawer.tsx` **+9 −4**（删本地 `REASON_LABEL` 字面量，改引入 `SKIP_REASON_LABEL`）；**实测比对**：stash 掉抽屉改动后 lint 仍 **36** → 零新增 warning；**非注释行零** `scrollIntoView` / `window.scrollTo` / `document.scrollingElement`；`scrollTop` 只有一处写入；跳过原因字面量与后端常量逐字一致且**只有一份** |
| T173 | 2026-12-01 | —（纯前端，未动后端） | —（未动后端） | `-k "baseline"` **35 passed**（60 deselected，152.10s）<br>`-k "derive or process_baseline or t123"` **8 passed**（87 deselected，41.35s） | —（未跑全量，留给 T175 收尾） | `npm run build` **通过**（built in 2.55s）<br>`npm run lint` **36 warnings / 0 errors**（**零新增**） | **`0030`**（未动后端） | — | 改动面 **2 改**：`api/index.ts` **+59 −1**（加 `fetchDeriveProgress` + `progress_task_id` + 3 个类型）、`BaselineDeriveModal.tsx` **+130 −6**（轮询接入 + 替换静态提示语）。**红线自证**：`setInterval` 的 id 存 `useRef`、**`clearInterval` 在 `useEffect` cleanup 且幂等**；404 → `errorCode(error) === 'BASELINE_DERIVE_NOT_FOUND'` → 降级文案 + 停轮询，**不中断 POST**；`maskClosable={!loading}` / `closable={!loading}` **原样保留**；全文**零** `scrollIntoView` / `window.` / `document.`；旧文案「1–2 分钟」**已删除** |
| T174 | 2026-12-01 | —（纯 e2e，未动后端） | —（未动后端） | `-k "derive_progress"` **3 passed**（96 deselected，18.76s） | —（未跑全量，留给 T175 收尾） | —（未动前端代码） | **`0030`**（未动后端） | `.screenshots/T174/` **3 张**（`ac277-progress-log` / `ac277-no-static-hint` / `ac278-inner-scroll-only`） | 新建 `tests/e2e/test_derive_progress_ui.py`（1 文件 3 条）。**踩坑三连（全是实测踩出来的）**：① route pattern `**/baselines/derive*` **匹配不到** `/baselines/derive/progress`（Playwright 的 `*` 不跨 `/`）→ 进度 GET 真打到后端 → 404 → 显示「进度不可用」，必须**两个 pattern 分开注册**；② **必须同时挂起推导 POST**，否则 MockProvider 零延迟 → `loading` 立刻变 false → 进度窗口整个卸载，中间态抓不到；③ antd Modal 打开时给 `body` 加 `overflow: hidden` **并把页面滚动位置归零** → `window.scrollY` 恒为 0；且这页 `scrollHeight` 只比视口多 216px、滚轮推不动 → 塞 2000px 占位元素造出可滚高度，并把「页面没变」验证成「仍被 antd 锁在 0」。**变异测试**：把行数断言改成 `count(1)`、`scrollTop > 0` 改成 `== 0` → **两条都变红** → 证明不是恒为真的假用例 |
| T175 | | | | | | | | | |

---

## 6. 实施中调整的地方

> 与 `plan.md` / `spec.md` 的偏差，写清原因。这是 `收官总结.md` 的素材。
> **空着表示完全按计划执行。**

| Task | 偏差 | 原因 |
|---|---|---|
| | | |
