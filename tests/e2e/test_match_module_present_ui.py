"""新增实体「所属模块」呈现（16 期 T280 · AC-462 / AC-463）。

覆盖：

- **AC-463 行内预填**：有 AI 建议名的 function 行，行内下拉**默认显示**建议名（干净名）；
- **AC-462 干净名 + 独立 Tag**：option label 不含「（将新建）」，「新建」/「AI 推导」
  是**两个独立 `Tag`**（行内 + 采纳弹窗都一样）；
- **输入性**：有 AI 建议的行**仍可改选**已有模块、**可手输**新模块名（不锁输入、
  不因有 AI 建议加 disabled）；无 AI 建议的 function 行默认空白、仍可手输；
- **N1**：`feature_point` 行维持 `disabled`（不放开）；
- **落库口径不变**（15.6 期 D15）：行内只改 state，落库仍只走采纳弹窗。

造数口径：项目 / 文档 / 快照 / 分析记录走真实接口；草稿行按真实表结构补写
（`_seed_draft`，可带 `parent_module_name` + `module_name_source='ai_suggested'`）。
"""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.incremental_helpers import (
    approve_snapshot as _approve_snapshot,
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

pytestmark = pytest.mark.e2e

VIEWPORT = {"width": 1680, "height": 950}

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。
"""


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（表格 + 下拉 + 弹窗同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(api, make_user, *, prefix: str = "module-present") -> dict:
    """造一个带文档 / 快照 / 分析记录 / 基线模块（登录模块）的项目。"""
    project = api.create_project(_name(prefix))
    module = _create_module(api, project["id"], "登录模块")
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
        f" · 分析 id={analysis_id} · 模块 id={module['id']}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "uploaded": uploaded,
        "analysis_id": analysis_id,
    }


def _seed_draft(
    ctx: dict,
    *,
    name: str,
    entity_type: str = "function",
    module_name: str | None = None,
    module_name_source: str | None = None,
    description: str = "模型判定为本轮新增实体",
) -> int:
    """补一条待处理草稿（按真实表结构写 `baseline_new_drafts`）。"""
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    try:
        result = session.execute(
            text(
                "INSERT INTO baseline_new_drafts (project_id, analysis_id, document_id,"
                " document_version_id, entity_type, name, description,"
                " parent_module_name, module_name_source, label_type, confidence,"
                " rationale, source, status, created_by, created_at, updated_at)"
                " VALUES (:project_id, :analysis_id, :document_id, :document_version_id,"
                " :entity_type, :name, :description, :module_name, :module_name_source,"
                " 'new', 0.86, '模型判定为本轮新增实体', 'first_pass', 'pending',"
                " :created_by, NOW(3), NOW(3))"
            ),
            {
                "project_id": ctx["project"]["id"],
                "analysis_id": ctx["analysis_id"],
                "document_id": int(ctx["uploaded"]["document"]["id"]),
                "document_version_id": int(ctx["uploaded"]["version"]["id"]),
                "entity_type": entity_type,
                "name": name,
                "description": description,
                "module_name": module_name,
                "module_name_source": module_name_source,
                "created_by": _admin_user_id(),
            },
        )
        session.commit()
        return int(result.lastrowid)
    finally:
        session.close()


def _open_drafts_tab(page: Page, project_name: str) -> None:
    """进「增量分析」面板 → Tab ②「新增实体」。"""
    _open_match_panel(page, project_name)
    expect(page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)
    page.get_by_test_id("match-tab-drafts").click()
    expect(page.get_by_test_id("match-drafts-panel")).to_be_visible(timeout=30_000)


def _check_draft_row(page: Page, draft_id: int) -> None:
    """勾选草稿那一行。"""
    row = page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-draft-title-{draft_id}")
    ).first
    row.get_by_role("checkbox").check()


def _draft_row(api, ctx: dict, draft_id: int) -> dict:
    """草稿行（读真实接口）。"""
    response = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses/"
        f"{ctx['analysis_id']}/new-drafts?page_size=200",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    for item in response.json()["items"]:
        if int(item["id"]) == draft_id:
            return item
    raise AssertionError(f"草稿 {draft_id} 不在返回列表里")


# ---------------------------------------------------------------- AC-463 行内预填 + 输入性


@pytest.mark.task("T280")
def test_t280_ac_463_inline_prefill_and_input_clarification(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """行内预填（AC-463）+ 输入性澄清（有建议仍可改选 / 手输；无建议空白可手输；功能点禁用）。"""
    ctx = _prepare(api, make_user)
    ai_id = _seed_draft(
        ctx,
        name="文件共享",
        module_name="文件共享",
        module_name_source="ai_suggested",
    )
    plain_id = _seed_draft(ctx, name="传输层强制")
    point_id = _seed_draft(ctx, name="传输层强制-细节", entity_type="feature_point")
    print(
        f"[造数登记] 草稿 id：AI 建议={ai_id} · 无 AI 建议={plain_id}"
        f" · 功能点={point_id}（AI 建议模块名=文件共享）"
    )

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])

    # ---- 3a 有 AI 建议的 function 行：默认显示建议名（干净名 + Tag）----
    ai_select = wide_admin_page.get_by_test_id(f"match-draft-parent-{ai_id}")
    expect(ai_select).not_to_have_class(re.compile(r"ant-select-disabled"))
    expect(ai_select).to_contain_text("文件共享")
    expect(ai_select).not_to_contain_text("（将新建）")
    # **Tag 限在 Select 内部定位**：下拉展开时选项里也有一份同名 label（同一个 testid）
    ai_tags = ai_select.get_by_test_id(f"match-draft-parent-tag-{ai_id}")
    expect(ai_tags).to_be_visible()
    expect(ai_tags).to_contain_text("新建")
    expect(ai_tags).to_contain_text("AI 推导")
    print("[断言] AC-463：行内下拉默认显示 AI 建议名（干净名 + 新建 / AI 推导 两个 Tag）")
    shot(wide_admin_page, "ac-463-inline-prefill")

    # ---- 3b 无 AI 建议的 function 行：默认空白，仍可手输 ----
    plain_select = wide_admin_page.get_by_test_id(f"match-draft-parent-{plain_id}")
    expect(plain_select).to_contain_text("选择或输入模块名")
    expect(
        plain_select.get_by_test_id(f"match-draft-parent-tag-{plain_id}")
    ).to_have_count(0)
    plain_select.click()
    plain_select.locator("input").fill("账单管理")
    expect(plain_select).to_contain_text("账单管理")
    expect(
        plain_select.get_by_test_id(f"match-draft-parent-tag-{plain_id}")
    ).to_contain_text("新建")
    print("[断言] 无 AI 建议的 function 行：默认空白，仍可手输新模块名（标新建 Tag）")

    # ---- 3c feature_point 行：维持 disabled（N1：不放开）----
    point_select = wide_admin_page.get_by_test_id(f"match-draft-parent-{point_id}")
    expect(point_select).to_have_class(re.compile(r"ant-select-disabled"))
    print("[断言] N1：feature_point 行的所属模块下拉维持 disabled")

    # ---- 3a 有 AI 建议的行：仍可改选基线已有模块（预填不锁输入）----
    ai_select.click()
    wide_admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="登录模块"
    ).first.click()
    expect(ai_select).to_contain_text("登录模块")
    expect(
        ai_select.get_by_test_id(f"match-draft-parent-tag-{ai_id}")
    ).to_have_count(0)
    print("[断言] 有 AI 建议的行仍可改选基线已有模块（改选后新建 / AI 推导 Tag 消失）")

    # ---- 3a 有 AI 建议的行：仍可手输新模块名 ----
    ai_select.click()
    ai_select.locator("input").fill("文件共享二期")
    expect(ai_select).to_contain_text("文件共享二期")
    expect(
        ai_select.get_by_test_id(f"match-draft-parent-tag-{ai_id}")
    ).to_contain_text("新建")
    print("[断言] 有 AI 建议的行仍可手输新模块名（预填只是默认值，不锁输入）")
    wide_admin_page.mouse.move(5, 5)
    shot(wide_admin_page, "ac-463-inline-after-edit")

    # ---- 落库口径不变：行内只改 state，草稿行原样（仍 pending）----
    ai_row = _draft_row(api, ctx, ai_id)
    assert ai_row["status"] == "pending", ai_row["status"]
    assert ai_row["parent_module_name"] == "文件共享", ai_row["parent_module_name"]
    plain_row = _draft_row(api, ctx, plain_id)
    assert plain_row["status"] == "pending", plain_row["status"]
    assert plain_row["parent_module_name"] is None, plain_row["parent_module_name"]
    print("[断言] 落库口径不变：行内只改 state（草稿行仍 pending、parent_module_name 未变）")


# ---------------------------------------------------------------- AC-462 行内下拉


@pytest.mark.task("T280")
def test_t280_ac_462_inline_option_clean_label_and_independent_tags(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """行内下拉：AI 建议项 label 干净（无「（将新建）」），「新建」「AI 推导」是两个独立 Tag。"""
    ctx = _prepare(api, make_user, prefix="module-present-drop")
    draft_id = _seed_draft(
        ctx,
        name="文件共享",
        module_name="文件共享",
        module_name_source="ai_suggested",
    )
    print(f"[造数登记] 草稿 id={draft_id}（AI 建议模块名=文件共享）")

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])

    select = wide_admin_page.get_by_test_id(f"match-draft-parent-{draft_id}")
    select.click()
    dropdown = wide_admin_page.locator(".ant-select-dropdown:visible")
    expect(dropdown).to_be_visible()

    option = dropdown.locator(".ant-select-item-option").filter(has_text="文件共享")
    expect(option).to_have_count(1)
    label_text = option.first.inner_text()
    assert "（将新建）" not in label_text, f"option label 不该带后缀：{label_text!r}"
    expect(option.first.locator(".ant-tag")).to_have_count(2)
    tags = {text.strip() for text in option.first.locator(".ant-tag").all_inner_texts()}
    assert tags == {"新建", "AI 推导"}, f"应是两个独立 Tag：{tags}"
    print(f"[断言] AC-462：AI 建议项 label 干净（{label_text.splitlines()[0]!r}）+ 两个独立 Tag {tags}")
    # 等 antd 下拉展开动画结束再截图（否则可能截到 opacity 0 的中间帧）
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "ac-462-inline-dropdown", full_page=False)

    # 基线已有模块的选项：干净名、无 Tag
    existing = dropdown.locator(".ant-select-item-option").filter(has_text="登录模块")
    expect(existing).to_have_count(1)
    assert "（将新建）" not in existing.first.inner_text()
    expect(existing.first.locator(".ant-tag")).to_have_count(0)

    # 选中 AI 建议项 → 显示值也是干净名 + Tag
    option.first.click()
    expect(select).to_contain_text("文件共享")
    expect(select).not_to_contain_text("（将新建）")
    expect(
        select.get_by_test_id(f"match-draft-parent-tag-{draft_id}")
    ).to_contain_text("AI 推导")
    print("[断言] 选中后显示值：干净名 + 独立 Tag（无「（将新建）」）")


# ---------------------------------------------------------------- AC-462 采纳弹窗


@pytest.mark.task("T280")
def test_t280_ac_462_adopt_modal_clean_name_and_tags(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """采纳弹窗：模块名干净 + 两个独立 Tag；灰字升级为独立 Tag；采纳落库仍走弹窗。"""
    ctx = _prepare(api, make_user, prefix="module-present-modal")
    draft_id = _seed_draft(
        ctx,
        name="文件共享",
        module_name="文件共享",
        module_name_source="ai_suggested",
    )
    print(f"[造数登记] 草稿 id={draft_id}（AI 建议模块名=文件共享）")

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    modal = wide_admin_page.get_by_test_id("match-draft-adopt-modal")
    expect(modal).to_be_visible(timeout=30_000)

    # ---- 模块名干净 + 两个独立 Tag ----
    module_select = wide_admin_page.get_by_test_id(
        f"match-draft-adopt-module-{draft_id}"
    )
    expect(module_select).to_contain_text("文件共享")
    expect(module_select).not_to_contain_text("（将新建）")
    tag_box = wide_admin_page.get_by_test_id(f"match-draft-adopt-module-tag-{draft_id}")
    expect(tag_box).to_be_visible()
    tags = {text.strip() for text in tag_box.locator(".ant-tag").all_inner_texts()}
    assert tags == {"新建", "AI 推导"}, f"应是两个独立 Tag：{tags}"

    # ---- 灰字已升级为独立 Tag（既有 testid 保留）----
    ai_tag = wide_admin_page.get_by_test_id("match-draft-module-ai-suggested")
    expect(ai_tag).to_be_visible()
    expect(ai_tag).to_contain_text("AI 推导")
    wide_admin_page.wait_for_timeout(500)
    shot(wide_admin_page, "ac-462-modal", full_page=False)

    # ---- 下拉展开：AI 建议项 label 干净 + 两个独立 Tag ----
    module_select.click()
    dropdown = wide_admin_page.locator(".ant-select-dropdown:visible")
    expect(dropdown).to_be_visible()
    option = dropdown.locator(".ant-select-item-option").filter(has_text="文件共享")
    expect(option).to_have_count(1)
    assert "（将新建）" not in option.first.inner_text()
    expect(option.first.locator(".ant-tag")).to_have_count(2)
    # 等 antd 下拉展开动画结束再截图（否则可能截到 opacity 0 的中间帧）
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "ac-462-modal-dropdown", full_page=False)
    option.first.click()

    # ---- 确认采纳：落库仍走弹窗（同名新模块自动建出来）----
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已采纳并写入基线 1 条", timeout=60_000
    )
    modules = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/baselines/modules?page_size=200",
        headers=_headers(api),
    ).json()["items"]
    assert any(item["name"] == "文件共享" for item in modules), [
        item["name"] for item in modules
    ]
    print("[断言] AC-462：弹窗模块名干净 + 独立 Tag；确认采纳后新建「文件共享」模块并落库")
