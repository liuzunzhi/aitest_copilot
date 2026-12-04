"""T194 · 种子提取（AC-301 + 草稿 / 手动 / 历史三通道）。

**种子是「变更源」，不是「被牵连实体」**（spec §3.1）：
标签属于基线实体，章节本身没有标签。所以种子的判定依据是
「该章节里有没有带 changed / affected 的实体（或待处理的 new 草稿）」。

四个通道各自的边界：

| 通道 | 条件 | 不该进来的 |
|---|---|---|
| 结论 | 本分析 `status='active'` 且标签 changed / affected | `unchanged`、已归档结论 |
| 草稿 | 本分析 `status='pending'`、有 `source_chapter_id`、标签非 unchanged | 无章节归属、`unchanged`、已采纳 / 已丢弃 |
| 手动 | 章节属于当前文档版本 | 跨版本 / 不存在的 id（**静默忽略**，不抛异常） |
| 历史 | 同版本、`succeeded` / `partial` 的其他分析的 active 结论 | `include_history=False` 时全部不进 |
"""

import uuid

import pytest
from sqlalchemy.orm import Session

from app.incremental.impact import _seed_chapters
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.document import DocumentChapter, DocumentVersion
from app.models.incremental import IncrementalAnalysis
from tests.incremental import helpers as H

CHAPTERS = [("1 登录", "账号密码登录。"), ("2 支付", "支付回调处理。"), ("3 退款", "退款审核。")]


def _chain(db: Session) -> dict:
    return H.build_chain(db, chapters=CHAPTERS)


def _analysis(db: Session, chain: dict, *, status: str = "succeeded") -> IncrementalAnalysis:
    return H.make_analysis(db, chain, status=status)


def _conclusion(
    db: Session,
    analysis: IncrementalAnalysis,
    chapter,
    *,
    label_type: str = "changed",
    status: str = "active",
    target_id: int = 1,
):
    row = H.make_conclusion(
        db,
        analysis,
        chapter_id=chapter.id,
        target_type="function",
        target_id=target_id,
        label_type=label_type,
    )
    if status != "active":
        row.status = status
        db.flush()
    return row


def _draft(
    db: Session,
    analysis: IncrementalAnalysis,
    *,
    chapter=None,
    label_type: str = "new",
    status: str = "pending",
) -> BaselineNewDraft:
    draft = BaselineNewDraft(
        project_id=analysis.project_id,
        analysis_id=analysis.id,
        document_id=analysis.document_id,
        document_version_id=analysis.document_version_id,
        source_chapter_id=chapter.id if chapter is not None else None,
        source_chapter_title=chapter.title if chapter is not None else None,
        entity_type="feature_point",
        name=f"退款审核-{uuid.uuid4().hex[:6]}",
        label_type=label_type,
        source="first_pass",
        status=status,
        created_by=analysis.created_by,
    )
    db.add(draft)
    db.flush()
    return draft


def _seeds(db: Session, analysis: IncrementalAnalysis, **kwargs):
    return _seed_chapters(db, analysis=analysis, **kwargs)


# ------------------------------------------------------------------ 结论通道


def test_ac_301_only_changed_and_affected_become_seeds(db: Session):
    """AC-301：`changed` / `affected` 进种子，`unchanged` 不进。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second, third = chain["chapters"]
    _conclusion(db, analysis, first, label_type="changed")
    _conclusion(db, analysis, second, label_type="affected")
    _conclusion(db, analysis, third, label_type="unchanged")

    seeds = _seeds(db, analysis)

    assert [seed.chapter_id for seed in seeds] == [first.id, second.id]
    assert all(seed.source == "analysis" for seed in seeds)
    assert seeds[0].labels == ("changed",)
    assert seeds[1].labels == ("affected",)
    assert seeds[0].chapter_title == "1 登录"


def test_archived_conclusion_is_not_seed(db: Session):
    """已归档的结论不算本轮变更（T193 的 `status` 列）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    _conclusion(db, analysis, first, label_type="changed", status="archived")

    assert _seeds(db, analysis) == []


def test_conclusion_from_other_analysis_is_not_seed(db: Session):
    """别的分析的结论默认不进种子（只有 include_history=True 才进）。"""
    chain = _chain(db)
    mine = _analysis(db, chain)
    other = _analysis(db, chain)
    _conclusion(db, other, chain["chapters"][0], label_type="changed")

    assert _seeds(db, mine) == []


# ------------------------------------------------------------------ 草稿通道


def test_draft_with_chapter_becomes_seed(db: Session):
    """草稿带 `source_chapter_id` → 章节进种子，`source='draft'`。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    second = chain["chapters"][1]
    _draft(db, analysis, chapter=second, label_type="new")

    seeds = _seeds(db, analysis)

    assert len(seeds) == 1
    assert seeds[0].chapter_id == second.id
    assert seeds[0].source == "draft"
    assert seeds[0].labels == ("new",)


def test_draft_without_chapter_is_not_seed(db: Session):
    """草稿没有章节归属（第二遍产出）→ 不进种子（F18）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    _draft(db, analysis, chapter=None, label_type="new")

    assert _seeds(db, analysis) == []


def test_unchanged_draft_is_not_seed(db: Session):
    """草稿标签是 `unchanged` → 不是变更源，不进种子。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    _draft(db, analysis, chapter=chain["chapters"][0], label_type="unchanged")

    assert _seeds(db, analysis) == []


def test_adopted_or_skipped_draft_is_not_seed(db: Session):
    """已采纳 / 已丢弃的草稿不再贡献种子（只有 pending 才是待办）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    _draft(db, analysis, chapter=first, status="adopted")
    _draft(db, analysis, chapter=first, status="skipped")

    assert _seeds(db, analysis) == []


# ------------------------------------------------------------------ 手动通道


def test_manual_chapter_becomes_seed(db: Session):
    """手动勾选的章节进种子，`source='manual'`，没有标签。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    third = chain["chapters"][2]

    seeds = _seeds(db, analysis, manual_chapter_ids=[third.id])

    assert len(seeds) == 1
    assert seeds[0].chapter_id == third.id
    assert seeds[0].source == "manual"
    assert seeds[0].labels == ()


def test_manual_invalid_chapter_is_silently_ignored(db: Session):
    """非法 chapter_id（不存在 / 跨版本 / 非数字）→ 静默忽略，不抛异常。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)

    # 不存在的 id、另一个版本的章节、非数字串
    _, _, other_chapters = H.make_document_version(
        db, chain["project"], chain["admin"], chapters=[("别的文档", "正文")]
    )
    seeds = _seeds(
        db,
        analysis,
        manual_chapter_ids=[999_999, other_chapters[0].id, "abc", None],
    )

    assert seeds == []


def test_manual_wins_over_analysis_and_labels_are_merged(db: Session):
    """同章被手动 + 结论同时命中 → `source='manual'`，标签取并集。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    _conclusion(db, analysis, first, label_type="changed")

    seeds = _seeds(db, analysis, manual_chapter_ids=[first.id])

    assert len(seeds) == 1
    assert seeds[0].source == "manual"
    assert seeds[0].labels == ("changed",)  # 手动无标签，并集仍是结论的那个


def test_draft_wins_over_analysis(db: Session):
    """同章被草稿 + 结论同时命中 → `draft` 优先于 `analysis`，标签并集。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    second = chain["chapters"][1]
    _conclusion(db, analysis, second, label_type="affected")
    _draft(db, analysis, chapter=second, label_type="new")

    seeds = _seeds(db, analysis)

    assert len(seeds) == 1
    assert seeds[0].source == "draft"
    assert seeds[0].labels == ("affected", "new")


# ------------------------------------------------------------------ 历史通道


def test_history_is_off_by_default(db: Session):
    """`include_history=False`（默认）→ 其他分析的结论不进种子。"""
    chain = _chain(db)
    mine = _analysis(db, chain)
    other = _analysis(db, chain)
    _conclusion(db, other, chain["chapters"][1], label_type="changed")

    assert _seeds(db, mine) == []


def test_history_is_included_when_switched_on(db: Session):
    """`include_history=True` → 同版本其他分析的 active 结论进种子。"""
    chain = _chain(db)
    mine = _analysis(db, chain)
    other = _analysis(db, chain)
    _conclusion(db, other, chain["chapters"][1], label_type="changed")

    seeds = _seeds(db, mine, include_history=True)

    assert len(seeds) == 1
    assert seeds[0].chapter_id == chain["chapters"][1].id
    assert seeds[0].source == "history"


def test_history_only_counts_succeeded_or_partial(db: Session):
    """失败 / 运行中的历史分析不并入（只有 succeeded / partial 才有有效结论）。"""
    chain = _chain(db)
    mine = _analysis(db, chain)
    failed = _analysis(db, chain, status="failed")
    _conclusion(db, failed, chain["chapters"][0], label_type="changed")

    assert _seeds(db, mine, include_history=True) == []


def test_history_only_same_document_version(db: Session):
    """历史通道只看**同一个文档版本**：别的版本的分析不并入。

    `helpers.make_document_version` 不支持追加到已有文档，这里手工造 v2
    （同文档只能有一个 active 版本，所以 v2 用 `pending`）。
    """
    chain = _chain(db)
    mine = _analysis(db, chain)
    other_version = DocumentVersion(
        document_id=chain["document"].id,
        version_no=2,
        status="pending",
        file_name="旧版.md",
        file_path="var/uploads/old.md",
        file_size=16,
        sha256="b" * 64,
        chapter_count=1,
        uploaded_by=chain["admin"].id,
    )
    db.add(other_version)
    db.flush()
    other_chapter = DocumentChapter(
        version_id=other_version.id,
        parent_id=None,
        seq=1,
        level=1,
        title="1 旧版",
        content="旧版正文",
        char_count=4,
    )
    db.add(other_chapter)
    db.flush()
    other_analysis = IncrementalAnalysis(
        project_id=chain["project"].id,
        template_id=chain["template"].id,
        template_version=chain["template"].version_no,
        baseline_revision_id=chain["revision"].id,
        document_id=chain["document"].id,
        document_version_id=other_version.id,
        status="succeeded",
        created_by=chain["admin"].id,
    )
    db.add(other_analysis)
    db.flush()
    _conclusion(db, other_analysis, other_chapter, label_type="changed")

    assert _seeds(db, mine, include_history=True) == []


# ------------------------------------------------------------------ 综合


def test_seeds_are_sorted_and_deduplicated(db: Session):
    """种子按章节 id 升序、同章只一行（四通道合并后去重）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second, third = chain["chapters"]
    _conclusion(db, analysis, third, label_type="changed")
    _conclusion(db, analysis, first, label_type="affected")
    _draft(db, analysis, chapter=second, label_type="new")

    seeds = _seeds(db, analysis)

    assert [seed.chapter_id for seed in seeds] == [first.id, second.id, third.id]


def test_empty_analysis_returns_no_seed(db: Session):
    """没有任何结论 / 草稿 → 空种子集合（不是报错）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)

    assert _seeds(db, analysis) == []
