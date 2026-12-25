"""17 期 T284：推导模板 V4 + 匹配模板 V4（只改模板正文，零 DDL）

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-25

一条迁移吃两处**表里的数据**（`prompt_templates.system_prompt`），**零 DDL**：

| # | 模板 | 改什么 | `version_no` |
|---|---|---|---|
| ① | 「基线推导·文档结构抽取」 | 规则 5 / 7 / 10 **各追加一句**（V3 原句逐字保留）+ 新增规则 12（字段分工）/ 13（接口信息） | 3 → **4** |
| ② | 「增量分析·匹配助手·防呆」 | 追加【模块名用词约束】段（含 `target_module_name` 契约键 + 用词约束两条） | 3 → **4** |

**为什么必须是新增 0044 而不是手工改存量库**：模板正文是表里的数据——
只手工改存量库 → 新装库（`alembic upgrade head`）拿到的仍是旧正文（16 期教训）。

**为什么 `0043` 与 `0044` 拆两个迁移（R31）**：`0043` 只加列、`0044` 只改正文——
职责单一，失败面可定位。

**降级必须逐字还原到 V3**（`0042` 的两个 V3 常量）：
`0042` 自己的降级护栏按 V3 常量精确比对，差一个字 → 降级链断。
**两条断言独立写、互不合并**（匹配模板 == `0042` 的 `MATCH_SYSTEM_PROMPT_V3`；
推导模板 == `0042` 的 `DERIVE_SYSTEM_PROMPT_V3`）。

**迁移文件是历史快照，不许 import 别的迁移** → 本文件把 V3 正文**逐字抄了一份**；
`tests/migrations/test_0044_*.py` 钉住「本文件的 V3 == `0042` 的 V3 常量」这条防漂移钉子。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"
DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"

# ================================================================ 匹配模板：V3（逐字抄自 0042）

MATCH_SYSTEM_PROMPT_V1 = """[MATCH_SYSTEM] 你是测试基线匹配助手。给定一个新需求中的功能实体和候选基线功能列表，判断新需求修改/扩展/依赖于哪个现有功能。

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

EXTRACT_RULES_SECTION = """

【实体抽取口径】
以下几类行**不是功能实体**，不要输出成「## 新需求实体」里的一条：

- **图表标题行**（带编号的 表X / 图X / 插图X / 示意图X / 流程图X / 代码块X / 清单X，如「表6 CB-02接口变更」「图3 回收站流程」「插图5」「清单2 接口列表」）——它描述的是文档结构，不是需求；
- **图注**（紧邻图片占位符的短说明，如「图1 系统架构」「系统架构图」「回收站流程」）——它描述的是示意图，不是功能需求；示意图里的业务动作请从正文段落里抽取；
- **表格分隔行**（如「|---|---|」「---」）——纯排版符号；
- **表头行**（如「接口名 | 方法 | 变更类型 | 说明」）——列名不是功能；表格行请拆出**业务功能名与用途**，不要把整行（含竖线与列名）当作实体名；
- **代码块说明行**（如「示例：」「如下代码：」「代码块3」）——它是示例的前言；示例代码里的接口 / 参数若对应真实功能，请抽成功能实体（接口名 + 用途），而不是抽示例引言；
- **引言过渡句**（如「接口变更如下：」「清单如下：」）——它只是引出下面要列的内容。

【后端清洗规则码】
后端另有确定性正则兜底，下面每个规则码对应一类会被清洗的行；命中这些行时模型同样不该产出实体，两边口径必须一致：
- CAPTION_NUMBERED：带编号的图表 / 代码块 / 清单标题行（表X / 图X / 插图X / 示意图X / 流程图X / 代码块X / 清单X）；
- CAPTION_NEAR_IMAGE：紧邻图片占位符的图注；
- CODE_BLOCK_LEAD：代码块说明行（示例 / 如下代码 / 代码块开头）；
- TABLE_SEPARATOR：表格分隔行；
- TABLE_HEADER：表头行（每格都很短的列名行）；
- LIST_INTRO：列表引导语 / 引言过渡句。"""

MATCH_SYSTEM_PROMPT_V2 = MATCH_SYSTEM_PROMPT_V1 + EXTRACT_RULES_SECTION

OUTPUT_CONTRACT_SECTION = """

【输出契约补充】
上面「输出格式」的 JSON 里**必须再加这两个键**（连同已有的 5 个键一起输出）：
{
  "matched_target_id": 12345,
  "matched_target_type": "function"
}
- matched_target_id：匹配到的基线功能 id，**必须从候选清单里选 id**（该列表每条前面的「[功能 #12345]」里的编号就是 id），不许自己编 id；
- matched_target_type：与上面这个 id 对应的类型，取值只有 "function"（功能）或 "feature_point"（功能点）——与候选清单里「[功能 #…]」「[功能点 #…]」的标签一致；
- 判 modify / depend 时**必须给出这两个键**（它们指明命中的是哪一条基线）；**给不出就判 null**（match 填 "null"，两个键都填 null）；
- 判 null（新增）时，这两个键也都填 null。"""

ENTITY_SHORT_NAME_SECTION = """

【实体抽取口径】
- 需求实体是功能名，不是段落正文。
- 「小标题。正文」结构的段落（如「登录失败。同一账号连续失败5次锁定15分钟…」），
  实体名只取第一个中文句号前的小标题（「登录失败」）。
- 表格数据行的实体名取首列（如 /login、/qrlogin/status）。
- 「变更前」「变更后」等文档结构标记不是功能名。
- 抽不出短名时保留原名并标记「未收敛」，不得臆造名字。"""

MATCH_SYSTEM_PROMPT_V3 = (
    MATCH_SYSTEM_PROMPT_V2 + OUTPUT_CONTRACT_SECTION + ENTITY_SHORT_NAME_SECTION
)

# ================================================================ 匹配模板：V4（追加）

# 【模块名用词约束】段（17-15）：补 `target_module_name` 契约键（与 `OUTPUT_REQUIREMENT`
# 的填法逐字同构）+ 用词约束两条（优先复用基线已有模块名 / 必须用需求文档原词）。
MODULE_NAMING_SECTION = """

【模块名用词约束】
输出契约里**必须再有** `target_module_name` 这个键：
{
  "target_module_name": "该实体所属模块名（仅 match 为 null 时有意义）"
}
**target_module_name 的填法**：
- 判 modify / depend：填该实体**已匹配到**的基线功能所属模块名；填不出来就填 null。
- 判 null（新增）：填这个新实体**应该归属**的模块名。
  **基线里根本没有对应模块时，必须填 null**——
  不许硬凑一个不相干的旧模块（那会让新增实体挂错地方）。
  填 null 时后端会把「所属模块」留空，交给用户人工填写。
**模块名用词约束（两条）**：
1. **优先复用基线已有模块名**——能用已有模块名就用已有；
2. **必须用需求文档原词**——**不得近义改写**（原文写「分享」不得写「共享」）。"""

MATCH_SYSTEM_PROMPT_V4 = MATCH_SYSTEM_PROMPT_V3 + MODULE_NAMING_SECTION

# ================================================================ 推导模板：V3（逐字抄自 0042）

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

# ================================================================ 推导模板：V4（规则 5 / 7 / 10 追加句 + 规则 12 / 13）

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

# 新增规则 12（字段分工）/ 13（接口信息 + 接口不独立成功能），编号接在 V3 的 11 之后。
# 规则 13 的 `api_info` 格式：四段（接口路径 / 请求方式 / 请求数据 / 返回数据）各占一行、
# 用换行分隔、不用分号、不带编号（评审 S-1：复用 `parseStructuredPoints` 换行拆点，零前端改动）。
DERIVE_FIELD_SPLIT_SECTION = """

【字段分工与接口信息】
12. 【字段分工】`function_desc` 填**业务概述**（这个功能是干什么的）、**操作方式**（怎么用：点击 / 拖动 / 输入）、**价值说明**（为什么要有）；`description` **只填装不下的额外信息**，**不得**当兜底；`constraints` 只填**业务规则与限制**（仅支持手机号、密码长度不少于 8 位、连续失败 5 次锁 15 分钟、上传大小上限等），**不塞接口信息**；`ui_elements` 只填控件名；`expected_results` 只填操作后的结果与跳转。
13. 【接口信息】`api_info` 填**接口路径 / 请求方式 / 请求数据 / 返回数据**四段（没有接口就留空字符串）；**四段各占一行、用换行分隔**（形如 `接口路径：/login` ↵ `请求方式：POST` ↵ `请求数据：username、pwd` ↵ `返回数据：cookie、username、dirlist`），**不要用分号连成一行，也不要加编号**；**接口本身不独立成功能**——接口路径与出入参归入它所实现的**业务功能**的 `api_info`；接口章节开头的概述句（如「提供文件的新建、移动、删除、上传、下载和搜索接口」）**不是模块名**，不要拿它当模块。"""

DERIVE_SYSTEM_PROMPT_V4 = DERIVE_RULES_5_7_10_APPENDED + DERIVE_FIELD_SPLIT_SECTION


# ================================================================ 纯函数（不碰库）
def compute_match_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """匹配模板升版：V3 → V4（`version_no` 3 → 4）。

    - 已是 V4 且版本号 4 → **幂等**原样返回；
    - 正文既不是 V3 也不是 V4（被人手工改过）→ **拒绝改写**。
    """
    if current_prompt == MATCH_SYSTEM_PROMPT_V4:
        if int(current_version) != 4:
            raise RuntimeError(
                f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的正文已是 V4，但 version_no 是 "
                f"{current_version}，不是 4 —— 迁移链上的版本对不上，拒绝升版。"
            )
        return 4, MATCH_SYSTEM_PROMPT_V4
    if current_prompt != MATCH_SYSTEM_PROMPT_V3:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的正文既不是 V3 也不是 V4 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
        )
    if int(current_version) != 3:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 3 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 4, MATCH_SYSTEM_PROMPT_V4


def compute_match_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """匹配模板降级：V4 → V3（`version_no` 4 → 3，**逐字还原到 `0042` 的 V3 常量**）。"""
    if int(current_version) != 4:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 4 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
        )
    if current_prompt != MATCH_SYSTEM_PROMPT_V4:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的正文不是 V4 —— "
            "它被人手工改过。拒绝用 V3 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 3, MATCH_SYSTEM_PROMPT_V3


def compute_derive_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """推导模板升版：V3 → V4（`version_no` 3 → 4）。"""
    if current_prompt == DERIVE_SYSTEM_PROMPT_V4:
        if int(current_version) != 4:
            raise RuntimeError(
                f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文已是 V4，但 version_no 是 "
                f"{current_version}，不是 4 —— 迁移链上的版本对不上，拒绝升版。"
            )
        return 4, DERIVE_SYSTEM_PROMPT_V4
    if current_prompt != DERIVE_SYSTEM_PROMPT_V3:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文既不是 V3 也不是 V4 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
        )
    if int(current_version) != 3:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 3 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 4, DERIVE_SYSTEM_PROMPT_V4


def compute_derive_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """推导模板降级：V4 → V3（**逐字还原到 `0042` 的 V3 常量**）。"""
    if int(current_version) != 4:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 4 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
        )
    if current_prompt != DERIVE_SYSTEM_PROMPT_V4:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文不是 V4 —— "
            "它被人手工改过。拒绝用 V3 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 3, DERIVE_SYSTEM_PROMPT_V3


# ================================================================ 读写模板（照 0042 的同款做法）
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
    """把两个模板各升到 V4，并**断言**确实升了（先算后写）。"""
    bind = op.get_bind()

    # ---------------------------------------------------------------- 先算（不写）
    match_version, match_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    new_match_version, new_match_prompt = compute_match_upgrade(
        match_version, match_prompt
    )
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    new_derive_version, new_derive_prompt = compute_derive_upgrade(
        derive_version, derive_prompt
    )

    # ---------------------------------------------------------------- 再写
    _write_template(bind, MATCH_TEMPLATE_NAME, new_match_version, new_match_prompt)
    _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # ---------------------------------------------------------------- 断言
    after_version, after_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    assert after_version == 4, (
        f"匹配模板升版后 version_no 是 {after_version}，不是 4 —— 更新没生效"
    )
    assert after_prompt == MATCH_SYSTEM_PROMPT_V4, (
        "匹配模板升版后正文与 V4 不一致 —— 更新没生效"
    )
    assert after_prompt.startswith("[MATCH_SYSTEM]"), (
        "匹配模板升版后前缀不是 `[MATCH_SYSTEM]` —— Mock 分流会失效"
    )

    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    assert after_version == 4, (
        f"推导模板升版后 version_no 是 {after_version}，不是 4 —— 更新没生效"
    )
    assert after_prompt == DERIVE_SYSTEM_PROMPT_V4, (
        "推导模板升版后正文与 V4 不一致 —— 更新没生效"
    )
    assert after_prompt.startswith("[DERIVE_SYSTEM]"), (
        "推导模板升版后前缀不是 `[DERIVE_SYSTEM]` —— Mock 分流会失效"
    )


def downgrade() -> None:
    """把两个模板各降回 V3（**两条独立断言**；先算后写）。"""
    bind = op.get_bind()

    # ---------------------------------------------------------------- 先算（不写）
    match_version, match_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    new_match_version, new_match_prompt = compute_match_downgrade(
        match_version, match_prompt
    )
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    new_derive_version, new_derive_prompt = compute_derive_downgrade(
        derive_version, derive_prompt
    )

    # ---------------------------------------------------------------- 再写
    _write_template(bind, MATCH_TEMPLATE_NAME, new_match_version, new_match_prompt)
    _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # ---------------------------------------------------------------- 两条独立断言
    match_after_version, match_after_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    assert match_after_version == 3, (
        f"匹配模板降级后 version_no 是 {match_after_version}，不是 3 —— 还原没生效"
    )
    assert match_after_prompt == MATCH_SYSTEM_PROMPT_V3, (
        "匹配模板降级后正文与 `0042` 的 V3 常量不一致 —— 还原没生效"
    )

    derive_after_version, derive_after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    assert derive_after_version == 3, (
        f"推导模板降级后 version_no 是 {derive_after_version}，不是 3 —— 还原没生效"
    )
    assert derive_after_prompt == DERIVE_SYSTEM_PROMPT_V3, (
        "推导模板降级后正文与 `0042` 的 V3 常量不一致 —— 还原没生效"
    )
