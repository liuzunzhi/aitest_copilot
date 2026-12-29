"""18 期 T303c · 【应用变更】字段级回写契约/集成 e2e（AC-516 契约段）。

覆盖：
1. 真实 HTTP 栈（`POST /match-results/apply`）+ 本地 OpenAI 兼容 mock 服务：
   - 首次 `confirm=false` 遇内容不同 → 409 `MATCH_WRITEBACK_CONFLICT`，整批不写
     （无标签 / 无新 revision / 字段未改 / 无回写审计）；
   - 带 `confirm=true` + `confirm_fields` 重提 → 200，响应带 4 个顶层扁平
     `writeback_*` 字段（`written_fields=["constraints"]`、`model_call_count=1`），
     字段换行追加、function `version_no +1`、标签/映射/新 submitted revision
     同事务写入、双审计并存且不自动批准。
2. 抽取失败（provider HTTP 500 / 非法输出）→ 502 明确错误、整批不写、不重试；
   错误消息不含模型原始响应。

造数：项目 / 模块 / 功能 / 文档 / 快照 / 分析记录走真实接口；匹配结果行按真实
表结构补写；模型供应商用临时默认配置指向本进程起的一次性 HTTP mock 服务，
用例结束删除配置并恢复原默认行。
"""

from __future__ import annotations

import json
import threading
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from sqlalchemy import text

from app.llm.crypto import encrypt
from app.models.llm import LLMProviderConfig
from tests.e2e.helpers import unique_name as _name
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
    count_label_mappings,
    count_labels,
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


class _WritebackMock:
    """本地 OpenAI 兼容 mock 服务（只服务回写抽取调用）。"""

    def __init__(self) -> None:
        self.mode = "apply"  # apply / http500 / invalid
        self.content = "[]"
        self.requests: list[dict] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - BaseHTTPRequestHandler 约定
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                try:
                    owner.requests.append(json.loads(raw))
                except ValueError:
                    owner.requests.append({})

                if owner.mode == "http500":
                    payload = b'{"error":"mock writeback extraction failed"}'
                    self.send_response(500)
                else:
                    content = (
                        "not json SECRET_RAW_RESPONSE"
                        if owner.mode == "invalid"
                        else owner.content
                    )
                    payload = json.dumps(
                        {
                            "choices": [{"message": {"content": content}}],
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
            name=f"e2e-wb-{uuid.uuid4().hex[:8]}",
            provider_type="openai_compat",
            base_url=base_url,
            api_key_ciphertext=encrypt("sk-e2e-wb-1234"),
            api_key_last4="1234",
            model="e2e-writeback-mock",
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


def _prepare_project(api, make_user, *, existing_constraints: str | None) -> dict:
    project = api.create_project(_name("t303c-wb"))
    project_id = int(project["id"])
    module = create_module(api, project_id, "登录模块")
    module_id = int(module["id"])
    function = create_function(api, project_id, module_id, "账号密码登录")
    function_id = int(function["id"])
    if existing_constraints is not None:
        patched = api.ctx.patch(
            f"/api/projects/{project_id}/baselines/functions/{function_id}",
            data={"constraints": existing_constraints},
            headers=_headers(api),
        )
        assert patched.status == 200, patched.text()
        function = patched.json()

    uploaded = upload_and_activate(api, project_id, DOC_MD, "t303c-writeback.md")
    revision = approve_snapshot(api, project_id, make_user)
    chapters = list_chapters(api, project_id, uploaded)
    chapter_ids = [int(item["id"]) for item in chapters]
    analysis_id = create_match_analysis(api, project_id, int(revision["id"]), chapter_ids)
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
                "reasons": ["同一功能，约束条件变更"],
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
        "project_id": project_id,
        "module_id": module_id,
        "function_id": function_id,
        "function": function,
        "analysis_id": analysis_id,
        "row_id": rows[0],
        "chapters": chapters,
    }


def _apply_url(ctx: dict) -> str:
    return (
        f"/api/projects/{ctx['project_id']}/incremental/analyses/"
        f"{ctx['analysis_id']}/match-results/apply"
    )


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


def _audit_count(project_id: int, action: str, target_id: int | None = None) -> int:
    session = _session()
    try:
        if target_id is None:
            value = session.execute(
                text(
                    "SELECT COUNT(*) FROM audit_logs"
                    " WHERE project_id = :pid AND action = :action"
                ),
                {"pid": project_id, "action": action},
            ).scalar()
        else:
            value = session.execute(
                text(
                    "SELECT COUNT(*) FROM audit_logs"
                    " WHERE project_id = :pid AND action = :action"
                    " AND target_id = :tid"
                ),
                {"pid": project_id, "action": action, "tid": str(target_id)},
            ).scalar()
        return int(value or 0)
    finally:
        session.close()


def _mock_system_prompts(requests: list[dict]) -> list[str]:
    prompts: list[str] = []
    for request in requests:
        messages = request.get("messages") or []
        system = next(
            (item.get("content", "") for item in messages if item.get("role") == "system"),
            "",
        )
        prompts.append(str(system))
    return prompts


# ---------------------------------------------------------------- 集成 e2e


@pytest.mark.task("T303c")
def test_ac_516_apply_conflict_then_confirm_e2e(api, make_user) -> None:
    """首次 409 整批不写 → confirm=true + confirm_fields 重提成功且 4 扁平字段齐全。"""
    with _mock_provider() as mock:
        ctx = _prepare_project(api, make_user, existing_constraints="旧约束")
        function_before = ctx["function"]
        version_before = int(function_before["version_no"])
        mock.content = json.dumps(
            [
                {
                    "target_type": "function",
                    "target_id": ctx["function_id"],
                    "fields": {"constraints": "新增约束"},
                }
            ],
            ensure_ascii=False,
        )
        items = [
            {
                "target_type": "function",
                "target_id": ctx["function_id"],
                "label_type": "changed",
            }
        ]

        # ---- ① 首次 confirm=false：内容不同 → 409 整批不写 ----
        first = api.ctx.post(_apply_url(ctx), data={"items": items}, headers=_headers(api))
        assert first.status == 409, first.text()
        first_body = first.json()
        assert first_body["code"] == "MATCH_WRITEBACK_CONFLICT"
        assert first_body["detail"] == [
            {
                "field": "constraints",
                "existing": "旧约束",
                "incoming": "新增约束",
                "reason": "append_conflict",
            }
        ]
        function_after_409 = _read_function(api, ctx)
        assert function_after_409["constraints"] == "旧约束"
        assert int(function_after_409["version_no"]) == version_before
        assert count_labels(
            ctx["project_id"], "function", ctx["function_id"]
        ) == 0, "409 后不得写标签"
        assert count_label_mappings(ctx["analysis_id"]) == 0, "409 后不得写映射"
        assert _revision_counts(ctx["project_id"]).get("submitted", 0) == 0
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 0
        assert len(mock.requests) == 1, "首次 409 只调用模型抽取 1 次"
        print("[断言] AC-516：首次 confirm=false → 409 MATCH_WRITEBACK_CONFLICT，整批不写")

        # ---- ② confirm=true + confirm_fields 重提：追加 + 标签 + 新 revision + 双审计 ----
        apply_audits_before = _audit_count(
            ctx["project_id"], "baseline.function.update", ctx["function_id"]
        )
        second = api.ctx.post(
            _apply_url(ctx),
            data={
                "items": items,
                "confirm": True,
                "confirm_fields": ["constraints"],
            },
            headers=_headers(api),
        )
        assert second.status == 200, second.text()
        body = second.json()
        assert body["reviewed_count"] == 1
        assert body["skipped_missing"] == 0
        assert body["writeback_written_fields"] == ["constraints"]
        assert body["writeback_conflicts"] == []
        assert body["writeback_needs_confirm"] == []
        assert body["writeback_model_call_count"] == 1
        assert set(body) == {
            "reviewed_count",
            "skipped_missing",
            "writeback_written_fields",
            "writeback_conflicts",
            "writeback_needs_confirm",
            "writeback_model_call_count",
        }

        function_after = _read_function(api, ctx)
        assert function_after["constraints"] == "旧约束\n新增约束"
        assert int(function_after["version_no"]) == version_before + 1
        assert count_labels(
            ctx["project_id"], "function", ctx["function_id"]
        ) == 1, "应用成功应写 1 条生效标签"
        assert count_label_mappings(ctx["analysis_id"]) == 1
        counts = _revision_counts(ctx["project_id"])
        assert counts.get("submitted", 0) == 1, "应生成新的 submitted revision"
        assert counts.get("approved", 0) == 1, "不得自动批准新 revision"
        assert (
            _audit_count(
                ctx["project_id"], "baseline.function.update", ctx["function_id"]
            )
            == apply_audits_before + 1
        )
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 1
        assert len(mock.requests) == 2, "第二次 apply 再调用模型抽取 1 次"
        prompts = _mock_system_prompts(mock.requests)
        assert all(
            "constraints" in prompt and "function_desc" in prompt for prompt in prompts
        ), "回写抽取 Prompt 应带四字段白名单"
        print(
            "[断言] AC-516：confirm=true → 200 + 4 个扁平 writeback_* 字段 + "
            "字段追加 + 新 submitted revision + 双审计 + 不自动批准"
        )


@pytest.mark.task("T303c")
def test_ac_516_apply_extraction_failure_writes_nothing_e2e(api, make_user) -> None:
    """抽取失败（HTTP 500 / 非法输出）→ 502 明确错误、整批不写、不重试、不泄漏原响应。"""
    with _mock_provider() as mock:
        ctx = _prepare_project(api, make_user, existing_constraints=None)
        version_before = int(ctx["function"]["version_no"])
        items = [
            {
                "target_type": "function",
                "target_id": ctx["function_id"],
                "label_type": "changed",
            }
        ]

        mock.mode = "http500"
        failed = api.ctx.post(_apply_url(ctx), data={"items": items}, headers=_headers(api))
        assert failed.status == 502, failed.text()
        assert failed.json()["code"] == "LLM_CALL_FAILED"
        assert len(mock.requests) == 1, "调用失败不重试"
        function_after = _read_function(api, ctx)
        assert function_after["constraints"] is None
        assert int(function_after["version_no"]) == version_before
        assert count_labels(ctx["project_id"], "function", ctx["function_id"]) == 0
        assert _revision_counts(ctx["project_id"]).get("submitted", 0) == 0
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 0
        print("[断言] AC-516：抽取 HTTP 500 → 502 LLM_CALL_FAILED，整批不写")

        mock.mode = "invalid"
        invalid = api.ctx.post(_apply_url(ctx), data={"items": items}, headers=_headers(api))
        assert invalid.status == 502, invalid.text()
        invalid_body = invalid.json()
        assert invalid_body["code"] == "LLM_OUTPUT_INVALID"
        assert "SECRET_RAW_RESPONSE" not in json.dumps(invalid_body, ensure_ascii=False)
        assert len(mock.requests) == 2, "非法输出不重试"
        function_after_invalid = _read_function(api, ctx)
        assert function_after_invalid["constraints"] is None
        assert int(function_after_invalid["version_no"]) == version_before
        assert count_labels(ctx["project_id"], "function", ctx["function_id"]) == 0
        assert _revision_counts(ctx["project_id"]).get("submitted", 0) == 0
        assert _audit_count(ctx["project_id"], "incremental.match.writeback") == 0
        print("[断言] AC-516：抽取非法输出 → 502 LLM_OUTPUT_INVALID，整批不写且不泄漏原响应")
