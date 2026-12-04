"""T195 · 章节级 3 跳扩散（AC-302 ~ AC-309）。

要锁住的九件事：

| AC | 内容 |
|---|---|
| AC-302 | 3 跳可达（`hops=3` 存在） |
| AC-303 | 4 跳不可达（`hops=4` 不存在） |
| AC-304 | 环路 A→B→A 停止，不无限递归 |
| AC-305 | `status='pending'` 边产生 0 条路径 |
| AC-306 | `link_type='mentions_entity'` 边产生 0 条路径 |
| AC-307 | 0.85 × 0.80 = 0.68 |
| AC-308 | NULL 置信度边不使路径归零 |
| AC-309 | 0.85 / 0.68 / 0.49 → strong / medium / weak |
| §3.12.4 | **来源不加权**：rule / manual / ai 三种来源算出的置信度完全一致 |

**断言用 `Decimal` 比较**，不用裸 `== 0.68`——`0.85 * 0.80` 在二进制浮点下
是 `0.6799999...`，裸比较会假红。
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.incremental.impact import ImpactEdge, ImpactSeed, _strength, build_adjacency, traverse
from app.models.chapter_link import DocumentChapterLink
from app.models.document import DocumentChapter
from tests.incremental import helpers as H


def _chain(db: Session, *, count: int = 5):
    chapters = [(f"{i} 章", f"第 {i} 章正文") for i in range(1, count + 1)]
    return H.build_chain(db, chapters=chapters)


def _link(
    db: Session,
    chain: dict,
    from_chapter,
    to_chapter,
    *,
    link_type: str = "references",
    confidence: Decimal | None = Decimal("0.80"),
    status: str = "approved",
    source: str = "rule",
    version_id: int | None = None,
) -> DocumentChapterLink:
    row = DocumentChapterLink(
        version_id=version_id if version_id is not None else chain["version"].id,
        from_chapter_id=from_chapter.id,
        to_chapter_id=to_chapter.id,
        link_type=link_type,
        entity=None,
        confidence=confidence,
        source=source,
        status=status,
        created_by=chain["admin"].id,
    )
    db.add(row)
    db.flush()
    return row


def _seed(chapter, *, source: str = "analysis") -> ImpactSeed:
    return ImpactSeed(
        chapter_id=chapter.id,
        chapter_title=chapter.title,
        source=source,
        labels=("changed",),
    )


def _titles(chain: dict) -> dict[int, str]:
    return {chapter.id: chapter.title for chapter in chain["chapters"]}


# ------------------------------------------------------------------ AC-302 / AC-303


def test_ac_302_three_hops_reachable(db: Session):
    """AC-302：种子经 3 条边可达第 3 跳章节，路径里存在 `hops=3`。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1])
    _link(db, chain, chapters[1], chapters[2])
    _link(db, chain, chapters[2], chapters[3])

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    assert [path.hops for path in paths] == [1, 2, 3]
    assert paths[-1].to_chapter_id == chapters[3].id
    # 边链长度 == 跳数
    assert len(paths[-1].chain) == 3


def test_ac_303_fourth_hop_unreachable(db: Session):
    """AC-303：4 跳不可达（没有 `hops=4` 的路径，第 4 跳章节不出现）。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    for index in range(4):
        _link(db, chain, chapters[index], chapters[index + 1])

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    assert all(path.hops <= 3 for path in paths)
    assert chapters[4].id not in {path.to_chapter_id for path in paths}


def test_max_hops_is_clamped_to_three(db: Session):
    """`max_hops=5` 被钳制到 3；`max_hops=0` 钳到 1。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    for index in range(4):
        _link(db, chain, chapters[index], chapters[index + 1])

    adjacency = build_adjacency(db, version_id=chain["version"].id)

    clamped_high = traverse(
        adjacency, [_seed(chapters[0])], max_hops=5, titles=_titles(chain)
    )
    assert max(path.hops for path in clamped_high) == 3

    clamped_low = traverse(
        adjacency, [_seed(chapters[0])], max_hops=0, titles=_titles(chain)
    )
    assert max(path.hops for path in clamped_low) == 1


# ------------------------------------------------------------------ AC-304


def test_ac_304_cycle_terminates(db: Session):
    """AC-304：A→B→A 的环在第 3 层前停止，不无限递归。"""
    chain = _chain(db, count=3)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1])
    _link(db, chain, chapters[1], chapters[2])
    _link(db, chain, chapters[2], chapters[0])  # 回边成环

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    # 种子已 visited → 不会被当成新节点再展开
    assert chapters[0].id not in {path.to_chapter_id for path in paths}
    assert all(path.hops <= 3 for path in paths)


def test_self_loop_terminates(db: Session):
    """自环（A→A）也不会无限展开。"""
    chain = _chain(db, count=2)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[0])

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    assert paths == []


# ------------------------------------------------------------------ AC-305 / AC-306


def test_ac_305_pending_edge_produces_no_path(db: Session):
    """AC-305：`status='pending'` 的边不产生任何路径。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1], status="pending")

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    assert paths == []
    assert adjacency == {}


def test_ac_306_mentions_entity_edge_produces_no_path(db: Session):
    """AC-306：`link_type='mentions_entity'` 的边不产生任何路径。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1], link_type="mentions_entity")

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    assert paths == []


def test_only_same_version_edges_are_used(db: Session):
    """别的文档版本的边不参与扩散。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1])

    _, other_version, other_chapters = H.make_document_version(
        db, chain["project"], chain["admin"], chapters=[("别版", "正文")]
    )
    _link(
        db,
        chain,
        chapters[1],
        other_chapters[0],
        version_id=other_version.id,
    )

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    assert other_chapters[0].id not in {path.to_chapter_id for path in paths}


# ------------------------------------------------------------------ AC-307 / AC-308


def test_ac_307_confidence_is_multiplied(db: Session):
    """AC-307：路径置信度 = 沿路连乘（0.85 × 0.80 = 0.68）。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1], confidence=Decimal("0.85"))
    _link(db, chain, chapters[1], chapters[2], confidence=Decimal("0.80"))

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    two_hop = next(path for path in paths if path.hops == 2)
    assert two_hop.path_confidence == Decimal("0.68")


def test_ac_308_null_confidence_counts_as_one(db: Session):
    """AC-308：NULL 置信度（人工边）视 1.0，不让路径归零。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1], confidence=None, source="manual")
    _link(db, chain, chapters[1], chapters[2], confidence=Decimal("0.80"))

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    one_hop = next(path for path in paths if path.hops == 1)
    two_hop = next(path for path in paths if path.hops == 2)
    assert one_hop.path_confidence == Decimal("1.0")
    assert two_hop.path_confidence == Decimal("0.80")


# ------------------------------------------------------------------ AC-309


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("0.85"), "strong"),
        (Decimal("0.80"), "strong"),
        (Decimal("0.68"), "medium"),
        (Decimal("0.50"), "medium"),
        (Decimal("0.49"), "weak"),
        (Decimal("0.00"), "weak"),
    ],
)
def test_ac_309_strength_buckets(value: Decimal, expected: str):
    """AC-309：0.85 / 0.68 / 0.49 → strong / medium / weak（含端点）。"""
    assert _strength(value) == expected


def test_strength_matches_path_confidence(db: Session):
    """路径上的 `strength` 与 `path_confidence` 一致（不是各算各的）。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1], confidence=Decimal("0.85"))
    _link(db, chain, chapters[1], chapters[2], confidence=Decimal("0.80"))

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
    )

    for path in paths:
        assert path.strength == _strength(path.path_confidence)


# ------------------------------------------------------------------ §3.12.4 来源不加权


def test_sources_are_not_weighted(db: Session):
    """§3.12.4：rule / manual / ai 三种来源**同等参与**连乘。

    三条边的 `confidence` 相同 → 算出的 `path_confidence` 必须**完全一致**。
    若实现里偷偷按来源打折，这条必红。
    """
    results = []
    for source in ("rule", "manual", "ai"):
        db.rollback()
        chain = _chain(db)
        chapters = chain["chapters"]
        _link(db, chain, chapters[0], chapters[1], confidence=Decimal("0.80"), source=source)
        _link(db, chain, chapters[1], chapters[2], confidence=Decimal("0.90"), source=source)

        adjacency = build_adjacency(db, version_id=chain["version"].id)
        paths = traverse(
            adjacency, [_seed(chapters[0])], max_hops=3, titles=_titles(chain)
        )
        two_hop = next(path for path in paths if path.hops == 2)
        results.append(two_hop.path_confidence)

    assert results[0] == results[1] == results[2]
    assert results[0] == Decimal("0.72")


def test_edge_keeps_source_for_display(db: Session):
    """边的 `source` 仍然带在 `ImpactEdge` 上（前端要显示「谁抽出来的」）。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1], source="ai", confidence=Decimal("0.9"))

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    edge = adjacency[chapters[0].id][0]

    assert edge.source == "ai"
    assert edge.confidence == Decimal("0.9")
    assert edge.link_type == "references"


# ------------------------------------------------------------------ 其他


def test_multiple_seeds_expand_independently(db: Session):
    """多个种子各自展开（互不干扰）。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1])
    _link(db, chain, chapters[2], chapters[3])

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(
        adjacency,
        [_seed(chapters[0]), _seed(chapters[2])],
        max_hops=3,
        titles=_titles(chain),
    )

    reached = {path.to_chapter_id for path in paths}
    assert chapters[1].id in reached
    assert chapters[3].id in reached


def test_empty_seeds_produce_no_path(db: Session):
    """没有种子 → 没有路径（不是报错）。"""
    chain = _chain(db)
    adjacency = build_adjacency(db, version_id=chain["version"].id)

    assert traverse(adjacency, [], max_hops=3, titles=_titles(chain)) == []


def test_traverse_is_pure_without_titles(db: Session):
    """不传 `titles` 时标题为空串（纯函数，不碰 session）。"""
    chain = _chain(db)
    chapters = chain["chapters"]
    _link(db, chain, chapters[0], chapters[1])

    adjacency = build_adjacency(db, version_id=chain["version"].id)
    paths = traverse(adjacency, [_seed(chapters[0])], max_hops=3)

    assert len(paths) == 1
    assert paths[0].to_chapter_title == ""
