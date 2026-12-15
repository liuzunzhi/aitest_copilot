"""跨批次累加视图的聚合查询（15.5 期 T249 · spec §3.3 / §5.2）。

**为什么独立成模块**（plan §2.2）：16 期「测试点分析」要搬这套查询
（spec §11）——写在 `match_router.py` 里到时候得整段搬家。

------------------------------------------------------------------
三层口径（顺序不能换，混在一起必挂 AC-412）
------------------------------------------------------------------

| 层 | 条件 | 说明 |
|---|---|---|
| ① **范围** | `project_id` + `document_version_id`（可选）+ `baseline_revision_id`（可选）相同；`template_id` = 匹配模板；行 `status='active'`；**`category` 三值全收** | **不能在这里过滤 category**：最新批次判 `new` 时，必须让 `new` 参与排名才能判出「最新是 new」 |
| ② **代表行** | 按 `(entity_type, entity_name)` 分组，`analysis_id` 最大（同批次取 `id` 最大）那一行胜出 | 类别 / 影响等级 / 置信度 / 匹配目标 / 理由全部取代表行 |
| ③ **展示过滤** | 代表行 `category ∈ (changed, affected)` 才进主表；代表行是 `new` 则整条**不展示** | 新增类走 Tab ②（本期按批次，N11） |

**分页 / 计数在 ③ 之后**：`total` = 代表行属于 `changed/affected` 的实体数；
`deduped_from` = ① 范围内**去重前**的原始行数（**含 `new`**）。

**统计与 `total` 同源**：两者都从**同一份 `filtered` CTE** 算出来——
不同源就会出现「统计说 7 条、列表翻到第 2 页空了」这种自相矛盾。

**只读**：本模块**只 SELECT**，一条写语句都没有（AC-415）。

------------------------------------------------------------------
批次编号口径（必须与 `/match-batches` 完全一致）
------------------------------------------------------------------

`batch_no` 由**后端**按**同范围内** `analysis_id` 升序编号（B1、B2…），
前端不自己算。两端各算一次早晚对不上（主表写「B2」而下拉里它是第 3 位）。

所以本模块同时提供 `list_batch_scope` / `batch_no_map`，
`service.list_match_batches` 也走这两个函数——**同一份实现，不存在两套口径**。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import case, func, select, tuple_
from sqlalchemy.orm import Session
from sqlalchemy.sql.selectable import CTE

from app.common.errors import TemplateDisabled, TemplateNotFound
from app.incremental.matcher import LOW_CONFIDENCE_THRESHOLD
from app.models.baseline import BaselineFeaturePoint, BaselineFunction
from app.models.document import Document, DocumentChapter, DocumentVersion
from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalMatchResult,
    PromptTemplate,
)

# 匹配模板的**名字**是稳定契约（模板 id 是自增的，播种顺序一变就错）。
#
# **本模块是这份常量的唯一出处**：`service.py` 重新导出同一个值
# （`service.MATCH_TEMPLATE_NAME`），旧调用点一个都不用改。
MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"

# ③ 展示过滤：只有 `changed` / `affected` 进主表（新增类走 Tab ② 的草稿通道）。
_AGGREGATE_DISPLAY_CATEGORIES = ("changed", "affected")


# ---------------------------------------------------------------- 模板


def resolve_match_template_id(session: Session) -> int:
    """匹配模板 id（按**名字**取，**必须 `status='active'`**）。

    **与 `service._load_match_template` 同一口径**：模板被停用时，
    `/match-batches` 与 `/match-aggregate` 都报同一个错——
    两个端点一个报错一个不报错，前端会直接崩。

    **为什么按名字取**：模板 id 是自增的，迁移播种顺序一变就错；
    名字是稳定契约。
    """
    row = session.execute(
        select(PromptTemplate.id, PromptTemplate.status).where(
            PromptTemplate.task_type == "incremental",
            PromptTemplate.name == MATCH_TEMPLATE_NAME,
        )
    ).first()
    if row is None:
        raise TemplateNotFound("匹配提示词模板不存在")
    if row.status != "active":
        raise TemplateDisabled("匹配提示词模板已停用")
    return int(row.id)


# ---------------------------------------------------------------- 批次范围


def list_batch_scope(
    session: Session,
    *,
    project_id: int,
    template_id: int,
    document_version_id: int | None = None,
    baseline_revision_id: int | None = None,
) -> list[IncrementalAnalysis]:
    """**范围内的批次**（= 一条 `incremental_analyses`）。

    **过滤条件与 `/match-batches` 完全一致**（同一个函数，不存在两套口径）：
    项目 + 匹配模板 + 两个**可选**维度（不传 = 不过滤该维度）。

    **按 `analysis_id` 升序返回**——编号（B1、B2…）就是按这个顺序来的。
    """
    query = select(IncrementalAnalysis).where(
        IncrementalAnalysis.project_id == project_id,
        IncrementalAnalysis.template_id == template_id,
    )
    if document_version_id is not None:
        query = query.where(
            IncrementalAnalysis.document_version_id == document_version_id
        )
    if baseline_revision_id is not None:
        query = query.where(
            IncrementalAnalysis.baseline_revision_id == baseline_revision_id
        )
    return list(session.scalars(query.order_by(IncrementalAnalysis.id)))


def batch_no_map(batches: list[IncrementalAnalysis]) -> dict[int, int]:
    """`analysis_id → batch_no`（B1、B2…，按 `analysis_id` **升序**编号）。

    **编号口径只有一个出处**：累加视图的「来源批次」列与
    `/match-batches` 的批次下拉必须指向同一个号。
    """
    return {
        analysis_id: index + 1
        for index, analysis_id in enumerate(sorted(row.id for row in batches))
    }


# ---------------------------------------------------------------- 已分析章节


def list_analyzed_chapters(
    session: Session,
    *,
    project_id: int,
    document_version_id: int | None = None,
) -> list[dict]:
    """**已分析章节**（15.5 期 T251 · D3=B · spec §3.4 / §5.3）。

    | 项 | 口径 |
    |---|---|
    | 数据源 | 匹配模板批次的 `root_chapter_ids` |
    | **只取 `status='succeeded'`** | 失败批次（`failed`）与未跑批次（`pending` / `running`）**不计入** |
    | `batch_count` | 该章节被几个**成功批次**选为分析根 |
    | `last_analyzed_at` | 那些批次里**最大的** `created_at` |

    **为什么失败批次不计入**（D3=B）：失败批次的**结果行是 0 行**
    （整批回滚）——用户看到「这一章分析过」却发现没有任何结果，
    只会以为数据丢了。标「已分析」必须意味着**真的产出了结果**。

    **为什么在 Python 里展开 JSON**（plan §2.3）：`root_chapter_ids` 是
    JSON 列，SQL 直接展开需要 `JSON_TABLE`（MySQL 8.0.4+ 才有）。
    **批次数很少**（几十个），一次查询取出后在 Python 里展开更简单，
    也避开了「同一章在多个批次里被选中」的去重逻辑。

    **不校验章节是否仍在树里**（spec §5.3）：章节可能已被删除 / 换版本，
    前端按 id 匹配、**查不到就不标**——端点不该因为「章节没了」而报错。
    """
    template_id = resolve_match_template_id(session)
    query = select(
        IncrementalAnalysis.id,
        IncrementalAnalysis.root_chapter_ids,
        IncrementalAnalysis.created_at,
    ).where(
        IncrementalAnalysis.project_id == project_id,
        IncrementalAnalysis.template_id == template_id,
        # **口径 B（D3=B）**：只统计**跑成功**的批次。
        IncrementalAnalysis.status == "succeeded",
    )
    if document_version_id is not None:
        query = query.where(
            IncrementalAnalysis.document_version_id == document_version_id
        )

    counts: dict[int, int] = {}
    last_at: dict[int, datetime] = {}
    for _analysis_id, root_chapter_ids, created_at in session.execute(query):
        for chapter_id in root_chapter_ids or []:
            key = int(chapter_id)
            counts[key] = counts.get(key, 0) + 1
            previous = last_at.get(key)
            if previous is None or created_at > previous:
                last_at[key] = created_at

    return [
        {
            "chapter_id": chapter_id,
            "batch_count": counts[chapter_id],
            "last_analyzed_at": last_at[chapter_id],
        }
        # **按 `chapter_id` 升序**（确定性输出——同一份数据每次顺序一致）
        for chapter_id in sorted(counts)
    ]


# ---------------------------------------------------------------- 聚合


def _scoped_cte(
    *,
    project_id: int,
    template_id: int,
    document_version_id: int | None,
    baseline_revision_id: int | None,
) -> CTE:
    """① **范围** CTE（**不过滤 category**）。

    **`category` 三值全收是这里的关键**：最新批次判 `new` 时，
    只有让 `new` 参与第 ② 层的排名，才能判出「这个实体最新是新增」
    （AC-412）。在范围层就把 `new` 滤掉，代表行会退化成「上一批的
    changed」——主表会显示一条**已经不该存在**的变更。

    **两个可选维度用 Python 侧条件拼**（不传就不加这个 `where`），
    而不是写 `(:vid IS NULL OR ...)`——后者会让 MySQL 放弃索引。
    """
    query = (
        select(
            IncrementalMatchResult.id.label("result_id"),
            IncrementalMatchResult.analysis_id.label("analysis_id"),
            IncrementalMatchResult.entity_type.label("entity_type"),
            IncrementalMatchResult.entity_name.label("entity_name"),
            IncrementalMatchResult.category.label("category"),
            IncrementalMatchResult.impact_level.label("impact_level"),
            IncrementalMatchResult.confidence.label("confidence"),
            IncrementalMatchResult.created_at.label("created_at"),
            IncrementalAnalysis.document_id.label("document_id"),
            IncrementalAnalysis.document_version_id.label("document_version_id"),
        )
        .join(
            IncrementalAnalysis,
            IncrementalAnalysis.id == IncrementalMatchResult.analysis_id,
        )
        .where(
            IncrementalAnalysis.project_id == project_id,
            IncrementalAnalysis.template_id == template_id,
            IncrementalMatchResult.status == "active",
        )
    )
    if document_version_id is not None:
        query = query.where(
            IncrementalAnalysis.document_version_id == document_version_id
        )
    if baseline_revision_id is not None:
        query = query.where(
            IncrementalAnalysis.baseline_revision_id == baseline_revision_id
        )
    return query.cte("scoped")


def _filtered_cte(
    scoped: CTE,
    *,
    category: str | None,
    impact_level: str | None,
    keyword: str | None,
) -> CTE:
    """② 代表行 + ③ 展示过滤（**排名在全类别上做，过滤在其后**）。

    `ROW_NUMBER() OVER (PARTITION BY entity_type, entity_name ORDER BY analysis_id DESC, result_id DESC)`
    ——同批次内再按 `id` 倒序，保证「同批次同名」时取后落库的那一行。

    **`COUNT(*) OVER (PARTITION BY ...)`** 是该实体在范围内的**批次数**
    （同一批次内同名实体只有一行 active，所以行数 = 批次数）。

    **筛选参数一律作用在代表行上**（③ 展示过滤层）——
    放前面会让「最新那批不满足筛选」时退化成旧批次的结果。
    """
    ranked = (
        select(
            scoped.c.result_id,
            scoped.c.analysis_id,
            scoped.c.entity_type,
            scoped.c.entity_name,
            scoped.c.category,
            scoped.c.impact_level,
            scoped.c.confidence,
            scoped.c.created_at,
            scoped.c.document_id,
            scoped.c.document_version_id,
            func.row_number()
            .over(
                partition_by=(scoped.c.entity_type, scoped.c.entity_name),
                order_by=[scoped.c.analysis_id.desc(), scoped.c.result_id.desc()],
            )
            .label("rn"),
            func.count()
            .over(partition_by=(scoped.c.entity_type, scoped.c.entity_name))
            .label("batch_count"),
        )
        .select_from(scoped)
        .cte("ranked")
    )

    filters = [
        ranked.c.rn == 1,
        ranked.c.category.in_(_AGGREGATE_DISPLAY_CATEGORIES),
    ]
    if category is not None:
        filters.append(ranked.c.category == category)
    if impact_level is not None:
        filters.append(ranked.c.impact_level == impact_level)
    if keyword:
        filters.append(ranked.c.entity_name.like(f"%{keyword}%"))

    return select(*ranked.c).where(*filters).cte("filtered")


def _batch_traces(
    session: Session,
    scoped: CTE,
    keys: set[tuple[str, str]],
    *,
    batch_no: dict[int, int],
) -> dict[tuple[str, str], list[dict]]:
    """**历史轨迹**：该实体在范围内所有批次的 `(batch_no, category)`。

    **轨迹含 `new`**（AC-412 的前提）：「B1 变更 → B2 新增 → B3 变更」
    是用户判断「这个实体到底怎么了」的唯一依据。

    **一次 `IN` 查完本页所有实体**（不 N+1），按 `analysis_id` 升序
    ——`batch_no` 就是按 `analysis_id` 升序编的，两者顺序一致。
    """
    if not keys:
        return {}
    rows = session.execute(
        select(
            scoped.c.entity_type,
            scoped.c.entity_name,
            scoped.c.analysis_id,
            scoped.c.category,
            scoped.c.created_at,
        )
        .select_from(scoped)
        .where(tuple_(scoped.c.entity_type, scoped.c.entity_name).in_(keys))
        .order_by(scoped.c.entity_name, scoped.c.analysis_id)
    ).all()

    traces: dict[tuple[str, str], list[dict]] = {}
    for entity_type, entity_name, analysis_id, category, created_at in rows:
        traces.setdefault((entity_type, entity_name), []).append(
            {
                "analysis_id": int(analysis_id),
                "batch_no": batch_no.get(int(analysis_id), 0),
                "category": category,
                "created_at": created_at,
            }
        )
    return traces


def _target_names(
    session: Session, rows: list[tuple[str | None, int | None]]
) -> dict[tuple[str, int], str]:
    """`(target_type, target_id) → 名称`（**两次批量查**，不 N+1）。

    目标已删除时查不到 → 返回里是 `None`，前端回退成 `功能 #id`
    （沿用 15 期口径）。
    """
    function_ids = {
        target_id for kind, target_id in rows if kind == "function" and target_id
    }
    point_ids = {
        target_id
        for kind, target_id in rows
        if kind == "feature_point" and target_id
    }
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


def _version_labels(session: Session, version_ids: set[int]) -> dict[int, str]:
    """`document_versions.id → 'V{n}'`（D8：【来源版本】列的值）。

    **一次 `IN`**（不 N+1）。
    """
    if not version_ids:
        return {}
    rows = session.execute(
        select(DocumentVersion.id, DocumentVersion.version_no).where(
            DocumentVersion.id.in_(version_ids)
        )
    ).all()
    return {int(version_id): f"V{int(version_no)}" for version_id, version_no in rows}


def _document_names(session: Session, document_ids: set[int]) -> dict[int, str]:
    """`documents.id → 文档名`（前端 Tooltip 用，**一次 `IN`**）。"""
    if not document_ids:
        return {}
    rows = session.execute(
        select(Document.id, Document.name).where(Document.id.in_(document_ids))
    ).all()
    return {int(document_id): str(name) for document_id, name in rows}


def _chapter_titles(session: Session, chapter_ids: set[int]) -> dict[int, str]:
    """`document_chapters.id → 标题`（章节改名不影响历史，**现查**）。"""
    if not chapter_ids:
        return {}
    rows = session.execute(
        select(DocumentChapter.id, DocumentChapter.title).where(
            DocumentChapter.id.in_(chapter_ids)
        )
    ).all()
    return {int(chapter_id): str(title) for chapter_id, title in rows}


class _AggregateContext:
    """一次聚合查询需要的全部上下文（**CTE 只建一次**）。

    **为什么要这个中间层**：`list_aggregate` 与 `aggregate_stats` 需要
    **完全相同**的 CTE 与过滤条件——两者不同源就会出现「统计说 7 条、
    列表翻到第 2 页空了」这种自相矛盾（AC-411）。
    """

    __slots__ = ("scoped", "filtered", "batch_no", "batch_count")

    def __init__(
        self,
        scoped: CTE,
        filtered: CTE,
        batch_no: dict[int, int],
        batch_count: int,
    ) -> None:
        self.scoped = scoped
        self.filtered = filtered
        self.batch_no = batch_no
        self.batch_count = batch_count


def _build_context(
    session: Session,
    *,
    project_id: int,
    document_version_id: int | None,
    baseline_revision_id: int | None,
    category: str | None,
    impact_level: str | None,
    keyword: str | None,
) -> _AggregateContext:
    """建 ① 范围 CTE 与 ②③ 代表行 + 展示过滤 CTE。"""
    template_id = resolve_match_template_id(session)
    batches = list_batch_scope(
        session,
        project_id=project_id,
        template_id=template_id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
    )
    scoped = _scoped_cte(
        project_id=project_id,
        template_id=template_id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
    )
    filtered = _filtered_cte(
        scoped,
        category=category,
        impact_level=impact_level,
        keyword=keyword,
    )
    return _AggregateContext(
        scoped=scoped,
        filtered=filtered,
        batch_no=batch_no_map(batches),
        batch_count=len(batches),
    )


def aggregate_stats(
    session: Session,
    *,
    project_id: int,
    document_version_id: int | None = None,
    baseline_revision_id: int | None = None,
    category: str | None = None,
    impact_level: str | None = None,
    keyword: str | None = None,
) -> dict:
    """累加视图的统计（**只读**）。

    | 键 | 口径 |
    |---|---|
    | `deduped_count` | ③ 展示过滤后的实体数（**必须等于 `total`**） |
    | `changed_count` / `affected_count` | 代表行的类别分布 |
    | `low_confidence_count` | 代表行里置信度低于阈值的行数 |
    | `batch_count` | 范围内的批次数 |
    | `deduped_from` | ① 范围内**去重前**的原始行数（**含 `new`**） |

    **统计键用新键**（`aggregate_*` 语义）：不写回 `analysis.stats`，
    不动既有的 `match_*` 键（spec §5.2）。
    """
    context = _build_context(
        session,
        project_id=project_id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
        category=category,
        impact_level=impact_level,
        keyword=keyword,
    )
    return _compute_stats(session, context)


def _compute_stats(session: Session, context: _AggregateContext) -> dict:
    """从**同一份 `filtered` CTE** 算统计与 `total`。"""
    filtered = context.filtered
    # **`total` 与 `stats` 同源**：都从 `filtered` 算。
    total = int(session.scalar(select(func.count()).select_from(filtered)) or 0)

    stats_row = session.execute(
        select(
            func.coalesce(
                func.sum(case((filtered.c.category == "changed", 1), else_=0)), 0
            ).label("changed_count"),
            func.coalesce(
                func.sum(case((filtered.c.category == "affected", 1), else_=0)), 0
            ).label("affected_count"),
            func.coalesce(
                func.sum(
                    case((filtered.c.confidence < LOW_CONFIDENCE_THRESHOLD, 1), else_=0)
                ),
                0,
            ).label("low_confidence_count"),
        ).select_from(filtered)
    ).one()

    # **`deduped_from` = ① 范围内去重前的原始行数（含 `new`）**。
    deduped_from = int(
        session.scalar(select(func.count()).select_from(context.scoped)) or 0
    )

    return {
        "deduped_count": total,
        "changed_count": int(stats_row.changed_count),
        "affected_count": int(stats_row.affected_count),
        "low_confidence_count": int(stats_row.low_confidence_count),
        "batch_count": context.batch_count,
        "deduped_from": deduped_from,
    }


def list_aggregate(
    session: Session,
    *,
    project_id: int,
    document_version_id: int | None = None,
    baseline_revision_id: int | None = None,
    category: str | None = None,
    impact_level: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """**累加视图**（跨批次去重聚合）。

    **只读**：本函数**一条写语句都没有**（AC-415）。

    返回 `{items, stats, low_confidence_threshold, total, page, page_size}`——
    `items` / `total` / `page` / `page_size` 是三个新端点统一的信封口径，
    `stats` 与 `low_confidence_threshold` 是**加在信封上的**两个键
    （统计用**新键**，不写回 `analysis.stats`，不动既有 `match_*`）。

    **`keyword` 匹配实体名**（`entity_name`）。
    """
    context = _build_context(
        session,
        project_id=project_id,
        document_version_id=document_version_id,
        baseline_revision_id=baseline_revision_id,
        category=category,
        impact_level=impact_level,
        keyword=keyword,
    )
    scoped = context.scoped
    filtered = context.filtered
    stats = _compute_stats(session, context)
    total = stats["deduped_count"]

    offset = max(page - 1, 0) * page_size
    # **代表行的完整字段从 ORM 表回查**（join `incremental_match_results`）：
    # `reasons` / `graph_path` 是 JSON 列，经过 CTE 后类型信息会丢，
    # 直接取会拿到字符串而不是数组。
    rows = session.execute(
        select(
            filtered.c.result_id,
            filtered.c.analysis_id,
            filtered.c.entity_type,
            filtered.c.entity_name,
            filtered.c.category,
            filtered.c.impact_level,
            filtered.c.confidence,
            filtered.c.document_id,
            filtered.c.document_version_id,
            filtered.c.batch_count,
            IncrementalMatchResult.matched_target_type,
            IncrementalMatchResult.matched_target_id,
            IncrementalMatchResult.reasons,
            IncrementalMatchResult.guard_note,
            IncrementalMatchResult.graph_path,
            IncrementalMatchResult.root_chapter_id,
        )
        .select_from(filtered)
        .join(
            IncrementalMatchResult,
            IncrementalMatchResult.id == filtered.c.result_id,
        )
        .order_by(filtered.c.analysis_id.desc(), filtered.c.result_id.desc())
        .limit(page_size)
        .offset(offset)
    ).all()

    traces = _batch_traces(
        session,
        scoped,
        {(row.entity_type, row.entity_name) for row in rows},
        batch_no=context.batch_no,
    )
    target_names = _target_names(
        session,
        [(row.matched_target_type, row.matched_target_id) for row in rows],
    )
    version_labels = _version_labels(
        session, {row.document_version_id for row in rows}
    )
    document_names = _document_names(session, {row.document_id for row in rows})
    chapter_titles = _chapter_titles(session, {row.root_chapter_id for row in rows})

    items: list[dict] = []
    for row in rows:
        confidence = float(row.confidence or 0)
        target_key = (row.matched_target_type, row.matched_target_id)
        items.append(
            {
                "entity_type": row.entity_type,
                "entity_name": row.entity_name,
                "latest_result_id": int(row.result_id),
                "latest_analysis_id": int(row.analysis_id),
                "category": row.category,
                "impact_level": row.impact_level,
                "confidence": confidence,
                "low_confidence": confidence < float(LOW_CONFIDENCE_THRESHOLD),
                "matched_target_type": row.matched_target_type,
                "matched_target_id": row.matched_target_id,
                "matched_target_name": (
                    target_names.get(target_key)
                    if row.matched_target_type is not None
                    and row.matched_target_id is not None
                    else None
                ),
                "reasons": list(row.reasons or []),
                "guard_note": row.guard_note,
                "graph_path": list(row.graph_path) if row.graph_path else None,
                "source_document_id": int(row.document_id),
                "source_document_name": document_names.get(int(row.document_id)),
                "source_document_version_id": int(row.document_version_id),
                "source_document_version_label": version_labels.get(
                    int(row.document_version_id)
                ),
                "source_chapter_id": int(row.root_chapter_id),
                "source_chapter_title": chapter_titles.get(
                    int(row.root_chapter_id)
                ),
                "batch_count": int(row.batch_count),
                "batches": traces.get((row.entity_type, row.entity_name), []),
            }
        )

    return {
        "items": items,
        "stats": stats,
        "low_confidence_threshold": float(LOW_CONFIDENCE_THRESHOLD),
        "total": total,
        "page": page,
        "page_size": page_size,
    }


__all__ = [
    "MATCH_TEMPLATE_NAME",
    "aggregate_stats",
    "batch_no_map",
    "list_aggregate",
    "list_analyzed_chapters",
    "list_batch_scope",
    "resolve_match_template_id",
]
