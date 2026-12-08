"""波及扫描改接统一图遍历引擎的**行为等价**断言（14 期 T220 · AC-350）。

**这个文件在做什么**

13 期 `impact.py` 自己实现了一套邻接构建 + BFS 遍历（`build_adjacency` /
`traverse`）。本期把它换成统一引擎 `graph_walk`。

「行为等价」的判据**不是**内部结构，而是**对外可观测的结果**：

| 比对对象 | 判据 |
|---|---|
| 实体清单 | 实体集合、标签、`path_confidence`、`hops`、`strength` 逐条一致 |
| 路径清单 | 路径集合、跳数、置信度、强度一致 |
| 种子集合 | 章节 id、`source`、`labels` 一致 |

**怎么保证「旧行为」不会跟着代码一起变**

文件里保留一份**旧算法的逐字副本**当判据（oracle）：
`_legacy_build_adjacency` / `_legacy_traverse`。
它们不参与生产代码，只在这里跑一遍，然后和新实现逐项比对。
新实现改错了 → 比对失败；新实现改对了 → 两边一致。

**oracle 必须自包含**（T219 同一条教训）：
不复用 `impact.py` 的私有常量与私有函数——那些是**被改接的代码**，
判据跟着它们一起变，「改接前后一致」就退化成恒为真的假用例。

**为什么 `max_hops` 上限仍是 3**（与统一引擎的 5 不同）：
13 期 `_MAX_HOPS_LIMIT = 3` 是**已发布的产品行为**（接口契约里有断言），
本期不改变它。统一引擎的 5 是上限，本模块自己钳到 3 再传进去。

**注意 `rationale`**：`graph_walk.WalkEdge` 刻意不带理由（快照表不存），
所以 `impact.py` 在建完邻接表后**按 `source_link_id` 批量回查原边补上**。
本文件同时守这条：路径链里的理由必须与原边一致。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.incremental.impact import (
    ImpactEdge,
    ImpactPath,
    ImpactSeed,
    _seed_chapters,
    resolve_entities,
    scan_impact,
)
from app.models.chapter_link import DocumentChapterLink
from tests.incremental import helpers as H

# **oracle 自包含常量**（刻意不复用 `impact.py` 的私有常量）：
# 判据必须**不随被改接的代码一起变**。
_LEGACY_PROPAGATION_LINK_TYPES = ("references", "depends_on")
_LEGACY_MAX_HOPS_LIMIT = 3
_LEGACY_STRENGTH_STRONG = Decimal("0.80")
_LEGACY_STRENGTH_MEDIUM = Decimal("0.50")


# ------------------------------------------------------------ 造数


def _chain(db: Session, *, count: int = 4):
    chapters = [(f"{i + 1} 章", f"第 {i + 1} 章正文") for i in range(count)]
    return H.build_chain(db, chapters=chapters)


def _link(
    db: Session,
    chain: dict,
    from_chapter,
    to_chapter,
    *,
    link_type: str = "references",
    confidence: Decimal | None = Decimal("0.85"),
    status: str = "approved",
    source: str = "rule",
    rationale: str | None = None,
) -> DocumentChapterLink:
    row = DocumentChapterLink(
        version_id=chain["version"].id,
        from_chapter_id=from_chapter.id,
        to_chapter_id=to_chapter.id,
        link_type=link_type,
        entity=None,
        confidence=confidence,
        source=source,
        status=status,
        rationale=rationale,
        created_by=chain["admin"].id,
    )
    db.add(row)
    db.flush()
    return row


def _conclusion(db: Session, analysis, chapter, *, label_type: str = "changed"):
    row = H.make_conclusion(
        db,
        analysis,
        chapter_id=chapter.id,
        target_type="function",
        target_id=1,
        label_type=label_type,
    )
    db.flush()
    return row


# ------------------------------------------------------------ oracle（改接前的逐字副本）


def _legacy_strength(value: Decimal) -> str:
    if value >= _LEGACY_STRENGTH_STRONG:
        return "strong"
    if value >= _LEGACY_STRENGTH_MEDIUM:
        return "medium"
    return "weak"


def _legacy_build_adjacency(session: Session, *, version_id: int):
    """改接前的 `impact.build_adjacency`（逐字副本）。"""
    from sqlalchemy import select

    rows = session.execute(
        select(
            DocumentChapterLink.from_chapter_id,
            DocumentChapterLink.to_chapter_id,
            DocumentChapterLink.link_type,
            DocumentChapterLink.confidence,
            DocumentChapterLink.rationale,
            DocumentChapterLink.source,
        )
        .where(
            DocumentChapterLink.version_id == version_id,
            DocumentChapterLink.link_type.in_(_LEGACY_PROPAGATION_LINK_TYPES),
            DocumentChapterLink.to_chapter_id.is_not(None),
            DocumentChapterLink.status == "approved",
        )
        .order_by(
            DocumentChapterLink.from_chapter_id,
            DocumentChapterLink.to_chapter_id,
            DocumentChapterLink.id,
        )
    ).all()

    adjacency: dict[int, list[ImpactEdge]] = {}
    for from_id, to_id, link_type, confidence, rationale, source in rows:
        edge = ImpactEdge(
            from_chapter_id=int(from_id),
            to_chapter_id=int(to_id),
            link_type=str(link_type),
            confidence=(confidence if confidence is not None else Decimal("1.0")),
            rationale=rationale,
            source=str(source),
        )
        adjacency.setdefault(edge.from_chapter_id, []).append(edge)
    return adjacency


def _legacy_traverse(
    adjacency: dict[int, list[ImpactEdge]],
    seeds: list[ImpactSeed],
    *,
    max_hops: int = 3,
    titles: dict[int, str] | None = None,
) -> list[ImpactPath]:
    """改接前的 `impact.traverse`（逐字副本）。"""
    hops_limit = max(1, min(int(max_hops), _LEGACY_MAX_HOPS_LIMIT))
    known_titles: dict[int, str] = dict(titles or {})
    for seed in seeds:
        known_titles.setdefault(seed.chapter_id, seed.chapter_title)

    visited: set[int] = {seed.chapter_id for seed in seeds}
    best: dict[tuple[int, int], ImpactPath] = {}

    frontier: list[tuple[int, int, Decimal, tuple[ImpactEdge, ...]]] = [
        (seed.chapter_id, 0, Decimal("1.0"), ()) for seed in seeds
    ]

    while frontier:
        next_frontier: list[tuple[int, int, Decimal, tuple[ImpactEdge, ...]]] = []
        for chapter_id, hops, confidence, chain in frontier:
            if hops >= hops_limit:
                continue
            for edge in adjacency.get(chapter_id, ()):
                target = edge.to_chapter_id
                if target in visited:
                    continue
                visited.add(target)
                new_confidence = confidence * edge.confidence
                new_chain = chain + (edge,)
                path = ImpactPath(
                    from_chapter_id=chapter_id,
                    from_chapter_title=known_titles.get(chapter_id, ""),
                    to_chapter_id=target,
                    to_chapter_title=known_titles.get(target, ""),
                    hops=hops + 1,
                    path_confidence=new_confidence,
                    strength=_legacy_strength(new_confidence),
                    chain=new_chain,
                )
                key = (chapter_id, target)
                previous = best.get(key)
                if previous is None or new_confidence > previous.path_confidence:
                    best[key] = path
                next_frontier.append((target, hops + 1, new_confidence, new_chain))
        frontier = next_frontier

    return sorted(
        best.values(),
        key=lambda item: (item.hops, item.to_chapter_id, item.from_chapter_id),
    )


def _legacy_scan(db: Session, analysis, *, max_hops: int = 3):
    """改接前的 `impact.scan_impact`（逐字副本，只算不写库）。"""
    version_id = analysis.document_version_id
    hops_limit = max(1, min(int(max_hops), _LEGACY_MAX_HOPS_LIMIT))

    seeds = _seed_chapters(session=db, analysis=analysis, include_history=False)

    adjacency = _legacy_build_adjacency(db, version_id=version_id)
    reached = {seed.chapter_id for seed in seeds}
    for edges in adjacency.values():
        for edge in edges:
            reached.add(edge.to_chapter_id)
    titles = _load_titles(db, version_id=version_id, chapter_ids=reached)

    paths = _legacy_traverse(adjacency, seeds, max_hops=hops_limit, titles=titles)
    entities = resolve_entities(
        db, analysis=analysis, paths=paths, seeds=seeds, titles=titles
    )
    return seeds, paths, entities


def _load_titles(db: Session, *, version_id: int, chapter_ids: set[int]):
    from sqlalchemy import select

    from app.models.document import DocumentChapter

    if not chapter_ids:
        return {}
    rows = db.execute(
        select(DocumentChapter.id, DocumentChapter.title).where(
            DocumentChapter.version_id == version_id,
            DocumentChapter.id.in_(chapter_ids),
        )
    ).all()
    return {int(row[0]): str(row[1]) for row in rows}


# ------------------------------------------------------------ 判据（可比快照）


def _snapshot(seeds, paths, entities) -> list[tuple]:
    """结果的**可比快照**（种子 + 路径 + 实体）。"""
    seed_rows = [
        (item.chapter_id, item.source, tuple(item.labels)) for item in seeds
    ]
    path_rows = [
        (
            item.from_chapter_id,
            item.to_chapter_id,
            item.hops,
            item.path_confidence,
            item.strength,
        )
        for item in paths
    ]
    entity_rows = [
        (
            item.target_type,
            item.target_id,
            item.label_type,
            item.source,
            item.chapter_id,
            item.hops,
            item.path_confidence,
            item.strength,
        )
        for item in entities
    ]
    return (
        sorted(seed_rows)
        + sorted(path_rows)
        + sorted(entity_rows)
    )


# ------------------------------------------------------------ 用例


def _scenario(db: Session, *, chapter_count: int, links, strong=(), max_hops: int = 3):
    """造一份可复现的波及场景。

    `links` 每项 `(源下标, 目标下标, link_type)`；
    `strong` 是「有强结论」的章节下标。
    """
    chain = _chain(db, count=chapter_count)
    analysis = H.make_analysis(db, chain, status="succeeded")
    for chapter_idx in strong:
        _conclusion(db, analysis, chain["chapters"][chapter_idx], label_type="changed")
    for from_idx, to_idx, link_type in links:
        _link(
            db,
            chain,
            chain["chapters"][from_idx],
            chain["chapters"][to_idx],
            link_type=link_type,
        )
    db.flush()
    return chain, analysis


_SCENARIOS = {
    # 一跳
    "single_hop": {
        "chapter_count": 3,
        "links": [(0, 1, "references")],
        "strong": (0,),
    },
    # 链式 3 跳：A→B→C→D
    "three_hops": {
        "chapter_count": 4,
        "links": [(0, 1, "references"), (1, 2, "references"), (2, 3, "references")],
        "strong": (0,),
    },
    # 菱形：A→B、A→C、B→D、C→D
    "diamond": {
        "chapter_count": 4,
        "links": [(0, 1, "references"), (0, 2, "references"), (1, 3, "references"), (2, 3, "references")],
        "strong": (0,),
    },
    # 环路 A→B→A
    "cycle": {
        "chapter_count": 3,
        "links": [(0, 1, "references"), (1, 0, "references")],
        "strong": (0,),
    },
    # 两个源指向同一目标
    "two_sources": {
        "chapter_count": 4,
        "links": [(0, 3, "references"), (1, 3, "references")],
        "strong": (0, 1),
    },
    # 混合边类型
    "mixed_link_types": {
        "chapter_count": 4,
        "links": [(0, 1, "references"), (1, 2, "depends_on"), (0, 3, "references")],
        "strong": (0,),
    },
    # 无强结论 → 不扩散
    "no_strong_seed": {
        "chapter_count": 3,
        "links": [(0, 1, "references")],
        "strong": (),
    },
}


@pytest.mark.parametrize("name", sorted(_SCENARIOS))
def test_ac_350_new_engine_matches_legacy(db: Session, name: str):
    """**改接前后逐项一致**（AC-350）。

    同一份数据跑两遍：新实现一份，旧算法副本一份，
    比对「种子 + 路径 + 实体」的完整快照。
    """
    spec = _SCENARIOS[name]
    chain, analysis = _scenario(db, **spec)

    new_result = scan_impact(db, analysis=analysis, max_hops=3)
    new_snapshot = _snapshot(new_result.seeds, new_result.paths, new_result.entities)

    legacy_seeds, legacy_paths, legacy_entities = _legacy_scan(db, analysis, max_hops=3)
    legacy_snapshot = _snapshot(legacy_seeds, legacy_paths, legacy_entities)

    assert new_snapshot == legacy_snapshot


@pytest.mark.parametrize("name", sorted(_SCENARIOS))
def test_ac_350_scenarios_are_not_vacuous(db: Session, name: str):
    """**场景必须真的产生扩散结果**——否则上面的比对是「空对空」。"""
    spec = _SCENARIOS[name]
    chain, analysis = _scenario(db, **spec)

    result = scan_impact(db, analysis=analysis, max_hops=3)

    if name == "no_strong_seed":
        assert result.paths == []
        assert result.entities == []
    else:
        assert result.paths, f"场景 {name} 没有产生路径 —— 比对会变成空对空"
        assert result.entities, f"场景 {name} 没有产生实体 —— 比对会变成空对空"


def test_ac_350_max_hops_two_is_clamped_to_three(db: Session):
    """**`max_hops` 上限仍是 3**（13 期产品行为，本期不变）。

    统一引擎的上限是 5，但本模块自己钳到 3 再传进去——
    接口契约里「max_hops=99 → 3」是已发布的行为。
    """
    chain, analysis = _scenario(
        db,
        chapter_count=5,
        links=[
            (0, 1, "references"),
            (1, 2, "references"),
            (2, 3, "references"),
            (3, 4, "references"),
        ],
        strong=(0,),
    )

    result = scan_impact(db, analysis=analysis, max_hops=99)

    assert result.max_hops == 3
    assert max(path.hops for path in result.paths) == 3


def test_ac_350_fourth_hop_is_unreachable(db: Session):
    """**第 4 跳不可达**——钳制到 3 的直接后果。

    这条是「钳制真的生效」的证据：链有 4 跳深，
    但第 4 跳（第 5 章）拿不到。
    """
    chain, analysis = _scenario(
        db,
        chapter_count=5,
        links=[
            (0, 1, "references"),
            (1, 2, "references"),
            (2, 3, "references"),
            (3, 4, "references"),
        ],
        strong=(0,),
    )

    result = scan_impact(db, analysis=analysis, max_hops=3)

    targets = {path.to_chapter_id for path in result.paths}
    assert chain["chapters"][3].id in targets, "第 3 跳可达"
    assert chain["chapters"][4].id not in targets, "第 4 跳不可达"


def test_ac_350_hops_and_confidence_are_exact(db: Session):
    """路径的 `hops` / `path_confidence` / `strength` 与旧实现逐条一致。

    用**连乘**的精确值（`Decimal`）比较，不用裸浮点——
    `0.85 * 0.85` 在二进制浮点下是 `0.7224999...`。
    """
    chain, analysis = _scenario(
        db,
        chapter_count=4,
        links=[
            (0, 1, "references"),
            (1, 2, "references"),
            (2, 3, "references"),
        ],
        strong=(0,),
    )

    result = scan_impact(db, analysis=analysis, max_hops=3)

    by_target = {path.to_chapter_id: path for path in result.paths}
    # 三条边的置信度都是 0.85（`_link` 的默认值）
    assert by_target[chain["chapters"][1].id].path_confidence == Decimal("0.85")
    assert by_target[chain["chapters"][2].id].path_confidence == Decimal("0.7225")
    assert by_target[chain["chapters"][3].id].path_confidence == Decimal("0.614125")
    assert by_target[chain["chapters"][1].id].strength == "strong"
    assert by_target[chain["chapters"][2].id].strength == "medium"
    assert by_target[chain["chapters"][3].id].strength == "medium"


def test_ac_350_rationale_is_preserved_in_chain(db: Session):
    """**路径链里带边的理由**（`rationale`）。

    `graph_walk.WalkEdge` 刻意不带理由（快照表不存），
    所以 `impact.py` 必须**按 `source_link_id` 批量回查原边补上**——
    否则前端链路区就显示不出「为什么这条边能传导」。
    """
    chain = _chain(db, count=2)
    analysis = H.make_analysis(db, chain, status="succeeded")
    _conclusion(db, analysis, chain["chapters"][0], label_type="changed")
    _link(
        db,
        chain,
        chain["chapters"][0],
        chain["chapters"][1],
        rationale="1 章正文里提到「详见第 2 章」",
    )
    db.flush()

    result = scan_impact(db, analysis=analysis, max_hops=3)

    assert len(result.paths) == 1
    edge = result.paths[0].chain[0]
    assert edge.rationale == "1 章正文里提到「详见第 2 章」"


def test_ac_350_entity_via_chapters_and_strength(db: Session):
    """实体的 `via_chapters` / `hops` / `strength` 与旧实现一致。"""
    chain, analysis = _scenario(
        db,
        chapter_count=3,
        links=[(0, 1, "references")],
        strong=(0,),
    )
    # 造一个归属第 2 章的基线功能（通道 B 兜底）
    module = H.make_function(db, chain["project"], chain["admin"], module_name="M")
    db.flush()

    result = scan_impact(db, analysis=analysis, max_hops=3)

    legacy_seeds, legacy_paths, legacy_entities = _legacy_scan(db, analysis, max_hops=3)
    assert [e.hops for e in result.entities] == [e.hops for e in legacy_entities]
    assert [e.strength for e in result.entities] == [e.strength for e in legacy_entities]
    assert [e.via_chapters for e in result.entities] == [
        e.via_chapters for e in legacy_entities
    ]


# ------------------------------------------------------------ AC-351 手动种子入口移除


def test_ac_351_manual_chapter_ids_not_accepted(db: Session):
    """**`_seed_chapters` 不再接受 `manual_chapter_ids`**（AC-351）。

    手动种子通道整个删掉——D3 拍板「波及不再是可交互工作台」。
    """
    import inspect

    params = inspect.signature(_seed_chapters).parameters

    assert "manual_chapter_ids" not in params


def test_ac_351_scan_impact_not_accepted_manual_chapter_ids(db: Session):
    """**`scan_impact` 不再接受 `manual_chapter_ids`**（AC-351）。"""
    import inspect

    params = inspect.signature(scan_impact).parameters

    assert "manual_chapter_ids" not in params


def test_ac_351_interface_has_no_chapter_ids_param(db: Session):
    """**接口层不再声明 `chapter_ids` 查询参数**（AC-351）。

    **为什么行为断言不够**：把 `chapter_ids` 加回签名但**不接进引擎**，
    行为上仍然「不产生手动种子」——用例照样绿。
    所以除了行为断言，还要**直接断言签名**。
    """
    import inspect

    from app.incremental import impact_router

    params = inspect.signature(impact_router.scan_impact).parameters

    assert "chapter_ids" not in params


def test_ac_351_seeds_only_from_three_channels(db: Session):
    """**种子只来自结论 / 草稿 / 历史三通道**（AC-351）。

    手动通道删掉后，`source` 的取值集合里不应再有 `manual`。
    """
    chain, analysis = _scenario(
        db,
        chapter_count=3,
        links=[(0, 1, "references")],
        strong=(0,),
    )

    result = scan_impact(db, analysis=analysis, max_hops=3)

    assert result.seeds
    assert {seed.source for seed in result.seeds} <= {
        "analysis",
        "draft",
        "history",
    }
    assert "manual" not in {seed.source for seed in result.seeds}
