# 12.10 · 技术方案

> 配套 `spec.md`（AC-279 ~ AC-289）、`tasks.md`（T176 ~ T182）。
> 本文**未写任何业务代码**，所有代码片段都是「打算怎么写」的示意。

---

## 1. 【用户点名的问题】逐条回答

### 1.1 到底是 Prompt 没给全，还是大模型自己瞎编？

**答：清单没给全，是主因；模型「瞎编」是在这个前提下的必然结果，不是它凭空捏造。**

实库取证（项目 `37281` / 分析记录 `23265`，只读探针，未改任何数据）：

| 观测 | 实际值 |
|---|---|
| 项目 active 模块数 | **10** |
| 项目 active 功能数 | **28** |
| `baseline_index()` 返回的目标数 | **1** |
| `render_baseline_brief()` 输出 | **1 行 / 55 字符**（未被截断） |
| 本次模型输出的结论 | 6 条，`target_id` 全是 **10096** |

链条如下：

```
分点审核 round 6509（唯一一轮 approved）
  只批准了 3 个条目：模块 11219 + 功能 10096 + 功能 10097
        ↓
approved_entities() 只取「最近一轮」→ {('module',11219), ('function',10096)}
        ↓   （10097 已被删除，同名实体重建为 57113，不在任何审核轮次里）
baseline_index() 过滤后只剩 1 条
        ↓
清单只给模型 1 个候选，且 Prompt 没有「无关返回空」的出口
        ↓
模型对 6 个章节全部输出同一个目标 #10096，理由统一是「未涉及……未变更」
```

**所以三个问题都要修，缺一不可**：

| 层 | 问题 | 本期修法 |
|---|---|---|
| ① 清单层（主因） | `approved_entities()` 把「没审过」当成「被驳回」，28 → 1 | `approval.py` 改为「历史被驳回的才出局」 |
| ② Prompt 层（诱因） | 模板没说「无关必须返回 `{"conclusions": []}`」，也没说「没提到 ≠ 未变更」 | 代码侧追加 6 条硬约束（不依赖用户手改模板） |
| ③ 本地层（放大器） | 只要 id 在索引里就落库，零依据校验 | 落库前三条防呆 |

**为什么约束要写在代码里而不是模板里**：模板存在 `prompt_templates` 表且用户可编辑（`系统设置 → 提示词模板`），
部署现场的表里是 0013 迁移播种的旧文案。只改迁移里的种子或只写文档，**存量部署不会生效**。

### 1.2 前端展示：走后端联表出名字，还是前端拿字典映射？

**答：走后端联表。** 四条理由（`spec.md` §3.3 有对比表）：

1. **丢弃明细拿不到名字**：`stats.discarded[]` 是后端写进 JSON 列的，前端没有任何接口能查到这些 id 的名字。
   走前端字典就得为它单开一个接口，反而更重。
2. **口径一致**：后端同时掌握「归档模块 / 已删实体 / 审核生效集合」三层口径；前端字典只能拿到「当前可见」的一份。
3. **项目惯例**：`AnalysisOut.template_name`、`document_name`、`baseline_revision_version` 全是后端补名字
   （`app/incremental/schemas.py:41-73` 的注释原文：「避免前端为一条记录再查多个接口」）。
4. **请求数**：结论列表分页，前端字典方案要「先拉全量基线 + 每次进抽屉再拉一次」。

**具体做法**：

- `ConclusionOut` 加 `target_name: str | None`；`list_conclusions()` 对当页 id 做**一次** `IN (...)` 查询。
- 详情接口 `get_analysis()` 在返回前对 `stats.discarded[]` 注入 `target_name`（**只在详情注入**，
  因为 `list_analyses()` 是逐行构造 + 列表页不展示丢弃明细，在那里注入会变成 N+1）。
- 目标已删 → `None` → 前端回退 `功能 #10096`（不空白、不报错）。

### 1.3 检查 `render_baseline_brief` 是否给全了清单？

**答：渲染函数本身没少给——它把索引里的 1 条完整渲染出来了。少给发生在索引构建。**

| 检查项 | 结论 |
|---|---|
| 排序是否丢行 | 不丢。`sorted(targets.items())` 全量遍历 |
| 截断是否丢行 | 本次**没触发**（55 字符 << 1600 字符预算）。但截断确实存在两个隐患，本期一并补：① 省略行只说「其余 N 项已省略」，模型知道有却没 id；② 没有「总共有多少条」的可观测表头 |
| 索引是否完整 | **不完整，这是真凶**。`baseline_index()` 末尾的 `approved_entities()` 过滤把 28 砍到 1 |
| 是否可观测 | **不可观测**。`stats` 里没有任何字段记录「本次可对照 N 条」，出问题只能查库 |

本期对 `render_baseline_brief` 的改动（`spec.md` §2.1 第 2 条）：

```python
# 意图示意，非最终代码
def render_baseline_brief(index, *, max_chars=None) -> str:
    ...
    counts = Counter(kind for kind, _ in targets)
    header = (
        f"本次可对照的基线目标共 {len(targets)} 条"
        f"（功能 {counts['function']} 条 / 功能点 {counts['feature_point']} 条）。"
    )
    # 表头先从预算里扣掉，再分行，保证总长不超预算
```

截断行文案改为：

```
- （其余 N 项基线目标已省略，未列出的目标一律不得输出结论）
```

> 保留「已省略」「其余」两个既有字面量——`tests/incremental/test_baseline_brief.py:64-67` 断言它们。

### 1.4 测试用例如何锁定这个 Bug（防止以后改回去）？

**五层锁定，任何一层变红都能定位到「是不是又退化回去了」**：

| 层 | 文件 | 锁什么 | 防回退机制 |
|---|---|---|---|
| L1 Prompt 契约 | `tests/incremental/test_prompt_constraints.py::test_ac_280_*` | 硬约束 6 条必须出现在 user prompt 里；`user.startswith(template.user_prompt)` 仍成立 | 有人删了约束文案 → 直接红 |
| L2 清单完整性 | 同上 `test_ac_281/282` | 清单行数 == `len(index)`；表头数字 == 实际条数；截断行含禁止语 | 谁再让清单「少给」，红 |
| L2.5 口径 | `tests/incremental/test_approval_scope.py::test_ac_279_*` | 驳回的出局 / 未审核的保留 / 无轮次不过滤 | 有人把口径改回「只认最近一轮」→ 红 |
| L3 防呆 golden | `tests/incremental/test_match_guard.py::test_ac_289_*` | **把截图场景原样复刻**：索引 1 条目标 + 6 章无关内容 + 6 条「未涉及…未变更」结论 → 断言落库 0 条、丢弃 6 条 | 就是「这个 BUG」本身。任何人把防呆删掉 → 这条必红 |
| L4 接口契约 | `tests/incremental/test_conclusion_target_name.py` | `target_name` 必须存在且等于真实名称；目标删除后必须是 `null` 而不是 `KeyError`/空串 | 后端回退成裸 id → 红 |
| L5 前台文本 | `tests/e2e/test_incremental_match_fix_ui.py` | 结论表里出现 `用户扫码登录`，且**不出现** `功能 #<id>` 正则 | 前端又把 id 拼回去 → 红 |

**L3 的 golden 写法（关键，别写成「断言能跑通」）**：

```python
# 示意
def test_ac_289_screenshot_scenario_yields_zero_conclusions(client, db, provider):
    chain = H.build_chain(db, chapters=[
        ("2.1 断点续传", "文件上传新增断点续传能力，单个文件上限 100MB。"),
        ("4.1 短信验证码登录", "登录功能新增短信验证码登录方式。"),
        ...  # 共 6 章，章节正文与目标 name / description 完全无关
    ])
    provider.queue = [json.dumps({"conclusions": [
        {"target_type": "function", "target_id": fn.id, "label_type": "unchanged",
         "confidence": 0.99,
         "rationale": "章节未涉及用户扫码登录功能，因此该功能未发生变更。"},
        ...
    ]}) for _ in range(6)]

    body = client.post(...).json()

    assert body["stats"]["conclusion_count"] == 0          # 一条都不许落
    assert body["stats"]["discarded_count"] == 6
    assert {d["code"] for d in body["stats"]["discarded"]} == {"INCREMENTAL_MATCH_UNRELATED"}
```

**另外锁一条「重复执行一致」**（AC-289 后半句）：同样的输入跑两次，`conclusion_count` / `discarded_count` 必须相同——
防的是「靠随机性碰巧过」。

**关于「改回去」的显式记忆**：本期在 `app/incremental/engine.py` 的新规则上方留一段注释，
写明「2026-12-02 分析 #23265 的事故：清单只剩 1 条 + 无空集出口 → 6 章全绑同一目标」，
并指向 `specs/12.10-incremental-match-fix/`。删规则的 PR 会先看到这段注释。

---

## 2. 技术方案

### 2.1 候选清单口径：`approved_entities()` 怎么修

**现状**（`app/baselines/approval.py:40-94`）：

```
取最近一轮 approved 轮次 → 只收该轮 decision='approved' 的条目 → 父不在集合则子出局
```

**问题**：一轮审核通常只覆盖「本次新派生 / 本次改动」的节点。第二轮审核一旦批准，
第一轮批准过、第二轮没覆盖的节点全部被误判为「未生效」。

**方案 A（推荐）**：

```
收集该项目所有轮次的 rejected 条目 → 得到「黑名单」
若项目从未有过任何审核轮次 → 返回 None（不过滤，保持既有第 4 条兼容语义）
否则 → 结构全量中排除「自身或其父在黑名单里」的节点
```

| 对比项 | 现状 | 方案 A |
|---|---|---|
| 「被驳回的不喂给模型」 | ✅ | ✅ |
| 「没审过的节点」 | ❌ 被误杀 | ✅ 保留 |
| 多轮审核 | ❌ 后一轮吞掉前一轮 | ✅ 累积 |
| 无审核轮次的项目 | ✅ 不过滤 | ✅ 不过滤 |
| 幂等性 | ✅ | ✅（只看 rejected，不看 approved） |

**为什么不用「多轮 approved 取并集」**：并集仍然会把「从未被任何轮次覆盖」的派生节点排除掉（本项目 27/28 就是这种）。
只有「黑名单式」才能同时满足「驳回的出局」与「没审过的保留」。

**风险与对策**：这会改变 07 期测试点分析的候选集（`app/test_points/context.py:301` 同源）。
对策：T176 先跑 `-k test_points` 与 `-k review_items` 看红在哪，逐条判断，不静默改断言。

### 2.2 Prompt 硬约束放在哪一层

| 方案 | 做法 | 评价 |
|---|---|---|
| ① 改迁移里的种子模板 | 改 `0013_incremental.py` 的 `SEED_SYSTEM_PROMPT` | ❌ 迁移已执行，存量库不会重跑；且改历史迁移是坏味道 |
| ② 让用户手改模板 | 写进文档，让用户在「系统设置」里自己加 | ❌ 修复不可靠，等于把 BUG 转嫁给用户 |
| **③ 代码侧追加（选它）** | `build_user_prompt()` 在模板文本之后拼一段常量 `MATCH_CONSTRAINTS` | ✅ 存量部署立即生效；AC-78 不破；模板仍可自定义 |

**硬约束定稿文案**（6 条，`context.py` 新增常量）：

```
## 判定硬约束（必须遵守，违反则整条结论无效）
1. 只能使用下面《可对照的基线目标》中列出的 target_id，不得编造、不得猜测未列出的 id。
2. 只有章节正文**明确提及或明确涉及**该目标时，才允许输出该目标的结论。
3. 若本章与清单中的**所有**目标都无关，必须输出 {"conclusions": []}；禁止为了「给出结论」而强行匹配。
4. 禁止以「本章未提及 / 未涉及某目标」作为依据输出该目标「未变更」的结论——「没提到」不等于「未变更」。
5. 每条结论可附 evidence：从章节正文**原样摘录**的一句原文（不得改写）；无法摘录就不要输出该结论。
6. 输出格式：{"conclusions": [{"target_type","target_id","label_type","confidence","rationale","relation","evidence"}]}，
   relation 取值 related | unrelated；与本目标无关就不要输出该目标（不要输出 relation=unrelated 的条目）。
```

**放置顺序**（顺序即注意力权重，不能随便换）：

```
template.user_prompt
  ↓
## 判定硬约束（6 条）
  ↓
## 可对照的基线目标（共 N 条：功能 a 条 / 功能点 b 条）
（清单：纯目标行）
  ↓
## 章节：<title>
<content>
```

### 2.3 清单规模摘要与截断

见 §1.3。要点：

| 要点 | 理由 |
|---|---|
| **摘要挂在段标题上，不进清单体** | 12.6 / 12.7 有 8 条「清单逐字节相同」的冻结断言（`test_baseline_description_context.py` / `test_structured_prompt.py`），表头放进清单体会全红；而摘要描述的本来就是「整段清单」，放标题更准 |
| 摘要写「共 N 条：功能 a / 功能点 b」，统计的是**索引全量** | 让「清单被砍 / 被截断」在 Prompt 里就可见，模型和排障者都能看到 |
| 省略行补「未列出的目标一律不得输出结论」 | 与硬约束第 1 条呼应，堵住「猜 id」 |
| 省略行也计入预算（放不下就再让一条目标） | 保证 `len(brief) <= 预算`，AC-282 可断言 |
| `stats.baseline_target_count`（T179） | 让「清单规模」进指标，不必再查库 |
| 规模 < 3 条时打 WARN（T179） | 早期预警「口径又收窄了」 |

**实现落点**：`context.baseline_summary(index)` 出摘要字符串，`build_prompt_prefix()` 把它拼在段标题上；
`render_baseline_brief()` 只负责目标行（保持既有逐字节契约）。
`engine` 用 `build_prompt_prefix()` 算前缀长度，截断告警因此自动把硬约束算进去（改造前手拼 `len()` 会少算 300+ 字符）。

### 2.4 落库前本地防呆（判定顺序写死）

`engine._process_chapter()` 里，既有两档分类**顺序与行为不变**，新规则插在中间：

```
① key not in index                    → 丢弃 OUT_OF_BASELINE（既有 AC-79，零改动）
② label_type == "new"                  → 丢弃 NEW_DROPPED（既有 AC-80，零改动）
③ relation == "unrelated"              → 丢弃 INCREMENTAL_MATCH_UNRELATED      ← 新增
④ rationale 是否定式（见下表）          → 丢弃 INCREMENTAL_MATCH_UNRELATED      ← 新增
⑤ evidence 非空且不是正文子串           → 丢弃 INCREMENTAL_MATCH_EVIDENCE_INVALID ← 新增
⑥ 其余                                 → 落库（既有）
```

| 规则 | 适用标签 | 判定 | 阈值 / 词表 |
|---|---|---|---|
| ③ 关系声明 | 全部 | `item.relation == "unrelated"` | 字段缺省视为 `related`（兼容旧模板与既有测试） |
| ④ 否定式理由 | `unchanged` / `affected` | `rationale` 含否定 / 推测词 | `未涉及`、`未提及`、`未提到`、`没有提到`、`不涉及`、`未说明`、`未明确`、`仅描述` |
| ⑤ 证据可验 | 全部（仅在给了 `evidence` 时） | 归一空白后不是 `chapter.content` 子串 | 双方都做 `" ".join(s.split())` |

**为什么 ④ 不适用于 `changed`**：`"原本未涉及该逻辑，本次新增"` 是合法的 changed 理由，含「未涉及」会被误杀。
而 `unchanged` / `affected` 的理由里出现这些词，就是「没提到也敢下结论」的确证。

**为什么不做「关键词零交集就丢」**：既有单测大量使用合成数据（章节讲「登录」、目标叫「下单」，见 `tests/incremental/helpers.py`），
关键词规则会成片误杀合法结论。误杀比放过一条垃圾结论更危险。

**词表要在测试里锁**：`test_ac_283` 用参数化把 8 个词各跑一遍，避免以后有人「顺手精简」。

### 2.5 目标名（后端）

```python
# service.py 新增，_target_names() 改为它的薄封装（避免两套查询逻辑）
def _names_for(session, pairs: Iterable[tuple[str, int]]) -> dict[tuple[str, int], str]:
    ...
```

| 落点 | 做法 | 注意事项 |
|---|---|---|
| `list_conclusions` | 收集当页 `(type, id)` → 一次查询 → 填 `target_name` | **走分页后**再查，只查当页 id |
| `get_analysis` | `item = _analysis_item(...)` 后，若 `stats.discarded` 非空则注入名字 | 必须**深拷贝** stats dict 再改，不污染 ORM 的 JSON 字段 |
| `list_analyses` | **不动** | 列表页不展示丢弃明细，注入会变 N+1 |
| `create_analysis` / `run_second_pass` | 它们内部也调 `get_analysis()`，自动获得名字 | 零额外改动 |

### 2.6 前端

```tsx
// incrementalMeta.tsx（纯函数，不引入组件）
export function targetLabel(type: string, id: number, name: string | null | undefined) {
  const label = TARGET_LABELS[type] ?? type
  return name ? `${label} · ${name}` : `${label} #${id}`
}
```

```tsx
// ProjectIncrementalDrawer.tsx（两处 render 各换成 3 行）
render: (_: unknown, row) => (
  <span
    data-testid={`incremental-conclusion-target-${row.id}`}
    title={`#${row.target_id}`}
  >
    {targetLabel(row.target_type, row.target_id, row.target_name)}
  </span>
)
```

**为什么不合并成一个组件**：两张表的 `row` 类型不同（`IncrementalConclusion` / `DiscardedConclusion`），
抽组件要多一层泛型/适配；纯函数足够，也避免 `ProjectIncrementalDrawer.tsx` 行数膨胀（`验证约定` §4.3 的 400 行阈值）。

---

## 3. 文件清单与改动量

| # | 文件 | 新建/改/不动 | 预估改动 |
|---|---|---|---|
| 1 | `app/baselines/approval.py` | **改** | `approved_entities()` 重写为黑名单口径，约 40 行 |
| 2 | `app/incremental/context.py` | **改** | 新增 `MATCH_CONSTRAINTS` 常量；`build_user_prompt` 插一段；`render_baseline_brief` 加表头 + 扣预算；`baseline_index` 返回值不变（规模进 stats 由 service 取） |
| 3 | `app/incremental/engine.py` | **改** | `_parse_conclusion` 解析 `relation`/`evidence`；新增 2 个丢弃码、1 个否定词表、1 个防呆函数；`_process_chapter` 插 3 个分支 |
| 4 | `app/incremental/schemas.py` | **改** | `ConclusionOut` 加 1 个字段 |
| 5 | `app/incremental/service.py` | **改** | `_names_for()`；`list_conclusions` 补名字；`get_analysis` 注入丢弃明细名字；`create_analysis` 写 `stats.baseline_target_count` |
| 6 | `web/src/api/index.ts` | **改** | 2 个 interface 各加 1 个字段 + `AnalysisStats` 加 1 个可选字段 |
| 7 | `web/src/pages/incrementalMeta.tsx` | **改** | 新增 `targetLabel()` 纯函数 + `DISCARD_LABELS` 加 2 条 |
| 8 | `web/src/pages/ProjectIncrementalDrawer.tsx` | **改** | 两处 `render` |
| 9 | `tests/incremental/test_approval_scope.py` | **新建** | AC-279 |
| 10 | `tests/incremental/test_prompt_constraints.py` | **新建** | AC-280 / 281 / 282 |
| 11 | `tests/incremental/test_match_guard.py` | **新建** | AC-283 / 284 / 285 / 289 |
| 12 | `tests/incremental/test_conclusion_target_name.py` | **新建** | AC-286 / 287 / 288 |
| 13 | `tests/e2e/test_incremental_match_fix_ui.py` | **新建** | AC-286 / 287 前台 |
| 14 | `tests/e2e/test_incremental_ui.py` | **改** | 1 条断言（§7.1-1） |
| 15 | `tests/baselines/test_review_items.py` | **改** | AC-137 段重写（§7.1-2，需用户确认） |
| 16 | `tests/incremental/test_baseline_brief.py` | **改** | 预算断言计入表头（§7.1-3） |

合计：**后端 5 改**、**前端 3 改**、**测试 5 新 + 3 改**。

---

## 4. 红线（零改动清单）

| # | 零改动 | 怎么验 |
|---|---|---|
| 1 | 表结构 / 迁移 | `git diff --stat app/models/ migrations/` 输出为空；`alembic heads` 仍为 `0030` |
| 2 | HTTP 错误码 | `git diff app/common/errors.py` 为空 |
| 3 | 越界丢弃（AC-79）与 `new` 丢弃（AC-80）的判定与顺序 | `-k "ac_79 or ac_80"` 全绿；`git diff -U0 app/incremental/engine.py` 里这两个 if 分支体逐行无改动 |
| 4 | 单章失败即整体失败 / 错误码 / `stats.failed_chapter_*` | `git diff app/incremental/service.py` 不出现 `_mark_failed` 与 `except` 块改动；`-k "analysis_status or llm_json"` 全绿 |
| 5 | 第二遍 / 产出 / 冲突链路 | `-k "second_pass or apply or conflict"` 全绿；`git diff app/incremental/second_pass.py app/incremental/apply.py` 为空 |
| 6 | `MockProvider` 七套默认响应 | `git diff app/llm/mock.py` 为空 |
| 7 | `llm_providers` / 模板 CRUD / 系统设置 | `git diff app/llm/ app/system/` 为空 |
| 8 | 列表接口不新增查询 | `list_analyses()` 的函数体无改动（`git diff` 该函数段为空） |
| 9 | Prompt 仍以模板 user_prompt 开头（AC-78） | `-k "ac_78 or ac_121"` 全绿 |
| 10 | 不引入前端测试框架 | `git diff web/package.json` 为空 |

---

## 5. 已裁决项（2026-12-02 用户拍板，执行期一律不得再问）

> **事实记录**：以下三条已由用户明确拍板，**不是待定项**。
> 后续任何窗口（含上下文丢失后重开）直接按「最终决定」执行，**不得再征询、不得改选**。
> 变更决策必须由用户显式提出，并同步修改本表与 `spec.md` §3.0、`tasks.md` §0。

| # | 裁决点 | 候选方案 | **最终决定** | 影响与后果（已接受） |
|---|---|---|---|---|
| ① | 候选清单口径 | A 修 `approved_entities()` 语义（驳回的出局、未审核的保留）<br>B 只做可观测，不改口径<br>C 改用基线快照 `structure_json` 当候选 | **A（已拍板）** | 会改 07 期测试点分析的同源口径，需按新口径重写 AC-135 / AC-137 的既有断言；本项目 `baseline_index(37281)` 由 1 条恢复为 28 条减被驳回 |
| ② | 前端 ID 展示 | A 名称 + `title` tooltip 带 ID<br>B 彻底不显示 ID<br>C 名称 + 尾部灰色小字 ID | **A（已拍板）** | 列表主文本只有业务名，不出现裸 `功能 #10096`；ID 仅悬停可见 |
| ③ | 无依据匹配的处理 | 丢弃（不落库，进丢弃明细）<br>只标记不丢 | **丢弃（已拍板）** | 规则 ③④⑤ 命中的结论一律不落库、只进 `stats.discarded`；「只标记」等于截图现象仍在列表里，已排除 |

---

## 6. 测试计划

| 层 | 文件 | 覆盖 AC | 说明 |
|---|---|---|---|
| 审核口径 | `tests/incremental/test_approval_scope.py`（新）+ `tests/baselines/test_review_items.py`（改） | 279 | 驳回的出局、未审核的保留、无轮次不过滤 |
| Prompt / 清单 | `tests/incremental/test_prompt_constraints.py`（新）+ `tests/incremental/test_baseline_brief.py`（改） | 280 / 281 / 282 | 硬约束文案、清单条数、截断禁止语与预算 |
| 防呆（纯函数 + 接口） | `tests/incremental/test_match_guard.py`（新） | 283 / 284 / 285 / 289 | 三条新规则 + 截图 golden |
| 接口 | `tests/incremental/test_conclusion_target_name.py`（新） | 286 / 287 / 288 | `target_name` 存在 / 删除回退 / 丢弃明细注入 |
| e2e 前台 | `tests/e2e/test_incremental_match_fix_ui.py`（新） | 286 / 287 | 表格出现名称、不出现 `功能 #<数字>` |
| e2e 回归 | `tests/e2e/test_incremental_ui.py`（改 1 条断言） | — | 展示口径变化 |

**测试条数预估**：后端 **+16 ~ +18**（1653 → 约 1670）；e2e **+2**（98 → 100）。

---

## 7. 验证命令

```powershell
# 0) 环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 1) 本期单测（依次）
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_match_guard.py -q
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_conclusion_target_name.py -q
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_baseline_brief.py tests\incremental\test_discards.py -q
.\.venv\Scripts\python.exe -m pytest tests\baselines\test_review_items.py -q

# 2) 相邻期回归（口径修复的影响面）
.\.venv\Scripts\python.exe -m pytest tests\test_points -q
.\.venv\Scripts\python.exe -m pytest tests\incremental -q

# 3) 后端全量（必须 ≥ 1653 且全绿）
.\.venv\Scripts\python.exe -m pytest -n auto -q

# 4) 前端构建 + lint（必须 0 errors，warning 不新增）
cd web; npm run build; npm run lint

# 5) e2e（必须 ≥ 98 且全绿）
.\.venv\Scripts\python.exe scripts\run_e2e.py

# 6) 迁移 head 复核（必须 0030）
.\.venv\Scripts\python.exe -m alembic heads
```

---

## 8. 实施中可能踩的坑（预判）

| # | 坑 | 表现 | 对策 |
|---|---|---|---|
| 1 | `stats` 是 ORM 的 JSON 列，直接改会标脏 | 只读接口里 session 被 flush / 或下次 commit 写回 | 注入名字前 `copy.deepcopy(analysis.stats)`，只改副本 |
| 2 | `test_discards.py::test_ac_79` 的丢弃条数被新规则改写 | `discarded_count` 从 1 变 2 | 该用例 rationale 是「接口新增字段」，不含否定词 → 预期不变；若变了先看是不是 `relation` 缺省被误判成 unrelated |
| 3 | `approved_entities` 改成黑名单后，07 期测试点用例红 | `tests/test_points/**` | 先判断「新口径是否更正确」，再决定是改代码还是**显式**告知用户改断言 |
| 4 | `evidence` 中文全角空格 / 换行导致子串对不上 | 合法结论被丢 | 双方先归一空白；测试里准备带换行的正文用例 |
| 5 | 表头把清单挤出预算 | 目标条数下降 | 表头先扣预算；AC-281 断言总长 |
| 6 | e2e 断言 `功能 #999999` 也变空 | 回退分支没写 | 回退分支 `name ?? \`${label} #${id}\`` 必须保留，并写进 ac_286 |
| 7 | `render` 里用 `dataIndex: 'target_id'` 拿不到 `target_name` | 名称永远空 | 第二参数 `row` 拿整行（既有代码已经是 `(_: unknown, row)` 形式） |
| 8 | `list_conclusions` 的 `IN` 查询在 200 行时参数过多 | 极少数方言报错 | 本项目 MySQL，200 个参数无压力；仍按「当页 id 去重后再查」实现 |
| 9 | 前端 lint `react(only-export-components)` | warning 增长 | `targetLabel` 放 `incrementalMeta.tsx`（该文件已混有非组件导出，属既有形态） |
| 10 | 后端改完没重启 8000 | e2e / 手工验证拿不到新字段 | `scripts/run_e2e.py` 会自动起 8001；手工验证前先重启 |
