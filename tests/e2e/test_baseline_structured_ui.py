"""AC-251 ~ AC-253：三个结构化字段的前台核对（12.7-structured-description）。

页面入口：项目详情 →「基线管理」→「功能基线」。

12.7 期把 `description` 拆成三个结构化字段（界面元素 / 约束条件 / 预期结果），
前台要能**录入**（AC-253）、**展示**（AC-251）、**空值不占行**（AC-252）。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    baseline_node as _node,
    expand_node as _expand,
    node_op as _node_op,
)

pytestmark = pytest.mark.e2e

UI = "用户名输入框、密码输入框、登录按钮"
CS = "仅支持手机号"
ER = "点击登录能成功"


def _headers(api, token: str | None = None) -> dict:
    return {"Authorization": f"Bearer {token or api.admin_token}"}


def _create(api, path: str, data: dict) -> dict:
    response = api.ctx.post(path, data=data, headers=_headers(api))
    assert response.status in (200, 201), response.text()
    return response.json()


def _open_management(page: Page, project_id: int) -> None:
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()


def _save(page: Page) -> None:
    """点当前弹窗的「保存」按钮。

    **必须限定在可见弹窗内**——页面上可能有多个「保存」按钮（多个弹窗都渲染了），
    直接 `get_by_role("button", name="保存")` 会命中多个（strict mode violation）。
    按钮在 Modal 的 footer 里，**不在 `.ant-modal-content` 内**。
    """
    page.locator(".ant-modal:visible").get_by_role("button", name="保存").click()


@pytest.mark.task("T158")
def test_ac_251_detail_panel_shows_structured(admin_page: Page, api, shot) -> None:
    """AC-251：详情面板展示三字段，逐字正确。"""
    project = api.create_project("e2e-t158-detail")
    project_id = project["id"]

    module = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {"name": "账号模块", "ui_elements": "手机号输入框", "constraints": "仅手机号",
         "expected_results": "登录成功"},
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {"module_id": module["id"], "name": "账号密码登录",
         "description": "这是补充说明", "ui_elements": UI, "constraints": CS,
         "expected_results": ER},
    )

    _open_management(admin_page, project_id)

    # 功能：三个字段逐字展示
    _node(admin_page, "function", function["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-ui-elements")).to_have_text(UI)
    expect(admin_page.get_by_test_id("baseline-detail-constraints")).to_have_text(CS)
    expect(admin_page.get_by_test_id("baseline-detail-expected-results")).to_have_text(ER)
    # 「补充说明」与三字段并存
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        "这是补充说明"
    )
    shot(admin_page, "ac251-detail-structured")

    # 模块：三个字段也展示
    _node(admin_page, "module", module["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-ui-elements")).to_have_text(
        "手机号输入框"
    )
    expect(admin_page.get_by_test_id("baseline-detail-constraints")).to_have_text("仅手机号")
    expect(admin_page.get_by_test_id("baseline-detail-expected-results")).to_have_text(
        "登录成功"
    )


@pytest.mark.task("T158")
def test_ac_252_empty_structured_rows_hidden(admin_page: Page, api, shot) -> None:
    """AC-252：缺失的三字段**整行不显示**（不留空行）。"""
    project = api.create_project("e2e-t158-empty")
    project_id = project["id"]

    module = _create(
        api, f"/api/projects/{project_id}/baselines/modules", {"name": "账号模块"}
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {"module_id": module["id"], "name": "账号密码登录"},
    )
    # 只填界面元素 → 另两个字段的行不应出现
    point = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions/{function['id']}/feature-points",
        {"name": "扫码入口", "ui_elements": "扫一扫图标"},
    )

    _open_management(admin_page, project_id)
    # 展开功能节点（按 testid 定位展开箭头，数字是接口返回的真实主键）
    _expand(admin_page, "function", function["id"])
    # 功能点懒加载：等节点真的进 DOM（空 locator 的 to_be_visible 会误判）
    expect(_node(admin_page, "feature_point", point["id"])).to_have_count(1, timeout=15000)
    _node(admin_page, "feature_point", point["id"]).click()

    expect(admin_page.get_by_test_id("baseline-detail-ui-elements")).to_have_text(
        "扫一扫图标"
    )
    expect(admin_page.get_by_test_id("baseline-detail-constraints")).to_have_count(0)
    expect(admin_page.get_by_test_id("baseline-detail-expected-results")).to_have_count(0)
    panel_text = admin_page.get_by_test_id("baseline-detail-panel").inner_text()
    assert "约束条件" not in panel_text
    assert "预期结果" not in panel_text
    shot(admin_page, "ac252-empty-rows-hidden")


@pytest.mark.task("T158")
def test_ac_253_form_records_and_refills_structured(admin_page: Page, api, shot) -> None:
    """AC-253：表单能录入三字段，保存后回填；存量对象不报错。"""
    project = api.create_project("e2e-t158-form")
    project_id = project["id"]

    _open_management(admin_page, project_id)

    # 三个输入框都在
    admin_page.get_by_test_id("add-module").click()
    expect(admin_page.get_by_label("模块名")).to_be_visible()
    for testid in (
        "baseline-form-ui-elements",
        "baseline-form-constraints",
        "baseline-form-expected-results",
    ):
        expect(admin_page.get_by_test_id(testid)).to_be_visible()
    # 「补充说明」也还在
    expect(admin_page.get_by_label("补充说明")).to_be_visible()
    shot(admin_page, "ac253-form-fields")

    admin_page.get_by_label("模块名").fill("支付模块")
    admin_page.get_by_test_id("baseline-form-ui-elements").fill(UI)
    admin_page.get_by_test_id("baseline-form-constraints").fill(CS)
    admin_page.get_by_test_id("baseline-form-expected-results").fill(ER)
    _save(admin_page)
    admin_page.wait_for_timeout(800)

    modules = api.ctx.get(
        f"/api/projects/{project_id}/baselines/modules", headers=_headers(api)
    ).json()["items"]
    module = next(m for m in modules if m["name"] == "支付模块")
    assert module["ui_elements"] == UI
    assert module["constraints"] == CS
    assert module["expected_results"] == ER

    # 重开编辑弹窗 → 三个值回填（T168：菜单项从「重命名」改为「编辑」）
    _node_op(admin_page, "module", module["id"], "edit")
    expect(admin_page.get_by_label("模块名")).to_be_visible()
    admin_page.wait_for_timeout(400)
    assert admin_page.get_by_test_id("baseline-form-ui-elements").input_value() == UI
    assert admin_page.get_by_test_id("baseline-form-constraints").input_value() == CS
    assert admin_page.get_by_test_id("baseline-form-expected-results").input_value() == ER
    shot(admin_page, "ac253-form-refill")
    admin_page.keyboard.press("Escape")
    admin_page.wait_for_timeout(400)

    # 存量对象（三字段全空）：三个框都空，不报错
    legacy = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {"name": "老模块", "description": "老的纯文本描述"},
    )
    assert legacy["ui_elements"] is None

    admin_page.reload()
    _open_management(admin_page, project_id)
    _node_op(admin_page, "module", legacy["id"], "edit")
    expect(admin_page.get_by_label("模块名")).to_be_visible()
    admin_page.wait_for_timeout(400)
    assert admin_page.get_by_test_id("baseline-form-ui-elements").input_value() == ""
    assert admin_page.get_by_test_id("baseline-form-constraints").input_value() == ""
    assert admin_page.get_by_test_id("baseline-form-expected-results").input_value() == ""
    assert admin_page.get_by_label("补充说明").input_value() == "老的纯文本描述"

    # 保存后原值不变
    _save(admin_page)
    admin_page.wait_for_timeout(800)
    modules2 = api.ctx.get(
        f"/api/projects/{project_id}/baselines/modules", headers=_headers(api)
    ).json()["items"]
    legacy2 = next(m for m in modules2 if m["id"] == legacy["id"])
    assert legacy2["ui_elements"] is None
    assert legacy2["description"] == "老的纯文本描述"


@pytest.mark.task("T158")
def test_ac_257_panel_has_no_hash_or_id(admin_page: Page, api) -> None:
    """既有 e2e 的全文本排除断言不能破：面板内无 `#` 与裸 id。"""
    project = api.create_project("e2e-t158-nohash")
    project_id = project["id"]
    module = _create(
        api, f"/api/projects/{project_id}/baselines/modules", {"name": "支付模块"}
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {"module_id": module["id"], "name": "下单", "ui_elements": UI,
         "constraints": CS, "expected_results": ER},
    )

    _open_management(admin_page, project_id)
    _node(admin_page, "function", function["id"]).click()
    panel_text = admin_page.get_by_test_id("baseline-detail-panel").inner_text()
    assert "#" not in panel_text, panel_text
    assert str(function["id"]) not in panel_text, panel_text
