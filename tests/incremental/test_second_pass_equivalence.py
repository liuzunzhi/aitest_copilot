"""第二遍改接统一图遍历引擎的**行为等价**断言（14 期 T219 · AC-349）。

**这个文件在做什么**

改接前 `propagate_impacts` 是一段**逐边循环**：
「对每条 `from → to` 边，若 `from` 有 `changed` / `affected` 结论，
则 `to` 章节里的实体全部进冲突队列」。
改接后它走统一引擎 `graph_walk.walk`（BFS + 断环 + 跳数限制）。

「行为等价」的判据**不是**内部结构（原来没有 `paths`，
现在有了），而是**对外可观测的结果**：

| 比对对象 | 判据 |
|---|---|
| `possible_impact` | 条数、实体集合、标签、冲突原因逐条一致 |
| `decisions` | 目标集合与裁决内容一致 |
| `propagated_count` | 计数一致 |

**怎么保证「旧行为」不会跟着代码一起变**

本文件里保留一份**旧算法的逐字副本** `_legacy_propagate` 当判据（oracle）。
它不参与生产代码，只在这里跑一遍，然后和新实现逐项比对。
新实现改错了 → 比对失败；新实现改对了 → 两边一致。

**为什么要留这份副本**

如果只写「新实现自己的断言」，改接前后都能通过——
那种测试守不住任何东西。有了 oracle，改接就是一次**可证伪**的替换。

**跳数固定 1 跳**（spec §3.10）：
第二遍**不读** `incremental.diffusion.max_hops`——
运营把全局跳数调成 2，第二遍的语义不能被悄悄改掉。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.common.settings import set_setting
from app.incremental.diffusion_config import KEY_MAX_HOPS
from app.incremental.second_pass import (
    PendingConflict,
    build_point_index,
    propagate_impacts,
    run_point_pass,
    target_name,
)
from app.llm.mock import MockProvider
from app.models.chapter_link import DocumentChapterLink
from tests.incremental import helpers


# **oracle 的自包含常量**（刻意不复用 `second_pass` 的私有常量）：
# 判据必须**不随被改接的代码一起变**——否则「改接前后一致」就变成恒为真的假用例。
_LEGACY_STRONG_LABELS = ("changed", "affected")


# ------------------------------------------------------------ 造数


def _link(
    db: Session,
    chain: dict,
    from_chapter,
    to_chapter,
    *,
    link_type: str = "references",
    status: str = "approved",
) -> None:
    db.add(
        DocumentChapterLink(
            version_id=chain["version"].id,
            from_chapter_id=from_chapter.id,
            to_chapter_id=to_chapter.id,
            link_type=link_type,
            confidence=Decimal("0.80"),
            source="rule",
            status=status,
            created_by=chain["admin"].id,
        )
    )
    db.flush()


def _build(
    db: Session,
    *,
    chapter_count: int,
    conclusions: list[tuple[int, int, str]],
    links: list[tuple[int, int]],
):
    """造一条「章节 + 功能点 + 结论 + 引用边」的链路。

    `conclusions` 每项 `(章节下标, 目标下标, 标签)`；
    `links` 每项 `(源章节下标, 目标章节下标)`。
    """
    chain = helpers.build_chain(
        db,
        chapters=[(f"{i + 1} 章", f"第 {i + 1} 章正文") for i in range(chapter_count)],
        with_function=False,
    )
    points = []
    for i in range(chapter_count):
        points.append(
            helpers.make_function(
                db,
                chain["project"],
                chain["admin"],
                module_name=f"模块{i + 1}",
                function_name=f"功能{i + 1}",
                point_name=f"点{i + 1}",
            )["point"]
        )
    analysis = helpers.make_analysis(db, chain)
    for chapter_idx, target_idx, label in conclusions:
        helpers.make_conclusion(
            db,
            analysis,
            chapter_id=chain["chapters"][chapter_idx].id,
            target_type="feature_point",
            target_id=points[target_idx].id,
            label_type=label,
        )
    for from_idx, to_idx in links:
        _link(db, chain, chain["chapters"][from_idx], chain["chapters"][to_idx])
    db.flush()
    return chain, analysis, points


def _run(db: Session, chain: dict, analysis):
    """跑一遍「建索引 → 按点分治 → 传播」，返回结果。"""
    index = build_point_index(db, analysis)
    result = run_point_pass(
        db,
        analysis=analysis,
        provider=MockProvider(),
        template=helpers.second_pass_template(db),
        index=index,
    )
    propagate_impacts(index, result)
    return index, result


# ------------------------------------------------------------ 判据（oracle）


def _legacy_targets_of_chapter(index, chapter_id: int) -> list[tuple[str, int]]:
    """**oracle 自包含**的「章节 → 直接命中的目标」。

    刻意不复用 `second_pass._targets_of_chapter`——
    那是**被改接的代码**，判据跟着它一起变就没有意义了。
    """
    return [
        key
        for key, items in index.conclusions.items()
        if any(item.chapter_id == chapter_id for item in items)
    ]


def _legacy_propagate(index, result):
    """**改接前的逐字副本**（旧 `propagate_impacts` 的算法）。

    只在本文件里跑，当作「旧行为」的判据。
    生产代码里**不再有**这份实现。
    """
    strong_targets: dict[int, set[tuple[str, int]]] = {}
    for chapter_id in index.chapter_links:
        for key in _legacy_targets_of_chapter(index, chapter_id):
            labels = {
                item.label_type
                for item in index.conclusions[key]
                if item.chapter_id == chapter_id
                and item.label_type in _LEGACY_STRONG_LABELS
            }
            if labels:
                strong_targets.setdefault(chapter_id, set()).add(key)

    decisions_by_target = {
        (item.target_type, item.target_id): item for item in result.decisions
    }
    conflicts_by_target: dict[tuple[str, int], PendingConflict] = {
        (item.target_type, item.target_id): item
        for item in result.conflicts
        if item.target_id is not None
    }

    propagated: list[tuple[str, int]] = []
    for from_chapter_id, to_chapter_ids in index.chapter_links.items():
        sources = strong_targets.get(from_chapter_id)
        if not sources:
            continue
        for to_chapter_id in to_chapter_ids:
            for key in _legacy_targets_of_chapter(index, to_chapter_id):
                if key in sources:
                    continue
                if key not in propagated:
                    propagated.append(key)

                candidates: list[dict] = [
                    {
                        "label_type": "affected",
                        "confidence": None,
                        "rationale": f"章节 {from_chapter_id} 变更可能连带影响",
                        "source": f"chapter:{from_chapter_id}",
                    }
                ]
                decision = decisions_by_target.get(key)
                if decision is not None:
                    result.decisions.remove(decision)
                    decisions_by_target.pop(key, None)
                    candidates.append(
                        {
                            "label_type": decision.decision,
                            "confidence": (
                                float(decision.confidence)
                                if decision.confidence is not None
                                else None
                            ),
                            "rationale": decision.rationale,
                            "source": "point_pass",
                        }
                    )
                conflict = conflicts_by_target.get(key)
                if conflict is None:
                    conflict = PendingConflict(
                        target_type=key[0],
                        target_id=key[1],
                        target_name=target_name(index, key[0], key[1]),
                        conflict_type="possible_impact",
                        candidates=[],
                    )
                    conflicts_by_target[key] = conflict
                    result.conflicts.append(conflict)
                else:
                    conflict.candidates = _merge(conflict.candidates, candidates)

    result.propagated_count = len(propagated)
    return result


def _merge(existing: list[dict], extra: list[dict]) -> list[dict]:
    def _key(candidate: dict) -> tuple[str, str, str]:
        return (
            str(candidate.get("label_type")),
            str(candidate.get("source")),
            str(candidate.get("rationale")),
        )

    seen = {_key(item) for item in existing}
    merged = list(existing)
    for candidate in extra:
        key = _key(candidate)
        if key in seen:
            continue
        seen.add(key)
        merged.append(candidate)
    return merged


def _snapshot(result) -> list[tuple]:
    """结果的**可比快照**（冲突 + 裁决 + 计数）。"""
    conflicts = [
        (
            item.target_type,
            item.target_id,
            item.conflict_type,
            tuple(
                (c["label_type"], c["source"], c["rationale"]) for c in item.candidates
            ),
        )
        for item in result.conflicts
    ]
    decisions = [
        (item.target_type, item.target_id, item.decision, item.rationale)
        for item in result.decisions
    ]
    return sorted(conflicts) + sorted(decisions) + [("count", result.propagated_count)]


# ------------------------------------------------------------ 用例

_SCENARIOS = {
    # 基础：一跳
    "single_hop": {
        "chapter_count": 2,
        "conclusions": [(0, 0, "changed"), (1, 1, "unchanged")],
        "links": [(0, 1)],
    },
    # 链式：A → B → C，只走一跳，C 不该被波及
    "chain_one_hop": {
        "chapter_count": 3,
        "conclusions": [(0, 0, "changed"), (1, 1, "unchanged"), (2, 2, "unchanged")],
        "links": [(0, 1), (1, 2)],
    },
    # **目标章节自己也是强章节**（A→B，B 也有 changed/affected 结论）
    # —— 这一条是 `global_visited` 会跑偏的地方：B 既是源又是目标，
    # 默认的全局访问集合会把 A→B 这条边剪掉。
    "target_is_also_strong": {
        "chapter_count": 3,
        "conclusions": [(0, 0, "changed"), (1, 1, "affected"), (2, 2, "unchanged")],
        "links": [(0, 1), (1, 2)],
    },
    # 菱形：A→B、A→C、B→D、C→D
    "diamond": {
        "chapter_count": 4,
        "conclusions": [
            (0, 0, "changed"),
            (1, 1, "unchanged"),
            (2, 2, "unchanged"),
            (3, 3, "unchanged"),
        ],
        "links": [(0, 1), (0, 2), (1, 3), (2, 3)],
    },
    # 两个源指向同一个目标
    "two_sources_one_target": {
        "chapter_count": 3,
        "conclusions": [(0, 0, "changed"), (1, 1, "changed"), (2, 2, "unchanged")],
        "links": [(0, 2), (1, 2)],
    },
    # 源章节没有强结论 → 不传播
    "weak_source": {
        "chapter_count": 2,
        "conclusions": [(0, 0, "unchanged"), (1, 1, "unchanged")],
        "links": [(0, 1)],
    },
    # 实体型边不参与章节图
    "entity_edge_only": {
        "chapter_count": 2,
        "conclusions": [(0, 0, "changed"), (1, 1, "unchanged")],
        "links": [],
    },
}


@pytest.mark.parametrize("name", sorted(_SCENARIOS))
def test_ac_349_new_engine_matches_legacy(db: Session, name: str):
    """**改接前后逐项一致**（AC-349）。

    同一份数据跑两遍：新实现一份，旧算法副本一份，
    比对「冲突 + 裁决 + 传播计数」的完整快照。
    """
    spec = _SCENARIOS[name]
    chain, analysis, _points = _build(db, **spec)

    _index, new_result = _run(db, chain, analysis)
    new_snapshot = _snapshot(new_result)

    # 旧算法要在**一份全新的结果**上跑（它会就地改写 decisions / conflicts）
    _index2, legacy_result = _run(db, chain, analysis)
    _legacy_propagate(_index2, legacy_result)
    legacy_snapshot = _snapshot(legacy_result)

    assert new_snapshot == legacy_snapshot


@pytest.mark.parametrize("name", sorted(_SCENARIOS))
def test_ac_349_scenarios_are_not_vacuous(db: Session, name: str):
    """**场景必须真的产出传播结果**——否则上面的比对是「空对空」。

    一条用例如果两边都是空的，比对必然通过，等于什么都没守。
    所以每个场景都要断言「确实有 `possible_impact` 产生」
    （`weak_source` / `entity_edge_only` 除外——它们**应该**不传播）。
    """
    spec = _SCENARIOS[name]
    chain, analysis, _points = _build(db, **spec)

    _index, result = _run(db, chain, analysis)

    impacts = [
        item for item in result.conflicts if item.conflict_type == "possible_impact"
    ]
    if name in ("weak_source", "entity_edge_only"):
        # 这两个场景的**要点就是「不传播」**
        assert impacts == []
        assert result.propagated_count == 0
    else:
        assert impacts, f"场景 {name} 没有产生 possible_impact —— 比对会变成空对空"
        assert result.propagated_count >= 1


def test_ac_349_propagated_count_matches_legacy(db: Session):
    """`propagated_count` 与旧实现一致（单独断言，便于定位）。"""
    chain, analysis, _points = _build(
        db,
        chapter_count=3,
        conclusions=[(0, 0, "changed"), (1, 1, "affected"), (2, 2, "unchanged")],
        links=[(0, 1), (1, 2)],
    )

    _index, new_result = _run(db, chain, analysis)
    _index2, legacy_result = _run(db, chain, analysis)
    _legacy_propagate(_index2, legacy_result)

    assert new_result.propagated_count == legacy_result.propagated_count


def test_ac_349_walk_config_is_hardcoded_one_hop(db: Session, monkeypatch):
    """**直接断言传给 `walk` 的配置**：`max_hops=1` + `path_visited`。

    **为什么不靠「结果不变」来守**（本用例是变测逼出来的）：
    传播要求**源章节必须是强章节**（有 `changed` / `affected` 结论），
    所以第二跳的起点天然是弱章节 → 被 `if not sources: continue` 跳过。
    结果是 `max_hops` 取 1~5 对最终结果**没有任何影响**——
    把 `max_hops=1` 改成 `2` 变测全绿，靠结果断言根本守不住。

    而 spec §3.10 要守的是**意图**：这里必须写死 1，不能读全局配置。
    所以只能直接断言调用参数。
    """
    from app.incremental import second_pass as module

    captured: dict = {}
    real_walk = module.walk

    def _spy(adjacency, seeds, config):
        captured["config"] = config
        return real_walk(adjacency, seeds, config)

    monkeypatch.setattr(module, "walk", _spy)

    # 故意把全局配置调成 5，证明第二遍不读它
    set_setting(db, KEY_MAX_HOPS, 5)

    chain, analysis, _points = _build(
        db,
        chapter_count=2,
        conclusions=[(0, 0, "changed"), (1, 1, "unchanged")],
        links=[(0, 1)],
    )
    _run(db, chain, analysis)

    assert "config" in captured, "`walk` 没有被调用——传播链路断了？"
    config = captured["config"]
    assert config.max_hops == 1, "第二遍必须写死 1 跳，不读全局配置"
    assert config.cycle_policy == "path_visited", (
        "第二遍必须用 path_visited——否则「B 既是源又是目标」时会被剪枝"
    )


def test_ac_349_second_pass_ignores_global_max_hops(db: Session):
    """**全局 `max_hops` 调大不影响第二遍结果**（spec §3.10 的端到端面）。

    **这条是端到端快照断言**，与上面的配置断言互补：
    上面守「传进去的是 1」，这里守「结果不随全局配置漂移」。
    """
    chain, analysis, _points = _build(
        db,
        chapter_count=3,
        conclusions=[(0, 0, "changed"), (1, 1, "unchanged"), (2, 2, "unchanged")],
        links=[(0, 1), (1, 2)],
    )

    _index, before = _run(db, chain, analysis)
    before_snapshot = _snapshot(before)

    set_setting(db, KEY_MAX_HOPS, 2)

    _index2, after = _run(db, chain, analysis)
    after_snapshot = _snapshot(after)

    assert after_snapshot == before_snapshot


def test_ac_349_second_pass_never_reaches_second_hop(db: Session):
    """第二遍**永远只走一跳**：C1 → C2 → C3 时 C3 不被波及。"""
    chain, analysis, points = _build(
        db,
        chapter_count=3,
        conclusions=[(0, 0, "changed"), (1, 1, "unchanged"), (2, 2, "unchanged")],
        links=[(0, 1), (1, 2)],
    )

    _index, result = _run(db, chain, analysis)

    impacted = {item.target_id for item in result.conflicts}
    assert points[1].id in impacted
    assert points[2].id not in impacted
    assert result.propagated_count == 1


def test_ac_349_conflict_and_possible_impact_merge_unchanged(db: Session):
    """同目标既有 `conflict` 又有 `possible_impact` → 仍合并为一条 `conflict`。"""
    chain = helpers.build_chain(
        db,
        chapters=[("1 下单", "下单改动"), ("2 退款", "退款说明"), ("3 售后", "售后补充")],
        with_function=False,
    )
    first, second, third = chain["chapters"]
    order = helpers.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    refund = helpers.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="售后模块",
        function_name="退款",
        point_name="退款审核",
    )
    analysis = helpers.make_analysis(db, chain)
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="feature_point",
        target_id=order["point"].id,
        label_type="changed",
    )
    # 同一目标在两章标签不一致 → 2b-2 直接产 conflict
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=second.id,
        target_type="feature_point",
        target_id=refund["point"].id,
        label_type="changed",
    )
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=third.id,
        target_type="feature_point",
        target_id=refund["point"].id,
        label_type="unchanged",
    )
    _link(db, chain, first, second)
    db.flush()

    _index, result = _run(db, chain, analysis)

    merged = [item for item in result.conflicts if item.target_id == refund["point"].id]
    assert len(merged) == 1
    assert merged[0].conflict_type == "conflict"
    labels = {candidate["label_type"] for candidate in merged[0].candidates}
    assert {"changed", "unchanged"} <= labels
    assert "affected" in labels


def test_ac_349_depends_on_edge_propagates(db: Session):
    """**`depends_on` 边也参与传播**（不只是 `references`）。

    这条用例是**变测逼出来的**：此前所有场景都用 `references` 边，
    把 `DiffusionConfig` 的 `edge_types` 收窄成只认 `references`
    竟能全绿——说明覆盖有洞。`depends_on` 是扩散配置里的另一种边，
    必须真的被走到。
    """
    chain = helpers.build_chain(
        db, chapters=[("1 下单", "下单改动"), ("2 退款", "退款说明")], with_function=False
    )
    first, second = chain["chapters"]
    order = helpers.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    refund = helpers.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="售后模块",
        function_name="退款",
        point_name="退款审核",
    )
    analysis = helpers.make_analysis(db, chain)
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="feature_point",
        target_id=order["point"].id,
        label_type="changed",
    )
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=second.id,
        target_type="feature_point",
        target_id=refund["point"].id,
        label_type="unchanged",
    )
    _link(db, chain, first, second, link_type="depends_on")
    db.flush()

    index, result = _run(db, chain, analysis)

    # 索引层能看到这条边
    assert index.chapter_links == {first.id: [second.id]}
    # 传播真的发生
    assert result.propagated_count == 1
    impact = [item for item in result.conflicts if item.target_id == refund["point"].id]
    assert len(impact) == 1
    assert impact[0].conflict_type == "possible_impact"


def test_ac_349_pending_edge_does_not_propagate(db: Session):
    """`pending` 的边**不参与传播**（只有 `approved` 的边算事实）。"""
    chain = helpers.build_chain(
        db, chapters=[("1 下单", "下单改动"), ("2 退款", "退款说明")], with_function=False
    )
    first, second = chain["chapters"]
    order = helpers.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    refund = helpers.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="售后模块",
        function_name="退款",
        point_name="退款审核",
    )
    analysis = helpers.make_analysis(db, chain)
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=first.id,
        target_type="feature_point",
        target_id=order["point"].id,
        label_type="changed",
    )
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=second.id,
        target_type="feature_point",
        target_id=refund["point"].id,
        label_type="unchanged",
    )
    _link(db, chain, first, second, status="pending")
    db.flush()

    _index, result = _run(db, chain, analysis)

    assert result.propagated_count == 0
    assert [item for item in result.conflicts if item.conflict_type == "possible_impact"] == []
    assert ("feature_point", refund["point"].id) in {
        (item.target_type, item.target_id) for item in result.decisions
    }


def test_ac_349_propagate_is_idempotent(db: Session):
    """同一份结果重复传播不会产生重复冲突（改接后仍成立）。"""
    chain, analysis, _points = _build(
        db,
        chapter_count=2,
        conclusions=[(0, 0, "changed"), (1, 1, "unchanged")],
        links=[(0, 1)],
    )

    index, result = _run(db, chain, analysis)
    count = len(result.conflicts)
    propagate_impacts(index, result)

    assert len(result.conflicts) == count
    assert result.propagated_count == 1


def test_ac_349_empty_index_is_noop(db: Session):
    """没有结论也没有引用边时，传播不产生任何冲突。"""
    chain = helpers.build_chain(
        db, chapters=[("1 下单", "下单改动")], with_function=False
    )
    analysis = helpers.make_analysis(db, chain)

    _index, result = _run(db, chain, analysis)

    assert result.point_count == 0
    assert result.conflicts == []
    assert result.propagated_count == 0


def test_ac_349_chapter_links_field_kept(db: Session):
    """`PointIndex.chapter_links` **保留**（由邻接表派生）。

    这个字段被 `_chapter_pairs`（第二遍 prompt 的作用域章节）依赖，
    也是既有 3 处断言的对象——T220 才删。
    """
    chain, analysis, _points = _build(
        db,
        chapter_count=2,
        conclusions=[(0, 0, "changed"), (1, 1, "unchanged")],
        links=[(0, 1)],
    )

    index = build_point_index(db, analysis)

    assert index.chapter_links == {chain["chapters"][0].id: [chain["chapters"][1].id]}
