"""19 期 T318a · 阶段 2 全局归并 + D14 降级（AC-533 / D1 / D14 / R45）。

覆盖（引擎层）：
1. `build_merge_prompt`：阶段 1 结构摘要（模块 → 功能 → 功能点，不含章节正文）；
   输入上限 `int(total * 0.40)`；超限**先省功能点、再省尾部模块 + 省略说明**，截断后仍调用；
2. `parse_merge_output`：合法 JSON + 根 `modules`；**功能数 > 阶段 1 → 丢弃阶段 2**；
   阶段 1 有功能而归并结果清空全部功能 → 判非法；
3. `run_derive` 阶段 2：
   - 固定 +1 次调用（`章数 + 1`），`system == MERGE_SYSTEM_PROMPT`、`temperature == 0`、不重试；
   - 成功 → 用归并结果替换阶段 1 候选结构（同名节点继承阶段 1 字段与章节来源）；
   - 非法输出 / provider 异常 / 功能数超限 → 保留阶段 1 + `merge_skipped=True` +
     `merge_skip_reason`（不整轮失败、不标 `partial_failure` 是 T318b 服务层断言）；
   - 阶段 2 放在既有代码兜底（`merge_same_domain_functions`）**之前**。

说明：服务层 `call_count` / 审计 `model_call_count` / stats 落库归 T318b。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.baselines import derive as derive_engine
from app.common.errors import LLMOutputInvalid
from app.llm.mock import MockProvider
from app.llm.schemas import LLMRequest, LLMResponse


def _template() -> SimpleNamespace:
    return SimpleNamespace(system_prompt="[DERIVE_SYSTEM] 推导", user_prompt="[USER_PROMPT]")


def _chapters(*pairs: tuple[str, str]) -> list[dict]:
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


def _modules_json(*modules: dict) -> str:
    return json.dumps({"modules": list(modules)}, ensure_ascii=False)


def _module(name: str, *functions: dict, description: str = "") -> dict:
    return {
        "name": name,
        "description": description or f"{name}描述",
        "functions": list(functions),
    }


def _function(
    name: str,
    *points: dict,
    description: str = "",
    api_info: str = "",
    function_desc: str = "",
) -> dict:
    return {
        "name": name,
        "description": description or f"{name}描述",
        "api_info": api_info,
        "function_desc": function_desc,
        "feature_points": list(points),
    }


def _point(name: str) -> dict:
    return {"name": name, "description": f"{name}描述"}


def _run(provider, chapters, *, max_chars: int | None = None):
    return derive_engine.run_derive(
        provider=provider,
        template=_template(),
        document_name="需求说明书",
        version_no=1,
        chapters=chapters,
        existing_brief="（无）",
        max_chars=max_chars,
    )


def _node_module(name: str, *functions: derive_engine.CandidateNode):
    return derive_engine.CandidateNode(
        entity_type="module", name=name, children=list(functions)
    )


def _node_function(
    name: str,
    *points: derive_engine.CandidateNode,
    api_info: str | None = None,
):
    return derive_engine.CandidateNode(
        entity_type="function",
        name=name,
        api_info=api_info,
        children=list(points),
    )


def _node_point(name: str) -> derive_engine.CandidateNode:
    return derive_engine.CandidateNode(entity_type="feature_point", name=name)


# ---------------------------------------------------------------- build_merge_prompt


def test_ac_533_merge_prompt_renders_stage1_structure_summary():
    """阶段 2 输入 = 阶段 1 三层结构摘要（不含章节正文）。"""
    modules = [
        _node_module(
            "登录",
            _node_function(
                "账号密码登录",
                _node_point("错误次数限制"),
                _node_point("验证码校验"),
            ),
        ),
        _node_module("上传", _node_function("文件上传")),
    ]

    prompt = derive_engine.build_merge_prompt(modules, max_chars=8000)

    assert prompt.startswith("## 阶段 1 结构摘要")
    assert "共 2 个模块 / 2 个功能" in prompt
    assert "- 模块：登录" in prompt
    assert "  - 功能：账号密码登录" in prompt
    assert "    - 功能点：错误次数限制" in prompt
    assert "    - 功能点：验证码校验" in prompt
    assert "- 模块：上传" in prompt
    assert "  - 功能：文件上传" in prompt
    # 只给结构摘要：不带任何章节正文
    assert "章节正文" not in prompt


def test_ac_533_merge_prompt_caps_input_at_40_percent_and_drops_points_first():
    """输入上限 = `int(total * 0.40)`；超限先省功能点并注明。"""
    modules = [
        _node_module(
            f"业务域{index:02d}",
            _node_function(
                f"功能{index:02d}",
                *[_node_point(f"功能点{index:02d}-{n}") for n in range(8)],
            ),
        )
        for index in range(4)
    ]
    total = 1000
    cap = int(total * derive_engine.MERGE_INPUT_BUDGET_RATIO)
    assert cap == 400

    prompt = derive_engine.build_merge_prompt(modules, max_chars=total)

    assert len(prompt) <= cap
    # 先省功能点（模块 / 功能仍在）
    assert "    - 功能点：" not in prompt
    assert "功能点已省略" in prompt
    assert "- 模块：业务域00" in prompt
    assert "- 模块：业务域03" in prompt


def test_ac_533_merge_prompt_drops_tail_modules_with_omitted_note_on_tight_budget():
    """预算极紧：再省尾部模块并标注省略数量，长度不超上限。"""
    modules = [
        _node_module(f"模块{index:02d}", _node_function(f"功能{index:02d}"))
        for index in range(12)
    ]
    total = 300
    cap = int(total * derive_engine.MERGE_INPUT_BUDGET_RATIO)
    assert cap == 120

    prompt = derive_engine.build_merge_prompt(modules, max_chars=total)

    assert len(prompt) <= cap
    assert "- 模块：模块00" in prompt
    assert "- 模块：模块11" not in prompt
    assert "个模块已省略）" in prompt


def test_ac_533_merge_prompt_without_max_chars_is_not_truncated():
    """`max_chars=None` → 不截断（返回完整摘要）。"""
    modules = [
        _node_module("登录", _node_function("账号密码登录", _node_point("错误次数限制")))
    ]
    prompt = derive_engine.build_merge_prompt(modules)
    assert "    - 功能点：错误次数限制" in prompt
    assert "已省略" not in prompt


# ---------------------------------------------------------------- parse_merge_output


def test_ac_533_parse_merge_output_valid_and_invalid_and_exceeded():
    """合法归并输出通过；坏输出判非法；功能数超阶段 1 抛专用异常。"""
    valid = _modules_json(_module("登录", _function("账号密码登录", _point("错误次数限制"))))
    parsed = derive_engine.parse_merge_output(valid, stage1_function_count=1)
    assert [item["name"] for item in parsed] == ["登录"]
    assert [fn["name"] for fn in parsed[0]["functions"]] == ["账号密码登录"]

    with pytest.raises(LLMOutputInvalid):
        derive_engine.parse_merge_output("不是 JSON", stage1_function_count=1)
    with pytest.raises(LLMOutputInvalid):
        derive_engine.parse_merge_output('{"foo": []}', stage1_function_count=1)

    exceeded = _modules_json(
        _module("登录", _function("账号密码登录"), _function("扫码登录"))
    )
    with pytest.raises(derive_engine.MergeFunctionCountExceeded):
        derive_engine.parse_merge_output(exceeded, stage1_function_count=1)

    # 阶段 1 有功能 → 归并结果不得清空全部功能
    with pytest.raises(LLMOutputInvalid):
        derive_engine.parse_merge_output(_modules_json(), stage1_function_count=1)


# ---------------------------------------------------------------- run_derive 阶段 2


def test_ac_533_run_derive_adds_one_merge_call_with_fixed_temperature_and_summary():
    """阶段 2 固定 +1 次：`章数 + 1`、独立 system、`temperature=0`、输入为结构摘要。"""
    provider = MockProvider()
    provider.queue = [
        _modules_json(_module("登录", _function("账号密码登录"))),
        _modules_json(_module("上传", _function("文件上传"))),
        _modules_json(
            _module("登录", _function("账号密码登录")),
            _module("上传", _function("文件上传")),
        ),
    ]
    chapters = _chapters(("2.1 登录", "登录正文UNIQUE_A"), ("2.2 上传", "上传正文UNIQUE_B"))

    result = _run(provider, chapters, max_chars=8000)

    # R45：N 章 = N 次阶段 1 + 1 次阶段 2
    assert len(provider.calls) == 3
    merge_request = provider.calls[2]
    assert merge_request.system == derive_engine.MERGE_SYSTEM_PROMPT
    assert merge_request.system.startswith("[DERIVE_MERGE_SYSTEM]")
    assert merge_request.temperature == derive_engine.DERIVE_TEMPERATURE == 0
    assert "## 阶段 1 结构摘要" in merge_request.user
    assert "- 模块：登录" in merge_request.user
    assert "- 模块：上传" in merge_request.user
    # 输入不含章节正文
    assert "UNIQUE_A" not in merge_request.user
    assert "UNIQUE_B" not in merge_request.user
    assert result.merge_skipped is False
    assert result.merge_skip_reason is None


def test_ac_533_stage2_success_replaces_stage1_structure_and_inherits_fields():
    """归并成功 → 替换候选结构；同名节点继承阶段 1 字段与章节来源。"""
    provider = MockProvider()
    provider.queue = [
        _modules_json(
            _module(
                "用户中心",
                _function(
                    "账号密码登录",
                    _point("错误次数限制"),
                    description="账号登录描述",
                    function_desc="功能描述A",
                ),
            )
        ),
        _modules_json(
            _module(
                "登录",
                _function("扫码登录", _point("二维码失效")),
                description="登录模块描述",
            )
        ),
        # 阶段 2：把两个模块合并为「登录」，功能数 2 ≤ 阶段 1 的 2
        _modules_json(
            {
                "name": "登录",
                "description": "",
                "functions": [
                    {
                        "name": "账号密码登录",
                        "description": "",
                        "feature_points": [{"name": "错误次数限制"}],
                    },
                    {
                        "name": "扫码登录",
                        "description": "",
                        "feature_points": [{"name": "二维码失效"}],
                    },
                ],
            }
        ),
    ]
    chapters = _chapters(("1.1 登录", "账号密码登录"), ("1.2 扫码", "扫码登录"))

    result = _run(provider, chapters)

    assert result.merge_skipped is False
    assert len(result.modules) == 1
    module = result.modules[0]
    assert module.name == "登录"
    assert [fn.name for fn in module.children] == ["账号密码登录", "扫码登录"]
    # 阶段 2 只回了名字 → 从阶段 1 同名节点继承字段与章节来源
    assert module.description == "登录模块描述"
    assert module.source_chapter_title == "1.2 扫码"
    account = module.children[0]
    assert account.description == "账号登录描述"
    assert account.function_desc == "功能描述A"
    assert account.source_chapter_title == "1.1 登录"
    assert [point.name for point in account.children] == ["错误次数限制"]


def test_ac_533_stage2_function_count_exceeded_discards_stage2_and_keeps_stage1():
    """功能数 > 阶段 1 → 丢弃阶段 2、保留阶段 1；不重试（仍只 +1 次）。"""
    provider = MockProvider()
    provider.queue = [
        _modules_json(_module("登录", _function("账号密码登录"))),
        _modules_json(
            _module(
                "登录",
                _function("账号密码登录"),
                _function("扫码登录"),
                _function("短信登录"),
            )
        ),
    ]

    result = _run(provider, _chapters(("1.1 登录", "账号密码登录")))

    assert len(provider.calls) == 2, "1 章 + 1 次阶段 2（不重试）"
    assert result.merge_skipped is True
    assert result.merge_skip_reason == derive_engine.MERGE_SKIP_FUNCTION_COUNT_EXCEEDED
    # 保留阶段 1 结果
    assert [module.name for module in result.modules] == ["登录"]
    assert [fn.name for fn in result.modules[0].children] == ["账号密码登录"]


def test_ac_533_stage2_invalid_output_degrades_without_retry():
    """阶段 2 输出非法 → 保留阶段 1 + `llm_output_invalid`；不重试、不整轮失败。"""
    provider = MockProvider()
    provider.queue = [
        _modules_json(_module("登录", _function("账号密码登录"))),
        "这不是 JSON",
    ]

    result = _run(provider, _chapters(("1.1 登录", "账号密码登录")))

    assert len(provider.calls) == 2, "阶段 2 不重试（R42 同口径）"
    assert result.merge_skipped is True
    assert result.merge_skip_reason == derive_engine.MERGE_SKIP_LLM_OUTPUT_INVALID
    assert [module.name for module in result.modules] == ["登录"]
    assert [fn.name for fn in result.modules[0].children] == ["账号密码登录"]


def test_ac_533_stage2_provider_error_degrades_and_keeps_stage1():
    """阶段 2 provider 异常 → 保留阶段 1 + `provider_error`（不向上抛、不整轮失败）。"""

    class _MergeFailingProvider:
        name = "mock"

        def __init__(self, delegate: MockProvider) -> None:
            self.delegate = delegate
            self.calls: list[LLMRequest] = []

        def chat(self, req: LLMRequest) -> LLMResponse:
            self.calls.append(req)
            if req.system.startswith("[DERIVE_MERGE_SYSTEM]"):
                raise RuntimeError("merge provider down")
            return self.delegate.chat(req)

    delegate = MockProvider()
    delegate.queue = [_modules_json(_module("登录", _function("账号密码登录")))]
    provider = _MergeFailingProvider(delegate)

    result = _run(provider, _chapters(("1.1 登录", "账号密码登录")))

    assert len(provider.calls) == 2
    assert result.merge_skipped is True
    assert result.merge_skip_reason == derive_engine.MERGE_SKIP_PROVIDER_ERROR
    assert [module.name for module in result.modules] == ["登录"]
    assert [fn.name for fn in result.modules[0].children] == ["账号密码登录"]


def test_ac_533_stage2_input_truncated_still_calls_and_keeps_stage1():
    """阶段 2 输入超 40% 上限 → 截断后仍调用；失败时阶段 1 结果完整保留。"""
    provider = MockProvider()
    big_chapters = []
    queue = []
    for index in range(3):
        modules = [
            _module(
                f"模块{index}-{n:02d}",
                _function(f"功能{index}-{n:02d}", _point(f"点{index}-{n:02d}")),
            )
            for n in range(4)
        ]
        queue.append(_modules_json(*modules))
        big_chapters.append((f"章节{index + 1}", f"正文{index}"))
    queue.append("不是 JSON")  # 阶段 2 降级（不影响「截断后仍调用」断言）
    provider.queue = queue

    total = 600
    cap = int(total * derive_engine.MERGE_INPUT_BUDGET_RATIO)
    result = _run(provider, _chapters(*big_chapters), max_chars=total)

    assert len(provider.calls) == 4, "3 章 + 1 次阶段 2"
    merge_prompt = provider.calls[3].user
    assert len(merge_prompt) <= cap
    assert "个模块已省略）" in merge_prompt
    assert result.merge_skipped is True
    # 阶段 1 的 12 个模块全部保留
    assert len(result.modules) == 12


def test_ac_533_code_fallback_runs_after_stage2():
    """阶段 2 在既有代码兜底之前：阶段 2 改名后的结构仍走同域归并兜底。"""
    provider = MockProvider()
    interface_fn = {
        "name": "/login",
        "description": "登录接口",
        "api_info": "接口路径：/login\n请求方式：POST\n请求数据：username、pwd\n返回数据：cookie",
        "feature_points": [{"name": "登录校验"}],
    }
    provider.queue = [
        _modules_json(
            _module(
                "登录",
                _function("登录", _point("密码校验")),
                interface_fn,
            )
        ),
        # 阶段 2 把模块改名为「账号」，保留 2 个功能（≤ 阶段 1 的 2）
        _modules_json(
            _module(
                "账号",
                _function("登录", _point("密码校验")),
                interface_fn,
            )
        ),
    ]

    result = _run(provider, _chapters(("1.1 登录", "账号密码登录")))

    assert result.merge_skipped is False
    assert [module.name for module in result.modules] == ["账号"]
    # 阶段 2 之后代码兜底仍生效：/login 并入业务功能「登录」
    assert [fn.name for fn in result.modules[0].children] == ["登录"]
    only = result.modules[0].children[0]
    assert "接口路径：/login" in (only.api_info or "")
    assert [point.name for point in only.children] == ["密码校验", "登录校验"]
