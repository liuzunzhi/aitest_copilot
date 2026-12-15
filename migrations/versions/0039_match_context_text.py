"""匹配结果的原文上下文 + 草稿到结果行的溯源（15.5 期 T253 · 迁移 0039）

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-15

给 `incremental_match_results` 加一列 `context_text`，并在
`baseline_new_drafts` 加一列 `source_match_result_id`。

**为什么要有这两列**

新增类实体（`category='new'`）在主表里只有一行「名字 + 理由」，
用户在**详情抽屉**里看不到「这个实体是从需求文档的哪句话抽出来的」：

1. **`context_text`**：新增类实体在原文章节里的**上下文片段**（命中行 ±3 行，
   表格行带 `【表头】`）。存成 JSON 信封（`{"raw_lines": [...], "ai_status": ...}`），
   读侧解析失败时降级为空、**绝不 500**。
   **只有 `new` 行写它**：`changed` / `affected` 有基线侧正文可比对
   （走 `diff_excerpt` 那条既有通道），不需要原文上下文。
2. **`source_match_result_id`**：草稿行回指**产生它的匹配结果行**。
   详情抽屉的「原文上下文 / AI 语义补全」两段都从匹配结果行取，
   草稿侧必须知道去哪一行取。

**为什么 `source_match_result_id` 不建外键**

**匹配结果行会被归档 / 清理，草稿要能活得更久**：
建外键会让「清理结果行」被草稿阻塞（`1451 Cannot delete or update a parent row`）。
外键的语义是「父子同生共死」，而这里的关系是**溯源指引**——
结果行没了，草稿仍然要能读（只是「原文上下文」那一段降级为空）。
与 `incremental_match_results.draft_id` / `matched_target_id` 同款处理
（0037 已明确：多态 / 溯源列一律不建外键）。

**为什么都可空**

存量行（0039 之前的结果行与草稿行）没有这两个值，必须是 `NULL` 才装得下。
读侧把 `NULL` 当「没给」处理：详情抽屉的对应段落显示「该行没有原文上下文」。

**downgrade**

删两列即可（都是可空列，且没有外键指向它们）。
⚠️ **会丢数据**：
- `context_text` 里的**原文上下文与 AI 语义补全结果**会全部消失；
- `source_match_result_id` 里的**草稿→结果行关联 id** 会全部消失
  （草稿行本身仍在，但详情抽屉再也找不到它的原文上下文）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTS = {
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
}


def upgrade() -> None:
    # ------------------------------------------------------------------
    # ① incremental_match_results：新增类实体的原文上下文
    # ------------------------------------------------------------------
    # **MEDIUMTEXT 而不是 TEXT**：TEXT 上限 64KB，±3 行 × 多张表格行
    # （每张表带 `【表头】`）很容易超过；MEDIUMTEXT 是 16MB，装得下。
    # **可空**：只有 `new` 行写它，`changed` / `affected` 恒为 NULL。
    op.add_column(
        "incremental_match_results",
        sa.Column(
            "context_text",
            mysql.MEDIUMTEXT(),
            nullable=True,
            comment="新增类实体的原文上下文（JSON 信封：raw_lines + ai_status；仅 category=new 写，其余为空）",
        ),
    )

    # ------------------------------------------------------------------
    # ② baseline_new_drafts：草稿回指产生它的匹配结果行
    # ------------------------------------------------------------------
    # **不建外键**（见模块 docstring）：结果行可被归档 / 清理，草稿要活得更久。
    # **可空**：存量草稿行（13 期的、旧链路产出的）没有这个值。
    op.add_column(
        "baseline_new_drafts",
        sa.Column(
            "source_match_result_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="产生该草稿的匹配结果行 id（不建外键：结果行可被清理，草稿要能活得更久）",
        ),
    )


def downgrade() -> None:
    # 两列都可空、且没有外键指向它们，直接删即可。
    # ⚠️ 会丢数据：context_text（原文上下文 + AI 补全）与
    # source_match_result_id（草稿→结果行关联）会全部消失。
    op.drop_column("baseline_new_drafts", "source_match_result_id")
    op.drop_column("incremental_match_results", "context_text")
