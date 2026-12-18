"""【撤销】匹配结果端点（15.6 期 T265 · AC-433 ~ AC-438、AC-457）。

## 这个端点在解决什么问题

模型判错了，用户**既看不到证据、也不能撤销**。本期补的是「撤销」这一半：
主表每行加【撤销】按钮 → 二次确认 → 标签失效 + 行归档 + 审计留痕。

## 端点契约

```
POST /api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/{result_id}/revoke
→ 200 {"revoked": true, "result_id": 123, "label_id": 456}
```

**响应极简**：撤销后前端要做的只是**刷新主表**（该行会消失），
**不返回标签对象**（前端不需要渲染它）——与 `apply` 的 `ImpactReviewOut` 同款。

## 本文件钉住的关键口径

| AC | 口径 |
|---|---|
| AC-433 | 标签 `cleared` + 原因 `misjudged` + **映射行仍在** + 行 `archived` + **`category` 不变** |
| AC-434 | **幂等**：再撤一次 → **409 `LABEL_ALREADY_CLEARED`**（不是 200、不是 500） |
| AC-435 | 校验顺序：访客 403 / 非成员 403 / 归档项目 409 / 不属于本分析 404 / **new 类 404 + 专属文案** |
| AC-436 | 撤销后查 `applied-labels` → 该条 `status='cleared'` 且**仍在列表里** |
| AC-437 | 撤销后刷新主表 → 该行**消失**（`archived` 退出主表） |
| AC-438 | 审计 `action='incremental.match.revoke'`，`before_data` 含模型原判、`after_data` 含 `cleared`/`archived` |
| **AC-457** | **同事务**：撤销返回后标签 `cleared` 与行 `archived` **同时可见**——不存在「标签清了但行还 active」的中间态 |

## 为什么「先归档 → 再 clear_label」的顺序不可换

`clear_label` 内部会 `session.commit()`，commit 的**就是调用方传进来的那个
session** → 归档排在它**之前**，两者进**同一个事务**，中间态被消除。
归档排在它**之后**就落进下一个事务，「标签已清、行还 active」的中间态真实存在。

## 为什么归档会撞唯一键（0041 迁移 ① 的由来）

`uk_imatchresults_unique` 原为 `(analysis_id, entity_type, entity_name, status)`，
`status` 只有 `active`/`archived` 两态 → 同一实体名**最多 2 行**。
若该分析此前已有同实体名的 archived 行（重跑产生），撤销归档就撞 1062。
`test_ac_457_same_transaction` 与 `test_revoke_after_rerun_does_not_conflict`
钉住修键后的行为。
"""

import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.baseline import BaselineLabel
from app.models.incremental import IncrementalLabel, IncrementalMatchResult
from app.models.system import AuditLog
from tests.incremental import helpers as H

# ---------------------------------------------------------------- 造数


def _baseline_function(db: Session, chain: dict, *, name="账号密码登录"):
    """一条基线功能。**模块名必须唯一**（`build_chain` 已建过「支付模块」）。"""
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"撤销模块-{uuid.uuid4().hex[:6]}",
        function_name=name,
    )
    db.flush()
    return structure["function"]


def _create_analysis(client: TestClient, db: Session, chain: dict) -> int:
    """建一条新链路分析记录（走 T235 的端点）。"""
    headers = H.login(client, chain["admin"])
    response = client.post(
        H.BASE.format(project_id=chain["project"].id) + "/match-analyses",
        json={
            "baseline_revision_id": chain["revision"].id,
            "chapter_ids": [c.id for c in chain["chapters"]],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["analysis_id"]


def _run(db: Session, chain: dict, analysis_id: int, *, queue=None):
    """跑一轮匹配（走 `execute_match_run`，与 T237 同款）。"""
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    return inc_service.execute_match_run(
        db, analysis=analysis, provider=MockProvider(queue=queue)
    )


def _setup(
    client: TestClient,
    db: Session,
    *,
    match: str = "depend",
    two_entities: bool = False,
):
    """建一条分析并跑出**已命中**的结果行（默认一条 `affected`）。

    返回 `(chain, analysis_id, rows, fn1, fn2)`，`rows` 是落库的结果行。
    """
    chapter_text = (
        "账号密码登录。\n短信验证码登录。" if two_entities else "账号密码登录。"
    )
    chain = H.build_chain(db, chapters=[("1 登录", chapter_text)])
    fn1 = _baseline_function(db, chain, name="账号密码登录")
    fn2 = (
        _baseline_function(db, chain, name="短信验证码登录") if two_entities else None
    )
    analysis_id = _create_analysis(client, db, chain)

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

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis_id,
            IncrementalMatchResult.status == "active",
        )
    ).all()
    assert rows, "匹配应产出结果行"
    return chain, analysis_id, list(rows), fn1, fn2


def _apply(client: TestClient, chain: dict, analysis_id: int, items: list[dict]):
    """【应用变更】——先固化出标签 + 映射行，撤销才有东西可撤。"""
    return client.post(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/apply",
        json={"items": items},
        headers=H.login(client, chain["admin"]),
    )


def _revoke_url(chain: dict, analysis_id: int, result_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/{result_id}/revoke"
    )


def _revoke(client: TestClient, chain: dict, analysis_id: int, result_id: int, headers=None):
    return client.post(
        _revoke_url(chain, analysis_id, result_id),
        headers=headers or H.login(client, chain["admin"]),
    )


def _label_of(db: Session, target_id: int) -> BaselineLabel:
    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_id == target_id,
            BaselineLabel.status == "active",
        )
    )
    assert label is not None, "应有一条生效标签"
    return label


def _mapping_of(db: Session, target_id: int) -> IncrementalLabel:
    mapping = db.scalar(
        select(IncrementalLabel).where(IncrementalLabel.target_id == target_id)
    )
    assert mapping is not None, "应有一条映射行"
    return mapping


def _audit_count(db: Session, project_id: int, action: str) -> int:
    """**按项目 + action 数审计条数**（审计表**刻意不建外键**，
    `project_id` 可能为空 → 必须按项目过滤，否则会数到别的项目的行）。"""
    return int(
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == action, AuditLog.project_id == project_id)
        )
    )


# ---------------------------------------------------------------- AC-433


def test_ac_433_revoke_clears_label_and_archives_row(
    client: TestClient, db: Session
):
    """撤销 → 标签 `cleared` + 原因 `misjudged` + **映射行仍在** + 行 `archived`。

    **映射行必须仍在**（spec §5.3 选项 i）：它是「这一轮曾经产出过这条标签」
    的历史事实，删了就查不到了；产出段的 `clear_previous` 靠映射 JOIN 找标签
    ——映射行没了 → 标签永远留着 → **游离标签越积越多**。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    assert _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    ).status_code == 200

    response = _revoke(client, chain, analysis_id, row.id)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["revoked"] is True
    assert payload["result_id"] == row.id
    assert payload["label_id"] > 0

    # 标签失效 + 原因
    label = db.get(BaselineLabel, payload["label_id"])
    assert label.status == "cleared"
    assert label.clear_reason == "misjudged"
    assert label.cleared_by == chain["admin"].id
    assert label.cleared_at is not None

    # **映射行仍在**（AC-433）
    mapping = db.scalar(
        select(IncrementalLabel).where(
            IncrementalLabel.analysis_id == analysis_id,
            IncrementalLabel.target_id == fn1.id,
        )
    )
    assert mapping is not None, "撤销**不能**删映射行"

    # 行归档
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.status == "archived"


def test_ac_433_revoke_does_not_change_category(client: TestClient, db: Session):
    """**`category` 逐字不变**（D6 · R8）。

    结果行是「模型当时判成什么」的**历史事实**——改成 `new` 等于篡改历史。
    下次有人查「这轮模型把文件分享判成了什么」会得到假答案。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    before_category = row.category
    before_entity = row.entity_name
    before_confidence = float(row.confidence)
    before_reasons = list(row.reasons or [])
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.category == before_category == "affected"
    assert fresh.entity_name == before_entity
    assert float(fresh.confidence) == before_confidence
    assert list(fresh.reasons or []) == before_reasons


def test_revoke_changed_row_keeps_category_changed(
    client: TestClient, db: Session
):
    """`changed` 行撤销后**仍是 `changed`**（不是 `new`）。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db, match="modify")
    row = rows[0]
    assert row.category == "changed"
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "changed"}],
    )

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.category == "changed"
    assert fresh.status == "archived"


# ---------------------------------------------------------------- AC-434


def test_ac_434_second_revoke_returns_409(client: TestClient, db: Session):
    """**幂等**：再撤一次 → **409 `LABEL_ALREADY_CLEARED`**（不是 200、不是 500）。

    为什么不是 200 空操作：撤销是「我不同意这个结论」的动作，
    重复撤销说明第二次请求的**前提已不成立** → 必须告诉调用方。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    first = _revoke(client, chain, analysis_id, row.id)
    assert first.status_code == 200, first.text
    second = _revoke(client, chain, analysis_id, row.id)

    assert second.status_code == 409
    assert second.json()["code"] == "LABEL_ALREADY_CLEARED"


def test_second_revoke_does_not_duplicate_audit(
    client: TestClient, db: Session
):
    """重复撤销**不写第二条审计**（409 在写审计之前就抛出了）。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    _revoke(client, chain, analysis_id, row.id)

    _revoke(client, chain, analysis_id, row.id)

    count = _audit_count(db, chain["project"].id, "incremental.match.revoke")
    assert count == 1, f"撤销审计应有 1 条，实际 {count}"


# ---------------------------------------------------------------- AC-435


def test_ac_435_guest_gets_403(client: TestClient, db: Session):
    """访客 → 403 `GUEST_NOT_ALLOWED`。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = _revoke(
        client, chain, analysis_id, row.id, headers=H.login(client, guest)
    )

    assert response.status_code == 403
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"


def test_ac_435_non_member_gets_403(client: TestClient, db: Session):
    """非成员 → 403 `NOT_PROJECT_MEMBER`。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    outsider = H.make_user(db)

    response = _revoke(
        client, chain, analysis_id, row.id, headers=H.login(client, outsider)
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_ac_435_archived_project_gets_409(client: TestClient, db: Session):
    """项目归档 → 409 `PROJECT_ARCHIVED`。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    chain["project"].status = "archived"
    db.flush()

    response = _revoke(client, chain, analysis_id, row.id)

    assert response.status_code == 409
    assert response.json()["code"] == "PROJECT_ARCHIVED"


def test_ac_435_unknown_project_gets_404(client: TestClient, db: Session):
    """项目不存在 → 404 `PROJECT_NOT_FOUND`。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    response = client.post(
        _revoke_url(chain, analysis_id, row.id).replace(
            f"/projects/{chain['project'].id}/", "/projects/99999999/"
        ),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "PROJECT_NOT_FOUND"


def test_ac_435_result_of_other_analysis_gets_404(
    client: TestClient, db: Session
):
    """结果行**不属于本分析** → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。

    **不能借这个端点撤别的批次的行**——跨分析撤销会让「这一轮的映射行」
    与「另一轮的结果行」对不上。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        analysis_id=analysis_id,
        chain=chain,
        items=[
            {"target_type": "function", "target_id": fn1.id, "label_type": "affected"}
        ],
    )
    other_analysis_id = _create_analysis(client, db, chain)

    response = _revoke(client, chain, other_analysis_id, row.id)

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_ac_435_unknown_result_id_gets_404(client: TestClient, db: Session):
    """结果行不存在 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`（**不新增错误码**）。"""
    chain, analysis_id, _rows, fn1, _fn2 = _setup(client, db)
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    response = _revoke(client, chain, analysis_id, 99999999)

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_ac_435_new_category_row_is_rejected_with_dedicated_message(
    client: TestClient, db: Session
):
    """**P1-5 类别前置校验**：`category='new'` 的行 → 404 + **专属文案**。

    **为什么要有这条前置校验**：新增类不在主表（走 Tab ② 的草稿通道），
    没有「受影响」映射可撤。不前置校验的话会一路走到「查不到映射 → 404」，
    **文案误导用户**（以为映射丢了，实际是「这行根本不在主表」）。
    """
    # 造一条**新增类**结果行（模型判 null → new）
    chain = H.build_chain(db, chapters=[("1 登录", "扫码登录。")])
    _baseline_function(db, chain, name="账号密码登录")
    analysis_id = _create_analysis(client, db, chain)
    _run(
        db,
        chain,
        analysis_id,
        queue=[
            json.dumps(
                {
                    "match": "null",
                    "impact_level": "none",
                    "confidence": 0.9,
                    "reasons": ["基线里没有对应功能"],
                }
            )
        ],
    )
    new_row = db.scalar(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis_id,
            IncrementalMatchResult.category == "new",
        )
    )
    assert new_row is not None, "本轮应有一条新增类结果行"

    response = _revoke(client, chain, analysis_id, new_row.id)

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"
    message = response.json()["message"]
    assert "新增类" in message
    assert "new" in message
    # **不是**「映射不存在」的错误文案
    assert "没有可撤销" not in message


def test_member_can_revoke(client: TestClient, db: Session):
    """**普通成员可撤销**——与【应用变更】口径一致（不是管理员专属）。

    这是本期唯一一处「动既有文件行为」的原因：撤销端点要「成员可写」，
    但 `clear_label` 内部限项目管理员 → 加 `skip_permission_check` 绕过一次。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = _revoke(
        client, chain, analysis_id, row.id, headers=H.login(client, member)
    )

    assert response.status_code == 200, response.text
    label = db.get(BaselineLabel, response.json()["label_id"])
    assert label.status == "cleared"


def test_clear_label_still_rejects_non_admin_member(
    client: TestClient, db: Session
):
    """**既有 clear 端点仍限项目管理员**（`skip_permission_check` 默认 `False`）。

    **这条钉住 R18**：默认 `True` 会让**所有**既有调用方变成「成员可清标签」
    —— 那是一次**静默的权限放宽**。撤销端点传 `True`，既有调用方零改动。
    """
    chain = H.build_chain(db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"管理员模块-{uuid.uuid4().hex[:6]}",
        function_name="某功能",
    )
    db.flush()
    label = BaselineLabel(
        project_id=chain["project"].id,
        revision_id=chain["revision"].id,
        target_type="function",
        target_id=structure["function"].id,
        label_type="affected",
        confirmed_by=chain["admin"].id,
    )
    db.add(label)
    db.flush()

    response = client.post(
        f"/api/projects/{chain['project'].id}/baselines/labels/{label.id}/clear",
        json={"clear_reason": "misjudged"},
        headers=H.login(client, member),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_ADMIN"


# ---------------------------------------------------------------- AC-436


def test_ac_436_cleared_label_still_listed_in_applied_labels(
    client: TestClient, db: Session
):
    """撤销后查 `applied-labels` → 该条 `status='cleared'` 且**仍在列表里**。

    **历史不丢**：映射行保留 → 这条产出记录仍可查（只是标签不再生效）。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    response = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/applied-labels",
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    items = response.json()["labels"]
    target = [item for item in items if item["target_id"] == fn1.id]
    assert len(target) == 1, "撤销后这条产出记录**仍在列表里**"
    assert target[0]["status"] == "cleared"


# ---------------------------------------------------------------- AC-437


def test_ac_437_revoked_row_disappears_from_main_table(
    client: TestClient, db: Session
):
    """撤销后刷新主表 → 该行**消失**（`archived` 退出主表）。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    before = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results",
        headers=H.login(client, chain["admin"]),
    )
    assert before.status_code == 200
    assert row.id in [item["id"] for item in before.json()["items"]]

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    after = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results",
        headers=H.login(client, chain["admin"]),
    )
    assert after.status_code == 200
    assert row.id not in [item["id"] for item in after.json()["items"]]


def test_ac_437_revoked_row_leaves_accumulated_view(
    client: TestClient, db: Session
):
    """撤销后该行**不再参与累加视图去重**（D7：累加只收 `status='active'`）。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    before = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}/match-aggregate",
        headers=H.login(client, chain["admin"]),
    )
    assert before.status_code == 200
    assert row.id in [item["latest_result_id"] for item in before.json()["items"]]

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    after = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}/match-aggregate",
        headers=H.login(client, chain["admin"]),
    )
    assert after.status_code == 200
    assert row.id not in [
        item["latest_result_id"] for item in after.json()["items"]
    ]


# ---------------------------------------------------------------- AC-438


def test_ac_438_writes_independent_revoke_audit(
    client: TestClient, db: Session
):
    """审计：独立 `action='incremental.match.revoke'` + before/after 数据齐。"""
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "incremental.match.revoke",
            AuditLog.project_id == chain["project"].id,
        )
    )
    assert audit is not None, "撤销必须写独立审计"
    assert audit.actor_id == chain["admin"].id
    assert audit.target_type == "incremental_match_result"
    assert audit.target_id == str(row.id)
    assert audit.reason == "misjudged"

    # before_data 含**模型原判**
    before = audit.before_data or {}
    assert before["category"] == "affected"
    assert before["matched_target_type"] == "function"
    assert before["matched_target_id"] == fn1.id
    assert before["confidence"] == pytest_approx_float(row.confidence)
    assert before["reasons"] == list(row.reasons or [])
    assert "guard_note" in before

    # after_data 含 `cleared` / `archived`
    after = audit.after_data or {}
    assert after["label_status"] == "cleared"
    assert after["result_status"] == "archived"


def test_ac_438_both_audits_are_present(client: TestClient, db: Session):
    """撤销成功后**两条审计都在**：`baseline.label.clear` + `incremental.match.revoke`。

    `baseline.label.clear` 是 `clear_label` 自带的（既有审计），
    `incremental.match.revoke` 是本端点写的（撤销专属）。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    actions = set(
        db.scalars(
            select(AuditLog.action).where(
                AuditLog.project_id == chain["project"].id,
                AuditLog.action.in_(
                    ("baseline.label.clear", "incremental.match.revoke")
                ),
            )
        ).all()
    )
    assert actions == {"baseline.label.clear", "incremental.match.revoke"}


def test_revoke_audit_action_is_not_review_action(
    client: TestClient, db: Session
):
    """撤销审计**不是** `incremental.impact.review`（那是「评审回写」）。

    两者语义不同：一个是「用户不同意这个结论」，一个是「确认变更并固化」。

    **判据用「撤销前后计数不变」**：固化那一步**本来就会**写
    `incremental.impact.review`（既有审计），所以不能断言「库里一条都没有」
    ——只能断言**撤销没有新增**它。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    before = _audit_count(db, chain["project"].id, "incremental.impact.review")

    assert _revoke(client, chain, analysis_id, row.id).status_code == 200

    after = _audit_count(db, chain["project"].id, "incremental.impact.review")
    assert after == before, "撤销**不该**写「评审回写」审计"


# ---------------------------------------------------------------- AC-457


def test_ac_457_label_and_row_are_committed_together(
    client: TestClient, db: Session, monkeypatch
):
    """**同事务断言**：归档与标签清除**在同一次 commit 里提交**。

    **怎么验「同一个事务」**：盯住 `Session.commit` 的调用点——
    归档的 `flush` 发生在**第一次 commit 之前** → 两者进同一个事务。
    若归档排在 `clear_label` 之后，它就落进「下一个事务」，
    中间态（「标签清了但行还 active」）真实存在。

    **另一半判据**：撤销返回后**两个状态同时可见**（不是「一个改了另一个没改」）。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )
    label = _label_of(db, fn1.id)

    # **先登录再装探针**：登录本身会 `commit`（`auth/service.py`），
    # 那个 commit 与撤销**无关** —— 装在登录之后，探针只盯撤销请求里的提交点。
    headers = H.login(client, chain["admin"])

    order: list[str] = []
    original_flush = Session.flush
    original_commit = Session.commit

    def _spy_flush(self, *args, **kwargs):
        if any(
            isinstance(obj, IncrementalMatchResult)
            and obj.id == row.id
            and obj.status == "archived"
            for obj in self.dirty
        ):
            order.append("archive")
        return original_flush(self, *args, **kwargs)

    def _spy_commit(self, *args, **kwargs):
        order.append("commit")
        return original_commit(self, *args, **kwargs)

    monkeypatch.setattr(Session, "flush", _spy_flush)
    monkeypatch.setattr(Session, "commit", _spy_commit)

    assert _revoke(client, chain, analysis_id, row.id, headers=headers).status_code == 200

    # ① 归档发生在**第一次 commit 之前** → 两者同事务
    assert "archive" in order, "应发生过归档的 flush"
    assert order.index("archive") < order.index("commit"), (
        f"归档必须在第一次 commit **之前**（同一事务），实际顺序：{order}"
    )

    # ② 撤销返回后**两个状态同时可见**
    db.expire_all()
    fresh_row = db.get(IncrementalMatchResult, row.id)
    fresh_label = db.get(BaselineLabel, label.id)
    assert fresh_label.status == "cleared", "标签已清"
    assert fresh_row.status == "archived", "行也已归档——**不得停留在 active**"

    # ③ 映射行仍在
    assert _mapping_of(db, fn1.id) is not None


def test_ac_457_archive_happens_before_clear_label(
    client: TestClient, db: Session, monkeypatch
):
    """**顺序钉死**：归档必须排在 `clear_label` **之前**。

    **模拟中间态**：把归档挪到 `clear_label` 之后 → 标签已清、行还 active
    → 本用例变红。这正是 AC-457 要防的那个 bug。
    """
    from app.baselines import service as baseline_service

    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    order: list[str] = []
    original_clear = baseline_service.clear_label
    original_flush = Session.flush

    def _spy_clear(session, **kwargs):
        order.append("clear_label")
        return original_clear(session, **kwargs)

    def _spy_flush(self, *args, **kwargs):
        # 归档那一次 flush 发生在 clear_label 之前
        if any(
            isinstance(obj, IncrementalMatchResult)
            and obj.id == row.id
            and obj.status == "archived"
            for obj in self.dirty
        ):
            order.append("archive")
        return original_flush(self, *args, **kwargs)

    monkeypatch.setattr(
        "app.incremental.service.baseline_service.clear_label", _spy_clear
    )
    monkeypatch.setattr(Session, "flush", _spy_flush)

    # **先登录再装探针**（登录本身会 commit，与撤销无关）
    headers = H.login(client, chain["admin"])
    assert _revoke(
        client, chain, analysis_id, row.id, headers=headers
    ).status_code == 200

    assert "archive" in order, "应发生过归档的 flush"
    assert "clear_label" in order
    assert order.index("archive") < order.index("clear_label"), (
        f"归档必须在 clear_label **之前**，实际顺序：{order}"
    )


# ---------------------------------------------------------------- 唯一键（0041 迁移 ①）


def test_revoke_after_rerun_does_not_conflict(
    client: TestClient, db: Session
):
    """**重跑后撤销不撞唯一键**（0041 迁移 ① 的直接受益者）。

    场景：跑两轮 → 第一轮的行已 archived → 撤销第二轮的行 →
    它要置 archived → 若唯一键不含 `id`，**必然撞 1062**。

    **修键前这条用例会红**（IntegrityError 500）。
    """
    chain = H.build_chain(db, chapters=[("1 登录", "账号密码登录。")])
    fn1 = _baseline_function(db, chain, name="账号密码登录")
    analysis_id = _create_analysis(client, db, chain)
    payload = json.dumps(
        {
            "match": "depend",
            "matched_target_type": "function",
            "matched_target_id": fn1.id,
            "impact_level": "low",
            "confidence": 0.9,
            "reasons": ["同一功能"],
        }
    )
    _run(db, chain, analysis_id, queue=[payload])
    _run(db, chain, analysis_id, queue=[payload])

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis_id
        ).order_by(IncrementalMatchResult.id)
    ).all()
    archived = [r for r in rows if r.status == "archived"]
    active = [r for r in rows if r.status == "active"]
    assert archived, "第一轮的行应已归档"
    assert active, "第二轮的行应 active"

    _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    )

    response = _revoke(client, chain, analysis_id, active[0].id)

    assert response.status_code == 200, response.text
    fresh = db.get(IncrementalMatchResult, active[0].id)
    assert fresh.status == "archived"


def test_third_rerun_does_not_conflict(client: TestClient, db: Session):
    """**第三轮重跑不撞键**（存量缺陷，本次一并修掉）。

    `execute_match_run` 重跑时把上一批 active 行批量置 archived →
    第三轮时库里已有两条同名 archived 行 → 原四列键必然撞 1062。
    """
    chain = H.build_chain(db, chapters=[("1 登录", "账号密码登录。")])
    _baseline_function(db, chain, name="账号密码登录")
    analysis_id = _create_analysis(client, db, chain)

    _run(db, chain, analysis_id, queue=[])
    _run(db, chain, analysis_id, queue=[])
    _run(db, chain, analysis_id, queue=[])  # **第三轮**：修键前会抛 IntegrityError

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis_id
        )
    ).all()
    assert len(rows) == 3
    assert sum(1 for r in rows if r.status == "archived") == 2


def test_unique_key_includes_id(db: Session):
    """唯一键 `uk_imatchresults_unique` **含 `id` 列**（五列）。

    这是 0041 迁移 ① 的**核心**：不含 `id` 的话，撤销归档与第三轮重跑
    都会撞 1062（见上面两条用例）。
    """
    from sqlalchemy import inspect

    from app.common.db import get_engine

    indexes = {
        item["name"]: item
        for item in inspect(get_engine()).get_indexes("incremental_match_results")
    }
    assert "uk_imatchresults_unique" in indexes
    unique = indexes["uk_imatchresults_unique"]
    assert unique["unique"] is True
    assert list(unique["column_names"]) == [
        "analysis_id",
        "entity_type",
        "entity_name",
        "status",
        "id",
    ]


# ---------------------------------------------------------------- 无映射


def test_row_without_mapping_gets_404(client: TestClient, db: Session):
    """该行**没有可撤销的映射** → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。

    **同码复用**（N2 不新增错误码）——语义偏差「实为无可撤销的映射」已登记。
    """
    chain, analysis_id, rows, _fn1, _fn2 = _setup(client, db)
    row = rows[0]
    # **不固化** → 没有标签、没有映射行

    response = _revoke(client, chain, analysis_id, row.id)

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_mapping_with_different_label_type_is_not_revoked(
    client: TestClient, db: Session
):
    """**只撤与该行 `category` 一致的标签**（映射的 `label_type` 必须相等）。

    场景：结果行是 `affected`，但库里只有一条 `changed` 的映射 →
    那是**别的语义**的产出，不能拿来撤这条 `affected` 行。

    **这个状态【应用变更】造不出来**（它会校验「标签类型与匹配类别一致」
    并返回 400）→ 这里**直接造库**（手工写标签 + 映射行）。
    撤销端点的 `label_type == row.category` 过滤是**第二道防线**。
    """
    chain, analysis_id, rows, fn1, _fn2 = _setup(client, db)
    row = rows[0]
    assert row.category == "affected"

    # 直接造一条 **changed** 标签 + **changed** 映射行
    label = BaselineLabel(
        project_id=chain["project"].id,
        revision_id=chain["revision"].id,
        target_type="function",
        target_id=fn1.id,
        label_type="changed",
        confirmed_by=chain["admin"].id,
    )
    db.add(label)
    db.flush()
    db.add(
        IncrementalLabel(
            analysis_id=analysis_id,
            baseline_label_id=label.id,
            revision_id=chain["revision"].id,
            target_type="function",
            target_id=fn1.id,
            label_type="changed",
        )
    )
    db.flush()

    response = _revoke(client, chain, analysis_id, row.id)

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"
    # 标签**没被动**
    fresh = db.get(BaselineLabel, label.id)
    assert fresh.status == "active"
    # 行也**没归档**
    assert db.get(IncrementalMatchResult, row.id).status == "active"


# ---------------------------------------------------------------- 辅助


def pytest_approx_float(value) -> float:
    """把 `Decimal` 转成 float（审计里存的是 float）。"""
    return float(value) if value is not None else 0.0
