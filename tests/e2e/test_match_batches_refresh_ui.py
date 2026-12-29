"""18 期 T295 · 批次下拉刷新与切批次恢复（AC-506 / R38）。

覆盖四件事：

1. **0 批次 → 分析 1 成功 → 下拉启用；分析 2 后 B1/B2 可选**：
   批次列表不再只在挂载拉一次；
2. **切 B1 恢复真实数据**：主表 12 行 + Tab② 15 条草稿；
   B1→B2→B1 往返 + 页面刷新后仍可切回 B1；
3. **切批次重置**：章节勾选按新批次分析根恢复、已评审随批次重载、
   主表勾选行清空；
4. **防轮询竞态**：慢进度响应期间只允许一次在途轮询，单次完成只刷新
   一次批次列表（不重复 finishRun / 不重复重拉）。

造数口径沿用既有 e2e：项目 / 文档 / 快照 / 分析记录走真实接口，
匹配结果行与新增草稿按真实表结构补写（Mock 默认只判新增）。
"""

from __future__ import annotations

import json
import re
import time

import pytest
from playwright.sync_api import Page, expect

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
from tests.e2e.incremental_helpers import (
    _headers,
)
from tests.e2e.support import (
    mark_analysis_succeeded,
    seed_match_results,
    seed_new_draft,
)

pytestmark = pytest.mark.e2e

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
    """更宽的已登录页面（主表 8 列同屏核对 12 行）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _open_panel(page: Page, project_id: int) -> None:
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)


def _base_project(api, make_user, *, prefix: str) -> dict:
    """建项目 + 模块 + 功能 + 文档 + 已批准快照（不建分析记录）。"""
    project = api.create_project(_name(prefix))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    return {
        "project": project,
        "function": function,
        "uploaded": uploaded,
        "revision": revision,
        "chapters": chapters,
    }


def _main_table_row_count(page: Page) -> int:
    return page.locator(
        "[data-testid='match-entity-table'] tbody tr.ant-table-row"
    ).count()


def _wait_main_table_rows(page: Page, expected: int) -> None:
    expect(
        page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(expected, timeout=60_000)


def _draft_table_row_count(page: Page) -> int:
    return page.locator(
        "[data-testid='match-draft-table'] tbody tr.ant-table-row"
    ).count()


def _wait_draft_table_rows(page: Page, expected: int) -> None:
    expect(
        page.locator("[data-testid='match-draft-table'] tbody tr.ant-table-row")
    ).to_have_count(expected, timeout=60_000)


def _pick_batch(page: Page, label: str) -> None:
    page.get_by_test_id("match-batch-select").click()
    page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text=label
    ).first.click()
    dropdown = page.locator(".ant-select-dropdown:visible")
    if dropdown.count():
        page.keyboard.press("Escape")
    expect(dropdown).to_have_count(0)


def _selected_batch_text(page: Page) -> str:
    return page.get_by_test_id("match-batch-select").inner_text()


def _checked_tree_ids(page: Page) -> set[int]:
    """左树当前被勾选的章节 id（读节点根上的 `aria-checked`）。"""
    nodes = page.locator("[data-testid^='match-tree-item-']")
    total = nodes.count()
    checked: set[int] = set()
    for index in range(total):
        node = nodes.nth(index)
        testid = node.get_attribute("data-testid") or ""
        if node.get_attribute("aria-checked") == "true":
            checked.add(int(testid.rsplit("-", 1)[-1]))
    return checked


def _entity_row(page: Page, row_id: int):
    return page.locator(
        f"[data-testid='match-entity-name-{row_id}']"
    ).locator("xpath=ancestor::tr")


def _wait_option_texts(
    page: Page, expected_count: int, timeout_ms: int = 30_000
) -> list[str]:
    """等批次下拉选项稳定渲染后返回全部选项文本。

    antd v6 虚拟列表的可见选项异步挂载，`to_have_count` 刚过时
    `all_inner_texts()` 可能仍为空数组——按「数量达标且文本非空」轮询。
    """
    deadline = time.monotonic() + timeout_ms / 1000
    last: list[str] = []
    while time.monotonic() < deadline:
        options = page.locator(
            ".ant-select-dropdown:visible .ant-select-item-option"
        )
        if options.count() == expected_count:
            texts = options.all_inner_texts()
            if len(texts) == expected_count and all(t.strip() for t in texts):
                return texts
            last = texts
        page.wait_for_timeout(100)
    raise AssertionError(
        f"等不到 {expected_count} 个稳定的下拉选项（最后一次：{last!r}）"
    )


def _prepare_analysis_inputs(page: Page) -> None:
    """0 批次页面手工选基线快照 + 勾选全部章节（发起分析的前置输入）。"""
    expect(page.get_by_test_id("match-tree-select-all")).to_be_visible(timeout=60_000)
    page.get_by_test_id("match-tree-select-all").click()
    page.get_by_test_id("match-revision-select").click()
    option = (
        page.locator(".ant-select-dropdown:visible .ant-select-item-option")
        .filter(has_text="v1.")
        .first
    )
    expect(option).to_be_visible(timeout=30_000)
    option.click()
    dropdown = page.locator(".ant-select-dropdown:visible")
    if dropdown.count():
        page.keyboard.press("Escape")
    expect(dropdown).to_have_count(0)


def _make_rows(
    chapter_id: int,
    function_id: int,
    prefix: str,
    count: int,
) -> list[dict]:
    return [
        {
            "root_chapter_id": chapter_id,
            "entity_name": f"{prefix}-{index:02d}",
            "matched_target_type": "function",
            "matched_target_id": function_id,
            "category": "changed",
            "impact_level": "high",
            "confidence": 0.9,
            "reasons": [f"{prefix} 判定理由 {index:02d}"],
        }
        for index in range(1, count + 1)
    ]


# --------------------------------------------------------------------------
# AC-506：0 批次 → 分析 1 成功下拉启用 → 分析 2 后 B1/B2 可选
# --------------------------------------------------------------------------


@pytest.mark.task("T295")
def test_ac_506_match_batches_refresh_after_runs(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    ctx = _base_project(api, make_user, prefix="match-refresh-runs")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)

    select = wide_admin_page.get_by_test_id("match-batch-select")
    # 新建项目 0 批次：下拉初始禁用（没有可选项）。
    expect(select).to_have_class(re.compile(r"ant-select-disabled"))
    expect(wide_admin_page.get_by_test_id("match-tree-select-all")).to_be_visible(
        timeout=60_000
    )

    _prepare_analysis_inputs(wide_admin_page)

    # ---- 分析 1：成功后下拉从 disabled 变可选，出现 B1 · 已完成 ----
    wide_admin_page.get_by_test_id("match-create-btn").click()
    expect(select).not_to_have_class(
        re.compile(r"ant-select-disabled"), timeout=60_000
    )
    expect(select).to_contain_text("B1 · 已完成", timeout=120_000)
    print(f"[断言] 分析 1 成功：批次下拉启用并选中「{_selected_batch_text(wide_admin_page)}」")
    shot(wide_admin_page, "ac506-after-analysis-1")

    # 下拉里此时恰好 1 项（B1）
    select.click()
    texts = _wait_option_texts(wide_admin_page, 1)
    assert any("B1" in text for text in texts), f"下拉缺 B1：{texts}"
    wide_admin_page.keyboard.press("Escape")
    expect(wide_admin_page.locator(".ant-select-dropdown:visible")).to_have_count(0)

    # ---- 分析 2：成功后下拉有 B1/B2 两项，默认选中 B2 ----
    wide_admin_page.get_by_test_id("match-create-btn").click()
    expect(select).to_contain_text("B2 · 已完成", timeout=120_000)
    select.click()
    texts = _wait_option_texts(wide_admin_page, 2)
    assert any("B1" in text for text in texts), f"下拉缺 B1：{texts}"
    assert any("B2" in text for text in texts), f"下拉缺 B2：{texts}"
    wide_admin_page.keyboard.press("Escape")
    expect(wide_admin_page.locator(".ant-select-dropdown:visible")).to_have_count(0)
    print(f"[断言] 分析 2 成功后批次下拉两项可选：{texts}")
    shot(wide_admin_page, "ac506-after-analysis-2")


# --------------------------------------------------------------------------
# AC-506：切 B1 恢复 12 行 + 15 草稿 + 往返/刷新 + 重置勾选/已评审/选中行
# --------------------------------------------------------------------------


@pytest.mark.task("T295")
def test_ac_506_match_batches_refresh_switch_restores_and_resets(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    ctx = _base_project(api, make_user, prefix="match-refresh-switch")
    project_id = ctx["project"]["id"]
    function_id = int(ctx["function"]["id"])
    revision_id = int(ctx["revision"]["id"])
    chapters = ctx["chapters"]
    b1_root = int(chapters[3]["id"])
    b2_root = int(chapters[4]["id"])

    # ---- B1：12 行结果 + 15 条草稿 + 1 条已评审标签 ----
    b1_id = _create_match_analysis(api, project_id, revision_id, [b1_root])
    b1_rows = seed_match_results(
        b1_id, _make_rows(b1_root, function_id, "B1实体", 12)
    )
    document_id = int(ctx["uploaded"]["document"]["id"])
    version_id = int(ctx["uploaded"]["version"]["id"])
    for index in range(1, 16):
        seed_new_draft(
            project_id,
            b1_id,
            name=f"B1草稿-{index:02d}",
            document_id=document_id,
            document_version_id=version_id,
        )
    mark_analysis_succeeded(b1_id)
    apply_resp = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{b1_id}"
        "/match-results/apply",
        data={
            "items": [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "label_type": "changed",
                }
            ]
        },
        headers=_headers(api),
    )
    assert apply_resp.status == 200, apply_resp.text()

    # ---- B2：2 行结果（无已评审、无草稿）----
    b2_id = _create_match_analysis(api, project_id, revision_id, [b2_root])
    seed_match_results(b2_id, _make_rows(b2_root, function_id, "B2实体", 2))
    mark_analysis_succeeded(b2_id)

    print(
        f"[造数登记] 项目 id={project_id}（{ctx['project']['name']}）"
        f" · B1={b1_id}（12 行/15 草稿/1 已评审）· B2={b2_id}（2 行）"
        f" · B1 行 id={b1_rows}"
    )

    _open_panel(wide_admin_page, project_id)
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # 默认选最新 succeeded = B2（2 行）；左树勾选 = B2 分析根
    _wait_main_table_rows(wide_admin_page, 2)
    assert "B2" in _selected_batch_text(wide_admin_page)
    expect(
        wide_admin_page.get_by_test_id("match-reviewed-banner")
    ).to_contain_text("本轮已评审 0 条")
    assert _checked_tree_ids(wide_admin_page) == {b2_root}, (
        f"默认 B2 的章节勾选应仅为 {b2_root}，实测 {_checked_tree_ids(wide_admin_page)}"
    )

    # ---- 切 B1：主表恢复 12 行 + 章节勾选 B1 根 + 已评审 1 条 ----
    _pick_batch(wide_admin_page, "B1")
    _wait_main_table_rows(wide_admin_page, 12)
    assert "B1" in _selected_batch_text(wide_admin_page)
    # 18 期 T304 / AC-517（D2=B）：B1 的 12 行共享同一目标 → 行粒度 12/12（旧口径 1 条已改）
    expect(
        wide_admin_page.get_by_test_id("match-reviewed-banner")
    ).to_contain_text("本轮已评审 12 条 / 共 12 条")
    assert _checked_tree_ids(wide_admin_page) == {b1_root}, (
        f"切 B1 后章节勾选应恢复为 {b1_root}，实测 {_checked_tree_ids(wide_admin_page)}"
    )
    print("[断言] 切 B1：主表恢复 12 行 · 章节勾选恢复 · 已评审 12/12（行粒度）")
    shot(wide_admin_page, "ac506-switch-b1-12-rows")

    # 勾选 B1 的一行（随后切批次必须清空）
    _entity_row(wide_admin_page, b1_rows[0]).get_by_role("checkbox").check()
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
    expect(apply_btn).to_contain_text("应用变更 (1)")
    expect(apply_btn).to_be_enabled()

    # Tab②：15 条草稿可见
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    expect(wide_admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )
    _wait_draft_table_rows(wide_admin_page, 15)
    expect(
        wide_admin_page.locator("[data-testid^='match-draft-title-']").first
    ).to_contain_text("B1草稿-")
    print("[断言] 切 B1 后 Tab② 可见 15 条新增草稿")
    shot(wide_admin_page, "ac506-switch-b1-15-drafts")
    wide_admin_page.get_by_test_id("match-tab-entities").click()

    # ---- 切 B2：数据/勾选/已评审/选中行全部切换与重置 ----
    _pick_batch(wide_admin_page, "B2")
    _wait_main_table_rows(wide_admin_page, 2)
    assert "B2" in _selected_batch_text(wide_admin_page)
    expect(
        wide_admin_page.get_by_test_id("match-reviewed-banner")
    ).to_contain_text("本轮已评审 0 条")
    assert _checked_tree_ids(wide_admin_page) == {b2_root}, (
        f"切 B2 后章节勾选应恢复为 {b2_root}，实测 {_checked_tree_ids(wide_admin_page)}"
    )
    expect(apply_btn).to_contain_text("应用变更 (0)")
    expect(apply_btn).to_be_disabled()
    # B1 的 12 行不应残留
    assert _main_table_row_count(wide_admin_page) == 2
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    expect(wide_admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )
    _wait_draft_table_rows(wide_admin_page, 0)
    wide_admin_page.get_by_test_id("match-tab-entities").click()
    print("[断言] 切 B2：2 行 · 0 草稿 · 勾选/已评审/选中行已重置")

    # ---- B1 → B2 → B1 往返：再次切回 B1 仍恢复 12 行 + 15 草稿 ----
    _pick_batch(wide_admin_page, "B1")
    _wait_main_table_rows(wide_admin_page, 12)
    expect(
        wide_admin_page.get_by_test_id("match-reviewed-banner")
    ).to_contain_text("本轮已评审 12 条 / 共 12 条")
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    _wait_draft_table_rows(wide_admin_page, 15)
    wide_admin_page.get_by_test_id("match-tab-entities").click()
    print("[断言] B1→B2→B1 往返：仍恢复 12 行 + 15 草稿")
    shot(wide_admin_page, "ac506-roundtrip-b1")

    # ---- 刷新持久化：刷新后两批仍在，仍可切回 B1 ----
    wide_admin_page.reload()
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(
        timeout=60_000
    )
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    _wait_main_table_rows(wide_admin_page, 2)
    assert "B2" in _selected_batch_text(wide_admin_page)
    _pick_batch(wide_admin_page, "B1")
    _wait_main_table_rows(wide_admin_page, 12)
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    _wait_draft_table_rows(wide_admin_page, 15)
    print("[断言] 刷新后仍可切回 B1：12 行 + 15 草稿")
    shot(wide_admin_page, "ac506-after-reload-b1")


# --------------------------------------------------------------------------
# AC-506：防轮询竞态（在途保护 + 单次完成只刷新一次批次列表）
# --------------------------------------------------------------------------


@pytest.mark.task("T295")
def test_ac_506_match_batches_refresh_poll_race_single_refresh(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    ctx = _base_project(api, make_user, prefix="match-refresh-race")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    expect(wide_admin_page.get_by_test_id("match-tree-select-all")).to_be_visible(
        timeout=60_000
    )
    _prepare_analysis_inputs(wide_admin_page)

    batch_calls: list[str] = []
    progress_calls: list[int] = []

    def scope_run_handler(route) -> None:
        # 不真的跑后台匹配：本用例只验证前端刷新/竞态边界。
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {"analysis_id": 0, "task_id": "t295-race", "status": "running"}
            ),
        )

    def progress_handler(route) -> None:
        progress_calls.append(1)
        if len(progress_calls) == 1:
            # **首轮响应故意慢于轮询间隔**：若无在途保护，1s/2s 的轮询
            # 会再发请求（并各自触发终态处理 → 重复刷新批次列表）。
            time.sleep(2.5)
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "task_id": "t295-race",
                    "task_type": "incremental_match",
                    "status": "succeeded",
                    "total": 0,
                    "completed": 0,
                    "current_chapter_title": None,
                    "logs": [],
                    "error_code": None,
                    "error_message": None,
                    "started_at": None,
                    "finished_at": None,
                }
            ),
        )

    def batches_handler(route) -> None:
        batch_calls.append(route.request.url)
        route.continue_()

    wide_admin_page.route(re.compile(r".*/scope-run.*"), scope_run_handler)
    wide_admin_page.route(re.compile(r".*/scope-progress.*"), progress_handler)
    wide_admin_page.route(re.compile(r".*/match-batches.*"), batches_handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        expect(wide_admin_page.locator(".ant-message")).to_contain_text(
            "分析完成", timeout=60_000
        )
        # 等过轮询周期，确认没有残留的在途请求/补刷
        wide_admin_page.wait_for_timeout(1500)

        assert progress_calls == [1], (
            f"慢响应期间轮询应有在途保护（只发 1 次），实测 {len(progress_calls)} 次"
        )
        assert len(batch_calls) == 2, (
            "批次列表应只在「创建后」与「完成后」各刷新 1 次（共 2 次），"
            f"实测 {len(batch_calls)} 次：{batch_calls}"
        )
        select = wide_admin_page.get_by_test_id("match-batch-select")
        expect(select).not_to_have_class(re.compile(r"ant-select-disabled"))
        expect(select).to_contain_text("B1", timeout=30_000)
        print(
            "[断言] 防轮询竞态：慢进度响应下 progress ×1 · match-batches ×2"
            "（创建后 / 完成后单次刷新）"
        )
        shot(wide_admin_page, "ac506-poll-race-single-refresh")
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-run.*"))
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))
        wide_admin_page.unroute(re.compile(r".*/match-batches.*"))
