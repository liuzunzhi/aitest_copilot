"""章节 diff：内容指纹 + 标题路径匹配 + 六类判定（14 期 T222 · AC-354）。

**这个模块回答一个问题**：新版本的这一章，和基线版本比，**变了没有**？

只有「新增 / 修改」两类章节需要送 AI；「未变」章节送 AI 是**纯浪费**
（模型会照着没变的正文再判一遍「本章涉及的���能未变更」）。

**为什么是纯函数模块**

diff 是**确定性算法**——同样的输入必得同样的输出。上游方案 §「自检方法」
明确要求「把模型换成 MockProvider，整条链路的结果必须完全一致」：
diff 这一段要是掺了 AI，结果就不可能稳定。

所以本模块**不碰数据库**，只吃两组章节、吐一组判定结果。
查询由调用方（`service.py`）负责。

**四种 hash，别搞混**

| 函数 | 算什么 | 用在哪 |
|---|---|---|
| `normalize` | 文本归一（空白折叠 + 全半角统一） | 所有 hash 的前置 |
| `body_hash` | **正文**指纹（不含标题路径） | 「移动」判定（路径变了，正文没变） |
| `content_hash` | **内容**指纹（标题路径 + 正文） | 「同路径」判定（上游 §4.2 口径） |
| `path_key` | 标题路径的字符串键 | 分组用 |

**为什么「移动」判定必须用不含路径的 hash**

上游 §4.2 的指纹公式是 `sha256(title_path + '\n' + normalize(content))`——
**含路径**。但同一节又要求「标题路径匹配失败但**正文 hash** 命中 → 判为移动」。

这两条放一起会自相矛盾：路径都变了，含路径的 hash **必然不等**，
「移动」永远判不出来。所以：

- **含路径**的 `content_hash` 用于**同路径**比较（路径相同的前提下，
  它等价于正文比较，多带路径只是更严格）；
- **不含路径**的 `body_hash` 用于**跨路径**的「移动」识别。

两个 hash 各司其职，不混用。

**「标题路径匹配」用数字编号，不用标题原文**

标题原文会变（「2.1 支付流程」→「2.1 支付」），数字编号不会。
路径取自标题开头的数字前缀（`2.1` → `(2, 1)`），**无编号的标题取不到路径**
（`title_path` 返回 `None`），这类章节只能靠正文 hash 匹配。

**与 `links.py::_title_path` 的关系**

`links.py` 里有一个功能相近的私有函数（规则抽取时解析「见 2.1 节」）。
本模块**不 import 它**（跨模块 import 私有函数是耦合），而是**重写一份**
并用测试锁定「两者对同一标题解析结果一致」。

**六类判定**

| 情形 | status | matched_by | 送 AI |
|---|---|---|---|
| 目标有、基线无（路径与正文都没命中） | `added` | `none` | ✅ |
| 基线有、目标无 | `deleted` | `none` | ❌ |
| 同路径、正文变了 | `modified` | `path` | ✅ |
| 同路径、正文没变 | `unchanged` | `path` | ❌ |
| 路径没命中、正文命中（改名 / 挪位） | `moved` | `content` | ❌ |
| 路径没命中、正文也没命中 | `added` | `none` | ✅ |

最后一行是「移动且正文也变」——**结构上无法与纯新增区分**（没有任何共同特征可用）。
如实按 `added` 处理并记 warning，**不引入可能误导的弱匹配**：
新增与「移动+修改」在**送 AI 行为上完全相同**（都要送），差别只在统计标签上，
猜错了反而给出错误信息。

**`moved` 与 `unchanged` 的区别**

两者都不送 AI，但语义不同：`unchanged` 是「同一章、没变」，
`moved` 是「内容没变、但位置或名字变了」。分开统计是为了让用户看清
「这次变更里有多少章节只是挪了位置」。
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.common.settings import get_setting
from app.models.document import DocumentChapter

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 枚举

# 判定结果。`moved` 与 `unchanged` 都「不送 AI」，但语义不同（挪位 vs 没变）。
STATUS_ADDED = "added"
STATUS_MODIFIED = "modified"
STATUS_UNCHANGED = "unchanged"
STATUS_MOVED = "moved"
STATUS_DELETED = "deleted"

DIFF_STATUSES = (
    STATUS_ADDED,
    STATUS_MODIFIED,
    STATUS_UNCHANGED,
    STATUS_MOVED,
    STATUS_DELETED,
)

# 匹配方式。
MATCHED_BY_PATH = "path"  # 标题路径命中
MATCHED_BY_CONTENT = "content"  # 正文 hash 命中（改名 / 挪位）
MATCHED_BY_NONE = "none"  # 都没命中

# 「未变章节是否跳过 AI」的开关（D5 拍板：默认跳过）。
KEY_SKIP_UNCHANGED = "incremental.split.skip_unchanged"
DEFAULT_SKIP_UNCHANGED = True

# 标题开头的数字编号。**与 `links.py::_TITLE_NUMBER_RE` 同一份正则**
# （刻意重写而非 import 私有常量，测试锁定两者行为一致）。
_TITLE_NUMBER_RE = re.compile(r"^\s*第?\s*(\d+(?:\.\d+)*)\s*(?:[章节)）、.]|\s|$)")

# 全角 ASCII 标点 → 半角。**只统一有 ASCII 对应物的那些**：
# 中文特有的 `。` `《》` `「」` 不动——它们不是「全半角」问题，
# 换成 ASCII 反而会改变中文正文的语义。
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

# 「新增」章节的说明：它可能其实是一个「移动且正文已变」的章节，
# 但结构上判不出来。如实说明，不假装知道。
_ADDED_NOTE = "路径与正文均未命中基线章节，无法判定是否为「移动且正文已变」，按新增处理"


# ---------------------------------------------------------------- 文本归一与指纹


def normalize(text: str) -> str:
    """文本归一：折叠连续空白 + 统一全半角标点。

    **为什么必须归一**：模型与解析器产出的正文在空白与全半角上常有细微差异
    （全角空格、换行位置不同）。直接比会把「没变」判成「变了」，
    白白多跑一次 AI。

    **只动空白与标点，不动文字**——去标点会让「A、B」与「AB」变成同一个 hash，
    那是过度归一。
    """
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.translate(_FULLWIDTH_PUNCTUATION)).strip()


def body_hash(content: str) -> str:
    """**正文**指纹（不含标题路径）。

    用于「移动」判定：路径变了、章节挪了位置，但正文一个字没动——
    这时两个 hash 必须相等，所以路径不能参与计算。
    """
    payload = normalize(content)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def content_hash(title_path: str, content: str) -> str:
    """**内容**指纹（标题路径 + 正文归一化）——上游方案 §4.2 的口径。

    `sha256(title_path + '\\n' + normalize(content))`。

    用于**同路径**比较：路径相同时，它与 `body_hash` 的判断结果一致
    （多带一段相同的路径前缀），但口径更严——路径变了内容没变时，
    这个 hash 会变（那正是「移动」该被识别出来的情形）。
    """
    payload = f"{title_path}\n{normalize(content)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def title_path(title: str) -> tuple[int, ...] | None:
    """标题 → 数字路径。`「2.1 支付流程」` → `(2, 1)`；无编号 → `None`。

    **刻意不 import `links.py::_title_path`**（跨模块 import 私有函数是耦合）。
    两者行为的一致性由 `tests/incremental/test_chapter_diff.py` 锁定。
    """
    match = _TITLE_NUMBER_RE.match(title or "")
    if match is None:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def path_key(path: tuple[int, ...] | None) -> str:
    """路径元组 → 字符串键。`(2, 1)` → `"2.1"`；`None` → `""`。

    **`None`（无编号标题）会得到空串**——所以调用方**不能**拿它做分组键：
    所有无编号章节会挤进同一个桶。分组时必须先过滤掉 `None`。
    """
    if not path:
        return ""
    return ".".join(str(part) for part in path)


# ---------------------------------------------------------------- 判定结果


@dataclass(frozen=True)
class ChapterDiff:
    """一个章节的 diff 判定结果。

    | 字段 | 含义 |
    |---|---|
    | `chapter_id` | **目标版本**的章节 id（`deleted` 时是基线版本的 id） |
    | `status` | 六类判定之一（见 `DIFF_STATUSES`） |
    | `old_hash` | 基线版本的**正文指纹**（`added` 时为 `None`） |
    | `new_hash` | 目标版本的**正文指纹**（`deleted` 时为 `None`） |
    | `matched_by` | `path` / `content` / `none` |
    | `position_changed` | 章节挪了位置（仅 `moved` 为真） |
    | `old_chapter_id` | 匹配到的基线章节 id（`added` 时为 `None`） |
    | `old_seq` / `new_seq` | 两端的序号（便于排查位置变化） |
    | `note` | 补充说明（目前只有 `added` 有） |

    **`old_hash` / `new_hash` 报的是正文指纹（`body_hash`）**，
    不是 `content_hash`。理由：这两个字段回答的是「**正文**变没变」，
    只有正文指纹在 `moved` 场景下才可能相等——含路径的指纹在路径变了时
    必然不等，拿它当「没变」的判据会自相矛盾。
    """

    chapter_id: int
    status: str
    old_hash: str | None = None
    new_hash: str | None = None
    matched_by: str = MATCHED_BY_NONE
    position_changed: bool = False
    old_chapter_id: int | None = None
    old_seq: int | None = None
    new_seq: int | None = None
    note: str | None = None

    @property
    def needs_ai(self) -> bool:
        """这一章要不要送 AI。

        **`added` / `modified` 才送**。`unchanged` / `moved`（正文没变）
        送 AI 是纯浪费；`deleted` 章节根本不在目标版本里。
        """
        return self.status in (STATUS_ADDED, STATUS_MODIFIED)


@dataclass(frozen=True)
class _ChapterInfo:
    """章节的 diff 中间态（内部用）。"""

    chapter: DocumentChapter
    path: tuple[int, ...] | None
    key: str
    body: str
    full: str


def _info(chapter: DocumentChapter) -> _ChapterInfo:
    path = title_path(chapter.title)
    key = path_key(path)
    return _ChapterInfo(
        chapter=chapter,
        path=path,
        key=key,
        body=body_hash(chapter.content or ""),
        full=content_hash(key, chapter.content or ""),
    )


def _common_prefix_len(left: tuple[int, ...] | None, right: tuple[int, ...] | None) -> int:
    """两个路径的公共前缀长度（无路径视为 0）。"""
    if not left or not right:
        return 0
    count = 0
    for a, b in zip(left, right):
        if a != b:
            break
        count += 1
    return count


def diff_chapters(
    baseline_chapters: Sequence[DocumentChapter],
    target_chapters: Sequence[DocumentChapter],
) -> list[ChapterDiff]:
    """比对两个版本的章节，产出六类判定结果。

    **匹配顺序（严格按序，先命中先占）**：

    1. **标题路径命中** → 比正文指纹：相同 → `unchanged`，不同 → `modified`；
    2. **路径未命中 → 正文指纹命中**（在还没被占用的基线章节里找）→
       `moved`（`position_changed=True`）；
    3. **都没命中** → `added`；
    4. **基线有、目标没有的残留** → `deleted`。

    **为什么「移动」只在没被占用的基线章节里找**：一个基线章节只能被
    匹配一次。先被路径匹配占掉的，不能再被「移动」抢走——否则同一章
    会被两个目标章节同时认领。

    **多个候选时怎么选**：正文指纹相同的基线章节可能有多个
    （文档里两章内容一样很常见）。取**公共路径前缀最长**的那个，
    前缀一样长时取**序号小**的。理由：章节挪位通常是整段挪
    （`2.x` → `4.x`），前缀长的更可能是它原来的位置。
    这个选择**只影响统计标签**，不影响送 AI 的行为。

    **输出顺序**：先目标版本（按 `seq`），再删除的（按基线 `seq`）——
    顺序确定，便于测试断言。
    """
    base_infos = [_info(chapter) for chapter in baseline_chapters]
    target_infos = [_info(chapter) for chapter in target_chapters]

    # ---- 按路径分组（**只收有路径的**：`None` 路径会挤进同一个空串桶）----
    base_by_path: dict[str, list[_ChapterInfo]] = {}
    for info in base_infos:
        if info.path is None:
            continue
        base_by_path.setdefault(info.key, []).append(info)

    consumed: set[int] = set()  # 已配对的基线章节 id
    diffs: list[ChapterDiff] = []

    for target in target_infos:
        matched_base: _ChapterInfo | None = None
        matched_by = MATCHED_BY_NONE
        status = STATUS_ADDED

        # ① 路径匹配
        if target.path is not None:
            for candidate in base_by_path.get(target.key, []):
                if candidate.chapter.id not in consumed:
                    matched_base = candidate
                    matched_by = MATCHED_BY_PATH
                    break

        # ② 路径没命中 → 正文指纹匹配（判为「移动」）
        if matched_base is None:
            candidates = [
                info
                for info in base_infos
                if info.chapter.id not in consumed and info.body == target.body
            ]
            if candidates:
                matched_base = min(
                    candidates,
                    key=lambda info: (
                        -_common_prefix_len(info.path, target.path),
                        info.chapter.seq,
                    ),
                )
                matched_by = MATCHED_BY_CONTENT
                status = STATUS_MOVED

        if matched_base is not None:
            consumed.add(matched_base.chapter.id)
            if matched_by == MATCHED_BY_PATH:
                # **同路径比较用 `content_hash`**（上游 §4.2 的公式：
                # `sha256(title_path + '\n' + normalize(content))`）。
                # 两端路径相同时，它与正文指纹的判定结果**必然一致**
                # （路径前缀是同一段），但口径更严、也更贴 spec。
                status = (
                    STATUS_UNCHANGED
                    if matched_base.full == target.full
                    else STATUS_MODIFIED
                )
            diffs.append(
                ChapterDiff(
                    chapter_id=target.chapter.id,
                    status=status,
                    old_hash=matched_base.body,
                    new_hash=target.body,
                    matched_by=matched_by,
                    # 「位置变了」只在**跨路径**匹配时成立：路径相同不代表
                    # 文档里的位置相同（前后插了别的章节，seq 照样会变，
                    # 那不是「这一章挪了位置」）。
                    position_changed=status == STATUS_MOVED,
                    old_chapter_id=matched_base.chapter.id,
                    old_seq=matched_base.chapter.seq,
                    new_seq=target.chapter.seq,
                )
            )
            continue

        # ③ 都没命中 → 新增
        diffs.append(
            ChapterDiff(
                chapter_id=target.chapter.id,
                status=STATUS_ADDED,
                old_hash=None,
                new_hash=target.body,
                matched_by=MATCHED_BY_NONE,
                position_changed=False,
                old_chapter_id=None,
                old_seq=None,
                new_seq=target.chapter.seq,
                note=_ADDED_NOTE,
            )
        )

    # ④ 基线有、目标没有的残留 → 删除
    for info in base_infos:
        if info.chapter.id in consumed:
            continue
        diffs.append(
            ChapterDiff(
                chapter_id=info.chapter.id,
                status=STATUS_DELETED,
                old_hash=info.body,
                new_hash=None,
                matched_by=MATCHED_BY_NONE,
                position_changed=False,
                old_chapter_id=info.chapter.id,
                old_seq=info.chapter.seq,
                new_seq=None,
            )
        )

    return diffs


def diff_summary(diffs: Sequence[ChapterDiff]) -> dict[str, Any]:
    """把判定结果汇总成**可直接进 `stats`** 的字典。

    键与上游方案 §4.6 的统计口径对齐：`chapter_total` / `ai_chapters` /
    `skipped_unchanged`，外加五类判定计数与告警。

    **`skipped_unchanged` 统计的是「没送 AI 的章节数」**——含 `unchanged`
    与 `moved`（正文没变，送 AI 是浪费）。`deleted` 不算：它根本不在
    目标版本里，不是「被跳过」。
    """
    counts = {status: 0 for status in DIFF_STATUSES}
    for item in diffs:
        counts[item.status] = counts.get(item.status, 0) + 1

    skipped = counts[STATUS_UNCHANGED] + counts[STATUS_MOVED]
    ai_chapters = counts[STATUS_ADDED] + counts[STATUS_MODIFIED]

    summary: dict[str, Any] = {
        "diff_added": counts[STATUS_ADDED],
        "diff_modified": counts[STATUS_MODIFIED],
        "diff_unchanged": counts[STATUS_UNCHANGED],
        "diff_moved": counts[STATUS_MOVED],
        "diff_deleted": counts[STATUS_DELETED],
        # 送 AI 的章节数（= 新增 + 修改）。
        "ai_chapters": ai_chapters,
        # 因正文没变而跳过 AI 的章节数（= 未变 + 移动）。
        "skipped_unchanged": skipped,
        # 目标版本的总章节数（不含删除的——它们不在目标版本里）。
        "chapter_total": counts[STATUS_ADDED]
        + counts[STATUS_MODIFIED]
        + counts[STATUS_UNCHANGED]
        + counts[STATUS_MOVED],
        "diff_warnings": diff_warnings(diffs),
    }
    return summary


def diff_warnings(diffs: Sequence[ChapterDiff]) -> list[str]:
    """diff 阶段「判不出来 / 需要人工留意」的提示。

    目前只有一条：**「有章节被删除、同时有章节被新增」**——
    新增的那些里，可能混着「移动且正文已变」的章节，结构上判不出来。
    如实告诉用户，不假装知道。
    """
    warnings: list[str] = []
    deleted = sum(1 for item in diffs if item.status == STATUS_DELETED)
    added = sum(1 for item in diffs if item.status == STATUS_ADDED)
    if deleted and added:
        warnings.append(
            f"有 {deleted} 个章节被删除、{added} 个章节被新增；"
            "新增章节中可能包含「移动且正文已变」的章节（无法自动区分），"
            "这些章节会正常送 AI 分析"
        )
    return warnings


def load_skip_unchanged(session: Session) -> bool:
    """读「未变章节是否跳过 AI」的开关（D5 拍板：默认跳过）。

    **默认 `True`**：D5 拍板「未变章节默认跳过 AI」，接口 `force_full=true`
    可临时覆盖。关掉就退回「全部章节送 AI」的旧行为。

    **缺失或取值非法一律回落默认 `True`**（与 `diffusion_config.py` 同一约定）：
    这是「让分析不失败」的落点——配置写坏了不该让用户的分析跑不起来。

    `session` 必须由调用方传入（复用调用方事务，不另开连接）。
    """
    try:
        raw = get_setting(KEY_SKIP_UNCHANGED, session)
    except KeyError:
        logger.warning(
            "未变章节跳过开关缺失，已回落默认值 %s（分析不中断）",
            DEFAULT_SKIP_UNCHANGED,
        )
        return DEFAULT_SKIP_UNCHANGED

    if isinstance(raw, bool):
        return raw

    if isinstance(raw, str):
        try:
            decoded = json.loads(raw)
        except (TypeError, ValueError):
            decoded = None
        if isinstance(decoded, bool):
            return decoded

    logger.warning(
        "未变章节跳过开关取值非法（%r），已回落默认值 %s（分析不中断）",
        raw,
        DEFAULT_SKIP_UNCHANGED,
    )
    return DEFAULT_SKIP_UNCHANGED


__all__ = [
    "DEFAULT_SKIP_UNCHANGED",
    "DIFF_STATUSES",
    "KEY_SKIP_UNCHANGED",
    "MATCHED_BY_CONTENT",
    "MATCHED_BY_NONE",
    "MATCHED_BY_PATH",
    "STATUS_ADDED",
    "STATUS_DELETED",
    "STATUS_MODIFIED",
    "STATUS_MOVED",
    "STATUS_UNCHANGED",
    "ChapterDiff",
    "body_hash",
    "content_hash",
    "diff_chapters",
    "diff_summary",
    "diff_warnings",
    "load_skip_unchanged",
    "normalize",
    "path_key",
    "title_path",
]
