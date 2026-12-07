"""章节引用图：规则抽取与手动补链（05-incremental 第二期 T71）。

抽取规则（spec-phase2 §6.4）：

- 显式引用「见第 2 章」「详见 2.1」「参见 3.2 节」→ `references`；
- 依赖 / 前置「依赖第 2 章」「前置条件见 2.1」→ `depends_on`；
- 正文包含基线功能点名称（去空白后长度 ≥ 2）→ `mentions_entity`。

序号解析顺序：

1. 章节标题自带编号（「第2章 登录」「2.1 登录流程」「3、概述」）时建编号路径索引，
   按完整路径精确匹配，匹配不到再按前缀匹配（「第 2 章」→ `(2,1)`）；
2. 全部标题都没有编号时，退化为「第 N 章 = 第 N 个一级章节」（跳过「前言」「全文」）。

解析不到、指向自身、跨版本的引用一律丢弃，不报错——引用抽取是尽力而为，
脏数据不该阻断整个版本。

幂等：规则边按 `(version_id, source='rule')` 先删后插，人工边不动。
"""

import re
import time
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.common.audit import write_audit
from app.common.clock import utcnow_naive
from app.common.config import get_settings
from app.common.deps import SYSTEM_ADMIN
from app.common.errors import (
    ChapterLinkAlreadyVoided,
    ChapterLinkFieldNotEditable,
    ChapterLinkNotFound,
    DocumentNotFound,
    DocumentVersionNotFound,
    DuplicateChapterLink,
    InvalidChapterLink,
    LLMCallFailed,
    LLMOutputInvalid,
    LLMRateLimited,
    LLMTimeout,
    NotProjectAdmin,
    NotProjectMember,
    ProjectArchived,
    ProjectNotFound,
    TemplateDisabled,
    TemplateNotFound,
)
from app.documents import service as documents_service
from app.incremental import link_analyze as link_analyze_engine
from app.llm import run_log
from app.llm.provider import LLMProvider
from app.models.baseline import BaselineFeaturePoint, BaselineFunction, BaselineModule
from app.models.chapter_link import CHAPTER_LINK_TYPES, DocumentChapterLink
from app.models.document import Document, DocumentChapter, DocumentVersion
from app.models.incremental import PromptTemplate
from app.models.project import Project, ProjectMember
from app.models.system import AuditLog
from app.models.user import User

# AI 分析用的提示词模板类型（独立成一个类型，理由见 spec §2.3）
LINK_ANALYZE_TASK_TYPE = "chapter_link_analyze"
# AI 分析写运行留痕的 task_type（与 `llm_run_logs.task_type` 的枚举一致）
LINK_ANALYZE_RUN_LOG_TASK_TYPE = "chapter_link_analyze"

# 规则抽取的固定置信度（spec §6.4）
RULE_CONFIDENCE = {
    "references": Decimal("0.80"),
    "depends_on": Decimal("0.80"),
    "mentions_entity": Decimal("0.60"),
}

_UNNUMBERED_TITLES = frozenset({"前言", "全文"})

# 标题开头编号：「2 登录」「2.1 登录流程」「第2章 登录」「3、概述」
_TITLE_NUMBER_RE = re.compile(r"^\s*第?\s*(\d+(?:\.\d+)*)\s*(?:[章节)）、.]|\s|$)")

# 依赖优先于引用：「前置条件见 2.1」「依赖第 2 章」
_DEPEND_RE = re.compile(
    r"(?:依赖|前置条件|前置|基于)\s*(?:参见|详见|见)?\s*第?\s*(\d+(?:\.\d+)*)\s*(?:章节|章|节)?"
)
_REFERENCE_RE = re.compile(
    r"(?:参见|详见|见|参考)\s*第?\s*(\d+(?:\.\d+)*)\s*(?:章节|章|节)?"
)


@dataclass(frozen=True)
class _Candidate:
    """一条待落库的规则边。`key` 用于同源同类型去重。"""

    from_chapter_id: int
    link_type: str
    to_chapter_id: int | None = None
    entity: str | None = None


# ---------------------------------------------------------------- 权限


def _ensure_project(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise ProjectNotFound("项目不存在")
    return project


def ensure_member(session: Session, *, project_id: int, actor: User) -> None:
    """读接口：项目存在 + 是成员（含访客）。"""
    _ensure_project(session, project_id)
    if actor.global_role == SYSTEM_ADMIN:
        return
    if session.get(ProjectMember, (project_id, actor.id)) is None:
        raise NotProjectMember("不是该项目成员")


def ensure_writable_admin(session: Session, *, project_id: int, actor: User) -> Project:
    """写接口：不存在 404 → 已归档 409 → 不是管理员 403。"""
    project = _ensure_project(session, project_id)
    if project.status != "active":
        raise ProjectArchived("项目已归档，不可维护章节引用图")
    if actor.global_role == SYSTEM_ADMIN:
        return project
    member = session.get(ProjectMember, (project_id, actor.id))
    if member is None or member.role != "project_admin":
        raise NotProjectAdmin("只有项目管理员可以维护章节引用图")
    return project


# ------------------------------------------------------------ 资源校验


def _load_version(
    session: Session, *, project_id: int, document_id: int, version_id: int
) -> tuple[Document, DocumentVersion]:
    document = session.scalar(
        select(Document).where(
            Document.id == document_id, Document.project_id == project_id
        )
    )
    if document is None:
        raise DocumentNotFound("文档不存在或不属于该项目")
    version = session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id, DocumentVersion.document_id == document_id
        )
    )
    if version is None:
        raise DocumentVersionNotFound("文档版本不存在或不属于该文档")
    return document, version


def _chapters(session: Session, version_id: int) -> list[DocumentChapter]:
    return list(
        session.scalars(
            select(DocumentChapter)
            .where(DocumentChapter.version_id == version_id)
            .order_by(DocumentChapter.seq)
        ).all()
    )


# ------------------------------------------------------------ 规则抽取


def _title_path(title: str) -> tuple[int, ...] | None:
    match = _TITLE_NUMBER_RE.match(title or "")
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _resolve_number(
    number: tuple[int, ...],
    *,
    by_path: dict[tuple[int, ...], DocumentChapter],
    top_level: list[DocumentChapter],
    numbered: bool,
) -> DocumentChapter | None:
    """把引用里的序号解析成章节；解析不到返回 None（丢弃这条引用）。"""
    if not numbered:
        # 标题没有任何编号：按「第 N 章 = 第 N 个一级章节」退化匹配
        if len(number) == 1 and 1 <= number[0] <= len(top_level):
            return top_level[number[0] - 1]
        return None

    chapter = by_path.get(number)
    if chapter is not None:
        return chapter
    # 前缀匹配：「第 2 章」指向 2.x 里最早出现的一节
    matched = [
        item for path, item in by_path.items() if path[: len(number)] == number
    ]
    if not matched:
        return None
    return min(matched, key=lambda item: item.seq)


def _feature_point_names(session: Session, project_id: int) -> list[str]:
    """当前结构里有效的功能点名称（归档模块及其下不算，与基线索引口径一致）。"""
    rows = session.execute(
        select(BaselineFeaturePoint.name)
        .join(BaselineFunction, BaselineFunction.id == BaselineFeaturePoint.function_id)
        .join(BaselineModule, BaselineModule.id == BaselineFunction.module_id)
        .where(
            BaselineFeaturePoint.project_id == project_id,
            BaselineFeaturePoint.status == "active",
            BaselineFunction.status == "active",
            BaselineModule.status == "active",
            BaselineModule.project_id == project_id,
        )
    ).all()
    names: list[str] = []
    for (name,) in rows:
        cleaned = "".join((name or "").split())
        if len(cleaned) >= 2:
            names.append(cleaned)
    return names


def _collect(
    chapters: list[DocumentChapter], point_names: list[str]
) -> dict[tuple, _Candidate]:
    """扫描章节正文，产出「同源同类型同目标只留一条」的候选集合。"""
    by_path: dict[tuple[int, ...], DocumentChapter] = {}
    for chapter in chapters:
        path = _title_path(chapter.title)
        if path is not None and path not in by_path:
            by_path[path] = chapter
    numbered = bool(by_path)
    min_level = min((chapter.level for chapter in chapters), default=1)
    top_level = [
        chapter
        for chapter in chapters
        if chapter.level == min_level and chapter.title not in _UNNUMBERED_TITLES
    ]

    found: dict[tuple, _Candidate] = {}

    def _add(from_chapter: DocumentChapter, link_type: str, target: DocumentChapter) -> None:
        if target.id == from_chapter.id:
            return
        key = (from_chapter.id, link_type, target.id)
        found.setdefault(
            key, _Candidate(from_chapter.id, link_type, to_chapter_id=target.id)
        )

    for chapter in chapters:
        content = chapter.content or ""

        depend_spans: list[tuple[int, int]] = []
        for match in _DEPEND_RE.finditer(content):
            depend_spans.append(match.span())
            target = _resolve_number(
                tuple(int(part) for part in match.group(1).split(".")),
                by_path=by_path,
                top_level=top_level,
                numbered=numbered,
            )
            if target is not None:
                _add(chapter, "depends_on", target)

        for match in _REFERENCE_RE.finditer(content):
            if any(start <= match.start() < end for start, end in depend_spans):
                continue
            target = _resolve_number(
                tuple(int(part) for part in match.group(1).split(".")),
                by_path=by_path,
                top_level=top_level,
                numbered=numbered,
            )
            if target is not None:
                _add(chapter, "references", target)

        compact = "".join(content.split())
        for name in point_names:
            if name in compact:
                key = (chapter.id, "mentions_entity", name)
                found.setdefault(
                    key,
                    _Candidate(chapter.id, "mentions_entity", entity=name),
                )

    return found


def extract_links(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
) -> list[DocumentChapterLink]:
    """按规则重抽该版本的引用图（幂等）。"""
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    _load_version(session, project_id=project_id, document_id=document_id, version_id=version_id)

    chapters = _chapters(session, version_id)
    point_names = _feature_point_names(session, project_id)
    candidates = _collect(chapters, point_names)

    session.execute(
        delete(DocumentChapterLink).where(
            DocumentChapterLink.version_id == version_id,
            DocumentChapterLink.source == "rule",
        )
    )
    # 人工边优先：规则重抽命中同一条（同源同类型同目标）时跳过，避免撞唯一键
    manual_keys = {
        (row.from_chapter_id, row.link_type, row.to_chapter_id, row.entity)
        for row in session.scalars(
            select(DocumentChapterLink).where(
                DocumentChapterLink.version_id == version_id,
                DocumentChapterLink.source == "manual",
            )
        ).all()
    }
    rows = [
        DocumentChapterLink(
            version_id=version_id,
            from_chapter_id=item.from_chapter_id,
            to_chapter_id=item.to_chapter_id,
            link_type=item.link_type,
            entity=item.entity,
            confidence=RULE_CONFIDENCE[item.link_type],
            source="rule",
            created_by=actor.id,
        )
        for item in sorted(candidates.values(), key=lambda c: (c.from_chapter_id, c.link_type))
        if (item.from_chapter_id, item.link_type, item.to_chapter_id, item.entity)
        not in manual_keys
    ]
    if rows:
        session.add_all(rows)
        session.flush()
    session.commit()
    return rows


# ------------------------------------------------------------ AI 分析


def _load_link_analyze_template(session: Session) -> PromptTemplate:
    """取 AI 分析的模板（`task_type='chapter_link_analyze'` + `status='active'`）。

    **按类型取，不按 id 取**——用户点「AI 一键分析」时前端不选模板，
    平台用唯一的那条种子模板。管理员可以在「系统设置 → 提示词模板」里
    改它的正文（改文案不用发版），但**不能改它的 `task_type`**
    （改了就匹配不上）。

    模板缺失 → `TemplateNotFound`（404）；模板存在但被停用 →
    `TemplateDisabled`（409）。**都不静默降级**——降级会让「模板可编辑」
    这个设计失效，也让用户以为 AI 跑了、其实什么都没跑。
    """
    template = session.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.task_type == LINK_ANALYZE_TASK_TYPE,
            PromptTemplate.status == "active",
        )
        .order_by(PromptTemplate.version_no.desc(), PromptTemplate.id.desc())
    )
    if template is not None:
        return template

    exists = session.scalar(
        select(func.count())
        .select_from(PromptTemplate)
        .where(PromptTemplate.task_type == LINK_ANALYZE_TASK_TYPE)
    )
    if exists:
        raise TemplateDisabled(
            "AI 分析引用关系的提示词模板已停用，请先在系统设置里启用"
        )
    raise TemplateNotFound(
        "AI 分析引用关系的提示词模板缺失，请先在系统设置里创建并启用"
    )


def _degraded_message(exc: LLMTimeout | LLMRateLimited) -> str:
    """超时 / 限流的**可行动**文案（12.10 期 T181.5）。

    「用户该做什么」必须写在文案里，不能指望调用方自己补——
    前端 `errorMessage()` 对这两个错误码是**静态映射**，
    不会用后端的 message，所以后端这条 message 是唯一出口。
    """
    if isinstance(exc, LLMRateLimited):
        return "大模型服务限流，请稍后重试"
    return f"{exc.message}，请稍后重试"


def analyze_links(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    provider: LLMProvider,
) -> dict:
    """AI 分析该版本的章节引用关系（同步跑完）。

    编排顺序（与 10 期的 `run_derive` 同构）：

    1. 权限：项目 404 → 归档 409 → 角色 403；
    2. 文档 / 版本校验；
    3. 取模板（`task_type='chapter_link_analyze'` + active）；
    4. 取章节（复用 `documents_service.list_chapters`）；
    5. 调引擎（`link_analyze.analyze`，纯函数）；
    6. **落库**：删 `source='ai'` 旧行 → 插新行；
    7. 写审计 + 写运行留痕。

    **三种来源互不覆盖**：这里只重算 `source='ai'` 的边，
    人工边（`manual`）与规则边（`rule`）一个字节都不动。

    **「没有引用关系」不是错误**：模型返回 `{"references": []}`
    → 写 0 行，`analyzed_count=0`，不抛异常。

    **超时 / 限流的优雅降级（12.10 期 T181.5）**：真实环境实测里，
    供应商超时或限流会让整个请求裸崩（前端只显示「模型调用失败」）。
    现在这两种情况给**专门的可行动提示**（504 / 429 + 「请稍后重试」），
    并且**两阶段路径下阶段一已完成的分块结果照样落库**——不全丢。
    """
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    document, version = _load_version(
        session, project_id=project_id, document_id=document_id, version_id=version_id
    )

    template = _load_link_analyze_template(session)
    limit = get_settings().incremental_max_input_chars

    chapters = documents_service.list_chapters(
        session,
        project_id=project_id,
        document_id=document_id,
        version_id=version_id,
    )

    started_at = time.monotonic()
    calls_before = run_log.call_count(provider)
    status = "succeeded"
    error_code: str | None = None
    error_message: str | None = None
    try:
        result = link_analyze_engine.analyze(
            provider=provider,
            template=template,
            document_name=document.name,
            version_no=version.version_no,
            chapters=chapters,
            max_chars=limit,
        )
    except (LLMTimeout, LLMRateLimited) as exc:
        # 超时 / 限流：**不是**用户的错，是瞬时故障。
        # 给专门的可行动提示（文案在这里固化，不指望调用方自己写对），
        # 并且**两阶段路径下阶段一已完成的分块结果照样落库**——不全丢。
        status = "failed"
        error_code = exc.code
        error_message = _degraded_message(exc)
        _record_link_analyze_run(
            session,
            provider=provider,
            template=template,
            project_id=project_id,
            calls_before=calls_before,
            started_at=started_at,
            status=status,
            error_code=error_code,
            error_message=error_message,
        )
        session.commit()
        raise type(exc)(error_message) from exc
    except (LLMCallFailed, LLMOutputInvalid) as exc:
        status = "failed"
        error_code = exc.code
        error_message = exc.message
        _record_link_analyze_run(
            session,
            provider=provider,
            template=template,
            project_id=project_id,
            calls_before=calls_before,
            started_at=started_at,
            status=status,
            error_code=error_code,
            error_message=error_message,
        )
        session.commit()
        raise

    rows = _persist_ai_links(
        session,
        version_id=version_id,
        actor=actor,
        references=result.references,
    )

    _record_link_analyze_run(
        session,
        provider=provider,
        template=template,
        project_id=project_id,
        calls_before=calls_before,
        started_at=started_at,
        status=status,
        error_code=error_code,
        error_message=error_message,
    )

    write_audit(
        session,
        "document.chapter_link.analyze",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="document_chapter_link",
        target_id=None,
        after_data={
            "document_id": document_id,
            "version_id": version_id,
            "template_id": template.id,
            "provider": getattr(provider, "name", "mock"),
            "mode": result.mode,
            "chapter_count": result.chapter_count,
            "analyzed_count": result.analyzed_count,
            "discarded_count": result.discarded_count,
            "partial": result.partial,
            "degraded_reason": result.degraded_reason,
        },
    )
    session.commit()

    return {
        "links": list_links(
            session,
            project_id=project_id,
            document_id=document_id,
            version_id=version_id,
        ),
        "analyzed_count": result.analyzed_count,
        "discarded_count": result.discarded_count,
        "chapter_count": result.chapter_count,
        "provider": getattr(provider, "name", "mock"),
        "mode": result.mode,
        "inserted_count": len(rows),
        # 降级信息（12.10 期 T181.5）：前端据此给 warning 级提示，
        # 而不是红字崩盘。已完成的部分（阶段一摘要 / 已落库的边）不丢。
        "partial": result.partial,
        "degraded_reason": result.degraded_reason,
        "skipped_block_count": len(result.skipped_blocks),
        "brief_count": len(result.briefs),
    }


def _persist_ai_links(
    session: Session,
    *,
    version_id: int,
    actor: User,
    references: list[dict],
) -> list[DocumentChapterLink]:
    """把引擎产出的引用边落库为**待评审**（`status='pending'`）。

    12.5 期的口径变化（与 12 期的直接落库相比，有三处）：

    1. **只删「上一轮还没审的」**：删 `(version_id, source='ai', status='pending')`。
       **已 `approved` 的 AI 边原样保留**——用户逐条采纳过的成果，
       不能因为重新分析一次就被冲掉。
    2. **落库即待评审**：新插入的边 `status='pending'`，
       并在 `rationale` 里记下模型给的分析理由（详情弹窗要展示）。
       采纳前不参与 05 期第二遍的图传播（见 `second_pass.build_point_index`）。
    3. **跳过「已存在的同一条边」**：唯一键
       `uk_chlinks_to_chapter` 是 `(version_id, from, link_type, to)`，
       **不含 `source` 也不含 `status`**。所以新分析出的边只要命中任何已存在的边
       （不论来源、不论状态）就必须跳过，否则撞唯一键 500。

    跳过是最保守也最符合直觉的做法：已采纳的边保持 `approved`，
    新一轮的结果由「尚未被采纳的那批」承载（与 12 期「人工边优先」同一哲学）。
    """
    # ① 只清上一轮**没被采纳**的 AI 边；已 approved 的保留
    session.execute(
        delete(DocumentChapterLink).where(
            DocumentChapterLink.version_id == version_id,
            DocumentChapterLink.source == "ai",
            DocumentChapterLink.status == "pending",
        )
    )

    # ② 收集「已存在的章节边」（不论来源 / 状态）——它们占着唯一键
    existing_keys = {
        (row.from_chapter_id, row.link_type, row.to_chapter_id)
        for row in session.scalars(
            select(DocumentChapterLink).where(
                DocumentChapterLink.version_id == version_id,
                DocumentChapterLink.to_chapter_id.is_not(None),
            )
        ).all()
    }

    rows = [
        DocumentChapterLink(
            version_id=version_id,
            from_chapter_id=item["from_chapter_id"],
            to_chapter_id=item["to_chapter_id"],
            link_type=item["link_type"],
            entity=None,
            confidence=item.get("confidence"),
            rationale=item.get("rationale"),
            source="ai",
            status="pending",
            created_by=actor.id,
        )
        for item in references
        if (item["from_chapter_id"], item["link_type"], item["to_chapter_id"])
        not in existing_keys
    ]
    if rows:
        session.add_all(rows)
        session.flush()
    return rows


def _record_link_analyze_run(
    session: Session,
    *,
    provider: LLMProvider,
    template: PromptTemplate,
    project_id: int,
    calls_before: int,
    started_at: float,
    status: str,
    error_code: str | None,
    error_message: str | None,
) -> None:
    """写模型运行留痕（**只 add + flush**，事务边界归调用方）。

    `calls_before` 是跑之前的累计调用数——`provider.calls` 是**累计**的，
    直接取 `len(calls)` 会把历史调用也算进来。
    """
    run_log.record_run(
        session,
        task_type=LINK_ANALYZE_RUN_LOG_TASK_TYPE,
        provider=provider,
        calls=max(0, run_log.call_count(provider) - calls_before),
        started_at=started_at,
        status=status,
        error_code=error_code,
        error_message=error_message,
        project_id=project_id,
        template_id=template.id,
        template_version=template.version_no,
    )


# ------------------------------------------------------------ 作废引用边（软删除）


def void_link(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    link_id: int,
    reason: str | None = None,
) -> None:
    """作废一条引用边（项目管理员）——**软作废，行不删**。

    **14 期起「删除」改为软作废**（spec §2.2 / AC-339）：
    原来的 `session.delete(link)` 物理删行，会让「当初为什么这么判」无法解释——
    引用边被删后，历史分析结果里的传播链路就断在那里，没人说得清
    「这条边当时是 approved 还是 pending」。

    现在作废 = `status='voided'` + 写 `voided_by` / `voided_at` / `void_reason`，
    行仍在表里，可查、可追溯。

    **消费侧一律只读 `status='approved'`**（`second_pass.py` / `impact.py`），
    作废即退出活跃图——**不需要改任何消费侧代码**。

    **幂等**：对已作废的边再次调用 → 409 `CHAPTER_LINK_ALREADY_VOIDED`
    （不是静默成功——用户点了「删除」却什么都没发生，是困惑的来源）。

    `source='rule'` 的边作废后，**下次「按规则重抽」会重新生成它**
    （重抽是「按 `source='rule'` 先删后插」）。前端在确认框里要告诉用户。

    **必须校验归属**：`id == link_id AND version_id == version_id`——
    不校验就能跨版本作废边。边不存在 / 不属于该版本 → 404
    `CHAPTER_LINK_NOT_FOUND`。
    """
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    _load_version(
        session, project_id=project_id, document_id=document_id, version_id=version_id
    )

    link = session.scalar(
        select(DocumentChapterLink).where(
            DocumentChapterLink.id == link_id,
            DocumentChapterLink.version_id == version_id,
        )
    )
    if link is None:
        raise ChapterLinkNotFound("引用关系不存在或不属于该文档版本")

    if link.status == "voided":
        raise ChapterLinkAlreadyVoided("该引用关系已被作废")

    before_data = {
        "document_id": document_id,
        "version_id": version_id,
        "from_chapter_id": link.from_chapter_id,
        "to_chapter_id": link.to_chapter_id,
        "link_type": link.link_type,
        "entity": link.entity,
        "source": link.source,
        "status": link.status,
    }

    # **只改状态，不删行**（14 期 AC-339）。
    link.status = "voided"
    link.voided_by = actor.id
    # `DATETIME(3)` 不存时区：必须用 `utcnow_naive()`（naive UTC），
    # 带 tzinfo 的值写进去会被驱动静默丢掉时区，读回来再比较会抛 TypeError
    link.voided_at = utcnow_naive()
    link.void_reason = reason
    session.flush()

    write_audit(
        session,
        # 沿用旧的 action 名：既有审计断言与统计口径零变化
        "document.chapter_link.delete",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="document_chapter_link",
        target_id=link.id,
        before_data=before_data,
        after_data={"status": "voided"},
        reason=reason,
    )
    session.commit()


# ------------------------------------------------------------ 编辑（仅改关系类型）

# **不允许编辑的字段**（14 期 T214 / AC-341）。
# 源 / 目标章节与置信度都不是「类型写错了」能修的——改了等于换了一条边。
# 用户诉求是「类型写错了」，端点错了应该**作废后重新新增**。
NOT_EDITABLE_FIELDS = ("from_chapter_id", "to_chapter_id", "entity", "confidence")


def update_link(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    link_id: int,
    link_type: str,
    extra_fields: dict[str, object] | None = None,
) -> DocumentChapterLink:
    """编辑一条引用边（项目管理员）——**只允许改关系类型**（14 期 T214）。

    **四条硬约束**：

    1. **只允许改 `link_type`**：请求里出现源章节 / 目标章节 / 实体 /
       置信度任一 → 400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`。
    2. **不改状态**：待评审、已生效的行都可编辑（只改类型）。
       已作废的行**不可编辑** → 409。
    3. **类型必须与目标形态匹配**：章节型边（`references` / `depends_on`）
       改不成实体型（`mentions_entity`），反之亦然 → 400。
       不拦的话会落成**脏边**：`mentions_entity` 的边带着 `to_chapter_id`，
       消费侧被 `to_chapter_id IS NOT NULL` 静默过滤掉。
    4. **判重只看活跃集**：改成别的类型后若与既有活跃边重复 → 409。

    **不校验置信度是否可编辑**——它根本不在请求体里（见约束 1）。
    """
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    _load_version(
        session, project_id=project_id, document_id=document_id, version_id=version_id
    )

    # ① 字段白名单：多余字段一律拒绝（错误码可控，不靠 pydantic 的 422）
    offending = [
        name for name in NOT_EDITABLE_FIELDS if (extra_fields or {}).get(name) is not None
    ]
    if offending:
        raise ChapterLinkFieldNotEditable(
            f"只有关系类型可以编辑；{('、'.join(offending))} 不可编辑——"
            f"两端章节错了请作废后重新新增"
        )

    link = _load_version_link(session, version_id=version_id, link_id=link_id)

    # ② 已作废的行不可编辑
    if link.status == "voided":
        raise ChapterLinkAlreadyVoided("该引用关系已作废，不可编辑")

    # ③ 类型合法性 + 与目标形态的匹配
    if link_type not in CHAPTER_LINK_TYPES:
        raise InvalidChapterLink(
            "link_type 只支持 references / depends_on / mentions_entity"
        )
    has_chapter_target = link.to_chapter_id is not None
    if link_type == "mentions_entity" and has_chapter_target:
        raise InvalidChapterLink(
            "这条边指向章节，不能改成 mentions_entity（实体型边不带章节目标）"
        )
    if link_type in ("references", "depends_on") and not has_chapter_target:
        raise InvalidChapterLink(
            "这条边指向实体，不能改成 references / depends_on（章节型边必须有章节目标）"
        )

    # ④ 判重：改成新类型后若与既有活跃边重复 → 409
    duplicate = find_active_duplicate(
        session,
        version_id=version_id,
        from_chapter_id=link.from_chapter_id,
        link_type=link_type,
        to_chapter_id=link.to_chapter_id,
        entity=link.entity,
        exclude_link_id=link.id,
    )
    if duplicate is not None:
        raise DuplicateChapterLink("相同源章节、类型与目标的引用已存在")

    before_link_type = link.link_type
    link.link_type = link_type
    link.updated_by = actor.id
    link.updated_at = utcnow_naive()
    session.flush()

    write_audit(
        session,
        "document.chapter_link.update",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="document_chapter_link",
        target_id=link.id,
        before_data={
            "document_id": document_id,
            "version_id": version_id,
            "from_chapter_id": link.from_chapter_id,
            "to_chapter_id": link.to_chapter_id,
            "entity": link.entity,
            "link_type": before_link_type,
            "status": link.status,
        },
        after_data={
            "document_id": document_id,
            "version_id": version_id,
            "from_chapter_id": link.from_chapter_id,
            "to_chapter_id": link.to_chapter_id,
            "entity": link.entity,
            "link_type": link_type,
            "status": link.status,
        },
    )
    session.commit()
    return link


def get_link_history(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    link_id: int,
) -> list[dict]:
    """取一条边的修改记录（14 期 T214 / AC-343），**按时间倒序**。

    读的是 `audit_logs` 里 `target_type='document_chapter_link'` 且
    `target_id=link_id` 的记录——采纳 / 编辑 / 作废三类动作都在里面，
    用户能一眼看清「这条边经历了什么」。

    **为什么按 `created_at DESC`**：用户问的是「最近发生过什么」，
    最新的在最上面。

    **成员可读**（不是只有管理员）：这是「这条边是什么」的透明化，
    读不改，普通成员也应该看得到。
    """
    ensure_member(session, project_id=project_id, actor=actor)
    _load_version(
        session, project_id=project_id, document_id=document_id, version_id=version_id
    )
    # 校验边归属（不存在 → 404，与其它边接口口径一致）
    _load_version_link(session, version_id=version_id, link_id=link_id)

    logs = list(
        session.scalars(
            select(AuditLog)
            .where(
                AuditLog.target_type == "document_chapter_link",
                AuditLog.target_id == str(link_id),
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        ).all()
    )

    # 操作人 id → 用户名（一次查完，不做 N+1）
    actor_ids = {log.actor_id for log in logs if log.actor_id is not None}
    names: dict[int, str] = {}
    if actor_ids:
        for user_id, username in session.execute(
            select(User.id, User.username).where(User.id.in_(actor_ids))
        ).all():
            names[int(user_id)] = str(username)

    return [
        {
            "id": log.id,
            "action": log.action,
            "actor_id": log.actor_id,
            "actor_name": names.get(log.actor_id) if log.actor_id is not None else None,
            "before_data": log.before_data,
            "after_data": log.after_data,
            "reason": log.reason,
            "created_at": log.created_at,
        }
        for log in logs
    ]


# ------------------------------------------------------------ 采纳（人工评审）


def _load_version_link(
    session: Session, *, version_id: int, link_id: int
) -> DocumentChapterLink:
    """取一条属于该版本的边；不存在 / 跨版本 → 404。

    **必须校验归属**：`id == link_id AND version_id == version_id`——
    不校验就能跨版本采纳别人的边。
    """
    link = session.scalar(
        select(DocumentChapterLink).where(
            DocumentChapterLink.id == link_id,
            DocumentChapterLink.version_id == version_id,
        )
    )
    if link is None:
        raise ChapterLinkNotFound("引用关系不存在或不属于该文档版本")
    return link


def approve_link(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    link_id: int,
) -> DocumentChapterLink:
    """采纳一条待评审的引用边（项目管理员）。

    **幂等**：已经 `approved` 的边再采纳一次直接返回，**不报错、不写审计**。

    为什么幂等而不是像 07 期测试点那样「已评审过就 409」：
    07 期的评审是**有决策语义**的动作（通过 / 驳回），驳回后状态变了，
    重复「通过」确实自相矛盾。本期**没有驳回态**（用户原话「错的直接删除」），
    唯一的状态迁移是 `pending → approved`，重复采纳就是「再确认一次」，
    语义上完全成立，也让前端「批量采纳」可以放心重复点。

    为什么状态没变就不写审计：审计记录的是**业务变更**。
    没变更却记一条「采纳」，会让审计流里出现无法解释的重复记录。
    """
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    _load_version(
        session, project_id=project_id, document_id=document_id, version_id=version_id
    )

    link = _load_version_link(session, version_id=version_id, link_id=link_id)

    if link.status != "approved":
        before_status = link.status
        link.status = "approved"
        session.flush()
        write_audit(
            session,
            "document.chapter_link.approve",
            actor_id=actor.id,
            actor_role=actor.global_role,
            project_id=project_id,
            target_type="document_chapter_link",
            target_id=link.id,
            before_data={"status": before_status},
            after_data={
                "document_id": document_id,
                "version_id": version_id,
                "status": "approved",
                "link_ids": [link.id],
                "approved_count": 1,
            },
        )
    session.commit()
    return link


def approve_links_batch(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    link_ids: list[int],
) -> int:
    """批量采纳（项目管理员）。返回本次被确认为已生效的条数。

    **整批原子**：只要有一个 id 不存在或不属于该版本，**整批失败**（404），
    不部分成功。部分成功会让用户不知道哪些进了、哪些没进。

    **空列表直接 400**：复用既有 `INVALID_CHAPTER_LINK`（本期零新增错误码）。

    **幂等**：已 `approved` 的边按成功计（计入返回值），但**不写**「变更」审计；
    只有确实发生状态迁移时才写一条审计。
    """
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    _load_version(
        session, project_id=project_id, document_id=document_id, version_id=version_id
    )

    if not link_ids:
        raise InvalidChapterLink("请选择要采纳的引用关系")

    rows = list(
        session.scalars(
            select(DocumentChapterLink).where(
                DocumentChapterLink.id.in_(link_ids),
                DocumentChapterLink.version_id == version_id,
            )
        ).all()
    )
    found = {row.id for row in rows}
    missing = [item for item in link_ids if item not in found]
    if missing:
        raise ChapterLinkNotFound(
            f"引用关系不存在或不属于该文档版本：{sorted(missing)}"
        )

    changed = [row for row in rows if row.status != "approved"]
    for row in changed:
        row.status = "approved"
    if changed:
        session.flush()
        write_audit(
            session,
            "document.chapter_link.approve",
            actor_id=actor.id,
            actor_role=actor.global_role,
            project_id=project_id,
            target_type="document_chapter_link",
            target_id=None,
            after_data={
                "document_id": document_id,
                "version_id": version_id,
                "status": "approved",
                "link_ids": sorted(found),
                "approved_count": len(rows),
            },
        )
    session.commit()
    return len(rows)


# ------------------------------------------------------------ 手动补链


def _normalize_entity(entity: str | None) -> str | None:
    if entity is None:
        return None
    cleaned = entity.strip()
    return cleaned or None


def find_active_duplicate(
    session: Session,
    *,
    version_id: int,
    from_chapter_id: int,
    link_type: str,
    to_chapter_id: int | None,
    entity: str | None,
    exclude_link_id: int | None = None,
) -> DocumentChapterLink | None:
    """找「活跃集」里的重复边（14 期 D1：判重从 DB 层下沉到服务层）。

    **判重维度**（与旧唯一键 `uk_chlinks_to_chapter` / `uk_chlinks_entity` 一致）：
    `(version_id, from_chapter_id, link_type, 目标)`，**不含 `source`**。

    不含 `source` 是刻意的：旧唯一键也不含它。若加上 `source`，
    同源同类型同目标就能同时存在「规则边」与「人工边」——那是**放宽**既有约束。

    **「活跃集」= `status != 'voided'`**（14 期 AC-340）：
    作废的行仍在表里（可追溯），但**不占活跃名额**——
    所以「作废后重新新增同一条」必须成功，否则用户永远加不回这条边。

    `exclude_link_id` 用于**编辑**场景：编辑一条边时，
    它自己不算重复（否则改不了任何字段）。
    """
    conditions = [
        DocumentChapterLink.version_id == version_id,
        DocumentChapterLink.from_chapter_id == from_chapter_id,
        DocumentChapterLink.link_type == link_type,
        # **排除已作废的行**——这是「作废后能重建」的关键
        DocumentChapterLink.status != "voided",
        (
            DocumentChapterLink.to_chapter_id == to_chapter_id
            if to_chapter_id is not None
            else DocumentChapterLink.entity == entity
        ),
    ]
    if exclude_link_id is not None:
        conditions.append(DocumentChapterLink.id != exclude_link_id)

    return session.scalar(
        select(DocumentChapterLink).where(*conditions).limit(1)
    )


def create_link(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    actor: User,
    from_chapter_id: int,
    link_type: str,
    to_chapter_id: int | None,
    entity: str | None,
) -> DocumentChapterLink:
    """人工补一条边。目标二选一，重复 409，非法 400。"""
    ensure_writable_admin(session, project_id=project_id, actor=actor)
    _load_version(session, project_id=project_id, document_id=document_id, version_id=version_id)

    if link_type not in CHAPTER_LINK_TYPES:
        raise InvalidChapterLink("link_type 只支持 references / depends_on / mentions_entity")
    if (to_chapter_id is None) == (entity is None):
        raise InvalidChapterLink("to_chapter_id 与 entity 必须二选一")

    chapter_ids = {chapter.id for chapter in _chapters(session, version_id)}
    if from_chapter_id not in chapter_ids:
        raise InvalidChapterLink("源章节不存在或不属于该文档版本")

    if to_chapter_id is not None:
        if to_chapter_id not in chapter_ids:
            raise InvalidChapterLink("目标章节不存在或不属于该文档版本")
        if to_chapter_id == from_chapter_id:
            raise InvalidChapterLink("章节不能引用自己")
        entity_value = None
    else:
        entity_value = _normalize_entity(entity)
        if entity_value is None:
            raise InvalidChapterLink("entity 不能为空")

    # 14 期：判重只看**活跃集**（`status != 'voided'`）——
    # 作废的行不占名额，所以「作废后重新加同一条」能成功（AC-340）
    existing = find_active_duplicate(
        session,
        version_id=version_id,
        from_chapter_id=from_chapter_id,
        link_type=link_type,
        to_chapter_id=to_chapter_id,
        entity=entity_value,
    )
    if existing is not None:
        raise DuplicateChapterLink("相同源章节、类型与目标的引用已存在")

    link = DocumentChapterLink(
        version_id=version_id,
        from_chapter_id=from_chapter_id,
        to_chapter_id=to_chapter_id,
        link_type=link_type,
        entity=entity_value,
        confidence=None,
        source="manual",
        # 人工补的边**天然已生效**：人自己写的，不需要再走一遍评审。
        status="approved",
        created_by=actor.id,
    )
    session.add(link)
    session.flush()

    write_audit(
        session,
        "document.chapter_link.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="document_chapter_link",
        target_id=link.id,
        after_data={
            "document_id": document_id,
            "version_id": version_id,
            "from_chapter_id": from_chapter_id,
            "link_type": link_type,
            "to_chapter_id": to_chapter_id,
            "entity": entity_value,
        },
    )
    session.commit()
    return link


# ---------------------------------------------------------------- 查询


def list_links(
    session: Session,
    *,
    project_id: int,
    document_id: int,
    version_id: int,
    link_type: str | None = None,
    source: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """引用图列表（不分页）。章节标题在服务层补齐，前端不用二次查询。

    **`status` 筛选**（14 期）：支持 `pending` / `approved` / `voided`。
    默认**不筛选**（返回全部，含作废行）——作废行是历史痕迹，
    前端要能展示「这条曾被作废过」。
    """
    _load_version(session, project_id=project_id, document_id=document_id, version_id=version_id)

    query = select(DocumentChapterLink).where(
        DocumentChapterLink.version_id == version_id
    )
    if link_type is not None:
        query = query.where(DocumentChapterLink.link_type == link_type)
    if source is not None:
        query = query.where(DocumentChapterLink.source == source)
    if status is not None:
        query = query.where(DocumentChapterLink.status == status)
    rows = session.scalars(query.order_by(DocumentChapterLink.id)).all()

    titles = {
        chapter.id: chapter.title for chapter in _chapters(session, version_id)
    }
    return [
        {
            "id": row.id,
            "version_id": row.version_id,
            "from_chapter_id": row.from_chapter_id,
            "from_chapter_title": titles.get(row.from_chapter_id),
            "to_chapter_id": row.to_chapter_id,
            "to_chapter_title": (
                titles.get(row.to_chapter_id) if row.to_chapter_id is not None else None
            ),
            "link_type": row.link_type,
            "entity": row.entity,
            "confidence": float(row.confidence) if row.confidence is not None else None,
            "source": row.source,
            # 12.5 期：待评审 / 已生效；AI 边的分析理由（详情弹窗展示）
            "status": row.status,
            "rationale": row.rationale,
            "created_by": row.created_by,
            "created_at": row.created_at,
            # 14 期：编辑与作废留痕（前端展示「谁在什么时候作废的、为什么」）
            "updated_by": row.updated_by,
            "updated_at": row.updated_at,
            "voided_by": row.voided_by,
            "voided_at": row.voided_at,
            "void_reason": row.void_reason,
        }
        for row in rows
    ]


__all__ = [
    "NOT_EDITABLE_FIELDS",
    "RULE_CONFIDENCE",
    "analyze_links",
    "approve_link",
    "approve_links_batch",
    "create_link",
    "ensure_member",
    "ensure_writable_admin",
    "extract_links",
    "find_active_duplicate",
    "get_link_history",
    "list_links",
    "update_link",
    "void_link",
]
