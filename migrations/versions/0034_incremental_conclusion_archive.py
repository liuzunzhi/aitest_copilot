"""增量结论表：归档状态（13 期 T193 · 迁移 0034）

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-04

给 `incremental_conclusions` 加一列 `status`，并把唯一键加宽一列：

| | 变更前 | 变更后 |
|---|---|---|
| 列 | — | `status` VARCHAR(16) NOT NULL DEFAULT `'active'` |
| CHECK | — | `ck_iconclusions_status` (`status IN ('active','archived')`) |
| 唯一键 | `(analysis_id, chapter_id, target_type, target_id)` | `(analysis_id, chapter_id, target_type, target_id, status)` |

**为什么必须改唯一键**（spec §4.2 / F11）

13 期的「结清本轮变更」要求把本轮的结论行**归档而不删除**
（行仍在，可查；物理删除会毁掉审计痕迹）。
但原唯一键 `(analysis_id, chapter_id, target_type, target_id)` 不含状态，
于是「同一分析 + 同一章节 + 同一目标」只能存在**一行**——
归档之后若要重跑产生新行，必然撞 1062。

把 `status` 加进唯一键后，同一组四列可以同时存在 `'active'` 与
`'archived'` 两行：归档行留着当痕迹，新行正常写入。
**新键是旧键的超集**，存量行行为完全不变（`status` 默认 `'active'`）。

**upgrade 的四步顺序不能换**（与 `0028` 的坑同源）：

1. **先加可空列 + `server_default`**：`server_default` 会把**存量行**填成
   `'active'`——存量结论本来就是有效结论，不该因为加了一列就变成「已归档」。
2. **再改唯一键**：新键含 `status`，此时该列已有值（`server_default` 已回填）。
3. **然后加 CHECK**：`status` 只允许两个值。
4. **最后收紧成 NOT NULL**：此时列里已经没有 NULL，收紧是安全的
   （MySQL 1138 防护）。

**MySQL 上唯一键怎么改**（这里有个坑，与 spec §4.2 的伪代码不同）

原唯一键 `uk_iconclusions_unique` 是 `0013` 用 **`op.create_index(unique=True)`**
建的**唯一索引**（`SHOW CREATE TABLE` 里是 `UNIQUE KEY`），**不是**
unique constraint。实测 MySQL 8.0.46 两种都能删：

- `op.drop_constraint(..., type_="unique")` → `ALTER TABLE ... DROP INDEX uk_xxx`
- `op.drop_index(...)` → `DROP INDEX uk_xxx ON ...`

两者等价，本迁移用 **`drop_index`**：它与建它的 `create_index` 是**同一对
操作**，语义直白，且不依赖「唯一索引能不能当 constraint 删」这个
方言细节（alembic 的 `drop_constraint` 在 MySQL 上就是转译成 `DROP INDEX`）。

重建用 `op.create_unique_constraint`——它生成
`ALTER TABLE ... ADD CONSTRAINT uk_xxx UNIQUE (...)`，
与 ORM 侧 `Index(..., unique=True)` 的**渲染结果一致**
（`alembic check` 不会报漂移）。

**downgrade 严格反序，且必须先删数据**：

1. **`DELETE FROM incremental_conclusions WHERE status='archived'`**
   ——退回四列唯一键时，这些行会和它们的 `'active'` 同行撞 1062。
   **这是 downgrade 删数据**，是本期唯一的破坏性操作，
   所以在文件头显式警告（与 `0028` downgrade 先删 pending 行同 precedent）。
2. 删 CHECK。
3. 删五列唯一键 + 重建四列原版。
4. 收紧成可空。
5. 删列。

**downgrade 删数据的代价**：归档行是「本轮已结清」的痕迹，
降级后它们会被物理删除——结清记录随之丢失。这是回退到旧版本的**固有代价**，
无法在 schema 层面绕开（除非把归档行挪到别的表，那是另一个设计）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 结论行的两个状态：有效 / 已归档（结清后归档，**行仍在**，可查）。
CONCLUSION_STATUSES = ("active", "archived")
# 存量行的回填值：全部有效。
LEGACY_STATUS = "active"
# 列注释。**迁移与 ORM 两侧必须逐字一致**（否则 `alembic check` 报 modify_comment 漂移）。
STATUS_COMMENT = "结论状态：active 有效 / archived 已归档（结清后归档，行仍在）"


def _enum_sql(values: tuple[str, ...]) -> str:
    joined = ",".join(f"'{value}'" for value in values)
    return f"IN ({joined})"


def upgrade() -> None:
    # ① 先加可空列 + server_default —— 存量行被回填成 'active'
    op.add_column(
        "incremental_conclusions",
        sa.Column(
            "status",
            sa.String(16),
            nullable=True,
            server_default=sa.text(f"'{LEGACY_STATUS}'"),
            comment=STATUS_COMMENT,
        ),
    )

    # ② 改唯一键：四列 → 五列（加 status）
    #    用 drop_index 而不是 drop_constraint(type_="unique")：
    #    原键是 0013 用 create_index(unique=True) 建的唯一索引，
    #    两者在 MySQL 上都转译成 DROP INDEX，但 drop_index 与建它的
    #    create_index 是一对同源操作，语义更直白。
    op.drop_index("uk_iconclusions_unique", table_name="incremental_conclusions")
    op.create_unique_constraint(
        "uk_iconclusions_unique",
        "incremental_conclusions",
        ["analysis_id", "chapter_id", "target_type", "target_id", "status"],
    )

    # ③ 加 CHECK：只允许两个值
    op.create_check_constraint(
        "ck_iconclusions_status",
        "incremental_conclusions",
        f"status {_enum_sql(CONCLUSION_STATUSES)}",
    )

    # ④ 收紧成 NOT NULL（此时列里已无 NULL）
    #    **`existing_type` 必须显式给出**：MySQL 的 CHANGE/MODIFY COLUMN
    #    要求带上已有类型，alembic 不会自动推断（不写会报
    #    "All MySQL CHANGE/MODIFY COLUMN operations require the existing type"）。
    op.alter_column(
        "incremental_conclusions",
        "status",
        existing_type=sa.String(16),
        nullable=False,
        server_default=sa.text(f"'{LEGACY_STATUS}'"),
        # **`comment` 必须重复给**：MySQL 的 MODIFY COLUMN 会把**未显式指定**的
        # 属性全部重置——第 ① 步设的列注释会被这一句清成空串，
        # `alembic check` 随即报 `modify_comment` 漂移（实测踩到）。
        comment=STATUS_COMMENT,
    )


def downgrade() -> None:
    # ① **必须先删归档行** —— 退回四列唯一键时，它们会和 'active' 同行撞 1062。
    #    ⚠️ 这是 downgrade 删数据：归档行是「本轮已结清」的痕迹，
    #    降级后会被物理删除，结清记录随之丢失。这是回退的固有代价。
    op.execute(
        sa.text("DELETE FROM incremental_conclusions WHERE status = 'archived'")
    )

    # ② 删 CHECK
    op.drop_constraint(
        "ck_iconclusions_status", "incremental_conclusions", type_="check"
    )

    # ③ 唯一键退回四列原版
    op.drop_index("uk_iconclusions_unique", table_name="incremental_conclusions")
    op.create_unique_constraint(
        "uk_iconclusions_unique",
        "incremental_conclusions",
        ["analysis_id", "chapter_id", "target_type", "target_id"],
    )

    # ④ 收紧成可空 → ⑤ 删列
    #    `comment` 同样要重复给：MODIFY COLUMN 会把未显式指定的属性重置。
    #    虽然下一步就删列了，但保持两条路径写法一致，少一个「这里为什么不一样」的疑问。
    op.alter_column(
        "incremental_conclusions",
        "status",
        existing_type=sa.String(16),
        nullable=True,
        server_default=sa.text(f"'{LEGACY_STATUS}'"),
        comment=STATUS_COMMENT,
    )
    op.drop_column("incremental_conclusions", "status")
