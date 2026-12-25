"""增量分析模型（05-incremental 第一期）。

三张表：

- `prompt_templates` 提示词模板：本期只读，由迁移播种一条 `incremental` 模板。
  模板内容必须来自数据库，这样改文案不用改代码、不用发版。
- `incremental_analyses` 分析记录：一次分析一行，记录模板快照、比对基准、
  文档版本、状态与统计。
- `incremental_conclusions` 第一遍局部结论：逐条落库，带章节与目标。
  被丢弃的结论（越界、`new`）**不落本表**，只记进 `analyses.stats.discarded`。

与 04 的硬约束：表名 `incremental_analyses`、列 `baseline_revision_id`、
列 `status` 三个名字不能改——`app/baselines/references.py` 的引用解析器
按这三个名字探测，改一个字「快照被引用禁止删除」就会静默失效。
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    text,
)
from sqlalchemy.dialects.mysql import BIGINT, DATETIME, DECIMAL, INTEGER, MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.common.db import Base

_TABLE_OPTS = {
    "mysql_engine": "InnoDB",
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}

TASK_TYPES = (
    "document_parse",
    "incremental",
    "test_point",
    "test_case",
    # 10 期新增：流程基线的文档反推（PRD 2.4.2「流程基线 · 来源：文档反推」）。
    # **必须独立成一个类型**：复用 `document_parse` 会让 04 的推导下拉里
    # 混进流程基线模板，而 04 的服务端只校验 `task_type == 'document_parse'`
    # （`app/baselines/service.py:2416-2420`）——选错不报错，
    # 解析器会拿到 `{"scenarios": [...]}` 直接根结构校验失败，
    # 报错信息完全指不到真因。
    "process_baseline",
    # 12 期新增：章节引用图的 AI 分析。
    # 同理**必须独立**：引用分析的输出契约是 `{"references": [...]}`，
    # 与增量分析的 `{"conclusions": [...]}`、流程基线的 `{"scenarios": [...]}`
    # 根结构都不同，复用任何一个都会让根结构校验失败。
    "chapter_link_analyze",
)
TEMPLATE_STATUSES = ("active", "disabled")
ANALYSIS_STATUSES = ("pending", "running", "succeeded", "failed")
SPLIT_GRANULARITIES = ("chapter",)
TARGET_TYPES = ("function", "feature_point")
CONCLUSION_LABEL_TYPES = ("changed", "affected", "unchanged")
# 13 期 T193：结论行的归档状态。`archived` = 本轮已结清（**行仍在**，可查）。
# 唯一键含这一列，归档行与后续重跑产生的新行才能共存（spec §4.2 / F11）。
CONCLUSION_STATUSES = ("active", "archived")
SECOND_PASS_STATUSES = ("running", "succeeded", "failed")
DECISION_TYPES = ("changed", "affected", "unchanged")
CONFLICT_TYPES = ("conflict", "possible_impact", "new")
CONFLICT_STATUSES = ("pending", "confirmed", "rejected")
# 第三期：产出段状态。NULL 表示从未应用过。
APPLY_STATUSES = ("running", "succeeded", "failed")
# 产出段只写变更类标签，「确实没变」不落标签
APPLIED_LABEL_TYPES = ("changed", "affected")

# ---- 15 期 T230：新链路（基线精准比对 + 图扩散 + 防呆匹配）----
#
# 新链路的分析记录**仍用 `incremental_analyses`**（架构裁决 C2），
# 不新建分析表——`incremental_labels` / `baseline_new_drafts` 的外键都指向
# `incremental_analyses.id`，另建表会让 `apply.write_labels` / `adopt_draft`
# 全部撞外键 1452（详见 spec §1.4）。
#
# 匹配结果**另存一张表**（`incremental_match_results`）：既有 4 张结果表
# （conclusions / decisions / conflicts / labels）**表结构零改动**——
# 双轨制的核心前提，动了旧链路就破。
MATCH_RESULT_ENTITY_TYPES = ("function", "feature_point")
# 三类匹配结果。`new` 是「基线里没有对应」——它**不出现在主表**（主表只放
# changed / affected，因为【应用变更】走 `apply.write_labels`，它只接受这两个），
# 新增类走草稿通道（既有 `baseline_new_drafts` 表，13 期已定）。
MATCH_RESULT_CATEGORIES = ("new", "changed", "affected")
# 影响等级。**与 category 正交**：一个 modify 可以是 low（阈值调整），
# 一个 depend 不会超过 medium。`none` 只用于新增类（UI 显示 `—`）。
MATCH_RESULT_IMPACT_LEVELS = ("none", "low", "medium", "high")
# 结果行状态。与结论行同口径：`archived` = 已归档（**行仍在**，可查）。
MATCH_RESULT_STATUSES = ("active", "archived")


class PromptTemplate(Base):
    """提示词模板。本期只被读取，不做增删改查接口。"""

    __tablename__ = "prompt_templates"
    __table_args__ = (
        Index("uk_ptemplates_type_name", "task_type", "name", unique=True),
        CheckConstraint(
            "task_type IN "
            "('document_parse','incremental','test_point','test_case',"
            "'process_baseline','chapter_link_analyze')",
            name="ck_ptemplates_task_type",
        ),
        CheckConstraint(
            "status IN ('active','disabled')", name="ck_ptemplates_status"
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    system_prompt: Mapped[str] = mapped_column(MEDIUMTEXT, nullable=False)
    user_prompt: Mapped[str] = mapped_column(MEDIUMTEXT, nullable=False)
    version_no: Mapped[int] = mapped_column(
        INTEGER(unsigned=True), nullable=False, server_default=text("1")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'active'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        server_onupdate=text("CURRENT_TIMESTAMP(3)"),
    )


class IncrementalAnalysis(Base):
    """一次增量分析。同步跑完第一遍后回填状态与统计。"""

    __tablename__ = "incremental_analyses"
    __table_args__ = (
        ForeignKeyConstraint(["project_id"], ["projects.id"], name="fk_ianalyses_project"),
        ForeignKeyConstraint(
            ["template_id"], ["prompt_templates.id"], name="fk_ianalyses_template"
        ),
        ForeignKeyConstraint(
            ["baseline_revision_id"],
            ["baseline_revisions.id"],
            name="fk_ianalyses_revision",
        ),
        ForeignKeyConstraint(["document_id"], ["documents.id"], name="fk_ianalyses_document"),
        ForeignKeyConstraint(
            ["document_version_id"],
            ["document_versions.id"],
            name="fk_ianalyses_version",
        ),
        ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_ianalyses_creator"),
        ForeignKeyConstraint(
            ["second_pass_template_id"],
            ["prompt_templates.id"],
            name="fk_ianalyses_2b_template",
        ),
        ForeignKeyConstraint(
            ["apply_revision_id"],
            ["baseline_revisions.id"],
            name="fk_ianalyses_apply_revision",
        ),
        Index("idx_ianalyses_project", "project_id"),
        Index("idx_ianalyses_template", "template_id"),
        # 04 引用解析器按该列查询，索引必须保留
        Index("idx_ianalyses_revision", "baseline_revision_id"),
        Index("idx_ianalyses_document", "document_id"),
        Index("idx_ianalyses_version", "document_version_id"),
        CheckConstraint(
            # `partial` = 部分成功（12.10 期 T181.5）：单章容错，
            # 至少一章成功、至少一章失败。迁移 0031 同步放宽。
            "status IN ('pending','running','succeeded','partial','failed')",
            name="ck_ianalyses_status",
        ),
        CheckConstraint(
            "split_granularity IN ('chapter')", name="ck_ianalyses_granularity"
        ),
        CheckConstraint(
            "second_pass_status IS NULL OR second_pass_status IN ('running','succeeded','failed')",
            name="ck_ianalyses_2b_status",
        ),
        CheckConstraint(
            "apply_status IS NULL OR apply_status IN ('running','succeeded','failed')",
            name="ck_ianalyses_apply_status",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    template_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    template_version: Mapped[int] = mapped_column(INTEGER(unsigned=True), nullable=False)
    provider: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'mock'")
    )
    baseline_revision_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    document_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    document_version_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    split_granularity: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'chapter'")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=3), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=3), nullable=True)
    # ---- 第二遍（第二期）。NULL 表示从未跑过；与第一遍 status 互不覆盖 ----
    second_pass_template_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="第二遍按点分治模板"
    )
    second_pass_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    second_pass_stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    second_pass_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    second_pass_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    second_pass_started_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3), nullable=True
    )
    second_pass_finished_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3), nullable=True
    )
    # ---- 产出段（第三期）。NULL 表示从未应用过；与第一遍 / 第二遍状态互不覆盖 ----
    apply_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    apply_stats: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    apply_revision_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="产物标签挂在哪份快照上"
    )
    apply_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    apply_error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    apply_started_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3), nullable=True
    )
    apply_finished_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3), nullable=True
    )
    # ---- 14 期 T216：绑定两个章节引用图快照 ----
    # **一律不建外键**——快照表只增不删，但分析记录要允许「快照被清理」后仍可读
    # （读侧缺失走 `snapshot_missing` 降级）。建外键会让快照清理阻塞分析记录。
    baseline_graph_snapshot_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="分析时用的基线图快照（不建外键：快照被清理后分析记录仍要可读）",
    )
    target_graph_snapshot_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="分析时用的目标版本图快照（不建外键：快照被清理后分析记录仍要可读）",
    )
    # ---- 15 期 T230：本次分析根（可复现）----
    # 旧记录为 NULL（它们没有「分析根」这个概念）。
    root_chapter_ids: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True,
        comment="本次分析根的章节 id 列表（可复现；旧记录为空）",
    )
    created_by: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class IncrementalConclusion(Base):
    """第一遍局部结论。目标为功能或功能点（多态，不建外键）。"""

    __tablename__ = "incremental_conclusions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_iconclusions_analysis",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["chapter_id"], ["document_chapters.id"], name="fk_iconclusions_chapter"
        ),
        # 同一次分析里，同一章节对同一目标的结论只留一条。
        # **含 `status`**（13 期 T193）：结清时结论行**归档而不删除**，
        # 归档后重跑要能再写一行新的——四列唯一键会让两者撞 1062。
        Index(
            "uk_iconclusions_unique",
            "analysis_id",
            "chapter_id",
            "target_type",
            "target_id",
            "status",
            unique=True,
        ),
        Index("idx_iconclusions_analysis", "analysis_id"),
        Index("idx_iconclusions_chapter", "chapter_id"),
        CheckConstraint(
            "target_type IN ('function','feature_point')",
            name="ck_iconclusions_target_type",
        ),
        CheckConstraint(
            "label_type IN ('changed','affected','unchanged')",
            name="ck_iconclusions_label_type",
        ),
        CheckConstraint(
            "status IN ('active','archived')",
            name="ck_iconclusions_status",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    chapter_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    chapter_title: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="落库时快照，章节改名不影响历史结论"
    )
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="功能或功能点 id（多态，不建外键）"
    )
    label_type: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(DECIMAL(3, 2), nullable=True)
    rationale: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    # 13 期 T193：`active` 有效 / `archived` 已归档（结清后归档，**行仍在**）。
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'active'"),
        comment="结论状态：active 有效 / archived 已归档（结清后归档，行仍在）",
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class IncrementalDecision(Base):
    """第二遍无争议裁决。目标为功能或功能点（多态，不建外键）。

    `new` 不落本表——新增没有基线 id，只能进 `incremental_conflicts`。
    """

    __tablename__ = "incremental_decisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_idecisions_analysis",
            ondelete="CASCADE",
        ),
        Index(
            "uk_idecisions_target",
            "analysis_id",
            "target_type",
            "target_id",
            unique=True,
        ),
        Index("idx_idecisions_analysis", "analysis_id"),
        CheckConstraint(
            "target_type IN ('function','feature_point')",
            name="ck_idecisions_target_type",
        ),
        CheckConstraint(
            "decision IN ('changed','affected','unchanged')",
            name="ck_idecisions_decision",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="功能或功能点 id（多态，不建外键）"
    )
    target_name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="裁决时快照名称"
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(DECIMAL(3, 2), nullable=True)
    rationale: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    evidence: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="{chapter_ids, conclusion_ids, propagated_from}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class IncrementalConflict(Base):
    """第二遍待人工裁决队列：冲突 / 可能连带变更 / 新增。

    不加数据库唯一键：`new` 的 `target_id` 为 NULL，唯一键对它会失效，
    去重由服务层保证（spec-phase2 §4.3）。
    """

    __tablename__ = "incremental_conflicts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_iconflicts_analysis",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["resolved_by"], ["users.id"], name="fk_iconflicts_resolver"
        ),
        Index("idx_iconflicts_analysis", "analysis_id"),
        Index("idx_iconflicts_status", "analysis_id", "status"),
        CheckConstraint(
            "target_type IN ('function','feature_point')",
            name="ck_iconflicts_target_type",
        ),
        CheckConstraint(
            "conflict_type IN ('conflict','possible_impact','new')",
            name="ck_iconflicts_type",
        ),
        CheckConstraint(
            "status IN ('pending','confirmed','rejected')",
            name="ck_iconflicts_status",
        ),
        CheckConstraint(
            "resolved_label_type IS NULL OR resolved_label_type IN ('changed','affected','unchanged')",
            name="ck_iconflicts_resolved_label",
        ),
        CheckConstraint(
            "(conflict_type = 'new' AND target_id IS NULL)"
            " OR (conflict_type <> 'new' AND target_id IS NOT NULL)",
            name="ck_iconflicts_target",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True), nullable=True, comment="new 没有基线 id"
    )
    target_name: Mapped[str] = mapped_column(String(255), nullable=False)
    conflict_type: Mapped[str] = mapped_column(String(16), nullable=False)
    candidates: Mapped[list] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'pending'")
    )
    resolved_label_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    resolved_by: Mapped[int | None] = mapped_column(BIGINT(unsigned=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class IncrementalLabel(Base):
    """产出段标签映射：分析 ↔ 04 基线标签（双向可追溯）。

    重跑产出走逻辑清除，旧映射行必须保留，因此唯一键只能是
    `(analysis_id, baseline_label_id)`；若按目标建唯一键，旧行会挡住新一行。
    查询「当前产出」时需与 `baseline_labels.status='active'` 联查。
    """

    __tablename__ = "incremental_labels"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_ilabels_analysis",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["baseline_label_id"],
            ["baseline_labels.id"],
            name="fk_ilabels_label",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["revision_id"], ["baseline_revisions.id"], name="fk_ilabels_revision"
        ),
        # 一个标签只能被一条映射行指向；重跑新增映射，不覆盖旧行
        Index(
            "uk_ilabels_analysis_label",
            "analysis_id",
            "baseline_label_id",
            unique=True,
        ),
        Index("idx_ilabels_analysis", "analysis_id"),
        Index("idx_ilabels_label", "baseline_label_id"),
        Index("idx_ilabels_revision", "revision_id"),
        # 普通索引：按目标查「本次分析产出的标签」
        Index(
            "idx_ilabels_target",
            "analysis_id",
            "target_type",
            "target_id",
            "label_type",
        ),
        CheckConstraint(
            "target_type IN ('function','feature_point')",
            name="ck_ilabels_target_type",
        ),
        CheckConstraint(
            "label_type IN ('changed','affected')", name="ck_ilabels_label_type"
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    baseline_label_id: Mapped[int] = mapped_column(BIGINT(unsigned=True), nullable=False)
    revision_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="标签挂在哪份快照上"
    )
    target_type: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True), nullable=False, comment="功能或功能点 id（多态，不建外键）"
    )
    label_type: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3), nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class IncrementalMatchResult(Base):
    """15 期新链路的匹配结果行：需求侧实体 × 候选基线的判定。

    **与既有 4 张结果表并存**（`incremental_conclusions` /
    `incremental_decisions` / `incremental_conflicts` / `incremental_labels`
    结构零改动）——双轨制的核心前提。

    | 列 | 语义 |
    |---|---|
    | `entity_type` / `entity_name` | **需求侧**实体（新增类结果即新实体名） |
    | `matched_target_type` / `matched_target_id` | 匹配到的**基线侧**实体；新增类为空 |
    | `category` | `new` / `changed` / `affected` |
    | `impact_level` | `none` / `low` / `medium` / `high`（**与 category 正交**） |
    | `diff_excerpt` | 变更前后对比（详情抽屉证据段）；无溯源可比时为空 |
    | `graph_path` | 传导链路，**只存章节 id 不存标题**（章节改名不影响历史） |
    | `guard_note` | L2 护栏的改判 / 剔除留痕 |
    | `draft_id` | 新增类对应的草稿行 id（**不建外键**：草稿只是溯源快照） |

    **唯一键不含 `root_chapter_id`**（P1-5 裁决）：同一需求实体在多章被提到
    只留一行，`root_chapter_id` 记首次出现的位置——否则用户在主表会看到
    两个同名实体，以为是两个不同的东西。
    """

    __tablename__ = "incremental_match_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_imatchresults_analysis",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["root_chapter_id"],
            ["document_chapters.id"],
            name="fk_imatchresults_chapter",
        ),
        # 按**实体**去重，不含 root_chapter_id（详见类 docstring）
        #
        # **含 `id`**（15.6 期 T265）：原键是
        # `(analysis_id, entity_type, entity_name, status)`，而 `status` 只有
        # `active` / `archived` 两态 → 同一实体的**第二条 archived 行**必然撞键
        # （撤销端点归档一行时，若该分析此前已有同实体名的 archived 行，
        # 就会撞 1062）。加上 `id`（自增主键，每行都不同）后
        # **归档与重跑永不撞键**。
        #
        # **为什么不用「再加一列轮次号」**：那要多一列 + 改落库代码；
        # `id` 已经在表里，加进索引是**零新增 DDL**（只改索引的列清单）。
        #
        # **为什么不影响既有查询**：唯一键**不被任何业务查询依赖**
        # （去重在 `match_context.extract_entities` 里做，靠 `seen` 集合）。
        Index(
            "uk_imatchresults_unique",
            "analysis_id",
            "entity_type",
            "entity_name",
            "status",
            "id",
            unique=True,
        ),
        Index("idx_imatchresults_category", "analysis_id", "category"),
        Index("idx_imatchresults_impact", "analysis_id", "impact_level"),
        Index("idx_imatchresults_chapter", "root_chapter_id"),
        CheckConstraint(
            "entity_type IN ('function','feature_point')",
            name="ck_imatchresults_entity_type",
        ),
        CheckConstraint(
            "category IN ('new','changed','affected')",
            name="ck_imatchresults_category",
        ),
        CheckConstraint(
            "impact_level IN ('none','low','medium','high')",
            name="ck_imatchresults_impact_level",
        ),
        CheckConstraint(
            "status IN ('active','archived')",
            name="ck_imatchresults_status",
        ),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        nullable=False,
        comment="归属的增量分析记录（分析记录删除时级联删除）",
    )
    root_chapter_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        nullable=False,
        comment="该需求实体首次出现的章节（去重后保留首次位置）",
    )
    entity_type: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="需求侧实体类型：function / feature_point"
    )
    entity_name: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="需求侧实体名（新增类结果即新实体名）"
    )
    matched_target_type: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="匹配到的基线实体类型；新增类为空"
    )
    matched_target_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="匹配到的基线实体 id；新增类为空（多态，不建外键）",
    )
    category: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="匹配类别：new 新增 / changed 变更 / affected 受影响",
    )
    impact_level: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="影响等级：none / low / medium / high（与 match 正交）",
    )
    confidence: Mapped[Decimal] = mapped_column(
        DECIMAL(3, 2),
        nullable=False,
        comment="模型给出的置信度（低于阈值标为待人工确认）",
    )
    reasons: Mapped[list] = mapped_column(JSON, nullable=False, comment="模型逐条理由")
    diff_excerpt: Mapped[str | None] = mapped_column(
        MEDIUMTEXT,
        nullable=True,
        comment="变更前后对比（详情抽屉证据段）；无溯源可比时为空",
    )
    graph_path: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="传导链路（只存章节 id，不存标题）"
    )
    guard_note: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="L2 护栏的改判 / 剔除留痕"
    )
    target_module_name: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment="新增类实体的目标模块名（模型判断；为空=基线里没有对应模块，交给用户填）",
    )
    # 17 期：人工改判留痕（4 列，全可空）。
    overridden_from: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="改判前的原目标（JSON：type/id）",
    )
    override_note: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="人工改判说明",
    )
    overridden_at: Mapped[datetime | None] = mapped_column(
        DATETIME(fsp=3),
        nullable=True,
        comment="改判时间",
    )
    overridden_by: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="改判操作人 id",
    )
    draft_id: Mapped[int | None] = mapped_column(
        BIGINT(unsigned=True),
        nullable=True,
        comment="新增类对应的草稿行 id（不建外键：草稿只是溯源快照）",
    )
    context_text: Mapped[str | None] = mapped_column(
        MEDIUMTEXT,
        nullable=True,
        comment="实体的原文上下文（JSON 信封：raw_context / context_lines / ai_description / ai_status / ai_model；所有类别都写，AI 两段仅新增类有值）",
    )
    hop_confidence: Mapped[list | None] = mapped_column(
        JSON,
        nullable=True,
        comment="传导链逐跳置信度（[{chapter_id, confidence, direction}]；无扩散时为 NULL）",
    )
    hit_line_index: Mapped[int | None] = mapped_column(
        INTEGER(unsigned=True),
        nullable=True,
        comment="命中行在 raw_context 块内的行号（1-based；定位不到为 NULL）",
    )
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        server_default=text("'active'"),
        comment="结果状态：active 有效 / archived 已归档（行仍在）",
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        comment="创建时间",
    )


class IncrementalMatchCandidate(Base):
    """匹配候选清单存档（15.6 期 T259/T260 · D1 方案 B「每轮一份」）。

    **为什么单独一张表，而不是把清单塞进结果行**：候选清单是
    「**这一轮的模型输入**」，不是「某一行的证据」——
    一轮 100 个实体共用同一份清单（60~80 条）。按行存 = 8000 条
    **逐字节相同**的副本。落**每轮一份** → 1 份，
    且「这行到底看到了什么」**可回答**（详情接口按 `analysis_id` 同源 join）。

    | 列 | 语义 |
    |---|---|
    | `analysis_id` | 归属分析记录；**唯一索引** → 一轮只能存一份 |
    | `payload` | 候选清单的 JSON 数组（**存档格式冻结**，见 `match_context.serialize_candidates`） |
    | `candidate_count` | 本轮候选数（= `payload` 数组长度） |

    **重跑语义**：同一 `analysis_id` 再跑一次会撞唯一索引 →
    落库前**先删该 `analysis_id` 的旧行**（只删存档行，不是业务数据）。
    """

    __tablename__ = "incremental_match_candidates"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id"],
            ["incremental_analyses.id"],
            name="fk_imatchcand_analysis",
            ondelete="CASCADE",
        ),
        # **一轮一份**（D1）：`analysis_id` 唯一索引
        Index("uk_imatchcand_analysis", "analysis_id", unique=True),
        Index("idx_imatchcand_count", "candidate_count"),
        _TABLE_OPTS,
    )

    id: Mapped[int] = mapped_column(BIGINT(unsigned=True), primary_key=True, autoincrement=True)
    analysis_id: Mapped[int] = mapped_column(
        BIGINT(unsigned=True),
        nullable=False,
        comment="归属的增量分析记录（分析记录删除时级联删除）",
    )
    payload: Mapped[str] = mapped_column(
        MEDIUMTEXT,
        nullable=False,
        comment="候选清单 JSON 数组（存档格式冻结：字段集手写，不随代码漂移）",
    )
    candidate_count: Mapped[int] = mapped_column(
        INTEGER(unsigned=True),
        nullable=False,
        comment="本轮候选数（等于 payload 数组长度）",
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIME(fsp=3),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        comment="创建时间",
    )


__all__ = [
    "ANALYSIS_STATUSES",
    "APPLIED_LABEL_TYPES",
    "APPLY_STATUSES",
    "CONCLUSION_LABEL_TYPES",
    "CONCLUSION_STATUSES",
    "CONFLICT_STATUSES",
    "CONFLICT_TYPES",
    "DECISION_TYPES",
    "IncrementalAnalysis",
    "IncrementalConclusion",
    "IncrementalConflict",
    "IncrementalDecision",
    "IncrementalLabel",
    "IncrementalMatchCandidate",
    "IncrementalMatchResult",
    "MATCH_RESULT_CATEGORIES",
    "MATCH_RESULT_ENTITY_TYPES",
    "MATCH_RESULT_IMPACT_LEVELS",
    "MATCH_RESULT_STATUSES",
    "PromptTemplate",
    "SECOND_PASS_STATUSES",
    "SPLIT_GRANULARITIES",
    "TARGET_TYPES",
    "TASK_TYPES",
    "TEMPLATE_STATUSES",
]
