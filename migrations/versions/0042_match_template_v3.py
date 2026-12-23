"""匹配模板正文升 V3 + 推导模板追加「按业务概念命名」（16 期 T274 · 迁移 0042）

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-23

一条迁移吃三处**表里的数据**（`prompt_templates.system_prompt`）：

| # | 改什么 | 落到哪张模板行 | `version_no` |
|---|---|---|---|
| ① | **匹配模板输出契约 +2 键**（`matched_target_id` / `matched_target_type`） | 「增量分析·匹配助手·防呆」 | 2 → **3** |
| ② | **匹配模板追加【实体抽取口径】段**（T273 定稿，S6' 的「正文长句不是实体名」） | 同上 | 同上 |
| ③ | **推导模板追加【命名口径】段**（S1 的「按业务概念命名」） | 「基线推导·文档结构抽取」 | 2 → **3** |

**零新列 / 零新表**——本迁移只 `UPDATE prompt_templates`。

---

## 为什么必须是「新增 0042」而不是「手工改存量库」

模板正文**是表里的数据**，只手工改存量库 → **新装库（`alembic upgrade head`）拿到的仍是旧正文** →
新旧库行为不一致（15.6 期 T269 的实测教训）。

而 `0037` / `0040` / `0041` 是**历史快照，一个字节都不许改**（spec C6 / R2）——
尤其 `0040` 的升版护栏（正文既不是 V1 也不是 V2 → 抛错）与降级护栏（`version_no != 2` → 抛错）
在正文升到 V3 后**都不成立** → `0041 → 0040` 的降级链会直接断。

→ 所以必须新增 `0042`，由**迁移自己**保证新库与老库一致（AC-482，**不手工同步五库**）。

---

## ⚠️ 降级必须还原到 **V2**（不是 V1）

| 项 | 值 |
|---|---|
| upgrade（匹配模板） | `version_no` 2 → 3，正文 → **V3** |
| downgrade（匹配模板） | `version_no` 3 → 2，正文 → **V2**（**不是 V1**） |
| upgrade（推导模板） | `version_no` 2 → 3，正文 → V3（V2 + 【命名口径】段） |
| downgrade（推导模板） | `version_no` 3 → 2，正文 → V2（**逐字还原 0030 的正文**） |

**为什么不是 V1**：V2 含 15.5 期的【实体抽取口径】段；降回 V1 会**悄悄改变匹配行为**（AC-480 / R4）。
且降级还原到 V2 后，`0041 → 0040` 的降级链仍能走完（`0040` 的降级护栏要求
`version_no == 2` 且正文 == `0040` 的 V2 常量）。

**推导模板同理**：降级必须把正文**逐字**还原成 `0030` 的正文，
否则 `0030` 自己的降级（`WHERE system_prompt = :new` 精确匹配）就匹配不上 → 链断。

---

## 护栏 / 幂等 / 断言（照 `0040` 的同款做法）

- **人工改动护栏**：当前正文既不是预期的旧版 → **拒绝改写**（不让管理员的编辑无声消失）；
- **幂等**：已是 V3 → **原样返回**（重复跑 upgrade 不该把版本推到 4）；
- **断言**：升版后**断言** `version_no` 与正文**真的变了**
  （`0030` 的教训：精确匹配失败会静默不更新）；
- **必须用 `sa.text()` + 绑定参数**（Prompt 正文含大量引号 / 换行，字符串拼接必炸 —— 15 期 T253 踩过的坑）；
- **先算后写**（两个模板都算完才落库）：任一护栏抛错 → **一个字都没写**
  （MySQL DDL 非事务，中途失败会留下「升了一半」的库）。

---

## 两个模板的护栏口径**不一样**（实测逼出来的）

| 模板 | 人工改动护栏 | 为什么 |
|---|---|---|
| **匹配模板** | **报错**（拒绝升版） | 它承载 S5 的**契约键**（`matched_target_id` / `matched_target_type`）——缺了就等于这一期没修，必须让人知道 |
| **推导模板** | **跳过**（不动它的正文，迁移照跑） | 它的【命名口径】段只是**辅助口径**（后端 `_MergedTree` 归一化才是主力）；**实测**：开发库 `aitest_copilot_v2` 的推导模板被管理员手工改过（`version_no=4`），若报错 → 开发库**永远升不到 head**，整个环境被卡死 |

**两层各司其职**（都不覆盖管理员的编辑）：
`compute_derive_upgrade`（纯函数）判定「这块内容能不能被覆盖」→ **不能**；
`upgrade()`（处置）决定「这次迁移怎么办」→ **跳过这一块**，其余照做。

**迁移文件是历史快照，不许 import 别的迁移** → 本文件把 V1 / V2 / 推导模板正文**逐字抄了一份**
（`0037` / `0040` / `0030` 的同款做法）；`tests/migrations/test_0042_match_template_v3.py`
钉住「本文件的 V2 == `0040` 的 V2 常量」这条防漂移的钉子。
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"
DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"

# V1 正文（`0037` 播种 / `0040` 抄的那一份）。
#
# ⚠️ **必须与 `0037_incremental_match_results.py` 的 `MATCH_SYSTEM_PROMPT`
# 和 `0040_match_prompt_extract_rules.py` 的 `MATCH_SYSTEM_PROMPT_V1`
# 一字不差**——本迁移的护栏要拿它做比对（正文既不是 V2 也不是 V3 就拒绝改写），
# 且**降级必须还原到 V2**（V2 = V1 + 抽取口径段）。
#
# 两处刻意各写一份：迁移文件是**历史快照**，不许 import 别的迁移
# （改 0037 会连带改本迁移，等于让历史迁移跟着漂）。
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

# 15.5 期的【实体抽取口径】段（`0040` 的 `EXTRACT_RULES_SECTION`，逐字抄一份）。
#
# ⚠️ **必须与 `0040_match_prompt_extract_rules.py` 逐字一致**——
# 降级要还原到 **V2**（V2 = V1 + 本段），若这里抄错一个字，
# 降级后正文就 != `0040` 的 V2 常量 → `0040` 的降级护栏会抛错 → 降级链断。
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

# V2 正文 = V1 **追加**抽取口径段（15.5 期的形态）。
#
# ⚠️ **必须与 `0040` 的 `MATCH_SYSTEM_PROMPT_V2` 逐字一致**——
# 降级必须还原到 V2（**不是 V1**，见文件头），本常量就是那个还原目标。
MATCH_SYSTEM_PROMPT_V2 = MATCH_SYSTEM_PROMPT_V1 + EXTRACT_RULES_SECTION

# ---------------------------------------------------------------- V3 的两段追加

# ① 输出契约 +2 键（16 期 S5 / D12 · AC-471）。
#
# **根因**：原契约只有 5 个键（`match` / `has_history` / `impact_level` /
# `confidence` / `reasons`），**没有 `matched_target_id`** → 模型判 modify / depend 时
# **契约没要求它指名目标** → 后端护栏①「非 null 必须指向本轮候选清单里的真实键」
# 整条丢弃 → Tab ①「实体匹配结果」全空（用户问题 2.1 的直接原因）。
# 实测：13 条越界丢弃的 `target_id` **全为 None**（模型压根没给 id）。
#
# **本段只「追加」不「改写」**：V1 的匹配规则一个字都不动（15 期逐条评审定下来的）。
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

# ② T273 定稿的【实体抽取口径】段（16 期 S6' · 逐字取自 `tasks.md` 的 T273 节）。
#
# **短名抽取的兜底在代码里**（`app/incremental/match_context.py` 的 `extract_short_name`），
# 本段是**前置口径**——让模型主动把实体名收敛成「小标题」而不是整段正文。
# 两段同名（都是【实体抽取口径】）但**职责不同**：
# V2 那段说「哪些行不是实体」，本段说「是实体的，名字该怎么取」。
ENTITY_SHORT_NAME_SECTION = """

【实体抽取口径】
- 需求实体是功能名，不是段落正文。
- 「小标题。正文」结构的段落（如「登录失败。同一账号连续失败5次锁定15分钟…」），
  实体名只取第一个中文句号前的小标题（「登录失败」）。
- 表格数据行的实体名取首列（如 /login、/qrlogin/status）。
- 「变更前」「变更后」等文档结构标记不是功能名。
- 抽不出短名时保留原名并标记「未收敛」，不得臆造名字。"""

# V3 正文 = V2 **追加**上面两段（追加式升版：V1 的匹配规则一个字都不动）。
MATCH_SYSTEM_PROMPT_V3 = (
    MATCH_SYSTEM_PROMPT_V2 + OUTPUT_CONTRACT_SECTION + ENTITY_SHORT_NAME_SECTION
)

# ---------------------------------------------------------------- 推导模板

# 推导模板正文（`0030` 升版后的形态，`version_no=2`）——**逐字抄一份**。
#
# ⚠️ **必须与 `0030_derive_structured_template.py` 的 `NEW_SYSTEM_PROMPT` 一字不差**：
# ① 本迁移的护栏要拿它做比对（正文既不是 V2 也不是 V3 就拒绝改写）；
# ② **降级必须逐字还原成它** —— `0030` 自己的降级用的是
# `WHERE system_prompt = :new` **精确匹配**，正文差一个字 → `0030` 降级匹配不上 → 链断。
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

# 【命名口径】段（16 期 S1 / D1 · 模板侧口径）。
#
# **方向与原规则 3 相反**（原规则 3「名称用文档里的原词，不要改写」**主动鼓励**
# 模型照抄章节标题 → 基线里长出「登录功能模块」「登录功能界面」「登录」三个模块）。
# 本段是对规则 3 的**澄清**（不是推翻）：「原词」指的是**业务概念本身的原词**，
# 不是章节标题里的编号与结构描述。后端另有 `_MergedTree` 归一化做**兜底归并**——
# 模板只是降低模型产出噪声的概率（spec D1）。
DERIVE_NAMING_SECTION = """

【命名口径】
- 模块名与功能名用**业务概念名**，不要照抄章节标题：「登录功能模块」「登录功能界面」都叫「登录」，章节号（3.7）、序号、以及「本章」「以上功能」这类结构词都不属于名字；
- 同一个业务概念只用一个名字：不同章节描述同一件事时名字保持一致，与已有基线结构里的同名模块 / 功能也保持一致；
- 名字末尾的「功能模块 / 功能界面 / 功能 / 模块 / 界面 / 页面 / 系统 / 管理 / 平台」这类类型后缀不要带进名字里；拿不准就保留原词，不要臆造；
- 规则 3 的「用文档里的原词」指的是业务概念本身的原词，不是章节标题里的编号与结构描述。"""

# 推导模板 V3 = V2 **追加**【命名口径】段（追加式升版：原规则一个字都不动）。
DERIVE_SYSTEM_PROMPT_V3 = DERIVE_SYSTEM_PROMPT_V2 + DERIVE_NAMING_SECTION


# ---------------------------------------------------------------- 纯函数（不碰库）
def compute_match_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """算出匹配模板升版后的 `(version_no, system_prompt)`（**纯函数**，不碰库）。

    **人工改动护栏**：当前正文既不是 V2 也不是 V3 → **拒绝改写**。
    管理员可能自己在系统设置里改过模板；无脑覆盖等于让他的编辑无声消失。

    - V2 → V3（正常路径）：`version_no` **2 → 3**；
    - 已是 V3 → **幂等**：原样返回（重复跑 upgrade 不该把版本号推到 4）。
    """
    if current_prompt == MATCH_SYSTEM_PROMPT_V3:
        if int(current_version) != 3:
            raise RuntimeError(
                f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的正文已是 V3，但 version_no 是 "
                f"{current_version}，不是 3 —— 迁移链上的版本对不上，拒绝升版。"
            )
        return 3, MATCH_SYSTEM_PROMPT_V3
    if current_prompt != MATCH_SYSTEM_PROMPT_V2:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的正文既不是 V2 也不是 V3 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
            "请先人工确认，再决定是强制覆盖还是跳过本次升版。"
        )
    if int(current_version) != 2:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 2 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 3, MATCH_SYSTEM_PROMPT_V3


def compute_match_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """算出匹配模板降级后的 `(version_no, system_prompt)`（**纯函数**，不碰库）。

    **降级护栏**：`version_no` **不是 3 就拒绝降级**——
    管理员把模板改成了别的版本时，用 V2 覆盖会**静默抹掉他的编辑**。

    ⚠️ **还原目标是 V2（不是 V1）**：V2 含 15.5 期的【实体抽取口径】段；
    降回 V1 会**悄悄改变匹配行为**（AC-480 / R4），
    且 `0040` 的降级护栏要求 `version_no == 2` 且正文 == `0040` 的 V2 常量。
    """
    if int(current_version) != 3:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 3 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
            "请先人工确认当前版本，再决定如何回退。"
        )
    if current_prompt != MATCH_SYSTEM_PROMPT_V3:
        raise RuntimeError(
            f"匹配模板 {MATCH_TEMPLATE_NAME!r} 的正文不是 V3 —— "
            "它被人手工改过。拒绝用 V2 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 2, MATCH_SYSTEM_PROMPT_V2


def compute_derive_upgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """算出推导模板升版后的 `(version_no, system_prompt)`（**纯函数**，不碰库）。

    同 `compute_match_upgrade` 的三段口径：**人工改动护栏** / **幂等** / **版本号校验**。
    """
    if current_prompt == DERIVE_SYSTEM_PROMPT_V3:
        if int(current_version) != 3:
            raise RuntimeError(
                f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文已是 V3，但 version_no 是 "
                f"{current_version}，不是 3 —— 迁移链上的版本对不上，拒绝升版。"
            )
        return 3, DERIVE_SYSTEM_PROMPT_V3
    if current_prompt != DERIVE_SYSTEM_PROMPT_V2:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文既不是 V2 也不是 V3 —— "
            "它被人手工改过。拒绝无脑覆盖（那会让管理员的编辑无声消失）。"
            "请先人工确认，再决定是强制覆盖还是跳过本次升版。"
        )
    if int(current_version) != 2:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 2 —— 迁移链上的版本对不上，拒绝升版。"
        )
    return 3, DERIVE_SYSTEM_PROMPT_V3


def derive_is_manually_edited(current_version: int, current_prompt: str) -> bool:
    """推导模板的正文是否**被人手工改过**（既不是 V2 也不是 V3）。

    **为什么单独一个函数**：`upgrade()` 要在「跳过」与「报错」之间做区分——
    匹配模板的护栏**报错**（它承载 S5 的契约键，缺了就等于这一期没修），
    而推导模板的护栏**跳过**（它的【命名口径】段只是**辅助口径**，
    后端归一化才是主力；跳过不影响本期其余交付，也不覆盖管理员的编辑）。

    **实测依据**：开发库 `aitest_copilot_v2` 的推导模板被人工改过
    （`version_no=4`，管理员自己加了 3 条归集规则）——
    若报错，开发库就**永远升不到 head**，整个环境被卡死。
    """
    return current_prompt not in (DERIVE_SYSTEM_PROMPT_V2, DERIVE_SYSTEM_PROMPT_V3)


def compute_derive_downgrade(current_version: int, current_prompt: str) -> tuple[int, str]:
    """算出推导模板降级后的 `(version_no, system_prompt)`（**纯函数**，不碰库）。

    **还原目标必须与 `0030` 的正文逐字一致**——
    `0030` 自己的降级用 `WHERE system_prompt = :new` **精确匹配**，
    差一个字 → `0030` 降级匹配不上 → 降级链断。
    """
    if int(current_version) != 3:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的 version_no 是 {current_version}，"
            "不是 3 —— 拒绝降级（防覆盖人工改过的 Prompt）。"
            "请先人工确认当前版本，再决定如何回退。"
        )
    if current_prompt != DERIVE_SYSTEM_PROMPT_V3:
        raise RuntimeError(
            f"推导模板 {DERIVE_TEMPLATE_NAME!r} 的正文不是 V3 —— "
            "它被人手工改过。拒绝用 V2 覆盖（那会静默抹掉管理员的编辑）。"
        )
    return 2, DERIVE_SYSTEM_PROMPT_V2


# ---------------------------------------------------------------- 读写模板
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
            f"找不到模板 {name!r} —— "
            "0037 / 0020 应已播种该模板，模板缺失说明迁移链不完整。"
        )
    return int(row[0]), str(row[1])


def _write_template(bind, name: str, version_no: int, prompt: str) -> None:
    """写回模板的 `(version_no, system_prompt)`。

    **必须用 `sa.text()` + 绑定参数**（Prompt 正文含大量引号 / 换行，
    字符串拼接必炸 —— 15 期 T253 踩过的坑）。
    """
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
    """把两个模板各升一版，并**断言**确实升了。

    **先算后写**（两个模板都算完才落库）：任一模板的护栏抛错 → **一个字都没写**——
    MySQL DDL 非事务，中途失败会留下「升了一半」的库（`alembic_version` 没更新，
    但模板正文已经改了）。`0040` 是「先写后断言」，这里收紧一步。

    **断言**是必须的：`0030` 的教训——精确匹配失败会**静默不更新**
    （迁移照样「成功」，但模板没升级、版本号没 +1，无任何报错）。
    """
    bind = op.get_bind()

    # ---------------------------------------------------------------- 先算（不写）
    match_version, match_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    new_match_version, new_match_prompt = compute_match_upgrade(
        match_version, match_prompt
    )
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    # **推导模板的人工改动护栏 = 跳过**（不是报错）：
    # 它的【命名口径】段只是**辅助口径**（后端 `_MergedTree` 归一化才是主力），
    # 而管理员可能自己改过正文（实测：开发库的推导模板就被人工改过，version_no=4）——
    # 报错会让开发库**永远升不到 head**，整个环境被卡死；
    # 跳过则**既不覆盖他的编辑**，也**不影响本期其余交付**。
    derive_skipped = derive_is_manually_edited(derive_version, derive_prompt)
    if derive_skipped:
        new_derive_version, new_derive_prompt = derive_version, derive_prompt
    else:
        new_derive_version, new_derive_prompt = compute_derive_upgrade(
            derive_version, derive_prompt
        )

    # ---------------------------------------------------------------- 再写
    _write_template(bind, MATCH_TEMPLATE_NAME, new_match_version, new_match_prompt)
    if not derive_skipped:
        _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # ---------------------------------------------------------------- 断言
    after_version, after_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    assert after_version == 3, (
        f"匹配模板升版后 version_no 是 {after_version}，不是 3 —— 更新没生效"
    )
    assert after_prompt == MATCH_SYSTEM_PROMPT_V3, (
        "匹配模板升版后正文与 V3 不一致 —— 更新没生效"
    )
    assert after_prompt.startswith("[MATCH_SYSTEM]"), (
        "匹配模板升版后前缀不是 `[MATCH_SYSTEM]` —— Mock 分流会失效"
    )

    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    if derive_skipped:
        # **跳过的分支**：正文保持管理员的版本不动（不覆盖、不丢失）
        assert after_prompt == derive_prompt, (
            "推导模板被跳过后正文却变了 —— 管理员的编辑被覆盖了"
        )
    else:
        assert after_version == 3, (
            f"推导模板升版后 version_no 是 {after_version}，不是 3 —— 更新没生效"
        )
        assert after_prompt == DERIVE_SYSTEM_PROMPT_V3, (
            "推导模板升版后正文与 V3 不一致 —— 更新没生效"
        )
        assert after_prompt.startswith("[DERIVE_SYSTEM]"), (
            "推导模板升版后前缀不是 `[DERIVE_SYSTEM]` —— Mock 分流会失效"
        )


def downgrade() -> None:
    """把两个模板各降一版（**匹配模板还原到 V2，不是 V1**），并同样断言。

    ⚠️ **会丢数据**：V3 追加的【输出契约补充】段与【实体抽取口径】段会消失
    （模板回到「契约里没有 `matched_target_id`」的形态）。

    **先算后写**（同 `upgrade`）：任一护栏抛错 → 一个字都没写。
    """
    bind = op.get_bind()

    # ---------------------------------------------------------------- 先算（不写）
    match_version, match_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    new_match_version, new_match_prompt = compute_match_downgrade(
        match_version, match_prompt
    )
    derive_version, derive_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    # **降级同样跳过**被人工改过的推导模板——降级是用 V2 **覆盖**，
    # 覆盖被改过的正文 = 静默抹掉管理员的编辑（与 `0040` 降级护栏同款理由）。
    derive_skipped = derive_is_manually_edited(derive_version, derive_prompt)
    if derive_skipped:
        new_derive_version, new_derive_prompt = derive_version, derive_prompt
    else:
        new_derive_version, new_derive_prompt = compute_derive_downgrade(
            derive_version, derive_prompt
        )

    # ---------------------------------------------------------------- 再写
    _write_template(bind, MATCH_TEMPLATE_NAME, new_match_version, new_match_prompt)
    if not derive_skipped:
        _write_template(bind, DERIVE_TEMPLATE_NAME, new_derive_version, new_derive_prompt)

    # ---------------------------------------------------------------- 断言
    after_version, after_prompt = _read_template(bind, MATCH_TEMPLATE_NAME)
    assert after_version == 2, (
        f"匹配模板降级后 version_no 是 {after_version}，不是 2 —— 还原没生效"
    )
    assert after_prompt == MATCH_SYSTEM_PROMPT_V2, (
        "匹配模板降级后正文与 V2 不一致 —— 还原没生效"
    )

    after_version, after_prompt = _read_template(bind, DERIVE_TEMPLATE_NAME)
    if derive_skipped:
        assert after_prompt == derive_prompt, (
            "推导模板被跳过后正文却变了 —— 管理员的编辑被覆盖了"
        )
    else:
        assert after_version == 2, (
            f"推导模板降级后 version_no 是 {after_version}，不是 2 —— 还原没生效"
        )
        assert after_prompt == DERIVE_SYSTEM_PROMPT_V2, (
            "推导模板降级后正文与 V2 不一致 —— 还原没生效"
        )
