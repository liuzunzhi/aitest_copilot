"""增量分析新链路的匹配结果表 + 分析根列 + 留痕枚举 + 匹配模板（15 期 T230）

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-11

15 期「增量分析终局重构」新链路的**数据底座**，四件事（顺序不可换）：

1. 建表 `incremental_match_results`：新链路的匹配结果行；
2. `incremental_analyses` 加 `root_chapter_ids JSON NULL`：记录本次分析根；
3. 扩 `llm_run_logs.task_type` 的 CHECK：加 `'incremental_match'`；
4. 播种匹配模板 `增量分析·匹配助手·防呆`（`task_type='incremental'`）。

**为什么新链路仍用 `incremental_analyses`（架构裁决 C2）**

`incremental_labels.analysis_id` 与 `baseline_new_drafts.analysis_id` 都有
**外键**指向 `incremental_analyses.id`，而 `apply.write_labels` / `adopt_draft`
都硬编码要 `IncrementalAnalysis` 对象。另建表 → 新链路的 `analysis_id`
在 `incremental_analyses` 里不存在 → 复用写路径直接撞外键 1452。
所以本期**只建结果表，不建分析表**（详见 spec §1.4）。

**为什么唯一键不含 `root_chapter_id`（P1-5 裁决）**

同一需求实体（「登录失败次数限制」）可能在 2.2 和 2.3 两章都被提到。
唯一键带上 `root_chapter_id` 会落**两行**——用户在主表看到两个同名实体，
会以为是两个不同的东西。去掉后按「实体名 + 类型」去重，
`root_chapter_id` 记录**首次出现**的位置。跨分析不受影响（唯一键以
`analysis_id` 打头）。

**为什么 `draft_id` 不建外键**

与 `baseline_new_drafts` 三个溯源列的既有做法一致——它们只是溯源快照，
建外键会让「删文档版本」被草稿行挡住。本期零新增建外键的表。

**为什么 `graph_path` 只存 id 不存标题（S-2 裁决）**

章节改名后，历史记录的链路标题不该被冻在旧值上。前端用 `scope-tree`
返回的章节树拼可读链，查不到才降级成 `章节 #id`（与既有 `via_chapters` 同口径）。

**upgrade 的顺序（都是踩过坑的）**

1. **先扩 `llm_run_logs` 的 CHECK 再播种模板 / 写留痕**：反了的话插入
   `task_type='incremental_match'` 的行会被旧 CHECK 拒（MySQL 3819）。
   见 `0027_chapter_link_ai_template.py` 的同款说明。
2. **MySQL 不允许直接改 CHECK**，必须先 `drop_constraint` 再
   `create_check_constraint`（08 期在 `llm_run_logs` 上踩过同一件事，
   见 `0023_test_cases.py:279-285`）。
3. **`prompt_templates.task_type` 的 CHECK 不用动**：匹配模板用的是
   `task_type='incremental'`（spec §2.9 裁决 A——既有的 `incremental` 枚举值
   已在 CHECK 里），所以本期**只扩 `llm_run_logs` 一个 CHECK**。

**downgrade 的顺序（⚠️ 会改数据，代价见下）**

MySQL DDL **非事务**：中途失败库会停在半成品状态。降级必须按这个顺序：

1. 删表 `incremental_match_results`（新链路的全部结果行随之消失）；
2. **清留痕行** `llm_run_logs.task_type='incremental_match'`——残留会让
   旧 CHECK 重建失败（3819）。这正是 0027 与 0023 都踩过的坑；
3. 重建旧 CHECK（六值）；
4. **停用**匹配模板（`status='disabled'`）——见下；
5. 删 `incremental_analyses.root_chapter_ids` 列。

**⚠️ 为什么 downgrade 是「停用」而不是「物理删除」匹配模板**

- **不能物理删**：`incremental_analyses.template_id` → `prompt_templates.id`
  的外键是 `NO ACTION`（实测 FK 清单），新链路的分析记录引用着这个模板 →
  删模板报 **1451**。要物理删就得连带删分析记录 → 再连带删
  `test_point_analyses`（同样是 `NO ACTION`）→ 再连带删 `test_points`——
  **代价是删掉用户的测试点**，不值得。
- **停用就够了**：旧页面的模板下拉只取 `status='active'` 的模板
  （`app/llm_admin/template_service.py::readonly_templates`），旧链路的
  `_load_template` 也会拒绝非 active 的模板 → 停用后**既看不到也用不了**，
  用户不会再误选它跑出空分析。
- **数据不丢**：模板行仍在，管理员可在系统设置页查看 / 删改。
  回滚到 15 期时重新激活即可（见 upgrade 的 upsert）。

**为什么播种用 upsert（`ON DUPLICATE KEY UPDATE`）**

唯一键 `uk_ptemplates_type_name (task_type, name)`。若先 downgrade
（模板被停用、行仍在）再 upgrade，普通 INSERT 会撞 **1062**。
upsert 让迁移**可重复执行**：行不存在就插入，已存在就重置为
`status='active'` + 还原正文 + `version_no=1`。

**为什么不改 `incremental_analyses` 的既有列**

本期只**加**一列 `root_chapter_ids`，既有列一个都不动。
既有 4 张增量结果表（`incremental_conclusions` / `incremental_decisions` /
`incremental_conflicts` / `incremental_labels`）**表结构零改动**——
这是双轨制的核心前提，动了旧链路就破，既有 e2e 全红。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTS = {
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
}

# ---------------------------------------------------------------- 留痕枚举
# `llm_run_logs.task_type` 的 CHECK：旧六值 → 新七值。
# **upgrade / downgrade 各写一份常量**（`OLD_` / `NEW_` 前缀）——
# 两个方向的 CHECK 口径不同，注释也必须同步退回（验证约定 §3.6 铁律五）。
OLD_RUN_LOG_TASK_TYPES = (
    "incremental_first",
    "incremental_second",
    "provider_test",
    "test_point",
    "test_case",
    "chapter_link_analyze",
)
NEW_RUN_LOG_TASK_TYPES = (*OLD_RUN_LOG_TASK_TYPES, "incremental_match")

# ---------------------------------------------------------------- 匹配模板
MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"
MATCH_TEMPLATE_DESCRIPTION = "15 期新链路：需求实体 × 候选基线的防呆匹配（L1 语义 + L2 护栏）"

# L1 规范全文（spec §3.3，**逐字不改**）。
# 前缀 `[MATCH_SYSTEM]` 是 `MockProvider` 的分流锚点（与既有
# `[INCREMENTAL_SYSTEM]` / `[TEST_POINT_SYSTEM]` 同构）——
# 改文案不动前缀；前缀变了 Mock 就分流不到，结果全被护栏丢弃。
MATCH_SYSTEM_PROMPT = """[MATCH_SYSTEM] 你是测试基线匹配助手。给定一个新需求中的功能实体和候选基线功能列表，判断新需求修改/扩展/依赖于哪个现有功能。

匹配规则（按优先级）：

先看功能归属，再看实现方式：兄弟认证方式视为同一功能的新增方式（如账号密码/短信/扫码登录都算「登录」，互相属于 modify）；参数、阈值、次数的改动属于同一功能的规则变更（判 modify），不同功能即使技术上有相似代码也不匹配。

功能实体 vs 入口/页面：优先匹配功能实体，而非入口（如"收藏夹入口"匹配「商品收藏」而非「用户中心」）。

候选项有多个同类基线时，选主功能那个：「登录失败次数限制」「账号锁定时长」等同类约束，必须全部指向同一条主基线，不要让它们散落到边缘基线上。

严格区分同名不同域：候选基线若出现「数据库账号口令」「Session攻击防护」等运维侧词，说明与业务用户登录不是同一件事，坚决不匹配。

参数/约束类变更判定：当新需求实体是规则（如限制次数、时效）时，一律判 modify（changed），不是 new。只有该功能本身在候选基线里不存在时，才判 new。

拒答标准：全新业务领域即使依赖现有数据模型或页面，也必须输出 null。

输出格式（只输出 JSON，不要其他内容）：
{
  "match": "modify" | "depend" | "null",
  "has_history": true,
  "impact_level": "none" | "low" | "medium" | "high",
  "confidence": 0.0,
  "reasons": ["理由1", "理由2"]
}"""

# 用户提示词只放**基线指令**；具体的三段内容（`## 新需求实体` /
# `## 候选基线功能列表` / `## 输出要求`）由 `app/incremental/match_prompt.py`
# 在运行时按固定顺序装配（spec plan §2.9）。前缀 `[MATCH_USER]` 是
# 装配结果的锚点（用例断言「以 `[MATCH_USER]` 开头」）。
MATCH_USER_PROMPT = (
    "[MATCH_USER] 请对照下面的「新需求实体」与「候选基线功能列表」，"
    "判断新需求修改/扩展/依赖于哪个现有功能。"
)


def _enum_sql(values: tuple[str, ...]) -> str:
    """把枚举拼成 CHECK 约束的 SQL 字面量片段。"""
    joined = ",".join(f"'{value}'" for value in values)
    return f"IN ({joined})"


def upgrade() -> None:
    # ------------------------------------------------------------------
    # ① 建表：incremental_match_results
    # ------------------------------------------------------------------
    op.create_table(
        "incremental_match_results",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column(
            "analysis_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="归属的增量分析记录（分析记录删除时级联删除）",
        ),
        sa.Column(
            "root_chapter_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="该需求实体首次出现的章节（去重后保留首次位置）",
        ),
        sa.Column(
            "entity_type",
            sa.String(length=16),
            nullable=False,
            comment="需求侧实体类型：function / feature_point",
        ),
        sa.Column(
            "entity_name",
            sa.String(length=255),
            nullable=False,
            comment="需求侧实体名（新增类结果即新实体名）",
        ),
        sa.Column(
            "matched_target_type",
            sa.String(length=16),
            nullable=True,
            comment="匹配到的基线实体类型；新增类为空",
        ),
        sa.Column(
            "matched_target_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="匹配到的基线实体 id；新增类为空（多态，不建外键）",
        ),
        sa.Column(
            "category",
            sa.String(length=16),
            nullable=False,
            comment="匹配类别：new 新增 / changed 变更 / affected 受影响",
        ),
        sa.Column(
            "impact_level",
            sa.String(length=16),
            nullable=False,
            comment="影响等级：none / low / medium / high（与 match 正交）",
        ),
        sa.Column(
            "confidence",
            mysql.DECIMAL(3, 2),
            nullable=False,
            comment="模型给出的置信度（低于阈值标为待人工确认）",
        ),
        sa.Column(
            "reasons",
            sa.JSON(),
            nullable=False,
            comment="模型逐条理由",
        ),
        sa.Column(
            "diff_excerpt",
            mysql.MEDIUMTEXT(),
            nullable=True,
            comment="变更前后对比（详情抽屉证据段）；无溯源可比时为空",
        ),
        sa.Column(
            "graph_path",
            sa.JSON(),
            nullable=True,
            comment="传导链路（只存章节 id，不存标题）",
        ),
        sa.Column(
            "guard_note",
            sa.String(length=500),
            nullable=True,
            comment="L2 护栏的改判 / 剔除留痕",
        ),
        sa.Column(
            "draft_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="新增类对应的草稿行 id（不建外键：草稿只是溯源快照）",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'active'"),
            comment="结果状态：active 有效 / archived 已归档（行仍在）",
        ),
        sa.Column(
            "created_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
            comment="创建时间",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_imatchresults_analysis",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["root_chapter_id"],
            ["document_chapters.id"],
            name="fk_imatchresults_chapter",
        ),
        sa.CheckConstraint(
            "entity_type IN ('function','feature_point')",
            name="ck_imatchresults_entity_type",
        ),
        sa.CheckConstraint(
            "category IN ('new','changed','affected')",
            name="ck_imatchresults_category",
        ),
        sa.CheckConstraint(
            "impact_level IN ('none','low','medium','high')",
            name="ck_imatchresults_impact_level",
        ),
        sa.CheckConstraint(
            "status IN ('active','archived')",
            name="ck_imatchresults_status",
        ),
        **TABLE_OPTS,
    )
    # 唯一键**不含 root_chapter_id**：同一实体在多章出现只留一行。
    op.create_index(
        "uk_imatchresults_unique",
        "incremental_match_results",
        ["analysis_id", "entity_type", "entity_name", "status"],
        unique=True,
    )
    op.create_index(
        "idx_imatchresults_category",
        "incremental_match_results",
        ["analysis_id", "category"],
    )
    op.create_index(
        "idx_imatchresults_impact",
        "incremental_match_results",
        ["analysis_id", "impact_level"],
    )
    # root_chapter_id 的外键需要索引（否则 MySQL 自动建一个，名字不可控）
    op.create_index(
        "idx_imatchresults_chapter",
        "incremental_match_results",
        ["root_chapter_id"],
    )

    # ------------------------------------------------------------------
    # ② incremental_analyses 加「分析根」列
    # ------------------------------------------------------------------
    # **只加不改**：既有列一个都不动（既有 4 张结果表同样零改动）。
    op.add_column(
        "incremental_analyses",
        sa.Column(
            "root_chapter_ids",
            sa.JSON(),
            nullable=True,
            comment="本次分析根的章节 id 列表（可复现；旧记录为空）",
        ),
    )

    # ------------------------------------------------------------------
    # ③ 扩 llm_run_logs.task_type 的 CHECK
    # ------------------------------------------------------------------
    # **必须先于**写留痕 / 播种，否则 MySQL 3819。
    op.drop_constraint("ck_llmlogs_task_type", "llm_run_logs", type_="check")
    op.create_check_constraint(
        "ck_llmlogs_task_type",
        "llm_run_logs",
        f"task_type {_enum_sql(NEW_RUN_LOG_TASK_TYPES)}",
    )

    # ------------------------------------------------------------------
    # ④ 播种匹配模板
    # ------------------------------------------------------------------
    # upsert：先 downgrade（模板被停用、行仍在）再 upgrade 时不会撞 1062。
    # created_at / updated_at 走 server default，不手写时间。
    op.execute(
        sa.text(
            "INSERT INTO prompt_templates "
            "(name, task_type, description, system_prompt, user_prompt, version_no, status) "
            "VALUES (:name, 'incremental', :description, :system_prompt, "
            ":user_prompt, 1, 'active') "
            "ON DUPLICATE KEY UPDATE "
            "description = VALUES(description), "
            "system_prompt = VALUES(system_prompt), "
            "user_prompt = VALUES(user_prompt), "
            "version_no = VALUES(version_no), "
            "status = VALUES(status)"
        ).bindparams(
            name=MATCH_TEMPLATE_NAME,
            description=MATCH_TEMPLATE_DESCRIPTION,
            system_prompt=MATCH_SYSTEM_PROMPT,
            user_prompt=MATCH_USER_PROMPT,
        )
    )


def downgrade() -> None:
    # ------------------------------------------------------------------
    # ① 删新表（新链路的全部结果行随之消失）
    # ------------------------------------------------------------------
    # 先删表再动别的：分析记录删掉时本表已 CASCADE，但先显式删干净，
    # 避免后面删 `incremental_analyses` 时留下悬空引用。
    op.drop_table("incremental_match_results")

    # ------------------------------------------------------------------
    # ② 清留痕行 —— **必须在重建旧 CHECK 之前**
    # ------------------------------------------------------------------
    # 残留的 `task_type='incremental_match'` 会让旧 CHECK 重建失败（3819）。
    # 这是 0027 与 0023 都踩过的坑。
    op.execute(
        sa.text("DELETE FROM llm_run_logs WHERE task_type = 'incremental_match'")
    )

    # ------------------------------------------------------------------
    # ③ 重建旧 CHECK（六值）
    # ------------------------------------------------------------------
    op.drop_constraint("ck_llmlogs_task_type", "llm_run_logs", type_="check")
    op.create_check_constraint(
        "ck_llmlogs_task_type",
        "llm_run_logs",
        f"task_type {_enum_sql(OLD_RUN_LOG_TASK_TYPES)}",
    )

    # ------------------------------------------------------------------
    # ④ 停用匹配模板（**不物理删除**）
    # ------------------------------------------------------------------
    # 物理删会被 `incremental_analyses.template_id` 的外键（NO ACTION）挡住
    # → 1451；硬删就要连带删分析记录 → 再连带删 test_point_analyses / test_points
    # → 删掉用户的测试点。停用的效果等价（旧下拉只取 active，旧链路
    # `_load_template` 也拒绝非 active），数据却不丢。
    op.execute(
        sa.text(
            "UPDATE prompt_templates SET status = 'disabled' "
            "WHERE task_type = 'incremental' AND name = :name"
        ).bindparams(name=MATCH_TEMPLATE_NAME)
    )

    # ------------------------------------------------------------------
    # ⑤ 删分析根列
    # ------------------------------------------------------------------
    op.drop_column("incremental_analyses", "root_chapter_ids")
