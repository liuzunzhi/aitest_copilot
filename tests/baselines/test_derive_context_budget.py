"""19 期 T317 · 推导跨章上下文：完整三层功能列表 + 预算分账（AC-531 / P2-1-A / S7）。

覆盖：
1. **三层完整列表**：上下文含 模块 → 功能 → 功能点（每行短名；空模块 / 空功能跳过）；
2. **预算分账**：`context_cap = int(total * 0.25)`；上下文按上限**尾部截断**并注明
   「（其余 N 项已省略）」，**相邻章标题优先保留**；剩余 `total - context_cap` 保底给正文；
   **正文优先口径与现状一致**（正文完整保留，上下文让位/截断）；
3. **`context_truncated`**：`DeriveResult.context_truncated` → `derive.stats` 与
   `baseline.derive.run` 审计 `after_data.stats` 均带该字段；不截断时为 `False`；
4. **R28**：调用次数仍为 N 章 = N 次；逐章滚动三层结构进下一章 prompt；
5. **旧接口兼容**：不传上下文参数 → 与改前逐字节一致（T288 回归口径，见 `test_derive_context.py`）。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.baselines import derive as derive_engine
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.incremental import PromptTemplate
from app.models.system import AuditLog
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines/derive"


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _template(user_prompt: str = "[USER_PROMPT]") -> SimpleNamespace:
    return SimpleNamespace(user_prompt=user_prompt)


def _template_row(db) -> PromptTemplate:
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None, "迁移 0020 应播种一条 document_parse 模板"
    return template


def _modules_json(*modules: dict) -> str:
    return json.dumps({"modules": list(modules)}, ensure_ascii=False)


def _payload(template: PromptTemplate, document, version) -> dict:
    return {
        "document_id": document.id,
        "document_version_id": version.id,
        "template_id": template.id,
    }


def _prompt_without_context(content: str, *, chapter_title: str = "章节") -> str:
    return derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title=chapter_title,
        chapter_content=content,
    )


def _context_len(prompt: str, base_prompt: str) -> int:
    """上下文段长度 = 带上下文 prompt − 不带上下文 prompt − 2（`\\n\\n` 分隔符）。"""
    return len(prompt) - len(base_prompt) - 2


BIG_STRUCTURE = [
    {
        "name": f"业务域{index:02d}",
        "functions": [
            {"name": f"功能{index:02d}", "feature_points": [f"功能点{index:02d}"]}
        ],
    }
    for index in range(40)
]


# ---------------------------------------------------------------- 三层完整列表


def test_ac_531_context_renders_full_three_layers():
    """上下文渲染 模块 → 功能 → 功能点 三层（每行短名；空项不渲染）。"""
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="2.5 上传",
        chapter_content="正文",
        prev_chapter_title="2.4 登录",
        next_chapter_title="2.6 报表",
        produced_structure=[
            {
                "name": "登录",
                "functions": [
                    {
                        "name": "账号密码登录",
                        "feature_points": ["错误次数限制", "验证码校验"],
                    },
                    {"name": "扫码登录", "feature_points": []},
                ],
            },
            {"name": "上传", "functions": []},
            {"name": "", "functions": [{"name": "空模块下的功能", "feature_points": []}]},
        ],
        max_chars=4000,
    )
    assert "## 已产出的功能结构" in prompt
    assert "- 模块：登录" in prompt
    assert "  - 功能：账号密码登录" in prompt
    assert "    - 功能点：错误次数限制" in prompt
    assert "    - 功能点：验证码校验" in prompt
    assert "  - 功能：扫码登录" in prompt
    assert "- 模块：上传" in prompt
    # 空模块名不渲染（连带其下功能也不出现）
    assert "空模块下的功能" not in prompt
    # 顺序：模块 → 功能 → 功能点（层级缩进）
    assert prompt.index("- 模块：登录") < prompt.index("  - 功能：账号密码登录")
    assert prompt.index("  - 功能：账号密码登录") < prompt.index(
        "    - 功能点：错误次数限制"
    )
    assert prompt.index("    - 功能点：验证码校验") < prompt.index("  - 功能：扫码登录")
    assert prompt.index("  - 功能：扫码登录") < prompt.index("- 模块：上传")


def test_ac_531_empty_structure_renders_none():
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="第一章",
        chapter_content="正文",
        produced_structure=[],
    )
    assert "## 已产出的功能结构" in prompt
    assert "- （无）" in prompt


# ---------------------------------------------------------------- 25% 独立上限 + 尾部截断


def test_ac_531_context_cap_is_25_percent_and_trims_tail_with_omitted_note():
    """上下文上限 = `int(total * 0.25)`；超限时尾部截断 + 「已省略 N 项」，相邻章标题优先。"""
    total = 1000
    cap = int(total * derive_engine.CONTEXT_BUDGET_RATIO)
    assert derive_engine.CONTEXT_BUDGET_RATIO == 0.25
    assert cap == 250
    content = "章节正文"
    base_prompt = _prompt_without_context(content)

    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
        max_chars=total,
        prev_chapter_title="上一章标题",
        next_chapter_title="下一章标题",
        produced_structure=BIG_STRUCTURE,
    )
    assert len(prompt) <= total
    assert prompt.endswith(content)  # 正文优先：完整保留
    # 相邻章标题优先保留
    assert "- 上一章：上一章标题" in prompt
    assert "- 下一章：下一章标题" in prompt
    # 上下文 ≤ 25% 上限
    context_len = _context_len(prompt, base_prompt)
    assert context_len <= cap, f"上下文长度 {context_len} 应 ≤ {cap}"
    # 头部保留清单开头，尾部被截并标注省略数量
    assert "- 模块：业务域00" in prompt
    assert "- 模块：业务域39" not in prompt
    assert "项已省略）" in prompt
    assert prompt.index("## 相邻章标题") < prompt.index("## 已产出的功能结构")
    assert prompt.index("## 已产出的功能结构") < prompt.index("## 章节：章节")


def test_ac_531_adjacent_titles_prioritized_on_tight_context_budget():
    """上下文预算很紧时：相邻章标题必须保住，功能列表从尾部截并注明省略。"""
    total = 480  # cap = 120：刚好够头部（相邻章标题 + 段标题）+ 少量列表行
    cap = int(total * derive_engine.CONTEXT_BUDGET_RATIO)
    content = "正文"
    base_prompt = _prompt_without_context(content)
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
        max_chars=total,
        prev_chapter_title="上一章",
        next_chapter_title="下一章",
        produced_structure=BIG_STRUCTURE,
    )
    assert len(prompt) <= total
    assert prompt.endswith(content)
    assert "- 上一章：上一章" in prompt
    assert "- 下一章：下一章" in prompt
    assert "项已省略）" in prompt
    assert _context_len(prompt, base_prompt) <= cap


def test_ac_531_body_keeps_budget_total_minus_context_cap():
    """正文保底：`total - context_cap` 的正文长度在上下文吃满上限时仍完整保留。"""
    total = 600
    cap = int(total * derive_engine.CONTEXT_BUDGET_RATIO)
    content = "正" * (total - len(_prompt_without_context("")) - cap - 2)
    base_prompt = _prompt_without_context(content)
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
        max_chars=total,
        prev_chapter_title="上一章",
        next_chapter_title="下一章",
        produced_structure=BIG_STRUCTURE,
    )
    assert len(prompt) <= total
    assert prompt.endswith(content), "正文保底（total - context_cap）应完整保留"
    assert _context_len(prompt, base_prompt) <= cap


# ---------------------------------------------------------------- R28 + context_truncated


def test_ac_531_stats_and_audit_record_context_truncated_true(
    db, client, project, admin, headers, provider
):
    """上下文超 25% 上限 → stats / 审计记 `context_truncated=True`；调用次数仍 N 章 = N 次。"""
    template = _template_row(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("3.1 登录", "账号密码登录"), ("3.2 上传", "文件上传")],
        document_name="T317 预算文档",
    )
    big_modules = [
        {
            "name": f"业务域{index:03d}",
            "description": "说明",
            "functions": [
                {
                    "name": f"功能{index:03d}",
                    "feature_points": [{"name": f"功能点{index:03d}"}],
                }
            ],
        }
        for index in range(120)
    ]
    provider.queue = [
        _modules_json(*big_modules),
        _modules_json({"name": "上传", "description": "上传模块", "functions": []}),
    ]

    response = client.post(
        BASE.format(project_id=project.id),
        json=_payload(template, document, version),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stats"]["context_truncated"] is True

    # R28：N 章 = N 次章节调用；19 期 T318（AC-533 / R45）：阶段 2 全局归并固定 +1 次
    assert len(provider.calls) == 3
    assert provider.calls[2].system == derive_engine.MERGE_SYSTEM_PROMPT
    # 逐章滚动：第二章 prompt 带第一章的三层结构且被截断（带省略标注）
    second_prompt = provider.calls[1].user
    assert "- 模块：业务域000" in second_prompt
    assert "  - 功能：功能000" in second_prompt
    assert "    - 功能点：功能点000" in second_prompt
    assert "项已省略）" in second_prompt

    audit = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.project_id == project.id,
            AuditLog.action == "baseline.derive.run",
        )
        .order_by(AuditLog.id.desc())
    )
    assert audit is not None
    assert audit.after_data["stats"]["context_truncated"] is True


def test_ac_531_stats_context_truncated_false_when_fits(
    db, client, project, admin, headers, provider
):
    """上下文未超上限 → `context_truncated=False`（不误报）。"""
    template = _template_row(db)
    document, version, _ = make_document_version(
        db,
        project,
        admin,
        chapters=[("3.1 登录", "账号密码登录"), ("3.2 上传", "文件上传")],
        document_name="T317 不截断文档",
    )
    provider.queue = [
        _modules_json(
            {
                "name": "登录",
                "description": "登录模块",
                "functions": [{"name": "账号密码登录", "feature_points": []}],
            }
        ),
        _modules_json({"name": "上传", "description": "上传模块", "functions": []}),
    ]
    response = client.post(
        BASE.format(project_id=project.id),
        json=_payload(template, document, version),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "succeeded"
    assert body["stats"]["context_truncated"] is False
    assert len(provider.calls) == 3  # 2 章 + 1 次阶段 2（T318 / R45）
    assert "- 模块：登录" in provider.calls[1].user
    assert "已省略" not in provider.calls[1].user
