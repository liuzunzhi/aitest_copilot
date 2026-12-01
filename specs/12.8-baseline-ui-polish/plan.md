# 12.8 · 功能基线详情面板体验优化 · 技术方案

> 配套 `spec.md`（AC-258 ~ AC-271）。本文回答「怎么做」与「动哪些文件」。
> 三件套未确认前不写一行业务代码。

---

## 1. 【用户点名的问题】逐条回答

### 1.1 「现有的查询接口里，是否已经返回了来源文档的名称？」

**没有返回文档名，但也不需要后端补一个 `source_document_name`。**

| 层级 | 接口返回 | 前端能不能拿到文档名 | 额外请求 |
|---|---|---|---|
| 模块 | 只有 `source_type` | 拿不到（**表里就没有这一列**） | 0（降级文案） |
| 功能 | `source_document_id` + `source_method` + `source_chapter_title` | ✅ 能 | **0** |
| 功能点 | 两个字段**都没返回** | ❌ 不能 | — |

前端**早就**在 `ProjectBaselineTree.tsx:524-543` 里做了一次 id → 名的映射：

```ts
const hasSourceDocument = useMemo(
  () => functions.some((fn) => fn.source_document_id !== null),
  [functions],
)

useEffect(() => {
  if (!hasSourceDocument) return          // 没有文档来源的功能 → 一次都不请求
  listDocuments(projectId).then((docs) => {
    const names: Record<number, string> = {}
    for (const doc of docs) names[doc.id] = doc.name
    setDocumentNames(names)
  })
}, [projectId, hasSourceDocument])
```

`listDocuments` 是 `GET /projects/{id}/documents`（`api/index.ts:245-248`），
**返回整个列表、不分页**。所以：

- **功能级**：文档名**现成**，纯前端即可；
- **不存在「前端要额外发很多请求去查文档名」的情况**——即使功能点也要文档名，
  复用这张已有的映射表即可，**一次请求都不多加**。

### 1.2 「如果只返回裸 ID……允许微调后端」

**本期真实缺口不是「返回裸 ID」，而是「功能点连 ID 都不返回」。**

`app/baselines/schemas.py:173-185` 的 `FeaturePointOut` 只到 `label_types` / `created_at`；
`app/baselines/service.py:824-839` 的 dict 也没有把这两列挑出来。
但 `app/models/baseline.py:189-194` 的列**存在**，`_trace_kwargs`
（`service.py:2767-2783`）在采纳时**已经写入**，`tests/baselines/test_derive.py:477-479` 已在断言落库值。

所以改动是「**把库里已有的值读出来**」，不是「补业务能力」：

| 改 | 文件:行 | 内容 | 风险 |
|---|---|---|---|
| ① | `app/baselines/schemas.py:173-185` | `FeaturePointOut` 加 `source_document_id` / `source_method`（`default=None`） | 纯加法，无既有构造会破 |
| ② | `app/baselines/service.py:824-839` | 返回 dict 加两个键 | 字面量多挑两列，**SQL 一字不改** |
| ③ | `app/baselines/router.py:384 / 422` | 建 / 改功能点的 `FeaturePointOut(...)` 透传两字段 | 让「刚建的点」与「列表里的点」返回一致 |

### 1.3 「本期到底需不需要动后端？」

**需要。改动面：3 个文件、4 处、约 10 行；零迁移、零表结构、零业务逻辑、零新路由、零新错误码。**

一句话版本：
> **功能级零后端改动；功能点级必须透出 2 个只读字段，否则【来源】按钮在功能点层是瞎的。**

如果不做这 10 行，只有两种选择，都在 §3.7 被否决了：
① 功能点不显示【来源】按钮（三层不一致，用户会当 bug 报）；
② 复用父功能的文档 id（reuse 分支下**会显示错的出处**，比不显示更糟）。

### 1.4 「绝对不准动表结构和底层业务逻辑」——本期如何自证

| 约束 | 自证方式 |
|---|---|
| 表结构零改动 | `git diff --stat migrations/ app/models/` **输出为空** |
| 底层业务逻辑零改动 | `git diff app/baselines/service.py` 只允许出现 `list_feature_points` 那一个 dict 的 **+2 行**；删除行必须为 0 |
| 写入链路零改动 | `git diff -U0 app/baselines/service.py` 不含 `_trace_kwargs` / `adopt` / `derive` 相关 hunk |
| 判定逻辑零改动 | `git diff --stat app/incremental/` 为空 |
| 错误码零新增 | `git diff app/common/errors.py` 为空 |

### 1.5 后续追加的两个任务对「要不要动后端」的结论没有影响

用户在 2026-12-01 又追加了两批前端需求，**都不涉及后端**：

| 任务 | 内容 | 后端 |
|---|---|---|
| **T167** | 按 `.trae/rules.md` §4 给树上所有交互元素挂**动态 testid**（含展开箭头） | 零改动：纯前端 `switcherIcon` 回调 + `data-*` 透传 |
| **T168** | 三层统一【编辑】（模块的【重命名】升级，功能层与功能点层新补） | 零改动：`ModuleUpdate` / `FunctionUpdate` / `FeaturePointUpdate` 三个 schema **本就支持** name / description / 三字段；`updateBaselineFeaturePoint` 在 `api/index.ts` 里早已存在（只是从未被调用） |

所以 §1.3 的结论（**只需 T159 那 10 行**）对整期成立。

---

## 2. 技术方案

### 2.1 分点解析：正则粒度

| 方案 | 规则 | 误伤测试（`v2.0 支持邮箱` / `3.5 秒内完成`） | 裁决 |
|---|---|---|---|
| A | `value.split(/\d[.、)]/)` | 全被切碎 | ❌ |
| B | 只按 `\n` 拆 | 用户说的「1. 2. 3.」一行内写时拆不开 | ❌ |
| **C（采纳）** | 先按换行拆 → 每行剥行首编号 → 行内命中 ≥2 个**严格**编号才切 | 通过（`.` 后必须跟空白，或 `、` / `)` / `）`） | ✅ |

**严格编号三条正则**（写进 `structuredPoints.tsx`，逐条可读）：

```ts
const LEADING_NO = /^(?:\d{1,2}[.．]\s+|、\s*|\d{1,2}[)）]\s*|[（(]\d{1,2}[)）]\s*)/
const INLINE_NO  = /(?:\d{1,2}[.．]\s+|\d{1,2}[、)）]|[（(]\d{1,2}[)）])/g
```

**为什么「条目数 < 2 不拆」**：这是保住 12.7 那 4 条 e2e 的**唯一**手段。
`expect(...).to_have_text("用户名输入框、密码输入框、登录按钮")` 是逐字断言，
一旦外面多包序号，文本就变成 `1用户名输入框…`。

### 2.2 渲染结构：外层 testid 不变，内层才分点

| 方案 | 结构 | 对 `to_have_text` 的影响 | 裁决 |
|---|---|---|---|
| A | 分点后把 testid 挂到每一条上 | 既有断言从「取整段」变成「取第一条」→ **全红** | ❌ |
| **B（采纳）** | `baseline-detail-{key}` 永远在最外层；分点容器 `baseline-detail-points-{key}` 作内层 | 不拆时文本逐字相同；拆时 `to_have_text` 得到「1支持点击…2支持拖动…」，新用例可用 | ✅ |

### 2.3 来源文案：判定顺序

```ts
export function buildSourceTooltip(entity, documentNames) {
  const method = entity.source_method
  const type = entity.source_type
  const name = entity.source_document_id != null
    ? documentNames[entity.source_document_id]
    : undefined
  const time = formatTraceTime(entity.created_at)      // MM-DD HH:mm

  if (method === 'incremental_new') {
    return name ? `由《${name}》增量分析补充 · ${time}` : `由增量分析补充 · ${time}`
  }
  if (type === 'document_derived' || method === 'baseline_reverse') {
    return name ? `由《${name}》文档推导生成 · ${time}` : `由文档推导生成 · ${time}`
  }
  return '手工添加'
}
```

| 方案 | 判定 | 问题 |
|---|---|---|
| A | `switch (source_type)`，加 `case 'incremental_new'` | 死代码：`source_type` 的 CHECK 只有 `manual` / `document_derived`（`app/models/baseline.py:48-50`） |
| **B（采纳）** | **先 `source_method`，再 `source_type`** | 与数据模型一致；`baseline_reverse` 与 `document_derived` 归一到同一句文案 |

**时间格式化**：手工拼，不用 `toLocaleString()`。

```ts
export function formatTraceTime(iso: string): string {
  const d = new Date(iso)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}
```

### 2.4 按钮位置：标题行 flex，标题元素本身不变

```tsx
<div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
  <Typography.Title level={5} style={{ margin: 0 }} data-testid="baseline-detail-title">
    {title}
  </Typography.Title>
  <Tooltip title={<span data-testid="baseline-detail-source-tooltip">{tip}</span>}>
    <Button size="small" color="primary" variant="outlined" data-testid="baseline-detail-source-btn">
      来源
    </Button>
  </Tooltip>
</div>
```

**为什么按钮不能塞进 `Typography.Title` 内部**：`test_baseline_detail_ui.py:88`
断言 `baseline-detail-title` 的 `to_have_text(FUNCTION)`，塞进去就变成「账号密码登录来源」。

### 2.5 `Tooltip` 的懒挂载与 e2e 取文案

rc-tooltip 默认 `forceRender=false` → **未悬浮时气泡不在 DOM 里**。

| 方案 | 影响 | 裁决 |
|---|---|---|
| A | `forceRender` 让气泡常驻 DOM | 会污染 `panel.inner_text()`（可能撞上 §7.2 的「无裸 id」断言），且无障碍上是隐藏文本常驻 | ❌ |
| **B（采纳）** | 保持默认懒挂载；e2e 用 `hover()` 后再断言 `baseline-detail-source-tooltip` | 干净 | ✅ |

### 2.6 `hasSourceDocument` 是否兼顾功能点

| 方案 | 行为 | 裁决 |
|---|---|---|
| A | 只看 `functions`（现状） | 「功能无文档来源、功能点有文档来源」的边角数据下，功能点气泡缺文档名 |
| **B（采纳）** | `functions.some(...) || Object.values(points).flat().some(...)` | 覆盖该边角；最多多一次幂等的 `GET /documents`，正常数据下**零新增请求** |

---

## 3. 文件清单与改动量

| 文件 | 动作 | 预估改动 | 任务 |
|---|---|---|---|
| `app/baselines/schemas.py` | 改 | +2 行（两字段） | T159 |
| `app/baselines/service.py` | 改 | +2 行（dict 两键） | T159 |
| `app/baselines/router.py` | 改 | +2 行（两处构造各多两参） | T159 |
| `tests/baselines/test_feature_point_trace.py` | **新建** | ~90 行 / 4 条 | T159 |
| `web/src/pages/structuredPoints.tsx` | **新建** | ~110 行 | T160 |
| `web/src/pages/BaselineDetailPanel.tsx` | 改 | ~15 行（`StructuredText` 换成组件；标题行 flex） | T160 / T161 |
| `web/src/pages/baselineSourceTrace.ts` | **新建** | ~60 行 | T161 |
| `web/src/api/index.ts` | 改 | +2 行（`BaselineFeaturePoint`） | T161 |
| `web/src/pages/ProjectBaselineTree.tsx` | 改 | ~3 行（`hasSourceDocument`） | T161 |
| `tests/e2e/test_baseline_ui_polish_ui.py` | **新建** | ~170 行 / 3 条 | T162 |
| `PROGRESS.md` / `specs/验证约定.md` / 本目录三件套 | 改 | 收尾回填 | T163 |

**合计：新建 4 个文件（含 1 个 pytest、1 个 e2e），改 7 个既有文件，业务代码净增 < 200 行。**

### 3.1 收官后的实际改动面（2026-12-01 实测）

计划只覆盖 T159 ~ T162 + T163；中途追加的 T162.5 / T164 ~ T168 另计。
**整期实际**：代码与测试合计 **23 个文件**、**+2712 / −452**（不含文档）。

| 部分 | 实际 |
|---|---|
| 后端 `app/` | **3 文件 / 4 处 / +23 −0**（`router.py +6`、`schemas.py +11`、`service.py +6`）——比计划多 3 行注释，逻辑一行不多 |
| 前端 `web/` | **12 文件 / +1128 −342**：新建 5（`structuredPoints.ts` 83 / `StructuredPointList.tsx` 90 / `baselineSourceTrace.ts` 103 / `BaselineSourceTraceButton.tsx` 75 / `baselineTree.css` 36）、改 7（`BaselineDetailPanel.tsx` 419 / `baselineTreeNodes.tsx` 472 / `ProjectBaselineTree.tsx` 927 / `ProjectBaselineTreeDialogs.tsx` 761 / `ProjectBaselineSnapshots.tsx` / `api/index.ts` / `package.json`） |
| 测试 `tests/` | **8 文件 / +1561 −110**：新建 1 pytest + 3 e2e；改 `helpers.py` + 4 个既有 e2e |
| 迁移 | **零**（head 保持 `0030`，迁移文件 30 个） |

> **计划与实际的偏离**：
> - 逻辑与组件**分文件**（`structuredPoints.ts` / `StructuredPointList.tsx`、
>   `baselineSourceTrace.ts` / `BaselineSourceTraceButton.tsx`）——同文件混放会触发
>   oxlint 的 `react/only-export-components`；
> - `ProjectBaselineTree.tsx`(927) 与 `ProjectBaselineTreeDialogs.tsx`(761) **超 400 行阈值**，
>   本期只做加法不重构（已登记 Backlog）。

---

## 4. 红线（零改动清单）

以下文件**一个字节都不许动**：

```
migrations/versions/**                       ← 本期无迁移，head 保持 0030
app/models/**                                ← 零表结构
app/incremental/**                           ← 05 期 prompt 与判定
app/process_baselines/**                     ← 10 期流程基线
app/llm/**                                   ← 模型侧
app/common/errors.py                         ← 零新增错误码
web/src/pages/baselineTreeNodes.tsx          ← 树的 DOM 与摘要
web/src/pages/ProjectBaselineTreeDialogs.tsx ← 三个弹窗表单
web/package.json                             ← 不引入依赖
tests/e2e/test_baseline_detail_ui.py         ← 既有 e2e 断言
tests/e2e/test_baseline_structured_ui.py     ← 既有 e2e 断言
tests/baselines/**（除新建的 1 个文件）        ← 既有后端断言
```

`app/baselines/service.py` 是**唯一允许改动的后端业务文件**，且只允许动
`list_feature_points` 的返回 dict（+2 行，**删除行必须为 0**）。

---

## 5. 测试计划

| 层 | 文件 | 覆盖 AC | 说明 |
|---|---|---|---|
| 后端 | `tests/baselines/test_feature_point_trace.py`（新建 4 条） | AC-263 | 手工点两字段为 None；推导采纳点两字段有值；列表接口含这两个键；写接口传这两个字段仍 400 |
| 前端 e2e | `tests/e2e/test_baseline_ui_polish_ui.py`（新建 3 条） | AC-258 / 259 | 造带编号 + 换行的值 → 3 条序号；造单行值与 `v2.0` 反例 → 不拆、逐字相等 |
| 前端 e2e | 同上（第 2 条） | AC-260 | 手工功能 → 悬浮按钮 → 气泡「手工添加」 |
| 前端 e2e | 同上（第 3 条） | AC-261 / 262 | 走真实「上传 → 生效 → 推导 → 采纳」→ 功能与功能点气泡都含《支付需求》与时间；再造一条 `source_method='incremental_new'` 直接改库（用 `support` 直连，与 12.6 的做法一致）→ 气泡含「增量分析补充」 |
| 回归 | 全量 pytest + e2e + build + lint | AC-264 | 数量只增不减 |

> **为什么要「直改库」造 `incremental_new`**：04 期至今**没有写入方**
> （`specs/04-baseline/spec.md:43` 明写「本期无写入方」）。
> e2e 库里用一条 `UPDATE baseline_feature_points SET source_method='incremental_new' ...`
> 造数据，只验证**展示**，不引入写入逻辑。

---

## 6. 验证命令

```powershell
# 0) 环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 1) 后端定向（T159）
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_feature_point_trace.py -q

# 2) 后端全量（AC-264，串行更稳）
.\.venv\Scripts\python.exe -m pytest -q

# 3) 迁移 head 必须仍是 0030
.\.venv\Scripts\python.exe -m alembic heads

# 4) 红线：表结构与迁移零改动
git diff --stat migrations/ app/models/

# 5) 前端构建与静态检查
cd web; npm run build; npm run lint

# 6) 前台用例（自动起 8001/5174 + 自检 + 收尾）
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline_ui_polish

# 7) e2e 全量
.\.venv\Scripts\python.exe scripts\run_e2e.py
```

---

## 7. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| **序号污染 `to_have_text`** | 12.7 的 4 条 e2e 变红，提示 `1用户名输入框…` | 条目数 < 2 走不拆分支；先跑 `-k baseline_structured` 确认零回归再继续 |
| **`v2.0` / `3.5 秒` 被误切** | 文本少了一半 | 严格编号正则（`.` 后必须空白）；AC-259 用反例钉死 |
| **`incremental_new` 判在 `source_type` 上** | 气泡永远显示「文档推导生成」 | 两级判定 + 代码注释；AC-262 专门造 `source_method` 数据 |
| **时间格式随 locale 变** | 本机过、CI 红 | 手工拼 `MM-DD HH:mm`，禁用 `toLocaleString()` |
| **`baseline-detail-title` 被按钮污染** | `to_have_text(FUNCTION)` 变成「账号密码登录来源」 | 标题元素独立，按钮作 flex 兄弟节点 |
| **Tooltip 未悬浮就断言** | 元素不存在 → 超时 | `hover()` 后 `expect(tooltip).to_be_visible()`；不要用固定 `wait_for_timeout` |
| **同一页面多个 Tooltip 命中** | strict mode violation | 气泡文案统一挂 `baseline-detail-source-tooltip`，定位时限定 `.ant-tooltip:visible` |
| **功能点气泡没有文档名** | 文案只有「由文档推导生成 · …」 | 检查 T159 是否真的透出字段；`documentNames` 是否已加载（父组件 effect） |
| **`hasSourceDocument` 改错导致死循环请求** | 网络面板刷屏 | 依赖仍是布尔值（`useMemo` 出 bool），不是数组 |
| **`BaselineDetailPanel.tsx` 破 450 行** | 违反拆分约定 | 解析与文案已经在两个新文件里；面板只接线 |
| **`variant="outlined"` 在 antd 6 上视觉与截图不符** | 按钮偏白、无浅蓝底 | 先按 `color="primary" variant="outlined"` 实现，截图核对不过再退 `variant="filled"`；**不新增 CSS 文件** |
| **顺手删掉来源四行做「视觉收敛」** | `test_baseline_detail_ui.py:266-275` 三处红 | 红线（spec §3.6）；`tasks.md` §4 有对应验证命令 |
