# 12.8 · 功能基线详情面板体验优化 · 任务拆分

> 配套 `spec.md`（AC-258 ~ AC-271）与 `plan.md`。**三件套未 Review 通过前不开工。**
> **本期已于 2026-12-01 收官**（T163 完成），收官总结见同目录 `收官总结.md`。

---

## 0. 前置条件与基线

| 项 | 期初值 | 收官值（T163 实跑） |
|---|---|---|
| 后端全量 pytest | **1616 passed**（12.7 期 T158 收官，串行） | **1620 passed**（1616 + T159 的 4），exit 0，475.26s |
| e2e | **83 passed**（`scripts/run_e2e.py`） | **95 passed**（83 + T162 的 3 + T166 的 6 + T168 的 3），exit 0，349.49s |
| 迁移 head | **`0030`**（`alembic heads` 实跑确认；本期**不新增迁移**） | **`0030`（未变）**，迁移文件 30 个 |
| AC 区间 | **AC-258 ~ AC-271**（12.7 最后一号 AC-257） | **14 条全绿** |
| 任务区间 | **T159 ~ T168 + T162.5**（12.7 收尾 T158） | **全部完成**（含 T163 收尾） |
| 分支 | `main` 干净，最近提交 `02539f9 style(web): 详情面板把版本提到最上、补充说明移到最后` | 11 个提交（`3f1cd6d` → `35d0df3`）+ T163 文档收尾 |
| 依赖上游 | 04（追溯列）/ 12.6（详情面板）/ 12.7（三字段）均已落地 | — |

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
| `PROGRESS.md` | §2 标记 12.8 已收官、§3 当前目标与收官验证结论、§4 测试条数、§5.22 补 T163 实跑与红线自证、§6 下期建议（12.9 期） |
| `specs/验证约定.md` | §1 当前状态条数（**1620 / 95**）、§5.19 前台核对点、§7 变更记录 |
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

- 后端 ≥ **1620**、e2e ≥ **86**（实跑 **95**），只增不减；
- `git diff --stat migrations/ app/models/ app/incremental/ app/process_baselines/` **输出为空**；
- 既有 e2e 两个文件 `git diff` **为空**（⚠️ 实际放开为四个文件，见下方偏差表）；
- head 仍 `0030`。

**⚠️ 计划与实际的偏差（已按用户裁决修正）**

| 计划 | 实际 | 原因 |
|---|---|---|
| 既有 e2e **两个**文件 `git diff` 为空 | **四个**文件有改动（`test_baseline_detail_ui` / `test_baselines_ui` / `test_baseline_structured_ui` / `test_baseline_ui_polish_ui`） | T164 的树结构变更（按钮收进 ⋯ 菜单、摘要删除）**必然**让这四个文件的定位过期；用户 2026-12-01 已批准放开，只改**定位与交互顺序**，断言意图一条不改 |
| e2e 门槛 **86** | 实跑 **95** | 中途追加了 T166 的 6 条与 T168 的 3 条 |
| 本任务产出 **4 个文件** | 实际 **4 个文件**（`PROGRESS.md` / `specs/验证约定.md` / 本文件 / 新建 `收官总结.md`） | 与计划一致 |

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

`tests/e2e/test_baseline_tree_slim_ui.py`：6 条

| 用例 | 覆盖 |
|---|---|
| 归档确认（取消 / 确认） | AC-266 |
| 删除确认（取消 / 确认 + 模块非空仍走 409 口径） | AC-267 |
| 树上无长文本 + 三级有图标 | AC-268 |
| 功能点不重复挂来源 Tag（功能行仍在） | AC-269 |
| `⋯` 菜单项齐全 + 切节点不跳页 | AC-270 |
| **只读身份一个 `⋯` 都没有** | AC-270 |

**验证命令**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline_tree_slim
```

**实跑核对点**：6 条全绿（原计划 5 条，实际拆出「只读身份看不到 ⋯」独立一条）。

---

### T167 树节点交互元素全部挂动态 testid（.trae/rules.md §4 落地）

> 来源：用户 2026-12-01 把「前端 e2e testid 强制约定」写进 `.trae/rules.md` §4：
> ① 交互元素（含**树节点的 Switcher**）必须带 `data-testid`，命名 `区域-动作-目标`，
> **数字必须是真实主键**；② **严禁**依赖 `.ant-tree-switcher` 等 antd 内部类名；
> ③ 遇到原生组件内部 DOM 嵌套深且没 testid，**改前端透传**，不许在测试里猜 DOM。

**前置**：T164（树的 `⋯` 结构已定）。

**产出（5 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/baselineTreeNodes.tsx` | 新增 `renderBaselineSwitcher(props)`：从 `props.eventKey` 反解真实主键 → `CaretDownFilled` 上挂 `data-testid="tree-expand-{type}-{id}"` 与 `aria-expanded`；三级 `icon` 各挂 `baseline-icon-{type}-{id}`；来源 Tag 挂 `baseline-source-tag-function-{id}` |
| `web/src/pages/ProjectBaselineTree.tsx` | `Tree` 加 `switcherIcon={renderBaselineSwitcher}` 与 `data-testid="baseline-tree"` |
| `web/src/pages/ProjectBaselineSnapshots.tsx` | 快照结构树挂 `baseline-snapshot-structure-tree` |
| `tests/e2e/helpers.py` | 新增 `tree_switcher` / `expand_node`（按 testid 定位、用 `aria-expanded` 判展开态）；**删除** `expand_tree_node` / `treenode_of`（后者是 xpath `ancestor::` 爬树，正违反 §4 第 3 条） |
| 4 个既有 e2e + `test_baseline_tree_slim_ui.py` | 全部改成 `expand_node(page, type, id)`；删掉 `.ant-tree-switcher` / `.ant-tree` / `.ant-tree-iconEle` / `.ant-tree-treenode` 定位 |

**关键技术判断**

| 问题 | 结论 |
|---|---|
| switcher 的 testid 挂哪 | rc-tree 的 switcher 是**内部生成**的 `<span class="ant-tree-switcher">`，DataNode 上的 `data-*` 只落到 treenode div（`pickAttrs` 只透传到那一层）。**唯一入口是 `switcherIcon` 回调** |
| 从哪拿真实 id | 回调参数里**必须用 `eventKey`，不能用 `key`**——React 的 `key` 是协调键，**不会出现在 props 里**（rc-tree 是 `createElement(TreeNode, { ...props, key })` 传的） |
| 展开状态怎么判 | 图标上加标准 `aria-expanded`，**不用** `.ant-tree-switcher_open` 类名（实现细节，antd 改版就废） |
| 自己画图标会不会改变视觉 | 用与 antd 默认**同一枚** `CaretDownFilled` + 同一套 class，实测 `fontSize 10px` / `switcherWidth 24px` / 折叠态 `svgTransform: rotate(-90deg)` **全部一致**；叶子返回 `null` 保持 noop 空占位 |

**验证命令**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe -m pytest tests/e2e/test_baseline_tree_edit_ui.py tests/e2e/test_baseline_detail_ui.py tests/e2e/test_baseline_structured_ui.py tests/e2e/test_baseline_tree_slim_ui.py tests/e2e/test_baseline_ui_polish_ui.py tests/e2e/test_baselines_ui.py -m e2e --base-url http://127.0.0.1:5174
```

**实跑核对点**

- DOM 里 `tree-expand-module-{id}` / `tree-expand-function-{id}` 的 `count=1`，数字与接口返回的主键一致；
- 点 `tree-expand-function-{id}` 后功能点懒加载出来；
- 测试代码里 `.ant-tree*` 内部类名**清零**（仅剩注释里说明规则本身）。

---

### T168 左树三层统一【编辑】（AC-271）

> 来源：用户体验后提出「功能点的 `⋯` 菜单只有【标签】和【删除】，缺少编辑」，
> 随后升级口径为「**三个层级都统一加【编辑】**，原来的【重命名】一并升级」。

**前置**：T164（`⋯` 菜单结构）+ T167（testid 口径）。

**产出（7 个文件）**

| 文件 | 改动 |
|---|---|
| `web/src/pages/baselineTreeNodes.tsx` | `OpAction` 加 `'edit'`；模块菜单 `rename` → `edit`（文案「重命名」→「编辑」）；**功能层新增【编辑】**（此前只能删不能改）；**功能点新增【编辑】**；options 的 `onRenameModule` 改 `onEditModule`，新增 `onEditFunction` / `onEditPoint` |
| `web/src/pages/ProjectBaselineTree.tsx` | 引入 `updateBaselineFeaturePoint`；`submitPoint` 按 `pointModal.editing` 分支走 PATCH；`openPointModal(functionId, functionName?, editing?)`；**右侧面板改渲染期派生 `selectedEntity`** |
| `web/src/pages/ProjectBaselineTreeDialogs.tsx` | `PointDialogState` 加 `editing?`；`FeaturePointFormModal` 支持回填 + 标题「编辑功能点 · {功能名}」；模块/功能标题改「编辑模块 / 编辑功能」；三个名称框补 `baseline-form-{module,function,point}-name` |
| `tests/e2e/test_baseline_tree_edit_ui.py` | **新建** 3 条（AC-271）：模块 / 功能 / 功能点各一条，**都断言「右侧详情面板同步刷新」** |
| `tests/e2e/test_baseline_detail_ui.py` | AC-244 的菜单项清单改成 `edit`，功能 / 功能点补 `edit` |
| `tests/e2e/test_baseline_structured_ui.py` | 2 处 `node_op(..., "rename")` → `"edit"` |
| `tests/e2e/test_baseline_tree_slim_ui.py` | AC-270 菜单项清单改 `edit`；节点无文字按钮的断言里「重命名」→「编辑」 |

**关键技术判断**

| 问题 | 结论 |
|---|---|
| 右侧面板为什么不刷新 | `selected` 存的是**点中那一刻的对象快照**；编辑后 `modules`/`functions`/`points` 换了新对象，`selected` 仍指旧的 → 树已改名、面板还显示旧名字 |
| 怎么修 | **渲染期派生** `selectedEntity`（`useMemo` 按 id 从最新数据源取一份，`kind`/`movedFromName`/`functionId` 原样保留）。**不用 `useEffect` + `setState` 回写**——那样多一轮渲染，且 oxlint 的 `react(set-state-in-effect)` 会多一条告警（实测 36 → 37） |
| 后端要不要改 | **不要**。`ModuleUpdate` / `FunctionUpdate` / `FeaturePointUpdate` 三个 schema 本就支持 name / description / 三字段；`updateBaselineFeaturePoint` 在 `api/index.ts` 里**早就存在**，只是从未被调用过 |
| 编辑功能后版本号会变 | 会。`service.update_function` 有一条 12.7 期定稿的规则：**内容变更（含三字段）→ `version_no += 1`**。这是既有后端行为，不是本期引入；用例断言「第 2 版」并把原因写进注释 |

**验证命令**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe -m pytest tests/e2e/test_baseline_tree_edit_ui.py -m e2e --base-url http://127.0.0.1:5174
```

**实跑核对点**

- 三层弹窗都回填旧值（五个字段）；保存后提示 `模块已更新` / `功能已更新` / `功能点已更新`；
- 左树节点名称、右侧面板标题 / 补充说明 / 三字段**全部同步**；
- 回查接口确认真的落库（不只是前端刷了个字）。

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

        T164 树瘦身实现 ──> T165 既有 e2e 适配 ──> T166 新增用例 ──┐
                                                                ├──> T163 收尾
        T167 testid 口径 ──> T168 三层编辑 ─────────────────────┘
```

- **T159 ∥ T160**：一个后端、一个前端，无交集，可并行；
- **T161 必须等 T159**：功能点气泡要读 `source_document_id`；
- **T161 与 T160 都改 `BaselineDetailPanel.tsx`**：并行时注意冲突，建议 T160 先落、T161 再改（同一文件的两次改动不并发）；
- **T162 必须在 T160 + T161 之后**；
- **T162.5 独立**：只改 `ProjectBaselineTree.tsx` 的 `onSelect` 与右栏容器，与其它任务无文件交集；
- **T164 → T165 → T166 串行**：树结构一变，e2e 定位就同时失效，必须按序做；
- **T167 → T168 串行**：T168 新增的菜单项与弹窗要用 T167 的 testid 口径写用例；
- **T163 收尾**（T164~T168 全部收口之后）。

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
| 10 | 既有 e2e 断言零修改 | ⚠️ **T164 起已放开**（用户 2026-12-01 批准）：树结构变更必然让定位失效，T165 / T167 / T168 只改**定位与交互顺序**，断言意图一条不改 |
| 11 | 既有后端断言零修改 | `git diff tests/baselines/` 只应出现**新建**的 `test_feature_point_trace.py` |
| 12 | 表单零改动 | ⚠️ **T168 起已放开**：功能点弹窗新增 `editing` 支持、模块/功能标题改「编辑 XX」（用户要求三层统一【编辑】）。**既有字段与校验规则零改动** |
| 13 | 树节点零改动 | ⚠️ **T164 起已跳过**：本期就是改树（瘦身 + 操作收纳 + 三层编辑），由用户主动提出 |
| 14 | 不引入前端依赖 | `git diff web/package.json` 只允许 T164 加 `@ant-design/icons`（已在本地 node_modules，不下载新包） |
| 15 | 不拆单行文本 | `-k baseline_structured` 4 条全绿（`to_have_text` 逐字） |
| 16 | 面包屑无裸 id | `-k baseline_detail` 2 条全绿（`"#" not in panel_text` / id 不在面板文本里） |
| 17 | 气泡不改写来源 | 代码里 `buildSourceTooltip` 是**纯函数**，无 `fetch` / `axios` 调用 |
| 18 | 测试只增不减 | 后端 ≥ 1620、e2e ≥ 95 |
| 19 | **e2e 不依赖 antd 内部类名 / 不爬 DOM**（T167） | `Get-ChildItem tests\e2e\*.py \| Select-String "\.ant-tree"` 只允许出现在**注释**里 |
| 20 | **交互元素都有 testid**（.trae/rules.md §4） | 树节点的 switcher / 图标 / 来源 Tag / 树容器 / 快照结构树 / 三个名称输入框逐个 `count=1` |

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
| T165 | 2026-12-01 | `pytest` 4 个受影响文件 | **19 passed**，exit 0，89.40s（首轮 2 红：漏改 `get_by_role(name="新增功能")` 与「删非空模块紧接着弹第二个弹窗」的断言，已修）。**修正**：此前本行误记为「86 passed」，那是当时**全量** e2e 的条数，不是这 4 个文件的 |
| T166 | 2026-12-01 | `pytest` 本文件（首轮） | **3 failed, 3 passed** —— 全部报 `baseline-node-feature_point-{id}` 匹配 0 个 |
| T166 | 2026-12-01 | 根因定位（`var/t166_debug*.py`） | `expand_tree_node` 在树未渲染完时**静默 return** → 展开从未发生 → 懒加载的功能点永不出现。**这是竞态**：同样的用例每次失败的集合都不一样（单跑有时全绿，全量跑必现） |
| T166 | 2026-12-01 | `pytest` 本文件（修复后） | **6 passed**，exit 0，27.06s（原计划 5 条，实际拆出「只读看不到 ⋯」独立一条） |
| T166 | 2026-12-01 | 发现并修掉的第二个真 bug | 「切节点不跳页」原断言用 `mouse.wheel` 滚到底，但实测该页 `scrollHeight` 只比视口多 **36px**、**根本滚不动** → 断言恒成立（假用例）。改为造长内容撑出可滚动高度后，实测 `pageScrollY 720→250` 是 Playwright 点击自动滚入所致，最终用「目标节点本就在视口内」的方式断言：**页面 `scrollY` 69→69 不变、面板 `scrollTop` 70→0** |
| T167 | 2026-12-01 | `var/t167_debug.py` 实跑 | `tree-expand-module-1853` / `tree-expand-function-1787` 的 `count=1`，数字与接口主键一致；点它功能点正常懒加载 |
| T167 | 2026-12-01 | `var/t167_visual.py` 视觉核对 | `fontSize 10px` / `switcherWidth 24px` / 折叠态 `svgTransform: matrix(0,-1,1,0,0,0)`（= rotate -90°）与 antd 默认**完全一致**；叶子节点仍是无图标 noop 占位。截图 `.screenshots/T167/tree-switcher.png` |
| T167 | 2026-12-01 | `npm run build` / `npm run lint` | 通过（2.39s）；**36 warnings / 0 errors**（零新增） |
| T167 | 2026-12-01 | `pytest` 5 个文件 | **25 passed**，exit 0，109.57s |
| T167 | 2026-12-01 | 违规扫描 | `tests/e2e/**.py` 里 `.ant-tree*` 内部类名**清零**（仅剩 4 处注释在说明规则本身） |
| T168 | 2026-12-01 | `pytest` 新文件（首轮） | **2 passed, 1 failed** —— 断言「编辑后仍是第 1 版」失败 |
| T168 | 2026-12-01 | 根因 | 后端 `service.update_function` 有一条**既有**规则：内容变更（含三字段）→ `version_no += 1`。所以编辑后是「第 2 版」。这是 12.7 期定稿的业务规则，**不是本期引入**，改断言并写注释说明 |
| T168 | 2026-12-01 | `pytest` 新文件（修复后） | **3 passed**，exit 0，14.50s |
| T168 | 2026-12-01 | `npm run build` / `npm run lint` | 通过（2.36s）；**36 warnings / 0 errors**（第一版用 `useEffect` 回写 `selected` 时涨到 37，改成渲染期派生后回到 36） |
| T168 | 2026-12-01 | `pytest` 6 个文件 | **28 passed**，exit 0，116.93s |
| T168 | 2026-12-01 | 浏览器截图 | 弹窗五字段正确回填；保存后左树 + 右侧面板六个字段全部同步。`.screenshots/T168/` 6 张 |
| — | 2026-12-01 | `pytest --collect-only` 条数核对 | 后端 **1620**、e2e **95**（83 + T162 的 3 + T166 的 6 + T168 的 3） |
| T163 | 2026-12-01 | `pytest`（全量） | **1620 passed, 95 deselected**，exit 0，475.26s（1616 基线 + T159 的 4），零回归 |
| T163 | 2026-12-01 | `scripts\run_e2e.py`（全量） | **95 passed**，exit 0，349.49s（83 基线 + T162 的 3 + T166 的 6 + T168 的 3），零回归 |
| T163 | 2026-12-01 | `run_e2e.py` 环境自检段 | dev 库 `aitest_copilot_v2` / e2e 库 `aitest_copilot_e2e`；两库迁移 head 均 `0030`；8001 实际连的是 e2e 库 |
| T163 | 2026-12-01 | `npm run build` | 通过（2.84s） |
| T163 | 2026-12-01 | `npm run lint` | **36 warnings and 0 errors**（与 T159 基线**持平**，整期零新增） |
| T163 | 2026-12-01 | `git diff --stat 02539f9..HEAD -- migrations/ app/models/ app/incremental/ app/process_baselines/ app/common/errors.py` | **输出为空**（表结构 / 迁移 / 05 期 / 10 期 / 错误码全零改动） |
| T163 | 2026-12-01 | `git diff --stat 02539f9..HEAD -- app/` | 仅 **3 文件**：`router.py +6`、`schemas.py +11`、`service.py +6`，合计 **+23 / −0** |
| T163 | 2026-12-01 | `git diff --numstat 02539f9..HEAD -- app/baselines/service.py` | **`6  0`** —— **删除行 0**，底层业务逻辑零改动 |
| T163 | 2026-12-01 | `git diff 02539f9..HEAD -- app/baselines/router.py \| Select-String "^\+.*@router"` | **输出为空**（零新增路由） |
| T163 | 2026-12-01 | 迁移文件数 / head | **30 个** / `0030 (head)`（与期初一致，本期零迁移） |
| T163 | 2026-12-01 | 收官文档 | **新建** `specs/12.8-baseline-ui-polish/收官总结.md`；同步回填 `PROGRESS.md` §2/§3/§4/§5.22 与 `specs/验证约定.md` §1/§7 |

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
| T166 | 5 条用例 | 实际 **6 条** | 「只读身份看不到 ⋯」原计划并进 AC-270 那条，实现时发现它会 `page_as(guest)` 换浏览器上下文，与「管理员视角核对三层菜单」混在一条里既跑得慢、失败也不好归因，拆开 |
| T166 | 直接 `expand_tree_node(FUNCTION)` | 改为新增 `expand_node(page, type, id)` 按 testid 展开 | ① 原 helper 在树未渲染完时**静默 return**（竞态根因）；② 按名字的 `has_text` 会互相包含（「文件上传」能命中「批量上传」所在行）。T167 之后 `expand_tree_node` 已被删除 |
| T166 | 切节点不跳页用 `mouse.wheel` 滚到底 | 改成「造长内容撑出可滚高度 + 目标节点本就在视口内」 | 实测该页 `scrollHeight` 只比视口多 36px，滚轮**滚不动** → 原断言恒为真，是条假用例 |
| T167 | 只给 switcher 加 testid | 顺带补齐图标 / 来源 Tag / 树容器 / 快照结构树 | `.trae/rules.md` §4 第 1 条要求的是**所有交互元素**；改完后测试代码里的 `.ant-tree*` 内部类名才真正**清零** |
| T167 | helper 里用 xpath `ancestor::` 找到 treenode 再取 switcher | **删除**该写法，改为直接从 `switcherIcon` 渲染的图标上取 testid | 这正是 §4 第 3 条明令禁止的「在前端测试里用复杂逻辑猜 DOM」；而且 `xpath=ancestor::` 在 `get_by_test_id` 的 locator 上还会因为「先解析后回溯」而行为不稳 |
| T168 | 只给功能点加【编辑】 | 按用户后续指令升级为**三层统一**：模块的【重命名】→【编辑】，功能层新补【编辑】 | 用户口径变化：功能的可编辑字段本来就是 5 个，「重命名」这个名字表达不了能力范围 |
| T168 | 用 `useEffect` 回写 `selected` 以实现面板同步 | 改成**渲染期派生** `selectedEntity` | `useEffect` + `setState` 多一轮渲染，且 oxlint 的 `react(set-state-in-effect)` 多报 1 条告警（36 → 37）；派生天然覆盖所有改数据路径（编辑 / 归档后 reload / 迁移后 reload） |
| T168 | 用例断言「编辑后仍是第 1 版」 | 实际是「第 2 版」 | 后端 `service.update_function` 既有规则：内容变更（含三字段）→ `version_no += 1`。**不是 bug**，是 12.7 期定稿的业务语义；改断言并写注释 |
| T163 | e2e 门槛 86 条 | 实跑 **95** 条 | 中途追加 T166 的 6 条与 T168 的 3 条 |
| T163 | 收尾产出 4 个文件 | 实际 4 个文件（`PROGRESS.md` / `specs/验证约定.md` / `tasks.md` / 新建 `收官总结.md`） | 与计划一致，无偏差 |
