"""统一错误响应。

业务错误用 `AppError` 子类表达「HTTP 状态 + 稳定 code」，响应体固定
`{"code": ..., "message": ...}`，前端只按 `code` 分支。
FastAPI 默认的 `HTTPException` 会包成 `{"detail": ...}`，与 spec 的
`{"code": "USERNAME_TAKEN"}` 不一致，所以统一在这里转换。
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    """业务错误基类：子类只需声明 status_code 与 code。"""

    # pytest 会把 `Test*` 开头的类当成测试类收集。
    # `TestPointInvalid` 等错误类正好撞上这个规则——基类上关掉，
    # 07 期新增的 `Test*` 错误类就都自动免疫。
    __test__ = False

    status_code = 400
    code = "BAD_REQUEST"

    def __init__(self, message: str | None = None, **extra: object) -> None:
        self.message = message or self.code
        self.extra = extra
        super().__init__(self.message)


class WeakPassword(AppError):
    status_code = 400
    code = "WEAK_PASSWORD"


class UsernameTaken(AppError):
    status_code = 409
    code = "USERNAME_TAKEN"


class ContactTaken(AppError):
    status_code = 409
    code = "CONTACT_TAKEN"


class InvalidCredentials(AppError):
    """AC-02：用户名不存在、密码错误、账号已删除共用这一个响应。"""

    status_code = 401
    code = "INVALID_CREDENTIALS"


class AccountDisabled(AppError):
    status_code = 403
    code = "ACCOUNT_DISABLED"


class AccountLocked(AppError):
    """AC-04：423 并带 unlock_at，前端据此显示剩余时间。"""

    status_code = 423
    code = "ACCOUNT_LOCKED"


class Unauthenticated(AppError):
    """AC-06：不带令牌或令牌无法识别。"""

    status_code = 401
    code = "UNAUTHENTICATED"


class TokenExpired(AppError):
    status_code = 401
    code = "TOKEN_EXPIRED"


class TokenRevoked(AppError):
    status_code = 401
    code = "TOKEN_REVOKED"


class InvalidResetCode(AppError):
    """联系人不存在、验证码错误或已过期，统一一个响应，不泄露账号是否存在。"""

    status_code = 400
    code = "INVALID_RESET_CODE"


class RateLimited(AppError):
    status_code = 429
    code = "RATE_LIMITED"


class Forbidden(AppError):
    """AC-27 / AC-23：已登录但没有该资源或该操作的权限。"""

    status_code = 403
    code = "FORBIDDEN"


class NotProjectMember(AppError):
    """AC-27：非项目成员访问项目内资源。"""

    status_code = 403
    code = "NOT_PROJECT_MEMBER"


class ProjectNotFound(AppError):
    """项目不存在或已归档——归档项目不再接受申请。"""

    status_code = 404
    code = "PROJECT_NOT_FOUND"


class ProjectNameRequired(AppError):
    """AC-31：项目名称必填。"""

    status_code = 400
    code = "PROJECT_NAME_REQUIRED"


class InvalidProjectName(AppError):
    """AC-31：项目名称超出 128 字符。"""

    status_code = 400
    code = "INVALID_PROJECT_NAME"


class InvalidProjectDescription(AppError):
    """AC-31：项目简介超出 500 字符。"""

    status_code = 400
    code = "INVALID_PROJECT_DESCRIPTION"


class ProjectArchived(AppError):
    """AC-32 / AC-34：归档项目只读，不允许再编辑或维护成员。"""

    status_code = 409
    code = "PROJECT_ARCHIVED"


class ReasonRequired(AppError):
    status_code = 400
    code = "REASON_REQUIRED"


class InvalidDesiredRole(AppError):
    status_code = 400
    code = "INVALID_DESIRED_ROLE"


class AlreadyProjectMember(AppError):
    status_code = 409
    code = "ALREADY_PROJECT_MEMBER"


class DuplicateApplication(AppError):
    status_code = 409
    code = "DUPLICATE_APPLICATION"


class ApplyDisabled(AppError):
    status_code = 403
    code = "APPLY_DISABLED"


class ApplicationNotFound(AppError):
    status_code = 404
    code = "APPLICATION_NOT_FOUND"


class NotApplicationOwner(AppError):
    status_code = 403
    code = "NOT_APPLICATION_OWNER"


class ApplicationNotPending(AppError):
    status_code = 409
    code = "APPLICATION_NOT_PENDING"


class InvalidRoleAssignment(AppError):
    """AC-21：审批通过时授予的角色只允许 project_admin / member / guest。"""

    status_code = 400
    code = "INVALID_ROLE_ASSIGNMENT"


class ApplyCooldown(AppError):
    """AC-22：驳回后的冷却期内再次申请，extra 带 next_available_at。"""

    status_code = 429
    code = "APPLY_COOLDOWN"


class UserNotFound(AppError):
    status_code = 404
    code = "USER_NOT_FOUND"


class InvalidStatus(AppError):
    status_code = 400
    code = "INVALID_STATUS"


class PasswordChangeRequired(AppError):
    """管理员重置密码后，改密前除改密接口外一律拒绝。"""

    status_code = 403
    code = "PASSWORD_CHANGE_REQUIRED"


class NotProjectAdmin(AppError):
    """AC-23：不是该项目管理员（系统管理员除外）。"""

    status_code = 403
    code = "NOT_PROJECT_ADMIN"


class MemberNotFound(AppError):
    """AC-37 / AC-38：目标用户不是该项目成员。"""

    status_code = 404
    code = "MEMBER_NOT_FOUND"


class LastProjectAdmin(AppError):
    """AC-37 / AC-38：项目至少保留一名项目管理员。"""

    status_code = 409
    code = "LAST_PROJECT_ADMIN"


class CannotRemoveSelf(AppError):
    """AC-38：成员不能通过成员管理移除自己。"""

    status_code = 400
    code = "CANNOT_REMOVE_SELF"


class InvalidApplicationStatus(AppError):
    """AC-41 / AC-43：申请列表的 status 筛选值不合法。"""

    status_code = 400
    code = "INVALID_APPLICATION_STATUS"


class InvalidGlobalRole(AppError):
    """AC-45：global_role 只允许 user / system_admin。"""

    status_code = 400
    code = "INVALID_GLOBAL_ROLE"


class CannotChangeOwnRole(AppError):
    """AC-45：系统管理员不能修改自己的全局角色。"""

    status_code = 400
    code = "CANNOT_CHANGE_OWN_ROLE"


class UnsupportedDocType(AppError):
    """AC-50：只接受 docx / md / txt，PDF 留待后续。"""

    status_code = 400
    code = "UNSUPPORTED_DOC_TYPE"


class DocumentTooLarge(AppError):
    """AC-50：单文件上限 10MB。"""

    status_code = 400
    code = "DOC_TOO_LARGE"


class EmptyDocument(AppError):
    """AC-50：0 字节或解析后没有任何正文。"""

    status_code = 400
    code = "EMPTY_DOCUMENT"


class DocumentParseFailed(AppError):
    """AC-52：docx 结构损坏、无法识别编码等解析失败。"""

    status_code = 400
    code = "DOCUMENT_PARSE_FAILED"


class DocumentNameTaken(AppError):
    """AC-50：同项目文档同名。"""

    status_code = 409
    code = "DOCUMENT_NAME_TAKEN"


class DocumentNotFound(AppError):
    """AC-51：文档不存在或不属于该项目。"""

    status_code = 404
    code = "DOCUMENT_NOT_FOUND"


class DocumentVersionNotFound(AppError):
    """AC-54：版本不存在或不属于该文档。"""

    status_code = 404
    code = "DOCUMENT_VERSION_NOT_FOUND"


class InvalidVersionStatus(AppError):
    """AC-54 / 55：重复确认、作废非 pending 版本。"""

    status_code = 409
    code = "INVALID_VERSION_STATUS"


class ModuleNotFound(AppError):
    """AC-62：模块不存在或不属于该项目。"""

    status_code = 404
    code = "MODULE_NOT_FOUND"


class ModuleNotEmpty(AppError):
    """AC-64：模块下还有功能，不能直接删。

    响应带 `available_actions`，前端据此弹出「迁移功能」「删除功能」两个入口。
    """

    status_code = 409
    code = "MODULE_NOT_EMPTY"


class DuplicateModuleName(AppError):
    """AC-62：同项目模块名重复。"""

    status_code = 409
    code = "DUPLICATE_MODULE_NAME"


class FunctionNotFound(AppError):
    """AC-62：功能不存在或不属于该项目。"""

    status_code = 404
    code = "FUNCTION_NOT_FOUND"


class DuplicateFunctionName(AppError):
    """AC-62：同模块功能名重复。"""

    status_code = 409
    code = "DUPLICATE_FUNCTION_NAME"


class FeaturePointNotFound(AppError):
    """AC-62：功能点不存在或不属于该项目。"""

    status_code = 404
    code = "FEATURE_POINT_NOT_FOUND"


class DuplicateFeaturePointName(AppError):
    """AC-62：同功能功能点名重复。"""

    status_code = 409
    code = "DUPLICATE_FEATURE_POINT_NAME"


class InvalidMigrateTarget(AppError):
    """AC-65：迁移目标不存在、跨项目或等于当前模块。"""

    status_code = 400
    code = "INVALID_MIGRATE_TARGET"


class TraceFieldsReadOnly(AppError):
    """AC-63：来源追溯字段只读，写接口不接受。"""

    status_code = 400
    code = "TRACE_FIELDS_READONLY"


class InvalidLabelType(AppError):
    """AC-66：标签类型不在 new/changed/affected/unchanged 之内。"""

    status_code = 400
    code = "INVALID_LABEL_TYPE"


class DuplicateLabel(AppError):
    """AC-66：同实体同快照同类型已有生效标签。"""

    status_code = 409
    code = "DUPLICATE_LABEL"


class LabelNotFound(AppError):
    """AC-67：标签不存在或不属于该项目。"""

    status_code = 404
    code = "LABEL_NOT_FOUND"


class LabelAlreadyCleared(AppError):
    """AC-67：标签已经被清除过，不能重复清除。"""

    status_code = 409
    code = "LABEL_ALREADY_CLEARED"


class ClearReasonRequired(AppError):
    """AC-67：清除标签必须给原因。"""

    status_code = 400
    code = "CLEAR_REASON_REQUIRED"


class InvalidClearReason(AppError):
    """AC-67：清除原因不在 6 类枚举之内。"""

    status_code = 400
    code = "INVALID_CLEAR_REASON"


class ClearNoteRequired(AppError):
    """AC-67：原因选「其他」时必须写备注。"""

    status_code = 400
    code = "CLEAR_NOTE_REQUIRED"


class ReviewNotFound(AppError):
    """AC-69：审核记录不存在。"""

    status_code = 404
    code = "REVIEW_NOT_FOUND"


class InvalidReviewStatus(AppError):
    """AC-69：重复审核 / 当前状态不允许该操作。"""

    status_code = 409
    code = "INVALID_REVIEW_STATUS"


class ReviewCommentRequired(AppError):
    """AC-69：驳回必须写意见。"""

    status_code = 400
    code = "REVIEW_COMMENT_REQUIRED"


class SelfApprovalForbidden(AppError):
    """AC-69：提交者不能审核自己的提交。"""

    status_code = 403
    code = "SELF_APPROVAL_FORBIDDEN"


class SnapshotNotFound(AppError):
    """AC-70：快照不存在或不属于该项目。"""

    status_code = 404
    code = "SNAPSHOT_NOT_FOUND"


class SnapshotReferenced(AppError):
    """AC-72：快照被引用，禁止删除。

    响应带 `refs`，前端据此提示「这份快照被 N 处引用，清理前请先解除引用」。
    `refs` 的来源不止标签——增量分析（以及后续的测试点、用例、报告）
    同样会引用快照，各来源由 `app/baselines/references.py` 分别解析。
    """

    status_code = 409
    code = "SNAPSHOT_REFERENCED"


class IncrementalAnalysisNotFound(AppError):
    """AC-81：分析记录不存在或不属于该项目。"""

    status_code = 404
    code = "INCREMENTAL_ANALYSIS_NOT_FOUND"


class BaselineRevisionRequired(AppError):
    """AC-78：发起分析必须指定一份审核通过的基线快照。"""

    status_code = 400
    code = "BASELINE_REVISION_REQUIRED"


class NoActiveDocumentVersion(AppError):
    """AC-78：文档版本不存在或不属于该项目。"""

    status_code = 400
    code = "NO_ACTIVE_DOCUMENT_VERSION"


class DocumentVersionNotAnalyzable(AppError):
    """AC-78：文档版本存在但不是生效版本，无法比对。"""

    status_code = 400
    code = "DOCUMENT_VERSION_NOT_ANALYZABLE"


class TemplateNotFound(AppError):
    """AC-78：提示词模板不存在。"""

    status_code = 404
    code = "TEMPLATE_NOT_FOUND"


class TemplateDisabled(AppError):
    """AC-78：提示词模板已停用。"""

    status_code = 409
    code = "TEMPLATE_DISABLED"


class InvalidSplitGranularity(AppError):
    """AC-78：本期只支持 `chapter` 切分粒度。"""

    status_code = 400
    code = "INVALID_SPLIT_GRANULARITY"


class LLMCallFailed(AppError):
    """AC-81：模型调用抛错，整次分析置为 failed。

    同步执行下立即返回 502，不让前端干等；第二期接后台队列后
    同一错误码仍可用于标记失败原因。
    """

    status_code = 502
    code = "LLM_CALL_FAILED"


class LLMOutputInvalid(AppError):
    """AC-81：模型返回不是合法 JSON，或缺少 `conclusions` 字段。"""

    status_code = 502
    code = "LLM_OUTPUT_INVALID"


class LLMTimeout(LLMCallFailed):
    """12.10 期 T181.5：调用大模型**超时**（504）。

    **为什么单独一个错误码**：超时与「模型返回了坏内容」要区别对待——
    超时是**可重试**的瞬时故障（网络波动 / 供应商排队 / 并发限流），
    用户看到「分析超时，请稍后重试」比看到「模型输出不合法」有用得多。

    **为什么继承 `LLMCallFailed`**：它本来就是「模型调不动」的一种，
    继承后既有的 `except LLMCallFailed` 全部照旧工作（不必逐处改），
    只有需要区分「超时」的地方才看 `code`。
    """

    status_code = 504
    code = "LLM_TIMEOUT"


class LLMRateLimited(LLMCallFailed):
    """12.10 期 T181.5：调用大模型被**限流**（429）。

    与超时同族：都是「稍后重试」而不是「你的用法错了」。
    同样继承 `LLMCallFailed`（见 `LLMTimeout` 的说明）。
    """

    status_code = 429
    code = "LLM_RATE_LIMITED"


class LLMQuotaExceeded(LLMCallFailed):
    """大模型账户**余额 / 额度不足**（402）。

    **为什么单独一个错误码**：额度耗尽既不是「网络抖了」也不是「模型返回坏内容」，
    重试再多次也不会好——用户唯一能做的是充值或重置额度。

    真实事故：MiniMax 余额不足时返回 `base_resp.status_code=1008`
    （必要时包在 HTTP 200 里）。旧实现只校验 `choices`，于是被读成
    「模型输出不合法」，甚至在 Mock 兜底时显示成「识别 0 条」——
    提示完全不可行动。

    继承 `LLMCallFailed`：既有 `except LLMCallFailed` 全部照旧工作，
    只有需要区分「额度」的地方才看 `code`（同 `LLMTimeout` / `LLMRateLimited`）。
    """

    status_code = 402
    code = "LLM_QUOTA_EXCEEDED"


class InvalidChapterLink(AppError):
    """AC-87：补链目标二选一不满足、章节不属该版本或引用自身。"""

    status_code = 400
    code = "INVALID_CHAPTER_LINK"


class DuplicateChapterLink(AppError):
    """AC-87：同一源章节同类型同目标的链接已存在。"""

    status_code = 409
    code = "DUPLICATE_CHAPTER_LINK"


class ChapterLinkNotFound(AppError):
    """引用边不存在，或不属于该文档版本。"""

    status_code = 404
    code = "CHAPTER_LINK_NOT_FOUND"


class ChapterLinkAlreadyVoided(AppError):
    """14 期 AC-339：引用边已被作废，再次作废。

    **为什么不给 200**：用户点了「删除」却什么都没发生，是困惑的来源。
    作废是**幂等**的语义，但幂等不等于「静默成功」——
    明确告诉调用方「它已经是 voided 状态了」比假装成功更有用。
    """

    status_code = 409
    code = "CHAPTER_LINK_ALREADY_VOIDED"


class ChapterLinkFieldNotEditable(AppError):
    """14 期 AC-341：试图编辑不允许编辑的字段。

    **只有关系类型可编辑**——源章节 / 目标章节 / 置信度都不可改。
    两端章节错了应该**作废后重新新增**（那是另一条边，不是同一条边改了类型）。
    """

    status_code = 400
    code = "CHAPTER_LINK_FIELD_NOT_EDITABLE"


class ChapterLinkAnalyzeFailed(AppError):
    """AI 分析引用关系失败（模型调不动或返回结构不合法）。"""

    status_code = 502
    code = "CHAPTER_LINK_ANALYZE_FAILED"


class ChapterLinkAnalyzeEmpty(AppError):
    """该文档版本没有可分析的章节正文。"""

    status_code = 400
    code = "CHAPTER_LINK_ANALYZE_EMPTY"


class SecondPassNotReady(AppError):
    """AC-88：第一遍还没成功，不能跑第二遍。"""

    status_code = 409
    code = "SECOND_PASS_NOT_READY"


class SecondPassTemplateMissing(AppError):
    """AC-88：第二遍模板不存在或已停用。"""

    status_code = 409
    code = "SECOND_PASS_TEMPLATE_MISSING"


class SecondPassConflictsPending(AppError):
    """AC-94：仍有待人工裁决的冲突，禁止重跑第二遍。"""

    status_code = 409
    code = "SECOND_PASS_CONFLICTS_PENDING"


class ApplyNotReady(AppError):
    """AC-102：第二遍还没成功，不能应用产出。"""

    status_code = 409
    code = "APPLY_NOT_READY"


class ApplyConflictsPending(AppError):
    """AC-102：仍有待裁决冲突，必须先裁决再应用产出。"""

    status_code = 409
    code = "APPLY_CONFLICTS_PENDING"


class ApplyNoLabelableTarget(AppError):
    """AC-102：没有可落标签的 changed / affected 目标。"""

    status_code = 409
    code = "APPLY_NO_LABELABLE_TARGET"


class ConflictNotFound(AppError):
    """AC-93：冲突不存在或不属于该分析。"""

    status_code = 404
    code = "CONFLICT_NOT_FOUND"


class ConflictAlreadyResolved(AppError):
    """AC-93：冲突已确认 / 已驳回，不能重复裁决。"""

    status_code = 409
    code = "CONFLICT_ALREADY_RESOLVED"


class InvalidConflictResolution(AppError):
    """AC-93：`decision` 非法，或 `confirmed` 缺 `label_type` / `rejected` 带了 `label_type`。"""

    status_code = 400
    code = "INVALID_CONFLICT_RESOLUTION"


class LLMProviderNotFound(AppError):
    """AC-113：大模型配置不存在。"""

    status_code = 404
    code = "LLM_PROVIDER_NOT_FOUND"


class LLMProviderNameTaken(AppError):
    """AC-113：大模型配置名重复。"""

    status_code = 409
    code = "LLM_PROVIDER_NAME_TAKEN"


class LLMProviderInvalid(AppError):
    """AC-113：URL / Key / 模型名 / 超时非法。"""

    status_code = 400
    code = "LLM_PROVIDER_INVALID"


class LLMConfigInvalid(AppError):
    """AC-113：密文无法解密（主密钥不对或密文被改）。

    消息固定，不含密文也不含明文——解密失败时原始异常里可能带密文片段。
    """

    status_code = 500
    code = "LLM_CONFIG_INVALID"


class PromptTemplateNotFound(AppError):
    """AC-115：提示词模板不存在。"""

    status_code = 404
    code = "PROMPT_TEMPLATE_NOT_FOUND"


class PromptTemplateInvalid(AppError):
    """AC-115：Prompt 为空 / 超长 / status 非法。"""

    status_code = 400
    code = "PROMPT_TEMPLATE_INVALID"


class PromptTemplateNameTaken(AppError):
    """AC-115：同 task_type 下模板名重复。"""

    status_code = 409
    code = "PROMPT_TEMPLATE_NAME_TAKEN"


# ------------------------------------------------- 从文档推导基线（AC-122~131）


class BaselineDeriveNotFound(AppError):
    """AC-122：推导记录不存在或不属于该项目。"""

    status_code = 404
    code = "BASELINE_DERIVE_NOT_FOUND"


class BaselineDeriveStatusInvalid(AppError):
    """AC-122：推导未成功（或候选已决策），当前状态不允许该操作。"""

    status_code = 409
    code = "BASELINE_DERIVE_STATUS_INVALID"


class AdoptTargetInvalid(AppError):
    """AC-127：`reuse` 的目标不是同类型、同层级的实体。"""

    status_code = 400
    code = "ADOPT_TARGET_INVALID"


class AdoptAlreadyDecided(AppError):
    """AC-127：候选已被采纳或跳过，不能重复决策。"""

    status_code = 409
    code = "ADOPT_ALREADY_DECIDED"


class AdoptCandidateNotFound(AppError):
    """AC-127：候选不存在或不属于该次推导。"""

    status_code = 404
    code = "ADOPT_CANDIDATE_NOT_FOUND"


# ------------------------------------------------- 分点审核（AC-132~140）


class InvalidReviewItem(AppError):
    """AC-132：逐项决策里的 `entity_type` 非法。"""

    status_code = 400
    code = "INVALID_REVIEW_ITEM"


class InvalidReviewDecision(AppError):
    """AC-132：逐项决策里的 `decision` 非法。"""

    status_code = 400
    code = "INVALID_REVIEW_DECISION"


class ReviewItemNotFound(AppError):
    """AC-132：实体不存在或不属于该项目。"""

    status_code = 404
    code = "REVIEW_ITEM_NOT_FOUND"


class ReviewItemCommentRequired(AppError):
    """AC-132：驳回条目必须填意见。"""

    status_code = 400
    code = "REVIEW_ITEM_COMMENT_REQUIRED"


class EmptyReviewApproval(AppError):
    """AC-133：一条都没通过，不允许生成空快照。"""

    status_code = 409
    code = "EMPTY_REVIEW_APPROVAL"


# ------------------------------------------------- 测试点分析（AC-141~158）


class TestPointAnalysisNotFound(AppError):
    """AC-141：生成记录不存在或不属于该项目。"""

    status_code = 404
    code = "TEST_POINT_ANALYSIS_NOT_FOUND"


class TestPointNotFound(AppError):
    """AC-141：测试点不存在或不属于该项目。"""

    status_code = 404
    code = "TEST_POINT_NOT_FOUND"


class TestPointTemplateInvalid(AppError):
    """AC-156：模板不存在、已停用或 `task_type` 不是 `test_point`。"""

    status_code = 400
    code = "TEST_POINT_TEMPLATE_INVALID"


class TestPointInputEmpty(AppError):
    """AC-142：生效标签与增量结论都没有——没有输入就没有依据，不许发起。"""

    status_code = 400
    code = "TEST_POINT_INPUT_EMPTY"


class TestPointTargetNotFound(AppError):
    """AC-141：章节 / 目标不存在或不属于本项目。"""

    status_code = 400
    code = "TEST_POINT_TARGET_NOT_FOUND"


class TestPointReviewStateInvalid(AppError):
    """AC-147：已评审过的测试点不能重复评审。"""

    status_code = 409
    code = "TEST_POINT_REVIEW_STATE_INVALID"


class TestPointAnalysisHasApproved(AppError):
    """AC-141：这次生成已产出评审通过的测试点，不允许连带删除。"""

    status_code = 409
    code = "TEST_POINT_ANALYSIS_HAS_APPROVED"


class TestPointInvalid(AppError):
    """AC-145：模型输出结构不合法，或请求里带了不可改的字段。"""

    status_code = 400
    code = "TEST_POINT_INVALID"


class TestPointTargetOutOfBaseline(AppError):
    """AC-144：模型给的目标不在本次输入清单内——**丢弃码**，不是 HTTP 错误。

    与 05 的越界丢弃同一口径：模型猜出来的 id 一律丢，
    不静默写入脏数据。记在 `stats.discarded` 里。
    """

    status_code = 400
    code = "TEST_POINT_TARGET_OUT_OF_BASELINE"


# ------------------------------------------------- 测试用例分析（AC-159~180）


class TestCaseAnalysisNotFound(AppError):
    """AC-159：生成记录不存在或不属于该项目。"""

    status_code = 404
    code = "TEST_CASE_ANALYSIS_NOT_FOUND"


class TestCaseNotFound(AppError):
    """AC-168：用例不存在或不属于该项目。"""

    status_code = 404
    code = "TEST_CASE_NOT_FOUND"


class TestCaseTemplateInvalid(AppError):
    """AC-160：模板不存在、已停用或 `task_type` 不是 `test_case`。"""

    status_code = 400
    code = "TEST_CASE_TEMPLATE_INVALID"


class TestCaseInputEmpty(AppError):
    """AC-161：筛选后没有可用的已评审测试点——没有依据，不许发起。"""

    status_code = 400
    code = "TEST_CASE_INPUT_EMPTY"


class TestCasePointNotFound(AppError):
    """AC-160：指定测试点不存在、不属于本项目或未评审通过（严格校验）。"""

    status_code = 400
    code = "TEST_CASE_POINT_NOT_FOUND"


class TestCaseInvalid(AppError):
    """AC-163~165：模型输出结构不合法（整次失败）或请求带了不可改字段。"""

    status_code = 400
    code = "TEST_CASE_INVALID"


class TestCaseStepInvalid(AppError):
    """AC-169：步骤数组不合法（空 / action 为空 / 超过 100 步）。"""

    status_code = 400
    code = "TEST_CASE_STEP_INVALID"


class TestCaseReviewStateInvalid(AppError):
    """AC-167：已评审过的用例不能重复评审。"""

    status_code = 409
    code = "TEST_CASE_REVIEW_STATE_INVALID"


class TestCaseAnalysisHasApproved(AppError):
    """AC-170：这次生成已产出评审通过的用例，不允许连带删除。"""

    status_code = 409
    code = "TEST_CASE_ANALYSIS_HAS_APPROVED"


class AutomationScanPathInvalid(AppError):
    """AC-182：扫描目录越界 / 是绝对路径 / 含 `..` 穿越 / 不存在。

    这是**安全红线**：扫描目录必须落在 `AUTOMATION_ROOT` 内，
    否则 `POST /scan` 就是一个任意文件读取漏洞。
    """

    status_code = 400
    code = "AUTOMATION_SCAN_PATH_INVALID"


class AutomationScanTooLarge(AppError):
    """AC-183：扫描的文件数超过上限（默认 2000），避免误扫整个磁盘。"""

    status_code = 400
    code = "AUTOMATION_SCAN_TOO_LARGE"


class AutomationAssetNotFound(AppError):
    """AC-184：资产不存在或不属于该项目。"""

    status_code = 404
    code = "AUTOMATION_ASSET_NOT_FOUND"


class AutomationAssetInvalid(AppError):
    """AC-184：入库参数不合法（框架非法 / 路径为空）。"""

    status_code = 400
    code = "AUTOMATION_ASSET_INVALID"


class AutomationFrameworkNotExecutable(AppError):
    """AC-187：选了 Playwright 资产要执行——本期只执行 Pytest。"""

    status_code = 400
    code = "AUTOMATION_FRAMEWORK_NOT_EXECUTABLE"


class AutomationRunNotFound(AppError):
    """AC-191：执行记录不存在或不属于该项目。"""

    status_code = 404
    code = "AUTOMATION_RUN_NOT_FOUND"


class AutomationRunInputEmpty(AppError):
    """AC-187：`asset_ids` 为空——没有资产可执行。"""

    status_code = 400
    code = "AUTOMATION_RUN_INPUT_EMPTY"


class AutomationExecFailed(AppError):
    """AC-185：执行器启动失败（进程拉不起来）。"""

    status_code = 500
    code = "AUTOMATION_EXEC_FAILED"


class ProcessBaselineNotFound(AppError):
    """AC-198：场景不存在或不属于该项目。"""

    status_code = 404
    code = "PROCESS_BASELINE_NOT_FOUND"


class ProcessBaselineInvalid(AppError):
    """AC-201：场景本身不合法。

    覆盖：名称为空 / 超长、非法 `status` / `source_type`、
    没有可提交审核的场景、文档推导来源三元组不自洽或缺失。
    """

    status_code = 400
    code = "PROCESS_BASELINE_INVALID"


class ProcessBaselineDuplicateName(AppError):
    """AC-198：同项目已有同名场景。"""

    status_code = 409
    code = "PROCESS_BASELINE_DUPLICATE_NAME"


class ProcessBaselineStepInvalid(AppError):
    """AC-199：步骤数组不合法（空 / `action` 为空 / 超过 100 步）。

    与 08 的 `TestCaseStepInvalid` 同一语义、同一「整组拒」口径，
    但用**独立的错误码**——两套基线是两个子系统，前端要能分开处理。
    """

    status_code = 400
    code = "PROCESS_BASELINE_STEP_INVALID"


class ProcessBaselineLinkInvalid(AppError):
    """AC-200：关联不合法。

    覆盖：`target_type` 非法、目标不存在 / 不属于本项目 / 已归档、
    同一次提交里重复关联同一目标。
    """

    status_code = 400
    code = "PROCESS_BASELINE_LINK_INVALID"


class ProcessBaselineRevisionNotFound(AppError):
    """AC-205：快照不存在或不属于该项目。"""

    status_code = 404
    code = "PROCESS_BASELINE_REVISION_NOT_FOUND"


class ProcessBaselineReviewStatusInvalid(AppError):
    """AC-206：快照状态不允许当前操作（对已通过 / 已驳回的快照再审核）。"""

    status_code = 409
    code = "PROCESS_BASELINE_REVIEW_STATUS_INVALID"


class ProcessBaselineInReview(AppError):
    """AC-204：项目内已有审核中的快照。

    两种触发：① 重复提交审核；② **审核期间编辑场景被锁定**——
    提交即冻结的前提是「提交后不能改」，否则冻结内容会漂移（spec §3.8）。
    """

    status_code = 409
    code = "PROCESS_BASELINE_IN_REVIEW"


# ------------------------------------- 变更波及分析（13 期 AC-313）


class GuestNotAllowed(AppError):
    """AC-313：访客访问变更波及分析的任一端点。

    **为什么不用 `NOT_PROJECT_MEMBER` 兜底**：访客**是**项目成员
    （`role='guest'`），`ensure_member` 会放行。用「不是成员」的码兜底
    文案不准确——它是「角色受限」，不是「不是成员」。

    与 `NotProjectMember` 分开的另一个理由：**不区分会泄露项目是否存在**。
    非成员访问不存在的项目是 404，访问存在但受限的项目是 403——
    同一个码会把「项目存在」这件事说出去。
    """

    status_code = 403
    code = "GUEST_NOT_ALLOWED"


class InvalidImpactReview(AppError):
    """AC-314：评审回写的标签类型非法（`unchanged` / `new` / 乱写的值）。

    **为什么单独一个码**：产出段写标签时抛的是 `ValueError`（不是 HTTP 错误），
    但评审回写是**接口层**的动作——前端传了 `unchanged` 是用户的输入问题，
    该给 400 + 稳定 code，而不是 500。
    """

    status_code = 400
    code = "INVALID_IMPACT_REVIEW"


# ------------------------------------- new 实体草稿（13 期 AC-318~AC-321）


class NewDraftNotFound(AppError):
    """AC-318：草稿不存在，或不属于该项目。"""

    status_code = 404
    code = "NEW_DRAFT_NOT_FOUND"


class NewDraftNotEditable(AppError):
    """AC-318：草稿已被采纳 / 已丢弃，不可再编辑或丢弃。"""

    status_code = 409
    code = "NEW_DRAFT_NOT_EDITABLE"


class NewDraftDuplicate(AppError):
    """AC-319：采纳时目标父级下已有同名实体。"""

    status_code = 409
    code = "NEW_DRAFT_DUPLICATE"


# ------------------------------------- 新链路·匹配（15 期 T235）
#
# **只加 400 / 404 两个码**：409 语义（`DUPLICATE_LABEL`）复用既有码，
# 前端的 `client.ts` 错误码映射不需要为新链路新增 409 条目。


class MatchInputEmpty(AppError):
    """15 期：没勾章节就发起匹配——没有输入就没有依据，不许发起。"""

    status_code = 400
    code = "MATCH_INPUT_EMPTY"


class MatchChapterNotFound(AppError):
    """15 期：章节不存在、不属于该项目，或不属于生效的文档版本。"""

    status_code = 404
    code = "MATCH_CHAPTER_NOT_FOUND"


# ------------------------------------- 17 期 T291：人工改判
#
# 只加两个**新码**（既有码零改动，AC-496）：400 目标校验失败 / 409 无改判痕迹。


class InvalidMatchOverride(AppError):
    """17 期 AC-495：改判目标非法（类型错 / 不存在 / 跨项目 / 跨版本 / 已归档）。"""

    status_code = 400
    code = "INVALID_MATCH_OVERRIDE"


class MatchOverrideMissing(AppError):
    """17 期 AC-502：撤销改判时该行没有改判痕迹（不静默成功）。"""

    status_code = 409
    code = "MATCH_OVERRIDE_MISSING"


def install_error_handlers(app: FastAPI) -> None:
    """把 AppError 统一渲染成 {"code","message",**extra}。"""

    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, **exc.extra},
        )


__all__ = [
    "AccountDisabled",
    "AccountLocked",
    "AdoptAlreadyDecided",
    "AdoptCandidateNotFound",
    "AdoptTargetInvalid",
    "AlreadyProjectMember",
    "AppError",
    "ApplyConflictsPending",
    "ApplyNoLabelableTarget",
    "ApplyNotReady",
    "ApplicationNotFound",
    "ApplicationNotPending",
    "ApplyCooldown",
    "ApplyDisabled",
    "AutomationAssetInvalid",
    "AutomationAssetNotFound",
    "AutomationExecFailed",
    "AutomationFrameworkNotExecutable",
    "AutomationRunInputEmpty",
    "AutomationRunNotFound",
    "AutomationScanPathInvalid",
    "AutomationScanTooLarge",
    "BaselineDeriveNotFound",
    "BaselineDeriveStatusInvalid",
    "BaselineRevisionRequired",
    "CannotChangeOwnRole",
    "CannotRemoveSelf",
    "ChapterLinkAnalyzeEmpty",
    "ChapterLinkAnalyzeFailed",
    "ChapterLinkAlreadyVoided",
    "ChapterLinkFieldNotEditable",
    "ChapterLinkNotFound",
    "ClearNoteRequired",
    "ClearReasonRequired",
    "ConflictAlreadyResolved",
    "ConflictNotFound",
    "ContactTaken",
    "DocumentParseFailed",
    "DocumentTooLarge",
    "DocumentVersionNotAnalyzable",
    "DuplicateApplication",
    "DuplicateChapterLink",
    "DuplicateFeaturePointName",
    "DuplicateFunctionName",
    "DuplicateLabel",
    "DuplicateModuleName",
    "EmptyDocument",
    "EmptyReviewApproval",
    "FeaturePointNotFound",
    "Forbidden",
    "FunctionNotFound",
    "GuestNotAllowed",
    "IncrementalAnalysisNotFound",
    "InvalidApplicationStatus",
    "InvalidChapterLink",
    "InvalidClearReason",
    "InvalidConflictResolution",
    "InvalidCredentials",
    "InvalidDesiredRole",
    "InvalidGlobalRole",
    "InvalidImpactReview",
    "InvalidLabelType",
    "InvalidMatchOverride",
    "InvalidMigrateTarget",
    "InvalidProjectDescription",
    "InvalidProjectName",
    "InvalidResetCode",
    "InvalidReviewDecision",
    "InvalidReviewItem",
    "InvalidReviewStatus",
    "InvalidRoleAssignment",
    "InvalidSplitGranularity",
    "InvalidStatus",
    "InvalidVersionStatus",
    "LLMCallFailed",
    "LLMConfigInvalid",
    "LLMOutputInvalid",
    "LLMProviderInvalid",
    "LLMProviderNameTaken",
    "LLMProviderNotFound",
    "LLMQuotaExceeded",
    "LLMRateLimited",
    "LLMTimeout",
    "LabelAlreadyCleared",
    "LabelNotFound",
    "LastProjectAdmin",
    "MemberNotFound",
    "MatchChapterNotFound",
    "MatchInputEmpty",
    "MatchOverrideMissing",
    "ModuleNotEmpty",
    "ModuleNotFound",
    "NewDraftDuplicate",
    "NewDraftNotEditable",
    "NewDraftNotFound",
    "NoActiveDocumentVersion",
    "NotApplicationOwner",
    "NotProjectAdmin",
    "NotProjectMember",
    "PasswordChangeRequired",
    "ProjectArchived",
    "ProjectNameRequired",
    "ProjectNotFound",
    "PromptTemplateInvalid",
    "PromptTemplateNameTaken",
    "PromptTemplateNotFound",
    "ProcessBaselineDuplicateName",
    "ProcessBaselineInReview",
    "ProcessBaselineInvalid",
    "ProcessBaselineLinkInvalid",
    "ProcessBaselineNotFound",
    "ProcessBaselineReviewStatusInvalid",
    "ProcessBaselineRevisionNotFound",
    "ProcessBaselineStepInvalid",
    "RateLimited",
    "ReasonRequired",
    "ReviewCommentRequired",
    "ReviewItemCommentRequired",
    "ReviewItemNotFound",
    "ReviewNotFound",
    "SelfApprovalForbidden",
    "SecondPassConflictsPending",
    "SecondPassNotReady",
    "SecondPassTemplateMissing",
    "SnapshotNotFound",
    "SnapshotReferenced",
    "TemplateDisabled",
    "TemplateNotFound",
    "TestCaseAnalysisHasApproved",
    "TestCaseAnalysisNotFound",
    "TestCaseInputEmpty",
    "TestCaseInvalid",
    "TestCaseNotFound",
    "TestCasePointNotFound",
    "TestCaseReviewStateInvalid",
    "TestCaseStepInvalid",
    "TestCaseTemplateInvalid",
    "TestPointAnalysisHasApproved",
    "TestPointAnalysisNotFound",
    "TestPointInputEmpty",
    "TestPointInvalid",
    "TestPointNotFound",
    "TestPointReviewStateInvalid",
    "TestPointTargetNotFound",
    "TestPointTargetOutOfBaseline",
    "TestPointTemplateInvalid",
    "TokenExpired",
    "TokenRevoked",
    "TraceFieldsReadOnly",
    "Unauthenticated",
    "UnsupportedDocType",
    "UserNotFound",
    "UsernameTaken",
    "WeakPassword",
    "install_error_handlers",
]
