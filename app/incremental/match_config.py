"""新链路（`增量分析·匹配助手`）的策略配置与四道防爆炸闸（15 期 T232）。

**为什么不在 `diffusion_config.py` 里加这些键**

`diffusion_config.py` 是**旧链路**的扩散参数（边类型 / 跳数 / 断环 / 阈值），
旧链路的语义已经被 14 期锁死、被大量既有用例断言。新链路是**另一套策略**
（上游硬限 1~2 跳、上游置信度下限、单根截断、Text Diff 阈值），
混进旧模块会让「扩散配置」这个模块名名不副同，
也会让「改新链路参数」变成一个会牵动旧链路回归的高风险动作
（plan §2.5 P1-10 裁决）。

**读侧永远有兜底**（沿用 `diffusion_config.py` 的既有约定）

配置是运维手工维护的：有人把 `upstream_max_hops` 写成 `"两跳"`、
把 `upstream_enabled` 写成 `"yes"`——这些都**不该让分析失败**。
缺失 / 非法 / 越界一律回落默认值 + 记 warning。

**兜底的边界**：只兜「配置读不出来 / 读出来不合法」，
**不兜数据库连不上**——那是环境故障，静默兜底会让排查的人看不到错误。

------------------------------------------------------------------
四道防爆炸闸（spec §3.6 / plan §5.1）
------------------------------------------------------------------

**上游扩散是最危险的一条**：它是**反向图遍历**。图里一个「被广泛引用的
公共章节」（比如「2. 接口规范」被 30 个章节引用）会让**所有引用方**都命中；
1 跳就可能引入几十个章节，2 跳是**指数级**。没有硬上限，一次分析就能
把实体表撑爆——而且是**静默撑爆**，用户只会觉得「结果好多」。

| 闸 | 机制 | 落点 |
|---|---|---|
| ① | 跳数**硬上限 2**，配置越界**钳制**不生效 | `_clamp_upstream_hops` |
| ② | 上游路径置信度 **< 0.5 直接丢弃** | `upstream_walk_config`（映射成 `min_path_confidence`） |
| ③ | 单根上游命中 **> 50 截断** + `stats.match_upstream_truncated` | `cap_upstream_chapters` |
| ④ | 树徽标**只标跳数不标数量** | 前端（本期不在本模块） |

**闸② 的实现为什么是「映射成 `min_path_confidence`」而不是自己写过滤**

`walk` 已有「产出时按阈值过滤、阈值不参与剪枝」的成熟语义（14 期 T218），
件数、边界、`None` 的语义都被既有用例钉死。把 0.5 映射进去，
就**不需要新增任何过滤代码**，也不会引入「两套阈值语义」。

⚠️ **调用方必须用 `WalkResult.paths` 派生受影响实体，不能用 `.visited`**：
`visited` 是「走到的章节」集合，闸② 过滤发生在产出路径这一步，
弱路径的终点仍在 `visited` 里。用 `visited` 会让闸② 形同虚设。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.common.settings import get_setting
from app.incremental.diffusion_config import DiffusionConfig
from app.incremental.text_diff import (
    DEFAULT_DIFF_TEXT_LIMIT,
    KEY_DIFF_TEXT_LIMIT,
    MIN_DIFF_TEXT_LIMIT,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 配置 key
# 命名空间统一 `incremental.match.*`：与旧链路的 `incremental.diffusion.*`
# / `incremental.split.*` **完全不相交**，运维一眼能看出属于哪条链路。
KEY_UPSTREAM_MAX_HOPS = "incremental.match.upstream_max_hops"
KEY_UPSTREAM_ENABLED = "incremental.match.upstream_enabled"
# `KEY_DIFF_TEXT_LIMIT` 与默认值/下限**直接复用 `text_diff.py` 的定义**
# （上方 import），不在这里重新写一遍常量——两处各自维护必然漂移
# （同一份配置两个默认值，改一处漏一处就是「配置写了 1500 但实际按 2000
# 降级」这类幽灵问题）。它在本模块的 `__all__` 里**转出**，调用方不必关心
# 它原本定义在哪个模块。

# ---------------------------------------------------------------- 默认值
# 上游默认**只给 1 跳**：1 跳 = 「直接引用了根章节的那些章节」——
# 这是**最确定**的受影响面。2 跳留给运营按需放开。
DEFAULT_UPSTREAM_MAX_HOPS = 1
DEFAULT_UPSTREAM_ENABLED = True

# 闸①：跳数硬上下限。**越界取边界值，不报错**（钳制而不是拒绝）。
MIN_UPSTREAM_HOPS = 1
MAX_UPSTREAM_HOPS = 2

# 闸②：上游路径置信度下限。低于它的路径**不产生受影响实体**。
# 0.5 与 `graph_walk._STRENGTH_MEDIUM` 同值，语义上是「至少中等强度才算数」。
UPSTREAM_MIN_CONFIDENCE = Decimal("0.50")

# 闸③：单个分析根的上游命中章节数上限。超了截断并写
# `stats.match_upstream_truncated`——**不静默丢弃**。
UPSTREAM_MAX_CHAPTERS_PER_ROOT = 50

# 「解析失败」的哨兵。**不能拿 `None` 当失败**——
# 这些配置项的合法值全是具体类型，但 `_INVALID` 让「读到了但是坏的」
# 与「根本没配」共用一条兜底路径，不会互相混淆。
_INVALID = object()


# ------------------------------------------------------------ 闸① 钳制


def _clamp_upstream_hops(value: Any) -> int:
    """闸①：把上游跳数**硬钳制在 1~2**，越界取边界值，**不报错**。

    | 输入 | 输出 | 含义 |
    |---|---|---|
    | `0` | `1` | 不许关闭上游（要关请用 `upstream_enabled`） |
    | `1` | `1` | 默认值 |
    | `2` | `2` | 放开到最大 |
    | `99` | `2` | 越上界钳到 2 |
    | `-1` | `1` | 越下界钳到 1 |

    **为什么 0 钳成 1 而不是允许 0**：「关掉上游」有独立开关
    `upstream_enabled`；跳数 0 与「关闭」是两种意图，
    用同一个字段表达会让「配置写成 0 想关掉」和「配置写错成 0」无法区分。
    钳成 1 是**最保守的可用值**，且与「硬上限 2」对称。

    **为什么钳制而不是报错**：配置坏掉不能让分析失败（读侧兜底约定）。
    跳数算错用户看得见（结果面变宽/变窄），报错的代价更大。
    """
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_UPSTREAM_MAX_HOPS
    if number < MIN_UPSTREAM_HOPS:
        return MIN_UPSTREAM_HOPS
    if number > MAX_UPSTREAM_HOPS:
        return MAX_UPSTREAM_HOPS
    return number


# ------------------------------------------------------------ 取值解析
#
# 刻意**不 import** `diffusion_config._as_int` / `._as_bool`：
# 跨模块 import 私有函数是耦合（`chapter_diff.py` 重写 `_title_path`
# 也是这个理由）。两边的解析口径一致，由用例分别锁定。


def _as_int(value: Any) -> Any:
    """整数。`bool` 不算整数（`True` 会被当成 1，静默改变跳数）。"""
    if isinstance(value, bool):
        return _INVALID
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return _INVALID
        if isinstance(decoded, bool) or not isinstance(decoded, int):
            return _INVALID
        return decoded
    return _INVALID


def _as_bool(value: Any) -> Any:
    """布尔。接受原生 `bool` 或 JSON 布尔字符串（`"true"` / `"false"`）。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return _INVALID
        if isinstance(decoded, bool):
            return decoded
    return _INVALID


def _read_parsed(session: Session, key: str, parser: Any) -> tuple[bool, Any]:
    """读一个配置项并解析，返回 `(是否采用配置值, 解析结果)`。

    **缺键**（`get_setting` 抛 `KeyError`）与**解析失败**都算「不采用」，
    由调用方回落默认值并记账。
    """
    try:
        raw = get_setting(key, session)
    except KeyError:
        return False, None
    parsed = parser(raw)
    if parsed is _INVALID:
        return False, None
    return True, parsed


# ------------------------------------------------------------ 配置对象


@dataclass(frozen=True)
class UpstreamConfig:
    """新链路的上游扩散策略（**只读**，用 `dataclasses.replace` 派生变体）。

    | 字段 | 含义 | 默认 |
    |---|---|---|
    | `enabled` | 是否跑上游扩散 | `True` |
    | `max_hops` | 上游最多几跳（**已钳制在 1~2**） | `1` |
    | `min_path_confidence` | 闸②：路径置信度下限 | `0.50` |
    | `max_chapters_per_root` | 闸③：单根命中章节上限 | `50` |
    | `diff_text_limit` | Text Diff 降级阈值（字） | `2000` |
    """

    enabled: bool = DEFAULT_UPSTREAM_ENABLED
    max_hops: int = DEFAULT_UPSTREAM_MAX_HOPS
    min_path_confidence: Decimal = UPSTREAM_MIN_CONFIDENCE
    max_chapters_per_root: int = UPSTREAM_MAX_CHAPTERS_PER_ROOT
    diff_text_limit: int = DEFAULT_DIFF_TEXT_LIMIT


def load_upstream_config(session: Session) -> UpstreamConfig:
    """读新链路的上游扩散配置；**缺失或非法一律回落默认值**，并记 warning。

    **绝不抛异常**：这是「让分析不失败」的落点。
    读到的值逐项独立判定——一项坏的不影响其它项。

    `session` 必须由调用方传入（复用调用方事务）；
    不传 session 会另开一条连接，在事务里容易踩到锁等待。

    **`diff_text_limit` 的下限是 500**：低于它的阈值会让几乎所有章节都走降级，
    行级 diff 这个功能就等于没有。**越下限按 500 处理**（而不是非法回落 2000）——
    用户写了 100 说明他确实想调小，只是不知道下限；按 500 是「尽量满足 + 保住功能」。
    """
    fallback_keys: list[str] = []

    ok, max_hops = _read_parsed(session, KEY_UPSTREAM_MAX_HOPS, _as_int)
    if not ok:
        clamped_hops = DEFAULT_UPSTREAM_MAX_HOPS
        fallback_keys.append(KEY_UPSTREAM_MAX_HOPS)
    else:
        clamped_hops = _clamp_upstream_hops(max_hops)
        if clamped_hops != max_hops:
            # 越界：钳制到边界（不报错），但要记下来——它说明配置写错了
            fallback_keys.append(KEY_UPSTREAM_MAX_HOPS)

    ok, enabled = _read_parsed(session, KEY_UPSTREAM_ENABLED, _as_bool)
    if not ok:
        enabled = DEFAULT_UPSTREAM_ENABLED
        fallback_keys.append(KEY_UPSTREAM_ENABLED)

    ok, diff_limit = _read_parsed(session, KEY_DIFF_TEXT_LIMIT, _as_int)
    if not ok:
        diff_limit = DEFAULT_DIFF_TEXT_LIMIT
        fallback_keys.append(KEY_DIFF_TEXT_LIMIT)
    elif diff_limit < MIN_DIFF_TEXT_LIMIT:
        # 越下限按 500：用户确实想调小，但功能下限不能破
        diff_limit = MIN_DIFF_TEXT_LIMIT
        fallback_keys.append(KEY_DIFF_TEXT_LIMIT)

    if fallback_keys:
        logger.warning(
            "新链路上游配置兜底：%s 缺失或取值非法，已回落默认值（分析不中断）",
            "、".join(fallback_keys),
        )

    return UpstreamConfig(
        enabled=bool(enabled),
        max_hops=int(clamped_hops),
        min_path_confidence=UPSTREAM_MIN_CONFIDENCE,
        max_chapters_per_root=UPSTREAM_MAX_CHAPTERS_PER_ROOT,
        diff_text_limit=int(diff_limit),
    )


# ------------------------------------------------------------ 闸② 映射


def upstream_walk_config(
    base: DiffusionConfig,
    upstream: UpstreamConfig,
) -> DiffusionConfig:
    """把上游策略映射成一份 `DiffusionConfig`，直接喂给 `walk`。

    **只覆盖两项**（其余继承 base，保持「同一张图、同一套边类型」）：

    | 项 | 覆盖成 | 为什么 |
    |---|---|---|
    | `max_hops` | `upstream.max_hops`（已钳制 1~2） | 闸① |
    | `min_path_confidence` | `max(base 的阈值, 0.50)` | 闸② |

    **闸② 取 `max` 而不是直接赋 0.5**：旧链路的全局阈值如果被运营调到
    0.8（更严），上游不该反而变松。取两者较严的那个才是单调安全的。

    **`cycle_policy` 不覆盖**：默认 `global_visited`（首达即固定）——
    上游问的是「谁需要回归」，同一个章节只需要出现一次，
    允许「不同路径重复命中」只会让实体表变长，没有信息增量。

    ⚠️ 调用方必须用 `WalkResult.paths` 派生实体，不能用 `.visited`（见模块 docstring）。
    """
    threshold = base.min_path_confidence
    if threshold is None or threshold < upstream.min_path_confidence:
        threshold = upstream.min_path_confidence
    return replace(
        base,
        max_hops=upstream.max_hops,
        min_path_confidence=threshold,
    )


# ------------------------------------------------------------ 闸③ 截断


def cap_upstream_chapters(
    chapter_ids: list[int],
    *,
    limit: int = UPSTREAM_MAX_CHAPTERS_PER_ROOT,
) -> tuple[tuple[int, ...], bool]:
    """闸③：单个分析根的上游命中章节数**超上限则截断**。

    返回 `(保留的章节 id, 是否发生了截断)`。

    **保留前 `limit` 个**（不排序、不抽样）：传入顺序来自 `walk` 的路径排序
    （先 `hops` 后章节 id），所以「保留前 N 个」= **优先保留跳数更近的**
    ——这正是用户想要的（1 跳比 2 跳更确定）。

    **必须回传截断标记**：调用方要把它写进 `stats.match_upstream_truncated`。
    「静默截断」是 spec 明确禁止的——用户会以为上游只有 50 个引用方。
    """
    if len(chapter_ids) <= limit:
        return tuple(chapter_ids), False
    return tuple(chapter_ids[:limit]), True


__all__ = [
    "DEFAULT_DIFF_TEXT_LIMIT",
    "DEFAULT_UPSTREAM_ENABLED",
    "DEFAULT_UPSTREAM_MAX_HOPS",
    "KEY_DIFF_TEXT_LIMIT",
    "KEY_UPSTREAM_ENABLED",
    "KEY_UPSTREAM_MAX_HOPS",
    "MAX_UPSTREAM_HOPS",
    "MIN_DIFF_TEXT_LIMIT",
    "MIN_UPSTREAM_HOPS",
    "UPSTREAM_MAX_CHAPTERS_PER_ROOT",
    "UPSTREAM_MIN_CONFIDENCE",
    "UpstreamConfig",
    "cap_upstream_chapters",
    "load_upstream_config",
    "upstream_walk_config",
]
