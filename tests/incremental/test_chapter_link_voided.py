"""引用边软作废与活跃集判重（14 期 T213 / AC-339 / AC-340）。

**这两条 AC 的核心是「行不删」**：

- **AC-339**：作废一条边后，**数据库里那行仍在**，只是 `status='voided'`；
  消费侧一律只读 `status='approved'`，所以它自动退出活跃图。
- **AC-340**：判重只看**活跃集**（`status != 'voided'`）——
  所以「作废一条 → 重新加一条同样的」必须成功，否则用户永远加不回这条边。

**为什么这两条要一起测**：只测「行还在」会漏掉「作废后加不回来」；
只测「能加回来」会漏掉「行被物理删了」。必须同时断言。
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chapter_link import DocumentChapterLink
from app.models.system import AuditLog
from tests.incremental import helpers

LINKS = (
    "/api/projects/{project_id}/documents/{document_id}"
    "/versions/{version_id}/links"
)

CHAPTERS = [
    ("1 概述", "总体说明，详见第 2 章。"),
    ("2 登录", "账号密码登录。"),
    ("2.1 登录流程", "输入账号密码后跳转首页。"),
]


def _chain(db: Session, *, role: str = "project_admin", project_status: str = "active"):
    admin = helpers.make_user(db)
    project = helpers.make_project(db, status=project_status)
    helpers.add_member(db, project, admin, role)
    document, version, rows = helpers.make_document_version(
        db, project, admin, chapters=CHAPTERS
    )
    return admin, project, document, version, rows


def _url(project, document, version) -> str:
    return LINKS.format(
        project_id=project.id, document_id=document.id, version_id=version.id
    )


def _rows(db: Session, version) -> list[DocumentChapterLink]:
    return list(
        db.scalars(
            select(DocumentChapterLink)
            .where(DocumentChapterLink.version_id == version.id)
            .order_by(DocumentChapterLink.id)
        ).all()
    )


def _active_rows(db: Session, version) -> list[DocumentChapterLink]:
    """活跃集：`status != 'voided'`（消费侧看到的集合）。"""
    return [row for row in _rows(db, version) if row.status != "voided"]


def _create_manual(client: TestClient, headers, url, rows) -> dict:
    """建一条人工补的边，返回响应体。"""
    created = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "link_type": "mentions_entity",
            "entity": "退款审核",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    return created.json()


# ------------------------------------------------------------ AC-339 软作废


def test_ac_339_void_keeps_the_row(client: TestClient, db: Session):
    """作废后**行仍在表里**，只是状态变成 `voided`。

    这是与旧实现（物理删行）的根本区别——行是「这条边曾经存在过」的痕迹。
    """
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    response = client.delete(f"{url}/{link_id}", headers=headers)

    assert response.status_code == 204, response.text
    # **行还在**
    all_rows = _rows(db, version)
    assert len(all_rows) == 1
    assert all_rows[0].id == link_id
    assert all_rows[0].status == "voided"


def test_ac_339_void_records_who_and_when(client: TestClient, db: Session):
    """作废写留痕：作废人、作废时间非空。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    client.delete(f"{url}/{link_id}", headers=headers)

    link = _rows(db, version)[0]
    assert link.voided_by == admin.id
    assert link.voided_at is not None


def test_ac_339_void_reason_is_optional_but_stored(client: TestClient, db: Session):
    """作废原因可传可不传；传了就存下来（供后人复盘）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    response = client.delete(
        f"{url}/{link_id}", params={"reason": "这两个章节其实没关系"}, headers=headers
    )

    assert response.status_code == 204, response.text
    assert _rows(db, version)[0].void_reason == "这两个章节其实没关系"


def test_ac_339_voided_row_leaves_active_set(client: TestClient, db: Session):
    """作废行**退出活跃集**——消费侧只读 `approved`，无需改任何消费代码。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    assert len(_active_rows(db, version)) == 1

    client.delete(f"{url}/{link_id}", headers=headers)

    assert len(_rows(db, version)) == 1  # 行还在
    assert _active_rows(db, version) == []  # 但不在活跃集里


def test_ac_339_void_twice_returns_409(client: TestClient, db: Session):
    """对已作废的边再次作废 → 409 `CHAPTER_LINK_ALREADY_VOIDED`。

    **不给 200 的理由**：用户点了「删除」却什么都没发生，是困惑的来源。
    明确告诉调用方「它已经是 voided 了」比假装成功更有用。
    """
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    assert client.delete(f"{url}/{link_id}", headers=headers).status_code == 204
    second = client.delete(f"{url}/{link_id}", headers=headers)

    assert second.status_code == 409, second.text
    assert second.json()["code"] == "CHAPTER_LINK_ALREADY_VOIDED"


def test_ac_339_void_writes_audit(client: TestClient, db: Session):
    """作废写审计（沿用旧的 action 名，既有审计口径零变化）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    client.delete(f"{url}/{link_id}", headers=headers)

    logs = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.action == "document.chapter_link.delete",
                AuditLog.target_id == str(link_id),
            )
        ).all()
    )
    assert len(logs) == 1
    assert logs[0].before_data["status"] == "approved"
    assert logs[0].after_data["status"] == "voided"


def test_ac_339_void_unknown_link_returns_404(client: TestClient, db: Session):
    """作废不存在的边 → 404 `CHAPTER_LINK_NOT_FOUND`（既有错误码不变）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)

    response = client.delete(f"{url}/999999", headers=headers)

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "CHAPTER_LINK_NOT_FOUND"


def test_ac_339_void_requires_admin(client: TestClient, db: Session):
    """普通成员不能作废（项目管理员权限，红线不变）。"""
    admin, project, document, version, rows = _chain(db)
    member = helpers.make_user(db)
    helpers.add_member(db, project, member, "member")
    headers = helpers.login(client, admin)
    member_headers = helpers.login(client, member)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]

    response = client.delete(f"{url}/{link_id}", headers=member_headers)

    assert response.status_code == 403, response.text
    # 行没被动过
    assert _rows(db, version)[0].status == "approved"


def test_ac_339_void_in_archived_project_returns_409(client: TestClient, db: Session):
    """项目已归档 → 409（既有行为不变）。

    注意：归档项目里**连补边都不允许**（`create_link` 走同一个
    `ensure_writable_admin`），所以这里直接在库里造一条边再试着作废。
    """
    admin, project, document, version, rows = _chain(db, project_status="archived")
    headers = helpers.login(client, admin)
    url = _url(project, document, version)

    link = DocumentChapterLink(
        version_id=version.id,
        from_chapter_id=rows[0].id,
        to_chapter_id=rows[1].id,
        link_type="references",
        entity=None,
        confidence=None,
        source="manual",
        status="approved",
        created_by=admin.id,
    )
    db.add(link)
    db.flush()

    response = client.delete(f"{url}/{link.id}", headers=headers)

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_ac_339_void_list_shows_voided_rows(client: TestClient, db: Session):
    """列表默认**含作废行**（历史痕迹要能看见），并带上留痕字段。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]
    client.delete(f"{url}/{link_id}", headers=headers)

    response = client.get(url, headers=headers)

    assert response.status_code == 200, response.text
    items = response.json()
    assert len(items) == 1
    assert items[0]["status"] == "voided"
    assert items[0]["voided_by"] == admin.id
    assert items[0]["voided_at"] is not None


def test_ac_339_list_can_filter_by_status(client: TestClient, db: Session):
    """列表支持 `status` 筛选（14 期新增）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]
    client.delete(f"{url}/{link_id}", headers=headers)

    only_active = client.get(url, params={"status": "approved"}, headers=headers)
    only_voided = client.get(url, params={"status": "voided"}, headers=headers)

    assert only_active.json() == []
    assert len(only_voided.json()) == 1


# ------------------------------------------------------------ AC-340 活跃集判重


def test_ac_340_duplicate_active_link_returns_409(client: TestClient, db: Session):
    """活跃集里已有同一条边 → 409 `DUPLICATE_CHAPTER_LINK`。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    _create_manual(client, headers, url, rows)

    second = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "link_type": "mentions_entity",
            "entity": "退款审核",
        },
        headers=headers,
    )

    assert second.status_code == 409, second.text
    assert second.json()["code"] == "DUPLICATE_CHAPTER_LINK"


def test_ac_340_can_recreate_after_void(client: TestClient, db: Session):
    """**作废后能重新加回同一条**——这是软作废的核心价值。

    旧实现（物理删）天然能做到；新实现必须**显式排除 voided 行**才做得到。
    漏了这一条，用户作废一条边后就永远加不回来了。
    """
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link_id = _create_manual(client, headers, url, rows)["id"]
    assert client.delete(f"{url}/{link_id}", headers=headers).status_code == 204

    recreated = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "link_type": "mentions_entity",
            "entity": "退款审核",
        },
        headers=headers,
    )

    assert recreated.status_code == 201, recreated.text
    # 新行是 approved，旧行仍是 voided —— **两条都在表里**
    rows_now = _rows(db, version)
    assert len(rows_now) == 2
    assert sorted(row.status for row in rows_now) == ["approved", "voided"]


def test_ac_340_duplicate_check_ignores_source(client: TestClient, db: Session):
    """判重维度**不含 `source`** —— 与旧唯一键一致。

    同源同类型同目标，**不管来源是什么**都算重复。
    若判重时带上 `source`，就等于放宽了既有约束（规则边与人工边可共存）。
    """
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    # 规则抽边（source='rule'）
    assert client.post(f"{url}/extract", headers=headers).status_code == 200

    # 再人工补一条完全相同的目标（source='manual'）
    response = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "to_chapter_id": rows[1].id,
            "link_type": "references",
            "entity": None,
        },
        headers=headers,
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "DUPLICATE_CHAPTER_LINK"


def test_ac_340_different_target_is_not_duplicate(client: TestClient, db: Session):
    """目标不同不算重复（判重只看「源 + 类型 + 目标」三元组）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    _create_manual(client, headers, url, rows)

    other = client.post(
        url,
        json={
            "from_chapter_id": rows[1].id,
            "link_type": "mentions_entity",
            "entity": "退款审核",
        },
        headers=headers,
    )

    assert other.status_code == 201, other.text


def test_ac_340_different_type_is_not_duplicate(client: TestClient, db: Session):
    """类型不同不算重复。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    _create_manual(client, headers, url, rows)

    other = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "link_type": "references",
            "to_chapter_id": rows[1].id,
        },
        headers=headers,
    )

    assert other.status_code == 201, other.text
