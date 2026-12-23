"""Tab ③「未命中与丢弃」：两类分离 + 中文码 + 目标名 + 分页 + 原因列（16 期 T279）。

覆盖：

- **AC-478**：默认只列**实体丢弃**（真失败，13 条）；候选剔除（122 次）折叠成一条汇总；
- **AC-465**：丢弃码显示**中文**，悬浮可见**原码**；
- **AC-466**：「判定结果」列显示可读实体名（查不到显示「—」）；
- **AC-467**：分页，每页 20 条（25 条 → 2 页）；
- **AC-468**：「原因」列单行省略、悬浮看全文、表格宽度不被撑开；
- **AC-476**：截断时提示条写「本轮丢弃 N 条（仅展示前 200 条）」，表格总条数 = 200；
- **R11**：既有 testid `match-discarded-panel` / `match-discarded-summary` /
  `match-discarded-table` 全部保留。

造数口径：

- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 丢弃明细按真实 `stats` 结构直接写进 `incremental_analyses.stats`
  （与 `test_match_analysis_ui.py` 的 T241 同法——插好之后由**真实详情接口**
  读时补 `target_name`，所以「判定结果」列的名字是后端补出来的）。
"""

import json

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

pytestmark = pytest.mark.e2e

# 丢弃面板 4 列 + 折叠条，默认 1280 视口下截图会裁到列边缘。
VIEWPORT = {"width": 1680, "height": 950}

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。
"""

# 超长原因：不省略会把「原因」列撑到 ~900px
LONG_REASON = (
    "模型调用或解析失败：原文首段「用户输入账号与密码完成登录」之后还有一大段说明，"
    "超过列宽应被单行省略，悬浮时才能看到完整原文，表格宽度不应被撑开。"
)


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（丢弃面板 4 列同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _seed_stats(analysis_id: int, patch: dict) -> None:
    """把丢弃明细写进 `incremental_analyses.stats`（Tab ③ 的数据源）。"""
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    try:
        row = session.execute(
            text("SELECT stats FROM incremental_analyses WHERE id = :id"),
            {"id": analysis_id},
        ).first()
        assert row is not None, f"分析记录 {analysis_id} 不存在"
        raw = row[0]
        stats = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
        stats.update(patch)
        session.execute(
            text("UPDATE incremental_analyses SET stats = :stats WHERE id = :id"),
            {"stats": json.dumps(stats, ensure_ascii=False), "id": analysis_id},
        )
        session.commit()
    finally:
        session.close()


def _prepare_project(api, make_user, *, prefix: str = "discard-split") -> dict:
    """造一个带文档 / 快照 / 分析记录的项目，返回定位所需的一切。"""
    project = api.create_project(_name(prefix))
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
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function['id']}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "function": function,
        "analysis_id": analysis_id,
    }


def _entity_item(
    index: int,
    *,
    function_id: int | None = None,
    code: str = "MATCH_TARGET_OUT_OF_CANDIDATES",
    reason: str = "匹配到的基线不在本轮候选清单内",
) -> dict:
    """一条实体丢弃（真失败）。`function_id=None` 时目标不存在（判定结果显示「—」）。"""
    return {
        "code": code,
        "entity_type": "function",
        "entity_name": f"扫码登录-{index}",
        "target_type": "function",
        "target_id": function_id if function_id is not None else 999999,
        "reason": reason,
    }


def _filtered_item(index: int, function_id: int) -> dict:
    """一条候选剔除（正常过滤）。"""
    return {
        "code": "MATCH_CANDIDATE_OPS_SIDE",
        "entity_type": "function",
        "entity_name": f"扫码登录-{index % 13}",
        "target_type": "function",
        "target_id": function_id,
        "reason": "同名不同域：候选命中运维侧词，与业务侧需求无关",
    }


def _open_discarded_tab(page: Page, project_name: str) -> None:
    page.reload()
    _open_match_panel(page, project_name)
    expect(page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    page.get_by_test_id("match-tab-discarded").click()
    expect(page.get_by_test_id("match-discarded-panel")).to_be_visible(timeout=30_000)


# ---------------------------------------------------------------- AC-478


@pytest.mark.task("T279")
def test_t279_ac_478_default_shows_only_entity_discards(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """默认只列实体丢弃（13 条）；候选剔除（122 次）折叠成一条汇总。"""
    ctx = _prepare_project(api, make_user)
    function_id = int(ctx["function"]["id"])

    entity_items = [_entity_item(i, function_id=function_id) for i in range(13)]
    filtered_items = [_filtered_item(i, function_id) for i in range(122)]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": entity_items,
            "match_discarded_count": len(entity_items),
            "match_discarded_truncated": False,
            "match_filtered": filtered_items,
            "match_filtered_count": len(filtered_items),
            "match_filtered_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 已补写 13 条实体丢弃 + 122 条候选剔除 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 13 条")
    expect(summary).not_to_contain_text("135")

    # 折叠汇总存在、默认不展开
    filtered_summary = wide_admin_page.get_by_test_id(
        "match-discarded-filtered-summary"
    )
    expect(filtered_summary).to_contain_text("本轮过滤候选 122 次")
    expect(wide_admin_page.get_by_test_id("match-filtered-table")).to_have_count(0)

    # 默认行数 = 实体丢弃数（13）；主表不含候选剔除
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(13)
    expect(table).to_contain_text("扫码登录-0")
    expect(table).not_to_contain_text("运维侧候选")
    shot(wide_admin_page, "ac-478-default-entity-only")

    # 展开折叠条 → 候选剔除明细在（中文码 + 总计 122）
    filtered_summary.click()
    filtered_table = wide_admin_page.get_by_test_id("match-filtered-table")
    expect(filtered_table).to_be_visible(timeout=10_000)
    expect(filtered_table).to_contain_text("运维侧候选（同名不同域）")
    # 分页器在表格外层（`.ant-collapse` 内），「共 122 条」在这里
    expect(wide_admin_page.locator(".ant-collapse .ant-pagination").first).to_contain_text(
        "共 122 条"
    )
    shot(wide_admin_page, "ac-478-filtered-expanded")
    print("[断言] AC-478：默认只列 13 条实体丢弃；候选剔除折叠为「本轮过滤候选 122 次」")


# ---------------------------------------------------------------- AC-467


@pytest.mark.task("T279")
def test_t279_ac_467_pagination_twenty_per_page(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """25 条丢弃明细 → 每页 20 条，分 2 页（第 1 页 20 行、第 2 页 5 行）。"""
    ctx = _prepare_project(api, make_user, prefix="discard-page")
    function_id = int(ctx["function"]["id"])

    items = [_entity_item(i, function_id=function_id) for i in range(25)]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": items,
            "match_discarded_count": len(items),
            "match_discarded_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 已补写 25 条丢弃明细 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    panel = wide_admin_page.get_by_test_id("match-discarded-panel")
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    pagination = panel.locator(".ant-pagination").first

    expect(table.locator("tbody tr.ant-table-row")).to_have_count(20)
    expect(pagination).to_contain_text("共 25 条")
    expect(panel.locator(".ant-pagination-item")).to_have_count(2)
    shot(wide_admin_page, "ac-467-page1")

    panel.locator(".ant-pagination-item-2").click()
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(5)
    shot(wide_admin_page, "ac-467-page2")
    print("[断言] AC-467：25 条 → 每页 20 条、共 2 页（20 + 5）")


# ---------------------------------------------------------------- AC-465 / AC-466


@pytest.mark.task("T279")
def test_t279_ac_465_ac_466_chinese_code_and_target_name(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """丢弃码中文 + 悬浮原码（AC-465）；判定结果列显示实体名 / 查不到显示「—」（AC-466）。"""
    ctx = _prepare_project(api, make_user, prefix="discard-code")
    function_id = int(ctx["function"]["id"])

    items = [
        {
            "code": "MATCH_TARGET_OUT_OF_CANDIDATES",
            "entity_type": "function",
            "entity_name": "扫码登录",
            "target_type": "function",
            "target_id": function_id,
            "reason": "匹配到的基线不在本轮候选清单内",
        },
        {
            "code": "MATCH_NO_REASON",
            "entity_type": "function",
            "entity_name": "登录风控策略",
            "target_type": "function",
            "target_id": 999999,
            "reason": "模型未给出任何理由",
        },
        {
            "code": "MATCH_CONTRADICTORY",
            "entity_type": "function",
            "entity_name": "订单导出",
            "target_type": "function",
            "target_id": function_id,
            "reason": "判定为变更却选了未涉及的基线",
        },
    ]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": items,
            "match_discarded_count": len(items),
            "match_discarded_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 已补写 3 条丢弃明细 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    code_0 = wide_admin_page.get_by_test_id("match-discarded-code-0")
    expect(code_0).to_contain_text("目标不在候选清单")
    expect(code_0).not_to_contain_text("MATCH_")
    code_0.hover()
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(
            has_text="MATCH_TARGET_OUT_OF_CANDIDATES"
        )
    ).to_have_count(1)
    # 悬浮层截图用当前视口（整页截图会触发滚动，tooltip 会被收起）
    shot(wide_admin_page, "ac-465-code-tooltip", full_page=False)

    code_1 = wide_admin_page.get_by_test_id("match-discarded-code-1")
    expect(code_1).to_contain_text("未给出理由")
    code_1.hover()
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(
            has_text="MATCH_NO_REASON"
        )
    ).to_have_count(1)
    expect(wide_admin_page.get_by_test_id("match-discarded-code-2")).to_contain_text(
        "判定自相矛盾"
    )
    # 移开鼠标收起 tooltip，再核对表格内容
    wide_admin_page.mouse.move(5, 5)
    expect(wide_admin_page.locator(".ant-tooltip:visible")).to_have_count(0)

    table = wide_admin_page.get_by_test_id("match-discarded-table")
    rows = table.locator("tbody tr.ant-table-row")
    expect(rows.nth(0)).to_contain_text("功能「账号密码登录」")
    expect(rows.nth(1)).to_contain_text("—")
    expect(rows.nth(2)).to_contain_text("功能「账号密码登录」")

    # R11：既有 testid 全部保留
    expect(wide_admin_page.get_by_test_id("match-discarded-panel")).to_be_visible()
    expect(wide_admin_page.get_by_test_id("match-discarded-summary")).to_contain_text(
        "本轮丢弃 3 条"
    )
    shot(wide_admin_page, "ac-466-target-name")
    print("[断言] AC-465 / AC-466：中文码 + 悬浮原码；判定结果显示实体名 / 「—」")


# ---------------------------------------------------------------- AC-468


@pytest.mark.task("T279")
def test_t279_ac_468_reason_cell_is_ellipsized(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """「原因」列单行省略 + 悬浮全文 + 表格宽度不被撑开。"""
    ctx = _prepare_project(api, make_user, prefix="discard-reason")
    function_id = int(ctx["function"]["id"])

    items = [
        _entity_item(0, function_id=function_id, reason=LONG_REASON),
        _entity_item(1, function_id=function_id, reason="模型未给出任何理由"),
    ]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": items,
            "match_discarded_count": len(items),
            "match_discarded_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 已补写 2 条丢弃明细（首条原因超长）—— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    reason = wide_admin_page.get_by_test_id("match-discarded-reason-0")
    expect(reason).to_be_visible()
    # 单行省略：内容宽度超出可见宽度（已截断）
    assert reason.evaluate("el => el.scrollWidth > el.clientWidth"), "超长原因应被截断"
    assert reason.evaluate("el => el.scrollHeight <= el.clientHeight + 2"), "原因应保持单行"

    reason.hover()
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(has_text="超过列宽应被单行省略")
    ).to_have_count(1)
    # 悬浮层截图用当前视口（整页截图会触发滚动，tooltip 会被收起）
    shot(wide_admin_page, "ac-468-reason-tooltip", full_page=False)
    wide_admin_page.mouse.move(5, 5)
    expect(wide_admin_page.locator(".ant-tooltip:visible")).to_have_count(0)

    table = wide_admin_page.get_by_test_id("match-discarded-table")
    reason_header = table.locator("thead th").nth(3)
    box = reason_header.bounding_box()
    assert box is not None, "原因列表头应可见"
    assert box["width"] <= 360, f"原因列宽应受控（实测 {box['width']:.0f}px）"
    overflow = table.evaluate("el => el.scrollWidth - el.clientWidth")
    assert overflow <= 1, f"表格不应被撑开（横向溢出 {overflow}px）"
    shot(wide_admin_page, "ac-468-reason-ellipsis")
    print(
        f"[断言] AC-468：原因列单行省略（scrollWidth > clientWidth）+ 悬浮全文 + "
        f"列宽 {box['width']:.0f}px ≤ 360 · 表格横向溢出 {overflow}px"
    )


# ---------------------------------------------------------------- AC-476


@pytest.mark.task("T279")
def test_t279_ac_476_truncated_hint_matches_table_rows(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """明细被 200 条封顶：提示条写「本轮丢弃 268 条（仅展示前 200 条）」，表格总条数 = 200。"""
    ctx = _prepare_project(api, make_user, prefix="discard-cap")
    function_id = int(ctx["function"]["id"])

    items = [_entity_item(i, function_id=function_id) for i in range(200)]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": items,
            "match_discarded_count": 268,
            "match_discarded_truncated": True,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 已补写 200 条丢弃明细（计数 268 / 已截断）—— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 268 条（仅展示前 200 条）")

    panel = wide_admin_page.get_by_test_id("match-discarded-panel")
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    pagination = panel.locator(".ant-pagination").first
    expect(pagination).to_contain_text("共 200 条")
    # 10 页 × 每页 20 条 = 200 行（与提示条的「仅展示前 200 条」一致）
    expect(panel.locator(".ant-pagination-item-10")).to_have_count(1)
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(20)
    shot(wide_admin_page, "ac-476-truncated")
    print("[断言] AC-476：提示条写「本轮丢弃 268 条（仅展示前 200 条）」，表格共 200 条（10 页）")
