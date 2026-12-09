"""1 跳上下文组装（14 期 T223 · AC-356 / AC-357 / AC-358）。

**这个模块回答一个问题**：分析章节 S 时，除了 S 的正文，还要给模型看哪些
「它引用 / 依赖的章节」？

**R 集合的精确定义**（上游 §5.4.1，**结构化计算，不交给 AI**）：

    R = { to_chapter | 存在一条边 (S → to_chapter)，边满足：
          link_type ∈ 扩散配置.edge_types
          AND to_chapter_id IS NOT NULL
          AND 边来自「目标版本图快照」 }

方向固定：**S → R**（S 是边的源，R 是被 S 引用的那一方）。

**四条硬边界**（写在这里，防止后人「优化」掉）：

1. **严格 1 跳**：只读 `adjacency[S]` 这一层，代码里**没有**递归 / 多层展开。
   更深的链路影响由 `graph_walk` **确定性**算出来（受影响实体清单），
   不需要 AI 参与——带得越多，AI 越迷茫，token 还原地爆炸。
2. **`mentions_entity` 边不产生上下文**：它的目标是**实体**不是章节，
   没有正文可摘。**显式排除**而不靠配置——运营若把 `mentions_entity`
   配进 `edge_types`，这里必须仍不生效。
3. **自环剔除**：`S ∈ R` → 剔除。
4. **去重**：同一目标章节的多条边（`references` + `depends_on` 并存）→
   取**最高置信度**的那条作排序键（R 是章节集合，不是边的集合）。

**边源是「目标版本图快照」而不是活表**（T221 已把快照绑在分析记录上）：
分析只读快照，改图不影响已发出的分析（红线 6）。

**摘录取法（T1 档：首尾关键段落，段优先、字符兜底）**

| 情形 | 取法 |
|---|---|
| 全文 ≤ `per_chapter_chars` | 直接返回全文（不重复拼接） |
| 有空行分段 | 首段取**头**、末段取**尾**，中间用 `……` 隔开 |
| 没有空行（只有一段） | 纯字符截断：头 + 尾 |
| 单段本身超长 | 字符级截断 |

**末段取尾部而不是头部**：结尾通常是约束与结论，信息密度最高；
首段通常是引言（说明依赖什么）。这是本期的选择，上游没写死。

**与上游的两处差异**（记下来，免得后人以为写错了）：

- 上游 §5.4.2 的上下文块里每章写 `[摘录：首 500 字 … 尾 500 字]`——
  那是**占位说明**，不是要渲染的字面量。本实现直接写摘录正文。
- 上游说「上下文总预算 = 可用预算 × `budget_ratio`」，同时又说
  「正文 > 上下文」。两条合起来是：**上下文预算 = min(总预算 × 比例,
  正文与前缀之外剩余的额度)**——正文必须完整，剩多少给上下文。

**默认关闭**（`incremental.context.enabled` 默认 `false`）：
上下文是「辅助信息」，不是判定依据。开着会让模型多看到别的章节的内容，
串味风险上升（本期还没有串味校验，那是 T224）——所以先按项目灰度再全量。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.graph_snapshot import load_snapshot_edges
from app.common.settings import get_setting
from app.incremental.context import BLOCK_SEPARATOR, CONTEXT_HEADER
from app.incremental.diffusion_config import load_diffusion_config
from app.incremental.graph_walk import WalkEdge, build_adjacency
from app.models.baseline import BaselineFeaturePoint, BaselineFunction
from app.models.document import DocumentChapter

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 配置项

KEY_ENABLED = "incremental.context.enabled"
KEY_BUDGET_RATIO = "incremental.context.budget_ratio"
KEY_PER_CHAPTER_CHARS = "incremental.context.per_chapter_chars"
KEY_MAX_CHAPTERS = "incremental.context.max_chapters"

# **默认关闭**（红线 21）：上下文默认不生效，AC-356~360 的用例要显式开启。
DEFAULT_ENABLED = False
DEFAULT_BUDGET_RATIO = 0.25
DEFAULT_PER_CHAPTER_CHARS = 1000
DEFAULT_MAX_CHAPTERS = 5

# 上下文块的段标题与分隔符在 `app/incremental/context.py` 定义
# （拼装与算预算必须用**同一份**，否则算出来的长度会与实际拼出来的对不上）。

# 首尾之间的省略标记（也算进 `per_chapter_chars` 的预算里）。
EXCERPT_SEPARATOR = "\n……\n"

# 实体型边：目标是**实体**不是章节，没有正文可摘。
ENTITY_LINK_TYPE = "mentions_entity"

# 全角 ASCII 标点 → 半角。**只统一有 ASCII 对应物的那些**：
# 中文特有的 `。` `《》` `「」` 不动——它们不是「全半角」问题，
# 换成 ASCII 反而会改变中文正文的语义。
# 与 `chapter_diff.py` 的同名映射**同一份口径**（测试锁定两者行为一致）。
_FULLWIDTH_PUNCTUATION = str.maketrans(
    {
        "！": "!",
        "％": "%",
        "（": "(",
        "）": ")",
        "＊": "*",
        "＋": "+",
        "，": ",",
        "－": "-",
        "．": ".",
        "／": "/",
        "：": ":",
        "；": ";",
        "＜": "<",
        "＝": "=",
        "＞": ">",
        "？": "?",
        "［": "[",
        "］": "]",
        "｛": "{",
        "｝": "}",
        "｜": "|",
        "～": "~",
        "　": " ",
    }
)


# ---------------------------------------------------------------- 数据结构


@dataclass(frozen=True)
class ContextConfig:
    """上下文参数（**只读**，用 `dataclasses.replace` 派生变体）。

    | 字段 | 含义 |
    |---|---|
    | `enabled` | 总开关（默认 **False**） |
    | `budget_ratio` | 上下文占总预算的比例（默认 0.25） |
    | `per_chapter_chars` | 单章摘录上限（默认 1000） |
    | `max_chapters` | R 集合的章节数上限（默认 5） |
    """

    enabled: bool = DEFAULT_ENABLED
    budget_ratio: float = DEFAULT_BUDGET_RATIO
    per_chapter_chars: int = DEFAULT_PER_CHAPTER_CHARS
    max_chapters: int = DEFAULT_MAX_CHAPTERS


@dataclass(frozen=True)
class ContextChapter:
    """R 里的一个章节（**已摘录**）。"""

    chapter_id: int
    title: str
    excerpt: str


@dataclass(frozen=True)
class ContextResult:
    """一次上下文组装的结果。

    | 字段 | 含义 |
    |---|---|
    | `items` | 实际装入的上下文章节（**整章进、整章出**，不做半章裁剪） |
    | `count_truncated` | R 的章节数超 `max_chapters` → 截数量 |
    | `budget_truncated` | 装入的上下文超预算 → 截预算 |
    | `dropped` | R 非空但**一个都没装上**（预算为 0）→ 上下文完全没进去 |
    | `missing` | R 里指向的章节在目标版本查不到（被删 / 不在） |
    | `block` | 渲染好的上下文块（`items` 为空时是空串） |

    **`count_truncated` 与 `budget_truncated` 可同时为真**（AC-358）：
    先按数量取前 N，再按预算逐个装入——两道闸门各管各的。

    **`dropped` 与 `budget_truncated` 是两个层级**（AC-360）：

    | | `budget_truncated` | `dropped` |
    |---|---|---|
    | 含义 | 装了一部分 | **一个都没装上** |
    | 触发 | 预算只够装前 k 章 | R 非空但预算 = 0 |

    「上下文完全没进去」比「装不全」是更严重的降级——
    模型对跨章依赖一无所知，所以单独一个标记。
    """

    items: tuple[ContextChapter, ...] = ()
    count_truncated: bool = False
    budget_truncated: bool = False
    dropped: bool = False
    missing: int = 0
    block: str = ""


@dataclass(frozen=True)
class EntityTrace:
    """一个基线实体的溯源信息。

    | 字段 | 含义 |
    |---|---|
    | `source_chapter_id` | 溯源章节（`None` = 手工建的实体，没有归属） |
    | `name` | 实体名 |

    **`source_chapter_id` 是串味判定的核心依据**：它回答
    「这个实体**属于**哪一章」。基线实体的溯源章节取「第一次出现它的章节」
    （`app/baselines/derive.py`），所以 S 与 B 都提到的实体，溯源章节是 **S**。
    """

    source_chapter_id: int | None
    name: str


@dataclass(frozen=True)
class _Candidate:
    """R 的一个候选（还没摘录）。"""

    chapter_id: int
    title: str
    seq: int
    confidence: Decimal


# ---------------------------------------------------------------- 配置读取

_MISSING = object()


def _read_raw(session: Session, key: str) -> Any:
    """读配置原始值；键不存在返回 `_MISSING`。

    `get_setting` 缺键抛 `KeyError`——那不是错误，是「没配」。
    """
    try:
        return get_setting(key, session)
    except KeyError:
        return _MISSING


def _as_bool(value: Any) -> bool | None:
    """布尔。接受原生 `bool` 或 JSON 布尔字符串（`"true"` / `"false"`）。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return None
        if isinstance(decoded, bool):
            return decoded
    return None


def _as_number(value: Any) -> Decimal | None:
    """数字。接受原生数字或 JSON 数字字符串。

    **`bool` 不当数字**（`True` 会被当成 1，静默改变预算比例）。
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except (TypeError, ValueError):
            return None
        if isinstance(decoded, bool) or not isinstance(decoded, (int, float)):
            return None
        return Decimal(str(decoded))
    return None


def load_context_config(session: Session) -> ContextConfig:
    """读上下文配置；**缺失或非法一律回落默认值**，并记 warning。

    **绝不抛异常**（与 `diffusion_config.py` 同一约定）：配置写坏了不该让
    整次分析跑不起来——上下文只是辅助信息，缺了只是判定略差。

    `session` 必须由调用方传入（复用调用方事务，不另开连接）。
    """
    fallback: list[str] = []

    raw_enabled = _read_raw(session, KEY_ENABLED)
    enabled = DEFAULT_ENABLED
    if raw_enabled is not _MISSING:
        parsed = _as_bool(raw_enabled)
        if parsed is None:
            fallback.append(KEY_ENABLED)
        else:
            enabled = parsed

    raw_ratio = _read_raw(session, KEY_BUDGET_RATIO)
    ratio = DEFAULT_BUDGET_RATIO
    if raw_ratio is not _MISSING:
        number = _as_number(raw_ratio)
        # 比例必须落在 (0, 1]：>1 会让上下文挤掉正文（正文优先是硬优先级）。
        if number is None or number <= 0 or number > 1:
            fallback.append(KEY_BUDGET_RATIO)
        else:
            ratio = float(number)

    per_chapter_chars = _read_int(
        session,
        KEY_PER_CHAPTER_CHARS,
        DEFAULT_PER_CHAPTER_CHARS,
        minimum=1,
        fallback=fallback,
    )
    max_chapters = _read_int(
        session,
        KEY_MAX_CHAPTERS,
        DEFAULT_MAX_CHAPTERS,
        minimum=0,
        fallback=fallback,
    )

    if fallback:
        logger.warning(
            "上下文配置兜底：%s 缺失或取值非法，已回落默认值（分析不中断）",
            "、".join(fallback),
        )

    return ContextConfig(
        enabled=enabled,
        budget_ratio=ratio,
        per_chapter_chars=per_chapter_chars,
        max_chapters=max_chapters,
    )


def _read_int(
    session: Session,
    key: str,
    default: int,
    *,
    minimum: int,
    fallback: list[str],
) -> int:
    """整型配置。缺失 / 非法 / 越界 → 回落默认值并记账。"""
    raw = _read_raw(session, key)
    if raw is _MISSING:
        return default
    number = _as_number(raw)
    if number is None or number != number.to_integral_value() or number < minimum:
        fallback.append(key)
        return default
    return int(number)


# ---------------------------------------------------------------- 图加载


def load_adjacency(
    session: Session, *, snapshot_id: int | None
) -> dict[int, list[WalkEdge]]:
    """读目标版本的图快照 → 邻接表。

    **`snapshot_id` 为空 → 空邻接表**（没有上下文，不报错）：
    快照缺失是 T221 已有的降级场景（`graph_snapshot_missing=true`），
    这里不该再抛一次。

    **边过滤口径复用 `graph_walk.build_adjacency`**（唯一出处）：
    边类型白名单、`to_chapter_id IS NOT NULL`、`confidence` 的 `NULL` 归一
    都在那里——上下文与扩散用同一套口径，两边各写一份必然漂移。
    """
    if snapshot_id is None:
        return {}
    edges = load_snapshot_edges(session, snapshot_id)
    return build_adjacency(edges, load_diffusion_config(session))


def load_entity_traces(
    session: Session, *, project_id: int
) -> dict[tuple[str, int], EntityTrace]:
    """项目里全部 active 基线实体的溯源信息：`(target_type, target_id) → EntityTrace`。

    **结构化查询，不靠字符串匹配**：基线实体有 `source_chapter_id`（溯源章节），
    查它就能确定实体**属于**哪一章——这是**确定的事实**，
    不需要猜「这段文字是不是实体名」。

    **为什么不按「正文里出现过」收集**（上游 §5.4.6 的校验层 B 的字面做法）：
    那会把上下文摘录里出现的**任意**基线实体名都收进来，模型只要判了
    同名的另一个目标就可能被误杀。溯源章节是确定的归属，零误伤。

    **只收 active 的**：归档实体不参与判定（与 `baseline_index` 同口径）。

    **整次分析查一次**，不在每章循环里查——按章过滤在 Python 侧做
    （`trace.source_chapter_id ∈ R`），避免 N+1。
    """
    traces: dict[tuple[str, int], EntityTrace] = {}

    functions = session.execute(
        select(
            BaselineFunction.id,
            BaselineFunction.name,
            BaselineFunction.source_chapter_id,
        ).where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
        )
    ).all()
    for function_id, name, source_chapter_id in functions:
        traces[("function", function_id)] = EntityTrace(
            source_chapter_id=source_chapter_id,
            name=name,
        )

    points = session.execute(
        select(
            BaselineFeaturePoint.id,
            BaselineFeaturePoint.name,
            BaselineFeaturePoint.source_chapter_id,
        ).where(
            BaselineFeaturePoint.project_id == project_id,
            BaselineFeaturePoint.status == "active",
        )
    ).all()
    for point_id, name, source_chapter_id in points:
        traces[("feature_point", point_id)] = EntityTrace(
            source_chapter_id=source_chapter_id,
            name=name,
        )

    return traces


# ---------------------------------------------------------------- 摘录


def excerpt_text(content: str, *, limit: int) -> str:
    """首尾摘录。**结果长度 ≤ `limit`**（AC-358）。

    取法（上游 §5.4.3 的 T1 档：首尾关键段落）：

    1. 全文 ≤ `limit` → 直接返回全文（**不重复拼接**）；
    2. 能按空行分段 → **首段取头**、**末段取尾**，中间用 `……` 隔开；
    3. 只有一段（正文里没有空行）→ 纯字符截断（头 + 尾）。

    **段超长就字符级截断**：首段取**头**（开头说明「本章要做什么」），
    末段取**尾**（结尾通常是约束与结论，信息密度最高）。

    **省略标记也算进预算**：`limit` 是「模型看到的字符数」的上限，
    不是「摘录内容的字符数」——标记多算 1 个字符，模型就多看 1 个字符。
    """
    if limit <= 0:
        return ""
    text = content or ""
    if len(text) <= limit:
        return text
    if limit <= len(EXCERPT_SEPARATOR):
        return text[:limit]

    usable = limit - len(EXCERPT_SEPARATOR)
    front_budget = usable // 2
    back_budget = usable - front_budget

    segments = [part.strip() for part in text.split("\n\n")]
    segments = [part for part in segments if part]

    if len(segments) <= 1:
        # 没有可用的段落边界 → 纯字符截断
        head = text[:front_budget]
        tail = text[-back_budget:] if back_budget > 0 else ""
        if not head or not tail:
            return head or tail
        return head + EXCERPT_SEPARATOR + tail

    # 首段与末段**永不重叠**：只有一段时走上面的纯字符截断分支。
    front = segments[0][:front_budget]
    back = segments[-1][-back_budget:] if back_budget > 0 else ""
    if not front:
        return back
    if not back:
        return front
    return front + EXCERPT_SEPARATOR + back


# ---------------------------------------------------------------- R 集合


def _candidates(
    adjacency: Mapping[int, Sequence[WalkEdge]],
    chapter: DocumentChapter,
    chapters_by_id: Mapping[int, DocumentChapter],
) -> tuple[list[_Candidate], int]:
    """R 的候选章节（已去重、已排序）+ 查不到的章节数。

    **只读 `adjacency[chapter.id]` 这一层**——这是「严格 1 跳」的实现落点。
    """
    edges = adjacency.get(chapter.id) or ()
    best: dict[int, Decimal] = {}
    missing = 0
    for edge in edges:
        # 实体型边不产生上下文（显式排除，不依赖配置）
        if edge.link_type == ENTITY_LINK_TYPE:
            continue
        target = edge.to_chapter_id
        if target is None:
            continue
        # 自环剔除
        if target == chapter.id:
            continue
        target_chapter = chapters_by_id.get(target)
        if target_chapter is None:
            # R 里指向的章节在目标版本查不到（被删 / 不在这一版）→ 跳过并计数
            missing += 1
            continue
        confidence = (
            edge.confidence if edge.confidence is not None else Decimal("1.0")
        )
        current = best.get(target)
        if current is None or confidence > current:
            best[target] = confidence

    candidates = [
        _Candidate(
            chapter_id=chapter_id,
            title=chapters_by_id[chapter_id].title,
            seq=chapters_by_id[chapter_id].seq,
            confidence=confidence,
        )
        for chapter_id, confidence in best.items()
    ]
    # 排序键 `(-confidence, seq)`：置信度降序，置信度相同按章节顺序升序。
    # **必须确定性**——同一张图每次给出的上下文顺序必须一致，
    # 否则 Prompt 不可复现，问题无法复现。
    candidates.sort(key=lambda item: (-item.confidence, item.seq))
    return candidates, missing


# ---------------------------------------------------------------- 组装


def context_budget(
    *,
    max_chars: int,
    prefix_len: int,
    body_len: int,
    config: ContextConfig,
) -> int:
    """上下文块的字符预算（**正文优先**，AC-360）。

    ```
    可用额度 = max_chars − 前缀长度 − 正文长度 − 正文与上下文块之间的分隔
    上下文预算 = min(总预算 × budget_ratio, 可用额度)
    ```

    **正文必须完整**：额度算出来 ≤ 0 时就**一个上下文都不装**——
    正文被挤掉比没有上下文糟得多（模型拿不到完整需求描述，误判率上升）。

    返回 0 时调用方**不要拼上下文块**（也不要把上下文约束段拼进前缀）。

    **`prefix_len` 必须含上下文约束段的长度**：约束段与上下文块是**联动**的
    （有上下文块才有约束段），但预算计算在拼装之前——
    所以调用方要传「**含约束段**」的前缀长度（宁可算少一点，
    也不能算多——算多了会超 `incremental_max_input_chars`）。
    """
    available = max_chars - prefix_len - body_len - len(BLOCK_SEPARATOR)
    if available <= 0:
        return 0
    return min(int(max_chars * config.budget_ratio), available)


def _item_block(item: ContextChapter) -> str:
    """一个上下文章节的渲染结果。"""
    if item.excerpt:
        return f"### {item.title}\n{item.excerpt}"
    return f"### {item.title}"


def render_context_block(items: Sequence[ContextChapter]) -> str:
    """把上下文章节渲染成给模型看的块。

    **段标题写死「该内容来自其他章节，仅作参考，不属于本章节」**——
    模型必须能把「参考」与「本章节」分开（上游 §5.4.2 约束 3）。
    """
    if not items:
        return ""
    parts = [CONTEXT_HEADER]
    parts.extend(_item_block(item) for item in items)
    return "\n\n".join(parts)


def collect_context(
    adjacency: Mapping[int, Sequence[WalkEdge]],
    chapter: DocumentChapter,
    chapters_by_id: Mapping[int, DocumentChapter],
    config: ContextConfig,
    *,
    budget: int,
) -> ContextResult:
    """算出章节 S 的上下文（R 集合 → 摘录 → 装预算）。

    **纯函数**：不碰 session、不读数据库、不写任何东西。

    **装入顺序**（上游 §5.4.5 固定）：先按 `max_chapters` 截**数量**，
    再按 `budget` 逐个装入——装到装不下为止。两道闸门各记各的截断。

    **整章进、整章出**：装不下就整章丢弃，不做半章裁剪。
    半个摘录读起来像「章节被截断了」，反而让模型困惑。

    **预算判定用「渲染后的实际长度」**：把候选装进去之后算一次
    `len(render_context_block(...))`——**不手工累加**。
    手工累加与实际渲染差一个分隔符就会超预算，而超预算的后果是
    请求被服务端截断（模型看到半个 prompt），这类问题极难排查。
    """
    if not config.enabled:
        return ContextResult()

    candidates, missing = _candidates(adjacency, chapter, chapters_by_id)

    count_truncated = len(candidates) > config.max_chapters
    candidates = candidates[: config.max_chapters]

    items: list[ContextChapter] = []
    budget_truncated = False
    for candidate in candidates:
        target = chapters_by_id[candidate.chapter_id]
        excerpt = excerpt_text(target.content or "", limit=config.per_chapter_chars)
        item = ContextChapter(
            chapter_id=candidate.chapter_id,
            title=candidate.title,
            excerpt=excerpt,
        )
        if len(render_context_block([*items, item])) > budget:
            budget_truncated = True
            break
        items.append(item)

    # 「上下文完全没进去」：R 非空，但预算为 0（正文已占满额度）。
    # **与 `budget_truncated` 分开**：后者是「装不全」，这个是「一点没装」。
    dropped = bool(candidates) and not items

    return ContextResult(
        items=tuple(items),
        count_truncated=count_truncated,
        budget_truncated=budget_truncated,
        dropped=dropped,
        missing=missing,
        block=render_context_block(items),
    )


# ---------------------------------------------------------------- 串味校验


def normalize_name(text: str) -> str:
    """实体名归一（串味判定用）。

    **复用 `chapter_diff.normalize` 的口径**（折叠空白 + 全半角标点统一）：
    模型输出的名字与库里的名字常有全半角 / 空格差异，不归一会漏判。

    **不复用 `chapter_diff` 的实现而是重写一份**——跨模块 import 私有函数
    是耦合；这里只借它的**口径**，测试锁定两者对同一字符串的结果一致。
    """
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.translate(_FULLWIDTH_PUNCTUATION)).strip()


def detect_leak(
    *,
    target_type: str,
    target_id: int,
    s_content: str,
    s_baseline_names: frozenset[str],
    entity_traces: Mapping[tuple[str, int], EntityTrace],
    ctx_chapter_ids: frozenset[int],
) -> bool:
    """这条结论是不是「串味」（把上下文章节的变更安到了本章头上）。

    **串味的真实形态**（与上游 §5.4.6 的描述不同，记下来免得后人以为写错了）：

    上游假设模型会输出 `target_name`，于是校验「名字命中上下文标题 / 上下文实体名」。
    但我们的第一遍模型**只能输出 `target_id`**（名字由服务端按 id 现查），
    所以「章节标题串味」在我们链路里**不存在**——模型没有渠道输出名字，
    它只能输出 id，而 id 要么在基线索引里（合法目标），要么不在（已被越界丢弃）。

    **我们真正要防的是「id 合法，但归属章节错了」**：

        R 里的章节 B 提到基线实体「文件传输列表」
          → 模型判了那个 id → id 在基线索引里 → 过得了越界判定
          → 结论落库，但它其实是「B 的变更」，被安到了 S 上

    **三条同时成立才算串味，缺一不可**：

    | # | 条件 | 理由 |
    |---|---|---|
    | ① | 该实体的溯源章节 ∈ `ctx_chapter_ids` | 它确实来自上下文 |
    | ② | 该实体名**不在 S 正文里** | S 提到了它 → S 对它有话说，不是串味 |
    | ③ | 该实体**不在 S 的基线目标名集合里** | 它是 S 的合法目标 → 不是串味 |

    **② 与 ③ 就是上游的两个豁免**，只是判据落在我们的数据模型上。

    **③ 的集合必须是「S 自己的实体」，不能是全项目的实体**：
    全项目的基线目标名集合包含**每一个**实体——用它做豁免等于
    「所有实体都豁免」，整个校验形同虚设（第一版就是这么写的，
    变异测试前就被端到端用例抓出来了）。
    正确的集合是「溯源章节 == S 的那些实体」。

    **① 与 ③ 在结构上互斥**（S ∉ R）：所以 ③ 是一道**安全网**——
    万一 ① 将来改成字符串匹配（上游的字面做法），③ 仍然拦得住
    「同名但属于 S 的基线目标」这一类误杀。

    **纯函数**：不碰 session、不读数据库。
    """
    trace = entity_traces.get((target_type, target_id))
    if trace is None:
        # 该实体在项目里查不到（归档 / 手工建）→ 不判串味
        return False
    # ① 该实体必须来自上下文章节
    if trace.source_chapter_id not in ctx_chapter_ids:
        return False
    normalized = normalize_name(trace.name)
    if not normalized:
        return False
    # ② 豁免：S 正文里提到过它 → S 对它有话说，不是串味
    if normalized in normalize_name(s_content):
        return False
    # ③ 豁免：它是 S 的合法基线目标（可能只是描述变了）→ 不是串味
    if normalized in s_baseline_names:
        return False
    return True


__all__ = [
    "DEFAULT_BUDGET_RATIO",
    "DEFAULT_ENABLED",
    "DEFAULT_MAX_CHAPTERS",
    "DEFAULT_PER_CHAPTER_CHARS",
    "EXCERPT_SEPARATOR",
    "KEY_BUDGET_RATIO",
    "KEY_ENABLED",
    "KEY_MAX_CHAPTERS",
    "KEY_PER_CHAPTER_CHARS",
    "ContextChapter",
    "ContextConfig",
    "ContextResult",
    "EntityTrace",
    "collect_context",
    "context_budget",
    "detect_leak",
    "excerpt_text",
    "load_adjacency",
    "load_context_config",
    "load_entity_traces",
    "normalize_name",
    "render_context_block",
]
