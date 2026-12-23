"""新链路匹配 Prompt 的装配与 L2 词表（15 期 T233）。

**装配顺序固定**（plan §2.9，逐字可断言）：

    {模板 user_prompt}
    ## 新需求实体
      名称 / 类型 / 所属章节 / 命中段落摘录 / 变更摘要
    ## 候选基线功能列表
      每条：名称 / 描述 / 所属功能·模块 / 溯源章节 / 是否入口类 / 是否运维侧词
    ## 输出要求
      重申 JSON 契约 + 「只输出 JSON，不要其他内容」

三段标题与顺序**不许变**：既有 e2e 与单测按标题做子串断言，
改标题等于改契约。内容为空时**保留标题、给占位**（`（无）`），
不删整段——模型看不到「## 新需求实体」会以为没给实体。

**词表为什么在这里而不是 `matcher.py`**

T234 的 L2 护栏要按「约束词 / 运维侧词 / 入口类」做确定性判定，
而候选清单的预标记（`is_entry` / `is_ops_side`）在**装配阶段**就要算好
（Prompt 里要展示给模型看）。两份词表各自维护必然漂移——
出现「Prompt 说这是入口类、护栏却不认」的鬼故事。
所以词表与判定函数只在**本模块**定义，护栏从 `match_prompt` import。

**前缀约定**：`[MATCH_SYSTEM]` / `[MATCH_USER]`，与既有
`[INCREMENTAL_SYSTEM]` / `[TEST_POINT_SYSTEM]` 同构。
`[MATCH_SYSTEM]` 同时是 `MockProvider` 的分流锚点（`app/llm/mock.py`）。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

# ---------------------------------------------------------------- 前缀
# `mock.py` 里有一份**同名同值的字面量**（那层不许反向依赖本模块）。
# 两边一致性由 `tests/incremental/test_match_prompt.py` 的
# `test_match_prefix_parity_with_mock` 钉住——改一处漏一处必红。
MATCH_SYSTEM_PREFIX = "[MATCH_SYSTEM]"
MATCH_USER_PREFIX = "[MATCH_USER]"

# ---------------------------------------------------------------- L2 词表
# 逐条与 spec §3.2.1 对应，**顺序即文档顺序**（用例逐条参数化）。
#
# 约束词（AC-378）：需求实体命中 → 强制改判 `category='changed'`，禁止判 new。
CONSTRAINT_KEYWORDS: tuple[str, ...] = (
    "次数",
    "上限",
    "时长",
    "阈值",
    "有效期",
    "频率",
    "重试",
    "超时",
    "锁定",
)

# 运维侧词（AC-379）：候选命中 → 同名不同域，**剔除该候选**。
# 英文词（Session）比较时统一转小写（`is_ops_side_text` 里做），
# 这里存小写字面量。
OPS_SIDE_KEYWORDS: tuple[str, ...] = (
    "数据库",
    "口令",
    "运维",
    "session",
    "防护",
    "入侵",
    "漏洞",
)

# 入口 / 页面类词（AC-380）：候选名命中 → 标记入口类；
# 存在功能实体候选时由 T234 的护栏降权剔除。
ENTRY_KEYWORDS: tuple[str, ...] = (
    "入口",
    "页面",
    "按钮",
    "列表页",
)

# ---------------------------------------------------------------- 渲染上限
# 候选描述：库里最长 500 字，全量塞进**逐实体**的 Prompt（N 个候选 × 实体数）
# 会挤掉「命中段落摘录」——那才是判定依据。200 字与 12.6 期
# `context2b.MAX_DESCRIPTION_IN_PROMPT` 同口径，但**不复用那个常量**：
# 它属于旧链路第二遍 Prompt，语义不同，复用会让改一处牵动两条链路。
CANDIDATE_DESCRIPTION_LIMIT = 200
# 命中段落摘录：判定依据，给得比描述宽；再长就截。
ENTITY_EXCERPT_LIMIT = 500
# diff hunks 摘要：`text_diff.diff_text_summary` 已截过行数与行宽，
# 这里再兜一层总长度。
DIFF_SUMMARY_LIMIT = 300

ENTITY_TYPE_LABELS = {"function": "功能", "feature_point": "功能点"}

# 「## 输出要求」段的固定正文：与入库模板的 System Prompt 输出契约**同构**。
# 重复一遍是刻意的——模型对**末尾**的格式要求服从度最高。
#
# **15 期 T246 新增 `target_module_name`**：判「新增」时，模型要说出这个新实体
# **属于哪个模块**。它找不到基线里的对应模块时**留空**（`null`）——
# **不许硬凑一个不相干的旧模块**（那是 T246 要修的错判根源）。
# 后端拿到空值时，草稿的「所属模块」**留空交给用户填**。
#
# **16 期 S5 / T275 新增 `matched_target_id` / `matched_target_type`**：
# 与模板正文 V3（迁移 `0042` 的【输出契约补充】段）**同构**——
# 原契约没有这两个键 → 模型判 modify / depend 时没要求它指名目标 →
# 后端护栏「非 null 必须指向本轮候选清单里的真实键」整条丢弃 → Tab ① 全空。
# 两处键集合的一致性由 `tests/incremental/test_match_prompt.py` 的
# `test_two_places_share_the_same_contract_keys` 钉住（只改一处必红）。
OUTPUT_REQUIREMENT = """只输出 JSON，不要其他内容。字段与取值：
{
  "match": "modify" | "depend" | "null",
  "has_history": true,
  "impact_level": "none" | "low" | "medium" | "high",
  "confidence": 0.0,
  "reasons": ["理由1", "理由2"],
  "matched_target_id": 12345,
  "matched_target_type": "function",
  "target_module_name": "该实体所属模块名（仅 match 为 null 时有意义）"
}

**matched_target_id / matched_target_type 的填法**：
- matched_target_id：匹配到的基线功能 id，**必须从候选清单里选 id**（该列表每条前面的「[功能 #12345]」里的编号就是 id），不许自己编 id；
- matched_target_type：与这个 id 对应的类型，取值只有 "function"（功能）或 "feature_point"（功能点）——与候选清单里「[功能 #…]」「[功能点 #…]」的标签一致；
- 判 modify / depend 时**必须给出这两个键**（它们指明命中的是哪一条基线）；**给不出就判 null**（match 填 "null"，两个键都填 null）；
- 判 null（新增）时，这两个键也都填 null。

**target_module_name 的填法**：
- 判 modify / depend：填该实体**已匹配到**的基线功能所属模块名；填不出来就填 null。
- 判 null（新增）：填这个新实体**应该归属**的模块名。
  **基线里根本没有对应模块时，必须填 null**——
  不许硬凑一个不相干的旧模块（那会让新增实体挂错地方）。
  填 null 时后端会把「所属模块」留空，交给用户人工填写。"""


# ---------------------------------------------------------------- 词表判定
def has_constraint_keyword(text: str | None) -> bool:
    """需求实体名 / 描述是否命中**约束词表**（AC-378 的 L2 判据）。"""
    if not text:
        return False
    return any(keyword in text for keyword in CONSTRAINT_KEYWORDS)


def is_ops_side_text(text: str | None) -> bool:
    """文本是否命中**运维侧词表**（AC-379 的 L2 判据）。

    英文词（`Session`）**大小写不敏感**：库里可能写 `SESSION攻击防护`。
    """
    if not text:
        return False
    lowered = text.lower()
    return any(keyword in lowered for keyword in OPS_SIDE_KEYWORDS)


def is_entry_name(name: str | None) -> bool:
    """候选**名**是否含入口 / 页面类词（AC-380 的 L2 判据）。

    只看名称、不看描述：描述里提一句「页面」不代表这个实体本身是入口。
    """
    if not name:
        return False
    return any(keyword in name for keyword in ENTRY_KEYWORDS)


# ---------------------------------------------------------------- 数据结构
@dataclass(frozen=True)
class RequirementEntity:
    """需求侧实体（Prompt 的「## 新需求实体」段）。

    `excerpt` 是章节里的**命中段落摘录**（判定依据）；
    `diff_summary` 是 `text_diff.diff_text_summary` 的产物（展示「改了什么」），
    降级 / 无溯源时为空——空则整行不出现。

    **15.5 期 T254 新增**：`context` / `context_start` / `context_end`
    是命中行的**原文上下文**（±3 行，表格行含 `【表头】`）。
    三个字段都带**默认值且放在末尾**——既有构造点（`matcher` / 单测）
    一个都不用改，向后兼容。

    **15.6 期 T261 新增**：`hit_line_index` = **命中行在 `context` 块内的
    1-based 行号**（**不是**原文行号——`context` 是重组过的文本，
    表头被挪到最前 → 两个坐标系不是一回事）。定位不到时为 `0`。
    同样**带默认值放末尾** → 既有构造点零改动。

    **16 期 T273 新增**：`name_converged` = 实体名是否**收敛成了短名**
    （`True` = 原名本来就是短名，或已抽成短名；`False` = **抽不出短名、保留原名**
    并标记「未收敛」，见 AC-475）。同样**带默认值放末尾** → 既有构造点零改动。
    """

    entity_type: str
    name: str
    chapter_id: int
    chapter_title: str = ""
    excerpt: str = ""
    diff_summary: str = ""
    context: str = ""
    context_start: int = 0
    context_end: int = 0
    hit_line_index: int = 0
    name_converged: bool = True


@dataclass(frozen=True)
class MatchCandidate:
    """候选基线实体（Prompt 的「## 候选基线功能列表」的一条）。

    `is_entry` / `is_ops_side` 是 **L2 护栏的预标记**：装配阶段就算好，
    既渲染给模型看，也供 T234 的护栏直接判定，避免两处口径漂移。
    """

    target_type: str
    target_id: int
    name: str
    description: str = ""
    function_name: str = ""
    module_name: str = ""
    source_chapter: str = ""
    is_entry: bool = False
    is_ops_side: bool = False


def make_candidate(
    *,
    target_type: str,
    target_id: int,
    name: str,
    description: str = "",
    function_name: str = "",
    module_name: str = "",
    source_chapter: str = "",
) -> MatchCandidate:
    """按词表**自动打上**入口类 / 运维侧标记，调用方不需要自己判。

    运维侧判定看「名称 + 描述」（「数据库账号口令」可能只出现在描述里）；
    入口类只看名称（描述里顺嘴提「页面」不算入口）。
    """
    return MatchCandidate(
        target_type=target_type,
        target_id=target_id,
        name=name,
        description=description,
        function_name=function_name,
        module_name=module_name,
        source_chapter=source_chapter,
        is_entry=is_entry_name(name),
        is_ops_side=is_ops_side_text(f"{name} {description}"),
    )


# ---------------------------------------------------------------- 渲染
def _clip(text: str | None, limit: int) -> str:
    """压平空白后按**字符数**截断；截断加省略号让模型知道被截了。"""
    if not text:
        return ""
    compact = " ".join(text.split())
    if len(compact) > limit:
        return f"{compact[:limit]}…"
    return compact


def _render_entity(entity: RequirementEntity) -> str:
    label = ENTITY_TYPE_LABELS.get(entity.entity_type, entity.entity_type)
    chapter = entity.chapter_title or f"章节 #{entity.chapter_id}"
    lines = [
        f"- 名称：{entity.name}",
        f"- 类型：{label}",
        f"- 所属章节：{chapter}",
        f"- 命中段落摘录：{_clip(entity.excerpt, ENTITY_EXCERPT_LIMIT) or '（无）'}",
    ]
    diff_summary = _clip(entity.diff_summary, DIFF_SUMMARY_LIMIT)
    if diff_summary:
        lines.append(f"- 变更摘要：{diff_summary}")
    return "\n".join(lines)


def _render_candidate(candidate: MatchCandidate) -> str:
    label = ENTITY_TYPE_LABELS.get(candidate.target_type, candidate.target_type)
    line = f"- [{label} #{candidate.target_id}] {candidate.name}"
    description = _clip(candidate.description, CANDIDATE_DESCRIPTION_LIMIT)
    if description:
        line += f" —— {description}"
    context_parts = []
    if candidate.function_name:
        context_parts.append(f"所属功能：{candidate.function_name}")
    if candidate.module_name:
        context_parts.append(f"所属模块：{candidate.module_name}")
    if candidate.source_chapter:
        context_parts.append(f"溯源章节：{candidate.source_chapter}")
    # 两个 L2 预标记**恒展示**（是/否）：护栏要用它们，模型也看得见。
    context_parts.append(f"入口类：{'是' if candidate.is_entry else '否'}")
    context_parts.append(f"运维侧词：{'是' if candidate.is_ops_side else '否'}")
    line += f"（{'；'.join(context_parts)}）"
    return line


def candidate_sort_key(candidate: MatchCandidate) -> tuple[str, int]:
    """候选清单的**确定性排序键**：类型 + id。

    不按名称排：名称是业务数据，改名会让 Prompt 逐字节漂移；
    `(target_type, target_id)` 是库里的稳定标识，同一份数据两次装配
    结果**逐字节相同**（用例 `test_user_prompt_is_stable` 钉住）。
    """
    return (candidate.target_type, candidate.target_id)


def build_system_prompt(template) -> str:
    """系统提示词**原样**取自数据库模板（与 `context2b.build_system_prompt` 同构）。

    模板内容必须来自数据库（改文案不用发版），代码里不复制一份。
    """
    return template.system_prompt


def build_match_user_prompt(
    user_prompt: str,
    *,
    entity: RequirementEntity,
    candidates: Iterable[MatchCandidate],
) -> str:
    """装配单个需求实体的用户提示词（三段固定顺序）。

    `user_prompt` 是数据库模板的 `user_prompt`（以 `[MATCH_USER]` 开头），
    原样放在最前面——它是 Mock / 留痕的锚点，**不做任何加工**。
    """
    ordered = sorted(candidates, key=candidate_sort_key)
    candidate_text = "\n".join(_render_candidate(item) for item in ordered)
    if not candidate_text:
        candidate_text = "- （无候选基线）"
    return (
        f"{user_prompt}\n\n"
        f"## 新需求实体\n{_render_entity(entity)}\n"
        f"## 候选基线功能列表\n{candidate_text}\n"
        f"## 输出要求\n{OUTPUT_REQUIREMENT}"
    )


__all__ = [
    "CANDIDATE_DESCRIPTION_LIMIT",
    "CONSTRAINT_KEYWORDS",
    "DIFF_SUMMARY_LIMIT",
    "ENTITY_EXCERPT_LIMIT",
    "ENTITY_TYPE_LABELS",
    "ENTRY_KEYWORDS",
    "MATCH_SYSTEM_PREFIX",
    "MATCH_USER_PREFIX",
    "MatchCandidate",
    "OPS_SIDE_KEYWORDS",
    "OUTPUT_REQUIREMENT",
    "RequirementEntity",
    "build_match_user_prompt",
    "build_system_prompt",
    "candidate_sort_key",
    "has_constraint_keyword",
    "is_entry_name",
    "is_ops_side_text",
    "make_candidate",
]
