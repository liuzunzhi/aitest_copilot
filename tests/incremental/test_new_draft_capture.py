"""AC-316 / D19：第一遍的 `new` 转成草稿，越界仍然丢弃（13 期 T191）。

- `new` 的 `target_id` 指向**已存在**的基线实体 → 落 `baseline_new_drafts`，
  `suspected_target_*` 保留溯源线索；
- 越界（模型编 id）仍按 `INCREMENTAL_TARGET_OUT_OF_BASELINE` 丢弃，**不进草稿表**；
- 草稿的 `document_id` / `document_version_id` 从归属分析记录继承（spec §3.8.5）。
"""

import json
from decimal import Decimal

from sqlalchemy import select

from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalConclusion
from tests.incremental import helpers as H


def _analyze(client, chain, provider, conclusions: list[dict]) -> dict:
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": conclusions})]
    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _drafts(db, analysis_id: int) -> list[BaselineNewDraft]:
    return list(
        db.scalars(
            select(BaselineNewDraft).where(BaselineNewDraft.analysis_id == analysis_id)
        ).all()
    )


def test_ac_316_new_function_captured_as_draft(client, db, provider):
    """功能被判为 new → 草稿行带齐溯源字段，结论表与 `discarded` 都为空。"""
    chain = H.build_chain(db)
    function = chain["structure"]["function"]

    body = _analyze(
        client,
        chain,
        provider,
        [
            H.conclusion_payload(
                target_type="function",
                target_id=function.id,
                label_type="new",
                confidence=0.75,
                rationale="本期新增扫码登录能力",
            )
        ],
    )

    assert body["status"] == "succeeded"
    assert body["stats"]["dropped_new_count"] == 0
    assert body["stats"]["discarded"] == []
    assert body["stats"]["conclusion_count"] == 0
    assert (
        db.scalar(
            select(IncrementalConclusion).where(
                IncrementalConclusion.analysis_id == body["id"]
            )
        )
        is None
    )

    drafts = _drafts(db, body["id"])
    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.project_id == chain["project"].id
    assert draft.entity_type == "function"
    assert draft.name == function.name
    assert draft.label_type == "new"
    assert draft.source == "first_pass"
    assert draft.status == "pending"
    assert draft.confidence == Decimal("0.75")
    assert draft.rationale == "本期新增扫码登录能力"
    assert draft.source_chapter_id == chain["chapters"][0].id
    assert draft.source_chapter_title == chain["chapters"][0].title
    assert draft.suspected_target_type == "function"
    assert draft.suspected_target_id == function.id
    # spec §3.8.5：文档 / 版本从归属分析记录继承，不从章节反查
    assert draft.document_id == chain["document"].id
    assert draft.document_version_id == chain["version"].id
    assert draft.created_by == chain["admin"].id


def test_ac_316_new_feature_point_keeps_entity_type(client, db, provider):
    """功能点被判为 new → 草稿的 `entity_type` 跟着目标类型走。"""
    chain = H.build_chain(db)
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="扫码模块",
        function_name="扫码登录",
        point_name="扫码登录按钮",
    )
    point = structure["point"]

    body = _analyze(
        client,
        chain,
        provider,
        [
            H.conclusion_payload(
                target_type="feature_point", target_id=point.id, label_type="new"
            )
        ],
    )

    drafts = _drafts(db, body["id"])
    assert len(drafts) == 1
    assert drafts[0].entity_type == "feature_point"
    assert drafts[0].name == point.name
    assert drafts[0].suspected_target_type == "feature_point"
    assert drafts[0].suspected_target_id == point.id


def test_out_of_baseline_new_still_discarded(client, db, provider):
    """D19 红线：越界判定先于 new，编出来的 id 不进草稿表。"""
    chain = H.build_chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [
            H.conclusion_payload(
                target_type="function", target_id=999999, label_type="new"
            )
        ],
    )

    assert body["stats"]["discarded_count"] == 1
    assert body["stats"]["discarded"][0]["code"] == "INCREMENTAL_TARGET_OUT_OF_BASELINE"
    assert body["stats"]["discarded"][0]["target_id"] == 999999
    assert _drafts(db, body["id"]) == []
