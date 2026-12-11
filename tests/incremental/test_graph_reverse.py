"""反向图遍历 + 上游防爆炸四道闸（15 期 T232 · AC-381 / AC-382 / AC-383 / AC-384）。

| AC | 内容 |
|---|---|
| AC-381 | 根章节被其它章节引用 → **上游**方向命中那些引用方，且带「上游 N 跳」徽标（跳数由 `WalkPath.hops` 给出） |
| AC-382 | `upstream_max_hops` 任意值 → 实际跳数**钳制在 1~2**：`0→1` / `1→1` / `2→2` / `99→2` / `-1→1`，**不报错** |
| AC-383 | 一条上游路径**路径置信度 < 0.5** → 该路径**被丢弃**，不产生受影响实体 |
| AC-384 | 单个分析根的上游命中章节 **> 50** → **截断**并给出截断标记（落 `stats.match_upstream_truncated`），**不静默丢弃** |

**这个文件守什么**

上游扩散是**反向图遍历**，它是本期**最危险的一条**：图里一个
「被广泛引用的公共章节」（比如「2. 接口规范」被 30 个章节引用）会让
**所有引用方**都命中；1 跳就几十个章节，2 跳是**指数级**。
**没有硬上限，一次分析就能把实体表撑爆**——而且是**静默撑爆**，
用户只会觉得「结果好多」，不会觉得「出 bug 了」。

四道闸里前三道都在本文件锁：

| 闸 | 断言点 |
|---|---|
| ① 跳数硬上限 2 | `test_ac_382_*`：5 组边界值，且**不抛异常** |
| ② 置信度 < 0.5 丢弃 | `test_ac_383_*`：0.3 的路径 → `paths` 为空 |
| ③ 单根 > 50 截断 | `test_ac_384_*`：60 个引用方 → 保留 50 + `truncated=True` |

**闸② 的断言为什么要盯 `paths` 而不是 `visited`**：阈值过滤发生在
「产出路径」这一步，弱路径的**终点仍在 `visited` 里**。用 `visited`
派生实体等于让闸② 形同虚设——这是最容易写错的一处，
所以用例**同时**断言「`paths` 为空」与「`visited` 仍含该章节」，
把这个坑显式钉在测试里（而不是靠注释提醒）。

**纯函数优先**：`build_reverse_adjacency` / `walk` / `_clamp_upstream_hops` /
`cap_upstream_chapters` 都不连库。只有「配置读取」那几条需要 `db` 夹具。
"""

from __future__ import annotations

import logging
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.common.graph_snapshot import SnapshotEdge
from app.common.settings import set_setting
from app.incremental.diffusion_config import (
    DEFAULT_EDGE_TYPES,
    DiffusionConfig,
)
from app.incremental.graph_walk import (
    WalkSeed,
    build_adjacency,
    build_reverse_adjacency,
    walk,
)
from app.incremental.match_config import (
    DEFAULT_DIFF_TEXT_LIMIT,
    DEFAULT_UPSTREAM_ENABLED,
    DEFAULT_UPSTREAM_MAX_HOPS,
    KEY_DIFF_TEXT_LIMIT,
    KEY_UPSTREAM_ENABLED,
    KEY_UPSTREAM_MAX_HOPS,
    MAX_UPSTREAM_HOPS,
    MIN_UPSTREAM_HOPS,
    UPSTREAM_MAX_CHAPTERS_PER_ROOT,
    UPSTREAM_MIN_CONFIDENCE,
    UpstreamConfig,
    _clamp_upstream_hops,
    cap_upstream_chapters,
    load_upstream_config,
    upstream_walk_config,
)


# ---------------------------------------------------------------- 辅助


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


def _config(*, max_hops: int = 3, threshold=None) -> DiffusionConfig:
    """新链路用的基础 `DiffusionConfig`（边类型取旧链路默认）。"""
    return DiffusionConfig(
        edge_types=DEFAULT_EDGE_TYPES,
        max_hops=max_hops,
        min_path_confidence=threshold,
    )


def _reset_settings_cache():
    """清 `system_settings` 的进程内缓存（否则跨用例污染）。"""
    from app.common import settings as settings_service

    settings_service.cache_clear()


@pytest.fixture(autouse=True)
def _clean_settings_cache():
    _reset_settings_cache()
    yield
    _reset_settings_cache()


# ---------------------------------------------------------------- 常量契约


def test_constants_are_literal():
    """**字面量断言**：常量被改坏时这条必须报红（验证约定 §3.8 铁律二）。

    判据与被测对象**解耦**：写死 `1` / `2` / `50` / `0.50`，
    而不是拿常量跟自己比。
    """
    assert MIN_UPSTREAM_HOPS == 1
    assert MAX_UPSTREAM_HOPS == 2
    assert DEFAULT_UPSTREAM_MAX_HOPS == 1
    assert DEFAULT_UPSTREAM_ENABLED is True
    assert UPSTREAM_MAX_CHAPTERS_PER_ROOT == 50
    assert UPSTREAM_MIN_CONFIDENCE == Decimal("0.50")
    assert DEFAULT_DIFF_TEXT_LIMIT == 2000
    # 配置 key 是**对外契约**（运维按它写配置），必须逐字锁定
    assert KEY_UPSTREAM_MAX_HOPS == "incremental.match.upstream_max_hops"
    assert KEY_UPSTREAM_ENABLED == "incremental.match.upstream_enabled"
    assert KEY_DIFF_TEXT_LIMIT == "incremental.match.diff_text_limit"


# ---------------------------------------------------------------- AC-382 闸①


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0, 1),
        (1, 1),
        (2, 2),
        (99, 2),
        (-1, 1),
    ],
)
def test_ac_382_upstream_hops_clamped_to_two(raw, expected):
    """**AC-382**：上游跳数**硬钳制在 1~2**，越界取边界值，**不报错**。

    五组边界值逐一钉死：`0→1` / `1→1` / `2→2` / `99→2` / `-1→1`。
    """
    assert _clamp_upstream_hops(raw) == expected


def test_ac_382_clamp_never_raises_on_garbage():
    """**AC-382**：非法值**不抛异常**，回落默认 1（读侧兜底约定）。"""
    for garbage in ["两跳", None, "", [], {}, Decimal("1.5")]:
        # Decimal("1.5") 走 int() 会得到 1（截断），不算失败——
        # 这里只要求「有确定结果且落在 1~2 内」
        assert MIN_UPSTREAM_HOPS <= _clamp_upstream_hops(garbage) <= MAX_UPSTREAM_HOPS


def test_ac_382_hard_ceiling_is_two_not_five():
    """**硬上限就是 2**：`graph_walk` 自己的上限是 5，但**上游不许用 5**。

    这条防的是「顺手复用 `DiffusionConfig` 的 1~5 钳制」——
    那会让上游 2 跳硬上限形同虚设。
    """
    assert MAX_UPSTREAM_HOPS == 2
    assert _clamp_upstream_hops(5) == 2


# ---------------------------------------------------------------- AC-381 上游命中


def test_ac_381_upstream_reaches_referrers():
    """**AC-381**：A ← B ← C 的图里，以 A 为根向上游走能命中 B（1 跳）与 C（2 跳）。

    原始边是 `B → A`（B 引用 A）与 `C → B`（C 引用 B）。
    反向邻接表把它反成 `A → B`、`B → C`，于是 `walk` 从 A 出发
    天然走到 B、C——**`walk` 一行都不用改**。
    """
    edges = [_edge(2, 1), _edge(3, 2)]
    reverse = build_reverse_adjacency(edges, _config(max_hops=2))

    result = walk(reverse, [_seed(1)], _config(max_hops=2))

    hop_by_target = {path.to_chapter_id: path.hops for path in result.paths}
    assert hop_by_target == {2: 1, 3: 2}, f"上游命中不对：{hop_by_target}"
    assert result.visited == frozenset({1, 2, 3})


def test_ac_381_badge_hop_count_comes_from_path_hops():
    """**AC-381**：树徽标要的「上游 N 跳」= `WalkPath.hops`（后端已有，前端不重算）。"""
    edges = [_edge(2, 1), _edge(3, 2)]
    config = _config(max_hops=2)

    result = walk(build_reverse_adjacency(edges, config), [_seed(1)], config)

    assert sorted(path.hops for path in result.paths) == [1, 2]


def test_ac_381_downstream_direction_is_unaffected():
    """**反向能力不影响正向**：同一组边，正向从 1 出发**走不到** 2。

    原始边 `2 → 1` 在正向图里是从 2 到 1，从 1 出发没有出边。
    这条防的是「反向实现把方向搞反了却两边都能过」。
    """
    edges = [_edge(2, 1), _edge(3, 2)]
    config = _config(max_hops=3)

    forward = walk(build_adjacency(edges, config), [_seed(1)], config)
    reverse = walk(build_reverse_adjacency(edges, config), [_seed(1)], config)

    assert forward.paths == (), "正向从 1 出发不该有路径"
    assert {p.to_chapter_id for p in reverse.paths} == {2, 3}


def test_ac_382_upstream_default_one_hop_limits_reach():
    """**默认 1 跳**：只命中直接引用方，2 跳的 C 不在结果里。

    这是「最保守的受影响面」——plan §5.1 的默认值裁决。
    """
    edges = [_edge(2, 1), _edge(3, 2)]
    base = _config(max_hops=3)
    upstream = UpstreamConfig()  # max_hops=1
    config = upstream_walk_config(base, upstream)

    result = walk(build_reverse_adjacency(edges, config), [_seed(1)], config)

    assert {p.to_chapter_id for p in result.paths} == {2}
    assert config.max_hops == DEFAULT_UPSTREAM_MAX_HOPS == 1


# ---------------------------------------------------------------- 过滤口径一致


def test_reverse_filter_parity():
    """**过滤口径与 `build_adjacency` 完全一致**（R6 的等价性证明）。

    两边对同一组边必须筛出**镜像等价**的边集：反向的
    `(from=to, to=from)` 与正向的 `(from, to)` 一一对应，
    且 `link_type` / `confidence` / `source` 逐项相同。

    这条用例是「有意重复实现过滤逻辑」的代价补偿——
    谁改了一边，另一边立刻报红。
    """
    edges = [
        _edge(2, 1),
        _edge(3, 2, link_type="depends_on"),
        # 不参与：类型不在白名单
        _edge(4, 1, link_type="mentions_entity"),
        # 不参与：目标不是章节
        _edge(5, None),
    ]
    config = _config()

    forward = build_adjacency(edges, config)
    reverse = build_reverse_adjacency(edges, config)

    forward_pairs = {
        (edge.from_chapter_id, edge.to_chapter_id, edge.link_type, edge.confidence, edge.source)
        for bucket in forward.values()
        for edge in bucket
    }
    reverse_mirrored = {
        (edge.to_chapter_id, edge.from_chapter_id, edge.link_type, edge.confidence, edge.source)
        for bucket in reverse.values()
        for edge in bucket
    }

    assert reverse_mirrored == forward_pairs
    assert len(forward_pairs) == 2, "白名单与 to_chapter_id 过滤必须同时生效"


def test_reverse_null_confidence_normalized():
    """反向表里 `confidence IS NULL` 同样按 `null_confidence_as` 归一（默认 1.0）。"""
    reverse = build_reverse_adjacency([_edge(2, 1)], _config())

    edge = reverse[1][0]
    assert edge.confidence == Decimal("1.0")


def test_reverse_preserves_multi_edge_between_same_pair():
    """同一对章节的多种关系边**都保留**（它们是不同的事实，各走各的连乘）。"""
    edges = [
        _edge(2, 1, link_type="references"),
        _edge(2, 1, link_type="depends_on"),
    ]

    reverse = build_reverse_adjacency(edges, _config())

    assert len(reverse[1]) == 2
    assert {edge.link_type for edge in reverse[1]} == {"references", "depends_on"}


def test_reverse_ordering_is_deterministic():
    """邻接表**排序确定**：同一条边的不同插入顺序给出相同结果。"""
    a = build_reverse_adjacency([_edge(3, 1), _edge(2, 1)], _config())
    b = build_reverse_adjacency([_edge(2, 1), _edge(3, 1)], _config())

    assert [edge.to_chapter_id for edge in a[1]] == [2, 3]
    assert [edge.to_chapter_id for edge in b[1]] == [2, 3]


def test_reverse_display_direction_can_be_recovered():
    """**展示方向可复原**：反向边是「遍历方向」，装配时换回「根章 ← 引用方」。

    返回的 `WalkEdge(from=被引用方, to=引用方)`；用户看到的方向是
    `to ← from`。这条用例把「换回来」的规则钉死，避免 T235 装配时搞反。
    """
    reverse = build_reverse_adjacency([_edge(2, 1)], _config())
    edge = reverse[1][0]

    assert edge.from_chapter_id == 1, "遍历起点是被引用方（根章那侧）"
    assert edge.to_chapter_id == 2, "遍历终点是引用方"

    # 展示：根章 ← 引用方
    referrer, referenced = edge.to_chapter_id, edge.from_chapter_id
    assert (referenced, referrer) == (1, 2)


def test_reverse_seed_without_referrer_is_unreachable():
    """没有任何章节引用它 → 种子 `unreachable`（反向图里它没有出边）。"""
    config = _config(max_hops=2)

    result = walk(build_reverse_adjacency([_edge(2, 1)], config), [_seed(9)], config)

    assert result.paths == ()
    assert result.unreachable_seeds == (9,)


# ---------------------------------------------------------------- AC-383 闸②


def test_ac_383_weak_upstream_path_is_dropped():
    """**AC-383**：上游路径置信度 0.3 < 0.5 → **该路径被丢弃**，不产生受影响实体。

    ⚠️ 同时断言 `visited` **仍含**该章节——阈值过滤发生在「产出路径」这一步。
    **调用方必须用 `paths` 派生实体**，用 `visited` 会让闸② 形同虚设。
    这条断言是故意留下的「坑位证明」。
    """
    edges = [_edge(2, 1, confidence=Decimal("0.30"))]
    base = _config(max_hops=3)
    config = upstream_walk_config(base, UpstreamConfig())

    result = walk(build_reverse_adjacency(edges, config), [_seed(1)], config)

    assert result.paths == (), "0.3 的上游路径必须被丢弃"
    assert 2 in result.visited, "弱路径的终点仍在 visited 里（故不能用 visited 派生实体）"
    assert config.min_path_confidence == Decimal("0.50")


def test_ac_383_strong_upstream_path_survives():
    """**反向用例**：0.6 ≥ 0.5 的路径**保留**（防「全丢」的假绿）。"""
    edges = [_edge(2, 1, confidence=Decimal("0.60"))]
    base = _config(max_hops=3)
    config = upstream_walk_config(base, UpstreamConfig())

    result = walk(build_reverse_adjacency(edges, config), [_seed(1)], config)

    assert [p.to_chapter_id for p in result.paths] == [2]
    assert result.paths[0].path_confidence == Decimal("0.60")


def test_ac_383_chain_product_below_threshold_is_dropped():
    """**连乘**后低于 0.5 也要丢：0.8 × 0.5 = 0.40 → 2 跳路径丢弃。"""
    edges = [
        _edge(2, 1, confidence=Decimal("0.80")),
        _edge(3, 2, confidence=Decimal("0.50")),
    ]
    base = _config(max_hops=3)
    config = upstream_walk_config(base, UpstreamConfig(max_hops=2))

    result = walk(build_reverse_adjacency(edges, config), [_seed(1)], config)

    hop_by_target = {p.to_chapter_id: p.path_confidence for p in result.paths}
    assert hop_by_target == {2: Decimal("0.80")}, "2 跳路径 0.40 < 0.5 应被丢弃"


def test_ac_383_threshold_takes_stricter_side():
    """闸② 取 `max(base 阈值, 0.50)`：全局阈值更严时**不放松**。"""
    base = _config(threshold=Decimal("0.80"))
    config = upstream_walk_config(base, UpstreamConfig())

    assert config.min_path_confidence == Decimal("0.80")


def test_ac_383_threshold_fills_when_base_is_none():
    """全局阈值未配（`None`）→ 上游仍按 0.50 兜住。"""
    config = upstream_walk_config(_config(threshold=None), UpstreamConfig())

    assert config.min_path_confidence == Decimal("0.50")


# ---------------------------------------------------------------- AC-384 闸③


def test_ac_384_truncates_beyond_fifty():
    """**AC-384**：单个分析根上游命中 60 个章节 → **截断到 50** 且回传截断标记。

    「静默截断」是 spec 明确禁止的：用户会以为上游只有 50 个引用方。
    """
    ids = list(range(1, 61))

    kept, truncated = cap_upstream_chapters(ids)

    assert len(kept) == 50
    assert truncated is True
    assert kept == tuple(ids[:50]), "保留前 50 个（不排序、不抽样）"


def test_ac_384_exactly_fifty_is_not_truncated():
    """**边界**：恰好 50 个 → 不截断（阈值是「超过」才截断）。"""
    kept, truncated = cap_upstream_chapters(list(range(1, 51)))

    assert len(kept) == 50
    assert truncated is False


def test_ac_384_under_limit_returns_unchanged():
    """未超限 → 原样返回 + `truncated=False`。"""
    kept, truncated = cap_upstream_chapters([7, 8, 9])

    assert kept == (7, 8, 9)
    assert truncated is False


def test_ac_384_keeps_nearer_hops_first():
    """**保留跳数更近的**：传入顺序来自 `walk` 的路径排序（先 hops 后 id）。"""
    # 模拟 walk 排序后的顺序：1 跳的 3 个 + 2 跳的若干
    ids = [11, 12, 13] + list(range(100, 160))

    kept, truncated = cap_upstream_chapters(ids, limit=5)

    assert kept == (11, 12, 13, 100, 101)
    assert truncated is True


# ---------------------------------------------------------------- 配置读侧兜底


def test_missing_keys_fall_back_to_defaults(db: Session):
    """**配置项缺失 → 回落默认值**（不抛异常）。

    三个 key 都不在 `system_settings` 里时：1 跳 / 启用 / 2000 字。
    """
    config = load_upstream_config(db)

    assert config.enabled is True
    assert config.max_hops == 1
    assert config.diff_text_limit == 2000
    assert config.min_path_confidence == Decimal("0.50")
    assert config.max_chapters_per_root == 50


def test_valid_settings_are_applied(db: Session):
    """**合法配置生效**：2 跳 / 关闭 / 1200 字。"""
    set_setting(db, KEY_UPSTREAM_MAX_HOPS, 2)
    set_setting(db, KEY_UPSTREAM_ENABLED, False)
    set_setting(db, KEY_DIFF_TEXT_LIMIT, 1200)

    config = load_upstream_config(db)

    assert config.max_hops == 2
    assert config.enabled is False
    assert config.diff_text_limit == 1200


def test_invalid_values_fall_back_with_warning(db: Session, caplog):
    """**非法值 → 回落默认 + 记 warning**，分析不失败。

    `"两跳"`（中文）、`"yes"`（假布尔）、`{`（残 JSON）都要能兜住。
    """
    set_setting(db, KEY_UPSTREAM_MAX_HOPS, "两跳")
    set_setting(db, KEY_UPSTREAM_ENABLED, "yes")
    set_setting(db, KEY_DIFF_TEXT_LIMIT, "{不是合法 JSON")

    with caplog.at_level(logging.WARNING):
        config = load_upstream_config(db)

    assert config.max_hops == 1
    assert config.enabled is True
    assert config.diff_text_limit == 2000
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_out_of_range_hops_are_clamped_with_warning(db: Session, caplog):
    """**越界钳制**（不是非法回落）：配置写 9 → 生效 2，并记 warning。"""
    set_setting(db, KEY_UPSTREAM_MAX_HOPS, 9)

    with caplog.at_level(logging.WARNING):
        config = load_upstream_config(db)

    assert config.max_hops == 2
    assert any(record.levelno == logging.WARNING for record in caplog.records)


def test_diff_limit_below_floor_is_raised_to_500(db: Session):
    """**`diff_text_limit` 越下限按 500**：用户确实想调小，但功能下限不能破。"""
    set_setting(db, KEY_DIFF_TEXT_LIMIT, 100)

    config = load_upstream_config(db)

    assert config.diff_text_limit == 500


def test_upstream_config_is_frozen():
    """配置对象**不可变**（只能 `dataclasses.replace` 派生）。"""
    config = UpstreamConfig()
    with pytest.raises(Exception):
        config.max_hops = 2  # type: ignore[misc]


def test_upstream_walk_config_overrides_only_two_fields():
    """`upstream_walk_config` **只覆盖 `max_hops` 与阈值**，其余继承 base。"""
    base = DiffusionConfig(
        edge_types=("references",),
        max_hops=5,
        cycle_policy="path_visited",
        min_path_confidence=None,
        include_history=True,
    )

    config = upstream_walk_config(base, UpstreamConfig(max_hops=2))

    assert config.max_hops == 2
    assert config.min_path_confidence == Decimal("0.50")
    # 其余三项必须原样继承（同一张图、同一套边类型）
    assert config.edge_types == ("references",)
    assert config.cycle_policy == "path_visited"
    assert config.include_history is True
