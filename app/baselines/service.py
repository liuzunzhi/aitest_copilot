"""功能基线的业务逻辑（T56–T62）。

结构层：模块 → 功能 → 功能点；
标签层：标签挂在功能/功能点上，但归属于某一份快照；
审核层：审核通过冻结结构并分配版本号。

权限判定统一放在服务层（路由只取当前用户），因为「成员 vs 访客 vs 管理员」
的分支在多个接口里重复，走依赖容易和 03 的写法漂移。
"""

import json
import logging
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.baselines import derive as derive_engine
from app.baselines.constants import CLEAR_REASONS, LABEL_TYPES
from app.baselines.references import snapshot_references
from app.baselines.schemas import trace_fields_in
from app.common import progress as progress_store
from app.common.audit import write_audit
from app.common.config import get_settings
from app.common.deps import SYSTEM_ADMIN
from app.common.errors import (
    AdoptAlreadyDecided,
    AdoptCandidateNotFound,
    AdoptTargetInvalid,
    AppError,
    BaselineDeriveNotFound,
    BaselineDeriveStatusInvalid,
    ClearNoteRequired,
    ClearReasonRequired,
    DocumentNotFound,
    DocumentVersionNotAnalyzable,
    DocumentVersionNotFound,
    DuplicateFeaturePointName,
    DuplicateFunctionName,
    DuplicateLabel,
    DuplicateModuleName,
    EmptyReviewApproval,
    FeaturePointNotFound,
    FunctionNotFound,
    InvalidClearReason,
    InvalidLabelType,
    InvalidMigrateTarget,
    InvalidReviewDecision,
    InvalidReviewItem,
    InvalidReviewStatus,
    LabelAlreadyCleared,
    LabelNotFound,
    LLMCallFailed,
    ModuleNotEmpty,
    ModuleNotFound,
    NotProjectAdmin,
    NotProjectMember,
    ProjectArchived,
    ProjectNotFound,
    PromptTemplateInvalid,
    ReviewCommentRequired,
    ReviewItemCommentRequired,
    ReviewItemNotFound,
    ReviewNotFound,
    SelfApprovalForbidden,
    SnapshotNotFound,
    SnapshotReferenced,
    TraceFieldsReadOnly,
)
from app.common.settings import get_setting
from app.documents import service as documents_service
from app.llm.provider import LLMProvider
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFieldProvenance,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
    BaselineRevision,
)
from app.models.baseline_derive import BaselineDerive, BaselineDeriveCandidate
from app.models.baseline_review import BaselineReviewItem, BaselineReviewRound
from app.models.document import Document, DocumentVersion
from app.models.incremental import PromptTemplate
from app.models.project import Project, ProjectMember
from app.models.test_point import TestPoint
from app.models.user import User

# 清除原因 6 类（PRD 2.4.2「人工清除」）与标签类型 4 类
# ——**全项目只有这一处定义**：`app/baselines/constants.py`。
# `schemas.py` 也从那里导入，不重复定义。
#
# 09 期 T111 修正：原值 `priority_changed`（优先级变化）与 `duplicate_label`
# （标签重复）**在 PRD 里根本不存在**，而 PRD 要求的「基线已调整」「回溯覆盖」
# 两类**无法表达**——这是能力缺失，不是命名风格问题。
#
#   priority_changed  → baseline_adjusted  （PRD：基线已调整）
#   duplicate_label   → backtrace_override （PRD：回溯覆盖）
#
# 之所以不放在本模块：`service.py` import 了 `schemas.py`，
# 让 `schemas.py` 反向 import 本模块会形成**循环导入**。


logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _page(items: list, page: int, page_size: int) -> dict:
    """列表分页信封：先过滤后计数，`total` 是过滤后的条数。"""
    total = len(items)
    start = max(page - 1, 0) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _ensure_project(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise ProjectNotFound("项目不存在")
    return project


def _ensure_writable_project(session: Session, project_id: int) -> Project:
    """写接口的项目校验：不存在 404，已归档 409。

    顺序与 03 一致：先判归档再判角色，避免用权限错误掩盖归档状态。
    """
    project = _ensure_project(session, project_id)
    if project.status != "active":
        raise ProjectArchived("项目已归档，不可修改功能基线")
    return project


def _ensure_admin(session: Session, *, project_id: int, actor: User) -> None:
    """结构写操作限项目管理员；系统管理员兜底。

    非成员与角色不符统一 `NOT_PROJECT_ADMIN`——区分会泄露项目是否存在。
    """
    if actor.global_role == SYSTEM_ADMIN:
        return
    member = session.get(ProjectMember, (project_id, actor.id))
    if member is None or member.role != "project_admin":
        raise NotProjectAdmin("只有项目管理员可以修改功能基线")


def _ensure_member(session: Session, *, project_id: int, actor: User) -> None:
    """读接口：成员（含访客）可读；非成员 `NOT_PROJECT_MEMBER`。"""
    if actor.global_role == SYSTEM_ADMIN:
        return
    if session.get(ProjectMember, (project_id, actor.id)) is None:
        raise NotProjectMember("不是该项目成员")


def ensure_readable(session: Session, *, project_id: int, actor: User) -> None:
    """读接口的权限入口（路由调用）。"""
    _ensure_project(session, project_id)
    _ensure_member(session, project_id=project_id, actor=actor)


def _load_module(session: Session, project_id: int, module_id: int) -> BaselineModule:
    module = session.scalar(
        select(BaselineModule).where(
            BaselineModule.id == module_id, BaselineModule.project_id == project_id
        )
    )
    if module is None:
        raise ModuleNotFound("模块不存在")
    return module


def _load_function(session: Session, project_id: int, function_id: int) -> BaselineFunction:
    function = session.scalar(
        select(BaselineFunction).where(
            BaselineFunction.id == function_id, BaselineFunction.project_id == project_id
        )
    )
    if function is None:
        raise FunctionNotFound("功能不存在")
    return function


def _load_feature_point(
    session: Session, project_id: int, point_id: int
) -> BaselineFeaturePoint:
    point = session.scalar(
        select(BaselineFeaturePoint).where(
            BaselineFeaturePoint.id == point_id, BaselineFeaturePoint.project_id == project_id
        )
    )
    if point is None:
        raise FeaturePointNotFound("功能点不存在")
    return point


def _is_duplicate(exc: IntegrityError) -> bool:
    """MySQL 唯一索引冲突（1062）。"""
    return exc.orig.args[0] == 1062


def _guarded_insert(session: Session, entity, error_cls, message: str) -> None:
    """在 SAVEPOINT 内插入。

    唯一索引冲突时只回滚本次插入（同会话此前的写入不受影响），
    冲突则抛业务错误。用 `session.rollback()` 会把整个事务回滚掉，
    连同本次请求里前面已经写好的数据一起抹掉。
    """
    try:
        with session.begin_nested():
            session.add(entity)
            session.flush()
    except IntegrityError as exc:
        if entity in session:
            session.expunge(entity)
        if _is_duplicate(exc):
            raise error_cls(message) from exc
        raise


def _guarded_update(
    session: Session, action: Callable[[], None], error_cls, message: str
) -> None:
    """在 SAVEPOINT 内改属性并 flush。

    属性修改必须在 SAVEPOINT **内部**——回滚 SAVEPOINT 时 ORM 才会把
    已改的属性还原成旧值；改在 SAVEPOINT 外面则状态还原不可靠。
    """
    try:
        with session.begin_nested():
            action()
            session.flush()
    except IntegrityError as exc:
        if _is_duplicate(exc):
            raise error_cls(message) from exc
        raise


def ensure_no_trace_fields(payload) -> None:
    """写接口拒绝来源追溯字段（AC-63）。

    追溯字段只读：能从文档分析带出来，但不能从写接口手动改。
    """
    fields = trace_fields_in(payload)
    if fields:
        raise TraceFieldsReadOnly(
            "来源追溯字段只读，不允许通过写接口修改",
            fields=fields,
        )


def get_module_name(session: Session, module_id: int) -> str:
    """模块名。找不到时返回空串（功能已迁移等边界情况）。"""
    name = session.scalar(
        select(BaselineModule.name).where(BaselineModule.id == module_id)
    )
    return name or ""


# 级联删除时写进标签的清除原因。人工清除只能用 PRD 的 6 类原因，
# 这里的标记由服务层内部写入，不经过人工清除接口。
CASCADE_CLEAR_REASON = "target_deleted"


# ---------------------------------------------------------------- 模块（T56）


def list_modules(
    session: Session,
    project_id: int,
    *,
    status: str = "active",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """模块列表，带功能数。

    默认只返回在用模块；归档模块保留历史但不参与默认展示（spec §2.3 第 5 条）。
    一次取全部模块 + 全部功能的计数后在内存聚合，
    避免按模块逐个查功能的 N+1。
    """
    query = select(BaselineModule).where(BaselineModule.project_id == project_id)
    if status != "all":
        query = query.where(BaselineModule.status == status)
    modules = session.scalars(
        query.order_by(BaselineModule.sort_order, BaselineModule.id)
    ).all()

    counts = dict(
        session.execute(
            select(BaselineFunction.module_id, func.count(BaselineFunction.id))
            .where(BaselineFunction.project_id == project_id)
            .group_by(BaselineFunction.module_id)
        ).all()
    )

    items = [
        {
            "id": module.id,
            "name": module.name,
            "description": module.description,
            "ui_elements": module.ui_elements,
            "constraints": module.constraints,
            "expected_results": module.expected_results,
            # 17 期：字段分工两列。
            "function_desc": module.function_desc,
            "api_info": module.api_info,
            "sort_order": module.sort_order,
            "source_type": module.source_type,
            "status": module.status,
            "function_count": int(counts.get(module.id, 0)),
            "created_at": module.created_at,
        }
        for module in modules
    ]
    return _page(items, page, page_size)


def create_module(
    session: Session,
    *,
    project_id: int,
    actor: User,
    name: str,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    function_desc: str | None = None,
    api_info: str | None = None,
    sort_order: int = 0,
) -> BaselineModule:
    """新建模块。同项目模块名重复 → 409。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    module = BaselineModule(
        project_id=project_id,
        name=name,
        description=description,
        ui_elements=ui_elements,
        constraints=constraints,
        expected_results=expected_results,
        function_desc=function_desc,
        api_info=api_info,
        sort_order=sort_order,
        created_by=actor.id,
    )
    _guarded_insert(session, module, DuplicateModuleName, "同项目已存在同名模块")

    write_audit(
        session,
        "baseline.module.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_module",
        target_id=module.id,
        after_data={"name": module.name, "sort_order": module.sort_order},
    )
    session.commit()
    return module


def update_module(
    session: Session,
    *,
    project_id: int,
    module_id: int,
    actor: User,
    name: str | None = None,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    function_desc: str | None = None,
    api_info: str | None = None,
    sort_order: int | None = None,
    status: str | None = None,
) -> BaselineModule:
    """改模块的名称/描述/排序/状态。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    module = _load_module(session, project_id, module_id)
    before = {
        "name": module.name,
        "description": module.description,
        "ui_elements": module.ui_elements,
        "constraints": module.constraints,
        "expected_results": module.expected_results,
        "function_desc": module.function_desc,
        "api_info": module.api_info,
        "sort_order": module.sort_order,
        "status": module.status,
    }

    def _apply() -> None:
        if name is not None:
            module.name = name
        if description is not None:
            module.description = description
        # 12.7 期：三个结构化字段。不传 = 不改（与 `description` 同口径）。
        if ui_elements is not None:
            module.ui_elements = ui_elements
        if constraints is not None:
            module.constraints = constraints
        if expected_results is not None:
            module.expected_results = expected_results
        # 17 期：字段分工两列。不传 = 不改（同口径）。
        if function_desc is not None:
            module.function_desc = function_desc
        if api_info is not None:
            module.api_info = api_info
        if sort_order is not None:
            module.sort_order = sort_order
        if status is not None:
            module.status = status

    _guarded_update(
        session, _apply, DuplicateModuleName, "同项目已存在同名模块"
    )

    write_audit(
        session,
        "baseline.module.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_module",
        target_id=module.id,
        before_data=before,
        after_data={
            "name": module.name,
            "description": module.description,
            "ui_elements": module.ui_elements,
            "constraints": module.constraints,
            "expected_results": module.expected_results,
            "function_desc": module.function_desc,
            "api_info": module.api_info,
            "sort_order": module.sort_order,
            "status": module.status,
        },
    )
    session.commit()
    return module


def delete_module(
    session: Session, *, project_id: int, module_id: int, actor: User
) -> dict:
    """删除模块。

    模块下还有功能 → 409 `MODULE_NOT_EMPTY`，响应带两个处理入口
    （迁移功能 / 删除功能），对应 PRD 的级联删除策略。
    无功能时直接删；该模块下的功能点（连带标签）一并清除。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    module = _load_module(session, project_id, module_id)
    function_count = int(
        session.scalar(
            select(func.count(BaselineFunction.id)).where(
                BaselineFunction.module_id == module_id
            )
        )
        or 0
    )
    if function_count > 0:
        raise ModuleNotEmpty(
            "模块下还有功能，请先迁移或删除功能",
            available_actions=["migrate_functions", "delete_functions"],
            function_count=function_count,
        )

    cleared = _clear_targets(
        session,
        project_id=project_id,
        target_type="module",
        target_ids=[module_id],
        actor=actor,
    )

    before = {"name": module.name, "status": module.status}
    session.delete(module)
    session.flush()

    write_audit(
        session,
        "baseline.module.delete",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_module",
        target_id=module_id,
        before_data=before,
        reason="cascade_cleared_labels",
    )
    session.commit()
    return {"deleted": True, "cleared_label_count": cleared}


# ---------------------------------------------------------------- 功能（T57）


def list_functions(
    session: Session,
    project_id: int,
    *,
    module_id: int | None = None,
    source_type: str | None = None,
    label_type: str | None = None,
    keyword: str | None = None,
    revision_id: int | None = None,
    status: str = "active",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """功能列表，支持多条件组合筛选。

    默认只返回在用功能，且排除挂在归档模块下的功能（spec §2.3 第 5 条）；
    `status=archived` 只看归档功能，`status=all` 不按状态过滤。
    标签按「实体自身」与「其功能点」分开统计：功能标签不由功能点标签汇总
    （AC-66），但功能无标签而功能点有标签时给出弱化提示用的计数。
    """
    query = select(BaselineFunction, BaselineModule).join(
        BaselineModule, BaselineModule.id == BaselineFunction.module_id
    )
    if status != "all":
        query = query.where(BaselineFunction.status == status)
    if status == "active":
        # 归档模块不参与默认展示：其下功能一并隐藏
        query = query.where(BaselineModule.status == "active")
    if module_id is not None:
        query = query.where(BaselineFunction.module_id == module_id)
    if source_type is not None:
        query = query.where(BaselineFunction.source_type == source_type)
    if keyword:
        query = query.where(BaselineFunction.name.like(f"%{keyword}%"))
    query = query.where(BaselineFunction.project_id == project_id)
    rows = session.execute(query.order_by(BaselineFunction.id)).all()

    functions = [row[0] for row in rows]
    if not functions:
        return _page([], page, page_size)

    function_ids = [f.id for f in functions]
    module_names = {row[1].id: row[1].name for row in rows}

    point_counts = dict(
        session.execute(
            select(BaselineFeaturePoint.function_id, func.count(BaselineFeaturePoint.id))
            .where(BaselineFeaturePoint.function_id.in_(function_ids))
            .group_by(BaselineFeaturePoint.function_id)
        ).all()
    )

    # 功能自身的标签
    function_labels = _label_type_map(
        session, project_id, "function", function_ids, revision_id
    )
    # 功能点的标签：既要按功能汇总计数，也要供 label_type 筛选
    point_ids = list(
        session.scalars(
            select(BaselineFeaturePoint.id).where(
                BaselineFeaturePoint.function_id.in_(function_ids)
            )
        )
    )
    point_labels = _label_type_map(session, project_id, "feature_point", point_ids, revision_id)
    point_label_count_by_function = _label_count_by_function(
        session, project_id, function_ids, revision_id
    )
    # 功能 → 其功能点上的标签类型集合（筛选用）
    point_label_types_by_function: dict[int, set[str]] = {}
    point_owner = dict(
        session.execute(
            select(BaselineFeaturePoint.id, BaselineFeaturePoint.function_id).where(
                BaselineFeaturePoint.id.in_(point_ids)
            )
        ).all()
    ) if point_ids else {}
    for point_id, label_types in point_labels.items():
        owner = point_owner.get(point_id)
        if owner is None:
            continue
        point_label_types_by_function.setdefault(owner, set()).update(label_types)

    result = []
    for function in functions:
        label_types = sorted(function_labels.get(function.id, []))
        point_label_types = sorted(point_label_types_by_function.get(function.id, []))
        point_label_count = point_label_count_by_function.get(function.id, 0)

        if label_type is not None:
            if label_type not in label_types and label_type not in point_label_types:
                continue

        result.append(
            {
                "id": function.id,
                "module_id": function.module_id,
                "module_name": module_names.get(function.module_id, ""),
                "name": function.name,
                "description": function.description,
                "ui_elements": function.ui_elements,
                "constraints": function.constraints,
                "expected_results": function.expected_results,
                # 17 期：字段分工两列。
                "function_desc": function.function_desc,
                "api_info": function.api_info,
                "version_no": function.version_no,
                "source_type": function.source_type,
                "status": function.status,
                "moved_from_module_id": function.moved_from_module_id,
                "source_document_id": function.source_document_id,
                "source_version_id": function.source_version_id,
                "source_chapter_id": function.source_chapter_id,
                "source_chapter_title": function.source_chapter_title,
                "source_method": function.source_method,
                "source_analysis_id": function.source_analysis_id,
                "label_types": label_types,
                "feature_point_count": int(point_counts.get(function.id, 0)),
                "feature_point_label_count": point_label_count,
                "created_at": function.created_at,
            }
        )
    return _page(result, page, page_size)


def create_function(
    session: Session,
    *,
    project_id: int,
    actor: User,
    module_id: int,
    name: str,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    function_desc: str | None = None,
    api_info: str | None = None,
) -> BaselineFunction:
    """在模块下新建功能。同模块功能名重复 → 409。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)
    _load_module(session, project_id, module_id)

    function = BaselineFunction(
        project_id=project_id,
        module_id=module_id,
        name=name,
        description=description,
        ui_elements=ui_elements,
        constraints=constraints,
        expected_results=expected_results,
        function_desc=function_desc,
        api_info=api_info,
        created_by=actor.id,
    )
    _guarded_insert(session, function, DuplicateFunctionName, "同模块已存在同名功能")

    write_audit(
        session,
        "baseline.function.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_function",
        target_id=function.id,
        after_data={"name": function.name, "module_id": module_id},
    )
    session.commit()
    return function


def update_function(
    session: Session,
    *,
    project_id: int,
    function_id: int,
    actor: User,
    name: str | None = None,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    function_desc: str | None = None,
    api_info: str | None = None,
    status: str | None = None,
) -> BaselineFunction:
    """改功能内容。

    入参只有名称/描述/三个结构化字段/两个字段分工字段/状态——来源追溯字段只读（AC-63），
    不提供写入路径。内容变更时 `version_no` +1。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    function = _load_function(session, project_id, function_id)
    before = {
        "name": function.name,
        "description": function.description,
        "ui_elements": function.ui_elements,
        "constraints": function.constraints,
        "expected_results": function.expected_results,
        "function_desc": function.function_desc,
        "api_info": function.api_info,
        "version_no": function.version_no,
        "status": function.status,
    }

    content_changed = False

    def _apply() -> None:
        nonlocal content_changed
        if name is not None and name != function.name:
            function.name = name
            content_changed = True
        if description is not None and description != function.description:
            function.description = description
            content_changed = True
        # 12.7 期：三个结构化字段任一变更**也算内容变更**。
        # 约束条件从「仅支持手机号」改成「支持手机号与邮箱」——定义变了，
        # 版本号必须反映出来，否则 05 期比对时模型看到的是「这功能从没改过」。
        if ui_elements is not None and ui_elements != function.ui_elements:
            function.ui_elements = ui_elements
            content_changed = True
        if constraints is not None and constraints != function.constraints:
            function.constraints = constraints
            content_changed = True
        if expected_results is not None and expected_results != function.expected_results:
            function.expected_results = expected_results
            content_changed = True
        # 17 期：字段分工两列任一变更也算内容变更（同口径）。
        if function_desc is not None and function_desc != function.function_desc:
            function.function_desc = function_desc
            content_changed = True
        if api_info is not None and api_info != function.api_info:
            function.api_info = api_info
            content_changed = True
        if status is not None and status != function.status:
            function.status = status
        if content_changed:
            function.version_no += 1

    _guarded_update(session, _apply, DuplicateFunctionName, "同模块已存在同名功能")

    write_audit(
        session,
        "baseline.function.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_function",
        target_id=function.id,
        before_data=before,
        after_data={
            "name": function.name,
            "description": function.description,
            "ui_elements": function.ui_elements,
            "constraints": function.constraints,
            "expected_results": function.expected_results,
            "function_desc": function.function_desc,
            "api_info": function.api_info,
            "version_no": function.version_no,
            "status": function.status,
        },
    )
    session.commit()
    return function


def delete_function(
    session: Session, *, project_id: int, function_id: int, actor: User
) -> dict:
    """删功能：连带删其功能点与标签。

    功能带生效标签时返回 warning，提示标签失效、下游测试点将不再引用。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    function = _load_function(session, project_id, function_id)
    active_label_count = _active_label_count(session, project_id, "function", [function_id])

    point_ids = list(
        session.scalars(
            select(BaselineFeaturePoint.id).where(
                BaselineFeaturePoint.function_id == function_id
            )
        )
    )
    cleared = _clear_targets(
        session,
        project_id=project_id,
        target_type="feature_point",
        target_ids=point_ids,
        actor=actor,
    )
    cleared += _clear_targets(
        session,
        project_id=project_id,
        target_type="function",
        target_ids=[function_id],
        actor=actor,
    )

    before = {"name": function.name, "module_id": function.module_id}
    # 功能点先删：外键指向功能，不先删会 1452
    if point_ids:
        points = session.scalars(
            select(BaselineFeaturePoint).where(
                BaselineFeaturePoint.id.in_(point_ids)
            )
        ).all()
        for point in points:
            session.delete(point)
    session.delete(function)
    session.flush()

    write_audit(
        session,
        "baseline.function.delete",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_function",
        target_id=function_id,
        before_data=before,
        reason="cascade_cleared_labels",
    )
    session.commit()

    warning = None
    if active_label_count:
        warning = (
            f"该功能原有 {active_label_count} 个生效标签，删除后标签失效，"
            "下游测试点将不再引用"
        )
    return {"deleted": True, "cleared_label_count": cleared, "warning": warning}


# ------------------------------------------------------------ 功能点（T57）


def list_feature_points(
    session: Session, project_id: int, function_id: int
) -> list[dict]:
    """功能列表下的功能点，带各自标签。"""
    _load_function(session, project_id, function_id)
    points = session.scalars(
        select(BaselineFeaturePoint)
        .where(BaselineFeaturePoint.function_id == function_id)
        .order_by(BaselineFeaturePoint.id)
    ).all()
    point_ids = [p.id for p in points]
    labels = _label_type_map(session, project_id, "feature_point", point_ids, None)
    return [
        {
            "id": point.id,
            "function_id": point.function_id,
            "name": point.name,
            "description": point.description,
            "ui_elements": point.ui_elements,
            "constraints": point.constraints,
            "expected_results": point.expected_results,
            # 17 期：字段分工两列。
            "function_desc": point.function_desc,
            "api_info": point.api_info,
            "source_type": point.source_type,
            "status": point.status,
            # 12.8 期：来源追溯字段（只读）。
            # 两列在 `baseline_feature_points` 上早就存在，采纳时由
            # `_trace_kwargs` 写入——这里只是把已落库的值挑出来给前端。
            # **纯加法**：不改 SQL、不改写入逻辑。
            "source_document_id": point.source_document_id,
            "source_method": point.source_method,
            "label_types": sorted(labels.get(point.id, [])),
            "created_at": point.created_at,
        }
        for point in points
    ]


def create_feature_point(
    session: Session,
    *,
    project_id: int,
    actor: User,
    function_id: int,
    name: str,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    function_desc: str | None = None,
    api_info: str | None = None,
) -> BaselineFeaturePoint:
    """在功能下新建功能点。同功能功能点名重复 → 409。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)
    _load_function(session, project_id, function_id)

    point = BaselineFeaturePoint(
        project_id=project_id,
        function_id=function_id,
        name=name,
        description=description,
        ui_elements=ui_elements,
        constraints=constraints,
        expected_results=expected_results,
        function_desc=function_desc,
        api_info=api_info,
        created_by=actor.id,
    )
    _guarded_insert(
        session, point, DuplicateFeaturePointName, "同功能已存在同名功能点"
    )

    write_audit(
        session,
        "baseline.feature_point.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_feature_point",
        target_id=point.id,
        after_data={"name": point.name, "function_id": function_id},
    )
    session.commit()
    return point


def update_feature_point(
    session: Session,
    *,
    project_id: int,
    point_id: int,
    actor: User,
    name: str | None = None,
    description: str | None = None,
    ui_elements: str | None = None,
    constraints: str | None = None,
    expected_results: str | None = None,
    function_desc: str | None = None,
    api_info: str | None = None,
    status: str | None = None,
) -> BaselineFeaturePoint:
    """改功能点内容。追溯字段同样只读。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    point = _load_feature_point(session, project_id, point_id)
    before = {
        "name": point.name,
        "description": point.description,
        "ui_elements": point.ui_elements,
        "constraints": point.constraints,
        "expected_results": point.expected_results,
        "function_desc": point.function_desc,
        "api_info": point.api_info,
        "status": point.status,
    }

    def _apply() -> None:
        if name is not None:
            point.name = name
        if description is not None:
            point.description = description
        # 12.7 期：三个结构化字段。不传 = 不改（与 `description` 同口径）。
        if ui_elements is not None:
            point.ui_elements = ui_elements
        if constraints is not None:
            point.constraints = constraints
        if expected_results is not None:
            point.expected_results = expected_results
        # 17 期：字段分工两列。不传 = 不改（同口径）。
        if function_desc is not None:
            point.function_desc = function_desc
        if api_info is not None:
            point.api_info = api_info
        if status is not None:
            point.status = status

    _guarded_update(
        session, _apply, DuplicateFeaturePointName, "同功能已存在同名功能点"
    )

    write_audit(
        session,
        "baseline.feature_point.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_feature_point",
        target_id=point.id,
        before_data=before,
        after_data={
            "name": point.name,
            "description": point.description,
            "ui_elements": point.ui_elements,
            "constraints": point.constraints,
            "expected_results": point.expected_results,
            "function_desc": point.function_desc,
            "api_info": point.api_info,
            "status": point.status,
        },
    )
    session.commit()
    return point


# ------------------------------------------------- 字段级回写 helper（18 期 T303a）
#
# 与 update_function / update_feature_point 同一字段口径与审计动作，但**不
# commit、不判管理员**：
# - 不 commit：回写 + 标签 + 新 revision 必须落在调用方的同一个事务里；
# - 不判管理员：匹配结果的【应用变更】是成员可写（访客 403 已在入口拦截），
#   权限由入口 `ensure_match_member_writable` 负责。
# 只允许四个结构化字段——`description` / `ui_elements` 不在回写范围。

WRITEBACK_UPDATE_FIELDS = (
    "constraints",
    "expected_results",
    "function_desc",
    "api_info",
)


def _function_update_snapshot(function: BaselineFunction) -> dict:
    return {
        "name": function.name,
        "description": function.description,
        "ui_elements": function.ui_elements,
        "constraints": function.constraints,
        "expected_results": function.expected_results,
        "function_desc": function.function_desc,
        "api_info": function.api_info,
        "version_no": function.version_no,
        "status": function.status,
    }


def _feature_point_update_snapshot(point: BaselineFeaturePoint) -> dict:
    return {
        "name": point.name,
        "description": point.description,
        "ui_elements": point.ui_elements,
        "constraints": point.constraints,
        "expected_results": point.expected_results,
        "function_desc": point.function_desc,
        "api_info": point.api_info,
        "status": point.status,
    }


def _apply_function_fields(
    session: Session,
    *,
    project_id: int,
    actor: User,
    function: BaselineFunction,
    fields: dict[str, str],
    commit: bool = False,
) -> BaselineFunction:
    """`update_function` 的非 commit helper：只改四字段并自动写审计。"""
    unknown = set(fields) - set(WRITEBACK_UPDATE_FIELDS)
    if unknown:
        raise ValueError(f"回写字段不在白名单内：{sorted(unknown)}")

    before = _function_update_snapshot(function)
    content_changed = False
    for field in WRITEBACK_UPDATE_FIELDS:
        if field not in fields:
            continue
        value = fields[field]
        if value is not None and value != getattr(function, field):
            setattr(function, field, value)
            content_changed = True
    if not content_changed:
        return function

    function.version_no += 1
    session.flush()
    write_audit(
        session,
        "baseline.function.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_function",
        target_id=function.id,
        before_data=before,
        after_data=_function_update_snapshot(function),
    )
    if commit:
        session.commit()
    return function


def _apply_feature_point_fields(
    session: Session,
    *,
    project_id: int,
    actor: User,
    point: BaselineFeaturePoint,
    fields: dict[str, str],
    commit: bool = False,
) -> BaselineFeaturePoint:
    """`update_feature_point` 的非 commit helper（功能点无 version_no）。"""
    unknown = set(fields) - set(WRITEBACK_UPDATE_FIELDS)
    if unknown:
        raise ValueError(f"回写字段不在白名单内：{sorted(unknown)}")

    before = _feature_point_update_snapshot(point)
    content_changed = False
    for field in WRITEBACK_UPDATE_FIELDS:
        if field not in fields:
            continue
        value = fields[field]
        if value is not None and value != getattr(point, field):
            setattr(point, field, value)
            content_changed = True
    if not content_changed:
        return point

    session.flush()
    write_audit(
        session,
        "baseline.feature_point.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_feature_point",
        target_id=point.id,
        before_data=before,
        after_data=_feature_point_update_snapshot(point),
    )
    if commit:
        session.commit()
    return point


# ------------------------------------------------- 字段级来源（19 期 T310a · 迁移 0046）


# 19 期只写回写来源（D6）；`derive` / `manual` 的值留给后续期（DB CHECK 已允许）。
PROVENANCE_SOURCE_WRITEBACK = "incremental_writeback"


def record_field_provenance(
    session: Session,
    *,
    project_id: int,
    target_type: str,
    target_id: int,
    field_name: str,
    content_fragment: str,
    source_document_id: int | None,
    source_document_version_id: int | None,
    source_analysis_id: int | None,
) -> BaselineFieldProvenance:
    """记一行字段级来源（AC-524）。

    **只 INSERT、不改不删**（R20 / R47）；`content_fragment` 是**本次实际写入
    的片段**（截断后），不存字段全量。
    """
    row = BaselineFieldProvenance(
        project_id=project_id,
        target_type=target_type,
        target_id=target_id,
        field_name=field_name,
        content_fragment=content_fragment,
        source_type=PROVENANCE_SOURCE_WRITEBACK,
        source_document_id=source_document_id,
        source_document_version_id=source_document_version_id,
        source_analysis_id=source_analysis_id,
    )
    session.add(row)
    session.flush()
    return row


def list_field_provenance(
    session: Session,
    *,
    project_id: int,
    target_type: str,
    target_id: int,
) -> list[BaselineFieldProvenance]:
    """某实体的字段级来源列表（AC-525 读接口段）。

    按 `written_at` / `id` 升序（同一毫秒写入的按 id 稳定排序）；
    **不套分页信封**（契约 PAIRS 只加 1 对）。目标实体不存在抛既有 404。
    """
    if target_type == "function":
        _load_function(session, project_id, target_id)
    else:
        _load_feature_point(session, project_id, target_id)
    return list(
        session.scalars(
            select(BaselineFieldProvenance)
            .where(
                BaselineFieldProvenance.project_id == project_id,
                BaselineFieldProvenance.target_type == target_type,
                BaselineFieldProvenance.target_id == target_id,
            )
            .order_by(
                BaselineFieldProvenance.written_at,
                BaselineFieldProvenance.id,
            )
        ).all()
    )


def delete_feature_point(
    session: Session, *, project_id: int, point_id: int, actor: User
) -> dict:
    """删功能点，其标签一并清除。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    point = _load_feature_point(session, project_id, point_id)
    active_label_count = _active_label_count(
        session, project_id, "feature_point", [point_id]
    )
    cleared = _clear_targets(
        session,
        project_id=project_id,
        target_type="feature_point",
        target_ids=[point_id],
        actor=actor,
    )

    before = {"name": point.name, "function_id": point.function_id}
    session.delete(point)
    session.flush()

    write_audit(
        session,
        "baseline.feature_point.delete",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_feature_point",
        target_id=point_id,
        before_data=before,
        reason="cascade_cleared_labels",
    )
    session.commit()

    warning = None
    if active_label_count:
        warning = (
            f"该功能点原有 {active_label_count} 个生效标签，删除后标签失效，"
            "下游测试点将不再引用"
        )
    return {"deleted": True, "cleared_label_count": cleared, "warning": warning}


# ------------------------------------------------------------ 功能迁移（T58）


def migrate_functions(
    session: Session,
    *,
    project_id: int,
    module_id: int,
    actor: User,
    target_module_id: int,
    function_ids: list[int],
) -> list[BaselineFunction]:
    """把功能批量迁到同项目的另一个模块。

    目标模块必须存在、同项目、且不是当前模块；迁移后
    `moved_from_module_id` 记来源模块，追溯信息保留。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    source = _load_module(session, project_id, module_id)
    if target_module_id == module_id:
        raise InvalidMigrateTarget("目标模块不能是当前模块")
    target = session.scalar(
        select(BaselineModule).where(
            BaselineModule.id == target_module_id,
            BaselineModule.project_id == project_id,
        )
    )
    if target is None:
        raise InvalidMigrateTarget("目标模块不存在或不属于该项目")

    moved: list[BaselineFunction] = []
    for function_id in function_ids:
        function = session.scalar(
            select(BaselineFunction).where(
                BaselineFunction.id == function_id,
                BaselineFunction.project_id == project_id,
            )
        )
        if function is None:
            raise FunctionNotFound("功能不存在")
        if function.module_id != module_id:
            raise InvalidMigrateTarget("功能不属于源模块")

        before = {"module_id": function.module_id, "name": function.name}
        function.module_id = target_module_id
        function.moved_from_module_id = module_id
        session.flush()
        moved.append(function)

        write_audit(
            session,
            "baseline.module.migrate",
            actor_id=actor.id,
            actor_role=actor.global_role,
            project_id=project_id,
            target_type="baseline_function",
            target_id=function.id,
            before_data=before,
            after_data={
                "module_id": target_module_id,
                "moved_from_module_id": module_id,
                "name": function.name,
            },
        )

    session.commit()
    return moved


# ------------------------------------------------------- 标签辅助（T59/T60）


def _label_type_map(
    session: Session,
    project_id: int,
    target_type: str,
    target_ids: list[int],
    revision_id: int | None,
) -> dict[int, set[str]]:
    """实体 → 生效标签类型集合。"""
    if not target_ids:
        return {}
    query = select(BaselineLabel.target_id, BaselineLabel.label_type).where(
        BaselineLabel.project_id == project_id,
        BaselineLabel.target_type == target_type,
        BaselineLabel.target_id.in_(target_ids),
        BaselineLabel.status == "active",
    )
    if revision_id is not None:
        query = query.where(BaselineLabel.revision_id == revision_id)
    result: dict[int, set[str]] = {}
    for target_id, label_type in session.execute(query).all():
        result.setdefault(target_id, set()).add(label_type)
    return result


def _label_count_by_function(
    session: Session,
    project_id: int,
    function_ids: list[int],
    revision_id: int | None,
) -> dict[int, int]:
    """功能 → 其功能点的生效标签数量（弱化提示用）。"""
    if not function_ids:
        return {}
    query = (
        select(BaselineFeaturePoint.function_id, func.count(BaselineLabel.id))
        .join(BaselineLabel, BaselineLabel.target_id == BaselineFeaturePoint.id)
        .where(
            BaselineFeaturePoint.function_id.in_(function_ids),
            BaselineLabel.target_type == "feature_point",
            BaselineLabel.status == "active",
        )
    )
    if revision_id is not None:
        query = query.where(BaselineLabel.revision_id == revision_id)
    return {
        function_id: int(count)
        for function_id, count in session.execute(
            query.group_by(BaselineFeaturePoint.function_id)
        ).all()
    }


def _active_label_count(
    session: Session, project_id: int, target_type: str, target_ids: list[int]
) -> int:
    if not target_ids:
        return 0
    return int(
        session.scalar(
            select(func.count(BaselineLabel.id)).where(
                BaselineLabel.project_id == project_id,
                BaselineLabel.target_type == target_type,
                BaselineLabel.target_id.in_(target_ids),
                BaselineLabel.status == "active",
            )
        )
        or 0
    )


def _clear_targets(
    session: Session,
    *,
    project_id: int,
    target_type: str,
    target_ids: list[int],
    actor: User,
) -> int:
    """把指定实体的生效标签置为 `cleared`（级联删除时的软清除）。

    标签行保留，只改状态——「清除」在 PRD 里是可追溯的动作，不是删除。
    """
    if not target_ids:
        return 0
    rows = session.scalars(
        select(BaselineLabel).where(
            BaselineLabel.project_id == project_id,
            BaselineLabel.target_type == target_type,
            BaselineLabel.target_id.in_(target_ids),
            BaselineLabel.status == "active",
        )
    ).all()
    now = _now()
    for label in rows:
        label.status = "cleared"
        label.cleared_by = actor.id
        label.cleared_at = now
        label.clear_reason = CASCADE_CLEAR_REASON
    session.flush()
    return len(rows)


# ------------------------------------------------------------ 标签（T59/T60）


def _load_revision(
    session: Session, project_id: int, revision_id: int, *, as_review: bool = False
) -> BaselineRevision:
    """按 id 取记录。

    同一张表既是审核记录也是快照，错误码按调用方语义区分：
    审核动作抛 `REVIEW_NOT_FOUND`，快照读取/删除/打标抛 `SNAPSHOT_NOT_FOUND`。
    """
    revision = session.scalar(
        select(BaselineRevision).where(
            BaselineRevision.id == revision_id, BaselineRevision.project_id == project_id
        )
    )
    if revision is None:
        if as_review:
            raise ReviewNotFound("基线版本不存在")
        raise SnapshotNotFound("基线快照不存在")
    return revision


def _latest_revision(session: Session, project_id: int) -> BaselineRevision | None:
    return session.scalar(
        select(BaselineRevision)
        .where(BaselineRevision.project_id == project_id)
        .order_by(BaselineRevision.id.desc())
    )


def list_labels(
    session: Session,
    project_id: int,
    *,
    target_type: str | None = None,
    target_id: int | None = None,
    revision_id: int | None = None,
    status: str = "active",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """标签列表。默认只返回生效标签；传 `status='cleared'` 看已清除的。"""
    query = select(BaselineLabel).where(BaselineLabel.project_id == project_id)
    if target_type is not None:
        query = query.where(BaselineLabel.target_type == target_type)
    if target_id is not None:
        query = query.where(BaselineLabel.target_id == target_id)
    if revision_id is not None:
        query = query.where(BaselineLabel.revision_id == revision_id)
    if status != "all":
        query = query.where(BaselineLabel.status == status)

    rows = session.scalars(query.order_by(BaselineLabel.id)).all()
    items = [
        {
            "id": label.id,
            "revision_id": label.revision_id,
            "target_type": label.target_type,
            "target_id": label.target_id,
            "label_type": label.label_type,
            "status": label.status,
            "confirmed_by": label.confirmed_by,
            "confirmed_at": label.confirmed_at,
            "cleared_by": label.cleared_by,
            "cleared_at": label.cleared_at,
            "clear_reason": label.clear_reason,
            "clear_note": label.clear_note,
        }
        for label in rows
    ]
    return _page(items, page, page_size)


def create_label(
    session: Session,
    *,
    project_id: int,
    actor: User,
    revision_id: int | None,
    target_type: str,
    target_id: int,
    label_type: str,
) -> BaselineLabel:
    """打标。

    标签归属于某一份基线版本；不传 `revision_id` 时用项目内最新的一份。
    同实体同版本同类型只允许一条生效标签——由 `active_key` 唯一索引兜底。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    if label_type not in LABEL_TYPES:
        raise InvalidLabelType("标签类型只能是 new/changed/affected/unchanged")

    if revision_id is None:
        revision = _latest_revision(session, project_id)
        if revision is None:
            raise ReviewNotFound("请先提交审核生成基线版本，再打标")
    else:
        revision = _load_revision(session, project_id, revision_id)

    if target_type == "function":
        target = _load_function(session, project_id, target_id)
    elif target_type == "feature_point":
        target = _load_feature_point(session, project_id, target_id)
    else:
        raise InvalidLabelType("标签对象只能是 function 或 feature_point")

    label = BaselineLabel(
        project_id=project_id,
        revision_id=revision.id,
        target_type=target_type,
        target_id=target.id,
        label_type=label_type,
        confirmed_by=actor.id,
    )
    _guarded_insert(
        session, label, DuplicateLabel, "该对象在同一基线版本下已有同类型生效标签"
    )

    write_audit(
        session,
        "baseline.label.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type=f"baseline_{target_type}",
        target_id=target.id,
        after_data={
            "label_type": label_type,
            "revision_id": revision.id,
            "target_type": target_type,
            "target_id": target.id,
        },
    )
    session.commit()
    return label


def _mark_dependent_test_points_needs_review(
    session: Session,
    *,
    project_id: int,
    label_id: int,
    clear_reason: str,
) -> int:
    """标签被清除 → 引用它的测试点标记「待复核」。

    **只改三列**：`needs_review` / `needs_review_reason` / `needs_review_at`。
    测试点的**内容一个字都不动**——PRD 2.4.2「清除后下游约束」：
    「已生成测试点不自动删改，仅提示复核」。历史资产只读。

    **也不改评审状态**：已评审通过（`status='approved'`）的测试点
    **仍保持 approved**——清除标签不自动降级下游的评审结论。

    **表探测保护**：07 期迁移没跑时表不存在 → 直接跳过，
    04 期的老库 / 老测试都不受影响。
    """
    from app.baselines.references import _table_exists

    if not _table_exists(session, "test_points"):
        return 0

    # 用 ORM 的 update 语句只碰那三列——不加载实体，
    # 更不可能误改别的字段。
    result = session.execute(
        update(TestPoint)
        .where(
            TestPoint.project_id == project_id,
            TestPoint.source_label_id == label_id,
            TestPoint.needs_review == 0,
        )
        .values(
            needs_review=1,
            needs_review_reason=f"所依赖的基线标签已被清除（原因：{clear_reason}）",
            needs_review_at=_now(),
        )
    )
    session.flush()
    return int(result.rowcount or 0)


def clear_label(
    session: Session,
    *,
    project_id: int,
    label_id: int,
    actor: User,
    clear_reason: str | None,
    clear_note: str | None,
    skip_permission_check: bool = False,
) -> BaselineLabel:
    """清除标签。

    行不删除：状态置 `cleared` 并记清除人/时间/原因，
    这样「谁在什么时候因为什么清掉了这个标签」可追溯。

    **`skip_permission_check`**（15.6 期 T265 · AC-433）：默认 `False` =
    **既有行为逐字不变**（仍限项目管理员）。增量分析的「撤销」端点
    口径是「**成员可写**、访客 403」——与 `_ensure_admin` 冲突，
    由端点层先判权限、再传 `True` 绕过一次 `_ensure_admin`，
    **其余逻辑（状态机 / 原因校验 / 依赖测试点标记 / 审计）逐字复用**。
    """
    _ensure_writable_project(session, project_id)
    if not skip_permission_check:
        _ensure_admin(session, project_id=project_id, actor=actor)

    if not clear_reason:
        raise ClearReasonRequired("请选择清除原因")
    if clear_reason not in CLEAR_REASONS:
        raise InvalidClearReason("清除原因不在允许的 6 类之内")
    if clear_reason == "other" and not (clear_note or "").strip():
        raise ClearNoteRequired("清除原因为「其他」时必须填写备注")

    label = session.scalar(
        select(BaselineLabel).where(
            BaselineLabel.id == label_id, BaselineLabel.project_id == project_id
        )
    )
    if label is None:
        raise LabelNotFound("标签不存在")
    if label.status != "active":
        raise LabelAlreadyCleared("该标签已清除")

    before = {"status": label.status, "label_type": label.label_type}
    label.status = "cleared"
    label.cleared_by = actor.id
    label.cleared_at = _now()
    label.clear_reason = clear_reason
    label.clear_note = clear_note
    session.flush()

    _mark_dependent_test_points_needs_review(
        session, project_id=project_id, label_id=label.id, clear_reason=clear_reason
    )

    write_audit(
        session,
        "baseline.label.clear",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type=f"baseline_{label.target_type}",
        target_id=label.target_id,
        before_data=before,
        after_data={
            "status": "cleared",
            "label_type": label.label_type,
            "clear_reason": clear_reason,
            "clear_note": clear_note,
        },
        reason=clear_reason,
    )
    session.commit()
    return label


# ------------------------------------------------- 审核与快照（T61）


def submit_review(
    session: Session, *, project_id: int, actor: User, comment: str | None = None
) -> BaselineRevision:
    """提交审核。

    同一项目同时只允许一份「审核中」的记录——避免两份草稿互相覆盖。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    pending = session.scalar(
        select(BaselineRevision).where(
            BaselineRevision.project_id == project_id,
            BaselineRevision.status == "submitted",
        )
    )
    if pending is not None:
        raise InvalidReviewStatus("已有一份审核中的基线版本，请先处理它")

    revision = BaselineRevision(
        project_id=project_id,
        status="submitted",
        submitted_by=actor.id,
        submitted_at=_now(),
        review_comment=comment,
    )
    session.add(revision)
    session.flush()

    # 分点审核：每次提交开一轮，逐项决策挂在轮次上（AC-132）。
    # 轮次号是**项目级**单调递增的（AC-134 要求重提后是第 2 轮），
    # 而不是按 revision 从 1 重数——旧轮次的决策要能按轮次追溯。
    next_round_no = (
        session.scalar(
            select(func.max(BaselineReviewRound.round_no)).where(
                BaselineReviewRound.project_id == project_id
            )
        )
        or 0
    ) + 1
    review_round = BaselineReviewRound(
        project_id=project_id,
        revision_id=revision.id,
        round_no=next_round_no,
        status="pending",
        submitted_by=actor.id,
        submitted_at=revision.submitted_at,
    )
    session.add(review_round)
    session.flush()

    write_audit(
        session,
        "baseline.revision.submit",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_revision",
        target_id=revision.id,
        after_data={"status": "submitted", "comment": comment},
    )
    write_audit(
        session,
        "baseline.review.submit",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_review_round",
        target_id=review_round.id,
        after_data={"round_no": review_round.round_no, "revision_id": revision.id},
    )
    session.commit()
    return revision


def _self_approval_allowed(session: Session) -> bool:
    """是否允许审核自己提交的基线。

    读 `system_settings.allow_baseline_self_approval`（迁移 0018 播种，默认 True）。

    PRD 要求提交者不能自审，但内部测试环境常常只有一个管理员账号，
    此时规则会变成死锁。开关打开时放行，并在审计里标记 `self_approved`。
    """
    try:
        return bool(get_setting("allow_baseline_self_approval", session))
    except KeyError:
        # 开关缺失（老库没跑 0018）时保守放行——内部环境宁可能跑通。
        return True


ENTITY_MODELS = {
    "module": BaselineModule,
    "function": BaselineFunction,
    "feature_point": BaselineFeaturePoint,
}


def _latest_review_round(
    session: Session, revision_id: int
) -> BaselineReviewRound | None:
    return session.scalar(
        select(BaselineReviewRound)
        .where(BaselineReviewRound.revision_id == revision_id)
        .order_by(BaselineReviewRound.round_no.desc())
    )


def _review_round_or_404(session: Session, revision_id: int) -> BaselineReviewRound:
    review_round = _latest_review_round(session, revision_id)
    if review_round is None:
        raise ReviewNotFound("该审核记录没有审核轮次")
    return review_round


def _entity_name(
    session: Session, *, project_id: int, entity_type: str, entity_id: int
) -> str | None:
    model = ENTITY_MODELS.get(entity_type)
    if model is None:
        raise InvalidReviewItem("实体类型不合法")
    row = session.scalar(
        select(model).where(model.id == entity_id, model.project_id == project_id)
    )
    return row.name if row is not None else None


def _apply_decisions(
    session: Session,
    *,
    review_round: BaselineReviewRound,
    project_id: int,
    actor: User,
    items: list,
) -> int:
    """校验并写入逐项决策。**先全部校验，再统一写入**——避免半批落库。"""
    prepared: list[tuple] = []
    for item in items:
        if item.entity_type not in ENTITY_MODELS:
            raise InvalidReviewItem("实体类型不合法")
        if item.decision not in ("pending", "approved", "rejected"):
            raise InvalidReviewDecision("审核结论不合法")
        name = _entity_name(
            session,
            project_id=project_id,
            entity_type=item.entity_type,
            entity_id=item.entity_id,
        )
        if name is None:
            raise ReviewItemNotFound("审核对象不存在或不属于该项目")
        comment = (item.comment or "").strip() or None
        if item.decision == "rejected" and comment is None:
            raise ReviewItemCommentRequired("驳回条目必须填写意见")
        prepared.append((item, name, comment))

    updated = 0
    now = _now()
    for item, name, comment in prepared:
        row = session.scalar(
            select(BaselineReviewItem).where(
                BaselineReviewItem.round_id == review_round.id,
                BaselineReviewItem.entity_type == item.entity_type,
                BaselineReviewItem.entity_id == item.entity_id,
            )
        )
        if row is None:
            row = BaselineReviewItem(
                project_id=project_id,
                round_id=review_round.id,
                revision_id=review_round.revision_id,
                entity_type=item.entity_type,
                entity_id=item.entity_id,
                entity_name=name,
            )
            session.add(row)
        row.entity_name = name
        row.decision = item.decision
        row.comment = comment
        row.decided_by = actor.id
        row.decided_at = now
        updated += 1
    session.flush()
    return updated


def _round_decisions(
    session: Session, review_round: BaselineReviewRound
) -> list[BaselineReviewItem]:
    return list(
        session.scalars(
            select(BaselineReviewItem)
            .where(BaselineReviewItem.round_id == review_round.id)
            .order_by(BaselineReviewItem.id)
        ).all()
    )


def _decision_stats(rows: list[BaselineReviewItem]) -> dict:
    stats = {"total": len(rows), "approved": 0, "rejected": 0, "pending": 0}
    for row in rows:
        stats[row.decision] += 1
    return stats


def _approved_set(session: Session, review_round: BaselineReviewRound) -> set:
    return {
        (row.entity_type, row.entity_id)
        for row in _round_decisions(session, review_round)
        if row.decision == "approved"
    }


def approve_review(
    session: Session,
    *,
    project_id: int,
    revision_id: int,
    actor: User,
    comment: str | None = None,
    items: list | None = None,
) -> BaselineRevision:
    """审核通过：冻结结构、分配版本号、把上一份快照的生效标签复制过来。

    标签复制成**独立行**（`revision_id` 指向新版本），
    因此旧版本上的清除动作不会波及新版本——级联清除默认关闭。

    `items` 不传 = 旧行为「全部通过」（兼容旧前端与旧用例）；
    传了 `items` = 按逐项决策冻结，未决策的节点视为未通过。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    revision = _load_revision(session, project_id, revision_id, as_review=True)
    if revision.status != "submitted":
        raise InvalidReviewStatus("只有审核中的记录可以通过")
    self_approved = revision.submitted_by == actor.id
    if self_approved and not _self_approval_allowed(session):
        raise SelfApprovalForbidden("不能审核自己提交的基线版本")

    review_round = _latest_review_round(session, revision.id)
    approved: set | None = None
    if items is not None:
        if review_round is None:
            raise ReviewNotFound("该审核记录没有审核轮次")
        _apply_decisions(
            session,
            review_round=review_round,
            project_id=project_id,
            actor=actor,
            items=items,
        )
        approved = _approved_set(session, review_round)
        if not approved:
            raise EmptyReviewApproval("至少通过一条才能生成快照")
        if comment:
            review_round.summary_comment = comment

    structure, counts = _freeze_structure(session, project_id, approved=approved)
    revision.structure_json = structure
    revision.module_count = counts["modules"]
    revision.function_count = counts["functions"]
    revision.feature_point_count = counts["feature_points"]
    revision.version_no = _next_version_no(session, project_id)
    revision.status = "approved"
    revision.reviewed_by = actor.id
    revision.reviewed_at = _now()
    if comment:
        revision.review_comment = comment
    session.flush()

    copied = _copy_labels_forward(
        session, project_id, revision.id, approved=approved
    )
    revision.label_count = copied
    session.flush()

    if review_round is not None:
        review_round.status = "approved"
        review_round.reviewed_by = actor.id
        review_round.reviewed_at = revision.reviewed_at
        if comment:
            review_round.summary_comment = comment
        decision_stats = _decision_stats(_round_decisions(session, review_round))
    else:
        decision_stats = {
            "total": sum(counts.values()),
            "approved": sum(counts.values()),
            "rejected": 0,
            "pending": 0,
        }

    write_audit(
        session,
        "baseline.revision.approve",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_revision",
        target_id=revision.id,
        before_data={"status": "submitted"},
        after_data={
            "status": "approved",
            "version_no": revision.version_no,
            "module_count": revision.module_count,
            "function_count": revision.function_count,
            "feature_point_count": revision.feature_point_count,
            "label_count": revision.label_count,
            "comment": comment,
            # 逐项审核的统计：通过 / 驳回 / 未决策
            "round_id": review_round.id if review_round else None,
            "approved_count": decision_stats["approved"],
            "rejected_count": decision_stats["rejected"],
            "pending_count": decision_stats["pending"],
            # 自审放行时留痕，方便事后分辨「双人复核」与「单人兜底」
            "self_approved": self_approved,
        },
    )
    session.commit()
    return revision


def reject_review(
    session: Session,
    *,
    project_id: int,
    revision_id: int,
    actor: User,
    comment: str | None = None,
) -> BaselineRevision:
    """驳回。意见必填；不生成快照、不占版本号。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    revision = _load_revision(session, project_id, revision_id, as_review=True)
    if revision.status != "submitted":
        raise InvalidReviewStatus("只有审核中的记录可以驳回")
    self_approved = revision.submitted_by == actor.id
    if self_approved and not _self_approval_allowed(session):
        raise SelfApprovalForbidden("不能审核自己提交的基线版本")
    if not (comment or "").strip():
        raise ReviewCommentRequired("驳回必须填写意见")

    revision.status = "rejected"
    revision.reviewed_by = actor.id
    revision.reviewed_at = _now()
    revision.review_comment = comment
    session.flush()

    review_round = _latest_review_round(session, revision.id)
    if review_round is not None:
        review_round.status = "rejected"
        review_round.reviewed_by = actor.id
        review_round.reviewed_at = revision.reviewed_at
        review_round.summary_comment = comment
        session.flush()

    write_audit(
        session,
        "baseline.revision.reject",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_revision",
        target_id=revision.id,
        before_data={"status": "submitted"},
        after_data={
            "status": "rejected",
            "comment": comment,
            "self_approved": self_approved,
        },
        reason=comment,
    )
    session.commit()
    return revision


def list_review_items(
    session: Session, project_id: int, revision_id: int
) -> dict:
    """该审核记录最近一轮的逐项决策。"""
    revision = _load_revision(session, project_id, revision_id, as_review=True)
    review_round = _review_round_or_404(session, revision.id)
    rows = _round_decisions(session, review_round)
    return {
        "revision_id": revision.id,
        "round_id": review_round.id,
        "round_no": review_round.round_no,
        "status": review_round.status,
        "items": [
            {
                "id": row.id,
                "entity_type": row.entity_type,
                "entity_id": row.entity_id,
                "entity_name": row.entity_name,
                "decision": row.decision,
                "comment": row.comment,
                "decided_by": row.decided_by,
                "decided_at": row.decided_at,
            }
            for row in rows
        ],
        "stats": _decision_stats(rows),
    }


def list_review_tree(
    session: Session, project_id: int, revision_id: int
) -> dict:
    """该审核轮次的「待审内容树」：当前结构 + 每条当前决策。

    **不写 structure_json**：快照只在 approve 时冻结（AC-132）。
    """
    revision = _load_revision(session, project_id, revision_id, as_review=True)
    review_round = _review_round_or_404(session, revision.id)
    structure, _ = _collect_structure(session, project_id)
    decisions = {
        (row.entity_type, row.entity_id): row
        for row in _round_decisions(session, review_round)
    }
    stats = {"total": 0, "approved": 0, "rejected": 0, "pending": 0}

    def node(entity_type: str, entity: dict, children: list[dict]) -> dict:
        row = decisions.get((entity_type, entity["id"]))
        decision = row.decision if row is not None else "pending"
        stats["total"] += 1
        stats[decision] += 1
        return {
            "entity_type": entity_type,
            "entity_id": entity["id"],
            "name": entity["name"],
            "description": entity.get("description"),
            # 12.7 期：三字段随快照结构一起带出（审核抽屉本期不渲染，
            # 登记 Backlog——快照存了、接口返回了，但审核 UI 看不见）。
            "ui_elements": entity.get("ui_elements"),
            "constraints": entity.get("constraints"),
            "expected_results": entity.get("expected_results"),
            "source_type": entity.get("source_type"),
            "version_no": entity.get("version_no"),
            "decision": decision,
            "comment": row.comment if row is not None else None,
            "children": children,
        }

    tree = []
    for module in structure:
        functions = [
            node(
                "function",
                function,
                [
                    node("feature_point", point, [])
                    for point in function["feature_points"]
                ],
            )
            for function in module["functions"]
        ]
        tree.append(node("module", module, functions))

    return {
        "revision_id": revision.id,
        "round_id": review_round.id,
        "round_no": review_round.round_no,
        "status": review_round.status,
        "tree": tree,
        "stats": stats,
    }


def decide_review(
    session: Session,
    *,
    project_id: int,
    revision_id: int,
    actor: User,
    items: list,
) -> dict:
    """保存逐项决策草稿，**不冻结**。可多次调用，approve 时才落快照。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    revision = _load_revision(session, project_id, revision_id, as_review=True)
    if revision.status != "submitted":
        raise InvalidReviewStatus("只有审核中的记录可以逐项决策")
    review_round = _review_round_or_404(session, revision.id)

    updated = _apply_decisions(
        session,
        review_round=review_round,
        project_id=project_id,
        actor=actor,
        items=items,
    )
    rows = _round_decisions(session, review_round)
    stats = _decision_stats(rows)

    write_audit(
        session,
        "baseline.review.decide",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_review_round",
        target_id=review_round.id,
        after_data={
            "round_id": review_round.id,
            "updated": updated,
            "items": [
                {
                    "entity_type": item.entity_type,
                    "entity_id": item.entity_id,
                    "decision": item.decision,
                }
                for item in items
            ],
            "stats": stats,
        },
    )
    session.commit()
    return {"updated": updated, "stats": stats}


def list_revisions(
    session: Session,
    project_id: int,
    *,
    status: str = "approved",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """快照列表，新版本在前。

    默认只列审核通过的（`status='approved'`）；`status='submitted'` 用来
    看待审核的记录，`status='all'` 列全部。
    """
    query = select(BaselineRevision).where(
        BaselineRevision.project_id == project_id
    )
    if status != "all":
        query = query.where(BaselineRevision.status == status)
    rows = session.scalars(
        query.order_by(BaselineRevision.id.desc())
    ).all()
    items = [
        {
            "id": revision.id,
            "version_no": revision.version_no,
            "status": revision.status,
            "module_count": revision.module_count,
            "function_count": revision.function_count,
            "feature_point_count": revision.feature_point_count,
            "label_count": revision.label_count,
            "submitted_by": revision.submitted_by,
            "submitted_at": revision.submitted_at,
            "reviewed_by": revision.reviewed_by,
            "reviewed_at": revision.reviewed_at,
            "review_comment": revision.review_comment,
            "created_at": revision.created_at,
        }
        for revision in rows
    ]
    return _page(items, page, page_size)


def get_revision(session: Session, project_id: int, revision_id: int) -> dict:
    """快照详情，含冻结的结构。"""
    revision = _load_revision(session, project_id, revision_id)
    item = {
        "id": revision.id,
        "version_no": revision.version_no,
        "status": revision.status,
        "module_count": revision.module_count,
        "function_count": revision.function_count,
        "feature_point_count": revision.feature_point_count,
        "label_count": revision.label_count,
        "submitted_by": revision.submitted_by,
        "submitted_at": revision.submitted_at,
        "reviewed_by": revision.reviewed_by,
        "reviewed_at": revision.reviewed_at,
        "review_comment": revision.review_comment,
        "created_at": revision.created_at,
    }
    structure = None
    if revision.structure_json:
        try:
            structure = json.loads(revision.structure_json)
        except json.JSONDecodeError:
            structure = None
    item["structure"] = structure
    return item


def _collect_structure(
    session: Session, project_id: int, *, approved: set | None = None
) -> tuple[list[dict], dict[str, int]]:
    """当前三级结构（归档排除）。`approved` 非空时只保留通过集合里的节点。

    过滤顺序是「模块 → 功能 → 功能点」：父不在集合，子根本不会进入下一层
    查询，因此天然实现「父被驳回 → 子出局」。
    """
    modules = session.scalars(
        select(BaselineModule)
        .where(BaselineModule.project_id == project_id, BaselineModule.status == "active")
        .order_by(BaselineModule.sort_order, BaselineModule.id)
    ).all()
    if approved is not None:
        modules = [
            module for module in modules if ("module", module.id) in approved
        ]
    module_ids = [module.id for module in modules]
    functions = (
        session.scalars(
            select(BaselineFunction)
            .where(
                BaselineFunction.project_id == project_id,
                BaselineFunction.status == "active",
                BaselineFunction.module_id.in_(module_ids),
            )
            .order_by(BaselineFunction.id)
        ).all()
        if module_ids
        else []
    )
    if approved is not None:
        functions = [
            function
            for function in functions
            if ("function", function.id) in approved
        ]
    function_ids = [function.id for function in functions]
    points = (
        session.scalars(
            select(BaselineFeaturePoint)
            .where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFeaturePoint.function_id.in_(function_ids),
            )
            .order_by(BaselineFeaturePoint.id)
        ).all()
        if function_ids
        else []
    )
    if approved is not None:
        points = [
            point
            for point in points
            if ("feature_point", point.id) in approved
        ]

    points_by_function: dict[int, list[BaselineFeaturePoint]] = {}
    for point in points:
        points_by_function.setdefault(point.function_id, []).append(point)
    functions_by_module: dict[int, list[BaselineFunction]] = {}
    for function in functions:
        functions_by_module.setdefault(function.module_id, []).append(function)

    structure = []
    for module in modules:
        module_functions = []
        for function in functions_by_module.get(module.id, []):
            module_functions.append(
                {
                    "id": function.id,
                    "name": function.name,
                    "description": function.description,
                    # 12.7 期：三字段进快照。快照是「审核通过时的完整定义」，
                    # 不存 = 历史快照永久丢失三字段，回看时看到的定义不完整。
                    "ui_elements": function.ui_elements,
                    "constraints": function.constraints,
                    "expected_results": function.expected_results,
                    # 17 期：字段分工两列进快照（历史快照不丢信息）。
                    "function_desc": function.function_desc,
                    "api_info": function.api_info,
                    "version_no": function.version_no,
                    "source_type": function.source_type,
                    "feature_points": [
                        {
                            "id": point.id,
                            "name": point.name,
                            "description": point.description,
                            "ui_elements": point.ui_elements,
                            "constraints": point.constraints,
                            "expected_results": point.expected_results,
                            "function_desc": point.function_desc,
                            "api_info": point.api_info,
                            "source_type": point.source_type,
                        }
                        for point in points_by_function.get(function.id, [])
                    ],
                }
            )
        structure.append(
            {
                "id": module.id,
                "name": module.name,
                "description": module.description,
                "ui_elements": module.ui_elements,
                "constraints": module.constraints,
                "expected_results": module.expected_results,
                "function_desc": module.function_desc,
                "api_info": module.api_info,
                "sort_order": module.sort_order,
                "source_type": module.source_type,
                "functions": module_functions,
            }
        )

    counts = {
        "modules": len(modules),
        "functions": len(functions),
        "feature_points": len(points),
    }
    return structure, counts


def _freeze_structure(
    session: Session, project_id: int, *, approved: set | None = None
) -> tuple[str, dict[str, int]]:
    """把当前三级结构冻结成 JSON 文本，并给出各级计数。

    归档模块及其功能不参与新快照（spec §2.3 第 5 条），计数也不含它们；
    传 `approved` 时只冻结这一轮通过的节点（AC-133）。
    """
    structure, counts = _collect_structure(session, project_id, approved=approved)
    return json.dumps(structure, ensure_ascii=False), counts


def _next_version_no(session: Session, project_id: int) -> int:
    """下一个快照版本号。项目内从 0 开始递增（v1.0、v1.1…）。"""
    current = session.scalar(
        select(func.max(BaselineRevision.version_no)).where(
            BaselineRevision.project_id == project_id,
            BaselineRevision.status == "approved",
        )
    )
    return int(current) + 1 if current is not None else 0


def _copy_labels_forward(
    session: Session,
    project_id: int,
    revision_id: int,
    *,
    approved: set | None = None,
) -> int:
    """把上一份快照的**生效**标签复制成新行，挂在当前版本下。

    已清除的标签不复制；当前版本已有的同类型标签不重复复制；
    传 `approved` 时只复制挂在通过节点上的标签（AC-134）。
    """
    previous = session.scalar(
        select(BaselineRevision)
        .where(
            BaselineRevision.project_id == project_id,
            BaselineRevision.status == "approved",
            BaselineRevision.id != revision_id,
        )
        .order_by(BaselineRevision.version_no.desc(), BaselineRevision.id.desc())
    )
    if previous is None:
        return 0

    source_labels = session.scalars(
        select(BaselineLabel).where(
            BaselineLabel.project_id == project_id,
            BaselineLabel.revision_id == previous.id,
            BaselineLabel.status == "active",
        )
    ).all()

    existing = {
        (label.target_type, label.target_id, label.label_type)
        for label in session.scalars(
            select(BaselineLabel).where(
                BaselineLabel.project_id == project_id,
                BaselineLabel.revision_id == revision_id,
                BaselineLabel.status == "active",
            )
        ).all()
    }

    copied = 0
    for label in source_labels:
        if approved is not None and (label.target_type, label.target_id) not in approved:
            continue
        key = (label.target_type, label.target_id, label.label_type)
        if key in existing:
            continue
        existing.add(key)
        session.add(
            BaselineLabel(
                project_id=project_id,
                revision_id=revision_id,
                target_type=label.target_type,
                target_id=label.target_id,
                label_type=label.label_type,
                source_analysis_id=label.source_analysis_id,
                confirmed_by=label.confirmed_by,
                confirmed_at=label.confirmed_at,
            )
        )
        copied += 1
    session.flush()
    return copied


# ------------------------------------------------- 保留策略（T62）


def get_retention(session: Session, project_id: int) -> dict:
    """保留策略状态：上限、快照数、待清理候选、告警。"""
    project = _ensure_project(session, project_id)
    max_count = project.baseline_snapshot_max_count

    snapshots = session.scalars(
        select(BaselineRevision)
        .where(BaselineRevision.project_id == project_id, BaselineRevision.status == "approved")
        .order_by(BaselineRevision.version_no, BaselineRevision.id)
    ).all()

    candidates: list[dict] = []
    warnings: list[str] = []
    if max_count is not None and len(snapshots) > max_count:
        for revision in snapshots[: len(snapshots) - max_count]:
            referenced = _snapshot_references(session, revision.id)
            candidates.append(
                {
                    "id": revision.id,
                    "version_no": revision.version_no,
                    "referenced_count": len(referenced),
                    "refs": referenced,
                    "created_at": revision.created_at.isoformat(),
                }
            )
        blocked = [c for c in candidates if c["referenced_count"] > 0]
        if blocked:
            warnings.append(
                f"{len(blocked)} 份快照达到保留上限但因被引用不可清理，"
                "请先解除引用或调高保留上限"
            )

    return {
        "max_count": max_count,
        "enabled": max_count is not None,
        "snapshot_count": len(snapshots),
        "keep_count": max_count if max_count is not None else len(snapshots),
        "candidates": candidates,
        "warnings": warnings,
    }


def update_retention(
    session: Session, *, project_id: int, actor: User, max_count: int | None
) -> Project:
    """设置保留上限。`None` 表示关闭策略（永久保留）。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    project = _ensure_project(session, project_id)
    before = project.baseline_snapshot_max_count
    project.baseline_snapshot_max_count = max_count
    session.flush()

    write_audit(
        session,
        "baseline.retention.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="project",
        target_id=project_id,
        before_data={"baseline_snapshot_max_count": before},
        after_data={"baseline_snapshot_max_count": max_count},
    )
    session.commit()
    return project


def _snapshot_references(session: Session, revision_id: int) -> list[dict]:
    """快照的引用来源。

    标签、增量分析（以及后续的测试点、用例、报告）各类来源统一在
    `app/baselines/references.py` 里按「来源解析器」拆开，
    新增来源只写解析器、不动这里。

    返回带 `target_name`：用户认对象靠业务名称，不靠内部 ID。
    """
    return snapshot_references(session, revision_id)


def _referenced_message(refs: list[dict]) -> str:
    """按引用来源给一句人话。

    只被标签引用时说「标签引用」；被增量分析引用时说「增量分析引用」；
    混在一起时取标签那句——用户先要处理的是标签。
    """
    source_types = {ref.get("source_type", "") for ref in refs}
    if source_types & {"baseline_function", "baseline_feature_point"}:
        return "该快照仍被标签引用，清理前请先解除引用"
    if "incremental_analysis" in source_types:
        return "该快照仍被增量分析引用，清理前请先解除引用"
    return "该快照仍被引用，清理前请先解除引用"


def delete_revision(
    session: Session, *, project_id: int, revision_id: int, actor: User
) -> dict:
    """删快照。

    被**生效**标签引用的快照禁止删除（只告警）；
    仅剩已清除标签的快照可以删，其已清除标签行随之删除。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    revision = _load_revision(session, project_id, revision_id)
    if revision.status != "approved":
        raise InvalidReviewStatus("只有审核通过的快照可以删除")

    refs = _snapshot_references(session, revision_id)
    if refs:
        raise SnapshotReferenced(
            _referenced_message(refs),
            refs=refs,
            referenced_count=len(refs),
        )

    cleared_rows = session.scalars(
        select(BaselineLabel).where(BaselineLabel.revision_id == revision_id)
    ).all()
    for label in cleared_rows:
        session.delete(label)
    session.flush()

    before = {"version_no": revision.version_no, "status": revision.status}
    session.delete(revision)
    session.flush()

    write_audit(
        session,
        "baseline.snapshot.delete",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_revision",
        target_id=revision_id,
        before_data=before,
        reason="retention_cleanup",
    )
    session.commit()
    return {"deleted": True, "cleared_label_count": len(cleared_rows)}


# ------------------------------------------------- 从文档推导基线（T90）

DERIVE_TASK_TYPE = "document_parse"
DERIVE_SOURCE_TYPE = "document_derived"
DERIVE_SOURCE_METHOD = "baseline_reverse"


def _load_derive_document(
    session: Session, *, project_id: int, document_id: int
) -> Document:
    document = session.scalar(
        select(Document).where(
            Document.id == document_id, Document.project_id == project_id
        )
    )
    if document is None:
        raise DocumentNotFound("文档不存在")
    return document


def _load_derive_version(
    session: Session, *, document_id: int, version_id: int
) -> DocumentVersion:
    version = session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == document_id,
        )
    )
    if version is None:
        raise DocumentVersionNotFound("版本不存在")
    return version


def _load_derive(session: Session, project_id: int, derive_id: int) -> BaselineDerive:
    derive = session.scalar(
        select(BaselineDerive).where(
            BaselineDerive.id == derive_id,
            BaselineDerive.project_id == project_id,
        )
    )
    if derive is None:
        raise BaselineDeriveNotFound("推导记录不存在")
    return derive


def _mark_derive_failed(
    session: Session, derive: BaselineDerive, *, code: str, message: str | None
) -> None:
    """失败留痕在业务记录上，不写审计（与 05 的口径一致）。"""
    derive.status = "failed"
    derive.error_code = code
    derive.error_message = (message or "")[:500]
    derive.finished_at = _now()
    session.flush()
    session.commit()


def _new_candidate(
    *,
    project_id: int,
    derive_id: int,
    parent_id: int | None,
    node: derive_engine.CandidateNode,
) -> BaselineDeriveCandidate:
    return BaselineDeriveCandidate(
        project_id=project_id,
        derive_id=derive_id,
        parent_id=parent_id,
        entity_type=node.entity_type,
        name=node.name,
        description=node.description,
        # 12.7 期：三个结构化字段随候选一起落库——
        # 候选是「待用户确认的草稿」，三字段得有地方放。
        ui_elements=node.ui_elements,
        constraints=node.constraints,
        expected_results=node.expected_results,
        # 17 期：字段分工两列随候选一起落库。
        function_desc=node.function_desc,
        api_info=node.api_info,
        source_chapter_id=node.source_chapter_id,
        source_chapter_title=node.source_chapter_title,
        confidence=node.confidence,
        rationale=node.rationale,
    )


def _persist_candidates(
    session: Session,
    *,
    project_id: int,
    derive_id: int,
    modules: list[derive_engine.CandidateNode],
) -> dict[str, int]:
    """把候选树递归落库，返回各级计数。"""
    counts = {"modules": 0, "functions": 0, "feature_points": 0}

    for module in modules:
        module_row = _new_candidate(
            project_id=project_id, derive_id=derive_id, parent_id=None, node=module
        )
        session.add(module_row)
        session.flush()
        counts["modules"] += 1

        for function in module.children:
            function_row = _new_candidate(
                project_id=project_id,
                derive_id=derive_id,
                parent_id=module_row.id,
                node=function,
            )
            session.add(function_row)
            session.flush()
            counts["functions"] += 1

            for point in function.children:
                session.add(
                    _new_candidate(
                        project_id=project_id,
                        derive_id=derive_id,
                        parent_id=function_row.id,
                        node=point,
                    )
                )
                counts["feature_points"] += 1

    session.flush()
    return counts


def _finish_progress(
    task_id: str | None,
    *,
    project_id: int,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    """写进度的终态。**没传 task_id 就什么都不做**。

    进度写在进程内存里，写失败**绝不能影响推导本身**——
    所以这里吞掉异常只记日志。
    """
    if not task_id:
        return
    try:
        progress_store.finish(
            task_id,
            project_id=project_id,
            status=status,
            error_code=error_code,
            error_message=error_message,
        )
    except Exception:  # noqa: BLE001 - 进度写不进去不能拖垮推导
        logger.warning("写进度终态失败：task_id=%s", task_id, exc_info=True)


def run_document_derive(
    session: Session,
    *,
    project_id: int,
    actor: User,
    document_id: int,
    document_version_id: int,
    template_id: int,
    provider: LLMProvider,
    progress_task_id: str | None = None,
) -> BaselineDerive:
    """发起一次推导（同步跑完）。

    校验顺序固定：项目（404/409/403）→ 文档（404）→ 版本（404/400）
    → 模板（400）。失败只留痕在 `baseline_derives`，不写审计。

    **12.9 期**：`progress_task_id` 非空时，把章节进度写进
    `app/common/progress.py`（**进程内存**，不碰业务事务）。
    整次推导仍是**一个事务**，commit 位置不变——
    「推导失败整批回滚」的语义**零变化**。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    document = _load_derive_document(
        session, project_id=project_id, document_id=document_id
    )
    version = _load_derive_version(
        session, document_id=document_id, version_id=document_version_id
    )
    if version.status != "active":
        raise DocumentVersionNotAnalyzable("只有生效版本的文档可以推导基线")

    template = session.get(PromptTemplate, template_id)
    if (
        template is None
        or template.task_type != DERIVE_TASK_TYPE
        or template.status != "active"
    ):
        raise PromptTemplateInvalid("提示词模板不存在、未启用或类型不是文档推导")

    derive = BaselineDerive(
        project_id=project_id,
        document_id=document_id,
        document_version_id=document_version_id,
        template_id=template_id,
        template_version=template.version_no,
        provider=getattr(provider, "name", "mock"),
        status="running",
        started_at=_now(),
        created_by=actor.id,
    )
    session.add(derive)
    session.flush()

    limit = get_settings().incremental_max_input_chars
    chapters = documents_service.list_chapters(
        session,
        project_id=project_id,
        document_id=document_id,
        version_id=document_version_id,
    )
    existing_brief = derive_engine.render_existing_brief(
        session, project_id=project_id, max_chars=limit
    )

    # 12.9 期：进度走**独立**存储（进程内存），与业务事务彻底解耦。
    # 写进 `baseline_derives` 是不可行的——整次推导一个事务，
    # 未提交的数据轮询接口在 REPEATABLE-READ 下读不到。
    on_chapter = None
    if progress_task_id:
        progress_store.start(
            progress_task_id,
            task_type="baseline_derive",
            project_id=project_id,
            total=len(derive_engine.flatten_chapters(chapters)),
        )

        def on_chapter(progress: derive_engine.ChapterProgress) -> None:
            """每章处理完更新进度。**只写内存，不碰业务 session。**"""
            progress_store.update(
                progress_task_id,
                project_id=project_id,
                line=progress_store.ProgressLogLine(
                    index=progress.index,
                    total=progress.total,
                    title=progress.title,
                    level=progress.level,
                    new_modules=progress.new_modules,
                    new_functions=progress.new_functions,
                    new_points=progress.new_points,
                    skipped_reason=progress.skipped_reason,
                ),
            )

    try:
        result = derive_engine.run_derive(
            provider=provider,
            template=template,
            document_name=document.name,
            version_no=version.version_no,
            chapters=chapters,
            existing_brief=existing_brief,
            max_chars=limit,
            on_chapter=on_chapter,
        )
    except AppError as exc:
        _mark_derive_failed(
            session, derive, code=exc.code, message=exc.message
        )
        _finish_progress(
            progress_task_id,
            project_id=project_id,
            status=progress_store.STATUS_FAILED,
            error_code=exc.code,
            error_message=exc.message,
        )
        raise
    except Exception as exc:  # provider 抛任何异常都算调用失败
        message = f"推导模型调用失败：{exc}"
        _mark_derive_failed(session, derive, code="LLM_CALL_FAILED", message=message)
        _finish_progress(
            progress_task_id,
            project_id=project_id,
            status=progress_store.STATUS_FAILED,
            error_code="LLM_CALL_FAILED",
            error_message=message,
        )
        raise LLMCallFailed(message) from exc

    counts = _persist_candidates(
        session, project_id=project_id, derive_id=derive.id, modules=result.modules
    )
    failed_chapters = sum(
        1
        for item in result.skipped_chapters
        if item.get("reason") == derive_engine.LLM_OUTPUT_INVALID_REASON
    )
    stats = {
        "chapter_count": result.chapter_count,
        "processed_count": result.processed_count,
        "candidate_count": sum(counts.values()),
        "module_count": counts["modules"],
        "function_count": counts["functions"],
        "feature_point_count": counts["feature_points"],
        "skipped_chapters": result.skipped_chapters,
        # 18 期 T299a / AC-512：部分失败统计（仅计数，不含原始响应正文）。
        "failed_chapters": failed_chapters,
        "partial_failure": failed_chapters > 0,
        # 19 期 T317（AC-531 / S7）：跨章上下文是否被预算（25% 独立上限）截断
        "context_truncated": result.context_truncated,
        # 19 期 T318（AC-533 / D14）：阶段 2 全局归并是否被跳过 + 原因
        # （与 `partial_failure` 章节失败区分：阶段 2 降级不置 `partial_failure`）。
        "merge_skipped": result.merge_skipped,
        "merge_skip_reason": result.merge_skip_reason,
    }
    derive.stats = stats
    # 19 期 T318（AC-533 / R45）：阶段 2 固定 +1 次（失败也记 1 次），总调用 = 章数 + 1。
    derive.call_count = result.chapter_count + 1
    derive.status = "succeeded"
    derive.finished_at = _now()
    session.flush()

    _finish_progress(
        progress_task_id,
        project_id=project_id,
        status=progress_store.STATUS_SUCCEEDED,
    )

    write_audit(
        session,
        "baseline.derive.run",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_derive",
        target_id=derive.id,
        after_data={
            "document_id": document_id,
            "document_version_id": document_version_id,
            "template_id": template_id,
            "provider": derive.provider,
            # 19 期 T316b（AC-541 / D13）：模型参数可核——记录**实际传给 provider 的值**
            # （provider 不回显能力时同样按传入值记）：模型名 / 固定温度 0 / 输出上界（无则 null）。
            "model": getattr(provider, "model", None) or getattr(provider, "name", None),
            "temperature": derive_engine.DERIVE_TEMPERATURE,
            "max_tokens": getattr(provider, "max_tokens", None),
            "stats": stats,
            # 19 期 T318（AC-533 / R45）：模型调用总次数——与 `baseline_derives.call_count`
            # 两处对照（阶段 2 固定 +1 次，失败也记 1 次）。
            "model_call_count": derive.call_count,
        },
    )
    session.commit()
    return derive


def list_derives(
    session: Session,
    project_id: int,
    *,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """推导记录列表，新记录在前。"""
    rows = session.scalars(
        select(BaselineDerive)
        .where(BaselineDerive.project_id == project_id)
        .order_by(BaselineDerive.id.desc())
    ).all()
    items = [
        {
            "id": row.id,
            "provider": row.provider,
            "status": row.status,
            "document_id": row.document_id,
            "document_version_id": row.document_version_id,
            "template_id": row.template_id,
            "stats": row.stats,
            "error_code": row.error_code,
            "error_message": row.error_message,
            "started_at": row.started_at,
            "finished_at": row.finished_at,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return _page(items, page, page_size)


def get_progress(task_id: str, project_id: int) -> dict:
    """读一次长耗时任务的进度快照。

    **12.9 期**：进度存在进程内存里（`app/common/progress.py`），
    不在数据库里——整次推导是一个事务，未提交的数据轮询读不到，
    要读到就得逐章提交，那会破坏「推导失败整批回滚」的语义。

    任务不存在 / 不属于本项目 → **404 `BASELINE_DERIVE_NOT_FOUND`**（零新增错误码）。
    用 404 而不是 403 是为了**不泄露任务是否存在**。
    """
    snapshot = progress_store.get(task_id, project_id=project_id)
    if snapshot is None:
        raise BaselineDeriveNotFound("推导进度不存在或已过期")
    return {
        "task_id": snapshot.task_id,
        "task_type": snapshot.task_type,
        "status": snapshot.status,
        "total": snapshot.total,
        "completed": snapshot.completed,
        "current_chapter_title": snapshot.current_chapter_title,
        "logs": [
            {
                "index": line.index,
                "total": line.total,
                "title": line.title,
                "level": line.level,
                "new_modules": line.new_modules,
                "new_functions": line.new_functions,
                "new_points": line.new_points,
                "skipped_reason": line.skipped_reason,
            }
            for line in snapshot.logs
        ],
        "error_code": snapshot.error_code,
        "error_message": snapshot.error_message,
        "started_at": snapshot.started_at,
        "finished_at": snapshot.finished_at,
    }


def get_derive_detail(session: Session, project_id: int, derive_id: int) -> dict:
    """推导详情 + 候选树（空子列表返回 None，前端渲染更简单）。"""
    derive = _load_derive(session, project_id, derive_id)
    document = session.get(Document, derive.document_id)
    rows = session.scalars(
        select(BaselineDeriveCandidate)
        .where(BaselineDeriveCandidate.derive_id == derive.id)
        .order_by(BaselineDeriveCandidate.id)
    ).all()

    by_parent: dict[int | None, list[BaselineDeriveCandidate]] = {}
    for row in rows:
        by_parent.setdefault(row.parent_id, []).append(row)

    def build(row: BaselineDeriveCandidate) -> dict:
        children = [build(child) for child in by_parent.get(row.id, [])]
        return {
            "id": row.id,
            "parent_id": row.parent_id,
            "entity_type": row.entity_type,
            "name": row.name,
            "description": row.description,
            # 12.7 期：三个结构化字段随候选返回——
            # 用户在「确认采纳」抽屉里要能看到模型拆出的三字段。
            "ui_elements": row.ui_elements,
            "constraints": row.constraints,
            "expected_results": row.expected_results,
            # 17 期：字段分工两列随候选返回。
            "function_desc": row.function_desc,
            "api_info": row.api_info,
            "source_chapter_title": row.source_chapter_title,
            "confidence": row.confidence,
            "rationale": row.rationale,
            "status": row.status,
            "children": children or None,
        }

    return {
        "id": derive.id,
        "provider": derive.provider,
        "status": derive.status,
        "document_id": derive.document_id,
        "document_version_id": derive.document_version_id,
        "template_id": derive.template_id,
        "document_name": document.name if document is not None else None,
        "stats": derive.stats,
        "error_code": derive.error_code,
        "error_message": derive.error_message,
        "started_at": derive.started_at,
        "finished_at": derive.finished_at,
        "created_at": derive.created_at,
        "candidates": [build(row) for row in by_parent.get(None, [])],
    }


def _subtree_candidates(
    session: Session, root: BaselineDeriveCandidate
) -> list[BaselineDeriveCandidate]:
    """前序收集一棵候选子树（含根）。"""
    rows = session.scalars(
        select(BaselineDeriveCandidate)
        .where(BaselineDeriveCandidate.derive_id == root.derive_id)
        .order_by(BaselineDeriveCandidate.id)
    ).all()
    children: dict[int, list[BaselineDeriveCandidate]] = {}
    for row in rows:
        if row.parent_id is not None:
            children.setdefault(row.parent_id, []).append(row)

    collected: list[BaselineDeriveCandidate] = []

    def walk(node: BaselineDeriveCandidate) -> None:
        collected.append(node)
        for child in children.get(node.id, []):
            walk(child)

    walk(root)
    return collected


def delete_derive_candidate(
    session: Session,
    *,
    project_id: int,
    derive_id: int,
    candidate_id: int,
    actor: User,
) -> dict:
    """删一个候选（草稿阶段）。子候选随之删除。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    derive = _load_derive(session, project_id, derive_id)
    if derive.status != "succeeded":
        raise BaselineDeriveStatusInvalid("推导未成功，不能修改候选")

    candidate = session.scalar(
        select(BaselineDeriveCandidate).where(
            BaselineDeriveCandidate.id == candidate_id,
            BaselineDeriveCandidate.derive_id == derive.id,
            BaselineDeriveCandidate.project_id == project_id,
        )
    )
    if candidate is None:
        raise AdoptCandidateNotFound("候选不存在")
    if candidate.status != "pending":
        raise AdoptAlreadyDecided("已采纳或已跳过的候选不能删除")

    removed = _subtree_candidates(session, candidate)
    # 自引用外键没有 ORM 关系，必须「最深先删 + 逐条 flush」，
    # 否则工作单元按表批量发 SQL 会撞 fk_bcandidates_parent。
    for row in reversed(removed):
        session.delete(row)
        session.flush()
    session.commit()
    return {"deleted": True, "deleted_count": len(removed)}


def _trace_kwargs(
    derive: BaselineDerive, candidate: BaselineDeriveCandidate
) -> dict:
    """采纳时写入结构表的追溯字段（AC-126）。

    ⚠️ `baseline_modules` **没有**逐章节追溯列（结构表零改动），
    模块行只写 `source_type`；文档 / 版本 / 章节的追溯落在功能与功能点行。
    """
    return {
        "source_type": DERIVE_SOURCE_TYPE,
        "source_document_id": derive.document_id,
        "source_version_id": derive.document_version_id,
        "source_chapter_id": candidate.source_chapter_id,
        "source_chapter_title": candidate.source_chapter_title,
        "source_method": DERIVE_SOURCE_METHOD,
        "source_analysis_id": None,
    }


def _decide_candidate(
    candidate: BaselineDeriveCandidate, entity_type: str, entity_id: int
) -> None:
    candidate.status = "adopted"
    candidate.adopted_entity_type = entity_type
    candidate.adopted_entity_id = entity_id


def _adopt_module_children(
    session: Session,
    *,
    derive: BaselineDerive,
    module_candidate: BaselineDeriveCandidate,
    module_id: int,
    actor: User,
    created: dict,
    reused: dict,
) -> None:
    """把模块候选下的功能 / 功能点挂到目标模块。

    同名功能 / 功能点**自动复用**（不写行、不改已有行）——请求体只传顶层
    模块，子级没有独立 action 可表达，自动复用是唯一不覆盖又能落地的选择。
    """
    function_candidates = session.scalars(
        select(BaselineDeriveCandidate)
        .where(
            BaselineDeriveCandidate.derive_id == derive.id,
            BaselineDeriveCandidate.parent_id == module_candidate.id,
            BaselineDeriveCandidate.entity_type == "function",
        )
        .order_by(BaselineDeriveCandidate.id)
    ).all()

    for function_candidate in function_candidates:
        if function_candidate.status != "pending":
            continue
        function = session.scalar(
            select(BaselineFunction).where(
                BaselineFunction.module_id == module_id,
                BaselineFunction.name == function_candidate.name,
            )
        )
        if function is not None:
            reused["functions"] += 1
        else:
            function = BaselineFunction(
                project_id=derive.project_id,
                module_id=module_id,
                name=function_candidate.name,
                description=function_candidate.description,
                # 12.7 期：三个结构化字段从候选写入结构表。
                ui_elements=function_candidate.ui_elements,
                constraints=function_candidate.constraints,
                expected_results=function_candidate.expected_results,
                # 17 期：字段分工两列从候选写入结构表。
                function_desc=function_candidate.function_desc,
                api_info=function_candidate.api_info,
                created_by=actor.id,
                **_trace_kwargs(derive, function_candidate),
            )
            session.add(function)
            session.flush()
            created["functions"] += 1
        _decide_candidate(function_candidate, "function", function.id)

        point_candidates = session.scalars(
            select(BaselineDeriveCandidate)
            .where(
                BaselineDeriveCandidate.derive_id == derive.id,
                BaselineDeriveCandidate.parent_id == function_candidate.id,
                BaselineDeriveCandidate.entity_type == "feature_point",
            )
            .order_by(BaselineDeriveCandidate.id)
        ).all()
        for point_candidate in point_candidates:
            if point_candidate.status != "pending":
                continue
            point = session.scalar(
                select(BaselineFeaturePoint).where(
                    BaselineFeaturePoint.function_id == function.id,
                    BaselineFeaturePoint.name == point_candidate.name,
                )
            )
            if point is not None:
                reused["feature_points"] += 1
            else:
                point = BaselineFeaturePoint(
                    project_id=derive.project_id,
                    function_id=function.id,
                    name=point_candidate.name,
                    description=point_candidate.description,
                    # 12.7 期：三个结构化字段从候选写入结构表。
                    ui_elements=point_candidate.ui_elements,
                    constraints=point_candidate.constraints,
                    expected_results=point_candidate.expected_results,
                    # 17 期：字段分工两列从候选写入结构表。
                    function_desc=point_candidate.function_desc,
                    api_info=point_candidate.api_info,
                    created_by=actor.id,
                    **_trace_kwargs(derive, point_candidate),
                )
                session.add(point)
                session.flush()
                created["feature_points"] += 1
            _decide_candidate(point_candidate, "feature_point", point.id)


def adopt_derive_candidates(
    session: Session,
    *,
    project_id: int,
    derive_id: int,
    actor: User,
    items: list,
) -> dict:
    """采纳顶层模块候选：`create` 新建、`reuse` 复用、`skip` 跳过。

    **绝不覆盖同名实体**：`create` 撞名直接 409，由前端引导用户
    复用或改名；`reuse` 只改候选的指向，不动已有行的任何字段。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    derive = _load_derive(session, project_id, derive_id)
    if derive.status != "succeeded":
        raise BaselineDeriveStatusInvalid("推导未成功，不能采纳候选")

    created = {"modules": 0, "functions": 0, "feature_points": 0}
    reused = {"modules": 0, "functions": 0, "feature_points": 0}
    skipped = {"modules": 0, "functions": 0, "feature_points": 0}
    results: list[dict] = []

    for item in items:
        candidate = session.scalar(
            select(BaselineDeriveCandidate).where(
                BaselineDeriveCandidate.id == item.candidate_id,
                BaselineDeriveCandidate.derive_id == derive.id,
                BaselineDeriveCandidate.project_id == project_id,
            )
        )
        if candidate is None:
            raise AdoptCandidateNotFound("候选不存在")
        if candidate.entity_type != "module":
            raise AdoptTargetInvalid("只能采纳顶层模块候选")
        if candidate.status != "pending":
            raise AdoptAlreadyDecided("候选已被采纳或跳过")

        if item.action == "skip":
            key_of = {
                "module": "modules",
                "function": "functions",
                "feature_point": "feature_points",
            }
            for row in _subtree_candidates(session, candidate):
                if row.status == "pending":
                    row.status = "skipped"
                    skipped[key_of[row.entity_type]] += 1
            results.append(
                {
                    "candidate_id": candidate.id,
                    "entity_type": "module",
                    "entity_id": None,
                    "name": candidate.name,
                    "action": "skip",
                }
            )
            continue

        if item.action == "reuse":
            if item.existing_entity_id is None:
                raise AdoptTargetInvalid("复用必须指定已有模块")
            module = session.scalar(
                select(BaselineModule).where(
                    BaselineModule.id == item.existing_entity_id,
                    BaselineModule.project_id == project_id,
                )
            )
            if module is None:
                raise AdoptTargetInvalid("复用的模块不存在或不属于该项目")
            _decide_candidate(candidate, "module", module.id)
            reused["modules"] += 1
        else:  # create
            name = (item.name or candidate.name).strip()
            if not name:
                raise AdoptTargetInvalid("新建时名称不能为空")
            module = BaselineModule(
                project_id=project_id,
                name=name,
                description=candidate.description,
                # 12.7 期：三个结构化字段从候选写入结构表。
                ui_elements=candidate.ui_elements,
                constraints=candidate.constraints,
                expected_results=candidate.expected_results,
                # 17 期：字段分工两列从候选写入结构表。
                function_desc=candidate.function_desc,
                api_info=candidate.api_info,
                source_type=DERIVE_SOURCE_TYPE,
                created_by=actor.id,
            )
            _guarded_insert(
                session, module, DuplicateModuleName,
                "同项目已存在同名模块，请选择复用或改名新建",
            )
            _decide_candidate(candidate, "module", module.id)
            created["modules"] += 1

        _adopt_module_children(
            session,
            derive=derive,
            module_candidate=candidate,
            module_id=module.id,
            actor=actor,
            created=created,
            reused=reused,
        )
        results.append(
            {
                "candidate_id": candidate.id,
                "entity_type": "module",
                "entity_id": module.id,
                "name": module.name,
                "action": item.action,
            }
        )

    session.flush()

    write_audit(
        session,
        "baseline.derive.adopt",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_derive",
        target_id=derive.id,
        after_data={
            "derive_id": derive.id,
            "created": created,
            "reused": reused,
            "skipped": skipped,
        },
    )
    session.commit()

    return {
        "derive_id": derive.id,
        "adopted_count": sum(created.values()),
        "created": created,
        "reused": reused,
        "skipped": skipped,
        "items": results,
    }
