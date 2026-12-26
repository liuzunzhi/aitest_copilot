"""【人工改判】/【撤销改判】/ 护栏文案可读化的前台闭环（17 期 T292b）。

页面入口：项目详情 →「增量分析」Tab → 主表（批次视图）。

覆盖三件事（AC-495 / AC-497 / AC-502 + D10 / D11）：

1. **改判闭环**（`test_ac_495_497_override_flow_ui`）：
   - 来源列 Tag 文案：「建议人工确认」（`constraint_keyword_hint`）与「置信度偏低」
     （`MATCH_LOW_CONFIDENCE`）各自可见且区分，原护栏 Tag「护栏提示」不再出现；
   - Tooltip 只中文说明、**不露原码**；
   - 详情抽屉留痕段落去原码后缀（`match-trace-guard-{code}` testid 不改名）；
   - 改判弹窗下拉**只列本项目 / 本版本冻结结构**的实体（D10 前端过滤：他项目诱饵
     功能 + 冻结后新建的功能都不出现）→ 选目标 + 填说明 → 确认；
   - 改判后：来源列变「已人工改判」、原护栏 Tag 消失、目标列变新目标名、
     **该行自动勾选**（D11）、`应用变更 (1)`；API 回查 `overridden / guard_handled /
     guard_note`（**原码留库**）。
2. **撤销改判 + 文案区分**（`test_ac_502_override_revert_and_copy_distinct_ui`）：
   - 初始态**确未勾选**（`应用变更 (0)` 禁用）→ UI 改判后自动勾选（D11）→
     【撤销改判】二次确认（含「已固化的标签不受影响」，与【撤销】的「误判 / 标签失效」
     逐条区分）→ 确认 → 恢复原目标 + **恢复原未勾选态**（D11）；
   - API 回查 `overridden=false / guard_handled=false / matched_target_*` 还原；
   - 【撤销】既有行为回归：已固化行点【撤销】仍走「标签失效 + 行归档退出主表」。
3. **累加视图只读 + 提示条**（`test_ac_497_aggregate_view_no_override_ui`）：
   - 累加视图显示 `match-aggregate-override-tip`（改判只在批次视图可用）；
   - 无【改判】/【撤销改判】/【撤销】按钮（行仍可见，防空表假绿）。

造数口径：
- 项目 / 模块 / 功能 / 功能点 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 匹配结果行按真实表结构补写（`seed_match_results`），含 `guard_note`；
- 改判 / 撤销改判 / 撤销 **走真实端点**。

**两个防假绿的前置断言**（用例内显式钉住）：
- **冻结后新建的功能**（`冻结后新建功能`）**必须在 approve 之后建**，并先经
  `GET /baselines/revisions/{id}` 确认冻结结构里没有它 → 下拉里看不到它才是
  「前端按冻结结构过滤」（不靠后端 400 兜底）；
- **改判前该行未勾选** → 改判后变勾选、撤销改判后回到未勾选，D11 恢复原勾选态
  才有区分力。
"""

import time

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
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

# 主表 8 列 + 操作列 4 个按钮（T292 加宽到 260px）同屏核对。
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
    """更宽的已登录页面（主表 8 列 + 操作列 4 按钮同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _create_point(api, project_id: int, function_id: int, name: str) -> dict:
    """建一个基线功能点（真实接口）。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/functions/{function_id}/feature-points",
        data={"name": name},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return response.json()


def _prepare(api, make_user) -> dict:
    """造一个带文档 / 冻结快照 / 分析记录 / 3 条结果行的项目。

    三条结果行（`row_ids` 顺序与 `seed_match_results` 入参一致）：
    - `row_ids[0]`：账号密码登录 → fn_a，`guard_note=None`（「模型判定」）；
    - `row_ids[1]`：登录失败次数限制 → fn_b，`guard_note=constraint_keyword_hint`
      （「建议人工确认」）；
    - `row_ids[2]`：短信验证码登录 → fn_b，`guard_note=MATCH_LOW_CONFIDENCE` +
      低置信度 0.6（「置信度偏低」）。

    **两个诱饵**：
    - 同项目、**approve 之后**新建的 `冻结后新建功能`（不在冻结 `structure` 内）；
    - **另一个项目**的 `他项目诱饵功能`（跨项目）。
    """
    project = api.create_project(_name("match-override"))
    module = _create_module(api, project["id"], "登录模块")
    fn_a = _create_function(api, project["id"], module["id"], "账号密码登录")
    fn_b = _create_function(api, project["id"], module["id"], "登录失败次数限制")
    point = _create_point(api, project["id"], fn_a["id"], "记住密码")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)

    # ---- 诱饵 1：**approve 之后**才建 —— 不在冻结 structure 内（D10 前端过滤）----
    fn_after = _create_function(api, project["id"], module["id"], "冻结后新建功能")

    # ---- 诱饵 2：**另一个项目**的基线功能（跨项目不可选）----
    other_project = api.create_project(_name("match-override-other"))
    other_module = _create_module(api, other_project["id"], "他项目模块")
    other_fn = _create_function(
        api, other_project["id"], other_module["id"], "他项目诱饵功能"
    )

    # **防假绿**：冻结结构必须非空、含 fn_a / fn_b / point，且**不含** fn_after
    rev_detail = api.ctx.get(
        f"/api/projects/{project['id']}/baselines/revisions/{revision['id']}",
        headers=_headers(api),
    )
    assert rev_detail.status == 200, rev_detail.text()
    structure = rev_detail.json().get("structure")
    assert structure, "快照应冻结 structure（否则下拉会走降级分支，D10 前端过滤断言失去意义）"
    structure_fn_ids: set[int] = set()
    structure_point_ids: set[int] = set()
    for node in structure:
        for fn in node.get("functions", []):
            structure_fn_ids.add(int(fn["id"]))
            for pnt in fn.get("feature_points", []):
                structure_point_ids.add(int(pnt["id"]))
    assert int(fn_a["id"]) in structure_fn_ids
    assert int(fn_b["id"]) in structure_fn_ids
    assert int(point["id"]) in structure_point_ids
    assert int(fn_after["id"]) not in structure_fn_ids, (
        "冻结后新建的功能不应在冻结 structure 内（approve 之后才建）"
    )

    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    analysis_id = _create_match_analysis(
        api,
        project["id"],
        int(revision["id"]),
        [int(item["id"]) for item in chapters],
    )

    chapter_login = by_title.get("2.1 账号密码登录") or int(chapters[3]["id"])
    chapter_limit = by_title.get("2.2 登录失败次数限制") or int(chapters[4]["id"])
    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": chapter_login,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(fn_a["id"]),
                "category": "affected",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能「账号密码登录」指向同一个业务能力。"],
            },
            {
                "root_chapter_id": chapter_limit,
                "entity_name": "登录失败次数限制",
                "matched_target_type": "function",
                "matched_target_id": int(fn_b["id"]),
                "category": "affected",
                "impact_level": "medium",
                "confidence": 0.85,
                "guard_note": "constraint_keyword_hint",
                "reasons": ["含约束词（连续 5 次锁定），可能是已有功能的规则改动。"],
            },
            {
                "root_chapter_id": chapter_limit,
                "entity_name": "短信验证码登录",
                "matched_target_type": "function",
                "matched_target_id": int(fn_b["id"]),
                "category": "affected",
                "impact_level": "low",
                "confidence": 0.6,
                "guard_note": "MATCH_LOW_CONFIDENCE",
                "reasons": ["置信度偏低，待人工确认。"],
            },
        ],
    )
    # **批次必须标成 `succeeded`**：前端默认只选 `succeeded` 的批次。
    mark_analysis_succeeded(analysis_id)
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={fn_a['id']} / {fn_b['id']}"
        f" · 功能点 id={point['id']} · 结果行 id={row_ids}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "fn_a": fn_a,
        "fn_b": fn_b,
        "point": point,
        "fn_after": fn_after,
        "other_project": other_project,
        "other_fn": other_fn,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _row_of(page: Page, row_id: int):
    """主表里那一行（按实体名定位）。"""
    return page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first


def _row_from_api(api, ctx: dict, row_id: int) -> dict:
    """经真实接口回查一条匹配结果行（`MatchEntityOut`）。"""
    response = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses"
        f"/{ctx['analysis_id']}/match-results?page_size=50",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    for item in response.json()["items"]:
        if int(item["id"]) == int(row_id):
            return item
    raise AssertionError(f"接口里找不到结果行 {row_id}")


def _apply_all(api, ctx: dict, items: list[dict]) -> None:
    """【应用变更】——先固化出标签 + 映射行。"""
    response = api.ctx.post(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses"
        f"/{ctx['analysis_id']}/match-results/apply",
        data={"items": items},
        headers=_headers(api),
    )
    assert response.status == 200, response.text()


def _open_override_modal(page: Page, row_id: int) -> None:
    """点【改判】→ 弹窗可见。"""
    page.get_by_test_id(f"match-entity-override-{row_id}").click()
    expect(page.get_by_test_id("match-override-modal-body")).to_be_visible(
        timeout=30_000
    )


def _open_target_dropdown(page: Page):
    """打开改判目标下拉，返回可见的 dropdown 定位器。"""
    page.get_by_test_id("match-override-target-select").locator(
        ".ant-select"
    ).click()
    dropdown = page.locator(".ant-select-dropdown:visible")
    expect(dropdown).to_be_visible(timeout=30_000)
    return dropdown


def _wait_option_texts(
    page: Page, expected_count: int, timeout_ms: int = 30_000
) -> list[str]:
    """等下拉选项**稳定渲染**后返回全部选项文本。

    antd v6 的虚拟列表先渲染隐藏的 a11y listbox，可见选项元素是**异步挂载**
    的（打开瞬间可能闪断重排）——一次性 `all_inner_texts()` 会抓到空数组
    （实测：`to_have_count(3)` 刚过、下一次调用就变 0）。所以这里按
    「数量达标且文本非空」轮询确认。
    """
    deadline = time.monotonic() + timeout_ms / 1000
    last: list[str] = []
    while time.monotonic() < deadline:
        option = page.locator(".ant-select-dropdown:visible .ant-select-item-option")
        if option.count() == expected_count:
            texts = option.all_inner_texts()
            if len(texts) == expected_count and all(t.strip() for t in texts):
                return texts
            last = texts
        page.wait_for_timeout(100)
    raise AssertionError(
        f"等不到 {expected_count} 个稳定的下拉选项（最后一次：{last!r}）"
    )


def _pick_target_and_submit(
    page: Page, option_text: str, note: str | None = None
) -> None:
    """在下拉里选目标 → 填说明（可选）→ 点【确认改判】→ 等成功提示。"""
    dropdown = _open_target_dropdown(page)
    option = dropdown.locator(".ant-select-item-option").filter(
        has_text=option_text
    ).first
    expect(option).to_be_visible(timeout=30_000)
    option.click()
    expect(page.locator(".ant-select-dropdown:visible")).to_have_count(0)
    if note:
        page.get_by_test_id("match-override-note").fill(note)
    page.locator(".ant-modal").get_by_role("button", name="确认改判").click()
    expect(page.locator(".ant-message")).to_contain_text("已改判", timeout=60_000)


# ---------------------------------------------------------------- 用例 1


@pytest.mark.task("T292")
def test_ac_495_497_override_flow_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """改判闭环：护栏文案 + Tooltip 中文 + 抽屉去原码 + D10 下拉过滤 + 改判 + D11 自动勾选。"""
    ctx = _prepare(api, make_user)
    row_login, row_hint, row_low = ctx["row_ids"]
    point_id = int(ctx["point"]["id"])

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(3, timeout=60_000)

    # ---- ① 来源列 Tag 文案：三个 Tag 各自可见、互不混 ----
    hint_row = _row_of(wide_admin_page, row_hint)
    expect(hint_row).to_contain_text("建议人工确认")
    expect(hint_row).not_to_contain_text("护栏提示")
    expect(hint_row).not_to_contain_text("constraint_keyword_hint")
    low_row = _row_of(wide_admin_page, row_low)
    expect(low_row).to_contain_text("置信度偏低")
    expect(_row_of(wide_admin_page, row_login)).to_contain_text("模型判定")
    # 页面文本层不出现原码（R19）
    expect(wide_admin_page.locator("body")).not_to_contain_text(
        "constraint_keyword_hint"
    )
    print("[断言] 护栏 Tag 文案：建议人工确认 / 置信度偏低 / 模型判定 区分且无原码")
    shot(wide_admin_page, "guard-tags")

    # ---- ② Tooltip 只中文说明、不露原码 ----
    hint_row.locator(".ant-tag").filter(has_text="建议人工确认").first.hover()
    tooltip = wide_admin_page.locator(".ant-tooltip:visible")
    expect(tooltip).to_contain_text("约束词提示", timeout=30_000)
    expect(tooltip).not_to_contain_text("constraint_keyword_hint")
    shot(wide_admin_page, "guard-tooltip", full_page=False)
    wide_admin_page.mouse.move(5, 5)
    expect(wide_admin_page.locator(".ant-tooltip:visible")).to_have_count(0)
    print("[断言] Tooltip 中文说明、不含原码")

    # ---- ③ 详情抽屉留痕段落去原码后缀 ----
    wide_admin_page.get_by_test_id(f"match-entity-detail-{row_hint}").click()
    drawer = wide_admin_page.get_by_test_id("match-trace-drawer")
    expect(drawer).to_be_visible(timeout=30_000)
    guard = wide_admin_page.get_by_test_id(
        "match-trace-guard-constraint_keyword_hint"
    )
    expect(guard).to_be_visible()
    expect(guard).to_contain_text("约束词提示")
    expect(guard).not_to_contain_text("（constraint_keyword_hint）")
    expect(drawer).not_to_contain_text("constraint_keyword_hint")
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "drawer-no-raw-code", full_page=False)
    wide_admin_page.keyboard.press("Escape")
    expect(drawer).to_be_hidden(timeout=10_000)
    print("[断言] 抽屉留痕只显中文说明，不含原码后缀")

    # ---- ④ 改判弹窗：D10 下拉只列本项目 / 本版本冻结结构 ----
    _open_override_modal(wide_admin_page, row_hint)
    dropdown = _open_target_dropdown(wide_admin_page)
    # 等异步取数 + antd 虚拟列表渲染稳定（冻结结构里恰 3 个候选：2 功能 + 1 功能点）
    option_texts = _wait_option_texts(wide_admin_page, 3)
    joined = " | ".join(option_texts)
    print(f"[测量] 改判下拉选项 = {option_texts}")
    assert "账号密码登录" in joined, f"应列出本版本功能：{option_texts}"
    assert "登录失败次数限制" in joined, f"应列出本版本功能：{option_texts}"
    assert "记住密码" in joined, f"应列出本版本功能点：{option_texts}"
    assert "冻结后新建功能" not in joined, (
        f"冻结后新建的功能不在冻结结构内，下拉不应列出：{option_texts}"
    )
    assert "他项目诱饵功能" not in joined, (
        f"他项目实体不可选（D10），下拉不应列出：{option_texts}"
    )
    assert len(option_texts) == 3, (
        f"冻结结构内应恰有 3 个可选实体（2 功能 + 1 功能点），实际：{option_texts}"
    )
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "override-dropdown", full_page=False)

    # ---- ⑤ 选目标 + 填说明 → 确认改判 ----
    dropdown.locator(".ant-select-item-option").filter(
        has_text="记住密码"
    ).first.click()
    expect(wide_admin_page.locator(".ant-select-dropdown:visible")).to_have_count(0)
    wide_admin_page.get_by_test_id("match-override-note").fill("应归到记住密码功能点")
    wide_admin_page.wait_for_timeout(200)
    shot(wide_admin_page, "override-modal-filled", full_page=False)
    wide_admin_page.locator(".ant-modal").get_by_role(
        "button", name="确认改判"
    ).click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已改判", timeout=60_000
    )

    # ---- ⑥ 改判后：来源列变「已人工改判」+ 目标列变新目标 + 自动勾选（D11）----
    overridden_tag = wide_admin_page.get_by_test_id(
        f"match-entity-overridden-{row_hint}"
    )
    expect(overridden_tag).to_be_visible(timeout=60_000)
    expect(overridden_tag).to_have_text("已人工改判")
    expect(_row_of(wide_admin_page, row_hint)).not_to_contain_text("建议人工确认")
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-target-{row_hint}")
    ).to_contain_text("记住密码")
    # **D11**：改判成功 → 该行自动勾选；其他行未勾选
    expect(_row_of(wide_admin_page, row_hint).get_by_role("checkbox")).to_be_checked()
    expect(
        _row_of(wide_admin_page, row_login).get_by_role("checkbox")
    ).not_to_be_checked()
    expect(wide_admin_page.get_by_test_id("match-apply-btn")).to_contain_text(
        "应用变更 (1)"
    )
    shot(wide_admin_page, "override-success")
    print("[断言] 改判成功：已人工改判 Tag + 目标变记住密码 + 自动勾选 1 行")

    # ---- ⑦ API 回查：留痕字段 + 原码留库 ----
    fresh = _row_from_api(api, ctx, row_hint)
    assert fresh["matched_target_type"] == "feature_point", fresh
    assert int(fresh["matched_target_id"]) == point_id, fresh
    assert fresh["matched_target_name"] == "记住密码", fresh
    assert fresh["overridden"] is True, fresh
    assert fresh["guard_handled"] is True, fresh
    assert fresh["guard_note"] == "constraint_keyword_hint", (
        f"原码必须留库（R19），实际 {fresh['guard_note']!r}"
    )
    assert fresh["category"] == "affected", "改判不改 category"
    print("[断言] API 回查：改判留痕齐备 + guard_note 原码留库 + category 不变")


# ---------------------------------------------------------------- 用例 2


@pytest.mark.task("T292")
def test_ac_502_override_revert_and_copy_distinct_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """撤销改判：初始未勾选 → 改判自动勾选 → 撤销改判恢复原勾选态（D11）+ 文案区分。"""
    ctx = _prepare(api, make_user)
    row_login, row_hint, _row_low = ctx["row_ids"]
    fn_a_id = int(ctx["fn_a"]["id"])
    fn_b_id = int(ctx["fn_b"]["id"])

    # 先固化 row_login（给【撤销】回归留一条有映射行的已固化行）
    _apply_all(
        api,
        ctx,
        [
            {
                "target_type": "function",
                "target_id": fn_a_id,
                "label_type": "affected",
            }
        ],
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(3, timeout=60_000)

    # ---- ① 防假绿：改判前该行**确实未勾选**（不预勾选）----
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
    expect(_row_of(wide_admin_page, row_hint).get_by_role("checkbox")).not_to_be_checked()
    expect(apply_btn).to_contain_text("应用变更 (0)")
    expect(apply_btn).to_be_disabled()
    print("[断言] 初始态：改判前该行未勾选、应用变更 (0) 禁用")

    # ---- ② 改判到 fn_a（账号密码登录）→ 自动勾选（D11）----
    _open_override_modal(wide_admin_page, row_hint)
    _pick_target_and_submit(
        wide_admin_page, "功能 · 登录模块 / 账号密码登录", note="临时改判"
    )
    expect(wide_admin_page.get_by_test_id(f"match-entity-overridden-{row_hint}")).to_be_visible(
        timeout=60_000
    )
    expect(_row_of(wide_admin_page, row_hint).get_by_role("checkbox")).to_be_checked()
    expect(apply_btn).to_contain_text("应用变更 (1)")

    # 【撤销改判】按钮出现（仅 overridden 时渲染）
    revert_btn = wide_admin_page.get_by_test_id(
        f"match-entity-override-revert-{row_hint}"
    )
    expect(revert_btn).to_be_visible()
    expect(revert_btn).to_have_text("撤销改判")
    print("[断言] 改判后：自动勾选 + 应用变更 (1) + 撤销改判按钮出现")

    # ---- ③ 文案区分：【撤销】vs【撤销改判】 ----
    wide_admin_page.get_by_test_id(f"match-entity-revoke-{row_login}").click()
    revoke_confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(revoke_confirm).to_be_visible(timeout=30_000)
    expect(revoke_confirm).to_contain_text("撤销")
    expect(revoke_confirm).to_contain_text("匹配结论")
    expect(
        wide_admin_page.get_by_test_id("match-revoke-confirm-body")
    ).to_contain_text("误判")
    expect(revoke_confirm).not_to_contain_text("撤销改判")
    # 取消（不撤）
    revoke_confirm.locator(".ant-btn").filter(has_text="取消").click()
    expect(wide_admin_page.locator(".ant-modal-confirm")).to_be_hidden(timeout=30_000)

    revert_btn.click()
    revert_confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(revert_confirm).to_be_visible(timeout=30_000)
    expect(revert_confirm).to_contain_text("撤销对")
    expect(revert_confirm).to_contain_text("改判")
    revert_body = wide_admin_page.get_by_test_id(
        "match-override-revert-confirm-body"
    )
    expect(revert_body).to_be_visible()
    expect(revert_body).to_contain_text("恢复为改判前的目标")
    expect(revert_body).to_contain_text("已固化的标签")
    expect(revert_body).to_contain_text("不受影响")
    expect(revert_body).not_to_contain_text("误判")
    wide_admin_page.wait_for_timeout(500)
    shot(wide_admin_page, "revert-confirm", full_page=False)
    print("[断言] 二次确认文案：【撤销】= 误判 / 匹配结论；【撤销改判】= 恢复原目标 / 不改标签")

    # ---- ④ 确认撤销改判 → 恢复原目标 + 恢复原勾选态（D11）----
    revert_confirm.locator(".ant-btn").filter(has_text="撤销改判").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已撤销改判", timeout=60_000
    )
    # 等确认框关干净再截图（否则截图里会留着关闭动画中的弹窗）
    expect(wide_admin_page.locator(".ant-modal-confirm")).to_be_hidden(timeout=30_000)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-overridden-{row_hint}")
    ).to_have_count(0, timeout=60_000)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-override-revert-{row_hint}")
    ).to_have_count(0)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-target-{row_hint}")
    ).to_contain_text("登录失败次数限制")
    # **D11：恢复改判前原勾选态（未勾选）**
    expect(_row_of(wide_admin_page, row_hint).get_by_role("checkbox")).not_to_be_checked()
    expect(apply_btn).to_contain_text("应用变更 (0)")
    expect(apply_btn).to_be_disabled()
    shot(wide_admin_page, "revert-success")
    print("[断言] 撤销改判成功：目标还原 + 撤销改判按钮消失 + 勾选态回到未勾选")

    # ---- ⑤ API 回查 ----
    fresh = _row_from_api(api, ctx, row_hint)
    assert fresh["matched_target_type"] == "function", fresh
    assert int(fresh["matched_target_id"]) == fn_b_id, fresh
    assert fresh["overridden"] is False, fresh
    assert fresh["guard_handled"] is False, fresh
    assert fresh["guard_note"] == "constraint_keyword_hint", (
        f"撤销改判不得清原码留痕，实际 {fresh['guard_note']!r}"
    )
    print("[断言] API 回查：matched_target 还原 + overridden/guard_handled 复原 + 原码仍在")

    # ---- ⑥ 【撤销】既有行为回归：仍走「标签失效 + 行归档退出主表」----
    wide_admin_page.get_by_test_id(f"match-entity-revoke-{row_login}").click()
    revoke_confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(revoke_confirm).to_be_visible(timeout=30_000)
    revoke_confirm.locator(".ant-btn").filter(has_text="撤销").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已撤销 1 条", timeout=60_000
    )
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-name-{row_login}")
    ).to_have_count(0, timeout=60_000)
    # 另一行不受影响
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-name-{row_hint}")
    ).to_be_visible()
    print("[断言] 【撤销】既有行为回归：确认后行退出主表（标签失效 + 归档）")


# ---------------------------------------------------------------- 用例 3


@pytest.mark.task("T292")
def test_ac_497_aggregate_view_no_override_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """累加视图只读：提示条可见、无改判 / 撤销改判 / 撤销按钮（行仍可见，防空表假绿）。"""
    ctx = _prepare(api, make_user)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # 批次视图下【改判】在
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-override-{ctx['row_ids'][0]}")
    ).to_be_visible()

    wide_admin_page.get_by_test_id("match-view-switch").get_by_text("累加视图").click()
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # **先断言累加视图真的有行**——否则「没有改判按钮」在空表时也会通过（假绿）
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(3, timeout=60_000)

    tip = wide_admin_page.get_by_test_id("match-aggregate-override-tip")
    expect(tip).to_be_visible()
    expect(tip).to_contain_text("改判只在批次视图可用")
    # 累加视图下无【改判】/【撤销改判】/【撤销】
    expect(
        wide_admin_page.locator("[data-testid^='match-entity-override-']")
    ).to_have_count(0)
    expect(
        wide_admin_page.locator("[data-testid^='match-entity-revoke-']")
    ).to_have_count(0)
    shot(wide_admin_page, "aggregate-readonly")
    print("[断言] 累加视图：提示条可见 + 无改判/撤销改判/撤销按钮 + 行仍可见")
