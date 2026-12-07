"""章节引用图的 COW 快照（14 期 T216 · 迁移 0036）

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-07

新建两张表 + 给两张既有表各加绑定列。

**为什么要有快照**

引用图的边是**可变的**（可编辑类型、可作废、可重抽）。而增量分析的结果
必须能回答「**当时**那张图长什么样」——否则改一次图，历史分析的结论就无法解释。

COW（copy-on-write）：**基线确认时**把当时的 `approved` 边复制一份存起来，
之后分析**只读快照**。改图、作废、重抽都不触碰已有快照。

**表结构**

| 表 | 角色 |
|---|---|
| `chapter_graph_snapshots` | 快照头：版本、时间、图的 hash、边数 |
| `chapter_graph_snapshot_edges` | 快照明细：快照里的每一条边（不可变） |

**三个绑定列一律不建外键**（14 期拍板）

`baseline_snapshots.graph_snapshot_id` /
`incremental_analyses.baseline_graph_snapshot_id` /
`incremental_analyses.target_graph_snapshot_id`

理由：快照表只增不删，但历史分析 / 基线记录需要允许「快照被清理」后仍可读
（读侧缺失即走 `snapshot_missing` 降级）。建外键会让快照清理阻塞业务记录。

**为什么明细表建外键且 CASCADE，而绑定列不建**

明细行**离开快照头就是孤儿**——它没有独立存在意义。
`ON DELETE CASCADE` 让「删快照头 → 明细自动清空」，不需要应用层手动删两处
（漏删就是孤儿数据）。而绑定列指向的是**可以消失**的历史引用，
快照被清理时业务记录必须还能留下（读侧走降级），所以不建外键。

**为什么快照表不加唯一键**

同版本同 hash 的快照**可以**存在多条（回填脚本、并发创建都可能产生）。
复用逻辑在服务层按 hash 查（T217），不靠数据库唯一键兜——
并发下靠唯一键会撞 1062 让整个事务失败（14 期 D4 拍板）。

**为什么 `project_id` 不建外键**

与既有审计表 `audit_logs` 同口径：项目可能被删，但快照必须留存
（历史分析要能追溯）。建外键会让删项目被快照阻塞。

**downgrade 直接删表删列**

本期是纯新增（表 + 列），没有其他表引用这三个绑定列
（它们不建外键），删掉不留下孤儿数据。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTS = {
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
}


def upgrade() -> None:
    # ------------------------------------------------------------------
    # ① 快照头表
    # ------------------------------------------------------------------
    op.create_table(
        "chapter_graph_snapshots",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column(
            "project_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="所属项目（不建外键，与审计表同口径）",
        ),
        sa.Column(
            "version_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="文档版本",
        ),
        sa.Column(
            "edge_count",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            comment="快照内的边数（冗余计数，便于快速判断空图）",
        ),
        sa.Column(
            "content_hash",
            sa.String(length=64),
            nullable=False,
            comment="图内容的确定性 SHA-256 指纹",
        ),
        sa.Column(
            "created_by",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="创建人",
        ),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
            comment="创建时间",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["version_id"], ["document_versions.id"], name="fk_cgsnaps_version"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_cgsnaps_creator"),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_cgsnaps_version_created",
        "chapter_graph_snapshots",
        ["version_id", "created_at"],
    )
    op.create_index(
        "idx_cgsnaps_project_version",
        "chapter_graph_snapshots",
        ["project_id", "version_id"],
    )

    # ------------------------------------------------------------------
    # ② 快照明细表
    # ------------------------------------------------------------------
    op.create_table(
        "chapter_graph_snapshot_edges",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column(
            "snapshot_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="所属快照头",
        ),
        sa.Column(
            "source_link_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="来源边 id（不建外键：边可能被系统幂等清理，快照要能独立留存）",
        ),
        sa.Column(
            "from_chapter_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="源章节（不建外键：快照是历史事实）",
        ),
        sa.Column(
            "to_chapter_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="目标章节；与 entity 二选一",
        ),
        sa.Column(
            "entity",
            sa.String(length=128),
            nullable=True,
            comment="实体目标（功能点 / 术语名）",
        ),
        sa.Column(
            "link_type",
            sa.String(length=24),
            nullable=False,
            comment="关系类型：references / depends_on / mentions_entity",
        ),
        sa.Column(
            "confidence",
            mysql.DECIMAL(3, 2),
            nullable=True,
            comment="原样复制的置信度（不做归一）",
        ),
        sa.Column(
            "source",
            sa.String(length=16),
            nullable=False,
            comment="边的来源：rule / manual / ai",
        ),
        sa.PrimaryKeyConstraint("id"),
        # CASCADE：明细行离开快照头就是孤儿数据，删头必须自动清空
        sa.ForeignKeyConstraint(
            ["snapshot_id"],
            ["chapter_graph_snapshots.id"],
            name="fk_cgsnapedges_snapshot",
            ondelete="CASCADE",
        ),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_cgsnapedges_snapshot_from",
        "chapter_graph_snapshot_edges",
        ["snapshot_id", "from_chapter_id"],
    )
    op.create_index(
        "idx_cgsnapedges_snapshot_to",
        "chapter_graph_snapshot_edges",
        ["snapshot_id", "to_chapter_id"],
    )

    # ------------------------------------------------------------------
    # ③ 三个绑定列（**一律不建外键**——见文件头说明）
    # ------------------------------------------------------------------
    op.add_column(
        "baseline_snapshots",
        sa.Column(
            "graph_snapshot_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="绑定的章节引用图快照（不建外键：快照被清理后基线记录仍要可读）",
        ),
    )
    op.add_column(
        "incremental_analyses",
        sa.Column(
            "baseline_graph_snapshot_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="分析时用的基线图快照（不建外键：快照被清理后分析记录仍要可读）",
        ),
    )
    op.add_column(
        "incremental_analyses",
        sa.Column(
            "target_graph_snapshot_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="分析时用的目标版本图快照（不建外键：快照被清理后分析记录仍要可读）",
        ),
    )


def downgrade() -> None:
    # ① 删三个绑定列（都是可空列，直接删即可）
    op.drop_column("incremental_analyses", "target_graph_snapshot_id")
    op.drop_column("incremental_analyses", "baseline_graph_snapshot_id")
    op.drop_column("baseline_snapshots", "graph_snapshot_id")

    # ② 删明细表，再删头表。
    #    **顺序要紧**：明细表的外键指向头表，先删头会因 FK 依赖报错。
    #    明细表自己的 CASCADE 只作用于「删头」这个方向，反向（删明细）
    #    不受影响，但保险起见按依赖倒序删。
    op.drop_table("chapter_graph_snapshot_edges")
    op.drop_table("chapter_graph_snapshots")
