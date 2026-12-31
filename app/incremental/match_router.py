"""新链路（基线精准比对 + 图扩散 + 防呆匹配）· 接口层（15 期）。

前缀 `/api/projects/{project_id}/incremental`（与 `router.py` / `impact_router.py` 同）：

- `POST /match-analyses`  建分析记录（**只建记录，不跑第一遍**）
- `GET  /match-batches`    批次列表（15.5 期 T248）
- `GET  /match-aggregate`  跨批次累加视图（15.5 期 T249 · **只读**）
- `GET  /match-analyzed-chapters`  已分析章节（15.5 期 T251 · 口径 B）
- `POST /analyses/{analysis_id}/scope-run`  异步跑匹配（**立即返回**）
- `GET  /analyses/{analysis_id}/scope-progress`  进度查询
- `GET  /analyses/{analysis_id}/match-results`  匹配结果列表（主表）
- `GET  /analyses/{analysis_id}/match-results/{result_id}`  单条详情
- `GET  /analyses/{analysis_id}/scope-tree`  章节树（类别聚合 + 扩散徽标）
- `GET  /analyses/{analysis_id}/run-logs`    模型运行留痕（`llm_run_logs`，只读）
- `POST /analyses/{analysis_id}/match-results/apply`  **【应用变更】**（成员可写）
- `POST /analyses/{analysis_id}/match-results/{result_id}/revoke`  **【撤销】**（成员可写）
- `POST /analyses/{analysis_id}/match-results/{result_id}/override`  **【人工改判】**（成员可写）
- `DELETE /analyses/{analysis_id}/match-results/{result_id}/override`  **【撤销改判】**（成员可写）

**既有端点零改动**：本文件是**独立路由文件**，`router.py` 的 10 个端点、
`impact_router.py` 的 8 个端点、`links_router.py` 的 9 个端点**一个字节都没动**
（spec §2.2 红线）。

**权限口径**：建记录与 `scope-run` 限**项目管理员**（写操作）；
`scope-progress` / 四个读端点成员可读（含访客，读端点不含写动作）；
`match-results/apply` 与 `match-results/{id}/revoke` 成员可写（访客 403）。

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
from app.common.errors import GuestNotAllowed, IncrementalAnalysisNotFound
from app.incremental import aggregate, service
from app.incremental.schemas import (
    ImpactReviewIn,
    ImpactReviewOut,
    MatchAggregateOut,
    MatchAggregateRowOut,
    MatchAggregateStatsOut,
    MatchAnalyzedChapterOut,
    MatchAnalyzedChapterPageOut,
    MatchAnalysisCreate,
    MatchAnalysisOut,
    MatchBatchPageOut,
    MatchEntityDetailOut,
    MatchEntityOut,
    MatchOverrideIn,
    MatchOverrideOut,
    MatchOverrideRevertOut,
    MatchProgressLogOut,
    MatchProgressOut,
    MatchRevokeOut,
    MatchRunLogPageOut,
    MatchScopeRunIn,
    MatchScopeRunOut,
    MatchScopeTreeOut,
    Page,
)
from app.llm.provider import get_provider
from app.models.project import ProjectMember
from app.models.user import User

router = APIRouter(prefix="/api/projects/{project_id}/incremental", tags=["incremental"])


def _reject_guest(session: Session, *, project_id: int, actor: User) -> None:
    """访客拦截（15.5 期 T248 · AC-431）。

    **在 `ensure_readable` 之后调用**：先判「是不是成员」（非成员 →
    `NOT_PROJECT_MEMBER`），再判「是不是访客」（访客 → `GUEST_NOT_ALLOWED`）。
    顺序反了会让非成员收到 `GUEST_NOT_ALLOWED`，泄露「这项目有访客角色」。

    **与 13 期 `impact_router._reject_guest` 同款**：两个模块各写一份，
    而不是抽到公共模块——抽公共函数会动 `app/common/permissions.py`
    （本期红线 R5/R6 禁改）。
    """
    if actor.global_role == "system_admin":
        return
    member = session.get(ProjectMember, (project_id, actor.id))
    if member is not None and member.role == "guest":
        raise GuestNotAllowed("访客不能查看匹配批次")


@router.post("/match-analyses", response_model=MatchAnalysisOut, status_code=201)
def create_match_analysis(
    project_id: int,
    payload: MatchAnalysisCreate,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchAnalysisOut:
    """建一条**新链路**的分析记录（**不跑第一遍**）。

    新链路没有「第一遍」这个阶段：这里只建记录（`status='pending'`——
    15.5 期 T248 · D6 状态机：已建、未跑）、绑两个图快照、存本次分析根
    （`root_chapter_ids`），匹配由随后的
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


@router.get("/match-batches", response_model=MatchBatchPageOut)
def list_match_batches(
    project_id: int,
    document_version_id: int | None = Query(default=None),
    baseline_revision_id: int | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchBatchPageOut:
    """**批次列表**（15.5 期 T248 · spec §5.1 · AC-408）。

    **一个批次 = 一次【开始分析】**。页面挂载时拉它，**默认选中最新的
    `succeeded` 批次**（AC-430）——这是「刷新后不再显示空批次」的根治点。

    **两个查询参数都可选**（评审 P0-6）：不传 → 返回该项目**全部**匹配批次，
    不做该维度过滤、**不报错**（新项目没有历史批次时也能拉到空列表）。

    **跨项目校验**（AC-432）：
    - `document_version_id` 不属于本项目 → 404 `DOCUMENT_NOT_FOUND`；
    - `baseline_revision_id` 不属于本项目 → 400 `BASELINE_REVISION_REQUIRED`。

    **权限**：成员可读；**访客 403 `GUEST_NOT_ALLOWED`**（AC-431）。
    顺序是「先判成员、再判访客」——反了会让非成员收到访客错误码，
    泄露「这项目有访客角色」。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)

    if document_version_id is not None:
        service.ensure_document_version_in_project(
            session, project_id=project_id, document_version_id=document_version_id
        )
    if baseline_revision_id is not None:
        service.ensure_revision_in_project(
            session, project_id=project_id, revision_id=baseline_revision_id
        )

    page_data = service.list_match_batches(
        session,
        project_id=project_id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
        page=page,
        page_size=page_size,
    )
    return MatchBatchPageOut(**page_data)


@router.get("/match-aggregate", response_model=MatchAggregateOut)
def list_match_aggregate(
    project_id: int,
    document_version_id: int | None = Query(default=None),
    baseline_revision_id: int | None = Query(default=None),
    category: str | None = Query(default=None),
    impact_level: str | None = Query(default=None),
    keyword: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchAggregateOut:
    """**累加视图**（15.5 期 T249 · spec §5.2 · AC-409 ~ AC-412）。

    **跨批次去重聚合**：同一实体在多个批次里的判定取**最新那次**，
    主表一行顶多行。

    **只读**（AC-415）：本端点**一条写语句都没有**——累加视图
    **不允许**勾选固化（D2），固化仍只走 `POST /match-results/apply`。

    **两个查询参数都可选**（评审 P0-6）：不传 → 聚合该项目**全部**
    匹配批次的结果，不做该维度过滤、**不报错**。

    **跨项目校验**（AC-432）：
    - `document_version_id` 不属于本项目 → 404 `DOCUMENT_NOT_FOUND`；
    - `baseline_revision_id` 不属于本项目 → 400 `BASELINE_REVISION_REQUIRED`。

    **权限**：成员可读；**访客 403 `GUEST_NOT_ALLOWED`**（AC-431）。
    顺序是「先判成员、再判访客」——反了会让非成员收到访客错误码，
    泄露「这项目有访客角色」。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)

    if document_version_id is not None:
        service.ensure_document_version_in_project(
            session, project_id=project_id, document_version_id=document_version_id
        )
    if baseline_revision_id is not None:
        service.ensure_revision_in_project(
            session, project_id=project_id, revision_id=baseline_revision_id
        )

    payload = aggregate.list_aggregate(
        session,
        project_id=project_id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
        category=category,
        impact_level=impact_level,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )
    return MatchAggregateOut(
        items=[MatchAggregateRowOut(**item) for item in payload["items"]],
        stats=MatchAggregateStatsOut(**payload["stats"]),
        low_confidence_threshold=payload["low_confidence_threshold"],
        total=payload["total"],
        page=payload["page"],
        page_size=payload["page_size"],
    )


@router.get("/match-analyzed-chapters", response_model=MatchAnalyzedChapterPageOut)
def list_match_analyzed_chapters(
    project_id: int,
    document_version_id: int | None = Query(default=None),
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchAnalyzedChapterPageOut:
    """**已分析章节**（15.5 期 T251 · spec §5.3 · AC-416 / AC-417）。

    **口径 B（D3=B）**：只统计 `status='succeeded'` 的批次的分析根——
    失败批次的**结果行是 0 行**（整批回滚），标「已分析」却拿不出
    任何结果，只会让用户以为数据丢了。

    **`document_version_id` 可选**（评审 P0-6）：不传 → 返回该项目
    **全部**版本的已分析章节，不做该维度过滤、**不报错**。

    **不分页**：一次返回全部（章节树要一次性标出所有角标）；
    信封仍按统一口径给（`page=1`、`page_size=len(items)`）。

    **权限**：成员可读；**访客 403 `GUEST_NOT_ALLOWED`**（AC-431）。
    顺序是「先判成员、再判访客」——反了会让非成员收到访客错误码，
    泄露「这项目有访客角色」。
    """
    service.ensure_readable(session, project_id=project_id, actor=user)
    _reject_guest(session, project_id=project_id, actor=user)

    if document_version_id is not None:
        service.ensure_document_version_in_project(
            session, project_id=project_id, document_version_id=document_version_id
        )

    items = aggregate.list_analyzed_chapters(
        session,
        project_id=project_id,
        document_version_id=document_version_id,
    )
    return MatchAnalyzedChapterPageOut(
        items=[MatchAnalyzedChapterOut(**item) for item in items],
        total=len(items),
        page=1,
        page_size=len(items),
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
    provider=Depends(get_provider),
) -> ImpactReviewOut:
    """【应用变更】：把勾选的匹配行写成基线标签 + 字段级回写（**成员可写**，访客 403）。

    T303c：接入 `provider` 走 B1=C 抽取与字段级回写（T303a 服务层）；响应带
    4 个顶层扁平 `writeback_*` 字段；`confirm` / `confirm_fields` 透传。
    T310b：响应再追加 3 个具名字段（`writeback_provenance_count` /
    `writeback_source_analysis_id` / `writeback_truncated_fields`，spec §5.1 ⑧）。
    任一条撞重复 → 409 `DUPLICATE_LABEL`；回写内容不同未确认 → 409
    `MATCH_WRITEBACK_CONFLICT`；字段语义校验不过 → 409
    `MATCH_WRITEBACK_FIELD_MISMATCH`（`CONFIRM_REQUIRED` 已退役）；
    异常浮出后请求会话关闭 → 本批整批回滚（服务层不手动 commit）。
    """
    service.ensure_match_member_writable(
        session, project_id=project_id, actor=user
    )
    analysis = service.load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )
    outcome = service.apply_match_results(
        session,
        project_id=project_id,
        analysis=analysis,
        actor=user,
        items=[item.model_dump() for item in payload.items],
        provider=provider,
        confirm=payload.confirm,
        confirm_fields=payload.confirm_fields,
    )
    session.commit()
    return ImpactReviewOut(
        reviewed_count=outcome.reviewed_count,
        skipped_missing=outcome.skipped_missing,
        writeback_written_fields=outcome.writeback_written_fields,
        writeback_conflicts=outcome.writeback_conflicts,
        writeback_needs_confirm=outcome.writeback_needs_confirm,
        writeback_model_call_count=outcome.writeback_model_call_count,
        writeback_provenance_count=outcome.writeback_provenance_count,
        writeback_source_analysis_id=outcome.writeback_source_analysis_id,
        writeback_truncated_fields=outcome.writeback_truncated_fields,
    )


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


@router.post(
    "/analyses/{analysis_id}/match-results/{result_id}/revoke",
    response_model=MatchRevokeOut,
)
def revoke_match_result(
    project_id: int,
    analysis_id: int,
    result_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchRevokeOut:
    """【撤销】一条匹配结果（15.6 期 T265 · AC-433 ~ AC-438、AC-457）。

    **成员可写、访客 403**（与【应用变更】口径一致）。

    撤销 = 标签失效（`cleared`，原因 `misjudged`）+ 结果行归档（`archived`）。
    **`category` 不改**（D6：结果行是「模型当时判成什么」的历史事实）。

    **幂等**：再撤一次 → **409 `LABEL_ALREADY_CLEARED`**（不是 200、不是 500）。

    **事务边界**：**先归档结果行 → 再 `clear_label`**，靠 `clear_label`
    内部那一次 `session.commit()` 把两者一起提交——**不存在「标签清了但行还
    active」的中间态**（AC-457）。
    """
    payload = service.revoke_match_result(
        session,
        project_id=project_id,
        analysis_id=analysis_id,
        result_id=result_id,
        actor=user,
    )
    return MatchRevokeOut(**payload)


@router.post(
    "/analyses/{analysis_id}/match-results/{result_id}/override",
    response_model=MatchOverrideOut,
)
def override_match_result(
    project_id: int,
    analysis_id: int,
    result_id: int,
    payload: MatchOverrideIn,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchOverrideOut:
    """【人工改判】把一条匹配结果的指向改成人工指定的基线实体（17 期 T291）。

    **成员可写、访客 403**（与【撤销】/【应用变更】口径一致）。

    **只改结论行**：原值写 `overridden_from`，`category` 不改，**已固化标签不动**
    （D8）；与【撤销】（标签失效 + 行归档）严格区分。

    **目标校验（D10）**：同项目基线 + 本次分析锚定版本内（跨项目 / 跨版本 → 400）。
    **幂等**：已改判且目标没变 → 200（不重写 `overridden_from`、不重复写审计）。
    """
    result = service.override_match_result(
        session,
        project_id=project_id,
        analysis_id=analysis_id,
        result_id=result_id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        note=payload.note,
        actor=user,
    )
    return MatchOverrideOut(**result)


@router.delete(
    "/analyses/{analysis_id}/match-results/{result_id}/override",
    response_model=MatchOverrideRevertOut,
)
def revert_match_override(
    project_id: int,
    analysis_id: int,
    result_id: int,
    session: Session = Depends(get_db),
    user: User = Depends(current_user),
) -> MatchOverrideRevertOut:
    """【撤销改判】还原 `matched_target_*` + 清空 4 个留痕列（17 期 T291 · AC-502）。

    **成员可写、访客 403**；**无改判痕迹 → 409 `MATCH_OVERRIDE_MISSING`**
    （不静默成功；再撤一次同样 409）。

    **只还原目标、不改标签**（D8 同口径）；`category` 不动。
    审计 `incremental.match.override.revert`（before / after 对称）。
    """
    result = service.revert_match_override(
        session,
        project_id=project_id,
        analysis_id=analysis_id,
        result_id=result_id,
        actor=user,
    )
    return MatchOverrideRevertOut(**result)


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
