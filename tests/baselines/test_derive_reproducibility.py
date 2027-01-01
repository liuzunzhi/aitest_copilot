"""19 期 T316b · 推导链路显式 `temperature=0` + 审计模型参数（AC-541 推导段 / D13 / R49）。

覆盖：
1. **每章显式 `temperature=0`**：`MockProvider.calls` 捕获每章一次请求，全部 `== 0`；
2. **单章重试（R36）复用同一个 request 对象**：重试也带 `temperature=0`（不是重新构造）；
3. **审计 `baseline.derive.run`** 的 `after_data` 含 `model` / `temperature` / `max_tokens`
   （MockProvider：`model="mock"`（回退 name）、`max_tokens=None`；真实 provider：
   `model`=模型名、`max_tokens`=配的上限），**既有审计键保留**（document_id 等）；
4. **真 HTTP 协议层**（`OpenAICompatProvider` + `httpx.MockTransport`，零真实 socket）：
   阶段 1 每章请求体含 `"temperature": 0`、`model`、`max_tokens`；
   **非推导调用**（`LLMRequest` 默认 `temperature=None`）请求体**不含** `temperature`
   （T316a 口径回归）。

说明：阶段 2 全局归并请求的 `temperature=0` 由 T318 同步补（本任务只做阶段 1 每章）。
"""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from app.baselines import derive as derive_engine
from app.llm.mock import MockProvider
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.provider import get_provider
from app.llm.schemas import LLMRequest
from app.main import app as fastapi_app
from app.models.incremental import PromptTemplate
from app.models.system import AuditLog
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines/derive"


@pytest.fixture
def provider() -> MockProvider:
    """测试专用 Mock；`client` 夹具收尾时清空所有依赖覆盖。"""
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _template(db) -> PromptTemplate:
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    return template


def _modules_json(name: str = "登录模块") -> str:
    return json.dumps(
        {"modules": [{"name": name, "description": f"{name}描述", "functions": []}]},
        ensure_ascii=False,
    )


def _payload(template: PromptTemplate, document, version) -> dict:
    return {
        "document_id": document.id,
        "document_version_id": version.id,
        "template_id": template.id,
    }


def _latest_derive_audit(db, project_id: int) -> AuditLog | None:
    return db.scalar(
        select(AuditLog)
        .where(
            AuditLog.project_id == project_id,
            AuditLog.action == "baseline.derive.run",
        )
        .order_by(AuditLog.id.desc())
    )


# ---------------------------------------------------------------- 每章 temperature=0


def test_ac_541_derive_chapter_requests_fix_temperature_zero(
    db, client, project, admin, headers, provider
):
    """AC-541：推导每章请求 `temperature=0`；审计记录三项模型参数（MockProvider）。"""
    template = _template(db)
    document, version, _chapters = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录与验证码"), ("支付", "支付回调处理与对账")],
        document_name="T316b 需求文档",
    )
    provider.queue = [_modules_json("登录模块"), _modules_json("支付模块")]

    response = client.post(
        BASE.format(project_id=project.id),
        json=_payload(template, document, version),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "succeeded"

    # 两章各一次章节请求 + 阶段 2 全局归并 1 次（T318 / R45），三次都显式 temperature=0
    assert len(provider.calls) == 3
    assert [req.temperature for req in provider.calls] == [0, 0, 0]
    assert provider.calls[2].system == derive_engine.MERGE_SYSTEM_PROMPT
    assert derive_engine.DERIVE_TEMPERATURE == 0

    audit = _latest_derive_audit(db, project.id)
    assert audit is not None
    after = audit.after_data
    # 既有审计键保留（不改既有断言口径）
    for key in (
        "document_id",
        "document_version_id",
        "template_id",
        "provider",
        "stats",
    ):
        assert key in after, f"既有审计键丢失：{key}"
    # 新增三参数：记录实际传入值（MockProvider 无 model / max_tokens → 回退 name / None）
    assert after["model"] == "mock"
    assert after["temperature"] == 0
    assert after["max_tokens"] is None


# ---------------------------------------------------------------- 单章重试复用同一 request


def test_ac_541_derive_retry_reuses_same_request_with_temperature_zero(
    db, client, project, admin, headers, provider
):
    """R36：单章坏 JSON 重试复用**同一个** `temperature=0` 的 request 对象。"""
    template = _template(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录与验证码")],
        document_name="T316b 重试文档",
    )
    # 首次坏 JSON → 触发单章重试 → 第二次合法
    provider.queue = ["这不是 JSON", _modules_json("登录模块")]

    response = client.post(
        BASE.format(project_id=project.id),
        json=_payload(template, document, version),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "succeeded"

    assert len(provider.calls) == 3, (
        f"应为首轮 + 重试 + 阶段 2 共 3 次调用，实际 {len(provider.calls)}"
    )
    assert provider.calls[0] is provider.calls[1], (
        "单章重试必须复用同一个 request 对象（R36），不是重新构造"
    )
    assert provider.calls[0].temperature == 0
    assert provider.calls[1].temperature == 0
    # 19 期 T318：阶段 2 全局归并请求同样显式 temperature=0
    assert provider.calls[2].system == derive_engine.MERGE_SYSTEM_PROMPT
    assert provider.calls[2].temperature == 0


# ---------------------------------------------------------------- 协议层 body + 非推导不带


def test_ac_541_derive_body_sends_temperature_zero_and_non_derive_omits(
    db, client, project, admin, headers
):
    """真实协议层：推导请求体含 `temperature: 0`；非推导调用（默认 None）不含该键。"""
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": _modules_json("登录模块")}}],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    real = OpenAICompatProvider(
        base_url="https://api.deepseek.com/v1",
        api_key="sk-test-t316b-1234",
        model="deepseek-chat",
        timeout_seconds=30,
        transport=httpx.MockTransport(handler),
        max_tokens=4096,
    )
    fastapi_app.dependency_overrides[get_provider] = lambda: real

    template = _template(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("登录", "账号密码登录与验证码")],
        document_name="T316b 协议层文档",
    )
    response = client.post(
        BASE.format(project_id=project.id),
        json=_payload(template, document, version),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "succeeded"

    # 推导请求体：显式 temperature: 0 + 模型 / 上限
    # 19 期 T318（AC-541 / AC-533 / R45）：1 章阶段 1 + 1 次阶段 2 全局归并 = 2 条请求体，
    # 两条都显式带 temperature: 0
    assert len(bodies) == 2
    assert bodies[0]["temperature"] == 0
    assert bodies[0]["model"] == "deepseek-chat"
    assert bodies[0]["max_tokens"] == 4096
    assert bodies[1]["temperature"] == 0
    assert bodies[1]["model"] == "deepseek-chat"
    assert bodies[1]["max_tokens"] == 4096
    assert derive_engine.MERGE_SYSTEM_PROMPT in bodies[1]["messages"][0]["content"]

    # 审计：记录实际传入的模型参数（provider 不回显能力时同样按传入值记）
    audit = _latest_derive_audit(db, project.id)
    assert audit is not None
    after = audit.after_data
    assert after["model"] == "deepseek-chat"
    assert after["temperature"] == 0
    assert after["max_tokens"] == 4096

    # 非推导调用（默认 temperature=None）→ 请求体不含 temperature（T316a 口径）
    bodies.clear()
    real.chat(LLMRequest(system="s", user="u"))
    assert len(bodies) == 1
    assert "temperature" not in bodies[0], (
        f"非推导调用不应带 temperature：{bodies[0]}"
    )
