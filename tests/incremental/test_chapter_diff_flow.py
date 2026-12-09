"""AC-355：未变章节跳过 AI + 强制全量分析（14 期 T222-2）。

**这个文件守什么**

| AC | 内容 |
|---|---|
| AC-355 | 未变章节**零模型调用**、`skipped_unchanged` 计数正确；`force_full=true` 时全部章节送 AI |

外加两条**「实体不消失」**的守护（spec §3.7 的核心口径）：

- 未变章节**不写新的结论行**；
- 未变章节的基线实体**仍然出现在受影响清单里**，标签恒为 `unchanged`
  （不沿用上轮的 `changed` / `affected`）。

**测试数据的关键前提**

基线版本与目标版本必须是**两个不同的版本**（`document_versions` 的两行），
否则「拿同一个版本跟自己比」会让所有章节都判成未变，测不出「哪些该送 AI」。

基线版本靠**基线实体的 `source_version_id`** 定位（方案 D），
所以基线实体**必须带溯源版本**——`helpers.make_function` 不写这个字段，
本文件自己造。

**「未变章节」怎么造出来**

基线版本与目标版本的章节**标题相同、正文相同** → 判 `unchanged`。
改动其中一个章节的正文 → 那个章节判 `modified`（要送 AI）。
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.settings import set_setting
from app.incremental import chapter_diff
from app.incremental.chapter_diff import KEY_SKIP_UNCHANGED
from app.models.baseline import BaselineFunction, BaselineModule
from app.models.document import DocumentChapter, DocumentVersion
from app.models.incremental import IncrementalAnalysis
from tests.incremental import helpers as H


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """配置读取有 60s 进程内缓存——用例之间必须清掉。

    **不清会跨用例污染**：`set_setting` 让缓存失效并写入 `False`，
    但这个 `False` 会被缓存住；事务回滚**不会**让缓存回滚。
    下一个用例读到的就是上一个用例留下的 `False`——
    断言会莫名其妙地失败（与 `test_graph_walk.py` / `test_auto_affected.py`
    同一口径）。

    **本文件尤其需要**：多个用例反复开关 `incremental.split.skip_unchanged`，
    不清缓存必然互相干扰。
    """
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


# ---------------------------------------------------------------- 造数


def _module(db: Session, project, admin) -> BaselineModule:
    module = BaselineModule(
        project_id=project.id,
        name=f"模块-{uuid.uuid4().hex[:6]}",
        created_by=admin.id,
    )
    db.add(module)
    db.flush()
    return module


def _function(
    db: Session,
    project,
    admin,
    *,
    name: str,
    version_id: int,
    chapter_id: int,
    chapter_title: str,
) -> tuple[BaselineModule, BaselineFunction]:
    """有**章节归属 + 版本溯源**的基线功能（方案 D 能定位到基线版本）。

    返回 `(模块, 功能)`——`structure_json` 要冻结模块 id。
    """
    module = _module(db, project, admin)
    function = BaselineFunction(
        project_id=project.id,
        module_id=module.id,
        name=name,
        source_type="document_derived",
        source_method="baseline_reverse",
        source_version_id=version_id,
        source_chapter_id=chapter_id,
        source_chapter_title=chapter_title,
        created_by=admin.id,
    )
    db.add(function)
    db.flush()
    return module, function


def _chain(
    db: Session,
    *,
    baseline_chapters: list[tuple[str, str]],
    target_chapters: list[tuple[str, str]],
    with_function: bool = True,
    with_previous_version: bool = True,
    same_document: bool = True,
):
    """一条完整链路：**上一版** + **目标版本**。

    **测试数据必须复刻真实生产形态**（这里踩过两个坑，都记下来）：

    1. **两个版本必须在同一个文档里**——diff 基准是「同一文档的上一版本」
       （`_resolve_diff_base_version`）。跨文档比不了：两个需求文档可能
       都有「1 概述」这一章，跨文档比对会把它们判成「未变」。
       `same_document=False` 可造「另一个文档的上一版」的场景。
    2. **基线实体的 `source_version_id` 指向目标版本**——基线实体是在
       目标版本上推导出来的（推导只允许对 `status='active'` 的版本发起），
       通道 B / C 的版本过滤要求 `source_version_id == 目标版本`；
       实体的 `source_chapter_id` 同理指向目标版本的章节。

    `with_previous_version=False` → 只有目标版本（**首次分析**）
    → 没有比对基准 → 降级 → 全量送 AI。
    """
    admin = H.make_user(db)
    project = H.make_project(db)
    H.add_member(db, project, admin, "project_admin")
    template = H.seed_template(db)

    if not with_previous_version:
        # 首次分析：只有目标版本，没有「上一版」可比
        document, version, target_rows = H.make_document_version(
            db,
            project,
            admin,
            chapters=target_chapters,
            version_no=1,
            document_name="需求文档",
        )
        baseline_version = None
        baseline_rows = []
    elif same_document:
        # **同一文档**的两个版本：v1 是上一版（archived），v2 是本次分析的目标版本
        document, baseline_version, baseline_rows = H.make_document_version(
            db,
            project,
            admin,
            chapters=baseline_chapters,
            status="archived",
            version_no=1,
            document_name="需求文档",
        )
        version = H.add_version(
            db,
            document,
            admin,
            chapters=target_chapters,
            status="active",
            version_no=2,
        )
        target_rows = list(
            db.scalars(
                select(DocumentChapter)
                .where(DocumentChapter.version_id == version.id)
                .order_by(DocumentChapter.seq)
            ).all()
        )
    else:
        # 不同文档：目标版本的「上一版」在**别的文档**里 → 定位不到基准
        baseline_document, baseline_version, baseline_rows = H.make_document_version(
            db,
            project,
            admin,
            chapters=baseline_chapters,
            version_no=1,
            document_name="另一个需求文档",
        )
        document, version, target_rows = H.make_document_version(
            db,
            project,
            admin,
            chapters=target_chapters,
            version_no=1,
            document_name="需求文档",
        )

    structure = None
    if with_function:
        # 实体溯源到**目标版本**：它就是本次要比对的那一版里的实体。
        module, function = _function(
            db,
            project,
            admin,
            name="扫码登录",
            version_id=version.id,
            chapter_id=target_rows[0].id,
            chapter_title=target_rows[0].title,
        )
        structure = {"module": module, "function": function, "point": None}

    revision = H.make_revision(db, project, version_no=1)
    if structure is not None:
        revision.structure_json = json.dumps(
            [
                {
                    "id": structure["module"].id,
                    "functions": [
                        {
                            "id": structure["function"].id,
                            "feature_points": [],
                        }
                    ],
                }
            ],
            ensure_ascii=False,
        )
    db.flush()

    return {
        "admin": admin,
        "project": project,
        "template": template,
        "revision": revision,
        "document": document,
        "version": version,
        "chapters": target_rows,
        "baseline_version": baseline_version,
        "baseline_chapters": baseline_rows,
        "structure": structure,
    }


def _post(client, chain: dict, headers: dict, **overrides):
    payload = H.analysis_payload(
        template_id=chain["template"].id,
        baseline_revision_id=chain["revision"].id,
        document_version_id=chain["version"].id,
        **overrides,
    )
    return client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=payload,
        headers=headers,
    )


def _stats_of(db: Session, analysis_id: int) -> dict:
    analysis = db.get(IncrementalAnalysis, analysis_id)
    return analysis.stats or {}


# ------------------------------------------------------------ AC-355 跳过 AI


def test_ac_355_unchanged_chapter_makes_zero_model_calls(client, db, provider):
    """**未变章节零模型调用**（AC-355 的核心）。

    基线与目标版本的章节**完全一样** → 全部判为未变 → 一次模型都不该调。

    **断言 `len(provider.calls) == 0`**：这是「真的没调」的证据。
    只断言「结论数 == 0」不够——模型调了但返回空结论也是 0 条。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
        target_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 0, "未变章节不该调用模型"
    assert _stats_of(db, response.json()["id"])["skipped_unchanged"] == 2


def test_ac_355_only_changed_chapter_is_sent_to_ai(client, db, provider):
    """**只有变更章节送 AI**（未变的跳过，变更的跑）。

    这是「跳过」与「漏跑」的分界：第二章正文变了 → 必须送。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
        target_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程（新增验证码）")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 1, "只有变更章节该调模型"
    stats = _stats_of(db, response.json()["id"])
    assert stats["skipped_unchanged"] == 1
    assert stats["ai_chapters"] == 1
    assert stats["diff_unchanged"] == 1
    assert stats["diff_modified"] == 1


def test_ac_355_skipped_unchanged_count_is_correct(client, db, provider):
    """`skipped_unchanged` 计数正确（多章场景）。"""
    chain = _chain(
        db,
        baseline_chapters=[
            ("1 概述", "总览内容"),
            ("2 登录", "登录流程"),
            ("3 支付", "支付流程"),
        ],
        target_chapters=[
            ("1 概述", "总览内容"),
            ("2 登录", "登录流程"),
            ("3 支付", "支付流程（新增退款）"),
        ],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    stats = _stats_of(db, response.json()["id"])
    assert stats["skipped_unchanged"] == 2
    assert stats["ai_chapters"] == 1
    assert stats["chapter_total"] == 3


def test_ac_355_unchanged_chapter_writes_no_conclusion_rows(client, db, provider):
    """**未变章节不写新的结论行**（spec §3.7）。

    「未变」= 无新结论行 + 实体标签为 `unchanged`。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    stats = _stats_of(db, response.json()["id"])
    assert stats["conclusion_count"] == 0


# ------------------------------------------------------------ AC-355 强制全量


def test_ac_355_force_full_sends_all_chapters(client, db, provider):
    """**`force_full=true` → 全部章节送 AI**（AC-355）。

    未变章节也要跑——这是「怀疑未变章节其实也变了」时的人工兜底。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
        target_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]

    response = _post(client, chain, headers, force_full=True)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 2, "force_full 时未变章节也要送 AI"
    stats = _stats_of(db, response.json()["id"])
    assert stats["skipped_unchanged"] == 0
    assert stats["force_full"] is True


def test_ac_355_force_full_still_records_diff(client, db, provider):
    """**`force_full=true` 时 diff 仍然计算并记录**。

    「同一条链路的一个参数，不是另一条代码路径」——
    diff 照算（stats 里能看清本章判成了什么），只是不用于过滤。

    **`ai_chapters` 与 `ai_chapters_actual` 的区别**：
    - `ai_chapters` = **diff 认为该送几章**（新增+修改）= 0（这章没变）；
    - `ai_chapters_actual` = **实际送了几章** = 1（force_full 强制全送）。

    分成两个字段，用户才能分清「系统认为没变」与「系统没跑」。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers, force_full=True)

    assert response.status_code == 201, response.text
    stats = _stats_of(db, response.json()["id"])
    assert stats["diff_unchanged"] == 1, "diff 照算，只是没用于过滤"
    assert stats["ai_chapters"] == 0, "diff 认为该送 0 章（这章没变）"
    assert stats["ai_chapters_actual"] == 1, "force_full 时实际送了 1 章"
    assert stats["skipped_unchanged"] == 0


def test_ac_355_switch_off_sends_all_chapters(client, db, provider):
    """**开关关掉 → 全部章节送 AI**（不必传 `force_full`）。

    开关是「默认值」，`force_full` 是「单次覆盖」——两条路径都能关掉跳过。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
        target_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
    )
    headers = H.login(client, chain["admin"])
    set_setting(db, KEY_SKIP_UNCHANGED, False)
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 2, "开关关掉后不该跳过"
    stats = _stats_of(db, response.json()["id"])
    assert stats["skipped_unchanged"] == 0
    assert stats["skip_unchanged"] is False


def test_ac_355_force_full_overrides_switch(client, db, provider):
    """`force_full=true` 时即使开关关着，也全部送 AI（两者都指向「全量」）。

    反过来（开关开 + 不传 `force_full`）是默认跳过——已在上一条覆盖。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    set_setting(db, KEY_SKIP_UNCHANGED, False)
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers, force_full=True)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 1


# ------------------------------------------------------------ 降级


def test_ac_355_degraded_when_no_previous_version(client, db, provider):
    """**首次分析（没有上一版）→ 不做 diff，全部章节送 AI**（不阻断分析）。

    文档只有这一个版本 → **没有比对基准** → 无从判断「变没变」
    → 只能全量送 AI。这是**诚实**的降级，不是「假装所有章节都是新增」。

    **降级必须留痕**：`stats.diff_degraded=True`，用户看得见「这次没做 diff」。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
        with_previous_version=False,
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 1, "降级时不该跳过任何章节"
    stats = _stats_of(db, response.json()["id"])
    assert stats["diff_degraded"] is True
    assert stats["skipped_unchanged"] == 0


def test_ac_355_degraded_when_previous_version_in_other_document(client, db, provider):
    """**上一版在别的文档 → 降级**（跨文档比不了）。

    两个需求文档可能都有「1 概述」这一章——跨文档比对会把它们判成
    「未变」→ **漏判变更**。所以基准必须限定**同一文档**。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
        same_document=False,
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 1, "降级时不该跳过任何章节"
    stats = _stats_of(db, response.json()["id"])
    assert stats["diff_degraded"] is True
    assert stats["skipped_unchanged"] == 0


# ------------------------------------------------------------ 基准 == 目标（防御分支）


def test_ac_355_same_version_marks_all_unchanged_and_skips(db: Session):
    """**基准版本 == 目标版本 → 全部判未变**（防御分支，单元级）。

    **这个状态在 HTTP 层造不出来**：`version_no` 有唯一约束
    `(document_id, version_no)`，而 `_resolve_diff_base_version` 查的是
    `version_no < target.version_no` —— 基准**永远不可能**等于目标版本。

    但 `compute_diff` 是**公开函数**，`baseline_version_id` 是入参——
    将来若有别的调用方传错，就会出现「拿自己跟自己比」。
    所以这个分支**必须存在**，也只能**直接调函数**来测。

    **断言两件事**：
    - 全部章节判 `unchanged`（内容一样必然如此）；
    - `diff_same_version=True` 且 `diff_degraded=False`
      ——「基准找到了，只是它恰好等于目标版本」，不是「定位失败」。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    analysis = H.make_analysis(db, chain, status="succeeded")

    result = chapter_diff.compute_diff(
        db,
        analysis=analysis,
        # **直接传目标版本自己**——HTTP 层造不出这个状态
        baseline_version_id=chain["version"].id,
    )

    assert result.same_version is True
    assert result.degraded is False
    assert result.summary["diff_same_version"] is True
    assert result.summary["diff_degraded"] is False
    assert result.summary["diff_unchanged"] == 1
    assert result.unchanged_ids == frozenset(
        chapter.id for chapter in chain["chapters"]
    )


def test_ac_355_same_version_force_full_still_sends_all(client, db, provider):
    """**同一版 + `force_full=true` → 全部送 AI**（兜底生效）。

    「重新分析同一版文档」是真实需求（用户可能只是想再跑一遍），
    不能因为 diff 判定「没变」就完全不跑。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
        target_chapters=[("1 概述", "总览内容"), ("2 登录", "登录流程")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]

    response = _post(client, chain, headers, force_full=True)

    assert response.status_code == 201, response.text
    assert len(provider.calls) == 2, "force_full 是兜底，必须真的全送"
    stats = _stats_of(db, response.json()["id"])
    assert stats["skipped_unchanged"] == 0
    assert stats["ai_chapters_actual"] == 2


# ------------------------------------------------------------ 实体不消失


def test_ac_355_unchanged_chapter_entities_still_in_impact_list(client, db, provider):
    """**未变章节的实体不消失**（spec §3.7 的核心口径）。

    场景：本次**所有**章节都没变 → 种子集合为空 →
    若未变章节不进清单，受影响实体清单会**整个空掉**，
    用户什么结果都拿不到。

    断言：未变章节的基线功能**仍然出现在清单里**，标签 `unchanged`、
    通道 `fallback`。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["id"]

    impact = client.get(
        H.IMPACT.format(project_id=chain["project"].id, analysis_id=analysis_id),
        headers=headers,
    )
    assert impact.status_code == 200, impact.text
    entities = impact.json()["entities"]
    function = chain["structure"]["function"]
    assert len(entities) == 1, "未变章节的实体不该消失"
    assert entities[0]["target_id"] == function.id
    assert entities[0]["label_type"] == "unchanged"
    assert entities[0]["source"] == "fallback"


def test_ac_355_unchanged_chapter_does_not_inherit_previous_changed_label(
    client, db, provider
):
    """**未变章节不沿用上轮的 `changed` / `affected`**（spec §3.7）。

    场景：上一轮分析把这章的实体判成了 `changed`，这一轮章节**没变**
    → 跳过 AI → 实体标签必须是 `unchanged`，**不能**是上轮的 `changed`
    （那会把上一轮的变更标签带进本轮，造成假阳性）。

    **断言要看实体清单，不能只看结论表**：结论表里本来就没有这章的新行，
    「没有新行」不等于「标签正确」。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    # ---- 上一轮：同样的章节，但模型判它「变更了」----
    first = _post(client, chain, headers)
    assert first.status_code == 201, first.text
    first_id = first.json()["id"]
    function = chain["structure"]["function"]
    H.make_conclusion(
        db,
        db.get(IncrementalAnalysis, first_id),
        chapter_id=chain["baseline_chapters"][0].id,
        target_type="function",
        target_id=function.id,
        label_type="changed",
    )
    db.flush()

    # ---- 这一轮：章节内容完全一样 → 判未变 → 跳过 AI ----
    second = _post(client, chain, headers)
    assert second.status_code == 201, second.text
    second_id = second.json()["id"]

    impact = client.get(
        H.IMPACT.format(project_id=chain["project"].id, analysis_id=second_id),
        headers=headers,
    )
    assert impact.status_code == 200, impact.text
    entities = impact.json()["entities"]
    assert len(entities) == 1
    assert entities[0]["label_type"] == "unchanged", (
        "未变章节不能沿用上一轮的 changed 标签"
    )
    assert entities[0]["source"] == "fallback"


def test_ac_355_unchanged_chapter_is_not_a_seed(client, db, provider):
    """**未变章节不是种子**（它不主动向下游传播）。

    **为什么这条重要**：种子会在 `graph_walk` 里展开出边——
    一个「没变的章节」若成了种子，会把下游章节标成 `affected`，
    制造假阳性。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["id"]

    impact = client.get(
        H.IMPACT.format(project_id=chain["project"].id, analysis_id=analysis_id),
        headers=headers,
    )
    assert impact.status_code == 200, impact.text
    assert impact.json()["seeds"] == [], "未变章节不该进种子"


def test_ac_355_unchanged_chapter_rationale_is_specific(client, db, provider):
    """未变章节的理由句**不说「种子章节」**（它恰恰不是变更源）。

    通道 B 的既有文案是「归属章节是本次变更的种子章节」——
    对未变章节这句话是错的，必须换一句。
    """
    chain = _chain(
        db,
        baseline_chapters=[("1 概述", "总览内容")],
        target_chapters=[("1 概述", "总览内容")],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = _post(client, chain, headers)
    assert response.status_code == 201, response.text
    analysis_id = response.json()["id"]

    impact = client.get(
        H.IMPACT.format(project_id=chain["project"].id, analysis_id=analysis_id),
        headers=headers,
    )
    assert impact.status_code == 200, impact.text
    entities = impact.json()["entities"]
    assert len(entities) == 1
    rationale = entities[0]["rationale"]
    assert rationale is not None
    assert "种子章节" not in rationale, "未变章节不是变更源，不能说成种子章节"
    assert "未变化" in rationale
