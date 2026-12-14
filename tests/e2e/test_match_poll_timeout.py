"""轮询上限的**常量锁死**（15.5 期 T247 · AC-399 前半）。

**为什么单独一个文件**：把「180 秒 → 60 分钟」这件事变成**有断言保护的事实**。
没有这条断言，改回 `180_000` / `1_800_000` 不会有任何用例变红——
前端缺陷会静默回归，而它的表现（一次**成功的**真实 LLM 运行被判成失败）
只在慢模型下出现，本地 Mock 永远测不出来。

**断言的是源码里的字面量**（不是导出的值）：生产代码里没有导出这个常量，
也不该为了测试去导出（那会多一个公开 API 面）。这里直接读源文件，
正则取 `PROGRESS_POLL_TIMEOUT = <数字>`，比对字面量 `3_600_000`。

**注入机制也一并锁死**（P0-5：机制唯一）：
URL 参数 `?pollTimeoutMs=` 是**唯一**的注入口——
禁止再冒出一个 `window.__MATCH_POLL_TIMEOUT__` 之类的全局变量
（那类全局在生产构建里也留着，是随时会被人误用的后门）。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

REPO_ROOT = Path(__file__).resolve().parents[2]
PANEL_SOURCE = REPO_ROOT / "web" / "src" / "pages" / "MatchAnalysisPanel.tsx"

# **期望的字面量**：60 分钟 = 3_600_000ms（spec §8 的算式）。
EXPECTED_TIMEOUT_MS = 3_600_000

_TIMEOUT_PATTERN = re.compile(
    r"const\s+PROGRESS_POLL_TIMEOUT\s*=\s*([0-9_]+)",
)


def _panel_source() -> str:
    assert PANEL_SOURCE.exists(), f"前端源码不存在：{PANEL_SOURCE}"
    return PANEL_SOURCE.read_text(encoding="utf-8")


@pytest.mark.task("T247")
def test_ac_399_poll_timeout_constant_is_60_minutes() -> None:
    """AC-399：轮询上限的字面量必须是 `3_600_000`（60 分钟）。

    **变异测试**：把它改成 `180_000`（原值）或 `1_800_000`（30 分钟）
    → 本用例必须变红。
    """
    source = _panel_source()
    matched = _TIMEOUT_PATTERN.search(source)
    assert matched is not None, (
        "MatchAnalysisPanel.tsx 里找不到 `const PROGRESS_POLL_TIMEOUT = <数字>`——"
        "常量被改名或删除时本用例会直接失败（防止断言悄悄失效）"
    )
    literal = matched.group(1)
    assert literal == "3_600_000", (
        f"轮询上限必须是 60 分钟（3_600_000ms），实测字面量 {literal}"
        f"（={int(literal.replace('_', '')) / 60_000:.1f} 分钟）"
    )
    assert int(literal.replace("_", "")) == EXPECTED_TIMEOUT_MS
    print(f"[断言] 轮询上限字面量 = {literal}（= 60 分钟）")


@pytest.mark.task("T247")
def test_ac_399_poll_timeout_injection_is_url_param_only() -> None:
    """AC-399：注入机制唯一——只认 URL 参数 `?pollTimeoutMs=`。

    **为什么要有这条**：spec §1.3 的 P0-5 要求「机制唯一，禁止两套」。
    若有人图方便再加一个 `window.__MATCH_POLL_TIMEOUT__` 全局，
    e2e 就会有两套注入路径——用例会跑到哪一套取决于实现细节，
    「注入未到点 / 注入到点」两条判据就失去意义。
    """
    source = _panel_source()
    assert "pollTimeoutMs" in source, (
        "必须支持 URL 参数注入（`?pollTimeoutMs=`）——用例靠它把 60 分钟"
        "压缩成秒级来验证「到点 / 未到点」"
    )
    assert "import.meta.env.DEV" in source, (
        "注入必须只在 DEV / e2e 环境生效（生产构建忽略该参数）"
    )
    for forbidden in (
        "window.__MATCH_POLL_TIMEOUT__",
        "window.__matchPollTimeout",
        "localStorage.getItem('pollTimeoutMs')",
    ):
        assert forbidden not in source, (
            f"发现第二种注入机制 `{forbidden}`——注入口必须唯一（URL 参数）"
        )
    print("[断言] 注入机制唯一：URL 参数 `?pollTimeoutMs=`（仅 DEV 生效）")
