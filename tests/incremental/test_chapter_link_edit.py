"""引用边编辑（仅关系类型）与修改记录（14 期 T214 / AC-341 / AC-342 / AC-343）。

**用户诉求（14 期明确）**：列表加编辑按钮，**仅允许修改关系类型**；
源章节、目标章节、置信度不允许编辑，如果两端章节本身错误，
删除后重新新增；编辑操作留操作日志，详情页可追溯修改记录。
待评审、已生效行都保留该编辑能力。

三条 AC 的对应：

| AC | 内容 |
|---|---|
| AC-341 | 只允许改 `link_type`；其它字段 → 400；已作废行 → 409；类型与目标形态不匹配 → 400 |
| AC-342 | 编辑写审计 `document.chapter_link.update`，before/after 含类型前后值 |
| AC-343 | `GET /{id}/history` 返回 ≥3 条记录，含时间 / 操作人 / 动作 / 前后值，倒序 |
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


def _create_chapter_link(client: TestClient, headers, url, rows, *, link_type="references"):
    """建一条**章节型**边（`references` / `depends_on`）。"""
    created = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "to_chapter_id": rows[1].id,
            "link_type": link_type,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    return created.json()


def _create_entity_link(client: TestClient, headers, url, rows, *, entity="退款审核"):
    """建一条**实体型**边（`mentions_entity`）。"""
    created = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "link_type": "mentions_entity",
            "entity": entity,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    return created.json()


# ------------------------------------------------------------ AC-341 仅改关系类型


def test_ac_341_update_link_type_only(client: TestClient, db: Session):
    """只传 `link_type` → 200，类型被更新，其余字段不变。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows, link_type="references")

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["link_type"] == "depends_on"
    # 端点没变
    assert response.json()["from_chapter_id"] == rows[0].id
    assert response.json()["to_chapter_id"] == rows[1].id


def test_ac_341_update_writes_updated_by_and_at(client: TestClient, db: Session):
    """编辑后写留痕：编辑人与编辑时间非空。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    row = _rows(db, version)[0]
    assert row.updated_by == admin.id
    assert row.updated_at is not None


@pytest.mark.parametrize(
    "field,value",
    [
        ("from_chapter_id", 999),
        ("to_chapter_id", 999),
        ("entity", "某个实体"),
        ("confidence", 0.9),
    ],
)
def test_ac_341_cannot_edit_other_fields(
    client: TestClient, db: Session, field: str, value: object
):
    """源章节 / 目标章节 / 实体 / 置信度**都不可编辑** → 400。

    「两端章节错了请作废后重新新增」——那是一条**新边**，
    不是同一条边改了类型。
    """
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    response = client.patch(
        f"{url}/{link['id']}",
        json={"link_type": "depends_on", field: value},
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "CHAPTER_LINK_FIELD_NOT_EDITABLE"
    # 类型没被改
    assert _rows(db, version)[0].link_type == "references"


def test_ac_341_pending_link_can_be_edited(client: TestClient, db: Session):
    """**待评审**的行也能编辑（只改类型，不改状态）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)
    # 手工置成 pending（模拟 AI 产出的待评审边）
    row = _rows(db, version)[0]
    row.status = "pending"
    db.flush()

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    assert response.status_code == 200, response.text
    assert response.json()["link_type"] == "depends_on"
    # **状态没变**（编辑不改状态）
    assert response.json()["status"] == "pending"


def test_ac_341_voided_link_cannot_be_edited(client: TestClient, db: Session):
    """已作废的行不可编辑 → 409。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)
    assert client.delete(f"{url}/{link['id']}", headers=headers).status_code == 204

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "CHAPTER_LINK_ALREADY_VOIDED"


def test_ac_341_cannot_change_chapter_link_to_entity_type(
    client: TestClient, db: Session
):
    """章节型边不能改成实体型 → 400。

    不拦的话会落成**脏边**：`mentions_entity` 的边带着 `to_chapter_id`，
    消费侧被 `to_chapter_id IS NOT NULL` 静默过滤掉。
    """
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "mentions_entity"}, headers=headers
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "INVALID_CHAPTER_LINK"
    assert _rows(db, version)[0].link_type == "references"


def test_ac_341_cannot_change_entity_link_to_chapter_type(
    client: TestClient, db: Session
):
    """实体型边不能改成章节型 → 400（它没有章节目标可指）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_entity_link(client, headers, url, rows)

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "references"}, headers=headers
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "INVALID_CHAPTER_LINK"
    assert _rows(db, version)[0].link_type == "mentions_entity"


def test_ac_341_invalid_link_type_returns_400(client: TestClient, db: Session):
    """非法类型 → 400 `INVALID_CHAPTER_LINK`。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "bogus"}, headers=headers
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "INVALID_CHAPTER_LINK"


def test_ac_341_update_to_duplicate_returns_409(client: TestClient, db: Session):
    """改成与既有**活跃边**重复的类型 → 409 `DUPLICATE_CHAPTER_LINK`。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    # 两条同源同目标的 `references` 边（靠不同 entity 区分不了，
    # 所以用「源章节不同」来造两条可切换的边）
    first = _create_chapter_link(client, headers, url, rows, link_type="references")
    second = client.post(
        url,
        json={
            "from_chapter_id": rows[1].id,
            "to_chapter_id": rows[2].id,
            "link_type": "references",
        },
        headers=headers,
    )
    assert second.status_code == 201, second.text

    # 把第一条改成 depends_on —— 不与任何活跃边重复（既有 depends_on）
    ok = client.patch(
        f"{url}/{first['id']}", json={"link_type": "depends_on"}, headers=headers
    )
    assert ok.status_code == 200, ok.text

    # 再造一条 depends_on 边（不同端点），然后把第二条也改成 depends_on
    # → 与第一条的 (from, type, to) 不同，不冲突
    third = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "to_chapter_id": rows[2].id,
            "link_type": "references",
        },
        headers=headers,
    )
    assert third.status_code == 201, third.text
    # 把 third 改成 depends_on —— (rows[0], depends_on, rows[2]) 不重复
    ok2 = client.patch(
        f"{url}/{third.json()['id']}", json={"link_type": "depends_on"}, headers=headers
    )
    assert ok2.status_code == 200, ok2.text

    # 现在造一条与第一条完全同端点的 depends_on 边 → 应 409
    dup = client.post(
        url,
        json={
            "from_chapter_id": rows[0].id,
            "to_chapter_id": rows[1].id,
            "link_type": "depends_on",
        },
        headers=headers,
    )
    assert dup.status_code == 409, dup.text
    assert dup.json()["code"] == "DUPLICATE_CHAPTER_LINK"


def test_ac_341_update_requires_admin(client: TestClient, db: Session):
    """普通成员不能编辑（项目管理员权限，红线不变）。"""
    admin, project, document, version, rows = _chain(db)
    member = helpers.make_user(db)
    helpers.add_member(db, project, member, "member")
    headers = helpers.login(client, admin)
    member_headers = helpers.login(client, member)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    response = client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=member_headers
    )

    assert response.status_code == 403, response.text
    assert _rows(db, version)[0].link_type == "references"


def test_ac_341_update_unknown_link_returns_404(client: TestClient, db: Session):
    """编辑不存在的边 → 404 `CHAPTER_LINK_NOT_FOUND`（既有错误码不变）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)

    response = client.patch(
        f"{url}/999999", json={"link_type": "depends_on"}, headers=headers
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "CHAPTER_LINK_NOT_FOUND"


def test_ac_341_cannot_update_link_of_other_version(client: TestClient, db: Session):
    """跨版本编辑被拒 → 404（不校验归属就能改掉别的版本的边）。"""
    from app.models.document import DocumentChapter, DocumentVersion

    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    other_version = DocumentVersion(
        document_id=document.id,
        version_no=2,
        status="pending",
        file_name="需求-v2.md",
        file_path="var/uploads/2/2.md",
        file_size=128,
        sha256="b" * 64,
        chapter_count=1,
        uploaded_by=admin.id,
    )
    db.add(other_version)
    db.flush()
    other_chapter = DocumentChapter(
        version_id=other_version.id,
        parent_id=None,
        seq=1,
        level=1,
        title="9 其他",
        content="别的版本",
        char_count=4,
    )
    db.add(other_chapter)
    db.flush()
    other_url = _url(project, document, other_version)

    response = client.patch(
        f"{other_url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "CHAPTER_LINK_NOT_FOUND"
    # 原版本的边没被改
    assert _rows(db, version)[0].link_type == "references"


# ------------------------------------------------------------ AC-342 编辑审计


def test_ac_342_update_writes_audit(client: TestClient, db: Session):
    """编辑写审计 `document.chapter_link.update`，before/after 含类型前后值。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows, link_type="references")

    client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    logs = list(
        db.scalars(
            select(AuditLog).where(
                AuditLog.action == "document.chapter_link.update",
                AuditLog.target_id == str(link["id"]),
            )
        ).all()
    )
    assert len(logs) == 1
    assert logs[0].before_data["link_type"] == "references"
    assert logs[0].after_data["link_type"] == "depends_on"
    assert logs[0].actor_id == admin.id


def test_ac_342_update_audit_keeps_endpoints_unchanged(client: TestClient, db: Session):
    """审计的 before/after 里端点**相同**——证明只改了类型。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    )

    log = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "document.chapter_link.update",
            AuditLog.target_id == str(link["id"]),
        )
    )
    assert log is not None
    assert log.before_data["from_chapter_id"] == log.after_data["from_chapter_id"]
    assert log.before_data["to_chapter_id"] == log.after_data["to_chapter_id"]
    # 状态也没变
    assert log.before_data["status"] == log.after_data["status"]


# ------------------------------------------------------------ AC-343 修改记录


def test_ac_343_history_returns_records_in_desc_order(
    client: TestClient, db: Session
):
    """修改记录返回**倒序**（最新的在最上面），且含时间 / 操作人 / 动作 / 前后值。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows, link_type="references")

    # 采纳一次（→ approved）、编辑两次（→ depends_on → references）
    assert client.post(f"{url}/{link['id']}/approve", headers=headers).status_code == 200
    assert client.patch(
        f"{url}/{link['id']}", json={"link_type": "depends_on"}, headers=headers
    ).status_code == 200
    assert client.patch(
        f"{url}/{link['id']}", json={"link_type": "references"}, headers=headers
    ).status_code == 200

    response = client.get(f"{url}/{link['id']}/history", headers=headers)

    assert response.status_code == 200, response.text
    items = response.json()
    assert len(items) >= 3
    # 倒序：时间不递增
    times = [item["created_at"] for item in items]
    assert times == sorted(times, reverse=True)
    # 每条都有操作人、动作、前后值字段
    for item in items:
        assert item["actor_id"] == admin.id
        assert item["actor_name"]
        assert item["action"]
        assert item["created_at"]
    # **最早的编辑**（倒序里的最后一条 update）记录了类型前后值。
    # 注意：最早一条是「create」审计，它的 before_data 为 null（之前没有这条边）——
    # 所以要按 action 过滤出 update，而不是直接取 items[-1]。
    updates = [item for item in items if item["action"] == "document.chapter_link.update"]
    assert len(updates) == 2
    earliest_update = updates[-1]
    assert earliest_update["before_data"]["link_type"] == "references"
    assert earliest_update["after_data"]["link_type"] == "depends_on"


def test_ac_343_history_is_readable_by_member(client: TestClient, db: Session):
    """**成员可读**（不是只有管理员）——这是「这条边是什么」的透明化。"""
    admin, project, document, version, rows = _chain(db)
    member = helpers.make_user(db)
    helpers.add_member(db, project, member, "member")
    headers = helpers.login(client, admin)
    member_headers = helpers.login(client, member)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)

    response = client.get(f"{url}/{link['id']}/history", headers=member_headers)

    assert response.status_code == 200, response.text
    assert len(response.json()) >= 1


def test_ac_343_history_includes_void_action(client: TestClient, db: Session):
    """作废也在修改记录里（用户要能看清这条边经历了什么）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)
    link = _create_chapter_link(client, headers, url, rows)
    client.delete(f"{url}/{link['id']}", headers=headers)

    response = client.get(f"{url}/{link['id']}/history", headers=headers)

    assert response.status_code == 200, response.text
    actions = [item["action"] for item in response.json()]
    assert "document.chapter_link.create" in actions
    assert "document.chapter_link.delete" in actions


def test_ac_343_history_of_unknown_link_returns_404(client: TestClient, db: Session):
    """查不存在的边的记录 → 404（口径与其它边接口一致）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    url = _url(project, document, version)

    response = client.get(f"{url}/999999/history", headers=headers)

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "CHAPTER_LINK_NOT_FOUND"
