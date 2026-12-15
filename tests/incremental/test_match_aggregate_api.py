"""累加视图端点（15.5 期 T249 · AC-409 ~ AC-412、AC-415、AC-431 / AC-432）。

| 断言 | 要点 |
|---|---|
| AC-409 | 同实体在 B1 / B2 各一条 → 累加视图**只返回 1 行**，字段取 **B2**（最新） |
| AC-410 | 每行带 `source_document_name` / `source_chapter_title`；`batches` 按 `batch_no` 升序、含 `analysis_id` / `category` |
| AC-411 | 3 批 15 行（含 `new`）→ 去重后代表行是 `changed/affected` 的 **7** 个 → `total=7`、`page_size=5` 时第 2 页 **2** 行（**排名在全类别上做，展示过滤与分页在其后**） |
| AC-412 | B1=changed、B2=new → 该实体**不进 `items`**；`deduped_from` 仍**含 B2 那一行**；B3 改判回 changed → 轨迹可读 `B1 变更 → B2 新增 → B3 变更` |
| AC-415 | 查询前后 `incremental_match_results` 的**行数与 status 完全不变**（聚合只读） |
| AC-431 | 访客 → 403 `GUEST_NOT_ALLOWED`；非成员 → 403 `NOT_PROJECT_MEMBER`（先判成员、再判访客） |
| AC-432 | 跨项目 `document_version_id` → 404 `DOCUMENT_NOT_FOUND`；跨项目 `baseline_revision_id` → 400 `BASELINE_REVISION_REQUIRED`；**两个都不传 → 200** |

**AC-411 的造数是「3 批 15 行」**：故意让行数多于实体数，且**掺入 `new` 行**
——只有这样才能同时钉住「分页在展示过滤之后」与「`new` 参与排名」。
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.models.incremental import IncrementalMatchResult
from tests.incremental import helpers as H
from tests.incremental.test_match_api import _body, _chain, _url

CHAPTERS = [
    ("1 登录", "账号密码登录。"),
    ("2 支付", "支付回调处理。"),
]


def _agg_url(chain: dict) -> str:
    return H.BASE.format(project_id=chain["project"].id) + "/match-aggregate"


def _seed_row(
    db: Session,
    chain: dict,
    analysis_id: int,
    *,
    entity_name: str,
    category: str = "changed",
    impact_level: str = "medium",
    confidence: str = "0.90",
    entity_type: str = "function",
    matched_target_id: int | None = None,
) -> None:
    """造一条匹配结果行（`status='active'`）。

    **`matched_target_id` 默认空**：新增类（`new`）本就没有匹配目标。
    """
    db.add(
        IncrementalMatchResult(
            analysis_id=analysis_id,
            root_chapter_id=chain["chapters"][0].id,
            entity_type=entity_type,
            entity_name=entity_name,
            matched_target_type=(
                "function" if matched_target_id is not None else None
            ),
            matched_target_id=matched_target_id,
            category=category,
            impact_level=impact_level,
            confidence=Decimal(confidence),
            reasons=["造数"],
            status="active",
        )
    )
    db.flush()


def _make_batches(client: TestClient, db: Session, chain: dict, count: int) -> list[int]:
    """建 `count` 个批次（走真实接口 → `template_id` 正确）。

    **必须走接口**：直接 INSERT 分析记录要自己填 `template_id`，
    填错就把「非匹配模板批次」混进来了（AC-408 的教训）。
    """
    headers = H.login(client, chain["admin"])
    ids: list[int] = []
    for _ in range(count):
        response = client.post(_url(chain), json=_body(chain), headers=headers)
        assert response.status_code == 201, response.text
        ids.append(response.json()["analysis_id"])
    return ids


# ---------------------------------------------------------------- AC-409 去重取最新


def test_ac_409_aggregate_dedupes_and_takes_latest(client: TestClient, db: Session):
    """AC-409：同一实体在 B1 / B2 各一条 → **只返回 1 行**，字段取 B2。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)

    _seed_row(
        db, chain, b1,
        entity_name="回收站列表", category="changed", impact_level="low",
        confidence="0.60",
    )
    _seed_row(
        db, chain, b2,
        entity_name="回收站列表", category="affected", impact_level="high",
        confidence="0.96",
    )

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 1, payload
    assert len(payload["items"]) == 1

    row = payload["items"][0]
    # **字段全部取 B2（最新批次）**。
    assert row["category"] == "affected", row
    assert row["impact_level"] == "high", row
    assert row["confidence"] == pytest.approx(0.96), row
    assert row["latest_analysis_id"] == b2, row
    assert row["batch_count"] == 2, row
    print(f"[断言] AC-409：1 行 · category={row['category']} · 取自 B2={b2}")


# ---------------------------------------------------------------- AC-410 来源与轨迹


def test_ac_410_aggregate_carries_source_and_batches(client: TestClient, db: Session):
    """AC-410：行带文档名 / 章节标题；`batches` 按 `batch_no` 升序。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)

    _seed_row(db, chain, b1, entity_name="回收站列表", category="changed")
    _seed_row(db, chain, b2, entity_name="回收站列表", category="affected")

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    row = response.json()["items"][0]

    assert row["source_document_name"] == chain["document"].name, row
    assert row["source_chapter_title"] == chain["chapters"][0].title, row
    assert row["source_document_version_id"] == chain["version"].id, row
    # **来源版本标签**（D8）：`V{version_no}`。
    assert row["source_document_version_label"] == "V1", row

    traces = row["batches"]
    assert len(traces) == 2, traces
    # **按 `batch_no` 升序**（B1 → B2）。
    assert [t["batch_no"] for t in traces] == [1, 2], traces
    assert [t["analysis_id"] for t in traces] == [b1, b2], traces
    assert [t["category"] for t in traces] == ["changed", "affected"], traces
    print(f"[断言] AC-410：来源文档/章节/版本标签齐 · 轨迹 {traces}")


# ---------------------------------------------------------------- AC-411 分页在展示过滤后


def test_ac_411_aggregate_paginates_after_display_filter(
    client: TestClient, db: Session
):
    """AC-411：3 批 **15 行**（含 `new`）→ 去重后代表行是 `changed/affected` 的
    **7 个** → `total=7`、`page_size=5` 时第 2 页 **2** 行。

    **这是 AC-411 的核心**：分页必须在**展示过滤之后**，
    且排名必须在**全类别**上做（`new` 参与排名）。

    **造数账（原始 15 行 → 8 个去重实体 → 7 个进 items）**：

    | 实体 | B1 | B2 | B3 | 行数 | 最新判定 | 进 items |
    |---|---|---|---|---|---|---|
    | E1 | changed | changed | changed | 3 | changed | ✅ |
    | E2 | changed | changed | changed | 3 | changed | ✅ |
    | E3 | changed | changed | changed | 3 | changed | ✅ |
    | E4 | changed | changed | — | 2 | changed | ✅ |
    | E5 | changed | — | — | 1 | changed | ✅ |
    | E6 | changed | — | — | 1 | changed | ✅ |
    | E7 | changed | — | — | 1 | changed | ✅ |
    | N1 | — | — | **new** | 1 | new | ❌（走 Tab ②） |

    合计 **15 行**、8 个去重实体、**7 个**代表行是 `changed/affected`。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2, b3 = _make_batches(client, db, chain, 3)

    plan = [
        # (实体名, [各批次的 category])
        ("E1", ["changed", "changed", "changed"]),
        ("E2", ["changed", "changed", "changed"]),
        ("E3", ["changed", "changed", "changed"]),
        ("E4", ["changed", "changed", None]),
        ("E5", ["changed", None, None]),
        ("E6", ["changed", None, None]),
        ("E7", ["changed", None, None]),
        ("N1", [None, None, "new"]),
    ]
    batches = [b1, b2, b3]
    rows = 0
    for name, per_batch in plan:
        for analysis_id, category in zip(batches, per_batch):
            if category is None:
                continue
            _seed_row(db, chain, analysis_id, entity_name=name, category=category)
            rows += 1
    assert rows == 15, f"原始行数应为 15，实测 {rows}"

    response = client.get(
        _agg_url(chain), params={"page_size": 5}, headers=headers
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    # **展示过滤后的实体数 = 7**（N1 的代表行是 `new`，被滤掉）。
    assert payload["total"] == 7, payload
    assert len(payload["items"]) == 5, payload
    assert payload["stats"]["deduped_count"] == 7, payload["stats"]
    # **`deduped_from` = 15**（去重前的原始行数，含 `new`）。
    assert payload["stats"]["deduped_from"] == 15, payload["stats"]

    page2 = client.get(
        _agg_url(chain), params={"page_size": 5, "page": 2}, headers=headers
    )
    assert page2.status_code == 200, page2.text
    payload2 = page2.json()
    # **第 2 页 2 行**（7 = 5 + 2）。
    assert len(payload2["items"]) == 2, payload2
    assert payload2["total"] == 7, payload2
    # **两页不重不漏**：第 1 页与第 2 页的实体集合不相交。
    page1_names = {item["entity_name"] for item in payload["items"]}
    page2_names = {item["entity_name"] for item in payload2["items"]}
    assert not (page1_names & page2_names), (page1_names, page2_names)
    assert len(page1_names | page2_names) == 7, page1_names | page2_names
    # **N1（最新=new）不在任何一页里**。
    assert "N1" not in page1_names | page2_names, page1_names | page2_names
    print(
        f"[断言] AC-411：15 原始行 → total=7 · 第1页5行 / 第2页2行 · "
        f"deduped_from=15 · N1 已滤掉"
    )


# ---------------------------------------------------------------- AC-412 new 不进 items


def test_ac_412_latest_new_excluded_but_tracked(client: TestClient, db: Session):
    """AC-412：B1=changed、B2=new → **不进 items**；`deduped_from` 含 B2 那行；
    B3 改判回 changed → 轨迹 `B1 变更 → B2 新增 → B3 变更`。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2, b3 = _make_batches(client, db, chain, 3)

    _seed_row(db, chain, b1, entity_name="回收站列表", category="changed")
    _seed_row(db, chain, b2, entity_name="回收站列表", category="new")
    _seed_row(db, chain, b3, entity_name="回收站列表", category="changed")

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    # **B3 改判回 changed → 进 items**，轨迹含三批。
    assert payload["total"] == 1, payload
    row = payload["items"][0]
    assert row["category"] == "changed", row
    assert row["latest_analysis_id"] == b3, row
    assert [t["category"] for t in row["batches"]] == [
        "changed",
        "new",
        "changed",
    ], row["batches"]
    assert [t["batch_no"] for t in row["batches"]] == [1, 2, 3], row["batches"]
    # **`deduped_from` = 去重前的原始行数**（3 行，含 `new`）。
    assert payload["stats"]["deduped_from"] == 3, payload["stats"]
    print(f"[断言] AC-412：轨迹含 new · deduped_from={payload['stats']['deduped_from']}")


def test_ac_412_latest_new_is_excluded_from_items(client: TestClient, db: Session):
    """AC-412 的**前半**：最新批次判 `new` → 该实体**不进 items**。

    **这是三层口径的 P0-1 关键**（评审 P0-1）：
    范围层若把 `new` 提前滤掉，代表行会退化成「上一批的 changed」——
    主表会显示一条**已经不该存在**的变更。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)

    _seed_row(db, chain, b1, entity_name="回收站列表", category="changed")
    _seed_row(db, chain, b2, entity_name="回收站列表", category="new")

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 0, payload
    assert payload["items"] == [], payload
    # **`deduped_from` 仍含 B2 那一行**（2 行原始数据）。
    assert payload["stats"]["deduped_from"] == 2, payload["stats"]
    assert payload["stats"]["deduped_count"] == 0, payload["stats"]
    print("[断言] AC-412：最新=new → 不进 items，但 deduped_from=2")


# ---------------------------------------------------------------- AC-415 只读


def test_ac_415_aggregate_is_read_only(client: TestClient, db: Session):
    """AC-415：查询前后结果表的**行数与 status 完全不变**。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)

    _seed_row(db, chain, b1, entity_name="回收站列表", category="changed")
    _seed_row(db, chain, b2, entity_name="回收站列表", category="new")
    # **一条已归档行**（`status='archived'`）——聚合**不该**把它算进去。
    db.add(
        IncrementalMatchResult(
            analysis_id=b2,
            root_chapter_id=chain["chapters"][0].id,
            entity_type="function",
            entity_name="归档实体",
            category="changed",
            impact_level="low",
            confidence=Decimal("0.90"),
            reasons=["造数"],
            status="archived",
        )
    )
    db.flush()

    def _snapshot() -> list[tuple[int, int, str]]:
        return [
            (row.id, row.analysis_id, row.status)
            for row in db.scalars(
                select(IncrementalMatchResult).order_by(IncrementalMatchResult.id)
            )
        ]

    before = _snapshot()
    response = client.get(_agg_url(chain), headers=headers)
    assert response.status_code == 200, response.text
    after = _snapshot()

    assert before == after, f"聚合改了结果表：{before} → {after}"
    # **归档行不进聚合**（3 行里只有 2 行 active）。
    payload = response.json()
    assert payload["total"] == 0, payload
    assert payload["stats"]["deduped_from"] == 2, payload["stats"]
    print(f"[断言] AC-415：查询前后快照一致（{len(before)} 行）· 归档行已排除")


# ---------------------------------------------------------------- AC-431 访客


def test_ac_431_aggregate_rejects_guest(client: TestClient, db: Session):
    """AC-431：访客 → 403 `GUEST_NOT_ALLOWED`。"""
    chain = _chain(db)
    guest = H.make_user(db)
    H.add_member(db, chain["project"], guest, "guest")

    response = client.get(_agg_url(chain), headers=H.login(client, guest))

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "GUEST_NOT_ALLOWED"
    print("[断言] AC-431：访客 → 403 GUEST_NOT_ALLOWED")


def test_ac_431_aggregate_non_member_gets_member_error(
    client: TestClient, db: Session
):
    """**非成员**收到 `NOT_PROJECT_MEMBER`（不是访客码）。

    **顺序铁律**：先判成员、再判访客。反了会让非成员收到
    `GUEST_NOT_ALLOWED`，泄露「这项目有访客角色」。
    """
    chain = _chain(db)
    outsider = H.make_user(db)

    response = client.get(_agg_url(chain), headers=H.login(client, outsider))

    assert response.status_code == 403, response.text
    assert response.json()["code"] == "NOT_PROJECT_MEMBER"
    print("[断言] 非成员 → 403 NOT_PROJECT_MEMBER（先判成员、再判访客）")


# ---------------------------------------------------------------- AC-432 跨项目


def test_ac_432_aggregate_without_params_returns_200(client: TestClient, db: Session):
    """AC-432：**两个参数都不传** → 正常返回（**404 不出现**）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    _make_batches(client, db, chain, 1)

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["total"] == 0
    print("[断言] AC-432：不传参数 → 200")


def test_ac_432_aggregate_rejects_cross_project_version(
    client: TestClient, db: Session
):
    """AC-432：另一项目的 `document_version_id` → 404 `DOCUMENT_NOT_FOUND`。"""
    chain = _chain(db)
    other_chain = H.build_chain(db, chapters=CHAPTERS)

    response = client.get(
        _agg_url(chain),
        params={"document_version_id": other_chain["version"].id},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 404, response.text
    assert response.json()["code"] == "DOCUMENT_NOT_FOUND"
    print("[断言] AC-432：跨项目 document_version_id → 404 DOCUMENT_NOT_FOUND")


def test_ac_432_aggregate_rejects_cross_project_revision(
    client: TestClient, db: Session
):
    """AC-432：不属于本项目的 `baseline_revision_id` → 400 `BASELINE_REVISION_REQUIRED`。"""
    chain = _chain(db)
    other_chain = H.build_chain(db, chapters=CHAPTERS)

    response = client.get(
        _agg_url(chain),
        params={"baseline_revision_id": other_chain["revision"].id},
        headers=H.login(client, chain["admin"]),
    )

    assert response.status_code == 400, response.text
    assert response.json()["code"] == "BASELINE_REVISION_REQUIRED"
    print("[断言] AC-432：跨项目 baseline_revision_id → 400 BASELINE_REVISION_REQUIRED")


# ---------------------------------------------------------------- 统计一致性


def test_aggregate_stats_deduped_count_equals_total(client: TestClient, db: Session):
    """**`stats.deduped_count` 必须等于 `total`**（同源口径）。

    不同源就会出现「统计说 7 条、列表翻到第 2 页空了」这种自相矛盾。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)

    _seed_row(db, chain, b1, entity_name="甲", category="changed")
    _seed_row(db, chain, b1, entity_name="乙", category="changed")
    _seed_row(db, chain, b2, entity_name="甲", category="affected")
    _seed_row(db, chain, b2, entity_name="丙", category="new")

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    stats = payload["stats"]
    assert stats["deduped_count"] == payload["total"], (stats, payload["total"])
    assert stats["deduped_count"] == 2, stats
    # **`deduped_from` = 去重前的原始行数**（4 行，含 `new`）。
    assert stats["deduped_from"] == 4, stats
    assert stats["changed_count"] == 1, stats
    assert stats["affected_count"] == 1, stats
    assert stats["batch_count"] == 2, stats
    print(f"[断言] 统计同源：deduped_count={stats['deduped_count']} == total · "
          f"deduped_from={stats['deduped_from']}")


def test_aggregate_batch_no_matches_batches_endpoint(client: TestClient, db: Session):
    """**批次号口径必须与 `/match-batches` 一致**（同一个后端编号）。

    主表写「B2」而下拉里它是第 3 位，用户会以为点错了。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2, b3 = _make_batches(client, db, chain, 3)

    _seed_row(db, chain, b3, entity_name="甲", category="changed")

    agg = client.get(_agg_url(chain), headers=headers)
    assert agg.status_code == 200, agg.text
    trace = agg.json()["items"][0]["batches"][0]

    batches = client.get(
        H.BASE.format(project_id=chain["project"].id) + "/match-batches",
        headers=headers,
    )
    assert batches.status_code == 200, batches.text
    by_id = {
        item["analysis_id"]: item["batch_no"] for item in batches.json()["items"]
    }
    assert by_id[b1] == 1, by_id
    assert by_id[b2] == 2, by_id
    assert by_id[b3] == 3, by_id
    assert trace["batch_no"] == by_id[b3] == 3, (trace, by_id)
    print(f"[断言] 批次号口径一致：累加视图 B{trace['batch_no']} == 批次列表 B{by_id[b3]}")


def test_aggregate_empty_project_returns_empty(client: TestClient, db: Session):
    """没有任何批次 → 200 + 空 items + total=0（**不是 404**）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])

    response = client.get(_agg_url(chain), headers=headers)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["items"] == []
    assert payload["total"] == 0
    assert payload["stats"]["deduped_from"] == 0
    assert payload["stats"]["batch_count"] == 0
    print("[断言] 空聚合：200 + items=[] + total=0")


def test_aggregate_has_no_n_plus_one(client: TestClient, db: Session):
    """**无 N+1**：页大小从 2 增到 12，执行的 SQL 条数**不随之增长**。

    **怎么验**：挂一个 `before_cursor_execute` 探针数 SQL 条数。
    N+1 的表现是「行数 × 每行 1 条」——页越大 SQL 越多。

    **为什么用 2 → 12 而不是 1 → 10**：页大小 1 时可能**碰巧**少触发一条
    批量查询（比如这一页没有需要查名字的行），1 → 10 的差值会被误读成 N+1。
    用「2 → 12」比的是**行数翻 6 倍**时的增量——真 N+1 会差 10 条，
    批量查询则只差常数条。

    **容差 2 条**：允许「多触发一条批量查询」这类常数差。

    **为什么这条重要**：轨迹 / 目标名 / 版本号 / 章节标题都是「按行取值」，
    写成循环查询就会在批次多时把接口拖垮。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)
    # **每行挂不同的基线目标**：目标名查询是最典型的 N+1 点
    #（每个目标一次查询 → 行数越多 SQL 越多）。
    target_ids = [
        H.make_function(
            db,
            chain["project"],
            chain["admin"],
            module_name=f"模块{index}",
            function_name=f"基线{index}",
        )["function"].id
        for index in range(12)
    ]
    for index in range(12):
        _seed_row(
            db,
            chain,
            b1,
            entity_name=f"实体{index}",
            category="changed",
            matched_target_id=target_ids[index],
        )
    # **代表行也要挂目标**：否则某一页可能没有需要查名字的行，
    # 页大小的差值会被误读成 N+1。
    _seed_row(
        db,
        chain,
        b2,
        entity_name="实体0",
        category="affected",
        matched_target_id=target_ids[0],
    )

    engine = db.get_bind().engine
    statements: list[str] = []

    @event.listens_for(engine, "before_cursor_execute")
    def _count(conn, cursor, statement, params, ctx, executemany):  # noqa: ANN001
        statements.append(statement)

    try:
        client.get(_agg_url(chain), params={"page_size": 2}, headers=headers)
        small_page = len(statements)
        statements.clear()
        client.get(_agg_url(chain), params={"page_size": 12}, headers=headers)
        big_page = len(statements)
    finally:
        event.remove(engine, "before_cursor_execute", _count)

    print(f"[探针] page_size=2 → {small_page} 条 SQL / page_size=12 → {big_page} 条")
    # **行数翻 6 倍，SQL 条数只许有常数级增量**。
    assert big_page - small_page <= 2, (
        f"疑似 N+1：page_size=2 → {small_page} 条 SQL，"
        f"page_size=12 → {big_page} 条（增量 {big_page - small_page}）"
    )
    print(
        f"[断言] 无 N+1：page_size=2 → {small_page} 条 / page_size=12 → "
        f"{big_page} 条（增量 {big_page - small_page}）"
    )


def test_aggregate_filters_by_category_and_keyword(
    client: TestClient, db: Session
):
    """筛选参数作用在**代表行**上（③ 展示过滤层）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    b1, b2 = _make_batches(client, db, chain, 2)

    _seed_row(db, chain, b1, entity_name="回收站列表", category="changed")
    _seed_row(db, chain, b1, entity_name="登录方式", category="affected")
    _seed_row(db, chain, b2, entity_name="回收站列表", category="affected")

    affected = client.get(
        _agg_url(chain), params={"category": "affected"}, headers=headers
    )
    assert affected.status_code == 200, affected.text
    payload = affected.json()
    assert payload["total"] == 2, payload
    assert all(item["category"] == "affected" for item in payload["items"]), payload

    keyword = client.get(
        _agg_url(chain), params={"keyword": "回收站"}, headers=headers
    )
    assert keyword.status_code == 200, keyword.text
    payload = keyword.json()
    assert payload["total"] == 1, payload
    assert payload["items"][0]["entity_name"] == "回收站列表", payload
    print("[断言] 筛选（category / keyword）作用在代表行上")
