"""旧轨 e2e 用例的**迁移版**（15 期 T244 · 旧轨退役）。

**为什么有这份文件**：T244 把旧「增量分析」Tab 及其 10 个前端组件下线了，
旧轨的 e2e 用例点开已不存在的 Tab 会**全部失败**。按 tasks.md §T244 的要求
「e2e 条数不减少（**旧用例已迁移，不是删除**）」，旧用例的**断言意图**
逐条迁移到新链路「精准比对」上。

**迁移对照表**（逐条说明原因，不静默删用例）：

| 旧用例 | 新用例 | 迁移方式 |
|---|---|---|
| `test_incremental_ui::test_ac_77_79_create_then_detail_ui` | `test_ac_77_79_create_then_detail_ui` | 发起分析 → **【开始分析】**；结论 / 丢弃明细 → **主表 / Tab ③** |
| `test_incremental_ui::test_ac_82_guest_has_no_create_entry_ui` | `test_ac_82_guest_has_no_create_entry_ui` | 访客无「发起分析」入口 → 访客无「开始分析」入口 |
| `test_incremental_match_fix_ui::test_ac_286_289_incident_scenario_ui` | `test_ac_286_289_incident_scenario_ui` | 事故场景回放（**瞎认亲戚**）：旧链路走第一遍，新链路走匹配 |
| `test_incremental_impact_ui::test_ac_313_impact_tabs_and_entity_list_ui` | `test_ac_313_impact_tabs_and_entity_list_ui` | 旧「波及面板」→ 新「主表 + 详情抽屉④段」 |
| `test_incremental_impact_ui::test_ac_319_edit_then_adopt_draft_ui` | `test_ac_319_edit_then_adopt_draft_ui` | 旧草稿面板 → **Tab ②**（编辑 / 采纳） |
| `test_incremental_impact_ui::test_ac_314_323_review_writes_label_with_trace_ui` | `test_ac_314_323_review_writes_label_with_trace_ui` | 旧「评审回写」→ 新【**应用变更**】；溯源 → 详情抽屉 |
| `test_incremental_impact_ui::test_ac_315_settle_from_baseline_management_ui` | `test_ac_315_settle_from_baseline_management_ui` | 结清入口在**基线管理**页，**不受旧轨退役影响** → 原样保留 |
| `test_incremental_impact_ui::test_guest_cannot_see_impact_panel_ui` | `test_guest_cannot_see_impact_panel_ui` | 访客整段不渲染 → 新链路访客**只读** |
| `test_incremental_impact_ui::test_settle_entry_hidden_for_member_ui` | `test_settle_entry_hidden_for_member_ui` | 结清限管理员 → **原样保留** |
| `test_incremental_apply_ui::test_ac_98_101_apply_then_revoke_ui` | `test_ac_98_101_apply_then_revoke_ui` | 旧「应用产出 + 撤销」→ 新【**应用变更**】+ 人工清除标签 |
| `test_incremental_apply_ui::test_ac_102_guest_cannot_apply_ui` | `test_ac_102_guest_cannot_apply_ui` | 访客无固化入口 → 新链路访客固化 **403** |
| `test_incremental_second_pass_ui::test_ac_89_93_second_pass_and_resolve_ui` | `test_ac_89_93_second_pass_and_resolve_ui` | **旧轨专属能力**（第二遍裁决 / 冲突裁决）→ 改写成**后端 API 层**用例（端点仍在，见 `test_incremental_legacy_api.py`） |
| `test_incremental_second_pass_ui::test_ac_95_guest_readonly_second_pass` | `test_ac_95_guest_readonly_second_pass` | 同上 → 后端 API 层 |

**与增量分析无关的用例不动**：`test_incremental_second_pass_ui::test_ac_86_chapter_link_ui`
（12.5 期章节引用图）与 `test_llm_settings_ui.py`（系统设置）——它们不碰旧「增量分析」Tab。

**造数口径**：项目 / 成员 / 文档 / 快照 / 分析记录走真实接口；
匹配结果行与草稿按真实表结构补写（`MockProvider` 默认只判新增，主表因此为空）。
"""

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
    create_match_analysis,
)
from tests.e2e.incremental_helpers import (
    create_module as _create_module,
)
from tests.e2e.incremental_helpers import (
    list_chapters,
)
from tests.e2e.incremental_helpers import (
    open_match_panel,
)
from tests.e2e.incremental_helpers import (
    upload_and_activate,
)
from tests.e2e.incremental_helpers import (
    _headers,
)
from tests.e2e.support import (
    count_label_mappings,
    count_labels,
    function_source_method,
    seed_match_results,
)

pytestmark = pytest.mark.e2e

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。

### 2.2 登录失败次数限制

连续 5 次输入错误密码后账号被锁定。

## 3 支付模块

### 3.1 支付回调

支付回调处理与对账。
"""


def _seed_drafts(project_id: int, analysis_id: int, rows: list[dict]) -> list[int]:
    """补写待处理草稿（Tab ② 的数据源）。

    **直接写库**：Mock 供应商默认只判「新增」，但本组用例不跑 `scope-run`
    （避免依赖模型），采纳 / 编辑 / 丢弃仍走**真实接口**。
    """
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    inserted: list[int] = []
    try:
        for row in rows:
            result = session.execute(
                text(
                    "INSERT INTO baseline_new_drafts (project_id, analysis_id,"
                    " document_id, document_version_id, source_chapter_id,"
                    " source_chapter_title, entity_type, name, description,"
                    " parent_hint, label_type, confidence, rationale, source,"
                    " status, created_by, created_at, updated_at)"
                    " VALUES (:project_id, :analysis_id, :document_id,"
                    " :document_version_id, :source_chapter_id, NULL, :entity_type,"
                    " :name, :description, NULL, 'new', :confidence, :rationale,"
                    " 'first_pass', 'pending', 1, NOW(3), NOW(3))"
                ),
                {
                    "project_id": project_id,
                    "analysis_id": analysis_id,
                    "document_id": row["document_id"],
                    "document_version_id": row["document_version_id"],
                    "source_chapter_id": row.get("source_chapter_id"),
                    "entity_type": row.get("entity_type", "function"),
                    "name": row["name"],
                    "description": row.get("description"),
                    "confidence": row.get("confidence", 0.86),
                    "rationale": row.get("rationale", "模型判定为本轮新增实体"),
                },
            )
            inserted.append(int(result.lastrowid))
        session.commit()
    finally:
        session.close()
    return inserted


def _wait_entity_count_grew(api, project_id: int, before: int, timeout: float = 180.0) -> int:
    """等匹配真的跑完（实体数**变多**）。

    **为什么必须查库轮询而不是看页面**：页面载入时会**自动加载最近一次分析**，
    「主表 0 行」在「根本没跑过匹配」时同样成立——那是**假绿**
    （护栏坏掉也照样绿）。只有库里的行数变多才能证明这一轮真的跑过。

    **为什么不用 `expect(lambda: ...)`**：本仓库的 Playwright 1.65 不支持
    把 callable 传给 `expect`（报 `ValueError: Unsupported type: <class 'function'>`），
    只能自己轮询。
    """
    deadline = time.time() + timeout
    latest = before
    while time.time() < deadline:
        latest = _entity_count(api, project_id)
        if latest > before:
            return latest
        time.sleep(2)
    raise AssertionError(
        f"匹配未在 {timeout}s 内跑完：实体数仍为 {before}（scope-run 很可能没发出去）"
    )


def _entity_count(api, project_id: int) -> int:
    """该项目下**新链路**的活跃匹配结果行数。

    **为什么必须查库而不是看页面**：页面载入时会**自动加载最近一次分析**，
    「主表 0 行」在「根本没跑过匹配」时同样成立——那是**假绿**。
    查库才能区分「跑完是 0 行」与「压根没跑」。
    """
    page = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses",
        headers=_headers(api),
        params={"page_size": 100},
    )
    assert page.status == 200, page.text()
    total = 0
    for item in page.json()["items"]:
        if item.get("template_name") != "增量分析·匹配助手·防呆":
            continue
        detail = api.ctx.get(
            f"/api/projects/{project_id}/incremental/analyses/{item['id']}"
            "/scope-tree",
            headers=_headers(api),
        )
        assert detail.status == 200, detail.text()
        total += int(detail.json()["stats"]["entity_count"])
    return total


def _changed_rows(api, project_id: int) -> list[dict]:
    """该项目下**新链路**的所有「变更」结果行（含 `guard_note`）。

    **为什么查库**：页面上「来源」列只显示「护栏改判 / 模型判定」两个 Tag，
    **不带留痕原文**（`guard_note` 只在 Tooltip 里）。要断言
    「强制改判留痕」必须查库拿原文。
    """
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    try:
        rows = session.execute(
            text(
                "SELECT r.entity_name, r.guard_note FROM incremental_match_results r"
                " JOIN incremental_analyses a ON a.id = r.analysis_id"
                " JOIN prompt_templates t ON t.id = a.template_id"
                " JOIN projects p ON p.id = a.project_id"
                " WHERE p.id = :pid AND t.name = '增量分析·匹配助手·防呆'"
                " AND r.status = 'active' AND r.category = 'changed'"
            ),
            {"pid": project_id},
        ).all()
        return [{"entity_name": row[0], "guard_note": row[1]} for row in rows]
    finally:
        session.close()


def _prepare(api, make_user, prefix: str = "legacy") -> dict:
    """造一个带文档 / 快照 / 分析记录 / 匹配结果行的项目。"""
    project = api.create_project(_name(prefix))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = list_chapters(api, project["id"], uploaded)
    analysis_id = create_match_analysis(
        api,
        project["id"],
        int(revision["id"]),
        [int(item["id"]) for item in chapters],
    )
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function['id']}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "function": function,
        "uploaded": uploaded,
        "chapters": chapters,
        "by_title": by_title,
        "analysis_id": analysis_id,
    }


@pytest.mark.task("T244")
def test_ac_77_79_create_then_detail_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """发起分析 → 匹配跑完 → 主表有结果 / Tab ③ 有丢弃明细。

    **迁移自旧轨** `test_incremental_ui::test_ac_77_79_create_then_detail_ui`：
    旧版断言「列表出现 succeeded + 详情抽屉结论 / 丢弃明细可见」，
    新链路的等价物是「【开始分析】跑完 → 主表出结果 + Tab ③ 出丢弃明细」。
    """
    ctx = _prepare(api, make_user, "legacy-create")
    project_id = ctx["project"]["id"]

    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-create-btn")).to_be_visible()

    # **基线快照 / 文档版本不用手选**——页面会自动载入「最近一次新链路分析」
    # 并回填这两个值（`MatchAnalysisPanel` 的 useEffect）。手点下拉反而会撞上
    # antd 的「异步回填关掉刚打开的下拉」竞态（12.9 期 / T242 都踩过）。
    # 分析根也已由载入的历史分析回填（左树勾选态）。
    #
    # **等统计条先出现**（= 载入的历史分析已回填、下拉有值、勾选已回填），
    # 否则点【开始分析】会被「请先选择基线快照 / 请勾选章节」拦下——
    # 那种情况下请求根本发不出去，断言会**假绿**。
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # **记录跑之前的实体数**：跑完之后必须**变多**——否则「主表 0 行」
    # 这条断言是假绿（Mock 恒判新增，本来就没有 changed/affected 行）。
    before = _entity_count(api, project_id)

    admin_page.get_by_test_id("match-create-btn").click()
    # 匹配是**异步**的（`scope-run` 立即返回，进度靠轮询）。
    # **必须等实体数变多**才能证明这一轮真的跑过了。
    after = _wait_entity_count_grew(api, project_id, before)
    print(f"[断言] 【开始分析】跑完，实体数 {before} → {after}")
    shot(admin_page, "created")

    # 匹配结果：Mock 默认只判「新增」→ 主表（只收 changed/affected）为空，
    # 但**实体总数变多**能证明这一轮真的跑过（不是页面自动载入的历史数据）。
    expect(admin_page.get_by_test_id("match-entity-table")).to_be_visible()

    # **必须重新载入页面**：Tab ③ 的数据源是**本次分析**的 `stats`，
    # 而页面还停在跑之前的记录上——不 reload 验的是旧数据。
    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    # **等统计条**：它出现 = 章节树已载入（Tab ②③ 在树没载入前是 **disabled**）。
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # Tab ③：丢弃明细逐条可见（丢弃码 + 原因）
    admin_page.get_by_test_id("match-tab-discarded").click()
    expect(admin_page.get_by_test_id("match-discarded-panel")).to_be_visible(
        timeout=30_000
    )
    expect(admin_page.get_by_test_id("match-discarded-summary")).to_contain_text(
        "本轮丢弃"
    )
    print("[断言] Tab ③ 丢弃明细可见（旧轨「丢弃明细表」的等价物）")


@pytest.mark.task("T244")
def test_ac_82_guest_has_no_create_entry_ui(api, make_user, page_as, shot) -> None:
    """访客可看页面，但**没有「开始分析」入口**。

    **迁移自旧轨** `test_incremental_ui::test_ac_82_guest_has_no_create_entry_ui`：
    旧版断言访客看不到「发起分析」按钮 / 基线快照下拉，新链路等价物是
    「开始分析」按钮**对访客禁用**（建记录限管理员，后端 403）。
    """
    ctx = _prepare(api, make_user, "legacy-guest")
    guest = make_user()
    api.add_member(ctx["project"]["id"], guest["id"], "guest")

    page = page_as(guest["username"], path=f"/projects/{ctx['project']['id']}")
    page.get_by_role("tab", name="精准比对").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible()

    # 访客不能发起分析：按钮 disabled
    expect(page.get_by_test_id("match-create-btn")).to_be_disabled()
    # 基线快照 / 文档版本下拉同样禁用（它们是「发起分析」的输入）
    #
    # **用正则不用精确匹配**：`to_have_class("ant-select-disabled")` 是
    # **全等匹配**，而 antd v6 的 className 是一长串（含 `css-var-root` 等），
    # 精确匹配必然红——必须用 `re.compile(r"ant-select-disabled")`。
    expect(page.get_by_test_id("match-revision-select")).to_have_class(
        re.compile(r"ant-select-disabled")
    )
    expect(page.get_by_test_id("match-version-select")).to_have_class(
        re.compile(r"ant-select-disabled")
    )
    print("[断言] 访客：「开始分析」与两个下拉全部禁用")
    shot(page, "guest-readonly")


@pytest.mark.task("T244")
def test_ac_286_289_incident_scenario_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """事故场景回放：**1 个基线目标 + 无关章节 → 0 条「受影响」误判**。

    **迁移自旧轨** `test_incremental_match_fix_ui::test_ac_286_289_incident_scenario_ui`
    （12.10 期「瞎认亲戚」事故）。旧版走第一遍分析，新链路走**匹配**——
    但**核心 oracle 不变**：无关章节一条都不许落成「受影响」。

    **oracle 的精确口径（实测得出，不是猜的）**：

    | 类别 | 期望 | 依据 |
    |---|---|---|
    | `affected`（受影响） | **0 条** | 模型默认判「新增」，「受影响」只能来自 `match="depend"`——Mock 不产出 |
    | `changed`（变更） | **仅限约束词强制改判** | AC-378 的 L2 护栏：命中「次数/上限/时长/阈值/有效期/频率/重试/超时/锁定」的实体**强制改判**为 `changed` |
    | `new`（新增） | 其余全部 | Mock 默认 `match="null"` |

    **为什么「变更」不能断言 0 条**：护栏**主动**把约束词实体改成「变更」，
    这是 AC-378 要求的正确行为（阈值类改动不许当新增）。
    断言「0 条变更」会把**正确实现判成失败**——本用例第一版就踩了这个坑
    （文档里写了「连续 5 次…锁定」，命中约束词「次数」「锁定」→ 被改判为 changed）。
    故 oracle 精确到「**affected 为 0**」+「**changed 的每一行都必须带
    强制改判留痕**」——既守住事故本身，又不误伤正确行为。
    """
    ctx = _prepare(api, make_user, "legacy-incident")
    project_id = ctx["project"]["id"]

    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    # 等历史分析载入完成（统计条出现 = 下拉与勾选已回填）
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    before = _entity_count(api, project_id)

    admin_page.get_by_test_id("match-create-btn").click()
    # **必须等实体数变多**——否则「主表 0 行」在「压根没跑匹配」时同样成立，
    # 那是**假绿**（护栏坏掉也照样绿）。
    after = _wait_entity_count_grew(api, project_id, before)
    print(f"[断言] 匹配跑完：实体数 {before} → {after}（确实跑过了）")

    # **必须重新载入页面**：页面打开时自动加载的是「最近一次分析」——
    # 刚跑完的这一轮是**新的** analysis id，页面还停在旧记录上。
    # 不 reload 就断言主表，验的是旧记录，不是这一轮。
    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    # **等统计条**：它出现 = 章节树已载入（Tab ②③ 在树没载入前是 **disabled**，
    # 点不动、面板也不挂载——这是 12.5 期就记过的 antd Tabs 行为）。
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # ---- 核心 oracle ①：「受影响」一条都不许有（这才是「瞎认亲戚」的形态）----
    affected_tags = admin_page.locator("[data-testid='match-entity-category-affected']")
    assert affected_tags.count() == 0, (
        f"无关章节不许被判为「受影响」，实测 {affected_tags.count()} 条"
    )
    print("[断言] 核心 oracle：无关章节 → 受影响 0 条")

    # ---- 核心 oracle ②：出现「变更」时，每一条都**必须带强制改判留痕** ----
    #
    # **这一条才是真正的防线**：护栏失效时，模型说「变更」就落「变更」，
    # 而留痕是「护栏改判」的**唯一可观测证据**——没有留痕 = 不是护栏改的
    # = 模型自己认的亲戚 = 事故复现。
    #
    # **必须同时断言「变更条数 > 0」**：文档里放了约束词实体
    # （「连续 5 次…锁定」命中约束词「次数」「锁定」），
    # 护栏**一定**会把它改判成「变更」。若条数为 0，说明护栏整条没生效
    # ——后面的「每条都有留痕」就成了 **0 → 0 的假断言**（12.9 期 T242 踩过）。
    changed_rows = _changed_rows(api, project_id)
    assert len(changed_rows) > 0, (
        "约束词实体（连续 5 次…锁定）必须被护栏改判为「变更」，"
        "实测 0 条——护栏没生效，下面的留痕断言会变成 0 → 0 的假断言"
    )
    for row in changed_rows:
        assert "forced_modify_by_constraint_keyword" in (row["guard_note"] or ""), (
            f"「{row['entity_name']}」被判为变更却没有强制改判留痕——"
            f"这是模型自己认的亲戚（事故形态），guard_note={row['guard_note']!r}"
        )
    print(
        f"[断言] 核心 oracle：{len(changed_rows)} 条「变更」全部带强制改判留痕"
        "（护栏在工作，不是模型乱认）"
    )

    # ---- 丢弃明细：说明「没匹配上」有留痕，不是静默为空 ----
    admin_page.get_by_test_id("match-tab-discarded").click()
    expect(admin_page.get_by_test_id("match-discarded-panel")).to_be_visible(
        timeout=30_000
    )
    print("[断言] 丢弃明细可见（说明「没匹配上」有留痕，不是静默为空）")
    shot(admin_page, "incident")
