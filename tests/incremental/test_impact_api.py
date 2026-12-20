"""T197 · 波及分析接口层（AC-313 + 契约 + 权限矩阵）。

覆盖 6 个端点（spec §5.2 ~ §5.4 的前三个 + 草稿 4 个里除评审/结清的部分）：

| 端点 | 断言重点 |
|---|---|
| `GET /analyses/{id}/impact` | 契约字段齐全、`strength` 取值合法、`via_chapters` 顺序、`max_hops` 越界被钳制、`chapter_ids` **已被忽略**、**不落库** |
| `GET /analyses/{id}/changed-entities` | 分页生效、`total` 正确、只收变更类标签、归档结论不收 |
| `GET /analyses/{id}/new-drafts` | 分页生效、`total` 正确、按状态筛 |
| `PATCH /new-drafts/{id}` | 编辑契约、只处理出现的字段、409 约束 |
| `POST /new-drafts/{id}/adopt` | 采纳契约（实体 + 标签 + 草稿状态） |
| `POST /new-drafts/{id}/skip` | 丢弃契约、幂等、**行不删** |

**权限矩阵**：管理员 / 普通成员 / 访客 / 非成员 四种身份 × 6 个端点。
访客一律 **403 `GUEST_NOT_ALLOWED`**（AC-313），非成员 **403 `NOT_PROJECT_MEMBER`**。
"""

import uuid
from decimal import Decimal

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
from app.models.chapter_link import DocumentChapterLink
from app.models.incremental import IncrementalConclusion
from tests.incremental import helpers as H

CHAPTERS = [
    ("1 登录", "账号密码登录。"),
    ("2 支付", "支付回调处理。"),
    ("3 退款", "退款审核。"),
]


# ------------------------------------------------------------------ 造数


def _chain(db: Session) -> dict:
    return H.build_chain(db, chapters=CHAPTERS)


def _analysis(db: Session, chain: dict):
    return H.make_analysis(db, chain, status="succeeded")


def _url(chain: dict, analysis) -> str:
    return H.BASE.format(project_id=chain["project"].id) + f"/analyses/{analysis.id}"


def _link(db: Session, chain: dict, from_chapter, to_chapter, *, confidence="0.85"):
    """一条已生效的引用边（`references` + `approved`）。"""
    row = DocumentChapterLink(
        version_id=chain["version"].id,
        from_chapter_id=from_chapter.id,
        to_chapter_id=to_chapter.id,
        link_type="references",
        entity=None,
        confidence=Decimal(confidence),
        source="rule",
        status="approved",
        created_by=chain["admin"].id,
    )
    db.add(row)
    db.flush()
    return row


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


def _seed_conclusion(db: Session, analysis, chapter, *, label_type: str = "changed"):
    """造一条结论，让该章节成为**种子**（结论通道）。

    **14 期 T220：手动种子通道删掉了**，所以要造种子只能走结论通道
    （或草稿 / 历史通道）。
    """
    row = IncrementalConclusion(
        analysis_id=analysis.id,
        chapter_id=chapter.id,
        chapter_title=chapter.title,
        target_type="function",
        target_id=999999,
        label_type=label_type,
        confidence=Decimal("0.9"),
        rationale="正文有改动",
    )
    db.add(row)
    db.flush()
    return row


def _draft(db: Session, analysis, chain: dict, chapter=None, **overrides):
    """一条待处理草稿。"""
    payload = {
        "project_id": analysis.project_id,
        "analysis_id": analysis.id,
        "document_id": analysis.document_id,
        "document_version_id": analysis.document_version_id,
        "source_chapter_id": chapter.id if chapter is not None else None,
        "source_chapter_title": chapter.title if chapter is not None else None,
        "entity_type": "function",
        "name": f"草稿-{uuid.uuid4().hex[:6]}",
        "label_type": "new",
        "source": "first_pass",
        "status": "pending",
        "created_by": analysis.created_by,
    }
    payload.update(overrides)
    row = BaselineNewDraft(**payload)
    db.add(row)
    db.flush()
    return row


# ------------------------------------------------------------------ 扫描契约


def test_impact_contract(client: TestClient, db: Session):
    """`GET /impact` 的响应字段齐全，强度取值合法，溯源章节顺序正确。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    headers = H.login(client, chain["admin"])

    _link(db, chain, first, second)

    response = client.get(f"{_url(chain, analysis)}/impact", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"seeds", "paths", "entities", "stats"}
    assert body["stats"] == {
        "seed_count": 0,
        "path_count": 0,
        "entity_count": 0,
        "max_hops": 3,
    }

    # 结论通道让第一章进种子集（**手动种子通道 14 期已删**）
    _seed_conclusion(db, analysis, first)
    response = client.get(f"{_url(chain, analysis)}/impact", headers=headers)

    body = response.json()
    assert body["stats"]["seed_count"] == 1
    seed = body["seeds"][0]
    assert set(seed) == {"chapter_id", "chapter_title", "source", "labels"}
    assert seed["chapter_id"] == first.id
    assert seed["chapter_title"] == first.title
    assert seed["source"] == "analysis"

    # 路径契约
    path = body["paths"][0]
    assert set(path) == {
        "from_chapter_id",
        "from_chapter_title",
        "to_chapter_id",
        "to_chapter_title",
        "hops",
        "path_confidence",
        "strength",
        "chain",
    }
    assert path["hops"] == 1
    assert path["strength"] in {"strong", "medium", "weak"}
    assert path["path_confidence"] == pytest.approx(0.85)
    edge = path["chain"][0]
    assert set(edge) == {"link_type", "confidence", "rationale", "source"}
    assert edge["link_type"] == "references"
    assert edge["confidence"] == pytest.approx(0.85)


def test_impact_entities_contract_and_via_chapters(client: TestClient, db: Session):
    """实体契约齐全，`via_chapters` 是「种子 → 命中章节」的顺序。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    headers = H.login(client, chain["admin"])

    module = _module(db, chain)
    function = BaselineFunction(
        project_id=chain["project"].id,
        module_id=module.id,
        name="对账流程",
        source_type="document_derived",
        source_method="baseline_reverse",
        source_document_id=chain["document"].id,
        source_version_id=chain["version"].id,
        source_chapter_id=second.id,
        source_chapter_title=second.title,
        created_by=chain["admin"].id,
    )
    db.add(function)
    db.flush()
    _link(db, chain, first, second)
    # **用草稿通道造种子**：结论通道的结论会让它对应的实体也进清单，
    # 这条用例只想断言「兜底通道」的那一条实体。
    _draft(db, analysis, chain, chapter=first)

    response = client.get(f"{_url(chain, analysis)}/impact", headers=headers)

    assert response.status_code == 200, response.text
    entities = response.json()["entities"]
    assert len(entities) == 1
    item = entities[0]
    assert set(item) == {
        "target_type",
        "target_id",
        "target_name",
        "label_type",
        "source",
        "chapter_id",
        "chapter_title",
        "hops",
        "path_confidence",
        "strength",
        "via_chapters",
        # 13.5 期 T204：只读的判定理由 + 基线原有内容
        "rationale",
        "baseline_content",
    }
    assert item["target_type"] == "function"
    assert item["target_id"] == function.id
    assert item["target_name"] == "对账流程"
    # **渠道 C**（14 期 T221-3）：实体归属**被路径命中的章节**（第二章）
    # → 扩散通道，标签恒为 `affected`。
    # 归属**种子章节**的实体才是通道 B（`fallback` / `unchanged`）。
    assert item["source"] == "diffusion"
    assert item["label_type"] == "affected"
    assert item["chapter_id"] == second.id
    assert item["hops"] == 1
    assert item["via_chapters"] == [first.id, second.id]


def test_impact_max_hops_is_clamped_not_422(client: TestClient, db: Session):
    """`max_hops` 越界被**钳制**（不 422）：超出取边界值。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    for value, expected in ((0, 1), (99, 3), (2, 2)):
        response = client.get(
            f"{_url(chain, analysis)}/impact",
            params={"max_hops": value},
            headers=headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["stats"]["max_hops"] == expected


def test_impact_ignores_chapter_ids_query_param(client: TestClient, db: Session):
    """**`chapter_ids` 查询参数已被移除**，传了也被忽略（AC-351）。

    FastAPI **忽略未知查询参数**——前端在 T226 改造完成前若还带着这个参数，
    请求照样返回 200，只是它不再有任何作用。

    **断言的是「不产生手动种子」**：种子只来自结论 / 草稿 / 历史三通道，
    传 `chapter_ids` 不会让任何章节变成种子。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first = chain["chapters"][0]
    headers = H.login(client, chain["admin"])

    response = client.get(
        f"{_url(chain, analysis)}/impact",
        params={"chapter_ids": f"abc,{first.id},999999,,-1"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    # 没有任何种子（没有结论 / 草稿 / 历史信号）
    assert body["seeds"] == []
    assert body["stats"]["seed_count"] == 0
    # 也没有任何 `source='manual'` 的种子
    assert "manual" not in {seed["source"] for seed in body["seeds"]}


def test_impact_does_not_write_any_table(client: TestClient, db: Session):
    """扩散结果**不落库**（spec §1.2）：扫描前后所有表行数不变。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    first, second = chain["chapters"][0], chain["chapters"][1]
    headers = H.login(client, chain["admin"])
    _link(db, chain, first, second)
    _seed_conclusion(db, analysis, first)

    def counts() -> dict:
        return {
            "conclusions": db.scalar(
                select(func.count()).select_from(IncrementalConclusion)
            ),
            "drafts": db.scalar(
                select(func.count()).select_from(BaselineNewDraft)
            ),
            "labels": db.scalar(select(func.count()).select_from(BaselineLabel)),
            "links": db.scalar(
                select(func.count()).select_from(DocumentChapterLink)
            ),
        }

    before = counts()
    response = client.get(f"{_url(chain, analysis)}/impact", headers=headers)
    assert response.status_code == 200, response.text
    db.expire_all()
    assert counts() == before


# ------------------------------------------------------------------ 变更实体清单


def test_changed_entities_pagination(client: TestClient, db: Session):
    """变更实体清单**独立分页**：`total` 是全量条数，items 是当页。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    headers = H.login(client, chain["admin"])

    module = _module(db, chain)
    for index in range(3):
        function = BaselineFunction(
            project_id=chain["project"].id,
            module_id=module.id,
            name=f"功能-{index}",
            created_by=chain["admin"].id,
        )
        db.add(function)
        db.flush()
        H.make_conclusion(
            db,
            analysis,
            chapter_id=chapter.id,
            target_type="function",
            target_id=function.id,
            label_type="changed",
        )

    response = client.get(
        f"{_url(chain, analysis)}/changed-entities",
        params={"page": 1, "page_size": 2},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["items"]) == 2
    item = body["items"][0]
    assert set(item) == {
        "target_type",
        "target_id",
        "target_name",
        "label_type",
        "chapter_id",
        "chapter_title",
        "confidence",
        "rationale",
    }
    assert item["target_name"] == "功能-0"

    second = client.get(
        f"{_url(chain, analysis)}/changed-entities",
        params={"page": 2, "page_size": 2},
        headers=headers,
    ).json()
    assert second["total"] == 3
    assert len(second["items"]) == 1


def test_changed_entities_excludes_unchanged_and_archived(
    client: TestClient, db: Session
):
    """清单只收变更类标签；归档结论不收。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    headers = H.login(client, chain["admin"])

    module = _module(db, chain)
    for name, label, status in (
        ("改的", "changed", "active"),
        ("受影响的", "affected", "active"),
        ("没变的", "unchanged", "active"),
        ("已归档的", "changed", "archived"),
    ):
        function = BaselineFunction(
            project_id=chain["project"].id,
            module_id=module.id,
            name=name,
            created_by=chain["admin"].id,
        )
        db.add(function)
        db.flush()
        row = H.make_conclusion(
            db,
            analysis,
            chapter_id=chapter.id,
            target_type="function",
            target_id=function.id,
            label_type=label,
        )
        if status != "active":
            row.status = status
            db.flush()

    body = client.get(
        f"{_url(chain, analysis)}/changed-entities", headers=headers
    ).json()

    names = {item["target_name"] for item in body["items"]}
    assert names == {"改的", "受影响的"}


def test_changed_entities_label_type_filter(client: TestClient, db: Session):
    """`label_type` 筛选生效。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    headers = H.login(client, chain["admin"])

    module = _module(db, chain)
    for name, label in (("改的", "changed"), ("受影响的", "affected")):
        function = BaselineFunction(
            project_id=chain["project"].id,
            module_id=module.id,
            name=name,
            created_by=chain["admin"].id,
        )
        db.add(function)
        db.flush()
        H.make_conclusion(
            db,
            analysis,
            chapter_id=chapter.id,
            target_type="function",
            target_id=function.id,
            label_type=label,
        )

    body = client.get(
        f"{_url(chain, analysis)}/changed-entities",
        params={"label_type": "affected"},
        headers=headers,
    ).json()

    assert body["total"] == 1
    assert body["items"][0]["target_name"] == "受影响的"


# ------------------------------------------------------------------ 草稿 CRUD


def test_new_drafts_list_pagination(client: TestClient, db: Session):
    """草稿列表独立分页，`total` 正确，可按状态筛。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    for index in range(3):
        _draft(db, analysis, chain, name=f"草稿-{index}")
    _draft(db, analysis, chain, name="已丢弃的", status="skipped")

    body = client.get(
        f"{_url(chain, analysis)}/new-drafts",
        params={"page": 1, "page_size": 2},
        headers=headers,
    ).json()

    assert body["total"] == 4
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["items"]) == 2
    item = body["items"][0]
    assert set(item) == {
        "id",
        "analysis_id",
        "document_id",
        "document_version_id",
        "source_chapter_id",
        "source_chapter_title",
        "entity_type",
        "name",
        "description",
        "parent_hint",
        # 15 期 T246：功能草稿的归属模块名（可为空 = 留给用户填）
        "parent_module_name",
        # 15.6 期 T268.2（F-1）：模块名的**来源标记**（三态）
        "module_name_source",
        "label_type",
        "confidence",
        "rationale",
        "suspected_target_type",
        "suspected_target_id",
        "source",
        "status",
        "adopted_entity_type",
        "adopted_entity_id",
        # 15.5 期 T257.1：草稿**回指**产生它的匹配结果行（可为 null）
        "source_match_result_id",
        "created_at",
    }

    pending = client.get(
        f"{_url(chain, analysis)}/new-drafts",
        params={"status": "pending"},
        headers=headers,
    ).json()
    assert pending["total"] == 3


def test_module_name_source_passthrough_on_all_draft_endpoints(
    client: TestClient, db: Session
):
    """**15.6 期 T268.2（F-1）**：`module_name_source` 在**三个响应口径**都透出**真值**。

    **为什么要钉值而不只是钉字段集**：字段集断言只验「键在不在」，
    装配点写成 `module_name_source=None` 也能过——**值没透出**前端照样读不到。
    → 三条路径（**列表 / PATCH / SKIP**）**逐条**断言真值。

    **三处装配点**（漏一处 → 那个口径读不到）：
    | 路径 | 装配点 |
    |---|---|
    | 列表 | `new_drafts.py:141` 的 `list_drafts` items |
    | PATCH | `impact_router.py` 的 `update_new_draft` |
    | SKIP | `impact_router.py` 的 `skip_new_draft` |
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    draft = _draft(
        db,
        analysis,
        chain,
        name="AI 推导的草稿",
        module_name_source="ai_suggested",
    )
    db.commit()

    # ---- ① 列表 ----
    listed = client.get(
        f"{_url(chain, analysis)}/new-drafts",
        params={"status": "pending"},
        headers=headers,
    ).json()
    item = next(row for row in listed["items"] if row["id"] == draft.id)
    assert item["module_name_source"] == "ai_suggested"

    # ---- ② PATCH（编辑）----
    base = H.BASE.format(project_id=chain["project"].id)
    patched = client.patch(
        f"{base}/new-drafts/{draft.id}",
        json={"name": "AI 推导的草稿（改名）"},
        headers=headers,
    ).json()
    assert patched["module_name_source"] == "ai_suggested"

    # ---- ③ SKIP（丢弃）----
    skipped = client.post(
        f"{base}/new-drafts/{draft.id}/skip",
        headers=headers,
    ).json()
    assert skipped["module_name_source"] == "ai_suggested"


def test_module_name_source_is_null_for_drafts_without_module(
    client: TestClient, db: Session
):
    """**15.6 期 T268.2（F-1）**：没有模块名的草稿 → `module_name_source` 是 **`null`**。

    **不是** `'ai_suggested'`——「模型没推导」与「模型推导了」是两回事。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    draft = _draft(db, analysis, chain, name="没有模块名的草稿")
    db.commit()

    listed = client.get(
        f"{_url(chain, analysis)}/new-drafts",
        params={"status": "pending"},
        headers=headers,
    ).json()
    item = next(row for row in listed["items"] if row["id"] == draft.id)
    assert item["module_name_source"] is None
    assert item["parent_module_name"] is None


def test_update_draft_only_changes_given_fields(client: TestClient, db: Session):
    """编辑草稿：**只处理请求体里出现的字段**（只改名字不清空描述）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    other = chain["chapters"][1]
    headers = H.login(client, chain["admin"])

    draft = _draft(
        db,
        analysis,
        chain,
        chapter=chapter,
        name="退款审核",
        description="用户提交的退款申请进入审核",
    )
    db.commit()

    response = client.patch(
        H.BASE.format(project_id=chain["project"].id) + f"/new-drafts/{draft.id}",
        json={"name": "退款审核流程"},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "退款审核流程"
    assert body["description"] == "用户提交的退款申请进入审核"
    assert body["source_chapter_id"] == chapter.id

    # 改章节 + 改标签
    response = client.patch(
        H.BASE.format(project_id=chain["project"].id) + f"/new-drafts/{draft.id}",
        json={"source_chapter_id": other.id, "label_type": "changed"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["source_chapter_id"] == other.id
    assert body["source_chapter_title"] == other.title
    assert body["label_type"] == "changed"


def test_update_draft_rejects_not_editable(client: TestClient, db: Session):
    """已丢弃的草稿不可再编辑 → 409 `NEW_DRAFT_NOT_EDITABLE`。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    draft = _draft(db, analysis, chain, status="skipped")
    db.commit()

    response = client.patch(
        H.BASE.format(project_id=chain["project"].id) + f"/new-drafts/{draft.id}",
        json={"name": "还想改"},
        headers=headers,
    )

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "NEW_DRAFT_NOT_EDITABLE"


def test_update_draft_not_found(client: TestClient, db: Session):
    """草稿不存在 → 404 `NEW_DRAFT_NOT_FOUND`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.patch(
        H.BASE.format(project_id=chain["project"].id) + "/new-drafts/999999",
        json={"name": "改名"},
        headers=headers,
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "NEW_DRAFT_NOT_FOUND"


def test_adopt_draft_creates_entity(client: TestClient, db: Session):
    """采纳草稿 → 真实基线实体 + `new` 标签 + 草稿变 adopted。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    chapter = chain["chapters"][0]
    headers = H.login(client, chain["admin"])
    module = _module(db, chain)

    draft = _draft(db, analysis, chain, chapter=chapter, name="退款审核")
    db.commit()

    response = client.post(
        H.BASE.format(project_id=chain["project"].id)
        + f"/new-drafts/{draft.id}/adopt",
        json={"parent_id": module.id},
        headers=headers,
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == draft.id
    assert body["status"] == "adopted"
    assert body["adopted_entity_type"] == "function"
    assert body["entity_name"] == "退款审核"

    entity = db.get(BaselineFunction, body["adopted_entity_id"])
    assert entity is not None
    assert entity.source_method == "incremental_new"
    assert entity.source_chapter_id == chapter.id

    label = db.scalar(
        select(BaselineLabel).where(
            BaselineLabel.target_type == "function",
            BaselineLabel.target_id == entity.id,
        )
    )
    assert label is not None
    assert label.label_type == "new"


def test_adopt_draft_requires_parent(client: TestClient, db: Session):
    """功能草稿采纳不传父级 → 400 `ADOPT_TARGET_INVALID`。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    draft = _draft(db, analysis, chain)
    db.commit()

    response = client.post(
        H.BASE.format(project_id=chain["project"].id)
        + f"/new-drafts/{draft.id}/adopt",
        json={},
        headers=headers,
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "ADOPT_TARGET_INVALID"


def test_adopt_draft_twice_conflicts(client: TestClient, db: Session):
    """已采纳再采纳 → 409 `NEW_DRAFT_NOT_EDITABLE`（不建第二个实体）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])
    module = _module(db, chain)

    draft = _draft(db, analysis, chain, name="退款审核")
    db.commit()
    url = (
        H.BASE.format(project_id=chain["project"].id)
        + f"/new-drafts/{draft.id}/adopt"
    )
    assert client.post(url, json={"parent_id": module.id}, headers=headers).status_code == 200

    response = client.post(url, json={"parent_id": module.id}, headers=headers)

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "NEW_DRAFT_NOT_EDITABLE"
    # 只数**这个模块下**的同名功能——`build_chain` 本来就建过一个「下单」
    total = db.scalar(
        select(func.count())
        .select_from(BaselineFunction)
        .where(
            BaselineFunction.project_id == chain["project"].id,
            BaselineFunction.module_id == module.id,
        )
    )
    assert total == 1


def test_skip_draft_is_idempotent_and_keeps_row(client: TestClient, db: Session):
    """丢弃：状态变 `skipped`，**行不删**；再跳是幂等空操作。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    draft = _draft(db, analysis, chain)
    db.commit()
    url = H.BASE.format(project_id=chain["project"].id) + f"/new-drafts/{draft.id}/skip"

    first = client.post(url, headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "skipped"

    second = client.post(url, headers=headers)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "skipped"

    db.expire_all()
    assert db.get(BaselineNewDraft, draft.id) is not None


# ------------------------------------------- 15.5 期 T257.1：草稿回指结果行


def test_new_drafts_list_exposes_source_match_result_id(
    client: TestClient, db: Session
):
    """**草稿回指结果行**（T257.1）：列表**如实透出**该指针。

    **这是前端详情抽屉的唯一入口**（spec plan §2.7）：抽屉拿它调
    `GET /match-results/{id}` 取原文上下文与 AI 语义补全。

    **两种取值都要覆盖**：
    - **有值**（15.5 之后由匹配结果落下的草稿）→ 原样透出；
    - **为 null**（15.5 之前的存量草稿）→ 透出 `null`，
      前端据此**禁用【详情】按钮**。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    linked = _draft(db, analysis, chain, name="有指针的草稿")
    linked.source_match_result_id = 4242
    legacy = _draft(db, analysis, chain, name="存量草稿")
    db.commit()

    body = client.get(
        f"{_url(chain, analysis)}/new-drafts",
        params={"status": "pending"},
        headers=headers,
    ).json()

    by_name = {item["name"]: item for item in body["items"]}
    assert by_name["有指针的草稿"]["source_match_result_id"] == 4242
    assert by_name["存量草稿"]["source_match_result_id"] is None


def test_update_and_skip_draft_responses_keep_source_match_result_id(
    client: TestClient, db: Session
):
    """**编辑 / 丢弃**的响应也带这个指针（三个响应口径一致）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    draft = _draft(db, analysis, chain)
    draft.source_match_result_id = 77
    db.commit()

    base = H.BASE.format(project_id=chain["project"].id)

    patched = client.patch(
        f"{base}/new-drafts/{draft.id}",
        json={"name": "改过名"},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["source_match_result_id"] == 77

    skipped = client.post(f"{base}/new-drafts/{draft.id}/skip", headers=headers)
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["source_match_result_id"] == 77


# ------------------------------------------------------------------ 权限矩阵


def _all_endpoints(chain: dict, analysis, draft_id: int) -> list[tuple[str, str, dict]]:
    """6 个端点的 (方法, 路径, body) 清单——权限矩阵要逐个打。"""
    base = H.BASE.format(project_id=chain["project"].id)
    analyses = f"{base}/analyses/{analysis.id}"
    return [
        ("GET", f"{analyses}/impact", None),
        ("GET", f"{analyses}/changed-entities", None),
        ("GET", f"{analyses}/new-drafts", None),
        ("PATCH", f"{base}/new-drafts/{draft_id}", {"name": "改名"}),
        ("POST", f"{base}/new-drafts/{draft_id}/adopt", {"parent_id": None}),
        ("POST", f"{base}/new-drafts/{draft_id}/skip", None),
    ]


def test_ac_313_guest_rejected_on_every_endpoint(client: TestClient, db: Session):
    """AC-313：访客访问**每一个**波及分析端点都 403 `GUEST_NOT_ALLOWED`。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")
    draft = _draft(db, analysis, chain)
    db.commit()

    headers = H.login(client, guest)
    for method, path, body in _all_endpoints(chain, analysis, draft.id):
        response = client.request(method, path, json=body, headers=headers)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["code"] == "GUEST_NOT_ALLOWED", (method, path)

    # 访客的请求**没有**改到任何数据
    db.expire_all()
    assert db.get(BaselineNewDraft, draft.id).status == "pending"


def test_permission_matrix_on_every_endpoint(client: TestClient, db: Session):
    """权限矩阵：管理员 / 普通成员 / 访客 / 非成员 × 6 个端点。

    **权限判定必须在资源存在性判定之前**：草稿 id 用**真实存在**的那条，
    否则写端点会先撞 404（资源不存在），测不出「权限判定顺序」这回事。
    """
    chain = _chain(db)
    analysis = _analysis(db, chain)
    draft = _draft(db, analysis, chain)
    db.commit()

    member = H.make_user(db)
    guest = H.make_user(db)
    outsider = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    H.add_member(db, chain["project"], guest, "guest")
    headers = H.login(client, chain["admin"])
    member_headers = H.login(client, member)
    guest_headers = H.login(client, guest)
    outsider_headers = H.login(client, outsider)

    for method, path, body in _all_endpoints(chain, analysis, draft.id):
        # 管理员 / 普通成员：不该被权限拒（写端点可能因业务约束失败，
        # 但不能是 403 / 404）
        for role_headers in (headers, member_headers):
            response = client.request(method, path, json=body, headers=role_headers)
            assert response.status_code != 403, (method, path, response.text)
            assert response.status_code != 404, (method, path, response.text)

        # 访客：403 GUEST_NOT_ALLOWED
        response = client.request(method, path, json=body, headers=guest_headers)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["code"] == "GUEST_NOT_ALLOWED", (method, path)

        # 非成员：403 NOT_PROJECT_MEMBER
        response = client.request(method, path, json=body, headers=outsider_headers)
        assert response.status_code == 403, (method, path, response.text)
        assert response.json()["code"] == "NOT_PROJECT_MEMBER", (method, path)


def test_member_can_edit_draft(client: TestClient, db: Session):
    """普通成员也能编辑 / 采纳 / 丢弃草稿（spec §3.6）。"""
    chain = _chain(db)
    analysis = _analysis(db, chain)
    module = _module(db, chain)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")
    headers = H.login(client, member)

    draft = _draft(db, analysis, chain, name="退款审核")
    db.commit()
    base = H.BASE.format(project_id=chain["project"].id)

    edited = client.patch(
        f"{base}/new-drafts/{draft.id}", json={"name": "退款审核流程"}, headers=headers
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "退款审核流程"

    adopted = client.post(
        f"{base}/new-drafts/{draft.id}/adopt",
        json={"parent_id": module.id},
        headers=headers,
    )
    assert adopted.status_code == 200, adopted.text
    assert adopted.json()["status"] == "adopted"


def test_analysis_not_found(client: TestClient, db: Session):
    """分析不存在 → 404 `INCREMENTAL_ANALYSIS_NOT_FOUND`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.get(
        H.BASE.format(project_id=chain["project"].id) + "/analyses/999999/impact",
        headers=headers,
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"
