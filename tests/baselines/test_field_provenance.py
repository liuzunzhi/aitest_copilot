"""19 期 T310a · 回写写 provenance + provenance 读端点（AC-524 / AC-525 / AC-540 后端段）。

覆盖：
- 写入：每字段每片段一行，`content_fragment` = 本次实际追加的片段（截断后），不写全量；
  `source_type='incremental_writeback'`、`source_document_id/version`、`source_analysis_id`；
  未确认 / 无写入 → 0 行；重提不重复写；
- AC-540：截断后的片段 == 字段新增段；
- outcome：`writeback_provenance_count` / `writeback_source_analysis_id` / `writeback_truncated_fields`；
- 读端点 `GET /{project_id}/baselines/field-provenance`：9 键、`written_at,id` 升序、
  成员含访客可读、非成员 403 `NOT_PROJECT_MEMBER`、目标不存在 404、`target_type` 非法 422。
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.baselines import service as baseline_service
from app.common.errors import DuplicateLabel
from app.incremental import apply as apply_engine
from app.incremental import service as inc_service
from app.llm.mock import MockProvider
from app.models.baseline import BaselineFieldProvenance, BaselineLabel
from app.models.incremental import IncrementalMatchResult
from app.models.system import AuditLog
from tests.baselines import helpers as B
from tests.incremental import helpers as H

BASE = B.BASE

PROVENANCE_KEYS = {
    "target_type",
    "target_id",
    "field_name",
    "content_fragment",
    "source_type",
    "source_document_id",
    "source_document_version_id",
    "source_analysis_id",
    "written_at",
}


# ---------------------------------------------------------------- 造数工具


def _setup(db: Session, *, point: bool = True):
    """建一条可直接 apply 的链路：项目 + 管理员 + 功能（+ 功能点）+ 分析。"""
    chain = H.build_chain(
        db, chapters=[("1 登录", "账号密码登录。")], with_function=False
    )
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"来源模块-{uuid.uuid4().hex[:6]}",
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
    raw_context: str = "同一账号连续失败5次锁定15分钟",
) -> IncrementalMatchResult:
    row = IncrementalMatchResult(
        analysis_id=analysis.id,
        root_chapter_id=chain["chapters"][0].id,
        entity_type=target_type,
        entity_name=entity_name,
        matched_target_type=target_type,
        matched_target_id=target_id,
        category="changed",
        impact_level="medium",
        confidence=Decimal("0.90"),
        reasons=["造数"],
        diff_excerpt=_diff(raw_context, "旧内容"),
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


def _run(db: Session, chain: dict, analysis, items: list[dict], provider, **kwargs):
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


def _provenance_rows(db: Session, project_id: int) -> list[BaselineFieldProvenance]:
    return list(
        db.scalars(
            select(BaselineFieldProvenance)
            .where(BaselineFieldProvenance.project_id == project_id)
            .order_by(BaselineFieldProvenance.id)
        ).all()
    )


def _provenance_count(db: Session, project_id: int) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(BaselineFieldProvenance)
            .where(BaselineFieldProvenance.project_id == project_id)
        )
        or 0
    )


def _audits(db: Session, action: str) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)
        ).all()
    )


def _record(
    db: Session,
    *,
    project_id: int,
    target_type: str,
    target_id: int,
    field_name: str,
    fragment: str,
    written_at: datetime | None = None,
    source_analysis_id: int | None = None,
    source_document_id: int | None = None,
    source_document_version_id: int | None = None,
) -> BaselineFieldProvenance:
    row = baseline_service.record_field_provenance(
        db,
        project_id=project_id,
        target_type=target_type,
        target_id=target_id,
        field_name=field_name,
        content_fragment=fragment,
        source_document_id=source_document_id,
        source_document_version_id=source_document_version_id,
        source_analysis_id=source_analysis_id,
    )
    if written_at is not None:
        row.written_at = written_at
        db.flush()
    return row


# ---------------------------------------------------------------- 写入：AC-524 / AC-540


def test_ac_524_apply_writes_provenance_only_for_appended_fragments(db: Session):
    """回写成功 → 每字段每片段一行；只写追加片段（不写全量）；未确认 0 行。"""
    chain, analysis, function, point = _setup(db, point=True)
    function.constraints = "原有约束"
    db.flush()
    _seed_match(
        db, chain, analysis, target_type="function", target_id=function.id, entity_name="登录失败"
    )
    _seed_match(
        db, chain, analysis, target_type="feature_point", target_id=point.id, entity_name="传输层"
    )
    items = [_item("function", function.id), _item("feature_point", point.id)]
    payload = [
        {
            "target_type": "function",
            "target_id": function.id,
            "fields": {
                "constraints": "新增约束",
                "function_desc": "登录失败功能描述",
            },
        },
        {
            "target_type": "feature_point",
            "target_id": point.id,
            "fields": {"expected_results": "返回剩余次数"},
        },
    ]

    # 未确认（409 CONFLICT）→ 整批不写 → 0 行 provenance
    with pytest.raises(apply_engine.MatchWritebackConflict):
        _run(db, chain, analysis, items, _provider(payload))
    assert _provenance_count(db, chain["project"].id) == 0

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
    db.refresh(point)
    assert function.constraints == "原有约束\n新增约束"
    assert function.function_desc == "登录失败功能描述"
    assert point.expected_results == "返回剩余次数"
    assert function.version_no == 2

    # outcome 3 字段（API 暴露归 T310b）
    assert outcome.writeback_provenance_count == 3
    assert outcome.writeback_source_analysis_id == analysis.id
    assert outcome.writeback_truncated_fields == []

    rows = _provenance_rows(db, chain["project"].id)
    assert len(rows) == 3
    by_key = {(row.target_type, row.target_id, row.field_name): row for row in rows}

    constraints_row = by_key[("function", function.id, "constraints")]
    # 只写本次追加片段，不写字段全量（R47）
    assert constraints_row.content_fragment == "新增约束"
    assert constraints_row.content_fragment != function.constraints
    assert constraints_row.project_id == chain["project"].id
    assert constraints_row.source_type == "incremental_writeback"
    assert constraints_row.source_document_id == analysis.document_id
    assert constraints_row.source_document_version_id == analysis.document_version_id
    assert constraints_row.source_analysis_id == analysis.id
    assert constraints_row.written_at is not None

    assert by_key[("function", function.id, "function_desc")].content_fragment == (
        "登录失败功能描述"
    )
    assert by_key[("feature_point", point.id, "expected_results")].content_fragment == (
        "返回剩余次数"
    )

    # 双审计仍在；category 不动
    assert len(_audits(db, "baseline.function.update")) == 1
    assert len(_audits(db, "baseline.feature_point.update")) == 1
    assert len(_audits(db, "incremental.match.writeback")) == 1
    categories = {
        row.category
        for row in db.scalars(
            select(IncrementalMatchResult).where(
                IncrementalMatchResult.analysis_id == analysis.id
            )
        ).all()
    }
    assert categories == {"changed"}
    # 标签照常写入
    assert db.scalar(
        select(func.count())
        .select_from(BaselineLabel)
        .where(BaselineLabel.revision_id == outcome.revision_id)
    ) == 2


def test_ac_540_truncated_fragment_matches_written_appended_part(db: Session):
    """AC-540：原值优先截断后，`content_fragment` == 实际写入的追加段（截断后）。"""
    chain, analysis, function, _ = _setup(db, point=False)
    original = "甲" * 480
    function.constraints = original
    db.flush()
    _seed_match(
        db, chain, analysis, target_type="function", target_id=function.id, entity_name="登录失败"
    )
    items = [_item("function", function.id)]
    appended_text = f"{'乙' * 10}\n{'丙' * 10}"
    payload = [
        {
            "target_type": "function",
            "target_id": function.id,
            "fields": {"constraints": appended_text},
        }
    ]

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
    assert len(final) == 500
    assert final[:480] == original, "原值逐字保留"
    assert outcome.writeback_truncated_fields == ["constraints"]

    rows = _provenance_rows(db, chain["project"].id)
    assert len(rows) == 1
    written_appended = final[len(original) + 1 :]
    assert rows[0].content_fragment == appended_text[:19]
    assert rows[0].content_fragment == written_appended, (
        "provenance 片段必须与字段实际写入的新增段逐字一致"
    )
    assert outcome.writeback_provenance_count == 1


def test_ac_524_resubmit_confirm_does_not_duplicate_provenance(db: Session):
    """同一批再提（confirm 重提）→ 去重不写字段、不新增 provenance 行。"""
    chain, analysis, function, _ = _setup(db, point=False)
    function.constraints = "原有约束"
    db.flush()
    _seed_match(
        db, chain, analysis, target_type="function", target_id=function.id, entity_name="登录失败"
    )
    items = [_item("function", function.id)]
    payload = [
        {
            "target_type": "function",
            "target_id": function.id,
            "fields": {"constraints": "新增约束"},
        }
    ]

    first = _run(
        db,
        chain,
        analysis,
        items,
        _provider(payload),
        confirm=True,
        confirm_fields=["constraints"],
    )
    assert first.writeback_provenance_count == 1
    assert _provenance_count(db, chain["project"].id) == 1

    # 再提一次：字段值已含新增行 → 去重（不再写字段 / 不再写 provenance）；
    # 标签已存在 → 既有 409 口径 DuplicateLabel（在 SAVEPOINT 内回滚）
    nested = db.begin_nested()
    with pytest.raises(DuplicateLabel):
        _run(
            db,
            chain,
            analysis,
            items,
            _provider(payload),
            confirm=True,
            confirm_fields=["constraints"],
        )
    nested.rollback()
    assert _provenance_count(db, chain["project"].id) == 1
    db.refresh(function)
    assert function.constraints == "原有约束\n新增约束"


# ---------------------------------------------------------------- 读端点：AC-525


def test_ac_525_read_endpoint_fields_and_ordering(client, db: Session, project, headers):
    """读端点：9 键、不套分页信封、`written_at` + `id` 升序。"""
    module = B.create_module(client, headers, project.id, "来源读模块")
    function = B.create_function(client, headers, project.id, module["id"], "来源读功能")
    function_id = int(function["id"])
    # 写入顺序与时间顺序刻意不一致（验证按 written_at, id 排，不是按 id）
    _record(
        db,
        project_id=project.id,
        target_type="function",
        target_id=function_id,
        field_name="constraints",
        fragment="片段-较晚",
        written_at=datetime(2026, 1, 1, 0, 0, 2),
    )
    _record(
        db,
        project_id=project.id,
        target_type="function",
        target_id=function_id,
        field_name="function_desc",
        fragment="片段-较早",
        written_at=datetime(2026, 1, 1, 0, 0, 1),
    )
    _record(
        db,
        project_id=project.id,
        target_type="function",
        target_id=function_id,
        field_name="api_info",
        fragment="片段-同刻-1",
        written_at=datetime(2026, 1, 1, 0, 0, 3),
    )
    _record(
        db,
        project_id=project.id,
        target_type="function",
        target_id=function_id,
        field_name="expected_results",
        fragment="片段-同刻-2",
        written_at=datetime(2026, 1, 1, 0, 0, 3),
    )

    response = client.get(
        BASE.format(project_id=project.id) + "/field-provenance",
        params={"target_type": "function", "target_id": function_id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    # 不套分页信封：直接是 list
    assert isinstance(body, list)
    assert len(body) == 4
    assert [item["field_name"] for item in body] == [
        "function_desc",
        "constraints",
        "api_info",
        "expected_results",
    ], "应按 written_at 升序（同刻按 id 升序）"
    for item in body:
        assert set(item) == PROVENANCE_KEYS, f"响应键应为 9 键：{sorted(item)}"
    assert body[0]["target_type"] == "function"
    assert body[0]["target_id"] == function_id
    assert body[0]["content_fragment"] == "片段-较早"
    assert body[0]["source_type"] == "incremental_writeback"
    assert body[0]["source_analysis_id"] is None


def test_ac_525_read_permissions_guest_ok_member_ok_outsider_403(
    client, db: Session, project, headers, member_headers, outsider_headers
):
    """权限：成员 + 访客可读（200）；非成员 403 `NOT_PROJECT_MEMBER`。"""
    module = B.create_module(client, headers, project.id, "来源权限模块")
    function = B.create_function(client, headers, project.id, module["id"], "来源权限功能")
    function_id = int(function["id"])
    _record(
        db,
        project_id=project.id,
        target_type="function",
        target_id=function_id,
        field_name="constraints",
        fragment="权限片段",
    )

    guest = B.make_user(db)
    B.add_member(db, project, guest, "guest")
    guest_headers = B.login(client, guest)

    url = BASE.format(project_id=project.id) + "/field-provenance"
    params = {"target_type": "function", "target_id": function_id}

    for who, who_headers in (
        ("成员", member_headers),
        ("访客", guest_headers),
        ("项目管理员", headers),
    ):
        response = client.get(url, params=params, headers=who_headers)
        assert response.status_code == 200, f"{who} 应可读：{response.text}"
        assert len(response.json()) == 1

    forbidden = client.get(url, params=params, headers=outsider_headers)
    assert forbidden.status_code == 403, forbidden.text
    assert forbidden.json()["code"] == "NOT_PROJECT_MEMBER"


def test_ac_525_read_endpoint_404_target_missing_and_422_bad_type(
    client, headers, project
):
    """目标实体不存在 → 既有 404；`target_type` 非法 → 422。"""
    url = BASE.format(project_id=project.id) + "/field-provenance"

    missing_fn = client.get(
        url, params={"target_type": "function", "target_id": 999999}, headers=headers
    )
    assert missing_fn.status_code == 404, missing_fn.text
    assert missing_fn.json()["code"] == "FUNCTION_NOT_FOUND"

    missing_point = client.get(
        url, params={"target_type": "feature_point", "target_id": 999999}, headers=headers
    )
    assert missing_point.status_code == 404, missing_point.text
    assert missing_point.json()["code"] == "FEATURE_POINT_NOT_FOUND"

    bad_type = client.get(
        url, params={"target_type": "module", "target_id": 1}, headers=headers
    )
    assert bad_type.status_code == 422, bad_type.text


def test_ac_524_http_read_after_apply_returns_rows(client, db: Session):
    """端到端：apply（函数 + 功能点）→ 读端点能读回两目标的 provenance 行。"""
    chain, analysis, function, point = _setup(db, point=True)
    function.constraints = "原有约束"
    db.flush()
    _seed_match(
        db, chain, analysis, target_type="function", target_id=function.id, entity_name="登录失败"
    )
    _seed_match(
        db, chain, analysis, target_type="feature_point", target_id=point.id, entity_name="传输层"
    )
    items = [_item("function", function.id), _item("feature_point", point.id)]
    payload = [
        {
            "target_type": "function",
            "target_id": function.id,
            "fields": {"constraints": "新增约束"},
        },
        {
            "target_type": "feature_point",
            "target_id": point.id,
            "fields": {"expected_results": "返回剩余次数"},
        },
    ]
    outcome = _run(
        db,
        chain,
        analysis,
        items,
        _provider(payload),
        confirm=True,
        confirm_fields=["constraints"],
    )
    assert outcome.writeback_provenance_count == 2

    headers = H.login(client, chain["admin"])
    url = f"/api/projects/{chain['project'].id}/baselines/field-provenance"
    fn_body = client.get(
        url, params={"target_type": "function", "target_id": function.id}, headers=headers
    )
    assert fn_body.status_code == 200, fn_body.text
    rows = fn_body.json()
    assert len(rows) == 1
    assert rows[0]["field_name"] == "constraints"
    assert rows[0]["content_fragment"] == "新增约束"
    assert rows[0]["source_analysis_id"] == analysis.id
    assert rows[0]["source_document_id"] == analysis.document_id
    assert rows[0]["source_document_version_id"] == analysis.document_version_id

    point_body = client.get(
        url,
        params={"target_type": "feature_point", "target_id": point.id},
        headers=headers,
    )
    assert point_body.status_code == 200, point_body.text
    point_rows = point_body.json()
    assert len(point_rows) == 1
    assert point_rows[0]["field_name"] == "expected_results"
    assert point_rows[0]["content_fragment"] == "返回剩余次数"
