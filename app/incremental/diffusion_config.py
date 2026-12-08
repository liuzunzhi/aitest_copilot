"""扩散配置（14 期 T218 · AC-348）。

**配置项落在 `system_settings`**（key → JSON 值），读侧**永远有兜底**：
配置缺失或取值非法 → 回落默认值 + 记 warning，**绝不让分析失败**。

**为什么必须有兜底**

配置表是「运维手工维护」的：有人把 `max_hops` 写成 `"三跳"`、
有人把 `edge_types` 写成 `["depends_on",]`（尾逗号不是合法 JSON）——
这些都不该让整个增量分析跑不起来。扩散参数只影响「波及面算多宽」，
算错了用户看得见（结论清单不对）；但让分析**直接报错**的代价更大：
用户什么结果都拿不到。

**兜底的边界**：只兜「配置读不出来 / 读出来不合法」，
**不兜数据库连不上**——那是环境故障而不是配置问题，
静默兜底会让排查的人完全看不到错误。

**默认值 = 旧行为**（tasks.md 红线 3）：`depends_on, references` / 3 跳 /
`global_visited`——与 13 期 `impact.py` 的硬编码逐条一致，
T220 改接统一引擎后结果不变。

**本模块只管「扩散」这一个维度**，不顺手管别的开关：

| 开关 | 归属 |
|---|---|
| `incremental.split.skip_unchanged` | 14 期 T222（章节 diff 那条线） |
| `incremental.apply.auto_affected` | 14 期 T221-3（产出阶段，**本模块代读**） |

**为什么不在引用图模块里放这些配置**：引用图只存事实，
「哪些边能传导 / 走几跳 / 置信度阈值」是**消费侧策略**，
放在增量分析模块里，图模块才不会反向长出扩散语义。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from app.common.settings import get_setting

logger = logging.getLogger(__name__)

# ---- 配置 key（`system_settings.key`） ----
KEY_EDGE_TYPES = "incremental.diffusion.edge_types"
KEY_MAX_HOPS = "incremental.diffusion.max_hops"
KEY_CYCLE_POLICY = "incremental.diffusion.cycle_policy"
KEY_MIN_PATH_CONFIDENCE = "incremental.diffusion.min_path_confidence"
KEY_INCLUDE_HISTORY = "incremental.diffusion.include_history"
# 14 期 T221-3：渠道 C 自动打 `affected` 的开关（D7）。
# **放在本模块而不是别处**：它与扩散参数是同一族开关（都归增量分析模块管），
# 且复用下面的 `_as_bool` 解析与「读侧永远有兜底」的约定。
KEY_AUTO_AFFECTED = "incremental.apply.auto_affected"

# ---- 默认值（= 13 期旧行为，tasks.md 红线 3） ----
DEFAULT_EDGE_TYPES: tuple[str, ...] = ("depends_on", "references")
DEFAULT_MAX_HOPS = 3
DEFAULT_CYCLE_POLICY = "global_visited"
DEFAULT_MIN_PATH_CONFIDENCE: Decimal | None = None
DEFAULT_INCLUDE_HISTORY = False
# **默认 True**：D7 拍板「受影响实体自动打 `affected`，不再需要人工勾选」。
# 关掉就退回 13 期的「人工勾选后回写」旧行为。
DEFAULT_AUTO_AFFECTED = True

# 跳数上下限。越界取边界值（钳制，不报错）。
MIN_HOPS_LIMIT = 1
MAX_HOPS_LIMIT = 5

# 环路策略枚举：
# - `global_visited`：全 visited 集合（13 期原实现，首达即固定）
# - `path_visited`  ：每条路径自带 visited 集合（允许不同种子走到同一节点）
CYCLE_POLICIES: tuple[str, ...] = ("global_visited", "path_visited")

# 「解析失败」的哨兵。**不能拿 `None` 当失败**——
# `min_path_confidence` 的合法值就是 `None`（显式关闭阈值）。
_INVALID = object()


@dataclass(frozen=True)
class DiffusionConfig:
    """扩散参数（**只读**，用 `dataclasses.replace` 派生变体）。

    | 字段 | 含义 |
    |---|---|
    | `edge_types` | 哪些边类型参与章节图扩散 |
    | `max_hops` | 最多走几跳 |
    | `cycle_policy` | 断环策略（见 `CYCLE_POLICIES`） |
    | `min_path_confidence` | 路径置信度下限，低于则丢弃路径（`None` = 不限） |
    | `null_confidence_as` | `confidence IS NULL` 的边按多少参与连乘 |
    | `include_history` | 历史标签是否作为种子 |

    **`null_confidence_as` 默认为 1.0 而不是 0**：人工补链不填置信度，
    按 0 算等于「人工边不参与判定」，与「人工边天然已生效」冲突。
    """

    edge_types: tuple[str, ...] = DEFAULT_EDGE_TYPES
    max_hops: int = DEFAULT_MAX_HOPS
    cycle_policy: str = DEFAULT_CYCLE_POLICY
    min_path_confidence: Decimal | None = DEFAULT_MIN_PATH_CONFIDENCE
    null_confidence_as: Decimal = Decimal("1.0")
    include_history: bool = DEFAULT_INCLUDE_HISTORY


# ------------------------------------------------------------ 取值解析


def _as_str_tuple(value: Any) -> Any:
    """边类型列表。接受原生 `list` 或「JSON 数组字符串」。

    **为什么也接受字符串**：MySQL 的 `JSON` 列读出来已是 `list`，
    但老库 / 手工灌数据时可能存的是 `'["depends_on","references"]'`。
    两种都要认；都不是 → `_INVALID`（回落默认值 + warning）。
    """
    decoded = value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return _INVALID
    if not isinstance(decoded, list):
        return _INVALID
    if not decoded:
        # **空数组是非法值**：会让「没有任何边能传导」，
        # 波及面永远是空的——那显然不是用户想要的结果。
        return _INVALID
    items: list[str] = []
    for item in decoded:
        if not isinstance(item, str) or not item.strip():
            return _INVALID
        items.append(item.strip())
    return tuple(items)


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


def _as_cycle_policy(value: Any) -> Any:
    """环路策略枚举。

    **不做 JSON 解码**：这一项的合法值本身就是 JSON 字符串
    （`"global_visited"`），再 `json.loads` 会把合法的值判成非法。
    """
    if isinstance(value, str) and value in CYCLE_POLICIES:
        return value
    return _INVALID


def _as_threshold(value: Any) -> Any:
    """路径置信度下限：`None`（显式关闭）/ 0~1 的小数 / `_INVALID`。

    越界（<0 或 >1）判为非法而不是钳制——阈值越界说明配置写错了，
    钳到边界会变成「看起来生效了」的假象。
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return _INVALID
    text: str
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            decoded = None
        if decoded is not None:
            if isinstance(decoded, bool) or not isinstance(decoded, (int, float)):
                return _INVALID
            text = str(decoded)
        else:
            text = value
    elif isinstance(value, (int, float)):
        text = str(value)
    else:
        return _INVALID
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        return _INVALID
    if not number.is_finite() or number < 0 or number > 1:
        return _INVALID
    return number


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


def _read_parsed(
    session: Session, key: str, parser: Any
) -> tuple[bool, Any]:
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


# ------------------------------------------------------------ 对外入口


def load_diffusion_config(session: Session) -> DiffusionConfig:
    """读扩散配置；**缺失或非法一律回落默认值**，并记 warning。

    **绝不抛异常**：这是「让分析不失败」的落点（AC-348）。
    读到的值逐项独立判定——一项坏的不影响其它项。

    `session` 必须由调用方传入（复用调用方事务）；
    不传 session 会另开一条连接，在事务里容易踩到锁等待。
    """
    fallback_keys: list[str] = []

    ok, edge_types = _read_parsed(session, KEY_EDGE_TYPES, _as_str_tuple)
    if not ok:
        edge_types = DEFAULT_EDGE_TYPES
        fallback_keys.append(KEY_EDGE_TYPES)

    ok, max_hops = _read_parsed(session, KEY_MAX_HOPS, _as_int)
    if not ok:
        max_hops = DEFAULT_MAX_HOPS
        fallback_keys.append(KEY_MAX_HOPS)
    elif not (MIN_HOPS_LIMIT <= max_hops <= MAX_HOPS_LIMIT):
        # 越界：钳制到边界（不报错），但要记下来——它说明配置写错了
        max_hops = min(max(max_hops, MIN_HOPS_LIMIT), MAX_HOPS_LIMIT)
        fallback_keys.append(KEY_MAX_HOPS)

    ok, cycle_policy = _read_parsed(session, KEY_CYCLE_POLICY, _as_cycle_policy)
    if not ok:
        cycle_policy = DEFAULT_CYCLE_POLICY
        fallback_keys.append(KEY_CYCLE_POLICY)

    ok, threshold = _read_parsed(session, KEY_MIN_PATH_CONFIDENCE, _as_threshold)
    if not ok:
        threshold = DEFAULT_MIN_PATH_CONFIDENCE
        fallback_keys.append(KEY_MIN_PATH_CONFIDENCE)

    ok, include_history = _read_parsed(session, KEY_INCLUDE_HISTORY, _as_bool)
    if not ok:
        include_history = DEFAULT_INCLUDE_HISTORY
        fallback_keys.append(KEY_INCLUDE_HISTORY)

    if fallback_keys:
        logger.warning(
            "扩散配置兜底：%s 缺失或取值非法，已回落默认值（分析不中断）",
            "、".join(fallback_keys),
        )

    return DiffusionConfig(
        edge_types=tuple(edge_types),
        max_hops=int(max_hops),
        cycle_policy=str(cycle_policy),
        min_path_confidence=threshold,
        include_history=bool(include_history),
    )


def load_auto_affected(session: Session) -> bool:
    """读「渠道 C 自动打 `affected`」开关（14 期 T221-3 · D7）。

    **默认 `True`**：D7 拍板「受影响实体自动获得 `affected` 标签，
    不再需要人工勾选才能生效」。关掉（`False`）就退回 13 期的
    「人工勾选后回写」旧行为。

    **缺失或取值非法一律回落默认 `True`**（与 `load_diffusion_config` 同一约定）：
    这是「让产出不失败」的落点——配置写坏了不该让用户的产出跑不起来。

    **为什么单独一个函数而不是塞进 `DiffusionConfig`**：
    `DiffusionConfig` 是**图遍历**的参数（边类型 / 跳数 / 断环 / 阈值），
    而 `auto_affected` 是**产出阶段**的开关（要不要自动写标签）——
    两者的生效时机与作用域都不同，混在一个 dataclass 里会让
    「第二遍固定 1 跳、不读全局配置」这类约定更难说清。

    `session` 必须由调用方传入（复用调用方事务）。
    """
    ok, value = _read_parsed(session, KEY_AUTO_AFFECTED, _as_bool)
    if not ok:
        logger.warning(
            "自动打受影响标签开关缺失或取值非法，已回落默认值 %s（产出不中断）",
            DEFAULT_AUTO_AFFECTED,
        )
        return DEFAULT_AUTO_AFFECTED
    return bool(value)


__all__ = [
    "CYCLE_POLICIES",
    "DEFAULT_AUTO_AFFECTED",
    "DEFAULT_CYCLE_POLICY",
    "DEFAULT_EDGE_TYPES",
    "DEFAULT_INCLUDE_HISTORY",
    "DEFAULT_MAX_HOPS",
    "DEFAULT_MIN_PATH_CONFIDENCE",
    "KEY_AUTO_AFFECTED",
    "KEY_CYCLE_POLICY",
    "KEY_EDGE_TYPES",
    "KEY_INCLUDE_HISTORY",
    "KEY_MAX_HOPS",
    "KEY_MIN_PATH_CONFIDENCE",
    "MAX_HOPS_LIMIT",
    "MIN_HOPS_LIMIT",
    "DiffusionConfig",
    "load_auto_affected",
    "load_diffusion_config",
]
