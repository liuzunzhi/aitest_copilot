"""章节引用边的编辑与修改记录（14 期 T215 · AC-341 / AC-343）。

页面入口与 12 期一致：项目详情 →「文档」Tab → 版本历史弹窗 → 版本行 →「引用图」抽屉。

覆盖三条用户诉求：

1. **只允许改关系类型**——编辑弹窗只有「关系类型」一个可编辑项，
   底部有「源/目标错了请作废后重加」说明；
2. **作废行不可编辑**——已作废区不显示编辑按钮；
3. **修改记录可追溯**——详情弹窗的「修改记录」区展示时间 / 操作人 / 动作 / 前后值。

**不依赖模型**：需要「有边」就直接 `seed_chapter_links(...)` 造。
"""

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import SCREENSHOT_ROOT
from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import seed_chapter_links

pytestmark = pytest.mark.e2e

DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡，详见第 2 章。

## 2. 流程

下单 → 支付 → 回调。
"""


def _headers(api, token: str | None = None) -> dict:
    return {"Authorization": f"Bearer {token or api.admin_token}"}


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


def _chapters(api, project_id: int, document_id: int, version_id: int) -> list[dict]:
    """拉章节树并拍平成 {id, title} 列表。"""
    response = api.ctx.get(
        f"/api/projects/{project_id}/documents/{document_id}/versions/{version_id}/chapters",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    flat: list[dict] = []

    def walk(nodes: list[dict]) -> None:
        for node in nodes:
            flat.append({"id": node["id"], "title": node["title"]})
            walk(node["children"])

    walk(response.json())
    return flat


def _open_link_drawer(page: Page, project_name: str, document_id: int, version_id: int):
    """进「文档」Tab → 版本历史 → 版本行「引用图」，返回抽屉内容区。

    **不关版本历史弹窗**：抽屉的遮罩盖在弹窗的关闭按钮上，
    点它会被拦下超时（Drawer 的 z-index 更高）。截图改成只截抽屉区域。
    """
    page.goto("/projects")
    page.get_by_role("row").filter(has_text=project_name).get_by_role(
        "button", name="详情"
    ).click()
    page.get_by_role("tab", name="文档").click()
    page.get_by_test_id(f"versions-{document_id}").click()
    page.get_by_test_id(f"chapter-link-btn-{version_id}").click()
    return page.locator(".ant-drawer-body")


def _shot(page: Page, label: str) -> Path:
    """只截抽屉面板区域。"""
    folder = SCREENSHOT_ROOT / "T215"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{label}.png"
    page.locator(".ant-drawer-section").screenshot(path=str(path))
    return path


def _create_link_via_api(
    api,
    project_id: int,
    document_id: int,
    version_id: int,
    from_chapter_id: int,
    to_chapter_id: int,
    *,
    link_type: str = "references",
) -> dict:
    """**走真实接口**建一条引用边。

    为什么不用 `seed_chapter_links`：它是直接 INSERT 写库，**不写审计**——
    而「修改记录」区读的就是审计表。直插的边在详情里查不到任何记录，
    那是数据本来就没有记录，不是功能坏了。

    走接口建边才有 `document.chapter_link.create` 审计，
    「修改记录」区也才有东西可展示。
    """
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents/{document_id}"
        f"/versions/{version_id}/links",
        data={
            "from_chapter_id": from_chapter_id,
            "to_chapter_id": to_chapter_id,
            "link_type": link_type,
        },
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return response.json()


def _project_with_link(api, prefix: str, *, status: str = "approved") -> tuple:
    """建项目 + 上传文档 + 造一条章节型引用边。

    `status='approved'` 走**真实接口**建（有审计）；其它状态只能直插库
    （AI 产出的待评审边没有对外接口），此时**没有**创建审计。
    """
    project = api.create_project(_name(prefix))
    uploaded = _upload_and_activate(api, project["id"])
    version_id = uploaded["version"]["id"]
    document_id = uploaded["document"]["id"]
    chapters = _chapters(api, project["id"], document_id, version_id)
    assert len(chapters) >= 2, "文档应至少有两个章节"
    if status == "approved":
        _create_link_via_api(
            api,
            project["id"],
            document_id,
            version_id,
            chapters[0]["id"],
            chapters[1]["id"],
        )
    else:
        seed_chapter_links(
            version_id,
            [
                {
                    "from_chapter_id": chapters[0]["id"],
                    "to_chapter_id": chapters[1]["id"],
                    "link_type": "references",
                    "source": "ai",
                    "status": status,
                }
            ],
        )
    return project, document_id, version_id, chapters


# ------------------------------------------------------------ 编辑（仅关系类型）


@pytest.mark.task("T215")
def test_ac_341_edit_modal_only_allows_link_type(admin_page: Page, api) -> None:
    """编辑弹窗**只有「关系类型」**一个可编辑项，底部有「作废后重加」说明。"""
    project, document_id, version_id, _ = _project_with_link(api, "chlink-edit")

    drawer_body = _open_link_drawer(
        admin_page, project["name"], document_id, version_id
    )
    expect(drawer_body).to_be_visible()

    admin_page.locator("[data-testid^='chapter-link-edit-btn-']").first.click()

    modal = admin_page.get_by_test_id("chapter-link-edit-modal")
    expect(modal).to_be_visible()
    # 只有「关系类型」一个表单项——**没有**源章节 / 目标章节 / 置信度
    expect(modal.locator(".ant-form-item")).to_have_count(1)
    expect(modal).to_contain_text("关系类型")
    # 底部引导：端点错了要作废后重加
    expect(admin_page.get_by_test_id("chapter-link-edit-hint")).to_contain_text(
        "作废"
    )
    _shot(admin_page, "edit-modal")


@pytest.mark.task("T215")
def test_ac_341_edit_changes_link_type(admin_page: Page, api) -> None:
    """改成「依赖」→ 表格里的类型标签跟着变。"""
    project, document_id, version_id, _ = _project_with_link(api, "chlink-edit2")

    drawer_body = _open_link_drawer(
        admin_page, project["name"], document_id, version_id
    )
    expect(drawer_body).to_be_visible()

    admin_page.locator("[data-testid^='chapter-link-edit-btn-']").first.click()
    modal = admin_page.get_by_test_id("chapter-link-edit-modal")
    expect(modal).to_be_visible()

    admin_page.get_by_test_id("chapter-link-edit-type-select").click()
    admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="依赖"
    ).first.click()
    admin_page.get_by_test_id("chapter-link-edit-confirm-btn").click()

    expect(admin_page.locator(".ant-message")).to_contain_text("已更新关系类型")
    effective_table = admin_page.get_by_test_id("chapter-link-effective-table")
    expect(effective_table).to_contain_text("依赖")
    _shot(admin_page, "edit-done")


@pytest.mark.task("T215")
def test_ac_341_pending_link_can_be_edited(admin_page: Page, api) -> None:
    """**待评审**的行也有编辑按钮（只改类型，不改状态）。"""
    project, document_id, version_id, _ = _project_with_link(
        api, "chlink-edit3", status="pending"
    )

    drawer_body = _open_link_drawer(
        admin_page, project["name"], document_id, version_id
    )
    expect(drawer_body).to_be_visible()

    expect(
        admin_page.get_by_test_id("chapter-link-pending-table")
    ).to_be_visible()
    admin_page.locator("[data-testid^='chapter-link-edit-btn-']").first.click()
    expect(admin_page.get_by_test_id("chapter-link-edit-modal")).to_be_visible()


@pytest.mark.task("T215")
def test_ac_341_voided_link_has_no_edit_button(admin_page: Page, api) -> None:
    """已作废的行**不显示编辑按钮**（后端会返 409，给个必然失败的按钮没用）。"""
    project, document_id, version_id, _ = _project_with_link(api, "chlink-void")

    drawer_body = _open_link_drawer(
        admin_page, project["name"], document_id, version_id
    )
    expect(drawer_body).to_be_visible()

    # 先作废这条边
    admin_page.locator("[data-testid^='chapter-link-delete-btn-']").first.click()
    confirm = admin_page.locator(".ant-popconfirm:visible")
    expect(confirm).to_contain_text("确认删除这条引用关系")
    confirm.get_by_role("button", name="删除").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已删除这条引用关系")

    # 进了「已作废」区
    voided_section = admin_page.get_by_test_id("chapter-link-voided-section")
    expect(voided_section).to_be_visible()
    expect(voided_section).to_contain_text("已作废")
    # **没有编辑按钮**，也没有删除按钮
    expect(voided_section.locator("[data-testid^='chapter-link-edit-btn-']")).to_have_count(0)
    expect(
        voided_section.locator("[data-testid^='chapter-link-delete-btn-']")
    ).to_have_count(0)
    _shot(admin_page, "voided-section")


# ------------------------------------------------------------ 修改记录


@pytest.mark.task("T215")
def test_ac_343_history_shows_records(admin_page: Page, api) -> None:
    """详情弹窗的「修改记录」区展示时间 / 操作人 / 动作 / 类型前后值。"""
    project, document_id, version_id, _ = _project_with_link(api, "chlink-hist")

    drawer_body = _open_link_drawer(
        admin_page, project["name"], document_id, version_id
    )
    expect(drawer_body).to_be_visible()

    admin_page.locator("[data-testid^='chapter-link-detail-btn-']").first.click()
    modal = admin_page.get_by_test_id("chapter-link-detail-modal")
    expect(modal).to_be_visible()

    history = admin_page.get_by_test_id("chapter-link-history-table")
    expect(history).to_be_visible()
    expect(history).to_contain_text("修改记录")
    # 至少一条记录（创建）——操作人 / 动作 / 时间三列都有内容
    expect(history).to_contain_text("创建")
    expect(history).to_contain_text("admin")
    expect(history.locator("tbody tr")).not_to_have_count(0)
    _shot(admin_page, "history")


@pytest.mark.task("T215")
def test_ac_343_history_records_type_change(admin_page: Page, api) -> None:
    """编辑一次后，修改记录里能看到「引用 → 依赖」的前后值。"""
    project, document_id, version_id, _ = _project_with_link(api, "chlink-hist2")

    drawer_body = _open_link_drawer(
        admin_page, project["name"], document_id, version_id
    )
    expect(drawer_body).to_be_visible()

    # 编辑类型
    admin_page.locator("[data-testid^='chapter-link-edit-btn-']").first.click()
    expect(admin_page.get_by_test_id("chapter-link-edit-modal")).to_be_visible()
    admin_page.get_by_test_id("chapter-link-edit-type-select").click()
    admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text="依赖"
    ).first.click()
    admin_page.get_by_test_id("chapter-link-edit-confirm-btn").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已更新关系类型")

    # 再打开详情看记录
    admin_page.locator("[data-testid^='chapter-link-detail-btn-']").first.click()
    history = admin_page.get_by_test_id("chapter-link-history-table")
    expect(history).to_be_visible()
    expect(history).to_contain_text("编辑类型")
    expect(history).to_contain_text("引用 → 依赖")
    _shot(admin_page, "history-type-change")
