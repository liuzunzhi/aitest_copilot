"""统一图遍历引擎与配置兜底（14 期 T218 · AC-347 / AC-348）。

| AC | 内容 |
|---|---|
| AC-347 | 统一引擎语义：环路切断、孤立节点无路径、`NULL` 置信度按 1.0 连乘、跳数边界、`min_path_confidence` 生效 |
| AC-348 | 配置兜底：`system_settings` 缺失或 JSON 非法 → 回落默认 + warning，**分析不失败** |

**为什么这些用例值得单独写**

改造前有**两份**遍历逻辑（`second_pass.py` 的单层循环 / `impact.py` 的 BFS），
语义还不一样。本引擎要把两份收成一份，所以它的行为必须**先被钉死**——
T219 / T220 改接时才能断言「改接前后结果一致」。

**引擎是纯函数**：不连库、不写库。所以本文件里绝大多数用例
连 `db` 夹具都不需要，跑得快、失败信息直指逻辑。
只有「配置读取」那几条需要真连库（要往 `system_settings` 里写脏数据）。
"""

from __future__ import annotations

import logging
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.common.graph_snapshot import SnapshotEdge
from app.common.settings import set_setting
from app.incremental.diffusion_config import (
    DEFAULT_CYCLE_POLICY,
    DEFAULT_EDGE_TYPES,
    DEFAULT_MAX_HOPS,
    KEY_CYCLE_POLICY,
    KEY_EDGE_TYPES,
    KEY_INCLUDE_HISTORY,
    KEY_MAX_HOPS,
    KEY_MIN_PATH_CONFIDENCE,
    DiffusionConfig,
    load_diffusion_config,
)
from app.incremental.graph_walk import (
    WalkEdge,
    WalkPath,
    WalkSeed,
    build_adjacency,
    walk,
)


def _edge(
    from_id: int,
    to_id: int | None,
    *,
    link_type: str = "references",
    confidence: Decimal | None = None,
    source: str = "manual",
) -> SnapshotEdge:
    """构造一条 `SnapshotEdge`（不落库）。"""
    return SnapshotEdge(
        from_chapter_id=from_id,
        to_chapter_id=to_id,
        entity=None if to_id is not None else "某实体",
        link_type=link_type,
        confidence=confidence,
        source=source,
    )


def _seed(chapter_id: int) -> WalkSeed:
    return WalkSeed(chapter_id=chapter_id, chapter_title=f"章节{chapter_id}")


# ------------------------------------------------------------ AC-347 引擎语义


def test_ac_347_cycle_is_cut_and_counted():
    """**A→B→C→A 的环被切断**，且 `cycle_cut_count >= 1`。

    种子是 A。走到 C 时，C 的出边指回 A——A 就在当前路径上，
    走回去就成环了，所以这条边必须被切断（不展开）。
    """
    edges = [
        _edge(1, 2),
        _edge(2, 3),
        _edge(3, 1),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    # 环被切断：A 的出边不会无限展开
    assert result.cycle_cut_count >= 1
    # A→B、A→C 都走到了，但 B→C / C→A 之外没有再往回走
    targets = {path.to_chapter_id for path in result.paths}
    assert 2 in targets
    assert 3 in targets
    # 目标章节不会超过 3 个（没有无限扩散）
    assert len(result.visited) <= 4


def test_ac_347_cycle_does_not_loop_forever():
    """环存在时**遍历一定终止**（不会无限递归）。

    这是「不无限递归」的关键：一条 A→B→A 的自环链
    在 BFS 里必须被切断，否则永远出不来。
    """
    edges = [_edge(1, 2), _edge(2, 1)]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    assert result.cycle_cut_count == 1
    assert [path.to_chapter_id for path in result.paths] == [2]


def test_ac_347_isolated_node_produces_no_path():
    """**孤立节点不出路径**。

    D 没有任何出边也没有入边，以它为种子时一条路径都产不出来，
    且它应该出现在 `unreachable_seeds` 里。
    """
    edges = [_edge(1, 2)]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(9)], DiffusionConfig())

    assert result.paths == ()
    assert result.unreachable_seeds == (9,)
    # 种子本身算「已访问」，但没有别的章节
    assert result.visited == frozenset({9})


def test_ac_347_null_confidence_multiplies_as_one():
    """**`confidence=NULL` 的边按 1.0 参与连乘**。

    人工补链不填置信度，按 0 算等于「人工边不参与判定」，
    整条路径归零——与「人工边天然已生效」的语义冲突。
    """
    edges = [
        _edge(1, 2, confidence=None),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    # 1.0 × 0.5 = 0.5（NULL 不拉低置信度）
    assert path_to_3.path_confidence == Decimal("0.5")
    assert path_to_3.hops == 2


def test_ac_347_null_confidence_as_is_configurable():
    """`null_confidence_as` 可配置——设成 0 时 NULL 边让路径归零。"""
    edges = [_edge(1, 2, confidence=None)]
    config = DiffusionConfig(null_confidence_as=Decimal("0"))
    adjacency = build_adjacency(edges, config)

    result = walk(adjacency, [_seed(1)], config)

    assert result.paths[0].path_confidence == Decimal("0")


def test_ac_347_fourth_hop_is_unreachable():
    """**第 4 跳不可达**（`max_hops=3` 时只走到第 3 跳）。

    链式图 A→B→C→D→E：`max_hops=3` 时 E（第 4 跳）不可达。
    """
    edges = [
        _edge(1, 2),
        _edge(2, 3),
        _edge(3, 4),
        _edge(4, 5),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig(max_hops=3))

    result = walk(adjacency, [_seed(1)], DiffusionConfig(max_hops=3))

    targets = {path.to_chapter_id for path in result.paths}
    assert 2 in targets
    assert 3 in targets
    assert 4 in targets
    assert 5 not in targets, "第 4 跳不可达"
    assert max(path.hops for path in result.paths) == 3


def test_ac_347_max_hops_is_clamped():
    """`max_hops` 越界被**钳制**（不报错）。

    上限 5、下限 1。传 99 → 5；传 0 → 1。
    """
    edges = [_edge(1, 2)]
    adjacency = build_adjacency(edges, DiffusionConfig())

    high = walk(adjacency, [_seed(1)], DiffusionConfig(max_hops=99))
    low = walk(adjacency, [_seed(1)], DiffusionConfig(max_hops=0))

    assert high.paths[0].hops == 1
    assert low.paths[0].hops == 1


def test_ac_347_min_path_confidence_filters_paths():
    """**`min_path_confidence` 生效**：低于阈值的路径被丢弃。

    阈值只过滤**产出**，不参与剪枝——否则「第一条路径置信度低、
    第二条高」的目标会彻底失联（全局访问下第二条根本走不到）。
    """
    edges = [
        _edge(1, 2, confidence=Decimal("0.3")),
        _edge(1, 3, confidence=Decimal("0.9")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(
        adjacency,
        [_seed(1)],
        DiffusionConfig(min_path_confidence=Decimal("0.5")),
    )

    targets = {path.to_chapter_id for path in result.paths}
    assert 3 in targets, "0.9 的路径应保留"
    assert 2 not in targets, "0.3 的路径应被阈值丢弃"


def test_ac_347_min_path_confidence_none_keeps_all():
    """阈值 `None` = 不限（全部路径保留）。"""
    edges = [_edge(1, 2, confidence=Decimal("0.01"))]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(
        adjacency,
        [_seed(1)],
        DiffusionConfig(min_path_confidence=None),
    )

    assert len(result.paths) == 1


def test_ac_347_confidence_is_multiplied_not_summed():
    """路径置信度是**连乘**（不是相加）。

    0.8 × 0.5 = 0.40。若误改成相加会得到 1.3（>1），
    那会让「置信度」失去意义。
    """
    edges = [
        _edge(1, 2, confidence=Decimal("0.8")),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    assert path_to_3.path_confidence == Decimal("0.40")


def test_ac_347_strength_thresholds():
    """强度分档：≥0.80 强 / ≥0.50 中 / 其余弱（边界含端点）。"""
    edges = [
        _edge(1, 2, confidence=Decimal("0.80")),
        _edge(1, 3, confidence=Decimal("0.50")),
        _edge(1, 4, confidence=Decimal("0.49")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    strengths = {path.to_chapter_id: path.strength for path in result.paths}
    assert strengths[2] == "strong"
    assert strengths[3] == "medium"
    assert strengths[4] == "weak"


def test_ac_347_only_configured_edge_types_travel():
    """**只有配置里的边类型能传导**（`mentions_entity` 永不参与章节图）。

    `mentions_entity` 指向的是**实体**而不是章节，不是章节图的边。
    """
    edges = [
        _edge(1, 2, link_type="references"),
        _edge(1, 3, link_type="mentions_entity"),
        _edge(1, 4, link_type="depends_on"),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    targets = {path.to_chapter_id for path in result.paths}
    assert 2 in targets
    assert 4 in targets
    assert 3 not in targets


def test_ac_347_edge_type_filter_follows_config():
    """边类型过滤**跟着配置走**——改配置就改行为（不必改代码发版）。

    把 `references` 从配置里去掉，它就不再传导。
    """
    edges = [
        _edge(1, 2, link_type="references"),
        _edge(1, 3, link_type="depends_on"),
    ]
    config = DiffusionConfig(edge_types=("depends_on",))
    adjacency = build_adjacency(edges, config)

    result = walk(adjacency, [_seed(1)], config)

    targets = {path.to_chapter_id for path in result.paths}
    assert 3 in targets
    assert 2 not in targets


def test_ac_347_entity_target_edges_are_skipped():
    """`to_chapter_id IS NULL` 的边**不进邻接表**（实体型边不是章节边）。"""
    edges = [
        _edge(1, None, link_type="mentions_entity"),
        _edge(1, 2),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    assert {path.to_chapter_id for path in result.paths} == {2}


def test_ac_347_same_endpoints_keep_highest_confidence_path():
    """同起点同终点的多条路径**保留置信度最高**的那条。"""
    edges = [
        _edge(1, 2, confidence=Decimal("0.3")),
        _edge(1, 2, link_type="depends_on", confidence=Decimal("0.9")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    paths_to_2 = [p for p in result.paths if p.to_chapter_id == 2]
    assert len(paths_to_2) == 1
    assert paths_to_2[0].path_confidence == Decimal("0.9")


def test_ac_347_paths_are_sorted_by_hops_then_ids():
    """路径排序：`(hops, to_chapter_id, from_chapter_id)`。"""
    edges = [
        _edge(1, 5),
        _edge(1, 3),
        _edge(3, 4),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    keys = [(p.hops, p.to_chapter_id, p.from_chapter_id) for p in result.paths]
    assert keys == sorted(keys)


def test_ac_347_path_visited_policy_allows_shared_targets():
    """`path_visited` 策略下**不同种子可以走到同一节点**。

    `global_visited` 下第二个种子会被第一个种子的访问记录挡住。
    """
    edges = [
        _edge(1, 3),
        _edge(2, 3),
    ]
    config = DiffusionConfig(cycle_policy="path_visited")
    adjacency = build_adjacency(edges, config)

    result = walk(adjacency, [_seed(1), _seed(2)], config)

    paths_to_3 = [p for p in result.paths if p.to_chapter_id == 3]
    assert len(paths_to_3) == 2
    assert {p.from_chapter_id for p in paths_to_3} == {1, 2}


def test_ac_347_global_visited_policy_is_default():
    """默认策略是 `global_visited`（= 13 期旧行为）。

    `global_visited` 下第二个种子走不到已被访问的节点。
    """
    edges = [
        _edge(1, 3),
        _edge(2, 3),
    ]
    config = DiffusionConfig()
    adjacency = build_adjacency(edges, config)

    result = walk(adjacency, [_seed(1), _seed(2)], config)

    paths_to_3 = [p for p in result.paths if p.to_chapter_id == 3]
    assert len(paths_to_3) == 1
    assert paths_to_3[0].from_chapter_id == 1


def test_ac_347_diamond_graph_is_not_counted_as_cycle():
    """**菱形图不算环**（A→B、A→C、B→D、C→D）。

    D 被两条路径命中只是「被别人先到过」的剪枝，不是环——
    否则断环计数会被大量误报。
    """
    edges = [
        _edge(1, 2),
        _edge(1, 3),
        _edge(2, 4),
        _edge(3, 4),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    assert result.cycle_cut_count == 0


def test_ac_347_no_seeds_produces_empty_result():
    """没有种子 → 空结果（不抛异常）。"""
    adjacency = build_adjacency([_edge(1, 2)], DiffusionConfig())

    result = walk(adjacency, [], DiffusionConfig())

    assert result.paths == ()
    assert result.unreachable_seeds == ()
    assert result.cycle_cut_count == 0


def test_ac_347_empty_graph_produces_empty_result():
    """空图 → 空结果。"""
    adjacency = build_adjacency([], DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    assert result.paths == ()
    assert result.visited == frozenset({1})


def test_ac_347_result_is_immutable():
    """返回值是**不可变**的（`frozen=True`）。

    引擎是纯函数，返回值被调用方改了就等于改了「事实」。
    """
    with pytest.raises(Exception):
        result = walk({}, [_seed(1)], DiffusionConfig())
        result.paths = ()  # type: ignore[misc]


def test_ac_347_walk_edge_confidence_is_always_decimal():
    """建邻接表后 `WalkEdge.confidence` **一定是 `Decimal`**（不再有 `None`）。"""
    edges = [_edge(1, 2, confidence=None)]
    adjacency = build_adjacency(edges, DiffusionConfig())

    edge = adjacency[1][0]

    assert isinstance(edge, WalkEdge)
    assert isinstance(edge.confidence, Decimal)
    assert edge.confidence == Decimal("1.0")


def test_ac_347_walk_path_chain_length_equals_hops():
    """`chain` 长度 == `hops`（边链与跳数对得上）。"""
    edges = [
        _edge(1, 2),
        _edge(2, 3),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    for path in result.paths:
        assert len(path.chain) == path.hops
        assert isinstance(path, WalkPath)


def test_ac_347_source_is_carried_but_not_weighted():
    """`source` **只作展示**，不做任何加权。

    `rule` / `manual` / `ai` 三种来源同等参与连乘——
    13 期 spec §3.12.4 的硬要求。
    """
    edges = [
        _edge(1, 2, confidence=Decimal("0.8"), source="rule"),
        _edge(1, 3, confidence=Decimal("0.8"), source="ai"),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    confidences = {p.to_chapter_id: p.path_confidence for p in result.paths}
    assert confidences[2] == confidences[3] == Decimal("0.8")


def test_ac_347_adjacency_is_sorted_deterministically():
    """邻接表内**按目标章节排序**——遍历顺序不影响结果。

    不排序的话同一条边的不同插入顺序会给出不同的路径集合
    （BFS 里「谁先到」决定了保留哪条路径）。
    """
    edges = [
        _edge(1, 5),
        _edge(1, 3),
        _edge(1, 4),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    targets = [edge.to_chapter_id for edge in adjacency[1]]

    assert targets == sorted(targets)


def test_ac_347_unreachable_seed_is_reported():
    """**孤立种子**出现在 `unreachable_seeds`（在图里没有任何出边）。

    「种子有出边、但目标被别人先到过」**不算**不可达——
    它确实连着图，只是被剪枝了。
    """
    edges = [_edge(1, 2)]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1), _seed(7)], DiffusionConfig())

    assert 1 not in result.unreachable_seeds
    assert 7 in result.unreachable_seeds


def test_ac_347_unreachable_is_independent_of_seed_order():
    """`unreachable_seeds` **与种子顺序无关**（纯图属性）。

    全局访问下「谁先到」会随种子顺序变，
    但「这个种子在图里有没有出边」不会变。
    """
    edges = [_edge(1, 3), _edge(2, 3)]
    adjacency = build_adjacency(edges, DiffusionConfig())

    first = walk(adjacency, [_seed(1), _seed(2)], DiffusionConfig())
    second = walk(adjacency, [_seed(2), _seed(1)], DiffusionConfig())

    assert first.unreachable_seeds == second.unreachable_seeds == ()


# ------------------------------------------------------------ AC-442 逐跳置信度（T261.1 · P0-3）
#
# **引擎层只管「逐跳累计值」**：每跳一个值 = 从种子到这一跳的连乘结果，
# 末位恰等于既有 `path_confidence`（不新造语义）。
# 「落库形态（`chapter_id` / `direction`）」是 `match_scope` 与 T261 的事。


def test_ac_442_hop_confidences_length_equals_hops():
    """**逐跳数组长度 == 跳数**（一条边一个值）。"""
    edges = [
        _edge(1, 2, confidence=Decimal("0.9")),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    assert path_to_3.hops == 2
    assert len(path_to_3.hop_confidences) == path_to_3.hops


def test_ac_442_last_hop_confidence_equals_path_confidence():
    """**末位元素 == `path_confidence`**（既有连乘语义，不新造）。"""
    edges = [
        _edge(1, 2, confidence=Decimal("0.8")),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    assert path_to_3.hop_confidences[-1] == path_to_3.path_confidence
    assert path_to_3.path_confidence == Decimal("0.40")


def test_ac_442_first_hop_confidence_equals_first_edge_confidence():
    """**首值 == 首边置信度**（第 1 跳只走过一条边）。"""
    edges = [
        _edge(1, 2, confidence=Decimal("0.7")),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    assert path_to_3.hop_confidences[0] == path_to_3.chain[0].confidence
    assert path_to_3.hop_confidences[0] == Decimal("0.7")


def test_ac_442_hop_confidences_are_cumulative_not_single_edge():
    """逐跳值是**累计连乘**，不是单边置信度（第 2 跳 ≠ 第 2 条边的置信度）。"""
    edges = [
        _edge(1, 2, confidence=Decimal("0.8")),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    assert path_to_3.hop_confidences == (Decimal("0.8"), Decimal("0.40"))
    # 第 2 跳的单边置信度是 0.5，累计值是 0.40 —— 两者**不能混**
    assert path_to_3.chain[1].confidence == Decimal("0.5")


def test_ac_442_null_edge_participates_as_one():
    """`NULL` 边按 1.0 参与 → 逐跳累计值**不受它拉低**（与既有连乘口径一致）。"""
    edges = [
        _edge(1, 2, confidence=None),
        _edge(2, 3, confidence=Decimal("0.5")),
    ]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    path_to_3 = next(p for p in result.paths if p.to_chapter_id == 3)
    assert path_to_3.hop_confidences == (Decimal("1.0"), Decimal("0.5"))
    assert path_to_3.hop_confidences[-1] == path_to_3.path_confidence


def test_ac_442_single_hop_path_has_one_value():
    """**1 跳路径**的逐跳数组只有 1 个元素。"""
    edges = [_edge(1, 2, confidence=Decimal("0.6"))]
    adjacency = build_adjacency(edges, DiffusionConfig())

    result = walk(adjacency, [_seed(1)], DiffusionConfig())

    assert result.paths[0].hop_confidences == (Decimal("0.6"),)


def test_ac_442_hop_confidences_default_is_empty_tuple():
    """**默认是空元组**（带默认值放末尾 → 既有构造点零改动）。"""
    path = WalkPath(
        from_chapter_id=1,
        to_chapter_id=2,
        hops=1,
        path_confidence=Decimal("0.9"),
        strength="strong",
    )

    assert path.hop_confidences == ()
    assert path.chain == ()


# ------------------------------------------------------------ AC-348 配置兜底


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """配置读取有 60s 进程内缓存——用例之间必须清掉。

    不清的话第一个用例写入的值会被后面的用例读到，
    断言会莫名其妙地通过或失败。
    """
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


def _write_setting(db: Session, key: str, value) -> None:
    set_setting(db, key, value)


def test_ac_348_missing_keys_fall_back_to_defaults(db: Session):
    """**配置项缺失 → 回落默认值**（不抛异常）。

    五个配置项在 `system_settings` 里都不存在时，
    拿到的必须是默认值：3 跳 / `depends_on,references` / `global_visited`。
    """
    config = load_diffusion_config(db)

    assert config.max_hops == DEFAULT_MAX_HOPS
    assert config.edge_types == DEFAULT_EDGE_TYPES
    assert config.cycle_policy == DEFAULT_CYCLE_POLICY
    assert config.min_path_confidence is None
    assert config.include_history is False


def test_ac_348_invalid_json_falls_back_and_warns(db: Session, caplog):
    """**JSON 非法 → 回落默认 + 记 warning**，分析不失败。

    「三跳」这种手写的中文值、`{` 这种残缺 JSON 都要能兜住。
    """
    _write_setting(db, KEY_MAX_HOPS, "三跳")
    _write_setting(db, KEY_EDGE_TYPES, "{不是合法 JSON")

    with caplog.at_level(logging.WARNING):
        config = load_diffusion_config(db)

    assert config.max_hops == DEFAULT_MAX_HOPS
    assert config.edge_types == DEFAULT_EDGE_TYPES
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_ac_348_valid_settings_are_applied(db: Session):
    """**合法配置生效**。"""
    _write_setting(db, KEY_MAX_HOPS, 2)
    _write_setting(db, KEY_EDGE_TYPES, ["depends_on"])
    _write_setting(db, KEY_CYCLE_POLICY, "path_visited")
    _write_setting(db, KEY_MIN_PATH_CONFIDENCE, 0.5)
    _write_setting(db, KEY_INCLUDE_HISTORY, True)

    config = load_diffusion_config(db)

    assert config.max_hops == 2
    assert config.edge_types == ("depends_on",)
    assert config.cycle_policy == "path_visited"
    assert config.min_path_confidence == Decimal("0.5")
    assert config.include_history is True


def test_ac_348_out_of_range_max_hops_is_clamped(db: Session):
    """`max_hops` 越界被**钳制**（不报错）。

    99 → 5，0 → 1。
    """
    _write_setting(db, KEY_MAX_HOPS, 99)

    config = load_diffusion_config(db)

    assert config.max_hops == 5

    _write_setting(db, KEY_MAX_HOPS, 0)
    from app.common import settings as settings_service

    settings_service.invalidate(KEY_MAX_HOPS)

    config = load_diffusion_config(db)

    assert config.max_hops == 1


def test_ac_348_invalid_threshold_falls_back(db: Session):
    """阈值越界（>1）判为**非法** → 回落 `None`（不限）。

    越界说明配置写错了，钳到边界会变成「看起来生效了」的假象。
    """
    _write_setting(db, KEY_MIN_PATH_CONFIDENCE, 1.5)

    config = load_diffusion_config(db)

    assert config.min_path_confidence is None


def test_ac_348_boolean_is_not_treated_as_int(db: Session):
    """`bool` 不当整数用（`True` 会被当成 1，静默把跳数改成 1）。"""
    _write_setting(db, KEY_MAX_HOPS, True)

    config = load_diffusion_config(db)

    assert config.max_hops == DEFAULT_MAX_HOPS


def test_ac_348_empty_edge_type_list_falls_back(db: Session):
    """**空数组是非法值** → 回落默认。

    空数组会让「没有任何边能传导」，波及面永远是空的——
    那显然不是用户想要的结果。
    """
    _write_setting(db, KEY_EDGE_TYPES, [])

    config = load_diffusion_config(db)

    assert config.edge_types == DEFAULT_EDGE_TYPES


def test_ac_348_invalid_cycle_policy_falls_back(db: Session):
    """非法的环路策略 → 回落 `global_visited`。"""
    _write_setting(db, KEY_CYCLE_POLICY, "no_such_policy")

    config = load_diffusion_config(db)

    assert config.cycle_policy == DEFAULT_CYCLE_POLICY


def test_ac_348_one_broken_key_does_not_affect_others(db: Session):
    """**一项坏的不影响其它项**（逐项独立判定）。"""
    _write_setting(db, KEY_MAX_HOPS, "不是数字")
    _write_setting(db, KEY_EDGE_TYPES, ["depends_on", "references"])
    _write_setting(db, KEY_CYCLE_POLICY, "path_visited")

    config = load_diffusion_config(db)

    assert config.max_hops == DEFAULT_MAX_HOPS
    assert config.edge_types == ("depends_on", "references")
    assert config.cycle_policy == "path_visited"


def test_ac_348_json_string_values_are_accepted(db: Session):
    """**JSON 字符串形式也认**（老库 / 手工灌数据可能是字符串）。

    `max_hops` 存成 `"2"`、`edge_types` 存成 `'["depends_on"]'` 都要能读出来。
    """
    _write_setting(db, KEY_MAX_HOPS, "2")
    _write_setting(db, KEY_EDGE_TYPES, '["depends_on"]')

    config = load_diffusion_config(db)

    assert config.max_hops == 2
    assert config.edge_types == ("depends_on",)


def test_ac_348_null_threshold_means_no_limit(db: Session):
    """阈值显式存 `None` = 不限（不是「非法」）。"""
    _write_setting(db, KEY_MIN_PATH_CONFIDENCE, None)

    config = load_diffusion_config(db)

    assert config.min_path_confidence is None


def test_ac_348_default_config_matches_legacy_behavior():
    """**默认值 = 旧行为**（tasks.md 红线 3）。

    13 期 `impact.py` 硬编码的是：`('references','depends_on')` / 3 跳 /
    全局 visited。T220 改接统一引擎后结果必须不变。
    """
    config = DiffusionConfig()

    assert config.edge_types == ("depends_on", "references")
    assert config.max_hops == 3
    assert config.cycle_policy == "global_visited"
    assert config.null_confidence_as == Decimal("1.0")
