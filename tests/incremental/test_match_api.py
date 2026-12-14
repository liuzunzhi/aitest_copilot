"""新链路建记录端点（15 期 T235 · AC-387 + 校验顺序）。

| 断言 | 要点 |
|---|---|
| 建记录**不产生任何结论** | `status='pending'` 且没跑第一遍 → `incremental_conclusions` 零行 |
| `root_chapter_ids` 存下分析根 | 按用户勾选顺序 |
| 图快照已绑定 | `target_graph_snapshot_id` 非空（上游 / 下游扩散靠它可复现） |
| 校验顺序 | 项目 404 → 归档 409 → 角色 403 → 章节 404 → 空章节 400 → 基线快照 400 |
| 权限 | 管理员可用；普通成员 / 访客 403；非成员 403 |

**校验顺序必须逐条钉住**：顺序错了用户会收到**指不到真因**的错误码
（比如项目已归档却先报「你不是管理员」）。

**15.5 期 T248 · D6 状态机**：`status` 由「创建即 succeeded」改为 **`pending`**
（建记录 = 已建、未跑）。只改了 **2 条**断言（见 spec §7.1 #1 / #2）。
"""

import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalConclusion,
    IncrementalMatchResult,
    PromptTemplate,
)
from tests.incremental import helpers as H

CHAPTERS = [
    ("1 登录", "账号密码登录。"),
    ("2 支付", "支付回调处理。"),
]


def _chain(db: Session) -> dict:
    return H.build_chain(db, chapters=CHAPTERS)


def _url(chain: dict) -> str:
    return H.BASE.format(project_id=chain["project"].id) + "/match-analyses"


def _body(chain: dict, chapter_ids=None) -> dict:
    return {
        "baseline_revision_id": chain["revision"].id,
        "chapter_ids": chapter_ids
        if chapter_ids is not None
        else [chapter.id for chapter in chain["chapters"]],
    }


def _admin_headers(client: TestClient, db: Session) -> tuple[dict, dict]:
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    return chain, headers


# ---------------------------------------------------------------- 建记录


def test_create_match_analysis_succeeds(client: TestClient, db: Session):
    chain, headers = _admin_headers(client, db)

    response = client.post(_url(chain), json=_body(chain), headers=headers)

    assert response.status_code == 201, response.text
    payload = response.json()
    # **15.5 期 T248 · D6 状态机**：建记录 = **已建、未跑** → `pending`。
    # 15 期的「创建即 succeeded」被修订（见 spec §2.3 / §7.1 #1）。
    assert payload["status"] == "pending"
    assert payload["analysis_id"] > 0
    assert payload["baseline_revision_id"] == chain["revision"].id
    assert payload["root_chapter_ids"] == [c.id for c in chain["chapters"]]
    assert payload["template_name"] == "增量分析·匹配助手·防呆"


def test_create_match_analysis_produces_no_conclusions(client: TestClient, db: Session):
    """**建记录不跑第一遍** → `incremental_conclusions` 零行。

    判据**三段式**（plan §7.2 铁律）：① 确实没有结论 ② 记录本身建成功了
    ③ stats 里明确记着「没跑过第一遍」——只断言 ① 的话，「连记录都没建成」
    也会全绿。
    """
    chain, headers = _admin_headers(client, db)

    response = client.post(_url(chain), json=_body(chain), headers=headers)
    assert response.status_code == 201

    count = db.scalar(select(func.count()).select_from(IncrementalConclusion))
    assert count == 0

    analysis = db.get(IncrementalAnalysis, response.json()["analysis_id"])
    assert analysis is not None
    assert (analysis.stats or {}).get("match_ran_first_pass") is None


def test_create_match_analysis_binds_graph_snapshot(client: TestClient, db: Session):
    """图快照已绑定（上游 / 下游扩散靠它保证可复现）。"""
    chain, headers = _admin_headers(client, db)

    response = client.post(_url(chain), json=_body(chain), headers=headers)

    analysis = db.get(IncrementalAnalysis, response.json()["analysis_id"])
    assert analysis is not None
    assert analysis.target_graph_snapshot_id is not None
    # **15.5 期 T248 · D6 状态机**：同 §7.1 #1，建记录 = `pending`。
    assert analysis.status == "pending"
    assert analysis.root_chapter_ids == [c.id for c in chain["chapters"]]


def test_create_match_analysis_uses_match_template(client: TestClient, db: Session):
    """模板由后端按名字取，前端**没有选择权**。"""
    chain, headers = _admin_headers(client, db)

    response = client.post(_url(chain), json=_body(chain), headers=headers)

    analysis = db.get(IncrementalAnalysis, response.json()["analysis_id"])
    template = db.get(PromptTemplate, analysis.template_id)
    assert template is not None
    assert template.name == "增量分析·匹配助手·防呆"
    assert template.task_type == "incremental"
    assert analysis.template_version == template.version_no


def test_create_match_analysis_writes_audit(client: TestClient, db: Session):
    """建记录写审计（与旧链路同款：写数据 → flush → 审计 → commit）。"""
    chain, headers = _admin_headers(client, db)

    client.post(_url(chain), json=_body(chain), headers=headers)

    from app.models.system import AuditLog

    row = db.scalar(
        select(AuditLog).where(AuditLog.action == "incremental.match.analysis.create")
    )
    assert row is not None
    assert row.target_type == "incremental_analysis"


def test_create_match_analysis_dedupes_chapter_ids(client: TestClient, db: Session):
    """重复传的章节 id 只算一次（勾选顺序保留）。"""
    chain, headers = _admin_headers(client, db)
    chapter_ids = [chain["chapters"][0].id, chain["chapters"][0].id]

    response = client.post(_url(chain), json=_body(chain, chapter_ids), headers=headers)

    assert response.status_code == 201
    assert response.json()["root_chapter_ids"] == [chain["chapters"][0].id]


# ---------------------------------------------------------------- 校验顺序


def test_missing_project_returns_404(client: TestClient, db: Session):
    chain, headers = _admin_headers(client, db)
    url = H.BASE.format(project_id=999999) + "/match-analyses"

    response = client.post(url, json=_body(chain), headers=headers)

    assert response.status_code == 404
    assert response.json()["code"] == "PROJECT_NOT_FOUND"


def test_archived_project_returns_409(client: TestClient, db: Session):
    """归档项目 → 409（**在角色判定之前**）。"""
    chain, headers = _admin_headers(client, db)
    chain["project"].status = "archived"
    db.flush()

    response = client.post(_url(chain), json=_body(chain), headers=headers)

    assert response.status_code == 409
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_non_admin_member_returns_403(client: TestClient, db: Session):
    """普通成员 → 403 `NOT_PROJECT_ADMIN`。"""
    chain, headers = _admin_headers(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    member_headers = H.login(client, member)

    response = client.post(_url(chain), json=_body(chain), headers=member_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"


def test_guest_returns_403(client: TestClient, db: Session):
    """访客 → 403 `NOT_PROJECT_ADMIN`（访客也是「不是管理员」）。"""
    chain, headers = _admin_headers(client, db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")
    guest_headers = H.login(client, guest)

    response = client.post(_url(chain), json=_body(chain), headers=guest_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"


def test_non_member_returns_403(client: TestClient, db: Session):
    """非成员 → 403。

    **错误码是 `NOT_PROJECT_ADMIN` 而不是 `NOT_PROJECT_MEMBER`**——这与既有
    `ensure_admin` 的口径一致：非成员与角色不符**统一**用
    `NOT_PROJECT_ADMIN`，区分会泄露「项目里有没有这个人」。
    """
    chain, headers = _admin_headers(client, db)
    outsider = H.make_user(db)
    outsider_headers = H.login(client, outsider)

    response = client.post(_url(chain), json=_body(chain), headers=outsider_headers)

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"


def test_empty_chapter_ids_returns_400(client: TestClient, db: Session):
    """没勾章节 → 400 `MATCH_INPUT_EMPTY`。"""
    chain, headers = _admin_headers(client, db)

    response = client.post(_url(chain), json=_body(chain, []), headers=headers)

    assert response.status_code == 400
    assert response.json()["code"] == "MATCH_INPUT_EMPTY"


def test_chapter_of_other_project_returns_404(client: TestClient, db: Session):
    """章节不属于本项目 → 404 `MATCH_CHAPTER_NOT_FOUND`。"""
    chain, headers = _admin_headers(client, db)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    _doc, _ver, other_chapters = H.make_document_version(
        db, other_project, other_admin, chapters=[("9 别的", "别的正文。")]
    )
    db.flush()

    response = client.post(
        _url(chain), json=_body(chain, [other_chapters[0].id]), headers=headers
    )

    assert response.status_code == 404
    assert response.json()["code"] == "MATCH_CHAPTER_NOT_FOUND"


def test_unknown_chapter_returns_404(client: TestClient, db: Session):
    chain, headers = _admin_headers(client, db)

    response = client.post(_url(chain), json=_body(chain, [888888]), headers=headers)

    assert response.status_code == 404
    assert response.json()["code"] == "MATCH_CHAPTER_NOT_FOUND"


def test_missing_baseline_revision_returns_400(client: TestClient, db: Session):
    """基线快照不存在 / 未审核通过 → 400 `BASELINE_REVISION_REQUIRED`。"""
    chain, headers = _admin_headers(client, db)
    body = _body(chain)
    body["baseline_revision_id"] = 999999

    response = client.post(_url(chain), json=body, headers=headers)

    assert response.status_code == 400
    assert response.json()["code"] == "BASELINE_REVISION_REQUIRED"


def test_unapproved_baseline_revision_returns_400(client: TestClient, db: Session):
    """快照存在但**未审核通过** → 同样 400。"""
    chain, headers = _admin_headers(client, db)
    chain["revision"].status = "submitted"
    db.flush()

    response = client.post(_url(chain), json=_body(chain), headers=headers)

    assert response.status_code == 400
    assert response.json()["code"] == "BASELINE_REVISION_REQUIRED"


def test_archived_project_check_precedes_role_check(client: TestClient, db: Session):
    """归档项目 + 普通成员 → **409**（归档先判），不是 403。"""
    chain, headers = _admin_headers(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    member_headers = H.login(client, member)
    chain["project"].status = "archived"
    db.flush()

    response = client.post(_url(chain), json=_body(chain), headers=member_headers)

    assert response.status_code == 409
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_role_check_precedes_chapter_check(client: TestClient, db: Session):
    """普通成员 + 非法章节 → **403**（角色先判），不是 404。"""
    chain, headers = _admin_headers(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    member_headers = H.login(client, member)

    response = client.post(
        _url(chain), json=_body(chain, [888888]), headers=member_headers
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"


def test_failed_validation_creates_no_record(client: TestClient, db: Session):
    """校验失败**不留脏记录**。"""
    chain, headers = _admin_headers(client, db)
    before = db.scalar(select(func.count()).select_from(IncrementalAnalysis))

    client.post(_url(chain), json=_body(chain, [888888]), headers=headers)

    after = db.scalar(select(func.count()).select_from(IncrementalAnalysis))
    assert after == before

# ---------------------------------------------------------------- T236 匹配执行


def _match_analysis(client: TestClient, db: Session, *, chapters=None):
    """建一条新链路分析记录（走 T235 的端点），返回 (chain, analysis_id)。"""
    chain = _chain(db) if chapters is None else H.build_chain(db, chapters=chapters)
    headers = H.login(client, chain["admin"])
    body = _body(chain)
    response = client.post(_url(chain), json=body, headers=headers)
    assert response.status_code == 201, response.text
    return chain, response.json()["analysis_id"]


def _baseline_function(db: Session, chain, *, name="账号密码登录"):
    """一条基线功能。**模块名必须唯一**（`build_chain` 已建过「支付模块」）。"""
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"匹配模块-{uuid.uuid4().hex[:6]}",
        function_name=name,
    )
    db.flush()
    return structure["function"]


def _run(db: Session, chain, analysis_id, *, queue=None, progress_task_id=None):
    from app.incremental import matcher as matcher_mod
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    provider = MockProvider(queue=queue)
    summary = inc_service.execute_match_run(
        db,
        analysis=analysis,
        provider=provider,
        progress_task_id=progress_task_id,
    )
    return summary, provider, analysis, matcher_mod


def test_execute_match_run_writes_new_rows(client: TestClient, db: Session):
    """Mock 默认判新增 → 每条实体落一行 `category='new'`。"""
    chain, analysis_id = _match_analysis(client, db)
    _baseline_function(db, chain)

    summary, _provider, analysis, _m = _run(db, chain, analysis_id)

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id
        )
    ).all()
    assert summary.result_count == len(rows) > 0
    assert {row.category for row in rows} == {"new"}
    assert {row.impact_level for row in rows} == {"none"}
    assert all(row.matched_target_id is None for row in rows)


def test_execute_match_run_dedupes_entities_across_chapters(client: TestClient, db: Session):
    """同一实体名只落**一行**（P1-5：唯一键不含 root_chapter_id）。"""
    chapters = [
        ("1 登录", "登录失败次数限制"),
        ("2 安全", "登录失败次数限制"),
    ]
    chain, analysis_id = _match_analysis(client, db, chapters=chapters)
    _baseline_function(db, chain)

    _summary, _provider, analysis, _m = _run(db, chain, analysis_id)

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id
        )
    ).all()
    names = [row.entity_name for row in rows]
    assert names.count("登录失败次数限制") == 1


def test_execute_match_run_modify_has_diff_excerpt(client: TestClient, db: Session):
    """命中基线 → `diff_excerpt` 有证据段；无溯源也写得下 `unavailable`。"""
    chain, analysis_id = _match_analysis(client, db)
    function = _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "modify",
                "matched_target_type": "function",
                "matched_target_id": function.id,
                "impact_level": "low",
                "confidence": 0.9,
                "reasons": ["同一功能"],
            }
        )
    ]

    _summary, _provider, analysis, _m = _run(db, chain, analysis_id, queue=queue)

    row = db.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis.id,
            # **按实体名定位**：不带 `order_by` 的 select 会按唯一索引顺序返回，
            # 中文排序不是插入顺序——用 `scalar()` 拿「第一行」会拿错条。
            IncrementalMatchResult.entity_name == "账号密码登录。",
        )
    )
    assert row.category == "changed"
    assert row.matched_target_id == function.id
    assert row.diff_excerpt is not None
    evidence = json.loads(row.diff_excerpt)
    assert evidence["diff_source"] == "unavailable"  # 手工基线无溯源


def test_rerun_archives_previous_rows(client: TestClient, db: Session):
    """重跑：上一批归档（**UPDATE，不 DELETE**），不撞唯一键。"""
    chain, analysis_id = _match_analysis(client, db)
    _baseline_function(db, chain)
    _run(db, chain, analysis_id)

    _run(db, chain, analysis_id)

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis_id
        )
    ).all()
    actives = [row for row in rows if row.status == "active"]
    archived = [row for row in rows if row.status == "archived"]
    assert actives
    assert archived
    assert len(rows) == len(actives) + len(archived)


def test_stats_use_match_prefix(client: TestClient, db: Session):
    """统计键全部 `match_` 前缀，且带分析根与范围信息。"""
    chain, analysis_id = _match_analysis(client, db)
    _baseline_function(db, chain)

    _summary, _provider, analysis, _m = _run(db, chain, analysis_id)

    stats = analysis.stats or {}
    assert stats["match_new_count"] >= 1
    assert stats["match_roots"] == [c.id for c in chain["chapters"]]
    assert stats["match_scope_chapter_count"] >= 1
    assert stats["match_graph_snapshot_missing"] is False
    assert stats["match_diff_degraded_count"] == 0


def test_progress_reaches_succeeded(client: TestClient, db: Session):
    """进度从 running 走到 succeeded，`completed == total`。"""
    from app.common import progress as progress_store

    chain, analysis_id = _match_analysis(client, db)
    _baseline_function(db, chain)
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    progress_store.clear(task_id)

    _run(db, chain, analysis_id, progress_task_id=task_id)

    snapshot = progress_store.get(task_id, project_id=chain["project"].id)
    assert snapshot is not None
    assert snapshot.status == progress_store.STATUS_SUCCEEDED
    assert snapshot.completed == snapshot.total


def test_progress_failed_and_no_rows_on_error(client: TestClient, db: Session, monkeypatch):
    """执行失败 → 进度 failed，且**该批零落库**（事务原子性）。"""
    from app.common import progress as progress_store
    from app.incremental import matcher as matcher_mod

    chain, analysis_id = _match_analysis(client, db)
    _baseline_function(db, chain)
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    progress_store.clear(task_id)

    def _boom(**_kwargs):
        raise RuntimeError("模型服务挂了")

    monkeypatch.setattr(matcher_mod, "run_match", _boom)

    with pytest.raises(RuntimeError):
        _run(db, chain, analysis_id, progress_task_id=task_id)

    snapshot = progress_store.get(task_id, project_id=chain["project"].id)
    assert snapshot is not None
    assert snapshot.status == progress_store.STATUS_FAILED
    assert snapshot.error_code == "LLM_CALL_FAILED"

    count = db.scalar(
        select(func.count())
        .select_from(IncrementalMatchResult)
        .where(IncrementalMatchResult.analysis_id == analysis_id)
    )
    assert count == 0


def test_execute_match_run_requires_roots(client: TestClient, db: Session):
    """没有分析根 → 400 `MATCH_INPUT_EMPTY`。"""
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    chain, analysis_id = _match_analysis(client, db)
    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    analysis.root_chapter_ids = []

    with pytest.raises(Exception) as excinfo:
        inc_service.execute_match_run(
            db, analysis=analysis, provider=MockProvider()
        )

    assert "MATCH_INPUT_EMPTY" in str(getattr(excinfo.value, "code", ""))


# ---------------------------------------------------------------- 请求内校验


def test_prepare_scope_run_updates_roots(client: TestClient, db: Session):
    """`chapter_ids` 给了 → 改写分析根（重跑换范围）。"""
    from app.incremental import service as inc_service

    chain, analysis_id = _match_analysis(client, db)
    only = [chain["chapters"][0].id]
    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )

    inc_service.prepare_scope_run(
        db,
        project_id=chain["project"].id,
        actor=chain["admin"],
        analysis_id=analysis_id,
        chapter_ids=only,
    )

    assert analysis.root_chapter_ids == only


def test_prepare_scope_run_rejects_baseline_mismatch(client: TestClient, db: Session):
    """请求的基线快照与分析记录不一致 → 400。"""
    from app.incremental import service as inc_service

    chain, analysis_id = _match_analysis(client, db)
    other = H.make_revision(db, chain["project"], status="approved", version_no=9)
    db.flush()

    with pytest.raises(Exception) as excinfo:
        inc_service.prepare_scope_run(
            db,
            project_id=chain["project"].id,
            actor=chain["admin"],
            analysis_id=analysis_id,
            baseline_revision_id=other.id,
        )

    assert "BASELINE_REVISION_REQUIRED" in str(getattr(excinfo.value, "code", ""))


def test_scope_run_async_runs_to_completion(client: TestClient, db: Session, monkeypatch):
    """后台线程跑通：进度到终态、结果落库、线程正常结束。

    **测试里把 `session_scope` 换成夹具会话**：线程默认会开独立连接做**真提交**，
    而夹具数据挂在未提交的外层事务上——另一个连接看不到它，还会把数据留进库里
    （既有教训：跨连接残留会让全量回归出现无业务原因的断言失败）。
    这里替换成「复用夹具会话」，测的是**编排与进度接线**；
    「独立连接」由 `session_scope` 本身的既有实现保证（基线推导同款）。
    """
    from contextlib import contextmanager

    from app.common import progress as progress_store
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    chain, analysis_id = _match_analysis(client, db)
    _baseline_function(db, chain)
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    progress_store.clear(task_id)

    @contextmanager
    def _same_session():
        yield db

    monkeypatch.setattr(inc_service, "session_scope", _same_session)

    thread = inc_service.run_scope_match_async(
        project_id=chain["project"].id,
        analysis_id=analysis_id,
        provider=MockProvider(),
        progress_task_id=task_id,
    )
    thread.join(timeout=30)

    assert not thread.is_alive()
    snapshot = progress_store.get(task_id, project_id=chain["project"].id)
    assert snapshot is not None
    assert snapshot.status == progress_store.STATUS_SUCCEEDED
    assert snapshot.completed == snapshot.total

    count = db.scalar(
        select(func.count())
        .select_from(IncrementalMatchResult)
        .where(IncrementalMatchResult.analysis_id == analysis_id)
    )
    assert count > 0
    progress_store.clear(task_id)

# ---------------------------------------------------------------- T237 固化通道①


def _apply_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/apply"
    )


def _analysis_with_matched(
    client: TestClient,
    db: Session,
    *,
    match: str = "modify",
    two_entities: bool = False,
):
    """建一条分析并跑出**已命中**的结果（默认一条实体）。"""
    chapter_text = (
        "账号密码登录。\n短信验证码登录。" if two_entities else "账号密码登录。"
    )
    chain = H.build_chain(db, chapters=[("1 登录", chapter_text)])
    fn1 = _baseline_function(db, chain, name="账号密码登录")
    fn2 = _baseline_function(db, chain, name="短信验证码登录") if two_entities else None
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body(chain), headers=headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["analysis_id"]

    payloads = []
    for function in [fn1, fn2]:
        if function is None:
            continue
        payloads.append(
            json.dumps(
                {
                    "match": match,
                    "matched_target_type": "function",
                    "matched_target_id": function.id,
                    "impact_level": "low",
                    "confidence": 0.9,
                    "reasons": ["同一功能"],
                }
            )
        )
    _run(db, chain, analysis_id, queue=payloads)
    return chain, analysis_id, fn1, fn2


def _apply(client: TestClient, chain, analysis_id, items, headers=None):
    return client.post(
        _apply_url(chain, analysis_id),
        json={"items": items},
        headers=headers or H.login(client, chain["admin"]),
    )


def _label_rows(db: Session, function_id: int):
    from app.models.baseline import BaselineLabel
    from app.models.incremental import IncrementalLabel

    labels = db.scalars(
        select(BaselineLabel).where(BaselineLabel.target_id == function_id)
    ).all()
    mappings = db.scalars(
        select(IncrementalLabel).where(IncrementalLabel.target_id == function_id)
    ).all()
    return labels, mappings


def test_ac_388_apply_changed_writes_label_and_mapping(client: TestClient, db: Session):
    """勾选 `changed` 行 → 标签 + 映射**两者都在**（缺映射就是游离标签）。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
    )

    assert response.status_code == 200, response.text
    assert response.json()["reviewed_count"] == 1
    assert response.json()["skipped_missing"] == 0

    labels, mappings = _label_rows(db, fn1.id)
    assert [row.label_type for row in labels] == ["changed"]
    assert len(mappings) == len(labels) == 1
    assert mappings[0].baseline_label_id == labels[0].id


def test_ac_389_apply_affected_writes_label(client: TestClient, db: Session):
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db, match="depend")

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    assert response.status_code == 200, response.text
    labels, _mappings = _label_rows(db, fn1.id)
    assert [row.label_type for row in labels] == ["affected"]


def test_ac_390_duplicate_apply_returns_409(client: TestClient, db: Session):
    """重复固化 → 409 `DUPLICATE_LABEL`，且不会多写一条标签。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)
    items = [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}]

    first = _apply(client, chain, analysis_id, items)
    assert first.status_code == 200, first.text
    second = _apply(client, chain, analysis_id, items)

    assert second.status_code == 409
    assert second.json()["code"] == "DUPLICATE_LABEL"
    labels, _mappings = _label_rows(db, fn1.id)
    assert len(labels) == 1


def test_ac_390_batch_is_atomic_on_duplicate(client: TestClient, db: Session):
    """一条撞重复 → 本批**整批回滚**（模拟请求边界回滚）。

    真实链路里异常浮出后 `get_db` 关闭会话、事务丢弃；这里显式
    `db.rollback()` 模拟同一边界（夹具事务不会自动回滚已 flush 的行）。
    """
    from app.incremental import service as inc_service
    from app.models.baseline import BaselineLabel
    from app.models.incremental import IncrementalLabel
    from app.common.errors import DuplicateLabel

    chain, analysis_id, fn1, fn2 = _analysis_with_matched(
        client, db, two_entities=True
    )
    # 先成功写 fn1
    ok = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
    )
    assert ok.status_code == 200, ok.text

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    with pytest.raises(DuplicateLabel):
        inc_service.apply_match_results(
            db,
            project_id=chain["project"].id,
            analysis=analysis,
            actor=chain["admin"],
            items=[
                {"target_type": "function", "target_id": fn1.id, "label_type": "changed"},
                {"target_type": "function", "target_id": fn2.id, "label_type": "changed"},
            ],
        )
    db.rollback()

    # fn2 的标签与映射都必须没留下（整批回滚）
    assert (
        db.scalar(
            select(func.count())
            .select_from(BaselineLabel)
            .where(BaselineLabel.target_id == fn2.id)
        )
        == 0
    )
    assert (
        db.scalar(
            select(func.count())
            .select_from(IncrementalLabel)
            .where(IncrementalLabel.target_id == fn2.id)
        )
        == 0
    )


def test_apply_rejects_new_label_type(client: TestClient, db: Session):
    """`label_type='new'` → 400（新增类走草稿采纳，不走这条通道）。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "new"}],
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_IMPACT_REVIEW"


def test_apply_rejects_target_not_in_results(client: TestClient, db: Session):
    """目标不在本次结果 → 400（不能借这个端点给任意目标打标签）。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)
    other = _baseline_function(db, chain, name="别的功能")

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": other.id, "label_type": "changed"}],
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_IMPACT_REVIEW"


def test_apply_rejects_category_mismatch(client: TestClient, db: Session):
    """匹配类别是 changed，却提交 affected → 400。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_IMPACT_REVIEW"


def test_apply_rejects_empty_items(client: TestClient, db: Session):
    chain, analysis_id, _fn1, _fn2 = _analysis_with_matched(client, db)

    response = _apply(client, chain, analysis_id, [])

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_IMPACT_REVIEW"


def test_apply_skips_archived_target(client: TestClient, db: Session):
    """目标已归档 → 计入 `skipped_missing`，**不报错**。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)
    fn1.status = "archived"
    db.flush()

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
    )

    assert response.status_code == 200, response.text
    assert response.json()["reviewed_count"] == 0
    assert response.json()["skipped_missing"] == 1


def test_apply_allowed_for_member(client: TestClient, db: Session):
    """普通成员可固化（与建记录「限管理员」不同）。"""
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
        headers=H.login(client, member),
    )

    assert response.status_code == 200, response.text


def test_apply_rejects_guest(client: TestClient, db: Session):
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
        headers=H.login(client, guest),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"


def test_apply_rejects_non_member(client: TestClient, db: Session):
    chain, analysis_id, fn1, _fn2 = _analysis_with_matched(client, db)
    outsider = H.make_user(db)

    response = _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"

# ---------------------------------------------------------------- T238 固化通道②（复用既有采纳端点）


def _draft_from_match(client: TestClient, db: Session):
    """跑出一批**新增类**结果，返回 (chain, analysis_id, 第一条 pending 草稿)。

    **零新增后端**：草稿由 `execute_match_run` 同事务落库（T237），
    这里只是把已有链路串起来。
    """
    from app.models.baseline_new_drafts import BaselineNewDraft

    chain = H.build_chain(db, chapters=[("1 登录", "扫码登录。")])
    _baseline_function(db, chain)
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body(chain), headers=headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["analysis_id"]
    _run(db, chain, analysis_id)

    draft = db.scalar(
        select(BaselineNewDraft).where(
            BaselineNewDraft.analysis_id == analysis_id,
            BaselineNewDraft.status == "pending",
        )
    )
    assert draft is not None, "匹配应产出 pending 草稿"
    return chain, analysis_id, draft


def _adopt_url(chain: dict, draft_id: int) -> str:
    return f"{H.BASE.format(project_id=chain['project'].id)}/new-drafts/{draft_id}/adopt"


def test_ac_391_adopt_creates_entity_with_new_label(client: TestClient, db: Session):
    """采纳 → 新建功能（`source_method='incremental_new'`）+ `new` 标签 + 草稿 adopted。"""
    from app.models.baseline import BaselineFunction, BaselineLabel

    chain, _analysis_id, draft = _draft_from_match(client, db)
    module_id = chain["structure"]["module"].id

    response = client.post(
        _adopt_url(chain, draft.id),
        json={"parent_id": module_id},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "adopted"
    assert payload["adopted_entity_type"] == "function"

    created = db.get(BaselineFunction, payload["adopted_entity_id"])
    assert created is not None
    assert created.name == draft.name
    # 04 期预留但一直无写入方的取值：本通道正好填上
    assert created.source_method == "incremental_new"

    labels = db.scalars(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == created.id,
            BaselineLabel.label_type == "new",
        )
    ).all()
    assert len(labels) == 1

    fresh = db.get(type(draft), draft.id)
    assert fresh.status == "adopted"
    assert fresh.adopted_entity_id == created.id


def test_ac_392_adopt_without_parent_is_rejected(client: TestClient, db: Session):
    """缺父级 → 400 `ADOPT_TARGET_INVALID`；**不建实体**、草稿仍 pending。"""
    from app.models.baseline import BaselineFunction

    chain, _analysis_id, draft = _draft_from_match(client, db)
    before = db.scalar(select(func.count()).select_from(BaselineFunction))

    response = client.post(
        _adopt_url(chain, draft.id),
        json={},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 400
    assert response.json()["code"] == "ADOPT_TARGET_INVALID"
    after = db.scalar(select(func.count()).select_from(BaselineFunction))
    assert after == before
    fresh = db.get(type(draft), draft.id)
    assert fresh.status == "pending"


def test_draft_list_reuses_existing_endpoint(client: TestClient, db: Session):
    """Tab ② 的列表**复用既有端点** `GET /analyses/{id}/new-drafts?status=pending`。"""
    chain, analysis_id, draft = _draft_from_match(client, db)

    response = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/new-drafts",
        params={"status": "pending"},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    ids = [item["id"] for item in response.json()["items"]]
    assert draft.id in ids


def test_ac_393_apply_and_adopt_are_independent_endpoints():
    """两个固化通道是**两个独立端点**（路径不同、语义不同，绝不合并）。"""
    from app.main import app

    paths = set(app.openapi()["paths"])
    apply_path = "/api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/apply"
    adopt_path = "/api/projects/{project_id}/incremental/new-drafts/{draft_id}/adopt"

    assert apply_path in paths
    assert adopt_path in paths
    assert apply_path != adopt_path


def test_adopt_rejects_guest(client: TestClient, db: Session):
    """访客 403 `GUEST_NOT_ALLOWED`（采纳也是写操作，复用既有拦截口径）。"""
    chain, _analysis_id, draft = _draft_from_match(client, db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = client.post(
        _adopt_url(chain, draft.id),
        json={"parent_id": chain["structure"]["module"].id},
        headers=H.login(client, guest),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"


def test_adopt_twice_is_rejected(client: TestClient, db: Session):
    """已采纳再采纳 → 409（明确报错，不重复建实体）。

    错误码以**既有实现**为准：`NEW_DRAFT_NOT_EDITABLE`（不是
    `ADOPT_ALREADY_DECIDED`——那个码用于「复用候选已决策」的另一条路径）。
    """
    chain, _analysis_id, draft = _draft_from_match(client, db)
    headers = H.login(client, chain["admin"])
    body = {"parent_id": chain["structure"]["module"].id}

    first = client.post(_adopt_url(chain, draft.id), json=body, headers=headers)
    assert first.status_code == 200, first.text
    second = client.post(_adopt_url(chain, draft.id), json=body, headers=headers)

    assert second.status_code == 409
    assert second.json()["code"] == "NEW_DRAFT_NOT_EDITABLE"
