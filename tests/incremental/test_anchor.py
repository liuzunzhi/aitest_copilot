"""基线侧旧章节定位（15 期 T235 · AC-387）。

| AC | 内容 |
|---|---|
| AC-387 | 基线实体**没有溯源列**（`source_version_id` / `source_chapter_id` 为空）→ 该实体**不参与 Diff**，但**仍然进候选清单**，结果里标 `diff_source='unavailable'` |

**这个文件守什么**

1. **多版本语义**（spec §1.5）：功能 A 来自 v1、功能 B 来自 v2 → **各找各的**，
   绝不拿统一版本比（那会让老功能全部判「已变化」）。
2. **定位不到的三种原因分开标**（无来源版本 / 无来源章节 / 来源章节已被删），
   前端据此给不同提示。
3. **定位不到也照样进候选清单**（AC-387 的后半句）——实体是基线里的真实实体，
   只是不给它旧文本而已。
4. **diff 证据段**：定位得到时有 hunks + summary；定位不到时**不带任何 hunks**
   （「没有证据」比「假证据」好）。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.anchor import (
    DIFF_SOURCE_AVAILABLE,
    DIFF_SOURCE_UNAVAILABLE,
    REASON_BASELINE_CHAPTER_MISSING,
    REASON_NO_SOURCE_CHAPTER,
    REASON_NO_SOURCE_VERSION,
    anchor_by_key,
    anchor_candidates,
    build_diff_excerpt,
)
from app.incremental.match_prompt import make_candidate
from app.incremental.text_diff import DEFAULT_DIFF_TEXT_LIMIT
from app.models.document import DocumentChapter
from tests.incremental.helpers import (
    add_version,
    make_document_version,
    make_function,
    make_project,
    make_user,
)


def _candidate(target_type: str, target_id: int, name: str = "候选"):
    return make_candidate(target_type=target_type, target_id=target_id, name=name)


def _set_source(row, *, version_id=None, chapter_id=None, title=None):
    row.source_version_id = version_id
    row.source_chapter_id = chapter_id
    row.source_chapter_title = title
    return row


# ---------------------------------------------------------------- 定位
def test_ac_387_entity_without_source_is_unavailable(db: Session):
    """基线实体没有溯源列 → 不参与 Diff，标 `unavailable`。"""
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )

    assert len(anchored) == 1
    item = anchored[0]
    assert item.diff_source == DIFF_SOURCE_UNAVAILABLE
    assert item.unavailable_reason == REASON_NO_SOURCE_VERSION
    assert item.baseline_text is None
    assert item.available is False


def test_ac_387_unavailable_entity_still_in_candidate_list(db: Session):
    """AC-387 的后半句：定位不到也**照样进候选清单**。"""
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    db.flush()

    candidates = [_candidate("function", structure["function"].id)]
    anchored = anchor_candidates(db, candidates)

    # 候选清单长度不变（一个都没被剔除）
    assert len(anchored) == len(candidates)
    assert anchored[0].target_id == structure["function"].id


def test_anchor_locates_baseline_chapter_text(db: Session):
    """有溯源列 → 定位到基线侧旧章节正文。"""
    admin = make_user(db)
    project = make_project(db)
    _document, version, chapters = make_document_version(
        db, project, admin, chapters=[("2.1 账号体系", "账号密码登录，支持手机号。")]
    )
    structure = make_function(db, project, admin, function_name="账号密码登录")
    _set_source(
        structure["function"],
        version_id=version.id,
        chapter_id=chapters[0].id,
        title="2.1 账号体系",
    )
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )

    item = anchored[0]
    assert item.diff_source == DIFF_SOURCE_AVAILABLE
    assert item.available is True
    assert item.baseline_text == "账号密码登录，支持手机号。"
    assert item.source_chapter_title == "2.1 账号体系"


def test_anchor_uses_each_entity_own_version(db: Session):
    """**多版本语义**：功能 A 来自 v1、功能 B 来自 v2 → 各找各的。

    拿统一版本比会让老功能全部判「已变化」——这是 spec §1.5 反复强调的坑。
    """
    admin = make_user(db)
    project = make_project(db)
    _document, v1, chapters_v1 = make_document_version(
        db, project, admin, chapters=[("2.1 账号体系", "v1 正文：账号密码登录。")]
    )
    v2 = add_version(
        db,
        _document,
        admin,
        chapters=[("2.1 账号体系", "v2 正文：账号密码登录 + 扫码登录。")],
    )
    structure = make_function(
        db, project, admin, function_name="账号密码登录", point_name="扫码登录按钮"
    )
    _set_source(
        structure["function"],
        version_id=v1.id,
        chapter_id=chapters_v1[0].id,
        title="2.1 账号体系",
    )
    point = structure["point"]
    db.flush()

    # 功能点来自 v2 的另一章
    point_v2_chapter = db.scalar(
        select(DocumentChapter).where(DocumentChapter.version_id == v2.id)
    )
    _set_source(
        point,
        version_id=v2.id,
        chapter_id=point_v2_chapter.id,
        title="2.2 扫码",
    )
    db.flush()

    anchored = anchor_candidates(
        db,
        [
            _candidate("function", structure["function"].id),
            _candidate("feature_point", point.id),
        ],
    )

    by_key = {(item.target_type, item.target_id): item for item in anchored}
    function_item = by_key[("function", structure["function"].id)]
    point_item = by_key[("feature_point", point.id)]
    assert function_item.source_version_id == v1.id
    assert function_item.baseline_text == "v1 正文：账号密码登录。"
    assert point_item.source_version_id == v2.id
    assert point_item.baseline_text == "v2 正文：账号密码登录 + 扫码登录。"


def test_anchor_missing_chapter_is_unavailable(db: Session):
    """溯源章节已被删 → `baseline_chapter_missing`。"""
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    _set_source(
        structure["function"],
        version_id=999999,
        chapter_id=888888,
        title="2.1 账号体系",
    )
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )

    assert anchored[0].diff_source == DIFF_SOURCE_UNAVAILABLE
    assert anchored[0].unavailable_reason == REASON_BASELINE_CHAPTER_MISSING


def test_anchor_without_chapter_id_is_unavailable(db: Session):
    """有来源版本但没有来源章节 → `no_source_chapter`。"""
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    _set_source(structure["function"], version_id=123456, chapter_id=None)
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )

    assert anchored[0].unavailable_reason == REASON_NO_SOURCE_CHAPTER


def test_anchor_ignores_dirty_version_mismatch(db: Session):
    """溯源列的版本与章节**不匹配**（脏数据）→ 判为定位不到。

    只按章节 id 查会把这种脏数据当成有效——那会产出**错误的 diff 证据**。
    """
    admin = make_user(db)
    project = make_project(db)
    _document, version, chapters = make_document_version(
        db, project, admin, chapters=[("2.1 账号体系", "正文。")]
    )
    other = add_version(db, _document, admin, chapters=[("2.1 账号体系", "别的正文。")])
    structure = make_function(db, project, admin, function_name="账号密码登录")
    # 故意把 v2 的版本号配 v1 的章节 id
    _set_source(
        structure["function"],
        version_id=other.id,
        chapter_id=chapters[0].id,
    )
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )

    assert anchored[0].diff_source == DIFF_SOURCE_UNAVAILABLE
    assert anchored[0].unavailable_reason == REASON_BASELINE_CHAPTER_MISSING


def test_anchor_preserves_candidate_order(db: Session):
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    db.flush()

    candidates = [
        _candidate("feature_point", 30, "点"),
        _candidate("function", 10, "功能"),
    ]
    anchored = anchor_candidates(db, candidates)

    assert [(item.target_type, item.target_id) for item in anchored] == [
        ("feature_point", 30),
        ("function", 10),
    ]


def test_anchor_by_key_maps_candidates(db: Session):
    """按键取锚定结果：调用方靠它把候选与证据一一对应。"""
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    db.flush()

    candidates = [
        _candidate("function", structure["function"].id),
        _candidate("feature_point", 999),
    ]
    mapping = anchor_by_key(db, candidates)

    assert set(mapping) == {
        ("function", structure["function"].id),
        ("feature_point", 999),
    }
    assert mapping[("function", structure["function"].id)].diff_source == (
        DIFF_SOURCE_UNAVAILABLE
    )


def test_anchor_empty_candidates(db: Session):
    assert anchor_candidates(db, []) == []


# ---------------------------------------------------------------- diff 证据
def test_diff_excerpt_has_hunks_when_available(db: Session):
    admin = make_user(db)
    project = make_project(db)
    _document, version, chapters = make_document_version(
        db, project, admin, chapters=[("2.1 账号体系", "账号密码登录。")]
    )
    structure = make_function(db, project, admin, function_name="账号密码登录")
    _set_source(
        structure["function"],
        version_id=version.id,
        chapter_id=chapters[0].id,
    )
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )
    payload = build_diff_excerpt(
        anchored[0], "账号密码登录，新增扫码登录。", text_limit=DEFAULT_DIFF_TEXT_LIMIT
    )

    assert payload["diff_source"] == DIFF_SOURCE_AVAILABLE
    assert payload["unavailable_reason"] is None
    assert payload["added_count"] >= 1
    assert payload["hunks"]
    assert payload["summary"]


def test_diff_excerpt_empty_when_unavailable(db: Session):
    """定位不到 → **不带任何 hunks**（没有证据比假证据好）。"""
    admin = make_user(db)
    project = make_project(db)
    structure = make_function(db, project, admin, function_name="账号密码登录")
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )
    payload = build_diff_excerpt(anchored[0], "新正文", text_limit=DEFAULT_DIFF_TEXT_LIMIT)

    assert payload["diff_source"] == DIFF_SOURCE_UNAVAILABLE
    assert payload["unavailable_reason"] == REASON_NO_SOURCE_VERSION
    assert payload["hunks"] == []
    assert payload["segments"] == []
    assert payload["added_count"] == 0
    assert payload["summary"] == ""


def test_diff_excerpt_degrades_for_long_text(db: Session):
    """超长文本走降级路径（`degraded=True`），仍然产出结论。"""
    admin = make_user(db)
    project = make_project(db)
    _document, version, chapters = make_document_version(
        db, project, admin, chapters=[("2.1 账号体系", "旧正文内容" * 500)]
    )
    structure = make_function(db, project, admin, function_name="账号密码登录")
    _set_source(
        structure["function"],
        version_id=version.id,
        chapter_id=chapters[0].id,
    )
    db.flush()

    anchored = anchor_candidates(
        db, [_candidate("function", structure["function"].id)]
    )
    payload = build_diff_excerpt(
        anchored[0], "新正文内容" * 500, text_limit=DEFAULT_DIFF_TEXT_LIMIT
    )

    assert payload["degraded"] is True
    assert payload["degraded_reason"] == "text_too_long"
    assert payload["diff_source"] == DIFF_SOURCE_AVAILABLE
