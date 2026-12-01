# 12.8 · 功能基线详情面板体验优化 · 任务拆分

> 配套 `spec.md`（AC-258 ~ AC-264）与 `plan.md`。**三件套未 Review 通过前不开工。**

---

## 0. 前置条件与基线

| 项 | 值 |
|---|---|
| 后端全量 pytest | **1616 passed**（12.7 期 T158 收官，串行） |
| e2e | **83 passed**（`scripts/run_e2e.py`） |
| 迁移 head | **`0030`**（`alembic heads` 实跑确认；本期**不新增迁移**） |
| AC 区间 | **AC-258 ~ AC-264**（12.7 最后一号 AC-257） |
| 任务区间 | **T159 ~ T163**（12.7 收尾 T158） |
| 分支 | `main` 干净，最近提交 `02539f9 style(web): 详情面板把版本提到最上、补充说明移到最后` |
| 依赖上游 | 04（追溯列）/ 12.6（详情面板）/ 12.7（三字段）均已落地 |

---

## 1. 执行约定

引用：`specs/验证约定.md`（环境自检、DoD 五条、Playwright 工程约定、组件拆分阈值）。

本期额外三条：

1. **只做加法**：既有渲染分支（`DescriptionText` / `structuredItems` / 来源四行）一律不动，
   新逻辑以「满足条件才走新分支」的形式挂上去。
2. **每个任务写完后立刻跑定向命令**，红了先看是不是踩了 `plan.md` §7 的坑，
   不要连着改多处再一起跑。
3. **前端无单测框架**（`web/package.json` 只有 `dev/build/lint/preview`），
   `structuredPoints.tsx` / `baselineSourceTrace.ts` 的正确性由 T162 的 e2e 兜底，
   **不引入 vitest**（`plan.md` §4 红线）。

---

## 2. 任务拆分

### T159 后端：功能点来源字段透出（AC-263）

**前置**：`scripts\dev_check.py` 全绿。

**产出（4 个文件）**

| 文件 | 改动 |
|---|---|
| `app/baselines/schemas.py` | `FeaturePointOut` 末尾加 `source_document_id: int \| None = None` 与 `source_method: str \| None = None` |
| `app/baselines/service.py` | `list_feature_points` 返回 dict 加 `"source_document_id"` 与 `"source_method"` 两个键（**只加不删**） |
| `app/baselines/router.py` | `create_feature_point` / `update_feature_point` 两处 `FeaturePointOut(...)` 透传两字段 |
| `tests/baselines/test_feature_point_trace.py` | **新建** 4 条：① 手工建点两字段 `None`；② 推导采纳点 `source_document_id == document.id` 且 `source_method == "baseline_reverse"`；③ 列表响应每项都含这两个键；④ PATCH 传 `source_method` → 400 `TRACE_FIELDS_READONLY` |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_feature_point_trace.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
git diff -U0 app/baselines/service.py      # 只允许 list_feature_points 那一个 hunk，删除行 0
.\.venv\Scripts\python.exe -m alembic heads # 仍为 0030
```

**实跑核对点**

- `git diff app/baselines/service.py` 的**删除行数为 0**（`git diff --numstat` 第三列）；
- `tests/baselines` 条数为 **基线 + 4**，既有条数一条不少；
- 响应里 `source_document_id` 与既有的 `source_chapter_title` 出自**同一次**采纳（值能对上）。

---

### T160 前端：三字段分点渲染（AC-258 / AC-259）

**前置**：无（与 T159 并行）。

**产出（2 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/structuredPoints.tsx` | **新建**：`parseStructuredPoints(value): string[]`（严格编号正则 + 换行拆行 + 条目 < 2 原样返回）与 `<StructuredPointList value items testId />`（序号胶囊 `#FBE3C9` / `#A8631B` / 18px 圆形 / `aria-hidden`） |
| `web/src/pages/BaselineDetailPanel.tsx` | `StructuredText` 内部改为「条目 ≥ 2 → 分点列表；否则维持现有 `Typography.Text`」，外层 testid 不变 |

**验证命令**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "baseline_structured or baseline_detail"
```

**实跑核对点**

- `tests/e2e/test_baseline_structured_ui.py` **4 条全绿**（这是「不拆分支逐字不变」的铁证）；
- `tests/e2e/test_baseline_detail_ui.py` **2 条全绿**；
- 手工在浏览器造一条带 `1. / 2. / 3.` 的 `ui_elements`，目视确认序号是浅橙圆形、与正文顶对齐；
- 造一条 `v2.0 支持邮箱登录`，确认**没有**被拆。

---

### T161 前端：来源按钮与黑气泡（AC-260 / AC-261 / AC-262）

**前置**：T159（功能点字段透出）。

**产出（4 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/baselineSourceTrace.ts` | **新建**：`formatTraceTime(iso)`（`MM-DD HH:mm`，手工拼）+ `buildSourceTooltip(entity, documentNames)`（先 `source_method` 后 `source_type`，三形态 + 无文档名降级） |
| `web/src/api/index.ts` | `BaselineFeaturePoint` 加 `source_document_id: number \| null` 与 `source_method: string \| null` |
| `web/src/pages/BaselineDetailPanel.tsx` | 标题行改 flex：`Typography.Title`（testid 不变）+ `Tooltip` + `<Button size="small" color="primary" variant="outlined" data-testid="baseline-detail-source-btn">来源</Button>`；三层 `items` 构造处传入 `documentNames` |
| `web/src/pages/ProjectBaselineTree.tsx` | `hasSourceDocument` 追加「已加载功能点」的判断（`useMemo` 仍出 `boolean`） |

**验证命令**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "baseline_detail or baseline_structured"
```

**实跑核对点**

- 手工功能 hover → 气泡恰好「手工添加」；
- 文档推导功能 hover → `由《…》文档推导生成 · MM-DD HH:mm`，**无 id、无 `#`**；
- 功能点 hover → 文档名与父功能**一致**；
- 模块 hover → `由文档推导生成 · …`（无书名号，符合 §3.5 裁决）；
- `test_baseline_detail_ui.py:266-278` 五处断言全绿（来源四行仍在）。

---

### T162 前台用例：3 条（AC-258 ~ AC-262）

**前置**：T160 + T161。

**产出（1 个文件）**

`tests/e2e/test_baseline_ui_polish_ui.py`：

| 用例 | 覆盖 | 要点 |
|---|---|---|
| `test_ac_258_259_points_rendering_ui` | AC-258 / 259 | 造 `ui_elements` = 3 行带 `1. 2. 3.` → 断言 `baseline-detail-points-ui-elements` 内 3 条、序号文本 `1/2/3`、正文不含 `1. `；再造 `constraints="v2.0 支持邮箱登录"` → 无 `baseline-detail-points-*` 且 `to_have_text` 逐字 |
| `test_ac_260_manual_source_tooltip_ui` | AC-260 | 手工功能 → `hover()` 按钮 → `.ant-tooltip:visible` 内文案 ==「手工添加」 |
| `test_ac_261_262_derived_and_incremental_tooltip_ui` | AC-261 / 262 | 走真实「上传 → 生效 → 推导 → 采纳」→ 功能与功能点气泡都含《支付需求》与 `文档推导生成`；再用 `support` 直连把某功能点 `source_method` 改 `incremental_new` → 刷新后气泡含「增量分析补充」 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline_ui_polish
```

**实跑核对点**

- 3 条新增全绿；e2e 全量 **83 → 86**；
- 三条用例**互不依赖**（各自 `api.create_project` 造数）；
- 悬浮后先 `expect(tooltip).to_be_visible()` 再取文本，**禁止固定 sleep**。

---

### T163 收尾：文档回填与全量回归（AC-264）

**前置**：T159 ~ T162 全绿。

**产出（4 个文件）**

| 文件 | 改动 |
|---|---|
| `PROGRESS.md` | §2 当前目标、§3/§4 测试条数、§5 新增 §5.19 前台核对点、§6 Backlog（模块级溯源列 / 表单分点编辑 / 来源四行收敛） |
| `specs/验证约定.md` | §1 当前状态条数（1620+ / 86+）、§5.19 新增小节（截图口径、Tooltip 懒挂载注意） |
| `specs/12.8-baseline-ui-polish/tasks.md` | 填 §5 验证记录、§6 实施中调整 |
| `specs/12.8-baseline-ui-polish/收官总结.md` | **新建**：交付清单 / 关键设计 / AC 矩阵 / 验证结果 / 红线复核 / 踩坑 / Backlog |

**验证命令**

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\run_e2e.py
cd web; npm run build; npm run lint
git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/
.\.venv\Scripts\python.exe -m alembic heads
```

**实跑核对点**

- 后端 ≥ **1620**、e2e ≥ **86**，只增不减；
- `git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/` **输出为空**；
- 既有 e2e 两个文件 `git diff` **为空**；
- head 仍 `0030`。

---

### T162.5 热修：切换节点后详情面板滚动复位（AC-265）

> 来源：用户 2026-12-01 体验时发现「反人类交互」——
> 左侧树节点多、滚到底部点节点时，右侧详情已切换，但页面滚动条还停在下面，
> 面板开头（标题、【来源】按钮、前几行字段）在视口外，**必须手动拉回顶部**才看得到。
> 用户要求「直接加到任务中并立即执行，只跑 build，不跑全量 e2e」。
>
> **⚠️ 第一版做反了，已返工**：第一版用 `scrollIntoView` 把面板拉进视口，
> 结果**整页被拽回顶部、左树一起滚走**，用户反而看不见刚点的是哪个节点。
> 用户当场打回，要求「绝对不要让整个页面滚动」。

**前置**：无（与 T162 无依赖）。

**产出（1 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/ProjectBaselineTree.tsx` | ① 右栏容器改成**面板自己的滚动容器**（`position: sticky` + `maxHeight: calc(100vh - 16px)` + `overflowY: auto` + `alignSelf: flex-start`）；② `panelRef` 挂该容器；③ `resetPanelScroll()` 只写 `panel.scrollTop = 0`，**不碰 window**；④ `Tree` 的 `onSelect` 在 `setSelected` 之后调用它 |

**关键技术判断（返工后定稿）**

| 问题 | 结论 |
|---|---|
| 滚动条到底在哪个元素上 | **先实测再改**：把所有元素的 `overflow` / `scrollHeight` 打了一遍，**没有任何内部滚动容器**——`html`（`document.scrollingElement`）是唯一滚动者，右栏 flex 容器、`baseline-detail-panel`、`.ant-card-body`、`.ant-tabs-*` 全是 `overflow: visible` |
| 那能不能「给内部 div 设 scrollTop = 0」 | **原结构下是空操作**（没有可滚动容器）。必须先**让面板成为滚动容器**，`scrollTop = 0` 才有意义 |
| 为什么**禁止** `scrollIntoView` | 它滚的是**整页**（`html`），会把左树一起滚走。用户明确要求「绝对不要让整个页面滚动」 |
| 为什么 sticky + maxHeight + overflowY 三者缺一不可 | sticky：页面向下滚时面板贴视口；maxHeight：面板比视口高时留边界，否则底部够不着；overflowY：超高内容在面板内部滚，不把整页撑长 |
| 会不会破既有 e2e | 选择器与文本断言全不受影响；唯一量坐标的 `test_ac_240_241_244_detail_panel_ui` 在页面未滚动时读 `bounding_box`，sticky 不改变自然位置，`x` 与 `y` 差均成立。**全量 e2e 回归留到 T163 统一跑** |

**验证命令**

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**（按用户要求：**不跑全量 e2e**）

- `npm run build` 通过（1.55s）；
- `npm run lint` 仍是 **36 warnings / 0 errors**（与 T159/T160/T161 基线持平）；
- 浏览器实测（14 个模块的长树）：滚到页面底部（`windowScrollY=1574`）点最后一个节点
  → `windowScrollY` **仍为 1574**、面板 `top=8` 在视口内、面板自身 `scrollTop=0`、标题切到「功能14」；
- 面板超高场景（content 799 > client 784）：面板出现**自己的**滚动条，
  切节点后 `panelScrollTop` 归零。

---

### T164 树视觉瘦身 + 防误触 + 操作收纳（AC-266 ~ AC-270）

> 来源：用户 2026-12-01 体验后提出「功能基线界面（左树）视觉大瘦身」——
> 手滑点【归档】直接执行无确认；节点上铺满文字按钮与长摘要，视觉噪音大。

**前置**：T161 / T162.5 已收（面板侧稳定）。

**产出（5 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/baselineTreeNodes.tsx` | 重写节点渲染：三级 `icon`、删 `DescriptionBrief`、功能点去来源 Tag、`⋯` `Dropdown`、节点 testid 改 `baseline-node-{type}-{id}`、菜单项 testid `baseline-op-{action}-{id}` |
| `web/src/pages/ProjectBaselineTree.tsx` | `Tree` 开 `showIcon`；归档 / 取消归档 / 删模块 / 删功能 / 删功能点 走 `AntdApp.useApp().modal.confirm` |
| `web/src/pages/baselineTree.css` | **新建**：`⋯` 默认 `opacity: 0`，`.ant-tree-treenode:hover` 与 `:focus-within` 时显形 |
| `web/src/pages/BaselineDetailPanel.tsx` | 删掉已无人使用的 `DescriptionBrief`（约 −30 行，避免死代码） |
| `web/package.json` | `dependencies` 加 `@ant-design/icons`（本地已有 6.3.4，不下载新包） |

**验证命令**

```powershell
cd web; npm run build; npm run lint
```

**实跑核对点**

- `npm run build` 通过；`npm run lint` 仍 **36 warnings / 0 errors**；
- 浏览器自测：归档弹确认、取消不生效、确认才生效；节点无文字按钮、无长文本；
  `⋯` 菜单项齐全；只读账号看不到 `⋯`；点节点页面不跳。

---

### T165 既有 e2e 适配（4 个文件 / 17 处）

**前置**：T164。

**产出（4 个文件，只改定位与交互顺序，不改断言意图）**

| 文件 | 改什么 |
|---|---|
| `tests/e2e/test_baseline_detail_ui.py` | 10 个按钮断言 → 「开 `baseline-ops-*` + 菜单项」；3 处节点点击 → `baseline-node-*` |
| `tests/e2e/test_baselines_ui.py` | 归档 / 删除 / 迁移 / 标签 全部改成「开 ⋯ → 点菜单项（→ 确认框）」 |
| `tests/e2e/test_baseline_structured_ui.py` | 4 处节点点击 + 2 处 rename |
| `tests/e2e/test_baseline_ui_polish_ui.py` | 3 处 `baseline-node-desc-function-*` |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "baseline"
```

**实跑核对点**

- 上述 4 个文件的用例全绿；
- 断言**意图不变**（AC-62/64/65/66/240~244/251~253/258~262 的语义一条不改）。

---

### T166 新增树瘦身用例（AC-266 ~ AC-270）

**前置**：T164 + T165。

**产出（1 个文件）**

`tests/e2e/test_baseline_tree_slim_ui.py`：5 条

| 用例 | 覆盖 |
|---|---|
| 归档确认（取消 / 确认） | AC-266 |
| 删除确认（取消 / 确认 + 模块非空仍走 409 口径） | AC-267 |
| 树上无长文本 + 三级有图标 | AC-268 |
| 功能点不重复挂来源 Tag（功能行仍在） | AC-269 |
| `⋯` 菜单项齐全 + 只读看不到 + 切节点不跳页 | AC-270 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline_tree_slim
```

**实跑核对点**：5 条全绿；e2e 总数在 T162 的 86 基础上只增不减。

---

## 3. 任务依赖

```
        T159 后端字段透出 ──────┐
                                ├──> T162 前台 3 条 ──> T163 收尾回归
        T160 分点渲染 ──────────┤
                                │
        T161 来源气泡 ──────────┘
        （T161 依赖 T159）

        T162.5 滚动复位热修 ── 独立，可随时插入

        T164 树瘦身实现 ──> T165 既有 e2e 适配 ──> T166 新增用例 ──> T163 收尾
```

- **T159 ∥ T160**：一个后端、一个前端，无交集，可并行；
- **T161 必须等 T159**：功能点气泡要读 `source_document_id`；
- **T161 与 T160 都改 `BaselineDetailPanel.tsx`**：并行时注意冲突，建议 T160 先落、T161 再改（同一文件的两次改动不并发）；
- **T162 必须在 T160 + T161 之后**；
- **T162.5 独立**：只改 `ProjectBaselineTree.tsx` 的 `onSelect` 与右栏容器，与其它任务无文件交集；
- **T164 → T165 → T166 串行**：树结构一变，e2e 定位就同时失效，必须按序做；
- **T163 收尾**（T164~T166 全部收口之后）。

---

## 4. 红线自检清单

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 表结构零改动 | `git diff --stat migrations/ app/models/` **输出为空** |
| 2 | 零新增迁移 | `Get-ChildItem migrations\versions | Measure-Object` 条数不变；`alembic heads` 仍为 `0030` |
| 3 | 底层业务逻辑零改动 | `git diff --numstat app/baselines/service.py` 的**删除列 = 0**；`git diff -U0 app/baselines/service.py` 只出现 `list_feature_points` 一个 hunk |
| 4 | 写入链路零改动 | `git diff -U0 app/baselines/service.py` 中不含 `_trace_kwargs` / `adopt` / `derive` 字样 |
| 5 | 05 期判定逻辑零改动 | `git diff --stat app/incremental/` **为空** |
| 6 | 10 期流程基线零改动 | `git diff --stat app/process_baselines/ web/src/pages/ProjectProcessBaselineTab.tsx` **为空** |
| 7 | 零新增错误码 | `git diff --stat app/common/errors.py` **为空** |
| 8 | 零新增路由 | `git diff app/baselines/router.py` 只出现两处 `FeaturePointOut(...)` 的构造行，**无 `@router.` 新增** |
| 9 | 来源四行仍在 | `tests/e2e/test_baseline_detail_ui.py` 的 2 条全绿；面板仍可见 `baseline-detail-source-document` / `-source-chapter` |
| 10 | 既有 e2e 断言零修改 | `git diff --stat tests/e2e/test_baseline_detail_ui.py tests/e2e/test_baseline_structured_ui.py` **为空** |
| 11 | 既有后端断言零修改 | `git diff tests/baselines/` 只应出现**新建**的 `test_feature_point_trace.py` |
| 12 | 表单零改动 | `git diff --stat web/src/pages/ProjectBaselineTreeDialogs.tsx` **为空** |
| 13 | 树节点零改动 | `git diff --stat web/src/pages/baselineTreeNodes.tsx` **为空** |
| 14 | 不引入前端依赖 | `git diff web/package.json web/package-lock.json` **为空** |
| 15 | 不拆单行文本 | `-k baseline_structured` 4 条全绿（`to_have_text` 逐字） |
| 16 | 面包屑无裸 id | `-k baseline_detail` 2 条全绿（`"#" not in panel_text` / id 不在面板文本里） |
| 17 | 气泡不改写来源 | 代码里 `buildSourceTooltip` 是**纯函数**，无 `fetch` / `axios` 调用 |
| 18 | 测试只增不减 | 后端 ≥ 1620、e2e ≥ 86 |

---

## 5. 验证记录

> 每完成一个任务填一行；数字必须是**实跑输出**，不是预估。

| 任务 | 完成日期 | 命令 | 真实结果 |
|---|---|---|---|
| T159 | 2026-12-01 | `pytest tests\baselines\test_feature_point_trace.py -q` | **4 passed** |
| T159 | 2026-12-01 | `pytest tests\baselines` | **136 passed**（132 基线 + 4），零回归 |
| T159 | 2026-12-01 | `pytest`（全量） | **1620 passed, 83 deselected**（1616 基线 + 4），exit 0，405.83s |
| T159 | 2026-12-01 | `scripts\run_e2e.py` | **83 passed**，exit 0，260.02s，零回归 |
| T159 | 2026-12-01 | `alembic heads` | `0030 (head)`（未变） |
| T159 | 2026-12-01 | `git diff --numstat` | `router.py 6/0`、`schemas.py 11/0`、`service.py 6/0` —— **删除行全为 0** |
| T159 | 2026-12-01 | `git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/ app/common/errors.py` | **输出为空** |
| T159 | 2026-12-01 | `git diff app/baselines/router.py \| Select-String "^\+.*@router"` | **输出为空**（零新增路由） |
| T160 | 2026-12-01 | `npm run build` | 通过（tsc -b + vite build，1.83s） |
| T160 | 2026-12-01 | `npm run lint` | **36 warnings and 0 errors**（与 T159 基线**持平**，新文件零新增 warning） |
| T160 | 2026-12-01 | `run_e2e.py -k "baseline_structured or baseline_detail"` | **6 passed, 77 deselected**，exit 0，26.73s（12.7 期 4 条 + 12.6 期 2 条全绿） |
| T160 | 2026-12-01 | `run_e2e.py`（全量） | **83 passed**，exit 0，277.59s，零回归 |
| T160 | 2026-12-01 | node 直跑 `parseStructuredPoints` 18 条用例 | **ALL 18 CASES PASS**（含 `v2.0` / `3.5 秒` 反例、四种编号写法、跳号、空行缩进） |
| T160 | 2026-12-01 | 浏览器实跑视觉核对 | 界面元素 4 条 / 约束条件 3 条 / 预期结果 2 条；胶囊 `rgb(251,227,201)` + `color=rgb(168,99,27)` + `radius=999px` + `18px×18px`；正文无残留编号；截图 `.screenshots/T160/t160-points.png` / `t160-badge.png` |
| T160 | 2026-12-01 | 文件行数 | `BaselineDetailPanel.tsx` **418 行**（较 12.7 期 423 行**减少**）；新文件 79 / 84 行 |
| T161 | 2026-12-01 | `npm run build` | 通过（1.67s） |
| T161 | 2026-12-01 | `npm run lint` | **36 warnings and 0 errors**（与 T159/T160 基线**持平**，零新增 warning） |
| T161 | 2026-12-01 | node 直跑 `buildSourceTooltip` / `formatTraceTime` 12 条用例 | **ALL 12 CASES PASS**（三形态 + 无文档名降级 + `baseline_reverse` 归一 + 时间补零 + 坏时间不崩 + 文案无 id） |
| T161 | 2026-12-01 | `run_e2e.py`（全量） | **83 passed**，exit 0，285.28s，零回归 |
| T161 | 2026-12-01 | 浏览器实跑四层气泡 | 手工功能 → `手工添加`；文档推导功能 → `由《需求变更_V3.3_Matrix系统》文档推导生成 · 12-01 03:48`；功能点 → **与功能级一致**；模块层 → `由文档推导生成 · 12-01 03:48`（无书名号）；悬浮前气泡**不在 DOM**（懒挂载生效） |
| T161 | 2026-12-01 | 气泡样式实测 | `placement="topRight"` + `maxWidth: 240` → 气泡折成两行、完整在视口内；截图 `.screenshots/T161/t161-tooltip-fullpage.png` |
| T161 | 2026-12-01 | 文件行数 | `BaselineDetailPanel.tsx` **439 行**（T160 后一度到 514 行，拆分后回落）；新文件 75 / 72 行 |
| T162 | 2026-12-01 | `run_e2e.py -k baseline_ui_polish` | **3 passed, 83 deselected**，exit 0，12.76s（AC-258/259 + AC-260 + AC-261/262） |
| T162.5 | 2026-12-01 | **返工记录** | 第一版用 `scrollIntoView` → 整页被拽回顶部、左树滚走，用户当场打回。已改为「面板自滚动 + sticky」，并实测确认 `html` 是原结构下唯一滚动者 |
| T162.5 | 2026-12-01 | `npm run build`（返工后） | 通过（1.55s） |
| T162.5 | 2026-12-01 | `npm run lint` | **36 warnings and 0 errors**（与 T159~T161 基线**持平**，零新增 warning） |
| T162.5 | 2026-12-01 | 浏览器实测：长树（14 模块）滚到底 → 点最后一个节点 | `windowScrollY` **1574 → 1574（未动）**；面板 `top=8` 在视口内；面板 `scrollTop=0`；标题切到「功能14」。截图 `.screenshots/T162.5/after-click-bottom.png` |
| T162.5 | 2026-12-01 | 浏览器实测：面板超高（799 > 784） | 面板出现**自己的**滚动条；切节点后 `panelScrollTop` **归零**、页面未因本功能产生位移（日志里的 `windowScrollY` 变化是 Playwright 点击前自动滚入目标元素所致，非本逻辑） |
| T162.5 | 2026-12-01 | 未跑全量 e2e | 用户明确要求「只跑 build，不跑全量 e2e」；e2e 回归留到 T163 收尾统一跑 |
| T164 | 2026-12-01 | `npm run build` | 通过（2.45s） |
| T164 | 2026-12-01 | `npm run lint` | **36 warnings and 0 errors**（与基线持平；新增的 `only-export-components` 通过「`NodeTitle` 改成返回 JSX 的函数」消掉） |
| T164 | 2026-12-01 | 浏览器自测 | 树上无长文本/无文字按钮；`⋯` 悬浮 `opacity 0→1`；模块菜单 5 项齐全；归档确认框文案带模块名；**取消后模块仍在、确认后消失**；功能点行不含来源 Tag。截图 `.screenshots/T164/` |
| T165 | 2026-12-01 | `run_e2e.py` 4 个受影响文件 | **86 passed**，exit 0，292.53s（首轮 2 红：漏改 `get_by_role(name="新增功能")` 与「删非空模块紧接着弹第二个弹窗」的断言，已修） |
| T163 | | | |

---

## 6. 实施中调整的地方

> 与计划的偏差逐条记，写清「为什么」。这是 `收官总结.md` 的素材。

| 任务 | 计划 | 实际 | 原因 |
|---|---|---|---|
| T159 | 采纳接口路径 `{base}/derive/{id}/adopt` | 首次写成 `{base}/{id}/adopt`，实测 404 | 推导路由前缀是 `/baselines/derive`（`router.py:788`），少了 `/derive` 段。与业务代码无关，纯用例笔误，已改正 |
| T159 | `service.py` 改 +2 行 | 实际 **+6 行**（2 行代码 + 4 行注释） | 注释说明「两列早已存在、纯加法」的来由，避免后人误以为是新加的表结构 |
| T160 | 一个文件 `structuredPoints.tsx`（解析 + 渲染同文件） | 拆成 **`structuredPoints.ts`**（纯逻辑）+ **`StructuredPointList.tsx`**（渲染） | 项目惯例是 camelCase 文件放逻辑、PascalCase 放组件；同文件混放会触发 `react/only-export-components` 的 fast-refresh warning |
| T160 | 面板文件会增长 | `BaselineDetailPanel.tsx` 423 → **418 行**（反而**减了** 5 行） | 解析逻辑与序号样式都搬走了；`StructuredText` 缩成一行转发 |
| T160 | 临时验证脚本放 `var/` 并在收尾时删除 | 实际写了 4 个临时脚本（造数 / 清理 / node 逻辑验证 / Playwright 视觉核对），**T160 结束时已全部删除** | `var/*` 已被 `.gitignore` 覆盖；临时项目 138230 已**归档**（平台不提供物理删除，与项目「不物理删除」口径一致） |
| T161 | `baselineSourceTrace.ts` 里同时放文案函数与按钮组件 | 拆成 **`baselineSourceTrace.ts`**（纯逻辑）+ **`BaselineSourceTraceButton.tsx`**（组件） | 同 T160 的理由：camelCase 放逻辑、PascalCase 放组件，同文件混放会触发 fast-refresh warning |
| T161 | 面板改后 < 450 行（spec §8 承诺） | 改完一度 **514 行**（超了），拆分 + 抽出 `pickSourceTrace` 后回落 **439 行** | 按钮的渲染 + 长注释约 60 行，直接塞进面板会破 400 行阈值。**发现即拆**，不带着超标交付 |
| T161 | Tooltip 用默认 `placement` | 改为 `placement="topRight"` + `maxWidth: 240` | 默认的 `top` 是**居中对齐**，按钮贴着面板右边缘 → 气泡右半截跑出视口（1600 宽实测被裁）。antd 只在 `title` 传字符串时套默认 `maxWidth`，传 React 节点必须自己限宽，否则长文案拉成一行 |
| T161 | 开发环境后端直接可用 | 发现开发后端**没带 `--reload`**，跑的还是 T159 之前的代码（功能点响应缺字段） | 已 `taskkill` 后用后台任务重启 8000 端口，加载了 T159 的代码。**后续期注意：开发后端改了后端代码必须重启** |
| T161 | 视觉核对按文本定位树节点 | 改用「文档解析」Tag + 「N 个功能」Tag 组合定位 | Mock 推导产出的**模块名与功能名同名**（都是「文件上传」），按文本 `.first` 会点到模块；模块层没有 `source_document_id`，会显示降级文案，**看起来像 bug 实则是正确行为**。另：antd 6 的树节点**不再有 `data-key` 属性** |
| T165 | 只改 4 个文件里的 17 处定位 | 额外改了 `helpers.py`（新增 `baseline_node` / `node_op` / `confirm_modal` 三个 helper，共 5 个文件） | 17 处「hover → 点 ⋯ → 点菜单项」三步操作若各抄一遍，下一期必然再抄；提到公共模块符合 `helpers.py` 的既有定位（「下一个页面用例必然再抄一遍」） |
| T165 | 首轮预期 0 红 | 实跑 **2 红**：① `test_ac_62` 用 `get_by_role("button", name="新增功能")` 取按钮，按 testid 检索时漏掉了这种按名字取的写法；② `confirm_modal` 里断言「确认后弹窗必关」，而**删非空模块**是 409 → 紧接着弹「先迁移或删除功能」的框 | ① 改成先查 API 拿 id 再 `node_op`；② 去掉 `confirm_modal` 的收尾断言，理由写进 helper 注释——「确认后的结果可能是关掉一个框再弹另一个框」 |
