"""19 期 T318d · 推导抽屉「全局归并已跳过」中文 Tag（AC-533 前端段 / D14 / F3）。

覆盖：
1. **MockProvider 真实跑一轮推导**：e2e 后端是 `MockProvider`——阶段 2 的
   `MERGE_SYSTEM_PROMPT`（`[DERIVE_MERGE_SYSTEM]`）没有分支，落到默认响应
   `{"conclusions": []}` → 解析非法 → D14 降级 `merge_skipped=true` +
   `merge_skip_reason=llm_output_invalid`（阶段 1 结果保留）。抽屉断言：
   - `baseline-derive-merge-skipped` Tag 可见，文案「全局归并已跳过 · 模型输出非法」；
   - 与「已处理章节」同行、1024 视口不折行；
   - 阶段 1 候选（模块 / 功能 / 功能点）与统计（模块 / 功能 / 功能点 / 已处理章节）仍在；
   - 抽屉不露原码（无 `merge_skipped` / `llm_output_invalid` 等），
     也不展示 `partial_failure`（F3 口径：区分只在后端 stats / API 层）。
2. **阶段 2 归并成功（路由造数）**：后端 MockProvider 不会成功走完阶段 2，
   用 `page.route` 拦 POST `.../baselines/derive` 返回一份「归并后 1 模块 2 功能」
   的成功响应（`merge_skipped=false`），断言抽屉不出现跳过 Tag、统计显示归并后的
   模块 / 功能计数；同时在该响应里带 `partial_failure=true`，断言前端仍不展示
   章节部分失败（F3 口径），截图 `ac-533-merged-count`。
"""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, Route, expect

from tests.e2e.helpers import unique_name

pytestmark = pytest.mark.e2e

DOC_NAME = "推导归并需求"

_DOC_MD = """# 推导归并需求

## 1. 账号登录

用户输入账号和密码登录，失败次数过多时锁定。

## 2. 账号退出

用户点击退出后清理会话。
"""

# 后端内部原码——界面上一个都不该出现（R19）。
_RAW_CODES = (
    "merge_skipped",
    "merge_skip_reason",
    "llm_output_invalid",
    "provider_error",
    "function_count_exceeded",
    "input_truncated",
    "partial_failure",
    "failed_chapters",
)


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


def _open_derive_modal(page: Page, project_id: int) -> None:
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible(timeout=60_000)
    page.get_by_test_id("process-baseline-subtab-function").click()
    expect(page.get_by_test_id("derive-from-document")).to_be_visible(timeout=60_000)
    page.get_by_test_id("derive-from-document").click()
    expect(page.get_by_test_id("derive-document")).to_be_visible()


def _select_doc_and_submit(page: Page) -> None:
    """选文档 → 等待生效版本异步带出 → 点【开始推导】。"""
    page.get_by_test_id("derive-document").click()
    page.locator(
        ".ant-select-dropdown:visible .ant-select-item-option",
        has_text=DOC_NAME,
    ).first.click()
    version_select = (
        page.locator(".ant-form-item", has_text="文档版本").locator(".ant-select").first
    )
    expect(version_select).not_to_have_class(re.compile("ant-select-disabled"))
    page.get_by_role("button", name="开始推导").click()


def _candidate(
    candidate_id: int,
    entity_type: str,
    name: str,
    *,
    parent_id: int | None = None,
    children: list[dict] | None = None,
) -> dict:
    return {
        "id": candidate_id,
        "parent_id": parent_id,
        "entity_type": entity_type,
        "name": name,
        "description": None,
        "ui_elements": None,
        "constraints": None,
        "expected_results": None,
        "function_desc": None,
        "api_info": None,
        "source_chapter_title": None,
        "confidence": None,
        "rationale": None,
        "status": "pending",
        "children": children,
    }


def _merged_success_detail(document_id: int, version_id: int, template_id: int) -> dict:
    """阶段 2 归并成功后的详情（归并后 1 模块 / 2 功能 / 2 功能点）。"""
    candidates = [
        _candidate(
            9001,
            "module",
            "账号模块",
            children=[
                _candidate(
                    9002,
                    "function",
                    "登录",
                    parent_id=9001,
                    children=[
                        _candidate(9003, "feature_point", "错误次数限制", parent_id=9002)
                    ],
                ),
                _candidate(
                    9004,
                    "function",
                    "退出登录",
                    parent_id=9001,
                    children=[
                        _candidate(9005, "feature_point", "会话清理", parent_id=9004)
                    ],
                ),
            ],
        )
    ]
    return {
        "id": 9000,
        "provider": "mock",
        "status": "succeeded",
        "document_id": document_id,
        "document_version_id": version_id,
        "template_id": template_id,
        "stats": {
            "chapter_count": 2,
            "processed_count": 2,
            "candidate_count": 5,
            "module_count": 1,
            "function_count": 2,
            "feature_point_count": 2,
            "skipped_chapters": [],
            # 同时造 partial_failure=true：前端本期不展示（F3 口径）。
            "failed_chapters": 1,
            "partial_failure": True,
            "context_truncated": False,
            "merge_skipped": False,
            "merge_skip_reason": None,
        },
        "error_code": None,
        "error_message": None,
        "started_at": "2026-12-31T10:00:00",
        "finished_at": "2026-12-31T10:00:05",
        "created_at": "2026-12-31T10:00:00",
        "document_name": DOC_NAME,
        "candidates": candidates,
    }


# ------------------------------------------------- AC-533：阶段 2 降级 → 中文 Tag


@pytest.mark.task("T318")
def test_ac_533_merge_skipped_ui(admin_page: Page, api, shot) -> None:
    """AC-533（前端段）：MockProvider 阶段 2 失败 → 抽屉中文 Tag + 阶段 1 候选仍在。"""
    admin_page.set_viewport_size({"width": 1024, "height": 768})
    project = api.create_project(unique_name("t318d-merge-skip"))
    project_id = int(project["id"])
    _upload_and_activate(api, project_id)

    _open_derive_modal(admin_page, project_id)
    with admin_page.expect_response(
        lambda response: response.request.method == "POST"
        and "/baselines/derive" in response.url
    ) as response_info:
        _select_doc_and_submit(admin_page)
    payload = response_info.value.json()
    stats = payload["stats"]
    # 真实后端（MockProvider）阶段 2 必然降级，且不标 partial_failure（D14 / F3）
    assert stats["merge_skipped"] is True, stats
    assert stats["merge_skip_reason"] == "llm_output_invalid", stats
    assert stats["partial_failure"] is False, stats

    # 抽屉打开，中文 Tag 可见且与「已处理章节」同行
    drawer = admin_page.get_by_test_id("derive-drawer")
    expect(drawer).to_be_visible(timeout=60_000)
    merge_tag = admin_page.get_by_test_id("baseline-derive-merge-skipped")
    expect(merge_tag).to_be_visible()
    expect(merge_tag).to_contain_text("全局归并已跳过")
    expect(merge_tag).to_contain_text("模型输出非法")
    tag_text = merge_tag.inner_text().strip()
    assert re.search(r"[a-zA-Z_]{2,}", tag_text) is None, (
        f"归并跳过 Tag 出现英文原码：{tag_text!r}"
    )

    # 1024 视口不折行：与「已处理章节」同一行，Tag 单行、不出视口
    processed_tag = drawer.locator(".ant-tag", has_text="已处理章节")
    expect(processed_tag).to_be_visible()
    # 等抽屉滑入动画结束再量坐标（动画期间整块内容带向右的 transform 偏移）
    admin_page.wait_for_timeout(600)
    processed_box = processed_tag.bounding_box()
    merge_box = merge_tag.bounding_box()
    assert processed_box is not None and merge_box is not None
    assert abs(processed_box["y"] - merge_box["y"]) <= 6, (
        f"归并跳过 Tag 与「已处理章节」不在同一行：{processed_box} vs {merge_box}"
    )
    assert merge_box["height"] <= 32, f"归并跳过 Tag 折行了：{merge_box}"
    assert merge_box["x"] + merge_box["width"] <= 1024, (
        f"归并跳过 Tag 超出 1024 视口：{merge_box}"
    )

    # 阶段 1 候选仍在（模块输入框值 + 功能 / 功能点文本）
    # MockProvider 的「示例模块」经 `normalize_name` 剥后缀 → 候选名「示例」
    tree = admin_page.get_by_test_id("derive-tree")
    expect(tree).to_be_visible()
    expect(tree).to_contain_text("示例")
    expect(tree).to_contain_text("示例功能点")
    expect(admin_page.locator("[data-testid^='derive-name-']").first).to_have_value(
        "示例"
    )

    # 模块 / 功能 / 功能点 / 已处理章节统计仍显示
    drawer_text = drawer.inner_text()
    for pattern in (
        r"模块 \d+",
        r"功能 \d+",
        r"功能点 \d+",
        r"已处理章节 \d+/\d+",
    ):
        assert re.search(pattern, drawer_text), (
            f"抽屉缺少统计项 /{pattern}/：{drawer_text!r}"
        )

    # R19：抽屉不露原码；F3：前端不展示 partial_failure
    for raw in _RAW_CODES:
        assert raw not in drawer_text, f"抽屉出现原码 {raw!r}：{drawer_text!r}"
    assert re.search(r"[a-zA-Z][a-zA-Z0-9]*_[a-zA-Z0-9_]+", drawer_text) is None, (
        f"抽屉出现机器码：{drawer_text!r}"
    )
    assert "部分失败" not in drawer_text, f"前端不应展示 partial_failure：{drawer_text!r}"

    admin_page.wait_for_timeout(300)
    shot(admin_page, "ac-533-merge-skipped", full_page=False)
    print(
        "[断言] AC-533 前端降级段：MockProvider 阶段 2 失败 → merge_skipped=true / "
        "llm_output_invalid / partial_failure=false；抽屉中文 Tag「全局归并已跳过 · "
        "模型输出非法」与已处理章节同行不折行；阶段 1 候选与统计仍在；无原码"
    )


# --------------------------------------------- AC-533：归并成功 → 归并后计数


@pytest.mark.task("T318")
def test_ac_533_merged_count_ui(admin_page: Page, api, shot) -> None:
    """AC-533：阶段 2 成功 → 抽屉无跳过 Tag、显示归并后的模块 / 功能计数。"""
    admin_page.set_viewport_size({"width": 1024, "height": 768})
    project = api.create_project(unique_name("t318d-merged"))
    project_id = int(project["id"])
    uploaded = _upload_and_activate(api, project_id)
    document_id = int(uploaded["document"]["id"])
    version_id = int(uploaded["version"]["id"])

    pattern = re.compile(r".*/baselines/derive$")

    def _fulfill_merged(route: Route) -> None:
        if route.request.method != "POST":
            route.continue_()
            return
        body = route.request.post_data_json or {}
        detail = _merged_success_detail(
            document_id=document_id,
            version_id=version_id,
            template_id=int(body.get("template_id") or 0),
        )
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(detail, ensure_ascii=False),
        )

    admin_page.route(pattern, _fulfill_merged)
    try:
        _open_derive_modal(admin_page, project_id)
        _select_doc_and_submit(admin_page)

        drawer = admin_page.get_by_test_id("derive-drawer")
        expect(drawer).to_be_visible(timeout=60_000)
        expect(drawer).to_contain_text("模块 1")
        expect(drawer).to_contain_text("功能 2")
        expect(drawer).to_contain_text("功能点 2")

        # 阶段 2 成功：不出现「全局归并已跳过」Tag
        expect(admin_page.get_by_test_id("baseline-derive-merge-skipped")).to_have_count(0)

        # 归并后的候选结构（1 模块 → 2 功能 → 2 功能点）
        expect(admin_page.locator("[data-testid^='derive-name-']").first).to_have_value(
            "账号模块"
        )
        tree = admin_page.get_by_test_id("derive-tree")
        expect(tree).to_contain_text("登录")
        expect(tree).to_contain_text("退出登录")
        expect(tree).to_contain_text("错误次数限制")
        expect(tree).to_contain_text("会话清理")

        # F3 口径：即使响应带 partial_failure=true，前端本期也不展示
        drawer_text = drawer.inner_text()
        assert "partial_failure" not in drawer_text, drawer_text
        assert "部分失败" not in drawer_text, drawer_text
        for raw in _RAW_CODES:
            assert raw not in drawer_text, f"抽屉出现原码 {raw!r}：{drawer_text!r}"

        admin_page.wait_for_timeout(300)
        shot(admin_page, "ac-533-merged-count", full_page=False)
    finally:
        admin_page.unroute(pattern)

    print(
        "[断言] AC-533 前端归并成功段：merge_skipped=false → 无跳过 Tag；"
        "统计显示归并后 模块 1 / 功能 2 / 功能点 2；partial_failure 不展示"
    )
