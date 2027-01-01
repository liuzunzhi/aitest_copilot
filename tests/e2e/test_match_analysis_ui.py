"""详情抽屉四段 + 异步进度轮询前台核对（15 期 T240 · AC-396 / AC-397）。

覆盖四件事：

1. **AC-396**：判定理由单行省略（`scrollWidth > clientWidth`、行高 ≤ 40px），
   **点击**文字打开详情抽屉，**不出现** Popover 悬浮层；抽屉打开后行高仍 ≤ 40px（R11）；
2. **AC-397**：抽屉四段逐个可见——判定摘要（模型 `reasons` 原文 + 护栏留痕）/
   证据（diff hunks）/ 上下文 / 传导链路（可读章节名链，断链降级 `—`，不露裸 id）；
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
from tests.e2e.support import admin_user_id as _admin_user_id
from tests.e2e.support import function_source_method
from tests.e2e.support import mark_analysis_succeeded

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


def _seed_new_drafts(ctx: dict, rows: list[dict]) -> list[int]:
    """补写待处理草稿（Tab ② 的数据源），带回溯源章节。

    `MockProvider` 默认判新增，但这些用例不跑 `scope-run`（避免依赖模型）；
    直接按真实表结构写 e2e 库，采纳仍走真实接口。
    """
    from sqlalchemy import text

    from tests.e2e.support import _session

    uploaded = ctx["uploaded"]
    document_id = int(uploaded["document"]["id"])
    version_id = int(uploaded["version"]["id"])
    session = _session()
    inserted: list[int] = []
    try:
        for row in rows:
            chapter_id = row.get("source_chapter_id")
            chapter_title = None
            if chapter_id is not None:
                found = session.execute(
                    text("SELECT title FROM document_chapters WHERE id = :id"),
                    {"id": chapter_id},
                ).first()
                chapter_title = found[0] if found else None
            result = session.execute(
                text(
                    "INSERT INTO baseline_new_drafts (project_id, analysis_id,"
                    " document_id, document_version_id, source_chapter_id,"
                    " source_chapter_title, entity_type, name, description,"
                    " parent_hint, parent_module_name, module_name_source,"
                    " label_type, confidence, rationale, source,"
                    " status, created_by, created_at, updated_at)"
                    " VALUES (:project_id, :analysis_id, :document_id,"
                    " :document_version_id, :source_chapter_id,"
                    " :source_chapter_title, :entity_type, :name, :description,"
                    " NULL, :parent_module_name, :module_name_source,"
                    " 'new', :confidence, :rationale, 'first_pass',"
                    " 'pending', :created_by, NOW(3), NOW(3))"
                ),
                {
                    "project_id": ctx["project"]["id"],
                    "analysis_id": ctx["analysis_id"],
                    "document_id": document_id,
                    "document_version_id": version_id,
                    "source_chapter_id": chapter_id,
                    "source_chapter_title": chapter_title,
                    "entity_type": row.get("entity_type", "function"),
                    "name": row["name"],
                    "description": row.get("description"),
                    "parent_module_name": row.get("parent_module_name"),
                    "module_name_source": row.get("module_name_source"),
                    "confidence": row.get("confidence", 0.86),
                    "rationale": row.get("rationale", "模型判定为本轮新增实体"),
                    "created_by": _admin_user_id(),
                },
            )
            inserted.append(int(result.lastrowid))
        session.commit()
    finally:
        session.close()
    return inserted


def _seed_discarded(analysis_id: int, items: list[dict]) -> None:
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
        stats["match_discarded"] = items
        stats["match_discarded_count"] = len(items)
        stats["match_discarded_truncated"] = False
        session.execute(
            text("UPDATE incremental_analyses SET stats = :stats WHERE id = :id"),
            {"stats": json.dumps(stats, ensure_ascii=False), "id": analysis_id},
        )
        session.commit()
    finally:
        session.close()


def _prepare_project(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录的项目，返回定位所需的一切。"""
    project = api.create_project(_name("match-trace"))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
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
        "uploaded": uploaded,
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
                # 第二个 id 故意不存在：验证断链降级 `—`（不露裸 id，T321a）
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
    expect(summary).to_contain_text("无护栏留痕")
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

    # 断链：查不到标题 → 兜底显示「—」，不再露 `章节 #999999`（19 期 T321a / 17-10）
    hop_missing = wide_admin_page.get_by_test_id("match-trace-hop-1")
    expect(hop_missing).to_contain_text("—")
    hop_text = hop_missing.inner_text()
    assert "章节 #" not in hop_text, f"断链跳点仍露裸 id：{hop_text!r}"
    assert re.search(r"#\d+", hop_text) is None, f"断链跳点仍露裸 id：{hop_text!r}"
    assert hop_missing.get_attribute("title") == "—"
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
                        # **T245 起进度面板按「实体」逐行展示**（不是章节名）：
                        # 断言要看 `logs`，否则面板只有「正在准备匹配…」。
                        "logs": [
                            {
                                "index": 1,
                                "total": 6,
                                "title": "账号密码登录",
                                "level": 1,
                            }
                        ],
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
        # **T245 起不再渲染 `current_chapter_title`**：实时日志面板逐行展示
        # 「第 N/M 个实体 · 实体名」。断言改到日志行上（`match-progress-log-line-*`），
        # 与当前 UI 口径一致——原先断言章节名是对着已下线的渲染写的。
        expect(
            wide_admin_page.get_by_test_id("match-progress-log-line-1")
        ).to_contain_text("账号密码登录")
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


@pytest.mark.task("T241")
def test_match_analysis_t241_tabs_drafts_adopt_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """三大 Tab 切换 + Tab ② 行内编辑 + 采纳并写入基线（R14 / AC-391）。"""
    ctx = _prepare_project(api, make_user)
    by_title = ctx["by_title"]
    login_chapter = by_title.get("2.1 账号密码登录") or int(ctx["chapters"][3]["id"])
    limit_chapter = by_title.get("2.2 登录失败次数限制") or int(ctx["chapters"][4]["id"])
    draft_ids = _seed_new_drafts(
        ctx,
        [
            {
                "name": "扫码登录",
                "description": "新增扫码登录方式",
                "source_chapter_id": login_chapter,
            },
            {
                "name": "登录风控策略",
                "description": None,
                "source_chapter_id": limit_chapter,
            },
        ],
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']}（{ctx['project']['name']}）"
        f" · 分析 id={ctx['analysis_id']} · 草稿 id={draft_ids}"
        " —— 这几条是我造的，请勿同时操作"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # ---- Tab ① 默认可见；R14：两个固化按钮同时存在、testid 不同 ----
    expect(wide_admin_page.get_by_test_id("match-tab-entities")).to_be_visible()
    expect(wide_admin_page.get_by_test_id("match-apply-btn")).to_have_count(1)
    shot(wide_admin_page, "t241-tab-entities")

    # ---- 切 Tab ② ----
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    expect(wide_admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )
    title = wide_admin_page.get_by_test_id(f"match-draft-title-{draft_ids[0]}")
    expect(title).to_contain_text("扫码登录")
    expect(wide_admin_page.get_by_test_id(f"match-draft-title-{draft_ids[1]}")).to_contain_text(
        "登录风控策略"
    )
    expect(wide_admin_page.get_by_test_id("match-adopt-btn")).to_have_count(1)
    print(
        "[断言] R14 两按钮同时存在：match-apply-btn=1 / match-adopt-btn=1"
    )

    # ---- 行内编辑：改名 + 改描述（保存后列表即时刷新，不刷新页面）----
    wide_admin_page.get_by_test_id(f"match-draft-edit-{draft_ids[0]}").click()
    wide_admin_page.get_by_test_id(f"match-draft-name-{draft_ids[0]}").fill(
        "扫码登录（改）"
    )
    wide_admin_page.get_by_test_id(f"match-draft-desc-{draft_ids[0]}").fill(
        "扫码登录 + 二维码有效期 5 分钟"
    )
    wide_admin_page.get_by_test_id(f"match-draft-save-{draft_ids[0]}").click()
    expect(wide_admin_page.get_by_test_id(f"match-draft-title-{draft_ids[0]}")).to_contain_text(
        "扫码登录（改）"
    )
    shot(wide_admin_page, "t241-draft-edited")

    # ---- 选父级模块 → 勾选 → 采纳 ----
    wide_admin_page.get_by_test_id(f"match-draft-parent-{draft_ids[0]}").click()
    wide_admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="登录模块"
    ).first.click()

    row = wide_admin_page.locator("tbody tr").filter(
        has=wide_admin_page.get_by_test_id(f"match-draft-title-{draft_ids[0]}")
    ).first
    row.get_by_role("checkbox").check()
    adopt = wide_admin_page.get_by_test_id("match-adopt-btn")
    expect(adopt).to_contain_text("采纳并写入基线 (1)")
    shot(wide_admin_page, "t241-draft-selected")

    adopt.click()
    # **15.6 期 T268.3.2 · D15**：采纳**强制确认弹窗**——
    # 点按钮**先开弹窗**（不直接采纳）→ 要在弹窗里点【确认采纳】。
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已采纳并写入基线 1 条", timeout=60_000
    )
    # 18 期 T302 / AC-515：顶部回执 + 已采纳行保留可见（不再消失）+ 操作置灰
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-receipt")).to_contain_text(
        "已采纳 1 条 / 失败 0 条"
    )
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-title-{draft_ids[0]}")
    ).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-adopted-{draft_ids[0]}")
    ).to_contain_text("已采纳")
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-edit-{draft_ids[0]}")
    ).to_be_disabled()
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-skip-{draft_ids[0]}")
    ).to_be_disabled()

    # 后端：草稿状态 adopted + 基线里出现新实体（source_method=incremental_new）
    adopted = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses/"
        f"{ctx['analysis_id']}/new-drafts?status=adopted",
        headers=_headers(api),
    ).json()["items"]
    assert any(item["id"] == draft_ids[0] for item in adopted), adopted
    assert (
        function_source_method(ctx["project"]["id"], "扫码登录（改）")
        == "incremental_new"
    )
    print("[断言] 采纳后草稿状态 adopted、基线出现 incremental_new 新实体")
    shot(wide_admin_page, "t241-draft-adopted")


@pytest.mark.task("T241")
def test_match_analysis_t241_discarded_panel_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """Tab ③：逐条展示丢弃码 + 目标名 + 原因（不是只有条数）。"""
    ctx = _prepare_project(api, make_user)
    _seed_discarded(
        ctx["analysis_id"],
        [
            {
                "code": "MATCH_TARGET_OUT_OF_CANDIDATES",
                "entity_type": "function",
                "entity_name": "扫码登录",
                "target_type": "function",
                "target_id": 999,
                "reason": "匹配到的基线不在本轮候选清单内",
            },
            {
                "code": "MATCH_NO_REASON",
                "entity_type": "function",
                "entity_name": "登录风控策略",
                "target_type": "function",
                "target_id": ctx["function"]["id"],
                "reason": "模型未给出任何理由",
            },
        ],
    )
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        " · 已补写 2 条丢弃明细 —— 这几条是我造的，请勿同时操作"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    wide_admin_page.get_by_test_id("match-tab-discarded").click()
    expect(wide_admin_page.get_by_test_id("match-discarded-panel")).to_be_visible(
        timeout=30_000
    )
    expect(wide_admin_page.get_by_test_id("match-discarded-summary")).to_contain_text(
        "本轮丢弃 2 条"
    )
    # 16 期 T279：丢弃码显示中文；17 期 T293 / 17-9：悬浮只显中文说明（不露原码）
    code_0 = wide_admin_page.get_by_test_id("match-discarded-code-0")
    expect(code_0).to_contain_text("目标不在候选清单")
    code_0.hover()
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(
            has_text="候选清单以外"
        )
    ).to_have_count(1)
    expect(
        wide_admin_page.locator(".ant-tooltip:visible").filter(has_text="MATCH_")
    ).to_have_count(0)
    table = wide_admin_page.get_by_test_id("match-discarded-table")
    expect(table).to_contain_text("扫码登录")
    expect(table).to_contain_text("匹配到的基线不在本轮候选清单内")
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
    expect(table).to_contain_text("登录风控策略")
    expect(table).to_contain_text("模型未给出任何理由")
    print("[断言] Tab ③ 每条都有丢弃码 + 目标名 + 原因")
    shot(wide_admin_page, "t241-discarded")


@pytest.mark.task("T241")
def test_match_analysis_t241_ac398_legacy_filter_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-398（**15 期 T244 后收口**）：后端 `GET /analyses` **零改动**，
    新链路记录在接口里可见，且**「增量分析」是唯一入口**。

    **T244 改变了这条断言的前提**：旧版验的是「旧页面按 `template_name`
    过滤掉新链路记录」——那是**双轨制**的兼容补丁（旧页面还在时才有意义）。
    旧轨退役后**旧页面已不存在**，过滤补丁也随之消失（`ProjectIncrementalTab.tsx`
    连同两处 filter 一起删除）。

    **AC-398 的实质没变**：**后端 `GET /analyses` 响应一个字节都没改**——
    新链路记录照样在列表里，只是前端不再需要过滤了（因为只有一个入口）。
    故这条断言保留接口侧，并把「页面侧」改成守 T244 的新判据：
    **「增量分析」是唯一的增量分析入口**（顶层 Tab 名已从「精准比对」回归原名，
    见 tasks.md §6 偏差 #57）。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]

    # ---- 接口侧：GET /analyses 仍然包含新链路记录（后端零改动）----
    items = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses", headers=_headers(api)
    ).json()["items"]
    matched = [item for item in items if item["id"] == ctx["analysis_id"]]
    assert matched, "接口里应含新链路分析记录"
    assert matched[0]["template_name"] == "增量分析·匹配助手·防呆"
    print(
        f"[断言] GET /analyses 仍含新链路记录 id={ctx['analysis_id']}"
        f"（template={matched[0]['template_name']}）—— 后端零改动"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible()

    # ---- 页面侧：唯一入口 = 「增量分析」（Tab 名回归原名）----
    #
    # **15 期 T244.5**：顶层 Tab 名从「精准比对」**改回「增量分析」**——
    # 「精准比对」是 T239.3 实现时自起的名字，规格从未定过；双轨制过渡期结束后
    # 新链路成为唯一入口，入口名不该变（见 tasks.md §6 偏差 #57）。
    # 因此判据从「旧『增量分析』不存在」翻转为「『增量分析』存在且只有 1 个」。
    top_tabs = wide_admin_page.get_by_role("tablist").first.get_by_role("tab")
    expect(top_tabs).to_have_count(8)
    expect(wide_admin_page.get_by_role("tab", name="增量分析")).to_have_count(1)
    print("[断言] 顶层 8 个 Tab：「增量分析」是唯一入口")
    shot(wide_admin_page, "t241-legacy-filter")


# --------------------------------------------------------------------------
# T242：新链路 e2e 收口（AC-368 ~ AC-371 / AC-394 / AC-395）
# --------------------------------------------------------------------------


def _tree_nodes(page: Page):
    """左树当前**可见**的章节节点（按树里的顺序）。

    **节点容器上挂 `data-testid="match-tree-item-{id}"`**：rc-tree 把 treeData
    节点上的 `data-*` 透传到 `.ant-tree-treenode` 根节点，而**勾选状态只体现在
    那个根节点的 `aria-checked` 上**——没有它就只能爬 DOM 找树节点。
    """
    return page.locator("[data-testid^='match-tree-item-']")


def _wait_tree_rendered(page: Page, expected: int) -> None:
    """等左树把**全部**章节渲染出来。

    **必须等**：章节是异步拉的（`listChapters`），页面骨架先渲染、
    树后到。刚进页面就数节点会得到 0。
    """
    expect(_tree_nodes(page)).to_have_count(expected, timeout=60_000)


def _search_input(page: Page):
    """左树搜索框的**输入框**。

    **testid 挂在 `Input.Search` 的容器上**（antd v6 的 `ant-input-search` 是个
    div），不是 `<input>` 本身——直接 `fill()` 会报「Element is not an <input>」。
    """
    return page.get_by_test_id("match-tree-search").locator("input")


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


def _visible_tree_ids(page: Page) -> list[int]:
    """左树当前**可见**的章节 id。"""
    nodes = _tree_nodes(page)
    ids: list[int] = []
    for index in range(nodes.count()):
        testid = nodes.nth(index).get_attribute("data-testid") or ""
        ids.append(int(testid.rsplit("-", 1)[-1]))
    return ids


@pytest.mark.task("T242")
def test_match_analysis_t242_tree_selection_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-368 ~ AC-371：树列全章 / 全选反选清空 / 搜索 / 类别角标只读。"""
    ctx = _prepare_project(api, make_user)
    row_ids = _seed_three_rows(ctx)
    by_title = ctx["by_title"]
    chapter_login = by_title.get("2.1 账号密码登录") or int(ctx["chapters"][3]["id"])
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        f" · 结果行 id={row_ids} —— 这几条是我造的，请勿同时操作"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-tree")).to_be_visible(timeout=60_000)
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    # **等树渲染完**（章节是异步拉的）
    _wait_tree_rendered(wide_admin_page, len(ctx["chapters"]))

    # ---- AC-368：树列出该版本的**全部章节**，每个节点带 testid ----
    all_ids = _visible_tree_ids(wide_admin_page)
    assert len(all_ids) == len(ctx["chapters"]), (
        f"左树应列出全部 {len(ctx['chapters'])} 章，实测 {len(all_ids)}"
    )
    for chapter in ctx["chapters"]:
        expect(
            wide_admin_page.get_by_test_id(f"match-tree-node-{chapter['id']}")
        ).to_be_visible()
    print(f"[断言] AC-368：左树列出全部 {len(all_ids)} 章，节点 testid 齐备")

    # **勾选状态与 `root_chapter_ids` 一致**（AC-368 后半句）：
    # 建分析时把全部章节都作为分析根，所以初始就是全勾选。
    initial_checked = _checked_tree_ids(wide_admin_page)
    assert set(initial_checked) == set(all_ids), (
        f"初始勾选状态应与分析根一致（{len(initial_checked)} 个），实测 {initial_checked}"
    )
    print(f"[断言] AC-368：勾选状态与 root_chapter_ids 一致（{len(initial_checked)} 章已勾选）")

    # ---- AC-369：全选 / 反选 / 清空，三个按钮各自独立 ----
    #
    # **从「清空」这个确定态出发**：【全选】是**切换**语义
    # （已全选时再点=全不选），直接从初始的全选态点它会得到 0，
    # 测不出「全选」的行为。
    wide_admin_page.get_by_test_id("match-tree-clear").click()
    assert _checked_tree_ids(wide_admin_page) == [], "清空后应全部取消"

    wide_admin_page.get_by_test_id("match-tree-select-all").click()
    assert len(_checked_tree_ids(wide_admin_page)) == len(all_ids), "全选后应全部勾选"

    wide_admin_page.get_by_test_id("match-tree-invert").click()
    assert _checked_tree_ids(wide_admin_page) == [], "反选后应全部取消（原本全选）"

    wide_admin_page.get_by_test_id("match-tree-select-all").click()
    assert len(_checked_tree_ids(wide_admin_page)) == len(all_ids), "再次全选应恢复"

    wide_admin_page.get_by_test_id("match-tree-clear").click()
    assert _checked_tree_ids(wide_admin_page) == [], "清空后应全部取消"
    print("[断言] AC-369：全选 / 反选 / 清空三个按钮行为正确")

    # ---- AC-370：搜索只显示标题匹配的章节，**已勾选的保持勾选** ----
    wide_admin_page.get_by_test_id("match-tree-select-all").click()
    before_checked = set(_checked_tree_ids(wide_admin_page))
    wide_admin_page.get_by_test_id("match-tree-search").locator("input").fill("登录")
    visible = _visible_tree_ids(wide_admin_page)
    assert len(visible) < len(all_ids), f"搜索「登录」应过滤掉部分章节，实测 {visible}"
    assert chapter_login in visible, "命中章节应在结果里"
    # 可见的已勾选章节必须**仍然勾选**（被过滤掉的那些也在 state 里，只是看不见）
    visible_checked = set(_checked_tree_ids(wide_admin_page))
    expect_checked = before_checked & set(visible)
    assert expect_checked.issubset(visible_checked), (
        f"搜索时已勾选的章节必须保持勾选：期望 {sorted(expect_checked)}，"
        f"实测 {sorted(visible_checked)}"
    )
    print(
        f"[断言] AC-370：搜索「登录」{len(all_ids)} → {len(visible)} 章，"
        f"可见的已勾选 {len(expect_checked)} 章保持勾选"
    )
    shot(wide_admin_page, "t242-tree-search")

    wide_admin_page.get_by_test_id("match-tree-search").locator("input").fill("")
    assert len(_visible_tree_ids(wide_admin_page)) == len(all_ids), "清空搜索后应恢复"

    # ---- AC-371：类别角标**只读**，点击不改变勾选状态 ----
    #
    # **必须先清空再全选**：【全选】是切换语义，直接点会把状态带到 0，
    # 那样「勾选数不变」就是 0 → 0 的假断言。
    wide_admin_page.get_by_test_id("match-tree-clear").click()
    wide_admin_page.get_by_test_id("match-tree-select-all").click()
    before = len(_checked_tree_ids(wide_admin_page))
    assert before == len(all_ids), f"前置状态：应全选 {len(all_ids)} 章，实测 {before}"
    # 类别角标挂在**命中实体的章节**上（seed 的三行分别在 2.1 / 2.2 / 3 章）
    tag = wide_admin_page.get_by_test_id(
        f"match-tree-tag-{chapter_login}-changed"
    )
    expect(tag).to_be_visible()
    tag.click()
    after = len(_checked_tree_ids(wide_admin_page))
    assert after == before, f"类别角标只读：勾选数必须不变（{before} → {after}）"
    print(f"[断言] AC-371：类别角标点击后勾选数 {before} → {after} 不变（只读）")
    shot(wide_admin_page, "t242-tree-category-tag")


@pytest.mark.task("T242")
def test_match_analysis_t242_main_table_scope_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-394 / AC-395：主表只有两类 / 无「新增」；词汇零「评审回写」。

    **三类清单非空**（tasks.md T242 要求）：changed / affected / new
    三类结果都要有数据——防「mock 无 MATCH 分支」的假绿。
    """
    ctx = _prepare_project(api, make_user)
    row_ids = _seed_three_rows(ctx)
    # 新增类结果行（只在 Tab ② 出现，不进主表）
    new_row_id = _seed_match_rows(
        ctx["analysis_id"],
        [
            {
                "root_chapter_id": ctx["by_title"].get("3 支付模块")
                or int(ctx["chapters"][-1]["id"]),
                "entity_name": "扫码登录",
                "category": "new",
                "impact_level": "none",
                "confidence": 0.86,
                "reasons": ["候选基线里没有对应功能，判定为新增。"],
            }
        ],
    )[0]
    print(
        f"[造数登记] 项目 id={ctx['project']['id']} · 分析 id={ctx['analysis_id']}"
        f" · 结果行 id={row_ids} + 新增行 id={new_row_id}"
        " —— 这几条是我造的，请勿同时操作"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )

    # ---- 三类清单非空（接口侧：真实分类口径）----
    scope_tree = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses/"
        f"{ctx['analysis_id']}/scope-tree",
        headers=_headers(api),
    ).json()
    stats = scope_tree["stats"]
    assert stats["changed_count"] >= 1, stats
    assert stats["affected_count"] >= 1, stats
    assert stats["new_count"] >= 1, stats
    print(
        f"[断言] 三类清单非空：changed={stats['changed_count']}"
        f" / affected={stats['affected_count']} / new={stats['new_count']}"
    )

    # ---- AC-394：主表**只有**变更 / 受影响两类，**不含新增** ----
    #
    # **按类别断言「出现过的类别集合」**，不是「某个类别的 Tag 个数」——
    # 角标 testid 是「类别」级的，同类别多行就会渲染多个 Tag。
    table = wide_admin_page.get_by_test_id("match-entity-table")
    expect(table.get_by_test_id("match-entity-category-changed")).to_have_count(
        2, timeout=30_000
    )
    expect(table.get_by_test_id("match-entity-category-affected")).to_have_count(1)
    expect(table.get_by_test_id("match-entity-category-new")).to_have_count(0)
    # 类别集合恰好两类
    categories = set(
        table.locator("[data-testid^='match-entity-category-']").evaluate_all(
            "els => els.map(el => el.getAttribute('data-testid'))"
        )
    )
    assert categories == {
        "match-entity-category-changed",
        "match-entity-category-affected",
    }, categories
    # 新增类那一行不在主表里
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-name-{new_row_id}")
    ).to_have_count(0)
    print("[断言] AC-394：主表类别只有 {变更, 受影响}，新增行不在主表")
    shot(wide_admin_page, "t242-main-table-categories")

    # ---- AC-395：按钮文案逐字 + 零「评审回写 / 评审通过」----
    expect(wide_admin_page.get_by_test_id("match-apply-btn")).to_contain_text(
        "应用变更 ("
    )
    body_text = wide_admin_page.locator("body").inner_text()
    for forbidden in ("评审回写", "评审通过"):
        assert forbidden not in body_text, f"页面出现禁用词汇：{forbidden}"
    print("[断言] AC-395：按钮文案「应用变更 (N)」；「评审回写 / 评审通过」零出现")

    # ---- 三类都在的另一个佐证：Tab ② 有新增草稿数据源 ----
    # （新增类的草稿由 `materialize_new_drafts` 落；本次新增行是手工补写的，
    #  所以 Tab ② 的草稿队列另由 T241 的用例覆盖——此处只断言统计口径非空。）
    assert stats["entity_count"] >= 3, stats


@pytest.mark.task("T302")
def test_ac_515_adopt_all_retains_adopted_rows_and_receipt_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-515：全选采纳 15 条 → 顶部回执 + 表格保留已采纳行（不空表）→ 刷新仍可见。

    后端零改：复用 `new-drafts?status=pending|adopted` 两次查询合并为「全部」视图。
    """
    ctx = _prepare_project(api, make_user)
    login_chapter = ctx["by_title"].get("2.1 账号密码登录") or int(
        ctx["chapters"][3]["id"]
    )
    draft_ids = _seed_new_drafts(
        ctx,
        [
            {
                "name": f"批量新增-{index:02d}",
                "description": f"批量采纳测试描述 {index}",
                "source_chapter_id": login_chapter,
                "parent_module_name": "登录模块",
                "module_name_source": "ai_suggested",
            }
            for index in range(1, 16)
        ],
    )
    assert len(draft_ids) == 15
    print(
        f"[造数登记] 项目 id={ctx['project']['id']}（{ctx['project']['name']}）"
        f" · 分析 id={ctx['analysis_id']} · 批量草稿 15 条"
        " —— 这几条是我造的，请勿同时操作"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    expect(wide_admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )

    table = wide_admin_page.locator("[data-testid='match-draft-table']")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(15, timeout=30_000)

    # 全选 15 条 → 【采纳并写入基线 (15)】
    table.locator("thead").get_by_role("checkbox").check()
    adopt = wide_admin_page.get_by_test_id("match-adopt-btn")
    expect(adopt).to_contain_text("采纳并写入基线 (15)")
    adopt.click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()

    # ---- 顶部回执 + 表格保留已采纳行（不空表）----
    receipt = wide_admin_page.get_by_test_id("match-draft-adopt-receipt")
    expect(receipt).to_be_visible(timeout=120_000)
    expect(receipt).to_contain_text("已采纳 15 条 / 失败 0 条")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(15, timeout=30_000)
    for draft_id in draft_ids:
        expect(
            wide_admin_page.get_by_test_id(f"match-draft-adopted-{draft_id}")
        ).to_contain_text("已采纳")
    # 已采纳行的操作置灰禁用（编辑 / 丢弃 / 勾选）
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-edit-{draft_ids[0]}")
    ).to_be_disabled()
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-skip-{draft_ids[0]}")
    ).to_be_disabled()
    adopted_row = table.locator("tbody tr.ant-table-row").filter(
        has=wide_admin_page.get_by_test_id(f"match-draft-title-{draft_ids[0]}")
    ).first
    expect(adopted_row.get_by_role("checkbox")).to_be_disabled()
    print("[断言] AC-515：全选采纳 15 条 → 回执「已采纳 15 条 / 失败 0 条」+ 15 行已采纳可见 + 操作置灰")
    shot(wide_admin_page, "ac515-adopted-retained")

    # ---- 待处理 / 已采纳筛选（复用 new-drafts?status=）----
    wide_admin_page.get_by_test_id("match-draft-filter-pending").click()
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(0, timeout=30_000)
    expect(wide_admin_page.get_by_text("本轮没有待处理的新增实体")).to_be_visible()
    wide_admin_page.get_by_test_id("match-draft-filter-adopted").click()
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(15, timeout=30_000)
    adopted = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses/"
        f"{ctx['analysis_id']}/new-drafts?status=adopted",
        headers=_headers(api),
    ).json()["items"]
    assert {item["id"] for item in adopted} >= set(draft_ids), adopted
    wide_admin_page.get_by_test_id("match-draft-filter-all").click()
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(15, timeout=30_000)
    print("[断言] AC-515：待处理筛选 0 行 / 已采纳筛选 15 行 / 后端 status=adopted 查询复用")

    # ---- 刷新仍可见（默认「全部」视图合并 pending+adopted）----
    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    expect(wide_admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )
    table = wide_admin_page.locator("[data-testid='match-draft-table']")
    expect(table.locator("tbody tr.ant-table-row")).to_have_count(15, timeout=30_000)
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-adopted-{draft_ids[0]}")
    ).to_contain_text("已采纳")
    print("[断言] AC-515：刷新后 15 条已采纳草稿仍可见")
    shot(wide_admin_page, "ac515-adopted-after-reload")


# ---------------------------------------------------------------- 18 期 T304：进度条行粒度（AC-517）


def _entity_table_rows(page: Page):
    return page.locator(
        "[data-testid='match-entity-table'] tbody tr.ant-table-row"
    )


def _progress_snapshot(page: Page) -> tuple[int, str]:
    """取顶部提示条 Progress 的 aria-valuenow 与轨道宽度（antd 6 为 track）。"""
    bar = page.locator(
        "[data-testid='match-reviewed-banner'] [role='progressbar']"
    )
    valuenow = int(bar.get_attribute("aria-valuenow") or -1)
    width = bar.locator(".ant-progress-track").evaluate("el => el.style.width")
    return valuenow, width


def _prepare_row_granularity_project(
    api, make_user, *, row_count: int, target_count: int, prefix: str
) -> dict:
    """造一个带 `row_count` 条 affected 行 / `target_count` 个去重目标的批次，并一次固化全部目标。

    典型的 13393 / 13394 形态：多条 affected 行共享同一个基线目标——
    旧口径分子按 active 标签去重（7 / 2），D2=B 改成「命中行数」（12 / 10）。
    """
    ctx = _prepare_project(api, make_user)
    project_id = ctx["project"]["id"]
    module = _create_module(api, project_id, _name(f"{prefix}-目标模块"))
    functions = [
        _create_function(api, project_id, int(module["id"]), f"{prefix}-目标功能-{i + 1}")
        for i in range(target_count)
    ]
    login_chapter = ctx["by_title"].get("2.1 账号密码登录") or int(
        ctx["chapters"][3]["id"]
    )
    row_ids = _seed_match_rows(
        ctx["analysis_id"],
        [
            {
                "root_chapter_id": login_chapter,
                "entity_name": f"{prefix}-共享行-{index + 1:02d}",
                "matched_target_type": "function",
                "matched_target_id": int(functions[index % target_count]["id"]),
                "category": "affected",
                "impact_level": "medium",
                "confidence": 0.86,
                "reasons": ["同一目标的多条 affected 行（行粒度进度口径）"],
            }
            for index in range(row_count)
        ],
    )
    assert len(row_ids) == row_count
    mark_analysis_succeeded(ctx["analysis_id"])
    response = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{ctx['analysis_id']}"
        "/match-results/apply",
        data={
            "items": [
                {
                    "target_type": "function",
                    "target_id": int(fn["id"]),
                    "label_type": "affected",
                }
                for fn in functions
            ]
        },
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    print(
        f"[造数登记] 项目 id={project_id}（{ctx['project']['name']}）· 分析 id={ctx['analysis_id']}"
        f" · {row_count} 行 / {target_count} 个去重目标 · 结果行 id={row_ids}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        **ctx,
        "row_ids": row_ids,
        "target_functions": functions,
    }


@pytest.mark.task("T304")
def test_ac_517_row_granularity_12_rows_shared_targets_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """13393 形态：12 行 / 7 个去重目标 → 全选固化后 12/12=100%；共享目标同时计入/回落。"""
    ctx = _prepare_row_granularity_project(
        api, make_user, row_count=12, target_count=7, prefix="行粒度12"
    )
    row_ids = ctx["row_ids"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(_entity_table_rows(wide_admin_page)).to_have_count(12, timeout=60_000)

    banner = wide_admin_page.get_by_test_id("match-reviewed-banner")
    expect(banner).to_be_visible(timeout=30_000)
    # D2=B 行粒度：12 条共享目标行全部计入（不是 active 标签去重后的 7 条）
    expect(banner).to_contain_text("本轮已评审 12 条 / 共 12 条")
    expect(
        wide_admin_page.locator("[data-testid^='match-entity-reviewed-']")
    ).to_have_count(12)
    assert _progress_snapshot(wide_admin_page) == (100, "100%")
    print("[断言] AC-517：12 行 / 7 目标 → 行粒度 12/12=100%（不是 7/12）")
    shot(wide_admin_page, "ac517-12-of-12")

    # 累加视图不显示该条（无契约变更：仍用既有 applied-labels / match-results）
    wide_admin_page.get_by_test_id("match-view-switch").get_by_text("累加视图").click()
    expect(wide_admin_page.get_by_test_id("match-aggregate-stats")).to_be_visible(
        timeout=30_000
    )
    expect(wide_admin_page.get_by_test_id("match-reviewed-banner")).to_have_count(0)
    wide_admin_page.get_by_test_id("match-view-switch").get_by_text("批次视图").click()
    expect(banner).to_contain_text("本轮已评审 12 条 / 共 12 条", timeout=30_000)
    print("[断言] AC-517：累加视图不显示进度条，切回批次视图仍 12/12")

    # 多行同目标：row_ids[0] 与 row_ids[7] 共享 targets[0]；撤销其中一条 → 另一条同时失去【已固化】
    shared_a, shared_b = row_ids[0], row_ids[7]
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{shared_a}")
    ).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{shared_b}")
    ).to_be_visible()

    wide_admin_page.get_by_test_id(f"match-entity-revoke-{shared_a}").click()
    confirm = wide_admin_page.locator(".ant-modal-confirm")
    expect(confirm).to_be_visible(timeout=30_000)
    confirm.locator(".ant-btn").filter(has_text="撤销").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已撤销 1 条", timeout=60_000
    )
    # 共享目标标签失效 → 分子同时回落 2 条：12 → 10；主表 active 行 12 → 11
    expect(_entity_table_rows(wide_admin_page)).to_have_count(11, timeout=60_000)
    expect(banner).to_contain_text("本轮已评审 10 条 / 共 11 条", timeout=30_000)
    expect(
        wide_admin_page.get_by_test_id(f"match-entity-reviewed-{shared_b}")
    ).to_have_count(0)
    expect(confirm).to_be_hidden(timeout=30_000)
    print("[断言] AC-517：撤销共享目标一行 → 两行同时回落（12/12 → 10/11）")
    shot(wide_admin_page, "ac517-after-revoke-shared")


@pytest.mark.task("T304")
def test_ac_517_row_granularity_10_rows_two_targets_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """13394 形态：10 行 / 2 个去重目标 → 10/10=100%（不是 active 标签去重后的 2 条）。"""
    ctx = _prepare_row_granularity_project(
        api, make_user, row_count=10, target_count=2, prefix="行粒度10"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    expect(_entity_table_rows(wide_admin_page)).to_have_count(10, timeout=60_000)

    banner = wide_admin_page.get_by_test_id("match-reviewed-banner")
    expect(banner).to_be_visible(timeout=30_000)
    expect(banner).to_contain_text("本轮已评审 10 条 / 共 10 条")
    expect(
        wide_admin_page.locator("[data-testid^='match-entity-reviewed-']")
    ).to_have_count(10)
    assert _progress_snapshot(wide_admin_page) == (100, "100%")
    print("[断言] AC-517：10 行 / 2 目标 → 行粒度 10/10=100%（不是 2/10）")
    shot(wide_admin_page, "ac517-10-of-10")


# ------------------------------------------------ 19 期 T321a（17-10 组 ②③④）：裸 id 兜底改「—」


@pytest.mark.task("T321a")
def test_t321a_broken_chain_fallback_dash_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """17-10 组 ②：断链跳点兜底显示「—」（不露 `章节 #id`）；正常命名链仍可读。"""
    ctx = _prepare_project(api, make_user)
    row_ids = _seed_three_rows(ctx)
    admin_page.set_viewport_size({"width": 1024, "height": 768})

    _open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    drawer = admin_page.get_by_test_id("match-trace-drawer")

    # 正常命名链：仍展示可读章节名，title 也不再拼 `章节 #id`
    admin_page.get_by_test_id(f"match-entity-reason-{row_ids[0]}").click()
    expect(drawer).to_be_visible(timeout=10_000)
    hop_named = admin_page.get_by_test_id("match-trace-hop-1")
    expect(hop_named).to_contain_text("2 登录模块")
    assert hop_named.get_attribute("title") == "2 登录模块"
    _close_drawer(admin_page)

    # 断链：查不到标题 → 「—」；不出现 `章节 #` / 任何 `#\d+`；1024 视口不折行
    admin_page.get_by_test_id(f"match-entity-reason-{row_ids[1]}").click()
    expect(drawer).to_be_visible(timeout=10_000)
    hop_missing = admin_page.get_by_test_id("match-trace-hop-1")
    expect(hop_missing).to_be_visible()
    expect(hop_missing).to_contain_text("—")
    missing_text = hop_missing.inner_text()
    assert "章节 #" not in missing_text, f"断链跳点仍露裸 id：{missing_text!r}"
    assert re.search(r"#\d+", missing_text) is None, f"断链跳点仍露裸 id：{missing_text!r}"
    assert hop_missing.get_attribute("title") == "—"

    path_text = admin_page.get_by_test_id("match-trace-section-path").inner_text()
    assert re.search(r"#\d+", path_text) is None, f"④段仍露裸 id：{path_text!r}"
    wait_drawer_settled(admin_page, summary_anchor(admin_page))
    box = hop_missing.bounding_box()
    assert box is not None
    assert box["height"] <= 40, f"1024 视口下断链跳点折行了：{box}"
    assert box["x"] + box["width"] <= 1024, f"断链跳点超出 1024 视口：{box}"

    # 滚到④段再截图（抽屉内容较长，视口截图要能看见断链跳点）
    admin_page.get_by_test_id("match-trace-section-path").scroll_into_view_if_needed()
    admin_page.wait_for_timeout(300)
    shot(admin_page, "readability-trace-fallback", full_page=False)
    print("[断言] T321a 断链兜底：正常名仍可读；断链显示「—」且无裸 id / 1024 不折行")


@pytest.mark.task("T321a")
def test_t321a_missing_target_name_fallback_dash_ui(
    wide_admin_page: Page, api, make_user
) -> None:
    """17-10 组 ③：匹配到的基线名字查不到 → 回退「—」（去 `功能 #id`）。"""
    ctx = _prepare_project(api, make_user)
    chapter_id = ctx["by_title"].get("2.1 账号密码登录") or int(
        ctx["chapters"][3]["id"]
    )
    row_ids = _seed_match_rows(
        ctx["analysis_id"],
        [
            {
                "root_chapter_id": chapter_id,
                "entity_name": "已删除基线目标",
                "matched_target_type": "function",
                "matched_target_id": 999999,
                "category": "changed",
                "impact_level": "low",
                "confidence": 0.8,
                "reasons": ["目标基线已删除"],
            }
        ],
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    target = wide_admin_page.get_by_test_id(f"match-entity-target-{row_ids[0]}")
    expect(target).to_be_visible(timeout=60_000)
    expect(target).to_have_text("—")
    target_text = target.inner_text()
    assert "功能 #" not in target_text, f"目标名缺失仍露 `功能 #id`：{target_text!r}"
    assert re.search(r"#\d+", target_text) is None, f"目标名缺失仍露裸 id：{target_text!r}"


@pytest.mark.task("T321a")
def test_t321a_direct_open_project_header_dash_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """17-10 组 ④：直开项目详情（无 route state）顶栏显示「—」；有项目名时仍显示项目名。"""
    project = api.create_project(_name("readability-header"))
    admin_page.set_viewport_size({"width": 1024, "height": 768})

    # 直开 URL（无 route state）→ 拿不到项目名 → 「—」，不拼 `项目 #id`
    admin_page.goto(f"/projects/{project['id']}")
    title = admin_page.get_by_test_id("project-detail-title")
    expect(title).to_be_visible(timeout=60_000)
    expect(title).to_have_text("—")
    title_text = title.inner_text()
    assert "项目 #" not in title_text, f"顶栏仍露 `项目 #id`：{title_text!r}"
    assert re.search(r"#\d+", title_text) is None, f"顶栏仍露裸 id：{title_text!r}"
    admin_page.wait_for_timeout(300)
    shot(admin_page, "readability-project-header")

    # 正常路径：从列表点【详情】进入（有项目名）→ 顶栏仍用项目名
    admin_page.goto("/projects")
    admin_page.get_by_role("row").filter(has_text=project["name"]).get_by_role(
        "button", name="详情"
    ).click()
    expect(admin_page.get_by_test_id("project-detail-title")).to_have_text(
        project["name"], timeout=60_000
    )
