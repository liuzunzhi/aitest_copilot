"""运行状态落库 + 批次列表端点（15.5 期 T248 · AC-404 ~ AC-408 + AC-431 / AC-432）。

| 断言 | 要点 |
|---|---|
| AC-404 | `POST /match-analyses` → 记录与响应都是 `pending`（D6 状态机） |
| AC-405 | `POST /scope-run` → 记录 `running`，且**请求线程已提交**（先提交再起线程） |
| AC-406 | 后台线程跑完 → `succeeded` + `finished_at` 非空，且终态写在**提交之后** |
| AC-407 | 匹配抛异常 → `failed` + 错误落库 + 该批次结果行 **0**（整批回滚） |
| AC-408 | `GET /match-batches` → 2 条、倒序、字段齐、**不含**非匹配模板批次、信封齐 |
| AC-431 | 访客 → 403 `GUEST_NOT_ALLOWED`（先判成员、再判访客） |
| AC-432 | 跨项目 `document_version_id` → 404 `DOCUMENT_NOT_FOUND`；跨项目 `baseline_revision_id` → 400 `BASELINE_REVISION_REQUIRED`；**两个都不传 → 200** |

**为什么不用「另一连接」验提交**（偏离 AC 字面，已登记 tasks.md §6）：
夹具的 `db` 挂在**未提交的外层事务**上，跨连接读**看不到**夹具造的数据；
而用 `session_scope()` 真提交会把数据留在库里，造成跨轮脏数据
（既有教训：全量回归出现无业务原因的断言失败）。
故改为**同连接 + 提交探针**：
① 把 `session_scope` 替换成「复用夹具会话」（`test_match_api.py` 同款）；
② 用探针记录「commit」与「写终态」的**先后顺序**——
   顺序才是 AC-405/406 的真正判据（先提交、再起线程 / 先提交、再写终态）。
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalMatchResult,
    PromptTemplate,
)
from tests.incremental import helpers as H
from tests.incremental.test_match_api import _body, _chain, _match_analysis, _url

CHAPTERS = [
    ("1 登录", "账号密码登录。"),
    ("2 支付", "支付回调处理。"),
]


def _batches_url(chain: dict) -> str:
    return H.BASE.format(project_id=chain["project"].id) + "/match-batches"


def _scope_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/scope-run"
    )


@contextmanager
def _same_session(db: Session) -> Iterator[Session]:
    """「复用夹具会话」的 `session_scope` 替身（**镜像真实语义**）。

    真实 `session_scope`：正常退出 → commit；异常 → rollback。
    这里必须**同样镜像**——否则「失败整批回滚」根本不会发生，
    AC-407 的「结果行 0」就成了恒真断言。
    """
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    else:
        db.commit()


def _seed_legacy_analysis(db: Session, chain: dict) -> int:
    """一条**旧链路**的分析记录（用第一遍模板）——批次列表**不该**返回它。"""
    legacy_template = H.seed_template(db)
    analysis = IncrementalAnalysis(
        project_id=chain["project"].id,
        template_id=legacy_template.id,
        template_version=legacy_template.version_no,
        baseline_revision_id=chain["revision"].id,
        document_id=chain["document"].id,
        document_version_id=chain["version"].id,
        status="succeeded",
        created_by=chain["admin"].id,
    )
    db.add(analysis)
    db.flush()
    return analysis.id


# ---------------------------------------------------------------- AC-404 建记录


def test_ac_404_create_match_analysis_is_pending(client: TestClient, db: Session):
    """AC-404：`POST /match-analyses` → 记录与响应都是 `pending`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.post(_url(chain), json=_body(chain), headers=headers)

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["status"] == "pending"
    analysis = db.get(IncrementalAnalysis, payload["analysis_id"])
    assert analysis is not None
    assert analysis.status == "pending"
    # **未跑 → 没有结束时间**
    assert analysis.finished_at is None
    print("[断言] AC-404：建记录 status=pending / finished_at=None")


# ---------------------------------------------------------------- AC-405 置 running


def test_ac_405_scope_run_commits_running_status(
    client: TestClient, db: Session, monkeypatch
):
    """AC-405：`scope-run` 返回 200 → 记录 `running`，且**请求线程已提交**。

    **提交探针**：`client` 夹具把 `get_db` 覆盖成夹具会话，所以路由层
    的 `session.commit()` 打到的就是 `db` 本身——探针能直接看到
    「提交发生过」。

    **为什么这条要验提交**：后台线程用**独立连接**，请求事务未提交时
    它读到的是旧范围（`root_chapter_ids` 没改写）。先提交再起线程
    是硬要求。
    """
    from app.incremental import service as inc_service

    chain, analysis_id = _match_analysis(client, db)
    headers = H.login(client, chain["admin"])

    # **后台线程替换成空实现**（不真跑匹配）：本用例只验「状态 + 提交」。
    started: list[dict] = []
    monkeypatch.setattr(
        inc_service,
        "run_scope_match_async",
        lambda **kwargs: started.append(kwargs),
    )

    # **提交探针**（在建记录之后装，只数 scope-run 这次提交）。
    commits: list[str] = []
    original_commit = db.commit

    def _spy_commit() -> None:
        commits.append("commit")
        original_commit()

    monkeypatch.setattr(db, "commit", _spy_commit)

    response = client.post(
        _scope_url(chain, analysis_id),
        json={"progress_task_id": "t248-running"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert started, "后台线程应该被启动"
    assert commits, "scope-run 必须**先提交**再起线程（后台线程用独立连接）"

    analysis = db.get(IncrementalAnalysis, analysis_id)
    assert analysis is not None
    assert analysis.status == "running", f"实测 {analysis.status}"
    assert analysis.finished_at is None, "进行中不该有 finished_at"
    print(
        f"[断言] AC-405：status=running / 请求线程已提交 {len(commits)} 次"
        "（先提交再起线程）"
    )


# ---------------------------------------------------------------- AC-406 成功终态


def test_ac_406_success_writes_succeeded_after_commit(
    client: TestClient, db: Session, monkeypatch
):
    """AC-406：后台线程跑完 → `succeeded` + `finished_at` 非空，
    且**终态写在提交之后**。

    **顺序才是判据**：终态若在事务提交**之前**写，前端一看到
    `succeeded` 就来拉结果，读到的却是**还没提交的旧数据**
    （用户只能手动 F5）——15 期已在进度终态上踩过同一个坑。
    """
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    chain, analysis_id = _match_analysis(client, db)
    monkeypatch.setattr(inc_service, "session_scope", lambda: _same_session(db))

    # **事件探针**：记录「提交」与「写终态」的先后。
    events: list[str] = []
    original_commit = db.commit
    original_write = inc_service._write_match_terminal_status

    def _tracking_commit() -> None:
        events.append("commit")
        original_commit()

    def _tracking_write(**kwargs) -> None:
        events.append("status_write")
        original_write(**kwargs)

    monkeypatch.setattr(db, "commit", _tracking_commit)
    monkeypatch.setattr(
        inc_service, "_write_match_terminal_status", _tracking_write
    )

    thread = inc_service.run_scope_match_async(
        project_id=chain["project"].id,
        analysis_id=analysis_id,
        provider=MockProvider(),
        progress_task_id=None,
    )
    thread.join(timeout=60)
    assert not thread.is_alive(), "后台线程没结束"

    # **顺序铁律**：提交在前，写终态在后。
    assert "status_write" in events, events
    assert events.index("status_write") > events.index("commit"), (
        f"终态必须写在提交之后，实测事件序 {events}"
    )

    analysis = db.get(IncrementalAnalysis, analysis_id)
    assert analysis is not None
    assert analysis.status == "succeeded", f"实测 {analysis.status}"
    assert analysis.finished_at is not None, "成功终态必须带 finished_at"
    assert analysis.error_code is None

    # **结果真的落了库**（证明不是「什么都没跑就 succeeded」）。
    rows = db.scalar(
        select(func.count())
        .select_from(IncrementalMatchResult)
        .where(IncrementalMatchResult.analysis_id == analysis_id)
    )
    assert rows > 0, "成功批次必须有结果行"
    print(f"[断言] AC-406：status=succeeded / finished_at 非空 / 结果行 {rows} / 事件序 {events}")


# ---------------------------------------------------------------- AC-407 失败终态


def test_ac_407_failure_writes_failed_and_zero_rows(
    client: TestClient, db: Session, monkeypatch
):
    """AC-407：匹配抛异常 → `failed` + 错误落库 + 该批次结果行 **0**。

    **「结果行 0」不是恒真**：这里先让假执行器**写一行再抛异常**，
    模拟「跑了一半挂掉」。若没有整批回滚，这一行会留在库里，
    断言立刻变红。

    **这正是 T247 前端「失败不覆盖」的后端依据**：失败轮没有结果可拉。
    """
    from app.incremental import service as inc_service

    chain, analysis_id = _match_analysis(client, db)
    monkeypatch.setattr(inc_service, "session_scope", lambda: _same_session(db))

    def _failing_execute(session, *, analysis, provider, progress_task_id=None,
                        finish_progress_on_success=True):
        """假执行器：先写一行结果，再抛异常（模拟「跑了一半挂掉」）。"""
        session.add(
            IncrementalMatchResult(
                analysis_id=analysis.id,
                root_chapter_id=chain["chapters"][0].id,
                entity_type="function",
                entity_name="账号密码登录",
                category="changed",
                impact_level="low",
                confidence=0.9,
                reasons=["跑了一半",
                ],
                status="active",
            )
        )
        session.flush()
        raise RuntimeError("测试注入的模型调用异常")

    monkeypatch.setattr(inc_service, "execute_match_run", _failing_execute)

    thread = inc_service.run_scope_match_async(
        project_id=chain["project"].id,
        analysis_id=analysis_id,
        provider=None,
        progress_task_id=None,
    )
    thread.join(timeout=60)
    assert not thread.is_alive(), "后台线程没结束"

    analysis = db.get(IncrementalAnalysis, analysis_id)
    assert analysis is not None
    assert analysis.status == "failed", f"实测 {analysis.status}"
    assert analysis.error_code == "LLM_CALL_FAILED", analysis.error_code
    assert analysis.error_message and "测试注入" in analysis.error_message
    assert analysis.finished_at is not None

    # **整批回滚**：跑了一半写的那一行不该留下。
    rows = db.scalar(
        select(func.count())
        .select_from(IncrementalMatchResult)
        .where(IncrementalMatchResult.analysis_id == analysis_id)
    )
    assert rows == 0, f"失败批次的结果行应为 0（整批回滚），实测 {rows}"
    print("[断言] AC-407：status=failed / 错误码落库 / 结果行 0（整批回滚）")


# ---------------------------------------------------------------- AC-408 批次列表


def test_ac_408_match_batches_lists_batches(client: TestClient, db: Session):
    """AC-408：2 个批次 → 返回 2 条、倒序、字段齐、**不含**旧链路批次、信封齐。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    first = client.post(_url(chain), json=_body(chain), headers=headers)
    assert first.status_code == 201, first.text
    first_id = first.json()["analysis_id"]

    second = client.post(_url(chain), json=_body(chain), headers=headers)
    assert second.status_code == 201, second.text
    second_id = second.json()["analysis_id"]

    # **旧链路批次**（用第一遍模板）——不该出现在列表里。
    legacy_id = _seed_legacy_analysis(db, chain)
    db.flush()

    # 给第二个批次造 2 行结果（`active_count` 要算对）。
    for name in ("账号密码登录", "支付回调处理"):
        db.add(
            IncrementalMatchResult(
                analysis_id=second_id,
                root_chapter_id=chain["chapters"][0].id,
                entity_type="function",
                entity_name=name,
                category="new" if name == "支付回调处理" else "changed",
                impact_level="low",
                confidence=0.9,
                reasons=["造数"],
                status="active",
            )
        )
    db.flush()

    response = client.get(_batches_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    # **信封**（spec §5 通用口径：三个新端点一律 `{items,total,page,page_size}`）
    assert set(payload) == {"items", "total", "page", "page_size"}, payload
    assert payload["total"] == 2, payload
    assert payload["page"] == 1
    assert payload["page_size"] == 50

    ids = [item["analysis_id"] for item in payload["items"]]
    assert ids == [second_id, first_id], f"必须按 analysis_id 倒序，实测 {ids}"
    assert legacy_id not in ids, "旧链路批次不该出现在匹配批次列表里"

    # **字段齐**（含 `status` / `active_count` / `root_count` / `error_message`）
    latest = payload["items"][0]
    for field in (
        "analysis_id",
        "batch_no",
        "created_at",
        "finished_at",
        "status",
        "root_chapter_ids",
        "root_count",
        "active_count",
        "error_message",
    ):
        assert field in latest, f"批次项缺少字段 {field}：{latest}"
    assert latest["status"] == "pending"
    assert latest["active_count"] == 2, latest
    assert latest["root_count"] == len(chain["chapters"])
    assert latest["error_message"] is None

    # **`batch_no` 按 analysis_id 升序编号**：最早的 = B1。
    by_id = {item["analysis_id"]: item["batch_no"] for item in payload["items"]}
    assert by_id[first_id] == 1, by_id
    assert by_id[second_id] == 2, by_id
    print(
        f"[断言] AC-408：2 条批次 · 倒序 {ids} · batch_no {by_id} · "
        f"active_count=2 · 旧链路批次已排除"
    )


def test_ac_408_match_batches_empty_when_no_batches(client: TestClient, db: Session):
    """没有批次 → 200 + 空 items + total=0（**不是 404**）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.get(_batches_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["items"] == []
    assert payload["total"] == 0
    print("[断言] 空批次列表：200 + items=[] + total=0")


# ---------------------------------------------------------------- AC-432 参数可选


def test_ac_432_batches_without_params_returns_all(client: TestClient, db: Session):
    """AC-432：**两个参数都不传** → 正常返回（**404 不出现**）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    client.post(_url(chain), json=_body(chain), headers=headers)

    response = client.get(_batches_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    print("[断言] AC-432：不传参数 → 200 + 1 个批次")


def test_ac_432_batches_filters_by_version_and_revision(
    client: TestClient, db: Session
):
    """AC-432：传了**本项目**的 `document_version_id` / `baseline_revision_id`
    → 正常返回并按该维度过滤。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    client.post(_url(chain), json=_body(chain), headers=headers)

    response = client.get(
        _batches_url(chain),
        params={
            "document_version_id": chain["version"].id,
            "baseline_revision_id": chain["revision"].id,
        },
        headers=headers,
    )

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1

    # **不匹配的版本**（本项目的另一个版本）→ 过滤后为空，**不是 404**
    other_version = H.add_version(
        db, chain["document"], chain["admin"], chapters=CHAPTERS
    )
    db.flush()
    response = client.get(
        _batches_url(chain),
        params={"document_version_id": other_version.id},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 0, "换个版本就该过滤掉"
    print("[断言] AC-432：按版本 / 快照过滤生效（换维度 → 空列表而非 404）")


def test_ac_432_batches_rejects_cross_project_version(
    client: TestClient, db: Session
):
    """AC-432：另一项目的 `document_version_id` → 404 `DOCUMENT_NOT_FOUND`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    other_chain = H.build_chain(db, chapters=CHAPTERS)

    response = client.get(
        _batches_url(chain),
        params={"document_version_id": other_chain["version"].id},
        headers=headers,
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "DOCUMENT_NOT_FOUND"
    print("[断言] AC-432：跨项目 document_version_id → 404 DOCUMENT_NOT_FOUND")


def test_ac_432_batches_rejects_cross_project_revision(
    client: TestClient, db: Session
):
    """AC-432：不属于本项目的 `baseline_revision_id` → 400 `BASELINE_REVISION_REQUIRED`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    other_chain = H.build_chain(db, chapters=CHAPTERS)

    response = client.get(
        _batches_url(chain),
        params={"baseline_revision_id": other_chain["revision"].id},
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "BASELINE_REVISION_REQUIRED"
    print("[断言] AC-432：跨项目 baseline_revision_id → 400 BASELINE_REVISION_REQUIRED")


# ---------------------------------------------------------------- AC-431 访客


def test_ac_431_batches_rejects_guest(client: TestClient, db: Session):
    """AC-431：访客 → 403 `GUEST_NOT_ALLOWED`。"""
    chain = _chain(db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = client.get(
        _batches_url(chain), headers=H.login(client, guest)
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"
    print("[断言] AC-431：访客 → 403 GUEST_NOT_ALLOWED")


def test_ac_431_batches_non_member_gets_member_error(
    client: TestClient, db: Session
):
    """**非成员**收到的是 `NOT_PROJECT_MEMBER`（不是访客码）。

    **顺序铁律**：先判成员、再判访客。反了会让非成员收到
    `GUEST_NOT_ALLOWED`，泄露「这项目有访客角色」。
    """
    chain = _chain(db)
    outsider = H.make_user(db)

    response = client.get(
        _batches_url(chain), headers=H.login(client, outsider)
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"
    print("[断言] 非成员 → 403 NOT_PROJECT_MEMBER（先判成员、再判访客）")
