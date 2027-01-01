"""18 期 T300 / AC-513：模块级跳转预期下沉（**模型主判（模板规则 10）+ 代码兜底**）。

口径（R43 / R44）：
- 模型按模板规则 10 主判跳转归属并把「跳转至…」写进 `expected_results`；
  T300 只在模型把跳转句留在模块级时做确定性兜底（不查库、不调模型、不引用基线 id）；
- 落点 `derive.py` 后处理，目标 = 候选树**同模块全部候选功能**；
- 按 `；` / `;` / 换行拆句；跳转句 = 含「跳转」或匹配「进入/打开…界面/页面」；
- 跳转句换行追加到全部候选功能 `expected_results`（逐行去重、保留原有内容）；
- 非跳转句留模块级；模块级 `expected_results` 保留不清空（仅剩跳转句时原样保留）；
- 无关模块逐字不变；不创建独立跳转功能。
"""

from __future__ import annotations

import inspect
import json

from sqlalchemy import select

from app.baselines import derive as derive_engine
from app.baselines.derive import CandidateNode, sink_jump_expectations
from app.llm.mock import MockProvider
from app.models.incremental import PromptTemplate


def _fn(name: str, expected_results: str | None = None) -> CandidateNode:
    return CandidateNode(
        entity_type="function",
        name=name,
        expected_results=expected_results,
    )


def _module(
    name: str,
    expected_results: str | None,
    *functions: CandidateNode,
) -> CandidateNode:
    return CandidateNode(
        entity_type="module",
        name=name,
        expected_results=expected_results,
        children=list(functions),
    )


def _template(db) -> PromptTemplate:
    row = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert row is not None
    return row


# ---------------------------------------------------------------- 纯函数：同模块全部候选功能


def test_ac_513_sinks_jump_to_all_candidate_functions_in_same_module():
    """分享/登录模块的跳转句下沉到同模块**全部**候选功能，且不新增独立跳转功能。"""
    module = _module(
        "登录",
        "登录成功，跳转至文件上传界面；忘记密码可通过绑定手机找回",
        _fn("扫码登录", "登录成功，进入系统。"),
        _fn("账号密码登录"),
        _fn("验证码登录", "登录成功，进入首页。"),
    )
    # 候选功能下的功能点不是下沉目标（只作用于同模块「候选功能」层）
    point = CandidateNode(
        entity_type="feature_point",
        name="登录成功提示",
        expected_results="原功能点预期",
    )
    module.children[0].children.append(point)
    functions = list(module.children)

    result = sink_jump_expectations([module])

    assert result == [module]
    # 全部候选功能都追加跳转行；原有内容保留
    assert (
        functions[0].expected_results
        == "登录成功，进入系统。\n登录成功，跳转至文件上传界面"
    )
    assert functions[1].expected_results == "登录成功，跳转至文件上传界面"
    assert (
        functions[2].expected_results
        == "登录成功，进入首页。\n登录成功，跳转至文件上传界面"
    )
    # 非跳转句留模块级，模块级不清空
    assert module.expected_results == "忘记密码可通过绑定手机找回"
    # 无独立跳转功能：功能清单/数量不变
    assert [fn.name for fn in module.children] == [
        "扫码登录",
        "账号密码登录",
        "验证码登录",
    ]
    assert all("跳转" not in fn.name for fn in module.children)
    assert point.expected_results == "原功能点预期"

    # 幂等：再次执行不重复追加
    before = [fn.expected_results for fn in functions]
    sink_jump_expectations([module])
    assert [fn.expected_results for fn in functions] == before


def test_ac_513_splits_by_cn_semicolon_ascii_semicolon_and_newline():
    """按 `；` / `;` / 换行拆句；非跳转句留模块级，跳转句全部下沉。"""
    module = _module(
        "登录",
        "登录成功后进入文件上传界面; 点击头像打开个人中心页面\n支持记住密码\n登录失败展示错误提示",
        _fn("扫码登录"),
        _fn("账号密码登录", "登录成功，进入系统。"),
    )

    sink_jump_expectations([module])

    assert module.children[0].expected_results == (
        "登录成功后进入文件上传界面\n点击头像打开个人中心页面"
    )
    assert module.children[1].expected_results == (
        "登录成功，进入系统。\n登录成功后进入文件上传界面\n点击头像打开个人中心页面"
    )
    assert module.expected_results == "支持记住密码；登录失败展示错误提示"


def test_ac_513_enter_without_page_or_interface_is_not_jump():
    """「进入系统」这类不含界面/页面的句子不是跳转句（无关模块/普通预期不误下沉）。"""
    module = _module(
        "登录",
        "登录成功，进入系统。\n登录失败展示错误提示",
        _fn("扫码登录", "登录成功，进入系统。"),
    )

    sink_jump_expectations([module])

    assert module.expected_results == "登录成功，进入系统。\n登录失败展示错误提示"
    assert module.children[0].expected_results == "登录成功，进入系统。"


def test_ac_513_module_level_kept_verbatim_when_only_jump_sentences():
    """拆分后仅剩跳转句 → 模块级 expected_results 原样保留、不清空。"""
    original_module_expected = "登录成功，跳转至对应页面；登录后进入上传界面"
    module = _module(
        "登录",
        original_module_expected,
        _fn("扫码登录", "登录成功，进入系统。"),
        _fn("账号密码登录"),
    )

    sink_jump_expectations([module])

    assert module.expected_results == original_module_expected
    assert module.children[0].expected_results == (
        "登录成功，进入系统。\n登录成功，跳转至对应页面\n登录后进入上传界面"
    )
    assert module.children[1].expected_results == (
        "登录成功，跳转至对应页面\n登录后进入上传界面"
    )


def test_ac_513_unrelated_module_is_byte_for_byte_unchanged():
    """无关模块（模块级无跳转句）逐字不变——即使同轮另有模块需要下沉。"""
    login = _module(
        "登录",
        "登录成功，跳转至文件上传界面；忘记密码可通过绑定手机找回",
        _fn("扫码登录", "登录成功，进入系统。"),
    )
    pay = _module(
        "支付",
        "支付成功，展示订单结果；支持查看支付明细",
        _fn("发起支付", "支付成功，进入订单详情页面"),
        _fn("查询订单"),
    )
    original = (
        pay.expected_results,
        [fn.expected_results for fn in pay.children],
    )

    sink_jump_expectations([login, pay])

    # 登录模块正常下沉
    assert login.children[0].expected_results == (
        "登录成功，进入系统。\n登录成功，跳转至文件上传界面"
    )
    # 无关模块逐字不变
    assert pay.expected_results == original[0]
    assert [fn.expected_results for fn in pay.children] == original[1]


def test_ac_513_dedups_against_existing_function_lines():
    """逐行去重：候选功能已有同一跳转行时不重复追加。"""
    module = _module(
        "登录",
        "登录成功，跳转至文件上传界面；忘记密码可通过绑定手机找回",
        _fn("扫码登录", "登录成功，跳转至文件上传界面"),
        _fn("账号密码登录", "原有内容"),
    )

    sink_jump_expectations([module])
    sink_jump_expectations([module])

    assert module.children[0].expected_results == "登录成功，跳转至文件上传界面"
    assert module.children[1].expected_results == (
        "原有内容\n登录成功，跳转至文件上传界面"
    )
    assert module.expected_results == "忘记密码可通过绑定手机找回"


def test_ac_513_module_without_candidate_functions_keeps_module_level():
    """没有候选功能可承接时，模块级 expected_results 保持原样（不清空）。"""
    original = "登录成功，跳转至文件上传界面；忘记密码可通过绑定手机找回"
    module = _module("登录", original)

    sink_jump_expectations([module])

    assert module.expected_results == original
    assert module.children == []


# ---------------------------------------------------------------- run_derive 接线 + 分工定位


def test_ac_513_run_derive_applies_sink_without_extra_model_call(db):
    """`run_derive` 归并/疑似跳转后调用下沉；不增加模型调用次数。"""
    template = _template(db)
    payload = {
        "modules": [
            {
                "name": "登录",
                "expected_results": "登录成功，跳转至文件上传界面；忘记密码可通过绑定手机找回",
                "functions": [
                    {
                        "name": "扫码登录",
                        "expected_results": "登录成功，进入系统。",
                    },
                    {"name": "账号密码登录"},
                ],
            }
        ]
    }
    provider = MockProvider(queue=[json.dumps(payload, ensure_ascii=False)])

    result = derive_engine.run_derive(
        provider=provider,
        template=template,
        document_name="需求说明书",
        version_no=1,
        chapters=[
            {
                "id": 1,
                "title": "2.1 登录",
                "level": 1,
                "content": "登录支持扫码登录与账号密码登录",
                "char_count": 17,
            }
        ],
        existing_brief="",
    )

    # 代码兜底（同域归并 / 疑似跳转 / 跳转下沉）不增加模型调用；
    # 19 期 T318（AC-533 / R45）：阶段 2 全局归并固定 +1 次 → 1 章 + 1 次阶段 2 = 2 次
    assert len(provider.calls) == 2
    assert provider.calls[1].system == derive_engine.MERGE_SYSTEM_PROMPT
    assert len(result.modules) == 1
    module = result.modules[0]
    assert module.expected_results == "忘记密码可通过绑定手机找回"
    assert [fn.name for fn in module.children] == ["扫码登录", "账号密码登录"]
    assert module.children[0].expected_results == (
        "登录成功，进入系统。\n登录成功，跳转至文件上传界面"
    )
    assert module.children[1].expected_results == "登录成功，跳转至文件上传界面"


def test_ac_513_positioning_is_model_main_plus_code_fallback():
    """R44：注释/实现明确「模型主判（模板规则 10）+ 代码兜底」，纯候选树不碰基线 id。"""
    doc = inspect.getdoc(derive_engine.sink_jump_expectations) or ""
    assert "模型主判（模板规则 10）" in doc
    assert "代码兜底" in doc
    source = inspect.getsource(derive_engine.sink_jump_expectations)
    assert "BaselineFunction" not in source
    assert "session" not in source
    assert "provider" not in source
