"""18 期 T303b · 【应用变更】字段级回写前端提示 + 二次确认（AC-516 前端段）。

覆盖：
1. 真实 HTTP 栈 + 本地 OpenAI 兼容 mock 服务 + 真实页面：
   - 首次点【应用变更】遇内容不同 → 409 → 弹窗列出字段 / 已有值 / 待写值，
     且整批未写（无标签 / 无字段变化 / 无新 revision / 无回写审计）；
   - 点【确认写入】→ 带 `confirm=true` + `confirm_fields` 重提 → 成功提示
     「已应用 N 条变更并回写字段 X（模型调用 N 次）」；
   - 基线详情（`baseline-detail-constraints` / `baseline-detail-function-desc`）
     可见回写后的内容；approved revision 数不变（不自动批准）。
2. `function_desc` 确认后**保留原值 + 追加**（19 期 T307 起不再整段覆盖；
   409 码由 `CONFIRM_REQUIRED` 改为 `CONFLICT`，用例保留、断言按新口径）。
3. 409 无 detail 时，`client.ts` 的 `CODE_TEXT` 中文兜底（不露原码）。
4. **19 期 T308**：两码分支（`CONFLICT` 二次确认弹窗 / `FIELD_MISMATCH`
   单列说明块）；`MATCH_WRITEBACK_CONFIRM_REQUIRED` 退役（未知码中文兜底）。

造数：项目 / 模块 / 功能 / 文档 / 快照 / 分析记录走真实接口；匹配结果行按真实
表结构补写；模型供应商用临时默认配置指向本进程起的一次性 HTTP mock 服务，
用例结束删除配置并恢复原默认行。
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import text

from app.llm.crypto import encrypt
from app.models.llm import LLMProviderConfig
from tests.e2e.helpers import baseline_node, unique_name as _name
from tests.e2e.incremental_helpers import (
    _headers,
    approve_snapshot,
    create_function,
    create_match_analysis,
    create_module,
    list_chapters,
    open_match_panel,
    upload_and_activate,
)
from tests.e2e.support import (
    _session,
    admin_user_id,
    count_label_mappings,
    count_labels,
    mark_analysis_succeeded,
    seed_match_results,
)

pytestmark = pytest.mark.e2e

# 主表 8 列 + 按钮同屏，默认 1280 视口下截图会裁到列边缘。
VIEWPORT = {"width": 1680, "height": 950}

DOC_MD = """# 登录需求

## 1 登录模块

### 1.1 账号密码登录

同一账号连续失败5次锁定15分钟。
"""

DIFF_AVAILABLE = {
    "diff_source": "available",
    "unavailable_reason": None,
    "hunks": [
        {
            "kind": "removed",
            "lines": ["同一账号连续失败3次锁定10分钟。"],
            "old_start": 1,
            "new_start": 0,
            "old_count": 1,
            "new_count": 0,
        },
        {
            "kind": "added",
            "lines": ["同一账号连续失败5次锁定15分钟。"],
            "old_start": 0,
            "new_start": 1,
            "old_count": 0,
            "new_count": 1,
        },
    ],
    "segments": [],
    "degraded": False,
    "degraded_reason": None,
    "old_line_count": 1,
    "new_line_count": 1,
    "added_count": 1,
    "removed_count": 1,
    "summary": "连续 3 次 → 连续 5 次",
}


@pytest.fixture
def wide_admin_page(browser, base_url, admin_storage_state):
    """更宽的已登录页面（主表 8 列 + 弹窗同屏核对）。"""
    context = browser.new_context(
        base_url=base_url, storage_state=admin_storage_state, viewport=VIEWPORT
    )
    page = context.new_page()
    page.goto("/projects")
    yield page
    context.close()


class _WritebackMock:
    """本地 OpenAI 兼容 mock 服务（只服务回写抽取调用）。"""

    def __init__(self) -> None:
        self.content = "[]"
        self.calls: list[dict] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler 约定
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    owner.calls.append(json.loads(raw))
                except ValueError:
                    owner.calls.append({})
                payload = json.dumps(
                    {
                        "choices": [{"message": {"content": owner.content}}],
                        "usage": {
                            "prompt_tokens": 10,
                            "completion_tokens": 10,
                            "total_tokens": 20,
                        },
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):  # noqa: A002
                return

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = int(self.server.server_address[1])
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def _install_mock_provider(base_url: str) -> tuple[int, list[int]]:
    """把临时 mock 服务设为全局默认供应商；返回 (新行 id, 原默认行 id 列表)。"""
    session = _session()
    try:
        prior_default_ids = [
            int(row[0])
            for row in session.execute(
                text("SELECT id FROM llm_providers WHERE is_default = 1")
            ).all()
        ]
        session.execute(text("UPDATE llm_providers SET is_default = 0 WHERE is_default = 1"))
        row = LLMProviderConfig(
            name=f"e2e-wbui-{uuid.uuid4().hex[:8]}",
            provider_type="openai_compat",
            base_url=base_url,
            api_key_ciphertext=encrypt("sk-e2e-wbui-1234"),
            api_key_last4="1234",
            model="e2e-writeback-ui-mock",
            timeout_seconds=10,
            disable_thinking=0,
            max_tokens=None,
            status="active",
            is_default=1,
            created_by=admin_user_id(),
            updated_by=admin_user_id(),
        )
        session.add(row)
        session.flush()
        provider_id = int(row.id)
        session.commit()
        return provider_id, prior_default_ids
    finally:
        session.close()


def _restore_provider(provider_id: int, prior_default_ids: list[int]) -> None:
    session = _session()
    try:
        session.execute(
            text("DELETE FROM llm_providers WHERE id = :id"), {"id": provider_id}
        )
        for prior_id in prior_default_ids:
            session.execute(
                text(
                    "UPDATE llm_providers SET is_default = 1"
                    " WHERE id = :id AND status = 'active'"
                ),
                {"id": prior_id},
            )
        session.commit()
    finally:
        session.close()


@contextmanager
def _mock_provider():
    mock = _WritebackMock()
    provider_id, prior_default_ids = _install_mock_provider(mock.base_url)
    try:
        yield mock
    finally:
        mock.close()
        _restore_provider(provider_id, prior_default_ids)


def _prepare(api, make_user, *, fields: dict[str, str]) -> dict:
    """造项目 / 功能（带既有字段值）/ 文档 / 快照 / 分析 / 匹配结果行。"""
    project = api.create_project(_name("t303b-wbui"))
    project_id = int(project["id"])
    module = create_module(api, project_id, "登录模块")
    module_id = int(module["id"])
    function = create_function(api, project_id, module_id, "账号密码登录")
    function_id = int(function["id"])
    if fields:
        patched = api.ctx.patch(
            f"/api/projects/{project_id}/baselines/functions/{function_id}",
            data=fields,
            headers=_headers(api),
        )
        assert patched.status == 200, patched.text()
        function = patched.json()

    uploaded = upload_and_activate(api, project_id, DOC_MD, "t303b-writeback.md")
    revision = approve_snapshot(api, project_id, make_user)
    chapters = list_chapters(api, project_id, uploaded)
    chapter_ids = [int(item["id"]) for item in chapters]
    analysis_id = create_match_analysis(
        api, project_id, int(revision["id"]), chapter_ids
    )
    rows = seed_match_results(
        analysis_id,
        [
            {
                "root_chapter_id": chapter_ids[0],
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": function_id,
                "category": "changed",
                "impact_level": "medium",
                "confidence": 0.92,
                "reasons": ["同一功能，字段内容变更"],
                "diff_excerpt": DIFF_AVAILABLE,
                "context_text": json.dumps(
                    {
                        "raw_context": "同一账号连续失败5次锁定15分钟。",
                        "context_lines": {"start": 1, "end": 1},
                        "ai_description": "",
                        "ai_status": "skipped",
                        "ai_model": None,
                    },
                    ensure_ascii=False,
                ),
            }
        ],
    )
    mark_analysis_succeeded(analysis_id)
    return {
        "project": project,
        "project_id": project_id,
        "module_id": module_id,
        "function_id": function_id,
        "function": function,
        "analysis_id": analysis_id,
        "row_id": rows[0],
    }


def _select_row(page: Page, row_id: int) -> None:
    """勾选主表的一行（点行首复选框）。"""
    row = page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first
    row.get_by_role("checkbox").check()


def _read_function(api, ctx: dict) -> dict:
    response = api.ctx.get(
        f"/api/projects/{ctx['project_id']}/baselines/functions",
        params={"module_id": ctx["module_id"], "page_size": 100},
        headers=_headers(api),
    )
    assert response.status == 200, response.text()
    items = response.json()["items"]
    return next(item for item in items if int(item["id"]) == ctx["function_id"])


def _revision_counts(project_id: int) -> dict[str, int]:
    session = _session()
    try:
        rows = session.execute(
            text(
                "SELECT status, COUNT(*) FROM baseline_revisions"
                " WHERE project_id = :pid GROUP BY status"
            ),
            {"pid": project_id},
        ).all()
        return {str(status): int(count) for status, count in rows}
    finally:
        session.close()


def _audit_count(project_id: int, action: str) -> int:
    session = _session()
    try:
        value = session.execute(
            text(
                "SELECT COUNT(*) FROM audit_logs"
                " WHERE project_id = :pid AND action = :action"
            ),
            {"pid": project_id, "action": action},
        ).scalar()
        return int(value or 0)
    finally:
        session.close()


def _open_baseline_function(page: Page, project_id: int, function_id: int) -> None:
    """进入「基线管理」并点中功能节点，展示右侧详情面板。"""
    page.goto(f"/projects/{project_id}")
    page.get_by_role("tab", name="基线管理").click()
    expect(page.get_by_test_id("baseline-keyword")).to_be_visible(timeout=60_000)
    node = baseline_node(page, "function", function_id)
    expect(node).to_be_visible(timeout=60_000)
    node.click()
    expect(page.get_by_test_id("baseline-detail-panel")).to_be_visible()
    expect(page.get_by_test_id("baseline-detail-title")).to_have_text("账号密码登录")


# ---------------------------------------------------------------- e2e


@pytest.mark.task("T303b")
def test_ac_516_writeback_ui_conflict_confirm_and_baseline_detail(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """409 冲突弹窗（字段/已有值/待写值）→ 确认重提成功 → 基线详情可见回写内容。"""
    with _mock_provider() as mock:
        ctx = _prepare(api, make_user, fields={"constraints": "旧约束"})
        function_id = ctx["function_id"]
        version_before = int(ctx["function"]["version_no"])
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "fields": {"constraints": "新约束"},
                }
            ],
            ensure_ascii=False,
        )

        wide_admin_page.reload()
        open_match_panel(wide_admin_page, ctx["project"]["name"])
        expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        _select_row(wide_admin_page, ctx["row_id"])
        apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")
        expect(apply_btn).to_contain_text("应用变更 (1)")
        apply_btn.click()

        # ---- 首次：409 → 弹二次确认清单，整批不写 ----
        modal = wide_admin_page.get_by_test_id("match-writeback-confirm-modal")
        expect(modal).to_be_visible(timeout=60_000)
        expect(wide_admin_page.get_by_test_id("match-writeback-conflict-field-0")).to_have_text(
            "约束条件"
        )
        expect(
            wide_admin_page.get_by_test_id("match-writeback-conflict-existing-0")
        ).to_have_text("旧约束")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-added-0")
        ).to_contain_text("+ 新约束")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-keep-original").first
        ).to_be_visible()
        expect(modal).to_contain_text("追加")
        expect(modal).not_to_contain_text("确认覆盖")
        # 等弹窗动画结束再截图（否则半透明/位置偏移）
        wide_admin_page.wait_for_timeout(400)
        shot(wide_admin_page, "t303b-conflict-confirm-modal", full_page=False)

        assert _read_function(api, ctx)["constraints"] == "旧约束", "未确认前不得回写字段"
        assert count_labels(ctx["project_id"], "function", function_id) == 0, "未确认前不得写标签"
        assert count_label_mappings(ctx["analysis_id"]) == 0, "未确认前不得写映射"
        counts = _revision_counts(ctx["project_id"])
        assert counts.get("submitted", 0) == 0, "未确认前不得生成新 revision"
        assert counts.get("approved", 0) == 1
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 0
        assert len(mock.calls) == 1, "首次 409 只调用模型抽取 1 次"
        print("[断言] AC-516（前端）：409 弹窗列出 约束条件 / 旧约束 / 新约束，未确认前整批不写")

        # ---- 确认写入：带 confirm=true + confirm_fields 重提成功 ----
        wide_admin_page.get_by_test_id("match-writeback-confirm-ok").click()
        message = wide_admin_page.locator(".ant-message")
        expect(message).to_contain_text(
            "已应用 1 条变更并回写字段 约束条件（模型调用 1 次）", timeout=60_000
        )
        # 先截图再查库：antd 提示约 3 秒后自动消失；等入场动画结束再截
        wide_admin_page.wait_for_timeout(350)
        shot(wide_admin_page, "t303b-conflict-confirm-success", full_page=False)
        expect(modal).to_be_hidden(timeout=30_000)

        function_after = _read_function(api, ctx)
        assert function_after["constraints"] == "旧约束\n新约束"
        assert int(function_after["version_no"]) == version_before + 1
        assert count_labels(ctx["project_id"], "function", function_id) == 1
        assert count_label_mappings(ctx["analysis_id"]) == 1
        counts = _revision_counts(ctx["project_id"])
        assert counts.get("submitted", 0) == 1, "应生成新 submitted revision"
        assert counts.get("approved", 0) == 1, "不得自动批准新 revision"
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 1
        assert len(mock.calls) == 2, "首次 409 + 确认重提各调用模型 1 次"
        print(
            "[断言] AC-516（前端）：确认后成功提示含回写字段 + 模型调用次数；"
            "字段追加、双审计、新 submitted revision、approved 仍 1"
        )

        # ---- 基线详情可见回写内容 ----
        _open_baseline_function(wide_admin_page, ctx["project_id"], function_id)
        constraints = wide_admin_page.get_by_test_id("baseline-detail-constraints")
        expect(constraints).to_contain_text("旧约束")
        expect(constraints).to_contain_text("新约束")
        shot(wide_admin_page, "t303b-baseline-detail-writeback")
        print("[断言] AC-516（前端）：基线详情 visible 回写内容（旧约束 + 新约束）")


@pytest.mark.task("T303b")
def test_ac_516_writeback_ui_function_desc_overwrite_confirm(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """`function_desc` 确认后**保留原值 + 追加**（T307 起不再覆盖）。

    用例名保留（改断言不删用例）：409 码由 `CONFIRM_REQUIRED` 改为
    `CONFLICT`（`reason=append_conflict`），确认后字段值 = 原值 + 换行 + 新句。
    """
    with _mock_provider() as mock:
        ctx = _prepare(api, make_user, fields={"function_desc": "旧描述"})
        function_id = ctx["function_id"]
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "fields": {"function_desc": "新描述"},
                }
            ],
            ensure_ascii=False,
        )

        wide_admin_page.reload()
        open_match_panel(wide_admin_page, ctx["project"]["name"])
        expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        _select_row(wide_admin_page, ctx["row_id"])
        wide_admin_page.get_by_test_id("match-apply-btn").click()

        modal = wide_admin_page.get_by_test_id("match-writeback-confirm-modal")
        expect(modal).to_be_visible(timeout=60_000)
        expect(
            wide_admin_page.get_by_test_id("match-writeback-conflict-field-0")
        ).to_have_text("功能描述")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-conflict-existing-0")
        ).to_have_text("旧描述")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-added-0")
        ).to_contain_text("+ 新描述")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-keep-original").first
        ).to_be_visible()
        expect(modal).to_contain_text("追加")
        expect(modal).not_to_contain_text("确认覆盖")
        wide_admin_page.wait_for_timeout(400)
        shot(wide_admin_page, "t303b-function-desc-append-confirm-modal", full_page=False)

        wide_admin_page.get_by_test_id("match-writeback-confirm-ok").click()
        message = wide_admin_page.locator(".ant-message")
        expect(message).to_contain_text(
            "已应用 1 条变更并回写字段 功能描述（模型调用 1 次）", timeout=60_000
        )
        wide_admin_page.wait_for_timeout(350)
        shot(wide_admin_page, "t303b-function-desc-append-confirm-success", full_page=False)

        function_after = _read_function(api, ctx)
        assert function_after["function_desc"] == "旧描述\n新描述", (
            "T307 起 function_desc 确认后是「保留原值 + 追加」，不再整段覆盖"
        )
        assert count_labels(ctx["project_id"], "function", function_id) == 1
        counts = _revision_counts(ctx["project_id"])
        assert counts.get("submitted", 0) == 1
        assert counts.get("approved", 0) == 1, "不得自动批准新 revision"

        _open_baseline_function(wide_admin_page, ctx["project_id"], function_id)
        desc = wide_admin_page.get_by_test_id("baseline-detail-function-desc")
        expect(desc).to_contain_text("旧描述")
        expect(desc).to_contain_text("新描述")
        shot(wide_admin_page, "t303b-baseline-detail-function-desc")
        print("[断言] AC-516/AC-520（前端）：function_desc 确认后保留原值 + 追加，基线详情两者皆可见")


@pytest.mark.task("T303b")
def test_ac_516_writeback_ui_code_text_chinese(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """409 无 detail 时 `CODE_TEXT` 中文兜底；退役码走未知码中文兜底（不露原码）。"""
    ctx = _prepare(api, make_user, fields={"constraints": "旧约束"})
    responses = [
        {"code": "MATCH_WRITEBACK_CONFLICT", "message": "MATCH_WRITEBACK_CONFLICT"},
        {
            "code": "MATCH_WRITEBACK_FIELD_MISMATCH",
            "message": "MATCH_WRITEBACK_FIELD_MISMATCH",
        },
        {
            # T308：已退役的码（旧版本可能仍返回）→ 未知码中文兜底
            "code": "MATCH_WRITEBACK_CONFIRM_REQUIRED",
            "message": "MATCH_WRITEBACK_CONFIRM_REQUIRED",
        },
    ]
    calls = {"count": 0}

    def handler(route):
        index = min(calls["count"], len(responses) - 1)
        body = responses[index]
        calls["count"] += 1
        route.fulfill(
            status=409,
            content_type="application/json",
            body=json.dumps(body, ensure_ascii=False),
        )

    wide_admin_page.route(re.compile(r".*/match-results/apply"), handler)
    wide_admin_page.reload()
    open_match_panel(wide_admin_page, ctx["project"]["name"])
    expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
        timeout=60_000
    )
    _select_row(wide_admin_page, ctx["row_id"])
    apply_btn = wide_admin_page.get_by_test_id("match-apply-btn")

    # ① CONFLICT 无 detail → CODE_TEXT 中文；不弹二次确认弹窗
    apply_btn.click()
    message = wide_admin_page.locator(".ant-message")
    expect(message).to_contain_text(
        "回写内容与现有内容不同，请确认后再应用", timeout=30_000
    )
    expect(wide_admin_page.get_by_test_id("match-writeback-confirm-modal")).to_have_count(0)
    assert "MATCH_WRITEBACK_CONFLICT" not in wide_admin_page.locator("body").inner_text()

    # ② FIELD_MISMATCH 无 detail → 仍走 CODE_TEXT 中文；不弹二次确认、也不出说明块
    apply_btn.click()
    expect(message).to_contain_text(
        "回写内容不符合字段要求，本次未写入任何内容", timeout=30_000
    )
    expect(wide_admin_page.get_by_test_id("match-writeback-confirm-modal")).to_have_count(0)
    expect(wide_admin_page.get_by_test_id("match-writeback-mismatch-block")).to_have_count(0)
    assert (
        "MATCH_WRITEBACK_FIELD_MISMATCH"
        not in wide_admin_page.locator("body").inner_text()
    )

    # ③ 已退役的 CONFIRM_REQUIRED → 未知码中文兜底，界面不露原码
    apply_btn.click()
    expect(message).to_contain_text("请求失败", timeout=30_000)
    assert (
        "MATCH_WRITEBACK_CONFIRM_REQUIRED"
        not in wide_admin_page.locator("body").inner_text()
    )
    assert calls["count"] == 3
    shot(wide_admin_page, "t303b-code-text-chinese")
    print("[断言] T308：409 无 detail 时中文兜底，退役码走未知码兜底，不露原码")


# ---------------------------------------------------------------- 19 期 T308 两码分支

# AC-523：两段内容不同的合法四段结构
API_INFO_A = (
    "接口路径：/api/auth/login\n"
    "请求方式：POST\n"
    "请求数据：username、password\n"
    "返回数据：code、data"
)
API_INFO_B = (
    "接口路径：/api/auth/login/v2\n"
    "请求方式：PUT\n"
    "请求数据：username、password、captcha\n"
    "返回数据：code、data、token"
)
# AC-522：被写进 api_info 的约束类句子（非四段结构）
CONSTRAINT_SENTENCE = "登录失败响应应包含剩余失败次数"


@pytest.mark.task("T308")
def test_ac_520_writeback_ui_confirm_modal_appends_keep_original(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-520 前端段：CONFLICT 弹二次确认 — 新增行 `+` 前缀 + 原有内容保留 + 无覆盖文案。"""
    with _mock_provider() as mock:
        ctx = _prepare(
            api, make_user, fields={"function_desc": "用户输入账号和密码完成登录。"}
        )
        function_id = ctx["function_id"]
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "fields": {"function_desc": "处理账号密码登录失败，返回剩余可尝试次数提示。"},
                }
            ],
            ensure_ascii=False,
        )

        wide_admin_page.reload()
        open_match_panel(wide_admin_page, ctx["project"]["name"])
        expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        _select_row(wide_admin_page, ctx["row_id"])
        wide_admin_page.get_by_test_id("match-apply-btn").click()

        modal = wide_admin_page.get_by_test_id("match-writeback-confirm-modal")
        expect(modal).to_be_visible(timeout=60_000)
        expect(
            wide_admin_page.locator(".ant-modal-title").filter(
                has_text="确认追加回写内容并应用？"
            )
        ).to_be_visible()
        expect(wide_admin_page.get_by_test_id("match-writeback-conflict-field-0")).to_have_text(
            "功能描述"
        )
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-keep-original").first
        ).to_be_visible()
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-keep-original").first
        ).to_have_text("原有内容保留")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-conflict-existing-0")
        ).to_have_text("用户输入账号和密码完成登录。")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-confirm-added-0")
        ).to_contain_text("+ 处理账号密码登录失败，返回剩余可尝试次数提示。")
        expect(modal).to_contain_text("新增 1 行")
        expect(modal).not_to_contain_text("确认覆盖")
        expect(modal).not_to_contain_text("覆盖现有")
        wide_admin_page.wait_for_timeout(400)
        shot(wide_admin_page, "AC-520-confirm-modal", full_page=False)

        # 1024 视口：弹窗不溢出（不折行、不横向滚动）
        wide_admin_page.set_viewport_size({"width": 1024, "height": 768})
        expect(modal).to_be_visible()
        box = modal.bounding_box()
        assert box is not None, "弹窗应有可见包围盒"
        assert box["x"] >= -1 and box["x"] + box["width"] <= 1024 + 16
        assert modal.evaluate("(el) => el.scrollWidth > el.clientWidth + 1") is False
        shot(wide_admin_page, "AC-520-confirm-modal-1024", full_page=False)
        wide_admin_page.set_viewport_size(VIEWPORT)

        # 未确认前整批不写
        assert _read_function(api, ctx)["function_desc"] == "用户输入账号和密码完成登录。"
        assert count_labels(ctx["project_id"], "function", function_id) == 0

        wide_admin_page.get_by_test_id("match-writeback-confirm-ok").click()
        message = wide_admin_page.locator(".ant-message")
        expect(message).to_contain_text(
            "已应用 1 条变更并回写字段 功能描述（模型调用 1 次）", timeout=60_000
        )
        wide_admin_page.wait_for_timeout(350)
        shot(wide_admin_page, "AC-520-confirm-appended", full_page=False)

        function_after = _read_function(api, ctx)
        assert function_after["function_desc"] == (
            "用户输入账号和密码完成登录。\n处理账号密码登录失败，返回剩余可尝试次数提示。"
        ), "原值仍在（逐字）+ 换行追加新句"
        print("[断言] AC-520（前端）：确认弹窗新增行 `+` 前缀 + 原有内容保留，确认后原值逐字保留并追加")


@pytest.mark.task("T308")
def test_ac_523_writeback_ui_api_info_append_confirm(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-523 前端段：存量四段 vs 新四段 → CONFLICT 弹二次确认 → 确认后追加（原四段保留）。"""
    with _mock_provider() as mock:
        ctx = _prepare(api, make_user, fields={"api_info": API_INFO_A})
        function_id = ctx["function_id"]
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "fields": {"api_info": API_INFO_B},
                }
            ],
            ensure_ascii=False,
        )

        wide_admin_page.reload()
        open_match_panel(wide_admin_page, ctx["project"]["name"])
        expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        _select_row(wide_admin_page, ctx["row_id"])
        wide_admin_page.get_by_test_id("match-apply-btn").click()

        modal = wide_admin_page.get_by_test_id("match-writeback-confirm-modal")
        expect(modal).to_be_visible(timeout=60_000)
        expect(wide_admin_page.get_by_test_id("match-writeback-conflict-field-0")).to_have_text(
            "接口信息"
        )
        expect(
            wide_admin_page.get_by_test_id("match-writeback-conflict-existing-0")
        ).to_contain_text("接口路径：/api/auth/login")
        added = wide_admin_page.get_by_test_id("match-writeback-confirm-added-0")
        expect(added).to_contain_text("+ 接口路径：/api/auth/login/v2")
        expect(added).to_contain_text("+ 请求方式：PUT")
        expect(modal).to_contain_text("新增 4 行")
        wide_admin_page.wait_for_timeout(400)
        shot(wide_admin_page, "AC-523-api-info-confirm", full_page=False)

        assert _read_function(api, ctx)["api_info"] == API_INFO_A, "未确认前不得写入"
        assert count_labels(ctx["project_id"], "function", function_id) == 0

        wide_admin_page.get_by_test_id("match-writeback-confirm-ok").click()
        message = wide_admin_page.locator(".ant-message")
        expect(message).to_contain_text(
            "已应用 1 条变更并回写字段 接口信息（模型调用 1 次）", timeout=60_000
        )
        wide_admin_page.wait_for_timeout(350)
        shot(wide_admin_page, "AC-523-api-info-appended", full_page=False)

        function_after = _read_function(api, ctx)
        assert function_after["api_info"] == f"{API_INFO_A}\n{API_INFO_B}", (
            "确认后追加；原四段逐字保留在前"
        )
        print("[断言] AC-523（前端）：两段四段结构不同 → CONFLICT 确认后追加，原四段保留")


@pytest.mark.task("T308")
def test_ac_522_writeback_ui_field_mismatch_block(
    wide_admin_page: Page, api, make_user, shot
) -> None:
    """AC-522 前端段：FIELD_MISMATCH → 单列说明块（不弹二次确认、无「确认写入」）。"""
    with _mock_provider() as mock:
        ctx = _prepare(api, make_user, fields={"constraints": "旧约束"})
        function_id = ctx["function_id"]
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "fields": {"api_info": CONSTRAINT_SENTENCE},
                }
            ],
            ensure_ascii=False,
        )

        wide_admin_page.reload()
        open_match_panel(wide_admin_page, ctx["project"]["name"])
        expect(wide_admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        _select_row(wide_admin_page, ctx["row_id"])
        wide_admin_page.get_by_test_id("match-apply-btn").click()

        block = wide_admin_page.get_by_test_id("match-writeback-mismatch-block")
        expect(block).to_be_visible(timeout=60_000)
        expect(
            wide_admin_page.get_by_test_id("match-writeback-mismatch-field-0")
        ).to_have_text("接口信息")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-mismatch-reason-0")
        ).to_contain_text("四段结构")
        expect(
            wide_admin_page.get_by_test_id("match-writeback-mismatch-text-0")
        ).to_have_text(CONSTRAINT_SENTENCE)
        # 不弹二次确认、不出现「确认写入」按钮
        expect(wide_admin_page.get_by_test_id("match-writeback-confirm-modal")).to_have_count(0)
        expect(wide_admin_page.get_by_role("button", name="确认写入")).to_have_count(0)
        wide_admin_page.wait_for_timeout(400)
        shot(wide_admin_page, "AC-522-mismatch-block", full_page=False)

        # 整批不写：一个字段都不写、标签不写、revision 不建、审计不写
        function_after = _read_function(api, ctx)
        assert function_after["api_info"] is None
        assert function_after["constraints"] == "旧约束"
        assert count_labels(ctx["project_id"], "function", function_id) == 0
        assert count_label_mappings(ctx["analysis_id"]) == 0
        counts = _revision_counts(ctx["project_id"])
        assert counts.get("submitted", 0) == 0, "整批不写：不建新 revision"
        assert counts.get("approved", 0) == 1
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 0

        # 页面不出现原码（R19）
        body_text = wide_admin_page.locator("body").inner_text()
        assert "MATCH_WRITEBACK" not in body_text
        assert "api_info" not in body_text

        # 「知道了」关闭说明块
        wide_admin_page.get_by_test_id("match-writeback-mismatch-block-ok").click()
        expect(block).to_have_count(0)
        print(
            "[断言] AC-522（前端）：FIELD_MISMATCH → 单列说明块（字段/原因/原句），"
            "不弹二次确认、无确认写入、整批不写"
        )
