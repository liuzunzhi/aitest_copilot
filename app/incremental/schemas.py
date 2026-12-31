"""增量分析的请求 / 响应模型。

列表统一复用 `app.baselines.schemas.Page`，不另写一份分页信封。
`AnalysisOut` 带业务可读标识（基线版本号、文档版本号、模板名），
避免前端为了一条记录再查多个接口。
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_serializer

from app.baselines.schemas import Page

__all__ = [
    "AnalysisCreate",
    "AnalysisOut",
    "AppliedLabelOut",
    "ApplyResultOut",
    "BaselineContentOut",
    "ChangedEntityOut",
    "ChangedEntityPageOut",
    "ChapterLinkAnalyzeOut",
    "ChapterLinkApproveBatchIn",
    "ChapterLinkApproveBatchOut",
    "ChapterLinkCreate",
    "ChapterLinkOut",
    "ConclusionOut",
    "ConflictOut",
    "ConflictResolve",
    "DecisionOut",
    "ImpactEdgeOut",
    "ImpactEntityOut",
    "ImpactPathOut",
    "ImpactReviewIn",
    "ImpactReviewItemIn",
    "ImpactReviewOut",
    "ImpactScanOut",
    "ImpactSeedOut",
    "ImpactSettleOut",
    "ImpactStatsOut",
    "MatchAnalysisCreate",
    "MatchAnalysisOut",
    "MatchAggregateOut",
    "MatchAggregateRowOut",
    "MatchAggregateStatsOut",
    "MatchAnalyzedChapterOut",
    "MatchAnalyzedChapterPageOut",
    "MatchBatchTraceOut",
    "MatchChapterNodeOut",
    "MatchEntityDetailOut",
    "MatchEntityOut",
    "MatchOverrideIn",
    "MatchOverrideOut",
    "MatchOverrideRevertOut",
    "MatchProgressLogOut",
    "MatchProgressOut",
    "MatchRevokeOut",
    "MatchScopeRunIn",
    "MatchScopeRunOut",
    "MatchScopeTreeOut",
    "MatchStatsOut",
    "NewDraftAdoptIn",
    "NewDraftAdoptOut",
    "NewDraftOut",
    "NewDraftPageOut",
    "NewDraftUpdateIn",
    "Page",
]


class AnalysisCreate(BaseModel):
    """发起分析。`document_id` 由文档版本反查，不接受前端传入。"""

    template_id: int
    baseline_revision_id: int | None = None
    document_version_id: int
    split_granularity: str | None = None
    # 14 期 T222：**强制全量分析**（D5 拍板）。
    #
    # 默认 `False`：未变章节（正文没变）跳过 AI，省调用。
    # 传 `True` → 忽略 diff 结果，**全部章节送 AI**。
    #
    # **这是同一条链路的一个参数，不是另一条代码路径**：
    # diff 仍然计算并记录在 `stats` 里，只是不用于过滤。
    # 用途：新需求上线后怀疑「未变章节其实也变了」时的人工兜底。
    force_full: bool = False


class AnalysisOut(BaseModel):
    """分析记录。附带业务标识，前端不用为一条记录再查多个接口。"""

    id: int
    project_id: int
    template_id: int
    template_name: str | None = None
    template_version: int
    provider: str
    baseline_revision_id: int
    baseline_revision_version: str | None = None
    document_id: int
    document_name: str | None = None
    document_version_id: int
    document_version_no: int | None = None
    split_granularity: str
    status: str
    error_code: str | None = None
    error_message: str | None = None
    stats: dict | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    # ---- 第二遍（第二期）。NULL 表示未执行，不是失败 ----
    second_pass_template_id: int | None = None
    second_pass_status: str | None = None
    second_pass_stats: dict | None = None
    second_pass_error_code: str | None = None
    second_pass_error_message: str | None = None
    second_pass_started_at: datetime | None = None
    second_pass_finished_at: datetime | None = None
    created_by: int
    created_at: datetime


class ConclusionOut(BaseModel):
    """第一遍局部结论。`label_type` 不含 `new`。

    `target_name`（12.10 期）：目标在基线里的当前名称，读时联表求出。
    前端用它取代裸 `功能 #10096`；目标已删除时为 `None`，前端回退成 `功能 #<id>`。
    """

    id: int
    analysis_id: int
    chapter_id: int
    chapter_title: str
    target_type: str
    target_id: int
    target_name: str | None = None
    label_type: str
    confidence: float | None = None
    rationale: str | None = None
    created_at: datetime


class ChapterLinkCreate(BaseModel):
    """手动补链。`to_chapter_id` 与 `entity` 二选一，校验在服务层做。

    这里刻意不用 `Literal` / 自定义校验器：spec 要求非法输入返回 400
    `INVALID_CHAPTER_LINK`，而 pydantic 校验失败会变成 422。
    """

    from_chapter_id: int
    link_type: str
    to_chapter_id: int | None = None
    entity: str | None = None


class ChapterLinkUpdate(BaseModel):
    """编辑一条引用边 —— **只允许改关系类型**（14 期 T214 / AC-341）。

    **唯一可编辑字段是 `link_type`**。源章节 / 目标章节 / 置信度都**不允许**改：
    改端点意味着这条边换了一条语义，用户的诉求是「类型写错了」，
    不是「这条边连错了章节」——后者应该**作废后重新新增**。

    **为什么用 `extra="allow"` 而不是 `forbid`**：
    - `forbid` 会让 pydantic 直接返回 **422**（多传字段），与项目
      「服务层校验返 400」的既有口径不一致；
    - `allow` 让多余字段**原样进模型**，由服务层显式识别并抛
      **400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`**，错误码可控。

    这里的 `extra="allow"` **只用于捕获多余字段**，不代表它们可写——
    服务层会逐个拒绝。
    """

    model_config = ConfigDict(extra="allow")

    link_type: str


class ChapterLinkHistoryItem(BaseModel):
    """一条引用边的修改记录（14 期 T214 / AC-343）。

    详情页的「修改记录」区用：让用户能回答
    「这条边什么时候被谁改过、之前是什么类型」。
    """

    id: int
    action: str
    actor_id: int | None = None
    actor_name: str | None = None
    before_data: dict | None = None
    after_data: dict | None = None
    reason: str | None = None
    created_at: datetime


class ChapterLinkOut(BaseModel):
    """章节引用图的一条边，附带两端章节标题。

    `status` 是**生命周期**：`pending` 待评审 / `approved` 已生效 /
    `voided` 已作废（14 期软作废，行仍在）。

    只有 AI 产出的边会是 `pending`——人工边与规则边天然已生效。
    `rationale` 是 AI 给出的分析理由（详情弹窗展示），其它来源为 null。

    **14 期新增的五个留痕字段**（编辑与作废的追溯依据）：
    `updated_by` / `updated_at` 是最后一次编辑的人与时间；
    `voided_by` / `voided_at` / `void_reason` 是作废的人、时间与原因。
    存量行（没被编辑过、没被作废过）这五个字段都是 null。
    """

    id: int
    version_id: int
    from_chapter_id: int
    from_chapter_title: str | None = None
    to_chapter_id: int | None = None
    to_chapter_title: str | None = None
    link_type: str
    entity: str | None = None
    confidence: float | None = None
    source: str
    status: str
    rationale: str | None = None
    created_by: int
    created_at: datetime
    # 14 期：编辑与作废留痕
    updated_by: int | None = None
    updated_at: datetime | None = None
    voided_by: int | None = None
    voided_at: datetime | None = None
    void_reason: str | None = None


class ChapterLinkApproveBatchIn(BaseModel):
    """批量采纳入参。

    **不做 `min_length=1`**：空数组要让服务层抛 400 `INVALID_CHAPTER_LINK`
    （与 `ChapterLinkCreate` 同理——pydantic 校验失败会变成 422，
    而 spec 要求 400）。
    """

    link_ids: list[int]


class ChapterLinkApproveBatchOut(BaseModel):
    """批量采纳的结果。`approved_count` = 本次确认为已生效的条数。"""

    approved_count: int


class ChapterLinkAnalyzeOut(BaseModel):
    """AI 分析引用关系的结果。

    **为什么不是裸 list**：前端要显示「分析了 N 章，发现 M 条」，
    还要区分「模型没返回」与「返回了但全被丢弃」——裸 list 表达不了。
    `mode` 让用户知道走的是整篇单次调用还是两阶段分块。

    **降级信息（12.10 期 T181.5）**：`partial` 为真表示「有一部分完成、
    但不是全部」（典型：两阶段的阶段二超时，阶段一已得的摘要保留）。
    前端据此给 warning 级提示，**不红字崩盘**。
    """

    links: list[ChapterLinkOut]
    analyzed_count: int
    discarded_count: int
    chapter_count: int
    provider: str
    mode: str
    partial: bool = False
    degraded_reason: str | None = None
    skipped_block_count: int = 0
    brief_count: int = 0


class DecisionOut(BaseModel):
    """第二遍无争议裁决。`decision` 不含 `new`。"""

    id: int
    analysis_id: int
    target_type: str
    target_id: int
    target_name: str
    decision: str
    confidence: float | None = None
    rationale: str | None = None
    evidence: dict | None = None
    created_at: datetime


class ConflictOut(BaseModel):
    """待人工裁决项：冲突 / 可能连带变更 / 新增。"""

    id: int
    analysis_id: int
    target_type: str
    target_id: int | None = None
    target_name: str
    conflict_type: str
    candidates: list
    status: str
    resolved_label_type: str | None = None
    resolved_by: int | None = None
    resolved_at: datetime | None = None
    created_at: datetime


class ConflictResolve(BaseModel):
    """人工裁决入参。`decision` 只允许 confirmed / rejected，校验在服务层。

    与 `ChapterLinkCreate` 同理：非法值走 400 `INVALID_CONFLICT_RESOLUTION`，
    不用 pydantic 的枚举校验（那会变成 422）。
    """

    decision: str
    label_type: str | None = None


class AppliedLabelOut(BaseModel):
    """一条产出映射 + 对应基线标签的当前状态。

    `id` 是映射行 id；`baseline_label_id` 指向 `baseline_labels`。
    被清除的标签仍然返回（`status='cleared'` + 清除人 / 时间 / 原因），
    这样历史产出可追溯，只是「当前产出」为空。
    """

    id: int
    baseline_label_id: int
    revision_id: int
    target_type: str
    target_id: int
    target_name: str | None = None
    label_type: str
    status: str
    cleared_by: int | None = None
    cleared_at: datetime | None = None
    clear_reason: str | None = None


class ApplyResultOut(BaseModel):
    """`apply` 与 `applied-labels` 共用的响应形状。"""

    analysis_id: int
    apply_status: str | None = None
    apply_revision_id: int | None = None
    apply_stats: dict | None = None
    labels: list[AppliedLabelOut]
    revoked: bool = False


# ---------------------------------------------------------------- 13 期 变更波及分析


class ImpactSeedOut(BaseModel):
    """一个种子章节。

    `source` 说明它从哪个通道进来：`analysis`（结论）/ `draft`（草稿）/
    `history`（历史合并）。同章多通道命中时取优先级最高的。

    **14 期 T220：删掉 `manual`**——手动选种子通道整个移除（AC-351）。
    """

    chapter_id: int
    chapter_title: str
    source: str
    labels: list[str] = []


class ImpactEdgeOut(BaseModel):
    """路径上的一条边。`source` 仅供展示（**不参与置信度计算**）。"""

    link_type: str
    confidence: float
    rationale: str | None = None
    source: str = "rule"


class ImpactPathOut(BaseModel):
    """一条从种子出发的扩散路径。

    `strength` 由后端算好（强 / 中 / 弱），前端只渲染 Tag——
    避免前后端两套阈值漂移。
    """

    from_chapter_id: int
    from_chapter_title: str
    to_chapter_id: int
    to_chapter_title: str
    hops: int
    path_confidence: float
    strength: str
    chain: list[ImpactEdgeOut] = []


class BaselineContentOut(BaseModel):
    """基线实体**原有内容**的四段（13.5 期 T204）。

    **只读联表**、不落库、**不含章节正文**（D1 拍板）。四段全空 / 目标查不到时
    外层 `baseline_content` 直接给 `None`，不返回一个四段全空的对象。
    """

    description: str | None = None
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None


class ImpactEntityOut(BaseModel):
    """受影响实体清单里的一行。

    `source`：`conclusions`（通道 A，保留原标签）/ `fallback`（通道 B 兜底，
    标签恒为 `unchanged`）。`via_chapters` 是溯源章节路径（含种子与命中章节）。

    13.5 期 T204 新增两个**只读**字段（零迁移）：

    - `rationale`：判定依据。通道 A 是模型原文；通道 B 是引擎生成的扩散说明；
    - `baseline_content`：基线实体原有内容四段；查不到 / 全空时为 `None`。
    """

    target_type: str
    target_id: int
    target_name: str
    label_type: str
    source: str
    chapter_id: int
    chapter_title: str
    hops: int
    path_confidence: float
    strength: str
    via_chapters: list[int] = []
    rationale: str | None = None
    baseline_content: BaselineContentOut | None = None


class ImpactStatsOut(BaseModel):
    """扫描统计。"""

    seed_count: int
    path_count: int
    entity_count: int
    max_hops: int


class ImpactScanOut(BaseModel):
    """`GET /impact` 的响应。**只读**，不写任何表。"""

    seeds: list[ImpactSeedOut] = []
    paths: list[ImpactPathOut] = []
    entities: list[ImpactEntityOut] = []
    stats: ImpactStatsOut


class ChangedEntityOut(BaseModel):
    """变更实体清单的一行（**通道 A**：有 `target_id`，可评审回写）。"""

    target_type: str
    target_id: int
    target_name: str | None = None
    label_type: str
    chapter_id: int
    chapter_title: str
    confidence: float | None = None
    rationale: str | None = None


class ChangedEntityPageOut(BaseModel):
    """变更实体清单的**一组**分页数据。

    **两组独立分页**（F14）：抽屉的结论表硬取 200 条且 `pagination={false}`，
    变更实体清单必须能独立翻页。
    """

    items: list[ChangedEntityOut] = []
    total: int
    page: int
    page_size: int


class NewDraftOut(BaseModel):
    """一条草稿（**通道 B**：没有 `target_id`，走「采纳」路径）。

    **15.5 期 T257.1 新增 `source_match_result_id`**（可空）：

    | 字段 | 口径 |
    |---|---|
    | `source_match_result_id` | 产生这条草稿的**匹配结果行 id**（草稿**回指**结果行，与 `incremental_match_results.draft_id` 互为反向指针）。前端详情抽屉用它调 `GET /match-results/{id}` 拿原文上下文与 AI 语义补全。**为 null** = 15.5 之前建的草稿（迁移 0039 才加的列）→ 前端【详情】按钮禁用。 |
    """

    id: int
    analysis_id: int | None = None
    document_id: int | None = None
    document_version_id: int | None = None
    source_chapter_id: int | None = None
    source_chapter_title: str | None = None
    entity_type: str
    name: str
    description: str | None = None
    parent_hint: str | None = None
    parent_module_name: str | None = None
    # **15.6 期 T268.1（F-1）**：模块名的**来源标记**（三态）。
    #
    # | 值 | 含义 |
    # |---|---|
    # | `null` | 草稿创建时**没有**模块名（模型没给、用户也没选） |
    # | `ai_suggested` | **模型顺带返回**了 `module_name`（F-1） |
    # | `confirmed` | **用户采纳时**选了 / 输入了模块名 |
    #
    # **没有 `user_typed` 态**（评审修订 P2-6）：采纳时无法区分「选的」还是
    # 「输入的」，草稿行本就**没有模块名编辑能力**。
    module_name_source: str | None = None
    label_type: str
    confidence: float | None = None
    rationale: str | None = None
    suspected_target_type: str | None = None
    suspected_target_id: int | None = None
    source: str
    status: str
    adopted_entity_type: str | None = None
    adopted_entity_id: int | None = None
    source_match_result_id: int | None = None
    created_at: datetime


class NewDraftPageOut(BaseModel):
    """草稿列表的分页信封。"""

    items: list[NewDraftOut] = []
    total: int
    page: int
    page_size: int


class NewDraftUpdateIn(BaseModel):
    """编辑草稿的入参。

    **四个字段全部可选**（`exclude_unset` 语义）：只传要改的，
    没传的保持原值——只改名字不该把描述清空。

    **刻意不用 `Literal` 校验标签**：非法值要走服务层的 400
    `INVALID_LABEL_TYPE`，pydantic 校验失败会变成 422。
    """

    name: str | None = None
    description: str | None = None
    source_chapter_id: int | None = None
    label_type: str | None = None


class NewDraftAdoptIn(BaseModel):
    """采纳草稿的入参。

    `parent_id` 是**父级 id**：功能 → 模块 id，功能点 → 功能 id。
    流程场景忽略它。缺父级 → 400 `ADOPT_TARGET_INVALID`（服务层校验）。

    **`parent_module_name`（15 期 T246）**：功能草稿的父级**也可以按名字给**。

    | 传法 | 行为 |
    |---|---|
    | `parent_id` | 挂在该模块下（既有路径，字节级不变） |
    | `parent_module_name` | **同名模块复用；不存在就自动建一个同名新模块**再挂上去 |

    **两者都空** → 400 `ADOPT_TARGET_INVALID`（「所属模块」必须明确）。
    **两者都给** → `parent_id` 优先（它更精确）。

    **人工调整（15.6 期 T268.3.1 · D15）**：`name` / `description` 是
    **覆盖参数**（**都可选、默认 `None`**）——
    用户在**采纳弹窗**里改了 AI 推导的值 → 传进来。
    **不传 / 传空串** → **不覆盖**（沿用草稿行的值），
    **既有调用逐字不变**（15 期 T246 的 `parent_id` / `parent_module_name` 路径）。
    """

    parent_id: int | None = None
    parent_module_name: str | None = None
    # **D15 · 人工调整**：覆盖参数（`None` / 空串 = 不覆盖）
    name: str | None = None
    description: str | None = None


class NewDraftAdoptOut(BaseModel):
    """采纳结果：草稿状态 + 新建实体的基本信息。"""

    id: int
    status: str
    adopted_entity_type: str
    adopted_entity_id: int
    entity_name: str
    label_type: str


class ImpactReviewItemIn(BaseModel):
    """评审回写的**一条**。

    **刻意不用 `Literal` 校验 `label_type`**：非法值要走服务层的 400
    `INVALID_IMPACT_REVIEW`，pydantic 校验失败会变成 422
    （与 `ChapterLinkCreate` / `NewDraftUpdateIn` 同一口径）。

    `target_name` 只是**展示用**的冗余（服务端会现查真实名字），
    前端传了省一次查询，不传也不影响。
    """

    target_type: str
    target_id: int
    label_type: str
    target_name: str | None = None


class ImpactReviewIn(BaseModel):
    """评审回写入参：一次提交一批勾选项。

    18 期 T303c：【应用变更】增可选 `confirm`（默认 `False`）与
    `confirm_fields`（仅确认指定字段）；旧 `/impact/review` 端点沿用
    `items[]`，多余字段被忽略，行为不变。
    """

    items: list[ImpactReviewItemIn] = []
    confirm: bool = False
    confirm_fields: list[str] | None = None


_IMPACT_REVIEW_WRITEBACK_FIELDS = (
    "writeback_written_fields",
    "writeback_conflicts",
    "writeback_needs_confirm",
    "writeback_model_call_count",
    # 19 期 T310b：apply 响应追加的 3 个具名字段（旧 /impact/review 仍省略）
    "writeback_provenance_count",
    "writeback_source_analysis_id",
    "writeback_truncated_fields",
)


class ImpactReviewOut(BaseModel):
    """评审回写结果。

    `reviewed_count` = 实际写入标签的条数；
    `skipped_missing` = 目标已归档 / 已删除而**跳过**的条数
    （**不是错误**——用户可能在这期间归档了某个功能）。

    18 期 T303c：【应用变更】追加 4 个顶层扁平回写字段（T303a 服务层产出）。
    旧 `/impact/review` 端点与既有极简响应契约仍只返回前两键——构造时未
    显式传 `writeback_*` 时由序列化器省略，避免既有精确 body 断言漂移；
    `match-results/apply` 显式传全键，响应包含完整回写字段。

    19 期 T310b：再追加 3 个具名字段（spec §5.1 ⑧）——
    `writeback_provenance_count`（本次写入的字段级来源行数）/
    `writeback_source_analysis_id`（有写入时的来源分析批次 id，否则 None）/
    `writeback_truncated_fields`（被 500 截断的字段名，空数组 = 未截断）。
    """

    reviewed_count: int
    skipped_missing: int
    writeback_written_fields: list[str] = Field(default_factory=list)
    writeback_conflicts: list[dict] = Field(default_factory=list)
    writeback_needs_confirm: list[dict] = Field(default_factory=list)
    writeback_model_call_count: int = 0
    writeback_provenance_count: int = 0
    writeback_source_analysis_id: int | None = None
    writeback_truncated_fields: list[str] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _omit_writeback_for_legacy_review(self, handler):
        data = handler(self)
        if not (set(_IMPACT_REVIEW_WRITEBACK_FIELDS) & self.model_fields_set):
            if isinstance(data, dict):
                for field_name in _IMPACT_REVIEW_WRITEBACK_FIELDS:
                    data.pop(field_name, None)
        return data


class ImpactSettleOut(BaseModel):
    """【结清本轮变更】的结果。

    `archived_conclusions` = 本轮被归档的结论行数；
    `cleared_labels` = 被逻辑清除的标签行数。

    **两个数字都是「本次实际动了多少」**，不是「累计多少」——
    幂等结清第二次时它们都是 0。
    """

    analysis_id: int
    settled_at: datetime
    archived_conclusions: int
    cleared_labels: int


# ---------------------------------------------------------------- 15 期 新链路


class MatchAnalysisCreate(BaseModel):
    """新链路建分析的入参（`POST /match-analyses`）。

    **不含 `template_id`**：新链路用**专属模板**（`增量分析·匹配助手·防呆`），
    前端选错模板会导致旧引擎拿 `{"match": ...}` 去校验 `{"conclusions": ...}`
    根结构 → 整章失败。模板由后端按名字取，前端**没有选择权**。

    **不含 `document_version_id`**：章节 id 已经隐含了版本（章节属于哪个
    版本是库里确定的事实），让前端再传一次版本号只会带来「两者不一致」
    的歧义。后端从章节反查版本。

    **`baseline_revision_id` 是必填**：新链路必须明确「比的是哪一版基线」
    （P1-13 裁决）——不能自动取「最新 approved」，因为用户要能明确知道
    这次比的是哪一版。
    """

    baseline_revision_id: int
    chapter_ids: list[int]


class MatchAnalysisOut(BaseModel):
    """新链路建分析的响应。

    **只回 `analysis_id` 与几个标识字段**——匹配结果要等 `scope-run` 跑完
    才产生（异步），这里返回完整记录没有意义。
    """

    analysis_id: int
    status: str
    baseline_revision_id: int
    document_id: int
    document_version_id: int
    root_chapter_ids: list[int] = []
    template_name: str | None = None


class MatchScopeRunIn(BaseModel):
    """`POST /analyses/{id}/scope-run` 的入参（15 期 T236）。

    **两个字段都可选**：
    - `chapter_ids` 省略 → 沿用建记录时存下的分析根；
    - `baseline_revision_id` 省略 → 沿用分析记录上的基线快照。
      给了但与分析记录不一致 → **400 `BASELINE_REVISION_REQUIRED`**
      （基线口径不能被一次请求悄悄改掉）。

    `progress_task_id` 由前端生成（12.9 期既有做法，`crypto.randomUUID()`）——
    后端只按它写进度，不自己生成，这样前端在**发起之前**就能开始轮询。
    """

    chapter_ids: list[int] | None = None
    baseline_revision_id: int | None = None
    progress_task_id: str | None = None


class MatchScopeRunOut(BaseModel):
    """异步匹配的启动响应（**立即返回**，不等匹配完成）。"""

    analysis_id: int
    task_id: str | None = None
    status: str


class MatchProgressLogOut(BaseModel):
    """进度的单个实体行（只读观测，不含结论内容）。"""

    index: int
    total: int
    title: str
    level: int = 1


class MatchProgressOut(BaseModel):
    """`GET /analyses/{id}/scope-progress?task_id=` 的响应。

    **任务不存在或已过期 → 404**（前端据此显示「进度不可用」并**停止轮询**，
    但**不中断**正在后台跑的匹配）。
    """

    task_id: str
    task_type: str
    status: str
    total: int
    completed: int
    current_chapter_title: str | None = None
    logs: list[MatchProgressLogOut] = []
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class MatchStatsOut(BaseModel):
    """新链路的统计条（15 期 T239 · spec §3.2）。

    **数字全部来自后端**——前端不自己算（spec §3.2 的统计条要求）。
    """

    analysis_id: int
    root_count: int
    scope_count: int
    entity_count: int
    new_count: int
    changed_count: int
    affected_count: int
    low_confidence_count: int
    discarded_count: int
    diff_degraded_count: int
    upstream_truncated: bool
    entity_truncated: bool
    graph_snapshot_missing: bool


class MatchEntityOut(BaseModel):
    """匹配结果列表里的一行（主表的 8 列数据源）。

    **主表只放 `changed` / `affected`**（AC-394）：新增类走 Tab ② 的草稿通道
    （【应用变更】只接受 `changed` / `affected`），混在主表里会被误当成"已生效"。

    `reasons` 是**模型原文**（JSON 数组）；`diff_excerpt` 是证据 JSON 字符串
    （详情抽屉②解析它）；`graph_path` 只存章节 id（前端用章节树拼可读链）。
    """

    id: int
    analysis_id: int
    root_chapter_id: int
    root_chapter_title: str | None = None
    entity_type: str
    entity_name: str
    matched_target_type: str | None = None
    matched_target_id: int | None = None
    matched_target_name: str | None = None
    category: str
    impact_level: str
    confidence: float
    reasons: list[str] = []
    diff_excerpt: str | None = None
    graph_path: list[int] | None = None
    guard_note: str | None = None
    low_confidence: bool = False
    # 17 期 T291：人工改判标识（`overridden_at` 非空即有改判痕迹）。
    # 前端据此显示【撤销改判】并收起护栏 Tag；`guard_note` 原码仍留库（R19）。
    overridden: bool = False
    guard_handled: bool = False
    created_at: datetime


class MatchEntityDetailOut(MatchEntityOut):
    """单条匹配结果的详情（详情抽屉的数据源）。

    比列表多给：`diff_excerpt` 与 `graph_path` **原样透传**（不截断），
    外加 `baseline_revision_version` / `document_version_no`（顶部提示条要用）。

    **15.5 期 T254 新增三段**（详情抽屉的「原文上下文 / AI 语义补全」两段）：

    | 字段 | 口径 |
    |---|---|
    | `raw_context` | 命中行 ±3 行的原文（表格行以 `【表头】` 开头）；**解析失败时整段透出原文** |
    | `ai_description` | 语义补全结果；**T254 留空**（T256 才补全），坏信封时为空 |
    | `ai_status` | `generated` / `unavailable` / `skipped`（T254 先写 `skipped`） |

    **读侧容错**：`context_text` 缺失或非法 JSON → 三段退化为空值，**绝不 500**。

    **15.6 期 T262 新增 5 个字段**（详情抽屉③段「原文高亮 + 候选清单」
    与④段「逐跳置信度」的数据源）：

    | 字段 | 口径 |
    |---|---|
    | `candidate_snapshot` | 本轮**候选清单**（按 `analysis_id` 查，R16）；查不到 → `[]` |
    | `hit_line_index` | **命中行在 `raw_context` 块内**的 1-based 行号（**不是**原文行号，P0-2）；定位不到 → `None` |
    | `hop_confidence` | **逐跳置信度**（与 `graph_path` **逐位对应**）；无扩散 → `None`（**不是 `[]`**，AC-443） |
    | `path_confidence_threshold` | **该行方向**的闸② 实际生效值（下游 = 配置值或 `None`；上游 = `0.50`）；**不是**行级的 `0.70` |
    | `context_lines` | 原文窗口范围（`{start, end}`，**原文**坐标系）；坏信封 → `None`（P0-1：此前根本没返回） |
    """

    baseline_revision_id: int
    baseline_revision_version: str | None = None
    document_name: str | None = None
    document_version_no: int | None = None
    raw_context: str = ""
    ai_description: str = ""
    ai_status: str = "skipped"
    # **15.6 期 T262**：详情抽屉③段 / ④段的 5 个字段
    candidate_snapshot: list[dict] = []
    hit_line_index: int | None = None
    hop_confidence: list[dict] | None = None
    path_confidence_threshold: float | None = None
    context_lines: dict | None = None


class MatchRevokeOut(BaseModel):
    """【撤销】单条匹配结果的结果（15.6 期 T265 · AC-433）。

    **为什么响应这么小**：撤销后前端要做的只是**刷新主表**（该行会消失），
    **不渲染标签对象**——响应形状与 `apply` 的 `ImpactReviewOut` 同款极简。

    | 字段 | 含义 |
    |---|---|
    | `revoked` | 恒为 `True`（失败会抛错，不会走到这里） |
    | `result_id` | 被撤销的匹配结果行 id |
    | `label_id` | 被清除的基线标签 id（审计与排障用） |
    """

    revoked: bool
    result_id: int
    label_id: int


class MatchOverrideIn(BaseModel):
    """【人工改判】入参（17 期 T291 · AC-495）。

    `target_type` 只允许 `function` / `feature_point`（服务层校验 → 400
    `INVALID_MATCH_OVERRIDE`）；`note` 可选（≤500 字，与结果行
    `override_note` 同文）。
    """

    target_type: str
    target_id: int
    note: str | None = None


class MatchOverrideOut(BaseModel):
    """【人工改判】结果（17 期 T291 · AC-495）。

    **只回结果**：前端据此把该行自动勾选（D11 是前端行为）——后端
    **不做勾选状态持久化**。
    """

    overridden: bool
    result_id: int
    target_type: str
    target_id: int
    target_name: str


class MatchOverrideRevertOut(BaseModel):
    """【撤销改判】结果（17 期 T291 · AC-502）。

    还原后的目标原样回给前端（原目标为空时三字段为 `None`）。
    """

    reverted: bool
    result_id: int
    target_type: str | None = None
    target_id: int | None = None
    target_name: str | None = None


class MatchChapterNodeOut(BaseModel):
    """章节树的一个节点（左树）。

    | 字段 | 含义 |
    |---|---|
    | `id` / `title` / `level` | 章节标识与标题 |
    | `children` | 子章节（前端自己递归渲染） |
    | `is_root` | 是否被选为本次**分析根**（`◉根` 徽标） |
    | `direction` | `downstream` / `upstream` / `None`——扩散方向与跳数 |
    | `hops` | 扩散跳数（徽标**只标跳数不标数量**，闸④） |
    | `categories` | 该章命中实体的**类别聚合**（`new` / `changed` / `affected`） |

    **类别角标是派生展示**（AC-371）：只读，点它不改变勾选状态。
    """

    id: int
    title: str
    level: int
    children: list["MatchChapterNodeOut"] = []
    is_root: bool = False
    direction: str | None = None
    hops: int = 0
    categories: list[str] = []


class MatchScopeTreeOut(BaseModel):
    """章节树响应（`GET /scope-tree`）。

    `low_confidence_threshold` **由后端下发**（spec §3.10 / P1-8 裁决）——
    前端不硬编码 0.70，否则 UI 的筛选与后端的标记会漂移。
    """

    analysis_id: int
    document_id: int
    document_version_id: int
    baseline_revision_id: int
    baseline_revision_version: str | None = None
    document_name: str | None = None
    document_version_no: int | None = None
    root_chapter_ids: list[int] = []
    chapters: list[MatchChapterNodeOut] = []
    stats: MatchStatsOut
    low_confidence_threshold: float


class MatchRunLogOut(BaseModel):
    """一条**模型运行留痕**（`llm_run_logs` 的一行，15 期 T245）。

    **它记的是「模型调用」，不是「用户操作」**：
    - 模型调用留痕 = 本轮匹配调了几次模型、耗时多久、失败没有
      （`llm_run_logs`，一条 = **一次任务**，不是一次 HTTP 调用）；
    - 用户操作审计 = 谁在何时做了什么（`audit_logs`，另一个表）。

    **表里根本没有 Prompt 正文 / 模型原文 / token 金额**——
    不是靠代码自觉，是表结构保证（`app/models/llm.py` 没有这些列）。

    `error_message` 是**已脱敏**的摘要（后端写入时就截断到 500 字符）。
    """

    id: int
    task_type: str
    provider_name: str
    model: str
    template_version: int | None = None
    call_count: int
    latency_ms: int
    status: str
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime


class MatchRunLogPageOut(BaseModel):
    """运行留痕列表的分页信封（**与 `ChangedEntityPageOut` 同款**：字段直写）。

    **不继承 `Page[...]`**：`app/incremental/schemas.py` 里既有的两个分页
    信封（`ChangedEntityPageOut` / `NewDraftPageOut`）都是**字段直写**的
    `BaseModel`——本模块保持一致，契约脚本的字段解析也才认得。
    """

    items: list[MatchRunLogOut] = []
    total: int
    page: int
    page_size: int


class MatchBatchOut(BaseModel):
    """一个**批次**（= 一次【开始分析】= 一条 `incremental_analyses`）。

    **15.5 期 T248 · spec §5.1**：批次列表是「选哪一批」的数据源——
    页面挂载时默认选**最新的 `succeeded` 批次**（AC-430）。

    | 字段 | 口径 |
    |---|---|
    | `analysis_id` | 批次 id（= 分析记录 id） |
    | `batch_no` | **后端**按同范围内 `analysis_id` 升序编号（B1、B2…）——前端不自己算 |
    | `status` | `pending` / `running` / `succeeded` / `failed`（D6 状态机） |
    | `active_count` | 该批次 `status='active'` 的结果行数（**含 `new`**） |
    | `root_count` | 分析根章节数 |
    | `error_message` | 失败原因（`succeeded` 时为 `None`） |

    **字段名是 `active_count` 不是 `entity_count`**：避免与聚合统计的
    `deduped_count` 撞义——后者是**去重后**的实体数（spec §5.1）。
    """

    analysis_id: int
    batch_no: int
    created_at: datetime
    finished_at: datetime | None = None
    status: str
    root_chapter_ids: list[int] = []
    root_count: int = 0
    active_count: int = 0
    error_code: str | None = None
    error_message: str | None = None


class MatchBatchPageOut(BaseModel):
    """批次列表的分页信封（**字段直写**，与 `MatchRunLogPageOut` 同款）。"""

    items: list[MatchBatchOut] = []
    total: int
    page: int
    page_size: int


class MatchBatchTraceOut(BaseModel):
    """累加视图里一个实体在**历史各批次**的轨迹（spec §5.2）。

    | 字段 | 口径 |
    |---|---|
    | `analysis_id` | 批次 id |
    | `batch_no` | 批次号（B1、B2…，**后端编号**，与 `/match-batches` 同一口径） |
    | `category` | 该批次对它的判定（**含 `new`**） |
    | `created_at` | 该批次结果行的落库时间 |

    **轨迹含 `new` 是 AC-412 的前提**：「B1 变更 → B2 新增 → B3 变更」
    是用户判断「这个实体到底怎么了」的唯一依据。
    """

    analysis_id: int
    batch_no: int
    category: str
    created_at: datetime


class MatchAggregateRowOut(BaseModel):
    """累加视图的一行（**跨批次去重后的代表实体**）。

    **代表行 = 该实体在范围内 `analysis_id` 最大（最新）的那一次判定**：
    类别 / 影响等级 / 置信度 / 匹配目标 / 理由全部取代表行。

    | 字段 | 口径 |
    |---|---|
    | `latest_result_id` / `latest_analysis_id` | 代表行的结果 id / 批次 id（详情抽屉按后者查） |
    | `batch_count` | 该实体在范围内出现过的批次数 |
    | `batches` | 历史轨迹（**含 `new`**） |
    | `source_document_version_label` | **【来源版本】**（D8）：`V{version_no}` |
    | `source_document_name` | 文档名（前端 Tooltip 用，**列本身展示版本**） |
    | `source_chapter_title` | 章节标题（章节改名不影响历史，现查） |

    **只读**：累加视图**不允许**勾选固化（D2）——行复选框与
    【应用变更】在前端一并禁用。
    """

    entity_type: str
    entity_name: str
    latest_result_id: int
    latest_analysis_id: int
    category: str
    impact_level: str
    confidence: float
    low_confidence: bool = False
    matched_target_type: str | None = None
    matched_target_id: int | None = None
    matched_target_name: str | None = None
    reasons: list[str] = []
    guard_note: str | None = None
    graph_path: list[int] | None = None
    source_document_id: int
    source_document_name: str | None = None
    source_document_version_id: int
    source_document_version_label: str | None = None
    source_chapter_id: int
    source_chapter_title: str | None = None
    batch_count: int = 0
    batches: list[MatchBatchTraceOut] = []


class MatchAggregateStatsOut(BaseModel):
    """累加视图的统计（**新键**，不写回 `analysis.stats`）。

    | 字段 | 口径 |
    |---|---|
    | `deduped_count` | 去重后（③ 展示过滤）的实体数（**必须等于 `total`**） |
    | `changed_count` / `affected_count` | 代表行的类别分布 |
    | `low_confidence_count` | 代表行里置信度低于阈值的行数 |
    | `batch_count` | 范围内的批次数 |
    | `deduped_from` | ① 范围内**去重前**的原始行数（**含 `new`**） |
    """

    deduped_count: int
    changed_count: int
    affected_count: int
    low_confidence_count: int
    batch_count: int
    deduped_from: int


class MatchAggregateOut(BaseModel):
    """累加视图响应（`GET /match-aggregate`）。

    **信封口径与另两个新端点一致**：`items` / `total` / `page` / `page_size`；
    `stats` 与 `low_confidence_threshold` 是**加在信封上的**两个键
    （阈值由后端下发，前端不硬编码 0.70）。
    """

    items: list[MatchAggregateRowOut] = []
    stats: MatchAggregateStatsOut
    low_confidence_threshold: float
    total: int
    page: int
    page_size: int


class MatchAnalyzedChapterOut(BaseModel):
    """一个**已分析章节**（15.5 期 T251 · spec §5.3）。

    | 字段 | 口径 |
    |---|---|
    | `chapter_id` | 章节 id（前端按 id 匹配树节点，**查不到就不标**） |
    | `batch_count` | 该章被几个**成功批次**选为分析根（口径 B） |
    | `last_analyzed_at` | 那些批次里**最晚**的时间 |

    **只统计 `status='succeeded'` 的批次**：失败批次的**结果行是 0 行**
    （整批回滚）——标「已分析」必须意味着真的产出了结果。
    """

    chapter_id: int
    batch_count: int
    last_analyzed_at: datetime


class MatchAnalyzedChapterPageOut(BaseModel):
    """已分析章节的分页信封（**字段直写**，与另两个新端点一致）。

    **本端点不分页**（spec §5.3）：一次返回全部已分析章节——
    章节树要一次性标出所有角标，分页反而要前端自己拼。
    信封仍按统一口径给（`page=1`、`page_size=len(items)`）。
    """

    items: list[MatchAnalyzedChapterOut] = []
    total: int
    page: int
    page_size: int

