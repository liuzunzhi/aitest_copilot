"""新链路 `scope-run` / `scope-progress` 端点（15 期 T236）。

| 断言 | 要点 |
|---|---|
| `scope-run` **立即返回** | 响应耗时可忽略，不等待匹配完成（线程被替换成空实现） |
| 请求内校验 | 归档 409 → 角色 403 → 章节 404/400；`baseline_revision_id` 不一致 → 400 |
| 分析根改写 | 传了 `chapter_ids` → 落库的 `root_chapter_ids` 跟着变 |
| `scope-progress` | 成员可读；任务不存在 → 404；状态 / 进度 / 错误信息透传 |
| 权限 | 普通成员不能跑匹配（403）；但能读进度 |

**为什么用 monkeypatch 替换 `run_scope_match_async`**：真线程会开独立连接做真提交，
夹具事务看不到、还会留脏数据（既有教训）。编排本身由服务层用例覆盖，
这里只测**端点契约与校验**。
"""

import time

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.common import progress as progress_store
from tests.incremental import helpers as H
from tests.incremental.test_match_api import _chain, _match_analysis


def _scope_url(chain: dict, analysis_id: int) -> str:
    return f"{H.BASE.format(project_id=chain['project'].id)}/analyses/{analysis_id}/scope-run"


def _progress_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/scope-progress"
    )


# ---------------------------------------------------------------- scope-run


def test_scope_run_returns_immediately(client: TestClient, db: Session, monkeypatch):
    """**立即返回**：线程被替换成空实现，响应里带 `task_id` 与 running。"""
    from app.incremental import service as inc_service

    calls: list[dict] = []
    monkeypatch.setattr(
        inc_service, "run_scope_match_async", lambda **kwargs: calls.append(kwargs)
    )
    chain, analysis_id = _match_analysis(client, db)

    started = time.monotonic()
    response = client.post(
        _scope_url(chain, analysis_id),
        json={"progress_task_id": "task-abc"},
        headers=H.login(client, chain["admin"]),
    )
    elapsed = time.monotonic() - started

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["analysis_id"] == analysis_id
    assert payload["task_id"] == "task-abc"
    assert payload["status"] == "running"
    assert elapsed < 1.0
    assert calls and calls[0]["progress_task_id"] == "task-abc"


def test_scope_run_rewrites_roots(client: TestClient, db: Session, monkeypatch):
    """传了 `chapter_ids` → 分析根被改写（重跑可换范围）。"""
    from app.incremental import service as inc_service

    monkeypatch.setattr(
        inc_service, "run_scope_match_async", lambda **kwargs: None
    )
    chain, analysis_id = _match_analysis(client, db)
    only = [chain["chapters"][1].id]

    response = client.post(
        _scope_url(chain, analysis_id),
        json={"chapter_ids": only},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    assert analysis.root_chapter_ids == only


def test_scope_run_rejects_member(client: TestClient, db: Session, monkeypatch):
    """普通成员 → 403 `NOT_PROJECT_ADMIN`（写操作限管理员）。"""
    from app.incremental import service as inc_service

    monkeypatch.setattr(
        inc_service, "run_scope_match_async", lambda **kwargs: None
    )
    chain, analysis_id = _match_analysis(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = client.post(
        _scope_url(chain, analysis_id),
        json={},
        headers=H.login(client, member),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"


def test_scope_run_rejects_archived_project(client: TestClient, db: Session, monkeypatch):
    from app.incremental import service as inc_service

    monkeypatch.setattr(
        inc_service, "run_scope_match_async", lambda **kwargs: None
    )
    chain, analysis_id = _match_analysis(client, db)
    chain["project"].status = "archived"
    db.flush()

    response = client.post(
        _scope_url(chain, analysis_id),
        json={},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 409
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_scope_run_rejects_empty_chapters(client: TestClient, db: Session, monkeypatch):
    from app.incremental import service as inc_service

    monkeypatch.setattr(
        inc_service, "run_scope_match_async", lambda **kwargs: None
    )
    chain, analysis_id = _match_analysis(client, db)

    response = client.post(
        _scope_url(chain, analysis_id),
        json={"chapter_ids": []},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 400
    assert response.json()["code"] == "MATCH_INPUT_EMPTY"


def test_scope_run_rejects_baseline_mismatch(client: TestClient, db: Session, monkeypatch):
    from app.incremental import service as inc_service

    monkeypatch.setattr(
        inc_service, "run_scope_match_async", lambda **kwargs: None
    )
    chain, analysis_id = _match_analysis(client, db)
    other = H.make_revision(db, chain["project"], status="approved", version_no=9)
    db.flush()

    response = client.post(
        _scope_url(chain, analysis_id),
        json={"baseline_revision_id": other.id},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 400
    assert response.json()["code"] == "BASELINE_REVISION_REQUIRED"


# ---------------------------------------------------------------- scope-progress


def test_scope_progress_missing_task_returns_404(client: TestClient, db: Session):
    chain, analysis_id = _match_analysis(client, db)

    response = client.get(
        _progress_url(chain, analysis_id),
        params={"task_id": "no-such-task"},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_scope_progress_returns_snapshot(client: TestClient, db: Session):
    """进度字段完整透传（状态 / 完成数 / 日志 / 错误信息）。"""
    chain, analysis_id = _match_analysis(client, db)
    task_id = "task-progress-1"
    progress_store.clear(task_id)
    project_id = chain["project"].id
    progress_store.start(
        task_id, task_type="incremental_match", project_id=project_id, total=2
    )
    progress_store.update(
        task_id,
        project_id=project_id,
        line=progress_store.ProgressLogLine(
            index=1, total=2, title="登录失败次数限制", level=1,
            new_modules=0, new_functions=0, new_points=0,
        ),
    )
    progress_store.finish(
        task_id, project_id=project_id, status=progress_store.STATUS_SUCCEEDED
    )

    response = client.get(
        _progress_url(chain, analysis_id),
        params={"task_id": task_id},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["task_id"] == task_id
    assert payload["status"] == "succeeded"
    assert payload["total"] == 2
    assert payload["completed"] == 1
    assert payload["logs"][0]["title"] == "登录失败次数限制"
    progress_store.clear(task_id)


def test_scope_progress_readable_by_member(client: TestClient, db: Session):
    """成员可读进度（普通成员不等于管理员，但读接口放行）。"""
    chain, analysis_id = _match_analysis(client, db)
    task_id = "task-progress-2"
    progress_store.clear(task_id)
    progress_store.start(
        task_id, task_type="incremental_match", project_id=chain["project"].id, total=0
    )
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = client.get(
        _progress_url(chain, analysis_id),
        params={"task_id": task_id},
        headers=H.login(client, member),
    )

    assert response.status_code == 200, response.text
    progress_store.clear(task_id)


def test_scope_progress_rejects_non_member(client: TestClient, db: Session):
    chain, analysis_id = _match_analysis(client, db)
    outsider = H.make_user(db)

    response = client.get(
        _progress_url(chain, analysis_id),
        params={"task_id": "x"},
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_scope_progress_requires_analysis_in_project(client: TestClient, db: Session):
    """分析记录不属于该项目 → 404（不泄露别的项目的分析存在性）。"""
    chain, _analysis_id = _match_analysis(client, db)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    db.flush()

    response = client.get(
        f"{H.BASE.format(project_id=other_project.id)}/analyses/999999/scope-progress",
        params={"task_id": "x"},
        headers=H.login(client, other_admin),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"
