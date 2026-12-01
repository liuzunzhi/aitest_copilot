# 12.8 · 功能基线详情面板体验优化 · 规格

> 对齐需求：用户 2026-12-01 提出「先做界面的体验优化（记为 12.8 期）」，
> 两件事：① 详情面板里三个结构化字段**分点渲染**（带背景色圆形序号）；
> ② 增加【来源】按钮，悬浮显示**黑气泡溯源**（对齐用户截图）。
> 上游依赖：04-baseline（三级结构 + 文档推导）、12.6（详情面板）、12.7（三个结构化字段）。
> 本文是待 review 的规格，**未写任何业务代码**。评审通过后才拆任务落地。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | 详情面板两处体验升级：① `ui_elements` / `constraints` / `expected_results` 解析成条目逐行渲染；② 三层详情各加【来源】按钮，悬浮黑气泡展示溯源一句话 |
| **后端接口改不改** | **要改，但是最小面**：`FeaturePointOut` 加 2 个只读字段（`source_document_id` / `source_method`）+ `list_feature_points` 的 dict 加 2 个键 + 路由 2 处构造透传。**零迁移、零表结构、零业务逻辑、零新路由、零新错误码** |
| **表结构改不改** | **不改**。迁移 head 保持 **`0030`**，本期**零迁移文件** |
| **前端要额外请求吗** | **不需要**。文档 id → 文档名的映射**早已存在**：`ProjectBaselineTree.tsx:529-543` 已用一次 `listDocuments` 建好 `documentNames` 传给面板。本期不新增任何 `GET` |
| **AC 编号** | **AC-258 ~ AC-271**（12.7 期最后一号是 AC-257，必须连续；**AC-265 是 T162.5 热修**、**AC-266~270 是 T164 树瘦身**、**AC-271 是 T168 三层编辑**，均为用户 2026-12-01 体验后追加） |
| **任务号** | **T159 ~ T168 + T162.5**（12.7 期收尾是 T158；T167 补 testid、T168 三层编辑） |
| **操作入口补测点**（T167） | 树上的**交互元素全部挂动态 testid**（展开箭头 `tree-expand-{type}-{id}` / 节点图标 `baseline-icon-{type}-{id}` / 树容器 `baseline-tree` / 来源 Tag / 快照结构树）。**e2e 不再依赖 `.ant-tree-switcher` 等 antd 内部类名，也不再爬 DOM**。零后端改动 |
| **三层编辑**（T168） | 模块 / 功能 / 功能点的 `⋯` 菜单统一为【编辑】，弹**完整编辑弹窗**（名称 + 补充说明 + 三字段），保存走各自既有 `PATCH`。**零后端改动**（三个 `*Update` schema 本就支持全部 5 个字段） |
| **迁移号** | **无**（`alembic heads` 仍为 `0030`） |

---

## 1. 背景与问题

### 1.1 三字段目前是「一整块文本」

12.7 期把 `description` 拆成三个结构化字段，但详情面板的渲染只做了「换行保留」：

`web/src/pages/BaselineDetailPanel.tsx:105-117`

```tsx
function StructuredText({ value, testId }: { value: string; testId: string }) {
  return (
    <Typography.Text style={{ whiteSpace: 'pre-wrap' }} data-testid={testId}>
      {value}
    </Typography.Text>
  )
}
```

用户从文档推导或手工录入时，天然会写成「1. … 2. … 3. …」或一行一条。
现在这些编号**被当成正文原样输出**——序号和内容同一字号、同一颜色、挤在左侧，
扫读时要点着手指头数第几条。截图里的目标是：**序号与正文分离，序号有底色胶囊**。

### 1.2 溯源信息是「表格里的四行字段」，不是「一句话」

`BaselineDetailPanel.tsx:283-325`（`functionSourceItems`）现在把来源拆成四行
（来源类型 / 来源文档 / 来源章节 / 来源方式），信息**全都在**，但：

| 现状 | 用户想要 |
|---|---|
| 「来源类型：文档解析」「来源文档：支付需求」「来源方式：文档反推」分散在表格里 | 一句话讲完：「由《支付需求》文档推导生成 · 11-10 11:32」 |
| 要读三行才能拼出「这东西是哪来的」 | 悬浮【来源】按钮，一眼看到 |
| 表格被来源四行占掉近一半高度 | 来源变成按需出现的浮层 |

**注意：这是「补齐一句话表达」，不是「删掉表格里的四行」**（见 §3.6）。

### 1.3 功能点层拿不到来源文档——这是本期唯一的前后端接口缺口

| 层级 | 响应模型 | 有 `source_document_id`？ | 有 `source_method`？ |
|---|---|---|---|
| 模块 | `ModuleOut`（`schemas.py:84-95`） | ❌ 表里就没有这一列 | ❌ 表里就没有这一列 |
| 功能 | `FunctionOut`（`schemas.py:187-209`） | ✅ | ✅ |
| 功能点 | `FeaturePointOut`（`schemas.py:173-185`） | ❌ **模型层有列，响应模型没带** | ❌ 同左 |

`app/models/baseline.py:189-194` 里 `BaselineFeaturePoint` **有**这两列，
`service.py:2767-2783` 的 `_trace_kwargs` 在采纳时**确实写入了**这两列
（`tests/baselines/test_derive.py:477-479` 已断言）。
但 `service.py:824-839` 的 `list_feature_points` 返回 dict **没把这两个键挑出来**，
`FeaturePointOut` 自然也没有——**数据在库里，接口不给**。

这就是用户说的「只返回裸 ID 导致前端要额外查」的**真实变体**：
不是「返回了裸 ID」，而是「连 ID 都没返回」。两条路都指向同一个最小改动（§3.7）。

### 1.4 `source_type` 与 `incremental_new` 不在同一个枚举里

用户在需求里写的是「依据 `source_type` 动态展示：manual / document_derived / incremental_new」。
实际数据模型是**两个字段**：

```python
# app/models/baseline.py:48-50
CheckConstraint("source_type IN ('manual','document_derived')", name="ck_bmodules_source")

# app/models/baseline.py:138-140
source_method: Mapped[str | None] = mapped_column(
    String(32), nullable=True, comment="baseline_reverse / incremental_new"
)
```

`incremental_new` 是 **`source_method`** 的取值，不是 `source_type` 的取值。
前端 `BaselineDetailPanel.tsx:51-55` 现有常量也印证了这一点
（`SOURCE_METHOD_META.incremental_new = '增量分析新增'`）。

**这是本期第一个必须裁决的语义点**（§3.3）：不能照字面把 `incremental_new`
塞进 `source_type` 判断，否则**永远不会命中**。

---

## 2. 范围

### 2.1 本期做

| 能力 | 说明 |
|---|---|
| **三字段分点解析** | 按换行 + 行内编号把值拆成条目；`1.` / `1、` / `1)` / `（1）` 四类编号前缀都识别 |
| **序号胶囊渲染** | 每条前面一个浅橙底色圆形序号（对齐截图），1~n 连续重排 |
| **不拆时逐字不变** | 拆不出 ≥ 2 条的值，**原样单行渲染**（既有 `to_have_text` 断言不破） |
| **【来源】按钮** | 模块 / 功能 / 功能点三层详情面板标题行右侧各一个 |
| **黑气泡 Tooltip** | 悬浮展示一句话溯源，文案按来源形态分三种（手工 / 文档推导 / 增量分析） |
| **时间格式化** | `MM-DD HH:mm`（对齐截图的 `11-10 11:32`） |
| **功能点来源字段透出** | `FeaturePointOut` +2 只读字段，`list_feature_points` dict +2 键 |
| **文档名缺失降级** | 取不到文档名时**不带书名号**，绝不出现裸 id |
| **切换节点滚动复位**（T162.5 热修） | 面板改为自身滚动容器（sticky + maxHeight + overflow），切节点只复位面板内部滚动条，**页面不动**。见 AC-265 |
| **归档/删除二次确认**（T164） | 左树【归档】【删除】一律走 `Modal.confirm`，取消即不执行。见 AC-266 / AC-267 |
| **树视觉瘦身**（T164） | 三级各配图标；**树上不再显示任何 description / 摘要长文本**；功能点不再重复挂来源 Tag。见 AC-268 / AC-269 |
| **操作收纳进 ⋯ 菜单**（T164） | 节点上铺的 9 类文字按钮全部移除，改为悬浮出现的 `⋯` Dropdown。见 AC-270 |
| **交互元素全挂动态 testid**（T167） | 展开箭头 `tree-expand-{type}-{id}`（走 `switcherIcon` 回调）、三级图标、来源 Tag、树容器、快照结构树。**e2e 不再用 `.ant-tree-switcher` 等 antd 内部类名、不再爬 DOM**（`.trae/rules.md` §4） |
| **三层统一【编辑】**（T168） | 模块的【重命名】升级为【编辑】，功能层与功能点层新补【编辑】；弹窗复用新增表单（5 字段全可改），保存走各自既有 `PATCH`。见 AC-271 |

### 2.2 本期不做（红线，违反即返工）

| 不做 | 为什么 |
|---|---|
| **不改任何表结构、不新增迁移** | 三字段与追溯列**早就存在**（12.7 / 04 期）。本期纯展示层，head 保持 `0030` |
| **不改 `_trace_kwargs` / 采纳链路 / 推导链路** | 追溯数据的**写入**逻辑一行不动——本期只让「已写入的数据」能被读出来 |
| **不新增任何后端路由** | 用的全是既有 `GET .../feature-points` |
| **不改任何既有错误码与校验顺序** | `404 → 409 → 403 → 400` 原样；本期**零新增错误码** |
| **不改 05 期 prompt 与判定逻辑** | 12.7 已定稿，本期一个字都不碰（`app/incremental/` 零改动） |
| **不改表单（三个弹窗）** | 用户诉求是「详情面板」；表单录入体验不在本期（登记 Backlog） |
| **不改树节点摘要与树的 DOM** | ⚠️ **已被 T164 取代**：用户 2026-12-01 明确要求「视觉大瘦身」——摘要要删、按钮要收进 ⋯ 菜单。本节原口径作废，改由 AC-268 / AC-270 约束 |
| **不改右侧详情面板的渲染结构** | 面板是 12.6 / 12.7 / 12.8 三期定稿的东西，T164 只动**树**，不动面板（T162.5 的 sticky 是面板容器，属面板侧，保持） |
| **不改审核树 / 审核抽屉** | 12.7 已登记「审核树不展示三字段」，本期不动 |
| **不动流程基线（10 期）** | `app/process_baselines/` 与 `ProjectProcessBaselineTab.tsx` 全零改动。流程基线没有这三个字段 |
| **不删掉表格里的来源四行** | 既有 e2e `test_baseline_detail_ui.py:266-275` 断言「文档解析」文案 + `baseline-detail-source-chapter` + `baseline-detail-source-document` 全部可见。删行 = 破断言（§3.6） |
| **不做富文本 / Markdown 渲染** | 只做「编号与换行 → 条目」。**不引入** `react-markdown`（`web/package.json` 不动） |
| **不做来源编辑** | 来源是只读追溯字段（AC-63），本期只展示 |
| **不改既有测试断言** | 仅**§7.1 列出的那 4 个 e2e 文件**允许改（T164 的树结构变更必然影响它们，用户 2026-12-01 已批准），**其余一条不动** |

### 2.3 与上游的兼容约束

1. **`FeaturePointOut` 加字段是纯加法**：两个字段都带 `default=None`，既有构造
   `FeaturePointOut(**item)` 与两处显式构造都不破。
2. **前端 `BaselineFeaturePoint` 接口加字段是纯加法**：既有组件不读就无影响。
3. **详情面板的 testid 全部保留**：`baseline-detail-ui-elements` /
   `-constraints` / `-expected-results` / `-description` / `-source-document` /
   `-source-chapter` / `-title` / `-panel` / `-empty` 一个不改。
4. **面板文本仍不含 `#`、不含裸 id**（AC-243 的既有断言）。

---

## 3. 业务语义裁决

### 3.1 分点解析规则：**按换行拆行为主，行内编号切分为辅**

**裁决：两级拆分。先按换行拆；每行再做行内编号切分；两轮之后条目数 ≥ 2 才分点渲染。**

| 方案 | 规则 | 误伤率 | 裁决 |
|---|---|---|---|
| **A：只按换行拆** | `split(/\r?\n/)` | 低 | ❌ 用户明确说「包含 1. 2. 3. **或**换行」，一行内写 `1. 支持上传 2. 支持拖动` 拆不开 |
| **B：全文正则切分编号** | `/\d{1,2}[.、)）]/` 全局切 | **高**：`v2.0 支持邮箱`、`3.5 秒超时`、`兼容 IE9.0` 都会被切碎 | ❌ 否决 |
| **C：换行 + 行内严格编号（采纳）** | 见下方正则与流程 | 低 | ✅ |

**采纳规则（写成纯函数，便于阅读与逐条核对）**：

```ts
// 1) 按换行拆
const lines = value.split(/\r?\n/).map(l => l.trim()).filter(Boolean)

// 2) 行首编号前缀（剥离用）
const LEADING_NO = /^(?:\d{1,2}[.．]\s+|、\s*|[（(]\d{1,2}[)）]\s*|\d{1,2}[)）]\s*)/

// 3) 行内编号切分点（仅当一行内命中 ≥ 2 个才切）
const INLINE_NO = /(?:\d{1,2}[.．]\s+|\d{1,2}、|[（(]\d{1,2}[)）])/g
```

| 输入 | 输出条目 | 说明 |
|---|---|---|
| `"1. 支持点击上传按钮上传文件\n2. 支持拖动本地文件到网盘窗口上传文件"` | 2 条 | 换行 + 行首编号剥离（截图场景） |
| `"1. 支持上传 2. 支持拖动 3. 支持多个"` | 3 条 | 单行内命中 3 个编号 → 切分 |
| `"用户名输入框、密码输入框、登录按钮"` | **1 条（不拆）** | 无换行、无编号 → 原样单行（12.7 既有断言逐字成立） |
| `"v2.0 支持邮箱登录"` | **1 条（不拆）** | `2.0` 后无空白，不构成编号 |
| `"3.5 秒内完成渲染"` | **1 条（不拆）** | 同上 |
| `"点击登录能成功。"` | **1 条（不拆）** | 结尾句号不是编号分隔符 |

**编号重排**：渲染时序号统一重排为 `1..n`，**不沿用原文编号**。
理由：原文可能从 `3.` 起、可能跳号（`1. 3. 4.`），沿用会让序号胶囊出现「缺号」，
看起来像丢内容；统一重排视觉最稳。

**为什么条目数 < 2 时不渲染序号**：一条内容配一个「1」是噪声，
且会让 12.7 的 `to_have_text(UI)` **逐字断言**失效（见 §7.2）。

### 3.2 序号胶囊样式：**对齐截图，但数字加深以保证对比度**

截图里序号是浅橙底、圆角胶囊、数字比正文小。取色如下（写进组件常量）：

| 属性 | 值 | 说明 |
|---|---|---|
| 背景 | `#FBE3C9` | 截图同款浅橙 |
| 数字色 | `#A8631B` | 截图上数字偏浅，**这里加深**——浅底 + 白字对比度不足（< 3:1），读屏与弱视场景不可用 |
| 尺寸 | `18 × 18 px`，`border-radius: 999px` | 圆形 |
| 字号 / 行高 | `12px` / `18px`，`text-align: center` | 与正文 `14px` 区分 |
| 间距 | 序号与正文 `8px`，条目之间 `6px` | 逐行排布 |
| 对齐 | 序号 `flex: 0 0 18px`，正文 `flex: 1`，`align-items: flex-start` | 长文本换行时数字**顶部对齐**，不居中漂移 |

> **不改 antd 主题**：样式写在组件内联 style，不碰 `ConfigProvider` theme token——
> 全局 token 一改，所有页面的胶囊/圆角都跟着变。

### 3.3 【关键裁决】`incremental_new` 属于 `source_method`，不属于 `source_type`

**裁决：文案判定用「`source_method` 优先，`source_type` 兜底」的两级规则。**

| 判定顺序 | 条件 | 文案 |
|---|---|---|
| ① | `source_method === 'incremental_new'` | `由《{文档名}》增量分析补充 · {MM-DD HH:mm}` |
| ② | `source_type === 'document_derived'`（含 `source_method === 'baseline_reverse'`） | `由《{文档名}》文档推导生成 · {MM-DD HH:mm}` |
| ③ | 其他（`manual`，或字段全空） | `手工添加` |

| 方案 | 写法 | 问题 |
|---|---|---|
| 照用户字面写 | `switch (source_type) { case 'incremental_new': ... }` | **永不命中**——`source_type` 的 CHECK 里根本没有这个值，分支是死代码 |
| **两级判定（采纳）** | 先看 `source_method`，再看 `source_type` | 与数据模型一致；`baseline_reverse` 与 `document_derived` 表达同一件事，不会出现两套文案 |

**这条要在实现时加注释**，否则下一个人看到「用户说要判断 `source_type`」会改回去。

### 3.4 气泡里的「时间」取哪个

**裁决：取实体自身的 `created_at`。**

| 数据源 | 可取性 | 裁决 |
|---|---|---|
| 实体 `created_at` | 三个响应模型**都已返回** | ✅ 采纳 |
| 推导记录 `baseline_derives.created_at` | 要按 `source_analysis_id` 二次查询 | ❌ 本期不做（会引入额外请求，违反 §0 的「零新增 GET」） |
| 文档版本 `activated_at` | 要按 `source_version_id` 查文档版本 | ❌ 同上 |

- 对「文档推导」行：采纳动作发生的时间 ≈ 推导落库时间，语义可以说通；
- 对「增量分析」行：本就没有独立时间列，`created_at` 是唯一可用事实；
- 对「手工添加」行：**不显示时间**（截图里也没有），只显示「手工添加」四个字。

**格式**：`MM-DD HH:mm`（例：`11-10 11:32`），两位数补零。用 `Intl` 手工拼，
**不用** `toLocaleString()`——后者受浏览器 locale 影响，e2e 断言会因环境而抖。

### 3.5 文档名取不到时怎么降级

**裁决：去掉书名号，只保留动作与时间，绝不显示 id。**

| 场景 | 文案 |
|---|---|
| 有文档名 | `由《支付需求》文档推导生成 · 11-10 11:32` |
| `source_document_id` 为 null，或 id 不在 `documentNames` 里 | `由文档推导生成 · 11-10 11:32` |
| **模块层**（表里没有追溯列，永远拿不到文档名） | `由文档推导生成 · 11-10 11:32` |

**为什么不是「未知文档」**：`《未知文档》` 会被当成真有一份叫「未知文档」的需求；
留空书名号更能表达「这一层没记文档」。

**模块层为什么可以接受**：`app/models/baseline.py:40-82` 的 `BaselineModule`
**根本没有** `source_document_id` 列，`service.py:2772-2773` 的注释也明写
「模块行只写 `source_type`」。补齐需要改表 → 违反本期红线。
**登记 Backlog**（§11），不在本期偷偷改表。

### 3.6 【关键裁决】保留来源四行，按钮放标题行右侧

**裁决：表格里既有的「来源类型 / 来源文档 / 来源章节 / 来源方式」四行**原样保留**，
【来源】按钮放在详情面板**标题行右侧**，两者并存。**

| 方案 | 交互 | 代价 | 裁决 |
|---|---|---|---|
| A：来源四行**换成**一个按钮 | 页面更干净 | **直接破坏既有 e2e**：`test_baseline_detail_ui.py:266` 断言面板含「文档解析」、`:267` 断言 `baseline-detail-source-chapter` 可见、`:273-275` 断言 `baseline-detail-source-document` 文本为「支付需求」。删行 = 三条断言全红 | ❌ 违反「不改既有断言」红线 |
| B：按钮替换「来源类型」单行，其余三行保留 | 折中 | 仍破 `:266` 的「文档解析」断言（该文案就在来源类型行） | ❌ |
| **C：四行全留 + 标题行加按钮（采纳）** | 一句话在浮层，细节在表格 | 有一点点重复 | ✅ 信息不丢、断言不破 |

**为什么重复可接受**：按钮给的是「**一句话溯源**」（谁生成的、什么时候），
表格给的是「**结构化追溯键**」（章节名、方式枚举）。二者不是同一粒度，
而且表格在下方、按钮在标题行，视觉上不打架。

**按钮位置与样式**：
- 位置：`<Typography.Title>` 同一行，`display: flex; justify-content: space-between; align-items: center`；
  **`baseline-detail-title` 仍只包标题文本**（e2e `to_have_text(NAME)` 必须继续成立）。
- 样式：`<Button size="small" color="primary" variant="outlined">来源</Button>`（蓝描边 + 浅蓝底，对齐截图）。
- 未选中节点（空态）时**不渲染**按钮。

### 3.7 【核心裁决】后端到底动不动——动，但只动 2 个字段

**裁决：本期需要动后端，改动面 = 3 个文件的 4 处，全部是「把库里已有的列读出来」。**

| 层级 | 现状 | 前端能不能纯前端搞定 | 结论 |
|---|---|---|---|
| 模块 | 表里无追溯列 | — | 显示降级文案（§3.5），**零改动** |
| 功能 | 接口已给 `source_document_id` + `source_method`；前端已用**一次** `listDocuments` 建好 id→名映射（`ProjectBaselineTree.tsx:524-543`） | ✅ **纯前端** | **零改动** |
| 功能点 | **接口不给**这两个字段 | ❌ 前端无论发多少请求都查不到「这个功能点对应哪份文档」——`id` 都拿不到 | **必须透出 2 个字段** |

**对被否决的替代方案**：

| 替代方案 | 为什么否决 |
|---|---|
| 功能点不显示【来源】按钮 | 三层不一致（模块/功能有、功能点没有），用户会当成 bug 报 |
| 功能点复用父功能的 `source_document_id` | **凭空捏造**：`reuse` 分支下功能点是新加的，父功能可能是手工建的、根本没有文档来源。展示一个错的出处比不展示更糟 |
| 前端逐个功能点请求「推导记录反查」 | 需要按 `source_analysis_id` 反查 `baseline_derives`，**没有这个接口**，等于新增路由 → 更重的改动 |

**为什么不违反用户的红线**：
1. **零表结构**：两列在 `app/models/baseline.py:189-194` 早就存在（04 期建的），迁移 head 不动；
2. **零业务逻辑**：写入侧 `_trace_kwargs`（`service.py:2767-2783`）一行不改，本期只是把
   `list_feature_points` 的 dict **多挑两个键**（`service.py:824-839` 是同构字典字面量）；
3. **零额外请求**：功能点与父功能由同一次推导写入**同一个** `document_id`，
   前端现有映射直接命中，**不新增 GET**；
4. **不改写接口**：`FeaturePointCreate` / `FeaturePointUpdate` 不动——两个新字段是
   **只读**，若出现在入参里仍按既有 `TRACE_FIELDS_READONLY` 拦截（`schemas.py:15-22`
   的 `TRACE_FIELDS` 已含这两个字段名）。

---

## 4. 数据模型

**本期零变更。**

| 表 | 变更 |
|---|---|
| `baseline_modules` / `baseline_functions` / `baseline_feature_points` | **无** |
| `baseline_derive_candidates` / `baseline_revisions` / `baseline_labels` | **无** |
| 其他所有表 | **无** |

- 迁移 head：`0030`（`alembic heads` 已实测）
- 本期**不新增任何迁移文件**

---

## 5. 后端接口

### 5.1 只改一个响应模型（`GET .../feature-points`）

| 方法 | 路径 | 改动 |
|---|---|---|
| GET | `/api/projects/{pid}/baselines/functions/{fid}/feature-points` | `FeaturePointOut` **+2 只读字段**：`source_document_id: int \| None`、`source_method: str \| None` |

配套三处（同一提交内）：

| 文件:位置 | 改动 | 说明 |
|---|---|---|
| `app/baselines/schemas.py:173-185` | `FeaturePointOut` 加两字段（`default=None`） | 纯加法 |
| `app/baselines/service.py:824-839` | 返回 dict 加两个键 | 字面量多挑两列，SQL 不变（`select(BaselineFeaturePoint)` 全实体） |
| `app/baselines/router.py:384 / 422` | `create_feature_point` / `update_feature_point` 构造 `FeaturePointOut` 时透传两字段 | 否则「刚建的功能点」返回体与列表不一致 |

### 5.2 明确不动的接口

| 方法 | 路径 | 状态 |
|---|---|---|
| POST / PATCH | `.../modules`、`.../modules/{id}`、`.../functions`、`.../functions/{id}`、`.../feature-points`、`.../feature-points/{id}` | **入参零改动**（两个新字段仍是只读，传了 400） |
| GET | `.../modules`、`.../functions` | **零改动** |
| GET | `.../reviews/{id}/tree` | **零改动**（审核树本期不展示来源按钮） |
| 全部 | `app/process_baselines/*`、`app/incremental/*`、`app/llm/*` | **零改动** |

---

## 6. 前端

### 6.1 组件拆分（单文件 ≤ 5 个改动点，符合细颗粒度）

| 文件 | 动作 | 职责 |
|---|---|---|
| `web/src/pages/structuredPoints.tsx` | **新建** | 纯函数 `parseStructuredPoints(value)` + `<StructuredPointList>` 渲染组件（序号胶囊 + 条目） |
| `web/src/pages/baselineSourceTrace.ts` | **新建** | 纯函数 `buildSourceTooltip(entity, documentNames)` + `formatTraceTime(iso)` |
| `web/src/pages/BaselineDetailPanel.tsx` | **改** | `StructuredText` 接入分点渲染；标题行加【来源】按钮 + `Tooltip` |
| `web/src/api/index.ts` | **改** | `BaselineFeaturePoint` 加两个字段（类型对齐 §5.1） |
| `web/src/pages/ProjectBaselineTree.tsx` | **改** | `hasSourceDocument` 兼顾「已加载的功能点」（1 处判断）；**T162.5 热修**：`onSelect` 后把详情面板滚回视口顶部；**T164**：`Tree` 开 `showIcon`、归档 / 删除改走 `Modal.confirm` |
| `web/src/pages/baselineTreeNodes.tsx` | **改（T164 核心）** | 节点渲染重写：三级图标、删长摘要、功能点去来源 Tag、操作收进 `⋯` `Dropdown`、节点 testid 改为 `baseline-node-{type}-{id}` |
| `web/src/pages/baselineTree.css` | **新建（T164）** | 约 15 行：`⋯` 默认透明、悬浮/聚焦该行时显形 |
| `web/package.json` | **改（T164）** | 显式声明 `@ant-design/icons`（随 antd 已装 6.3.4，**不下载新包**） |

> 为什么把两个纯函数拆出去：`BaselineDetailPanel.tsx` 已 423 行，再塞解析正则与文案模板
> 会破 400 行阈值（`specs/验证约定.md` §4.3）。拆出的两个文件都是**无状态纯函数 + 无副作用渲染**，
> 单测成本为零（本项目无前端单测框架，由 e2e 覆盖）。

### 6.2 data-testid

| testid | 说明 | 出现条件 |
|---|---|---|
| `baseline-detail-source-btn` | 标题行【来源】按钮 | 有选中节点时 |
| `baseline-detail-source-tooltip` | 黑气泡内容容器 | **悬浮后才在 DOM 里**（rc-tooltip 懒挂载） |
| `baseline-detail-points-{key}` | 分点容器（`key` = `ui-elements` / `constraints` / `expected-results`） | 该字段**被拆成 ≥2 条**时 |
| `baseline-detail-point-{key}-{n}` | 单条（`n` 从 1 起） | 同上 |
| `baseline-detail-{key}` | **既有** testid，值的外层容器（不拆时是纯文本节点） | 字段有值即渲染 |

**既有 testid 一个不改**：`baseline-detail-ui-elements` / `-constraints` /
`-expected-results` / `-description` / `-source-document` / `-source-chapter` /
`-title` / `-panel` / `-empty` / `baseline-node-desc-{type}-{id}` 全部原样。

### 6.3 渲染结构（不拆 vs 拆）

```tsx
// 不拆（条目 < 2）：与 12.7 逐字相同
<div data-testid="baseline-detail-ui-elements">
  <Typography.Text style={{ whiteSpace: 'pre-wrap' }}>用户名输入框、密码输入框</Typography.Text>
</div>

// 拆分（条目 ≥ 2）
<div data-testid="baseline-detail-ui-elements" data-testid="baseline-detail-points-ui-elements">
  <div data-testid="baseline-detail-point-ui-elements-1">
    <span aria-hidden>1</span><span>支持点击上传按钮上传文件</span>
  </div>
  ...
</div>
```

> 实现上外层只保留一个 testid（`baseline-detail-ui-elements` 始终在最外层，
> 分点容器用 `baseline-detail-points-*` 作**内层**），保证 `to_have_text` 的语义
> 「取该字段全部文本」在两种形态下都成立。

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单

#### 7.1.1 T159 ~ T162.5 部分：**零处**

依据：

- 本期**无迁移** → 12.7 §7.1 那三条「迁移 head 断言」不需要动（head 仍是 `0030`）；
- 既有 pytest **没有任何一条**断言三个结构化字段的**响应键集合**（已用
  `set(...keys())` / `== {...}` 全仓检索，唯一命中是 `tests/test_cases/test_run_log.py:98`，
  与基线无关）；
- 既有 e2e 的断言全部落在 §7.2 的核对范围内，逐条不破。

#### 7.1.2 T164 树瘦身部分：**4 个文件、6 条用例、17 处定位**（用户 2026-12-01 已批准）

树的结构变了（按钮收进 ⋯ 菜单、摘要删除），这些断言**必然过期**，必须同步改：

| # | 文件 | 过期原因 | 改成 |
|---|---|---|---|
| 1 | `tests/e2e/test_baseline_detail_ui.py` | 10 个按钮 testid 可见性断言（`add-function-*` / `baseline-module-rename-*` / `migrate-*` / `baseline-module-archive` / `delete-module-*` / `add-point-*` / `baseline-labels-function-*` / `baseline-function-delete-*` / `baseline-labels-point-*` / `baseline-point-delete-*`）；3 处 `baseline-node-desc-*` 点击；「点按钮不改选中」 | 按钮改为「先开 `baseline-ops-{type}-{id}`，再点菜单项 `baseline-op-{action}-{id}`」；节点点击改 `baseline-node-{type}-{id}`；确认框场景补 `Modal.confirm` 的「确定」 |
| 2 | `tests/e2e/test_baselines_ui.py` | 归档 ×2（且新增了确认框）；「取消归档」「归档」按钮可见性断言；删除模块；迁移；`get_by_role("button", name="标签")` ×3 | 同上；归档后要多点一次确认框的「归档 / 取消归档」 |
| 3 | `tests/e2e/test_baseline_structured_ui.py` | 4 处 `baseline-node-desc-*` 点击 + 2 处 `baseline-module-rename-*` | 改 `baseline-node-*` 与 ⋯ 菜单 |
| 4 | `tests/e2e/test_baseline_ui_polish_ui.py` | 3 处 `baseline-node-desc-function-*` 点击（T162 刚写的） | 改 `baseline-node-function-{id}` |

**保留不动的断言**（已逐条核对，树瘦身不影响）：

| 断言 | 为什么不破 |
|---|---|
| `test_baselines_ui.py:204` `migrated_node.to_contain_text("来自源模块")` | 迁移 Tag **保留** |
| `test_baselines_ui.py:253-256` 功能行 `.ant-tag` 的 `变更` / `新增` 计数 | 功能行**保留**标签 Tags，且标签只来自功能自身（AC-66 口径不变） |
| `test_baselines_ui.py:444` `.ant-tag` 的「第 1 版」计数 | 版本 Tag **保留** |
| `test_baselines_ui.py:475/590` 按文本选「来源筛选 → 文档解析」 | 那是**筛选下拉**，不是树节点 Tag |
| `test_baseline_detail_ui.py:266` 面板含「文档解析」 | 面板的来源行**没动** |
| `_tree_node(page, "名字")` 的 `has_text` 定位 | 节点文本里仍有名字（只是删了摘要） |

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 是否受影响 | 原因 |
|---|---|---|
| `test_baseline_structured_ui.py:71-73` 三个 `to_have_text(UI/CS/ER)` **逐字** | **不破** | 种子值无换行、无编号前缀 → 条目数 1 → 走「不拆」分支，输出与 12.7 逐字节相同 |
| `test_baseline_structured_ui.py:82-88` 模块三字段 `to_have_text` | **不破** | 同上（值为「手机号输入框」「仅手机号」「登录成功」） |
| `test_baseline_structured_ui.py:117-121` 功能点只填一项、另两项 `to_have_count(0)` | **不破** | 「扫一扫图标」条目数 1；另两字段为空仍整行不渲染（`structuredItems` 的 `if (!value) continue` 不动） |
| `test_baseline_structured_ui.py:122-124` 面板不含「约束条件」「预期结果」 | **不破** | 空字段不渲染逻辑不动 |
| `test_baseline_structured_ui.py:205-223` 面板无 `#`、无裸 function id | **不破** | 新增内容只有序号数字与「来源」二字、气泡文案（气泡未悬浮不进 DOM）。种子值无编号 → 不新增数字 |
| `test_baseline_detail_ui.py:88-90 / 103-106 / 111-114` `baseline-detail-description` `to_have_text` | **不破** | `description` 的渲染路径（`DescriptionText`）**本期零改动** |
| `test_baseline_detail_ui.py:266-275` 面板含「文档解析」、`-source-chapter` 可见、`-source-document` = 「支付需求」 | **不破** | §3.6 裁决：来源四行**保留**，一个字段都没删 |
| `test_baseline_detail_ui.py:276-278` `str(source_document_id) not in panel_text`、`"#" not in panel_text` | **不破** | 气泡未悬浮不进 DOM；按钮文案「来源」不含数字；推导用例的 `ui_elements` 来自 Mock（`app/llm/mock.py:39` = `"mock 界面元素"`，无换行无编号）→ 不新增序号数字 |
| `test_baselines_ui.py` 树节点 `.ant-tag` 计数、`has_text` 子串匹配 | **T164 后需复核** | 树节点渲染**本轮要改**（删摘要、功能点去来源 Tag）：标签计数只在功能行，不受影响；`has_text` 子串匹配仍成立。逐条见 §7.1.2 |
| `tests/baselines/test_derive.py:463-479` 功能点来源字段落库断言 | **不破** | 这两列本来就写了；本期只让它们出现在响应里 |
| `tests/baselines/test_functions.py:99-135` 写接口传追溯字段 → 400 `TRACE_FIELDS_READONLY` | **不破** | `TRACE_FIELDS`（`schemas.py:15-22`）与 `ensure_no_trace_fields` **不动**；响应加字段不影响入参校验 |
| `tests/baselines/test_modules.py:28` 手工功能 `source_document_id is None` | **不破** | 行为不变 |
| 审计覆盖 `tests/common/test_audit_coverage.py` | **不破** | 本期零新增/改动写接口，无新 action |

> **风险登记**：`test_baseline_detail_ui.py:277` 的 `str(id) not in panel_text` 是
> **以子串方式**排除裸 id 的脆弱写法（id 为个位数时，面板里「第 1 版」「创建时间」
> 本身就会命中）。这是**既有缺陷，不是本期引入**——本期新增的数字只有分点序号，
> 而该用例的种子数据不含编号/换行，序号不会被渲染。若后续数据变化导致它红，
> 应改成 `f"#{id}"` 精确断言，并在当期 spec 里显式登记。

### 7.3 AC 清单

### AC-258 三字段分点渲染（换行 + 行首编号）

**给定** 一个功能的 `ui_elements` 为
`"1. 支持点击上传按钮上传文件\n2. 支持拖动本地文件到网盘窗口上传文件\n3. 支持一次上传一个或多个文件"`
**当** 在详情面板点中该功能
**则** 面板把该字段渲染成 **3 条**，每条前面有浅橙底色圆形序号，序号依次为 `1 / 2 / 3`，
条目文本**不带**原文编号前缀（不出现「1. 支持…」这样的重复编号）。

### AC-259 单行无编号时逐字不拆

**给定** 一个功能的 `ui_elements` 为 `"用户名输入框、密码输入框、登录按钮"`（无换行、无编号）
**当** 查看详情面板
**则** 该字段**不出现**序号胶囊，文本**逐字**等于原值（`to_have_text` 精确匹配通过）；
**给定** 另一个功能的 `constraints` 为 `"v2.0 支持邮箱登录"`
**则** 同样**不拆**（`2.0` 后无空白，不构成编号），文本逐字等于原值。

### AC-260 来源按钮与手工来源气泡

**给定** 一个手工新建的功能（`source_type='manual'`，追溯字段全空）
**当** 查看详情面板
**则** 标题行右侧有【来源】按钮；
**当** 鼠标悬浮该按钮
**则** 出现深色气泡，文案**恰好**为「手工添加」（无书名号、无时间）。

### AC-261 文档推导来源气泡

**给定** 一个通过「从文档推导 → 采纳」产生的功能，来源文档名为「支付需求」
**当** 悬浮【来源】按钮
**则** 气泡文案为 `由《支付需求》文档推导生成 · MM-DD HH:mm`（时间来自实体 `created_at`，
格式两位补零，**不出现**内部 id 与 `#`）；
**当** 该功能点的父功能同样由该文档推导
**则** 功能点详情的气泡文案与功能级**一致**（同为「支付需求」「文档推导生成」）。

### AC-262 增量分析来源气泡

**给定** 一个 `source_method='incremental_new'`、`source_type='document_derived'` 的功能点
**当** 悬浮【来源】按钮
**则** 气泡文案为 `由《{文档名}》增量分析补充 · MM-DD HH:mm`（**不是**「文档推导生成」，也不是「手工添加」）；
**当** 该功能点的 `source_document_id` 为 `NULL`
**则** 文案降级为 `由文档推导生成 · MM-DD HH:mm` 或 `由增量分析补充 · MM-DD HH:mm`（**不带书名号**、**不出现 id**）。

### AC-263 功能点来源字段透出

**给定** 一个由文档推导采纳产生的功能点
**当** 请求 `GET /api/projects/{pid}/baselines/functions/{fid}/feature-points`
**则** 响应中每项含 `source_document_id`（等于该次推导的文档 id）与 `source_method`（`baseline_reverse`）；
**给定** 一个手工新建的功能点
**则** 两个字段均为 `null`；
**当** 写接口（POST / PATCH）传入这两个字段
**则** 仍返回 400 `TRACE_FIELDS_READONLY`（只读口径不变）。

### AC-264 零回归

**给定** 本期改动
**当** 跑全量验证
**则** 后端 `.\.venv\Scripts\python.exe -m pytest` **≥ 1620 passed**（基线 1616 + 本期新增），
e2e `.\.venv\Scripts\python.exe scripts\run_e2e.py` **≥ 95 passed**（基线 83 + 本期新增 12），
`npm run build` 通过、`npm run lint` **0 errors**；
且迁移 head 仍为 `0030`（`git diff --stat migrations/ app/models/` 为空），
`app/incremental/`、`app/process_baselines/`、`app/models/` 零改动，
既有测试断言**零修改**。

**收官实跑（2026-12-01，T163）**：后端 **1620 passed / 95 deselected / exit 0 / 475.26s**；
e2e **95 passed / exit 0 / 349.49s**；`npm run build` 通过；
lint **36 warnings / 0 errors**（整期零新增）；迁移 **30 个** / head `0030`；
后端改动面 **3 文件 / +23 / −0**（删除行 0）。

### AC-265 切换树节点后详情面板滚动复位（T162.5 热修）

**给定** 左侧树节点很多、页面已向下滚动到最底部的节点（如「功能14」）
**当** 点击该节点
**则** 右侧详情面板立即切到该对象的详情，**页面滚动位置一动不动**（左侧树不跑），
且面板始终贴在视口内、面板**自己**的滚动条回到顶部——
用户既能看见自己点的是哪个节点，也能立刻看见详情；
**当** 面板内容比视口还高
**则** 面板内部出现自己的滚动条（不把整页撑长），切节点时该滚动条归零；
**当** 页面本来就没滚动
**则** 行为不变、页面不跳动。

**实现约束（踩过一次坑，写死在这里）**：

| 约束 | 原因 |
|---|---|
| **禁止** `scrollIntoView` / 任何作用于 `window`、`document.scrollingElement` 的滚动 | 实测这页**没有任何内部滚动容器**，`html` 是唯一滚动者。第一版用了 `scrollIntoView`，结果整页被拽回顶部、左树一起滚走，用户反而看不见刚点的节点 |
| 面板容器必须 `position: sticky` + `maxHeight` + `overflowY: auto` | 三者缺一不可：sticky 让面板跟随视口；maxHeight 给超高内容留边界；overflowY 让内容在面板内部滚，而不是撑长整页 |
| 复位只写 `panelRef.current.scrollTop = 0` | 面板自己成了滚动容器后，这一句才真正有意义；页面纹丝不动 |

### AC-266 归档必须二次确认（T164）

**给定** 项目管理员在左树把鼠标移到某模块行
**当** 点 `⋯` → 「归档」
**则** 弹出确认框（标题含模块名，正文说明「归档后在『在用』视图下不再显示」），
**不点「归档」就绝不改任何数据**；
**当** 点「取消」
**则** 弹窗关闭、模块状态**仍是「在用」**、列表不变；
**当** 点「归档」
**则** 模块变为归档态（「在用」视图下消失），与改造前行为一致；
**当** 对已归档模块点「取消归档」
**则** 同样先弹确认框，确认后才恢复。

### AC-267 删除必须二次确认（T164）

**给定** 项目管理员对模块 / 功能 / 功能点任一层的 `⋯` 菜单
**当** 点「删除」
**则** 弹出 `danger` 确认框（标题含对象名），**取消即不删**；
**当** 删除的是「还有功能的模块」
**则** 确认后仍走既有 `MODULE_NOT_EMPTY` 口径（弹「先迁移或删除功能」的两个入口），语义不变。

### AC-268 树上不再有长文本，三级有图标（T164）

**给定** 一个有 `description`（或三字段）的模块 / 功能 / 功能点
**当** 看左树
**则** 节点上**不出现**任何描述正文或摘要文本（`description` / `ui_elements` 的内容一个字都不上树）；
**且** 三级节点各自带图标（模块=文件夹、功能=文档、功能点=文件），层级靠缩进 + 图标区分；
**当** 想看描述
**则** 点节点，右侧详情面板完整展示（面板侧零改动）。

### AC-269 来源 Tag 不重复挂（T164）

**给定** 一个「文档解析」来源的功能，其下有三个同源功能点
**当** 看左树
**则** **功能行**显示「文档解析」Tag，**三个功能点行都不再显示**该 Tag（不重复三次）；
**且** 功能行的「第 N 版」「来自X模块」、三层各自的**标签 Tag**（新增/变更/受影响/无变化）**全部保留**。

### AC-270 操作收进 ⋯ 菜单，切节点不跳页（T164）

**给定** 项目管理员
**当** 看任意节点
**则** 节点上**不再有任何常驻文字按钮**（新增功能 / 重命名 / 迁移功能 / 归档 / 删除 / 新增功能点 / 标签全部不见），
只有一个悬浮才显形的 `⋯`；
**当** 点 `⋯`
**则** 下拉菜单按层级给出全部操作（**模块 5 项 / 功能 4 项 / 功能点 3 项**，T168 起三层都有【编辑】），
点菜单项**不会改变当前选中节点**；
**当** 点节点本身
**则** 右侧详情切到该对象，**页面滚动位置不变**、面板自身滚动条归零（AC-265 继续成立）；
**当** 只读成员 / 访客
**则** **看不到** `⋯`（`canWrite=false` 时不渲染），树照常可读。

### AC-271 三层【编辑】与详情同步刷新（T168）

**给定** 项目管理员对模块 / 功能 / 功能点任一层的 `⋯` 菜单
**当** 点【编辑】
**则** 弹出**完整编辑弹窗**（标题 `编辑模块` / `编辑功能` / `编辑功能点 · {功能名}`），
与「新增」同一个表单组件，**五个字段全部回填旧值**：
名称、补充说明（`description`）、界面元素、约束条件、预期结果；
**当** 改完点【保存】
**则** 调用该层级既有的 `PATCH` 接口（`/baselines/modules/{id}`、`/baselines/functions/{id}`、
`/baselines/feature-points/{id}`），提示 `模块已更新` / `功能已更新` / `功能点已更新`；
**且** **左侧树节点立刻显示新名称**、**右侧详情面板同步刷新**（标题 / 补充说明 / 三字段全部是新值）——
面板展示的是**按 id 从最新数据源派生**的对象，不是点中那一刻的旧快照；
**当** 编辑的是**功能**且内容确实变化
**则** `version_no` +1（`service.update_function` 的既有规则，三字段变更同样算内容变更），
树上的「第 N 版」Tag 跟着变。

**红线**：只改「前端给不给入口、弹窗怎么填、面板怎么同步」，**后端一行不动**——
三个 `*Update` schema（`ModuleUpdate` / `FunctionUpdate` / `FeaturePointUpdate`）本就支持这 5 个字段。

---

## 8. 非功能

| 维度 | 要求 |
|---|---|
| 性能 | 解析是纯字符串处理（值上限 500 字），**零新增请求**、零重渲染副作用；`parseStructuredPoints` 在渲染期调用即可（不需要 memo，量级可忽略） |
| 兼容性 | Chrome / Edge 最新两个大版本；`display:flex` + `border-radius` 均为基线能力 |
| 可访问性 | 序号胶囊 `aria-hidden="true"`（纯视觉序号，读屏器读正文即可，避免读成「1 支持点击…」）；【来源】按钮有 `aria-label="查看来源"`；气泡文案是纯文本 |
| 提示语 | 全部中文；三种文案固定（见 §3.3），不暴露枚举原值 |
| 不引入新依赖 | `web/package.json` **不动**（不做 Markdown 渲染） |
| 代码规模 | `BaselineDetailPanel.tsx` 改后仍 < 450 行；两个新文件各 < 150 行 |

---

## 9. 依赖与影响

### 9.1 上游 schema 改动声明

**本期零表结构改动、零迁移。** 依赖的两组列早已存在：

- `ui_elements` / `constraints` / `expected_results`（12.7，迁移 `0029`）
- `source_document_id` / `source_method`（04 期，迁移 `0012`）

### 9.2 影响清单

| 位置 | 改动 | 任务 |
|---|---|---|
| `app/baselines/schemas.py` | 改：`FeaturePointOut` +2 字段 | T159 |
| `app/baselines/service.py` | 改：`list_feature_points` dict +2 键（**仅此一处**） | T159 |
| `app/baselines/router.py` | 改：建/改功能点两处构造透传 | T159 |
| `tests/baselines/test_feature_point_trace.py` | **新建**：功能点来源字段 4 条 | T159 |
| `web/src/pages/structuredPoints.tsx` | **新建**：解析纯函数 + 分点渲染组件 | T160 |
| `web/src/pages/BaselineDetailPanel.tsx` | 改：`StructuredText` 接入分点 | T160 / T161 |
| `web/src/pages/baselineSourceTrace.ts` | **新建**：气泡文案 + 时间格式化 | T161 |
| `web/src/api/index.ts` | 改：`BaselineFeaturePoint` +2 字段 | T161 |
| `web/src/pages/ProjectBaselineTree.tsx` | 改：`hasSourceDocument` 兼顾已加载功能点 | T161 |
| `tests/e2e/test_baseline_ui_polish_ui.py` | **新建**：3 条前台用例 | T162 |
| `web/src/pages/baselineTreeNodes.tsx` | 改：三级 `icon` / 删树上长文本 / 功能点去来源 Tag / `⋯` 菜单；**T167** 再给图标与 `switcherIcon` 挂 testid、**T168** 三层补【编辑】 | T164 / T167 / T168 |
| `web/src/pages/ProjectBaselineTree.tsx` | 改：`showIcon` + `modal.confirm` 二次确认；**T167** 挂 `baseline-tree` 与 `switcherIcon`；**T168** 功能点编辑分支 + 面板改为渲染期派生 | T164 / T167 / T168 |
| `web/src/pages/baselineTree.css` | **新建**：`⋯` 悬浮显形（`opacity` 过渡） | T164 |
| `web/src/pages/ProjectBaselineTreeDialogs.tsx` | 改：**T168** 功能点弹窗支持 `editing`、模块/功能弹窗标题改「编辑 XX」、三个名称框补 testid | T168 |
| `web/src/pages/ProjectBaselineSnapshots.tsx` | 改：**T167** 快照结构树挂 `baseline-snapshot-structure-tree` | T167 |
| `web/package.json` | 改：`dependencies` 加 `@ant-design/icons`（T164，本地已有，不下载新包） | T164 |
| `tests/e2e/helpers.py` | 改：`baseline_node` / `node_op` / `confirm_modal`；**T167** 改 `tree_switcher` / `expand_node`，**删除** `expand_tree_node` / `treenode_of`（DOM 爬树违规） | T165 / T167 |
| `tests/e2e/test_baseline_tree_slim_ui.py` | **新建**：6 条（AC-266 ~ AC-270） | T166 |
| `tests/e2e/test_baseline_tree_edit_ui.py` | **新建**：3 条（AC-271 三层编辑 + 详情同步） | T168 |
| `PROGRESS.md` / `specs/验证约定.md` / 本目录 | 改：收尾回填 | T163 |
| `app/models/*`、`migrations/*` | **零改动** | — |
| `app/incremental/*`、`app/process_baselines/*`、`app/llm/*` | **零改动** | — |

---

## 10. 风险与规避

| 风险 | 影响 | 规避 |
|---|---|---|
| **分点正则误伤普通文本**（`v2.0`、`3.5 秒`） | 内容被切碎、字面变样 | §3.1 的严格编号正则（`.` 后必须是空白）；AC-259 专测反例 |
| **既有 `to_have_text` 逐字断言被序号污染** | 12.7 的 4 条 e2e 直接红 | 条目数 < 2 **不渲染序号**；12.7 种子值无换行、无编号 → 走不拆分支（§7.2 已逐条核对） |
| **`incremental_new` 被写成 `source_type` 分支** | 死代码，永远显示成「文档推导生成」 | §3.3 两级判定 + 代码注释说明；AC-262 用 `source_method` 造数验证 |
| **气泡文案里的时间受 locale 影响** | e2e 在 CI/本机不同格式，断言抖 | §3.4：手工拼 `MM-DD HH:mm`，不用 `toLocaleString()` |
| **功能点来源与父功能不一致**（reuse 分支） | 气泡显示错文档 | 只读**功能点自己**的 `source_document_id`，不继承父级（§3.7） |
| **气泡内容提前进 DOM 撑破「无裸 id」断言** | `test_baseline_detail_ui.py:277` 红 | rc-tooltip 默认懒挂载，未悬浮不进 DOM；e2e 只在该断言执行完之后才做悬浮操作 |
| **`BaselineDetailPanel.tsx` 破 400 行** | 违反前端拆分约定 | 解析与文案拆成两个新文件；标题行改动控制在 10 行内 |
| **`hasSourceDocument` 扩展触发额外 `GET /documents`** | 多一次请求 | 仅当「功能无文档、功能点有文档」的边角数据出现时才多跑一次；映射本身幂等，且 §3.7 已说明正常情况下一次都不多 |
| **有人「顺手」把来源四行删掉做视觉收敛** | 三条既有 e2e 断言全红 | §3.6 明确保留；`tasks.md` §4 红线自检表列出「`baseline-detail-source-*` 三处 testid 仍在」的验证命令 |

---

## 11. 后续期（明确不在本期）

| 能力 | 说明 |
|---|---|
| **模块级来源文档** | 需要给 `baseline_modules` 加 `source_document_id` / `source_method` 两列（改表），本期红线 |
| **气泡里展示文档版本 / 章节定位** | 需要按 `source_version_id` / `source_chapter_id` 反查，引入额外请求 |
| **增量分析真实写入基线** | 04 期至今 `incremental_new` **无写入方**；本期只保证「一旦有数据，UI 能正确显示」 |
| **表单侧的分点编辑** | 现在录入是纯文本域；「一个条目一行」的编辑器是另一个话题 |
| **树节点摘要也分点** | 摘要为单行 240px 截断，分点会撑爆节点 |
| **审核抽屉展示三字段与来源** | 12.7 已登记，需先给审核抽屉加详情面板 |
| **流程基线（10 期）同款优化** | 流程基线没有这三个结构化字段，前置条件是先做字段结构化 |
| **把「来源四行」收敛进气泡** | 做视觉收敛的前提是**同步改既有 e2e 断言**，需用户单独裁决 |
| **`#id` 裸 id 断言方式改良** | `test_baseline_detail_ui.py:277` 的子串断言天然脆弱（§7.2 风险登记），建议某期统一改成 `f"#{id}"` |
