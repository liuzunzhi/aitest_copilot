"""18 期 T303a · 【应用变更】字段级回写（AC-516 后端段）。

覆盖四口径（B1=C / B-2 / B-3 / B-4）与 R40/R42：
- 四字段白名单只写变更字段；13393 样例（功能 / 功能点写 constraints）；
- 归一化比较：相同去重、不同 409 整批不写；首次 confirm=false 不写；
- confirm=true 后 function_desc 覆盖、其余三字段换行追加（逐行去重）；
- 新 revision（submitted / force_new / structure_json 留空 / approve 冻结）；
- 回写 + 标签 + revision 同事务；双审计并存；function version_no +1；
- 抽取 ≤1 次/apply（0 变更 0 次、失败/非法整批不写、不重试、不记原响应）；
- 权限：成员可写 / 访客 403。
"""

import json
import logging
import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.baselines import service as baseline_service
from app.common.errors import (
    AppError,
    DuplicateLabel,
    GuestNotAllowed,
    InvalidImpactReview,
    LLMCallFailed,
    LLMOutputInvalid,
)
from app.incremental import apply as apply_engine
from app.incremental import service as inc_service
from app.llm.mock import MockProvider
from app.models.baseline import (
    BaselineFunction,
    BaselineLabel,
    BaselineRevision,
)
from app.models.incremental import IncrementalMatchResult
from app.models.system import AuditLog
from tests.incremental import helpers as H


def _setup(db: Session, *, point: bool = True):
    """建一条可直接 apply 的链路：项目 + 管理员 + 功能（+ 功能点）+ 分析。"""
    chain = H.build_chain(
        db, chapters=[("1 登录", "账号密码登录。")], with_function=False
    )
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"回写模块-{uuid.uuid4().hex[:6]}",
        function_name="登录失败",
        point_name="传输层" if point else None,
    )
    analysis = H.make_analysis(db, chain)
    db.flush()
    return chain, analysis, structure["function"], structure["point"]


def _context(raw_context: str) -> str:
    return json.dumps(
        {
            "raw_context": raw_context,
            "context_lines": {"start": 1, "end": 3},
            "ai_description": "",
            "ai_status": "skipped",
            "ai_model": None,
        },
        ensure_ascii=False,
    )


def _diff(added: str, removed: str) -> str:
    return json.dumps(
        {
            "diff_source": "available",
            "hunks": [
                {"kind": "removed", "lines": [removed], "old_start": 1, "new_start": 0},
                {"kind": "added", "lines": [added], "old_start": 0, "new_start": 1},
            ],
            "segments": [],
            "degraded": False,
            "degraded_reason": None,
            "old_line_count": 1,
            "new_line_count": 1,
            "added_count": 1,
            "removed_count": 1,
            "summary": "变更",
        },
        ensure_ascii=False,
    )


def _seed_match(
    db: Session,
    chain: dict,
    analysis,
    *,
    target_type: str,
    target_id: int,
    entity_name: str,
    category: str = "changed",
    raw_context: str = "",
    diff_excerpt: str | None = None,
) -> IncrementalMatchResult:
    row = IncrementalMatchResult(
        analysis_id=analysis.id,
        root_chapter_id=chain["chapters"][0].id,
        entity_type=target_type,
        entity_name=entity_name,
        matched_target_type=target_type,
        matched_target_id=target_id,
        category=category,
        impact_level="medium",
        confidence=Decimal("0.90"),
        reasons=["造数"],
        diff_excerpt=diff_excerpt,
        context_text=_context(raw_context),
        status="active",
    )
    db.add(row)
    db.flush()
    return row


def _item(target_type: str, target_id: int, label_type: str = "changed") -> dict:
    return {
        "target_type": target_type,
        "target_id": target_id,
        "label_type": label_type,
    }


def _provider(payload) -> MockProvider:
    content = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return MockProvider(queue=[content])


def _run(
    db: Session,
    chain: dict,
    analysis,
    items: list[dict],
    provider,
    **kwargs,
):
    outcome = inc_service.apply_match_results(
        db,
        project_id=chain["project"].id,
        analysis=analysis,
        actor=chain["admin"],
        items=items,
        provider=provider,
        **kwargs,
    )
    db.flush()
    return outcome


def _count(db: Session, model, *where) -> int:
    return int(
        db.scalar(select(func.count()).select_from(model).where(*where)) or 0
    )


def _audits(db: Session, action: str) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.action == action)
            .order_by(AuditLog.id)
        ).all()
    )


# ---------------------------------------------------------------- 四字段映射


def test_ac_516_writeback_four_fields_only_changed_and_both_audits(db: Session):
    """功能 + 功能点：只写模型给出的变更字段；双审计并存；version_no +1。"""
    chain, analysis, function, point = _setup(db, point=True)
    function.expected_results = "原有预期结果"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
        raw_context="同一账号连续失败5次锁定15分钟",
        diff_excerpt=_diff(
            "同一账号连续失败5次锁定15分钟", "同一账号连续失败3次锁定10分钟"
        ),
    )
    _seed_match(
        db,
        chain,
        analysis,
        target_type="feature_point",
        target_id=point.id,
        entity_name="传输层",
        raw_context="全站启用HTTPS并强制跳转",
        diff_excerpt=_diff("全站启用HTTPS并强制跳转", "仅登录页启用HTTPS"),
    )
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {
                    "constraints": "同一账号连续失败5次锁定15分钟",
                    "function_desc": "账号密码登录功能",
                    # T306：`api_info` 只收四段结构（契约与判据同源）
                    "api_info": (
                        "接口路径：/api/auth/login\n"
                        "请求方式：POST\n"
                        "请求数据：username、password\n"
                        "返回数据：code、data"
                    ),
                },
            },
            {
                "target_type": "feature_point",
                "target_id": point.id,
                "fields": {"constraints": "全站启用HTTPS并强制跳转"},
            },
        ]
    )

    outcome = _run(
        db,
        chain,
        analysis,
        [
            _item("function", function.id),
            _item("feature_point", point.id),
        ],
        provider,
    )

    assert len(provider.calls) == 1, "多目标只允许 1 次聚合抽取"
    prompt = provider.calls[0]
    for field_name in ("constraints", "expected_results", "function_desc", "api_info"):
        assert field_name in prompt.system
    assert "同一账号连续失败5次锁定15分钟" in prompt.user
    assert "全站启用HTTPS并强制跳转" in prompt.user
    assert "仅登录页启用HTTPS" in prompt.user

    db.refresh(function)
    db.refresh(point)
    assert function.constraints == "同一账号连续失败5次锁定15分钟"
    assert function.function_desc == "账号密码登录功能"
    assert function.api_info == (
        "接口路径：/api/auth/login\n"
        "请求方式：POST\n"
        "请求数据：username、password\n"
        "返回数据：code、data"
    )
    assert function.expected_results == "原有预期结果"
    assert function.version_no == 2
    assert point.constraints == "全站启用HTTPS并强制跳转"
    assert not hasattr(point, "version_no")

    assert outcome.reviewed_count == 2
    assert outcome.writeback_model_call_count == 1
    assert outcome.writeback_written_fields == [
        "constraints",
        "function_desc",
        "api_info",
    ]
    assert outcome.writeback_conflicts == []
    assert outcome.writeback_needs_confirm == []
    assert outcome.revision_id is not None

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id
        )
    ).all()
    assert {row.category for row in rows} == {"changed"}

    labels = db.scalars(
        select(BaselineLabel).where(
            BaselineLabel.revision_id == outcome.revision_id,
            BaselineLabel.status == "active",
        )
    ).all()
    assert {(row.target_type, row.target_id) for row in labels} == {
        ("function", function.id),
        ("feature_point", point.id),
    }

    revision = db.get(BaselineRevision, outcome.revision_id)
    assert revision is not None
    assert revision.status == "submitted"
    assert revision.version_no is None
    assert revision.structure_json is None

    function_audits = _audits(db, "baseline.function.update")
    assert len(function_audits) == 1
    assert function_audits[0].target_id == str(function.id)
    assert function_audits[0].before_data["constraints"] is None
    assert function_audits[0].after_data["constraints"] == "同一账号连续失败5次锁定15分钟"
    assert function_audits[0].after_data["version_no"] == 2

    point_audits = _audits(db, "baseline.feature_point.update")
    assert len(point_audits) == 1
    assert point_audits[0].target_id == str(point.id)

    writeback_audits = _audits(db, "incremental.match.writeback")
    assert len(writeback_audits) == 1
    data = writeback_audits[0].after_data
    assert data["revision_id"] == outcome.revision_id
    assert data["model_call_count"] == 1
    assert data["writeback_written_fields"] == [
        "constraints",
        "function_desc",
        "api_info",
    ]
    assert data["targets"][0]["fields_before"]["constraints"] is None
    assert data["targets"][0]["fields_after"]["constraints"] == (
        "同一账号连续失败5次锁定15分钟"
    )


# ---------------------------------------------------------------- 归一化 / 去重


def test_ac_516_normalized_same_dedupes_and_reuses_revision(db: Session):
    """归一化后相同 → 去重、不写字段、不建新 revision、不写回写审计。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.constraints = "连续失败 5 次锁定 15 分钟"
    db.flush()
    existing = H.make_revision(db, chain["project"], status="submitted", version_no=None)
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {
                    "constraints": "  连续失败   5 次锁定 15 分钟 \r\n\r\n",
                },
            }
        ]
    )

    outcome = _run(
        db, chain, analysis, [_item("function", function.id)], provider
    )

    db.refresh(function)
    assert function.constraints == "连续失败 5 次锁定 15 分钟"
    assert function.version_no == 1
    # 纯函数口径：即使已确认，归一化相同也只能去重，不能重复追加
    dedupe_plan = apply_engine.plan_writeback_field(
        "constraints",
        "连续失败 5 次锁定 15 分钟",
        "  连续失败   5 次锁定 15 分钟 \r\n\r\n",
        confirmed=True,
    )
    assert dedupe_plan.action == "dedupe"
    assert dedupe_plan.final is None
    assert outcome.writeback_written_fields == []
    assert outcome.writeback_model_call_count == 1
    assert outcome.revision_id == existing.id, "无实际回写时复用既有 submitted"
    assert outcome.reviewed_count == 1
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "incremental.match.writeback") == []
    assert _count(
        db,
        BaselineRevision,
        BaselineRevision.project_id == chain["project"].id,
        BaselineRevision.status == "submitted",
    ) == 1


# ---------------------------------------------------------------- 冲突 / confirm


def test_ac_516_function_desc_different_needs_confirm_then_overwrites(db: Session):
    """function_desc 现有内容不同 → 409 整批不写；confirm=true 追加（原值保留）。

    **T307 起语义更新**（AC-520 / D3）：`function_desc` 不再整段覆盖 ——
    409 码由 `MATCH_WRITEBACK_CONFIRM_REQUIRED` 改为
    `MATCH_WRITEBACK_CONFLICT`（`reason=append_conflict`），确认后
    「保留原值 + 换行追加」；用例保留、仅按新口径改断言（§6.2 D-3）。
    """
    chain, analysis, function, _ = _setup(db, point=False)
    function.function_desc = "旧描述"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    revisions_before = _count(
        db, BaselineRevision, BaselineRevision.project_id == chain["project"].id
    )
    items = [_item("function", function.id)]

    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"function_desc": "新描述"},
            }
        ]
    )
    with pytest.raises(apply_engine.MatchWritebackConflict) as excinfo:
        _run(db, chain, analysis, items, provider)

    exc = excinfo.value
    assert exc.code == "MATCH_WRITEBACK_CONFLICT"
    assert exc.extra["detail"] == [
        {
            "field": "function_desc",
            "existing": "旧描述",
            "incoming": "新描述",
            "reason": "append_conflict",
        }
    ]
    assert len(provider.calls) == 1
    db.refresh(function)
    assert function.function_desc == "旧描述"
    assert function.version_no == 1
    assert _count(db, BaselineLabel) == 0
    assert (
        _count(
            db,
            BaselineRevision,
            BaselineRevision.project_id == chain["project"].id,
        )
        == revisions_before
    )
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "incremental.match.writeback") == []

    confirm_provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"function_desc": "新描述"},
            }
        ]
    )
    outcome = _run(
        db, chain, analysis, items, confirm_provider, confirm=True
    )
    db.refresh(function)
    # 保留原值 + 换行追加（不再整段覆盖）
    assert function.function_desc == "旧描述\n新描述"
    assert function.version_no == 2
    assert outcome.writeback_written_fields == ["function_desc"]
    assert len(_audits(db, "incremental.match.writeback")) == 1


def test_ac_516_append_field_different_returns_conflict_then_appends_deduped(
    db: Session,
):
    """其余三字段不同 → 409 CONFLICT；confirm=true 换行追加并逐行去重。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.constraints = "A\nB"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    items = [_item("function", function.id)]

    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "B\r\nC\nC"},
            }
        ]
    )
    with pytest.raises(apply_engine.MatchWritebackConflict) as excinfo:
        _run(db, chain, analysis, items, provider)

    exc = excinfo.value
    assert exc.code == "MATCH_WRITEBACK_CONFLICT"
    assert exc.extra["detail"][0]["field"] == "constraints"
    assert exc.extra["detail"][0]["existing"] == "A\nB"
    assert exc.extra["detail"][0]["incoming"] == "B\r\nC\nC"
    db.refresh(function)
    assert function.constraints == "A\nB"
    assert _count(db, BaselineLabel) == 0
    assert _audits(db, "baseline.function.update") == []

    # confirm=true 但 confirm_fields 不含该字段 → 仍拦截
    partial_provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "B\r\nC\nC"},
            }
        ]
    )
    with pytest.raises(apply_engine.MatchWritebackConflict):
        _run(
            db,
            chain,
            analysis,
            items,
            partial_provider,
            confirm=True,
            confirm_fields=["function_desc"],
        )
    db.refresh(function)
    assert function.constraints == "A\nB"

    confirm_provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "B\r\nC\nC"},
            }
        ]
    )
    outcome = _run(
        db, chain, analysis, items, confirm_provider, confirm=True
    )
    db.refresh(function)
    assert function.constraints == "A\nB\nC"
    assert function.version_no == 2
    assert outcome.writeback_written_fields == ["constraints"]


def test_ac_516_first_confirm_false_blocks_whole_batch(db: Session):
    """一条需确认 → 整批不写（含另一条本可直接写的目标）；confirm 后全写。"""
    chain, analysis, function, point = _setup(db, point=True)
    function.constraints = None
    point.constraints = None
    point.function_desc = "旧功能点描述"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    _seed_match(
        db,
        chain,
        analysis,
        target_type="feature_point",
        target_id=point.id,
        entity_name="传输层",
    )
    items = [
        _item("function", function.id),
        _item("feature_point", point.id),
    ]
    payload = [
        {
            "target_type": "function",
            "target_id": function.id,
            "fields": {"constraints": "功能约束"},
        },
        {
            "target_type": "feature_point",
            "target_id": point.id,
            "fields": {"function_desc": "新功能点描述"},
        },
    ]

    with pytest.raises(apply_engine.MatchWritebackConflict):
        _run(db, chain, analysis, items, _provider(payload))

    db.refresh(function)
    db.refresh(point)
    assert function.constraints is None
    assert point.function_desc == "旧功能点描述"
    assert _count(db, BaselineLabel) == 0
    assert _audits(db, "incremental.match.writeback") == []

    outcome = _run(
        db, chain, analysis, items, _provider(payload), confirm=True
    )
    db.refresh(function)
    db.refresh(point)
    assert function.constraints == "功能约束"
    # T307：function_desc 也是「保留原值 + 追加」（不再整段覆盖）
    assert point.function_desc == "旧功能点描述\n新功能点描述"
    assert outcome.reviewed_count == 2
    assert outcome.writeback_written_fields == ["constraints", "function_desc"]


# ---------------------------------------------------------------- revision / approve


def test_ac_516_force_new_revision_structure_empty_and_approve_freezes(db: Session):
    """不复用既有 submitted；新 revision structure_json 留空；approve 冻结回写内容。"""
    chain, analysis, function, _ = _setup(db, point=False)
    old_submitted = H.make_revision(
        db, chain["project"], status="submitted", version_no=None
    )
    old_submitted.review_comment = "旧 18652"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "新约束内容"},
            }
        ]
    )

    outcome = _run(
        db, chain, analysis, [_item("function", function.id)], provider
    )

    assert outcome.revision_id != old_submitted.id
    db.refresh(old_submitted)
    assert old_submitted.status == "submitted"
    assert old_submitted.structure_json is None

    revision = db.get(BaselineRevision, outcome.revision_id)
    assert revision is not None
    assert revision.status == "submitted"
    assert revision.structure_json is None
    assert revision.version_no is None

    reviewer = H.make_user(db)
    H.add_member(db, chain["project"], reviewer, "project_admin")
    db.flush()
    approved = baseline_service.approve_review(
        db,
        project_id=chain["project"].id,
        revision_id=revision.id,
        actor=reviewer,
    )
    db.refresh(approved)
    assert approved.status == "approved"
    assert approved.version_no is not None
    assert approved.structure_json is not None
    structure = json.loads(approved.structure_json)
    assert "新约束内容" in approved.structure_json
    assert isinstance(structure, list) and structure, "快照应包含回写后的基线结构"
    db.refresh(function)
    assert function.constraints == "新约束内容"


# ---------------------------------------------------------------- 事务 / 非 commit


def test_ac_516_transaction_rolls_back_on_label_error_and_never_commits(
    db: Session, monkeypatch
):
    """helper 不 commit；写标签失败后字段/审计/revision 整体回滚。"""
    chain, analysis, function, _ = _setup(db, point=False)
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    before_revisions = _count(
        db, BaselineRevision, BaselineRevision.project_id == chain["project"].id
    )
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "应回滚的约束"},
            }
        ]
    )

    commit_calls: list[int] = []

    def _forbid_commit():
        commit_calls.append(1)
        raise AssertionError("service/helper 不允许在内部 commit")

    monkeypatch.setattr(db, "commit", _forbid_commit)

    def _boom(*_args, **_kwargs):
        raise DuplicateLabel("模拟写标签失败")

    monkeypatch.setattr(apply_engine, "write_labels", _boom)

    nested = db.begin_nested()
    with pytest.raises(DuplicateLabel):
        _run(
            db,
            chain,
            analysis,
            [_item("function", function.id)],
            provider,
        )
    nested.rollback()

    assert commit_calls == []
    db.refresh(function)
    assert function.constraints is None
    assert function.version_no == 1
    assert _count(
        db, BaselineRevision, BaselineRevision.project_id == chain["project"].id
    ) == before_revisions
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "incremental.match.writeback") == []
    assert _count(db, BaselineLabel) == 0


# ---------------------------------------------------------------- R42 调用口径


def test_ac_516_model_call_count_zero_and_one(db: Session):
    """空清单 / 无有效可写目标 → 0 次；多目标 → 1 次。"""
    chain, analysis, function, point = _setup(db, point=True)
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )

    empty_provider = MockProvider()
    with pytest.raises(InvalidImpactReview):
        _run(db, chain, analysis, [], empty_provider)
    assert len(empty_provider.calls) == 0

    function.status = "archived"
    db.flush()
    archived_provider = MockProvider()
    outcome = _run(
        db,
        chain,
        analysis,
        [_item("function", function.id)],
        archived_provider,
    )
    assert len(archived_provider.calls) == 0
    assert outcome.writeback_model_call_count == 0
    assert outcome.reviewed_count == 0
    assert outcome.skipped_missing == 1


def test_ac_516_extraction_failure_writes_nothing_and_no_retry(db: Session):
    """provider 异常 → LLMCallFailed、只调 1 次、不重试、整批不写。"""

    class BoomProvider:
        name = "boom"

        def __init__(self) -> None:
            self.calls = []

        def chat(self, request):
            self.calls.append(request)
            raise RuntimeError("boom SECRET_RAW_RESPONSE")

    chain, analysis, function, _ = _setup(db, point=False)
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    provider = BoomProvider()

    with pytest.raises(LLMCallFailed) as excinfo:
        _run(db, chain, analysis, [_item("function", function.id)], provider)

    assert excinfo.value.code == "LLM_CALL_FAILED"
    assert "SECRET_RAW_RESPONSE" not in str(excinfo.value)
    assert len(provider.calls) == 1
    db.refresh(function)
    assert function.constraints is None
    assert function.version_no == 1
    assert _count(db, BaselineLabel) == 0
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "incremental.match.writeback") == []


def test_ac_516_invalid_output_variants_write_nothing(db: Session, caplog):
    """非法输出（坏 JSON / 白名单外字段 / 越界目标 / 空值）整批不写且不泄漏原文。"""
    chain, analysis, function, _ = _setup(db, point=False)
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    variants = [
        "not json SECRET_RAW_RESPONSE",
        json.dumps(
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"description": "白名单外"},
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {
                "target_type": "function",
                "target_id": 999999,
                "fields": {"constraints": "越界目标"},
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "   "},
            },
            ensure_ascii=False,
        ),
    ]

    with caplog.at_level(logging.DEBUG):
        for content in variants:
            provider = _provider(content)
            with pytest.raises(LLMOutputInvalid) as excinfo:
                _run(
                    db,
                    chain,
                    analysis,
                    [_item("function", function.id)],
                    provider,
                )
            assert excinfo.value.code == "LLM_OUTPUT_INVALID"
            assert len(provider.calls) == 1, "不重试"
            assert "SECRET_RAW_RESPONSE" not in str(excinfo.value)

    assert "SECRET_RAW_RESPONSE" not in caplog.text
    db.refresh(function)
    assert function.constraints is None
    assert function.version_no == 1
    assert _count(db, BaselineLabel) == 0
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "incremental.match.writeback") == []


# ---------------------------------------------------------------- 权限


def test_ac_516_member_can_writeback_guest_forbidden(db: Session):
    """权限沿用成员可写 / 访客 403（不收紧到管理员）。"""
    member = H.make_user(db)
    guest = H.make_user(db)
    chain, analysis, function, _ = _setup(db, point=False)
    H.add_member(db, chain["project"], member, "member")
    H.add_member(db, chain["project"], guest, "guest")
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )

    inc_service.ensure_match_member_writable(
        db, project_id=chain["project"].id, actor=member
    )
    with pytest.raises(GuestNotAllowed):
        inc_service.ensure_match_member_writable(
            db, project_id=chain["project"].id, actor=guest
        )

    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"constraints": "成员回写约束"},
            }
        ]
    )
    outcome = inc_service.apply_match_results(
        db,
        project_id=chain["project"].id,
        analysis=analysis,
        actor=member,
        items=[_item("function", function.id)],
        provider=provider,
    )
    db.flush()
    db.refresh(function)
    assert outcome.reviewed_count == 1
    assert function.constraints == "成员回写约束"
    assert function.version_no == 2


# ---------------------------------------------------------------- T306 语义校验
#
# AC-522：抽取把**约束类句子**写进 `api_info` → 整批 409
# `MATCH_WRITEBACK_FIELD_MISMATCH`、零写入（不写字段 / 不写标签 / 不建 revision）。
#
# AC-521：`api_info` 为空、抽取返回**四段结构** → 写入成功且四段各占一行。
#
# F2（契约与校验判据同源）：抽取 prompt 里写明的四段，与代码判据认的四段
# 是**同一份定义**——否则模型自由输出 → 校验大面积不过 → 整批 409 不可用。

# 合法的四段结构（与 `apply_engine.API_INFO_SEGMENTS` 逐字一致）。
VALID_API_INFO = (
    "接口路径：/api/auth/login\n"
    "请求方式：POST\n"
    "请求数据：username、password\n"
    "返回数据：code、data"
)

# 约束类句子——AC-522 里的原句。
CONSTRAINT_SENTENCE = "登录失败响应应包含剩余失败次数"


def test_ac_522_constraint_sentence_in_api_info_blocks_whole_batch(db: Session):
    """约束句写进 api_info → 409 FIELD_MISMATCH；整批零写入；只调 1 次模型。"""
    chain, analysis, function, point = _setup(db, point=True)
    function.constraints = "原有约束"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    _seed_match(
        db,
        chain,
        analysis,
        target_type="feature_point",
        target_id=point.id,
        entity_name="传输层",
    )
    revisions_before = _count(
        db, BaselineRevision, BaselineRevision.project_id == chain["project"].id
    )
    items = [
        _item("function", function.id),
        _item("feature_point", point.id),
    ]
    # 功能点那条是**完全合法**的 constraints：若语义校验发生在比较之后，
    # 它会被写成；只有「整批不写」才说明被拦的是整个批次。
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"api_info": CONSTRAINT_SENTENCE},
            },
            {
                "target_type": "feature_point",
                "target_id": point.id,
                "fields": {"constraints": "合法约束"},
            },
        ]
    )

    with pytest.raises(apply_engine.MatchWritebackFieldMismatch) as excinfo:
        _run(db, chain, analysis, items, provider)

    exc = excinfo.value
    assert exc.code == "MATCH_WRITEBACK_FIELD_MISMATCH"
    assert exc.status_code == 409
    detail = exc.extra["detail"]
    assert len(detail) == 1
    assert detail[0]["field"] == "api_info"
    assert detail[0]["text"] == CONSTRAINT_SENTENCE
    assert detail[0]["reason"]

    # 整批不写：一个字段都不写、标签不写、revision 不建、审计不写
    db.refresh(function)
    db.refresh(point)
    assert function.api_info is None
    assert function.constraints == "原有约束"
    assert function.version_no == 1
    assert point.constraints is None
    assert _count(db, BaselineLabel) == 0
    assert _count(
        db,
        BaselineRevision,
        BaselineRevision.project_id == chain["project"].id,
    ) == revisions_before
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "baseline.feature_point.update") == []
    assert _audits(db, "incremental.match.writeback") == []

    # R42：≤1 次模型调用、不重试
    assert len(provider.calls) == 1


def test_ac_522_api_info_four_segment_block_passes(db: Session):
    """四段结构 → 校验通过，正常写入（四段各占一行）。"""
    chain, analysis, function, _ = _setup(db, point=False)
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"api_info": VALID_API_INFO},
            }
        ]
    )

    outcome = _run(db, chain, analysis, [_item("function", function.id)], provider)

    db.refresh(function)
    assert function.api_info == VALID_API_INFO
    assert function.api_info.split("\n") == [
        "接口路径：/api/auth/login",
        "请求方式：POST",
        "请求数据：username、password",
        "返回数据：code、data",
    ]
    assert outcome.writeback_written_fields == ["api_info"]
    assert outcome.writeback_model_call_count == 1


def test_ac_522_semantic_check_runs_before_comparison(db: Session):
    """校验顺序不可颠倒：结构不合法 → 报 MISMATCH，不报 CONFLICT。

    AC-522 断言「结构不合法不被报成冲突」：这里的存量 `api_info` 与待写值
    **内容也不同**（若校验在比较之后，会先撞 CONFLICT）。
    """
    chain, analysis, function, _ = _setup(db, point=False)
    function.api_info = "接口路径：/api/old\n请求方式：GET"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"api_info": CONSTRAINT_SENTENCE},
            }
        ]
    )

    with pytest.raises(apply_engine.MatchWritebackFieldMismatch) as excinfo:
        _run(db, chain, analysis, [_item("function", function.id)], provider)

    assert excinfo.value.code == "MATCH_WRITEBACK_FIELD_MISMATCH"
    db.refresh(function)
    assert function.api_info == "接口路径：/api/old\n请求方式：GET"
    assert function.version_no == 1


def test_ac_522_existing_free_text_api_info_is_not_validated(db: Session):
    """存量自由文本不校验：只校验本次新写入值（D5 ③）。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.api_info = "登录接口 POST /api/auth/login"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    # 待写值合法四段 → 语义校验放行；存量自由文本不参与判定
    provider = _provider(
        [
            {
                "target_type": "function",
                "target_id": function.id,
                "fields": {"api_info": VALID_API_INFO},
            }
        ]
    )

    with pytest.raises(apply_engine.MatchWritebackConflict) as excinfo:
        _run(db, chain, analysis, [_item("function", function.id)], provider)

    # 存量自由文本 vs 新四段 → 内容不同 → CONFLICT（不是 MISMATCH）
    assert excinfo.value.code == "MATCH_WRITEBACK_CONFLICT"
    db.refresh(function)
    assert function.api_info == "登录接口 POST /api/auth/login"
    assert function.version_no == 1


def test_t306_prompt_and_judge_share_same_segments(db: Session):
    """F2：抽取 prompt 写明的四段 = 校验判据认的四段（同源）。"""
    prompt = apply_engine.WRITEBACK_SYSTEM_PROMPT
    for segment in apply_engine.API_INFO_SEGMENTS:
        assert segment in prompt, f"prompt 缺四段之一：{segment}"

    # 判据认的四段就是常量里的四段（改一处必两处一起变）
    assert set(apply_engine.API_INFO_SEGMENTS) == {
        "接口路径",
        "请求方式",
        "请求数据",
        "返回数据",
    }
    # prompt 里给模型看的示例格式，本地判据也认
    assert apply_engine._is_api_info_block(VALID_API_INFO) is True
    assert apply_engine._is_api_info_block(CONSTRAINT_SENTENCE) is False


def test_t306_is_api_info_block_tolerates_order_and_punctuation(db: Session):
    """判据容忍四段顺序与全半角标点，但四段必须齐全。"""
    judge = apply_engine._is_api_info_block

    # 顺序不限
    assert (
        judge(
            "返回数据：code\n请求数据：username\n接口路径：/api/x\n请求方式：POST"
        )
        is True
    )
    # 半角冒号 / 等号也认
    assert (
        judge("接口路径: /api/x\n请求方式=POST\n请求数据: username\n返回数据: code")
        is True
    )
    # 缺一段 → 判否
    assert judge("接口路径：/api/x\n请求方式：POST\n请求数据：username") is False
    # 约束类句子 → 判否
    assert judge(CONSTRAINT_SENTENCE) is False
    # 段外还有别的文字 → 判否
    assert judge(f"{VALID_API_INFO}\n补充一句说明") is False
    # 空值 → 判否
    assert judge("接口路径：\n请求方式：POST\n请求数据：a\n返回数据：b") is False


# ---------------------------------------------------------------- T307 保留 + 追加 / 截断
#
# D3 / spec §3.2：四字段统一「保留原值 + 换行追加 + 逐行去重」；
# `function_desc` 不再整段替换（AC-520）；
# 500 截断**保原值优先**（原值逐字保留、追加从尾部截）+ `writeback_truncated_fields`
# （AC-540）；`api_info` 合法四段追加（AC-523）；`CONFIRM_REQUIRED` 退役。

AC_520_ORIGINAL = "用户输入账号和密码完成登录。"
AC_520_INCOMING = "处理账号密码登录失败，返回剩余可尝试次数提示。"

# AC-523：另一段四段结构（内容与既有四段全不同）
API_INFO_B = (
    "接口路径：/api/auth/login/v2\n"
    "请求方式：PUT\n"
    "请求数据：username、password、captcha\n"
    "返回数据：code、data、token"
)


def _payload(*, field_name: str, value: str, target_id: int) -> list[dict]:
    return [
        {
            "target_type": "function",
            "target_id": target_id,
            "fields": {field_name: value},
        }
    ]


def test_ac_520_function_desc_keeps_original_and_appends(db: Session):
    """AC-520：原值仍在且逐字不变；确认走 CONFLICT 追加确认（无覆盖语义）。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.function_desc = AC_520_ORIGINAL
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    items = [_item("function", function.id)]
    payload = _payload(
        field_name="function_desc",
        value=AC_520_INCOMING,
        target_id=function.id,
    )

    with pytest.raises(apply_engine.MatchWritebackConflict) as excinfo:
        _run(db, chain, analysis, items, _provider(payload))

    exc = excinfo.value
    assert exc.code == "MATCH_WRITEBACK_CONFLICT"
    detail = exc.extra["detail"]
    assert detail == [
        {
            "field": "function_desc",
            "existing": AC_520_ORIGINAL,
            "incoming": AC_520_INCOMING,
            "reason": "append_conflict",
        }
    ]
    db.refresh(function)
    assert function.function_desc == AC_520_ORIGINAL
    assert function.version_no == 1
    assert _count(db, BaselineLabel) == 0

    outcome = _run(
        db,
        chain,
        analysis,
        items,
        _provider(payload),
        confirm=True,
        confirm_fields=["function_desc"],
    )
    db.refresh(function)
    # 字段值 = 原值 + 新句（换行分隔）；原值逐字不变
    assert function.function_desc == f"{AC_520_ORIGINAL}\n{AC_520_INCOMING}"
    assert function.function_desc.split("\n")[0] == AC_520_ORIGINAL
    assert function.version_no == 2
    assert outcome.writeback_written_fields == ["function_desc"]
    assert outcome.writeback_truncated_fields == []
    assert outcome.writeback_needs_confirm == []


def test_ac_520_function_desc_same_value_dedupes(db: Session):
    """`function_desc` 归一化后相同 → 去重（不写字段、不建 revision、无审计）。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.function_desc = AC_520_ORIGINAL
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    existing = H.make_revision(
        db, chain["project"], status="submitted", version_no=None
    )
    payload = _payload(
        field_name="function_desc",
        value=f"  {AC_520_ORIGINAL} \r\n\r\n",
        target_id=function.id,
    )

    outcome = _run(
        db,
        chain,
        analysis,
        [_item("function", function.id)],
        _provider(payload),
    )

    db.refresh(function)
    assert function.function_desc == AC_520_ORIGINAL
    assert function.version_no == 1
    assert outcome.writeback_written_fields == []
    assert outcome.writeback_truncated_fields == []
    assert outcome.revision_id == existing.id
    assert _audits(db, "baseline.function.update") == []
    assert _audits(db, "incremental.match.writeback") == []


def test_ac_540_truncation_keeps_original_and_clips_appended_tail(db: Session):
    """AC-540：原值逐字保留优先、只从追加尾部截到 500；字段名进 truncated_fields。"""
    chain, analysis, function, _ = _setup(db, point=False)
    original = "甲" * 480
    function.constraints = original
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    items = [_item("function", function.id)]
    appended_text = f"{'乙' * 10}\n{'丙' * 10}"
    payload = _payload(
        field_name="constraints",
        value=appended_text,
        target_id=function.id,
    )

    with pytest.raises(apply_engine.MatchWritebackConflict):
        _run(db, chain, analysis, items, _provider(payload))

    outcome = _run(
        db,
        chain,
        analysis,
        items,
        _provider(payload),
        confirm=True,
        confirm_fields=["constraints"],
    )

    db.refresh(function)
    final = function.constraints
    # 原值 480 字逐字保留（一个字符都没动）
    assert final[:480] == original
    # 追加部分从尾部截到 500：480 + 1（换行）+ 19 = 500
    assert len(final) == apply_engine._WRITEBACK_FIELD_MAX_LENGTH == 500
    assert final == f"{original}\n{appended_text[:19]}"
    assert final != f"{original}\n{appended_text}"
    assert outcome.writeback_written_fields == ["constraints"]
    assert outcome.writeback_truncated_fields == ["constraints"]


def test_ac_540_original_full_keeps_original_and_reports_truncated(db: Session):
    """原值已占满 500 → 追加整段丢弃、原值逐字保留、仍回报被截断字段名。"""
    chain, analysis, function, _ = _setup(db, point=False)
    original = "丁" * 500
    function.expected_results = original
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    items = [_item("function", function.id)]
    payload = _payload(
        field_name="expected_results",
        value="新增预期结果",
        target_id=function.id,
    )

    outcome = _run(
        db,
        chain,
        analysis,
        items,
        _provider(payload),
        confirm=True,
        confirm_fields=["expected_results"],
    )

    db.refresh(function)
    assert function.expected_results == original
    assert outcome.writeback_truncated_fields == ["expected_results"]


def test_ac_523_api_info_four_segment_appends_after_confirm(db: Session):
    """AC-523：存量四段 vs 新四段不同 → 409 CONFLICT；确认后追加、原四段保留。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.api_info = VALID_API_INFO
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    items = [_item("function", function.id)]
    payload = _payload(
        field_name="api_info", value=API_INFO_B, target_id=function.id
    )

    with pytest.raises(apply_engine.MatchWritebackConflict) as excinfo:
        _run(db, chain, analysis, items, _provider(payload))

    exc = excinfo.value
    assert exc.code == "MATCH_WRITEBACK_CONFLICT"
    assert exc.extra["detail"] == [
        {
            "field": "api_info",
            "existing": VALID_API_INFO,
            "incoming": API_INFO_B,
            "reason": "append_conflict",
        }
    ]
    db.refresh(function)
    assert function.api_info == VALID_API_INFO
    assert function.version_no == 1
    assert _count(db, BaselineLabel) == 0

    outcome = _run(
        db,
        chain,
        analysis,
        items,
        _provider(payload),
        confirm=True,
        confirm_fields=["api_info"],
    )

    db.refresh(function)
    assert function.api_info == f"{VALID_API_INFO}\n{API_INFO_B}"
    # 原四段逐字保留在前
    assert function.api_info.split("\n")[:4] == VALID_API_INFO.split("\n")
    assert outcome.writeback_written_fields == ["api_info"]
    assert outcome.writeback_truncated_fields == []
    assert outcome.writeback_needs_confirm == []


def test_t307_confirm_required_retired(db: Session):
    """`MATCH_WRITEBACK_CONFIRM_REQUIRED` 退役：错误类已删、模块内无该码。"""
    assert not hasattr(apply_engine, "MatchWritebackConfirmRequired")
    codes = {
        value.code
        for value in vars(apply_engine).values()
        if isinstance(value, type)
        and issubclass(value, AppError)
        and value is not AppError
    }
    assert "MATCH_WRITEBACK_CONFIRM_REQUIRED" not in codes
    assert "MATCH_WRITEBACK_CONFLICT" in codes
    assert "MATCH_WRITEBACK_FIELD_MISMATCH" in codes


# ---------------------------------------------------------------- T310b 响应 3 字段
#
# spec §5.1 ⑧：apply 响应 = 既有 4 个 writeback_* + 3 个具名字段
# （writeback_provenance_count / writeback_source_analysis_id /
# writeback_truncated_fields）。

_T310B_RESPONSE_KEYS = {
    "reviewed_count",
    "skipped_missing",
    "writeback_written_fields",
    "writeback_conflicts",
    "writeback_needs_confirm",
    "writeback_model_call_count",
    "writeback_provenance_count",
    "writeback_source_analysis_id",
    "writeback_truncated_fields",
}


def _apply_http(client, chain, analysis, provider, *, items, confirm: bool = False):
    """走真实 HTTP 栈调 `match-results/apply`（provider 由夹具注入）。"""
    return client.post(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis.id}/match-results/apply",
        json={"items": items, "confirm": confirm, "confirm_fields": ["constraints"]}
        if confirm
        else {"items": items},
        headers=H.login(client, chain["admin"]),
    )


def test_t310b_apply_response_has_three_new_fields(client, db: Session, provider):
    """AC-524（响应段）：HTTP 响应含 3 个具名字段且值正确（键集 9 键）。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.constraints = "原有约束"
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    provider.queue.append(
        json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function.id,
                    "fields": {"constraints": "新增约束"},
                }
            ],
            ensure_ascii=False,
        )
    )

    response = _apply_http(
        client,
        chain,
        analysis,
        provider,
        items=[_item("function", function.id)],
        confirm=True,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == _T310B_RESPONSE_KEYS, f"响应键集不符：{sorted(body)}"
    assert body["writeback_provenance_count"] == 1
    assert body["writeback_source_analysis_id"] == analysis.id
    assert body["writeback_truncated_fields"] == []
    # 既有字段仍然正确
    assert body["writeback_written_fields"] == ["constraints"]
    assert body["writeback_model_call_count"] == 1
    assert body["writeback_conflicts"] == []
    assert body["writeback_needs_confirm"] == []
    db.refresh(function)
    assert function.constraints == "原有约束\n新增约束"


def test_t310b_apply_response_reports_truncated_fields(client, db: Session, provider):
    """AC-540（响应段）：被 500 截断的字段名出现在响应 `writeback_truncated_fields`。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.constraints = "甲" * 480
    db.flush()
    _seed_match(
        db,
        chain,
        analysis,
        target_type="function",
        target_id=function.id,
        entity_name="登录失败",
    )
    appended_text = f"{'乙' * 10}\n{'丙' * 10}"
    provider.queue.append(
        json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function.id,
                    "fields": {"constraints": appended_text},
                }
            ],
            ensure_ascii=False,
        )
    )

    response = _apply_http(
        client,
        chain,
        analysis,
        provider,
        items=[_item("function", function.id)],
        confirm=True,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["writeback_truncated_fields"] == ["constraints"]
    assert body["writeback_provenance_count"] == 1
    assert body["writeback_source_analysis_id"] == analysis.id
    db.refresh(function)
    assert len(function.constraints) == 500
