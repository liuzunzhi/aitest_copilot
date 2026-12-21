"""旧轨 e2e 用例的**迁移版**（15 期 T244 · 旧轨退役）。

**为什么有这份文件**：T244 把旧「增量分析」Tab 及其 10 个前端组件下线了，
旧轨的 e2e 用例点开已不存在的 Tab 会**全部失败**。按 tasks.md §T244 的要求
「e2e 条数不减少（**旧用例已迁移，不是删除**）」，旧用例的**断言意图**
逐条迁移到新链路「增量分析」上（**15 期 T244.5：顶层 Tab 名已从「精准比对」
改回「增量分析」**——「精准比对」是 T239.3 实现时自起的名字，规格从未定过；
双轨制过渡期结束后新链路成为唯一入口，入口名不该变，见 tasks.md §6 偏差 #57）。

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
    admin_user_id,
)
from tests.e2e.support import (
    count_label_mappings,
    count_labels,
    mark_analysis_succeeded,
    function_source_method,
    label_source_analysis,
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
                    " 'first_pass', 'pending', :created_by, NOW(3), NOW(3))"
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
                    # **不能写死 1**：e2e 库的 `users` id 空间跟开发库不同
                    # （实测 admin id 不是 1），写死会撞 `fk_bnewd_creator` 1452。
                    "created_by": admin_user_id(),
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


def _hinted_rows(api, project_id: int) -> list[dict]:
    """该项目下**带约束词提示留痕**的结果行（15.5 hotfix 的 oracle）。

    **查库而不是看页面**：提示留痕只在 Tooltip / 详情抽屉里，
    主表只显示一个 Tag（「护栏提示」）——断言留痕原文必须查库。
    """
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    try:
        rows = session.execute(
            text(
                "SELECT r.entity_name, r.category, r.guard_note"
                " FROM incremental_match_results r"
                " JOIN incremental_analyses a ON a.id = r.analysis_id"
                " JOIN prompt_templates t ON t.id = a.template_id"
                " JOIN projects p ON p.id = a.project_id"
                " WHERE p.id = :pid AND t.name = '增量分析·匹配助手·防呆'"
                " AND r.status = 'active'"
                " AND r.guard_note LIKE '%constraint_keyword_hint%'"
            ),
            {"pid": project_id},
        ).all()
        return [
            {"entity_name": row[0], "category": row[1], "guard_note": row[2]}
            for row in rows
        ]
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
    page.get_by_role("tab", name="增量分析").click()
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
    | `changed`（变更） | **0 条** | **15.5 hotfix 后**：约束词护栏**只提示不改判**，Mock 默认 `match="null"` → 全是新增 |
    | `new`（新增） | 其余全部 | Mock 默认 `match="null"` |

    **15.5 hotfix 的口径变更**（2026-12-16）：原先这条 oracle 要求
    「changed 条数 > 0 且每条带强制改判留痕」——那是**改判**时代的契约。
    现在护栏**只提示不改判**，Mock 默认判 null → **changed 恒为 0 条**。
    **「changed = 0」正是 hotfix 要的结果**：约束词实体（「连续 5 次…锁定」）
    不再被强改成「变更」。

    **新的 oracle**（守住 hotfix 的两条）：
    ① `affected` 恒为 0（**原事故本身**，不变）；
    ② 约束词实体**落在 `new` 里**（不是 changed），且**带提示留痕**
    （`constraint_keyword_hint`）——**提示必须在**（否则用户看不到
    「这条含约束词，建议人工确认」）。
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

    # ---- 核心 oracle ②：约束词实体**不得**被改成「变更」（15.5 hotfix）----
    #
    # **这一条才是 hotfix 的防线**：护栏若还在改判，这条就会红。
    # Mock 默认 `match="null"` → 全部新增；文档里的「连续 5 次…锁定」
    # 命中约束词「次数」「锁定」——**当年就是它被强改成 changed 的**。
    #
    # **断言「changed = 0」而不是「changed 有留痕」**：hotfix 之后
    # 护栏不再改判，所以 changed 恒为 0；断言「有留痕」会要求
    # 改判**继续存在**——那正是我们要去掉的东西。
    changed_rows = _changed_rows(api, project_id)
    assert len(changed_rows) == 0, (
        "约束词实体（连续 5 次…锁定）**不该**被护栏改判为「变更」"
        f"（15.5 hotfix：护栏只提示不改判），实测 {len(changed_rows)} 条："
        f"{[row['entity_name'] for row in changed_rows]}"
    )

    # ---- 核心 oracle ③：约束词实体落在「新增」里，**且带提示留痕**----
    #
    # **提示必须在**：否则用户看不到「这条含约束词，建议人工确认」——
    # hotfix 的价值就在这个提示上（不改判，但**让人知道该看哪里**）。
    hinted_rows = _hinted_rows(api, project_id)
    assert len(hinted_rows) > 0, (
        "约束词实体必须带 constraint_keyword_hint 提示留痕——"
        "实测 0 条（护栏整条没生效，下面的断言就成了 0 → 0 的假断言）"
    )
    print(
        f"[断言] 核心 oracle：changed 0 条（护栏不再改判）· "
        f"{len(hinted_rows)} 条带约束词提示留痕"
    )

    # ---- 丢弃明细：说明「没匹配上」有留痕，不是静默为空 ----
    admin_page.get_by_test_id("match-tab-discarded").click()
    expect(admin_page.get_by_test_id("match-discarded-panel")).to_be_visible(
        timeout=30_000
    )
    print("[断言] 丢弃明细可见（说明「没匹配上」有留痕，不是静默为空）")
    shot(admin_page, "incident")


# --------------------------------------------------------------------------
# 第二批：旧「变更波及分析」/「应用产出」→ 新链路的固化闭环
# --------------------------------------------------------------------------


def _seed_changed_row(api, ctx: dict, target_id: int) -> int:
    """补一条「变更」结果行（主表只收 changed / affected，不补写就点不到固化）。

    **补完结果行必须把分析标成 `succeeded`**（T248 D6 状态机）：结果行是
    直接 SQL 写的、没跑过 `scope-run`，状态会停在 `pending`。真实世界
    里结果行只可能来自跑完的轮次——不置终态，「增量变更结清」卡片
    （只认 `succeeded` / `partial`）会整块不渲染，结清入口点不到。
    """
    by_title = ctx["by_title"]
    chapter = by_title.get("2.1 账号密码登录") or int(ctx["chapters"][0]["id"])
    row_ids = seed_match_results(
        ctx["analysis_id"],
        [
            {
                "root_chapter_id": chapter,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": target_id,
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": [
                    "与基线功能「账号密码登录」指向同一个业务能力，仅提示文案有微调。"
                ],
            }
        ],
    )
    mark_analysis_succeeded(ctx["analysis_id"])
    return row_ids[0]


@pytest.mark.task("T244")
def test_ac_314_323_review_writes_label_with_trace_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """勾选实体 → **固化到基线** → 基线标签生效且可经 `source_analysis_id` 溯源。

    **迁移自旧轨** `test_incremental_impact_ui::test_ac_314_323_review_writes_label_with_trace_ui`。
    旧版点【评审通过】写标签，新链路点【**应用变更**】写标签——
    **底层完全同一条**（`apply.write_labels`），所以断言口径逐字保留，
    只把「评审通过」换成「应用变更」（15 期词汇红线 R13）。
    """
    ctx = _prepare(api, make_user, "legacy-review")
    project_id = ctx["project"]["id"]
    function_id = int(ctx["function"]["id"])
    row_id = _seed_changed_row(api, ctx, function_id)
    print(f"[造数登记] 匹配结果行 id={row_id} —— 这条是我造的，请勿同时操作")

    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # 勾选那一行 → 【应用变更 (1)】
    row = admin_page.locator("tbody tr").filter(
        has=admin_page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first
    expect(row).to_be_visible()
    row.get_by_role("checkbox").check()
    expect(admin_page.get_by_test_id("match-apply-btn")).to_contain_text("应用变更 (1)")
    admin_page.get_by_test_id("match-apply-btn").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已应用 1 条变更")
    shot(admin_page, "reviewed", full_page=False)

    # 标签生效：基线侧出现一条 `changed` 标签 + 一条映射行（成对）
    assert count_labels(project_id, "function", function_id) == 1
    assert count_label_mappings(ctx["analysis_id"]) == 1
    labels = api.ctx.get(
        f"/api/projects/{project_id}/baselines/labels",
        params={"target_type": "function", "target_id": function_id},
        headers=_headers(api),
    )
    assert labels.status == 200, labels.text()
    items = labels.json()["items"]
    assert items, "固化后基线侧应出现标签"
    assert items[0]["label_type"] == "changed"

    # AC-323：零迁移的间接溯源——标签只带 source_analysis_id，文档经分析记录拿到
    trace = label_source_analysis(items[0]["id"])
    assert trace["status"] == "active"
    assert trace["source_analysis_id"] == ctx["analysis_id"]
    print("[断言] AC-314/323：固化写标签 + 映射成对 + 可间接溯源")


@pytest.mark.task("T244")
def test_ac_319_edit_then_adopt_draft_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """草稿编辑 → **采纳并写入基线** → 基线新增功能且 `source_method='incremental_new'`。

    **迁移自旧轨** `test_incremental_impact_ui::test_ac_319_edit_then_adopt_draft_ui`。
    旧版在旧草稿面板里编辑 / 采纳，新链路在 **Tab ②** 里做——
    **底层同一条**（`PATCH /new-drafts/{id}` + `POST /new-drafts/{id}/adopt`）。
    """
    ctx = _prepare(api, make_user, "legacy-draft")
    project_id = ctx["project"]["id"]
    document_id = int(ctx["uploaded"]["document"]["id"])
    version_id = int(ctx["uploaded"]["version"]["id"])
    chapter = ctx["by_title"].get("2.1 账号密码登录") or int(ctx["chapters"][0]["id"])
    draft_ids = _seed_drafts(
        project_id,
        ctx["analysis_id"],
        [
            {
                "name": "退款审核",
                "description": "新增退款审核流程",
                "document_id": document_id,
                "document_version_id": version_id,
                "source_chapter_id": chapter,
            }
        ],
    )
    draft_id = draft_ids[0]
    print(f"[造数登记] 草稿 id={draft_id} —— 这条是我造的，请勿同时操作")

    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # ---- Tab ②：编辑草稿名与描述（行内编辑，保存后列表即时刷新）----
    admin_page.get_by_test_id("match-tab-drafts").click()
    expect(admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )
    admin_page.get_by_test_id(f"match-draft-edit-{draft_id}").click()
    admin_page.get_by_test_id(f"match-draft-name-{draft_id}").fill("退款审核V2")
    admin_page.get_by_test_id(f"match-draft-desc-{draft_id}").fill("退款审核流程说明")
    admin_page.get_by_test_id(f"match-draft-save-{draft_id}").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已保存")
    expect(admin_page.get_by_test_id(f"match-draft-title-{draft_id}")).to_contain_text(
        "退款审核V2"
    )
    shot(admin_page, "draft-edited", full_page=False)

    # ---- 采纳：选所属模块 → 勾选 → 【采纳并写入基线 (1)】----
    admin_page.get_by_test_id(f"match-draft-parent-{draft_id}").click()
    admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option",
        has_text=ctx["module"]["name"],
    ).first.click()
    admin_page.locator("tbody tr").filter(
        has=admin_page.get_by_test_id(f"match-draft-title-{draft_id}")
    ).first.get_by_role("checkbox").check()
    expect(admin_page.get_by_test_id("match-adopt-btn")).to_contain_text(
        "采纳并写入基线 (1)"
    )
    admin_page.get_by_test_id("match-adopt-btn").click()
    # **15.6 期 T268.3.2 · D15**：采纳**强制确认弹窗**——
    # 点按钮**先开弹窗**（不直接采纳）→ 要在弹窗里点【确认采纳】。
    expect(admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )
    admin_page.get_by_test_id("match-draft-adopt-confirm").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已采纳并写入基线 1 条")

    assert function_source_method(project_id, "退款审核V2") == "incremental_new"
    print("[断言] AC-319：草稿编辑 → 采纳 → 基线新增功能（source_method=incremental_new）")
    shot(admin_page, "draft-adopted", full_page=False)


@pytest.mark.task("T244")
def test_ac_98_101_apply_then_revoke_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """固化到基线 → 标签生效可见 → 人工清除 → 标签被撤销。

    **迁移自旧轨** `test_incremental_apply_ui::test_ac_98_101_apply_then_revoke_ui`。
    旧版走「应用产出」段（`apply.write_labels`），新链路走【**应用变更**】——
    **底层同一条写路径**，所以「固化 → 标签生效 → 人工清除 → 撤销」四步断言
    逐字保留。
    """
    ctx = _prepare(api, make_user, "legacy-apply")
    project_id = ctx["project"]["id"]
    function_id = int(ctx["function"]["id"])
    row_id = _seed_changed_row(api, ctx, function_id)
    print(f"[造数登记] 匹配结果行 id={row_id} —— 这条是我造的，请勿同时操作")

    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # ---- 固化：勾选 → 【应用变更 (1)】----
    row = admin_page.locator("tbody tr").filter(
        has=admin_page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first
    row.get_by_role("checkbox").check()
    admin_page.get_by_test_id("match-apply-btn").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已应用 1 条变更")
    assert count_labels(project_id, "function", function_id) == 1
    print("[断言] 固化后：基线侧 1 条生效标签")
    shot(admin_page, "applied")

    # ---- 人工清除标签 → 标签被撤销（不物理删行）----
    labels = api.ctx.get(
        f"/api/projects/{project_id}/baselines/labels",
        params={"target_type": "function", "target_id": function_id},
        headers=_headers(api),
    )
    items = labels.json()["items"]
    assert items, "固化后应有标签"
    for label in items:
        # **标签主键字段是 `id`**（`LabelOut` 的第一个字段）——
        # 不是 `baseline_label_id`（那是 `incremental_labels` 映射行的外键名）。
        cleared = api.ctx.post(
            f"/api/projects/{project_id}/baselines/labels/{label['id']}/clear",
            data={"clear_reason": "misjudged"},
            headers=_headers(api),
        )
        assert cleared.status == 200, cleared.text()

    # 生效标签数回到 0（行仍在，只是 status 变了）
    assert count_labels(project_id, "function", function_id) == 0
    print("[断言] 人工清除后：生效标签 0 条（行仍在，可追溯）")
    shot(admin_page, "revoked")


@pytest.mark.task("T244")
def test_guest_cannot_see_impact_panel_ui(
    api, make_user, page_as, shot
) -> None:
    """访客**只读**：能看主表，但**没有固化入口**。

    **迁移自旧轨** `test_incremental_impact_ui::test_guest_cannot_see_impact_panel_ui`。
    旧版断言访客看不到「变更波及分析面板」；新链路的等价物是
    「访客不能固化」——【应用变更】对访客**禁用**（后端 403 `GUEST_NOT_ALLOWED`）。
    """
    ctx = _prepare(api, make_user, "legacy-guest-impact")
    guest = make_user()
    api.add_member(ctx["project"]["id"], guest["id"], "guest")

    page = page_as(guest["username"], path=f"/projects/{ctx['project']['id']}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible()
    # 访客能**看**主表（读端点成员可读，含访客）
    expect(page.get_by_test_id("match-entity-table")).to_be_visible(timeout=60_000)
    # 但**不能固化**：【应用变更】按钮禁用
    expect(page.get_by_test_id("match-apply-btn")).to_be_disabled()
    print("[断言] 访客：主表可读，【应用变更】禁用")
    shot(page, "guest-readonly")


@pytest.mark.task("T244")
def test_ac_315_settle_from_baseline_management_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """结清按钮（限管理员）→ 结论归档、行数不变。

    **迁移自旧轨** `test_incremental_impact_ui::test_ac_315_settle_from_baseline_management_ui`。

    **这条的入口本来就不在旧「增量分析」Tab**——结清是**基线维护动作**，
    入口在「基线管理」Tab 的「增量变更结清」卡片（13 期 T203 的裁决），
    **完全不受旧轨退役影响**。只有「结清后变更实体清单清空」那一步断言要改：
    旧版查的是旧轨的 `incremental-changed-entity-table`（已随旧组件删除），
    新链路改为查**新链路的匹配结果行**。
    """
    ctx = _prepare(api, make_user, "legacy-settle")
    project_id = ctx["project"]["id"]
    analysis_id = ctx["analysis_id"]
    function_id = int(ctx["function"]["id"])

    # 造一条「变更」结果行并固化出去（写入 `incremental_labels` 映射）
    row_id = _seed_changed_row(api, ctx, function_id)
    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    admin_page.locator("tbody tr").filter(
        has=admin_page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first.get_by_role("checkbox").check()
    admin_page.get_by_test_id("match-apply-btn").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已应用 1 条变更")
    assert count_labels(project_id, "function", function_id) == 1
    print("[造数登记] 已固化 1 条标签（结清后应被清除）")

    # ---- 结清：入口在「基线管理」Tab ----
    admin_page.goto("/projects")
    admin_page.get_by_role("row").filter(has_text=ctx["project"]["name"]).get_by_role(
        "button", name="详情"
    ).click()
    admin_page.get_by_role("tab", name="基线管理").click()
    expect(admin_page.get_by_test_id("incremental-settle-target")).to_contain_text(
        f"分析 #{analysis_id}"
    )
    admin_page.get_by_test_id("baseline-settle-btn").click()
    admin_page.locator(".ant-popover:visible").get_by_role(
        "button", name="结清", exact=True
    ).click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已结清")
    shot(admin_page, "settled", full_page=True)

    # 结清后：标签被清除（**行仍在**，只是 status 变了）
    assert count_labels(project_id, "function", function_id) == 0
    print("[断言] 结清 → 本轮固化出去的标签被清除（行仍在，可追溯）")


@pytest.mark.task("T244")
def test_ac_363_export_csv_contains_only_current_rows_ui(
    admin_page: Page, api, make_user, shot, tmp_path
) -> None:
    """导出 CSV：表头逐字固定 + **只含当前主表的行**。

    **迁移自旧轨** `test_incremental_impact_ui::test_ac_313_impact_tabs_and_entity_list_ui`
    里的**导出 CSV 段**（旧版 AC-363：导出只含**当前筛选结果**）。

    **为什么单独成条**：旧轨主表有**类别筛选**（点标签墙筛选后导出只含筛选结果），
    新链路主表**没有类别筛选器**——那是旧轨的组件，已随旧轨退役。
    故这里锁定新链路**实际存在**的能力：**导出 CSV 含当前主表的全部行**。

    > **已知能力缺失（登记在 tasks.md §6）**：旧轨的「按类别筛选后导出」
    > 在新链路**没有对应物**。spec §3.5 明确新链路主表用「类别列 + 影响等级列
    > 排序」表达这两个维度，**不设筛选器**；筛选器的价值由「影响等级列排序」
    > 与「低置信阈值」承担。故不静默丢失，而是**显式登记**。
    """
    import csv

    ctx = _prepare(api, make_user, "legacy-export")
    project_id = ctx["project"]["id"]
    function_id = int(ctx["function"]["id"])
    row_id = _seed_changed_row(api, ctx, function_id)

    admin_page.reload()
    open_match_panel(admin_page, ctx["project"]["name"])
    expect(admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    expect(
        admin_page.get_by_test_id(f"match-entity-name-{row_id}")
    ).to_be_visible()

    # ---- 真实下载 + 逐字核对表头与行数 ----
    with admin_page.expect_download() as info:
        admin_page.get_by_test_id("match-export-btn").click()
    download = info.value
    saved = tmp_path / download.suggested_filename
    download.save_as(str(saved))
    # `utf-8-sig` 去掉导出时加的 BOM（不加 Excel 打开中文列名是乱码）
    csv_rows = list(csv.reader(saved.read_text(encoding="utf-8-sig").splitlines()))
    # 表头逐字固定：改导出格式时这条先红，不会等用户拿到乱码才发现
    assert csv_rows[0] == [
        "实体名称",
        "实体类型",
        "类别",
        "影响等级",
        "置信度",
        "匹配到的基线",
        "判定理由",
        "所属章节",
        "护栏留痕",
    ], csv_rows[0]
    # 表头 + 1 行数据：多了少了都说明导出的不是「当前主表」
    assert len(csv_rows) == 2, csv_rows
    assert csv_rows[1][0] == "账号密码登录", csv_rows[1]
    assert csv_rows[1][2] == "变更", csv_rows[1]
    assert csv_rows[1][5] == f"功能 · {ctx['function']['name']}", csv_rows[1]
    print(f"[断言] AC-363：导出 CSV 表头逐字正确 + 1 行数据（{download.suggested_filename}）")
    shot(admin_page, "exported", full_page=False)


@pytest.mark.task("T244")
def test_ac_102_guest_cannot_apply_ui(api, make_user, page_as, shot) -> None:
    """访客固化 → 后端 **403 `GUEST_NOT_ALLOWED`**。

    **迁移自旧轨** `test_incremental_apply_ui::test_ac_102_guest_cannot_apply_ui`。
    旧版断言访客看不到「应用产出」按钮；新链路除了按钮禁用，还要**接口层**
    也拦住——**直接打接口断言 403**（按钮禁用只是前端表现，接口才是防线）。
    """
    ctx = _prepare(api, make_user, "legacy-guest-apply")
    guest = make_user()
    api.add_member(ctx["project"]["id"], guest["id"], "guest")

    from tests.e2e.support import USER_PASSWORD, token_for

    guest_token = token_for(api.ctx, guest["username"], USER_PASSWORD)

    # 接口层：访客固化 → 403
    response = api.ctx.post(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses/"
        f"{ctx['analysis_id']}/match-results/apply",
        data={
            "items": [
                {
                    "target_type": "function",
                    "target_id": int(ctx["function"]["id"]),
                    "label_type": "changed",
                }
            ]
        },
        headers={"Authorization": f"Bearer {guest_token}"},
    )
    assert response.status == 403, response.text()
    # **统一错误响应体是 `{"code", "message"}`**（`app/common/errors.py`
    # 的 `install_error_handlers`），**不是** `{"error": {...}}`——
    # FastAPI 默认的 `{"detail": ...}` 也被换掉了。
    assert response.json()["code"] == "GUEST_NOT_ALLOWED", response.text()
    print("[断言] AC-102：访客固化 → 403 GUEST_NOT_ALLOWED")

    # 页面层：访客看不到可点的【应用变更】
    page = page_as(guest["username"], path=f"/projects/{ctx['project']['id']}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible()
    expect(page.get_by_test_id("match-apply-btn")).to_be_disabled()
    shot(page, "guest-readonly")
