"""详情抽屉四段 + 异步进度轮询前台核对（15 期 T240 · AC-396 / AC-397）。

覆盖四件事：

1. **AC-396**：判定理由单行省略（`scrollWidth > clientWidth`、行高 ≤ 40px），
   **点击**文字打开详情抽屉，**不出现** Popover 悬浮层；抽屉打开后行高仍 ≤ 40px（R11）；
2. **AC-397**：抽屉四段逐个可见——判定摘要（模型 `reasons` 原文 + 护栏留痕）/
   证据（diff hunks）/ 上下文 / 传导链路（可读章节名链，断链降级 `章节 #id`）；
3. **降级场景**：`diff_excerpt.degraded=true` 时②段显示降级提示，**不是空白**；
4. **进度轮询**：进度条可见；进度接口 404 后**停止轮询**、显示「进度不可用」，
   且**后台匹配仍跑完**（以 `scope-tree.stats.entity_count > 0` 为证）。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 「变更 / 受影响」结果行按真实表结构补写（`MockProvider` 默认只判新增，
  主表只收 changed / affected，不补写就点不到判定理由）。
- 造完在用例内**登记项目 id / 分析 id**（输出到日志），告知「这几条是我造的」。
"""

import json
import re
import time

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.helpers import wait_drawer_settled
from tests.e2e.test_incremental_ui import (
    _approve_snapshot,
    _create_function,
    _create_module,
    _headers,
)

pytestmark = pytest.mark.e2e

# 主表 8 列 + 详情抽屉 920px，默认 1280 视口下截图会裁到列与抽屉边缘。
VIEWPORT = {"width": 1680, "height": 950}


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

# 阈值按 spec §3.7：正文超 2000 字才降级；这里只造假数据，不跑 diff 算法。
DIFF_AVAILABLE = {
    "diff_source": "available",
    "unavailable_reason": None,
    "hunks": [
        {
            "kind": "context",
            "lines": ["用户输入账号与密码完成登录。"],
            "old_start": 1,
            "new_start": 1,
            "old_count": 1,
            "new_count": 1,
        },
        {
            "kind": "removed",
            "lines": ["连续 3 次输入错误密码后账号被锁定。"],
            "old_start": 2,
            "new_start": 2,
            "old_count": 1,
            "new_count": 0,
        },
        {
            "kind": "added",
            "lines": ["连续 5 次输入错误密码后账号被锁定，锁定 30 分钟。"],
            "old_start": 2,
            "new_start": 2,
            "old_count": 0,
            "new_count": 1,
        },
    ],
    "segments": [],
    "degraded": False,
    "degraded_reason": None,
    "old_line_count": 6,
    "new_line_count": 6,
    "added_count": 1,
    "removed_count": 1,
    "summary": "连续 3 次 → 连续 5 次（锁定 30 分钟）",
}

DIFF_DEGRADED = {
    "diff_source": "available",
    "unavailable_reason": None,
    "hunks": [],
    "segments": [
        {
            "kind": "changed",
            "old_segment": "连续 3 次输入错误密码后账号被锁定。",
            "new_segment": "连续 5 次输入错误密码后账号被锁定，锁定 30 分钟。",
            "old_index": 0,
            "new_index": 0,
        }
    ],
    "degraded": True,
    "degraded_reason": "text_too_long",
    "old_line_count": 120,
    "new_line_count": 132,
    "added_count": 1,
    "removed_count": 1,
    "summary": "[降级] 文本超长，按段落比对：新增/变更 1 段，删除 1 段",
}

DIFF_UNAVAILABLE = {
    "diff_source": "unavailable",
    "unavailable_reason": "no_source_version",
    "hunks": [],
    "segments": [],
    "degraded": False,
    "degraded_reason": None,
    "old_line_count": 0,
    "new_line_count": 0,
    "added_count": 0,
    "removed_count": 0,
    "summary": "",
}


def _upload_and_activate(api, project_id: int) -> dict:
    """上传需求文档并确认生效（生效版本才能参与分析）。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": "会员中心需求.md",
                "mimeType": "text/markdown",
                "buffer": DOC_MD.encode("utf-8"),
            }
        },
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    payload = response.json()
    activate = api.ctx.post(
        f"/api/projects/{project_id}/documents/{payload['document']['id']}"
        f"/versions/{payload['version']['id']}/activate",
        headers=_headers(api),
    )
    assert activate.status in (200, 201), activate.text()
    return payload


def _chapters(api, project_id: int, uploaded: dict) -> list[dict]:
    """取章节（扁平化，顺序与文档一致）。"""
    response = api.ctx.get(
        f"/api/projects/{project_id}/documents/{uploaded['document']['id']}"
        f"/versions/{uploaded['version']['id']}/chapters",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    flat: list[dict] = []

    def walk(nodes: list[dict]) -> None:
        for node in nodes:
            flat.append(node)
            walk(node.get("children", []))

    walk(response.json())
    return flat


def _create_match_analysis(
    api, project_id: int, revision_id: int, chapter_ids: list[int]
) -> int:
    response = api.ctx.post(
        f"/api/projects/{project_id}/incremental/match-analyses",
        data={"baseline_revision_id": revision_id, "chapter_ids": chapter_ids},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return int(response.json()["analysis_id"])


def _seed_match_rows(analysis_id: int, rows: list[dict]) -> list[int]:
    """按真实表结构补写匹配结果（只造数，展示仍由读接口返回）。"""
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    inserted: list[int] = []
    try:
        for row in rows:
            result = session.execute(
                text(
                    "INSERT INTO incremental_match_results (analysis_id, root_chapter_id,"
                    " entity_type, entity_name, matched_target_type, matched_target_id,"
                    " category, impact_level, confidence, reasons, diff_excerpt,"
                    " graph_path, guard_note, status, created_at)"
                    " VALUES (:analysis_id, :root_chapter_id, :entity_type, :entity_name,"
                    " :matched_target_type, :matched_target_id, :category, :impact_level,"
                    " :confidence, :reasons, :diff_excerpt, :graph_path, :guard_note,"
                    " 'active', NOW(3))"
                ),
                {
                    "analysis_id": analysis_id,
                    "root_chapter_id": row["root_chapter_id"],
                    "entity_type": row.get("entity_type", "function"),
                    "entity_name": row["entity_name"],
                    "matched_target_type": row.get("matched_target_type"),
                    "matched_target_id": row.get("matched_target_id"),
                    "category": row["category"],
                    "impact_level": row.get("impact_level", "low"),
                    "confidence": row.get("confidence", 0.9),
                    "reasons": json.dumps(
                        row.get("reasons", ["同一功能的不同表述"]), ensure_ascii=False
                    ),
                    "diff_excerpt": (
                        json.dumps(row["diff_excerpt"], ensure_ascii=False)
                        if row.get("diff_excerpt")
                        else None
                    ),
                    "graph_path": (
                        json.dumps(row["graph_path"])
                        if row.get("graph_path")
                        else None
                    ),
                    "guard_note": row.get("guard_note"),
                },
            )
            inserted.append(int(result.lastrowid))
        session.commit()
    finally:
        session.close()
    return inserted


def _open_match_panel(page: Page, project_name: str) -> None:
    """项目详情 → 精准比对 Tab。"""
    page.get_by_role("row").filter(has_text=project_name).get_by_role(
        "button", name="详情"
    ).click()
    page.get_by_role("tab", name="精准比对").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible()


def _prepare_project(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录的项目，返回定位所需的一切。"""
    project = api.create_project(_name("match-trace"))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"])
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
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
        "chapters": chapters,
        "by_title": by_title,
        "analysis_id": analysis_id,
    }


def _seed_three_rows(ctx: dict) -> list[int]:
    """补 3 行：可用 hunks / 降级 / 定位不到（覆盖②段的三种形态）。"""
    by_title = ctx["by_title"]
    function_id = int(ctx["function"]["id"])
    chapter_main = by_title.get("2 登录模块") or int(ctx["chapters"][3]["id"])
    chapter_login = by_title.get("2.1 账号密码登录") or int(ctx["chapters"][3]["id"])
    chapter_limit = by_title.get("2.2 登录失败次数限制") or int(ctx["chapters"][4]["id"])
    chapter_pay = by_title.get("3 支付模块") or int(ctx["chapters"][-1]["id"])
    return _seed_match_rows(
        ctx["analysis_id"],
        [
            {
                "root_chapter_id": chapter_login,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": function_id,
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": [
                    "与基线功能「账号密码登录」指向同一个业务能力，仅登录提示文案有微调。",
                    "密码错误次数的阈值由 3 次调整为 5 次，账号锁定策略随之变化，需要在开发前与产品确认锁定提示的展示位置与文案口径。",
                ],
                "diff_excerpt": DIFF_AVAILABLE,
                "graph_path": [chapter_login, chapter_main],
            },
            {
                "root_chapter_id": chapter_limit,
                "entity_name": "登录失败次数限制",
                "matched_target_type": "function",
                "matched_target_id": function_id,
                "category": "changed",
                "impact_level": "medium",
                "confidence": 0.81,
                "reasons": [
                    "阈值调整属规则变更：失败次数上限由 3 次改为 5 次，账号锁定策略随之变化。",
                ],
                "guard_note": "forced_modify_by_constraint_keyword",
                "diff_excerpt": DIFF_DEGRADED,
                # 第二个 id 故意不存在：验证断链降级 `章节 #id`
                "graph_path": [chapter_limit, 999999],
            },
            {
                "root_chapter_id": chapter_pay,
                "entity_name": "支付回调处理",
                "category": "affected",
                "impact_level": "low",
                "confidence": 0.55,
                "reasons": [
                    "该模块引用了登录模块，登录链路变更会传导到支付回调的会话校验。",
                    "上游扩散命中，未直接改动。",
                ],
                "diff_excerpt": DIFF_UNAVAILABLE,
                "graph_path": None,
            },
        ],
    )


def summary_anchor(page: Page):
    """抽屉①段的锚点：它完整落在视口内 = 滑入动画结束（截图不会被裁半截）。"""
    return page.get_by_test_id("match-trace-section-summary")


def _close_drawer(page: Page) -> None:
    drawer = page.get_by_test_id("match-trace-drawer")
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden(timeout=10_000)


@pytest.mark.task("T240")
def test_ac_396_reason_cell_click_opens_drawer_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-396：理由单行省略 + 点击打开抽屉 + 无 Popover + 行高 ≤ 40px（R11）。"""
    ctx = _prepare_project(api, make_user)
    row_ids = _seed_three_rows(ctx)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(timeout=60_000)

    reason = wide_admin_page.get_by_test_id(f"match-entity-reason-{row_ids[0]}")
    expect(reason).to_be_visible()

    metrics = reason.evaluate(
        "el => ({scroll: el.scrollWidth, client: el.clientWidth, "
        "height: el.getBoundingClientRect().height})"
    )
    assert metrics["scroll"] > metrics["client"], (
        f"判定理由必须单行截断（scrollWidth > clientWidth），实测 {metrics}"
    )
    assert metrics["height"] <= 40, f"理由单元格高度必须 ≤ 40px，实测 {metrics}"

    row_locator = wide_admin_page.locator("tbody tr").filter(has=reason).first
    row_height = row_locator.evaluate("el => el.getBoundingClientRect().height")
    assert row_height <= 40, f"主表行高必须 ≤ 40px（R11），实测 {row_height}"
    print(f"[断言] 判定理由 {metrics} · 主表行高 {row_height}px（R11 ≤ 40）")
    shot(wide_admin_page, "ac-396-before-open")

    reason.click()
    drawer = wide_admin_page.get_by_test_id("match-trace-drawer")
    expect(drawer).to_be_visible(timeout=10_000)
    # **Popover 悬浮层零可见**（点击不是悬浮预览；Tooltip 是 .ant-tooltip，不是 .ant-popover）
    expect(wide_admin_page.locator(".ant-popover:visible")).to_have_count(0)
    # 抽屉打开后行高仍必须 ≤ 40px（R11）
    opened_height = row_locator.evaluate("el => el.getBoundingClientRect().height")
    assert opened_height <= 40, f"抽屉打开后主表行高必须 ≤ 40px（R11），实测 {opened_height}"
    print(f"[断言] 抽屉打开后主表行高 {opened_height}px · Popover 可见数 0")
    # 等滑入动画结束再截图（否则会拍到抽屉被裁掉一半）
    wait_drawer_settled(wide_admin_page, summary_anchor(wide_admin_page))
    shot(wide_admin_page, "ac-396-drawer-open", full_page=False)

    # 关闭后重新打开一次，确认抽屉可反复使用（不是只能开一次）
    _close_drawer(wide_admin_page)
    reason.click()
    expect(drawer).to_be_visible(timeout=10_000)
    _close_drawer(wide_admin_page)


@pytest.mark.task("T240")
def test_ac_397_drawer_four_sections_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-397：四段逐个可见 + 降级提示 + 断链降级 + 定位不到提示。"""
    ctx = _prepare_project(api, make_user)
    row_ids = _seed_three_rows(ctx)
    by_title = ctx["by_title"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(timeout=60_000)

    # ---- 第一行：四段齐 + 理由原文 + 可读链路 ----
    wide_admin_page.get_by_test_id(f"match-entity-reason-{row_ids[0]}").click()
    drawer = wide_admin_page.get_by_test_id("match-trace-drawer")
    expect(drawer).to_be_visible(timeout=10_000)
    for section in ("summary", "evidence", "context", "path"):
        expect(
            wide_admin_page.get_by_test_id(f"match-trace-section-{section}")
        ).to_be_visible()
    print("[断言] 抽屉四段逐个可见：summary / evidence / context / path")

    summary = wide_admin_page.get_by_test_id("match-trace-section-summary")
    expect(summary).to_contain_text("密码错误次数的阈值由 3 次调整为 5 次")
    expect(summary).to_contain_text("无护栏改判 / 剔除留痕")
    expect(wide_admin_page.get_by_test_id("match-trace-hunk-0")).to_be_visible()

    # ④ 段：可读章节名链（不是裸 id）
    hop0 = wide_admin_page.get_by_test_id("match-trace-hop-0")
    hop1 = wide_admin_page.get_by_test_id("match-trace-hop-1")
    expect(hop0).to_contain_text("2.1 账号密码登录")
    expect(hop1).to_contain_text("2 登录模块")
    expect(hop1).not_to_contain_text("章节 #")
    wait_drawer_settled(wide_admin_page, summary_anchor(wide_admin_page))
    shot(wide_admin_page, "ac-397-four-sections", full_page=False)
    _close_drawer(wide_admin_page)

    # ---- 第二行：降级提示（不是空白）+ 护栏留痕 + 断链降级 ----
    wide_admin_page.get_by_test_id(f"match-entity-reason-{row_ids[1]}").click()
    expect(drawer).to_be_visible(timeout=10_000)

    degraded = wide_admin_page.get_by_test_id("match-trace-evidence-degraded")
    expect(degraded).to_be_visible()
    expect(degraded).to_contain_text("已降级为段落比对")
    expect(wide_admin_page.get_by_test_id("match-trace-segment-0")).to_be_visible()

    guard = wide_admin_page.get_by_test_id("match-trace-guard-forced_modify_by_constraint_keyword")
    expect(guard).to_be_visible()
    expect(guard).to_contain_text("参数 / 阈值类实体强制改判为「变更」")

    # 断链：查不到标题 → 降级 `章节 #999999`，裸 id 仍在 title 上
    hop_missing = wide_admin_page.get_by_test_id("match-trace-hop-1")
    expect(hop_missing).to_contain_text("章节 #999999")
    assert hop_missing.get_attribute("title") == "章节 #999999"
    wait_drawer_settled(wide_admin_page, summary_anchor(wide_admin_page))
    shot(wide_admin_page, "ac-397-degraded-and-broken-path", full_page=False)
    _close_drawer(wide_admin_page)

    # ---- 第三行：定位不到基线侧正文 → ②段显示原因（不是空白）+ 无扩散链路 ----
    wide_admin_page.get_by_test_id(f"match-entity-reason-{row_ids[2]}").click()
    expect(drawer).to_be_visible(timeout=10_000)
    expect(wide_admin_page.get_by_test_id("match-trace-evidence-unavailable")).to_contain_text(
        "没有来源版本"
    )
    expect(wide_admin_page.get_by_test_id("match-trace-section-path")).to_contain_text(
        "没有经过图扩散"
    )
    expect(wide_admin_page.get_by_test_id("match-trace-section-context")).to_contain_text(
        "3 支付模块"
    )
    wait_drawer_settled(wide_admin_page, summary_anchor(wide_admin_page))
    shot(wide_admin_page, "ac-397-unavailable-evidence", full_page=False)

    # 词汇红线：抽屉内零「评审回写 / 评审通过」（R13）
    body_text = wide_admin_page.locator("body").inner_text()
    for forbidden in ("评审回写", "评审通过"):
        assert forbidden not in body_text, f"页面出现禁用词汇：{forbidden}"


@pytest.mark.task("T240")
def test_progress_poll_404_stops_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """进度条可见；进度接口 404 后停轮询、显示「进度不可用」，后台匹配仍跑完。

    **为什么要先返回一次 running**：MockProvider 是零延迟的，
    真进度可能在第一次轮询前就终态，进度条一闪而过没法断言。
    第一次 `200 running` 让进度条留在页面上，第二次起 `404` 验证停止逻辑。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    # 等历史分析载入完（统计条出现 = 分析根已回填，开始分析按钮可用）
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    calls: list[int] = []

    def handler(route) -> None:
        calls.append(1)
        if len(calls) == 1:
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    {
                        "task_id": "t240-progress",
                        "task_type": "incremental_match",
                        "status": "running",
                        "total": 6,
                        "completed": 1,
                        "current_chapter_title": "2.1 账号密码登录",
                        "logs": [],
                        "error_code": None,
                        "error_message": None,
                        "started_at": None,
                        "finished_at": None,
                    }
                ),
            )
            return
        route.fulfill(
            status=404,
            content_type="application/json",
            body=json.dumps({"detail": "进度任务不存在"}),
        )

    wide_admin_page.route(re.compile(r".*/scope-progress.*"), handler)
    try:
        wide_admin_page.get_by_test_id("match-create-btn").click()

        progress = wide_admin_page.get_by_test_id("match-progress")
        expect(progress).to_be_visible(timeout=30_000)
        expect(progress).to_contain_text("已完成 1/6 个实体")
        expect(progress).to_contain_text("2.1 账号密码登录")
        shot(wide_admin_page, "progress-running")

        unavailable = wide_admin_page.get_by_test_id("match-progress-unavailable")
        expect(unavailable).to_be_visible(timeout=30_000)
        expect(wide_admin_page.get_by_test_id("match-progress")).to_be_visible()
        shot(wide_admin_page, "progress-404-unavailable")

        # **停止轮询**：等待足够两个轮询周期后，请求数不再增长
        settled = len(calls)
        wide_admin_page.wait_for_timeout(2500)
        assert len(calls) == settled, (
            f"404 后必须停止轮询，请求数仍在增长：{settled} → {len(calls)}"
        )
        print(f"[断言] 404 后停止轮询：2.5s 内请求数恒为 {settled}")
    finally:
        wide_admin_page.unroute(re.compile(r".*/scope-progress.*"))

    # **后台匹配仍跑完**：新分析记录的 scope-tree 统计里实体数 > 0
    analyses = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses", headers=_headers(api)
    ).json()["items"]
    latest_id = int(analyses[0]["id"])
    deadline = time.time() + 180
    entity_count = 0
    while time.time() < deadline:
        stats = api.ctx.get(
            f"/api/projects/{project_id}/incremental/analyses/{latest_id}/scope-tree",
            headers=_headers(api),
        ).json()["stats"]
        entity_count = int(stats["entity_count"])
        if entity_count > 0:
            break
        time.sleep(2)
    assert entity_count > 0, "进度 404 不应中断后台匹配：统计里实体数必须 > 0"
    print(
        f"[断言] 进度 404 后后台匹配仍跑完：分析 id={latest_id} 实体数={entity_count}"
    )
    shot(wide_admin_page, "progress-background-done")
