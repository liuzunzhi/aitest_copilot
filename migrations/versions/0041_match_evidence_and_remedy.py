"""15.6 期「精准比对」证据与纠错闭环（迁移 0041）

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-18

**一条迁移吃四组**（D12「合并成一条」——要么全上要么全不上）：

| # | 内容 | 归属 |
|---|---|---|
| ① | **修 `uk_imatchresults_unique` 唯一键**（加 `id` 列） | T265（撤销端点的前置修复） |
| ② | 新表 `incremental_match_candidates`（候选清单存档，每轮一份） | T259 / T260 |
| ③ | `incremental_match_results` 加两列 + `MODIFY context_text` 注释 | T259 / T261 |
| ④ | `baseline_new_drafts` 加 `module_name_source` 列 + 播种语义补全模板 | T259 / T268 / T269 |

---

## ① 唯一键修复（**T265 的前置条件** · 本迁移最关键的一处）

**问题（实跑探针实测复现，非理论推演）**：

`uk_imatchresults_unique` 原为 `(analysis_id, entity_type, entity_name, status)`，
而 `status` 的 CHECK 只允许 `'active'` / `'archived'` 两态。
于是**同一分析 + 同一实体名的行最多只能有 2 条**（一条 active + 一条 archived）。

两种真实场景会撞 1062：

1. **【撤销】端点归档一行**（T265 · AC-433）：把某条 active 行置
   `status='archived'` → 若该分析此前已有同实体名的 archived 行
   （重跑产生的），**必然撞 1062** → 撤销直接 500；
2. **第三轮重跑**：`execute_match_run` 先把上一批 active 行批量置 archived
   → 若已存在一条同实体名的 archived 行，**批量 UPDATE 报 1062**
   → 第三轮重跑直接崩溃（**存量缺陷，非本期引入**）。

**修法**：唯一键**加一列 `id`**（自增主键，每行都不同）：

```
(analysis_id, entity_type, entity_name, status)
  → (analysis_id, entity_type, entity_name, status, id)
```

**为什么加 `id` 而不是加「轮次号」列**：

- `id` **已经在表里** → 修键是**零新增 DDL**（只改索引的列清单）；
- 加轮次号要多一列 + 改落库代码（还要想清楚归档时轮次号怎么算）。

**为什么不影响既有行为**：

- 唯一键**不被任何业务查询依赖**——实体的跨章去重在
  `match_context.extract_entities` 里做（靠内存里的 `seen` 集合），
  不靠数据库唯一键；
- 新键是**旧键的超集** → 存量行的唯一性约束**只会被放宽，不会被收紧**
  （原本合法的行在新键下依然合法）；
- `check_migration.py` 会核对索引的列清单与 ORM **逐字一致**。

**downgrade 要还原成四列** —— ⚠️ **可能撞键**：还原后，同一分析同一实体名
最多只能留 1 行 active + 1 行 archived。**若库里已存在多条同名 archived 行**
（例如用户撤销过、又重跑过），还原会报 1062。
→ **downgrade 先删掉多余的 archived 行**（只删「同一分析同一实体名有多条
archived」的那些），**保留每组的第一条**——归档行是痕迹，
但同键多行本身没有信息量，删掉重复的那些**不丢任何事实**。
**这是本期唯一的破坏性操作**（与 `0034` 的 downgrade 先删 archived 行同款
precedent）。

---

## ② 新表 `incremental_match_candidates`（D1 方案 B · 每轮一份）

**为什么单独一张表**：候选清单是「**这一轮的模型输入**」，不是「某一行的证据」。
一轮 100 个实体共用同一份清单（60~80 条）→ 按行存 = 8000 条**逐字节相同**的副本。
落**每轮一份** → 1 份，且「这行到底看到了什么」**可回答**。

- `analysis_id` **唯一索引** → 一轮只能存一份；
- `payload` 用 MEDIUMTEXT（候选 80 条 × 每条约 200 字 ≈ 16000 字）；
- **重跑语义**：同一 `analysis_id` 再跑一次会撞唯一索引 →
  落库前**先删该 `analysis_id` 的旧行**（只删存档行，不是业务数据）。

---

## ③④ 两列 + 一列 + 模板播种

- `hop_confidence` JSON：`[{chapter_id, confidence, direction}]`，
  与 `graph_path`（章节 id 数组）**一一对应**；无扩散时为 **NULL**（不是 `[]`）；
- `hit_line_index` INT UNSIGNED：命中行在 **`raw_context` 块内**的行号
  （1-based，**不是原文行号**——`context_lines.start/end` 是原文的窗口范围，
  两者坐标系不同）；定位不到为 NULL；
- `context_text` 的 `MODIFY COLUMN`：**必须重复三个属性**
  （`existing_type=MEDIUMTEXT` / `nullable=True` / `comment=…`）——
  MySQL 的 MODIFY COLUMN 是**全量替换语义**，漏一个属性会把它重置掉
  （`验证约定` §3.6 铁律一）；
- `module_name_source` VARCHAR(16) NULL：**不加 CHECK**（D9 已拍板），
  **三态**（`ai_suggested` / `confirmed` / NULL，评审修订 P2-6）；
- 播种语义补全模板（G-2）：`task_type='incremental'`（D11 —— **复用既有枚举，
  不改 CHECK**），`name='增量分析·语义补全·防呆'`（前缀区分于既有的
  `增量分析·匹配助手·防呆`）。**正文必须与 15.5 期模块常量逐字一致**
  （AC-454）——**内容零漂移**。

**首行必须保留 `[MATCH_SEMANTIC]` 前缀**——`app/llm/mock.py` 按 `startswith`
分流，改了前缀 Mock 就分流不到，语义补全会被打回匹配分支。

**迁移文件是历史快照，不许 import 别的迁移**（与 `0040` 的做法同款）：
`MATCH_SEMANTIC_SYSTEM_PROMPT` 在本文件里**逐字抄一份**。
改 `app/incremental/match_semantic.py` 的常量**不会**改到本迁移——
AC-454 的用例会钉住「两处逐字一致」，抄错一处就红。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# ---------------------------------------------------------------- 模板常量

# 语义补全模板（15.6 期 G-2 · D11）。
#
# `task_type='incremental'` —— **复用既有枚举，不改 CHECK**（D11 已拍板）。
# `name` 前缀区分于既有的 `增量分析·匹配助手·防呆`。
SEMANTIC_TEMPLATE_NAME = "增量分析·语义补全·防呆"
SEMANTIC_TEMPLATE_DESCRIPTION = "新增类实体的 AI 语义补全（15.5 期模块常量迁表）"

# 语义补全**没有 user 模板**（`build_semantic_prompt` 在代码里现拼），
# 但 `prompt_templates.user_prompt` 是 NOT NULL → 播种一个**说明性占位串**。
SEMANTIC_USER_PROMPT = (
    "语义补全的 user prompt 由后端现拼（实体清单 + 原文上下文 + 输出契约），"
    "本模板行的 user_prompt 不参与调用，仅为满足 NOT NULL 约束而存在。"
)

# `MATCH_SEMANTIC_SYSTEM_PROMPT` 的**逐字副本**。
#
# ⚠️ **必须与 `app/incremental/match_semantic.py` 的同名常量逐字一致**
# ——AC-454 断言「模板正文与模块常量逐字一致」。
# 两处刻意各写一份：迁移文件是**历史快照**，不许 import 别的迁移
# （改模块常量会连带改本迁移，等于让历史迁移跟着漂）。
#
# **首行的 `[MATCH_SEMANTIC]` 前缀一字不动**——`app/llm/mock.py` 按
# `startswith` 分流，改了前缀 Mock 就分流不到语义补全分支。
#
# **15.6 期 T269**：本副本**升到含 `module_name` 的版本**
# （T268.1 改了模块常量 → 输出契约加了 `module_name`；
# **迁表迁的是 T268 改过的正文** → 顺序不可颠倒，见 tasks §3 依赖图）。
MATCH_SEMANTIC_SYSTEM_PROMPT = """[MATCH_SEMANTIC] 你是需求语义补全助手。给定一批新需求实体和它们的原文上下文，为每个实体补一句**业务用途**说明。

要求：
- 只描述这个实体**是干什么用的**（业务语义），不要复述原文、不要输出接口路径、不要输出字段名；
- 每条说明**一句话**，不超过 200 字；
- 原文里**没有**业务信息时（只有路径、只有表头、只有编号），description 留空字符串；
- **归属模块**：能判断出这个实体属于哪个业务模块时，在 module_name 里给出模块名；**判断不出就留空**，不要硬凑；
- 只输出 JSON 数组，不要输出任何其他内容。

输出格式：
[
  {"index": 0, "description": "这条实体的业务用途说明", "module_name": "这条实体归属的模块名"}
]"""

# `context_text` 的新注释（**必须与 ORM 逐字一致**，否则 `alembic check` 报漂移）。
#
# D2 放宽后的口径：「**所有类别都写**，AI 两段仅新增类有值」。
CONTEXT_TEXT_COMMENT = (
    "实体的原文上下文（JSON 信封：raw_context / context_lines / ai_description / "
    "ai_status / ai_model；所有类别都写，AI 两段仅新增类有值）"
)

# `module_name_source` 的列注释（**必须与 ORM 逐字一致**）。
MODULE_NAME_SOURCE_COMMENT = (
    "所属模块名的来源：ai_suggested（模型推导）/ confirmed（用户采纳时确认）；为空=未填"
)


def _enum_sql(values: tuple[str, ...]) -> str:
    """把枚举拼成 CHECK 约束的 SQL 字面量片段。"""
    joined = ",".join(f"'{value}'" for value in values)
    return f"IN ({joined})"


def upgrade() -> None:
    # ------------------------------------------------------------------
    # ① 修唯一键：加 `id` 列
    # ------------------------------------------------------------------
    #
    # **必须先修键再建表 / 加列**：后面的 DDL（尤其是②的表）不依赖这个键，
    # 但①是本迁移的**前置修复**——T265 的撤销端点要靠它才不撞 1062。
    #
    # 用 `drop_index` 而不是 `drop_constraint(type_="unique")`：
    # 原键是 `0037` 用 `create_index(unique=True)` 建的**唯一索引**，
    # 两者在 MySQL 上都转译成 DROP INDEX，但 `drop_index` 与建它的
    # `create_index` 是**一对同源操作**，语义更直白（与 `0034` 同款）。
    op.drop_index("uk_imatchresults_unique", table_name="incremental_match_results")
    op.create_index(
        "uk_imatchresults_unique",
        "incremental_match_results",
        ["analysis_id", "entity_type", "entity_name", "status", "id"],
        unique=True,
    )

    # ------------------------------------------------------------------
    # ② 新表：incremental_match_candidates（候选清单存档，每轮一份）
    # ------------------------------------------------------------------
    op.create_table(
        "incremental_match_candidates",
        sa.Column("id", mysql.BIGINT(unsigned=True), autoincrement=True, nullable=False),
        sa.Column(
            "analysis_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="归属的增量分析记录（分析记录删除时级联删除）",
        ),
        sa.Column(
            "payload",
            mysql.MEDIUMTEXT(),
            nullable=False,
            comment="候选清单 JSON 数组（存档格式冻结：字段集手写，不随代码漂移）",
        ),
        sa.Column(
            "candidate_count",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            comment="本轮候选数（等于 payload 数组长度）",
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
            name="fk_imatchcand_analysis",
            ondelete="CASCADE",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_0900_ai_ci",
        # **不设表注释**：全库**只有列注释、没有表注释**（既有 40+ 张表都是如此）。
        # ORM 侧也不声明表注释 → 设了会让 `alembic check` 报 `remove_table_comment`
        # 漂移（实测踩到）。表的用途写在类 docstring 里。
    )
    # **一轮一份**（D1）：`analysis_id` 唯一索引
    op.create_index(
        "uk_imatchcand_analysis", "incremental_match_candidates", ["analysis_id"], unique=True
    )
    op.create_index(
        "idx_imatchcand_count", "incremental_match_candidates", ["candidate_count"]
    )

    # ------------------------------------------------------------------
    # ③ 结果行加两列
    # ------------------------------------------------------------------
    op.add_column(
        "incremental_match_results",
        sa.Column(
            "hop_confidence",
            sa.JSON(),
            nullable=True,
            comment="传导链逐跳置信度（[{chapter_id, confidence, direction}]；无扩散时为 NULL）",
        ),
    )
    op.add_column(
        "incremental_match_results",
        sa.Column(
            "hit_line_index",
            mysql.INTEGER(unsigned=True),
            nullable=True,
            comment="命中行在 raw_context 块内的行号（1-based；定位不到为 NULL）",
        ),
    )

    # ------------------------------------------------------------------
    # ④ `context_text` 的注解放宽（D2）
    # ------------------------------------------------------------------
    #
    # ⚠️ **必须重复三个属性**：`existing_type` / `nullable` / `comment`。
    # MySQL 的 MODIFY COLUMN 是**全量替换语义**——漏 `existing_type` 直接报错
    # （"All MySQL CHANGE/MODIFY COLUMN operations require the existing type"），
    # 漏 `comment` 则是**静默**把列注释清成空串（`alembic check` 随后报漂移）。
    op.alter_column(
        "incremental_match_results",
        "context_text",
        existing_type=mysql.MEDIUMTEXT(),
        nullable=True,
        # `context_text` **本来就没有默认值**（ORM 侧也没写 `server_default`），
        # 这里显式写 `None` —— MODIFY COLUMN 是全量替换语义，
        # **不写就等于「把它重置成默认值」**，写清楚才不会被后人误读。
        server_default=None,
        comment=CONTEXT_TEXT_COMMENT,
    )

    # ------------------------------------------------------------------
    # ⑤ 草稿表加一列（F-1）
    # ------------------------------------------------------------------
    op.add_column(
        "baseline_new_drafts",
        sa.Column(
            "module_name_source",
            sa.String(length=16),
            nullable=True,
            comment=MODULE_NAME_SOURCE_COMMENT,
        ),
    )

    # ------------------------------------------------------------------
    # ⑥ 播种语义补全模板（G-2）
    # ------------------------------------------------------------------
    #
    # upsert：先 downgrade（模板被停用、行仍在）再 upgrade 时不会撞 1062。
    # **必须用 `sa.text()` + 绑定参数**（Prompt 正文含引号 / 换行，
    # 字符串拼接必炸——15 期 T253 踩过的坑）。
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
            name=SEMANTIC_TEMPLATE_NAME,
            description=SEMANTIC_TEMPLATE_DESCRIPTION,
            system_prompt=MATCH_SEMANTIC_SYSTEM_PROMPT,
            user_prompt=SEMANTIC_USER_PROMPT,
        )
    )


def downgrade() -> None:
    # ------------------------------------------------------------------
    # ① 停用语义补全模板（**不物理删除**）
    # ------------------------------------------------------------------
    #
    # 物理删会被 `incremental_analyses.template_id` 的外键（NO ACTION）挡住
    # → 1451。停用的效果等价（旧下拉只取 active），数据却不丢
    # （与 `0037` 的 downgrade 同款做法）。
    op.execute(
        sa.text(
            "UPDATE prompt_templates SET status = 'disabled' "
            "WHERE task_type = 'incremental' AND name = :name"
        ).bindparams(name=SEMANTIC_TEMPLATE_NAME)
    )

    # ------------------------------------------------------------------
    # ② 删草稿列
    # ------------------------------------------------------------------
    op.drop_column("baseline_new_drafts", "module_name_source")

    # ------------------------------------------------------------------
    # ③ 还原 `context_text` 的注释
    # ------------------------------------------------------------------
    op.alter_column(
        "incremental_match_results",
        "context_text",
        existing_type=mysql.MEDIUMTEXT(),
        nullable=True,
        server_default=None,
        comment=(
            "新增类实体的原文上下文（JSON 信封：raw_lines + ai_status；"
            "仅 category=new 写，其余为空）"
        ),
    )

    # ------------------------------------------------------------------
    # ④ 删结果行两列
    # ------------------------------------------------------------------
    op.drop_column("incremental_match_results", "hit_line_index")
    op.drop_column("incremental_match_results", "hop_confidence")

    # ------------------------------------------------------------------
    # ⑤ 删新表
    # ------------------------------------------------------------------
    op.drop_table("incremental_match_candidates")

    # ------------------------------------------------------------------
    # ⑥ 唯一键回四列
    # ------------------------------------------------------------------
    #
    # ⚠️ **会删数据**（本期唯一的破坏性操作，与 `0034` 同款 precedent）：
    # 退回四列键后，同一分析同一实体名最多只能留 1 行 active + 1 行 archived。
    # 若库里已存在多条同名 archived 行（用户撤销过、又重跑过），
    # 还原会撞 1062 → **先删掉多余的 archived 行**（每组只留第一条）。
    #
    # **为什么删重复的 archived 行不丢事实**：同键多行本身没有信息量，
    # 归档行只回答「这一行曾经存在过」——留一条就够回答这个问题。
    op.execute(
        sa.text(
            "DELETE r1 FROM incremental_match_results r1 "
            "JOIN incremental_match_results r2 "
            "ON r1.analysis_id = r2.analysis_id "
            "AND r1.entity_type = r2.entity_type "
            "AND r1.entity_name = r2.entity_name "
            "AND r1.status = r2.status "
            "AND r1.id > r2.id "
            "WHERE r1.status = 'archived'"
        )
    )
    op.drop_index("uk_imatchresults_unique", table_name="incremental_match_results")
    op.create_index(
        "uk_imatchresults_unique",
        "incremental_match_results",
        ["analysis_id", "entity_type", "entity_name", "status"],
        unique=True,
    )
