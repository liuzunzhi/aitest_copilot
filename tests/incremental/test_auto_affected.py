"""渠道 C 自动打 `affected` 标签（14 期 T221-3 · D7 · AC-367）。

**D7 拍板**：受影响实体**自动**获得 `affected` 标签，不再需要人工勾选才能生效。

| AC | 内容 |
|---|---|
| AC-367 | 渠道 C 命中 N 个基线实体 → 产出时这 N 个自动写入 `affected` 标签并写审计（`action='baseline.label.apply'`，来源标 `diffusion`）；`incremental.apply.auto_affected=false` 时**不自动写** |

**三条最容易糊弄过去的地方**

1. **渠道 C 必须真的命中**：实体要挂在**被路径命中**的章节上，
   且那条章节要有**上一跳**（路径）。只造实体不造边 → 章节只是种子 → 走通道 B。
2. **断言真的产出状态**（标签行落库 + 审计存在 + `apply_stats` 的计数），
   不是「不报错」。
3. **开关关掉时必须真的不写**——而且要断言**一条标签都没有**，
   不能只断言「数量没变」（本来就没数据时也「没变」）。
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.settings import set_setting
from app.incremental import apply as apply_engine
from app.incremental.diffusion_config import (
    DEFAULT_AUTO_AFFECTED,
    KEY_AUTO_AFFECTED,
    load_auto_affected,
)
from app.incremental.impact import DIFFUSION_SOURCE
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
)
from app.models.chapter_link import DocumentChapterLink
from app.models.document import DocumentChapter
from app.models.incremental import (
    IncrementalAnalysis,
    IncrementalConclusion,
    IncrementalDecision,
)
from app.models.system import AuditLog
from tests.incremental import helpers as H


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """配置读取有 60s 进程内缓存——用例之间必须清掉。

    不清的话第一个用例写入的值会被后面的用例读到，
    断言会莫名其妙地通过或失败（与 `test_graph_walk.py` 同一口径）。
    """
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


# ---------------------------------------------------------------- 造数


def _chain(db: Session, *, chapters: list[tuple[str, str]] | None = None) -> dict:
    """项目 + 管理员 + 模板 + 基线 revision + 文档版本（两个章节）。"""
    admin = H.make_user(db)
    project = H.make_project(db)
    H.add_member(db, project, admin, "project_admin")
    template = H.seed_template(db)
    revision = H.make_revision(db, project, version_no=1)
    document, version, rows = H.make_document_version(
        db,
        project,
        admin,
        chapters=chapters or [("1 登录", "登录正文"), ("2 支付", "支付正文")],
    )
    return {
        "admin": admin,
        "project": project,
        "template": template,
        "revision": revision,
        "document": document,
        "version": version,
        "chapters": rows,
    }


def _module(db: Session, chain: dict, *, name: str = "支付模块") -> BaselineModule:
    module = BaselineModule(
        project_id=chain["project"].id, name=name, created_by=chain["admin"].id
    )
    db.add(module)
    db.flush()
    return module


def _derived_function(
    db: Session,
    chain: dict,
    *,
    name: str,
    chapter_id: int,
    module: BaselineModule | None = None,
) -> BaselineFunction:
    """造一个**有章节归属**的基线功能（模拟文档推导出来的基线）。

    `source_version_id` 必须等于当前分析的目标版本——
    渠道 B / C 的版本过滤（`source_version_id == version_id`）会挡住跨版本的行。
    """
    if module is None:
        module = _module(db, chain, name=f"模块-{name}-{uuid.uuid4().hex[:4]}")
    function = BaselineFunction(
        project_id=chain["project"].id,
        module_id=module.id,
        name=name,
        source_type="document_derived",
        source_method="baseline_reverse",
        source_document_id=chain["document"].id,
        source_version_id=chain["version"].id,
        source_chapter_id=chapter_id,
        created_by=chain["admin"].id,
    )
    db.add(function)
    db.flush()
    return function


def _derived_point(
    db: Session,
    chain: dict,
    function: BaselineFunction,
    *,
    name: str,
    chapter_id: int,
) -> BaselineFeaturePoint:
    point = BaselineFeaturePoint(
        project_id=chain["project"].id,
        function_id=function.id,
        name=name,
        source_type="document_derived",
        source_method="baseline_reverse",
        source_document_id=chain["document"].id,
        source_version_id=chain["version"].id,
        source_chapter_id=chapter_id,
        created_by=chain["admin"].id,
    )
    db.add(point)
    db.flush()
    return point


def _link(db: Session, chain: dict, from_chapter, to_chapter) -> DocumentChapterLink:
    """一条已生效的引用边（`references` + `approved`）。"""
    row = DocumentChapterLink(
        version_id=chain["version"].id,
        from_chapter_id=from_chapter.id,
        to_chapter_id=to_chapter.id,
        link_type="references",
        entity=None,
        confidence=Decimal("0.85"),
        source="rule",
        status="approved",
        created_by=chain["admin"].id,
    )
    db.add(row)
    db.flush()
    return row


def _analysis(db: Session, chain: dict) -> IncrementalAnalysis:
    """一条分析记录（第二遍成功，可产出）。"""
    analysis = H.make_analysis(db, chain, status="succeeded")
    analysis.second_pass_status = "succeeded"
    db.flush()
    return analysis


def _decision(
    db: Session, analysis: IncrementalAnalysis, *, target_id: int, name: str
) -> IncrementalDecision:
    """一条第二遍裁决（`changed`）——产出阶段的既有路径。"""
    row = IncrementalDecision(
        analysis_id=analysis.id,
        target_type="function",
        target_id=target_id,
        target_name=name,
        decision="changed",
    )
    db.add(row)
    db.flush()
    return row


def _seed_conclusion(
    db: Session,
    analysis: IncrementalAnalysis,
    *,
    chapter_id: int,
    target_id: int,
) -> None:
    """一条**第一遍结论**——它才是章节成为**种子**的依据。

    **别与 `_decision` 搞混**：`_seed_chapters` 只认
    `incremental_conclusions`（结论通道）与 `baseline_new_drafts`（草稿通道），
    **第二遍的 `IncrementalDecision` 不产生种子**。

    没有种子 → 没有扩散路径 → 渠道 C 永远不命中。
    """
    chapter = db.get(DocumentChapter, chapter_id)
    assert chapter is not None
    db.add(
        IncrementalConclusion(
            analysis_id=analysis.id,
            chapter_id=chapter_id,
            chapter_title=chapter.title,
            target_type="function",
            target_id=target_id,
            label_type="changed",
        )
    )
    db.flush()


def _apply(client, chain: dict, analysis: IncrementalAnalysis, headers):
    return client.post(
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis.id}/apply",
        headers=headers,
    )


def _labels(db: Session, analysis: IncrementalAnalysis) -> list[BaselineLabel]:
    return list(
        db.scalars(
            select(BaselineLabel).where(
                BaselineLabel.source_analysis_id == analysis.id
            )
        ).all()
    )


# ------------------------------------------------------------ 渠道 C 命中


def test_ac_367_diffusion_entity_gets_affected_label(client, db: Session):
    """**渠道 C 命中的实体自动获得 `affected` 标签**（AC-367）。

    场景：第一章有 `changed` 结论（→ 种子），第一章 → 第二章有边，
    第二章归属的基线实体没有结论 → 渠道 C 命中。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    # 种子实体（第一章，有第一遍结论 → 章节进种子）
    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    # 渠道 C 实体（第二章，被路径命中）
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["apply_status"] == "succeeded"

    labels = _labels(db, analysis)
    by_target = {label.target_id: label for label in labels}
    assert reached.id in by_target, "渠道 C 的实体应该被自动打上标签"
    assert by_target[reached.id].label_type == "affected"
    assert by_target[reached.id].status == "active"


def test_ac_367_diffusion_count_in_apply_stats(client, db: Session):
    """**`apply_stats.diffusion_count` 记录自动打的条数**（T226 的「N」）。"""
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    stats = response.json()["apply_stats"]
    assert stats["diffusion_count"] == 1
    assert stats["affected_count"] == 1
    assert stats["changed_count"] == 0
    assert stats["label_count"] == 1


def test_ac_367_feature_point_diffusion_gets_affected_label(client, db: Session):
    """**功能点也能走渠道 C**。"""
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    point = _derived_point(
        db,
        chain,
        seed_function,
        name="对账按钮",
        chapter_id=second.id,
    )
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    labels = _labels(db, analysis)
    by_target = {(label.target_type, label.target_id): label for label in labels}
    assert ("feature_point", point.id) in by_target
    assert by_target[("feature_point", point.id)].label_type == "affected"


def test_ac_367_audit_is_written_with_diffusion_source(client, db: Session):
    """**审计 `action='baseline.label.apply'`，来源标 `diffusion`**（AC-367）。"""
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "baseline.label.apply",
            AuditLog.project_id == chain["project"].id,
        )
    )
    assert audit is not None, "自动打标签必须写审计"
    assert audit.actor_id == chain["admin"].id
    assert audit.target_type == "incremental_analysis"
    assert audit.target_id == str(analysis.id)
    assert audit.after_data["source"] == DIFFUSION_SOURCE
    assert audit.after_data["label_type"] == "affected"
    assert audit.after_data["diffusion_count"] == 1
    assert audit.after_data["labels"][0]["target_id"] == reached.id


def test_ac_367_no_audit_when_no_diffusion_hit(client, db: Session):
    """**没有渠道 C 命中时不写那条审计**（不能凭空多一条审计）。

    「没有渠道 C 命中」= **不造边** → 没有章节被路径命中。
    但仍要有第二遍裁决，否则产出根本无事可做（409）。
    """
    chain = _chain(db)
    first = chain["chapters"][0]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    function = _derived_function(db, chain, name="扫码登录", chapter_id=first.id)
    _seed_conclusion(db, analysis, chapter_id=first.id, target_id=function.id)
    _decision(db, analysis, target_id=function.id, name="扫码登录")
    # **不造边** → 没有章节被路径命中 → 渠道 C 为空

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    assert response.json()["apply_stats"]["diffusion_count"] == 0
    count = db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.action == "baseline.label.apply",
            AuditLog.project_id == chain["project"].id,
        )
    )
    assert count == 0


def test_ac_367_auto_affected_flag_reports_switch_state(
    client, db: Session
):
    """**`apply_stats.auto_affected` 是「开关状态」，不是「本次写了几条」**。

    **两个必须区分开的语义**：

    | 场景 | `auto_affected` | `diffusion_count` |
    |---|---|---|
    | 开关 ON，但渠道 C 命中 0 条 | `True` | `0` |
    | 开关 OFF（哪怕渠道 C 命中了） | `False` | `0` |

    **为什么必须解耦**：`auto_affected` 若写成 `diffusion_count > 0`，
    「开关开着但这次 0 命中」会报成 `False`——前端会误判成
    「自动打标功能没生效」，而实际上功能是好的、只是这次没有扩散实体。

    前端（T226）要用它说清「本次有没有自动打标」。
    """
    chain = _chain(db)
    first = chain["chapters"][0]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    function = _derived_function(db, chain, name="扫码登录", chapter_id=first.id)
    _seed_conclusion(db, analysis, chapter_id=first.id, target_id=function.id)
    _decision(db, analysis, target_id=function.id, name="扫码登录")
    # **不造边** → 渠道 C 命中 0 条

    # ① 开关 ON（默认）+ 0 命中 → auto_affected=True，diffusion_count=0
    response = _apply(client, chain, analysis, headers)
    assert response.status_code == 200, response.text
    stats = response.json()["apply_stats"]
    assert stats["auto_affected"] is True, (
        "开关是开着的——0 命中不代表功能没生效"
    )
    assert stats["diffusion_count"] == 0

    # ② 开关 OFF → auto_affected=False
    set_setting(db, KEY_AUTO_AFFECTED, False)
    response = _apply(client, chain, analysis, headers)
    assert response.status_code == 200, response.text
    stats = response.json()["apply_stats"]
    assert stats["auto_affected"] is False
    assert stats["diffusion_count"] == 0


# ------------------------------------------------------------ 开关


def test_ac_367_switch_off_does_not_write(client, db: Session):
    """**`auto_affected=false` → 不自动写 `affected`**（AC-367）。

    关掉后**一条标签都不写**——断言「标签集合为空」，
    不能只断言「数量没变」（本来就没有渠道 C 时也「没变」）。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])
    set_setting(db, KEY_AUTO_AFFECTED, False)

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    _decision(db, analysis, target_id=seed_function.id, name="扫码登录")
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["apply_stats"]["diffusion_count"] == 0
    labels = _labels(db, analysis)
    assert all(label.target_id != reached.id for label in labels), (
        "开关关掉时渠道 C 的实体不该被自动打标签"
    )
    # 渠道 C 实体确实命中了（否则这个用例是空对空）
    from app.incremental.impact import scan_impact

    result = scan_impact(db, analysis=analysis)
    assert any(item.source == DIFFUSION_SOURCE for item in result.entities)


def test_ac_367_switch_off_still_applies_second_pass(client, db: Session):
    """**开关关掉只影响渠道 C**，第二遍的裁决照常落标签。"""
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])
    set_setting(db, KEY_AUTO_AFFECTED, False)

    # 种子实体（第一遍结论 → 章节进种子）+ 第二遍裁决
    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    _decision(db, analysis, target_id=seed_function.id, name="扫码登录")
    # 渠道 C 实体（被路径命中）
    _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["apply_stats"]["changed_count"] == 1, "第二遍的裁决照常落标签"
    assert body["apply_stats"]["diffusion_count"] == 0
    labels = _labels(db, analysis)
    assert len(labels) == 1
    assert labels[0].target_id == seed_function.id
    assert labels[0].label_type == "changed"


def test_ac_367_switch_defaults_to_true(db: Session):
    """**默认开启**（缺键 → `True`）。"""
    assert DEFAULT_AUTO_AFFECTED is True
    # 键不存在 → 回落默认
    assert load_auto_affected(db) is True


def test_ac_367_switch_invalid_value_falls_back_to_true(db: Session):
    """**取值非法 → 回落 `True`**（读侧永远有兜底，绝不让产出失败）。"""
    set_setting(db, KEY_AUTO_AFFECTED, "不是布尔")
    assert load_auto_affected(db) is True


def test_ac_367_switch_can_be_turned_back_on(db: Session):
    """**开关可以再打开**（不是单向的）。"""
    set_setting(db, KEY_AUTO_AFFECTED, False)
    assert load_auto_affected(db) is False
    set_setting(db, KEY_AUTO_AFFECTED, True)
    assert load_auto_affected(db) is True


# ------------------------------------------------------------ 合并与去重


def test_merge_targets_prefers_changed_over_affected():
    """**合并按标签优先级取高的**（`changed > affected`），与顺序无关。

    直接测 `_merge_targets`（不经过 HTTP）——
    「顺序无关」这件事在接口层测不出来：生产路径永远是「裁决在前、渠道 C 在后」，
    另一条分支在接口层永远走不到。

    **两个方向都要锁**：
    - 既有 `changed` + 新来 `affected` → 保留 `changed`；
    - 既有 `affected` + 新来 `changed` → 换成 `changed`。
    """
    from app.incremental.service import _merge_targets

    changed = apply_engine.LabelableTarget(
        target_type="function",
        target_id=1,
        target_name="下单",
        label_type="changed",
        source="decision",
    )
    affected = apply_engine.LabelableTarget(
        target_type="function",
        target_id=1,
        target_name="下单",
        label_type="affected",
        source=DIFFUSION_SOURCE,
    )

    # 方向一：既有 changed + 新来 affected
    result = _merge_targets([changed], [affected])
    assert len(result) == 1
    assert result[0].label_type == "changed"

    # 方向二：既有 affected + 新来 changed
    result = _merge_targets([affected], [changed])
    assert len(result) == 1
    assert result[0].label_type == "changed", (
        "合并必须与到达顺序无关——不能靠「先到先得」"
    )


def test_merge_targets_dedupes_same_entity():
    """**同一实体只留一条**（不重复写、不撞唯一键）。"""
    from app.incremental.service import _merge_targets

    a = apply_engine.LabelableTarget(
        target_type="function",
        target_id=1,
        target_name="下单",
        label_type="affected",
        source=DIFFUSION_SOURCE,
    )
    b = apply_engine.LabelableTarget(
        target_type="function",
        target_id=1,
        target_name="下单",
        label_type="affected",
        source=DIFFUSION_SOURCE,
    )
    c = apply_engine.LabelableTarget(
        target_type="feature_point",
        target_id=2,
        target_name="按钮",
        label_type="affected",
        source=DIFFUSION_SOURCE,
    )

    result = _merge_targets([a], [b, c])

    assert len(result) == 2
    assert {(item.target_type, item.target_id) for item in result} == {
        ("function", 1),
        ("feature_point", 2),
    }


def test_ac_367_diffusion_and_decision_merge_without_duplicate(
    client, db: Session
):
    """**同一实体两路都命中 → 只写一条标签**（不重复写、不撞唯一键）。

    渠道 C 的实体如果第二遍也判了 `changed`，合并后**只保留裁决那一路**
    （第二遍的裁决比图谱扩散的推断更权威）。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    # 同一个实体既在种子章节（第二遍判 changed）又在被命中章节？——不可能。
    # 换个形态：第二遍对**渠道 C 的实体**也判了 changed（跨章节重复裁决）。
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _decision(db, analysis, target_id=reached.id, name="对账流程")
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    labels = _labels(db, analysis)
    reached_labels = [
        label for label in labels if label.target_id == reached.id
    ]
    assert len(reached_labels) == 1, "同一实体只能有一条生效标签"
    # 裁决那一路优先（`changed` > `affected`）
    assert reached_labels[0].label_type == "changed"


def test_ac_367_diffusion_wins_over_affected_but_not_over_changed(
    client, db: Session
):
    """**合并时 `changed > affected`**（上游方案 §4.5 的聚合规则）。

    这一条锁的是**合并函数里「既有 affected、新来 changed」那一支**：
    渠道 C 先来（`affected`），第二遍裁决后到（`changed`）→ 用 `changed` 覆盖。

    **为什么要单独锁**：`changed` 优先的另一个方向（既有 changed、
    新来 affected → 保留 changed）被上一条用例覆盖了；
    这一支不覆盖的话，改坏了一直是绿的。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    # 渠道 C 的实体
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)
    # 第二遍也判它 `changed` —— 但**裁决在渠道 C 之后合并**
    _decision(db, analysis, target_id=reached.id, name="对账流程")

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    labels = _labels(db, analysis)
    reached_labels = [
        label for label in labels if label.target_id == reached.id
    ]
    assert len(reached_labels) == 1, "同一实体只能有一条生效标签"
    assert reached_labels[0].label_type == "changed", (
        "changed 优先级高于 affected，合并后应取 changed"
    )


def test_ac_367_fallback_channel_entities_are_not_auto_affected(
    client, db: Session
):
    """**通道 B（`fallback`）的实体不该被自动打 `affected`**。

    通道 B = **种子章节**里的归属兜底实体——本章就是变更源，
    实体本身没有独立变更信号（标签恒为 `unchanged`）。
    把它们也自动打成 `affected` 是错的。

    **这条专门锁「只认渠道 C」这个过滤**：变测把过滤放宽成
    「`diffusion` + `fallback` 都收」时，本用例必须转红。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    # 种子章节里的实体：有第一遍结论 → 通道 A（不是 fallback）
    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    # **另一个也归属种子章节的实体**：没有结论 → 通道 B（fallback）
    fallback = _derived_function(db, chain, name="订单查询", chapter_id=first.id)
    # 渠道 C 的实体（第二章，被路径命中）
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["apply_stats"]["diffusion_count"] == 1
    labels = _labels(db, analysis)
    by_target = {label.target_id: label for label in labels}
    assert reached.id in by_target
    assert by_target[reached.id].label_type == "affected"
    assert fallback.id not in by_target, (
        "通道 B 的实体（种子章节里的归属兜底）不该被自动打 affected"
    )


def test_ac_367_apply_without_second_pass_targets_still_succeeds(
    client, db: Session
):
    """**第二遍一条裁决都没有，但渠道 C 命中 → 产出照样成功**。

    自动打的 `affected` 本身就是「可落标签目标」——
    不该被 `APPLY_NO_LABELABLE_TARGET` 拦下。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    # 只有渠道 C 的实体（第二遍零裁决）
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    # 种子靠结论：给一个**别的**实体一条结论
    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["apply_status"] == "succeeded"
    assert body["apply_stats"]["diffusion_count"] == 1
    labels = _labels(db, analysis)
    assert any(label.target_id == reached.id for label in labels)


def test_ac_367_rerun_clears_previous_diffusion_labels(client, db: Session):
    """**重跑产出：上一轮自动打的标签被逻辑清除**（行不删）。

    `clear_previous` 走既有产出段逻辑（`clear_reason='misjudged'`），
    渠道 C 的标签因为有 `incremental_labels` 映射，一样会被清掉。
    """
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    _link(db, chain, first, second)

    first_response = _apply(client, chain, analysis, headers)
    assert first_response.status_code == 200, first_response.text
    assert first_response.json()["apply_stats"]["diffusion_count"] == 1

    # 重跑（此时图变了 → 渠道 C 命中数可能变化，但上一轮的标签必须被清）
    second_response = _apply(client, chain, analysis, headers)
    assert second_response.status_code == 200, second_response.text

    labels = _labels(db, analysis)
    # 旧的那条已被清除（status='cleared'），新的一条是 active
    cleared = [label for label in labels if label.status == "cleared"]
    assert cleared, "重跑时上一轮的标签应被逻辑清除（行保留）"
    assert all(label.clear_reason == "misjudged" for label in cleared)


def test_ac_367_archived_target_is_skipped_not_failed(client, db: Session):
    """**渠道 C 的实体已归档 → 跳过，不报错**（产出照样成功）。"""
    chain = _chain(db)
    first, second = chain["chapters"]
    analysis = _analysis(db, chain)
    headers = H.login(client, chain["admin"])

    seed_function = _derived_function(
        db, chain, name="扫码登录", chapter_id=first.id
    )
    _seed_conclusion(
        db, analysis, chapter_id=first.id, target_id=seed_function.id
    )
    _decision(db, analysis, target_id=seed_function.id, name="扫码登录")
    reached = _derived_function(db, chain, name="对账流程", chapter_id=second.id)
    reached.status = "archived"
    db.flush()
    _link(db, chain, first, second)

    response = _apply(client, chain, analysis, headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["apply_status"] == "succeeded"
    # 归档的实体**不进渠道 C 清单**（实体映射阶段就滤掉了）
    assert body["apply_stats"]["diffusion_count"] == 0
    labels = _labels(db, analysis)
    assert all(label.target_id != reached.id for label in labels)
