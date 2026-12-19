"""抽屉③段重做（15.6 期 T263 · AC-440 / AC-445）

页面入口：项目详情 →「增量分析」Tab → 主表点【详情】→ ③段。

覆盖两件事：

1. **AC-440（P0-2）**：③段出现「需求侧原文」块，且**命中行高亮**——
   高亮的是**块内第 `hit_line_index` 行**（**不是**原文行号，
   也不是 `context_lines.start`）；表格行（表头被挪到最前）偏移不同，
   必须高亮在**正确的那一行**。
2. **AC-445**：候选清单**默认折叠**并显示条数；展开后**匹配到的那条高亮**；
   存量批次（无清单存档）→ 显示「本批无候选清单存档」**且不白屏**。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 匹配结果行、候选清单存档按真实表结构补写（读走真实接口）；
- **零新端点**（T262 已把 5 个字段加进既有详情端点）。

> **文件名说明**：本 Task 的用例**独立成文件**（不与 T267 的
> `test_match_evidence_ui.py` 合并）——与 T266 的做法一致
> （各 Task 各自独立文件，**不合并**，见 tasks.md §6.2 偏差 #4）。
"""

import json

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
    mark_analysis_succeeded,
    seed_match_candidates,
    seed_match_results,
)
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

pytestmark = pytest.mark.e2e

# 抽屉宽 920 + 主表列多，同屏核对用更宽的视口。
VIEWPORT = {"width": 1680, "height": 950}

DOC_MD = """# 会员中心需求

## 1 概述

会员中心提供账号密码登录能力。

## 2 登录模块

### 2.1 账号密码登录

用户输入账号与密码完成登录。

### 2.2 登录失败次数限制

连续 5 次输入错误密码后账号被锁定。
"""

# **普通行**的原文块（5 行）：命中行在**块内第 3 行**（1-based）。
RAW_CONTEXT_PLAIN = """第一行正文
第二行正文
账号密码登录
第四行正文
第五行正文"""

# **表格行**的原文块：表头被挪到最前（`【表头】`），命中行在**块内第 3 行**。
RAW_CONTEXT_TABLE = """【表头】接口名 | 方法 | 变更类型 | 说明
|---|---|---|---|
/file/recycle/list | POST | 新增 | 分页查询回收站"""


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（抽屉 + 主表同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


def _prepare(
    api,
    make_user,
    *,
    table_row: bool = False,
    with_candidates: bool = True,
) -> dict:
    """造一个带文档 / 快照 / 分析记录 / 结果行的项目。

    - `table_row=False`：普通行（命中行在块内第 3 行）；
    - `table_row=True`：表格行（表头挪到最前，**偏移与普通行不同**——P0-2）；
    - `with_candidates=False`：**不写**候选清单存档 → 走「本批无候选清单存档」空态。
    """
    project = api.create_project(_name("match-evidence"))
    module = _create_module(api, project["id"], "登录模块")
    function_x = _create_function(api, project["id"], module["id"], "账号密码登录")
    uploaded = _upload_and_activate(api, project["id"], DOC_MD, "会员中心需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    chapters = _chapters(api, project["id"], uploaded)
    by_title = {str(item["title"]): int(item["id"]) for item in chapters}
    analysis_id = _create_match_analysis(
        api, project["id"], int(revision["id"]), [int(item["id"]) for item in chapters]
    )

    chapter_login = by_title.get("2.1 账号密码登录") or int(chapters[3]["id"])
    entity_name = "/file/recycle/list" if table_row else "账号密码登录"
    raw_context = RAW_CONTEXT_TABLE if table_row else RAW_CONTEXT_PLAIN
    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": chapter_login,
                "entity_name": entity_name,
                "matched_target_type": "function",
                "matched_target_id": int(function_x["id"]),
                "category": "affected",
                "impact_level": "high",
                "confidence": 0.92,
                "reasons": ["与基线功能指向同一个业务能力。"],
                # **原文信封**（T261 落库形态）：`hit_line_index` = 块内第 3 行
                "context_text": json.dumps(
                    {
                        "raw_context": raw_context,
                        "context_lines": {"start": 41, "end": 45},
                        "ai_description": "",
                        "ai_status": "skipped",
                        "ai_model": None,
                    },
                    ensure_ascii=False,
                ),
                "hit_line_index": 3,
            }
        ],
    )
    # **批次必须标成 `succeeded`**：前端默认只选 `succeeded` 的批次
    mark_analysis_succeeded(analysis_id)

    if with_candidates:
        seed_match_candidates(
            analysis_id,
            [
                {
                    "target_type": "function",
                    "target_id": int(function_x["id"]),
                    "name": "账号密码登录",
                    "description": "用户输入账号与密码完成登录",
                    "function_name": "登录",
                    "module_name": "登录模块",
                    "source_chapter": "2.1 账号密码登录",
                    "is_entry": False,
                    "is_ops_side": False,
                },
                {
                    "target_type": "function",
                    "target_id": int(function_x["id"]) + 1000,
                    "name": "短信验证码登录",
                    "description": "用户输入短信验证码完成登录",
                    "function_name": "登录",
                    "module_name": "登录模块",
                    "source_chapter": "2.2 登录失败次数限制",
                    "is_entry": True,
                    "is_ops_side": False,
                },
            ],
        )

    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function_x['id']}"
        f" · 结果行 id={row_ids} —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "function_x": function_x,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _open_detail(page: Page, ctx: dict) -> None:
    """打开主表某行的详情抽屉。"""
    row_id = ctx["row_ids"][0]
    page.get_by_test_id(f"match-entity-detail-{row_id}").click()
    expect(page.get_by_test_id("match-trace-drawer")).to_be_visible(timeout=60_000)


def _highlighted_line_index(page: Page) -> int:
    """高亮行在原文块里的**块内行号**（1-based；没有则 -1）。"""
    return page.evaluate(
        "() => { const el = document.querySelector"
        "(\"[data-testid='match-trace-context-hit-line']\");"
        " if (!el) return -1;"
        " const parent = el.parentElement;"
        " return Array.from(parent.children).indexOf(el) + 1; }"
    )


@pytest.mark.task("T263")
def test_ac_440_hit_line_highlight_uses_block_index(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-440 / P0-2：高亮的是**块内第 `hit_line_index` 行**（不是原文行号）。"""
    ctx = _prepare(api, make_user)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    # ③段出现「需求侧原文」块
    raw_block = wide_admin_page.get_by_test_id("match-trace-context-raw")
    expect(raw_block).to_be_visible(timeout=60_000)
    # 命中行**有高亮**（且只有一行有）
    hit_line = wide_admin_page.get_by_test_id("match-trace-context-hit-line")
    expect(hit_line).to_have_count(1)
    expect(hit_line).to_contain_text("账号密码登录")
    print("[断言] AC-440：原文块出现，命中行有高亮（块内第 3 行）")
    shot(wide_admin_page, "ac440-hit-line-highlight")

    # **高亮的是块内第 3 行**（不是原文的 `context_lines.start` = 41）
    hit_index = _highlighted_line_index(wide_admin_page)
    assert hit_index == 3, f"高亮应在块内第 3 行，实际第 {hit_index} 行"

    # **不溢出**：抽屉不出现横向滚动条
    overflow = wide_admin_page.evaluate(
        "() => { const el = document.querySelector"
        "(\"[data-testid='match-trace-drawer']\");"
        " return el.scrollWidth - el.clientWidth; }"
    )
    assert overflow <= 0, f"抽屉横向溢出 {overflow}px"
    print("[断言] 红线：抽屉无横向溢出")


@pytest.mark.task("T263")
def test_ac_440_table_row_highlight_points_to_right_line(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**表格行**的高亮在正确的那一行（表头被挪到最前，偏移与普通行不同）。"""
    ctx = _prepare(api, make_user, table_row=True)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    raw_block = wide_admin_page.get_by_test_id("match-trace-context-raw")
    expect(raw_block).to_be_visible(timeout=60_000)
    # 块首行是 `【表头】`（后端把表头挪到最前）
    expect(raw_block).to_contain_text("【表头】")
    # 命中行高亮在**块内第 3 行**（表头第 1 段、分隔行第 2 段）
    hit_line = wide_admin_page.get_by_test_id("match-trace-context-hit-line")
    expect(hit_line).to_have_count(1)
    expect(hit_line).to_contain_text("/file/recycle/list")
    hit_index = _highlighted_line_index(wide_admin_page)
    assert hit_index == 3, f"表格行的高亮应在块内第 3 行，实际第 {hit_index} 行"
    print("[断言] AC-440：表格行的高亮在正确的那一行（块内第 3 行）")
    shot(wide_admin_page, "ac440-table-row-highlight")


@pytest.mark.task("T263")
def test_ac_445_candidates_collapsed_by_default_and_hit_highlighted(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-445：候选清单**默认折叠** + 显示条数；展开后**命中的那条高亮**。"""
    ctx = _prepare(api, make_user)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    # **默认折叠**：只看到折叠入口（带条数），列表**不渲染**
    toggle = wide_admin_page.get_by_test_id("match-trace-candidates-toggle")
    expect(toggle).to_be_visible(timeout=60_000)
    expect(toggle).to_contain_text("模型这一轮看到的候选清单（2 条）")
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidate-count")
    ).to_contain_text("共 2 条")
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidates-list")
    ).to_have_count(0)
    print("[断言] AC-445：候选清单默认折叠，显示「（2 条）」")
    shot(wide_admin_page, "ac445-candidates-collapsed")

    # **展开** → 逐条列出
    toggle.click()
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidates-list")
    ).to_be_visible(timeout=30_000)
    function_id = int(ctx["function_x"]["id"])
    hit_item = wide_admin_page.get_by_test_id(
        f"match-trace-candidate-function-{function_id}"
    )
    expect(hit_item).to_be_visible()
    expect(hit_item).to_contain_text("账号密码登录")
    # **命中的那条高亮**（且只有一条命中）
    expect(wide_admin_page.get_by_test_id("match-trace-candidate-hit")).to_have_count(1)
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidate-hit")
    ).to_contain_text("命中")
    # 另一条（未命中）没有命中标记
    other = wide_admin_page.get_by_test_id(
        f"match-trace-candidate-function-{function_id + 1000}"
    )
    expect(other).to_be_visible()
    print("[断言] AC-445：展开后候选逐条列出，命中的那条带「命中」高亮")
    shot(wide_admin_page, "ac445-candidates-expanded")

    # **收起** → 列表消失
    toggle.click()
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidates-list")
    ).to_have_count(0)
    print("[断言] 收起后候选列表不再渲染")


@pytest.mark.task("T263")
def test_ac_445_empty_candidates_show_empty_state(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**存量批次**（无清单存档）→ 显示「本批无候选清单存档」，**且不白屏**。"""
    ctx = _prepare(api, make_user, with_candidates=False)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    expect(wide_admin_page.get_by_test_id("match-trace-candidates-empty")).to_be_visible(
        timeout=60_000
    )
    # **逐字相等**（不是 `to_contain_text`）——「包含」会让文案后面多几个字
    # 也照样通过（假绿）：变异测试实测过。
    expect(
        wide_admin_page.get_by_test_id("match-trace-candidates-empty")
    ).to_have_text("本批无候选清单存档")
    # **不白屏**：①段与④段照常渲染
    expect(wide_admin_page.get_by_test_id("match-trace-section-summary")).to_be_visible()
    expect(wide_admin_page.get_by_test_id("match-trace-section-path")).to_be_visible()
    print("[断言] 无清单存档 → 空态提示，页面其余部分照常渲染")
    shot(wide_admin_page, "ac445-candidates-empty")
