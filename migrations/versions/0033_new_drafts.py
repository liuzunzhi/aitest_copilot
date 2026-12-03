"""基线外新实体的草稿表（13 期 T188 · 迁移 0033）

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-03

一张新表 `baseline_new_drafts`：承载「AI 分析出一个功能模块 / 流程基线，
但基线库里没有」的新实体草稿。

**为什么必须新建一张表**

`incremental_conclusions` 是「章节 × **已有基线实体**」的结论行：
`target_id` NOT NULL，且唯一键是
`(analysis_id, chapter_id, target_type, target_id)`。
「基线外的新实体」**没有 `target_id`**（它还不存在）——
塞占位 id 是脏数据（spec §3.8 已否决该方案），
塞进 `analyses.stats`（JSON）又查不了、改不了、进不了图谱。
所以只能新建一张**独立的草稿表**。

**草稿有自己的生命周期**

`pending`（待用户决定）→ `adopted`（已转正成正式基线实体）
/ `skipped`（用户明确不要）。
这与结论行「一次分析的一条观察」是**两种东西**，不能混在一张表里。

**为什么 `suspected_target_id` 不用 `target_id`**

① 型 new（模型认为「这个已存在的东西变了」）指向的确实是**已有实体**，
但草稿本身**不是**结论行——它可以被改名、改归属章节、被丢弃，
生命周期与结论行完全不同。
复用 `target_id` 会让草稿看起来像「一条指向某实体的结论」，与语义不符。
因此另起两列（`suspected_target_type` / `suspected_target_id`）**只做溯源提示**，
不参与任何「结论 → 目标」的外键语义。

**溯源列为什么不建外键**

`document_id` / `document_version_id` / `source_chapter_id` 三列只做**溯源快照**，
与 `baseline_functions.source_document_id` / `baseline_derive_candidates.source_chapter_id`
的既有做法一致（都不建外键）——否则删文档版本会被草稿行挡住。

**downgrade 直接删表**

本期是纯新增表，没有其他表 / 索引 / 约束引用它，删掉不留下孤儿数据。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTS = {
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
}


def upgrade() -> None:
    op.create_table(
        "baseline_new_drafts",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column(
            "project_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="所属项目",
        ),
        sa.Column(
            "analysis_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="提出该草稿的增量分析记录",
        ),
        sa.Column(
            "document_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="来源文档（从归属分析继承）",
        ),
        sa.Column(
            "document_version_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="来源文档版本（从归属分析继承）",
        ),
        sa.Column(
            "source_chapter_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="归属章节（可人工修改）",
        ),
        sa.Column(
            "source_chapter_title",
            sa.String(length=255),
            nullable=True,
            comment="章节标题快照（章节改名不影响追溯）",
        ),
        sa.Column(
            "entity_type",
            sa.String(length=16),
            nullable=False,
            comment="草稿实体类型：function / feature_point / process_scenario",
        ),
        sa.Column("name", sa.String(length=128), nullable=False, comment="实体名称（可人工改）"),
        sa.Column(
            "description",
            sa.String(length=500),
            nullable=True,
            comment="实体描述（可人工改）",
        ),
        sa.Column(
            "parent_hint",
            sa.String(length=128),
            nullable=True,
            comment="归属提示（功能→所属模块 / 场景→所属流程，仅名称不存 id）",
        ),
        sa.Column(
            "label_type",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'new'"),
            comment="差异标签：new / changed / affected / unchanged（可人工改）",
        ),
        sa.Column(
            "confidence",
            mysql.DECIMAL(3, 2),
            nullable=True,
            comment="模型给出的置信度",
        ),
        sa.Column(
            "rationale",
            sa.String(length=1000),
            nullable=True,
            comment="模型给出的理由",
        ),
        sa.Column(
            "suspected_target_type",
            sa.String(length=16),
            nullable=True,
            comment="① 型 new 指向的已有实体类型",
        ),
        sa.Column(
            "suspected_target_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="① 型 new 指向的已有实体 id（仅溯源，不是结论目标）",
        ),
        sa.Column(
            "source",
            sa.String(length=16),
            nullable=False,
            comment="草稿来源：first_pass / second_pass",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'pending'"),
            comment="草稿状态：pending / adopted / skipped",
        ),
        sa.Column(
            "adopted_entity_type",
            sa.String(length=16),
            nullable=True,
            comment="采纳后生成的实体类型",
        ),
        sa.Column(
            "adopted_entity_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="采纳后生成的实体 id",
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
        sa.Column(
            "updated_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
            comment="最后修改时间",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], name="fk_bnewd_project"),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_bnewd_analysis",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_bnewd_creator"),
        sa.CheckConstraint(
            "entity_type IN ('function','feature_point','process_scenario')",
            name="ck_bnewd_entity_type",
        ),
        sa.CheckConstraint(
            "label_type IN ('new','changed','affected','unchanged')",
            name="ck_bnewd_label_type",
        ),
        sa.CheckConstraint(
            "source IN ('first_pass','second_pass')",
            name="ck_bnewd_source",
        ),
        sa.CheckConstraint(
            "status IN ('pending','adopted','skipped')",
            name="ck_bnewd_status",
        ),
        **TABLE_OPTS,
    )
    op.create_index("idx_bnewd_project", "baseline_new_drafts", ["project_id"])
    op.create_index("idx_bnewd_analysis", "baseline_new_drafts", ["analysis_id"])
    op.create_index("idx_bnewd_chapter", "baseline_new_drafts", ["source_chapter_id"])
    op.create_index("idx_bnewd_status", "baseline_new_drafts", ["status"])


def downgrade() -> None:
    # 直接删表：索引随表一起删，逐个 drop 会先撞外键依赖的索引。
    op.drop_table("baseline_new_drafts")
