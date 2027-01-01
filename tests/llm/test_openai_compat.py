"""AC-111 · OpenAI 兼容请求形状；AC-110 · 超时与异常统一收敛。

**断网红线**：本文件的所有 HTTP 行为都用 `httpx.MockTransport`，
不产生任何真实 socket。

AC-111 断言请求长什么样（URL / Header / Body / 解析），
AC-110 断言六类失败全部收敛成 `LLMCallFailed`，且**消息里绝不带 API Key**。
"""

import json

import httpx
import pytest

from app.common.errors import LLMCallFailed, LLMQuotaExceeded, LLMRateLimited
from app.llm.openai_compat import (
    DEFAULT_MAX_TOKENS,
    OpenAICompatProvider,
    thinking_disabled_params,
)
from app.llm.schemas import LLMRequest

API_KEY = "sk-supersecret-1234"
BASE_URL = "https://api.deepseek.com/v1"
MODEL = "deepseek-chat"


def _provider(handler, **kwargs) -> OpenAICompatProvider:
    """造一个注入 MockTransport 的 Provider（**不产生真实 socket**）。"""
    return OpenAICompatProvider(
        base_url=kwargs.pop("base_url", BASE_URL),
        api_key=kwargs.pop("api_key", API_KEY),
        model=kwargs.pop("model", MODEL),
        timeout_seconds=kwargs.pop("timeout_seconds", 60),
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def _ok(content: str = '{"conclusions": []}'):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 22,
                    "total_tokens": 33,
                },
            },
        )

    return handler


# ------------------------------------------------------------ AC-111


def test_ac_111_url_is_exact():
    """URL 恰为 `{base_url}/chat/completions`。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert seen["url"] == f"{BASE_URL}/chat/completions"


def test_ac_111_trailing_slash_is_stripped():
    """base_url 末尾的 `/` 不产生双斜杠。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler, base_url="https://api.deepseek.com/v1/").chat(
        LLMRequest(system="s", user="u")
    )

    assert seen["url"] == f"{BASE_URL}/chat/completions"
    assert "//chat" not in seen["url"].replace("https://", "")


def test_ac_111_authorization_header_is_exact():
    """Header `Authorization` 恰为 `Bearer <api_key>`。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert seen["auth"] == f"Bearer {API_KEY}"


def test_ac_111_content_type_header():
    """Content-Type 是 application/json。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["ct"] = request.headers.get("Content-Type")
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert seen["ct"] == "application/json"


def test_ac_111_body_shape():
    """Body 含 model 与恰好两条 messages（system 在前、user 在后）。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler).chat(LLMRequest(system="系统提示词", user="用户提示词"))

    body = seen["body"]
    assert body["model"] == MODEL
    assert body["messages"] == [
        {"role": "system", "content": "系统提示词"},
        {"role": "user", "content": "用户提示词"},
    ]


def test_ac_111_body_has_no_temperature_or_max_tokens():
    """默认不传 temperature（`LLMRequest.temperature` 默认 `None`）/ max_tokens。

    19 期 T316a（AC-541 / D13）：只有显式给值（推导链路传 0）才写 `temperature`；
    默认请求体仍不含该键——与 12.11 期现状逐字节一致（不推翻既有取舍）。
    """
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    request = LLMRequest(system="s", user="u")
    assert request.temperature is None, "默认 temperature 应为 None（不传）"
    _provider(handler).chat(request)

    assert "temperature" not in seen["body"]
    assert "max_tokens" not in seen["body"]


def test_ac_541_explicit_temperature_zero_is_sent():
    """19 期 T316a（AC-541 / D13）：显式 `temperature=0` → 请求体含 `temperature: 0`。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    request = LLMRequest(system="s", user="u", temperature=0)
    assert request.temperature == 0
    _provider(handler).chat(request)

    assert "temperature" in seen["body"]
    assert seen["body"]["temperature"] == 0


def test_ac_111_content_is_passed_through_verbatim():
    """`choices[0].message.content` 原样作为 `LLMResponse.content`。"""
    raw = '```json\n{"conclusions": [{"target_id": 1}]}\n```'

    response = _provider(_ok(raw)).chat(LLMRequest(system="s", user="u"))

    assert response.content == raw


def test_ac_111_usage_is_passthrough():
    """usage 透传（不落库、不计费）。"""
    response = _provider(_ok()).chat(LLMRequest(system="s", user="u"))

    assert response.usage.prompt_tokens == 11
    assert response.usage.completion_tokens == 22
    assert response.usage.total_tokens == 33


def test_ac_111_usage_missing_is_zero():
    """供应商没返回 usage → 留 0，不报错。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    response = _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert response.usage.total_tokens == 0


def test_ac_111_raw_carries_request():
    """`raw` 回带请求——05 的「Prompt 确实从库里来」断言在真 Provider 下同样成立。"""
    provider = _provider(_ok())

    response = provider.chat(LLMRequest(system="系统提示词", user="用户提示词"))

    assert response.raw["request"]["system"] == "系统提示词"
    assert response.raw["request"]["user"] == "用户提示词"
    assert response.raw["index"] == 0


def test_ac_111_calls_are_counted():
    """调用次数可数——运行留痕靠它算 call_count。"""
    provider = _provider(_ok())

    provider.chat(LLMRequest(system="s", user="u1"))
    provider.chat(LLMRequest(system="s", user="u2"))

    assert len(provider.calls) == 2
    assert [call.user for call in provider.calls] == ["u1", "u2"]


# ------------------------------------------------------------ AC-110


def test_ac_110_timeout_converges():
    """超时 → LLMCallFailed，消息含「超时」。"""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("read timeout", request=request)

    with pytest.raises(LLMCallFailed) as exc:
        _provider(handler, timeout_seconds=7).chat(LLMRequest(system="s", user="u"))

    assert "超时" in str(exc.value)
    assert "7" in str(exc.value)


def test_ac_110_connect_error_converges():
    """连接失败 → LLMCallFailed，消息可读。"""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(LLMCallFailed) as exc:
        _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert "无法连接" in str(exc.value)


def test_ac_110_http_error_converges():
    """其他 HTTPError → LLMCallFailed，消息含异常类型名。"""

    def handler(request: httpx.Request) -> httpx.Response:
        # RequestError 是 HTTPError 的子类，且能带 request（HTTPError 基类不能）
        raise httpx.RequestError("boom", request=request)

    with pytest.raises(LLMCallFailed) as exc:
        _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert "RequestError" in str(exc.value)


@pytest.mark.parametrize("status", [401, 403])
def test_ac_110_auth_failure_converges(status):
    """401 / 403 → LLMCallFailed，消息含「鉴权失败」。"""
    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(status)).chat(
            LLMRequest(system="s", user="u")
        )

    assert "鉴权失败" in str(exc.value)
    assert str(status) in str(exc.value)


def test_ac_110_server_error_converges():
    """500 → LLMCallFailed，消息含状态码。"""
    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(500)).chat(LLMRequest(system="s", user="u"))

    assert "500" in str(exc.value)


def test_ac_110_invalid_structure_converges():
    """响应缺 choices → LLMCallFailed，消息含「结构不合法」。"""
    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(200, json={"foo": "bar"})).chat(
            LLMRequest(system="s", user="u")
        )

    assert "结构不合法" in str(exc.value)


def test_ac_110_content_not_string_converges():
    """content 不是字符串 → LLMCallFailed。"""
    payload = {"choices": [{"message": {"content": {"nested": 1}}}]}

    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(200, json=payload)).chat(
            LLMRequest(system="s", user="u")
        )

    assert "结构不合法" in str(exc.value)


def test_ac_110_non_json_body_converges():
    """响应体不是 JSON → LLMCallFailed。"""
    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(200, text="not json")).chat(
            LLMRequest(system="s", user="u")
        )

    assert "结构不合法" in str(exc.value)


# ------------------------------------------------- 额度不足（402 / base_resp 1008）


def test_quota_in_http_200_base_resp():
    """MiniMax 余额不足：HTTP 200 + `base_resp.status_code=1008`。

    **这是真实事故的形状**：旧实现只校验 `choices`，会把它读成
    「模型输出不合法」，用户完全不知道该去充值。
    """
    payload = {"base_resp": {"status_code": 1008, "status_msg": "insufficient balance"}}

    with pytest.raises(LLMQuotaExceeded) as exc:
        _provider(lambda r: httpx.Response(200, json=payload)).chat(
            LLMRequest(system="s", user="u")
        )

    assert exc.value.code == "LLM_QUOTA_EXCEEDED"
    assert exc.value.status_code == 402
    assert "额度不足" in str(exc.value)
    assert "1008" in str(exc.value)
    assert API_KEY not in str(exc.value)


def test_quota_in_http_402():
    """HTTP 402 → 额度不足（不看 body 也给可行动文案）。"""
    with pytest.raises(LLMQuotaExceeded) as exc:
        _provider(lambda r: httpx.Response(402)).chat(LLMRequest(system="s", user="u"))

    assert "充值" in str(exc.value)


def test_quota_in_429_body_is_quota_not_rate_limit():
    """429 + `insufficient_quota` → 额度不足（不能笼统说「限流，请稍后重试」）。"""
    payload = {"error": {"message": "insufficient_quota", "type": "insufficient_quota"}}

    with pytest.raises(LLMQuotaExceeded):
        _provider(lambda r: httpx.Response(429, json=payload)).chat(
            LLMRequest(system="s", user="u")
        )


def test_plain_429_stays_rate_limited():
    """裸 429（无限额字样）→ 仍是限流，既有口径零变化。"""
    with pytest.raises(LLMRateLimited):
        _provider(lambda r: httpx.Response(429)).chat(LLMRequest(system="s", user="u"))


def test_success_content_mentioning_quota_words_is_not_quota_error():
    """**误判防线**：成功响应里出现「余额」等词，不能被当成额度错误。"""
    content = '{"references": [], "note": "账户余额与额度"}'
    payload = {"choices": [{"message": {"content": content}}]}

    response = _provider(lambda r: httpx.Response(200, json=payload)).chat(
        LLMRequest(system="s", user="u")
    )

    assert response.content == content


def test_empty_content_is_actionable_not_output_invalid():
    """空内容 → 可行动提示，而不是笼统的「输出不合法」。"""
    payload = {"choices": [{"message": {"content": "   "}}]}

    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(200, json=payload)).chat(
            LLMRequest(system="s", user="u")
        )

    assert "空内容" in str(exc.value)
    assert exc.value.code == "LLM_CALL_FAILED"


@pytest.mark.parametrize(
    "handler_factory",
    [
        lambda: (lambda r: httpx.Response(401)),
        lambda: (lambda r: httpx.Response(500)),
        lambda: (lambda r: httpx.Response(200, json={"no": "choices"})),
        lambda: (lambda r: httpx.Response(200, text="not json")),
    ],
)
def test_ac_110_failure_message_never_leaks_api_key(handler_factory):
    """**任何一种失败，异常消息里都不出现 API Key。**"""
    with pytest.raises(LLMCallFailed) as exc:
        _provider(handler_factory()).chat(LLMRequest(system="s", user="u"))

    assert API_KEY not in str(exc.value)


def test_ac_110_timeout_message_never_leaks_api_key():
    """超时路径同样不带 Key。"""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(LLMCallFailed) as exc:
        _provider(handler).chat(LLMRequest(system="s", user="u"))

    assert API_KEY not in str(exc.value)


def test_ac_110_error_code_is_llm_call_failed():
    """错误码统一是 LLM_CALL_FAILED（502）。"""
    with pytest.raises(LLMCallFailed) as exc:
        _provider(lambda r: httpx.Response(500)).chat(LLMRequest(system="s", user="u"))

    assert exc.value.code == "LLM_CALL_FAILED"
    assert exc.value.status_code == 502


# ------------------------------------------------------------ 12.11 期 · 思维链 / max_tokens
#
# AC-296 ~ AC-299 的共同红线：**两个参数都是可选的**——
# 不传时请求体与改造前**逐字节一致**（既有 AC-111 断言零改动就全绿）。
# 全部用 `httpx.MockTransport`，**零真实 socket**。


def _capture_body(**kwargs) -> dict:
    """发一次请求，把请求体原样抓回来。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler, **kwargs).chat(LLMRequest(system="s", user="u"))
    return seen["body"]


# AC-296 · MiniMax + 开关开 → 注入 `thinking: {"type": "disabled"}`


def test_ac_296_minimax_injects_thinking_disabled():
    """MiniMax 模型 + 开关开 → 请求体含 `thinking: {"type": "disabled"}`。"""
    body = _capture_body(model="MiniMax-M3", disable_thinking=True)

    assert body["thinking"] == {"type": "disabled"}


def test_ac_296_minimax_disabled_still_injects():
    """MiniMax-M2 / abab 系列同样命中（MiniMax 全系）。"""
    body = _capture_body(model="abab6.5s-chat", disable_thinking=True)

    assert body["thinking"] == {"type": "disabled"}


# AC-297 · DeepSeek + 开关开 → **不含** `thinking` 键，改用 DeepSeek 族参数


def test_ac_297_deepseek_does_not_send_minimax_thinking_key():
    """DeepSeek 不认 `thinking` 键——发过去供应商会直接 400。"""
    body = _capture_body(model="deepseek-chat", disable_thinking=True)

    assert "thinking" not in body


def test_ac_297_deepseek_r1_uses_enable_thinking():
    """DeepSeek-R1 用 `enable_thinking: false`。"""
    body = _capture_body(model="deepseek-r1", disable_thinking=True)

    assert body["enable_thinking"] is False
    assert "thinking" not in body


def test_ac_297_deepseek_reasoner_uses_enable_thinking():
    """DeepSeek 官方推理模型名是 `deepseek-reasoner`（`deepseek-r1` 是权重侧叫法）。

    两个名字都必须命中，否则用户配了 `deepseek-reasoner` 打开开关也会**静默不注入**，
    看起来「开关没生效」。
    """
    body = _capture_body(model="deepseek-reasoner", disable_thinking=True)

    assert body["enable_thinking"] is False
    assert "thinking" not in body


def test_ac_297_unknown_model_family_injects_nothing():
    """**匹配不到模型族就什么都不注入**——宁可慢一点也不不能发错参数。"""
    body = _capture_body(model="some-unknown-model", disable_thinking=True)

    assert "thinking" not in body
    assert "enable_thinking" not in body
    assert "reasoning_effort" not in body


def test_ac_297_no_thinking_params_means_no_400():
    """未知模型 + 开关开 → 请求体没有任何思考参数（不会因参数名不对而 400）。

    19 期 T316a（AC-541 / D13）：默认 `temperature=None` 不发该键 → 默认 body 仍只有
    `model` + `messages` 两个键（逐字节一致）。
    """
    body = _capture_body(model="mystery-model-x", disable_thinking=True)

    assert set(body) == {"model", "messages"}


# AC-298 · `max_tokens` 兜底上界


def test_ac_298_provider_max_tokens_is_sent():
    """provider 配了 `max_tokens` → 请求体带上这个值。"""
    body = _capture_body(max_tokens=4096)

    assert body["max_tokens"] == 4096


def test_ac_298_request_max_tokens_wins_over_provider():
    """调用点显式给了 `max_tokens` → **以调用点的为准**。"""
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    _provider(handler, max_tokens=4096).chat(
        LLMRequest(system="s", user="u", max_tokens=1234)
    )

    assert seen["body"]["max_tokens"] == 1234


def test_ac_298_absent_max_tokens_means_no_key():
    """**没配就不发这个键**——存量行为逐字节不变（红线）。"""
    body = _capture_body()

    assert "max_tokens" not in body


def test_ac_298_default_max_tokens_constant_exists():
    """兜底上界常量在，供配置层 / 调用层选用（provider 自己不自动套用）。"""
    assert DEFAULT_MAX_TOKENS == 8000


# AC-299 · 开关关 → 请求体不含任何思维链参数


def test_ac_299_switch_off_sends_no_thinking_params():
    """开关关（默认）→ 请求体不含任何思维链参数。"""
    body = _capture_body(model="MiniMax-M3", disable_thinking=False)

    assert "thinking" not in body
    assert "enable_thinking" not in body
    assert "reasoning_effort" not in body


def test_ac_299_default_is_off():
    """**默认就是关**——不传时行为与改造前逐字节一致。"""
    body = _capture_body(model="MiniMax-M3")

    assert "thinking" not in body


def test_ac_299_switch_off_with_max_tokens_only_adds_limit():
    """开关关 + 配了 `max_tokens` → 只多出上界，思维链参数一个都没有。"""
    body = _capture_body(model="MiniMax-M3", disable_thinking=False, max_tokens=2048)

    assert body["max_tokens"] == 2048
    assert "thinking" not in body


# `thinking_disabled_params` 本身的分派逻辑


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("MiniMax-M3", {"thinking": {"type": "disabled"}}),
        ("minimax-m2", {"thinking": {"type": "disabled"}}),
        ("abab6.5s-chat", {"thinking": {"type": "disabled"}}),
        ("qwen3-32b", {"enable_thinking": False}),
        ("deepseek-r1", {"enable_thinking": False}),
        ("gpt-oss-120b", {"reasoning_effort": "none"}),
        ("deepseek-chat", {}),
        ("gpt-4o", {}),
        ("", {}),
    ],
)
def test_thinking_disabled_params_dispatch(model, expected):
    """按模型族分派；匹配不到返回空 dict。"""
    assert thinking_disabled_params(model) == expected


def test_thinking_disabled_params_returns_copy():
    """返回的是**副本**——调用方改了不会污染模块级映射表。"""
    first = thinking_disabled_params("minimax-m3")
    first["thinking"] = {"type": "mutated"}

    assert thinking_disabled_params("minimax-m3") == {"thinking": {"type": "disabled"}}

