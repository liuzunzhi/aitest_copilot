"""变更波及分析（影响面探测）· 接口层（13 期）。

前缀 `/api/projects/{project_id}/incremental`（与 `router.py:36` 同）：

- `GET  /analyses/{analysis_id}/impact`             实时扫描（**只读**）
- `POST /analyses/{analysis_id}/impact/review`      评审回写（写标签 + 映射）
- `GET  /analyses/{analysis_id}/changed-entities`   变更实体清单（**只读**，独立分页）
- `GET  /analyses/{analysis_id}/new-drafts`         草稿列表（只读）
- `PATCH /new-drafts/{draft_id}`                    编辑草稿
- `POST /new-drafts/{draft_id}/adopt`               采纳草稿进基线
- `POST /new-drafts/{draft_id}/skip`                丢弃草稿
- `POST /analyses/{analysis_id}/settle`             结清本轮变更（**限管理员**）

**既有端点零改动**：本文件是**独立路由文件**，`app/incremental/router.py`
的 10 个端点与 `links_router.py` 的 8 个端点一个字节都没动
（spec §5.1）。

**权限口径**（spec §3.6）：

| 角色 | 行为 |
|---|---|
| 项目管理员 | 全部可用 |
| 普通成员 | 全部可用**（结清除外）**（用户明确「普通项目成员可…勾选评审实体」） |
| **访客（Guest）** | **403 `GUEST_NOT_ALLOWED`**（新增码） |
| 非成员 | 403 `NOT_PROJECT_MEMBER`（既有码） |

**访客为什么单独拦截**：访客**是**项目成员（`role='guest'`），
`ensure_member` 会放行。用 `NOT_PROJECT_MEMBER` 兜底文案不准确——
它是「角色受限」，不是「不是成员」。所以每个端点都走同一个
`_reject_guest` 辅助函数，**不重复写一遍遍**。

**结清端点例外**：它走 `ensure_admin`（不是访客拦截）——
访客与普通成员一样得到 **403 `NOT_PROJECT_ADMIN`**（spec §3.6 备注）。
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.baselines import new_drafts as drafts_service
from app.common import permissions
from app.common.db import get_db
from app.common.deps import current_user
from app.common.errors import GuestNotAllowed
from app.incremental import impact as impact_engine
from app.incremental import service
from app.incremental.schemas import (
    BaselineContentOut,
    ChangedEntityOut,
    ChangedEntityPageOut,
    ImpactEdgeOut,
    ImpactEntityOut,
    ImpactPathOut,
    ImpactReviewIn,
    ImpactReviewOut,
    ImpactScanOut,
    ImpactSeedOut,
    ImpactSettleOut,
    ImpactStatsOut,
    NewDraftAdoptIn,
    NewDraftAdoptOut,
    NewDraftOut,
    NewDraftPageOut,
    NewDraftUpdateIn,
)
from app.models.project import ProjectMember
from app.models.user import User

router = APIRouter(prefix="/api/projects/{project_id}/incremental", tags=["incremental"])

# 列表分页上限（与既有端点一致）
_PAGE_SIZE_MAX = 200


def _reject_guest(session: Session, *, project_id: int, actor: User) -> None:
    """访客拦截（除结清外的每个端点共用）。

    **在 `ensure_member` 之后调用**：先判「是不是成员」（非成员 →
    `NOT_PROJECT_MEMBER`），再判「是不是访客」（访客 → `GUEST_NOT_ALLOWED`）。
    顺序反了会让非成员访客收到 `GUEST_NOT_ALLOWED`，泄露「这项目有访客角色」。

    **结清端点不走这里**：结清走 `ensure_admin`，访客与普通成员一样
    得到 `NOT_PROJECT_ADMIN`（spec §3.6 备注）。
    """
    if actor.global_role == "system_admin":
        return
    member = session.get(ProjectMember, (project_id, actor.id))
    if member is not None and member.role == "guest":
        raise GuestNotAllowed("访客不能访问变更波及分析")


def _parse_chapter_ids(raw: str | None) -> tuple[int, ...]:
    """把 `chapter_ids=1,2,3` 解析成 id 元组。

    **非法值静默忽略**（不报错）：前端多选树可能带着已删除章节的旧 id，
    整个请求 422 会让用户什么都做不了。引擎侧再按「属于当前版本」过滤一次。
    """
    if not raw:
        return ()
    ids: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.append(int(part))
        except ValueError:
            continue
    return tuple(ids)


@router.get("/analyses/{analysis_id}/impact", response_model=ImpactScanOut)
def scan_impact(
    project_id: int,
    analysis_id: int,
    max_hops: int = Query(default=3),
    chapter_ids: str | None = Query(default=None),
    include_history: bool = Query(default=False),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ImpactScanOut:
    """实时扫描波及面。**只读**——不写任何表，结果阅后即焚。

    `max_hops` 越界被**钳制**（不报错）：超出取边界值（1~3）。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)
    analysis = service.load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )

    result = impact_engine.scan_impact(
        session,
        analysis=analysis,
        manual_chapter_ids=_parse_chapter_ids(chapter_ids),
        include_history=include_history,
        max_hops=max_hops,
    )

    return ImpactScanOut(
        seeds=[
            ImpactSeedOut(
                chapter_id=seed.chapter_id,
                chapter_title=seed.chapter_title,
                source=seed.source,
                labels=list(seed.labels),
            )
            for seed in result.seeds
        ],
        paths=[
            ImpactPathOut(
                from_chapter_id=path.from_chapter_id,
                from_chapter_title=path.from_chapter_title,
                to_chapter_id=path.to_chapter_id,
                to_chapter_title=path.to_chapter_title,
                hops=path.hops,
                path_confidence=float(path.path_confidence),
                strength=path.strength,
                chain=[
                    ImpactEdgeOut(
                        link_type=edge.link_type,
                        confidence=float(edge.confidence),
                        rationale=edge.rationale,
                        source=edge.source,
                    )
                    for edge in path.chain
                ],
            )
            for path in result.paths
        ],
        entities=[
            ImpactEntityOut(
                target_type=item.target_type,
                target_id=item.target_id,
                target_name=item.target_name,
                label_type=item.label_type,
                source=item.source,
                chapter_id=item.chapter_id,
                chapter_title=item.chapter_title,
                hops=item.hops,
                path_confidence=float(item.path_confidence),
                strength=item.strength,
                via_chapters=list(item.via_chapters),
                rationale=item.rationale,
                baseline_content=(
                    BaselineContentOut(**item.baseline_content)
                    if item.baseline_content is not None
                    else None
                ),
            )
            for item in result.entities
        ],
        stats=ImpactStatsOut(
            seed_count=len(result.seeds),
            path_count=len(result.paths),
            entity_count=len(result.entities),
            max_hops=result.max_hops,
        ),
    )


@router.post("/analyses/{analysis_id}/settle", response_model=ImpactSettleOut)
def settle_incremental_round(
    project_id: int,
    analysis_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ImpactSettleOut:
    """【结清本轮变更】：归档本轮结论 + 逻辑清除本轮回写的标签。

    **结清限管理员**（spec §3.6）：非管理员 → 403 `NOT_PROJECT_ADMIN`；
    项目已归档 → 409 `PROJECT_ARCHIVED`。

    **幂等**：结清两次 → 第二次返回 `0 / 0`，**200 不报错**。

    **不动草稿**：草稿由用户单独采纳或丢弃。
    """
    # 顺序与既有写接口一致：项目 404 → 归档 409 → 角色 403
    permissions.ensure_writable_project(session, project_id, action="结清本轮变更")
    permissions.ensure_admin(
        session, project_id=project_id, actor=user, action="结清本轮变更"
    )
    analysis = service.load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )

    archived_conclusions, cleared_labels = impact_engine.settle_round(
        session,
        project_id=project_id,
        analysis=analysis,
        actor=user,
    )
    return ImpactSettleOut(
        analysis_id=analysis.id,
        settled_at=datetime.now(timezone.utc),
        archived_conclusions=archived_conclusions,
        cleared_labels=cleared_labels,
    )


@router.post(
    "/analyses/{analysis_id}/impact/review", response_model=ImpactReviewOut
)
def review_impact_entities(
    project_id: int,
    analysis_id: int,
    payload: ImpactReviewIn,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ImpactReviewOut:
    """评审回写：把勾选的实体写成基线标签（**不创建实体**）。

    **必须复用产出段**（`apply.resolve_revision` + `apply.write_labels`），
    否则产生**游离标签**（无 `incremental_labels` 映射），产出段清不掉。

    **不幂等**：同一目标重复评审 → 既有 409 `DUPLICATE_LABEL`。
    目标已归档 → 计入 `skipped_missing`，**不报错**。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)
    analysis = service.load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )

    reviewed_count, skipped_missing = impact_engine.review_entities(
        session,
        project_id=project_id,
        analysis=analysis,
        actor=user,
        items=[item.model_dump() for item in payload.items],
    )
    session.commit()
    return ImpactReviewOut(
        reviewed_count=reviewed_count, skipped_missing=skipped_missing
    )


@router.get(
    "/analyses/{analysis_id}/changed-entities", response_model=ChangedEntityPageOut
)
def list_changed_entities(
    project_id: int,
    analysis_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=_PAGE_SIZE_MAX),
    label_type: str | None = Query(
        default=None, pattern="^(changed|affected|unchanged)$"
    ),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ChangedEntityPageOut:
    """变更实体清单（**只读**）。

    **只收变更类标签**（`changed` / `affected`）——`unchanged` 是「本次没纳入
    回归范围」的实体，不该出现在待评审清单里。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)
    service.load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    result = service.list_changed_entities(
        session,
        project_id=project_id,
        analysis_id=analysis_id,
        label_type=label_type,
        page=page,
        page_size=page_size,
    )
    return ChangedEntityPageOut(
        items=[ChangedEntityOut(**item) for item in result["items"]],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
    )


@router.get("/analyses/{analysis_id}/new-drafts", response_model=NewDraftPageOut)
def list_new_drafts(
    project_id: int,
    analysis_id: int,
    status: str | None = Query(default=None, pattern="^(pending|adopted|skipped)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=_PAGE_SIZE_MAX),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> NewDraftPageOut:
    """草稿列表（分页，可按状态筛）。"""
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)
    service.load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    result = drafts_service.list_drafts(
        session,
        project_id=project_id,
        analysis_id=analysis_id,
        status=status,
        page=page,
        page_size=page_size,
    )
    return NewDraftPageOut(
        items=[NewDraftOut(**item) for item in result["items"]],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
    )


@router.patch("/new-drafts/{draft_id}", response_model=NewDraftOut)
def update_new_draft(
    project_id: int,
    draft_id: int,
    payload: NewDraftUpdateIn,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> NewDraftOut:
    """编辑草稿：改名 / 改描述 / 改归属章节 / 改标签。

    **只处理请求体里出现过的字段**（`exclude_unset`）——只改名字不该把描述清空。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)

    draft = drafts_service.update_draft(
        session,
        project_id=project_id,
        actor=user,
        draft_id=draft_id,
        payload=payload.model_dump(exclude_unset=True),
    )
    session.commit()
    return NewDraftOut(
        id=draft.id,
        analysis_id=draft.analysis_id,
        document_id=draft.document_id,
        document_version_id=draft.document_version_id,
        source_chapter_id=draft.source_chapter_id,
        source_chapter_title=draft.source_chapter_title,
        entity_type=draft.entity_type,
        name=draft.name,
        description=draft.description,
        parent_hint=draft.parent_hint,
        label_type=draft.label_type,
        confidence=float(draft.confidence) if draft.confidence is not None else None,
        rationale=draft.rationale,
        suspected_target_type=draft.suspected_target_type,
        suspected_target_id=draft.suspected_target_id,
        source=draft.source,
        status=draft.status,
        adopted_entity_type=draft.adopted_entity_type,
        adopted_entity_id=draft.adopted_entity_id,
        created_at=draft.created_at,
    )


@router.post("/new-drafts/{draft_id}/adopt", response_model=NewDraftAdoptOut)
def adopt_new_draft(
    project_id: int,
    draft_id: int,
    payload: NewDraftAdoptIn,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> NewDraftAdoptOut:
    """采纳草稿进基线：创建真实实体 + 写标签。

    `parent_id` 是父级 id（功能 → 模块，功能点 → 功能）；缺父级 →
    400 `ADOPT_TARGET_INVALID`。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)

    draft, entity = drafts_service.adopt_draft(
        session,
        project_id=project_id,
        actor=user,
        draft_id=draft_id,
        parent_id=payload.parent_id,
    )
    return NewDraftAdoptOut(
        id=draft.id,
        status=draft.status,
        adopted_entity_type=draft.adopted_entity_type or "",
        adopted_entity_id=draft.adopted_entity_id or 0,
        entity_name=getattr(entity, "name", ""),
        label_type=draft.label_type,
    )


@router.post("/new-drafts/{draft_id}/skip", response_model=NewDraftOut)
def skip_new_draft(
    project_id: int,
    draft_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> NewDraftOut:
    """丢弃草稿（`status='skipped'`，**行不删**）。幂等：已跳过再跳是空操作。"""
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)

    draft = drafts_service.skip_draft(
        session, project_id=project_id, actor=user, draft_id=draft_id
    )
    session.commit()
    return NewDraftOut(
        id=draft.id,
        analysis_id=draft.analysis_id,
        document_id=draft.document_id,
        document_version_id=draft.document_version_id,
        source_chapter_id=draft.source_chapter_id,
        source_chapter_title=draft.source_chapter_title,
        entity_type=draft.entity_type,
        name=draft.name,
        description=draft.description,
        parent_hint=draft.parent_hint,
        label_type=draft.label_type,
        confidence=float(draft.confidence) if draft.confidence is not None else None,
        rationale=draft.rationale,
        suspected_target_type=draft.suspected_target_type,
        suspected_target_id=draft.suspected_target_id,
        source=draft.source,
        status=draft.status,
        adopted_entity_type=draft.adopted_entity_type,
        adopted_entity_id=draft.adopted_entity_id,
        created_at=draft.created_at,
    )
