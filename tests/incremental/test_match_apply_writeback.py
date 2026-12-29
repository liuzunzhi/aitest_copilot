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
                    "api_info": "POST /api/auth/login",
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
    assert function.api_info == "POST /api/auth/login"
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
    """function_desc 现有内容不同 → 409 整批不写；confirm=true 覆盖。"""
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
    with pytest.raises(apply_engine.MatchWritebackConfirmRequired) as excinfo:
        _run(db, chain, analysis, items, provider)

    exc = excinfo.value
    assert exc.code == "MATCH_WRITEBACK_CONFIRM_REQUIRED"
    assert exc.extra["detail"] == [
        {
            "field": "function_desc",
            "existing": "旧描述",
            "incoming": "新描述",
            "reason": "function_desc_overwrite",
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
    assert function.function_desc == "新描述"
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

    with pytest.raises(apply_engine.MatchWritebackConfirmRequired):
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
    assert point.function_desc == "新功能点描述"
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
