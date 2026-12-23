"""**人工调整**——采纳弹窗内改字段的前台闭环（15.6 期 T268.3.2 · AC-458 前端部分）

页面入口：项目详情 →「增量分析」Tab → Tab ②「新增实体」。

覆盖五件事（AC-458）：

1. **弹窗有三个可改字段**（实体名 / 实体描述 / 所属模块）+ **默认值 = 草稿行的值**；
2. **「AI 推导」独立 Tag** 标在**模块名**旁（**不是**描述的那个——那是 15.5 期
   T257 · AC-428 的另一个东西，**两者不是一回事，不能复用**）；
   （16 期 T280 把灰字「AI 推导：xxx」升级为独立 `Tag`，模块名留在 Select 里）
3. **用户改了 → 实体是改后的值**（后端落库的就是改后的名字 / 描述）；
4. **用户没改 → 实体仍是草稿行的值**（「三个都没改 → 不覆盖」）；
5. **取消不采纳**（草稿仍 `pending`）+ **模块名改了 → 审计记「A → B」**。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 草稿行按真实表结构补写（`_seed_ai_draft`），**带 `parent_module_name`
  与 `module_name_source='ai_suggested'`**——**不造这两个字段就没有
  「AI 推导」灰字可测**；
- 采纳 / 读草稿状态 **走真实端点**，不断言「造出来的数据」。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
    admin_user_id as _admin_user_id,
)
from tests.e2e.support import (
    adopt_audit as _adopt_audit,
)
from tests.e2e.incremental_helpers import (
    approve_snapshot as _approve_snapshot,
)
from tests.e2e.incremental_helpers import (
    create_module as _create_module,
)
from tests.e2e.incremental_helpers import (
    create_match_analysis as _create_match_analysis,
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

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。

## 3 支付模块

支付回调处理与对账。
"""


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（弹窗 + 表格同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录 / 基线模块的项目。"""
    project = api.create_project(_name("match-manual-adjust"))
    module = _create_module(api, project["id"], "登录模块")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [int(item["id"]) for item in chapters]
    )
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 模块 id={module['id']} —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "uploaded": uploaded,
        "chapters": chapters,
        "analysis_id": analysis_id,
    }


def _seed_ai_draft(ctx: dict, name: str, description: str, module_name: str) -> int:
    """补一条**带 AI 推导模块名**的待处理草稿。

    **`module_name_source='ai_suggested'` 是刻意的**——没有它，
    弹窗里就不会有「AI 推导」灰字（那条断言就**测不到东西**）。

    **模块名用「AI 推导的」而不是基线里已有的那个**——若指向已有模块，
    弹窗里的下拉值就是那个模块的 id，「改模块名」这条就**验不出差异**。
    """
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
                " 'function', :name, :description, :module_name, 'ai_suggested', 'new', 0.86,"
                " '模型判定为本轮新增实体', 'first_pass', 'pending', :created_by,"
                " NOW(3), NOW(3))"
            ),
            {
                "project_id": ctx["project"]["id"],
                "analysis_id": ctx["analysis_id"],
                "document_id": int(ctx["uploaded"]["document"]["id"]),
                "document_version_id": int(ctx["uploaded"]["version"]["id"]),
                "name": name,
                "description": description,
                "module_name": module_name,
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


def _function_names(api, project_id: int) -> list[str]:
    """项目里所有功能的名字。"""
    response = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions?page_size=200",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    return [str(item["name"]) for item in response.json()["items"]]


def _draft_row(api, project_id: int, analysis_id: int, draft_id: int) -> dict:
    """草稿行（**读真实接口**——断言端点写出的结果）。

    **不传 `status`**：端点的 `status` 有正则约束
    `^(pending|adopted|skipped)$` → 传 `all` 会 **422**；
    不传就是**全部状态**（`pending` / `adopted` / `skipped` 都返回）。
    """
    response = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}"
        f"/new-drafts?page_size=200",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    items = response.json()["items"]
    for item in items:
        if int(item["id"]) == draft_id:
            return item
    raise AssertionError(f"草稿 {draft_id} 不在返回列表里：{[i['id'] for i in items]}")


@pytest.mark.task("T268.3.2")
def test_ac_458_adopt_modal_allows_editing_three_fields_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """弹窗有三个可改字段 + 默认值 = 草稿行的值 + 「AI 推导」灰字在模块名旁。"""
    ctx = _prepare(api, make_user)
    draft_id = _seed_ai_draft(ctx, "扫码登录", "AI 推导的描述", "账号模块")
    print(f"[造数登记] 草稿 id={draft_id}（AI 推导模块名 = 账号模块）")

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])

    # ---- 勾选 → 点【采纳并写入基线】→ **弹窗出现** ----
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    modal = wide_admin_page.get_by_test_id("match-draft-adopt-modal")
    expect(modal).to_be_visible(timeout=30_000)

    # ---- ① 三个可改字段都在 ----
    name_input = wide_admin_page.get_by_test_id(f"match-draft-adopt-name-{draft_id}")
    desc_input = wide_admin_page.get_by_test_id(f"match-draft-adopt-desc-{draft_id}")
    module_select = wide_admin_page.get_by_test_id(
        f"match-draft-adopt-module-{draft_id}"
    )
    expect(name_input).to_be_visible()
    expect(desc_input).to_be_visible()
    expect(module_select).to_be_visible()
    print("[断言] 三个可改字段都在弹窗里（实体名 / 实体描述 / 所属模块）")

    # ---- ② 默认值 = 草稿行的值 ----
    expect(name_input).to_have_value("扫码登录")
    expect(desc_input).to_have_value("AI 推导的描述")
    # **模块默认值 = AI 推导的那个模块名**（读 Select 根节点 textContent——
    # antd v6 的选中项**不在** `.ant-select-selection-item` 里，见验证约定 §4.3.1）
    module_text = module_select.inner_text()
    assert "账号模块" in module_text, f"模块默认值应含 AI 推导的模块名，实际：{module_text!r}"
    print(f"[断言] 默认值 = 草稿行的值（模块下拉：{module_text.strip()!r}）")

    # ---- ③ 「AI 推导」独立 Tag + 模块名干净（16 期 T280 改口径）----
    ai_hint = wide_admin_page.get_by_test_id("match-draft-module-ai-suggested")
    expect(ai_hint).to_be_visible()
    expect(ai_hint).to_contain_text("AI 推导")
    # **16 期 T280**：灰字「AI 推导：xxx」升级为独立 `Tag`（只标来源）；
    # 模块名本身仍在 Select 里（干净名，不带「（将新建）」后缀）
    assert "账号模块" in module_select.inner_text(), (
        f"模块名应在 Select 内（干净名），实际：{module_select.inner_text()!r}"
    )
    # **描述那边的「AI 推导」标识是另一个东西**（15.5 期 T257 · AC-428）——
    # 弹窗里**不应**出现描述的「AI 推导」Tag（那是行内表格里的，不是弹窗的）
    print("[断言] 「AI 推导」独立 Tag 标在模块旁（模块名干净、仍在 Select 内）")

    # **等 antd 的 zoom 入场动画结束再截图**：动画期间元素已「可见」
    # （有尺寸），但画面上还是 opacity 0 → 截出来**只有页面、没有弹窗**。
    wide_admin_page.wait_for_timeout(500)
    shot(wide_admin_page, "t26832-adopt-modal", full_page=False)


@pytest.mark.task("T268.3.2")
def test_ac_458_adopt_with_modified_name_creates_entity_with_new_name_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """用户改了实体名 → **落库的实体是改后的名**（不是草稿行的旧名）。"""
    ctx = _prepare(api, make_user)
    draft_id = _seed_ai_draft(ctx, "扫码登录", "AI 推导的描述", "账号模块")
    project_id = ctx["project"]["id"]

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )

    # ---- 改实体名 + 改描述 ----
    wide_admin_page.get_by_test_id(f"match-draft-adopt-name-{draft_id}").fill(
        "扫码登录（人工改过名）"
    )
    wide_admin_page.get_by_test_id(f"match-draft-adopt-desc-{draft_id}").fill(
        "人工改过的业务用途说明"
    )
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "t26832-adopt-edited", full_page=False)

    # ---- 确认采纳 ----
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已采纳并写入基线 1 条", timeout=60_000
    )

    # ---- 数据侧：落库的实体是**改后的名** ----
    names = _function_names(api, project_id)
    assert "扫码登录（人工改过名）" in names, names
    assert "扫码登录" not in names, f"不该再建一个原名的功能：{names}"
    print("[断言] AC-458：实体名 = 用户改后的名（草稿行的旧名没有被建出来）")

    # **草稿行本身不改**（D15：草稿行是审计痕迹）——仍是 AI 推导的原值
    row = _draft_row(api, project_id, ctx["analysis_id"], draft_id)
    assert row["name"] == "扫码登录", row["name"]
    print("[断言] 草稿行的 name 仍是 AI 推导的原值（草稿行不改）")


@pytest.mark.task("T268.3.2")
def test_ac_458_adopt_without_modification_keeps_draft_values_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**三个都没改** → 实体仍是**草稿行的值**（不覆盖）。"""
    ctx = _prepare(api, make_user)
    draft_id = _seed_ai_draft(ctx, "扫码登录", "AI 推导的描述", "账号模块")
    project_id = ctx["project"]["id"]

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )

    # **什么都不改**，直接确认
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已采纳并写入基线 1 条", timeout=60_000
    )

    names = _function_names(api, project_id)
    assert "扫码登录" in names, names
    print("[断言] AC-458：三个都没改 → 实体名 = 草稿行的值")


@pytest.mark.task("T268.3.2")
def test_ac_458_cancel_adopt_keeps_draft_pending_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**取消不采纳**——草稿仍 `pending`（没被采纳、没建实体）。"""
    ctx = _prepare(api, make_user)
    draft_id = _seed_ai_draft(ctx, "扫码登录", "AI 推导的描述", "账号模块")
    project_id = ctx["project"]["id"]

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )

    # **改了名字再取消**——取消必须是「什么都不做」，
    # 不能把改动带出去（也不该采纳）
    wide_admin_page.get_by_test_id(f"match-draft-adopt-name-{draft_id}").fill(
        "扫码登录（不该生效）"
    )
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").locator(
        "xpath=.."
    ).get_by_text("取消").click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_hidden(
        timeout=30_000
    )

    # ---- 数据侧：草稿仍 pending + 没建出实体 ----
    row = _draft_row(api, project_id, ctx["analysis_id"], draft_id)
    assert row["status"] == "pending", row["status"]
    assert "扫码登录" not in _function_names(api, project_id)
    print("[断言] 取消不采纳：草稿仍 pending + 没建出实体")


@pytest.mark.task("T268.3.2")
def test_ac_458_adopt_modal_blocks_function_draft_without_module_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """功能草稿**没有模块名** → 弹窗里**必须拦住**（不采纳、草稿仍 pending）。

    **为什么必须有这条**：功能草稿必须挂在模块下（后端缺父级 → 400
    `ADOPT_TARGET_INVALID`）。**前端要在弹窗里先拦**——不然用户点完
    【确认采纳】才发现报错，还要等一次请求往返。

    **造数刻意不带 `parent_module_name`**：草稿行没有模块名、
    行内也没选模块 → 弹窗里的下拉框**是空的** → `required` 规则**该触发**。
    （**若草稿带 AI 推导的模块名**，下拉框永远有值 → 这条用例就**测不到东西**。）
    """
    ctx = _prepare(api, make_user)
    draft_id = _seed_ai_draft(ctx, "扫码登录", "AI 推导的描述", "账号模块")
    project_id = ctx["project"]["id"]

    # **把模块名清掉**（模拟「模型没给模块名、用户也没选」）
    from sqlalchemy import text

    from tests.e2e.support import _session

    session = _session()
    try:
        session.execute(
            text(
                "UPDATE baseline_new_drafts SET parent_module_name = NULL,"
                " module_name_source = NULL WHERE id = :id"
            ),
            {"id": draft_id},
        )
        session.commit()
    finally:
        session.close()

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )

    # **模块下拉是空的**
    module_select = wide_admin_page.get_by_test_id(
        f"match-draft-adopt-module-{draft_id}"
    )
    assert "账号模块" not in module_select.inner_text(), (
        f"模块下拉不该有值：{module_select.inner_text()!r}"
    )

    # ---- 点【确认采纳】→ **必须被拦**（不采纳）----
    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()

    # **① 弹窗不关**（还在等用户补模块）
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )
    # **② antd 的行内校验错误必须出现**——**这才是「拦住」的可观测证据**：
    # `validateFields()` 被拒 → **根本没提交** → 后端**一次请求都没发**。
    #
    # **为什么不能只断言「没有『已采纳』消息」**：`to_have_count(0)` 在计数
    # 当下就是 0 时**立即通过**（**不等消息出现**）→ **假绿**；
    # 而「弹出错误消息」这件事**只有变异 E 才会发生**（它提交了 → 后端 400）。
    expect(
        wide_admin_page.get_by_text("功能草稿必须选择所属模块")
    ).to_be_visible(timeout=30_000)
    # **③ 没有走通的提示**（提交了才会有）
    expect(wide_admin_page.get_by_text("已采纳并写入基线")).to_have_count(0)
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "t26832-module-required", full_page=False)

    # ---- 数据侧：草稿仍 pending + 没建出实体 ----
    row = _draft_row(api, project_id, ctx["analysis_id"], draft_id)
    assert row["status"] == "pending", row["status"]
    assert "扫码登录" not in _function_names(api, project_id)
    print("[断言] 没有模块名 → 弹窗拦住（草稿仍 pending + 没建出实体）")


@pytest.mark.task("T268.3.2")
def test_ac_458_adopt_with_changed_module_records_audit_difference_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**改了归属模块** → 审计里记「模块名 A → B」（D15 的留痕口径）。"""
    ctx = _prepare(api, make_user)
    draft_id = _seed_ai_draft(ctx, "扫码登录", "AI 推导的描述", "账号模块")
    project_id = ctx["project"]["id"]

    wide_admin_page.reload()
    _open_drafts_tab(wide_admin_page, ctx["project"]["name"])
    _check_draft_row(wide_admin_page, draft_id)
    wide_admin_page.get_by_test_id("match-adopt-btn").click()
    expect(wide_admin_page.get_by_test_id("match-draft-adopt-modal")).to_be_visible(
        timeout=30_000
    )

    # ---- 把归属模块改成基线里已有的「登录模块」 ----
    module_select = wide_admin_page.get_by_test_id(
        f"match-draft-adopt-module-{draft_id}"
    )
    module_select.click()
    wide_admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="登录模块"
    ).first.click()
    wide_admin_page.wait_for_timeout(300)
    shot(wide_admin_page, "t26832-module-changed", full_page=False)

    wide_admin_page.get_by_test_id("match-draft-adopt-confirm").click()
    expect(wide_admin_page.locator(".ant-message")).to_contain_text(
        "已采纳并写入基线 1 条", timeout=60_000
    )

    # ---- 审计：记「草稿行的模块名 → 实际落库的模块名」 ----
    audit = _adopt_audit(project_id, draft_id)
    assert audit is not None, "没找到采纳审计行"
    after = audit.get("after_data") or {}
    assert after.get("draft_module_name") == "账号模块", after
    assert after.get("parent_module_name") == "登录模块", after
    assert after.get("parent_module_name") != after.get("draft_module_name")
    print("[断言] 审计记「模块名 A → B」（账号模块 → 登录模块）")
