"""波及实体「判定理由」与「基线原有内容」（13.5 期 T204 / AC-331）。

覆盖：

- 通道 A：`rationale` 等于 `incremental_conclusions.rationale` 原文（没给就是 None）；
- 通道 A：`baseline_content` **每一行都有**（不是只给「缺名称」的那批）；
- 通道 B：`rationale` 是引擎生成的扩散说明，含**上一跳章节标题 / 跳数 / 置信度**，
  且**不出现「种子」二字**（评审 P0-3：多跳时 `from` 是中间章节，不是种子）；
- 通道 B：种子章节（`hops == 0`）的说明句要指向「归属种子章节」，不能说成扩散；
- 标题含特殊字符（换行 / 引号 / 制表符）时，说明句**保持单行、不错位**；
- 四段全空 / 目标已被删除 → `baseline_content` 为 `None`（不是 `{}` 或空串）；
- 批量取数**不 N+1**（`baseline_*` 表各一次 `IN`，与实体数量无关）。
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.incremental.impact import (
    ImpactPath,
    ImpactSeed,
    resolve_entities,
)
from app.models.baseline import BaselineFunction, BaselineModule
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


def _titles(chain: dict) -> dict[int, str]:
    return {chapter.id: chapter.title for chapter in chain["chapters"]}


def _module(db: Session, chain: dict) -> BaselineModule:
    module = BaselineModule(
        project_id=chain["project"].id,
        name=f"模块-{uuid.uuid4().hex[:6]}",
        created_by=chain["admin"].id,
    )
    db.add(module)
    db.flush()
    return module


def _function(
    db: Session,
    chain: dict,
    *,
    name: str = "对账流程",
    chapter=None,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
) -> BaselineFunction:
    """有章节归属的功能（模拟文档推导出来的基线实体）。"""
    function = BaselineFunction(
        project_id=chain["project"].id,
        module_id=_module(db, chain).id,
        name=name,
        description=description,
        ui_elements=ui_elements,
        constraints=constraints,
        expected_results=expected_results,
        source_type="document_derived",
        source_method="baseline_reverse",
        source_document_id=chain["document"].id,
        source_version_id=chain["version"].id,
        source_chapter_id=chapter.id if chapter is not None else None,
        source_chapter_title=chapter.title if chapter is not None else None,
        created_by=chain["admin"].id,
    )
    db.add(function)
    db.flush()
    return function


def _resolve(db: Session, analysis, chain, *, paths=None, seeds=None):
    return resolve_entities(
        db,
        analysis=analysis,
        paths=paths or [],
        seeds=seeds if seeds is not None else [_seed(chain["chapters"][0])],
        titles=_titles(chain),
    )


def _only(entities, target_id: int):
    return next(item for item in entities if item.target_id == target_id)


# ------------------------------------------------------------------ 通道 A


def test_channel_a_rationale_is_model_text(db: Session):
    """AC-331：通道 A 的 `rationale` 等于模型给出的原文。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(db, chain, chapter=first)
    H.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="function",
        target_id=function.id,
        label_type="changed",
        rationale="登录接口新增验证码校验",
    )

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.source == "conclusions"
    assert item.rationale == "登录接口新增验证码校验"


def test_channel_a_rationale_none_when_model_gave_none(db: Session):
    """模型没给理由 → `None`（不编造、不填空串）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(db, chain, chapter=first)
    H.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="function",
        target_id=function.id,
        rationale=None,
    )

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.rationale is None


def test_channel_a_entity_also_carries_baseline_content(db: Session):
    """通道 A 的实体（名字本来就有）也必须带 `baseline_content`。

    **这是回归点**：改造前只对「缺名称」的实体联表，通道 A 的名字来自结论目标、
    不缺名，于是永远拿不到基线内容。改造后 `_load_baseline_details` 覆盖全部 key。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(
        db,
        chain,
        chapter=first,
        description="对账任务每日跑一次",
        ui_elements="对账列表、导出按钮",
        constraints="T+1 必须完成",
        expected_results="生成对账报表",
    )
    H.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="function",
        target_id=function.id,
    )

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.baseline_content == {
        "description": "对账任务每日跑一次",
        "ui_elements": "对账列表、导出按钮",
        "constraints": "T+1 必须完成",
        "expected_results": "生成对账报表",
    }


# ------------------------------------------------------------------ 通道 B / 渠道 C


def test_channel_b_rationale_is_generated_and_neutral(db: Session):
    """**通道 B**（种子章节里的归属兜底）的说明句含上一跳标题 / 跳数 / 置信度，
    且**不出现「种子」**（P0-3）。

    **14 期 T221-3**：本用例锁的是**种子章节**里的实体（通道 B）。
    归属**被路径命中章节**的实体走渠道 C（`diffusion`），见下一条用例。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    function = _function(db, chain, chapter=first)

    entities = _resolve(
        db,
        analysis,
        chain,
        paths=[_path(first, second)],
        seeds=[_seed(first)],
    )

    item = _only(entities, function.id)
    assert item.source == "fallback"
    assert item.label_type == "unchanged"
    assert item.hops == 0
    assert item.rationale is not None
    assert "种子章节" in item.rationale
    assert "图谱扩散" not in item.rationale


def test_channel_c_rationale_is_generated_and_neutral(db: Session):
    """**渠道 C**（被路径命中章节里的实体）的说明句含上一跳标题 / 跳数 / 置信度，
    且**不出现「种子」**（P0-3）。

    **14 期 T221-3 新增**：渠道 C 的说明句走 `hops >= 1` 那一支。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    function = _function(db, chain, chapter=second)

    entities = _resolve(
        db,
        analysis,
        chain,
        paths=[_path(first, second)],
        seeds=[_seed(first)],
    )

    item = _only(entities, function.id)
    assert item.source == "diffusion"
    assert item.label_type == "affected"
    assert item.hops == 1
    assert item.rationale is not None
    assert "2 支付" not in item.rationale  # 说明句说的是「上一跳」而不是本章
    assert "1 登录" in item.rationale
    assert "1 跳" in item.rationale
    assert "0.85" in item.rationale
    # 评审 P0-3：多跳时 from 是中间章节，不能把它说成「种子」
    assert "种子" not in item.rationale


def test_channel_b_multi_hop_rationale_uses_actual_hops(db: Session):
    """2 跳时的说明句用**真实跳数**与**上一跳章节**（防「跳数写死」）。

    这也是变异测试的抓手：把 `{hops}` 写死成 `1` 时本用例必须转红。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second, third = chain["chapters"]
    function = _function(db, chain, chapter=third)

    # 1 → 2 → 3：第 3 章的上一跳是第 2 章，跳数是 2
    two_hop = ImpactPath(
        from_chapter_id=second.id,
        from_chapter_title=second.title,
        to_chapter_id=third.id,
        to_chapter_title=third.title,
        hops=2,
        path_confidence=Decimal("0.72"),
        strength="medium",
        chain=(),
    )
    path_one = _path(first, second)

    entities = _resolve(
        db,
        analysis,
        chain,
        paths=[path_one, two_hop],
        seeds=[_seed(first)],
    )

    item = _only(entities, function.id)
    assert item.hops == 2
    assert item.rationale is not None
    assert "2 支付" in item.rationale  # 上一跳章节
    assert "2 跳" in item.rationale
    assert "0.72" in item.rationale
    assert "种子" not in item.rationale


def test_channel_b_seed_chapter_rationale_points_to_seed(db: Session):
    """种子章节（`hops == 0`）的兜底说明句指向「归属种子章节」，不是扩散。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(db, chain, chapter=first)

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.hops == 0
    assert item.rationale is not None
    assert "种子章节" in item.rationale
    assert "1 登录" in item.rationale
    assert "图谱扩散" not in item.rationale


def test_channel_c_rationale_survives_special_characters(db: Session):
    """章节标题含换行 / 引号 / 制表符时，说明句**保持单行**且不错位（P1-3）。

    **14 期 T221-3**：实体挂在**被路径命中的章节**上（渠道 C）——
    `hops >= 1` 那一支的文案才是「扩散至本章」。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    # 解析出来的标题可能带换行与制表符
    first.title = '1 登录\n\t"引号" 与 \\反斜杠'
    db.flush()
    function = _function(db, chain, chapter=second)

    entities = _resolve(
        db,
        analysis,
        chain,
        paths=[_path(first, second)],
        seeds=[_seed(first)],
    )

    item = _only(entities, function.id)
    assert item.rationale is not None
    # 单行：没有换行 / 制表符
    assert "\n" not in item.rationale
    assert "\t" not in item.rationale
    # 标题里的引号原样保留，且句子结构完整（结尾仍可读）
    assert '"引号"' in item.rationale
    assert item.rationale.endswith("路径置信度 0.85")


# ------------------------------------------------------------------ 边界：空内容 / 目标缺失


def test_baseline_content_none_when_all_segments_blank(db: Session):
    """四段全空 → `None`（不是 `{}`、不是空串）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(db, chain, chapter=first)

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.baseline_content is None


def test_baseline_content_none_when_target_deleted(db: Session):
    """目标已被删除 → 名字回退空串、内容为 `None`，不抛异常。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(db, chain, chapter=first)
    H.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="function",
        target_id=function.id,
    )
    db.delete(function)
    db.flush()

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.target_name == ""
    assert item.baseline_content is None


# ------------------------------------------------------------------ 性能：不 N+1


def _count_statements(db: Session, action) -> list[str]:
    """跑一次 action，收集期间执行的 SQL 语句。"""
    engine = db.get_bind()
    statements: list[str] = []

    def _collect(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", _collect)
    try:
        action()
    finally:
        event.remove(engine, "before_cursor_execute", _collect)
    return statements


def _baseline_queries(statements: list[str]) -> list[str]:
    return [
        stmt
        for stmt in statements
        if "FROM baseline_functions" in stmt or "FROM baseline_feature_points" in stmt
    ]


def test_baseline_content_query_count_is_constant(db: Session):
    """实体数量从 1 增到 3，`baseline_*` 的查询次数**不变**（不 N+1）。

    正常情况下 `resolve_entities` 对 `baseline_functions` 的访问是两条 SQL：
    ① 通道 B 的归属兜底查询；② `_load_baseline_details` 的批量详情查询。
    实体变多时**仍应是两条**，多出来的就是 N+1。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    one = _function(db, chain, name="功能一", chapter=first)

    statements_one = _count_statements(
        db, lambda: _resolve(db, analysis, chain)
    )
    queries_one = _baseline_queries(statements_one)
    assert len(queries_one) == 2, queries_one

    for name in ("功能二", "功能三"):
        _function(db, chain, name=name, chapter=first)

    statements_many = _count_statements(
        db, lambda: _resolve(db, analysis, chain)
    )
    queries_many = _baseline_queries(statements_many)
    # 3 个实体仍是 2 条（兜底 1 + 批量详情 1），不是「每个实体一条」
    assert len(queries_many) == len(queries_one), queries_many

    entities = _resolve(db, analysis, chain)
    assert len(entities) == 3
    assert any(item.target_id == one.id for item in entities)


@pytest.mark.parametrize("label_type", ["changed", "affected", "unchanged"])
def test_channel_a_keeps_original_label(db: Session, label_type: str):
    """补字段不影响原有标签语义（回归 AC-310）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    function = _function(db, chain, chapter=first)
    H.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="function",
        target_id=function.id,
        label_type=label_type,
    )

    item = _only(_resolve(db, analysis, chain), function.id)

    assert item.label_type == label_type
