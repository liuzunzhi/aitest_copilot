# 12.6 · 功能基线展示重构 · 任务清单

> 配套 [spec.md](./spec.md)（AC-240 ~ AC-247）与 [plan.md](./plan.md)。
> 执行口径一律以 [specs/验证约定.md](../验证约定.md) 为准，本文件不重复展开。
> 每个任务 = 一个提交，提交信息写清「做了什么 / 为什么」。
> **未明确要求不推送、不打 tag。**
> **细颗粒度交付红线**：每个任务改动文件数 **≤ 5**；
> 纯后端接口 / 纯前端组件 / 表结构不混在一个 Task。

## 0. 前置条件与基线（2026-11-30 核实）

| 项 | 基线 |
|---|---|
| 12.5 收官 | T137 ~ T144 完成，两库 head `0028` |
| 后端全量 | **1574 passed**（串行，e2e 默认 `-m "not e2e"`） |
| e2e 全量 | **77 passed**（`scripts\run_e2e.py`） |
| 前端 | `npm run build` 通过；lint 0 errors（36 warnings 为既有）；项目详情 **8 个 Tab** |
| 迁移 head | 两库均 `0028` |
| 用户拍板 | ① 布局走**「左树 + 右侧常驻详情面板」**（不是抽屉、不是列表）② **05 期大模型缺描述纳入本期** |
| AC 编号 | **AC-240 ~ AC-247**（12.5 期最后一号是 AC-239，必须连续） |
| 任务号 | **T145 ~ T150**（12.5 期收尾是 T144） |
| 迁移号 | **无**（本期零表结构改动，head 保持 `0028`） |

### 关键前置结论（动手前务必确认）

| 问题 | 结论 |
|---|---|
| **后端接口要改吗** | **不用改**。`GET .../baselines/modules`、`GET .../baselines/functions`、`GET .../baselines/functions/{fid}/feature-points` **三个接口的响应体已经带 `description`** |
| **有没有"获取树形结构的接口"** | **没有**。前端用三个扁平列表接口自己拼树（功能点懒加载）。唯一返回整棵树的 `GET .../baselines/reviews/{rid}/tree` 是**审核待审树**，本期不碰 |
| **表结构要改吗** | **绝对不改**。`description` 列自 `0012_baseline.py` 建表起就在三张表上（`String(500)` 可空） |
| **为什么页面上看不到描述** | **纯前端缺陷**：`web/src/pages/baselineTreeNodes.tsx` 的三处 `title` JSX 只渲染 `name` + Tag |
| **05 期大模型缺描述是真的吗** | **是真的**：`app/incremental/context.py::baseline_index` 只 `select(id, name)`，描述在 SQL 层就被丢弃 |

### 文件数预算（用户红线：单次改动 ≤ 5）

| 阶段 | 任务 | 代码文件数 | 文件清单 |
|---|---|---|---|
| **P0** | T145 ~ T148 | **5** | `BaselineDetailPanel.tsx`（新）、`ProjectBaselineTree.tsx`（改）、`baselineTreeNodes.tsx`（改）、`app/incremental/context.py`（改）、`app/incremental/engine.py`（改） |
| **P1** | T149 | **2** | `app/incremental/context2b.py`（改）、`app/incremental/second_pass.py`（改） |
| — | T150 | **0** | 新建 e2e 用例 + 文档回填 |

> **P0 单独交付即可兑现用户的全部诉求**（左树右表、description 完整上屏、
> 保留全部操作按钮）+ **05 期第一遍 prompt 带描述**（"比对质量"的主战场，
> 见 spec §1.3）。P1 补第二遍（2b-2 按点分治）的描述，属于增强。

---

## 1. 执行约定

1. **开跑前自检**：`.\.venv\Scripts\python.exe scripts\dev_check.py`，任一 `[FAIL]` 先修环境。
2. **定向 → 全量 → e2e → 构建**：
   - 定向：`.\.venv\Scripts\python.exe -m pytest tests\incremental -q`
   - 全量：`.\.venv\Scripts\python.exe -m pytest -m "not e2e"`（**不能用 `-o addopts=`**）
   - e2e：`.\.venv\Scripts\python.exe scripts\run_e2e.py`
   - 构建：`cd web; npm run build; npm run lint`
3. **用例命名**：后端 `test_ac_<AC号>_<场景>`，e2e `test_ac_<AC号>_<场景>_ui`。
4. **零真实 socket**：测试不得出现 `requests` / `urlopen` / `socket.socket`。
5. **既有测试零改动**：既有 1574 条 pytest + 77 条 e2e **一条不删、不改断言**。
   本期**不需要** spec §7.1 的「既有测试更新清单」（该清单为空）。
   > 若实现过程中发现某条既有断言真的破了，**先停下来向用户说明**，
   > 确认是"契约真的变了"还是"实现写错了"，**严禁静默改断言**。
6. **后端红线**：`app/baselines/`、`app/models/`、`migrations/`、`app/llm/` **一个字节不动**。
7. **05 期判定逻辑不动**：字段校验、标签分类、越界丢弃（AC-79）、错误码全部原样。
   本期只改"喂给模型什么"，不改"怎么判定模型说得对不对"。
8. **前端依赖不新增**：`web/package.json` 不动。
9. **前台必须真点**：前端任务结束在浏览器走一遍，截图落 `.screenshots/<任务号>/`，文件名含 AC 编号。
10. **强制节点汇报**：多文件任务分步汇报（先报"已完成 X"，等确认再报下一阶段），不要一次性甩全套代码。

---

## 2. 任务拆分

### P0 阶段（5 个代码文件，兑现用户全部诉求）

### T145 前端：详情面板组件（新建）

**前置**：`dev_check.py` 全 `[ OK ]`。

**产出**（1 个文件）

- `web/src/pages/BaselineDetailPanel.tsx`（新建）：
  - 三层详情（模块 / 功能 / 功能点），用 antd `Descriptions`（`bordered` + `column={2}`）
  - **描述完整展示、不截断**（`Typography.Paragraph` + `whiteSpace: 'pre-wrap'`）
  - 描述为空统一显示「未填写描述」
  - 来源追溯块：`source_chapter_title` 直接展示；`source_document_id` → **文档名**
    （由父组件传入映射）；`source_method` → 中文（文档反推 / 增量分析新增）
  - **不展示** `source_chapter_id` / `source_version_id` / `source_analysis_id`（内部 id）
  - 标签块复用现有的 `LABEL_TYPE_META`（**不改 `baselineMeta.ts`**）
  - `SOURCE_METHOD_META` / `SOURCE_TYPE_LABELS` **放在本文件内**（只有它用）
  - testid：`baseline-detail-panel` / `baseline-detail-empty` / `baseline-detail-title` /
    `baseline-detail-description` / `baseline-detail-source-document` /
    `baseline-detail-source-chapter` / `baseline-detail-labels`

> **本组件不自己发请求**——文档名映射由父组件取数后传入（plan.md §3.2）。

**验证**

```powershell
cd web; npm run build; npm run lint
```

---

### T146 前端：树节点挂 entity + 描述摘要

**前置**：T145 完成。

**产出**（1 个文件）

- `web/src/pages/baselineTreeNodes.tsx`（改）：
  - 导出 `BaselineNodeEntity` 联合类型与 `BaselineDataNode`（带 `entity` 字段）
  - `buildBaselineTreeData` 给三类节点挂 `entity`（模块 / 功能 / 功能点）
  - 新增 `DescriptionBrief` 组件：单行截断摘要（`ellipsis` + 限宽 240px）+ `Tooltip` 全文
  - testid：`baseline-node-desc-{module|function|feature_point}-{id}`
  - **既有全部按钮与 testid 一个不动**（新增 / 重命名 / 迁移 / 归档 / 删除 /
    新增功能点 / 标签）
  - `stopPropagation` 逻辑不动

**验证**

```powershell
cd web; npm run build; npm run lint
```

> **实跑核对**：改完后用浏览器点一次「新增功能」按钮，确认**没有**触发节点选中
> （`stopPropagation` 仍然生效）。

---

### T147 前端：容器两栏布局 + 选中联动 + 文档名映射

**前置**：T146 完成。

**产出**（1 个文件）

- `web/src/pages/ProjectBaselineTree.tsx`（改）：
  - 新增 `selected` state（`BaselineNodeEntity | null`）
  - `Tree` 加**受控** `selectedKeys`（不是 `defaultSelectedKeys`——异步数据下会失效）
    与 `onSelect`（从 `info.node.entity` 取对象，O(1)）
  - 两栏布局：左树 `flex: '0 0 420px'`，右详情 `flex: '1 1 480px'`，`flexWrap: 'wrap'`
    （窄屏自动上下堆叠）
  - 文档名映射：**仅当存在 `source_document_id` 时**调 `listDocuments`（1 次请求），
    结果缓存进 state
  - 筛选栏保持在**左栏顶部**（位置不变，`baseline-keyword` testid 不动）

> **既有筛选与工具栏一个不动**：`baseline-keyword` / `baseline-label-filter` /
> `baseline-source-filter` / `baseline-status-filter` / `add-module` /
> `derive-from-document` / 刷新按钮，全部保持原位原 testid。
> e2e 的 `_filter_select` 助手依赖「搜索框所在的 Space」定位——**工具栏不能拆到别的容器里**。

**验证**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baselines
```

> **实跑核对**：e2e 8 条基线用例**必须全绿**——它们验证了树的 DOM 结构与
> 全部操作按钮没被破坏（AC-244 的基础）。

---

### T148 后端：05 期第一遍清单带描述

**前置**：T145 ~ T147 完成。

**产出**（2 个文件）

- `app/incremental/context.py`（改）：
  - 新增 `BaselineTarget` dataclass（`name` + `description`）
  - `baseline_index` 的 SELECT 加 `description` 列，返回类型改 `dict[key, BaselineTarget]`
  - **key 集合完全不变**（`engine.py` 的越界丢弃、`test_review_items.py` 的
    `in index` 断言都不受影响）
  - `render_baseline_brief` 渲染成
    `- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号`
    （**描述追加在 name 之后同一行**，无描述时渲染 `—— 未填写描述`）
  - 预算分档：`BASELINE_BRIEF_MAX_RATIO_WITH_DESC = 0.25`、`BASELINE_BRIEF_MIN_RATIO = 0.1`；
    **保留** `BASELINE_BRIEF_MAX_RATIO = 0.4` 不变（无描述时走旧档 → 既有断言不破）
- `app/incremental/engine.py`（改）：`index` 的类型标注改 `dict[tuple[str, int], BaselineTarget]`
  —— **只改标注 2 行，逻辑一行不动**

> **红线**：`app/incremental/context.py` **不得 import `app.baselines.service`**
> （会形成 `service → derive → incremental.context → service` 循环）。
> 只能 import `app.baselines.approval`（现有依赖，保持）。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
```

> **实跑核对**（不是只看测试通过）：
> 新建一条带描述的功能，跑一次增量分析，**把实际发给模型的 `user` prompt 打出来看**，
> 确认描述真的在里面、且章节正文没有被挤没。

---

### P1 阶段（2 个代码文件，增强）

### T149 后端：05 期第二遍 prompt 带描述

**前置**：T148 完成。

**产出**（2 个文件）

- `app/incremental/context2b.py`（改）：
  - `build_user_prompt` 增加 `description` 与 `parent_context` 参数
  - 新增锚点行：`## 目标描述：…` / `## 所属功能：<名> —— <描述>` / `## 所属模块：<名> —— <描述>`
  - **锚点行 `## {target_label}：{name}` 一字不改**（既有断言依赖）
  - `MAX_DESCRIPTION_IN_PROMPT = 200`（描述截断，防止挤掉关联章节摘要）
- `app/incremental/second_pass.py`（改）：
  - `PointIndex` **新增** `targets` / `parents` 两个字段（**带 `default_factory`，放末尾**）
  - **`names` 字段的类型保持 `dict[key, str]` 不变**（既有断言 `index.names[...] == "提交订单"` 依赖）
  - `build_point_index` 填入新字段；`run_point_pass` 把描述与父级上下文传给 `build_user_prompt`
  - 新增 `baseline_targets` 查询（带父级上下文）——**放在 `app/incremental/context.py`**，
    但**不 import `app.baselines.service`**

> **注意**：如果 `baseline_targets` 放在 `context.py`，则 T149 变成 **3 个文件**
> （`context.py` + `context2b.py` + `second_pass.py`）——**仍在 ≤ 5 的红线内**。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental -q
.\.venv\Scripts\python.exe -m pytest -m "not e2e"     # 全量，只增不减
```

> **实跑核对**：跑一次第二遍，把实际 prompt 打出来看，确认：
> ① 锚点行没变；② 三行描述都在；③ 关联章节摘要**还在**（没被描述挤掉）。

---

### 收尾

### T150 e2e 前台核对 + 收尾回填

**前置**：T145 ~ T149 完成。

**产出**（5 个文件，**0 个代码文件**）

- `tests/e2e/test_baseline_detail_ui.py`（新建）：
  - AC-240（描述完整上屏，逐字断言）/ AC-241（三层都能选）/
    AC-242（来源与标签）/ AC-243（业务名称、无裸 id）/ AC-244（既有按钮全在）
- `tests/incremental/test_baseline_description_context.py`（新建）：
  - P0 的用例 + P1 的用例（索引带描述 / 清单渲染 / 预算分档 / 父级上下文 /
    第二遍 prompt / **越界丢弃不变**）
- `specs/验证约定.md`：§1 现状（后端条数、e2e 条数）+ §5 新增前台核对点
- `PROGRESS.md`：§2 进度看板加 12.6 期 + §3 当前冲刺任务 + §6 欠账登记
- `README.md`：测试条数更新

> 本任务另加 `specs/12.6-baseline-tree-ux/收官总结.md`（新建）——
> 若严格计文件数超 5，则**收官总结挪到 T150 之后单独做**，
> 或与 `README.md` 合并为一次文档提交。

**验证**

```powershell
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline
.\.venv\Scripts\python.exe scripts\run_e2e.py                 # e2e 全量
.\.venv\Scripts\python.exe -m pytest -m "not e2e"            # 后端全量
cd web; npm run build; npm run lint
```

---

## 3. 任务依赖

```
P0:
T145（详情面板）──→ T146（树节点 entity + 摘要）──→ T147（容器布局 + 联动）
                                                            │
                                             （前端可独立验证）  │
                                                            ↓
                                    T148（05 第一遍带描述）──→ P0 完成 ✅
                                                         │
                                                         ↓
                                    T149（05 第二遍带描述）──→ P1 完成 ✅
                                                         │
                                                         ↓
                                                  T150（e2e + 收尾）
```

> **T145~T147（前端）与 T148（后端第一遍）无耦合，可并行**——
> 前端改渲染、后端改 prompt，两边互不依赖。
> 但 `run_e2e.py` 会起服务占用端口，**同一时刻只跑一个 e2e 任务**。

---

## 4. 红线自检清单（每任务完成时逐条核对）

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | **表结构零改动** | `git diff --stat migrations/ app/models/` 为空 |
| 2 | **`app/baselines/` 零改动** | `git diff --stat app/baselines/` 为空 |
| 3 | **后端接口零新增、零修改** | `git diff --stat app/baselines/router.py app/baselines/schemas.py` 为空 |
| 4 | **05 期判定逻辑未变** | `git diff app/incremental/engine.py` 只应看到类型标注改动，**无逻辑行** |
| 5 | **越界丢弃口径不变** | 新用例断言 `OUT_OF_BASELINE` 仍生效 |
| 6 | **`PointIndex.names` 类型未变** | `git diff app/incremental/second_pass.py` 中 `names:` 行不变 |
| 7 | **`app/llm/mock.py` 零改动** | `git diff --stat app/llm/` 为空 |
| 8 | **既有测试零改动** | `git diff tests/` 只应出现**新建**文件，无既有文件被修改 |
| 9 | **树的既有按钮与 testid 全在** | e2e 基线用例全绿 + 新增 AC-244 逐个断言 |
| 10 | **`app/incremental/context.py` 不 import `app.baselines.service`** | `grep "from app.baselines" app/incremental/context.py` 只有 `approval` |
| 11 | **前端零新依赖** | `git diff web/package.json` 为空 |
| 12 | **`web/src/pages/baselineMeta.ts` 零改动** | `git diff --stat web/src/pages/baselineMeta.ts` 为空 |
| 13 | **每任务改动文件 ≤ 5** | `git diff --stat` 数一下 |
| 14 | **零真实 socket** | 全量 pytest 无网络访问 |
| 15 | **内部 id 不进 UI** | 详情面板无 `#数字` / `source_document_id` 字样 |
| 16 | **树的既有按钮与 stopPropagation 一个字节没动** | `git diff -U0 web/src/pages/baselineTreeNodes.tsx` 的**删除行只有 2 行**（import 行 + 返回类型签名），其余全是新增 |

---

## 5. 验证记录

| 任务 | 验证命令 | 结果 |
|---|---|---|
| T145 | `cd web; npm run build; npm run lint` | **构建通过**（`tsc -b` + `vite build` ✓ built in 1.71s）；**lint 0 errors / 36 warnings**（与 12.5 期同数，**零新增**——新文件无告警）；`tsc --listFiles` 确认 `BaselineDetailPanel.tsx` 已进编译程序 |
| T146 | `cd web; npm run build; npm run lint` + `run_e2e.py -k baselines` + 临时前台核对 | **构建通过**（✓ built in 1.67s）；**lint 0 errors / 36 warnings**（与基线同数，**零新增**）；**既有基线 e2e 10 passed**；临时前台核对 **1 passed**（三层摘要都渲染、8+2 个既有按钮全在、单行截断宽度 ≤245px、点「新增功能」仍正常弹窗）；截图 2 张落 `.screenshots/T146/` |
| T147 | `cd web; npm run build; npm run lint` + `run_e2e.py -k baselines` + 临时前台核对 | **构建通过**（✓ built in 1.58s）；**lint 0 errors / 36 warnings**（零新增）；**既有基线 e2e 10 passed**（无回归）；临时前台核对 **2 passed**（三层选中联动、描述完整展示、详情在树右侧、内部 id 不上屏、点按钮不改选中、筛选下拉仍可定位、来源文档显示文档名）；截图 3 张落 `.screenshots/T147/` |
| T148 | `pytest tests\incremental -q` + `pytest tests\baselines -q` | **392 passed**（两目录全绿，既有用例零改动）；**后端全量 1574 passed**（collect 复核 1574，与基线一致）；实跑打印真实 prompt 确认 `- 功能#48814 下单 —— 仅支持手机号`；预算分档实测：无描述 417≤440（0.4 档）/ 有描述 223≤290（0.25 档）/ 兜底 `- 功能#1 长名字` / 纯字符串入参兼容 `—— 未填写描述` |
| T149 | `pytest tests\incremental -q` + 全量 pytest | **392 passed**（两目录全绿）；**后端全量 1574 passed**（collect 复核 1574）；实跑打印第二遍 prompt 确认四行锚点齐全；`names:` 行未动（`test_second_pass_index.py:86` 不破）、`"## 功能点：提交订单"` 锚点未动（`test_second_pass_engine.py:98` 不破） |
| T150 | `run_e2e.py` + 全量 pytest + build/lint | **后端 1586 passed**（1574 + 12）、**e2e 79 passed**（77 + 2）、build 通过、lint **0 errors / 36 warnings**（零新增）；截图落 `.screenshots/T150/` |

---

## 6. 实施中调整的地方（与原计划有出入，以本节为准）

| # | 原计划 | 实际做法 | 原因 |
|---|---|---|---|
| 1 | 详情面板用 `Descriptions` 的 **children** 写法（plan.md §3.3 的示例代码是 children 写法） | **改用 `items` 属性**（`DescriptionsItemType[]`） | 实读 antd 6 源码（`es/descriptions/hooks/useItems.js`）：children 走 `toArray(childNodes).map(node => ({...node.props, key: node.key}))` 转换，**自定义子组件 / fragment 会导致渲染异常**（拿不到 `label` / `children`）；且 `children` 在 antd 6 已标 `@deprecated`，官方推荐 `items` |
| 2 | `DescriptionsItemType` 从 `antd` 根导入 | 改从 `antd/es/descriptions` 深导入 | 实读 `es/index.d.ts`：antd 根**只导出** `Descriptions` / `DescriptionsProps` / `DescriptionsRef`，**没有导出** `DescriptionsItemType` |
| 3 | 详情面板的字段顺序：名称 → 描述 → … | **描述提到第一位**（`span: 2`） | antd 6 的 `useRow` 在一行内 `span` 之和超过 `column` 时会打 dev 警告（`Sum of column 'span' in a line not match 'column'`）。描述放第一位时它单独占满一行（`count` 正好等于 `column=2`，不触发警告），后续字段两两成行 |
| 4 | `BaselineNodeEntity` 类型定义在 `baselineTreeNodes.tsx` | **改定义在 `BaselineDetailPanel.tsx`**，由它 `export` | T145 要能**独立编译**（不依赖 T146 的文件）。类型归属「被选中对象的消费方」——详情面板定义输入契约，树节点渲染只负责把原始对象挂上去 |
| 5 | `DescriptionBrief` 定义在 `baselineTreeNodes.tsx`（plan.md §3.4 的示例代码） | **移到 `BaselineDetailPanel.tsx`** 并 export | 实测 lint 从 36 → **37 warnings**（新增 1 条 `react(only-export-components)`：该文件原本只导出非组件函数，混入组件定义后触发）。文件数红线不允许再开新文件，而 `BaselineDetailPanel.tsx` 里**已经有另一个描述渲染组件 `DescriptionText`**，两者语义同源，放一起最自然 |
| 6 | 摘要用「手写 `textOverflow` 截断」 | 用 `Typography.Text` 的 `ellipsis` | antd 自带实现会加 `ant-typography-ellipsis-single-line` 类并配 `overflow:hidden` + `whiteSpace:nowrap` + `textOverflow:ellipsis`；手写容易漏类，样式与其它 antd 文本不一致 |
| 7 | 摘要的 Tooltip 靠 `ellipsis` 内置 | **显式套 `<Tooltip>`** | antd 6 的 ellipsis 内置 Tooltip 只在**确实溢出**时启用（`isEllipsis` 为真）。显式套一层才能保证「截断时看全文」是确定行为。已实读 `@rc-component/tooltip/es/Tooltip.js`：用 `cloneElement` 实现，**不产生额外 DOM 包裹层**，树节点 DOM 结构不受影响 |
| 8 | 两栏宽度 `flex: '0 0 420px'` + `flex: '1 1 480px'`（plan.md §3.2） | **改 `0 0 400px` + `1 1 300px`** | 实算：420+480+间隙 16 = **916px**，而 1024 视口下卡片内容区只有约 **788px** → 会退化成上下堆叠，"左树右表"直接失效。改 400+300+16 = **716px**，1024 及以上都能并排，更窄才降级堆叠 |
| 9 | 筛选栏放「左栏顶部」（plan.md §3.2 的示例把筛选栏画进左栏 div） | **筛选栏保持顶部全宽**，两栏在它下方 | ① 与 spec §6.1 的 ASCII 示意图一致（工具栏是横贯顶部的一行）；② e2e 的 `_filter_select` 按「搜索框所在 Space」的 xpath ancestor 定位，把工具栏挪进左栏等于换容器，风险没必要冒 |
| 10 | （未提及）再点一次已选中节点 | **`onSelect` 收到空 keys 时直接 return，保持当前选中** | antd `Tree` 单选下再次点击会取消选中。若跟着清空 `selected`，详情面板会突然变空态——用户想看的是"刚才那个东西"，不是"没有东西" |
| 11 | T148 产出 **2 个文件**（`context.py` + `engine.py`） | **实际 3 个**：多改 `app/incremental/second_pass.py`（1 行） | `baseline_index` 的 value 从 `str` 变成结构体后，`second_pass.py:116` 原来把它**直接**塞进 `PointIndex.names`；不取 `.name` 的话，第二遍 prompt 会渲染出 `BaselineTarget(name='提交订单', …)` 这种 repr，直接打破既有断言 `"## 功能点：提交订单" in call.user`。取 `.name` 后 `PointIndex.names` 仍是 `dict[str, str]`，`test_second_pass_index.py:86` 也不破——正好也是 T149 的既定裁决 |
| 12 | `render_baseline_brief(index: dict[key, BaselineTarget])` | **`Mapping[key, BaselineTarget \| str]` + `_as_target()` 归一化** | 既有 `tests/incremental/test_baseline_brief.py:28` 的 `_index()` 返回 `dict[key, str]` 并直接传进来，只接受结构体会**打破既有断言**（红线）。加一层归一化后两条路径渲染口径完全一致。用 `Mapping` 而非 `dict` 是因为它对值类型协变，`dict[str,str]` 天然可赋值 |
| 13 | spec §3.7 定义 `BASELINE_BRIEF_MIN_RATIO = 0.1`（比例下限） | **不落地这个常量**，改为「预算连一行都放不下时，保住第一条的『类型#id 名字』」 | 实测 0.1 < 0.25，只要降档后比例是 0.25，这个「下限」永远不会成为约束——是**死常量**。真正会出事的是另一种情况：`max_chars` 配得小或描述很长时，**一行都放不进去，清单整体消失**（`max_chars=2000` 时预算 500 < 单行最长 515，就会发生）。兜底改成保留 id 与名字、只让步描述——那是模型唯一必须知道的东西 |
| 14 | T149 把父级上下文查询「放 context.py」并注明可能变 3 个文件 | **确实 3 个文件**（`context.py` + `context2b.py` + `second_pass.py`），无额外偏差 | 计划已预判；`baseline_parents` 与 `baseline_index` 同口径、只 import `app.baselines.approval`，无循环依赖 |
| 15 | （未提及）父级上下文是否要过滤 | **`build_point_index` 里用 `if key in targets` 过滤一遍** | `baseline_index` 与 `baseline_parents` 各自做审核驳回过滤，但**两次查询之间理论上可能不一致**（同一事务内一般不会，但没必要赌）。过滤后保证 prompt 里不会出现「索引里没有、却给了它所属功能」的越界上下文 |
