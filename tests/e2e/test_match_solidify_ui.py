"""新链路固化闭环前台核对（15 期 T242 · AC-388 / AC-389 / AC-390 / AC-391）。

页面入口：项目详情 →「增量分析」Tab（**15 期 T244.5：顶层 Tab 名已从
「精准比对」改回「增量分析」**，见 tasks.md §6 偏差 #57）。

覆盖四件事：

1. **AC-388 / AC-389**：勾选主表的 `changed` / `affected` 行 → 点【应用变更 (N)】
   → `baseline_labels` 各有一条**生效**标签，且 `incremental_labels` 各有一条
   **映射行**（标签与映射成对出现，缺一就是游离标签）；
2. **持久化**：固化成功后**刷新页面**，标签**仍在**（不是只在内存里）；
3. **AC-390**：重复点【应用变更】→ **409** 且页面提示**逐字**包含
   「本批未写入任何标签」，且**本批零新增**——**含同批里那条不冲突的行**
   （这才是「整批原子」的真正含义：不是「冲突那条没进去、其它几条进去了」）；
4. **AC-391**：Tab ②【采纳并写入基线 (N)】→ 基线里出现新实体
   （`source_method='incremental_new'`）、草稿状态 `adopted`、写 `new` 标签。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 匹配结果行按真实表结构补写（`MockProvider` 默认只判新增，主表一行都没有）；
- 固化 / 采纳 **走真实端点**，不断言「造出来的数据」——只断言端点写出的结果。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
    admin_user_id as _admin_user_id,
)
from tests.e2e.support import (
    count_label_mappings,
    count_labels,
    function_source_method,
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

# 主表 8 列 + 提示条同屏核对，默认 1280 视口下截图会裁到列边缘。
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
    """更宽的已登录页面（主表 8 列 + 提示条同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录 / 匹配结果行的项目。

    **两个基线功能**是刻意的：`账号密码登录` 先被固化（冲突源），
    `登录失败次数限制` 只在第二批里出现——它与冲突行同批，
    用来验证「整批原子」时它**也**没有写进去。
    """
    project = api.create_project(_name("match-solidify"))
    module = _create_module(api, project["id"], "登录模块")
    function_x = _create_function(api, project["id"], module["id"], "账号密码登录")
    function_y = _create_function(api, project["id"], module["id"], "登录失败次数限制")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [int(item["id"]) for item in chapters]
    )

    chapter_login = by_title.get("2.1 账号密码登录") or int(chapters[3]["id"])
    chapter_limit = by_title.get("2.2 登录失败次数限制") or int(chapters[4]["id"])
    # **行 id 顺序刻意如此**：row_y（不冲突）在前、row_x（冲突）在后。
    # 写标签按行 id 顺序处理，所以第二批里 row_y 先写、row_x 后冲突——
    # 若实现没有整批回滚，row_y 的标签会留在库里，断言就会红。
    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": chapter_limit,
                "entity_name": "登录失败次数限制",
                "matched_target_type": "function",
                "matched_target_id": int(function_y["id"]),
                "category": "changed",
                "impact_level": "medium",
                "confidence": 0.81,
                "reasons": ["阈值调整属规则变更：失败次数上限由 3 次改为 5 次。"],
            },
            {
                "root_chapter_id": chapter_login,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function_x["id"]),
                "category": "changed",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能「账号密码登录」指向同一个业务能力，仅提示文案有微调。"],
            },
        ],
    )
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function_x['id']} / {function_y['id']}"
        f" · 结果行 id={row_ids} —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "function_x": function_x,
        "function_y": function_y,
        "uploaded": uploaded,
        "chapters": chapters,
        "by_title": by_title,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _select_row(page: Page, row_id: int) -> None:
    """勾选主表的一行（点行首复选框）。"""
    row = page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first
    row.get_by_role("checkbox").check()


def _seed_draft(ctx: dict, name: str, chapter_id: int) -> int:
    """补一条待处理草稿（Tab ② 的数据源），采纳仍走真实接口。"""
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    try:
        row = session.execute(
            text("SELECT title FROM document_chapters WHERE id = :id"),
            {"id": chapter_id},
        ).first()
        result = session.execute(
            text(
                "INSERT INTO baseline_new_drafts (project_id, analysis_id, document_id,"
                " document_version_id, source_chapter_id, source_chapter_title,"
                " entity_type, name, description, label_type, confidence, rationale,"
                " source, status, created_by, created_at, updated_at)"
                " VALUES (:project_id, :analysis_id, :document_id, :document_version_id,"
                " :source_chapter_id, :source_chapter_title, 'function', :name, :description,"
                " 'new', 0.86, '模型判定为本轮新增实体', 'first_pass', 'pending',"
                " :created_by, NOW(3), NOW(3))"
            ),
            {
                "project_id": ctx["project"]["id"],
                "analysis_id": ctx["analysis_id"],
                "document_id": int(ctx["uploaded"]["document"]["id"]),
                "document_version_id": int(ctx["uploaded"]["version"]["id"]),
                "source_chapter_id": chapter_id,
                "source_chapter_title": row[0] if row else None,
                "name": name,
                "description": "新增扫码登录方式",
                "created_by": _admin_user_id(),
            },
        )
        session.commit()
        return int(result.lastrowid)
    finally:
        session.close()


@pytest.mark.task("T242")
def test_match_solidify_apply_persists_and_409_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """固化全链路：应用变更 → 标签生效 → 刷新仍在 → 重复点 409 且整批零写入。"""
    ctx = _prepare(api, make_user)
    project_id = ctx["project"]["id"]
    function_x_id = int(ctx["function_x"]["id"])
    function_y_id = int(ctx["function_y"]["id"])
    row_y, row_x = ctx["row_ids"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )

    # ---- 第一批：只固化冲突源那一行 → 标签生效 ----
    _select_row(wide_admin_page, row_x)
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
    expect(apply_btn).to_contain_text("应用变更 (1)")
    shot(wide_admin_page, "t242-apply-before")

    apply_btn.click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已应用 1 条变更", timeout=60_000
    )

    # ---- AC-388：生效标签 + 映射行成对出现 ----
    assert count_labels(project_id, "function", function_x_id) == 1
    assert count_label_mappings(ctx["analysis_id"]) == 1
    print("[断言] AC-388：标签 1 条 + 映射 1 行（成对）")
    shot(wide_admin_page, "t242-apply-success")

    # ---- 持久化：刷新后标签仍在（不是只在内存里）----
    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    assert count_labels(project_id, "function", function_x_id) == 1, "刷新后标签应仍在"
    # **接口侧**也读得到（不是只有数据库有）
    labels = api.ctx.get(
        f"/api/projects/{project_id}/baselines/labels"
        f"?target_type=function&target_id={function_x_id}&status=active",
        headers=_headers(api),
    ).json()["items"]
    assert len(labels) == 1, labels
    assert labels[0]["label_type"] == "changed"
    print("[断言] 持久化：刷新后标签仍在（DB + 接口各 1 条 changed）")

    # ---- AC-390：重复点【应用变更】→ 409 + 逐字提示 + **整批零写入** ----
    # 同批里带上**不冲突**的 row_y：它是「本批未写入任何标签」的真正考据。
    _select_row(wide_admin_page, row_y)
    _select_row(wide_admin_page, row_x)
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
    expect(apply_btn).to_contain_text("应用变更 (2)")
    apply_btn.click()

    message = wide_admin_page.locator(".ant-message")
    expect(message).to_contain_text("本批未写入任何标签", timeout=60_000)
    # 逐字核对 spec §6.3 的完整文案
    expect(message).to_contain_text(
        "该实体在同一基线版本下已有同类型标签，本批未写入任何标签，请先到基线管理清除后重试。"
    )
    shot(wide_admin_page, "t242-apply-409")

    # **整批原子**：冲突行与**同批不冲突行**都没有写进去
    assert count_labels(project_id, "function", function_x_id) == 1, "409 后标签数必须不变"
    assert (
        count_labels(project_id, "function", function_y_id) == 0
    ), "同批不冲突的行也必须回滚（整批原子，不是部分成功）"
    assert count_label_mappings(ctx["analysis_id"]) == 1, "409 后映射数必须不变"
    print("[断言] AC-390：409 后标签 1 条 / 映射 1 行；同批的 row_y 标签数 0（本批未写入任何标签）")

    # **接口侧也必须是 409**（页面提示不能自说自话）
    conflict = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{ctx['analysis_id']}"
        "/match-results/apply",
        data={
            "items": [
                {
                    "target_type": "function",
                    "target_id": function_x_id,
                    "label_type": "changed",
                }
            ]
        },
        headers=_headers(api),
    )
    assert conflict.status == 409, conflict.text()
    assert conflict.json()["code"] == "DUPLICATE_LABEL"
    print("[断言] 接口侧同样返回 409 DUPLICATE_LABEL")


@pytest.mark.task("T242")
def test_match_solidify_adopt_new_entity_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """Tab ② 采纳：草稿 → 基线新实体（incremental_new）+ new 标签 + 状态 adopted。"""
    ctx = _prepare(api, make_user)
    project_id = ctx["project"]["id"]
    chapter_id = ctx["by_title"].get("2.1 账号密码登录") or int(ctx["chapters"][3]["id"])
    draft_id = _seed_draft(ctx, "扫码登录", chapter_id)
    print(
        f"[造数登记] 项目 id={project_id} · 分析 id={ctx['analysis_id']}"
        f" · 草稿 id={draft_id} —— 这几条是我造的，请勿同时操作"
    )

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    wide_admin_page.get_by_test_id("match-tab-drafts").click()
    expect(wide_admin_page.get_by_test_id("match-drafts-panel")).to_be_visible(
        timeout=30_000
    )
    expect(wide_admin_page.get_by_test_id(f"match-draft-title-{draft_id}")).to_contain_text(
        "扫码登录"
    )

    # 选所属模块（功能草稿缺父级 → 400 ADOPT_TARGET_INVALID）
    wide_admin_page.get_by_test_id(f"match-draft-parent-{draft_id}").click()
    wide_admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="登录模块"
    ).first.click()

    row = wide_admin_page.locator("tbody tr").filter(
        has=wide_admin_page.get_by_test_id(f"match-draft-title-{draft_id}")
    ).first
    row.get_by_role("checkbox").check()
    adopt = wide_admin_page.get_by_test_id("match-adopt-btn")
    expect(adopt).to_contain_text("采纳并写入基线 (1)")
    shot(wide_admin_page, "t242-adopt-before")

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
    # 18 期 T302 / AC-515：顶部回执 + 已采纳行保留可见（D-6 改断言不删用例）
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-receipt")).to_contain_text(
        "已采纳 1 条 / 失败 0 条"
    )
    expect(wide_admin_page.get_by_test_id(f"match-draft-title-{draft_id}")).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id(f"match-draft-adopted-{draft_id}")
    ).to_contain_text("已采纳")
    shot(wide_admin_page, "t242-adopt-done")

    # AC-391：基线里出现新实体（source_method=incremental_new）+ 草稿 adopted
    assert function_source_method(project_id, "扫码登录") == "incremental_new"
    adopted = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{ctx['analysis_id']}"
        "/new-drafts?status=adopted",
        headers=_headers(api),
    ).json()["items"]
    assert any(item["id"] == draft_id for item in adopted), adopted

    # 采纳写的是 `new` 标签（不是 changed / affected）
    new_entity_id = next(
        item["adopted_entity_id"] for item in adopted if item["id"] == draft_id
    )
    labels = api.ctx.get(
        f"/api/projects/{project_id}/baselines/labels"
        f"?target_type=function&target_id={new_entity_id}&status=active",
        headers=_headers(api),
    ).json()["items"]
    assert len(labels) == 1, labels
    assert labels[0]["label_type"] == "new", labels
    print("[断言] AC-391：新实体 source_method=incremental_new + new 标签 + 草稿 adopted")


@pytest.mark.task("T242")
def test_match_solidify_legacy_page_filters_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-398 收口（**15 期 T244 后**）：`GET /analyses` 仍含新链路记录（后端零改动），
    且「增量分析」是**唯一**增量分析入口。"""
    ctx = _prepare(api, make_user)
    project_id = ctx["project"]["id"]

    # 接口侧：仍含新链路记录（后端零改动）
    items = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses", headers=_headers(api)
    ).json()["items"]
    matched = [item for item in items if item["id"] == ctx["analysis_id"]]
    assert matched, "GET /analyses 必须仍含新链路记录"
    assert matched[0]["template_name"] == "增量分析·匹配助手·防呆"

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-panel")).to_be_visible()

    # 页面侧：旧轨退役后**只剩一个入口**（旧轨的「增量分析」Tab 已下线，
    # 它的 `template_name` 过滤补丁也随之消失——见 tasks.md §T244）。
    #
    # **15 期 T244.5**：新链路的顶层 Tab 名从「精准比对」**改回「增量分析」**
    # （「精准比对」是 T239.3 实现时自起的名字，规格从未定过；双轨制过渡期
    # 结束后新链路成为唯一入口，入口名不该变——见 tasks.md §6 偏差 #57）。
    # 判据随之翻转：「增量分析」存在且**只有 1 个**。
    top_tabs = wide_admin_page.get_by_role("tablist").first.get_by_role("tab")
    expect(top_tabs).to_have_count(8)
    expect(wide_admin_page.get_by_role("tab", name="增量分析")).to_have_count(1)
    print("[断言] AC-398：GET /analyses 仍含新链路 + 「增量分析」是唯一入口")
    shot(wide_admin_page, "t242-legacy-filter")
