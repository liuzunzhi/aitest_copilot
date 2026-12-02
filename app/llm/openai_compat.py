"""OpenAI 兼容的真实大模型供应商。

端点 `POST {base_url}/chat/completions`，兼容 DeepSeek、通义千问等
一切 OpenAI 兼容服务。

设计取舍：

- **用 `httpx` 而不是 `openai` SDK**：SDK 自带重试、代理、异步体系，
  我们只要「一次 POST + 一次 JSON 解析」，SDK 太重；
- **超时必填**：`httpx.Timeout(connect=5.0, read=timeout_seconds, ...)`，
  绝不允许出现无超时的网络调用；
- **不传 `temperature`**：不同供应商的默认值差异大，
  传固定值反而制造行为不一致；
- **`max_tokens` 可选**（12.11 期）：不传就**不发**这个键——请求体与改造前
  逐字节一致；传了就带上，给输出兜一个上界（见 `DEFAULT_MAX_TOKENS`）；
- **思维链按模型族分派**（12.11 期）：`disable_thinking` 开启时按**模型名**
  注入对应的「关思维链」参数；**匹配不到就什么都不注入**
  （见 `thinking_disabled_params`）；
- **每次 `chat` 新建 Client**：本期调用量小，不做连接池复用，
  避免长连接泄漏与跨线程问题；
- **异常统一收敛到 `LLMCallFailed`**：超时、连接失败、401、500、
  响应结构不对——对前端都是同一件事：「模型调不动」。
  消息给可读原因，但**永远不带 API Key**。

`transport` 参数让测试能注入 `httpx.MockTransport`，**不产生真实 socket**。
"""

from __future__ import annotations

import httpx

from app.common.errors import LLMCallFailed, LLMRateLimited, LLMTimeout
from app.llm.schemas import LLMRequest, LLMResponse, TokenUsage

# 「关闭思维链」的请求体参数，**按模型族**分派。
#
# **为什么必须分派**：思维链参数**不是 OpenAI 标准**，
# 各家推理模型的叫法完全不同——把 MiniMax 的 `thinking` 发给 DeepSeek，
# 供应商会直接返回 400（unknown parameter），调用彻底失败。
#
# **为什么按模型名而不是 base_url**：base_url 是用户自己填的
# （可能指向代理、私有部署），**模型名才是模型的真实标识**。
#
# 匹配不到就**不注入任何思考参数**（退化为「只靠 max_tokens 上界兜住」）——
# 宁可慢一点也不不能发错参数让调用直接 400。
_THINKING_DISABLED_PARAMS: tuple[tuple[str, dict], ...] = (
    # MiniMax 全系（M1 / M2 / M3 / abab 系列）
    ("minimax", {"thinking": {"type": "disabled"}}),
    ("abab", {"thinking": {"type": "disabled"}}),
    # Qwen3：vLLM / DashScope 口径
    ("qwen3", {"enable_thinking": False}),
    # DeepSeek 推理模型：官方实际模型名是 `deepseek-reasoner`，
    # `deepseek-r1` 是开源权重侧的叫法——两个都收，避免「配了开关却静默不注入」。
    ("deepseek-r1", {"enable_thinking": False}),
    ("deepseek-reasoner", {"enable_thinking": False}),
    # GPT-OSS
    ("gpt-oss", {"reasoning_effort": "none"}),
)

# 调用点**没给** `max_tokens` 时的兜底上界（供配置层 / 调用层选用）。
#
# **为什么要有**：改造前本文件**根本不传** `max_tokens`，
# 供应商侧输出无上界——一次失控的输出就能烧掉整个超时预算
# （真实事故：MiniMax-M3 的思维链输出了 2.7 万字符，60 秒超时，
# JSON 答案一个字都没写出来）。
#
# **注意**：provider **不会自动套用**这个值——「不传就保持原样」是硬要求，
# 存量行为必须逐字节不变。要不要用、用多少，由配置层 / 调用层显式决定。
DEFAULT_MAX_TOKENS = 8000


def thinking_disabled_params(model: str) -> dict:
    """按模型名给出「关闭思维链」的请求体参数。

    **匹配不到就返回空 dict**——不注入任何思考参数。
    见 `_THINKING_DISABLED_PARAMS` 的注释（为什么必须按族分派）。
    """
    lowered = (model or "").lower()
    for keyword, params in _THINKING_DISABLED_PARAMS:
        if keyword in lowered:
            return dict(params)
    return {}


class OpenAICompatProvider:
    """OpenAI 兼容供应商。"""

    name = "openai_compat"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: int = 60,
        transport: httpx.BaseTransport | None = None,
        provider_name: str | None = None,
        provider_id: int | None = None,
        disable_thinking: bool = False,
        max_tokens: int | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._transport = transport
        # 配置身份快照：运行留痕要记「用的哪条配置」，而不是「用的哪个类型」
        self.provider_name = provider_name or self.name
        self.provider_id = provider_id
        # 12.11 期：关闭推理模型的思维链。
        # **默认 False** —— 不传时行为与改造前逐字节一致。
        self.disable_thinking = disable_thinking
        # 12.11 期：输出 token 上界。**默认 None** —— 不传就不发 `max_tokens`，
        # 请求体与改造前逐字节一致（存量行为不变）。
        self.max_tokens = max_tokens
        # 与 MockProvider 同契约：调用次数可数，便于写运行留痕
        self.calls: list[LLMRequest] = []

    @classmethod
    def from_config(
        cls,
        config,
        api_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ):
        """从 `LLMProviderConfig` 行构造。

        `api_key` 必须是**解密后**的明文——配置行里只有密文
        （`api_key_ciphertext`），解密由调用方（工厂）负责，
        解密失败在那里抛 `LLMConfigInvalid`。

        12.11 期：这两列由迁移 `0032` 加入；用 `getattr` 兜底是为了
        兼容测试里用 `SimpleNamespace` 之类造的轻量 config——
        缺字段时退化成「关 / 不限制」，与改造前行为一致。
        """
        return cls(
            base_url=config.base_url,
            api_key=api_key,
            model=config.model,
            timeout_seconds=config.timeout_seconds,
            transport=transport,
            provider_name=getattr(config, "name", None),
            provider_id=getattr(config, "id", None),
            disable_thinking=bool(getattr(config, "disable_thinking", 0) or 0),
            max_tokens=getattr(config, "max_tokens", None),
        )

    def chat(self, req: LLMRequest) -> LLMResponse:
        """发一次请求并解析响应。"""
        self.calls.append(req)
        index = len(self.calls) - 1

        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": req.system},
                {"role": "user", "content": req.user},
            ],
        }
        # 12.11 期：关闭思维链（**按模型族分派**，匹配不到就不注入——
        # 发错参数供应商会直接 400，比慢更糟）。
        if self.disable_thinking:
            payload.update(thinking_disabled_params(self.model))
        # 12.11 期：输出 token 上界。**不传就不发**——请求体与改造前逐字节一致。
        # 调用点显式给了 `max_tokens` 时以调用点的为准（更精细的任务自己定上界）。
        limit = req.max_tokens or self.max_tokens
        if limit is not None:
            payload["max_tokens"] = limit
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        timeout = httpx.Timeout(
            connect=5.0,
            read=self.timeout_seconds,
            write=self.timeout_seconds,
            pool=5.0,
        )

        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                response = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            # 12.10 期 T181.5：超时单独一个错误码（504）——
            # 它是**可重试**的瞬时故障，用户该看到「稍后重试」而不是「输出不合法」。
            raise LLMTimeout(
                f"调用大模型超时（超过 {self.timeout_seconds} 秒），请稍后重试"
            ) from exc
        except httpx.ConnectError as exc:
            raise LLMCallFailed(
                "无法连接大模型服务，请检查 Base URL 与网络"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMCallFailed(
                f"调用大模型失败：{type(exc).__name__}"
            ) from exc

        if response.status_code in (401, 403):
            raise LLMCallFailed(
                f"大模型鉴权失败（HTTP {response.status_code}），请检查 API Key"
            )
        if response.status_code == 429:
            # 12.10 期 T181.5：限流单独一个错误码（429），与超时同族。
            raise LLMRateLimited("大模型服务限流，请稍后重试")
        if response.status_code >= 400:
            raise LLMCallFailed(f"大模型返回 HTTP {response.status_code}")

        try:
            data = response.json()
        except ValueError as exc:
            raise LLMCallFailed("大模型返回结构不合法") from exc

        content = self._extract_content(data)
        return LLMResponse(
            content=content,
            usage=self._extract_usage(data),
            model=self.model,
            raw={"request": req.model_dump(), "index": index},
        )

    def _extract_content(self, data) -> str:
        """取 `choices[0].message.content`。结构不符抛 `LLMCallFailed`。"""
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMCallFailed("大模型返回结构不合法") from exc
        if not isinstance(content, str):
            raise LLMCallFailed("大模型返回结构不合法")
        return content

    def _extract_usage(self, data) -> TokenUsage:
        """透传 `usage`，但**不落库、不计费**。没有就留 0。"""
        raw = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            return TokenUsage()
        return TokenUsage(
            prompt_tokens=int(raw.get("prompt_tokens") or 0),
            completion_tokens=int(raw.get("completion_tokens") or 0),
            total_tokens=int(raw.get("total_tokens") or 0),
        )


__all__ = ["DEFAULT_MAX_TOKENS", "OpenAICompatProvider", "thinking_disabled_params"]
