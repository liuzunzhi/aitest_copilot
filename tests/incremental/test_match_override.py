"""【人工改判】/【撤销改判】端点（17 期 T291 · AC-495/496/501/502/503）。

## 这个端点在解决什么问题

模型判错了目标（结论对、指向错），系统里此前**没有任何改判入口**——
操作列只有【详情】【撤销】，而【撤销】= 「我不同意这个结论」（标签失效 + 行归档）。
本期补的是通用人工改判：**只改结论行**，原值留痕，可撤销改判，不动已固化标签。

## 端点契约

```
POST   /api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/{result_id}/override
       {"target_type": "function"|"feature_point", "target_id": 123, "note": "可选"}
→ 200 {"overridden": true, "result_id": 1, "target_type": "function", "target_id": 123, "target_name": "…"}

DELETE /api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results/{result_id}/override
→ 200 {"reverted": true, "result_id": 1, "target_type": "function"|null, "target_id": 456|null, "target_name": "…"|null}
```

## 本文件钉住的关键口径

| AC | 口径 |
|---|---|
| AC-495 | 改判后 `matched_target_type/id` = 新目标；`overridden_from` 留原值；跨项目 / 跨版本 → 400；不限候选清单内（D10） |
| AC-496 | 成员可写 / 访客 403；改判**不**触发撤销的标签清除语义；撤销既有行为不变 |
| AC-501 | 审计 `incremental.match.override` 字段逐个断言（含带 name 的 from/to / analysis_id / note / guard_handled） |
| AC-502 | 撤销改判 → 还原到 `overridden_from` + 清空 4 列；再撤一次 → 409 `MATCH_OVERRIDE_MISSING` |
| AC-503 | 改判**不动**已固化标签（`baseline_labels` 逐字不变，D8） |
"""

import json
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.baseline import BaselineLabel
from app.models.incremental import IncrementalMatchResult
from app.models.system import AuditLog
from tests.incremental import helpers as H

# ---------------------------------------------------------------- 造数


def _add_function(db: Session, chain: dict, *, name: str) -> dict:
    """建一条基线功能（**模块名必须唯一**）。返回 `{module, function, point}`。"""
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"改判模块-{uuid.uuid4().hex[:6]}",
        function_name=name,
    )
    db.flush()
    return structure


def _create_analysis(client: TestClient, db: Session, chain: dict) -> int:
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
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    return inc_service.execute_match_run(
        db, analysis=analysis, provider=MockProvider(queue=queue)
    )


def _setup(client: TestClient, db: Session, *, names=("账号密码登录", "短信验证码登录")):
    """建一条分析并跑出**已命中**的结果行（每个实体一条 `affected`）。

    返回 `(chain, analysis_id, rows, functions, structures)`。
    """
    chain = H.build_chain(db, chapters=[("1 登录", "。\n".join(names) + "。")])
    structures = [_add_function(db, chain, name=name) for name in names]
    analysis_id = _create_analysis(client, db, chain)
    payloads = [
        json.dumps(
            {
                "match": "depend",
                "matched_target_type": "function",
                "matched_target_id": structure["function"].id,
                "impact_level": "low",
                "confidence": 0.9,
                "reasons": ["同一功能"],
            }
        )
        for structure in structures
    ]
    _run(db, chain, analysis_id, queue=payloads)
    rows = db.scalars(
        select(IncrementalMatchResult)
        .where(
            IncrementalMatchResult.analysis_id == analysis_id,
            IncrementalMatchResult.status == "active",
        )
        .order_by(IncrementalMatchResult.id)
    ).all()
    assert len(rows) == len(names), "每个实体应产出一条结果行"
    functions = [structure["function"] for structure in structures]
    assert rows[0].matched_target_id == functions[0].id
    return chain, analysis_id, list(rows), functions, structures


def _url(chain: dict, analysis_id: int, result_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/{result_id}/override"
    )


def _override(
    client: TestClient,
    chain: dict,
    analysis_id: int,
    result_id: int,
    *,
    target_type: str = "function",
    target_id: int,
    note: str | None = None,
    headers=None,
):
    payload: dict = {"target_type": target_type, "target_id": target_id}
    if note is not None:
        payload["note"] = note
    return client.post(
        _url(chain, analysis_id, result_id),
        json=payload,
        headers=headers or H.login(client, chain["admin"]),
    )


def _revert(client: TestClient, chain: dict, analysis_id: int, result_id: int, headers=None):
    return client.delete(
        _url(chain, analysis_id, result_id),
        headers=headers or H.login(client, chain["admin"]),
    )


def _apply(client: TestClient, chain: dict, analysis_id: int, items: list[dict]):
    return client.post(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/apply",
        json={"items": items},
        headers=H.login(client, chain["admin"]),
    )


def _audits(db: Session, project_id: int, action: str) -> list[AuditLog]:
    return list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.action == action, AuditLog.project_id == project_id)
            .order_by(AuditLog.id)
        ).all()
    )


def _audit_count(db: Session, project_id: int, action: str) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == action, AuditLog.project_id == project_id)
        )
    )


def _label_snapshot(label: BaselineLabel) -> dict:
    """标签行的全字段快照（AC-503 逐字对比用）。"""
    return {
        "id": label.id,
        "project_id": label.project_id,
        "revision_id": label.revision_id,
        "target_type": label.target_type,
        "target_id": label.target_id,
        "label_type": label.label_type,
        "status": label.status,
        "source_analysis_id": label.source_analysis_id,
        "confirmed_by": label.confirmed_by,
        "confirmed_at": label.confirmed_at,
        "cleared_by": label.cleared_by,
        "cleared_at": label.cleared_at,
        "clear_reason": label.clear_reason,
        "clear_note": label.clear_note,
    }


# ---------------------------------------------------------------- AC-495


def test_ac_495_override_rewrites_target_and_keeps_original(client: TestClient, db: Session):
    """改判 → `matched_target_*` = 新目标 + 4 个留痕列落库 + `category` 不变。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]
    before_category = row.category

    response = _override(
        client,
        chain,
        analysis_id,
        row.id,
        target_id=fn2.id,
        note="应归到短信验证码登录",
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload == {
        "overridden": True,
        "result_id": row.id,
        "target_type": "function",
        "target_id": fn2.id,
        "target_name": fn2.name,
    }

    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_type == "function"
    assert fresh.matched_target_id == fn2.id
    # 原值留痕：JSON `{"type","id"}`
    assert json.loads(fresh.overridden_from) == {"type": "function", "id": fn1.id}
    assert fresh.override_note == "应归到短信验证码登录"
    assert fresh.overridden_at is not None
    assert fresh.overridden_by == chain["admin"].id
    # **`category` 不改**（D6）
    assert fresh.category == before_category == "affected"
    # 行仍是 active（改判 ≠ 撤销）
    assert fresh.status == "active"


def test_ac_495_override_to_feature_point_works(client: TestClient, db: Session):
    """改判目标可以是**功能点**（`feature_point`）。"""
    chain, analysis_id, rows, functions, structures = _setup(client, db)
    row = rows[0]
    point_struct = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"改判功能点模块-{uuid.uuid4().hex[:6]}",
        function_name="短信验证码登录",
        point_name="发送验证码",
    )
    db.flush()
    point = point_struct["point"]

    response = _override(
        client,
        chain,
        analysis_id,
        row.id,
        target_type="feature_point",
        target_id=point.id,
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["target_type"] == "feature_point"
    assert payload["target_id"] == point.id
    assert payload["target_name"] == point.name
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_type == "feature_point"
    assert fresh.matched_target_id == point.id
    assert json.loads(fresh.overridden_from) == {
        "type": "function",
        "id": functions[0].id,
    }


def test_ac_495_override_allows_target_outside_candidate_list(client: TestClient, db: Session):
    """D10 选 A：**允许**指向本轮候选清单**之外**的本项目基线实体。"""
    chain, analysis_id, rows, _functions, _structures = _setup(client, db)
    row = rows[0]
    # 分析跑完之后才建的基线功能 → 不可能出现在本轮落库的候选清单里
    late = _add_function(db, chain, name="后建功能")["function"]
    detail = client.get(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/{row.id}",
        headers=H.login(client, chain["admin"]),
    )
    assert detail.status_code == 200, detail.text
    candidate_keys = {
        (item["target_type"], item["target_id"])
        for item in detail.json()["candidate_snapshot"]
    }
    assert ("function", late.id) not in candidate_keys, "后建功能不应在本轮候选清单里"

    response = _override(client, chain, analysis_id, row.id, target_id=late.id)

    assert response.status_code == 200, response.text
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_id == late.id


def test_ac_495_cross_project_target_gets_400(client: TestClient, db: Session):
    """**跨项目**目标 → 400 `INVALID_MATCH_OVERRIDE`，且结果行零改动。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row = rows[0]
    other_project = H.make_project(db)
    other = H.make_function(
        db,
        other_project,
        chain["admin"],
        module_name=f"他项目模块-{uuid.uuid4().hex[:6]}",
        function_name="他项目功能",
    )
    db.flush()

    response = _override(client, chain, analysis_id, row.id, target_id=other["function"].id)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_MATCH_OVERRIDE"
    assert "同一项目" in response.json()["message"]
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_id == functions[0].id
    assert fresh.overridden_at is None
    assert fresh.overridden_from is None
    assert _audit_count(db, chain["project"].id, "incremental.match.override") == 0


def _freeze_revision(db: Session, chain: dict, structures: list[dict]) -> None:
    """把锚定 revision 的 `structure_json` 冻结成指定结构（只含给定功能）。"""
    tree = [
        {
            "id": structure["module"].id,
            "functions": [
                {"id": structure["function"].id, "feature_points": []}
                for structure in structures
            ],
        }
        for structure in structures
    ]
    chain["revision"].structure_json = json.dumps(tree)
    db.flush()


def test_ac_495_cross_version_target_gets_400(client: TestClient, db: Session):
    """**跨版本**目标（不在锚定 revision 的冻结结构里）→ 400，结果行零改动。"""
    chain, analysis_id, rows, functions, structures = _setup(client, db)
    row = rows[0]
    # 冻结结构里**只有** fn1，不含 fn2
    _freeze_revision(db, chain, [structures[0]])

    response = _override(client, chain, analysis_id, row.id, target_id=functions[1].id)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_MATCH_OVERRIDE"
    assert "跨版本" in response.json()["message"]
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_id == functions[0].id
    assert fresh.overridden_at is None


def test_ac_495_same_version_target_succeeds(client: TestClient, db: Session):
    """**同项目 / 同版本**的成功对例：目标在冻结结构内 → 200。"""
    chain, analysis_id, rows, functions, structures = _setup(client, db)
    row = rows[0]
    _freeze_revision(db, chain, structures)  # fn1 + fn2 都在冻结结构里

    response = _override(client, chain, analysis_id, row.id, target_id=functions[1].id)

    assert response.status_code == 200, response.text
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_id == functions[1].id
    assert fresh.overridden_at is not None


def test_ac_495_invalid_target_type_gets_400(client: TestClient, db: Session):
    """目标类型非法（如 `module`）→ 400。"""
    chain, analysis_id, rows, _functions, _structures = _setup(client, db)
    row = rows[0]

    response = _override(
        client, chain, analysis_id, row.id, target_type="module", target_id=1
    )

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_MATCH_OVERRIDE"


def test_ac_495_unknown_target_gets_400(client: TestClient, db: Session):
    """目标不存在 → 400（不是 404 / 500）。"""
    chain, analysis_id, rows, _functions, _structures = _setup(client, db)
    row = rows[0]

    response = _override(client, chain, analysis_id, row.id, target_id=99999999)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_MATCH_OVERRIDE"


def test_ac_495_archived_target_gets_400(client: TestClient, db: Session):
    """已归档目标不可作为改判目标 → 400。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row = rows[0]
    functions[1].status = "archived"
    db.flush()

    response = _override(client, chain, analysis_id, row.id, target_id=functions[1].id)

    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_MATCH_OVERRIDE"


def test_ac_495_result_of_other_analysis_gets_404(client: TestClient, db: Session):
    """结果行不属于本分析 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    other_analysis_id = _create_analysis(client, db, chain)

    response = _override(
        client, chain, other_analysis_id, rows[0].id, target_id=functions[1].id
    )

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_ac_495_unknown_result_id_gets_404(client: TestClient, db: Session):
    """结果行不存在 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。"""
    chain, analysis_id, _rows, functions, _structures = _setup(client, db)

    response = _override(client, chain, analysis_id, 99999999, target_id=functions[1].id)

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_ac_495_archived_project_gets_409(client: TestClient, db: Session):
    """项目归档 → 409 `PROJECT_ARCHIVED`。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    chain["project"].status = "archived"
    db.flush()

    response = _override(client, chain, analysis_id, rows[0].id, target_id=functions[1].id)

    assert response.status_code == 409
    assert response.json()["code"] == "PROJECT_ARCHIVED"


# ---------------------------------------------------------------- AC-496


def test_ac_496_guest_gets_403(client: TestClient, db: Session):
    """访客改判 → 403 `GUEST_NOT_ALLOWED`。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = _override(
        client,
        chain,
        analysis_id,
        rows[0].id,
        target_id=functions[1].id,
        headers=H.login(client, guest),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"


def test_ac_496_guest_cannot_revert_gets_403(client: TestClient, db: Session):
    """访客撤销改判 → 403 `GUEST_NOT_ALLOWED`。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    assert _override(
        client, chain, analysis_id, rows[0].id, target_id=functions[1].id
    ).status_code == 200
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = _revert(
        client, chain, analysis_id, rows[0].id, headers=H.login(client, guest)
    )

    assert response.status_code == 403
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"


def test_ac_496_non_member_gets_403(client: TestClient, db: Session):
    """非成员 → 403 `NOT_PROJECT_MEMBER`。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    outsider = H.make_user(db)

    response = _override(
        client,
        chain,
        analysis_id,
        rows[0].id,
        target_id=functions[1].id,
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_ac_496_member_can_override_and_revert(client: TestClient, db: Session):
    """**普通成员可改判 / 可撤销改判**（与撤销 / 应用变更口径一致，不是管理员专属）。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    headers = H.login(client, member)

    first = _override(
        client,
        chain,
        analysis_id,
        rows[0].id,
        target_id=functions[1].id,
        headers=headers,
    )
    assert first.status_code == 200, first.text
    assert db.get(IncrementalMatchResult, rows[0].id).overridden_by == member.id

    second = _revert(client, chain, analysis_id, rows[0].id, headers=headers)
    assert second.status_code == 200, second.text
    assert db.get(IncrementalMatchResult, rows[0].id).matched_target_id == functions[0].id


def test_ac_496_override_does_not_clear_label_or_archive_row(client: TestClient, db: Session):
    """改判**不**触发撤销的标签清除语义：标签仍 active、行仍 active、映射行仍在。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row = rows[0]
    assert _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": functions[0].id, "label_type": "affected"}],
    ).status_code == 200
    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_id == functions[0].id,
            BaselineLabel.status == "active",
        )
    )
    assert label is not None

    assert _override(
        client, chain, analysis_id, row.id, target_id=functions[1].id
    ).status_code == 200

    db.expire_all()
    fresh_label = db.get(BaselineLabel, label.id)
    assert fresh_label.status == "active", "改判不清除标签"
    assert fresh_label.clear_reason is None
    fresh_row = db.get(IncrementalMatchResult, row.id)
    assert fresh_row.status == "active", "改判不归档结果行"
    # 改判**不写**撤销审计
    assert _audit_count(db, chain["project"].id, "incremental.match.revoke") == 0


# ---------------------------------------------------------------- AC-501


def test_ac_501_audit_fields_are_complete(client: TestClient, db: Session):
    """审计 `incremental.match.override` 逐字段断言（AC-501）。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]

    response = _override(
        client, chain, analysis_id, row.id, target_id=fn2.id, note="归到短信验证码登录"
    )
    assert response.status_code == 200, response.text

    audits = _audits(db, chain["project"].id, "incremental.match.override")
    assert len(audits) == 1, "改判应写且只写 1 条审计"
    audit = audits[0]

    assert audit.action == "incremental.match.override"
    assert audit.actor_id == chain["admin"].id
    assert audit.actor_role == chain["admin"].global_role
    assert audit.project_id == chain["project"].id
    assert audit.target_type == "incremental_match_result"
    assert audit.target_id == str(row.id)
    assert audit.created_at is not None  # when 由数据库生成

    before = audit.before_data or {}
    after = audit.after_data or {}
    # from / to：目标带可读名
    assert before["target"] == {"type": "function", "id": fn1.id, "name": fn1.name}
    assert after["target"] == {"type": "function", "id": fn2.id, "name": fn2.name}
    assert after["analysis_id"] == analysis_id
    assert after["note"] == "归到短信验证码登录"
    assert after["guard_handled"] is True
    assert audit.reason == "manual_override"


def test_ac_501_idempotent_override_keeps_original_and_single_audit(
    client: TestClient, db: Session
):
    """**幂等**：改判到同一目标重复调用 → 200，不改 `overridden_from`、不重复写审计。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]

    first = _override(client, chain, analysis_id, row.id, target_id=fn2.id, note="第一次")
    assert first.status_code == 200, first.text
    original_from = db.get(IncrementalMatchResult, row.id).overridden_from

    second = _override(client, chain, analysis_id, row.id, target_id=fn2.id, note="第二次")
    assert second.status_code == 200, second.text
    assert second.json()["target_id"] == fn2.id

    db.expire_all()
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_id == fn2.id
    assert fresh.overridden_from == original_from
    assert json.loads(fresh.overridden_from) == {"type": "function", "id": fn1.id}
    assert _audit_count(db, chain["project"].id, "incremental.match.override") == 1


def test_ac_501_second_override_to_third_target_keeps_original_from(
    client: TestClient, db: Session
):
    """连续改判两次：`overridden_from` 永远是**最初值**，第二次 before 是第一次的 to。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]
    fn3 = _add_function(db, chain, name="第三方登录")["function"]

    assert _override(client, chain, analysis_id, row.id, target_id=fn2.id).status_code == 200
    assert _override(client, chain, analysis_id, row.id, target_id=fn3.id).status_code == 200

    db.expire_all()
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_id == fn3.id
    assert json.loads(fresh.overridden_from) == {"type": "function", "id": fn1.id}

    audits = _audits(db, chain["project"].id, "incremental.match.override")
    assert len(audits) == 2
    assert audits[1].before_data["target"]["id"] == fn2.id
    assert audits[1].after_data["target"]["id"] == fn3.id


# ---------------------------------------------------------------- AC-502


def test_ac_502_revert_restores_target_and_clears_trace(client: TestClient, db: Session):
    """撤销改判 → 还原 `matched_target_*` + 清空 4 个留痕列。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]
    assert _override(
        client, chain, analysis_id, row.id, target_id=fn2.id, note="临时改判"
    ).status_code == 200

    response = _revert(client, chain, analysis_id, row.id)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "reverted": True,
        "result_id": row.id,
        "target_type": "function",
        "target_id": fn1.id,
        "target_name": fn1.name,
    }
    db.expire_all()
    fresh = db.get(IncrementalMatchResult, row.id)
    assert fresh.matched_target_type == "function"
    assert fresh.matched_target_id == fn1.id
    assert fresh.overridden_from is None
    assert fresh.override_note is None
    assert fresh.overridden_at is None
    assert fresh.overridden_by is None
    assert fresh.category == "affected"
    assert fresh.status == "active"


def test_ac_502_revert_writes_symmetric_audit(client: TestClient, db: Session):
    """撤销改判的审计 `incremental.match.override.revert`：before / after 对称。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]
    assert _override(
        client, chain, analysis_id, row.id, target_id=fn2.id, note="临时改判"
    ).status_code == 200

    assert _revert(client, chain, analysis_id, row.id).status_code == 200

    audits = _audits(db, chain["project"].id, "incremental.match.override.revert")
    assert len(audits) == 1
    audit = audits[0]
    assert audit.actor_id == chain["admin"].id
    assert audit.target_type == "incremental_match_result"
    assert audit.target_id == str(row.id)
    assert audit.before_data["target"] == {
        "type": "function",
        "id": fn2.id,
        "name": fn2.name,
    }
    assert audit.after_data["target"] == {
        "type": "function",
        "id": fn1.id,
        "name": fn1.name,
    }
    assert audit.after_data["analysis_id"] == analysis_id
    assert audit.after_data["note"] == "临时改判"
    assert audit.reason == "撤销人工改判"


def test_ac_502_second_revert_returns_409(client: TestClient, db: Session):
    """**幂等**：再撤一次 → 409 `MATCH_OVERRIDE_MISSING`（不静默成功），审计不重复。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    assert _override(
        client, chain, analysis_id, rows[0].id, target_id=functions[1].id
    ).status_code == 200
    assert _revert(client, chain, analysis_id, rows[0].id).status_code == 200

    second = _revert(client, chain, analysis_id, rows[0].id)

    assert second.status_code == 409
    assert second.json()["code"] == "MATCH_OVERRIDE_MISSING"
    assert _audit_count(db, chain["project"].id, "incremental.match.override.revert") == 1


def test_ac_502_revert_without_override_returns_409(client: TestClient, db: Session):
    """没有改判痕迹时撤销 → 409 `MATCH_OVERRIDE_MISSING`。"""
    chain, analysis_id, rows, _functions, _structures = _setup(client, db)

    response = _revert(client, chain, analysis_id, rows[0].id)

    assert response.status_code == 409
    assert response.json()["code"] == "MATCH_OVERRIDE_MISSING"


# ---------------------------------------------------------------- AC-503


def test_ac_503_override_keeps_baseline_labels_untouched(client: TestClient, db: Session):
    """改判一条**已固化**的行 → `baseline_labels` 行**逐字不变**（D8）。"""
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row, fn1, fn2 = rows[0], functions[0], functions[1]
    assert _apply(
        client,
        chain,
        analysis_id,
        [{"target_type": "function", "target_id": fn1.id, "label_type": "affected"}],
    ).status_code == 200
    label = db.scalar(select(BaselineLabel).where(BaselineLabel.target_id == fn1.id))
    assert label is not None
    before = _label_snapshot(label)
    label_count_before = db.scalar(
        select(func.count()).select_from(BaselineLabel).where(
            BaselineLabel.project_id == chain["project"].id
        )
    )

    assert _override(
        client, chain, analysis_id, row.id, target_id=fn2.id, note="改判"
    ).status_code == 200
    db.expire_all()
    fresh = db.get(BaselineLabel, label.id)
    assert _label_snapshot(fresh) == before, "改判不得改动已固化标签（AC-503）"
    label_count_after = db.scalar(
        select(func.count()).select_from(BaselineLabel).where(
            BaselineLabel.project_id == chain["project"].id
        )
    )
    assert label_count_after == label_count_before, "改判不得新增标签"

    # 撤销改判同样不动标签
    assert _revert(client, chain, analysis_id, row.id).status_code == 200
    db.expire_all()
    fresh_again = db.get(BaselineLabel, label.id)
    assert _label_snapshot(fresh_again) == before, "撤销改判不得改动已固化标签"


# ---------------------------------------------------------------- 标识字段（T291b · 契约同步）


def test_list_and_detail_expose_override_flags(client: TestClient, db: Session):
    """`GET match-results` / `{id}` 带「已改判 / 护栏已处理」标识（spec §5.2）。

    改判前两个标识都 `False`；改判后都 `True` 且 `guard_note` 存储值不动
    （原码留库、只是不再上界面）；撤销改判后恢复 `False`。
    """
    chain, analysis_id, rows, functions, _structures = _setup(client, db)
    row = rows[0]
    row.guard_note = "constraint_keyword_hint"
    db.flush()
    headers = H.login(client, chain["admin"])
    list_url = (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results"
    )

    def _item() -> dict:
        response = client.get(list_url, headers=headers)
        assert response.status_code == 200, response.text
        return next(item for item in response.json()["items"] if item["id"] == row.id)

    before = _item()
    assert before["overridden"] is False
    assert before["guard_handled"] is False

    assert _override(
        client, chain, analysis_id, row.id, target_id=functions[1].id
    ).status_code == 200

    after = _item()
    assert after["matched_target_id"] == functions[1].id
    assert after["overridden"] is True
    assert after["guard_handled"] is True
    # **护栏原码仍留库**（R19：原码留库，只是不再上界面）
    assert after["guard_note"] == "constraint_keyword_hint"

    detail = client.get(f"{list_url}/{row.id}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["overridden"] is True
    assert detail.json()["guard_handled"] is True

    assert _revert(client, chain, analysis_id, row.id).status_code == 200
    restored = _item()
    assert restored["matched_target_id"] == functions[0].id
    assert restored["overridden"] is False
    assert restored["guard_handled"] is False
