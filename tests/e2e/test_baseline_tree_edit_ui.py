"""AC-271：功能基线左树三层「编辑」入口的前台核对（12.8 期 T168）。

页面入口：项目详情 →「基线管理」→「功能基线」。

T168 把三层的 ⋯ 菜单统一成【编辑】（模块原来的【重命名】升级成能改全部字段）：
点进去是**完整的编辑弹窗**（与「新增模块 / 功能 / 功能点」同构，五个字段全可改），
保存走各自的 PATCH 接口。

**这组用例的核心断言是「右侧详情面板也变了」**——
`selected` 存的是点中那一刻的对象快照；编辑后若不跟数据源同步，
会出现「左树已改名、右侧还显示旧名字」的假象，用户会以为没保存。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    baseline_node as _node,
    click_save as _save,
    expand_node as _expand,
    node_op as _node_op,
    tree_switcher as _switcher,
)

pytestmark = pytest.mark.e2e

OLD_NAME = "旧名称"
OLD_DESC = "旧补充说明"
OLD_UI = "旧界面元素"
NEW_NAME = "新名称"
NEW_DESC = "新补充说明"
NEW_UI = "新界面元素"
NEW_CS = "新约束条件"
NEW_ER = "新预期结果"


def _headers(api, token: str | None = None) -> dict:
    return {"Authorization": f"Bearer {token or api.admin_token}"}


def _create(api, path: str, data: dict) -> dict:
    response = api.ctx.post(path, data=data, headers=_headers(api))
    assert response.status in (200, 201), response.text()
    return response.json()


def _open_baselines(page: Page, project_id: int) -> None:
    """进「基线管理 → 功能基线」。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()
    page.get_by_test_id("process-baseline-subtab-function").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()


def _edit_modal(page: Page, title: str):
    """按标题取编辑弹窗（三层弹窗结构相同，标题不同）。"""
    modal = page.locator(".ant-modal:visible").filter(has_text=title)
    expect(modal).to_be_visible()
    return modal


def _fill_fields(modal, name_testid: str, name: str) -> None:
    """把五个字段全部改成「新」值。

    **五个字段都改**是有意的：用户诉求就是「编辑能改该层级的所有字段」，
    只改名字的话「三字段有没有带进 PATCH」这条永远测不到。
    """
    modal.get_by_test_id(name_testid).fill(name)
    modal.get_by_test_id("baseline-form-ui-elements").fill(NEW_UI)
    modal.get_by_test_id("baseline-form-constraints").fill(NEW_CS)
    modal.get_by_test_id("baseline-form-expected-results").fill(NEW_ER)
    modal.get_by_label("补充说明").fill(NEW_DESC)


def _assert_created(api, path: str, payload_field: str, expected: dict) -> None:
    """回查接口，确认真的落库（不只是前端刷了个字）。"""
    items = api.ctx.get(path, headers=_headers(api)).json()["items"]
    row = next(item for item in items if item[payload_field] == expected["name"])
    for key, value in expected.items():
        assert row[key] == value, (key, row[key], value)


# ------------------------------------------------------------ 模块


@pytest.mark.task("T168")
def test_ac_271_edit_module_ui(admin_page: Page, api, shot) -> None:
    """AC-271：模块的【编辑】能改五个字段，左树与右侧面板同步刷新。"""
    project = api.create_project("e2e-t168-module")
    project_id = project["id"]
    module = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {
            "name": OLD_NAME,
            "description": OLD_DESC,
            "ui_elements": OLD_UI,
        },
    )

    _open_baselines(admin_page, project_id)
    # 先点中节点：右侧面板要展示这个对象，才能验证「编辑后它也刷新」
    _node(admin_page, "module", module["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(OLD_NAME)

    _node_op(admin_page, "module", module["id"], "edit")
    modal = _edit_modal(admin_page, "编辑模块")
    # 弹窗回填旧值（与「新增模块」同一个表单组件）
    expect(modal.get_by_test_id("baseline-form-module-name")).to_have_value(OLD_NAME)
    expect(modal.get_by_test_id("baseline-form-ui-elements")).to_have_value(OLD_UI)
    expect(modal.get_by_label("补充说明")).to_have_value(OLD_DESC)
    shot(admin_page, "ac271-module-modal")

    _fill_fields(modal, "baseline-form-module-name", NEW_NAME)
    _save(admin_page)

    expect(admin_page.locator(".ant-message")).to_contain_text("模块已更新")
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)

    # 左侧树：同一个 id 的节点换了名字
    expect(_node(admin_page, "module", module["id"])).to_contain_text(NEW_NAME)
    # 右侧详情：标题 / 补充说明 / 结构化字段都要跟着变
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(NEW_NAME)
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        NEW_DESC
    )
    expect(admin_page.get_by_test_id("baseline-detail-ui-elements")).to_have_text(NEW_UI)
    shot(admin_page, "ac271-module-synced")

    _assert_created(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        "name",
        {
            "name": NEW_NAME,
            "description": NEW_DESC,
            "ui_elements": NEW_UI,
            "constraints": NEW_CS,
            "expected_results": NEW_ER,
        },
    )


# ------------------------------------------------------------ 功能


@pytest.mark.task("T168")
def test_ac_271_edit_function_ui(admin_page: Page, api, shot) -> None:
    """AC-271：功能的【编辑】（此前功能层只能删不能改）。"""
    project = api.create_project("e2e-t168-function")
    project_id = project["id"]
    module = _create(
        api, f"/api/projects/{project_id}/baselines/modules", {"name": "账号模块"}
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {
            "module_id": module["id"],
            "name": OLD_NAME,
            "description": OLD_DESC,
            "ui_elements": OLD_UI,
        },
    )

    _open_baselines(admin_page, project_id)
    _node(admin_page, "function", function["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(OLD_NAME)

    _node_op(admin_page, "function", function["id"], "edit")
    modal = _edit_modal(admin_page, "编辑功能")
    expect(modal.get_by_test_id("baseline-form-function-name")).to_have_value(OLD_NAME)
    expect(modal.get_by_test_id("baseline-form-ui-elements")).to_have_value(OLD_UI)
    shot(admin_page, "ac271-function-modal")

    _fill_fields(modal, "baseline-form-function-name", NEW_NAME)
    _save(admin_page)

    expect(admin_page.locator(".ant-message")).to_contain_text("功能已更新")
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)

    expect(_node(admin_page, "function", function["id"])).to_contain_text(NEW_NAME)
    # 17 期 AC-491 / AC-505：功能层的「第 N 版」不再展示（树 Tag 与详情行均下掉）；
    # 内容级 `version_no` 仍在库、仍递增 → 改到下面的 `_assert_created` 用 API 回查钉住。
    expect(_node(admin_page, "function", function["id"])).not_to_contain_text("第 2 版")
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(NEW_NAME)
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        NEW_DESC
    )
    expect(admin_page.get_by_test_id("baseline-detail-ui-elements")).to_have_text(NEW_UI)
    shot(admin_page, "ac271-function-synced")

    _assert_created(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        "name",
        {
            "name": NEW_NAME,
            "description": NEW_DESC,
            "ui_elements": NEW_UI,
            "constraints": NEW_CS,
            "expected_results": NEW_ER,
            # AC-505：编辑算内容变更 → 落库 version_no 递增到 2（UI 不再展示，改 API 回查）
            "version_no": 2,
        },
    )


# ------------------------------------------------------------ 功能点


@pytest.mark.task("T168")
def test_ac_271_edit_feature_point_ui(admin_page: Page, api, shot) -> None:
    """AC-271：功能点的【编辑】——本次需求里最直接的那一层。"""
    project = api.create_project("e2e-t168-point")
    project_id = project["id"]
    module = _create(
        api, f"/api/projects/{project_id}/baselines/modules", {"name": "上传模块"}
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {"module_id": module["id"], "name": "文件上传"},
    )
    point = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions/{function['id']}/feature-points",
        {
            "name": OLD_NAME,
            "description": OLD_DESC,
            "ui_elements": OLD_UI,
        },
    )

    _open_baselines(admin_page, project_id)
    # 功能点是懒加载的：先展开功能节点
    _expand(admin_page, "function", function["id"])
    expect(_switcher(admin_page, "function", function["id"])).to_have_attribute(
        "aria-expanded", "true"
    )
    node = _node(admin_page, "feature_point", point["id"])
    expect(node).to_have_count(1, timeout=15000)
    node.click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(OLD_NAME)

    _node_op(admin_page, "feature_point", point["id"], "edit")
    modal = _edit_modal(admin_page, "编辑功能点")
    expect(modal.get_by_test_id("baseline-form-point-name")).to_have_value(OLD_NAME)
    expect(modal.get_by_test_id("baseline-form-ui-elements")).to_have_value(OLD_UI)
    expect(modal.get_by_label("补充说明")).to_have_value(OLD_DESC)
    shot(admin_page, "ac271-point-modal")

    _fill_fields(modal, "baseline-form-point-name", NEW_NAME)
    _save(admin_page)

    expect(admin_page.locator(".ant-message")).to_contain_text("功能点已更新")
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)

    expect(_node(admin_page, "feature_point", point["id"])).to_contain_text(NEW_NAME)
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(NEW_NAME)
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        NEW_DESC
    )
    expect(admin_page.get_by_test_id("baseline-detail-ui-elements")).to_have_text(NEW_UI)
    shot(admin_page, "ac271-point-synced")

    points = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions/{function['id']}/feature-points",
        headers=_headers(api),
    ).json()
    row = next(item for item in points if item["id"] == point["id"])
    assert row["name"] == NEW_NAME, row
    assert row["description"] == NEW_DESC, row
    assert row["ui_elements"] == NEW_UI, row
    assert row["constraints"] == NEW_CS, row
    assert row["expected_results"] == NEW_ER, row
