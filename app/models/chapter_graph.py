"""章节引用图的**快照**模型（14 期 T216 / 迁移 0036）。

**为什么要有快照**

引用图的边是**可变的**（可编辑类型、可作废、可重抽）。而增量分析的结果
必须能回答「当时那张图长什么样」——否则改一次图，历史分析的结论就无法解释。

所以引 COW（copy-on-write）快照：
**基线确认时**把当时的 `approved` 边**复制**一份存起来，
之后分析**只读快照**，改图、作废、重抽都不触碰已有快照。

**两张表的分工**

| 表 | 角色 |
|---|---|
| `chapter_graph_snapshots` | 快照头：哪个版本、什么时候、图的 hash、边数 |
| `chapter_graph_snapshot_edges` | 快照明细：快照里的每一条边（**不可变**） |

**为什么 `project_id` 不建外键**

与既有审计表（`audit_logs`）同口径：项目可能被删，但快照必须留存
（历史分析要能追溯）。建外键会让删项目被快照阻塞。

**为什么明细表的 `snapshot_id` 建外键且 CASCADE**

明细行**没有独立存在意义**——离开快照头就是孤儿数据。
`ON DELETE CASCADE` 让「删快照头 → 明细自动清空」，不需要应用层手动删两处。

**刻意不复制的东西**（快照只存**图的事实**，不存分析结论）

- `status`：只复制 `approved` 的边，快照里天然全是「已生效」；
- `rationale`：AI 的分析理由与「图长什么样」无关；
- `created_at`：边的创建时间不是图的结构特征。

**刻意不建外键的列**

- `source_link_id`：来源边 id。边可能被物理清理（系统幂等清理），
  建外键会让边删不掉；
- `from_chapter_id` / `to_chapter_id`：章节 id 同理——快照是**历史事实**，
  章节后来被删了也不该让快照跟着消失。

**`content_hash` 的确定性**由 `app/common/graph_snapshot.py`（T217）保证：
同图不同查询顺序 → 同 hash。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKeyConstraint, Index, String, text
from sqlalchemy.dialects.mysql import BIGINT, DATETIME, DECIMAL, INTEGER
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


class ChapterGraphSnapshot(Base):
    """某个文档版本在某时刻的引用图快照（头）。

    **只增不删**：历史分析绑定了某个快照 id，快照必须能追溯。
    `content_hash` 是图的**确定性指纹**——同图同 hash，
    供 T217 的「同 hash 复用快照」用。

    **无唯一键**（14 期 D4 拍板）：同版本同 hash 的快照**可以**存在多条
    （回填脚本、并发创建都可能产生）。复用逻辑在服务层按 hash 查，
    不靠数据库唯一键兜——并发下靠唯一键会撞 1062 让整个事务失败。
    """

    __tablename__ = "chapter_graph_snapshots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["version_id"], ["document_versions.id"], name="fk_cgsnaps_version"
        ),
        ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_cgsnaps_creator"),
        Index("idx_cgsnaps_version_created", "version_id", "created_at"),
        Index("idx_cgsnaps_project_version", "project_id", "version_id"),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="所属项目（不建外键，与审计表同口径）"
    )
    version_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="文档版本"
    )
    edge_count: Mapped[int] = mapped_column(
        INTEGER(unsigned=True), nullable=False, comment="快照内的边数（冗余计数，便于快速判断空图）"
    )
    content_hash: Mapped[str] = mapped_column(
        String(64), nullable=False, comment="图内容的确定性 SHA-256 指纹"
    )
    created_by: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="创建人"
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        comment="创建时间",
    )


class ChapterGraphSnapshotEdge(Base):
    """快照里的一条边（**不可变**）。

    字段是 `document_chapter_links` 的**子集**——只复制参与图结构的部分：

    | 复制 | 不复制 |
    |---|---|
    | `from_chapter_id` / `to_chapter_id` / `entity` | `status`（只复制 approved） |
    | `link_type` / `confidence` / `source` | `rationale`（分析理由与图结构无关） |

    `confidence` **原样复制**（不做归一）：快照要忠实记录「当时那个值」，
    归一是消费侧的事（NULL → 1.0 由 `graph_walk` 在遍历时处理）。
    """

    __tablename__ = "chapter_graph_snapshot_edges"
    __table_args__ = (
        ForeignKeyConstraint(
            ["snapshot_id"],
            ["chapter_graph_snapshots.id"],
            name="fk_cgsnapedges_snapshot",
            ondelete="CASCADE",
        ),
        Index("idx_cgsnapedges_snapshot_from", "snapshot_id", "from_chapter_id"),
        Index("idx_cgsnapedges_snapshot_to", "snapshot_id", "to_chapter_id"),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    snapshot_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="所属快照头"
    )
    source_link_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="来源边 id（不建外键：边可能被系统幂等清理，快照要能独立留存）",
    )
    from_chapter_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="源章节（不建外键：快照是历史事实）"
    )
    to_chapter_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="目标章节；与 entity 二选一"
    )
    entity: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="实体目标（功能点 / 术语名）"
    )
    link_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        comment="关系类型：references / depends_on / mentions_entity",
    )
    confidence: Mapped[Decimal | None] = mapped_column(
        DECIMAL(3, 2), nullable=True, comment="原样复制的置信度（不做归一）"
    )
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="边的来源：rule / manual / ai"
    )


__all__ = ["ChapterGraphSnapshot", "ChapterGraphSnapshotEdge"]
