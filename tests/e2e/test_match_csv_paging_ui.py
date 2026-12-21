"""**CSV 跨页补强**（15.6 期 T270 · 14-L3 · AC-449）

页面入口：项目详情 →「增量分析」Tab → 主表。

覆盖两件事（plan §2.9 的**最终口径**，**精确定义、不含糊**）：

| # | 断言 | 为什么 |
|---|---|---|
| ① **后端分页语义** | `GET .../match-results?page=1&page_size=10` → **10 条**；`page=2` → **1 条**；`total == 11` | **真触发分页**（旧用例只造 1~2 条，**分页根本没触发**——这正是 14-L3 登记的坑） |
| ② **导出不丢行** | 主表 11 条 → 导出 CSV **11 行数据**（表头 + 11） | 证明「导出的是**前端拿到的全部行**，而不是某页」 |

**⚠️ 为什么「后端分页」与「导出不丢行」要合起来看**（plan §2.9 的关键澄清）：

新链路前端一次拉 `page_size: 200`（**没有分页 UI**）→ 11 条**一次就拿完了**
→ 「跨页」在**新链路**的准确含义是「**前端拿到的是后端分页后的那一页**」。
→ 所以 AC-449 的口径是：
1. **后端真的分页**（`page_size=10` 时第 2 页只有 1 条、`total=11`）；
2. **前端导出的是它拿到的那一份**（11 条全拿 → 导出 11 条）。

**这两条合起来才覆盖 14-L3 的原意**（「导出的是全量筛选结果，不受分页影响」）。

**造数口径**：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- **11 条结果行**按真实表结构补写（`seed_match_results`）——
  `MockProvider` 默认只判新增，主表（只收 changed / affected）一行都没有；
- **分页断言走真实接口**（`GET .../match-results?page=1&page_size=10`），
  **导出断言走真实下载**（`expect_download` → 逐字读 CSV）。
"""

import csv

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.incremental_helpers import (
    approve_snapshot as _approve_snapshot,
)
from tests.e2e.incremental_helpers import (
    create_function as _create_function,
)
from tests.e2e.incremental_helpers import (
    create_match_analysis as _create_match_analysis,
)
from tests.e2e.incremental_helpers import (
    create_module as _create_module,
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
from tests.e2e.support import seed_match_results as _seed_match_results

pytestmark = pytest.mark.e2e

VIEWPORT = {"width": 1680, "height": 950}

# **11 条**（超过 `page_size=10` 一页的容量 → **分页真触发**）
ROW_COUNT = 11
PAGE_SIZE = 10

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。

## 3 支付模块

支付回调处理与对账。
"""

# 导出的**表头逐字固定**（与既有 AC-363 用例同款——CSV 表头零改动）
EXPECTED_HEADER = [
    "实体名称",
    "实体类型",
    "类别",
    "影响等级",
    "置信度",
    "匹配到的基线",
    "判定理由",
    "所属章节",
    "护栏留痕",
]


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（主表 11 行 + 下载核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(api, make_user) -> dict:
    """造一个带文档 / 快照 / 分析记录 / 11 条结果行的项目。"""
    project = api.create_project(_name("match-csv-paging"))
    module = _create_module(api, project["id"], "登录模块")
    function = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [int(item["id"]) for item in chapters]
    )

    chapter_login = by_title.get("2.1 账号密码登录") or int(chapters[3]["id"])
    # **11 条**结果行：前 10 条 `changed`、最后 1 条 `affected`——
    # **两类都要有**（主表只收 changed / affected）。
    rows = [
        {
            "root_chapter_id": chapter_login,
            "entity_name": f"实体{i:02d}",
            "matched_target_type": "function",
            "matched_target_id": int(function["id"]),
            "category": "changed" if i < ROW_COUNT - 1 else "affected",
            "impact_level": "medium",
            "confidence": 0.8,
            "reasons": [f"实体{i:02d} 与基线功能指向同一业务能力。"],
        }
        for i in range(ROW_COUNT)
    ]
    row_ids = _seed_match_results(analysis_id, rows)
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function['id']}"
        f" · 结果行 {len(row_ids)} 条 —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "function": function,
        "chapters": chapters,
        "by_title": by_title,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _match_results(api, project_id: int, analysis_id: int, *, page: int, page_size: int):
    """取匹配结果分页（**走真实接口**）。"""
    response = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}"
        f"/match-results?page={page}&page_size={page_size}",
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    return response.json()


@pytest.mark.task("T270")
def test_ac_449_match_results_endpoint_really_paginates_ui(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**① 后端分页语义**：11 条 → `page_size=10` 时第 1 页 10 条、第 2 页 1 条、`total=11`。

    **为什么必须真触发分页**：旧用例只造 1~2 条 → **分页根本没触发**
    → 「导出不受分页影响」这句 AC **验不到东西**（14-L3 登记的坑）。
    """
    ctx = _prepare(api, make_user)
    project_id = ctx["project"]["id"]
    analysis_id = ctx["analysis_id"]

    # ---- 第 1 页：10 条 ----
    first = _match_results(api, project_id, analysis_id, page=1, page_size=PAGE_SIZE)
    assert len(first["items"]) == PAGE_SIZE, (
        f"第 1 页应有 {PAGE_SIZE} 条，实际 {len(first['items'])}"
    )
    # ---- 第 2 页：1 条（**真的分页了**，不是空页）----
    second = _match_results(api, project_id, analysis_id, page=2, page_size=PAGE_SIZE)
    assert len(second["items"]) == 1, (
        f"第 2 页应有 1 条，实际 {len(second['items'])}"
    )
    # **两页不重叠**（否则是同一批数据被重复返回）
    first_ids = {int(item["id"]) for item in first["items"]}
    second_ids = {int(item["id"]) for item in second["items"]}
    assert not (first_ids & second_ids), f"两页重叠了：{first_ids & second_ids}"
    # **total == 11**（**不随 page 变**——它是全量计数）
    assert int(first["total"]) == ROW_COUNT, first["total"]
    assert int(second["total"]) == ROW_COUNT, second["total"]
    print(
        f"[断言] AC-449①：分页真触发（第 1 页 {len(first['items'])} 条 / "
        f"第 2 页 {len(second['items'])} 条 / total={first['total']}）"
    )


@pytest.mark.task("T270")
def test_ac_449_export_csv_contains_all_rows_ui(
    wide_admin_page: Page, api, make_user, shot, tmp_path
) -> None:
    """**② 导出不丢行**：主表 11 条 → 导出 CSV **11 行数据**（表头 + 11）。

    **证明的是「导出的是前端拿到的全部行」**——不是某页、不是筛选后的子集。
    """
    ctx = _prepare(api, make_user)
    project_id = ctx["project"]["id"]

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-stats")).to_be_visible(timeout=60_000)

    # **主表真的有 11 行**（先钉住「表里有 11 行」——
    # 否则「导出 11 条」可能是因为导出端点自己造的数据）
    expect(
        wide_admin_page.locator(
            "[data-testid='match-entity-table'] tbody tr.ant-table-row"
        )
    ).to_have_count(ROW_COUNT, timeout=60_000)
    print(f"[断言] 主表 {ROW_COUNT} 行在屏")

    # ---- 真实下载 + 逐字核对表头与行数 ----
    with wide_admin_page.expect_download() as info:
        wide_admin_page.get_by_test_id("match-export-btn").click()
    download = info.value
    saved = tmp_path / download.suggested_filename
    download.save_as(str(saved))
    # `utf-8-sig` 去掉导出时加的 BOM（不加 Excel 打开中文列名是乱码）
    csv_rows = list(csv.reader(saved.read_text(encoding="utf-8-sig").splitlines()))

    # **表头逐字固定**（与既有 AC-363 用例同一份清单——CSV 表头零改动）
    assert csv_rows[0] == EXPECTED_HEADER, csv_rows[0]
    # **表头 + 11 行数据**：少了说明导出丢行（14-L3 的老坑）
    assert len(csv_rows) == ROW_COUNT + 1, (
        f"CSV 应有表头 + {ROW_COUNT} 行数据，实际 {len(csv_rows)} 行"
    )
    # **导出的实体名集合 == 主表的 11 条**（不只是「行数对」）
    exported_names = {row[0] for row in csv_rows[1:]}
    expected_names = {f"实体{i:02d}" for i in range(ROW_COUNT)}
    assert exported_names == expected_names, (
        f"导出的实体名与造的不一致：缺 {expected_names - exported_names} / "
        f"多 {exported_names - expected_names}"
    )
    print(
        f"[断言] AC-449②：导出 CSV 表头逐字正确 + {ROW_COUNT} 行数据"
        f"（{download.suggested_filename}）"
    )
    shot(wide_admin_page, "t270-export-11-rows", full_page=False)
