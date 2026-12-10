"""第一遍引擎。

只负责产出结论，不写库——丢弃判定因此可以纯函数级测试，不必起 HTTP。
写库在 `service.py`，通过 `on_chapter` 回调逐章落库，保证单章失败时
此前章节的结论已经进入事务、不会被一起丢掉。

执行策略（本期同步）：

- 逐章节调用 `LLMProvider.chat`，章节按 `seq` 升序、跳过 `char_count == 0`；
- **单章失败即整体失败**：Provider 抛错或返回非 JSON 时立即中止循环，
  抛出对应业务错误（`LLM_CALL_FAILED` / `LLM_OUTPUT_INVALID`），
  不继续跑后续章节、不静默吞掉异常。同步请求下这是唯一能让前端
  立刻拿到 `failed` 而不干等的做法；第二期接真实模型、引入后台队列后
  再改成异步重试。
- 单条结论分类：越界 → `INCREMENTAL_TARGET_OUT_OF_BASELINE`；
  `label_type='new'` → 转成草稿（13 期 T191，不再丢弃）；其余待落库。

**14 期 T224：串味校验**（AC-359）。

上下文是**别的章节**的内容，模型可能把上下文里的实体当成本章的结论。
我们的第一遍模型**只能输出 `target_id`**（名字由服务端按 id 现查），
所以上游的「章节标题串味」在我们链路里不存在——真正要防的是
**「id 合法，但归属章节错了」**：模型判了「R 章节里的基线实体」那个 id，
它过得了越界判定，却把 B 的变更安到了 S 上。

判定放在**越界判定之后、落库之前**（12.10 期的判定顺序不动，红线）。
丢弃的原因码是独立的 `INCREMENTAL_CONTEXT_LEAK`——用户看统计时必须能
区分「串味」与「越界」「无关」「引文编造」。
"""

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.config import get_settings
from app.common.errors import LLMCallFailed, LLMOutputInvalid
from app.incremental.chunking import (
    Chunk,
    ChunkItem,
    is_boundary_noise,
    load_split_config,
    merge_chunk_drafts,
    merge_chunk_items,
    split_chapter,
)
from app.incremental.context import (
    BLOCK_SEPARATOR,
    CHUNK_MARKER_TEMPLATE,
    CONTEXT_CONSTRAINT,
    BaselineTarget,
    baseline_index,
    baseline_summary,
    build_prompt_prefix,
    build_system_prompt,
    build_user_prompt,
    render_baseline_brief,
    render_context_titles,
)
from app.incremental.context_builder import (
    EntityTrace,
    collect_context,
    context_budget,
    detect_leak,
    load_adjacency,
    load_context_config,
    load_entity_traces,
    normalize_name,
)
from app.incremental.graph_walk import WalkEdge
from app.llm.json_utils import parse_llm_json
from app.llm.provider import LLMProvider
from app.llm.schemas import LLMRequest
from app.models.document import DocumentChapter
from app.models.incremental import (
    CONCLUSION_LABEL_TYPES,
    TARGET_TYPES,
    IncrementalAnalysis,
    PromptTemplate,
)

logger = logging.getLogger(__name__)

OUT_OF_BASELINE = "INCREMENTAL_TARGET_OUT_OF_BASELINE"
NEW_DROPPED = "INCREMENTAL_LABEL_NEW_DROPPED"

# ---------------------------------------------------------------- 无依据匹配的丢弃码
#
# 【事故注释 · 2026-12-02 · 分析记录 #23265】
# 现象：结论列表 6 条的【目标】全是「功能 #10096（用户扫码登录）」，而对应章节是
#      「2.1 断点续传」「3. 文件下载」「4.1 短信验证码登录」……理由逐条写着
#      「章节未涉及用户扫码登录功能，因此该功能未发生变更」。
# 根因链（三层，缺一不可）：
#   1. 清单层：`approved_entities()` 把「没审过」当「被驳回」，28 个 active 功能
#      只喂给模型 1 条（已在 12.10 期 T176 修复）；
#   2. Prompt 层：模板没有「无关必须返回空」的出口（已在 T177 加 6 条硬约束）；
#   3. 本地层：只要 target_id 在索引里就无条件落库，零依据校验（本段就是补这一层）。
# 设计取舍：只丢三类**高置信度**的垃圾结论，不做「关键词零交集就丢」——
# 后者会误杀大量合法结论（合成测试数据里章节讲登录、目标叫下单是常态），
# 误杀比放过一条垃圾更危险。详见 `specs/12.10-incremental-match-fix/plan.md` §2.4。
UNRELATED_DROPPED = "INCREMENTAL_MATCH_UNRELATED"
EVIDENCE_INVALID = "INCREMENTAL_MATCH_EVIDENCE_INVALID"

# 单条结论字段不合契约时丢弃（12.10 期 T181.5）。
# **不是** HTTP 错误码，是 `stats.discarded[]` 里的丢弃原因码。
INVALID_ITEM_DROPPED = "INCREMENTAL_ITEM_INVALID"

# 「没提到」不是结论：命中这些词的 unchanged / affected 一律丢弃。
# 只对 unchanged / affected 生效——`changed` 的合法理由可能是
# 「原本未涉及该逻辑，本次新增」，套用会误杀。
NEGATION_MARKERS = (
    "未涉及",
    "未提及",
    "未提到",
    "没有提到",
    "不涉及",
    "未说明",
    "未明确",
    "仅描述",
)
_NEGATION_LABELS = ("unchanged", "affected")

# 模型可选的「关系声明」：自己都说 unrelated / none，就不该落库。
_UNRELATED_RELATIONS = ("unrelated", "none")
_RELATION_VALUES = ("related", *_UNRELATED_RELATIONS)

# 模型可能返回 new（第二遍才允许），这里先放行解析，再统一丢弃
_ALLOWED_LABELS = ("new", *CONCLUSION_LABEL_TYPES)

# 14 期 T224：串味丢弃码（AC-359）。
#
# **必须是独立的原因码**：串味与「越界」「无关」「引文编造」是四种不同的
# 失败原因，用户看 `stats.discarded[]` 时必须能区分——否则「模型被上下文
# 干扰了」这件事在统计上不可见。
CONTEXT_LEAK_DROPPED = "INCREMENTAL_CONTEXT_LEAK"

# 14 期 T225：边界噪声丢弃码（AC-361）。
#
# 「跨块拼出来的半截」（上游 §5.7.3）：模型只看到了块边界处被切断的
# 半截内容，却输出了一个完整的名字 / 结论。
#
# **在我们的链路里它落在 `new` 草稿上**：普通结论的引文由
# `EVIDENCE_INVALID` 兜（引文对不上本块正文就丢），而 `new` 草稿
# **不走引文校验**——所以需要这条独立防线。
BOUNDARY_NOISE_DROPPED = "INCREMENTAL_BOUNDARY_NOISE"

# 14 期 T225：块标记的长度上界（**切分前不知道最终块数**，只能取上界）。
#
# 切分时必须给块标记预留字符：标记是插在正文**前面**的，
# 不预留就会让 prompt 超预算、被服务端截断——那正是 T225 要消灭的
# 「静默截断」。宁可多留几个字符，也不能让模型看到半个 prompt。
CHUNK_MARKER_RESERVE = len(CHUNK_MARKER_TEMPLATE.format(total=10**6, index=10**6)) + 1



@dataclass
class ParsedConclusion:
    """解析后的单条结论（字段已过契约校验）。

    `relation` / `evidence` 是 12.10 期新增的可选字段：
    - `relation` 缺省视为 `related`（旧模板 / 既有测试不返回它，行为不变）；
    - `evidence` 缺省或为空串视为「没给证据」，不因缺失丢弃，给了就必须对得上原文。
    """

    target_type: str
    target_id: int
    label_type: str
    confidence: Decimal | None
    rationale: str | None
    relation: str = "related"
    evidence: str | None = None


@dataclass
class PendingConclusion:
    """待落库的局部结论（尚未绑定 analysis_id）。"""

    chapter_id: int
    chapter_title: str
    target_type: str
    target_id: int
    label_type: str
    confidence: Decimal | None = None
    rationale: str | None = None
    # 14 期 T225：来源块序号（合并去重时用于确定性排序）。
    # **放末尾且带默认值**——既有按位置构造的调用零影响。
    chunk_index: int = 0


@dataclass
class ChapterResult:
    """单个章节的处理结果。"""

    chapter: DocumentChapter
    conclusions: list[PendingConclusion] = field(default_factory=list)
    discarded: list[dict[str, Any]] = field(default_factory=list)
    # 13 期 T191：第一条路的新实体草稿（`label_type='new'` 不再丢弃）。
    # 这里是「待落库的 payload」，落 `baseline_new_drafts` 由 service 的
    # `_persist` 回调完成——引擎仍然不写库。
    new_drafts: list[dict[str, Any]] = field(default_factory=list)
    # 12.10 期 T181.5：单章容错。该章失败时记下原因，**不中断整次分析**。
    failed: bool = False
    error_code: str | None = None
    error_message: str | None = None
    # 14 期 T225：本章是否被切分成了多块。
    chunked: bool = False
    # 14 期 T225：块级失败明细（`{chunk_index, code, message}`）。
    # **块级失败不影响其它块**（上游 §5.6），但要留痕。
    failed_blocks: list[dict[str, Any]] = field(default_factory=list)
    # 14 期 T225：块数超出上限被丢弃的块数（→ `skipped_oversize`）。
    skipped_oversize: int = 0
    # 14 期 T225：本章有内容被截断 / 丢弃 / 降级（→ `truncated_chapters`）。
    truncated: bool = False
    # 14 期 T225：边界噪声丢弃数（→ `boundary_noise`）。
    boundary_noise: int = 0
    # 14 期 T225：因「同一目标已有结论胜出」而被抑制的 `new` 草稿数。
    # **草稿分支不走引文校验**，所以草稿的去重只能靠这条口径。
    new_suppressed: int = 0


@dataclass
class PassResult:
    """一次第一遍的汇总结果。`chapter_count` 含被跳过的空章节。

    `failed_chapters` 是 12.10 期 T181.5 新增：单章失败时记下
    `{chapter_id, chapter_title, code, message}`，**继续跑后续章节**。

    **14 期 T222 新增 `skipped_unchanged`**：因正文未变而跳过 AI 的章节数。
    放末尾带默认值——既有按位置构造的调用零影响。
    """

    chapter_count: int
    chapters: list[DocumentChapter]
    conclusions: list[PendingConclusion]
    discarded: list[dict[str, Any]]
    failed_chapters: list[dict[str, Any]] = field(default_factory=list)
    # 14 期 T222：因未变（正文没变）而**没送 AI** 的章节数。
    skipped_unchanged: int = 0
    # 14 期 T223：上下文相关的汇总统计（`context_chapters` /
    # `context_count_truncated` / `context_budget_truncated` / `context_missing`）。
    # **整次分析共用一份**（逐章统计累加在这里），不是每章一份。
    context_stats: dict[str, Any] = field(default_factory=dict)
    # 14 期 T225：切分相关的汇总统计（`chunked_chapters` / `chunk_blocks` /
    # `truncated_chapters` / `skipped_oversize` / `boundary_noise` /
    # `failed_blocks` / `failed_block_count`）。
    # **整次分析共用一份**（逐章统计累加在这里）。
    chunk_stats: dict[str, Any] = field(default_factory=dict)

    @property
    def all_failed(self) -> bool:
        """**所有**要分析的章节都失败。

        「部分成功」的判定依据（12.10 期 T181.5）：
        只有「一章都没成功」才算整次失败——此时没有任何产出，
        报成功是骗人。而「至少一章成功」就是部分成功，不该一票否决。

        **14 期 T222**：全部章节都被跳过（`chapters` 为空）时**不算失败**——
        本次没有章节需要分析，这是正常结果（不是「所有章节都分析失败」）。
        `bool(self.chapters)` 这个既有条件天然覆盖了这种情况。
        """
        return bool(self.chapters) and len(self.failed_chapters) == len(self.chapters)


def load_chapters(session: Session, version_id: int) -> list[DocumentChapter]:
    """生效版本的章节，按 `seq` 升序。"""
    return list(
        session.scalars(
            select(DocumentChapter)
            .where(DocumentChapter.version_id == version_id)
            .order_by(DocumentChapter.seq)
        ).all()
    )


def _invalid(
    chapter: DocumentChapter, detail: str, *, chapter_count: int
) -> LLMOutputInvalid:
    return LLMOutputInvalid(
        f"章节「{chapter.title}」模型返回不合法：{detail}",
        chapter_id=chapter.id,
        chapter_title=chapter.title,
        chapter_count=chapter_count,
    )


def _parse_confidence(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("confidence 必须是数字")
    return Decimal(str(value))


def _parse_conclusion(item: Any) -> ParsedConclusion | None:
    """解析单条结论；字段不合契约返回 None 由调用方抛业务错误。

    `relation` / `evidence` 是**可选**字段（12.10 期）：
    - `relation`：只接受 `related / unrelated / none`，缺省 `related`；
      给了非法值按契约不合法处理（返回 None，交由调用方抛 `LLM_OUTPUT_INVALID`）。
    - `evidence`：任意字符串（截断到 500 字），空串归一为 `None`。
    """
    if not isinstance(item, dict):
        return None

    target_type = item.get("target_type")
    target_id = item.get("target_id")
    label_type = item.get("label_type")
    if target_type not in TARGET_TYPES:
        return None
    if isinstance(target_id, bool) or not isinstance(target_id, int):
        return None
    if label_type not in _ALLOWED_LABELS:
        return None

    try:
        confidence = _parse_confidence(item.get("confidence"))
    except ValueError:
        return None

    rationale = item.get("rationale")
    if rationale is not None and not isinstance(rationale, str):
        rationale = str(rationale)
    if rationale is not None:
        rationale = rationale[:1000]

    relation = item.get("relation")
    if relation is None:
        relation = "related"
    if relation not in _RELATION_VALUES:
        return None

    evidence = item.get("evidence")
    if evidence is not None and not isinstance(evidence, str):
        evidence = str(evidence)
    if evidence is not None:
        evidence = evidence.strip()[:500] or None

    return ParsedConclusion(
        target_type=target_type,
        target_id=target_id,
        label_type=label_type,
        confidence=confidence,
        rationale=rationale,
        relation=relation,
        evidence=evidence,
    )


def _normalize_text(value: str) -> str:
    """空白归一：模型引文与正文可能差一个换行 / 全角空格，直接比会误杀。"""
    return " ".join(value.split())


def _guard_code(
    parsed: ParsedConclusion,
    *,
    chapter: DocumentChapter,
    source_text: str | None = None,
) -> str | None:
    """落库前的三条防呆（AC-283 / AC-284 / AC-285）。命中返回丢弃码，否则 None。

    判定顺序（与 `plan.md` §2.4 一致，改动需同步文档）：

    ③ `relation` 为 unrelated / none   → 模型自己都说无关，不留；
    ④ unchanged / affected 且理由是否定式 → 「没提到」不构成结论；
    ⑤ 给了 evidence 但不是正文子串      → 引文对不上原文 = 编造。

    **不检查**「关键词零交集」：合成测试数据里章节讲登录、目标叫下单是常态，
    关键词规则会成片误杀合法结论。

    **`source_text` 是「模型实际看到的那段正文」**（14 期 T225）：
    切块后模型只看到块正文，引文必须能在**块正文**里找到——
    在整章里能找到不算数（那部分模型根本没看见）。
    """
    if parsed.relation in _UNRELATED_RELATIONS:
        return UNRELATED_DROPPED

    if parsed.label_type in _NEGATION_LABELS and parsed.rationale:
        if any(marker in parsed.rationale for marker in NEGATION_MARKERS):
            return UNRELATED_DROPPED

    if parsed.evidence:
        source = chapter.content if source_text is None else source_text
        if _normalize_text(parsed.evidence) not in _normalize_text(source):
            return EVIDENCE_INVALID

    return None


def _process_chapter(
    *,
    chapter: DocumentChapter,
    template: PromptTemplate,
    provider: LLMProvider,
    index: dict[tuple[str, int], BaselineTarget],
    chapter_count: int,
    max_chars: int,
    baseline_brief: str = "",
    baseline_target_summary: str = "",
    context_block: str = "",
    ctx_entity_traces: Mapping[tuple[str, int], EntityTrace] | None = None,
    ctx_chapter_ids: frozenset[int] = frozenset(),
    s_baseline_names: frozenset[str] = frozenset(),
    body: str | None = None,
    body_note: str = "",
    chunk_index: int = 0,
) -> ChapterResult:
    """单章节：调模型 → 解析 → 分类。

    **单章容错（12.10 期 T181.5）**：模型调用失败 / 输出不合法时，
    **不抛异常**，而是返回 `failed=True` 的 `ChapterResult`，
    由调用方记下失败章节并**继续跑后续章节**。

    改造前是「单章失败即整体失败」——真实环境实测里，模型偶尔对某一章
    输出格式崩塌，不该让其余几十章的成果一起陪葬。
    「全都失败」仍算整次失败（由 `PassResult.all_failed` 判定）。

    **14 期 T223：上下文块**由调用方算好传进来（`context_block`）——
    引擎只负责「把它拼到正文之后」。上下文是**别的章节**的内容，
    绝不能混进正文（模型会把它当成本章节的内容判定）。

    **14 期 T224：串味校验**的四个输入：

    | 参数 | 含义 |
    |---|---|
    | `ctx_entity_traces` | 项目里全部 active 基线实体的溯源信息 |
    | `ctx_chapter_ids` | **实际装进 prompt 的**上下文章节 id 集合（条件①） |
    | `s_baseline_names` | **S 自己**的基线目标名集合（**豁免条件③**） |
    | `chapter.content` | S 的正文（**豁免条件②**） |

    **`ctx_entity_traces` 为空 → 整个串味校验跳过**：没有上下文就没有串味。

    **`s_baseline_names` 必须是「S 自己的实体」**：
    用全项目的基线目标名会让每个实体都豁免，校验形同虚设。

    **14 期 T225：`body` 覆盖正文**——切块后送的是「块正文」。
    `body` 为 `None` 时走整章路径，**逐字节行为与改造前一致**。
    引文校验也改用 `body`（模型没看到的部分不能作为引文依据）。
    """
    system = build_system_prompt(template)
    # 前缀长度必须与 `build_user_prompt` 的口径一致（含硬约束与清单）——
    # 12.10 期起硬约束占了 300+ 字符，仍用几个 len() 手工拼会少算，
    # 导致「明明没截断却打 WARN」这种假告警。
    # 14 期 T223：上下文约束段与上下文块**联动**（有块才有约束），
    # 所以这里也按「有块才加约束」的口径算。
    prefix_len = len(
        build_prompt_prefix(
            template,
            chapter.title,
            baseline_brief=baseline_brief,
            baseline_summary=baseline_target_summary,
            context_constraint=CONTEXT_CONSTRAINT if context_block else "",
        )
    )
    content = chapter.content if body is None else body
    if prefix_len + len(content) > max_chars:
        logger.warning(
            "章节 %s「%s」Prompt 超过 %s 字符，已截断正文",
            chapter.id,
            chapter.title,
            max_chars,
        )
    user = build_user_prompt(
        template,
        chapter,
        max_chars=max_chars,
        baseline_brief=baseline_brief,
        baseline_summary=baseline_target_summary,
        context_block=context_block,
        context_constraint=CONTEXT_CONSTRAINT,
        body=body,
        body_note=body_note,
    )

    try:
        response = provider.chat(LLMRequest(system=system, user=user))
    except Exception as exc:  # Provider 抛任何异常都算调用失败
        # 单章容错：记失败、继续跑下一章（12.10 期 T181.5）
        logger.warning(
            "章节 %s「%s」模型调用失败，跳过该章继续：%s",
            chapter.id,
            chapter.title,
            exc,
        )
        return ChapterResult(
            chapter=chapter,
            failed=True,
            error_code=LLMCallFailed.code,
            error_message=f"章节「{chapter.title}」模型调用失败：{exc}"[:500],
        )

    try:
        payload = parse_llm_json(response.content)
    except (TypeError, ValueError, LLMOutputInvalid) as exc:
        # LLMOutputInvalid 是 AppError 子类，不是 ValueError，要显式接住。
        # 单章容错：记失败、继续跑下一章（12.10 期 T181.5）
        logger.warning(
            "章节 %s「%s」模型返回不合法，跳过该章继续：%s",
            chapter.id,
            chapter.title,
            exc,
        )
        return ChapterResult(
            chapter=chapter,
            failed=True,
            error_code=LLMOutputInvalid.code,
            error_message=f"章节「{chapter.title}」模型返回不合法：返回不是合法 JSON"[:500],
        )

    if not isinstance(payload, dict) or "conclusions" not in payload:
        return ChapterResult(
            chapter=chapter,
            failed=True,
            error_code=LLMOutputInvalid.code,
            error_message=f"章节「{chapter.title}」模型返回不合法：缺少 conclusions 字段"[:500],
        )
    items = payload["conclusions"]
    if not isinstance(items, list):
        return ChapterResult(
            chapter=chapter,
            failed=True,
            error_code=LLMOutputInvalid.code,
            error_message=f"章节「{chapter.title}」模型返回不合法：conclusions 必须是数组"[:500],
        )

    result = ChapterResult(chapter=chapter)
    seen: set[tuple[str, int]] = set()
    for item in items:
        parsed = _parse_conclusion(item)
        if parsed is None:
            # 字段不合契约 → 该条**不能落库**（不能瞎猜），但**也不该让整章作废**：
            # 其余条目可能完全正常。跳过这一条，其余照常处理（12.10 期 T181.5）。
            result.discarded.append(
                {
                    "chapter_id": chapter.id,
                    "chapter_title": chapter.title,
                    "target_type": None,
                    "target_id": None,
                    "label_type": None,
                    "code": INVALID_ITEM_DROPPED,
                }
            )
            continue

        target_type, target_id, label_type = (
            parsed.target_type,
            parsed.target_id,
            parsed.label_type,
        )
        key = (target_type, target_id)
        # 模型重复输出同一目标时只留第一条，避免撞结论唯一键
        if key in seen:
            continue
        seen.add(key)

        if key not in index:
            result.discarded.append(
                {
                    "chapter_id": chapter.id,
                    "chapter_title": chapter.title,
                    "target_type": target_type,
                    "target_id": target_id,
                    "label_type": label_type,
                    "code": OUT_OF_BASELINE,
                }
            )
            continue
        if label_type == "new":
            # 13 期 T191：基线实体被判为「新增」不再丢弃，转成草稿。
            # 它的 `target_id` 指向**已存在**的实体（模型说「这个已有功能是新增的」），
            # 所以实体名 / 描述直接取基线索引里的值，`suspected_target_*` 留作溯源线索。
            # 越界（`OUT_OF_BASELINE`）的判定在上一段，仍然先于本段——红线不动。
            target = index[key]
            # 14 期 T225：边界噪声（AC-361）。
            #
            # **草稿分支不走引文校验**（`_guard_code` 在它之后），
            # 所以「跨块拼出来的半截」在这里需要一条独立防线：
            # 引文在原文里存在、但**不在本块里** → 模型只看到了半截，
            # 另一半是自己补全的 → 丢弃并记 `boundary_noise`。
            #
            # **overlap 天然修正误伤**：短句跨切分点时，后一块的可见
            # 区间完整包含它 → 不是噪声。
            if body is not None and is_boundary_noise(
                evidence=parsed.evidence,
                chunk_body=body,
                chapter_content=chapter.content,
            ):
                logger.warning(
                    "章节 %s「%s」丢弃边界噪声草稿：目标 %s#%s 的引文跨块",
                    chapter.id,
                    chapter.title,
                    target_type,
                    target_id,
                )
                result.boundary_noise += 1
                result.discarded.append(
                    {
                        "chapter_id": chapter.id,
                        "chapter_title": chapter.title,
                        "target_type": target_type,
                        "target_id": target_id,
                        "label_type": label_type,
                        "code": BOUNDARY_NOISE_DROPPED,
                    }
                )
                continue
            result.new_drafts.append(
                {
                    "entity_type": target_type,
                    "name": target.name,
                    "description": target.description,
                    "label_type": label_type,
                    "confidence": parsed.confidence,
                    "rationale": parsed.rationale,
                    "source_chapter_id": chapter.id,
                    "source_chapter_title": chapter.title,
                    "suspected_target_type": target_type,
                    "suspected_target_id": target_id,
                    "source": "first_pass",
                    "chunk_index": chunk_index,
                }
            )
            continue

        # 12.10 期：落库前的三条防呆（越界与 new 已先判，顺序见 plan.md §2.4）
        guard_code = _guard_code(parsed, chapter=chapter, source_text=body)
        if guard_code is not None:
            logger.warning(
                "章节 %s「%s」丢弃无依据匹配：目标 %s#%s（%s）理由=%r",
                chapter.id,
                chapter.title,
                target_type,
                target_id,
                guard_code,
                (parsed.rationale or "")[:80],
            )
            result.discarded.append(
                {
                    "chapter_id": chapter.id,
                    "chapter_title": chapter.title,
                    "target_type": target_type,
                    "target_id": target_id,
                    "label_type": label_type,
                    "code": guard_code,
                }
            )
            continue

        # 14 期 T224：串味校验（AC-359）。
        #
        # **位置在 `_guard_code` 之后、落库之前**：
        # - 放更早（越界判定前）会**改变 12.10 期的判定顺序**（红线不动）；
        # - 放落库后就看不到「为什么这条没进来」——`discarded` 是可解释性的载体。
        #
        # **只判「id 合法但归属章节错了」**：模型只能输出 `target_id`，
        # 输出不了名字，所以上游的「章节标题串味」在我们链路里不存在。
        if ctx_entity_traces and detect_leak(
            target_type=target_type,
            target_id=target_id,
            s_content=chapter.content,
            s_baseline_names=s_baseline_names,
            entity_traces=ctx_entity_traces,
            ctx_chapter_ids=ctx_chapter_ids,
        ):
            logger.warning(
                "章节 %s「%s」丢弃串味结论：目标 %s#%s 来自上下文引用章节",
                chapter.id,
                chapter.title,
                target_type,
                target_id,
            )
            result.discarded.append(
                {
                    "chapter_id": chapter.id,
                    "chapter_title": chapter.title,
                    "target_type": target_type,
                    "target_id": target_id,
                    "label_type": label_type,
                    "code": CONTEXT_LEAK_DROPPED,
                }
            )
            continue

        result.conclusions.append(
            PendingConclusion(
                chapter_id=chapter.id,
                chapter_title=chapter.title,
                target_type=target_type,
                target_id=target_id,
                label_type=label_type,
                confidence=parsed.confidence,
                rationale=parsed.rationale,
                # 14 期 T225：来源块序号（合并去重的确定性排序键）。
                chunk_index=chunk_index,
            )
        )
    return result


def _dedupe_discarded(
    discarded: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """同章同目标同原因码的丢弃记录**去重**。

    **为什么**：切分后同一章会跑多个块，同一个目标可能在每个块里
    各被丢一次。逐块累加会让 `discarded_count` 被块数放大
    （一个越界目标 → 20 块 → 20 条丢弃记录），用户看统计会以为
    「丢了 20 条不同的东西」。

    **去重键 = `(target_type, target_id, code)`**：
    同一个目标、同一个原因码 → 同一件事，只留第一条。
    **不同原因码不合并**（越界 vs 引文编造是两种失败，用户要能区分）。

    **没有目标的条目（`target_id IS NULL`）不去重**：
    那是「模型吐了不合契约的条目」，每条对应模型的一次独立输出，
    折叠掉会让 `discarded_count` 少报——**宁可多报不可少报**。
    """
    seen: set[tuple[Any, Any, Any]] = set()
    unique: list[dict[str, Any]] = []
    for item in discarded:
        if item.get("target_id") is None:
            unique.append(item)
            continue
        key = (item.get("target_type"), item.get("target_id"), item.get("code"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _merge_chunk_conclusions(
    conclusions: Sequence[PendingConclusion],
    *,
    chapter: DocumentChapter,
) -> list[PendingConclusion]:
    """把多个块的结论合并成章节级结论。

    **合并键 = `(target_type, target_id)`**——这不只是「去重」，
    更是 `incremental_conclusions` 的唯一键
    `(analysis_id, chapter_id, target_type, target_id, status)`：
    不合并就会撞唯一键，落库直接报错。

    **标签冲突按优先级取，不按置信度**（上游 §5.7.2）：
    块 1 判 `changed`（0.8）、块 2 判 `unchanged`（0.9）→
    合并结果是 **`changed` / 0.8**。
    块 2 的 0.9 是「我对『没变』很确定」，不是「我对『变了』很确定」。

    胜出项的 `chunk_index` 保留**胜出那一块的序号**（确定性排序用）。
    """
    items = [
        ChunkItem(
            target_type=item.target_type,
            target_id=item.target_id,
            label_type=item.label_type,
            confidence=item.confidence,
            rationale=item.rationale,
            chunk_index=item.chunk_index,
        )
        for item in conclusions
    ]
    merged = merge_chunk_items(items)
    return [
        PendingConclusion(
            chapter_id=chapter.id,
            chapter_title=chapter.title,
            target_type=item.target_type,
            target_id=item.target_id,
            label_type=item.label_type,
            confidence=item.confidence,
            rationale=item.rationale,
            chunk_index=item.chunk_index,
        )
        for item in merged
    ]


def _process_chapter_chunked(
    *,
    chapter: DocumentChapter,
    template: PromptTemplate,
    provider: LLMProvider,
    index: dict[tuple[str, int], BaselineTarget],
    chapter_count: int,
    max_chars: int,
    chunks: Sequence[Chunk],
    baseline_brief: str = "",
    baseline_target_summary: str = "",
    context_block: str = "",
    context_titles: str = "",
    ctx_entity_traces: Mapping[tuple[str, int], EntityTrace] | None = None,
    ctx_chapter_ids: frozenset[int] = frozenset(),
    s_baseline_names: frozenset[str] = frozenset(),
    truncated: bool = False,
    skipped_oversize: int = 0,
) -> ChapterResult:
    """超长章节：**逐块送模型 → 合并去重**（14 期 T225 · AC-361）。

    **块级失败不影响其它块**（上游 §5.6）：
    某块失败只记 `failed_blocks`，其余块照跑；
    **只有「该章所有块都失败」才算这一章失败**。

    **上下文摘录只进第 1 块**（上游 §5.4.5 / §5.4.7）：
    第 2 块起只带「引用章节标题列表」——摘录要占预算，
    每块都带一遍会把正文挤没。

    **合并在章节内完成**：块级结论按 `(target_type, target_id)` 合并，
    标签冲突按 `changed > affected > unchanged > new` 取优先级
    （**不按置信度**——理由见 `merge_chunk_items` 的注释）。
    """
    total = len(chunks)
    all_conclusions: list[PendingConclusion] = []
    all_discarded: list[dict[str, Any]] = []
    all_drafts: list[dict[str, Any]] = []
    failed_blocks: list[dict[str, Any]] = []

    for chunk in chunks:
        # 块 1 带完整上下文摘录；第 2 块起只带引用章节标题列表。
        block_context = context_block if chunk.index == 1 else context_titles
        result = _process_chapter(
            chapter=chapter,
            template=template,
            provider=provider,
            index=index,
            chapter_count=chapter_count,
            max_chars=max_chars,
            baseline_brief=baseline_brief,
            baseline_target_summary=baseline_target_summary,
            context_block=block_context,
            ctx_entity_traces=ctx_entity_traces,
            ctx_chapter_ids=ctx_chapter_ids,
            s_baseline_names=s_baseline_names,
            body=chunk.body,
            body_note=CHUNK_MARKER_TEMPLATE.format(total=total, index=chunk.index),
            chunk_index=chunk.index,
        )
        all_conclusions.extend(result.conclusions)
        all_discarded.extend(result.discarded)
        all_drafts.extend(result.new_drafts)
        if result.failed:
            # **块级失败不中断其它块**（上游 §5.6）
            failed_blocks.append(
                {
                    "chapter_id": chapter.id,
                    "chapter_title": chapter.title,
                    "chunk_index": chunk.index,
                    "code": result.error_code,
                    "message": result.error_message,
                }
            )

    # 该章所有块都失败 → 这一章算失败（进 `failed_chapters`）。
    all_failed = bool(failed_blocks) and len(failed_blocks) == total
    first_failure = failed_blocks[0] if failed_blocks else None

    # 同章同目标同原因码的丢弃记录去重（否则块数会把计数放大）。
    discarded = _dedupe_discarded(all_discarded)
    # **边界噪声按去重后的条目计**——与 `discarded` 口径一致，
    # 不按块数累加（同一个目标在两个块里被判噪声只算一次）。
    boundary_noise = sum(
        1 for item in discarded if item.get("code") == BOUNDARY_NOISE_DROPPED
    )

    merged_conclusions = (
        [] if all_failed else _merge_chunk_conclusions(all_conclusions, chapter=chapter)
    )
    # **结论胜出时对应草稿不生成**（上游 §5.7.2）：
    # 同一目标在别的块被判 `changed`（结论）时，本块判的 `new`（草稿）
    # 是低优先级的那个——`new` 在标签优先级里排最后。
    conclusion_keys = {
        (item.target_type, item.target_id) for item in merged_conclusions
    }
    drafts: list[dict[str, Any]] = []
    new_suppressed = 0
    for draft in merge_chunk_drafts(all_drafts):
        key = (draft.get("suspected_target_type"), draft.get("suspected_target_id"))
        if key in conclusion_keys:
            new_suppressed += 1
            continue
        drafts.append(draft)

    return ChapterResult(
        chapter=chapter,
        conclusions=merged_conclusions,
        discarded=discarded,
        new_drafts=drafts,
        failed=all_failed,
        error_code=first_failure.get("code") if all_failed else None,
        error_message=first_failure.get("message") if all_failed else None,
        chunked=True,
        failed_blocks=failed_blocks,
        skipped_oversize=skipped_oversize,
        truncated=truncated,
        boundary_noise=boundary_noise,
        new_suppressed=new_suppressed,
    )


def run_first_pass(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    provider: LLMProvider,
    template: PromptTemplate,
    on_chapter: Callable[[ChapterResult], None] | None = None,
    unchanged_chapter_ids: frozenset[int] = frozenset(),
) -> PassResult:
    """遍历章节跑第一遍。

    `on_chapter` 在每章处理完后调用一次，服务层用它逐章落库。

    **单章容错（12.10 期 T181.5）**：某章失败**不中断整次分析**——
    失败章节被记进 `failed_chapters`，后续章节照常跑。
    「所有章节都失败」由 `PassResult.all_failed` 表达（服务层据此判整次失败）。

    **14 期 T222：未变章节跳过 AI**。

    `unchanged_chapter_ids` 是 diff 判定出「正文没变」的章节 id 集合
    （`app/incremental/chapter_diff.py` 算出来的）。这些章节**不调模型**——
    送 AI 是纯浪费（模型会照着没变的正文再判一遍「本章涉及的功能未变更」）。

    **过滤点只有这一处**（循环开头），`_process_chapter` 零改动——
    既有判定逻辑一行没动（红线 11）。

    **跳过的章节不进 `chapters`**：`PassResult.chapters` 只含真正跑过的章节。
    `chapter_count` 仍是「版本总章节数」（既有语义不变）。

    **14 期 T223：1 跳上下文**。

    邻接表**整次分析只建一次**（一条 SQL 读快照 + 一次过滤），
    不是每章一次——每章一次就是 N+1。

    **默认关闭**（`incremental.context.enabled` 默认 `false`）：
    开关关掉时 `adjacency` 为空、`context_block` 为空串，
    prompt 与改造前**逐字节一致**。
    """
    chapters = load_chapters(session, analysis.document_version_id)
    chapter_count = len(chapters)
    index = baseline_index(session, project_id=analysis.project_id)
    max_chars = get_settings().incremental_max_input_chars
    # 基线清单：真实模型必须看到可用目标才能给出合法的 target_id。
    # 整次分析共用一份，渲染一次即可。
    # 规模摘要单独给（挂在清单段标题上），统计的是**索引全量**，不是截断后的条数。
    baseline_brief = render_baseline_brief(index, max_chars=max_chars)
    baseline_target_summary = baseline_summary(index)

    # ---- 14 期 T223：上下文（默认关闭 → 全部走「无上下文」路径） ----
    context_config = load_context_config(session)
    adjacency: dict[int, list[WalkEdge]] = {}
    chapters_by_id: dict[int, DocumentChapter] = {}
    # 14 期 T224：项目里全部 active 基线实体的溯源信息（**整次分析查一次**）。
    # 按章过滤在 Python 侧做，避免每章一次查询（N+1）。
    entity_traces: dict[tuple[str, int], EntityTrace] = {}
    if context_config.enabled:
        adjacency = load_adjacency(
            session, snapshot_id=analysis.target_graph_snapshot_id
        )
        chapters_by_id = {chapter.id: chapter for chapter in chapters}
        entity_traces = load_entity_traces(session, project_id=analysis.project_id)

    conclusions: list[PendingConclusion] = []
    discarded: list[dict[str, Any]] = []
    processed: list[DocumentChapter] = []
    failed_chapters: list[dict[str, Any]] = []
    skipped_unchanged = 0
    context_totals = {
        # **开关状态也进统计**：否则「开关关着」与「开关开着但没找到引用章节」
        # 在统计上长得一模一样（都是 0），排查时无从下手。
        "context_enabled": bool(context_config.enabled),
        "context_chapters": 0,
        "context_count_truncated": 0,
        "context_budget_truncated": 0,
        "context_dropped": 0,
        "context_missing": 0,
        # 14 期 T224：被串味校验丢弃的结论条数。
        "context_leak": 0,
    }

    # ---- 14 期 T225：切分配置（整次分析读一次，不是每章一次） ----
    split_config = load_split_config(session)
    chunk_totals: dict[str, Any] = {
        # 被切成多块送模型的章节数。
        "chunked_chapters": 0,
        # 实际送模型的块总数。
        "chunk_blocks": 0,
        # 有内容被截断 / 降级 / 丢弃的章节数。
        "truncated_chapters": 0,
        # 因块数超上限被丢弃的块数。
        "skipped_oversize": 0,
        # 跨块拼出的半截引文被丢弃的条数。
        "boundary_noise": 0,
        # 块级失败的明细（`{chapter_id, chunk_index, code, message}`）。
        "failed_blocks": [],
        # 块级失败的块数（`failed_blocks` 的条数）。
        "failed_block_count": 0,
        # 因「同一目标已有结论胜出」而被抑制的 `new` 草稿数。
        "new_suppressed": 0,
    }

    for chapter in chapters:
        if chapter.char_count == 0:
            continue
        # T222：未变章节不送 AI（过滤只有这一处，下面的判定逻辑一行未改）
        if chapter.id in unchanged_chapter_ids:
            skipped_unchanged += 1
            continue
        context_block = ""
        ctx_entity_traces: dict[tuple[str, int], EntityTrace] = {}
        ctx_chapter_ids: frozenset[int] = frozenset()
        # 豁免条件③：**S 自己**的基线目标名集合（溯源章节 == S）。
        # **不能用全项目的基线目标名**——那等于「所有实体都豁免」，
        # 整个串味校验形同虚设。
        s_baseline_names: frozenset[str] = frozenset()
        # 上下文引用章节的**标题列表**（第 2 块起只带它，不带摘录）。
        context_titles = ""
        if context_config.enabled:
            # **前缀长度按「含上下文约束段」算**：约束段与上下文块联动，
            # 但预算计算在拼装之前——宁可算少，也不能算多（超预算会被截断）。
            prefix_len = len(
                build_prompt_prefix(
                    template,
                    chapter.title,
                    baseline_brief=baseline_brief,
                    baseline_summary=baseline_target_summary,
                    context_constraint=CONTEXT_CONSTRAINT,
                )
            )
            budget = context_budget(
                max_chars=max_chars,
                prefix_len=prefix_len,
                body_len=len(chapter.content),
                config=context_config,
            )
            context_result = collect_context(
                adjacency,
                chapter,
                chapters_by_id,
                context_config,
                budget=budget,
            )
            context_block = context_result.block
            context_totals["context_chapters"] += len(context_result.items)
            context_totals["context_count_truncated"] += int(
                context_result.count_truncated
            )
            context_totals["context_budget_truncated"] += int(
                context_result.budget_truncated
            )
            context_totals["context_dropped"] += int(context_result.dropped)
            context_totals["context_missing"] += context_result.missing
            # **串味校验的上下文实体**：只取**实际装进 prompt 的**那些章节
            # ——模型没看到的章节不可能引发串味。
            if context_result.items:
                ctx_chapter_ids = frozenset(
                    item.chapter_id for item in context_result.items
                )
                ctx_entity_traces = {
                    key: trace
                    for key, trace in entity_traces.items()
                    if trace.source_chapter_id in ctx_chapter_ids
                }
                # 豁免条件③：**S 自己**的基线目标名（溯源章节 == S 的章节）。
                # **注意不能用全项目的基线目标名**——那会让每个实体都豁免。
                # 从**全量** `entity_traces` 取：S 不在 R 里，
                # 所以 S 自己的实体不在 `ctx_entity_traces` 中。
                s_baseline_names = frozenset(
                    normalize_name(trace.name)
                    for trace in entity_traces.values()
                    if trace.source_chapter_id == chapter.id
                )
                # 14 期 T225：引用章节标题列表（第 2 块起只带它，不带摘录）。
                context_titles = render_context_titles(
                    [item.title for item in context_result.items]
                )

        # ---- 14 期 T225：超长章节走切分路径 ----
        #
        # **触发条件只有一条**：前缀长度 + 正文长度 > 预算。
        # 不满足 → **完全走既有路径**（一行不改，prompt 逐字节不变）。
        #
        # **前缀长度必须与 `_process_chapter` 口径一致**：
        # 有上下文块才有上下文约束段——两者联动，不能只算一个。
        # 块 1 带完整摘录、块 N 带标题列表，两者的约束段长度可能不同，
        # 所以**分别算**（宁可算少，也不能算多——超预算会被服务端截断）。
        def _prefix_len(with_constraint: bool) -> int:
            return len(
                build_prompt_prefix(
                    template,
                    chapter.title,
                    baseline_brief=baseline_brief,
                    baseline_summary=baseline_target_summary,
                    context_constraint=CONTEXT_CONSTRAINT if with_constraint else "",
                )
            )

        need_split = _prefix_len(bool(context_block)) + len(chapter.content) > max_chars

        if need_split:
            # **块预算**（上游 §5.4.5 / §5.4.7）：
            #   块 1 预算 = max_chars − P − len(上下文块) − len(分隔符)
            #   块 N 预算 = max_chars − P − len(引用章节标题列表) − len(分隔符)
            #
            # **块 1 的预算更小**（带摘录），但**必须按最小的那个算**——
            # 超预算会被服务端截断，那正是本期要消灭的「静默截断」。
            # 分隔符只在真的拼了上下文块时才存在。
            budget_block1 = (
                max_chars
                - _prefix_len(bool(context_block))
                - len(context_block)
                - (len(BLOCK_SEPARATOR) if context_block else 0)
                - CHUNK_MARKER_RESERVE
            )
            budget_blockn = (
                max_chars
                - _prefix_len(bool(context_titles))
                - len(context_titles)
                - (len(BLOCK_SEPARATOR) if context_titles else 0)
                - CHUNK_MARKER_RESERVE
            )
            chunk_budget = min(budget_block1, budget_blockn)
            split_result = split_chapter(
                chapter.content,
                budget=chunk_budget,
                config=split_config,
            )
            if not split_result.chunks:
                # 预算连一块都放不下 → 退回「整章截断」的旧路径。
                # **不硬切出 0 长度的块**（那等于什么都没送模型）。
                logger.warning(
                    "章节 %s「%s」切分预算为 %s，连一块都放不下，退回整章截断",
                    chapter.id,
                    chapter.title,
                    chunk_budget,
                )
                split_result = None
            else:
                logger.info(
                    "章节 %s「%s」正文超预算，已切分为 %s 块（丢弃 %s 块）",
                    chapter.id,
                    chapter.title,
                    len(split_result.chunks),
                    split_result.dropped_blocks,
                )
        else:
            split_result = None

        if split_result is not None:
            result = _process_chapter_chunked(
                chapter=chapter,
                template=template,
                provider=provider,
                index=index,
                chapter_count=chapter_count,
                max_chars=max_chars,
                chunks=split_result.chunks,
                baseline_brief=baseline_brief,
                baseline_target_summary=baseline_target_summary,
                context_block=context_block,
                context_titles=context_titles,
                ctx_entity_traces=ctx_entity_traces,
                ctx_chapter_ids=ctx_chapter_ids,
                s_baseline_names=s_baseline_names,
                truncated=split_result.truncated,
                skipped_oversize=split_result.dropped_blocks,
            )
            # ---- 切分统计（整次分析共用一份） ----
            chunk_totals["chunked_chapters"] += 1
            chunk_totals["chunk_blocks"] += len(split_result.chunks)
            chunk_totals["truncated_chapters"] += int(split_result.truncated)
            chunk_totals["skipped_oversize"] += split_result.dropped_blocks
            chunk_totals["boundary_noise"] += result.boundary_noise
            chunk_totals["new_suppressed"] += result.new_suppressed
            chunk_totals["failed_blocks"].extend(result.failed_blocks)
            chunk_totals["failed_block_count"] += len(result.failed_blocks)
        else:
            result = _process_chapter(
                chapter=chapter,
                template=template,
                provider=provider,
                index=index,
                chapter_count=chapter_count,
                max_chars=max_chars,
                baseline_brief=baseline_brief,
                baseline_target_summary=baseline_target_summary,
                context_block=context_block,
                ctx_entity_traces=ctx_entity_traces,
                ctx_chapter_ids=ctx_chapter_ids,
                s_baseline_names=s_baseline_names,
            )
        conclusions.extend(result.conclusions)
        discarded.extend(result.discarded)
        processed.append(chapter)
        context_totals["context_leak"] += sum(
            1 for item in result.discarded if item.get("code") == CONTEXT_LEAK_DROPPED
        )
        if result.failed:
            failed_chapters.append(
                {
                    "chapter_id": chapter.id,
                    "chapter_title": chapter.title,
                    "code": result.error_code,
                    "message": result.error_message,
                }
            )
        if on_chapter is not None:
            on_chapter(result)

    return PassResult(
        chapter_count=chapter_count,
        chapters=processed,
        conclusions=conclusions,
        discarded=discarded,
        failed_chapters=failed_chapters,
        skipped_unchanged=skipped_unchanged,
        context_stats=context_totals,
        chunk_stats=chunk_totals,
    )


__all__ = [
    "BOUNDARY_NOISE_DROPPED",
    "ChapterResult",
    "CONTEXT_LEAK_DROPPED",
    "EVIDENCE_INVALID",
    "INVALID_ITEM_DROPPED",
    "NEGATION_MARKERS",
    "NEW_DROPPED",
    "OUT_OF_BASELINE",
    "ParsedConclusion",
    "PassResult",
    "PendingConclusion",
    "UNRELATED_DROPPED",
    "load_chapters",
    "run_first_pass",
]
