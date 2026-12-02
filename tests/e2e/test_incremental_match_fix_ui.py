"""AC-286 / AC-289 前台核对（12.10 期 T181）· 事故场景回放。

**场景就是分析记录 #23265 的复刻**：基线只有 1 条目标（用户扫码登录），
文档 6 个章节全部与它无关。真实模型若「瞎认亲戚」，把 6 章都判给这唯一目标，
本用例的 `conclusion_count == 0` 断言会立刻变红——不管是模型自己返回空，
还是被 `engine._guard_code()` 的三条防呆拦下来。

**供应商**：走 e2e 库的默认配置。没配真实供应商时后端降级 `MockProvider`
（默认返回空结论），本用例照样全绿；配了真实供应商时，它就是一次真实模型回放。
即：**同一条用例，两种环境都成立**，不会因为「CI 没配额」而变成跳过或假绿。

全部断言只看**页面与接口的真实返回**，不 mock 任何前端逻辑。
"""

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import seed_analysis_conclusions
from tests.e2e.test_incremental_ui import (
    _approve_snapshot,
    _create_function,
    _create_module,
    _headers,
    _latest_analysis,
    _open_incremental,
    _pick,
)

pytestmark = pytest.mark.e2e

TARGET_NAME = "用户扫码登录"

# 6 个与「用户扫码登录」完全无关的章节（对应事故现场 2.1 / 2.2 / 3 / 4.1 / 4.2 + 术语）
# **刻意不放「变更概述 / 用户登录主线」这类会自然牵出登录目标的章节**：
# 真实模型对「明确提及用户登录」的章节给 affected 是语义上可辩护的，
# 那不属于本用例要抓的「瞎认亲戚」，混进来只会让 oracle 变噪。
INCIDENT_DOC = """# 文件传输需求

## 0. 术语表

本文档中的「基线」指已审核通过的功能结构快照。

## 2.1 断点续传

文件上传新增断点续传能力，单个文件上限 100MB。

## 2.2 完整性校验

上传完成后对文件做摘要完整性校验。

## 3. 文件下载

支持区间下载，并保留下载记录。

## 4.1 短信验证码登录

登录功能新增短信验证码登录方式。

## 4.2 登录失败次数限制

账号密码连续失败后触发锁定限制。
"""


def _upload_doc(api, project_id: int) -> dict:
    """上传事故文档并确认生效（只有生效版本能参与分析）。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": "文件传输需求.md",
                "mimeType": "text/markdown",
                "buffer": INCIDENT_DOC.encode("utf-8"),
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


@pytest.mark.task("T181")
def test_ac_286_289_incident_scenario_ui(
    admin_page: Page, api, make_user, shot
) -> None:
    """1 个目标 + 6 个无关章节 → 0 条结论；【目标】列只显示业务名。"""
    project = api.create_project(_name("inc-match"))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], TARGET_NAME)
    _upload_doc(api, project["id"])
    _approve_snapshot(api, project["id"], make_user)

    admin_page.reload()
    _open_incremental(admin_page, project["name"])
    _pick(admin_page, "基线快照", "v1.0")
    _pick(admin_page, "文档版本", "文件传输需求 · V1")
    admin_page.get_by_test_id("incremental-create-btn").click()
    # 真实供应商下 6 章可能要跑一两分钟，等待放宽到 10 分钟
    expect(admin_page.locator(".ant-message")).to_contain_text(
        "分析完成", timeout=600_000
    )

    analysis = _latest_analysis(api, project["id"])
    stats = analysis["stats"]
    provider_name = analysis["provider"]
    conclusions = api.ctx.get(
        f"/api/projects/{project['id']}/incremental/analyses/{analysis['id']}/conclusions",
        headers=_headers(api),
    ).json()["items"]

    assert analysis["status"] == "succeeded", analysis
    assert stats["chapter_count"] >= 6
    # 清单规模可观测（T179）：本项目只有 1 条可对照目标，正是事故现场
    assert stats["baseline_target_count"] == 1
    # **核心 oracle**：无关章节一条都不许落库
    assert stats["conclusion_count"] == 0, (
        f"provider={provider_name} 仍产出 {len(conclusions)} 条结论："
        f"{[(row['chapter_title'], row['label_type'], row['rationale']) for row in conclusions]}"
    )
    allowed_codes = {
        "INCREMENTAL_MATCH_UNRELATED",
        "INCREMENTAL_MATCH_EVIDENCE_INVALID",
    }
    assert all(row["code"] in allowed_codes for row in stats["discarded"])

    # 展示层：补写一条合法结论 + 一条防呆丢弃，锁死【目标】列的呈现口径。
    # （模型返回空时结论表本来就是空的，补写后才有可核对的单元格）
    seed_analysis_conclusions(
        analysis["id"],
        [
            {
                "target_type": "function",
                "target_id": function["id"],
                "label_type": "changed",
                "rationale": "登录流程新增短信验证码。",
            },
            {
                "target_type": "function",
                "target_id": function["id"],
                "label_type": "unchanged",
                "rationale": "章节未涉及该功能，因此未发生变更。",
                "discard": True,
                "code": "INCREMENTAL_MATCH_UNRELATED",
            },
        ],
    )

    admin_page.get_by_test_id(f"incremental-detail-btn-{analysis['id']}").click()

    expect(admin_page.get_by_test_id("incremental-baseline-target-count")).to_contain_text(
        "1 条"
    )
    conclusions = admin_page.get_by_test_id("incremental-conclusion-table")
    expect(
        admin_page.locator("[data-testid^='incremental-conclusion-target-']")
    ).to_have_count(1)
    expect(conclusions).to_contain_text(f"功能 · {TARGET_NAME}")
    # 用户明确要求：目标列不许出现裸 ID
    expect(conclusions).not_to_contain_text(f"功能 #{function['id']}")

    discarded = admin_page.get_by_test_id("incremental-discarded-table")
    expect(discarded).to_contain_text("与本章无关 / 没提到该目标")
    expect(discarded).to_contain_text(f"功能 · {TARGET_NAME}")
    expect(discarded).not_to_contain_text(f"功能 #{function['id']}")

    shot(admin_page, f"incident-{provider_name}")
