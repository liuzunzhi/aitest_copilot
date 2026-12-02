"""AC-280 / AC-281 / AC-282 · 第一遍 Prompt 的硬约束与清单完整性。

**为什么要这个文件**（真实事故，分析记录 #23265）：

- 清单只剩 1 条目标时，模型把 6 个无关章节全部判给同一个目标，
  理由统一是「章节未涉及……因此该功能未发生变更」——
  模板从没说「无关必须返回空」，也没说「没提到 ≠ 未变更」；
- 清单被截断时，模型只看到「其余 N 项已省略」，拿不到 id 就只能猜。

这里锁三件事：

1. **6 条硬约束**必须出现在 user prompt 里，且顺序在模板之后、清单之前；
2. 清单**首行必须有表头**（共 N 条：功能 a / 功能点 b），数字与索引条数一致；
3. 截断时必须明确「未列出的目标一律不得输出结论」，且整份清单不超预算。

全部走 `MockProvider` 与纯函数，**不产生任何真实网络请求**。
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.incremental.context import (
    BASELINE_BRIEF_MAX_RATIO,
    BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED,
    BaselineTarget,
    baseline_summary,
    build_prompt_prefix,
    build_user_prompt,
    render_baseline_brief,
)
from tests.incremental import helpers as H

CONSTRAINT_HEADER = "## 判定硬约束"
BRIEF_HEADER = "## 可对照的基线目标"


class _Template:
    user_prompt = "[U] 模板正文"


class _Chapter:
    title = "登录"
    content = "账号密码登录"


def _prompt_with(index: dict, *, max_chars: int | None = None) -> str:
    """按引擎的口径组装一段 user prompt（清单 + 规模摘要）。"""
    return build_user_prompt(
        _Template(),
        _Chapter,
        max_chars=max_chars,
        baseline_brief=render_baseline_brief(index, max_chars=max_chars),
        baseline_summary=baseline_summary(index),
    )


def _brief_section_lines(user_prompt: str) -> list[str]:
    """取出清单段落（段标题 + 目标行），便于断言「首行」与条数。"""
    start = user_prompt.index(BRIEF_HEADER)
    end = user_prompt.index("## 章节：")
    return user_prompt[start:end].strip().splitlines()


def _constraint_lines() -> list[str]:
    """从常量里取出 6 条编号行，避免测试再抄一份文案。"""
    return [
        line
        for line in build_prompt_prefix(
            _Template(), _Chapter.title, baseline_brief="占位"
        ).splitlines()
        if line[:2] in {"1.", "2.", "3.", "4.", "5.", "6."}
    ]


# ---------------------------------------------------------------- AC-280


def test_ac_280_six_constraints_between_template_and_brief():
    """6 条硬约束逐条存在，且顺序为 模板 → 约束 → 清单 → 章节。"""
    user = build_user_prompt(_Template(), _Chapter, baseline_brief="- 功能#1 下单")

    assert user.startswith(_Template.user_prompt), "AC-78 不破：user 必须以模板开头"

    lines = _constraint_lines()
    assert len(lines) == 6
    for line in lines:
        assert line in user

    assert user.count(CONSTRAINT_HEADER) == 1
    assert (
        user.index(_Template.user_prompt)
        < user.index(CONSTRAINT_HEADER)
        < user.index(BRIEF_HEADER)
        < user.index("## 章节：")
    ), "顺序不能换：约束必须紧跟在模板之后、清单之前"


def test_ac_280_constraints_state_unrelated_must_return_empty():
    """最关键的语义必须落到文案里：无关 → 空数组；没提到 ≠ 未变更。"""
    user = build_user_prompt(_Template(), _Chapter, baseline_brief="- 功能#1 下单")

    assert '必须输出 {"conclusions": []}' in user
    assert "禁止为了" in user
    assert "「没提到」不等于「未变更」" in user
    assert "不得编造" in user


def test_ac_280_without_brief_is_byte_identical():
    """不传清单 → 组装结果与改造前完全一致（向后兼容，既有断言依赖）。"""
    user = build_user_prompt(_Template(), _Chapter)

    assert user == "[U] 模板正文\n\n## 章节：登录\n账号密码登录"
    assert CONSTRAINT_HEADER not in user


def test_ac_280_prefix_is_exact_head_of_user_prompt():
    """`build_prompt_prefix` 必须精确等于 user prompt 的正文前缀。

    `engine` 用它判断「是否超长需要截断」，算少了会打假 WARN。
    """
    brief = "- 功能#1 下单"
    prefix = build_prompt_prefix(_Template(), _Chapter.title, baseline_brief=brief)
    user = build_user_prompt(_Template(), _Chapter, baseline_brief=brief)

    assert user.startswith(prefix)
    assert user[len(prefix):] == _Chapter.content


def test_ac_280_engine_prompt_carries_constraints_and_brief(
    client: TestClient, db: Session, provider
):
    """真实组装链路（MockProvider，无网络）：请求里同时有约束与清单。"""
    chain = H.build_chain(db, chapters=[("登录", "账号密码登录")])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text

    request = provider.calls[0]
    function_id = chain["structure"]["function"].id
    assert request.user.startswith(chain["template"].user_prompt)
    assert CONSTRAINT_HEADER in request.user
    assert BRIEF_HEADER in request.user
    assert "（共 1 条：功能 1 条 / 功能点 0 条）" in request.user
    assert f"功能#{function_id} 下单" in request.user
    assert request.user.index(CONSTRAINT_HEADER) < request.user.index(BRIEF_HEADER)


# ---------------------------------------------------------------- AC-281


def test_ac_281_section_title_counts_match_index_size():
    """清单段第一行写明总量与分项；目标行数与索引条数一致。"""
    index = {
        ("function", 10096): BaselineTarget(name="用户扫码登录"),
        ("function", 10097): BaselineTarget(name="账号密码登录"),
        ("feature_point", 5630): BaselineTarget(name="扫码入口"),
    }

    user = _prompt_with(index)
    section = _brief_section_lines(user)

    assert section[0] == "## 可对照的基线目标（共 3 条：功能 2 条 / 功能点 1 条）"
    assert len([line for line in section if line.startswith("- ")]) == 3


def test_ac_281_summary_reports_full_total_even_when_truncated():
    """截断时摘要仍报「全量 200 条」，不能报截断后的条数。"""
    index = {("function", 1000 + i): f"功能{i}" for i in range(200)}

    user = _prompt_with(index, max_chars=1000)
    section = _brief_section_lines(user)

    assert section[0] == "## 可对照的基线目标（共 200 条：功能 200 条 / 功能点 0 条）"
    assert "已省略" in "\n".join(section)
    assert len([line for line in section if line.startswith("- 功能#")]) < 200


def test_ac_281_summary_counts_feature_points_only():
    """只有功能点时，功能分项必须写 0（不能漏写或算错）。"""
    index = {("feature_point", 1): BaselineTarget(name="入口")}

    user = _prompt_with(index)

    assert _brief_section_lines(user)[0] == (
        "## 可对照的基线目标（共 1 条：功能 0 条 / 功能点 1 条）"
    )
    assert baseline_summary({}) == ""


def test_ac_281_brief_body_has_no_header_line():
    """清单体保持纯目标行（12.6 / 12.7 的逐字节断言依赖），表头只在段标题上。"""
    index = {("function", 10096): BaselineTarget(name="用户扫码登录", description="仅支持手机号")}

    assert render_baseline_brief(index) == "- 功能#10096 用户扫码登录 —— 仅支持手机号"


def test_ac_281_target_line_never_breaks_into_multiple_lines():
    """描述里自带换行时，目标行必须归一成一行——「一行一个目标」是清单可解析的前提。

    真实数据里就有（项目 37281 的描述带 `\\n`），不归一会出现「半个目标 + 半句话」。
    """
    index = {
        ("function", 1): BaselineTarget(
            name="下单", description="第一行\n第二行", constraints="仅支持手机号\n单笔限额"
        )
    }

    lines = render_baseline_brief(index).splitlines()

    assert len(lines) == 1
    assert lines[0] == "- 功能#1 下单 —— 约束条件：仅支持手机号 单笔限额；补充：第一行 第二行"


# ---------------------------------------------------------------- AC-282


def test_ac_282_truncation_forbids_unlisted_targets():
    """省略行必须禁止模型对未列出目标作答（否则它会去猜 id）。"""
    index = {("function", 1000 + i): f"功能{i}" for i in range(200)}

    brief = render_baseline_brief(index, max_chars=1000)

    note = [line for line in brief.splitlines() if "已省略" in line]
    assert len(note) == 1
    assert "其余" in note[0]
    assert "未列出的目标一律不得输出结论" in note[0]


def test_ac_282_brief_stays_within_budget():
    """整份清单（含省略行）不超预算——描述型比例。"""
    index = {("function", 1000 + i): f"功能{i}" for i in range(200)}

    brief = render_baseline_brief(index, max_chars=1000)

    assert len(brief) <= int(1000 * BASELINE_BRIEF_MAX_RATIO)


def test_ac_282_brief_stays_within_structured_budget():
    """带结构化字段时比例降档到 0.2，省略行也不能把预算撑破。"""
    index = {
        ("function", 1000 + i): BaselineTarget(
            name=f"功能{i}",
            ui_elements="登录界面,选择微信扫码登录方式,界面出现二维码",
            constraints="仅支持手机号",
        )
        for i in range(200)
    }

    brief = render_baseline_brief(index, max_chars=8000)

    assert len(brief) <= int(8000 * BASELINE_BRIEF_MAX_RATIO_WITH_STRUCTURED)
    assert "未列出的目标一律不得输出结论" in brief


def test_ac_282_tiny_budget_still_announces_total():
    """预算小到放不下一行目标时：摘要照报全量，清单里仍告知已省略。"""
    index = {("function", 1000 + i): f"功能{i}" for i in range(200)}

    user = _prompt_with(index, max_chars=100)
    section = _brief_section_lines(user)

    assert section[0] == "## 可对照的基线目标（共 200 条：功能 200 条 / 功能点 0 条）"
    assert "已省略" in "\n".join(section)
