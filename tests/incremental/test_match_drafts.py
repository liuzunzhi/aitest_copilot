"""新增类结果落草稿（15 期 T237 · Tab ② 的数据来源）。

**这个文件守什么**

1. **新增类结果同事务落草稿**：`execute_match_run` 写完结果行后立刻落
   `baseline_new_drafts`（`status='pending'` / `label_type='new'`）——
   「跑完分析」Tab ② 就有内容，不需要用户先点一次【应用变更】。
2. **溯源继承**：草稿的 `document_id` / `document_version_id` 从归属分析记录
   **继承**（spec §3.8.5），章节取结果行的 `root_chapter_id`。
3. **幂等**：已是草稿的行（`draft_id` 非空）不重复写。
4. **只有新增类落草稿**：`changed` / `affected` 行走标签通道，不进草稿队列。
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalMatchResult
from tests.incremental import helpers as H
from tests.incremental.test_match_api import (
    _baseline_function,
    _body,
    _run,
    _url,
)


def _new_result_analysis(client: TestClient, db: Session):
    """建分析并跑出**新增类**结果（Mock 默认判 null）。"""
    chain = H.build_chain(db, chapters=[("1 登录", "扫码登录。\n指纹登录。")])
    _baseline_function(db, chain)
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body(chain), headers=headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["analysis_id"]
    summary, _provider, analysis, _m = _run(db, chain, analysis_id)
    return chain, analysis, summary


def _drafts(db: Session, analysis_id: int) -> list[BaselineNewDraft]:
    return list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        )
    )


def test_new_results_create_pending_drafts(client: TestClient, db: Session):
    """每条新增类结果 → 一行 `pending` / `label_type='new'` 草稿。"""
    _chain_, analysis, summary = _new_result_analysis(client, db)

    drafts = _drafts(db, analysis.id)

    assert summary.result_count == len(drafts) > 0
    assert {row.status for row in drafts} == {"pending"}
    assert {row.label_type for row in drafts} == {"new"}
    assert {row.source for row in drafts} == {"first_pass"}


def test_drafts_inherit_document_trace(client: TestClient, db: Session):
    """草稿继承归属分析的文档 / 版本与结果行的根章节。"""
    _chain_, analysis, _summary = _new_result_analysis(client, db)

    drafts = _drafts(db, analysis.id)

    for draft in drafts:
        assert draft.document_id == analysis.document_id
        assert draft.document_version_id == analysis.document_version_id
        assert draft.source_chapter_id is not None


def test_match_row_links_back_to_draft(client: TestClient, db: Session):
    """结果行的 `draft_id` 回填草稿 id（双向可追溯）。"""
    _chain_, analysis, _summary = _new_result_analysis(client, db)

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id,
            IncrementalMatchResult.category == "new",
            IncrementalMatchResult.status == "active",
        )
    ).all()
    drafts = _drafts(db, analysis.id)
    draft_ids = {draft.id for draft in drafts}

    assert rows
    assert all(row.draft_id in draft_ids for row in rows)


def test_materialize_is_idempotent(client: TestClient, db: Session):
    """已落过草稿的行不重复写（`draft_id` 非空跳过）。"""
    from app.incremental import service as inc_service

    _chain_, analysis, _summary = _new_result_analysis(client, db)
    before = len(_drafts(db, analysis.id))

    created = inc_service.materialize_new_drafts(db, analysis=analysis)

    assert created == 0
    assert len(_drafts(db, analysis.id)) == before


def test_changed_results_do_not_create_drafts(client: TestClient, db: Session):
    """`changed` 行走标签通道，**不进**草稿队列。"""
    chain = H.build_chain(db, chapters=[("1 登录", "账号密码登录。")])
    function = _baseline_function(db, chain)
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body(chain), headers=headers)
    analysis_id = response.json()["analysis_id"]
    queue = [
        json.dumps(
            {
                "match": "modify",
                "matched_target_type": "function",
                "matched_target_id": function.id,
                "impact_level": "low",
                "confidence": 0.9,
                "reasons": ["同一功能"],
            }
        )
    ]

    _summary, _provider, analysis, _m = _run(db, chain, analysis_id, queue=queue)

    assert db.scalar(
        select(func.count())
        .select_from(IncrementalMatchResult)
        .where(
            IncrementalMatchResult.analysis_id == analysis.id,
            IncrementalMatchResult.category == "changed",
        )
    ) == 1
    assert _drafts(db, analysis.id) == []
