"""轮询 60 分钟 + 失败/超时**不清空**结果 + 【刷新结果】（15.5 期 T247）。

覆盖三条 AC：

- **AC-399**：轮询持续到上限（60 分钟）期间**不出现**「进度不可用」；
- **AC-400**：轮询到终态 `failed` → **不发**任何 `scope-tree` / `match-results`
  请求，且主表行数、统计条数字与失败前**完全一致**（不覆盖）；
- **AC-401**：连续 3 次轮询失败（非 404）→ 停轮询、显示【刷新结果】，
  **不重载**结果；点击后才发一次结果请求。

**原 Bug 的三个触发路径**（15.5 期 spec §1.1）在本文件里逐条钉住：
① 3 分钟上限把 253 秒的成功运行判成失败；② `finishRun` 失败也 `loadAnalysis`；
③ 轮询放弃分支也 `loadAnalysis`。

造数口径沿用 15 期：项目 / 文档 / 快照 / 分析记录走真实接口，
匹配结果行按真实表结构补写（`MockProvider` 默认只判新增，主表一行都没有）。
"""

from __future__ import annotations

import json
import re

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
    open_match_panel as _open_match_panel,
)
from tests.e2e.incremental_helpers import (
    upload_and_activate as _upload_and_activate,
)
from tests.e2e.incremental_helpers import (
    _headers,
)
from tests.e2e.support import seed_match_results

pytestmark = pytest.mark.e2e

# 主表 8 列 + 详情抽屉 920px，默认 1280 视口下截图会裁到列与抽屉边缘。
VIEWPORT = {"width": 1680, "height": 950}

# 后端进度接口的响应骨架（各用例只改 status / total / completed）。
def _progress_body(
    *,
    status: str = "running",
    total: int = 6,
    completed: int = 1,
    error_message: str | None = None,
    task_id: str = "t247-progress",
) -> str:
    return json.dumps(
        {
            "task_id": task_id,
            "task_type": "incremental_match",
            "status": status,
            "total": total,
            "completed": completed,
            "current_chapter_title": "2.1 账号密码登录",
            "logs": [],
            "error_code": None if status != "failed" else "LLM_CALL_FAILED",
            "error_message": error_message,
            "started_at": None,
            "finished_at": None,
        },
        ensure_ascii=False,
    )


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
    """更宽的已登录页面（主表 8 列 + 920px 抽屉同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare_project(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录的项目，返回定位所需的一切。"""
    project = api.create_project(_name("match-poll"))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    analysis_id = _create_match_analysis(
        api,
        project["id"],
        int(revision["id"]),
        [int(item["id"]) for item in chapters],
    )
    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": int(chapters[3]["id"]),
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function["id"]),
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能「账号密码登录」指向同一个业务能力。"],
            },
            {
                "root_chapter_id": int(chapters[4]["id"]),
                "entity_name": "登录失败次数限制",
                "matched_target_type": "function",
                "matched_target_id": int(function["id"]),
                "category": "affected",
                "impact_level": "medium",
                "confidence": 0.81,
                "reasons": ["该模块引用了登录模块，登录链路变更会传导到失败次数限制。"],
            },
        ],
    )
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function['id']}"
        f" · 结果行 id={row_ids} —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "function": function,
        "chapters": chapters,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
        "uploaded": uploaded,
    }


def _main_table_row_count(page: Page) -> int:
    """主表当前**数据行**数（不含表头）。"""
    return page.locator(
        "[data-testid='match-entity-table'] tbody tr.ant-table-row"
    ).count()


def _wait_main_table_rows(page: Page, expected: int) -> None:
    """等主表**数据行**渲染到期望条数。

    **不能只等 `match-stats`**：统计条来自 `scope-tree`（先落 state），
    主表来自 `match-results`（后落 state）——两者**不是同一批请求**。
    只等统计条就立刻数行，会数到 0 行（假红）。

    **数的是 `tr.ant-table-row`**：`tbody tr` 还会包含 antd 的测量行
    （`ant-table-measure-row`）与占位行，统计它们会把行数算错。
    """
    expect(
        page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(expected, timeout=60_000)


def _stats_snapshot(page: Page) -> dict[str, str]:
    """统计条**全部指标**的快照（`{指标名: 数值}`）。

    **为什么整条快照而不是单个指标**：单个指标比对很容易写成
    「碰巧相等」的假断言（例如两边都取到了同一个默认值）。
    整条快照一起比，任何一个数字被清零都会被抓到。
    """
    pairs = page.locator(
        "[data-testid='match-stats'] .ant-statistic"
    ).evaluate_all(
        """els => els.map(el => {
            const t = el.querySelector('.ant-statistic-title');
            const v = el.querySelector('.ant-statistic-content-value');
            return [t ? t.innerText.trim() : '',
                    v ? v.innerText.trim() : ''];
        })"""
    )
    return {title: value for title, value in pairs}


def _red_alerts(page: Page) -> list[str]:
    """页面上**所有红色 Alert** 的文案（`ant-alert-error`）。

    **为什么按「样式类」筛而不是按文案**：文案会随版本变，样式类不会——
    「残留红条」的本质是**红色的错误提示条**，文案是什么不重要。
    """
    return page.locator(".ant-alert-error").evaluate_all(
        """els => els.map(el => el.innerText.trim()).filter(t => t.length > 0)"""
    )


# --------------------------------------------------------------------------
# AC-399：轮询到上限前不出现「进度不可用」
# --------------------------------------------------------------------------


@pytest.mark.task("T247")
def test_ac_399_poll_keeps_running_until_timeout(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-399：注入 60 秒上限、进度**挂起 30 秒** → 仍在轮询、**无**红条。

    **为什么挂起 30 秒而不是更久**：判据是「注入未到点」——
    挂起时间必须**明显小于**注入的上限，否则测不出「未到点」。
    30s ≪ 60s，机器慢一点也不会翻盘。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    # **先注入再进页面**：URL 参数必须在页面加载前就带上。
    wide_admin_page.goto(f"/projects/{project_id}?pollTimeoutMs=60000")
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    progress_calls: list[int] = []

    def handler(route) -> None:
        progress_calls.append(1)
        # **永远 running**：模拟「模型还在跑」。
        route.fulfill(
            status=200,
            content_type="application/json",
            body=_progress_body(status="running"),
        )

    wide_admin_page.route(re.compile(r".*/scope-progress.*"), handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        progress = wide_admin_page.get_by_test_id("match-progress")
        expect(progress).to_be_visible(timeout=30_000)
        expect(progress).to_contain_text("已完成 1/6 个实体")
        shot(wide_admin_page, "ac399-running")

        # **挂起 30 秒**：进度持续 running，**不出现**「进度不可用」。
        wide_admin_page.wait_for_timeout(30_000)
        expect(
            wide_admin_page.get_by_test_id("match-progress-unavailable")
        ).to_have_count(0)
        # 轮询**仍在继续**（请求数在增长）
        assert len(progress_calls) > 3, (
            f"30 秒内应至少轮询 3 次，实际 {len(progress_calls)} 次"
        )
        print(
            f"[断言] AC-399：挂起 30s 期间轮询 {len(progress_calls)} 次，"
            "无「进度不可用」红条"
        )
        shot(wide_admin_page, "ac399-still-polling")
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))


@pytest.mark.task("T247")
def test_ac_399_poll_timeout_shows_refresh_without_reload(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-399 后半：注入 3 秒上限、进度**挂起 5 秒** → 出现「进度不可用」
    +【刷新结果】，且**不重载**结果（零 `scope-tree` / `match-results` 请求）。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    wide_admin_page.goto(f"/projects/{project_id}?pollTimeoutMs=3000")
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    _wait_main_table_rows(wide_admin_page, 2)

    rows_before = _main_table_row_count(wide_admin_page)
    assert rows_before > 0, "前置状态：主表应有数据行"

    result_calls: list[str] = []

    def progress_handler(route) -> None:
        route.fulfill(
            status=200,
            content_type="application/json",
            body=_progress_body(status="running"),
        )

    def result_handler(route) -> None:
        result_calls.append(route.request.url)
        route.continue_()

    wide_admin_page.route(re.compile(r".*/scope-progress.*"), progress_handler)
    wide_admin_page.route(re.compile(r".*/scope-tree.*"), result_handler)
    wide_admin_page.route(re.compile(r".*/match-results.*"), result_handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        unavailable = wide_admin_page.get_by_test_id("match-progress-unavailable")
        expect(unavailable).to_be_visible(timeout=30_000)
        expect(wide_admin_page.get_by_test_id("match-refresh-btn")).to_be_visible()
        shot(wide_admin_page, "ac399-timeout-unavailable")

        # **到点后不重载**：等一会儿再看请求数——零新增结果请求。
        wide_admin_page.wait_for_timeout(3000)
        assert not result_calls, (
            f"轮询到点后**不得**重载结果（不得发 scope-tree / match-results），"
            f"实测 {len(result_calls)} 次：{result_calls}"
        )
        assert _main_table_row_count(wide_admin_page) == rows_before, (
            "轮询到点后主表行数必须不变"
        )
        print(
            f"[断言] AC-399 后半：到点后 0 次结果请求，主表行数仍为 {rows_before}"
        )
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))
        wide_admin_page.unroute(re.compile(r".*/scope-tree.*"))
        wide_admin_page.unroute(re.compile(r".*/match-results.*"))


# --------------------------------------------------------------------------
# AC-400：失败不覆盖
# --------------------------------------------------------------------------


@pytest.mark.task("T247")
def test_ac_400_failed_run_does_not_overwrite_results(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-400：轮询到终态 `failed` → **零**结果请求 + 主表行数 / 统计条不变。"""
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    wide_admin_page.goto(f"/projects/{project_id}")
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    _wait_main_table_rows(wide_admin_page, 2)

    rows_before = _main_table_row_count(wide_admin_page)
    stats_before = _stats_snapshot(wide_admin_page)
    assert rows_before > 0, "前置状态：主表应有数据行"
    # **前置状态必须非空**：统计条全 0 时，「前后不变」是恒真断言（假绿）。
    assert stats_before.get("实体"), f"前置状态：实体数应 > 0，实测 {stats_before}"

    result_calls: list[str] = []

    def progress_handler(route) -> None:
        route.fulfill(
            status=200,
            content_type="application/json",
            body=_progress_body(
                status="failed",
                error_message="匹配执行失败：模型调用超时",
            ),
        )

    def result_handler(route) -> None:
        result_calls.append(route.request.url)
        route.continue_()

    wide_admin_page.route(re.compile(r".*/scope-progress.*"), progress_handler)
    wide_admin_page.route(re.compile(r".*/scope-tree.*"), result_handler)
    wide_admin_page.route(re.compile(r".*/match-results.*"), result_handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        # 失败提示出现
        expect(wide_admin_page.locator(".ant-message")).to_contain_text(
            "匹配执行失败", timeout=30_000
        )
        # 【刷新结果】出现（用户可自己决定要不要拉）
        expect(wide_admin_page.get_by_test_id("match-refresh-btn")).to_be_visible()

        # **核心断言**：失败后**零**结果请求——失败轮的结果行是 0 行，
        # 拉一次就会把上一轮的成功结果换成空表（原 Bug）。
        wide_admin_page.wait_for_timeout(3000)
        assert not result_calls, (
            f"匹配失败后**不得**发 scope-tree / match-results 请求，"
            f"实测 {len(result_calls)} 次：{result_calls}"
        )

        # 主表行数与统计条数字**完全一致**
        assert _main_table_row_count(wide_admin_page) == rows_before, (
            f"失败后主表行数必须不变：{rows_before} → "
            f"{_main_table_row_count(wide_admin_page)}"
        )
        stats_after = _stats_snapshot(wide_admin_page)
        assert stats_after == stats_before, (
            f"失败后统计条必须完全不变：{stats_before} → {stats_after}"
        )
        print(
            f"[断言] AC-400：失败后 0 次结果请求 · 主表行数 {rows_before} 不变 · "
            f"统计条 {stats_before} 不变"
        )
        shot(wide_admin_page, "ac400-failed-no-overwrite")
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))
        wide_admin_page.unroute(re.compile(r".*/scope-tree.*"))
        wide_admin_page.unroute(re.compile(r".*/match-results.*"))


# --------------------------------------------------------------------------
# AC-401：连续 3 次失败 → 停轮询 + 【刷新结果】+ 不重载
# --------------------------------------------------------------------------


@pytest.mark.task("T247")
def test_ac_401_poll_failure_stops_and_offers_refresh(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-401：连续 3 次轮询失败（非 404）→ 停轮询、显示【刷新结果】、
    **不重载**结果；点击【刷新结果】后才发**一次**结果请求。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    wide_admin_page.goto(f"/projects/{project_id}")
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    _wait_main_table_rows(wide_admin_page, 2)

    rows_before = _main_table_row_count(wide_admin_page)
    assert rows_before > 0, "前置状态：主表应有数据行"

    progress_calls: list[int] = []
    result_calls: list[str] = []

    def progress_handler(route) -> None:
        progress_calls.append(1)
        # **500**：不是 404（404 是「任务未初始化」，会继续轮询）。
        route.fulfill(
            status=500,
            content_type="application/json",
            body=json.dumps({"detail": "内部错误"}),
        )

    def result_handler(route) -> None:
        result_calls.append(route.request.url)
        route.continue_()

    wide_admin_page.route(re.compile(r".*/scope-progress.*"), progress_handler)
    wide_admin_page.route(re.compile(r".*/scope-tree.*"), result_handler)
    wide_admin_page.route(re.compile(r".*/match-results.*"), result_handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        expect(wide_admin_page.get_by_test_id("match-progress-unavailable")).to_be_visible(
            timeout=30_000
        )
        expect(wide_admin_page.get_by_test_id("match-refresh-btn")).to_be_visible()
        shot(wide_admin_page, "ac401-poll-gave-up")

        # **停轮询**：请求数不再增长
        settled = len(progress_calls)
        wide_admin_page.wait_for_timeout(3000)
        assert len(progress_calls) == settled, (
            f"放弃轮询后请求数必须恒定：{settled} → {len(progress_calls)}"
        )
        # **不重载**：零结果请求
        assert not result_calls, (
            f"放弃轮询后**不得**重载结果，实测 {len(result_calls)} 次：{result_calls}"
        )
        assert _main_table_row_count(wide_admin_page) == rows_before, (
            "放弃轮询后主表行数必须不变"
        )
        print(
            f"[断言] AC-401 前半：放弃轮询后请求数恒为 {settled} · 0 次结果请求"
        )

        # ---- 点【刷新结果】→ **恰好一次**结果请求 ----
        #
        # **刷的是哪一批**：本轮正在跑的那一条（`runningAnalysisIdRef`）——
        # 原实现里「放弃轮询后自动 loadAnalysis(analysisId)」拉的就是这一批，
        # 本改动只是把它从**自动**改成**用户手动触发**。
        wide_admin_page.get_by_test_id("match-refresh-btn").click()
        expect(wide_admin_page.locator(".ant-message")).to_contain_text(
            "已刷新结果", timeout=30_000
        )
        wide_admin_page.wait_for_timeout(1000)
        # 一次刷新 = 一次 scope-tree + 一次 match-results（**各一次**，不是 N 次）
        scope_tree_calls = [url for url in result_calls if "scope-tree" in url]
        match_results_calls = [url for url in result_calls if "match-results" in url]
        assert len(scope_tree_calls) == 1, (
            f"点一次【刷新结果】应只发 1 次 scope-tree，实测 {len(scope_tree_calls)}"
        )
        assert len(match_results_calls) == 1, (
            f"点一次【刷新结果】应只发 1 次 match-results，"
            f"实测 {len(match_results_calls)}"
        )
        # 刷的是**本轮新建的批次**（不是页面挂载时那条老的）
        analyses = api.ctx.get(
            f"/api/projects/{project_id}/incremental/analyses", headers=_headers(api)
        ).json()["items"]
        latest_id = int(analyses[0]["id"])
        assert f"/analyses/{latest_id}/scope-tree" in scope_tree_calls[0], (
            f"刷新应拉本轮新建的批次 {latest_id}，实测 {scope_tree_calls[0]}"
        )
        print(
            f"[断言] AC-401 后半：点【刷新结果】→ scope-tree ×1 / match-results ×1"
            f"（批次 id={latest_id}）"
        )
        shot(wide_admin_page, "ac401-refresh-clicked")
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))
        wide_admin_page.unroute(re.compile(r".*/scope-tree.*"))
        wide_admin_page.unroute(re.compile(r".*/match-results.*"))


# --------------------------------------------------------------------------
# T258 收尾：页面整体无红条残留
# --------------------------------------------------------------------------


@pytest.mark.task("T258")
def test_t258_closing_no_red_alert_residue(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**收尾断言**：点【刷新结果】成功后，页面**整体无红条残留**。

    **为什么收尾时要补这条**：15.5 期一共新增了 5 类「红条 / 红字」来源
    （进度不可用 / 详情抽屉加载失败 / 运行留痕加载失败 / 丢弃面板加载失败 /
    兜底态 AI 段），它们**散在不同组件里**——任何一条「忘了清」，
    用户面前就会永久留一条红字。

    **判据按「样式类」而不是文案**：文案会随版本变，样式类不会。
    「残留红条」的本质是**红色的错误提示条**，它写什么字不重要。

    **顺带钉住 T247 的偏差 #3**：刷新**成功后**清掉「进度不可用」——
    这条当时只靠**前台截图**核对过（前台核对第 4 处），**没有 e2e 断言**，
    属于「只有人眼守着」的防线，这里补上。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    wide_admin_page.goto(f"/projects/{project_id}")
    wide_admin_page.get_by_role("tab", name="增量分析").click()
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    _wait_main_table_rows(wide_admin_page, 2)

    def progress_handler(route) -> None:
        # **500**：不是 404（404 = 任务未初始化，会继续轮询）。
        route.fulfill(
            status=500,
            content_type="application/json",
            body=json.dumps({"detail": "内部错误"}),
        )

    wide_admin_page.route(re.compile(r".*/scope-progress.*"), progress_handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        # **放弃轮询** → 出现「进度不可用」红字
        unavailable = wide_admin_page.get_by_test_id("match-progress-unavailable")
        expect(unavailable).to_be_visible(timeout=30_000)
        assert unavailable.inner_text().strip(), "「进度不可用」不应是空白"

        # ---- 刷新成功 → 红字必须消失 ----
        wide_admin_page.get_by_test_id("match-refresh-btn").click()
        expect(wide_admin_page.locator(".ant-message")).to_contain_text(
            "已刷新结果", timeout=30_000
        )
        expect(unavailable).to_have_count(0, timeout=30_000)
        print("[断言] 刷新成功后「进度不可用」红字消失")

        # ---- 页面**整体**无红条残留 ----
        # 等消息提示消失（antd 的 message 有 3 秒存活期），
        # 否则会把「成功提示」误当成残留。
        wide_admin_page.wait_for_timeout(4000)
        red_alerts = _red_alerts(wide_admin_page)
        assert not red_alerts, (
            f"页面整体**不得**残留红色 Alert，实测 {len(red_alerts)} 条：{red_alerts}"
        )
        error_messages = wide_admin_page.locator(".ant-message-error").count()
        assert error_messages == 0, (
            f"页面**不得**残留错误消息条，实测 {error_messages} 条"
        )
        print("[断言] 页面整体无红条残留（ant-alert-error 0 条 · 错误消息 0 条）")

        shot(wide_admin_page, "t258-no-red-residue", full_page=False)
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))
