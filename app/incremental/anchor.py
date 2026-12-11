"""基线侧旧章节正文的定位（15 期 T235 · AC-387）。

**为什么必须单独一个模块**：新链路要回答的是「新需求实体相对**生效基线里的
那个功能**改了什么」，而「那个功能」的旧正文在**基线实体自己的溯源列**里
（`source_version_id` + `source_chapter_id`）。这件事既不是 diff 的活，
也不是引擎的活，单独放一个模块最省事。

**多版本语义（spec §1.5，必须写死）**

> **Diff 是「每个实体各自与自己的来源版本比」，不是「全量对同一版比」。**

同一份基线里，功能 A 可能来自 v1、功能 B 来自 v2。拿统一版本比会让
**老功能全部判「已变化」**（它们的来源章节在旧版里根本不存在）→ 大量假阳性。

**为什么不复用 `_resolve_diff_base_version`**（F13）：那个函数取「同一文档的
`version_no` 更小的最大版本」——它回答的是「这版相对**上版**改了什么」。
新链路问的是「这个需求相对**基线里的那个功能**改了什么」，基准完全不同；
而且那个函数**取不到**「当前基线快照对应的版本」——那永远是目标版本自己。

**目标侧正文从哪来**：目标侧就是**实体所在的那个根章节**的正文——
需求侧实体本来就是从根章节的正文里抽出来的（`match_context.extract_entities`），
所以目标侧不需要「定位」，只需要「带上」。**配对关系因此是**：

```
实体 ←→ 目标侧根章节正文（天然配对）
     ←→ 基线侧旧章节正文（本模块按实体各自的溯源列定位）
```

**定位不到怎么办（AC-387）**：基线实体没有溯源列（`source_version_id IS NULL`）
或溯源章节已被删除 → 该实体**不参与 Diff**，但**仍然进候选清单**
（它是基线里的真实实体，只是不给它「旧文本」而已）。这类实体在结果里标
`diff_source='unavailable'`，并带一个 `unavailable_reason` 说明为什么没有。

**为什么不用「同名章节凑一个」**：手工建的基线实体本来就没有溯源信息，
**没有旧文本可比**。硬造一个（比如拿同名章节凑）会产出**错误的 diff 证据**——
那比没有证据更糟。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.match_prompt import MatchCandidate
from app.incremental.text_diff import diff_text, diff_text_summary
from app.models.baseline import BaselineFeaturePoint, BaselineFunction
from app.models.document import DocumentChapter

# ---------------------------------------------------------------- 口径常量
# `diff_source` 的两个取值。**写进 `diff_excerpt` JSON 里**（表里没有单独列）。
DIFF_SOURCE_AVAILABLE = "available"
DIFF_SOURCE_UNAVAILABLE = "unavailable"

# 定位不到的具体原因（前端能据此给不同的提示文案）
REASON_NO_SOURCE_VERSION = "no_source_version"
REASON_NO_SOURCE_CHAPTER = "no_source_chapter"
REASON_BASELINE_CHAPTER_MISSING = "baseline_chapter_missing"


@dataclass(frozen=True)
class AnchoredCandidate:
    """一个候选基线实体 + 它的「基线侧旧章节正文」。

    | 字段 | 含义 |
    |---|---|
    | `target_type` / `target_id` | 基线实体键（多态） |
    | `source_version_id` / `source_chapter_id` | 实体**自己**的溯源列 |
    | `source_chapter_title` | 溯源章节标题（可能已改名，仅作展示） |
    | `baseline_text` | 基线侧旧章节正文；`diff_source='unavailable'` 时为 `None` |
    | `diff_source` | `available` / `unavailable` |
    | `unavailable_reason` | 定位不到的原因（可用时为 `None`） |
    """

    target_type: str
    target_id: int
    source_version_id: int | None = None
    source_chapter_id: int | None = None
    source_chapter_title: str | None = None
    baseline_text: str | None = None
    diff_source: str = DIFF_SOURCE_AVAILABLE
    unavailable_reason: str | None = None

    @property
    def available(self) -> bool:
        """是否参与 Diff。"""
        return self.diff_source == DIFF_SOURCE_AVAILABLE

    def to_dict(self) -> dict:
        return {
            "target_type": self.target_type,
            "target_id": self.target_id,
            "source_version_id": self.source_version_id,
            "source_chapter_id": self.source_chapter_id,
            "source_chapter_title": self.source_chapter_title,
            "diff_source": self.diff_source,
            "unavailable_reason": self.unavailable_reason,
        }


# ---------------------------------------------------------------- 取数


def _load_source_columns(
    session: Session, keys: Iterable[tuple[str, int]]
) -> dict[tuple[str, int], tuple[int | None, int | None, str | None]]:
    """批量取基线实体自己的溯源列（两次 `IN`，不做 N+1）。

    返回 `(source_version_id, source_chapter_id, source_chapter_title)`。
    """
    keys = list(keys)
    function_ids = [entity_id for kind, entity_id in keys if kind == "function"]
    point_ids = [entity_id for kind, entity_id in keys if kind == "feature_point"]

    sources: dict[tuple[str, int], tuple[int | None, int | None, str | None]] = {}
    if function_ids:
        rows = session.execute(
            select(
                BaselineFunction.id,
                BaselineFunction.source_version_id,
                BaselineFunction.source_chapter_id,
                BaselineFunction.source_chapter_title,
            ).where(BaselineFunction.id.in_(function_ids))
        ).all()
        for entity_id, version_id, chapter_id, title in rows:
            sources[("function", entity_id)] = (version_id, chapter_id, title)
    if point_ids:
        rows = session.execute(
            select(
                BaselineFeaturePoint.id,
                BaselineFeaturePoint.source_version_id,
                BaselineFeaturePoint.source_chapter_id,
                BaselineFeaturePoint.source_chapter_title,
            ).where(BaselineFeaturePoint.id.in_(point_ids))
        ).all()
        for entity_id, version_id, chapter_id, title in rows:
            sources[("feature_point", entity_id)] = (version_id, chapter_id, title)
    return sources


def _load_chapter_texts(
    session: Session, pairs: Iterable[tuple[int, int]]
) -> dict[tuple[int, int], str]:
    """批量取「(版本, 章节) → 正文」。

    **版本与章节必须同时匹配**：章节 id 虽然全局唯一，但只按 id 查会漏掉
    「溯源列写错了版本」这种脏数据——那种数据必须判为「定位不到」。
    """
    pairs = list(pairs)
    if not pairs:
        return {}
    version_ids = {version_id for version_id, _ in pairs}
    chapter_ids = [chapter_id for _, chapter_id in pairs]
    rows = session.execute(
        select(
            DocumentChapter.version_id,
            DocumentChapter.id,
            DocumentChapter.content,
        ).where(
            DocumentChapter.id.in_(chapter_ids),
            DocumentChapter.version_id.in_(version_ids),
        )
    ).all()
    return {(version_id, chapter_id): content for version_id, chapter_id, content in rows}


# ---------------------------------------------------------------- 锚定


def anchor_candidates(
    session: Session, candidates: Sequence[MatchCandidate]
) -> list[AnchoredCandidate]:
    """给每个候选基线实体定位「基线侧旧章节正文」。

    **每个实体各自定位**（多版本语义）：实体 A 来自 v1 就找 v1 的那章，
    实体 B 来自 v2 就找 v2 的那章——**不设「全局基准版本」这个概念**。

    返回顺序与传入的 `candidates` 一致（调用方通常已按
    `(target_type, target_id)` 排好序）。
    """
    candidates = list(candidates)
    if not candidates:
        return []

    sources = _load_source_columns(
        session, [(item.target_type, item.target_id) for item in candidates]
    )

    # 先收集要查的 (版本, 章节) 对，再一次性批量取正文
    wanted: set[tuple[int, int]] = set()
    for item in candidates:
        version_id, chapter_id, _title = sources.get(
            (item.target_type, item.target_id), (None, None, None)
        )
        if version_id is not None and chapter_id is not None:
            wanted.add((int(version_id), int(chapter_id)))
    texts = _load_chapter_texts(session, wanted)

    anchored: list[AnchoredCandidate] = []
    for item in candidates:
        version_id, chapter_id, title = sources.get(
            (item.target_type, item.target_id), (None, None, None)
        )
        if version_id is None:
            anchored.append(
                AnchoredCandidate(
                    target_type=item.target_type,
                    target_id=item.target_id,
                    source_chapter_title=title,
                    diff_source=DIFF_SOURCE_UNAVAILABLE,
                    unavailable_reason=REASON_NO_SOURCE_VERSION,
                )
            )
            continue
        if chapter_id is None:
            anchored.append(
                AnchoredCandidate(
                    target_type=item.target_type,
                    target_id=item.target_id,
                    source_version_id=int(version_id),
                    source_chapter_title=title,
                    diff_source=DIFF_SOURCE_UNAVAILABLE,
                    unavailable_reason=REASON_NO_SOURCE_CHAPTER,
                )
            )
            continue
        text = texts.get((int(version_id), int(chapter_id)))
        if text is None:
            anchored.append(
                AnchoredCandidate(
                    target_type=item.target_type,
                    target_id=item.target_id,
                    source_version_id=int(version_id),
                    source_chapter_id=int(chapter_id),
                    source_chapter_title=title,
                    diff_source=DIFF_SOURCE_UNAVAILABLE,
                    unavailable_reason=REASON_BASELINE_CHAPTER_MISSING,
                )
            )
            continue
        anchored.append(
            AnchoredCandidate(
                target_type=item.target_type,
                target_id=item.target_id,
                source_version_id=int(version_id),
                source_chapter_id=int(chapter_id),
                source_chapter_title=title,
                baseline_text=text,
                diff_source=DIFF_SOURCE_AVAILABLE,
            )
        )
    return anchored


def anchor_by_key(
    session: Session, candidates: Sequence[MatchCandidate]
) -> dict[tuple[str, int], AnchoredCandidate]:
    """按键取锚定结果（调用方按 `(target_type, target_id)` 查）。

    为什么不直接用 `anchor_candidates` 返回的列表：调用方（匹配引擎）
    要把「候选」与「锚定结果」**一一对应**，用键查比按下标查更不容易错位
    （两个列表顺序不一致时按下标查会拿错证据——这种错不会报错，只会静默产出
    错误的 diff）。
    """
    return {
        (item.target_type, item.target_id): item
        for item in anchor_candidates(session, candidates)
    }


# ---------------------------------------------------------------- diff 证据


def build_diff_excerpt(
    anchor: AnchoredCandidate,
    target_text: str | None,
    *,
    text_limit: int,
) -> dict:
    """产出写进 `incremental_match_results.diff_excerpt` 的证据段。

    **定位不到时**（AC-387）：返回 `diff_source='unavailable'` + 原因，
    **不带任何 hunks**——「没有证据」比「假证据」好。

    **定位得到时**：走 `text_diff.diff_text`（超阈值自动降级为段落比对），
    再附一句 `summary`（喂给 Prompt 的「变更摘要」用的就是它）。

    `text_limit` 由调用方从 `system_settings` 读出后传入（读侧兜底在
    `match_config.py`）——本模块**不自己读配置**，保持可单测。
    """
    if not anchor.available:
        return {
            "diff_source": DIFF_SOURCE_UNAVAILABLE,
            "unavailable_reason": anchor.unavailable_reason,
            "hunks": [],
            "segments": [],
            "degraded": False,
            "degraded_reason": None,
            "old_line_count": 0,
            "new_line_count": 0,
            "added_count": 0,
            "removed_count": 0,
            "summary": "",
        }

    result = diff_text(anchor.baseline_text, target_text, text_limit=text_limit)
    payload = result.to_dict()
    payload["diff_source"] = DIFF_SOURCE_AVAILABLE
    payload["unavailable_reason"] = None
    payload["summary"] = diff_text_summary(result)
    return payload


__all__ = [
    "DIFF_SOURCE_AVAILABLE",
    "DIFF_SOURCE_UNAVAILABLE",
    "REASON_BASELINE_CHAPTER_MISSING",
    "REASON_NO_SOURCE_CHAPTER",
    "REASON_NO_SOURCE_VERSION",
    "AnchoredCandidate",
    "anchor_by_key",
    "anchor_candidates",
    "build_diff_excerpt",
]
