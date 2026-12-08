"""T196 · 实体级映射（AC-310 ~ AC-312 + 跨版本过滤）。

三个通道（**14 期 T221-3 新增渠道 C**）：

- **通道 A**（`source='conclusions'`）：章节里有结论的实体 → 保留原标签；
- **通道 B**（`source='fallback'`）：**种子章节**里没有结论，但有基线实体
  归属该章节 → 标签恒为 `unchanged`；
- **渠道 C**（`source='diffusion'`）：基线实体归属的章节**被路径命中**
  （不是种子章节）→ 标签恒为 `affected`。

**通道 A 优先**：同一实体多通道命中 → 只出现一次，取通道 A。

> **14 期 T221-3 的口径变化**：13 期只有两个通道，「被波及章节里的实体」
> 走通道 B（`unchanged`）。14 期把它拆开——
> **归属种子章节** = 通道 B（本章就是变更源，实体没变）；
> **归属被路径命中的章节** = 渠道 C（本章自身没变，是被传导过来的 → 受影响）。
> 分开的理由：把「本章就是变更源、实体却没变」误标成 `affected` 是错的。
> **AC-312（通道 B 标签恒为 `unchanged`）的语义不变**——
> 它的适用面从「所有按章节归属的实体」收窄为「归属种子章节的实体」。
"""

import uuid

import pytest
from decimal import Decimal
from sqlalchemy.orm import Session

from app.incremental.impact import (
    ImpactPath,
    ImpactSeed,
    resolve_entities,
    scan_impact,
)
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from app.models.chapter_link import DocumentChapterLink
from app.models.incremental import IncrementalConclusion
from tests.incremental import helpers as H

CHAPTERS = [("1 登录", "登录正文"), ("2 支付", "支付正文"), ("3 退款", "退款正文")]


def _chain(db: Session):
    return H.build_chain(db, chapters=CHAPTERS)


def _analysis(db: Session, chain: dict):
    return H.make_analysis(db, chain, status="succeeded")


def _seed(chapter) -> ImpactSeed:
    return ImpactSeed(
        chapter_id=chapter.id,
        chapter_title=chapter.title,
        source="analysis",
        labels=("changed",),
    )


def _path(from_chapter, to_chapter, *, confidence: str = "0.85") -> ImpactPath:
    return ImpactPath(
        from_chapter_id=from_chapter.id,
        from_chapter_title=from_chapter.title,
        to_chapter_id=to_chapter.id,
        to_chapter_title=to_chapter.title,
        hops=1,
        path_confidence=Decimal(confidence),
        strength="strong",
        chain=(),
    )


def _link(db: Session, chain: dict, from_chapter, to_chapter) -> DocumentChapterLink:
    """一条已生效的引用边（`references` + `approved`）。"""
    row = DocumentChapterLink(
        version_id=chain["version"].id,
        from_chapter_id=from_chapter.id,
        to_chapter_id=to_chapter.id,
        link_type="references",
        entity=None,
        confidence=Decimal("0.85"),
        source="rule",
        status="approved",
        created_by=chain["admin"].id,
    )
    db.add(row)
    db.flush()
    return row


def _titles(chain: dict) -> dict[int, str]:
    return {chapter.id: chapter.title for chapter in chain["chapters"]}


def _derived_function(
    db: Session,
    chain: dict,
    *,
    name: str = "扫码登录",
    chapter=None,
    version_id: int | None = None,
    status: str = "active",
) -> BaselineFunction:
    """造一个**有章节归属**的功能（模拟文档推导出来的基线）。"""
    module = BaselineModule(
        project_id=chain["project"].id,
        name=f"模块-{name}",
        created_by=chain["admin"].id,
    )
    db.add(module)
    db.flush()
    function = BaselineFunction(
        project_id=chain["project"].id,
        module_id=module.id,        name=name,
        status=status,
        source_type="document_derived",
        source_method="baseline_reverse",
        source_document_id=chain["document"].id,
        source_version_id=version_id if version_id is not None else chain["version"].id,
        source_chapter_id=chapter.id if chapter is not None else None,
        source_chapter_title=chapter.title if chapter is not None else None,
        created_by=chain["admin"].id,
    )
    db.add(function)
    db.flush()
    return function


def _derived_point(
    db: Session,
    chain: dict,
    function: BaselineFunction,
    *,
    name: str = "扫码按钮",
    chapter=None,
    version_id: int | None = None,
    status: str = "active",
) -> BaselineFeaturePoint:
    point = BaselineFeaturePoint(
        project_id=chain["project"].id,
        function_id=function.id,
        name=name,
        status=status,
        source_type="document_derived",
        source_method="baseline_reverse",
        source_document_id=chain["document"].id,
        source_version_id=version_id if version_id is not None else chain["version"].id,
        source_chapter_id=chapter.id if chapter is not None else None,
        source_chapter_title=chapter.title if chapter is not None else None,
        created_by=chain["admin"].id,
    )
    db.add(point)
    db.flush()
    return point


def _conclusion(
    db: Session,
    analysis,
    chapter,
    *,
    target_type: str = "function",
    target_id: int,
    label_type: str = "changed",
    status: str = "active",
):
    row = H.make_conclusion(
        db,
        analysis,
        chapter_id=chapter.id,
        target_type=target_type,
        target_id=target_id,
        label_type=label_type,
    )
    if status != "active":
        row.status = status
        db.flush()
    return row


def _draft(db: Session, analysis, chapter):
    """造一条待处理草稿——**草稿通道**让章节成为种子（不改结论口径）。"""
    from app.models.baseline_new_drafts import BaselineNewDraft

    row = BaselineNewDraft(
        project_id=analysis.project_id,
        analysis_id=analysis.id,
        document_id=analysis.document_id,
        document_version_id=analysis.document_version_id,
        source_chapter_id=chapter.id,
        source_chapter_title=chapter.title,
        entity_type="feature_point",
        name=f"草稿-{uuid.uuid4().hex[:6]}",
        label_type="new",
        source="first_pass",
        status="pending",
        created_by=analysis.created_by,
    )
    db.add(row)
    db.flush()
    return row


def _resolve(db: Session, analysis, chain, *, paths=None, seeds=None):
    return resolve_entities(
        db,
        analysis=analysis,
        paths=paths or [],
        seeds=seeds if seeds is not None else [_seed(chain["chapters"][0])],
        titles=_titles(chain),
    )


# ------------------------------------------------------------------ AC-310


def test_ac_310_two_channels(db: Session):
    """AC-310：已分析章节走 `conclusions`，**种子章节里**的归属兜底走 `fallback`。

    **种子章节必须有变更信号**（`_seed_chapters` 的口径：有结论或草稿），
    所以「已分析章节」= 种子章节；「被波及章节」= 靠 path 进入集合的章节。

    **14 期 T221-3**：这里刻意让「归属兜底」的实体挂在**种子章节**上——
    只有种子章节的归属兜底才是通道 B（`unchanged`）。
    归属**被波及章节**的实体走渠道 C（`diffusion` / `affected`），
    由 `test_ac_310_diffusion_channel` 单独锁。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second, third = chain["chapters"]

    # 种子章节：既有结论又有基线实体 → 通道 A
    analysed = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=analysed.id, label_type="changed")

    # **种子章节**里的另一个基线实体（没有结论）→ 通道 B
    fallback = _derived_function(db, chain, name="对账流程", chapter=first)

    entities = _resolve(db, analysis, chain, paths=[_path(first, third)])

    by_id = {item.target_id: item for item in entities}
    assert by_id[analysed.id].source == "conclusions"
    assert by_id[analysed.id].label_type == "changed"
    assert by_id[fallback.id].source == "fallback"
    assert by_id[fallback.id].label_type == "unchanged"


def test_ac_310_diffusion_channel(db: Session):
    """**渠道 C**（14 期 T221-3）：归属**被路径命中章节**的实体 → `diffusion` / `affected`。

    这是 D7「受影响实体自动打 `affected`」的数据来源——
    产出阶段按这个 `source` 挑出目标自动落标签。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]

    # 第一章是种子（有结论）
    seed_function = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=seed_function.id, label_type="changed")
    # 第二章**被路径命中**，归属它的实体 → 渠道 C
    reached = _derived_function(db, chain, name="对账流程", chapter=second)

    entities = _resolve(db, analysis, chain, paths=[_path(first, second)])

    item = next(item for item in entities if item.target_id == reached.id)
    assert item.source == "diffusion"
    assert item.label_type == "affected"
    assert item.hops == 1


def test_ac_312_fallback_label_is_unchanged(db: Session):
    """AC-312：**通道 B**（种子章节里的归属兜底）的标签恒为 `unchanged`。

    **14 期 T221-3**：通道 B 的适用面收窄为「归属**种子章节**」的实体。
    归属被波及章节的实体走渠道 C（`affected`），见上一条用例。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    function = _derived_function(db, chain, chapter=first)

    entities = _resolve(db, analysis, chain, paths=[_path(first, second)])

    item = next(item for item in entities if item.target_id == function.id)
    assert item.source == "fallback"
    assert item.label_type == "unchanged"


def test_feature_point_fallback(db: Session):
    """功能点也能走兜底通道（种子章节里）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    function = _derived_function(db, chain, name="下单", chapter=first)
    point = _derived_point(
        db, chain, function, name="提交按钮", chapter=first
    )

    entities = _resolve(db, analysis, chain, paths=[_path(first, second)])

    item = next(item for item in entities if item.target_id == point.id)
    assert item.target_type == "feature_point"
    assert item.source == "fallback"
    assert item.label_type == "unchanged"


def test_feature_point_diffusion(db: Session):
    """功能点也能走**渠道 C**（归属被路径命中的章节）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    function = _derived_function(db, chain, name="下单", chapter=first)
    point = _derived_point(
        db, chain, function, name="提交按钮", chapter=second
    )

    entities = _resolve(db, analysis, chain, paths=[_path(first, second)])

    item = next(item for item in entities if item.target_id == point.id)
    assert item.target_type == "feature_point"
    assert item.source == "diffusion"
    assert item.label_type == "affected"


# ------------------------------------------------------------------ AC-311


def test_ac_311_channel_a_wins(db: Session):
    """AC-311：两通道都命中 → 只出现一次，且取通道 A（`source='conclusions'`）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=function.id, label_type="affected")

    entities = _resolve(db, analysis, chain)

    matched = [item for item in entities if item.target_id == function.id]
    assert len(matched) == 1
    assert matched[0].source == "conclusions"
    assert matched[0].label_type == "affected"


# ------------------------------------------------------------------ 过滤


def test_archived_conclusion_not_mapped(db: Session):
    """归档结论（`status='archived'`）不参与映射。

    章节本身**仍是种子**（草稿通道让它进种子），但归档结论不算「分析过」→
    该实体走兜底通道。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(
        db, analysis, first, target_id=function.id, label_type="changed", status="archived"
    )
    # 草稿让第一章成为种子（章节进集合）
    _draft(db, analysis, chapter=first)

    entities = _resolve(db, analysis, chain)

    item = next(item for item in entities if item.target_id == function.id)
    assert item.source == "fallback"


def test_cross_version_entity_not_included(db: Session):
    """跨版本实体不进清单（`source_version_id` 过滤生效）。

    那个跨版本功能的章节**在本版本里**，所以本版本的章节集合里确实有它；
    是 `source_version_id != version_id` 把它挡掉的——这条专门锁那个过滤。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]

    # 另一个文档版本的章节 + 归属它的功能（章节 id 不在本版本，但归属章节写本版本）
    _, other_version, other_chapters = H.make_document_version(
        db, chain["project"], chain["admin"], chapters=[("别版章节", "正文")]
    )
    cross = _derived_function(
        db,
        chain,
        name="跨版本功能",
        chapter=first,
        version_id=other_version.id,
    )
    _draft(db, analysis, chapter=first)

    entities = _resolve(db, analysis, chain)

    assert all(item.target_id != cross.id for item in entities)


def test_archived_function_not_included(db: Session):
    """归档功能不进清单。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _derived_function(
        db, chain, name="归档功能", chapter=first, status="archived"
    )
    _draft(db, analysis, chapter=first)

    entities = _resolve(db, analysis, chain)

    assert all(item.target_id != function.id for item in entities)


def test_archived_feature_point_not_included(db: Session):
    """归档功能点不进清单。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    function = _derived_function(db, chain, name="下单", chapter=chain["chapters"][0])
    point = _derived_point(
        db,
        chain,
        function,
        name="归档按钮",
        chapter=chain["chapters"][1],
        status="archived",
    )
    _draft(db, analysis, chapter=chain["chapters"][0])
    _draft(db, analysis, chapter=chain["chapters"][1])

    entities = _resolve(db, analysis, chain)

    assert all(item.target_id != point.id for item in entities)


def test_entity_without_chapter_not_included(db: Session):
    """没有章节归属的实体（手工建的）不进清单——它不属于任何章节。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    manual_module = BaselineModule(
        project_id=chain["project"].id,
        name="手工模块",
        created_by=chain["admin"].id,
    )
    db.add(manual_module)
    db.flush()
    manual = BaselineFunction(
        project_id=chain["project"].id,
        module_id=manual_module.id,
        name="手工功能",
        created_by=chain["admin"].id,
    )
    db.add(manual)
    db.flush()
    _draft(db, analysis, chapter=chain["chapters"][0])

    entities = _resolve(db, analysis, chain)

    assert all(item.target_id != manual.id for item in entities)


def test_other_project_entity_not_included(db: Session):
    """别的项目的实体不进清单。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    other_module = BaselineModule(
        project_id=other_project.id, name="别的模块", created_by=other_admin.id
    )
    db.add(other_module)
    db.flush()
    other_function = BaselineFunction(
        project_id=other_project.id,
        module_id=other_module.id,
        name="别的功能",
        source_chapter_id=chain["chapters"][0].id,
        source_version_id=chain["version"].id,
        created_by=other_admin.id,
    )
    db.add(other_function)
    db.flush()
    _draft(db, analysis, chapter=chain["chapters"][0])

    entities = _resolve(db, analysis, chain)

    assert all(item.target_id != other_function.id for item in entities)


# ------------------------------------------------------------------ 路径与展示


def test_entity_carries_path_info(db: Session):
    """实体带上跳数 / 置信度 / 强度（与最佳路径一致）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    function = _derived_function(db, chain, name="对账流程", chapter=second)

    path = ImpactPath(
        from_chapter_id=first.id,
        from_chapter_title=first.title,
        to_chapter_id=second.id,
        to_chapter_title=second.title,
        hops=1,
        path_confidence=Decimal("0.85"),
        strength="strong",
        chain=(),
    )
    entities = resolve_entities(
        db,
        analysis=analysis,
        paths=[path],
        seeds=[_seed(first)],
        titles=_titles(chain),
    )

    item = next(item for item in entities if item.target_id == function.id)
    assert item.hops == 1
    assert item.strength == "strong"
    assert item.via_chapters == (first.id, second.id)
    assert item.chapter_id == second.id


def test_seed_entity_has_zero_hops(db: Session):
    """种子章节里的实体跳数是 0。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=function.id)

    entities = _resolve(db, analysis, chain)

    item = next(item for item in entities if item.target_id == function.id)
    assert item.hops == 0


def test_entity_name_is_read_at_query_time(db: Session):
    """实体名读时联表：结论行只存 id，名字现查（改名后能跟上）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=function.id)

    entities = _resolve(db, analysis, chain)
    assert next(item for item in entities if item.target_id == function.id).target_name == (
        "扫码登录"
    )

    function.name = "扫码登录（改名）"
    db.flush()
    entities = _resolve(db, analysis, chain)
    assert next(item for item in entities if item.target_id == function.id).target_name == (
        "扫码登录（改名）"
    )


def test_empty_chapter_set_returns_empty(db: Session):
    """没有种子也没有路径 → 空清单（不是报错）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)

    entities = resolve_entities(
        db, analysis=analysis, paths=[], seeds=[], titles=_titles(chain)
    )

    assert entities == []


# ------------------------------------------------------------------ 主入口


def test_scan_impact_end_to_end(db: Session):
    """`scan_impact` 串起三阶段：种子 → 扩散 → 映射。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second, third = chain["chapters"]

    # 种子：第一章有结论
    seed_function = _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=seed_function.id, label_type="changed")

    # 引用边：第一章 → 第二章
    _link(db, chain, first, second)

    # 被波及章节的实体 → 兜底通道
    _derived_function(db, chain, name="对账流程", chapter=third)

    result = scan_impact(db, analysis=analysis, max_hops=3)

    assert [seed.chapter_id for seed in result.seeds] == [first.id]
    assert [path.to_chapter_id for path in result.paths] == [second.id]
    names = {item.target_name for item in result.entities}
    assert "扫码登录" in names
    assert result.max_hops == 3


def test_scan_impact_respects_max_hops(db: Session):
    """`scan_impact` 的 `max_hops` 生效（钳制后传给 traverse）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second, third = chain["chapters"]
    _derived_function(db, chain, name="扫码登录", chapter=first)
    _conclusion(db, analysis, first, target_id=1)
    _link(db, chain, first, second)
    _link(db, chain, second, third)

    result = scan_impact(db, analysis=analysis, max_hops=1)

    assert result.max_hops == 1
    assert max(path.hops for path in result.paths) == 1
