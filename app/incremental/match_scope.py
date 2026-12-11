"""新链路的分析范围扩散：下游 3 跳 / 上游 1~2 跳（15 期 T236）。

**为什么单独一个模块**：范围扩散是「哪些章节参与本轮分析」的计算，
纯函数（只读库、不写库）；把它与「跑匹配」「落库」分开，
才能在没有数据库的情况下把四道防爆炸闸单独测透。

**双向扩散的语义**

| 方向 | 含义 | 跳数 | 传导链方向（存储口径） |
|---|---|---|---|
| **下游** | 根章**引用**了谁 → 谁受影响 | 3 跳（沿用旧链路口径） | 根 → 章 |
| **上游** | 谁**引用了**根章 → 谁需要回归 | 1~2 跳（`match_config` 硬钳制） | 引用方 → 根 |

**上游的传导链为什么要反过来存**：引用边的**事实方向**是「引用方 → 根章」
（`from=引用方, to=根章`）。反向遍历只是把边反过来走，**事实方向不能反**——
前端拼可读链时，用户要看的是「谁引用了我」这条链的原始方向。

**四道闸的落点**（spec §3.6）

| 闸 | 机制 | 本模块怎么用 |
|---|---|---|
| ① | 跳数硬上限 2 | `match_config.upstream_walk_config` 已钳制；本模块不再自行判断 |
| ② | 路径置信度 < 0.5 丢弃 | `walk` 的 `min_path_confidence` 在**产出路径**时过滤 |
| ③ | 单根上游命中 > 50 截断 | **逐根**跑上游 → `cap_upstream_chapters` 逐根截断 |
| ④ | 树徽标只标跳数 | 前端（T239） |

⚠️ **闸② 只能用 `WalkResult.paths`，不能用 `.visited`**：阈值过滤发生在
「产出路径」这一步，弱路径的**终点仍在 `visited` 里**。用 `visited` 派生章节
等于让闸② 形同虚设（`match_config` 模块 docstring 有同样的警示）。

**上游为什么逐根跑**：闸③ 的口径是「**单个分析根**的上游命中 > 50」。
一次多根遍历算不出「每根各命中了多少」，所以逐根跑、逐根截断——
截断标记 `upstream_truncated` 只要有一根截断就为真。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy.orm import Session

from app.common.graph_snapshot import load_snapshot_edges
from app.incremental.diffusion_config import load_diffusion_config
from app.incremental.graph_walk import (
    WalkPath,
    WalkSeed,
    build_adjacency,
    build_reverse_adjacency,
    walk,
)
from app.incremental.match_config import (
    cap_upstream_chapters,
    load_upstream_config,
    upstream_walk_config,
)


@dataclass(frozen=True)
class ScopeExpansion:
    """一次范围扩散的完整结果。

    | 字段 | 含义 |
    |---|---|
    | `root_chapter_ids` | 分析根（用户勾选的章节），保持传入顺序 |
    | `downstream_paths` | 章节 id → 传导链（**根 → 章**），只含下游命中章节 |
    | `upstream_paths` | 章节 id → 传导链（**引用方 → 根**），只含上游命中章节 |
    | `upstream_truncated` | 是否有根的上游命中被截断（闸③） |
    | `graph_snapshot_missing` | 分析记录没绑图快照 → **只跑 Diff 不跑扩散** |

    **`downstream_paths` / `upstream_paths` 的键是「被命中的章节」**，
    链里含根。根自己**不在**两个字典里（它是种子，不是命中结果）。
    """

    root_chapter_ids: tuple[int, ...]
    downstream_paths: dict[int, tuple[int, ...]] = field(default_factory=dict)
    upstream_paths: dict[int, tuple[int, ...]] = field(default_factory=dict)
    upstream_truncated: bool = False
    graph_snapshot_missing: bool = False

    @property
    def scope_chapter_ids(self) -> tuple[int, ...]:
        """本轮参与分析的**全部**章节（根 + 下游 + 上游）。

        顺序：先根（按用户勾选顺序），再下游（按跳数、章节 id），最后上游。
        **确定性**——同一份图两次跑出来的顺序必须一致，否则 Prompt 会漂移。
        """
        downstream = sorted(
            self.downstream_paths, key=lambda cid: (len(self.downstream_paths[cid]), cid)
        )
        upstream = sorted(
            self.upstream_paths, key=lambda cid: (len(self.upstream_paths[cid]), cid)
        )
        seen: set[int] = set()
        ordered: list[int] = []
        for chapter_id in (*self.root_chapter_ids, *downstream, *upstream):
            if chapter_id in seen:
                continue
            seen.add(chapter_id)
            ordered.append(chapter_id)
        return tuple(ordered)

    def path_for(self, chapter_id: int) -> tuple[int, ...] | None:
        """某章节的传导链（下游或上游）；根自己与未命中章节返回 `None`。"""
        return self.downstream_paths.get(chapter_id) or self.upstream_paths.get(
            chapter_id
        )

    def direction_for(self, chapter_id: int) -> str | None:
        """传导方向：`downstream` / `upstream`；根自己与未命中章节返回 `None`。"""
        if chapter_id in self.downstream_paths:
            return "downstream"
        if chapter_id in self.upstream_paths:
            return "upstream"
        return None


def _chain_ids(path: WalkPath) -> tuple[int, ...]:
    """把一条路径的边链还原成章节 id 序列。

    `WalkPath.chain` 是**从种子累积**的边链（`walk` 里 `new_chain = chain + (edge,)`），
    所以链上的第一个 `from_chapter_id` 就是种子，最后一个 `to_chapter_id` 是终点。
    """
    if not path.chain:
        return (path.from_chapter_id, path.to_chapter_id)
    return (path.chain[0].from_chapter_id, *(edge.to_chapter_id for edge in path.chain))


def _merge_best(
    paths: dict[int, tuple[int, ...]],
    confidence: dict[int, Decimal],
    chapter_id: int,
    chain: tuple[int, ...],
    path_confidence: Decimal,
) -> None:
    """同一章节被多条路径命中时，保留**置信度最高**的那条。

    置信度相同则保留**先到的那条**（`walk` 的路径顺序是 `(hops, to, from)`，
    确定性）——同一条链被写两次不会让结果抖动。
    """
    current_confidence = confidence.get(chapter_id)
    if current_confidence is None or path_confidence > current_confidence:
        paths[chapter_id] = chain
        confidence[chapter_id] = path_confidence


def expand_scope(
    session: Session,
    *,
    target_graph_snapshot_id: int | None,
    root_chapter_ids: list[int],
) -> ScopeExpansion:
    """扩散分析范围（下游 + 上游）。

    **图快照缺失 → 只跑 Diff，不跑扩散**（plan §5.3 的降级行）：
    `graph_snapshot_missing=True`，`downstream_paths` / `upstream_paths` 为空。
    """
    roots = tuple(dict.fromkeys(root_chapter_ids))
    if target_graph_snapshot_id is None:
        return ScopeExpansion(
            root_chapter_ids=roots,
            graph_snapshot_missing=True,
        )

    base = load_diffusion_config(session)
    upstream_config = load_upstream_config(session)

    edges = load_snapshot_edges(session, target_graph_snapshot_id)
    adjacency = build_adjacency(edges, base)
    reverse_adjacency = build_reverse_adjacency(edges, base)

    # ---- 下游：根 → 章（3 跳，沿用旧链路口径）----
    downstream_paths: dict[int, tuple[int, ...]] = {}
    downstream_confidence: dict[int, Decimal] = {}
    downstream = walk(
        adjacency,
        [WalkSeed(chapter_id=chapter_id) for chapter_id in roots],
        base,
    )
    for path in downstream.paths:
        if path.to_chapter_id in roots:
            continue
        _merge_best(
            downstream_paths,
            downstream_confidence,
            path.to_chapter_id,
            _chain_ids(path),
            path.path_confidence,
        )

    # ---- 上游：引用方 → 根（1~2 跳，闸① 已在配置层钳制）----
    upstream_paths: dict[int, tuple[int, ...]] = {}
    upstream_confidence: dict[int, Decimal] = {}
    upstream_truncated = False
    if upstream_config.enabled:
        upstream_walk = upstream_walk_config(base, upstream_config)
        for root in roots:
            result = walk(
                reverse_adjacency,
                [WalkSeed(chapter_id=root)],
                upstream_walk,
            )
            hit_ids = [
                path.to_chapter_id
                for path in result.paths
                if path.to_chapter_id != root and path.to_chapter_id not in roots
            ]
            kept, truncated = cap_upstream_chapters(
                hit_ids,
                limit=upstream_config.max_chapters_per_root,
            )
            upstream_truncated = upstream_truncated or truncated
            kept_set = set(kept)
            for path in result.paths:
                if path.to_chapter_id not in kept_set:
                    continue
                # 反向遍历的链要**翻回来**：事实方向是「引用方 → 根」
                _merge_best(
                    upstream_paths,
                    upstream_confidence,
                    path.to_chapter_id,
                    tuple(reversed(_chain_ids(path))),
                    path.path_confidence,
                )

    return ScopeExpansion(
        root_chapter_ids=roots,
        downstream_paths=downstream_paths,
        upstream_paths=upstream_paths,
        upstream_truncated=upstream_truncated,
        graph_snapshot_missing=False,
    )


__all__ = [
    "ScopeExpansion",
    "expand_scope",
]
