"""T198 · 评审回写（AC-314 + AC-323）。

**核心断言**：评审回写产生的 `baseline_labels` 行**必须同时**有
`incremental_labels` 映射行——不是游离标签。游离标签产出段的
`clear_previous` 清不掉，标签会越积越多（spec §3.11 路径 1 / plan §2.7）。

其余覆盖：

| 断言 | 说明 |
|---|---|
| AC-314 | `baseline_labels` 新增行 **且** `incremental_labels` 新增映射行 |
| AC-323 | 标签的 `source_analysis_id` 能联查到 `incremental_analyses.document_id`；`baseline_labels` 表**没有** `source_document_id` 列（零迁移） |
| 标签类型校验 | 传 `unchanged` / `new` → 400 `INVALID_IMPACT_REVIEW` |
| 目标已归档 | 记入 `skipped_missing`，**不报错** |
| 重复评审 | 409 `DUPLICATE_LABEL`（**不幂等**） |
| 访客 | 403 `GUEST_NOT_ALLOWED` |
| 不创建实体 | 评审回写只打标签，**不新建**功能 / 功能点 |
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select
from sqlalchemy.orm import Session

from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
)
from app.models.incremental import IncrementalLabel
from app.models.system import AuditLog
from tests.incremental import helpers as H

CHAPTERS = [("1 登录", "账号密码登录。"), ("2 支付", "支付回调处理。")]


# ------------------------------------------------------------------ 造数


def _chain(db: Session) -> dict:
    return H.build_chain(db, chapters=CHAPTERS)


def _analysis(db: Session, chain: dict):
    return H.make_analysis(db, chain, status="succeeded")


def _module(db: Session, chain: dict, name: str | None = None) -> BaselineModule:
    """一个模块。名字必须唯一——同项目同名模块有唯一键。

    `build_chain` 已经建过一个「支付模块」，这里默认用带随机后缀的名字。
    """
    module = BaselineModule(
        project_id=chain["project"].id,
        name=name or f"模块-{uuid.uuid4().hex[:6]}",
        created_by=chain["admin"].id,
    )
    db.add(module)
    db.flush()
    return module


def _function(
    db: Session,
    chain: dict,
    module: BaselineModule,
    *,
    name: str = "扫码登录",
    status: str = "active",
) -> BaselineFunction:
    function = BaselineFunction(
        project_id=chain["project"].id,
        module_id=module.id,
        name=name,
        status=status,
        created_by=chain["admin"].id,
    )
    db.add(function)
    db.flush()
    return function


def _point(
    db: Session,
    chain: dict,
    function: BaselineFunction,
    *,
    name: str = "扫码按钮",
    status: str = "active",
) -> BaselineFeaturePoint:
    point = BaselineFeaturePoint(
        project_id=chain["project"].id,
        function_id=function.id,
        name=name,
        status=status,
        created_by=chain["admin"].id,
    )
    db.add(point)
    db.flush()
    return point


def _review_url(chain: dict, analysis) -> str:
    return (
        H.BASE.format(project_id=chain["project"].id)
        + f"/analyses/{analysis.id}/impact/review"
    )


def _item(target_type: str, target_id: int, label_type: str = "affected") -> dict:
    return {
        "target_type": target_type,
        "target_id": target_id,
        "label_type": label_type,
    }


# ------------------------------------------------------------------ AC-314


def test_ac_314_review_writes_label_and_mapping(client: TestClient, db: Session):
    """AC-314：`baseline_labels` 新增行 **且** `incremental_labels` 新增映射行。

    **映射行是本 Task 的核心断言**——没有它就是游离标签，产出段清不掉。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    headers = H.login(client, chain["admin"])

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id, "affected")]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {"reviewed_count": 1, "skipped_missing": 0}

    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == function.id,
        )
    )
    assert label is not None
    assert label.label_type == "affected"
    assert label.status == "active"
    assert label.source_analysis_id == analysis.id
    assert label.revision_id is not None

    # **映射行必须存在**（不是游离标签）
    mapping = db.scalar(
        select(IncrementalLabel).where(
            IncrementalLabel.baseline_label_id == label.id,
        )
    )
    assert mapping is not None
    assert mapping.analysis_id == analysis.id
    assert mapping.target_type == "function"
    assert mapping.target_id == function.id
    assert mapping.label_type == "affected"
    assert mapping.revision_id == label.revision_id


def test_review_does_not_create_entities(client: TestClient, db: Session):
    """评审回写只**打标签**，不新建功能 / 功能点（spec §3.11 路径 1）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    headers = H.login(client, chain["admin"])

    functions_before = db.scalar(select(func.count()).select_from(BaselineFunction))
    points_before = db.scalar(select(func.count()).select_from(BaselineFeaturePoint))

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(BaselineFunction)) == (
        functions_before
    )
    assert db.scalar(select(func.count()).select_from(BaselineFeaturePoint)) == (
        points_before
    )


def test_review_feature_point(client: TestClient, db: Session):
    """功能点也能评审回写。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    point = _point(db, chain, function)
    headers = H.login(client, chain["admin"])

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("feature_point", point.id, "changed")]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["reviewed_count"] == 1

    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "feature_point",
            BaselineLabel.target_id == point.id,
        )
    )
    assert label is not None
    assert label.label_type == "changed"
    mapping = db.scalar(
        select(IncrementalLabel).where(
            IncrementalLabel.baseline_label_id == label.id
        )
    )
    assert mapping is not None


# ------------------------------------------------------------------ AC-323


def test_ac_323_label_traces_back_to_document(client: TestClient, db: Session):
    """AC-323：标签的 `source_analysis_id` 能联查到 `document_id`。

    溯源链路：`baseline_labels.source_analysis_id` →
    `incremental_analyses.document_id` → 原始文档。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    headers = H.login(client, chain["admin"])

    client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == function.id,
        )
    )
    assert label is not None
    assert label.source_analysis_id == analysis.id

    # 联查到原始文档
    source_analysis = db.get(type(analysis), label.source_analysis_id)
    assert source_analysis is not None
    assert source_analysis.document_id == chain["document"].id
    assert source_analysis.document_id == analysis.document_id


def test_ac_323_baseline_labels_has_no_source_document_id_column():
    """**零迁移**：`baseline_labels` 表**没有** `source_document_id` 列。

    溯源全靠 `source_analysis_id` 间接联查——本期不给基线标签表加列。
    """
    from app.common.db import get_engine

    columns = {
        item["name"] for item in inspect(get_engine()).get_columns("baseline_labels")
    }
    assert "source_document_id" not in columns
    assert "source_analysis_id" in columns


# ------------------------------------------------------------------ 校验


@pytest.mark.parametrize("label_type", ["unchanged", "new", "随便写的"])
def test_review_rejects_illegal_label(client: TestClient, db: Session, label_type: str):
    """非法标签 → 400 `INVALID_IMPACT_REVIEW`（不是 422）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    headers = H.login(client, chain["admin"])

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id, label_type)]},
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "INVALID_IMPACT_REVIEW"

    # 非法输入**不写标签**
    assert (
        db.scalar(
            select(func.count())
            .select_from(BaselineLabel)
            .where(BaselineLabel.target_id == function.id)
        )
        == 0
    )


def test_review_skips_archived_target(client: TestClient, db: Session):
    """目标已归档 → 记入 `skipped_missing`，**不报错**。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    archived = _function(db, chain, module, name="归档功能", status="archived")
    active = _function(db, chain, module, name="正常功能")
    headers = H.login(client, chain["admin"])

    response = client.post(
        _review_url(chain, analysis),
        json={
            "items": [
                _item("function", archived.id),
                _item("function", active.id),
            ]
        },
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {"reviewed_count": 1, "skipped_missing": 1}


def test_review_skips_archived_module_target(client: TestClient, db: Session):
    """功能本身 active，但**所属模块已归档** → 也跳过（`write_labels` 的口径）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    module.status = "archived"
    db.flush()
    headers = H.login(client, chain["admin"])

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"reviewed_count": 0, "skipped_missing": 1}


def test_review_twice_conflicts(client: TestClient, db: Session):
    """重复评审同一目标 → 409 `DUPLICATE_LABEL`（**不幂等**）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    headers = H.login(client, chain["admin"])

    url = _review_url(chain, analysis)
    payload = {"items": [_item("function", function.id)]}
    assert client.post(url, json=payload, headers=headers).status_code == 200

    response = client.post(url, json=payload, headers=headers)

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "DUPLICATE_LABEL"


def test_review_empty_items(client: TestClient, db: Session):
    """空提交 → 0 条写入，不报错（前端可能一个都没勾）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    response = client.post(
        _review_url(chain, analysis), json={"items": []}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"reviewed_count": 0, "skipped_missing": 0}


# ------------------------------------------------------------------ 审计


def test_review_writes_audit(client: TestClient, db: Session):
    """评审回写写一条 `incremental.impact.review` 审计。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    headers = H.login(client, chain["admin"])

    client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    log = db.scalar(
        select(AuditLog).where(AuditLog.action == "incremental.impact.review")
    )
    assert log is not None
    assert log.project_id == chain["project"].id
    assert log.target_type == "incremental_analysis"
    assert log.target_id == str(analysis.id)
    assert log.after_data["reviewed_count"] == 1
    assert log.after_data["skipped_missing"] == 0


# ------------------------------------------------------------------ 权限


def test_guest_cannot_review(client: TestClient, db: Session):
    """访客 → 403 `GUEST_NOT_ALLOWED`。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")
    headers = H.login(client, guest)

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"
    # 访客的请求**没有**写标签
    assert (
        db.scalar(
            select(func.count())
            .select_from(BaselineLabel)
            .where(BaselineLabel.target_id == function.id)
        )
        == 0
    )


def test_outsider_cannot_review(client: TestClient, db: Session):
    """非成员 → 403 `NOT_PROJECT_MEMBER`（既有码）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    outsider = H.make_user(db)
    headers = H.login(client, outsider)

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_member_can_review(client: TestClient, db: Session):
    """普通成员也能评审（spec §3.6：评审回写不限管理员）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    function = _function(db, chain, module)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    headers = H.login(client, member)

    response = client.post(
        _review_url(chain, analysis),
        json={"items": [_item("function", function.id)]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["reviewed_count"] == 1


def test_review_analysis_not_found(client: TestClient, db: Session):
    """分析不存在 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.post(
        H.BASE.format(project_id=chain["project"].id)
        + "/analyses/999999/impact/review",
        json={"items": []},
        headers=headers,
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"
