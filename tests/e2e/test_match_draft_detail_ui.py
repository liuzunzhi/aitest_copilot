"""Tab ② 草稿详情抽屉 + 描述回显（15.5 期 T257 · AC-428）。

覆盖 AC-428 的三个判据：

- **三段可见**：点【详情】→ 抽屉三段（`-raw` / `-ai` / `-judge`）**逐个可见**，
  空态**有占位文案**（不是空白）；
- **兜底样式**：`ai_status='unavailable'` 时 AI 段是**橙色 Alert**，
  **不是空白**（spec §10 风险「JSON 信封解析失败 → 详情抽屉空白」）；
- **长文本**：原文保留**换行与 `|`**（表格行要看得出列对应关系）。

外加两条**兼容判据**（spec plan §2.7）：

- **存量草稿**（无 `source_match_result_id`）→ 【详情】**禁用 + Tooltip**；
- **关闭抽屉后表格滚动位置不变**（抽屉不该把页面滚走）。

**为什么单独建文件**：`test_match_batch_view_ui.py` 是 T247 的 AC-399/400/401
回归防线、`test_match_aggregate_view_ui.py` 是 T250 的防线——
**那些断言不许被本期改动碰**（`specs/验证约定.md` §4.4.1）。

**造数口径**：项目 / 文档 / 快照 / 分析记录走真实接口；匹配结果行与草稿行
按真实表结构补写（`MockProvider` 说不了业务语义，也不会产出原文上下文）。
"""

from __future__ import annotations

import json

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
from tests.e2e.support import admin_user_id

pytestmark = pytest.mark.e2e

# 详情抽屉 920px，默认 1280 视口下截图会裁到抽屉边缘。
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

# **有上下文**的原文（含表格行 + 换行 + 竖线）。
# **竖线是必须的**：表格行折叠成一行就看不出列对应关系了。
RAW_CONTEXT_WITH_HEADER = (
    "【表头】接口名 | 方法 | 变更类型 | 说明\n"
    "/file/recycle/list | POST | 新增 | 分页查询回收站文件列表\n"
    "/file/recycle/purge | POST | 新增 | 清空已删除文件"
)

# **兜底态**的信封：模型问了但没补出 → `unavailable` + 固定文案。
FALLBACK_TEXT = "原文档未提供业务描述，建议人工核实"


def _envelope(
    *,
    raw_context: str,
    ai_description: str,
    ai_status: str,
    start: int = 41,
    end: int = 43,
) -> str:
    """**JSON 信封**（字段名与 spec §3.7 逐字一致）。

    **必须逐字**：后端按这几个键解析，前端按这几个键回显——
    键名对不上就是「读侧容错」分支（整段当 `raw_context`）。
    """
    return json.dumps(
        {
            "raw_context": raw_context,
            "context_lines": {"start": start, "end": end},
            "ai_description": ai_description,
            "ai_status": ai_status,
            "ai_model": None,
        },
        ensure_ascii=False,
    )


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（920px 抽屉同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _seed_new_result(
    analysis_id: int,
    chapter_id: int,
    *,
    entity_name: str,
    context_text: str | None,
    reasons: list[str],
) -> int:
    """补写一条 `category='new'` 的匹配结果行（**带回指用的上下文**）。

    **为什么手写 SQL 而不用 `seed_match_results`**：那个 helper 不支持
    `context_text` 列（15.5 期 T254 才加的），而本用例要的就是
    「抽屉里能看到原文上下文」。
    """
    from tests.e2e.support import _session

    session = _session()
    try:
        result = session.execute(
            text(
                "INSERT INTO incremental_match_results (analysis_id, root_chapter_id,"
                " entity_type, entity_name, category, impact_level, confidence,"
                " reasons, context_text, status, created_at)"
                " VALUES (:analysis_id, :root_chapter_id, 'function', :entity_name,"
                " 'new', 'low', 0.86, :reasons, :context_text, 'active', NOW(3))"
            ),
            {
                "analysis_id": analysis_id,
                "root_chapter_id": chapter_id,
                "entity_name": entity_name,
                "reasons": json.dumps(reasons, ensure_ascii=False),
                "context_text": context_text,
            },
        )
        session.commit()
        return int(result.lastrowid)
    finally:
        session.close()


def _seed_draft(
    *,
    project_id: int,
    analysis_id: int,
    document_id: int,
    document_version_id: int,
    chapter_id: int,
    name: str,
    description: str | None,
    source_match_result_id: int | None,
) -> int:
    """补写一条待处理草稿（**带回指指针**）。

    **指针为 null** = 15.5 之前的存量草稿（迁移 0039 才加的列）。
    """
    from tests.e2e.support import _session

    session = _session()
    try:
        result = session.execute(
            text(
                "INSERT INTO baseline_new_drafts (project_id, analysis_id, document_id,"
                " document_version_id, source_chapter_id, source_chapter_title,"
                " entity_type, name, description, label_type, confidence, rationale,"
                " source, status, source_match_result_id, created_by, created_at,"
                " updated_at)"
                " VALUES (:project_id, :analysis_id, :document_id,"
                " :document_version_id, :source_chapter_id, :source_chapter_title,"
                " 'function', :name, :description, 'new', 0.86,"
                " '模型判定为本轮新增实体', 'first_pass', 'pending',"
                " :source_match_result_id, :created_by, NOW(3), NOW(3))"
            ),
            {
                "project_id": project_id,
                "analysis_id": analysis_id,
                "document_id": document_id,
                "document_version_id": document_version_id,
                "source_chapter_id": chapter_id,
                "source_chapter_title": "2.1 账号密码登录",
                "name": name,
                "description": description,
                "source_match_result_id": source_match_result_id,
                "created_by": admin_user_id(),
            },
        )
        session.commit()
        return int(result.lastrowid)
    finally:
        session.close()


def _prepare_project(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录 / **三条草稿**的项目。

    三条草稿覆盖三种形态：

    | 草稿 | 指针 | 上下文 | 用途 |
    |---|---|---|---|
    | `有上下文` | 有 | `generated` 信封 | 三段全有内容 |
    | `兜底` | 有 | `unavailable` 信封 | AI 段是橙色 Alert |
    | `存量` | **null** | 无 | 【详情】禁用 + Tooltip |
    """
    project = api.create_project(_name("match-draft-detail"))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    chapter_ids = [int(item["id"]) for item in chapters]
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), chapter_ids
    )

    # ① 有上下文 + AI 补出来了
    full_result_id = _seed_new_result(
        analysis_id,
        chapter_ids[3],
        entity_name="回收站文件列表",
        context_text=_envelope(
            raw_context=RAW_CONTEXT_WITH_HEADER,
            ai_description="分页查询回收站文件列表，返回文件列表与总数，供回收站页面展示。",
            ai_status="generated",
        ),
        reasons=["文档中新增了回收站相关的接口，基线里没有对应功能。"],
    )
    full_draft_id = _seed_draft(
        project_id=project["id"],
        analysis_id=analysis_id,
        document_id=int(uploaded["document"]["id"]),
        document_version_id=int(uploaded["version"]["id"]),
        chapter_id=chapter_ids[3],
        name="回收站文件列表",
        description="分页查询回收站文件列表，返回文件列表与总数，供回收站页面展示。",
        source_match_result_id=full_result_id,
    )

    # ② 有上下文但 AI 没补出来（`unavailable`）
    fallback_result_id = _seed_new_result(
        analysis_id,
        chapter_ids[4],
        entity_name="登录失败次数限制",
        context_text=_envelope(
            raw_context="连续 5 次输入错误密码后账号被锁定。",
            ai_description=FALLBACK_TEXT,
            ai_status="unavailable",
        ),
        reasons=["文档补充了失败次数限制的规则，基线里只有功能名。"],
    )
    fallback_draft_id = _seed_draft(
        project_id=project["id"],
        analysis_id=analysis_id,
        document_id=int(uploaded["document"]["id"]),
        document_version_id=int(uploaded["version"]["id"]),
        chapter_id=chapter_ids[4],
        name="登录失败次数限制",
        description=FALLBACK_TEXT,
        source_match_result_id=fallback_result_id,
    )

    # ③ 存量草稿（无指针）——15.5 之前建的
    legacy_draft_id = _seed_draft(
        project_id=project["id"],
        analysis_id=analysis_id,
        document_id=int(uploaded["document"]["id"]),
        document_version_id=int(uploaded["version"]["id"]),
        chapter_id=chapter_ids[3],
        name="存量草稿",
        description=None,
        source_match_result_id=None,
    )

    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 结果行 id={full_result_id}/{fallback_result_id}"
        f" · 草稿 id={full_draft_id}/{fallback_draft_id}/{legacy_draft_id}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "analysis_id": analysis_id,
        "full_draft_id": full_draft_id,
        "fallback_draft_id": fallback_draft_id,
        "legacy_draft_id": legacy_draft_id,
    }


def _open_drafts_tab(page: Page, project_id: int) -> None:
    """进项目 → 增量分析 Tab → 切到 Tab ②（新增实体）。

    **必须先等 `match-stats` 可见再切 Tab ②**：
    Tab ② 的 `disabled: !tree` —— **批次树没加载出来时它是禁用的**，
    点击无效、面板不渲染（`element(s) not found`）。
    `match-stats` 是「`tree` 已加载」的可靠信号（它在 `tree && viewMode==='batch'`
    的条件下渲染），且它来自 `scope-tree` 请求。
    """
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible(timeout=60_000)
    # **等批次树加载完**（统计条依赖它）
    expect(page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    page.get_by_test_id("match-tab-drafts").click()
    expect(page.get_by_test_id("match-drafts-panel")).to_be_visible(timeout=30_000)


# --------------------------------------------------------------------------
# AC-428：三段可见 + 兜底是橙色 Alert + 长文本保留换行与竖线
# --------------------------------------------------------------------------


@pytest.mark.task("T257")
def test_ac_428_draft_detail_drawer_shows_three_sections(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-428 前半：三段**逐个可见**，原文**保留换行与 `|`**。

    **断言「保留换行与竖线」而不是只断言「有内容」**：
    原文被折叠成一行时，内容还在、竖线还在，但**表格的列对应关系丢了**
    ——用户读不出「哪一列是说明」。
    """
    ctx = _prepare_project(api, make_user)
    _open_drafts_tab(wide_admin_page, ctx["project"]["id"])

    wide_admin_page.get_by_test_id(f"match-draft-detail-{ctx['full_draft_id']}").click()

    drawer = wide_admin_page.get_by_test_id("match-draft-detail-drawer")
    expect(drawer).to_be_visible(timeout=30_000)

    # ---- 三段**逐个**可见 ----
    for testid in (
        "match-draft-detail-raw",
        "match-draft-detail-ai",
        "match-draft-detail-judge",
    ):
        expect(wide_admin_page.get_by_test_id(testid)).to_be_visible(timeout=30_000)

    # ---- ① 原文上下文：含表头、含竖线、**保留换行** ----
    raw = wide_admin_page.get_by_test_id("match-draft-detail-raw")
    expect(raw).to_contain_text("【表头】接口名 | 方法 | 变更类型 | 说明")
    expect(raw).to_contain_text("/file/recycle/list | POST | 新增")
    # **换行保留**：原文是逐行文本，渲染成一行就看不出列对应关系了。
    line_count = raw.evaluate(
        "el => el.querySelector('div[style*=\"pre-wrap\"]')?.innerText.split('\\n').length ?? 0"
    )
    assert line_count >= 3, f"原文应保留至少 3 行换行，实测 {line_count} 行"
    print(f"[断言] 原文保留换行：{line_count} 行 · 含表头与竖线")

    # ---- ② AI 段：补出来了 → 显示描述正文 ----
    ai = wide_admin_page.get_by_test_id("match-draft-detail-ai")
    expect(ai).to_contain_text("分页查询回收站文件列表")
    # **不是「原文照抄」**：AI 描述与原文里的接口名不同。
    expect(ai).not_to_contain_text("/file/recycle/list")

    # ---- ③ 判定理由 ----
    judge = wide_admin_page.get_by_test_id("match-draft-detail-judge")
    expect(judge).to_contain_text("基线里没有对应功能")

    shot(wide_admin_page, "ac428-three-sections", full_page=False)
    print("[断言] AC-428 前半：三段逐个可见 · 原文含表头与竖线 · AI 描述非原文照抄")


@pytest.mark.task("T257")
def test_ac_428_unavailable_ai_section_shows_warning_not_blank(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-428 后半：`ai_status='unavailable'` → AI 段是**橙色 Alert**，**不是空白**。

    **「不是空白」才是这条 AC 的核心**：spec §10 风险
    「JSON 信封解析失败 → 详情抽屉空白」——空白会让用户以为页面坏了。
    """
    ctx = _prepare_project(api, make_user)
    _open_drafts_tab(wide_admin_page, ctx["project"]["id"])

    wide_admin_page.get_by_test_id(
        f"match-draft-detail-{ctx['fallback_draft_id']}"
    ).click()

    expect(wide_admin_page.get_by_test_id("match-draft-detail-drawer")).to_be_visible(
        timeout=30_000
    )
    ai = wide_admin_page.get_by_test_id("match-draft-detail-ai")
    expect(ai).to_be_visible(timeout=30_000)

    # **兜底文案必须出现**
    expect(ai).to_contain_text(FALLBACK_TEXT)

    # **必须是 Alert 而不是纯文本**：断言 antd 的 warning 样式类
    alert = wide_admin_page.get_by_test_id("match-draft-detail-ai-unavailable")
    expect(alert).to_be_visible(timeout=30_000)
    classes = alert.get_attribute("class") or ""
    assert "ant-alert-warning" in classes, (
        f"兜底段应是**橙色 warning** Alert，实测 class={classes!r}"
    )
    print("[断言] AC-428 后半：unavailable → 橙色 Alert（ant-alert-warning）+ 兜底文案")

    shot(wide_admin_page, "ac428-unavailable-alert", full_page=False)


@pytest.mark.task("T257")
def test_ac_428_legacy_draft_detail_button_is_disabled_with_tooltip(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """存量草稿（**无 `source_match_result_id`**）→ 【详情】**禁用 + Tooltip**。

    **为什么要有这条**：15.5 之前建的草稿**没有原文上下文**，
    按钮可点但抽屉是空的——用户会以为功能坏了。
    """
    ctx = _prepare_project(api, make_user)
    _open_drafts_tab(wide_admin_page, ctx["project"]["id"])

    button = wide_admin_page.get_by_test_id(
        f"match-draft-detail-{ctx['legacy_draft_id']}"
    )
    expect(button).to_be_visible(timeout=30_000)
    expect(button).to_be_disabled()

    # **Tooltip 必须能弹出来**：antd 的 disabled 按钮不派发鼠标事件，
    # Tooltip 挂在外层 span 上（`specs/验证约定.md` §4.4.2）。
    button.hover()
    expect(wide_admin_page.locator(".ant-tooltip")).to_contain_text(
        "15.5 之前", timeout=10_000
    )
    print("[断言] 存量草稿：详情按钮 disabled + Tooltip 出「15.5 之前」")

    shot(wide_admin_page, "ac428-legacy-disabled", full_page=False)


@pytest.mark.task("T257")
def test_ac_428_closing_drawer_keeps_table_scroll_position(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**关闭抽屉后表格滚动位置不变**（抽屉不该把页面滚走）。

    **为什么断言这条**：抽屉是 `position: fixed`，打开时若抢走滚动位置，
    关闭后用户会「跳」回页面顶部——列表一长就找不到刚才看到的那一行了。
    """
    ctx = _prepare_project(api, make_user)
    _open_drafts_tab(wide_admin_page, ctx["project"]["id"])

    wide_admin_page.get_by_test_id(f"match-draft-detail-{ctx['full_draft_id']}").click()
    expect(wide_admin_page.get_by_test_id("match-draft-detail-drawer")).to_be_visible(
        timeout=30_000
    )

    scroll_before = wide_admin_page.evaluate("() => window.scrollY")

    wide_admin_page.keyboard.press("Escape")
    expect(wide_admin_page.get_by_test_id("match-draft-detail-drawer")).to_have_count(
        0, timeout=30_000
    )

    scroll_after = wide_admin_page.evaluate("() => window.scrollY")
    assert scroll_after == scroll_before, (
        f"关闭抽屉后页面滚动位置必须不变：{scroll_before} → {scroll_after}"
    )
    print(f"[断言] 关闭抽屉后滚动位置不变（scrollY={scroll_before}）")

    shot(wide_admin_page, "ac428-closed", full_page=False)
