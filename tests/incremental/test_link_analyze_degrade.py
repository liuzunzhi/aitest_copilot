"""AC-293 / AC-294 · 引用图 AI 分析的超时 / 限流降级（12.10 期 T181.5）。

**为什么要有这个文件**：用户 2026-12-02 在真实环境实测踩到——
新建项目导入文档后点【AI 一键分析引用】，转圈几十秒后直接报错。
大概率是网络波动或并发限流，但前端只显示「模型调用失败」，用户无从下手。

两条断言：

- AC-293：provider 抛超时 / 限流 → 接口返回**专门的可行动错误码**
  （504 `LLM_TIMEOUT` / 429 `LLM_RATE_LIMITED`），**不出现未捕获异常**；
- AC-294：两阶段路径下**阶段一已完成的分块结果保留**（不全丢），
  接口返回带「已完成 N 块 / 共 M 块」的降级统计。

全部走 Mock / 假 provider，**不产生任何真实网络请求**。
"""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.common.errors import LLMRateLimited, LLMTimeout
from app.models.chapter_link import DocumentChapterLink
from app.models.llm import LLMRunLog
from tests.incremental import helpers

LINKS = (
    "/api/projects/{project_id}/documents/{document_id}"
    "/versions/{version_id}/links"
)

CHAPTERS = [
    ("1 概述", "总体说明。"),
    ("2 登录", "账号密码登录。"),
    ("2.1 登录流程", "输入账号密码后跳转首页。"),
]


def _chain(db: Session):
    admin = helpers.make_user(db)
    project = helpers.make_project(db)
    helpers.add_member(db, project, admin, "project_admin")
    document, version, rows = helpers.make_document_version(
        db, project, admin, chapters=CHAPTERS
    )
    return admin, project, document, version, rows


def _url(project, document, version) -> str:
    return LINKS.format(
        project_id=project.id, document_id=document.id, version_id=version.id
    )


class _RaisingProvider:
    """按脚本抛异常的 provider。"""

    name = "mock"

    def __init__(self, exc: Exception) -> None:
        self.exc = exc
        self.calls = []

    def chat(self, request):
        self.calls.append(request)
        raise self.exc


def _install(monkey_app, exc: Exception):
    from app.llm.provider import get_provider

    monkey_app.dependency_overrides[get_provider] = lambda: _RaisingProvider(exc)


# ---------------------------------------------------------------- AC-293


@pytest.mark.parametrize(
    ("exc", "expected_code", "expected_status"),
    [
        (LLMTimeout("调用大模型超时（超过 60 秒）"), "LLM_TIMEOUT", 504),
        (LLMRateLimited("大模型服务限流，请稍后重试"), "LLM_RATE_LIMITED", 429),
    ],
)
def test_ac_293_timeout_or_rate_limit_has_actionable_code(
    client: TestClient, db: Session, exc, expected_code, expected_status
):
    """超时 / 限流 → 专门的错误码 + 可行动文案，不是裸崩。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    _install(client.app, exc)

    response = client.post(f"{_url(project, document, version)}/analyze", headers=headers)

    assert response.status_code == expected_status, response.text
    body = response.json()
    assert body["code"] == expected_code
    # 文案必须可行动：让用户知道「稍后重试」
    assert "重试" in body["message"]

    # 运行留痕记为 failed，错误码与响应一致
    log = db.query(LLMRunLog).filter(
        LLMRunLog.task_type == "chapter_link_analyze",
        LLMRunLog.project_id == project.id,
    ).one()
    assert log is not None
    assert log.status == "failed"
    assert log.error_code == expected_code


def test_ac_293_no_unhandled_exception_in_response(client: TestClient, db: Session):
    """响应体永远是 `{code, message}`，不出现 FastAPI 的 `detail` 结构。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)
    _install(client.app, LLMTimeout("调用大模型超时（超过 60 秒）"))

    response = client.post(f"{_url(project, document, version)}/analyze", headers=headers)

    body = response.json()
    assert "code" in body
    assert "message" in body
    assert "detail" not in body


# ---------------------------------------------------------------- AC-294


def test_ac_294_stage_two_timeout_keeps_stage_one_result(
    client: TestClient, db: Session
):
    """两阶段路径：阶段二超时 → 阶段一已得的摘要**保留**，返回降级统计。"""
    from app.incremental import link_analyze as engine_module

    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)

    # 章节正文足够长 → 走两阶段（阈值 30000 字符）
    long_chapters = [(f"{i} 章", "内容" * 6000) for i in range(1, 4)]
    document, version, rows = helpers.make_document_version(
        db, project, admin, chapters=long_chapters
    )

    brief_payload = {
        "chapters": [
            {"chapter_id": row.id, "title": row.title, "summary": "摘要", "entities": ["实体"]}
            for row in rows
        ]
    }
    calls = {"n": 0}

    class StageTwoTimeoutProvider:
        name = "mock"

        def __init__(self):
            self.calls = []

        def chat(self, request):
            self.calls.append(request)
            calls["n"] += 1
            if calls["n"] == 1:
                return type(
                    "R",
                    (),
                    {"content": json.dumps(brief_payload), "usage": None, "model": "mock", "raw": {}},
                )()
            raise LLMTimeout("调用大模型超时（超过 60 秒）")

    from app.llm.provider import get_provider

    client.app.dependency_overrides[get_provider] = lambda: StageTwoTimeoutProvider()

    response = client.post(
        f"{_url(project, document, version)}/analyze", headers=headers
    )

    assert response.status_code == 200, response.text
    body = response.json()
    # 降级标记
    assert body["partial"] is True
    assert body["degraded_reason"]
    # 阶段一的成果没丢
    assert body["brief_count"] >= 1
    # 没产出引用边（阶段二没跑完）
    assert body["analyzed_count"] == 0

    # 阶段一真的调过模型了（不是「什么都没跑就降级」）
    assert engine_module.MODE_CHUNKED == body["mode"]


def test_ac_294_stage_one_all_timeout_raises_actionable(
    client: TestClient, db: Session
):
    """阶段一全部块都超时 → 抛可重试的超时错误（不是「输出不合法」）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)

    long_chapters = [(f"{i} 章", "内容" * 6000) for i in range(1, 4)]
    document, version, rows = helpers.make_document_version(
        db, project, admin, chapters=long_chapters
    )
    _install(client.app, LLMTimeout("调用大模型超时（超过 60 秒）"))

    response = client.post(f"{_url(project, document, version)}/analyze", headers=headers)

    assert response.status_code == 504, response.text
    assert response.json()["code"] == "LLM_TIMEOUT"


def test_ac_294_existing_links_untouched_by_failed_analysis(
    client: TestClient, db: Session
):
    """分析失败**不动**人工边 / 规则边（既有口径不变）。"""
    admin, project, document, version, rows = _chain(db)
    headers = helpers.login(client, admin)

    # 先手工补一条边
    created = client.post(
        _url(project, document, version),
        json={
            "from_chapter_id": rows[0].id,
            "link_type": "references",
            "to_chapter_id": rows[1].id,
            "entity": None,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text

    _install(client.app, LLMRateLimited("大模型服务限流，请稍后重试"))
    response = client.post(f"{_url(project, document, version)}/analyze", headers=headers)
    assert response.status_code == 429

    rows_after = db.query(DocumentChapterLink).filter(
        DocumentChapterLink.version_id == version.id
    ).all()
    assert len(rows_after) == 1
    assert rows_after[0].source == "manual"
    assert rows_after[0].status == "approved"
