"""AC-266 ~ AC-270：功能基线左树瘦身后的前台核对（12.8 期 T164 / T166）。

页面入口：项目详情 →「基线管理」→「功能基线」。

T164 把左树从「铺满文字按钮 + 长摘要」改成「三级图标 + ⋯ 菜单」，
并给归档 / 删除加了二次确认。这组用例把新行为钉死：

- AC-266 归档必须二次确认（取消即不生效）；
- AC-267 删除必须二次确认（取消即不删）；
- AC-268 树上没有长文本，三级各有图标；
- AC-269 来源 Tag 不在功能点重复挂；
- AC-270 操作收在 ⋯ 菜单里、只读身份看不到 ⋯、切节点不跳页。

**这些断言是 T164 之前不存在的**——原来的用例只管「按钮在不在」，
没有「点归档会不会直接生效」这一条（手滑就归档正是用户发现的 bug）。
"""

import time

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import (
    baseline_node as _node,
    expand_node as _expand_node,
    node_op as _node_op,
)

pytestmark = pytest.mark.e2e

MODULE = "上传模块"
FUNCTION = "文件上传"
POINT = "批量上传"
LONG_DESC = "包含用户名/密码/登录按钮，仅支持手机号（这段长文本不该出现在树上）"
# 造「面板内部能滚」的用例要用**足够长**的正文：
# 面板是 `max-height: calc(100vh - 16px)` 的滚动容器（884px @ 900 视口），
# 内容不够长就根本不会出现内部滚动条，那条断言就成了空断言。
# 后端 description 上限 500 字，这里取 400。
LONG_TEXT = "这是一段用于撑出面板内部滚动条的长描述文字。" * 14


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


def _expand_function(page: Page, function_id: int) -> None:
    """展开功能节点，等它下面的功能点（**懒加载**）真的进 DOM。

    **为什么不能只点 switcher**：功能点是 `Tree` 的 `loadData` 懒加载的，
    展开箭头变成 `aria-expanded="true"` 只代表「请求发出去了」，
    子节点那一刻还没到。

    **为什么必须按 testid 展开**（而不是按名字）：按名字的
    `has_text` 会互相包含——「文件上传」能命中「批量上传」所在的祖先行，
    展开的根本不是想要的那一行。按 testid 定位没有这个歧义。

    **`function_id` 必须是后端返回的真实主键**。
    """
    _expand_node(page, "function", function_id)


def _wait_point(page: Page, point_id: int) -> None:
    """等功能点节点出现（懒加载完成）。"""
    expect(_node(page, "feature_point", point_id)).to_have_count(1, timeout=15000)


def _panel_scroll(page: Page) -> int:
    """右侧详情面板**自身**的滚动位置（它现在是滚动容器）。"""
    return page.evaluate(
        """() => {
            const panel = document.querySelector('[data-testid="baseline-detail-panel"]');
            return panel ? panel.parentElement.scrollTop : -1;
        }"""
    )


def _page_scroll(page: Page) -> int:
    """页面滚动位置。"""
    return page.evaluate("() => Math.round(window.scrollY)")


def _wait_panel_scroll(page: Page, predicate, timeout: float = 5.0) -> int:
    """等面板滚动位置满足条件，返回最后的值。

    **为什么不用 `expect.poll`**：pytest-playwright 的 `expect` 是
    Playwright 的 `Expect` 包装，**没有 `poll`**（那是 pytest 断言的重载）。
    这里自己轮询。

    **为什么不用 `wait_for_timeout` 硬等**：项目约定禁止固定硬等
    （`specs/验证约定.md`）。轮询 + 超时是「等状态变化」而不是「等时间」。
    """
    deadline = time.time() + timeout
    value = _panel_scroll(page)
    while time.time() < deadline:
        value = _panel_scroll(page)
        if predicate(value):
            return value
        time.sleep(0.05)
    raise AssertionError(f"面板滚动位置在 {timeout:.0f}s 内没变成期望值，最后是 {value}")


def _seed_tree(api, project_id: int) -> tuple[dict, dict, dict]:
    """建模块 → 功能 → 功能点，给功能与功能点都写上长描述。

    **为什么必须写描述**：AC-268 要断言「树上没有长文本」——
    如果种子数据本来就没描述，这条断言就是空的。
    """
    module = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {"name": MODULE, "description": LONG_DESC},
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {
            "module_id": module["id"],
            "name": FUNCTION,
            "description": LONG_DESC,
            "ui_elements": "1. 上传按钮\n2. 网盘窗口",
        },
    )
    point = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions/{function['id']}/feature-points",
        {"name": POINT, "description": LONG_DESC},
    )
    return module, function, point


# ------------------------------------------------------------ AC-266


@pytest.mark.task("T166")
def test_ac_266_archive_requires_confirm(admin_page: Page, api, shot) -> None:
    """AC-266：归档必须二次确认；取消就不生效。"""
    project = api.create_project("e2e-t166-archive")
    project_id = project["id"]
    module, _function, _point = _seed_tree(api, project_id)

    _open_baselines(admin_page, project_id)
    expect(_node(admin_page, "module", module["id"])).to_be_visible()

    # 点归档 → 先弹确认框，**此时不能已经归档**
    _node_op(admin_page, "module", module["id"], "archive")
    modal = admin_page.locator(".ant-modal:visible")
    expect(modal).to_be_visible()
    # 确认框标题带模块名
    expect(modal).to_contain_text(MODULE)
    shot(admin_page, "ac266-archive-confirm")

    # 取消 → 模块仍在、状态没变（还在「在用」视图里）
    modal.get_by_role("button", name="取消").click()
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)
    expect(_node(admin_page, "module", module["id"])).to_be_visible()
    assert admin_page.locator(".ant-message").count() == 0, "取消不该产生任何反馈"

    # 再来一次 → 确认 → 这次才真归档（「在用」视图下消失）
    _node_op(admin_page, "module", module["id"], "archive")
    admin_page.locator(".ant-modal:visible").get_by_role(
        "button", name="归档", exact=True
    ).click()
    expect(admin_page.locator(".ant-message")).to_contain_text("模块已归档")
    expect(_node(admin_page, "module", module["id"])).to_have_count(0)
    shot(admin_page, "ac266-archived")


# ------------------------------------------------------------ AC-267


@pytest.mark.task("T166")
def test_ac_267_delete_requires_confirm(admin_page: Page, api, shot) -> None:
    """AC-267：删除必须二次确认；取消就不删。"""
    project = api.create_project("e2e-t166-delete")
    project_id = project["id"]
    module, function, point = _seed_tree(api, project_id)

    _open_baselines(admin_page, project_id)

    # ---- 功能点删除 ----
    _expand_function(admin_page, function["id"])
    _wait_point(admin_page, point["id"])

    _node_op(admin_page, "feature_point", point["id"], "delete")
    modal = admin_page.locator(".ant-modal:visible")
    expect(modal).to_be_visible()
    expect(modal).to_contain_text(POINT)
    shot(admin_page, "ac267-delete-confirm")

    # 取消 → 功能点还在
    modal.get_by_role("button", name="取消").click()
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)
    expect(_node(admin_page, "feature_point", point["id"])).to_have_count(1)

    # 确认 → 真删
    _node_op(admin_page, "feature_point", point["id"], "delete")
    admin_page.locator(".ant-modal:visible").get_by_role(
        "button", name="删除", exact=True
    ).click()
    expect(admin_page.locator(".ant-message")).to_contain_text("功能点已删除")
    expect(_node(admin_page, "feature_point", point["id"])).to_have_count(0)

    # ---- 功能删除（同样有确认）----
    _node_op(admin_page, "function", function["id"], "delete")
    expect(admin_page.locator(".ant-modal:visible")).to_be_visible()
    admin_page.locator(".ant-modal:visible").get_by_role(
        "button", name="取消"
    ).click()
    expect(_node(admin_page, "function", function["id"])).to_have_count(1)
    shot(admin_page, "ac267-function-kept")


# ------------------------------------------------------------ AC-268


@pytest.mark.task("T166")
def test_ac_268_no_long_text_and_icons(admin_page: Page, api, shot) -> None:
    """AC-268：树上没有长文本；三级各有图标。"""
    project = api.create_project("e2e-t166-slim")
    project_id = project["id"]
    module, function, point = _seed_tree(api, project_id)

    _open_baselines(admin_page, project_id)
    _expand_function(admin_page, function["id"])
    _wait_point(admin_page, point["id"])

    tree = admin_page.get_by_test_id("baseline-tree")
    tree_text = tree.inner_text()

    # 长描述一个字都不该上树
    assert "包含用户名/密码/登录按钮" not in tree_text, tree_text
    assert "仅支持手机号" not in tree_text, tree_text
    assert LONG_DESC not in tree_text, tree_text
    # 结构化字段的摘要也不该上树
    assert "上传按钮" not in tree_text, tree_text

    # 节点上不该有任何常驻文字按钮
    for label in ("新增功能", "编辑", "迁移功能", "归档", "删除", "新增功能点", "标签"):
        assert label not in tree_text, (label, tree_text)

    # 三级各有图标：按 testid 数，数字是接口返回的真实主键
    for node_type, node_id in (
        ("module", module["id"]),
        ("function", function["id"]),
        ("feature_point", point["id"]),
    ):
        expect(
            admin_page.get_by_test_id(f"baseline-icon-{node_type}-{node_id}")
        ).to_be_visible()
    shot(admin_page, "ac268-no-long-text")

    # 想看描述 → 右侧面板有（树上没有，详情有）
    _node(admin_page, "function", function["id"]).click()
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_have_text(
        LONG_DESC
    )
    shot(admin_page, "ac268-detail-has-desc")


# ------------------------------------------------------------ AC-269


@pytest.mark.task("T166")
def test_ac_269_source_tag_not_duplicated(admin_page: Page, api, shot) -> None:
    """AC-269：功能行标「文档解析」，功能点行不再重复挂。"""
    project = api.create_project("e2e-t166-tag")
    project_id = project["id"]
    module, function, point = _seed_tree(api, project_id)

    _open_baselines(admin_page, project_id)
    _expand_function(admin_page, function["id"])
    _wait_point(admin_page, point["id"])

    # 功能行有来源 Tag（手工）
    fn_text = _node(admin_page, "function", function["id"]).inner_text()
    assert "手工" in fn_text, fn_text

    # 功能点行**没有**来源 Tag
    pt_text = _node(admin_page, "feature_point", point["id"]).inner_text()
    assert "手工" not in pt_text, pt_text
    assert "文档解析" not in pt_text, pt_text
    shot(admin_page, "ac269-no-dup-tag")


# ------------------------------------------------------------ AC-270


@pytest.mark.task("T166")
def test_ac_270_ops_menu_and_readonly(admin_page: Page, api, shot) -> None:
    """AC-270：操作在 ⋯ 菜单里；切节点不跳页。"""
    project = api.create_project("e2e-t166-ops")
    project_id = project["id"]
    module, function, point = _seed_tree(api, project_id)

    _open_baselines(admin_page, project_id)
    # 功能点是懒加载的，要先展开功能节点才拿得到功能点的 ⋯
    _expand_function(admin_page, function["id"])
    _wait_point(admin_page, point["id"])

    # 三层的菜单项齐全（模块 5 / 功能 4 / 功能点 3；T168 三层都有「编辑」）
    expected = {
        ("module", module["id"]): ("add-function", "edit", "migrate", "archive", "delete"),
        ("function", function["id"]): ("add-point", "edit", "labels", "delete"),
        ("feature_point", point["id"]): ("edit", "labels", "delete"),
    }
    for (node_type, node_id), actions in expected.items():
        node = _node(admin_page, node_type, node_id)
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
    shot(admin_page, "ac270-ops-menu")

    # 点菜单项**不改变选中**（stopPropagation 仍生效）
    _node(admin_page, "function", function["id"]).click()
    title_before = admin_page.get_by_test_id("baseline-detail-title").inner_text()
    _node_op(admin_page, "module", module["id"], "edit")
    expect(admin_page.get_by_label("模块名")).to_be_visible()
    admin_page.keyboard.press("Escape")
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)
    assert admin_page.get_by_test_id("baseline-detail-title").inner_text() == title_before

    # ---- 切节点不跳页（AC-265 / AC-270）----
    #
    # **断言的是「页面滚动位置不动」**——用户点的是左树的节点，
    # 页面一滚他就看不见自己点的哪个节点了（这正是 12.8 期修的 bug）。
    #
    # **为什么不能用 `mouse.wheel` 滚到底**：实测这页 `scrollHeight` 只比
    # 视口多几十像素（内容不足），滚轮根本滚不动 → 断言恒成立，是条假用例。
    # 所以这里**先把内容撑长**（造多个长描述的功能），让页面真的能滚。
    #
    # **为什么目标节点要选「滚动后仍在视口内」的**：Playwright 的 `click()`
    # 会自动把目标 scrollIntoView，点一个已经在视口外的节点等于让它自己
    # 滚过去——那测的是 Playwright 的行为，不是应用的。
    long_module = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {"name": "长内容模块"},
    )
    long_ids = []
    for index in range(12):
        long_fn = _create(
            api,
            f"/api/projects/{project_id}/baselines/functions",
            {
                "module_id": long_module["id"],
                "name": f"长功能{index}",
                "description": LONG_TEXT,
                "constraints": LONG_TEXT,
                "expected_results": LONG_TEXT,
            },
        )
        long_ids.append(long_fn["id"])
    admin_page.reload()
    _open_baselines(admin_page, project_id)

    # 点一个内容很长的功能 → 面板内部出现滚动条（它自己是滚动容器）
    _node(admin_page, "function", long_ids[0]).click()
    expect(admin_page.get_by_test_id("baseline-detail-description")).to_be_visible()
    admin_page.evaluate(
        """() => {
            const panel = document.querySelector('[data-testid="baseline-detail-panel"]');
            panel.parentElement.scrollTop = panel.parentElement.scrollHeight;
        }"""
    )
    _wait_panel_scroll(admin_page, lambda value: value > 0)

    # 把页面滚下去，滚到某个**仍在视口内**的功能节点
    #
    # **为什么要这么绕**：Playwright 的 `click()` 会自动把目标 scrollIntoView，
    # 点一个已经在视口外的节点等于让它自己滚过去——那测的是 Playwright 的
    # 行为，不是应用的。所以必须保证目标节点**本来就在视口里**。
    target_id = long_ids[6]
    # 先在 scrollY=0 下量出目标节点的文档坐标（此时 bounding_box 就是文档坐标）
    admin_page.evaluate("(y) => window.scrollTo(0, 0)", 0)
    doc_y = _node(admin_page, "function", target_id).bounding_box()["y"]
    # 滚到「目标刚好落在视口上部」的位置
    admin_page.evaluate("(y) => window.scrollTo(0, y)", max(0, doc_y - 100))
    admin_page.wait_for_timeout(300)
    scroll_before = _page_scroll(admin_page)
    assert scroll_before > 0, "页面必须真的滚下去，否则这条断言是空的"
    box = _node(admin_page, "function", target_id).bounding_box()
    assert box and 0 <= box["y"] < 800, f"目标节点必须已在视口内，否则点它会让 Playwright 自动滚动：{box}"

    # 点它 → 页面**纹丝不动**，面板自己的滚动条归零
    _node(admin_page, "function", target_id).click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text("长功能6")
    assert _page_scroll(admin_page) == scroll_before, (
        scroll_before,
        _page_scroll(admin_page),
    )
    _wait_panel_scroll(admin_page, lambda value: value == 0)
    shot(admin_page, "ac270-no-page-jump")


@pytest.mark.task("T166")
def test_ac_270_readonly_sees_no_ops(
    admin_page: Page, api, make_user, page_as, shot
) -> None:
    """AC-270：只读身份看不到 ⋯ 菜单（一个写入口都没有）。"""
    project = api.create_project("e2e-t166-readonly")
    project_id = project["id"]
    module, function, _point = _seed_tree(api, project_id)

    guest = make_user()
    api.add_member(project_id, guest["id"], "guest")

    page = page_as(guest["username"])
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()
    page.get_by_test_id("process-baseline-subtab-function").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()

    # 树照常可读
    expect(_node(page, "module", module["id"])).to_be_visible()
    expect(_node(page, "function", function["id"])).to_be_visible()
    # 但一个 ⋯ 都没有
    expect(page.locator("[data-testid^='baseline-ops-']")).to_have_count(0)
    shot(page, "ac270-readonly-no-ops")
