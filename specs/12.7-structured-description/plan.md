# 12.7 · 功能基线描述结构化 · 技术方案

> 配套 [spec.md](./spec.md)（AC-248 ~ AC-257）与 [tasks.md](./tasks.md)。
> 执行口径一律以 [specs/验证约定.md](../验证约定.md) 为准，本文件不重复展开。
> 本文只写**技术方案**，业务语义裁决在 spec.md。
> **本文回答用户点名的三个问题**：
> ① 表结构：加列还是建扩展表？→ §1
> ② 向后兼容：旧的 `description` 怎么处理？→ §2
> ③ 前后端联动：表单怎么改、prompt 怎么组装？→ §4 / §5

---

## 1. 【用户点名】表结构：加列 vs 建扩展表

### 1.1 结论：直接在三张表上各加三列，不建扩展表

| 表 | 新增列 |
|---|---|
| `baseline_modules` | `ui_elements` / `constraints` / `expected_results` |
| `baseline_functions` | 同上 |
| `baseline_feature_points` | 同上 |
| `baseline_derive_candidates` | 同上（候选暂存，见 §3.4） |

### 1.2 为什么加列是对的（逐条对照扩展表方案）

**决定性论据一：查询点零改动。**

全项目取这三张表的地方**全是 `select(全实体)`**，三列自动带出：

| 查询点 | 位置 | 加列后 | 扩展表后 |
|---|---|---|---|
| 模块列表 | `service.py:283` `select(BaselineModule)` | **零改动** | 要 JOIN 或二次查询 |
| 功能列表 | `service.py:~500` `select(BaselineFunction)` | **零改动** | 同上 |
| 功能点列表 | `service.py:756` `select(BaselineFeaturePoint)` | **零改动** | 同上 |
| 05 期第一遍清单 | `context.py:209` `select(id, name, description)` | **多选三列** | **要改查询形状 + JOIN** |
| 05 期第二遍父级 | `context.py:267 / :281` | **多选三列** | 同上 |
| 审核快照 | `service.py:1928 / :1939 / :1958` | **零改动**（全实体） | 同上 |
| 审核待审树 | `service.py:1748`（复用快照结构） | **零改动** | 同上 |
| 文档推导 adopt | `service.py:2711 / :2745 / :2837` | **多传三个 kwarg** | **要按多态查回三字段** |

**决定性论据二：没有孤儿行问题。**

04 期删功能是**物理删除**（`app/baselines/service.py:678` `delete_function`）。
扩展表要存多态目标（`target_type` + `target_id`，照抄 `baseline_labels` 的
**不建 FK** 模式——因为建 FK 会把「删功能」变成 500，见
`app/models/process_baseline.py:18-20` 的注释），于是：

```
删功能 → 功能点的扩展行留在表里 → 孤儿行
```

要清孤儿，就得写额外逻辑 + 加额外索引。**加列没有这个问题**——
列随行一起被物理删除。

**决定性论据三：与 10 期「独立建表」的理由不冲突。**

`app/models/process_baseline.py:10-14` 记了 10 期为什么独立建表：

> 04 的 `baseline_labels.target_type` CHECK 写死两个层级名、
> `baseline_review_items.entity_type` CHECK 写死三个层级名、
> `baseline_revisions` 的唯一键让两套基线**抢同一个版本号**。

这三条**全是「两套不同业务实体之间的结构性冲突」**。
本期是**同一个实体的字段细化**——三层实体各加三个普通可空列，
不碰任何 CHECK、不碰任何唯一键、不影响任何版本号序列。**无冲突。**

**决定性论据四：迁移成本。**

| | 加列 | 扩展表 |
|---|---|---|
| DDL | 12 次 `op.add_column` | `CREATE TABLE` + 3 个索引 + FK |
| 数据迁移 | **零**（列可空、存量行自动 `NULL`） | 视需求而定 |
| downgrade | 12 次 `op.drop_column` | `DROP TABLE`（但**有孤儿行时不能直接删表**——会连带删掉仍在用的数据） |

### 1.3 列定义与命名

```python
# app/models/baseline.py —— 三个模型同款
ui_elements: Mapped[str | None] = mapped_column(
    String(500), nullable=True, comment="界面元素"
)
constraints: Mapped[str | None] = mapped_column(
    String(500), nullable=True, comment="约束条件"
)
expected_results: Mapped[str | None] = mapped_column(
    String(500), nullable=True, comment="预期结果"
)
```

| 命名检查 | 结论 |
|---|---|
| MySQL 保留字 | **已核对**：`sqlalchemy.dialects.mysql.reserved_words.RESERVED_WORDS_MYSQL` 里 `CONSTRAINTS` / `UI_ELEMENTS` / `EXPECTED_RESULTS` **均不在保留字表内**（实测 `False False False`）。`CONSTRAINT`（单数）也不在 |
| SQLAlchemy 关键字冲突 | `constraints` 不是 SQLAlchemy 的保留名（`Base.metadata.constraints` 是另一个概念，但**列名**不冲突） |
| 与既有命名风格一致 | 既有列是 `source_document_id` / `moved_from_module_id` / `source_chapter_title` 的蛇形小写下划线——三列同风格 |
| 与用户 Backlog 措辞一致 | 用户原话是「界面元素 / 约束条件 / 预期结果」，列名直接对应，不引入缩写 |

**为什么统一 500 而不是给 `ui_elements` 开 1000**：
① 与既有 `description` 同宽，**三层三字段完全对称**——
prompt 组装的格式化逻辑只有一套；
② 界面元素确实可能很长（一个复杂表单页能列出十几个控件），
但**超长就写进 `description`**（补充说明），那才是自由文本的归处；
③ 表宽每多一列就是每行多几 KB，三列全开 1000 不划算。

### 1.4 迁移文件（0029）

**迁移头**：`0029`，`down_revision = "0028"`。

**这是本项目最简单的一种迁移**——12 次 `op.add_column`，全部可空、
无 `server_default`、无 CHECK、无 NOT NULL 收紧：

```python
def upgrade() -> None:
    for table in (
        "baseline_modules",
        "baseline_functions",
        "baseline_feature_points",
        "baseline_derive_candidates",
    ):
        op.add_column(table, sa.Column("ui_elements", sa.String(500), nullable=True))
        op.add_column(table, sa.Column("constraints", sa.String(500), nullable=True))
        op.add_column(table, sa.Column("expected_results", sa.String(500), nullable=True))


def downgrade() -> None:
    for table in (
        "baseline_derive_candidates",
        "baseline_feature_points",
        "baseline_functions",
        "baseline_modules",
    ):
        op.drop_column(table, "expected_results")
        op.drop_column(table, "constraints")
        op.drop_column(table, "ui_elements")
```

**为什么这么写能避开 0028 踩过的坑**（`0028` 的 docstring 第 26-46 行）：

| 0028 的坑 | 0029 为什么不受影响 |
|---|---|
| 「先加可空列 + `server_default`」——回填存量行 | 0029 **不需要回填**：新列就是空的，不需要给存量行赋值。`server_default` 只在「必须给存量行一个非 NULL 值」时才需要 |
| 「MySQL 上把列改成 NOT NULL 时，若表里有 NULL 行会直接报错 1138」 | 0029 **没有 NOT NULL 收紧步骤** |
| 「`alter_column` 必须显式给 `existing_type`」 | 0029 **没有 `alter_column`** |
| 「downgrade 要先删残留行再动结构」 | 0029 的残留只是**用户填的三列内容**，不是需要清理的语义行——`drop_column` 会连内容一起删掉 |

**降级顺序：与升级相反**（先删候选表，再删结构表；先删 `expected_results`，再删 `constraints`，再删 `ui_elements`）。
项目惯例（`0028` 的 downgrade）要求**严格反序**——虽然这三列互相独立，
但保持反序能保证任何一步失败时，剩余状态仍然可降级。

**`0029` 与 `0030` 为什么分成两个迁移**：
沿用 `0026` / `0027` 的口径（`0027` 的 docstring 第 39-42 行：「一个迁移只做一件事，
两库往返时哪一步出问题一目了然」）——
`0029` 是**表结构**，`0030` 是**模板正文**（改的是数据不是结构）。

---

## 2. 【用户点名】向后兼容：旧的 `description` 怎么处理

### 2.1 结论：保留、不废弃、降级为「补充说明」

### 2.2 三条兼容承诺

| 承诺 | 具体含义 | 验证方式 |
|---|---|---|
| **C1 存量数据不降级** | 老对象（三字段全 `NULL`）在 05 期 prompt 里的呈现与 12.6 **逐字节相同** | `test_ac_255` 断言逐字节相等 |
| **C2 老接口调用方零改动** | 六个写接口的三字段全部可选，不传 = 不改；三字段全 `NULL` 的对象读出来和以前一样 | `test_ac_249` |
| **C3 老前端页面不崩** | 前端已部署的旧版本读新接口，多出来的三个字段会被**忽略**（TS 类型不强制运行时校验） | 天然成立，无需额外处理 |

### 2.3 `description` 的新语义与各处的回退口径

**新语义**：`description` = 「补充说明」——三字段塞不下的信息
（性能要求、兼容性、错误提示文案、补充的业务背景）。

| 位置 | 有结构化字段 | 只有 `description` | 全空 |
|---|---|---|---|
| **详情面板** | 三行 + 「补充说明」行（`description` 有值才显示） | 只有「补充说明」行 | 全部不显示（空态） |
| **树节点摘要** | 优先用 `description`；为空则用「界面元素 + 约束条件」拼接 | 用 `description` | **不显示摘要**（现状） |
| **05 期第一遍** | `—— 界面元素：…；约束条件：…；预期结果：…` | `—— <description>`（**12.6 原形态**） | `—— 未填写描述`（**12.6 原形态**） |
| **05 期第二遍** | 三行锚点 + `## 目标描述：…`（若 `description` 有值） | 只有 `## 目标描述：…` | 三行都不出现 |

> **为什么详情面板的「补充说明」行在 `description` 为空时不显示，而 12.6 是显示「未填写描述」**：
> 12.6 只有一个字段，空了显示「未填写描述」是为了区分「作者没写」和「系统没取到」。
> 现在有四个字段，如果三个结构化字段都有值、`description` 空着，
> 显示「未填写补充说明」纯属噪音。**「值为空则整行不显示」**是详情面板的既有口径
> （`source_document_id` 查不到就不显示那一行，spec §3.4）。
> 但**树节点摘要**和**prompt** 仍保留「未填写描述」的显式标记——
> 那两处是「让模型/人知道这里本该有信息」。

### 2.4 为什么不做「大模型自动解析旧 description」

**三条论证**：

1. **不可逆的污染风险**：模型拆出来的三字段**看起来像迁移过了**。
   用户看到「界面元素：用户名输入框」会认为系统已经理解了他的描述，
   实际是模型**编的**（"仅支持手机号" 被拆成 "支持手机号" 是典型的语义漂移）。
   **这比不迁移更危险**——不迁移至少是诚实的「还没填」。
2. **工程成本失控**：要新增（a）新的 `task_type` + 模板 + `llm_run_logs` CHECK 扩展
   + 迁移；（b）批量调度接口 + 进度查询 + 幂等 + 审计；
   （c）逐条解析的 prompt 组装 + 置信度 + 「解析结果待确认」的状态机；
   （d）前端「批量解析」入口 + 逐条确认 UI。**≥ 8 个文件，且跨 04/05/06 三层**。
3. **存量数据的规模不划算**：这是内部测试环境，存量对象数量是**几十级别**，
   人工补录 10 分钟的事，不需要一条批量链路。

**替代路径（登记 Backlog）**：编辑弹窗内加一个「从描述生成结构化字段」按钮——
**人工触发、结果可确认、错了能改**。这既有自动化的便利，又没有「静默污染」的风险。

### 2.5 `version_no` 与审计：改三字段算不算「内容变更」

**裁决：算。**

```python
# app/baselines/service.py::update_function
def _apply() -> None:
    nonlocal content_changed
    if name is not None and name != function.name:
        function.name = name
        content_changed = True
    if description is not None and description != function.description:
        function.description = description
        content_changed = True
    # 12.7 期新增：三字段任一变更也算内容变更
    if ui_elements is not None and ui_elements != function.ui_elements:
        function.ui_elements = ui_elements
        content_changed = True
    if constraints is not None and constraints != function.constraints:
        function.constraints = constraints
        content_changed = True
    if expected_results is not None and expected_results != function.expected_results:
        function.expected_results = expected_results
        content_changed = True
    if status is not None and status != function.status:
        function.status = status
        content_changed = True
    if content_changed:
        function.version_no += 1
```

**为什么必须算**：`version_no` 是「这个功能的定义改过几版」。
约束条件从「仅支持手机号」变成「支持手机号与邮箱」——**定义变了**。
版本号是 05 期比对的**证据链**的一部分：不递增，用户明明改过约束，
模型却看到「这功能从没改过」。

**审计同理**：三字段与 `description` 同等待遇——进 `before_data` / `after_data`。
审计的价值就是「改了什么」，漏掉三字段等于审计失真。

> **注意模块与功能点没有 `version_no` 列**（`app/models/baseline.py`：
> 只有 `BaselineFunction` 有 `version_no`）。所以「+1」只对功能生效，
> 模块 / 功能点只进审计。

---

## 3. 后端实现方案

### 3.1 schema（`app/baselines/schemas.py`）

**写模型**：六个各加三个字段。

```python
class ModuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    # 12.7 期新增：三个结构化字段，全部可选
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    sort_order: int = 0
```

| 模型 | 加三个字段 | 备注 |
|---|---|---|
| `ModuleCreate` | ✅ | **注意**：`ModuleCreate` **没有** `extra="allow"`（`schemas.py:59-62`），多出的字段会被 Pydantic **静默忽略**——所以必须**显式声明**，否则前端传了也不生效 |
| `ModuleUpdate` | ✅ | 已有 `extra="allow"` |
| `FunctionCreate` | ✅ | 已有 `extra="allow"` |
| `FunctionUpdate` | ✅ | 已有 `extra="allow"` |
| `FeaturePointCreate` | ✅ | 已有 `extra="allow"` |
| `FeaturePointUpdate` | ✅ | 已有 `extra="allow"` |

**读模型**：`ModuleOut` / `FunctionOut` / `FeaturePointOut` / `ReviewTreeNode` 各加三个字段。

```python
class ModuleOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    # ...
```

> **读模型不加 `max_length`**——读接口不校验入参，加了只是噪音。
> 与既有 `description: str | None = None` 同款。

### 3.2 服务层（`app/baselines/service.py`）

**六个 create/update 各加三个参数**：

```python
def create_module(
    session: Session,
    *,
    project_id: int,
    actor: User,
    name: str,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    sort_order: int = 0,
) -> BaselineModule:
```

**六个写操作的口径完全一致**：

| 场景 | 行为 | 依据 |
|---|---|---|
| **创建** | 直接透传给 ORM 构造 | 与既有 `description` 同款（`create_module:327-333`） |
| **更新时不传** | `if x is not None` 判空 → **不改** | 既有 `update_module:373-381` 的写法 |
| **更新时传空串 `""`** | 写入空串（**不是** `None`） | 与既有 `description` 行为一致（12.6 调研已确认） |
| **不做 strip** | 原样入库 | 与既有 `description` 同款 |
| **零新增错误码** | — | — |

**六个列表接口的 items dict 加三个键**：

```python
# list_modules 的 items dict
{
    "id": module.id,
    "name": module.name,
    "description": module.description,
    "ui_elements": module.ui_elements,
    "constraints": module.constraints,
    "expected_results": module.expected_results,
    # ...
}
```

> **SQL 零改动**——查询是 `select(BaselineModule)` 全实体，三列自动带出。

**快照（`_collect_structure`）三层各加三个键**：

```python
# 模块层
{
    "id": module.id,
    "name": module.name,
    "description": module.description,
    "ui_elements": module.ui_elements,
    "constraints": module.constraints,
    "expected_results": module.expected_results,
    "sort_order": module.sort_order,
    "source_type": module.source_type,
    "functions": module_functions,
}
```

> **为什么必须存**：快照是「审核通过时的完整定义」。
> 不存 = 历史快照永久丢失三字段，用户回看快照时看到的定义不完整。
>
> **既有断言零影响**：`tests/baselines/test_reviews.py:65-68` /
> `test_review_items.py:269-275` 断言的是 `structure[0]["name"]` /
> `["functions"][0]["feature_points"][0]["name"]`——**按键取值，不按键集合**，
> 多加键不破。

### 3.3 路由层（`app/baselines/router.py`）

**六个写接口传参**（每个接口加三行）：

```python
module = service.create_module(
    session,
    project_id=project_id,
    actor=user,
    name=payload.name,
    description=payload.description,
    ui_elements=payload.ui_elements,
    constraints=payload.constraints,
    expected_results=payload.expected_results,
    sort_order=payload.sort_order,
)
```

**读接口回填三字段**（`ModuleOut(**item)` 这种**自动带出**的写法**零改动**；
`FunctionOut(...)` 这种**逐字段构造**的**要加三行**）：

| 位置 | 写法 | 要不要加 |
|---|---|---|
| `list_modules` | `ModuleOut(**item)` | **零改动** |
| `list_functions` | `FunctionOut(**item)` | **零改动** |
| `list_feature_points` | `FeaturePointOut(**item)` | **零改动** |
| `create/update_module` | `ModuleOut(id=..., name=..., ...)` 逐字段 | **加三行** |
| `create/update_function` | 逐字段 | **加三行** |
| `create/update_feature_point` | 逐字段 | **加三行** |
| `migrate_functions` | 逐字段（`FunctionOut`） | **加三行** |
| `list_review_tree` | 走 `service.list_review_tree` 的 dict | **零改动**（服务层已带） |

> **重要**：`list_modules` 的服务层返回的是 **dict**（`service.py:298-308`），
> router 用 `ModuleOut(**item)` 展开——所以**服务层加了键，router 自动就有了**。
> 这是为什么 §3.2 说「items dict 加三个键」就够了。

### 3.4 文档推导（`app/baselines/derive.py` + `app/models/baseline_derive.py` + `app/llm/mock.py`）

#### 3.4.1 候选表加三列

```python
# app/models/baseline_derive.py —— BaselineDeriveCandidate
ui_elements: Mapped[str | None] = mapped_column(String(500), nullable=True)
constraints: Mapped[str | None] = mapped_column(String(500), nullable=True)
expected_results: Mapped[str | None] = mapped_column(String(500), nullable=True)
```

> **为什么候选表也要加**：推导产出的是**草稿**，用户要逐条确认后采纳。
> 三字段若没有暂存位置，就只能塞进 `description`——那就回到了「干瘪纯文本」。

#### 3.4.2 模板正文升级（迁移 0030）

种子模板在 `migrations/versions/0020_baseline_derive.py:38-54`。正文变了 → **`version_no` +1**
（沿用 `0019_first_pass_template_baseline.py` 的口径）。

```python
# migrations/versions/0030_derive_structured_template.py
OLD_SYSTEM_PROMPT = (
    "[DERIVE_SYSTEM] 你是需求文档结构分析助手。\n"
    # ... 原文逐字 ...
)

NEW_SYSTEM_PROMPT = (
    "[DERIVE_SYSTEM] 你是需求文档结构分析助手。\n"
    "从给定的章节正文中抽取「模块 → 功能 → 功能点」三层结构。\n"
    '只输出 JSON：{"modules":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"functions":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"feature_points":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"..."}]}]}]}。\n'
    "规则：\n"
    "1. 只抽正文里明确写到的内容，不要臆造、不要补全常识；\n"
    "2. 章节是背景介绍、没有可抽取的功能时，输出 {\"modules\": []}；\n"
    "3. 名称用文档里的原词，不要改写；\n"
    "4. ui_elements 填界面上的具体控件（输入框、按钮、列表等）；\n"
    "5. constraints 填限制条件（仅支持什么、有哪些限制）；\n"
    "6. expected_results 填操作后的预期结果；\n"
    "7. 某一项在正文里没提到就留空字符串，不要臆造；\n"
    "8. 不要输出 JSON 之外的任何内容。"
)
```

> **「留空字符串」还是「不输出该键」**：用「留空字符串」。
> `_normalize_node` 的 `_clip` 规则是「strip → 空串转 `None` → 截断」，
> 空串会被自动转成 `None`，语义干净。
>
> **必须逐字对齐旧正文**：迁移里用 `WHERE name = :name AND system_prompt = :old`
> 精确匹配（`0019:57-59` 的口径）——旧正文逐字对不上就**静默不更新**。
> 所以 `OLD_SYSTEM_PROMPT` 必须是 `0020` 里那段**一字不差**的复制。

#### 3.4.3 引擎解析（`app/baselines/derive.py`）

```python
def _normalize_node(raw: Any, entity_type: str) -> dict | None:
    """校验单个候选。名字为空 / 超长 → 丢弃该候选，不失败。"""
    if not isinstance(raw, dict):
        return None
    name = raw.get("name")
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or len(name) > MAX_NAME_LEN:
        return None

    description = _clip(raw.get("description"), MAX_DESCRIPTION_LEN)
    rationale = _clip(raw.get("rationale"), MAX_RATIONALE_LEN)
    return {
        "entity_type": entity_type,
        "name": name,
        "description": description,
        "ui_elements": _clip(raw.get("ui_elements"), MAX_DESCRIPTION_LEN),
        "constraints": _clip(raw.get("constraints"), MAX_DESCRIPTION_LEN),
        "expected_results": _clip(raw.get("expected_results"), MAX_DESCRIPTION_LEN),
        "confidence": _to_confidence(raw.get("confidence")),
        "rationale": rationale,
    }
```

> **复用 `_clip`**——它的规则（strip → 空转 `None` → 截断到 limit）
> 与 `description` 完全一致，三字段不需要新的裁剪函数。
>
> **`MAX_DESCRIPTION_LEN = 500`**（`derive.py:35`）——**不改名**，
> 三字段复用它（都是 500 宽）。

**落库**（服务层写候选表的地方）也要带上三字段。

#### 3.4.4 adopt 写入（`app/baselines/service.py`）

三处 adopt 分支：

```python
# service.py:2711（功能）
function = BaselineFunction(
    project_id=derive.project_id,
    module_id=module_id,
    name=function_candidate.name,
    description=function_candidate.description,
    ui_elements=function_candidate.ui_elements,
    constraints=function_candidate.constraints,
    expected_results=function_candidate.expected_results,
    created_by=actor.id,
    **_trace_kwargs(derive, function_candidate),
)
```

| 位置 | 层级 |
|---|---|
| `service.py:2837` | 模块 |
| `service.py:2711` | 功能 |
| `service.py:2745` | 功能点 |

> **`reuse` 分支不写三字段**——复用时用户选的是「已有实体」，
> 不该被候选的三字段覆盖（与既有 `reuse` 不改 `description` 同款）。

#### 3.4.5 Mock（`app/llm/mock.py`）

`[DERIVE_SYSTEM]` 分支的返回体**加**三个字段，既有键**一个不动**：

```python
DERIVE_DEFAULT_RESPONSE = json.dumps(
    {
        "modules": [
            {
                "name": "示例模块",
                "description": "mock 推导出的示例模块",
                "ui_elements": "mock 界面元素",
                "constraints": "mock 约束条件",
                "expected_results": "mock 预期结果",
                "functions": [
                    {
                        "name": "示例功能",
                        "description": "mock 推导出的示例功能",
                        "ui_elements": "mock 界面元素",
                        "constraints": "mock 约束条件",
                        "expected_results": "mock 预期结果",
                        "feature_points": [
                            {
                                "name": "示例功能点",
                                "description": "mock 推导出的示例功能点",
                                "ui_elements": "mock 界面元素",
                                "constraints": "mock 约束条件",
                                "expected_results": "mock 预期结果",
                            }
                        ],
                    }
                ],
            }
        ]
    },
    ensure_ascii=False,
)
```

> **Mock 的既有行为一个字节没变**——只是返回值多了三个键。
> 既有 04 期的 e2e（`_derive_and_adopt`）走的是 Mock，
> 采纳后多出三个字段，**不影响任何既有断言**（既有没有断言 description 的值）。

### 3.5 05 期第一遍（`app/incremental/context.py`）

#### 3.5.1 `BaselineTarget` 加三个字段

```python
@dataclass(frozen=True)
class BaselineTarget:
    """基线目标：名字 + 描述 + 三个结构化字段。

    描述与结构化字段都是**可选上下文**，不是判定的依据——
    AC-79 的越界丢弃只看 key 在不在索引里，与这些字段无关。

    三个新字段**带默认值且放在末尾**：
    `BaselineTarget(name=..., description=...)` 这种既有构造照常可用，
    dataclass 的相等性语义不变（既有断言依赖）。
    """
    name: str
    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
```

#### 3.5.2 索引多取三列

```python
functions = session.execute(
    select(
        BaselineFunction.id,
        BaselineFunction.name,
        BaselineFunction.description,
        BaselineFunction.ui_elements,
        BaselineFunction.constraints,
        BaselineFunction.expected_results,
    ).where(...)
).all()
```

**key 集合完全不变**——AC-79 的 `if key not in index` 语义不变。

#### 3.5.3 分项渲染

```python
# 三个结构化字段的 label（与 spec §3.3.1 的渲染形态一致）
STRUCTURED_LABELS = (
    ("ui_elements", "界面元素"),
    ("constraints", "约束条件"),
    ("expected_results", "预期结果"),
)


def _structured_parts(target: BaselineTarget) -> list[str]:
    """目标的结构化字段 → `["界面元素：xxx", "约束条件：yyy"]`（只含有值的项）。"""
    parts = []
    for attr, label in STRUCTURED_LABELS:
        value = getattr(target, attr)
        if value:
            parts.append(f"{label}：{value}")
    return parts


def _target_line(target_type: str, target_id: int, target: BaselineTarget) -> str:
    """一行基线目标。

    12.6 形态：`- 功能#10096 名字 —— 描述`
    12.7 形态：`- 功能#10096 名字 —— 界面元素：xxx；约束条件：yyy`
    """
    label = "功能" if target_type == "function" else "功能点"
    head = f"- {label}#{target_id} {target.name}"
    parts = _structured_parts(target)
    if parts:
        text = "；".join(parts)
        if target.description:
            text += f"；补充：{target.description}"
        return f"{head} —— {text}"
    if not target.description:
        return f"{head} —— 未填写描述"
    return f"{head} —— {target.description}"
```

**关键：三个分支的输出形态，逐字节对齐 12.6**：

| 12.6 期的分支 | 12.7 期的对应分支 | 是否逐字节相同 |
|---|---|---|
| `—— 未填写描述` | 三字段全空 + `description` 空 | ✅ 相同 |
| `—— {description}` | 三字段全空 + `description` 有值 | ✅ 相同 |
| （无此分支） | 三字段有值 | 新增分支 |

> **既有断言 `test_ac_245_brief_renders_description` 断言逐字节相等**：
> 该用例的 `BaselineTarget` 只传 `name` + `description` → 走第二个分支 → **逐字节相同** → 不破。

#### 3.5.4 预算加第三档

```python
# 基线清单最多占输入预算的比例。剩下的留给章节正文——
# 清单太长会把正文挤没，模型拿不到内容就无从判断。
BASELINE_BRIEF_MAX_RATIO = 0.4

# 清单里**有描述**时的比例上限
BASELINE_BRIEF_MAX_RATIO_WITH_DESC = 0.25

# 清单里**有结构化字段**时的比例上限：结构化字段让每行长度翻数倍，
# 必须再降一档，否则章节正文（模型判断的依据）会被挤没。
BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED = 0.2
```

```python
def _brief_ratio(targets: Mapping[tuple[str, int], BaselineTarget]) -> float:
    """清单的预算比例：结构化字段 > 描述 > 什么都没有。"""
    if any(_structured_parts(target) for target in targets.values()):
        return BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED
    if any(target.description for target in targets.values()):
        return BASELINE_BRIEF_MAX_RATIO_WITH_DESC
    return BASELINE_BRIEF_MAX_RATIO
```

> **既有断言 `test_ac_245_brief_budget_drops_when_description_present`**：
> 它的 `BaselineTarget` 只有 `description`、**无结构化字段** → 走 0.25 档 → **不破**。

#### 3.5.5 兜底截断

12.6 的兜底（`context.py:152-155`）：

```python
if not kept and lines:
    head = lines[0].split(" —— ")[0]
    keep_chars = min(len(head), max_chars)
    kept.append(head[:keep_chars] if keep_chars > 0 else head)
```

**这段逻辑零改动就能用**——`split(" —— ")[0]` 依然取到「类型#id 名字」，
因为结构化字段也是用 ` —— ` 分隔的。

### 3.6 05 期第二遍（`app/incremental/context2b.py` + `app/incremental/second_pass.py`）

#### 3.6.1 三行锚点

```python
# 描述与三个结构化字段进 prompt 的长度上限
MAX_DESCRIPTION_IN_PROMPT = 200


def _description_lines(
    description: str | None,
    parent_context: Iterable[ParentContext],
    structured: Iterable[tuple[str, str]] = (),
) -> str:
    """目标自身描述 + 三个结构化字段 + 所属功能 / 模块上下文的锚点行。"""
    lines = ""
    own = _clip_description(description)
    if own:
        lines += f"## 目标描述：{own}\n"
    for label, value in structured:
        clipped = _clip_description(value)
        if clipped:
            lines += f"## 目标{label}：{clipped}\n"
    for parent in parent_context:
        line = f"## {parent.label}：{parent.name}"
        parent_description = _clip_description(parent.description)
        if parent_description:
            line += f" —— {parent_description}"
        lines += f"{line}\n"
    return lines
```

`build_user_prompt` 加一个参数：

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
    parent_context: Iterable[ParentContext] = (),
    structured: Iterable[tuple[str, str]] = (),
) -> str:
```

**锚点行 `## {target_label}：{name}` 一字不改**——既有断言
`assert "## 功能点：提交订单" in call.user` 不破。

#### 3.6.2 传参（`second_pass.py`）

```python
user = build_user_prompt(
    template,
    target_label=...,
    name=name,
    scope=[...],
    chapters=_chapter_pairs(index, items),
    max_chars=limit,
    description=(
        index.targets[(target_type, target_id)].description
        if (target_type, target_id) in index.targets
        else None
    ),
    parent_context=index.parents.get((target_type, target_id), ()),
    structured=_structured_pairs(index, (target_type, target_id)),
)
```

```python
def _structured_pairs(
    index: PointIndex, key: tuple[str, int]
) -> list[tuple[str, str]]:
    """目标的结构化字段 → `[("界面元素", "xxx"), ("约束条件", "yyy")]`。"""
    target = index.targets.get(key)
    if target is None:
        return []
    pairs = []
    for attr, label in STRUCTURED_LABELS:
        value = getattr(target, attr)
        if value:
            pairs.append((label, value))
    return pairs
```

> **`PointIndex.names` 类型不变**——12.6 已用并行字段 `targets` 承载扩展信息，
> 本期只是 `BaselineTarget` 这个类型变宽了，`names` 仍是 `dict[key, str]`。
> 既有断言 `test_second_pass_index.py:86` 的 `index.names[...] == "提交订单"` 不破。

---

## 4. 【用户点名】前端表单怎么改

### 4.1 三个弹窗各加三个输入框

**现状**：`ProjectBaselineTreeDialogs.tsx`（672 行）里三个弹窗
（`ModuleFormModal` / `FunctionFormModal` / `FeaturePointFormModal`）
**各写一份**，代码几乎逐字复制。本期**不重构**（重构 = 拆公共组件 = 扩大回归面），
只做加法。

**共用部分只有表单值类型**（`ProjectBaselineTreeDialogs.tsx:22-25`）：

```tsx
export interface NameDescFormValues {
  name: string
  description?: string | null
}
```

**改为**：

```tsx
export interface NameDescFormValues {
  name: string
  description?: string | null
  /** 界面元素：如「用户名输入框、密码输入框、登录按钮」 */
  ui_elements?: string | null
  /** 约束条件：如「仅支持手机号」 */
  constraints?: string | null
  /** 预期结果：如「点击登录能成功」 */
  expected_results?: string | null
}
```

**每个弹窗的表单**（以功能为例）：

```tsx
<Form form={form} layout="vertical">
  <Form.Item name="name" label="功能名" rules={[{ required: true, message: '请输入功能名' }]}>
    <Input placeholder="如：提交订单" />
  </Form.Item>
  <Form.Item name="ui_elements" label="界面元素">
    <Input.TextArea
      rows={2}
      maxLength={500}
      data-testid="baseline-form-ui-elements"
      placeholder="如：用户名输入框、密码输入框、登录按钮"
    />
  </Form.Item>
  <Form.Item name="constraints" label="约束条件">
    <Input.TextArea
      rows={2}
      maxLength={500}
      data-testid="baseline-form-constraints"
      placeholder="如：仅支持手机号"
    />
  </Form.Item>
  <Form.Item name="expected_results" label="预期结果">
    <Input.TextArea
      rows={2}
      maxLength={500}
      data-testid="baseline-form-expected-results"
      placeholder="如：点击登录能成功"
    />
  </Form.Item>
  <Form.Item name="description" label="补充说明">
    <Input.TextArea rows={2} placeholder="其他无法归入以上三项的信息（选填）" />
  </Form.Item>
</Form>
```

**回填**（三个弹窗的 `useEffect` 都要加三行）：

```tsx
useEffect(() => {
  if (!open) return
  if (editing) {
    form.setFieldsValue({
      name: editing.name,
      description: editing.description,
      ui_elements: editing.ui_elements,
      constraints: editing.constraints,
      expected_results: editing.expected_results,
    })
  } else {
    form.resetFields()
  }
}, [open, editing, form])
```

> **功能点弹窗没有 `editing` 参数**（现状：只有「新增功能点」，没有「重命名功能点」入口）——
> 它的 `useEffect` 只 `form.resetFields()`，**不用改**。
> 但它的表单项要加三个（`FeaturePoint` 类型上也有这三个字段）。

### 4.2 为什么三个新框用 `Input.TextArea` 而不是 `Input`

| 控件 | 理由 |
|---|---|
| **`Input.TextArea rows={2}`** | ① 与既有 `description` 控件一致——同一个表单里混用 `Input` 和 `TextArea` 视觉不齐；② 「界面元素」经常是顿号串起来的一长串（「用户名输入框、密码输入框、登录按钮」），单行 `Input` 放不下；③ 「预期结果」是一整句话 |

### 4.3 为什么加 `maxLength={500}` 而既有 `description` 没有

| 论点 | 说明 |
|---|---|
| **既有 `description` 没有 `maxLength` 是个疏漏** | 后端 Pydantic 限 500，超了直接 422。用户填 501 字 → 提交失败但**前端毫无提示**。项目里有先例：`ProjectListPage.tsx:228` 的 `<Input.TextArea rows={3} maxLength={500} .../>` |
| **新框从第一天起就有** | 不重复既有疏漏。三个新框**不要求与 `description` 保持一致**——`description` 是历史遗留，新字段是重新设计 |
| **不改 `description` 的 `maxLength`** | 加了会改变既有行为（超长时前端不再提交而是提示）——虽然 e2e 没测这个，但属于「不必要的行为变更」，本期不做 |

### 4.4 前端 API 层（`web/src/api/index.ts`）

**三个 interface 加三字段**：

```ts
export interface BaselineModule {
  id: number
  name: string
  description: string | null
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
  sort_order: number
  // ...
}
```

**六个 body 类型加三字段**（body 是内联匿名对象）：

```ts
export async function createBaselineModule(
  projectId: number,
  body: {
    name: string
    description?: string | null
    ui_elements?: string | null
    constraints?: string | null
    expected_results?: string | null
    sort_order?: number
  },
): Promise<BaselineModule> {
```

> **body 原样透传，无字段映射/白名单**——所以前端只要把字段名对上就自动生效。

### 4.5 容器侧提交（`web/src/pages/ProjectBaselineTree.tsx`）

三个 submit 函数各加三字段：

```tsx
const submitModule = async (values: NameDescFormValues) => {
  // ...
  await updateBaselineModule(projectId, moduleModal.editing.id, {
    name: values.name,
    description: values.description ?? null,
    ui_elements: values.ui_elements ?? null,
    constraints: values.constraints ?? null,
    expected_results: values.expected_results ?? null,
  })
}
```

> **`?? null` 而不是 `|| null`**——与既有 `description: values.description ?? null` 一致。
> 空串 `""` 会原样提交（后端写入空串），与 `description` 的既有行为一致。

### 4.6 详情面板（`web/src/pages/BaselineDetailPanel.tsx`）

**三层各加三行**。以功能为例：

```tsx
function functionItems(
  fn: BaselineFunction,
  documentNames: Record<number, string>,
  movedFromName?: string,
): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = [
    { key: 'module', label: '所属模块', children: fn.module_name },
  ]
  // 12.7 期新增：三个结构化字段（值为空则整行不显示）
  if (fn.ui_elements) {
    items.push({ key: 'ui_elements', label: '界面元素', children: <StructuredText value={fn.ui_elements} /> })
  }
  if (fn.constraints) {
    items.push({ key: 'constraints', label: '约束条件', children: <StructuredText value={fn.constraints} /> })
  }
  if (fn.expected_results) {
    items.push({ key: 'expected-results', label: '预期结果', children: <StructuredText value={fn.expected_results} /> })
  }
  if (fn.description) {
    items.push({ key: 'description', label: '补充说明', children: <DescriptionText description={fn.description} /> })
  }
  // ...
}
```

**值用 `Typography.Text` + `whiteSpace: pre-wrap`，不截断**——与 12.6 的 `DescriptionText` 同款：

```tsx
/**
 * 结构化字段的值：**完整展示，不截断**。
 *
 * 与 `DescriptionText` 同款——「界面元素」可能是一长串控件名，
 * 截断等于没解决。
 */
function StructuredText({ value }: { value: string }) {
  return (
    <Typography.Text style={{ whiteSpace: 'pre-wrap' }}>
      {value}
    </Typography.Text>
  )
}
```

> **为什么值不用 `Tag`**：Tag 适合短标签（类型、状态），
> 三字段的值可能是一整句（「点击登录能成功」），Tag 会挤成一行省略。
> label 用 `Descriptions` 自带的样式即可。
>
> **为什么不用 `DescriptionText`**：`DescriptionText` 的空值分支显示「未填写描述」，
> 而三字段的空值分支是「整行不显示」——语义不同，得单独一个组件。
> 但两者可以共用「`whiteSpace: pre-wrap` 不截断」这个做法。

**testid**：`baseline-detail-ui-elements` / `baseline-detail-constraints` /
`baseline-detail-expected-results`（加在值的容器上）。

### 4.7 树节点摘要回退（`web/src/pages/baselineTreeNodes.tsx`）

**现状**：`DescriptionBrief` 的 `description` 为空时 `return null`——节点上不显示摘要。

**本期改为**：优先用 `description`；为空则用「界面元素 + 约束条件」拼接。

```tsx
/**
 * 树节点上的描述摘要：**单行截断**，Tooltip 看全文。
 *
 * **取值优先级**：`description` > （界面元素 + 约束条件）。
 * 用户填了新字段但没填 `description` 时，树上仍要能看出
 * 「这个节点有结构化描述」。
 */
export function DescriptionBrief({
  description,
  type,
  id,
  structured,
}: {
  description: string | null
  type: string
  id: number
  structured?: string | null
}) {
  const text = description || structured
  if (!text) return null
  return (
    <Tooltip title={text}>
      <Typography.Text
        type="secondary"
        ellipsis
        style={{ maxWidth: 240 }}
        data-testid={`baseline-node-desc-${type}-${id}`}
      >
        {text}
      </Typography.Text>
    </Tooltip>
  )
}
```

**调用方拼 `structured`**：

```tsx
structured={[fn.ui_elements, fn.constraints].filter(Boolean).join('；')}
```

> **既有 e2e 安全**：`test_baseline_detail_ui.py:87 / 102 / 110` 点击
> `baseline-node-desc-*` —— **只点击，不断言文本**。摘要内容变了不影响。
>
> **既有 testid 不变**：`baseline-node-desc-{type}-{id}` 保持原样。

---

## 5. 【用户点名】05 期 prompt 怎么组装三个新字段

### 5.1 第一遍（章节 → 结论）

**清单形态**（一行内分项）：

```
## 可对照的基线目标
- 功能#10096 用户扫码登录 —— 界面元素：用户名输入框、密码输入框、登录按钮；约束条件：仅支持手机号；预期结果：点击登录能成功
- 功能#10097 账号密码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
- 功能点#5630 扫码入口 —— 未填写描述
```

**三种形态的渲染函数**见 §3.5.3。

**为什么坚持「一行」**（12.6 期的同一个理由）：

| 方案 | 既有断言 `"功能#10096 用户扫码登录" in brief` | 截断逻辑 | 渲染 |
|---|---|---|---|
| **一行追加**（采纳） | ✅ 子串仍在 | 按行累计，**逻辑不变** | 好 |
| 每字段另起一行 | ✅ 名字行仍在 | 按行累计，但**明细行会被单独截掉**，出现「有名字没明细」的半截状态 | 半截态更危险 |

**回退口径**（保证 12.6 的输出逐字节不变）：

| 目标的状态 | 渲染结果 |
|---|---|
| 有结构化字段 | `—— 界面元素：…；约束条件：…；预期结果：…`（只渲染有值的项） |
| 无结构化字段、有 `description` | `—— <description>`（**12.6 原形态**） |
| 无结构化字段、无 `description` | `—— 未填写描述`（**12.6 原形态**） |
| 有结构化字段、也有 `description` | `—— <三字段>；补充：<description>`（**信息不丢**） |

**预算第三档**：有结构化字段时用 `BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED = 0.2`
（§3.5.4）。

### 5.2 第二遍（2b-2 按点分治）

```
## 功能点：提交订单
## 目标描述：首页右上角扫一扫图标
## 目标界面元素：用户名输入框、密码输入框、登录按钮
## 目标约束条件：仅支持手机号
## 目标预期结果：点击登录能成功
## 所属功能：账号密码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
## 所属模块：账号模块 —— 包含登录、注册、找回密码
## 局部结论
[changed] 1.2 登录流程：新增邮箱登录方式
## 关联章节
- 1.2 登录流程：……
```

| 规则 | 说明 |
|---|---|
| **锚点行一字不改** | `## 功能点：提交订单` 仍是那一行 |
| **三字段为空则不出现该行** | 与 12.6 的「无描述则不出现 `## 目标描述：` 行」同构 |
| **父级不带结构化字段** | 父级的作用是**定位上下文**，不是**判断依据**。三层都带四段会让 prompt 长度翻三倍，`max_chars` 一超就截掉关联章节摘要——**那才是判断证据** |
| **截断复用 `MAX_DESCRIPTION_IN_PROMPT = 200`** | **不改名**（既有测试 `from app.incremental.context2b import MAX_DESCRIPTION_IN_PROMPT` 依赖这个名字）。它现在同时管三字段的截断长度，注释里说明 |

### 5.3 为什么 prompt 里「只渲染有值的项」

模型看到 `约束条件：未填写` 会**误判**「这个功能没有约束」——
与「未填写描述」一样是噪音。空 = 不渲染，模型就知道「这条没填」。

> **但 12.6 的「未填写描述」要保留**——那是「整个描述都没有」的显式标记，
> 让模型知道「这里本该有信息」。两者语义不同：
> 「未填写描述」= 这个目标**完全没有**上下文；
> 「不渲染约束条件」= 这个目标**有**上下文，只是**这一项**没填。

---

## 6. 接口一览

**新增接口：0 个。修改接口：6 写 + 4 读。新增错误码：0 个。审计变更：3 字段进 before/after。**

| 方法 | 路径 | 变化 |
|---|---|---|
| POST | `/api/projects/{pid}/baselines/modules` | 入参 +3 字段 |
| PATCH | `/api/projects/{pid}/baselines/modules/{mid}` | 入参 +3 字段 |
| POST | `/api/projects/{pid}/baselines/functions` | 入参 +3 字段 |
| PATCH | `/api/projects/{pid}/baselines/functions/{fid}` | 入参 +3 字段 |
| POST | `/api/projects/{pid}/baselines/functions/{fid}/feature-points` | 入参 +3 字段 |
| PATCH | `/api/projects/{pid}/baselines/feature-points/{pid}` | 入参 +3 字段 |
| GET | `/api/projects/{pid}/baselines/modules` | 响应 +3 字段 |
| GET | `/api/projects/{pid}/baselines/functions` | 响应 +3 字段 |
| GET | `/api/projects/{pid}/baselines/functions/{fid}/feature-points` | 响应 +3 字段 |
| GET | `/api/projects/{pid}/baselines/reviews/{rid}/tree` | 响应 +3 字段 |

---

## 7. 目录与文件

```
specs/12.7-structured-description/
├── spec.md          ← 本期规格（AC-248 ~ AC-257）
├── plan.md           ← 本文
├── tasks.md          ← 任务清单（T151 ~ T158）
└── 收官总结.md        ← 收尾时补

【T151 · 表结构 + 模板（5 个文件）】
migrations/versions/0029_structured_description.py    (新建) 四张表各加三列
migrations/versions/0030_derive_structured_template.py (新建) 推导模板升级
app/models/baseline.py                                  (改)   三个模型各加三列
app/models/baseline_derive.py                           (改)   候选模型加三列
tests/baselines/test_structured_description_migration.py (新建) 迁移断言

【T152 · 写接口 + 读接口（3 个文件）】
app/baselines/schemas.py                                (改)   六个写 + 四个读模型
app/baselines/service.py                                (改)   六个 create/update + 列表 + 快照
app/baselines/router.py                                 (改)   六个写接口传参 + 逐字段构造处补三行
tests/baselines/test_structured_description.py          (新建) 写读接口 / version_no / 审计 / 快照

【T153 · 文档推导（4 个文件）】
app/baselines/derive.py                                 (改)   _normalize_node 解析三字段
app/llm/mock.py                                         (改)   [DERIVE_SYSTEM] 分支返回体加三字段
app/baselines/service.py                                 (改)   三处 adopt 写入 + 候选落库
app/models/baseline_derive.py                           (改)   —— 与 T151 同文件，T151 一次做完
tests/baselines/test_derive_structured.py               (新建) 推导三字段

【T154 · 05 期第一遍（2 个文件）】
app/incremental/context.py                              (改)   BaselineTarget + 索引 + 渲染 + 预算
tests/incremental/test_structured_prompt.py             (新建) 第一遍断言（与 T155 同文件，T155 一次做完）

【T155 · 05 期第二遍（3 个文件）】
app/incremental/context2b.py                            (改)   三行锚点
app/incremental/second_pass.py                          (改)   传参
tests/incremental/test_structured_prompt.py             (新建) 第二遍断言（与 T154 同文件）

【T156 · 前端表单（4 个文件）】
web/src/api/index.ts                                    (改)   三个 interface + 六个 body
web/src/pages/ProjectBaselineTreeDialogs.tsx            (改)   三个弹窗各加三个输入框
web/src/pages/ProjectBaselineTree.tsx                   (改)   三个 submit 传三字段
tests/e2e/test_baseline_structured_ui.py                (新建) 表单录入 e2e

【T157 · 前端展示（2 个文件）】
web/src/pages/BaselineDetailPanel.tsx                   (改)   三层各加三行
web/src/pages/baselineTreeNodes.tsx                     (改)   摘要回退
tests/e2e/test_baseline_structured_ui.py                (新建) 详情展示 e2e（与 T156 同文件）

【T158 · 收尾（0 代码）】
docs 回填：PROGRESS.md / specs/验证约定.md / README.md / 收官总结.md
```

> **文件数红线**：每个任务的**代码文件** ≤ 5。
> T151 是 4 个代码文件 + 1 个测试文件；T152 是 3 + 1；T153 是 3 + 1；
> T154/T155 是 2 + 1；T156 是 3 + 1；T157 是 2 + 1。**全部满足。**

---

## 8. 测试计划

### 8.1 新增后端用例的断言清单

| 文件 | 用例 | 断言 |
|---|---|---|
| `tests/baselines/test_structured_description_migration.py` | 四张表各有三列 | `information_schema.columns` 里 `ui_elements` / `constraints` / `expected_results` 各存在且 `IS_NULLABLE='YES'` |
| | 存量行三列为 NULL | 迁移前建的数据，迁移后三列全 `NULL` |
| | 迁移 head | `alembic_version` == `"0030"` |
| `tests/baselines/test_structured_description.py` | 写接口写三字段 | 读回来逐字一致 |
| | 局部更新 | 只传 `constraints` → 其余两字段不变 |
| | 不传 = 不改 | 三字段全不传 → 对象不变、`version_no` 不变 |
| | **version_no 递增** | 改 `constraints` → `version_no` +1 |
| | **审计** | `before_data` 有旧 `constraints`、`after_data` 有新的 |
| | 快照 | `structure_json` 里三层都有三个键 |
| | 审核树 | `GET .../reviews/{rid}/tree` 的节点带三字段 |
| `tests/baselines/test_derive_structured.py` | 推导产出三字段 | 候选带三字段 |
| | 采纳写入 | 结构表实体三字段逐字一致 |
| | Mock 分支 | Mock 返回体含三字段 |
| `tests/incremental/test_structured_prompt.py` | 第一遍分项渲染 | `f"功能#{id} 下单 —— 界面元素：xxx；约束条件：yyy" in brief` |
| | **回退逐字节相同** | 无结构化字段时 `brief == "- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号"` |
| | 预算第三档 | `len(brief) <= int(max_chars * 0.2) + 40` |
| | 第二遍三行 | `"## 目标界面元素：xxx" in call.user` 等三行 |
| | **锚点不变** | `"## 功能点：提交订单" in call.user` |
| | 无三字段时三行不出现 | `"## 目标界面元素：" not in call.user` |
| | **越界丢弃不变** | 仍在 `discarded`，`code == "INCREMENTAL_TARGET_OUT_OF_BASELINE"` |

### 8.2 新增 e2e 用例的断言清单

| 用例 | 断言 |
|---|---|
| 表单录入 | 填三个框 → 保存 → 重开编辑弹窗**三个值回填** |
| 存量对象 | 三字段全空的对象打开编辑弹窗 → **三个框都空**，保存后原值不变 |
| 详情展示 | 详情面板出现「界面元素」「约束条件」「预期结果」三行，**各自逐字** |
| 空值整行不显示 | 只填了一个字段 → 另两行**不出现** |
| 补充说明并存 | `description` 有值 → 「补充说明」行显示它 |
| 既有按钮 | 10 个操作按钮的 testid **逐个** `get_by_test_id` 可见 |

---

## 9. 验证命令

```powershell
# 开跑前自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 定向
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
.\.venv\Scripts\python.exe -m pytest tests\incremental -q

# 全量（只增不减）
.\.venv\Scripts\python.exe -m pytest -m "not e2e"

# e2e
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline

# 迁移往返（两库）
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade 0028
.\.venv\Scripts\python.exe -m alembic upgrade head

# 前端
cd web; npm run build; npm run lint
```

---

## 10. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| **`ModuleCreate` 没有 `extra="allow"`** | 前端传了三字段但**后端静默忽略**，接口返回 201 却没存 | `ModuleCreate` **必须显式声明**三个字段（§3.1） |
| **`list_modules` 的返回是 dict，`ModuleOut(**item)` 展开** | 服务层加了键就自动有，但**逐字段构造的接口要手加** | 逐个接口核对：`create/update_module` / `create/update_function` / `create/update_feature_point` / `migrate_functions` 要手加三行 |
| **`migrate_functions` 也返回 `FunctionOut`** | 漏了这一处 → 迁移后三字段丢失 | 迁移后**必然是原实体**（只是换模块），三字段不该丢——`migrate_functions` 里改的是 `module_id`，三字段跟着实体走 |
| **0028 的迁移坑重演** | `alter_column` 报「必须显式给 existing_type」 | 0029 **没有 `alter_column`**——只做 `add_column` / `drop_column`（§1.4） |
| **迁移 head 断言破** | 3 处 `assert row[0] == "0028"` | spec §7.1 明确这 3 处**允许改**（与 12.5 期先例一致） |
| **`0020` 的旧模板正文逐字对不上** | `WHERE system_prompt = :old` 匹配不到 → **静默不更新** | `OLD_SYSTEM_PROMPT` 必须从 `0020:38-54` **一字不差**复制；迁移后**断言 `version_no` 变成了 2** |
| **既有 e2e 的 `.ant-tag` 计数破** | 树节点内 Tag 数量变了 | 详情面板三字段用 `Descriptions` 的 label，**不是 `Tag`**；且详情面板不在树节点内 |
| **既有 e2e 的 `assert "#" not in panel_text` 破** | 详情面板出现了 `#` | 三字段的 label 与渲染代码里**不含 `#`** |
| **`BaselineTarget` 相等性破** | `index[...] == BaselineTarget(name=..., description=...)` 失败 | 新字段**带默认值且放末尾**（§3.5.1） |
| **prompt 变长挤掉章节正文** | 模型拿不到判断依据 | 预算第三档 `0.2`；`test_ac_255` 断言「章节正文仍有空间」 |
| **第二遍 prompt 超 `max_chars`** | 关联章节摘要被截掉 | 三字段截断到 200 字；**父级不带三字段** |
| **`PointIndex.names` 类型被动过** | 既有断言破 | `names` 仍是 `dict[key, str]`；扩展信息走 `targets` |
| **三个弹窗漏改一处** | 某个弹窗没有新字段 | T156 验收清单**逐个弹窗**核对三个 testid |
| **摘要回退改变了 e2e 的点击目标** | 点 `baseline-node-desc-*` 点不到 | testid 不变；**只点击、不断言文本**——已核对 12.6 的 e2e |
