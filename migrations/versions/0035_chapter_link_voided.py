"""章节引用图：软作废状态与编辑/作废留痕（14 期 T212 · 迁移 0035）

Revision ID: 0035
Revises: 0034
Create Date: 2026-12-06

给 `document_chapter_links` 做四件事：

| | 变更前 | 变更后 |
|---|---|---|
| 状态 | `pending` / `approved`（两值） | `pending` / `approved` / **`voided`**（三值） |
| 新列 | — | `updated_by` / `updated_at` / `voided_by` / `voided_at` / `void_reason` |
| 唯一键 | `uk_chlinks_to_chapter` / `uk_chlinks_entity`（UNIQUE） | 同名**普通索引**（非唯一） |
| CHECK | `ck_chlinks_status` 两值 | DROP 后重建为三值 |

**为什么删除唯一键**（14 期 D1 拍板）

软作废要求「同一对章节 + 同一类型」可以**反复作废、重建、再作废**，
每一条历史行都要留着（行不删，是可解释性的基础）。

而原唯一键表达的是「全局唯一」，一旦引入 `voided` 历史行就必然撞键：

- 边 A 作废（`status='voided'`）→ 想重新加一条同源同类型同目标的边
  → 撞 1062，因为唯一索引**把 voided 的历史行也算进去**。

MySQL 的唯一索引表达不了「部分唯一」（只约束活跃行），生成列方案能表达，
但代价是引入生成列——MySQL 的生成列是**立即计算**的，`is_default` 之类字段一改
就会连带触发计算与索引维护（13 期已踩过「生成列立即计算导致唯一索引碰撞」的坑）。

所以本期采用**服务层判重**：删唯一键，改普通索引（保留查询性能），
「同一版本 + 同一源章节 + 同一类型 + 同一目标，最多一条 `status != 'voided'`」
由 `links.py` 在新增 / 编辑时校验，冲突返回 409 `DUPLICATE_CHAPTER_LINK`。

**判重维度不含 `source`**：原唯一键也不含它。若加上 `source`，
同源同类型同目标就能同时存在「规则边」与「人工边」，
等于**放宽**了既有约束——这是行为变更，不是本期要做的。

**为什么 CHECK 必须 DROP 后重建**

MySQL 不支持原地修改 CHECK 表达式，只能 `DROP CHECK` + `ADD CONSTRAINT`。
`ck_chlinks_status` 的真实约束名以 `SHOW CREATE TABLE` 实测为准
（实测为 `CONSTRAINT ck_chlinks_status CHECK (...)`）。

**upgrade 的顺序**：

1. 先加 5 个**可空**列（存量行填 NULL，语义正确——存量行没被编辑过也没被作废过）；
2. DROP 两个唯一键 → 建同名普通索引；
3. DROP CHECK → 重建为三值 CHECK；
4. `alter_column` 更新 `status` 列注释（MySQL 的 MODIFY COLUMN 是全量替换语义，
   不显式给 `comment` 会被清成空串，`alembic check` 报 `modify_comment` 漂移）。

**downgrade 必须先删 voided 行**（与 `0028` 删 pending、`0034` 删 archived 同 precedent）：

⚠️ **这是 downgrade 删数据**。`voided` 行是「已被人工作废」的边，
降级到 0034 后旧代码不认识这个状态值，留着会变成 `status IS NULL` 的孤儿行
（CHECK 重建时也必然失败，因为两值枚举里没有 `voided`）。

**为什么是「物理删除」而不是「回填成 approved」**：
回填成 `approved` 有两个致命问题——

1. **唯一键会撞**：同一对章节可能有多条 voided 历史行，回填后同时变 approved，
   重建唯一键时撞 1062；
2. **语义错误且危险**：作废的边**本来就不该参与扩散**，回填成 approved 会让
   它们重新进入图传播，把用户明确否决掉的引用关系当成有效事实。

物理删除的代价是「作废痕迹丢失」——这是回退到旧版本的固有代价，
无法在 schema 层面绕开（除非把作废行挪到别的表，那是另一个设计）。

**降级后旧代码的行为**：旧代码全部用 `status='approved'` 白名单
（`second_pass.py` / `impact.py`），残留的 voided 行会被忽略、不会 500；
风险只在「旧前端不认识该状态」，回滚时前后端同批退回。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import BIGINT, DATETIME

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 三态：待评审 / 已生效 / 已作废。
CHAPTER_LINK_STATUSES = ("pending", "approved", "voided")

# 列注释。**迁移与 ORM 两侧必须逐字一致**（否则 `alembic check` 报 modify_comment 漂移）。
STATUS_COMMENT = (
    "pending=待评审（仅 AI 产出）；approved=已生效；voided=已作废（软作废，行仍在）"
)
# downgrade 退回 0034 时用两值文案——注释必须与当时的 CHECK 口径一致，
# 否则库里会留下「注释说三个状态、CHECK 只认两个」的错配。
LEGACY_STATUS_COMMENT = "pending=待评审（仅 AI 产出）；approved=已生效"
UPDATED_BY_COMMENT = "最后一次编辑人"
UPDATED_AT_COMMENT = "最后一次编辑时间"
VOIDED_BY_COMMENT = "作废人"
VOIDED_AT_COMMENT = "作废时间"
VOID_REASON_COMMENT = "作废原因（可选，供后人复盘）"

# 被降级为普通索引的两个唯一键名（沿用原名，避免查询语句大改）。
CHAPTER_INDEX_NAME = "uk_chlinks_to_chapter"
ENTITY_INDEX_NAME = "uk_chlinks_entity"


def _enum_sql(values: tuple[str, ...]) -> str:
    joined = ",".join(f"'{value}'" for value in values)
    return f"IN ({joined})"


def upgrade() -> None:
    # ① 先加 5 个可空列。存量行填 NULL —— 语义正确：
    #    存量行既没被编辑过（updated_* 为 NULL），也没被作废过（voided_* 为 NULL）。
    op.add_column(
        "document_chapter_links",
        sa.Column(
            "updated_by",
            BIGINT(unsigned=True),
            nullable=True,
            comment=UPDATED_BY_COMMENT,
        ),
    )
    op.add_column(
        "document_chapter_links",
        sa.Column(
            "updated_at",
            DATETIME(fsp=3),
            nullable=True,
            comment=UPDATED_AT_COMMENT,
        ),
    )
    op.add_column(
        "document_chapter_links",
        sa.Column(
            "voided_by",
            BIGINT(unsigned=True),
            nullable=True,
            comment=VOIDED_BY_COMMENT,
        ),
    )
    op.add_column(
        "document_chapter_links",
        sa.Column(
            "voided_at",
            DATETIME(fsp=3),
            nullable=True,
            comment=VOIDED_AT_COMMENT,
        ),
    )
    op.add_column(
        "document_chapter_links",
        sa.Column(
            "void_reason",
            sa.String(200),
            nullable=True,
            comment=VOID_REASON_COMMENT,
        ),
    )

    # ② 两个唯一键 → 同名普通索引。
    #    用 `drop_index` 而不是 `drop_constraint(type_="unique")`：这两个键是
    #    `0014` 用 `op.create_index(unique=True)` 建的**唯一索引**
    #    （`SHOW CREATE TABLE` 里是 `UNIQUE KEY`），两者在 MySQL 上都转译成
    #    `DROP INDEX`，但 `drop_index` 与建它的 `create_index` 是同源操作，语义直白。
    op.drop_index(CHAPTER_INDEX_NAME, table_name="document_chapter_links")
    op.create_index(
        CHAPTER_INDEX_NAME,
        "document_chapter_links",
        ["version_id", "from_chapter_id", "link_type", "to_chapter_id"],
    )
    op.drop_index(ENTITY_INDEX_NAME, table_name="document_chapter_links")
    op.create_index(
        ENTITY_INDEX_NAME,
        "document_chapter_links",
        ["version_id", "from_chapter_id", "link_type", "entity"],
    )

    # ③ CHECK 两值 → 三值。MySQL 不支持原地改 CHECK，必须 DROP 后重建。
    op.drop_constraint(
        "ck_chlinks_status", "document_chapter_links", type_="check"
    )
    op.create_check_constraint(
        "ck_chlinks_status",
        "document_chapter_links",
        f"status {_enum_sql(CHAPTER_LINK_STATUSES)}",
    )

    # ④ 更新 status 列注释，让库里写清三个状态的含义。
    #    `existing_type` 必须显式给出：MySQL 的 CHANGE/MODIFY COLUMN 要求带上
    #    已有类型，alembic 不会自动推断（不写会报
    #    "All MySQL CHANGE/MODIFY COLUMN operations require the existing type"）。
    #    `server_default` 与 `comment` 也必须重复给：MODIFY COLUMN 是全量替换语义，
    #    未显式指定的属性会被重置（实测：列注释被清成空串，alembic check 报漂移）。
    op.alter_column(
        "document_chapter_links",
        "status",
        existing_type=sa.String(16),
        nullable=False,
        server_default=sa.text("'approved'"),
        comment=STATUS_COMMENT,
    )


def downgrade() -> None:
    # ① **必须先删 voided 行**——两值 CHECK 里没有 'voided'，重建必然失败；
    #    且回填成 'approved' 会让「被人工否决的边」重新参与图传播（语义错误）。
    #    ⚠️ 这是 downgrade 删数据：作废痕迹会随之丢失，是回退的固有代价。
    op.execute(
        sa.text("DELETE FROM document_chapter_links WHERE status = 'voided'")
    )

    # ② CHECK 退回两值
    op.drop_constraint(
        "ck_chlinks_status", "document_chapter_links", type_="check"
    )
    op.create_check_constraint(
        "ck_chlinks_status",
        "document_chapter_links",
        f"status {_enum_sql(('pending', 'approved'))}",
    )

    # ③ 普通索引 → 唯一键（退回 0034 的形态）
    op.drop_index(CHAPTER_INDEX_NAME, table_name="document_chapter_links")
    op.create_unique_constraint(
        CHAPTER_INDEX_NAME,
        "document_chapter_links",
        ["version_id", "from_chapter_id", "link_type", "to_chapter_id"],
    )
    op.drop_index(ENTITY_INDEX_NAME, table_name="document_chapter_links")
    op.create_unique_constraint(
        ENTITY_INDEX_NAME,
        "document_chapter_links",
        ["version_id", "from_chapter_id", "link_type", "entity"],
    )

    # ④ 删 5 列。`comment` 同样要重复给：MODIFY COLUMN 会把未显式指定的属性重置。
    #    这里给**两值**文案——降级后的库里不该再出现「已作废」的说法，
    #    否则注释与两值 CHECK 口径错配。
    op.alter_column(
        "document_chapter_links",
        "status",
        existing_type=sa.String(16),
        nullable=False,
        server_default=sa.text("'approved'"),
        comment=LEGACY_STATUS_COMMENT,
    )
    op.drop_column("document_chapter_links", "void_reason")
    op.drop_column("document_chapter_links", "voided_at")
    op.drop_column("document_chapter_links", "voided_by")
    op.drop_column("document_chapter_links", "updated_at")
    op.drop_column("document_chapter_links", "updated_by")
