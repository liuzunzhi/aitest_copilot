"""新链路（基线精准比对 + 图扩散 + 防呆匹配）· 接口层（15 期）。

前缀 `/api/projects/{project_id}/incremental`（与 `router.py` / `impact_router.py` 同）：

- `POST /match-analyses`  建分析记录（**只建记录，不跑第一遍**）

**既有端点零改动**：本文件是**独立路由文件**，`router.py` 的 10 个端点、
`impact_router.py` 的 8 个端点、`links_router.py` 的 9 个端点**一个字节都没动**
（spec §2.2 红线）。

**权限口径**：建记录限**项目管理员**（spec §5.4）。

**为什么建记录要限管理员**：它会写一条 `incremental_analyses` 行、绑图快照、
写审计——是写操作。旧链路的 `POST /analyses` 同样限管理员，口径一致。
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.common.db import get_db
from app.common.deps import current_user
from app.incremental import service
from app.incremental.schemas import MatchAnalysisCreate, MatchAnalysisOut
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


__all__ = ["router"]
