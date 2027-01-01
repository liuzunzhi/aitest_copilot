"""AC-488 / AC-489（T288 · 17-13）：跨章上下文 + 疑似跳转标记（D9）。

验证：
- `build_user_prompt` 不传上下文参数时**与改前逐字节一致**（防 kwargs 默认值改既有输出）；
- 传入上下文时出现【相邻章标题】（只给标题）与【已产出的模块名】（上限 20、超出注明省略）；
- `run_derive` 逐章滚动维护已产出模块名，且**调用次数不变**（N 章 = N 次，R28）；
- 疑似跳转三条件全满足才给 `rationale` 加 `【疑似跳转】` 前缀；缺一不标；
- R32：候选表列集合与 0043 迁移后逐项相等（不加列）+ 实际落库的 rationale 含前缀。
"""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.baselines import derive as derive_engine
from app.common.db import get_engine
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.baseline_derive import BaselineDeriveCandidate
from app.models.incremental import PromptTemplate
from tests.incremental.helpers import make_document_version

BASE = "/api/projects/{project_id}/baselines"

# R32：0043 迁移后的候选表列集合（逐项写死；不加任何疑似跳转列）
EXPECTED_CANDIDATE_COLUMNS = {
    "id",
    "project_id",
    "derive_id",
    "parent_id",
    "entity_type",
    "name",
    "description",
    "source_chapter_id",
    "source_chapter_title",
    "confidence",
    "rationale",
    "status",
    "adopted_entity_type",
    "adopted_entity_id",
    "created_at",
    "ui_elements",
    "constraints",
    "expected_results",
    "function_desc",
    "api_info",
}


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


def _template(user_prompt: str = "[USER_PROMPT]") -> SimpleNamespace:
    return SimpleNamespace(user_prompt=user_prompt)


def _modules_json(*modules: dict) -> str:
    return json.dumps({"modules": list(modules)}, ensure_ascii=False)


def _engine_chapters(*pairs: tuple[str, str]) -> list[dict]:
    return [
        {
            "id": index,
            "title": title,
            "level": 1,
            "content": content,
            "char_count": len(content),
        }
        for index, (title, content) in enumerate(pairs, start=1)
    ]


# ------------------------------------------------------------------ 逐字节兼容（kwargs 默认值）


def test_build_user_prompt_without_context_is_byte_identical():
    """不传上下文参数 → 与改前逐字节一致。"""
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=2,
        existing_brief="- 模块：旧模块",
        chapter_title="登录",
        chapter_content="正文内容",
    )
    assert prompt == (
        "[USER_PROMPT]\n\n## 文档信息\n"
        "- 文档名：需求说明书\n"
        "- 版本：v2"
        "\n\n## 已有基线结构（避免重复抽取）\n"
        "- 模块：旧模块"
        "\n\n## 章节：登录\n"
        "正文内容"
    )
    # 上下文段一个都不能出现
    assert "## 相邻章标题" not in prompt
    assert "## 已产出的模块名" not in prompt


def test_build_user_prompt_without_context_keeps_legacy_truncation():
    """不传上下文 + max_chars → 截断口径与改前一致（只截正文）。"""
    template = _template("[USER]")
    full = derive_engine.build_user_prompt(
        template,
        document_name="需求",
        version_no=1,
        existing_brief="（无）",
        chapter_title="登录",
        chapter_content="0123456789",
    )
    prefix_len = len(full) - 10
    max_chars = prefix_len + 4
    prompt = derive_engine.build_user_prompt(
        template,
        document_name="需求",
        version_no=1,
        existing_brief="（无）",
        chapter_title="登录",
        chapter_content="0123456789",
        max_chars=max_chars,
    )
    assert prompt == full[: prefix_len + 4]
    assert len(prompt) == max_chars


# ------------------------------------------------------------------ AC-488 两段上下文


def test_ac_488_prompt_contains_two_context_sections():
    """user prompt 含【相邻章标题】+【已产出的功能结构（三层）】两段，且在 `## 章节：` 之前。

    19 期 T317（AC-531）改断言：原「已产出的模块名」升级为**模块 → 功能 → 功能点三层**。
    """
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="2.4 功能描述",
        chapter_content="章节正文",
        prev_chapter_title="2.3 登录功能模块",
        next_chapter_title="2.5 文件管理",
        produced_structure=[
            {
                "name": "登录",
                "functions": [
                    {
                        "name": "账号密码登录",
                        "feature_points": ["错误次数限制"],
                    }
                ],
            },
            {"name": "上传", "functions": []},
        ],
    )
    assert "## 相邻章标题" in prompt
    assert "- 上一章：2.3 登录功能模块" in prompt
    assert "- 本章：2.4 功能描述" in prompt
    assert "- 下一章：2.5 文件管理" in prompt
    assert "## 已产出的功能结构" in prompt
    assert "- 模块：登录" in prompt
    assert "  - 功能：账号密码登录" in prompt
    assert "    - 功能点：错误次数限制" in prompt
    assert "- 模块：上传" in prompt
    # 段落顺序：相邻章标题 → 已产出的功能结构 → ## 章节：
    assert prompt.index("## 相邻章标题") < prompt.index("## 已产出的功能结构")
    assert prompt.index("## 已产出的功能结构") < prompt.index("## 章节：2.4 功能描述")
    assert prompt.endswith("章节正文")


def test_ac_488_missing_neighbors_and_empty_modules_are_rendered_as_none():
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="第一章",
        chapter_content="正文",
        produced_structure=[],
    )
    assert "- 上一章：（无）" in prompt
    assert "- 下一章：（无）" in prompt
    assert "## 已产出的功能结构" in prompt
    assert "- （无）" in prompt


def test_ac_488_produced_module_names_capped_at_20_with_omitted_note():
    """19 期 T317 改口径（函数名保留追溯）：上下文有 25% 独立预算上限，超限尾部截断 + 省略标注。

    原 17 期 T288「模块名最多 20 个」改为**预算上限** `int(total * 0.25)`（AC-531）。
    """
    max_chars = 800
    context_cap = int(max_chars * derive_engine.CONTEXT_BUDGET_RATIO)
    structure = [
        {
            "name": f"业务域{index:02d}",
            "functions": [{"name": "功能", "feature_points": []}],
        }
        for index in range(25)
    ]
    content = "正文"
    base_prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
    )
    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
        max_chars=max_chars,
        prev_chapter_title="上一章标题",
        produced_structure=structure,
    )
    assert len(prompt) <= max_chars
    assert prompt.endswith(content)  # 正文完整保留（正文优先）
    assert "- 模块：业务域00" in prompt
    assert "已省略" in prompt
    assert "- 业务域24" not in prompt  # 尾部超出上限的部分被截掉
    # 上下文段（相邻章标题 + 功能列表）≤ 独立上限 25%
    context_len = len(prompt) - len(base_prompt) - 2
    assert context_len <= context_cap, (
        f"上下文长度 {context_len} 应 ≤ 25% 上限 {context_cap}"
    )


def test_ac_488_budget_trims_context_before_body():
    """上下文计入既有 `max_chars`：超限时先截上下文、保住完整正文。"""
    content = "正文内容" * 10
    prefix_base = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
    )
    base_len = len(prefix_base) - len(content)
    max_chars = base_len + len(content) + 10  # 只够再放 10 个字符的上下文

    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求说明书",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
        max_chars=max_chars,
        prev_chapter_title="上一章标题",
        produced_structure=[{"name": "登录", "functions": []}],
    )
    assert len(prompt) <= max_chars
    assert prompt.endswith(content)  # 正文完整保留
    assert "## 相邻章标题" in prompt  # 上下文被截断而不是整段消失（有 10 字余量）
    assert prompt.index("## 相邻章标题") < prompt.index("## 章节：章节")


def test_ac_488_context_dropped_before_body_is_truncated():
    """上下文连缩都放不下时整段让位、正文按既有逻辑截断。"""
    content = "0123456789"
    full = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
    )
    base_len = len(full) - len(content)
    max_chars = base_len + 3

    prompt = derive_engine.build_user_prompt(
        _template("[USER_PROMPT]"),
        document_name="需求",
        version_no=1,
        existing_brief="（无）",
        chapter_title="章节",
        chapter_content=content,
        max_chars=max_chars,
        prev_chapter_title="上一章标题",
        produced_structure=[{"name": "登录", "functions": []}],
    )
    assert len(prompt) <= max_chars
    assert "## 相邻章标题" not in prompt
    assert "## 已产出的功能结构" not in prompt
    assert prompt.endswith("012")


# ------------------------------------------------------------------ R28：调用次数不变 + 滚动模块名


def test_ac_488_run_derive_rolls_produced_modules_and_keeps_call_count(
    db: Session, provider: MockProvider
):
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None
    chapters = _engine_chapters(("3.1 登录", "账号密码登录"), ("3.2 上传", "文件上传"))
    provider.queue = [
        _modules_json(
            {
                "name": "登录",
                "description": "登录模块",
                "functions": [
                    {
                        "name": "账号密码登录",
                        "feature_points": [{"name": "错误次数限制"}],
                    }
                ],
            }
        ),
        _modules_json(
            {
                "name": "上传",
                "description": "上传模块",
                "functions": [{"name": "上传文件", "feature_points": []}],
            }
        ),
    ]

    result = derive_engine.run_derive(
        provider=provider,
        template=template,
        document_name="需求说明书",
        version_no=1,
        chapters=chapters,
        existing_brief="",
    )

    # R28：N 章 = N 次章节调用（上下文只改 prompt 内容，不改调用次数）；
    # 19 期 T318（AC-533 / R45）：阶段 2 全局归并固定 +1 次 → 总调用 2 章 + 1 = 3 次
    assert len(provider.calls) == 3
    assert provider.calls[2].system == derive_engine.MERGE_SYSTEM_PROMPT
    assert result.processed_count == 2

    first_prompt = provider.calls[0].user
    assert "- 上一章：（无）" in first_prompt
    assert "- 下一章：3.2 上传" in first_prompt
    assert "- （无）" in first_prompt  # 第一章还没有已产出结构

    second_prompt = provider.calls[1].user
    assert "- 上一章：3.1 登录" in second_prompt
    assert "- 下一章：（无）" in second_prompt
    # 19 期 T317：第一章产出的三层结构滚动进第二章 prompt（模块 → 功能 → 功能点）
    assert "- 模块：登录" in second_prompt
    assert "  - 功能：账号密码登录" in second_prompt
    assert "    - 功能点：错误次数限制" in second_prompt
    # 第二章自己的模块还没产出 → 不在自己的 prompt 里
    assert "- 模块：上传" not in second_prompt
    assert "## 已产出的功能结构" in second_prompt


# ------------------------------------------------------------------ AC-489 疑似跳转（三条件）


def test_ac_489_suspected_jump_marked_when_all_three_conditions_hold():
    function = derive_engine.CandidateNode(
        entity_type="function",
        name="文件上传入口",
        expected_results="跳转至文件上传界面",
        rationale="模型判断：登录成功后进入上传",
        children=[],
    )
    module = derive_engine.CandidateNode(
        entity_type="module", name="登录", children=[function]
    )

    result = derive_engine.mark_suspected_jumps([module])

    assert len(result) == 1
    assert result[0].children[0] is function
    assert function.rationale == "【疑似跳转】模型判断：登录成功后进入上传"


@pytest.mark.parametrize(
    "expected_results",
    ["跳转至文件上传界面", "跳转到首页", "进入个人中心"],
)
def test_ac_489_all_three_jump_phrases_are_recognized(expected_results: str):
    function = derive_engine.CandidateNode(
        entity_type="function",
        name="跳转功能",
        expected_results=expected_results,
        rationale="原文",
    )
    module = derive_engine.CandidateNode(
        entity_type="module", name="登录", children=[function]
    )

    derive_engine.mark_suspected_jumps([module])

    assert function.rationale == "【疑似跳转】原文"


@pytest.mark.parametrize(
    "overrides",
    [
        {"expected_results": "登录成功，跳转至首页"},  # 不以三词开头
        {"description": "补充说明"},  # description 非空
        {"function_desc": "业务概述"},  # function_desc 非空
        {"api_info": "接口路径：/login"},  # api_info 非空
    ],
)
def test_ac_489_not_marked_when_any_condition_missing(overrides: dict):
    """缺任一条件 → 不标记（宁可漏标，不可误标）。"""
    defaults = {
        "entity_type": "function",
        "name": "功能",
        "expected_results": "跳转至首页",
        "rationale": "原文",
    }
    defaults.update(overrides)
    function = derive_engine.CandidateNode(**defaults)
    module = derive_engine.CandidateNode(
        entity_type="module", name="模块", children=[function]
    )

    derive_engine.mark_suspected_jumps([module])

    assert function.rationale == "原文"


def test_ac_489_not_marked_when_has_feature_point():
    point = derive_engine.CandidateNode(entity_type="feature_point", name="功能点")
    function = derive_engine.CandidateNode(
        entity_type="function",
        name="功能",
        expected_results="跳转至首页",
        rationale="原文",
        children=[point],
    )
    module = derive_engine.CandidateNode(
        entity_type="module", name="模块", children=[function]
    )

    derive_engine.mark_suspected_jumps([module])

    assert function.rationale == "原文"


def test_ac_489_prefix_kept_when_rationale_is_truncated():
    function = derive_engine.CandidateNode(
        entity_type="function",
        name="功能",
        expected_results="进入首页",
        rationale="x" * 1000,
    )
    module = derive_engine.CandidateNode(
        entity_type="module", name="模块", children=[function]
    )

    derive_engine.mark_suspected_jumps([module])

    assert function.rationale is not None
    assert len(function.rationale) == 1000
    assert function.rationale.startswith("【疑似跳转】")


# ------------------------------------------------------------------ 落库 + R32 两条断言


def test_ac_489_and_r32_prefix_persisted_to_candidate_without_new_columns(
    client, db: Session, project, admin, headers, provider: MockProvider
):
    """三条件全满足的候选落库后 rationale 带前缀、候选仍在（不自动丢弃/归并）。"""
    document, version, _ = make_document_version(
        db, project, admin, chapters=[("登录", "登录成功后跳转")]
    )
    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None
    provider.queue = [
        _modules_json(
            {
                "name": "登录",
                "description": "登录模块",
                "functions": [
                    {
                        "name": "登录成功入口",
                        "expected_results": "跳转至文件上传界面",
                        "rationale": "模型原文理由",
                    }
                ],
            }
        )
    ]
    response = client.post(
        BASE.format(project_id=project.id) + "/derive",
        json={
            "document_id": document.id,
            "document_version_id": version.id,
            "template_id": template.id,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    derive_id = response.json()["id"]

    rows = list(
        db.scalars(
            select(BaselineDeriveCandidate)
            .where(BaselineDeriveCandidate.derive_id == derive_id)
            .order_by(BaselineDeriveCandidate.id)
        ).all()
    )
    function_row = next(row for row in rows if row.entity_type == "function")
    assert function_row.rationale is not None
    assert function_row.rationale.startswith("【疑似跳转】")
    assert "模型原文理由" in function_row.rationale

    # R32 ①：候选表列集合与 0043 迁移后逐项相等（不加列）
    with get_engine().connect() as connection:
        columns = {
            row[0]
            for row in connection.execute(
                text(
                    "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'baseline_derive_candidates'"
                )
            ).all()
        }
    assert columns == EXPECTED_CANDIDATE_COLUMNS
