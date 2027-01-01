"""17-10 全界面可读性自查 e2e 断言（AC-500 · 17 期 T294）。

覆盖 **17 期涉及的界面**（增量分析主表 / 详情抽屉 / 改判弹窗 / 丢弃面板 /
基线树 + 详情面板），断言可见文本里**不出现**：

- 大写枚举 / 下划线机器码（正则 `[A-Z][A-Z0-9]*_[A-Z0-9_]+`，如 `MATCH_*`、
  `CONSTRAINT_KEYWORD_HINT`、`FEATURE_POINT`）；
- 已知原码字面量（`constraint_keyword_hint`）；
- 裸 ID（`#123`）。

> **范围说明**：存量登记项（见 `PROGRESS.md` 17-10 整改清单，如各抽屉标题的
> `#id` 兜底、详情页顶栏 `项目 #id` 的 URL 直开兜底）**不在本断言范围**——
> 按用户 2026-12-26 拍板只登记不顺手修。
>
> **18 期 T296 · AC-507**：详情抽屉③段候选清单展开后已改为中文可读名
> （`功能 · 名称` / `功能点 · 名称`，未知类型本地兜底 `其他 · 未知实体`），
> 本用例追加展开折叠区断言：可见文本无裸 ID、无英文枚举。
"""

import json
import re

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.helpers import baseline_node, unique_name as _name
from tests.e2e.support import (
    mark_analysis_succeeded,
    seed_match_candidates,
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

VIEWPORT = {"width": 1680, "height": 950}

# 大写枚举 / 下划线机器码（`MATCH_XXX` / `FEATURE_POINT` / `GUEST_NOT_ALLOWED`…）
MACHINE_CODE_RE = re.compile(r"[A-Z][A-Z0-9]*_[A-Z0-9_]+")
RAW_ID_RE = re.compile(r"#\d+")

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。

### 2.2 登录失败次数限制

连续 5 次输入错误密码后账号被锁定。
"""


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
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


def _prepare_match(api, make_user) -> dict:
    """造一个带基线 / 文档 / 分析 / 2 条结果行 + 丢弃明细的项目。"""
    project = api.create_project(_name("readability-match"))
    module = _create_module(api, project["id"], "登录模块")
    fn_a = _create_function(api, project["id"], module["id"], "账号密码登录")
    fn_b = _create_function(api, project["id"], module["id"], "登录失败次数限制")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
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
        ],
    )
    _seed_stats(
        analysis_id,
        {
            "match_discarded": [
                {
                    "code": "MATCH_NO_REASON",
                    "entity_type": "function",
                    "entity_name": "未匹配实体",
                    "target_type": "function",
                    "target_id": int(fn_a["id"]),
                    "reason": "模型未给出判定理由",
                }
            ],
            "match_discarded_count": 1,
            "match_discarded_truncated": False,
            "match_filtered": [
                {
                    "code": "MATCH_CANDIDATE_OPS_SIDE",
                    "entity_type": "function",
                    "entity_name": "未匹配实体",
                    "target_type": "function",
                    "target_id": int(fn_a["id"]),
                    "reason": "同名不同域：候选命中运维侧词，与业务侧需求无关",
                }
            ],
            "match_filtered_count": 1,
            "match_filtered_truncated": False,
        },
    )
    feature_point_id = int(fn_a["id"]) + 5000
    unknown_type = "external_target"
    unknown_id = 424242
    seed_match_candidates(
        analysis_id,
        [
            {
                "target_type": "function",
                "target_id": int(fn_a["id"]),
                "name": "账号密码登录",
                "description": "用户输入账号与密码完成登录",
                "function_name": "登录",
                "module_name": "登录模块",
                "source_chapter": "2.1 账号密码登录",
            },
            {
                "target_type": "feature_point",
                "target_id": feature_point_id,
                "name": "记住密码",
                "description": "勾选后保持登录状态",
                "function_name": "账号密码登录",
                "module_name": "登录模块",
                "source_chapter": "2.1 账号密码登录",
            },
            {
                "target_type": unknown_type,
                "target_id": unknown_id,
                "name": "外部实体",
                "description": "未知类型兜底验证",
            },
        ],
    )
    mark_analysis_succeeded(analysis_id)
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）· 分析 id={analysis_id}"
        f" · 结果行 id={row_ids} · 候选 3 条"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "fn_a": fn_a,
        "fn_b": fn_b,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
        "feature_point_id": feature_point_id,
        "unknown_type": unknown_type,
        "unknown_id": unknown_id,
    }


def _assert_clean_text(page: Page, locator, label: str) -> None:
    """断言元素可见文本不出现机器码 / 裸 ID（AC-500）。"""
    text = locator.inner_text()
    machine = MACHINE_CODE_RE.findall(text)
    raw_ids = RAW_ID_RE.findall(text)
    assert not machine, f"{label} 出现大写枚举/下划线机器码：{machine[:5]}"
    assert not raw_ids, f"{label} 出现裸 ID：{raw_ids[:5]}"
    assert "constraint_keyword_hint" not in text, f"{label} 出现护栏原码"
    print(f"[断言] {label}：无机器码 / 无原码 / 无裸 ID（文本长 {len(text)}）")


@pytest.mark.task("T294")
def test_ac_500_match_surfaces_no_machine_code_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-500：增量分析 4 个界面（主表 / 抽屉 / 改判弹窗 / 丢弃面板）无机器码、无裸 ID。"""
    ctx = _prepare_match(api, make_user)
    row_login, row_hint = ctx["row_ids"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    panel = wide_admin_page.get_by_test_id("match-panel")
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(2, timeout=60_000)
    _assert_clean_text(wide_admin_page, panel, "增量分析主面板")

    # ---- Tooltip（护栏 Tag）不露原码 ----
    hint_row = wide_admin_page.locator("tbody tr").filter(
        has=wide_admin_page.get_by_test_id(f"match-entity-name-{row_hint}")
    ).first
    hint_row.locator(".ant-tag").filter(has_text="建议人工确认").first.hover()
    tooltip = wide_admin_page.locator(".ant-tooltip:visible")
    expect(tooltip).to_contain_text("约束词提示", timeout=30_000)
    tip_text = tooltip.inner_text()
    assert not MACHINE_CODE_RE.findall(tip_text), f"Tooltip 出现机器码：{tip_text}"
    wide_admin_page.mouse.move(5, 5)
    expect(wide_admin_page.locator(".ant-tooltip:visible")).to_have_count(0)
    shot(wide_admin_page, "ac-500-match-panel")

    # ---- 详情抽屉 ----
    wide_admin_page.get_by_test_id(f"match-entity-detail-{row_login}").click()
    drawer = wide_admin_page.get_by_test_id("match-trace-drawer")
    expect(drawer).to_be_visible(timeout=30_000)
    wide_admin_page.wait_for_timeout(300)
    _assert_clean_text(wide_admin_page, drawer, "详情抽屉")
    shot(wide_admin_page, "ac-500-detail-drawer", full_page=False)

    # ---- 展开③段候选清单（18 期 T296 · AC-507）----
    toggle = wide_admin_page.get_by_test_id("match-trace-candidates-toggle")
    expect(toggle).to_contain_text("模型这一轮看到的候选清单（3 条）")
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidates-list")
    ).to_have_count(0)
    toggle.click()
    candidates_list = wide_admin_page.get_by_test_id("match-trace-candidates-list")
    expect(candidates_list).to_be_visible(timeout=30_000)
    expect(wide_admin_page.get_by_test_id("match-trace-candidate-count")).to_contain_text(
        "共 3 条"
    )

    fn_a_id = int(ctx["fn_a"]["id"])
    hit_row = wide_admin_page.get_by_test_id(
        f"match-trace-candidate-function-{fn_a_id}"
    )
    expect(hit_row).to_contain_text("功能 · 账号密码登录")
    expect(hit_row).to_contain_text("命中")
    fp_row = wide_admin_page.get_by_test_id(
        f"match-trace-candidate-feature_point-{ctx['feature_point_id']}"
    )
    expect(fp_row).to_contain_text("功能点 · 记住密码")
    unknown_row = wide_admin_page.get_by_test_id(
        f"match-trace-candidate-{ctx['unknown_type']}-{ctx['unknown_id']}"
    )
    expect(unknown_row).to_contain_text("其他 · 未知实体")
    # 命中高亮保留（且仍只有一条命中）
    expect(wide_admin_page.get_by_test_id("match-trace-candidate-hit")).to_have_count(1)

    # 可见文本全文断言：无裸 ID、无英文枚举（含未知类型原值也不上屏）
    _assert_clean_text(wide_admin_page, candidates_list, "详情抽屉候选清单")
    candidate_text = candidates_list.inner_text()
    for enum_token in ("function", "feature_point", ctx["unknown_type"]):
        assert enum_token not in candidate_text, (
            f"候选清单出现英文枚举 {enum_token!r}：{candidate_text}"
        )
    print(
        "[断言] AC-507：候选清单展开 → 功能 · 账号密码登录 / 功能点 · 记住密码 / "
        "其他 · 未知实体 · 无英文枚举 / 无裸 ID · 命中高亮保留"
    )
    shot(wide_admin_page, "ac-507-candidates-expanded", full_page=False)

    wide_admin_page.keyboard.press("Escape")
    expect(drawer).to_be_hidden(timeout=10_000)

    # ---- 改判弹窗 ----
    wide_admin_page.get_by_test_id(f"match-entity-override-{row_hint}").click()
    modal_body = wide_admin_page.get_by_test_id("match-override-modal-body")
    expect(modal_body).to_be_visible(timeout=30_000)
    _assert_clean_text(wide_admin_page, modal_body, "改判弹窗")
    # 等 antd Modal zoom 入场动画结束再截图（否则截到的是 opacity 0 的画面）
    wide_admin_page.wait_for_timeout(400)
    shot(wide_admin_page, "ac-500-override-modal", full_page=False)
    wide_admin_page.locator(".ant-modal").get_by_role(
        "button", name="取消"
    ).click()
    expect(modal_body).to_be_hidden(timeout=10_000)

    # ---- 丢弃面板（Tab ③）----
    wide_admin_page.get_by_test_id("match-tab-discarded").click()
    discard_panel = wide_admin_page.get_by_test_id("match-discarded-panel")
    expect(discard_panel).to_be_visible(timeout=30_000)
    expect(wide_admin_page.get_by_test_id("match-discarded-summary")).to_contain_text(
        "本轮丢弃 1 条"
    )
    _assert_clean_text(wide_admin_page, discard_panel, "丢弃面板")
    # 丢弃码 Tooltip 中文、不含原码（17-9 回归）
    code_tag = wide_admin_page.get_by_test_id("match-discarded-code-0")
    code_tag.hover()
    tip = wide_admin_page.locator(".ant-tooltip:visible")
    expect(tip).to_contain_text("没有给出判定理由", timeout=30_000)
    assert not MACHINE_CODE_RE.findall(tip.inner_text()), tip.inner_text()
    wide_admin_page.mouse.move(5, 5)
    shot(wide_admin_page, "ac-500-discarded-panel")
    print("[断言] AC-500（增量侧）：主表 / 抽屉 / 改判弹窗 / 丢弃面板 可见文本洁净")


@pytest.mark.task("T294")
def test_ac_500_baseline_detail_no_machine_code_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-500：基线树 + 详情面板（17-14 改动面）无机器码 / 裸 ID；无 revision 显示「待分配」。"""
    project = api.create_project(_name("readability-baseline"))
    module = _create_module(api, project["id"], "账号模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")

    wide_admin_page.goto(f"/projects/{project['id']}")
    wide_admin_page.get_by_role("tab", name="基线管理").click()
    expect(wide_admin_page.get_by_test_id("baseline-keyword")).to_be_visible(
        timeout=60_000
    )
    node = baseline_node(wide_admin_page, "function", function["id"])
    expect(node).to_be_visible(timeout=60_000)
    node.click()
    panel = wide_admin_page.get_by_test_id("baseline-detail-panel")
    expect(panel).to_be_visible()
    expect(wide_admin_page.get_by_test_id("baseline-detail-title")).to_have_text(
        "账号密码登录"
    )
    # D13：无 approved revision → 「待分配」（不是裸数字/英文）
    expect(
        wide_admin_page.get_by_test_id("baseline-detail-revision-version")
    ).to_contain_text("待分配")
    wide_admin_page.wait_for_timeout(300)
    _assert_clean_text(wide_admin_page, panel, "基线详情面板")
    shot(wide_admin_page, "ac-500-baseline-detail")
    print("[断言] AC-500（基线侧）：详情面板无机器码 / 无裸 ID；基线版本「待分配」")


# ------------------------------------------------ 19 期 T321b（17-10 匹配侧）：未知枚举中文兜底


@pytest.mark.task("T321b")
def test_t321b_unknown_enum_chinese_fallback_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """17-10 匹配侧：未知类别 / 影响等级 / 实体类型 / 批次状态 → 中文兜底，不露原值原码。

    **为什么用路由改写响应**：`incremental_match_results.category` / `impact_level` /
    `entity_type` 与 `incremental_analyses.status` 都有 DB CHECK 约束，无法落库
    「未知枚举」的真实行；这里在真实响应上把枚举值替换成未知原值，
    验证前端 `?? 原值` 的兜底分支显示中文（R19）。
    """
    ctx = _prepare_match(api, make_user)
    unknown_entity = "mystery_entity_kind"
    unknown_category = "mystery_category_kind"
    unknown_level = "mystery_level_kind"
    unknown_batch_status = "mystery_batch_status"
    project_id = int(ctx["project"]["id"])
    analysis_id = int(ctx["analysis_id"])
    headers = _headers(api)

    # 先取真实响应再改写（Playwright `route.fetch()` 在本环境会与 route 生命周期冲突）
    batches_resp = api.ctx.get(
        f"/api/projects/{project_id}/incremental/match-batches",
        headers=headers,
    )
    assert batches_resp.status == 200, batches_resp.text()
    batches_body = batches_resp.json()
    for item in batches_body.get("items") or []:
        item["status"] = unknown_batch_status

    results_resp = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/match-results",
        params={"page_size": 200},
        headers=headers,
    )
    assert results_resp.status == 200, results_resp.text()
    results_body = results_resp.json()
    for item in results_body.get("items") or []:
        item["entity_type"] = unknown_entity
        item["category"] = unknown_category
        item["impact_level"] = unknown_level

    first_row_id = int(ctx["row_ids"][0])
    detail_resp = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}"
        f"/match-results/{first_row_id}",
        headers=headers,
    )
    assert detail_resp.status == 200, detail_resp.text()
    detail_body = detail_resp.json()
    detail_body["entity_type"] = unknown_entity
    detail_body["category"] = unknown_category
    detail_body["impact_level"] = unknown_level

    def _handler(route: Route) -> None:
        path = route.request.url.split("?", 1)[0]
        if path.endswith("/match-batches"):
            body = batches_body
        elif re.search(r"/match-results/\d+$", path):
            body = detail_body
        elif path.endswith("/match-results"):
            body = results_body
        else:
            route.continue_()
            return
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(body, ensure_ascii=False),
        )

    pattern = re.compile(r".*/incremental/(match-batches|analyses/\d+/match-results.*)$")
    wide_admin_page.route(pattern, _handler)
    try:
        wide_admin_page.reload()
        _open_match_panel(wide_admin_page, ctx["project"]["name"])
        panel = wide_admin_page.get_by_test_id("match-panel")
        expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        expect(
            wide_admin_page.locator(
                "[data-testid='match-entity-table'] tbody tr.ant-table-row"
            )
        ).to_have_count(2, timeout=60_000)

        # 主表：未知实体类型 / 类别 / 影响等级都显示中文兜底，不露英文原值
        table_text = wide_admin_page.get_by_test_id("match-entity-table").inner_text()
        for expected_label in ("其他", "未知类别", "未知等级"):
            assert expected_label in table_text, (
                f"主表缺少中文兜底「{expected_label}」：{table_text!r}"
            )
        panel_text = panel.inner_text()
        for raw in (
            unknown_entity,
            unknown_category,
            unknown_level,
            unknown_batch_status,
        ):
            assert raw not in panel_text, f"界面露未知枚举原值 {raw!r}：{panel_text!r}"
        _assert_clean_text(wide_admin_page, panel, "增量分析主面板（未知枚举兜底）")

        # 批次状态：Tag 与批次下拉选项都显示「未知状态」
        status_tag = wide_admin_page.get_by_test_id("match-status")
        expect(status_tag).to_be_visible(timeout=30_000)
        expect(status_tag).to_contain_text("未知状态")
        wide_admin_page.get_by_test_id("match-batch-select").click()
        dropdown = wide_admin_page.locator(".ant-select-dropdown:visible")
        expect(dropdown).to_be_visible(timeout=10_000)
        dropdown_text = dropdown.inner_text()
        assert "未知状态" in dropdown_text, f"批次下拉缺中文兜底：{dropdown_text!r}"
        assert unknown_batch_status not in dropdown_text, dropdown_text
        wide_admin_page.keyboard.press("Escape")
        expect(wide_admin_page.locator(".ant-select-dropdown:visible")).to_have_count(0)

        wide_admin_page.wait_for_timeout(300)
        shot(wide_admin_page, "readability-match-side")

        # 详情抽屉：未知实体类型 / 类别 / 影响等级同样中文兜底
        wide_admin_page.get_by_test_id(f"match-entity-detail-{ctx['row_ids'][0]}").click()
        drawer = wide_admin_page.get_by_test_id("match-trace-drawer")
        expect(drawer).to_be_visible(timeout=30_000)
        summary = wide_admin_page.get_by_test_id("match-trace-section-summary")
        summary_text = summary.inner_text()
        for expected_label in ("其他", "未知类别", "未知等级"):
            assert expected_label in summary_text, (
                f"抽屉①段缺少中文兜底「{expected_label}」：{summary_text!r}"
            )
        for raw in (unknown_entity, unknown_category, unknown_level):
            assert raw not in summary_text, (
                f"抽屉①段露未知枚举原值 {raw!r}：{summary_text!r}"
            )
        _assert_clean_text(wide_admin_page, drawer, "详情抽屉（未知枚举兜底）")
        print(
            "[断言] T321b 未知枚举兜底：主表/抽屉 实体类型→其他、类别→未知类别、"
            "影响等级→未知等级；批次 Tag 与下拉→未知状态；无英文原值 / 无机器码"
        )
    finally:
        wide_admin_page.unroute(pattern)
