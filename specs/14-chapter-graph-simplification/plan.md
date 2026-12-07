# 14 期 · 章节引用图与增量扩散统一重构 · 技术方案（plan）

> 配套：`spec.md`（AC-338 ~ AC-367）/ `tasks.md`（T212 ~ T228）
> 上游整体方案：`.trae/documents/14-chapter-graph-simplification.md`

---

## 1. 用户点名的问题 · 逐条回答

### Q1 引用图如何只存事实、不绑定扩散策略？

**答**：图模块只保留 5 类能力——新增、编辑类型、采纳、作废、快照；对外只回答三个问题：某版本有哪些边、边的两端是谁、当前状态是什么。**判重、状态流转、审计**属于图自身职责；**边类型是否参与扩散、几跳、置信度阈值**一律不读。

落地证据：
- 删除 `impact.py` / `second_pass.py` 里的 `_PROPAGATION_LINK_TYPES` 常量（T218 ~ T220）；
- 图模块代码中不出现 `max_hops` / `weight` / `decay` / `propagation`（`tasks.md` §4 红线 1 用 grep 验）；
- `CHAPTER_LINK_TYPES`（事实枚举）保留不删。

### Q2 历史结果如何不被后续改图影响？

**答**：COW 快照。基线确认时把 `approved` 边复制一份到 `chapter_graph_snapshot_edges`；分析记录只读快照。改图、作废、新增都不触碰已有快照。

边界处理：
- 基线确认时可能还没抽边 → 空快照；分析启动时检测 `edge_count=0` 且活跃边非空 → 重建并记 `graph_snapshot_rebuilt`（spec §3.8）；
- 存量分析无快照 → `legacy` 降级读活图 + `snapshot_missing` 提示。

### Q3 增量分析完整流程怎么走？

**答**：8 步（方案 §4.1）。关键顺序：**diff 决定送谁 → 建图快照与邻接表 → 组装上下文 → AI 第一遍 → graph_walk → 映射聚合 → 落库 → 输出**。其中 `[5]` 扩散不依赖 `[4]` 的 AI 结果（种子来自 diff + 历史 + 草稿），可与 AI 并行，`[6]` 才汇合。

### Q4 分块怎么解决上下文溢出？

**答**：分层组合。
- 第 0 层 diff：未变章节零 AI；
- 第 1 层 S1 升级：正文 + 1 跳引用章节首尾摘录；
- 第 2 层超长章节按语义边界二次切分（标题 > 空行 > 句号 > 硬切）；
- 第 3 层 S4 图驱动局部校验，默认关。

**严格 1 跳**：R 只读邻接表一层，代码里不出现递归遍历。

### Q5 哪些是 AI、哪些是结构化？

**答**：AI 只做三件事（识别引用边、判定章节内实体结论、写理由）。diff、R 集合、摘录、串味校验、图遍历、连乘、断环、标签聚合、快照、审计、权限全部结构化。自检：换 `MockProvider` 后整链路结果必须一致。

### Q6 输出形态与异常怎么处理？

**答**：对外只有一份结论清单；链路只在实体行溯源详情里只读展示。异常矩阵见 spec §7.4 / 方案 §7.4，覆盖环路、孤立节点、无映射、AI 失败、快照缺失、空图、边两端章节被删、并发编辑、配置非法、上下文缺失 / 串味 / 挤占。

### Q7 风险、顺序、优先级？

**答**：三批：P0 解耦（图三态 + 快照 + 统一引擎）→ P1 替换与增强（改接、绑定、diff、上下文、切分、UI）→ P2 收尾（e2e、收官）。每批可独立上线，靠开关回滚。

---

## 2. 技术方案与取舍

### 2.1 引用图三态：为什么删唯一键而不是加 `status`

| 方案 | 优点 | 缺点 | 结论 |
|---|---|---|---|
| A 唯一键加 `status` | DB 级防重 | 只能容纳「approved + voided」各一条，二次作废重建撞 1062 | ❌ |
| B 删唯一键 + 服务层判重 | 语义正确、可多次重建 | 少一道 DB 防线 | ✅ |
| C 生成列（仅活跃行填充唯一键） | 保留 DB 唯一 | 引入生成列，MySQL 立即计算坑已有前科 | ❌ |

**判重 SQL 口径**：

```
WHERE version_id=? AND from_chapter_id=? AND link_type=?
  AND status <> 'voided'
  AND ((to_chapter_id=?) OR (entity=?))
```

**注意**：`status <> 'voided'` 覆盖 `pending` 与 `approved`——否则同一目标可以同时存在一条 pending 和一条 approved，造成双份。

### 2.2 软作废与既有语义

- `DELETE` 保持 204，只改实现；
- `voided` 行不参与任何消费（消费侧统一 `status='approved'`）；
- 作废写三个字段 + 审计 `document.chapter_link.delete`（沿用旧 action，便于既有审计断言零改动）。

### 2.3 编辑接口的字段白名单

```python
class ChapterLinkUpdate(BaseModel):
    link_type: str                              # 唯一允许字段
    model_config = ConfigDict(extra="allow")    # 多余字段交给服务层显式拦截
```

**为什么不用 `extra="forbid"`**：`forbid` 由 Pydantic 直接返回 422，与项目「服务层 400 + 业务错误码」口径不一致，前端拿不到 `CHAPTER_LINK_FIELD_NOT_EDITABLE`。改用 `allow` + 服务层检查 `model_extra` 中是否出现 `from_chapter_id` / `to_chapter_id` / `entity` / `confidence` → 400（与 08 期既有做法一致）。

**类型与目标形态校验**：

| 新类型 | 边现状 | 结果 |
|---|---|---|
| `mentions_entity` | 有 `to_chapter_id` | 400（实体边不允许章节目标） |
| `references` / `depends_on` | 只有 `entity`、`to_chapter_id IS NULL` | 400（章节边必须有目标章节，否则被消费侧静默过滤） |
| 其余 | — | 允许 |

### 2.4 快照存储：为什么用两张表而不是 JSON 一列

| 方案 | 查询 | 迁移 | 结论 |
|---|---|---|---|
| A 两张表 | 可按 snapshot_id + from/to 建索引，`graph_walk` 直接查 | 多两表 | ✅ |
| B 快照头存 JSON 边集 | 少一张表 | 每次分析解析整段 JSON，无法按章节查；JSON 字段难校验 | ❌ |

明细表**复制语义字段**而不是只存 `source_link_id`——否则边被编辑后快照仍"跟着变"。

### 2.5 `content_hash` 的确定性

见 spec §4.3。实现要点：

```python
def canonical_rows(edges) -> list[dict]:
    rows = [
        {
            "from_chapter_id": e.from_chapter_id,
            "to_chapter_id": e.to_chapter_id,   # None 保持 None
            "entity": e.entity,                 # None 保持 None
            "link_type": e.link_type,
            "confidence": f"{e.confidence:.2f}" if e.confidence is not None else None,
            "source": e.source,
        }
        for e in edges
    ]
    rows.sort(key=lambda r: (
        r["from_chapter_id"], r["link_type"],
        -1 if r["to_chapter_id"] is None else r["to_chapter_id"],
        "" if r["entity"] is None else r["entity"],
    ))
    return rows

def content_hash(edges) -> str:
    payload = json.dumps(
        canonical_rows(edges), sort_keys=True,
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
```

**坑**：`Decimal` 必须转字符串；直接 `json.dumps(Decimal)` 会抛 `TypeError`。**固定用 `f"{value:.2f}"`**——`str(Decimal('0.8'))` 是 `'0.8'`、`str(Decimal('0.80'))` 是 `'0.80'`，同一语义会算出不同 hash。单测必须覆盖「0.8 与 0.80 同 hash」。

### 2.6 快照查询：一次查完，禁止 N+1

`load_snapshot_edges(session, snapshot_id) -> list[SnapshotEdge]` 单条 select，返回带 `from/to/link_type/confidence/source` 的轻量 dataclass。`graph_walk` 与 `context_builder` 都消费它。

**服务落点（架构裁决）**：快照服务放 `app/common/graph_snapshot.py`，只依赖 `app/models/chapter_graph.py`：

- `documents/service.py::activate_version` 调它建**基线图快照**；
- `incremental/service.py` 调它建 / 复用**目标图快照**并 `load_snapshot_edges`；
- 避免 `documents → incremental` 反向依赖。

### 2.7 统一引擎的数据结构

```python
@dataclass(frozen=True)
class WalkEdge:
    from_chapter_id: int
    to_chapter_id: int
    link_type: str
    confidence: Decimal      # NULL 已归一为 1.0
    source: str

@dataclass(frozen=True)
class WalkPath:
    from_chapter_id: int
    to_chapter_id: int
    hops: int
    path_confidence: Decimal
    strength: str
    chain: tuple[WalkEdge, ...]

@dataclass(frozen=True)
class WalkResult:
    paths: tuple[WalkPath, ...]
    visited: frozenset[int]
    cycle_cut_count: int
    unreachable_seeds: tuple[int, ...]
```

**实现选择**：BFS 层序（与 13 期原实现一致），`global_visited` 时用全局集合，`path_visited` 时用路径集合。`max_hops` 钳制：波及 1~5，第二遍外部固定传 1。

**必须保留的语义**（与原实现逐条对齐）：

| 语义 | 原实现 | 新实现 |
|---|---|---|
| 跳数 | `hops >= hops_limit` 停止 | 同 |
| 环路 | 全局 visited，种子起算已访问 | 同 |
| 连乘 | `Π confidence`，NULL 视 1.0 | 同（建邻接表时归一） |
| 同起点终点 | 保留最高置信路径 | 同 |
| 排序 | `(hops, to, from)` | 同 |
| 强度 | ≥0.80 强 / ≥0.50 中 / 其余弱 | 同 |

### 2.8 第二遍改接（行为等价）

原 `propagate_impacts` 是**单层循环**，直接往冲突队列塞 `possible_impact`。改接方式：

```python
adjacency = build_adjacency(load_snapshot_edges(sid), config)
result_walk = walk(adjacency, seeds=[seed_of_strong_chapters], config=replace(cfg, max_hops=1))
for path in result_walk.paths:
    # 原逻辑：源章节有 changed/affected 结论 → 目标章节实体进冲突
```

**等价判据**：不比 `paths`（原实现没有 paths），只比 `possible_impact` 的条数、实体集合、标签、冲突原因。

**关键约束**：`max_hops=1` 是硬编码传入，不读全局配置（spec §3.10）。

### 2.9 章节 diff

```python
@dataclass(frozen=True)
class ChapterDiff:
    chapter_id: int
    status: str            # added / modified / unchanged / moved / deleted
    old_hash: str | None
    new_hash: str | None
    matched_by: str        # path / content / none
    position_changed: bool
```

匹配顺序：
1. 标题路径精确匹配（复用 `links.py::_title_path` 的归一化思路，但**不改该文件**，在 `chapter_diff.py` 内重写一份纯函数）；
2. 路径未命中 → 正文 hash 匹配（判为移动）；
3. 都未命中 → 新增。

**注意**：`_title_path` 在 `links.py` 里是私有函数，`chapter_diff.py` 不 import 私有函数，避免耦合；测试锁定两者对同一标题的解析结果一致。

### 2.10 上下文组装

```python
@dataclass(frozen=True)
class ChapterContext:
    chapter_id: int
    title: str
    excerpt: str            # 首尾摘录
    order_key: tuple        # (-confidence, seq)

def collect_context(
    adjacency: dict[int, list[WalkEdge]],
    chapter: DocumentChapter,
    chapters_by_id: dict[int, DocumentChapter],
    config: ContextConfig,
) -> ContextResult:
    """只读 adjacency[chapter.id] 一层；不递归。"""
```

**摘录算法（T1）**：
1. 按 `\n\n` 切段；
2. 取首段（≤500 字）与末段（≤500 字）；
3. 段超 500 字 → 字符截断；
4. 全文不足 1000 字 → 直接返回全文（不重复拼接）。

**Prompt 拼装**：在 `context.py::build_user_prompt` 末尾追加，不碰前缀段落顺序。

```python
def build_user_prompt(..., context_block: str = "") -> str:
    base = f"{prefix}{body}"
    if not context_block:
        return base          # 逐字节不变
    return f"{base}\n\n{context_block}"
```

**硬约束位置与「零改动」口径的统一**：

- `build_prompt_prefix` **允许新增可选参数** `context_constraint: str = ""`；
- 默认空串时，输出与改造前**逐字节一致**（冻结断言保护）；
- 零改动清单第 5 条相应改为「`build_prompt_prefix` 的**默认参数路径**逐字节不变」，验证方式为「冻结断言全绿 + `git diff` 只出现新增可选参数与纯追加分支」；
- 这样既满足「上下文实体不得判为本章节实体」的提示，又不破坏 AC-78 / AC-280 / AC-281 / 12.6 / 12.7。

### 2.11 串味校验

```python
def detect_leak(
    conclusion_name: str,
    s_content: str,
    s_baseline_names: set[str],
    ctx_titles: set[str],
    ctx_entity_names: set[str],
) -> bool:
    name = normalize_name(conclusion_name)
    hit = name in ctx_titles or name in ctx_entity_names
    if not hit:
        return False
    if name in s_baseline_names:
        return False
    if name in normalize_text(s_content):
        return False
    return True
```

**性能**：`name in s_content` 是字符串包含判断，单章正文在 10k 字量级、结论数十条，可接受；若后续变慢再加 n-gram 索引。

### 2.12 切分与合并

- 切分点优先级：`\n#` 标题 > `\n\n` 空行 > `。` / `\n` > 硬切；
- overlap：最后一整段（≤10% 预算）；
- 表格 / 代码块：识别 ``` 与 `|` 连续行，不从中切；
- 合并：同实体取 rationale 最长且 confidence 最高；标签按 `changed > affected > unchanged > new`。

### 2.13 前端单 Tab 与溯源详情

- `ProjectIncrementalDrawer` 去掉 `Tabs`，保留原「结论总览」内容；
- 新增 `ImpactTraceDrawer`，props 接收 `entity` + `paths` + `chain`，只读渲染；
- `impact-paths-collapse` testid 挂在 `ImpactTraceDrawer` 的容器上；
- 实体表行点击 → `setTraceEntity`；行操作保留回写 / 撤销。

---

## 3. 文件清单与改动量

### 3.1 新建

| 文件 | 职责 | Task | 预估行数 |
|---|---|---|---|
| `migrations/versions/0035_chapter_link_voided.py` | 三态 + 新列 + CHECK 重建 + 索引调整 | T212 | ~120 |
| `migrations/versions/0036_chapter_graph_snapshot.py` | 快照两表 + 绑定列 | T216 | ~150 |
| `app/models/chapter_graph.py` | 快照两表 ORM | T216 | ~110 |
| `app/common/graph_snapshot.py` | 创建 / 复用 / hash / 查询（中立模块，documents 与 incremental 共用） | T217 | ~180 |
| `scripts/backfill_graph_snapshots.py` | 存量回填（幂等） | T217 | ~90 |
| `app/incremental/graph_walk.py` | 唯一图遍历纯函数 | T218 | ~200 |
| `app/incremental/diffusion_config.py` | 配置读取 + 兜底 | T218 | ~90 |
| `app/incremental/chapter_diff.py` | 指纹 / 路径匹配 / diff | T222 | ~160 |
| `app/incremental/context_builder.py` | R 集合 / 摘录 / 串味 / 预算 | T223 + T224 | ~260 |
| `app/incremental/chunking.py` | 切分 / overlap / 合并 | T225 | ~180 |
| `web/src/pages/ImpactTraceDrawer.tsx` | 只读溯源详情浮层 | T226 | ~160 |
| `tests/incremental/test_chapter_link_voided.py` | AC-339/340 | T213 | ~180 |
| `tests/incremental/test_chapter_link_edit.py` | AC-341/342/343 | T214 + T215 | ~200 |
| `tests/incremental/test_graph_snapshot.py` | AC-344/345/346 | T216 + T217 | ~240 |
| `tests/incremental/test_graph_walk.py` | AC-347/348 | T218 | ~260 |
| `tests/incremental/test_second_pass_equivalence.py` | AC-349 | T219 | ~160 |
| `tests/incremental/test_impact_equivalence.py` | AC-350/351 | T220 | ~180 |
| `tests/incremental/test_analysis_snapshot_bind.py` | AC-352/353 | T221 | ~160 |
| `tests/incremental/test_chapter_diff.py` | AC-354/355 | T222 | ~200 |
| `tests/incremental/test_context_builder.py` | AC-356/357/358/359/360 | T223 + T224 | ~320 |
| `tests/incremental/test_chunking.py` | AC-361 | T225 | ~180 |
| `tests/e2e/test_incremental_impact_single_tab_ui.py` | AC-362/363/364 | T226 + T227 | ~200 |

### 3.2 修改

| 文件 | 改动 | Task |
|---|---|---|
| `app/models/chapter_link.py` | 三态常量 + 5 个新列 + 索引声明 | T212 |
| `app/incremental/links.py` | 软作废 / 判重 / 编辑 / history | T213 ~ T215 |
| `app/incremental/links_router.py` | DELETE 语义 + PATCH + history 路由 | T213 ~ T215 |
| `app/incremental/schemas.py` | `ChapterLinkUpdate` / 列表响应字段 / history 响应 | T214 + T215 |
| `app/models/document.py` | `baseline_snapshots.graph_snapshot_id` | T216 |
| `app/models/incremental.py` | 两个快照列 | T216 |
| `app/incremental/second_pass.py` | 改接 `graph_walk`，删本地边查询 | T219 |
| `app/incremental/impact.py` | 改接 `graph_walk`，删 `build_adjacency` / `traverse` / 手动种子 | T220 |
| `app/incremental/service.py` | 绑定快照 / diff 过滤 / 产出打标 | T221 + T222 |
| `app/documents/service.py` | **仅新增一次「建基线图快照」调用**（`activate_version` 内），既有逻辑零改动 | T221 |
| `app/incremental/router.py` | `force_full` 参数 | T222 |
| `app/incremental/engine.py` | diff 过滤 / 上下文注入 / 切分 | T222 ~ T225 |
| `app/incremental/context.py` | 上下文块追加 + 新约束常量 | T223 + T224 |
| `web/src/pages/ChapterLinkTable.tsx` | 编辑入口 / voided 展示 | T215 |
| `web/src/pages/ChapterLinkDetailModal.tsx` | 修改记录区 | T215 |
| `web/src/pages/ProjectIncrementalDrawer.tsx` | 单 Tab | T226 |
| `web/src/pages/IncrementalImpactPanel.tsx` | 删手动种子 / 链路区 | T226 |
| `web/src/pages/ImpactEntityTable.tsx` | 行操作 / 溯源入口 / 导出 | T226 |
| `web/src/api/index.ts` | 新端点 / 字段 / 参数 | T215 + T226 |
| `scripts/check_frontend_contract.py` | 计数与清单（本期**不改**，仅确认全绿） | T227 |
| `tests/incremental/test_chapter_link_delete.py` | 5 条断言改软作废 | T213 |
| `tests/incremental/test_chapter_link_models.py` | 三态常量 | T212 |
| `tests/incremental/test_impact_seeds.py` | 删手动通道 3 条 | T220 |
| `tests/incremental/test_impact_api.py` | 删 manual 参数用例 | T220 |
| `tests/e2e/test_incremental_impact_ui.py` | 单 Tab 交互 | T227 |
| `PROGRESS.md` | 状态回填 | T228 |

### 3.3 不动

`app/baselines/*`、`app/test_points/*`、`app/test_cases/*`、`app/llm/*`、`app/process_baselines/*`、`tests/` 下与本期无关的既有文件。

**`app/documents/` 的例外（唯一一处）**：`app/documents/service.py` 的 `activate_version` **允许新增一次建图快照调用**；该文件其余逻辑与其他 documents 文件一律零改动。理由见 spec §3.4：不在这里建快照，历史稳定性目标无法达成。

---

## 4. 零改动清单（红线）

| # | 零改动项 | 怎么验 |
|---|---|---|
| 1 | `app/baselines/` 全部文件 | `git diff --stat app/baselines/` 为空 |
| 2 | `app/documents/` 全部文件 | `git diff --stat app/documents/` **只允许出现 `service.py`**，且该文件 diff 只含「建基线图快照」新增行 |
| 3 | `app/llm/` 全部文件 | 同上 |
| 4 | `app/incremental/apply.py` | 同上 |
| 5 | `app/incremental/context.py` 的 `build_prompt_prefix` **默认参数路径** | 冻结断言（AC-78 / 280 / 281 / 12.6 / 12.7）全绿；`git diff -U0` 只出现新增可选参数与纯追加分支，无既有分支改写 |
| 6 | 既有冻结断言（AC-78 / 280 / 281 / 12.6 / 12.7） | 对应测试文件零改动且全绿 |
| 7 | 13 期「扫描不落库」 | `test_impact_api.py` 的行数断言不变 |
| 8 | 权限口径与访客错误码 | `test_permissions.py` / 访客矩阵零改动 |
| 9 | 既有 testid | `grep` 断言 `impact-paths-collapse` 等仍存在 |
| 10 | `web/package.json` | `git diff` 为空（不新增依赖） |
| 11 | 第二遍 1 跳语义 | 全局 `max_hops=2` 时 `test_second_pass_equivalence` 仍绿 |

---

## 5. 测试计划

| 层 | 文件 | 覆盖 AC |
|---|---|---|
| 迁移 | `test_chapter_link_migration.py`（改）+ 新增断言 | AC-338 / AC-344 |
| 引用图 | `test_chapter_link_voided.py` / `test_chapter_link_edit.py` | AC-339 ~ AC-343 |
| 快照 | `test_graph_snapshot.py` | AC-344 ~ AC-346 |
| 引擎 | `test_graph_walk.py` | AC-347 / AC-348 |
| 等价 | `test_second_pass_equivalence.py` / `test_impact_equivalence.py` | AC-349 ~ AC-351 |
| 流程 | `test_analysis_snapshot_bind.py` / `test_chapter_diff.py` | AC-352 ~ AC-355 |
| 上下文 | `test_context_builder.py` | AC-356 ~ AC-360 |
| 切分 | `test_chunking.py` | AC-361 |
| 前端 | `npm run build` + `lint` + 契约脚本 + 新增 e2e | AC-362 ~ AC-364 |
| 收官 | 全量 + 红线核对 | AC-365 / AC-366 |

**变异测试必做项**：

| 变异 | 必须抓红的用例 |
|---|---|
| 断环条件删掉 | `test_graph_walk` 环路用例 |
| 置信度改成相加 | `test_graph_walk` 连乘用例 |
| R 计算改为递归两层 | `test_context_builder` A→B→C 用例 |
| 串味校验去掉「S 正文未出现」条件 | 同名合法目标保留用例 |
| `content_hash` 排序键换成 `id` | 不同查询顺序 hash 一致用例 |
| 空快照不重建 | `test_analysis_snapshot_bind` 空图用例 |
| 上下文优先于正文 | `context_dropped` 用例 |

---

## 6. 验证命令

```powershell
# 环境自检
.\.venv\Scripts\python.exe scripts\dev_check.py

# 单任务定向
.\.venv\Scripts\python.exe -m pytest tests\incremental\test_graph_walk.py -v

# 增量模块全量
.\.venv\Scripts\python.exe -m pytest tests\incremental -v

# 后端全量（串行、干净库、读 junit 统计）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest --junitxml=var/pytest-full.xml

# 前端
cd web; npm run build; npm run lint; cd ..
.\.venv\Scripts\python.exe scripts\check_frontend_contract.py

# e2e
.\.venv\Scripts\python.exe scripts\run_e2e.py -k "incremental_impact"

# 迁移（check_migration.py 只接受 --column / --name / --table，没有 --revision）
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe scripts\check_migration.py --skip-upgrade `
  --column document_chapter_links.updated_by `
  --column document_chapter_links.voided_at `
  --name ck_chlinks_status
.\.venv\Scripts\python.exe scripts\check_migration.py --skip-upgrade `
  --table chapter_graph_snapshots --table chapter_graph_snapshot_edges
```

> **唯一键是否真的删掉，不能靠脚本证明**：`check_migration.py` 只能比对 alembic 报告的漂移。
> T212 / T216 的最终判据是 `SHOW CREATE TABLE` 人工核对（已写进 tasks 的实跑核对点）。

---

## 7. 预判的坑

| # | 坑 | 表现 | 对策 |
|---|---|---|---|
| 1 | `alter_column` 重置注释 | `alembic check` 报漂移 | 每次 `alter_column` 必带 `existing_type` / `server_default` / `comment` |
| 2 | MySQL 不支持原地改 CHECK | `ALTER TABLE ... MODIFY CHECK` 语法错误 | `DROP CHECK` + `ADD CONSTRAINT` 两步；先 `SHOW CREATE TABLE` 拿真名 |
| 3 | `downgrade` 遇 `voided` 行 | 重建两值 CHECK 失败 | 回滚前先处理 `voided`：若该目标**没有**重建后的活跃边，`UPDATE status='approved'`；**若有**，必须先删除/再作废新边，否则恢复唯一索引必撞 1062。数据破坏风险高，建议 `0035` 只给人工处置 SQL，不写自动 downgrade |
| 4 | 删唯一索引前未确认类型 | 索引名对不上静默失败 | `SHOW CREATE TABLE` 确认后再写迁移 |
| 5 | `json.dumps(Decimal)` / `str(Decimal)` 格式漂移 | `TypeError` 或 `0.8` ≠ `0.80` 导致假阳性 | 先转 `f"{value:.2f}"`，单测锁「0.8 与 0.80 同 hash」 |
| 6 | hash 依赖查询顺序 | 同图不同 hash，假阳性告警 | 语义键排序 + 单测锁定 |
| 7 | 空快照被当「无受影响」 | 基线侧扩散永远为空 | `edge_count=0` 单独判、单独重建 |
| 8 | 上下文块破坏了前缀冻结断言 | 12.6 / 12.7 转红 | 上下文只追加在正文之后；R 为空不拼 |
| 9 | 上下文把正文挤出预算 | 正文被截断，判定失真 | 硬优先级「正文 > 上下文」 |
| 10 | 串味校验误杀同名合法目标 | 合法结论丢失 | 三条件豁免 + 两个反向用例 |
| 11 | 第二遍跟随全局跳数 | 运营调 2 跳悄悄改第二遍 | `max_hops=1` 硬编码传入 |
| 12 | 前端 `ImpactChapterTree` 仍可勾选 | 与 D3 冲突 | 波及侧移除勾选，树仅展示；`ChapterPicker` 保留给草稿 |
| 13 | 导出受分页影响 | 只导出当前页 | 导出基于筛选后的全量数组，前端生成 CSV |
| 14 | e2e 依赖滚动位置 | flaky | 用条件等待，不用 `sleep` |
| 15 | `-n auto` 跑全量 | MySQL Deadlock | 全量必须串行 |
