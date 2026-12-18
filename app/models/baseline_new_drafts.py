"""基线外新实体的草稿（13 期 T188）。

一张表 `baseline_new_drafts`：承载「AI 分析出一个功能模块 / 流程基线，
但基线库里没有」的新实体草稿。

**为什么要有这张表**：`incremental_conclusions` 的 `target_id` 是 NOT NULL
且带唯一键，基线外的新实体**根本没有 id** → 结论表插不进去，
`analyses.stats`（JSON）又查不了、改不了、进不了图谱。
详见迁移 `0033` 的注释。

**草稿不是结论行**：

| | 结论行 | 草稿行 |
|---|---|---|
| 指向 | **已有**基线实体（`target_id`） | 还不存在的实体（`suspected_target_id` 只是溯源提示） |
| 生命周期 | 一次分析的一条观察 | `pending` → `adopted` / `skipped`，**用户可改可弃** |
| 能不能进图谱实体清单 | 能 | **不能**（只贡献章节种子，见 spec §3.8.4） |

**溯源三列不建外键**（`document_id` / `document_version_id` / `source_chapter_id`）：
与 `baseline_functions.source_document_id` /
`baseline_derive_candidates.source_chapter_id` 的既有做法一致——
它们只是溯源快照，建外键会让「删文档版本」被草稿行挡住。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    text,
)
from sqlalchemy.dialects.mysql import BIGINT, DATETIME, DECIMAL
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}

# 三类草稿实体：功能 / 功能点 / 流程场景。
# **不含 module**：模块是功能基线的顶层容器，由文档推导那条线产出，
# 增量分析推出的新实体是「某个功能 / 功能点 / 流程场景」这一层。
NEW_DRAFT_ENTITY_TYPES = ("function", "feature_point", "process_scenario")
# 草稿自带的差异标签。与 `baseline_labels.label_type` 同枚举。
NEW_DRAFT_LABEL_TYPES = ("new", "changed", "affected", "unchanged")
# 草稿来源：第一遍（章节级结论里的 new）/ 第二遍（按点分治的 new_points）。
NEW_DRAFT_SOURCES = ("first_pass", "second_pass")
# 草稿生命周期。只有 `pending` 可编辑（spec §3.8.3）。
NEW_DRAFT_STATUSES = ("pending", "adopted", "skipped")


class BaselineNewDraft(Base):
    """一条「还没进基线」的新实体草稿。"""

    __tablename__ = "baseline_new_drafts"
    __table_args__ = (
        ForeignKeyConstraint(["project_id"], ["projects.id"], name="fk_bnewd_project"),
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_bnewd_analysis",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_bnewd_creator"),
        Index("idx_bnewd_project", "project_id"),
        Index("idx_bnewd_analysis", "analysis_id"),
        Index("idx_bnewd_chapter", "source_chapter_id"),
        Index("idx_bnewd_status", "status"),
        CheckConstraint(
            "entity_type IN ('function','feature_point','process_scenario')",
            name="ck_bnewd_entity_type",
        ),
        CheckConstraint(
            "label_type IN ('new','changed','affected','unchanged')",
            name="ck_bnewd_label_type",
        ),
        CheckConstraint(
            "source IN ('first_pass','second_pass')",
            name="ck_bnewd_source",
        ),
        CheckConstraint(
            "status IN ('pending','adopted','skipped')",
            name="ck_bnewd_status",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="所属项目"
    )
    analysis_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="提出该草稿的增量分析记录"
    )
    document_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="来源文档（从归属分析继承）"
    )
    document_version_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="来源文档版本（从归属分析继承）"
    )
    source_chapter_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="归属章节（可人工修改）"
    )
    source_chapter_title: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="章节标题快照（章节改名不影响追溯）"
    )
    entity_type: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="草稿实体类型：function / feature_point / process_scenario"
    )
    name: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="实体名称（可人工改）"
    )
    description: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="实体描述（可人工改）"
    )
    parent_hint: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="归属提示（功能→所属模块 / 场景→所属流程，仅名称不存 id）",
    )
    parent_module_name: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="功能草稿的归属模块名（15 期 T246；为空=留给用户填；采纳时同名复用，否则自动新建）",
    )
    module_name_source: Mapped[str | None] = mapped_column(
        String(16),
        nullable=True,
        comment="所属模块名的来源：ai_suggested（模型推导）/ confirmed（用户采纳时确认）；为空=未填",
    )
    label_type: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'new'"),
        comment="差异标签：new / changed / affected / unchanged（可人工改）",
    )
    confidence: Mapped[Decimal | None] = mapped_column(
        DECIMAL(3, 2), nullable=True, comment="模型给出的置信度"
    )
    rationale: Mapped[str | None] = mapped_column(
        String(1000), nullable=True, comment="模型给出的理由"
    )
    suspected_target_type: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="① 型 new 指向的已有实体类型"
    )
    suspected_target_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="① 型 new 指向的已有实体 id（仅溯源，不是结论目标）",
    )
    source: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="草稿来源：first_pass / second_pass"
    )
    source_match_result_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="产生该草稿的匹配结果行 id（不建外键：结果行可被清理，草稿要能活得更久）",
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'pending'"),
        comment="草稿状态：pending / adopted / skipped",
    )
    adopted_entity_type: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="采纳后生成的实体类型"
    )
    adopted_entity_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="采纳后生成的实体 id"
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
    updated_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        server_onupdate=text("CURRENT_TIMESTAMP(3)"),
        comment="最后修改时间",
    )


__all__ = [
    "BaselineNewDraft",
    "NEW_DRAFT_ENTITY_TYPES",
    "NEW_DRAFT_LABEL_TYPES",
    "NEW_DRAFT_SOURCES",
    "NEW_DRAFT_STATUSES",
]
