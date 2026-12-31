"""19 期 T312 · 基线页随回写自动刷新（AC-527 / D7 / R48）。

覆盖：
1. 打开「基线管理」→ 展开功能（功能点被懒加载并缓存）→ 点中功能点
   （详情面板显示旧值）→ 切「增量分析」→【应用变更】遇 409 冲突弹窗
   （**未确认前**事件不派发）→ 点确认写入成功（**含 confirmed 成功**才派发
   `baseline:writeback-applied`）→ 切回「基线管理」；
2. 切回后逐条断言 AC-527：
   - **不整页 reload**：注入的 `window` 标记仍在、`navigation` 计数仍为 1；
   - **树内容已更新**：功能节点出现新固化的「变更」标签（标签走 reload 重取）；
   - **已展开功能点详情是新值**：`points` 缓存已清且只为已展开功能重取
     （`feature-points` 请求数 ≥ 2），面板显示追加后的新描述；
   - 展开状态 / 选中节点保留（功能点节点仍可见、面板仍是刚才的功能点）；
   - **不轮询**：稳定后 1.5s 内不再有 `/baselines/` 请求。

造数：项目 / 模块 / 功能 / 功能点 / 文档 / 快照 / 分析记录走真实接口；匹配
结果行按真实表结构补写；模型供应商用临时默认配置指向本进程起的一次性 HTTP
mock 服务（与 `test_match_writeback_ui.py` 同款做法，用例收尾删除配置并恢复原
默认行）。
"""

from __future__ import annotations

import json
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import text

from app.llm.crypto import encrypt
from app.models.llm import LLMProviderConfig
from tests.e2e.helpers import baseline_node, expand_node, tree_switcher, unique_name
from tests.e2e.incremental_helpers import (
    _headers,
    approve_snapshot,
    create_function,
    create_match_analysis,
    create_module,
    list_chapters,
    upload_and_activate,
)
from tests.e2e.support import (
    _session,
    admin_user_id,
    mark_analysis_succeeded,
    seed_match_results,
)

pytestmark = pytest.mark.e2e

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

CONTEXT_TEXT = json.dumps(
    {
        "raw_context": "同一账号连续失败5次锁定15分钟。",
        "context_lines": {"start": 1, "end": 1},
        "ai_description": "",
        "ai_status": "skipped",
        "ai_model": None,
    },
    ensure_ascii=False,
)


# ---------------------------------------------------------------- 模型 mock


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
            name=f"e2e-t312-{uuid.uuid4().hex[:8]}",
            provider_type="openai_compat",
            base_url=base_url,
            api_key_ciphertext=encrypt("sk-e2e-t312-1234"),
            api_key_last4="1234",
            model="e2e-refresh-ui-mock",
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


# ---------------------------------------------------------------- 造数


def _prepare(api, make_user) -> dict:
    """项目 / 功能（旧约束）/ 功能点（旧描述）/ 文档 / 快照 / 分析 / 两条匹配结果。"""
    project = api.create_project(unique_name("t312-refresh"))
    project_id = int(project["id"])
    module = create_module(api, project_id, "登录模块")
    function = create_function(api, project_id, module["id"], "账号密码登录")
    function_id = int(function["id"])
    patched = api.ctx.patch(
        f"/api/projects/{project_id}/baselines/functions/{function_id}",
        data={"constraints": "旧约束"},
        headers=_headers(api),
    )
    assert patched.status == 200, patched.text()

    point = api.ctx.post(
        f"/api/projects/{project_id}/baselines/functions/{function_id}/feature-points",
        data={"name": "传输层", "function_desc": "旧功能点描述"},
        headers=_headers(api),
    )
    assert point.status in (200, 201), point.text()
    point_id = int(point.json()["id"])

    uploaded = upload_and_activate(api, project_id, DOC_MD, "t312-refresh.md")
    revision = approve_snapshot(api, project_id, make_user)
    chapters = list_chapters(api, project_id, uploaded)
    chapter_ids = [int(item["id"]) for item in chapters]
    analysis_id = create_match_analysis(
        api, project_id, int(revision["id"]), chapter_ids
    )
    base_row = {
        "root_chapter_id": chapter_ids[0],
        "category": "changed",
        "impact_level": "medium",
        "confidence": 0.92,
        "reasons": ["同一功能，字段内容变更"],
        "diff_excerpt": DIFF_AVAILABLE,
        "context_text": CONTEXT_TEXT,
    }
    rows = seed_match_results(
        analysis_id,
        [
            {
                **base_row,
                "entity_name": "账号密码登录",
                "matched_target_type": "function",
                "matched_target_id": function_id,
            },
            {
                **base_row,
                "entity_type": "feature_point",
                "entity_name": "传输层",
                "matched_target_type": "feature_point",
                "matched_target_id": point_id,
            },
        ],
    )
    mark_analysis_succeeded(analysis_id)
    return {
        "project": project,
        "project_id": project_id,
        "function_id": function_id,
        "point_id": point_id,
        "analysis_id": analysis_id,
        "row_ids": rows,
    }


def _select_row(page: Page, row_id: int) -> None:
    """勾选主表的一行（点行首复选框）。"""
    row = page.locator("tbody tr").filter(
        has=page.get_by_test_id(f"match-entity-name-{row_id}")
    ).first
    row.get_by_role("checkbox").check()


# ---------------------------------------------------------------- AC-527


@pytest.mark.task("T312")
def test_ac_527_baseline_refreshes_after_writeback_without_reload(
    admin_page: Page, api, make_user, shot
) -> None:
    """AC-527：回写成功 → 切回基线页无需 F5：树更新 + 已展开功能点详情新值。"""
    with _mock_provider() as mock:
        ctx = _prepare(api, make_user)
        project_id = ctx["project_id"]
        function_id = ctx["function_id"]
        point_id = ctx["point_id"]
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": function_id,
                    "fields": {"constraints": "新约束"},
                },
                {
                    "target_type": "feature_point",
                    "target_id": point_id,
                    "fields": {"function_desc": "新功能描述"},
                },
            ],
            ensure_ascii=False,
        )

        # 记录所有请求 URL：用来断言「已展开功能点被重取」与「无轮询」
        requests: list[str] = []
        admin_page.on("request", lambda request: requests.append(request.url))

        # ---- 1. 基线管理：展开功能（缓存功能点）→ 选中功能点看旧值 ----
        admin_page.goto(f"/projects/{project_id}")
        admin_page.get_by_role("tab", name="基线管理").click()
        expect(admin_page.get_by_test_id("baseline-keyword")).to_be_visible(
            timeout=60_000
        )
        fn_node = baseline_node(admin_page, "function", function_id)
        expect(fn_node).to_be_visible(timeout=60_000)
        assert "变更" not in fn_node.inner_text(), "回写前功能节点不应已有变更标签"
        expand_node(admin_page, "function", function_id)
        point_node = baseline_node(admin_page, "feature_point", point_id)
        expect(point_node).to_have_count(1, timeout=15_000)
        point_node.click()
        expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(
            "传输层"
        )
        detail_desc = admin_page.get_by_test_id("baseline-detail-function-desc")
        expect(detail_desc).to_contain_text("旧功能点描述")
        assert "新功能描述" not in detail_desc.inner_text(), "回写前不应出现新描述"
        admin_page.wait_for_timeout(300)
        shot(admin_page, "ac-527-before-writeback", full_page=False)

        # ---- 2. 注入标记 + 事件观察者（验证不 reload / 事件派发时机）----
        admin_page.evaluate(
            """() => {
                window.__t312Marker = 'kept';
                window.__t312Events = [];
                window.addEventListener('baseline:writeback-applied', (event) => {
                    window.__t312Events.push(event.detail || null);
                });
            }"""
        )

        # ---- 3. 增量分析 Tab：勾两行 → 应用变更 → 409 二次确认 ----
        admin_page.get_by_role("tab", name="增量分析").click()
        expect(admin_page.get_by_test_id("match-panel")).to_be_visible(timeout=30_000)
        expect(admin_page.get_by_test_id("match-entity-table")).to_be_visible(
            timeout=60_000
        )
        for row_id in ctx["row_ids"]:
            _select_row(admin_page, row_id)
        apply_btn = admin_page.get_by_test_id("match-apply-btn")
        expect(apply_btn).to_contain_text("应用变更 (2)")
        apply_btn.click()

        modal = admin_page.get_by_test_id("match-writeback-confirm-modal")
        expect(modal).to_be_visible(timeout=60_000)
        # **409 未确认 = 本批未写 → 不得派发刷新事件**
        assert admin_page.evaluate("() => window.__t312Events.length") == 0, (
            "409 未确认前不得派发 baseline:writeback-applied"
        )

        # ---- 4. 确认写入 → 成功才派发事件（恰好一次）----
        admin_page.get_by_test_id("match-writeback-confirm-ok").click()
        message = admin_page.locator(".ant-message")
        expect(message).to_contain_text(
            "已应用 2 条变更并回写字段", timeout=60_000
        )
        expect(modal).to_be_hidden(timeout=30_000)
        events = admin_page.evaluate("() => window.__t312Events")
        assert len(events) == 1, f"确认成功应只派发 1 次事件，实际：{events}"
        assert events[0]["projectId"] == project_id, f"事件项目 id 不符：{events}"
        assert events[0]["analysisId"] == ctx["analysis_id"], f"事件批次 id 不符：{events}"

        # ---- 5. 切回基线管理：无需 F5 即见新值 ----
        admin_page.get_by_role("tab", name="基线管理").click()
        expect(admin_page.get_by_test_id("baseline-keyword")).to_be_visible(
            timeout=30_000
        )

        # 不整页 reload：注入标记仍在、navigation 计数仍为 1
        assert admin_page.evaluate("() => window.__t312Marker") == "kept", (
            "切回基线页不应整页 reload"
        )
        assert admin_page.evaluate(
            "() => performance.getEntriesByType('navigation').length"
        ) == 1, "页面不得发生新的导航"

        # 树内容已更新：功能节点出现刚固化的「变更」标签
        expect(fn_node).to_contain_text("变更", timeout=15_000)

        # 已展开功能点详情是新值（缓存已清 + 只为已展开功能重取）
        expect(admin_page.get_by_test_id("baseline-detail-title")).to_have_text(
            "传输层"
        )
        expect(
            admin_page.get_by_test_id("baseline-detail-function-desc")
        ).to_contain_text("新功能描述", timeout=15_000)
        expect(point_node).to_be_visible()
        expect(point_node).to_contain_text("变更")

        # 展开状态保留：功能节点仍处于展开态，功能点节点不需要重新展开
        expect(tree_switcher(admin_page, "function", function_id)).to_have_attribute(
            "aria-expanded", "true"
        )
        # 清缓存后重取：已展开功能的 feature-points 被再次请求（首次展开 1 次 + 刷新 1 次）
        point_fetches = [url for url in requests if f"/functions/{function_id}/feature-points" in url]
        assert len(point_fetches) >= 2, (
            f"已展开功能点应被重取（缓存已清），实际 feature-points 请求 {len(point_fetches)} 次"
        )
        # 无「已刷新」提示（静默刷新）
        assert admin_page.locator(".ant-message").filter(has_text="已刷新").count() == 0

        admin_page.wait_for_timeout(300)
        shot(admin_page, "ac-527-after-writeback", full_page=False)

        # ---- 6. 不轮询：稳定后 1.5s 内不再有 /baselines/ 请求 ----
        settled = len([url for url in requests if "/baselines/" in url])
        admin_page.wait_for_timeout(1500)
        after = len([url for url in requests if "/baselines/" in url])
        assert after == settled, (
            f"基线页不得轮询：1.5s 内 /baselines/ 请求从 {settled} 涨到 {after}"
        )

        print(
            "[断言] AC-527：回写成功派发事件（409 未确认不派发）→ 切回基线页不 reload："
            "树标签更新、已展开功能点详情为新值、展开状态保留、无轮询"
        )
