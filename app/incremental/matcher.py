"""新链路匹配引擎：候选过滤 → 逐实体调模型 → 解析 → L2 护栏 → 三分类（15 期 T234）。

**判定顺序写死在 `evaluate_entity` 里**（spec §3.2.1，不散落）：

    越界 → 自相矛盾 → 规则改判 → 无理由 → 低置信标记

为什么顺序不能换：越界（模型选了一个不在候选清单里的 id）是**最硬的错**，
先判它才能保证后面「改判 / 低置信」永远作用在**真实存在的目标**上；
「无理由」放在改判之后，是为了让「被护栏改判过的条」仍然要求模型给出理由
（改判不是给模型免费放行的理由）。

**低置信不是丢弃**：`confidence < 0.70` 照常落库，只打
`guard_note='MATCH_LOW_CONFIDENCE'` 标记「待人工确认」，**不自动写标签**
（写不写由用户在【应用变更】里勾选决定）。`MATCH_LOW_CONFIDENCE` 与其余
三个丢弃码共用一套常量命名，是为了让前端 Tab ③ 能用同一张码表渲染。

**输出契约的一个必要扩展**：spec §3.3 列的输出契约里没有 `matched_target_id`，
但 AC-372 / AC-375 明确要求「`matched_target_id` 为模型选中的基线 id」
「不在候选清单内 → 丢弃」。所以解析层接受 `matched_target_id` /
`matched_target_type`（兼容别名 `target_id` / `target_type`）——
**只有 `match != "null"` 时才要求它**；`null` 时忽略。
（登记在 `tasks.md` §6 偏差。）

**改判时目标怎么来**：模型判 `null` 时不带目标，但约束词护栏要求
「参数 / 阈值类一律 changed」。此时取**过滤后候选清单里的第一条**
（按 `(target_type, target_id)` 确定性排序），并把 `impact_level`
从 `none` 抬到 `low`（参数 / 阈值类改动属于低风险变更，plan §3.1）。
候选清单为空则不硬造目标——按越界丢弃。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.orm import Session

from app.baselines import constants as baselines_constants
from app.incremental.match_prompt import (
    MatchCandidate,
    RequirementEntity,
    build_match_user_prompt,
    has_constraint_keyword,
    is_ops_side_text,
)
from app.llm import run_log
from app.llm.json_utils import parse_llm_json
from app.llm.schemas import LLMRequest

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 常量
# 运行留痕的 task_type（迁移 0037 已把该值加进 `llm_run_logs` 的 CHECK）
MATCH_RUN_LOG_TASK_TYPE = "incremental_match"

# 单次分析的最大实体数（spec §3.6）：超限截断 + `stats.match_entity_truncated`
MAX_ENTITIES = 100
# 候选清单低于该条数时打 WARN（12.10 期「候选被收窄」事故的告警线）
MIN_CANDIDATE_WARN = 3
# 低置信阈值：**由后端下发**给前端（R23），前端不硬编码
LOW_CONFIDENCE_THRESHOLD = Decimal("0.70")
# 单条理由的字符上限（spec §3.9 的产物规模约束）
MAX_REASON_LENGTH = 1000
# 丢弃明细写进 `stats.match_discarded` 的条数上限（T241）。
# **为什么要上限**：`stats` 是 JSON 列且会随分析记录列表一起返回，
# 候选侧剔除在极端情况下可能产生数千条；明细只用于 Tab ③ 溯源，
# 超过上限时截断并置 `match_discarded_truncated`，由前端提示。
MAX_DISCARDED_DETAILS = 200
# 目标模块名的长度上限（15 期 T246）。
# **与 `baseline_modules.name` 的 VARCHAR(128) 对齐**——
# 超长的名字宁可留空让用户填，也不要塞一个存不进去的值。
#
# **常量在 `app/baselines/constants.py`**：采纳路径（`app/baselines/new_drafts.py`）
# 与本模块**都要用同一个上限**，两处各写一个必然漂移。
MODULE_NAME_MAX_LENGTH = baselines_constants.MODULE_NAME_MAX_LENGTH

# `match` → `category` 的唯一映射（裁决 ①：不用 `impact_level` 反推类别）
MATCH_TO_CATEGORY = {"modify": "changed", "depend": "affected", "null": "new"}
ALLOWED_IMPACT_LEVELS = ("none", "low", "medium", "high")

# ---------------------------------------------------------------- 丢弃码
# **不是 HTTP 错误码**，不进 `errors.py`——它们只出现在 `discarded[]` 明细里。
MATCH_TARGET_OUT_OF_CANDIDATES = "MATCH_TARGET_OUT_OF_CANDIDATES"
MATCH_CONTRADICTORY = "MATCH_CONTRADICTORY"
MATCH_NO_REASON = "MATCH_NO_REASON"
MATCH_LOW_CONFIDENCE = "MATCH_LOW_CONFIDENCE"
# 候选过滤（AC-379 / AC-380）的剔除痕迹
MATCH_CANDIDATE_OPS_SIDE = "MATCH_CANDIDATE_OPS_SIDE"
MATCH_CANDIDATE_ENTRY = "MATCH_CANDIDATE_ENTRY"
# 模型输出坏掉 / 调用失败（plan §5.3：单实体失败只丢该实体，其余继续）
MATCH_BAD_OUTPUT = "MATCH_BAD_OUTPUT"

# 护栏留痕（写 `incremental_match_results.guard_note`）
GUARD_FORCED_MODIFY = "forced_modify_by_constraint_keyword"


# ---------------------------------------------------------------- 数据结构
@dataclass(frozen=True)
class MatchOutcome:
    """一条**要落库**的匹配结果（已过完全部护栏）。"""

    entity_type: str
    entity_name: str
    root_chapter_id: int
    category: str
    impact_level: str
    confidence: Decimal
    reasons: tuple[str, ...]
    matched_target_type: str | None = None
    matched_target_id: int | None = None
    guard_note: str | None = None
    low_confidence: bool = False
    """
    新增类实体的**目标模块名**（15 期 T246）。

    **语义**：模型说的「这个新实体应该挂在哪个模块下」。
    - `None` = 模型**没给出**，或**基线里没有对应模块**（该建全新模块）——
      此时草稿的「所属模块」**留空**，交给用户人工填；
    - 有值 = 模块名。采纳时：**同名模块已存在就复用**，
      不存在就**自动建一个同名新模块**再挂上去。

    **为什么不让模型硬凑旧模块**：模型把新实体塞进一个不相干的旧模块
    （比如把「回收站」塞进「登录功能模块」），比留空更糟——
    基线结构会被污染，而用户根本看不出挂错了。
    """

    target_module_name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_type": self.entity_type,
            "entity_name": self.entity_name,
            "root_chapter_id": self.root_chapter_id,
            "category": self.category,
            "impact_level": self.impact_level,
            "confidence": str(self.confidence),
            "reasons": list(self.reasons),
            "matched_target_type": self.matched_target_type,
            "matched_target_id": self.matched_target_id,
            "guard_note": self.guard_note,
            "low_confidence": self.low_confidence,
            "target_module_name": self.target_module_name,
        }


@dataclass(frozen=True)
class DiscardRecord:
    """一条**不落库**的丢弃痕迹（Tab ③ 的可解释性来源）。

    `target_id` 记的是**被判定的目标**：越界时是模型瞎编的 id，
    候选人剔除时是被剔掉的候选 id，无理由 / 自相矛盾时是模型选中的 id。
    """

    code: str
    entity_type: str
    entity_name: str
    target_type: str | None = None
    target_id: int | None = None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "entity_type": self.entity_type,
            "entity_name": self.entity_name,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class MatchRunResult:
    """一轮匹配的产物：落库行 + 丢弃痕迹 + `match_*` 统计键。"""

    outcomes: list[MatchOutcome]
    discarded: list[DiscardRecord]
    stats: dict[str, Any]


# ---------------------------------------------------------------- 解析
def _as_confidence(value: Any) -> Decimal | None:
    """把模型给的置信度收敛成 `DECIMAL(3,2)`；越界 / 非数字返回 None。"""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    if number < 0 or number > 1:
        return None
    return number.quantize(Decimal("0.01"))


def _as_module_name(value: Any) -> str | None:
    """取模型给的「目标模块名」（15 期 T246）。

    **空值是合法且有意义的**——模型判「新增」但**在基线里找不到对应模块**时
    应当留空（`null` / 空串 / 缺失都归一为 `None`），
    这时草稿的「所属模块」**留空交给用户填**，而不是硬凑一个旧模块。

    **过长 / 非字符串 → `None`**：宁可留空让用户填，也不要塞一个
    被截断的半截模块名进基线。
    """
    if not isinstance(value, str):
        return None
    name = " ".join(value.split())
    if not name or len(name) > MODULE_NAME_MAX_LENGTH:
        return None
    return name


def _as_reasons(value: Any) -> tuple[str, ...] | None:
    """`reasons` 必须是字符串列表；空串 / 非字符串项直接丢。"""
    if not isinstance(value, list):
        return None
    cleaned = []
    for item in value:
        if not isinstance(item, str):
            return None
        text = item.strip()
        if not text:
            continue
        cleaned.append(text[:MAX_REASON_LENGTH])
    return tuple(cleaned)


def _as_target_id(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _discard(entity: RequirementEntity, code: str, reason: str, *, target_type=None, target_id=None) -> DiscardRecord:
    return DiscardRecord(
        code=code,
        entity_type=entity.entity_type,
        entity_name=entity.name,
        target_type=target_type,
        target_id=target_id,
        reason=reason,
    )


# ---------------------------------------------------------------- 候选过滤
def filter_candidates(
    entity: RequirementEntity, candidates: Iterable[MatchCandidate]
) -> tuple[list[MatchCandidate], list[DiscardRecord]]:
    """L2 护栏的**候选侧**规则（AC-379 / AC-380），在调模型之前执行。

    ① 运维侧词（AC-379）：候选命中运维侧词、而需求实体属业务侧 →
       同名不同域，**剔除该候选**。需求实体自己就是运维侧时**不剔除**
       （否则「Session 攻击防护」这类需求会连一个候选都匹配不到）。
    ② 入口 / 页面类（AC-380）：候选名含入口类词、且**还存在非入口候选** →
       降权剔除；全部候选都是入口类时**保留**（否则等于清空候选清单）。
    """
    ordered = sorted(candidates, key=lambda item: (item.target_type, item.target_id))
    business_side = not (
        is_ops_side_text(entity.name) or is_ops_side_text(entity.excerpt)
    )

    kept: list[MatchCandidate] = []
    dropped: list[DiscardRecord] = []
    for candidate in ordered:
        if business_side and candidate.is_ops_side:
            dropped.append(
                _discard(
                    entity,
                    MATCH_CANDIDATE_OPS_SIDE,
                    "同名不同域：候选命中运维侧词，与业务侧需求无关",
                    target_type=candidate.target_type,
                    target_id=candidate.target_id,
                )
            )
            continue  # 运维侧候选到此为止
        kept.append(candidate)

    if any(not candidate.is_entry for candidate in kept):
        survivors: list[MatchCandidate] = []
        for candidate in kept:
            if candidate.is_entry:
                dropped.append(
                    _discard(
                        entity,
                        MATCH_CANDIDATE_ENTRY,
                        "入口 / 页面类候选，存在功能实体候选时降权剔除",
                        target_type=candidate.target_type,
                        target_id=candidate.target_id,
                    )
                )
                continue
            survivors.append(candidate)
        kept = survivors

    return kept, dropped


# ---------------------------------------------------------------- 判定
def _resolve_target(
    candidates: Sequence[MatchCandidate], target_type: Any, target_id: Any
) -> tuple[str, int] | None:
    """把模型给的 `(type?, id)` 解析成候选清单里的真实键；不在清单内返回 None。"""
    parsed_id = _as_target_id(target_id)
    if parsed_id is None:
        return None
    if isinstance(target_type, str) and target_type:
        key = (target_type, parsed_id)
        if any((c.target_type, c.target_id) == key for c in candidates):
            return key
        return None
    # 没给类型时按 id 唯一反查；两类型撞同一个 id 视为越界（不许猜）
    matches = [c for c in candidates if c.target_id == parsed_id]
    if len(matches) == 1:
        return (matches[0].target_type, parsed_id)
    return None


def _forced_target(candidates: Sequence[MatchCandidate]) -> MatchCandidate | None:
    """约束词改判时用的兜底目标：过滤后清单的第一条（确定性排序）。"""
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: (item.target_type, item.target_id))[0]


def _merge_note(note: str | None, extra: str) -> str:
    return extra if not note else f"{note};{extra}"


def evaluate_entity(
    entity: RequirementEntity,
    candidates: Sequence[MatchCandidate],
    payload: Any,
) -> MatchOutcome | DiscardRecord:
    """对**单个实体**执行「解析 + 固定顺序 L2 护栏 + 三分类」。

    纯函数：不连库、不调模型——模型输出由 `payload` 传入，
    护栏的每一条都能被单独喂坏数据验证（这是本函数存在的主要理由）。
    """
    if not isinstance(payload, dict):
        return _discard(entity, MATCH_BAD_OUTPUT, "模型返回不是 JSON 对象")

    match = payload.get("match")
    if match not in MATCH_TO_CATEGORY:
        return _discard(entity, MATCH_BAD_OUTPUT, f"match 取值非法：{match!r}")
    impact_level = payload.get("impact_level")
    if impact_level not in ALLOWED_IMPACT_LEVELS:
        return _discard(entity, MATCH_BAD_OUTPUT, f"impact_level 取值非法：{impact_level!r}")
    confidence = _as_confidence(payload.get("confidence"))
    if confidence is None:
        return _discard(entity, MATCH_BAD_OUTPUT, "confidence 缺失或不在 0~1 之间")
    reasons = _as_reasons(payload.get("reasons"))
    if reasons is None:
        return _discard(entity, MATCH_BAD_OUTPUT, "reasons 必须是字符串列表")

    # 兼容别名：模型可能只给 `target_id` / `target_type`（契约里没有这两个键，
    # 但 AC-372/375 要求必须能拿到目标，见 tasks.md §6 偏差 #12）
    target_type = payload.get("matched_target_type") or payload.get("target_type")
    target_id = payload.get("matched_target_id") or payload.get("target_id")
    category = MATCH_TO_CATEGORY[match]
    guard_note: str | None = None
    resolved: tuple[str, int] | None = None
    # 15 期 T246：新增类的「目标模块名」——**空值是合法且有意义的**，
    # 表示「模型找不到对应模块 / 该建全新模块」，**交给用户填**。
    target_module_name = _as_module_name(payload.get("target_module_name"))

    # ① 越界：非 null 必须指向本轮候选清单里的真实键
    if match != "null":
        resolved = _resolve_target(candidates, target_type, target_id)
        if resolved is None:
            return _discard(
                entity,
                MATCH_TARGET_OUT_OF_CANDIDATES,
                "匹配到的基线不在本轮候选清单内",
                target_type=target_type if isinstance(target_type, str) else None,
                target_id=_as_target_id(target_id),
            )

    # ② 自相矛盾：非 null 却说没有影响等级
    if match != "null" and impact_level == "none":
        return _discard(
            entity,
            MATCH_CONTRADICTORY,
            "判定为变更 / 受影响，但影响等级是 none",
            target_type=resolved[0] if resolved else None,
            target_id=resolved[1] if resolved else None,
        )

    # ③ 规则改判：参数 / 阈值 / 次数类实体不许判「新增」
    if category == "new" and (
        has_constraint_keyword(entity.name) or has_constraint_keyword(entity.excerpt)
    ):
        fallback = _forced_target(candidates)
        if fallback is None:
            return _discard(
                entity,
                MATCH_TARGET_OUT_OF_CANDIDATES,
                "约束词实体强制改判为变更，但候选清单为空，无法确定目标",
            )
        category = "changed"
        resolved = (fallback.target_type, fallback.target_id)
        # 参数 / 阈值类改动属于低风险变更；none 在主表里是「无影响等级」，
        # 留着它会让一条 changed 行在影响等级列显示 `—`。
        impact_level = "low" if impact_level == "none" else impact_level
        guard_note = GUARD_FORCED_MODIFY

    # ④ 无理由不接受
    if not reasons:
        return _discard(
            entity,
            MATCH_NO_REASON,
            "模型未给出任何理由",
            target_type=resolved[0] if resolved else None,
            target_id=resolved[1] if resolved else None,
        )

    # ⑤ 低置信只标记，不丢弃、不自动写标签
    low_confidence = confidence < LOW_CONFIDENCE_THRESHOLD
    if low_confidence:
        guard_note = _merge_note(guard_note, MATCH_LOW_CONFIDENCE)

    # 落库口径：新增类目标置空、影响等级恒为 none（spec §3.1 P1-12）
    if category == "new":
        resolved = None
        impact_level = "none"

    return MatchOutcome(
        entity_type=entity.entity_type,
        entity_name=entity.name,
        root_chapter_id=entity.chapter_id,
        category=category,
        impact_level=impact_level,
        confidence=confidence,
        reasons=reasons,
        matched_target_type=resolved[0] if resolved else None,
        matched_target_id=resolved[1] if resolved else None,
        guard_note=guard_note,
        low_confidence=low_confidence,
        # **只有新增类需要目标模块名**：变更 / 受影响类的归属由
        # 已匹配的基线实体决定，模型给的模块名没有意义（T246）。
        target_module_name=target_module_name if category == "new" else None,
    )


# ---------------------------------------------------------------- 编排
def _stats(
    *,
    outcomes: Sequence[MatchOutcome],
    discarded: Sequence[DiscardRecord],
    candidate_count: int,
    entity_count: int,
    truncated: bool,
) -> dict[str, Any]:
    """新链路的统计键全部带 `match_` 前缀（与旧链路的 `diff_*` / `context_*` 不相交）。"""
    changed = sum(1 for item in outcomes if item.category == "changed")
    affected = sum(1 for item in outcomes if item.category == "affected")
    new = sum(1 for item in outcomes if item.category == "new")
    low = sum(1 for item in outcomes if item.low_confidence)
    return {
        "match_candidate_count": candidate_count,
        "match_entity_count": entity_count,
        "match_new_count": new,
        "match_changed_count": changed,
        "match_affected_count": affected,
        "match_low_confidence_count": low,
        "match_discarded_count": len(discarded),
        # T241：逐条丢弃明细落 `stats`（Tab ③ 的数据源）。
        # 之前只有计数，前端只能看到「丢了 N 条」而不知道为什么丢。
        "match_discarded": [
            item.to_dict() for item in list(discarded)[:MAX_DISCARDED_DETAILS]
        ],
        "match_discarded_truncated": len(discarded) > MAX_DISCARDED_DETAILS,
        "match_entity_truncated": truncated,
    }


def run_match(
    *,
    provider: Any,
    entities: Iterable[RequirementEntity],
    candidates: Sequence[MatchCandidate],
    system_prompt: str,
    user_prompt: str,
    session: Session | None = None,
    project_id: int | None = None,
    analysis_id: int | None = None,
    template_id: int | None = None,
    template_version: int | None = None,
    progress_callback: Callable[[int, int], None] | None = None,
) -> MatchRunResult:
    """逐实体调用模型并汇总结果（**不写结果表**——落库归 T236 的服务层）。

    - 单实体调用失败 / 输出坏掉 → 只丢该条，其余继续（plan §5.3）；
    - 传了 `session` 时写一条 `task_type='incremental_match'` 的运行留痕
      （只 add + flush，事务边界归调用方）；
    - `progress_callback(done, total)` 每处理完一个实体回调一次（T236 接进度）。
    """
    started_at = time.monotonic()
    calls_before = run_log.call_count(provider)

    all_entities = list(entities)
    trimmed = all_entities[:MAX_ENTITIES]
    truncated = len(all_entities) > MAX_ENTITIES
    if truncated:
        logger.warning(
            "匹配实体数 %s 超过上限 %s，已截断（match_entity_truncated）",
            len(all_entities),
            MAX_ENTITIES,
        )
    if len(candidates) < MIN_CANDIDATE_WARN:
        logger.warning(
            "候选基线仅 %s 条（< %s），匹配结果可能被过度收窄",
            len(candidates),
            MIN_CANDIDATE_WARN,
        )

    outcomes: list[MatchOutcome] = []
    discarded: list[DiscardRecord] = []
    total = len(trimmed)

    for index, entity in enumerate(trimmed):
        kept, dropped = filter_candidates(entity, candidates)
        discarded.extend(dropped)
        prompt = build_match_user_prompt(user_prompt, entity=entity, candidates=kept)
        try:
            response = provider.chat(LLMRequest(system=system_prompt, user=prompt))
            payload = parse_llm_json(response.content)
        except Exception as exc:  # noqa: BLE001 - 单条失败不拖垮整轮
            discarded.append(
                _discard(entity, MATCH_BAD_OUTPUT, f"模型调用或解析失败：{exc}"[:300])
            )
            if progress_callback is not None:
                progress_callback(index + 1, total)
            continue

        verdict = evaluate_entity(entity, kept, payload)
        if isinstance(verdict, DiscardRecord):
            discarded.append(verdict)
        else:
            outcomes.append(verdict)
        if progress_callback is not None:
            progress_callback(index + 1, total)

    stats = _stats(
        outcomes=outcomes,
        discarded=discarded,
        candidate_count=len(candidates),
        entity_count=total,
        truncated=truncated,
    )

    if session is not None:
        run_log.record_run(
            session,
            task_type=MATCH_RUN_LOG_TASK_TYPE,
            provider=provider,
            calls=max(0, run_log.call_count(provider) - calls_before),
            started_at=started_at,
            status="succeeded",
            project_id=project_id,
            analysis_id=analysis_id,
            template_id=template_id,
            template_version=template_version,
        )

    return MatchRunResult(outcomes=outcomes, discarded=discarded, stats=stats)


__all__ = [
    "ALLOWED_IMPACT_LEVELS",
    "GUARD_FORCED_MODIFY",
    "LOW_CONFIDENCE_THRESHOLD",
    "MATCH_BAD_OUTPUT",
    "MATCH_CANDIDATE_ENTRY",
    "MATCH_CANDIDATE_OPS_SIDE",
    "MATCH_CONTRADICTORY",
    "MATCH_LOW_CONFIDENCE",
    "MATCH_NO_REASON",
    "MATCH_RUN_LOG_TASK_TYPE",
    "MATCH_TARGET_OUT_OF_CANDIDATES",
    "MATCH_TO_CATEGORY",
    "MAX_ENTITIES",
    "MAX_REASON_LENGTH",
    "MIN_CANDIDATE_WARN",
    "DiscardRecord",
    "MatchOutcome",
    "MatchRunResult",
    "evaluate_entity",
    "filter_candidates",
    "run_match",
]
