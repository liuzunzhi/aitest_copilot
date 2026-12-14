"""`GET /analyses/{id}/run-logs` 端点（15 期 T245）。

**这个端点查的是 `llm_run_logs`（模型调用留痕），不是 `audit_logs`（用户操作审计）**：

| 表 | 回答的问题 |
|---|---|
| `llm_run_logs` | 这轮匹配**调了几次模型、耗时多久、失败没有**（成本 / 排查） |
| `audit_logs` | **谁在何时做了什么操作**（责任追溯） |

一条留痕 = **一次任务**（一次匹配的全程），不是一次 HTTP 调用。

| 断言 | 要点 |
|---|---|
| 归属本项目的分析 | 返回该分析下的留痕行（按 id 倒序） |
| 空列表 | 没有留痕时返回**空列表**，不是 404 |
| 跨项目 | 分析不属于本项目 → 404（不泄露别的项目的分析存在性） |
| 权限 | 成员可读；非成员 → 403 `NOT_PROJECT_MEMBER` |
| 脱敏 | 响应里**没有** API Key / Prompt 正文（表里根本没有这些列） |
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.llm import LLMRunLog
from tests.incremental import helpers as H
from tests.incremental.test_match_api import _match_analysis


def _run_logs_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/run-logs"
    )


def _write_log(
    db: Session,
    *,
    project_id: int,
    analysis_id: int,
    status: str = "succeeded",
    call_count: int = 7,
    latency_ms: int = 1234,
) -> LLMRunLog:
    """写一条留痕行（按真实表结构）。"""
    log = LLMRunLog(
        task_type="incremental_match",
        project_id=project_id,
        analysis_id=analysis_id,
        provider_name="DeepSeek 生产",
        model="deepseek-chat",
        template_id=None,
        template_version=3,
        call_count=call_count,
        latency_ms=latency_ms,
        status=status,
        error_code=None if status == "succeeded" else "LLM_CALL_FAILED",
        error_message=None if status == "succeeded" else "模型服务连接超时",
    )
    db.add(log)
    db.flush()
    return log


def test_run_logs_returns_rows_for_analysis(client: TestClient, db: Session):
    """本轮分析的留痕行按 id 倒序返回。"""
    chain, analysis_id = _match_analysis(client, db)
    project_id = chain["project"].id
    first = _write_log(db, project_id=project_id, analysis_id=analysis_id, call_count=3)
    second = _write_log(db, project_id=project_id, analysis_id=analysis_id, call_count=9)

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 2
    ids = [item["id"] for item in payload["items"]]
    assert ids == [second.id, first.id], "留痕必须按 id 倒序（最新的在前）"
    assert payload["items"][0]["call_count"] == 9
    assert payload["items"][0]["provider_name"] == "DeepSeek 生产"
    assert payload["items"][0]["model"] == "deepseek-chat"
    assert payload["items"][0]["task_type"] == "incremental_match"


def test_run_logs_empty_list_is_not_404(client: TestClient, db: Session):
    """没有留痕 → **空列表**，不是 404（前端据此显示「暂无留痕」）。"""
    chain, analysis_id = _match_analysis(client, db)

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["items"] == []
    assert payload["total"] == 0


def test_run_logs_only_returns_own_analysis(client: TestClient, db: Session):
    """**别的分析的留痕不出现**（不能串台）。"""
    chain, analysis_id = _match_analysis(client, db)
    project_id = chain["project"].id
    _write_log(db, project_id=project_id, analysis_id=analysis_id)

    # 同一项目下的**另一条**分析记录（用同一份夹具数据建第二条）
    headers = H.login(client, chain["admin"])
    body = {
        "baseline_revision_id": chain["revision"].id,
        "chapter_ids": [chain["chapters"][0].id],
    }
    other = client.post(
        f"{H.BASE.format(project_id=project_id)}/match-analyses",
        json=body,
        headers=headers,
    )
    assert other.status_code == 201, other.text
    other_analysis_id = int(other.json()["analysis_id"])
    _write_log(db, project_id=project_id, analysis_id=other_analysis_id)

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1, "只应返回本轮分析自己的留痕"


def test_run_logs_failed_row_carries_error(client: TestClient, db: Session):
    """失败行带错误码与错误摘要（**已脱敏**，后端写入时就截断）。"""
    chain, analysis_id = _match_analysis(client, db)
    _write_log(
        db,
        project_id=chain["project"].id,
        analysis_id=analysis_id,
        status="failed",
    )

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["status"] == "failed"
    assert item["error_code"] == "LLM_CALL_FAILED"
    assert item["error_message"] == "模型服务连接超时"


def test_run_logs_readable_by_member(client: TestClient, db: Session):
    """成员可读（读接口不含写动作）。"""
    chain, analysis_id = _match_analysis(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=H.login(client, member),
    )

    assert response.status_code == 200, response.text


def test_run_logs_rejects_non_member(client: TestClient, db: Session):
    """非成员 → 403 `NOT_PROJECT_MEMBER`。"""
    chain, analysis_id = _match_analysis(client, db)
    outsider = H.make_user(db)

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_run_logs_requires_analysis_in_project(client: TestClient, db: Session):
    """分析记录不属于该项目 → 404（不泄露别的项目的分析存在性）。"""
    chain, _analysis_id = _match_analysis(client, db)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    db.flush()

    response = client.get(
        f"{H.BASE.format(project_id=other_project.id)}/analyses/999999/run-logs",
        headers=H.login(client, other_admin),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_run_logs_response_has_no_secrets(client: TestClient, db: Session):
    """**响应里没有密钥 / Prompt 正文**（表结构保证，不是靠代码自觉）。"""
    chain, analysis_id = _match_analysis(client, db)
    _write_log(db, project_id=chain["project"].id, analysis_id=analysis_id)

    response = client.get(
        _run_logs_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    body = response.text
    for forbidden in ("api_key", "apiKey", "sk-", "system_prompt", "user_prompt"):
        assert forbidden not in body, f"响应泄露了不该出现的字段：{forbidden}"
