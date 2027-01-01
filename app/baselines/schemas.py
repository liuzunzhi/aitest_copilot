"""功能基线的请求 / 响应模型（T56–T63）。

列表统一返回 `{items, total, page, page_size}`；写接口只接受
「业务字段」，来源追溯字段不出现在任何入参里（AC-63）。
"""

from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.baselines.constants import CLEAR_REASONS, LABEL_TYPES

# 来源追溯字段：只读，不允许从任何写接口写入（AC-63）
TRACE_FIELDS = (
    "source_document_id",
    "source_version_id",
    "source_chapter_id",
    "source_chapter_title",
    "source_method",
    "source_analysis_id",
)

T = TypeVar("T")

# 清除原因 6 类（PRD 2.4.2「人工清除」）——**只有一处定义**：
# 从 `app.baselines.constants` 导入，不在本文件重复写一份。
#
# 09 期 T111 之前这里与服务层各写了一份，两处迟早漂移。
# 枚举值同时从「priority_changed / duplicate_label」改为
# 「baseline_adjusted / backtrace_override」——对齐 PRD 的 6 类原因
# （原值在 PRD 里根本不存在，而 PRD 的「基线已调整」「回溯覆盖」无法表达）。
#
# 注意**不能**改成 `from app.baselines.service import CLEAR_REASONS`：
# `service.py` 已经 import 了本模块（取 `trace_fields_in`），
# 反向依赖会形成循环导入。常量因此放在无依赖的 `constants.py`。


class Page(BaseModel, Generic[T]):
    """列表统一分页信封。"""

    items: list[T]
    total: int
    page: int
    page_size: int


def trace_fields_in(payload: BaseModel) -> list[str]:
    """入参里出现的来源追溯字段名（AC-63）。

    写模型用 `extra="allow"`，多余字段会落在 `model_extra` 里——
    这里把它们挑出来，由服务层抛 400 `TRACE_FIELDS_READONLY`，
    而不是让 FastAPI 的默认 422 抢占语义。
    """
    extra = getattr(payload, "model_extra", None) or {}
    return [field for field in TRACE_FIELDS if field in extra]


class ModuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    # 12.7 期：三个结构化字段（界面元素 / 约束条件 / 预期结果）。
    #
    # **本模型没有 `extra="allow"`**——多出的字段会被 Pydantic **静默忽略**，
    # 所以三字段必须在这里显式声明，否则前端传了也不生效。
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    # 17 期：字段分工两列（功能描述 / 接口信息）。
    function_desc: str | None = Field(default=None, max_length=500)
    api_info: str | None = Field(default=None, max_length=500)
    sort_order: int = 0


class ModuleUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    function_desc: str | None = Field(default=None, max_length=500)
    api_info: str | None = Field(default=None, max_length=500)
    sort_order: int | None = None
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class ModuleOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    function_desc: str | None = None
    api_info: str | None = None
    sort_order: int
    source_type: str
    status: str
    function_count: int = 0
    created_at: datetime


class FunctionCreate(BaseModel):
    model_config = ConfigDict(extra="allow")

    module_id: int
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    function_desc: str | None = Field(default=None, max_length=500)
    api_info: str | None = Field(default=None, max_length=500)


class FunctionUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    function_desc: str | None = Field(default=None, max_length=500)
    api_info: str | None = Field(default=None, max_length=500)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class MigrateRequest(BaseModel):
    target_module_id: int
    function_ids: list[int] = Field(min_length=1)


class FeaturePointCreate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    function_desc: str | None = Field(default=None, max_length=500)
    api_info: str | None = Field(default=None, max_length=500)


class FeaturePointUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=500)
    ui_elements: str | None = Field(default=None, max_length=500)
    constraints: str | None = Field(default=None, max_length=500)
    expected_results: str | None = Field(default=None, max_length=500)
    function_desc: str | None = Field(default=None, max_length=500)
    api_info: str | None = Field(default=None, max_length=500)
    status: str | None = Field(default=None, pattern="^(active|archived)$")


class LabelOut(BaseModel):
    id: int
    revision_id: int
    target_type: str
    target_id: int
    label_type: str
    status: str
    confirmed_by: int
    confirmed_at: datetime
    cleared_by: int | None = None
    cleared_at: datetime | None = None
    clear_reason: str | None = None
    clear_note: str | None = None


class LabelCreate(BaseModel):
    revision_id: int | None = None
    target_type: str = Field(pattern="^(function|feature_point)$")
    target_id: int
    label_type: str


class LabelClear(BaseModel):
    clear_reason: str | None = None
    clear_note: str | None = Field(default=None, max_length=500)


class FeaturePointOut(BaseModel):
    id: int
    function_id: int
    name: str
    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    function_desc: str | None = None
    api_info: str | None = None
    source_type: str
    status: str
    # 12.8 期：两个**只读**来源追溯字段。
    #
    # **为什么之前不给**：`BaselineFeaturePoint` 表上这两列一直存在（04 期建的），
    # 采纳链路（`service._trace_kwargs`）也确实写入了，但 `list_feature_points`
    # 的返回 dict 没把它们挑出来 → 功能点层拿不到「出自哪份文档」。
    # 本期只把「库里已有的值」读出来，**写入侧一行不改**。
    #
    # **只读口径不变**：这两个字段名在 `TRACE_FIELDS` 里，写接口传了仍按
    # `TRACE_FIELDS_READONLY` 拒（AC-63）。
    source_document_id: int | None = None
    source_method: str | None = None
    label_types: list[str] = Field(default_factory=list)
    created_at: datetime


class FunctionOut(BaseModel):
    id: int
    module_id: int
    module_name: str
    name: str
    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    function_desc: str | None = None
    api_info: str | None = None
    version_no: int
    source_type: str
    status: str
    moved_from_module_id: int | None = None
    source_document_id: int | None = None
    source_version_id: int | None = None
    source_chapter_id: int | None = None
    source_chapter_title: str | None = None
    source_method: str | None = None
    source_analysis_id: int | None = None
    label_types: list[str] = Field(default_factory=list)
    feature_point_count: int = 0
    feature_point_label_count: int = 0
    created_at: datetime


class ReviewSubmit(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class ReviewItemDecision(BaseModel):
    """一条逐项决策。`rejected` 必须带 comment。

    枚举值故意用 `str` 而不是 `Literal`：非法值要返回 400
    `INVALID_REVIEW_ITEM` / `INVALID_REVIEW_DECISION`（AC-132 的固定校验顺序），
    用 `Literal` 会先被 Pydantic 拦成 422。
    """

    entity_type: str = Field(max_length=16)
    entity_id: int
    decision: str = Field(max_length=16)
    comment: str | None = Field(default=None, max_length=500)


class ReviewDecision(BaseModel):
    comment: str | None = Field(default=None, max_length=500)
    # 不传 items = 旧行为「全部通过」；传了 items 才按逐项决策冻结。
    items: list[ReviewItemDecision] | None = None


class ReviewDecideRequest(BaseModel):
    items: list[ReviewItemDecision] = Field(min_length=1)


class ReviewItemOut(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    entity_name: str
    decision: str
    comment: str | None = None
    decided_by: int | None = None
    decided_at: datetime | None = None


class ReviewStats(BaseModel):
    total: int = 0
    approved: int = 0
    rejected: int = 0
    pending: int = 0


class ReviewItemsOut(BaseModel):
    revision_id: int
    round_id: int
    round_no: int
    status: str
    items: list[ReviewItemOut] = Field(default_factory=list)
    stats: ReviewStats


class ReviewTreeNode(BaseModel):
    entity_type: str
    entity_id: int
    name: str
    description: str | None = None
    # 12.7 期：三个结构化字段随快照一起冻结，审核待审树顺带返回。
    # （审核抽屉的前端渲染本期不展示三字段，登记 Backlog。）
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    source_type: str | None = None
    version_no: int | None = None
    decision: str = "pending"
    comment: str | None = None
    children: list["ReviewTreeNode"] = Field(default_factory=list)


ReviewTreeNode.model_rebuild()


class ReviewTreeOut(BaseModel):
    revision_id: int
    round_id: int
    round_no: int
    status: str
    tree: list[ReviewTreeNode] = Field(default_factory=list)
    stats: ReviewStats


class ReviewDecideOut(BaseModel):
    updated: int
    stats: ReviewStats


class RevisionOut(BaseModel):
    id: int
    version_no: int | None = None
    status: str
    module_count: int
    function_count: int
    feature_point_count: int
    label_count: int
    submitted_by: int | None = None
    submitted_at: datetime | None = None
    reviewed_by: int | None = None
    reviewed_at: datetime | None = None
    review_comment: str | None = None
    created_at: datetime


class RevisionDetail(RevisionOut):
    # 冻结的结构树：模块 → 功能 → 功能点
    structure: list[dict] | None = None


class RetentionUpdate(BaseModel):
    max_count: int | None = Field(default=None, ge=0)


class RetentionOut(BaseModel):
    max_count: int | None = None
    enabled: bool = False
    snapshot_count: int = 0
    keep_count: int | None = None
    candidates: list[dict] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DeleteResponse(BaseModel):
    deleted: bool = True
    warning: str | None = None
    cleared_label_count: int = 0


# ------------------------------------------------- 从文档推导基线（T90）


class DeriveRunRequest(BaseModel):
    document_id: int
    document_version_id: int
    template_id: int
    # 12.9 期：前端生成的进度任务键。
    #
    # **必须显式声明**——本模型没有 `extra="allow"`，Pydantic 默认 `ignore`
    # 会把多余的字段**静默丢弃**（不报错），那样后端收不到 id，进度全丢。
    # 前端用 `crypto.randomUUID()` 生成，随请求带上，
    # 这样「发起推导」一次往返就能开始轮询，不用先拿 id 再轮询。
    progress_task_id: str | None = None


class DeriveStats(BaseModel):
    chapter_count: int = 0
    processed_count: int = 0
    candidate_count: int = 0
    module_count: int = 0
    function_count: int = 0
    feature_point_count: int = 0
    skipped_chapters: list[dict] = Field(default_factory=list)
    # 18 期 T299a / AC-512：单章坏 JSON 重试仍失败 → failed_chapters 计数 +
    # partial_failure=true（整轮仍成功，已产出候选落库）。
    failed_chapters: int = 0
    partial_failure: bool = False
    # 19 期 T317（AC-531 / S7）：跨章上下文是否被预算（25% 独立上限）截断（可选字段，不破坏既有字段）。
    context_truncated: bool = False
    # 19 期 T318（AC-533 / D14）：阶段 2 全局归并是否被跳过 + 原因
    # （`llm_output_invalid` / `provider_error` / `function_count_exceeded`；与 `partial_failure` 区分）。
    merge_skipped: bool = False
    merge_skip_reason: str | None = None


class DeriveOut(BaseModel):
    id: int
    provider: str
    status: str
    document_id: int
    document_version_id: int
    template_id: int
    stats: DeriveStats | None = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class DeriveCandidateOut(BaseModel):
    id: int
    parent_id: int | None = None
    entity_type: str
    name: str
    description: str | None = None
    # 12.7 期：三个结构化字段——用户在「确认采纳」抽屉里要看到模型拆出的三字段。
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    # 17 期：字段分工两列（候选草稿也要有地方放）。
    function_desc: str | None = None
    api_info: str | None = None
    source_chapter_title: str | None = None
    confidence: float | None = None
    rationale: str | None = None
    status: str
    # 空子列表不返回（spec §5.2：前端渲染更简单）
    children: list["DeriveCandidateOut"] | None = None


DeriveCandidateOut.model_rebuild()


class DeriveDetailOut(DeriveOut):
    document_name: str | None = None
    candidates: list[DeriveCandidateOut] = Field(default_factory=list)


# ------------------------------------------------- 长耗时任务的进度（12.9）


class ProgressLogOut(BaseModel):
    """一章的进度行。**只读观测**，不含候选内容。"""

    index: int
    total: int
    title: str
    level: int = 1
    new_modules: int = 0
    new_functions: int = 0
    new_points: int = 0
    skipped_reason: str | None = None


class ProgressOut(BaseModel):
    """一次长耗时任务的进度快照。"""

    task_id: str
    task_type: str
    status: str
    total: int
    completed: int
    current_chapter_title: str | None = None
    logs: list[ProgressLogOut] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class AdoptItem(BaseModel):
    candidate_id: int
    action: str = Field(pattern="^(reuse|create|skip)$")
    name: str | None = Field(default=None, min_length=1, max_length=128)
    existing_entity_id: int | None = None


class AdoptRequest(BaseModel):
    candidates: list[AdoptItem] = Field(min_length=1)


class AdoptCounts(BaseModel):
    modules: int = 0
    functions: int = 0
    feature_points: int = 0


class AdoptItemResult(BaseModel):
    candidate_id: int
    entity_type: str
    entity_id: int | None = None
    name: str
    action: str


class AdoptOut(BaseModel):
    derive_id: int
    adopted_count: int
    created: AdoptCounts
    reused: AdoptCounts
    skipped: AdoptCounts
    items: list[AdoptItemResult] = Field(default_factory=list)


# ------------------------------------------------- 字段级来源（19 期 T310a · 0046）


class FieldProvenanceOut(BaseModel):
    """字段级来源一条（9 键，与前端 TS `FieldProvenance` 逐字相等）。

    19 期只写回写来源（`source_type='incremental_writeback'`）；`content_fragment`
    是**本次实际写入的片段**（截断后），不是字段全量（R47）。
    """

    target_type: str
    target_id: int
    field_name: str
    content_fragment: str
    source_type: str
    source_document_id: int | None = None
    source_document_version_id: int | None = None
    source_analysis_id: int | None = None
    written_at: datetime
