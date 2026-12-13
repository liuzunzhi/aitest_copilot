"""增量分析的**新旧两条链路**共用的 e2e 造数与页面操作（15 期 T244）。

**为什么单独建这个模块**：

旧轨退役（T244）后，`test_incremental_ui.py` 里的造数 helper 被
`test_match_analysis_ui.py` / `test_match_solidify_ui.py` /
`test_incremental_match_fix_ui.py` 三个**新链路**用例文件 import。
留着它叫「增量分析（旧轨）」的模块会误导人，而且一旦旧轨用例全部迁走，
这个文件名就只剩「新链路的公共依赖」这一个含义。

故把共用部分提到本文件，**旧轨用例文件迁走后本文件即新链路的公共层**。

**造数口径**（三条铁律）：

1. **项目 / 成员 / 文档 / 快照 / 分析记录走真实接口**——只有 UI 负责被验证的那一步；
2. **匹配结果行按真实表结构补写**（`seed_match_results`）——
   `MockProvider` 默认只判「新增」，主表（只收 changed / affected）因此一行都没有，
   不补写就点不到【应用变更】；
3. **id 全部来自接口返回的真实主键**，脚本里不写死数字。
"""

from __future__ import annotations

from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name

# --------------------------------------------------------------------------
# 造数：基线结构
# --------------------------------------------------------------------------


def _headers(api, token: str | None = None) -> dict:
    """鉴权头（默认用 admin 令牌）。"""
    return {"Authorization": f"Bearer {token or api.admin_token}"}


def create_module(api, project_id: int, name: str) -> dict:
    """建一个基线模块。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/modules",
        data={"name": name},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return response.json()


def create_function(api, project_id: int, module_id: int, name: str) -> dict:
    """建一个基线功能。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/baselines/functions",
        data={"module_id": module_id, "name": name},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return response.json()


# --------------------------------------------------------------------------
# 造数：文档与基线快照
# --------------------------------------------------------------------------


def upload_and_activate(
    api, project_id: int, doc_md: str, filename: str = "需求文档.md"
) -> dict:
    """上传一份 markdown 并确认生效（**只有生效版本才能参与分析**）。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/documents",
        multipart={
            "file": {
                "name": filename,
                "mimeType": "text/markdown",
                "buffer": doc_md.encode("utf-8"),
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


def approve_snapshot(api, project_id: int, make_user) -> dict:
    """提交基线审核并由**另一位**项目管理员通过，得到 approved 快照。

    **为什么要换人审**：单管理员环境下自审受系统配置
    `allow_baseline_self_approval` 控制，走双审更稳（不依赖配置）。
    """
    from tests.e2e.support import USER_PASSWORD, token_for

    reviewer = make_user()
    api.add_member(project_id, reviewer["id"], "project_admin")
    reviewer_token = token_for(api.ctx, reviewer["username"], USER_PASSWORD)

    submit = api.ctx.post(
        f"/api/projects/{project_id}/baselines/reviews/submit",
        data={"comment": "e2e 造快照"},
        headers=_headers(api),
    )
    assert submit.status in (200, 201), submit.text()
    pending = api.ctx.get(
        f"/api/projects/{project_id}/baselines/revisions?status=submitted",
        headers=_headers(api),
    ).json()["items"]
    assert pending, "应有一条审核中的快照"

    approve = api.ctx.post(
        f"/api/projects/{project_id}/baselines/reviews/{pending[0]['id']}/approve",
        data={"comment": "e2e 通过"},
        headers=_headers(api, reviewer_token),
    )
    assert approve.status == 200, approve.text()
    return approve.json()


def list_chapters(api, project_id: int, uploaded: dict) -> list[dict]:
    """取章节（**扁平化**，顺序与文档一致）。"""
    response = api.ctx.get(
        f"/api/projects/{project_id}/documents/{uploaded['document']['id']}"
        f"/versions/{uploaded['version']['id']}/chapters",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    flat: list[dict] = []

    def walk(nodes: list[dict]) -> None:
        for node in nodes:
            flat.append(node)
            walk(node.get("children", []))

    walk(response.json())
    return flat


# --------------------------------------------------------------------------
# 造数：新链路的分析记录
# --------------------------------------------------------------------------


def create_match_analysis(
    api, project_id: int, revision_id: int, chapter_ids: list[int]
) -> int:
    """建一条**新链路**分析记录（`POST /match-analyses`，只建记录不跑匹配）。"""
    response = api.ctx.post(
        f"/api/projects/{project_id}/incremental/match-analyses",
        data={"baseline_revision_id": revision_id, "chapter_ids": chapter_ids},
        headers=_headers(api),
    )
    assert response.status in (200, 201), response.text()
    return int(response.json()["analysis_id"])


# --------------------------------------------------------------------------
# 页面操作
# --------------------------------------------------------------------------


def open_project_detail(page: Page, project_name: str) -> None:
    """从**项目列表**进入项目详情。

    **必须先回列表**：详情页是 SPA 路由，`reload()` 只会重载当前详情页，
    不会退回列表——此时「列表里的那一行」根本不存在，点【详情】必然超时。
    """
    page.goto("/projects")
    page.get_by_role("row").filter(has_text=project_name).get_by_role(
        "button", name="详情"
    ).click()


def open_match_panel(page: Page, project_name: str) -> None:
    """项目详情 →「增量分析」Tab（**新链路唯一入口**，T244 旧轨退役后）。

    **15 期 T244.5**：顶层 Tab 名从「精准比对」**改回「增量分析」**——
    「精准比对」是 T239.3 实现时自起的名字，规格从未定过；双轨制过渡期结束后
    新链路成为唯一入口，入口名不该变（见 tasks.md §6 偏差 #57）。
    """
    open_project_detail(page, project_name)
    page.get_by_role("tab", name="增量分析").click()
    expect(page.get_by_test_id("match-panel")).to_be_visible()


__all__ = [
    "approve_snapshot",
    "create_function",
    "create_match_analysis",
    "create_module",
    "list_chapters",
    "open_match_panel",
    "open_project_detail",
    "upload_and_activate",
]
