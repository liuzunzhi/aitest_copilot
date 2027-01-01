"""从文档推导基线（AC-122~131）。

覆盖：推导记录状态、跨章节合并、空章节跳过、坏 JSON 整次失败、
候选删除、采纳（create / reuse / skip）、同名不覆盖、层级递归、
权限与归档、审计落库。
"""

import inspect
import json
import logging

import pytest
from sqlalchemy import select

from app.baselines import derive as derive_engine
from app.common.errors import LLMCallFailed
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.llm.schemas import LLMRequest, LLMResponse, TokenUsage
from app.main import app as fastapi_app
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from app.models.baseline_derive import BaselineDerive, BaselineDeriveCandidate
from app.models.incremental import PromptTemplate
from app.models.project import Project
from app.models.system import AuditLog
from tests.baselines.helpers import add_member, create_module, make_user
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines/derive"


@pytest.fixture
def provider() -> MockProvider:
    """测试专用 Mock；`client` 夹具收尾时清空所有依赖覆盖。"""
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def derive_template(db) -> PromptTemplate:
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    return template


def payload(template: PromptTemplate, document, version) -> dict:
    return {
        "document_id": document.id,
        "document_version_id": version.id,
        "template_id": template.id,
    }


def modules_json(*modules: dict) -> str:
    return json.dumps({"modules": list(modules)}, ensure_ascii=False)


def module_node(name: str, *functions: dict) -> dict:
    return {"name": name, "description": f"{name}描述", "functions": list(functions)}


def function_node(name: str, *points: dict) -> dict:
    return {
        "name": name,
        "description": f"{name}描述",
        "feature_points": list(points),
    }


def point_node(name: str) -> dict:
    return {"name": name, "description": f"{name}描述"}


def latest_derive(db) -> BaselineDerive:
    return db.scalar(select(BaselineDerive).order_by(BaselineDerive.id.desc()))


def detail_candidates(db, derive_id: int) -> list[BaselineDeriveCandidate]:
    return list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )


# ---------------------------------------------------------------- AC-122


def test_ac_122_run_derive_success_persists_candidates(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, chapters = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录与验证码"), ("背景", "")],
        document_name="需求说明书",
    )
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录", point_node("错误次数限制"))))
    ]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stats"]["chapter_count"] == 2
    assert body["stats"]["processed_count"] == 1
    assert body["stats"]["module_count"] == 1
    assert body["stats"]["function_count"] == 1
    assert body["stats"]["feature_point_count"] == 1
    assert body["stats"]["candidate_count"] == 3
    assert body["stats"]["skipped_chapters"] == [
        {"chapter_id": chapters[1].id, "reason": "empty_content"}
    ]

    derive = latest_derive(db)
    assert derive.status == "succeeded"
    assert derive.document_id == document.id
    assert derive.template_version == template.version_no
    assert derive.provider == "mock"
    assert derive.started_at is not None and derive.finished_at is not None
    assert len(detail_candidates(db, derive.id)) == 3
    # 空章节不调模型；1 章阶段 1 + 1 次阶段 2 全局归并 = 2（19 期 T318 / R45）
    assert len(provider.calls) == 2


def test_ac_122_bad_json_marks_derive_failed(client, db, project, admin, headers, provider):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    # 18 期 T299a：坏 JSON 会先单章重试 1 次；连续两次坏才整次失败。
    provider.queue = ["这不是 JSON", "仍不是 JSON"]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    assert response.json()["code"] == "LLM_OUTPUT_INVALID"

    derive = latest_derive(db)
    assert derive.status == "failed"
    assert derive.error_code == "LLM_OUTPUT_INVALID"
    assert derive.finished_at is not None
    assert detail_candidates(db, derive.id) == []


def test_ac_122_wrong_root_structure_fails(client, db, project, admin, headers, provider):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    # 18 期 T299a：根结构错同样会单章重试 1 次；两次都错才整次失败。
    provider.queue = ['{"conclusions": []}', '{"conclusions": []}']

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    assert response.json()["code"] == "LLM_OUTPUT_INVALID"
    assert latest_derive(db).status == "failed"


def test_ac_122_non_active_version_rejected(client, db, project, admin, headers, provider):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")], status="pending"
    )

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "DOCUMENT_VERSION_NOT_ANALYZABLE"
    assert db.scalar(select(BaselineDerive).where(BaselineDerive.project_id == project.id)) is None


def test_ac_122_invalid_template_rejected(client, db, project, admin, headers, provider):
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    other = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "incremental")
    )

    response = client.post(
        BASE.format(project_id=project.id),
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": other.id,
        },
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "PROMPT_TEMPLATE_INVALID"


# ---------------------------------------------------------------- AC-123


def test_ac_123_same_module_across_chapters_is_merged(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, chapters = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录-账号", "账号密码登录"), ("登录-短信", "短信验证码登录")],
    )
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录"))),
        modules_json(module_node("用户登录", function_node("短信登录"), function_node("账号密码登录"))),
    ]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["stats"]["module_count"] == 1
    assert response.json()["stats"]["function_count"] == 2

    rows = detail_candidates(db, response.json()["id"])
    root = [row for row in rows if row.parent_id is None]
    assert len(root) == 1
    # 章节出处取第一次出现的章节
    assert root[0].source_chapter_id == chapters[0].id
    assert root[0].source_chapter_title == chapters[0].title


def test_ac_123_blank_chapters_are_skipped_without_calls(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, chapters = make_document_version(
        db, project, admin, chapters=[("背景", ""), ("术语", "   ")]
    )

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["stats"]["processed_count"] == 0
    assert body["stats"]["candidate_count"] == 0
    assert {item["chapter_id"] for item in body["stats"]["skipped_chapters"]} == {
        chapters[0].id,
        chapters[1].id,
    }
    # 19 期 T318（AC-533 / R45）：空章节仍不发起**章节**调用；阶段 2 全局归并固定 +1 次
    assert len(provider.calls) == 1
    assert provider.calls[0].system.startswith("[DERIVE_MERGE_SYSTEM]")


def test_ac_123_no_structured_content_is_not_failure(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, chapters = make_document_version(
        db, project, admin, chapters=[("背景", "这是一段背景介绍")]
    )
    provider.queue = [modules_json()]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "succeeded"
    assert response.json()["stats"]["skipped_chapters"] == [
        {"chapter_id": chapters[0].id, "reason": "no_structured_content"}
    ]


def test_ac_123_invalid_candidate_name_is_dropped(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [
        modules_json(
            module_node("", function_node("空模块下的功能")),
            module_node("用户登录", function_node(" "), function_node("账号密码登录")),
        )
    ]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["stats"]["module_count"] == 1
    assert response.json()["stats"]["function_count"] == 1


# ---------------------------------------------------------------- AC-124


def test_ac_124_prompt_contains_document_chapter_and_existing_structure(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录")],
        document_name="需求说明书",
    )
    create_module(client, headers, project.id, "支付模块")
    provider.queue = [modules_json()]

    client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    # 1 章阶段 1 + 1 次阶段 2 全局归并 = 2（19 期 T318 / R45）
    assert len(provider.calls) == 2
    user_prompt = provider.calls[0].user
    assert "需求说明书" in user_prompt
    assert f"v{version.version_no}" in user_prompt
    assert "支付模块" in user_prompt
    assert "## 章节：登录" in user_prompt
    assert "账号密码登录" in user_prompt
    assert provider.calls[0].system.startswith("[DERIVE_SYSTEM]")


# ---------------------------------------------------------------- AC-125


def test_ac_125_delete_candidate_removes_subtree(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录", point_node("错误次数限制"))))
    ]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    response = client.delete(
        BASE.format(project_id=project.id)
        + f"/{created['id']}/candidates/{created['candidates'][0]['id']}",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["deleted"] is True
    detail = client.get(
        BASE.format(project_id=project.id) + f"/{created['id']}",
        headers=headers,
    ).json()
    assert detail["candidates"] == []


def test_ac_125_delete_decided_candidate_rejected(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [modules_json(module_node("用户登录"))]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()
    module_id = created["candidates"][0]["id"]
    client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={"candidates": [{"candidate_id": module_id, "action": "skip"}]},
        headers=headers,
    )

    response = client.delete(
        BASE.format(project_id=project.id) + f"/{created['id']}/candidates/{module_id}",
        headers=headers,
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "ADOPT_ALREADY_DECIDED"


# ---------------------------------------------------------------- AC-126~128


def test_ac_126_adopt_create_writes_trace_fields(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, chapters = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录", point_node("错误次数限制"))))
    ]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    response = client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={"candidates": [{"candidate_id": created["candidates"][0]["id"], "action": "create"}]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == {"modules": 1, "functions": 1, "feature_points": 1}
    assert body["adopted_count"] == 3

    module = db.scalar(
        select(BaselineModule).where(BaselineModule.project_id == project.id)
    )
    assert module.name == "用户登录"
    # 模块行只有 source_type（结构表没有逐章节追溯列）
    assert module.source_type == "document_derived"

    function = db.scalar(
        select(BaselineFunction).where(BaselineFunction.module_id == module.id)
    )
    assert function.name == "账号密码登录"
    assert function.source_type == "document_derived"
    assert function.source_document_id == document.id
    assert function.source_version_id == version.id
    assert function.source_chapter_id == chapters[0].id
    assert function.source_chapter_title == "登录"
    assert function.source_method == "baseline_reverse"
    assert function.source_analysis_id is None

    point = db.scalar(
        select(BaselineFeaturePoint).where(
            BaselineFeaturePoint.function_id == function.id
        )
    )
    assert point.name == "错误次数限制"
    assert point.source_type == "document_derived"
    assert point.source_document_id == document.id
    assert point.source_chapter_id == chapters[0].id
    assert point.source_method == "baseline_reverse"
    assert point.source_analysis_id is None

    rows = detail_candidates(db, created["id"])
    assert {row.status for row in rows} == {"adopted"}
    assert all(row.adopted_entity_id is not None for row in rows)


def test_ac_127_same_name_create_never_overwrites(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    existing = create_module(client, headers, project.id, "用户登录")
    provider.queue = [modules_json(module_node("用户登录", function_node("账号密码登录")))]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    response = client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={"candidates": [{"candidate_id": created["candidates"][0]["id"], "action": "create"}]},
        headers=headers,
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "DUPLICATE_MODULE_NAME"
    # 已有行原样保留，没有被改名 / 改描述
    db.refresh(db.get(BaselineModule, existing["id"]))
    assert db.get(BaselineModule, existing["id"]).name == "用户登录"
    # 候选仍是待决策
    assert detail_candidates(db, created["id"])[0].status == "pending"


def test_ac_127_adopt_reuse_existing_module(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    existing = create_module(client, headers, project.id, "用户登录")
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录", point_node("错误次数限制"))))
    ]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    response = client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={
            "candidates": [
                {
                    "candidate_id": created["candidates"][0]["id"],
                    "action": "reuse",
                    "existing_entity_id": existing["id"],
                }
            ]
        },
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["created"] == {"modules": 0, "functions": 1, "feature_points": 1}
    assert body["reused"] == {"modules": 1, "functions": 0, "feature_points": 0}

    # 复用的已有模块原样保留（手工建的仍是 manual）
    module = db.get(BaselineModule, existing["id"])
    assert module.source_type == "manual"
    # 新功能 / 功能点挂到已有模块下并带追溯
    function = db.scalar(
        select(BaselineFunction).where(BaselineFunction.module_id == existing["id"])
    )
    assert function.source_type == "document_derived"


def test_ac_127_adopt_skip_writes_nothing(client, db, project, admin, headers, provider):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [modules_json(module_node("用户登录", function_node("账号密码登录")))]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    response = client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={"candidates": [{"candidate_id": created["candidates"][0]["id"], "action": "skip"}]},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["skipped"] == {
        "modules": 1,
        "functions": 1,
        "feature_points": 0,
    }
    assert db.scalar(
        select(BaselineModule).where(BaselineModule.project_id == project.id)
    ) is None


def test_ac_127_reuse_target_must_be_same_project_module(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    other_project = Project(name="另一个项目")
    db.add(other_project)
    db.flush()
    foreign_admin = make_user(db)
    add_member(db, other_project, foreign_admin, "project_admin")
    foreign_module = create_module(
        client, headers_for(client, foreign_admin), other_project.id, "外部模块"
    )
    provider.queue = [modules_json(module_node("用户登录"))]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    response = client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={
            "candidates": [
                {
                    "candidate_id": created["candidates"][0]["id"],
                    "action": "reuse",
                    "existing_entity_id": foreign_module["id"],
                }
            ]
        },
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "ADOPT_TARGET_INVALID"


def test_ac_127_child_candidate_cannot_be_adopted_directly(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [modules_json(module_node("用户登录", function_node("账号密码登录")))]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()
    function_id = created["candidates"][0]["children"][0]["id"]

    response = client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={"candidates": [{"candidate_id": function_id, "action": "create"}]},
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "ADOPT_TARGET_INVALID"


# ---------------------------------------------------------------- AC-129


def test_ac_129_member_cannot_run_derive(
    client, db, project, admin, member, member_headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=member_headers,
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"
    assert provider.calls == []


def test_ac_129_member_can_read_outsider_cannot(
    client, db, project, admin, member, member_headers, outsider_headers, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()

    ok = client.get(
        BASE.format(project_id=project.id) + f"/{created['id']}",
        headers=member_headers,
    )
    assert ok.status_code == 200, ok.text

    denied = client.get(
        BASE.format(project_id=project.id) + f"/{created['id']}",
        headers=outsider_headers,
    )
    assert denied.status_code == 403, denied.text


def test_ac_129_archived_project_cannot_derive(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    project.status = "archived"
    db.flush()

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "PROJECT_ARCHIVED"


# ---------------------------------------------------------------- AC-130


def test_ac_130_audit_written_for_run_and_adopt(
    client, db, project, admin, headers, provider
):
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    provider.queue = [modules_json(module_node("用户登录"))]
    created = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    ).json()
    client.post(
        BASE.format(project_id=project.id) + f"/{created['id']}/adopt",
        json={"candidates": [{"candidate_id": created["candidates"][0]["id"], "action": "create"}]},
        headers=headers,
    )

    actions = set(
        db.scalars(
            select(AuditLog.action).where(
                AuditLog.project_id == project.id,
                AuditLog.action.in_(["baseline.derive.run", "baseline.derive.adopt"]),
            )
        ).all()
    )
    assert actions == {"baseline.derive.run", "baseline.derive.adopt"}


def headers_for(client, user) -> dict[str, str]:
    from tests.baselines.helpers import login

    return login(client, user)


# ---------------------------------------------- AC-272 / AC-273：进度回调
#
# 12.9 期：`run_derive()` 补可选的 `on_chapter` 回调，
# 让长耗时推导能被前端「看见正在解析第几章」。
#
# 这些用例**直接调引擎**（不走 HTTP）——进度是引擎级能力，
# 服务层接线是 T170 的事。


def _engine_chapters(*pairs: tuple[str, str]) -> list[dict]:
    """构造引擎用的章节列表（`flatten_chapters` 的输入形状）。"""
    return [
        {"id": index, "title": title, "level": 1, "content": content, "char_count": len(content)}
        for index, (title, content) in enumerate(pairs, start=1)
    ]


def _run_engine(chapters, *, provider, template, on_chapter=None):
    return derive_engine.run_derive(
        provider=provider,
        template=template,
        document_name="需求说明书",
        version_no=1,
        chapters=chapters,
        existing_brief="",
        on_chapter=on_chapter,
    )


def test_ac_272_on_chapter_is_optional_and_defaults_to_none():
    """`on_chapter` 是**可选**的、默认 `None`。

    不传时行为与 12.9 期之前**逐字节一致**——这是「引擎纯加法」的结构性保证。
    同时守住「引擎签名里没有 `session`」这条 04 期的既有约束
    （照抄 10 期 `tests/process_baselines/test_derive.py:211` 的口径）。
    """
    params = inspect.signature(derive_engine.run_derive).parameters
    assert "on_chapter" in params
    assert params["on_chapter"].default is None
    # 引擎只吃「输入」，不吃「会话」——查库、落库都在服务层。
    assert "session" not in params
    assert "db" not in params


def test_ac_272_without_callback_behavior_is_unchanged(db, provider):
    """不传 `on_chapter` → 候选、统计与既有口径完全一致。"""
    template = derive_template(db)
    chapters = _engine_chapters(("登录", "账号密码登录"), ("背景", ""))
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录")))
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert result.chapter_count == 2
    assert result.processed_count == 1
    assert result.module_count == 1
    assert result.function_count == 1
    assert result.feature_point_count == 0
    assert result.skipped_chapters == [
        {"chapter_id": 2, "reason": derive_engine.EMPTY_CHAPTER_REASON}
    ]


def test_ac_273_callback_fires_once_per_chapter(db, provider):
    """每章处理完调用一次回调，参数带 `index` / `total` / `title` / `level`。"""
    template = derive_template(db)
    chapters = _engine_chapters(
        ("1.1 引言", "背景介绍"), ("4.2 登录失败次数限制", "连续输错密码后锁定")
    )
    provider.queue = [
        modules_json(module_node("用户登录")),
        modules_json(module_node("账号安全")),
    ]
    seen: list = []

    _run_engine(chapters, provider=provider, template=template, on_chapter=seen.append)

    assert len(seen) == 2
    assert [item.index for item in seen] == [1, 2]
    assert {item.total for item in seen} == {2}
    assert [item.title for item in seen] == ["1.1 引言", "4.2 登录失败次数限制"]
    assert {item.level for item in seen} == {1}
    assert all(item.skipped_reason is None for item in seen)


def test_ac_273_empty_chapter_also_fires_with_reason(db, provider):
    """空章节**也**触发回调——前端要看到「第 2 章是空的」，而不是进度卡住。"""
    template = derive_template(db)
    chapters = _engine_chapters(("登录", "账号密码登录"), ("背景", ""))
    provider.queue = [modules_json(module_node("用户登录"))]
    seen: list = []

    _run_engine(chapters, provider=provider, template=template, on_chapter=seen.append)

    assert len(seen) == 2
    assert seen[1].index == 2
    assert seen[1].skipped_reason == derive_engine.EMPTY_CHAPTER_REASON
    assert (seen[1].new_modules, seen[1].new_functions, seen[1].new_points) == (0, 0, 0)
    # 空章节不调模型；1 章阶段 1 + 1 次阶段 2 全局归并 = 2（19 期 T318 / R45）
    assert len(provider.calls) == 2


def test_ac_273_no_structured_content_also_fires_with_reason(db, provider):
    """模型返回空结构也算「这一章处理完了」，回调要带 `no_structured_content`。"""
    template = derive_template(db)
    chapters = _engine_chapters(("背景", "这是一段背景介绍"))
    provider.queue = [modules_json()]
    seen: list = []

    _run_engine(chapters, provider=provider, template=template, on_chapter=seen.append)

    assert len(seen) == 1
    assert seen[0].skipped_reason == derive_engine.NO_STRUCTURE_REASON
    assert seen[0].new_modules == 0


def test_ac_273_callback_not_fired_when_model_output_is_invalid(db, provider):
    """坏 JSON 连续两次 → 整次失败，但 18 期 T299a 起该章按「跳过」通知进度回调。

    历史名称保留（原口径：失败前就抛了、回调不调用）；新口径：单章坏 JSON
    重试 1 次仍失败 → 记 `llm_output_invalid` 并通知回调，随后因整轮全无产出才失败。
    """
    template = derive_template(db)
    chapters = _engine_chapters(("登录", "账号密码登录"))
    provider.queue = ["这不是 JSON", "仍不是 JSON"]
    seen: list = []

    with pytest.raises(Exception):
        _run_engine(chapters, provider=provider, template=template, on_chapter=seen.append)

    assert len(seen) == 1
    assert seen[0].skipped_reason == derive_engine.LLM_OUTPUT_INVALID_REASON


def test_ac_274_progress_reports_new_entities_per_chapter(db, provider):
    """`new_*` 是「本章**新增**」——跨章同名模块只在首次出现计数。"""
    template = derive_template(db)
    chapters = _engine_chapters(
        ("登录-账号", "账号密码登录"),
        ("登录-短信", "短信验证码登录"),
        ("支付", "下单与退款"),
    )
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录"))),
        modules_json(
            module_node(
                "用户登录",
                function_node("短信登录"),
                function_node("账号密码登录"),
            )
        ),
        modules_json(module_node("支付", function_node("下单"), function_node("退款"))),
    ]
    seen: list = []

    _run_engine(chapters, provider=provider, template=template, on_chapter=seen.append)

    assert len(seen) == 3
    # 第 1 章：1 模块 1 功能
    assert (seen[0].new_modules, seen[0].new_functions, seen[0].new_points) == (1, 1, 0)
    # 第 2 章：「用户登录」已存在 → 0 新增模块；「短信登录」是新的 → 1 新增功能
    assert (seen[1].new_modules, seen[1].new_functions, seen[1].new_points) == (0, 1, 0)
    # 第 3 章：全新模块
    assert (seen[2].new_modules, seen[2].new_functions, seen[2].new_points) == (1, 2, 0)


def test_ac_274_new_points_are_counted(db, provider):
    """功能点也计入增量（三层结构全都要能报出来）。"""
    template = derive_template(db)
    chapters = _engine_chapters(("登录", "账号密码登录"))
    provider.queue = [
        modules_json(
            module_node(
                "用户登录",
                function_node("账号密码登录", point_node("错误次数限制")),
            )
        )
    ]
    seen: list = []

    _run_engine(chapters, provider=provider, template=template, on_chapter=seen.append)

    assert len(seen) == 1
    assert (seen[0].new_modules, seen[0].new_functions, seen[0].new_points) == (1, 1, 1)


# ---------------------------------------- AC-459 / AC-460 / AC-461：归一化纯函数（16 期 T276）
#
# T276 只交付**纯函数**（`normalize_name`）；`_MergedTree` 的合并键改用它由 T277 接。
# 判据自包含：后缀词表写死在本文件，**不从被测模块的常量导出**（删一项必红）。

EXPECTED_TYPE_SUFFIXES = (
    "功能模块",
    "功能界面",
    "功能",
    "模块",
    "界面",
    "页面",
    "系统",
    "管理",
    "平台",
)

# AC-461 的幂等样本：含「要剥两层才到底」的 `登录功能模块页面`——
# 只剥一次的实现会在它上面露馅（`normalize(normalize(x)) != normalize(x)`）。
IDEMPOTENT_SAMPLES = (
    "登录",
    "登录功能模块",
    "登录功能界面",
    "登录功能模块页面",
    "文件分享功能",
    "系统设置",
    "管理后台",
    "支付管理",
    "平台",
    "",
)


def test_type_suffixes_are_exact():
    """类型后缀词表**逐字**与 spec §3.1 一致（增删改任一项都要先改这条）。"""
    assert derive_engine.TYPE_SUFFIXES == EXPECTED_TYPE_SUFFIXES


def test_ac_459_three_login_variants_normalize_to_same_core_name():
    """AC-459 主路径：「登录功能模块」/「登录功能界面」/「登录」→ 核心名全等「登录」。"""
    for name in ("登录功能模块", "登录功能界面", "登录"):
        assert derive_engine.normalize_name(name) == "登录"


def test_ac_460_different_concepts_do_not_normalize_to_same_name():
    """AC-460 对例：「系统设置」vs「管理后台」→ 核心名不同 → 不合并。"""
    assert derive_engine.normalize_name("系统设置") != derive_engine.normalize_name(
        "管理后台"
    )
    assert derive_engine.normalize_name("系统设置") == "系统设置"
    assert derive_engine.normalize_name("管理后台") == "管理后台"


def test_prefix_superset_merges_to_shorter_core_name():
    """前缀/超集：「文件分享」vs「文件分享功能」→ 同一个核心名「文件分享」。"""
    assert derive_engine.normalize_name("文件分享功能") == "文件分享"
    assert derive_engine.normalize_name("文件分享") == "文件分享"


def test_normalize_only_strips_whole_trailing_suffix_not_containing_word():
    """**只做整段剥离**：不以类型后缀结尾的名字**不动**（不做「包含即剥」）。

    「系统设置」里虽然有「系统」，但它不以「系统」结尾 → 原样保留；
    「管理后台」不以「管理」结尾 → 原样保留。
    """
    for name in ("系统设置", "管理后台"):
        assert derive_engine.normalize_name(name) == name


def test_normalize_strips_stacked_suffixes_to_core_name():
    """连续剥：「登录功能模块页面」→「登录」（一层不够、要剥到底）。"""
    assert derive_engine.normalize_name("登录功能模块页面") == "登录"


def test_normalize_never_strips_to_empty():
    """剥完会变成空串时**不剥**（「平台」「管理」这种纯后缀词保留原样）。"""
    assert derive_engine.normalize_name("平台") == "平台"
    assert derive_engine.normalize_name("管理") == "管理"


def test_normalize_trims_whitespace():
    assert derive_engine.normalize_name("  登录功能模块  ") == "登录"
    assert derive_engine.normalize_name("   ") == ""


@pytest.mark.parametrize("name", IDEMPOTENT_SAMPLES)
def test_ac_461_normalize_is_idempotent(name):
    """AC-461：`normalize(normalize(x)) == normalize(x)`。"""
    once = derive_engine.normalize_name(name)

    assert derive_engine.normalize_name(once) == once


# ------------------------- AC-459 / AC-470 / R17：`_MergedTree` 合并键改归一化（16 期 T277）
#
# 模块键 + 功能键改用 `normalize_name`（**功能点层不动**，D5）；归并后取**核心名**（D3）。


def test_ac_459_three_module_variants_merge_into_one_core_name_candidate(db, provider):
    """AC-459：三章各产出「登录功能模块」「登录功能界面」「登录」→ **1 个候选「登录」**。

    其下**功能 / 功能点全部保留**；章节出处取第一次出现的章节。
    """
    template = derive_template(db)
    chapters = _engine_chapters(
        ("3.1 登录功能模块", "账号密码登录"),
        ("3.2 登录功能界面", "短信验证码登录"),
        ("3.3 登录", "扫码登录"),
    )
    provider.queue = [
        modules_json(
            module_node(
                "登录功能模块",
                function_node("账号密码登录", point_node("错误次数限制")),
            )
        ),
        modules_json(
            module_node(
                "登录功能界面",
                function_node("短信验证码登录", point_node("验证码有效期")),
            )
        ),
        modules_json(
            module_node("登录", function_node("扫码登录", point_node("二维码失效时间")))
        ),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert result.module_count == 1
    module = result.modules[0]
    # D3：归并后取「核心名」
    assert module.name == "登录"
    assert module.source_chapter_id == chapters[0]["id"]
    assert sorted(f.name for f in module.children) == [
        "扫码登录",
        "短信验证码登录",
        "账号密码登录",
    ]
    assert sorted(p.name for f in module.children for p in f.children) == [
        "二维码失效时间",
        "错误次数限制",
        "验证码有效期",
    ]


def test_ac_470_same_function_across_chapters_merges_and_keeps_points(db, provider):
    """AC-470：两章各产出一个「登录页」→ **1 个功能**，其下功能点全部保留。"""
    template = derive_template(db)
    chapters = _engine_chapters(
        ("3.1 登录页-账号", "账号密码登录"),
        ("3.2 登录页-辅助", "忘记密码"),
    )
    provider.queue = [
        modules_json(
            module_node("登录", function_node("登录页", point_node("账号密码输入框")))
        ),
        modules_json(
            module_node(
                "登录功能模块", function_node("登录页", point_node("忘记密码入口"))
            )
        ),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert result.module_count == 1
    module = result.modules[0]
    assert module.name == "登录"
    assert [f.name for f in module.children] == ["登录页"]
    assert [p.name for p in module.children[0].children] == [
        "账号密码输入框",
        "忘记密码入口",
    ]


def test_function_key_is_normalized_too(db, provider):
    """功能键也归一化：「账号密码登录功能」与「账号密码登录」→ 1 个功能「账号密码登录」。"""
    template = derive_template(db)
    chapters = _engine_chapters(("3.1", "账号密码登录"), ("3.2", "账号密码登录"))
    provider.queue = [
        modules_json(module_node("登录", function_node("账号密码登录功能"))),
        modules_json(module_node("登录模块", function_node("账号密码登录"))),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert result.module_count == 1
    module = result.modules[0]
    assert module.name == "登录"
    assert [f.name for f in module.children] == ["账号密码登录"]


def test_r17_merge_keeps_feature_point_count_and_parent_function(db, provider):
    """R17：归并前后**功能点总数一致**、每个功能点的**父功能**一致。"""
    template = derive_template(db)
    chapters = _engine_chapters(("3.1 登录功能模块", "账号密码登录"), ("3.2 登录功能界面", "账号密码登录"))
    provider.queue = [
        modules_json(
            module_node(
                "登录功能模块",
                function_node(
                    "账号密码登录",
                    point_node("错误次数限制"),
                    point_node("验证码校验"),
                ),
            )
        ),
        modules_json(
            module_node(
                "登录功能界面",
                function_node("账号密码登录", point_node("密码找回")),
            )
        ),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    # 归并前（两章排队数据）功能点共 3 个 → 归并后仍是 3 个（一个没丢）
    assert result.feature_point_count == 3
    module = result.modules[0]
    parent_by_point = {
        point.name: function.name
        for function in module.children
        for point in function.children
    }
    assert parent_by_point == {
        "错误次数限制": "账号密码登录",
        "验证码校验": "账号密码登录",
        "密码找回": "账号密码登录",
    }


def test_feature_point_names_are_not_normalized(db, provider):
    """D5：**功能点层不参与改名**——「订单管理」保留原样（不剥「管理」）。"""
    template = derive_template(db)
    chapters = _engine_chapters(("3.1 支付", "下单"))
    provider.queue = [
        modules_json(
            module_node("支付", function_node("下单", point_node("订单管理")))
        )
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    point = result.modules[0].children[0].children[0]
    assert point.name == "订单管理"


# ---------------------------------------- 18 期 T299a：单章坏 JSON 重试 + 部分失败（AC-511/512/R36）


def test_ac_511_bad_json_retry_succeeds_and_persists_candidates(
    client, db, project, admin, headers, provider, caplog
):
    """单章坏 JSON → 重试 1 次成功 → 候选落库；总调用 = 1 章 + 1 重试 = 2。"""
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    secret = "RAW_BAD_RESPONSE_MUST_NOT_LEAK"
    provider.queue = [
        f"不是 JSON：{secret}",
        modules_json(module_node("用户登录", function_node("账号密码登录"))),
    ]

    with caplog.at_level(logging.DEBUG):
        response = client.post(
            BASE.format(project_id=project.id),
            json=payload(template, document, version),
            headers=headers,
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stats"]["processed_count"] == 1
    assert body["stats"]["module_count"] == 1
    assert body["stats"]["failed_chapters"] == 0
    assert body["stats"]["partial_failure"] is False
    assert body["stats"]["skipped_chapters"] == []
    assert len(provider.calls) == 3, "1 章 + 1 次重试 + 1 次阶段 2 = 3 次调用"
    rows = detail_candidates(db, body["id"])
    assert len(rows) == 2
    assert {row.entity_type for row in rows} == {"module", "function"}
    # 日志 / 接口响应 / 落库 stats 都不含原始响应正文
    assert secret not in caplog.text
    assert secret not in response.text
    assert secret not in str(latest_derive(db).stats)


def test_ac_511_total_calls_equals_chapters_plus_retries(db, provider):
    """3 章中第 2 章坏一次成功 → 总调用 4 = 3 章 + 1 次重试。"""
    template = derive_template(db)
    chapters = _engine_chapters(("登录", "账号密码登录"), ("支付", "支付回调"), ("订单", "下单"))
    provider.queue = [
        modules_json(module_node("用户登录")),
        "这不是 JSON",
        modules_json(module_node("支付模块")),
        modules_json(module_node("订单模块")),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert len(provider.calls) == 5, "总调用 = 3 章 + 1 次重试 + 1 次阶段 2"
    assert result.processed_count == 3
    assert result.module_count == 3
    assert result.skipped_chapters == []


def test_ac_511_root_structure_error_also_retried(db, provider):
    """根结构错误（缺 modules 列表）与坏 JSON 同属可重试的 `LLMOutputInvalid`。"""
    template = derive_template(db)
    chapters = _engine_chapters(("登录", "账号密码登录"))
    provider.queue = [
        '{"conclusions": []}',
        modules_json(module_node("用户登录")),
    ]

    result = _run_engine(chapters, provider=provider, template=template)

    assert len(provider.calls) == 3
    assert result.module_count == 1
    assert result.skipped_chapters == []


def test_ac_512_continuous_bad_skips_and_continues(
    client, db, project, admin, headers, provider, caplog
):
    """单章连续坏 → 跳过继续；整轮 succeeded；候选落库；stats 带部分失败字段。"""
    template = derive_template(db)
    document, version, chapters = make_document_version(
        db,
        project,
        admin,
        chapters=[("坏章", "这一段模型会返回坏 JSON"), ("好章", "账号密码登录")],
    )
    secret = "RAW_BAD_RESPONSE_MUST_NOT_LEAK_2"
    provider.queue = [
        f"坏 JSON {secret}",
        f"仍然坏 JSON {secret}",
        modules_json(module_node("用户登录", function_node("账号密码登录"))),
    ]

    with caplog.at_level(logging.DEBUG):
        response = client.post(
            BASE.format(project_id=project.id),
            json=payload(template, document, version),
            headers=headers,
        )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded", "部分失败整轮不失败"
    stats = body["stats"]
    assert stats["failed_chapters"] == 1
    assert stats["partial_failure"] is True
    assert stats["skipped_chapters"] == [
        {"chapter_id": chapters[0].id, "reason": "llm_output_invalid"}
    ]
    assert stats["module_count"] == 1
    assert stats["function_count"] == 1
    assert stats["processed_count"] == 2
    # 第 1 章 2 次（含 1 次重试）+ 第 2 章 1 次 + 1 次阶段 2 = 4
    assert len(provider.calls) == 4, "总调用 = 2 章 + 1 次重试 + 1 次阶段 2"
    rows = detail_candidates(db, body["id"])
    assert len(rows) == 2
    derive = latest_derive(db)
    assert derive.status == "succeeded"
    assert derive.stats["failed_chapters"] == 1
    assert derive.stats["partial_failure"] is True

    # 日志 / 接口响应 / 落库 stats / 审计都不含原始响应正文
    assert secret not in caplog.text
    assert secret not in response.text
    assert secret not in str(derive.stats)
    audit = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.project_id == project.id,
            AuditLog.action == "baseline.derive.run",
        )
        .order_by(AuditLog.id.desc())
    )
    assert audit is not None
    assert secret not in json.dumps(audit.after_data, ensure_ascii=False)


def test_ac_512_callback_reports_skipped_chapter_and_continues(db, provider):
    """失败的章节也通知进度回调（skipped_reason=llm_output_invalid），后续章节正常。"""
    template = derive_template(db)
    chapters = _engine_chapters(("坏章", "坏输出"), ("好章", "账号密码登录"))
    provider.queue = [
        "不是 JSON",
        "仍不是 JSON",
        modules_json(module_node("用户登录")),
    ]
    seen: list = []

    result = _run_engine(
        chapters, provider=provider, template=template, on_chapter=seen.append
    )

    assert result.module_count == 1
    assert result.processed_count == 2
    assert len(seen) == 2
    assert seen[0].index == 1 and seen[0].skipped_reason == "llm_output_invalid"
    assert seen[1].index == 2 and seen[1].skipped_reason is None
    assert seen[1].new_modules == 1
    assert len(provider.calls) == 4


def test_ac_512_all_chapters_bad_fails_without_candidates(
    client, db, project, admin, headers, provider, caplog
):
    """所有已尝试章节都坏 → 全无产出整次失败；每章只重试 1 次（总调用 = 2×2）。"""
    template = derive_template(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("坏章 1", "坏输出一"), ("坏章 2", "坏输出二")],
    )
    secret = "RAW_BAD_RESPONSE_MUST_NOT_LEAK_3"
    provider.queue = [
        f"bad-1-a {secret}",
        f"bad-1-b {secret}",
        f"bad-2-a {secret}",
        f"bad-2-b {secret}",
    ]

    with caplog.at_level(logging.DEBUG):
        response = client.post(
            BASE.format(project_id=project.id),
            json=payload(template, document, version),
            headers=headers,
        )

    assert response.status_code == 502, response.text
    assert response.json()["code"] == "LLM_OUTPUT_INVALID"
    # 19 期 T318：全章坏输出在阶段 2 之前整轮失败 → 不产生阶段 2 调用（仍 4 次）
    assert len(provider.calls) == 4, "2 章各 1 次重试 → 4 次"
    derive = latest_derive(db)
    assert derive.status == "failed"
    assert derive.error_code == "LLM_OUTPUT_INVALID"
    assert detail_candidates(db, derive.id) == []
    assert secret not in response.text
    assert secret not in caplog.text


class _FailingProvider:
    name = "failing"

    def __init__(self) -> None:
        self.calls: list[LLMRequest] = []

    def chat(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req)
        raise LLMCallFailed("模型调用失败：鉴权失败")


class _BadThenRaiseProvider:
    """第一次返回坏 JSON，重试调用时 provider 抛异常（不能被再重试）。"""

    name = "mock"

    def __init__(self) -> None:
        self.calls: list[LLMRequest] = []

    def chat(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req)
        if len(self.calls) == 1:
            return LLMResponse(
                content="不是 JSON",
                usage=TokenUsage(),
                model="mock",
            )
        raise LLMCallFailed("重试时模型调用失败")


def test_ac_511_provider_error_is_not_retried(client, db, project, admin, headers):
    """provider 异常（鉴权 / 超时 / 限流）不重试：只调 1 次，直接失败。"""
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    failing = _FailingProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: failing

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    assert response.json()["code"] == "LLM_CALL_FAILED"
    assert len(failing.calls) == 1, "provider 异常不得重试"
    derive = latest_derive(db)
    assert derive.status == "failed"
    assert derive.error_code == "LLM_CALL_FAILED"


def test_ac_511_provider_error_on_retry_is_not_retried_again(
    client, db, project, admin, headers
):
    """首次输出坏 → 重试时 provider 异常 → 只多调 1 次（共 2 次），不再重试。"""
    template = derive_template(db)
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )
    custom = _BadThenRaiseProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: custom

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 502, response.text
    assert response.json()["code"] == "LLM_CALL_FAILED"
    assert len(custom.calls) == 2, "首调 + 1 次解析失败重试，provider 异常不再重试"
    assert latest_derive(db).status == "failed"


def test_ac_512_schema_declares_partial_failure_fields():
    """`DeriveStats` 同步新增 `failed_chapters` / `partial_failure` 字段。"""
    from app.baselines.schemas import DeriveStats

    stats = DeriveStats()
    assert stats.failed_chapters == 0
    assert stats.partial_failure is False
    dumped = stats.model_dump()
    assert dumped["failed_chapters"] == 0
    assert dumped["partial_failure"] is False


# ---------------------------------------------------------------- 19 期 T318b（AC-533 / R45）


def test_ac_533_stats_and_audit_record_merge_skipped_and_call_count(
    client, db, project, admin, headers, provider
):
    """阶段 2 降级：stats 标 `merge_skipped`（不标 `partial_failure`）+ call_count / 审计两处对照。"""
    template = derive_template(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录"), ("上传", "文件上传")],
    )
    # 2 章各 1 条；第 3 次（阶段 2）无预设 → Mock 默认 `{"conclusions": []}` 判非法 → D14 降级
    provider.queue = [
        modules_json(module_node("用户登录", function_node("账号密码登录"))),
        modules_json(module_node("上传", function_node("文件上传"))),
    ]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    stats = body["stats"]
    assert stats["merge_skipped"] is True
    assert stats["merge_skip_reason"] == "llm_output_invalid"
    # 与章节失败区分：阶段 2 降级不标 partial_failure
    assert stats["partial_failure"] is False
    assert stats["failed_chapters"] == 0
    # 阶段 1 结果保留
    assert stats["module_count"] == 2
    assert stats["function_count"] == 2

    # R45：两处对照——call_count == 章数 + 1（阶段 2 失败也记 1 次）+ 审计 model_call_count
    derive = latest_derive(db)
    assert derive.call_count == 3
    assert len(provider.calls) == 3
    audit = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.project_id == project.id,
            AuditLog.action == "baseline.derive.run",
        )
        .order_by(AuditLog.id.desc())
    )
    assert audit is not None
    assert audit.after_data["model_call_count"] == derive.call_count == 3
    assert audit.after_data["stats"]["merge_skipped"] is True
    assert audit.after_data["stats"]["merge_skip_reason"] == "llm_output_invalid"


def test_ac_533_stats_and_audit_record_merge_success_call_count(
    client, db, project, admin, headers, provider
):
    """阶段 2 成功：`merge_skipped=False` / 原因为 `None`；归并结果落候选；call_count 两处对照。"""
    template = derive_template(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录"), ("扫码", "扫码登录")],
    )
    provider.queue = [
        modules_json(module_node("用户中心", function_node("账号密码登录"))),
        modules_json(module_node("登录", function_node("扫码登录"))),
        # 阶段 2：两模块合并为「登录」，功能数 2 ≤ 阶段 1 的 2
        modules_json(
            module_node(
                "登录",
                function_node("账号密码登录"),
                function_node("扫码登录"),
            )
        ),
    ]

    response = client.post(
        BASE.format(project_id=project.id),
        json=payload(template, document, version),
        headers=headers,
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    stats = body["stats"]
    assert stats["merge_skipped"] is False
    assert stats["merge_skip_reason"] is None
    assert stats["partial_failure"] is False
    # 归并结果落候选：2 模块 → 1 模块 2 功能
    assert stats["module_count"] == 1
    assert stats["function_count"] == 2

    derive = latest_derive(db)
    assert derive.call_count == 3
    assert len(provider.calls) == 3
    audit = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.project_id == project.id,
            AuditLog.action == "baseline.derive.run",
        )
        .order_by(AuditLog.id.desc())
    )
    assert audit is not None
    assert audit.after_data["model_call_count"] == derive.call_count == 3
    assert audit.after_data["stats"]["merge_skipped"] is False
