# 12.7 · 功能基线描述结构化 · 规格

> 对齐需求：用户 2026-11-30 提出「12.7 期（描述结构化）做掉」——
> 把现在干瘪的 `description`（纯文本框）拆成三个独立且结构化的字段：
> **界面元素**（如「用户名输入框、登录按钮」）、
> **约束条件**（如「仅支持手机号」）、
> **预期结果**（如「点击登录能成功」），
> 让前端展示更清晰，并**大幅提升 05 期大模型比对的准确率**。
> 上游依赖：04-baseline（三张结构表 + 文档推导链路 + 审核快照）、
> 05-incremental-analysis（两遍 prompt 组装）。
> 本期是 12.6 期登记的 Backlog 落地（见 `PROGRESS.md` §6）。
> 本文是待 review 的规格，未写任何业务代码。评审通过后才拆任务落地。

---

## 0. 一句话结论（先看这个）

| 问题 | 结论 |
|---|---|
| **本期做什么** | 功能基线的模块 / 功能 / 功能点三层各加**三个结构化字段**（界面元素 / 约束条件 / 预期结果）；前端表单、详情面板、文档推导、审核快照、05 期两遍 prompt 全部同步 |
| **表结构：加列还是建扩展表？** | **直接在现有三张表上各加三列**（`ui_elements` / `constraints` / `expected_results`）。**不新建扩展表**——理由见 §3.1 |
| **向后兼容：`description` 怎么办？** | **保留，不废弃、不删除**。语义降级为「补充说明」；三字段为空时 05 期 prompt **自动退回 `description`**，存量数据**不降级**。**不做大模型自动解析回填**——理由见 §3.2 |
| **05 期 prompt 怎么组装？** | 第一遍清单**一行内**分项渲染（`—— 界面元素：…；约束条件：…；预期结果：…`）；第二遍在锚点行后**新增三行**（`## 目标界面元素：…` 等），锚点行一字不改。见 §3.3 |
| **文档推导要不要产出三字段？** | **要**。这是「大幅提升比对准确率」的真正来源——新基线一创建就是结构化的。见 §3.4 |
| **审核快照要不要存三字段？** | **要存**（数据完整性），但**审核树 UI 本期不展示**（登记 Backlog）。见 §3.5 |
| **后端接口要改吗** | **要改**：三个列表接口的响应体加三个字段、三个写接口接受三个字段。**这是本期唯一的后端接口改动** |
| **AC 编号** | **AC-248 ~ AC-257**（12.6 期最后一号是 AC-247，必须连续） |
| **任务号** | **T151 ~ T158**（12.6 期收尾是 T150） |
| **迁移号** | **0029**（表结构）+ **0030**（推导模板升级） |

---

## 1. 背景与问题

### 1.1 现状：描述是一整段自由文本

`baseline_modules` / `baseline_functions` / `baseline_feature_points` 三张表各有一个
`description`（`String(500)` 可空），前端弹窗是一个 `Input.TextArea rows={2}`，
placeholder 写「选填」——**用户想写什么就写什么**。

实测样例（12.6 期 e2e 造的数）：

```
包含用户名/密码/登录按钮，仅支持手机号
```

这一段话里**混着三类信息**：

| 类别 | 片段 | 对 05 期比对的价值 |
|---|---|---|
| 界面元素 | 「包含用户名/密码/登录按钮」 | 章节里说「新增了验证码输入框」→ **算变更**（界面元素变了） |
| 约束条件 | 「仅支持手机号」 | 章节里说「支持邮箱登录」→ **算变更**（约束变了） |
| 预期结果 | （这段里没写） | 章节里说「登录后跳转首页」→ **算变更**（预期变了） |

**模型拿到的是一坨文字，只能整体比对。** 只要作者把三类信息混着写、或者换了个语序、
或者补了一句无关的话，模型就很难逐项对齐——这正是用户说的「容易漏掉细节」。

### 1.2 为什么这不只是个 UI 问题

12.6 期已经把 `description` 送进了 05 期的 prompt（`render_baseline_brief` 的一行
`—— 描述`），**比对质量的瓶颈从「有没有描述」转移到了「描述的粒度」**：

```
- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
```

模型看到的是一句话。要判断「新增邮箱登录」算不算变更，它得自己从这句话里
**把约束条件拆出来**——而这正是 LLM 最容易做不好的事（拆错、漏拆、拆成不同粒度）。

**结构化之后**，清单长这样：

```
- 功能#10096 用户扫码登录 —— 界面元素：用户名输入框、密码输入框、登录按钮；约束条件：仅支持手机号；预期结果：点击登录能成功
```

模型可以**逐项对齐**：本章说的「邮箱」对不上「仅支持手机号」→ 约束变更；
本章说的「验证码输入框」对不上「界面元素」清单 → 界面变更。

### 1.3 存量数据怎么办——这是本期的真问题

三张表里已经有**用户手填的存量描述**。三种处理方式：

| 方案 | 代价 | 裁决 |
|---|---|---|
| 删掉 `description` 列 | 存量数据直接丢失；不可逆；违反项目「不物理删除」的一贯口径 | ❌ 否决 |
| 保留 `description`，三字段为可选补充 | 存量数据零成本继续可用；三字段填了才生效 | ✅ **采纳** |
| 大模型批量把旧 `description` 解析成三字段 | 需新增接口 / 任务类型 / 模板 / 批量调度 / 进度 / 审计（≥ 8 个文件）；模型拆错的概率不低 | ❌ 本期不做（登记 Backlog） |

**关键论证——第三种方案为什么危险**：
模型拆出来的三字段**看起来像迁移过了**，用户会以为「它已经理解了我的描述」，
实际内容可能是模型编的（比如把「仅支持手机号」拆成「支持手机号」这种语义漂移）。
**比不迁移更危险**——不迁移至少是诚实的「还没填」。

**关键论证——保留 `description` 就够，存量数据不会降级**：
§3.3 的 prompt 组装口径是「**三字段有值就用三字段，没有就退回 `description`**」。
存量对象的三字段全是 `NULL`，prompt 里自动退回 12.6 期的形态——
**12.6 刚做出来的比对能力，一行都不丢**。

### 1.4 文档推导是结构化的真正源头

多数基线不是手工敲的，是**从需求文档推导**出来的（04 期补期 B 的
`baseline_derive` 链路）。当前推导 prompt（种子在
`migrations/versions/0020_baseline_derive.py`）只要求模型输出：

```json
{"modules":[{"name":"...","description":"...",
  "functions":[{"name":"...","description":"...",
    "feature_points":[{"name":"...","description":"..."}]}]}]}
```

模型其实**在脑子里已经做了分类**（它读的就是「界面元素」和「约束条件」分开的文档），
只是我们让它把两者揉进了一个 `description`。

**本期让推导 prompt 直接输出三字段**，新基线一创建就是结构化的——
这是「大幅提升比对准确率」的**主路径**。手工填是补充，不是主路径。

---

## 2. 范围

### 2.1 本期做

| 能力 | 说明 |
|---|---|
| **三张表各加三列** | `ui_elements` / `constraints` / `expected_results`，全部 `String(500)` 可空 |
| **候选表加三列** | `baseline_derive_candidates` 同名三列——推导产出的结构化字段要有地方暂存 |
| **写接口接受三字段** | 三个 Create + 三个 Update 全部接受三字段（可选，缺省不改） |
| **读接口返回三字段** | 三个列表接口的响应体加三字段 |
| **表单改成四个框** | 三个弹窗各加三个结构化输入框；`description` 保留、语义改为「补充说明」、下移到最后 |
| **详情面板展示三字段** | 三层各加三行（`Descriptions` 的 label），与「补充说明」并存 |
| **树节点摘要** | `description` 为空时改用「界面元素 + 约束条件」拼接，摘要不空 |
| **文档推导产出三字段** | 推导模板升级（输出契约加三字段）+ 候选表暂存 + 采纳时写入 |
| **审核快照存三字段** | `_collect_structure` 三层各存三字段，快照可还原完整定义 |
| **05 期第一遍分项渲染** | 清单一行内渲染三字段；无三字段时**退回 12.6 形态**（既有断言零改动） |
| **05 期第二遍带三字段** | 锚点行后新增 `## 目标界面元素：` / `## 目标约束条件：` / `## 目标预期结果：` 三行 |
| **prompt 预算再降一档** | 有结构化字段时清单预算比例降到 0.2（12.6 是 0.4 / 0.25 两档） |

### 2.2 本期不做（红线，违反即返工）

| 不做 | 为什么 |
|---|---|
| **不新建扩展表** | 见 §3.1 的完整论证 |
| **不删 / 不废弃 `description` 列** | 见 §3.2。它是存量数据的唯一载体，也是新数据的「补充说明」 |
| **不做大模型自动解析回填** | 见 §1.3 的论证。**替代路径登记 Backlog**（编辑弹窗内「从描述生成结构化字段」按钮，人工触发、可确认） |
| **不批量回填存量数据** | 同上 |
| **不改 05 期的判定逻辑与错误码** | 字段校验、标签分类、越界丢弃（AC-79）、错误码全部原样。本期只改「喂给模型什么」 |
| **不改 `baseline_index` 的 key 集合** | key 仍是 `(target_type, target_id)`。AC-79 的 `key not in index` 语义**完全不变** |
| **不改 04 期的写接口校验顺序** | `404 → 409 → 403 → 400` 的既有口径不动 |
| **不改 04 期的任何既有错误码** | 本期**零新增错误码** |
| **不新增任何后端接口** | 三字段进的是既有的六个写接口 + 三个读接口。**不新增路由** |
| **不改审核树的 UI 展示** | 审核树只展示名字 + 决策标。快照**存**三字段，但审核抽屉本期不渲染（登记 Backlog） |
| **不改 05 期第二遍的父级上下文口径** | 父级仍只给「名字 + description」——父级的作用是定位上下文，不是判断依据。见 §3.3 |
| **不实现「描述全文检索」** | 12.6 已登记的欠账，不属本期 |
| **不引入新前端依赖** | `web/package.json` 不动 |
| **不拆 `ProjectBaselineTree.tsx` / `ProjectBaselineTreeDialogs.tsx`** | 两个文件都已超 400 行阈值，拆分是另一个话题 |
| **不改 `app/llm/mock.py` 的既有分支** | 只在 `[DERIVE_SYSTEM]` 分支的返回体里**加**三个字段，既有键一个不动 |
| **不改既有测试的期望值**（除迁移 head 断言） | 既有 1586 条 pytest + 79 条 e2e 一条不删、不改断言。**唯一例外见 §7.1** |

### 2.3 与上游的兼容约束

1. **05 期 prompt 形状变更，但形状向后兼容**：
   - 第一遍：`render_baseline_brief` 在「目标无结构化字段」时的输出与 12.6 **逐字节相同**；
   - 第二遍：三字段为空时**不出现**那三行，与 12.6 **逐字节相同**。
2. **既有断言零影响**（详见 §7.1 逐条核对）。
3. **前端 e2e 零回归**：树的 DOM 结构、操作按钮、testid **全部不变**；
   `baseline-detail-description` 的 testid 与语义**不变**（仍渲染 `description`），
   既有 e2e 的 `to_have_text(FUNCTION_DESC)` 继续成立。
4. **前端表单 label 变更安全**：既有 e2e **没有任何一条**定位「描述」输入框
   （唯一命中 `textarea` 的是 `test_baselines_ui.py:275` 的「备注」框，属清除标签弹窗）。

---

## 3. 业务语义裁决

### 3.1 表结构：**直接加列，不建扩展表**

**裁决：在 `baseline_modules` / `baseline_functions` / `baseline_feature_points`
三张表上各加三个可空列。**

| 维度 | 直接加列（采纳） | 新建扩展表 |
|---|---|---|
| **查询成本** | `select(BaselineFunction)` 全实体，**自动带出**，零改动 | 每次取三字段都要 JOIN 或二次查询 |
| **受影响的查询点** | 05 期第一遍清单、第二遍父级上下文、`_collect_structure` 快照、三个列表接口、`list_review_tree` 审核树——**全部是既有查询** | **全部要改**，且要 JOIN |
| **删除语义** | 04 期删功能是**物理删除**（`app/baselines/service.py:678`）——加列**没有孤儿行问题** | 扩展表要存多态 `target_type/target_id`（照抄 `baseline_labels` 的无 FK 模式），物理删除后**必然留孤儿行**，还要额外写清理逻辑 |
| **迁移成本** | 12 次 `op.add_column`（可空、无默认值、零数据迁移） | `CREATE TABLE` + FK + 索引 + 种子 + 回填 |
| **表宽度** | 每行多约 6KB（utf8mb4 下 3×500 字符上限），InnoDB 行上限 65535 字节，**安全** | 0 |
| **与 10 期「独立建表」的理由是否冲突** | **不冲突**——10 期是两套**不同的业务实体**（流程基线 vs 功能基线），有 CHECK 写死层级名、版本号争抢等硬冲突；本期是**同一个实体的字段细化**，无任何冲突 | 同左 |
| **对称性** | 三层字段完全对称，`_collect_structure` / `baseline_index` / `baseline_parents` 的写法统一 | 三层各一次多态查询，写法分裂 |

**唯一代价是表变宽**，而实际写入量极低（三张表的行数是项目级的，
不是日志级的）。**收益（查询点零改动 + 无孤儿行）远大于代价。**

**列定义**：

| 列名 | 类型 | 约束 | 语义 |
|---|---|---|---|
| `ui_elements` | `String(500)` | 可空 | 界面元素 |
| `constraints` | `String(500)` | 可空 | 约束条件 |
| `expected_results` | `String(500)` | 可空 | 预期结果 |

> **命名说明**：三个名字都**不是 MySQL 保留字**（已用
> `sqlalchemy.dialects.mysql.reserved_words.RESERVED_WORDS_MYSQL` 核对：
> `CONSTRAINTS` / `UI_ELEMENTS` / `EXPECTED_RESULTS` 均不在保留字表内）。
> 与用户 Backlog 里的措辞一致，不引入缩写。
>
> **为什么统一 500 而不是给 `ui_elements` 开 1000**：与既有 `description` 同宽，
> 保持三层三字段的**对称性**（prompt 组装的格式化逻辑只有一套）。
> 真正超长的内容写进 `description`（补充说明）。

### 3.2 向后兼容：`description` 保留，做「补充说明」

**裁决：`description` 列保留、保留读写、语义降级为「补充说明」。**

| 场景 | 行为 |
|---|---|
| 老对象（三字段全 `NULL`，`description` 有值） | 详情面板照旧展示 `description`（label 改「补充说明」）；**05 期 prompt 退回用 `description`**，与 12.6 逐字节一致 |
| 新对象（三字段有值） | 三字段按项展示；`description` 若也有值，**追加在补充说明行**——信息不丢 |
| 三个字段 + `description` 全空 | 展示「未填写描述」；prompt 里渲染 `—— 未填写描述`（12.6 口径） |
| 用户只想用老字段 | 完全可用——三字段是**可选**的，表单不强制 |

**为什么不用「废弃」**：
① 存量数据是唯一载体，删了就没了；② `description` 在三字段之外还有独立价值
（性能要求、兼容浏览器、错误提示文案……塞不进三个固定槽位）；
③ 删列在 MySQL 上是慢操作且不可逆；④ 项目一贯口径是「不物理删除」。

**为什么不用「废弃但保留列」**（即标 `@deprecated` 停止展示）：
那等于**主动扔掉用户填的信息**，而这些信息对 05 期比对仍然有效。
降级为「补充说明」才是诚实的表述——它是**补充**，不是**主体**。

### 3.3 05 期 prompt 怎么组装三字段

#### 3.3.1 第一遍（章节 → 结论）——清单一行内分项

**裁决：仍然一行，名字后面追加分项描述，用 `；` 分隔。**

```
- 功能#10096 用户扫码登录 —— 界面元素：用户名输入框、密码输入框、登录按钮；约束条件：仅支持手机号；预期结果：点击登录能成功
```

**为什么坚持「一行」**（12.6 期的同一个理由）：

| 方案 | 既有断言 `"功能#10096 用户扫码登录" in brief` | 截断逻辑 | 渲染 |
|---|---|---|---|
| **一行追加**（采纳） | ✅ 子串仍在 | 按行累计，**逻辑不变** | 好 |
| 每字段另起一行 | ✅ 名字行仍在 | 按行累计，但**明细行会被单独截掉**，可能出现「有名字没明细」的半截状态 | 好，但半截态更危险 |

**回退口径（保证 12.6 的输出逐字节不变）**：

| 目标的状态 | 渲染结果 |
|---|---|
| 有结构化字段 | `—— 界面元素：…；约束条件：…；预期结果：…`（只渲染有值的项） |
| 无结构化字段、有 `description` | `—— <description>`（**12.6 原形态**） |
| 无结构化字段、无 `description` | `—— 未填写描述`（**12.6 原形态**） |
| 有结构化字段、也有 `description` | `—— <三字段>；补充：<description>`（**信息不丢**） |

> 最后一行是 12.6 期的既有断言**唯一**需要区分的分支——
> `test_ac_245_brief_renders_description` 断言的是「无结构化字段」的情形，
> 输出必须**逐字节等于** `- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号`。
> 这就是 §2.3 第 1 条「形状向后兼容」的精确含义。

**预算分档（新增第三档）**：

| 常量 | 值 | 触发条件 |
|---|---|---|
| `BASELINE_BRIEF_MAX_RATIO` | `0.4`（**不变**） | 目标既无 `description` 也无结构化字段 |
| `BASELINE_BRIEF_MAX_RATIO_WITH_DESC` | `0.25`（**不变**） | 只有 `description` |
| `BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED` | `0.2`（**新增**） | 有结构化字段 |

> 结构化字段让每行长度翻数倍，必须再降一档，否则章节正文（**模型判断的依据**）
> 被清单挤没。`0.2` 是三档里最低的，理由与 12.6 相同。
>
> 既有断言 `test_ac_245_brief_budget_drops_when_description_present` 用的
> `BaselineTarget` 只有 `description`、无结构化字段 → 仍走 0.25 档 → **不破**。

#### 3.3.2 第二遍（2b-2 按点分治）——锚点后新增三行

**裁决：目标自身的三字段各占一行；父级上下文维持 12.6 口径（名字 + `description`）。**

```
## 功能点：提交订单
## 目标描述：首页右上角扫一扫图标
## 目标界面元素：用户名输入框、密码输入框、登录按钮
## 目标约束条件：仅支持手机号
## 目标预期结果：点击登录能成功
## 所属功能：账号密码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
## 所属模块：账号模块 —— 包含登录、注册、找回密码
## 局部结论
...
```

| 规则 | 说明 |
|---|---|
| **锚点行一字不改** | `## 功能点：提交订单` 仍是那一行——既有断言 `assert "## 功能点：提交订单" in call.user` 不破 |
| **三字段为空则不出现该行** | 与 12.6 的「无描述则不出现 `## 目标描述：` 行」同构 |
| **父级不带结构化字段** | 父级的作用是**定位上下文**（这个点属于哪个功能域），不是**判断依据**。三层都带四段会让 prompt 长度翻三倍，而 `max_chars` 一超就截掉关联章节摘要——**那才是判断证据** |
| **截断复用 `MAX_DESCRIPTION_IN_PROMPT = 200`** | **不改名**（既有测试 `from app.incremental.context2b import MAX_DESCRIPTION_IN_PROMPT` 依赖这个名字）。它现在同时管三字段的截断长度，注释里说明 |

### 3.4 文档推导怎么产出三字段

**裁决：改推导模板的输出契约 + 候选表暂存 + 采纳时写入。三者一起做，缺一不可。**

| 环节 | 改动 |
|---|---|
| **模板正文** | 种子模板（`migrations/versions/0020_baseline_derive.py` 的 `SYSTEM_PROMPT`）的输出契约加三个键；**模板正文变了 → `version_no` +1**（沿用 0019 的口径） |
| **候选表** | `baseline_derive_candidates` 加同名三列——推导产出的结构化字段要有地方暂存 |
| **引擎解析** | `app/baselines/derive.py::_normalize_node` 解析三个键，逐个 clip 到 500 字（与 `description` 同规则：strip → 空串转 `None` → 截断） |
| **采纳** | `app/baselines/service.py` 的三处 adopt 分支（模块 / 功能 / 功能点）把候选的三字段写入结构表 |
| **Mock** | `app/llm/mock.py` 的 `[DERIVE_SYSTEM]` 分支返回体**加**三个字段；既有键一个不动 |

**输出契约**：

```json
{"modules":[{"name":"...","description":"...",
  "ui_elements":"...","constraints":"...","expected_results":"...",
  "functions":[{"name":"...","description":"...",
    "ui_elements":"...","constraints":"...","expected_results":"...",
    "feature_points":[{"name":"...","description":"...",
      "ui_elements":"...","constraints":"...","expected_results":"..."}]}]}]}
```

> **为什么 `description` 保留在契约里**：它现在是「补充说明」——
> 界面元素 / 约束 / 预期塞不下的信息（性能、兼容、错误文案）放这里。
> 让模型继续产出 `description`，用户就有一处自由文本可写。

### 3.5 审核快照存不存三字段

**裁决：快照存，审核树 UI 不展示。**

| 对象 | 裁决 | 理由 |
|---|---|---|
| `_collect_structure` 的三层 dict | **加三个键** | 快照是「审核通过时的完整定义」。不存 = 历史快照永久丢失三字段，用户回看快照时看到的定义不完整 |
| `list_review_tree` 的返回体 | **带三个字段** | 它从 `_collect_structure` 取，顺带就有，零成本 |
| 审核树**前端渲染** | **本期不展示** | 审核树节点标题已经挤了 4 个元素（类型 Tag + 名字 + 决策 Tag + 驳回按钮），加三段文字会挤爆；且审核抽屉**没有详情面板**（12.6 的详情面板只在编辑页） |

> **不一致点登记 Backlog**：快照存了、接口返回了、但审核 UI 看不见。
> 这是**有意的取舍**（本期先保数据完整 + 编辑页可见），不是遗漏。

### 3.6 `version_no` 与审计：改三字段算不算「内容变更」

**裁决：算。改三字段 → `version_no` +1，且三字段进审计的 before / after。**

| 场景 | 行为 |
|---|---|
| 改功能的 `constraints`（「仅支持手机号」→「支持手机号与邮箱」） | `version_no` +1 |
| 改功能的 `ui_elements` | `version_no` +1 |
| 改功能的 `description` | `version_no` +1（12.6 既有行为，不变） |
| 改功能的 `status` | `version_no` +1（既有行为，不变） |

**为什么算**：`version_no` 是「这个功能的定义改过几版」。
约束条件从「仅支持手机号」变成「支持手机号与邮箱」——**定义变了**，
版本号必须反映出来。否则 05 期比对时，模型看到的是「这功能从没改过」，
而用户明明改过约束。**版本号是比对的证据链的一部分。**

**审计**：三字段与 `description` 同等待遇——进 `before_data` / `after_data`。
审计的价值就是「改了什么」，漏掉三字段等于审计失真。

### 3.7 前端表单怎么改

**裁决：三个弹窗各加三个结构化输入框；`description` 保留但下移、label 改「补充说明」。**

```
模块名    [        ]
界面元素  [用户输入框、密码输入框、登录按钮        ]
约束条件  [仅支持手机号                             ]
预期结果  [点击登录能成功                           ]
补充说明  [其他无法归入以上三项的信息（选填）        ]
```

| 决定 | 说明 |
|---|---|
| **三个新框用 `Input.TextArea rows={2}`** | 与既有 `description` 控件一致——「界面元素」经常是顿号串起来的一长串，`Input` 一行放不下 |
| **加 `maxLength={500}`** | 既有 `description` 反而**没有** `maxLength`（后端 Pydantic 限 500，超了直接 422）。三个新框加上 `maxLength`，把超长挡在提交前。项目里有先例（`ProjectListPage.tsx:228` 的 `maxLength={500}`） |
| **placeholder 带示例** | 「如：用户名输入框、密码输入框、登录按钮」——照抄用户给的示例，降低填写门槛 |
| **`description` 的 label 改「补充说明」** | 明确它是补充而非主体。**既有 e2e 没有一条定位「描述」输入框**（已逐条核对），改 label 安全 |
| **不强制填写** | 三个新框都不加 `rules`——存量用户一个都不填也能提交 |
| **三个弹窗保持各写一份** | 现状是三份几乎逐字复制的代码（`useEffect` 回填 + `handleOk` + `<Modal>` 骨架）。本期**不重构**（重构 = 拆公共组件 = 改动面扩大 + 回归风险），但新增字段三处同步加 |

### 3.8 详情面板与树节点怎么改

**裁决：详情面板三层各加三行（`Descriptions` 的 label + 值）；树节点摘要在 `description` 为空时改用结构化字段拼接。**

```
账号密码登录
────────────────────────────────────
所属模块   账号模块
界面元素   用户名输入框、密码输入框、登录按钮
约束条件   仅支持手机号
预期结果   点击登录能成功
补充说明   包含用户名/密码/登录按钮，仅支持手机号
────────────────────────────────────
来源类型   手工添加
版本       第 1 版
标签       无变化
```

| 决定 | 说明 |
|---|---|
| **三字段各占一行（label + 值）** | 与「补充说明」并列，一眼看清三类信息各是什么 |
| **值为空则整行不显示** | 与 `source_document_id` 的既有口径一致（「查不到就不显示这一行」，不留空行让人误以为没加载出来） |
| **值用 `Typography.Text` + `whiteSpace: pre-wrap`** | 不截断——与 12.6 的 `DescriptionText` 同款 |
| **不用 `Tag` 渲染值** | Tag 适合短标签，三字段的值可能是一整句。label 用 `Descriptions` 自带的 label 样式即可 |
| **树节点摘要回退** | `description` 为空时，用「界面元素 + 约束条件」拼一段摘要——否则填了新字段的用户在树上**看不出这个节点有结构化描述** |
| **树的 DOM 结构与按钮不变** | 摘要已经在 `<Space wrap>` 里，多拼内容不改变结构。既有 e2e 只点击 `baseline-node-desc-*`、**不断言其文本** → 安全 |

### 3.9 判定逻辑不变

**裁决：一行判定逻辑都不改。**

`app/incremental/engine.py` 的 `if key not in index`（AC-79 越界丢弃）——
`index` 的 **key 集合完全不变**（还是 `(target_type, target_id)`），
只是 value 从「名字 + 描述」变成「名字 + 描述 + 三字段」。

**实现要点**：`BaselineTarget` 新增的三个字段**都带默认值且放在末尾**——
`BaselineTarget(name=..., description=...)` 这种既有构造**照常可用**，
既有断言 `index[("function", id)] == BaselineTarget(name="下单", description="仅支持手机号")`
**继续成立**。

---

## 4. 数据模型

### 4.1 结构表（三张各加三列）

```python
# app/models/baseline.py
# BaselineModule / BaselineFunction / BaselineFeaturePoint 三处同款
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

> **注释里写中文语义**——与既有列的风格一致（`comment="文档推导来源：来源文档"`）。

### 4.2 候选表（加三列）

```python
# app/models/baseline_derive.py —— BaselineDeriveCandidate
ui_elements: Mapped[str | None] = mapped_column(String(500), nullable=True)
constraints: Mapped[str | None] = mapped_column(String(500), nullable=True)
expected_results: Mapped[str | None] = mapped_column(String(500), nullable=True)
```

### 4.3 变更清单

| 表 | 变更 |
|---|---|
| `baseline_modules` | **+3 列** |
| `baseline_functions` | **+3 列** |
| `baseline_feature_points` | **+3 列** |
| `baseline_derive_candidates` | **+3 列** |
| `baseline_labels` / `baseline_revisions` / `baseline_review_items` | **无** |
| 其他所有表 | **无** |

---

## 5. 后端接口

### 5.1 结论：**六个写接口加参数，三个读接口加字段。不新增接口。**

#### 写接口（入参加三个可选字段）

| 方法 | 路径 | 入参新增 |
|---|---|---|
| POST | `/api/projects/{pid}/baselines/modules` | `ui_elements` / `constraints` / `expected_results` |
| PATCH | `/api/projects/{pid}/baselines/modules/{mid}` | 同上 |
| POST | `/api/projects/{pid}/baselines/functions` | 同上 |
| PATCH | `/api/projects/{pid}/baselines/functions/{fid}` | 同上 |
| POST | `/api/projects/{pid}/baselines/functions/{fid}/feature-points` | 同上 |
| PATCH | `/api/projects/{pid}/baselines/feature-points/{pid}` | 同上 |

**语义与 `description` 完全对齐**：

| 规则 | 说明 |
|---|---|
| 三个字段全部 `str \| None = Field(default=None, max_length=500)` | 与 `description` 同宽 |
| **不传 = 不改** | 服务层沿用 `if x is not None: entity.x = x` 的既有口径（`update_module` 等四处都是这个写法） |
| 传空串 `""` = 清空 | 与既有 `description` 的行为一致（12.6 调研确认：空串会写库，不是转 `None`） |
| 超长 = 422 | Pydantic 层拦，与 `description` 一致 |
| **不做字段白名单** | 04 期全项目无 `setattr` 循环赋值，全是显式 `if x is not None`——沿用 |
| **零新增错误码** | 既有 `404 → 409 → 403 → 400` 的校验顺序不动 |

#### 读接口（响应体加三个字段）

| 方法 | 路径 | 响应 |
|---|---|---|
| GET | `/api/projects/{pid}/baselines/modules` | `Page[ModuleOut]` **+3 字段** |
| GET | `/api/projects/{pid}/baselines/functions` | `Page[FunctionOut]` **+3 字段** |
| GET | `/api/projects/{pid}/baselines/functions/{fid}/feature-points` | `FeaturePointOut[]` **+3 字段** |
| GET | `/api/projects/{pid}/baselines/reviews/{rid}/tree` | `ReviewTreeNode` **+3 字段**（§3.5） |

> 查询是 `select(BaselineModule)` **全实体**，三列自动带出，**SQL 零改动**。

### 5.2 05 期改的是「喂给模型什么」，不是接口

05 期唯一的接口面改动：**零**。全在 `app/incremental/` 内部：

| 文件 | 改什么 |
|---|---|
| `app/incremental/context.py` | `BaselineTarget` 加三个字段；`baseline_index` 多取三列；`render_baseline_brief` 分项渲染；预算加第三档 |
| `app/incremental/context2b.py` | `build_user_prompt` 加三字段参数；三行锚点 |
| `app/incremental/second_pass.py` | `PointIndex` 的 `targets` 字段类型随之扩展（`names` 仍**不变**） |
| `app/incremental/engine.py` | **零改动**（`index` 的类型标注在 12.6 已改成 `BaselineTarget`） |

---

## 6. 前端

### 6.1 组件拆分

| 文件 | 动作 | 职责 |
|---|---|---|
| `web/src/pages/ProjectBaselineTreeDialogs.tsx` | **改** | 三个弹窗各加三个结构化输入框；`description` label 改「补充说明」并下移 |
| `web/src/pages/BaselineDetailPanel.tsx` | **改** | 三层各加三行；三字段值为空则不显示该行 |
| `web/src/pages/baselineTreeNodes.tsx` | **改** | 摘要回退：description 为空时用「界面元素 + 约束条件」 |
| `web/src/pages/ProjectBaselineTree.tsx` | **改** | 三个 submit 函数传三字段 |
| `web/src/api/index.ts` | **改** | 三个 interface + 六个 body 类型加三字段 |
| `web/src/pages/baselineMeta.ts` | **不动** | 无新常量需要 |

### 6.2 data-testid

| testid | 说明 | 阶段 |
|---|---|---|
| `baseline-detail-ui-elements` | 详情面板的「界面元素」值 | T157 |
| `baseline-detail-constraints` | 详情面板的「约束条件」值 | T157 |
| `baseline-detail-expected-results` | 详情面板的「预期结果」值 | T157 |
| `baseline-form-ui-elements` | 新增弹窗的「界面元素」输入框 | T156 |
| `baseline-form-constraints` | 新增弹窗的「约束条件」输入框 | T156 |
| `baseline-form-expected-results` | 新增弹窗的「预期结果」输入框 | T156 |

> **既有 testid 一个不动**：`baseline-detail-description`（仍渲染 `description`）、
> `baseline-node-desc-{type}-{id}`、全部操作按钮的 testid **原样保留**。
> 新增 testid **带 `baseline-form-` / `baseline-detail-` 前缀**，与既有命名一致。

---

## 7. 验收标准

### 7.1 既有测试的主动更新清单（**3 处，全在同一个语义点上**）

| # | 位置 | 现状 | 为什么过期 | 改成 |
|---|---|---|---|---|
| 1 | `tests/incremental/test_chapter_link_migration.py:50` | `assert row[0] == "0028"` | 迁移 head 前进到 `0030` | `assert row[0] == "0030"` |
| 2 | `tests/incremental/test_chapter_link_review_migration.py:156` | `assert row[0] == "0028"` | 同上 | `assert row[0] == "0030"` |
| 3 | `tests/process_baselines/test_migration.py:216` | `assert row[0] == "0028"` | 同上 | `assert row[0] == "0030"` |

> **这是本期唯一允许改的既有断言**，理由：迁移 head 前进是必然的，
> 12.6 → 12.7 每期加迁移时都是这么处理的（12.5 期就把
> `test_chapter_link_migration.py` 的 head 断言从 `0027` 改成了 `0028`）。
> **改的是「迁移到哪了」这个事实，不是业务断言。**
>
> 其余既有断言**一条不动**。

### 7.2 逐条核对：既有断言是否受影响

| 既有断言 | 是否受影响 | 原因 |
|---|---|---|
| `test_ac_245_brief_renders_description` 断言**逐字节相等** | **不破** | 该用例的 `BaselineTarget` 无结构化字段 → 走 12.6 的原形态输出 |
| `test_ac_245_brief_marks_missing_description` 逐字节相等 | **不破** | 同上（`—— 未填写描述` 是 12.6 原形态） |
| `test_ac_245_brief_accepts_plain_str_index` 逐字节相等 | **不破** | 同上 |
| `test_ac_245_brief_budget_drops_when_description_present` | **不破** | 无结构化字段 → 仍走 0.25 档 |
| `test_ac_245_index_carries_description` 断言 `== BaselineTarget(name=..., description=...)` | **不破** | 新字段带默认值且在末尾，dataclass 相等性不变 |
| `test_ac_245_first_pass_prompt_contains_description` | **不破** | 同第一、二条 |
| `test_ac_246_point_pass_prompt_contains_description_and_parents` | **不破** | 三字段为空 → 那三行不出现；锚点行与父级行原样 |
| `test_ac_246_point_pass_anchor_line_unchanged_without_context` | **不破** | 同上 |
| `test_ac_246_description_is_truncated` | **不破** | `MAX_DESCRIPTION_IN_PROMPT` 不改名、不改值 |
| `test_ac_247_out_of_baseline_still_discarded` | **不破** | key 集合不变 |
| `test_second_pass_index.py` 的 `index.names[...] == "提交订单"` | **不破** | `names` 类型不变（12.6 已用并行字段 `targets` 承载扩展信息） |
| `tests/baselines/*` 全量（15 个文件） | **不破** | 已逐条核对：**没有任何一条**断言落库的 `description` 值、也**没有任何一条**断言响应体的字段集合；快照断言只取 `name` 等既有键 |
| `tests/incremental/test_chapter_link_*_migration.py` 的列集合断言（12 列） | **不破** | 断言的是 `document_chapter_links` 表，与本期新增列的表无关 |
| 12 条基线 e2e（`test_baselines_ui.py` + `test_baseline_detail_ui.py`） | **不破** | 见下方逐条 |

**e2e 逐条核对**：

| e2e 断言 | 是否受影响 | 原因 |
|---|---|---|
| `test_baseline_detail_ui.py:89-91 / 104-106 / 112-114` 三个 `to_have_text(DESC)` **逐字** | **不破** | `baseline-detail-description` 仍渲染 `description`，语义与内容都不变 |
| `test_baseline_detail_ui.py:87 / 102 / 110` 点击 `baseline-node-desc-*` | **不破** | testid 不变；摘要回退只改文本内容，不断言文本 |
| `test_baseline_detail_ui.py:276-278` `assert "#" not in panel_text` | **不破** | 详情面板新增的三行文案是「界面元素 / 约束条件 / 预期结果」+ 用户填的内容；**代码里不含 `#`** |
| `test_baseline_detail_ui.py:277` `assert str(source_document_id) not in panel_text` | **不破** | 三行不引入 id |
| `test_baselines_ui.py:253-256` 树节点内 `.ant-tag` 计数（`has_text="变更"` == 1、`has_text="新增"` == 0） | **不破** | 详情面板不在树节点内（`fn_node` 限定树节点）；且详情面板的三字段用 `Descriptions` 的 label，**不是 `Tag`** |
| `test_baselines_ui.py:449` 等全局 `.ant-tag` 计数（`has_text="第 1 版"`） | **不破** | 三字段文案不含版本号 |
| 树节点定位 `has_text=...`（**子串**匹配） | **不破** | 摘要文本变化不影响子串匹配 |

### 7.3 AC 清单

### AC-248 三张表加三列，迁移 head 前进

**给定** 一套已部署到 `0028` 的库
**当** 执行本期迁移
**则** `baseline_modules` / `baseline_functions` / `baseline_feature_points` /
`baseline_derive_candidates` 四张表各有 `ui_elements` / `constraints` /
`expected_results` 三个可空列，**存量行的三列全为 `NULL`**（零数据迁移），
迁移 head 前进到 `0030`，且 `0029 → 0030 → 0029 → 0030` 往返干净。

### AC-249 写接口接受三字段，读接口返回三字段

**给定** 项目管理员新建一个功能，携带
`ui_elements="用户名输入框、密码输入框、登录按钮"`、
`constraints="仅支持手机号"`、`expected_results="点击登录能成功"`
**当** 读取功能列表接口
**则** 三个字段**逐字返回**；
**当** 只传 `constraints` 做局部更新
**则** 只有 `constraints` 被改写，`ui_elements` 与 `expected_results` **保持原值**（不传 = 不改）；
**当** 三字段都不传
**则** 对象不变，`version_no` **不递增**。

### AC-250 改三字段算内容变更（version_no + 审计）

**给定** 一个 `version_no=1` 的功能
**当** 把它的 `constraints` 从「仅支持手机号」改成「支持手机号与邮箱」
**则** `version_no` 变成 `2`；
**当** 查审计记录
**则** `before_data` 里有旧的 `constraints`、`after_data` 里有新的。

### AC-251 详情面板展示三字段

**给定** 一个三字段齐全的功能
**当** 在「功能基线」页点中该功能节点
**则** 详情面板出现「界面元素」「约束条件」「预期结果」三行，**各自逐字**显示对应内容，
且「补充说明」行显示 `description` 的内容。

### AC-252 缺失的三字段整行不显示

**给定** 一个只填了 `ui_elements`、另两个为空的功能
**当** 查看详情面板
**则** 只出现「界面元素」一行；**不出现**「约束条件」「预期结果」的空行。

### AC-253 表单能录入三字段

**给定** 项目管理员在「新增功能」弹窗
**当** 填入界面元素、约束条件、预期结果并保存
**则** 重新打开编辑弹窗，三个值**回填**；
**当** 打开一个存量对象（三字段全空）的编辑弹窗
**则** 三个框都是空的，**不报错**，保存后原值不变。

### AC-254 文档推导产出结构化字段

**给定** 一份需求文档与 `document_parse` 模板
**当** 跑「从文档推导基线」
**则** 产出的候选**带** `ui_elements` / `constraints` / `expected_results`；
**当** 采纳候选
**则** 结构表里的对应实体**三字段被写入**（逐字一致）。

### AC-255 05 期第一遍清单分项渲染

**给定** 一个 `constraints="仅支持手机号"` 的功能
**当** 跑增量分析第一遍
**则** 模型的 `user` prompt 的清单里，该功能行含 `约束条件：仅支持手机号`；
**当** 目标**没有**结构化字段但有 `description`
**则** 该行的形态与 12.6 **逐字节相同**（`- 功能#id 名字 —— <description>`）；
**当** 目标既无结构化字段也无 `description`
**则** 该行是 `—— 未填写描述`；
**当** 章节正文较长
**则** 章节正文**仍有空间**（清单预算降档到 0.2 后未被挤没）。

### AC-256 05 期第二遍 prompt 带三字段

**给定** 一个三字段齐全的功能点
**当** 跑增量分析第二遍
**则** 模型的 `user` prompt 含 `## 目标界面元素：` / `## 目标约束条件：` /
`## 目标预期结果：` 三行；
**当** 目标没有三字段
**则** 这三行**不出现**；
**当** 无论有没有三字段
**则** 锚点行 `## 功能点：<name>` **一字不变**。

### AC-257 判定逻辑不变 + 零回归

**给定** 模型返回了一个不在基线索引里的 `target_id`
**当** 跑增量分析
**则** 该结论**仍被 AC-79 的越界丢弃规则丢弃**（错误码 `INCREMENTAL_TARGET_OUT_OF_BASELINE`），
与改造前完全一致。
且全量 pytest **≥ 1586 passed**、e2e **≥ 79 passed**、
`npm run build` 通过、`npm run lint` **0 errors**；
`app/baselines/service.py` 的**既有判定逻辑与错误码**零改动；
除 §7.1 的 3 处迁移 head 断言外，**既有测试零改动**。

---

## 8. 非功能

| 维度 | 要求 |
|---|---|
| 性能 | 三列可空、无索引；列表查询是全实体 `select`，**零额外查询**；前端详情面板**零新增请求** |
| 兼容性 | 浏览器：Chrome / Edge 最新两个大版本；表单新增两个框后弹窗变高——**弹窗已有滚动**（antd `Modal` 默认），不新增依赖 |
| 可访问性 | 三字段用 `Descriptions`（语义化表格）；表单 label 与既有字段对齐 |
| 提示语 | 全部中文；三个 label 固定为「界面元素」「约束条件」「预期结果」；`description` 的 label 改「补充说明」 |
| 不引入新依赖 | `web/package.json` 不动 |
| 迁移安全 | 12 次 `op.add_column`（可空、无 `server_default`、无 CHECK、无 NOT NULL 收紧）——**不进 0028 踩过的「MySQL 非事务 DDL 半成品」坑** |

---

## 9. 依赖与影响

### 9.1 上游 schema 改动声明

**本期有表结构改动**：四张表各加三列，共 12 列，全部可空。
迁移 head 从 `0028` 前进到 `0030`（`0029` 表结构 / `0030` 推导模板升级）。

### 9.2 影响清单

| 位置 | 改动 | 任务 |
|---|---|---|
| `migrations/versions/0029_structured_description.py` | **新建**：四张表各加三列 | T151 |
| `migrations/versions/0030_derive_structured_template.py` | **新建**：推导模板输出契约升级 + `version_no` +1 | T151 |
| `app/models/baseline.py` | 改：三个模型各加三列 | T151 |
| `app/models/baseline_derive.py` | 改：候选模型加三列 | T151 |
| `app/baselines/schemas.py` | 改：六个写模型 + 四个读模型 + `ReviewTreeNode` 加三字段 | T152 |
| `app/baselines/service.py` | 改：六个 create/update 收三字段、写库、`version_no` 判定、审计、快照 `_collect_structure`、三处 adopt | T152 / T153 |
| `app/baselines/router.py` | 改：六个写接口传参 + 六个读接口回填三字段 | T152 |
| `app/baselines/derive.py` | 改：`_normalize_node` 解析三字段 | T153 |
| `app/llm/mock.py` | 改：`[DERIVE_SYSTEM]` 分支返回体加三字段 | T153 |
| `app/incremental/context.py` | 改：`BaselineTarget` 加三字段、索引多取三列、分项渲染、预算第三档 | T154 |
| `app/incremental/context2b.py` | 改：第二遍三行锚点 | T155 |
| `app/incremental/second_pass.py` | 改：`PointIndex.targets` 随类型扩展（`names` 不变） | T155 |
| `web/src/api/index.ts` | 改：三个 interface + 六个 body 类型 | T156 |
| `web/src/pages/ProjectBaselineTreeDialogs.tsx` | 改：三个弹窗各加三个输入框 | T156 |
| `web/src/pages/ProjectBaselineTree.tsx` | 改：三个 submit 传三字段 | T156 |
| `web/src/pages/BaselineDetailPanel.tsx` | 改：三层各加三行 | T157 |
| `web/src/pages/baselineTreeNodes.tsx` | 改：摘要回退 | T157 |
| `tests/baselines/test_structured_description.py` | **新建**：表结构 / 写读接口 / version_no / 审计 / 快照 | T158 |
| `tests/baselines/test_derive_structured.py` | **新建**：推导三字段 | T158 |
| `tests/incremental/test_structured_prompt.py` | **新建**：两遍 prompt 的三字段 | T158 |
| `tests/e2e/test_baseline_structured_ui.py` | **新建**：表单录入 + 详情展示 | T158 |
| `app/llm/`（除 mock 的 derive 分支） | **零改动** | — |
| `app/models/`（除上述两个文件） | **零改动** | — |
| `web/src/pages/baselineMeta.ts` | **零改动** | — |

---

## 10. 风险与规避

| 风险 | 影响 | 规避 |
|---|---|---|
| **表变宽**（每行多约 6KB 上限） | 大项目下存储变大 | 实际写入量是项目级（不是日志级）；三列可空、未填不占空间（MySQL 可空列的 NULL 只占 1 字节标记） |
| **存量数据看着"没升级"** | 用户以为三字段生效了 | 三字段为空的行在详情面板**整行不显示**，用户看到的就是「只有补充说明」——诚实。prompt 侧自动退回 `description`，**能力不降级** |
| **候选表三列与结构表三列不同步** | 采纳后丢失 | 采纳是「候选三字段 → 结构表三字段」的直写，两边同名列同宽度（500），一一对应 |
| **prompt 变长导致章节正文被挤没** | 模型拿不到判断依据 | 预算加第三档 `0.2`（§3.3.1）；`test_ac_255` 断言「章节正文仍有空间」 |
| **第二遍 prompt 变长截掉关联章节摘要** | 证据丢失 | 三字段截断到 `MAX_DESCRIPTION_IN_PROMPT=200`；**父级不带三字段**（§3.3.2） |
| **既有 e2e 的 `#` / id 排除断言破** | e2e 红 | 详情面板新增内容不含 `#` 与 id（§7.2 已逐条核对） |
| **`version_no` 语义漂移** | 比对证据链失真 | 改三字段**算**内容变更 +1（§3.6），并进审计 |
| **改迁移 head 断言被当成"改既有测试"** | 违反红线 | §7.1 明确：**3 处，全是「迁移到哪了」这个事实**，与 12.5 期的先例一致 |
| **三个弹窗各写一份，新增字段漏改一处** | 某个弹窗没有新字段 | T156 的验收清单**逐个弹窗**核对三个 testid |

---

## 11. 后续期（明确不在本期）

| 能力 | 说明 |
|---|---|
| **大模型把存量 `description` 解析回填三字段** | §1.3 已论证：模型编造风险 > 收益。替代路径：编辑弹窗内「从描述生成结构化字段」按钮（人工触发、可确认） |
| **审核树展示三字段** | §3.5：快照存了、接口返回了，但审核抽屉本期不渲染。审核抽屉需要详情面板（12.6 的详情面板只在编辑页） |
| **07 / 10 期同类问题** | 07 期 `render_target_brief`、10 期 `_render_linkable_targets` 也只给名字 |
| **描述全文检索** | 12.6 已登记：关键词只搜功能名，不搜描述，也不搜三字段 |
| **三字段的富文本 / 标签化编辑** | 本期是三个纯文本框，界面元素用顿号串 |
| **拆 `ProjectBaselineTree.tsx`（579+ 行）/ `ProjectBaselineTreeDialogs.tsx`（672 行）** | 都超 400 行阈值，本期只做加法不重构 |
| **10 期流程基线的场景也结构化** | 10 期已有「前置条件 / 操作步骤 / 预期结果」，粒度已够 |
