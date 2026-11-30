"""功能基线描述结构化：四张表各加三个结构化字段（12.7-structured-description T151）

Revision ID: 0029
Revises: 0028
Create Date: 2026-11-30

把功能基线的描述从「一整段纯文本」拆成三个独立字段：

- `ui_elements` —— 界面元素（如「用户名输入框、密码输入框、登录按钮」）
- `constraints` —— 约束条件（如「仅支持手机号」）
- `expected_results` —— 预期结果（如「点击登录能成功」）

**为什么是「加列」而不是「建扩展表」**（spec.md §3.1 的完整论证）：

1. **查询点零改动**：全项目取这三张表的地方**全是 `select(全实体)`**
   （列表接口、`_collect_structure` 快照、审核树），三列自动带出。
   扩展表则 9 处查询点全部要改成 JOIN 或二次查询。
2. **没有孤儿行**：04 期删功能是**物理删除**（`app/baselines/service.py:678`）。
   扩展表要存多态目标（`target_type` + `target_id`，不建 FK——建 FK 会把
   「删功能」变成 500），于是删功能后扩展行必然残留，需要额外清理逻辑。
   加列没有这个问题：列随行一起被物理删除。
3. **与 10 期「独立建表」不冲突**：10 期独立建表的理由是「两套基线抢版本号 /
   CHECK 写死层级名」——那是**两个不同业务实体**之间的结构性冲突。
   本期是**同一个实体的字段细化**，不碰任何 CHECK、唯一键、版本号序列。
4. **迁移成本**：12 次 `op.add_column`，零数据迁移。

**为什么 `description` 列保留不动**：

`description` 语义降级为「补充说明」——三字段塞不下的信息（性能要求、
兼容性、错误提示文案）放这里。它是**存量数据的唯一载体**，
删了不可逆，且与项目「不物理删除」的一贯口径冲突。

**为什么四张表都加**（结构三张 + 候选一张）：

`baseline_derive_candidates` 是文档推导产出的**候选草稿**，用户确认后
才采纳进结构表。三字段若没有暂存位置，就只能塞进 `description`——
那就回到了「干瘪纯文本」，本期等于没做。

**为什么不需要 `server_default` 回填**（0028 踩过的坑）：

0028 加 `status` 列时必须带 `server_default='approved'`，因为**存量行
必须被赋一个非 NULL 值**。本期三列对存量行就是「空的」——
用户从没填过这三个字段，填成 `NULL` 才是事实。带 `server_default`
反而会给存量行塞一个假的空串。

**为什么没有 NOT NULL 收紧步骤**：

0028 的「先加可空 → 回填 → 再收紧」三步是因为它需要 NOT NULL。
本期三列**永远是可空的**（三字段是可选补充），不需要收紧。

**为什么没有 `alter_column`**：

0028 的 docstring 记着：「`alter_column` 必须显式给 `existing_type`，
不写会报 `All MySQL CHANGE/MODIFY COLUMN operations require the existing type`，
而且此时前 3 步已经执行完了（MySQL DDL 非事务，不会回滚）」。
本期只做 `add_column` / `drop_column`，**根本不碰 `alter_column`**，
这个坑绕开了。

**downgrade 的顺序**：严格反序——先删候选表（它是最后加的），
再删结构表；列按 `expected_results` → `constraints` → `ui_elements`
反序删。虽然这三列互相独立，但保持反序能保证任何一步失败时
剩余状态仍然可降级（0028 的 downgrade 用了同样的口径）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 结构表三张（模块 / 功能 / 功能点）+ 候选表一张。
# 顺序即升级顺序，downgrade 反序。
STRUCTURE_TABLES = (
    "baseline_modules",
    "baseline_functions",
    "baseline_feature_points",
)
CANDIDATE_TABLE = "baseline_derive_candidates"

# 三列的顺序与 upgrade / downgrade 共用，避免两处写反。
# 值是 (列名, 中文注释)——注释与 ORM 模型里的 `comment=` 保持一致，
# 否则「模型说有注释、库里没有」，看库结构的人会一头雾水。
STRUCTURED_COLUMNS = (
    ("ui_elements", "界面元素"),
    ("constraints", "约束条件"),
    ("expected_results", "预期结果"),
)


def upgrade() -> None:
    """四张表各加三个可空列。

    **全部可空、无 `server_default`、无 CHECK、无 NOT NULL 收紧**——
    见模块 docstring 的三条论证。
    """
    for table in (*STRUCTURE_TABLES, CANDIDATE_TABLE):
        for column, comment in STRUCTURED_COLUMNS:
            op.add_column(
                table,
                sa.Column(column, sa.String(500), nullable=True, comment=comment),
            )


def downgrade() -> None:
    """严格反序：先候选表，列按 upgrade 的反序删。"""
    for table in (CANDIDATE_TABLE, *reversed(STRUCTURE_TABLES)):
        for column, _ in reversed(STRUCTURED_COLUMNS):
            op.drop_column(table, column)
