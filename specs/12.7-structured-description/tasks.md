# 12.7 · 功能基线描述结构化 · 任务清单

> 配套 [spec.md](./spec.md)（AC-248 ~ AC-257）与 [plan.md](./plan.md)。
> 执行口径一律以 [specs/验证约定.md](../验证约定.md) 为准，本文件不重复展开。
> 每个任务 = 一个提交，提交信息写清「做了什么 / 为什么」。
> **未明确要求不推送、不打 tag。**
> **细颗粒度交付红线**：每个任务改动文件数 **≤ 5**；
> 纯后端接口 / 纯前端组件 / 表结构不混在一个 Task。

## 0. 前置条件与基线（2026-11-30 核实）

| 项 | 基线 |
|---|---|
| 12.6 收官 | T145 ~ T150 完成，两库 head `0028`；8 个提交已推到 `origin/main` |
| 后端全量 | **1586 passed**（串行，e2e 默认 `-m "not e2e"`） |
| e2e 全量 | **79 passed**（`scripts\run_e2e.py`） |
| 前端 | `npm run build` 通过；lint 0 errors（36 warnings 为既有）；项目详情 **8 个 Tab** |
| 迁移 head | 两库均 `0028` |
| 用户拍板 | ① 描述拆成三个结构化字段 ② 严格按 Specs 模式，先出方案再写代码 |
| AC 编号 | **AC-248 ~ AC-257**（12.6 期最后一号是 AC-247，必须连续） |
| 任务号 | **T151 ~ T158**（12.6 期收尾是 T150） |
| 迁移号 | **0029**（表结构）+ **0030**（推导模板升级）→ head `0030` |

### 关键前置结论（动手前务必确认）

| 问题 | 结论 |
|---|---|
| **表结构：加列还是建扩展表？** | **直接在三张表各加三列**（`ui_elements` / `constraints` / `expected_results`），**不建扩展表**。全项目取这三张表的地方**全是 `select(全实体)`**，三列自动带出；扩展表要改 9 处查询点，且 04 期删功能是**物理删除** → 扩展表必然留孤儿行（详见 plan.md §1.2） |
| **旧的 `description` 怎么处理？** | **保留、不废弃**，语义降级为「补充说明」。prompt 侧「三字段有值就用三字段，没有就退回 `description`」——**存量数据零降级**，无三字段时的输出与 12.6 **逐字节相同** |
| **要不要大模型自动解析旧 description？** | **不做**。模型编造的三字段「看起来像迁移过了」，比不迁移更危险；工程成本 ≥ 8 文件且跨三层。替代路径（弹窗内「从描述生成结构化字段」按钮）登记 Backlog |
| **文档推导要不要产出三字段？** | **要**——这是「大幅提升比对准确率」的真正来源（多数基线是推导出来的，不是手敲的） |
| **审核快照存不存三字段？** | **存**（`_collect_structure` 三层各加三键），但**审核树 UI 本期不展示**（登记 Backlog） |
| **后端接口要改吗** | **要改**：六个写接口接受三字段、三个读接口返回三字段（`ReviewTreeNode` 顺带）。**零新增接口、零新增错误码** |
| **`ModuleCreate` 有 `extra="allow"` 吗？** | **没有**（`schemas.py:59-62`）——多出的字段会被 Pydantic **静默忽略**。所以它**必须显式声明**三字段，否则前端传了也不生效 |
| **既有测试会被打破吗？** | 只有 **3 处**迁移 head 断言（`assert row[0] == "0028"`）必须改——与 12.5 期先例一致。其余**一条不动**（详见 spec.md §7.2 逐条核对） |

### 文件数预算（用户红线：单次改动 ≤ 5）

| 任务 | 代码文件数 | 文件清单 |
|---|---|---|
| **T151** | 4 | `0029_structured_description.py`（新）、`0030_derive_structured_template.py`（新）、`app/models/baseline.py`（改）、`app/models/baseline_derive.py`（改） |
| **T152** | 3 | `app/baselines/schemas.py`（改）、`app/baselines/service.py`（改）、`app/baselines/router.py`（改） |
| **T153** | 3 | `app/baselines/derive.py`（改）、`app/llm/mock.py`（改）、`app/baselines/service.py`（改） |
| **T154** | 1 | `app/incremental/context.py`（改） |
| **T155** | 2 | `app/incremental/context2b.py`（改）、`app/incremental/second_pass.py`（改） |
| **T156** | 3 | `web/src/api/index.ts`（改）、`web/src/pages/ProjectBaselineTreeDialogs.tsx`（改）、`web/src/pages/ProjectBaselineTree.tsx`（改） |
| **T157** | 2 | `web/src/pages/BaselineDetailPanel.tsx`（改）、`web/src/pages/baselineTreeNodes.tsx`（改） |
| **T158** | 0 | 新建 e2e + 后端用例 + 文档回填 |

> **测试文件不计入「代码文件」红线**（12.6 期起本项目一直这样计）。
> T153 与 T152 都改 `app/baselines/service.py`——**按 hunk 精确拆分**，
> 保证单个提交可独立运行（T152 不落库推导链路的改动，T153 一次做完）。

---

## 1. 执行约定

1. **开跑前自检**：`.\.venv\Scripts\python.exe scripts\dev_check.py`，任一 `[FAIL]` 先修环境。
2. **定向 → 全量 → e2e → 构建**：
   - 定向：`.\.venv\Scripts\python.exe -m pytest tests\baselines -q`
   - 全量：`.\.venv\Scripts\python.exe -m pytest -m "not e2e"`（**不能用 `-o addopts=`**）
   - e2e：`.\.venv\Scripts\python.exe scripts\run_e2e.py`
   - 构建：`cd web; npm run build; npm run lint`
3. **用例命名**：后端 `test_ac_<AC号>_<场景>`，e2e `test_ac_<AC号>_<场景>_ui`。
4. **零真实 socket**：测试不得出现 `requests` / `urlopen` / `socket.socket`。
5. **既有测试零改动**（除 spec §7.1 的 3 处迁移 head 断言）：
   既有 1586 条 pytest + 79 条 e2e **一条不删、不改断言**。
   > 若实现过程中发现某条既有断言真的破了，**先停下来向用户说明**，
   > 确认是"契约真的变了"还是"实现写错了"，**严禁静默改断言**。
6. **后端红线**：`app/baselines/service.py` 的**既有判定逻辑与错误码**不动；
   `app/incremental/engine.py` **零改动**；`app/llm/mock.py` **只改 `[DERIVE_SYSTEM]` 分支**。
7. **05 期判定逻辑不动**：字段校验、标签分类、越界丢弃（AC-79）、错误码全部原样。
   本期只改「喂给模型什么」。
8. **前端依赖不新增**：`web/package.json` 不动。
9. **前台必须真点**：前端任务结束在浏览器走一遍，截图落 `.screenshots/<任务号>/`，文件名含 AC 编号。
10. **强制节点汇报**：每个任务做完**停下汇报**，等用户确认再继续下一个——
    **严禁一次性把所有任务做完**。

---

## 2. 任务拆分

### T151 表结构：四张表各加三列 + 推导模板升级

**前置**：`dev_check.py` 全 `[ OK ]`。

**产出**（4 个代码文件）

- `migrations/versions/0029_structured_description.py`（新建）：
  - `revision = "0029"` / `down_revision = "0028"`
  - 四张表各加三列（`ui_elements` / `constraints` / `expected_results`，
    全部 `String(500)` 可空、**无 `server_default`**）
  - 表：`baseline_modules` / `baseline_functions` / `baseline_feature_points` /
    `baseline_derive_candidates`
  - downgrade **严格反序**（先候选表，列按 `expected_results` → `constraints` → `ui_elements`）
  - docstring 要写清「为什么加列不建扩展表」与「为什么不需要 `server_default` 回填」
- `migrations/versions/0030_derive_structured_template.py`（新建）：
  - `revision = "0030"` / `down_revision = "0029"`
  - 把 `document_parse` 模板的 `system_prompt` 升级为带三字段的输出契约，
    **`version_no` +1**
  - **`OLD_SYSTEM_PROMPT` 必须从 `0020_baseline_derive.py:38-49` 一字不差复制**
    （迁移用 `WHERE system_prompt = :old` 精确匹配，对不上会**静默不更新**）
  - downgrade 反向改回并 `version_no` -1
- `app/models/baseline.py`（改）：`BaselineModule` / `BaselineFunction` /
  `BaselineFeaturePoint` 三个模型各加三列（`Mapped[str | None]`，
  `String(500)` 可空，带中文 `comment`）
- `app/models/baseline_derive.py`（改）：`BaselineDeriveCandidate` 加三列

**验证**

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic downgrade 0028
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
```

> **实跑核对**（不是只看迁移成功）：
> ① 查 `information_schema.columns` 确认四张表各有三列且 `IS_NULLABLE='YES'`；
> ② **存量行的三列全为 `NULL`**（零数据迁移）；
> ③ `0030` 之后 `prompt_templates` 里 `document_parse` 模板的
> `version_no` **变成 2**、正文含新契约；
> ④ 往返后 head 回到 `0030`、结构无损。

---

### T152 后端：写接口 + 读接口 + 快照

**前置**：T151 完成。

**产出**（3 个代码文件）

- `app/baselines/schemas.py`（改）：
  - 六个写模型各加三字段：`ModuleCreate` / `ModuleUpdate` / `FunctionCreate` /
    `FunctionUpdate` / `FeaturePointCreate` / `FeaturePointUpdate`
  - **注意 `ModuleCreate` 没有 `extra="allow"`**——必须显式声明，否则字段被静默忽略
  - 四个读模型各加三字段：`ModuleOut` / `FunctionOut` / `FeaturePointOut` /
    `ReviewTreeNode`
- `app/baselines/service.py`（改）：
  - 六个 create/update 各加三个参数，**写库口径与 `description` 完全对齐**
    （创建直传；更新 `if x is not None` → 不传 = 不改；传空串 = 写空串；不 strip）
  - **`update_function` 的 `content_changed` 要把三字段算进去**
    → 改三字段 `version_no` +1
  - 六个列表接口的 items dict 加三个键
  - `_collect_structure` 三层各加三个键（快照存三字段）
  - 审计的 `before_data` / `after_data` 加三字段
- `app/baselines/router.py`（改）：
  - 六个写接口各加三行传参
  - **逐字段构造 `ModuleOut` / `FunctionOut` / `FeaturePointOut` 的地方各加三行**
    （`ModuleOut(**item)` 这种展开写法**零改动**）

> **红线**：`app/baselines/` 的**既有判定逻辑、错误码、校验顺序**
> （`404 → 409 → 403 → 400`）**一个字节不动**。本期零新增错误码。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
.\.venv\Scripts\python.exe -m pytest -m "not e2e"
```

> **实跑核对**：写一个带三字段的功能 → 读回逐字一致；
> 只传 `constraints` 做局部更新 → 其余两字段**保持原值**；
> 改 `constraints` → `version_no` 从 1 变 2 且审计里有前后值。

---

### T153 后端：文档推导产出结构化字段

**前置**：T152 完成。

**产出**（3 个代码文件）

- `app/baselines/derive.py`（改）：
  - `_normalize_node` 解析 `ui_elements` / `constraints` / `expected_results`，
    **复用 `_clip`**（strip → 空串转 `None` → 截断到 `MAX_DESCRIPTION_LEN`）
- `app/llm/mock.py`（改）：
  - `[DERIVE_SYSTEM]` 分支的返回体**加**三个字段，既有键**一个不动**
- `app/baselines/service.py`（改）：
  - 候选落库带上三字段
  - 三处 adopt 分支写入结构表（模块 `:2837` / 功能 `:2711` / 功能点 `:2745`）
  - **`reuse` 分支不写三字段**（复用时不该被候选覆盖）

> **红线**：`app/llm/mock.py` 的**其余七个分支一个字节不动**；
> `app/llm/` 的其他文件零改动。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
.\.venv\Scripts\python.exe -m pytest -m "not e2e"
```

> **实跑核对**：跑一次「从文档推导基线」，确认候选带三字段；
> 采纳后结构表实体三字段**逐字一致**。

---

### T154 后端：05 期第一遍清单分项渲染

**前置**：T151 完成（表结构必须先有，否则 `select` 不到新列）。

**产出**（1 个代码文件）

- `app/incremental/context.py`（改）：
  - `BaselineTarget` 加三个字段——**带默认值且放末尾**
    （`BaselineTarget(name=..., description=...)` 照常可用，dataclass 相等性不变）
  - `baseline_index` 的 SELECT 多取三列，**key 集合完全不变**
  - 新增 `STRUCTURED_LABELS` 与 `_structured_parts()`
  - `_target_line` 分三种形态渲染：
    - 有结构化字段 → `—— 界面元素：xxx；约束条件：yyy`
    - 无结构化字段、有 `description` → `—— <description>`（**12.6 原形态，逐字节相同**）
    - 全空 → `—— 未填写描述`（**12.6 原形态**）
    - 有结构化字段、也有 `description` → `—— <三字段>；补充：<description>`
  - 新增 `BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED = 0.2`（第三档）；
    **保留** `BASELINE_BRIEF_MAX_RATIO = 0.4` 与
    `BASELINE_BRIEF_MAX_RATIO_WITH_DESC = 0.25` 不变
  - 兜底截断逻辑**零改动**（`split(" —— ")[0]` 仍取到「类型#id 名字」）

> **红线**：`app/incremental/engine.py` **零改动**；
> `app/incremental/context.py` **不得 import `app.baselines.service`**
> （循环依赖），只能 import `app.baselines.approval`。
> AC-79 的 `key not in index` 语义**完全不变**。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental -q
.\.venv\Scripts\python.exe -m pytest tests\baselines -q
```

> **实跑核对**：跑一次第一遍，**把实际发给模型的 `user` prompt 打出来看**：
> ① 有三字段的行是分项形态；
> ② **无三字段的行与 12.6 逐字节相同**；
> ③ 章节正文**没被清单挤没**（预算降到 0.2 后仍有余量）。

---

### T155 后端：05 期第二遍 prompt 带三字段

**前置**：T154 完成。

**产出**（2 个代码文件）

- `app/incremental/context2b.py`（改）：
  - `build_user_prompt` 增加 `structured` 参数（`Iterable[tuple[str, str]]`）
  - 新增三行锚点：`## 目标界面元素：` / `## 目标约束条件：` / `## 目标预期结果：`
  - **锚点行 `## {target_label}：{name}` 一字不改**（既有断言依赖）
  - 三字段为空则**该行不出现**（与 12.6 的「无描述则不出现」同构）
  - 截断复用 `MAX_DESCRIPTION_IN_PROMPT = 200`——**不改名、不改值**
- `app/incremental/second_pass.py`（改）：
  - 新增 `_structured_pairs()`，把目标的三字段转成 `[(label, value)]`
  - `run_point_pass` 把 `structured=` 传给 `build_user_prompt`
  - **`PointIndex.names` 类型不变**（`dict[key, str]`），
    扩展信息走 12.6 已有的并行字段 `targets`

> **父级上下文不带三字段**——父级的作用是定位上下文，不是判断依据。
> 全带会让 prompt 长度翻三倍，`max_chars` 一超就截掉关联章节摘要（那才是证据）。

**验证**

```powershell
.\.venv\Scripts\python.exe -m pytest tests\incremental -q
.\.venv\Scripts\python.exe -m pytest -m "not e2e"
```

> **实跑核对**：跑一次第二遍，把实际 prompt 打出来看：
> ① 锚点行没变；② 三行都在；③ **关联章节摘要还在**（没被三字段挤掉）。

---

### T156 前端：表单录入三字段

**前置**：T152 完成（后端接口先要能收）。

**产出**（3 个代码文件）

- `web/src/api/index.ts`（改）：
  - 三个 interface 各加三字段：`BaselineModule` / `BaselineFunction` /
    `BaselineFeaturePoint`
  - 六个 body 类型加三字段（body 是内联匿名对象，**原样透传，无字段映射**）
- `web/src/pages/ProjectBaselineTreeDialogs.tsx`（改）：
  - `NameDescFormValues` 加三个可选字段
  - **三个弹窗各加三个 `Input.TextArea`**（`rows={2}` + `maxLength={500}`），
    label 固定「界面元素」「约束条件」「预期结果」，placeholder 带示例
  - **`description` 下移到最后**，label 改「补充说明」
  - **既有按钮与 testid 一个不动**；`stopPropagation` 逻辑不动
  - 功能点弹窗**没有 `editing` 参数**（现状）→ 它的 `useEffect` 不用改
- `web/src/pages/ProjectBaselineTree.tsx`（改）：
  - 三个 submit 函数各加三字段（`?? null`，与既有 `description` 同款）

> **新 testid**：`baseline-form-ui-elements` / `baseline-form-constraints` /
> `baseline-form-expected-results`
>
> **既有 e2e 安全**：`description` 的 label 从「描述」改成「补充说明」——
> 已逐条核对，**既有 12 条基线 e2e 没有一条定位「描述」输入框**
> （唯一命中 `textarea` 的是 `test_baselines_ui.py:275` 的「备注」框，属清除标签弹窗）。

**验证**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baselines
```

> **实跑核对**：在浏览器里实际填一次三个框 → 保存 → 重开编辑弹窗，
> 确认**三个值都回填**；再打开一个存量对象（三字段全空），
> 确认三个框都是空的、**不报错**、保存后原值不变。

---

### T157 前端：详情面板与树节点展示三字段

**前置**：T156 完成。

**产出**（2 个代码文件）

- `web/src/pages/BaselineDetailPanel.tsx`（改）：
  - 三层各加三行（`Descriptions` 的 label + 值），**值为空则整行不显示**
  - 新增 `StructuredText` 组件（`whiteSpace: pre-wrap`，不截断）
  - `description` 的 label 改「补充说明」
  - **值不用 `Tag`**（Tag 会挤成一行的省略；label 用 `Descriptions` 自带样式）
- `web/src/pages/baselineTreeNodes.tsx`（改）：
  - `DescriptionBrief` 的取值优先级：`description` > （界面元素 + 约束条件）
  - **既有 testid `baseline-node-desc-{type}-{id}` 不变**
  - **既有按钮与 `stopPropagation` 一个字节不动**

> **新 testid**：`baseline-detail-ui-elements` / `baseline-detail-constraints` /
> `baseline-detail-expected-results`
>
> **既有 e2e 安全**：`test_baseline_detail_ui.py` 的三处
> `to_have_text(DESC)` **逐字**断言作用在 `baseline-detail-description` 上——
> 那个 testid 与语义**都不变**（仍渲染 `description`），断言继续成立。
> 详情面板新增内容**不含 `#`、不含裸 id**（`assert "#" not in panel_text` 不破）。

**验证**

```powershell
cd web; npm run build; npm run lint
.\.venv\Scripts\python.exe scripts\run_e2e.py -k baseline
```

> **实跑核对**：浏览器里点一个三字段齐全的功能 →
> 详情面板出现「界面元素」「约束条件」「预期结果」三行且逐字正确；
> 只填一个字段的对象 → 另两行**不出现**；
> `description` 有值 → 「补充说明」行显示它。
> 截图落 `.screenshots/T157/`。

---

### T158 e2e + 后端用例落库 + 收尾回填

**前置**：T151 ~ T157 完成。

**产出**（**0 个代码文件**）

- `tests/baselines/test_structured_description.py`（新建）：
  - AC-249（写读接口 / 局部更新 / 不传 = 不改）/ AC-250（`version_no` + 审计）/
    快照存三字段 / 审核树带三字段
- `tests/baselines/test_derive_structured.py`（新建）：AC-254（推导 + 采纳）
- `tests/incremental/test_structured_prompt.py`（新建）：
  - AC-255（第一遍分项渲染 / 回退逐字节相同 / 预算第三档）/
    AC-256（第二遍三行 / 锚点不变 / 无三字段时不出现）/
    AC-257（**越界丢弃不变**）
- `tests/e2e/test_baseline_structured_ui.py`（新建）：
  - AC-251（详情展示三字段）/ AC-252（空值整行不显示）/
    AC-253（表单录入与回填）/ AC-248（迁移后存量行为不变）
- `tests/incremental/test_chapter_link_migration.py`（改）：head 断言 `0028` → `0030`
- `tests/incremental/test_chapter_link_review_migration.py`（改）：同上
- `tests/process_baselines/test_migration.py`（改）：同上
- 文档回填：`PROGRESS.md`（§2 / §3 / §6 Backlog）+ `specs/验证约定.md`（§1 + §5.18）+
  `README.md`（测试条数）+ `specs/12.7-structured-description/收官总结.md`（新建）

> **这 3 处既有断言的改动是本期唯一允许改的既有测试**——
> 改的是「迁移到哪了」这个事实，与 12.5 期把 head 从 `0027` 改成 `0028` 的先例一致。
> **不是业务断言的变更。**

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
T151（表结构 + 模板）
  │
  ├──→ T152（写/读接口 + 快照）──→ T153（文档推导）
  │                                    │
  │                                    └──→ （独立可验）
  ├──→ T154（05 第一遍）──→ T155（05 第二遍）
  │
  └──→ T156（前端表单）──→ T157（前端展示）

以上四条链汇合 → T158（用例落库 + 收尾）
```

> **T153 / T154 / T156 相对独立**，但 `run_e2e.py` 会起服务占用端口，
> **同一时刻只跑一个 e2e 任务**。

---

## 4. 红线自检清单（每任务完成时逐条核对）

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | **AC-79 越界丢弃口径不变** | 新用例断言 `INCREMENTAL_TARGET_OUT_OF_BASELINE` 仍生效；`baseline_index` 的 **key 集合不变** |
| 2 | **`PointIndex.names` 类型未变** | `git diff app/incremental/second_pass.py` 中 `names:` 行不变 |
| 3 | **`app/incremental/engine.py` 零改动** | `git diff --stat app/incremental/engine.py` 为空 |
| 4 | **`app/incremental/context.py` 不 import `app.baselines.service`** | `grep "from app.baselines" app/incremental/context.py` 只有 `approval` |
| 5 | **05 期第一遍无三字段时输出逐字节同 12.6** | 新用例断言 `brief == "- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号"` |
| 6 | **05 期第二遍锚点行未变** | 新用例断言 `"## 功能点：提交订单" in call.user` |
| 7 | **`description` 列零改动** | `git diff app/models/baseline.py` 只应看到**新增**三列，`description` 行不动 |
| 8 | **既有判定逻辑与错误码零改动** | `git diff app/baselines/service.py` 的**删除行**只应是「加参数、加键、加条件」相关的行，无逻辑重写 |
| 9 | **零新增错误码** | `git diff app/baselines/` 里不出现新的错误码字面量 |
| 10 | **写接口校验顺序不变** | `404 → 409 → 403 → 400` 的顺序不动 |
| 11 | **`app/llm/mock.py` 只改 derive 分支** | `git diff app/llm/mock.py` 的改动只在 `DERIVE_DEFAULT_RESPONSE` 块内 |
| 12 | **既有测试零改动**（除 3 处迁移 head 断言） | `git diff tests/` 只应出现**新建**文件 + 3 处 head 断言 |
| 13 | **树的既有按钮与 `stopPropagation` 一个字节没动** | `git diff -U0 web/src/pages/baselineTreeNodes.tsx` 的**删除行只有 import/签名相关**，其余全是新增 |
| 14 | **既有 `baseline-detail-description` testid 与语义不变** | e2e 三处 `to_have_text(DESC)` 继续成立 |
| 15 | **详情面板不出现 `#` 与裸 id** | e2e 的 `assert "#" not in panel_text` 继续成立 |
| 16 | **前端零新依赖** | `git diff web/package.json` 为空 |
| 17 | **`web/src/pages/baselineMeta.ts` 零改动** | `git diff --stat web/src/pages/baselineMeta.ts` 为空 |
| 18 | **每任务改动文件 ≤ 5** | `git diff --stat` 数一下 |
| 19 | **零真实 socket** | 全量 pytest 无网络访问 |
| 20 | **表结构不新建扩展表** | `git diff --stat migrations/` 只应看到 0029 / 0030 两个新文件，**无 `CREATE TABLE`** |

---

## 5. 验证记录

| 任务 | 验证命令 | 结果 |
|---|---|---|
| T151 | `dev_check.py` → `alembic upgrade head` → `downgrade 0028` → `upgrade head` → `pytest tests\incremental tests\baselines tests\process_baselines` → `pytest -m "not e2e"` → `run_e2e.py` | 环境自检全 `[ OK ]`（两库 0028）；**迁移往返 0030 → 0028 → 0030 干净**；**四张表各 3 列**（`varchar(500)` / `nullable=YES` / 中文注释齐全）；**存量行三列全 NULL**（模块 5 行、功能 7 行、功能点 5 行，非 NULL 计数全 0）；**模板 `version_no` 1 → 2**、正文含三个新键；**后端全量 1586 passed**（79 deselected，与基线同数）；**e2e 79 passed**；两库 head 均 `0030`；红线：`engine.py` / `app/llm/` / `app/baselines/` / `web/package.json` / `baselineMeta.ts` **全部零改动**，`app/models/baseline.py` **纯新增零删除行**（`description` 列未动）；提交 `1aae810` |
| T152 | `pytest tests\baselines tests\incremental` → `pytest -m "not e2e"` → `run_e2e.py` | **404 passed**（两目录全绿，既有用例零改动）；**后端全量 1586 passed**（79 deselected，与基线同数）；**e2e 79 passed**（零回归）；实跑核对（服务层 + 接口层 8 项）全通过：三字段逐字入库 / 逐字返回、只传 `constraints` 时其余两字段保持原值、全不传时对象不变且 `version_no` 不递增（仍为 2）、审计 `before_data` / `after_data` 三字段齐全、快照三层都存三字段、审核树节点带三字段、超长 501 字 → **422**、不传三字段创建 → 三字段为 `None`（存量兼容）；红线：`git diff -U0 app/baselines/service.py` 的**删除行只有 4 行**（1 行 docstring + 3 行审计字典从单行展开成多行），**零逻辑重写、零新增错误码**；提交 `2666262` |
| T153 | `pytest tests\baselines` → `pytest -m "not e2e"` → `run_e2e.py` | **后端全量 1586 passed**（79 deselected）；**e2e 79 passed**（零回归）；实跑核对：模型返回带三字段的三层结构 → 候选行三字段齐全 → 采纳后模块 / 功能 / 功能点三层实体三字段**逐字一致**；Mock 默认返回体带三字段；模型不返回三字段时三字段为 `None`（不报错、不臆造）；`git diff -U0 app/llm/mock.py` 为**纯新增 9 行、零删除**（其余七个分支一个字节未动）；**1 处既有测试刷新（已获用户确认，见 §6 第 6 条）**；提交 `08abf29` |
| T154 | `pytest tests\incremental tests\baselines` → `pytest -m "not e2e"` → `run_e2e.py` | **404 passed**（两目录全绿，既有断言零改动）；**后端全量 1586 passed**（79 deselected）；**e2e 79 passed**（零回归）；实跑核对 7 条用例全通过：① 分项渲染 `- 功能#10096 用户扫码登录 —— 界面元素：xxx；约束条件：yyy；预期结果：zzz` ② **只渲染有值的项**（空字段不出现，避免模型误判「没有约束」）③ **回退逐字节同 12.6**（有 description → `—— <description>`；全空 → `—— 未填写描述`；纯字符串入参同口径）④ 三字段 + 补充说明并存 → `—— <三字段>；补充：<description>` ⑤ **预算第三档实测**：同一批 200 条 → 无描述 417 字 / 有描述 223 字 / 有结构化 195 字，逐档递减且各档不超限 ⑥ 索引带三字段且 **key 集合不变** ⑦ **走真实接口**跑第一遍，实际 prompt 清单段含分项形态且**章节正文仍在**（未被清单挤没）；红线：`app/incremental/engine.py` / `app/llm/` / `app/baselines/` **全部零改动**，`context.py` 的删除行逐条核对为 8 行 docstring 改写 + 6 行构造/解包加参数，**零逻辑重写**；提交 `f7acb0a` |
| T155 | `pytest tests\incremental` → `pytest -m "not e2e"` → `run_e2e.py` | **289 passed**（既有断言零改动）；**后端全量 1586 passed**（79 deselected）；**e2e 79 passed**（零回归）；实跑核对 6 条用例全通过：① 三字段各占一行（`## 目标界面元素：` / `## 目标约束条件：` / `## 目标预期结果：`），**锚点行 `## 功能点：提交订单` 一字不改** ② 无三字段时三行**不出现** ③ **只渲染有值的项**（空字段不出现）④ 三字段截断到 200 字并加省略号（复用 `MAX_DESCRIPTION_IN_PROMPT`，不改名不改值）⑤ **父级行不带三字段**（父级是定位上下文，不是判断依据）⑥ **走真实第二遍**跑通，实际 prompt 形态与设计一致（锚点行 → 目标描述 → 三字段 → 所属功能 → 所属模块 → 局部结论 → 关联章节），**关联章节仍在**（未被三字段挤掉）；红线：`engine.py` / `app/llm/` / `app/baselines/` **全部零改动**，删除行只有 5 行（3 行注释与 docstring + 2 行签名/调用加参数），**零逻辑重写**；`PointIndex.names` **仍是 `dict[key, str]`**；提交 `2687e70` |
| T156 | `cd web; npm run build; npm run lint` + `run_e2e.py`（临时核对）+ `run_e2e.py`（全量） | **build 通过**（✓ built in 1.76s）；**lint 0 errors / 36 warnings**（与基线同数，**零新增**）；**e2e 全量 79 passed**（零回归）；实跑核对：① 模块弹窗三字段 + 「补充说明」齐全（截图人工核对：模块名 → 界面元素 → 约束条件 → 预期结果 → 补充说明，placeholder 带示例）② **重命名弹窗三字段回填** ③ 功能弹窗三字段可录入且入库 ④ 功能点弹窗三字段可录入且入库 ⑤ **存量对象三框全空、不报错、补充说明回填、保存后原值不变** ⑥ **既有 10 个操作按钮的 testid 全在**（功能点级 2 个需展开功能节点后才有）；红线：`web/package.json` 与 `baselineMeta.ts` **零改动**，删除行逐条核对为 5 行 API body 加参数 + 2 行回填加三字段 + 6 行 description 表单项（label 改「补充说明」+ placeholder + 下移），**零逻辑重写**；截图落 `.screenshots/T156/`（3 张）；提交 `eac13b3` |
| T157 | `cd web; npm run build; npm run lint` + `run_e2e.py -k t157`（临时核对）+ `run_e2e.py`（全量） | **build 通过**（✓ built in 1.61s）；**lint 0 errors / 36 warnings**（与基线同数，**零新增**）；**e2e 全量 79 passed**（零回归）；实跑核对 3 条用例全通过：① 功能详情三字段**逐字**展示 + 补充说明并存（截图人工核对：补充说明 → 所属模块/标签 → 界面元素/约束条件 → 预期结果/状态 → 创建时间/来源类型 → 版本，三字段各占一行、两两成行）② 模块详情三字段也在 ③ **只填一个字段的功能点 → 另两个字段的行不出现**（`to_have_count(0)` + 面板全文不含「约束条件」「预期结果」）④ 树节点摘要**回退**为「界面元素；约束条件」（`description` 为空时）⑤ 详情面板内**无 `#` 与裸 id**（既有全文本排除断言不破）；红线：`web/package.json` 与 `baselineMeta.ts` **零改动**，删除行逐条核对为 3 行 `DescriptionBrief` 取值逻辑改写 + 6 行 label 改「补充说明」+ 3 行 `return [` 改 `const items = [`，**零逻辑重写**；截图落 `.screenshots/T157/`（3 张）；提交 `700c4ae` |
| T158 | `run_e2e.py -k structured` → `pytest -m "not e2e"` → `run_e2e.py`（全量） | **后端全量 1616 passed**（1586 + **30 新增**，83 deselected，零回归）；**e2e 全量 83 passed**（79 + **4 新增**，零回归）；新建 `tests/baselines/test_structured_description.py`（17 条，AC-248/249/250/254）+ `tests/incremental/test_structured_prompt.py`（13 条，AC-255/256/257）+ `tests/e2e/test_baseline_structured_ui.py`（4 条，AC-251/252/253/257）；文档回填 `PROGRESS.md`（§2 看板 + §3 当前冲刺 + §4 环境现状 + §5.21 本期完成情况 + §6 Backlog）/ `specs/验证约定.md`（§1 现状 1616/83 + §5.18）/ `README.md`（测试条数与 head 重建）/ `收官总结.md`（新建） |

---

## 6. 实施中调整的地方（与原计划有出入，以本节为准）

| # | 原计划 | 实际做法 | 原因 |
|---|---|---|---|
| 1 | 0029 的三列在 ORM 模型里带中文 `comment`，迁移里 plan.md §1.3 的示例代码**没写 `comment`** | **迁移里补上 `comment`**（`STRUCTURED_COLUMNS` 改成 `(列名, 中文注释)` 元组） | 首次实跑核对时发现 `information_schema.COLUMNS` 的 `COLUMN_COMMENT` **是空的**——ORM 定义有注释、实际表里没有，看库结构的人会一头雾水。项目惯例是带中文注释（`0009` / `0010` / `0015` / `0016` 的 `add_column` 都带 `comment=`）。已 `downgrade 0028` → `upgrade head` 重跑验证，四张表的注释全部到位 |
| 2 | 三处迁移 head 断言写在 T158 | **T151 就改了** | 迁移一落地，`tests\incremental\test_chapter_link_migration.py` 与 `test_chapter_link_review_migration.py` 立刻红（`assert '0030' == '0028'`）。spec §7.1 已授权这 3 处改动，但**放在哪个任务改不影响**——为了让 T151 自身可独立运行（全绿），就在 T151 一并改掉。测试函数名同步改为 `test_migration_head_is_0030` |
| 3 | （未提及）列的 `String(500)` 在迁移里用 `sa.String(500)` | 用 `sa.String(500)`（不带 `length=` 关键字参数） | 与 `0029` 之外的写法一致（`0010` 用 `sa.String(length=500)`，`0016` 用 `sa.String(length=16)`）。两种等价，但 `sa.String(500)` 更简洁 |
| 4 | T152 的 `service.py` 改动预期是「纯加法」 | **有 4 行删除**：1 行 docstring（`update_function` 的说明补上「三个结构化字段」）+ 3 行审计字典（`before = {...}` 与 `after_data={...}` 从单行展开成多行以容纳三字段） | 这 4 行**都不是逻辑重写**，是「一行装不下三字段」的结构性展开。核对方式：`git diff -U0` 只看删除行——逐行确认没有 `if` / `raise` / 返回值被改 |
| 5 | 计划里说「`migrate_functions` 返回的 `FunctionOut` 要手加三行」，但没在 tasks.md 的验收清单里点名 | **已加**（`router.py:182-187`） | `migrate_functions` 迁移功能时改的是 `module_id`，三字段跟着实体走——**不跟着迁移就会丢**。已加三行并用 `git diff` 核对过 |
| 6 | spec §7.1 只列了 3 处「迁移 head 断言」为唯一允许改的既有测试 | **实际是 4 处**：多出 `tests/process_baselines/test_derive.py::test_ac_202_mock_existing_branches_are_byte_identical` | 10 期写这条用例时逐字节冻结了**全部 5 个** Mock 分支的输出（含 `DERIVE_DEFAULT_RESPONSE`），用来守「10 期不许改 mock.py」。12.7 的 AC-254 要求推导产物带三字段，DERIVE 分支必然变 → 该用例红。**已按红线先停下向用户说明并获同意**，处理方式是「只刷新 DERIVE 的期望值」：其余四个分支仍逐字节冻结，用例本意在 docstring 里写明保留 + 标注 12.7 豁免原因。这不是「静默改断言」 |
| 7 | plan.md §3.5.3 给的 `_target_line` 示例里，结构化字段与 `description` 同时存在时渲染成 `—— <三字段>；补充：<description>` | **实装照此执行**，并把「补充：」前缀写进代码注释 | 12.6 期的 `—— 未填写描述` 是「整个描述都没有」的显式标记；三字段形态下改成 `补充：` 前缀，能让模型分清「结构化主体」与「自由文本补充」。回退形态（有 description 无三字段）**不加前缀**——那会破坏既有逐字节断言 |
| 8 | （未提及）`STRUCTURED_LABELS` 常量放在哪个文件 | 放在 `app/incremental/context.py`，**T154 先建、T155 复用** | 第一遍清单、第二遍 prompt、prompt 组装三处都要用同一份「属性名 + 展示名」定义。放 `context.py` 是因为它已经是 `BaselineTarget` 的定义处，`context2b.py` 本来就 import 它——**不会引入新依赖，也不会形成循环** |
| 9 | plan.md §3.6.1 给的 `_description_lines` 示例里，三字段的锚点行写作 `## 目标{label}：`（label 取自 `STRUCTURED_LABELS`） | **实装照此执行**，`second_pass._structured_pairs()` 负责把 `BaselineTarget` 的三个字段转成 `[(label, value)]` | 这样第一遍（`_target_line`）与第二遍（`_description_lines`）共用**同一份 label 定义**，两边的展示名不会漂移（比如第一遍写「约束条件」而第二遍写成「约束」） |
| 10 | plan.md §4.1 说「三个弹窗各加三个 `Input.TextArea`」 | **抽成本文件内的 `StructuredFormItems` 组件**，三个弹窗各引用一次 | 三处复制的话，漏改一处就会出现「模块弹窗有、功能弹窗没有」的不一致——**而这种不一致极难在测试里发现**（三个弹窗的 e2e 断言会漏掉一个）。抽组件后「三处一致」由结构保证，而不是靠人记住。文件数红线不允许再开新文件，组件放在 `ProjectBaselineTreeDialogs.tsx` 内 |
| 11 | （未提及）e2e 临时核对的用例文件放哪 | **必须命名 `test_*.py`** 才能被 pytest 收集 | 首次写成 `tmp_t156_ui.py` 时 `-k tmp_t156` 匹配到 **0 条**（pytest 默认只收集 `test_*.py`）——`-k` 匹配的是**测试函数名**，不是文件名。改名后 `-k t156` 正常命中 |
| 12 | （未提及）「保存」按钮的定位方式 | **限定在 `.ant-modal:visible` 内** | ① 直接 `get_by_role("button", name="保存")` 会命中多个（页面上多个弹窗都渲染了）→ strict mode violation；② 用 `.ant-modal-content` 也不对——**Modal 的 footer 在 `.ant-modal-content` 之外**，会 timeout |
| 13 | plan.md §4.6 说详情面板的 label 用「界面元素 / 约束条件 / 预期结果」，`description` 的 label 改「补充说明」 | **实装照此执行** | 三处口径统一：**表单**（T156）、**详情面板**（T157）、**模型 prompt**（T154/T155）说的都是同一套名字。用户看到的和模型看到的必须一致——否则用户填「界面元素」而模型按「界面控件」理解，对齐就无从谈起 |
| 14 | plan.md §4.7 说摘要回退用「界面元素 + 约束条件」 | **实装照此执行**，三层节点各拼一次 | 「预期结果」不放进摘要：它通常是一整句话（「点击登录能成功」），拼进单行摘要会占满 240px，把界面元素挤掉。而「界面元素 + 约束条件」正好对应「这个界面上有什么、有什么限制」，是扫一眼最需要的信息 |
