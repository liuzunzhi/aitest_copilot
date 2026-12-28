"""18 期 T297：推导模板 V5（只改输出 JSON 示例补两键，零 DDL）

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-28

只改**一个模板正文**（`prompt_templates.system_prompt`），**零 DDL**：

| 模板 | 改什么 | `version_no` |
|---|---|---|
| 「基线推导·文档结构抽取」 | 输出 JSON 示例补 `function_desc` / `api_info` 两键（三层示例均补）；V4 规则 1~13 原句逐字保留 | 4 → **5** |

**为什么必须是新增 0045 而不是手工改存量库**：模板正文是表里的数据——
只手工改存量库 → 新装库（`alembic upgrade head`）拿到的仍是旧正文（16 期教训）。

**降级必须逐字还原 V4**（`0044` 的 `DERIVE_SYSTEM_PROMPT_V4`）：
`0044` 自己的降级护栏按 V3 常量精确比对，差一个字 → 降级链断。

**迁移文件是历史快照，不许 import 别的迁移** → 本文件把 V4 正文相关常量
**逐字抄了一份**；`tests/migrations/test_0045_*.py` 钉住「本文件的 V4 == `0044`
的 V4 常量」这条防漂移钉子。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"

# ================================================================ 推导模板：V4（逐字抄自 0044）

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


# ================================================================ 推导模板：V5（只改输出 JSON 示例）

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


# ================================================================ 纯函数（不碰库）
def compute_derive_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """推导模板升版：V4 → V5（`version_no` 4 → 5）。

    - 已是 V5 且版本号 5 → **幂等**原样返回；
    - 正文既不是 V4 也不是 V5（被人手工改过）→ **拒绝改写**。
    """
    if current_prompt == DERIVE_SYSTEM_PROMPT_V5:
        if int(current_version) != 5:
            raise RuntimeError(
                f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文已是 V5，但 version_no 是 "
                f"{current_version}，不是 5 —— 迁移链上的版本对不上，拒绝升版。"
            )
        return 5, DERIVE_SYSTEM_PROMPT_V5
    if current_prompt != DERIVE_SYSTEM_PROMPT_V4:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文既不是 V4 也不是 V5 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
        )
    if int(current_version) != 4:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 4 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 5, DERIVE_SYSTEM_PROMPT_V5


def compute_derive_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """推导模板降级：V5 → V4（`version_no` 5 → 4，**逐字还原 `0044` 的 V4 常量**）。"""
    if int(current_version) != 5:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 5 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
        )
    if current_prompt != DERIVE_SYSTEM_PROMPT_V5:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文不是 V5 —— "
            "它被人手工改过。拒绝用 V4 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 4, DERIVE_SYSTEM_PROMPT_V4


# ================================================================ 读写模板（照 0044 的同款做法）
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


def upgrade() -> None:
    """把推导模板升到 V5，并**断言**确实升了（先算后写；匹配模板不动）。"""
    bind = op.get_bind()

    # ---------------------------------------------------------------- 先算（不写）
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    new_derive_version, new_derive_prompt = compute_derive_upgrade(
        derive_version, derive_prompt
    )

    # ---------------------------------------------------------------- 再写
    _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # ---------------------------------------------------------------- 断言
    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    assert after_version == 5, (
        f"推导模板升版后 version_no 是 {after_version}，不是 5 —— 更新没生效"
    )
    assert after_prompt == DERIVE_SYSTEM_PROMPT_V5, (
        "推导模板升版后正文与 V5 不一致 —— 更新没生效"
    )
    assert after_prompt.startswith("[DERIVE_SYSTEM]"), (
        "推导模板升版后前缀不是 `[DERIVE_SYSTEM]` —— Mock 分流会失效"
    )


def downgrade() -> None:
    """把推导模板降回 V4（**逐字还原 `0044` 的 V4 常量**；先算后写）。"""
    bind = op.get_bind()

    # ---------------------------------------------------------------- 先算（不写）
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    new_derive_version, new_derive_prompt = compute_derive_downgrade(
        derive_version, derive_prompt
    )

    # ---------------------------------------------------------------- 再写
    _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # ---------------------------------------------------------------- 断言
    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    assert after_version == 4, (
        f"推导模板降级后 version_no 是 {after_version}，不是 4 —— 还原没生效"
    )
    assert after_prompt == DERIVE_SYSTEM_PROMPT_V4, (
        "推导模板降级后正文与 `0044` 的 V4 常量不一致 —— 还原没生效"
    )
