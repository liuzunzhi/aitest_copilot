# 15.6 期 · 增量分析「精准比对」证据与纠错闭环 · 技术方案（plan）

> 配套 `spec.md`（范围与 AC-433 ~ AC-457）、`tasks.md`（任务拆分）。
> 方案推演稿（已定稿）：`.trae/documents/15.6-evidence-and-remedy.md`。
> **15 条决策点已于 2026-12-17 由用户全部拍板**（spec §3.0.1）——执行期不再征询。

---

## 1. 【用户点名的问题】逐条正面回答

### 1.1 「模型判错了，用户既看不到证据、也不能撤销」——怎么补？

**拆成三件事，各有载体**：

| 子问题 | 本期的答案 | 载体 |
|---|---|---|
| 看不到证据 | 抽屉③段显示**需求侧原文（命中行高亮）** + **模型这一轮看到的候选清单（80 条可展开，命中的那条高亮）** | 新表 `incremental_match_candidates` + `context_text` 放宽 + `hit_line_index` |
| 看不懂路径 | 抽屉④段每个跳挂**该跳置信度**，低于阈值的跳**标红** | `hop_confidence` 列 + 阈值后端下发 |
| 不能撤销 | 主表每行加【撤销】按钮 → 二次确认 → 标签失效 + 行归档 + 审计留痕 | 新端点 `POST .../match-results/{id}/revoke` |

### 1.2 「撤销为什么不能直接调 `clear_label`？」

**因为会留「游离标签」**（spec §1.4 的机制图）：
直接清标签 → `incremental_labels` **映射行没了** → 产出段的 `clear_previous`
（[apply.py:180](file:///d:/aitest_copilot/app/incremental/apply.py#L180)，靠 `JOIN IncrementalLabel` 找标签）
**再也找不到这条标签** → 标签永远留着 → 越积越多。

所以撤销端点**必须先查映射行**，再走 `clear_label` 置 `cleared`，
**映射行保留**（选项 i，与 `settle_round` / `clear_previous` 同款口径）。

### 1.3 「候选清单为什么不直接放结果行？」

**因为它是「这一轮的模型输入」，不是「某一行的证据」**（D1 方案 B）：
一轮 100 实体共用同一份清单（66~80 条）→ 按行存 = 8000 条**逐字节相同**的副本。
落**每轮一份**（新表 + `analysis_id` 唯一索引）→ 1 份，且「这行到底看到了什么」**可回答**。

### 1.4 「逐跳置信度为什么不直接存一个总值？」

**因为用户要判断的是「哪一跳不可信」**：
总值 0.62 说不清是「第一跳就虚」还是「最后一跳才虚」。
逐跳数组（`[{chapter_id, confidence}]`）与 `graph_path` **一一对应**，
前端可以**逐跳标红**——这正是 AC-446 要的。

### 1.5 「阈值到底用哪个？0.70 还是 0.50？」

**两个不同的数，管两件不同的事**（D3b）：

| 阈值 | 值 | 管什么 | 在哪 |
|---|---|---|---|
| `low_confidence_threshold` | **0.70** | **行级**置信度 → 「⚠ 待人工确认」Tag | 主表【置信度】列 |
| 闸② `min_path_confidence` | **下游 = 配置值或 `None`**、**上游 = 0.50** | **路径**置信度 → 某跳标红 | 抽屉④段 |

**两条都由后端下发**（前端零硬编码）——**尤其不能把 0.70 拿去标路径**，
也不能把 0.50 拿去判行级。

### 1.6 「为什么撤销后 `category` 不改回 `new`？」

**结果行是「模型当时判成什么」的历史事实**（D6）：
改成 `new` = **篡改历史**。下次有人查「这轮模型把文件分享判成了什么」会得到假答案。
撤销 = 「我不同意这个结论」→ 标签失效（`cleared`）+ 行归档（`archived`），
**事实不变**（与 `clear_previous` 重跑时的既有语义一致）。

---

## 2. 技术方案

### 2.1 决策一：撤销端点（`T265`）

#### 2.1.1 端点契约

```
POST /api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/{result_id}/revoke
→ 200 {"revoked": true, "result_id": 123, "label_id": 456}
```

**为什么响应这么小**：撤销后前端要做的只是**刷新主表**（该行会消失）。
**不返回标签对象**（前端不需要渲染它）——**响应形状与 `apply` 的 `ImpactReviewOut` 同款极简**。

#### 2.1.2 权限口径的冲突与解法（**本期唯一的「动既有文件行为」**）

**冲突**：
- 撤销端点要的口径 = **成员可写、访客 403**（[ensure_match_member_writable](file:///d:/aitest_copilot/app/incremental/service.py#L3025)）；
- 但 `clear_label` 内部调 [\_ensure_admin](file:///d:/aitest_copilot/app/baselines/service.py#L142)（**限项目管理员**）。

**三个方案对比**：

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| A | 撤销端点**自己实现**清除逻辑（复制 `clear_label` 的状态机） | 不动既有文件 | **复制粘贴**——两套逻辑必然漂移；违反 DRY |
| B | 撤销端点**要求项目管理员** | 零改动 | **与【应用变更】口径不一致**（成员能固化、不能撤销）→ 用户会觉得「刚能固化就不能撤」 |
| **C（采纳）** | **`clear_label` 加一个内部参数 `skip_permission_check`（默认 `False`）**，撤销端点传 `True` | **零逻辑复制**；**既有调用方零改动**（默认 `False` → 行为逐字不变）；权限在**端点层**统一判 | **动了 `app/baselines/service.py`**（一个签名 + 一个 `if`） |

**✅ 选 C**。具体形态：

```python
def clear_label(
    session: Session,
    *,
    project_id: int,
    label_id: int,
    actor: User,
    clear_reason: str | None,
    clear_note: str | None,
    skip_permission_check: bool = False,   # ← 新增（默认 False = 既有行为逐字不变）
) -> BaselineLabel:
    _ensure_writable_project(session, project_id)
    if not skip_permission_check:
        _ensure_admin(session, project_id=project_id, actor=actor)
    ...  # 其余逻辑逐字不动
```

> **为什么默认 `False` 而不是 `True`**：默认 `True` 会让**所有既有调用方**变成「成员可清标签」——
> 那是一次**静默的权限放宽**。默认 `False` → **既有行为逐字不变**，只有撤销端点这一个新调用方显式传 `True`。

#### 2.1.3 服务层实现骨架

```python
def revoke_match_result(
    session: Session, *, project_id: int, analysis_id: int, result_id: int, actor: User
) -> dict:
    # ① 权限与存在性（顺序钉死）
    permissions.ensure_writable_project(session, project_id)          # 404 / 409
    ensure_match_member_writable(session, project_id=project_id, actor=actor)  # 403
    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)  # 404
    row = session.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.id == result_id,
            IncrementalMatchResult.analysis_id == analysis_id,
        )
    )
    if row is None:
        raise IncrementalAnalysisNotFound("匹配结果不存在")
    # ②a **类别前置校验**（评审修订 P1-5）
    #     主表只收 changed / affected；new 行走 Tab ② 的草稿通道，
    #     没有「受影响」映射可撤 → 直接 404（**不新增错误码**，N2）
    if row.category not in ("changed", "affected"):
        raise IncrementalAnalysisNotFound(
            "该行是新增类（new），不在主表，无可撤销的『受影响』映射"
        )

    # ② 查映射行（**只撤与该行 category 一致的标签**）
    mapping = session.scalar(
        select(IncrementalLabel).where(
            IncrementalLabel.analysis_id == analysis_id,
            IncrementalLabel.target_type == row.matched_target_type,
            IncrementalLabel.target_id == row.matched_target_id,
            IncrementalLabel.label_type == row.category,
        )
    )
    if mapping is None:
        raise IncrementalAnalysisNotFound("该行没有可撤销的「受影响」映射")

    # ③ **先归档结果行**（**不改 category**，D6）
    #    —— **必须排在 clear_label 之前**：clear_label 内部会 commit，
    #    归档放在它后面就落进「下一个事务」，中间态就出现了。
    row.status = "archived"
    session.flush()

    # ④ 走既有 clear_label（D5：misjudged）
    #    它内部的 session.commit() 会把**③ 的归档**与**标签清除**一起提交。
    label = baseline_service.clear_label(
        session, project_id=project_id, label_id=mapping.baseline_label_id,
        actor=actor, clear_reason="misjudged", clear_note=None,
        skip_permission_check=True,     # ← 权限已在 ① 判过
    )

    # ⑤ 独立审计（**在 clear_label 的 commit 之后**写 → 需要再提交一次）
    write_audit(
        session, "incremental.match.revoke",
        actor_id=actor.id, actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_match_result", target_id=row.id,
        before_data={
            "category": row.category,
            "matched_target_type": row.matched_target_type,
            "matched_target_id": row.matched_target_id,
            "confidence": float(row.confidence),
            "reasons": list(row.reasons or []),
            "guard_note": row.guard_note,
        },
        after_data={"label_status": label.status, "result_status": row.status},
        reason="misjudged",
    )
    session.flush()
    session.commit()          # ← 审计单独提交（③ 归档 + ④ 标签已在上一个 commit 里）
    return {"revoked": True, "result_id": row.id, "label_id": label.id}
```

> **⚠️ 事务边界的实读结论（2026-12-17 用户 Review 时实读确认）**
>
> `clear_label` 的 `session.commit()`（[baselines/service.py:1433](file:///d:/aitest_copilot/app/baselines/service.py#L1433)）
> commit 的**就是调用方传进来的那个 `session` 对象**（不是另开连接）。
> → **「归档放 `clear_label` 之前」可以让两者进同一个事务**，中间态被消除。
>
> | 步骤 | 事务归属 |
> |---|---|
> | ① 权限 / 存在性校验 | 读，无写入 |
> | ② 查映射行 | 读，无写入 |
> | **③ 归档结果行**（`row.status = 'archived'` + `flush`） | **与 ④ 同一个 commit** |
> | **④ `clear_label` 清标签**（内部 `session.commit()`） | **commit #1**：③ 归档 + 标签清除 + `baseline.label.clear` 审计 |
> | ⑤ `incremental.match.revoke` 审计 | **commit #2**（`session.commit()`） |
>
> **残余的极小窗口**：commit #1 成功后、commit #2 失败 → **标签已清 + 行已归档，但撤销审计缺失**。
> **影响评估**：业务状态**完全正确**（用户看到的就是「撤销生效了」），只是**少了留痕**。
> **为什么不把它也塞进 commit #1**：⑤ 的 `before_data` 需要 `label.status`（**要等 ④ 跑完才知道**），
> 而 ④ 的 commit 在函数内部、无法延后。
> **兜底**：⑤ 失败 → 整笔撤销**不会报错回滚**（标签已清、行已归档），**只丢审计**；
> T265 的用例要**显式覆盖「撤销成功后两条审计都在」**（`baseline.label.clear` + `incremental.match.revoke`）。
>
> **T271 收尾时把这条事务边界写进收官总结。**

#### 2.1.4 幂等与错误码

| 情形 | 结果 |
|---|---|
| 重复撤销 | `clear_label` 抛 `LabelAlreadyCleared` → **409**（AC-434） |
| 标签已不存在 | `LabelNotFound` → 404 |
| 结果行无映射 | `IncrementalAnalysisNotFound` → 404（**同码复用**，语义偏差已登记） |
| 访客 | `GuestNotAllowed` → 403 |
| 非成员 | `NotProjectMember` → 403 |

### 2.2 决策二：候选清单落库（`T260`）

#### 2.2.1 落库时机与形态

**落库点**：[service.py:2670](file:///d:/aitest_copilot/app/incremental/service.py#L2670) 装配完 `candidates` 之后、
写结果行之前（**同一个事务**）。

```python
# 装配完 candidates 之后
candidate_snapshot = match_context.serialize_candidates(candidates)
session.add(
    IncrementalMatchCandidate(
        analysis_id=analysis.id,
        payload=candidate_snapshot,
        candidate_count=len(candidates),
    )
)
```

**序列化形态**（`payload` 是 JSON 字符串）：

```json
[
  {
    "target_type": "function",
    "target_id": 123,
    "name": "账号密码登录",
    "description": "用户输入账号密码完成登录",
    "function_name": "登录",
    "module_name": "登录模块",
    "source_chapter": "2.1 登录流程",
    "is_entry": false,
    "is_ops_side": false
  }
]
```

**字段与 [match_prompt.py:175](file:///d:/aitest_copilot/app/incremental/match_prompt.py#L175) 的 `MatchCandidate` 逐字对齐**——
**多两个 `is_entry` / `is_ops_side`**（L2 预标记），前端**不必再判断**。

#### 2.2.2 为什么新增 `serialize_candidates` 而不是直接 `dataclasses.asdict`

| 方案 | 问题 |
|---|---|
| `dataclasses.asdict(candidates)` | 简单，但**字段集跟着 `MatchCandidate` 漂**——将来加一个字段，存档格式就变了，**历史行的解读口径会不一致** |
| **手写序列化函数（采纳）** | **显式列出要存的字段**（9 个）——存档格式**冻结**；`MatchCandidate` 将来加字段**不影响**历史存档 |

**✅ 采纳手写 `serialize_candidates`**：它是**「存档格式的定义」**，不是「对象的 dump」。

#### 2.2.3 唯一索引与「重跑」语义

`uk_imatchcand_analysis (analysis_id)` —— **一轮一份**。
**重跑同一分析**（`scope-run` 再跑一次）会**撞唯一索引** →
处理：**先 `DELETE` 该 `analysis_id` 的旧行再插**（**只删本轮的存档行**，不是业务数据）。

> **⚠️ 与「不物理删除任何行」（N10）的关系**：N10 说的是**业务数据**（标签 / 结论 / 草稿 / 结果行）。
> 候选清单是**纯派生存档**（同一轮重跑会**重新生成**），删掉旧的再存新的**不丢任何事实**——
> 但为保险起见，**T260 必须实测「同一 analysis_id 跑两次」的用例**，
> 且 **R3 红线要写成「除候选清单存档表外，全量 diff 无 `DELETE FROM`」**。

#### 2.2.4 读侧（详情接口）

```python
# get_match_result 里（同源 join，**不是 N+1**）
snapshot = session.scalar(
    select(IncrementalMatchCandidate.payload).where(
        IncrementalMatchCandidate.analysis_id == analysis_id
    )
)
item["candidate_snapshot"] = json.loads(snapshot) if snapshot else []
```

**查不到 → `[]`**（存量批次）→ 前端显示「本批无候选清单存档」（**不 500**）。

### 2.3 决策三：结果行落库（`T261`）

#### 2.3.1 `context_text` 的写入放宽（D2）

**改一行**（[service.py:2739](file:///d:/aitest_copilot/app/incremental/service.py#L2739)）：

```python
# 今天
context_text = None
if outcome.category == "new":
    ...  # 算 ai_description / ai_status
    context_text = _context_envelope(...)

# 15.6 之后
ai_description, ai_status = "", "skipped"
if outcome.category == "new":
    ...  # 原逻辑不变
context_text = _context_envelope(
    contexts.get(outcome.entity_name),
    ai_description=ai_description,
    ai_status=ai_status,
)
```

**`changed` / `affected` 行**：`raw_context` / `context_lines` 有值，
`ai_description=''` / `ai_status='skipped'`（**AI 两段恒空**）。

#### 2.3.2 `hit_line_index` 的来源（**评审修订 P0-1 / P0-2**）

> **⚠️ 评审发现的口径错误（原方案作废）**：
> 原方案写 `hit_index = index - start + 1`（「命中行在窗口内的 1-based 相对位置」），
> 且假定 `hit_line_index` 是「**原文里**的行号」。
> **两个都不成立**：
> ① `raw_context` 是**重组过的文本**（表头被挪到最前、原表头行被跳过、还可能被
> `CONTEXT_MAX_LENGTH` 截断）→ **`context_lines`（原文窗口范围）与 `raw_context`
> （重组后的块）不是同一个坐标系**；
> ② 表格行与普通行的偏移**不同**（表头多占一行且原位被跳过）→ 「跟着挪」这句无法落成公式。
>
> **✅ 修订后的口径**：
> **`hit_line_index` = 命中行在 `raw_context` 块里的 1-based 行号**，
> 由 **`build_context` 直接返回**（它在函数内部最清楚 `parts` 的真实构成）。

**必须在 `build_context` 阶段一起算**——它和 `raw_context` **同源**（同一个 `parts` 列表）。

**方案对比**：

| 方案 | 做法 | 问题 |
|---|---|---|
| A | 落库时**从 `context_lines` 反推**命中行 | **推不出来**——`context_lines` 是**原文窗口范围**，与 `raw_context` 不是同一坐标系；且表格行偏移不同，无统一公式 |
| B | 让调用方按「普通行 / 表格行」分别算偏移 | **公式分叉**——两种情况各写一遍，**必然漂**；且漏了「表头被 `CONTEXT_MAX_LENGTH` 截断」的第三种情况 |
| **C（采纳）** | **`build_context` 直接返回命中行在 `parts` 里的下标** | 函数内部构造 `parts` 时**顺手就知道**命中行落在第几段 → **统一公式，无偏移判断** |

**✅ 采纳 C**：

```python
# app/incremental/match_context.py
def build_context(lines, index) -> tuple[str, int, int, int]:
    """采集命中行的原文上下文（±3 行）。

    返回 `(raw_context, start_line, end_line, hit_line_index)`：
    - `start_line` / `end_line`：**原文**里的窗口范围（1-based）；
    - `hit_line_index`：**命中行在 `raw_context` 块里的 1-based 行号**。
    """
```

> **⚠️ 实施落点（T261 实跑后修正）**：上面这个 4 元组签名**没有直接改**
> `build_context`——它是 15.5 期（T254）的既有接口，既有测试按 3 元组解包，
> 改签名会让**既有测试全红**（R19「既有测试只改 1 条」）。
> **实改为**：新增 `build_context_detail`（4 元组，**唯一算法出处**），
> `build_context` 变成**兼容层**（内部调 `build_context_detail` 再丢掉第 4 项）。
> → **命中行号仍只有一处算法**，既有调用方零改动。

**命中行在 `parts` 里的下标怎么算**（函数内部）：

- 构造 `parts` 时**记录命中行落在第几段**（`parts` 是逐行 `append` 的，天然有序）；
- 命中行被 `CONTEXT_MAX_LENGTH` 截断掉时 → **`hit_line_index = 0`**（定位不到，前端不高亮）；
- **表格行**：表头 `append` 在最前 → 命中行的段号**自动 +1**，**不需要任何特判**。

**⚠️ 与 `context_lines` 的关系（两者口径不同，别混）**：

| 字段 | 坐标系 | 用途 |
|---|---|---|
| `context_lines.start` / `.end` | **原文**的窗口范围（1-based） | 「这段原文在原章节的哪几行」 |
| `hit_line_index` | **`raw_context` 块内**的行号（1-based） | 「高亮块里的第几行」 |

**→ 前端高亮用 `hit_line_index`（拆 `\n` 后的下标），不用 `context_lines`。**

#### 2.3.3 `hop_confidence` 的来源（**评审修订 P0-3：引擎侧没有，本期要加**）

> **⚠️ 评审发现的判断错误（原方案作废）**：
> 原方案写「**引擎侧已经有了**（`graph_walk.WalkPath.path_confidence`），只是没落到结果行」。
> **实读结论：不成立**——
> [graph_walk.py:263](file:///d:/aitest_copilot/app/incremental/graph_walk.py#L263) 的 `walk` 里
> `new_confidence = confidence * edge.confidence` **只保留终点值**，
> `WalkPath` 只有**一个** `path_confidence`（整条路径的连乘值），**没有逐跳的中间值**；
> [match_scope.py:129](file:///d:/aitest_copilot/app/incremental/match_scope.py#L129) 的 `_merge_best`
> 存的 `confidence` 字典也是「**章节 → 终点连乘值**」，**不是逐跳**。
>
> **✅ 拍板方案 A**：**改 `graph_walk` 加字段**——`WalkPath` 加
> `hop_confidences: tuple[Decimal, ...]`，在 `walk` 里**顺带记录**每一跳的累计值。
>
> **改的是「加字段」不是「改算法」**：BFS 逻辑 / 断环计数 / 连乘语义 / 剪枝口径**零改动**。

**方案对比**：

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| **A（拍板采纳）** | `WalkPath` 加 `hop_confidences: tuple[Decimal, ...]`（`walk` 里逐跳记录累计值） | **逐跳值是真逐跳**（每跳的累计连乘）；**连乘语义与既有 `path_confidence` 完全一致**（末位元素 == `path_confidence`）；加法式改动 | 破「`graph_walk.py` 零改动」红线 → **红线改为「只允许加字段，不改算法」** |
| B | 不改引擎：用 `graph_path` 的章节 id 逐个回查边置信度 | 不破红线 | **做不到**——`WalkPath.chain` 里的边是**引擎内部**的，落库时拿不到；回查快照边表也无法还原「同一条路径的边序列」 |

**✅ 采纳 A**。`walk` 里的记录点（**只加一行，不动算法**）：

```python
# app/incremental/graph_walk.py —— walk() 里 new_chain 的同一处
new_chain = chain + (edge,)
new_hop_confidences = hop_confidences + (new_confidence,)   # ← 只加这一行
```

> **⚠️ 实施落点（T261.1 实跑后修正）**：上面这行「队列里带着逐跳值」**没有采纳**——
> 那要让 BFS 队列从 5 元组变 6 元组（构造 / 解包 / 追加**三处**都动），
> **算法行的 diff 会变大**，与 Z21「加字段 + 一行记录」的意图不符。
> **实测改成**：`WalkPath` 构造时由**已有的边链**推导累计值
> （`_cumulative_confidences(new_chain)`，**一行**）——
> 边链里本来就有每条边的置信度，累计值由它算出，
> **BFS / 断环 / 连乘 / 剪枝一行都不动**，末位仍**恰好等于** `path_confidence`。

**落库形态与 `graph_path` 对齐**：

```python
# service.py 落库时
chain = scope.path_for(outcome.root_chapter_id)
hops = scope.hops_for(outcome.root_chapter_id)   # tuple[dict, ...] 或 None
graph_path=list(chain) if chain else None,
hop_confidence=list(hops) if hops else None,      # 与 graph_path 一一对应
```

> **⚠️ 实施落点（T261.1 实跑后修正）**：`hops` 与 `graph_path` **同样含根**
> ——链里含根（`(10, 20, 30)`），逐跳明细也含**根那一跳**
> （`chapter_id=根`、`confidence=1.0`、还没走边）。
> → 这样 `hops[i].chapter_id == graph_path[i]` **逐位相等**（AC-442）。
> 引擎侧的 `WalkPath.hop_confidences` 则**只含走过的边**（长度 == `hops`）——
> **两个数组长度不同是刻意的**：一个是「边链的累计值」，一个是「落库的逐跳明细」。

**「逐跳累计值」的语义**（D3 的关键点）：
`hops[i].confidence` = **从根到第 i 跳的累计连乘置信度**，
**不是**第 i 跳那条边的单边置信度。
→ 末位元素**恰好等于** `WalkPath.path_confidence`（**既有语义，不新造**）。
→ **单测钉住**：`hop_confidence[-1].confidence == path_confidence`（引擎层断言）。

> **⚠️ 与 `graph_path` 的方向对齐**：`graph_path` 是 `chain`（根 → 章），
> `hops` 必须**同方向、同长度**——`hops[i].chapter_id == graph_path[i]`（AC-442）。

### 2.4 决策四：详情端点加字段（`T262`）

| 字段 | 类型 | 后端来源 | 前端类型 |
|---|---|---|---|
| `candidate_snapshot` | `list[dict]` | 新表 `payload`（按 `analysis_id` 查） | `MatchCandidateSnapshotItem[]` |
| `hit_line_index` | `int \| null` | 结果行新列（**`raw_context` 块内行号**，见 §2.3.2） | `number \| null` |
| `hop_confidence` | `list[dict] \| null` | 结果行新列 | `MatchHopConfidence[] \| null` |
| `path_confidence_threshold` | `float \| null` | **闸②实际生效值**（下游=配置值或 None；上游=0.50） | `number \| null` |
| **`context_lines`** | **`dict \| null`** | **`context_text` 信封**（**评审修订 P0-1：此前根本没返回**） | **`{ start: number; end: number } \| null`** |

> **P0-1 修订（`context_lines` 必须补）**：
> 实读 `_match_context_fields`（[service.py:3453](file:///d:/aitest_copilot/app/incremental/service.py#L3453)）
> 只解了 `raw_context` / `ai_description` / `ai_status` —— **`context_lines` 没解**，
> `MatchEntityDetailOut` 也**没有这个字段**。
> → **本期必须补**：`_match_context_fields` 加解 + `MatchEntityDetailOut` 加字段。
> **这是 `hit_line_index` 的基座**——两者是**不同坐标系**（§2.5.1 的对照表）。

> **`path_confidence_threshold` 的取法**（D3b）：
> - **下游**：`load_diffusion_config(session).min_path_confidence`（**默认 `None`** → 不标红）；
> - **上游**：`upstream_config.min_path_confidence`（**固定 0.50**）。
>
> **但一条结果行可能来自任一方向**——`graph_path` 的方向从结果行本身看不出来
> （`ScopeExpansion.direction_for` 在**服务端**有，但没落库）。
>
> **解法**：**落库时就把该行用到的阈值一起记**——在 `hop_confidence` 的 JSON 里
> **多带一个 `threshold` 字段**？**不行**（那是逐跳数组，不该混阈值）。
>
> **✅ 最终方案**：**详情响应顶层多一个字段 `path_confidence_threshold`**，
> 取值 = **该行所在方向的闸② 实际生效值**。
> 取值的判定：`hop_confidence` 落库时**同时记下方向**——
> **在 `hop_confidence` 的每一条里加 `direction`？** 不行（污染逐跳数组）。
>
> **✅ 改为**：`ScopeExpansion.hops_for()` 返回的元组里，
> **每跳的 `confidence` 是连乘值**；方向由 `ScopeExpansion.direction_for(chapter_id)` 判定
> （服务端有，`expand_scope` 内部就能拿到）→ **落库时把方向记进 `guard_note`？** 不行（那是护栏留痕）。
>
> **✅ 最终最终方案**：**结果行加第四个字段**？D12 说 0041 一条迁移吃三组，但**列数没锁死**——
> `hop_confidence` 的 JSON **第一版就带 `direction`**：
> ```json
> [{"chapter_id": 52867, "confidence": 0.85, "direction": "downstream"}]
> ```
> **「逐跳数组的每一条带方向」是合理的**——方向是**这条链的属性**，不是「阈值」的属性。
> 详情接口据此取对应方向的阈值下发：`downstream` → `min_path_confidence`（或 `None`）、
> `upstream` → `0.50`。

> **⚠️ 契约脚本的字段组**：`MatchEntityDetailOut` 加 **5 个字段**（`candidate_snapshot` /
> `hit_line_index` / `hop_confidence` / `path_confidence_threshold` / `context_lines`）→
> `EXPECTED_PAIRS` 31 → **32**（**同名字段组 +1**，不是 +5）。
>
> **⚠️ 实施落点修正（T262 实跑后）**：上面「加 5 个字段 → 字段组 +1」的**说法有误**——
> `MatchEntityDetailOut` ↔ `MatchEntityDetail` 本来就是**同一对**，加字段只影响
> **组内字段名核对**（组数不变）。真正让 `EXPECTED_PAIRS` 31 → 32 的是
> **新增 `MatchRevokeOut` ↔ `MatchRevokeResult` 这一对**
> （后端 schema 在 T265 加、前端接口在 T266 加，**T262 补进 PAIRS**）。

> **⚠️ `path_confidence_threshold` 为 `None` 的语义**：前端**一律不标红**（不是标红全部）。

### 2.5 决策五：抽屉③段 / ④段（`T263` / `T264`）

#### 2.5.1 ③段「需求侧原文 + 命中行高亮」

```
┌ 需求侧原文 ─────────────────────────────┐
│ 【表头】接口名 | 方法 | 变更类型 | 说明   │
│ /file/recycle/list | POST | 新增 | ...   │  ← 命中行高亮
└──────────────────────────────────────────┘
```

**命中行高亮的实现**：
`raw_context` 是**一个多行字符串**（`\n` 分隔），
`hit_line_index` 是**命中行在 `raw_context` 块里的 1-based 行号**（**不是原文里的行号**——见 §2.3.2 的口径澄清）。
前端：按 `\n` 拆行 → 第 `hit_line_index` 行加高亮样式。
`hit_line_index` 为 `0`（命中行被长度截断，定位不到）→ **不高亮**。

> **⚠️ 两个坐标系别混**（评审修订 P0-1）：
> - `context_lines.start` / `.end` = **原文**窗口范围（1-based）→ 用于「这段在原章节的哪几行」；
> - `hit_line_index` = **`raw_context` 块内**行号（1-based）→ **前端高亮只用这个**。
>
> **P0-1 修订**：`context_lines` 此前**根本没在详情端点返回**
> （`_match_context_fields` 只解了 `raw_context` / `ai_description` / `ai_status`，
> `MatchEntityDetailOut` 也没这个字段）→ 本期**必须补上**：
> `_match_context_fields` 加解 `context_lines` + `MatchEntityDetailOut` 加 `context_lines` 字段。
> **契约脚本的 `EXPECTED_PAIRS` 仍是 32**——`MatchEntityDetailOut` 是 `MatchEntityOut` 的**子类**，
> **同一对**，只是多一个字段名（**字段名对不上契约脚本会报红**）。

**空态**：`raw_context` 为空（存量行）→ 显示「无上下文（该批次之前的结果）」（AC-444）。

> **⚠️ 实施落点修正（T263 实跑后）**：上面写「`hit_line_index` 为 `0` → 不高亮」——
> **落库侧已改成 `NULL`**（T261：命中行被长度截断 → 落 `NULL`，不是 `0`；
> `0` 不是合法的块内行号，前端拿 `0` 会指向「第 0 行」）→
> 前端判定改为 **`null` 或越界 → 不高亮**（不猜）。
> **命中行高亮只用 `hit_line_index`**，**不碰** `context_lines.start` / `.end`
> （那是**原文**窗口范围，与 `raw_context` 块**不是同一个坐标系**——P0-1 / P0-2）。

#### 2.5.2 ③段「候选清单折叠 + 命中的那条高亮」

| 状态 | 显示 |
|---|---|
| 折叠（默认） | 「模型这一轮看到的候选清单（**80 条**）· 展开」 |
| 展开 | 全部候选逐条列出；**`matched_target_id` 命中的那条高亮** |

**为什么默认折叠**：80 条全展开会把抽屉撑爆（性能 + 可读性双输）。

**「命中高亮」的匹配键**：`(target_type, target_id)` 与 `row.matched_target_type` /
`row.matched_target_id` 比对——**不是**按名字（名字会重复）。

> **⚠️ 实施落点修正（T263 实跑后）**：
> ① **空态文案**：原计划没写空态口径 → 实测「本批无候选清单存档」（**存量批次**没有清单存档）。
>    **断言必须逐字相等**（`to_have_text`）——`to_contain_text` 挡不住
>    「文案后面多几个字」（变异测试实测：改字后 `to_contain_text` **照样通过** → 假绿）。
> ② **e2e 文件独立成文件** `tests/e2e/test_match_context_drawer_ui.py`
>    （`test_match_evidence_ui.py` 是 T267 的，合并会覆盖别人的用例；
>    **各 Task 独立文件不合并**——与 T266 同一处置）。
> ③ **`seed_match_results` 扩三列**（`context_text` / `hit_line_index` / `hop_confidence`）
>    ——原计划只写「新增 `seed_match_candidates(...)`」，但**测命中行高亮必须先造出带原文块的行**。

#### 2.5.3 ④段「逐跳置信度」

```
[起点 0.85] 2.1 账号密码登录 → [第 1 跳 0.62] 2 登录模块
```

**每个 Tag 后挂置信度**；**低于 `path_confidence_threshold` 的跳标红**。
`path_confidence_threshold` 为 `None` → **一律不标红**。

**⚠️ 与行级 `low_confidence_threshold` 的变量名必须分开**：
- `lowConfidenceThreshold`（0.70，行级，主表用）
- `pathConfidenceThreshold`（闸②，抽屉④段用）

**契约脚本的 grep 断言（R17）**：前端源码里**零硬编码** `0.5` / `0.7`。

> **⚠️ 现状**：[MatchAnalysisPanel.tsx:1198](file:///d:/aitest_copilot/web/src/pages/MatchAnalysisPanel.tsx#L1198)
> 有 `tree?.low_confidence_threshold ?? 0.7` ——**这个 `0.7` 是兜底默认值**（tree 没加载时用）。
> **R17 的 grep 断言必须允许这一处**（它是**后端下发失败时的兜底**，不是「硬编码阈值」）。
> **更稳妥的做法**：本期把这一处的兜底也**去掉**（tree 没加载时主表本来就没数据）→
> **T264 顺带把它清掉**，让 grep 断言能零例外。

> **⚠️ 实施落点修正（T264 实跑后）**：
> ① **兜底去掉后，`MatchEntityTable` 的 prop 类型必须改 `number | undefined`**
>    （否则 `tsc -b` 编译不过）——**阈值未下发时一律不标红**
>    （不拿「猜的阈值」判用户的结论，比不判更糟）；
> ② **R17 的 grep 口径必须「去注释 + 词边界」**：
>    原写的 `Select-String -Pattern "0\.5|0\.7"` **会误伤**
>    `MatchChapterTree.tsx` 的 `opacity: 0.55`（**`0.5` 是 `0.55` 的子串**）
>    → 误伤会让断言**形同虚设**。实测口径：
>    `(?<![\w.])0\.[57](?![\w.])` + **先剥掉 TS 注释**（注释里写「0.70」是文档，不是硬编码）
>    → `web/src` 全部源码**零命中**；
> ③ **标红判据是「严格小于」**（与引擎侧闸② 的 `>=` 过滤口径一致：
>    恰好等于阈值的路径**会被保留** → 不该标红）；
> ④ **逐跳明细与链逐位对应**（AC-442）：章节 id 对不上就**不给数值**，不猜。

### 2.6 决策六：G-2 的模板进表（`T269`）

| 项 | 方案 |
|---|---|
| 模板正文来源 | **迁移 `0041` 里写死** `MATCH_SEMANTIC_SYSTEM_PROMPT` 的**逐字副本**（与 0040 的做法同款：迁移文件是**历史快照**，不许 import 别的迁移） |
| `user_prompt` | 语义补全**没有** user 模板（`build_semantic_prompt` 在代码里现拼）→ **播种一个说明性占位串**（`user_prompt` 是 `NOT NULL`） |
| 读侧 | `match_semantic.load_semantic_template(session)` → 读 `prompt_templates`（`task_type='incremental'` + `name='增量分析·语义补全·防呆'` + `status='active'`） |
| **缺失 / 停用** | **回落模块常量** + 记 warning，**不抛异常**（与 `load_diffusion_config` / `load_upstream_config` 同一约定） |
| `complete_descriptions` 的签名 | `system_prompt: str \| None = None` → `None` 时从 DB 取（**既有传参调用零改动**） |
| **实施期修正（读侧放在哪）** | **取库放在 `service.py`（调用方）**，**不是**放在 `match_semantic.py` —— `complete_details` 是**纯函数**（既有 10 条用例**零改动**靠的就是这一点）→ **不能给它加必填的 `session` 参数**（R19）→ `complete_details(system_prompt=None)` **回落模块常量**（纯函数口径），**生产路径**由 `service.execute_match_run` 用 `load_semantic_template(session)` 显式取好再传进去 |
| **实施期修正（迁表那一侧）** | **改迁移 `0041` 的逐字副本**，**不新增 `0042`** —— 本期**尚未收官**（T271 才是收尾）→ 改 0041 = 「把这一期的迁移一次做对」；**且 `0041` 已经跑过 → 改迁移文件不会自动改库 → 必须手工同步四个库的模板正文** |

> **⚠️ `test_ac_426` 的回归口径**（T269 实跑核对点）：
> 测试里没建模板 → 走**降级路径**（回落模块常量）→ **`test_ac_426_*` 必须仍绿**。
> **若红：修降级路径，不改用例**（`tests/incremental/test_match_semantic.py` 零改动）。

> **⚠️ 前缀锚点**：模板正文的**首行必须保留 `[MATCH_SEMANTIC] 你是需求语义补全助手。……`**——
> [mock.py:172](file:///d:/aitest_copilot/app/llm/mock.py#L172) 按 `startswith` 分流。
> **AC-454 断言「模板正文与模块常量逐字一致」**——这条同时钉住了前缀。

### 2.7 决策七：F-1 的 `module_name` 顺带返回（`T268`）

**问题**：语义补全的输出契约现在是 `[{"index": 0, "description": "..."}]`——
**没有 `module_name`**。

**方案对比**：

| 方案 | 做法 | 优点 | 缺点 |
|---|---|---|---|
| A | **新增一次模型调用**专门问模块名 | 互不干扰 | **多一次调用**（T256.2 的批量设计白做了）；成本翻倍 |
| **B（采纳）** | **同一次调用顺带返回** `module_name` | **零额外调用**；语义补全本来就在看原文上下文 | 要改输出契约 + Prompt 正文 → **要迁移**（已在 0041 里） |

**✅ 采纳 B**：输出契约改成
```json
[{"index": 0, "description": "……", "module_name": "登录模块"}]
```
- `module_name` **可缺省**（模型给不出就留空）；
- **归一化**：非字符串 / 空串 → `None`；
- **落地**：语义补全的结果从 `dict[int, str | None]` 扩成
  `dict[int, dict]`（`{"description": ..., "module_name": ...}`）——
  **⚠️ 这会改 `complete_descriptions` 的返回类型** → **既有 10 条纯函数用例要改断言**。
  **→ 决策：保持返回类型不变，另加一个并行字典**：
  ```python
  def complete_descriptions(...) -> dict[int, str | None]:   # ← 不动
  def complete_modules(...) -> dict[int, str | None]:       # ← 新增（同一次调用的副产物）
  ```
  **❌ 不行**——那会调两次模型。

  **✅ 最终方案**：`complete_descriptions` 返回值**扩为 `dict[int, dict]`**
  （`{"description": str | None, "module_name": str | None}`），
  **既有 10 条用例的断言要改**（`result[0] == "新建分享链接…"` → `result[0]["description"] == …`）。

> **⚠️ 这是本期对既有测试的第 3 处改动**——**必须登记**（spec §7.1 要补第 3 条）。
> **替代方案**：新增一个 `complete_details()` 函数返回新形状，
> `complete_descriptions()` 变成它的**薄包装**（返回 `{k: v["description"]}`）——
> **既有 10 条用例零改动**，新调用方用 `complete_details`。
> **✅ 采纳这个替代方案**（**既有测试零改动** > 改断言）。

> **✅ T268.1 实跑确认（2026-12-20）**：
> ① `complete_details` 返回 `dict[int, dict]`（`{"description":…, "module_name":…}`）；
> ② `complete_descriptions` 是**薄包装**（`{k: v["description"]}`）→
>    **既有 10 条纯函数用例零改动仍绿**（实跑 **27 passed**）；
> ③ **变异测试实测**：把薄包装去掉（直接返回 `dict[int, dict]`）→
>    **9 条红**（既有 8 条 + 新增 1 条）——**薄包装确实护住了既有用例**。

**落库链路**：
```
语义补全（1 次调用） → module_name
  → 结果行新增？❌ 结果行已有 target_module_name（15 期 T246 的匹配侧）
  → 草稿行 parent_module_name + module_name_source='ai_suggested'
```

**⚠️ 关键区分**：`target_module_name` 是**匹配侧**给的（模型判「新增」时说的模块名），
`module_name` 是**语义补全侧**给的（补全描述时顺带说的模块名）。
**两者语义不同**：
- `target_module_name`：模型在**匹配判定**时说的（「这个新实体属于哪个模块」）；
- `module_name`：模型在**补全描述**时说的（「这个实体的业务用途 + 归属模块」）。

**F-1 的落点是草稿的 `parent_module_name`**（草稿表已有该列，迁移 0038）。
**取值优先级**：`module_name`（语义补全）**优先**；为空则回落 `target_module_name`（匹配侧）；
都为空 → `None`（交给用户填）。

> **✅ T268.1 实跑确认（2026-12-20）**：
> ① 优先级**两个都存在**才验得出（只测回落测不出谁优先）→ 新增用例
>    `test_ac_450_semantic_module_name_wins_over_target_module_name`；
> ② `module_name_source` **只在模型真给了模块名时**写 `ai_suggested`
>    （模型没给 → 留 `None`——**「模型没推导」与「模型推导了」是两回事**）；
> ③ **多调一次模型**的变异被「新用例」抓到（`provider.calls` 断言 2 次）。

#### 2.7.2 「人工调整」（**D15 · 2026-12-20 用户拍板**）

> **背景**：AI 推导**大体没问题，但细节可能不对**——「AI 推导给的是**默认值**，不是**不可改的答案**」。
> 「大致对 + 细节要调」是常态，不是例外。

**改哪些字段（三个）**：

| 字段 | AI 推导出处 | 「细节可能不对」的具体表现 | 现状 |
|---|---|---|---|
| `parent_module_name` | 语义补全（F-1） | 模型判错了归属模块 | **`adopt_draft` 已能传**（15 期 T246） |
| `name` | 实体抽取 | 措辞不对 | **走 `update_draft` 能改**（行内编辑） |
| `description` | 语义补全 | 业务用途说错了 | **走 `update_draft` 能改**（行内编辑） |

> **`entity_type` 本期不做**——功能↔功能点变了，**基线结构与标签体系都跟着变**
> （`_adopt_function` / `_adopt_feature_point` 两条路径 + 标签类型），
> **超出「细节调整」范畴**。

**落点：采纳弹窗内**（**不是行内编辑**）——

| 为什么 | 说明 |
|---|---|
| ① 采纳**是唯一必然发生的一步** | 在行内改，用户可能改了却不采纳（**白改**） |
| ② 「所属模块」的**行内下拉只改前端 state** | `parents[draft.id]` **刷新就没、也不落库**——改成「弹窗内改 + 采纳时生效」才能真正落库 |
| ③ **不碰 `update_draft`** | N11 / R24 / Z16 **只锁 `update_draft`**；`adopt_draft` 是**加覆盖参数**（默认 `None` = 不覆盖），**不是改既有行为** |

**后端改动（D15）**：

```python
def adopt_draft(
    session, *, project_id, actor, draft_id,
    parent_id=None, parent_module_name=None,
    # **D15 · 人工调整**：三个覆盖参数（**默认 None = 不覆盖**）
    name: str | None = None,
    description: str | None = None,
) -> tuple[BaselineNewDraft, object]:
```

**覆盖语义（关键）**：

| 传参 | 行为 |
|---|---|
| `name=None` | **不覆盖**——实体名 = 草稿行的 `name` |
| `name="新名"` | **覆盖**——实体名 = 传入值（**空串视为「不覆盖」**） |
| `description=None` | **不覆盖** |
| `description="新描述"` | **覆盖** |

> **为什么不直接改草稿行**（`draft.name = ...` 再建实体）：
> ① **草稿行是审计痕迹**——`adopted` 之后它要能回答「**模型当时推的是什么**」；
> ② 覆盖后**草稿行仍保留 AI 推导的原值** → **「AI 推的 vs 人改的」两件事分开留痕**（这正是「人工调整」的价值所在）；
> ③ **`_adopt_function` 读的是 `draft.name` / `draft.description`**——要覆盖得**一路传下去**（`_adopt_function` / `_adopt_feature_point` / `_adopt_process_scenario` 三条路径），**不能靠改草稿行绕过**。

**`NewDraftAdoptIn` 加字段**（`app/incremental/schemas.py`）：

```python
class NewDraftAdoptIn(BaseModel):
    parent_id: int | None = None
    parent_module_name: str | None = None
    # **D15 · 人工调整**
    name: str | None = None
    description: str | None = None
```

> **既有调用零改动**——三个字段**都带默认值 `None`**，**既有前端不传**（15 期 T246 的 `parent_id` / `parent_module_name` 路径）**行为逐字不变**。

**前端改动**（T268.3.2）：

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchNewDraftPanel.tsx` | 采纳弹窗（**三个可改字段** + 「AI 推导」灰字 + 确认按钮） |
| `web/src/api/index.ts` | `adoptNewDraft` 的 body 类型加 `name` / `description` |

> **「AI 推导」灰字**：弹窗里 `parent_module_name` 旁标灰字——**告诉用户「这是模型推的，你可以改」**，而不是「这是最终答案」。

#### 2.7.1 `module_name_source` 的三态状态机（**评审修订 P2-6：去掉 `user_typed`**）

> **⚠️ 评审发现的架构假设错误（原四态机作废）**：
> 原方案列了四态（`null` / `ai_suggested` / `user_typed` / `confirmed`），
> 并要求「用户手动输入模块名并**保存草稿** → `user_typed`」+
> 「`update_draft` **拒绝**改已 `confirmed` 的模块名」。
>
> **实读结论：这两条在当前架构里没有落点**——
> ① [new_drafts.py:238](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L238) 的 `update_draft`
>    **只处理 `name` / `description` / `label_type` / `source_chapter_id`**——
>    **根本不处理 `parent_module_name`**（草稿行没有模块名编辑能力）；
> ② 前端 [MatchNewDraftPanel.tsx:262](file:///d:/aitest_copilot/web/src/pages/MatchNewDraftPanel.tsx#L262)
>    是**采纳时才提交** `parent_module_name` → 模块名是「**采纳时的一次性选择**」，
>    不是「草稿行上的可编辑字段」。
>
> **✅ 拍板：简化成三态**（`confirmed` 是**采纳时**产生，不是「保存草稿时」）：

| `module_name_source` | 什么时候是它 | 谁能改成别的 |
|---|---|---|
| `null` | 草稿创建时**没有**模块名（模型没给、用户也没选） | 采纳时用户选了 → `confirmed` |
| `ai_suggested` | **模型顺带返回**了 `module_name`（F-1） | 采纳时用户选了 → `confirmed` |
| `confirmed` | **用户采纳时选了 / 输入了模块名**（D10 强制确认） | **无人能改**（草稿已 `adopted`，`_ensure_pending` 拦住） |

**⇒ 三处连带修订**：

| 原方案 | 修订后 |
|---|---|
| D9：四态（`ai_suggested` / `user_typed` / `confirmed` / `null`） | **D9：三态**（`ai_suggested` / `confirmed` / `null`） |
| D10：「采纳强制确认 → 确认后 `confirmed`，**`PATCH` 拒绝再改**」 | **D10：采纳强制确认 → 采纳成功后 `confirmed`**；**「`PATCH` 拒绝再改」这条删掉**（`PATCH` 本来就改不了模块名 → **防一个不存在的漏洞**） |
| AC-452：「用户手动输入并保存草稿 → `user_typed`」 | **AC-452：用户**采纳时**选了 / 输入了模块名 → `module_name_source='confirmed'`** |

> **`update_draft` 因此零改动**——**Z16 的范围反而更小了**
> （`new_drafts.py` 只需在 `adopt_draft` 里加一行 `draft.module_name_source = 'confirmed'`）。
> **本期不给草稿新增「编辑模块名」能力**（那是产品功能新增，超出本期范围）。
>
> **（✅ D15 已拍板 · 2026-12-20）「人工调整」**——`update_draft` **仍然零改动**，
> 但**采纳那一刻**用户能改三个字段。见 §2.7.2。

**⚠️ `module_name_source` 的写入点（两个）**：

| 时机 | 写入值 | 代码位置 |
|---|---|---|
| 草稿创建 | `ai_suggested`（模型给了）/ `null`（没给） | `service.py` 的 `materialize_new_drafts`（**直接赋值**，与 15 期 T254 写 `draft.source_match_result_id` 同款手法，**不改 `create_draft`**） |
| 草稿采纳 | `confirmed` | `new_drafts.py` 的 `adopt_draft`（**加一行**） |

### 2.8 决策八：「已评审」前端接线（`T267`）

**零新端点**——[api/index.ts:1731](file:///d:/aitest_copilot/web/src/api/index.ts#L1731) 的
`listAppliedLabels` **已定义但零调用**。

**接线方案**：

| 项 | 做法 |
|---|---|
| 数据源 | `listAppliedLabels(projectId, analysisId)` → `labels[]`（每条有 `target_id` / `target_type` / `status`） |
| 「已固化」的判定 | `labels.filter(l => l.status === 'active')`（**不是** `revoked` 标志） |
| 行级 Tag | `labels` 里 `(target_type, target_id)` 与主表行的 `matched_target_*` 匹配 → 标【已固化】 |
| 顶部提示条 | 「本轮已评审 **N** 条 / 共 **M** 条」（N = `active` 的条数，M = 主表行数） |
| **累加视图** | **不显示**（D8）——跨批次无单一归属 |
| **统计条同源** | M 取**主表自己的行数**（不是另一个接口的数字）——15.5 T250 踩过「两条统计条自相矛盾」 |

> **⚠️ 「共 M 条」的口径**：M = **当前批次主表的行数**（`rows.length`），
> **不是** `applied-labels` 的总数（那是「固化过的」，含历史批次的）。
> 两者**口径不同**（「已评审 N 条 / 本轮共 M 条」——N 是**已固化到基线**的，M 是**本轮判定出**的）。
> **⚠️ 这两个数可能对不上（N > M 是可能的——上一批固化的还在基线上）** →
> **文案要写清**：「已固化到基线 **N** 条 / 本轮判定 **M** 条」。

### 2.9 决策九：CSV 跨页补强（`T270`）

**纯测试，零产品代码改动**。

**现状**：主表 [MatchAnalysisPanel.tsx:336](file:///d:/aitest_copilot/web/src/pages/MatchAnalysisPanel.tsx#L336)
用 `page_size: 200` 拉结果（**没有前端分页**），
导出用 [matchMeta.ts:348](file:///d:/aitest_copilot/web/src/pages/matchMeta.ts#L348) 的 `downloadMatchCsv(rows, ...)`
——**导出的就是 `rows` 全量**。

**问题**：14-L3 登记的原因是**旧轨**的用例只造 2 条（`pageSize=10`），
**分页根本没触发** → 没证明「跨页仍是全量」。

**本期的做法**：
- **造 11 条实体**（超过一页）→ 导出 → 断言 **CSV 含 11 行数据**（表头 + 11）。
- **⚠️ 但新链路前端 `page_size: 200`，11 条**触发不了**分页**——
  **那这条 AC 到底在验什么？**

> **⚠️ 关键澄清**（**方案文档没讲清，本期必须钉死**）：
> 14-L3 的原意是「**导出不受分页影响**」——即**后端分页**时，前端导出仍是全量。
> 新链路的前端**一次拉 200 条**（没有分页 UI），
> 所以「跨页」在**新链路**的准确含义是：**前端拿到的是后端分页后的第一页**。
>
> **✅ 本期的 AC-449 口径**（**精确定义，不含糊**）：
> 给定主表有 **11 条**实体（后端 `page_size=10` 时会分页），
> 当点【导出 CSV】，则 CSV 含 **11 行**——
> **证明「导出的是前端拿到的全部行，而不是某页」**。
>
> **⚠️ 但前端用 `page_size: 200`**，11 条**一次就拿完了** → **分页根本没触发**，
> 这条 AC 会**变成假绿**（跟 14 期登记的同一个坑）。
>
> **✅ 必须真触发的做法**：**让 e2e 用 route 拦截**把 `match-results` 的返回**截成 10 条**
> （模拟后端分页），再断言导出 CSV **仍是 11 条**？——**做不到**（前端拿到的就只有 10 条）。
>
> **✅ 真正的做法**：**改前端 `page_size`？** 不行（那是产品行为变更）。
>
> **✅ 结论**：**14-L3 在新链路的正确形态是「后端分页语义」**——
> 断言 **`GET .../match-results?page=1&page_size=10`** 返回 10 条、
> **`page=2`** 返回第 11 条、**且 `total=11`**；
> 导出那条则断言**前端导出的是它拿到的那一份**（现状 11 条全拿 → 导出 11 条）。
>
> **✅ 最终口径（T270 的两条断言）**：
> 1. **后端分页语义**：`page_size=10` 时 `page=1` 有 10 条、`page=2` 有 1 条、`total=11`；
> 2. **导出不丢行**：主表 11 条 → 导出 CSV **11 行数据**（表头 + 11）。
>
> 这两条合起来才真正覆盖了 14-L3 的原意（「导出的是全量筛选结果，不受分页影响」）。

> **✅ T270 实施期确认（2026-12-21）**：上面的口径**逐条落地**，实测通过——
> ① **分页真触发**：`page_size=10` 时 `page=1` **10 条**、`page=2` **1 条**（**不是空页**）、`total=11`、**两页 id 不重叠**；
> ② **导出不丢行**：CSV **表头逐字正确**（9 列）+ **表头 + 11 行数据**，且**导出的实体名集合 == 造的 11 条**（不只是「行数对」）。

> **⚠️ 实施期的一条补充（值得记）**：**只断言「行数 == 11」是不够的**——万一导出的 11 行**不是主表那 11 条**（比如导出端点自己造数据），行数照样对 → **假绿**。→ **必须断言「实体名集合全等」**（本 Task 已加）。

---

## 3. 文件清单与改动量

### 3.1 后端

| 文件 | 动作 | 说明 |
|---|---|---|
| `app/models/incremental.py` | 改 | 加 `IncrementalMatchCandidate` 模型 + `IncrementalMatchResult` 加两列 |
| `app/models/baseline_new_drafts.py` | 改 | 加 `module_name_source` 列 |
| `app/incremental/match_context.py` | 改 | `build_context` 返回 `hit_index`（**`raw_context` 块内下标**，P0-2）；新增 `serialize_candidates` |
| `app/incremental/match_prompt.py` | 改 | `RequirementEntity` 加 `hit_line_index`（带默认值） |
| `app/incremental/graph_walk.py` | 改（**加法式**，P0-3） | `WalkPath` 加 `hop_confidences: tuple[Decimal, ...]`；`walk` 里**只加一行**记录逐跳累计值。**BFS / 断环 / 连乘语义零改动** |
| `app/incremental/match_scope.py` | 改 | `ScopeExpansion` 加逐跳映射 + `hops_for`（**逐跳值来自 `WalkPath.hop_confidences`**） |
| `app/incremental/match_semantic.py` | 改 | `load_semantic_template` + `complete_details`（保留 `complete_descriptions` 薄包装）+ 输出契约加 `module_name` |
| `app/incremental/service.py` | 改 | 候选清单落库 + `context_text` 放宽 + `hop_confidence` 落库 + `revoke_match_result` + 详情端点加 **5** 字段（**含 `context_lines`**，P0-1） |
| `app/incremental/match_router.py` | 改 | 新增 revoke 端点 |
| `app/incremental/schemas.py` | 改 | `MatchEntityDetailOut` 加 **5** 字段（**含 `context_lines`**，P0-1）+ 新 `MatchRevokeOut` |
| `app/baselines/service.py` | 改 | `clear_label` 加 `skip_permission_check`（**唯一允许动的既有行为**，默认 `False`） |
| `app/baselines/new_drafts.py` | 改 | `adopt_draft` 加**一行** `module_name_source='confirmed'`（**`update_draft` 零改动**——P2-6 修订后不需要「拒绝改」逻辑）<br>**（D15 · 人工调整）**`adopt_draft` **加覆盖参数** `name` / `description`（默认 `None` = 不覆盖）→ **一路传到** `_adopt_function` / `_adopt_feature_point` / `_adopt_process_scenario` 三条路径（**`update_draft` 仍零改动**） |
| `app/incremental/schemas.py`（**D15**） | 改 | `NewDraftAdoptIn` 加 `name` / `description` 两个可选字段（**默认 `None`** → 既有调用零改动） |
| `app/common/errors.py` | **不动** | N2 / N9 |

### 3.2 迁移（1 新建）

| 文件 | 内容 |
|---|---|
| `migrations/versions/0041_match_evidence_and_remedy.py` | 新表 + 两列 + `MODIFY context_text` 注释 + 草稿一列 + 模板播种（**一条吃三组**，D12） |

### 3.3 前端

| 文件 | 动作 |
|---|---|
| `web/src/pages/MatchTraceDrawer.tsx` | 改（③段重做 + ④段逐跳置信度） |
| `web/src/pages/MatchEntityTable.tsx` | 改（操作列加【撤销】+ 行级【已固化】Tag） |
| `web/src/pages/MatchAnalysisPanel.tsx` | 改（顶部「已评审」提示条 + 撤销回调 + 撤销后刷新 + 去掉 `?? 0.7` 兜底） |
| `web/src/pages/MatchNewDraftPanel.tsx` | 改（「AI 推导」灰字 + 采纳强制确认弹窗）<br>**（D15 · 人工调整）**采纳弹窗内**三个可改字段**（`name` / `description` / `parent_module_name`） |
| `web/src/api/index.ts` | 改（类型 + `revokeMatchResult`）<br>**（D15）**`adoptNewDraft` 的 body 类型加 `name` / `description` |

### 3.4 测试

| 文件 | 动作 |
|---|---|
| `tests/incremental/test_match_evidence.py` | **新建**（候选清单落库 + `context_text` 放宽 + `hop_confidence` 一一对应） |
| `tests/incremental/test_match_revoke_api.py` | **新建**（撤销端点全链路 + 幂等 + 权限 + 审计） |
| `tests/incremental/test_match_semantic_template.py` | **新建**（G-2 模板读侧 + 降级 + F-1 的 `module_name`） |
| `tests/incremental/test_match_noise_and_context.py` | **改 1 条**（`test_ac_424_changed_row_context_text_is_null` → 断言非空，spec §7.1 #1） |
| `tests/e2e/test_match_evidence_ui.py` | **新建**（③段 + ④段 + 撤销 + 已评审）——**实施期拆成各 Task 独立文件**（见 §2.5.2 实施落点修正）：`test_match_context_drawer_ui.py`（T263 ③段）/ `test_match_hop_confidence_ui.py`（T264 ④段）/ `test_match_revoke_ui.py`（T266）/ `test_match_evidence_ui.py`（T267 已评审） |
| `tests/e2e/test_match_csv_paging_ui.py` | **新建**（14-L3 的两条断言） |
| `scripts/check_frontend_contract.py` | 改（19 → **20** 端点 / 31 → **32** 字段组 + 扩 `_MATCH_ANALYSIS_PATH` 正则） |
| `tests/e2e/support.py` | 改（新表进 `cleanup_e2e_data` 清理清单） |

---

## 4. 红线（零改动清单）

| # | 一个字节都不许动 | 怎么验 |
|---|---|---|
| Z1 | `app/common/errors.py` | `git diff app/common/errors.py` 为空 |
| Z2 | 4 张旧结果表模型（`incremental_conclusions` / `decisions` / `conflicts` / `labels`） | `git diff app/models/incremental.py` 只含**新表 + 两列** |
| Z3 | `app/incremental/matcher.py`（**本期零改动**） | `git diff -U0 app/incremental/matcher.py` 为空 |
| Z4 | `app/incremental/apply.py` | `git diff app/incremental/apply.py` 为空 |
| Z5 | `app/incremental/aggregate.py` | `git diff app/incremental/aggregate.py` 为空（撤销靠 `status='archived'` **自动**退出聚合，不改聚合逻辑） |
| Z6 | `app/incremental/diffusion_config.py` / `match_config.py` **零改动**；`app/incremental/graph_walk.py` **只允许加字段，不改算法**（P0-3 修订） | `git diff app/incremental/{diffusion_config,match_config}.py` 为空；`git diff -U0 app/incremental/graph_walk.py` **只含 `hop_confidences` 字段声明 + `walk` 里那一行 `append`**，**BFS / 断环 / 连乘 / 剪枝逻辑零改动**（逐行确认） |
| Z7 | `app/incremental/router.py` / `impact_router.py` / `links_router.py` | `git diff --stat` 为空（N7） |
| Z8 | `app/common/progress.py` | `git diff` 为空 |
| Z9 | `app/baselines/constants.py`（`CLEAR_REASONS` 六类**零改动**） | `git diff` 为空 |
| Z10 | **除候选清单存档表外**，全量 diff 无 `DELETE FROM` | `git diff | Select-String "DELETE FROM"` 只命中候选清单那一处 |
| Z11 | 不物理删除任何业务行（标签 / 结论 / 草稿 / 结果行） | 同上 |
| Z12 | 不新增 npm 依赖 | `git diff web/package.json` 为空 |
| Z13 | 既有 testid 不改名 | `git diff -U0 web/src/pages/Match*.tsx | Select-String "data-testid"` 只应出现新增行 |
| Z14 | **单任务（含子任务）改动文件数 ≤ 5** | 逐提交 `git diff --stat` 核对 |
| Z15 | `app/baselines/service.py` 的改动**只有 `clear_label` 的签名 + 一个 `if`** | `git diff -U0 app/baselines/service.py` 只有 2 处 hunk |
| Z16 | `app/baselines/new_drafts.py` 的**既有行为零改动**（**P2-6 修订后只需在 `adopt_draft` 加一行**） | `git diff -U0 app/baselines/new_drafts.py` **只含 `module_name_source = 'confirmed'` 一处**；`update_draft` **零改动** |
| Z17 | 前端源码**零硬编码** `0.5` / `0.7`（两条阈值都后端下发） | grep 断言（R17）——**T264 顺带清掉 `?? 0.7` 兜底** |
| Z18 | `prompt_templates.task_type` 的 CHECK **零改动** | `git diff app/models/incremental.py` 里 `PromptTemplate` 无改动 |
| Z19 | 契约锚点同步（**端点 20 / 字段组 32**）+ `_MATCH_ANALYSIS_PATH` 正则同步扩（**分两个 Task 改**：T262 改字段组 31→32；**T266** 改端点 19→20 + 扩正则——**契约脚本核对的是「前端调用的端点」，前端不调就数不到**） | 契约脚本跑绿 + 变异测试报红 |
| Z20 | 既有测试**只改 1 条**（spec §7.1 #1） | `git diff tests/` 只含该处 + 新建文件 |
| **Z21** | **（P0-3）`graph_walk.py` 的改动只允许「加字段 + 加一行记录」** | `git diff -U0 app/incremental/graph_walk.py` 逐行确认：**新增 `hop_confidences` 字段声明** + **一行 `new_hop_confidences = hop_confidences + (new_confidence,)`**；**`new_confidence` 的计算式、`global_visited` 剪枝、`cycle_cut_count` 计数、`threshold` 过滤全部零改动** |
| **Z22** | **（P0-1）`context_lines` 必须在详情端点返回** | 契约脚本跑绿（`MatchEntityDetailOut` ↔ 前端 `MatchEntityDetail` 字段名一致）；AC-440 断言 `context_lines.start` / `.end` 非零 |
| **Z23** | **（D15 · 人工调整）`adopt_draft` 的改动只允许「加覆盖参数」**——**不碰 `update_draft`**（Z16 / N11 / R24 **只锁 `update_draft`**，`adopt_draft` 是**加参数**不是改行为） | `git diff -U0 app/baselines/new_drafts.py`：`update_draft` **零改动**；`adopt_draft` **只加参数 + 三条路径的传参**（**不改任何既有判定逻辑**）；**三个覆盖参数默认 `None` → 既有调用行为逐字不变**（用例断言：不传参时实体名 / 描述 = 草稿行的值） |

---

## 5. 测试计划

| 层 | 文件 | 覆盖 AC |
|---|---|---|
| API 单测 | `test_match_revoke_api.py` | AC-433 ~ AC-438、**AC-457** |
| 单测（落库） | `test_match_evidence.py` | AC-439 ~ AC-443 |
| 单测（模板 / 语义补全） | `test_match_semantic_template.py` | AC-450 ~ AC-453 |
| 单测（迁移） | 迁移往返 + `check_migration.py` | AC-454 ~ AC-456 |
| API 单测（详情） | `test_match_evidence.py` | AC-440 ~ AC-444 |
| e2e | `test_match_evidence_ui.py` | AC-445 ~ AC-448 |
| e2e | `test_match_csv_paging_ui.py` | AC-449 |

**变异测试（必做，按 `验证约定` §3.7 / §3.8）**

| 变异 | 期望变红的用例 |
|---|---|
| 把 `clear_label` 的 `skip_permission_check` 默认值改成 `True` | 权限用例（既有 clear 端点的成员调用应 403） |
| 撤销时把 `category` 改成 `'new'` | AC-433 / R8 |
| 撤销时**删掉**映射行 | AC-433（断言「映射行仍在」） |
| 撤销审计的 action 改成 `incremental.impact.review` | AC-438 |
| 候选清单改成「每行一份」 | AC-439（断言清单表恰好 1 行） |
| 候选清单按**行**查（不按 `analysis_id`） | AC-439 / R16 |
| `context_text` 的写入条件从「全部类别」改回「仅 new」 | AC-440 / AC-441 |
| `hop_confidence` 少一个元素（与 `graph_path` 不等长） | AC-442 |
| **`hop_confidences` 少一个元素**（P0-3：`walk` 里不记录逐跳，只记终点） | **AC-442**（逐跳数组长度必须 == `graph_path` 长度） |
| **`hop_confidences` 的末位 ≠ `path_confidence`**（P0-3：逐跳累计值算错） | **引擎层单测**（`hop_confidences[-1] == path_confidence`） |
| `hop_confidence` 的顺序反了（`chapter_id` 对不上） | AC-442 |
| 无扩散时 `hop_confidence` 写成 `[]`（不是 `None`） | AC-443 |
| **`context_lines` 不返回**（P0-1：`_match_context_fields` 不解它） | **AC-440** + 契约脚本报红 |
| **`hit_line_index` 用「原文行号」而非「块内行号」**（P0-2） | **AC-440**（表格行用例必红——表头挪到最前后偏移不同） |
| 前端把 `path_confidence_threshold` 硬编码成 `0.5` | R17 的 grep 断言 |
| 前端把逐跳阈值写成 `low_confidence_threshold` | AC-446（0.70 vs 0.50 的行为差异用例） |
| 模板缺失时**抛异常**（不回落常量） | AC-453 的降级用例 |
| 模板正文与模块常量不一致（迁移里改一个字） | AC-454 |
| `adopt_draft` 不写 `module_name_source='confirmed'` | AC-451 |
| **撤销端点不校验 `row.category`**（P1-5：new 行也放行） | **AC-435**（new 行 → 404 + 专属文案） |
| **`_MATCH_ANALYSIS_PATH` 正则不加 `match-results/\{X\}/revoke`**（P1-4） | 契约脚本报「期望 20 个端点，实际 19 个」（**假绿防护**） |
| **唯一键去掉 `id` 列**（改回 4 列 `(analysis_id, entity_type, entity_name, status)`，实施期 T265.1 新增） | `test_revoke_after_rerun_does_not_conflict` / `test_third_rerun_does_not_conflict` / `test_unique_key_includes_id` 必红（撤销归档或第三次重跑撞 1062） |
| 「已评审」计数**不过滤 `status === 'active'`**（把 `cleared` 也算进 N，实施期 T267 新增） | AC-447（撤销后提示条必须从「2 条 / 共 3 条」变「1 条 / 共 2 条」） |
| 行级【已固化】Tag **不查匹配集合**（有 `matched_target_*` 就标，实施期 T267 新增） | AC-447（未固化的那行不应有 Tag） |
| 主表提示条 / 行级 Tag **在累加视图也渲染**（`viewMode` 判断被去掉；提示条与 `reviewedKeys` 两处各自独立，实施期 T267 新增） | AC-448（累加视图下两者都 `count == 0`） |
| 撤销 /【应用变更】后**不刷新已评审数据**（`loadAppliedLabels` 调用被去掉；两处各自独立，实施期 T267 新增） | AC-447（**不刷新页面**断言提示条数字回落 / 增长） |
| 迁移 `0041` 的 `MATCH_SEMANTIC_SYSTEM_PROMPT` 逐字副本改一个字（实施期 T259 实测） | AC-454（副本与模块常量逐字一致必红） |
| `downgrade` 顺手删业务行（如 `DELETE FROM baseline_new_drafts`，实施期 T259 实测） | AC-455（草稿行 / 结果行 / 批次行计数必须仍为 1） |
| ORM 少声明 0041 新列（如删 `hit_line_index`，实施期 T259 实测） | AC-456（`check_migration.py` 报结构漂移） |
| 候选清单**不落库**（实施期 T260 实测） | AC-439（清单表应恰好 1 行 → 0 行红） |
| 候选清单重跑**不删旧行**（实施期 T260 实测） | AC-439（撞 `uk_imatchcand_analysis` 1062 红） |
| `serialize_candidates` 的字段集**多一个字段**（`asdict` 式漂移，实施期 T260 实测） | AC-439（字段集漂移红） |
| `candidate_count` 写错（实施期 T260 实测） | AC-439（候选数一致红） |
| `hop_confidences` **少一个元素**（实施期 T261.1 实测） | AC-442 引擎侧（长度 == 跳数红） |
| `hop_confidences` **末位取单边置信度**（不是累计值，实施期 T261.1 实测） | AC-442 引擎侧（末位 == `path_confidence` 红） |
| **上游逐跳明细不跟着链一起翻**（实施期 T261.1 实测） | 上游逐跳与链**逐位对齐**红（`[10,20,30] != [30,20,10]`） |
| 表格行的 `hit_line_index` **不因表头 +1**（实施期 T261 实测） | AC-440（表格行命中行号红） |
| `context_text` 又退回「**只有新增类写**」（实施期 T261 实测） | AC-440 / AC-441 / 既有那条改动用例红 |
| `hop_confidence` 无扩散时写 **`[]`** 而不是 `NULL`（实施期 T261 实测） | AC-443（`hop_confidence is None` 红） |
| `hit_line_index` 定位不到时落 **`0`** 而不是 `NULL`（实施期 T261 实测） | 「截断 → `NULL`」用例红 |
| `_match_context_fields` **不解 `context_lines`**（实施期 T262 实测） | AC-440（`context_lines` 非空断言红）+ 契约脚本报红 |
| 上游阈值**写死 `0.70`**（实施期 T262 实测） | 「上游闸② 固定 0.50」红（`0.7 != 0.5`） |
| 阈值**兜底 `0.7`**（无方向时给 0.7 而不是 `None`，实施期 T262 实测） | 方向阈值用例红 |
| 前端**多一个字段**（实施期 T262 实测） | 契约脚本报红「`MatchEntityDetailOut` ↔ `MatchEntityDetail` 字段不一致」 |
| e2e 造 10 条（不是 11 条） | AC-449 |
| **原文高亮固定在第 1 行**（不按 `hit_line_index` 定位，实施期 T263 实测） | **两条 AC-440 红**（普通行 / 表格行） |
| **命中判定改成按名字比对**（不按 `(target_type, target_id)`，实施期 T263 实测） | AC-445「命中计数」红 |
| **候选清单默认展开**（`useState(false)` → `useState(true)`，实施期 T263 实测） | AC-445「默认折叠」红 |
| **空态文案多几个字**（如「本批无候选清单存档（候选清单为空）」，实施期 T263 实测） | AC-445 空态红（**必须逐字相等断言**——`to_contain_text` 挡不住，属假绿） |
| **逐跳置信度固定取第 0 项**（不按索引取，实施期 T264 实测） | AC-446 红（2 条） |
| **阈值 `None` 时标红全部**（实施期 T264 实测） | 「阈值 `None` 不标红」红 |
| **逐跳标红误用行级阈值 `0.70`**（两条阈值混用，实施期 T264 实测） | AC-446 语义红 + **R17 grep 红** |
| **恢复 `?? 0.7` 兜底**（实施期 T264 实测） | **R17 grep 红** |
| **`complete_details` 不取 `module_name`**（实施期 T268.1 实测） | **3 条红**（`complete_details` 返回值 + AC-450 预填 + 优先级用例） |
| **`adopt_draft` 采纳后仍写 `ai_suggested`**（实施期 T268.1 实测） | AC-451 / AC-452 **2 条红** |
| **草稿创建时不写 `ai_suggested`**（实施期 T268.1 实测） | AC-450 **2 条红** |
| **取值优先级反过来**（匹配侧优先于语义补全侧，实施期 T268.1 实测） | 「优先级」用例红（**两个都存在**才验得出——只测回落测不出谁优先） |
| **`complete_descriptions` 不做薄包装**（直接返回 `dict[int, dict]`，实施期 T268.1 实测） | **9 条红**（含**既有 8 条**——薄包装确实护住了既有用例） |
| **`module_name` 的空串 / 纯空白也当有效**（不归一化成 `None`，实施期 T268.1 实测） | 归一化用例红 |
| **在 `complete_descriptions` 里多调一次模型**（实施期 T268.1 实测） | 既有「整批只调一次」红 |
| **在 `service.py` 里多调一次模型**（专门问模块名，实施期 T268.1 实测） | 本 Task 的「不增加调用次数」用例红（`provider.calls` = 3 ≠ 2） |
| **列表装配点不透出真值**（`module_name_source=None`，实施期 T268.2 实测） | 「三处装配点透出真值」用例红 |
| **PATCH 装配点不透出真值**（实施期 T268.2 实测） | 同上用例红 |
| **SKIP 装配点不透出真值**（实施期 T268.2 实测） | 同上用例红 |
| **前端字段改名**（`module_name_source` → `moduleNameSource`，实施期 T268.2 实测） | 契约脚本报红「前端多出的字段：['moduleNameSource']」 |
| **覆盖参数不生效**（`entity_name = draft.name`，实施期 T268.3.1 实测） | 「覆盖生效」用例红（**7 条红**） |
| **`description` 覆盖不生效**（只有 `name` 生效，实施期 T268.3.1 实测） | 「描述覆盖」用例红（**3 条红**——三条路径各一条） |
| **空串被当成「覆盖成空」**（不归一化，实施期 T268.3.1 实测） | 「空串 = 不覆盖」用例红 |
| **重名检查用 `draft.name`**（不是覆盖后的名字，实施期 T268.3.1 实测） | 重名用例红（**失败形态是裸的 DB 1062**——漏检 → 建出两个同名功能） |
| **弹窗里改的实体名不传给后端**（`name: null`，实施期 T268.3.2 实测） | 「实体名 = 改后的名」用例红 |
| **「AI 推导」灰字不显示**（实施期 T268.3.2 实测） | 「灰字标在模块名旁」用例红 |
| **弹窗默认值不灌**（用空白，实施期 T268.3.2 实测） | 「默认值 = 草稿行的值」用例红（**4 条红**） |
| **点【取消】仍然采纳**（实施期 T268.3.2 实测） | 「取消不采纳」用例红（**⚠️ 前两版假绿**：① 空数组 → 一条都不采纳；② 没带模块 → 后端 400 → 草稿仍 pending → **变异要走到「采纳真的成功」**） |
| **「所属模块」不拦空**（实施期 T268.3.2 实测） | 「必须拦」用例红（**⚠️ 第一版假绿**：草稿都带 AI 推导的模块名 → `required` 永远不触发；且断言写成 `to_have_count(0)` → **恒真**） |
| **模板缺失 / 停用时抛异常**（不回落，实施期 T269 实测） | 降级用例红（**3 条红**） |
| **回落不生效**（回落成空串，实施期 T269 实测） | 降级用例红（**2 条红**） |
| **读侧不取库**（永远用模块常量，实施期 T269 实测） | 「改表即生效」用例红（**2 条红**）——**这是 G-2 的核心断言**：读侧不取库 → 「改表即生效」就是空话 |
| **迁移副本与模块常量不一致**（改一个字，实施期 T269 实测） | AC-454 红（**2 条红**）——**防漂移钉子** |
| **后端分页失效**（`_page` 忽略 `page_size`，一次全给，实施期 T270 实测） | 「分页真触发」用例红 |
| **`total` 算错**（返回当前页的行数，实施期 T270 实测） | 「total == 11」用例红 |
| **前端只拿第一页**（`page_size: 200` → `10`，实施期 T270 实测） | 「导出 11 行」用例红（**这是 AC-449 的核心**：导出丢行 = 分页影响导出）
| 契约清单里删掉字段名（实施期 T268.2 实测） | **脚本仍绿**——该清单是**补充白名单**，不是必检项（**字段名不对仍会报红**） |

---

## 6. 验证命令（可直接复制执行）

```powershell
# 0) 环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 1) 迁移静态检查 + 往返 + 结构复核（**必须显式设 $env:DB_DSN** + **串行**）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe scripts\check_migrations.py
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade 0040
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe scripts\check_migration.py --table incremental_match_candidates
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_match_results.hop_confidence
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_match_results.hit_line_index
.\.venv\Scripts\python.exe scripts\check_migration.py --column baseline_new_drafts.module_name_source

# 2) 局部用例
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_evidence.py --junitxml=var/pytest-t260.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_revoke_api.py --junitxml=var/pytest-t265.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_match_semantic_template.py --junitxml=var/pytest-t269.xml
.\.venv\Scripts\python.exe -m pytest tests/incremental -k "match" --junitxml=var/pytest-match.xml

# 3) 后端全量（**串行**，不加 -q，不 deselect）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x=[xml](Get-Content var\pytest-full.xml -Raw); "tests="+$x.testsuites.testsuite.tests+" failures="+$x.testsuites.testsuite.failures

# 4) 前端三段（缺一不可）
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "match_evidence or match_csv_paging"

# 5) 前台核对（第 ② 层）
.\.venv\Scripts\python.exe scripts\run_e2e.py --keep -k "match_evidence"
# 浏览器按 tasks.md 各任务的「前台路径」逐条点 → 截图落 .screenshots/<任务号>/ → 逐张看
```

> **⚠️ 铁律提醒**（`验证约定` §3.5 / §3.6）：
> - 全量 pytest **必须串行**（`-n auto` → Deadlock）；
> - **任何连库的命令先显式设 `$env:DB_DSN`**（不设 = 连远程库）；
> - **连库的迁移命令必须串行**（两条 `--column` 并行会撞 DDL）；
> - 全量命令**不加 `-q`**（`addopts` 已含 `-q`，重复会吞统计行）。

---

## 7. 实施中可能踩的坑（预判）

| 坑 | 表现 | 对策 |
|---|---|---|
| `clear_label` 内部 `session.commit()` | 若归档排在它之后 → 标签已清但行还 active（中间态） | **③ 先归档 → ④ 再 `clear_label`**（同一个 session，两者同事务提交，AC-457）；残余窗口只剩「⑤ 审计单独提交失败」→ 业务状态仍正确、只丢留痕（§2.1.3）；收尾写进总结 |
| `clear_label` 的 `_ensure_admin` 挡住普通成员 | 撤销端点 403（但【应用变更】成员可写） | §2.1.2 决策 C：加 `skip_permission_check`（默认 `False`） |
| 改 `clear_label` 默认值时手滑写成 `True` | **所有**既有调用方变成「成员可清标签」 | 默认必须是 `False`；**变异测试**钉住 |
| `build_context` 的表格行把表头挪到最前 | `hit_line_index` 指向错行（**P0-2**：偏移与普通行不同） | **`build_context` 直接返回命中行在 `parts` 里的下标**（统一公式，**无偏移判断**）；表格行用例必过（AC-440） |
| **`context_lines` 与 `raw_context` 不是同一坐标系** | 前端拿 `context_lines.start` 去高亮 → 高亮错位（**P0-1**） | 两个字段**用途分离**（§2.5.1 对照表）：`context_lines` = 原文窗口范围；`hit_line_index` = **块内行号**。**前端只用后者** |
| **`graph_walk` 里没有逐跳置信度** | 逐跳数组根本产不出来（**P0-3**） | **`WalkPath` 加 `hop_confidences`**（`walk` 里**只加一行**记录逐跳累计值）；**BFS / 断环 / 连乘零改动**（Z6 / Z21 钉住） |
| `graph_path` 与 `hop_confidence` 方向反了 | 逐跳置信度对不上章节 | 落库时**同源取**（`scope.hops_for` 与 `scope.path_for` 同一方向）；**单测钉住逐位相等** |
| `hop_confidence` 写成 `[]` 而不是 `None` | 无扩散的行显示「0 跳」而不是「没有经过图扩散」 | 落库用 `list(hops) if hops else None`；AC-443 钉住 |
| 候选清单按行存 | 8000 条副本 | D1 方案 B；AC-439 钉住「恰好 1 行」 |
| 候选清单重跑撞唯一索引 | 第二轮跑匹配报 1062 | 落库前**先删本 `analysis_id` 的旧行**（只删存档行，R10 豁免） |
| `serialize_candidates` 写成 `dataclasses.asdict` | 将来 `MatchCandidate` 加字段 → 历史存档格式漂 | 手写序列化（§2.2.2）；AC-439 断言字段集 |
| `context_text` 放宽后 `new` 行的信封变了 | 既有断言红 | 信封**形状不变**（5 个字段逐字相同）；只放宽**哪些行写** |
| `complete_descriptions` 返回类型改了 | 既有 10 条纯函数用例红 | §2.7：**新增 `complete_details`**，旧的 `complete_descriptions` 变薄包装（**既有用例零改动**） |
| 模板读侧抛异常（表没建 / 模板缺失） | 整个匹配跑挂 | **回落模块常量** + warning，**绝不抛**（与 `load_diffusion_config` 同款） |
| 迁移 0041 用字符串拼接 Prompt | 引号 / 换行炸 SQL | `sa.text()` + 绑定参数（15 期 T253 踩过） |
| `MODIFY COLUMN` 漏了 `nullable` / `comment` | 列属性被重置 | **重复三个属性**（`验证约定` §3.6 铁律一） |
| 契约脚本只改 `EXPECTED_PAIRS` 没改 `_MATCH_ANALYSIS_PATH` | revoke 端点**前后端都漏收** → 集合一致但一个都没查（**假绿**） | **同步改正则**（Z19）；**⚠️ 正则要加的是 `match-results/\{X\}/revoke`**——`{X}` 是**数字 id**，**不是字面量 `revoke`**（P1-4）；变异测试：前端少调一个端点 → 必须报红 |
| 在 T265（只加后端端点）就改端点锚点 | 契约脚本报「期望解析出 20 个端点，实际 19 个」→ **假红** | 契约脚本核对的是「**前端调用的**端点」→ 端点锚点在 **T266**（前端开始调它）才改 |
| 前端 `?? 0.7` 兜底没清 | R17 的 grep 断言有例外 → 断言形同虚设 | **T264 顺带清掉**；R17 零例外 |
| 抽屉③段 80 条候选全展开 | 抽屉撑爆、页面白屏 | **默认折叠** |
| 主表操作列加【撤销】后变宽 | 表头折成两行 / 行高 > 40px | 15 期 T239 实测踩过；**T266 前台核对行高 ≤ 40px** |
| 【撤销】与【应用变更】位置太近 | 用户误点 | 两个按钮**位置分离**（行级 vs 表格下方）+ **文案不同** |
| e2e 清场漏了新表 | 孤儿行累积（`FOREIGN_KEY_CHECKS=0` 时 CASCADE 不生效） | `cleanup_e2e_data` 加 `incremental_match_candidates`（**含孤儿行分支**） |
| e2e 造 11 条但后端 `page_size=200` | AC-449 变假绿（分页根本没触发） | §2.9：**两条断言**（后端分页语义 + 导出不丢行） |
| 存量批次的抽屉报错 | 老用户一打开就 500 | 空态兜底（AC-444）；清单查不到 → `[]` |

---

## 8. 交付节奏

- **一个 Task = 一个提交**；**每个 Task 完成后停下汇报并等待确认**（细颗粒度红线）。
- **T265（撤销端点）建议提到最前面**——它**不依赖 0041**，
  且「用户有撤销入口」这件事**最早能兑现**。
- 按 `tasks.md` §3 依赖图顺序执行；**T263 / T264 / T265 / T266 各自新建独立 e2e 文件**
  （不碰上一期的回归防线）。
