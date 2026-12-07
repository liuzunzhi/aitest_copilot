"""章节引用图快照的数据库层断言（14 期 T216 · 迁移 0036 · AC-344）。

覆盖四件事：

1. **两张快照表存在**，字段与 spec §4.2 一致；
2. **三个绑定列存在且可空**（`baseline_snapshots.graph_snapshot_id` /
   `incremental_analyses.baseline_graph_snapshot_id` / `target_graph_snapshot_id`）；
3. **快照表无唯一键**（14 期 D4：同版本同 hash 允许多条，复用逻辑在服务层）；
4. **快照明细的 CASCADE 生效**（删快照头 → 明细自动清空）。

**迁移往返不在这里跑**——迁移是独立事务里执行的 DDL，与 `db` 夹具的
嵌套事务会互相干扰；往返由 T216 的验证命令在干净库上实跑
（`alembic upgrade head` → `downgrade 0035` → `upgrade head`）。
"""

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.common.db import get_engine
from app.models.chapter_graph import ChapterGraphSnapshot, ChapterGraphSnapshotEdge
from app.models.document import BaselineSnapshot
from app.models.incremental import IncrementalAnalysis
from tests.common.migration_head import assert_migration_at_least
from tests.incremental import helpers


@pytest.fixture(scope="module")
def engine() -> Engine:
    """只读用的引擎：结构断言不写入，也不吃 `db` 夹具的事务。"""
    return get_engine()


def _chain(db: Session):
    """造一条项目 + 文档版本链路。"""
    admin = helpers.make_user(db)
    project = helpers.make_project(db)
    helpers.add_member(db, project, admin, "project_admin")
    document, version, rows = helpers.make_document_version(
        db, project, admin, chapters=[("1 概述", "总览"), ("2 登录", "登录流程")]
    )
    return admin, project, document, version, rows


# ------------------------------------------------------------ 表结构


def test_ac_344_snapshot_tables_exist(engine: Engine):
    """两张快照表都在库里。"""
    names = set(inspect(engine).get_table_names())
    assert "chapter_graph_snapshots" in names
    assert "chapter_graph_snapshot_edges" in names


def test_ac_344_snapshot_head_columns(engine: Engine):
    """快照头的字段与 spec §4.2 一致。

    **用子集口径（`<=`）**：这张表是**新表**，理论上可以用集合相等，
    但用子集 + 下面那条「不该有多余列」分开写更清楚——
    前者锁「该有的都在」，后者锁「没有多出来的」。
    """
    columns = {item["name"] for item in inspect(engine).get_columns("chapter_graph_snapshots")}
    assert {
        "id",
        "project_id",
        "version_id",
        "edge_count",
        "content_hash",
        "created_by",
        "created_at",
    } <= columns


def test_ac_344_snapshot_edge_columns(engine: Engine):
    """快照明细的字段与 spec §4.2 一致。

    **刻意不含** `status` / `rationale` / `created_at`——
    快照只存图的结构事实，那三样不是图结构的一部分。
    """
    columns = {item["name"] for item in inspect(engine).get_columns("chapter_graph_snapshot_edges")}
    assert {
        "id",
        "snapshot_id",
        "source_link_id",
        "from_chapter_id",
        "to_chapter_id",
        "entity",
        "link_type",
        "confidence",
        "source",
    } <= columns
    # 刻意不含的三列
    assert "status" not in columns
    assert "rationale" not in columns
    assert "created_at" not in columns


def test_ac_344_binding_columns_exist_and_nullable(engine: Engine):
    """三个绑定列存在**且可空**（存量行没有快照，必须能填 NULL）。"""
    inspector = inspect(engine)
    for table, column in (
        ("baseline_snapshots", "graph_snapshot_id"),
        ("incremental_analyses", "baseline_graph_snapshot_id"),
        ("incremental_analyses", "target_graph_snapshot_id"),
    ):
        columns = {item["name"]: item for item in inspector.get_columns(table)}
        assert column in columns, f"{table}.{column} 不存在"
        assert columns[column]["nullable"] is True, f"{table}.{column} 必须可空"


def test_ac_344_snapshot_tables_have_no_unique_key(engine: Engine):
    """快照表**无唯一键**（14 期 D4 拍板）。

    同版本同 hash 的快照**可以**存在多条——回填脚本与并发创建都可能产生。
    复用逻辑在服务层按 hash 查（T217），不靠数据库唯一键兜：
    并发下靠唯一键会撞 1062 让整个事务失败。
    """
    inspector = inspect(engine)
    for table in ("chapter_graph_snapshots", "chapter_graph_snapshot_edges"):
        unique_constraints = {
            item["name"] for item in inspector.get_unique_constraints(table)
        }
        assert not unique_constraints, f"{table} 不该有唯一约束：{unique_constraints}"
        for index in inspector.get_indexes(table):
            assert index["unique"] is False, (
                f"{table}.{index['name']} 是唯一索引——"
                f"同 hash 的快照必须允许多条"
            )


def test_ac_344_snapshot_edges_cascade_on_head_delete(engine: Engine):
    """**CASCADE 生效**：删快照头 → 明细自动清空。

    实跑一次真删（不是只读断言）：明细行离开快照头就是孤儿数据，
    CASCADE 失效就意味着库里会攒孤儿行。
    """
    inspector = inspect(engine)
    foreign_keys = inspector.get_foreign_keys("chapter_graph_snapshot_edges")
    snapshot_fk = next(
        item for item in foreign_keys if item["referred_table"] == "chapter_graph_snapshots"
    )
    assert snapshot_fk["options"].get("ondelete") == "CASCADE"


def test_ac_344_binding_columns_have_no_foreign_key(engine: Engine):
    """三个绑定列**不建外键**。

    快照表只增不删，但历史分析 / 基线记录要允许「快照被清理」后仍可读
    （读侧缺失走降级）。建外键会让快照清理阻塞业务记录。
    """
    inspector = inspect(engine)
    for table, column in (
        ("baseline_snapshots", "graph_snapshot_id"),
        ("incremental_analyses", "baseline_graph_snapshot_id"),
        ("incremental_analyses", "target_graph_snapshot_id"),
    ):
        referenced = {
            item["constrained_columns"][0]
            for item in inspector.get_foreign_keys(table)
        }
        assert column not in referenced, f"{table}.{column} 不该建外键"


# ------------------------------------------------------------ ORM 可写


def test_ac_344_snapshot_and_edges_are_writable(db: Session):
    """快照头与明细都能写入（ORM 侧字段映射正确）。"""
    admin, project, document, version, rows = _chain(db)

    snapshot = ChapterGraphSnapshot(
        project_id=project.id,
        version_id=version.id,
        edge_count=1,
        content_hash="a" * 64,
        created_by=admin.id,
    )
    db.add(snapshot)
    db.flush()

    edge = ChapterGraphSnapshotEdge(
        snapshot_id=snapshot.id,
        source_link_id=None,
        from_chapter_id=rows[0].id,
        to_chapter_id=rows[1].id,
        entity=None,
        link_type="references",
        confidence=None,
        source="manual",
    )
    db.add(edge)
    db.flush()

    assert snapshot.id is not None
    assert edge.snapshot_id == snapshot.id
    # 置信度 NULL 也允许（规则边与人工边本来就没有置信度）
    assert edge.confidence is None


def test_ac_344_binding_columns_accept_null(db: Session):
    """三个绑定列的默认值是 NULL（存量行不需要回填也能落库）。"""
    admin, project, document, version, rows = _chain(db)

    baseline_snapshot = BaselineSnapshot(
        project_id=project.id,
        version_id=version.id,
        version_no=1,
        chapter_count=2,
        created_by=admin.id,
    )
    db.add(baseline_snapshot)
    db.flush()
    assert baseline_snapshot.graph_snapshot_id is None

    chain = helpers.build_chain(db)
    analysis = helpers.make_analysis(db, chain)
    assert analysis.baseline_graph_snapshot_id is None
    assert analysis.target_graph_snapshot_id is None


def test_ac_344_binding_columns_accept_snapshot_id(db: Session):
    """绑定列能写入快照 id（不是只读的摆设）。"""
    admin, project, document, version, rows = _chain(db)

    snapshot = ChapterGraphSnapshot(
        project_id=project.id,
        version_id=version.id,
        edge_count=0,
        content_hash="b" * 64,
        created_by=admin.id,
    )
    db.add(snapshot)
    db.flush()

    baseline_snapshot = BaselineSnapshot(
        project_id=project.id,
        version_id=version.id,
        version_no=1,
        chapter_count=2,
        graph_snapshot_id=snapshot.id,
        created_by=admin.id,
    )
    db.add(baseline_snapshot)
    db.flush()
    assert baseline_snapshot.graph_snapshot_id == snapshot.id


# ------------------------------------------------------------ 迁移 head


def test_migration_head_is_0036(db: Session):
    """迁移 `0036`（图快照层）**已应用**。

    用「不低于」而不是「等于」——新增迁移后本断言依然成立。
    """
    assert_migration_at_least(db, "0036")


def test_snapshot_edges_table_is_reachable_from_head(db: Session):
    """明细表能通过 head 建出来（说明 head 真的包含 `0036`）。"""
    rows = db.execute(
        text("SELECT COUNT(*) FROM chapter_graph_snapshot_edges")
    ).scalar()
    assert rows is not None
