"""19 期 T320 · 既有 17-1 / 17-7：`graph_path` 落点解耦。

根因链（15.6 期技术债第 3 条）：
`expand_scope` 的扩散路径**排除根章自己**（`path_for(root)` 恒 `None`），
而结果行的 `root_chapter_id` **恒是分析根** → `graph_path` / `hop_confidence`
在真实链路上恒 `NULL`（全表 653 行实测）。

本期口径（**不改 `expand_scope` 的扩散路径规则**）：
- **实体归属章**（`entity.chapter_id` / `entity_chapter_id`）与**传导链落点**分开：
  证据（`diff_excerpt`）、原文上下文、新增草稿溯源仍用归属章；
- 直接命中根章的行**仍落归属章**（`graph_path` / `hop_confidence` 为 `None`）；
- 变更 / 受影响类再为每个**扩散命中章**各落一行：
  `root_chapter_id` = 命中章，`graph_path` = 命中章的传导链（含根到命中章的有序章 id），
  `hop_confidence[i].chapter_id == graph_path[i]`（逐位对齐）；
- 断链（命中章在本版本查不到）/ 图快照缺失 → 降级不阻断（只留直接命中根章的行）；
- **章节维度读侧**（主表章节筛选 / 章节树类别聚合 / 章节标题）统一按行落点（命中章）读。
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental import service as inc_service
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.chapter_link import DocumentChapterLink
from app.models.incremental import IncrementalMatchResult
from tests.incremental import helpers as H

ROOT_TEXT = "账号密码登录。"


def _link(
    db: Session,
    chain: dict,
    from_chapter,
    to_chapter,
    *,
    confidence: str = "0.90",
) -> DocumentChapterLink:
    """一条已生效的引用边（`references` + `approved`），建分析时会被绑进目标图快照。"""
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


def _create_analysis(
    client, chain: dict, *, roots: list[int]
) -> int:
    headers = H.login(client, chain["admin"])
    response = client.post(
        H.BASE.format(project_id=chain["project"].id) + "/match-analyses",
        json={
            "baseline_revision_id": chain["revision"].id,
            "chapter_ids": roots,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return int(response.json()["analysis_id"])


def _run_match(db: Session, chain: dict, analysis_id: int, *, payload: dict):
    from app.llm.mock import MockProvider

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    return inc_service.execute_match_run(
        db,
        analysis=analysis,
        provider=MockProvider(queue=[json.dumps(payload, ensure_ascii=False)]),
    )


def _modify_payload(function_id: int) -> dict:
    return {
        "match": "modify",
        "matched_target_type": "function",
        "matched_target_id": function_id,
        "impact_level": "low",
        "confidence": 0.9,
        "reasons": ["同一功能"],
    }


def _new_payload() -> dict:
    return {
        "match": "null",
        "impact_level": "none",
        "confidence": 0.8,
        "reasons": ["全新功能"],
    }


def _active_rows(db: Session, analysis_id: int) -> list[IncrementalMatchResult]:
    db.expire_all()
    return list(
        db.scalars(
            select(IncrementalMatchResult)
            .where(
                IncrementalMatchResult.analysis_id == analysis_id,
                IncrementalMatchResult.status == "active",
            )
            .order_by(IncrementalMatchResult.id)
        )
    )


# ------------------------------------------------ match_scope：取命中章（规则不变）


def test_t320_hit_chapters_for_root_uses_existing_paths_rules(
    client, db: Session
) -> None:
    """`expand_scope` 规则不变：根自己仍不在 paths；新增方法只按既有链归属到根。"""
    chain = H.build_chain(
        db,
        chapters=[("1 登录", ROOT_TEXT), ("2 引用章", "关联说明")],
    )
    root_chapter = chain["chapters"][0]
    hit_chapter = chain["chapters"][1]
    _link(db, chain, root_chapter, hit_chapter, confidence="0.90")
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    scope = inc_service.match_scope.expand_scope(
        db,
        target_graph_snapshot_id=analysis.target_graph_snapshot_id,
        root_chapter_ids=[root_chapter.id],
    )

    # 既有扩散规则（排除根章自己）一字不动
    assert scope.path_for(root_chapter.id) is None
    assert scope.hops_for(root_chapter.id) is None
    # 命中章（chain[0] == 根）可由新方法取出，链与逐跳仍走既有 path_for / hops_for
    assert scope.hit_chapters_for_root(root_chapter.id) == (hit_chapter.id,)
    assert scope.path_for(hit_chapter.id) == (root_chapter.id, hit_chapter.id)
    hops = scope.hops_for(hit_chapter.id)
    assert hops is not None
    assert [item["chapter_id"] for item in hops] == list(scope.path_for(hit_chapter.id))
    # 无关根 → 无命中章
    assert scope.hit_chapters_for_root(999999) == ()


# ------------------------------------------------ 下游命中章：落点 + 链 + 逐跳对齐


def test_t320_downstream_hit_chapter_lands_row_with_chain(client, db: Session) -> None:
    """下游命中章的结果行 `root_chapter_id` == 命中章，`graph_path` 非空且逐跳对齐。"""
    chain = H.build_chain(
        db,
        chapters=[("1 登录", ROOT_TEXT), ("2 引用章", "关联说明")],
    )
    function = chain["structure"]["function"]
    root_chapter = chain["chapters"][0]
    hit_chapter = chain["chapters"][1]
    _link(db, chain, root_chapter, hit_chapter, confidence="0.90")
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    rows = _active_rows(db, analysis_id)
    assert len(rows) == 2, f"直接命中根章 1 行 + 扩散命中章 1 行：{[r.root_chapter_id for r in rows]}"

    root_row = next(row for row in rows if row.root_chapter_id == root_chapter.id)
    assert root_row.graph_path is None
    assert root_row.hop_confidence is None
    assert root_row.diff_excerpt is not None, "直接命中根章的行仍带归属章证据"

    hit_row = next(row for row in rows if row.root_chapter_id == hit_chapter.id)
    assert hit_row.entity_name == root_row.entity_name
    assert hit_row.category == "changed"
    assert hit_row.graph_path == [root_chapter.id, hit_chapter.id]
    assert hit_row.hop_confidence is not None
    assert len(hit_row.hop_confidence) == len(hit_row.graph_path)
    assert [item["chapter_id"] for item in hit_row.hop_confidence] == hit_row.graph_path
    assert hit_row.hop_confidence[0]["confidence"] == 1.0
    assert hit_row.hop_confidence[1]["confidence"] == 0.9
    assert {item["direction"] for item in hit_row.hop_confidence} == {"downstream"}
    # 证据 / 原文上下文仍取实体归属章（不是命中章的正文）
    assert hit_row.diff_excerpt == root_row.diff_excerpt
    assert hit_row.context_text == root_row.context_text


# ------------------------------------------------ 上游命中章：链是「引用方 → 根」


def test_t320_upstream_hit_chapter_lands_row_with_chain(client, db: Session) -> None:
    """上游命中章：落点 = 引用方章，链方向「引用方 → 根」，逐跳跟着翻且对齐。"""
    chain = H.build_chain(
        db,
        chapters=[("1 登录", ROOT_TEXT), ("2 引用方", "引用方正文")],
    )
    function = chain["structure"]["function"]
    root_chapter = chain["chapters"][0]
    referrer = chain["chapters"][1]
    _link(db, chain, referrer, root_chapter, confidence="0.80")
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    rows = _active_rows(db, analysis_id)
    assert {row.root_chapter_id for row in rows} == {root_chapter.id, referrer.id}
    hit_row = next(row for row in rows if row.root_chapter_id == referrer.id)
    assert hit_row.graph_path == [referrer.id, root_chapter.id], "上游链是事实方向「引用方 → 根」"
    assert hit_row.hop_confidence is not None
    assert [item["chapter_id"] for item in hit_row.hop_confidence] == hit_row.graph_path
    assert hit_row.hop_confidence[0]["confidence"] == 0.8
    assert hit_row.hop_confidence[-1]["confidence"] == 1.0
    assert {item["direction"] for item in hit_row.hop_confidence} == {"upstream"}


# ------------------------------------------------ 多跳 / 多命中：顺序确定 + 含根


def test_t320_multi_hop_hits_ordered_and_direct_root_row_kept(
    client, db: Session
) -> None:
    """根 → 1 跳 → 2 跳：每个命中章各落一行；链含根到命中章有序 id；直接命中根章行仍在。"""
    chain = H.build_chain(
        db,
        chapters=[
            ("1 登录", ROOT_TEXT),
            ("2 一跳章", "一跳正文"),
            ("3 两跳章", "两跳正文"),
        ],
    )
    function = chain["structure"]["function"]
    root_chapter, hop1, hop2 = chain["chapters"]
    _link(db, chain, root_chapter, hop1, confidence="0.90")
    _link(db, chain, hop1, hop2, confidence="0.80")
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    rows = _active_rows(db, analysis_id)
    # 确定性顺序：直接命中根章 → 命中章按（跳数、章节 id）升序
    assert [row.root_chapter_id for row in rows] == [
        root_chapter.id,
        hop1.id,
        hop2.id,
    ]
    assert rows[0].graph_path is None
    assert rows[1].graph_path == [root_chapter.id, hop1.id]
    assert rows[2].graph_path == [root_chapter.id, hop1.id, hop2.id]
    for row in rows[1:]:
        assert row.hop_confidence is not None
        assert [item["chapter_id"] for item in row.hop_confidence] == row.graph_path
        assert row.hop_confidence[0]["confidence"] == 1.0
        assert {item["direction"] for item in row.hop_confidence} == {"downstream"}
    # 两跳末位 = 连乘值 0.90 × 0.80
    assert rows[2].hop_confidence[-1]["confidence"] == pytest.approx(0.72)


# ------------------------------------------------ 无扩散 / 降级：直接命中根章仍正确


def test_t320_no_diffusion_keeps_direct_root_rows(client, db: Session) -> None:
    """无扩散场景：只有直接命中根章的行，`graph_path` / `hop_confidence` 都是 `None`。"""
    chain = H.build_chain(db, chapters=[("1 登录", ROOT_TEXT)])
    function = chain["structure"]["function"]
    root_chapter = chain["chapters"][0]
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    rows = _active_rows(db, analysis_id)
    assert len(rows) == 1
    assert rows[0].root_chapter_id == root_chapter.id
    assert rows[0].graph_path is None
    assert rows[0].hop_confidence is None


def test_t320_new_category_stays_on_entity_chapter_without_fanout(
    client, db: Session
) -> None:
    """新增类不展开扩散落点（影响等级恒 none），且草稿溯源仍取实体归属章。"""
    chain = H.build_chain(
        db,
        chapters=[("1 登录", ROOT_TEXT), ("2 引用章", "关联说明")],
    )
    root_chapter = chain["chapters"][0]
    hit_chapter = chain["chapters"][1]
    _link(db, chain, root_chapter, hit_chapter, confidence="0.90")
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    _run_match(db, chain, analysis_id, payload=_new_payload())

    rows = _active_rows(db, analysis_id)
    assert len(rows) == 1, "新增类不生成扩散命中章行（避免同一新增实体多份草稿）"
    assert rows[0].root_chapter_id == root_chapter.id
    assert rows[0].category == "new"
    assert rows[0].graph_path is None

    draft = db.scalar(
        select(BaselineNewDraft).where(BaselineNewDraft.analysis_id == analysis_id)
    )
    assert draft is not None
    assert draft.source_chapter_id == root_chapter.id, "草稿溯源取实体归属章"


def test_t320_broken_hit_chapter_is_skipped(client, db: Session, monkeypatch) -> None:
    """断链降级：扩散命中章在本版本查不到 → 跳过该落点行，只留直接命中根章行（不撞外键）。"""
    chain = H.build_chain(db, chapters=[("1 登录", ROOT_TEXT)])
    function = chain["structure"]["function"]
    root_chapter = chain["chapters"][0]
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    original = inc_service.match_scope.expand_scope

    def _fake_expand_scope(session, **kwargs):
        scope = original(session, **kwargs)
        object.__setattr__(
            scope,
            "downstream_paths",
            {999999: (root_chapter.id, 999999)},
        )
        object.__setattr__(
            scope,
            "downstream_hops",
            {
                999999: (
                    {
                        "chapter_id": root_chapter.id,
                        "confidence": Decimal("1.0"),
                        "direction": "downstream",
                    },
                    {
                        "chapter_id": 999999,
                        "confidence": Decimal("0.80"),
                        "direction": "downstream",
                    },
                )
            },
        )
        return scope

    monkeypatch.setattr(inc_service.match_scope, "expand_scope", _fake_expand_scope)

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    rows = _active_rows(db, analysis_id)
    assert len(rows) == 1, "断链命中章不落行（降级不阻断、不撞 fk_imatchresults_chapter）"
    assert rows[0].root_chapter_id == root_chapter.id
    assert rows[0].graph_path is None


def test_t320_missing_snapshot_degrades_to_root_rows(client, db: Session) -> None:
    """图快照缺失（降级）：只跑 Diff，不扩散 → 只有直接命中根章的行。"""
    chain = H.build_chain(db, chapters=[("1 登录", ROOT_TEXT)])
    function = chain["structure"]["function"]
    root_chapter = chain["chapters"][0]
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])
    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    analysis.target_graph_snapshot_id = None
    db.flush()

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    rows = _active_rows(db, analysis_id)
    assert len(rows) == 1
    assert rows[0].root_chapter_id == root_chapter.id
    assert rows[0].graph_path is None
    assert analysis.stats["match_graph_snapshot_missing"] is True


# ------------------------------------------------ 章节维度读侧意图（影响面回归）


def test_t320_chapter_dimension_queries_follow_hit_chapter(
    client, db: Session
) -> None:
    """章节维度查询 / 聚合 / 标题统一按「行落点（命中章）」读：意图 = 该章有哪些结果行。

    - `list_match_results(chapter_id=命中章)` → 命中章落点行（带传导链）；
    - `list_match_results(chapter_id=根章)` → 直接命中根章行（无传导链）；
    - `scope-tree` 章节树：根章与命中章各自的类别聚合都出现 `changed`。
    """
    chain = H.build_chain(
        db,
        chapters=[("1 登录", ROOT_TEXT), ("2 引用章", "关联说明")],
    )
    function = chain["structure"]["function"]
    root_chapter = chain["chapters"][0]
    hit_chapter = chain["chapters"][1]
    _link(db, chain, root_chapter, hit_chapter, confidence="0.90")
    analysis_id = _create_analysis(client, chain, roots=[root_chapter.id])

    _run_match(db, chain, analysis_id, payload=_modify_payload(function.id))

    hit_page = inc_service.list_match_results(
        db,
        project_id=chain["project"].id,
        analysis_id=analysis_id,
        chapter_id=hit_chapter.id,
    )
    assert hit_page["total"] == 1
    hit_item = hit_page["items"][0]
    assert hit_item["root_chapter_id"] == hit_chapter.id
    assert hit_item["root_chapter_title"] == hit_chapter.title
    assert hit_item["graph_path"] == [root_chapter.id, hit_chapter.id]

    root_page = inc_service.list_match_results(
        db,
        project_id=chain["project"].id,
        analysis_id=analysis_id,
        chapter_id=root_chapter.id,
    )
    assert root_page["total"] == 1
    root_item = root_page["items"][0]
    assert root_item["root_chapter_title"] == root_chapter.title
    assert root_item["graph_path"] is None

    tree = inc_service.get_match_scope_tree(
        db,
        project_id=chain["project"].id,
        analysis_id=analysis_id,
    )

    def _flatten(nodes: list[dict]) -> dict[int, dict]:
        out: dict[int, dict] = {}
        for node in nodes:
            out[int(node["id"])] = node
            out.update(_flatten(node.get("children") or []))
        return out

    by_id = _flatten(tree["chapters"])
    assert "changed" in by_id[root_chapter.id]["categories"]
    assert "changed" in by_id[hit_chapter.id]["categories"]
    # 扩散徽标仍按既有 scope 计算（命中章 = 下游 1 跳）
    assert by_id[hit_chapter.id]["direction"] == "downstream"
    assert by_id[hit_chapter.id]["hops"] == 1
