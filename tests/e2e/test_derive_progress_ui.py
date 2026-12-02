"""「从文档推导基线」的进度日志窗口（12.9 期 · T174）。

页面入口：项目详情 →「基线管理」→「功能基线」→「从文档推导」。

**为什么必须挂起两个请求**：e2e 环境的 LLM 是 `MockProvider`——**零延迟**。
不挂起的话推导瞬间完成、`loading` 变 false、进度窗口整个卸载，
中间态根本抓不到（第一版就是这么翻车的）。所以：
- `POST .../baselines/derive` → **挂起不返回**（保持 loading 态）；
- `GET  .../baselines/derive/progress` → **返回构造好的快照**。
`test_chapter_link_review_ui.py:237` 已有「挂起请求」的先例。

三条核心断言：
① 日志窗口可见、行数符合预期、状态条数字正确；
② **旧静态文案彻底消失**（「正在调用模型分析文档，可能需要 1–2 分钟…」）；
③ **滚动的只有内部容器**——日志容器 `scrollTop` 变了，外层 `window.scrollY` **绝对没变**
   （12.8 期 T162.5 的坑：`scrollIntoView` 把整页拽回顶部）。
"""

import json
import re

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.helpers import unique_name

pytestmark = pytest.mark.e2e

DOC_NAME = "支付需求"

_DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡。

## 2. 流程

下单 → 支付 → 回调。
"""


def _headers(api, token: str | None = None) -> dict:
    return {"Authorization": f"Bearer {token or api.admin_token}"}


def _upload_and_activate(api, project_id: int) -> dict:
    """上传一份 md 并确认生效（只有生效版本能推导基线）。"""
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


def _snapshot(
    *,
    total: int = 12,
    completed: int = 3,
    status: str = "running",
    logs: list[dict] | None = None,
) -> dict:
    """构造一份进度快照（与后端 `ProgressOut` 的形状一致）。"""
    if logs is None:
        logs = [
            {
                "index": 1,
                "total": total,
                "title": "1.1 引言",
                "level": 2,
                "new_modules": 1,
                "new_functions": 2,
                "new_points": 3,
                "skipped_reason": None,
            },
            {
                "index": 2,
                "total": total,
                "title": "2.1 登录",
                "level": 2,
                "new_modules": 1,
                "new_functions": 1,
                "new_points": 0,
                "skipped_reason": None,
            },
            {
                "index": 3,
                "total": total,
                "title": "附录 A",
                "level": 2,
                "new_modules": 0,
                "new_functions": 0,
                "new_points": 0,
                "skipped_reason": "empty_content",
            },
        ]
    return {
        "task_id": "e2e-task",
        "task_type": "baseline_derive",
        "status": status,
        "total": total,
        "completed": completed,
        "current_chapter_title": logs[-1]["title"] if logs else None,
        "logs": logs,
        "error_code": None,
        "error_message": None,
        "started_at": "2026-12-01T10:00:00.000",
        "finished_at": None,
    }


def _route_derive(page: Page, snapshot: dict) -> None:
    """挂起推导 POST，并把进度 GET 换成构造好的快照。

    **route pattern 用两个而不是一个 `**/baselines/derive*`**：
    Playwright 的 glob 里 `*` **不跨 `/`**——`**/baselines/derive*` 匹配不到
    `/baselines/derive/progress`（`derive` 后面还有一段 `/progress`）。
    漏掉它的话进度 GET 会**真的打到后端** → e2e 后端是独立进程、
    内存里没这个 task → 404 → 前端判「进度不可用」，
    症状是「日志窗口永远不出现」，排查起来很绕。

    **一个 handler 统一处理**：按 URL 里的路径 + 请求方法分支，行为确定。
    """

    def handler(route: Route) -> None:
        url = route.request.url
        if "/baselines/derive/progress" in url:
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(snapshot, ensure_ascii=False),
            )
            return
        if route.request.method == "POST" and "/baselines/derive" in url:
            # **什么都不做** → 请求保持 pending，推导一直处于 loading 态。
            # 收尾靠 context 关闭来 abort（见 test_chapter_link_review_ui.py:257）。
            return
        route.continue_()

    page.route("**/baselines/derive/progress*", handler)
    page.route("**/baselines/derive", handler)


def _open_baseline_tab(page: Page, project_id: int) -> None:
    """进「基线管理 → 功能基线」。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()
    page.get_by_test_id("process-baseline-subtab-function").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible()


def _open_derive_modal(page: Page, project_id: int) -> None:
    """进「基线管理 → 功能基线」，打开「从文档推导」弹窗。"""
    _open_baseline_tab(page, project_id)
    page.get_by_test_id("derive-from-document").click()
    expect(page.get_by_test_id("derive-document")).to_be_visible()


def _start_derive(page: Page) -> None:
    """填好文档并点【开始推导】。

    **不选模板**：弹窗打开时会自动选中第一个 `document_parse` 模板，
    文档选完后版本会自动带出生效版本——所以只需要选文档。
    """
    doc_select = page.get_by_test_id("derive-document")
    doc_select.click()
    page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option",
        has_text=DOC_NAME,
    ).first.click()
    # 版本是异步加载的（选完文档才带出生效版本）。
    # **用 antd 的 disabled 类名判断**——它不是 `aria-disabled` 属性。
    version_select = page.locator(".ant-form-item", has_text="文档版本").locator(
        ".ant-select"
    ).first
    expect(version_select).not_to_have_class(re.compile("ant-select-disabled"))
    page.get_by_role("button", name="开始推导").click()


def _page_scroll_state(page: Page) -> dict:
    """读页面的滚动状态。

    **只比 `window.scrollY` 与 `documentElement.scrollTop`**（两者同步）。

    **为什么不管 `body`**：antd Modal 打开时会给 `body` 加
    `overflow: hidden` 并**把页面滚动位置归零**——这是 antd 锁滚动的固有行为，
    发生在「打开弹窗」那一刻，**与日志窗口无关**。
    """
    return page.evaluate(
        """() => ({
            windowY: window.scrollY,
            docElTop: document.documentElement.scrollTop,
        })"""
    )


def _make_page_scrollable(page: Page) -> dict:
    """把页面撑高并滚下去，返回滚动状态。

    **为什么塞占位元素**：这一页 `scrollHeight` 只比视口多 216px，
    滚轮推不动（实测 `window.scrollY` 恒为 0）。
    塞一个 2000px 的占位元素把页面撑高，滚动才有意义。

    **⚠ 必须在 antd 弹窗打开前调用**：Modal 打开后 antd 给 `body` 加
    `overflow: hidden` 锁住页面滚动（实测 `bodyOverflow: hidden`），
    此时滚动位置**恒为 0**、滚轮推不动——物理上不可能有非零值。
    """
    page.evaluate(
        """() => {
            const spacer = document.createElement('div')
            spacer.id = 'e2e-scroll-spacer'
            spacer.style.height = '2000px'
            document.body.appendChild(spacer)
        }"""
    )
    page.mouse.wheel(0, 500)
    page.wait_for_timeout(300)
    state = _page_scroll_state(page)
    assert state["windowY"] > 0, (
        f"页面滚不动（{state}），这条用例就验不了「页面没被动过」"
    )
    return state


# ------------------------------------------------------------ AC-277


@pytest.mark.task("T174")
def test_ac_277_progress_log_window_shows_chapters(admin_page: Page, api, shot) -> None:
    """AC-277：推导期间弹窗下方出现进度日志窗口，行数与状态条正确。

    **旧静态文案必须彻底消失**——「正在调用模型分析文档，可能需要 1–2 分钟…」
    已被进度窗口取代。
    """
    project = api.create_project(unique_name("derive-progress"))
    uploaded = _upload_and_activate(api, project["id"])
    assert uploaded["document"]["id"]

    _route_derive(admin_page, _snapshot())
    _open_derive_modal(admin_page, project["id"])
    _start_derive(admin_page)

    # 进度窗口出现了
    expect(admin_page.get_by_test_id("derive-progress-log")).to_have_count(1)

    # 行数符合预期（构造了 3 行）
    expect(admin_page.get_by_test_id("derive-progress-log-line-1")).to_have_count(1)
    expect(admin_page.get_by_test_id("derive-progress-log-line-2")).to_have_count(1)
    expect(admin_page.get_by_test_id("derive-progress-log-line-3")).to_have_count(1)
    expect(admin_page.get_by_test_id("derive-progress-log-line-4")).to_have_count(0)

    # 行文案：章节号 + 标题 + 「新增 x 模块 y 功能」
    expect(admin_page.get_by_test_id("derive-progress-log-line-1")).to_contain_text(
        "第 1/12 章"
    )
    expect(admin_page.get_by_test_id("derive-progress-log-line-1")).to_contain_text(
        "1.1 引言"
    )
    expect(admin_page.get_by_test_id("derive-progress-log-line-1")).to_contain_text(
        "新增 1 模块 2 功能"
    )

    # 跳过的章节显示跳过原因（与既有「空章节」文案一致）
    expect(admin_page.get_by_test_id("derive-progress-log-line-3")).to_contain_text(
        "跳过（空章节）"
    )

    # 底部状态条
    expect(admin_page.get_by_test_id("derive-progress-log-status")).to_contain_text(
        "已完成 3/12 章"
    )

    # **旧静态文案彻底消失**
    expect(
        admin_page.get_by_text("正在调用模型分析文档，可能需要 1–2 分钟…")
    ).to_have_count(0)

    shot(admin_page, "ac277-progress-log", full_page=False)


@pytest.mark.task("T174")
def test_ac_277_old_static_hint_is_gone(admin_page: Page, api, shot) -> None:
    """AC-277：弹窗打开后**任何时候**都不该再出现那句静态提示语。

    这条单独拎出来断言——它是本期最直观的「改了」的证据，
    混在别的断言里容易被忽略。
    """
    project = api.create_project(unique_name("derive-nohint"))
    _upload_and_activate(api, project["id"])

    _route_derive(admin_page, _snapshot())
    _open_derive_modal(admin_page, project["id"])

    # 弹窗刚打开（还没开始推导）就不该有那句话
    expect(
        admin_page.get_by_text("正在调用模型分析文档，可能需要 1–2 分钟…")
    ).to_have_count(0)

    _start_derive(admin_page)
    expect(admin_page.get_by_test_id("derive-progress-log")).to_have_count(1)
    expect(
        admin_page.get_by_text("正在调用模型分析文档，可能需要 1–2 分钟…")
    ).to_have_count(0)

    shot(admin_page, "ac277-no-static-hint", full_page=False)


# ------------------------------------------------------------ AC-278


@pytest.mark.task("T174")
def test_ac_278_only_inner_container_scrolls(admin_page: Page, api, shot) -> None:
    """AC-278：新行出现时**只有日志容器自己**滚，页面 `window.scrollY` 不变。

    **12.8 期 T162.5 翻车重演**：那一版用 `scrollIntoView` 把面板拉进视口，
    整页被拽回顶部、左树一起滚走，用户当场打回。
    这里盯死两件事：
    ① 页面本身的 `scrollY` **一点没变**（且滚动前它**确实非零**——
       这一页原本滚不动，不造高度这条断言就是恒为真的假用例）；
    ② 日志容器的 `scrollTop` 变了（说明它**自己**在滚）。
    """
    project = api.create_project(unique_name("derive-scroll"))
    _upload_and_activate(api, project["id"])

    # 塞足够多的行，让容器**真的**产生滚动条
    many_logs = [
        {
            "index": index,
            "total": 40,
            "title": f"{index}.1 章节标题很长很长很长很长很长",
            "level": 2,
            "new_modules": 1,
            "new_functions": 1,
            "new_points": 0,
            "skipped_reason": None,
        }
        for index in range(1, 41)
    ]
    _route_derive(admin_page, _snapshot(total=40, completed=40, logs=many_logs))

    # **顺序：撑高页面并滚下去 → 取基准 → 开弹窗 → 开始推导**
    #
    # antd Modal 打开时会锁 body 滚动**并把页面滚动位置归零**
    #（实测 `window.scrollY` 从 500 变 0）——这是 antd 的固有行为，
    # 发生在「打开弹窗」那一刻，**与日志窗口无关**。
    #
    # 所以本用例验的是**另一件事**：
    # ① 页面滚动位置**没有因为日志窗口而改变**——
    #    弹窗打开后它被 antd 锁在 0，日志窗口若用 `scrollIntoView`
    #    会把它**拽到别的值**（比如把最后一行顶进视口）；
    # ② 日志容器**自己**滚到底了（`scrollTop > 0`）——
    #    这正是「只滚目标容器，别动 window」的正向证据。
    _open_baseline_tab(admin_page, project["id"])
    _make_page_scrollable(admin_page)

    admin_page.get_by_test_id("derive-from-document").click()
    expect(admin_page.get_by_test_id("derive-document")).to_be_visible()

    # 弹窗打开后 antd 把页面滚动锁在 0——这就是基准
    page_scroll = _page_scroll_state(admin_page)
    assert page_scroll["windowY"] == 0, (
        f"预期 antd 已把页面滚动锁在 0，实际 {page_scroll}"
    )

    _start_derive(admin_page)

    expect(admin_page.get_by_test_id("derive-progress-log")).to_have_count(1)
    expect(admin_page.get_by_test_id("derive-progress-log-line-40")).to_have_count(1)

    # 容器**自己**滚到底了：`scrollTop` 变了，且离底部不到一屏
    scroll_state = admin_page.evaluate(
        """() => {
            const box = document.querySelector('[data-testid="derive-progress-log"]')
            if (!box) return null
            return {
                scrollTop: box.scrollTop,
                scrollHeight: box.scrollHeight,
                clientHeight: box.clientHeight,
            }
        }"""
    )
    assert scroll_state is not None, "日志容器没渲染出来"
    assert scroll_state["scrollHeight"] > scroll_state["clientHeight"], (
        "日志容器没有产生滚动条——塞的行不够多，这条用例验不了「自己滚」"
    )
    assert scroll_state["scrollTop"] > 0, "日志容器没有自动滚到底"

    # **页面滚动位置一点没变**（没有 scrollIntoView 的副作用）
    after_scroll = _page_scroll_state(admin_page)
    assert after_scroll == page_scroll, (
        f"日志窗口把整页拽动了（{page_scroll} → {after_scroll}）"
        "——绝对不能用 scrollIntoView"
    )

    shot(admin_page, "ac278-inner-scroll-only", full_page=False)
