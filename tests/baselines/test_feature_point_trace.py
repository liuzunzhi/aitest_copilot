"""AC-263：功能点的来源追溯字段透出（12.8 期）。

背景：12.8 期要在功能点详情面板上展示【来源】气泡，而气泡文案需要
「来源文档」与「生成方式」。但 `FeaturePointOut` 一直**不带**这两个字段——
`BaselineFeaturePoint` 表上两列明明存在（04 期建的），采纳链路
（`service._trace_kwargs`）也确实写入了，只是 `list_feature_points`
的返回 dict 没把它们挑出来。

**数据在库里，接口不给**——这就是本期唯一的接口缺口。

本文件覆盖：
① 手工建的功能点：两个字段都是 `None`；
② 文档推导采纳的功能点：两字段有值，且与功能级**同源**（同一个 document id）；
③ 列表接口每项都含这两个键（键存在性，不能只测值）；
④ 写接口传这两个字段仍被 `TRACE_FIELDS_READONLY` 拦下（只读口径不变）。
"""

import json

import pytest
from sqlalchemy import select

from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.baseline import BaselineFeaturePoint
from app.models.incremental import PromptTemplate
from tests.baselines.helpers import create_feature_point, create_function, create_module
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines"


@pytest.fixture
def provider() -> MockProvider:
    """测试专用 Mock；`client` 夹具收尾时清空所有依赖覆盖。"""
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _derive_template(db) -> PromptTemplate:
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    return template


def _derive_and_adopt(client, db, project, admin, headers, provider) -> tuple[int, int]:
    """走真实「推导 → 采纳」，产出一条文档推导的功能点。

    返回 `(document_id, feature_point_id)`。
    """
    template = _derive_template(db)
    document, version, _chapters = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [
        json.dumps(
            {
                "modules": [
                    {
                        "name": "用户登录",
                        "description": "用户登录描述",
                        "functions": [
                            {
                                "name": "账号密码登录",
                                "description": "账号密码登录描述",
                                "feature_points": [
                                    {"name": "错误次数限制", "description": "点描述"}
                                ],
                            }
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        )
    ]

    created = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    ).json()

    adopted = client.post(
        BASE.format(project_id=project.id) + f"/derive/{created['id']}/adopt",
        json={
            "candidates": [
                {"candidate_id": created["candidates"][0]["id"], "action": "create"}
            ]
        },
        headers=headers,
    )
    assert adopted.status_code == 200, adopted.text

    point = db.scalar(
        select(BaselineFeaturePoint).where(
            BaselineFeaturePoint.project_id == project.id
        )
    )
    assert point is not None, "采纳后应有功能点"
    return document.id, point.id


# ---------------------------------------------------------------- AC-263


def test_ac_263_manual_point_has_no_trace(client, db, project, headers):
    """手工建的功能点：两个来源字段都是 None（不是缺键，是显式 None）。"""
    module = create_module(client, headers, project.id, "支付模块")
    function = create_function(
        client, headers, project.id, module["id"], "下单"
    )
    point = create_feature_point(
        client, headers, project.id, function["id"], "填写收货地址"
    )

    assert point["source_document_id"] is None
    assert point["source_method"] is None

    response = client.get(
        BASE.format(project_id=project.id)
        + f"/functions/{function['id']}/feature-points",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    items = response.json()
    assert len(items) == 1
    assert items[0]["source_document_id"] is None
    assert items[0]["source_method"] is None


def test_ac_263_derived_point_exposes_document_and_method(
    client, db, project, admin, headers, provider
):
    """文档推导采纳的功能点：两字段有值，且与功能级同源。"""
    document_id, point_id = _derive_and_adopt(
        client, db, project, admin, headers, provider
    )

    point = db.scalar(
        select(BaselineFeaturePoint).where(BaselineFeaturePoint.id == point_id)
    )
    # 库里早就写进去了（04 期就有这两列 + `_trace_kwargs` 写入）
    assert point.source_document_id == document_id
    assert point.source_method == "baseline_reverse"

    response = client.get(
        BASE.format(project_id=project.id)
        + f"/functions/{point.function_id}/feature-points",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    row = next(r for r in response.json() if r["id"] == point_id)
    assert row["source_document_id"] == document_id
    assert row["source_method"] == "baseline_reverse"

    # 与父功能同源：同一个 document id（前端靠它复用已有的文档名映射）
    function_response = client.get(
        BASE.format(project_id=project.id) + "/functions", headers=headers
    )
    fn = next(
        r
        for r in function_response.json()["items"]
        if r["id"] == point.function_id
    )
    assert fn["source_document_id"] == row["source_document_id"]
    assert fn["source_method"] == row["source_method"]


def test_ac_263_list_response_always_has_trace_keys(client, db, project, headers):
    """列表接口每项都含这两个键——前端不能靠「键不存在」来判断有无来源。"""
    module = create_module(client, headers, project.id, "支付模块")
    function = create_function(
        client, headers, project.id, module["id"], "下单"
    )
    create_feature_point(client, headers, project.id, function["id"], "填写地址")

    response = client.get(
        BASE.format(project_id=project.id)
        + f"/functions/{function['id']}/feature-points",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    row = response.json()[0]
    assert "source_document_id" in row
    assert "source_method" in row


def test_ac_263_trace_fields_still_readonly(client, db, project, headers):
    """写接口传这两个字段 → 400 TRACE_FIELDS_READONLY（只读口径不变）。"""
    module = create_module(client, headers, project.id, "支付模块")
    function = create_function(
        client, headers, project.id, module["id"], "下单"
    )
    point = create_feature_point(
        client, headers, project.id, function["id"], "填写地址"
    )

    response = client.patch(
        BASE.format(project_id=project.id) + f"/feature-points/{point['id']}",
        json={"name": "改个名", "source_method": "incremental_new"},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["code"] == "TRACE_FIELDS_READONLY"
    assert body["fields"] == ["source_method"]

    # 新建时传同样被拒
    response = client.post(
        BASE.format(project_id=project.id)
        + f"/functions/{function['id']}/feature-points",
        json={"name": "再来一个", "source_document_id": 123},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert response.json()["code"] == "TRACE_FIELDS_READONLY"
    assert response.json()["fields"] == ["source_document_id"]
