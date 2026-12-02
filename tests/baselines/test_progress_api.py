"""进度读接口（12.9 期 · T171）。

覆盖 `GET /api/projects/{pid}/baselines/derive/progress`：
正常读取、字段齐全、跳过原因文案、权限矩阵、跨项目隔离、
404 契约、终态可读、以及「请求体带 `progress_task_id` 能真正落到进度上」。

**路由顺序**有一条硬约束：本文件用
`test_progress_route_is_not_shadowed_by_derive_id` 钉死——
FastAPI 按声明顺序匹配路径，`progress` 排在 `{derive_id}` 之后
会被 `int` 类型的路径参数先吃掉 → 422 而不是 404。
"""

import pytest

from app.common import progress as progress_store
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines/derive"
PROGRESS = BASE + "/progress"


@pytest.fixture(autouse=True)
def _clear_progress_store():
    """进度存进程内存——每个用例前后清空，避免用例之间串状态。"""
    progress_store.clear_all()
    yield
    progress_store.clear_all()


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _seed(task_id: str, project_id: int, *, total: int = 3) -> None:
    """造一条运行中的进度快照。"""
    progress_store.start(
        task_id, task_type="baseline_derive", project_id=project_id, total=total
    )


def _seed_with_lines(task_id: str, project_id: int) -> None:
    """造一条带两行日志的快照（正常章 + 跳过章）。"""
    _seed(task_id, project_id, total=3)
    progress_store.update(
        task_id,
        project_id=project_id,
        line=progress_store.ProgressLogLine(
            index=1, total=3, title="1.1 引言", level=1,
            new_modules=1, new_functions=2, new_points=3, skipped_reason=None,
        ),
    )
    progress_store.update(
        task_id,
        project_id=project_id,
        line=progress_store.ProgressLogLine(
            index=2, total=3, title="附录 A", level=1,
            new_modules=0, new_functions=0, new_points=0,
            skipped_reason="empty_content",
        ),
    )


# ------------------------------------------------------------ 正常读取


def test_ac_275_progress_returns_snapshot(client, project, headers):
    """进度快照能读出来，字段齐全。"""
    _seed_with_lines("task-1", project.id)

    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["task_id"] == "task-1"
    assert body["task_type"] == "baseline_derive"
    assert body["status"] == "running"
    assert body["total"] == 3
    assert body["completed"] == 2
    assert body["current_chapter_title"] == "附录 A"
    assert len(body["logs"]) == 2


def test_ac_275_progress_log_lines_carry_counts(client, project, headers):
    """每行带「第几章 / 标题 / 新增了几个」。"""
    _seed_with_lines("task-1", project.id)

    body = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=headers,
    ).json()

    first = body["logs"][0]
    assert first["index"] == 1
    assert first["total"] == 3
    assert first["title"] == "1.1 引言"
    assert first["level"] == 1
    assert first["new_modules"] == 1
    assert first["new_functions"] == 2
    assert first["new_points"] == 3
    assert first["skipped_reason"] is None


def test_ac_275_skipped_reason_is_verbatim(client, project, headers):
    """跳过原因是**既有常量的原值**——前端据此映射成「空章节」等文案。"""
    _seed_with_lines("task-1", project.id)

    body = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=headers,
    ).json()

    assert body["logs"][1]["skipped_reason"] == "empty_content"


def test_ac_275_terminal_snapshot_still_readable(client, project, headers):
    """终态快照**仍可读**——前端在推导失败后还要读它显示错误。"""
    _seed("task-1", project.id)
    progress_store.finish(
        "task-1",
        project_id=project.id,
        status=progress_store.STATUS_FAILED,
        error_code="LLM_OUTPUT_INVALID",
        error_message="模型返回不是合法的推导结果",
    )

    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_code"] == "LLM_OUTPUT_INVALID"
    assert body["error_message"] == "模型返回不是合法的推导结果"
    assert body["finished_at"] is not None


# ------------------------------------------------------------ 404 契约


def test_ac_275_unknown_task_returns_404(client, project, headers):
    """未知 `task_id` → 404 `BASELINE_DERIVE_NOT_FOUND`（**零新增错误码**）。"""
    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=nope",
        headers=headers,
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "BASELINE_DERIVE_NOT_FOUND"


def test_ac_276_cross_project_task_returns_404(client, db, project, admin, headers):
    """**跨项目读别人的 task_id → 404**（不是 403——不泄露任务存在性）。"""
    from tests.baselines.helpers import add_member, make_project

    _seed("task-1", project.id)

    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=headers,
    )
    # 本项目读自己的是 200
    assert response.status_code == 200, response.text

    # 换一个**admin 也是成员**的项目，读同一个 task_id → 404
    other = make_project(db, name="别的项目")
    add_member(db, other, admin, "project_admin")

    denied = client.get(
        PROGRESS.format(project_id=other.id) + "?task_id=task-1",
        headers=headers,
    )
    assert denied.status_code == 404, denied.text


def test_ac_276_missing_task_id_returns_422(client, project, headers):
    """不传 `task_id` → 422（FastAPI 的必填参数校验）。"""
    response = client.get(
        PROGRESS.format(project_id=project.id),
        headers=headers,
    )

    assert response.status_code == 422, response.text


# ------------------------------------------------------------ 权限矩阵


def test_ac_276_outsider_cannot_read_progress(client, project, outsider_headers):
    """非成员 → 403 `NOT_PROJECT_MEMBER`（复用既有错误码）。"""
    _seed("task-1", project.id)

    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=outsider_headers,
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_ac_276_member_can_read_progress(client, project, member_headers):
    """普通成员（含访客）**可读**进度——读权限与既有列表接口同口径。"""
    _seed("task-1", project.id)

    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=member_headers,
    )

    assert response.status_code == 200, response.text


# ------------------------------------------------- 端到端：请求 → 进度


def test_ac_275_progress_task_id_reaches_the_store(client, db, project, admin, headers, provider):
    """**`progress_task_id` 真的落到进度上**（不是被 Pydantic 静默丢弃）。

    这是本期最容易被忽略的坑：`DeriveRunRequest` 没有 `extra="allow"`，
    Pydantic 默认 `ignore` 会把多余字段**静默丢掉且不报错**。
    """
    from app.models.incremental import PromptTemplate
    from sqlalchemy import select

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )

    response = client.post(
        BASE.format(project_id=project.id),
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
            "progress_task_id": "task-e2e",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text

    progress = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-e2e",
        headers=headers,
    )
    assert progress.status_code == 200, progress.text
    body = progress.json()
    assert body["task_id"] == "task-e2e"
    assert body["status"] == "succeeded"
    assert body["total"] == 1
    assert body["completed"] == 1
    assert len(body["logs"]) == 1


def test_derive_without_progress_task_id_still_works(
    client, db, project, admin, headers, provider
):
    """**不传 `progress_task_id`** → 旧行为零变化（向后兼容）。"""
    from app.models.incremental import PromptTemplate
    from sqlalchemy import select

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "账号密码登录")]
    )

    response = client.post(
        BASE.format(project_id=project.id),
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "succeeded"


def test_progress_route_is_not_shadowed_by_derive_id(client, project, headers):
    """`progress` 不能被 `{derive_id}` 吃掉。

    FastAPI 按**声明顺序**匹配路径。若 `progress` 路由排在
    `/{derive_id}` 之后，`progress` 会被 `int` 类型的路径参数先匹配 →
    返回 **422 int_parsing**，永远拿不到进度。
    """
    _seed("task-1", project.id)

    response = client.get(
        PROGRESS.format(project_id=project.id) + "?task_id=task-1",
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert "detail" not in response.json()
