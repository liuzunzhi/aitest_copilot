"""AC-248 ~ AC-250、AC-254：功能基线的三个结构化字段（12.7-structured-description）。

12.7 期把 `description`（一整段纯文本）拆成三个结构化字段：

- `ui_elements` —— 界面元素（如「用户名输入框、密码输入框、登录按钮」）
- `constraints` —— 约束条件（如「仅支持手机号」）
- `expected_results` —— 预期结果（如「点击登录能成功」）

**向后兼容的承诺**（spec §2.3）：

- `description` **保留**，语义降级为「补充说明」；
- 三字段全空的存量对象，在 05 期 prompt 里**自动退回用 `description`**——
  12.6 期刚做出来的比对能力**一行都不丢**；
- 六个写接口的三字段全部可选，**不传 = 不改**。
"""

import json

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.common.db import get_engine
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from app.models.baseline_derive import BaselineDerive, BaselineDeriveCandidate
from app.models.incremental import PromptTemplate
from app.models.system import AuditLog
from tests.baselines.helpers import (
    BASE,
    create_feature_point,
    create_function,
    create_module,
    submit_review,
)
from tests.common.migration_head import assert_migration_at_least

UI = "用户名输入框、密码输入框、登录按钮"
CS = "仅支持手机号"
ER = "点击登录能成功"

STRUCTURED_TABLES = (
    "baseline_modules",
    "baseline_functions",
    "baseline_feature_points",
    "baseline_derive_candidates",
)
STRUCTURED_COLUMNS = ("ui_elements", "constraints", "expected_results")


# ------------------------------------------------------------------ AC-248


def test_ac_248_four_tables_have_structured_columns():
    """四张表各有三个可空列（结构层三张 + 候选一张）。"""
    engine = get_engine()
    for table in STRUCTURED_TABLES:
        columns = {
            item["name"]: item
            for item in inspect(engine).get_columns(table)
        }
        for name in STRUCTURED_COLUMNS:
            assert name in columns, f"{table} 缺列 {name}"
            assert columns[name]["nullable"] is True, f"{table}.{name} 应可空"


def test_ac_248_legacy_rows_have_null_structured(db, project, admin):
    """存量行的三列全为 `NULL`——**零数据迁移**。

    带 `server_default` 会给存量行塞一个假的空串（「用户从没填过这三个字段」
    才是事实），所以迁移里不加默认值。
    """
    module = BaselineModule(project_id=project.id, name="存量模块", created_by=admin.id)
    db.add(module)
    db.flush()
    assert module.ui_elements is None
    assert module.constraints is None
    assert module.expected_results is None


def test_ac_248_migration_head_is_0035(db: Session):  # noqa: F821
    """迁移 `0035`（引用图软作废层）**已应用**。

    用「不低于」而不是「等于」——新增迁移后本断言依然成立。
    详见 `tests/common/migration_head.py`。
    """
    assert_migration_at_least(db, "0035")


def test_ac_248_derive_template_was_upgraded(db):
    """推导模板的输出契约含三个新键，且 `version_no` 已升到 **2**（或更高）。

    **用「不低于」口径**（`>= 2`）：`0030` 把正文升到 V2（`version_no` 1 → 2），
    16 期 `0042` 又追加了【命名口径】段（`version_no` 2 → 3）——
    **正文变了版本号就要 +1** 是本项目的既定口径（见 `0030` 与
    `template_service.update_template`），所以这里钉「不低于 2」而不是「等于 2」。
    写死等值 = 每加一期改模板的迁移就要手改这里。
    """
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    assert template.version_no >= 2, "模板正文变了，版本号必须 +1"
    for key in STRUCTURED_COLUMNS:
        assert key in template.system_prompt, f"模板正文缺 {key}"


# ------------------------------------------------------------------ AC-249


def test_ac_249_write_and_read_structured(client, project, headers):
    """写接口接受三字段，读接口逐字返回。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        description="补充说明", ui_elements=UI, constraints=CS, expected_results=ER,
    )
    assert module["ui_elements"] == UI
    assert module["constraints"] == CS
    assert module["expected_results"] == ER
    assert module["description"] == "补充说明"

    function = create_function(
        client, headers, project.id, module["id"], "账号密码登录",
        ui_elements=UI, constraints=CS, expected_results=ER,
    )
    assert function["ui_elements"] == UI

    point = create_feature_point(
        client, headers, project.id, function["id"], "扫码入口",
        ui_elements="扫一扫图标", constraints="仅移动端", expected_results="打开扫码页",
    )
    assert point["ui_elements"] == "扫一扫图标"
    assert point["expected_results"] == "打开扫码页"

    # 列表接口也带三字段
    response = client.get(
        BASE.format(project_id=project.id) + "/functions", headers=headers
    )
    target = next(
        item for item in response.json()["items"] if item["id"] == function["id"]
    )
    assert target["ui_elements"] == UI
    assert target["constraints"] == CS
    assert target["expected_results"] == ER


def test_ac_249_partial_update_keeps_other_fields(client, project, headers):
    """只传 `constraints` → 其余两字段**保持原值**。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        ui_elements=UI, constraints=CS, expected_results=ER,
    )
    response = client.patch(
        BASE.format(project_id=project.id) + f"/modules/{module['id']}",
        json={"constraints": "支持手机号与邮箱"}, headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["constraints"] == "支持手机号与邮箱"
    assert body["ui_elements"] == UI
    assert body["expected_results"] == ER


def test_ac_249_omitting_structured_keeps_values(client, project, headers):
    """三字段都不传 → 对象不变（`version_no` 也不递增）。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        ui_elements=UI, constraints=CS, expected_results=ER,
    )
    function = create_function(
        client, headers, project.id, module["id"], "下单",
        ui_elements=UI, constraints=CS, expected_results=ER,
    )
    assert function["version_no"] == 1

    response = client.patch(
        BASE.format(project_id=project.id) + f"/functions/{function['id']}",
        json={"name": "下单（改名）"}, headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ui_elements"] == UI
    assert body["constraints"] == CS
    assert body["expected_results"] == ER
    # 名字变了 → 内容变更 → version_no 递增（既有口径）
    assert body["version_no"] == 2


def test_ac_249_creating_without_structured_gives_null(client, project, headers):
    """不传三字段创建 → 三字段为 `None`（存量兼容）。"""
    module = create_module(client, headers, project.id, "老模块")
    assert module["ui_elements"] is None
    assert module["constraints"] is None
    assert module["expected_results"] is None


def test_ac_249_too_long_structured_is_422(client, project, headers):
    """超长（> 500）→ 422（Pydantic 层拦，与 `description` 同宽）。"""
    response = client.post(
        BASE.format(project_id=project.id) + "/modules",
        json={"name": "超长模块", "constraints": "x" * 501}, headers=headers,
    )
    assert response.status_code == 422, response.status_code


# ------------------------------------------------------------------ AC-250


def test_ac_250_changing_structured_bumps_version_no(client, project, headers):
    """改三字段**算内容变更** → `version_no` +1。

    约束条件从「仅支持手机号」改成「支持手机号与邮箱」是**定义变了**，
    版本号是 05 期比对的证据链的一部分。
    """
    module = create_module(client, headers, project.id, "账号模块")
    function = create_function(
        client, headers, project.id, module["id"], "下单", constraints=CS,
    )
    assert function["version_no"] == 1

    response = client.patch(
        BASE.format(project_id=project.id) + f"/functions/{function['id']}",
        json={"constraints": "支持手机号与邮箱"}, headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["version_no"] == 2


def test_ac_250_audit_contains_structured(client, db, project, headers):
    """三字段进审计的 before / after。"""
    module = create_module(client, headers, project.id, "账号模块")
    function = create_function(
        client, headers, project.id, module["id"], "下单", constraints=CS,
    )
    client.patch(
        BASE.format(project_id=project.id) + f"/functions/{function['id']}",
        json={"constraints": "支持手机号与邮箱"}, headers=headers,
    )

    rows = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.target_type == "baseline_function",
                AuditLog.target_id == function["id"],
                AuditLog.action == "baseline.function.update",
            )
        ).all()
    )
    assert rows, "没有 update 审计"
    assert rows[0].before_data.get("constraints") == CS
    assert rows[0].after_data.get("constraints") == "支持手机号与邮箱"


def test_ac_250_snapshot_contains_structured(client, db, project, headers, reviewer_headers):
    """快照三层都存三字段——快照是「审核通过时的完整定义」。"""
    module = create_module(
        client, headers, project.id, "账号模块",
        ui_elements=UI, constraints=CS, expected_results=ER,
    )
    function = create_function(
        client, headers, project.id, module["id"], "下单",
        ui_elements=UI, constraints=CS, expected_results=ER,
    )
    create_feature_point(
        client, headers, project.id, function["id"], "扫码入口",
        ui_elements="扫一扫图标", constraints="仅移动端", expected_results="打开扫码页",
    )

    submitted = submit_review(client, headers, project.id)
    response = client.get(
        BASE.format(project_id=project.id) + f"/reviews/{submitted['id']}/tree",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    tree = response.json()["tree"]
    node = tree[0]
    assert node["ui_elements"] == UI
    assert node["constraints"] == CS
    assert node["expected_results"] == ER

    fn_node = node["children"][0]
    assert fn_node["ui_elements"] == UI
    point_node = fn_node["children"][0]
    assert point_node["ui_elements"] == "扫一扫图标"
    assert point_node["constraints"] == "仅移动端"


# ------------------------------------------------------------------ AC-254


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _structured_payload() -> str:
    return json.dumps(
        {
            "modules": [
                {
                    "name": "账号模块",
                    "description": "账号相关",
                    "ui_elements": "手机号输入框",
                    "constraints": "仅手机号",
                    "expected_results": "登录成功",
                    "functions": [
                        {
                            "name": "账号密码登录",
                            "description": "补充说明",
                            "ui_elements": UI,
                            "constraints": CS,
                            "expected_results": ER,
                        }
                    ],
                }
            ]
        },
        ensure_ascii=False,
    )


def test_ac_254_derive_produces_structured_candidates(
    client, db, project, admin, headers, provider
):
    """推导产出的候选带三字段。"""
    from tests.incremental.helpers import make_document_version

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [_structured_payload()]

    response = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    derive_id = response.json()["id"]

    candidates = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    by_type = {row.entity_type: row for row in candidates}
    assert by_type["module"].ui_elements == "手机号输入框"
    assert by_type["function"].ui_elements == UI
    assert by_type["function"].constraints == CS
    assert by_type["function"].expected_results == ER

    # 详情接口也返回三字段
    response = client.get(
        BASE.format(project_id=project.id) + f"/derive/{derive_id}", headers=headers
    )
    assert response.status_code == 200, response.text
    top = response.json()["candidates"][0]
    assert top["ui_elements"] == "手机号输入框"
    assert top["constraints"] == "仅手机号"


def test_ac_254_adopt_writes_structured_to_structure_tables(
    client, db, project, admin, headers, provider
):
    """采纳候选 → 结构表三字段**逐字**写入。"""
    from tests.incremental.helpers import make_document_version

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [_structured_payload()]

    response = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    derive_id = response.json()["id"]
    candidates = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    # **只传顶层模块候选**——功能与功能点由服务端递归处理
    top = [row for row in candidates if row.parent_id is None]

    response = client.post(
        BASE.format(project_id=project.id) + f"/derive/{derive_id}/adopt",
        json={
            "candidates": [
                {"candidate_id": row.id, "action": "create"} for row in top
            ]
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text

    db.expire_all()
    by_type = {row.entity_type: row for row in candidates}
    module = db.get(BaselineModule, by_type["module"].adopted_entity_id)
    function = db.get(BaselineFunction, by_type["function"].adopted_entity_id)
    assert module.ui_elements == "手机号输入框"
    assert function.ui_elements == UI
    assert function.constraints == CS
    assert function.expected_results == ER
    assert function.description == "补充说明"


def test_ac_254_derive_without_structured_gives_null(client, db, project, admin, headers, provider):
    """模型不返回三字段 → 三字段为 `None`（不报错、不臆造）。"""
    from tests.incremental.helpers import make_document_version

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("概述", "背景介绍")]
    )
    provider.queue = [
        json.dumps(
            {"modules": [{"name": "老结构模块", "description": "只有描述"}]},
            ensure_ascii=False,
        )
    ]

    response = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    top = response.json()["candidates"][0]
    assert top["ui_elements"] is None
    assert top["constraints"] is None
    assert top["expected_results"] is None
    assert top["description"] == "只有描述"


def test_ac_254_mock_derive_response_has_structured():
    """Mock 的 `[DERIVE_SYSTEM]` 分支带三字段（与真实模型契约一致）。"""
    from app.llm.mock import DERIVE_DEFAULT_RESPONSE

    payload = json.loads(DERIVE_DEFAULT_RESPONSE)
    module = payload["modules"][0]
    for key in STRUCTURED_COLUMNS:
        assert key in module, f"Mock 缺 {key}"
        assert key in module["functions"][0]
        assert key in module["functions"][0]["feature_points"][0]


def test_ac_254_reuse_does_not_overwrite_structured(client, db, project, admin, headers, provider):
    """`reuse` 分支**不写**三字段——复用时不该被候选覆盖。"""
    from tests.incremental.helpers import make_document_version

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [_structured_payload()]

    response = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    derive_id = response.json()["id"]

    # 先手工建一个同名模块（带三字段）
    existing = create_module(
        client, headers, project.id, "账号模块",
        ui_elements="手工的界面元素", constraints="手工的约束",
    )

    candidates = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    top = [row for row in candidates if row.parent_id is None]

    response = client.post(
        BASE.format(project_id=project.id) + f"/derive/{derive_id}/adopt",
        json={
            "candidates": [
                {
                    "candidate_id": row.id,
                    "action": "reuse",
                    "existing_entity_id": existing["id"],
                }
                for row in top
            ]
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    db.expire_all()
    module = db.get(BaselineModule, existing["id"])
    assert module.ui_elements == "手工的界面元素"
    assert module.constraints == "手工的约束"
