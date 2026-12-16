# 15 期 · 增量分析终局重构 · 技术方案（plan）

> 配套 `spec.md`（范围与 AC）、`tasks.md`（任务拆分）。
> 整体方案（V2.0，含终局 UI 线框图）：`.trae/documents/15-incremental-analysis-refactor.md`。
> 执行期铁律见 `specs/验证约定.md`（不重复展开）。
>
> 当前迁移 head：**`0038`**（本期两个迁移：`0037` / `0038`）；任务号：**T229 ~ T246**（T245 / T246 收官后追加）；AC：**AC-368 ~ AC-398**（T245 / T246 不新增 AC）。
>
> **修订记录**：2026-12-11 第二版。依据评审意见修订——C2 架构（不新建分析表）、`llm_run_logs` CHECK 扩宽、`MockProvider` 加分支、`scope-run` 异步化、旧页面兼容补丁、契约脚本并入本期。

---

## 1. 【用户点名的问题】逐条正面回答

用户原话：「体验了一下增量分析，发现只是对 13 期 2 个 tab 界面简单的拼接在一起，我们需要对【增量分析】模块做一次终极重构。这次不仅要解决页面臃肿，还要引入"基线精准比对 + 图扩散 + 防呆匹配"的闭环逻辑。」

| # | 用户的问题 | 正面回答 |
|---|---|---|
| 1 | 「只是 2 个 tab 拼在一起」 | 是的，而且**拼完更糟**：14 期 D3 把双 Tab 拍平成单 Tab，于是"一屏看全"变成"一屏看八件事"。本期**不修旧的布局**，而是**建一条新链路 + 一个新页面**（双轨制），旧页面原样保留到 T244 单独退役。 |
| 2 | 「解决页面臃肿」 | 新页面只有**三层**：顶部按钮链（全局观感）+ 左侧可勾选章节树（输入范围）+ 右侧三大 Tab（结果区）。8 块平铺 → 1 主表 + 2 个辅助 Tab；5 处提示 → **1 条**；第二遍 / 产出**不进新页面**（旧轨能力只留在旧页面，T244 后随旧轨一起下线）。**`⋯ 更多` 下拉在 T245 已删除**——导出 / 运行留痕改成顶部三按钮平铺。 |
| 3 | 「基线精准比对」 | 旧链路的 diff 只回答"这章变没变"（**hash 级**）。新链路做**行级 hunks**：用基线实体自带的 `source_version_id` + `source_chapter_id` 定位"基线侧旧章节正文"，与目标侧正文做**行级比对**，结果进详情抽屉②「变更前后对比」。**超 2000 字降级为段落截取比对**（见 §5.2）。 |
| 4 | 「图扩散」 | 旧链路只有**向下游**（`from → to`）。新链路加**上游**（反向）：根章被谁引用 → 谁需要回归。上游**硬限 1~2 跳**（默认 1 跳）+ **四道防爆炸闸**（见 §5.1）。 |
| 5 | 「防呆匹配」 | 旧链路的防呆是**通用兜底**（`relation=none` / 否定式理由 / 引文对不上）。新链路加**业务匹配规则**：L1 模型语义（「测试基线匹配助手」规范）+ L2 代码护栏（9 条确定性规则，判定顺序固定）。 |
| 6 | 「闭环逻辑」 | 旧链路是"分析 → 第二遍裁决 → 应用产出"三步且有强前置。新链路是"**算 → 选 → 写**"两步，**不经过第二遍**：主表【应用变更】写标签、Tab ②【采纳并写入基线】建实体。**零新建写路径**。 |
| 7 | （用户后续追加）「结果固化为基线」 | 见 §4。**主表与 Tab ② 是两个独立通道**，底层逻辑完全不同，**绝对不合并**。 |
| 8 | （用户后续追加）「废弃『评审回写』词汇」 | 见 §4.3。**【应用变更 (N)】/【采纳并写入基线 (N)】**，机制统称「固化到基线」。 |
| 9 | （用户后续追加）「上游防爆炸 + Diff 降级」 | 见 §5。**这两条是核心防御机制**，写进了 `tasks.md` 每个相关 Task 的验收项。 |
| 10 | （评审追加）「新链路没有分析记录从哪来」 | 见 §2.1 —— **C2 裁决**：新增 `POST /match-analyses`，**只建记录不跑第一遍**；新链路**仍用 `incremental_analyses`**（不新建表），保住「零新建写路径」。 |
| 11 | （评审追加）「scope-run 会超时」 | 见 §2.6 —— **异步 + 进度轮询**，复用 12.9 期 `app/common/progress.py`，**零新增基础设施**。 |

---

## 2. 技术方案

### 2.1 总体架构：一条新链路，旧链路不动

```
┌──────────────────── 新链路（15 期，本期交付）────────────────────┐
│                                                                │
│  用户勾选章节 + 选基线快照                                     │
│      ↓                                                         │
│  POST /match-analyses   ← 只建 incremental_analyses 记录        │
│      │                    （status='succeeded'、不跑第一遍）    │
│      ↓                                                         │
│  POST /analyses/{id}/scope-run  ← 立即返回 task_id              │
│      ↓                                                         │
│  ┌── 后台线程（自己开 session）─────────────────────────────┐    │
│  │  anchor.py        锚定生效基线 → 基线实体 + 其旧章节定位  │    │
│  │      ↓                                                  │    │
│  │  text_diff.py     行级 hunks（>2000 字 → 段落截取比对）  │    │
│  │      ↓                                                  │    │
│  │  graph_walk       双向扩散（下游 3 跳 / 上游 1~2 跳）     │    │
│  │      ↓                                                  │    │
│  │  match_context    需求侧实体 × 候选基线清单               │    │
│  │      ↓                                                  │    │
│  │  matcher.py       逐实体调模型 → 解析 → L2 护栏 → 三分类  │    │
│  │      ↓                                                  │    │
│  │  落 incremental_match_results + baseline_new_drafts      │    │
│  │      ↓                                                  │    │
│  │  progress.finish()  ← 前端轮询到终态                      │    │
│  └──────────────────────────────────────────────────────────┘    │
│      ↓                                                         │
│  固化（两个独立通道）                                            │
│    ├─ 主表【应用变更】      → apply.write_labels                 │
│    └─ Tab②【采纳并写入基线】 → new_drafts.adopt_draft             │
│                                                                │
└────────────────────────────────────────────────────────────────┘
┌──────────────────── 旧链路（05/13/13.5/14 期，本期零改动）─────┐
│  既有 22 个端点 / 4 张结果表 / ProjectIncrementalDrawer 等       │
│  状态：仍在跑，T244 单独退役                                     │
│  唯一改动：前端过滤掉新链路记录（§2.8）                           │
└────────────────────────────────────────────────────────────────┘
```

### 2.2 关键决策一：为什么用 `incremental_analyses` 而不是新表（C2）

**方案 C（另建表）与「零新建写路径」不可兼得**——这是**物理约束**，不是偏好：

| 约束 | 证据 |
|---|---|
| `incremental_labels.analysis_id` 有**外键**指向 `incremental_analyses.id` | [0016 迁移](file:///d:/aitest_copilot/migrations/versions/0016_incremental_apply.py#L52-L106) 的 `fk_ilabels_analysis` |
| `baseline_new_drafts.analysis_id` 有**外键**指向 `incremental_analyses.id` | [0033 迁移](file:///d:/aitest_copilot/migrations/versions/0033_new_drafts.py#L200-L206) 的 `fk_bnewd_analysis` |
| `apply.write_labels` 硬编码要 `IncrementalAnalysis` 对象 | [apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L301-L319) |
| `adopt_draft` 要求能查到归属分析记录 | [new_drafts.py](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L526-L530) 查不到抛 `AdoptTargetInvalid` |

**推论**：另建表 → 新链路的 `analysis_id` 在 `incremental_analyses` 里不存在 → 复用 `write_labels` 撞外键 1452；复用 `adopt_draft` 直接抛错。

**三选一的裁决**：

| 方案 | 做法 | 判断 |
|---|---|---|
| **C2（采纳）** | 新链路仍用 `incremental_analyses`，新增 `POST /match-analyses` 只建记录不跑第一遍 | ✅ **零新建写路径**保住；代价 = 新记录混进旧列表（前端过滤，§2.8） |
| C1 | 另建表 + **重写**标签写入逻辑 + 新建映射表 | ❌ 重踩游离标签 / 快照复用 / 归档过滤三个坑；`incremental_labels` 的 CHECK 只允许 `changed/affected`，`new` 标签仍需另建映射 |
| C3 | 另建表 + 改既有外键 | ❌ 一张表只能有一个外键指向同一列，要么改既有 FK（动既有表结构），要么加冗余列 |

**C2 的"只建记录不跑第一遍"怎么实现**：

```python
analysis = IncrementalAnalysis(
    project_id=project_id,
    template_id=match_template.id,        # ← 专属模板，旧页面据此过滤
    template_version=match_template.version_no,
    provider=provider.name,
    baseline_revision_id=revision.id,
    document_id=document.id,
    document_version_id=version.id,
    split_granularity="chapter",
    status="succeeded",                     # ← 直接终态：不跑第一遍
    started_at=_now(),
    finished_at=_now(),
    created_by=actor.id,
)
```

**为什么 `status='succeeded'`**：新链路的分析记录**没有"第一遍"**这个阶段，直接就是终态。**不复用旧链路的 `status` 语义**（旧链路的 `succeeded` 表示"第一遍跑完了"）。

**图快照绑定**：复用既有的 `_bind_graph_snapshots`（[service.py](file:///d:/aitest_copilot/app/incremental/service.py#L443-L501)）——它绑 `target_graph_snapshot_id` 与 `baseline_graph_snapshot_id`，**只 add + flush 不 commit**，与建行同事务。

### 2.3 关键决策二：`anchor.py` 如何定位"基线侧旧章节"

**问题**：新需求 V3 的第 2 章 vs 基线里的"2.2 登录方式"，旧文本在哪？

**答案**：**从基线实体自己的溯源列取**，不走"文档版本推断"。

```
BaselineFunction.source_version_id   ──┐
BaselineFunction.source_chapter_id   ──┼──→ 定位「基线侧那一版那一章」的正文
BaselineFunction.source_chapter_title───┘
```

**为什么不能沿用 `_resolve_diff_base_version`**（F13）：那个函数取"同一文档的 `version_no` 更小的最大版本"——那回答的是"这版相对上版改了什么"。新链路问的是"新需求相对**基线里的那个功能**改了什么"，基准完全不同。而且旧函数**不能**取"当前基线快照对应的版本"——那永远是目标版本自己。

**多版本语义（spec §1.5）**：**每个实体各自与自己的来源版本比**，不是全量对同一版比。同一份基线里，功能 A 可能来自 v1、功能 B 来自 v2。拿统一版本比会让老功能全部判"已变化"（它们的来源章节在旧版里根本不存在）→ 大量假阳性。

**降级**：基线实体**没有**溯源列（`source_version_id IS NULL`）→ 该实体**不参与 Diff**，直接进候选清单，结果里标 `diff_source='unavailable'`（AC-387）。

**为什么这不是"偷懒"**：手工建的基线实体本来就没有溯源信息，**没有旧文本可比**。硬造一个（比如拿同名章节凑）会产出**错误的 diff 证据**——那比没有证据更糟。

### 2.4 关键决策三：`text_diff.py` 的行级 diff 怎么算

**算法：行级 LCS**（`difflib.SequenceMatcher` 的 `get_opcodes`）。

| 方案 | 做法 | 判断 |
|---|---|---|
| **A（采纳）**：行级 LCS | 按行切分 → `SequenceMatcher` 比对 → 取 `replace` / `insert` / `delete` 三类 opcode → 组装 hunks | ✅ 够用；hunks 直接给人看"哪几行变了" |
| B：字符级高亮 | 行内再做一次字符级 diff | ❌ **明确禁止**（§5.2）：长文本 O(n²)，会卡住请求线程；且用户看的是"功能描述变了什么"，字符级高亮价值低 |

**行级 LCS 的成本控制**：输入先按**段落**切（空行分段），段内再按行比对。超长段落（> 2000 字）直接走**降级路径**，不进 LCS。

### 2.5 关键决策四：`graph_walk` 反向遍历怎么实现

**不新增遍历算法**——反向就是**把边反过来建邻接表**，然后调**同一个 `walk`**。

```python
def build_reverse_adjacency(edges, config) -> dict[int, list[WalkEdge]]:
    """反向邻接表：to → from。边集合与过滤口径与 build_adjacency 完全一致。"""
```

**为什么不改 `walk`**：`walk` 的 `global_visited` / `path_visited` / 断环计数 / 路径排序全部经过 14 期验证。反向只是**种子方向相反**——把反向图建出来，`walk` 一行都不用改。

**置信度连乘语义不变**：反向路径的置信度仍是**沿路 Π confidence**。反向边的"from/to"在展示时要**换回来**（用户看到的是"根章 ← 引用方"，不是"引用方 → 根章"）。

**配置键归属（P1-10 裁决）**：新建 **`app/incremental/match_config.py`**（**不改** `diffusion_config.py`）——`diffusion_config.py` 是旧链路的扩散参数，新链路是另一套策略，混进去会让"扩散配置"名不副实。

### 2.6 关键决策五：`scope-run` 为什么必须异步（P0-4）

**算一笔账**：100 个实体 × 真实 LLM 单次 10~60 秒（12.11 期刚踩过思维链撑爆超时）= **数十分钟**。

**同步端点的后果**：FastAPI 同步端点会**占住 worker 线程**——不只是前端转圈，是**整个后端被一个请求拖住**。

**方案对比**：

| 方案 | 做法 | 判断 |
|---|---|---|
| **A（采纳）**：异步 + 进度轮询 | 后台线程跑匹配，`scope-run` 立即返回 `task_id`，前端轮询进度 | ✅ 复用 12.9 期 `progress.py`，**零新增基础设施**；用户看得见"跑到第几个了" |
| B：批量化（一次调用处理 N 个实体） | Prompt 改成数组 | ❌ **与 D1 已拍板的输出契约冲突**（单对象 → 数组），且单条判错会影响整批 |
| C：把实体上限压到 10~20 | 改配置 | ❌ 牺牲覆盖面，且"静默截断"对用户不友好 |

**后台线程的三个硬要求**：

| # | 要求 | 为什么 |
|---|---|---|
| 1 | **自己开 session**（`app/common/db.session_scope()`），**不复用请求 session** | 请求 session 在响应返回后就被 `close()` 了（[db.py](file:///d:/aitest_copilot/app/common/db.py#L75-L81)），后台线程再用它必然报错 |
| 2 | **事务边界独立** | 后台线程是一个独立事务；写结果前不 commit，失败则整批不落库（与"推导失败整批回滚"同构） |
| 3 | **进度只写 `progress.py`（进程内存），不写业务表** | 12.9 期已确立：**进度不落业务事务**（REPEATABLE-READ 下未提交数据轮询读不到） |

**进度的已知代价**（如实继承 12.9 期口径，不重复发明）：进程重启 → 快照丢失；多 worker → 轮询可能落到别的 worker。项目当前是**单进程 uvicorn**，够用。

### 2.7 关键决策六：固化的两个通道怎么复用

| 通道 | 复用什么 | 复用的具体函数 | 新代码只做什么 |
|---|---|---|---|
| 主表【应用变更】 | `app/incremental/apply.py` | `resolve_revision` + `write_labels` | 校验 `label_type ∈ (changed, affected)`、组装 `LabelableTarget`、调 `write_labels` |
| Tab ②【采纳并写入基线】 | `app/baselines/new_drafts.py` + 既有端点 | `adopt_draft` | **零新代码**（端点已存在，前端直接调） |

**主表通道为什么不能自己写 INSERT**（F18 的理由）：

1. `write_labels` 同时写 `baseline_labels`（标签）+ `incremental_labels`（映射）。**缺映射 = 游离标签**——标签清不掉，且产出段的 `clear_previous` 无从清理；
2. 它复用 `resolve_revision`（项目内已有 `submitted` 快照则复用，否则新建），**不自动批准快照**；
3. 它自带 `_valid_target_ids` 过滤（目标已删 / 模块已归档 → `skipped_missing` 而非报错）。

**Tab ② 为什么几乎零新代码**：既有 `POST /new-drafts/{id}/adopt` 端点已经实现了"采纳 → 建实体 + 打 `new` 标签"。新链路只需要**把匹配结果落成草稿行**（`baseline_new_drafts` 表结构零改动），前端把按钮指向既有端点即可。

**Tab ② 的草稿列表也复用既有端点**（P1-2 裁决）：`GET /analyses/{id}/new-drafts?status=pending` **本来就支持 `analysis_id` 过滤**（[new_drafts.py](file:///d:/aitest_copilot/app/baselines/new_drafts.py#L107-L115)）——**零新增端点、零新增查询函数**。

### 2.8 旧页面的兼容补丁（P0-1 的落地）

**问题**：`GET /analyses` 按项目列出全部记录（[service.py](file:///d:/aitest_copilot/app/incremental/service.py#L1049-L1064)），新链路记录会混进旧页面的"分析记录"表格 → 点【详情】打开的是旧抽屉（无结论）。

**三层解法**：

| 层 | 做法 | 破坏性 |
|---|---|---|
| **后端** | **零改动**。`GET /analyses` 不加过滤参数、不改查询、不改响应 | 零 |
| **前端旧组件** | `ProjectIncrementalTab.tsx` 拉列表后**过滤掉** `template_name === '增量分析·匹配助手·防呆'` 的记录 | **1 行** |
| **契约脚本** | `EXPECTED_ENDPOINTS` / `EXPECTED_PAIRS` 要扩（T243 / T245）——因为前端新增了匹配相关 API 调用（T245 又加了 `run-logs`） | 脚本改动 |

**为什么按 `template_name` 而不是 `template_id`**：`AnalysisOut.template_name` 是**名称**（[schemas.py](file:///d:/aitest_copilot/app/incremental/schemas.py#L70-L71)），id 是自增的、迁移播种顺序一变就错。**名称是稳定契约**。

**为什么不在后端过滤**：加了过滤参数就改了既有端点契约 → 破红线 → 既有 e2e 的字段集断言要改。**前端过滤是唯一零破坏的解法**。

**新链路记录在旧页面的可见性**：**完全不可见**（不进列表、不进统计、不影响既有 e2e 的条数断言）。

### 2.9 关键决策七：Prompt 模板入库与 `MockProvider` 分支

**模板入库**（迁移 `0037` 播种）：与 `0013` / `0027` 播种的做法一致——`task_type='incremental'`，`name='增量分析·匹配助手·防呆'`。

> **为什么 `task_type` 还是 `incremental` 而不是新建类型**：既有的 `task_type` 枚举里每个值对应**不同的根结构契约**（`document_parse` → `{"modules"}` / `incremental` → `{"conclusions"}` / `chapter_link_analyze` → `{"references"}`）。新链路的根结构是 `{"match", "impact_level", "confidence", "reasons"}`——**又是一个新契约**。

| 方案 | 做法 | 判断 |
|---|---|---|
| **A（采纳）**：`task_type='incremental'` + **name 前缀区分** + **prompt 前缀 `[MATCH_*]`** | 与既有 `0013` 播种同构 | ✅ 与 06/07/08 期的既有做法一致 |
| B：新增 `task_type='incremental_match'` | 根结构独立 | ❌ 要改 `prompt_templates` 的 CHECK + `MockProvider` 分支 + 运行留痕枚举——**改 3 处既有代码**，违反"既有零改动" |

**`MockProvider` 必须加分支**（P0-3 裁决，F20）：

```python
MATCH_SYSTEM_PREFIX = "[MATCH_SYSTEM]"
MATCH_DEFAULT_RESPONSE = json.dumps(
    {
        "match": "null",
        "has_history": False,
        "impact_level": "none",
        "confidence": 0.5,
        "reasons": ["mock 默认结果"],
    },
    ensure_ascii=False,
)
```

> **不加分支的后果**：mock 落到 `else` → 返回 `{"conclusions": []}` → **没有 `match` 字段** → L2 护栏三条（越界 / 自相矛盾 / 无理由）全部命中 → 结果全丢弃 → 「三类清单」断言**一条都过不了**。
>
> **既有 6 个分支一个字节不改**——与 06/07/08/10/12 期同款做法（那些期也都只**加**分支）。

**Prompt 装配顺序固定**（`match_prompt.py`，逐字可断言）：

```
[MATCH_USER]
─────────────────────────────────────────────
## 新需求实体
  名称 / 所属章节 / 命中段落摘录 / diff hunks 摘要
## 候选基线功能列表
  每条：名称 / 描述 / 所属功能·模块 / 溯源章节 / 是否入口类 / 是否运维侧词
## 输出要求
  重申 JSON 契约 + "只输出 JSON，不要其他内容"
─────────────────────────────────────────────
```

### 2.10 关键决策八：新链路的 `stats` 键全部加 `match_` 前缀

`incremental_analyses.stats` 是单列 JSON，旧链路已有 `diff_*` / `context_*` / `chunk_*`（[service.py](file:///d:/aitest_copilot/app/incremental/service.py#L262-L274)）。新链路若用 `diff_degraded_count` 这类名字会**与旧键撞名**，语义混淆（旧的是"章节级 diff 判定"，新的是"文本 diff 降级"）。

**裁决**：新链路全部键加 `match_` 前缀（`match_diff_degraded_count` / `match_upstream_truncated` / …）。**键集合与旧链路完全不相交**。

### 2.11 关键决策九：`graph_path` 只存 id 不存标题

与既有 `via_chapters`（[impact.py](file:///d:/aitest_copilot/app/incremental/impact.py#L526-L527) 只存 `(from, to)` 两个 id）**同构**：

- 章节改名后，历史记录的链路标题**不该被冻在旧值上**；
- 前端用 `scope-tree` 返回的章节树拼可读链（查不到才降级 `章节 #id`）。

---

## 3. 文件清单与改动量

### 3.1 后端（10 新建 + 10 改）

| 文件 | 动作 | 说明 |
|---|---|---|
| `app/models/incremental.py` | **改** | 加 `IncrementalMatchResult` 模型（既有 4 个模型零改动） |
| `app/models/llm.py` | **改** | `RUN_LOG_TASK_TYPES` **只加** `incremental_match`（既有 6 个值不动） |
| `app/llm/mock.py` | **改** | **只加** `[MATCH_SYSTEM]` 分支（既有 6 个分支不动） |
| `migrations/versions/0037_incremental_match_results.py` | **新建** | 1 张新表 + `incremental_analyses.root_chapter_ids` + **扩 `llm_run_logs` CHECK** + 播种匹配模板 |
| `migrations/versions/0038_match_target_module_name.py` | **新建**（T246） | `incremental_match_results.target_module_name` + `baseline_new_drafts.parent_module_name`（两列，可空，无外键） |
| `app/incremental/anchor.py` | **新建** | 锚定生效基线：基线实体集合 + 其旧章节正文定位 |
| `app/incremental/text_diff.py` | **新建** | 行级 hunks + 2000 字降级 |
| `app/incremental/match_config.py` | **新建** | 3 个新配置键 + 读侧兜底 + `_clamp_upstream_hops` |
| `app/incremental/graph_walk.py` | **改** | **仅新增** `build_reverse_adjacency`（`walk` / `build_adjacency` 零改动） |
| `app/incremental/match_prompt.py` | **新建** | Prompt 装配（固定顺序）+ L2 词表 |
| `app/incremental/match_context.py` | **新建** | 需求侧实体抽取 + 候选基线清单装配 |
| `app/incremental/matcher.py` | **新建** | 候选装配 + 逐实体调用 + 解析 + L2 护栏 + 三分类 |
| `app/incremental/match_router.py` | **新建** | 8 个新端点（T245 增至 8：多一个 `run-logs`） |
| `app/incremental/service.py` | **改** | 加 `create_match_analysis` + `run_scope_match`（既有函数零改动） |
| `app/incremental/schemas.py` | **改** | 加新 Pydantic 模型（既有模型零改动） |

### 3.2 前端（9 新建 + 3 改）

| 文件 | 动作 | 说明 |
|---|---|---|
| `web/src/pages/MatchAnalysisPanel.tsx` | **新建** | 页面骨架（顶部 + 左树 + 右 Tab） |
| `web/src/pages/MatchChapterTree.tsx` | **新建** | 可勾选章节树 |
| `web/src/pages/MatchEntityTable.tsx` | **新建** | 主表（8 列 + 固定行高 + 理由截断 + 【应用变更】） |
| `web/src/pages/MatchNewDraftPanel.tsx` | **新建** | Tab ② |
| `web/src/pages/MatchDiscardedPanel.tsx` | **新建** | Tab ③ |
| `web/src/pages/MatchTraceDrawer.tsx` | **新建** | 详情抽屉四段 |
| `web/src/pages/MatchProgressLog.tsx` | **新建**（T245） | 实时滚动进度面板（只滚自己，不抢页面滚动） |
| `web/src/pages/MatchRunLogDrawer.tsx` | **新建**（T245） | 运行留痕抽屉（读 `run-logs`） |
| `web/src/pages/matchMeta.ts` | **新建** | 纯函数（标签映射 / 理由折叠 / CSV / 树聚合） |
| `web/src/api/index.ts` | **改** | 加 6 个新 API 函数（含 T245 的 `fetchMatchRunLogs`）+ 新 TS 接口（**既有接口与函数零改动**；Tab ② 的草稿相关函数**已存在**，直接复用） |
| `web/src/pages/ProjectDetailPage.tsx` | **改** | 并列新增一个 Tab（既有 Tab 零改动） |
| `web/src/pages/ProjectIncrementalTab.tsx` | **改** | **兼容补丁：过滤新链路记录（1 行）**（§2.8） |

### 3.3 测试（10 新建 + 3 改）

| 文件 | 覆盖 |
|---|---|
| `tests/incremental/test_anchor.py` | AC-387 |
| `tests/incremental/test_text_diff.py` | AC-385 / AC-386 |
| `tests/incremental/test_graph_reverse.py` | AC-381 / AC-382 / AC-383 |
| `tests/incremental/test_match_prompt.py` | Prompt 装配逐字断言 |
| `tests/incremental/test_matcher_guards.py` | AC-372 ~ AC-380（**含变异测试**） |
| `tests/incremental/test_match_api.py` | AC-374 / AC-388 / AC-389 / AC-390 / AC-392 / AC-393 |
| `tests/e2e/test_match_analysis_ui.py` | AC-368 ~ AC-371 / AC-394 ~ AC-397 |
| `tests/e2e/test_match_solidify_ui.py` | 固化的 UI 全链路 + 409 冲突 |
| `tests/incremental/test_match_run_logs_api.py` | **T245**：`run-logs` 端点（归属过滤 / 空列表 200 / 分页 / 权限 / 无密钥泄露） |
| `tests/baselines/test_new_drafts_adopt_by_name.py` | **T246**：按模块名采纳（新建 / 同名复用 / 归档拒 / 空白归一 / 审计留痕） |
| `scripts/check_frontend_contract.py` | **改**：`EXPECTED_ENDPOINTS`（10 → **16**）+ `EXPECTED_PAIRS`（15 → **25**）+ `PAIRS` 加新 schema（T243 / T245） |

---

## 4. 固化闭环的技术细节（§4 是 spec §3.4 的落地）

### 4.1 主表【应用变更】的调用链

```
前端 POST /analyses/{id}/match-results/apply
   body: { items: [{target_type, target_id, label_type}] }
        ↓
match_router.py → 权限校验（成员 / 访客 403）
        ↓
service.py → 校验 label_type ∈ (changed, affected)  → 400 INVALID_IMPACT_REVIEW
        ↓
复用 impact.review_entities(session, project_id, analysis, actor, items)
        ↓
   ├─ apply.resolve_revision  → 项目内 submitted 快照（没有则新建，不自动批准）
        ↓
   └─ apply.write_labels
        ├─ baseline_labels     （标签行，status='active'）
        ├─ incremental_labels  （映射行，analysis_id ↔ baseline_label_id）
        └─ 目标已归档 → skipped_missing（不报错）
        ↓
写审计 incremental.impact.review
        ↓
返回 { reviewed_count, skipped_missing }
```

**为什么直接调 `impact.review_entities` 而不是自己调 `write_labels`**：前者已经把「标签校验 + 名字现查 + `resolve_revision` + `write_labels` + 审计」串好了，**复用它 = 零新增写逻辑**，且审计 action 与旧轨一致（便于追溯）。

### 4.2 批量固化的原子性（AC-390 的实现口径）

`write_labels` 用 SAVEPOINT 包住**单条**插入（[apply.py](file:///d:/aitest_copilot/app/incremental/apply.py#L286-L298)），单条冲突只回滚那一条——**但 SAVEPOINT 不回滚外层事务**。`get_db` 不 commit（[db.py](file:///d:/aitest_copilot/app/common/db.py#L75-L81)），异常时 `close()` → **整个事务回滚**。

**因此**：`DuplicateLabel` 向上抛出 → **本批已写入的标签与映射行全部消失**。

**UI 必须说清**：「该实体在同一基线版本下已有同类型标签，本批未写入任何标签，请先到基线管理清除后重试。」

### 4.3 词汇的技术落地

| 层 | 落地方式 |
|---|---|
| 前端文案 | `matchMeta.ts` 里定义常量 `APPLY_BTN_LABEL = '应用变更'` / `ADOPT_BTN_LABEL = '采纳并写入基线'`，两处引用 |
| 前端 testid | `match-apply-btn` / `match-adopt-btn`（**两个独立**） |
| 后端端点 | 两个**独立**端点（`/match-results/apply` 与既有 `/new-drafts/{id}/adopt`） |
| 审计 | 沿用既有 `incremental.impact.review`（**不新增** action） |
| 文档 | 本期所有新文档统一用「固化到基线」 |

**「评审回写」在旧组件里仍存在**（旧轨仍在用）——**红线只约束新代码**。

---

## 5. 降级方案与核心防御机制（**本节是本 plan 的重点**）

### 5.1 上游扩散防爆炸（四道闸）

**为什么这是最危险的一条**：上游是**反向图遍历**。图里一个"被广泛引用的公共章节"（比如"2. 接口规范"被 30 个章节引用）会让**所有引用方**都命中。1 跳就可能引入几十个章节，2 跳是**指数级**。**没有硬上限，一次分析就能把实体表撑爆**——而且是静默撑爆，用户只会觉得"结果好多"。

| 闸 | 机制 | 落地位置 | 验证 |
|---|---|---|---|
| **闸 ①** | **跳数硬上限 2**，配置值越界**钳制**不生效 | `match_config.py` 的 `_clamp_upstream_hops` | 单测：`0→1` / `1→1` / `2→2` / `99→2` / `-1→1` |
| **闸 ②** | **上游路径置信度 < 0.5 直接丢弃** | 反向遍历后过滤 | 单测：0.3 的上游路径 → 无受影响实体 |
| **闸 ③** | **单根上游命中 > 50 截断** + `stats.match_upstream_truncated` | 遍历后截断 | 单测：造 60 个引用方 → 命中 50 且 stats 标记 |
| **闸 ④** | 树徽标**只标跳数不标数量** | 前端 `MatchChapterTree` | e2e：上游徽标文案不含数量 |

**配套配置**（`system_settings`，读侧永远有兜底，落在**新建的 `match_config.py`**）：

| key | 默认 | 兜底行为 |
|---|---|---|
| `incremental.match.upstream_max_hops` | `1` | 缺失 / 非法 / 越界 → 回落 **1** |
| `incremental.match.upstream_enabled` | `true` | 缺失 / 非法 → 回落 **true** |
| `incremental.match.diff_text_limit` | `2000` | 缺失 / 非法 / < 500 → 回落 **2000** |

> **兜底口径沿用 `diffusion_config.py` 的既有约定**：配置坏掉**不能让分析失败**——扩散参数算错了用户看得见，但让分析直接报错代价更大。

**为什么上游默认只给 1 跳**：1 跳 = 「直接引用了根章节的那些章节」——这是**最确定**的受影响面。2 跳留给运营按需放开。

### 5.2 Diff 降级（超长文本不强算字符级差异）

**为什么这是必须的**：`difflib.SequenceMatcher` 在长文本上是 **O(n²)**。两个 20,000 字的章节做行级比对，最坏情况会**占住请求线程几十秒**——FastAPI 是同步端点，这会直接拖垮整个 worker。

| 情形 | 处理 | 产出 |
|---|---|---|
| 单段文本 ≤ **2000 字** | 走**行级 LCS** | `diff_excerpt.degraded = false`，含 `+行` / `-行` / 上下文行 |
| 单段文本 > **2000 字** | **降级为段落截取比对**：取前 N 段 + 后 N 段，输出**段级**差异标记（新增段 / 消失段 / 变更段），**不输出字符级高亮** | `diff_excerpt.degraded = true` + `degraded_reason='text_too_long'`；**`stats.match_diff_degraded_count` 计数（口径 = 降级的**章节**数，不是实体数）** |

**三条硬约束**：

1. ❌ **严禁**对超长文本调用 `SequenceMatcher`（降级路径里根本不该出现它）；
2. ✅ 降级**只降展示精度，不降判定能力**——匹配判定用的是「命中段落摘录」，不是 hunks。**降级后该条仍然产出结论**；
3. ✅ 降级**必须留痕**——`degraded` 标记 + stats 计数 + 详情抽屉② 顶部的降级提示，三处都要有。

**为什么不是"直接跳过 Diff"**：跳过 = 该章**没有证据**，用户点开详情抽屉看到空白，更困惑。降级 = 仍有"哪些段变了"的粗粒度信息 + 明确的降级说明。

**为什么阈值是 2000**：够覆盖绝大多数需求文档的章节（典型章节 500~1500 字），又足够小到 LCS 不会卡线程。

### 5.3 其他降级路径

| 情形 | 降级行为 | 可见性 |
|---|---|---|
| 基线实体**无溯源列** | 不参与 Diff，直接进候选清单 | 结果行标 `diff_source='unavailable'` |
| 章节 Diff **定位不到基线侧章节** | 同上 | 顶部提示条说明 |
| 候选清单 **< 3 条** | **照常分析**，但打 WARN | `stats.match_candidate_count` + 顶部提示条告警 |
| 模型调用**单实体失败** | 该实体丢弃，其余继续 | `discarded` 留痕 |
| 实体数 **> 100** | 截断 + WARN | `stats.match_entity_truncated` |
| 图快照**缺失** | 只跑 Diff，不跑图扩散 | `stats.match_graph_snapshot_missing` |
| 进度快照**进程重启丢失** | 轮询拿到「任务不存在」 | 前端显示「进度不可用」并**停止轮询**（12.9 期既有口径） |

---

## 6. 红线（零改动清单）

### 6.1 后端零改动清单

| # | 文件 / 对象 | 红线 |
|---|---|---|
| 1 | `incremental_conclusions` / `incremental_decisions` / `incremental_conflicts` / `incremental_labels` | **表结构零改动** |
| 2 | `baseline_new_drafts` / `baseline_labels` / `baseline_functions` / `baseline_feature_points` | **表结构零改动** |
| 3 | `app/incremental/router.py`（10 端点） | **零改动** |
| 4 | `app/incremental/impact_router.py`（8 端点） | **零改动**（`/new-drafts/{id}/adopt` 与 `/new-drafts` **复用**，不改） |
| 5 | `app/incremental/links_router.py`（9 端点） | **零改动** |
| 6 | `app/incremental/engine.py` / `second_pass.py` / `apply.py` / `context.py` / `context2b.py` | **零改动** |
| 7 | `app/incremental/graph_walk.py::walk` / `build_adjacency` | **零改动**（只新增 `build_reverse_adjacency`） |
| 8 | `app/incremental/chapter_diff.py` / `diffusion_config.py` | **零改动**（新链路另建 `text_diff.py` / `match_config.py`） |
| 9 | `app/common/errors.py` | **零改动**（409 / 400 复用既有码） |
| 10 | `app/baselines/new_drafts.py` / `app/baselines/approval.py` / `app/baselines/references.py` | **零改动** |
| 11 | `app/common/progress.py` | **零改动**（直接复用） |
| 12 | `app/llm/mock.py` 的**既有 6 个分支** | **零改动**（只**新增** MATCH 分支） |
| 13 | `app/models/llm.py` 的**既有 6 个枚举值** | **零改动**（只**新增** `incremental_match`） |

### 6.2 前端零改动清单

| # | 对象 | 红线 |
|---|---|---|
| 14 | `ProjectIncrementalDrawer.tsx` / `IncrementalImpactPanel.tsx` / `ImpactEntityTable.tsx` / `ImpactChapterTree.tsx` / `ImpactTraceDrawer.tsx` | **零改动** |
| 15 | `web/package.json` | **零改动**（零新增依赖） |
| 16 | 既有 API 函数与 TS 接口 | **零改动**（只新增） |
| 17 | `ProjectDetailPage.tsx` 的既有 Tab | **零改动**（只并列新增一个） |
| 18 | `ProjectIncrementalTab.tsx` | **只允许加 1 行过滤**（§2.8）——这是**唯一**被允许改的旧前端文件 |

### 6.3 测试零改动清单

| # | 对象 | 红线 |
|---|---|---|
| 19 | `tests/` 下**全部既有文件** | **零改动**（只新建） |

### 6.4 每条红线的验证方式

| # | 红线 | 怎么验 |
|---|---|---|
| 1 | 既有 4 张增量结果表零改动 | `git diff --stat app/models/incremental.py` 只含新增模型定义 |
| 2 | 既有端点零改动 | `git diff app/incremental/router.py app/incremental/impact_router.py app/incremental/links_router.py` 无实质变更 |
| 3 | 旧前端组件零改动 | `git diff --stat web/src/pages/{ProjectIncrementalDrawer,IncrementalImpactPanel,ImpactEntityTable,ImpactChapterTree,ImpactTraceDrawer}.tsx` 为空 |
| 4 | `ProjectIncrementalTab.tsx` 只加 1 行过滤 | `git diff web/src/pages/ProjectIncrementalTab.tsx` 只含一行 `filter` |
| 5 | 既有测试零改动 | `git diff --stat tests/` 只应出现新建文件（契约脚本除外） |
| 6 | `graph_walk` 既有语义不变 | 既有 `graph_walk` 单测全绿 + 新增反向测试**不修改**既有断言 |
| 7 | 不物理删除任何行 | `git diff` 中不出现 `DELETE FROM` |
| 8 | 标签写入只有一条通道 | 新代码不直接写 `baseline_labels`，只调 `apply.write_labels` / `adopt_draft` |
| 9 | 访客 403 与结清限管理员口径不变 | 新端点权限校验复用 `permissions`，单测断言 |
| 10 | 零新增 npm 依赖 | `git diff web/package.json` 为空 |
| 11 | 判定理由不撑行高 | e2e 断言行高 ≤ 40px 且理由单元格 `scrollWidth > clientWidth` |
| 12 | 图扩散可复现 | 分析记录绑 `target_graph_snapshot_id`，快照缺失走降级并写 `stats` |
| 13 | 每个 Task 改动文件数 ≤ 5 | `git diff --stat` 逐提交核对 |
| 14 | 「评审回写」词汇零残留 | `grep -rn "评审回写\|评审通过" web/src/pages/Match*.tsx web/src/pages/matchMeta.ts web/src/api/index.ts` **零命中**（**只查新代码**） |
| 15 | 两个固化按钮不合并 | 两按钮同时存在、testid 不同；后端**两个独立端点** |
| 16 | **上游跳数硬上限 2** | 单测断言 `0→1` / `1→1` / `2→2` / `99→2` / `-1→1`；配置越界同样钳制 |
| 17 | **超长文本禁止字符级 diff** | 单测断言 2500 字输入走段级降级路径，`degraded=true`；**不调用** `SequenceMatcher` |
| 18 | 409 不新增错误码 | `git diff app/common/errors.py` 为空 |
| 19 | **`llm_run_logs` CHECK 已扩** | 迁移往返后 `SHOW CREATE TABLE llm_run_logs` 含 `incremental_match`；`git diff app/models/llm.py` 只含枚举新增 |
| 20 | **`MockProvider` 既有分支未动** | `git diff app/llm/mock.py` 只含新增常量与新增 `elif` 分支 |

---

## 7. 测试计划

| 层 | 文件 | 覆盖 AC |
|---|---|---|
| 单测 | `tests/incremental/test_anchor.py` | AC-387 |
| 单测 | `tests/incremental/test_text_diff.py` | AC-385 / AC-386（含降级 + 变异测试） |
| 单测 | `tests/incremental/test_graph_reverse.py` | AC-381 / AC-382 / AC-383 |
| 单测 | `tests/incremental/test_match_prompt.py` | Prompt 装配逐字断言 |
| 单测 | `tests/incremental/test_matcher_guards.py` | AC-372 ~ AC-380（**必须含变异测试**） |
| 单测 | `tests/incremental/test_match_api.py` | AC-374 / AC-388 / AC-389 / AC-390 / AC-392 / AC-393 |
| e2e | `tests/e2e/test_match_analysis_ui.py` | AC-368 ~ AC-371 / AC-394 ~ AC-398 |
| e2e | `tests/e2e/test_match_solidify_ui.py` | 固化全链路 + 409 |

### 7.1 变异测试清单（**必做**，按 `specs/验证约定.md` §3.7 / §3.8）

| 变异 | 期望变红的用例 |
|---|---|
| 把上游钳制从 `1~2` 改成 `1~5` | `test_..._upstream_hops_clamped_to_two` |
| 把降级阈值从 2000 改成 999999 | `test_..._long_text_degrades_to_paragraph_compare` |
| 把 L2 护栏的「约束词强制 modify」去掉 | `test_..._constraint_entity_forced_to_changed` —— ⚠️ **用例已于 15.5 hotfix 改名并反转语义**（`test_..._constraint_entity_is_hinted_not_forced_to_changed`），现行变异是「把「仅提示」改回「改判」」 |
| 把 L2 护栏的「运维词剔除候选」去掉 | `test_..._ops_candidate_removed` |
| 把 L2 护栏的「入口类降权剔除」去掉 | `test_..._entry_candidate_downgraded` |
| 把「越界丢弃」去掉 | `test_..._out_of_candidate_is_discarded` |
| 把主表固化改成**直接 INSERT** `baseline_labels`（不写映射） | `test_..._apply_writes_mapping_row` |
| 把 Tab ② 固化改成**不复用** `adopt_draft` | `test_..._adopt_creates_entity_with_new_label` |
| 把 `match` 的唯一键加回 `root_chapter_id` | `test_..._entity_deduped_across_chapters` |
| 把 `MockProvider` 的 MATCH 分支删掉 | e2e 的「三类清单非空」断言 |

### 7.2 「丢弃类逻辑」的断言写法（§3.8 铁律）

L2 护栏的每条丢弃规则必须写成：

```python
# ① 该丢的确实丢了（定位到具体条目）
assert "MATCH_TARGET_OUT_OF_CANDIDATES" in [d["code"] for d in discarded]
# ② 丢的是那条（用 id 定位，防"丢错了条"）
assert out_of_candidate_id in [d["target_id"] for d in discarded]
# ③ 而"没串味的那条"还在（防"全丢"）
assert legal_target_id not in [d["target_id"] for d in discarded]
```

> **判据必须与被测对象解耦**：断言里出现丢弃码常量时，**同时断言它的字面量**（`assert CODE == "MATCH_NO_REASON"`），否则改常量也全绿（假绿）。

---

## 8. 验证命令（可直接复制）

```powershell
# ① 环境自检（必做）
.\.venv\Scripts\python.exe scripts\dev_check.py

# ② 单任务局部验证（先局部后全量）
.\.venv\Scripts\python.exe -m pytest tests/incremental/test_text_diff.py -k ac_385 -v

# ③ 后端全量（**必须串行**；不加 -q；不加 --deselect）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml
$x = [xml](Get-Content var\pytest-full.xml -Raw)
"tests=" + $x.testsuites.testsuite.tests + " failures=" + $x.testsuites.testsuite.failures + " errors=" + $x.testsuites.testsuite.errors

# ④ 迁移静态检查（改迁移后必跑，跑之前）
.\.venv\Scripts\python.exe scripts\check_migrations.py

# ⑤ 迁移结构复核（改迁移后必跑，跑之后）
.\.venv\Scripts\python.exe scripts\check_migration.py --table incremental_match_results
.\.venv\Scripts\python.exe scripts\check_migration.py --column incremental_analyses.root_chapter_ids
.\.venv\Scripts\python.exe scripts\check_migration.py --name ck_llmlogs_task_type

# ⑥ 迁移往返
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade -1
.\.venv\Scripts\alembic.exe upgrade head

# ⑦ 前端构建与 lint
cd web; npm run build; npm run lint; cd ..

# ⑧ e2e（自检 → 起服务 → 跑 → 收尾一条命令）
.\.venv\Scripts\python.exe scripts\run_e2e.py -k match

# ⑨ 契约脚本（新增端点后必跑）
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py
```

---

## 9. 实施中可能踩的坑（预判）

| # | 坑 | 表现 | 对策 |
|---|---|---|---|
| 1 | **上游扩散把实体表撑爆** | 单次分析出几百个受影响实体 | 四道闸（§5.1）；**T232 就要把钳制单测写出来**，不能等 T235 |
| 2 | **超长文本卡死请求线程** | `scope-run` 几十秒无响应 | 2000 字降级（§5.2）；**T231 就要把降级单测写出来** |
| 3 | **同步跑匹配占住 worker** | 整个后端被一个请求拖住 | 异步 + 后台线程（§2.6）；**后台线程自己开 session** |
| 4 | **后台线程复用请求 session** | 响应返回后 session 已关闭 → 后台线程报错 | `session_scope()` 自己开（§2.6 三条硬要求） |
| 5 | **`llm_run_logs` CHECK 违约** | 500（MySQL 3819） | 迁移扩 CHECK（§4.3）；**downgrade 必须先清残留行** |
| 6 | **`MockProvider` 无 MATCH 分支** | e2e 假绿（三类清单全空） | 加分支；e2e **必须断言清单非空** |
| 7 | **反向边的展示方向搞反** | 用户看到"引用方 → 根章" | 反向路径在**装配响应时换回来**；单测断言展示链方向 |
| 8 | **草稿行写错 `source`** | `baseline_new_drafts.source` 的 CHECK 不含新枚举 → 插入失败 | 只用既有枚举 `first_pass`；**不改 CHECK** |
| 9 | **`apply.write_labels` 拒绝 `unchanged`** | 主表勾了 `unchanged` 行 → 抛错 | 前端**不渲染** `unchanged`（主表只有两类）；后端也校验并返回 400 |
| 10 | **同名草稿重复** | Tab ② 采纳时同名实体已存在 | 复用 `adopt_draft` 的既有校验；按既有口径透传 |
| 11 | **`root_chapter_ids` 存 JSON 后类型不匹配** | 读回来是 `list[int]` 还是 `list[str]` 不确定 | 写入与读取统一 `int`；单测断言类型 |
| 12 | **e2e 造数缺图快照** | 扩散查不到边 → 结果为空 → 用例误判 | 造数时**必须建快照**；或显式断言 `stats.match_graph_snapshot_missing` |
| 13 | **e2e 清理不认新表** | 删分析记录时被新表挡住 | `incremental_match_results` 的 FK 是 CASCADE → 自动级联；**仍要显式加一行**（T241） |
| 14 | **组件超 400 行** | 违反 `验证约定` §4.3 | 已按职责拆成 7 个文件（§3.2）；新增时若超标先拆 |
| 15 | **候选清单只有 1 条** | 12.10 期事故重演 | 复用修复后的 `approved_entities`；`< 3` 打 WARN；e2e 断言候选数 |
| 16 | **反引号 / 多引号在 SQL 里出错** | 名字含 `'` → 查询报错 | 全部走 SQLAlchemy 参数化，**不拼字符串** |
| 17 | **固化后不刷新页面** | 用户点了【应用变更】但表没变 | 固化成功后**重新拉取 match-results + scope-tree**；断言标签行数变化 |
| 18 | **409 后用户以为部分成功** | 勾了 5 条，冲突 1 条，用户以为另外 4 条进去了 | UI 文案写明「本批未写入任何标签」（§4.2） |
| 19 | **pytest 并行执行** | Deadlock / SAVEPOINT 错误 | **全量必须串行**（`验证约定` §3.5） |
| 20 | **`difflib` 导入位置** | 在模块顶层 import 会拖慢无关用例 | 只在 `text_diff.py` 内 import；不扩散到别的模块 |

---

## 10. 交付节奏

| 批次 | 任务 | 出口 |
|---|---|---|
| **S0 底座** | T229 ~ T236 | API 跑通闭环（建记录 → 异步匹配 → 三类清单） |
| **S0.5 固化** | T237 ~ T238 | 写库路径全绿（标签 + 映射 + 409） |
| **S1 UI** | T239 ~ T241 | 新入口可走通全链路 + 旧页面兼容补丁 |
| **S2 收口** | T242 ~ T244 | 全量 / e2e / build / lint / **契约脚本**全绿 |
| **S3 退役** | T244（同上，独立 Review） | 旧组件删除，旧 e2e 迁移 |

> **每个任务完成后停下汇报并等待确认**（细颗粒度交付红线）。
> **S3 独立排期**，本期结束时旧轨仍在。
