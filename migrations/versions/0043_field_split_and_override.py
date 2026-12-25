"""17 期 T283：字段分工两列 + 人工改判留痕四列（只加列，零模板变更）

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-25

新增 12 个可空列，**全部无 `server_default`、无 CHECK、不收紧 NOT NULL，存量零回填**：

| 表 | 新增列 | 数量 |
|---|---|---|
| `baseline_modules` / `baseline_functions` / `baseline_feature_points` / `baseline_derive_candidates` | `function_desc`（功能描述） / `api_info`（接口信息） | 4 × 2 = 8 |
| `incremental_match_results` | `overridden_from` / `override_note` / `overridden_at` / `overridden_by`（人工改判留痕） | 4 |

**为什么可空、无 `server_default`**（照 `0029` 先例）：新列对存量行恒 `NULL`
才是事实——存量对象没有独立的「功能描述 / 接口信息」，也没有人工改判留痕；
带 `server_default` 反而会给存量行塞一个假值。

**职责单一（R31）**：本迁移只加列 / 删列，**不碰任何模板正文**——
模板正文的升版由 `0044` 负责。

**downgrade 顺序**：严格反序——先删 `incremental_match_results` 的 4 列，
再按候选表 → 功能点表 → 功能表 → 模块表 删 `function_desc` / `api_info`。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import BIGINT, DATETIME

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 4 张带「功能描述 / 接口信息」的表（升级顺序；downgrade 反序）。
STRUCTURE_TABLES = (
    "baseline_modules",
    "baseline_functions",
    "baseline_feature_points",
    "baseline_derive_candidates",
)

# (列名, 注释) —— 注释与 ORM 的 `comment=` 逐字一致（`alembic check` 零漂移）。
STRUCTURE_COLUMNS = (
    ("function_desc", "功能描述"),
    ("api_info", "接口信息"),
)

# 改判留痕四列（incremental_match_results）的列名与注释（与 ORM 逐字一致）。
OVERRIDE_COLUMNS = (
    ("overridden_from", "改判前的原目标（JSON：type/id）"),
    ("override_note", "人工改判说明"),
    ("overridden_at", "改判时间"),
    ("overridden_by", "改判操作人 id"),
)

OVERRIDE_TABLE = "incremental_match_results"


def upgrade() -> None:
    """12 次 add_column：4 张表 × 2 列 + 改判留痕 4 列。

    全部可空、无 server_default、无 CHECK、不收紧 NOT NULL —— 存量零回填。
    """
    for table in STRUCTURE_TABLES:
        for column, comment in STRUCTURE_COLUMNS:
            op.add_column(
                table,
                sa.Column(column, sa.String(500), nullable=True, comment=comment),
            )
    op.add_column(
        OVERRIDE_TABLE,
        sa.Column(
            "overridden_from",
            sa.String(255),
            nullable=True,
            comment="改判前的原目标（JSON：type/id）",
        ),
    )
    op.add_column(
        OVERRIDE_TABLE,
        sa.Column(
            "override_note",
            sa.String(500),
            nullable=True,
            comment="人工改判说明",
        ),
    )
    op.add_column(
        OVERRIDE_TABLE,
        sa.Column(
            "overridden_at",
            DATETIME(fsp=3),
            nullable=True,
            comment="改判时间",
        ),
    )
    op.add_column(
        OVERRIDE_TABLE,
        sa.Column(
            "overridden_by",
            BIGINT(unsigned=True),
            nullable=True,
            comment="改判操作人 id",
        ),
    )


def downgrade() -> None:
    """严格反序：先删改判留痕 4 列，再反序删 4 张表的 2 列。"""
    for column, _ in reversed(OVERRIDE_COLUMNS):
        op.drop_column(OVERRIDE_TABLE, column)
    for table in reversed(STRUCTURE_TABLES):
        for column, _ in reversed(STRUCTURE_COLUMNS):
            op.drop_column(table, column)
