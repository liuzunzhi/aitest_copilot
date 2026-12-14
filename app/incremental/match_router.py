"""新链路（基线精准比对 + 图扩散 + 防呆匹配）· 接口层（15 期）。

前缀 `/api/projects/{project_id}/incremental`（与 `router.py` / `impact_router.py` 同）：

- `POST /match-analyses`  建分析记录（**只建记录，不跑第一遍**）
- `POST /analyses/{analysis_id}/scope-run`  异步跑匹配（**立即返回**）
- `GET  /analyses/{analysis_id}/scope-progress`  进度查询
- `GET  /analyses/{analysis_id}/match-results`  匹配结果列表（主表）
- `GET  /analyses/{analysis_id}/match-results/{result_id}`  单条详情
- `GET  /analyses/{analysis_id}/scope-tree`  章节树（类别聚合 + 扩散徽标）
- `GET  /analyses/{analysis_id}/run-logs`    模型运行留痕（`llm_run_logs`，只读）
- `POST /analyses/{analysis_id}/match-results/apply`  **【应用变更】**（成员可写）

**既有端点零改动**：本文件是**独立路由文件**，`router.py` 的 10 个端点、
`impact_router.py` 的 8 个端点、`links_router.py` 的 9 个端点**一个字节都没动**
（spec §2.2 红线）。

**权限口径**：建记录与 `scope-run` 限**项目管理员**（写操作）；
`scope-progress` / 四个读端点成员可读（含访客，读端点不含写动作）；
`match-results/apply` 成员可写（访客 403）。

**为什么建记录要限管理员**：它会写一条 `incremental_analyses` 行、绑图快照、
写审计——是写操作。旧链路的 `POST /analyses` 同样限管理员，口径一致。

**`run-logs` 查的是 `llm_run_logs`（模型调用留痕），不是 `audit_logs`
（用户操作审计）**：前者回答「这轮调了几次模型、耗时多久、有没有失败」，
后者回答「谁在何时做了什么操作」。两者互不替代。
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.common import progress as progress_store
from app.common.db import get_db
from app.common.deps import current_user
from app.common.errors import IncrementalAnalysisNotFound
from app.incremental import service
from app.incremental.schemas import (
    ImpactReviewIn,
    ImpactReviewOut,
    MatchAnalysisCreate,
    MatchAnalysisOut,
    MatchEntityDetailOut,
    MatchEntityOut,
    MatchProgressLogOut,
    MatchProgressOut,
    MatchRunLogPageOut,
    MatchScopeRunIn,
    MatchScopeRunOut,
    MatchScopeTreeOut,
    Page,
)
from app.llm.provider import get_provider
from app.models.user import User

router = APIRouter(prefix="/api/projects/{project_id}/incremental", tags=["incremental"])


@router.post("/match-analyses", response_model=MatchAnalysisOut, status_code=201)
def create_match_analysis(
    project_id: int,
    payload: MatchAnalysisCreate,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchAnalysisOut:
    """建一条**新链路**的分析记录（**不跑第一遍**）。

    新链路没有「第一遍」这个阶段：这里只建记录（`status='succeeded'`）、
    绑两个图快照、存本次分析根（`root_chapter_ids`），匹配由随后的
    `POST /analyses/{id}/scope-run` **异步**执行。
    """
    analysis = service.create_match_analysis(
        session,
        project_id=project_id,
        actor=user,
        payload=payload,
    )
    session.commit()
    return MatchAnalysisOut(
        analysis_id=analysis.id,
        status=analysis.status,
        baseline_revision_id=analysis.baseline_revision_id,
        document_id=analysis.document_id,
        document_version_id=analysis.document_version_id,
        root_chapter_ids=list(analysis.root_chapter_ids or []),
        template_name=service.MATCH_TEMPLATE_NAME,
    )


@router.post(
    "/analyses/{analysis_id}/scope-run", response_model=MatchScopeRunOut
)
def run_scope_match(
    project_id: int,
    analysis_id: int,
    payload: MatchScopeRunIn,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
    provider=Depends(get_provider),
) -> MatchScopeRunOut:
    """**异步**跑匹配：**立即返回** `task_id`，后台线程执行。

    **请求内只做校验与「分析根改写」**（失败直接 4xx，不进入线程）；
    真正的匹配在后台线程里跑（自己开 session，独立事务）。

    **为什么这里要 `commit()`**：后台线程用**独立连接**，请求事务未提交时
    它看不到「本次分析根被改写」——先提交再起线程，避免线程读到旧范围。

    `provider` 在**请求线程**取好传进去：线程里再 `get_provider` 会另开连接
    查配置，测试里还可能绕过 `dependency_overrides`。
    """
    analysis = service.prepare_scope_run(
        session,
        project_id=project_id,
        actor=user,
        analysis_id=analysis_id,
        chapter_ids=payload.chapter_ids,
        baseline_revision_id=payload.baseline_revision_id,
    )
    session.commit()

    service.run_scope_match_async(
        project_id=project_id,
        analysis_id=analysis.id,
        provider=provider,
        progress_task_id=payload.progress_task_id,
    )
    return MatchScopeRunOut(
        analysis_id=analysis.id,
        task_id=payload.progress_task_id,
        status=progress_store.STATUS_RUNNING,
    )


@router.get(
    "/analyses/{analysis_id}/scope-progress", response_model=MatchProgressOut
)
def get_scope_progress(
    project_id: int,
    analysis_id: int,
    task_id: str = Query(..., min_length=1, max_length=64),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchProgressOut:
    """读一次匹配进度（**成员可读**，含访客）。

    **任务不存在 / 不属于本项目 / 已过期 → 404**：前端据此显示
    「进度不可用」并**停止轮询**——但**不中断**后台正在跑的匹配。

    先 `load_analysis` 保证分析记录隶属于本项目（跨项目一律 404），
    再读进程内快照；快照按 `project_id` 二次校验（进度模块自带该保护）。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    service.load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    snapshot = progress_store.get(task_id, project_id=project_id)
    if snapshot is None:
        raise IncrementalAnalysisNotFound("匹配进度不存在或已过期")
    return MatchProgressOut(
        task_id=snapshot.task_id,
        task_type=snapshot.task_type,
        status=snapshot.status,
        total=snapshot.total,
        completed=snapshot.completed,
        current_chapter_title=snapshot.current_chapter_title,
        logs=[
            MatchProgressLogOut(
                index=line.index,
                total=line.total,
                title=line.title,
                level=line.level,
            )
            for line in snapshot.logs
        ],
        error_code=snapshot.error_code,
        error_message=snapshot.error_message,
        started_at=snapshot.started_at,
        finished_at=snapshot.finished_at,
    )


@router.post(
    "/analyses/{analysis_id}/match-results/apply",
    response_model=ImpactReviewOut,
)
def apply_match_results(
    project_id: int,
    analysis_id: int,
    payload: ImpactReviewIn,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> ImpactReviewOut:
    """【应用变更】：把勾选的匹配行写成基线标签（**成员可写**，访客 403）。

    **零新增写逻辑**：`service.apply_match_results` 复用
    `impact.review_entities`（resolve_revision + write_labels + 审计）。

    **原子性**：任一条撞重复 → 409 `DUPLICATE_LABEL`，异常浮出后请求会话
    关闭 → **本批整批回滚**（不在服务层手动 commit）。
    """
    service.ensure_match_member_writable(
        session, project_id=project_id, actor=user
    )
    analysis = service.load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )
    reviewed, skipped = service.apply_match_results(
        session,
        project_id=project_id,
        analysis=analysis,
        actor=user,
        items=[item.model_dump() for item in payload.items],
    )
    session.commit()
    return ImpactReviewOut(reviewed_count=reviewed, skipped_missing=skipped)


@router.get(
    "/analyses/{analysis_id}/match-results",
    response_model=Page[MatchEntityOut],
)
def list_match_results(
    project_id: int,
    analysis_id: int,
    category: str | None = Query(default=None),
    impact_level: str | None = Query(default=None),
    chapter_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> Page[MatchEntityOut]:
    """匹配结果列表（主表数据源，**只读**）。

    **只收 `changed` / `affected`**（AC-394）：新增类走 Tab ② 的草稿通道。
    传 `category=new` 返回**空列表**（不是 404 / 400）。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    result = service.list_match_results(
        session,
        project_id=project_id,
        analysis_id=analysis_id,
        category=category,
        impact_level=impact_level,
        chapter_id=chapter_id,
        page=page,
        page_size=page_size,
    )
    return Page[MatchEntityOut](
        items=[MatchEntityOut(**item) for item in result["items"]],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
    )


@router.get(
    "/analyses/{analysis_id}/match-results/{result_id}",
    response_model=MatchEntityDetailOut,
)
def get_match_result(
    project_id: int,
    analysis_id: int,
    result_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchEntityDetailOut:
    """单条匹配结果详情（详情抽屉数据源，**只读**）。

    找不到 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`（既有码，不新增）。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    return MatchEntityDetailOut(
        **service.get_match_result(
            session,
            project_id=project_id,
            analysis_id=analysis_id,
            result_id=result_id,
        )
    )


@router.get(
    "/analyses/{analysis_id}/scope-tree",
    response_model=MatchScopeTreeOut,
)
def get_scope_tree(
    project_id: int,
    analysis_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchScopeTreeOut:
    """章节树 + 每章的类别聚合 + 扩散徽标（**只读**）。

    **图快照缺失 → 扩散徽标全空**（降级，不报错）：
    `graph_snapshot_missing` 由统计条带出去，页面提示条据此说明。

    响应带 `low_confidence_threshold`（spec §3.10）——**由后端下发**，
    前端不硬编码 0.70。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    return MatchScopeTreeOut(
        **service.get_match_scope_tree(
            session, project_id=project_id, analysis_id=analysis_id
        )
    )


@router.get(
    "/analyses/{analysis_id}/run-logs",
    response_model=MatchRunLogPageOut,
)
def list_run_logs(
    project_id: int,
    analysis_id: int,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchRunLogPageOut:
    """本轮分析的**模型运行留痕**（**只读**，15 期 T245）。

    **查的是 `llm_run_logs`（模型调用留痕）**：本轮匹配调了几次模型、
    耗时多久、失败没有。**不是 `audit_logs`（用户操作审计）**——
    审计记的是「谁在何时做了什么」，与本端点回答的问题不重叠。

    **一条 = 一次任务**（一次匹配的全程），不是一次 HTTP 调用。

    **成员可读**（含访客）——与同组读端点口径一致。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    return MatchRunLogPageOut(
        **service.list_match_run_logs(
            session,
            project_id=project_id,
            analysis_id=analysis_id,
            page=page,
            page_size=page_size,
        )
    )


__all__ = ["router"]
