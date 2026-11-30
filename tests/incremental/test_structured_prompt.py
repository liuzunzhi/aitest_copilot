"""AC-255 ~ AC-257：三个结构化字段进 05 期大模型的 prompt（12.7-structured-description）。

12.6 期把 `description` 送进了 prompt，比对质量的瓶颈从「有没有描述」
转移到了「描述的粒度太粗」——模型拿到一整段文字，只能整体比对。

12.7 期把描述拆成三个字段后，模型可以**逐项对齐**：

    - 功能#10096 用户扫码登录 —— 界面元素：xxx；约束条件：yyy；预期结果：zzz

**本期只改「喂给模型什么」，不改「怎么判定模型说得对不对」**：
越界丢弃（AC-79）、标签分类、错误码全部原样。
"""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.context import (
    BASELINE_BRIEF_MAX_RATIO,
    BASELINE_BRIEF_MAX_RATIO_WITH_DESC,
    BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED,
    BaselineTarget,
    baseline_index,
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

UI = "用户名输入框、密码输入框、登录按钮"
CS = "仅支持手机号"
ER = "点击登录能成功"


# ------------------------------------------------------------------ AC-255


def test_ac_255_brief_renders_structured_in_one_line():
    """有结构化字段 → 一行内分项渲染。"""
    brief = render_baseline_brief(
        {
            ("function", 10096): BaselineTarget(
                name="用户扫码登录",
                ui_elements=UI,
                constraints=CS,
                expected_results=ER,
            )
        }
    )
    assert brief == (
        f"- 功能#10096 用户扫码登录 —— 界面元素：{UI}；约束条件：{CS}；预期结果：{ER}"
    )


def test_ac_255_brief_renders_only_filled_fields():
    """空字段**不渲染**——模型看到「约束条件：未填写」会误判成「没有约束」。"""
    brief = render_baseline_brief(
        {("function", 1): BaselineTarget(name="下单", constraints=CS)}
    )
    assert brief == f"- 功能#1 下单 —— 约束条件：{CS}"
    assert "界面元素" not in brief
    assert "预期结果" not in brief


def test_ac_255_brief_without_structured_is_byte_identical_to_126():
    """**回退口径**：无结构化字段时输出与 12.6 逐字节相同。

    这是 12.6 期既有断言（`test_baseline_brief.py` / `test_baseline_description_context.py`）
    继续成立的前提——存量对象在 prompt 里的呈现**一个字都没变**。
    """
    with_desc = render_baseline_brief(
        {
            ("function", 10096): BaselineTarget(
                name="用户扫码登录", description="包含用户名/密码/登录按钮，仅支持手机号"
            )
        }
    )
    assert with_desc == (
        "- 功能#10096 用户扫码登录 —— 包含用户名/密码/登录按钮，仅支持手机号"
    )

    without_desc = render_baseline_brief(
        {("function", 10097): BaselineTarget(name="账号密码登录")}
    )
    assert without_desc == "- 功能#10097 账号密码登录 —— 未填写描述"

    # 纯字符串入参（12.6 之前的调用形状）走同一口径
    assert render_baseline_brief({("function", 10096): "用户扫码登录"}) == (
        "- 功能#10096 用户扫码登录 —— 未填写描述"
    )


def test_ac_255_brief_keeps_description_alongside_structured():
    """三字段与补充说明同时存在时都保留——信息不丢。"""
    brief = render_baseline_brief(
        {
            ("function", 1): BaselineTarget(
                name="下单", constraints=CS, description="性能要求：3 秒内"
            )
        }
    )
    assert brief == f"- 功能#1 下单 —— 约束条件：{CS}；补充：性能要求：3 秒内"


def test_ac_255_budget_has_third_tier():
    """预算第三档：有结构化字段时降到 0.2（章节正文不能被挤没）。"""
    plain = {("function", i): BaselineTarget(name=f"功能{i}") for i in range(200)}
    with_desc = {
        ("function", i): BaselineTarget(name=f"功能{i}", description="仅支持手机号" * 6)
        for i in range(200)
    }
    with_struct = {
        ("function", i): BaselineTarget(
            name=f"功能{i}", ui_elements="用户名输入框、密码输入框、登录按钮" * 4
        )
        for i in range(200)
    }

    b_plain = render_baseline_brief(plain, max_chars=1000)
    b_desc = render_baseline_brief(with_desc, max_chars=1000)
    b_struct = render_baseline_brief(with_struct, max_chars=1000)

    assert len(b_plain) <= int(1000 * BASELINE_BRIEF_MAX_RATIO) + 40
    assert len(b_desc) <= int(1000 * BASELINE_BRIEF_MAX_RATIO_WITH_DESC) + 40
    assert len(b_struct) <= int(1000 * BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED) + 40
    # 逐档递减
    assert len(b_struct) < len(b_desc) < len(b_plain)


def test_ac_255_index_carries_structured(db: Session):
    """索引带三字段，**key 集合不变**（AC-79 越界判定只看 key）。"""
    chain = H.build_chain(db, with_function=False)
    structure = H.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    function_id = structure["function"].id
    point_id = structure["point"].id

    fn = db.get(BaselineFunction, function_id)
    fn.ui_elements = UI
    fn.constraints = CS
    fn.expected_results = ER
    db.flush()

    index = baseline_index(db, project_id=chain["project"].id)
    target = index[("function", function_id)]
    assert target.ui_elements == UI
    assert target.constraints == CS
    assert target.expected_results == ER
    assert set(index) == {("function", function_id), ("feature_point", point_id)}


def test_ac_255_first_pass_prompt_contains_structured(client, db, provider):
    """走真实接口跑第一遍：清单带三字段，章节正文**仍有空间**。"""
    chain = H.build_chain(db, chapters=[("1.2 登录流程", "新增支持邮箱登录")])
    function_id = chain["structure"]["function"].id
    fn = db.get(BaselineFunction, function_id)
    fn.ui_elements = UI
    fn.constraints = CS
    fn.expected_results = ER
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
    assert (
        f"功能#{function_id} 下单 —— 界面元素：{UI}；约束条件：{CS}；预期结果：{ER}"
        in user
    )
    # 章节正文没被清单挤掉
    assert "新增支持邮箱登录" in user


# ------------------------------------------------------------------ AC-256


def test_ac_256_point_pass_has_structured_anchor_lines():
    """三字段各占一行，**锚点行一字不改**。"""
    template = type("T", (), {"user_prompt": "[U] 模板"})()
    user = build_point_pass_user_prompt(
        template,
        target_label="功能点",
        name="提交订单",
        scope=[],
        chapters=[],
        structured=[("界面元素", UI), ("约束条件", CS), ("预期结果", ER)],
    )
    assert "## 功能点：提交订单" in user
    assert f"## 目标界面元素：{UI}" in user
    assert f"## 目标约束条件：{CS}" in user
    assert f"## 目标预期结果：{ER}" in user


def test_ac_256_point_pass_without_structured_has_no_those_lines():
    """没有三字段 → 这三行**不出现**（与 12.6 的描述行同构）。"""
    template = type("T", (), {"user_prompt": "[U] 模板"})()
    user = build_point_pass_user_prompt(
        template,
        target_label="功能点",
        name="提交订单",
        scope=[],
        chapters=[],
        structured=[],
    )
    assert "## 功能点：提交订单" in user
    assert "## 目标界面元素：" not in user
    assert "## 目标约束条件：" not in user
    assert "## 目标预期结果：" not in user


def test_ac_256_point_pass_parents_have_no_structured():
    """**父级上下文不带三字段**——父级是定位上下文，不是判断依据。

    三层都带四段会让 prompt 长度翻三倍，`max_chars` 一超就截掉关联章节摘要
    （那才是判断证据）。
    """
    from app.incremental.context import ParentContext

    template = type("T", (), {"user_prompt": "[U] 模板"})()
    user = build_point_pass_user_prompt(
        template,
        target_label="功能点",
        name="提交订单",
        scope=[],
        chapters=[],
        parent_context=[
            ParentContext(label="所属功能", name="下单", description="仅支持手机号"),
        ],
        structured=[("界面元素", UI)],
    )
    assert "## 所属功能：下单 —— 仅支持手机号" in user
    assert "所属界面元素" not in user
    assert "所属约束条件" not in user


def test_ac_256_point_pass_structured_is_truncated():
    """三字段截断到 `MAX_DESCRIPTION_IN_PROMPT` 并加省略号。

    **复用同一个常量**（不改名不改值）——既有测试
    `from app.incremental.context2b import MAX_DESCRIPTION_IN_PROMPT` 依赖它。
    """
    template = type("T", (), {"user_prompt": "[U] 模板"})()
    user = build_point_pass_user_prompt(
        template,
        target_label="功能点",
        name="提交订单",
        scope=[],
        chapters=[],
        structured=[("界面元素", "描" * (MAX_DESCRIPTION_IN_PROMPT + 50))],
    )
    assert f"## 目标界面元素：{'描' * MAX_DESCRIPTION_IN_PROMPT}…" in user
    assert "描" * (MAX_DESCRIPTION_IN_PROMPT + 1) not in user


def _point_pass_prompt(db: Session, chain: dict, analysis) -> str:
    provider = MockProvider()
    template = H.second_pass_template(db)
    run_point_pass(db, analysis=analysis, provider=provider, template=template)
    assert provider.calls, "第二遍应该调过模型"
    return provider.calls[0].user


def test_ac_256_real_second_pass_contains_structured(db: Session):
    """走真实第二遍：三字段在 prompt 里，关联章节摘要**还在**。"""
    chain = H.build_chain(
        db, chapters=[("1 下单", "下单流程改动"), ("2 退款", "退款说明")],
        with_function=False,
    )
    structure = H.make_function(
        db, chain["project"], chain["admin"], function_name="下单", point_name="提交订单"
    )
    first_chapter, second_chapter = chain["chapters"]

    module = db.scalars(
        select(BaselineModule).where(BaselineModule.name == "支付模块")
    ).first()
    module.description = "支付相关功能域"
    db.get(BaselineFunction, structure["function"].id).description = "仅支持手机号"
    point = db.get(BaselineFeaturePoint, structure["point"].id)
    point.description = "首页右上角扫一扫图标"
    point.ui_elements = UI
    point.constraints = CS
    point.expected_results = ER
    db.flush()

    analysis = H.make_analysis(db, chain)
    for chapter in (first_chapter, second_chapter):
        H.make_conclusion(
            db, analysis, chapter_id=chapter.id,
            target_type="feature_point", target_id=structure["point"].id,
            label_type="changed",
        )
    db.flush()

    user = _point_pass_prompt(db, chain, analysis)
    assert "## 功能点：提交订单" in user
    assert f"## 目标界面元素：{UI}" in user
    assert f"## 目标约束条件：{CS}" in user
    assert f"## 目标预期结果：{ER}" in user
    # 局部结论与关联章节仍在
    assert "## 局部结论" in user
    assert "## 关联章节" in user
    assert "1 下单" in user


# ------------------------------------------------------------------ AC-257


def test_ac_257_out_of_baseline_still_discarded(client, db, provider):
    """越界丢弃口径不变：不在索引里的目标仍按 AC-79 丢弃。"""
    chain = H.build_chain(db)
    other_admin = H.make_user(db)
    other_project = H.make_project(db)
    H.add_member(db, other_project, other_admin, "project_admin")
    outsider = H.make_function(
        db, other_project, other_admin, function_name="越界功能"
    )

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
