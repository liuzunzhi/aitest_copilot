"""统一图遍历引擎（14 期 T218 · AC-347）。

**这是章节引用图**唯一**的扩散实现。

改造前有**两份**遍历逻辑，语义还不一样：

| 位置 | 形态 | 跳数 |
|---|---|---|
| `second_pass.py::propagate_impacts` | 单层循环 | 恒 1 跳 |
| `impact.py::traverse` | BFS 队列 | 1~3 跳 |

两处各自硬编码「哪些边能传导」（`_PROPAGATION_LINK_TYPES`），
改一处漏一处 → 同一张图、两条链路给出的结论对不上。
本期把两份收成这一份（`app/incremental/graph_walk.py`），
规则下沉到 `DiffusionConfig`（`app/incremental/diffusion_config.py`）。

**纯函数**：不碰 session、不读数据库、不写任何东西。
边从快照读进来（`app/common/graph_snapshot.py`），
配置从 `system_settings` 读进来（读侧在 `diffusion_config.py`），
引擎本身只做计算。

**必须保留的旧语义**（与 13 期原实现逐条对齐，tasks.md AC-347）：

| 语义 | 规则 |
|---|---|
| 跳数 | `hops >= hops_limit` 停止（种子算第 0 跳） |
| 环路 | 断环，不再展开（`global_visited` 用全局集合，`path_visited` 用路径集合） |
| 连乘 | 路径置信度 = 沿路 `Π confidence`（`NULL` 边按 `null_confidence_as` 参与） |
| 同起点终点 | 保留置信度最高的那条路径 |
| 排序 | `(hops, to_chapter_id, from_chapter_id)` |
| 强度 | ≥0.80 强 / ≥0.50 中 / 其余弱 |

**断环怎么计数**：`cycle_cut_count` 只数**真环**——目标章节就在**当前路径上**
（走回去就成环了）。「被别的路径先到过」导致的剪枝**不算环**，
否则一张菱形图（A→B、A→C、B→D、C→D）会被误报成 1 个环。

**`NULL` 置信度为什么按 1.0**：人工补链不填置信度。
按 0 算等于「人工边不参与判定」，整条路径归零——
与「人工边天然已生效」的既有语义冲突。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from app.common.graph_snapshot import SnapshotEdge
from app.incremental.diffusion_config import (
    MAX_HOPS_LIMIT,
    MIN_HOPS_LIMIT,
    DiffusionConfig,
)

# 强度分档阈值（13 期 spec §5.5）：
# 强 ≥ 0.80 / 中 0.50~0.80 / 弱 < 0.50。
# **在后端算**，前端只渲染 Tag——避免前后端两套阈值漂移。
_STRENGTH_STRONG = Decimal("0.80")
_STRENGTH_MEDIUM = Decimal("0.50")


@dataclass(frozen=True)
class WalkEdge:
    """一条参与扩散的边。

    `confidence` **一定是 `Decimal`**——`NULL` 已在建邻接表时归一为
    `config.null_confidence_as`（默认 1.0），引擎内部不再判 `None`。

    **刻意不带 `rationale`**：快照表（`chapter_graph_snapshot_edges`）
    不存理由——快照只复制「图的结构」，理由属于边的展示属性。
    需要展示理由的调用方（T220）按 `source_link_id` 批量回查原边补上，
    引擎不做这件事（引擎是纯函数，不碰库）。
    """

    from_chapter_id: int
    to_chapter_id: int
    link_type: str
    confidence: Decimal
    source: str


@dataclass(frozen=True)
class WalkSeed:
    """扩散起点（种子章节）。

    种子是「变更源」——**不是**「被牵连的实体」。
    章节本身没有标签，种子的判定依据是「该章节里有没有带
    `changed` / `affected` 标签的实体」，那是调用方（映射阶段）的事。
    """

    chapter_id: int
    chapter_title: str = ""


@dataclass(frozen=True)
class WalkPath:
    """一条从种子出发的扩散路径。

    `chain` 是沿路的边（长度 == `hops`），`path_confidence` 是连乘结果。
    `strength` 是 `path_confidence` 的分档。

    **`hop_confidences`（15.6 期 T261.1 · P0-3）**是**逐跳的累计连乘值**：
    第 i 个元素 = 「从种子到第 i 跳」的累计置信度，
    **不是**第 i 条边的**单边**置信度。
    → 末位元素**恰好等于** `path_confidence`（既有语义，不新造）；
    → 长度 == `hops`（**不含**种子自己那一跳）。

    **带默认值放在末尾**——既有构造点（`walk` 之外没有别的）零改动。
    """

    from_chapter_id: int
    to_chapter_id: int
    hops: int
    path_confidence: Decimal
    strength: str
    chain: tuple[WalkEdge, ...] = ()
    hop_confidences: tuple[Decimal, ...] = ()


@dataclass(frozen=True)
class WalkResult:
    """一次遍历的完整结果。

    | 字段 | 含义 |
    |---|---|
    | `paths` | 全部路径（按 `(hops, to, from)` 排序） |
    | `visited` | 遍历到过的全部章节（含种子本身） |
    | `cycle_cut_count` | **真环**被切断的次数 |
    | `unreachable_seeds` | 在图里**一条出边都没有**的种子 |

    **`unreachable_seeds` 是纯图属性，不是遍历产物**：
    「种子在图里没有任何出边」= 孤立节点，它扩散不到任何地方。
    这与「种子有出边、但目标被别人先到过而被剪枝」是两回事——
    后者种子**确实**连着图，不该报「不可达」。
    纯图属性还保证结果**与种子顺序无关**（全局访问下谁先到会变）。
    """

    paths: tuple[WalkPath, ...]
    visited: frozenset[int]
    cycle_cut_count: int
    unreachable_seeds: tuple[int, ...]


def _strength(value: Decimal) -> str:
    """路径置信度 → 强度分档。

    边界：0.80 归 `strong`、0.50 归 `medium`（含端点）。
    """
    if value >= _STRENGTH_STRONG:
        return "strong"
    if value >= _STRENGTH_MEDIUM:
        return "medium"
    return "weak"


def _cumulative_confidences(chain: tuple[WalkEdge, ...]) -> tuple[Decimal, ...]:
    """沿边链逐跳累乘的**累计置信度**（每跳一个值）。

    与 `walk` 里的 `new_confidence = confidence * edge.confidence`
    **逐步同序**（同样的 Decimal 上下文、同样先乘种子 1.0）→
    末位元素**恰好等于** `WalkPath.path_confidence`。

    **为什么在 `WalkPath` 构造时算，而不是让 `walk` 的队列带着跑**：
    `walk` 的 BFS 队列元素是 5 元组；再挂一个「逐跳累计值」要改队列的
    构造 / 解包 / 追加三处——**算法行的 diff 会变大**（红线 Z21 要求
    「加字段 + 一行记录」）。而边链 `chain` 里**本来就有每条边的置信度**，
    累计值由它推导，**BFS / 断环 / 连乘 / 剪枝一行都不动**。
    """
    cumulative = Decimal("1.0")
    values: list[Decimal] = []
    for edge in chain:
        cumulative = cumulative * edge.confidence
        values.append(cumulative)
    return tuple(values)


def build_adjacency(
    edges: Iterable[SnapshotEdge],
    config: DiffusionConfig,
) -> dict[int, list[WalkEdge]]:
    """把边集建成邻接表（章节 id → 出边列表）。

    **过滤口径**（唯一出处，两条链路共用）：

    - `link_type` 在 `config.edge_types` 里——「哪些边能传导」是**配置**，
      不是代码常量（14 期核心约定：扩散规则全部在增量分析模块里配置）；
    - `to_chapter_id IS NOT NULL`——`mentions_entity` 指向的是**实体**
      而不是章节，不是章节图的边。

    **不按 `source` 做任何加权、折减、惩罚**（13 期 spec §3.12.4）：
    `rule` / `manual` / `ai` 三种来源只要类型在配置里就**同等参与**连乘。
    实现上**没有任何 source 分支**——`source` 只作为展示字段带进 `WalkEdge`。

    **`confidence` 为 `NULL` 时按 `config.null_confidence_as` 归一**（默认 1.0）。

    **同一对章节的多条边会同时保留**：它们是不同的事实
    （比如同时 `references` 又 `depends_on`），连乘时各走各的。
    """
    adjacency: dict[int, list[WalkEdge]] = {}
    for edge in edges:
        if edge.link_type not in config.edge_types:
            continue
        if edge.to_chapter_id is None:
            continue
        walk_edge = WalkEdge(
            from_chapter_id=edge.from_chapter_id,
            to_chapter_id=edge.to_chapter_id,
            link_type=edge.link_type,
            confidence=(
                edge.confidence
                if edge.confidence is not None
                else config.null_confidence_as
            ),
            source=edge.source,
        )
        adjacency.setdefault(walk_edge.from_chapter_id, []).append(walk_edge)

    # 按目标章节排序：邻接表的遍历顺序会决定「BFS 里谁先到」，
    # 不排序的话同一条边的不同插入顺序会给出不同的路径集合。
    for bucket in adjacency.values():
        bucket.sort(key=lambda item: (item.to_chapter_id, item.link_type, item.source))

    return adjacency


def walk(
    adjacency: dict[int, list[WalkEdge]],
    seeds: Iterable[WalkSeed],
    config: DiffusionConfig,
) -> WalkResult:
    """从种子出发做 BFS 扩散。**纯函数**，不碰 session。

    **BFS 层序**：先到的路径跳数最少。同起点同终点的多条路径
    保留置信度最高的那条。

    **断环**：`global_visited`（默认）用**全局**访问集合，
    首达即固定——代价是可能错过一条置信度更高的次优路径，
    这是「环路必须断开」的必然取舍。
    `path_visited` 则每条路径自带访问集合，允许不同种子走到同一节点。

    **`max_hops` 钳制在 1~5**（越界取边界值，不报错）。
    第二遍固定 1 跳——由调用方显式传 `max_hops=1`，
    **不读全局配置**（spec §3.10：运营把全局跳数调成 2，
    第二遍语义不能被悄悄改掉）。

    **`min_path_confidence`**：低于阈值的路径在**产出时**丢弃。
    阈值**不参与剪枝**——剪枝会让「第一条路径置信度低、
    第二条高」的目标彻底失联（全局访问下第二条根本走不到）。
    """
    hops_limit = max(MIN_HOPS_LIMIT, min(int(config.max_hops), MAX_HOPS_LIMIT))
    global_visited = config.cycle_policy != "path_visited"

    seed_ids: list[int] = []
    for seed in seeds:
        if seed.chapter_id not in seed_ids:
            seed_ids.append(seed.chapter_id)

    # 全局访问集合：种子自己算「已访问」，
    # 否则 A→B→A 的环会把种子当新节点再展开一层。
    visited: set[int] = set(seed_ids) if global_visited else set()
    # 走到的全部章节（含种子本身）——`WalkResult.visited` 的口径。
    reached: set[int] = set(seed_ids)
    # 同一章节被多条路径命中时保留置信度最高的那条（起点 → 终点）。
    best: dict[tuple[int, int], WalkPath] = {}
    cycle_cut_count = 0

    # 队列元素：(当前章节, 跳数, 路径置信度, 边链, 路径上的章节集合)
    frontier: list[tuple[int, int, Decimal, tuple[WalkEdge, ...], frozenset[int]]] = [
        (seed_id, 0, Decimal("1.0"), (), frozenset({seed_id})) for seed_id in seed_ids
    ]

    while frontier:
        next_frontier: list[
            tuple[int, int, Decimal, tuple[WalkEdge, ...], frozenset[int]]
        ] = []
        for chapter_id, hops, confidence, chain, path_chapters in frontier:
            if hops >= hops_limit:
                continue
            for edge in adjacency.get(chapter_id, ()):
                target = edge.to_chapter_id
                if global_visited:
                    blocked = target in visited
                else:
                    blocked = target in path_chapters
                if blocked:
                    # 目标就在当前路径上 → 真环，切断并计数；
                    # 只是被别人先到过 → 普通剪枝，不计数。
                    if target in path_chapters:
                        cycle_cut_count += 1
                    continue
                visited.add(target)
                reached.add(target)
                new_confidence = confidence * edge.confidence
                new_chain = chain + (edge,)
                new_path_chapters = path_chapters | {target}
                path = WalkPath(
                    from_chapter_id=chapter_id,
                    to_chapter_id=target,
                    hops=hops + 1,
                    path_confidence=new_confidence,
                    strength=_strength(new_confidence),
                    chain=new_chain,
                    # **逐跳累计值**（15.6 期 T261.1 · P0-3）：由边链推导，
                    # 末位恰等于 `new_confidence`（既有连乘语义不变）。
                    hop_confidences=_cumulative_confidences(new_chain),
                )
                key = (chapter_id, target)
                previous = best.get(key)
                if previous is None or new_confidence > previous.path_confidence:
                    best[key] = path
                next_frontier.append(
                    (
                        target,
                        hops + 1,
                        new_confidence,
                        new_chain,
                        new_path_chapters,
                    )
                )
        frontier = next_frontier

    all_paths = tuple(
        sorted(
            best.values(),
            key=lambda item: (item.hops, item.to_chapter_id, item.from_chapter_id),
        )
    )
    unreachable = tuple(
        seed_id for seed_id in seed_ids if not adjacency.get(seed_id)
    )

    threshold = config.min_path_confidence
    paths = (
        all_paths
        if threshold is None
        else tuple(path for path in all_paths if path.path_confidence >= threshold)
    )

    return WalkResult(
        paths=tuple(paths),
        visited=frozenset(reached),
        cycle_cut_count=cycle_cut_count,
        unreachable_seeds=unreachable,
    )


def build_reverse_adjacency(
    edges: Iterable[SnapshotEdge],
    config: DiffusionConfig,
) -> dict[int, list[WalkEdge]]:
    """把边集建成**反向**邻接表（被引用章节 → 引用方）。

    **为什么反向就是建反向邻接表，而不是改 `walk`**

    `walk` 的 `global_visited` / `path_visited` / 断环计数 / 路径排序
    全部经过 14 期验证。反向只是**种子方向相反**——把反向邻接表建出来，
    `walk` 一行都不用改（plan §2.5 P1-10 裁决）。

    **与 `build_adjacency` 的唯一区别：键的方向**

    | | 正向 | 反向 |
    |---|---|---|
    | 归组键 | `from_chapter_id` | `to_chapter_id` |
    | 走向 | `from → to` | `to → from`（产出边上 `from` 是被引用方） |

    **过滤口径与 `build_adjacency` 逐条一致**（有意重复实现，不抽公共函数）：
    抽函数就得改 `build_adjacency`，而 R6 要求它**零改动**；
    一致性由 `test_graph_reverse.py::test_reverse_filter_parity` 锁定
    ——两边对同一组边筛出**镜像等价**的边集。

    - `link_type` 在 `config.edge_types` 里；
    - `to_chapter_id IS NOT NULL`（`mentions_entity` 指向实体不是章节）；
    - `confidence IS NULL` 按 `config.null_confidence_as` 归一（默认 1.0）。

    **不按 `source` 加权 / 折减 / 惩罚**：与正向同口径，`rule` / `manual` / `ai`
    只要类型在配置里就同等参与置信度连乘。

    **产出边是「遍历方向」而不是「引用方向」**：返回的
    `WalkEdge(from_chapter_id=被引用方, to_chapter_id=引用方)`。
    因此 `walk` 产出的路径天然是 `被引用方 → 引用方`，
    路径的 `to_chapter_id` 就是「需要回归的引用方章节」。
    **展示时要换回来**（用户看到的是「根章 ← 引用方」），
    那是装配响应时的事（plan §2.5），本函数不掺展示语义。
    """
    adjacency: dict[int, list[WalkEdge]] = {}
    for edge in edges:
        if edge.link_type not in config.edge_types:
            continue
        if edge.to_chapter_id is None:
            continue
        walk_edge = WalkEdge(
            # **方向对调**：遍历从「被引用方」走向「引用方」。
            from_chapter_id=edge.to_chapter_id,
            to_chapter_id=edge.from_chapter_id,
            link_type=edge.link_type,
            confidence=(
                edge.confidence
                if edge.confidence is not None
                else config.null_confidence_as
            ),
            source=edge.source,
        )
        adjacency.setdefault(walk_edge.from_chapter_id, []).append(walk_edge)

    # 与 `build_adjacency` 同样排序：邻接表顺序决定「谁先到」，
    # 不排序的话同一条边的不同插入顺序会给出不同的路径集合。
    for bucket in adjacency.values():
        bucket.sort(key=lambda item: (item.to_chapter_id, item.link_type, item.source))

    return adjacency


__all__ = [
    "WalkEdge",
    "WalkPath",
    "WalkResult",
    "WalkSeed",
    "build_adjacency",
    "build_reverse_adjacency",
    "walk",
]
