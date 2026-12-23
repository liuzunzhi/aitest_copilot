"""申请队列与代审批的前台核对（AC-41 / 42 / 43 / 44）。

**11 期调整**：项目内申请列表原先在顶层「申请」Tab，
现在合并进「成员」Tab 的「加入申请」二级子 Tab——
入口路径变了，断言内容不变。
"""

import uuid

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.support import token_for

pytestmark = pytest.mark.e2e


def _name(prefix: str) -> str:
    return f"e2e-{prefix}-{uuid.uuid4().hex[:6]}"


@pytest.mark.task("T37")
def test_ac_41_to_44_applications_ui(
    admin_page: Page, api, make_user, page_as, shot
) -> None:
    project = api.create_project(_name("apply"))
    applicant = make_user()
    token = token_for(api.ctx, applicant["username"], applicant["password"])
    api.submit_application(project["id"], token, reason="e2e 申请理由")

    # AC-41：项目内申请列表
    # 11 期：申请不再是顶层 Tab，合并进「成员」Tab 的「加入申请」子 Tab
    admin_page.reload()
    admin_page.get_by_role("row").filter(has_text=project["name"]).get_by_role(
        "button", name="详情"
    ).click()
    # exact=True：顶层「成员」与内层「成员列表」名字互相包含，裸写法会 strict violation
    admin_page.get_by_role("tab", name="成员", exact=True).click()
    admin_page.get_by_test_id("project-members-subtab-applications").click()
    project_row = admin_page.get_by_role("row").filter(has_text=applicant["username"])
    expect(project_row).to_be_visible()
    expect(project_row).to_contain_text("待审批")
    expect(project_row).to_contain_text("e2e 申请理由")
    shot(admin_page, "project-applications")

    # AC-42：我的申请（申请人视角）
    applicant_page = page_as(applicant["username"], path="/applications/mine")
    expect(applicant_page.get_by_role("heading", name="我的申请")).to_be_visible()
    mine = applicant_page.get_by_role("row").filter(has_text=project["name"])
    expect(mine).to_be_visible()
    expect(mine).to_contain_text("待审批")
    shot(applicant_page, "my-applications")

    # AC-43：全局申请记录
    # 16 期 T281（AC-469）：项目详情页内左侧 Sider 已隐藏 → 先点【返回我的项目】
    # 回列表页（Sider 恢复），再点 Sider 的「全局申请」入口。
    admin_page.get_by_test_id("app-back-to-projects").click()
    expect(admin_page.get_by_test_id("app-sider")).to_be_visible()
    admin_page.get_by_role("link", name="全局申请").click()
    expect(admin_page.get_by_role("heading", name="全局申请记录")).to_be_visible()
    global_row = admin_page.get_by_role("row").filter(has_text=applicant["username"])
    expect(global_row).to_be_visible()
    expect(global_row).to_contain_text(project["name"])
    shot(admin_page, "admin-applications-pending")

    # AC-44：代审批，状态即时流转
    global_row.get_by_role("button", name="通过").click()
    expect(admin_page.get_by_role("row").filter(has_text=applicant["username"])).to_have_count(0)

    admin_page.get_by_role("combobox").first.click()
    admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="已通过"
    ).click()
    approved_row = admin_page.get_by_role("row").filter(has_text=applicant["username"])
    expect(approved_row).to_be_visible()
    expect(approved_row).to_contain_text("已通过")
    shot(admin_page, "admin-applications-approved")
