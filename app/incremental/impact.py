"""变更波及分析（影响面探测）· 两阶段扫描引擎（13 期）。

**纯函数 + 只读**：不写任何表，结果实时算、阅后即焚（spec §1.2）。写库只有
三处：评审回写、草稿采纳、结清——都不在本模块。

两阶段：

1. **章节级扩散**（T194 种子 / T195 三跳 BFS）：找出「从变更源出发，沿章节引用图
   最多 3 跳能到达哪些章节」；
2. **实体级映射**（T196）：把到达的章节映射成「受影响实体清单」。

本模块按任务分三段落地：

| 能力 | 函数 | 归属 |
|---|---|---|
| 种子提取（四通道合并） | `_seed_chapters` | **T194（本 Task）** |
| 邻接表 + 3 跳 BFS | `build_adjacency` / `traverse` | T195 |
| 实体映射 | `resolve_entities` | T196 |

**核心语义（spec §3.1）**：标签属于**基线实体**，章节本身没有标签。
种子章节的判定依据是「该章节内是否含有带 `changed` / `affected` 标签的实体」，
而不是「章节被打了标签」。
"""

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.document import DocumentChapter
from app.models.incremental import IncrementalAnalysis, IncrementalConclusion

# 种子标签：与 `second_pass._STRONG_LABELS` 同口径（changed / affected）。
# **不跨模块 import 私有常量**：两处各自声明的代价是「改一处要记得改另一处」，
# 但比「import 别人的下划线变量」更不容易在重构时静默错位。
SEED_LABELS = ("changed", "affected")

# 草稿种子的标签范围：除 `unchanged` 外的三类都可能成为扩散起点。
# `new` 是最典型的（本章识别出了基线外的新实体），`changed` / `affected`
# 也可能由人工在草稿上改出来。
_DRAFT_SEED_LABELS = ("new", "changed", "affected")

# 四通道的优先级：数字越小越优先。
# 同一章节被多个通道命中时，`source` 保留优先级最高的那个（spec §3.3
# 「手动种子与自动种子同章时以 manual 优先展示」）。
_SOURCE_PRIORITY = {"manual": 0, "draft": 1, "analysis": 2, "history": 3}

# 历史通道只并入「跑出过结果」的分析（与 spec §3.7 一致）。
_HISTORY_STATUSES = ("succeeded", "partial")


@dataclass(frozen=True)
class ImpactSeed:
    """一个种子章节。

    `source` 说明它从哪个通道进来（`analysis` / `draft` / `manual` / `history`）；
    `labels` 是该章节内命中的实体标签集合（手动通道没有标签，为空）。
    """

    chapter_id: int
    chapter_title: str
    source: str
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImpactEdge:
    """一条可传播的章节引用边（T195 填充）。

    `source` 保留边的来源（rule / manual / ai）**仅为展示**——
    `traverse` 里**不按来源做任何加权、折减、惩罚**（spec §3.12.4）。
    """

    from_chapter_id: int
    to_chapter_id: int
    link_type: str
    confidence: Decimal
    rationale: str | None = None
    source: str = "rule"


@dataclass(frozen=True)
class ImpactPath:
    """一条从种子出发的扩散路径（T195 填充）。"""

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

    `source` 是 `conclusions`（通道 A：命中章节里有该实体的结论）或
    `fallback`（通道 B：章节里没有结论，按归属兜底）。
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
    manual_chapter_ids: tuple[int, ...] | list[int] = (),
    include_history: bool = False,
) -> list[ImpactSeed]:
    """四通道合并出种子章节集合（spec §3.3）。

    通道与优先级：`manual` > `draft` > `analysis` > `history`。
    **同章节多通道命中只留一条**，`source` 取优先级最高的，`labels` 取并集
    ——这样前端看到的是「这一章有哪些变更信号」，而不是四条重复行。

    边界行为：

    - 章节必须是**当前分析那个文档版本**下的（跨版本一律不进种子）；
    - 手动传入不存在的章节 id → **静默忽略**，不抛异常
      （前端多选树可能带着已删除章节的旧 id）；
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

    # ③ 手动通道：用户显式勾选，优先级最高；非法 id 静默忽略。
    for raw in manual_chapter_ids:
        try:
            chapter_id = int(raw)
        except (TypeError, ValueError):
            continue
        add(chapter_id, "manual", ())

    # ④ 历史通道：同文档版本、跑出过结果的其他分析。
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
    """建章节引用邻接表（**T195 实现**）。

    过滤口径照抄 `second_pass.py` 的图传播查询：`version_id` +
    `link_type IN ('references','depends_on')` + `to_chapter_id IS NOT NULL` +
    `status='approved'`；`confidence` 为 NULL 时存 `Decimal('1.0')`。
    """
    raise NotImplementedError("T195：章节级 3 跳扩散")


def traverse(
    adjacency: dict[int, list[ImpactEdge]],
    seeds: list[ImpactSeed],
    *,
    max_hops: int = 3,
) -> list[ImpactPath]:
    """从种子出发做 BFS 扩散（**T195 实现**）。

    全局 visited（按 `chapter_id`）断环；`max_hops` 钳制 1~3；
    路径置信度沿路连乘；同一章节被多条路径命中时保留置信度最高的那条。
    """
    raise NotImplementedError("T195：章节级 3 跳扩散")


def resolve_entities(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    paths: list[ImpactPath],
    seeds: list[ImpactSeed],
) -> list[ImpactEntity]:
    """把到达的章节映射成受影响实体清单（**T196 实现**）。

    通道 A：章节里有结论的实体，沿用原标签；
    通道 B：章节里没有结论，按功能点 → 功能的归属兜底，标签 `unchanged`。
    """
    raise NotImplementedError("T196：实体级映射")


__all__ = [
    "ImpactEdge",
    "ImpactEntity",
    "ImpactPath",
    "ImpactResult",
    "ImpactSeed",
    "SEED_LABELS",
    "build_adjacency",
    "resolve_entities",
    "traverse",
]
