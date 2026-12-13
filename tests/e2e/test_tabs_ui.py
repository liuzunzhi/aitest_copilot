"""项目详情页 8 个 Tab 逐个点开（T110 · AC-180 / T115 · AC-194）。

**为什么要有这条**：08 期给项目详情页加了第 9 个 Tab「测试用例」，
09 期 T115 又加了第 10 个 Tab「自动化执行」——
Tab 越多，任何一个 Tab 的渲染报错都会让整页白屏。
这条用例逐个点开 8 个 Tab，每个都要断言**内容区真的渲染出来了**
（不是「没报错」），顺带确认 Tab 的顺序没被打乱。

**11 期调整**：顶层 Tab 从 10 个收敛到 8 个——「版本快照」并进「文档」、
「申请」并进「成员」，顶层顺序也重排了。

**顶层计数要限定顶层 tablist**：antd 的两层 `Tabs` **都**用 `role="tab"`——
进了「基线管理」或「成员」之后直接 `get_by_role("tab")` 会把内层的子 Tab 也数进去
（8 + 2 = 10）。断言顶层要写 `get_by_role("tablist").first.get_by_role("tab")`
（顶层 tablist 在 DOM 里排第一）。

**点击要用 `exact=True`**：Playwright 的 `get_by_role(name=)` 默认是**子串匹配**——
顶层「成员」与内层「成员列表」名字互相包含，裸写法会 strict mode violation。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name

pytestmark = pytest.mark.e2e

# 8 个顶层 Tab 的名字与顺序（概览 / 文档 / 基线管理 / 增量分析 / 测试点 / 测试用例 / 自动化执行 / 成员）
#
# **15 期 T244 旧轨退役**：旧轨的「增量分析」Tab 已下线（顶层 **9 → 8** 个）。
# **15 期 T244.5 Tab 名回归**：新链路的 Tab 名从「精准比对」**改回「增量分析」**
# （「精准比对」是 T239.3 实现时自起的名字，规格从未定过；双轨制过渡期结束后
# 新链路成为唯一入口，入口名不该变——见 tasks.md §6 偏差 #57）。
TAB_NAMES = [
    "概览",
    "文档",
    "基线管理",
    "增量分析",
    "测试点",
    "测试用例",
    "自动化执行",
    "成员",
]

# 每个 Tab 内容区的锚点（`data-testid`）——用来证明「真的渲染了」。
TAB_ANCHORS = {
    "概览": "project-overview",
    "文档": "document-table",
    "基线管理": "baseline-keyword",
    "增量分析": "match-panel",
    "测试点": "test-point-analysis-table",
    "测试用例": "test-case-analysis-table",
    "自动化执行": "automation-asset-table",
    "成员": "member-table",
}


@pytest.mark.task("T110")
def test_ac_180_all_nine_tabs_render(admin_page: Page, api, shot) -> None:
    """8 个顶层 Tab 逐个点开，每个都断言内容区渲染出来了。"""
    project = api.create_project(_name("tabs"))
    admin_page.reload()
    admin_page.get_by_role("row").filter(has_text=project["name"]).get_by_role(
        "button", name="详情"
    ).click()

    # 顶层 tablist 在 DOM 里排第一（内层的在顶层 content-holder 里面）
    tabs = admin_page.get_by_role("tablist").first.get_by_role("tab")
    # 顺序不能被打乱——「自动化执行」必须在「测试用例」之后，「成员」是最后一个
    expect(tabs).to_have_count(len(TAB_NAMES))
    for index, name in enumerate(TAB_NAMES):
        expect(tabs.nth(index)).to_contain_text(name)

    for name in TAB_NAMES:
        # exact=True：顶层「成员」与内层「成员列表」名字互相包含，裸写法会 strict violation
        admin_page.get_by_role("tab", name=name, exact=True).click()
        anchor = TAB_ANCHORS[name]
        if anchor:
            expect(admin_page.get_by_test_id(anchor)).to_be_visible()
        # Tab 选中态确实落在刚点的那个上
        expect(admin_page.get_by_role("tab", name=name, exact=True)).to_have_attribute(
            "aria-selected", "true"
        )

    shot(admin_page, "tabs")


@pytest.mark.task("T110")
def test_ac_180_test_cases_tab_is_last_and_usable(admin_page: Page, api, shot) -> None:
    """第 9 个 Tab「测试用例」可用：写入口在、读入口在、空态文案正确。"""
    project = api.create_project(_name("tab-tc"))
    admin_page.reload()
    admin_page.get_by_role("row").filter(has_text=project["name"]).get_by_role(
        "button", name="详情"
    ).click()
    admin_page.get_by_role("tab", name="测试用例").click()

    expect(admin_page.get_by_test_id("test-case-analysis-table")).to_be_visible()
    expect(admin_page.get_by_test_id("test-case-table")).to_be_visible()
    # 项目管理员：写入口都在
    expect(admin_page.get_by_test_id("test-case-analysis-create-btn")).to_be_visible()
    expect(admin_page.get_by_test_id("test-case-create-btn")).to_be_visible()
    expect(admin_page.get_by_test_id("test-case-export-btn")).to_be_visible()
    # 空态文案（「还没有测试用例」在生成记录卡与用例表各出现一次，
    # 「还没有测试用例生成记录」是另一句，用 exact 区分开）
    expect(admin_page.get_by_text("还没有测试用例生成记录", exact=True)).to_be_visible()
    expect(admin_page.get_by_text("还没有测试用例", exact=True)).to_be_visible()
    shot(admin_page, "test-cases-tab")
