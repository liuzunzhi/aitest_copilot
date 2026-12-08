"""图快照的创建 / 复用与 hash 确定性（14 期 T217 · AC-345 / AC-346）。

覆盖三条用户诉求背后的机制：

| AC | 内容 |
|---|---|
| AC-345 | 同图连续两次创建 → **复用**同一快照 id，`edge_count` 与 `content_hash` 相同 |
| AC-346 | hash **确定性**：不同查询顺序、含 `NULL` 置信度、`Decimal('0.8')` 与 `Decimal('0.80')` → 同 hash；回填脚本跑两次不新增行 |

**为什么 hash 确定性是硬要求**

「同 hash 复用快照」是 D4 拍板的机制。hash 不确定 → 复用永远命中不了
→ 每次分析都新建一条快照 → 快照表无限膨胀，
而且「图没变」这件事无法被机器识别。

**最容易踩的坑**：`str(Decimal('0.8'))` 是 `'0.8'`、
`str(Decimal('0.80'))` 是 `'0.80'`——同一语义两种写法，
直接拿去算 hash 会算出两个值。必须统一 `f"{value:.2f}"`。
"""

from __future__ import annotations

import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.graph_snapshot import (
    SnapshotEdge,
    canonical_rows,
    content_hash,
    create_or_reuse,
    load_active_edges,
    load_snapshot_edges,
)
from app.models.chapter_graph import ChapterGraphSnapshot, ChapterGraphSnapshotEdge
from app.models.chapter_link import DocumentChapterLink
from tests.incremental import helpers

ROOT = Path(__file__).resolve().parents[2]


def _chain(db: Session):
    """造一条项目 + 文档版本链路（含两个章节）。"""
    admin = helpers.make_user(db)
    project = helpers.make_project(db)
    helpers.add_member(db, project, admin, "project_admin")
    document, version, rows = helpers.make_document_version(
        db,
        project,
        admin,
        chapters=[("1 概述", "总览"), ("2 登录", "登录流程"), ("3 支付", "支付流程")],
    )
    return admin, project, document, version, rows


def _link(
    db: Session,
    version,
    rows,
    admin,
    *,
    link_type: str = "references",
    source: str = "manual",
    status: str = "approved",
    confidence: Decimal | None = None,
    to_chapter: int = 1,
    entity: str | None = None,
) -> DocumentChapterLink:
    """插入一条边（不 commit，交由 db 夹具回滚）。

    `to_chapter` 是**目标章节在 `rows` 里的下标**（默认第 2 章）。
    传 `entity` 时目标改为实体名、`to_chapter_id` 置 NULL——
    两者必须二选一（`ck_chlinks_target` 是 XOR 约束）。
    """
    link = DocumentChapterLink(
        version_id=version.id,
        from_chapter_id=rows[0].id,
        to_chapter_id=None if entity is not None else rows[to_chapter].id,
        link_type=link_type,
        entity=entity,
        confidence=confidence,
        source=source,
        status=status,
        created_by=admin.id,
    )
    db.add(link)
    db.flush()
    return link


def _edge(
    from_id: int = 1,
    to_id: int | None = 2,
    entity: str | None = None,
    link_type: str = "references",
    confidence: Decimal | None = None,
    source: str = "manual",
) -> SnapshotEdge:
    """构造一条 `SnapshotEdge`（不落库，用于纯函数测试）。"""
    return SnapshotEdge(
        from_chapter_id=from_id,
        to_chapter_id=to_id,
        entity=entity,
        link_type=link_type,
        confidence=confidence,
        source=source,
    )


# ------------------------------------------------------------ AC-346 hash 确定性


def test_ac_346_hash_is_independent_of_order():
    """**同图不同顺序 → 同 hash**。

    这是 hash 确定性的核心：查询顺序（`ORDER BY id` 与否、
    不同 SQL 计划）不能影响结果。
    """
    edges = [
        _edge(from_id=1, to_id=2),
        _edge(from_id=1, to_id=3),
        _edge(from_id=2, to_id=3),
    ]
    reversed_edges = list(reversed(edges))

    assert content_hash(edges) == content_hash(reversed_edges)


def test_ac_346_decimal_scale_does_not_change_hash():
    """**`Decimal('0.8')` 与 `Decimal('0.80')` → 同 hash**。

    `str(Decimal('0.8'))` 是 `'0.8'`、`str(Decimal('0.80'))` 是 `'0.80'`——
    同一语义两种写法。必须统一 `f"{value:.2f}"` 才能收敛。
    """
    a = _edge(confidence=Decimal("0.8"))
    b = _edge(confidence=Decimal("0.80"))

    assert str(a.confidence) != str(b.confidence), "前提：两种写法确实不同"
    assert content_hash([a]) == content_hash([b])


def test_ac_346_null_confidence_is_stable():
    """**含 `NULL` 置信度 → hash 稳定**（不抛异常、不随调用变化）。"""
    edges = [_edge(confidence=None), _edge(from_id=2, confidence=None)]

    assert content_hash(edges) == content_hash(list(reversed(edges)))
    # NULL 归一成 JSON null，不是字符串 "NULL"
    rows = canonical_rows(edges)
    assert rows[0]["confidence"] is None


def test_ac_346_decimal_serialization_does_not_raise():
    """`Decimal` 不会让 `json.dumps` 抛 `TypeError`。

    直接 `json.dumps(Decimal('0.8'))` 会抛
    `Object of type Decimal is not JSON serializable`——
    必须先转字符串。
    """
    # 能算出 hash 就说明序列化没炸（内容函数内部走 json.dumps）
    digest = content_hash([_edge(confidence=Decimal("0.85"))])

    assert len(digest) == 64
    assert all(char in "0123456789abcdef" for char in digest)


def test_ac_346_empty_graph_has_hash():
    """空图也有 hash（**空快照 ≠ 缺失快照**，spec §3.8）。"""
    digest = content_hash([])

    assert len(digest) == 64
    # 空图与「有一条边的图」hash 必须不同
    assert digest != content_hash([_edge()])


def test_ac_346_entity_and_chapter_target_normalized():
    """`to_chapter_id=None` 与 `entity` 归一后排序稳定。

    实体型边的 `to_chapter_id` 是 NULL——排序时必须归一成 `-1`，
    否则 `None` 与整数比较会抛 `TypeError`。
    """
    edges = [
        _edge(from_id=1, to_id=None, entity="退款审核", link_type="mentions_entity"),
        _edge(from_id=1, to_id=2, link_type="references"),
    ]

    rows = canonical_rows(edges)

    # 实体型边排在前（to_chapter_id 归一为 -1）
    assert rows[0]["entity"] == "退款审核"
    assert rows[0]["to_chapter_id"] is None
    assert rows[1]["to_chapter_id"] == 2


def test_ac_346_hash_does_not_include_id_or_timestamp():
    """hash **不含** id / 时间戳 / 标题（只含图的结构）。

    边被重新插入（id 变了）但图结构没变 → hash 必须不变。
    """
    with_id = SnapshotEdge(
        from_chapter_id=1,
        to_chapter_id=2,
        entity=None,
        link_type="references",
        confidence=None,
        source="manual",
        source_link_id=999,
    )
    without_id = _edge()

    assert content_hash([with_id]) == content_hash([without_id])


# ------------------------------------------------------------ AC-345 创建与复用


def test_ac_345_create_snapshot_records_edges(db: Session):
    """建快照 → 明细表里躺着同样的边。"""
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin, confidence=Decimal("0.80"))
    _link(db, version, rows, admin, to_chapter=2, link_type="depends_on")

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    assert snapshot.edge_count == 2
    edges = load_snapshot_edges(db, snapshot.id)
    assert len(edges) == 2
    assert {edge.link_type for edge in edges} == {"references", "depends_on"}


def test_ac_345_second_create_reuses_same_snapshot(db: Session):
    """**连续两次创建 → 复用同一快照 id**（D4）。"""
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin)

    first = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )
    second = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    assert second.id == first.id
    assert second.content_hash == first.content_hash
    assert second.edge_count == first.edge_count
    # 库里只有一条快照
    count = db.scalar(
        select(func.count()).select_from(ChapterGraphSnapshot)
    )
    assert count == 1


def test_ac_345_new_edge_creates_new_snapshot(db: Session):
    """**图变了 → 建新快照**（不是复用旧的）。"""
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin)

    first = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    # 改图：多一条边
    _link(db, version, rows, admin, to_chapter=2, link_type="depends_on")
    second = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    assert second.id != first.id
    assert second.content_hash != first.content_hash
    assert second.edge_count == 2
    # 旧快照的明细**不受影响**（COW：改图不触碰已有快照）
    assert len(load_snapshot_edges(db, first.id)) == 1


def test_ac_345_only_approved_edges_are_snapshotted(db: Session):
    """只快照 **approved** 边——`pending` 与 `voided` 不是有效事实。"""
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin, status="approved")
    _link(db, version, rows, admin, to_chapter=2, status="pending")
    _link(db, version, rows, admin, to_chapter=2, status="voided", link_type="depends_on")

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    assert snapshot.edge_count == 1
    edges = load_snapshot_edges(db, snapshot.id)
    assert len(edges) == 1
    assert edges[0].link_type == "references"


def test_ac_345_snapshot_edges_keep_original_confidence(db: Session):
    """明细里**原样保留**置信度（不归一成 1.0）。

    归一是消费侧的事（`graph_walk` 遍历时处理）——
    快照要忠实记录「当时那个值」。
    """
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin, confidence=Decimal("0.65"))

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    edges = load_snapshot_edges(db, snapshot.id)
    assert edges[0].confidence == Decimal("0.65")


def test_ac_345_load_snapshot_edges_is_single_query(db: Session):
    """`load_snapshot_edges` **一次查完**（禁止 N+1）。

    用查询次数验证：塞 3 条边，取出来只应该发**一条** SELECT。
    """
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin)
    _link(db, version, rows, admin, to_chapter=2, link_type="depends_on")
    _link(db, version, rows, admin, to_chapter=2, link_type="references")

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )
    db.flush()

    from sqlalchemy import event

    statements: list[str] = []

    def _count(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001
        statements.append(statement)

    event.listen(db.get_bind(), "before_cursor_execute", _count)
    try:
        edges = load_snapshot_edges(db, snapshot.id)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", _count)

    assert len(edges) == 3
    assert len(statements) == 1, f"应该只发一条 SELECT，实际发了 {len(statements)} 条"


def test_ac_345_load_snapshot_edges_is_ordered(db: Session):
    """快照边按 `id` 排序（同一快照每次读出来的顺序一致）。"""
    admin, project, document, version, rows = _chain(db)
    for idx in range(3):
        _link(db, version, rows, admin, to_chapter=idx % 3, link_type="depends_on")

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    first = load_snapshot_edges(db, snapshot.id)
    second = load_snapshot_edges(db, snapshot.id)

    assert [edge.source_link_id for edge in first] == [
        edge.source_link_id for edge in second
    ]


# ------------------------------------------------------------ 回填脚本幂等


def _make_baseline_with_edges(db: Session):
    """造一条基线快照 + 它的版本 + 两条边。

    **基线快照直接建 ORM 行**——`documents/service.py::activate_version`
    已在 14 期 T221-1 接上快照服务（确认生效时建图快照并绑定），
    但那会在确认时建出**空快照**（确认时图还没抽边），
    与本用例「两条边的图」前提冲突；这里直接造行，
    好让回填脚本面对的是「有边但没绑定」的存量形态。
    """
    from app.models.document import BaselineSnapshot

    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin, confidence=Decimal("0.80"))
    _link(db, version, rows, admin, to_chapter=2, link_type="depends_on")

    baseline = BaselineSnapshot(
        project_id=project.id,
        version_id=version.id,
        version_no=1,
        chapter_count=len(rows),
        created_by=admin.id,
    )
    db.add(baseline)
    db.flush()
    return admin, project, baseline, version, rows


def test_ac_346_backfill_binds_missing_snapshots(db: Session):
    """回填把缺绑定的基线快照补上 `graph_snapshot_id`。"""
    from scripts.backfill_graph_snapshots import backfill_snapshots

    _, _, baseline, _, _ = _make_baseline_with_edges(db)
    assert baseline.graph_snapshot_id is None

    processed, created, reused = backfill_snapshots(db)

    assert processed == 1
    assert created == 1
    assert reused == 0
    assert baseline.graph_snapshot_id is not None
    # 绑的快照里有两条边
    edges = load_snapshot_edges(db, baseline.graph_snapshot_id)
    assert len(edges) == 2


def test_ac_346_backfill_is_idempotent(db: Session):
    """**回填脚本跑两次不新增行**（AC-346）。

    第二层幂等保证在 `create_or_reuse`：同 `(version_id, content_hash)`
    复用已有快照 → 不新增图快照行。
    """
    from scripts.backfill_graph_snapshots import backfill_snapshots

    _, _, baseline, _, _ = _make_baseline_with_edges(db)

    backfill_snapshots(db)
    first_snapshot_id = baseline.graph_snapshot_id
    snapshots_after_first = db.scalar(
        select(func.count()).select_from(ChapterGraphSnapshot)
    )

    # 把绑定清掉，模拟「再来一次」（脚本只处理没绑定的行）
    baseline.graph_snapshot_id = None
    db.flush()

    processed, created, reused = backfill_snapshots(db)

    assert processed == 1
    assert created == 0, "同 hash 应复用已有快照，不该新建"
    assert reused == 1
    assert baseline.graph_snapshot_id == first_snapshot_id, "应指向同一条快照"
    assert (
        db.scalar(select(func.count()).select_from(ChapterGraphSnapshot))
        == snapshots_after_first
    )


def test_ac_346_backfill_skips_already_bound(db: Session):
    """已有绑定的基线快照**被跳过**（不覆盖、不重复处理）。"""
    from scripts.backfill_graph_snapshots import backfill_snapshots

    _, _, baseline, _, _ = _make_baseline_with_edges(db)

    backfill_snapshots(db)
    bound_id = baseline.graph_snapshot_id

    # 再跑一次：这次没有待处理的（都已绑定）
    processed, created, reused = backfill_snapshots(db)

    assert processed == 0
    assert created == 0
    assert baseline.graph_snapshot_id == bound_id


def test_backfill_script_runs_and_reports(db: Session):
    """回填脚本能跑通并输出统计（**独立进程**跑一次）。

    脚本是独立进程，看不到 `db` 夹具的事务——它处理的是**库里真实存在**的
    基线快照。干净库可能一条都没有，那也必须正常退出（退出码 0）。
    """
    import os
    import re

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "backfill_graph_snapshots.py")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ},
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert re.search(r"处理 \d+ 条基线快照", result.stdout), result.stdout


def test_backfill_script_dry_run_writes_nothing(db: Session):
    """`--dry-run` **不写库**（预演模式）。"""
    import os
    import re

    before = db.scalar(select(func.count()).select_from(ChapterGraphSnapshot))

    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "backfill_graph_snapshots.py"),
            "--dry-run",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ},
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert "预演模式" in result.stdout
    assert re.search(r"处理 \d+ 条基线快照", result.stdout), result.stdout

    db.expire_all()
    assert db.scalar(select(func.count()).select_from(ChapterGraphSnapshot)) == before


def test_backfill_dry_run_creates_no_snapshot(db: Session):
    """**预演模式绝不写库**（AC-346 的隐含要求）。

    真坑：`create_or_reuse` 会真的 INSERT 快照行。预演模式若调它，
    事务一提交数据就留下了——「预演」名不副实。
    """
    from scripts.backfill_graph_snapshots import backfill_snapshots

    _make_baseline_with_edges(db)
    before = db.scalar(select(func.count()).select_from(ChapterGraphSnapshot))

    processed, created, reused = backfill_snapshots(db, dry_run=True)

    assert processed == 1
    # 统计照给（「将新建」也算一条），但**库里不能多出行**
    assert created == 1
    assert reused == 0
    assert db.scalar(select(func.count()).select_from(ChapterGraphSnapshot)) == before


def test_snapshot_edge_count_matches_detail_rows(db: Session):
    """`edge_count` 与明细行数一致（冗余计数不能对不上）。"""
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin)
    _link(db, version, rows, admin, to_chapter=2)

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    detail_count = db.scalar(
        select(func.count())
        .select_from(ChapterGraphSnapshotEdge)
        .where(ChapterGraphSnapshotEdge.snapshot_id == snapshot.id)
    )
    assert snapshot.edge_count == detail_count


def test_load_active_edges_reads_only_approved(db: Session):
    """`load_active_edges` 只读 `approved` 边。"""
    admin, project, document, version, rows = _chain(db)
    _link(db, version, rows, admin, status="approved")
    _link(db, version, rows, admin, to_chapter=2, status="pending")
    _link(db, version, rows, admin, to_chapter=2, status="voided")

    edges = load_active_edges(db, version_id=version.id)

    assert len(edges) == 1
    assert edges[0].link_type == "references"


@pytest.mark.parametrize("edge_count", [0, 1, 5])
def test_snapshot_roundtrip_preserves_edge_count(db: Session, edge_count: int):
    """建快照 → 读回来，边数一致（0 条也成立——空快照是合法的）。"""
    admin, project, document, version, rows = _chain(db)
    for idx in range(edge_count):
        _link(db, version, rows, admin, to_chapter=idx % 3, link_type="depends_on")

    snapshot = create_or_reuse(
        db,
        project_id=project.id,
        version_id=version.id,
        created_by=admin.id,
    )

    assert snapshot.edge_count == edge_count
    assert len(load_snapshot_edges(db, snapshot.id)) == edge_count
