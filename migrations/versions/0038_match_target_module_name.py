"""匹配结果的「目标模块名」列（15 期 T246 · 迁移 0038）

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-14

给 `incremental_match_results` 加一列 `target_module_name`，并在
`baseline_new_drafts` 加一列 `parent_module_name`。

**为什么要有这两列（阻断级缺陷的修复）**

新链路的「新增实体」草稿要挂到某个**模块**下，但：

1. **前端**：原来「所属模块」是**只能从基线已有模块里选**的下拉框——
   全新模块里的新功能、或模型没正确映射到已有模块时，
   **用户根本没法选**，只能放弃这条草稿；
2. **后端**：模型判「新增」时**没有渠道表达「这个新实体属于哪个模块」**，
   只能靠模型去猜一个已有模块——猜错就把新实体挂到了不相干的旧模块下，
   **基线结构被污染**，而用户根本看不出来。

所以两处一起改：

| 环节 | 改动 |
|---|---|
| 模型输出契约 | 新增 `target_module_name`（可空）：新增类实体说���自己该属于哪个模块；**基线里没有对应模块时必须留空**，不许硬凑旧模块 |
| 匹配结果表 | 新增 `target_module_name` 列（存模型的判断） |
| 草稿表 | 新增 `parent_module_name` 列（存草稿的归属模块名，**与 `parent_hint` 同义但专用于模块**） |
| 采纳接口 | 入参新增 `parent_module_name`：**同名模块已存在就复用，不存在就自动建一个同名新模块**再挂载 |

**为什么两列都存而不是只用 `parent_hint`**

`parent_hint` 是 13 期的通用「归属提示」（功能→所属模块 / 场景→所属流程，
**只存名字不存 id**，见 0033 迁移的说明），已经被旧链路占用。
新链路要区分「模型给的模块名」与「草稿的归属模块名」两种语义，
且旧链路的 `parent_hint` 口径不能被污染——所以另起两列，
**既有列一个都不动**（0033/0037 的表结构零改动原则延续）。

**为什么都可空**

存量行（0037 之前的结果行、13 期的草稿行）没有这两个值，
必须是 `NULL` 才装得下。读侧把 `NULL` 当「没给」处理：
草稿的「所属模块」留空，**交给用户填**。

**downgrade**

删两列即可（都是可空列，且没有外键指向它们）。
⚠️ 会丢数据：这两列里的模块名判断会消失。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTS = {
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
}


def upgrade() -> None:
    # ------------------------------------------------------------------
    # ① incremental_match_results：模型的「目标模块名」
    # ------------------------------------------------------------------
    # **可空**：存量行没有这个值。
    # 长度 128 = `baseline_modules.name` 的列宽（新建模块要能存进去）。
    op.add_column(
        "incremental_match_results",
        sa.Column(
            "target_module_name",
            mysql.VARCHAR(length=128),
            nullable=True,
            comment="新增类实体的目标模块名（模型判断；为空表示基线里没有对应模块，交给用户填）",
        ),
    )

    # ------------------------------------------------------------------
    # ② baseline_new_drafts：草稿的归属模块名
    # ------------------------------------------------------------------
    # **可空**：存量草稿行（13 期的）没有这个值。
    op.add_column(
        "baseline_new_drafts",
        sa.Column(
            "parent_module_name",
            mysql.VARCHAR(length=128),
            nullable=True,
            comment="功能草稿的归属模块名（可为空=留给用户填；采纳时同名模块复用，否则自动新建）",
        ),
    )


def downgrade() -> None:
    # 两列都可空、且没有外键指向它们，直接删即可。
    # ⚠️ 会丢数据：这两列里的模块名判断会消失（存量行本来多为 NULL）。
    op.drop_column("baseline_new_drafts", "parent_module_name")
    op.drop_column("incremental_match_results", "target_module_name")
