"""章节引用图的基础操作（12.5 期 T143 · AC-86）。

**为什么从 `test_incremental_second_pass_ui.py` 里独立出来**（15 期 T244）：

旧文件里混着**两类**用例——「第二遍裁决」（增量分析旧轨专属，T244 退役）
与「引用图补链」（12.5 期章节引用图，**与增量分析无关**）。T244 退役旧轨时，
前者已迁移到 `test_incremental_legacy_api.py`（改成后端 API 层断言），
后者**必须原样保留**——它点的是「文档」Tab 的「引用图」入口，
**从头到尾没碰过旧「增量分析」Tab**。

独立成文件是为了让「增量分析旧轨」这个文件名**不再背着一个无关模块的用例**。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.incremental_helpers import (
    upload_and_activate,
)
from tests.e2e.incremental_helpers import (
    _headers,
)

pytestmark = pytest.mark.e2e

DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡，详见第 2 章。

## 2. 流程

下单 → 支付 → 回调。
"""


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


@pytest.mark.task("T77")
def test_ac_86_chapter_link_ui(admin_page: Page, api, shot) -> None:
    """文档版本行「引用图」入口 → 列表可见 → 管理员可补链。

    12.5 期把抽屉拆成「待评审」/「已生效」两张表，
    原本的 `chapter-link-table` 不再存在——这里定位**抽屉内容区**。
    """
    project = api.create_project(_name("inc2-links"))
    uploaded = upload_and_activate(api, project["id"], DOC_MD, "支付需求.md")
    version_id = uploaded["version"]["id"]
    document_id = uploaded["document"]["id"]

    chapters = _chapters(api, project["id"], document_id, version_id)
    assert len(chapters) >= 2, "文档应至少有两个章节"

    admin_page.reload()
    admin_page.get_by_role("row").filter(has_text=project["name"]).get_by_role(
        "button", name="详情"
    ).click()
    admin_page.get_by_role("tab", name="文档").click()
    admin_page.get_by_test_id(f"versions-{document_id}").click()
    admin_page.get_by_test_id(f"chapter-link-btn-{version_id}").click()

    drawer_body = admin_page.locator(".ant-drawer-body")
    expect(drawer_body).to_be_visible()
    expect(drawer_body).to_contain_text("该版本还没有引用关系")

    # 补一条实体引用
    admin_page.get_by_test_id("chapter-link-from-select").click()
    admin_page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option", has_text=chapters[0]["title"]
    ).first.click()
    admin_page.get_by_test_id("chapter-link-target-kind").get_by_text("实体名").click()
    admin_page.get_by_test_id("chapter-link-entity-input").fill("退款审核")
    admin_page.get_by_test_id("chapter-link-create-btn").click()
    expect(admin_page.locator(".ant-message")).to_contain_text("已补一条引用关系")

    effective_table = admin_page.get_by_test_id("chapter-link-effective-table")
    expect(effective_table).to_contain_text("退款审核")
    expect(effective_table).to_contain_text("人工")
    shot(admin_page, "chapter-links")
