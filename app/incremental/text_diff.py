"""行级文本 Diff + 超长文本降级（15 期 T231 · AC-385 / AC-386）。

**这个模块回答一个问题**：新需求的一章正文，和**基线侧那一版那一章**的正文，
**逐行差在哪里**？

与 `chapter_diff.py` 的区别（两者都叫 diff，但问的不是一回事）：

| 模块 | 问的问题 | 输出粒度 |
|---|---|---|
| `chapter_diff.py`（14 期 T222） | 「这章**变没变**」 | 章节级判定（hash + 标题路径） |
| `text_diff.py`（本期） | 「**哪几行**变了」 | 行级 hunks |

`chapter_diff.py` 的 hash 级判定**回答不了**用户真正的疑问——
「用户扫码登录这个功能，到底改了什么？」。本期补上**可读的比对证据**。

**为什么是纯函数模块**

与 `chapter_diff.py` 同款约定：diff 是**确定性算法**，同样的输入必得同样的输出。
所以本模块**不碰 session、不读库、不写库**，只吃两段文本、吐一组 hunks。
查询（去哪儿取「基线侧那一章正文」）由调用方（`anchor.py`）负责。

**核心防御机制：超 2000 字降级为段落截取比对**

`difflib.SequenceMatcher` 在长文本上是 **O(n²)**。两个 20,000 字的章节做行级比对，
最坏情况会**占住请求线程几十秒**——FastAPI 的同步端点会被一个请求拖住整个 worker。

所以：

| 单段文本长度 | 走哪条路 | 产出 |
|---|---|---|
| ≤ `diff_text_limit`（默认 2000） | **行级 LCS** | `+行` / `-行` / 上下文行，`degraded=False` |
| > `diff_text_limit` | **段落截取比对** | 段级差异标记，`degraded=True` + `degraded_reason='text_too_long'` |

**三条硬约束**（spec §3.7）：

1. ❌ **严禁**对超长文本调用 `SequenceMatcher`——降级路径里根本不该出现它；
2. ✅ 降级**只降展示精度，不降判定能力**——匹配判定用的是「命中段落摘录」，
   不是 hunks。降级后该条**仍然产出结论**；
3. ✅ 降级**必须留痕**——`degraded` 标记 + stats 计数 + 详情抽屉②的降级提示。

**为什么不是「直接跳过 Diff」**

跳过 = 该章**没有证据**，用户点开详情抽屉看到空白，更困惑。
降级 = 仍有「哪些段变了」的粗粒度信息 + 明确的降级说明。

**为什么阈值是 2000**

够覆盖绝大多数需求文档的章节（典型章节 500~1500 字），
又足够小到 LCS 不会卡线程。

**字符级高亮明确禁止**

段内再做一次字符级 diff 在长文本上同样是 O(n²)，且用户看的是
「功能描述变了什么」，字符级高亮价值低。**本模块不提供**。

**段落切分口径**

输入先按**空行**切成段（段内再按行比对）。理由：需求文档天然按段落组织，
段是语义单元；按行切会把一个段落的改写拆成十几条无意义的行级 diff。

**配置读侧永远有兜底**

阈值来自 `system_settings`（`incremental.match.diff_text_limit`），
缺失 / 非法 / < 500 → **回落 2000 + 记 warning，绝不失败**
（沿用 `diffusion_config.py` 的既有约定：配置坏掉不能让分析失败）。

**确定性保证**

同一个输入调两次结果**逐字节相同**（不依赖时间戳、不依赖集合迭代顺序）。
"""

from __future__ import annotations

import difflib
import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 配置

# 阈值配置 key（`system_settings.key`）。
# **放在新链路自己的命名空间下**（`incremental.match.*`），
# 不复用 `incremental.diffusion.*`——那是旧链路的扩散参数，
# 混在一起会让「扩散配置」名不副同（spec plan §2.5 P1-10 裁决）。
KEY_DIFF_TEXT_LIMIT = "incremental.match.diff_text_limit"

# 默认阈值（字）。**下限 500**：低于 500 的阈值会让几乎所有章节都走降级，
# 行级 diff 这个功能就等于没有。
DEFAULT_DIFF_TEXT_LIMIT = 2000
MIN_DIFF_TEXT_LIMIT = 500

# 降级原因（**对外可见的字面量**，前端按它显示降级提示）。
DEGRADED_REASON_TEXT_TOO_LONG = "text_too_long"

# ---------------------------------------------------------------- 行级标记

# hunk 的行类型。`context` = 未变行（上下文），`added` = 新增行，`removed` = 删除行。
HUNK_ADDED = "added"
HUNK_REMOVED = "removed"
HUNK_CONTEXT = "context"

# 降级后的**段级**标记（与行级同名字段不用，避免误解）。
SEGMENT_ADDED = "added"
SEGMENT_REMOVED = "removed"
SEGMENT_CHANGED = "changed"

# 上下文行数：变更行前后各带几行未变行。
# **不多带**：hunks 是给人看的证据，不是完整正文；带太多会让抽屉②被灌满。
CONTEXT_LINES = 2


@dataclass(frozen=True)
class DiffHunk:
    """一处差异。

    | 字段 | 含义 |
    |---|---|
    | `kind` | `added` / `removed` / `context` |
    | `lines` | 该处的文本行（**不含前缀符号**） |
    | `old_start` / `new_start` | 旧 / 新文本的起始行号（1 起） |
    | `old_count` / `new_count` | 旧 / 新文本的行数 |

    行号是**给人看的定位信息**（详情抽屉会显示「第 N 行」），
    不参与任何判定逻辑。
    """

    kind: str
    lines: tuple[str, ...] = ()
    old_start: int = 0
    new_start: int = 0
    old_count: int = 0
    new_count: int = 0

    @property
    def is_change(self) -> bool:
        """是否是一条真正的差异（上下文不算）。"""
        return self.kind in (HUNK_ADDED, HUNK_REMOVED)

    def to_dict(self) -> dict:
        """转成可 JSON 序列化的 dict（详情抽屉②直接消费）。"""
        return {
            "kind": self.kind,
            "lines": list(self.lines),
            "old_start": self.old_start,
            "new_start": self.new_start,
            "old_count": self.old_count,
            "new_count": self.new_count,
        }


@dataclass(frozen=True)
class SegmentDiff:
    """降级路径下的**段级**差异标记。

    | 字段 | 含义 |
    |---|---|
    | `kind` | `added` / `removed` / `changed` |
    | `old_segment` | 旧文本的该段（`added` 时为空） |
    | `new_segment` | 新文本的该段（`removed` 时为空） |
    | `old_index` / `new_index` | 旧 / 新文本的段序号（0 起） |

    **不输出字符级高亮**——降级路径严禁调用 `SequenceMatcher`。
    """

    kind: str
    old_segment: str = ""
    new_segment: str = ""
    old_index: int = -1
    new_index: int = -1

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "old_segment": self.old_segment,
            "new_segment": self.new_segment,
            "old_index": self.old_index,
            "new_index": self.new_index,
        }


@dataclass(frozen=True)
class TextDiffResult:
    """一次文本比对的完整结果。

    | 字段 | 含义 |
    |---|---|
    | `hunks` | 行级差异（**降级时为空**） |
    | `segments` | 段级差异（**仅降级时有**） |
    | `degraded` | 是否走了降级路径 |
    | `degraded_reason` | 降级原因（`text_too_long`）；未降级时为 `None` |
    | `old_line_count` / `new_line_count` | 两端的行数（降级时是**段数**） |
    | `added_count` / `removed_count` | 新增 / 删除的行数（降级时是**段数**） |

    **降级不降判定能力**：`degraded=True` 时 `added_count` / `removed_count`
    依然有意义（段级的数量），匹配判定用的是「命中段落摘录」，不依赖 hunks。
    """

    hunks: tuple[DiffHunk, ...] = ()
    segments: tuple[SegmentDiff, ...] = ()
    degraded: bool = False
    degraded_reason: str | None = None
    old_line_count: int = 0
    new_line_count: int = 0
    added_count: int = 0
    removed_count: int = 0

    @property
    def has_changes(self) -> bool:
        """是否有差异。**降级路径下同样有效**（段级数量非零）。"""
        if self.degraded:
            return self.added_count > 0 or self.removed_count > 0
        return any(hunk.is_change for hunk in self.hunks)

    def to_dict(self) -> dict:
        """转成可 JSON 序列化的 dict（写进 `diff_excerpt` 列）。"""
        return {
            "hunks": [hunk.to_dict() for hunk in self.hunks],
            "segments": [segment.to_dict() for segment in self.segments],
            "degraded": self.degraded,
            "degraded_reason": self.degraded_reason,
            "old_line_count": self.old_line_count,
            "new_line_count": self.new_line_count,
            "added_count": self.added_count,
            "removed_count": self.removed_count,
        }


# ---------------------------------------------------------------- 文本切分


def split_lines(text: str) -> list[str]:
    """文本 → 行列表（**保留空行**，空行是段落边界的一部分）。

    **不做归一**：与 `chapter_diff.py::normalize` 不同——那个模块算的是
    hash，空白必须归一；本模块算的是**给人看的差异**，归一会把
    「换行位置变了」这种真实差异抹掉。
    """
    if not text:
        return []
    # `splitlines` 会吃掉末尾换行，且对 `\r\n` 自动归一——
    # 这正是我们要的（Windows / Linux 的同一份文档不该 diff 出差异）。
    return text.splitlines()


def split_segments(text: str) -> list[str]:
    """文本 → 段列表（按**空行**切分）。

    段是语义单元（需求文档天然按段落组织）。
    段内保留换行——降级路径要给出「这一段长什么样」。
    """
    if not text:
        return []
    segments: list[str] = []
    current: list[str] = []
    for line in split_lines(text):
        if line.strip():
            current.append(line)
        elif current:
            segments.append("\n".join(current))
            current = []
    if current:
        segments.append("\n".join(current))
    return segments


def _is_too_long(text: str, limit: int) -> bool:
    """单段文本是否超过阈值。**按字符数**（不是行数）。

    字符数才是「LCS 会不会卡」的真正度量——2000 个单字符行和
    2 行 1000 字符的行，LCS 的代价完全不同。
    """
    return len(text) > limit


# ---------------------------------------------------------------- 行级 LCS


def _line_level_diff(
    old_lines: list[str], new_lines: list[str]
) -> tuple[DiffHunk, ...]:
    """行级 LCS（`difflib.SequenceMatcher.get_opcodes`）。

    **只在 `text_diff.py` 内 import `difflib`**（spec plan §9 坑 20）——
    顶层 import 会拖慢无关用例。

    输出 hunks：`replace` / `insert` / `delete` 三类 opcode，
    外加变更行前后的**上下文行**。
    """
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
    hunks: list[DiffHunk] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            hunks.append(
                DiffHunk(
                    kind=HUNK_CONTEXT,
                    lines=tuple(new_lines[j1:j2]),
                    old_start=i1 + 1,
                    new_start=j1 + 1,
                    old_count=i2 - i1,
                    new_count=j2 - j1,
                )
            )
        elif tag == "replace":
            hunks.append(
                DiffHunk(
                    kind=HUNK_REMOVED,
                    lines=tuple(old_lines[i1:i2]),
                    old_start=i1 + 1,
                    new_start=j1 + 1,
                    old_count=i2 - i1,
                    new_count=0,
                )
            )
            hunks.append(
                DiffHunk(
                    kind=HUNK_ADDED,
                    lines=tuple(new_lines[j1:j2]),
                    old_start=i1 + 1,
                    new_start=j1 + 1,
                    old_count=0,
                    new_count=j2 - j1,
                )
            )
        elif tag == "delete":
            hunks.append(
                DiffHunk(
                    kind=HUNK_REMOVED,
                    lines=tuple(old_lines[i1:i2]),
                    old_start=i1 + 1,
                    new_start=j1 + 1,
                    old_count=i2 - i1,
                    new_count=0,
                )
            )
        elif tag == "insert":
            hunks.append(
                DiffHunk(
                    kind=HUNK_ADDED,
                    lines=tuple(new_lines[j1:j2]),
                    old_start=i1 + 1,
                    new_start=j1 + 1,
                    old_count=0,
                    new_count=j2 - j1,
                )
            )
    return tuple(hunks)


def _trim_context(
    hunks: list[DiffHunk], context_lines: int
) -> tuple[DiffHunk, ...]:
    """裁掉多余的上下文行，只在变更行前后各留 `context_lines` 行。

    **为什么要裁**：`SequenceMatcher` 会把整段相等的行都吐成 `equal` opcode。
    一份 500 行的文档只改了 1 行，不裁的话 hunks 会有 500 条——
    详情抽屉②直接被灌满，用户什么也看不见。
    """
    keep = [False] * len(hunks)
    for index, hunk in enumerate(hunks):
        if not hunk.is_change:
            continue
        for offset in range(-context_lines, context_lines + 1):
            target = index + offset
            if 0 <= target < len(hunks):
                keep[target] = True

    trimmed: list[DiffHunk] = []
    for index, hunk in enumerate(hunks):
        if not keep[index]:
            continue
        # 上下文 hunk 只保留前 N 行 / 后 N 行（变更 hunk 一行不裁）
        if hunk.is_change or context_lines <= 0:
            trimmed.append(hunk)
            continue
        lines = hunk.lines
        if len(lines) <= context_lines * 2:
            trimmed.append(hunk)
            continue
        head = lines[:context_lines]
        tail = lines[-context_lines:]
        trimmed.append(
            DiffHunk(
                kind=hunk.kind,
                lines=tuple(head) + ("…",) + tuple(tail),
                old_start=hunk.old_start,
                new_start=hunk.new_start,
                old_count=hunk.old_count,
                new_count=hunk.new_count,
            )
        )
    return tuple(trimmed)


# ---------------------------------------------------------------- 段落降级


def _segment_level_diff(
    old_segments: list[str], new_segments: list[str]
) -> tuple[SegmentDiff, ...]:
    """段落截取比对：**只用序号对齐，不做 LCS**。

    **为什么不用 LCS**：降级路径的意义就是「便宜地给出粗粒度信息」。
    在这里再跑一次 LCS，等于把 O(n²) 的风险又请回来。

    口径（简单、可预测）：
    - 段数一致 → 逐段比「内容变了没」（`changed` / 无差异）；
    - 段数不同 → 公共下标范围内的段逐段比，多出来的算 `added`，
      旧文本多出来的算 `removed`。
    """
    diffs: list[SegmentDiff] = []
    common = min(len(old_segments), len(new_segments))
    for index in range(common):
        old_seg = old_segments[index]
        new_seg = new_segments[index]
        if old_seg != new_seg:
            diffs.append(
                SegmentDiff(
                    kind=SEGMENT_CHANGED,
                    old_segment=old_seg,
                    new_segment=new_seg,
                    old_index=index,
                    new_index=index,
                )
            )
    for index in range(common, len(new_segments)):
        diffs.append(
            SegmentDiff(
                kind=SEGMENT_ADDED,
                new_segment=new_segments[index],
                new_index=index,
            )
        )
    for index in range(common, len(old_segments)):
        diffs.append(
            SegmentDiff(
                kind=SEGMENT_REMOVED,
                old_segment=old_segments[index],
                old_index=index,
            )
        )
    return tuple(diffs)


def _head_tail_segments(segments: list[str], limit: int = 3) -> list[str]:
    """取前 N 段 + 后 N 段（段落级摘要比对用）。

    **为什么取头尾**：文档的开头（背景 / 目标）与结尾（验收 / 附录）
    恰恰是变更最集中的地方；中间大段的重复性内容价值低。
    """
    if len(segments) <= limit * 2:
        return list(segments)
    return segments[:limit] + segments[-limit:]


# ---------------------------------------------------------------- 对外入口


def diff_text(
    old_text: str | None,
    new_text: str | None,
    *,
    text_limit: int = DEFAULT_DIFF_TEXT_LIMIT,
    context_lines: int = CONTEXT_LINES,
) -> TextDiffResult:
    """比对两段文本，产出行级 hunks；超长则降级为段落截取比对。

    | 情形 | 产出 |
    |---|---|
    | 两端都 ≤ `text_limit` | 行级 hunks，`degraded=False` |
    | 任一端 > `text_limit` | 段级差异，`degraded=True` + `degraded_reason='text_too_long'` |

    **纯函数**：不碰 session、不读库、不写库。**确定性**：
    同一个输入调两次结果逐字节相同。

    `text_limit` 由调用方从 `system_settings` 读出后传入
    （读侧兜底在 `match_config.py`，本模块只认传进来的值）——
    **纯函数模块不自己读配置**，否则就没法单独测。
    """
    old_text = old_text or ""
    new_text = new_text or ""

    # ---- 降级判定：任一端超长即降级 ----
    if _is_too_long(old_text, text_limit) or _is_too_long(new_text, text_limit):
        old_segments = split_segments(old_text)
        new_segments = split_segments(new_text)
        segments = _segment_level_diff(old_segments, new_segments)
        added = sum(1 for s in segments if s.kind in (SEGMENT_ADDED, SEGMENT_CHANGED))
        removed = sum(1 for s in segments if s.kind in (SEGMENT_REMOVED, SEGMENT_CHANGED))
        return TextDiffResult(
            hunks=(),
            segments=segments,
            degraded=True,
            degraded_reason=DEGRADED_REASON_TEXT_TOO_LONG,
            old_line_count=len(old_segments),
            new_line_count=len(new_segments),
            added_count=added,
            removed_count=removed,
        )

    # ---- 正常路径：行级 LCS ----
    old_lines = split_lines(old_text)
    new_lines = split_lines(new_text)
    raw_hunks = list(_line_level_diff(old_lines, new_lines))
    hunks = _trim_context(raw_hunks, context_lines)

    added = sum(len(h.lines) for h in hunks if h.kind == HUNK_ADDED)
    removed = sum(len(h.lines) for h in hunks if h.kind == HUNK_REMOVED)
    return TextDiffResult(
        hunks=hunks,
        segments=(),
        degraded=False,
        degraded_reason=None,
        old_line_count=len(old_lines),
        new_line_count=len(new_lines),
        added_count=added,
        removed_count=removed,
    )


def diff_text_summary(
    result: TextDiffResult,
    *,
    max_lines: int = 8,
    max_chars_per_line: int = 120,
) -> str:
    """把结果压成**一行**摘要（喂给模型的「diff hunks 摘要」）。

    **为什么要摘要而不是全文**：模型只需要知道「大概哪里变了」，
    把几百行 hunks 塞进 prompt 会挤掉正文（12.6 期预算分档的血泪教训）。

    **两个截断维度都要有**：

    | 维度 | 防的是什么 |
    |---|---|
    | `max_lines`（每个 hunk 最多几行） | 「改了 300 行」把 prompt 灌满 |
    | `max_chars_per_line`（每行最多几个字） | **一行就是 5000 字**把 prompt 灌满 |

    只按行数截断是不够的——**需求文档里一行写完整个规格**是常态
    （「用户登录后跳转至 /home 并展示最近 30 天的订单列表…」一行几百字）。
    prompt 预算是**按字符**算的，只截行数等于没截。

    摘要**逐字确定性**：同样的结果必得同样的摘要（模型 prompt 要可复现）。
    """
    if result.degraded:
        return (
            f"[降级] 文本超长（>{result.degraded_reason}），"
            f"按段落比对：新增/变更 {result.added_count} 段，删除 {result.removed_count} 段"
        )
    if not result.has_changes:
        return "[无差异] 两段文本逐行相同"

    def _clip(line: str) -> str:
        if len(line) <= max_chars_per_line:
            return line
        return f"{line[:max_chars_per_line]}…（本行共 {len(line)} 字）"

    parts: list[str] = []
    for hunk in result.hunks:
        if not hunk.is_change:
            continue
        prefix = "+" if hunk.kind == HUNK_ADDED else "-"
        for line in hunk.lines[:max_lines]:
            parts.append(f"{prefix} {_clip(line)}")
        if len(hunk.lines) > max_lines:
            parts.append(f"{prefix} …（共 {len(hunk.lines)} 行）")
    return "；".join(parts)


__all__ = [
    "CONTEXT_LINES",
    "DEFAULT_DIFF_TEXT_LIMIT",
    "DEGRADED_REASON_TEXT_TOO_LONG",
    "DiffHunk",
    "HUNK_ADDED",
    "HUNK_CONTEXT",
    "HUNK_REMOVED",
    "KEY_DIFF_TEXT_LIMIT",
    "MIN_DIFF_TEXT_LIMIT",
    "SEGMENT_ADDED",
    "SEGMENT_CHANGED",
    "SEGMENT_REMOVED",
    "SegmentDiff",
    "TextDiffResult",
    "diff_text",
    "diff_text_summary",
    "split_lines",
    "split_segments",
]
