"""草稿采纳进基线（13 期 T190 · AC-319 ~ AC-321）。

三条路径各自要证明的东西：

| 路径 | 关键断言 |
|---|---|
| `function` | `baseline_functions` 新增行；`source_method='incremental_new'`；六列溯源；
`baseline_labels` 有 `new` 行且带 `source_analysis_id`；**草稿变 adopted** |
| `feature_point` | 同上，父级是功能 |
| `process_scenario` | `process_baselines` 新增行；**不产生任何 `baseline_labels` 行** |

**`incremental_labels` 一条都不写**（用户 2026-12-03 裁决）：它的
`label_type` CHECK 只允许 changed/affected，且写进去会让重跑分析的
`clear_previous` 把人工采纳的标签当成「上轮自动产出」清掉。
04 期人工打标本来就是「有 baseline_labels 行、无映射行」，本路径与它同构。
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.baselines import new_drafts
from app.common.errors import (
    AdoptTargetInvalid,
    NewDraftDuplicate,
    NewDraftNotEditable,
)
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
    BaselineRevision,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.document import Document, DocumentChapter, DocumentVersion
from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalLabel,
    PromptTemplate,
)
from app.models.process_baseline import ProcessBaseline
from app.models.project import Project
from app.models.user import User


# ------------------------------------------------------------------ 造数


def _user(db: Session) -> User:
    user = User(username=f"adopt-{uuid.uuid4().hex[:10]}", password_hash="x" * 60)
    db.add(user)
    db.flush()
    return user


def _project(db: Session) -> Project:
    project = Project(name=f"采纳项目-{uuid.uuid4().hex[:6]}")
    db.add(project)
    db.flush()
    return project


def _analysis(db: Session, project: Project, user: User) -> IncrementalAnalysis:
    """一条最小分析记录：草稿的 `analysis_id` / `document_id` 都挂在它上面。"""
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "incremental")
    )
    assert template is not None, "迁移 0013 应播种一条 incremental 模板"

    document = Document(
        project_id=project.id, name=f"需求-{uuid.uuid4().hex[:6]}", created_by=user.id
    )
    db.add(document)
    db.flush()
    version = DocumentVersion(
        document_id=document.id,
        version_no=1,
        status="active",
        file_name=f"{document.name}.md",
        file_path=f"var/uploads/{project.id}/{uuid.uuid4().hex}.md",
        file_size=128,
        sha256="a" * 64,
        chapter_count=1,
        uploaded_by=user.id,
    )
    db.add(version)
    db.flush()
    chapter = DocumentChapter(
        version_id=version.id,
        parent_id=None,
        seq=1,
        level=1,
        title="3 退款",
        content="退款申请进入审核",
        char_count=10,
    )
    db.add(chapter)
    db.flush()

    revision = BaselineRevision(project_id=project.id, status="approved", version_no=1)
    db.add(revision)
    db.flush()

    analysis = IncrementalAnalysis(
        project_id=project.id,
        template_id=template.id,
        template_version=template.version_no,
        baseline_revision_id=revision.id,
        document_id=document.id,
        document_version_id=version.id,
        status="succeeded",
        created_by=user.id,
    )
    db.add(analysis)
    db.flush()
    return analysis


def _draft(
    db: Session,
    analysis: IncrementalAnalysis,
    *,
    entity_type: str = "function",
    name: str = "退款审核",
    **overrides: object,
) -> BaselineNewDraft:
    payload: dict = {
        "entity_type": entity_type,
        "name": name,
        "source": "first_pass",
        "analysis_id": analysis.id,
        "document_id": analysis.document_id,
        "document_version_id": analysis.document_version_id,
        "source_chapter_id": None,
        "source_chapter_title": None,
        "description": "用户提交的退款申请进入审核",
        "label_type": "new",
        "confidence": Decimal("0.80"),
        "rationale": "正文新增退款章节",
    }
    payload.update(overrides)
    return new_drafts.create_draft(
        db, project_id=analysis.project_id, actor=_actor_of(db, analysis), payload=payload
    )


def _actor_of(db: Session, analysis: IncrementalAnalysis) -> User:
    user = db.get(User, analysis.created_by)
    assert user is not None
    return user


def _module(db: Session, project: Project, user: User, name: str = "支付模块") -> BaselineModule:
    module = BaselineModule(project_id=project.id, name=name, created_by=user.id)
    db.add(module)
    db.flush()
    return module


def _function(
    db: Session, project: Project, module: BaselineModule, user: User, name: str = "下单"
) -> BaselineFunction:
    function = BaselineFunction(
        project_id=project.id, module_id=module.id, name=name, created_by=user.id
    )
    db.add(function)
    db.flush()
    return function


# ------------------------------------------------------------------ AC-319


def test_ac_319_adopt_function_creates_entity_and_new_label(db: Session):
    """AC-319：功能草稿采纳 → 实体行 + 六列溯源 + `incremental_new` + `new` 标签。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    chapter = db.scalar(
        select(DocumentChapter).where(
            DocumentChapter.version_id == analysis.document_version_id
        )
    )
    assert chapter is not None

    draft = _draft(db, analysis, source_chapter_id=chapter.id, source_chapter_title=chapter.title)
    db.commit()

    adopted, entity = new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
    )
    db.commit()

    assert isinstance(entity, BaselineFunction)
    assert entity.name == "退款审核"
    assert entity.module_id == module.id
    assert entity.source_type == "document_derived"
    # 六列溯源：文档 / 版本从草稿继承，章节是草稿上那个人工改过的
    assert entity.source_document_id == analysis.document_id
    assert entity.source_version_id == analysis.document_version_id
    assert entity.source_chapter_id == chapter.id
    assert entity.source_chapter_title == chapter.title
    # 补上 04 期至今无写入方的取值
    assert entity.source_method == "incremental_new"
    assert entity.source_analysis_id == analysis.id

    # 标签：baseline_labels 有 new 行，带 source_analysis_id
    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == entity.id,
        )
    )
    assert label is not None
    assert label.label_type == "new"
    assert label.status == "active"
    assert label.source_analysis_id == analysis.id
    assert label.revision_id is not None

    # **不写 incremental_labels**（用户拍板）：写了会被重跑清掉，且 CHECK 不允许 new
    mapping_count = db.scalar(
        select(func.count())
        .select_from(IncrementalLabel)
        .where(IncrementalLabel.baseline_label_id == label.id)
    )
    assert mapping_count == 0

    # 草稿变 adopted，指向真实实体
    assert adopted.status == "adopted"
    assert adopted.adopted_entity_type == "function"
    assert adopted.adopted_entity_id == entity.id


def test_ac_319_adopt_uses_edited_chapter(db: Session):
    """采纳写入的 `source_chapter_id` 是**用户在草稿上改过的那个**，不是模型原始的。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    original = db.scalar(
        select(DocumentChapter).where(
            DocumentChapter.version_id == analysis.document_version_id
        )
    )
    assert original is not None
    other = DocumentChapter(
        version_id=analysis.document_version_id,
        parent_id=None,
        seq=2,
        level=1,
        title="4 对账",
        content="对账流程",
        char_count=4,
    )
    db.add(other)
    db.flush()

    draft = _draft(db, analysis, source_chapter_id=original.id, source_chapter_title=original.title)
    db.commit()
    new_drafts.update_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        payload={"source_chapter_id": other.id, "name": "退款审核（改过名）"},
    )
    db.commit()

    _, entity = new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
    )
    assert entity.source_chapter_id == other.id
    assert entity.source_chapter_title == "4 对账"
    assert entity.name == "退款审核（改过名）"


def test_ac_319_adopt_feature_point(db: Session):
    """功能点草稿：父级是功能，标签同样落在 `baseline_labels`。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    function = _function(db, project, module, user)
    draft = _draft(db, analysis, entity_type="feature_point", name="退款二次确认")
    db.commit()

    _, entity = new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=function.id
    )
    db.commit()

    assert isinstance(entity, BaselineFeaturePoint)
    assert entity.function_id == function.id
    assert entity.source_method == "incremental_new"
    assert entity.source_analysis_id == analysis.id

    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "feature_point",
            BaselineLabel.target_id == entity.id,
        )
    )
    assert label is not None
    assert label.label_type == "new"


def test_ac_320_adopted_entity_has_real_id_and_draft_frozen(db: Session):
    """AC-320：采纳后实体有真实 id；再编辑草稿 → 409。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis)
    db.commit()

    _, entity = new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
    )
    db.commit()

    assert entity.id is not None
    assert db.get(BaselineFunction, entity.id) is not None

    with pytest.raises(NewDraftNotEditable):
        new_drafts.update_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
            payload={"name": "还想改"},
        )
    db.rollback()


def test_ac_320_adopt_twice_conflicts(db: Session):
    """已采纳再采纳 → 409，不会建出第二个实体。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis)
    db.commit()

    new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
    )

    with pytest.raises(NewDraftNotEditable):
        new_drafts.adopt_draft(
            db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
        )
    db.rollback()

    total = db.scalar(
        select(func.count())
        .select_from(BaselineFunction)
        .where(BaselineFunction.project_id == project.id)
    )
    assert total == 1


# ------------------------------------------------------------------ AC-321


def test_ac_321_adopt_process_scenario_writes_no_label(db: Session):
    """AC-321：流程场景采纳 → `process_baselines` 新增行，**不产生标签**。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, entity_type="process_scenario", name="退款审核流程")
    db.commit()

    labels_before = db.scalar(select(func.count()).select_from(BaselineLabel))

    _, entity = new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id
    )
    db.commit()

    assert isinstance(entity, ProcessBaseline)
    assert entity.name == "退款审核流程"
    assert entity.source_type == "document_derived"
    assert entity.source_method == "incremental_new"
    assert entity.source_document_id == analysis.document_id
    assert entity.source_version_id == analysis.document_version_id
    assert entity.source_analysis_id == analysis.id
    # 流程基线无标签体系：一行都不许多
    assert db.scalar(select(func.count()).select_from(BaselineLabel)) == labels_before


def test_process_scenario_ignores_parent_id(db: Session):
    """流程场景的 `parent_id` 被忽略（不报错、不关联）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, entity_type="process_scenario", name="对账流程")
    db.commit()

    _, entity = new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
    )
    assert isinstance(entity, ProcessBaseline)


# ------------------------------------------------------------------ 冲突与校验


def test_adopt_duplicate_function_name_conflicts(db: Session):
    """父级下已有同名功能 → 409 `NEW_DRAFT_DUPLICATE`，且不写标签。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    _function(db, project, module, user, name="退款审核")
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    labels_before = db.scalar(select(func.count()).select_from(BaselineLabel))

    with pytest.raises(NewDraftDuplicate) as exc:
        new_drafts.adopt_draft(
            db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
        )
    assert exc.value.code == "NEW_DRAFT_DUPLICATE"
    db.rollback()
    assert db.scalar(select(func.count()).select_from(BaselineLabel)) == labels_before


def test_adopt_duplicate_scenario_name_conflicts(db: Session):
    """项目内已有同名流程场景 → 409 `NEW_DRAFT_DUPLICATE`。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    db.add(ProcessBaseline(project_id=project.id, name="退款流程", created_by=user.id))
    db.flush()
    draft = _draft(db, analysis, entity_type="process_scenario", name="退款流程")
    db.commit()

    with pytest.raises(NewDraftDuplicate):
        new_drafts.adopt_draft(
            db, project_id=project.id, actor=user, draft_id=draft.id
        )
    db.rollback()


def test_adopt_requires_parent_for_function(db: Session):
    """功能草稿不传 `parent_id` → 400 `ADOPT_TARGET_INVALID`。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis)
    db.commit()

    with pytest.raises(AdoptTargetInvalid):
        new_drafts.adopt_draft(db, project_id=project.id, actor=user, draft_id=draft.id)
    db.rollback()


def test_adopt_rejects_archived_module(db: Session):
    """父级模块已归档 → 400 `ADOPT_TARGET_INVALID`（不能往归档模块里塞功能）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    module.status = "archived"
    db.flush()
    draft = _draft(db, analysis)
    db.commit()

    with pytest.raises(AdoptTargetInvalid):
        new_drafts.adopt_draft(
            db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
        )
    db.rollback()


def test_adopt_writes_audit(db: Session):
    """采纳写一条 `baseline.new_draft.adopt` 审计。"""
    from app.models.system import AuditLog

    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis)
    db.commit()

    new_drafts.adopt_draft(
        db, project_id=project.id, actor=user, draft_id=draft.id, parent_id=module.id
    )

    log = db.scalar(
        select(AuditLog).where(AuditLog.action == "baseline.new_draft.adopt")
    )
    assert log is not None
    assert log.project_id == project.id
    assert log.target_type == "baseline_new_draft"
    assert log.target_id == str(draft.id)
    assert log.after_data["entity_type"] == "function"
