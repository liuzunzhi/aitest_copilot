"""12.11 期 T187 · 「全局只有一个 provider 入口」的结构防呆。

**为什么要有这个文件**：12.11 期给配置加了「关闭思维链」开关，
它只有在「所有业务模块都从 `get_provider()` 拿 provider」时才是全局生效的。
一旦有人在某个引擎里自己 `OpenAICompatProvider(...)` 造一个，
那个模块就会**静默绕开配置**——超时照旧、开关形同虚设，而且很难发现。

所以这里用两条最稳的断言把它钉住：

1. **源码扫描**：`app/` 下能构造 `OpenAICompatProvider` 的地方只有
   工厂、provider 自身、和配置连通性测试三处；
2. **签名断言**：4 个业务模块（需求推导 / 增量分析 / 测试点 / 用例生成）
   的 service 入口都**必须**收 `provider` 参数——即 provider 由外部注入，
   不是内部自造。

不依赖 FastAPI 的路由内部结构（`_IncludedRouter` 之类的实现细节会随版本变），
只依赖「源码里有没有那句构造」和「函数签名长什么样」，升级不会让它失效。
"""

import inspect
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parents[2] / "app"

# 允许出现 `OpenAICompatProvider(...)` 的文件（相对 `app/`）。
ALLOWED_CONSTRUCTORS = {
    "llm/provider.py",  # 工厂本身
    "llm/openai_compat.py",  # 类定义所在
    "llm_admin/provider_service.py",  # 连通性测试：也走 from_config，同样吃配置
}


def test_only_factory_constructs_provider():
    """`app/` 下除白名单外，**没有任何地方**自己造 provider。

    这条一旦失败，说明有人绕开了配置——那个模块的思维链开关不会生效。
    """
    offenders: list[str] = []
    for path in APP_DIR.rglob("*.py"):
        if "OpenAICompatProvider(" not in path.read_text(encoding="utf-8"):
            continue
        relative = path.relative_to(APP_DIR).as_posix()
        if relative not in ALLOWED_CONSTRUCTORS:
            offenders.append(relative)

    assert offenders == [], (
        "以下文件自行构造了 OpenAICompatProvider，会绕开 `get_provider()` 配置："
        f"{offenders}"
    )


# 4 个业务模块的 service 入口：都必须由外部注入 provider。
MODULE_ENTRIES = [
    ("需求推导", "app.baselines.service", "run_document_derive"),
    ("流程反推", "app.process_baselines.service", "run_derive"),
    ("增量分析", "app.incremental.service", "create_analysis"),
    ("测试点分析", "app.test_points.service", "create_analysis"),
    ("用例生成", "app.test_cases.service", "run_analysis"),
    ("章节引用图", "app.incremental.links", "analyze_links"),
]


@pytest.mark.parametrize(
    ("label", "module_path", "func_name"),
    MODULE_ENTRIES,
    ids=[item[0] for item in MODULE_ENTRIES],
)
def test_module_entry_takes_injected_provider(label, module_path, func_name):
    """`{label}` 的入口必须收 `provider` 参数——由 `get_provider()` 注入。"""
    module = __import__(module_path, fromlist=[func_name])
    func = getattr(module, func_name)

    assert "provider" in inspect.signature(func).parameters, (
        f"{label} 的入口 `{module_path}.{func_name}` 没有 provider 参数，"
        "说明它可能自己造 provider、绕开了配置"
    )
