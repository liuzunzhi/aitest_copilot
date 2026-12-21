"""new 实体草稿的服务层（13 期 T189）。

草稿是「AI 分析出一个功能 / 功能点 / 流程场景，但基线库里没有」的待办项，
生命周期 `pending` → `adopted` / `skipped`（见 `app/models/baseline_new_drafts.py`）。

**本模块只做「草稿自身」的读写**：

| 能力 | 函数 | 归属 |
|---|---|---|
| 列表（分页、按分析 / 状态筛） | `list_drafts` | T189 |
| 落库（引擎侧调用） | `create_draft` | T189 |
| 编辑（改名 / 改描述 / 改归属章节 / 改标签） | `update_draft` | T189 |
| 丢弃（`status='skipped'`，行不删） | `skip_draft` | T189 |
| 采纳进基线（建实体 + 写标签） | `adopt_draft` | T190（后续） |

**不在这里做的事**：权限校验（路由层统一）、采纳（T190）、审计留痕
（本期只登记 `incremental.impact.review` / `incremental.impact.settle` /
`baseline.new_draft.adopt` 三个新 action，草稿的编辑与丢弃不写审计）。
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines.constants import LABEL_TYPES, MODULE_NAME_MAX_LENGTH
from app.baselines.service import _page
from app.common.audit import write_audit
from app.common.errors import (
    AdoptTargetInvalid,
    InvalidLabelType,
    NewDraftDuplicate,
    NewDraftNotEditable,
    NewDraftNotFound,
)
from app.incremental import apply as apply_module
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
)
from app.models.baseline_new_drafts import (
    NEW_DRAFT_ENTITY_TYPES,
    NEW_DRAFT_LABEL_TYPES,
    NEW_DRAFT_SOURCES,
    BaselineNewDraft,
)
from app.models.document import DocumentChapter
from app.models.incremental import IncrementalAnalysis
from app.models.process_baseline import ProcessBaseline
from app.models.user import User

# 编辑接口允许改的字段。**只有这四个**——
# `entity_type` / `source` / `analysis_id` 是「这条草稿是什么」的定义，
# 改了就不是同一条草稿了；要换类型请丢弃后重新采纳另一条。
EDITABLE_FIELDS = ("name", "description", "source_chapter_id", "label_type")


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _load_draft(session: Session, *, project_id: int, draft_id: int) -> BaselineNewDraft:
    """按 (项目, id) 定位草稿；跨项目一律 404（不泄露别的项目有没有这条草稿）。"""
    draft = session.scalar(
        select(BaselineNewDraft).where(
            BaselineNewDraft.id == draft_id,
            BaselineNewDraft.project_id == project_id,
        )
    )
    if draft is None:
        raise NewDraftNotFound("草稿不存在")
    return draft


def _ensure_pending(draft: BaselineNewDraft) -> None:
    """只有 `pending` 可改 / 可丢弃。

    `adopted`（已转正，改了会与基线实体脱节）与
    `skipped`（用户已明确不要）都不可改——前者是 409，后者在
    `skip_draft` 里单独处理成幂等空操作。
    """
    if draft.status != "pending":
        raise NewDraftNotEditable("该草稿已采纳或已丢弃，不可再修改")


def _chapter_belongs_to_version(
    session: Session, *, chapter_id: int, document_version_id: int | None
) -> bool:
    """章节是否属于草稿的文档版本。

    草稿拿不到版本（`document_version_id IS NULL`）时不设限——
    没有比对基准，猜一个只会误伤。
    """
    if document_version_id is None:
        return True
    exists = session.scalar(
        select(DocumentChapter.id).where(
            DocumentChapter.id == chapter_id,
            DocumentChapter.version_id == document_version_id,
        )
    )
    return exists is not None


def list_drafts(
    session: Session,
    *,
    project_id: int,
    analysis_id: int | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict:
    """草稿列表（分页）。

    **按 `id` 升序**：草稿由第一遍逐章产出，id 顺序就是章节顺序，
    用户从上往下读正好对应原文顺序；倒序会让「第 5 章的新实体」
    排到「第 1 章」前面。
    """
    query = select(BaselineNewDraft).where(BaselineNewDraft.project_id == project_id)
    if analysis_id is not None:
        query = query.where(BaselineNewDraft.analysis_id == analysis_id)
    if status is not None:
        query = query.where(BaselineNewDraft.status == status)

    rows = session.scalars(query.order_by(BaselineNewDraft.id)).all()
    items = [
        {
            "id": row.id,
            "analysis_id": row.analysis_id,
            "document_id": row.document_id,
            "document_version_id": row.document_version_id,
            "source_chapter_id": row.source_chapter_id,
            "source_chapter_title": row.source_chapter_title,
            "entity_type": row.entity_type,
            "name": row.name,
            "description": row.description,
            "parent_hint": row.parent_hint,
            "parent_module_name": row.parent_module_name,
            # **15.6 期 T268.2（F-1）**：模块名的**来源标记**（三态）。
            # **只读透出**（不写、不改）——`ai_suggested` / `confirmed` / `null`。
            "module_name_source": row.module_name_source,
            "label_type": row.label_type,
            "confidence": row.confidence,
            "rationale": row.rationale,
            "suspected_target_type": row.suspected_target_type,
            "suspected_target_id": row.suspected_target_id,
            "source": row.source,
            "status": row.status,
            "adopted_entity_type": row.adopted_entity_type,
            "adopted_entity_id": row.adopted_entity_id,
            # **15.5 期 T257.1**：草稿**回指**产生它的那条匹配结果行。
            # **只读透出**（不写、不改）——前端详情抽屉拿它去查原文上下文
            # 与 AI 语义补全（`GET /match-results/{id}`）。
            # **可为 null**：15.5 之前建的草稿没有这个指针（迁移 0039 才加的列）。
            "source_match_result_id": row.source_match_result_id,
            "created_at": row.created_at,
        }
        for row in rows
    ]
    return _page(items, page, page_size)


def create_draft(
    session: Session,
    *,
    project_id: int,
    actor: User,
    payload: dict,
) -> BaselineNewDraft:
    """落库一条草稿（引擎侧调用）。

    **只 `add + flush`，不 commit**——它跑在分析自己的事务里，
    提交边界由调用方掌握（与 `write_audit` 同一约定）。

    `document_id` / `document_version_id` 由调用方从归属分析记录**继承**后传入
    （spec §3.8.5：草稿必然是某次分析产出的，那次分析必然挂在某个文档版本上）。
    """
    entity_type = str(payload["entity_type"])
    source = str(payload["source"])
    # 引擎内部调用，取值来自代码而非用户输入 —— 仍然拦一道，
    # 越界只会是代码 bug，早失败比落一条脏行好查。
    if entity_type not in NEW_DRAFT_ENTITY_TYPES:
        raise InvalidLabelType(f"草稿实体类型只能是 {'/'.join(NEW_DRAFT_ENTITY_TYPES)}")
    if source not in NEW_DRAFT_SOURCES:
        raise InvalidLabelType(f"草稿来源只能是 {'/'.join(NEW_DRAFT_SOURCES)}")

    label_type = str(payload.get("label_type") or "new")
    if label_type not in NEW_DRAFT_LABEL_TYPES:
        raise InvalidLabelType(f"标签类型只能是 {'/'.join(NEW_DRAFT_LABEL_TYPES)}")

    draft = BaselineNewDraft(
        project_id=project_id,
        analysis_id=payload.get("analysis_id"),
        document_id=payload.get("document_id"),
        document_version_id=payload.get("document_version_id"),
        source_chapter_id=payload.get("source_chapter_id"),
        source_chapter_title=payload.get("source_chapter_title"),
        entity_type=entity_type,
        name=str(payload["name"]),
        description=payload.get("description"),
        parent_hint=payload.get("parent_hint"),
        parent_module_name=payload.get("parent_module_name"),
        label_type=label_type,
        confidence=payload.get("confidence"),
        rationale=payload.get("rationale"),
        suspected_target_type=payload.get("suspected_target_type"),
        suspected_target_id=payload.get("suspected_target_id"),
        source=source,
        status="pending",
        created_by=actor.id,
    )
    session.add(draft)
    session.flush()
    return draft


def update_draft(
    session: Session,
    *,
    project_id: int,
    actor: User,
    draft_id: int,
    payload: dict,
) -> BaselineNewDraft:
    """编辑草稿：改名 / 改描述 / 改归属章节 / 改标签。

    `payload` 里**只处理出现过的键**（路由用 `exclude_unset` 构造），
    没出现的字段保持原值——否则「只改名字」会把描述清空。

    `source_chapter_id` 会校验版本归属：章节必须属于草稿的
    `document_version_id`。跨版本的 id **直接忽略**（spec §5.4 允许
    「忽略或报错」）——章节选择器本来只列该版本的章节，
    出现跨版本 id 只可能是构造请求，此时改不了比改错好。
    """
    draft = _load_draft(session, project_id=project_id, draft_id=draft_id)
    _ensure_pending(draft)

    if "name" in payload:
        draft.name = str(payload["name"])
    if "description" in payload:
        value = payload["description"]
        draft.description = None if value is None else str(value)
    if "label_type" in payload:
        label_type = str(payload["label_type"])
        if label_type not in LABEL_TYPES:
            raise InvalidLabelType(f"标签类型只能是 {'/'.join(LABEL_TYPES)}")
        draft.label_type = label_type
    if "source_chapter_id" in payload:
        chapter_id = payload["source_chapter_id"]
        if chapter_id is None:
            draft.source_chapter_id = None
            draft.source_chapter_title = None
        elif _chapter_belongs_to_version(
            session,
            chapter_id=int(chapter_id),
            document_version_id=draft.document_version_id,
        ):
            chapter = session.get(DocumentChapter, int(chapter_id))
            draft.source_chapter_id = chapter.id
            draft.source_chapter_title = chapter.title

    draft.updated_at = _now()
    session.flush()
    return draft


def skip_draft(
    session: Session,
    *,
    project_id: int,
    actor: User,
    draft_id: int,
) -> BaselineNewDraft:
    """丢弃草稿：`status='skipped'`，**行不删**（草稿是审计痕迹）。

    幂等：已跳过再跳 → 原样返回（200 空操作）。
    已采纳的不可丢弃 → 409 `NEW_DRAFT_NOT_EDITABLE`。
    """
    draft = _load_draft(session, project_id=project_id, draft_id=draft_id)
    if draft.status == "skipped":
        return draft
    _ensure_pending(draft)

    draft.status = "skipped"
    draft.updated_at = _now()
    session.flush()
    return draft


def _module_name_of(session: Session, entity: object) -> str | None:
    """实体最终落库的**模块名**（只有**直接挂在模块下**的功能有）。

    **为什么要在审计里记它**：用户在采纳弹窗里可能改了归属模块
    （AI 推的模块名不一定对）——「归属关系被改过」这件事必须留痕。

    **功能点**的父级是**功能**、功能的父级是**模块**——
    功能点与流程场景都**没有模块行** → 返回 `None`。
    """
    module_id = getattr(entity, "module_id", None)
    if module_id is None:
        return None
    module = session.get(BaselineModule, module_id)
    return module.name if module is not None else None


# ---------------------------------------------------------------- 采纳进基线


def _load_active_module(
    session: Session, *, project_id: int, module_id: int
) -> BaselineModule:
    module = session.scalar(
        select(BaselineModule).where(
            BaselineModule.id == module_id,
            BaselineModule.project_id == project_id,
            BaselineModule.status == "active",
        )
    )
    if module is None:
        raise AdoptTargetInvalid("所属模块不存在或已归档")
    return module


def _load_active_function(
    session: Session, *, project_id: int, function_id: int
) -> BaselineFunction:
    function = session.scalar(
        select(BaselineFunction).where(
            BaselineFunction.id == function_id,
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
        )
    )
    if function is None:
        raise AdoptTargetInvalid("所属功能不存在或已归档")
    return function


def _resolve_or_create_module(
    session: Session,
    *,
    project_id: int,
    actor: User,
    module_name: str,
) -> tuple[BaselineModule, bool]:
    """**按名字**取模块；不存在就**新建一个同名模块**（15 期 T246）。

    **为什么要有这条兜底**：功能草稿必须挂在模块下，而「所属模块」
    只有从**基线已有模块**里选是不够的——全新模块里的新功能、
    或模型没正确映射到已有模块时，用户**根本没法选**。
    允许直接敲一个模块名进来，后端负责落地。

    **同名怎么判**：**同项目 + 同名 + 活跃** → **复用**（不新建）。
    这样「用户在同一个项目里第二次用同一个模块名」不会造出两个同名模块。

    **已归档的同名模块**：**不复用、也不新建**——直接报错。
    新建一个同名模块会让库里出现「两个同名模块」（一个归档一个活跃），
    基线树上会出现两个同名节点，用户分不清哪个是真的。
    这种情形让用户去基线管理里把归档的恢复或改名，而不是默默新建。

    **新建模块的 `source_type`**：`document_derived`——
    它就是从需求文档里推导出来的模块，与 04 期文档推导建出来的模块同源。

    返回 `(模块, 是否新建)`。
    """
    name = " ".join(module_name.split())
    if not name:
        raise AdoptTargetInvalid("模块名不能为空")
    if len(name) > MODULE_NAME_MAX_LENGTH:
        raise AdoptTargetInvalid(
            f"模块名过长（上限 {MODULE_NAME_MAX_LENGTH} 字符）"
        )

    existing = session.scalar(
        select(BaselineModule).where(
            BaselineModule.project_id == project_id,
            BaselineModule.name == name,
        )
    )
    if existing is not None:
        if existing.status != "active":
            raise AdoptTargetInvalid(
                f"模块「{name}」已归档，请先在基线管理里恢复或改名"
            )
        return existing, False

    module = BaselineModule(
        project_id=project_id,
        name=name,
        description=None,
        source_type="document_derived",
        created_by=actor.id,
    )
    session.add(module)
    session.flush()
    return module, True


def _trace_fields(draft: BaselineNewDraft) -> dict:
    """实体行的六列溯源字段（spec §3.8.5 / §3.10）。

    **文档 / 版本用草稿继承来的值，不从章节反查**——草稿必然是某次分析
    产出的，那次分析必然挂在某个文档版本上，继承是信息完备的；
    反查会多一次查询，且结果相同。
    """
    return {
        "source_document_id": draft.document_id,
        "source_version_id": draft.document_version_id,
        "source_chapter_id": draft.source_chapter_id,
        "source_chapter_title": draft.source_chapter_title,
        "source_method": "incremental_new",
        "source_analysis_id": draft.analysis_id,
    }


def _write_new_label(
    session: Session,
    *,
    project_id: int,
    actor: User,
    analysis: IncrementalAnalysis,
    entity_type: str,
    entity_id: int,
    label_type: str,
) -> BaselineLabel | None:
    """给刚建出来的实体打一条 `new` 标签。

    **只写 `baseline_labels`，不写 `incremental_labels`**：

    - `incremental_labels.label_type` 的 CHECK 只允许 `changed` / `affected`
      （`app/models/incremental.py` 的 `ck_ilabels_label_type`），写 `new` 会被库拒绝；
    - 就算能写，那条映射会让重跑分析的 `clear_previous` 把**人工采纳**的标签
      当成「上轮自动产出」清掉——采纳是人工确认的正式动作，不该被重跑覆盖；
    - 04 期的人工打标（`create_label`）本来就是「有 `baseline_labels` 行、
      无映射行」，本路径与它同构，不是游离数据。溯源由
      `baseline_labels.source_analysis_id` 承担（→ `incremental_analyses.document_id`）。

    `unchanged` 不落标签：与 04「确实没变不落标签」同口径。
    """
    if label_type == "unchanged":
        # 与 04「确实没变不落标签」同口径
        return None

    revision = apply_module.resolve_revision(
        session, project_id=project_id, actor=actor, analysis=analysis
    )
    label = BaselineLabel(
        project_id=project_id,
        revision_id=revision.id,
        target_type=entity_type,
        target_id=entity_id,
        label_type=label_type,
        source_analysis_id=analysis.id,
        confirmed_by=actor.id,
    )
    session.add(label)
    session.flush()
    return label


def _adopt_function(
    session: Session,
    *,
    draft: BaselineNewDraft,
    actor: User,
    parent_id: int | None,
    parent_module_name: str | None = None,
    # **15.6 期 T268.3.1 · D15（人工调整）**：**覆盖后**的实体名 / 描述
    # （**已由 `adopt_draft` 归一化**——这里收到的是**最终值**）。
    entity_name: str | None = None,
    entity_description: str | None = None,
) -> tuple[BaselineFunction, BaselineModule | None, bool]:
    """采纳一条功能草稿。

    **两条路径（15 期 T246）**：

    | 入参 | 行为 |
    |---|---|
    | `parent_id` 有值 | 挂在该模块下（**既有路径，字节级不变**） |
    | `parent_module_name` 有值（`parent_id` 为空） | **同名模块复用，不存在就自动新建**（返回 `新建的模块`） |
    | 两者都空 | 400 `ADOPT_TARGET_INVALID`——「所属模块」必须明确 |

    返回 `(功能, 新建的模块 or None, 是否新建)`。
    """
    module: BaselineModule
    created_module: BaselineModule | None = None
    module_created = False

    if parent_id is not None:
        module = _load_active_module(
            session, project_id=draft.project_id, module_id=parent_id
        )
    elif parent_module_name:
        module, module_created = _resolve_or_create_module(
            session,
            project_id=draft.project_id,
            actor=actor,
            module_name=parent_module_name,
        )
        created_module = module if module_created else None
    else:
        raise AdoptTargetInvalid("功能草稿必须指定所属模块")

    # **15.6 期 T268.3.1 · D15**：**重名检查用「覆盖后的名字」**——
    # 用 `draft.name` 查重会**漏检**「改名后与既有功能重名」
    # → 建出**两个同名功能**（基线里同名功能会让后续检索出歧义）。
    final_name = entity_name or draft.name
    final_description = entity_description or draft.description

    duplicated = session.scalar(
        select(BaselineFunction.id).where(
            BaselineFunction.module_id == module.id,
            BaselineFunction.name == final_name,
        )
    )
    if duplicated is not None:
        raise NewDraftDuplicate(f"模块「{module.name}」下已有同名功能「{final_name}」")

    function = BaselineFunction(
        project_id=draft.project_id,
        module_id=module.id,
        name=final_name,
        description=final_description,
        source_type="document_derived",
        created_by=actor.id,
        **_trace_fields(draft),
    )
    session.add(function)
    session.flush()
    return function, created_module, module_created


def _adopt_feature_point(
    session: Session,
    *,
    draft: BaselineNewDraft,
    actor: User,
    parent_id: int | None,
    # **15.6 期 T268.3.1 · D15（人工调整）**：**覆盖后**的实体名 / 描述。
    entity_name: str | None = None,
    entity_description: str | None = None,
) -> BaselineFeaturePoint:
    if parent_id is None:
        raise AdoptTargetInvalid("功能点草稿必须指定所属功能")
    function = _load_active_function(
        session, project_id=draft.project_id, function_id=parent_id
    )

    # **D15**：重名检查同样用**覆盖后的名字**（漏检 → 两个同名功能点）。
    final_name = entity_name or draft.name
    final_description = entity_description or draft.description

    duplicated = session.scalar(
        select(BaselineFeaturePoint.id).where(
            BaselineFeaturePoint.function_id == function.id,
            BaselineFeaturePoint.name == final_name,
        )
    )
    if duplicated is not None:
        raise NewDraftDuplicate(f"功能「{function.name}」下已有同名功能点「{final_name}」")

    point = BaselineFeaturePoint(
        project_id=draft.project_id,
        function_id=function.id,
        name=final_name,
        description=final_description,
        source_type="document_derived",
        created_by=actor.id,
        **_trace_fields(draft),
    )
    session.add(point)
    session.flush()
    return point


def _adopt_process_scenario(
    session: Session,
    *,
    draft: BaselineNewDraft,
    actor: User,
    # **15.6 期 T268.3.1 · D15（人工调整）**：**覆盖后**的实体名 / 描述。
    entity_name: str | None = None,
    entity_description: str | None = None,
) -> ProcessBaseline:
    """流程场景：`parent_id` 忽略（流程基线没有父级）。

    **不写 `baseline_labels`**：`baseline_labels.target_type` 的 CHECK 写死
    `('function','feature_point')`，加 `process_scenario` 会污染既有约束
    （spec §3.9）。标签只保留在草稿行上（`status='adopted'` 可查）。
    """
    # **D15**：重名检查同样用**覆盖后的名字**。
    final_name = entity_name or draft.name
    final_description = entity_description or draft.description

    duplicated = session.scalar(
        select(ProcessBaseline.id).where(
            ProcessBaseline.project_id == draft.project_id,
            ProcessBaseline.name == final_name,
        )
    )
    if duplicated is not None:
        raise NewDraftDuplicate(f"已存在同名流程场景「{final_name}」")

    scenario = ProcessBaseline(
        project_id=draft.project_id,
        name=final_name,
        description=final_description,
        source_type="document_derived",
        created_by=actor.id,
        **_trace_fields(draft),
    )
    session.add(scenario)
    session.flush()
    return scenario


def adopt_draft(
    session: Session,
    *,
    project_id: int,
    actor: User,
    draft_id: int,
    parent_id: int | None = None,
    parent_module_name: str | None = None,
    # **15.6 期 T268.3.1 · D15（人工调整）**：两个**覆盖参数**——
    # **默认 `None` = 不覆盖**（既有调用逐字不变）。
    #
    # **覆盖语义**（**空串 = 不覆盖**）：
    # - `None` → **不覆盖**，用草稿行的值；
    # - `""` / 纯空白 → **不覆盖**（前端弹窗里用户**清空**输入框 → 传空串；
    #   若当「覆盖成空」→ 实体名会**变成空** → **静默的数据损坏**）；
    # - 非空字符串 → **覆盖**。
    name: str | None = None,
    description: str | None = None,
) -> tuple[BaselineNewDraft, object]:
    """采纳草稿，生成真实基线实体（T190）。

    三条路径（spec §3.10）：

    | `entity_type` | 创建什么 | 父级 | 标签 |
    |---|---|---|---|
    | `function` | `baseline_functions` | 模块 id（必填） | `baseline_labels` 写 `new` |
    | `feature_point` | `baseline_feature_points` | 功能 id（必填） | 同上 |
    | `process_scenario` | `process_baselines` | 忽略 | **不写**（流程基线无标签体系） |

    实体行统一写六列溯源，`source_method='incremental_new'` ——
   正好补上 04 期预留但至今无写入方的取值（`source_method` 的
    `incremental_new` 分支前端来源气泡早就支持，本期零改动即可显示）。

    **`parent_module_name`（15 期 T246）**：功能草稿的父级也可以**按名字**给。
    - 同名模块已存在 → **复用**；
    - 不存在 → **自动新建一个同名模块**再挂上去。

    **这是「全新模块里的新功能」的兜底**：只让用户从已有模块里选的话，
    这种情况**根本没法采纳**（阻断级缺陷）。

    **人工调整（15.6 期 T268.3.1 · D15）**：`name` / `description` 是
    **覆盖参数**（默认 `None` = 不覆盖）——
    AI 推导的**默认值**用户可以在**采纳弹窗**里改（「大体对、细节要调」）。
    **草稿行本身不改**（`update_draft` 零改动）→
    **「AI 推的」与「人改的」两件事分开留痕**（草稿行留原值 + 审计记差异）。
    """
    draft = _load_draft(session, project_id=project_id, draft_id=draft_id)
    _ensure_pending(draft)

    analysis: IncrementalAnalysis | None = None
    if draft.analysis_id is not None:
        analysis = session.get(IncrementalAnalysis, draft.analysis_id)

    before = {
        "status": draft.status,
        "name": draft.name,
        "entity_type": draft.entity_type,
    }

    # **15.6 期 T268.3.1 · D15（人工调整）**：算出**最终**的名字 / 描述。
    #
    # **覆盖参数一律归一化**：`None` / 空串 / 纯空白 → **不覆盖**（用草稿行的值）。
    # **为什么不改草稿行**：草稿行是**审计痕迹**——它要能回答
    # 「**模型当时推的是什么**」；改了它就答不出来了。
    entity_name = (name or "").strip() or draft.name
    entity_description = (
        (description or "").strip() or draft.description
    )

    created_module: BaselineModule | None = None
    if draft.entity_type == "function":
        entity, created_module, _created = _adopt_function(
            session,
            draft=draft,
            actor=actor,
            parent_id=parent_id,
            parent_module_name=parent_module_name,
            entity_name=entity_name,
            entity_description=entity_description,
        )
    elif draft.entity_type == "feature_point":
        entity = _adopt_feature_point(
            session,
            draft=draft,
            actor=actor,
            parent_id=parent_id,
            entity_name=entity_name,
            entity_description=entity_description,
        )
    else:
        entity = _adopt_process_scenario(
            session,
            draft=draft,
            actor=actor,
            entity_name=entity_name,
            entity_description=entity_description,
        )

    # 标签只给功能 / 功能点写（流程场景无落点）；且必须有分析记录，
    # 否则没有 `source_analysis_id` 可挂，标签会变成查不到出处的孤儿。
    if draft.entity_type in ("function", "feature_point"):
        if analysis is None:
            raise AdoptTargetInvalid("草稿未关联增量分析记录，无法写标签")
        _write_new_label(
            session,
            project_id=project_id,
            actor=actor,
            analysis=analysis,
            entity_type=draft.entity_type,
            entity_id=entity.id,
            label_type=draft.label_type,
        )

    draft.status = "adopted"
    draft.adopted_entity_type = draft.entity_type
    draft.adopted_entity_id = entity.id
    # **15.6 期 T268.1（F-1）**：模块名的来源标记 → `confirmed`。
    #
    # **只在采纳时写这一行**（P2-6 修订后的**三态**）：
    # `null`（模型没给）→ `ai_suggested`（模型顺带给了）→ **`confirmed`**（用户采纳了）。
    #
    # **为什么采纳时无条件写 `confirmed`**：采纳**必然**意味着用户确认了归属模块
    # （前端在采纳时强制选 / 输入一个模块名）——不论那个名字是 AI 推导的
    # 还是用户自己填的，**采纳那一刻都算「用户确认了」**。
    #
    # **没有 `user_typed` 态**（评审修订 P2-6）：采纳时无法区分「选的」还是
    # 「输入的」，且草稿行本就**没有模块名编辑能力**。
    draft.module_name_source = "confirmed"
    draft.updated_at = _now()
    session.flush()

    write_audit(
        session,
        "baseline.new_draft.adopt",
        actor_id=actor.id,
        actor_role=actor.global_role,
        project_id=project_id,
        target_type="baseline_new_draft",
        target_id=draft.id,
        before_data=before,
        after_data={
            "status": "adopted",
            "entity_type": draft.entity_type,
            "entity_id": entity.id,
            "source_method": "incremental_new",
            # **15.6 期 T268.3.1 · D15（人工调整）**：**记「草稿行名 → 实体名」**
            # ——草稿行保留 AI 推导的原值、实体用**人改的值**，
            # 这俩不一样 → **审计里必须看得出**，否则事后没人说得清
            # 「这个功能为什么叫这个名字」。
            "draft_name": draft.name,
            "entity_name": getattr(entity, "name", None),
            # **15.6 期 T268.3.2**：**记「草稿行的模块名 → 实际落库的模块名」**
            # ——用户在采纳弹窗里可能改了归属模块（AI 推的模块名不一定对），
            # 这一改是「**归属关系**」的变更 → **审计里必须看得出**。
            #
            # **两个值都记**：草稿行的是「模型当时推的」（审计痕迹），
            # 实际的是「最终落库的」。
            "draft_module_name": draft.parent_module_name,
            "parent_module_name": _module_name_of(session, entity),
            # 15 期 T246：**新建模块这件事要留痕**——
            # 采纳一条草稿顺带建了个模块，审计里必须看得到，
            # 否则「基线里怎么多了个模块」没人说得清。
            "parent_module_id": getattr(entity, "module_id", None),
            "created_module_id": (
                created_module.id if created_module is not None else None
            ),
            "created_module_name": (
                created_module.name if created_module is not None else None
            ),
        },
    )
    session.commit()
    return draft, entity


__all__ = [
    "EDITABLE_FIELDS",
    "adopt_draft",
    "create_draft",
    "list_drafts",
    "skip_draft",
    "update_draft",
]
