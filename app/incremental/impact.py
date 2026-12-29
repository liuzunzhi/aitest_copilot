"""变更波及分析（影响面探测）· 两阶段扫描引擎（13 期）。

**扫描部分纯函数 + 只读**：不写任何表，结果实时算、阅后即焚（spec §1.2）。
写库只有三处：评审回写、草稿采纳、结清——扫描部分一处理都不写。

两阶段：

1. **章节级扩散**（T194 种子 / T195 三跳 BFS）：找出「从变更源出发，沿章节引用图
   最多 3 跳能到达哪些章节」；
2. **实体级映射**（T196）：把到达的章节映射成「受影响实体清单」。

本模块按任务分四段落地：

| 能力 | 函数 | 归属 |
|---|---|---|
| 种子提取（三通道合并） | `_seed_chapters` | **T194（本 Task）** |
| 邻接表 + 3 跳 BFS | `build_adjacency` / `traverse` | T195 |
| 实体映射 | `resolve_entities` | T196 |
| 评审回写（写库） | `review_entities` | **T198** |

**核心语义（spec §3.1）**：标签属于**基线实体**，章节本身没有标签。
种子章节的判定依据是「该章节内是否含有带 `changed` / `affected` 标签的实体」，
而不是「章节被打了标签」。

**14 期 T222 补了一条通道外的输入**：diff 判定出「正文没变」的章节
（`unchanged_chapter_ids`）**不进种子**，但要进实体清单（走通道 B 兜底）。
详见 `resolve_entities` 的 docstring。
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.baselines import service as baseline_service
from app.common.audit import write_audit
from app.common.errors import InvalidImpactReview
from app.common.graph_snapshot import load_active_edges
from app.incremental import apply as apply_module
from app.incremental.diffusion_config import DiffusionConfig
from app.incremental.graph_walk import (
    WalkEdge,
    WalkPath,
    WalkSeed,
)
from app.incremental.graph_walk import build_adjacency as build_walk_adjacency
from app.incremental.graph_walk import walk
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineRevision,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.chapter_link import DocumentChapterLink
from app.models.document import DocumentChapter
from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalConclusion,
    IncrementalLabel,
)
from app.models.user import User

# 种子标签：与 `second_pass._STRONG_LABELS` 同口径（changed / affected）。
# **不跨模块 import 私有常量**：两处各自声明的代价是「改一处要记得改另一处」，
# 但比「import 别人的下划线变量」更不容易在重构时静默错位。
SEED_LABELS = ("changed", "affected")

# 跳数上限（spec §5.2）：`max_hops` 钳制在 1~3，超出取边界值不报错。
# **14 期 T220：保留 3 这个值**——它是 13 期已发布的产品行为
# （接口契约里有「max_hops=99 → 3」的断言），本期不改变它。
# 统一引擎 `graph_walk` 自己的上限是 5，本模块钳到 3 再传进去。
_MAX_HOPS_LIMIT = 3

# 强度分档阈值（spec §5.5）：强 ≥ 0.80 / 中 0.50~0.80 / 弱 < 0.50。
# **14 期 T220：与 `graph_walk` 的阈值同口径**，但**各自声明一份**——
# 与 `SEED_LABELS` 同理：不 import 别人的私有常量。
_STRENGTH_STRONG = Decimal("0.80")
_STRENGTH_MEDIUM = Decimal("0.50")

# 草稿种子的标签范围：除 `unchanged` 外的三类都可能成为扩散起点。
# `new` 是最典型的（本章识别出了基线外的新实体），`changed` / `affected`
# 也可能由人工在草稿上改出来。
_DRAFT_SEED_LABELS = ("new", "changed", "affected")

# 评审回写只允许的标签（T198）。与 `apply.APPLIED_LABEL_TYPES` 同口径，
# 但**各写一份**：产出段抛 `ValueError`（内部调用方 bug），
# 评审回写抛 400 `INVALID_IMPACT_REVIEW`（用户输入问题）——
# 同一个枚举、两种报错方式，刻意不共用常量。
_REVIEW_LABEL_TYPES = ("changed", "affected")

# 结清时的清除原因（spec §3.5）。既有六类里 `requirement_done`（需求完成）
# 正是「本轮迭代结束」；`misjudged` 是产出段重跑专用，
# `baseline_adjusted` 语义是「基线被调整了」——结清是「这轮需求做完了」。
SETTLE_CLEAR_REASON = "requirement_done"

# 三通道的优先级：数字越小越优先。
# 同一章节被多个通道命中时，`source` 保留优先级最高的那个（spec §3.3）。
# **14 期 T220：删掉 `manual`**——手动通道整个移除（AC-351）。
_SOURCE_PRIORITY = {"draft": 0, "analysis": 1, "history": 2}

# 实体映射通道（14 期 T221-3 新增渠道 C）。
#
# `conclusions`（通道 A）→ `fallback`（通道 B）→ `diffusion`（渠道 C）。
#
# **渠道 C = 扩散通道**：基线实体所在章节**被路径命中**（不是种子章节），
# 说明它经由引用图被变更波及 → 标签恒为 `affected`（上游方案 §4.5）。
#
# **与通道 B 的区别**：通道 B 的实体归属**种子章节**（本章就是变更源，
# 实体只是恰好挂在这个章节下，标签 `unchanged`）；渠道 C 的实体归属
# **被波及的章节**（本章本身没有变更，是被上游章节传导过来的），
# 标签 `affected`。
#
# **为什么单独开一个 source 而不是改通道 B 的标签**：
# 13 期的 AC-312 断言「兜底通道标签恒为 `unchanged`」——那是**通道 B** 的语义。
# 把通道 B 整体改成 `affected` 会让「本章就是变更源、实体却没变」
# 的实体被误标成受影响。分两个通道后，两种语义各自清晰。
DIFFUSION_SOURCE = "diffusion"

# 历史通道只并入「跑出过结果」的分析（与 spec §3.7 一致）。
_HISTORY_STATUSES = ("succeeded", "partial")


def _now() -> datetime:
    """当前 UTC 时间（**去掉 tzinfo**）。

    与 `app/incremental/service.py` / `app/baselines/service.py` 同一口径：
    库里的 `DATETIME` 列是 naive 的，带时区会写错。
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass(frozen=True)
class ImpactSeed:
    """一个种子章节。

    `source` 说明它从哪个通道进来（`analysis` / `draft` / `history`）；
    `labels` 是该章节内命中的实体标签集合。

    **14 期 T220：删掉 `manual`**——手动通道整个移除（AC-351），
    种子只由「结论 / 草稿 / 历史合并」三条通道进来。
    """

    chapter_id: int
    chapter_title: str
    source: str
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImpactEdge:
    """一条可传播的章节引用边。

    `source` 保留边的来源（rule / manual / ai）**仅为展示**——
    遍历里**不按来源做任何加权、折减、惩罚**（spec §3.12.4）。

    **14 期 T220**：`rationale` 由 `impact.py` 从原边**批量回查**补上——
    `graph_walk.WalkEdge` 刻意不带理由（快照表不存理由），
    但前端链路区要展示「为什么这条边能传导」，所以这里补齐。
    """

    from_chapter_id: int
    to_chapter_id: int
    link_type: str
    confidence: Decimal
    rationale: str | None = None
    source: str = "rule"


@dataclass(frozen=True)
class ImpactPath:
    """一条从种子出发的扩散路径。"""

    from_chapter_id: int
    from_chapter_title: str
    to_chapter_id: int
    to_chapter_title: str
    hops: int
    path_confidence: Decimal
    strength: str
    chain: tuple[ImpactEdge, ...] = ()


@dataclass(frozen=True)
class ImpactEntity:
    """受影响实体清单里的一行（T196 填充）。

    `source` 是 `conclusions`（通道 A：命中章节里有该实体的结论）、
    `fallback`（通道 B：种子章节里的归属兜底）或
    `diffusion`（**渠道 C**：实体归属的章节**被路径命中**，标签恒为 `affected`）。

    **14 期 T221-3 新增渠道 C**：D7 拍板「受影响实体自动打 `affected`」，
    产出阶段按这个 `source` 挑出渠道 C 的实体自动落标签。

    `rationale` / `baseline_content` 是 13.5 期 T204 新增的**只读展示字段**：
    前者是判定依据（通道 A 模型原文 / 通道 B 引擎生成），后者是基线原有内容四段。
    **两者都用 `None` 表示「查不到 / 全空」**，不用 `{}`——dataclass、Pydantic、
    TS 三处口径统一（评审 P1-5）。
    """

    target_type: str
    target_id: int
    target_name: str
    label_type: str
    source: str
    chapter_id: int
    chapter_title: str
    hops: int
    path_confidence: Decimal
    strength: str
    via_chapters: tuple[int, ...] = ()
    rationale: str | None = None
    baseline_content: dict | None = None


@dataclass
class ImpactResult:
    """一次扫描的完整结果。"""

    seeds: list[ImpactSeed] = field(default_factory=list)
    paths: list[ImpactPath] = field(default_factory=list)
    entities: list[ImpactEntity] = field(default_factory=list)
    max_hops: int = 3


# ---------------------------------------------------------------- T194 种子提取


def _seed_chapters(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    include_history: bool = False,
) -> list[ImpactSeed]:
    """**三通道**合并出种子章节集合（spec §3.3）。

    通道与优先级：`draft` > `analysis` > `history`。
    **同章节多通道命中只留一条**，`source` 取优先级最高的，`labels` 取并集
    ——这样前端看到的是「这一章有哪些变更信号」，而不是三条重复行。

    **14 期 T220：删掉「手动」通道**（D3 拍板「波及不再是可交互工作台」）。
    手动勾选种子会让「波及扫描」变成用户可干预的入口，
    而波及分析应该是**系统算出来的结论**，不是用户挑出来的。
    接口侧的 `chapter_ids` 查询参数一并删除（AC-351）。

    边界行为：

    - 章节必须是**当前分析那个文档版本**下的（跨版本一律不进种子）；
    - 草稿 `source_chapter_id IS NULL`（第二遍产出的草稿）→ 不进种子，
      用户手动指定归属章节后自动生效（spec §3.3）；
    - 已归档的结论（`status='archived'`）**不算本轮变更**，不进种子。
    """
    version_id = analysis.document_version_id
    chapters = {
        row.id: row
        for row in session.scalars(
            select(DocumentChapter).where(DocumentChapter.version_id == version_id)
        ).all()
    }

    collected: dict[int, ImpactSeed] = {}

    def add(chapter_id: int, source: str, labels: tuple[str, ...]) -> None:
        chapter = chapters.get(chapter_id)
        if chapter is None:
            # 不在当前版本：可能是历史数据 / 前端传了已删章节的 id，静默忽略。
            return
        existing = collected.get(chapter_id)
        if existing is None:
            collected[chapter_id] = ImpactSeed(
                chapter_id=chapter_id,
                chapter_title=chapter.title,
                source=source,
                labels=tuple(sorted(set(labels))),
            )
            return
        merged_labels = tuple(sorted(set(existing.labels) | set(labels)))
        # 优先级数字越小越优先；平级时保留先进来的那个（顺序稳定）。
        winner = (
            source
            if _SOURCE_PRIORITY[source] < _SOURCE_PRIORITY[existing.source]
            else existing.source
        )
        collected[chapter_id] = ImpactSeed(
            chapter_id=chapter_id,
            chapter_title=chapter.title,
            source=winner,
            labels=merged_labels,
        )

    # ① 结论通道：本分析的 active 结论，标签是 changed / affected。
    conclusion_rows = session.execute(
        select(IncrementalConclusion.chapter_id, IncrementalConclusion.label_type).where(
            IncrementalConclusion.analysis_id == analysis.id,
            IncrementalConclusion.status == "active",
            IncrementalConclusion.label_type.in_(SEED_LABELS),
        )
    ).all()
    for chapter_id, label_type in conclusion_rows:
        add(int(chapter_id), "analysis", (str(label_type),))

    # ② 草稿通道：本分析待处理的草稿，且必须带章节归属。
    draft_rows = session.execute(
        select(BaselineNewDraft.source_chapter_id, BaselineNewDraft.label_type).where(
            BaselineNewDraft.analysis_id == analysis.id,
            BaselineNewDraft.status == "pending",
            BaselineNewDraft.source_chapter_id.is_not(None),
            BaselineNewDraft.label_type.in_(_DRAFT_SEED_LABELS),
        )
    ).all()
    for chapter_id, label_type in draft_rows:
        if chapter_id is None:  # 类型收窄：SQL 已过滤，这里只为 mypy 友好
            continue
        add(int(chapter_id), "draft", (str(label_type),))

    # ③ 历史通道：同文档版本、跑出过结果的其他分析。
    if include_history:
        history_ids = session.scalars(
            select(IncrementalAnalysis.id).where(
                IncrementalAnalysis.project_id == analysis.project_id,
                IncrementalAnalysis.document_version_id == version_id,
                IncrementalAnalysis.id != analysis.id,
                IncrementalAnalysis.status.in_(_HISTORY_STATUSES),
            )
        ).all()
        if history_ids:
            history_rows = session.execute(
                select(
                    IncrementalConclusion.chapter_id,
                    IncrementalConclusion.label_type,
                ).where(
                    IncrementalConclusion.analysis_id.in_(history_ids),
                    IncrementalConclusion.status == "active",
                    IncrementalConclusion.label_type.in_(SEED_LABELS),
                )
            ).all()
            for chapter_id, label_type in history_rows:
                add(int(chapter_id), "history", (str(label_type),))

    return sorted(collected.values(), key=lambda seed: seed.chapter_id)


# ---------------------------------------------------------------- T195 / T196 待实现


def build_adjacency(
    session: Session, *, version_id: int
) -> dict[int, list[ImpactEdge]]:
    """建章节引用邻接表（**14 期 T220：走统一引擎**）。

    **过滤口径没变，只是搬了家**：

    - `version_id` 相同；
    - `link_type` 在扩散配置里（默认 `depends_on` / `references`）——
      `mentions_entity` 指向的是**实体**而不是章节，不是传播型边（AC-306）；
    - `to_chapter_id IS NOT NULL`；
    - `status='approved'`——AI 分析产出的边先落 `status='pending'`（待人工采纳），
      采纳前不得影响波及分析（AC-305）。

    **不按 `source` 做任何加权、折减、惩罚**（spec §3.12.4）：
    `rule` / `manual` / `ai` 三种来源只要 `status='approved'` 就**同等参与**连乘。
    实现上**没有任何 source 分支**——`source` 只作为展示字段带进 `ImpactEdge`。

    **`confidence` 为 NULL 时存 `Decimal('1.0')`**：人工补链不填置信度，
    视 0 会让整条路径归零（等于「人工边不参与判定」），与「人工边天然已生效」
    的既有语义冲突（spec §3.12.5）。这个归一由统一引擎完成。

    **`rationale` 的回查**：统一引擎的 `WalkEdge` 刻意不带理由
    （快照表不存理由），所以这里**按 `source_link_id` 批量回查原边补上**。
    一次 IN 查询取回所有理由，**禁止 N+1**。
    """
    edges = load_active_edges(session, version_id=version_id)

    # **批量回查理由**（一次 IN 查询，禁止 N+1）
    # 理由要从**原边**取——`SnapshotEdge` 里有 `source_link_id`，
    # 而统一引擎的 `WalkEdge` 不带它（快照表不存理由）。
    link_ids = [
        edge.source_link_id for edge in edges if edge.source_link_id is not None
    ]
    rationales: dict[int, str | None] = {}
    if link_ids:
        rows = session.execute(
            select(DocumentChapterLink.id, DocumentChapterLink.rationale).where(
                DocumentChapterLink.id.in_(link_ids)
            )
        ).all()
        rationales = {int(row[0]): row[1] for row in rows}

    # 语义键 → 原边 id。**引擎的边丢了 `source_link_id`**，
    # 只能靠 `(from, to, link_type, source)` 对齐回去。
    # **键里必须带 `link_type` 与 `source`**：同一对章节之间可能有多条边
    # （同时 `references` 又 `depends_on`），只按 (from, to) 会取错。
    link_ids_by_key: dict[tuple[int, int, str, str], int] = {}
    for edge in edges:
        if edge.source_link_id is None:
            continue
        link_ids_by_key[
            (
                edge.from_chapter_id,
                edge.to_chapter_id if edge.to_chapter_id is not None else -1,
                edge.link_type,
                edge.source,
            )
        ] = edge.source_link_id

    adjacency = build_walk_adjacency(edges, DiffusionConfig())

    result: dict[int, list[ImpactEdge]] = {}
    for from_id, bucket in adjacency.items():
        edges_out: list[ImpactEdge] = []
        for edge in bucket:
            key = (
                edge.from_chapter_id,
                edge.to_chapter_id,
                edge.link_type,
                edge.source,
            )
            link_id = link_ids_by_key.get(key)
            edges_out.append(
                ImpactEdge(
                    from_chapter_id=edge.from_chapter_id,
                    to_chapter_id=edge.to_chapter_id,
                    link_type=edge.link_type,
                    confidence=edge.confidence,
                    rationale=(
                        rationales.get(link_id) if link_id is not None else None
                    ),
                    source=edge.source,
                )
            )
        result[from_id] = edges_out
    return result


def _strength(value: Decimal) -> str:
    """路径置信度 → 强度分档（spec §5.5）。

    `strong` ≥ 0.80 / `medium` 0.50~0.80 / `weak` < 0.50。
    **在后端算**，前端只渲染 Tag——避免前后端两套阈值漂移。

    边界：0.80 归 `strong`、0.50 归 `medium`（含端点）。
    """
    if value >= _STRENGTH_STRONG:
        return "strong"
    if value >= _STRENGTH_MEDIUM:
        return "medium"
    return "weak"


def _clamp_hops(max_hops: int) -> int:
    """`max_hops` 钳制到 1~3（**唯一的钳制口径**）。

    13 期的产品行为是 1~3（接口契约里「max_hops=99 → 3」是已发布的行为），
    统一引擎 `graph_walk` 自己的上限是 5。

    **单独抽成函数**：`scan_impact`（要报告钳制后的值）与 `traverse`
    （公开函数，外部测试直接调用）**两处都要用**。
    写成两行内联的 `min(...)` 的话，改一处漏一处就会留下静默的上限——
    变测实测过这个坑。
    """
    return max(1, min(int(max_hops), _MAX_HOPS_LIMIT))


def traverse(
    adjacency: dict[int, list[ImpactEdge]],
    seeds: list[ImpactSeed],
    *,
    max_hops: int = 3,
    titles: dict[int, str] | None = None,
) -> list[ImpactPath]:
    """从种子出发做 BFS 扩散（**14 期 T220：走统一引擎 `graph_walk`**）。

    **过滤与遍历语义全部由统一引擎负责**，本函数只做三件事：

    1. 把 `ImpactEdge` 转成引擎的 `WalkEdge`；
    2. 把种子转成 `WalkSeed`；
    3. 把引擎的 `WalkPath` 转回 `ImpactPath`（**补标题**）。

    `max_hops` **钳制在 1~3**（超出取边界值，不报错）——
    13 期的产品行为，本期不变（统一引擎自己的上限是 5）。
    **钳制放在这里**（而不是只在 `scan_impact` 里）：`traverse` 是**公开函数**，
    外部测试直接调用它，钳制必须在这个入口就生效。

    `titles` 是「章节 id → 标题」映射，用于填 `from_chapter_title` /
    `to_chapter_title`。**由调用方预先查好传入**——本函数不碰 session。
    不传时标题为空串。
    """
    hops_limit = _clamp_hops(max_hops)
    known_titles: dict[int, str] = dict(titles or {})
    for seed in seeds:
        known_titles.setdefault(seed.chapter_id, seed.chapter_title)

    # 引擎的邻接表用 `WalkEdge`（没有 rationale）；理由在 `ImpactEdge` 上，
    # 转换时按「(from, to, link_type, source)」对齐回去。
    engine_adjacency: dict[int, list[WalkEdge]] = {}
    for from_id, bucket in adjacency.items():
        engine_adjacency[from_id] = [
            WalkEdge(
                from_chapter_id=edge.from_chapter_id,
                to_chapter_id=edge.to_chapter_id,
                link_type=edge.link_type,
                confidence=edge.confidence,
                source=edge.source,
            )
            for edge in bucket
        ]

    result = walk(
        engine_adjacency,
        [
            WalkSeed(chapter_id=seed.chapter_id, chapter_title=seed.chapter_title)
            for seed in seeds
        ],
        DiffusionConfig(max_hops=hops_limit),
    )

    # 把引擎路径转回 `ImpactPath`，并**把理由补回链上**
    rationale_index = _rationale_index(adjacency)
    paths: list[ImpactPath] = []
    for path in result.paths:
        chain = tuple(
            ImpactEdge(
                from_chapter_id=edge.from_chapter_id,
                to_chapter_id=edge.to_chapter_id,
                link_type=edge.link_type,
                confidence=edge.confidence,
                rationale=rationale_index.get(
                    (
                        edge.from_chapter_id,
                        edge.to_chapter_id,
                        edge.link_type,
                        edge.source,
                    )
                ),
                source=edge.source,
            )
            for edge in path.chain
        )
        paths.append(
            ImpactPath(
                from_chapter_id=path.from_chapter_id,
                from_chapter_title=known_titles.get(path.from_chapter_id, ""),
                to_chapter_id=path.to_chapter_id,
                to_chapter_title=known_titles.get(path.to_chapter_id, ""),
                hops=path.hops,
                path_confidence=path.path_confidence,
                strength=path.strength,
                chain=chain,
            )
        )
    return paths


def _rationale_index(
    adjacency: dict[int, list[ImpactEdge]],
) -> dict[tuple[int, int, str, str], str | None]:
    """`(from, to, link_type, source)` → `rationale`。

    引擎的 `WalkEdge` 不带理由，转回来时按这个键对齐。
    **键里必须带 `link_type` 与 `source`**：同一对章节之间可能有多条边
    （同时 `references` 又 `depends_on`），只按 (from, to) 会取错。
    """
    index: dict[tuple[int, int, str, str], str | None] = {}
    for bucket in adjacency.values():
        for edge in bucket:
            index[
                (edge.from_chapter_id, edge.to_chapter_id, edge.link_type, edge.source)
            ] = edge.rationale
    return index


def resolve_entities(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    paths: list[ImpactPath],
    seeds: list[ImpactSeed],
    titles: dict[int, str] | None = None,
    unchanged_chapter_ids: frozenset[int] = frozenset(),
) -> list[ImpactEntity]:
    """把「种子 + 波及 + 未变」章节集合映射成受影响实体清单（spec §3.2）。

    **三个通道**（14 期 T221-3 新增渠道 C）：

    - **通道 A**（`source='conclusions'`）：章节里有 `incremental_conclusions`
      的实体 → **保留原有标签**（`changed` / `affected` / `unchanged`）；
    - **通道 B**（`source='fallback'`）：章节里**没有**结论，但有基线实体
      归属该章节（`source_chapter_id`）→ 标签恒为 `unchanged`；
    - **渠道 C**（`source='diffusion'`）：基线实体归属的章节**被路径命中**
      （不是种子章节）→ 标签恒为 `affected`（上游方案 §4.5）。

    **通道 A 优先**：同一实体多通道命中时只出现一次，取通道 A
    （保留原标签比兜底标签信息量大）。

    **通道 B 与渠道 C 的分界就是「该章节是不是种子章节」**：

    - 归属**种子章节** → 通道 B。本章就是变更源，实体只是恰好挂在它下面，
      没有独立变更信号 → `unchanged`；
    - 归属**被路径命中的章节** → 渠道 C。本章自身没有变更，
      是被上游章节经引用图传导过来的 → `affected`。

    **14 期 T222 新增第三种情况：未变章节**。

    `unchanged_chapter_ids` 是 diff 判定出「正文没变」的章节（本次没送 AI）。
    它们**不是种子**，但**必须进清单**——否则会出现一个很荒谬的现象：
    「本次所有章节都没变」→ 种子集合为空 → `chapter_ids` 为空 →
    实体清单整个空了，用户什么结果都拿不到。

    所以未变章节走**通道 B**（标签恒为 `unchanged`），理由句用专门的一句。

    **为什么未变章节不设为种子**（这是与最初方案的差异）：种子会在
    `graph_walk.walk` 里**主动向下游展开**——一个「没变的章节」反而把
    下游章节标成了 `affected`，制造假阳性；而且种子的理由句会说它是
    「本次变更的种子章节」，对未变章节这句话是错的。
    不设为种子就没有这两个问题。

    **未变章节若被变更章节经引用图命中，仍走渠道 C**（`affected`）——
    那才是正确的「受影响」语义：它自己没变，但上游变了。

    **通道 B / C 的三重过滤**（spec plan §2.11，两通道同口径）：

    1. `source_version_id == version_id`——防跨版本串味；
    2. `status='active'`——归档实体不算（与 `context.baseline_index` 同口径）；
    3. **排除 `baseline_derive_candidates`**——候选未定稿，不算已确定实体。

    **关于「`source_version_id` 为 NULL 时是否不过滤」**（plan 假设 A1）：
    2026-12-04 实跑三个库（`aitest_copilot_v2` / `_e2e` / `_clean`）确认——
    **`source_chapter_id IS NOT NULL` 的行全部有 `source_version_id`**
    （`ch_and_null_ver = 0`）：手工建的实体（`source_method=NULL`）两个溯源列
    都是空的，有章节归属的（`baseline_reverse` 文档推导）必然有版本。
    所以强制版本过滤**不会误伤**任何有章节归属的实体，
    「NULL 时不过滤」这条备选口径在本期数据下**没有实际差异**——
    但仍按**强制等于**实现（口径更严，跨版本串味的风险本来就该挡住）。

    **路径置信度**：实体可能被多条路径命中，取**最高 `path_confidence`** 的那条
    作为展示路径（`hops` / `strength` 与之对应）。
    """
    known_titles: dict[int, str] = dict(titles or {})
    for seed in seeds:
        known_titles.setdefault(seed.chapter_id, seed.chapter_title)

    version_id = analysis.document_version_id
    project_id = analysis.project_id

    # 参与映射的章节 = 种子 ∪ 波及到的章节 ∪ 未变章节
    seed_chapter_ids = {seed.chapter_id for seed in seeds}
    chapter_ids = set(seed_chapter_ids)
    chapter_ids.update(path.to_chapter_id for path in paths)
    # 未变章节：本次没送 AI，但归属实体不能因此消失（见 docstring）。
    # **只补「既不是种子、也没被路径命中」的**——被命中的走渠道 C，
    # 种子走通道 B，优先级更高的通道不能被未变这个身份覆盖。
    unchanged_only_ids = {
        chapter_id
        for chapter_id in unchanged_chapter_ids
        if chapter_id not in seed_chapter_ids
        and chapter_id not in {path.to_chapter_id for path in paths}
    }
    chapter_ids.update(unchanged_only_ids)
    if not chapter_ids:
        return []

    # 每个章节的最佳路径（置信度最高的那条）
    best_path: dict[int, ImpactPath] = {}
    for path in paths:
        current = best_path.get(path.to_chapter_id)
        if current is None or path.path_confidence > current.path_confidence:
            best_path[path.to_chapter_id] = path

    def _hops_of(chapter_id: int) -> int:
        """章节的跳数：种子是 0，波及章节取最佳路径的跳数。"""
        if chapter_id in seed_chapter_ids:
            return 0
        path = best_path.get(chapter_id)
        return path.hops if path is not None else 0

    def _confidence_of(chapter_id: int) -> Decimal:
        path = best_path.get(chapter_id)
        return path.path_confidence if path is not None else Decimal("1.0")

    def _via_of(chapter_id: int) -> tuple[int, ...]:
        """溯源章节路径（种子 → 该章节）。"""
        path = best_path.get(chapter_id)
        if path is None:
            return (chapter_id,)
        return (path.from_chapter_id, path.to_chapter_id)

    def _attribution_rationale(chapter_id: int) -> str:
        """通道 B / 渠道 C 的判定依据（引擎生成的说明句）。

        **按跳数分两种说法，天然区分两个通道**：

        - `hops == 0`（**通道 B**：归属种子章节）→ 说「归属章节是本次变更的
          种子章节，该实体本身无直接变更结论，仍纳入连带回归范围」；
        - `hops >= 1`（**渠道 C**：归属被路径命中的章节）→ 说「由上一跳章节 X
          经 N 跳扩散至本章，路径置信度 …」。

        **14 期 T222 新增第三种（未变章节）**：未变章节 `hops` 也是 0
        （它不是种子、也没被路径命中），但说成「种子章节」是**错的**——
        它恰恰不是变更源。给它一句专门的话。

        **必须是中性表述、不得出现「种子「X」」**（评审 P0-3）：`_via_of` 只返回
        `(from, to)` 两段，2~3 跳时 `from` 是**中间章节**而不是种子——把中间章节
        说成「种子」是错的。

        标题经 `_safe_title` 归一化（折叠换行 / 制表符），避免破坏单行文案。

        **文案逐字未改**（14 期 T221-3）：跳数已经把两个通道分开了，
        不需要再改文案——13 期的冻结断言（`endswith("路径置信度 0.85")`）
        零改动。
        """
        hops = _hops_of(chapter_id)
        confidence = _confidence_of(chapter_id)
        own_title = _safe_title(known_titles.get(chapter_id, ""))
        if hops == 0:
            if chapter_id in unchanged_only_ids:
                # 未变章节：说成「种子章节」是错的——它恰恰不是变更源。
                return (
                    f"归属章节「{own_title}」内容未变化，"
                    "本次未纳入 AI 分析，该实体按未变更口径纳入回归范围"
                )
            return (
                f"归属章节「{own_title}」是本次变更的种子章节，"
                "该实体本身无直接变更结论，仍纳入连带回归范围"
            )
        path = best_path.get(chapter_id)
        from_title = ""
        if path is not None:
            from_title = _safe_title(
                path.from_chapter_title
                or known_titles.get(path.from_chapter_id, "")
            )
        return (
            f"图谱扩散：由上一跳章节「{from_title}」经 {hops} 跳扩散至本章，"
            f"路径置信度 {confidence:.2f}"
        )

    # ---- 通道 A：章节里的结论实体（保留原标签） ----
    conclusion_rows = session.execute(
        select(
            IncrementalConclusion.chapter_id,
            IncrementalConclusion.target_type,
            IncrementalConclusion.target_id,
            IncrementalConclusion.label_type,
            IncrementalConclusion.rationale,
        ).where(
            IncrementalConclusion.analysis_id == analysis.id,
            IncrementalConclusion.chapter_id.in_(chapter_ids),
            # 归档结论不参与（结清后清单就该空了）
            IncrementalConclusion.status == "active",
        )
    ).all()

    entities: dict[tuple[str, int], ImpactEntity] = {}
    for chapter_id, target_type, target_id, label_type, rationale in conclusion_rows:
        key = (str(target_type), int(target_id))
        if key in entities:
            # 同一实体在同一分析里只出现一次（唯一键保证结论不重复）
            continue
        entities[key] = ImpactEntity(
            target_type=key[0],
            target_id=key[1],
            target_name="",
            label_type=str(label_type),
            source="conclusions",
            chapter_id=int(chapter_id),
            chapter_title=known_titles.get(int(chapter_id), ""),
            hops=_hops_of(int(chapter_id)),
            path_confidence=_confidence_of(int(chapter_id)),
            strength=_strength(_confidence_of(int(chapter_id))),
            via_chapters=_via_of(int(chapter_id)),
            # 通道 A 的判定依据 = 模型原文（没给就是 None，前端显示「—」）
            rationale=rationale,
        )

    # ---- 通道 B / C：按章节归属兜底 ----
    # **通道 B**（归属**种子章节**）→ 标签 `unchanged`，`source='fallback'`；
    # **渠道 C**（归属**被路径命中的章节**）→ 标签 `affected`，`source='diffusion'`。
    #
    # 两者的**过滤口径完全一致**（同一条 SQL 出两行），只是归属章节的
    # 「是不是种子」决定了走哪条通道、拿什么标签。
    #
    # `source_version_id == version_id`：**防跨版本串味**的关键过滤。
    # 「NULL 时不过滤」这条备选口径经实跑验证**没有实际差异**
    # （有章节归属的行必然有版本，见 docstring），所以一律强制等于。
    fallback_rows = session.execute(
        select(
            BaselineFunction.id,
            BaselineFunction.name,
            BaselineFunction.source_chapter_id,
            BaselineFeaturePoint.id,
            BaselineFeaturePoint.name,
            BaselineFeaturePoint.source_chapter_id,
        )
        .select_from(BaselineFunction)
        .outerjoin(
            BaselineFeaturePoint,
            (BaselineFeaturePoint.function_id == BaselineFunction.id)
            & (BaselineFeaturePoint.source_chapter_id.is_not(None))
            # 归档功能点在 JOIN 里就滤掉——否则「功能命中某章 + 挂了个归档功能点」
            # 的组合会让那个归档功能点混进清单（WHERE 里的 status 条件管不到它）。
            & (BaselineFeaturePoint.status == "active"),
        )
        .where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            # 功能的版本过滤
            or_(
                and_(
                    BaselineFunction.source_chapter_id.in_(chapter_ids),
                    BaselineFunction.source_version_id == version_id,
                ),
                and_(
                    BaselineFeaturePoint.source_chapter_id.in_(chapter_ids),
                    BaselineFeaturePoint.source_version_id == version_id,
                    # 功能点自身必须是 active（归档功能点不算）
                    BaselineFeaturePoint.status == "active",
                ),
            ),
        )
    ).all()

    def _channel_of(chapter_id: int) -> tuple[str, str]:
        """归属章节 → (通道 source, 标签类型)。

        **三种情况**（14 期 T222 补了第三种）：

        - 种子章节 → `('fallback', 'unchanged')`：本章就是变更源，
          实体只是恰好挂在它下面，没有独立变更信号；
        - 被路径命中的章节 → `('diffusion', 'affected')`：本章自身没有变更，
          是被上游章节经引用图传导过来的；
        - **未变章节**（既非种子、也没被命中）→ `('fallback', 'unchanged')`：
          本次没送 AI（正文没变），实体按「未变更」口径纳入回归范围。
        """
        if chapter_id in seed_chapter_ids:
            return "fallback", "unchanged"
        if chapter_id in unchanged_only_ids:
            return "fallback", "unchanged"
        return DIFFUSION_SOURCE, "affected"

    def _put_fallback_entity(
        *,
        target_type: str,
        target_id: int,
        target_name: str,
        chapter_id: int,
    ) -> None:
        """把一个「按章节归属」的实体落进清单（通道 B 或渠道 C）。

        **通道 A 优先**：已在清单里的实体不覆盖（结论的标签信息量更大）。
        """
        key = (target_type, target_id)
        if key in entities:
            return
        source, label_type = _channel_of(chapter_id)
        entities[key] = ImpactEntity(
            target_type=target_type,
            target_id=target_id,
            target_name=target_name,
            label_type=label_type,
            source=source,
            chapter_id=chapter_id,
            chapter_title=known_titles.get(chapter_id, ""),
            hops=_hops_of(chapter_id),
            path_confidence=_confidence_of(chapter_id),
            strength=_strength(_confidence_of(chapter_id)),
            via_chapters=_via_of(chapter_id),
            rationale=_attribution_rationale(chapter_id),
        )

    for (
        function_id,
        function_name,
        function_chapter_id,
        point_id,
        point_name,
        point_chapter_id,
    ) in fallback_rows:
        # 功能本身归属某章
        if function_chapter_id is not None and int(function_chapter_id) in chapter_ids:
            _put_fallback_entity(
                target_type="function",
                target_id=int(function_id),
                target_name=str(function_name),
                chapter_id=int(function_chapter_id),
            )
        # 功能点归属某章
        if (
            point_id is not None
            and point_chapter_id is not None
            and int(point_chapter_id) in chapter_ids
        ):
            _put_fallback_entity(
                target_type="feature_point",
                target_id=int(point_id),
                target_name=str(point_name),
                chapter_id=int(point_chapter_id),
            )

    # ---- 实体名 + 基线原有内容读时联表（覆盖**全部**实体，不只缺名的那批） ----
    # `_load_baseline_details` **一次取回** name + 四段内容（按类型分组两次 IN），
    # 所以 `baseline_content` 每一行都有值（查不到为 None），不是只给「缺名称」那批。
    details = _load_baseline_details(
        session, project_id=project_id, keys=list(entities)
    )
    for key, item in entities.items():
        detail = details.get(key)
        name = item.target_name or (detail["name"] if detail is not None else "")
        content = detail["baseline_content"] if detail is not None else None
        entities[key] = replace(item, target_name=name, baseline_content=content)

    return sorted(
        entities.values(),
        key=lambda item: (item.chapter_id, item.target_type, item.target_id),
    )


def scan_impact(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    include_history: bool = False,
    max_hops: int = 3,
    unchanged_chapter_ids: frozenset[int] = frozenset(),
) -> ImpactResult:
    """**主入口**：一次扫描串起三个阶段（种子 → 扩散 → 映射）。

    **只读**：不写任何表，结果实时算、阅后即焚（spec §1.2）。

    **`max_hops` 的钳制在 `_clamp_hops` 里**（唯一口径）：钳在 1~3，
    超出取边界值不报错。13 期的产品行为，本期不变
    （统一引擎 `graph_walk` 自己的上限是 5）。

    **14 期 T220：删掉 `manual_chapter_ids` 入参**（AC-351）。

    **14 期 T222：新增 `unchanged_chapter_ids`**——diff 判定出「正文没变」
    的章节（本次没送 AI）。它们**不进种子**（不主动向下游传播），
    但**要进实体清单**（否则本次全部章节都未变时，清单会整个空掉）。
    详见 `resolve_entities` 的 docstring。
    """
    version_id = analysis.document_version_id
    hops_limit = _clamp_hops(max_hops)

    seeds = _seed_chapters(
        session,
        analysis=analysis,
        include_history=include_history,
    )

    # 章节标题一次查完（种子 + 波及到的都要）
    adjacency = build_adjacency(session, version_id=version_id)
    reached = {seed.chapter_id for seed in seeds}
    for edges in adjacency.values():
        for edge in edges:
            reached.add(edge.to_chapter_id)
    # 未变章节也要标题（它们进清单，理由句里要显示章节名）
    reached.update(unchanged_chapter_ids)
    titles = _load_chapter_titles(session, version_id=version_id, chapter_ids=reached)

    paths = traverse(adjacency, seeds, max_hops=hops_limit, titles=titles)
    entities = resolve_entities(
        session,
        analysis=analysis,
        paths=paths,
        seeds=seeds,
        titles=titles,
        unchanged_chapter_ids=unchanged_chapter_ids,
    )
    return ImpactResult(
        seeds=seeds,
        paths=paths,
        entities=entities,
        max_hops=hops_limit,
    )


def _load_chapter_titles(
    session: Session, *, version_id: int, chapter_ids: set[int]
) -> dict[int, str]:
    """批量取章节标题（一次查完，避免逐章查库）。"""
    if not chapter_ids:
        return {}
    rows = session.execute(
        select(DocumentChapter.id, DocumentChapter.title).where(
            DocumentChapter.version_id == version_id,
            DocumentChapter.id.in_(chapter_ids),
        )
    ).all()
    return {int(row[0]): str(row[1]) for row in rows}


def _safe_title(title: str | None) -> str:
    """把章节标题归一化成**单行文本**再拼进说明句（13.5 期 T204）。

    章节标题来自文档解析，可能含换行 / 制表符 / 连续空白——直接拼进
    `图谱扩散：由上一跳章节「X」…` 会把句子撑成多行、或让日志与前端
    展示错位。这里统一把**任意空白序列折叠成一个空格**并去掉首尾空白。

    标题里的引号 / 反斜杠等**不做转义**：文案用的是直角引号「」，
    不参与 Python 字符串解析，原样保留即可（评审 P1-3）。
    """
    if not title:
        return ""
    return " ".join(str(title).split())


def _baseline_content_of(
    description: str | None,
    ui_elements: str | None,
    constraints: str | None,
    expected_results: str | None,
) -> dict | None:
    """四段内容 → `baseline_content` 字典；**四段全空返回 `None`**。

    返回 `None` 而不是 `{}`：前端据此判断「整段不显示」，
    空字典会让前端渲染出一个空区块（评审 P1-5）。
    """
    if all(
        value is None
        for value in (description, ui_elements, constraints, expected_results)
    ):
        return None
    return {
        "description": description,
        "ui_elements": ui_elements,
        "constraints": constraints,
        "expected_results": expected_results,
    }


def _load_baseline_details(
    session: Session, *, project_id: int, keys: list[tuple[str, int]]
) -> dict[tuple[str, int], dict]:
    """批量取「实体名 + 基线原有内容四段」（13.5 期 T204）。

    **一次取回、两条 SQL**（按 `target_type` 分组，各一次 `IN`），**禁止 N+1**：
    实体清单可能有几十行，逐行查会让 `GET /impact` 明显变慢。

    返回 `dict[(target_type, target_id)] -> {"name": str, "baseline_content": dict | None}`。
    **查不到的目标不出现在结果里**（调用方按「缺失」处理：名字回退成空串、
    内容为 `None`），不抛异常——目标可能已被删除。

    **读时联表、不落库**：与 `_load_target_names` 同一口径，目标改名 / 被删时
    历史记录不该被冻在旧值上。
    """
    function_ids = [tid for kind, tid in keys if kind == "function"]
    point_ids = [tid for kind, tid in keys if kind == "feature_point"]
    details: dict[tuple[str, int], dict] = {}

    if function_ids:
        for row in session.execute(
            select(
                BaselineFunction.id,
                BaselineFunction.name,
                BaselineFunction.description,
                BaselineFunction.ui_elements,
                BaselineFunction.constraints,
                BaselineFunction.expected_results,
            ).where(
                BaselineFunction.project_id == project_id,
                BaselineFunction.id.in_(function_ids),
            )
        ).all():
            details[("function", int(row[0]))] = {
                "name": str(row[1]),
                "baseline_content": _baseline_content_of(row[2], row[3], row[4], row[5]),
            }

    if point_ids:
        for row in session.execute(
            select(
                BaselineFeaturePoint.id,
                BaselineFeaturePoint.name,
                BaselineFeaturePoint.description,
                BaselineFeaturePoint.ui_elements,
                BaselineFeaturePoint.constraints,
                BaselineFeaturePoint.expected_results,
            ).where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.id.in_(point_ids),
            )
        ).all():
            details[("feature_point", int(row[0]))] = {
                "name": str(row[1]),
                "baseline_content": _baseline_content_of(row[2], row[3], row[4], row[5]),
            }

    return details


def _load_target_names(
    session: Session, *, project_id: int, keys: list[tuple[str, int]]
) -> dict[tuple[str, int], str]:
    """批量取实体名（通道 A 的结论行只存 id，名字要现查）。

    **读时联表，不落库**：目标后来改名 / 被删时，历史记录不该被冻在旧名字上
    （与 12.10 期 AC-286 `target_name` 的口径一致）。查不到时返回空串，
    前端回退成「功能 #id」。
    """
    function_ids = [tid for kind, tid in keys if kind == "function"]
    point_ids = [tid for kind, tid in keys if kind == "feature_point"]
    names: dict[tuple[str, int], str] = {}
    if function_ids:
        for row in session.execute(
            select(BaselineFunction.id, BaselineFunction.name).where(
                BaselineFunction.project_id == project_id,
                BaselineFunction.id.in_(function_ids),
            )
        ).all():
            names[("function", int(row[0]))] = str(row[1])
    if point_ids:
        for row in session.execute(
            select(BaselineFeaturePoint.id, BaselineFeaturePoint.name).where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.id.in_(point_ids),
            )
        ).all():
            names[("feature_point", int(row[0]))] = str(row[1])
    return names


# ---------------------------------------------------------------- T198 评审回写


def review_entities(
    session: Session,
    *,
    project_id: int,
    analysis: IncrementalAnalysis,
    actor: User,
    items: list[dict],
    revision: BaselineRevision | None = None,
    force_new: bool = False,
) -> tuple[int, int]:
    """评审回写：把波及分析里勾选的实体写成基线标签（AC-314）。

    **必须复用产出段**（`apply.resolve_revision` + `apply.write_labels`），
    否则产生**游离标签**（有 `baseline_labels` 行、无 `incremental_labels`
    映射）——产出段的 `clear_previous` 清不掉它们，标签会越积越多
    （spec §3.11 路径 1 / plan §2.7 方案 A）。

    **不创建基线实体**：评审回写是「给**已存在**的实体打标签」。
    「新建实体」是草稿采纳那条路径的事（spec §3.11，两条路径不得混用）。

    **标签校验**：只允许 `changed` / `affected`——
    `unchanged` 是「确实没变」，04 期口径是「没变不落标签」；
    `new` 没有基线 id，走草稿采纳路径。
    非法值 → 400 `INVALID_IMPACT_REVIEW`（**不**用 pydantic 枚举校验，
    那会变成 422）。

    **目标已归档 → 记入 `skipped_missing`，不报错**（`write_labels` 内部
    的 `_valid_target_ids` 负责判定）。

    **不幂等**：同一目标重复评审 → 撞 `uk_blabels_active` →
    既有 409 `DUPLICATE_LABEL`。评审会改基线状态，静默成功会掩盖重复操作。

    返回 `(reviewed_count, skipped_missing)`。
    """
    # 目标名现查：`target_name` 只是错误文案里的展示位（`DuplicateLabel`
    # 的消息是「「<名字>」在同一快照下已有同类型生效标签」），不该让前端
    # 传什么就显示什么。
    raw_targets: list[tuple[str, int, str]] = []
    for item in items:
        label_type = str(item.get("label_type") or "")
        if label_type not in _REVIEW_LABEL_TYPES:
            raise InvalidImpactReview(
                f"评审标签只能是 {'/'.join(_REVIEW_LABEL_TYPES)}，收到「{label_type}」"
            )
        raw_targets.append(
            (str(item["target_type"]), int(item["target_id"]), label_type)
        )
    names = _load_target_names(
        session,
        project_id=project_id,
        keys=[(target_type, target_id) for target_type, target_id, _ in raw_targets],
    )

    targets = [
        apply_module.LabelableTarget(
            target_type=target_type,
            target_id=target_id,
            target_name=names.get((target_type, target_id), ""),
            label_type=label_type,
            source="impact_review",
            source_id=None,
        )
        for target_type, target_id, label_type in raw_targets
    ]

    if revision is None:
        revision = apply_module.resolve_revision(
            session,
            project_id=project_id,
            actor=actor,
            analysis=analysis,
            force_new=force_new,
        )
    result = apply_module.write_labels(
        session,
        analysis=analysis,
        revision_id=revision.id,
        targets=targets,
        actor=actor,
    )

    write_audit(
        session,
        "incremental.impact.review",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        after_data={
            "revision_id": revision.id,
            "reviewed_count": result.label_count,
            "skipped_missing": len(result.skipped_missing),
            "labels": [
                {
                    "target_type": label.target_type,
                    "target_id": label.target_id,
                    "label_type": label.label_type,
                }
                for label in result.labels
            ],
        },
    )
    return result.label_count, len(result.skipped_missing)


# ---------------------------------------------------------------- T199 结清


def settle_round(
    session: Session,
    *,
    project_id: int,
    analysis: IncrementalAnalysis,
    actor: User,
) -> tuple[int, int]:
    """【结清本轮变更】：归档本轮结论 + 逻辑清除本轮回写的标签（AC-315）。

    **两件事，行都不删**（spec §3.5）：

    1. 本轮 `incremental_conclusions` 的 `status` → `'archived'`；
    2. 本轮**经 `incremental_labels` 映射**回写的 `baseline_labels`
       → 走既有 `baseline_service.clear_label(clear_reason='requirement_done')`，
       只置 `cleared`。

    **只清有映射的标签**：人工 / 审核来源的标签**不动**——用户明确
    「不会删除已经评审回写的历史沉淀标签」。

    **为什么复用 `clear_label`**：它自带 `baseline.label.clear` 审计、
    依赖测试点的「需复审」标记、以及六类清除原因校验。自己写一遍
    只会漏掉其中几项。

    **不动草稿**：草稿是「待人工决定的新实体」，与「本轮差异标记」是两回事。
    草稿由用户单独采纳或丢弃（spec §5.6）。

    **幂等**：结清两次 → 第二次 `(0, 0)`，**返回 200 不报错**。
    归档行已被 `status='archived'` 标记，清除过的标签已是 `cleared`，
    两条查询都查不到 active 的了。

    返回 `(archived_conclusions, cleared_labels)`。
    """
    # ① 归档本轮结论（只改 status，不 DELETE）
    active_rows = session.scalars(
        select(IncrementalConclusion.id).where(
            IncrementalConclusion.analysis_id == analysis.id,
            IncrementalConclusion.status == "active",
        )
    ).all()
    for row_id in active_rows:
        row = session.get(IncrementalConclusion, row_id)
        if row is not None:
            row.status = "archived"
    session.flush()
    archived_count = len(active_rows)

    # ② 逻辑清除本轮回写的标签（只清有 incremental_labels 映射的）
    label_ids = session.scalars(
        select(BaselineLabel.id)
        .join(
            IncrementalLabel,
            IncrementalLabel.baseline_label_id == BaselineLabel.id,
        )
        .where(
            IncrementalLabel.analysis_id == analysis.id,
            BaselineLabel.status == "active",
        )
        .order_by(BaselineLabel.id)
    ).all()

    cleared_count = 0
    for label_id in label_ids:
        baseline_service.clear_label(
            session,
            project_id=project_id,
            label_id=label_id,
            actor=actor,
            clear_reason=SETTLE_CLEAR_REASON,
            clear_note=None,
        )
        cleared_count += 1

    write_audit(
        session,
        "incremental.impact.settle",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        after_data={
            "analysis_id": analysis.id,
            "settled_at": _now().isoformat(),
            "archived_conclusions": archived_count,
            "cleared_labels": cleared_count,
        },
    )
    session.commit()
    return archived_count, cleared_count


__all__ = [
    "DIFFUSION_SOURCE",
    "SETTLE_CLEAR_REASON",
    "ImpactEdge",
    "ImpactEntity",
    "ImpactPath",
    "ImpactResult",
    "ImpactSeed",
    "SEED_LABELS",
    "build_adjacency",
    "resolve_entities",
    "review_entities",
    "scan_impact",
    "settle_round",
    "traverse",
]
