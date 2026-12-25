"""Prompt 组装与基线索引。

组装规则（AC-78）：

    system = template.system_prompt
    user   = f"{template.user_prompt}\n\n## 章节：{chapter.title}\n{chapter.content}"

06 期（T87 真实联调）起，`user` 还会带上**基线清单**：

    user   = f"{template.user_prompt}\n\n## 可对照的基线目标\n{清单}\n\n## 章节：{title}\n{content}"

12.10 期起，清单之前再插一段**判定硬约束**，清单段标题带上**规模摘要**：

    user   = (
        template.user_prompt
        + MATCH_CONSTRAINTS                                   # 6 条：无关必须返回空
        + f"\n\n## 可对照的基线目标（共 N 条：功能 a 条 / 功能点 b 条）\n{清单}"
        + f"\n\n## 章节：{title}\n{content}"
    )

为什么必须加约束：真实事故（分析 #23265）清单只剩 1 条目标，模型把 6 个无关章节
全部判给同一个目标，理由统一是「未涉及……未变更」——模板从没说「无关就返回空」，
也没说「没提到 ≠ 未变更」。**约束只在有清单时追加**，不传清单的组装结果逐字节不变。

为什么必须给清单：真实模型不会像 Mock 那样凭空知道 `target_id`。
第一遍模板文案本身就写着「并与比对基准基线中的功能 / 功能点对照」——
基线不给，模型只能瞎猜 id，猜出来的**全部被 AC-79 当越界丢弃**，
整次分析跑完一条结论都没有。

> Mock 时代这个洞一直隐形：测试用例直接硬编码了正确的 `target_id`。
> 这是「Mock 通过 ≠ 真实模型能跑」的典型例子。

**判定逻辑未变**：字段校验、标签分类、丢弃规则、错误码全部原样。
这里只改「喂给模型什么」，不改「怎么判定模型说得对不对」。

基线索引：从比对基准快照对应的**当前**结构表取功能 / 功能点 id → 名字 + 描述，
排除归档模块及其下属。目标不在索引里即越界（AC-79）。

12.6 期起，清单里的每条目标还会带上 `description`：

    - 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号

为什么必须带描述：模型的判断依据就是「基线原本是怎么定义的」。
只给名字时，模型看到章节里「新增支持邮箱登录」，无从知道该功能原本
「仅支持手机号」，只能靠名字猜，于是给出「无变化」这种错误结论。

14 期（T223）起，user prompt 末尾可追加一段**上下文参考**（1 跳引用章节摘录）：

    user   = (
        template.user_prompt
        + MATCH_CONSTRAINTS
        + "\n\n## 可对照的基线目标（共 N 条…）\n{清单}"
        + CONTEXT_CONSTRAINT                                  # 仅在有上下文时
        + f"\n\n## 章节：{title}\n{content}"
        + f"\n\n{CONTEXT_HEADER}\n### 2.4.2 上传功能\n{摘录}"
    )

**上下文块必须追加在正文之后**：前缀（模板 → 硬约束 → 清单 → 章节标题）
的段落顺序**逐字不动**——既有「逐字节相同」冻结断言
（AC-78 / AC-280 / AC-281 / 12.6 / 12.7）全靠它。

**上下文约束不进模板正文**：`PromptTemplate.user_prompt` 是用户可改的存量表，
把代码级约束写进模板等于让用户能删掉它。约束是**代码常量**，
只在**真的拼了上下文块**时追加（见 `build_user_prompt`）。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines.approval import approved_entities
from app.models.baseline import BaselineFeaturePoint, BaselineFunction, BaselineModule
from app.models.document import DocumentChapter
from app.models.incremental import PromptTemplate

# 基线清单最多占输入预算的比例。剩下的留给章节正文——
# 清单太长会把正文挤没，模型拿不到内容就无从判断。
BASELINE_BRIEF_MAX_RATIO = 0.4

# 清单里**有描述**时的比例上限：描述会显著拉长每行，清单占比必须降档，
# 否则章节正文（模型判断的依据）会被挤没。
BASELINE_BRIEF_MAX_RATIO_WITH_DESC = 0.25

# 清单里**有结构化字段**时的比例上限：三个结构化字段让每行长度翻数倍，
# 必须再降一档，否则章节正文（模型判断的依据）会被挤没。
BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED = 0.2

# 结构化字段的属性名与展示名（渲染顺序即此顺序）。
# 第一遍清单、第二遍 prompt、prompt 组装三处共用这一份定义——
# 避免三处各写一份、漂移。
#
# 17 期：新增「功能描述 / 接口信息」两列，按 spec §3.1 的字段分工顺序插入
# （功能描述 → 界面元素 → 约束条件 → 接口信息 → 预期结果）。
# 存量对象这两列为空 → 渲染时跳过，既有输出逐字节不变。
STRUCTURED_LABELS = (
    ("function_desc", "功能描述"),
    ("ui_elements", "界面元素"),
    ("constraints", "约束条件"),
    ("api_info", "接口信息"),
    ("expected_results", "预期结果"),
)

# 12.10 期的判定硬约束（AC-280）。
#
# 为什么写死在代码里而不是改数据库模板：`prompt_templates` 是用户可编辑的存量表，
# 0013 迁移播种的系统提示词只写着「判断基线中哪些功能或功能点发生了变更」——
# 它没有给模型「无关就返回空」的出口。真实事故（分析 #23265）：清单只有 1 条目标，
# 模型于是把 6 个无关章节全部判给同一个目标，理由统一是「未涉及……未变更」。
# 只改迁移种子对存量部署无效，所以约束必须在组装时追加。
#
# **只在有清单时追加**：不传清单的调用（以及只关心名字的旧调用）组装结果
# 与改造前逐字节一致，既有向后兼容断言不破。
MATCH_CONSTRAINTS = (
    "\n\n## 判定硬约束（必须遵守，违反则整条结论无效）\n"
    "1. 只能使用下面《可对照的基线目标》中列出的 target_id，不得编造、不得猜测未列出的 id。\n"
    "2. 只有章节正文**明确提及或明确涉及**该目标时，才允许输出该目标的结论。\n"
    '3. 若本章与清单中的**所有**目标都无关，必须输出 {"conclusions": []}；'
    "禁止为了「给出结论」而强行匹配。\n"
    "4. 禁止以「本章未提及 / 未涉及某目标」作为依据输出该目标「未变更」的结论——"
    "「没提到」不等于「未变更」。\n"
    "5. 每条结论可附 evidence：从章节正文**原样摘录**的一句原文（不得改写）；"
    "无法摘录就不要输出该结论。\n"
    '6. 输出格式：{"conclusions": [{"target_type", "target_id", "label_type", '
    '"confidence", "rationale", "relation", "evidence"}]}，'
    "relation 取值 related | unrelated；与本目标无关就不要输出该目标。\n"
)

# 清单省略行的定稿文案（AC-282）：既要保留既有的「其余 / 已省略」字面量，
# 又要明确禁止模型对未列出的目标作答——只说「省略了几条」模型仍会去猜。
OMITTED_NOTE_TEMPLATE = "- （其余 {omitted} 项基线目标已省略，未列出的目标一律不得输出结论）"

# ---- 14 期 T223：上下文参考（1 跳引用章节摘录） ----
#
# **上下文的段标题必须显式标注来源**（上游 §5.4.2 约束 3）：
# 模型要把「参考」与「本章节」分开，否则会把上下文里的实体当成自己的结论。
CONTEXT_HEADER = (
    "## 依赖/引用的上下文参考（注意：该内容来自其他章节，仅作参考，不属于本章节）"
)

# **上下文约束加在 `MATCH_CONSTRAINTS` 之后**（上游 §5.4.2 约束 4），
# 但**不进模板正文**——模板是用户可改的，写进去等于让用户能删掉它。
#
# **只在真的拼了上下文块时追加**（`build_user_prompt` 负责联动）：
# 出现「有约束段、没上下文块」的 prompt 会让模型以为有上下文可参考。
CONTEXT_CONSTRAINT = (
    "\n\n## 上下文参考的使用约束（必须遵守，违反则整条结论无效）\n"
    "1. 下面《依赖/引用的上下文参考》里的内容来自**其他章节**，仅作参考，"
    "**不属于本章节**。\n"
    "2. 禁止把上下文摘录里出现的实体名 / 功能名 / 章节标题当成**本章节**的结论实体"
    "——上下文提到某个目标，不等于本章节对它有变更。\n"
    "3. 只有本章节正文**明确涉及**某个基线目标时，才允许输出该目标的结论。\n"
)

# 正文与上下文块之间的分隔（两处共用：`build_user_prompt` 拼装 +
# `context_builder` 算预算——算少了会超 `incremental_max_input_chars`）。
BLOCK_SEPARATOR = "\n\n"

# ---- 14 期 T225：超长章节切分 ----

# **第 2 块起**的上下文形态：只带引用章节的**标题列表**，不带摘录。
#
# 上游 §5.4.5 / §5.4.7：上下文摘录**只进第一块**——摘录要占预算，
# 每块都带一遍会把正文挤没；后续块只需要知道「本块涉及哪些章节」。
#
# **标题列表单独用一段小节**：模型能分辨「这里是标题列表」与
# 「这里是摘录正文」，不会把标题当成内容。
CONTEXT_TITLES_HEADER = (
    "## 依赖/引用的上下文参考（仅列出引用章节标题，摘录见第 1 块）"
)

# 块标记：告诉模型「这一段是本章的第几块」。
#
# **必须给**：切分后模型看到的是片段，不告诉它「这是第 3 块 / 共 7 块」，
# 它会以为这就是整章——判定就没有分块的意义了。
#
# **措辞用「段」不用「块」**：与用例断言的字面量一致
# （`"段）" in prompt`），改文案会让断言跟着漂。
# 段数与块数是同一个东西——`total` 就是实际送模型的块数。
CHUNK_MARKER_TEMPLATE = "（本章正文过长，已拆分为 {total} 段，本段为第 {index} 段）"



@dataclass(frozen=True)
class BaselineTarget:
    """基线目标：名字 + 描述 + 五个结构化字段。

    描述与结构化字段都是**可选上下文**，不是判定依据——AC-79 的越界丢弃只看
    key 在不在索引里，与它们无关。

    结构化字段**带默认值且放在末尾**：`BaselineTarget(name=..., description=...)`
    这种既有构造照常可用，dataclass 的相等性语义也不变（既有断言依赖）。
    17 期在末尾追加 `function_desc` / `api_info`（字段分工两列）。
    """
    name: str
    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    function_desc: str | None = None
    api_info: str | None = None


@dataclass(frozen=True)
class ParentContext:
    """目标的上级上下文（所属功能 / 所属模块）。

    第二遍是「针对单个目标做裁决」，模型只知道目标自己的名字与描述还不够——
    「支持邮箱算不算变更」取决于它所在功能整体是怎么定义的。
    """
    label: str
    name: str
    description: str | None = None


def build_system_prompt(template: PromptTemplate) -> str:
    """系统提示词原样取自数据库模板，不做任何加工。"""
    return template.system_prompt


def _as_target(value: BaselineTarget | str) -> BaselineTarget:
    """兼容旧调用：纯字符串按「只有名字、没有描述」处理。

    `render_baseline_brief` 的入参在 12.6 期从 `dict[key, str]` 变成
    `dict[key, BaselineTarget]`。保留对纯字符串的容忍，是为了让既有调用方
    （以及只关心名字的调用）不必跟着改——渲染口径完全一致。
    """
    if isinstance(value, BaselineTarget):
        return value
    return BaselineTarget(name=value)


def _structured_parts(target: BaselineTarget) -> list[str]:
    """目标的结构化字段 → `["界面元素：xxx", "约束条件：yyy"]`（只含有值的项）。

    空字段**不渲染**——模型看到「约束条件：未填写」会误判成
    「这个功能没有约束」。空 = 不出现，模型就知道这一项没填。
    """
    parts = []
    for attr, label in STRUCTURED_LABELS:
        value = getattr(target, attr, None)
        if value:
            parts.append(f"{label}：{value}")
    return parts


def _brief_ratio(targets: Mapping[tuple[str, int], BaselineTarget]) -> float:
    """清单的预算比例：结构化字段 > 描述 > 什么都没有。"""
    if any(_structured_parts(target) for target in targets.values()):
        return BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED
    if any(target.description for target in targets.values()):
        return BASELINE_BRIEF_MAX_RATIO_WITH_DESC
    return BASELINE_BRIEF_MAX_RATIO


def _target_line(target_type: str, target_id: int, target: BaselineTarget) -> str:
    """一行基线目标。

    12.6 形态：`- 功能#10096 名字 —— 描述`
    12.7 形态：`- 功能#10096 名字 —— 界面元素：xxx；约束条件：yyy`

    **描述与结构化字段都追加在名字之后同一行**（不换行另起一段）：
    换行会让明细行插在下一个目标行中间，渲染顺序失控。

    所以整行最后统一做一次空白归一（12.10 期）：库里的描述是人工 / 模型填的，
    真实数据里就带着换行（实测项目 37281 的描述里有 `\n；约束条件：…`），
    不归一的话「一行一个目标」这条约定在真实数据上根本不成立，
    模型看到的清单会出现「半个目标 + 半句话」的错行。
    """
    label = "功能" if target_type == "function" else "功能点"
    head = f"- {label}#{target_id} {target.name}"
    parts = _structured_parts(target)
    if parts:
        text = "；".join(parts)
        # 三字段与补充说明同时存在时都保留——信息不丢。
        if target.description:
            text += f"；补充：{target.description}"
        return " ".join(f"{head} —— {text}".split())
    if not target.description:
        return " ".join(f"{head} —— 未填写描述".split())
    return " ".join(f"{head} —— {target.description}".split())


def baseline_summary(
    index: Mapping[tuple[str, int], BaselineTarget | str],
) -> str:
    """清单的规模摘要：`共 66 条：功能 25 条 / 功能点 41 条`（AC-281）。

    为什么单独成函数而不是塞进 `render_baseline_brief`：12.6 / 12.7 有两组
    「清单逐字节相同」的冻结断言（`test_baseline_description_context.py` /
    `test_structured_prompt.py`），它们锁的是**每行目标的渲染格式**。
    把表头放进清单体会让这 8 条断言全红；而表头本来描述的就是「整段清单」，
    放在段标题行上语义更准，也不动那 8 条断言。

    **统计的是索引全量，不是截断后的条数**：模型必须知道「还有没列出来的」。
    """
    targets = {key: _as_target(value) for key, value in index.items()}
    if not targets:
        return ""
    function_total = sum(1 for kind, _ in targets if kind == "function")
    point_total = len(targets) - function_total
    return f"共 {len(targets)} 条：功能 {function_total} 条 / 功能点 {point_total} 条"


def render_baseline_brief(
    index: Mapping[tuple[str, int], BaselineTarget | str],
    *,
    max_chars: int | None = None,
) -> str:
    """把基线索引渲染成给模型看的清单（**只渲染目标行，不含表头**）。

    每行一条：`- 功能#10094 用户扫码登录 —— 包含用户名/密码，仅支持手机号`。
    规模摘要由 `baseline_summary()` 给出，挂在 `## 可对照的基线目标` 段标题上。

    排序按 `(target_type, target_id)`——同一次分析里渲染结果必须稳定，
    否则 Prompt 不可复现，问题无法复现。

    清单过长时截断，并注明省略了多少条：让模型知道「还有没列出来的」，
    比让它以为「基线就这么多」诚实。**省略行还必须明确「未列出的目标不得输出结论」**，
    否则模型会去猜未列出的 id（猜出来的全被越界丢弃）。

    **省略行也算在预算内**：`max_chars * 比例` 是这份清单的上限，
    放不下省略行就再让出一条目标，直到整份清单不超预算。
    """
    if not index:
        return ""

    targets = {key: _as_target(value) for key, value in index.items()}
    lines = [
        _target_line(target_type, target_id, target)
        for (target_type, target_id), target in sorted(targets.items())
    ]

    if max_chars is None:
        return "\n".join(lines)

    budget = max(0, int(max_chars * _brief_ratio(targets)))
    kept: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + 1
        if used + cost > budget:
            break
        kept.append(line)
        used += cost
    # 预算小到连一行都放不下时（max_chars 配得小 / 描述很长），
    # 至少保住第一条的「类型#id 名字」——id 与名字是模型唯一必须知道的
    # 东西，描述可以让步。否则清单整个消失，模型无从下手。
    if not kept and lines:
        head = lines[0].split(" —— ")[0]
        keep_chars = min(len(head), budget)
        if keep_chars > 0:
            kept.append(head[:keep_chars])
            used = keep_chars
    omitted = len(lines) - len(kept)
    if omitted:
        note = OMITTED_NOTE_TEMPLATE.format(omitted=omitted)
        if not kept:
            return note
        while kept and used + len(note) + 1 > budget:
            used -= len(kept.pop()) + 1
            omitted += 1
            note = OMITTED_NOTE_TEMPLATE.format(omitted=omitted)
        if used + len(note) + 1 > budget:
            return note
        kept.append(note)
    return "\n".join(kept)


def build_prompt_prefix(
    template: PromptTemplate,
    chapter_title: str,
    *,
    baseline_brief: str = "",
    baseline_summary: str = "",
    context_constraint: str = "",
) -> str:
    """Prompt 里「章节正文之前」的那一整段（AC-78 / AC-280 / AC-281）。

    顺序写死，不能换：

        template.user_prompt
          → 判定硬约束（6 条，仅在有清单时）
          → ## 可对照的基线目标（共 N 条：功能 a / 功能点 b）
          → 清单
          → 上下文使用约束（14 期 T223，仅在有上下文块时）
          → ## 章节：<title>

    **硬约束只在有清单时追加**：没有清单就没有「清单约束」可言，
    且不传清单的组装结果必须与改造前逐字节一致（既有兼容断言依赖）。

    **规模摘要在段标题上、不在清单体里**：清单体有两组「逐字节相同」的冻结断言
    （12.6 / 12.7），表头放进去会全红；而表头描述的是整段清单，放标题更准。

    **上下文约束是纯追加**（14 期 T223）：默认空串时本函数的输出与改造前
    **逐字节一致**——`context_constraint` 非空时它插在清单段之后、
    `## 章节：` 之前（上游 §5.4.2 约束 4：加在 `MATCH_CONSTRAINTS` 之后）。

    单独抽成函数是为了让 `engine` 的「超长截断」告警算得准——
    这段之前由引擎自己用几个 `len(...)` 拼，加入约束后会少算 300+ 字符。
    """
    prefix = template.user_prompt
    if baseline_brief:
        prefix += MATCH_CONSTRAINTS
        title = "## 可对照的基线目标"
        if baseline_summary:
            title += f"（{baseline_summary}）"
        prefix += f"\n\n{title}\n{baseline_brief}"
    if context_constraint:
        prefix += context_constraint
    prefix += f"\n\n## 章节：{chapter_title}\n"
    return prefix


def build_user_prompt(
    template: PromptTemplate,
    chapter: DocumentChapter,
    *,
    max_chars: int | None = None,
    baseline_brief: str = "",
    baseline_summary: str = "",
    context_block: str = "",
    context_constraint: str = "",
    body: str | None = None,
    body_note: str = "",
) -> str:
    """组装用户提示词；超长时只截断正文。

    前缀（模板正文 + 硬约束 + 基线清单 + 章节标题）保持不变，这样 AC-78 的
    「user 以模板 user_prompt 开头」在截断场景下依然成立。

    **上下文块追加在正文之后**（14 期 T223，上游 §5.4.2 约束 1）：
    前缀段落顺序逐字不动，既有冻结断言不受影响。

    **`context_block` 为空 → 返回值与改造前逐字节一致**（上游 §5.4.2 约束 2）。

    **`context_constraint` 与 `context_block` 联动**：
    没有上下文块时**丢弃**约束段——否则 prompt 里会出现「有约束、没上下文」，
    模型会以为有参考内容却找不到。

    **14 期 T225：`body` 覆盖正文**——切块后送的是「块正文」而不是
    `chapter.content`。`body` 为 `None` 时用 `chapter.content`，
    **逐字节行为与改造前一致**（普通章节根本不走这条路）。

    **`body_note` 插在正文之前**（块标记）：告诉模型这是本章的第几块。
    """
    effective_constraint = context_constraint if context_block else ""
    prefix = build_prompt_prefix(
        template,
        chapter.title,
        baseline_brief=baseline_brief,
        baseline_summary=baseline_summary,
        context_constraint=effective_constraint,
    )
    content = chapter.content if body is None else body
    if body_note:
        content = f"{body_note}\n{content}"
    if max_chars is None or len(prefix) + len(content) <= max_chars:
        base = f"{prefix}{content}"
    else:
        remaining = max(0, max_chars - len(prefix))
        base = f"{prefix}{content[:remaining]}"
    if not context_block:
        return base
    return f"{base}{BLOCK_SEPARATOR}{context_block}"


def render_context_titles(titles: Sequence[str]) -> str:
    """渲染「引用章节标题列表」（14 期 T225 · 第 2 块起）。

    **只给标题，不给摘录**（上游 §5.4.5 / §5.4.7）：
    摘录只进第一块——每块都带一遍摘录会把正文挤没，
    而后续块真正需要的只是「本块涉及哪些章节」。

    **去重且保序**：同一个章节可能被多条边引用，
    重复列出来只会占预算。

    **空列表 → 空串**（没有上下文就没有这一段，
    与「有上下文块才拼约束」的联动口径一致）。
    """
    unique: list[str] = []
    for title in titles:
        text = title.strip()
        if text and text not in unique:
            unique.append(text)
    if not unique:
        return ""
    lines = [CONTEXT_TITLES_HEADER]
    lines.extend(f"- {title}" for title in unique)
    return "\n".join(lines)


def baseline_index(
    session: Session, *, project_id: int
) -> dict[tuple[str, int], BaselineTarget]:
    """当前结构的 `(target_type, target_id) → BaselineTarget` 索引。

    与快照冻结口径一致：归档模块及其下功能、功能点都不参与。
    这份索引就是 AC-79 的判定依据——目标不在索引里即越界。

    **key 集合与改造前完全一致**，只是 value 从纯名字变成
    「名字 + 描述 + 三个结构化字段」，所以越界判定、审核驳回过滤等逻辑都不受影响。
    """
    module_ids = list(
        session.scalars(
            select(BaselineModule.id).where(
                BaselineModule.project_id == project_id,
                BaselineModule.status == "active",
            )
        )
    )
    if not module_ids:
        return {}

    functions = session.execute(
        select(
            BaselineFunction.id,
            BaselineFunction.name,
            BaselineFunction.description,
            BaselineFunction.ui_elements,
            BaselineFunction.constraints,
            BaselineFunction.expected_results,
            BaselineFunction.function_desc,
            BaselineFunction.api_info,
        ).where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(module_ids),
        )
    ).all()
    index: dict[tuple[str, int], BaselineTarget] = {
        ("function", function_id): BaselineTarget(
            name=name,
            description=description,
            ui_elements=ui_elements,
            constraints=constraints,
            expected_results=expected_results,
            function_desc=function_desc,
            api_info=api_info,
        )
        for (
            function_id,
            name,
            description,
            ui_elements,
            constraints,
            expected_results,
            function_desc,
            api_info,
        ) in functions
    }

    function_ids = [row[0] for row in functions]
    if function_ids:
        points = session.execute(
            select(
                BaselineFeaturePoint.id,
                BaselineFeaturePoint.name,
                BaselineFeaturePoint.description,
                BaselineFeaturePoint.ui_elements,
                BaselineFeaturePoint.constraints,
                BaselineFeaturePoint.expected_results,
                BaselineFeaturePoint.function_desc,
                BaselineFeaturePoint.api_info,
            ).where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFeaturePoint.function_id.in_(function_ids),
            )
        ).all()
        index.update(
            {
                ("feature_point", point_id): BaselineTarget(
                    name=name,
                    description=description,
                    ui_elements=ui_elements,
                    constraints=constraints,
                    expected_results=expected_results,
                    function_desc=function_desc,
                    api_info=api_info,
                )
                for (
                    point_id,
                    name,
                    description,
                    ui_elements,
                    constraints,
                    expected_results,
                    function_desc,
                    api_info,
                ) in points
            }
        )

    # 分点审核生效集合（AC-137）：项目有过已批准的审核轮次时，
    # 被驳回的节点**不再喂给模型**；没有轮次则保持原有全量口径。
    approved = approved_entities(session, project_id)
    if approved is not None:
        index = {key: target for key, target in index.items() if key in approved}
    return index


def baseline_parents(
    session: Session, *, project_id: int
) -> dict[tuple[str, int], tuple[ParentContext, ...]]:
    """目标的上级上下文：`(target_type, target_id) → (所属功能?, 所属模块)`。

    与 `baseline_index` 同口径：归档模块及其下功能 / 功能点都不参与；
    项目有过已批准的审核轮次时，被驳回的节点也一并出局（AC-137）。

    返回的每个功能点带**两级**（所属功能 + 所属模块），功能只带一级（所属模块）。
    这里只 import `app.baselines.approval`，**不 import `app.baselines.service`**——
    否则会形成 `service → derive → incremental.context → service` 的循环依赖。
    """
    modules = session.execute(
        select(BaselineModule.id, BaselineModule.name, BaselineModule.description).where(
            BaselineModule.project_id == project_id,
            BaselineModule.status == "active",
        )
    ).all()
    if not modules:
        return {}
    module_info = {
        module_id: ParentContext(label="所属模块", name=name, description=description)
        for module_id, name, description in modules
    }
    module_ids = list(module_info)

    functions = session.execute(
        select(
            BaselineFunction.id,
            BaselineFunction.module_id,
            BaselineFunction.name,
            BaselineFunction.description,
        ).where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(module_ids),
        )
    ).all()

    parents: dict[tuple[str, int], tuple[ParentContext, ...]] = {}
    function_info: dict[int, ParentContext] = {}
    function_module: dict[int, int] = {}
    for function_id, module_id, name, description in functions:
        function_info[function_id] = ParentContext(
            label="所属功能", name=name, description=description
        )
        function_module[function_id] = module_id
        parents[("function", function_id)] = (module_info[module_id],)

    function_ids = list(function_info)
    if function_ids:
        points = session.execute(
            select(BaselineFeaturePoint.id, BaselineFeaturePoint.function_id).where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFeaturePoint.function_id.in_(function_ids),
            )
        ).all()
        for point_id, function_id in points:
            parents[("feature_point", point_id)] = (
                function_info[function_id],
                module_info[function_module[function_id]],
            )

    # 分点审核生效集合（AC-137）：口径与 `baseline_index` 保持一致。
    approved = approved_entities(session, project_id)
    if approved is not None:
        parents = {key: value for key, value in parents.items() if key in approved}
    return parents


__all__ = [
    "BASELINE_BRIEF_MAX_RATIO",
    "BASELINE_BRIEF_MAX_RATIO_WITH_DESC",
    "BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED",
    "BLOCK_SEPARATOR",
    "CHUNK_MARKER_TEMPLATE",
    "CONTEXT_CONSTRAINT",
    "CONTEXT_HEADER",
    "CONTEXT_TITLES_HEADER",
    "MATCH_CONSTRAINTS",
    "OMITTED_NOTE_TEMPLATE",
    "STRUCTURED_LABELS",
    "BaselineTarget",
    "ParentContext",
    "baseline_index",
    "baseline_parents",
    "baseline_summary",
    "build_prompt_prefix",
    "build_system_prompt",
    "build_user_prompt",
    "render_baseline_brief",
    "render_context_titles",
]
