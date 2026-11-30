# 12.6 · 功能基线展示重构 · 技术方案

> 配套 [spec.md](./spec.md)（AC-240 ~ AC-247）与 [tasks.md](./tasks.md)。
> 执行口径一律以 [specs/验证约定.md](../验证约定.md) 为准，本文件不重复展开。
> 本文只写**技术方案**，业务语义裁决在 spec.md。

---

## 1. 【用户明确点名的问题】后端接口要改吗？

### 1.1 结论

**后端接口不需要改。一个都不用改。**

而且——**项目里压根就不存在「功能基线的树形结构接口」**，
所以"调研树形接口是否返回了 description"这个问题的前提需要先纠正：

| 用户假设 | 实际情况 |
|---|---|
| 「有获取树形结构的接口」 | ❌ **没有**。前端用**三个扁平列表接口**自己拼树 |
| 「那个接口可能没返回 description」 | ✅ **返回了**。三个接口**都**返回 `description` |

### 1.2 现有的"树"是怎么来的

前端 [ProjectBaselineTree.tsx:97-122](../../web/src/pages/ProjectBaselineTree.tsx)：

```typescript
const reload = useCallback(async () => {
  const [modulePage, functionPage] = await Promise.all([
    listBaselineModules(projectId, { status: statusFilter, page_size: 200 }),
    listBaselineFunctions(projectId, { status: statusFilter, page_size: 200 }),
  ])
  setModules(modulePage.items)
  setFunctions(functionPage.items)
  ...
}, [projectId, statusFilter])
```

然后功能点**懒加载**（[ProjectBaselineTree.tsx:148-159](../../web/src/pages/ProjectBaselineTree.tsx)）：

```typescript
const loadPoints = useCallback(async (functionId: number) => {
  if (points[functionId]) return
  const list = await listBaselineFeaturePoints(projectId, functionId)
  setPoints((prev) => ({ ...prev, [functionId]: list }))
}, [projectId, points])
```

树结构由 [baselineTreeNodes.tsx:50-265](../../web/src/pages/baselineTreeNodes.tsx) 的
`buildBaselineTreeData` 在**前端内存里**拼：模块 → 按 `module_id` 过滤功能 → 按 `function_id` 过滤功能点。

> 项目里唯一返回整棵树的接口是
> `GET .../baselines/reviews/{revision_id}/tree`（审核用的**待审树**），
> 它的 `ReviewTreeNode` 也带 `description`
> （[schemas.py:236-245](../../app/baselines/schemas.py)），但**本期不碰**。

### 1.3 现有接口返回的数据结构（完整字段清单）

以下三个接口的响应体**都已经带 `description`**，本期的数据源就是它们。

#### ① `GET /api/projects/{project_id}/baselines/modules`

**响应信封**：`Page[ModuleOut]` = `{ items, total, page, page_size }`

```json
{
  "items": [
    {
      "id": 12,
      "name": "账号模块",
      "description": "包含登录、注册、找回密码",   // ← 已有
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

| 字段 | 类型 | 来源 |
|---|---|---|
| `id` | int | `service.py:299` |
| `name` | str | `service.py:300` |
| **`description`** | **str \| null** | **`service.py:302`** |
| `sort_order` | int | `service.py:303` |
| `source_type` | str | `service.py:304` |
| `status` | str | `service.py:305` |
| `function_count` | int | `service.py:306` |
| `created_at` | datetime | `service.py:307` |

> 查询是 `select(BaselineModule)` **全实体**，无 `select_related` / `load_only` / `defer`，
> 所以 `description` 自动带出。schema 声明在 [schemas.py:74-82](../../app/baselines/schemas.py)。

#### ② `GET /api/projects/{project_id}/baselines/functions`

**响应信封**：`Page[FunctionOut]`

```json
{
  "items": [
    {
      "id": 10096,
      "module_id": 12,
      "module_name": "账号模块",
      "name": "账号密码登录",
      "description": "包含用户名/密码/登录按钮，仅支持手机号",  // ← 已有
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

| 字段 | 类型 | 来源 |
|---|---|---|
| `id` | int | `service.py:555` |
| `module_id` | int | `service.py:556` |
| `module_name` | str | `service.py:557` |
| `name` | str | `service.py:558` |
| **`description`** | **str \| null** | **`service.py:564`** |
| `version_no` | int | `service.py:565` |
| `source_type` | str | `service.py:566` |
| `status` | str | `service.py:567` |
| `moved_from_module_id` | int \| null | `service.py:568` |
| `source_document_id` | int \| null | `service.py:569` |
| `source_version_id` | int \| null | `service.py:570` |
| `source_chapter_id` | int \| null | `service.py:571` |
| `source_chapter_title` | str \| null | `service.py:572` |
| `source_method` | str \| null | `service.py:573` |
| `source_analysis_id` | int \| null | `service.py:574` |
| `label_types` | list[str] | `service.py:575` |
| `feature_point_count` | int | `service.py:576` |
| `feature_point_label_count` | int | `service.py:577` |
| `created_at` | datetime | `service.py:578` |

> schema 声明在 [schemas.py:159-178](../../app/baselines/schemas.py)。
> **注意**：追溯字段（`source_*`）接口**已经返回了**——
> 但按 spec §3.4 的口径，前端要**把 id 换成业务名称**再展示。

#### ③ `GET /api/projects/{project_id}/baselines/functions/{function_id}/feature-points`

**响应**：**裸数组**（无分页信封！）

```json
[
  {
    "id": 5630,
    "function_id": 10096,
    "name": "扫码入口",
    "description": "首页右上角扫一扫图标",   // ← 已有
    "source_type": "manual",
    "status": "active",
    "label_types": [],
    "created_at": "2026-11-20T10:06:00"
  }
]
```

| 字段 | 类型 | 来源 |
|---|---|---|
| `id` | int | `service.py:762` |
| `function_id` | int | `service.py:763` |
| `name` | str | `service.py:764` |
| **`description`** | **str \| null** | **`service.py:768`** |
| `source_type` | str | `service.py:769` |
| `status` | str | `service.py:770` |
| `label_types` | list[str] | `service.py:771` |
| `created_at` | datetime | `service.py:772` |

> schema 声明在 [schemas.py:148-156](../../app/baselines/schemas.py)。

### 1.4 前端类型也已就绪

[web/src/api/index.ts](../../web/src/api/index.ts)：

```typescript
export interface BaselineModule {            // :358
  id: number
  name: string
  description: string | null                  // :361 已有
  ...
}
export interface BaselineFunction {          // :369
  id: number
  module_id: number
  module_name: string
  name: string
  description: string | null                  // :374 已有
  ...
}
export interface BaselineFeaturePoint {      // :391
  id: number
  function_id: number
  name: string
  description: string | null                  // :394 已有
  ...
}
```

### 1.5 那问题到底出在哪

**出在前端渲染层**。`web/src/pages/baselineTreeNodes.tsx` 的三处 `title` JSX：

```tsx
// 模块（:69-139）
title: (
  <Space size={6} wrap>
    <Typography.Text strong>{module.name}</Typography.Text>
    <Tag>{module.function_count} 个功能</Tag>
    {canWrite && ( ... 新增功能 / 重命名 / 迁移功能 / 归档 / 删除 ... )}
  </Space>
),

// 功能（:146-213）
title: (
  <Space size={6} wrap>
    <Typography.Text>{fn.name}</Typography.Text>
    <Tag color="blue">第 {fn.version_no} 版</Tag>
    <Tag color={fn.source_type === 'manual' ? 'default' : 'cyan'}>...</Tag>
    ...
  </Space>
),

// 功能点（:217-260）
title: (
  <Space size={6} wrap>
    <Typography.Text type="secondary">{point.name}</Typography.Text>
    ...
  </Space>
),
```

**三处都没有 `description`。** 数据到了前端，只是从来没被渲染出来。

### 1.6 为什么"后端不改"是正确选择（而不是权宜之计）

| 若新增一个「整树接口」 | 结果 |
|---|---|
| 优点 | 一次请求拿全树，少两次往返 |
| 缺点 1 | **要重写 8 条基线 e2e 的树定位**（`_tree_node(page, "支付模块")` 依赖 antd Tree 的 DOM 结构）——收益为零、风险巨大 |
| 缺点 2 | 破坏"功能点懒加载"（大项目下懒加载是有意义的优化） |
| 缺点 3 | 违反用户红线「单次改动文件 ≤ 5」——新增接口要动 router + schemas + service + 前端 api + 组件，**必然超** |
| 缺点 4 | 与 spec §5.2「不新增整树接口」的红线冲突 |

**结论**：数据已经够用，**改渲染就够了**。

---

## 2. 05 期大模型的"缺描述"怎么修？

### 2.1 根因：描述在 SELECT 列表里就不存在

[app/incremental/context.py:106-150](../../app/incremental/context.py)：

```python
def baseline_index(session: Session, *, project_id: int) -> dict[tuple[str, int], str]:
    """当前结构的 `(target_type, target_id) → name` 索引。"""
    module_ids = list(session.scalars(
        select(BaselineModule.id).where(
            BaselineModule.project_id == project_id,
            BaselineModule.status == "active",
        )
    ))
    if not module_ids:
        return {}

    functions = session.execute(
        select(BaselineFunction.id, BaselineFunction.name).where(   # ← ❌ 没有 description
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(module_ids),
        )
    ).all()
    index: dict[tuple[str, int], str] = {
        ("function", function_id): name for function_id, name in functions
    }

    function_ids = [function_id for function_id, _ in functions]
    if function_ids:
        points = session.execute(
            select(BaselineFeaturePoint.id, BaselineFeaturePoint.name).where(  # ← ❌ 没有 description
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFeaturePoint.function_id.in_(function_ids),
            )
        ).all()
        index.update({("feature_point", point_id): name for point_id, name in points})

    approved = approved_entities(session, project_id)
    if approved is not None:
        index = {key: name for key, name in index.items() if key in approved}
    return index
```

**`description` 在 SQL 层就被丢掉了。** 后面所有环节都无从谈起。

### 2.2 为什么模型会给出错误结论

第一遍 prompt 的实际内容（改造前）：

```
## 可对照的基线目标
- 功能#10096 用户扫码登录
- 功能#10097 账号密码登录
- 功能点#5630 扫码入口

## 章节：1.2 登录流程
（本章说"新增支持邮箱登录"）
```

模型看到「账号密码登录」这个名字，要判断"新增邮箱支持算不算变更"，
**它无从知道这个功能的原始定义是"仅支持手机号"**。
它只能靠名字猜——于是给出「无变化」这种错误结论。

有了描述之后：

```
## 可对照的基线目标
- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
- 功能#10097 账号密码登录 —— 未填写描述
- 功能点#5630 扫码入口 —— 首页右上角扫一扫图标
```

模型这才有依据判断"原本仅支持手机号，现在加了邮箱 → **变更**"。

### 2.3 P0：把 `baseline_index` 的 value 从 `str` 换成结构

```python
@dataclass(frozen=True)
class BaselineTarget:
    """基线目标：名字 + 描述。

    描述是**可选的上下文**，不是判定的依据——
    判定（AC-79 越界丢弃）只看 key 在不在索引里，与描述无关。
    """
    name: str
    description: str | None = None
```

```python
def baseline_index(
    session: Session, *, project_id: int
) -> dict[tuple[str, int], BaselineTarget]:
    """当前结构的 `(target_type, target_id) → BaselineTarget` 索引。"""
    ...
    functions = session.execute(
        select(
            BaselineFunction.id,
            BaselineFunction.name,
            BaselineFunction.description,
        ).where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(module_ids),
        )
    ).all()
    index: dict[tuple[str, int], BaselineTarget] = {
        ("function", function_id): BaselineTarget(name=name, description=description)
        for function_id, name, description in functions
    }
    ...
```

**关键：`key` 集合完全不变**，所以：
- `engine.py:217` 的 `if key not in index`（越界丢弃）**语义不变**；
- `tests/baselines/test_review_items.py:439` 的 `assert ("function", id) in index` **不破**。

### 2.4 P0：清单渲染带描述

```python
def _target_line(target_type: str, target_id: int, target: BaselineTarget) -> str:
    label = "功能" if target_type == "function" else "功能点"
    head = f"- {label}#{target_id} {target.name}"
    if not target.description:
        return f"{head} —— 未填写描述"
    return f"{head} —— {target.description}"
```

```python
def render_baseline_brief(
    index: dict[tuple[str, int], BaselineTarget], *, max_chars: int | None = None
) -> str:
    ...
    lines = [
        _target_line(target_type, target_id, target)
        for (target_type, target_id), target in sorted(index.items())
    ]
```

**为什么描述追加在 name 之后同一行**（而不是换行另起一段）：

| 方案 | 既有断言 `"功能#10096 用户扫码登录" in brief` | 渲染可读性 | 截断逻辑 |
|---|---|---|---|
| **同一行追加**（采纳） | ✅ **不破**（子串仍在） | 好 | 不变（按行累计字符） |
| 换行另起一段 | ⚠️ 描述行会插在下一个目标行中间，顺序失控 | 差 | 要重写 |

> **顺带确认了可复现性**：`render_baseline_brief` 的排序是 `sorted(index.items())`
> ——按 key 排序，**同一次分析渲染结果稳定**。改成 dataclass 后排序键不变，**稳定性不变**。

### 2.5 P0：字符预算分档

**问题**：`BASELINE_BRIEF_MAX_RATIO = 0.4`，清单最多占输入预算 40%，
剩下 60% 给章节正文。加了描述后每行可能翻数倍，清单会吃掉绝大部分预算，
**章节正文被挤没**——而正文恰恰是模型判断的**依据**
（`engine.py:166` 已经在超限时记 WARN 并截断正文）。

**改法**：按"清单里有没有带描述"分档。

```python
# 基线清单最多占输入预算的比例。剩下的留给章节正文——
# 清单太长会把正文挤没，模型拿不到内容就无从判断。
BASELINE_BRIEF_MAX_RATIO = 0.4

# 清单里**有描述**时的比例上限：描述会显著拉长每行，
# 清单占比必须降档，否则章节正文（模型判断的依据）会被挤没。
BASELINE_BRIEF_MAX_RATIO_WITH_DESC = 0.25

# 比例下限：即使描述极多，也要给清单留一点预算——
# 清单全没了，模型连"有哪些目标"都不知道了。
BASELINE_BRIEF_MIN_RATIO = 0.1
```

```python
def _brief_ratio(index: dict[tuple[str, int], BaselineTarget]) -> float:
    """清单的预算比例：清单里有描述就降档。"""
    has_desc = any(target.description for target in index.values())
    if not has_desc:
        return BASELINE_BRIEF_MAX_RATIO
    return BASELINE_BRIEF_MAX_RATIO_WITH_DESC
```

截断逻辑：

```python
if max_chars is not None:
    ratio = _brief_ratio(index)
    budget = max(0, int(max_chars * ratio))
    kept: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + 1
        if used + cost > budget:
            break
        kept.append(line)
        used += cost
    omitted = len(lines) - len(kept)
    if omitted:
        kept.append(f"- （其余 {omitted} 项基线目标已省略）")
    lines = kept
```

**为什么是 0.25 / 0.1 这两个数**（`incremental_max_input_chars` 默认 8000）：

| 场景 | 清单行长 | 能放几条 | 章节正文剩余 |
|---|---|---|---|
| 现状（无描述，ratio=0.4） | ~20 字 | ~160 条 | ~4800 字 |
| 有描述（ratio=0.25，描述 20 字） | ~45 字 | ~44 条 | ~6000 字 |
| 描述很长（ratio=0.1，描述 200 字） | ~225 字 | ~3 条 | ~7200 字 |

**下限 0.1 的意义**：极端情况下清单至少能放下 1~3 条目标，
模型至少知道"存在这些目标"，比清单整个消失要好。

**为什么不改 `BASELINE_BRIEF_MAX_RATIO = 0.4` 这个常量本身**：
`tests/incremental/test_baseline_brief.py:76` 断言
`len(brief) <= int(1000 * BASELINE_BRIEF_MAX_RATIO) + 40`。
该用例的 index 全是 `f"功能{i}"`（**无描述**）→ 走 0.4 档 → 断言**不破**。
保留常量名与默认值 = 既有断言零改动。

### 2.6 P0：`engine.py` 只改类型标注

[app/incremental/engine.py:153](../../app/incremental/engine.py)：

```python
def _process_chapter(
    ...
    index: dict[tuple[str, int], str],   # ← 改成 BaselineTarget
    ...
)
```

**只改这一处标注**，逻辑一行不动：
`engine.py:217` 的 `if key not in index` 对 dict 的 key 集合判断，与 value 类型无关。

### 2.7 P1：第二遍 prompt 带描述

第二遍（2b-2 按点分治）的 prompt 现在长这样
（[app/incremental/context2b.py:53](../../app/incremental/context2b.py)）：

```python
prefix = f"{template.user_prompt}\n\n## {target_label}：{name}\n## 局部结论\n{scope_text}\n## 关联章节\n"
```

**只有名字。** 模型被问到"这个功能点变了吗"，却不知道这个功能点是什么。

**改法**：加两行描述锚点。

```
## 功能点：提交订单
## 目标描述：首页右上角扫一扫图标
## 所属功能：账号密码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
## 所属模块：账号模块 —— 包含登录、注册、找回密码
## 局部结论
[changed] 1.2 登录流程：新增邮箱登录方式
## 关联章节
- 1.2 登录流程：……
```

```python
def build_user_prompt(
    template: PromptTemplate,
    *,
    target_label: str,
    name: str,
    scope: Iterable[tuple[str, str, str | None]],
    chapters: Iterable[tuple[str, str]],
    max_chars: int | None = None,
    description: str | None = None,
    parent_context: Iterable[tuple[str, str, str | None]] = (),
) -> str:
    ...
    prefix = f"{template.user_prompt}\n\n## {target_label}：{name}\n"
    if description:
        prefix += f"## 目标描述：{description}\n"
    for parent_label, parent_name, parent_description in parent_context:
        line = f"## {parent_label}：{parent_name}"
        if parent_description:
            line += f" —— {parent_description}"
        prefix += f"{line}\n"
    prefix += f"## 局部结论\n{scope_text}\n## 关联章节\n"
```

**为什么锚点行 `## {target_label}：{name}` 本身不改**：
`tests/incremental/test_second_pass_engine.py:98` 断言
`assert "## 功能点：提交订单" in call.user`。描述走**新增的行**，
锚点行一字不动 → 断言不破。

**为什么描述要截断到 200 字**：第二遍是**逐目标**调用，
目标多时 prompt 会成倍变长。`description` 在库里最长 500 字，
全量塞进去会让 `max_chars` 频繁触发截断（只截尾部摘要，锚点还在）。
截到 200 字是"够模型判断"的最小充分长度。

```python
# 描述进 prompt 的长度上限：库里最长 500 字，
# 全量塞进逐目标 prompt 会挤掉关联章节摘要（那是判断证据）。
MAX_DESCRIPTION_IN_PROMPT = 200
```

### 2.8 P1：怎么拿到"所属功能 / 模块"

**方案**：在 `app/incremental/context.py` 里加一个平行的查询。

```python
def baseline_targets(
    session: Session, *, project_id: int
) -> dict[tuple[str, int], BaselineTarget]:
    """当前结构的目标详情（含所属功能 / 模块的名字与描述）。

    与 `baseline_index` 同口径（归档排除 + 审核驳回排除），
    额外带出**父级**上下文，供第二遍 prompt 用。
    """
```

**关键约束**：`app/incremental/context.py` **不能 import `app.baselines.service`**，
只能 import `app.baselines.approval`（`approved_entities`）——这条已经满足。

> **为什么不能复用 `app/baselines/service.py::_collect_structure`**：
> 那是 `baselines` 的服务层，`incremental` import 它会形成
> `baselines.service → derive → incremental.context → baselines.service` 的循环依赖
> （[app/baselines/approval.py:1-8](../../app/baselines/approval.py) 的注释明确警告过这个坑：
> "不 import 服务层（避免 `service → derive → incremental.context → 本模块` 的循环）"）。

### 2.9 P1：`PointIndex` 加并行字段，**不改** `names`

[app/incremental/second_pass.py:65-73](../../app/incremental/second_pass.py)：

```python
@dataclass
class PointIndex:
    """2b-1 的输出：结论、功能→功能点、章节引用图、名称。"""
    conclusions: dict[tuple[str, int], list[LocalConclusion]]
    function_points: dict[int, list[int]]
    chapter_links: dict[int, list[int]]
    names: dict[tuple[str, int], str]        # ← 不动！
    chapters: dict[int, DocumentChapter]
```

**裁决：新增并行字段，`names` 保持 `dict[key, str]` 不变。**

| 方案 | `tests/incremental/test_second_pass_index.py:86` 的 `assert index.names[...] == "提交订单"` |
|---|---|
| 改 `names` 的类型 | ❌ **要改既有断言**（红线） |
| **新增并行字段（采纳）** | ✅ **不改** |

```python
@dataclass
class PointIndex:
    """2b-1 的输出：结论、功能→功能点、章节引用图、名称、目标详情。"""
    conclusions: dict[tuple[str, int], list[LocalConclusion]]
    function_points: dict[int, list[int]]
    chapter_links: dict[int, list[int]]
    names: dict[tuple[str, int], str]
    chapters: dict[int, DocumentChapter]
    # 12.6 期新增：目标的描述 + 所属功能 / 模块，供第二遍 prompt 用。
    # 与 `names` 并行而不是替换——`names` 的类型被既有断言依赖，不动。
    targets: dict[tuple[str, int], BaselineTarget] = field(default_factory=dict)
    parents: dict[tuple[str, int], list[ParentContext]] = field(default_factory=dict)
```

**新字段必须带 `default_factory` 且放末尾**——否则任何位置参数构造的调用会破。

### 2.10 05 期改动的完整文件清单

| 文件 | 改什么 | 阶段 | 行数 |
|---|---|---|---|
| `app/incremental/context.py` | `BaselineTarget` dataclass、`baseline_index` 带描述、`baseline_targets`（带父级）、`render_baseline_brief` 渲染描述、预算分档 | P0 | ~120 |
| `app/incremental/engine.py` | `index` 类型标注改 `dict[key, BaselineTarget]` —— **只改标注，逻辑不动** | P0 | **2** |
| `app/incremental/context2b.py` | `build_user_prompt` 增加 `description` / `parent_context` 参数 | P1 | ~30 |
| `app/incremental/second_pass.py` | `PointIndex` 加 `targets` / `parents` 字段；`run_point_pass` 传参 | P1 | ~40 |
| `app/llm/mock.py` | **不动**（Mock 只按 system 前缀分流，不解析 user） | — | 0 |

---

## 3. 前端方案

### 3.1 组件拆分（3 个代码文件）

| 文件 | 动作 | 行数估算 | 职责 |
|---|---|---|---|
| `web/src/pages/ProjectBaselineTree.tsx` | **改** | 579 → ~660 | 容器：数据加载、筛选、写操作、树 + 详情面板的两栏布局 |
| `web/src/pages/BaselineDetailPanel.tsx` | **新建** | ~230 | 详情面板（`Descriptions` + 来源追溯的业务名称映射） |
| `web/src/pages/baselineTreeNodes.tsx` | **改** | 266 → ~310 | 树的节点渲染（挂 `entity` + 描述摘要） |
| `web/src/pages/baselineMeta.ts` | **不动** | 54 | 复用现有的 `SOURCE_TYPE_OPTIONS` / `LABEL_TYPE_META`；`SOURCE_METHOD_META` 放在详情面板文件里（**只有它用**） |

> **不重写** `ProjectBaselineTree.tsx`、**不拆** `ProjectBaselineTreeDialogs.tsx`。
> 见 spec §6.3 的理由。

### 3.2 `ProjectBaselineTree.tsx` 的改动

**（1）新增选中状态**

```typescript
/** 当前选中的节点（树 → 详情面板）。`null` 表示未选中。 */
type SelectedNode =
  | { kind: 'module'; module: BaselineModule }
  | { kind: 'function'; fn: BaselineFunction }
  | { kind: 'feature_point'; point: BaselineFeaturePoint; functionId: number }
```

**（2）树加 `onSelect`**

```tsx
<Tree
  treeData={treeData}
  selectedKeys={selectedKey ? [selectedKey] : []}
  onSelect={(keys, info) => {
    if (!keys.length) return
    setSelected((info.node as BaselineDataNode).entity ?? null)
  }}
  ...
/>
```

**`info.node` 拿不到原始对象的解法**：antd 的 `info.node` 是 `DataNode`，
`title` 是渲染好的 JSX，拿不到原始对象。**两条路**：

| 方案 | 评价 |
|---|---|
| 从 `info.node.key` 反解 | key 格式是 `m-{id}` / `f-{id}` / `p-{id}`，**但 `p-{id}` 不带 functionId**，反解需要 O(n) 扫描 `points` |
| **在 `buildBaselineTreeData` 里把原始对象挂到 `DataNode` 上**（采纳） | O(1)，且不依赖 key 格式 |

```typescript
// antd 的 DataNode 是开放的，可以挂自定义字段
export interface BaselineDataNode extends DataNode {
  /** 原始数据对象：详情面板直接用，不用反解 key。 */
  entity?: BaselineNodeEntity
}

export type BaselineNodeEntity =
  | { kind: 'module'; module: BaselineModule }
  | { kind: 'function'; fn: BaselineFunction }
  | { kind: 'feature_point'; point: BaselineFeaturePoint; functionId: number }
```

在 `buildBaselineTreeData` 里给每个节点挂 `entity`，
`onSelect` 时直接 `setSelected(info.node.entity)`。

**（3）两栏布局**

```tsx
<div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'flex-start' }}>
  <div style={{ flex: '0 0 420px', minWidth: 320 }}>
    {/* 筛选栏 + Tree */}
  </div>
  <div style={{ flex: '1 1 480px', minWidth: 360 }}>
    <BaselineDetailPanel selected={selected} documentNames={documentNames} />
  </div>
</div>
```

**（4）文档名映射（1 次请求，条件触发）**

```typescript
/** 文档 id → 文档名（业务名称，不暴露内部 id）。 */
const [documentNames, setDocumentNames] = useState<Record<number, string>>({})

/** 有来源文档的功能（手工建的是 null，不请求）。 */
const hasSourceDocument = useMemo(
  () => functions.some((fn) => fn.source_document_id !== null),
  [functions],
)

useEffect(() => {
  if (!hasSourceDocument) return
  let cancelled = false
  listDocuments(projectId)
    .then((docs) => {
      if (cancelled) return
      const names: Record<number, string> = {}
      for (const doc of docs) names[doc.id] = doc.name
      setDocumentNames(names)
    })
    .catch((error) => message.error(errorMessage(error)))
  return () => {
    cancelled = true
  }
}, [projectId, hasSourceDocument])
```

> **为什么用 `listDocuments` 而不是 `listVersions`**：
> `DocumentItem.active_version` 只有**当前活跃版本**，而基线记录的是
> **推导当时的那个版本**（可能是旧版本）。`active_version` 对不上时只能显示"未知"，
> 会误导。**版本号展示本期直接砍掉**（spec §2.2）——文档名 + 章节标题已经够用。

### 3.3 `BaselineDetailPanel.tsx`（新建）

```tsx
import { Descriptions, Empty, Space, Tag, Typography } from 'antd'
import type { BaselineFeaturePoint, BaselineFunction, BaselineModule } from '../api'
import { LABEL_TYPE_META } from './baselineMeta'
import type { BaselineNodeEntity } from './baselineTreeNodes'

interface Props {
  selected: BaselineNodeEntity | null
  /** 文档 id → 文档名（业务名称）。 */
  documentNames: Record<number, string>
}

/** 来源方式 → 中文（追溯字段，不暴露枚举原值）。 */
const SOURCE_METHOD_META: Record<string, string> = {
  baseline_reverse: '文档反推',
  incremental_new: '增量分析新增',
}

/** 来源类型 → 中文。 */
const SOURCE_TYPE_LABELS: Record<string, string> = {
  manual: '手工添加',
  document_derived: '文档解析',
}
```

> **为什么 `SOURCE_METHOD_META` 放在这个文件里而不是 `baselineMeta.ts`**：
> 只有详情面板用得到它。放进 `baselineMeta.ts` 要多改一个文件，
> 而 `baselineMeta.ts` 现在 54 行、正好是"基线树用到的展示元数据"的定位，
> 加一个只有单一消费者的常量反而增加耦合。**文件数红线优先。**

**描述的渲染（核心）**：

```tsx
/**
 * 描述正文：**完整展示，不截断**。
 *
 * 用户诉求是"完全看不到我之前填写的描述"——
 * 截断等于没解决。长描述靠换行展示，不靠省略号。
 */
function DescriptionText({ description }: { description: string | null }) {
  if (!description) {
    return <Typography.Text type="secondary">未填写描述</Typography.Text>
  }
  return (
    <Typography.Paragraph
      style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}
      data-testid="baseline-detail-description"
    >
      {description}
    </Typography.Paragraph>
  )
}
```

**三层详情的内容**：

```tsx
function ModuleDetail({ module }: { module: BaselineModule }) {
  return (
    <>
      <Descriptions.Item label="模块名">{module.name}</Descriptions.Item>
      <Descriptions.Item label="描述" span={2}>
        <DescriptionText description={module.description} />
      </Descriptions.Item>
      <Descriptions.Item label="来源类型">
        {SOURCE_TYPE_LABELS[module.source_type] ?? module.source_type}
      </Descriptions.Item>
      <Descriptions.Item label="功能数">{module.function_count}</Descriptions.Item>
      <Descriptions.Item label="排序">{module.sort_order}</Descriptions.Item>
      <Descriptions.Item label="状态">{module.status === 'active' ? '在用' : '归档'}</Descriptions.Item>
      <Descriptions.Item label="创建时间">{new Date(module.created_at).toLocaleString()}</Descriptions.Item>
    </>
  )
}
```

**来源追溯块**：

```tsx
function SourceTrace({
  fn,
  documentNames,
}: {
  fn: BaselineFunction
  documentNames: Record<number, string>
}) {
  const documentName =
    fn.source_document_id !== null ? documentNames[fn.source_document_id] : undefined

  return (
    <>
      <Descriptions.Item label="来源类型">
        {SOURCE_TYPE_LABELS[fn.source_type] ?? fn.source_type}
      </Descriptions.Item>
      <Descriptions.Item label="版本">第 {fn.version_no} 版</Descriptions.Item>
      {/* 业务名称优先：查不到就不显示这一行，绝不显示裸 id */}
      {documentName && (
        <Descriptions.Item label="来源文档" data-testid="baseline-detail-source-document">
          {documentName}
        </Descriptions.Item>
      )}
      {fn.source_chapter_title && (
        <Descriptions.Item label="来源章节" data-testid="baseline-detail-source-chapter">
          {fn.source_chapter_title}
        </Descriptions.Item>
      )}
      {fn.source_method && (
        <Descriptions.Item label="来源方式">
          {SOURCE_METHOD_META[fn.source_method] ?? fn.source_method}
        </Descriptions.Item>
      )}
    </>
  )
}
```

> **注意 `source_chapter_id` 故意不展示**：`source_chapter_title` 已经承载了章节身份，
> 再显示一个内部 id 既冗余又违反 `ui-internal-id-hiding` 准则。
> `source_analysis_id` 也不展示（内部 id，且本期无写入方）。
> `source_version_id` 也不展示（见 spec §2.2）。

**标签块**：

```tsx
function LabelTags({ types }: { types: LabelType[] }) {
  if (!types.length) return <Typography.Text type="secondary">无</Typography.Text>
  return (
    <Space size={4} wrap data-testid="baseline-detail-labels">
      {types.map((type) => (
        <Tag key={type} color={LABEL_TYPE_META[type].color}>
          {LABEL_TYPE_META[type].label}
        </Tag>
      ))}
    </Space>
  )
}
```

> `LABEL_TYPE_META` 直接复用 [baselineMeta.ts](../../web/src/pages/baselineMeta.ts) —— **不动那个文件**。

### 3.4 `baselineTreeNodes.tsx` 的改动

**（1）加 `entity` 字段**

```typescript
export function buildBaselineTreeData(options: BaselineTreeNodeOptions): BaselineDataNode[] {
  ...
  return modules.map((module) => ({
    key: `m-${module.id}`,
    entity: { kind: 'module', module },
    title: (...),
    children: ...
  }))
}
```

**（2）加描述摘要**

```tsx
/**
 * 树节点上的描述摘要：单行截断，Tooltip 看全文。
 *
 * **完整描述在右侧详情面板**——树上只做"扫一眼知道有没有写描述"，
 * 不塞全文（节点上已经有 4~6 个 Tag，全塞会把树撑爆）。
 */
function DescriptionBrief({
  description,
  type,
  id,
}: {
  description: string | null
  type: string
  id: number
}) {
  if (!description) return null
  return (
    <Tooltip title={description}>
      <Typography.Text
        type="secondary"
        ellipsis
        style={{ maxWidth: 240 }}
        data-testid={`baseline-node-desc-${type}-${id}`}
      >
        {description}
      </Typography.Text>
    </Tooltip>
  )
}
```

**（3）选中高亮**

用 antd `Tree` 的**受控** `selectedKeys`（antd 自动高亮）——比自定义 className 更简单。

> **用 `selectedKeys` 而不是 `defaultSelectedKeys`**：
> `defaultSelectedKeys` 只在首次渲染生效，而数据是异步回来的。
> 这与现有代码里 `expandedKeys` 的处理是同一个坑
> （[ProjectBaselineTree.tsx:88-93](../../web/src/pages/ProjectBaselineTree.tsx) 有注释说明）。

**（4）既有按钮一个不动**

所有 `data-testid` 与 `onClick` 全部保持原样，只在 `title` 的 `<Space>` 里
**插入**一个 `<DescriptionBrief>`。因为 `<Space>` 是 `wrap` 的，
描述摘要会换行显示，不会挤掉按钮。

### 3.5 树节点上"点击"与"点按钮"的冲突

**现状**：节点上的按钮全部 `event.stopPropagation()`，所以点按钮不会触发选中。
**新增**：`onSelect` 只在**点节点本体**时触发。

antd `Tree` 的 `onSelect` 在点击按钮时**不会**触发——
按钮的 `stopPropagation()` 已经阻止了冒泡到 tree-node。
`Popconfirm` 包裹的删除按钮同理（`stopPropagation` 在 `<Button>` 上）。

**风险点**：`<Space>` 内的 `<Typography.Text>` 摘要被点击也会选中整个节点——
这是**期望行为**（点哪都是选这个节点）。

---

## 4. 接口一览

**本期零新增、零修改。**

| 方法 | 路径 | 权限 | 响应 | 本期 |
|---|---|---|---|---|
| GET | `/api/projects/{pid}/baselines/modules` | 项目成员 | `Page[ModuleOut]`（**含 `description`**） | **不改** |
| GET | `/api/projects/{pid}/baselines/functions` | 项目成员 | `Page[FunctionOut]`（**含 `description`**） | **不改** |
| GET | `/api/projects/{pid}/baselines/functions/{fid}/feature-points` | 项目成员 | `FeaturePointOut[]`（**含 `description`**） | **不改** |
| GET | `/api/projects/{pid}/documents` | 项目成员 | `DocumentItem[]`（**已有**，前端用于 id → 文档名映射） | **不改** |

**新增接口：0 个。修改接口：0 个。新增错误码：0 个。审计变更：0 个。**

---

## 5. 目录与文件

```
specs/12.6-baseline-tree-ux/
├── spec.md          ← 本期规格（AC-240 ~ AC-247）
├── plan.md          ← 本文
├── tasks.md         ← 任务清单（T145 ~ T150）
└── 收官总结.md       ← 收尾时补

【P0 · 5 个代码文件】
web/src/pages/BaselineDetailPanel.tsx   (新建) 详情面板
web/src/pages/ProjectBaselineTree.tsx   (改)   两栏布局 + 选中联动 + 文档名映射
web/src/pages/baselineTreeNodes.tsx     (改)   挂 entity + 描述摘要
app/incremental/context.py              (改)   索引带描述 + 清单渲染 + 预算分档
app/incremental/engine.py               (改)   仅类型标注 2 行

【P1 · 2 个代码文件】
app/incremental/context2b.py            (改)   prompt 带描述锚点
app/incremental/second_pass.py          (改)   PointIndex 加并行字段 + 传参

【零改动】
app/baselines/   app/models/   migrations/   app/llm/
web/src/pages/baselineMeta.ts   web/src/api/index.ts
```

---

## 6. 测试计划

| 层 | 文件 | 覆盖 | 阶段 |
|---|---|---|---|
| 后端（新建） | `tests/incremental/test_baseline_description_context.py` | 索引带描述 / 清单渲染 / 无描述渲染 / 顺序稳定 / 预算分档 / 父级上下文 / **越界丢弃不变** | P0 + P1 |
| 后端（既有） | `tests/incremental/test_baseline_brief.py` | **零改动**，断言不破 | — |
| 后端（既有） | `tests/incremental/test_second_pass_index.py` | **零改动**（`names` 类型不变） | — |
| 后端（既有） | `tests/incremental/test_second_pass_engine.py` | **零改动**（锚点行不变） | — |
| 后端（既有） | `tests/baselines/test_review_items.py` | **零改动**（key 集合不变） | — |
| e2e（新建） | `tests/e2e/test_baseline_detail_ui.py` | AC-240 ~ AC-244 | T150 |
| e2e（既有） | `tests/e2e/test_baselines_ui.py` | **零改动**，8 条全绿 | — |

### 6.1 新增后端用例的断言清单

| 用例 | 断言 |
|---|---|
| `baseline_index` 带描述 | `index[("function", id)].description == "仅支持手机号"` |
| 清单渲染描述 | `"- 功能#10096 用户扫码登录 —— 仅支持手机号" in brief` |
| 无描述时的渲染 | `"—— 未填写描述" in brief` |
| 渲染顺序稳定 | 两次渲染结果相同（`sorted` 不变） |
| 预算分档（有描述） | `len(brief) <= int(max_chars * 0.25) + 40` |
| 预算分档（无描述） | `len(brief) <= int(max_chars * 0.4) + 40` |
| 父级上下文 | `baseline_targets` 返回功能的父级是所属模块（P1） |
| 第二遍 prompt 带描述 | `"## 目标描述：仅支持手机号" in call.user`（P1） |
| 第二遍 prompt 带父级 | `"## 所属功能：账号密码登录 —— 仅支持手机号" in call.user`（P1） |
| **越界丢弃不变** | 模型返回不在索引里的 id → 仍进 `discarded`，`code == OUT_OF_BASELINE` |

### 6.2 新增 e2e 用例的断言清单

| 用例 | 断言 |
|---|---|
| AC-240 | 点功能节点 → `baseline-detail-description` 含完整描述（**逐字**） |
| AC-241 | 点模块 / 功能 / 功能点 → 三次详情都切换，`baseline-detail-description` 各自正确 |
| AC-242 | 详情含「文档解析」「来源章节」「变更」标签 |
| AC-243 | 详情含文档名，**不含** `#14` |
| AC-244 | 既有按钮与 testid 全部还在（逐个 `get_by_test_id`） |

---

## 7. 验证命令

```powershell
# 开跑前自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 定向
.\.venv\Scripts\python.exe -m pytest tests\incremental -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q

# 全量（只增不减）
.\.venv\Scripts\python.exe -m pytest -m "not e2e"

# e2e
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline

# 前端
cd web; npm run build; npm run lint
```

---

## 8. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| `Tree` 的 `selectedKeys` 只在首次生效 | 异步数据回来后高亮丢失 | 用**受控** `selectedKeys`（不是 `defaultSelectedKeys`），与现有 `expandedKeys` 的坑同源 |
| `info.node` 里拿不到原始对象 | 只能从 key 反解，功能点缺 `functionId` | 在 `buildBaselineTreeData` 里挂 `entity` 字段，O(1) 拿到 |
| `Popconfirm` 的删除按钮冒泡 | 点删除会同时选中节点 | 既有代码已 `stopPropagation()`，**保持不动**；新增 e2e 用例验证 |
| 描述摘要把按钮挤出可视区 | 节点行变高、按钮换行 | `<Space wrap>` 已存在；摘要限宽 240px + `ellipsis` |
| 清单加描述后超预算 | 章节正文被截断，`engine.py:166` 记 WARN | 预算分档（0.4 → 0.25 / 下限 0.1）；新增用例断言正文仍有空间 |
| `PointIndex` 加字段破坏既有构造 | 有测试用 `PointIndex(...)` 位置参数构造 | 新字段带 `default_factory` 且**放末尾** |
| 第二遍描述让 prompt 超 `max_chars` | 关联章节摘要被截掉 | 描述截断到 200 字 |
| `listDocuments` 在无来源文档时也发请求 | 无谓请求 | `hasSourceDocument` 条件判断，无来源文档时不请求 |
| 详情面板的 `Descriptions.Item` 在 `Descriptions` 外 | 渲染异常 | 详情块必须**作为 `Descriptions` 的 children** 渲染（子组件返回 fragment，antd 6 的 `Descriptions` 支持 `items` 或 children 两种写法——实现时按 children 写，并实跑确认渲染正常） |
| `Descriptions` 的 `column={2}` 在窄容器挤 | 详情表错位 | `bordered` + `column={2}`，antd 在容器变窄时自动降为 1 列 |
