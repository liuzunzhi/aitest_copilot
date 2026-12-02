"""AC-290 ~ AC-292 · 单章容错（12.10 期 T181.5）。

**为什么要有这个文件**：用户 2026-12-02 在真实环境实测踩到——
某章模型返回非法 JSON，整个增量分析直接失败，前面章节的成果也拿不到。
改造后：**单章容错**，失败章节记进 `stats.failed_chapters`，后续章节照跑，
整体状态标记为 `partial`（部分成功）。

三条断言：

- AC-290：3 章里第 2 章坏 JSON → 第 1、3 章结论**正常落库**，接口 201，状态 `partial`；
- AC-291：`partial` 的详情里有 `error_code` / `failed_chapter_count`，状态筛选能筛出来；
- AC-292：**全部**章节都坏 → 仍然算整次失败（`failed` + 502），
  「部分成功」只在「至少一章成功」时成立。

全部走 `MockProvider`，**不产生任何真实网络请求**。
"""

import json

import pytest
from sqlalchemy import select

from app.models.incremental import IncrementalAnalysis, IncrementalConclusion
from tests.incremental import helpers as H

CHAPTERS = [
    ("1. 概述", "概述内容"),
    ("2. 流程", "流程内容"),
    ("3. 附录", "附录内容"),
]


def _chain(db):
    return H.build_chain(db, chapters=CHAPTERS)


def _ok_payload(function_id: int) -> str:
    return json.dumps(
        {"conclusions": [H.conclusion_payload(target_id=function_id, label_type="changed")]}
    )


def _analysis_of(db, project_id: int) -> IncrementalAnalysis:
    return db.scalar(
        select(IncrementalAnalysis)
        .where(IncrementalAnalysis.project_id == project_id)
        .order_by(IncrementalAnalysis.id.desc())
    )


# ---------------------------------------------------------------- AC-290


def test_ac_290_one_bad_chapter_keeps_the_rest(client, db, provider):
    """中间一章坏 JSON：前后两章照常落库，整体 partial，不 502。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    function_id = chain["structure"]["function"].id
    provider.queue = [_ok_payload(function_id), "not-a-json", _ok_payload(function_id)]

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
    body = response.json()
    assert body["status"] == "partial"

    analysis = _analysis_of(db, chain["project"].id)
    assert analysis.status == "partial"
    assert analysis.error_code == "LLM_OUTPUT_INVALID"
    assert analysis.finished_at is not None

    # 三章都调用了（没有因中间一章失败就中止）
    assert len(provider.calls) == 3

    # 第 1、3 章的结论落库了，第 2 章没有
    rows = db.scalars(
        select(IncrementalConclusion)
        .where(IncrementalConclusion.analysis_id == analysis.id)
        .order_by(IncrementalConclusion.chapter_id)
    ).all()
    assert [row.chapter_id for row in rows] == [
        chain["chapters"][0].id,
        chain["chapters"][2].id,
    ]


def test_ac_290_failed_chapter_recorded_in_stats(client, db, provider):
    """失败章节进 `stats.failed_chapters`，含原因。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    function_id = chain["structure"]["function"].id
    provider.queue = [_ok_payload(function_id), "not-a-json", _ok_payload(function_id)]

    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )

    stats = response.json()["stats"]
    assert stats["failed_chapter_count"] == 1
    assert stats["failed_chapters"][0]["chapter_id"] == chain["chapters"][1].id
    assert stats["failed_chapters"][0]["chapter_title"] == "2. 流程"
    assert stats["failed_chapters"][0]["code"] == "LLM_OUTPUT_INVALID"
    # 成功章节的结论数照常统计
    assert stats["conclusion_count"] == 2


def test_ac_290_provider_exception_also_tolerated(client, db, provider):
    """模型调用直接抛异常（网络抖动）也是单章容错，不是整次失败。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    function_id = chain["structure"]["function"].id

    class FlakyProvider:
        name = "mock"

        def __init__(self):
            self.calls = []

        def chat(self, request):
            self.calls.append(request)
            if len(self.calls) == 2:
                raise RuntimeError("upstream boom")
            return type(
                "R",
                (),
                {
                    "content": _ok_payload(function_id),
                    "usage": None,
                    "model": "mock",
                    "raw": {},
                },
            )()

    from app.llm.provider import get_provider
    from app.main import app as fastapi_app

    fastapi_app.dependency_overrides[get_provider] = lambda: FlakyProvider()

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
    body = response.json()
    assert body["status"] == "partial"
    assert body["stats"]["failed_chapter_count"] == 1
    assert body["stats"]["failed_chapters"][0]["code"] == "LLM_CALL_FAILED"


# ---------------------------------------------------------------- AC-291


def test_ac_291_partial_detail_and_status_filter(client, db, provider):
    """详情带失败章节信息；`status=partial` 能筛出来。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    function_id = chain["structure"]["function"].id
    provider.queue = [_ok_payload(function_id), "not-a-json", _ok_payload(function_id)]

    url = H.ANALYSES.format(project_id=chain["project"].id)
    created = client.post(
        url,
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    analysis_id = created.json()["id"]

    detail = client.get(f"{url}/{analysis_id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["status"] == "partial"
    assert body["error_code"] == "LLM_OUTPUT_INVALID"
    assert body["error_message"]
    assert body["stats"]["failed_chapter_count"] == 1

    filtered = client.get(url, params={"status": "partial"}, headers=headers)
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["status"] == "partial"


def test_ac_291_partial_allows_second_pass(client, db, provider):
    """partial 也允许跑第二遍——已有结论是有效的，不该被卡住。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    function_id = chain["structure"]["function"].id
    provider.queue = [_ok_payload(function_id), "not-a-json", _ok_payload(function_id)]

    url = H.ANALYSES.format(project_id=chain["project"].id)
    created = client.post(
        url,
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )
    analysis_id = created.json()["id"]

    from tests.incremental.helpers import second_pass_template

    assert db.get(type(chain["template"]), second_pass_template(db).id) is not None
    provider.queue = [
        json.dumps(
            {
                "decision": "changed",
                "confidence": 0.9,
                "rationale": "确认变更",
                "new_points": [],
            }
        )
    ]

    response = client.post(
        f"{url}/{analysis_id}/second-pass", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["second_pass_status"] == "succeeded"


# ---------------------------------------------------------------- AC-292


def test_ac_292_all_chapters_bad_is_still_failure(client, db, provider):
    """全部章节都坏 → 仍是整次失败（`failed` + 502），不许报成功。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = ["not-a-json", "not-a-json", "not-a-json"]

    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    assert response.json()["code"] == "LLM_CALL_FAILED"

    analysis = _analysis_of(db, chain["project"].id)
    assert analysis.status == "failed"
    assert analysis.error_code
    rows = db.scalars(
        select(IncrementalConclusion).where(
            IncrementalConclusion.analysis_id == analysis.id
        )
    ).all()
    assert rows == []


def test_ac_292_single_bad_chapter_only_is_failure(client, db, provider):
    """只有一章、且这一章坏了 → 也是整次失败（没有「部分」可言）。"""
    chain = H.build_chain(db, chapters=[("1. 概述", "概述内容")])
    headers = H.login(client, chain["admin"])
    provider.queue = ["not-a-json"]

    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    analysis = _analysis_of(db, chain["project"].id)
    assert analysis.status == "failed"


@pytest.mark.parametrize(
    ("label_type", "payload_key"),
    [
        ("changed", "changed"),
    ],
)
def test_ac_292_invalid_item_only_drops_that_item(client, db, provider, label_type, payload_key):
    """单条结论字段非法 → 只丢那一条，同章其余结论照常落库。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    function_id = chain["structure"]["function"].id
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    {"target_type": "function", "target_id": function_id, "label_type": "changed"},
                    {"target_type": "function", "label_id": function_id, "label_type": "changed"},
                    H.conclusion_payload(target_id=function_id, label_type="changed"),
                ]
            }
        ),
        _ok_payload(function_id),
        _ok_payload(function_id),
    ]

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
    body = response.json()
    assert body["status"] == "succeeded"
    # 三章各落 1 条（第 1 章的两条合法结论同目标，章内去重只留第一条）
    assert body["stats"]["conclusion_count"] == 3
    assert any(
        item["code"] == "INCREMENTAL_ITEM_INVALID"
        for item in body["stats"]["discarded"]
    )
