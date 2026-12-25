"""AC-240 ~ AC-244：功能基线「左树右表」的前台核对。

页面入口：项目详情 →「基线管理」→「功能基线」。

12.6 期把「只有标题的树」改成「左树 + 右侧常驻详情面板」，
核心诉求是 **description 必须完整上屏**——之前树节点的 title JSX
只渲染 name + Tag，用户填的描述根本看不见。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import baseline_node, expand_node, node_op
from tests.e2e.support import USER_PASSWORD, token_for

pytestmark = pytest.mark.e2e

MODULE = "账号模块"
FUNCTION = "账号密码登录"
POINT = "扫码入口"
MODULE_DESC = "模块级描述：包含登录、注册、找回密码"
FUNCTION_DESC = "包含用户名/密码/登录按钮，仅支持手机号"
POINT_DESC = "首页右上角扫一扫图标"

_DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡。

## 2. 流程

下单 → 支付 → 回调。
"""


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


def _seed_structure(api, project_id: int) -> tuple[dict, dict, dict]:
    """建一套带描述的三级结构。"""
    module = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {"name": MODULE, "description": MODULE_DESC},
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {"module_id": module["id"], "name": FUNCTION, "description": FUNCTION_DESC},
    )
    point = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions/{function['id']}/feature-points",
        {"name": POINT, "description": POINT_DESC},
    )
    return module, function, point


@pytest.mark.task("T150")
def test_ac_240_241_244_detail_panel_ui(admin_page: Page, api, shot) -> None:
    """AC-240 描述完整上屏 / AC-241 三层可切换 / AC-244 既有按钮全在。"""
    project = api.create_project("e2e-t150-detail")
    module, function, point = _seed_structure(api, project["id"])

    _open_management(admin_page, project["id"])

    panel = admin_page.get_by_test_id("baseline-detail-panel")
    expect(panel).to_be_visible()
    # 未选中时是空态引导
    expect(admin_page.get_by_test_id("baseline-detail-empty")).to_be_visible()

    # ---- AC-240：点功能 → 描述逐字完整展示 ----
    baseline_node(admin_page, "function", function["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(FUNCTION)
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        FUNCTION_DESC
    )

    # 布局是「左树右表」：详情面板在树的右侧（并排，不是上下堆叠）
    tree_box = baseline_node(admin_page, "module", module["id"]).bounding_box()
    panel_box = panel.bounding_box()
    assert tree_box and panel_box
    assert panel_box["x"] > tree_box["x"], (tree_box, panel_box)
    assert abs(panel_box["y"] - tree_box["y"]) < 200, (tree_box, panel_box)
    shot(admin_page, "ac240-detail-function")

    # ---- AC-241：模块 / 功能 / 功能点三层都能看详情 ----
    baseline_node(admin_page, "module", module["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(MODULE)
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        MODULE_DESC
    )

    # 展开功能节点（按 testid 定位展开箭头，数字是接口返回的真实主键）
    expand_node(admin_page, "function", function["id"])
    # 功能点是懒加载的：等节点真的进 DOM（空 locator 的 to_be_visible 会误判）
    expect(baseline_node(admin_page, "feature_point", point["id"])).to_have_count(
        1, timeout=15000
    )
    baseline_node(admin_page, "feature_point", point["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(POINT)
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        POINT_DESC
    )
    # 功能点详情带「所属功能」
    expect(panel).to_contain_text(FUNCTION)
    shot(admin_page, "ac241-detail-point")

    # ---- AC-244：既有操作一个不少（T164 起全部收进 ⋯ 菜单）----
    #
    # 断言意图不变：三层该有的操作**一项都不能少**。
    # 只是从「节点上铺着的按钮」变成「⋯ 菜单里的菜单项」，
    # 所以逐个打开菜单核对（每个菜单打开→核对→按 Esc 收起）。
    for node_type, node_id, actions in (
        (
            "module",
            module["id"],
            # T168：模块的「重命名」升级为「编辑」（改全部字段）
            ("add-function", "edit", "migrate", "archive", "delete"),
        ),
        # T168：功能 / 功能点也补齐了编辑入口
        ("function", function["id"], ("add-point", "edit", "labels", "delete")),
        ("feature_point", point["id"], ("edit", "labels", "delete")),
    ):
        node = baseline_node(admin_page, node_type, node_id)
        expect(node).to_be_visible()
        node.hover()
        admin_page.get_by_test_id(f"baseline-ops-{node_type}-{node_id}").click()
        dropdown = admin_page.locator(".ant-dropdown:visible")
        expect(dropdown).to_be_visible()
        for action in actions:
            expect(
                admin_page.get_by_test_id(f"baseline-op-{action}-{node_type}-{node_id}")
            ).to_be_visible()
        admin_page.keyboard.press("Escape")
        expect(admin_page.locator(".ant-dropdown:visible")).to_have_count(0)

    # 点菜单项不能把选中改掉（stopPropagation 仍生效）
    title_before = admin_page.get_by_test_id("baseline-detail-title").inner_text()
    node_op(admin_page, "module", module["id"], "add-function")
    expect(admin_page.get_by_label("功能名")).to_be_visible()
    admin_page.keyboard.press("Escape")
    admin_page.wait_for_timeout(400)
    assert admin_page.get_by_test_id("baseline-detail-title").inner_text() == title_before
    shot(admin_page, "ac244-actions-preserved")


def _upload_and_activate(api, project_id: int) -> dict:
    """上传一份 md 并确认生效（只有生效版本能推导基线）。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": "支付需求.md",
                "mimeType": "text/markdown",
                "buffer": _DOC_MD.encode("utf-8"),
            }
        },
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    payload = response.json()
    activate = api.ctx.post(
        f"/api/projects/{project_id}/documents/{payload['document']['id']}"
        f"/versions/{payload['version']['id']}/activate",
        headers=_headers(api),
    )
    assert activate.status in (200, 201), activate.text()
    return payload


def _derive_and_adopt(api, project_id: int, uploaded: dict) -> dict:
    """走真实推导 + 采纳链路，产出一条 `document_derived` 功能。"""
    templates = api.ctx.get(
        "/api/prompt-templates",
        params={"task_type": "document_parse"},
        headers=_headers(api),
    )
    assert templates.ok, templates.text()
    items = templates.json()["items"]
    assert items, "document_parse 提示词模板未播种"

    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/derive",
        data={
            "document_id": uploaded["document"]["id"],
            "document_version_id": uploaded["version"]["id"],
            "template_id": items[0]["id"],
        },
        headers=_headers(api),
    )
    assert response.status == 201, response.text()
    derive = response.json()
    assert derive["status"] == "succeeded", derive
    assert derive["candidates"], "推导没有产出候选"

    adopted = api.ctx.post(
        f"/api/projects/{project_id}/baselines/derive/{derive['id']}/adopt",
        data={
            "candidates": [
                {"candidate_id": root["id"], "action": "create"}
                for root in derive["candidates"]
            ]
        },
        headers=_headers(api),
    )
    assert adopted.status == 200, adopted.text()
    return adopted.json()


@pytest.mark.task("T150")
def test_ac_242_243_source_and_document_name_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """AC-242 来源与标签 / AC-243 追溯用业务名称、不暴露内部 id。"""
    project = api.create_project("e2e-t150-source")
    project_id = project["id"]

    uploaded = _upload_and_activate(api, project_id)
    _derive_and_adopt(api, project_id, uploaded)

    functions = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions", headers=_headers(api)
    ).json()["items"]
    derived = [row for row in functions if row["source_type"] == "document_derived"]
    assert derived, "采纳后应有文档推导的功能"
    derived_fn = derived[0]
    assert derived_fn["source_document_id"] is not None
    assert derived_fn["source_chapter_title"], "文档推导的功能应带来源章节标题"

    # 打「变更」标签需要一份审核通过的快照（提交人与审核人不能是同一人）
    reviewer = make_user()
    api.add_member(project_id, reviewer["id"], "project_admin")
    reviewer_token = token_for(api.ctx, reviewer["username"], USER_PASSWORD)

    submit = api.ctx.post(
        f"/api/projects/{project_id}/baselines/reviews/submit",
        data={"comment": "e2e 12.6"},
        headers=_headers(api),
    )
    assert submit.status in (200, 201), submit.text()
    pending = api.ctx.get(
        f"/api/projects/{project_id}/baselines/revisions?status=submitted",
        headers=_headers(api),
    ).json()["items"]
    assert pending, "应有一条审核中的记录"
    approve = api.ctx.post(
        f"/api/projects/{project_id}/baselines/reviews/{pending[0]['id']}/approve",
        data={"comment": "e2e 通过"},
        headers=_headers(api, reviewer_token),
    )
    assert approve.status == 200, approve.text()
    labelled = api.ctx.post(
        f"/api/projects/{project_id}/baselines/labels",
        data={
            "revision_id": pending[0]["id"],
            "target_type": "function",
            "target_id": derived_fn["id"],
            "label_type": "changed",
        },
        headers=_headers(api),
    )
    assert labelled.status == 201, labelled.text()

    _open_management(admin_page, project_id)
    baseline_node(admin_page, "function", derived_fn["id"]).click()

    panel = admin_page.get_by_test_id("baseline-detail-panel")
    # AC-242：来源类型 / 来源章节 / 标签 / 版本
    expect(panel).to_contain_text("文档解析")
    expect(admin_page.get_by_test_id("baseline-detail-source-chapter")).to_be_visible()
    expect(panel).to_contain_text("变更")
    # 17 期 AC-490：三层统一显示「基线版本」行（原断言只验有「版」字）
    expect(panel).to_contain_text("基线版本")
    shot(admin_page, "ac242-source-and-label")

    # AC-243：来源文档展示**文档名**，不出现内部 id
    doc_el = admin_page.get_by_test_id("baseline-detail-source-document")
    expect(doc_el).to_be_visible()
    expect(doc_el).to_have_text("支付需求")
    panel_text = panel.inner_text()
    assert str(derived_fn["source_document_id"]) not in panel_text, panel_text
    assert "#" not in panel_text, panel_text
    shot(admin_page, "ac243-document-name")
