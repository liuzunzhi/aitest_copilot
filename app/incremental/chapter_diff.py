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

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.settings import get_setting
from app.models.document import DocumentChapter
from app.models.incremental import IncrementalAnalysis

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

    **`ai_chapters` 是「diff 认为该送 AI 的章节数」**（新增 + 修改），
    **不是「实际送了几章」**。两者在 `force_full=true` 时会不同：
    force_full 时实际全送了，但 diff 仍认为只有新增+修改该送。
    「实际送了几章」由 `stats.skipped_unchanged` 的补算值与
    `chapter_count` 一起给出（`chapter_count - skipped_unchanged`）。

    **为什么分成两个字段**：diff 的判定结果是**事实**
    （「这章变了 / 没变」），实际送没送是**策略**
    （跳过开关 + force_full）。混成一个字段，用户就分不清
    「系统认为没变」和「系统偷懒没跑」。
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
        # **diff 认为该送 AI 的章节数**（= 新增 + 修改）。
        # 与「实际送了几章」的区别见 docstring。
        "ai_chapters": ai_chapters,
        # 因正文没变而**按 diff 口径**该跳过的章节数（= 未变 + 移动）。
        # service 层会用「引擎实际跳过数」覆盖它（空章节不送 AI，原因是另一个）。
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


def unchanged_ids_from_stats(stats: object) -> frozenset[int]:
    """从分析记录的 `stats` 里取回「未变章节」的 id 集合。

    **为什么存进 `stats`**：diff 是分析启动时算的，而波及扫描是**之后**才跑的
    （用户点开「查看影响面」）。扫描时需要知道「哪些章节本次没送 AI」，
    才能让它们的实体走通道 B 兜底而不是消失。

    **为什么不另建一张表**：这是一个「一次分析算一次、之后只读」的结果，
    放进已有的 `stats` JSON 列最省事——零迁移、零新表、零 join。

    **读不到（老记录 / 字段缺失）→ 返回空集合**：老分析没有这个键，
    行为退回 13 期（实体只从种子 + 波及章节来）。这是安全的默认值。
    """
    if not isinstance(stats, dict):
        return frozenset()
    raw = stats.get("unchanged_chapter_ids")
    if not isinstance(raw, list):
        return frozenset()
    ids: set[int] = set()
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, int):
            continue
        ids.add(item)
    return frozenset(ids)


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


# ---------------------------------------------------------------- IO 入口


def load_version_chapters(session: Session, *, version_id: int) -> list[DocumentChapter]:
    """取某个版本的全部章节（按 `seq` 升序）。

    **空章节也要取**：`char_count == 0` 的章节在引擎里本来就会被跳过，
    但它们**参与 diff**——一个从「有内容」变成「空」的章节是**修改**，
    不是「未变」。
    """
    return list(
        session.scalars(
            select(DocumentChapter)
            .where(DocumentChapter.version_id == version_id)
            .order_by(DocumentChapter.seq)
        ).all()
    )


def unchanged_chapter_ids(diffs: Sequence[ChapterDiff]) -> frozenset[int]:
    """从 diff 结果里挑出「正文没变」的章节 id。

    **只含 `unchanged` 与 `moved`**——这两个的共同点是「正文一个字没动」，
    送 AI 是纯浪费。`added` / `modified` 必须送，`deleted` 根本不在目标版本里。

    **`deleted` 的章节 id 不会出现在这里**（它们的 `chapter_id` 是基线版本的 id），
    所以这个集合可以直接喂给引擎做「跳过」判断，不会误伤。
    """
    return frozenset(
        item.chapter_id
        for item in diffs
        if item.status in (STATUS_UNCHANGED, STATUS_MOVED)
    )


@dataclass(frozen=True)
class DiffResult:
    """一次 diff 的完整结果。

    | 字段 | 含义 |
    |---|---|
    | `diffs` | 逐章节的判定结果 |
    | `unchanged_ids` | 「正文没变」的章节 id（送 AI 时跳过） |
    | `summary` | 可直接进 `stats` 的统计字典 |
    | `degraded` | 是否**降级**（基准版本定位不到 → 没法 diff） |
    | `same_version` | 基准版本**就是**目标版本（拿自己跟自己比） |

    **降级时 `diffs` 为空、`unchanged_ids` 为空**——调用方**不跳过任何章节**
    （全部送 AI），并在 `stats` 里记 `diff_degraded=true`。
    这是 T221-2 同一套降级口径：**定位不到基准版本就不做 diff**，
    而不是「假装所有章节都是新增」。

    **`same_version=True` 不等于降级**：基准**找到了**，只是它恰好等于目标版本。
    判定结果仍然是「全部未变」（这是**确定的事实**，不是猜的），
    `unchanged_ids` 照常给出。区别在于用户看到 `diff_same_version=true`
    就知道「这次是拿同一版比的」，而不是「diff 坏了」。
    """

    diffs: tuple[ChapterDiff, ...]
    unchanged_ids: frozenset[int]
    summary: dict[str, Any]
    degraded: bool = False
    same_version: bool = False


def compute_diff(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    baseline_version_id: int | None,
) -> DiffResult:
    """算目标版本与基线版本的章节 diff。

    `baseline_version_id` 是**比对基准版本**（不是目标版本）——调用方按
    「同一文档的上一版本」定位（`service._resolve_diff_base_version`）。

    **它与方案 D 的「基线版本」不是同一个东西**（见 service 侧 docstring）：
    方案 D 定位的是「基线实体溯源到的那一版」（用于绑基线图快照），
    本参数是「同一文档的上一版本」（用于章节比对）。在真实场景下两者
    恰好是同一版——所以复用方案 D 会让 diff 变成「拿自己跟自己比」。

    **定位不到基准版本 → 降级**：返回空的 diff + `degraded=True`，
    调用方**不跳过任何章节**（全部送 AI）。降级不阻断分析。

    **基准版本 == 目标版本 → 全部判「未变」**（`same_version=True`）。

    这是**确定的事实**，不是「定位失败」：比的是同一版，内容必然一样。
    全部章节跳过 AI 是**正确**的——送 AI 是纯浪费（模型会照着没变的正文
    再判一遍「本章涉及的功能未变更」）。

    **但这会让「重新分析同一版文档」变成零调用**。所以 `summary` 里带
    `diff_same_version=true`，让用户看得见「这次没跑 AI 是因为拿同一版比的」，
    并用接口参数 `force_full=true` 兜底（人工怀疑时的逃生口）。
    """
    target_chapters = load_version_chapters(
        session, version_id=analysis.document_version_id
    )

    if baseline_version_id is None:
        logger.warning(
            "定位不到 diff 基准版本，跳过章节 diff（全部章节送 AI）：analysis_id=%s",
            analysis.id,
        )
        return DiffResult(
            diffs=(),
            unchanged_ids=frozenset(),
            summary={"diff_degraded": True, "diff_same_version": False},
            degraded=True,
        )

    baseline_chapters = load_version_chapters(
        session, version_id=baseline_version_id
    )
    diffs = diff_chapters(baseline_chapters, target_chapters)
    summary = diff_summary(diffs)
    summary["diff_degraded"] = False
    same_version = baseline_version_id == analysis.document_version_id
    summary["diff_same_version"] = same_version
    if same_version:
        logger.info(
            "diff 基准版本就是目标版本（version_id=%s），"
            "全部章节判为未变、不调用模型（用户可用 force_full=true 兜底）："
            "analysis_id=%s",
            baseline_version_id,
            analysis.id,
        )
    return DiffResult(
        diffs=tuple(diffs),
        unchanged_ids=unchanged_chapter_ids(diffs),
        summary=summary,
        degraded=False,
        same_version=same_version,
    )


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
    "DiffResult",
    "body_hash",
    "compute_diff",
    "content_hash",
    "diff_chapters",
    "diff_summary",
    "diff_warnings",
    "load_skip_unchanged",
    "load_version_chapters",
    "normalize",
    "path_key",
    "title_path",
    "unchanged_chapter_ids",
    "unchanged_ids_from_stats",
]
