"""新链路建记录端点（15 期 T235 · AC-387 + 校验顺序）。

| 断言 | 要点 |
|---|---|
| 建记录**不产生任何结论** | `status='succeeded'` 且没跑第一遍 → `incremental_conclusions` 零行 |
| `root_chapter_ids` 存下分析根 | 按用户勾选顺序 |
| 图快照已绑定 | `target_graph_snapshot_id` 非空（上游 / 下游扩散靠它可复现） |
| 校验顺序 | 项目 404 → 归档 409 → 角色 403 → 章节 404 → 空章节 400 → 基线快照 400 |
| 权限 | 管理员可用；普通成员 / 访客 403；非成员 403 |

**校验顺序必须逐条钉住**：顺序错了用户会收到**指不到真因**的错误码
（比如项目已归档却先报「你不是管理员」）。
"""

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalConclusion,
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
    assert payload["status"] == "succeeded"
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
    assert analysis.status == "succeeded"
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
