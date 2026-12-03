"""new 实体草稿的服务层（13 期 T189 · AC-318）。

覆盖四件事：
1. 四个可编辑字段（名称 / 描述 / 归属章节 / 标签）真的都持久化，
   且**只改传了的字段**——不能因为只改名字就把描述清空；
2. 编辑约束：只有 `status='pending'` 可改，`adopted` / `skipped` → 409；
3. 归属章节必须属于草稿的 `document_version_id`，跨版本 id 被忽略；
4. 丢弃只改 `status`，**行不删**，且重复丢弃是幂等空操作。
"""

import uuid
from datetime import datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.baselines import new_drafts
from app.common.errors import InvalidLabelType, NewDraftNotEditable, NewDraftNotFound
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.document import Document, DocumentChapter, DocumentVersion
from app.models.project import Project
from app.models.user import User


def _user(db: Session) -> User:
    user = User(username=f"bnewd-{uuid.uuid4().hex[:10]}", password_hash="x" * 60)
    db.add(user)
    db.flush()
    return user


def _project(db: Session, *, name: str | None = None) -> Project:
    project = Project(name=name or f"草稿项目-{uuid.uuid4().hex[:6]}")
    db.add(project)
    db.flush()
    return project


def _version(
    db: Session,
    project: Project,
    user: User,
    titles: list[str],
    *,
    document: Document | None = None,
    version_no: int = 1,
    status: str = "active",
) -> tuple[DocumentVersion, list[DocumentChapter]]:
    """建（或复用）文档 + 一个版本 + 若干章节，返回 (版本, 章节列表)。

    `document` 传进来即在同一份文档上追加新版本——这正是
    「同一份需求文档从 v1 升到 v2」的真实形态：**每个版本重新解析，
    章节是两套完全独立的行**（`document_chapters.version_id` + 唯一键
    `(version_id, seq)`）。
    """
    if document is None:
        document = Document(
            project_id=project.id,
            name=f"需求-{uuid.uuid4().hex[:6]}",
            created_by=user.id,
        )
        db.add(document)
        db.flush()

    version = DocumentVersion(
        document_id=document.id,
        version_no=version_no,
        status=status,
        file_name=f"{document.name}.md",
        file_path=f"var/uploads/{project.id}/{uuid.uuid4().hex}.md",
        file_size=128,
        sha256="a" * 64,
        chapter_count=len(titles),
        uploaded_by=user.id,
    )
    db.add(version)
    db.flush()

    chapters: list[DocumentChapter] = []
    for seq, title in enumerate(titles, start=1):
        chapter = DocumentChapter(
            version_id=version.id,
            parent_id=None,
            seq=seq,
            level=1,
            title=title,
            content=f"{title} 的正文",
            char_count=8,
        )
        db.add(chapter)
        chapters.append(chapter)
    db.flush()
    return version, chapters


def _make_draft(
    db: Session,
    project: Project,
    user: User,
    *,
    version: DocumentVersion | None = None,
    chapter: DocumentChapter | None = None,
    **overrides: object,
) -> BaselineNewDraft:
    payload: dict = {
        "entity_type": "function",
        "name": "扫码登录",
        "source": "first_pass",
        "description": "AI 推出的登录方式",
        "document_id": version.document_id if version else None,
        "document_version_id": version.id if version else None,
        "source_chapter_id": chapter.id if chapter else None,
        "source_chapter_title": chapter.title if chapter else None,
    }
    payload.update(overrides)
    draft = new_drafts.create_draft(
        db, project_id=project.id, actor=user, payload=payload
    )
    # `create_draft` 一律落 `pending`；要造「已决策」的行只能造完再改，
    # 这也正好证明「已决策」只能由采纳 / 丢弃产生，不能从入口传进来。
    wanted_status = overrides.get("status")
    if wanted_status is not None:
        draft.status = str(wanted_status)
        db.flush()
    return draft


def test_ac_318_update_persists_all_four_fields(db: Session):
    """AC-318：名称 / 描述 / 归属章节 / 标签四个字段都持久化。"""
    user = _user(db)
    project = _project(db)
    version, chapters = _version(db, project, user, ["1 概述", "2 登录"])
    draft = _make_draft(db, project, user, version=version, chapter=chapters[0])
    db.commit()

    new_drafts.update_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        payload={
            "name": "退款审核流程",
            "description": "用户提交的退款申请进入审核",
            "source_chapter_id": chapters[1].id,
            "label_type": "changed",
        },
    )
    db.commit()
    db.refresh(draft)

    assert draft.name == "退款审核流程"
    assert draft.description == "用户提交的退款申请进入审核"
    assert draft.source_chapter_id == chapters[1].id
    # 章节标题跟着一起快照更新——否则「改章节」只改 id，展示还是旧标题
    assert draft.source_chapter_title == "2 登录"
    assert draft.label_type == "changed"


def test_update_only_touches_provided_fields(db: Session):
    """只传名字时，描述 / 章节 / 标签一个都不许被清空。"""
    user = _user(db)
    project = _project(db)
    version, chapters = _version(db, project, user, ["1 概述"])
    draft = _make_draft(db, project, user, version=version, chapter=chapters[0])
    db.commit()

    new_drafts.update_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, payload={"name": "改名"}
    )
    db.commit()
    db.refresh(draft)

    assert draft.name == "改名"
    assert draft.description == "AI 推出的登录方式"
    assert draft.source_chapter_id == chapters[0].id
    assert draft.label_type == "new"


def test_update_rejects_invalid_label_type(db: Session):
    """标签类型不在四值内 → 400 `INVALID_LABEL_TYPE`（复用既有码）。"""
    user = _user(db)
    project = _project(db)
    draft = _make_draft(db, project, user)

    with pytest.raises(InvalidLabelType):
        new_drafts.update_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
            payload={"label_type": "deleted"},
        )
    db.rollback()


@pytest.mark.parametrize("status", ["adopted", "skipped"])
def test_ac_318_update_rejects_non_pending(db: Session, status: str):
    """AC-318：已采纳 / 已丢弃的草稿不可编辑 → 409 `NEW_DRAFT_NOT_EDITABLE`。"""
    user = _user(db)
    project = _project(db)
    draft = _make_draft(db, project, user, status=status)
    db.commit()

    with pytest.raises(NewDraftNotEditable) as exc:
        new_drafts.update_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
            payload={"name": "还想改"},
        )
    assert exc.value.code == "NEW_DRAFT_NOT_EDITABLE"
    db.rollback()


def test_update_ignores_chapter_from_same_document_other_version(db: Session):
    """**同一份文档的另一个版本**的章节同样被忽略（用户 2026-12-03 拍板的口径）。

    每个版本重新解析，章节是两套独立的行（`document_chapters.version_id`），
    所以「v1 的第 1 章」与「v2 的第 1 章」是两个不同 id。
    文档层面 `uk_versions_active` 保证**每份文档最多一个生效版本**，
    其余为 archived / void —— 草稿的归属章节只能落在它自己那个版本上。
    """
    user = _user(db)
    project = _project(db)
    version, chapters = _version(db, project, user, ["1 概述", "2 登录"])
    document = db.get(Document, version.document_id)
    # 同一份文档又传了一版（v2）：v1 仍生效，v2 待确认 —— 章节是另一套行
    _, v2_chapters = _version(
        db,
        project,
        user,
        ["1 概述", "2 登录"],
        document=document,
        version_no=2,
        status="pending",
    )
    draft = _make_draft(db, project, user, version=version, chapter=chapters[1])
    db.commit()

    new_drafts.update_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        payload={"source_chapter_id": v2_chapters[0].id},
    )
    db.commit()
    db.refresh(draft)

    # 字段一个都没动——连章节标题都不该被 v2 的标题覆盖
    assert draft.source_chapter_id == chapters[1].id
    assert draft.source_chapter_title == "2 登录"
    assert draft.document_version_id == version.id


def test_update_ignores_chapter_from_other_document(db: Session):
    """**另一份文档**的章节同样被忽略。

    与「同文档跨版本」是两件事，但结论一致：章节 id 只能在自己的版本里选。
    """
    user = _user(db)
    project = _project(db)
    version, chapters = _version(db, project, user, ["1 概述"])
    _, other_chapters = _version(db, project, user, ["1 别的文档"])
    draft = _make_draft(db, project, user, version=version, chapter=chapters[0])
    db.commit()

    new_drafts.update_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        payload={"source_chapter_id": other_chapters[0].id},
    )
    db.commit()
    db.refresh(draft)

    assert draft.source_chapter_id == chapters[0].id
    assert draft.source_chapter_title == "1 概述"


def test_update_can_clear_chapter(db: Session):
    """显式传 `null` 可以清掉归属章节（第二遍草稿本来就没有章节）。"""
    user = _user(db)
    project = _project(db)
    version, chapters = _version(db, project, user, ["1 概述"])
    draft = _make_draft(db, project, user, version=version, chapter=chapters[0])
    db.commit()

    new_drafts.update_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        payload={"source_chapter_id": None},
    )
    db.commit()
    db.refresh(draft)

    assert draft.source_chapter_id is None
    assert draft.source_chapter_title is None


def test_update_unknown_draft_raises_not_found(db: Session):
    """草稿不存在 → 404 `NEW_DRAFT_NOT_FOUND`。"""
    user = _user(db)
    project = _project(db)

    with pytest.raises(NewDraftNotFound):
        new_drafts.update_draft(
            db, project_id=project.id, actor=user, draft_id=999_999, payload={"name": "x"}
        )


def test_update_scoped_to_project(db: Session):
    """别的项目的草稿一律 404——不泄露「那条草稿存不存在」。"""
    user = _user(db)
    project = _project(db)
    other = _project(db)
    draft = _make_draft(db, project, user)
    db.commit()

    with pytest.raises(NewDraftNotFound):
        new_drafts.update_draft(
            db,
            project_id=other.id,
            actor=user,
            draft_id=draft.id,
            payload={"name": "越权改"},
        )


def test_skip_changes_status_only(db: Session):
    """丢弃只改 `status`，**行不删**（草稿是审计痕迹）。"""
    user = _user(db)
    project = _project(db)
    draft = _make_draft(db, project, user)
    db.commit()

    before_count = db.scalar(
        select(func.count())
        .select_from(BaselineNewDraft)
        .where(BaselineNewDraft.project_id == project.id)
    )

    new_drafts.skip_draft(db, project_id=project.id, actor=user, draft_id=draft.id)
    db.commit()
    db.refresh(draft)

    after_count = db.scalar(
        select(func.count())
        .select_from(BaselineNewDraft)
        .where(BaselineNewDraft.project_id == project.id)
    )
    assert before_count == after_count == 1
    assert draft.status == "skipped"
    # 其余字段一个都不动
    assert draft.name == "扫码登录"


def test_skip_is_idempotent(db: Session):
    """已跳过再跳 → 空操作，不报错、不改 `adopted_*`。"""
    user = _user(db)
    project = _project(db)
    draft = _make_draft(db, project, user)
    db.commit()

    new_drafts.skip_draft(db, project_id=project.id, actor=user, draft_id=draft.id)
    first_updated_at = draft.updated_at
    db.commit()

    again = new_drafts.skip_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id
    )
    db.commit()

    assert again.status == "skipped"
    assert again.id == draft.id
    # 幂等 = 真的没再动这一行（连 updated_at 都不刷新）
    assert again.updated_at == first_updated_at


def test_skip_adopted_draft_conflicts(db: Session):
    """已采纳的草稿不能丢弃 → 409 `NEW_DRAFT_NOT_EDITABLE`。"""
    user = _user(db)
    project = _project(db)
    draft = _make_draft(db, project, user, status="adopted")
    db.commit()

    with pytest.raises(NewDraftNotEditable):
        new_drafts.skip_draft(db, project_id=project.id, actor=user, draft_id=draft.id)
    db.rollback()


def test_list_drafts_pagination(db: Session):
    """分页：`total` 是过滤后的条数，`items` 按 `id` 升序切页。"""
    user = _user(db)
    project = _project(db)
    created = [_make_draft(db, project, user, name=f"新实体{i}") for i in range(5)]
    db.commit()

    first = new_drafts.list_drafts(db, project_id=project.id, page=1, page_size=2)
    assert first["total"] == 5
    assert first["page"] == 1
    assert first["page_size"] == 2
    assert [item["name"] for item in first["items"]] == ["新实体0", "新实体1"]

    third = new_drafts.list_drafts(db, project_id=project.id, page=3, page_size=2)
    assert [item["name"] for item in third["items"]] == ["新实体4"]

    beyond = new_drafts.list_drafts(db, project_id=project.id, page=9, page_size=2)
    assert beyond["items"] == []
    assert beyond["total"] == 5
    # id 升序 = 章节顺序；用创建顺序反证不是倒序
    assert [item["id"] for item in first["items"]] == [created[0].id, created[1].id]


def test_list_drafts_filters_by_status_and_analysis(db: Session):
    """`status` 与 `analysis_id` 两个筛选各自生效。"""
    user = _user(db)
    project = _project(db)
    pending = _make_draft(db, project, user, name="待处理")
    skipped = _make_draft(db, project, user, name="已丢弃")
    db.commit()
    new_drafts.skip_draft(db, project_id=project.id, actor=user, draft_id=skipped.id)
    db.commit()

    only_pending = new_drafts.list_drafts(
        db, project_id=project.id, status="pending", page=1, page_size=50
    )
    assert [item["name"] for item in only_pending["items"]] == ["待处理"]
    assert only_pending["total"] == 1

    only_skipped = new_drafts.list_drafts(
        db, project_id=project.id, status="skipped", page=1, page_size=50
    )
    assert [item["id"] for item in only_skipped["items"]] == [skipped.id]

    # 未挂分析的草稿：按 analysis_id 筛时被排除
    assert (
        new_drafts.list_drafts(
            db, project_id=project.id, analysis_id=12345, page=1, page_size=50
        )["total"]
        == 0
    )
    assert pending.status == "pending"


def test_create_draft_defaults(db: Session):
    """`create_draft` 只 flush 不 commit，默认 `status='pending'` / `label_type='new'`。"""
    user = _user(db)
    project = _project(db)
    draft = _make_draft(db, project, user)

    assert draft.id is not None
    assert draft.status == "pending"
    assert draft.label_type == "new"
    assert draft.created_by == user.id
    assert isinstance(draft.created_at, datetime)


def test_create_draft_rejects_unknown_entity_type(db: Session):
    """引擎传了四类之外的 `entity_type` → 400（代码 bug 早失败，不落脏行）。"""
    user = _user(db)
    project = _project(db)

    with pytest.raises(InvalidLabelType):
        new_drafts.create_draft(
            db,
            project_id=project.id,
            actor=user,
            payload={
                "entity_type": "module",
                "name": "模块级不该出现",
                "source": "first_pass",
            },
        )
    db.rollback()
