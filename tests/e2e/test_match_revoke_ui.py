"""【撤销】匹配结论的前台闭环（15.6 期 T266 · AC-437 前端部分）

页面入口：项目详情 →「增量分析」Tab（**15 期 T244.5：顶层 Tab 名已从
「精准比对」改回「增量分析」**，见 tasks.md §6 偏差 #57）。

覆盖五件事（AC-437）：

1. **【撤销】按钮出现在操作列**——与【应用变更】**位置分离、文案不同**（R21）；
2. **二次确认弹窗**：默认原因 = 误判、**列出实体名与匹配到的基线**；
3. **确认后该行消失**（`archived` 退出主表）；
4. **标签失效 + 映射行仍在**（AC-433 的数据侧证据：撤销后标签 `cleared`，
   映射行**保留**——映射行删了 → 产出段的 `clear_previous` 找不到标签 →
   **游离标签越积越多**）；
5. **累加视图下【撤销】不可用**（AC-413 / D7：累加视图是跨批次聚合，
   一行不属于任何单一批次 → 没有「这一批的映射行」可撤）。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 匹配结果行按真实表结构补写（`MockProvider` 默认只判新增，主表一行都没有）；
- 固化 / 撤销 **走真实端点**，不断言「造出来的数据」——只断言端点写出的结果。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
    count_label_mappings,
    count_labels,
    mark_analysis_succeeded,
    seed_match_results,
)
from tests.e2e.incremental_helpers import (
    approve_snapshot as _approve_snapshot,
)
from tests.e2e.incremental_helpers import (
    create_function as _create_function,
)
from tests.e2e.incremental_helpers import (
    create_match_analysis as _create_match_analysis,
)
from tests.e2e.incremental_helpers import (
    create_module as _create_module,
)
from tests.e2e.incremental_helpers import (
    list_chapters as _chapters,
)
from tests.e2e.incremental_helpers import (
    open_match_panel as _open_match_panel,
)
from tests.e2e.incremental_helpers import (
    upload_and_activate as _upload_and_activate,
)
from tests.e2e.incremental_helpers import (
    _headers,
)

pytestmark = pytest.mark.e2e

# 主表 8 列 + 提示条 + 操作列两个按钮同屏核对，默认 1280 视口下截图会裁到列边缘。
VIEWPORT = {"width": 1680, "height": 950}

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。

### 2.2 登录失败次数限制

连续 5 次输入错误密码后账号被锁定。

## 3 支付模块

支付回调处理与对账。
"""


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（主表 8 列 + 提示条同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录 / 匹配结果行的项目。

    **两条 `affected` 行**：撤销是「撤掉一条已固化的受影响行」——
    行必须**已有映射行**才有东西可撤（没有映射 → 404「无可撤销的映射」）。
    """
    project = api.create_project(_name("match-revoke"))
    module = _create_module(api, project["id"], "登录模块")
    function_x = _create_function(api, project["id"], module["id"], "账号密码登录")
    function_y = _create_function(api, project["id"], module["id"], "登录失败次数限制")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [int(item["id"]) for item in chapters]
    )

    chapter_login = by_title.get("2.1 账号密码登录") or int(chapters[3]["id"])
    chapter_limit = by_title.get("2.2 登录失败次数限制") or int(chapters[4]["id"])
    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": chapter_limit,
                "entity_name": "登录失败次数限制",
                "matched_target_type": "function",
                "matched_target_id": int(function_y["id"]),
                "category": "affected",
                "impact_level": "medium",
                "confidence": 0.81,
                "reasons": ["依赖「账号密码登录」的实现。"],
            },
            {
                "root_chapter_id": chapter_login,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function_x["id"]),
                "category": "affected",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能「账号密码登录」指向同一个业务能力。"],
            },
        ],
    )
    # **批次必须标成 `succeeded`**：前端默认只选 `succeeded` 的批次
    # （`pickDefaultBatch`），没标的话批次下拉是空的、主表也是空的。
    mark_analysis_succeeded(analysis_id)
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function_x['id']} / {function_y['id']}"
        f" · 结果行 id={row_ids} —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "function_x": function_x,
        "function_y": function_y,
        "uploaded": uploaded,
        "chapters": chapters,
        "by_title": by_title,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _row_of(page: Page, row_id: int):
    """主表里那一行（按实体名定位）。"""
    return page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first


def _select_row(page: Page, row_id: int) -> None:
    """勾选主表的一行（点行首复选框）。"""
    _row_of(page, row_id).get_by_role("checkbox").check()


def _apply_all(api, ctx: dict, items: list[dict]) -> None:
    """【应用变更】——先固化出标签 + 映射行，撤销才有东西可撤。"""
    response = api.ctx.post(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses/{ctx['analysis_id']}"
        "/match-results/apply",
        data={"items": items},
        headers=_headers(api),
    )
    assert response.status == 200, response.text()


@pytest.mark.task("T266")
def test_match_revoke_confirm_and_row_disappears_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """撤销全链路：确认弹窗 → 确认 → 该行消失 + 标签失效 + 映射行仍在。"""
    ctx = _prepare(api, make_user)
    project_id = ctx["project"]["id"]
    function_x_id = int(ctx["function_x"]["id"])
    # **行 id 与实体的对应关系**（`_prepare` 里的插入顺序）：
    # `row_ids[0]` = 登录失败次数限制（对应 `function_y`）
    # `row_ids[1]` = 账号密码登录（对应 `function_x`）
    row_limit, row_login = ctx["row_ids"]

    # ---- 先固化两条 → 两条都有映射行（撤销的前提）----
    _apply_all(
        api,
        ctx,
        [
            {
                "target_type": "function",
                "target_id": function_x_id,
                "label_type": "affected",
            },
            {
                "target_type": "function",
                "target_id": int(ctx["function_y"]["id"]),
                "label_type": "affected",
            },
        ],
    )
    assert count_labels(project_id, "function", function_x_id) == 1
    assert count_label_mappings(ctx["analysis_id"]) == 2
    print("[断言] 造数前置：两条生效标签 + 两条映射行")

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )

    # ---- ① 操作列出现【撤销】（与【应用变更】位置分离、文案不同）----
    revoke_btn = wide_admin_page.get_by_test_id(f"match-entity-revoke-{row_login}")
    expect(revoke_btn).to_be_visible()
    expect(revoke_btn).to_have_text("撤销")
    # **两个按钮都在**、且**不是同一个按钮**（R21：位置分离、文案不同）
    detail_btn = wide_admin_page.get_by_test_id(f"match-entity-detail-{row_login}")
    expect(detail_btn).to_be_visible()
    expect(detail_btn).to_have_text("详情")
    shot(wide_admin_page, "t266-revoke-button")

    # ---- ② 二次确认弹窗：默认原因 = 误判、列出实体名与基线 ----
    revoke_btn.click()
    confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(confirm).to_be_visible(timeout=30_000)
    expect(confirm).to_contain_text("账号密码登录")
    # **默认原因 = 误判**（后端 `CLEAR_REASONS` 的 `misjudged`）
    expect(confirm).to_contain_text("误判")
    # **列出匹配到的基线**——用户点撤销时记不住是哪一行
    body = wide_admin_page.get_by_test_id("match-revoke-confirm-body")
    expect(body).to_be_visible()
    expect(body).to_contain_text("匹配到的基线")
    # **等 antd 的 zoom 入场动画结束再截图**：动画期间元素已「可见」
    # （有尺寸），但画面上还是 opacity 0 → 截出来**只有页面、没有弹窗**。
    wide_admin_page.wait_for_timeout(500)
    shot(wide_admin_page, "t266-revoke-confirm", full_page=False)

    # **取消不撤销**：标签仍在、行还在
    wide_admin_page.locator(".ant-modal-confirm .ant-btn").filter(
        has_text="取消"
    ).click()
    expect(wide_admin_page.locator(".ant-modal-confirm")).to_be_hidden(timeout=30_000)
    assert count_labels(project_id, "function", function_x_id) == 1, "取消不应撤销"
    assert wide_admin_page.get_by_test_id(
        f"match-entity-name-{row_login}"
    ).is_visible(), "取消后该行应仍在"
    print("[断言] 取消二次确认：标签仍在、行仍在")

    # ---- ③ 确认 → 该行消失 + 标签失效 + 映射行仍在 ----
    revoke_btn.click()
    confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(confirm).to_be_visible(timeout=30_000)
    confirm.locator(".ant-btn").filter(has_text="撤销").click()

    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已撤销 1 条", timeout=60_000
    )
    # **该行消失**（`archived` 退出主表）
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-name-{row_login}")
    ).to_have_count(0, timeout=60_000)
    # **另一行不受影响**
    expect(wide_admin_page.get_by_test_id(f"match-entity-name-{row_limit}")).to_be_visible()
    shot(wide_admin_page, "t266-revoke-success")

    # ---- ④ 标签失效（AC-433 的数据侧）----
    # **`status=all`**：`GET /baselines/labels` 默认只返回 `active` 的标签——
    # 撤销后标签已 `cleared`，不显式要 `all` 就**查不到它**（查不到 ≠ 已撤销）。
    labels = api.ctx.get(
        f"/api/projects/{project_id}/baselines/labels"
        f"?target_type=function&target_id={function_x_id}&status=all",
        headers=_headers(api),
    ).json()["items"]
    cleared = [row for row in labels if row["status"] == "cleared"]
    assert len(cleared) == 1, f"被撤销的标签应置 cleared，实际：{labels}"
    assert cleared[0]["clear_reason"] == "misjudged"
    # **生效标签数归零**
    assert count_labels(project_id, "function", function_x_id) == 0
    # **映射行仍在**（撤销**不删**映射行——它是「这一轮产出过这条标签」的历史）
    assert count_label_mappings(ctx["analysis_id"]) == 2, "撤销**不能**删映射行"
    print("[断言] AC-433：标签 cleared + 原因 misjudged + 生效标签 0 条 + 映射行 2 行仍在")

    # ---- 持久化：刷新后该行仍不在主表 ----
    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-name-{row_login}")
    ).to_have_count(0)
    print("[断言] 持久化：刷新后被撤销的行仍不在主表")


@pytest.mark.task("T266")
def test_match_revoke_not_available_in_accumulated_view_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """累加视图下【撤销】**不可用**（AC-413 / D7）。

    累加视图是**跨批次**聚合，一行不属于任何单一批次 →
    没有「这一批的映射行」可撤。
    """
    ctx = _prepare(api, make_user)
    row_x = ctx["row_ids"][0]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # 批次视图下【撤销】在
    expect(wide_admin_page.get_by_test_id(f"match-entity-revoke-{row_x}")).to_be_visible()

    # 切到累加视图
    wide_admin_page.get_by_test_id("match-view-switch").get_by_text("累加视图").click()
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # **先断言累加视图真的有行**——否则「没有【撤销】按钮」这条断言
    # 在**表里一行都没有**时也会通过（**假绿**）：
    # 「表是空的」和「表里有行但没撤销按钮」是两回事，只有先钉住前者
    # 排除掉，后者的断言才有意义。
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(2, timeout=60_000)
    # **累加视图里没有【撤销】按钮**
    expect(
        wide_admin_page.locator("[data-testid^='match-entity-revoke-']")
    ).to_have_count(0)
    shot(wide_admin_page, "t266-aggregate-readonly")
    print("[断言] 累加视图下【撤销】不可用（跨批次无单一归属 → 无映射可撤）")


@pytest.mark.task("T266")
def test_match_revoke_keeps_row_height_and_no_overflow_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**红线专项**：加【撤销】后行高 ≤ 40px + 表头单行 + 无横向溢出。

    **为什么必须有这条**：15 期 T239 实测踩过——**操作列变宽会压折表头、
    行高失控**（15 期加【详情】按钮时发现行高从 33px 涨到 41px）。
    本期操作列从「一个按钮」变「两个按钮」，宽度 90 → 150px，
    **必须重新量一遍**。

    **量的是 `tr.ant-table-row`（数据行）**：antd 的 `tbody tr` 还包含
    测量行（`ant-table-measure-row`）与空状态行——量到它们等于什么都没量。
    """
    ctx = _prepare(api, make_user)
    row_login = ctx["row_ids"][1]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # **等批次被自动选中**：批次列表是 mount 时拉的，选中后主表才有数据行
    # （不等 → 量到的是空状态行，不是数据行）。
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(2, timeout=60_000)

    metrics = wide_admin_page.evaluate(
        """() => {
      const table = document.querySelector('[data-testid="match-entity-table"]');
      const rows = [...table.querySelectorAll('tbody tr.ant-table-row')];
      const headerCells = [...table.querySelectorAll('thead th')];
      const wrap = table.querySelector('.ant-table-content');
      return {
        rowHeights: rows.map((r) => Math.round(r.getBoundingClientRect().height)),
        // **表头折行**：antd `size="small"` 的表头本身约 39px，
        // 折成两行会明显更高 → 阈值取 44px
        headerWrapped: headerCells
          .filter((h) => h.getBoundingClientRect().height > 44)
          .map((h) => h.textContent.trim()),
        scrollWidth: wrap ? wrap.scrollWidth : 0,
        clientWidth: wrap ? wrap.clientWidth : 0,
      };
    }"""
    )
    print(f"[测量] 数据行高 = {metrics['rowHeights']}")
    print(f"[测量] 表头折行 = {metrics['headerWrapped']}")
    print(
        f"[测量] 横向 scrollWidth={metrics['scrollWidth']} "
        f"clientWidth={metrics['clientWidth']}"
    )

    assert metrics["rowHeights"], "没量到数据行——主表是空的？"
    assert max(metrics["rowHeights"]) <= 40, (
        f"行高 {max(metrics['rowHeights'])} > 40（操作列变宽撑高了行）"
    )
    assert not metrics["headerWrapped"], f"表头折行：{metrics['headerWrapped']}"
    assert metrics["scrollWidth"] <= metrics["clientWidth"], "表格横向溢出"
    shot(wide_admin_page, "t266-layout-redlines")
    print("[断言] 红线：行高 ≤ 40px + 表头单行 + 无横向溢出")
