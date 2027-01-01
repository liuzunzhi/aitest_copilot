"""分析记录生命周期。

固定校验顺序（spec §5）：项目 → 归档 → 角色 → 模板 → 快照 → 文档版本。
第 4–6 步失败不建行，因此不会留下「脏记录」。

第一遍同步执行：

    insert(status='running') → 跑第一遍 → 回填 stats/status/finished_at

失败处理：引擎抛出的异常在这里统一落成 `status='failed'` + `error_code` +
`error_message` + `finished_at`，**立刻返回/抛出**，不进入下一章、不做重试。
此前章节的结论通过 `on_chapter` 回调已逐章落库，保留在事务里便于排查。

第二遍（第二期）同样同步执行，状态写在 `second_pass_*` 列上，不覆盖第一遍：

    第二遍校验 → second_pass_status='running' → 2b-1/2b-2/2b-3 → 回填统计

失败时置 `second_pass_status='failed'` 并留 `second_pass_error_*`，
已产出的裁决 / 冲突保留在库里便于排查。

审计：`incremental.analysis.create` / `incremental.second_pass.run`，
遵循「改数据 → flush → write_audit → commit」，`write_audit` 内部不 commit。
"""

import copy
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.common import permissions
from app.common import progress as progress_store
from app.common.audit import write_audit
from app.common.db import session_scope
from app.common.deps import SYSTEM_ADMIN
from app.common.errors import (
    AppError,
    ApplyConflictsPending,
    ApplyNoLabelableTarget,
    ApplyNotReady,
    BaselineRevisionRequired,
    ConflictAlreadyResolved,
    ConflictNotFound,
    DocumentNotFound,
    DocumentVersionNotAnalyzable,
    GuestNotAllowed,
    IncrementalAnalysisNotFound,
    InvalidConflictResolution,
    InvalidImpactReview,
    InvalidMatchOverride,
    InvalidSplitGranularity,
    LLMCallFailed,
    MatchChapterNotFound,
    MatchInputEmpty,
    MatchOverrideMissing,
    NoActiveDocumentVersion,
    NotProjectMember,
    SecondPassConflictsPending,
    SecondPassNotReady,
    SecondPassTemplateMissing,
    TemplateDisabled,
    TemplateNotFound,
)
from app.baselines import new_drafts as drafts_service
from app.baselines import service as baseline_service
from app.common.graph_snapshot import (
    content_hash,
    create_or_reuse,
    load_active_edges,
)
from app.incremental import (
    aggregate,
    anchor as anchor_engine,
    apply as apply_engine,
    chapter_diff,
    diffusion_config,
    engine,
    impact as impact_engine,
    links,
    match_config,
    match_context,
    match_prompt,
    match_scope,
    match_semantic,
    matcher,
    second_pass,
)
from app.incremental.context import baseline_index
from app.incremental.engine import ChapterResult, PassResult
from app.incremental.schemas import AnalysisCreate, ConflictResolve, MatchAnalysisCreate
from app.llm import run_log
from app.llm.provider import LLMProvider
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
    BaselineRevision,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.chapter_graph import ChapterGraphSnapshot
from app.models.chapter_link import DocumentChapterLink
from app.models.document import (
    BaselineSnapshot,
    Document,
    DocumentChapter,
    DocumentVersion,
)
from app.models.incremental import (
    SPLIT_GRANULARITIES,
    IncrementalAnalysis,
    IncrementalConclusion,
    IncrementalConflict,
    IncrementalDecision,
    IncrementalLabel,
    IncrementalMatchCandidate,
    IncrementalMatchResult,
    PromptTemplate,
)
from app.models.llm import LLMRunLog
from app.models.project import Project, ProjectMember
from app.models.user import User

DEFAULT_GRANULARITY = "chapter"
# 第二遍模板按名字前缀取：与第一遍同属 task_type='incremental'，不能用 task_type 区分
SECOND_PASS_TEMPLATE_PREFIX = "增量分析·第二遍"

# 变更实体清单只收**变更类**标签（13 期 T197）。
# `unchanged` 是「本次没纳入回归范围」的实体，不该出现在待评审清单里；
# `new` 不落结论表（走草稿通道）。
_CHANGED_LABEL_TYPES = ("changed", "affected")

logger = logging.getLogger(__name__)

# 清单规模低于这个数就怀疑「候选口径又被收窄了」（12.10 期）。
# 事故当时是 1 条；正常项目按模块 / 功能粒度不会只有 1~2 条。
BASELINE_TARGET_WARN_THRESHOLD = 3


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _page(items: list, page: int, page_size: int) -> dict:
    total = len(items)
    start = max(page - 1, 0) * page_size
    return {
        "items": items[start : start + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


# ---------------------------------------------------------------- 权限
#
# 07 期（T101）把这 5 个函数**纯搬迁**到 `app/common/permissions.py`，
# 05 与 07 共用一份——「归档先判、角色后判」的顺序只有一个出处。
# 这里的别名**保留原名与原签名**，既有调用点与既有测试一个都不用改。
#
# `action` 参数只影响错误文案：05 传「发起增量分析」，
# 搬迁前的消息逐字节一致（e2e 有断言盯着这句文案）。

_ACTION = "发起增量分析"


def _ensure_project(session: Session, project_id: int) -> Project:
    return permissions.ensure_project(session, project_id)


def _ensure_writable_project(session: Session, project_id: int) -> Project:
    """写接口：不存在 404，已归档 409（先判归档再判角色）。"""
    return permissions.ensure_writable_project(session, project_id, action=_ACTION)


def _ensure_admin(session: Session, *, project_id: int, actor: User) -> None:
    permissions.ensure_admin(
        session, project_id=project_id, actor=actor, action=_ACTION
    )


def _ensure_member(session: Session, *, project_id: int, actor: User) -> None:
    permissions.ensure_member(session, project_id=project_id, actor=actor)


def ensure_readable(session: Session, *, project_id: int, actor: User) -> None:
    """读接口权限入口：项目存在 + 成员（含访客）。"""
    permissions.ensure_readable(session, project_id=project_id, actor=actor)


# ------------------------------------------------------------ 资源校验


def _load_template(session: Session, template_id: int) -> PromptTemplate:
    template = session.get(PromptTemplate, template_id)
    if template is None:
        raise TemplateNotFound("提示词模板不存在")
    if template.status != "active":
        raise TemplateDisabled("提示词模板已停用")
    return template


def _load_revision(
    session: Session, *, project_id: int, revision_id: int | None
) -> BaselineRevision:
    """快照必须存在、属本项目、且已审核通过。"""
    if revision_id is None:
        raise BaselineRevisionRequired("请选择一份审核通过的基线快照")
    revision = session.scalar(
        select(BaselineRevision).where(
            BaselineRevision.id == revision_id,
            BaselineRevision.project_id == project_id,
            BaselineRevision.status == "approved",
        )
    )
    if revision is None:
        raise BaselineRevisionRequired("基线快照不存在、不属于该项目或尚未通过审核")
    return revision


def ensure_document_version_in_project(
    session: Session, *, project_id: int, document_version_id: int
) -> None:
    """文档版本必须属本项目（15.5 期 T248 · AC-432）。

    **不复用 `_load_version`**：那个还要求版本是**生效版本**
    （非生效 → `NO_ACTIVE_DOCUMENT_VERSION` 400）。批次列表查的是
    **历史批次**——历史批次对应的版本早就归档了，用 `_load_version`
    会把「查历史」误判成「版本不合法」。

    **错误码用 `DOCUMENT_NOT_FOUND`（404）**：spec §5 通用口径明确写了
    「传了但不属于本项目 → `document_version_id` 走 404 `DOCUMENT_NOT_FOUND`」。
    """
    found = session.scalar(
        select(DocumentVersion.id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.id == document_version_id,
            Document.project_id == project_id,
        )
    )
    if found is None:
        raise DocumentNotFound("文档版本不存在或不属于该项目")


def ensure_revision_in_project(
    session: Session, *, project_id: int, revision_id: int
) -> None:
    """基线快照必须属本项目（15.5 期 T248 · AC-432）。

    **错误码用 `BASELINE_REVISION_REQUIRED`（400）**：spec §5 通用口径
    明确写了「`baseline_revision_id` 走 400 `BASELINE_REVISION_REQUIRED`
    （15 期既有码）」。

    **不复用 `_load_revision`**：那个还要求快照**已审核通过**——
    批次列表要能查到「跑在 pending 快照上的批次」（历史快照可能已被
    替换成新的 approved），用 `_load_revision` 会把它们全滤掉。
    """
    found = session.scalar(
        select(BaselineRevision.id).where(
            BaselineRevision.id == revision_id,
            BaselineRevision.project_id == project_id,
        )
    )
    if found is None:
        raise BaselineRevisionRequired("基线快照不存在或不属于该项目")


def _load_version(
    session: Session, *, project_id: int, version_id: int
) -> tuple[DocumentVersion, Document]:
    """文档版本必须属本项目；存在但非生效版本单独报错。"""
    row = session.execute(
        select(DocumentVersion, Document)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(DocumentVersion.id == version_id, Document.project_id == project_id)
    ).first()
    if row is None:
        raise NoActiveDocumentVersion("文档版本不存在或不属于该项目")
    version, document = row
    if version.status != "active":
        raise DocumentVersionNotAnalyzable("只有生效版本的文档可以参与增量分析")
    return version, document


# ------------------------------------------------------------ 统计


def _stats(
    *,
    chapter_count: int,
    conclusions: list[IncrementalConclusion],
    discarded: list[dict],
    baseline_target_count: int | None = None,
    failed_chapters: list[dict] | None = None,
    graph_flags: dict | None = None,
    diff_stats: dict | None = None,
    context_stats: dict | None = None,
    chunk_stats: dict | None = None,
) -> dict:
    """第一遍的统计快照。

    `baseline_target_count` 是 12.10 期新增的**可观测字段**：本次到底喂给模型
    多少个可对照目标。真实事故（分析 #23265）里这个数字是 1（项目有 28 个
    active 功能），但没有任何地方能看到它，只能人肉查库才发现清单被砍。

    `failed_chapters` / `failed_chapter_count` 是 T181.5 的单章容错留痕：
    哪些章节没跑成功、为什么。旧记录没有这两个键，前端按缺省处理。

    `graph_flags` 是 14 期 T221 的图快照标记（见 `_GraphBinding.flags`）：
    `graph_snapshot_rebuilt` / `graph_changed_since_baseline` /
    `graph_snapshot_missing` / `degraded`。

    `diff_stats` 是 14 期 T222 的章节 diff 统计（五类判定计数 +
    `ai_chapters` / `skipped_unchanged` / `diff_degraded`）。

    `context_stats` 是 14 期 T223 的上下文统计（`context_chapters` /
    `context_count_truncated` / `context_budget_truncated` / `context_missing`）。

    `chunk_stats` 是 14 期 T225 的切分统计（`chunked_chapters` /
    `chunk_blocks` / `truncated_chapters` / `skipped_oversize` /
    `boundary_noise` / `failed_blocks` / `failed_block_count`）。
    """
    stats = {
        "chapter_count": chapter_count,
        "conclusion_count": len(conclusions),
        "discarded_count": len(discarded),
        # 13 期 T191 起 `new` 转草稿表，`discarded` 里不再出现这个码，
        # 该键恒为 0；保留它是因为历史记录的 `stats` 里有这个键，前端按 `?? 0` 兜底。
        "dropped_new_count": sum(
            1 for item in discarded if item.get("code") == engine.NEW_DROPPED
        ),
        "discarded": discarded,
    }
    if baseline_target_count is not None:
        stats["baseline_target_count"] = baseline_target_count
    if failed_chapters is not None:
        stats["failed_chapters"] = failed_chapters
        stats["failed_chapter_count"] = len(failed_chapters)
    if graph_flags is not None:
        stats.update(graph_flags)
    if diff_stats is not None:
        stats.update(diff_stats)
    if context_stats is not None:
        stats.update(context_stats)
    if chunk_stats is not None:
        stats.update(chunk_stats)
    return stats


# ------------------------------------------- 14 期 T221：分析绑定图快照
#
# **基线版本怎么定位（方案 D）**
#
# `baseline_revisions` 里**没有** `document_version_id`，`structure_json` 也只是
# 一棵三级结构树（不含任何文档 / 版本标识），两表之间没有任何关联列——
# 所以「读基线快照的 graph_snapshot_id」无法从分析记录直接反推。
#
# 方案 D 的口径：**基线版本 = 这份基线里实体的溯源版本**。
#
#   1. 从 `structure_json` 解析出**冻结的实体 id 集合**（功能 / 功能点）；
#   2. 查这些实体的 `source_version_id`（两张结构表，去重）；
#   3. **恰好一个** → 那是「基线版本」；
#   4. **零个或多个** → 降级（`baseline_graph_snapshot_id` 留空 +
#      `graph_snapshot_missing=true` + `degraded=true`），**不阻断分析**。
#
# **为什么这么定**
#
# - 与 `impact.py` 通道 B 的既有口径**一致**（都用 `source_version_id`），
#   不引入新的关联假设；
# - spec §3.5 已有降级路径（缺快照 → 提示），不需要新造概念；
# - 手工建的实体溯源为 NULL → 自然落到「零个」分支 → 降级而不是报错。
#
# **两个必须守住的细节**
#
# - 实体 id 集合**只从 `structure_json` 取**（冻结时刻的权威清单）；
#   `structure_json` 为 NULL（存量 revision 没冻结结构）→ 直接降级，
#   **绝不**回退成「查全项目实体」（那会把别的基线的实体也算进来）；
# - 一个 revision 可能混多个版本的实体（部分手工建、部分推导建）→ 按「多个」
#   降级，**不挑一个**（挑一个会得出错误的基线图）。
#
# **判定顺序**（方案 §3.6，顺序不能换）
#
#   ① 先判空图（基线快照 `edge_count == 0` 且基线版本活跃边非空）
#      → 重建基线图快照 + 回填 + `graph_snapshot_rebuilt=true`；
#   ② 再判 hash 不一致（基线快照 hash vs **基线版本**当前活跃边 hash）
#      → `graph_changed_since_baseline=true`。
#
# 「先空图后 hash」是因为空图重建后 hash 自然会对上，先判 hash 会误报「图变更」。
# **hash 比对是同版本内比**：基线 hash 与目标 hash 本来就不同（不同版本的图），
# 那不是「图变更」。「图变更」的语义是「基线版本确认后，它的引用图被改过」。


@dataclass(frozen=True)
class _GraphBinding:
    """分析启动时绑定的两个图快照 + 一致性标记。"""

    baseline_graph_snapshot_id: int | None = None
    target_graph_snapshot_id: int | None = None
    rebuilt: bool = False
    changed: bool = False
    missing: bool = False

    @property
    def flags(self) -> dict:
        """写进 `stats` 的四个标记。

        `degraded` 只在「缺基线侧快照」时为真——
        「重建」与「图变更」都是**正常事实**，不是降级。
        """
        return {
            "graph_snapshot_rebuilt": self.rebuilt,
            "graph_changed_since_baseline": self.changed,
            "graph_snapshot_missing": self.missing,
            "degraded": self.missing,
        }


def _structure_entity_ids(structure: object) -> tuple[set[int], set[int]]:
    """从冻结的三级结构里解析出（功能 id 集合, 功能点 id 集合）。

    结构形状（`app/baselines/service.py::_collect_structure`）：
    `[{"id": 模块, "functions": [{"id": 功能, "feature_points": [{"id": 功能点}]}]}]`

    **解析不出来就返回两个空集合**——调用方据此走降级分支，
    绝不「猜」出实体清单。
    """
    function_ids: set[int] = set()
    point_ids: set[int] = set()
    if not isinstance(structure, list):
        return function_ids, point_ids
    for module in structure:
        if not isinstance(module, dict):
            continue
        functions = module.get("functions")
        if not isinstance(functions, list):
            continue
        for function in functions:
            if not isinstance(function, dict):
                continue
            function_id = function.get("id")
            if isinstance(function_id, int) and not isinstance(function_id, bool):
                function_ids.add(function_id)
            points = function.get("feature_points")
            if not isinstance(points, list):
                continue
            for point in points:
                if not isinstance(point, dict):
                    continue
                point_id = point.get("id")
                if isinstance(point_id, int) and not isinstance(point_id, bool):
                    point_ids.add(point_id)
    return function_ids, point_ids


def _resolve_baseline_version(
    session: Session, *, project_id: int, revision: BaselineRevision
) -> int | None:
    """方案 D：定位这份基线对应的文档版本 id。定位不到返回 `None`。

    **口径**：基线实体的 `source_version_id`（去重后**恰好一个**）。

    三种返回 `None` 的情形（都走降级，不阻断分析）：

    1. `structure_json` 为 NULL / 非法 JSON / 结构形状不对 → 冻结清单不可用；
    2. 实体集合为空（基线里没有功能 / 功能点）→ 没有版本可言；
    3. 溯源版本数为 0（实体全是手工建的）或 > 1（混了多个版本的实体）。
    """
    if not revision.structure_json:
        return None
    try:
        structure = json.loads(revision.structure_json)
    except (TypeError, ValueError):
        return None

    function_ids, point_ids = _structure_entity_ids(structure)
    if not function_ids and not point_ids:
        return None

    version_ids: set[int] = set()
    if function_ids:
        for (version_id,) in session.execute(
            select(BaselineFunction.source_version_id).where(
                BaselineFunction.id.in_(function_ids)
            )
        ):
            if version_id is not None:
                version_ids.add(int(version_id))
    if point_ids:
        for (version_id,) in session.execute(
            select(BaselineFeaturePoint.source_version_id).where(
                BaselineFeaturePoint.id.in_(point_ids)
            )
        ):
            if version_id is not None:
                version_ids.add(int(version_id))

    if len(version_ids) != 1:
        return None
    version_id = version_ids.pop()

    # 版本必须属本项目：否则建出来的快照会挂到别的项目名下。
    owned = session.execute(
        select(DocumentVersion.id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentVersion.id == version_id,
            Document.project_id == project_id,
        )
    ).first()
    if owned is None:
        return None
    return version_id


def _bind_graph_snapshots(
    session: Session,
    *,
    project_id: int,
    actor_id: int,
    revision: BaselineRevision,
    target_version_id: int,
) -> _GraphBinding:
    """分析启动时绑定两个图快照（AC-352 / AC-353）。

    - **目标版本快照**：`create_or_reuse`（同版本同 hash 直接复用）→ 写
      `target_graph_snapshot_id`；
    - **基线版本快照**：按方案 D 定位基线版本 → 查该版本
      `baseline_snapshots.graph_snapshot_id`；为空 → 补建并回填；
      `edge_count == 0` 而该版本活跃边非空 → 重建并回填
      （`graph_snapshot_rebuilt=true`）；hash 与该版本当前活跃边不一致 →
      `graph_changed_since_baseline=true`（**不阻断**）。

    **只 add + flush，绝不 commit**——事务由调用方控制，
    快照绑定必须与「分析记录建行」同事务。
    """
    # ---- 目标版本快照 ----
    target_snapshot = create_or_reuse(
        session,
        project_id=project_id,
        version_id=target_version_id,
        created_by=actor_id,
    )

    # ---- 基线版本快照（方案 D）----
    baseline_version_id = _resolve_baseline_version(
        session, project_id=project_id, revision=revision
    )
    if baseline_version_id is None:
        logger.warning(
            "增量分析定位不到基线版本，降级：project_id=%s revision_id=%s",
            project_id,
            revision.id,
        )
        return _GraphBinding(
            target_graph_snapshot_id=target_snapshot.id,
            missing=True,
        )

    baseline_row = session.scalar(
        select(BaselineSnapshot).where(
            BaselineSnapshot.project_id == project_id,
            BaselineSnapshot.version_id == baseline_version_id,
        )
    )
    baseline_snapshot_id = baseline_row.graph_snapshot_id if baseline_row else None
    active_edges = load_active_edges(session, version_id=baseline_version_id)
    rebuilt = False

    if baseline_snapshot_id is None:
        # 缺绑定：补建并回填（存量基线快照没有绑定列值）。
        snapshot = create_or_reuse(
            session,
            project_id=project_id,
            version_id=baseline_version_id,
            created_by=actor_id,
        )
        if baseline_row is not None:
            baseline_row.graph_snapshot_id = snapshot.id
        baseline_snapshot_id = snapshot.id
    else:
        snapshot = session.get(ChapterGraphSnapshot, baseline_snapshot_id)
        if snapshot is None:
            # 快照被清理：补建并回填。
            snapshot = create_or_reuse(
                session,
                project_id=project_id,
                version_id=baseline_version_id,
                created_by=actor_id,
            )
            if baseline_row is not None:
                baseline_row.graph_snapshot_id = snapshot.id
            baseline_snapshot_id = snapshot.id
        elif snapshot.edge_count == 0 and active_edges:
            # **先判空图**：基线确认时图还没抽边 → 重建并回填。
            # 这一步**不计入**「图变更」——重建后 hash 自然会对上。
            snapshot = create_or_reuse(
                session,
                project_id=project_id,
                version_id=baseline_version_id,
                created_by=actor_id,
            )
            if baseline_row is not None:
                baseline_row.graph_snapshot_id = snapshot.id
            baseline_snapshot_id = snapshot.id
            rebuilt = True

    # ---- 再判 hash 不一致（同版本内比：基线版本自己的活图）----
    current = session.get(ChapterGraphSnapshot, baseline_snapshot_id)
    changed = False
    if current is not None and not rebuilt:
        changed = current.content_hash != content_hash(active_edges)

    return _GraphBinding(
        baseline_graph_snapshot_id=baseline_snapshot_id,
        target_graph_snapshot_id=target_snapshot.id,
        rebuilt=rebuilt,
        changed=changed,
    )


def _resolve_diff_base_version(
    session: Session, *, target_version_id: int
) -> int | None:
    """**diff 的比对基准版本**（14 期 T222）。

    **与方案 D 的「基线版本」不是同一个东西**——这一点必须写死，
    否则将来会有人把它们合并，然后 diff 永远拿目标版本跟自己比。

    | 概念 | 定位方式 | 用途 |
    |---|---|---|
    | 方案 D 的「基线版本」 | 基线实体 `source_version_id` 去重 | 绑**基线图快照**（那张图挂在实体溯源的那一版上） |
    | **本函数的「diff 基准版本」** | **同一文档的上一版本** | **章节 diff 的比对基准** |

    **口径：同一文档里 `version_no` 小于目标版本的最大那个**。

    **为什么不取「当前基线快照」的版本**（最初的方案甲写法）——那是**陷阱**：

    - 目标版本必须是 `status='active'`（`_load_version` 的硬校验）；
    - `activate_version` 在**同一事务**里给被激活的版本建一条 `baseline_snapshots`；
    - 所以**目标版本必然有一条基线快照**，且它的 `version_no` 必然是最大的
      （只有 active 版本才会被激活，激活时取号）。

    推论：「取 version_no 最大的基线快照」**永远等于目标版本** →
    拿自己跟自己比 → **所有章节都判未变 → 所有章节都跳过 AI →
    分析跑不出任何结论**。这不是边界情况，是**每一条分析都会命中**。

    **实测证据**：`tests/llm/test_real_docs_e2e.py` 的两条真实文档链路
    在本 Task 落地后转红（`assert analyzed > 0` 实测 `provider.calls == 0`）——
    那条用例走的正是「上传 → 激活 → 分析」，而激活时建了基线快照。

    **所以基准必须是「上一版」**：diff 要回答的是
    「**这一版**相对**上一版**变了什么」。「上一版」= 同一文档里
    `version_no` 更小的那个版本。

    **不要求上一版被激活过**：用户可能上传了 v2（待确认）又上传 v3（确认），
    此时 v3 对比 v2 更贴近「我刚才改了什么」。

    **限定同一文档**：不同文档之间章节标题路径可能雷同
    （两个需求文档都叫「1 概述」），跨文档比对会把「不同文档的同标题章节」
    判成「未变」→ 漏判变更。

    **返回 `None` 的情形**（→ 降级，不做 diff，全部章节送 AI）：
    - 该文档**只有这一个版本**（首次分析，没有「上一版」可比）。
    """
    target = session.get(DocumentVersion, target_version_id)
    if target is None:
        return None
    row = session.scalar(
        select(DocumentVersion.id)
        .where(
            DocumentVersion.document_id == target.document_id,
            DocumentVersion.version_no < target.version_no,
        )
        .order_by(DocumentVersion.version_no.desc())
        .limit(1)
    )
    return int(row) if row is not None else None


def _mark_failed(
    session: Session,
    analysis: IncrementalAnalysis,
    *,
    code: str,
    message: str,
    conclusions: list[IncrementalConclusion],
    discarded: list[dict],
    extra: dict,
    baseline_target_count: int | None = None,
    failed_chapters: list[dict] | None = None,
    graph_flags: dict | None = None,
    diff_stats: dict | None = None,
    context_stats: dict | None = None,
    chunk_stats: dict | None = None,
) -> None:
    analysis.status = "failed"
    analysis.error_code = code[:64]
    analysis.error_message = (message or code)[:500]
    analysis.finished_at = _now()
    stats = _stats(
        chapter_count=int(extra.get("chapter_count") or 0),
        conclusions=conclusions,
        discarded=discarded,
        baseline_target_count=baseline_target_count,
        failed_chapters=failed_chapters,
        graph_flags=graph_flags,
        diff_stats=diff_stats,
        context_stats=context_stats,
        chunk_stats=chunk_stats,
    )
    if extra.get("chapter_id") is not None:
        stats["failed_chapter_id"] = extra["chapter_id"]
        stats["failed_chapter_title"] = extra.get("chapter_title")
    analysis.stats = stats
    session.flush()


# ------------------------------------------------------------ 发起分析


def create_analysis(
    session: Session,
    *,
    project_id: int,
    actor: User,
    payload: AnalysisCreate,
    provider: LLMProvider,
) -> IncrementalAnalysis:
    """校验 → 建行 → 同步跑第一遍 → 回填状态。"""
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    granularity = payload.split_granularity or DEFAULT_GRANULARITY
    if granularity not in SPLIT_GRANULARITIES:
        raise InvalidSplitGranularity("本期只支持按章节切分（chapter）")

    template = _load_template(session, payload.template_id)
    revision = _load_revision(
        session, project_id=project_id, revision_id=payload.baseline_revision_id
    )
    version, document = _load_version(
        session, project_id=project_id, version_id=payload.document_version_id
    )

    analysis = IncrementalAnalysis(
        project_id=project_id,
        template_id=template.id,
        template_version=template.version_no,
        provider=provider.name,
        baseline_revision_id=revision.id,
        document_id=document.id,
        document_version_id=version.id,
        split_granularity=granularity,
        status="running",
        started_at=_now(),
        created_by=actor.id,
    )
    session.add(analysis)
    session.flush()

    # 14 期 T221：绑定两个章节引用图快照（AC-352 / AC-353）。
    # **必须在建行 flush 之后、commit 之前**——快照绑定与分析记录同事务，
    # 否则会出现「分析记录已提交但快照列为空」的中间态。
    binding = _bind_graph_snapshots(
        session,
        project_id=project_id,
        actor_id=actor.id,
        revision=revision,
        target_version_id=version.id,
    )
    analysis.baseline_graph_snapshot_id = binding.baseline_graph_snapshot_id
    analysis.target_graph_snapshot_id = binding.target_graph_snapshot_id
    session.flush()

    # 14 期 T222：章节 diff（未变章节跳过 AI）。
    #
    # **diff 基准版本 ≠ 方案 D 的「基线版本」**：
    # - 方案 D 定位的是「基线实体溯源到的那一版」→ 用于绑基线图快照；
    # - diff 基准是「**同一文档的上一版本**」→ 用于章节比对。
    #
    # 两者在「实体溯源到目标版本」的真实场景下**恰好是同一版**，
    # 所以复用方案 D 会导致「拿目标版本跟自己比」= 全部章节跳过 AI。
    # 详见 `_resolve_diff_base_version` 的 docstring（含踩坑记录）。
    #
    # **降级**：定位不到基准版本（首次分析，没有上一版）→ `diff.degraded=True`，
    # **不跳过任何章节**（全部送 AI）。降级不阻断分析。
    #
    # **`force_full` 覆盖开关**：`force_full=true` 时 diff **仍然计算并记录**
    # （stats 里能看清本章判成了什么），只是**不用于过滤**——
    # 「同一条链路的一个参数，不是另一条代码路径」。
    diff_base_version_id = _resolve_diff_base_version(
        session,
        target_version_id=version.id,
    )
    diff_result = chapter_diff.compute_diff(
        session,
        analysis=analysis,
        baseline_version_id=diff_base_version_id,
    )
    skip_unchanged = (
        chapter_diff.load_skip_unchanged(session) and not payload.force_full
    )
    unchanged_ids = diff_result.unchanged_ids if skip_unchanged else frozenset()
    diff_stats = dict(diff_result.summary)
    diff_stats["force_full"] = bool(payload.force_full)
    diff_stats["skip_unchanged"] = bool(skip_unchanged)
    # **未变章节的 id 要存进 `stats`**：波及扫描是分析跑完之后才跑的，
    # 那时需要知道「哪些章节本次没送 AI」，才能让它们的实体走通道 B 兜底
    # 而不是从清单里消失。存 JSON 列 = 零迁移、零新表。
    diff_stats["unchanged_chapter_ids"] = sorted(unchanged_ids)

    write_audit(
        session,
        "incremental.analysis.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        after_data={
            "template_id": template.id,
            "template_version": template.version_no,
            "baseline_revision_id": revision.id,
            "document_id": document.id,
            "document_version_id": version.id,
            "split_granularity": granularity,
            "provider": provider.name,
            "baseline_graph_snapshot_id": binding.baseline_graph_snapshot_id,
            "target_graph_snapshot_id": binding.target_graph_snapshot_id,
            **binding.flags,
            "force_full": bool(payload.force_full),
            "skipped_unchanged": len(unchanged_ids),
        },
    )
    session.commit()

    conclusions: list[IncrementalConclusion] = []
    discarded: list[dict] = []
    failed_chapters: list[dict] = []

    # 清单规模（12.10 期）：既是可观测字段，也是「候选口径又被收窄」的早期预警。
    # 与 `run_first_pass` 内部用的是同一个 `baseline_index()`，口径完全一致。
    baseline_target_count = len(baseline_index(session, project_id=project_id))
    if baseline_target_count < BASELINE_TARGET_WARN_THRESHOLD:
        logger.warning(
            "增量分析清单过小：project_id=%s analysis_id=%s 可对照目标仅 %s 条",
            project_id,
            analysis.id,
            baseline_target_count,
        )

    def _persist(result: ChapterResult) -> None:
        """每章处理完立刻落库：后续章节失败时这一章的结果不会丢。"""
        rows = [
            IncrementalConclusion(
                analysis_id=analysis.id,
                chapter_id=item.chapter_id,
                chapter_title=item.chapter_title,
                target_type=item.target_type,
                target_id=item.target_id,
                label_type=item.label_type,
                confidence=item.confidence,
                rationale=item.rationale,
            )
            for item in result.conclusions
        ]
        if rows:
            session.add_all(rows)
            session.flush()
        # 13 期 T191：第一遍的 `new` 落草稿表（不再丢弃）。
        # 文档 / 版本溯源从归属分析记录继承（spec §3.8.5），不从章节反查。
        for draft in result.new_drafts:
            drafts_service.create_draft(
                session,
                project_id=project_id,
                actor=actor,
                payload={
                    **draft,
                    "analysis_id": analysis.id,
                    "document_id": analysis.document_id,
                    "document_version_id": analysis.document_version_id,
                },
            )
        conclusions.extend(rows)
        discarded.extend(result.discarded)
        if result.failed:
            failed_chapters.append(
                {
                    "chapter_id": result.chapter.id,
                    "chapter_title": result.chapter.title,
                    "code": result.error_code,
                    "message": result.error_message,
                }
            )

    # 运行留痕（06 期 T86）：跑前记调用基线，跑完相减算本次调用了几次。
    # `provider.calls` 是累计的，直接取 len 会把历史调用也算进来。
    calls_before = run_log.call_count(provider)
    started_at = time.monotonic()

    try:
        result: PassResult = engine.run_first_pass(
            session,
            analysis=analysis,
            provider=provider,
            template=template,
            on_chapter=_persist,
            # 14 期 T222：未变章节不送 AI（空集合 = 全量送，行为不变）
            unchanged_chapter_ids=unchanged_ids,
        )
    except AppError as exc:
        _mark_failed(
            session,
            analysis,
            code=exc.code,
            message=exc.message,
            conclusions=conclusions,
            discarded=discarded,
            extra=exc.extra,
            baseline_target_count=baseline_target_count,
            failed_chapters=failed_chapters,
            graph_flags=binding.flags,
            diff_stats=diff_stats,
        )
        run_log.record_run(
            session,
            task_type="incremental_first",
            provider=provider,
            calls=run_log.call_count(provider) - calls_before,
            started_at=started_at,
            status="failed",
            error_code=exc.code,
            error_message=exc.message,
            project_id=project_id,
            analysis_id=analysis.id,
            template_id=template.id,
            template_version=template.version_no,
        )
        session.commit()
        raise
    except Exception as exc:  # 内部异常同样立刻失败，不让前端干等
        _mark_failed(
            session,
            analysis,
            code=LLMCallFailed.code,
            message=f"分析执行失败：{exc}",
            conclusions=conclusions,
            discarded=discarded,
            extra={},
            baseline_target_count=baseline_target_count,
            failed_chapters=failed_chapters,
            graph_flags=binding.flags,
            diff_stats=diff_stats,
        )
        run_log.record_run(
            session,
            task_type="incremental_first",
            provider=provider,
            calls=run_log.call_count(provider) - calls_before,
            started_at=started_at,
            status="failed",
            error_code=LLMCallFailed.code,
            error_message=f"分析执行失败：{exc}",
            project_id=project_id,
            analysis_id=analysis.id,
            template_id=template.id,
            template_version=template.version_no,
        )
        session.commit()
        raise LLMCallFailed("分析执行失败") from exc

    # 单章容错（12.10 期 T181.5）：**全部**章节都失败才算整次失败；
    # 只要有一章成功，就是「部分成功」——已经有产出，不该一票否决。
    all_failed = result.all_failed
    if all_failed:
        first = result.failed_chapters[0]
        analysis.status = "failed"
        analysis.error_code = (first.get("code") or LLMCallFailed.code)[:64]
        analysis.error_message = (first.get("message") or "所有章节都分析失败")[:500]
        analysis.finished_at = _now()
        analysis.stats = _stats(
            chapter_count=result.chapter_count,
            conclusions=conclusions,
            discarded=discarded,
            baseline_target_count=baseline_target_count,
            failed_chapters=result.failed_chapters,
            graph_flags=binding.flags,
            diff_stats=diff_stats,
            context_stats=result.context_stats,
            chunk_stats=result.chunk_stats,
        )
        run_log.record_run(
            session,
            task_type="incremental_first",
            provider=provider,
            calls=run_log.call_count(provider) - calls_before,
            started_at=started_at,
            status="failed",
            error_code=analysis.error_code,
            error_message=analysis.error_message,
            project_id=project_id,
            analysis_id=analysis.id,
            template_id=template.id,
            template_version=template.version_no,
        )
        session.commit()
        raise LLMCallFailed("所有章节都分析失败")

    # 14 期 T225：**块级失败也让整次分析变 `partial`**（不是 `failed`）。
    #
    # 上游 §5.6：「有失败块 → `partial`」——
    # 已成功的块不能消失，但也不能报「全部成功」。
    # 注意与「章节级失败」分开：章节级失败走 `failed_chapters`，
    # 块级失败走 `chunk_stats.failed_block_count`。
    failed_block_count = int(result.chunk_stats.get("failed_block_count") or 0)
    if result.failed_chapters:
        analysis.status = "partial"
        first = result.failed_chapters[0]
        analysis.error_code = (first.get("code") or LLMCallFailed.code)[:64]
        analysis.error_message = (
            f"{len(result.failed_chapters)} 个章节分析失败：{first.get('message') or ''}"
        )[:500]
        run_status = "failed"
    elif failed_block_count:
        # 只有块级失败 → 也是 partial（章节本身算成功）。
        analysis.status = "partial"
        analysis.error_code = "INCREMENTAL_BLOCK_FAILED"
        analysis.error_message = (
            f"{failed_block_count} 个正文块分析失败，其余块结果已保留"
        )[:500]
        run_status = "succeeded"
    else:
        analysis.status = "succeeded"
        analysis.error_code = None
        analysis.error_message = None
        run_status = "succeeded"
    analysis.finished_at = _now()
    # `skipped_unchanged` 用**引擎实际跳过的数量**覆盖 diff 统计里的推算值：
    # diff 统计按「未变 + 移动」算，而引擎只跳过 `char_count > 0` 的那些
    # （空章节本来就不送 AI，原因是另一个）。两者可能差几个。
    diff_stats["skipped_unchanged"] = result.skipped_unchanged
    # `ai_chapters_actual` = **实际送了几章**（`chapter_count` 减去实际跳过的）。
    # 与 `ai_chapters`（diff 认为该送几章）分开：force_full 时两者会不同。
    diff_stats["ai_chapters_actual"] = result.chapter_count - result.skipped_unchanged
    analysis.stats = _stats(
        chapter_count=result.chapter_count,
        conclusions=conclusions,
        discarded=discarded,
        baseline_target_count=baseline_target_count,
        failed_chapters=result.failed_chapters,
        graph_flags=binding.flags,
        diff_stats=diff_stats,
        context_stats=result.context_stats,
        chunk_stats=result.chunk_stats,
    )
    run_log.record_run(
        session,
        task_type="incremental_first",
        provider=provider,
        calls=run_log.call_count(provider) - calls_before,
        started_at=started_at,
        status=run_status,
        error_code=analysis.error_code,
        error_message=analysis.error_message,
        project_id=project_id,
        analysis_id=analysis.id,
        template_id=template.id,
        template_version=template.version_no,
    )
    session.flush()
    session.commit()
    return analysis


# ------------------------------------------------------------ 查询


def _format_revision(version_no: int | None) -> str | None:
    return None if version_no is None else f"v1.{version_no}"


def _analysis_item(session: Session, analysis: IncrementalAnalysis) -> dict:
    template = session.get(PromptTemplate, analysis.template_id)
    revision = session.get(BaselineRevision, analysis.baseline_revision_id)
    document = session.get(Document, analysis.document_id)
    version = session.get(DocumentVersion, analysis.document_version_id)
    return {
        "id": analysis.id,
        "project_id": analysis.project_id,
        "template_id": analysis.template_id,
        "template_name": template.name if template else None,
        "template_version": analysis.template_version,
        "provider": analysis.provider,
        "baseline_revision_id": analysis.baseline_revision_id,
        "baseline_revision_version": (
            _format_revision(revision.version_no) if revision else None
        ),
        "document_id": analysis.document_id,
        "document_name": document.name if document else None,
        "document_version_id": analysis.document_version_id,
        "document_version_no": version.version_no if version else None,
        "split_granularity": analysis.split_granularity,
        "status": analysis.status,
        "error_code": analysis.error_code,
        "error_message": analysis.error_message,
        "stats": analysis.stats,
        "started_at": analysis.started_at,
        "finished_at": analysis.finished_at,
        "second_pass_template_id": analysis.second_pass_template_id,
        "second_pass_status": analysis.second_pass_status,
        "second_pass_stats": analysis.second_pass_stats,
        "second_pass_error_code": analysis.second_pass_error_code,
        "second_pass_error_message": analysis.second_pass_error_message,
        "second_pass_started_at": analysis.second_pass_started_at,
        "second_pass_finished_at": analysis.second_pass_finished_at,
        "created_by": analysis.created_by,
        "created_at": analysis.created_at,
    }


def list_analyses(
    session: Session,
    project_id: int,
    *,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    query = select(IncrementalAnalysis).where(
        IncrementalAnalysis.project_id == project_id
    )
    if status is not None:
        query = query.where(IncrementalAnalysis.status == status)
    rows = session.scalars(
        query.order_by(IncrementalAnalysis.id.desc())
    ).all()
    items = [_analysis_item(session, row) for row in rows]
    return _page(items, page, page_size)


def load_analysis(
    session: Session, *, project_id: int, analysis_id: int
) -> IncrementalAnalysis:
    """按 (项目, id) 定位分析记录；跨项目一律 404。

    **公开**（13 期 T197）：波及分析路由要拿分析对象传给引擎
    （`impact.scan_impact(analysis=...)`），跨模块调私有的 `_load_analysis`
    不是好口径。
    """
    analysis = session.scalar(
        select(IncrementalAnalysis).where(
            IncrementalAnalysis.id == analysis_id,
            IncrementalAnalysis.project_id == project_id,
        )
    )
    if analysis is None:
        raise IncrementalAnalysisNotFound("分析记录不存在")
    return analysis


def _with_discarded_names(session: Session, item: dict) -> dict:
    """给详情里的丢弃明细补目标名（12.10 期，AC-288；16 期 T278 顺带补新链路）。

    **只在详情接口注入**：列表接口逐行构造且不展示丢弃明细，在那里补会变成 N+1。
    `stats` 是 JSON 列，先深拷贝再改——直接改 ORM 对象的 dict 会把实例标脏
    （只读接口不该产生 UPDATE）。

    覆盖三张明细列表：旧链路 `stats["discarded"]` + 新链路
    `stats["match_discarded"]`（实体丢弃）/ `stats["match_filtered"]`（候选剔除）。

    丢弃明细里的目标完全可能已被删除（本就可能是越界 / 已删 id），
    查不到名字就留 `None`，绝不让接口报错。
    """
    stats = item.get("stats")
    if not isinstance(stats, dict):
        return item
    detail_keys = [
        key
        for key in ("discarded", "match_discarded", "match_filtered")
        if isinstance(stats.get(key), list) and stats[key]
    ]
    if not detail_keys:
        return item

    pairs = [
        (row.get("target_type"), row.get("target_id"))
        for key in detail_keys
        for row in stats[key]
        if isinstance(row, dict)
        and row.get("target_type") in ("function", "feature_point")
        and isinstance(row.get("target_id"), int)
    ]
    names = _names_for(session, pairs)

    stats = copy.deepcopy(stats)
    for key in detail_keys:
        for row in stats[key]:
            if not isinstance(row, dict):
                continue
            row["target_name"] = names.get(
                (row.get("target_type"), row.get("target_id"))
            )
    item["stats"] = stats
    return item


def get_analysis(session: Session, *, project_id: int, analysis_id: int) -> dict:
    item = _analysis_item(
        session, load_analysis(session, project_id=project_id, analysis_id=analysis_id)
    )
    return _with_discarded_names(session, item)


def list_conclusions(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    chapter_id: int | None = None,
    target_type: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    query = select(IncrementalConclusion).where(
        IncrementalConclusion.analysis_id == analysis_id
    )
    if chapter_id is not None:
        query = query.where(IncrementalConclusion.chapter_id == chapter_id)
    if target_type is not None:
        query = query.where(IncrementalConclusion.target_type == target_type)
    rows = session.scalars(
        query.order_by(IncrementalConclusion.id)
    ).all()
    items = [
        {
            "id": row.id,
            "analysis_id": row.analysis_id,
            "chapter_id": row.chapter_id,
            "chapter_title": row.chapter_title,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "label_type": row.label_type,
            "confidence": float(row.confidence) if row.confidence is not None else None,
            "rationale": row.rationale,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    result = _page(items, page, page_size)
    # 目标名（12.10 期）：只对**当页** id 查一次联表，前端不再拼裸 `功能 #10096`。
    # 目标已删除时拿不到名字 → None，由前端回退成 `功能 #<id>`。
    names = _names_for(
        session,
        [(item["target_type"], item["target_id"]) for item in result["items"]],
    )
    for item in result["items"]:
        item["target_name"] = names.get((item["target_type"], item["target_id"]))
    return result


# ------------------------------------------------- 变更实体清单（13 期 T197）


def list_changed_entities(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    label_type: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """变更实体清单（**通道 A**：有 `target_id`，可评审回写）。

    **只收变更类标签**（`changed` / `affected`）——`unchanged` 是
    「本次没纳入回归范围」的实体，不该出现在待评审清单里
    （spec §5.3）。`new` 不落这张表（走草稿通道）。

    **归档结论不收**（`status='active'`）：结清后清单就该空了
    （spec §3.5「结清后必须同步过滤 `status='archived'`」）。

    **这是独立分页**，不复用抽屉那个硬取 200 条、无分页的数组（F14）。
    """
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    query = select(IncrementalConclusion).where(
        IncrementalConclusion.analysis_id == analysis_id,
        IncrementalConclusion.status == "active",
        IncrementalConclusion.label_type.in_(_CHANGED_LABEL_TYPES),
    )
    if label_type is not None:
        query = query.where(IncrementalConclusion.label_type == label_type)
    rows = session.scalars(query.order_by(IncrementalConclusion.id)).all()
    items = [
        {
            "target_type": row.target_type,
            "target_id": row.target_id,
            "target_name": None,
            "label_type": row.label_type,
            "chapter_id": row.chapter_id,
            "chapter_title": row.chapter_title,
            "confidence": float(row.confidence) if row.confidence is not None else None,
            "rationale": row.rationale,
        }
        for row in rows
    ]
    result = _page(items, page, page_size)
    # 目标名读时联表（与 `list_conclusions` 同一口径）：目标已删除时 None，
    # 前端回退成「功能 #<id>」。
    names = _names_for(
        session,
        [(item["target_type"], item["target_id"]) for item in result["items"]],
    )
    for item in result["items"]:
        item["target_name"] = names.get((item["target_type"], item["target_id"]))
    return result


# ------------------------------------------------------------ 第二遍


def _load_second_pass_template(session: Session) -> PromptTemplate:
    """第二遍模板：按名字前缀取 active 的最新一条。"""
    template = session.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.name.like(f"{SECOND_PASS_TEMPLATE_PREFIX}%"),
            PromptTemplate.status == "active",
        )
        .order_by(PromptTemplate.version_no.desc(), PromptTemplate.id.desc())
    )
    if template is None:
        raise SecondPassTemplateMissing("第二遍提示词模板缺失或已停用")
    return template


def _pending_conflict_count(session: Session, analysis_id: int) -> int:
    return (
        session.execute(
            select(func.count())
            .select_from(IncrementalConflict)
            .where(
                IncrementalConflict.analysis_id == analysis_id,
                IncrementalConflict.status == "pending",
            )
        ).scalar_one()
        or 0
    )


def _second_pass_stats(
    *,
    template: PromptTemplate,
    link_count: int,
    result: second_pass.SecondPassResult,
    provider_name: str,
) -> dict:
    return {
        "template_id": template.id,
        "template_version": template.version_no,
        "provider": provider_name,
        "chapter_link_count": link_count,
        "point_count": result.point_count,
        "decision_count": len(result.decisions),
        "new_count": sum(
            1 for item in result.conflicts if item.conflict_type == "new"
        ),
        "conflict_count": sum(
            1 for item in result.conflicts if item.conflict_type == "conflict"
        ),
        "propagated_count": result.propagated_count,
        "failed_target_type": None,
        "failed_target_id": None,
    }


def _clear_second_pass_rows(session: Session, analysis_id: int) -> None:
    """重跑前先删本分析的旧裁决与冲突，结果不累加。"""
    session.execute(
        delete(IncrementalDecision).where(
            IncrementalDecision.analysis_id == analysis_id
        )
    )
    session.execute(
        delete(IncrementalConflict).where(
            IncrementalConflict.analysis_id == analysis_id
        )
    )
    session.flush()


def _ensure_rule_links(
    session: Session, *, analysis: IncrementalAnalysis, actor: User
) -> int:
    """该版本还没有规则边时自动抽一次；已有则不重抽（不覆盖人工调整过的图）。"""
    existing = session.execute(
        select(func.count())
        .select_from(DocumentChapterLink)
        .where(
            DocumentChapterLink.version_id == analysis.document_version_id,
            DocumentChapterLink.source == "rule",
        )
    ).scalar_one()
    if existing:
        return int(existing)

    links.extract_links(
        session,
        project_id=analysis.project_id,
        document_id=analysis.document_id,
        version_id=analysis.document_version_id,
        actor=actor,
    )
    return int(
        session.execute(
            select(func.count())
            .select_from(DocumentChapterLink)
            .where(
                DocumentChapterLink.version_id == analysis.document_version_id,
                DocumentChapterLink.source == "rule",
            )
        ).scalar_one()
    )


def _persist_second_pass(
    session: Session,
    analysis: IncrementalAnalysis,
    result: second_pass.SecondPassResult,
    *,
    actor: User,
) -> None:
    decisions = [
        IncrementalDecision(
            analysis_id=analysis.id,
            target_type=item.target_type,
            target_id=item.target_id,
            target_name=item.target_name,
            decision=item.decision,
            confidence=item.confidence,
            rationale=item.rationale,
            evidence=item.evidence,
        )
        for item in result.decisions
    ]
    conflicts = [
        IncrementalConflict(
            analysis_id=analysis.id,
            target_type=item.target_type,
            target_id=item.target_id,
            target_name=item.target_name,
            conflict_type=item.conflict_type,
            candidates=item.candidates,
        )
        for item in result.conflicts
    ]
    if decisions:
        session.add_all(decisions)
    if conflicts:
        session.add_all(conflicts)
    # 13 期 T192：第二遍的 `new_points` 同时落草稿表。
    # 文档 / 版本从归属分析记录继承（spec §3.8.5）；章节归属为 NULL（F18）。
    # **重跑不新建同名草稿**：第二遍重跑会先清掉旧的裁决 / 冲突
    # （`_clear_second_pass_rows`），但草稿行**不许物理删除**（本期红线），
    # 所以靠「本分析已有同名 second_pass 草稿」来去重——否则每次重跑
    # 都会多出一条同名草稿，用户要重复决策，采纳时还会撞同名。
    existing_draft_names = set(
        session.scalars(
            select(BaselineNewDraft.name).where(
                BaselineNewDraft.analysis_id == analysis.id,
                BaselineNewDraft.source == "second_pass",
            )
        ).all()
    )
    for draft in result.new_drafts:
        if draft["name"] in existing_draft_names:
            continue
        drafts_service.create_draft(
            session,
            project_id=analysis.project_id,
            actor=actor,
            payload={
                **draft,
                "analysis_id": analysis.id,
                "document_id": analysis.document_id,
                "document_version_id": analysis.document_version_id,
            },
        )
    session.flush()


def run_second_pass(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    actor: User,
    provider: LLMProvider,
) -> IncrementalAnalysis:
    """触发第二遍。固定校验顺序见 spec-phase2 §5.2。

    1. 项目 404 / 归档 409 / 角色 403；
    2. 分析记录存在且属本项目 404；
    3. 第一遍 `succeeded`，否则 409 `SECOND_PASS_NOT_READY`；
    4. 第二遍模板存在且 active，否则 409 `SECOND_PASS_TEMPLATE_MISSING`；
    5. 无待裁决冲突，否则 409 `SECOND_PASS_CONFLICTS_PENDING`；
    6. 跑 2b-1/2b-2/2b-3，回填统计与状态。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)
    # `partial`（部分成功，12.10 期 T181.5）**允许**跑第二遍：
    # 已经落库的结论是有效的，失败章节只是没结论，不该把已有成果卡住。
    if analysis.status not in ("succeeded", "partial"):
        raise SecondPassNotReady("第一遍分析尚未成功，不能执行第二遍")

    template = _load_second_pass_template(session)
    if _pending_conflict_count(session, analysis.id):
        raise SecondPassConflictsPending("仍有待人工裁决的冲突，请先完成裁决再重跑")

    analysis.second_pass_template_id = template.id
    analysis.second_pass_status = "running"
    analysis.second_pass_error_code = None
    analysis.second_pass_error_message = None
    analysis.second_pass_started_at = _now()
    analysis.second_pass_finished_at = None
    session.flush()

    link_count = 0
    # 运行留痕（06 期 T86）：第二遍单独记一条 `incremental_second`
    calls_before = run_log.call_count(provider)
    started_at = time.monotonic()
    try:
        link_count = _ensure_rule_links(session, analysis=analysis, actor=actor)
        _clear_second_pass_rows(session, analysis.id)

        index = second_pass.build_point_index(session, analysis)
        result = second_pass.run_point_pass(
            session,
            analysis=analysis,
            provider=provider,
            template=template,
            index=index,
        )
        second_pass.propagate_impacts(index, result)
        _persist_second_pass(session, analysis, result, actor=actor)
    except AppError as exc:
        analysis.second_pass_status = "failed"
        analysis.second_pass_error_code = exc.code[:64]
        analysis.second_pass_error_message = (exc.message or exc.code)[:500]
        analysis.second_pass_finished_at = _now()
        analysis.second_pass_stats = _second_pass_stats(
            template=template,
            link_count=link_count,
            result=second_pass.SecondPassResult(point_count=0, prompted_count=0),
            provider_name=provider.name,
        )
        target_type = exc.extra.get("target_type")
        target_id = exc.extra.get("target_id")
        if target_type is not None:
            analysis.second_pass_stats["failed_target_type"] = target_type
        if target_id is not None:
            analysis.second_pass_stats["failed_target_id"] = target_id
        run_log.record_run(
            session,
            task_type="incremental_second",
            provider=provider,
            calls=run_log.call_count(provider) - calls_before,
            started_at=started_at,
            status="failed",
            error_code=exc.code,
            error_message=exc.message,
            project_id=project_id,
            analysis_id=analysis.id,
            template_id=template.id,
            template_version=template.version_no,
        )
        session.commit()
        raise
    except Exception as exc:  # 内部异常同样立刻失败，不让前端干等
        analysis.second_pass_status = "failed"
        analysis.second_pass_error_code = LLMCallFailed.code
        analysis.second_pass_error_message = f"第二遍执行失败：{exc}"[:500]
        analysis.second_pass_finished_at = _now()
        run_log.record_run(
            session,
            task_type="incremental_second",
            provider=provider,
            calls=run_log.call_count(provider) - calls_before,
            started_at=started_at,
            status="failed",
            error_code=LLMCallFailed.code,
            error_message=f"第二遍执行失败：{exc}",
            project_id=project_id,
            analysis_id=analysis.id,
            template_id=template.id,
            template_version=template.version_no,
        )
        session.commit()
        raise LLMCallFailed("第二遍执行失败") from exc

    analysis.second_pass_status = "succeeded"
    analysis.second_pass_finished_at = _now()
    analysis.second_pass_stats = _second_pass_stats(
        template=template,
        link_count=link_count,
        result=result,
        provider_name=provider.name,
    )
    run_log.record_run(
        session,
        task_type="incremental_second",
        provider=provider,
        calls=run_log.call_count(provider) - calls_before,
        started_at=started_at,
        status="succeeded",
        project_id=project_id,
        analysis_id=analysis.id,
        template_id=template.id,
        template_version=template.version_no,
    )
    session.flush()

    write_audit(
        session,
        "incremental.second_pass.run",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        after_data={
            "template_id": template.id,
            "template_version": template.version_no,
            "provider": provider.name,
            "point_count": result.point_count,
            "decision_count": len(result.decisions),
            "conflict_count": len(result.conflicts),
        },
    )
    session.commit()
    return analysis


def list_decisions(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    target_type: str | None = None,
    decision: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """第二遍裁决列表（分页）。"""
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    query = select(IncrementalDecision).where(
        IncrementalDecision.analysis_id == analysis_id
    )
    if target_type is not None:
        query = query.where(IncrementalDecision.target_type == target_type)
    if decision is not None:
        query = query.where(IncrementalDecision.decision == decision)
    rows = session.scalars(query.order_by(IncrementalDecision.id)).all()
    items = [
        {
            "id": row.id,
            "analysis_id": row.analysis_id,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "target_name": row.target_name,
            "decision": row.decision,
            "confidence": float(row.confidence) if row.confidence is not None else None,
            "rationale": row.rationale,
            "evidence": row.evidence,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return _page(items, page, page_size)


def list_conflicts(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    status: str | None = None,
    conflict_type: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """第二遍待人工裁决队列（分页）。"""
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    query = select(IncrementalConflict).where(
        IncrementalConflict.analysis_id == analysis_id
    )
    if status is not None:
        query = query.where(IncrementalConflict.status == status)
    if conflict_type is not None:
        query = query.where(IncrementalConflict.conflict_type == conflict_type)
    rows = session.scalars(query.order_by(IncrementalConflict.id)).all()
    items = [
        {
            "id": row.id,
            "analysis_id": row.analysis_id,
            "target_type": row.target_type,
            "target_id": row.target_id,
            "target_name": row.target_name,
            "conflict_type": row.conflict_type,
            "candidates": row.candidates,
            "status": row.status,
            "resolved_label_type": row.resolved_label_type,
            "resolved_by": row.resolved_by,
            "resolved_at": row.resolved_at,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return _page(items, page, page_size)


# ------------------------------------------------------------ 人工裁决


def _validate_resolution(payload: ConflictResolve) -> tuple[str, str | None]:
    """`confirmed` 必带 `label_type`，`rejected` 不允许带；其余非法。"""
    decision = payload.decision
    if decision not in ("confirmed", "rejected"):
        raise InvalidConflictResolution("decision 只允许 confirmed 或 rejected")
    if decision == "confirmed":
        if payload.label_type is None:
            raise InvalidConflictResolution("确认裁决必须指定 label_type")
        if payload.label_type not in ("changed", "affected", "unchanged"):
            raise InvalidConflictResolution(
                "label_type 只允许 changed / affected / unchanged"
            )
        return decision, payload.label_type
    if payload.label_type is not None:
        raise InvalidConflictResolution("驳回时不允许带 label_type")
    return decision, None


def resolve_conflict(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    conflict_id: int,
    actor: User,
    payload: ConflictResolve,
) -> IncrementalConflict:
    """人工裁决一条冲突。

    只改冲突行本身（`status` / `resolved_label_type` / `resolved_by` / `resolved_at`），
    **不写 `baseline_labels`**——产出段是下一期的事。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)
    conflict = session.scalar(
        select(IncrementalConflict).where(
            IncrementalConflict.id == conflict_id,
            IncrementalConflict.analysis_id == analysis.id,
        )
    )
    if conflict is None:
        raise ConflictNotFound("冲突记录不存在或不属于该分析")
    if conflict.status != "pending":
        raise ConflictAlreadyResolved("该冲突已完成裁决，不能重复处理")

    decision, label_type = _validate_resolution(payload)

    conflict.status = decision
    conflict.resolved_label_type = label_type
    conflict.resolved_by = actor.id
    conflict.resolved_at = _now()
    session.flush()

    write_audit(
        session,
        "incremental.conflict.resolve",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_conflict",
        target_id=conflict.id,
        after_data={
            "analysis_id": analysis.id,
            "conflict_type": conflict.conflict_type,
            "target_type": conflict.target_type,
            "target_id": conflict.target_id,
            "decision": decision,
            "label_type": label_type,
        },
    )
    session.commit()
    return conflict


# ------------------------------------------------------------ 产出段（第三期）


def _apply_sources(
    session: Session, analysis: IncrementalAnalysis
) -> tuple[list[IncrementalDecision], list[IncrementalConflict], list]:
    """读第二遍结果并挑出可落标签的目标（spec §5.1）。"""
    decisions = session.scalars(
        select(IncrementalDecision)
        .where(IncrementalDecision.analysis_id == analysis.id)
        .order_by(IncrementalDecision.id)
    ).all()
    conflicts = session.scalars(
        select(IncrementalConflict)
        .where(IncrementalConflict.analysis_id == analysis.id)
        .order_by(IncrementalConflict.id)
    ).all()
    return decisions, conflicts, apply_engine.collect_labelable(decisions, conflicts)


def _collect_diffusion_targets(
    session: Session, *, analysis: IncrementalAnalysis
) -> list[apply_engine.LabelableTarget]:
    """**渠道 C** 命中的实体 → 可落标签目标（14 期 T221-3 · D7 / AC-367）。

    渠道 C = **扩散通道**：基线实体所在章节**被引用图路径命中**（不是种子章节）
    → 它经由引用图被本次变更波及 → 自动获得 `affected` 标签。

    **口径来源**：`impact.scan_impact` 的实体清单里 `source='diffusion'` 的那些。
    **复用同一份扫描结果**（而不是在这里再算一遍）——
    否则「界面上显示 affected」与「产出真的写了 affected」会出现分叉，
    而用户看不出哪个是真的。

    **只认渠道 C**：`conclusions`（通道 A）已经有第二遍裁决管，
    `fallback`（通道 B）是种子章节里的归属兜底（标签恒为 `unchanged`）——
    两者都不该被自动打上 `affected`。

    **扫描失败不阻断产出**：实体清单拿不到就返回空列表，
    自动打标签是「锦上添花」，不该让用户的产出跑不起来。
    """
    try:
        result = impact_engine.scan_impact(
            session,
            analysis=analysis,
            # 14 期 T222：未变章节也要进清单（通道 B 兜底），
            # 否则「本次全部章节都未变」时渠道 C 拿到的实体也是空的。
            unchanged_chapter_ids=chapter_diff.unchanged_ids_from_stats(
                analysis.stats
            ),
        )
    except Exception as exc:  # noqa: BLE001 - 自动打标签失败不该阻断产出
        logger.warning(
            "渠道 C 扫描失败，跳过自动打 affected：analysis_id=%s error=%s",
            analysis.id,
            exc,
        )
        return []

    return [
        apply_engine.LabelableTarget(
            target_type=item.target_type,
            target_id=item.target_id,
            target_name=item.target_name,
            label_type="affected",
            # `source` 标 `diffusion`——审计里能看出这条标签是
            # 「图谱扩散自动打的」还是「第二遍裁决的」。
            source=impact_engine.DIFFUSION_SOURCE,
            source_id=None,
        )
        for item in result.entities
        if item.source == impact_engine.DIFFUSION_SOURCE
    ]


# 合并两路目标时的**标签优先级**（数字越小越优先）。
# `changed > affected` 与上游方案 §4.5 的聚合规则一致。
_LABEL_PRIORITY = {"changed": 0, "affected": 1}


def _merge_targets(
    targets: list[apply_engine.LabelableTarget],
    extra: list[apply_engine.LabelableTarget],
) -> list[apply_engine.LabelableTarget]:
    """合并两路目标并**按 `(target_type, target_id)` 去重**。

    **标签按优先级取高的那一个**（`changed > affected`）：
    同一实体既被第二遍裁决（`changed`）又被渠道 C 命中（`affected`）时，
    取 `changed`——第二遍的裁决是人工 / 模型明确判定的，
    比图谱扩散的推断更权威。

    **与到达顺序无关**（用的是优先级比较，不是「先到先得」）：
    两路的先后顺序变了，合并结果不变。
    """
    merged: list[apply_engine.LabelableTarget] = []
    seen: dict[tuple[str, int], int] = {}

    for target in [*targets, *extra]:
        key = (target.target_type, target.target_id)
        index = seen.get(key)
        if index is None:
            seen[key] = len(merged)
            merged.append(target)
            continue
        existing = merged[index]
        if _LABEL_PRIORITY.get(target.label_type, 99) < _LABEL_PRIORITY.get(
            existing.label_type, 99
        ):
            merged[index] = target

    return merged


def _apply_stats(
    *,
    revision: BaselineRevision,
    decisions: list[IncrementalDecision],
    conflicts: list[IncrementalConflict],
    targets: list[apply_engine.LabelableTarget],
    result: apply_engine.WriteResult,
    diffusion_count: int = 0,
    auto_affected: bool = False,
) -> dict:
    """`apply_stats`：标签计数 + 跳过原因计数（spec §4.2.1）。

    `diffusion_count` 是 14 期 T221-3 新增的**渠道 C 自动打标数**：
    本次有多少实体因图谱扩散被自动标成 `affected`。
    前端产出确认弹窗要展示「将写入 N 条受影响标签」（T226），
    这个数就是那个 N。

    `auto_affected` 是**开关状态**（`incremental.apply.auto_affected`），
    与 `diffusion_count` **解耦**：
    - 开关开着但这次渠道 C 命中 0 条 → `auto_affected=True` + `diffusion_count=0`
      （前端要说「开关开着，这次没有扩散出的受影响实体」）；
    - 开关关着 → `auto_affected=False`（前端要说「本次没有自动打标」）。

    **为什么不等于 `diffusion_count > 0`**：那是「本次写了几条」，
    不是「开关开没开」。两者混用会让前端在「开关开着但 0 命中」时
    误报「自动打标功能没生效」。
    """
    written = {(row.target_type, row.target_id) for row in result.labels}
    return {
        "revision_id": revision.id,
        "revision_status": revision.status,
        "label_count": result.label_count,
        "changed_count": sum(
            1 for row in result.labels if row.label_type == "changed"
        ),
        "affected_count": sum(
            1 for row in result.labels if row.label_type == "affected"
        ),
        "skipped_missing_count": len(result.skipped_missing),
        "skipped_new_count": sum(
            1
            for row in conflicts
            if row.conflict_type == "new" and row.status == "confirmed"
        ),
        "unchanged_count": sum(
            1 for row in decisions if row.decision == "unchanged"
        )
        + sum(
            1
            for row in conflicts
            if row.status == "confirmed" and row.resolved_label_type == "unchanged"
        ),
        "conflict_label_count": sum(
            1
            for target in targets
            if target.source == "conflict"
            and (target.target_type, target.target_id) in written
        ),
        # 14 期 T221-3：渠道 C 自动打的受影响标签数。
        "diffusion_count": diffusion_count,
        # 开关**状态**（不是「本次写了几条」）：
        # 前端要能区分「开关开着但这次 0 命中」与「开关关着」。
        "auto_affected": auto_affected,
    }


def run_apply(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    actor: User,
) -> IncrementalAnalysis:
    """把第二遍结果落成基线标签，并复用 / 新建待审核快照。

    固定校验顺序（spec-phase3 §6）：

    1. 项目 404 / 归档 409 / 角色 403；
    2. 分析记录存在且属本项目 404；
    3. 第二遍 `succeeded`，否则 409 `APPLY_NOT_READY`；
    4. 无 `pending` 冲突，否则 409 `APPLY_CONFLICTS_PENDING`；
    5. 有可落标签的目标，否则 409 `APPLY_NO_LABELABLE_TARGET`；
    6. 置 running → 逻辑清除旧产出 → 落标签 + 快照 → 回填统计与状态。

    失败置 `failed` + `apply_error_*`，已产出的标签保留（不物理删除）。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)
    if analysis.second_pass_status != "succeeded":
        raise ApplyNotReady("第二遍分析尚未成功，不能应用产出")
    if _pending_conflict_count(session, analysis.id):
        raise ApplyConflictsPending("仍有待人工裁决的冲突，请先完成裁决")

    decisions, conflicts, targets = _apply_sources(session, analysis)

    # 14 期 T221-3（D7）：渠道 C 自动打 `affected`。
    #
    # **开关关掉时不收集渠道 C** —— 退回 13 期的「人工勾选后回写」旧行为。
    # 收集在**校验之前**，因为渠道 C 命中本身就是「可落标签目标」：
    # 第二遍一条裁决都没有、但图谱扩散带出了受影响实体时，
    # 产出**照样有意义**（自动写一批 affected），不该被
    # `APPLY_NO_LABELABLE_TARGET` 拦下。
    auto_affected = diffusion_config.load_auto_affected(session)
    diffusion_targets: list[apply_engine.LabelableTarget] = []
    if auto_affected:
        diffusion_targets = _collect_diffusion_targets(session, analysis=analysis)
    targets = _merge_targets(targets, diffusion_targets)

    if not targets:
        raise ApplyNoLabelableTarget("没有可落标签的 changed / affected 目标")

    analysis.apply_status = "running"
    analysis.apply_started_at = _now()
    analysis.apply_finished_at = None
    analysis.apply_error_code = None
    analysis.apply_error_message = None
    analysis.apply_revision_id = None
    analysis.apply_stats = None
    session.flush()

    revision: BaselineRevision | None = None
    try:
        apply_engine.clear_previous(session, analysis=analysis, actor=actor)
        revision = apply_engine.resolve_revision(
            session,
            project_id=project_id,
            actor=actor,
            analysis=analysis,
        )
        result = apply_engine.write_labels(
            session,
            analysis=analysis,
            revision_id=revision.id,
            targets=targets,
            actor=actor,
        )
        # 渠道 C 实际写进去的条数（目标可能已被归档 → 跳过）。
        written_keys = {(row.target_type, row.target_id) for row in result.labels}
        diffusion_count = sum(
            1
            for target in diffusion_targets
            if (target.target_type, target.target_id) in written_keys
        )
        stats = _apply_stats(
            revision=revision,
            decisions=decisions,
            conflicts=conflicts,
            targets=targets,
            result=result,
            diffusion_count=diffusion_count,
            auto_affected=auto_affected,
        )
    except AppError as exc:
        analysis.apply_status = "failed"
        analysis.apply_error_code = exc.code[:64]
        analysis.apply_error_message = (exc.message or exc.code)[:500]
        analysis.apply_finished_at = _now()
        if revision is not None:
            analysis.apply_revision_id = revision.id
        session.commit()
        raise
    except Exception as exc:  # 内部异常同样落 failed，不让前端干等
        analysis.apply_status = "failed"
        analysis.apply_error_code = "INTERNAL_ERROR"
        analysis.apply_error_message = f"产出执行失败：{exc}"[:500]
        analysis.apply_finished_at = _now()
        session.commit()
        raise

    analysis.apply_status = "succeeded"
    analysis.apply_revision_id = revision.id
    analysis.apply_stats = stats
    analysis.apply_finished_at = _now()
    session.flush()

    # 14 期 T221-3：自动打的 `affected` 标签**单独写一条审计**
    # （AC-367 指定 `action='baseline.label.apply'`，来源标 `diffusion`）。
    #
    # **为什么单独一条而不是塞进 `incremental.apply.run`**：
    # 「谁在什么时候因为图谱扩散给哪些实体打了 affected」是一条**独立事实**，
    # 混在产出汇总里会让人分不清「这条 affected 是第二遍判的，
    # 还是图谱扩散自动打的」。审计要能回答这个问题。
    if diffusion_count:
        write_audit(
            session,
            "baseline.label.apply",
            actor_id=actor.id,
            actor_role=actor.global_role,
            project_id=project_id,
            target_type="incremental_analysis",
            target_id=analysis.id,
            after_data={
                "revision_id": revision.id,
                "label_type": "affected",
                "source": impact_engine.DIFFUSION_SOURCE,
                "diffusion_count": diffusion_count,
                "labels": [
                    {
                        "target_type": target.target_type,
                        "target_id": target.target_id,
                        "target_name": target.target_name,
                    }
                    for target in diffusion_targets
                    if (target.target_type, target.target_id) in written_keys
                ],
            },
        )

    write_audit(
        session,
        "incremental.apply.run",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        after_data={
            "revision_id": revision.id,
            "revision_status": revision.status,
            **stats,
        },
    )
    session.commit()
    return analysis


def _names_for(
    session: Session, pairs: list[tuple[str, int]]
) -> dict[tuple[str, int], str]:
    """`(target_type, target_id) → 名称`。删除 / 归档的实体也查得到名字。

    12.10 期从 `_target_names` 抽出来的通用查询：结论列表、丢弃明细、产出标签
    三处共用，避免各写一份 `IN (...)` 查询、口径漂移。
    """
    function_ids = {target_id for kind, target_id in pairs if kind == "function"}
    point_ids = {target_id for kind, target_id in pairs if kind == "feature_point"}
    names: dict[tuple[str, int], str] = {}
    if function_ids:
        for function_id, name in session.execute(
            select(BaselineFunction.id, BaselineFunction.name).where(
                BaselineFunction.id.in_(function_ids)
            )
        ):
            names[("function", int(function_id))] = name
    if point_ids:
        for point_id, name in session.execute(
            select(BaselineFeaturePoint.id, BaselineFeaturePoint.name).where(
                BaselineFeaturePoint.id.in_(point_ids)
            )
        ):
            names[("feature_point", int(point_id))] = name
    return names


def _target_names(session: Session, labels: list[BaselineLabel]) -> dict[tuple[str, int], str]:
    """产出标签的目标名称。删除 / 归档的实体也查得到名字。"""
    return _names_for(
        session, [(row.target_type, row.target_id) for row in labels]
    )


def list_applied_labels(
    session: Session, *, project_id: int, analysis_id: int
) -> dict:
    """本次分析产出的标签列表 + `revoked` 派生标记（spec §5.5）。

    返回全部映射行（含已清除的历史行）；`revoked` 只在
    「有过产出且全部被清除」时为真，记录本身不动。
    """
    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)
    rows = session.execute(
        select(IncrementalLabel, BaselineLabel)
        .join(BaselineLabel, BaselineLabel.id == IncrementalLabel.baseline_label_id)
        .where(IncrementalLabel.analysis_id == analysis.id)
        .order_by(IncrementalLabel.id)
    ).all()
    labels = [label for _, label in rows]
    names = _target_names(session, labels)

    items = [
        {
            "id": mapping.id,
            "baseline_label_id": label.id,
            "revision_id": label.revision_id,
            "target_type": label.target_type,
            "target_id": label.target_id,
            "target_name": names.get((label.target_type, label.target_id)),
            "label_type": label.label_type,
            "status": label.status,
            "cleared_by": label.cleared_by,
            "cleared_at": label.cleared_at,
            "clear_reason": label.clear_reason,
        }
        for mapping, label in rows
    ]
    return {
        "analysis_id": analysis.id,
        "apply_status": analysis.apply_status,
        "apply_revision_id": analysis.apply_revision_id,
        "apply_stats": analysis.apply_stats,
        "labels": items,
        "revoked": bool(items) and all(item["status"] == "cleared" for item in items),
    }


__all__ = [
    "MATCH_PROGRESS_TASK_TYPE",
    "MATCH_TEMPLATE_NAME",
    "MatchRunSummary",
    "apply_match_results",
    "create_analysis",
    "create_match_analysis",
    "ensure_match_member_writable",
    "ensure_readable",
    "execute_match_run",
    "get_analysis",
    "list_analyses",
    "list_applied_labels",
    "list_conflicts",
    "list_conclusions",
    "list_decisions",
    "materialize_new_drafts",
    "prepare_scope_run",
    "resolve_conflict",
    "run_apply",
    "run_scope_match_async",
    "run_second_pass",
]


# ------------------------------------------------------------ 新链路（15 期）
#
# 以下是 15 期新链路（基线精准比对 + 图扩散 + 防呆匹配）的服务层。
# **既有函数一个都没动**——旧链路的 22 个端点与 4 张结果表零改动是双轨制的
# 核心前提。这里只**追加**新链路需要的东西。


MATCH_TEMPLATE_NAME = aggregate.MATCH_TEMPLATE_NAME


def _load_match_template(session: Session) -> PromptTemplate:
    """取匹配模板（按**名字**取，不按 `template_id`）。

    **为什么按名字**：模板 id 是自增的，迁移播种顺序一变就错；名字是稳定契约
    （与旧页面过滤新链路记录的口径一致——都按 `template_name`）。

    **必须 `status='active'`**：downgrade 会把模板**停用**（不物理删），
    停用后既不该被选中也不该被建记录。
    """
    template = session.scalar(
        select(PromptTemplate).where(
            PromptTemplate.task_type == "incremental",
            PromptTemplate.name == MATCH_TEMPLATE_NAME,
        )
    )
    if template is None:
        raise TemplateNotFound("匹配提示词模板不存在")
    if template.status != "active":
        raise TemplateDisabled("匹配提示词模板已停用")
    return template


def _load_match_chapters(
    session: Session, *, project_id: int, chapter_ids: list[int]
) -> list[DocumentChapter]:
    """校验并取回勾选的章节。

    **章节必须属于本项目的生效文档版本**：任一章节不属 → 404。
    **空列表 → 400**（没勾章节就跑匹配没有意义）。

    顺序按传入的 `chapter_ids` 保留——`root_chapter_ids` 记的是**用户勾选的
    顺序**（前端按树上顺序勾选），不是库里的 `seq` 顺序。
    """
    if not chapter_ids:
        raise MatchInputEmpty("请至少勾选一个章节")

    unique_ids = list(dict.fromkeys(chapter_ids))
    rows = session.scalars(
        select(DocumentChapter)
        .join(DocumentVersion, DocumentVersion.id == DocumentChapter.version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            DocumentChapter.id.in_(unique_ids),
            Document.project_id == project_id,
        )
    ).all()
    found = {row.id: row for row in rows}
    missing = [chapter_id for chapter_id in unique_ids if chapter_id not in found]
    if missing:
        raise MatchChapterNotFound(f"章节不存在或不属于该项目：{sorted(missing)}")

    active_version_ids = set(
        session.scalars(
            select(DocumentVersion.id).where(
                DocumentVersion.id.in_({row.version_id for row in rows}),
                DocumentVersion.status == "active",
            )
        )
    )
    not_active = [
        chapter_id
        for chapter_id, row in found.items()
        if row.version_id not in active_version_ids
    ]
    if not_active:
        raise MatchChapterNotFound(f"章节不属于生效的文档版本：{sorted(not_active)}")

    return [found[chapter_id] for chapter_id in unique_ids]


def create_match_analysis(
    session: Session,
    *,
    project_id: int,
    actor: User,
    payload: MatchAnalysisCreate,
) -> IncrementalAnalysis:
    """**只建记录，不跑第一遍**（新链路的建记录端点）。

    与旧链路 `create_analysis` 的三处关键差异：

    | 项 | 旧链路 | 新链路 |
    |---|---|---|
    | `status` | `running` → 跑完回填 | **`pending`**（已建、未跑）→ `running` → 终态 |
    | `template_id` | 前端传的模板 id | **匹配模板**（按名字取，不让前端选） |
    | `root_chapter_ids` | 无 | **存本次分析根**（可复现） |

    **为什么是 `pending` 而不是 `succeeded`**（15.5 期 T248 · D6 状态机）：
    建记录只是「建了一条分析」，**匹配还没跑**。15 期的「创建即 succeeded」
    让库里看不出「没跑 / 跑挂」——批次列表与「已分析」角标都无从判断。
    新链路的状态机固定为：

    ```
    pending（已建） → running（scope-run 已提交） → succeeded / failed
    ```

    **图快照照旧绑定**（复用 `_bind_graph_snapshots`）：上游 / 下游扩散都要靠它
    保证可复现（spec §2.12 R12）。

    **事务**：只 add + flush，**由调用方 commit**（与 `create_analysis` 的
    「写审计 → commit」顺序一致）。
    """
    # 校验顺序（spec §5.4）：项目 404 → 归档 409 → 角色 403 → 章节 404/400
    # → 基线快照 400。
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)

    template = _load_match_template(session)
    revision = _load_revision(
        session, project_id=project_id, revision_id=payload.baseline_revision_id
    )
    chapters = _load_match_chapters(
        session, project_id=project_id, chapter_ids=payload.chapter_ids
    )
    version = session.get(DocumentVersion, chapters[0].version_id)
    document = session.get(Document, version.document_id)

    analysis = IncrementalAnalysis(
        project_id=project_id,
        template_id=template.id,
        template_version=template.version_no,
        provider="mock",
        baseline_revision_id=revision.id,
        document_id=document.id,
        document_version_id=version.id,
        split_granularity=DEFAULT_GRANULARITY,
        # **15.5 期 T248 · D6**：建记录 = 已建、未跑 → `pending`。
        # `finished_at` 留空——它只在跑完（succeeded / failed）时才有值。
        status="pending",
        started_at=_now(),
        finished_at=None,
        root_chapter_ids=[chapter.id for chapter in chapters],
        created_by=actor.id,
    )
    session.add(analysis)
    session.flush()

    binding = _bind_graph_snapshots(
        session,
        project_id=project_id,
        actor_id=actor.id,
        revision=revision,
        target_version_id=version.id,
    )
    analysis.baseline_graph_snapshot_id = binding.baseline_graph_snapshot_id
    analysis.target_graph_snapshot_id = binding.target_graph_snapshot_id
    analysis.stats = {
        **binding.flags,
        "match_roots": [chapter.id for chapter in chapters],
        "match_root_count": len(chapters),
    }
    session.flush()

    write_audit(
        session,
        "incremental.match.analysis.create",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        after_data={
            "template_id": template.id,
            "template_version": template.version_no,
            "baseline_revision_id": revision.id,
            "document_id": document.id,
            "document_version_id": version.id,
            "root_chapter_ids": analysis.root_chapter_ids,
            "baseline_graph_snapshot_id": binding.baseline_graph_snapshot_id,
            "target_graph_snapshot_id": binding.target_graph_snapshot_id,
            **binding.flags,
        },
    )
    return analysis
# ------------------------------------------------------------ 新链路·匹配执行（15 期 T236）

# 进度任务类型（只用于 `progress.py` 的快照标识，不落库）
MATCH_PROGRESS_TASK_TYPE = "incremental_match"


@dataclass(frozen=True)
class MatchRunSummary:
    """一轮匹配的执行摘要（后台线程与单测共用）。"""

    analysis_id: int
    result_count: int
    discarded_count: int
    stats: dict


def _root_chapter_inputs(
    session: Session,
    analysis: IncrementalAnalysis,
    roots: list[int],
) -> list[match_context.ChapterInput]:
    """把分析根取成「章节 id + 标题 + 正文」（顺序按 `root_chapter_ids`）。

    **只取属于本分析文档版本的章节**：`root_chapter_ids` 是创建记录时校验过的，
    但用户可能在两次 `scope-run` 之间换了文档版本——取不到的章节直接跳过，
    不让整轮匹配因为一条悬空 id 失败。
    """
    rows = {
        row.id: row
        for row in session.scalars(
            select(DocumentChapter).where(
                DocumentChapter.id.in_(roots),
                DocumentChapter.version_id == analysis.document_version_id,
            )
        )
    }
    return [
        match_context.ChapterInput(
            chapter_id=chapter_id,
            title=rows[chapter_id].title,
            text=rows[chapter_id].content or "",
        )
        for chapter_id in roots
        if chapter_id in rows
    ]


def _finish_match_progress(
    task_id: str | None,
    *,
    project_id: int,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    """写进度终态（任务不存在时静默跳过）。"""
    if not task_id:
        return
    progress_store.finish(
        task_id,
        project_id=project_id,
        status=status,
        error_code=error_code,
        error_message=error_message,
    )


def _context_envelope(
    entity: match_prompt.RequirementEntity | None,
    *,
    ai_description: str | None = None,
    ai_status: str = "skipped",
) -> str:
    """把实体的原文上下文打包成 **JSON 信封**（spec §3.7 · D4）。

    信封字段**必须与 T257 前端 / T258 契约脚本按名核对**：

    ```json
    {
      "raw_context": "……",
      "context_lines": {"start": 41, "end": 43},
      "ai_description": "",
      "ai_status": "skipped",
      "ai_model": null
    }
    ```

    **15.5 期 T256.2**：`ai_description` / `ai_status` 由**语义补全**写入
    （`generated` = 补出了描述；`unavailable` = 补不出来，走兜底文案）。
    没有实体上下文时（`entity is None`）三段仍要给**合法形状**——
    前端按字段名读，不能因为「没上下文」就少字段。
    """
    if entity is None:
        payload = {
            "raw_context": "",
            "context_lines": {"start": 0, "end": 0},
            "ai_description": ai_description or "",
            "ai_status": ai_status,
            "ai_model": None,
        }
    else:
        payload = {
            "raw_context": entity.context or "",
            "context_lines": {
                "start": entity.context_start,
                "end": entity.context_end,
            },
            "ai_description": ai_description or "",
            "ai_status": ai_status,
            "ai_model": None,
        }
    return json.dumps(payload, ensure_ascii=False)


def _semantic_items(
    entities: list[match_prompt.RequirementEntity],
    outcomes: list,
) -> tuple[list[match_semantic.SemanticItem], dict[str, int]]:
    """挑出**要补全**的新增类实体（编号成清单）。

    返回 `(items, index_by_name)`：
    - `items` 是给模型看的清单（`index` 是清单里的序号）；
    - `index_by_name` 是**实体名 → 序号**的映射，落库时按实体名回查。

    **只挑新增类**（`category='new'`）——变更 / 受影响类有基线侧正文可比对，
    不需要语义补全（与 P2-7「只有 Tab ② 用得到」同源）。

    **触发判据**（spec §3.7）：是接口路径 **或** 是表格行，**且**自带描述里
    没有可用的中文说明。普通功能名（本来就是中文）**不触发**——
    模型补不出比原文更好的话，纯属浪费一次调用。
    """
    by_name = {entity.name: entity for entity in entities}
    items: list[match_semantic.SemanticItem] = []
    index_by_name: dict[str, int] = {}
    for outcome in outcomes:
        if outcome.category != "new":
            continue
        entity = by_name.get(outcome.entity_name)
        if entity is None:
            continue
        if not match_semantic.should_complete(entity.name, entity.excerpt):
            continue
        index_by_name[entity.name] = len(items)
        items.append(
            match_semantic.SemanticItem(
                index=len(items),
                entity_name=entity.name,
                raw_context=entity.context or entity.excerpt,
            )
        )
    return items, index_by_name


def _active_baseline_module_names(
    session: Session, *, project_id: int
) -> list[str]:
    """当前项目 active 基线模块名清单（17 期 T290：补全 Prompt 优先复用 / 原文校验白名单）。"""
    return [
        name
        for name in session.scalars(
            select(BaselineModule.name)
            .where(
                BaselineModule.project_id == project_id,
                BaselineModule.status == "active",
            )
            .order_by(BaselineModule.sort_order, BaselineModule.id)
        )
        if name
    ]


def _document_full_text(session: Session, *, version_id: int) -> str:
    """整份文档全文（该版本**全部章节**的标题 + 正文）——17 期 T290 原文校验范围。

    **必须用整份文档全文**：模型给的模块名可能来自未选中章节
    （如选 3.7 但模块名来自 3.1）——只校验所选章节正文会把合法模块名误丢弃。
    章节标题也纳入（模块名常直接出现在标题里，如「3.1 文件分享」）。
    """
    rows = session.scalars(
        select(DocumentChapter)
        .where(DocumentChapter.version_id == version_id)
        .order_by(DocumentChapter.seq)
    ).all()
    return "\n".join(f"{row.title}\n{row.content or ''}" for row in rows)


def _write_match_terminal_status(
    *,
    project_id: int,
    analysis_id: int,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    """把分析记录的**运行终态**写进库（15.5 期 T248 · D6）。

    **必须用独立 session**（不能复用 `execute_match_run` 的那个）：
    终态必须在**事务提交之后**写——否则①`failed` 会被回滚掉，
    ②`succeeded` 可见时结果还没提交（前端拉到的是旧数据，
    用户只能手动 F5）。15 期已在进度终态上踩过同一个坑。

    **为什么不用 `session_scope()` 的自动提交**：这里要吞掉一切异常
    （后台线程不能把异常抛给解释器），所以自己开连接 + 自己 commit。

    **失败不阻断**：写状态失败只记日志——这一轮的结果已经落库了，
    不能因为「状态没写上」就把整轮判定为失败。
    """
    try:
        with session_scope() as session:
            row = session.get(IncrementalAnalysis, analysis_id)
            if row is None or row.project_id != project_id:
                return
            row.status = status
            row.finished_at = _now()
            row.error_code = error_code
            row.error_message = error_message
            session.commit()
    except Exception:  # noqa: BLE001 - 写状态失败不能拖垮整轮
        logger.exception(
            "写匹配终态失败：project_id=%s analysis_id=%s status=%s",
            project_id,
            analysis_id,
            status,
        )


def execute_match_run(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    provider: LLMProvider,
    progress_task_id: str | None = None,
    finish_progress_on_success: bool = True,
) -> MatchRunSummary:
    """跑一轮匹配：范围扩散 → 抽实体 → 装配候选 → 逐实体调模型 → 落库。

    **事务边界**：只 `flush` 不 `commit`——提交由调用方掌握（后台线程用
    `session_scope`，单测用夹具事务）。**失败整批不落库**：异常向上抛，
    外层回滚（与「推导失败整批回滚」同构）。

    **重跑语义**：同一分析重跑时**不物理删除**旧结果（R7），而是把上一批
    `status='active'` 的行**归档**（`status='archived'`）——唯一键含 `status`，
    归档行与新行共存，历史可追溯。

    **`finish_progress_on_success=False`**：把「写成功终态」这一步**交给调用方**，
    且必须在**事务提交之后**再写。

    **为什么必须这样**：进度终态一旦可见，前端就立刻来拉结果。
    若在 `commit` **之前**写终态，前端读到的还是**上一轮的旧数据**——
    用户看到的现象是「分析完了但结果没变，只能手动按 F5」。
    后台线程（`run_scope_match_async`）因此传 `False`，
    在 `session_scope` 提交成功**之后**才写终态。
    """
    roots = list(analysis.root_chapter_ids or [])
    if not roots:
        raise MatchInputEmpty("该分析记录没有分析根，请重新勾选章节")

    template = _load_match_template(session)
    upstream_config = match_config.load_upstream_config(session)

    # **15.5 期 T256.1 · P0-3 修正**：留痕的「跑前基线」在这里取。
    # 留痕从 `run_match` 上移到本函数——语义补全（T256.2）发生在
    # `run_match` **返回之后**，留痕若还在 `run_match` 里写，
    # 那次补全调用就**进不了 `call_count`**。
    calls_before = run_log.call_count(provider)
    started_at = time.monotonic()

    scope = match_scope.expand_scope(
        session,
        target_graph_snapshot_id=analysis.target_graph_snapshot_id,
        root_chapter_ids=roots,
    )
    chapter_inputs = _root_chapter_inputs(session, analysis, roots)
    # **15.5 期 T254**：清洗命中按规则码计数（只进 `stats`，不改表）。
    cleaned_counts: dict[str, int] = {}
    entities = match_context.extract_entities(
        chapter_inputs, cleaned_counts=cleaned_counts
    )
    candidates = match_context.build_candidates(session, project_id=analysis.project_id)

    # **15.6 期 T260 · D12**：候选清单**每轮一份**存档（与结果行**同一事务**）。
    #
    # **落库点是这里**（装配完 `candidates`、写结果行之前）——快照必须与
    # 「模型这一轮实际看到的清单」**逐字节一致**；晚落一步，中间态会被
    # 「跑完了但清单还没存」污染。
    #
    # **重跑先删本 `analysis_id` 的旧行**（`uk_imatchcand_analysis` 是唯一索引）：
    # 候选清单是**纯派生存档**（重跑会重新生成），删旧的**不丢任何事实**——
    # 这是 R3「不物理删除业务行」的**唯一豁免**（存档表不是业务数据）。
    session.execute(
        delete(IncrementalMatchCandidate).where(
            IncrementalMatchCandidate.analysis_id == analysis.id
        )
    )
    session.add(
        IncrementalMatchCandidate(
            analysis_id=analysis.id,
            payload=match_context.serialize_candidates(candidates),
            candidate_count=len(candidates),
        )
    )

    if progress_task_id:
        progress_store.start(
            progress_task_id,
            task_type=MATCH_PROGRESS_TASK_TYPE,
            project_id=analysis.project_id,
            total=min(len(entities), matcher.MAX_ENTITIES),
        )

    def _on_progress(done: int, total: int) -> None:
        """每处理完一个实体更新一次进度（**只写内存，不碰业务事务**）。"""
        if not progress_task_id:
            return
        title = entities[done - 1].name if 0 < done <= len(entities) else ""
        progress_store.update(
            progress_task_id,
            project_id=analysis.project_id,
            line=progress_store.ProgressLogLine(
                index=done,
                total=total,
                title=title,
                level=1,
                new_modules=0,
                new_functions=0,
                new_points=0,
            ),
        )

    try:
        run = matcher.run_match(
            provider=provider,
            entities=entities,
            candidates=candidates,
            system_prompt=template.system_prompt,
            user_prompt=template.user_prompt,
            progress_callback=_on_progress,
        )

        anchored = anchor_engine.anchor_by_key(session, candidates)
        chapter_text = {item.chapter_id: item.text for item in chapter_inputs}
        degraded_chapters: set[int] = set()
        # 19 期 T320（17-1 / 17-7）：扩散命中章的落点行只落在本文档版本的真实章节上
        # （快照边可能指向已删 / 断链的章节 id → 跳过该落点，降级不阻断、不撞外键）。
        valid_chapter_ids = set(
            session.scalars(
                select(DocumentChapter.id).where(
                    DocumentChapter.version_id == analysis.document_version_id
                )
            )
        )
        rows: list[IncrementalMatchResult] = []
        # **15.5 期 T254**：实体 → 原文上下文（按实体名索引）。
        # 实体名在 `extract_entities` 里**跨章去重**，所以它是唯一键。
        contexts = {entity.name: entity for entity in entities}
        # **15.5 期 T256.2**：待补全的新增类实体（**批量 1 次调用**）。
        # **15.6 期 T268.1（F-1）**：改用 `complete_details`——
        # 同一次调用顺带返回归属模块（`module_name`），**不增加调用次数**。
        semantic_items, semantic_index = _semantic_items(entities, run.outcomes)
        # 17 期 T290（17-15）：基线已有模块名清单（供补全 Prompt 优先复用）+
        # 整份文档全文（供模块名原文校验；不能只看所选章节，模块名可能来自未选中章节）
        existing_module_names = _active_baseline_module_names(
            session, project_id=analysis.project_id
        )
        document_text = _document_full_text(
            session, version_id=analysis.document_version_id
        )
        # **15.6 期 T269（G-2）**：语义补全的 Prompt **从模板表读**——
        # 管理员改了库里的正文 → **改表即生效**（AC-453，**不发版**）。
        #
        # **模板缺失 / 停用 → 回落模块常量 + warning，不抛**（降级不拖垮整轮）。
        semantic_prompt = match_semantic.load_semantic_template(session)
        semantic_details = match_semantic.complete_details(
            provider=provider,
            items=semantic_items,
            system_prompt=semantic_prompt,
            existing_module_names=existing_module_names,
        )
        # 实体名 → 模型给的模块名（**原文校验通过 / 基线已有模块名才进这个表**）。
        # 落草稿时按实体名回查（草稿是按结果行落的，行上带实体名）。
        semantic_modules: dict[str, str] = {}
        for entity_name, index in semantic_index.items():
            detail = semantic_details.get(index)
            if detail and detail["module_name"]:
                validated_name = match_semantic.validate_module_name(
                    detail["module_name"],
                    document_text=document_text,
                    existing_module_names=existing_module_names,
                )
                if validated_name:
                    semantic_modules[entity_name] = validated_name
        for outcome in run.outcomes:
            entity = contexts.get(outcome.entity_name)
            # 19 期 T320（17-1 / 17-7）：实体归属章（原文 / 证据 / 草稿溯源用）
            # 与结果行落点（传导链落点）分开。
            entity_chapter_id = (
                outcome.entity_chapter_id
                if outcome.entity_chapter_id is not None
                else outcome.root_chapter_id
            )
            # 直接命中根章的行始终落归属章；变更 / 受影响类再为每个扩散命中章
            # 各落一行（`root_chapter_id` = 命中章，链 / 逐跳取命中章的）。
            # 新增类不动扩散（影响等级恒 none），避免同一新增实体生成多份草稿。
            landing_ids = [entity_chapter_id]
            if outcome.category != "new":
                for hit_id in scope.hit_chapters_for_root(entity_chapter_id):
                    if hit_id == entity_chapter_id:
                        continue
                    if hit_id not in valid_chapter_ids:
                        # 断链降级：命中章在本版本查不到 → 不落该行（不阻断、不撞外键）
                        continue
                    landing_ids.append(hit_id)
            evidence = None
            if outcome.matched_target_id is not None:
                anchor = anchored.get(
                    (outcome.matched_target_type, outcome.matched_target_id)
                )
                if anchor is not None:
                    evidence = anchor_engine.build_diff_excerpt(
                        anchor,
                        chapter_text.get(entity_chapter_id),
                        text_limit=upstream_config.diff_text_limit,
                    )
                    if evidence.get("degraded"):
                        degraded_chapters.add(entity_chapter_id)
            # **15.6 期 T261 · D2**：`context_text` **所有类别都写**
            # （15.5 期 T254 的 P2-7「只有新增类写」被 D2 推翻）——
            # 详情抽屉③段要展示「需求侧原文」，`changed` / `affected` 行同样需要。
            #
            # **AI 两段对非新增类恒空**（`ai_description=''` / `ai_status='skipped'`）——
            # 语义补全只对新增类有意义（其余类别有基线侧正文可比对）。
            ai_description = ""
            ai_status = "skipped"
            if outcome.category == "new":
                index = semantic_index.get(outcome.entity_name)
                detail = semantic_details.get(index) if index is not None else None
                description = detail["description"] if detail else None
                if index is None:
                    # **没进补全清单**（普通中文功能名）→ 没尝试补 → `skipped`
                    ai_status = "skipped"
                    ai_description = ""
                elif description:
                    ai_status = "generated"
                    ai_description = description
                else:
                    # **尝试过但补不出来** → 固定兜底文案（spec §3.7 / D7）
                    ai_status = "unavailable"
                    ai_description = match_semantic.FALLBACK_DESCRIPTION
            context_text = _context_envelope(
                entity,
                ai_description=ai_description,
                ai_status=ai_status,
            )
            # **15.6 期 T261 · P0-2**：命中行在 `raw_context` **块内**的行号
            # （定位不到 = `0` → 前端不高亮）。
            hit_line_index = entity.hit_line_index if entity is not None else 0
            for landing_id in landing_ids:
                # **15.6 期 T261 · P0-3**：逐跳置信度（与 `graph_path` **逐位对齐**）。
                # 无扩散（含直接命中根章）→ `None`（**不是 `[]`**——空数组会被当成
                # 「有扩散但 0 跳」）。
                chain = scope.path_for(landing_id)
                hops = scope.hops_for(landing_id)
                rows.append(
                    IncrementalMatchResult(
                        analysis_id=analysis.id,
                        root_chapter_id=landing_id,
                        entity_type=outcome.entity_type,
                        entity_name=outcome.entity_name,
                        matched_target_type=outcome.matched_target_type,
                        matched_target_id=outcome.matched_target_id,
                        category=outcome.category,
                        impact_level=outcome.impact_level,
                        confidence=outcome.confidence,
                        reasons=list(outcome.reasons),
                        diff_excerpt=(
                            json.dumps(evidence, ensure_ascii=False)
                            if evidence is not None
                            else None
                        ),
                        graph_path=list(chain) if chain else None,
                        # **逐跳明细**：`confidence` 是 Decimal → JSON 序列化成数字
                        hop_confidence=(
                            [
                                {
                                    "chapter_id": item["chapter_id"],
                                    "confidence": float(item["confidence"]),
                                    "direction": item["direction"],
                                }
                                for item in hops
                            ]
                            if hops
                            else None
                        ),
                        # **块内命中行号**（P0-2）：定位不到（`0`）→ 落 `NULL`
                        hit_line_index=hit_line_index or None,
                        guard_note=outcome.guard_note,
                        # 15 期 T246：模型的「目标模块名」随结果行落库，
                        # 草稿从它取值（为空 = 交给用户填）。
                        target_module_name=outcome.target_module_name,
                        # **15.6 期 T261 · D2**：**所有类别都写** `context_text`
                        # （AI 两段仅新增类有值）。
                        context_text=context_text,
                        status="active",
                    )
                )

        # 重跑：先归档上一批（**UPDATE，不 DELETE**），再写本批
        session.execute(
            update(IncrementalMatchResult)
            .where(
                IncrementalMatchResult.analysis_id == analysis.id,
                IncrementalMatchResult.status == "active",
            )
            .values(status="archived")
        )
        if rows:
            session.add_all(rows)
            session.flush()
            # T237：新增类结果同事务落草稿（Tab ② 的数据来源）
            # **15.6 期 T268.1（F-1）**：把模型顺带给的**模块名**一并传下去
            #（`module_name` 优先于匹配侧的 `target_module_name`）。
            materialize_new_drafts(
                session, analysis=analysis, semantic_modules=semantic_modules
            )

        stats = dict(analysis.stats or {})
        stats.update(run.stats)
        stats["match_upstream_truncated"] = scope.upstream_truncated
        stats["match_graph_snapshot_missing"] = scope.graph_snapshot_missing
        stats["match_scope_chapter_count"] = len(scope.scope_chapter_ids)
        # 降级计数的口径是**章节数**（不是实体数）
        stats["match_diff_degraded_count"] = len(degraded_chapters)
        # **15.5 期 T254**：清洗命中按**规则码**分组（只进 JSON，不改表）。
        stats["match_cleaned_count"] = dict(cleaned_counts)
        analysis.stats = stats
        session.flush()

        # **15.5 期 T256.1 · P0-3 修正**：留痕在**这里**写——
        # 在「匹配 + 语义补全」**全部完成之后**，写**一条**。
        #
        # **为什么不在 `run_match` 里写**：语义补全（T256.2）发生在
        # `run_match` **返回之后**，留痕若在 `run_match` 里写，
        # 那次补全调用就**进不了 `call_count`**。
        # 「跑前记基线、跑完相减」的差值天然含「匹配 N 次 + 补全 1 次」。
        #
        # **只 add + flush**，事务边界归调用方（与既有留痕口径一致）。
        run_log.record_run(
            session,
            task_type=matcher.MATCH_RUN_LOG_TASK_TYPE,
            provider=provider,
            calls=max(0, run_log.call_count(provider) - calls_before),
            started_at=started_at,
            status="succeeded",
            project_id=analysis.project_id,
            analysis_id=analysis.id,
            template_id=template.id,
            template_version=template.version_no,
        )
    except AppError as exc:
        _finish_match_progress(
            progress_task_id,
            project_id=analysis.project_id,
            status=progress_store.STATUS_FAILED,
            error_code=exc.code,
            error_message=exc.message,
        )
        raise
    except Exception as exc:  # noqa: BLE001 - 非业务异常也要落成终态
        _finish_match_progress(
            progress_task_id,
            project_id=analysis.project_id,
            status=progress_store.STATUS_FAILED,
            error_code="LLM_CALL_FAILED",
            error_message=f"匹配执行失败：{exc}",
        )
        raise

    if finish_progress_on_success:
        _finish_match_progress(
            progress_task_id,
            project_id=analysis.project_id,
            status=progress_store.STATUS_SUCCEEDED,
        )
    return MatchRunSummary(
        analysis_id=analysis.id,
        result_count=len(rows),
        discarded_count=len(run.discarded),
        stats=stats,
    )


def prepare_scope_run(
    session: Session,
    *,
    project_id: int,
    actor: User,
    analysis_id: int,
    chapter_ids: list[int] | None = None,
    baseline_revision_id: int | None = None,
) -> IncrementalAnalysis:
    """`POST /scope-run` 的**请求内校验**（返回后线程再跑匹配）。

    校验顺序与建记录一致：项目 404 → 归档 409 → 角色 403 → 章节 404/400。
    `baseline_revision_id` 可省略；给了且与分析记录不一致 → 400（基线口径
    不能被一次请求悄悄改掉）。

    **15.5 期 T248 · D6 状态机**：校验通过后把 `status` 置 **`running`**。

    **为什么在请求线程里置**（而不是后台线程）：后台线程用独立连接，
    它看到的是**请求事务提交之后**的状态。请求线程里置 `running` 并由
    路由层 `commit()`，前端在 `scope-run` 返回 200 时就能在**另一条连接**
    上读到 `running`（AC-405）——这正是「这一轮真的开跑了」的可信信号。

    **注意**：这里只 `flush`，**由调用方 commit**（路由层在起线程前提交）。
    """
    _ensure_writable_project(session, project_id)
    _ensure_admin(session, project_id=project_id, actor=actor)
    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    if (
        baseline_revision_id is not None
        and baseline_revision_id != analysis.baseline_revision_id
    ):
        raise BaselineRevisionRequired(
            "请求的基线快照与本次分析记录不一致，请重新发起分析"
        )

    if chapter_ids is not None:
        chapters = _load_match_chapters(
            session, project_id=project_id, chapter_ids=chapter_ids
        )
        analysis.root_chapter_ids = [chapter.id for chapter in chapters]

    # **置 `running`**：这一轮真的开跑了。清掉上一轮的失败信息——
    # 否则重跑成功后批次列表里还挂着旧的 `error_message`。
    analysis.status = "running"
    analysis.error_code = None
    analysis.error_message = None
    analysis.started_at = _now()
    analysis.finished_at = None
    session.flush()
    return analysis


def run_scope_match_async(
    *,
    project_id: int,
    analysis_id: int,
    provider: LLMProvider,
    progress_task_id: str | None,
) -> threading.Thread:
    """启动后台线程跑匹配，**立即返回**（不等匹配完成）。

    **三个硬要求**（plan §2.6）：① 自己开 session（`session_scope`），
    不复用请求 session（响应返回后它就被 close 了）；② 独立事务，
    失败整批回滚；③ 进度只写 `progress.py`（进程内存）。

    `provider` 由**请求线程**取好传进来：后台线程再调 `get_provider` 会另开
    一条连接查配置，测试里还可能绕过 `dependency_overrides` 打到真实接口。

    **15.5 期 T248 · D6 状态机**：后台线程在**事务提交之后**把运行终态
    写进库（`succeeded` / `failed`）。

    **为什么终态写在事务外**：
    - `failed` 若在 `execute_match_run` 的事务里写，异常回滚会**把 failed
      本身也回滚掉**（记录永远停在 `running`）；
    - `succeeded` 若在事务里写，前端一看到终态就来拉结果，读到的却是
      **还没提交的旧数据**（用户只能手动 F5）——15 期已在进度终态上踩过。

    **`failed` 时的结果行数 = 0**：整批回滚语义不变（`execute_match_run`
    只 flush 不 commit，异常向上抛 → 外层回滚）。
    """

    def _job() -> None:
        try:
            with session_scope() as session:
                analysis = load_analysis(
                    session, project_id=project_id, analysis_id=analysis_id
                )
                # **`finish_progress_on_success=False`**：终态**不在这里**写——
                # 它必须在 `session_scope` **提交成功之后**才写，
                # 否则前端一看到「succeeded」就来拉结果，读到的却是
                # **还没提交的旧数据**（用户只能手动按 F5）。
                execute_match_run(
                    session,
                    analysis=analysis,
                    provider=provider,
                    progress_task_id=progress_task_id,
                    finish_progress_on_success=False,
                )
            # 到这里 = **事务已提交** → 结果真的可读了 → 才写成功终态。
            _finish_match_progress(
                progress_task_id,
                project_id=project_id,
                status=progress_store.STATUS_SUCCEEDED,
            )
            _write_match_terminal_status(
                project_id=project_id,
                analysis_id=analysis_id,
                status="succeeded",
            )
        except AppError as exc:
            # 业务异常：保留它的错误码与文案（前端要能说清「为什么失败」）。
            logger.exception(
                "匹配后台任务失败：project_id=%s analysis_id=%s",
                project_id,
                analysis_id,
            )
            _write_match_terminal_status(
                project_id=project_id,
                analysis_id=analysis_id,
                status="failed",
                error_code=exc.code,
                error_message=exc.message,
            )
        except Exception as exc:  # noqa: BLE001 - 后台线程不能把异常抛给解释器
            logger.exception(
                "匹配后台任务失败：project_id=%s analysis_id=%s",
                project_id,
                analysis_id,
            )
            _write_match_terminal_status(
                project_id=project_id,
                analysis_id=analysis_id,
                status="failed",
                error_code="LLM_CALL_FAILED",
                error_message=f"匹配执行失败：{exc}"[:200],
            )

    thread = threading.Thread(
        target=_job, daemon=True, name=f"match-{analysis_id}"
    )
    thread.start()
    return thread

# ------------------------------------------------------------ 新链路·固化（15 期 T237）

# 【应用变更】只接受两类标签（与 `baseline_labels` 的产出段口径一致）
_MATCH_APPLY_LABEL_TYPES = ("changed", "affected")

# 主表（Tab ①）只放这两类（AC-394）：新增类走 Tab ② 的草稿通道——
# 【应用变更】只接受 changed / affected，新增类混在主表里会被误当成「已生效」。
_MATCH_MAIN_TABLE_CATEGORIES = ("changed", "affected")


def ensure_match_member_writable(
    session: Session, *, project_id: int, actor: User
) -> None:
    """【应用变更】的权限：**成员可写；访客 403**（spec §5.1）。

    与建记录 / `scope-run`（限管理员）不同——固化是「成员确认变更」，
    不是发起分析。非成员仍是 `NOT_PROJECT_MEMBER`（先判成员、再判访客，
    顺序反了会泄露「这项目有访客角色」）。
    """
    permissions.ensure_project(session, project_id)
    if actor.global_role == SYSTEM_ADMIN:
        return
    member = session.get(ProjectMember, (project_id, actor.id))
    if member is None:
        raise NotProjectMember("不是该项目成员")
    if member.role == "guest":
        raise GuestNotAllowed("访客不能固化匹配结果")


@dataclass
class MatchApplyOutcome:
    """【应用变更】结果（T303a）。

    保留 `reviewed_count` / `skipped_missing` 与 `__iter__`，兼容既有
    二元组解包；T303c 契约层直接消费 4 个 `writeback_*` 顶层字段。

    T307：新增 `writeback_truncated_fields`（被 500 截断的字段名）。
    T310a：新增 `writeback_provenance_count`（本次写入的 provenance 行数）与
    `writeback_source_analysis_id`（有写入时的来源分析批次 id，否则 None）。
    **内部字段**——API 暴露在 T310b，本任务不动响应 schema。
    """

    reviewed_count: int = 0
    skipped_missing: int = 0
    writeback_written_fields: list[str] = field(default_factory=list)
    writeback_conflicts: list[dict] = field(default_factory=list)
    writeback_needs_confirm: list[dict] = field(default_factory=list)
    writeback_model_call_count: int = 0
    writeback_truncated_fields: list[str] = field(default_factory=list)
    writeback_provenance_count: int = 0
    writeback_source_analysis_id: int | None = None
    revision_id: int | None = None

    def __iter__(self):
        yield self.reviewed_count
        yield self.skipped_missing


def _appended_writeback_fragment(existing: str | None, final: str) -> str:
    """从「写入前 / 写入后」反推**本次实际追加的片段**（T310a · AC-524 / R47）。

    T307 起四字段都是「保留原值 + 追加」（`plan_writeback_field` /
    `_clip_keep_original`），所以 `final` 形如 ``原值 + 分隔 + 追加片段``：
    去掉原值前缀即得追加片段（截断后的实际写入内容）。
    """
    existing_text = existing or ""
    if not existing_text:
        return final
    if not final.startswith(existing_text):
        # 存量是纯空白（被归一化视为无原值）→ 整段都是本次新写入
        return final
    remainder = final[len(existing_text):]
    if remainder.startswith("\n"):
        remainder = remainder[1:]
    return remainder


def apply_match_results(
    session: Session,
    *,
    project_id: int,
    analysis: IncrementalAnalysis,
    actor: User,
    items: list[dict],
    provider=None,
    confirm: bool = False,
    confirm_fields: list[str] | None = None,
) -> MatchApplyOutcome:
    """【应用变更】：把勾选的匹配行写成基线标签 + 字段级回写（AC-516）。

    写标签复用 `impact.review_entities`（= `resolve_revision` +
    `write_labels` + 审计），不直接 INSERT `baseline_labels`。

    T303a 新增：传入 `provider` 时对有效目标做**1 次聚合抽取**（B1=C），
    只写四字段白名单 `constraints/expected_results/function_desc/api_info`；
    归一化比较相同去重、不同 409 整批不写；`confirm=true` 后
    **四字段统一「保留原值 + 换行追加 + 逐行去重」**（T307 起 `function_desc`
    不再整段覆盖，500 截断保原值优先）；有实际回写时用
    `force_new=True` 新建 submitted revision，回写 + 标签 + 新 revision
    同一事务，双审计并存（`baseline.*.update` + `incremental.match.writeback`）。

    `provider=None` 保持旧路径（只写标签），供既有调用方兼容；T303c 路由
    接入 provider 后走完整回写链路。
    """
    if not items:
        raise InvalidImpactReview("请至少勾选一条匹配结果")

    rows = session.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id,
            IncrementalMatchResult.status == "active",
        )
    ).all()
    by_target = {
        (row.matched_target_type, row.matched_target_id): row
        for row in rows
        if row.matched_target_type is not None and row.matched_target_id is not None
    }

    cleaned: list[dict] = []
    for item in items:
        label_type = str(item.get("label_type") or "")
        if label_type not in _MATCH_APPLY_LABEL_TYPES:
            raise InvalidImpactReview(
                f"标签只能是 {'/'.join(_MATCH_APPLY_LABEL_TYPES)}，收到「{label_type}」"
            )
        key = (str(item.get("target_type") or ""), int(item.get("target_id") or 0))
        row = by_target.get(key)
        if row is None:
            raise InvalidImpactReview("该目标不在本次匹配结果中")
        if row.category != label_type:
            raise InvalidImpactReview(
                "标签类型与匹配类别不一致（变更 → changed / 受影响 → affected）"
            )
        cleaned.append(
            {"target_type": key[0], "target_id": key[1], "label_type": label_type}
        )

    if provider is None:
        reviewed, skipped = impact_engine.review_entities(
            session,
            project_id=project_id,
            analysis=analysis,
            actor=actor,
            items=cleaned,
        )
        return MatchApplyOutcome(reviewed_count=reviewed, skipped_missing=skipped)

    keys = [(item["target_type"], item["target_id"]) for item in cleaned]
    targets = apply_engine.load_active_targets(
        session, project_id=project_id, keys=keys
    )

    inputs: list[dict] = []
    for item in cleaned:
        key = (item["target_type"], item["target_id"])
        target = targets.get(key)
        if target is None:
            continue
        row = by_target[key]
        diff_added, diff_removed = apply_engine.extract_diff_added_removed(
            row.diff_excerpt
        )
        inputs.append(
            {
                "target_type": key[0],
                "target_id": key[1],
                "entity_name": row.entity_name,
                "raw_context": apply_engine.extract_raw_context(row.context_text),
                "diff_added": diff_added,
                "diff_removed": diff_removed,
                "current_fields": {
                    field_name: (getattr(target, field_name) or "")
                    for field_name in apply_engine.WRITEBACK_FIELDS
                },
            }
        )

    if not inputs:
        reviewed, skipped = impact_engine.review_entities(
            session,
            project_id=project_id,
            analysis=analysis,
            actor=actor,
            items=cleaned,
        )
        return MatchApplyOutcome(reviewed_count=reviewed, skipped_missing=skipped)

    extracted = apply_engine.extract_writeback_fields(provider, inputs=inputs)
    model_call_count = 1

    # ★ T306：语义校验**必须在比较（plan_writeback）之前**——
    #   结构不合法的值若先进比较，会被误报成「内容冲突」（AC-522）。
    #   校验不过 → 整批不写（不写字段 / 不写标签 / 不建 revision）：
    #   本函数在此之前**没有任何写操作**，直接抛错即可保证零写入。
    mismatches = apply_engine.find_writeback_field_mismatches(extracted)
    if mismatches:
        raise apply_engine.MatchWritebackFieldMismatch(
            "回写字段语义校验不通过，请检查抽取结果", detail=mismatches
        )

    planned, conflicts, truncated_fields = apply_engine.plan_writeback(
        targets,
        extracted,
        confirm=confirm,
        confirm_fields=confirm_fields,
    )
    # T307：`MATCH_WRITEBACK_CONFIRM_REQUIRED` 退役——四字段统一「保留原值 +
    # 追加」，没有「覆盖确认」语义，冲突一律走 `MATCH_WRITEBACK_CONFLICT`。
    if conflicts:
        raise apply_engine.MatchWritebackConflict(
            "回写内容与现有内容不同，请确认后重试", detail=conflicts
        )

    if not planned:
        revision = apply_engine.resolve_revision(
            session,
            project_id=project_id,
            actor=actor,
            analysis=analysis,
            force_new=False,
        )
        reviewed, skipped = impact_engine.review_entities(
            session,
            project_id=project_id,
            analysis=analysis,
            actor=actor,
            items=cleaned,
            revision=revision,
        )
        return MatchApplyOutcome(
            reviewed_count=reviewed,
            skipped_missing=skipped,
            writeback_model_call_count=model_call_count,
            writeback_truncated_fields=truncated_fields,
            revision_id=revision.id,
        )

    revision = apply_engine.resolve_revision(
        session,
        project_id=project_id,
        actor=actor,
        analysis=analysis,
        force_new=True,
    )

    written_fields: list[str] = []
    records: list[dict] = []
    provenance_count = 0
    for item in cleaned:
        key = (item["target_type"], item["target_id"])
        field_updates = planned.get(key)
        if not field_updates:
            continue
        target = targets[key]
        before = {
            field_name: getattr(target, field_name)
            for field_name in field_updates
        }
        if key[0] == "function":
            baseline_service._apply_function_fields(
                session,
                project_id=project_id,
                actor=actor,
                function=target,
                fields=field_updates,
                commit=False,
            )
        else:
            baseline_service._apply_feature_point_fields(
                session,
                project_id=project_id,
                actor=actor,
                point=target,
                fields=field_updates,
                commit=False,
            )
        after = {
            field_name: getattr(target, field_name)
            for field_name in field_updates
        }

        # ★ T310a：逐字段写 provenance（AC-524 / R47）——
        #   每字段每片段一行：**只写本次实际追加的片段（截断后）**，不写原有行、
        #   不写字段全量；只 INSERT，不改不删（R20）。
        for field_name, new_value in after.items():
            old_value = before.get(field_name)
            if new_value == old_value:
                continue
            fragment = _appended_writeback_fragment(old_value, new_value)
            if not fragment:
                continue
            baseline_service.record_field_provenance(
                session,
                project_id=project_id,
                target_type=key[0],
                target_id=key[1],
                field_name=field_name,
                content_fragment=fragment,
                source_document_id=analysis.document_id,
                source_document_version_id=analysis.document_version_id,
                source_analysis_id=analysis.id,
            )
            provenance_count += 1

        records.append(
            {
                "target_type": key[0],
                "target_id": key[1],
                "fields_before": before,
                "fields_after": after,
            }
        )
        for field_name in apply_engine.WRITEBACK_FIELDS:
            if field_name in field_updates and field_name not in written_fields:
                written_fields.append(field_name)

    reviewed, skipped = impact_engine.review_entities(
        session,
        project_id=project_id,
        analysis=analysis,
        actor=actor,
        items=cleaned,
        revision=revision,
    )
    write_audit(
        session,
        "incremental.match.writeback",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_analysis",
        target_id=analysis.id,
        before_data={
            "targets": [
                {
                    "target_type": record["target_type"],
                    "target_id": record["target_id"],
                    "fields": record["fields_before"],
                }
                for record in records
            ]
        },
        after_data={
            "analysis_id": analysis.id,
            "revision_id": revision.id,
            "model_call_count": model_call_count,
            "writeback_written_fields": written_fields,
            "targets": [
                {
                    "target_type": record["target_type"],
                    "target_id": record["target_id"],
                    "fields_before": record["fields_before"],
                    "fields_after": record["fields_after"],
                }
                for record in records
            ],
        },
    )
    return MatchApplyOutcome(
        reviewed_count=reviewed,
        skipped_missing=skipped,
        writeback_written_fields=written_fields,
        writeback_model_call_count=model_call_count,
        writeback_truncated_fields=truncated_fields,
        writeback_provenance_count=provenance_count,
        writeback_source_analysis_id=analysis.id if provenance_count else None,
        revision_id=revision.id,
    )


def revoke_match_result(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    result_id: int,
    actor: User,
) -> dict:
    """【撤销】一条匹配结果：标签失效 + 结果行归档（15.6 期 T265 · AC-433 ~ AC-438、AC-457）。

    **校验顺序（逐条钉住，顺序错了用户会收到指不到真因的错误码）**：

    1. 项目不存在 → 404；项目归档 → 409；
    2. 权限：**成员可写、访客 403**（复用 `ensure_match_member_writable`
       ——与【应用变更】口径一致，不是管理员专属）；
    3. 分析记录不存在 / 不属于本项目 → 404；
    4. 结果行不存在 / 不属于本分析 → 404；
    5. **类别前置校验**（评审修订 P1-5）：`category` 只允许
       `changed` / `affected`——主表只收这两类，新增类走 Tab ② 的草稿通道，
       **没有「受影响」映射可撤**。不前置校验的话会一路走到
       「查不到映射 → 404」，**文案误导用户**（以为映射丢了）；
    6. 查不到映射行 → 404（该行没有可撤销的「受影响」映射）。

    **③ 先归档结果行 → ④ 再 `clear_label`**（AC-457 · 顺序不可换）：
    `clear_label` 内部会 `session.commit()`，commit 的**就是调用方传进来的
    那个 session** → 归档排在它**之前**，两者进**同一个事务**，
    不存在「标签清了但行还 active」的中间态。
    归档排在它**之后**就落进下一个事务，中间态真实存在。

    **不改 `category`**（D6）：结果行是「模型当时判成什么」的历史事实，
    改成 `new` 等于篡改历史。撤销 = 「我不同意这个结论」→
    标签失效（`cleared`）+ 行归档（`archived`），**事实不变**。

    **映射行保留**（选项 i）：`incremental_labels` 行**不删**——
    与既有 `settle_round` / `clear_previous` 的口径完全一致（它们也只置标签、
    不删映射行）。「这一轮曾经产出过这条标签」由映射行回答，
    「标签是不是还生效」由 `baseline_labels.status` 回答。

    **审计**：写**独立 action** `incremental.match.revoke`（与「评审回写」
    `incremental.impact.review` 区分）。它在 `clear_label` 的 commit **之后**
    写（`after_data` 需要 `label.status`），因此**单独提交一次**。
    残余窗口：这一步失败时**业务状态仍完全正确**（标签已清 + 行已归档），
    **只丢留痕**。
    """
    permissions.ensure_writable_project(session, project_id, action="撤销匹配结果")
    ensure_match_member_writable(session, project_id=project_id, actor=actor)
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    row = session.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.id == result_id,
            IncrementalMatchResult.analysis_id == analysis_id,
        )
    )
    if row is None:
        raise IncrementalAnalysisNotFound("匹配结果不存在")

    # ⑤ 类别前置校验（评审修订 P1-5）——**必须排在查映射之前**
    if row.category not in _MATCH_MAIN_TABLE_CATEGORIES:
        raise IncrementalAnalysisNotFound(
            "该行是新增类（new），不在主表，无可撤销的『受影响』映射"
        )

    # ⑥ 查映射行：**只撤与该行 category 一致的标签**
    #    （`label_type` 与 `row.category` 相同 → 变更撤变更、受影响撤受影响）
    mapping = session.scalar(
        select(IncrementalLabel).where(
            IncrementalLabel.analysis_id == analysis_id,
            IncrementalLabel.target_type == row.matched_target_type,
            IncrementalLabel.target_id == row.matched_target_id,
            IncrementalLabel.label_type == row.category,
        )
    )
    if mapping is None:
        raise IncrementalAnalysisNotFound("该行没有可撤销的「受影响」映射")

    # ③ **先归档结果行**（不改 category，D6）
    #    ——**必须排在 ④ 之前**：④ 内部的 commit 会把两者一起提交，
    #    消除「标签清了但行还 active」的中间态（AC-457）。
    before = {
        "category": row.category,
        "matched_target_type": row.matched_target_type,
        "matched_target_id": row.matched_target_id,
        "confidence": float(row.confidence) if row.confidence is not None else None,
        "reasons": list(row.reasons or []),
        "guard_note": row.guard_note,
    }
    row.status = "archived"
    session.flush()

    # ④ 走既有 `clear_label`（D5：`misjudged`）
    #    权限已在 ① 判过（成员可写），传 `skip_permission_check=True`
    #    绕过 `_ensure_admin`——**其余逻辑逐字复用**（状态机 / 原因校验 /
    #    依赖测试点标记 / `baseline.label.clear` 审计）。
    label = baseline_service.clear_label(
        session,
        project_id=project_id,
        label_id=mapping.baseline_label_id,
        actor=actor,
        clear_reason="misjudged",
        clear_note=None,
        skip_permission_check=True,
    )

    # ⑤ 独立审计（**在 clear_label 的 commit 之后** → 需要再提交一次）
    write_audit(
        session,
        "incremental.match.revoke",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_match_result",
        target_id=row.id,
        before_data=before,
        after_data={"label_status": label.status, "result_status": row.status},
        reason="misjudged",
    )
    session.flush()
    session.commit()
    return {"revoked": True, "result_id": row.id, "label_id": label.id}


# ------------------------------------------------------------ 人工改判（17 期 T291）

# 改判目标只允许这两类基线实体（基线三层的「模块」不可作为改判目标）
_MATCH_OVERRIDE_TARGET_TYPES = ("function", "feature_point")
_MATCH_OVERRIDE_AUDIT_ACTION = "incremental.match.override"
_MATCH_OVERRIDE_REVERT_AUDIT_ACTION = "incremental.match.override.revert"


def _frozen_structure_ids(
    revision: BaselineRevision,
) -> tuple[set[int], set[int]] | None:
    """锚定基线版本的**冻结实体 id 集合**；结构不可用 → `None`。

    与 `_resolve_baseline_version` 同源：`structure_json` 只在审核通过时冻结。
    存量 revision / 未冻结结构 → 没有「版本内实体」可言 → 返回 `None`，
    调用方退化为**只校验同项目**（不阻断改判）。
    """
    if not revision.structure_json:
        return None
    try:
        structure = json.loads(revision.structure_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(structure, list):
        return None
    return _structure_entity_ids(structure)


def _override_target_entity(
    session: Session, *, target_type: str, target_id: int
) -> BaselineFunction | BaselineFeaturePoint | None:
    """按类型取基线实体（不存在的类型 → `None`）。"""
    if target_type == "function":
        return session.get(BaselineFunction, target_id)
    if target_type == "feature_point":
        return session.get(BaselineFeaturePoint, target_id)
    return None


def _override_target_payload(
    session: Session, *, target_type: str | None, target_id: int | None
) -> dict | None:
    """审计里的 `target`：`{"type","id","name"}`（**带可读名**；查不到名给 `None`）。"""
    if target_type is None or target_id is None:
        return None
    names = _names_for(session, [(target_type, int(target_id))])
    return {
        "type": target_type,
        "id": int(target_id),
        "name": names.get((target_type, int(target_id))),
    }


def _validate_override_target(
    session: Session,
    *,
    project_id: int,
    analysis: IncrementalAnalysis,
    target_type: str,
    target_id: int,
) -> BaselineFunction | BaselineFeaturePoint:
    """D10 校验：**同类型 + 同项目 + 同版本**（**不限候选清单内**）。

    跨项目 / 跨版本 → 400 `INVALID_MATCH_OVERRIDE`；不存在 / 已归档同样 400。
    「同版本」按 `analysis.baseline_revision_id` 的**冻结结构**判：revision 的
    `structure_json` 不可用（存量未冻结）→ 降级为只校验同项目。
    返回目标实体（供取名称与写审计用）。
    """
    if target_type not in _MATCH_OVERRIDE_TARGET_TYPES:
        raise InvalidMatchOverride(
            f"改判目标类型只能是 {'/'.join(_MATCH_OVERRIDE_TARGET_TYPES)}，收到「{target_type}」"
        )
    if int(target_id) <= 0:
        raise InvalidMatchOverride("改判目标不存在")
    entity = _override_target_entity(
        session, target_type=target_type, target_id=int(target_id)
    )
    if entity is None:
        raise InvalidMatchOverride("改判目标不存在")
    if entity.project_id != project_id:
        raise InvalidMatchOverride("改判目标必须属于同一项目的基线（跨项目不可改判）")
    if entity.status != "active":
        raise InvalidMatchOverride("改判目标已归档，不可作为改判目标")

    if analysis.baseline_revision_id is None:
        return entity
    revision = session.get(BaselineRevision, analysis.baseline_revision_id)
    if revision is None:
        return entity
    frozen = _frozen_structure_ids(revision)
    if frozen is None:
        return entity
    function_ids, point_ids = frozen
    scoped = function_ids if target_type == "function" else point_ids
    if int(target_id) not in scoped:
        raise InvalidMatchOverride(
            "改判目标不在本次分析锚定的基线版本内（跨版本不可改判）"
        )
    return entity


def override_match_result(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    result_id: int,
    target_type: str,
    target_id: int,
    note: str | None,
    actor: User,
) -> dict:
    """【人工改判】把一条匹配结果的指向改成人工指定的基线实体（17 期 T291）。

    校验顺序（与【撤销】同构——顺序错了用户会收到指不到真因的错误码）：

    1. 项目不存在 → 404 / 项目归档 → 409（`ensure_writable_project`）；
    2. 权限：**成员可写、访客 403**（复用 `ensure_match_member_writable`）；
    3. 分析记录不存在 / 不属于本项目 → 404；
    4. 结果行不存在 / 不属于本分析 → 404；
    5. 目标校验（D10）：类型错 / 不存在 / 跨项目 / 跨版本 / 已归档 → 400。

    **只改结论行**：`matched_target_type/id` → 新目标；原值写 `overridden_from`
    （JSON `{"type","id"}`，**只在首次改判时写**——连续改判两次原值不变）；
    `override_note` / `overridden_at` / `overridden_by` 一并落库。

    **不改什么**：`category` 不动（历史事实性，D6）；**已固化标签不动**（D8）；
    **不动 `revoke_match_result`**（撤销 = 标签失效 + 行归档，与改判严格区分）。

    **幂等**：已改判且目标没变 → 200 幂等成功，**不重写 `overridden_from`、
    不重复写审计**。

    **审计**：`incremental.match.override`，**与业务同一事务**
    （`write_audit` 只 add + flush；本函数末尾 commit 一次）。
    """
    permissions.ensure_writable_project(session, project_id, action="改判匹配结果")
    ensure_match_member_writable(session, project_id=project_id, actor=actor)
    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    row = session.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.id == result_id,
            IncrementalMatchResult.analysis_id == analysis_id,
        )
    )
    if row is None:
        raise IncrementalAnalysisNotFound("匹配结果不存在")

    target = _validate_override_target(
        session,
        project_id=project_id,
        analysis=analysis,
        target_type=target_type,
        target_id=target_id,
    )
    clean_note = (note or "").strip()[:500] or None
    already_overridden = row.overridden_at is not None
    same_target = (
        row.matched_target_type == target_type
        and row.matched_target_id == int(target_id)
    )
    if already_overridden and same_target:
        # 幂等成功：不改 overridden_from、不重复写审计
        return {
            "overridden": True,
            "result_id": row.id,
            "target_type": target_type,
            "target_id": int(target_id),
            "target_name": target.name,
        }

    before_target = _override_target_payload(
        session,
        target_type=row.matched_target_type,
        target_id=row.matched_target_id,
    )
    if not already_overridden:
        if row.matched_target_type is not None and row.matched_target_id is not None:
            row.overridden_from = json.dumps(
                {"type": row.matched_target_type, "id": int(row.matched_target_id)},
                ensure_ascii=False,
            )
        else:
            # 原本没有命中目标（如新增类）：原值为空，靠 `overridden_at` 区分
            # 「改判过」与「没改判过」
            row.overridden_from = None
    row.matched_target_type = target_type
    row.matched_target_id = int(target_id)
    row.override_note = clean_note
    row.overridden_at = _now()
    row.overridden_by = actor.id
    session.flush()

    write_audit(
        session,
        _MATCH_OVERRIDE_AUDIT_ACTION,
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_match_result",
        target_id=row.id,
        before_data={"target": before_target},
        after_data={
            "analysis_id": analysis.id,
            "target": {
                "type": target_type,
                "id": int(target_id),
                "name": target.name,
            },
            "note": clean_note,
            "guard_handled": True,
        },
        reason="manual_override",
    )
    session.commit()
    return {
        "overridden": True,
        "result_id": row.id,
        "target_type": target_type,
        "target_id": int(target_id),
        "target_name": target.name,
    }


def revert_match_override(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    result_id: int,
    actor: User,
) -> dict:
    """【撤销改判】还原 `matched_target_*` + 清空 4 个留痕列（17 期 T291 · AC-502）。

    校验顺序与【人工改判】一致（项目 → 权限 → 分析 → 结果行）；
    **无改判痕迹**（`overridden_at IS NULL`）→ **409 `MATCH_OVERRIDE_MISSING`**
    （不静默成功）；再撤一次同样 409（痕迹已被清空）。

    **只还原目标、不改标签**（与改判同口径，D8）；`category` 不动。
    审计 `incremental.match.override.revert`：`before_data` = 改判后的目标、
    `after_data` = 还原后的目标（**对称**）、`reason` = 「撤销人工改判」。
    """
    permissions.ensure_writable_project(session, project_id, action="撤销改判")
    ensure_match_member_writable(session, project_id=project_id, actor=actor)
    analysis = load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    row = session.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.id == result_id,
            IncrementalMatchResult.analysis_id == analysis_id,
        )
    )
    if row is None:
        raise IncrementalAnalysisNotFound("匹配结果不存在")
    if row.overridden_at is None:
        raise MatchOverrideMissing("该行没有改判痕迹，无法撤销改判")

    before_target = _override_target_payload(
        session,
        target_type=row.matched_target_type,
        target_id=row.matched_target_id,
    )

    restored_type: str | None = None
    restored_id: int | None = None
    if row.overridden_from:
        try:
            parsed = json.loads(row.overridden_from)
        except (TypeError, ValueError):
            parsed = None
        if isinstance(parsed, dict) and parsed.get("type") and parsed.get("id"):
            restored_type = str(parsed["type"])
            restored_id = int(parsed["id"])

    cleared_note = row.override_note
    row.matched_target_type = restored_type
    row.matched_target_id = restored_id
    row.overridden_from = None
    row.override_note = None
    row.overridden_at = None
    row.overridden_by = None
    session.flush()

    restored_payload = _override_target_payload(
        session, target_type=restored_type, target_id=restored_id
    )
    write_audit(
        session,
        _MATCH_OVERRIDE_REVERT_AUDIT_ACTION,
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="incremental_match_result",
        target_id=row.id,
        before_data={"target": before_target},
        after_data={
            "analysis_id": analysis.id,
            "target": restored_payload,
            "note": cleared_note,
        },
        reason="撤销人工改判",
    )
    session.commit()
    return {
        "reverted": True,
        "result_id": row.id,
        "target_type": restored_type,
        "target_id": restored_id,
        "target_name": (
            restored_payload["name"] if restored_payload is not None else None
        ),
    }


def _draft_description(row: IncrementalMatchResult) -> str | None:
    """草稿的**初始描述** = 语义补全结果（没有就留空）。

    **取值口径**（spec §3.7 / plan §2.7）：
    - `ai_status='generated'` → 用 `ai_description`（模型补出来的那句人话）；
    - `ai_status='unavailable'` → 用**固定兜底文案**（spec §3.7）；
    - `ai_status='skipped'` / 信封缺失 / 解析失败 → **留空**
      （`None`，不是空串——`create_draft` 收到 `None` 才是真「没填」）。

    **只在创建草稿时取一次**——用户编辑过之后以用户值为准。
    """
    fields = _match_context_fields(row)
    status = fields["ai_status"]
    if status == "unavailable":
        return match_semantic.FALLBACK_DESCRIPTION
    if status == "generated":
        return fields["ai_description"] or None
    return None


def materialize_new_drafts(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    semantic_modules: dict[str, str] | None = None,
) -> int:
    """把 `category='new'` 的匹配行落成草稿（Tab ② 的数据来源）。

    **何时调用**：`execute_match_run` 写完结果行之后**同事务**调用——
    「跑完分析」Tab ② 立刻有内容，不需要用户先点一次【应用变更】。

    溯源继承归属分析记录的 `document_id` / `document_version_id`
    （spec §3.8.5），章节取结果行的 `root_chapter_id`；
    已经是草稿的行（`draft_id` 非空）跳过。

    **15.6 期 T268.1（F-1）**：`semantic_modules` 是**实体名 → 模型给的模块名**
    （语义补全侧顺带返回的）。取值优先级：
    `module_name`（语义补全）> `target_module_name`（匹配侧）> `None`。
    """
    semantic_modules = semantic_modules or {}
    rows = session.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id,
            IncrementalMatchResult.status == "active",
            IncrementalMatchResult.category == "new",
            IncrementalMatchResult.draft_id.is_(None),
        )
    ).all()
    if not rows:
        return 0

    actor = session.get(User, analysis.created_by)
    created = 0
    for row in rows:
        chapter = session.get(DocumentChapter, row.root_chapter_id)
        # 15 期 T246：把模型给的「目标模块名」带进草稿。
        #
        # **为空是有意义的**：模型在基线里找不到对应模块时会**留空**，
        # 这时草稿的「所属模块」**空着交给用户填**——
        # 而不是硬凑一个不相干的旧模块。
        #
        # **15.6 期 T268.1（F-1）**：**语义补全侧**的 `module_name` **优先**；
        # 它为空才回落匹配侧的 `target_module_name`。
        module_name = (
            (semantic_modules.get(row.entity_name) or "").strip()
            or (row.target_module_name or "").strip()
            or None
        )
        # **15.5 期 T256.2**：草稿的 `description` 取**语义补全结果**。
        #
        # **只在创建时写初始值**（不是每次读都覆盖）——用户编辑过草稿后，
        # 以**用户值为准**（spec §10「草稿 description 覆盖用户编辑」的规避）。
        description = _draft_description(row)
        draft = drafts_service.create_draft(
            session,
            project_id=analysis.project_id,
            actor=actor,
            payload={
                "analysis_id": analysis.id,
                "document_id": analysis.document_id,
                "document_version_id": analysis.document_version_id,
                "source_chapter_id": row.root_chapter_id,
                "source_chapter_title": chapter.title if chapter else None,
                "entity_type": row.entity_type,
                "name": row.entity_name,
                "description": description,
                "parent_module_name": module_name,
                "label_type": "new",
                "confidence": row.confidence,
                "rationale": ("；".join(row.reasons or [])[:500] or None),
                "source": "first_pass",
            },
        )
        row.draft_id = draft.id
        # **15.5 期 T254 · D5**：草稿**回指结果行**（与 `row.draft_id` 互为反向指针）。
        #
        # **创建后直接赋值**，**不改 `drafts_service.create_draft`**：
        # 写路径（`app/baselines/new_drafts.py`）是本期红线 R4「零改动」，
        # 而 `payload` 目前也不认这个字段——加参数就得动那个文件。
        # 直接赋值与「加参数」等价（同一事务内 `flush`），且不碰写路径。
        draft.source_match_result_id = row.id
        # **15.6 期 T268.1（F-1）**：模块名的**来源标记**。
        #
        # **三态**（评审修订 P2-6）：`ai_suggested`（模型顺带返回了）/ `confirmed`
        # （用户采纳时确认）/ `None`（模型没给，交给用户填）。
        #
        # **只写 `ai_suggested` 的那一态**——`confirmed` 由 `adopt_draft` 写
        # （`new_drafts.py` 的 `adopt_draft` 里加一行）。
        # **不写 `user_typed`**：草稿行本就**没有模块名编辑能力**，
        # 「保存草稿时用户手输模块名」在当前架构里**没有落点**。
        if semantic_modules.get(row.entity_name):
            draft.module_name_source = "ai_suggested"
        created += 1
    session.flush()
    return created


# ------------------------------------------------- 新链路·读侧（15 期 T239）


def _match_result_item(
    session: Session,
    row: IncrementalMatchResult,
    *,
    chapter_titles: dict[int, str],
    target_names: dict[tuple[str, int], str],
) -> dict:
    """把一行匹配结果转成读侧字典。

    **章节标题与目标名都现查**（两次批量查，不是 N+1）：
    - 章节标题：结果行只存 `root_chapter_id`，标题要现查（章节改名不影响历史）；
    - 目标名：`matched_target_id` 是多态外键，名字要联表查；查不到就是 `None`
      （目标已被删除）——前端回退成 `功能 #id`。
    """
    reasons = list(row.reasons or [])
    confidence = float(row.confidence) if row.confidence is not None else 0.0
    target_key = (row.matched_target_type, row.matched_target_id)
    return {
        "id": row.id,
        "analysis_id": row.analysis_id,
        "root_chapter_id": row.root_chapter_id,
        "root_chapter_title": chapter_titles.get(row.root_chapter_id),
        "entity_type": row.entity_type,
        "entity_name": row.entity_name,
        "matched_target_type": row.matched_target_type,
        "matched_target_id": row.matched_target_id,
        "matched_target_name": (
            target_names.get(target_key)
            if row.matched_target_type is not None
            and row.matched_target_id is not None
            else None
        ),
        "category": row.category,
        "impact_level": row.impact_level,
        "confidence": confidence,
        "reasons": reasons,
        "diff_excerpt": row.diff_excerpt,
        "graph_path": list(row.graph_path) if row.graph_path else None,
        "guard_note": row.guard_note,
        # 低置信标记**由阈值现算**（阈值从 `matcher.LOW_CONFIDENCE_THRESHOLD` 取），
        # 不读 `guard_note` 的字符串——那是给人看的痕迹，不是数据。
        "low_confidence": confidence < float(matcher.LOW_CONFIDENCE_THRESHOLD),
        # 17 期 T291：人工改判标识（`overridden_at` 非空即有改判痕迹）。
        "overridden": row.overridden_at is not None,
        # 改判即视为护栏提示已处理（D5）——**存储值 `guard_note` 不动**（原码留库）
        "guard_handled": row.overridden_at is not None,
        "created_at": row.created_at,
    }


def _match_chapter_titles(
    session: Session, chapter_ids: set[int]
) -> dict[int, str]:
    """批量取章节标题（查不到的不给——前端回退成 `章节 #id`）。"""
    if not chapter_ids:
        return {}
    rows = session.execute(
        select(DocumentChapter.id, DocumentChapter.title).where(
            DocumentChapter.id.in_(chapter_ids)
        )
    ).all()
    return {int(chapter_id): str(title) for chapter_id, title in rows}


def list_match_results(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    category: str | None = None,
    impact_level: str | None = None,
    chapter_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """匹配结果列表（主表数据源）。

    **只收 `changed` / `affected`**（AC-394）：新增类走 Tab ② 的草稿通道。

    `category` 传 `new` 时返回**空列表**（不是报错）——主表没有新增类，
    前端筛选器不会给出 `new` 选项，但接口不该因此报错。
    """
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    query = select(IncrementalMatchResult).where(
        IncrementalMatchResult.analysis_id == analysis_id,
        IncrementalMatchResult.status == "active",
        IncrementalMatchResult.category.in_(_MATCH_MAIN_TABLE_CATEGORIES),
    )
    if category is not None:
        query = query.where(IncrementalMatchResult.category == category)
    if impact_level is not None:
        query = query.where(IncrementalMatchResult.impact_level == impact_level)
    if chapter_id is not None:
        query = query.where(IncrementalMatchResult.root_chapter_id == chapter_id)
    rows = session.scalars(query.order_by(IncrementalMatchResult.id)).all()

    chapter_titles = _match_chapter_titles(
        session, {row.root_chapter_id for row in rows}
    )
    target_names = _names_for(
        session,
        [
            (row.matched_target_type, row.matched_target_id)
            for row in rows
            if row.matched_target_type is not None
            and row.matched_target_id is not None
        ],
    )
    items = [
        _match_result_item(
            session,
            row,
            chapter_titles=chapter_titles,
            target_names=target_names,
        )
        for row in rows
    ]
    return _page(items, page, page_size)


def list_match_batches(
    session: Session,
    *,
    project_id: int,
    document_version_id: int | None = None,
    baseline_revision_id: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """**批次列表**（15.5 期 T248 · spec §5.1 · AC-408）。

    **一个批次 = 一次【开始分析】** = 一条 `incremental_analyses`
    （`template_id` = 匹配模板）。

    **两个查询参数都可选**（评审 P0-6）：`document_version_id` /
    `baseline_revision_id` 不传时**不做该维度过滤**，返回该项目
    **全部**匹配批次（新项目没有历史批次时也能拉到空列表，不报 404）。

    **只含匹配模板的批次**：旧链路的分析记录（第一遍模板）**不可见**——
    它们不是「精准比对」的批次。

    **`batch_no` 由后端编号**：按**同范围内** `analysis_id` **升序**
    （B1、B2…）。前端不自己算——编号口径必须唯一，前后端各算一次
    早晚对不上。

    **排序**：`analysis_id desc`（自增即创建顺序，比时间戳稳）。

    **`active_count`** = 该批次 `status='active'` 的结果行数（**含 `new`**），
    用一条 `GROUP BY` 聚合查，**不 N+1**。

    **15.5 期 T249**：范围与编号口径改为复用 `aggregate.list_batch_scope`
    / `aggregate.batch_no_map`——累加视图的「来源批次」列与这里的
    `batch_no` 必须指向同一个号（**同一个函数，不存在两套口径**）。
    """
    template = _load_match_template(session)
    scoped = aggregate.list_batch_scope(
        session,
        project_id=project_id,
        template_id=template.id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
    )
    # **倒序输出**（最新在前），编号仍是按 `analysis_id` 升序编的。
    rows = sorted(scoped, key=lambda row: row.id, reverse=True)
    batch_no_by_id = aggregate.batch_no_map(scoped)

    # **`active_count` 一条 SQL 聚合**（不 N+1）：按 `analysis_id` 分组计数。
    counts: dict[int, int] = {}
    if rows:
        grouped = session.execute(
            select(
                IncrementalMatchResult.analysis_id,
                func.count(IncrementalMatchResult.id),
            )
            .where(
                IncrementalMatchResult.analysis_id.in_([row.id for row in rows]),
                IncrementalMatchResult.status == "active",
            )
            .group_by(IncrementalMatchResult.analysis_id)
        ).all()
        counts = {int(analysis_id): int(total) for analysis_id, total in grouped}

    items = [
        {
            "analysis_id": row.id,
            "batch_no": batch_no_by_id[row.id],
            "created_at": row.created_at,
            "finished_at": row.finished_at,
            "status": row.status,
            "root_chapter_ids": list(row.root_chapter_ids or []),
            "root_count": len(row.root_chapter_ids or []),
            "active_count": counts.get(row.id, 0),
            "error_code": row.error_code,
            "error_message": row.error_message,
        }
        for row in rows
    ]
    return _page(items, page, page_size)


def get_match_result(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    result_id: int,
) -> dict:
    """单条匹配结果详情（详情抽屉数据源）。

    **只读**：不写任何表。找不到 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`（既有码）。
    """
    analysis = load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )
    row = session.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.id == result_id,
            IncrementalMatchResult.analysis_id == analysis_id,
        )
    )
    if row is None:
        raise IncrementalAnalysisNotFound("匹配结果不存在")

    chapter_titles = _match_chapter_titles(session, {row.root_chapter_id})
    target_names = _names_for(
        session,
        [
            (row.matched_target_type, row.matched_target_id)
        ]
        if row.matched_target_type is not None and row.matched_target_id is not None
        else [],
    )
    item = _match_result_item(
        session, row, chapter_titles=chapter_titles, target_names=target_names
    )

    revision = session.get(BaselineRevision, analysis.baseline_revision_id)
    document = session.get(Document, analysis.document_id)
    version = session.get(DocumentVersion, analysis.document_version_id)
    # **15.6 期 T262**：逐跳置信度 + 阈值（**后端下发**，前端不硬编码）。
    hop_confidence = list(row.hop_confidence) if row.hop_confidence else None
    item.update(
        {
            "baseline_revision_id": analysis.baseline_revision_id,
            "baseline_revision_version": _format_revision(
                revision.version_no if revision else None
            ),
            "document_name": document.name if document else None,
            "document_version_no": version.version_no if version else None,
            **_match_context_fields(row),
            # **候选清单**（按 `analysis_id` 查，R16；查不到 → `[]`）
            "candidate_snapshot": _match_candidate_snapshot(
                session, analysis.id
            ),
            # **块内命中行号**（P0-2；定位不到 → `None`）
            "hit_line_index": row.hit_line_index,
            # **逐跳置信度**（与 `graph_path` 逐位对应；无扩散 → `None`）
            "hop_confidence": hop_confidence,
            # **该行方向的闸② 实际值**（D3b）
            "path_confidence_threshold": _path_confidence_threshold(
                session, hop_confidence
            ),
        }
    )
    return item


def _match_context_fields(row: IncrementalMatchResult) -> dict:
    """从 `context_text` 信封里解出详情抽屉要的几段（**读侧容错**）。

    **JSON 解析失败 → 整段当 `raw_context`、`ai_description` 为空**，
    **绝不 500**（spec §3.7「读侧容错」· AC-424 后半）。

    存量行 `context_text IS NULL` → 三段全空
    （前端据此显示「无上下文（15.5 之前的结果）」）。

    **`context_lines`（15.6 期 T262 · P0-1）**：从信封里解出原文窗口范围
    （`{start, end}`）——**此前根本没返回**。坏信封 / 字段缺失 → `None`
    （不是 `{"start": 0, "end": 0}`——那会被前端当成「有一段空的原文」）。
    """
    empty = {
        "raw_context": "",
        "ai_description": "",
        "ai_status": "skipped",
        "context_lines": None,
    }
    if not row.context_text:
        return empty
    try:
        payload = json.loads(row.context_text)
    except (ValueError, TypeError):
        # 坏信封：原文整段透出（用户至少能看到内容），AI 段留空。
        return {
            "raw_context": row.context_text,
            "ai_description": "",
            "ai_status": "skipped",
            "context_lines": None,
        }
    if not isinstance(payload, dict):
        return {
            "raw_context": row.context_text,
            "ai_description": "",
            "ai_status": "skipped",
            "context_lines": None,
        }
    return {
        "raw_context": str(payload.get("raw_context") or ""),
        "ai_description": str(payload.get("ai_description") or ""),
        "ai_status": str(payload.get("ai_status") or "skipped"),
        "context_lines": _context_lines_of(payload),
    }


def _context_lines_of(payload: dict) -> dict | None:
    """从信封里取 `context_lines`（`{start, end}`）；**取不到给 `None`**。

    **必须是合法范围**：`start` / `end` 缺一、或不是整数 → `None`
    （前端会拿它显示「这段原文在原章节的哪几行」）。
    """
    raw = payload.get("context_lines")
    if not isinstance(raw, dict):
        return None
    start = raw.get("start")
    end = raw.get("end")
    if not isinstance(start, int) or not isinstance(end, int):
        return None
    return {"start": start, "end": end}


def _match_candidate_snapshot(
    session: Session, analysis_id: int
) -> list[dict]:
    """本轮的**候选清单**（按 `analysis_id` 查，**不是按行查**，R16）。

    一轮 100 个实体共用同一份清单 → **一次查询**（不 N+1）。
    查不到（存量批次 / 降级）→ **`[]`**（前端显示「本批无候选清单存档」，
    **不 500**）。
    """
    payload = session.scalar(
        select(IncrementalMatchCandidate.payload).where(
            IncrementalMatchCandidate.analysis_id == analysis_id
        )
    )
    if not payload:
        return []
    try:
        items = json.loads(payload)
    except (ValueError, TypeError):
        return []
    return items if isinstance(items, list) else []


def _path_confidence_threshold(
    session: Session, hop_confidence: list[dict] | None
) -> float | None:
    """该行**方向**的闸② 实际生效值（D3b，**由后端下发**）。

    - **下游**：`load_diffusion_config(session).min_path_confidence`
      （**默认 `None`** → 前端一律不标红）；
    - **上游**：`load_upstream_config(session).min_path_confidence`
      （**固定 `0.50`**）。

    **方向从 `hop_confidence[i].direction` 取**（落库时已记进逐跳数组）。

    **没有逐跳数据 → `None`**（没扩散就没有「路径置信度」可判）。
    """
    if not hop_confidence:
        return None
    directions = {
        str(item.get("direction") or "")
        for item in hop_confidence
        if isinstance(item, dict)
    }
    if "upstream" in directions:
        upstream = match_config.load_upstream_config(session)
        return float(upstream.min_path_confidence)
    if "downstream" in directions:
        base = diffusion_config.load_diffusion_config(session)
        if base.min_path_confidence is None:
            return None
        return float(base.min_path_confidence)
    return None


def _match_stats(
    session: Session, analysis: IncrementalAnalysis, scope: "match_scope.ScopeExpansion"
) -> dict:
    """新链路的统计（统计条 + 顶部提示条的数据源）。

    **数字全部来自后端**（spec §3.2）：前端不自己算。
    计数直接查 `incremental_match_results`（active 行），不读 `stats`——
    `stats` 里的 `match_*` 键是执行时快照，重跑后可能与表里的实际行数不一致。

    **扩散相关的三个数取自 `scope`（现场算的那一份），不是执行时的快照**：
    章节树徽标也是现场算的，两边必须一致——否则用户会看到「没有徽标」
    却配着「图快照缺失 = 是」这种自相矛盾的提示条。
    """
    rows = session.execute(
        select(
            IncrementalMatchResult.category,
            IncrementalMatchResult.impact_level,
            IncrementalMatchResult.confidence,
        ).where(
            IncrementalMatchResult.analysis_id == analysis.id,
            IncrementalMatchResult.status == "active",
        )
    ).all()
    stats = analysis.stats or {}
    threshold = float(matcher.LOW_CONFIDENCE_THRESHOLD)
    low_confidence = sum(
        1
        for _category, _level, confidence in rows
        if confidence is not None and float(confidence) < threshold
    )
    return {
        "analysis_id": analysis.id,
        "root_count": len(analysis.root_chapter_ids or []),
        "scope_count": len(scope.scope_chapter_ids),
        "entity_count": len(rows),
        "new_count": sum(1 for category, _l, _c in rows if category == "new"),
        "changed_count": sum(1 for category, _l, _c in rows if category == "changed"),
        "affected_count": sum(
            1 for category, _l, _c in rows if category == "affected"
        ),
        "low_confidence_count": low_confidence,
        "discarded_count": int(stats.get("match_discarded_count") or 0),
        "diff_degraded_count": int(stats.get("match_diff_degraded_count") or 0),
        "upstream_truncated": scope.upstream_truncated,
        "entity_truncated": bool(stats.get("match_entity_truncated")),
        "graph_snapshot_missing": scope.graph_snapshot_missing,
    }


def _match_chapter_nodes(
    session: Session,
    analysis: IncrementalAnalysis,
    scope: "match_scope.ScopeExpansion",
) -> list[dict]:
    """把该文档版本的章节树组装成嵌套节点（带扩散徽标与类别聚合）。

    **类别聚合**：每章命中实体的类别集合（AC-371）——派生展示，只读。

    **扩散徽标**：分析根标 `◉根`；被扩散命中的章标方向 + 跳数
    （闸④：**只标跳数不标数量**）。
    """
    roots = tuple(analysis.root_chapter_ids or [])
    root_set = set(roots)

    # ---- 类别聚合：按章节统计命中实体的类别 ----
    category_rows = session.execute(
        select(
            IncrementalMatchResult.root_chapter_id,
            IncrementalMatchResult.category,
        ).where(
            IncrementalMatchResult.analysis_id == analysis.id,
            IncrementalMatchResult.status == "active",
        )
    ).all()
    categories_by_chapter: dict[int, set[str]] = {}
    for chapter_id, category in category_rows:
        categories_by_chapter.setdefault(int(chapter_id), set()).add(str(category))

    # ---- 扩散方向与跳数（与统计条同源：同一份 scope）----
    direction_by_chapter: dict[int, tuple[str, int]] = {}
    for chapter_id, chain in scope.downstream_paths.items():
        direction_by_chapter[chapter_id] = ("downstream", len(chain) - 1)
    for chapter_id, chain in scope.upstream_paths.items():
        direction_by_chapter[chapter_id] = ("upstream", len(chain) - 1)

    # ---- 章节树 ----
    chapters = session.scalars(
        select(DocumentChapter)
        .where(DocumentChapter.version_id == analysis.document_version_id)
        .order_by(DocumentChapter.seq)
    ).all()
    by_parent: dict[int | None, list[DocumentChapter]] = {}
    for chapter in chapters:
        by_parent.setdefault(chapter.parent_id, []).append(chapter)

    def _build(parent_id: int | None) -> list[dict]:
        nodes: list[dict] = []
        for chapter in by_parent.get(parent_id, []):
            direction = direction_by_chapter.get(chapter.id)
            nodes.append(
                {
                    "id": chapter.id,
                    "title": chapter.title,
                    "level": chapter.level,
                    "children": _build(chapter.id),
                    "is_root": chapter.id in root_set,
                    "direction": direction[0] if direction else None,
                    "hops": direction[1] if direction else 0,
                    "categories": sorted(
                        categories_by_chapter.get(chapter.id, set())
                    ),
                }
            )
        return nodes

    return _build(None)


def get_match_scope_tree(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
) -> dict:
    """章节树 + 每章的类别聚合 + 扩散徽标（`GET /scope-tree`）。

    **图快照缺失 → 扩散徽标全空**（降级，不报错）：
    `graph_snapshot_missing=True` 由统计条带出去，页面提示条据此说明。

    **扩散只算一次**：章节树的徽标与统计条的扩散数字**必须同源**——
    分开算两次会出现「没有徽标却提示图快照缺失」这种自相矛盾。
    """
    analysis = load_analysis(
        session, project_id=project_id, analysis_id=analysis_id
    )
    revision = session.get(BaselineRevision, analysis.baseline_revision_id)
    document = session.get(Document, analysis.document_id)
    version = session.get(DocumentVersion, analysis.document_version_id)
    scope = match_scope.expand_scope(
        session,
        target_graph_snapshot_id=analysis.target_graph_snapshot_id,
        root_chapter_ids=list(analysis.root_chapter_ids or []),
    )
    return {
        "analysis_id": analysis.id,
        "document_id": analysis.document_id,
        "document_version_id": analysis.document_version_id,
        "baseline_revision_id": analysis.baseline_revision_id,
        "baseline_revision_version": _format_revision(
            revision.version_no if revision else None
        ),
        "document_name": document.name if document else None,
        "document_version_no": version.version_no if version else None,
        "root_chapter_ids": list(analysis.root_chapter_ids or []),
        "chapters": _match_chapter_nodes(session, analysis, scope),
        "stats": _match_stats(session, analysis, scope),
        # 阈值**由后端下发**（spec §3.10）：前端不硬编码 0.70
        "low_confidence_threshold": float(matcher.LOW_CONFIDENCE_THRESHOLD),
    }


def list_match_run_logs(
    session: Session,
    *,
    project_id: int,
    analysis_id: int,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """本轮分析的**模型运行留痕**（`GET /analyses/{id}/run-logs`，15 期 T245）。

    **查的是 `llm_run_logs`（模型调用留痕），不是 `audit_logs`（用户操作审计）**：
    前者回答「这轮调了几次模型、耗时多久、有没有失败」，
    后者回答「谁在何时做了什么操作」——两者互不替代。

    **只按 `analysis_id` 过滤**：一条留痕 = **一次任务**（一次匹配的全程），
    不是一次 HTTP 调用——所以这里返回的是「本轮匹配这一条」，
    而不是「本轮每个实体一条」。

    **权限**：成员可读（含访客）——与同组的 `scope-tree` / `match-results`
    读端点口径一致（读接口不含写动作）。

    **先校验分析记录归属本项目**：跨项目一律 404（不泄露别的项目的分析存在性）。
    """
    load_analysis(session, project_id=project_id, analysis_id=analysis_id)

    query = (
        select(LLMRunLog)
        .where(
            LLMRunLog.analysis_id == analysis_id,
            LLMRunLog.project_id == project_id,
        )
        .order_by(LLMRunLog.id.desc())
    )
    total = session.scalar(
        select(func.count()).select_from(LLMRunLog).where(
            LLMRunLog.analysis_id == analysis_id,
            LLMRunLog.project_id == project_id,
        )
    )
    rows = session.scalars(
        query.offset((page - 1) * page_size).limit(page_size)
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "task_type": row.task_type,
                "provider_name": row.provider_name,
                "model": row.model,
                "template_version": row.template_version,
                "call_count": row.call_count,
                "latency_ms": row.latency_ms,
                "status": row.status,
                "error_code": row.error_code,
                "error_message": row.error_message,
                "created_at": row.created_at,
            }
            for row in rows
        ],
        "total": int(total or 0),
        "page": page,
        "page_size": page_size,
    }
