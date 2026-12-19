"""分析范围扩散：下游 3 跳 / 上游 1~2 跳（15 期 T236 · AC-381 ~ AC-384）。

| AC | 内容 |
|---|---|
| AC-381 | 根章被其它章节引用 → **上游**方向命中那些引用方章节 |
| AC-382 | 上游跳数钳制 1~2（配置层已锁，这里验「配置层与本模块的配合」） |
| AC-383 | 上游路径置信度 < 0.5 → 该路径**被丢弃**，不产生受影响章节 |
| AC-384 | 单根上游命中 > 50 → **截断**并给出截断标记 |

**这个文件守什么**

1. **方向不能反**：下游链是「根 → 章」，上游链是「**引用方 → 根**」
   （事实方向）——反了会让前端拼出「谁引用了我」的反向链。
2. **闸② 只能用 `paths` 不能用 `visited`**：弱路径的终点仍在 `visited` 里，
   用 `visited` 派生章节等于让闸② 形同虚设。
3. **闸③ 逐根截断**：口径是「**单个分析根**的上游命中 > 50」。
4. **图快照缺失 → 只跑 Diff 不跑扩散**（降级不阻断）。
"""

from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.common.graph_snapshot import SnapshotEdge
from app.incremental.match_config import KEY_UPSTREAM_MAX_HOPS
from app.incremental.match_scope import expand_scope
from app.models.chapter_graph import ChapterGraphSnapshot
from app.models.chapter_link import DocumentChapterLink
from tests.incremental.helpers import make_document_version, make_project, make_user


def _snapshot(db: Session, project, admin, version, edges: list[SnapshotEdge]) -> int:
    """建一张图快照并返回它的 id。

    **用真实的 `create_or_reuse`**：它会同时写快照头与快照明细——
    只建头的话 `load_snapshot_edges` 读出来是空的，测试会「全绿但没测到东西」。
    """
    from app.common.graph_snapshot import create_or_reuse

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
        edges=edges,
    )
    return snapshot.id


def _edge(from_id: int, to_id: int, *, link_type="references", confidence="0.90"):
    return SnapshotEdge(
        from_chapter_id=from_id,
        to_chapter_id=to_id,
        entity=None,
        link_type=link_type,
        confidence=Decimal(confidence),
        source="rule",
        source_link_id=None,
    )


def _chain(db: Session):
    """一条最小链路：管理员 + 项目 + 文档版本（快照要挂版本）。"""
    admin = make_user(db)
    project = make_project(db)
    _document, version, _chapters = make_document_version(
        db, project, admin, chapters=[("1 登录", "账号密码登录。")]
    )
    return admin, project, version


@pytest.fixture(autouse=True)
def _clean_settings_cache():
    """清 `system_settings` 的进程内缓存（否则跨用例污染）。"""
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


def _set_upstream_hops(db: Session, hops: int) -> None:
    """设置上游跳数（默认 1 跳；2 跳要显式开）。"""
    from app.common.settings import set_setting

    set_setting(db, KEY_UPSTREAM_MAX_HOPS, hops)


# ---------------------------------------------------------------- 方向
def test_downstream_chain_is_root_to_chapter(db: Session):
    """下游链是「根 → 章」。"""
    admin, project, version = _chain(db)
    edges = [_edge(10, 20), _edge(20, 30)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.downstream_paths[20] == (10, 20)
    assert result.downstream_paths[30] == (10, 20, 30)
    assert result.direction_for(20) == "downstream"


def test_upstream_chain_is_referrer_to_root(db: Session):
    """上游链是「**引用方 → 根**」（事实方向，不能反）。"""
    admin, project, version = _chain(db)
    _set_upstream_hops(db, 2)
    # 30 引用 20，20 引用 10 → 根 10 的上游是 20（1 跳）与 30（2 跳）
    edges = [_edge(30, 20), _edge(20, 10)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.upstream_paths[20] == (20, 10)
    assert result.upstream_paths[30] == (30, 20, 10)
    assert result.direction_for(20) == "upstream"


def test_upstream_default_is_one_hop(db: Session):
    """默认**只 1 跳**（最保守）：2 跳的引用方不命中。"""
    admin, project, version = _chain(db)
    edges = [_edge(30, 20), _edge(20, 10)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert 20 in result.upstream_paths
    assert 30 not in result.upstream_paths


def test_ac_381_upstream_hits_referencing_chapters(db: Session):
    """AC-381：根章被引用 → 上游命中引用方章节。"""
    admin, project, version = _chain(db)
    edges = [_edge(99, 10)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert 99 in result.upstream_paths
    assert result.upstream_paths[99] == (99, 10)
    # 下游不受上游影响
    assert result.downstream_paths == {}


def test_root_itself_is_not_a_hit(db: Session):
    """根自己**不是**命中结果（它是种子）。"""
    admin, project, version = _chain(db)
    edges = [_edge(10, 20)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert 10 not in result.downstream_paths
    assert 10 not in result.upstream_paths
    assert result.direction_for(10) is None
    assert result.path_for(10) is None


# ---------------------------------------------------------------- 闸③ 截断
def test_ac_384_upstream_truncated(db: Session):
    """AC-384：单根上游命中 > 50 → 截断 + 标记。"""
    admin, project, version = _chain(db)
    edges = [_edge(100 + i, 10) for i in range(60)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.upstream_truncated is True
    assert len(result.upstream_paths) == 50


def test_ac_384_exactly_50_not_truncated(db: Session):
    """恰好 50 → 不截断。"""
    admin, project, version = _chain(db)
    edges = [_edge(100 + i, 10) for i in range(50)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.upstream_truncated is False
    assert len(result.upstream_paths) == 50


def test_ac_384_truncation_keeps_nearer_hops(db: Session):
    """截断保留**跳数更近**的（1 跳优先于 2 跳）。"""
    admin, project, version = _chain(db)
    edges = [_edge(100 + i, 10) for i in range(60)]
    edges += [_edge(500 + i, 300) for i in range(5)]
    edges += [_edge(300, 10)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.upstream_truncated is True
    # 1 跳的 60 个里保留 50 个；2 跳的 300 被挤出
    assert 300 not in result.upstream_paths


# ---------------------------------------------------------------- 闸② 置信度
def test_ac_383_weak_upstream_path_dropped(db: Session):
    """AC-383：上游路径置信度 < 0.5 → 丢弃，不产生受影响章节。"""
    admin, project, version = _chain(db)
    edges = [_edge(99, 10, confidence="0.30")]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert 99 not in result.upstream_paths
    assert result.upstream_paths == {}


def test_ac_383_strong_upstream_path_kept(db: Session):
    admin, project, version = _chain(db)
    edges = [_edge(99, 10, confidence="0.80")]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert 99 in result.upstream_paths


def test_ac_383_multiplied_confidence_dropped(db: Session):
    """0.8 × 0.5 = 0.40 < 0.5 → 走 2 跳到 99 的那条路径被丢弃。

    **注意 50 仍然命中**：它有一条**直接的 1 跳边**（置信度 0.50，恰好等于
    阈值 → 保留）。闸② 过滤的是**路径**不是**章节**——同一章节有别的路径
    够强就该出现。这个区别正是「阈值不参与剪枝」的语义。
    """
    admin, project, version = _chain(db)
    _set_upstream_hops(db, 2)
    edges = [_edge(99, 50, confidence="0.80"), _edge(50, 10, confidence="0.50")]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    # 2 跳路径（0.8 × 0.5 = 0.40）被丢弃 → 99 不命中
    assert 99 not in result.upstream_paths
    # 1 跳路径（0.50，恰好等于阈值）保留 → 50 命中
    assert 50 in result.upstream_paths
    assert result.upstream_paths[50] == (50, 10)


# ---------------------------------------------------------------- 降级
def test_missing_snapshot_skips_diffusion(db: Session):
    """图快照缺失 → **只跑 Diff 不跑扩散**，降级不阻断。"""
    admin, project, version = _chain(db)

    result = expand_scope(
        db, target_graph_snapshot_id=None, root_chapter_ids=[10]
    )

    assert result.graph_snapshot_missing is True
    assert result.downstream_paths == {}
    assert result.upstream_paths == {}
    assert result.root_chapter_ids == (10,)


# ---------------------------------------------------------------- 范围聚合
def test_scope_chapter_ids_order_is_deterministic(db: Session):
    """范围顺序确定：根 → 下游 → 上游。"""
    admin, project, version = _chain(db)
    edges = [_edge(10, 20), _edge(99, 10)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.scope_chapter_ids == (10, 20, 99)
    # 同样的输入跑两次结果一致
    again = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )
    assert again.scope_chapter_ids == result.scope_chapter_ids


def test_scope_dedupes_roots(db: Session):
    admin, project, version = _chain(db)
    snapshot_id = _snapshot(db, project, admin, version, [])

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10, 10, 20]
    )

    assert result.root_chapter_ids == (10, 20)


def test_mentions_entity_edge_is_not_a_graph_edge(db: Session):
    """`mentions_entity` 指向实体不是章节 → 不参与扩散（与正向口径一致）。"""
    admin, project, version = _chain(db)
    edges = [
        SnapshotEdge(
            from_chapter_id=10,
            to_chapter_id=20,
            entity="某个实体",
            link_type="mentions_entity",
            confidence=Decimal("0.90"),
            source="rule",
            source_link_id=None,
        )
    ]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.downstream_paths == {}


# ---------------------------------------------------------------- 逐跳明细（T261.1 · P0-3）
def test_hops_for_downstream_aligns_with_path_for(db: Session):
    """**逐跳明细与链逐位对齐**（长度一致、章节 id 一一对应）。"""
    admin, project, version = _chain(db)
    edges = [_edge(10, 20, confidence="0.90"), _edge(20, 30, confidence="0.50")]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    chain = result.path_for(30)
    hops = result.hops_for(30)
    assert chain == (10, 20, 30)
    assert hops is not None
    assert len(hops) == len(chain)
    assert [item["chapter_id"] for item in hops] == list(chain)
    # 根自己那一跳 = 1.0（还没走边）
    assert hops[0]["confidence"] == Decimal("1.0")
    # 末位 = 整条链的连乘值（0.90 × 0.50）
    assert hops[-1]["confidence"] == Decimal("0.45")
    # 逐跳是**累计**值
    assert hops[1]["confidence"] == Decimal("0.90")
    # 方向随链
    assert {item["direction"] for item in hops} == {"downstream"}


def test_hops_for_upstream_is_reversed_with_chain(db: Session):
    """**上游链与逐跳明细一起翻**（事实方向「引用方 → 根」）。

    置信度取 0.90 / 0.80（连乘 0.72 ≥ 闸② 的 0.50）——
    低于 0.50 的路径会被闸② 丢弃（那是既有语义，见 `test_ac_383_*`）。
    """
    admin, project, version = _chain(db)
    _set_upstream_hops(db, 2)
    edges = [_edge(30, 20, confidence="0.90"), _edge(20, 10, confidence="0.80")]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    chain = result.path_for(30)
    hops = result.hops_for(30)
    assert chain == (30, 20, 10)
    assert hops is not None
    assert [item["chapter_id"] for item in hops] == list(chain)
    # 引用方那一端 = **整条链**的连乘值（0.80 × 0.90），根那一端 = 1.0
    assert hops[0]["confidence"] == Decimal("0.72")
    assert hops[-1]["confidence"] == Decimal("1.0")
    assert {item["direction"] for item in hops} == {"upstream"}


def test_hops_for_returns_none_for_root_and_unhit(db: Session):
    """根自己与未命中章节 → **`None`**（不是空元组）。"""
    admin, project, version = _chain(db)
    edges = [_edge(10, 20)]
    snapshot_id = _snapshot(db, project, admin, version, edges)

    result = expand_scope(
        db, target_graph_snapshot_id=snapshot_id, root_chapter_ids=[10]
    )

    assert result.hops_for(10) is None
    assert result.hops_for(99) is None


def test_hops_for_missing_snapshot_is_none(db: Session):
    """图快照缺失（降级）→ `hops_for` 返回 `None`（不是空元组）。"""
    admin, project, version = _chain(db)

    result = expand_scope(
        db, target_graph_snapshot_id=None, root_chapter_ids=[10]
    )

    assert result.hops_for(20) is None
