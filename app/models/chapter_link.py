"""章节引用图模型（05-incremental 第二期 · 2b-3 图传播）。

一条边表示「源章节」引用 / 依赖「目标章节」，或提及某个实体名（功能点 / 术语）。
目标二选一：`to_chapter_id` 指向同版本的章节，`entity` 存实体名，不允许同时有值。

规则抽取的边 `source='rule'`，每次重抽按 `(version_id, source='rule')` 先删后插；
人工补链的边 `source='manual'`，不受重抽影响；
AI 分析的边 `source='ai'`，每次分析按 `(version_id, source='ai', status='pending')`
先删后插——与重抽同样的幂等口径，但**互不覆盖**：三种来源各自独立重算。

**`source` 与 `status` 是两个正交维度**（12.5 期）：

- `source` = 这条边**是谁产生的**（`rule` / `manual` / `ai`）；
- `status` = 这条边**人认可了没**（`pending` 待评审 / `approved` 已生效 / `voided` 已作废）。

只有 AI 产出的边需要人工评审，所以 AI 边默认 `pending`；
人工边与规则边天然已生效，默认 `approved`。
**「已生效」= 能参与 05 期第二遍的图传播**（`second_pass.py` 只读 `approved` 的边）。

**14 期：唯一键改普通索引 + 判重下沉到服务层**

原 `uk_chlinks_to_chapter` / `uk_chlinks_entity` 是唯一索引（`0014` 用
`create_index(unique=True)` 建的），软作废后无法表达「**部分唯一**」——
作废的历史行也会占位，导致「作废后重建」撞 1062。

本期改为同名**普通索引**，「同一版本 + 同一源章节 + 同一类型 + 同一目标，
最多一条 `status != 'voided'`」由 `app/incremental/links.py` 在新增 / 编辑时
校验（冲突返回 409 `DUPLICATE_CHAPTER_LINK`）。

**判重维度不含 `source`**：与原唯一键一致。若加上 `source`，
同源同类型同目标就能同时存在「规则边」与「人工边」，等于放宽既有约束。

**`status='voided'` = 软作废**（14 期）：删除不再物理删行，行留着可解释。
消费侧一律只读 `status='approved'`，作废即退出活跃图。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, String, text
from sqlalchemy.dialects.mysql import BIGINT, DATETIME, DECIMAL
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}

CHAPTER_LINK_TYPES = ("references", "depends_on", "mentions_entity")
CHAPTER_LINK_SOURCES = ("rule", "manual", "ai")
# 12.5 期：待评审 / 已生效。14 期加第三态「已作废」——软作废，行仍在，
# 可解释「当初为什么这么判」；消费侧只读 `approved`，作废即退出活跃图。
# **刻意不做 `rejected`**：作废已覆盖「这条边是错的」这个语义，
# 再加一个 rejected 只会让「非 approved」的筛选口径多一种值。
CHAPTER_LINK_STATUSES = ("pending", "approved", "voided")



class DocumentChapterLink(Base):
    """章节引用图的一条边。"""

    __tablename__ = "document_chapter_links"
    __table_args__ = (
        ForeignKeyConstraint(
            ["version_id"], ["document_versions.id"], name="fk_chlinks_version"
        ),
        ForeignKeyConstraint(
            ["from_chapter_id"], ["document_chapters.id"], name="fk_chlinks_from"
        ),
        ForeignKeyConstraint(
            ["to_chapter_id"], ["document_chapters.id"], name="fk_chlinks_to"
        ),
        ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_chlinks_creator"),
        Index("idx_chlinks_version", "version_id"),
        Index("idx_chlinks_from", "from_chapter_id"),
        Index("idx_chlinks_to", "to_chapter_id"),
        # 14 期：这两个索引**不再是唯一键**。
        # 软作废要求「同一对章节 + 同一类型」可以反复作废 / 重建 / 再作废，
        # 每条历史行都要留着；而唯一索引表达不了「部分唯一」（作废行也占位，
        # 重建时撞 1062）。判重下沉到 `app/incremental/links.py` 的服务层
        # （409 `DUPLICATE_CHAPTER_LINK`），此处只保留查询性能。
        Index(
            "uk_chlinks_to_chapter",
            "version_id",
            "from_chapter_id",
            "link_type",
            "to_chapter_id",
        ),
        Index(
            "uk_chlinks_entity",
            "version_id",
            "from_chapter_id",
            "link_type",
            "entity",
        ),
        CheckConstraint(
            "link_type IN ('references','depends_on','mentions_entity')",
            name="ck_chlinks_link_type",
        ),
        CheckConstraint(
            "source IN ('rule','manual','ai')", name="ck_chlinks_source"
        ),
        CheckConstraint(
            "status IN ('pending','approved','voided')",
            name="ck_chlinks_status",
        ),
        CheckConstraint(
            "((to_chapter_id IS NOT NULL) <> (entity IS NOT NULL))",
            name="ck_chlinks_target",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    from_chapter_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    to_chapter_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="章节目标；与 entity 二选一"
    )
    link_type: Mapped[str] = mapped_column(String(24), nullable=False)
    entity: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="实体目标（功能点 / 术语名）"
    )
    confidence: Mapped[Decimal | None] = mapped_column(
        DECIMAL(3, 2), nullable=True, comment="规则抽取固定值；人工补链为空"
    )
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'approved'"),
        comment="pending=待评审（仅 AI 产出）；approved=已生效；voided=已作废（软作废，行仍在）",
    )
    rationale: Mapped[str | None] = mapped_column(
        String(1000), nullable=True, comment="AI 分析理由（详情弹窗展示）"
    )
    # ---- 14 期：编辑与作废留痕 ----
    updated_by: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="最后一次编辑人"
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3), nullable=True, comment="最后一次编辑时间"
    )
    voided_by: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="作废人"
    )
    voided_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3), nullable=True, comment="作废时间"
    )
    void_reason: Mapped[str | None] = mapped_column(
        String(200), nullable=True, comment="作废原因（可选，供后人复盘）"
    )
    created_by: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


__all__ = [
    "CHAPTER_LINK_SOURCES",
    "CHAPTER_LINK_STATUSES",
    "CHAPTER_LINK_TYPES",
    "DocumentChapterLink",
]
