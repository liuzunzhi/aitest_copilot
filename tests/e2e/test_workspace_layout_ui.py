"""工作区布局：项目内隐藏左侧导航栏 + 【返回我的项目】（16 期 T281 · AC-469）。

覆盖：

- **AC-469**：进入 `/projects/:id` → 左侧导航栏**不可见**；点【返回我的项目】→
  回 `/projects` 且导航栏**恢复**；
- **对照（防正则写宽误伤）**：`/projects/available` 与 `/admin/*` 页 Sider **仍在**；
- **宽度**：项目内内容区比列表页**宽约 200px**（Sider 让出来的宽度）；
- **R16**：顶层 tablist 仍是 **8 个**。

造数口径：项目走真实接口；其余全部是真实页面操作（不写库）。
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name

pytestmark = pytest.mark.e2e


@pytest.mark.task("T281")
def test_t281_ac_469_project_hides_sider_and_back_restores(
    admin_page: Page, api, shot
) -> None:
    """项目内 Sider 隐藏；【返回我的项目】回列表页且 Sider 恢复。"""
    project = api.create_project(_name("workspace"))
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        " —— 这条是我造的，请勿同时操作"
    )

    page = admin_page
    # **先刷新列表**：`admin_page` 夹具在建项目之前已加载过 `/projects`，
    # 不刷新看不到刚建的那一行（全量跑时页面早加载完，必现）。
    page.reload()
    # ---- 列表页：Sider 在（对照）----
    expect(page).to_have_url(re.compile(r"/projects/?$"))
    expect(page.get_by_test_id("app-sider")).to_be_visible()
    expect(page.get_by_role("link", name="我的项目")).to_be_visible()
    list_box = page.locator(".ant-layout-content").bounding_box()
    assert list_box is not None, "列表页内容区应可见"
    list_width = list_box["width"]
    shot(page, "ac-469-list-with-sider")

    # ---- 进项目详情：Sider 不可见 + 返回按钮可见 ----
    page.get_by_role("row").filter(has_text=project["name"]).get_by_role(
        "button", name="详情"
    ).click()
    expect(page.get_by_test_id("project-overview")).to_be_visible(timeout=30_000)
    expect(page.get_by_test_id("app-sider")).to_have_count(0)
    expect(page.get_by_role("link", name="我的项目")).to_have_count(0)
    expect(page.get_by_test_id("app-back-to-projects")).to_be_visible()

    # R16：顶层 tablist 仍是 8 个
    tabs = page.get_by_role("tablist").first.get_by_role("tab")
    expect(tabs).to_have_count(8)

    # 内容区宽度 +200px（Sider 让出来的宽度）
    project_box = page.locator(".ant-layout-content").bounding_box()
    assert project_box is not None, "项目页内容区应可见"
    delta = project_box["width"] - list_width
    assert 190 <= delta <= 210, f"内容区应比列表页宽约 200px（实测 {delta:.0f}px）"
    shot(page, "ac-469-project-no-sider")
    print(
        f"[断言] AC-469：项目内 Sider 隐藏（app-sider=0）、返回按钮可见、"
        f"顶层 Tab=8、内容区宽 +{delta:.0f}px"
    )

    # ---- 点【返回我的项目】→ 回列表页且 Sider 恢复 ----
    page.get_by_test_id("app-back-to-projects").click()
    expect(page).to_have_url(re.compile(r"/projects/?$"))
    expect(page.get_by_test_id("app-sider")).to_be_visible()
    expect(page.get_by_role("link", name="我的项目")).to_be_visible()
    expect(page.get_by_role("heading", name="我的项目")).to_be_visible()
    shot(page, "ac-469-back-restored")
    print("[断言] AC-469：点【返回我的项目】回 /projects 且 Sider 恢复")


@pytest.mark.task("T281")
def test_t281_available_and_admin_pages_keep_sider(admin_page: Page, shot) -> None:
    """对照：`/projects/available` 与 `/admin/*` 不是项目详情 → Sider 仍在（防正则写宽误伤）。"""
    page = admin_page

    page.goto("/projects/available")
    expect(page.get_by_role("heading", name="可申请项目")).to_be_visible()
    expect(page.get_by_test_id("app-sider")).to_be_visible()
    expect(page.get_by_role("link", name="我的项目")).to_be_visible()
    shot(page, "ac-469-available-keeps-sider")

    page.goto("/admin/settings")
    expect(page.get_by_role("heading", name="系统设置")).to_be_visible()
    expect(page.get_by_test_id("app-sider")).to_be_visible()
    print("[断言] 对照：/projects/available 与 /admin/settings 的 Sider 仍在")
