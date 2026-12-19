"""【④段】抽屉「传导链路」的逐跳置信度（15.6 期 T264 · AC-446）

页面入口：项目详情 →「增量分析」Tab → 主表点【详情】→ ④段。

覆盖四件事（AC-446）：

1. **每个跳的 Tag 后有置信度数值**（`match-trace-hop-confidence-{index}`）；
2. **低于 `path_confidence_threshold` 的跳标红**——用**自己的 class**
   （`match-trace-hop-low`）判定，**不依赖 antd 内部 class 名**
   （antd v6 的 className 一长串，全等匹配必假红）；
3. **阈值 `None` 时一律不标红**（下游方向：闸② 默认 `None`）；
4. **逐跳标红与行级「⚠ 待人工确认」不是同一个**——行级阈值由
   `low_confidence_threshold`（0.70）管、逐跳阈值由
   `path_confidence_threshold`（闸②）管，**两个变量名不能混**。

造数口径：
- 项目 / 模块 / 功能 / 文档 / 快照 / 分析记录 **全部走真实接口**；
- 匹配结果行按真实表结构补写（`graph_path` + `hop_confidence` 逐位对应，
  读走真实接口）；
- **零新端点**（T262 已把 5 个字段加进既有详情端点）。

> **文件名说明**：本 Task 的用例**独立成文件**（不与 T263 的
> `test_match_context_drawer_ui.py`、T266 的 `test_match_revoke_ui.py`、
> T267 的 `test_match_evidence_ui.py` 合并）——与既有做法一致
> （各 Task 各自独立文件，**不合并**，见 tasks.md §6.2 偏差 #4 / #12）。
"""

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.helpers import unique_name as _name
from tests.e2e.support import (
    mark_analysis_succeeded,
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
from tests.e2e.incremental_helpers import (
    _headers,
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


def _prepare(api, make_user, *, direction: str, hop_confidence: float) -> dict:
    """造一个带文档 / 快照 / 分析记录 / **带逐跳明细**的结果行的项目。

    - `direction='upstream'`：后端下发闸② **0.50**（上游固定值）→
      置信度低于 0.50 的那一跳**必须标红**；
    - `direction='downstream'`：下游闸② **默认 `None`** →
      **一律不标红**（即便置信度很低）。

    **逐跳明细的形态**：上游链的存储口径是「**引用方 → 根**」，
    累计连乘值跟着链**一起翻转**（`match_scope._reversed_hop_details`）→
    **第一项最小、末项（根）是 `1.0`**。这里照那个形态造，
    否则测的不是真实数据。
    """
    project = api.create_project(_name("match-hop"))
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
    chapter_limit = by_title.get("2.2 登录失败次数限制") or int(chapters[4]["id"])

    if direction == "upstream":
        # 存储口径「引用方 → 根」：第一项 = 整条链的连乘值、末项 = 1.0
        graph_path = [chapter_limit, chapter_login]
        hop_confidence = [
            {"chapter_id": chapter_limit, "confidence": hop_confidence, "direction": direction},
            {"chapter_id": chapter_login, "confidence": 1.0, "direction": direction},
        ]
    else:
        # 下游口径「根 → 章」：第一项 = 根（1.0）、末项 = 连乘值
        graph_path = [chapter_login, chapter_limit]
        hop_confidence = [
            {"chapter_id": chapter_login, "confidence": 1.0, "direction": direction},
            {"chapter_id": chapter_limit, "confidence": hop_confidence, "direction": direction},
        ]

    row_ids = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": chapter_login,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": int(function_x["id"]),
                "category": "affected",
                "impact_level": "high",
                # **故意低于行级阈值 0.70** → 主表出现「⚠ 待人工确认」Tag，
                # 用来验证「行级 Tag」与「逐跳标红」不是同一个。
                "confidence": 0.6,
                "reasons": ["与基线功能指向同一个业务能力。"],
                "graph_path": graph_path,
                "hop_confidence": hop_confidence,
            }
        ],
    )
    # **批次必须标成 `succeeded`**：前端默认只选 `succeeded` 的批次。
    mark_analysis_succeeded(analysis_id)

    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis_id} · 功能 id={function_x['id']}"
        f" · 结果行 id={row_ids} · 方向={direction}"
        f" · 链={graph_path} · 逐跳={[h['confidence'] for h in hop_confidence]}"
        " —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "analysis_id": analysis_id,
        "row_ids": row_ids,
    }


def _open_detail(page: Page, ctx: dict) -> None:
    """打开主表某行的详情抽屉。"""
    row_id = ctx["row_ids"][0]
    page.get_by_test_id(f"match-entity-detail-{row_id}").click()
    expect(page.get_by_test_id("match-trace-drawer")).to_be_visible(timeout=60_000)


@pytest.mark.task("T264")
def test_ac_446_hop_confidence_shown_and_low_hop_marked(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-446：④段每个跳挂置信度，**低于阈值的跳标红**。

    上游方向 → 后端下发闸② **0.50** → 置信度 `0.40` 的那一跳必须标红，
    `1.00` 的那一跳**不标红**。
    """
    ctx = _prepare(api, make_user, direction="upstream", hop_confidence=0.4)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    # ---- ⓿ 后端下发的阈值确实是闸② 的 0.50（上游固定值）----
    # **必须显式断言**：只断言「标红了」钉不住「阈值是 0.50」——
    # 若后端改成下发 0.35（0.40 仍然标红），用例照样绿。
    detail = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses"
        f"/{ctx['analysis_id']}/match-results/{ctx['row_ids'][0]}",
        headers=_headers(api),
    ).json()
    assert detail["path_confidence_threshold"] == 0.5, (
        "上游方向的闸② 阈值必须是 0.50（上游固定值），实测 "
        f"{detail['path_confidence_threshold']!r}"
    )
    assert detail["hop_confidence"] is not None, "逐跳明细必须下发"
    assert len(detail["hop_confidence"]) == len(detail["graph_path"]), (
        "逐跳明细与链必须逐位对应（AC-442）"
    )
    print(
        f"[断言] 后端下发阈值={detail['path_confidence_threshold']}"
        f" · 逐跳={[h['confidence'] for h in detail['hop_confidence']]}"
    )

    # ---- ① 每个跳的 Tag 后有置信度数值 ----
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-0")
    ).to_be_visible(timeout=60_000)
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-0")
    ).to_have_text("0.40")
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-1")
    ).to_have_text("1.00")
    shot(wide_admin_page, "ac446-hop-confidence")

    # ---- ② 低于阈值的跳标红、其余不标红 ----
    low = wide_admin_page.get_by_test_id("match-trace-hop-confidence-0")
    high = wide_admin_page.get_by_test_id("match-trace-hop-confidence-1")
    # **用自己加的 class 判定**，不靠 antd 内部 class（v6 className 一长串）
    expect(low).to_have_class(re.compile(r"match-trace-hop-low"))
    expect(high).not_to_have_class(re.compile(r"match-trace-hop-low"))

    # ---- ③ 逐跳标红 ≠ 行级「⚠ 待人工确认」Tag ----
    # 行级阈值 0.70（本行置信度 0.60 → 触发），逐跳阈值 0.50（上游闸②）
    row_tag = wide_admin_page.get_by_test_id(
        f"match-entity-lowconf-{ctx['row_ids'][0]}"
    )
    expect(row_tag).to_be_visible()
    # **两个元素不是同一个**（testid 不同 → 不是一个 DOM 节点）
    expect(row_tag).not_to_have_class(re.compile(r"match-trace-hop-low"))
    # 行级 Tag **不带**逐跳标红的 class
    expect(low).not_to_have_class(re.compile(r"match-entity-lowconf"))

    # ---- ④ 抽屉无横向溢出（实测，非目测）----
    overflow = wide_admin_page.evaluate(
        "() => { const el = document.querySelector"
        "(\"[data-testid='match-trace-section-path']\");"
        " if (!el) return -1;"
        " return el.scrollWidth - el.clientWidth; }"
    )
    assert overflow <= 0, f"④段出现横向溢出：scrollWidth - clientWidth = {overflow}"
    print("[断言] AC-446：逐跳置信度已显示、低跳标红、行级 Tag 与逐跳标红分离")


@pytest.mark.task("T264")
def test_ac_446_threshold_none_never_marks_red(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-446：**阈值 `None` 时一律不标红**（下游闸② 默认 `None`）。

    下游方向的置信度同样给 `0.40`（**比上游那条还低**）→
    阈值是 `None` 就**一跳都不标红**——「没设阈值」不是「设成 0」。
    """
    ctx = _prepare(api, make_user, direction="downstream", hop_confidence=0.4)

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    # ---- ⓿ 后端下发的阈值确实是 `None`（下游闸② 默认不设阈值）----
    detail = api.ctx.get(
        f"/api/projects/{ctx['project']['id']}/incremental/analyses"
        f"/{ctx['analysis_id']}/match-results/{ctx['row_ids'][0]}",
        headers=_headers(api),
    ).json()
    assert detail["path_confidence_threshold"] is None, (
        "下游方向的闸② 默认 `None`（不设阈值），实测 "
        f"{detail['path_confidence_threshold']!r}"
    )
    print("[断言] 后端下发阈值=None（下游闸② 默认不设阈值）")

    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-0")
    ).to_be_visible(timeout=60_000)
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-0")
    ).to_have_text("1.00")
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-1")
    ).to_have_text("0.40")

    # **没有一跳标红**（阈值 `None` → 不标红，不是「标红全部」）
    for index in (0, 1):
        expect(
            wide_admin_page.get_by_test_id(f"match-trace-hop-confidence-{index}")
        ).not_to_have_class(re.compile(r"match-trace-hop-low"))
    shot(wide_admin_page, "ac446-threshold-none")
    print("[断言] 阈值 None → 全部不标红")


@pytest.mark.task("T264")
def test_ac_446_no_hop_confidence_still_shows_chain(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """**存量批次**（无逐跳明细）→ 链路照常显示，**不显示置信度、且不白屏**。

    15.6 期之前的结果行 `hop_confidence` 是 `NULL` → 前端不能崩。
    """
    ctx = _prepare(api, make_user, direction="downstream", hop_confidence=0.4)
    # **把逐跳明细抹掉**（模拟存量行）：`graph_path` 留着，置信度没存。
    from tests.e2e.support import _session, text  # noqa: PLC0415

    session = _session()
    try:
        session.execute(
            text(
                "UPDATE incremental_match_results SET hop_confidence = NULL"
                " WHERE id = :id"
            ),
            {"id": ctx["row_ids"][0]},
        )
        session.commit()
    finally:
        session.close()

    wide_admin_page.reload()
    _open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _open_detail(wide_admin_page, ctx)

    # ④段照常渲染
    expect(wide_admin_page.get_by_test_id("match-trace-section-path")).to_be_visible()
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-0")
    ).to_be_visible(timeout=60_000)
    # **没有置信度数字**（不是 0、也不是空字符串）
    expect(
        wide_admin_page.get_by_test_id("match-trace-hop-confidence-0")
    ).to_have_count(0)
    shot(wide_admin_page, "ac446-no-hop-confidence")
    print("[断言] 存量批次：链路照常、无置信度数字、不白屏")


# --------------------------------------------------------------------------
# R17：前端源码里零硬编码阈值
# --------------------------------------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = REPO_ROOT / "web" / "src"

# **词边界**：只匹配「独立的 `0.5` / `0.7`」——
# `opacity: 0.55`、`0.75`、`fontSize: 12` 这类**不是阈值**，误伤会让断言形同虚设。
# 左边不许跟数字/字母/小数点（排除 `0.55`），右边同理（排除 `0.7px` 之类拼接）。
_THRESHOLD_LITERAL = re.compile(r"(?<![\w.])0\.[57](?![\w.])")


def _strip_ts_comments(source: str) -> str:
    """去掉 TS 的行注释与块注释，只留代码。

    **注释里写「0.70」「0.50」是文档，不是硬编码**——留着会被误判。
    （与 `tests/automation/test_clear_reason_enum.py` 同一处置。）
    """
    without_block = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//.*", "", without_block)


@pytest.mark.task("T264")
def test_ac_446_frontend_has_no_hardcoded_threshold() -> None:
    """R17：前端源码里**零硬编码** `0.5` / `0.7`（两条阈值都后端下发）。

    **为什么要有这条**：兜底常量（`?? 0.7`）看着无害，但**它会让 UI 里的
    阈值与后端实际用的阈值悄悄漂移**——运维把闸② 调成 0.8，前端还在按
    0.7 标红，用户看到的红标**是错的**。

    **变异测试**：把 `lowConfidenceThreshold={tree?.low_confidence_threshold}`
    改回 `?? 0.7` → 本用例必须变红。
    """
    assert WEB_SRC.exists(), f"前端源码目录不存在：{WEB_SRC}"
    hits: list[str] = []
    for path in sorted(WEB_SRC.rglob("*.ts*")):
        source = _strip_ts_comments(path.read_text(encoding="utf-8"))
        for lineno, line in enumerate(source.splitlines(), 1):
            if _THRESHOLD_LITERAL.search(line):
                hits.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
    assert not hits, (
        "前端源码里出现硬编码阈值 `0.5` / `0.7`（R17）：\n  "
        + "\n  ".join(hits)
        + "\n→ 两条阈值都必须由后端下发（行级 `low_confidence_threshold`、"
        "逐跳 `path_confidence_threshold`）"
    )
    print("[断言] R17：前端源码零硬编码 0.5 / 0.7")
