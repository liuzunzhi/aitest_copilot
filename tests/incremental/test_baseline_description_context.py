"""AC-245 ~ AC-247：基线描述进 05 期 prompt。

12.6 期之前，`baseline_index` 只 `select(id, name)`——`description` 在 SQL 层
就被丢弃，模型看到的清单只有名字：

    - 功能#10096 用户扫码登录

于是章节里写「新增支持邮箱登录」时，模型不知道该功能原本「仅支持手机号」，
只能靠名字猜，给出「无变化」这种错误结论。

本期只改「喂给模型什么」，不改「怎么判定模型说得对不对」：
越界丢弃（AC-79）、标签分类、错误码全部原样。
"""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.context import (
    BASELINE_BRIEF_MAX_RATIO,
    BASELINE_BRIEF_MAX_RATIO_WITH_DESC,
    BaselineTarget,
    baseline_index,
    baseline_parents,
    render_baseline_brief,
)
from app.incremental.context2b import (
    MAX_DESCRIPTION_IN_PROMPT,
    build_user_prompt as build_point_pass_user_prompt,
)
from app.incremental.second_pass import run_point_pass
from app.llm.mock import MockProvider
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from tests.incremental import helpers as H

MISSING_DESC = "未填写描述"


# ------------------------------------------------------------------ AC-245


def test_ac_245_index_carries_description(db: Session):
    """索引的值从「纯名字」变成「名字 + 描述」，key 集合不变。"""
    chain = H.build_chain(db, with_function=False)
    structure = H.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    function_id = structure["function"].id
    point_id = structure["point"].id

    db.get(BaselineFunction, function_id).description = "仅支持手机号"
    db.get(BaselineFeaturePoint, point_id).description = "首页右上角扫一扫图标"
    db.flush()

    index = baseline_index(db, project_id=chain["project"].id)

    assert index[("function", function_id)] == BaselineTarget(
        name="下单", description="仅支持手机号"
    )
    assert index[("feature_point", point_id)].description == "首页右上角扫一扫图标"
    # key 集合与改造前一致（AC-79 越界判定只看 key）
    assert set(index) == {("function", function_id), ("feature_point", point_id)}


def test_ac_245_brief_renders_description():
    """清单每行：`- 功能#id 名字 —— 描述`。"""
    brief = render_baseline_brief(
        {
            ("function", 10096): BaselineTarget(
                name="用户扫码登录", description="包含用户名/密码/登录按钮，仅支持手机号"
            )
        }
    )
    assert brief == (
        "- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号"
    )


def test_ac_245_brief_marks_missing_description():
    """没写描述时明确标「未填写描述」，而不是留空（空行会被误读成没加载出来）。"""
    brief = render_baseline_brief({("function", 10097): BaselineTarget(name="账号密码登录")})
    assert brief == "- 功能#10097 账号密码登录 —— 未填写描述"


def test_ac_245_brief_accepts_plain_str_index():
    """兼容纯字符串索引（12.6 之前调用方的入参形状）。"""
    assert render_baseline_brief({("function", 10096): "用户扫码登录"}) == (
        "- 功能#10096 用户扫码登录 —— 未填写描述"
    )


def test_ac_245_brief_budget_drops_when_description_present():
    """有描述时清单预算降档，避免把章节正文（判断依据）挤没。"""
    plain = {("function", i): BaselineTarget(name=f"功能{i}") for i in range(200)}
    with_desc = {
        ("function", i): BaselineTarget(name=f"功能{i}", description="仅支持手机号" * 6)
        for i in range(200)
    }

    brief_plain = render_baseline_brief(plain, max_chars=1000)
    brief_desc = render_baseline_brief(with_desc, max_chars=1000)

    assert len(brief_plain) <= int(1000 * BASELINE_BRIEF_MAX_RATIO) + 40
    assert len(brief_desc) <= int(1000 * BASELINE_BRIEF_MAX_RATIO_WITH_DESC) + 40
    # 降档真的生效：带描述的清单比不带描述的短
    assert len(brief_desc) < len(brief_plain)


def test_ac_245_brief_keeps_head_when_budget_too_small():
    """预算连一行都放不下时，至少保住「类型#id 名字」——描述可以让步。"""
    index = {
        ("function", 1): BaselineTarget(
            name="长名字", description="很长的描述" * 50
        )
    }
    assert render_baseline_brief(index, max_chars=50) == "- 功能#1 长名字"


def test_ac_245_first_pass_prompt_contains_description(client, db, provider):
    """走真实接口跑第一遍：基线清单里带描述，章节正文仍在。"""
    chain = H.build_chain(db, chapters=[("1.2 登录流程", "新增支持邮箱登录")])
    function_id = chain["structure"]["function"].id
    function = db.get(BaselineFunction, function_id)
    function.description = "仅支持手机号"
    db.flush()

    provider.queue = [json.dumps({"conclusions": []})]
    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=H.login(client, chain["admin"]),
    )
    assert response.status_code == 201, response.text

    user = provider.calls[0].user
    assert "## 可对照的基线目标" in user
    # 名字与描述在同一行
    assert f"功能#{function_id} 下单 —— 仅支持手机号" in user
    # 章节正文没被清单挤掉
    assert "新增支持邮箱登录" in user


# ------------------------------------------------------------------ AC-246


def _point_pass_prompt(db: Session, chain: dict, analysis) -> str:
    provider = MockProvider()
    template = H.second_pass_template(db)
    run_point_pass(db, analysis=analysis, provider=provider, template=template)
    assert provider.calls, "第二遍应该调过模型"
    return provider.calls[0].user


def _chain_for_point_pass(db: Session) -> tuple[dict, dict]:
    chain = H.build_chain(
        db, chapters=[("1 下单", "下单流程改动"), ("2 退款", "退款说明")],
        with_function=False,
    )
    structure = H.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    return chain, structure


def test_ac_246_point_pass_prompt_contains_description_and_parents(db: Session):
    """第二遍带上：目标描述 + 所属功能 + 所属模块（各带描述）。"""
    chain, structure = _chain_for_point_pass(db)
    first_chapter, second_chapter = chain["chapters"]

    module = db.scalars(select(BaselineModule).where(BaselineModule.name == "支付模块")).first()
    module.description = "支付相关功能域"
    db.get(BaselineFunction, structure["function"].id).description = "仅支持手机号"
    db.get(BaselineFeaturePoint, structure["point"].id).description = "首页右上角扫一扫图标"
    db.flush()

    analysis = H.make_analysis(db, chain)
    for chapter in (first_chapter, second_chapter):
        H.make_conclusion(
            db,
            analysis,
            chapter_id=chapter.id,
            target_type="feature_point",
            target_id=structure["point"].id,
            label_type="changed",
        )
    db.flush()

    user = _point_pass_prompt(db, chain, analysis)

    # 锚点行一字不改（既有断言依赖）
    assert "## 功能点：提交订单" in user
    assert "## 目标描述：首页右上角扫一扫图标" in user
    assert "## 所属功能：下单 —— 仅支持手机号" in user
    assert "## 所属模块：支付模块 —— 支付相关功能域" in user
    # 局部结论与关联章节仍在
    assert "## 局部结论" in user
    assert "## 关联章节" in user
    assert "1 下单" in user


def test_ac_246_point_pass_anchor_line_unchanged_without_context(db: Session):
    """不传描述时锚点行与段落结构保持原样；所属功能 / 模块只给名字。"""
    chain, structure = _chain_for_point_pass(db)
    first_chapter, second_chapter = chain["chapters"]
    analysis = H.make_analysis(db, chain)
    for chapter in (first_chapter, second_chapter):
        H.make_conclusion(
            db,
            analysis,
            chapter_id=chapter.id,
            target_type="feature_point",
            target_id=structure["point"].id,
            label_type="changed",
        )
    db.flush()

    user = _point_pass_prompt(db, chain, analysis)
    assert "## 功能点：提交订单" in user
    # 没写描述 → 不出现「目标描述」行，父级也只给名字（不带「 —— 」）
    assert "## 目标描述：" not in user
    assert "## 所属功能：下单\n" in user
    assert "## 所属模块：支付模块\n" in user
    assert "## 局部结论" in user


def test_ac_246_description_is_truncated():
    """描述截断到 200 字并加省略号，防止挤掉关联章节摘要。"""
    template = type("T", (), {"user_prompt": "[U] 模板"})()
    long_description = "描" * (MAX_DESCRIPTION_IN_PROMPT + 50)

    user = build_point_pass_user_prompt(
        template,
        target_label="功能点",
        name="提交订单",
        scope=[],
        chapters=[],
        description=long_description,
    )

    assert f"## 目标描述：{'描' * MAX_DESCRIPTION_IN_PROMPT}…" in user
    assert "描" * (MAX_DESCRIPTION_IN_PROMPT + 1) not in user


def test_ac_246_parents_shape(db: Session):
    """功能点带两级父级（所属功能 + 所属模块），功能只带一级（所属模块）。"""
    chain, structure = _chain_for_point_pass(db)
    parents = baseline_parents(db, project_id=chain["project"].id)

    function_parents = parents[("function", structure["function"].id)]
    assert [item.label for item in function_parents] == ["所属模块"]
    assert function_parents[0].name == "支付模块"

    point_parents = parents[("feature_point", structure["point"].id)]
    assert [item.label for item in point_parents] == ["所属功能", "所属模块"]
    assert point_parents[0].name == "下单"


# ------------------------------------------------------------------ AC-247


def test_ac_247_out_of_baseline_still_discarded(client, db, provider):
    """越界丢弃口径不变：不在索引里的目标仍按 AC-79 丢弃。"""
    chain = H.build_chain(db)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    outsider = H.make_function(db, other_project, other_admin, function_name="越界功能")

    provider.queue = [
        json.dumps({"conclusions": [H.conclusion_payload(target_id=outsider["function"].id)]})
    ]
    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=H.login(client, chain["admin"]),
    )
    assert response.status_code == 201, response.text

    stats = response.json()["stats"]
    assert stats["discarded_count"] == 1
    assert stats["discarded"][0]["code"] == "INCREMENTAL_TARGET_OUT_OF_BASELINE"
