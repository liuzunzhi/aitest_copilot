# 16 期 · 基线优先的体验纠错与推导归并（plan）

> **spec**：`specs/16-baseline-first-ux-and-derivation/spec.md`
> **方案稿**：`.trae/documents/16-baseline-first-ux-and-derivation.md`（已拍板，REV-1 ~ REV-11）
> **任务号**：**T272 ~ T282**（连续整数）· **AC**：**AC-459 ~ AC-482** · **迁移**：**新增 `0042`**（head → `0042`；**零新列 / 零新表**）

---

## 1. 用户点名的问题 · 逐条正面回答

> 用户在 15.6 期收官后试用真实文档（Matrix系统需求变更说明书V1.1.docx），提出 4 组 13 条问题。
> 本节**逐条正面回答**——「结论是什么、为什么、本期做不做」。

### 1.1 问题 1：新增实体「所属模块」（4 条）

**用户原话**：
> 1.1 「文件分享」是文档原文的词——AI 推导出「文件共享(将新建)」——细节不对。
> 1.2 我之前预想推导出来的是「文件分享(AI推导)」，点击下方采纳并接入基线之后，基线管理界面会新增 文件分享 的模块。
> 1.3 我之前预想，AI 推导出模块名称后，所属模块 默认填上推导出来的模块名称，现在不是，现在实现是下拉框中新增了「文件共享(将新建)」的选项。
> 1.4 目前之后文件分享的几个接口有「文件共享(将新建)」的下拉选项，下面一下文件分享的功能点，都没有这个选项。

**回答**：

| 条 | 结论 | 本期处理 |
|---|---|---|
| **1.1** | **根因**：后端下发的 `parent_module_name` 是**干净名**「文件共享」；**「（将新建）」是前端拼的 option label**（[MatchNewDraftPanel.tsx:185-188](file:///d:/aitest_copilot/web/src/pages/MatchNewDraftPanel.tsx#L185-L188)、[MatchDraftAdoptModal.tsx:78-85](file:///d:/aitest_copilot/web/src/pages/MatchDraftAdoptModal.tsx#L78-L85)），antd `Select` 选中后**显示 label** → 用户看到带括号的名字 | ✅ **S2**：label 改成**干净名**，「新建」用**独立 `Tag`** 表达 |
| **1.2** | **后半段已实现**：采纳走 `_resolve_or_create_module`（[new_drafts.py:342-399](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L342-L399)）→ **同名复用 / 不存在自动新建**。**「AI 推导」的标记也已存在**（`module_name_source='ai_suggested'` → 采纳弹窗的灰字） | ✅ **S2**：把「AI 推导」从**灰字**升级为**独立 Tag**（与「新建」并列），名字本身保持干净 |
| **1.3** | **根因**：**行内下拉只改前端 state、不落库**（[MatchNewDraftPanel.tsx:374-380](file:///d:/aitest_copilot/web/src/pages/MatchNewDraftPanel.tsx#L374-L380) 的 `value` 只取 `parents[row.id]`）；**只有采纳弹窗**才预填并落库（[MatchDraftAdoptModal.tsx:158-167](file:///d:/aitest_copilot/web/src/pages/MatchDraftAdoptModal.tsx#L158-L167)） | ✅ **S2**：**行内下拉也预填** AI 建议名（行内只改 state，**落库仍只走弹窗**——15.6 期 D15 的口径不动） |
| **1.4** | **根因**：AI 推导的模块名**只来自语义补全侧**，而语义补全**只对「接口路径 / 表格行」触发**（[match_semantic.py:269-286](file:///d:/aitest_copilot/app/incremental/match_semantic.py#L269-L286) 的 `should_complete`）。**真实数据佐证**：analysis 13387 的 11 条草稿里**只有 2 条**有 `parent_module_name`（`ai_suggested`），**且恰是 `/file/share/create` 与 `/file/share/list` 两条接口路径行**；其余 9 条为 `NULL` | ⚠️ **本期不做触发放宽**（N1）——放宽 = **模型调用量翻倍**，性价比最低。**改用 S2 的呈现层方案**：功能点层让用户能直接输入模块名（**已是现状**），只是不再假装有 AI 建议 |

### 1.2 问题 2：未命中与丢弃 Tab（5 条）

**用户原话**：
> 2.1 预期应该匹配到 实体匹配结果 界面，但是实际都没有匹配到，实际都匹配到了 未命中与丢弃 tab界面。
> 2.2 未命中与丢弃 tab界面 丢弃码 被判目标 这2个字段都是用户看不懂的。
> 2.3 目标名这一列，内容显示不全。
> 2.4 原因 这一列，内容多，导致这一列被拉的很长，整体表格很不好看。
> 2.5 表格上方显示本轮丢弃 135 条，表格被拉的很长，又没有分页显示。

**回答**：

| 条 | 结论 | 本期处理 |
|---|---|---|
| **2.1** | **根因（真实数据实测）**：**匹配模板的输出契约只有 5 个键**（[0037 迁移:147-154](file:///d:/aitest_copilot/migrations/versions/0037_incremental_match_results.py#L147-L154)），**无 `matched_target_id`** → 模型判 `modify` / `depend` 时**契约没要求它指名目标** → [matcher.py:405-415](file:///d:/aitest_copilot/app/incremental/matcher.py#L405-L415) 的越界校验整条丢弃。**实测（analysis 13388）**：13 条越界丢弃的 `target_id` / `target_type` **全为 `None`** → 模型**压根没给 id**。**旁证**：候选里有 **8 个登录相关实体**全都没被剔除 → **模型手里有答案，只是没人问它要 id** | ✅ **S5**（契约补两键）+ **S6'**（实体名短名化，让模型判得准）。**两者叠加才闭环** |
| **2.2** | **根因**：不只是「码值难懂」——**「候选剔除」与「实体丢弃」混在同一个列表里报**。实测 135 条里 **122 条是正常过滤**（候选没进给模型看的清单，**无后果**），**只有 13 条是真失败**（结果丢失）。用户看到「135 条」→ 以为 135 个功能没匹配上 | ✅ **S4 / D15**：后端**拆两个列表**（`match_discarded` / `match_filtered`，各带计数）；前端默认只显示真失败，候选剔除**折叠成汇总**；机器码**前端映射成中文**（后端码值逐字不变）；目标名**读侧补名** |
| **2.3** | **根因（两层）**：**① 数据层**——`entity_name` **本身就是整段正文**（实测字符数 48~61、字节数最多 183）；**② 呈现层**——`ellipsis` + `maxWidth:220` **未配 `Tooltip`** | ✅ **S6'**（数据层：短名 ≤ 20 字）+ **S4**（呈现层：省略 + 悬浮看全） |
| **2.4** | **根因（两层）**：**① 数据层**——同 2.3；**② 呈现层**——「原因」列**无 `width` / 无 `ellipsis` / 无 `maxWidth`** → antd `table-layout: auto` 下按内容撑开 | ✅ **S6'** + **S4**（单行省略 + `Tooltip` / `Popover`，复用 `MatchEntityTable.tsx:139-165` 的 `ReasonCell`） |
| **2.5** | **根因**：`pagination={false}`；后端**无分页**（Tab ③ 复用 `GET /analyses/{id}`）。**额外发现**：analysis 13387 计数 **268 > 200**（后端 `MAX_DISCARDED_DETAILS` 封顶）且 `truncated=True` → **提示条显示 268 条而表格只有 200 行** | ✅ **S4**：**前端分页**（后端已封顶 200 条，**不需要新端点**）+ **计数与行数一致**（AC-476） |

### 1.3 问题 3：工作区布局（1 条）

**用户原话**：
> 3. 整体界面，最左侧导航栏，我觉得在经入项目之后可以隐藏掉，最上方加上返回按钮，点击返回按钮，返回到 我的项目 界面，此时最左侧导航栏显示出来。这样可以为工作区域更多的空间。

**回答**：

| 结论 | 本期处理 |
|---|---|
| **根因**：`web/src/layout/AppLayout.tsx:59-64` 的 Sider **固定 200px、无折叠态**；「进入项目」在代码层面 = `location.pathname` 匹配 `/projects/:id`（路由表 `web/src/App.tsx:19-32`）。**没有任何项目级 Layout**——`AppLayout` 是所有已登录页面的共同父级 | ✅ **S3**：**按路由派生**隐藏 Sider（**零新增全局状态**）+ 顶部【返回我的项目】按钮（`ProjectDetailPage.tsx` 的 `Title` 左侧） |

### 1.4 问题 4：文档推导的模块归并（1 条）

**用户原话**：
> 4. 基线管理界面，从文档推导 后，登录模块 分成了3个模块：登录功能模块/登录功能界面/登录 3个模块，实际这3个模块应该都是登录模块，我自己改了几版提示词，都没有改成功。

**回答**：

| 结论 | 本期处理 |
|---|---|
| **根因**：`app/baselines/derive.py:324`（模块键）与 `:344`（功能键）**精确同名**才合并；模板规则 3「名称用文档里的原词，不要改写」（[0030 迁移:83](file:///d:/aitest_copilot/migrations/versions/0030_derive_structured_template.py#L83)）**反向鼓励**模型照抄章节标题。**用户改提示词没成功，是因为缺口在「合并键」这一层——提示词只能影响模型产出，影响不了后端的精确同名合并**。**实物证据**：基线里已存在「登录」「登录功能模块」「登录功能界面」**三个模块** | ✅ **S1**：**后端归一化（兜底）+ 模板双向约束（降噪）**。判定依据 = **剥类型后缀 + 同前缀归并**（**纯函数、可单测、零额外模型调用、结果确定**） |

---

## 2. 技术方案

### 2.1 S6'：实体抽取质量（短名化）

**问题**：`entity_name` 是整段正文（字符数 48~61），既是表格撑爆的根因，也是模型判不准的根因。

**方案 A（否决）**：只改抽取模板，让模型少抽整段正文。
→ **否决理由**：**实体抽取是后端确定性规则**（`match_context.extract_entities` **逐行**抽），**模型只在匹配阶段看清单**——改模板改不动抽取。**这正是问题 4「改提示词没成功」的教训。**

**方案 B（采纳）**：**后端抽取后处理兜底纯函数** + 模板口径辅助。
- **主战场**：后端纯函数（**确定性、可单测、幂等**）；
- **模板口径**：只是「让模型对候选清单里的实体有正确预期」的**辅助**。

**短名的抽法（关键决策）**：

| 方案 | 做法 | 实测结果 | 结论 |
|---|---|---|---|
| **B1「首句截断 N 字」** | 取第一个句号前的前 N 个字 | 「变更后」「强制HTTPS需要在部署侧配置证书与跳转规则」→ **无意义** | ❌ |
| **B2「句号前的小标题」**（采纳） | 取**第一个句号前**的那 2~4 个字 | 「登录失败」「扫码登录」「会话管理」「上传侧校验」→ **全是功能名** | ✅ |
| **B3「表格行取首列」** | 表格行取第一列 | 「/login」「/qrlogin」→ **接口路径**（本就是好名字） | ✅（并入 B2 的实现） |

**实现要点**：
1. **只做「整段后缀」剥离**（同 D2 的口径）；
2. **可用性判据**：抽出的短名必须**含动词或业务名词**，否则**不采纳**（回退原名）；
3. **「变更前」「变更后」在抽取阶段过滤**（`LIST_INTRO` 类的近亲）——**不是短名化能解决的**；
4. **抽不出不猜**：保留原名 + **标记「未收敛」**；
5. **信息不丢**：整段正文 → `context_text`（既有 MEDIUMTEXT 载体）+ `excerpt`。

> **T272 实跑后的事实修正**（2026-12-22，纯函数层已落地）：
>
> | 原表述 | 落地口径 |
> |---|---|
> | 「含动词或业务名词」 | **业务词表**（`SHORT_NAME_BUSINESS_WORDS`，79 个词）命中 **或** 本身是**接口路径形态**（`/login`）→ 才采纳 |
> | 「句号」 | **只按中文句号「。」切**——正文里的 ASCII 句点（「6.1」「sessionID」）**不是**句号 |
> | 「变更前/变更后 在抽取阶段过滤」 | **T272 纯函数层就先不采纳**（业务词表不命中 → 返回 `None`）；抽取阶段过滤在 **T273** 接入时一并做 |
> | 短名长度 | **2 ~ 20 字**（`SHORT_NAME_MIN_LENGTH` / `SHORT_NAME_MAX_LENGTH`），与 AC-474 的 `CHAR_LENGTH <= 20` 对齐 |

### 2.2 S5：匹配模板契约补 id

**方案 A（否决）**：只改代码里的 `OUTPUT_REQUIREMENT`。
→ **否决理由**：模板正文在**表里**（运行时从 `prompt_templates` 读），改代码常量**改不动运行时行为**；且两处会漂移。

**方案 B（采纳）**：**改 `prompt_templates` 表正文**（升 `version_no` 2 → 3）+ **`OUTPUT_REQUIREMENT` 同步补键**。

**两处同构（防漂移）**：

| 位置 | 作用 | 谁改 |
|---|---|---|
| `prompt_templates.system_prompt` | **System**：给模型规则 | **T274**（**由迁移 `0042` 承载**） |
| `app/incremental/match_prompt.py` 的 `OUTPUT_REQUIREMENT` | **user prompt 末尾段**：重复一遍提高服从度（`match_prompt.py:94-96` 注释说明这是刻意为之） | **T275**（同批） |

→ **新增一条「两处同构」的钉子用例**：断言两处的键集合一致（**当前没有任何用例钉这一致性** → **必须新增**）。

**实施代价（15.6 期 T269 的教训 → 本期改用迁移承载）**：
1. **改迁移文件不会自动改库**（`0041` 已跑过）→ 15.6 期 T269 因此**手工同步了五库**；
   **本期改用新增 `0042`** → **迁移自己保证**新库与老库一致（AC-482），**不手工同步库**；
2. **迁移文件是历史快照，不许 import 别的迁移** → `0042` 里**逐字抄一份**新正文；
3. **`0037` / `0040` / `0041` 零改动** → 逐字锚点用例**分两类**：钉历史迁移常量一致性的**仍绿**，
   只改与「当前库状态」绑定的那几条；
4. **`0042` 的降级必须还原到 V2**（不是 V1）——否则 `0040` 的降级护栏会抛错，**迁移往返过不了**。

> ⚠️ **为什么不能靠改 `0040` / `0041` 承载新正文**：
> `0040` 的**升版护栏**（正文既不是 V1 也不是 V2 → 抛错）与**降级护栏**（`version_no != 2` → 抛错）
> 在正文升到 V3 后**都不成立** → **`0041 → 0040` 的降级链直接断** → `alembic downgrade` 跑不动。
> 且 `0041` 里**本来就没有**匹配模板的正文副本（它只有**语义补全**模板的）。
> → **必须新增 `0042`**（spec §4.0）。

### 2.3 S1：文档推导归并

**方案 A（否决）**：只改模板（说「同一概念用同一个名字」）。
→ **否决理由**：**用户已经证明这条路失败**；模板里**没有**任何一条给出可执行的归并判据，且规则 3 与归并诉求**方向相反**；**只靠模型遵守 = 把正确性押在概率上**。

**方案 B（采纳）**：**模板约束 + 后端归一化兜底**。
- **模板**：「模块 / 功能名用**业务概念名**，不要照抄章节标题」；
- **后端**：`_MergedTree` 的**模块键 + 功能键**改归一化（**确定性**）。

**归并判据（三层，保守优先）**：

```
第 1 层  剥「类型后缀」后核心名相同 → 合并
        「登录功能模块」/「登录功能界面」/「登录」 → 「登录」
第 2 层  核心名相同但一个是另一个的前缀 / 超集 → 合并到较短者
        「文件分享」 vs 「文件分享功能」 → 「文件分享」
第 3 层  以上都不满足 → **不合并**（宁可漏合，不可错合）
```

**类型后缀词表**：`功能模块 / 功能界面 / 功能 / 模块 / 界面 / 页面 / 系统 / 管理 / 平台`
**剥离规则**：**只做「完全等于后缀」的剥离**，**不做「包含即剥」**（「系统设置」**不以**「系统」结尾 → 不动）。

> **T276 落地（事实修正，2026-12-23）**：实现为 `normalize_name(name)` = 循环剥末尾后缀取核心名
> （词表 `TYPE_SUFFIXES`，长的在前；剥完为空不剥）。**第 2 层的代表样例「文件分享」vs「文件分享功能」
> 已由第 1 层剥「功能」覆盖；不另做「任意前缀即合并」**（「登录」vs「登录日志」会误合）——
> 口径与偏差见 spec §3.1 注记 / tasks.md §6.2 偏差 10。

**为什么在「候选生成阶段」归并**（而不是采纳阶段）：
采纳阶段的「复用已有模块」是**按精确 id / 精确同名**的（`service.py:3090-3122`），**没有相似度概念**——
在那一层做归并要么改采纳语义（`reuse` 要支持「合并到哪个」，**需要新端点 = N7 本期不做**），要么改表结构。
**在候选阶段归并，是唯一不改写路径、不改表结构的落点。**

### 2.4 S4：丢弃面板 + 两类分离

**方案 A（否决）**：前端按 code 前缀过滤。
→ **否决理由**：`stats` 里**只有 `match_discarded_count` 一个总数**（`matcher.py:502`），**前端无法把 135 拆成 122 + 13** → 要么提示条继续骗人，要么后端加分类计数（**那就已经是方案 B 了**）。

**方案 B（采纳）**：**后端拆两个列表 + 前端默认只显真失败**。
- `stats` 是 JSON 列，**加法式扩展**（加两个键，不动既有键名）；
- 前端：真失败**默认列出**，候选剔除**折叠成一条汇总**。

**分页**：**前端分页**（后端 `MAX_DISCARDED_DETAILS = 200` 已封顶 → 前端拿到的**最多 200 条**）→ **不需要新端点**。

**「原因」列**：**单行省略 + `Tooltip` / `Popover` 看全文**——**复用** `MatchEntityTable.tsx:139-165` 的 `ReasonCell` 既有写法（**不新造一套**）。

### 2.5 S2：新增实体「所属模块」呈现

**方案 A（否决）**：沿用现状，只把「（将新建）」改成「（AI 推导）」。
→ **否决理由**：仍是「名字 + 括号」的形态，与用户 1.2 的期望（「文件分享(AI推导)」= **名字干净 + 来源独立**）不符。

**方案 B（采纳）**：**label = 干净名**，「新建」与「AI 推导」用**独立 `Tag`** 承载。
> antd `Select` 的 `options[].label` **接受 ReactNode** → **可以放 `Tag`**。

**预填位置（D7）**：**采纳弹窗预填（保持现状）+ 行内下拉也预填**。
**行内只改前端 state，落库仍只走弹窗**——15.6 期 D15 的既定口径**不动**。

### 2.6 S3：工作区布局

**方案 A（否决）**：新增 Context 存显隐状态。
→ **否决理由**：`AppLayout` 已持有 `useLocation()`，且它是**所有**业务路由的父级 → **按路由派生即可**，**零新增全局状态**（无 Zustand / Redux 依赖）。

**方案 B（采纳）**：`location.pathname` 匹配 `/projects/:id` → 隐藏 Sider。
**返回按钮**：`ProjectDetailPage.tsx:175-179` 的 `Title` 左侧（**离内容最近**）。

### 2.7 变异测试计划

| # | 变异点 | 期望变红 | 对应 AC |
|---|---|---|---|
| M1 | 短名抽取改成「首句截断 N 字」 | AC-479 红 | AC-479 |
| M2 | 短名抽取改成「抽不出就猜一个」 | AC-475 红 | AC-475 |
| M3 | 归一化改成「包含即剥后缀」 | AC-460 红 | AC-460 |
| M4 | 归一化去掉幂等保护 | AC-461 红 | AC-461 |
| M5 | `_stats` 不拆两类（两类混在一个列表） | AC-477 红 | AC-477 |
| M6 | 模板契约去掉 `matched_target_id` | AC-471 红 | AC-471 |
| M7 | `OUTPUT_REQUIREMENT` 与模板正文**不同步**（只改一处） | 防漂移钉子红 | AC-471 |
| M8 | 前端 option label 退回「（将新建）」 | AC-462 红 | AC-462 |

> **变异纪律**（`specs/验证约定.md` §3.7 铁律九 / 十）：
> 变异必须**改变可观测行为**；**造数要造出那条路径**；**断言要能区分两种行为**；
> 变异跑完**还原范围 = 变异触及的一切**（含库）。

> **收官事实修正（2026-12-24）**：计划 8 个变异点（M1 ~ M8）**全部实跑且真红**；
> 实施中按各 Task 的变异清单**扩展为 37 处**（均「改坏 → 指定用例红 → 还原文件（迁移类同时重跑 `upgrade head` 还原库）」）：
>
> | Task | 变异（均为实跑捕获） | 处数 |
> |---|---|---|
> | T272 | M1 不按句号切、整串截 20 字（12 红）· M2 三处判据都猜一个（7 红） | 2 |
> | T273 | A 关闭接入（4 红）· B 抽不出截前 20 字猜（1 红） | 2 |
> | T274 | M1 去 `matched_target_id`（3 红）· M2 降级到 V1（5 红）· M3 去幂等（2 红）· M4 改 `0040`（4 红）· M5 推导丢【模块归属规则】（5 红）· M6 推导退回人工改动报错（1 红）；口径变更后 M1~M4 重跑复核 | 6 |
> | T275 | M7a 只改 `OUTPUT_REQUIREMENT`（3 红）· M7b 只改模板 V3（1 红） | 2 |
> | T276 | M3 包含即剥（2 红）· M4 去幂等保护（2 红） | 2 |
> | T277 | A 模块键退回精确同名（4 红）· B 功能键退回（1 红）· C 模块名取原名（1 红）· D 功能点也归一化（1 红） | 4 |
> | T278 | M5a 不拆两类（4 红）· M5b 反向串味（3 红）· M5c 只补旧链路（1 红）· M5d 截断标记用错列表（1 红） | 4 |
> | T279 | MA 主表混入候选剔除（1 红）· MB 丢弃码退回原码（2 红）· MC 主表去分页（1 红）· MD 原因列去省略样式（1 红）· ME 判定结果退回裸 id（1 红） | 5 |
> | T280 | MA option label 拼回「（将新建）」（3 红）· MB 不渲染 Tag（3 红）· MC 行内不预填（1 红）· MD 预填锁死（1 红）· ME feature_point disabled 放开（1 红）· MF 弹窗不挂 `aiTestId`（1 红） | 6 |
> | T281 | MA 正则写宽（1 红）· MB `inProject=false`（1 红）· MC 返回按钮空实现（1 红）· MD 前缀判断（2 红） | 4 |
> | **合计** | | **37** |

---

## 3. 文件清单与改动量

| # | 文件 | 动作 | 属于 S | 说明 |
|---|---|---|---|---|
| 1 | `app/incremental/match_context.py` | 改 | S6' | 加短名抽取纯函数 + 接入 `extract_entities` |
| 2 | `app/incremental/match_prompt.py` | 改 | S5 | `OUTPUT_REQUIREMENT` 补两个键 |
| 3 | `app/baselines/derive.py` | 改 | S1 | 加归一化纯函数 + 模块键 / 功能键改用它 |
| 4 | `app/incremental/matcher.py` | 改 | S4 | `_stats` 拆两类（**护栏判定逻辑零改动**） |
| 5 | `app/incremental/service.py` | 改 | S4 | `_with_discarded_names` 顺带补新链路目标名 |
| 6 | `migrations/versions/0042_match_template_v3.py` | **新建** | S5 / S6' / S1 | **新增迁移 `0042`**：匹配模板正文升 V3（+2 键）+ 抽取口径段追加；推导模板追加「按业务概念命名」段。**downgrade 还原到 V2**（不是 V1）。**`0037` / `0040` / `0041` 零改动**（C6） |
| 7 | `web/src/pages/MatchDiscardedPanel.tsx` | 改 | S4 | 两类分离 + 中文码 + 分页 + 原因列 |
| 8 | `web/src/pages/MatchNewDraftPanel.tsx` | 改 | S2 | 干净名 + Tag + 行内预填 |
| 9 | `web/src/pages/MatchDraftAdoptModal.tsx` | 改 | S2 | 干净名 + Tag |
| 10 | `web/src/layout/AppLayout.tsx` | 改 | S3 | 按路由派生隐藏 Sider |
| 11 | `web/src/pages/ProjectDetailPage.tsx` | 改 | S3 | 返回按钮 |
| 12 | `web/src/api/index.ts` | 可能改 | S4 | 若 `stats` 的新键需要类型（**先核实再定**） |
| 13 | `tests/incremental/test_match_context.py` | **新建** | S6' | 短名抽取用例（**该文件当前不存在**） |
| 14 | `tests/incremental/test_match_prompt_alignment.py` | 改 | S5 | **逐字锚点同步**（§7.1；**注意只有与「当前库状态」绑定的那几条要改**） |
| 15 | `tests/incremental/test_match_prompt.py` | 改 | S5 | 键集合断言同步 + **新增「两处同构」钉子**（当前**没有**用例钉 `OUTPUT_REQUIREMENT` ↔ 模板正文的一致性） |
| 16 | `tests/incremental/test_match_discarded_stats.py` | 改 | S4 | 两类分离断言 |
| 17 | `tests/baselines/test_derive.py` | 改 | S1 | 归一化用例 |
| 18 | `tests/migrations/test_0042_match_template_v3.py` | **新建** | S5 | `0042` 的升版 / 降级 / 幂等 / 往返用例 |
| 19 | `tests/e2e/test_match_discard_split_ui.py` | **新建** | S4 | 两类分离 e2e |
| 20 | `tests/e2e/test_match_module_present_ui.py` | **新建** | S2 | 干净名 + 预填 e2e |
| 21 | `tests/e2e/test_workspace_layout_ui.py` | **新建** | S3 | 布局 e2e |

**新增依赖**：**零**（S3 的返回按钮用 `@ant-design/icons` 已有图标，N12）。

---

## 4. 红线（零改动清单）

| # | 红线 | 怎么验 |
|---|---|---|
| **Z1** | **零新列 / 零新表** | `git diff --stat app/models/` 为空；`git diff migrations/versions/0042_*.py` **只应出现 `prompt_templates` 的 UPDATE**，**无 `op.add_column` / `op.create_table` / `op.drop_column`** |
| **Z2** | **历史迁移零改动**（C6） | `git diff migrations/versions/0037_* migrations/versions/0040_* migrations/versions/0041_*` **必须为空**；只有 `0042_*.py` 是**新建** |
| **Z3** | **迁移 head = `0042`** | `alembic heads` 输出 `0042 (head)`；`0042` 的 `down_revision == "0041"` |
| **Z4** | **`0042` 的降级还原到 V2（不是 V1）** | 往返验证：降级后 `version_no == 2` 且正文 == `0040` 的 V2 常量（**不是 V1**——V2 含 15.5 期的抽取口径段）；再升级后正文 == V3（AC-480） |
| **Z5** | **护栏三张词表与判定顺序逐字不变** | `git diff -U0 app/incremental/matcher.py` 的删除行**只有 `_stats` 的分组**，**无词表 / `evaluate_entity` 改动**；断言 `OPS_SIDE_KEYWORDS` / `ENTRY_KEYWORDS` / `CONSTRAINT_KEYWORDS` 字面量未变 |
| **Z6** | **丢弃码后端值逐字不变** | 断言 `matcher.py` 的 `MATCH_*` 枚举字面量未变 |
| **Z7** | **旧链路 `stats["discarded"]` 逐字不变** | `git diff -U0 app/incremental/` 的**删除行**里**无 `discarded` 相关逻辑**；既有 `test_...discarded...` 用例零改动通过 |
| **Z8** | **`[MATCH_SYSTEM]` 前缀一字不动** | 断言模板正文首行仍以 `[MATCH_SYSTEM]` 开头（`app/llm/mock.py` 按 `startswith` 分流，改前缀 Mock 分流不到 → 全部结果被护栏丢弃） |
| **Z9** | **不物理删除任何行** | `git diff` 扫 `delete(` / `.delete()` |
| **Z10** | **零新增端点** | `git diff app/**/router.py` 为空；`scripts/check_frontend_contract.py` 的 `EXPECTED_ENDPOINTS` 保持 **20** |
| **Z11** | **不改 `app/common/errors.py`** | `git diff app/common/errors.py` 为空 |
| **Z12** | **不改 `app/baselines/new_drafts.py` 写路径** | `git diff app/baselines/new_drafts.py` 为空 |
| **Z13** | **不改 `app/baselines/derive.py` 的写路径与表结构** | 只改 `_MergedTree` 的**合并键**与新增纯函数；**不碰 `run_derive` 的调模型循环** |
| **Z14** | **既有 testid 不改名** | `git diff -U0 web/src/pages/Match*.tsx \| Select-String "data-testid"` 只应出现新增行 |
| **Z15** | **单任务改动文件数 ≤ 5** | 逐提交 `git diff --stat` |
| **Z16** | **不新增 npm 依赖** | `git diff web/package.json` 为空 |
| **Z17** | **顶层 Tab 仍是 8 个** | e2e 断言 `page.get_by_role("tablist").first.get_by_role("tab")` 计数 = 8 |
| **Z18** | **归并后功能点数量与挂载关系不变** | 单测断言：归并前后**功能点总数**一致、每个功能点的**父功能**一致（只允许父功能**改名**，不允许功能点**换挂**） |

---

## 5. 测试计划

| 层 | 文件 | 覆盖 AC |
|---|---|---|
| **后端单测（新增）** | `tests/incremental/test_match_context.py` | AC-474 / AC-475 / AC-479 |
| **后端单测（新增）** | `tests/migrations/test_0042_match_template_v3.py` | AC-471 / AC-480 |
| **后端单测（更新）** | `tests/incremental/test_match_prompt_alignment.py` | AC-471 / AC-481 |
| **后端单测（更新）** | `tests/incremental/test_match_prompt.py` | AC-471（键集合 + 防漂移钉子） |
| **后端单测（更新）** | `tests/incremental/test_match_discarded_stats.py` | AC-477 |
| **后端单测（更新）** | `tests/baselines/test_derive.py` | AC-459 / AC-460 / AC-461 / AC-464 / AC-470 |
| **e2e（新建 3 个文件）** | `test_match_discard_split_ui.py` / `test_match_module_present_ui.py` / `test_workspace_layout_ui.py` | AC-462 / AC-463 / AC-465 / AC-466 / AC-467 / AC-468 / AC-476 / AC-478 / AC-469 |
| **真实模型（手动）** | 真实文档重跑（Matrix 3.7 章） | AC-472 / AC-473 |
| **变异测试** | 见 §2.7（8 个变异点） | 全部 |

> ⚠️ **每期新建独立 e2e 文件**（`specs/验证约定.md` §4.4.1：新用例混进上一期的回归防线文件 → 红了说不清是谁引入的）。

---

## 6. 验证命令

### 6.1 后端

```powershell
# 开跑前自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 定向（按 Task 换 -k）
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_context.py --junitxml=var/pytest-t272.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_prompt_alignment.py tests/incremental/test_match_prompt.py --junitxml=var/pytest-t274.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_discarded_stats.py --junitxml=var/pytest-t278.xml
.\.venv\Scripts\python.exe -m pytest tests/baselines/test_derive.py --junitxml=var/pytest-t276.xml

# 全量（必须串行；--junitxml 读数字；不在命令行重复给 -q）
$env:DB_DSN='mysql+pymysql://aitest:aitestpass123@192.168.31.91:3306/aitest_copilot_clean?charset=utf8mb4'
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full-16.xml

# 迁移（本期新增 0042 → head 0042）
& .\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\python.exe scripts\check_migration.py --name ck_ptemplates_type_name

# 迁移往返（0042 ↔ 0041，**必须跑** —— 降级必须还原到 V2 而不是 V1）
& .\.venv\Scripts\python.exe -m alembic downgrade 0041
& .\.venv\Scripts\python.exe -m alembic upgrade head

# 契约（零新增端点 → 锚点应保持 20 / 32）
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
```

### 6.2 前端（三段，缺一不可）

```powershell
cd web
npm run build
npm run lint
cd ..

# e2e（一次性跑完本期新增 3 个文件 + 既有受影响的文件）
.\.venv\Scripts\python.exe scripts\run_e2e.py

# 起 e2e 环境时必须显式传 DB_DSN（否则后端读 .env 连开发库，数据写错库）
# 跑完断言隔离
.\.venv\Scripts\python.exe scripts\dev_check.py --expect-db e2e
```

> ⚠️ **e2e 造数登记**：造完隔离数据**立即**登记项目 ID / 用途，并告知用户「这几条是我造的，请勿同时操作」。

### 6.3 模板正文同步（本期改用迁移 `0042`，**不手工同步五库**）

> ⚠️ **与 15.6 期 T269 的做法不同**：T269 是「改 `0041` + 手工同步四库」，
> **代价是「新库拿不到新正文」**。本期**新增 `0042`** → **迁移自己保证新库与老库一致**。

```powershell
# 迁移自己带升级（不手工 UPDATE 模板表）
& .\.venv\Scripts\python.exe -m alembic upgrade head

# 逐库查 version_no 与正文（**验证**，不是同步手段）
# 库清单：aitest_copilot_clean / aitest_copilot_v2 / aitest_copilot_e2e / aitest_copilot_test / 本地库
# 断言：version_no = 3 且正文含 "matched_target_id"

# 新库验证（AC-482）：新建一个空库 → upgrade head → 断言 version_no = 3
```

---

## 7. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| **改 `0040` 会打断迁移链** | `0040` 的升版护栏（正文既不是 V1 也不是 V2 → 抛错）与降级护栏（`version_no != 2` → 抛错）在正文升到 V3 后**都不成立** → `0041 → 0040` 的降级链**直接断** | **不改历史迁移**（C6 / Z2）→ **新增 `0042`**；`0042` 的降级**还原到 V2**（不是 V1），让 `0040` 仍能走完 |
| **只手工改存量库** | **新装库**（`alembic upgrade head`）拿到的仍是 V2 旧正文 → **新旧库行为不一致** | **由 `0042` 承载**（AC-482）——**不手工同步库** |
| **`0042` 的降级还原到 V1** | V1 **不含** 15.5 期的抽取口径段 → 降级后匹配行为**悄悄变了** | 降级**还原到 V2**（AC-480 / Z4） |
| **模板正文与 `OUTPUT_REQUIREMENT` 漂移** | 两处不同步 → 模型行为取决于哪段生效 → **不确定** | **T274 / T275 同批做** + **新增一条「两处同构」的钉子用例**（当前**没有**用例钉这一致性） |
| **逐字锚点用例集体变红** | `test_match_prompt_alignment` 的 `test_ac_429_*` 系列 | **分两类处理**：钉 `0040` 常量之间一致性的那几条**应当仍绿**（`0040` 零改动）；**只改与「当前库状态」绑定的那几条**（`test_ac_429_template_version_is_2` / `test_ac_429_db_prompt_matches_v2_constant` / `test_ac_429_downgrade_*`） |
| **短名抽成「变更后」** | 无意义实体名进入匹配 | **可用性判据**（含动词或业务名词）+ **「变更前/变更后」在抽取阶段过滤** |
| **归并把「系统设置」并进「系统」** | 误合 | **只做整段后缀剥离** + **候选列表展示「已归并 N 项」**（用户能看见能改）+ AC-460 对例 |
| **S5 让 Tab ① 数据量激增** | 主表变长 | Tab ① **已有分页**（`match-results` 是分页端点） |
| **S3 隐藏导航栏波及 e2e** | 6 处 `get_by_role("link")` 定位失败 | **逐条实跑**（**不许推断**）；项目内定位改用 `data-testid` |
| **S4 拆两类后用户困惑** | 「为什么突然少了 122 条」 | **折叠汇总显式写「本轮过滤候选 122 次」** |
| **变异跑完污染库** | 变异改了迁移文件 → 往返用例把变异写进库 → **只还原文件没还原库** | **还原范围 = 变异触及的一切**（含库）：改迁移文件的变异跑完要**重跑 `upgrade head`** 还原 |
| **`git stash` 复核存量红** | 判定「是否本期引入」 | **stash 复核**：干净树上单跑**仍红** → 非本期引入 |
