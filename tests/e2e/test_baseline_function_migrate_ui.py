"""19 期 T314 · 功能节点「迁移到…」入口（AC-529 / D9）。

覆盖：
1. **AC-529 主链路（管理员）**：基线管理 → 功能节点 `⋯` 菜单出现「迁移到…」→
   点击打开**单功能模式**迁移弹窗（标题含功能名与原模块名；只选「目标模块」，
   不出现「要迁移的功能」多选框；目标选项排除源模块）→ 选目标模块 → 提交 →
   页面提示「功能已迁移」→ 功能节点出现在目标模块下并带「来自源模块」标记；
   API 回查 `module_id == 目标模块`、`moved_from_module_id == 源模块`；
   审计 `baseline.module.migrate` 存在且 before/after 记录正确。
2. **AC-529 非管理员路径**：菜单渲染与既有模块迁移口径一致（`canWrite=false`
   → `⋯` 入口整体不渲染）；以非管理员令牌直调既有 migrate 端点 → 403
   `NOT_PROJECT_ADMIN`，`message` 为中文可读（不含原码）；
   前端错误映射：拦截迁移请求返回 403 `NOT_PROJECT_ADMIN` → 界面 toast
   显示中文「只有项目管理员可以操作」（不露原码，R19），弹窗不关闭、未迁移。

造数：项目 / 模块 / 功能全部走真实接口；迁移走**真实端点**（复用既有
`POST /baselines/modules/{module_id}/migrate`，后端零改）；审计无读端点，按
既有口径直连库查 `audit_logs`。
"""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import text

from tests.e2e.helpers import (
    baseline_node,
    unique_name,
)
from tests.e2e.incremental_helpers import (
    _headers,
    create_function,
    create_module,
)
from tests.e2e.support import (
    USER_PASSWORD,
    _session,
    token_for,
)

pytestmark = pytest.mark.e2e


# ---------------------------------------------------------------- 造数 / 工具


def _prepare(api) -> dict:
    """项目 + 源模块 / 目标模块 + 源模块下的一个功能。"""
    project = api.create_project(unique_name("t314-migrate"))
    project_id = int(project["id"])
    source = create_module(api, project_id, "源模块")
    target = create_module(api, project_id, "目标模块")
    function = create_function(api, project_id, int(source["id"]), "要迁移的功能")
    return {
        "project": project,
        "project_id": project_id,
        "source": source,
        "target": target,
        "function": function,
        "function_id": int(function["id"]),
    }


def _migrate_audit(project_id: int, function_id: int) -> dict | None:
    """取一条 `baseline.module.migrate` 审计行（审计无读端点，只能查库）。"""
    session = _session()
    try:
        row = session.execute(
            text(
                "SELECT action, target_type, before_data, after_data FROM audit_logs "
                "WHERE project_id = :pid AND action = 'baseline.module.migrate' "
                "AND target_id = :tid ORDER BY id DESC LIMIT 1"
            ),
            {"pid": project_id, "tid": str(function_id)},
        ).first()
        if row is None:
            return None

        def _load(value: object) -> dict:
            if isinstance(value, str):
                return json.loads(value)
            return value or {}

        return {
            "action": str(row[0]),
            "target_type": str(row[1]),
            "before_data": _load(row[2]),
            "after_data": _load(row[3]),
        }
    finally:
        session.close()


def _read_function(api, project_id: int, function_id: int) -> dict:
    """按项目查功能（确认迁移后的 module_id / moved_from_module_id）。"""
    response = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions",
        params={"page_size": 200},
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    items = response.json()["items"]
    return next(item for item in items if int(item["id"]) == function_id)


def _open_baseline_tab(page: Page, project_id: int) -> None:
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible(timeout=60_000)


# ---------------------------------------------------------------- AC-529 主链路


@pytest.mark.task("T314")
def test_ac_529_function_migrate_ui(admin_page: Page, api, shot) -> None:
    """AC-529：功能节点「迁移到…」→ 单功能迁移弹窗 → 提交 → 落库 + 审计。"""
    ctx = _prepare(api)
    project_id = ctx["project_id"]
    source_id = int(ctx["source"]["id"])
    target_id = int(ctx["target"]["id"])
    function_id = ctx["function_id"]

    _open_baseline_tab(admin_page, project_id)
    node = baseline_node(admin_page, "function", function_id)
    expect(node).to_be_visible(timeout=60_000)

    # ---- ① 功能节点 ⋯ 菜单出现「迁移到…」 ----
    node.hover()
    ops = admin_page.get_by_test_id(f"baseline-ops-function-{function_id}")
    expect(ops).to_be_visible()
    ops.click()
    menu_item = admin_page.locator(".ant-dropdown:visible").get_by_test_id(
        f"baseline-op-migrate-function-{function_id}"
    )
    expect(menu_item).to_be_visible()
    expect(menu_item).to_have_text("迁移到…")
    admin_page.wait_for_timeout(300)
    shot(admin_page, "ac-529-menu", full_page=False)

    # ---- ② 打开弹窗：标题含功能名 + 原模块名；只选目标模块 ----
    menu_item.click()
    expect(admin_page.locator(".ant-dropdown:visible")).to_have_count(0)
    modal = admin_page.locator(".ant-modal:visible")
    expect(modal).to_be_visible()
    expect(modal.locator(".ant-modal-title")).to_have_text(
        "迁移功能 · 要迁移的功能（来自「源模块」）"
    )
    expect(modal.get_by_test_id("baseline-migrate-single-hint")).to_contain_text(
        "原模块：源模块"
    )
    # 单功能模式：只选目标模块，不出现「要迁移的功能」多选框
    expect(modal.get_by_test_id("baseline-migrate-target-module")).to_be_visible()
    expect(modal.get_by_test_id("baseline-migrate-functions")).to_have_count(0)

    # 目标选项：含「目标模块」、排除源模块「源模块」
    select = (
        modal.locator(".ant-form-item", has_text="目标模块")
        .locator(".ant-select")
        .first
    )
    select.click()
    dropdown = admin_page.locator(".ant-select-dropdown:visible")
    expect(dropdown).to_be_visible()
    options_text = dropdown.inner_text()
    assert "目标模块" in options_text, f"目标选项缺目标模块：{options_text!r}"
    assert "源模块" not in options_text, f"目标选项不应含源模块：{options_text!r}"
    modal_text = modal.inner_text()
    assert re.search(r"#[0-9]+", modal_text) is None, f"弹窗出现裸 id：{modal_text!r}"
    admin_page.wait_for_timeout(300)
    shot(admin_page, "ac-529-modal", full_page=False)
    dropdown.locator(".ant-select-item-option", has_text="目标模块").first.click()
    expect(admin_page.locator(".ant-select-dropdown:visible")).to_have_count(0)

    # ---- ③ 提交迁移 ----
    modal.get_by_role("button", name="迁移", exact=True).click()
    expect(admin_page.locator(".ant-message")).to_contain_text("功能已迁移")
    expect(admin_page.locator(".ant-modal:visible")).to_have_count(0)

    # ---- ④ 页面：功能节点带「来自源模块」标记 ----
    moved_node = baseline_node(admin_page, "function", function_id)
    expect(moved_node).to_be_visible(timeout=30_000)
    expect(moved_node).to_contain_text("来自源模块")
    admin_page.wait_for_timeout(300)
    shot(admin_page, "ac-529-moved")

    # ---- ⑤ API 回查：module_id 改目标、moved_from_module_id 记原模块 ----
    after = _read_function(api, project_id, function_id)
    assert int(after["module_id"]) == target_id, f"module_id 未变目标模块：{after}"
    assert int(after["moved_from_module_id"]) == source_id, (
        f"moved_from_module_id 未记原模块：{after}"
    )

    # ---- ⑥ 审计 baseline.module.migrate 存在且记录正确 ----
    audit = _migrate_audit(project_id, function_id)
    assert audit is not None, "缺少 baseline.module.migrate 审计行"
    assert audit["target_type"] == "baseline_function", audit
    assert int(audit["before_data"]["module_id"]) == source_id, audit
    assert int(audit["after_data"]["module_id"]) == target_id, audit
    assert int(audit["after_data"]["moved_from_module_id"]) == source_id, audit
    print(
        "[断言] AC-529：功能菜单「迁移到…」→ 单功能弹窗（标题含功能/原模块、仅选目标）"
        "→ 提交成功、节点「来自源模块」、module_id/moved_from_module_id/审计均正确"
    )


# ---------------------------------------------------------------- AC-529 非管理员 403


@pytest.mark.task("T314")
def test_ac_529_function_migrate_non_admin_403_ui(
    admin_page: Page, api, make_user, page_as, shot
) -> None:
    """AC-529：非管理员看不到入口（与既有口径一致）+ 403 中文提示不露原码。"""
    ctx = _prepare(api)
    project_id = ctx["project_id"]
    target_id = int(ctx["target"]["id"])
    function_id = ctx["function_id"]

    user = make_user()
    api.add_member(project_id, int(user["id"]), "member")

    # ---- ① 非管理员页面：功能节点可见，但没有任何 ⋯ 操作入口（canWrite 隐藏口径）----
    readonly_page = page_as(user["username"], path=f"/projects/{project_id}")
    readonly_page.get_by_role("tab", name="基线管理").click()
    expect(readonly_page.get_by_test_id("baseline-keyword")).to_be_visible(
        timeout=60_000
    )
    expect(baseline_node(readonly_page, "function", function_id)).to_be_visible(
        timeout=60_000
    )
    expect(
        readonly_page.locator("[data-testid^='baseline-ops-']")
    ).to_have_count(0), "非管理员不应看到任何 ⋯ 操作入口（含功能级迁移）"
    readonly_page.wait_for_timeout(300)
    shot(readonly_page, "ac-529-403", full_page=False)

    # ---- ② 非管理员直调既有 migrate 端点 → 403，message 为中文可读（不露原码）----
    user_token = token_for(api.ctx, user["username"], USER_PASSWORD)
    forbidden = api.ctx.post(
        f"/api/projects/{project_id}/baselines/modules/{ctx['source']['id']}/migrate",
        data={"target_module_id": target_id, "function_ids": [function_id]},
        headers=_headers(api, user_token),
    )
    assert forbidden.status == 403, forbidden.text()
    body = forbidden.json()
    assert body["code"] == "NOT_PROJECT_ADMIN", body
    # 后端 message 为中文整句（「只有项目管理员可以修改功能基线」），不露原码（R19）
    assert body["message"] == "只有项目管理员可以修改功能基线", body
    assert "NOT_PROJECT_ADMIN" not in body["message"], "提示不得露原码"
    # 权限拒绝不得产生任何变更
    still = _read_function(api, project_id, function_id)
    assert int(still["module_id"]) == int(ctx["source"]["id"]), (
        f"403 后功能不得被迁移：{still}"
    )

    # ---- ③ 前端 403 中文映射：拦迁移请求返回 403 NOT_PROJECT_ADMIN → toast 中文 ----
    def _forbid(route):
        if route.request.method == "POST":
            route.fulfill(
                status=403,
                content_type="application/json",
                body=json.dumps(
                    {"code": "NOT_PROJECT_ADMIN", "message": "只有项目管理员可以操作"},
                    ensure_ascii=False,
                ),
            )
            return
        route.continue_()

    pattern = re.compile(r".*/baselines/modules/\d+/migrate$")
    admin_page.route(pattern, _forbid)
    try:
        _open_baseline_tab(admin_page, project_id)
        node = baseline_node(admin_page, "function", function_id)
        expect(node).to_be_visible(timeout=60_000)
        node.hover()
        admin_page.get_by_test_id(f"baseline-ops-function-{function_id}").click()
        admin_page.locator(".ant-dropdown:visible").get_by_test_id(
            f"baseline-op-migrate-function-{function_id}"
        ).click()
        modal = admin_page.locator(".ant-modal:visible")
        expect(modal).to_be_visible()
        modal.locator(".ant-form-item", has_text="目标模块").locator(
            ".ant-select"
        ).first.click()
        admin_page.locator(
            ".ant-select-dropdown:visible .ant-select-item-option", has_text="目标模块"
        ).first.click()
        expect(admin_page.locator(".ant-select-dropdown:visible")).to_have_count(0)
        modal.get_by_role("button", name="迁移", exact=True).click()

        message = admin_page.locator(".ant-message")
        expect(message).to_contain_text("只有项目管理员可以操作", timeout=30_000)
        message_text = message.inner_text()
        assert "NOT_PROJECT_ADMIN" not in message_text, (
            f"界面提示不得露原码：{message_text!r}"
        )
        # 失败不关闭弹窗（用户可改选或取消）
        expect(modal).to_be_visible()
        admin_page.keyboard.press("Escape")
    finally:
        admin_page.unroute(pattern)
    print(
        "[断言] AC-529：非管理员无 ⋯ 入口；真实 API 403 中文 message；"
        "前端 403 映射 toast「只有项目管理员可以操作」不露原码"
    )
