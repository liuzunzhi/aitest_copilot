"""19 期 T309：字段级来源表 `baseline_field_provenance` + `baseline_derives.call_count` + 推导模板 V6

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-31

一条迁移吃三组（spec §4.1，T309 一次性完成；**T317 不再改模板**）：

| # | 改什么 | 说明 |
|---|---|---|
| ① | 建表 `baseline_field_provenance` | 字段级来源：每次字段写入的文本片段与来源；**不加外键、不加软删列、不绑 `revision_id`** |
| ② | `baseline_derives` 加 `call_count` 列 | `INT UNSIGNED NOT NULL DEFAULT 0`：一次推导的模型调用总数（阶段 1 章数 + 阶段 2 归并 1 次）；**存量不回填**（默认 0） |
| ③ | 推导模板 V5 → V6 | **只追加两处**：规则 13 追加「中文业务名接口功能不得独立成功能」+ 追加【空模块禁止】段；V5 原句逐字保留 |

**为什么 `ck_bfp_field` 含 `'description'`**：D15-2「合并到已有点」要把草稿的
`description` 写到旧功能点上并留 provenance（2026-12-30 用户已确认）——
方案稿 §4.1 原列四字段，落地增补 `'description'`。

**降级护栏（铁律五：升/降口径不同用两个常量）**：
- 迁移文件是历史快照，不许 import 别的迁移 → 本文件**逐字抄了一份 V5 正文链路**
  （`test_0046_*.py` 钉住「本文件的 V5 == `0045` 的 V5 常量」这条防漂移钉子）；
- `downgrade` 精确还原 **V5** 正文并 `version_no = 5`（不是 V4 —— 只退本迁移的改动）。

**downgrade 顺序**：模板还原 → 删 `call_count` 列 → 删表（严格反序）。
MySQL DDL 非事务：中途失败库会停在半成品状态，所以 upgrade 也按
① 建表 → ② 加列 → ③ 改模板（模板最后：前面失败时模板还没动，重跑安全）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PROVENANCE_TABLE = "baseline_field_provenance"
PROVENANCE_TABLE_COMMENT = "基线字段级来源：每次字段写入的文本片段与来源"

DERIVES_TABLE = "baseline_derives"
CALL_COUNT_COMMENT = "一次推导的模型调用总数（阶段1 章数 + 阶段2 归并 1 次）"

DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"

TABLE_OPTS = {
    "mysql_default_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
    "mysql_engine": "InnoDB",
    "mysql_comment": PROVENANCE_TABLE_COMMENT,
}


# ================================================================ 推导模板：V5（逐字抄自 0045）

DERIVE_SYSTEM_PROMPT_V2 = (
    "[DERIVE_SYSTEM] 你是需求文档结构分析助手。\n"
    "从给定的章节正文中抽取「模块 → 功能 → 功能点」三层结构。\n"
    '只输出 JSON：{"modules":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"functions":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"feature_points":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"..."}]}]}]}。\n'
    "规则：\n"
    "1. 只抽正文里明确写到的内容，不要臆造、不要补全常识；\n"
    "2. 章节是背景介绍、没有可抽取的功能时，输出 {\"modules\": []}；\n"
    "3. 名称用文档里的原词，不要改写；\n"
    "4. ui_elements 填界面上的具体控件（输入框、按钮、列表、图标等）；\n"
    "5. constraints 填限制条件（仅支持什么、有哪些限制）；\n"
    "6. expected_results 填操作后的预期结果；\n"
    "7. description 填上面三项都装不下的补充信息（如性能要求、兼容性）；\n"
    "8. 正文里没提到的某一项就留空字符串，不要臆造；\n"
    "9. 不要输出 JSON 之外的任何内容。"
)

DERIVE_NAMING_SECTION = """

【命名口径】
- 模块名与功能名用**业务概念名**，不要照抄章节标题：「登录功能模块」「登录功能界面」都叫「登录」，章节号（3.7）、序号、以及「本章」「以上功能」这类结构词都不属于名字；
- 同一个业务概念只用一个名字：不同章节描述同一件事时名字保持一致，与已有基线结构里的同名模块 / 功能也保持一致；
- 名字末尾的「功能模块 / 功能界面 / 功能 / 模块 / 界面 / 页面 / 系统 / 管理 / 平台」这类类型后缀不要带进名字里；拿不准就保留原词，不要臆造；
- 模块按**业务归属**归集，不按章节切分：同一个业务域、同一个界面容器下的功能归集到同一个模块，跨章节描述同一界面 / 同一业务域时合并到同一个模块；
- **优先以界面容器作为模块**：同一业务域（如登录）不拆成多个平行模块；语义完全重复的功能只保留一条，不重复输出；
- 规则 3 的「用文档里的原词」指的是业务概念本身的原词，不是章节标题里的编号与结构描述。"""

DERIVE_ADMIN_RULES_SECTION = """

【模块归属规则】
10. 【结果区分】某内容是某个操作完成之后跳转、解锁的后续能力时（例如登录成功后进入文件上传界面），该能力本身不归属登录模块；登录功能的 expected_results 填写「登录成功，跳转至对应页面」，该后续能力单独归属于它自己的模块。
11. 找回密码、验证码校验、扫码登录这类同一界面内的附属能力，统一放在该界面所属模块下作为子功能，不升格为独立模块。"""

DERIVE_SYSTEM_PROMPT_V3 = (
    DERIVE_SYSTEM_PROMPT_V2 + DERIVE_NAMING_SECTION + DERIVE_ADMIN_RULES_SECTION
)

# 规则 5 / 7 / 10 的**原句**（逐字取自 V3，不许改写）与**追加句**（R34：追加不是改写）。
DERIVE_RULE_UI_ELEMENTS_ORIGINAL = (
    "4. ui_elements 填界面上的具体控件（输入框、按钮、列表、图标等）；"
)
DERIVE_RULE_UI_ELEMENTS_APPEND = (
    "`function_desc` 里不要复述控件名——控件名只写在这里。"
)
DERIVE_RULE_DESCRIPTION_ORIGINAL = (
    "7. description 填上面三项都装不下的补充信息（如性能要求、兼容性）；"
)
DERIVE_RULE_DESCRIPTION_APPEND = (
    "**`description` 不是兜底**——业务概述与操作方式写 `function_desc`；"
    "规则与限制写 `constraints`；接口路径与请求 / 返回数据写 `api_info`；"
    "操作后的结果与跳转写 `expected_results`；"
    "只有上面五项都装不下的额外信息（性能 / 兼容性 / 部署注意）才写 `description`。"
)
DERIVE_RULE_RESULT_ORIGINAL = (
    "10. 【结果区分】某内容是某个操作完成之后跳转、解锁的后续能力时"
    "（例如登录成功后进入文件上传界面），该能力本身不归属登录模块；"
    "登录功能的 expected_results 填写「登录成功，跳转至对应页面」，"
    "该后续能力单独归属于它自己的模块。"
)
DERIVE_RULE_RESULT_APPEND = (
    "判断依据是**上下文里能看到上游操作**——本次每章都会给出【相邻章标题】与"
    "【已产出模块名】两段，请据此判断是哪个操作的后续能力。"
    "**若上下文仍不足以判断**，把该能力按上面的规则填进上游功能的 expected_results，"
    "**不要另起一个功能**。"
)


def _append_after(text: str, original: str, append: str) -> str:
    """在 `original` 之后追加 `append`（原句逐字保留；锚点必须恰好出现一次）。"""
    count = text.count(original)
    if count != 1:
        raise RuntimeError(
            f"V3 正文里锚点出现 {count} 次（应为 1 次），拒绝静默拼接：{original[:30]}…"
        )
    return text.replace(original, original + append, 1)


DERIVE_RULES_5_7_10_APPENDED = _append_after(
    _append_after(
        _append_after(
            DERIVE_SYSTEM_PROMPT_V3,
            DERIVE_RULE_UI_ELEMENTS_ORIGINAL,
            DERIVE_RULE_UI_ELEMENTS_APPEND,
        ),
        DERIVE_RULE_DESCRIPTION_ORIGINAL,
        DERIVE_RULE_DESCRIPTION_APPEND,
    ),
    DERIVE_RULE_RESULT_ORIGINAL,
    DERIVE_RULE_RESULT_APPEND,
)

DERIVE_FIELD_SPLIT_SECTION = """

【字段分工与接口信息】
12. 【字段分工】`function_desc` 填**业务概述**（这个功能是干什么的）、**操作方式**（怎么用：点击 / 拖动 / 输入）、**价值说明**（为什么要有）；`description` **只填装不下的额外信息**，**不得**当兜底；`constraints` 只填**业务规则与限制**（仅支持手机号、密码长度不少于 8 位、连续失败 5 次锁 15 分钟、上传大小上限等），**不塞接口信息**；`ui_elements` 只填控件名；`expected_results` 只填操作后的结果与跳转。
13. 【接口信息】`api_info` 填**接口路径 / 请求方式 / 请求数据 / 返回数据**四段（没有接口就留空字符串）；**四段各占一行、用换行分隔**（形如 `接口路径：/login` ↵ `请求方式：POST` ↵ `请求数据：username、pwd` ↵ `返回数据：cookie、username、dirlist`），**不要用分号连成一行，也不要加编号**；**接口本身不独立成功能**——接口路径与出入参归入它所实现的**业务功能**的 `api_info`；接口章节开头的概述句（如「提供文件的新建、移动、删除、上传、下载和搜索接口」）**不是模块名**，不要拿它当模块。"""

DERIVE_SYSTEM_PROMPT_V4 = DERIVE_RULES_5_7_10_APPENDED + DERIVE_FIELD_SPLIT_SECTION

# V4 正文里的输出 JSON 示例（逐字取自 DERIVE_SYSTEM_PROMPT_V2；全篇恰好出现 1 次）。
V4_OUTPUT_EXAMPLE = (
    '{"modules":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"functions":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"feature_points":[{"name":"...","description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"..."}]}]}]}'
)

# V5 输出 JSON 示例：三层对象都补 `function_desc` / `api_info` 两键（其余逐字不变）。
V5_OUTPUT_EXAMPLE = (
    '{"modules":[{"name":"...","function_desc":"...","api_info":"...",'
    '"description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"functions":[{"name":"...","function_desc":"...","api_info":"...",'
    '"description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"...",'
    '"feature_points":[{"name":"...","function_desc":"...","api_info":"...",'
    '"description":"...",'
    '"ui_elements":"...","constraints":"...","expected_results":"..."}]}]}]}'
)


def _build_v5(v4_prompt: str) -> str:
    """只替换输出 JSON 示例（锚点必须恰好出现一次，拒绝静默拼接）。"""
    count = v4_prompt.count(V4_OUTPUT_EXAMPLE)
    if count != 1:
        raise RuntimeError(
            f"V4 正文里输出 JSON 示例锚点出现 {count} 次（应为 1 次），拒绝静默拼接。"
        )
    return v4_prompt.replace(V4_OUTPUT_EXAMPLE, V5_OUTPUT_EXAMPLE, 1)


DERIVE_SYSTEM_PROMPT_V5 = _build_v5(DERIVE_SYSTEM_PROMPT_V4)


# ================================================================ 推导模板：V6（只追加两处）

# 规则 13 的 V5 原句末尾锚点（逐字取自 V5；全篇恰好出现 1 次）。
DERIVE_RULE13_TAIL_ANCHOR = "**不是模块名**，不要拿它当模块。"

# V6 追加 ①：规则 13 追加句（**追加不是改写**，V5 原句一字不动）。
DERIVE_RULE13_APPEND = (
    "**接口章抽出的功能，即使名称写成中文业务名（上传文件 / 移动文件 / 搜索文件），"
    "其接口信息也必须并入对应业务功能，不得独立成功能**"
)

# V6 追加 ②：独立一段【空模块禁止】（追加在正文末尾）。
DERIVE_EMPTY_MODULE_SECTION = (
    "\n\n【空模块禁止】同一业务域只保留一个模块名；"
    "某模块下若最终没有任何功能，不要输出该模块。"
)


def _build_v6(v5_prompt: str) -> str:
    """V5 → V6：只在规则 13 末尾追加一句 + 末尾追加【空模块禁止】段。"""
    count = v5_prompt.count(DERIVE_RULE13_TAIL_ANCHOR)
    if count != 1:
        raise RuntimeError(
            f"V5 正文里规则 13 尾锚点出现 {count} 次（应为 1 次），拒绝静默拼接："
            f"{DERIVE_RULE13_TAIL_ANCHOR[:30]}…"
        )
    appended = v5_prompt.replace(
        DERIVE_RULE13_TAIL_ANCHOR,
        DERIVE_RULE13_TAIL_ANCHOR + DERIVE_RULE13_APPEND,
        1,
    )
    return appended + DERIVE_EMPTY_MODULE_SECTION


DERIVE_SYSTEM_PROMPT_V6 = _build_v6(DERIVE_SYSTEM_PROMPT_V5)


# ================================================================ 纯函数（不碰库）
def compute_derive_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """推导模板升版：V5 → V6（`version_no` 5 → 6）。

    - 已是 V6 且版本号 6 → **幂等**原样返回；
    - 正文既不是 V5 也不是 V6（被人手工改过）→ **拒绝改写**。
    """
    if current_prompt == DERIVE_SYSTEM_PROMPT_V6:
        if int(current_version) != 6:
            raise RuntimeError(
                f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文已是 V6，但 version_no 是 "
                f"{current_version}，不是 6 —— 迁移链上的版本对不上，拒绝升版。"
            )
        return 6, DERIVE_SYSTEM_PROMPT_V6
    if current_prompt != DERIVE_SYSTEM_PROMPT_V5:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文既不是 V5 也不是 V6 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
        )
    if int(current_version) != 5:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 5 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 6, DERIVE_SYSTEM_PROMPT_V6


def compute_derive_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """推导模板降级：V6 → V5（`version_no` 6 → 5，**逐字还原 `0045` 的 V5 常量**）。"""
    if int(current_version) != 6:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 6 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
        )
    if current_prompt != DERIVE_SYSTEM_PROMPT_V6:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文不是 V6 —— "
            "它被人手工改过。拒绝用 V5 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 5, DERIVE_SYSTEM_PROMPT_V5


# ================================================================ 读写模板（照 0045 的同款做法）
def _read_template(bind, name: str) -> tuple[int, str]:
    """读模板当前的 `(version_no, system_prompt)`（找不到就报错）。"""
    row = bind.execute(
        sa.text(
            "SELECT version_no, system_prompt FROM prompt_templates WHERE name = :name"
        ),
        {"name": name},
    ).first()
    if row is None:
        raise RuntimeError(
            f"找不到模板 {name!r} —— 0020 / 0037 应已播种该模板，模板缺失说明迁移链不完整。"
        )
    return int(row[0]), str(row[1])


def _write_template(bind, name: str, version_no: int, prompt: str) -> None:
    """写回模板的 `(version_no, system_prompt)`（绑定参数：正文含大量引号 / 换行）。"""
    op.execute(
        sa.text(
            "UPDATE prompt_templates "
            "SET system_prompt = :prompt, version_no = :version_no "
            "WHERE name = :name"
        ).bindparams(
            prompt=prompt,
            version_no=version_no,
            name=name,
        )
    )


# ================================================================ ① 建表
def _create_provenance_table() -> None:
    """建 `baseline_field_provenance`（逐列中文 COMMENT；无外键 / 无软删 / 不绑 revision）。"""
    op.create_table(
        PROVENANCE_TABLE,
        sa.Column(
            "id",
            mysql.BIGINT(unsigned=True),
            autoincrement=True,
            nullable=False,
            comment="主键",
        ),
        sa.Column(
            "project_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="所属项目",
        ),
        sa.Column(
            "target_type",
            sa.String(length=16),
            nullable=False,
            comment="目标实体类型 function/feature_point",
        ),
        sa.Column(
            "target_id",
            mysql.BIGINT(unsigned=True),
            nullable=False,
            comment="目标实体主键",
        ),
        sa.Column(
            "field_name",
            sa.String(length=32),
            nullable=False,
            comment="被写入字段",
        ),
        sa.Column(
            "content_fragment",
            sa.String(length=500),
            nullable=False,
            comment="本次实际写入的文本片段（截断后）",
        ),
        sa.Column(
            "source_type",
            sa.String(length=32),
            nullable=False,
            comment="来源类型 incremental_writeback/derive/manual",
        ),
        sa.Column(
            "source_document_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="来源文档",
        ),
        sa.Column(
            "source_document_version_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="来源文档版本",
        ),
        sa.Column(
            "source_analysis_id",
            mysql.BIGINT(unsigned=True),
            nullable=True,
            comment="来源增量分析批次（回写填）",
        ),
        sa.Column(
            "written_at",
            mysql.DATETIME(fsp=3),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP(3)"),
            comment="写入时间",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "target_type IN ('function','feature_point')",
            name="ck_bfp_target_type",
        ),
        sa.CheckConstraint(
            "field_name IN "
            "('constraints','expected_results','function_desc','api_info','description')",
            name="ck_bfp_field",
        ),
        sa.CheckConstraint(
            "source_type IN ('derive','incremental_writeback','manual')",
            name="ck_bfp_source_type",
        ),
        **TABLE_OPTS,
    )
    op.create_index(
        "idx_bfp_target",
        PROVENANCE_TABLE,
        ["project_id", "target_type", "target_id"],
    )
    op.create_index(
        "idx_bfp_analysis",
        PROVENANCE_TABLE,
        ["source_analysis_id"],
    )


def upgrade() -> None:
    """三组：① 建表 → ② 加列 → ③ 模板 V5→V6（模板最后改，前面失败时模板未动）。"""
    # ---------------------------------------------------------------- ① 新表
    _create_provenance_table()

    # ---------------------------------------------------------------- ② call_count 列
    op.add_column(
        DERIVES_TABLE,
        sa.Column(
            "call_count",
            mysql.INTEGER(unsigned=True),
            nullable=False,
            server_default=sa.text("0"),
            comment=CALL_COUNT_COMMENT,
        ),
    )

    # ---------------------------------------------------------------- ③ 模板 V5 → V6
    bind = op.get_bind()

    # 先算（不写）
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    new_derive_version, new_derive_prompt = compute_derive_upgrade(
        derive_version, derive_prompt
    )

    # 再写
    _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # 断言
    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    assert after_version == 6, (
        f"推导模板升版后 version_no 是 {after_version}，不是 6 —— 更新没生效"
    )
    assert after_prompt == DERIVE_SYSTEM_PROMPT_V6, (
        "推导模板升版后正文与 V6 不一致 —— 更新没生效"
    )
    assert after_prompt.startswith("[DERIVE_SYSTEM]"), (
        "推导模板升版后前缀不是 `[DERIVE_SYSTEM]` —— Mock 分流会失效"
    )


def downgrade() -> None:
    """严格反序：模板 V6→V5（逐字还原 V5）→ 删 `call_count` 列 → 删表。"""
    # ---------------------------------------------------------------- ③ 模板 V6 → V5
    bind = op.get_bind()

    # 先算（不写）
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    new_derive_version, new_derive_prompt = compute_derive_downgrade(
        derive_version, derive_prompt
    )

    # 再写
    _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # 断言
    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    assert after_version == 5, (
        f"推导模板降级后 version_no 是 {after_version}，不是 5 —— 还原没生效"
    )
    assert after_prompt == DERIVE_SYSTEM_PROMPT_V5, (
        "推导模板降级后正文与 `0045` 的 V5 常量不一致 —— 还原没生效"
    )

    # ---------------------------------------------------------------- ② 删 call_count 列
    op.drop_column(DERIVES_TABLE, "call_count")

    # ---------------------------------------------------------------- ① 删表
    op.drop_table(PROVENANCE_TABLE)
