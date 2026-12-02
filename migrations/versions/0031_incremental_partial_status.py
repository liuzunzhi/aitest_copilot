"""增量分析「部分成功」状态（12.10 期 T181.5）

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-02

给 `incremental_analyses.status` 增加取值 `partial`（部分成功）。

**为什么需要新状态**：改造前是「单章失败即整体失败」——某章模型返回非法 JSON，
整次分析直接 502，用户什么都拿不到。真实环境实测（2026-12-02）里这是常见故障：
模型偶尔对某一章输出格式崩塌，不该让其余几十章的成果一起陪葬。

**为什么不用现有取值凑**：

- `succeeded`：骗人。有章节失败了却报成功，用户不知道哪些结论可信；
- `failed`：太粗暴。已经有落库的结论却说「全失败」，用户会重跑一遍，白花模型额度；
- 新增 `partial`：**准确表达「有一部分成功了」**，前端据此显示 warning 级提示
  「N 章失败」，并允许用户继续跑第二遍。

**口径**：`partial` 只在「**至少一章成功**」时成立。
所有要分析的章节都失败 → 仍然是 `failed`（没有任何产出，报成功是骗人）。

**MySQL 不允许直接改 CHECK**（08 期在 `llm_run_logs` 上踩过同一件事），
必须先 `drop_constraint` 再 `create_check_constraint`。

**downgrade 必须先处理 `partial` 行**：降级后 CHECK 不允许 `partial`，
这些行会直接写不进去。所以先把 `partial` 的行改成 `failed`
（保守方向：宁可说失败，也不要在旧版本里假装成功），再删 CHECK。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 本期新增的状态值。
PARTIAL_STATUS = "partial"

# `incremental_analyses.status` 的全部合法取值（与 `app/models/incremental.py` 一致）。
ANALYSIS_STATUSES = ("pending", "running", "succeeded", "partial", "failed")


def _enum_sql(values: tuple[str, ...]) -> str:
    joined = ",".join(f"'{value}'" for value in values)
    return f"IN ({joined})"


def upgrade() -> None:
    # MySQL 不允许直接改 CHECK：先删后建
    op.drop_constraint("ck_ianalyses_status", "incremental_analyses", type_="check")
    op.create_check_constraint(
        "ck_ianalyses_status",
        "incremental_analyses",
        f"status {_enum_sql(ANALYSIS_STATUSES)}",
    )


def downgrade() -> None:
    # ① 先把 partial 行改成 failed——降级后这个取值写不进去，
    #    留着会让 downgrade 在有数据时直接失败。
    #    方向选「failed」是保守的：宁可说失败，也不要在旧版本里假装成功。
    op.execute(
        sa.text(
            "UPDATE incremental_analyses SET status = 'failed' "
            "WHERE status = 'partial'"
        )
    )

    # ② 删 CHECK
    op.drop_constraint("ck_ianalyses_status", "incremental_analyses", type_="check")

    # ③ 恢复旧约束
    op.create_check_constraint(
        "ck_ianalyses_status",
        "incremental_analyses",
        "status IN ('pending','running','succeeded','failed')",
    )
