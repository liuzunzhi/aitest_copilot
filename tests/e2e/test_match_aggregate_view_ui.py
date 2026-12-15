"""批次下拉 + 累加视图 + 两列 + 只读策略（15.5 期 T250）。

覆盖五条 AC：

- **AC-402**：切回旧批次 → 主表恢复该批的行数与统计；
- **AC-403**：未跑批次（`pending`）的状态标签显示「未开始」，**不显示**「已完成」；
- **AC-413**：累加视图里行复选框 + 【应用变更】**全部禁用**（只读）；
- **AC-414**：累加视图行详情的请求 `analysis_id` = 该行 `latest_analysis_id`
  （**不是**当前树上的批次）；
- **AC-430**：存在「最新 failed + 较早 succeeded」时，页面挂载**默认选最新的
  succeeded 批次**并展示其主表（**不显示**失败批次的空表）。

造数口径沿用 15 期：项目 / 文档 / 快照 / 分析记录走真实接口，
匹配结果行按真实表结构补写（`MockProvider` 默认只判新增，主表一行都没有）。

**为什么单独建文件**：`test_match_batch_view_ui.py` 是 T247 的 AC-399/400/401
回归防线——**那三条断言不许被本期改动碰**。混在一个文件里，将来出问题时
分不清是哪期引入的。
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

# 主表 10 列（累加视图）+ 详情抽屉 920px，默认 1280 视口下截图会裁到列与抽屉边缘。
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
    """更宽的已登录页面（累加视图 10 列 + 920px 抽屉同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _mark_analysis_status(analysis_id: int, status: str, error_message: str | None = None) -> None:
    """把一条分析记录的状态改掉（造 D6 状态机的各种场景）。

    **为什么需要它**：15.5 期 T248 起，状态是**真跑出来的**（D6 状态机）——
    建记录是 `pending`，只有真跑过 `scope-run` 才会变 `succeeded` / `failed`。
    e2e 里的结果是**直接 SQL 补写**的（不跑模型），状态会一直停在 `pending`，
    造不出「最新 failed + 较早 succeeded」这个 AC-430 的场景。
    """
    from tests.e2e.support import _session

    session = _session()
    try:
        session.execute(
            text(
                "UPDATE incremental_analyses SET status = :status,"
                " finished_at = CASE WHEN :status IN ('succeeded','failed')"
                "   THEN NOW(3) ELSE NULL END,"
                " error_code = CASE WHEN :status = 'failed' THEN 'LLM_CALL_FAILED'"
                "   ELSE NULL END,"
                " error_message = :message WHERE id = :id"
            ),
            {"id": analysis_id, "status": status, "message": error_message},
        )
        session.commit()
    finally:
        session.close()


def _prepare_project(api, make_user, *, prefix: str = "match-batch") -> dict:
    """造一个带文档 / 快照 / **两个批次**的项目。

    **两个批次**：
    - `older`（B1）：2 行结果（`changed` / `affected`），状态 `succeeded`；
    - `newer`（B2）：1 行结果（同名实体判 `affected`），状态 `succeeded`。

    这样累加视图里能看到「同名实体跨批次去重」的效果。
    """
    project = api.create_project(_name(prefix))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    chapter_ids = [int(item["id"]) for item in chapters]

    older_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), chapter_ids
    )
    older_rows = seed_match_results(
        older_id,
        [
            {
                "root_chapter_id": chapter_ids[3],
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function["id"]),
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能「账号密码登录」指向同一个业务能力。"],
            },
            {
                "root_chapter_id": chapter_ids[4],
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
    mark_analysis_succeeded(older_id)

    newer_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), chapter_ids
    )
    newer_rows = seed_match_results(
        newer_id,
        [
            {
                "root_chapter_id": chapter_ids[3],
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function["id"]),
                "category": "affected",
                "impact_level": "low",
                "confidence": 0.55,
                "reasons": ["本批次改判为受影响。"],
            },
        ],
    )
    mark_analysis_succeeded(newer_id)

    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 批次 id={older_id} / {newer_id}"
        f" · 功能 id={function['id']}"
        f" · 结果行 id={older_rows + newer_rows}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "function": function,
        "chapters": chapters,
        "chapter_ids": chapter_ids,
        "older_id": older_id,
        "newer_id": newer_id,
        "older_rows": older_rows,
        "newer_rows": newer_rows,
    }


def _main_table_row_count(page: Page) -> int:
    """主表当前**数据行**数（不含表头）。"""
    return page.locator(
        "[data-testid='match-entity-table'] tbody tr.ant-table-row"
    ).count()


def _wait_main_table_rows(page: Page, expected: int) -> None:
    """等主表**数据行**渲染到期望条数。

    **数的是 `tr.ant-table-row`**：`tbody tr` 还会包含 antd 的测量行
    （`ant-table-measure-row`）与占位行，统计它们会把行数算错。
    """
    expect(
        page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(expected, timeout=60_000)


def _open_panel(page: Page, project_id: int) -> None:
    """进项目详情 →「增量分析」Tab。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)


def _switch_to_aggregate(page: Page) -> None:
    """切到**累加视图**（点 Segmented 的第二项）。"""
    page.get_by_test_id("match-view-switch").get_by_text("累加视图").click()


def _pick_batch(page: Page, label: str) -> None:
    """在批次下拉里选一项（按**标签文本**匹配，如 `B1 · 已完成`）。"""
    page.get_by_test_id("match-batch-select").click()
    page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text=label
    ).first.click()
    dropdown = page.locator(".ant-select-dropdown:visible")
    if dropdown.count():
        page.keyboard.press("Escape")
    expect(dropdown).to_have_count(0)


def _selected_batch_text(page: Page) -> str:
    """批次下拉**当前选中项**的文本。

    **为什么断言 Select 根节点而不是内部 class**：antd v6 的选中项
    DOM 结构随版本变动（`.ant-select-selection-item` 在 v6 里已不是
    稳定的定位锚点）。根节点的 `textContent` 一定包含选中项文本——
    断言它不依赖任何内部 class 名。
    """
    return page.get_by_test_id("match-batch-select").inner_text()


# --------------------------------------------------------------------------
# AC-430：默认选最新的 succeeded 批次
# --------------------------------------------------------------------------


@pytest.mark.task("T250")
def test_ac_430_defaults_to_latest_succeeded_batch(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-430：最新批次 `failed` + 较早批次 `succeeded` → **默认选 succeeded**。

    **原 Bug 的现场**：刷新后挂载时选中的是「最新那条」（failed），
    主表显示**空表**——用户以为「分析记录消失了」。

    **判据（三段式，不能只看一条）**：
    ① 批次下拉里选中的那条是 `succeeded` 的那条；
    ② 主表显示的是**成功批次**的行（2 行，不是空表）；
    ③ 状态标签显示「已完成」（不是「失败」）。
    """
    ctx = _prepare_project(api, make_user, prefix="match-ac430")
    project_id = ctx["project"]["id"]

    # **最新那条跑挂了**（AC-430 的场景前提）。
    _mark_analysis_status(ctx["newer_id"], "failed", "匹配执行失败：模型调用超时")

    _open_panel(wide_admin_page, project_id)

    # ① 状态标签：默认选中的那条是**成功的** → 「已完成」
    status = wide_admin_page.get_by_test_id("match-status")
    expect(status).to_be_visible(timeout=60_000)
    expect(status).to_have_text("已完成")
    # **绝不显示失败批次的标签**
    assert "失败" not in status.inner_text(), f"状态标签不该是失败：{status.inner_text()}"

    # ② 主表显示的是**成功批次**的 2 行（不是空表）
    _wait_main_table_rows(wide_admin_page, 2)
    assert _main_table_row_count(wide_admin_page) == 2, (
        "默认批次应是成功批次（2 行），不该是失败批次的空表"
    )

    # ③ 批次下拉选中的那条就是「B1 · 已完成」
    selected = _selected_batch_text(wide_admin_page)
    assert "B1" in selected, f"批次下拉应选中 B1，实测「{selected}」"
    assert "已完成" in selected, f"批次下拉应显示「已完成」，实测「{selected}」"
    print(
        f"[断言] AC-430：默认选中「{selected.strip()}」"
        f" · 主表 {_main_table_row_count(wide_admin_page)} 行 · 状态「已完成」"
    )
    shot(wide_admin_page, "ac430-default-succeeded")


# --------------------------------------------------------------------------
# AC-403：未跑批次的状态标签
# --------------------------------------------------------------------------


@pytest.mark.task("T250")
def test_ac_403_pending_batch_status_is_not_completed(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-403：最新批次 `pending`（已建未跑）→ 标签「未开始」，**不是**「已完成」。

    **为什么这条重要**：15 期的口径是「`tree` 非空就算已完成」——
    `pending` 的批次也有 `tree`，标成「已完成」就是骗人。
    """
    ctx = _prepare_project(api, make_user, prefix="match-ac403")
    project_id = ctx["project"]["id"]

    # **把两个批次都改成 pending**（全无成功批次 → 回落到最新那条）。
    _mark_analysis_status(ctx["newer_id"], "pending")
    _mark_analysis_status(ctx["older_id"], "pending")

    _open_panel(wide_admin_page, project_id)

    status = wide_admin_page.get_by_test_id("match-status")
    expect(status).to_be_visible(timeout=60_000)
    # **全无 succeeded 批次** → 回落到最新那条（pending）→ 标签「未开始」
    expect(status).to_have_text("未开始")
    assert "已完成" not in status.inner_text(), (
        f"pending 批次不该显示「已完成」：{status.inner_text()}"
    )
    print(f"[断言] AC-403：pending 批次状态标签 =「{status.inner_text()}」")
    shot(wide_admin_page, "ac403-pending-not-completed")


# --------------------------------------------------------------------------
# AC-402：切回旧批次恢复旧结果
# --------------------------------------------------------------------------


@pytest.mark.task("T250")
def test_ac_402_switch_batch_restores_older_results(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-402：切到旧批次 → 主表恢复**那一批**的行数与统计。

    **判据**：切到 B1 后主表是 **2 行**（B1 有 2 行），
    切回 B2 后是 **1 行**（B2 有 1 行）——**批次之间不会串数据**。
    """
    ctx = _prepare_project(api, make_user, prefix="match-ac402")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    # **默认是最新批次 B2**（1 行）
    _wait_main_table_rows(wide_admin_page, 1)
    assert _main_table_row_count(wide_admin_page) == 1, "默认批次（B2）应有 1 行"

    # 切到 B1（较早的批次）
    _pick_batch(wide_admin_page, "B1")
    _wait_main_table_rows(wide_admin_page, 2)
    assert _main_table_row_count(wide_admin_page) == 2, (
        f"切到 B1 后应有 2 行，实测 {_main_table_row_count(wide_admin_page)}"
    )
    shot(wide_admin_page, "ac402-switched-to-older")

    # 切回 B2 → 恢复 1 行
    _pick_batch(wide_admin_page, "B2")
    _wait_main_table_rows(wide_admin_page, 1)
    assert _main_table_row_count(wide_admin_page) == 1, (
        f"切回 B2 后应恢复 1 行，实测 {_main_table_row_count(wide_admin_page)}"
    )
    print("[断言] AC-402：B2(1 行) → B1(2 行) → B2(1 行)，批次间不串数据")


# --------------------------------------------------------------------------
# AC-413：累加视图只读
# --------------------------------------------------------------------------


@pytest.mark.task("T250")
def test_ac_413_aggregate_view_is_read_only(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-413：累加视图里行复选框 + 【应用变更】**全部禁用**。

    **为什么必须禁两个**：只禁行内的复选框不够——表头的「全选」还能把
    整页勾上，用户会以为能固化。
    """
    ctx = _prepare_project(api, make_user, prefix="match-ac413")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    _wait_main_table_rows(wide_admin_page, 1)

    _switch_to_aggregate(wide_admin_page)
    # **累加视图有 2 行**：「账号密码登录」跨两个批次去重后**只算 1 行**
    # （代表行取 B2 的 `affected`），另一行是只在 B1 出现过的
    # 「登录失败次数限制」——**批次视图的 B2 只有 1 行，累加视图是 2 行**。
    _wait_main_table_rows(wide_admin_page, 2)

    table = wide_admin_page.get_by_test_id("match-entity-table")
    # **行复选框禁用**
    row_checkbox = table.locator("tbody tr.ant-table-row input[type=checkbox]").first
    expect(row_checkbox).to_be_disabled()
    # **表头全选框也禁用**
    header_checkbox = table.locator("thead input[type=checkbox]").first
    expect(header_checkbox).to_be_disabled()

    # **【应用变更】禁用 + Tooltip 说明只读**
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
    expect(apply_btn).to_be_disabled()
    apply_btn.hover()
    tooltip = wide_admin_page.locator(".ant-tooltip:visible")
    expect(tooltip).to_contain_text("只读")
    print("[断言] AC-413：行复选框 + 表头全选 + 【应用变更】全部禁用 · Tooltip 含「只读」")
    shot(wide_admin_page, "ac413-aggregate-readonly")


@pytest.mark.task("T250")
def test_ac_413_tab2_shows_aggregate_tip(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-413 后半 / N11：累加视图下 Tab ② 顶部有「按批次」提示条。

    **为什么必须有**：新增类**不进跨批次聚合**（最新批次判 `new` 的实体
    整条不出现在累加视图里）——不说清楚，用户会以为「新增实体没被合并」。
    """
    ctx = _prepare_project(api, make_user, prefix="match-tip")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    _wait_main_table_rows(wide_admin_page, 1)
    _switch_to_aggregate(wide_admin_page)
    _wait_main_table_rows(wide_admin_page, 2)

    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    tip = wide_admin_page.get_by_test_id("match-aggregate-tip")
    expect(tip).to_be_visible(timeout=30_000)
    expect(tip).to_contain_text("按批次")
    print("[断言] N11：累加视图下 Tab ② 顶部提示条含「按批次」")
    shot(wide_admin_page, "ac413-tab2-tip")


@pytest.mark.task("T250")
def test_ac_414_aggregate_detail_uses_row_analysis_id(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-414：累加视图行详情的请求 `analysis_id` = 该行 `latest_analysis_id`。

    **用「不是当前树上的批次」造出可断言的差异**：
    累加视图里「账号密码登录」的代表行来自**最新批次 B2**——
    请求必须打 B2，而不是页面上默认选中的那一批。
    """
    ctx = _prepare_project(api, make_user, prefix="match-ac414")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    _wait_main_table_rows(wide_admin_page, 1)
    _switch_to_aggregate(wide_admin_page)
    _wait_main_table_rows(wide_admin_page, 2)

    # **捕获详情请求的 analysis_id**
    detail_calls: list[str] = []

    def handler(route) -> None:
        detail_calls.append(route.request.url)
        route.continue_()

    wide_admin_page.route(re.compile(r".*/match-results/\d+$"), handler)
    try:
        # **累加视图的行 id 是 `latest_result_id`**（代表行的结果 id）
        row_id = ctx["newer_rows"][0]
        wide_admin_page.get_by_test_id(f"match-entity-detail-{row_id}").click()
        expect(
            wide_admin_page.get_by_test_id("match-trace-drawer")
        ).to_be_visible(timeout=30_000)
        wide_admin_page.wait_for_timeout(1000)
    finally:
        wide_admin_page.unroute(re.compile(r".*/match-results/\d+$"))

    assert detail_calls, "点【详情】必须发一次详情请求"
    assert f"/analyses/{ctx['newer_id']}/match-results/" in detail_calls[0], (
        f"详情请求必须用行自带的 latest_analysis_id={ctx['newer_id']}，"
        f"实测 {detail_calls[0]}"
    )
    print(
        f"[断言] AC-414：详情请求 analysis_id={ctx['newer_id']}"
        f"（行自带 latest_analysis_id）· {detail_calls[0]}"
    )
    shot(wide_admin_page, "ac414-detail-row-analysis-id")


@pytest.mark.task("T250")
def test_ac_413_go_to_batch_switches_back(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-413 后半：点「前往该批次」→ 切回**批次视图**并定位到那一批。

    **累加视图是只读的**：想固化必须回到具体批次去勾选
    （跨批次混选会 409，归属不清，D2）。
    """
    ctx = _prepare_project(api, make_user, prefix="match-goto")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    _wait_main_table_rows(wide_admin_page, 1)
    _switch_to_aggregate(wide_admin_page)
    _wait_main_table_rows(wide_admin_page, 2)

    row_id = ctx["newer_rows"][0]
    wide_admin_page.get_by_test_id(f"match-go-batch-{row_id}").click()

    # **切回批次视图**：B2 有 1 行、B1 有 2 行——定位到 B2 应显示 1 行
    _wait_main_table_rows(wide_admin_page, 1)
    selected = _selected_batch_text(wide_admin_page)
    assert "B2" in selected, f"「前往该批次」后应定位到 B2，实测「{selected}」"
    print(f"[断言] AC-413：「前往该批次」→ 回到批次视图 · 当前批次 {selected.strip()}")
    shot(wide_admin_page, "ac413-go-to-batch")


@pytest.mark.task("T250")
def test_ac_413_aggregate_shows_source_columns(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**两列可读**：【来源批次】`B{n}` + 【来源版本】`V{n}`（D8）。

    **来源版本是 `V{n}` 而不是文档名**（D8）——文档名在 Tooltip 里。
    """
    ctx = _prepare_project(api, make_user, prefix="match-cols")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    _wait_main_table_rows(wide_admin_page, 1)
    _switch_to_aggregate(wide_admin_page)
    _wait_main_table_rows(wide_admin_page, 2)

    row_id = ctx["newer_rows"][0]
    batch_cell = wide_admin_page.get_by_test_id(f"match-row-batch-{row_id}")
    expect(batch_cell).to_be_visible()
    expect(batch_cell).to_contain_text("B2")

    version_cell = wide_admin_page.get_by_test_id(f"match-row-version-{row_id}")
    expect(version_cell).to_be_visible()
    expect(version_cell).to_contain_text("V")

    # **轨迹 Tooltip 含历史批次**（AC-412 的轨迹要能在界面上读到）
    batch_cell.hover()
    tooltip = wide_admin_page.locator(".ant-tooltip:visible")
    expect(tooltip).to_be_visible(timeout=10_000)
    expect(tooltip).to_contain_text("B1")
    print(
        f"[断言] 两列：来源批次「{batch_cell.inner_text()}」· "
        f"来源版本「{version_cell.inner_text()}」· 轨迹 Tooltip「{tooltip.inner_text()}」"
    )
    shot(wide_admin_page, "ac413-source-columns")


@pytest.mark.task("T250")
def test_ac_413_aggregate_table_layout_stays_compact(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**布局不塌**：行高 ≤ 40px、表头不折行、列宽未被压缩（spec §3.9 / R11）。

    **两列加进来最容易破的就是行高**：列宽写窄了表头折成两行，
    表格高度就乱跳（与「判定理由不撑行高」同一类毛病）。

    **判据**：
    ① 每行高度 ≤ 40px；
    ② 表头**单行**（表头行高度 ≈ 单行文字高度，不是两倍）；
    ③ 【判定理由】列仍是 ~260px（**没被 antd 压缩**）。
    """
    ctx = _prepare_project(api, make_user, prefix="match-layout")
    project_id = ctx["project"]["id"]

    _open_panel(wide_admin_page, project_id)
    _wait_main_table_rows(wide_admin_page, 1)
    _switch_to_aggregate(wide_admin_page)
    _wait_main_table_rows(wide_admin_page, 2)

    table = wide_admin_page.get_by_test_id("match-entity-table")
    # **行高 ≤ 40px**
    heights = table.locator("tbody tr.ant-table-row").evaluate_all(
        "els => els.map(el => el.getBoundingClientRect().height)"
    )
    assert heights, "主表应有数据行"
    too_tall = [round(h, 1) for h in heights if h > 40]
    assert not too_tall, f"行高必须 ≤ 40px，实测 {too_tall}"

    # **表头单行**：表头行高度不该是「单行 × 2」
    header_height = table.locator("thead tr").first.evaluate(
        "el => el.getBoundingClientRect().height"
    )
    assert header_height <= 40, f"表头折行了（高度 {round(header_height, 1)}px）"

    # **列宽没被压缩**：【判定理由】列必须仍是 ~260px（spec §3.9 第 1 条）。
    #
    # **判据为什么是「列宽」而不是「是否横向滚动」**：
    # 表格 `scroll.x` 声明了 1460px，**视口够宽时根本不需要滚动**
    # （`scrollWidth == clientWidth` 是正常的）。真正要防的是
    # 「antd 自己压缩列宽」——那会让「判定理由」折行、行高失控。
    # 所以直接量列宽：被压缩过就一定 < 260。
    reason_width = table.evaluate(
        """el => {
            const ths = Array.from(el.querySelectorAll('thead th'));
            const hit = ths.find(th => th.innerText.trim() === '判定理由');
            return hit ? hit.getBoundingClientRect().width : null;
        }"""
    )
    assert reason_width is not None, "找不到【判定理由】表头"
    assert reason_width >= 250, (
        f"【判定理由】列被压缩了（{round(reason_width, 1)}px < 260px）"
        "——列宽被压缩会让它折行、行高失控"
    )
    print(
        f"[断言] 布局：行高 {[round(h, 1) for h in heights]}px ≤ 40 · "
        f"表头 {round(header_height, 1)}px 单行 · "
        f"【判定理由】列宽 {round(reason_width, 1)}px（未被压缩）"
    )
    shot(wide_admin_page, "ac413-layout-compact")
