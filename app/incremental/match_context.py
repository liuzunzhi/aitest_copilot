"""需求侧实体抽取 + 候选基线清单装配（15 期 T234）。

**需求侧实体怎么抽（规则抽取，不额外调模型）**

新链路每次分析要回答「这条新需求相对基线的哪个功能改了什么」。
需求侧的「实体」= **章节里的命中段落**：按行切开，剥掉列表符号 / 编号 /
标题井号，太短的（< 4 字，多是「登录」这种标签词或表格残片）跳过，
同一实体名在多个章节出现只留**首次出现**那一条（P1-5 裁决：
唯一键不含 `root_chapter_id`，跨章重复只落一行）。

**为什么不做「一次模型抽取全部实体」**：那会多一类 Prompt 契约、
多一条 `MockProvider` 分支、多一轮失败面；而匹配本身已经是逐实体调用，
把实体抽取做成确定性规则，处理 100 条实体的成本就是纯 CPU。

**候选基线清单怎么来（复用旧链路的既有口径，不新写过滤）**

- 实体集合与「审核驳回 / 归档模块」过滤：直接用
  `context.baseline_index`（12.10 期修好的 `approved_entities` 口径）；
- 所属功能 / 所属模块：直接用 `context.baseline_parents`；
- 溯源章节：读基线实体自己的 `source_chapter_title`（查不到时降级成
  `章节 #id`，与前端拼可读链的口径一致）。

**入口类 / 运维侧词标记**：由 `match_prompt.make_candidate` 在装配阶段算好
（词表定义在 `match_prompt.py`，与 L2 护栏同源）。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.context import BaselineTarget, baseline_index, baseline_parents
from app.incremental.match_prompt import MatchCandidate, RequirementEntity, make_candidate
from app.models.baseline import BaselineFeaturePoint, BaselineFunction

# 实体名太短基本不是「功能实体」：标签词、表格残片、单个动词
MIN_ENTITY_NAME_LENGTH = 4
# 实体名上限（`incremental_match_results.entity_name` 是 VARCHAR(255)，
# 但 Prompt 里一条实体占一行，太长会把候选清单挤下去）
ENTITY_NAME_MAX_LENGTH = 60

# 行首的列表符号 / 编号 / 标题井号：`- xxx`、`1. xxx`、`2.1 xxx`、`（2）xxx`、`三、xxx`、`## xxx`
_LEADING_NOISE = re.compile(
    r"^(?:#+\s*|[-*•·+]\s*|[0-9]+(?:\.[0-9]+)+[.、)]?\s*"
    r"|[0-9]+[.、)]\s*|[（(][0-9]+[)）]\s*|[一二三四五六七八九十]+[、.]\s*)+"
)


@dataclass(frozen=True)
class ChapterInput:
    """一个**勾选的分析根章节**：正文 + 该章的 diff 摘要（可为空）。

    `diff_summary` 是 `text_diff.diff_text_summary` 的产物；
    定位不到基线侧正文（AC-387）或走降级路径时仍可能有值，
    没有就为空字符串——空则 Prompt 里整行不出现。
    """

    chapter_id: int
    title: str
    text: str
    diff_summary: str = ""


def normalize_entity_name(line: str) -> str:
    """去掉行首列表符号 / 编号 / 标题井号，压平空白并截断。"""
    text = _LEADING_NOISE.sub("", line.strip())
    text = " ".join(text.split())
    if len(text) > ENTITY_NAME_MAX_LENGTH:
        text = f"{text[:ENTITY_NAME_MAX_LENGTH]}…"
    return text


def _looks_like_text(name: str) -> bool:
    """至少含一个中文字或字母数字，避免纯标点 / 纯符号被当成实体。"""
    return any(char.isalnum() or "\u4e00" <= char <= "\u9fff" for char in name)


def extract_entities(
    chapters: Iterable[ChapterInput],
    *,
    min_name_length: int = MIN_ENTITY_NAME_LENGTH,
) -> list[RequirementEntity]:
    """从勾选章节里抽取需求侧实体（确定性顺序，跨章按名字去重）。

    同一实体名在多个章节出现时只保留**第一次**出现的那条，
    `chapter_id` 即该实体首次出现的根章节（P1-5：这就是 `root_chapter_id`）。
    """
    seen: set[tuple[str, str]] = set()
    entities: list[RequirementEntity] = []
    for chapter in chapters:
        for raw_line in (chapter.text or "").splitlines():
            name = normalize_entity_name(raw_line)
            if len(name) < min_name_length or not _looks_like_text(name):
                continue
            key = ("function", name)
            if key in seen:
                continue
            seen.add(key)
            entities.append(
                RequirementEntity(
                    entity_type="function",
                    name=name,
                    chapter_id=chapter.chapter_id,
                    chapter_title=chapter.title,
                    # 摘录就是这一行本身；行内多余空白压平（Prompt 里一条一行）
                    excerpt=" ".join(raw_line.split()),
                    diff_summary=chapter.diff_summary,
                )
            )
    return entities


def _candidate_description(target: BaselineTarget) -> str:
    """候选的描述文本：**结构化三字段优先**，全空才回退 `description`。

    12.7 期把 `description` 降级成「补充说明」后，约束条件 / 预期结果
    才是判断「参数阈值类改动」的关键证据；全空时再退回描述，
    保证存量对象（未补录三字段）仍然有上下文。
    """
    parts = [
        value
        for value in (target.ui_elements, target.constraints, target.expected_results)
        if value
    ]
    if parts:
        return "；".join(parts)
    return target.description or ""


def _parent_names(parents: Iterable) -> tuple[str, str]:
    """把 `baseline_parents` 的上下文拆成 `(所属功能, 所属模块)`（缺失为空串）。"""
    function_name = ""
    module_name = ""
    for parent in parents:
        if getattr(parent, "label", "") == "所属功能":
            function_name = parent.name
        elif getattr(parent, "label", "") == "所属模块":
            module_name = parent.name
    return function_name, module_name


def _source_chapters(
    session: Session, keys: Iterable[tuple[str, int]]
) -> dict[tuple[str, int], str]:
    """批量查基线实体自己的溯源章节（两次 `IN`，不做 N+1）。"""
    function_ids = [entity_id for kind, entity_id in keys if kind == "function"]
    point_ids = [entity_id for kind, entity_id in keys if kind == "feature_point"]

    sources: dict[tuple[str, int], str] = {}
    if function_ids:
        rows = session.execute(
            select(
                BaselineFunction.id,
                BaselineFunction.source_chapter_title,
                BaselineFunction.source_chapter_id,
            ).where(BaselineFunction.id.in_(function_ids))
        ).all()
        for entity_id, title, chapter_id in rows:
            sources[("function", entity_id)] = title or (
                f"章节 #{chapter_id}" if chapter_id is not None else ""
            )
    if point_ids:
        rows = session.execute(
            select(
                BaselineFeaturePoint.id,
                BaselineFeaturePoint.source_chapter_title,
                BaselineFeaturePoint.source_chapter_id,
            ).where(BaselineFeaturePoint.id.in_(point_ids))
        ).all()
        for entity_id, title, chapter_id in rows:
            sources[("feature_point", entity_id)] = title or (
                f"章节 #{chapter_id}" if chapter_id is not None else ""
            )
    return sources


def build_candidates(session: Session, *, project_id: int) -> list[MatchCandidate]:
    """装配候选基线清单（按 `(target_type, target_id)` 确定性排序）。"""
    index = baseline_index(session, project_id=project_id)
    if not index:
        return []
    parents = baseline_parents(session, project_id=project_id)
    sources = _source_chapters(session, index.keys())

    candidates = []
    for (target_type, target_id), target in index.items():
        function_name, module_name = _parent_names(parents.get((target_type, target_id), ()))
        candidates.append(
            make_candidate(
                target_type=target_type,
                target_id=target_id,
                name=target.name,
                description=_candidate_description(target),
                function_name=function_name,
                module_name=module_name,
                source_chapter=sources.get((target_type, target_id), ""),
            )
        )
    candidates.sort(key=lambda item: (item.target_type, item.target_id))
    return candidates


__all__ = [
    "ENTITY_NAME_MAX_LENGTH",
    "MIN_ENTITY_NAME_LENGTH",
    "ChapterInput",
    "build_candidates",
    "extract_entities",
    "normalize_entity_name",
]
