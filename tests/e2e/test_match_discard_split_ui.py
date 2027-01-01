"""Tab ③「丢弃与过滤」：两类分离 + 中文码 + 目标名 + 分页 + 原因列（16 期 T279）。

覆盖：

- **AC-478**：两类分离（16 期口径）；**19 期 T315 起**有实体丢弃时主表 = 实体丢弃 +
  候选过滤追加（「类型」列 Tag 区分；顶部「本轮丢弃 N 条」只算实体丢弃）；候选剔除仍折叠；
- **AC-465**：丢弃码显示**中文**，悬浮可见**中文说明**（17 期 T293 / 17-9 起**不露原码**）；
- **AC-466**：「判定结果」列显示可读实体名（查不到显示「—」）；
- **AC-467**：分页，每页 20 条（25 条 → 2 页）；
- **AC-468**：「原因」列单行省略、悬浮看全文、表格宽度不被撑开；
- **AC-476**：截断时提示条写「本轮丢弃 N 条（仅展示前 200 条）」，表格总条数 = 200；
- **AC-530（19 期 T315）**：Tab ③ 标题「丢弃与过滤」；主表「类型」列（实体丢弃 /
  候选过滤）；`match_discarded_count=0` 且 `match_filtered_count=175` 时空态摘要
  「本轮无实体丢弃；候选过滤 175 条（已折叠，展开查看）」+ 展开入口（点开看到折叠区
  既有明细）；`match_filtered_truncated` 显示「仅展示前 200 条」；
- **R11 / R29**：既有 testid `match-discarded-panel` / `match-discarded-summary` /
  `match-discarded-table` 等全部保留；既有用例改断言不删用例。

造数口径：

- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 丢弃明细按真实 `stats` 结构直接写进 `incremental_analyses.stats`
  （与 `test_match_analysis_ui.py` 的 T241 同法——插好之后由**真实详情接口**
  读时补 `target_name`，所以「判定结果」列的名字是后端补出来的）。
"""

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

    # ---- 19 期 T315（AC-530 / D10）：主表合并两类（候选过滤行**追加展示**）----
    # 表格总条数 = 13 实体丢弃 + 122 候选过滤 = 135；顶部「本轮丢弃 13 条」口径未变
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(20)
    expect(table).to_contain_text("扫码登录-0")
    # 第 1 页前 13 行是实体丢弃、第 14 行起是追加的候选过滤行
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-0")).to_have_text(
        "实体丢弃"
    )
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-12")).to_have_text(
        "实体丢弃"
    )
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-13")).to_have_text(
        "候选过滤"
    )
    expect(table).to_contain_text("运维侧候选（同名不同域）")
    # 表格总条数 = 13 + 122 = 135（明细行数 ≠ 顶部丢弃计数不矛盾：类型列区分）
    expect(
        wide_admin_page.get_by_test_id("match-discarded-panel")
        .locator(".ant-pagination")
        .first
    ).to_contain_text("共 135 条")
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
    print(
        "[断言] AC-478（T315 改断言）：主表 13 条实体丢弃 + 122 条候选过滤追加（类型列区分），"
        "顶部计数仍只算实体丢弃；折叠区保留「本轮过滤候选 122 次」"
    )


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
    # 17 期 T293 / 17-9：Tooltip 只显中文说明，**不露原码**（原码留库）
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(
            has_text="候选清单以外"
        )
    ).to_have_count(1)
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(has_text="MATCH_")
    ).to_have_count(0)
    # 悬浮层截图用当前视口（整页截图会触发滚动，tooltip 会被收起）
    shot(wide_admin_page, "ac-465-code-tooltip", full_page=False)

    code_1 = wide_admin_page.get_by_test_id("match-discarded-code-1")
    expect(code_1).to_contain_text("未给出理由")
    code_1.hover()
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(
            has_text="没有给出判定理由"
        )
    ).to_have_count(1)
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(has_text="MATCH_")
    ).to_have_count(0)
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
    print("[断言] AC-465 / AC-466：中文码 + 悬浮中文说明（不露原码）；判定结果显示实体名 / 「—」")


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
    reason_header = table.locator("thead th").nth(4)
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


# ---------------------------------------------------------------- AC-498（17 期 T293）


@pytest.mark.task("T293")
def test_t293_ac_498_zero_discard_explains_normal_filter_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-498：**零判定失败 + 有正常过滤**时，界面把「正常过滤」与口径讲清楚。

    对应用户问题 4.1：空表 + 下方「本轮过滤候选 250 次」→ 用户以为自相矛盾。
    """
    ctx = _prepare_project(api, make_user, prefix="t293-empty-discard")
    function_id = int(ctx["function"]["id"])
    filtered_items = [_filtered_item(i, function_id) for i in range(13)]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": [],
            "match_discarded_count": 0,
            "match_discarded_truncated": False,
            "match_filtered": filtered_items,
            "match_filtered_count": len(filtered_items),
            "match_filtered_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 0 条判定失败 + 13 条候选剔除 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 0 条（本轮无判定失败）")
    expect(summary).to_contain_text("本轮过滤候选 13 次（正常过滤")
    expect(summary).to_contain_text("实体数 × 每实体被剔候选数")
    # 空态摘要（19 期 T315 / AC-530 新口径）：本轮无实体丢弃；候选过滤 N 条（已折叠，展开查看）
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table).to_contain_text("本轮无实体丢弃；候选过滤 13 条（已折叠，展开查看）")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(0)
    expand = wide_admin_page.get_by_test_id("match-discarded-filtered-expand")
    expect(expand).to_be_visible()
    # 折叠条说明（子串兼容既有 T279 断言）：N 与空态摘要同源（同一个 filteredCount）
    expect(
        wide_admin_page.get_by_test_id("match-discarded-filtered-summary")
    ).to_contain_text("本轮过滤候选 13 次（正常过滤，不影响结论）")
    # 展开入口点开即展开折叠区既有明细
    expect(wide_admin_page.get_by_test_id("match-filtered-table")).to_have_count(0)
    expand.click()
    filtered_table = wide_admin_page.get_by_test_id("match-filtered-table")
    expect(filtered_table).to_be_visible(timeout=10_000)
    expect(filtered_table).to_contain_text("运维侧候选（同名不同域）")
    shot(wide_admin_page, "ac-498-zero-discard")
    print("[断言] AC-498：0 条判定失败 → 解释句含「正常过滤」+ M = 实体数 × 每实体被剔候选数 + 空态摘要与展开入口")


@pytest.mark.task("T293")
def test_t293_ac_498_zero_filtered_hides_filter_sentence_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-498 边界：`filteredCount === 0` 时**不显示**「过滤候选 0 次」第二句。"""
    ctx = _prepare_project(api, make_user, prefix="t293-zero-filtered")
    function_id = int(ctx["function"]["id"])
    items = [_entity_item(i, function_id=function_id) for i in range(2)]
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
        " · 2 条判定失败 + 0 条候选剔除 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 2 条（判定失败，详见下表）")
    expect(summary).not_to_contain_text("本轮过滤候选")
    expect(summary).not_to_contain_text("每实体被剔候选数")
    expect(summary).not_to_contain_text("本轮无判定失败")
    # 无过滤 → 无折叠条
    expect(
        wide_admin_page.get_by_test_id("match-discarded-filtered-summary")
    ).to_have_count(0)
    shot(wide_admin_page, "ac-498-zero-filtered")
    print("[断言] AC-498 边界：filteredCount=0 不显示过滤解释句、无折叠条")


@pytest.mark.task("T293")
def test_t293_ac_498_empty_and_zero_filtered_text_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-498 空态（无判定失败且无过滤）：不挂「已折叠」尾巴。"""
    ctx = _prepare_project(api, make_user, prefix="t293-empty-all")
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": [],
            "match_discarded_count": 0,
            "match_discarded_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 0 条丢弃 + 0 条过滤 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])
    # 空态下断言的文案在 loading 期间就已成立 —— 等表格 loading 收起再断言/截图
    wide_admin_page.wait_for_timeout(200)
    expect(
        wide_admin_page.locator(
            "[data-testid='match-discarded-panel'] .ant-spin-spinning"
        )
    ).to_have_count(0, timeout=30_000)

    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 0 条（本轮无判定失败）")
    expect(summary).not_to_contain_text("本轮过滤候选")
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table).to_contain_text("本轮无实体丢弃")
    expect(table).not_to_contain_text("已折叠")
    expect(
        wide_admin_page.get_by_test_id("match-discarded-filtered-expand")
    ).to_have_count(0)
    shot(wide_admin_page, "ac-498-empty-all")
    print("[断言] AC-498 空态：无实体丢弃且无过滤 → 空态文案「本轮无实体丢弃」不带折叠尾巴")


# ---------------------------------------------------------------- AC-499（17 期 T293）


@pytest.mark.parametrize("viewport_width", [1680, 1280, 1024])
@pytest.mark.task("T293")
def test_t293_ac_499_target_name_column_no_overlap_ui(
    browser,
    base_url: str,
    admin_storage_state: dict,
    api,
    make_user,
    shot,
    viewport_width: int,
) -> None:
    """AC-499：目标名列**显式 width** + 窄视口下两列文字**不重叠**（视口参数化）。

    旧实现：目标名列不设 width + 单元格 `inline-block maxWidth:220` →
    窄视口下列宽 < 220 但内容仍按 220 渲染 → 压到「判定结果」列上。
    """
    ctx = _prepare_project(api, make_user, prefix=f"t293-colw-{viewport_width}")
    function_id = int(ctx["function"]["id"])
    long_name = "超长的需求侧实体名称用于验证目标名列省略与不重叠行为"
    items = [
        {
            "code": "MATCH_TARGET_OUT_OF_CANDIDATES",
            "entity_type": "function",
            "entity_name": long_name,
            "target_type": "function",
            "target_id": function_id,
            "reason": "匹配到的基线不在本轮候选清单内",
        },
        _entity_item(1, function_id=function_id),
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
        f" · 视口宽 {viewport_width} —— 这几条是我造的，请勿同时操作"
    )

    context = browser.new_context(
        base_url=base_url,
        storage_state=admin_storage_state,
        viewport={"width": viewport_width, "height": 950},
    )
    page = context.new_page()
    page.goto("/projects")
    try:
        _open_discarded_tab(page, ctx["project"]["name"])

        table = page.get_by_test_id("match-discarded-table")
        headers = table.locator("thead th")
        # 列序（19 期 T315 起）：类型(0) / 丢弃原因(1) / 目标名(2) / 判定结果(3) / 原因(4)
        target_header = headers.nth(2)
        expect(target_header).to_contain_text("目标名")
        header_box = target_header.bounding_box()
        assert header_box is not None, "目标名列表头应可见"

        # ① 目标名列**显式 width** → 列宽受控（去掉 width 它会吸收剩余宽度 → 远超 300，M16 红）
        assert 200 <= header_box["width"] <= 300, (
            f"视口 {viewport_width}：目标名列宽应受控在 ~240（实测 {header_box['width']:.0f}px）"
        )
        col_width = (
            table.locator("colgroup col").nth(2).evaluate("el => el.style.width")
        )
        assert col_width == "240px", (
            f"目标名列 col 显式 width 应为 240px，实测 {col_width!r}"
        )

        # ② 两列文字不重叠（几何断言：目标名单元格右边界 ≤ 判定结果单元格左边界）
        rows = table.locator("tbody tr.ant-table-row")
        name_cell = rows.nth(0).locator("td").nth(2)
        result_cell = rows.nth(0).locator("td").nth(3)
        name_box = name_cell.bounding_box()
        result_box = result_cell.bounding_box()
        assert name_box is not None and result_box is not None
        assert name_box["x"] + name_box["width"] <= result_box["x"] + 1, (
            f"视口 {viewport_width}：目标名单元格压到判定结果列：{name_box} vs {result_box}"
        )

        # ③ 超长目标名在**自己单元格内**省略（不溢出到下一列）
        name_text = page.get_by_test_id("match-discarded-name-0")
        expect(name_text).to_be_visible()
        metrics = name_text.evaluate(
            "el => ({scrollWidth: el.scrollWidth, clientWidth: el.clientWidth, "
            "right: el.getBoundingClientRect().right})"
        )
        assert metrics["scrollWidth"] > metrics["clientWidth"], (
            f"视口 {viewport_width}：超长目标名应被截断（{metrics}）"
        )
        assert metrics["right"] <= result_box["x"] + 1, (
            f"视口 {viewport_width}：目标名文本溢出到判定结果列（right={metrics['right']:.0f} > {result_box['x']:.0f}）"
        )
        print(
            f"[测量] 视口 {viewport_width}：目标名列宽={header_box['width']:.0f}px · "
            f"目标名 cell 右={name_box['x'] + name_box['width']:.0f} · "
            f"判定结果 cell 左={result_box['x']:.0f}"
        )
        shot(page, f"ac-499-w{viewport_width}")
    finally:
        context.close()


# ---------------------------------------------------------------- AC-530（19 期 T315）


@pytest.mark.task("T315")
def test_t315_ac_530_empty_summary_and_expand_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-530：`match_discarded_count=0` + `match_filtered_count=175` → 改名 + 空态摘要 + 展开入口。"""
    ctx = _prepare_project(api, make_user, prefix="t315-empty-175")
    function_id = int(ctx["function"]["id"])
    filtered_items = [_filtered_item(i, function_id) for i in range(175)]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": [],
            "match_discarded_count": 0,
            "match_discarded_truncated": False,
            "match_filtered": filtered_items,
            "match_filtered_count": 175,
            "match_filtered_truncated": False,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 0 条实体丢弃 + 175 条候选过滤 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    # ① Tab ③ 改名「丢弃与过滤」
    expect(wide_admin_page.get_by_test_id("match-tab-discarded")).to_have_text(
        "丢弃与过滤"
    )
    # ② 顶部计数仍只算实体丢弃（候选过滤不混进丢弃计数）
    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 0 条")
    expect(summary).not_to_contain_text("本轮丢弃 175")

    # ③ 空态摘要：「本轮无实体丢弃；候选过滤 175 条（已折叠，展开查看）」+ 展开入口
    empty = wide_admin_page.get_by_test_id("match-discarded-empty")
    expect(empty).to_contain_text("本轮无实体丢弃")
    expect(empty).to_contain_text("候选过滤 175 条")
    expect(empty).to_contain_text("已折叠，展开查看")
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(0)
    expand = wide_admin_page.get_by_test_id("match-discarded-filtered-expand")
    expect(expand).to_be_visible()

    # ④ 折叠区摘要同源（同一个 filteredCount = 175）；默认未展开
    expect(
        wide_admin_page.get_by_test_id("match-discarded-filtered-summary")
    ).to_contain_text("本轮过滤候选 175 次")
    expect(wide_admin_page.get_by_test_id("match-filtered-table")).to_have_count(0)

    # ⑤ 面板无原码 / 无裸 id（R19）
    panel_text = wide_admin_page.get_by_test_id("match-discarded-panel").inner_text()
    assert "MATCH_" not in panel_text, f"面板出现原码：{panel_text[:120]}"
    assert re.findall(r"#\d+", panel_text) == [], f"面板出现裸 id：{panel_text[:120]}"
    shot(wide_admin_page, "ac-530-empty-summary")

    # ⑥ 点展开入口 → 折叠区既有明细可见
    expand.click()
    filtered_table = wide_admin_page.get_by_test_id("match-filtered-table")
    expect(filtered_table).to_be_visible(timeout=10_000)
    expect(filtered_table).to_contain_text("运维侧候选（同名不同域）")
    expect(wide_admin_page.locator(".ant-collapse .ant-pagination").first).to_contain_text(
        "共 175 条"
    )
    print(
        "[断言] AC-530：Tab「丢弃与过滤」；空态「本轮无实体丢弃；候选过滤 175 条（已折叠，展开查看）」"
        "+ 展开入口点开可见折叠区既有明细；顶部丢弃计数仍 0"
    )


@pytest.mark.task("T315")
def test_t315_ac_530_merged_table_type_column_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-530：「类型」列合并两类——有实体丢弃时候选过滤行追加展示（不混进丢弃计数）。"""
    ctx = _prepare_project(api, make_user, prefix="t315-merged")
    function_id = int(ctx["function"]["id"])
    entity_items = [_entity_item(i, function_id=function_id) for i in range(2)]
    filtered_items = [_filtered_item(i, function_id) for i in range(3)]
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
        " · 2 条实体丢弃 + 3 条候选过滤 —— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    expect(wide_admin_page.get_by_test_id("match-tab-discarded")).to_have_text(
        "丢弃与过滤"
    )
    summary = wide_admin_page.get_by_test_id("match-discarded-summary")
    expect(summary).to_contain_text("本轮丢弃 2 条")
    expect(summary).not_to_contain_text("本轮丢弃 5")

    # 主表 5 行：前 2 行实体丢弃、后 3 行追加的候选过滤（类型列 Tag 区分）
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(5)
    expect(
        wide_admin_page.get_by_test_id("match-discarded-panel")
        .locator(".ant-pagination")
        .first
    ).to_contain_text("共 5 条")
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-0")).to_have_text(
        "实体丢弃"
    )
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-1")).to_have_text(
        "实体丢弃"
    )
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-2")).to_have_text(
        "候选过滤"
    )
    expect(wide_admin_page.get_by_test_id("match-discarded-type-tag-4")).to_have_text(
        "候选过滤"
    )
    # 折叠区仍在（摘要同源）
    expect(
        wide_admin_page.get_by_test_id("match-discarded-filtered-summary")
    ).to_contain_text("本轮过滤候选 3 次")
    # 行数与计数口径不矛盾：顶部「本轮丢弃 2 条」只算实体丢弃，表内 5 行由类型列区分
    panel_text = wide_admin_page.get_by_test_id("match-discarded-panel").inner_text()
    assert "MATCH_" not in panel_text
    shot(wide_admin_page, "ac-530-merged-table")
    print(
        "[断言] AC-530：类型列合并两类（2 实体丢弃 + 3 候选过滤追加）；"
        "顶部「本轮丢弃 2 条」只算实体丢弃；表格共 5 条与计数不矛盾"
    )


@pytest.mark.task("T315")
def test_t315_ac_530_filtered_truncated_hint_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-530：`match_filtered_truncated` → 「仅展示前 200 条」（明细行数 ≠ 总数不矛盾）。"""
    ctx = _prepare_project(api, make_user, prefix="t315-filtered-cap")
    function_id = int(ctx["function"]["id"])
    filtered_items = [_filtered_item(i, function_id) for i in range(200)]
    _seed_stats(
        ctx["analysis_id"],
        {
            "match_discarded": [],
            "match_discarded_count": 0,
            "match_discarded_truncated": False,
            "match_filtered": filtered_items,
            "match_filtered_count": 268,
            "match_filtered_truncated": True,
        },
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 200 条候选过滤明细（计数 268 / 已截断）—— 这几条是我造的，请勿同时操作"
    )

    _open_discarded_tab(wide_admin_page, ctx["project"]["name"])

    # 空态摘要含真实总数 268 + 截断提示「仅展示前 200 条」
    empty = wide_admin_page.get_by_test_id("match-discarded-empty")
    expect(empty).to_contain_text("本轮无实体丢弃")
    expect(empty).to_contain_text("候选过滤 268 条")
    expect(empty).to_contain_text("仅展示前 200 条")
    # 折叠区摘要同样带截断提示
    filtered_summary = wide_admin_page.get_by_test_id(
        "match-discarded-filtered-summary"
    )
    expect(filtered_summary).to_contain_text("本轮过滤候选 268 次")
    expect(filtered_summary).to_contain_text("仅展示前 200 条")
    shot(wide_admin_page, "ac-530-truncated")

    # 展开 → 明细恰 200 条（10 页 × 20），与「仅展示前 200 条」一致
    wide_admin_page.get_by_test_id("match-discarded-filtered-expand").click()
    filtered_table = wide_admin_page.get_by_test_id("match-filtered-table")
    expect(filtered_table).to_be_visible(timeout=10_000)
    expect(
        wide_admin_page.locator(".ant-collapse .ant-pagination").first
    ).to_contain_text("共 200 条")
    panel = wide_admin_page.get_by_test_id("match-discarded-panel")
    expect(panel.locator(".ant-collapse .ant-pagination-item-10")).to_have_count(1)
    expect(filtered_table.locator("tbody tr.ant-table-row")).to_have_count(20)
    print(
        "[断言] AC-530：match_filtered_truncated → 摘要/折叠条均显示「仅展示前 200 条」，"
        "明细 200 条（10 页），明细行数 ≠ 总数 268 不矛盾"
    )
