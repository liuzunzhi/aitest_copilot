"""「已评审」前端展示（15.6 期 T267 · AC-447 / AC-448）

页面入口：项目详情 →「增量分析」Tab → 批次视图主表。

**零新端点**：数据源是既有的 `GET .../applied-labels`（`listAppliedLabels`
在 `web/src/api/index.ts` 早已定义，本期才接线）。

覆盖两件事：

1. **AC-447**：本轮已固化 N 条 → 顶部提示条「本轮已评审 N 条 / 共 M 条」，
   **数字与 `applied-labels` 的 active 条数一致**、M = 主表行数；
   行级【已固化】Tag 只挂在已固化的行上；撤销后（UI 确认）计数减一、
   Tag 消失、行消失——**不刷新页面**（验证面板主动刷新已评审数据）。
2. **AC-448**：累加视图**不显示**提示条与行级【已固化】Tag（D8：跨批次
   无单一归属）——且先断言聚合表有行，排除「表空 → 找不到」的假绿。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 匹配结果行按真实表结构补写（`MockProvider` 默认只判新增，主表一行都没有）；
- 固化 / 撤销 **走真实端点**，断言只针对端点写出的结果。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
    count_label_mappings,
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

# 主表 8 列 + 提示条同屏核对，默认 1280 视口下会被裁到列边缘。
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
    """更宽的已登录页面（主表 8 列 + 顶部提示条同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(api, make_user) -> dict:
    """造一个带**三条** `affected` 结果行的项目（三个不同目标）→ 固化其中两条。

    - `row_x` → 功能「账号密码登录」：**已固化**；
    - `row_y` → 功能「登录失败次数限制」：**已固化**；
    - `row_z` → 功能「支付回调」：**未固化**（N=2 < M=3，能区分「全固化」）。
    """
    project = api.create_project(_name("match-reviewed"))
    module = _create_module(api, project["id"], "登录模块")
    function_x = _create_function(api, project["id"], module["id"], "账号密码登录")
    function_y = _create_function(api, project["id"], module["id"], "登录失败次数限制")
    function_z = _create_function(api, project["id"], module["id"], "支付回调")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [int(item["id"]) for item in chapters]
    )

    chapter_login = by_title.get("2.1 账号密码登录") or int(chapters[3]["id"])
    chapter_limit = by_title.get("2.2 登录失败次数限制") or int(chapters[4]["id"])
    chapter_pay = by_title.get("3 支付模块") or int(chapters[5]["id"])
    row_ids = seed_match_results(
        analysis_id,
        [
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
                "root_chapter_id": chapter_pay,
                "entity_name": "支付回调",
                "matched_target_type": "function",
                "matched_target_id": int(function_z["id"]),
                "category": "affected",
                "impact_level": "low",
                "confidence": 0.60,
                "reasons": ["支付回调处理逻辑受影响。"],
            },
        ],
    )
    # **批次必须标成 `succeeded`**：前端默认只选 `succeeded` 的批次
    # （`pickDefaultBatch`），没标的话批次下拉是空的、主表也是空的。
    mark_analysis_succeeded(analysis_id)

    # ---- 固化前两条（第 3 条**不固化** → N=2 / M=3）----
    response = api.ctx.post(
        f"/api/projects/{project['id']}/incremental/analyses/{analysis_id}"
        "/match-results/apply",
        data={
            "items": [
                {
                    "target_type": "function",
                    "target_id": int(function_x["id"]),
                    "label_type": "affected",
                },
                {
                    "target_type": "function",
                    "target_id": int(function_y["id"]),
                    "label_type": "affected",
                },
            ]
        },
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    assert count_label_mappings(analysis_id) == 2

    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function_x['id']} / {function_y['id']}"
        f" / {function_z['id']} · 结果行 id={row_ids}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "function_x": function_x,
        "function_y": function_y,
        "function_z": function_z,
        "uploaded": uploaded,
        "chapters": chapters,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _applied_labels(api, ctx: dict) -> list[dict]:
    """本批 `applied-labels` 的标签行（接口真实返回）。"""
    response = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses"
        f"/{ctx['analysis_id']}/applied-labels",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    return response.json()["labels"]


def _main_table_rows(page: Page):
    return page.locator(
        "[data-testid='match-entity-table'] tbody tr.ant-table-row"
    )


def _row_of(page: Page, row_id: int):
    """主表里那一行（按实体名称 testid 定位）。"""
    return page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first


def _switch_view(page: Page, label: str) -> None:
    """切换视图（`match-view-switch` 的 Segmented 项：批次视图 / 累加视图）。"""
    page.get_by_test_id("match-view-switch").get_by_text(label).click()


@pytest.mark.task("T267")
def test_ac_447_reviewed_banner_matches_active_labels_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-447：顶部提示条数字与 `applied-labels` 一致；行级 Tag；撤销后同步回落。"""
    ctx = _prepare(api, make_user)
    row_x, row_y, row_z = ctx["row_ids"]

    # **前置断言（防假绿）**：接口确实有 2 条 active、2 条映射
    labels = _applied_labels(api, ctx)
    active = [item for item in labels if item["status"] == "active"]
    assert len(active) == 2, f"前置：应恰有 2 条生效标签，实际：{labels}"

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # 主表 3 行都渲染出来（M=3）
    expect(_main_table_rows(wide_admin_page)).to_have_count(3, timeout=60_000)

    # ---- ① 顶部提示条：N = active 条数、M = 主表行数 ----
    banner = wide_admin_page.get_by_test_id("match-reviewed-banner")
    expect(banner).to_be_visible(timeout=30_000)
    expect(banner).to_contain_text("本轮已评审 2 条 / 共 3 条")
    print("[断言] AC-447：提示条「本轮已评审 2 条 / 共 3 条」= 接口 active 2 条 + 主表 3 行")

    # ---- ② 行级【已固化】Tag：只挂在已固化的两行 ----
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_x}")
    ).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_x}")
    ).to_have_text("已固化")
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_y}")
    ).to_be_visible()
    # 第 3 行没固化 → **不应有** Tag
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_z}")
    ).to_have_count(0)
    print("[断言] 行级 Tag：两条已固化行有「已固化」，未固化行没有")

    # ---- 红线专项：加了 Tag 后行高仍 ≤ 40px（不许被 Tag 撑成两行）----
    heights = wide_admin_page.evaluate(
        "() => Array.from(document.querySelectorAll("
        "\"[data-testid='match-entity-table'] tbody tr.ant-table-row\""
        ")).map(tr => tr.getBoundingClientRect().height)"
    )
    assert heights and max(heights) <= 40, f"行高超过 40px 红线：{heights}"
    print(f"[断言] 红线：主表行高 {heights} ≤ 40px")

    shot(wide_admin_page, "ac447-reviewed-banner")

    # ---- ③ 撤销其中一条（走 UI 确认）→ 不刷新页面，计数减一、Tag 消失 ----
    revoke_btn = wide_admin_page.get_by_test_id(f"match-entity-revoke-{row_x}")
    expect(revoke_btn).to_be_visible()
    revoke_btn.click()
    confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(confirm).to_be_visible(timeout=30_000)
    confirm.locator(".ant-btn").filter(has_text="撤销").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已撤销 1 条", timeout=60_000
    )
    # 该行退出主表 → M 从 3 变 2
    expect(_main_table_rows(wide_admin_page)).to_have_count(2, timeout=60_000)
    # 标签变 cleared → N 从 2 变 1（**不刷新页面**：验证面板撤销后主动刷新已评审数据）
    expect(banner).to_contain_text("本轮已评审 1 条 / 共 2 条", timeout=30_000)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_x}")
    ).to_have_count(0)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_y}")
    ).to_be_visible()
    cleared = [
        item for item in _applied_labels(api, ctx) if item["status"] == "cleared"
    ]
    assert len(cleared) == 1, f"撤销后应有 1 条 cleared，实际：{cleared}"
    print("[断言] 撤销后（不刷新）：提示条变「1 条 / 共 2 条」，被撤行 Tag 消失、另一行仍在")
    shot(wide_admin_page, "ac447-after-revoke")

    # ---- ④ 固化剩余那条（走 UI 勾选 +【应用变更】）→ 展示立刻刷新 ----
    _row_of(wide_admin_page, row_z).get_by_role("checkbox").check()
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
    expect(apply_btn).to_contain_text("应用变更 (1)")
    apply_btn.click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已应用 1 条变更", timeout=60_000
    )
    expect(banner).to_contain_text("本轮已评审 2 条 / 共 2 条", timeout=30_000)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_z}")
    ).to_be_visible()
    print("[断言] 固化后（不刷新）：提示条变「2 条 / 共 2 条」、该行出现【已固化】Tag")
    shot(wide_admin_page, "ac447-after-apply")


@pytest.mark.task("T267")
def test_ac_448_reviewed_not_shown_in_accumulated_view_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-448：批次视图有提示条 + Tag；累加视图（D8）两者都**不显示**。"""
    ctx = _prepare(api, make_user)
    row_x, row_y, _row_z = ctx["row_ids"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(_main_table_rows(wide_admin_page)).to_have_count(3, timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-reviewed-banner")).to_be_visible(
        timeout=30_000
    )
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_x}")
    ).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_y}")
    ).to_be_visible()
    # 只有批次统计条（不是两条统计条并排）
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id("match-aggregate-stats")
    ).to_have_count(0)
    print("[断言] 批次视图：提示条 + 2 个已固化 Tag + 批次统计条（无聚合统计条）")

    # ---- 切到累加视图 ----
    _switch_view(wide_admin_page, "累加视图")
    # **先断言聚合表有 3 行**：表空时「找不到提示条」是假绿
    expect(_main_table_rows(wide_admin_page)).to_have_count(3, timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-aggregate-stats")).to_be_visible(
        timeout=30_000
    )
    # 提示条消失（D8：跨批次无单一归属）
    expect(
        wide_admin_page.get_by_test_id("match-reviewed-banner")
    ).to_have_count(0)
    # 行级【已固化】Tag 也消失（与提示条同一口径）
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_x}")
    ).to_have_count(0)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_y}")
    ).to_have_count(0)
    # 聚合视图只显示聚合统计条
    expect(wide_admin_page.get_by_test_id("match-stats")).to_have_count(0)
    print("[断言] AC-448：累加视图（3 行）无提示条、无已固化 Tag、只有聚合统计条")
    shot(wide_admin_page, "ac448-aggregate-no-banner")

    # ---- 切回批次视图 → 提示条与 Tag 回来 ----
    _switch_view(wide_admin_page, "批次视图")
    expect(wide_admin_page.get_by_test_id("match-reviewed-banner")).to_be_visible(
        timeout=30_000
    )
    expect(wide_admin_page.get_by_test_id("match-reviewed-banner")).to_contain_text(
        "本轮已评审 2 条 / 共 3 条"
    )
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_x}")
    ).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{row_y}")
    ).to_be_visible()
    print("[断言] 切回批次视图：提示条与两个已固化 Tag 恢复")
    shot(wide_admin_page, "ac448-back-to-batch")
