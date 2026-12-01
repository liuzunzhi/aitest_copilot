"""AC-258 ~ AC-262：12.8 期详情面板体验优化的前台核对。

页面入口：项目详情 →「基线管理」→「功能基线」。

12.8 期做两件事：
① 三个结构化字段（界面元素 / 约束条件 / 预期结果）**分点渲染**——
   能拆成多条时逐条带浅橙圆形序号，拆不出时维持原来的单行纯文本；
② 标题行加【来源】按钮，悬浮显示一句话溯源（黑气泡）。

**这一组用例的价值在于「不拆分支」也钉死了**：12.7 期那 4 条用例只覆盖了
单行场景，本期新增的「拆得开」场景若把序号渲染错了，`to_have_text` 的
逐字断言会立刻变红——这正是保住既有断言的关键。
"""

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from tests.e2e.helpers import expand_tree_node, tree_node
from tests.e2e.support import _e2e_dsn

pytestmark = pytest.mark.e2e

UI_POINTS = (
    "1. 支持点击上传按钮上传文件\n"
    "2. 支持拖动本地文件到网盘窗口上传文件\n"
    "3. 支持一次上传一个或多个文件"
)
# 反例：`2.0` 后面跟的是数字，**不构成编号**，整段必须原样显示
CS_PLAIN = "v2.0 支持邮箱登录"
DOC_NAME = "支付需求"

_DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡。

## 2. 流程

下单 → 支付 → 回调。
"""


def _headers(api, token: str | None = None) -> dict:
    return {"Authorization": f"Bearer {token or api.admin_token}"}


def _create(api, path: str, data: dict) -> dict:
    response = api.ctx.post(path, data=data, headers=_headers(api))
    assert response.status in (200, 201), response.text()
    return response.json()


def _open_function_baselines(page: Page, project_id: int) -> None:
    """进「基线管理 → 功能基线」（基线管理下还有二级子菜单）。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()
    page.get_by_test_id("process-baseline-subtab-function").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()


def _open_feature_point(page: Page, function_name: str, point_name: str) -> None:
    """展开功能节点并点中其下的功能点。

    **为什么要显式等**：功能点是**懒加载**的（`Tree` 的 `loadData`）——
    `expand_tree_node` 只等 switcher 变成 `open`，**子节点那一刻还没到**。
    12.7 期那条用例用固定 `wait_for_timeout(1200)` 绕过，那是硬等；
    这里改用 `expect` 等节点真的进来（约定：不许硬等）。

    **为什么用 `to_have_count(1)` 而不是 `to_be_visible()`**：
    `tree_node()` 的定位是 `.first`——匹配到 **0** 个时，
    `to_be_visible()` 会**误判为通过**（空 locator 也算「可见」），
    实测就是这么漏过去的。`to_have_count(1)` 才是真的断言「它出现了」。

    **按节点文本定位，不用 `baseline-node-desc-*`**：功能点那个 testid
    只在功能点**有描述**时才渲染（`DescriptionBrief` 无文本时返回 null）。
    """
    expand_tree_node(page, function_name)
    node = tree_node(page, point_name)
    expect(node).to_have_count(1, timeout=15000)
    node.locator(".ant-tree-title").click()


def _open_source_tooltip(page: Page) -> str:
    """悬浮【来源】按钮并返回气泡文案。

    **必须先 hover 再断言**：rc-tooltip 默认懒挂载（`forceRender=false`），
    未悬浮时气泡**根本不在 DOM 里**——这也正是「面板 inner_text() 不会
    多出气泡文案」的实现基础。
    """
    button = page.get_by_test_id("baseline-detail-source-btn")
    expect(button).to_be_visible()
    button.hover()
    tooltip = page.locator(".ant-tooltip:visible").get_by_test_id(
        "baseline-detail-source-tooltip"
    )
    expect(tooltip).to_be_visible()
    return tooltip.inner_text()


def _set_source_method(point_id: int, method: str) -> None:
    """直改 e2e 库的 `source_method`。

    **为什么只能造数**：04 期至今 `incremental_new` **没有写入方**
    （`specs/04-baseline/spec.md:43` 明写「本期无写入方」）——
    真实链路里这个值不会出现。前台用例要核对它的展示，只能按真实表结构
    直接写 e2e 库（与 12.6 期 `support.seed_chapter_links` 同一路子）。
    """
    engine = create_engine(_e2e_dsn(), pool_pre_ping=True, future=True)
    try:
        with Session(engine) as session:
            session.execute(
                text(
                    "UPDATE baseline_feature_points SET source_method = :m "
                    "WHERE id = :id"
                ),
                {"m": method, "id": point_id},
            )
            session.commit()
    finally:
        engine.dispose()


# ------------------------------------------------------------ AC-258 / AC-259


@pytest.mark.task("T162")
def test_ac_258_259_points_rendering_ui(admin_page: Page, api, shot) -> None:
    """AC-258 分点渲染 / AC-259 拆不出时逐字不拆。"""
    project = api.create_project("e2e-t162-points")
    project_id = project["id"]

    module = _create(
        api,
        f"/api/projects/{project_id}/baselines/modules",
        {"name": "账号模块"},
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {
            "module_id": module["id"],
            "name": "账号密码登录",
            "ui_elements": UI_POINTS,
            "constraints": CS_PLAIN,
        },
    )

    _open_function_baselines(admin_page, project_id)
    admin_page.get_by_test_id(
        f"baseline-node-desc-function-{function['id']}"
    ).click()

    # ---- AC-258：能拆成多条 → 逐条带序号 ----
    points = admin_page.get_by_test_id("baseline-detail-points-ui-elements")
    expect(points).to_be_visible()
    # 三条，序号依次 1 / 2 / 3
    for index, text in enumerate(
        [
            "支持点击上传按钮上传文件",
            "支持拖动本地文件到网盘窗口上传文件",
            "支持一次上传一个或多个文件",
        ],
        start=1,
    ):
        item = admin_page.get_by_test_id(
            f"baseline-detail-point-ui-elements-{index}"
        )
        expect(item).to_be_visible()
        expect(item).to_contain_text(text)
        badge = admin_page.get_by_test_id(
            f"baseline-detail-point-no-ui-elements-{index}"
        )
        expect(badge).to_have_text(str(index))
    # 正文**不带**原文编号（序号已由左侧胶囊承载）
    expect(points).not_to_contain_text("1. ")
    expect(points).not_to_contain_text("2. ")
    shot(admin_page, "ac258-points-rendered")

    # ---- AC-259：拆不出 → 不渲染序号，文本逐字不变 ----
    expect(
        admin_page.get_by_test_id("baseline-detail-points-constraints")
    ).to_have_count(0)
    expect(admin_page.get_by_test_id("baseline-detail-constraints")).to_have_text(
        CS_PLAIN
    )
    shot(admin_page, "ac259-single-line-not-split")


# ------------------------------------------------------------ AC-260


@pytest.mark.task("T162")
def test_ac_260_manual_source_tooltip_ui(admin_page: Page, api, shot) -> None:
    """AC-260：手工来源 → 气泡恰好「手工添加」（无书名号、无时间）。"""
    project = api.create_project("e2e-t162-manual-source")
    project_id = project["id"]

    module = _create(
        api, f"/api/projects/{project_id}/baselines/modules", {"name": "账号模块"}
    )
    function = _create(
        api,
        f"/api/projects/{project_id}/baselines/functions",
        {
            "module_id": module["id"],
            "name": "手工功能",
            # 必须有描述：树节点上的 `baseline-node-desc-*` testid
            # 只在有描述时才渲染（`DescriptionBrief` 无文本时返回 null）
            "description": "手工录入的功能",
        },
    )

    _open_function_baselines(admin_page, project_id)
    admin_page.get_by_test_id(
        f"baseline-node-desc-function-{function['id']}"
    ).click()

    # 按钮在标题行右侧
    button = admin_page.get_by_test_id("baseline-detail-source-btn")
    expect(button).to_be_visible()
    title = admin_page.get_by_test_id("baseline-detail-title")
    expect(title).to_have_text("手工功能")
    # 按钮**不能**塞进标题元素里（否则标题文本会被污染）
    expect(title).not_to_contain_text("来源")
    shot(admin_page, "ac260-source-button")

    # 未悬浮时气泡不在 DOM 里（懒挂载）
    expect(
        admin_page.get_by_test_id("baseline-detail-source-tooltip")
    ).to_have_count(0)

    # 悬浮 → 文案恰好「手工添加」
    assert _open_source_tooltip(admin_page) == "手工添加"
    shot(admin_page, "ac260-manual-tooltip")


# ------------------------------------------------------------ AC-261 / AC-262


def _upload_and_activate(api, project_id: int) -> dict:
    """上传一份 md 并确认生效（只有生效版本能推导基线）。

    **文件名必须带 `.md`**：后端按扩展名判定类型，
    没有后缀会被 `UNSUPPORTED_DOC_TYPE` 拦掉。
    文档**名**会去掉扩展名（显示成「支付需求」），断言按去掉后的写。
    """
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": f"{DOC_NAME}.md",
                "mimeType": "text/markdown",
                "buffer": _DOC_MD.encode("utf-8"),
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


def _derive_and_adopt(api, project_id: int, uploaded: dict) -> dict:
    """走真实推导 + 采纳链路，产出文档推导的功能与功能点。"""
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
    # 注意：Playwright 的 `APIResponse` 用 `.status`（不是 `.status_code`）
    assert response.status == 201, response.text()
    derive = response.json()
    assert derive["status"] == "succeeded", derive
    assert derive["candidates"], "推导没有产出候选"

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


@pytest.mark.task("T162")
def test_ac_261_262_derived_and_incremental_tooltip_ui(
    admin_page: Page, api, shot
) -> None:
    """AC-261 文档推导气泡 / AC-262 增量分析气泡。"""
    project = api.create_project("e2e-t162-derived-source")
    project_id = project["id"]

    uploaded = _upload_and_activate(api, project_id)
    _derive_and_adopt(api, project_id, uploaded)

    functions = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions", headers=_headers(api)
    ).json()["items"]
    derived = [row for row in functions if row["source_type"] == "document_derived"]
    assert derived, "采纳后应有文档推导的功能"
    derived_fn = derived[0]
    assert derived_fn["source_document_id"] is not None
    assert derived_fn["source_method"] == "baseline_reverse"

    points = api.ctx.get(
        f"/api/projects/{project_id}/baselines/functions/{derived_fn['id']}"
        "/feature-points",
        headers=_headers(api),
    ).json()
    assert points, "文档推导的功能下应有功能点"
    derived_point = points[0]
    # 功能点层也要带来源字段（12.8 期 T159 的接口改动）
    assert derived_point["source_document_id"] == derived_fn["source_document_id"]
    assert derived_point["source_method"] == "baseline_reverse"

    _open_function_baselines(admin_page, project_id)
    admin_page.get_by_test_id(
        f"baseline-node-desc-function-{derived_fn['id']}"
    ).click()

    # ---- AC-261：文档推导 → 《文档名》+ 文档推导生成 + 时间 ----
    text = _open_source_tooltip(admin_page)
    assert f"《{DOC_NAME}》" in text, text
    assert "文档推导生成" in text, text
    assert "·" in text, text
    # 不得出现内部 id
    assert "#" not in text, text
    assert str(derived_fn["source_document_id"]) not in text, text
    shot(admin_page, "ac261-derived-tooltip")

    # 功能点层：气泡与功能级一致（同源）
    _open_feature_point(admin_page, derived_fn["name"], derived_point["name"])
    point_text = _open_source_tooltip(admin_page)
    assert point_text == text, (point_text, text)
    shot(admin_page, "ac261-point-tooltip")

    # ---- AC-262：source_method='incremental_new' → 「增量分析补充」 ----
    _set_source_method(derived_point["id"], "incremental_new")
    admin_page.reload()
    _open_function_baselines(admin_page, project_id)
    _open_feature_point(admin_page, derived_fn["name"], derived_point["name"])
    incremental_text = _open_source_tooltip(admin_page)
    assert "增量分析补充" in incremental_text, incremental_text
    assert "文档推导生成" not in incremental_text, incremental_text
    assert f"《{DOC_NAME}》" in incremental_text, incremental_text
    shot(admin_page, "ac262-incremental-tooltip")
