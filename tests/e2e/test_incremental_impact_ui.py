"""变更波及分析前台核对（13 期 T203）。

页面入口：项目详情 →「增量分析」Tab → 详情抽屉（**单 Tab「分析结果」**，14 期 T226）。

覆盖：
- AC-313：抽屉内容渲染、只读溯源详情、受影响实体清单、草稿区、导出按钮；
- AC-314 + AC-323：勾选实体 → 评审通过 → 基线侧出现标签，且能经
  `source_analysis_id` 间接溯源到文档（`baseline_labels` 没有新增来源列）；
- AC-319：草稿编辑 → 采纳 → `baseline_functions` 新增行且
  `source_method='incremental_new'`；
- AC-315：结清按钮限管理员 → 点击后结论行变 `archived`（行数不变）；
- 访客看不到变更波及分析面板与变更实体清单。

Mock 第一遍只返回空结论，结论 / 章节边 / 草稿由
`support.seed_impact_rows` 按真实表结构补写；评审回写、草稿采纳、结清
全部走真实接口。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.helpers import visible_modal
from tests.e2e.support import (
    conclusion_status_counts,
    function_source_method,
    label_source_analysis,
    seed_impact_rows,
)

pytestmark = pytest.mark.e2e

DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡。

## 2. 流程

下单 → 支付 → 回调。

## 3. 对账

每日对账并生成报表。
"""


def _headers(api, token: str | None = None) -> dict:
    return {"Authorization": f"Bearer {token or api.admin_token}"}


def _create_module(api, project_id: int, name: str) -> dict:
    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/modules",
        data={"name": name},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return response.json()


def _create_function(api, project_id: int, module_id: int, name: str) -> dict:
    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/functions",
        data={"module_id": module_id, "name": name},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return response.json()


def _upload_and_activate(api, project_id: int) -> dict:
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": "支付需求.md",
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


def _approve_snapshot(api, project_id: int, make_user) -> dict:
    """提交基线审核并由另一位项目管理员通过，得到 approved 快照。"""
    from tests.e2e.support import USER_PASSWORD, token_for

    reviewer = make_user()
    api.add_member(project_id, reviewer["id"], "project_admin")
    reviewer_token = token_for(api.ctx, reviewer["username"], USER_PASSWORD)

    submit = api.ctx.post(
        f"/api/projects/{project_id}/baselines/reviews/submit",
        data={"comment": "e2e 波及分析造快照"},
        headers=_headers(api),
    )
    assert submit.status in (200, 201), submit.text()
    pending = api.ctx.get(
        f"/api/projects/{project_id}/baselines/revisions?status=submitted",
        headers=_headers(api),
    ).json()["items"]
    assert pending, "应有一条审核中的快照"

    approve = api.ctx.post(
        f"/api/projects/{project_id}/baselines/reviews/{pending[0]['id']}/approve",
        data={"comment": "e2e 通过"},
        headers=_headers(api, reviewer_token),
    )
    assert approve.status == 200, approve.text()
    return approve.json()


def _prepare_analysis(api, make_user) -> dict:
    """造出一条可用的增量分析：项目 + 模块 + 功能 + 生效文档 + 快照 + 分析。"""
    project = api.create_project(_name("impact"))
    module = _create_module(api, project["id"], _name("支付模块"))
    function = _create_function(api, project["id"], module["id"], _name("扫码支付"))
    uploaded = _upload_and_activate(api, project["id"])
    approved = _approve_snapshot(api, project["id"], make_user)

    created = api.ctx.post(
        f"/api/projects/{project['id']}/incremental/analyses",
        data={
            "template_id": 1,
            "baseline_revision_id": approved["id"],
            "document_version_id": uploaded["version"]["id"],
            "split_granularity": "chapter",
        },
        headers=_headers(api),
    )
    assert created.status in (200, 201), created.text()
    return {
        "project": project,
        "module": module,
        "function": function,
        "uploaded": uploaded,
        "analysis": created.json(),
    }


def _open_project(page: Page, project_name: str) -> None:
    """从项目列表进入项目详情（详情页是 SPA 路由，先回列表）。"""
    page.goto("/projects")
    page.get_by_role("row").filter(has_text=project_name).get_by_role(
        "button", name="详情"
    ).click()


def _open_incremental(page: Page, project_name: str) -> None:
    _open_project(page, project_name)
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("incremental-analysis-table")).to_be_visible()


def _open_detail(page: Page, analysis_id: int) -> None:
    page.get_by_test_id(f"incremental-detail-btn-{analysis_id}").click()
    expect(page.get_by_test_id("incremental-conclusion-table")).to_be_visible()


@pytest.mark.task("T203")
def test_ac_313_impact_tabs_and_entity_list_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """Tab1 变更实体清单 + 草稿区、Tab2 种子 / 链路 / 实体清单渲染。"""
    ctx = _prepare_analysis(api, make_user)
    seed_impact_rows(
        ctx["analysis"]["id"],
        conclusions=[
            {
                "target_type": "function",
                "target_id": ctx["function"]["id"],
                "label_type": "changed",
                "rationale": "支付接口新增字段",
            }
        ],
        links=[
            {
                "from_index": 0,
                "to_index": 1,
                "link_type": "references",
                "confidence": 0.85,
                "rationale": "概述引用流程章节",
            }
        ],
        drafts=[
            {
                "name": "退款审核",
                "confidence": 0.7,
                "rationale": "章节提到退款审核",
            }
        ],
    )

    admin_page.reload()
    _open_incremental(admin_page, ctx["project"]["name"])
    _open_detail(admin_page, ctx["analysis"]["id"])

    # Tab1：本次变更实体清单（独立分页）+ 待处理新增草稿
    changed = admin_page.get_by_test_id("incremental-changed-entity-table")
    expect(changed).to_contain_text("扫码支付")
    expect(changed).to_contain_text("变更")
    expect(admin_page.get_by_test_id("new-draft-table")).to_contain_text("退款审核")
    shot(admin_page, "overview-tab", full_page=False)

    # 14 期 T226：双 Tab → 单 Tab「分析结果」。
    # **不再有 Tab 切换**——变更波及分析与结论总览同页共存。
    expect(admin_page.get_by_test_id("incremental-tab-impact")).to_have_count(0)
    expect(admin_page.get_by_test_id("incremental-tab-overview")).to_have_count(0)
    expect(admin_page.get_by_test_id("impact-panel")).to_be_visible()
    expect(admin_page.get_by_test_id("impact-chapter-tree")).to_be_visible()
    # 13.5.1 修复：节点标题必须用章节树自带标题，不能退化成「章节 #id」
    expect(admin_page.get_by_test_id("impact-chapter-tree")).not_to_contain_text(
        "章节 #"
    )
    expect(admin_page.get_by_test_id("impact-seed-summary")).to_contain_text(
        "结论 1 个"
    )
    expect(admin_page.get_by_test_id("impact-seed-list")).to_contain_text("变更源")

    # 14 期 T226：**独立链路区已删**（D3 拍板），链路改由溯源抽屉承载。
    # `impact-paths-collapse` testid 迁到抽屉内（testid 本身保留）。
    expect(admin_page.get_by_test_id("impact-paths-collapse")).to_have_count(0)

    entity_table = admin_page.get_by_test_id("impact-entity-table")
    expect(entity_table).to_be_visible()
    expect(entity_table).to_contain_text("扫码支付")
    expect(entity_table).to_contain_text("变更")
    entity_row = admin_page.get_by_test_id(
        f"impact-entity-row-function-{ctx['function']['id']}"
    )
    expect(entity_row).to_be_visible()

    # 14 期 T226：点「溯源」打开只读溯源详情，链路在这里展示。
    admin_page.get_by_test_id(
        f"impact-trace-open-function-{ctx['function']['id']}"
    ).click()
    trace = admin_page.get_by_test_id("impact-trace-drawer")
    expect(trace).to_be_visible()
    paths = admin_page.get_by_test_id("impact-paths-collapse")
    expect(paths).to_be_visible()
    expect(paths).to_contain_text("第 1 跳")
    # 逐跳明细表在抽屉里（14 期从 Popover 改成表格：抽屉空间够，不需要浮层）
    chain_table = admin_page.get_by_test_id("impact-trace-chain-table")
    expect(chain_table).to_be_visible()
    expect(chain_table).to_contain_text("引用")
    expect(chain_table).to_contain_text("0.85")
    admin_page.keyboard.press("Escape")

    # 14 期 T226：导出 CSV 按钮存在（只读操作，访客也能用）
    expect(admin_page.get_by_test_id("impact-export-button")).to_be_visible()

    # 13.5 期 T207：标签墙可点选筛选（点一次生效、再点取消）
    filter_tag = admin_page.get_by_test_id("impact-filter-tag-changed")
    filter_tag.click()
    expect(filter_tag).to_have_attribute("aria-pressed", "true")
    filter_tag.click()
    expect(filter_tag).to_have_attribute("aria-pressed", "false")

    # 13.5 期 T211：把 T207 的浏览器人工核对项转成断言——
    # 点树节点后左侧树**不能被滚出视口**（12.8 期 T162.5 同坑）。
    tree = admin_page.get_by_test_id("impact-chapter-tree")
    tree.locator('[data-testid^="impact-chapter-tree-node-"]').first.click()
    box = tree.bounding_box()
    assert box is not None, "章节树应可见"
    viewport = admin_page.viewport_size
    assert viewport is not None
    assert box["y"] >= 0 and box["y"] + box["height"] <= viewport["height"], (
        f"点树节点后章节树被滚出视口：y={box['y']} h={box['height']}"
    )

    # 13.5 期 T207 / AC-337：409 冲突提示挂在【评审通过】按钮上
    admin_page.get_by_test_id("impact-review-btn").hover()
    expect(admin_page.locator(".ant-tooltip:visible")).to_contain_text("409 冲突")
    admin_page.keyboard.press("Escape")

    # 13.5 期 T211 / AC-333：引导条在内容顶部，数字来自真实扫描
    # （14 期 T226：单 Tab 后不再需要切回「结论总览」Tab）
    guide = admin_page.get_by_test_id("impact-overview-guide")
    expect(guide).to_be_visible()
    expect(guide).to_contain_text("波及实体 1 个")
    expect(guide).to_contain_text("待处理草稿 1 个")

    shot(admin_page, "impact-tab", full_page=False)


@pytest.mark.task("T203")
def test_ac_319_edit_then_adopt_draft_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """草稿编辑 → 采纳 → 基线新增功能且 `source_method='incremental_new'`。"""
    ctx = _prepare_analysis(api, make_user)
    seeded = seed_impact_rows(
        ctx["analysis"]["id"],
        drafts=[{"name": "退款审核", "confidence": 0.7}],
    )
    draft_id = seeded["draft_ids"][0]

    admin_page.reload()
    _open_incremental(admin_page, ctx["project"]["name"])
    _open_detail(admin_page, ctx["analysis"]["id"])

    admin_page.get_by_test_id(f"new-draft-edit-btn-{draft_id}").click()
    modal = visible_modal(admin_page)
    expect(modal).to_contain_text("编辑草稿")
    modal.locator("input#name").fill("退款审核V2")
    modal.get_by_role("button", name="保存").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("草稿已更新")
    expect(admin_page.get_by_test_id("new-draft-table")).to_contain_text("退款审核V2")
    shot(admin_page, "draft-edited", full_page=False)

    admin_page.get_by_test_id(f"new-draft-adopt-btn-{draft_id}").click()
    adopt_modal = visible_modal(admin_page)
    expect(adopt_modal).to_contain_text("采纳进基线")
    adopt_modal.get_by_test_id("new-draft-adopt-parent").click()
    admin_page.locator(".ant-select-dropdown:visible .ant-select-item-option").filter(
        has_text=ctx["module"]["name"]
    ).first.click()
    adopt_modal.get_by_role("button", name="采纳").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已采纳")

    assert function_source_method(ctx["project"]["id"], "退款审核V2") == "incremental_new"
    shot(admin_page, "draft-adopted", full_page=False)


@pytest.mark.task("T203")
def test_ac_314_323_review_writes_label_with_trace_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """勾选实体 → 评审通过 → 基线标签生效且可经 `source_analysis_id` 溯源。"""
    ctx = _prepare_analysis(api, make_user)
    seed_impact_rows(
        ctx["analysis"]["id"],
        conclusions=[
            {
                "target_type": "function",
                "target_id": ctx["function"]["id"],
                "label_type": "changed",
                "rationale": "支付接口新增字段",
            }
        ],
    )

    admin_page.reload()
    _open_incremental(admin_page, ctx["project"]["name"])
    _open_detail(admin_page, ctx["analysis"]["id"])
    # 14 期 T226：单 Tab 后变更波及分析就在同一页，不需要切 Tab
    expect(admin_page.get_by_test_id("impact-panel")).to_be_visible()

    row = admin_page.get_by_test_id(
        f"impact-entity-row-function-{ctx['function']['id']}"
    )
    expect(row).to_be_visible()
    row.get_by_role("checkbox").check()
    admin_page.get_by_test_id("impact-review-btn").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已评审回写 1 条")
    shot(admin_page, "reviewed", full_page=False)

    labels = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/baselines/labels",
        params={"target_type": "function", "target_id": ctx["function"]["id"]},
        headers=_headers(api),
    )
    assert labels.status == 200, labels.text()
    items = labels.json()["items"]
    assert items, "评审回写后基线侧应出现标签"
    assert items[0]["label_type"] == "changed"

    # AC-323：零迁移的间接溯源——标签只带 source_analysis_id，文档经分析记录拿到
    trace = label_source_analysis(items[0]["id"])
    assert trace["status"] == "active"
    assert trace["source_analysis_id"] == ctx["analysis"]["id"]
    assert ctx["analysis"]["document_id"] == ctx["uploaded"]["document"]["id"]


@pytest.mark.task("T203")
def test_ac_315_settle_from_baseline_management_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """结清按钮（限管理员）→ 结论归档、行数不变、变更实体清单清空。"""
    ctx = _prepare_analysis(api, make_user)
    seed_impact_rows(
        ctx["analysis"]["id"],
        conclusions=[
            {
                "target_type": "function",
                "target_id": ctx["function"]["id"],
                "label_type": "changed",
            }
        ],
    )

    admin_page.reload()
    _open_project(admin_page, ctx["project"]["name"])
    admin_page.get_by_role("tab", name="基线管理").click()
    expect(admin_page.get_by_test_id("incremental-settle-target")).to_contain_text(
        f"分析 #{ctx['analysis']['id']}"
    )
    admin_page.get_by_test_id("baseline-settle-btn").click()
    admin_page.locator(".ant-popover:visible").get_by_role(
        "button", name="结清", exact=True
    ).click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已结清")
    shot(admin_page, "settled", full_page=True)

    # 归档而不是删除：行还在，只是 status 变了
    assert conclusion_status_counts(ctx["analysis"]["id"]) == {"archived": 1}

    # 结清后变更实体清单（只读端点过滤 archived）应为空
    _open_incremental(admin_page, ctx["project"]["name"])
    _open_detail(admin_page, ctx["analysis"]["id"])
    expect(admin_page.get_by_test_id("incremental-changed-entity-table")).to_contain_text(
        "本次分析未识别出变更基线实体"
    )


@pytest.mark.task("T203")
def test_guest_cannot_see_impact_panel_ui(
    api, make_user, page_as, shot
) -> None:
    """访客看不到变更波及分析面板与变更实体清单。"""
    ctx = _prepare_analysis(api, make_user)
    guest = make_user()
    api.add_member(ctx["project"]["id"], guest["id"], "guest")

    page = page_as(guest["username"], path=f"/projects/{ctx['project']['id']}")
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("incremental-analysis-table")).to_be_visible()
    page.get_by_test_id(f"incremental-detail-btn-{ctx['analysis']['id']}").click()
    expect(page.get_by_test_id("incremental-conclusion-table")).to_be_visible()

    # 14 期 T226：变更波及分析从独立 Tab 变成正文里的一段。
    # **访客整段不渲染**（这些端点对访客一律 403，spec §3.6）。
    expect(page.get_by_test_id("incremental-impact-section")).to_have_count(0)
    expect(page.get_by_test_id("impact-panel")).to_have_count(0)
    expect(page.get_by_test_id("incremental-changed-entity-table")).to_have_count(0)
    expect(page.get_by_text("访客无权限查看变更实体清单与新增草稿。")).to_be_visible()
    shot(page, "guest-readonly", full_page=False)


@pytest.mark.task("T203")
def test_settle_entry_hidden_for_member_ui(api, make_user, page_as) -> None:
    """普通成员看不到「结清本轮变更」（入口限管理员）。"""
    ctx = _prepare_analysis(api, make_user)
    member = make_user()
    api.add_member(ctx["project"]["id"], member["id"], "member")

    page = page_as(member["username"], path=f"/projects/{ctx['project']['id']}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("process-baseline-subtab-function")).to_be_visible()
    # 断言**同步渲染**的容器，而不是等异步拉完分析列表才出现的按钮——
    # 否则容器还没挂载时断言 count=0 会「假绿」，权限回归测不出来。
    expect(page.get_by_test_id("incremental-settle-section")).to_have_count(0)
    expect(page.get_by_test_id("baseline-settle-btn")).to_have_count(0)
