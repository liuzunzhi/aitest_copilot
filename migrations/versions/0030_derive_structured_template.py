"""文档推导模板升级：输出契约加三个结构化字段（12.7-structured-description T151）

Revision ID: 0030
Revises: 0029
Create Date: 2026-11-30

把 `document_parse` 模板的输出契约从「只有 `name` + `description`」升级成
「`name` + `description` + 三个结构化字段」。

**为什么模板正文变了就要升 `version_no`**：

沿用 `0019_first_pass_template_baseline.py` 的口径——模板正文变了，
`version_no` +1。`baseline_derives.template_version` 是**快照**，
记录的是「这次推导当时用的什么」；版本号不升，管理员在系统设置里
看到的就是「模板还是第 1 版」，无法追溯到这次推导用的是新契约。

**为什么 `description` 保留在契约里**：

它是「补充说明」——界面元素 / 约束条件 / 预期结果塞不下的信息
（性能要求、兼容性、错误提示文案）放这里。让模型继续产出 `description`，
用户就有一处自由文本可写。

**为什么规定「没提到就留空字符串」**：

`_normalize_node` 的 `_clip` 规则是「strip → 空串转 `None` → 截断」，
空串会被自动转成 `NULL`，语义干净。让模型输出 `null` 也能被 `_clip`
处理，但输出契约里统一用「留空字符串」更好读——模型看到示例就知道
「这一项没提到就填空」。

**`OLD_SYSTEM_PROMPT` 必须与 `0020_baseline_derive.py:38-49` 一字不差**：

迁移用 `WHERE name = :name AND system_prompt = :old` **精确匹配**。
正文对不上就**静默不更新**——迁移照样「成功」，但模板没升级、
版本号没 +1，且没有任何报错。这是本期最隐蔽的一个坑，
所以迁移后必须**断言 `version_no` 变成了 2 且正文含新契约**。

**0029 与 0030 为什么分成两个迁移**：

沿用 `0026` / `0027` 的口径（「一个迁移只做一件事，两库往返时哪一步
出问题一目了然」）——0029 是**表结构**（DDL），0030 是**模板正文**（数据）。
混在一个迁移里，表结构成功但模板匹配失败时，状态会很难判断。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEMPLATE_NAME = "基线推导·文档结构抽取"

# ⚠️ 必须与 `0020_baseline_derive.py:38-49` **一字不差**——
# 迁移用 `system_prompt = :old` 精确匹配，对不上会静默不更新。
OLD_SYSTEM_PROMPT = (
    "[DERIVE_SYSTEM] 你是需求文档结构分析助手。\n"
    "从给定的章节正文中抽取「模块 → 功能 → 功能点」三层结构。\n"
    '只输出 JSON：{"modules":[{"name":"...","description":"...",'
    '"functions":[{"name":"...","description":"...",'
    '"feature_points":[{"name":"...","description":"..."}]}]}]}。\n'
    "规则：\n"
    "1. 只抽正文里明确写到的内容，不要臆造、不要补全常识；\n"
    "2. 章节是背景介绍、没有可抽取的功能时，输出 {\"modules\": []}；\n"
    "3. 名称用文档里的原词，不要改写；\n"
    "4. 不要输出 JSON 之外的任何内容。"
)

NEW_SYSTEM_PROMPT = (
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


def upgrade() -> None:
    """把模板正文升级为带三字段的输出契约，`version_no` +1。

    **`WHERE system_prompt = :old` 是精确匹配**——正文对不上就静默不更新。
    """
    op.execute(
        sa.text(
            "UPDATE prompt_templates "
            "SET system_prompt = :new, version_no = version_no + 1 "
            "WHERE name = :name AND system_prompt = :old"
        ).bindparams(new=NEW_SYSTEM_PROMPT, old=OLD_SYSTEM_PROMPT, name=TEMPLATE_NAME)
    )


def downgrade() -> None:
    """反向改回旧正文，`version_no` -1。"""
    op.execute(
        sa.text(
            "UPDATE prompt_templates "
            "SET system_prompt = :old, version_no = version_no - 1 "
            "WHERE name = :name AND system_prompt = :new"
        ).bindparams(new=NEW_SYSTEM_PROMPT, old=OLD_SYSTEM_PROMPT, name=TEMPLATE_NAME)
    )
