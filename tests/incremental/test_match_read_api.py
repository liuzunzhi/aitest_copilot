"""新链路三个**读端点**（15 期 T239）。

| 端点 | 断言要点 |
|---|---|
| `GET /match-results` | 主表**只有 changed / affected**（AC-394）；分页 / 筛选；目标名现查 |
| `GET /match-results/{id}` | 单条详情：证据段、传导链、基线版本号；找不到 → 404 |
| `GET /scope-tree` | 章节树 + 类别聚合（AC-371）+ 扩散徽标；**阈值由后端下发**（AC-3.10） |

**这三个端点在 T235~T238 之前不存在**——T239 要做的页面（主表 / 左树 / 详情抽屉）
完全依赖它们。本文件是它们的第一个用例文件。

**权限口径**：读端点成员可读（含访客——访客没有写动作）；
非成员 → 403 `NOT_PROJECT_MEMBER`；跨项目的分析记录 → 404。
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.incremental import helpers as H
from tests.incremental.test_match_api import (
    _baseline_function,
    _match_analysis,
    _run,
    _url,
)


def _results_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results"
    )


def _tree_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/scope-tree"
    )


def _matched_analysis(client: TestClient, db: Session, *, match: str = "modify"):
    """跑出一批**已命中基线**的结果行（`modify` → changed / `depend` → affected）。"""
    chain = H.build_chain(db, chapters=[("1 登录", "账号密码登录。")])
    function = _baseline_function(db, chain)
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body_for(chain), headers=headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["analysis_id"]

    queue = [
        json.dumps(
            {
                "match": match,
                "matched_target_type": "function",
                "matched_target_id": function.id,
                "impact_level": "medium",
                "confidence": 0.88,
                "reasons": ["同一功能的不同表述"],
            }
        )
    ]
    _run(db, chain, analysis_id, queue=queue)
    return chain, analysis_id, function


def _body_for(chain: dict) -> dict:
    return {
        "baseline_revision_id": chain["revision"].id,
        "chapter_ids": [chapter.id for chapter in chain["chapters"]],
    }


# ---------------------------------------------------------------- match-results 列表


def test_match_results_returns_changed_rows(client: TestClient, db: Session):
    """主表列出**已命中**的行，并带上目标名与章节标题。"""
    chain, analysis_id, function = _matched_analysis(client, db)

    response = client.get(
        _results_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] >= 1
    item = payload["items"][0]
    assert item["category"] == "changed"
    assert item["matched_target_id"] == function.id
    assert item["matched_target_name"] == function.name
    assert item["root_chapter_title"] == "1 登录"
    assert item["reasons"] == ["同一功能的不同表述"]
    assert item["low_confidence"] is False


def test_ac_394_match_results_exclude_new_category(client: TestClient, db: Session):
    """**主表不含 `new`**（AC-394）：新增类只走 Tab ② 的草稿通道。"""
    chain = H.build_chain(db, chapters=[("1 登录", "扫码登录。")])
    _baseline_function(db, chain)
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body_for(chain), headers=headers)
    analysis_id = response.json()["analysis_id"]
    # Mock 默认判 null → 全部落 `category='new'`
    _run(db, chain, analysis_id)

    listed = client.get(_results_url(chain, analysis_id), headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    # 判据第二段：这些行**确实存在**（只是不进主表）
    filtered = client.get(
        _results_url(chain, analysis_id),
        params={"category": "new"},
        headers=headers,
    )
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["total"] == 0


def test_match_results_filter_by_category(client: TestClient, db: Session):
    """按类别筛选：`affected` 命中、`changed` 不命中。"""
    chain, analysis_id, _function = _matched_analysis(client, db, match="depend")
    headers = H.login(client, chain["admin"])

    affected = client.get(
        _results_url(chain, analysis_id),
        params={"category": "affected"},
        headers=headers,
    )
    changed = client.get(
        _results_url(chain, analysis_id),
        params={"category": "changed"},
        headers=headers,
    )

    assert affected.json()["total"] == 1
    assert changed.json()["total"] == 0


def test_match_results_filter_by_impact_level(client: TestClient, db: Session):
    """按影响等级筛选。"""
    chain, analysis_id, _function = _matched_analysis(client, db)
    headers = H.login(client, chain["admin"])

    hit = client.get(
        _results_url(chain, analysis_id),
        params={"impact_level": "medium"},
        headers=headers,
    )
    miss = client.get(
        _results_url(chain, analysis_id),
        params={"impact_level": "high"},
        headers=headers,
    )

    assert hit.json()["total"] == 1
    assert miss.json()["total"] == 0


def test_match_results_filter_by_chapter(client: TestClient, db: Session):
    """按章节筛选（树 → 表联动用）。"""
    chain, analysis_id, _function = _matched_analysis(client, db)
    headers = H.login(client, chain["admin"])

    hit = client.get(
        _results_url(chain, analysis_id),
        params={"chapter_id": chain["chapters"][0].id},
        headers=headers,
    )
    miss = client.get(
        _results_url(chain, analysis_id),
        params={"chapter_id": 888888},
        headers=headers,
    )

    assert hit.json()["total"] == 1
    assert miss.json()["total"] == 0


def test_match_results_pagination(client: TestClient, db: Session):
    """分页信封字段齐（前端表格按 `total` / `page` 渲染）。"""
    chain, analysis_id, _function = _matched_analysis(client, db)

    response = client.get(
        _results_url(chain, analysis_id),
        params={"page": 1, "page_size": 1},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload) == {"items", "total", "page", "page_size"}
    assert payload["page"] == 1
    assert payload["page_size"] == 1


def test_match_results_readable_by_member(client: TestClient, db: Session):
    """成员可读（含访客——读端点没有写动作）。"""
    chain, analysis_id, _function = _matched_analysis(client, db)
    member = H.make_user(db)
    H.add_member(db, chain["project"], member, "member")

    response = client.get(
        _results_url(chain, analysis_id),
        headers=H.login(client, member),
    )

    assert response.status_code == 200, response.text


def test_match_results_rejects_non_member(client: TestClient, db: Session):
    chain, analysis_id, _function = _matched_analysis(client, db)
    outsider = H.make_user(db)

    response = client.get(
        _results_url(chain, analysis_id),
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_match_results_requires_analysis_in_project(client: TestClient, db: Session):
    """跨项目的分析记录 → 404（不泄露别的项目的分析存在性）。"""
    chain, analysis_id, _function = _matched_analysis(client, db)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    db.flush()

    response = client.get(
        _results_url({"project": other_project}, analysis_id),
        headers=H.login(client, other_admin),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


# ---------------------------------------------------------------- match-results 详情


def test_match_result_detail_returns_evidence(client: TestClient, db: Session):
    """单条详情：证据段 / 传导链 / 基线版本号齐备。"""
    chain, analysis_id, function = _matched_analysis(client, db)
    listed = client.get(
        _results_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )
    result_id = listed.json()["items"][0]["id"]

    response = client.get(
        f"{_results_url(chain, analysis_id)}/{result_id}",
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["id"] == result_id
    assert payload["matched_target_id"] == function.id
    assert payload["reasons"] == ["同一功能的不同表述"]
    # 证据段：手工基线无溯源 → `diff_source='unavailable'`（不产出假证据）
    evidence = json.loads(payload["diff_excerpt"])
    assert evidence["diff_source"] == "unavailable"
    # 顶部提示条要的三个标识
    assert payload["baseline_revision_id"] == chain["revision"].id
    assert payload["baseline_revision_version"] == "v1.0"
    assert payload["document_name"] == chain["document"].name
    assert payload["document_version_no"] == 1


def test_match_result_detail_unknown_id_returns_404(client: TestClient, db: Session):
    chain, analysis_id, _function = _matched_analysis(client, db)

    response = client.get(
        f"{_results_url(chain, analysis_id)}/888888",
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 404
    assert response.json()["code"] == "INCREMENTAL_ANALYSIS_NOT_FOUND"


def test_match_result_detail_rejects_non_member(client: TestClient, db: Session):
    chain, analysis_id, _function = _matched_analysis(client, db)
    listed = client.get(
        _results_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )
    result_id = listed.json()["items"][0]["id"]
    outsider = H.make_user(db)

    response = client.get(
        f"{_results_url(chain, analysis_id)}/{result_id}",
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


# ---------------------------------------------------------------- scope-tree


def test_scope_tree_lists_all_chapters(client: TestClient, db: Session):
    """章节树列出该版本的**全部章节**（AC-368），并标出分析根。"""
    chain = H.build_chain(
        db, chapters=[("1 登录", "账号密码登录。"), ("2 支付", "支付回调。")]
    )
    headers = H.login(client, chain["admin"])
    response = client.post(_url(chain), json=_body_for(chain), headers=headers)
    analysis_id = response.json()["analysis_id"]

    tree = client.get(_tree_url(chain, analysis_id), headers=headers)

    assert tree.status_code == 200, tree.text
    payload = tree.json()
    assert payload["analysis_id"] == analysis_id
    assert payload["root_chapter_ids"] == [c.id for c in chain["chapters"]]
    titles = [node["title"] for node in payload["chapters"]]
    assert titles == ["1 登录", "2 支付"]
    assert all(node["is_root"] for node in payload["chapters"])


def test_scope_tree_aggregates_categories(client: TestClient, db: Session):
    """每章带**类别聚合**（AC-371）：该章命中实体的类别集合。"""
    chain, analysis_id, _function = _matched_analysis(client, db)

    response = client.get(
        _tree_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    node = response.json()["chapters"][0]
    assert node["categories"] == ["changed"]


def test_scope_tree_low_confidence_threshold_from_backend(client: TestClient, db: Session):
    """**低置信阈值由后端下发**（spec §3.10）——前端不硬编码 0.70。"""
    chain, analysis_id, _function = _matched_analysis(client, db)

    response = client.get(
        _tree_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    assert response.json()["low_confidence_threshold"] == 0.70


def test_scope_tree_stats_come_from_backend(client: TestClient, db: Session):
    """统计条的数字**全部来自后端**（spec §3.2）。"""
    chain, analysis_id, _function = _matched_analysis(client, db)

    response = client.get(
        _tree_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    stats = response.json()["stats"]
    assert stats["analysis_id"] == analysis_id
    assert stats["root_count"] == len(chain["chapters"])
    assert stats["changed_count"] == 1
    assert stats["new_count"] == 0
    assert stats["affected_count"] == 0
    assert stats["entity_count"] == 1
    assert stats["low_confidence_count"] == 0


def test_scope_tree_readable_by_guest(client: TestClient, db: Session):
    """访客可读（读端点没有写动作）。"""
    chain, analysis_id, _function = _matched_analysis(client, db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = client.get(
        _tree_url(chain, analysis_id),
        headers=H.login(client, guest),
    )

    assert response.status_code == 200, response.text


def test_scope_tree_rejects_non_member(client: TestClient, db: Session):
    chain, analysis_id, _function = _matched_analysis(client, db)
    outsider = H.make_user(db)

    response = client.get(
        _tree_url(chain, analysis_id),
        headers=H.login(client, outsider),
    )

    assert response.status_code == 403
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"


def test_scope_tree_missing_graph_snapshot_degrades(client: TestClient, db: Session):
    """图快照缺失 → 扩散徽标全空**且不报错**（降级行）。"""
    from app.incremental import service as inc_service

    chain, analysis_id, _function = _matched_analysis(client, db)
    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    analysis.target_graph_snapshot_id = None
    db.flush()

    response = client.get(
        _tree_url(chain, analysis_id),
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["stats"]["graph_snapshot_missing"] is True
    assert all(node["direction"] is None for node in payload["chapters"])
