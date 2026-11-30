"""Prompt 组装与基线索引。

组装规则（AC-78）：

    system = template.system_prompt
    user   = f"{template.user_prompt}\n\n## 章节：{chapter.title}\n{chapter.content}"

06 期（T87 真实联调）起，`user` 还会带上**基线清单**：

    user   = f"{template.user_prompt}\n\n## 可对照的基线目标\n{清单}\n\n## 章节：{title}\n{content}"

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
"""

from collections.abc import Mapping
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


@dataclass(frozen=True)
class BaselineTarget:
    """基线目标：名字 + 描述。

    描述是**可选上下文**，不是判定依据——AC-79 的越界丢弃只看
    key 在不在索引里，与描述无关。
    """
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


def _brief_ratio(targets: Mapping[tuple[str, int], BaselineTarget]) -> float:
    """清单的预算比例：清单里有描述就降档。"""
    if any(target.description for target in targets.values()):
        return BASELINE_BRIEF_MAX_RATIO_WITH_DESC
    return BASELINE_BRIEF_MAX_RATIO


def _target_line(target_type: str, target_id: int, target: BaselineTarget) -> str:
    """一行基线目标：`- 功能#10096 名字 —— 描述`。

    描述**追加在名字之后同一行**（不换行另起一段）：
    换行会让描述行插在下一个目标行中间，渲染顺序失控。
    """
    label = "功能" if target_type == "function" else "功能点"
    head = f"- {label}#{target_id} {target.name}"
    if not target.description:
        return f"{head} —— 未填写描述"
    return f"{head} —— {target.description}"


def render_baseline_brief(
    index: Mapping[tuple[str, int], BaselineTarget | str],
    *,
    max_chars: int | None = None,
) -> str:
    """把基线索引渲染成给模型看的清单。

    每行一条：`- 功能#10094 用户扫码登录 —— 包含用户名/密码，仅支持手机号`。

    排序按 `(target_type, target_id)`——同一次分析里渲染结果必须稳定，
    否则 Prompt 不可复现，问题无法复现。

    清单过长时截断，并注明省略了多少条：让模型知道「还有没列出来的」，
    比让它以为「基线就这么多」诚实。
    """
    if not index:
        return ""

    targets = {key: _as_target(value) for key, value in index.items()}
    lines = [
        _target_line(target_type, target_id, target)
        for (target_type, target_id), target in sorted(targets.items())
    ]

    if max_chars is not None:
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
            keep_chars = min(len(head), max_chars)
            kept.append(head[:keep_chars] if keep_chars > 0 else head)
        omitted = len(lines) - len(kept)
        if omitted:
            kept.append(f"- （其余 {omitted} 项基线目标已省略）")
        lines = kept

    return "\n".join(lines)


def build_user_prompt(
    template: PromptTemplate,
    chapter: DocumentChapter,
    *,
    max_chars: int | None = None,
    baseline_brief: str = "",
) -> str:
    """组装用户提示词；超长时只截断正文。

    前缀（模板正文 + 基线清单 + 章节标题）保持不变，这样 AC-78 的
    「user 以模板 user_prompt 开头」在截断场景下依然成立。
    """
    prefix = template.user_prompt
    if baseline_brief:
        prefix += f"\n\n## 可对照的基线目标\n{baseline_brief}"
    prefix += f"\n\n## 章节：{chapter.title}\n"
    if max_chars is None or len(prefix) + len(chapter.content) <= max_chars:
        return f"{prefix}{chapter.content}"
    remaining = max(0, max_chars - len(prefix))
    return f"{prefix}{chapter.content[:remaining]}"


def baseline_index(
    session: Session, *, project_id: int
) -> dict[tuple[str, int], BaselineTarget]:
    """当前结构的 `(target_type, target_id) → BaselineTarget` 索引。

    与快照冻结口径一致：归档模块及其下功能、功能点都不参与。
    这份索引就是 AC-79 的判定依据——目标不在索引里即越界。

    **key 集合与改造前完全一致**，只是 value 从纯名字变成「名字 + 描述」，
    所以越界判定、审核驳回过滤等逻辑都不受影响。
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
        ).where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(module_ids),
        )
    ).all()
    index: dict[tuple[str, int], BaselineTarget] = {
        ("function", function_id): BaselineTarget(name=name, description=description)
        for function_id, name, description in functions
    }

    function_ids = [function_id for function_id, _, _ in functions]
    if function_ids:
        points = session.execute(
            select(
                BaselineFeaturePoint.id,
                BaselineFeaturePoint.name,
                BaselineFeaturePoint.description,
            ).where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFeaturePoint.function_id.in_(function_ids),
            )
        ).all()
        index.update(
            {
                ("feature_point", point_id): BaselineTarget(
                    name=name, description=description
                )
                for point_id, name, description in points
            }
        )

    # 分点审核生效集合（AC-137）：项目有过已批准的审核轮次时，
    # 被驳回的节点**不再喂给模型**；没有轮次则保持原有全量口径。
    approved = approved_entities(session, project_id)
    if approved is not None:
        index = {key: target for key, target in index.items() if key in approved}
    return index


__all__ = [
    "BASELINE_BRIEF_MAX_RATIO",
    "BASELINE_BRIEF_MAX_RATIO_WITH_DESC",
    "BaselineTarget",
    "baseline_index",
    "build_system_prompt",
    "build_user_prompt",
    "render_baseline_brief",
]
