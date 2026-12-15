"""章节树「已分析 ×N」角标（15.5 期 T252 · AC-418）。

覆盖 AC-418 的四段判据：

- **角标显示**：某章分析过 1 次 → 节点显示「已分析 ×1」；
- **勾选可点**：置灰**不等于**禁用——勾选框可点，**重复勾选 = 新批次**；
- **点角标不改勾选**（rc-tree 冒泡坑，15 期 T239 踩过）；
- **角标 ×1 → ×2**：新批次建好后角标变成「已分析 ×2」；
- **扩散命中的章节无角标**（角标只标**分析根**）。

造数口径沿用 15 期：项目 / 文档 / 快照 / 分析记录走真实接口，
匹配结果行按真实表结构补写（`MockProvider` 默认只判新增，主表一行都没有）。
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import text

from tests.e2e.helpers import unique_name as _name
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
    upload_and_activate as _upload_and_activate,
)
from tests.e2e.support import mark_analysis_succeeded, seed_match_results

pytestmark = pytest.mark.e2e

# 主表 10 列 + 左树 + 详情抽屉，默认 1280 视口下截图会裁到列与抽屉边缘。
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
    """更宽的已登录页面。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare_project(api, make_user, *, prefix: str = "match-badge") -> dict:
    """造一个带文档 / 快照 / **一个已成功批次**的项目。

    **批次只勾选「2.1 账号密码登录」一章**——这样左树上：
    - 那一章是**分析根** → 应该有角标；
    - 其它章**不是**分析根（只是扩散命中或没勾）→ **不该有角标**。
    """
    project = api.create_project(_name(prefix))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    chapter_ids = [int(item["id"]) for item in chapters]
    # **只勾第 4 章**（2.1 账号密码登录）
    root_chapter_id = chapter_ids[3]

    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [root_chapter_id]
    )
    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": root_chapter_id,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function["id"]),
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能「账号密码登录」指向同一个业务能力。"],
            },
        ],
    )
    # **置成 succeeded**（口径 B：只统计成功批次）
    mark_analysis_succeeded(analysis_id)

    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 根章节 id={root_chapter_id}"
        f" · 功能 id={function['id']} · 结果行 id={row_ids}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "function": function,
        "chapters": chapters,
        "chapter_ids": chapter_ids,
        "root_chapter_id": root_chapter_id,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
        "revision_id": int(revision["id"]),
    }


def _tree_nodes(page: Page):
    """左树当前**可见**的章节节点（按树里的顺序）。

    **节点容器上挂 `data-testid="match-tree-item-{id}"`**：rc-tree 把 treeData
    节点上的 `data-*` 透传到 `.ant-tree-treenode` 根节点，而**勾选状态只体现在
    那个根节点的 `aria-checked` 上**。
    """
    return page.locator("[data-testid^='match-tree-item-']")


def _wait_tree_rendered(page: Page, expected: int) -> None:
    """等左树把**全部**章节渲染出来（章节是异步拉的）。"""
    expect(_tree_nodes(page)).to_have_count(expected, timeout=60_000)


def _checked_tree_ids(page: Page) -> list[int]:
    """左树当前被勾选的章节 id（读节点根上的 `aria-checked`）。"""
    nodes = _tree_nodes(page)
    total = nodes.count()
    checked: list[int] = []
    for index in range(total):
        node = nodes.nth(index)
        testid = node.get_attribute("data-testid") or ""
        if node.get_attribute("aria-checked") == "true":
            checked.append(int(testid.rsplit("-", 1)[-1]))
    return checked


def _open_panel(page: Page, project_id: int) -> None:
    """进项目详情 →「增量分析」Tab。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)


@pytest.mark.task("T252")
def test_ac_418_analyzed_badge_shows_and_stays_clickable(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-418：分析过的章显示「已分析 ×1」，**勾选可点**，**点角标不改勾选**。"""
    ctx = _prepare_project(api, make_user, prefix="match-ac418")
    project_id = ctx["project"]["id"]
    root_id = ctx["root_chapter_id"]

    _open_panel(wide_admin_page, project_id)
    _wait_tree_rendered(wide_admin_page, len(ctx["chapters"]))

    # ---- ① 角标显示「已分析 ×1」----
    badge = wide_admin_page.get_by_test_id(f"match-analyzed-badge-{root_id}")
    expect(badge).to_be_visible(timeout=30_000)
    expect(badge).to_contain_text("已分析 ×1")

    # ---- ② 置灰 ≠ 禁用：勾选框可点 ----
    #
    # **rc-tree 的复选框是 `<span role="checkbox">`**（不是 `<input>`）——
    # `@rc-component/tree` 的 `TreeNode.js` 里 `checkboxNode` 是个 span，
    # 带 `role="checkbox"` + `aria-checked` / `aria-disabled`。
    node = wide_admin_page.get_by_test_id(f"match-tree-item-{root_id}")
    checkbox = node.get_by_role("checkbox").first
    expect(checkbox).to_be_visible()
    # **可点 = 没被禁用**（`aria-disabled` 不是 `"true"`）
    assert checkbox.get_attribute("aria-disabled") != "true", (
        "已分析角标**不该**禁用勾选框（重复勾选 = 新批次，AC-418）"
    )
    # **标题置灰**（轻微：`opacity` 落在 (0, 1) 之间）
    opacity = wide_admin_page.get_by_test_id(
        f"match-tree-title-{root_id}"
    ).evaluate("el => getComputedStyle(el).opacity")
    assert 0 < float(opacity) < 1, f"标题应轻微置灰，实测 opacity={opacity}"
    print(f"[断言] 角标「已分析 ×1」· 标题置灰 opacity={opacity} · 勾选框可点")

    # ---- ③ 点角标**不改勾选**（rc-tree 冒泡坑）----
    # **先取消勾选**：默认批次会把分析根自动勾上，点了角标若冒泡就会**切掉**。
    wide_admin_page.get_by_test_id("match-tree-clear").click()
    expect(wide_admin_page.get_by_test_id("match-tree-clear")).to_be_visible()
    before = _checked_tree_ids(wide_admin_page)

    badge.click()
    wide_admin_page.wait_for_timeout(500)
    after = _checked_tree_ids(wide_admin_page)
    assert after == before, (
        f"点角标**不该**改勾选状态：{before} → {after}"
        "（rc-tree 冒泡坑，15 期 T239 踩过）"
    )
    print(f"[断言] 点角标后勾选状态不变（{before} → {after}）")
    shot(wide_admin_page, "ac418-badge-1x")

    # ---- ④ 其它章**没有**角标（角标只标分析根）----
    for chapter_id in ctx["chapter_ids"]:
        if chapter_id == root_id:
            continue
        expect(
            wide_admin_page.get_by_test_id(f"match-analyzed-badge-{chapter_id}")
        ).to_have_count(0)
    print("[断言] 非分析根的章节**无**角标（角标只标分析根）")


@pytest.mark.task("T252")
def test_ac_418_badge_count_increases_after_new_batch(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-418 后半：再跑一批 → 角标从「×1」变成「×2」。"""
    ctx = _prepare_project(api, make_user, prefix="match-ac418b")
    project_id = ctx["project"]["id"]
    root_id = ctx["root_chapter_id"]

    _open_panel(wide_admin_page, project_id)
    _wait_tree_rendered(wide_admin_page, len(ctx["chapters"]))
    badge = wide_admin_page.get_by_test_id(f"match-analyzed-badge-{root_id}")
    expect(badge).to_contain_text("已分析 ×1")

    # **建第二个批次**（同一章）并置成 succeeded —— 模拟「重复勾选发起新批次」。
    from tests.e2e.incremental_helpers import _headers

    response = api.ctx.post(
        f"/api/projects/{project_id}/incremental/match-analyses",
        data={
            "baseline_revision_id": ctx["revision_id"],
            "chapter_ids": [root_id],
        },
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    new_analysis_id = int(response.json()["analysis_id"])
    seed_match_results(
        new_analysis_id,
        [
            {
                "root_chapter_id": root_id,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(ctx["function"]["id"]),
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.93,
                "reasons": ["第二轮匹配。"],
            },
        ],
    )
    mark_analysis_succeeded(new_analysis_id)
    print(
        f"[造数登记] 第二个批次 id={new_analysis_id}（同章 {root_id}）"
        " —— 这几条是我造的，请勿同时操作"
    )

    # **刷新页面** → 角标应变成「已分析 ×2」
    wide_admin_page.reload()
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    _wait_tree_rendered(wide_admin_page, len(ctx["chapters"]))

    badge = wide_admin_page.get_by_test_id(f"match-analyzed-badge-{root_id}")
    expect(badge).to_be_visible(timeout=30_000)
    expect(badge).to_contain_text("已分析 ×2")
    print("[断言] AC-418 后半：新批次建好后角标「已分析 ×1」→「已分析 ×2」")
    shot(wide_admin_page, "ac418-badge-2x")
