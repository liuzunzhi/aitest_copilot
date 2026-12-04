"""AC-317：第二遍的 `new_points` 同时进草稿表（13 期 T192）。

三条要证明的事：

1. `new_points` → `baseline_new_drafts` 新增一行（`source='second_pass'`）；
2. **既有的 `new` 冲突机制不受影响**——`incremental_conflicts` 里
   `conflict_type='new'` 的行仍然存在（两条路径并存，spec §3.8.2 ②）；
3. 草稿的 `document_id` / `document_version_id` 从归属分析记录**继承**
   （spec §3.8.5），而 `source_chapter_id` 为 **NULL**（F18：第二遍的
   `new_points` 没有章节归属）。

**分层**：引擎层（`run_point_pass`）只算不写库，落库由服务层
（`run_second_pass` → `_persist_second_pass`）负责——
所以落库断言走真实 HTTP 接口，与既有 `test_second_pass_flow.py` 同构。
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.second_pass import run_point_pass
from app.llm.mock import MockProvider
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalConflict
from tests.incremental import helpers

SECOND_PASS = "/api/projects/{project_id}/incremental/analyses/{analysis_id}/second-pass"
CONFLICTS = "/api/projects/{project_id}/incremental/analyses/{analysis_id}/conflicts"


def _chain(db: Session):
    chain = helpers.build_chain(
        db,
        chapters=[("1 下单", "下单流程改动"), ("2 退款", "退款说明")],
        with_function=False,
    )
    chain["order"] = helpers.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    return chain


def _analysis_with_point(db: Session, chain: dict):
    analysis = helpers.make_analysis(db, chain, status="succeeded")
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=chain["chapters"][0].id,
        target_type="feature_point",
        target_id=chain["order"]["point"].id,
        label_type="changed",
    )
    db.flush()
    return analysis


def _new_points_payload(*points: dict) -> str:
    return json.dumps(
        {"decision": "changed", "confidence": 0.9, "new_points": list(points)},
        ensure_ascii=False,
    )


def _drafts(db: Session, analysis_id: int) -> list[BaselineNewDraft]:
    return list(
        db.scalars(
            select(BaselineNewDraft).where(BaselineNewDraft.analysis_id == analysis_id)
        ).all()
    )


# ---------------------------------------------------------------- 引擎层


def test_engine_produces_draft_alongside_new_conflict(db: Session):
    """引擎层：`new` 冲突与草稿**并存**，草稿 `source='second_pass'`。"""
    chain = _chain(db)
    analysis = _analysis_with_point(db, chain)

    provider = MockProvider(
        queue=[_new_points_payload({"name": "退款审核", "rationale": "文档新增"})]
    )
    result = run_point_pass(
        db,
        analysis=analysis,
        provider=provider,
        template=helpers.second_pass_template(db),
    )

    new_conflicts = [item for item in result.conflicts if item.conflict_type == "new"]
    assert len(new_conflicts) == 1
    assert new_conflicts[0].target_id is None
    assert new_conflicts[0].target_name == "退款审核"

    assert len(result.new_drafts) == 1
    draft = result.new_drafts[0]
    assert draft["name"] == "退款审核"
    assert draft["entity_type"] == "feature_point"
    assert draft["label_type"] == "new"
    assert draft["source"] == "second_pass"
    assert draft["rationale"] == "文档新增"
    # F18：第二遍的 `new_points` 没有章节归属
    assert draft["source_chapter_id"] is None
    # ② 型 new 完全没有基线实体可指
    assert draft["suspected_target_type"] is None
    assert draft["suspected_target_id"] is None


def test_engine_dedupes_same_name_new_points(db: Session):
    """同名新增只产**一条**草稿（否则用户要重复决策，采纳时撞同名）。"""
    chain = _chain(db)
    analysis = _analysis_with_point(db, chain)
    # 第二个目标（无功能点的功能）也参与第二遍 → 模型被调两次，
    # 两次都报出同一个新增名字。
    other = helpers.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="售后模块",
        function_name="退款",
    )
    helpers.make_conclusion(
        db,
        analysis,
        chapter_id=chain["chapters"][1].id,
        target_type="function",
        target_id=other["function"].id,
        label_type="affected",
    )
    db.flush()

    provider = MockProvider(
        queue=[
            _new_points_payload({"name": "退款审核", "rationale": "来自下单"}),
            _new_points_payload({"name": "退款审核", "rationale": "来自退款"}),
        ]
    )
    result = run_point_pass(
        db,
        analysis=analysis,
        provider=provider,
        template=helpers.second_pass_template(db),
    )

    assert result.prompted_count == 2
    assert len(result.conflicts) == 1
    assert len(result.conflicts[0].candidates) == 2
    assert len(result.new_drafts) == 1
    # 理由保留第一条（草稿只有一个理由位）
    assert result.new_drafts[0]["rationale"] == "来自下单"


def test_engine_no_new_points_produces_no_draft(db: Session):
    """没有 `new_points` → 不产生草稿。"""
    chain = _chain(db)
    analysis = _analysis_with_point(db, chain)

    result = run_point_pass(
        db,
        analysis=analysis,
        provider=MockProvider(),
        template=helpers.second_pass_template(db),
    )

    assert result.new_drafts == []


# ---------------------------------------------------------------- 落库层


def test_ac_317_second_pass_persists_draft(client: TestClient, db: Session, provider):
    """AC-317：跑完第二遍 → 草稿表新增一行，文档 / 版本从分析继承。"""
    chain = _chain(db)
    analysis = _analysis_with_point(db, chain)
    headers = helpers.login(client, chain["admin"])

    provider.queue = [
        _new_points_payload({"name": "退款审核", "rationale": "文档新增"})
    ]
    response = client.post(
        SECOND_PASS.format(project_id=chain["project"].id, analysis_id=analysis.id),
        headers=headers,
    )
    assert response.status_code == 200, response.text

    drafts = _drafts(db, analysis.id)
    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.entity_type == "feature_point"
    assert draft.name == "退款审核"
    assert draft.label_type == "new"
    assert draft.source == "second_pass"
    assert draft.status == "pending"
    assert draft.rationale == "文档新增"
    # F18：第二遍的 `new_points` 没有章节归属
    assert draft.source_chapter_id is None
    assert draft.source_chapter_title is None
    # ② 型 new 完全没有基线实体可指
    assert draft.suspected_target_type is None
    assert draft.suspected_target_id is None
    # spec §3.8.5：文档 / 版本从归属分析记录继承（非 NULL）
    assert draft.document_id == analysis.document_id
    assert draft.document_version_id == analysis.document_version_id
    assert draft.created_by == chain["admin"].id


def test_ac_317_new_conflict_still_persisted(client: TestClient, db: Session, provider):
    """既有 `new` 冲突机制**不受影响**：冲突行照旧落库。"""
    chain = _chain(db)
    analysis = _analysis_with_point(db, chain)
    headers = helpers.login(client, chain["admin"])

    provider.queue = [
        _new_points_payload({"name": "退款审核", "rationale": "文档新增"})
    ]
    response = client.post(
        SECOND_PASS.format(project_id=chain["project"].id, analysis_id=analysis.id),
        headers=headers,
    )
    assert response.status_code == 200, response.text

    conflicts = client.get(
        CONFLICTS.format(project_id=chain["project"].id, analysis_id=analysis.id),
        headers=headers,
    )
    assert conflicts.status_code == 200, conflicts.text
    body = conflicts.json()
    assert body["total"] == 1
    assert body["items"][0]["conflict_type"] == "new"
    assert body["items"][0]["target_id"] is None
    assert body["items"][0]["target_name"] == "退款审核"

    stored = db.scalars(
        select(IncrementalConflict).where(
            IncrementalConflict.analysis_id == analysis.id
        )
    ).all()
    assert len(stored) == 1
    assert stored[0].conflict_type == "new"


def test_second_pass_rerun_does_not_duplicate_draft(
    client: TestClient, db: Session, provider
):
    """第二遍重跑**不新建同名草稿**（草稿行不许物理删除，靠名字去重）。

    重跑前必须先裁决掉上一轮的 `new` 冲突——既有规则是
    「有待裁决冲突 → 409 `SECOND_PASS_CONFLICTS_PENDING`」，本期不改。
    """
    chain = _chain(db)
    analysis = _analysis_with_point(db, chain)
    headers = helpers.login(client, chain["admin"])
    url = SECOND_PASS.format(project_id=chain["project"].id, analysis_id=analysis.id)

    provider.queue = [
        _new_points_payload({"name": "退款审核", "rationale": "文档新增"})
    ]
    assert client.post(url, headers=headers).status_code == 200
    assert len(_drafts(db, analysis.id)) == 1

    # 裁决掉上一轮的 `new` 冲突（既有裁决流程，本期零改动）
    conflict = db.scalar(
        select(IncrementalConflict).where(
            IncrementalConflict.analysis_id == analysis.id,
            IncrementalConflict.conflict_type == "new",
        )
    )
    assert conflict is not None
    conflict.status = "confirmed"
    conflict.resolved_label_type = "changed"
    conflict.resolved_by = chain["admin"].id
    db.flush()

    # 重跑：冲突队列被清空（`_clear_second_pass_rows`），草稿行保留
    provider.queue = [
        _new_points_payload({"name": "退款审核", "rationale": "文档新增"})
    ]
    assert client.post(url, headers=headers).status_code == 200

    drafts = _drafts(db, analysis.id)
    assert len(drafts) == 1
    assert drafts[0].status == "pending"
