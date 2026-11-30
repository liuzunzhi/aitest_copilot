# 12.6 · 功能基线展示重构 · 规格

> 对齐需求：用户 2026-11-30 实测反馈「功能基线」页面极其反人类——
> 只能看到模块和功能的**标题**（如"账号密码登录"），完全看不到之前填写的
> **description**（如"包含用户名/密码/登录按钮，仅支持手机号"）。
> 如果后续变更为"支持邮箱"，用户根本无从对比；
> **大模型增量分析也会因为缺少描述上下文而给出错误结论**。
> 上游依赖：04-baseline（`baseline_modules` / `baseline_functions` /
> `baseline_feature_points` 三张表，`description` 列早已存在）、
> 05-incremental-analysis（`app/incremental/context.py` 的基线清单）、
> 11-nav-tabs-ux-convergence（项目详情 8 个 Tab、「基线管理」二级子菜单）。
> 本期口径（用户 2026-11-30 拍板）：
> - 布局走**「左树 + 右侧常驻详情面板」**，树的操作按钮**一个不动**；
> - **必须完整展示 description**；
> - 点任意模块 / 功能 / 功能点，右侧面板显示详情、来源、标签；
> - **后端接口不需要改**（现有三个列表接口已返回 `description`），
>   **绝对不动表结构**；
> - 05 期大模型「缺描述」问题**纳入本期**（这是独立的另一条链路）。
> 本文是待 review 的规格，未写任何业务代码。评审通过后才拆任务落地。

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| 本期做什么 | 「功能基线」改**左树 + 右侧常驻详情面板**；description 完整上屏；**并让 description 真正进 05 期大模型的 prompt** |
| 后端接口要改吗 | **不用改**。现有 `GET .../baselines/modules`、`GET .../baselines/functions`、`GET .../baselines/functions/{id}/feature-points` **三个接口的响应体已经带 `description`**，Pydantic schema 与前端 TS 类型也都已声明 |
| 表结构要改吗 | **绝对不改**。`description` 列自 `0012_baseline.py` 建表起就在三张表上（`String(500)` 可空） |
| 05 期大模型缺描述是真的吗 | **是真的**，而且是另一条链路：`app/incremental/context.py::baseline_index` 只 `select(BaselineFunction.id, BaselineFunction.name)`，**`description` 在数据源头就被丢弃**，从未进过 prompt |
| 前端为什么不显示 | **纯前端问题**：`web/src/pages/baselineTreeNodes.tsx` 的三处 `title` JSX 只渲染 `name` + Tag，`description` 字段从未被读取 |
| **交付分两阶段** | **P0 = 5 个代码文件**（前端 3 + 后端 2）、**P1 = 2 个代码文件**。详见 §0.1 |
| AC 编号 | **AC-240 ~ AC-247**（12.5 期最后一号是 AC-239，必须连续） |
| 任务号 | **T145 ~ T150**（12.5 期收尾是 T144） |

### 0.1 文件数预算（本期最硬的约束）

> 用户红线：「单次改动文件 ≤ 5 个」。
> 本方案**按阶段交付**，每个阶段独立满足该约束。

| 阶段 | 任务 | 代码文件 | 清单 |
|---|---|---|---|
| **P0** | T145 ~ T148 | **5** | `BaselineDetailPanel.tsx`（新）、`ProjectBaselineTree.tsx`（改）、`baselineTreeNodes.tsx`（改）、`app/incremental/context.py`（改）、`app/incremental/engine.py`（改） |
| **P1** | T149 | **2** | `app/incremental/context2b.py`（改）、`app/incremental/second_pass.py`（改） |
| — | T150 | 0 代码 | 新建 e2e 用例 + 文档回填 |

**P0 单独交付即可兑现用户诉求 #1 #2 #3**（左树右表、description 完整上屏、
保留全部操作按钮）+ **05 期第一遍 prompt 带描述**（这是"比对质量"的**主战场**，
见 §1.3）。P1 补上第二遍（2b-2 按点分治）的描述，属于增强。

---

## 1. 背景与问题

### 痛点 1（核心）：description 完全不上屏

用户的原话：

> 「现在的『功能基线』页面极其反人类：只能看到模块和功能的标题（如"账号密码登录"），
> 完全看不到我之前填写的 description（描述）（比如"包含用户名/密码/登录按钮，仅支持手机号"）。
> 如果后续变更为"支持邮箱"，我根本无从对比。」

**现状盘点**（已逐行核对代码）：

| 层 | `description` 状态 |
|---|---|
| 数据库 | `app/models/baseline.py:58 / :94 / :151` —— 三张表**都有** `description: Mapped[str \| None] = mapped_column(String(500), nullable=True)` |
| 迁移 | `migrations/versions/0012_baseline.py:54 / :93 / :166` —— 建表时就有，**本期零迁移** |
| 后端服务层 | `app/baselines/service.py:302`（模块）、`:564`（功能）、`:768`（功能点）—— **三个列表接口都返回** |
| 后端 schema | `app/baselines/schemas.py:77`（`ModuleOut`）、`:164`（`FunctionOut`）、`:152`（`FeaturePointOut`）—— **都已声明** |
| 前端 TS 类型 | `web/src/api/index.ts:361 / :374 / :394` —— **都已声明** `description: string \| null` |
| **前端渲染** | `web/src/pages/baselineTreeNodes.tsx` —— ❌ **三处 `title` JSX 一个都没渲染**，字段从未被读取 |

**结论**：这是**纯前端渲染缺陷**，不是数据缺失。修好它不需要碰后端一行代码。

### 痛点 2：没有"点开看详情"的地方

当前树节点上只挂了操作按钮（新增 / 重命名 / 迁移 / 归档 / 删除 / 标签），
**没有任何地方能看到一个对象的完整画像**：描述、来源、版本、标签。
用户想看描述，只能打开「重命名」弹窗——但那个弹窗是**改**用的，不是**看**用的，
而且模块的"重命名"按钮在功能节点上根本不存在。

### 痛点 3：05 期大模型的比对质量确实受损（**独立于 UI 的另一条链路**）

用户的判断是：「大模型增量分析也会因为缺少描述上下文而给出错误结论。」
**这个判断经代码核对成立**，但机制与痛点 1 不同：

`app/incremental/context.py:123-143` 的 `baseline_index()`：

```python
functions = session.execute(
    select(BaselineFunction.id, BaselineFunction.name).where(   # ← 只有 name
        BaselineFunction.project_id == project_id,
        BaselineFunction.status == "active",
        BaselineFunction.module_id.in_(module_ids),
    )
).all()
```

`description` **在 SQL SELECT 列表里就不存在**，后面 `render_baseline_brief()`
渲染出来的每一行是：

```
- 功能#10096 用户扫码登录
```

模型只看到「有一个叫"用户扫码登录"的东西」，看不到「它包含用户名/密码/登录按钮，
仅支持手机号」。于是模型判断"本章说支持邮箱，算不算变更"时**没有任何依据**，
只能靠名字瞎猜——这正是用户说的"给出错误结论"。

> **关键区分（必须在评审时确认）**：
> **光改前端 UI 并不能让大模型拿到描述。** 前端改的是"人看得到"，
> 后端改的是"模型看得到"。这两件事都要做，缺一不可。

### 1.3 为什么第一遍是"比对质量"的主战场

05 期的两遍职责不同：

| | 第一遍（章节 → 结论） | 第二遍（2b-2 按点分治） |
|---|---|---|
| 干什么 | 拿每个章节跟基线**对照**，标 `changed` / `affected` / `unchanged` | 对**证据矛盾**的目标做最终裁决 |
| 有没有基线清单 | **有**（`## 可对照的基线目标`） | **没有**（只有当前目标的局部结论 + 关联章节） |
| **缺描述的后果** | **模型看不到基线的原始定义 → 直接判错标签**（用户说的"错误结论"就在这里） | 模型看不到目标是什么 → 裁决依据不足 |
| 本期 | **P0 修** | **P1 修**（增强） |

用户描述的场景是"后续变更为支持邮箱，我无从对比"——这**正是第一遍**的职责：
章节变了，模型要拿它跟基线比。**基线清单里没有描述，第一遍的结论就是错的。**

### 痛点 4：同源问题存在于 07 / 10 期（本期**不做**，只登记）

- 07 期 `app/test_points/context.py:92` `render_target_brief` —— 同样只给 name；
- 10 期 `app/process_baselines/service.py:996` `_render_linkable_targets` —— 同样只给 name。

本期**只修 05 期**（用户痛点直指增量分析）。07 / 10 登记为欠账，见 §11。

---

## 2. 范围

### 2.1 本期做

| 能力 | 说明 |
|---|---|
| **左树 + 右侧常驻详情面板** | 树在左（固定 420px），详情面板常驻在右。**树的全部操作按钮一个不动** |
| **description 完整上屏** | 详情面板里 **description 占一整行、完整展示、不截断**（换行 `whiteSpace: pre-wrap`） |
| **节点点击即选中** | 点树节点 → 右侧面板切到该对象的详情；模块 / 功能 / 功能点三级都支持 |
| **详情面板展示来源** | 来源类型（手工添加 / 文档解析）、来源章节标题、来源方式（文档反推 / 增量分析新增） |
| **详情面板展示标签** | 功能 / 功能点级标签，用 `LABEL_TYPE_META` 的中文与颜色 |
| **详情面板展示版本 / 状态** | 功能的 `version_no`（第 N 版）、`moved_from_module_id`（来自哪个模块） |
| **空态引导** | 未选中任何节点时，右侧显示引导文案 |
| **05 期第一遍清单带描述** | 清单渲染成 `功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号` |
| **05 期第二遍 prompt 带描述**（P1） | 目标自身的描述 + 所属功能 / 模块的描述 |

### 2.2 本期不做（红线，违反即返工）

| 不做 | 为什么 |
|---|---|
| **不改表结构** | `description` 列早已存在（`0012_baseline.py`），本期**零迁移**、零 ORM 改动 |
| **不改后端三个列表接口的响应体** | 已经返回 `description` 了，改了就是噪音 |
| **不新增"功能基线整树"接口** | 前端现有"三个扁平列表拼树 + 功能点懒加载"的方式继续用。新增接口要重写全部 e2e 的树定位，收益为零 |
| **不把树的行改成表格** | 会丢掉模块 / 功能 / 功能点的从属关系，且打破现有 8 条基线 e2e 的树定位逻辑 |
| **不改树的任何操作按钮** | 新增 / 删除 / 迁移 / 打标签 / 归档全部保留原样、原 testid |
| **不展示"来源版本号"** | `DocumentItem.active_version` 只有**当前活跃版本**，而基线记录的是推导当时的版本，对不上会误导。文档名 + 章节标题已经够用 |
| **不改 `source_document_id` 等追溯字段的只读性** | AC-63 红线延续：来源只展示，不可编辑 |
| **不动 05 期的判定逻辑与错误码** | 字段校验、标签分类、丢弃规则（AC-79 越界丢弃）、错误码全部原样。本期只改"喂给模型什么" |
| **不改 `app/llm/mock.py`** | Mock 只按 system prompt 前缀分流，不解析 user 内容，**不会因 prompt 多了描述而失效** |
| **不改 07 / 10 期的同类问题** | 本期只修 05 期，其余登记欠账（§11） |
| **不引入新前端依赖** | `web/package.json` 不动 |
| **不改既有测试的期望值** | 既有 1574 条 pytest + 77 条 e2e 一条不删、不改断言 |
| **任何测试不允许产生真实 socket** | 沿用既有约定 |

### 2.3 与上游的兼容约束

1. **上游 schema 改动：零**。三张基线表一列不加、一列不改，迁移 head 保持 `0028`。
2. **05 期 prompt 形状变更**：`user` 文本内容变了（多了描述），但**开头锚点不变**
   （仍以 `template.user_prompt` 开头，`## 可对照的基线目标` 段仍在），AC-78 的契约不破。
3. **既有断言的兼容**：05 期既有断言用的是**子串包含**
   （`"功能#10096 用户扫码登录" in brief`），描述**追加在 name 之后同一行**，断言仍成立。
   第二遍的 `"## 功能点：提交订单" in call.user` 同理——描述走**新增的行**，不改锚点行本身。
4. **前端 e2e 零回归**：树的 DOM 结构、操作按钮、testid **全部不变**，
   只在树旁边**多挂一块详情面板**。现有 8 条基线 e2e 用例的定位逻辑全部有效。

---

## 3. 业务语义裁决

### 3.1 布局：左树 + 右侧**常驻**面板，不是抽屉

**裁决：右侧常驻详情面板。**

| 方案 | 看描述的操作成本 | 对比多个对象 | 新增交互模式 | e2e 回归风险 |
|---|---|---|---|---|
| **左树 + 常驻面板**（采纳） | 1 次点击 | **并排对照，零额外成本** | 无 | 无 |
| 左树 + 点击弹抽屉 | 1 次点击 + 关闭 | 要来回开合 | 有（抽屉状态） | 低 |
| 列表 + 详情抽屉 | 1 次点击 + 关闭 | **丢失树形层级** | 有 | **高**（8 条 e2e 全废） |

「左树右表」的形态：左侧是 `Tree`（保持不变），右侧是 `Descriptions` 表格——
**"表"指的就是这个 Descriptions 详情表**，与用户说的「左树右表」完全吻合。

### 3.2 详情面板的展示口径

**裁决：用 `Descriptions` 表格形态**（抄
[processBaselineColumns.tsx:269-301](../../web/src/pages/processBaselineColumns.tsx) 的
`ProcessScenarioMetaView` 样板——10 期已验证过的只读详情块）。

理由：`Descriptions` 是 antd 6 原生的表格语义，天然是"左树右表"的右半边，
且 `bordered` + `column={2}` 在窄屏能自动降列，比自定义 flex 布局省事。

### 3.3 详情面板展示哪些字段

**裁决：按层级差异化，但三层的 description 都必须有。**

| 层级 | 展示字段 |
|---|---|
| **模块** | 名称 / **描述** / 来源类型 / 功能数 / 排序 / 状态 / 创建时间 |
| **功能** | 名称 / **描述** / 所属模块 / 来源类型 / 版本号 / 标签 / 迁移来源模块 / 状态 / 创建时间 / **来源追溯**（文档名、章节标题、来源方式） |
| **功能点** | 名称 / **描述** / 所属功能 / 来源类型 / 标签 / 状态 / 创建时间 / **来源追溯** |

### 3.4 来源追溯的展示口径：**用业务名称，不用内部 ID**

**裁决：追溯字段按"能拿到业务名称就用名称，拿不到就不显示这一行"的规则展示。**

依据 `ui-internal-id-hiding` 准则：内部主键（`source_document_id` = 14）
**绝不进入主流程 UI**，用户识别实体靠业务名称。

| 字段 | 展示方式 |
|---|---|
| `source_chapter_title` | **直接展示**（本来就是业务名称，如"1.2 登录流程"） |
| `source_document_id` | **转成文档名**（用已有的 `listDocuments(projectId)` 做 id → name 映射）；查不到就**不显示这一行**（不显示 `文档 #14` 这种裸 ID） |
| `source_version_id` | **不展示**（见 §2.2） |
| `source_chapter_id` | **不单独展示**（`source_chapter_title` 已经承载了章节身份，重复且暴露 ID） |
| `source_method` | 翻成中文：`baseline_reverse` → `文档反推`，`incremental_new` → `增量分析新增` |
| `source_analysis_id` | **不展示**（内部 ID，且本期无写入方——04 期预留列） |

**为什么不在后端补"文档名"字段**：前端已有 `listDocuments(projectId)` 这个现成接口，
补后端字段要改 schema + service + 三个接口的响应体，**违反"后端不改"的红线**，收益却为零。

### 3.5 `description` 为空时怎么办

**裁决：显示「未填写描述」，不留空白。**

空白行会让人误以为"系统没加载出来"，明确写「未填写描述」才能区分
"作者没写"和"系统没取到"。

### 3.6 05 期第一遍清单的描述怎么渲染

**裁决：追加在 name 之后，同一行内，用 ` —— ` 分隔。**

```
- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
- 功能#10097 账号密码登录 —— 未填写描述
```

**为什么不用换行另起一段**：

| 方案 | 既有断言 `"功能#10096 用户扫码登录" in brief` | 渲染可读性 | 截断逻辑 |
|---|---|---|---|
| **同一行追加**（采纳） | ✅ **不破**（子串仍在） | 好 | 不变（按行累计字符） |
| 换行另起一段 | ⚠️ 描述行会插在下一个目标行中间，顺序失控 | 差 | 要重写 |

> `render_baseline_brief` 的排序是 `sorted(index.items())`——按 key 排序，
> **同一次分析渲染结果稳定**（可复现）。改成 dataclass 后排序键不变，**稳定性不变**。

### 3.7 05 期第一遍的字符预算

**裁决：清单预算比例按"清单里有没有带描述"分档，并设下限。**

现状：`BASELINE_BRIEF_MAX_RATIO = 0.4`，清单最多占输入预算的 40%，
剩下 60% 留给章节正文。

问题：加上描述后每行长度可能翻数倍，清单会**吃掉绝大部分预算**，
章节正文被挤没——而正文恰恰是模型判断的**依据**
（`engine.py:166` 已经在超限时记 WARN 并截断正文）。

| 常量 | 值 | 含义 |
|---|---|---|
| `BASELINE_BRIEF_MAX_RATIO` | `0.4`（**不变**） | 无描述时的比例（既有断言依赖） |
| `BASELINE_BRIEF_MAX_RATIO_WITH_DESC` | `0.25` | 有描述时的比例 |
| `BASELINE_BRIEF_MIN_RATIO` | `0.1` | 比例下限，防止描述极长时清单整个消失 |

> 具体计算式见 [plan.md §2.6](./plan.md)。

### 3.8 05 期第二遍的描述怎么给（P1）

**裁决：目标自身的描述 + 所属功能 / 模块的描述，都给。**

第二遍（2b-2）是"针对单个目标做裁决"，模型需要知道：
1. **目标自己是什么**（`## 功能点：提交订单` → 补 `## 目标描述：...`）；
2. **它在什么上下文里**（所属功能的描述、所属模块的描述）——
   只看目标自身描述不够，因为"支持邮箱"是否算变更，取决于这个功能整体的定义。

第二遍**没有基线清单**（只有当前目标的局部结论 + 关联章节），
所以描述是**唯一的业务上下文来源**，必须给全。

**锚点行本身不改**（`## 功能点：提交订单` 仍是那一行），描述走**新增的行**，
保证 `"## 功能点：提交订单" in call.user` 的既有断言不破。

### 3.9 判定逻辑与越界丢弃口径不变

**裁决：一行判定逻辑都不改。**

`engine.py:217` 的 `if key not in index`（AC-79 越界丢弃）——
`index` 的 **key 集合完全不变**（还是 `(target_type, target_id)`），
只是 value 从 `str` 变成携带 name + description 的结构。
**实现要点**：`key in index` 的语义**不变**。

---

## 4. 数据模型

**本期零变更。**

| 表 | 变更 |
|---|---|
| `baseline_modules` | **无** |
| `baseline_functions` | **无** |
| `baseline_feature_points` | **无** |
| `baseline_labels` | **无** |
| 迁移 | **无**（head 保持 `0028`） |
| ORM (`app/models/baseline.py`) | **无** |

`description` 列的现状（本期只读，不动）：

```python
# app/models/baseline.py:58  (BaselineModule)
description: Mapped[str | None] = mapped_column(String(500), nullable=True)
# app/models/baseline.py:94  (BaselineFunction)
description: Mapped[str | None] = mapped_column(String(500), nullable=True)
# app/models/baseline.py:151 (BaselineFeaturePoint)
description: Mapped[str | None] = mapped_column(String(500), nullable=True)
```

---

## 5. 后端接口

### 5.1 结论：**不需要新增、不需要修改任何接口**

**现有三个接口的响应体已经带 `description`**，逐字列出（这是用户明确要求在 plan.md 里说清楚的）：

#### ① `GET /api/projects/{project_id}/baselines/modules`

响应（`Page[ModuleOut]` 信封）：

```json
{
  "items": [
    {
      "id": 12,
      "name": "账号模块",
      "description": "包含登录、注册、找回密码",
      "sort_order": 0,
      "source_type": "manual",
      "status": "active",
      "function_count": 3,
      "created_at": "2026-11-20T10:00:00"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 200
}
```

> `description` 来自 `app/baselines/service.py:302`，schema 声明在
> `app/baselines/schemas.py:77`（`description: str | None = None`）。

#### ② `GET /api/projects/{project_id}/baselines/functions`

响应（`Page[FunctionOut]` 信封）：

```json
{
  "items": [
    {
      "id": 10096,
      "module_id": 12,
      "module_name": "账号模块",
      "name": "账号密码登录",
      "description": "包含用户名/密码/登录按钮，仅支持手机号",
      "version_no": 1,
      "source_type": "manual",
      "status": "active",
      "moved_from_module_id": null,
      "source_document_id": null,
      "source_version_id": null,
      "source_chapter_id": null,
      "source_chapter_title": null,
      "source_method": null,
      "source_analysis_id": null,
      "label_types": ["unchanged"],
      "feature_point_count": 2,
      "feature_point_label_count": 0,
      "created_at": "2026-11-20T10:05:00"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 200
}
```

> `description` 来自 `app/baselines/service.py:564`，schema 声明在
> `app/baselines/schemas.py:164`。
> **注意**：`source_document_id` / `source_version_id` / `source_chapter_id`
> 这些追溯字段**接口已经返回了**——但按 §3.4 的口径，前端要把 id 换成业务名称再展示。

#### ③ `GET /api/projects/{project_id}/baselines/functions/{function_id}/feature-points`

响应（**裸数组**，无分页信封）：

```json
[
  {
    "id": 5630,
    "function_id": 10096,
    "name": "扫码入口",
    "description": "首页右上角扫一扫图标",
    "source_type": "manual",
    "status": "active",
    "label_types": [],
    "created_at": "2026-11-20T10:06:00"
  }
]
```

> `description` 来自 `app/baselines/service.py:768`，schema 声明在
> `app/baselines/schemas.py:152`。

### 5.2 「获取树形结构的接口」到底有没有？

**没有**。项目里**不存在**「功能基线整树」接口。

现状是前端用**三个扁平列表接口**自己拼树（[ProjectBaselineTree.tsx:97-122](../../web/src/pages/ProjectBaselineTree.tsx)）：

```
GET .../baselines/modules?status=active&page_size=200   →  全部模块
GET .../baselines/functions?status=active&page_size=200 →  全部功能（带 module_id）
     └─ 功能点按需懒加载：展开功能节点时 rc-tree 触发 loadData
        GET .../baselines/functions/{id}/feature-points  →  该功能下的功能点
```

**唯一返回整棵树的接口**是
`GET .../baselines/reviews/{revision_id}/tree`（审核用的待审树），
它的 `ReviewTreeNode` **也已经带 `description`**（`app/baselines/schemas.py:236-245`），
但那是**审核快照树**，不是日常编辑用的结构树，**本期不碰**。

### 5.3 05 期改的是"喂给模型什么"，不是接口

本期后端唯一的改动在 `app/incremental/` 内部：
`baseline_index` 的查询多取一列 `description`，`render_baseline_brief` 多渲染一段文字。

**没有新接口、没有新错误码、没有审计变更、没有权限变更。**

---

## 6. 前端

### 6.1 布局（左树 + 右表）

```
┌──────────────────────────────────────────────────────────────────┐
│ [搜索功能名] [标签类型▾] [来源类型▾] [新增模块] [从文档推导] [刷新] [状态▾] │
├────────────────────────────┬─────────────────────────────────────┤
│  ▼ 账号模块  (3 个功能)      │  账号密码登录                        │
│    ▼ 账号密码登录  第1版 手工 │  ─────────────────────────────────  │
│        扫码入口   手工        │  所属模块  账号模块                 │
│        手机号登录  手工       │  描述                               │
│    ▶ 邮箱注册    第2版 文档解析 │  包含用户名/密码/登录按钮，仅支持手机号 │
│      邮箱验证码   手工        │  ─────────────────────────────────  │
│                              │  来源类型  手工添加                 │
│                              │  版本      第 1 版                   │
│                              │  标签      无变化                   │
│                              │  来源文档   支付需求.docx            │
│                              │  来源章节   1.2 登录流程            │
│                              │  来源方式   文档反推                │
│                              │  创建时间  2026-11-20 10:05         │
└────────────────────────────┴─────────────────────────────────────┘
      ↑ 左：现有 Tree，零改动        ↑ 右：新增 Descriptions 详情面板
```

- 左树宽度：**固定 420px**（`flex: '0 0 420px'`），详情面板自适应剩余宽度；
- 窄屏**上下堆叠**——用 CSS `flex-wrap` 实现，不引依赖；
- 详情面板**常驻**，不弹不关。

### 6.2 详情面板的数据来源

**关键点：详情面板的数据全部来自前端已有的 state，零新增请求**（文档名映射除外）。

| 选中对象 | 数据来源 |
|---|---|
| 模块 | `modules[]` 里那一项（已有 `BaselineModule`） |
| 功能 | `functions[]` 里那一项（已有 `BaselineFunction`） |
| 功能点 | `points[functionId][]` 里那一项（已有 `BaselineFeaturePoint`） |

**文档名映射**：用已有的 `listDocuments(projectId)`（**1 次请求**）拿
`DocumentItem[]`（含 `id` / `name`）做 id → name 映射。
**只在存在 `source_document_id` 时才请求**——手工建的对象该字段是 `null`，不发无谓请求。

### 6.3 组件拆分

依据 `specs/验证约定.md §4.3` 的 **400 行阈值**：
`ProjectBaselineTree.tsx` 已经 **579 行**、`ProjectBaselineTreeDialogs.tsx` 已经 **623 行**，
**都超标**。本期如果继续往里塞代码会进一步恶化。

| 文件 | 动作 | 职责 |
|---|---|---|
| `web/src/pages/ProjectBaselineTree.tsx` | **改**（已 579 行，**只做加法**：布局 + 选中 + 文档名） | 容器：数据加载 + 筛选 + 写操作 + 树 + 两栏布局 |
| `web/src/pages/BaselineDetailPanel.tsx` | **新建** | 详情面板（`Descriptions` 渲染，含来源追溯的业务名称映射） |
| `web/src/pages/baselineTreeNodes.tsx` | **改** | 树的节点渲染（挂 `entity` + description 摘要） |
| `web/src/pages/baselineMeta.ts` | **不动** | 复用现有的 `SOURCE_TYPE_OPTIONS` / `LABEL_TYPE_META`；`SOURCE_METHOD_META` 放在详情面板文件里（**只有它用**） |

> **不做的事**：不重写 `ProjectBaselineTree.tsx`、不拆 `ProjectBaselineTreeDialogs.tsx`。
> 把 579 行的文件拆到 400 行以下是另一个话题（登记为欠账），本期不做，避免扩大回归面。

### 6.4 树节点上的 description 行内摘要

**裁决：树节点上只显示 description 的**单行截断摘要**（Tooltip 看全文），
完整描述在右侧详情面板。**

理由：树节点已经有 4~6 个 Tag 了，再塞一段描述会把树撑爆
（尤其功能节点有「新增功能点/标签/删除」三个按钮 + 版本 + 来源 + 标签 Tag）。
单行摘要 + Tooltip 是"扫一眼知道有没有描述"的平衡点。

```
▼ 账号模块  (3 个功能)  包含登录、注册、找回密码        ← 摘要（省略号截断）
  ▼ 账号密码登录  第1版 手工  包含用户名/密码/登录按钮…  ← 摘要
```

- 摘要渲染：`Typography.Text type="secondary"` + `ellipsis` + `Tooltip` 全文；
- **摘要不参与树的 DOM 断言**——现有 e2e 用 `has_text` 定位节点（包含匹配），
  多一段文字不影响；但**必须加 `data-testid` 单独标记**，供新 e2e 精确定位。

### 6.5 data-testid

| testid | 说明 | 阶段 |
|---|---|---|
| `baseline-detail-panel` | 详情面板容器 | P0 |
| `baseline-detail-empty` | 未选中时的空态 | P0 |
| `baseline-detail-title` | 详情面板的标题（对象名称） | P0 |
| `baseline-detail-description` | **描述正文**（e2e 精确断言 description 是否完整上屏） | P0 |
| `baseline-detail-source-document` | 来源文档名（业务名称） | P0 |
| `baseline-detail-source-chapter` | 来源章节标题 | P0 |
| `baseline-detail-labels` | 标签区 | P0 |
| `baseline-node-desc-{type}-{id}` | 节点上的 description 摘要（`type` ∈ `module` / `function` / `feature_point`） | P0 |

> **既有 testid 一个不动**：新增 / 重命名 / 迁移 / 归档 / 删除 / 标签 /
> 新增功能 / 新增功能点 全部保持原样，8 条基线 e2e 零改动。

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单（**零处**）

| # | 位置 | 现状 | 为什么过期 | 改成 |
|---|---|---|---|---|
| — | — | — | **不存在**：本期不改变任何既有契约 | **不改** |

**逐条核对结论**：

| 既有断言 | 是否受影响 | 原因 |
|---|---|---|
| `tests/incremental/test_baseline_brief.py:40` `assert "功能#10096 用户扫码登录" in brief` | **不破** | 描述追加在 name **之后同一行**，子串仍在 |
| `tests/incremental/test_baseline_brief.py:76` `assert len(brief) <= int(1000 * BASELINE_BRIEF_MAX_RATIO) + 40` | **不破** | 该用例的 index 全是 `f"功能{i}"`（**无描述**）→ 走 0.4 档 |
| `tests/incremental/test_baseline_brief.py:100` `assert f"功能#{function_id} 下单" in request.user` | **不破** | 同上，子串包含 |
| `tests/incremental/test_second_pass_engine.py:98` `assert "## 功能点：提交订单" in call.user` | **不破** | 描述走**新增的行**，锚点行本身不变 |
| `tests/incremental/test_second_pass_engine.py:101` `assert "## 功能：退款" not in call.user` | **不破** | 本期不给第二遍加"全部目标"的描述，只给当前目标的 |
| `tests/incremental/test_second_pass_index.py:86` `assert index.names[...] == "提交订单"` | **不破** | `PointIndex.names` **类型不变**（新增并行字段），见 [plan.md §2.9](./plan.md) |
| `tests/baselines/test_review_items.py:439` `assert ("function", id) in index` | **不破** | key 集合不变，只改 value 类型 |
| 8 条基线 e2e（`tests/e2e/test_baselines_ui.py`） | **不破** | 树的 DOM 结构与 testid 不变 |

> **既有测试零改动。** 若实现过程中发现某条既有断言真的破了，
> **先停下来向用户说明**，确认是"契约真的变了"还是"实现写错了"，**严禁静默改断言**。

### 7.2 AC 清单

### AC-240 详情面板与 description 完整上屏

**给定** 项目管理员在「项目详情 → 基线管理 → 功能基线」下建了模块「账号模块」
（描述「包含登录、注册、找回密码」）与功能「账号密码登录」
（描述「包含用户名/密码/登录按钮，仅支持手机号」）
**当** 点击树上的「账号密码登录」节点
**则** 右侧详情面板出现，且描述区**完整展示**「包含用户名/密码/登录按钮，仅支持手机号」，
一字不截断。

### AC-241 模块 / 功能点同样可看详情

**给定** 上述结构下还有一个功能点「扫码入口」（描述「首页右上角扫一扫图标」）
**当** 依次点击模块节点、功能节点、功能点节点
**则** 详情面板三次都切换到对应对象，且**三个层级的 description 都完整展示**。

### AC-242 详情面板展示来源与标签

**给定** 一个 `source_type='document_derived'`、带 `source_chapter_title='1.2 登录流程'`
与 `source_document_id` 的功能，且它在快照上有「变更」标签
**当** 选中该功能
**则** 详情面板展示：来源类型「文档解析」、来源章节「1.2 登录流程」、标签「变更」、版本「第 N 版」。

### AC-243 追溯信息用业务名称，不暴露内部 ID

**给定** 一个带 `source_document_id=14` 的功能
**当** 选中它并查看详情面板
**则** 详情面板显示的是**文档名**（业务名称），
**不出现** `14` / `#14` / `source_document_id` 这类内部主键字样。

### AC-244 全部现有操作按钮保留

**给定** 任意模块 / 功能 / 功能点节点
**当** 查看树节点
**则** 新增功能、重命名、迁移功能、归档、删除、新增功能点、标签
等**全部既有按钮与 testid 仍在**（逐个核对 AC-62 ~ AC-74 的原有断言）。

### AC-245 05 期第一遍清单带描述

**给定** 基线里有一个描述为「仅支持手机号」的功能
**当** 跑增量分析第一遍
**则** 模型的 `user` prompt 的「可对照的基线目标」清单里，
该功能行**含**「仅支持手机号」；且**章节正文仍有足够空间**（未被清单挤没）。

### AC-246 05 期第二遍 prompt 带描述（P1）

**给定** 一个描述为「仅支持手机号」的功能点
**当** 跑增量分析第二遍
**则** 模型的 `user` prompt 含该功能点的描述，且**含其所属功能的描述**；
锚点行 `## 功能点：<name>` 保持不变。

### AC-247 判定逻辑不变 + 零回归

**给定** 模型返回了一个不在基线索引里的 `target_id`
**当** 跑增量分析
**则** 该结论**仍被 AC-79 的越界丢弃规则丢弃**（错误码 `OUT_OF_BASELINE`），
与改造前完全一致。
且全量 pytest **≥ 1574 passed**、e2e **≥ 77 passed**、
`npm run build` 通过、`npm run lint` **0 errors**；
迁移 head 仍是 `0028`；`app/models/baseline.py` 与 `migrations/` **零改动**。

---

## 8. 非功能

| 维度 | 要求 |
|---|---|
| 性能 | 详情面板**零新增请求**（数据来自已有 state）；文档名映射**1 次** `listDocuments`，且**仅在有 `source_document_id` 时**请求 |
| 兼容性 | 浏览器：Chrome / Edge 最新两个大版本；最小宽度 1280px（窄屏降级为上下堆叠） |
| 可访问性 | 详情面板用 `Descriptions`（语义化表格）；描述区 `data-testid` 可被 e2e 精确定位 |
| 提示语 | 全部中文；描述为空统一显示「未填写描述」 |
| 不引入新依赖 | `web/package.json` 不动 |

---

## 9. 依赖与影响

### 上游 schema 改动声明

**本期零表结构改动。** 三张基线表的 `description` 列自 `0012_baseline.py` 起就存在。

### 影响清单

| 位置 | 改动 | 阶段 | 为什么 |
|---|---|---|---|
| `web/src/pages/BaselineDetailPanel.tsx` | 新建 | P0 | 详情面板 |
| `web/src/pages/ProjectBaselineTree.tsx` | 改：两栏布局 + 选中状态 + 文档名映射 | P0 | 主战场 |
| `web/src/pages/baselineTreeNodes.tsx` | 改：挂 `entity` + 描述摘要 | P0 | 树节点渲染 |
| `app/incremental/context.py` | 改：索引带描述 + 清单渲染 + 预算分档 | P0 | 05 期第一遍 |
| `app/incremental/engine.py` | 改：**仅类型标注 2 行** | P0 | 05 期第一遍 |
| `app/incremental/context2b.py` | 改：prompt 带描述锚点 | P1 | 05 期第二遍 |
| `app/incremental/second_pass.py` | 改：`PointIndex` 加并行字段 + 传参 | P1 | 05 期第二遍 |
| `app/baselines/*` | **零改动** | — | 接口已够 |
| `app/models/*` | **零改动** | — | 表结构不动 |
| `migrations/*` | **零改动** | — | 无新迁移 |
| `web/src/pages/baselineMeta.ts` | **零改动** | — | 复用现有导出 |

---

## 10. 风险与规避

| 风险 | 影响 | 规避 |
|---|---|---|
| 详情面板把树挤扁 | 树节点上的按钮点不到 | 左树固定 420px + 详情自适应；窄屏降级为上下堆叠 |
| 描述进 prompt 后清单超预算 | 章节正文被挤没，模型拿不到内容 | 按 §3.7 分档（0.4 → 0.25，下限 0.1）+ 保留省略行 |
| 既有 e2e 树定位被详情面板干扰 | 8 条基线 e2e 挂 | 详情面板**在树右侧**，不覆盖树；`has_text` 定位不受影响 |
| 第二遍 prompt 变长 | 单目标裁决的输入超限 | 描述锚点**截断到 200 字**；`max_chars` 截断逻辑不变（只截尾部摘要） |
| `PointIndex` 加字段波及既有构造 | 既有测试红 | 新字段带 `default_factory` 且**放末尾**；`names` 类型**不变** |
| 详情面板触发额外请求拖慢页面 | 首屏变慢 | 文档名映射**条件请求**（无 `source_document_id` 时不发），结果缓存进 state |
| 节点摘要挤掉操作按钮 | 按钮换行 | `<Space wrap>` 已存在；摘要限宽 240px + `ellipsis` |

---

## 11. 后续期（明确不在本期）

| 能力 | 说明 |
|---|---|
| 07 期测试点的目标清单也带描述 | 同源问题，`app/test_points/context.py:92` `render_target_brief` |
| 10 期流程基线的关联目标也带描述 | 同源问题，`app/process_baselines/service.py:996` |
| 描述的富文本 / Markdown 渲染 | 本期是纯文本 `pre-wrap` |
| 描述全文检索 | 现在关键词只搜功能名（`fn.name`），不搜描述 |
| 「来源版本号」展示 | 需要按 `source_version_id` 精确取版本号（多一次请求），本期砍掉 |
| 把 `ProjectBaselineTree.tsx` 拆到 400 行以下 | 现状 579 行，超 `验证约定 §4.3` 阈值；本期只做加法不重构 |
| 列表 + 详情抽屉布局 | 本期选左树右表 |

### 欠账登记（收尾时写进 PROGRESS.md §6）

1. **07 / 10 期同类问题**：`description` 没进这两期的模型 prompt。
2. **关键词搜索不覆盖描述**：`ProjectBaselineTree.tsx:143` 只搜 `fn.name`。
3. **`ProjectBaselineTree.tsx` 579 行超阈值**，`ProjectBaselineTreeDialogs.tsx` 623 行超阈值。
