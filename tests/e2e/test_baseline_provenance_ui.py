"""19 期 T311 · 基线详情面板：回写行级来源标注（AC-525 / AC-526）。

覆盖：
1. **AC-525**：带 provenance 的功能 → 回写新增行 **浅绿底 + 左侧竖线** +
   来源标（默认「《文档名》· 回写」，hover 显示「分析 #<id> · 时间」）；
   **不露裸 id / 原码**（页面无 `#<数字>`、无 `incremental_writeback`、无字段原码）；
   原有行（不在 provenance 片段里）不标；无 provenance 的字段不标、不显示「未知来源」；
2. **AC-525**：功能点（feature_point）同样支持行级来源标注（同一套读端点）；
3. **AC-526**：推导来源（`document_derived`）**不做行级标**，沿用实体级来源气泡
   （「来源」按钮 hover 显示「文档推导生成」）。

造数：项目 / 模块 / 功能 / 功能点 / 文档走真实接口；`baseline_field_provenance`
行按真实表结构直写 e2e 库（本用例只验「读侧渲染」，直写 provenance 比先跑一遍
回写链路更精确——与 12.6 / 12.8 期同类做法一致）。
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import text

from tests.e2e.helpers import baseline_node, expand_node, unique_name
from tests.e2e.incremental_helpers import (
    _headers,
    create_function,
    create_module,
    upload_and_activate,
)
from tests.e2e.support import _session

pytestmark = pytest.mark.e2e

DOC_MD = """# 登录需求

## 1 登录模块

### 1.1 账号密码登录

同一账号连续失败5次锁定15分钟。
"""

DOC_FILENAME = "T311需求文档.md"
DOC_DISPLAY_NAME = "T311需求文档"

# 造的分析批次 id（界面写成「分析 #13396」；provenance 表不加外键，任意正整数即可）
ANALYSIS_ID = 13396

CONSTRAINTS = "原有约束\n新增约束"
FUNCTION_DESC = "登录失败功能描述"
API_INFO = (
    "接口路径：/api/auth/login\n"
    "请求方式：POST\n"
    "请求数据：username、password\n"
    "返回数据：code、data"
)
UI_ELEMENTS = "用户名输入框、密码输入框"


# ---------------------------------------------------------------- 造数工具


def _seed_provenance(
    *,
    project_id: int,
    target_type: str,
    target_id: int,
    field_name: str,
    content_fragment: str,
    document_id: int,
    document_version_id: int,
    analysis_id: int = ANALYSIS_ID,
) -> None:
    """直写一行 `baseline_field_provenance`（19 期回写来源口径）。"""
    session = _session()
    try:
        session.execute(
            text(
                "INSERT INTO baseline_field_provenance "
                "(project_id, target_type, target_id, field_name, content_fragment, "
                " source_type, source_document_id, source_document_version_id, "
                " source_analysis_id) "
                "VALUES (:pid, :tt, :tid, :fn, :frag, 'incremental_writeback', "
                " :doc, :ver, :aid)"
            ),
            {
                "pid": project_id,
                "tt": target_type,
                "tid": target_id,
                "fn": field_name,
                "frag": content_fragment,
                "doc": document_id,
                "ver": document_version_id,
                "aid": analysis_id,
            },
        )
        session.commit()
    finally:
        session.close()


def _open_baseline_function(page: Page, project_id: int, function_id: int, title: str) -> None:
    """进入「基线管理」并点中功能节点，等右侧详情面板出现。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible(timeout=60_000)
    node = baseline_node(page, "function", function_id)
    expect(node).to_be_visible(timeout=60_000)
    node.click()
    expect(page.get_by_test_id("baseline-detail-panel")).to_be_visible()
    expect(page.get_by_test_id("baseline-detail-title")).to_have_text(title)


def _open_source_tooltip(page: Page) -> str:
    """悬浮【来源】按钮并返回气泡文案（rc-tooltip 懒挂载：必须先 hover）。"""
    button = page.get_by_test_id("baseline-detail-source-btn")
    expect(button).to_be_visible()
    button.hover()
    tooltip = page.locator(".ant-tooltip:visible").get_by_test_id(
        "baseline-detail-source-tooltip"
    )
    expect(tooltip).to_be_visible()
    return tooltip.inner_text()


def _create_project_with_doc(api) -> tuple[int, int, int]:
    """建项目 + 上传并激活一份文档；返回 `(project_id, document_id, version_id)`。"""
    project = api.create_project(unique_name("t311-provenance"))
    project_id = int(project["id"])
    uploaded = upload_and_activate(api, project_id, DOC_MD, DOC_FILENAME)
    return (
        project_id,
        int(uploaded["document"]["id"]),
        int(uploaded["version"]["id"]),
    )


# ---------------------------------------------------------------- AC-525（功能）


@pytest.mark.task("T311")
def test_ac_525_writeback_provenance_lines_ui(admin_page: Page, api, shot) -> None:
    """AC-525：回写新增行高亮 + 来源标（hover 出分析批次/时间）；无 provenance 不标。"""
    project_id, document_id, version_id = _create_project_with_doc(api)
    module = create_module(api, project_id, "登录模块")
    function = create_function(api, project_id, module["id"], "账号密码登录")
    function_id = int(function["id"])
    patched = api.ctx.patch(
        f"/api/projects/{project_id}/baselines/functions/{function_id}",
        data={
            "constraints": CONSTRAINTS,
            "function_desc": FUNCTION_DESC,
            "api_info": API_INFO,
            "ui_elements": UI_ELEMENTS,
        },
        headers=_headers(api),
    )
    assert patched.status == 200, patched.text()

    # 回写 provenance：constraints 只写了「新增约束」这一行；function_desc 写了整句。
    # api_info / ui_elements 没有 provenance（模拟未回写字段 / 人工填写）。
    _seed_provenance(
        project_id=project_id,
        target_type="function",
        target_id=function_id,
        field_name="constraints",
        content_fragment="新增约束",
        document_id=document_id,
        document_version_id=version_id,
    )
    _seed_provenance(
        project_id=project_id,
        target_type="function",
        target_id=function_id,
        field_name="function_desc",
        content_fragment=FUNCTION_DESC,
        document_id=document_id,
        document_version_id=version_id,
    )

    _open_baseline_function(admin_page, project_id, function_id, "账号密码登录")

    # ---- 回写行：浅绿底 + 左侧竖线 + 来源标 ----
    annotated_row = admin_page.get_by_test_id("baseline-detail-point-constraints-2")
    expect(annotated_row).to_be_visible(timeout=15_000)
    expect(annotated_row).to_have_css("background-color", "rgb(246, 255, 237)")
    expect(annotated_row).to_have_css("border-left-color", "rgb(82, 196, 26)")
    expect(
        admin_page.get_by_test_id("baseline-provenance-line-constraints-2")
    ).to_have_text("新增约束")
    box = annotated_row.bounding_box()
    assert box is not None and box["height"] <= 40, f"回写行行高应 ≤ 40px，实际 {box}"

    badge = admin_page.get_by_test_id("baseline-provenance-badge-constraints-2")
    expect(badge).to_be_visible()
    expect(badge).to_have_text(f"《{DOC_DISPLAY_NAME}》· 回写")

    # 原有行（未被回写）不标
    expect(
        admin_page.get_by_test_id("baseline-provenance-line-constraints-1")
    ).to_have_count(0)
    expect(
        admin_page.get_by_test_id("baseline-provenance-badge-constraints-1")
    ).to_have_count(0)

    # ---- 单行字段（function_desc）也标 ----
    single_line = admin_page.get_by_test_id("baseline-provenance-line-function_desc-1")
    expect(single_line).to_be_visible()
    expect(single_line).to_have_text(FUNCTION_DESC)
    expect(single_line).to_have_css("background-color", "rgb(246, 255, 237)")
    expect(
        admin_page.get_by_test_id("baseline-provenance-badge-function_desc-1")
    ).to_be_visible()

    # ---- AC-526：无 provenance 的字段不标、不显示「未知来源」 ----
    expect(
        admin_page.get_by_test_id("baseline-provenance-line-api_info-1")
    ).to_have_count(0)
    expect(
        admin_page.get_by_test_id("baseline-provenance-badge-api_info-1")
    ).to_have_count(0)
    expect(
        admin_page.get_by_test_id("baseline-provenance-badge-ui_elements-1")
    ).to_have_count(0)

    panel = admin_page.get_by_test_id("baseline-detail-panel")
    panel_text = panel.inner_text()
    assert "未知来源" not in panel_text
    assert "incremental_writeback" not in panel_text
    assert "api_info" not in panel_text and "constraints" not in panel_text

    # 面板内无裸 id（分析批次只在 hover 气泡里，写成「分析 #<id>」）
    assert re.findall(r"#\d+", panel_text) == [], f"面板出现裸 id：{panel_text}"
    admin_page.wait_for_timeout(400)
    shot(admin_page, "ac-525-provenance-lines", full_page=False)

    # ---- hover 来源标：分析批次 + 时间 ----
    badge.hover()
    tooltip = admin_page.locator(".ant-tooltip:visible")
    expect(tooltip).to_contain_text(f"分析 #{ANALYSIS_ID}")
    tooltip_text = tooltip.inner_text()
    assert re.search(r"\d{2}-\d{2} \d{2}:\d{2}", tooltip_text), (
        f"hover 应显示写入时间，实际：{tooltip_text!r}"
    )
    assert re.findall(r"#\d+", tooltip_text) == [f"#{ANALYSIS_ID}"], (
        f"hover 里的 #id 只能是「分析 #<id>」，实际：{tooltip_text!r}"
    )

    # ---- 窄视口 1024：不横向溢出 ----
    admin_page.set_viewport_size({"width": 1024, "height": 768})
    expect(panel).to_be_visible()
    overflow = panel.evaluate("(el) => el.scrollWidth > el.clientWidth + 1")
    assert overflow is False, "1024 视口下详情面板出现横向溢出"
    shot(admin_page, "ac-525-provenance-lines-1024", full_page=False)

    print(
        "[断言] AC-525：回写行绿底+左竖线+来源标（《文档名》· 回写），"
        "hover 出「分析 #id · 时间」，无裸 id / 无原码"
    )


# ---------------------------------------------------------------- AC-525（功能点）


@pytest.mark.task("T311")
def test_ac_525_feature_point_provenance_line_ui(admin_page: Page, api, shot) -> None:
    """AC-525：功能点（feature_point）同样支持行级来源标注。"""
    project_id, document_id, version_id = _create_project_with_doc(api)
    module = create_module(api, project_id, "登录模块")
    function = create_function(api, project_id, module["id"], "账号密码登录")
    function_id = int(function["id"])
    point = api.ctx.post(
        f"/api/projects/{project_id}/baselines/functions/{function_id}/feature-points",
        data={"name": "传输层", "constraints": "旧约束\n新约束"},
        headers=_headers(api),
    )
    assert point.status in (200, 201), point.text()
    point_id = int(point.json()["id"])
    _seed_provenance(
        project_id=project_id,
        target_type="feature_point",
        target_id=point_id,
        field_name="constraints",
        content_fragment="新约束",
        document_id=document_id,
        document_version_id=version_id,
    )

    admin_page.goto(f"/projects/{project_id}")
    admin_page.get_by_role("tab", name="基线管理").click()
    expect(admin_page.get_by_test_id("baseline-keyword")).to_be_visible(timeout=60_000)
    expand_node(admin_page, "function", function_id)
    node = baseline_node(admin_page, "feature_point", point_id)
    expect(node).to_have_count(1, timeout=15_000)
    node.click()
    expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text("传输层")

    expect(
        admin_page.get_by_test_id("baseline-provenance-line-constraints-2")
    ).to_have_text("新约束", timeout=15_000)
    expect(
        admin_page.get_by_test_id("baseline-provenance-badge-constraints-2")
    ).to_have_text(f"《{DOC_DISPLAY_NAME}》· 回写")
    expect(
        admin_page.get_by_test_id("baseline-provenance-line-constraints-1")
    ).to_have_count(0)
    admin_page.wait_for_timeout(300)
    shot(admin_page, "ac-525-feature-point-provenance", full_page=False)
    print("[断言] AC-525：功能点回写行也高亮并带来源标（原有行不标）")


# ---------------------------------------------------------------- AC-526（推导来源）


def _derive_and_adopt(api, project_id: int, uploaded: dict) -> dict:
    """走真实推导 + 采纳链路，产出文档推导来源的功能。"""
    templates = api.ctx.get(
        "/api/prompt-templates",
        params={"task_type": "document_parse"},
        headers=_headers(api),
    )
    assert templates.ok, templates.text()
    items = templates.json()["items"]
    assert items, "document_parse 提示词模板未播种"
    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/derive",
        data={
            "document_id": uploaded["document"]["id"],
            "document_version_id": uploaded["version"]["id"],
            "template_id": items[0]["id"],
        },
        headers=_headers(api),
    )
    assert response.status == 201, response.text()
    derive = response.json()
    assert derive["status"] == "succeeded", derive
    adopted = api.ctx.post(
        f"/api/projects/{project_id}/baselines/derive/{derive['id']}/adopt",
        data={
            "candidates": [
                {"candidate_id": root["id"], "action": "create"}
                for root in derive["candidates"]
            ]
        },
        headers=_headers(api),
    )
    assert adopted.status == 200, adopted.text()
    return adopted.json()


@pytest.mark.task("T311")
def test_ac_526_derived_source_keeps_entity_bubble_without_line_marks(
    admin_page: Page, api, shot
) -> None:
    """AC-526：推导来源不做行级标（无 provenance 行），沿用实体级来源气泡。"""
    project = api.create_project(unique_name("t311-derived"))
    project_id = int(project["id"])
    uploaded = upload_and_activate(api, project_id, DOC_MD, DOC_FILENAME)
    _derive_and_adopt(api, project_id, uploaded)

    functions = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions", headers=_headers(api)
    ).json()["items"]
    derived = [row for row in functions if row["source_type"] == "document_derived"]
    assert derived, "采纳后应有文档推导的功能"
    derived_fn = derived[0]

    _open_baseline_function(admin_page, project_id, int(derived_fn["id"]), derived_fn["name"])

    panel = admin_page.get_by_test_id("baseline-detail-panel")
    # 推导来源没有任何行级 provenance 标
    expect(
        panel.locator('[data-testid^="baseline-provenance-"]')
    ).to_have_count(0)
    panel_text = panel.inner_text()
    assert "未知来源" not in panel_text
    assert "回写" not in panel_text, "推导来源的行不应出现回写来源标"

    # 实体级来源气泡照旧：「文档推导生成」
    tooltip_text = _open_source_tooltip(admin_page)
    assert "文档推导生成" in tooltip_text, f"实体级气泡文案异常：{tooltip_text!r}"
    admin_page.wait_for_timeout(300)
    shot(admin_page, "ac-526-no-provenance", full_page=False)
    print("[断言] AC-526：推导来源无行级标、不显示「未知来源」，实体级气泡仍显示「文档推导生成」")
