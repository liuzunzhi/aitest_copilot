"""AC-483（后端段）：`function_desc` / `api_info` 四层读写与快照。

17 期新增两列（字段分工）：
- `function_desc` —— 功能描述（业务概述 / 操作方式 / 价值说明）
- `api_info` —— 接口信息（接口路径 / 请求方式 / 请求数据 / 返回数据）

本文件只验证 **T285a（schema + 服务层读写）** 的部分：
- 模块 / 功能 / 功能点 / 候选四层读写往返一致；
- 不传 = 不改（与 `description` / 三字段同口径）；
- 快照 `structure_json` 含两字段（历史快照不丢信息）；
- 超长（> 500）→ 422。

候选的**写入侧**（推导引擎产出候选）属 T286；这里只验证候选的**读侧**。
"""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.baseline_derive import BaselineDerive, BaselineDeriveCandidate
from app.models.incremental import PromptTemplate
from tests.baselines.helpers import (
    BASE,
    create_feature_point,
    create_function,
    create_module,
    submit_review,
)

FD = "业务概述：账号登录；操作方式：输入账号密码点击登录；价值说明：进入系统"
AI = "接口路径：/login\n请求方式：POST\n请求数据：username、pwd\n返回数据：cookie、username、dirlist"


def _module_items(client: TestClient, headers, project_id: int) -> list[dict]:
    response = client.get(
        BASE.format(project_id=project_id) + "/modules", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _function_items(client: TestClient, headers, project_id: int) -> list[dict]:
    response = client.get(
        BASE.format(project_id=project_id) + "/functions", headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()["items"]


def _point_items(
    client: TestClient, headers, project_id: int, function_id: int
) -> list[dict]:
    response = client.get(
        BASE.format(project_id=project_id)
        + f"/functions/{function_id}/feature-points",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


# ------------------------------------------------------------------ 四层读写往返


def test_ac_483_module_round_trip(client: TestClient, project, headers):
    """模块：新建 → 读列表 → 改 → 再读，两个新字段逐字一致。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        function_desc=FD, api_info=AI,
    )
    assert module["function_desc"] == FD
    assert module["api_info"] == AI

    listed = next(
        item for item in _module_items(client, headers, project.id)
        if item["id"] == module["id"]
    )
    assert listed["function_desc"] == FD
    assert listed["api_info"] == AI

    response = client.patch(
        BASE.format(project_id=project.id) + f"/modules/{module['id']}",
        json={"function_desc": "业务概述：账号登录（新版）"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["function_desc"] == "业务概述：账号登录（新版）"
    assert body["api_info"] == AI

    listed = next(
        item for item in _module_items(client, headers, project.id)
        if item["id"] == module["id"]
    )
    assert listed["function_desc"] == "业务概述：账号登录（新版）"
    assert listed["api_info"] == AI


def test_ac_483_function_round_trip(client: TestClient, project, headers):
    """功能：新建 → 读列表 → 改 → 再读，两个新字段逐字一致。"""
    module = create_module(client, headers, project.id, "账号模块")
    function = create_function(
        client, headers, project.id, module["id"], "账号密码登录",
        function_desc=FD, api_info=AI,
    )
    assert function["function_desc"] == FD
    assert function["api_info"] == AI

    listed = next(
        item for item in _function_items(client, headers, project.id)
        if item["id"] == function["id"]
    )
    assert listed["function_desc"] == FD
    assert listed["api_info"] == AI

    response = client.patch(
        BASE.format(project_id=project.id) + f"/functions/{function['id']}",
        json={"api_info": "接口路径：/login\n请求方式：POST"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["api_info"] == "接口路径：/login\n请求方式：POST"
    assert body["function_desc"] == FD


def test_ac_483_feature_point_round_trip(client: TestClient, project, headers):
    """功能点：新建 → 读列表 → 改 → 再读，两个新字段逐字一致。"""
    module = create_module(client, headers, project.id, "账号模块")
    function = create_function(client, headers, project.id, module["id"], "账号密码登录")
    point = create_feature_point(
        client, headers, project.id, function["id"], "扫码入口",
        function_desc="扫码登录入口", api_info="接口路径：/qrlogin/status",
    )
    assert point["function_desc"] == "扫码登录入口"
    assert point["api_info"] == "接口路径：/qrlogin/status"

    listed = next(
        item for item in _point_items(client, headers, project.id, function["id"])
        if item["id"] == point["id"]
    )
    assert listed["function_desc"] == "扫码登录入口"
    assert listed["api_info"] == "接口路径：/qrlogin/status"

    response = client.patch(
        BASE.format(project_id=project.id) + f"/feature-points/{point['id']}",
        json={"function_desc": "扫码登录入口（新版）"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["function_desc"] == "扫码登录入口（新版）"
    assert body["api_info"] == "接口路径：/qrlogin/status"


# ------------------------------------------------------------------ 不传 = 不改 / 缺省为 None / 超长 422


def test_ac_483_creating_without_new_fields_gives_null(client: TestClient, project, headers):
    """不传两字段创建 → 两字段为 `None`（存量兼容）。"""
    module = create_module(client, headers, project.id, "老模块")
    assert module["function_desc"] is None
    assert module["api_info"] is None

    function = create_function(client, headers, project.id, module["id"], "老功能")
    assert function["function_desc"] is None
    assert function["api_info"] is None

    point = create_feature_point(client, headers, project.id, function["id"], "老功能点")
    assert point["function_desc"] is None
    assert point["api_info"] is None


def test_ac_483_omitting_new_fields_keeps_values(client: TestClient, project, headers):
    """只传名称 → 两个新字段保持原值（不传 = 不改）。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        function_desc=FD, api_info=AI,
    )
    function = create_function(
        client, headers, project.id, module["id"], "账号密码登录",
        function_desc=FD, api_info=AI,
    )
    point = create_feature_point(
        client, headers, project.id, function["id"], "扫码入口",
        function_desc=FD, api_info=AI,
    )

    response = client.patch(
        BASE.format(project_id=project.id) + f"/modules/{module['id']}",
        json={"name": "账号模块（改名）"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["function_desc"] == FD
    assert response.json()["api_info"] == AI

    response = client.patch(
        BASE.format(project_id=project.id) + f"/functions/{function['id']}",
        json={"name": "账号密码登录（改名）"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["function_desc"] == FD
    assert response.json()["api_info"] == AI

    response = client.patch(
        BASE.format(project_id=project.id) + f"/feature-points/{point['id']}",
        json={"name": "扫码入口（改名）"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["function_desc"] == FD
    assert response.json()["api_info"] == AI


def test_ac_483_too_long_new_fields_is_422(client: TestClient, project, headers):
    """超长（> 500）→ 422（与 `description` 同宽）。"""
    response = client.post(
        BASE.format(project_id=project.id) + "/modules",
        json={"name": "超长模块", "function_desc": "x" * 501},
        headers=headers,
    )
    assert response.status_code == 422, response.status_code

    module = create_module(client, headers, project.id, "账号模块")
    response = client.post(
        BASE.format(project_id=project.id) + "/functions",
        json={
            "module_id": module["id"],
            "name": "超长功能",
            "api_info": "x" * 501,
        },
        headers=headers,
    )
    assert response.status_code == 422, response.status_code


def test_ac_483_function_new_field_change_bumps_version_no(
    client: TestClient, project, headers
):
    """功能的新字段变更算内容变更 → `version_no` +1（与三字段同口径）。"""
    module = create_module(client, headers, project.id, "账号模块")
    function = create_function(
        client, headers, project.id, module["id"], "账号密码登录",
        function_desc=FD,
    )
    assert function["version_no"] == 1

    response = client.patch(
        BASE.format(project_id=project.id) + f"/functions/{function['id']}",
        json={"function_desc": "业务概述：账号登录（新版）"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["version_no"] == 2


# ------------------------------------------------------------------ 候选（读侧）


def test_ac_483_derive_detail_candidate_returns_new_fields(
    client: TestClient, db: Session, project, admin, headers
):
    """候选详情接口返回两个新字段（读写往返的「候选」层读侧）。"""
    from tests.incremental.helpers import make_document_version

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    derive = BaselineDerive(
        project_id=project.id,
        document_id=document.id,
        document_version_id=version.id,
        template_id=template.id,
        template_version=template.version_no,
        provider="mock",
        status="succeeded",
        created_by=admin.id,
    )
    db.add(derive)
    db.flush()
    candidate = BaselineDeriveCandidate(
        project_id=project.id,
        derive_id=derive.id,
        parent_id=None,
        entity_type="module",
        name="账号模块",
        description="补充说明",
        ui_elements="用户名输入框",
        constraints="仅支持手机号",
        expected_results="登录成功",
        function_desc=FD,
        api_info=AI,
        status="pending",
    )
    db.add(candidate)
    db.flush()

    response = client.get(
        BASE.format(project_id=project.id) + f"/derive/{derive.id}",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    top = response.json()["candidates"][0]
    assert top["function_desc"] == FD
    assert top["api_info"] == AI
    # 既有三字段与补充说明不受影响
    assert top["ui_elements"] == "用户名输入框"
    assert top["description"] == "补充说明"


# ------------------------------------------------------------------ 快照含两字段


def test_ac_483_snapshot_contains_new_fields(
    client: TestClient, project, headers, reviewer_headers
):
    """审核通过的快照 `structure_json` 三层都含两个新字段（不丢信息）。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        function_desc=FD, api_info=AI,
    )
    function = create_function(
        client, headers, project.id, module["id"], "账号密码登录",
        function_desc=FD, api_info=AI,
    )
    create_feature_point(
        client, headers, project.id, function["id"], "扫码入口",
        function_desc="扫码登录入口", api_info="接口路径：/qrlogin/status",
    )

    submitted = submit_review(client, headers, project.id)
    response = client.post(
        BASE.format(project_id=project.id) + f"/reviews/{submitted['id']}/approve",
        json={"comment": "通过"},
        headers=reviewer_headers,
    )
    assert response.status_code == 200, response.text

    detail = client.get(
        BASE.format(project_id=project.id) + f"/revisions/{submitted['id']}",
        headers=headers,
    )
    assert detail.status_code == 200, detail.text
    tree = detail.json()["structure"]
    node = tree[0]
    assert node["function_desc"] == FD
    assert node["api_info"] == AI

    fn_node = node["functions"][0]
    assert fn_node["function_desc"] == FD
    assert fn_node["api_info"] == AI

    point_node = fn_node["feature_points"][0]
    assert point_node["function_desc"] == "扫码登录入口"
    assert point_node["api_info"] == "接口路径：/qrlogin/status"
