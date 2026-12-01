"""前台用例共用的页面操作（antd v6 + rc-tree 的通用坑都在这里）。

这些 helper 原来散在 `test_baselines_ui.py` 里，按「下一个页面用例必然再抄一遍」
提到公共模块。业务相关的造数（建模块/功能/功能点）仍留在各自用例文件里。

约定（与 `.trae/rules.md` §4 一致）：
- **定位只用 testid**：`.ant-tree-switcher` 这类 antd 内部类名一律不用，
  DOM 爬树（`node.locator("> div")`）也不用——
  需要什么 testid 就去前端组件里加，别在测试里猜 DOM；
- **不做 `wait_for_timeout` 硬等**，一律用 `expect(...)` 等状态变化；
- **id 一律来自接口返回的真实主键**，测试脚本里不写死数字。
"""

from __future__ import annotations

import re
import time
import uuid

from playwright.sync_api import Locator, Page, expect


def unique_name(prefix: str) -> str:
    """`e2e-` 前缀的统一命名——收尾清理 fixture 靠这个前缀回收数据。"""
    return f"e2e-{prefix}-{uuid.uuid4().hex[:6]}"


def baseline_node(page: Page, node_type: str, node_id: int) -> Locator:
    """基线树节点标题（12.8 期 T164 起的稳定 testid）。

    `node_type` = `module` / `function` / `feature_point`。

    **为什么不再用 `baseline-node-desc-{type}-{id}`**：树上的描述摘要已被
    删掉（T164 视觉瘦身），那个 testid 已下线。新 testid 挂在标题容器上，
    与「有没有描述」无关，比按文本定位也稳——模块与功能可能同名。

    **`node_id` 必须是后端返回的真实主键**：测试脚本先调 API 造数、
    拿到返回的 id，再拿这个 id 来定位前端。
    """
    return page.get_by_test_id(f"baseline-node-{node_type}-{node_id}")


def tree_switcher(page: Page, node_type: str, node_id: int) -> Locator:
    """基线树节点的展开箭头（`tree-expand-{type}-{id}`）。

    **这个 testid 是 T167 加的**：展开箭头是 rc-tree **内部生成**的
    `<span class="ant-tree-switcher">`，业务侧拿不到那个元素，
    e2e 以前只能去爬 `.ant-tree-switcher` 这种脆弱的 DOM 路径
    （antd 改个版就废）。现在前端用 `switcherIcon` 把 testid 挂到了图标上。

    **`node_id` 必须是后端返回的真实主键**。
    """
    return page.get_by_test_id(f"tree-expand-{node_type}-{node_id}")


def expand_node(page: Page, node_type: str, node_id: int, timeout: float = 15.0) -> None:
    """展开一个树节点（按 testid 定位展开箭头）。

    **必须先等节点真的渲染出来**：树数据是异步回来的
    （`GET /baselines/functions`），用例进页面后往往树还没到。
    早先这里是「取不到 switcher 就**静默 return**」——展开从未发生，
    功能点（懒加载）永远不会出现，调用方接着等 15 秒
    `to_have_count(1)` 也只能等到超时。

    表现是「**同样的用例每次跑的失败集合都不一样**」——典型的竞态，
    机器一慢就暴露（跑全量 e2e 时必现，单跑有时能过）。

    所以这里改成**等节点出现**再点：节点没出来就是明确的失败，
    而不是悄悄跳过展开。

    **已展开就不点**（否则会折叠回去，是反效果）：展开状态用图标上的
    标准 ARIA 属性 `aria-expanded` 判断，不用 antd 内部类名。
    """
    switcher = tree_switcher(page, node_type, node_id)
    expect(switcher).to_have_count(1, timeout=int(timeout * 1000))
    if switcher.get_attribute("aria-expanded") == "true":
        return
    switcher.click()
    expect(switcher).to_have_attribute("aria-expanded", "true")


def node_op(page: Page, node_type: str, node_id: int, action: str) -> None:
    """打开节点的 `⋯` 菜单并点某一项。

    T164 把「铺在节点上的文字按钮」全部收进了 hover 才显形的下拉菜单，
    所以原来一句 `get_by_test_id("delete-module-3").click()` 变成三步：
    悬浮节点 → 点 `⋯` → 点菜单项。

    `action` = `add-function` / `add-point` / `rename` / `migrate` /
    `archive` / `labels` / `delete`。

    **点菜单项之后菜单要自己收起**——不收的话下一步点页面元素会被浮层挡住，
    这类失败表现为「元素可见但点击超时」，很难查。

    **`node_id` 必须是后端返回的真实主键**。
    """
    node = baseline_node(page, node_type, node_id)
    expect(node).to_be_visible()
    # hover 让 CSS 把 `⋯` 从 opacity:0 变成 1（键盘/触屏场景下点击也能触发）
    node.hover()
    ops = page.get_by_test_id(f"baseline-ops-{node_type}-{node_id}")
    expect(ops).to_be_visible()
    ops.click()
    item = page.locator(".ant-dropdown:visible").get_by_test_id(
        f"baseline-op-{action}-{node_type}-{node_id}"
    )
    expect(item).to_be_visible()
    item.click()
    expect(page.locator(".ant-dropdown:visible")).to_have_count(0)


def pick_select_option(page: Page, label: str, option: str) -> None:
    """在 antd Select 里选一项。

    多选 Select 选完不会自己收起，dropdown 浮在 Modal 之上会挡住按钮；
    但单选的 dropdown 选完就关了，这时再按 Esc 会把整个 Modal 也关掉，
    所以只在 dropdown 还开着的时候才收。

    **先等 Select 可用再点**：有些 Select 的选项是**异步加载**的
    （比如「模板」下拉要等 `listAvailablePromptTemplates` 回来才不 disabled）。
    Select 处于 disabled 时点击是**静默无效**的——dropdown 永远不开，
    后面等选项就会超时。这是个**已存在的竞态**，机器一慢就暴露
    （T115 加了会真起 pytest 子进程的 e2e 用例后跑过一次）。
    所以这里先等 `.ant-select-disabled` 消失再点。
    """
    select = page.locator(".ant-form-item", has_text=label).locator(".ant-select").first
    # 等选项异步加载完（disabled 期间点击无效）
    expect(select).not_to_have_class(re.compile(r"ant-select-disabled"))
    select.click()
    page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text=option
    ).first.click()
    dropdown = page.locator(".ant-select-dropdown:visible")
    if dropdown.count():
        page.keyboard.press("Escape")
    expect(dropdown).to_have_count(0)


def visible_modal(page: Page) -> Locator:
    return page.locator(".ant-modal:visible").last


def modal_titled(page: Page, title: str) -> Locator:
    """按标题定位弹窗。

    标签弹窗与「清除标签」弹窗会叠在一起，`.last` 未必是最上层，
    按标题取才不会点错。
    """
    return page.locator(".ant-modal:visible").filter(has_text=title).last


def click_save(page: Page) -> None:
    """弹窗里的「保存」——限定在可见弹窗内，避免撞上保留策略的保存按钮。"""
    visible_modal(page).get_by_role("button", name="保存").click()


def expect_form_error(page: Page, text: str) -> None:
    """表单校验提示就地渲染在字段下方，不是 toast。"""
    expect(page.locator(".ant-form-item-explain-error").filter(has_text=text)).to_be_visible()


def wait_modal_closed(page: Page) -> None:
    """等弹窗关掉——弹窗的遮罩会挡住底下的树节点。"""
    expect(page.locator(".ant-modal:visible")).to_have_count(0)


def confirm_modal(page: Page, ok_text: str) -> None:
    """点二次确认框（`modal.confirm`）上的确认按钮。

    **必须 `exact=True`**：T164 的确认按钮文案是「归档」「取消归档」「删除」，
    而「取消归档」里含「归档」、页面别处还有「取消」——模糊匹配会命中多个。

    **不在这里断言「弹窗已关闭」**：确认后的业务结果可能是「关掉确认框、
    紧接着又弹另一个弹窗」——删非空模块就是这条路（409 → `MODULE_NOT_EMPTY`
    → 弹出「先迁移或删除功能」的那个框）。断言关闭会把正常业务当成失败，
    收尾状态交给各自用例按自己的预期断言。
    """
    modal = page.locator(".ant-modal:visible")
    expect(modal).to_be_visible()
    modal.get_by_role("button", name=ok_text, exact=True).click()


def wait_drawer_settled(page: Page, anchor: Locator, timeout: float = 5.0) -> None:
    """等抽屉滑入动画结束。

    antd 的 Drawer 用 `transform: translateX()` 滑入，**动画期间元素已在 DOM 里、
    Playwright 也认为它「可见」**——此时截图会拍到半截抽屉（右侧被裁掉）。

    这里不猜 antd 的内部类名，直接盯住抽屉里的锚点：
    等它完整落在视口内（`x + width <= 视口宽`），说明动画已经走完。
    """
    viewport_width = page.viewport_size["width"] if page.viewport_size else 0
    deadline = time.time() + timeout
    while time.time() < deadline:
        box = anchor.bounding_box()
        if box is not None and box["x"] + box["width"] <= viewport_width + 1:
            return
        page.wait_for_timeout(100)
