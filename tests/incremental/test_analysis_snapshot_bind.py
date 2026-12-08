"""分析绑定两个图快照 + 空图降级（14 期 T221-2 · AC-352 / AC-353）。

| AC | 内容 |
|---|---|
| AC-352 | 启动分析 → 分析记录的两个快照列非空；基线图快照与基线记录指向同一 id |
| AC-353 | 基线记录 `graph_snapshot_id IS NULL` → 补建并回填；`edge_count=0` 而活跃边非空 → 重建并记 `graph_snapshot_rebuilt=true`；**分析不失败** |

**方案 D 的测试数据前提**

基线版本是**从基线实体的溯源版本反推**的（`baseline_revisions` 里没有
`document_version_id`）。因此本文件的基线实体**必须带 `source_version_id`**，
否则会走降级分支，测不到绑定逻辑。

`tests/incremental/helpers.py::make_function` **不写** `source_version_id`，
而它是**共享文件**（改动会影响其它用例），所以本文件**自己造**带溯源的实体。

**两条最容易被糊弄过去的地方**

1. **空图重建场景必须真的造出 `edge_count=0` 的快照 + 非空活跃边**，
   否则「快照是空的」和「活图也是空的」两件事凑成空对空，
   重建逻辑跑没跑过都看不出来。
2. **COW 语义**：建快照后删边 / 改边 / 作废边，**旧分析绑定的快照边集不变**——
   快照是历史事实，不受后续编辑影响。
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.common.db import get_engine
from app.common.graph_snapshot import (
    SnapshotEdge,
    create_or_reuse,
    load_active_edges,
    load_snapshot_edges,
)
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
    BaselineRevision,
)
from app.models.chapter_graph import ChapterGraphSnapshot
from app.models.chapter_link import DocumentChapterLink
from app.models.document import BaselineSnapshot
from app.models.incremental import IncrementalAnalysis
from app.models.system import AuditLog
from tests.incremental import helpers as H


@pytest.fixture(scope="module")
def engine() -> Engine:
    """只读用的引擎：结构断言不写入，也不吃 `db` 夹具的事务。"""
    return get_engine()


# ---------------------------------------------------------------- 造数


def _link(
    db: Session,
    version,
    chapters,
    admin,
    *,
    link_type: str = "references",
    source: str = "manual",
    status: str = "approved",
    confidence: Decimal | None = None,
    to_chapter: int = 1,
) -> DocumentChapterLink:
    """插一条引用边（不 commit，交由 db 夹具回滚）。"""
    link = DocumentChapterLink(
        version_id=version.id,
        from_chapter_id=chapters[0].id,
        to_chapter_id=chapters[to_chapter].id,
        link_type=link_type,
        entity=None,
        confidence=confidence,
        source=source,
        status=status,
        created_by=admin.id,
    )
    db.add(link)
    db.flush()
    return link


def _structure(
    db: Session,
    project,
    admin,
    *,
    version_id: int | None,
    function_name: str = "下单",
    point_name: str | None = None,
    module_name: str = "支付模块",
) -> dict:
    """造一个模块 + 功能（+ 可选功能点），**带溯源**。

    `version_id` 传 `None` → 溯源列为 NULL（手工建的实体），
    用于走方案 D 的降级分支。
    """
    module = BaselineModule(
        project_id=project.id, name=module_name, created_by=admin.id
    )
    db.add(module)
    db.flush()

    function = BaselineFunction(
        project_id=project.id,
        module_id=module.id,
        name=function_name,
        created_by=admin.id,
        source_version_id=version_id,
        source_document_id=None,
        source_method="baseline_reverse" if version_id else None,
    )
    db.add(function)
    db.flush()

    point = None
    if point_name is not None:
        point = BaselineFeaturePoint(
            project_id=project.id,
            function_id=function.id,
            name=point_name,
            created_by=admin.id,
            source_version_id=version_id,
        )
        db.add(point)
        db.flush()
    return {"module": module, "function": function, "point": point}


def _freeze_structure(structure: dict) -> str:
    """把实体集合冻成 `structure_json` 的形状（三级结构树）。

    形状与 `app/baselines/service.py::_collect_structure` 一致：
    `[{"id": 模块, "functions": [{"id": 功能, "feature_points": [{"id": 功能点}]}]}]`
    """
    function = structure["function"]
    point = structure["point"]
    return json.dumps(
        [
            {
                "id": structure["module"].id,
                "name": structure["module"].name,
                "functions": [
                    {
                        "id": function.id,
                        "name": function.name,
                        "feature_points": (
                            [{"id": point.id, "name": point.name}] if point else []
                        ),
                    }
                ],
            }
        ],
        ensure_ascii=False,
    )


def _chain(
    db: Session,
    *,
    chapters: list[tuple[str, str]] | None = None,
    with_function: bool = True,
    trace_version: bool = True,
):
    """一条完整链路：管理员 / 项目 / 模板 / 基线 revision / 目标版本 / 基线实体。

    `trace_version=True` → 基线实体带 `source_version_id`（指向**基线版本**），
    方案 D 能定位到基线版本 → 走正常绑定分支。
    `trace_version=False` → 溯源为 NULL → 走降级分支。

    **基线版本与目标版本是两个不同的版本**：
    基线版本有自己的文档 + 章节（图快照建在它上面），
    目标版本是本次分析要分析的版本。
    """
    admin = H.make_user(db)
    project = H.make_project(db)
    H.add_member(db, project, admin, "project_admin")
    template = H.seed_template(db)

    # ---- 基线版本（提供基线侧的引用图）----
    baseline_document, baseline_version, baseline_chapters = H.make_document_version(
        db,
        project,
        admin,
        chapters=chapters or [("1 概述", "总览"), ("2 登录", "登录流程")],
        version_no=1,
        document_name="基线需求",
    )

    # ---- 目标版本（本次分析的对象）----
    document, version, target_chapters = H.make_document_version(
        db,
        project,
        admin,
        chapters=chapters or [("1 概述", "总览"), ("2 登录", "登录流程")],
        version_no=2,
        document_name="目标需求",
    )

    structure = None
    if with_function:
        structure = _structure(
            db,
            project,
            admin,
            version_id=baseline_version.id if trace_version else None,
        )

    revision = H.make_revision(db, project, version_no=1)
    if structure is not None:
        revision.structure_json = _freeze_structure(structure)
    db.flush()

    return {
        "admin": admin,
        "project": project,
        "template": template,
        "revision": revision,
        "document": document,
        "version": version,
        "chapters": target_chapters,
        "structure": structure,
        "baseline_document": baseline_document,
        "baseline_version": baseline_version,
        "baseline_chapters": baseline_chapters,
    }


def _post(client, chain: dict, headers: dict):
    payload = H.analysis_payload(
        template_id=chain["template"].id,
        baseline_revision_id=chain["revision"].id,
        document_version_id=chain["version"].id,
    )
    return client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=payload,
        headers=headers,
    )


def _edge_set(edges: list[SnapshotEdge]) -> set[tuple]:
    """边集的可比较形式（去掉 `source_link_id`——它是自增 id，不属于图结构）。"""
    return {
        (
            edge.from_chapter_id,
            edge.to_chapter_id,
            edge.entity,
            edge.link_type,
            edge.source,
        )
        for edge in edges
    }


# ------------------------------------------------------------ AC-352 绑定


def test_ac_352_analysis_binds_two_snapshots(client, db, provider):
    """**两个快照列都非空**（AC-352）。

    断言的是**真的产出状态**，不是「不报错」：
    - `baseline_graph_snapshot_id` 指向基线版本的快照；
    - `target_graph_snapshot_id` 指向目标版本的快照；
    - 两者指向**不同**的版本（基线版本 ≠ 目标版本）。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    analysis = db.get(IncrementalAnalysis, body["id"])
    assert analysis.baseline_graph_snapshot_id is not None
    assert analysis.target_graph_snapshot_id is not None
    assert analysis.baseline_graph_snapshot_id != analysis.target_graph_snapshot_id

    baseline_snapshot = db.get(
        ChapterGraphSnapshot, analysis.baseline_graph_snapshot_id
    )
    target_snapshot = db.get(
        ChapterGraphSnapshot, analysis.target_graph_snapshot_id
    )
    assert baseline_snapshot.version_id == chain["baseline_version"].id
    assert target_snapshot.version_id == chain["version"].id


def test_ac_352_baseline_snapshot_points_to_same_id_as_baseline_row(
    client, db, provider
):
    """**基线图快照与基线记录指向同一 id**（AC-352）。

    基线记录 = `baseline_snapshots` 里该版本的那一行（T221-1 已在确认版本时绑定）。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # 基线记录（T221-1 的绑定：确认版本时建快照）
    baseline_row = BaselineSnapshot(
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        version_no=1,
        chapter_count=len(chain["baseline_chapters"]),
        created_by=chain["admin"].id,
    )
    db.add(baseline_row)
    db.flush()
    graph = create_or_reuse(
        db,
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        created_by=chain["admin"].id,
    )
    baseline_row.graph_snapshot_id = graph.id
    db.flush()

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    analysis = db.get(IncrementalAnalysis, response.json()["id"])
    assert analysis.baseline_graph_snapshot_id == baseline_row.graph_snapshot_id


def test_ac_352_target_snapshot_reused_when_hash_matches(client, db, provider):
    """**同版本同 hash 复用**已有快照（D4）：不重复插入快照行。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]

    first = _post(client, chain, headers)
    assert first.status_code == 201, first.text
    first_target = db.get(IncrementalAnalysis, first.json()["id"]).target_graph_snapshot_id

    second = _post(client, chain, headers)
    assert second.status_code == 201, second.text
    second_target = db.get(
        IncrementalAnalysis, second.json()["id"]
    ).target_graph_snapshot_id

    assert first_target == second_target, "同版本同 hash 应复用同一快照"


def test_ac_352_snapshot_binding_happens_in_same_transaction(client, db, provider):
    """**快照绑定与分析记录同事务**：分析记录落库时两列已经填好。

    靠审计记录断言——审计与业务同事务，
    审计里记的快照 id 必须与分析记录上的一致。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    analysis = db.get(IncrementalAnalysis, response.json()["id"])
    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "incremental.analysis.create",
            AuditLog.target_id == str(analysis.id),
        )
    )
    assert audit is not None
    assert audit.after_data["target_graph_snapshot_id"] == (
        analysis.target_graph_snapshot_id
    )
    assert audit.after_data["baseline_graph_snapshot_id"] == (
        analysis.baseline_graph_snapshot_id
    )


# ------------------------------------------------------------ AC-353 空图降级


def test_ac_353_missing_baseline_binding_is_created_and_backfilled(
    client, db, provider
):
    """**基线记录的 `graph_snapshot_id` 为空 → 补建并回填**（AC-353）。

    「基线记录为空」有两种成因：
    - 存量基线快照没有绑定列值（T221-1 之前的行）；
    - 绑定行被清理。两种都走同一个补建分支。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    baseline_row = BaselineSnapshot(
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        version_no=1,
        chapter_count=len(chain["baseline_chapters"]),
        created_by=chain["admin"].id,
    )
    db.add(baseline_row)
    db.flush()
    assert baseline_row.graph_snapshot_id is None, "前提：基线记录没绑快照"

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    analysis = db.get(IncrementalAnalysis, response.json()["id"])
    assert analysis.baseline_graph_snapshot_id is not None
    db.refresh(baseline_row)
    assert baseline_row.graph_snapshot_id == analysis.baseline_graph_snapshot_id
    # 补建的快照必须真的落在基线版本上
    snapshot = db.get(
        ChapterGraphSnapshot, analysis.baseline_graph_snapshot_id
    )
    assert snapshot.version_id == chain["baseline_version"].id


def test_ac_353_empty_snapshot_is_rebuilt_when_active_edges_exist(
    client, db, provider
):
    """**`edge_count=0` 而活跃边非空 → 重建 + `graph_snapshot_rebuilt=true`**。

    **必须真的造出「空快照 + 非空活图」**：
    只造空快照（活图也空）的话，「重建」与「不重建」结果一样，
    测不出任何东西。

    步骤：先建空快照（基线确认时图还没抽边）→ 再插活跃边 → 发起分析。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # ① 基线确认时图还没抽边 → 空快照
    empty_graph = create_or_reuse(
        db,
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        created_by=chain["admin"].id,
    )
    assert empty_graph.edge_count == 0, "前提：这一步必须造出空快照"
    baseline_row = BaselineSnapshot(
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        version_no=1,
        chapter_count=len(chain["baseline_chapters"]),
        graph_snapshot_id=empty_graph.id,
        created_by=chain["admin"].id,
    )
    db.add(baseline_row)
    db.flush()

    # ② 之后规则抽边 / 人工补链 → 活图非空
    _link(db, chain["baseline_version"], chain["baseline_chapters"], chain["admin"])
    assert len(load_active_edges(db, version_id=chain["baseline_version"].id)) == 1

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    analysis = db.get(IncrementalAnalysis, body["id"])

    assert body["stats"]["graph_snapshot_rebuilt"] is True
    assert body["stats"]["graph_changed_since_baseline"] is False
    # 重建后绑定的快照必须有边
    assert analysis.baseline_graph_snapshot_id is not None
    snapshot = db.get(
        ChapterGraphSnapshot, analysis.baseline_graph_snapshot_id
    )
    assert snapshot.edge_count == 1
    # 基线记录被回填到新快照
    db.refresh(baseline_row)
    assert baseline_row.graph_snapshot_id == analysis.baseline_graph_snapshot_id


def test_ac_353_rebuilt_snapshot_is_not_counted_as_graph_change(
    client, db, provider
):
    """**重建不计入「图变更」**（方案 §3.6：先空图后 hash）。

    空图重建后 hash 自然会对上——若先判 hash 就会误报「图变更」。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    empty_graph = create_or_reuse(
        db,
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        created_by=chain["admin"].id,
    )
    baseline_row = BaselineSnapshot(
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        version_no=1,
        chapter_count=len(chain["baseline_chapters"]),
        graph_snapshot_id=empty_graph.id,
        created_by=chain["admin"].id,
    )
    db.add(baseline_row)
    db.flush()
    _link(db, chain["baseline_version"], chain["baseline_chapters"], chain["admin"])

    body = _post(client, chain, headers).json()

    assert body["stats"]["graph_snapshot_rebuilt"] is True
    assert body["stats"]["graph_changed_since_baseline"] is False


def test_ac_353_hash_mismatch_marks_graph_changed_without_blocking(
    client, db, provider
):
    """**hash 不一致 → `graph_changed_since_baseline=true`，不阻断分析**。

    场景：基线快照建好之后，图被改了（多一条边）。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # ① 基线确认时的图（一条边）
    _link(db, chain["baseline_version"], chain["baseline_chapters"], chain["admin"])
    baseline_graph = create_or_reuse(
        db,
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        created_by=chain["admin"].id,
    )
    assert baseline_graph.edge_count == 1
    baseline_row = BaselineSnapshot(
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        version_no=1,
        chapter_count=len(chain["baseline_chapters"]),
        graph_snapshot_id=baseline_graph.id,
        created_by=chain["admin"].id,
    )
    db.add(baseline_row)
    db.flush()

    # ② 基线确认后图被改了（再加一条 depends_on）
    _link(
        db,
        chain["baseline_version"],
        chain["baseline_chapters"],
        chain["admin"],
        link_type="depends_on",
        to_chapter=1,
    )

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stats"]["graph_changed_since_baseline"] is True
    # 仍然是**空图重建**而不是「图变更」？不是——这次基线快照非空。
    assert body["stats"]["graph_snapshot_rebuilt"] is False
    # 绑定的是**基线快照**（旧的那份），不是重建出来的
    analysis = db.get(IncrementalAnalysis, body["id"])
    assert analysis.baseline_graph_snapshot_id == baseline_graph.id


def test_ac_353_graph_unchanged_marks_no_change(client, db, provider):
    """**图没变 → `graph_changed_since_baseline=false`**（防空对空）。

    基线快照的 hash 与当前活跃边 hash 一致。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    _link(db, chain["baseline_version"], chain["baseline_chapters"], chain["admin"])
    baseline_graph = create_or_reuse(
        db,
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        created_by=chain["admin"].id,
    )
    baseline_row = BaselineSnapshot(
        project_id=chain["project"].id,
        version_id=chain["baseline_version"].id,
        version_no=1,
        chapter_count=len(chain["baseline_chapters"]),
        graph_snapshot_id=baseline_graph.id,
        created_by=chain["admin"].id,
    )
    db.add(baseline_row)
    db.flush()

    body = _post(client, chain, headers).json()

    assert body["stats"]["graph_changed_since_baseline"] is False
    assert body["stats"]["graph_snapshot_rebuilt"] is False


def test_ac_353_snapshot_edges_match_active_graph(client, db, provider):
    """**基线快照的内容与活图一致**（用 `load_snapshot_edges` 比对边集）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    _link(
        db,
        chain["baseline_version"],
        chain["baseline_chapters"],
        chain["admin"],
        confidence=Decimal("0.80"),
    )
    _link(
        db,
        chain["baseline_version"],
        chain["baseline_chapters"],
        chain["admin"],
        link_type="depends_on",
        to_chapter=1,
    )

    body = _post(client, chain, headers).json()

    analysis = db.get(IncrementalAnalysis, body["id"])
    snapshot_edges = load_snapshot_edges(
        db, analysis.baseline_graph_snapshot_id
    )
    active = load_active_edges(db, version_id=chain["baseline_version"].id)
    assert _edge_set(snapshot_edges) == _edge_set(active)
    assert len(snapshot_edges) == 2


# ------------------------------------------------------------ 方案 D 降级


def test_degraded_when_baseline_entities_have_no_trace(client, db, provider):
    """**基线实体溯源为 NULL → 降级不阻断**（方案 D）。

    - `baseline_graph_snapshot_id` 为空；
    - `graph_snapshot_missing=true` + `degraded=true`；
    - **分析仍然 succeeded**（降级不是失败）。
    """
    chain = _chain(db, trace_version=False)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    analysis = db.get(IncrementalAnalysis, body["id"])
    assert analysis.baseline_graph_snapshot_id is None
    assert body["stats"]["graph_snapshot_missing"] is True
    assert body["stats"]["degraded"] is True
    # 目标版本快照照常绑定
    assert analysis.target_graph_snapshot_id is not None


def test_degraded_when_structure_json_is_null(client, db, provider):
    """**`structure_json` 为 NULL → 降级**（不回退成「查全项目实体」）。

    存量 revision 没冻结结构时，冻结清单不可用 → 直接降级。

    **关键前提**：项目里**确实有**带 `source_version_id` 的实体。
    若项目里一个实体都没有，「回退成查全项目实体」这个错误实现也会返回
    `None`——两边一样，测不出任何东西（防空对空）。

    错误实现的后果：把**别的基线**的实体也算进来，得出一个错误的基线图。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # 项目里有带溯源的实体（链路的默认构造就有），
    # 但冻结清单不可用 —— 这才是「该降级」的真实场景。
    assert chain["structure"]["function"].source_version_id is not None
    chain["revision"].structure_json = None
    db.flush()

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    analysis = db.get(IncrementalAnalysis, body["id"])
    assert analysis.baseline_graph_snapshot_id is None, (
        "structure_json 为 NULL 时必须降级，"
        "不能回退成「查全项目实体」——那会把别的基线的实体算进来"
    )
    assert body["stats"]["graph_snapshot_missing"] is True
    assert body["stats"]["degraded"] is True


def test_degraded_when_revision_mixes_multiple_versions(client, db, provider):
    """**一个 revision 混了多个版本的实体 → 按「多个」降级**（不挑一个）。

    挑一个会得出错误的基线图——那比降级更糟。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # 再造一个版本 + 一个带它溯源的实体，塞进同一份 structure_json
    other_document, other_version, _ = H.make_document_version(
        db,
        chain["project"],
        chain["admin"],
        chapters=[("9 其它", "其它正文")],
        version_no=9,
        document_name="另一份需求",
    )
    other = _structure(
        db,
        chain["project"],
        chain["admin"],
        version_id=other_version.id,
        function_name="退款",
        module_name="退款模块",
    )
    chain["revision"].structure_json = json.dumps(
        [
            {
                "id": chain["structure"]["module"].id,
                "functions": [
                    {
                        "id": chain["structure"]["function"].id,
                        "name": chain["structure"]["function"].name,
                        "feature_points": [],
                    },
                    {
                        "id": other["function"].id,
                        "name": other["function"].name,
                        "feature_points": [],
                    },
                ],
            }
        ],
        ensure_ascii=False,
    )
    db.flush()

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    analysis = db.get(IncrementalAnalysis, body["id"])
    assert analysis.baseline_graph_snapshot_id is None
    assert body["stats"]["graph_snapshot_missing"] is True


def test_degraded_when_trace_version_belongs_to_other_project(
    client, db, provider
):
    """**溯源版本不属本项目 → 降级**（偏差 #65）。

    溯源版本 id 来自数据库，但**必须**确认它属本项目——
    否则建出来的快照会挂到**别的项目**名下（`project_id` 是快照头的必填列），
    项目隔离被打破。

    **场景**：基线实体在本项目里，但它的 `source_version_id` 指向
    **另一个项目**的文档版本（数据错挂 / 跨项目串味）。

    **后果**：快照挂到别的项目名下 → 别的项目的历史分析可能读到它，
    本项目的历史分析又绑不上自己的图——两边都错。

    **正确做法**：查不到归属 → 当定位不到 → **降级**
    （`baseline_graph_snapshot_id` 留空 + `degraded=true`），**不报错**。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # 另一个项目 + 它的文档版本
    other_project = H.make_project(db)
    other_admin = H.make_user(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    _, other_version, _ = H.make_document_version(
        db,
        other_project,
        other_admin,
        chapters=[("1 概述", "总览")],
        version_no=1,
        document_name="别的项目的需求",
    )

    # 本项目的基线实体，溯源却指向**别的项目**的版本
    structure = _structure(
        db,
        chain["project"],
        chain["admin"],
        version_id=other_version.id,
        function_name="越界功能",
        module_name="越界模块",
    )
    chain["revision"].structure_json = _freeze_structure(structure)
    db.flush()

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded", "跨项目降级不该让分析失败"
    analysis = db.get(IncrementalAnalysis, body["id"])
    assert analysis.baseline_graph_snapshot_id is None, (
        "溯源版本不属本项目时必须降级——"
        "建出来的快照会挂到别的项目名下，项目隔离被打破"
    )
    assert body["stats"]["graph_snapshot_missing"] is True
    assert body["stats"]["degraded"] is True

    # **降级不该在别的项目名下建出快照**
    assert (
        db.scalar(
            select(func.count())
            .select_from(ChapterGraphSnapshot)
            .where(ChapterGraphSnapshot.version_id == other_version.id)
        )
        == 0
    ), "不该给别的项目的版本建图快照"


# ------------------------------------------------------------ COW 语义


def test_cow_snapshot_edges_survive_later_graph_edits(client, db, provider):
    """**COW**：建快照后删边 / 改边 / 作废边，旧分析绑定的快照边集不变。

    快照是历史事实：图继续被编辑，已发出的快照永远不变。
    """
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    link = _link(
        db,
        chain["baseline_version"],
        chain["baseline_chapters"],
        chain["admin"],
        confidence=Decimal("0.80"),
    )
    body = _post(client, chain, headers).json()
    analysis = db.get(IncrementalAnalysis, body["id"])
    snapshot_id = analysis.baseline_graph_snapshot_id
    before = _edge_set(load_snapshot_edges(db, snapshot_id))
    assert len(before) == 1

    # ① 改边（换类型）② 加边 ③ 作废原边
    link.link_type = "depends_on"
    db.flush()
    _link(
        db,
        chain["baseline_version"],
        chain["baseline_chapters"],
        chain["admin"],
        to_chapter=1,
    )
    link.status = "voided"
    db.flush()

    after = _edge_set(load_snapshot_edges(db, snapshot_id))
    assert after == before, "快照是历史事实，不该被后续编辑改动"
    # 活图确实变了（防空对空：断言的前提成立）
    assert len(load_active_edges(db, version_id=chain["baseline_version"].id)) == 1


def test_cow_old_analysis_keeps_snapshot_after_rerun(client, db, provider):
    """**重跑产生新记录，旧记录的快照绑定不变**（历史结果重跑 = 新建记录）。"""
    chain = _chain(db)
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]

    first = _post(client, chain, headers)
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    first_snapshot = db.get(
        IncrementalAnalysis, first_id
    ).baseline_graph_snapshot_id

    # 改图 → 重跑 → 新快照
    _link(db, chain["baseline_version"], chain["baseline_chapters"], chain["admin"])
    db.flush()

    second = _post(client, chain, headers)
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]

    assert db.get(IncrementalAnalysis, first_id).baseline_graph_snapshot_id == (
        first_snapshot
    )
    assert db.get(IncrementalAnalysis, second_id).id != first_id


# ------------------------------------------------------------ 表结构口径


def test_binding_columns_have_no_foreign_key(engine):
    """三个绑定列**无外键**（只验不改）。"""
    from sqlalchemy import inspect

    inspector = inspect(engine)
    for table, column in (
        ("baseline_snapshots", "graph_snapshot_id"),
        ("incremental_analyses", "baseline_graph_snapshot_id"),
        ("incremental_analyses", "target_graph_snapshot_id"),
    ):
        referenced = {
            item["constrained_columns"][0]
            for item in inspector.get_foreign_keys(table)
        }
        assert column not in referenced, f"{table}.{column} 不该建外键"


def test_snapshot_head_version_fk_is_restrict(engine):
    """**快照头 `version_id` 外键存在且为 `RESTRICT`**（只验不改）。

    MySQL 里 `RESTRICT` 与 `NO ACTION` 的**删除行为完全一致**：
    都是「有引用就不许删」。迁移 0036 建的就是默认的 `NO ACTION`，
    语义上就是「删版本时不能连带删快照」（快照是历史事实）。
    """
    from sqlalchemy import text

    rows = engine.connect().execute(
        text(
            "SELECT rc.CONSTRAINT_NAME, rc.DELETE_RULE"
            " FROM information_schema.REFERENTIAL_CONSTRAINTS rc"
            " WHERE rc.CONSTRAINT_SCHEMA = DATABASE()"
            " AND rc.TABLE_NAME = 'chapter_graph_snapshots'"
        )
    ).all()
    rules = {name: rule for name, rule in rows}
    assert "fk_cgsnaps_version" in rules, "快照头必须有 version_id 外键"
    assert rules["fk_cgsnaps_version"] in ("NO ACTION", "RESTRICT")
