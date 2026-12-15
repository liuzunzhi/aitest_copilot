"""已分析章节端点（15.5 期 T251 · AC-416 / AC-417、AC-431）。

| 断言 | 要点 |
|---|---|
| AC-416 | 同章 2 个成功批次 → `chapter_id` 在列表里、`batch_count=2`、`last_analyzed_at` 取**较晚**的那个 |
| AC-417 | 只出现在 `failed` 批次里的章**不返回**（口径 B · D3=B） |
| AC-431 | 访客 → 403 `GUEST_NOT_ALLOWED`；非成员 → 403 `NOT_PROJECT_MEMBER`（先判成员、再判访客） |
| 参数可选 | 不传 `document_version_id` → 200（不报错）；传了本项目的 → 按该版本过滤 |
| 信封 | `{items, total, page, page_size}`（`page=1`、`page_size=len(items)`） |
| 空态 | 无批次 → 200 + 空 items + `total=0` |

**口径 B 为什么排除失败批次**：失败批次的**结果行是 0 行**（整批回滚）——
标「已分析」却拿不出任何结果，只会让用户以为数据丢了。
"""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.incremental import IncrementalAnalysis
from tests.incremental import helpers as H
from tests.incremental.test_match_api import _body, _chain, _url

CHAPTERS = [
    ("1 登录", "账号密码登录。"),
    ("2 支付", "支付回调处理。"),
]


def _chapters_url(chain: dict) -> str:
    return (
        H.BASE.format(project_id=chain["project"].id) + "/match-analyzed-chapters"
    )


def _make_batch(
    client: TestClient,
    db: Session,
    chain: dict,
    *,
    chapter_ids: list[int] | None = None,
    status: str = "succeeded",
) -> IncrementalAnalysis:
    """建一条批次并**直接置终态**。

    **为什么直接置终态**：D6 状态机下「建记录」只是 `pending`，
    只有真跑过 `scope-run` 才会变 `succeeded` / `failed`。
    端点只认 `succeeded`，所以这里必须把状态摆到位。
    """
    headers = H.login(client, chain["admin"])
    payload = _body(chain, chapter_ids)
    response = client.post(_url(chain), json=payload, headers=headers)
    assert response.status_code == 201, response.text
    analysis = db.get(IncrementalAnalysis, response.json()["analysis_id"])
    assert analysis is not None
    analysis.status = status
    analysis.finished_at = datetime(2026, 12, 14, 10, 13, 43)
    db.flush()
    return analysis


# ---------------------------------------------------------------- AC-416 计数与时间


def test_ac_416_analyzed_chapters_counts_succeeded_batches(
    client: TestClient, db: Session
):
    """AC-416：同章 2 个成功批次 → `batch_count=2`、`last_analyzed_at` 取较晚。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    chapter_id = chain["chapters"][0].id

    first = _make_batch(client, db, chain, chapter_ids=[chapter_id])
    # **第二个批次的 `created_at` 晚于第一个**（`last_analyzed_at` 取较晚）。
    second = _make_batch(client, db, chain, chapter_ids=[chapter_id])

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    # **信封**（spec §5 通用口径）
    assert set(payload) == {"items", "total", "page", "page_size"}, payload
    assert payload["total"] == 1, payload
    assert payload["page"] == 1
    assert payload["page_size"] == len(payload["items"]) == 1

    item = payload["items"][0]
    assert item["chapter_id"] == chapter_id, item
    assert item["batch_count"] == 2, item
    # **`last_analyzed_at` = 较晚批次的时间**
    assert item["last_analyzed_at"] == second.created_at.isoformat(), (
        f"last_analyzed_at 应取较晚批次（{second.id}），实测 {item['last_analyzed_at']}"
    )
    assert item["last_analyzed_at"] != first.created_at.isoformat(), (
        "last_analyzed_at 不该取较早批次的时间"
    )
    print(
        f"[断言] AC-416：chapter_id={chapter_id} · batch_count=2 · "
        f"last_analyzed_at={item['last_analyzed_at']}（较晚批次 {second.id}）"
    )


def test_ac_416_analyzed_chapters_lists_each_chapter_once(
    client: TestClient, db: Session
):
    """多个章节 → 每章**一条**（不按批次重复列）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    chapter_ids = [chapter.id for chapter in chain["chapters"]]

    _make_batch(client, db, chain, chapter_ids=chapter_ids)

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    listed = [item["chapter_id"] for item in payload["items"]]
    assert listed == chapter_ids, f"应按 chapter_id 升序列出，实测 {listed}"
    assert payload["total"] == len(chapter_ids), payload
    assert all(item["batch_count"] == 1 for item in payload["items"]), payload
    print(f"[断言] AC-416：{len(chapter_ids)} 个章节各一条 · 升序 {listed}")


# ---------------------------------------------------------------- AC-417 口径 B


def test_ac_417_failed_batch_chapters_are_excluded(
    client: TestClient, db: Session
):
    """AC-417：只出现在 `failed` 批次里的章**不返回**（口径 B）。

    **这是 D3=B 的核心**：失败批次的**结果行是 0 行**（整批回滚）——
    标「已分析」却拿不出结果，用户只会以为数据丢了。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    failed_chapter = chain["chapters"][0].id
    ok_chapter = chain["chapters"][1].id

    _make_batch(client, db, chain, chapter_ids=[failed_chapter], status="failed")
    _make_batch(client, db, chain, chapter_ids=[ok_chapter], status="succeeded")

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    listed = [item["chapter_id"] for item in payload["items"]]
    assert failed_chapter not in listed, (
        f"失败批次的章节不该返回，实测 {listed}"
    )
    assert listed == [ok_chapter], f"只该返回成功批次的章节，实测 {listed}"
    print(f"[断言] AC-417：failed 批次的章 {failed_chapter} 已排除 · 只返回 {listed}")


def test_ac_417_pending_and_running_batches_are_excluded(
    client: TestClient, db: Session
):
    """**未跑批次**（`pending` / `running`）也不计入。

    **口径 B 是「只认 succeeded」**——不是「排除 failed」而已。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    chapter_id = chain["chapters"][0].id

    _make_batch(client, db, chain, chapter_ids=[chapter_id], status="pending")
    _make_batch(client, db, chain, chapter_ids=[chapter_id], status="running")

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["items"] == [], payload
    assert payload["total"] == 0, payload
    print("[断言] AC-417：pending / running 批次均不计入")


def test_ac_417_legacy_template_batches_are_excluded(
    client: TestClient, db: Session
):
    """**旧链路**的分析记录（第一遍模板）不计入。

    它们不是「精准比对」的批次——把它们的分析根算进来，
    左树会标出一堆「已分析」但点进去根本没有结果。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    chapter_id = chain["chapters"][0].id

    legacy_template = H.seed_template(db)
    legacy = IncrementalAnalysis(
        project_id=chain["project"].id,
        template_id=legacy_template.id,
        template_version=legacy_template.version_no,
        baseline_revision_id=chain["revision"].id,
        document_id=chain["document"].id,
        document_version_id=chain["version"].id,
        status="succeeded",
        root_chapter_ids=[chapter_id],
        created_by=chain["admin"].id,
    )
    db.add(legacy)
    db.flush()

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["items"] == [], payload
    assert payload["total"] == 0, payload
    print("[断言] AC-417：旧链路（第一遍模板）批次不计入")


# ---------------------------------------------------------------- 参数可选


def test_analyzed_chapters_without_params_returns_all(
    client: TestClient, db: Session
):
    """**不传 `document_version_id`** → 正常返回（**404 不出现**）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    _make_batch(client, db, chain, chapter_ids=[chain["chapters"][0].id])

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    print("[断言] 不传参数 → 200 + 1 条")


def test_analyzed_chapters_filters_by_version(client: TestClient, db: Session):
    """传了**本项目**的 `document_version_id` → 按该版本过滤（换维度 → 空列表）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    _make_batch(client, db, chain, chapter_ids=[chain["chapters"][0].id])

    other_version = H.add_version(
        db, chain["document"], chain["admin"], chapters=CHAPTERS
    )
    db.flush()

    response = client.get(
        _chapters_url(chain),
        params={"document_version_id": other_version.id},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 0, "换个版本就该过滤掉"
    assert payload["items"] == []
    print("[断言] 按 document_version_id 过滤生效（换维度 → 空列表而非 404）")


def test_analyzed_chapters_rejects_cross_project_version(
    client: TestClient, db: Session
):
    """另一项目的 `document_version_id` → 404 `DOCUMENT_NOT_FOUND`。"""
    chain = _chain(db)
    other_chain = H.build_chain(db, chapters=CHAPTERS)

    response = client.get(
        _chapters_url(chain),
        params={"document_version_id": other_chain["version"].id},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "DOCUMENT_NOT_FOUND"
    print("[断言] 跨项目 document_version_id → 404 DOCUMENT_NOT_FOUND")


# ---------------------------------------------------------------- AC-431 访客


def test_ac_431_analyzed_chapters_rejects_guest(client: TestClient, db: Session):
    """AC-431：访客 → 403 `GUEST_NOT_ALLOWED`。"""
    chain = _chain(db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = client.get(_chapters_url(chain), headers=H.login(client, guest))

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"
    print("[断言] AC-431：访客 → 403 GUEST_NOT_ALLOWED")


def test_ac_431_analyzed_chapters_non_member_gets_member_error(
    client: TestClient, db: Session
):
    """**非成员**收到 `NOT_PROJECT_MEMBER`（不是访客码）。

    **顺序铁律**：先判成员、再判访客。反了会让非成员收到
    `GUEST_NOT_ALLOWED`，泄露「这项目有访客角色」。
    """
    chain = _chain(db)
    outsider = H.make_user(db)

    response = client.get(_chapters_url(chain), headers=H.login(client, outsider))

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"
    print("[断言] 非成员 → 403 NOT_PROJECT_MEMBER（先判成员、再判访客）")


# ---------------------------------------------------------------- 空态


def test_analyzed_chapters_empty_when_no_batches(
    client: TestClient, db: Session
):
    """没有任何批次 → 200 + 空 items + `total=0`（**不是 404**）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.get(_chapters_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["items"] == []
    assert payload["total"] == 0
    assert payload["page"] == 1
    assert payload["page_size"] == 0
    print("[断言] 空态：200 + items=[] + total=0")
