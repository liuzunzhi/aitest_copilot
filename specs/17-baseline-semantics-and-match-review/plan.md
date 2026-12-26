# 17 期 · 基线语义回正与匹配可审（plan）

> **状态**：**2026-12-26 已收官**（全部任务完成；收官总结见 `specs/17-baseline-semantics-and-match-review/收官总结.md`）。
>
> **spec**：`specs/17-baseline-semantics-and-match-review/spec.md`
> **方案稿**：`.trae/documents/17-baseline-semantics-and-match-review.md`（已拍板，REV-1 ~ REV-3）
> **任务号**：**T283 ~ T294**（**T289 拆 T289a / T289b**、**T285 拆 T285a / T285b**；执行期另拆 T290a/b、T291a/b/c、T292a/b，见 tasks.md §6.1）· **AC**：**AC-483 ~ AC-505**（23 条）· **迁移**：**新增 `0043` + `0044`**（head → `0044`）

---

## 1. 三组的方案设计

### 1.1 分组甲：基线结构语义纠错（17-11 ~ 17-14）

#### 1.1.1 17-11 字段分工落地（新增两列）

**改什么**

| 层 | 文件 | 具体改动 |
|---|---|---|
| **迁移** | `migrations/versions/0043_*.py` | 4 张表 × 2 列 + `incremental_match_results` × 4 列 = **12 次 `add_column`**（**只加列，零 DDL 以外变更**） |
| **ORM** | `app/models/baseline.py`<br>`app/models/baseline_derive.py`<br>`app/models/incremental.py` | 加两列 + `comment=` 与迁移**逐字一致**（`alembic check` 不报漂移） |
| **schema** | `app/baselines/schemas.py` | `ModuleCreate` / `ModuleUpdate` / `ModuleOut` / `FunctionCreate` / `FunctionUpdate` / `FunctionOut` / `FeaturePointCreate` / `FeaturePointUpdate` / `FeaturePointOut` / `DeriveCandidateOut` —— **各加两字段**（`max_length=500`） |
| **服务层** | `app/baselines/service.py` | 读侧（`list_modules` / `list_functions` / `list_feature_points` / `_collect_structure` 快照 / `get_*`）+ 写侧（`create_*` / `update_*`） |
| **router** | `app/baselines/router.py` | 透传（**零新增端点**） |
| **推导** | `app/baselines/derive.py` | `CandidateNode` 加两字段 → `_normalize_node` 读（`_clip` 规则与 `description` 一致）→ `parse_modules` 契约扩到 5 字段 |
| **增量候选清单** | `app/incremental/context.py` | `BaselineTarget` 加两字段 → `_structured_parts` 渲染 → **预算比例按结构化字段降档**（`BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED`） |
| **前端** | `web/src/api/index.ts`<br>`web/src/pages/BaselineDetailPanel.tsx`<br>`web/src/pages/ProjectBaselineTreeDialogs.tsx` | 3 个 TS 类型各 +2 字段；详情面板加两行；表单加两个 `Form.Item`；**`description` 的 placeholder 改文案** |

**为什么 `description` 的列不动、只收语义**：它是**存量数据的唯一载体**（0029 的论证），
删了不可逆；且与项目「不物理删除」的一贯口径冲突。

**新增两列的呈现范式**：`api_info` 用**四段式**（`接口路径：…` / `请求方式：…` / `请求数据：…` / `返回数据：…`），
**四段各占一行、用换行分隔**（**不用分号、不带编号**），
渲染时**复用** `web/src/pages/structuredPoints.ts` 的 `parseStructuredPoints` 拆点 —— **不引入第二种呈现范式**。

> ⚠️ **必须用换行、不能用 `；`**（评审 S-1）：`parseStructuredPoints` **只按换行拆行 + 剥数字编号**，
> **不按 `；` 拆**（`structuredPoints.ts:70-82`）→ 用 `；` 连成一行会**挤成一行文字**，
> 与 spec §6.2 的四行 ASCII 图不符。用换行 → **零前端改动**。

**不加 4 个细分列**（`api_path` / `api_method` / `api_request` / `api_response`）的理由：
① 会变成 16 次 `add_column`；② 既有三字段都是"一段文本装多条"的范式；③ 用户对"接口路径单独一列"没有诉求。

#### 1.1.2 17-12 接口不独立成功能 + 同域归并

**模板层（`0044` 的推导模板 V4 · 规则 13）**

- 接口章节的接口**不独立成功能**——接口路径 / 请求方式 / 请求数据 / 返回数据归入**对应业务功能**的 `api_info`；
- 接口章的**概述句不充当模块名**（"提供文件的新建、移动、删除、上传、下载和搜索接口" **不是**模块名）。

**后处理层（`derive.py`）**

执行顺序见 spec §3.3（步骤 1 ~ 5）。**关键点**：
- 判据②命中但**不同模块** → **先按 D7 迁到同模块 → 再归并**（**不是跨模块直接合**）；
- 归并后**步骤 5 的保险**：功能点总数变化 / 父功能改变（除改名外）→ **整对回滚**。

**同域映射表（有限枚举 · 不泛化）**：

| 接口路径首段 | → 业务功能核心名 |
|---|---|
| `login` | 登录 |
| `qrlogin` | 二维码登录 |
| `file/upload` | 上传 |
| `file/download` | 下载 |
| `file/newDir` | 新建文件夹 |
| `file/movefile` | 移动文件 |
| `file/delfile` | 删除文件 |
| `file/search` | 搜索文件 |

**映射表的边界**：**不做前缀泛化**（`/login/log` **不会**被映射成「登录日志」）→
「登录」vs「登录日志」的误合被挡住（16 期 D2 的顾虑）。

**跨模块迁移的实现口径**：
- 迁的是**功能整体**（接口型功能 + 其功能点一起走）；
- 写 `moved_from_module_id`（既有列，`app/models/baseline.py:125-127`）；
- **只限「接口型 → 业务型」单向**（业务功能**永不**被迁走）；
- 迁完**回到步骤 3 复核**（此时必然同模块）。

#### 1.1.3 17-13 规则 10 落地 + 跨章上下文

**`build_user_prompt` 加两段**（每章都带，**追加在章节正文之前**，既有段落顺序不动）：

```
## 相邻章标题
- 上一章：2.3 登录功能模块
- 本章：2.4 功能描述
- 下一章：2.4.1 功能模块层次图

## 已产出的模块名（本次推导到目前为止）
- 登录
- 上传
```

| 约束 | 口径 |
|---|---|
| **只给标题不给正文** | 相邻章的正文**不给**（会给正文就把预算吃掉了） |
| **模块名清单设上限** | ≤ 20 个（超出的截断，**并注明截断**） |
| **从既有预算里出** | 上下文段计入 `max_chars`；**超限时先截上下文再截正文**（正文优先级更高） |
| **逐章滚动更新** | 每章处理完把该章产出的模块名并入清单，供后续章使用 |

**疑似跳转兜底（D9）**：见 spec §3.4。落点 = `baseline_derive_candidates.rationale` 的 `【疑似跳转】` 前缀。

#### 1.1.4 17-14 详情面板三层统一

**公共行（三层一致，顺序固定）**：功能描述 → 界面元素 → 约束条件 → 接口信息 → 预期结果 → 补充说明 → 基线版本 → 标签 → 状态 → 创建时间 → 来源类型
**层级专属行**：模块 = 功能数 / 排序；功能 = 所属模块 / 来自模块；功能点 = 所属功能

**「基线版本」行**：三层统一显示**当前生效 revision 的 `version_no`**（`v1.n`）——
**取值 = 前端 `revisions` 列表的第 1 条**（该列表拉取时**已带 `status:'approved'` 过滤**，
`web/src/pages/ProjectBaselineTree.tsx:190-196`）→ **零后端改动、不再二次筛 status**。

> ⚠️ **实现注意**：**不要用后端 `_latest_revision`**（`app/baselines/service.py:1210-1215`）——
> 它**只按 `id` 降序取第一条、不过滤 `status`** → 会拿到 **submitted / rejected** 的版本号 → 「基线版本」显示错。
> **无 approved revision → 列表为空 → 显示「待分配」**（D13，复用 `baselineShared.ts:7-9` 的 `formatSnapshotVersion`）。

**下掉功能层的「第 N 版」**：详情面板的「版本（第 N 版）」行 + 树上的「第 N 版」Tag。
**内容级 `version_no` 列与行为完全不动**（API 仍返回、编辑仍 +1）。

**既有 e2e 的 3 处改动**：见 spec §7.2。**E-3 必须有区分力**（断言筛选前后行数有变化，不能只断言「行可见」）。

### 1.2 分组乙：模块名推导闭环（17-15）

#### 1.2.1 契约漂移修复

| 项 | 前 | 后 |
|---|---|---|
| 匹配模板 V4 正文的契约键 | 7 个 | **8 个**（`target_module_name` 补进去） |
| `OUTPUT_REQUIREMENT` | 8 个 | 8 个（**不变**） |
| 钉子 | 子集 + 差集 | **`output_keys == template_keys`** |
| `EXPECTED_OUTPUT_ONLY_CONTRACT_KEYS` | 1 个键 | **删除** |

**代码改什么**：`match_prompt.OUTPUT_REQUIREMENT` **不动**（它已经有 `target_module_name`）——
本期改的是**模板正文**（`0044`）+ **钉子测试**。

#### 1.2.2 触发放宽

`should_complete` 从「只认接口路径 / 表格行」→ **新增类实体全量进补全清单**。

**为什么成本可控**：补全是**整批 1 次调用**（`match_semantic.complete_details` 单次 `provider.chat`），
放宽只是**同一批多几条 item** → **调用次数不变**（AC-493）。

**16 期 N1「放宽 = 调用量翻倍」的理由不成立** —— 本期**推翻 N1**（**用户 2026-12-24 已同意**）。
**理由（已写进 spec §2.2.1）**：**N1 的成本前提已被证伪**——补全**整批 1 次调用**，
放宽**只增 item 数、不增调用次数**（AC-493 的调用数断言钉住）。

#### 1.2.3 用词约束（三条 · 原文校验为主）

| # | 约束 | 落点 |
|---|---|---|
| **a** | **优先复用基线已有模块名** | 补全 Prompt 里带上**基线现有模块名清单**（`listBaselineModules` 的结果） |
| **b** | **必须用需求文档原词** | Prompt 里写「不得近义改写（原文写「分享」不得写「共享」）」 |
| **c** | **原文校验 + 丢弃**（解析侧） | 模型给的模块名**在需求文档原文里不出现 → 丢弃该模块名**（`parent_module_name` 留空，交人工填） |

**近义词表的定位**：**只做有限枚举**（`分享/共享`、`登陆/登录`、`帐号/账号`）作为**可读提示辅助**
（把「模型给的词 ↔ 原文里可能的原词」对给人看），**不做泛化**（不做通用近义词计算，避免误杀）。
**丢弃的判据以「原文校验」为准**，不靠近义词表判定。

### 1.3 分组丙：呈现可读性（17-16 / 17-17 / 17-8 ~ 17-10）

#### 1.3.1 17-16 通用人工改判

**端点**：`POST .../match-results/{result_id}/override`（**本期唯一新增端点**）

**改判流程**：
1. 前端操作列【改判】→ 弹窗选目标（基线功能 / 功能点，可搜索）；**下拉只列本项目 / 本版本的基线实体**（D10 前端过滤）；
2. 后端校验：权限（成员可写）→ 目标存在且**属于同一项目基线**且**在本次分析锚定的基线版本内**（**跨项目 / 跨版本 → 400**；**不限于候选清单内** —— D10 选 A 明确允许清单外）；
3. 写结果行：`matched_target_type/id` = 新目标；`overridden_from` = 原目标；`override_note` / `overridden_at` / `overridden_by`；
4. **护栏提示标记为已处理**（该行的 `guard_note` 不再触发「建议人工确认」Tag）；
5. 审计 `incremental.match.override`（字段结构见 spec §3.6）；
6. **改判成功 → 该行自动勾选**（D11；「应用变更」会把标签写到**新目标**上）。

**撤销改判**：`matched_target_*` 还原成 `overridden_from` 的值 + 清空 4 列 + 审计 `…override.revert`；
**恢复原勾选状态**（D11）。
**幂等**：没有改判痕迹时撤销 → **409**（不静默成功）。

**护栏 Tag 文案**（D8 ③ 区分）：

| 现状 | 本期后 |
|---|---|
| 「护栏提示」（`constraint_keyword_hint`） | **「建议人工确认」** |
| 「待人工确认」（`MATCH_LOW_CONFIDENCE`） | **「置信度偏低」** |

**Tooltip**：只显中文说明（复用 `matchMeta.ts` 的 `MATCH_GUARD_NOTE_LABEL`），**不挂原码**（17-8 同口径）。

#### 1.3.2 17-17 丢弃面板文案与列宽

| 项 | 现状 | 本期后 |
|---|---|---|
| **顶部 Alert** | 「本轮丢弃 0 条」 | 「本轮丢弃 0 条（本轮无判定失败）」+ 折叠行的口径说明 |
| **折叠标签** | 「本轮过滤候选 250 次」 | 「本轮过滤候选 250 次（正常过滤：候选未进入给模型看的清单，不影响结论）」 |
| **空态文案** | 「本轮没有被丢弃的条目」 | 「本轮没有判定失败的条目（本轮过滤候选 N 次属正常过滤，已折叠在下方）」 |
| **口径说明** | 无 | 「N 次 = 实体数 × 每实体被剔候选数」 |
| **「目标名」列** | 不设 width + `inline-block` + `maxWidth: 220` | **显式 width**（如 240）+ **去掉 `inline-block` 的 `maxWidth` 冲突**（由列宽约束 ellipsis，`tableLayout="fixed"` 已就位） |

#### 1.3.3 17-8 ~ 17-10（既有项）

| # | 改什么 | 注意 |
|---|---|---|
| **17-8** | `MatchEntityTable.tsx` 三处 `<Tooltip title={row.guard_note}>` → 改挂**中文说明**；`MatchTraceDrawer.tsx:580-587` 去掉 `（${note.code}）` | 与 17-16 **同批**（同一批改这两个文件 → **必须合并成一个 Task**） |
| **17-9** | `MatchDiscardedPanel.tsx:98` 的 `<Tooltip title={value}>` → 改挂**中文说明**；回溯 `tests/e2e/` 里 AC-465 的「悬浮可见原码」断言 | 与 17-17 **同批**（同一文件） |
| **17-10** | 逐界面核对主文本 / Tooltip / 详情面板 / 抽屉 / 弹窗 / 表格单元格的内部码与裸 ID，产出整改清单 + e2e 断言 | **跨文件** → 独立 Task；清单回填 `PROGRESS.md` |
| ~~17-6~~ | ~~护栏判定条件收窄~~ | ⏸ **移出 18 期**（评审 M-1）——本期 **13 个 Task 无承载者**，不挂空头；**17-16 只做呈现 + 改判，不动剔除条件** |

---

## 2. 任务拆分（**13 个 Task** · 按 5 文件红线）

| Task | 做什么 | 代码/测试文件 | 依赖 | AC |
|---|---|---|---|---|
| **T283** | **迁移 `0043`**（只加列，零模板变更）：12 次 `add_column` + ORM + 迁移往返测试 + 新库验证 | ≈ 4 | — | AC-483 / AC-504 |
| **T284** | **迁移 `0044`**（只改模板正文，零 DDL）：推导模板 V4 + 匹配模板 V4 + **降级两条独立断言** | ≈ 4 | — | AC-484 / AC-504 |
| **T285a** | **schema + 服务层读写**（新列贯通 4 层：模块 / 功能 / 功能点 / 候选）——**不动契约脚本**（锚点保持 32） | ≈ 4 | T283 | AC-483 |
| **T285b** | **前端 TS 类型 + 契约脚本**（`web/src/api/index.ts` + `check_frontend_contract.py` 扩展读 baseline schemas、**补 4 对进 `PAIRS`** → `EXPECTED_PAIRS` 32 → 36）+ **契约脚本跑绿 + 变异测试 M18** | ≈ 2 | T285a | AC-483 |
| **T286** | **推导链路贯通**（`CandidateNode` / `_normalize_node` / 候选落库 / 采纳写入）+ **增量候选清单带新字段** | ≈ 4 | T285a / T285b | AC-485 |
| **T287** | **同域归并判据**（纯函数 + 单测 + **D7 跨模块先迁后合**） | ≈ 3 | T286 | AC-486 / AC-487 |
| **T288** | **跨章上下文**（`build_user_prompt` + 滚动模块名清单）+ **疑似跳转标记**（只落 `rationale` 前缀，**不加列**；抽屉**纯文本提示** D12） | ≈ 2 | T286 | AC-488 / AC-489 |
| **T289a** | **前端 4 文件**：详情面板三层统一 + 表单加两字段 + 下掉「第 N 版」+ **基线版本「待分配」（D13）**（`web/src/api/index.ts` 已由 T285b 完成） | ≈ 4 | T285b | AC-490 / AC-491 |
| **T289b** | **e2e 3 文件改断言**（**E-1 / E-2 / E-3，用户已同意 · 改断言不删用例 · 记偏差**） | ≈ 3 | T289a | AC-505 |
| **T290** | **补全触发放宽 + 用词约束（原文校验 + 丢弃；近义词表仅作提示辅助）+ 契约钉子改完全相等**（模板 V4 已在 T284 落正文） | ≈ 4 | T284 | AC-492 / AC-493 / AC-494 |
| **T291** | **人工改判后端**（端点 + 留痕 + **审计字段结构** + 撤销改判 + 权限 + **同项目基线校验 D10** + **契约脚本补 1 对 `MatchOverrideIn/Out` → 36 → 37** + 跑绿 + 变异测试） | ≈ 5 | T283 | AC-495 / AC-496 / AC-501 / AC-502 / AC-503 |
| **T292** | **人工改判前端 + 护栏文案**（操作列【改判】【撤销改判】+ **下拉只列本项目/本版本（D10）** + **改判后自动勾选 / 撤销恢复（D11）** + 两个 Tag 区分 + Tooltip 中文化，**与 17-8 合并**） | ≈ 4 | T291 | AC-497 |
| **T293** | **丢弃面板文案与列宽**（**含 17-9 回溯**；**执行前必须先 grep 出确切的 e2e 文件数**，超 5 要拆） | ≈ 2 + N | — | AC-498 / AC-499 |
| **T294** | **全界面自查整改**（17-10）+ 真实模型验证 + 全量回归 + 契约核对 + 文档回填 | ≈ N | 全部 | AC-500 |

**合计约 48 ~ 54 个代码/测试文件**（均摊到每个 Task ≤ 5）。
**T289 拆 T289a / T289b**（用户 2026-12-24 拍板）：前端 5 文件 / e2e 3 文件各自 ≤ 5 → **不登记偏差**（符合 R30）。
**T285 拆 T285a / T285b**（用户 2026-12-25 拍板）：原 T285 含契约脚本 + 前端 TS 共 6 文件 → 超 R30 → 拆 T285a（后端 4 文件）/ T285b（前端 TS + 契约脚本 2 文件）→ 各自 ≤ 5，**不登记偏差**；T289a 同步降为 4 文件。

### 2.1 任务依赖图

```
T283（0043 加列）──→ T285a（schema + 服务层）──→ T285b（前端 TS + 契约脚本）──→ T286（推导链路）──→ T287（归并判据）
     │                     │                        │              └─→ T288（跨章上下文）
     │                     │                        │
     │                     └────────────────────────┴─→ T289a（前端 4 文件）──→ T289b（e2e 3 文件改断言）
     │
     └─→ T291（改判后端）──→ T292（改判前端 + 17-8）

T284（0044 模板 V4）──→ T290（补全放宽 + 契约钉子）

T293（丢弃面板 + 17-9）──┐
T294（全界面自查 + 收尾）─┴─→ 全部完成
```

---

## 3. 文件清单与改动量

| 类别 | 文件 | 新增/改动 |
|---|---|---|
| **迁移** | `migrations/versions/0043_*.py` | 新建（**只加列**，12 次 `add_column`） |
| | `migrations/versions/0044_*.py` | 新建（**只改正文**，零 DDL） |
| **ORM** | `app/models/baseline.py` · `app/models/baseline_derive.py` · `app/models/incremental.py` | 加列 + `comment=` |
| **schema** | `app/baselines/schemas.py` · `app/incremental/schemas.py` | 加字段 / 加 `MatchOverrideIn/Out` |
| **服务层** | `app/baselines/service.py` · `app/baselines/router.py` · `app/baselines/derive.py` | 读写贯通 + 归并 + 上下文 |
| | `app/incremental/service.py` · `app/incremental/match_router.py` · `app/incremental/match_semantic.py` · `app/incremental/match_context.py` · `app/incremental/match_prompt.py` | 改判 + 补全 + 契约 + 清单 |
| **前端** | `web/src/api/index.ts` | 3 个基线类型 +2 字段 + 改判 API + `MatchEntityOut` 标识 |
| | `web/src/pages/BaselineDetailPanel.tsx` | 三层行集合 + 两行新行 + 基线版本行 |
| | `web/src/pages/baselineTreeNodes.tsx` | 下掉「第 N 版」Tag |
| | `web/src/pages/ProjectBaselineTree.tsx` | 传生效 revision 版本 |
| | `web/src/pages/ProjectBaselineTreeDialogs.tsx` | 两个 `Form.Item` + placeholder |
| | `web/src/pages/MatchEntityTable.tsx` | 【改判】【撤销改判】+ Tag 文案 + Tooltip |
| | `web/src/pages/matchMeta.ts` | 护栏文案 |
| | `web/src/pages/MatchTraceDrawer.tsx` | 去原码 |
| | `web/src/pages/MatchDiscardedPanel.tsx` | 文案 + 列宽 + tooltip |
| | `web/src/pages/baselineDeriveNodes.tsx` | **零改动**（`rationaleHint` 已直接渲染 `rationale` → D12 的纯文本提示天然成立，仅验证） |
| **契约脚本** | `scripts/check_frontend_contract.py` | `EXPECTED_ENDPOINTS` 20 → 21 · `EXPECTED_PAIRS` 32 → **37**（**+4 基线三层 + `DeriveCandidateOut`** + **+1 改判** —— 前 4 对**此前不在 `PAIRS` 里**，评审 M-2 补进） |
| **测试** | `tests/baselines/test_derive_merge.py`（新）· `tests/baselines/test_structured_fields.py`（新）· `tests/incremental/test_match_prompt.py`（改钉子）· `tests/incremental/test_match_semantic.py`（改触发 + 加校验）· `tests/incremental/test_match_override.py`（新）· `tests/migrations/test_0043*.py`（新）· `tests/migrations/test_0044*.py`（新） | 新增 + 改造 |
| | `tests/e2e/test_baseline_tree_edit_ui.py`（E-1）· `tests/e2e/test_baseline_detail_ui.py`（E-2）· `tests/e2e/test_baselines_ui.py`（E-3） | **改断言不删用例** |

---

## 4. 原 4 个待定项（Q1 ~ Q4）→ **已拍板（2026-12-24 · 决策点 D10 ~ D13）**

| # | 原待定项 | 拍板 | 落点 |
|---|---|---|---|
| **Q1 → D10** | **改判的目标是否必须在本轮候选清单内？** | **选 A**：**允许**指向**任何本项目基线实体**（**不限候选清单内**），**审计留痕**；**附加硬约束：目标必须属于同一项目基线，跨项目 / 跨版本不可选（前端下拉过滤 + 后端校验 400）** | spec §3.6 / §5.1 / AC-495 |
| **Q2 → D11** | **改判后是否自动勾选该行？** | **选 A**：改判后**自动勾选**该行；**撤销改判时恢复原勾选状态** | spec §3.6 / §6.1 |
| **Q3 → D12** | **疑似跳转标记在候选抽屉里怎么呈现？** | **选 A**：**纯文本提示**（`rationale` 前缀直接渲染，**不加 Tag / 不加 testid / 不进契约**） | spec §3.4 / §6.1 |
| **Q4 → D13** | **没有 approved revision 时「基线版本」显示什么？** | **选 A**：显示 **「待分配」**（复用 `formatSnapshotVersion` 口径，`baselineShared.ts:7-9`） | spec §6.1 |

> **执行期不再有「待定项」**——Q1 ~ Q4 已全部拍板（spec §3.0 的 D10 ~ D13 / §14.1）。

---

## 5. 变异测试计划

> 铁律见 `specs/验证约定.md` §3.7（**解析型校验脚本铁律**）与 §3.9（覆盖类参数的语义铁律）。
> **每个变异点必须选「语义差异」，不是「写法差异」**（铁律九）；**假绿 = 变异点选错了**。

| Task | 变异点 | 变异方式 | 期望 |
|---|---|---|---|
| **T283** | **M1**：新列带 `server_default` | 给 `function_desc` 加 `server_default=''` | 存量行抽样断言新列为 `NULL` → **红**（存量被塞假空串） |
| | **M2**：`downgrade` 少删一列 | 删掉 `api_info` 的 `drop_column` | 往返后列仍在 → **红** |
| **T284** | **M3**：降级不还原到 V3 | 把 `downgrade` 的正文改成 V4 的常量 | 降级后正文 != V3 常量 → **红** |
| | **M4**：V4 改写了规则 10（原句） | 把规则 10 的追加句改成改写 | V3 原句断言 → **红** |
| **T285b** | **M18**：前端 TS 类型漏改一个字段名 | 把 `function_desc` 改成 `functionDesc` | 契约脚本字段比对（补进 `PAIRS` 的基线三层 / 候选）→ **红** |
| **T287** | **M5**：同域映射表泛化 | 把 `/login/log` 也映射成「登录」 | 对例断言 → **红** |
| | **M6**：跨模块直接合（不先迁） | 去掉步骤 3 的迁移 | 功能点父功能断言 / 模块归属断言 → **红** |
| | **M7**：步骤 5 保险失效 | 去掉「功能点总数变化 → 回滚」 | 功能点总数断言 → **红** |
| **T288** | **M8**：上下文段不含已产出模块名 | 去掉「已产出模块名」段 | prompt 断言 → **红** |
| | **M9**：疑似跳转条件放宽 | 去掉「三条件全满足」中的任一 | 误标断言 → **红** |
| **T290** | **M10**：钉子改回差集 | 把 `==` 改回 `<=` + 差集 | 钉子测试 → **红**（差集断言不再成立） |
| | **M11**：触发放宽回退 | 把 `should_complete` 改回只认接口路径 | 全量进补全清单断言 → **红** |
| | **M12**：近义词校验失效 | 去掉校验分支 | 近义词丢弃断言 → **红** |
| **T291** | **M13**：改判覆盖原值 | 不写 `overridden_from` | 留痕断言 → **红** |
| | **M14**：审计字段缺项 | 去掉 `after_data["note"]` | 审计字段逐个断言 → **红** |
| | **M15**：改判动了标签 | 改判时同步改 `baseline_labels` | AC-503 标签逐字不变断言 → **红** |
| **T293** | **M16**：「目标名」列宽度去掉 | 去掉显式 `width` | AC-499 列宽断言 → **红** |
| **T294** | **M17**：Tooltip 挂回原码 | 把 `title={row.guard_note}` 挂回去 | R19 的「界面无原码」断言 → **红** |

**每个变异点都要还原文件**（涉及连库的还要还原库 —— 铁律九）。

---

## 6. 验证命令

### 6.1 后端

```powershell
# ① 环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# ② 迁移往返（0043 / 0044 各自独立往返）
$env:DB_DSN = "<e2e 库 DSN>"
.\.venv\Scripts\python.exe scripts\check_migration_roundtrip.py
.\.venv\Scripts\python.exe scripts\check_migrations.py

# ③ 定向单测
.\.venv\Scripts\python.exe -m pytest tests/baselines/ tests/incremental/ -q --junitxml=var/pytest-17-target.xml

# ④ 后端全量（串行！-n auto 会 Deadlock）
$env:DB_DSN = "<干净库 DSN>"
.\.venv\Scripts\python.exe -m pytest tests/ -q --ignore=tests/e2e --junitxml=var/pytest-full-17.xml
```

### 6.2 前端（三段，缺一不可）

```powershell
cd web
npm run build
npm run lint
cd ..
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "ac_490 or ac_491 or ac_495 or ac_497 or ac_498 or ac_499"
```

**截图**：每个前端 Task 的关键界面**必须截图存档**到 `.screenshots/T28x/`（**逐张看过**）。

### 6.3 契约与模板正文

```powershell
# 契约脚本（锚点改了：20 → 21 端点、32 → 37 对）
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# 模板正文（0044 的两套模板都要核对）
.\.venv\Scripts\python.exe scripts\check_migration.py --name ck_ptemplates_type_name
```

### 6.4 真实模型验证（T294）

**必做**：真实模型重跑一次推导 + 一次增量分析，核对：
- 推导：新基线里**没有**接口型独立功能（`/login` 已并入「账号密码登录」）、**没有**「跳转类」功能；
- 增量：新增类草稿的 `parent_module_name` **不再是 NULL**、且用词与文档原词一致（「文件分享」不是「文件共享」）。

**调用次数核对**：`llm_run_logs` 里本轮的调用次数与改前**同量级**（推导 N 章 = N 次；补全 1 次 / 批）。

---

## 7. 实施中可能踩的坑（预判）

| # | 坑 | 规避 |
|---|---|---|
| **1** | **`add_column` 的 `comment=` 与 ORM 不一致** → `alembic check` 报漂移 | 迁移里的注释与 `mapped_column(comment=...)` **逐字一致**（照 `0029` 的做法） |
| **2** | **带 `server_default` 给存量塞假空串**（`0028` 踩过） | 新列**一律不带** `server_default`（R21） |
| **3** | **`0042` 的降级护栏在正文升到 V4 后抛错** | **这是预期行为**（历史迁移只在旧版本区间有效）→ `0044` 承担还原责任 |
| **4** | **两套模板都是 V4，但正文不是同一个 V4** | 两张表两个模板，编号各自独立；**降级断言分开写**（两条独立断言） |
| **5** | **`_latest_revision` 不筛 status** → 详情面板拿到 submitted 版本 | 前端直接**取 `revisions[0]`**（该列表拉取时**已带 `status:'approved'` 过滤**，`ProjectBaselineTree.tsx:190-196` → **不再二次筛**；零后端改动） |
| **6** | **`context.py` 的清单预算比例**忘了随新字段降档 | 结构化字段变多 → 占比降档（`BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED`），**正文优先级更高** |
| **7** | **同域映射表泛化成前缀匹配** → 「登录日志」被误合 | 映射表**有限枚举** + **对例必测**（AC-486） |
| **8** | **跨模块迁移忘了带功能点** → 功能点留在原模块 | 迁移是**功能整体位移**（功能 + 其功能点一起走） |
| **9** | **步骤 5 保险被当成多余**删掉 | 保险是**最后一道防线**（AC-487），**必须有** |
| **10** | **E-3 改成「行可见」** → 筛选前后都可见，断言恒真 | **必须断言筛选前后行数有变化**（或具体 N 行可见）——用户已特别强调 |
| **11** | **E-1 把「版本号 +1」的验证删了** → 行为丢了却没人发现 | **改到 API 层**（`_assert_created` → `version_no == 2`），**不是删掉** |
| **12** | **改判端点忘了写审计** → 人工操作无留痕 | 审计与业务**同事务**（`write_audit` 只 `add + flush`），**字段结构逐个断言**（AC-501） |
| **13** | **改判顺手改了已固化标签** | **不同步**（D8）——AC-503 逐字对比 |
| **14** | **契约锚点改了但没做变异测试** | 锚点改了 = 新契约登记，**必须变异**（R25） |
| **15** | **`prompt_templates` 的 V4 正文忘了同步 `match_prompt.py` 的常量** | 两处钉子（AC-492）——`0044` 落正文时**逐字抄**进迁移常量 |
