"""T199 · 【结清本轮变更】（AC-315）。

结清 = 归档本轮结论（**行不删**）+ 逻辑清除本轮回写的标签（**行不删**）
+ 审计留痕。

**三条红线**（spec §3.5 / plan §2.10）：

| 红线 | 怎么验 |
|---|---|
| 不物理删除任何结论行 | 结清后 `IncrementalConclusion` 行数**不变**，只有 `status` 变 |
| 不物理删除任何标签行 | 结清后 `BaselineLabel` 行数**不变**，只有 `status` 变 |
| 只清有 `incremental_labels` 映射的标签 | 人工来源的标签仍 `active` |

**结清限管理员**：非管理员 → 403 `NOT_PROJECT_ADMIN`；
项目已归档 → 409 `PROJECT_ARCHIVED`。
**幂等**：结清两次 → 第二次 `(0, 0)`，**200 不报错**。
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.baseline import (
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalConclusion, IncrementalLabel
from app.models.system import AuditLog
from tests.incremental import helpers as H

CHAPTERS = [("1 登录", "账号密码登录。"), ("2 支付", "支付回调处理。")]


# ------------------------------------------------------------------ 造数


def _chain(db: Session, *, project_status: str = "active") -> dict:
    chain = H.build_chain(db, chapters=CHAPTERS)
    if project_status != "active":
        chain["project"].status = project_status
        db.flush()
    return chain


def _analysis(db: Session, chain: dict):
    return H.make_analysis(db, chain, status="succeeded")


def _module(db: Session, chain: dict, name: str | None = None) -> BaselineModule:
    """一个模块。名字必须唯一——同项目同名模块有唯一键。

    `build_chain` 已经建过一个「支付模块」，这里默认用带随机后缀的名字。
    """
    module = BaselineModule(
        project_id=chain["project"].id,
        name=name or f"模块-{uuid.uuid4().hex[:6]}",
        created_by=chain["admin"].id,
    )
    db.add(module)
    db.flush()
    return module


def _function(
    db: Session, chain: dict, module: BaselineModule, *, name: str = "扫码登录"
) -> BaselineFunction:
    function = BaselineFunction(
        project_id=chain["project"].id,
        module_id=module.id,
        name=name,
        created_by=chain["admin"].id,
    )
    db.add(function)
    db.flush()
    return function


def _conclusion(db: Session, analysis, chapter, function, *, label_type="changed"):
    row = H.make_conclusion(
        db,
        analysis,
        chapter_id=chapter.id,
        target_type="function",
        target_id=function.id,
        label_type=label_type,
    )
    return row


def _review(client: TestClient, chain: dict, analysis, function) -> None:
    """走评审回写，让标签带上 `incremental_labels` 映射。"""
    response = client.post(
        H.BASE.format(project_id=chain["project"].id)
        + f"/analyses/{analysis.id}/impact/review",
        json={
            "items": [
                {
                    "target_type": "function",
                    "target_id": function.id,
                    "label_type": "affected",
                }
            ]
        },
        headers=H.login(client, chain["admin"]),
    )
    assert response.status_code == 200, response.text


def _manual_label(db: Session, chain: dict, function) -> BaselineLabel:
    """一条**人工**标签（**无** `incremental_labels` 映射）。

    这是 04 期人工打标的形状：「有 `baseline_labels` 行、无映射行」。
    """
    from app.models.baseline import BaselineRevision

    revision = db.scalar(
        select(BaselineRevision).where(
            BaselineRevision.project_id == chain["project"].id,
            BaselineRevision.status == "approved",
        )
    )
    if revision is None:
        revision = BaselineRevision(
            project_id=chain["project"].id, status="approved", version_no=1
        )
        db.add(revision)
        db.flush()
    label = BaselineLabel(
        project_id=chain["project"].id,
        revision_id=revision.id,
        target_type="function",
        target_id=function.id,
        label_type="new",
        confirmed_by=chain["admin"].id,
    )
    db.add(label)
    db.flush()
    return label


def _settle_url(chain: dict, analysis) -> str:
    return (
        H.BASE.format(project_id=chain["project"].id)
        + f"/analyses/{analysis.id}/settle"
    )


# ------------------------------------------------------------------ AC-315


def test_ac_315_settle_archives_conclusions_and_clears_labels(
    client: TestClient, db: Session
):
    """AC-315：结论行 `archived` **且行数不变**；标签 `cleared` **且行数不变**。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)
    db.commit()

    _review(client, chain, analysis, function)

    conclusions_before = db.scalar(select(func.count()).select_from(IncrementalConclusion))
    labels_before = db.scalar(select(func.count()).select_from(BaselineLabel))

    response = client.post(
        _settle_url(chain, analysis), headers=H.login(client, chain["admin"])
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["archived_conclusions"] == 1
    assert body["cleared_labels"] == 1
    assert body["analysis_id"] == analysis.id
    assert body["settled_at"]

    # 行数**不变**（只改 status）
    db.expire_all()
    assert (
        db.scalar(select(func.count()).select_from(IncrementalConclusion))
        == conclusions_before
    )
    assert db.scalar(select(func.count()).select_from(BaselineLabel)) == labels_before

    # 结论已归档
    conclusion = db.scalar(
        select(IncrementalConclusion).where(
            IncrementalConclusion.analysis_id == analysis.id
        )
    )
    assert conclusion is not None
    assert conclusion.status == "archived"

    # 标签已清除（行仍在）
    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == function.id,
        )
    )
    assert label is not None
    assert label.status == "cleared"
    assert label.clear_reason == "requirement_done"
    assert label.cleared_by == chain["admin"].id


def test_settle_leaves_manual_labels_untouched(client: TestClient, db: Session):
    """人工来源的标签**不受影响**（用户明确「不会删除历史沉淀标签」）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)
    manual = _manual_label(db, chain, function)
    db.commit()

    _review(client, chain, analysis, function)

    response = client.post(
        _settle_url(chain, analysis), headers=H.login(client, chain["admin"])
    )

    assert response.status_code == 200, response.text
    db.expire_all()
    # 人工标签仍生效
    assert db.get(BaselineLabel, manual.id).status == "active"
    # 本轮回写的那条被清了
    cleared = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == function.id,
            BaselineLabel.label_type == "affected",
        )
    )
    assert cleared.status == "cleared"


def test_settle_does_not_touch_drafts(client: TestClient, db: Session):
    """草稿**不受影响**——它是「待人工决定的新实体」，不属本轮差异标记。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)

    draft = BaselineNewDraft(
        project_id=analysis.project_id,
        analysis_id=analysis.id,
        document_id=analysis.document_id,
        document_version_id=analysis.document_version_id,
        source_chapter_id=chapter.id,
        source_chapter_title=chapter.title,
        entity_type="function",
        name="退款审核",
        label_type="new",
        source="first_pass",
        status="pending",
        created_by=analysis.created_by,
    )
    db.add(draft)
    db.commit()

    response = client.post(
        _settle_url(chain, analysis), headers=H.login(client, chain["admin"])
    )

    assert response.status_code == 200, response.text
    db.expire_all()
    row = db.get(BaselineNewDraft, draft.id)
    assert row is not None
    assert row.status == "pending"


def test_settle_writes_audit(client: TestClient, db: Session):
    """结清写一条 `incremental.impact.settle` 审计。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)
    db.commit()

    _review(client, chain, analysis, function)
    client.post(_settle_url(chain, analysis), headers=H.login(client, chain["admin"]))

    log = db.scalar(
        select(AuditLog).where(AuditLog.action == "incremental.impact.settle")
    )
    assert log is not None
    assert log.project_id == chain["project"].id
    assert log.target_type == "incremental_analysis"
    assert log.target_id == str(analysis.id)
    assert log.after_data["archived_conclusions"] == 1
    assert log.after_data["cleared_labels"] == 1
    assert log.after_data["analysis_id"] == analysis.id
    assert log.after_data["settled_at"]


# ------------------------------------------------------------------ 幂等


def test_settle_is_idempotent(client: TestClient, db: Session):
    """结清两次 → 第二次 `(0, 0)`，**200 不报错**。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)
    db.commit()

    _review(client, chain, analysis, function)
    headers = H.login(client, chain["admin"])

    first = client.post(_settle_url(chain, analysis), headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["archived_conclusions"] == 1
    assert first.json()["cleared_labels"] == 1

    second = client.post(_settle_url(chain, analysis), headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["archived_conclusions"] == 0
    assert second.json()["cleared_labels"] == 0


def test_settle_only_affects_own_analysis(client: TestClient, db: Session):
    """结清**只清本轮**：别的分析的结论与标签都不动。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    other = H.make_analysis(db, chain, status="succeeded")
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    other_function = _function(db, chain, module, name="别轮功能")
    _conclusion(db, analysis, chapter, function)
    _conclusion(db, other, chapter, other_function)
    db.commit()

    _review(client, chain, analysis, function)
    # 别的分析也评审回写一条（它也有 `incremental_labels` 映射）
    _review(client, chain, other, other_function)

    response = client.post(
        _settle_url(chain, analysis), headers=H.login(client, chain["admin"])
    )

    assert response.status_code == 200, response.text
    db.expire_all()
    other_conclusion = db.scalar(
        select(IncrementalConclusion).where(
            IncrementalConclusion.analysis_id == other.id
        )
    )
    assert other_conclusion.status == "active"
    # **别的分析回写的标签也不能被清**——映射行虽然存在，但 `analysis_id` 不同
    other_label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == other_function.id,
        )
    )
    assert other_label.status == "active"


# ------------------------------------------------------------------ 权限


def test_settle_requires_project_admin(client: TestClient, db: Session):
    """非管理员 → 403 `NOT_PROJECT_ADMIN`（普通成员与访客一样）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    member = H.make_user(db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    H.add_member(db, chain["project"], guest, "guest")

    for user in (member, guest):
        response = client.post(
            _settle_url(chain, analysis), headers=H.login(client, user)
        )
        assert response.status_code == 403, (user.username, response.text)
        assert response.json()["code"] == "NOT_PROJECT_ADMIN", user.username


def test_settle_archived_project_rejected(client: TestClient, db: Session):
    """项目已归档 → 409 `PROJECT_ARCHIVED`（**先判归档再判角色**）。"""
    chain = _chain(db, project_status="archived")
    analysis = _analysis(db, chain)

    response = client.post(
        _settle_url(chain, analysis), headers=H.login(client, chain["admin"])
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_settle_archived_project_checked_before_role(client: TestClient, db: Session):
    """归档项目 + 普通成员 → 仍是 409（不是 403）。

    顺序固定「先判归档再判角色」，避免用权限错误掩盖归档状态。
    """
    chain = _chain(db, project_status="archived")
    analysis = _analysis(db, chain)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = client.post(
        _settle_url(chain, analysis), headers=H.login(client, member)
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_settle_analysis_not_found(client: TestClient, db: Session):
    """分析不存在 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.post(
        H.BASE.format(project_id=chain["project"].id) + "/analyses/999999/settle",
        headers=headers,
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


# ------------------------------------------------------------------ 结清后可见性


def test_settled_conclusions_disappear_from_changed_entities(
    client: TestClient, db: Session
):
    """结清后「变更实体清单」为空（spec §3.5：结清后必须同步过滤 archived）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)
    db.commit()

    headers = H.login(client, chain["admin"])
    base = H.BASE.format(project_id=chain["project"].id)
    url = f"{base}/analyses/{analysis.id}/changed-entities"

    before = client.get(url, headers=headers).json()
    assert before["total"] == 1

    client.post(_settle_url(chain, analysis), headers=headers)

    after = client.get(url, headers=headers).json()
    assert after["total"] == 0


def test_settled_round_has_no_seeds(client: TestClient, db: Session):
    """结清后扫不出种子（spec §3.5：种子提取也要过滤 archived）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    module = _module(db, chain)
    function = _function(db, chain, module)
    _conclusion(db, analysis, chapter, function)
    db.commit()

    headers = H.login(client, chain["admin"])
    base = H.BASE.format(project_id=chain["project"].id)
    url = f"{base}/analyses/{analysis.id}/impact"

    before = client.get(url, headers=headers).json()
    assert before["stats"]["seed_count"] == 1

    client.post(_settle_url(chain, analysis), headers=headers)

    after = client.get(url, headers=headers).json()
    assert after["stats"]["seed_count"] == 0
