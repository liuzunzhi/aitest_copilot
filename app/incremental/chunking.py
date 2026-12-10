"""超长章节切分 + 块级合并去重（14 期 T225 · AC-361）。

**这个模块回答两个问题**：

1. 正文装不下时，**怎么切**（按语义边界，不按固定 token 窗口）；
2. 切完以后，**怎么合**（块级结论 → 章节级结论）。

**改造前的行为**：正文超预算时**静默截断尾巴**——模型只看到半个需求，
判定直接失真，而统计里什么都看不到。本模块把这件「不可见的截断」
变成「可见的分块 + 统计」。

**四条红线**（写在这里，防止后人「优化」掉）：

1. **切分不丢内容**：所有段落 / 标题 / 表格 / 代码块都完整落在某一块里；
2. **受保护单元不可切断**：表格与代码块**整体**作为一个单元，
   切点只能在单元之间选；overlap 也**不做**它们的字符级截断；
3. **合并的标签优先级不因分块失真**：`changed > affected > unchanged > new`，
   **不按置信度**——块 2 的 0.9 是「我对『没变』很确定」，
   不是「我对『变了』很确定」，跨标签取 max 是把两件事混为一谈；
4. **降级必须留痕**：`truncated_chapters` / `skipped_oversize` /
   `boundary_noise` 三个计数一个都不能少。

**切点优先级**（上游 §5.3）：标题 > 空行 > 句号 > 硬切。

实现上它由三层结构自然保证：

| 层 | 做什么 |
|---|---|
| ① 分段 | 把正文拆成**原子单元**（段落 / 表格 / 代码块）；标题不产生单元 |
| ② 装配 | 按容量把单元装成块；切点只落在**单元之间** |
| ③ overlap | 下一块开头重复上一块的尾巴 |

「标题」优先级最高体现在：装配时**标题一变就断开**（一个块不跨两个标题）；
「空行」次之体现在：段落是原子单元，超长段落才会降级到句号；
「句号」第三；连句号都没有才**硬切**（字符位置，且**一个字都不丢**）。

**表格 / 代码块的保护是结构性的**，不是事后检查：

- 分段阶段把它们整体识别成一个单元 → 装配阶段切点只能在单元之间
  → 单元内部天然不会被切开；
- overlap 阶段对受保护单元**不做字符级截断**（宁可 overlap = 0）。

**单个表格 / 代码块本身就超预算**时（上游 §5.5 边界）按**行降级**：
取首尾若干行 + `[…中间已省略…]`，**按行取不切断某一行**，
块不超预算，该章节计入 `truncated_chapters`。

**边界噪声（`boundary_noise`）**：上游 §5.7.3 说「跨块拼出的半截实体名」
要丢弃并计数。但我们的模型**只能输出 `target_id`**（输出不了实体名，
与 T224 同一个事实），所以「半截实体名」在我们链路里唯一的真实形态是：

    模型判了一个 `new`，依据的引文**跨越了切分点**——
    它只看到了半截文本，另一半是自己补全的。

判据是**结构化**的（不靠字符串猜测）：引文在**原文**里存在，
但在**本块**里不存在（说明它是跨块拼出来的）→ 边界噪声。

**overlap 天然修正了误伤**：短句跨切分点时，后一块的可见区间
**完整包含**它 → 不是噪声。只有「模型看到半截就补全」的长证据才被拦。

**纯函数**：不碰 session、不读数据库、不调模型。切分与合并都能独立测。
配置读取是唯一的例外（`load_split_config`，读 `system_settings`）。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from app.common.settings import get_setting

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 配置项

KEY_BLOCK_BUDGET_RATIO = "incremental.split.block_budget_ratio"
KEY_OVERLAP_RATIO = "incremental.split.overlap_ratio"
KEY_MAX_BLOCKS = "incremental.split.max_blocks_per_chapter"

# 默认值 = 上游 §5.8 的口径。
DEFAULT_BLOCK_BUDGET_RATIO = 0.8
DEFAULT_OVERLAP_RATIO = 0.1
DEFAULT_MAX_BLOCKS = 20

# 降级表格 / 代码块时插入的省略标记。
DEGRADE_MARKER = "[…中间已省略…]"

# 标题行（`#` ~ `######`）。
_HEADING_RE = re.compile(r"^#{1,6}(\s|$)")

# 句末标点（切分优先级里的第三档）。
_SENTENCE_MARKS = "。！？；"

# 受保护单元：表格 / 代码块——**不切断**。
PROTECTED_KINDS = ("table", "code")

# 切点优先级（数字越大优先级越高）。
BOUNDARY_PRIORITY = {
    "heading": 3,
    "paragraph": 2,
    "sentence": 1,
    "hard": 0,
}

# 合并时的标签优先级（上游 §5.7.2）。
LABEL_PRIORITY = ("changed", "affected", "unchanged", "new")

_MISSING = object()


# ---------------------------------------------------------------- 数据结构


@dataclass(frozen=True)
class SplitConfig:
    """切分参数（**只读**，用 `dataclasses.replace` 派生变体）。

    | 字段 | 含义 |
    |---|---|
    | `block_budget_ratio` | 单块占可用预算的比例（默认 0.8） |
    | `overlap_ratio` | 块间重叠占块预算的比例（默认 0.1） |
    | `max_blocks` | 单章最多切多少块（默认 20，超出记 `skipped_oversize`） |
    """

    block_budget_ratio: float = DEFAULT_BLOCK_BUDGET_RATIO
    overlap_ratio: float = DEFAULT_OVERLAP_RATIO
    max_blocks: int = DEFAULT_MAX_BLOCKS


@dataclass(frozen=True)
class Chunk:
    """一个正文块。

    | 字段 | 含义 |
    |---|---|
    | `index` | 块序号（**从 1 开始**） |
    | `body` | 模型看到��正文（可能含重复的标题行） |
    | `heading` | 本块所属的标题（章节内的小节标题） |
    | `own_start` / `own_end` | 本块**新增**覆盖的原文字符区间 |
    | `visible_start` / `visible_end` | 本块**模型能看到**的字符区间（含 overlap） |
    | `truncated` | 本块内容被降级 / 截断过 |

    **`own` 与 `visible` 的差别就是 overlap**：
    `visible_start ≤ own_start`，多出来的那段是从上一块复制来的。
    """

    index: int
    body: str
    heading: str
    own_start: int
    own_end: int
    visible_start: int
    visible_end: int
    truncated: bool = False


@dataclass(frozen=True)
class SplitResult:
    """一次切分的结果。

    | 字段 | 含义 |
    |---|---|
    | `chunks` | 实际送去 AI 的块（已按 `max_blocks` 截断） |
    | `dropped_blocks` | 因超块数上限被丢弃的块数（→ `skipped_oversize`） |
    | `truncated` | 本章有内容被截断 / 丢弃 / 降级（→ `truncated_chapters`） |
    """

    chunks: tuple[Chunk, ...] = ()
    dropped_blocks: int = 0
    truncated: bool = False


@dataclass(frozen=True)
class ChunkItem:
    """一条块级结论（合并前的中间形态）。"""

    target_type: str
    target_id: int
    label_type: str
    confidence: Decimal | None = None
    rationale: str | None = None
    chunk_index: int = 0


@dataclass(frozen=True)
class _Unit:
    """分段阶段产出的**原子单元**。

    切点只能在单元之间选 → 单元内部天然不会被切断。
    """

    kind: str
    start: int
    end: int
    heading: str
    boundary: str = "paragraph"
    degraded: str | None = None


# ---------------------------------------------------------------- 配置读取


def _as_number(value: Any) -> Decimal | None:
    """数字。`bool` 不当数字（`True` 会被当成 1，静默改变预算比例）。"""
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


def load_split_config(session: Session) -> SplitConfig:
    """读切分配置；**缺失或非法一律回落默认值**，并记 warning。

    **绝不抛异常**（与 `diffusion_config.py` / `context_builder.py` 同一约定）：
    配置写坏了不该让整次分析跑不起来——切分只是降级手段，
    缺了只是判定略差。

    `session` 必须由调用方传入（复用调用方事务，不另开连接）。
    """
    fallback: list[str] = []

    ratio = DEFAULT_BLOCK_BUDGET_RATIO
    try:
        raw = get_setting(KEY_BLOCK_BUDGET_RATIO, session)
    except KeyError:
        raw = _MISSING
    if raw is not _MISSING:
        number = _as_number(raw)
        # 比例必须落在 (0, 1]：>1 会让单块撑爆预算。
        if number is None or number <= 0 or number > 1:
            fallback.append(KEY_BLOCK_BUDGET_RATIO)
        else:
            ratio = float(number)

    overlap = DEFAULT_OVERLAP_RATIO
    try:
        raw = get_setting(KEY_OVERLAP_RATIO, session)
    except KeyError:
        raw = _MISSING
    if raw is not _MISSING:
        number = _as_number(raw)
        # 重叠比例落在 [0, 1]：0 = 不重叠，1 = 整块重复（后者没有意义）。
        if number is None or number < 0 or number > 1:
            fallback.append(KEY_OVERLAP_RATIO)
        else:
            overlap = float(number)

    max_blocks = DEFAULT_MAX_BLOCKS
    try:
        raw = get_setting(KEY_MAX_BLOCKS, session)
    except KeyError:
        raw = _MISSING
    if raw is not _MISSING:
        number = _as_number(raw)
        if number is None or number != number.to_integral_value() or number < 1:
            fallback.append(KEY_MAX_BLOCKS)
        else:
            max_blocks = int(number)

    if fallback:
        logger.warning(
            "切分配置兜底：%s 缺失或取值非法，已回落默认值（分析不中断）",
            "、".join(fallback),
        )

    return SplitConfig(
        block_budget_ratio=ratio,
        overlap_ratio=overlap,
        max_blocks=max_blocks,
    )


# ---------------------------------------------------------------- 分段


def _lines_with_offsets(content: str) -> list[tuple[int, str]]:
    """`(起始偏移, 行文本)` 列表。

    偏移是**行首**的位置；行的结束偏移 = `offset + len(line)`。
    """
    result: list[tuple[int, str]] = []
    offset = 0
    for line in content.split("\n"):
        result.append((offset, line))
        offset += len(line) + 1
    return result


def _is_heading(line: str) -> bool:
    """是不是 Markdown 标题行。"""
    return bool(_HEADING_RE.match(line.strip()))


def _segment(content: str) -> list[_Unit]:
    """把正文拆成原子单元。

    **扫描顺序固定**：代码围栏 → 表格 → 标题 → 段落。
    围栏与表格**整段跳过**（游标落在单元末尾），
    所以它们的内部**永远不会被当成切点**。
    """
    lines = _lines_with_offsets(content)
    total = len(lines)
    units: list[_Unit] = []
    heading = ""
    index = 0

    while index < total:
        offset, line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue

        if _is_heading(line):
            # 标题**不产生单元**——它作为「所属标题」记下来，
            # 渲染时重复出现在每一块的开头（块 3 也得知道自己讲的是谁）。
            heading = stripped
            index += 1
            continue

        if stripped.startswith("```"):
            start = offset
            cursor = index + 1
            while cursor < total and not lines[cursor][1].strip().startswith("```"):
                cursor += 1
            if cursor < total:
                cursor += 1  # 含收尾的 ```
            end = lines[cursor - 1][0] + len(lines[cursor - 1][1])
            units.append(_Unit(kind="code", start=start, end=end, heading=heading))
            index = cursor
            continue

        if stripped.startswith("|"):
            start = offset
            cursor = index
            while cursor < total and lines[cursor][1].strip().startswith("|"):
                cursor += 1
            end = lines[cursor - 1][0] + len(lines[cursor - 1][1])
            units.append(_Unit(kind="table", start=start, end=end, heading=heading))
            index = cursor
            continue

        # 普通段落：吃到空行 / 标题 / 围栏 / 表格行为止。
        start = offset
        cursor = index
        while cursor < total:
            text = lines[cursor][1].strip()
            if not text:
                break
            if _is_heading(lines[cursor][1]):
                break
            if text.startswith("```") or text.startswith("|"):
                break
            cursor += 1
        end = lines[cursor - 1][0] + len(lines[cursor - 1][1])
        units.append(_Unit(kind="paragraph", start=start, end=end, heading=heading))
        index = cursor

    # 边界类型：**标题变化处是「标题」边界**（优先级最高），
    # 其余是「空行」边界。
    fixed: list[_Unit] = []
    previous_heading: str | None = None
    for unit in units:
        boundary = (
            "heading"
            if previous_heading is None or unit.heading != previous_heading
            else "paragraph"
        )
        fixed.append(_replace(unit, boundary=boundary))
        previous_heading = unit.heading
    return fixed


def _replace(unit: _Unit, **changes: Any) -> _Unit:
    """dataclasses.replace 的本地版本（避免多一个 import）。"""
    from dataclasses import replace

    return replace(unit, **changes)


# ---------------------------------------------------------------- 单元拆分


def _split_by_sentence(
    text: str, limit: int, first_boundary: str
) -> list[tuple[str, str]]:
    """把超长段落按句号切；没有句号就**硬切**。

    返回 `[(片段文本, 该片段**之前**的边界类型)]`。

    **硬切不丢内容**：切掉的部分成为下一个片段，
    所有片段拼起来 == 原文本。
    """
    if len(text) <= limit:
        return [(text, first_boundary)]

    pieces: list[tuple[str, str]] = []
    remaining = text
    boundary = first_boundary
    while len(remaining) > limit:
        cut = -1
        upper = min(limit, len(remaining)) - 1
        for position in range(upper, -1, -1):
            if remaining[position] in _SENTENCE_MARKS:
                cut = position + 1
                break
        if cut <= 0:
            # 没有可用边界 → 硬切（优先级最后一档）
            cut = limit
            next_boundary = "hard"
        else:
            next_boundary = "sentence"
        pieces.append((remaining[:cut], boundary))
        boundary = next_boundary
        remaining = remaining[cut:]
    if remaining:
        pieces.append((remaining, boundary))
    return pieces


def _degrade_by_lines(text: str, budget: int) -> str:
    """超预算的表格 / 代码块：**按行**降级为「首尾若干行 + 省略标记」。

    **按行取，绝不切断某一行**——表格行被切成两半，模型看到的是
    一个语法错误的东西，比缺表格更糟。

    首尾各占一半预算；首尾重叠时（表很小但预算极小）裁掉重复部分。
    """
    if budget <= 0:
        return ""
    lines = text.splitlines()
    if not lines:
        return ""

    room = max(0, budget - len(DEGRADE_MARKER) - 2)
    head_room = room // 2
    tail_room = room - head_room

    head: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + 1
        if used + cost > head_room:
            break
        head.append(line)
        used += cost

    tail: list[str] = []
    used = 0
    for line in reversed(lines):
        cost = len(line) + 1
        if used + cost > tail_room:
            break
        tail.insert(0, line)
        used += cost

    # 首尾不能重叠（表很小但预算极小时会撞上）。
    overlap = len(head) + len(tail) - len(lines)
    if overlap > 0:
        tail = tail[overlap:]

    return "\n".join(head) + "\n" + DEGRADE_MARKER + "\n" + "\n".join(tail)


# ---------------------------------------------------------------- 装配


def _own_length(content: str, group: Sequence[_Unit]) -> int:
    """一组单元覆盖的原文长度（含中间的间隔）。"""
    return group[-1].end - group[0].start


def _pack(units: Sequence[_Unit], content: str, target: int) -> list[list[_Unit]]:
    """把单元装成块。

    **切点只能在单元之间**（段落是原子单元），
    所以「空行」这一档优先级由结构保证。

    **标题变化就断开**：一个块不跨两个标题。
    """
    groups: list[list[_Unit]] = []
    current: list[_Unit] = []
    for unit in units:
        if current:
            if unit.heading != current[0].heading:
                groups.append(current)
                current = []
            elif _own_length(content, [*current, unit]) > target:
                groups.append(current)
                current = [unit]
                continue
        current.append(unit)
    if current:
        groups.append(current)
    return groups


def _trim_to_budget(text: str, budget: int) -> str:
    """兜底：把文本截到预算内（**按行**截，不切断半行）。"""
    if len(text) <= budget:
        return text
    marker = "\n[...内容已截断...]"
    room = max(0, budget - len(marker))
    clipped = text[:room]
    cut = clipped.rfind("\n")
    if cut > 0:
        clipped = clipped[:cut]
    return clipped + marker


def _render_body(
    content: str, heading: str, visible_start: int, own_end: int
) -> str:
    """渲染块正文。

    **标题重复出现在每一块**——否则块 3 的模型不知道自己在讲谁
    （标题只在块 1 里出现过）。

    标题已经在切片里（切到新小节时标题行落在可见区间内）就不再重复加。
    """
    visible = content[visible_start:own_end]
    if not heading:
        return visible
    if visible.startswith(heading) or f"\n{heading}" in visible:
        return visible
    return f"{heading}\n{visible}"


def _assemble(
    groups: Sequence[Sequence[_Unit]],
    content: str,
    *,
    budget: int,
    overlap_budget: int,
) -> list[Chunk]:
    """给每一块算 overlap 并渲染正文。"""
    chunks: list[Chunk] = []
    previous: tuple[int, int, bool] | None = None

    for group in groups:
        heading = group[0].heading
        own_start = group[0].start
        own_end = group[-1].end
        degraded = group[0].degraded if len(group) == 1 else None

        if degraded is not None:
            body = f"{heading}\n{degraded}" if heading else degraded
            visible_start = own_start
            truncated = True
        else:
            visible_start = own_start
            if previous is not None and overlap_budget > 0:
                prev_start, prev_end, prev_protected = previous
                if not prev_protected:
                    # 受保护单元不做字符级截断 → overlap = 0。
                    visible_start = max(prev_start, prev_end - overlap_budget)
            body = _render_body(content, heading, visible_start, own_end)
            truncated = False
            if len(body) > budget:
                # 装不下：先去掉 overlap 再试。
                visible_start = own_start
                body = _render_body(content, heading, visible_start, own_end)
                if len(body) > budget:
                    body = _trim_to_budget(body, budget)
                    truncated = True

        chunks.append(
            Chunk(
                index=len(chunks) + 1,
                body=body,
                heading=heading,
                own_start=own_start,
                own_end=own_end,
                visible_start=visible_start,
                visible_end=own_end,
                truncated=truncated,
            )
        )
        previous = (
            own_start,
            own_end,
            group[-1].kind in PROTECTED_KINDS or degraded is not None,
        )

    return chunks


# ---------------------------------------------------------------- 切分入口


def split_chapter(
    content: str,
    *,
    budget: int,
    config: SplitConfig | None = None,
) -> SplitResult:
    """把超长章节切成若干块。

    **纯函数**：不碰 session、不读数据库。

    `budget` 是**单块的硬上限**（模型看到的正文长度）。
    实际目标大小 = `budget × block_budget_ratio`，剩下的余量留给
    overlap 与重复的标题行。

    **`budget <= 0` → 空结果**：连一块都放不下，调用方应当退回
    「整章截断」的旧路径，而不是硬切出 0 长度的块。
    """
    config = config or SplitConfig()
    if budget <= 0 or not content:
        return SplitResult()

    units = _segment(content)
    if not units:
        return SplitResult()

    overlap_budget = int(budget * config.overlap_ratio)
    max_heading = max(len(unit.heading) for unit in units)
    # 余量：标题重复渲染（×2）+ 标题与正文之间的间隔 + overlap。
    reserve = 2 * max_heading + 3 + overlap_budget
    target = max(
        1,
        min(int(budget * config.block_budget_ratio), budget - reserve),
    )

    # 受保护单元超预算 → 按行降级。
    prepared: list[_Unit] = []
    for unit in units:
        if unit.kind in PROTECTED_KINDS and (unit.end - unit.start) > budget:
            degraded = _degrade_by_lines(content[unit.start : unit.end], budget)
            prepared.append(_replace(unit, degraded=degraded))
        else:
            prepared.append(unit)

    # 超长段落 → 按句号切（切不动就硬切）。
    expanded: list[_Unit] = []
    for unit in prepared:
        if unit.kind == "paragraph" and (unit.end - unit.start) > target:
            text = content[unit.start : unit.end]
            offset = unit.start
            for piece, boundary in _split_by_sentence(text, target, unit.boundary):
                expanded.append(
                    _Unit(
                        kind="paragraph",
                        start=offset,
                        end=offset + len(piece),
                        heading=unit.heading,
                        boundary=boundary,
                    )
                )
                offset += len(piece)
        else:
            expanded.append(unit)

    groups = _pack(expanded, content, target)
    chunks = _assemble(
        groups,
        content,
        budget=budget,
        overlap_budget=overlap_budget,
    )

    truncated = any(chunk.truncated for chunk in chunks)
    dropped = 0
    if len(chunks) > config.max_blocks:
        dropped = len(chunks) - config.max_blocks
        chunks = chunks[: config.max_blocks]
        truncated = True

    return SplitResult(
        chunks=tuple(chunks),
        dropped_blocks=dropped,
        truncated=truncated,
    )


# ---------------------------------------------------------------- 合并去重


def _label_rank(label: str) -> int:
    """标签优先级排名（数字越小越优先）。未知标签排在最后。"""
    try:
        return LABEL_PRIORITY.index(label)
    except ValueError:
        return len(LABEL_PRIORITY)


def _winner_key(item: ChunkItem) -> tuple[int, Decimal, int]:
    """同标签内部的排序键：**理由最长 → 置信度最高 → 块序号最小**。

    理由最长 = 上游「证据最完整」；后两级是**确定性**的保证
    （同样的输入必须给出同样的结果，否则问题无法复现）。
    """
    confidence = item.confidence if item.confidence is not None else Decimal("-1")
    return (-len(item.rationale or ""), -confidence, item.chunk_index)


def merge_chunk_items(items: Sequence[ChunkItem]) -> list[ChunkItem]:
    """把块级结论合并成章节级结论。

    **合并键 = `(target_type, target_id)`**——不只是「去重」，
    更是数据库的硬约束（`incremental_conclusions` 的唯一键）。

    **标签冲突按优先级取，不按置信度**：

        块 1 判 `changed`（0.8），块 2 判 `unchanged`（0.9）
        → 合并结果是 **`changed` / 0.8**

    为什么不信 0.9：块 2 判「未变」的最常见原因是**局部视角**——
    这块正文恰好没提到该实体，模型只能答「未变更」；
    而 `changed` 是**有正面证据**的那一块。取最高标签是**保守方向**：
    多报一次 `changed` 的代价（多一条标签、人工复核）远小于
    漏报一次（漏掉真实变更）。

    **置信度只在胜出标签的那一组里取**——跨标签取 max 是把
    「我对没变很确定」和「我对变了很确定」混为一谈。

    返回顺序按 `(target_type, target_id)` 升序——确定性。
    """
    grouped: dict[tuple[str, int], list[ChunkItem]] = {}
    for item in items:
        grouped.setdefault((item.target_type, item.target_id), []).append(item)

    merged: list[ChunkItem] = []
    for key in sorted(grouped):
        bucket = grouped[key]
        best_rank = min(_label_rank(item.label_type) for item in bucket)
        winners = [item for item in bucket if _label_rank(item.label_type) == best_rank]
        merged.append(min(winners, key=_winner_key))
    return merged


def merge_chunk_drafts(
    drafts: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """把块级草稿合并成章节级草稿。

    **合并键 = `(entity_type, name)`**——同名草稿只留一条
    （草稿表没有唯一约束，不合并会让用户看到同一个新实体出现多次）。

    胜出规则与结论一致：理由最长 → 置信度最高 → 块序号最小。
    """
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for draft in drafts:
        key = (str(draft.get("entity_type")), str(draft.get("name")))
        grouped.setdefault(key, []).append(draft)

    merged: list[dict[str, Any]] = []
    for key in sorted(grouped):
        bucket = grouped[key]

        def sort_key(draft: Mapping[str, Any]) -> tuple[int, Decimal, int]:
            raw = draft.get("confidence")
            try:
                confidence = Decimal(str(raw)) if raw is not None else Decimal("-1")
            except (InvalidOperation, ValueError):
                confidence = Decimal("-1")
            return (
                -len(str(draft.get("rationale") or "")),
                -confidence,
                int(draft.get("chunk_index") or 0),
            )

        merged.append(dict(min(bucket, key=sort_key)))
    return merged


# ---------------------------------------------------------------- 边界噪声


def is_boundary_noise(
    *,
    evidence: str | None,
    chunk_body: str,
    chapter_content: str,
) -> bool:
    """这条引文是不是「跨块拼出来的半截」（上游 §5.7.3 的边界噪声）。

    **三条同时成立才算噪声**：

    | # | 条件 | 理由 |
    |---|---|---|
    | ① | 引文**在原文里存在** | 不在原文 → 是编造，交给另一条防线 |
    | ② | 引文**不在本块里** | 在本块里 → 模型看得到，不是拼出来的 |
    | ③ | 引文非空 | 没给引文 → 无可判定信息 |

    **overlap 天然修正误伤**：短句跨切分点时，后一块的可见区间
    **完整包含**它 → 条件②不成立 → 不是噪声。
    只有「模型看到半截就自己补全」的长证据才会被拦。
    """
    if not evidence:
        return False
    if evidence in chunk_body:
        return False
    if evidence not in chapter_content:
        return False
    return True


__all__ = [
    "BOUNDARY_PRIORITY",
    "DEFAULT_BLOCK_BUDGET_RATIO",
    "DEFAULT_MAX_BLOCKS",
    "DEFAULT_OVERLAP_RATIO",
    "DEGRADE_MARKER",
    "KEY_BLOCK_BUDGET_RATIO",
    "KEY_MAX_BLOCKS",
    "KEY_OVERLAP_RATIO",
    "LABEL_PRIORITY",
    "PROTECTED_KINDS",
    "Chunk",
    "ChunkItem",
    "SplitConfig",
    "SplitResult",
    "is_boundary_noise",
    "load_split_config",
    "merge_chunk_drafts",
    "merge_chunk_items",
    "split_chapter",
]
