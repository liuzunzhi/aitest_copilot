"""我的项目列表分页（17 期前置小补丁 · T282.1）。

16 期收官后核对截图时发现「我的项目」表格写死 `pagination={false}`：
项目一多就是一整页超长列表（e2e 整轮运行期间截图高达 9383px）。
本用例钉住客户端分页口径（**不改后端 `GET /api/projects` 契约**）：
- 默认 **20 条/页**，显示总数「共 N 条」；
- 超过 20 条时分页器出现第 2 页，第 1 页 20 行，切页可看到最早创建的项目；
- 可切换 **20 / 50 / 100 条/页**，切到 50 后一页装下全部。
"""

import re
import uuid

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def _name(prefix: str) -> str:
    return f"e2e-{prefix}-{uuid.uuid4().hex[:6]}"


@pytest.mark.task("T282.1")
def test_my_projects_list_is_paginated(admin_page, api, shot) -> None:
    # 造 21 个（> 默认 20 条/页）→ 至少 2 页；admin 是创建者即成员，全部进「我的项目」
    names: list[str] = []
    for index in range(21):
        names.append(api.create_project(_name(f"pg{index:02d}"))["name"])
    admin_page.reload()

    table = admin_page.get_by_test_id("project-table")
    expect(table.locator(".ant-table-row").first).to_be_visible()

    # ---- 分页器出现 + 显示总数 ----
    # antd v6 的 data-testid 落在表格内部节点，分页器是它的兄弟节点 → 从 wrapper 往下找
    pagination = admin_page.locator(
        ".ant-table-wrapper:has([data-testid='project-table']) .ant-pagination"
    )
    expect(pagination).to_be_visible()
    total_text = pagination.locator(".ant-pagination-total-text")
    expect(total_text).to_contain_text("共 ")
    total = int(re.search(r"共\s*(\d+)\s*条", total_text.inner_text()).group(1))
    assert total >= 21, f"总数应不少于本次造的 21 条，实际 {total}"
    expect(pagination.locator(".ant-pagination-item-2")).to_be_visible()

    # ---- 第 1 页：默认 20 条；最新创建（最后一条）在，最早创建（第 1 条）不在 ----
    expect(table.locator(".ant-table-row")).to_have_count(20)
    expect(table.get_by_role("row").filter(has_text=names[-1])).to_be_visible()
    expect(table.get_by_role("row").filter(has_text=names[0])).to_have_count(0)
    shot(admin_page, "page1")

    # ---- 第 2 页：最早创建的可见；行数 = min(20, 总数 - 20) ----
    pagination.locator(".ant-pagination-item-2").click()
    expect(table.get_by_role("row").filter(has_text=names[0])).to_be_visible()
    expect(table.locator(".ant-table-row")).to_have_count(min(20, total - 20))
    shot(admin_page, "page2")

    # ---- 切 50 条/页：一页装下（总数 ≤ 50 时第 2 页消失） ----
    size_select = pagination.locator(".ant-pagination-options .ant-select")
    size_select.click()
    admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="50 条/页"
    ).click()
    expect(table.locator(".ant-table-row")).to_have_count(min(50, total))
    expect(table.get_by_role("row").filter(has_text=names[0])).to_be_visible()
    if total <= 50:
        expect(pagination.locator(".ant-pagination-item-2")).to_have_count(0)
    shot(admin_page, "page-size-50")
