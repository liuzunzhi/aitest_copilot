"""第二遍 Prompt 组装（2b-2 按点分治）。

固定形状（spec-phase2 §6.2 / AC-89）：

    user = f"{template.user_prompt}\n\n## 功能点：{name}\n## 局部结论\n{scoped}\n## 关联章节\n{chapters}"

- 目标标签只会是「功能点」或「功能」，第一行是稳定锚点；
- `scoped` 只含该目标及其所辖功能的局部结论，不带其他功能点 id，也不带全量基线；
- `chapters` 只带标题与正文摘要（截断），不带全文。

12.6 期起，锚点行之后还会插进**描述上下文**（锚点行本身一字不改）：

    ## 功能点：提交订单
    ## 目标描述：首页右上角扫一扫图标
    ## 所属功能：账号密码登录 —— 包含用户名/密码/登录按钮，仅支持手机号
    ## 所属模块：账号模块 —— 包含登录、注册、找回密码
    ## 局部结论
    ...

为什么必须带：第二遍**没有基线清单**（只有当前目标的局部结论 + 关联章节），
描述是唯一的业务上下文。只给名字时，模型被问到「这个功能点变了吗」，
却不知道它是什么，只能靠名字猜。
"""

from collections.abc import Iterable

from app.incremental.context import ParentContext
from app.models.incremental import PromptTemplate

TARGET_LABELS = {"feature_point": "功能点", "function": "功能"}

SUMMARY_CHARS = 60

# 描述与结构化字段进 prompt 的长度上限：库里最长 500 字，全量塞进**逐目标**的 prompt
# 会挤掉关联章节摘要（那才是判断证据）。
# 12.7 期起它同时管三个结构化字段的截断长度——**不改名**（既有测试
# `from app.incremental.context2b import MAX_DESCRIPTION_IN_PROMPT` 依赖这个名字）。
MAX_DESCRIPTION_IN_PROMPT = 200


def build_system_prompt(template: PromptTemplate) -> str:
    """系统提示词原样取自数据库模板，不做任何加工。"""
    return template.system_prompt


def _scope_line(label_type: str, chapter_title: str, rationale: str | None) -> str:
    return f"- [{label_type}] {chapter_title}：{rationale or '无'}"


def _chapter_line(title: str, content: str) -> str:
    compact = " ".join((content or "").split())
    if len(compact) > SUMMARY_CHARS:
        compact = f"{compact[:SUMMARY_CHARS]}…"
    return f"- {title}：{compact or '（空）'}"


def _clip_description(description: str | None) -> str:
    """描述截断到 `MAX_DESCRIPTION_IN_PROMPT`，截断时加省略号让模型知道被截了。"""
    if not description:
        return ""
    text = " ".join(description.split())
    if len(text) > MAX_DESCRIPTION_IN_PROMPT:
        return f"{text[:MAX_DESCRIPTION_IN_PROMPT]}…"
    return text


def _description_lines(
    description: str | None,
    parent_context: Iterable[ParentContext],
    structured: Iterable[tuple[str, str]] = (),
) -> str:
    """目标自身描述 + 三个结构化字段 + 所属功能 / 模块上下文的锚点行。

    **三字段为空则该行不出现**——与 12.6 的「无描述则不出现 `## 目标描述：` 行」
    同构。模型看到「约束条件：未填写」会误判成「这个目标没有约束」。
    """
    lines = ""
    own = _clip_description(description)
    if own:
        lines += f"## 目标描述：{own}\n"
    # 12.7 期：三个结构化字段各占一行。
    # **父级上下文不带结构化字段**——父级的作用是定位上下文，不是判断依据；
    # 三层都带四段会让 prompt 长度翻三倍，`max_chars` 一超就截掉关联章节摘要
    # （那才是判断证据）。
    for label, value in structured:
        clipped = _clip_description(value)
        if clipped:
            lines += f"## 目标{label}：{clipped}\n"
    for parent in parent_context:
        line = f"## {parent.label}：{parent.name}"
        parent_description = _clip_description(parent.description)
        if parent_description:
            line += f" —— {parent_description}"
        lines += f"{line}\n"
    return lines


def build_user_prompt(
    template: PromptTemplate,
    *,
    target_label: str,
    name: str,
    scope: Iterable[tuple[str, str, str | None]],
    chapters: Iterable[tuple[str, str]],
    max_chars: int | None = None,
    description: str | None = None,
    parent_context: Iterable[ParentContext] = (),
    structured: Iterable[tuple[str, str]] = (),
) -> str:
    """组装单个目标的第二遍用户提示词。

    `scope` 每项是 `(label_type, chapter_title, rationale)`；
    `chapters` 每项是 `(title, content)`，正文在这里截成摘要。

    `description` / `parent_context` 是 12.6 期新增的可选业务上下文；
    `structured` 是 12.7 期新增的三个结构化字段（`[(label, value)]`）。
    三者都不传时组装结果与改造前**完全一致**（锚点行、局部结论、关联章节都不变）。
    """
    scope_text = "\n".join(_scope_line(*item) for item in scope) or "- 无"
    chapter_text = "\n".join(_chapter_line(*item) for item in chapters) or "- 无"
    prefix = f"{template.user_prompt}\n\n## {target_label}：{name}\n"
    prefix += _description_lines(description, parent_context, structured)
    prefix += f"## 局部结论\n{scope_text}\n## 关联章节\n"
    body = chapter_text
    if max_chars is None or len(prefix) + len(body) <= max_chars:
        return f"{prefix}{body}"
    # 超长只截尾部摘要，锚点与局部结论保持不变
    remaining = max(0, max_chars - len(prefix))
    return f"{prefix}{body[:remaining]}"


__all__ = [
    "MAX_DESCRIPTION_IN_PROMPT",
    "SUMMARY_CHARS",
    "TARGET_LABELS",
    "build_system_prompt",
    "build_user_prompt",
]
