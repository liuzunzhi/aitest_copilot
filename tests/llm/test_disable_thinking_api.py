"""12.11 期 T185 · 大模型配置的开关与上界透传（AC-300）。

**范围**：只测配置读写接口与工厂透传。

- provider 如何把参数变成请求体 → T183（`test_openai_compat.py`）；
- 两列的形态 → T184（`test_provider_thinking_columns.py`）。

三条不能破的口径：

1. **新建不传 → 落「关 + 不限制」**（AC-300），与改造前行为一致；
2. **更新「不传」与「传 null」是两件事**：前者不动，后者清空上界；
3. **审计快照里没有这两个字段**（红线 8，与 `api_key` 同级不该进审计）。

零真实 socket：请求体断言全部用 `httpx.MockTransport`。
"""

import json
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.security import hash_password
from app.llm.openai_compat import OpenAICompatProvider
from app.llm.provider import get_provider
from app.llm.schemas import LLMRequest
from app.models.llm import LLMProviderConfig
from app.models.system import AuditLog
from app.models.user import User

from tests.llm.conftest import FAKE_KEY

PASSWORD = "LlmAdminPass1"
PASSWORD_HASH = hash_password(PASSWORD)
PROVIDERS = "/api/admin/llm-providers"


def _admin(db: Session) -> User:
    user = User(
        username=f"think-admin-{uuid.uuid4().hex[:8]}",
        password_hash=PASSWORD_HASH,
        global_role="system_admin",
    )
    db.add(user)
    db.flush()
    return user


def _login(client: TestClient, user: User) -> dict[str, str]:
    response = client.post(
        "/api/auth/login", json={"username": user.username, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _payload(**overrides) -> dict:
    body = {
        "name": "MiniMax 推理配置",
        "base_url": "https://api.minimax.chat/v1",
        "api_key": FAKE_KEY,
        "model": "MiniMax-M3",
        "timeout_seconds": 60,
    }
    body.update(overrides)
    return body


def _create(client: TestClient, headers: dict, **overrides) -> dict:
    response = client.post(PROVIDERS, json=_payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# ------------------------------------------------------------ AC-300 · 新建


def test_ac_300_create_without_field_defaults_to_on(client: TestClient, db: Session):
    """**不传 `disable_thinking` → 落库 1**（接口层默认关闭思维链）。"""
    headers = _login(client, _admin(db))

    body = _create(client, headers)

    assert body["disable_thinking"] is True
    row = db.scalar(
        select(LLMProviderConfig).where(LLMProviderConfig.id == body["id"])
    )
    assert row.disable_thinking == 1


def test_ac_300_create_without_field_has_no_max_tokens(client: TestClient, db: Session):
    """不传 `max_tokens` → 落库 NULL（不限制），响应回 `null`。"""
    headers = _login(client, _admin(db))

    body = _create(client, headers)

    assert body["max_tokens"] is None
    row = db.scalar(
        select(LLMProviderConfig).where(LLMProviderConfig.id == body["id"])
    )
    assert row.max_tokens is None


def test_ac_300_create_with_explicit_off(client: TestClient, db: Session):
    """显式传 `false` → 落库 0（能覆盖默认值，保留「思维链开启」这条路）。"""
    headers = _login(client, _admin(db))

    body = _create(client, headers, disable_thinking=False)

    assert body["disable_thinking"] is False
    row = db.scalar(
        select(LLMProviderConfig).where(LLMProviderConfig.id == body["id"])
    )
    assert row.disable_thinking == 0


def test_ac_300_create_with_max_tokens(client: TestClient, db: Session):
    """显式传 `max_tokens` → 落库该值。"""
    headers = _login(client, _admin(db))

    body = _create(client, headers, max_tokens=2048)

    assert body["max_tokens"] == 2048
    row = db.scalar(
        select(LLMProviderConfig).where(LLMProviderConfig.id == body["id"])
    )
    assert row.max_tokens == 2048


def test_ac_300_create_rejects_non_positive_max_tokens(client: TestClient, db: Session):
    """`max_tokens=0` → 400 `LLM_PROVIDER_INVALID`（不是 500）。"""
    headers = _login(client, _admin(db))

    response = client.post(PROVIDERS, json=_payload(max_tokens=0), headers=headers)

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "LLM_PROVIDER_INVALID"


# ------------------------------------------------------------ 更新语义


def test_update_switches_thinking_on(client: TestClient, db: Session):
    """更新传 `disable_thinking=true` → 能改。

    显式建一条「`false`（思维链开启）」的配置，再切成 `true`——
    这样才真的测到「切换」，而不是新建默认值自己撞出来的假绿。
    """
    headers = _login(client, _admin(db))
    created = _create(client, headers, disable_thinking=False)
    assert created["disable_thinking"] is False

    response = client.put(
        f"{PROVIDERS}/{created['id']}", json={"disable_thinking": True}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["disable_thinking"] is True


def test_update_without_field_keeps_thinking(client: TestClient, db: Session):
    """不传 `disable_thinking` → **保持不变**。"""
    headers = _login(client, _admin(db))
    created = _create(client, headers, disable_thinking=True)

    response = client.put(
        f"{PROVIDERS}/{created['id']}", json={"model": "MiniMax-M3"}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["disable_thinking"] is True


def test_update_without_field_keeps_max_tokens(client: TestClient, db: Session):
    """不传 `max_tokens` → 保持不变（不能因为「没提到」就清空）。"""
    headers = _login(client, _admin(db))
    created = _create(client, headers, max_tokens=4096)

    response = client.put(
        f"{PROVIDERS}/{created['id']}", json={"model": "MiniMax-M3"}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["max_tokens"] == 4096


def test_update_explicit_null_clears_max_tokens(client: TestClient, db: Session):
    """**显式传 `null` → 清空上界**（回到不限制）。

    这是「不传」与「传 null」必须分开的关键用例：
    用 `payload.get("max_tokens")` 实现会在这里失效（两种都得到 `None`）。
    """
    headers = _login(client, _admin(db))
    created = _create(client, headers, max_tokens=4096)

    response = client.put(
        f"{PROVIDERS}/{created['id']}", json={"max_tokens": None}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["max_tokens"] is None


def test_update_rejects_non_positive_max_tokens(client: TestClient, db: Session):
    """更新时 `max_tokens=-1` → 400 `LLM_PROVIDER_INVALID`。"""
    headers = _login(client, _admin(db))
    created = _create(client, headers)

    response = client.put(
        f"{PROVIDERS}/{created['id']}", json={"max_tokens": -1}, headers=headers
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "LLM_PROVIDER_INVALID"


# ------------------------------------------------------------ 审计红线


def _audit_after(db: Session) -> dict:
    log = db.scalar(
        select(AuditLog)
        .where(AuditLog.action == "llm.provider.create")
        .order_by(AuditLog.id.desc())
    )
    assert log is not None
    return log.after_data or {}


def test_audit_snapshot_excludes_new_fields(client: TestClient, db: Session):
    """**审计 `after_data` 不含 `disable_thinking` / `max_tokens`**（红线 8）。"""
    headers = _login(client, _admin(db))
    created = _create(client, headers, disable_thinking=True, max_tokens=2048)

    after = _audit_after(db)

    assert created["disable_thinking"] is True  # 确认值确实存了
    assert "disable_thinking" not in after
    assert "max_tokens" not in after


# ------------------------------------------------------------ 工厂透传


def test_factory_carries_thinking_switch(db: Session, make_provider):
    """配置里的开关与上界，经 `get_provider` 传到 provider 实例上。"""
    make_provider(model="MiniMax-M3", disable_thinking=1, max_tokens=4096)

    provider = get_provider(db)

    assert isinstance(provider, OpenAICompatProvider)
    assert provider.disable_thinking is True
    assert provider.max_tokens == 4096


def test_factory_defaults_to_off_and_unlimited(db: Session, make_provider):
    """存量配置（默认 0 / NULL）→ provider 不会注入任何思考参数。"""
    make_provider()

    provider = get_provider(db)

    assert provider.disable_thinking is False
    assert provider.max_tokens is None


def test_config_reaches_request_body(db: Session, make_provider):
    """**端到端**：DB 行 → `from_config` → 真实请求体（零 socket）。

    这一条把 T184（列）、T185（透传）、T183（注入）串成一条链，
    证明「用户在配置里打开开关」最终真的会体现在请求体上。
    """
    row = make_provider(model="MiniMax-M3", disable_thinking=1, max_tokens=2048)
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    provider = OpenAICompatProvider.from_config(
        row, FAKE_KEY, transport=httpx.MockTransport(handler)
    )
    provider.chat(LLMRequest(system="s", user="u"))

    assert seen["body"]["thinking"] == {"type": "disabled"}
    assert seen["body"]["max_tokens"] == 2048


@pytest.mark.parametrize("model", ["deepseek-chat"])
def test_config_reaches_request_body_without_thinking_key(
    db: Session, make_provider, model
):
    """DeepSeek 族 + 开关开 → 请求体**不含** `thinking`（不会 400）。"""
    row = make_provider(model=model, disable_thinking=1)
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    provider = OpenAICompatProvider.from_config(
        row, FAKE_KEY, transport=httpx.MockTransport(handler)
    )
    provider.chat(LLMRequest(system="s", user="u"))

    assert "thinking" not in seen["body"]
    assert "max_tokens" not in seen["body"]
