"""匹配模板 Prompt 升版：追加【实体抽取口径】段（15.5 期 T255 · 迁移 0040）

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-16

把匹配模板 `增量分析·匹配助手·防呆` 的 `system_prompt` 从 **V1 升到 V2**，
并在 `version_no` 上体现（**1 → 2**）。

**为什么改 Prompt 必须走迁移**

模板正文存在 `prompt_templates` 表里（0037 播种，`version_no=1`）。
「改文案不用发版」是这套模板机制的好处，但反过来——
**改文案就是改数据**，必须走迁移，否则：
① 别人的库里还是旧文案（本地改了、线上没改）；
② `incremental_analyses.template_version` 是**快照**，记录「这次用了第几版」，
版本号不升，管理员在系统设置里看到的仍是「第 1 版」，无法追溯。

**V2 加了什么**

追加【实体抽取口径】段 + 【后端清洗规则码】段：
- 前者是**前置口径**（让模型主动不产出标题 / 图注 / 表头 / 代码块说明行）；
- 后者是**确定性兜底的口径镜像**（后端 `classify_noise` 有 6 条规则，
  Prompt 里逐条列出**规则码**，两边必须一一对应）。

**双防线互补（spec §3.6）**

| 防线 | 位置 | 漏了会怎样 |
|---|---|---|
| 前置口径 | 本段（Prompt） | 模型不听话 → 垃圾进库 |
| 确定性兜底 | `classify_noise` 正则 | 规则没覆盖 → 由 Prompt 兜住 |

**任何一条都不许单独承担**。所以本段与 `NOISE_RULE_CODES`
（`app/incremental/match_context.py`）的对应关系由
`tests/incremental/test_match_prompt_alignment.py`（AC-425）**双向包含**钉住。

**前缀锚点 `[MATCH_SYSTEM]` 逐字不变**

`app/llm/mock.py` 按前缀分流（`startswith`），改了前缀 Mock 就分流不到，
匹配结果会被护栏全丢弃。**只改正文，前缀一字不动**——
`test_match_prompt.py::test_match_prefix_parity_with_mock` 也钉这一条。

**为什么不用「正文精确匹配」（0030 的写法）**

`0030` 用 `WHERE system_prompt = :old` 精确匹配，正文对不上就**静默不更新**
（迁移照样「成功」，但模板没升级、版本号没 +1，无任何报错）。
本迁移**按名字精确匹配**（spec §4.2）+ **更新后断言** `version_no` 与正文，
并额外加**人工改动护栏**（正文既不是 V1 也不是 V2 → **拒绝改写**）。

**降级护栏（P2-8）**

`downgrade` **先查当前 `version_no`，不是 2 就拒绝降级**：
管理员若把模板改成了第 3 版（自己加过内容），降级会**用 V1 覆盖他的正文**——
那是最坏的结果（用户的编辑无声消失）。宁可让降级报错。

**downgrade**

还原 V1 正文 + `version_no` 回 1，并同样断言。
⚠️ **会丢数据**：V2 追加的【实体抽取口径】段会全部消失
（模板回到「只靠正则兜底」的口径，标题类垃圾实体可能重新出现）。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TEMPLATE_NAME = "增量分析·匹配助手·防呆"

# V1 正文（0037 播种的那一份）。
#
# ⚠️ **必须与 `0037_incremental_match_results.py` 的 `MATCH_SYSTEM_PROMPT`
# 一字不差**——本迁移的护栏会拿它做比对（正文既不是 V1 也不是 V2 就拒绝改写）。
# 两处刻意各写一份：迁移文件是**历史快照**，不许 import 别的迁移
# （改 0037 会连带改本迁移，等于让历史迁移跟着漂）。
#
# 复制时**逐字校对**：`test_match_prompt_alignment.py` 里有
# 「V1 与 0037 常量逐字一致」的断言，改了一处就会红。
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

# V2 正文 = V1 **追加**两段（V1 是 V2 的前缀，追加式升版）。
#
# **追加而不是改写**：V1 的匹配规则一个字都不动（那些规则是 15 期
# 逐条评审定下来的，改了等于推翻历史裁决），只在末尾追加抽取口径。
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

# 抽取口径段的**标题**（AC-429 断言「正文含【实体抽取口径】段」）。
EXTRACT_RULES_HEADING = "【实体抽取口径】"


def compute_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """算出升版后的 `(version_no, system_prompt)`（**纯函数**，不碰库）。

    **人工改动护栏**：当前正文既不是 V1 也不是 V2 → **拒绝改写**。
    管理员可能自己在系统设置里改过模板；无脑覆盖等于让他的编辑无声消失。

    - V1 → V2（正常路径）：`version_no` **1 → 2**；
    - 已是 V2 → **幂等**：原样返回（重复跑 upgrade 不该把版本号推到 3）。
    """
    if current_prompt == MATCH_SYSTEM_PROMPT_V2:
        return 2, MATCH_SYSTEM_PROMPT_V2
    if current_prompt != MATCH_SYSTEM_PROMPT_V1:
        raise RuntimeError(
            f"匹配模板 {TEMPLATE_NAME!r} 的正文既不是 V1 也不是 V2 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
            "请先人工确认，再决定是强制覆盖还是跳过本次升版。"
        )
    if int(current_version) != 1:
        raise RuntimeError(
            f"匹配模板 {TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 1 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 2, MATCH_SYSTEM_PROMPT_V2


def compute_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """算出降级后的 `(version_no, system_prompt)`（**纯函数**，不碰库）。

    **降级护栏（P2-8）**：`version_no` **不是 2 就拒绝降级**——
    管理员把模板改成了第 3 版（自己加过内容）时，用 V1 覆盖会**静默抹掉他的编辑**。
    宁可让降级报错，人工处理。
    """
    if int(current_version) != 2:
        raise RuntimeError(
            f"匹配模板 {TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 2 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
            "请先人工确认当前版本，再决定如何回退。"
        )
    if current_prompt != MATCH_SYSTEM_PROMPT_V2:
        raise RuntimeError(
            f"匹配模板 {TEMPLATE_NAME!r} 的正文不是 V2 —— "
            "它被人手工改过。拒绝用 V1 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 1, MATCH_SYSTEM_PROMPT_V1


def _read_template(bind) -> tuple[int, str]:
    """读模板当前的 `(version_no, system_prompt)`（找不到就报错）。"""
    row = bind.execute(
        sa.text(
            "SELECT version_no, system_prompt FROM prompt_templates WHERE name = :name"
        ),
        {"name": TEMPLATE_NAME},
    ).first()
    if row is None:
        raise RuntimeError(
            f"找不到匹配模板 {TEMPLATE_NAME!r} —— "
            "0037 应已播种该模板，模板缺失说明迁移链不完整。"
        )
    return int(row[0]), str(row[1])


def upgrade() -> None:
    """把模板正文升到 V2，`version_no` 1 → 2，并**断言**确实升了。

    **必须用 `sa.text()` + 绑定参数**（Prompt 正文含大量引号 / 换行，
    字符串拼接必炸——这是 15 期 T253 踩过的坑）。
    """
    bind = op.get_bind()
    current_version, current_prompt = _read_template(bind)
    new_version, new_prompt = compute_upgrade(current_version, current_prompt)

    op.execute(
        sa.text(
            "UPDATE prompt_templates "
            "SET system_prompt = :prompt, version_no = :version_no "
            "WHERE name = :name"
        ).bindparams(
            prompt=new_prompt,
            version_no=new_version,
            name=TEMPLATE_NAME,
        )
    )

    # **断言**：更新后的版本号与正文必须**真的**变了。
    # 0030 的教训——精确匹配失败会静默不更新，迁移照样「成功」。
    after_version, after_prompt = _read_template(bind)
    assert after_version == 2, (
        f"升版后 version_no 是 {after_version}，不是 2 —— 更新没生效"
    )
    assert after_prompt == MATCH_SYSTEM_PROMPT_V2, (
        "升版后正文与 V2 不一致 —— 更新没生效"
    )
    assert after_prompt.startswith("[MATCH_SYSTEM]"), (
        "升版后前缀不是 `[MATCH_SYSTEM]` —— Mock 分流会失效"
    )


def downgrade() -> None:
    """还原 V1 正文，`version_no` 回 1，并同样断言。

    ⚠️ **会丢数据**：V2 追加的【实体抽取口径】段会全部消失。
    """
    bind = op.get_bind()
    current_version, current_prompt = _read_template(bind)
    new_version, new_prompt = compute_downgrade(current_version, current_prompt)

    op.execute(
        sa.text(
            "UPDATE prompt_templates "
            "SET system_prompt = :prompt, version_no = :version_no "
            "WHERE name = :name"
        ).bindparams(
            prompt=new_prompt,
            version_no=new_version,
            name=TEMPLATE_NAME,
        )
    )

    after_version, after_prompt = _read_template(bind)
    assert after_version == 1, (
        f"降级后 version_no 是 {after_version}，不是 1 —— 还原没生效"
    )
    assert after_prompt == MATCH_SYSTEM_PROMPT_V1, (
        "降级后正文与 V1 不一致 —— 还原没生效"
    )
