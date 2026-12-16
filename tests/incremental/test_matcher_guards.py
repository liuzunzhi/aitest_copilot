"""匹配引擎与 L2 护栏（15 期 T234 · AC-372 ~ AC-380）。

**这个文件守什么**

1. **三分类**（AC-372/373/374）：`modify→changed` / `depend→affected` /
   `null→new`，`new` 的目标必须置空、影响等级恒为 `none`。
2. **三条硬丢弃**（AC-375/376/377）：越界 / 无理由 / 自相矛盾。
   按 plan §7.2 铁律写**三段式**断言：①该丢的确实丢了 ②丢的是那条
   ③不该丢的没丢；丢弃码**同时断言字面量**（改常量也全绿的假绿防线）。
3. **L2 护栏**（AC-378/379/380）：约束词**仅提示不改判**（15.5 hotfix）/
   运维侧候选剔除 / 入口类候选降权剔除。
4. **判定顺序不可换**（spec §3.2.1）：越界优先于无理由——同一条坏输出
   同时命中两条规则时，必须报**越界**。
5. **实体上限 100**（spec §3.6）：截断 + `stats.match_entity_truncated`。

**纯函数优先**：`evaluate_entity` / `filter_candidates` 不连库、不调模型，
坏数据可以直接喂；`run_match` 用 `MockProvider` 跑编排，
只有「候选装配」那几条需要 `db` 夹具。
"""

import json
from decimal import Decimal

from sqlalchemy import select

from app.incremental.match_context import (
    ChapterInput,
    build_candidates,
    extract_entities,
    normalize_entity_name,
)
from app.incremental.match_prompt import MatchCandidate, RequirementEntity, make_candidate
from app.incremental.matcher import (
    GUARD_CONSTRAINT_HINT,
    GUARD_FORCED_MODIFY,
    LOW_CONFIDENCE_THRESHOLD,
    MATCH_BAD_OUTPUT,
    MATCH_CANDIDATE_ENTRY,
    MATCH_CANDIDATE_OPS_SIDE,
    MATCH_CONTRADICTORY,
    MATCH_LOW_CONFIDENCE,
    MATCH_NO_REASON,
    MATCH_RUN_LOG_TASK_TYPE,
    MATCH_TARGET_OUT_OF_CANDIDATES,
    MAX_ENTITIES,
    DiscardRecord,
    MatchOutcome,
    evaluate_entity,
    filter_candidates,
    run_match,
)
from app.llm.mock import MockProvider
from app.models.llm import LLMRunLog
from tests.incremental.helpers import make_function, make_project, make_user

# 候选：一条正常业务功能 + 一条同域的兄弟功能
LOGIN = make_candidate(
    target_type="function",
    target_id=12,
    name="账号密码登录",
    description="用户名/密码登录",
    function_name="",
    module_name="认证模块",
    source_chapter="2.1 账号体系",
)
COLLECT = make_candidate(
    target_type="function",
    target_id=13,
    name="商品收藏",
    description="收藏商品",
    module_name="商品模块",
)
CANDIDATES = [LOGIN, COLLECT]

ENTITY = RequirementEntity(
    entity_type="function",
    name="扫码登录",
    chapter_id=22,
    chapter_title="2.2 登录方式",
    excerpt="新增扫码登录入口。",
    diff_summary="+ 新增扫码登录入口",
)


def _payload(**overrides):
    """合法的最小模型输出；需要坏数据时逐项覆盖。"""
    payload = {
        "match": "modify",
        "matched_target_type": "function",
        "matched_target_id": 12,
        "has_history": True,
        "impact_level": "low",
        "confidence": 0.9,
        "reasons": ["同一登录功能的兄弟实现"],
    }
    payload.update(overrides)
    return payload


def _codes(discarded):
    return [item.code for item in discarded]


def _target_ids(discarded):
    return [item.target_id for item in discarded]


# ---------------------------------------------------------------- 三分类
def test_ac_372_modify_maps_to_changed():
    outcome = evaluate_entity(ENTITY, CANDIDATES, _payload(match="modify"))

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "changed"
    assert outcome.matched_target_type == "function"
    assert outcome.matched_target_id == 12
    # reasons 原样保存（AC-372）
    assert outcome.reasons == ("同一登录功能的兄弟实现",)
    assert outcome.impact_level == "low"


def test_ac_373_depend_maps_to_affected():
    outcome = evaluate_entity(
        ENTITY, CANDIDATES, _payload(match="depend", matched_target_id=13, impact_level="medium")
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "affected"
    assert outcome.matched_target_id == 13


def test_ac_374_null_maps_to_new_without_target():
    outcome = evaluate_entity(
        ENTITY, CANDIDATES, _payload(match="null", impact_level="none", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "new"
    assert outcome.matched_target_id is None
    assert outcome.matched_target_type is None
    assert outcome.impact_level == "none"


def test_new_forces_impact_none_even_if_model_says_high():
    """`null` 时影响等级恒为 none（P1-12：直接入库 none，不做 NULL 转换）。"""
    outcome = evaluate_entity(
        ENTITY, CANDIDATES, _payload(match="null", impact_level="high", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "new"
    assert outcome.impact_level == "none"


# ------------------------------------------------- 目标模块名（15 期 T246）
def test_new_keeps_target_module_name():
    """新增类实体：模型说的**目标模块名**要**如实带出来**。

    **为什么要有**：模型判「新增」时必须能表达「这个新实体属于哪个模块」——
    否则前端只能让用户从已有模块里瞎选，或者把新实体挂到不相干的旧模块下。
    """
    outcome = evaluate_entity(
        ENTITY,
        CANDIDATES,
        _payload(
            match="null",
            impact_level="none",
            matched_target_id=None,
            target_module_name="文件管理模块",
        ),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "new"
    assert outcome.target_module_name == "文件管理模块"


def test_new_without_target_module_name_is_none():
    """模型**没给**模块名 → `None`（**留给用户填**，不硬凑旧模块）。"""
    outcome = evaluate_entity(
        ENTITY, CANDIDATES, _payload(match="null", impact_level="none", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.target_module_name is None


def test_new_with_null_target_module_name_is_none():
    """模型显式给 `null` → 归一为 `None`（**空值是合法且有意义的**）。"""
    outcome = evaluate_entity(
        ENTITY,
        CANDIDATES,
        _payload(
            match="null",
            impact_level="none",
            matched_target_id=None,
            target_module_name=None,
        ),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.target_module_name is None


def test_new_with_blank_target_module_name_is_none():
    """模型给空串 / 纯空白 → 归一为 `None`。"""
    outcome = evaluate_entity(
        ENTITY,
        CANDIDATES,
        _payload(
            match="null",
            impact_level="none",
            matched_target_id=None,
            target_module_name="   ",
        ),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.target_module_name is None


def test_changed_ignores_target_module_name():
    """**变更 / 受影响类不带模块名**——归属由已匹配的基线实体决定。"""
    outcome = evaluate_entity(
        ENTITY,
        CANDIDATES,
        _payload(match="modify", target_module_name="认证模块"),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "changed"
    assert outcome.target_module_name is None


def test_target_module_name_too_long_is_dropped():
    """模块名**超长** → 归一为 `None`（宁可留空让用户填，也不要半截名字）。"""
    outcome = evaluate_entity(
        ENTITY,
        CANDIDATES,
        _payload(
            match="null",
            impact_level="none",
            matched_target_id=None,
            target_module_name="x" * 200,
        ),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.target_module_name is None


# ---------------------------------------------------------------- 硬丢弃
def test_ac_375_out_of_candidates_discarded():
    """越界：模型选了一个不在候选清单里的 id。"""
    verdict = evaluate_entity(ENTITY, CANDIDATES, _payload(matched_target_id=999))

    assert isinstance(verdict, DiscardRecord)
    # ① 该丢的确实丢了
    assert MATCH_TARGET_OUT_OF_CANDIDATES in _codes([verdict])
    # ② 丢的是那条
    assert 999 in _target_ids([verdict])
    # ③ 合法目标不会被误报
    assert 12 not in _target_ids([verdict])


def test_ac_375_out_of_candidate_code_is_literal():
    """判据与被测对象解耦：常量改了就红（plan §7.2 反假绿）。"""
    assert MATCH_TARGET_OUT_OF_CANDIDATES == "MATCH_TARGET_OUT_OF_CANDIDATES"


def test_ac_376_no_reason_discarded():
    verdict = evaluate_entity(ENTITY, CANDIDATES, _payload(reasons=[]))

    assert isinstance(verdict, DiscardRecord)
    assert MATCH_NO_REASON in _codes([verdict])
    assert 12 in _target_ids([verdict])


def test_ac_376_no_reason_code_is_literal():
    assert MATCH_NO_REASON == "MATCH_NO_REASON"


def test_ac_377_contradictory_discarded():
    """非 null 却说没有影响等级 → 自相矛盾。"""
    verdict = evaluate_entity(ENTITY, CANDIDATES, _payload(impact_level="none"))

    assert isinstance(verdict, DiscardRecord)
    assert MATCH_CONTRADICTORY in _codes([verdict])
    assert 12 in _target_ids([verdict])


def test_ac_377_contradictory_code_is_literal():
    assert MATCH_CONTRADICTORY == "MATCH_CONTRADICTORY"


def test_guard_order_out_of_candidates_before_no_reason():
    """判定顺序：越界 → 自相矛盾 → 规则改判 → 无理由 → 低置信。

    同时命中「越界」与「无理由」时必须报**越界**（招不到目标谈理由没有意义）。
    """
    verdict = evaluate_entity(
        ENTITY, CANDIDATES, _payload(matched_target_id=999, reasons=[])
    )

    assert isinstance(verdict, DiscardRecord)
    assert verdict.code == MATCH_TARGET_OUT_OF_CANDIDATES


def test_guard_order_contradictory_before_no_reason():
    verdict = evaluate_entity(
        ENTITY, CANDIDATES, _payload(impact_level="none", reasons=[])
    )

    assert isinstance(verdict, DiscardRecord)
    assert verdict.code == MATCH_CONTRADICTORY


def test_bad_output_is_discarded():
    verdict = evaluate_entity(ENTITY, CANDIDATES, _payload(match="maybe"))

    assert isinstance(verdict, DiscardRecord)
    assert verdict.code == MATCH_BAD_OUTPUT
    assert MATCH_BAD_OUTPUT == "MATCH_BAD_OUTPUT"


def test_missing_target_id_for_non_null_is_out_of_candidates():
    verdict = evaluate_entity(ENTITY, CANDIDATES, _payload(matched_target_id=None))

    assert isinstance(verdict, DiscardRecord)
    assert verdict.code == MATCH_TARGET_OUT_OF_CANDIDATES


def test_target_resolved_by_unique_id_when_type_missing():
    """模型只给 id 不给类型：id 在清单里唯一时按唯一候选反查。"""
    outcome = evaluate_entity(
        ENTITY, CANDIDATES, _payload(matched_target_id=13, matched_target_type=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.matched_target_type == "function"
    assert outcome.matched_target_id == 13


# ---------------------------------------------------------------- L2 · 约束词（AC-378）
def test_ac_378_constraint_entity_is_hinted_not_forced_to_changed():
    """**15.5 hotfix**：约束词命中 → **仅提示**，**不改判**。

    **这是「文件分享」真 bug 的回归防线**：全新功能（链接有效期 7 天、
    访问上限 20 次）被模型判 `null`（新增），却被护栏强改成 `changed`
    并匹配到不相干的基线。

    **现在**：模型判 `null` → `category='new'`（不变），
    `guard_note` 里留一条**提示**（不改判留痕）。
    """
    entity = RequirementEntity(
        entity_type="function",
        name="登录失败次数限制",
        chapter_id=22,
        chapter_title="2.2 登录方式",
        excerpt="连续输错 5 次锁定账号 30 分钟。",
    )

    outcome = evaluate_entity(
        entity, CANDIDATES, _payload(match="null", impact_level="none", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    # **不改判**：仍是新增（护栏无权推翻模型的语义判定）
    assert outcome.category == "new"
    # **不改判就没有匹配目标**（新增类的目标恒为空）
    assert outcome.matched_target_id is None
    assert outcome.matched_target_type is None
    # **留痕是提示，不是改判**
    assert outcome.guard_note == GUARD_CONSTRAINT_HINT
    # **不是旧的改判码**
    assert GUARD_FORCED_MODIFY not in (outcome.guard_note or "")


def test_constraint_hint_code_is_literal():
    """提示码是**对外契约**（前端按它渲染文案）——断言字面量。"""
    assert GUARD_CONSTRAINT_HINT == "constraint_keyword_hint"


def test_constraint_entity_with_new_feature_stays_new():
    """**真 bug 的原样复现**：新功能带约束词属性 → 仍判 new。

    **用真实文档上出问题的那个实体**：名字是普通中文功能名，
    **描述里**含「有效期」「访问上限」——护栏当年就是被描述里的
    约束词触发的。
    """
    entity = RequirementEntity(
        entity_type="function",
        name="文件分享",
        chapter_id=31,
        chapter_title="3 文件分享",
        excerpt=(
            "文件列表与预览区新增「分享」入口，链接携带 6 位提取码，"
            "可设置有效期（1 天、7 天、30 天、永久）与访问上限"
            "（不限、5 次、20 次）。"
        ),
    )

    outcome = evaluate_entity(
        entity, CANDIDATES, _payload(match="null", impact_level="none", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "new"
    assert outcome.guard_note == GUARD_CONSTRAINT_HINT
    # **绝不匹配到不相干的基线**（当年被强改到「拖动本地文件到网盘窗口」）
    assert outcome.matched_target_id is None


def test_constraint_entity_with_modify_stays_changed():
    """模型判 `modify` + 约束词命中 → **仍是 changed**（护栏原意图保留）。

    **「仅提示」不等于「不管」**：模型的判定不受护栏影响，
    护栏只在旁边留一条提示。
    """
    entity = RequirementEntity(
        entity_type="function",
        name="登录失败次数上限",
        chapter_id=22,
        chapter_title="2.2 登录方式",
    )

    outcome = evaluate_entity(
        entity,
        CANDIDATES,
        _payload(match="modify", impact_level="low", matched_target_id=12),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "changed"
    assert outcome.matched_target_id == 12
    # **同样留提示**——「这条含约束词，建议人工确认」对 changed 行也有意义
    assert outcome.guard_note == GUARD_CONSTRAINT_HINT


def test_constraint_entity_with_depend_stays_affected():
    """模型判 `depend` + 约束词命中 → **仍是 affected**。"""
    entity = RequirementEntity(
        entity_type="function",
        name="登录失败次数上限",
        chapter_id=22,
        chapter_title="2.2 登录方式",
    )

    outcome = evaluate_entity(
        entity,
        CANDIDATES,
        _payload(match="depend", impact_level="medium", matched_target_id=13),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "affected"
    assert outcome.guard_note == GUARD_CONSTRAINT_HINT


def test_constraint_guard_no_longer_discards_when_candidates_empty():
    """候选清单为空时**不再按越界丢弃**（护栏不再需要兜底目标）。

    **当年**：候选为空 → 护栏要「强制改判」却找不到目标 → 按越界丢弃。
    **现在**：护栏不改判了，没有目标就不需要兜底 → **正常落库**。
    """
    entity = RequirementEntity(
        entity_type="function", name="登录失败次数限制", chapter_id=22
    )

    outcome = evaluate_entity(
        entity, [], _payload(match="null", impact_level="none", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "new"
    assert outcome.guard_note == GUARD_CONSTRAINT_HINT


def test_business_entity_null_stays_new():
    """没有约束词时 null 照常是新增（护栏不能把正常拒答也改判）。"""
    outcome = evaluate_entity(
        ENTITY, CANDIDATES, _payload(match="null", impact_level="none", matched_target_id=None)
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.category == "new"
    assert outcome.guard_note is None


# ---------------------------------------------------------------- L2 · 候选过滤（AC-379 / 380）
def test_ac_379_ops_candidate_removed():
    ops = make_candidate(
        target_type="function", target_id=20, name="数据库账号口令", description="运维配置"
    )

    kept, discarded = filter_candidates(ENTITY, [LOGIN, ops])

    # ① 该剔的确实剔了
    assert MATCH_CANDIDATE_OPS_SIDE in _codes(discarded)
    # ② 剔的是那条
    assert 20 in _target_ids(discarded)
    # ③ 业务候选还在
    assert [item.target_id for item in kept] == [12]
    assert 12 not in _target_ids(discarded)


def test_ac_379_ops_code_is_literal():
    assert MATCH_CANDIDATE_OPS_SIDE == "MATCH_CANDIDATE_OPS_SIDE"


def test_ops_entity_keeps_ops_candidate():
    """需求实体自己就是运维侧时**不剔除**——否则一条都匹配不上。"""
    ops_entity = RequirementEntity(
        entity_type="function", name="Session攻击防护", chapter_id=30
    )
    ops = make_candidate(
        target_type="function", target_id=20, name="Session攻击防护", description="运维侧"
    )

    kept, discarded = filter_candidates(ops_entity, [LOGIN, ops])

    assert [item.target_id for item in kept] == [12, 20]
    assert discarded == []


def test_ac_380_entry_candidate_downgraded():
    entry = make_candidate(
        target_type="function", target_id=18, name="收藏夹入口", description="页面入口"
    )
    collect = make_candidate(target_type="function", target_id=19, name="商品收藏")

    kept, discarded = filter_candidates(ENTITY, [entry, collect])

    # ① 该剔的确实剔了
    assert MATCH_CANDIDATE_ENTRY in _codes(discarded)
    # ② 剔的是那条
    assert 18 in _target_ids(discarded)
    # ③ 功能实体候选还在
    assert [item.target_id for item in kept] == [19]


def test_ac_380_entry_code_is_literal():
    assert MATCH_CANDIDATE_ENTRY == "MATCH_CANDIDATE_ENTRY"


def test_entry_candidates_kept_when_no_function_candidate():
    """全部候选都是入口类时保留（否则等于把候选清单清空）。"""
    entry_a = make_candidate(target_type="function", target_id=18, name="收藏夹入口")
    entry_b = make_candidate(target_type="function", target_id=19, name="收藏页面")

    kept, discarded = filter_candidates(ENTITY, [entry_a, entry_b])

    assert [item.target_id for item in kept] == [18, 19]
    assert discarded == []


def test_filter_candidates_is_deterministic():
    kept_a, _ = filter_candidates(ENTITY, [COLLECT, LOGIN])
    kept_b, _ = filter_candidates(ENTITY, [LOGIN, COLLECT])

    assert [item.target_id for item in kept_a] == [12, 13] == [
        item.target_id for item in kept_b
    ]


# ---------------------------------------------------------------- 低置信
def test_low_confidence_is_marked_not_discarded():
    outcome = evaluate_entity(ENTITY, CANDIDATES, _payload(confidence=0.5))

    assert isinstance(outcome, MatchOutcome)
    assert outcome.low_confidence is True
    assert outcome.guard_note == MATCH_LOW_CONFIDENCE
    assert MATCH_LOW_CONFIDENCE == "MATCH_LOW_CONFIDENCE"


def test_low_confidence_boundary_is_inclusive():
    """阈值 0.70：恰好 0.70 不算低置信（`<` 而不是 `<=`）。"""
    assert LOW_CONFIDENCE_THRESHOLD == Decimal("0.70")

    at_threshold = evaluate_entity(ENTITY, CANDIDATES, _payload(confidence=0.7))
    below = evaluate_entity(ENTITY, CANDIDATES, _payload(confidence=0.69))

    assert isinstance(at_threshold, MatchOutcome)
    assert at_threshold.low_confidence is False
    assert isinstance(below, MatchOutcome)
    assert below.low_confidence is True


def test_constraint_hint_and_low_confidence_notes_coexist():
    """约束词提示与低置信留痕**并存**（两条留痕用 `;` 连接）。"""
    entity = RequirementEntity(
        entity_type="function", name="登录失败次数上限", chapter_id=22
    )

    outcome = evaluate_entity(
        entity,
        CANDIDATES,
        _payload(match="null", impact_level="none", matched_target_id=None, confidence=0.4),
    )

    assert isinstance(outcome, MatchOutcome)
    assert outcome.guard_note == f"{GUARD_CONSTRAINT_HINT};{MATCH_LOW_CONFIDENCE}"


def test_confidence_out_of_range_is_bad_output():
    verdict = evaluate_entity(ENTITY, CANDIDATES, _payload(confidence=1.8))

    assert isinstance(verdict, DiscardRecord)
    assert verdict.code == MATCH_BAD_OUTPUT


# ---------------------------------------------------------------- 需求侧实体抽取
def test_extract_entities_strips_markers_and_skips_short_lines():
    chapters = [
        ChapterInput(
            chapter_id=1,
            title="2.1 登录",
            text="## 2.1 登录\n- 新增扫码登录能力\n1. 登录失败次数限制\nab\n",
        )
    ]

    names = [item.name for item in extract_entities(chapters)]

    assert names == ["新增扫码登录能力", "登录失败次数限制"]


def test_extract_entities_dedupes_across_chapters():
    """同一实体在多章出现只留一行，root 章节取首次出现（P1-5）。"""
    chapters = [
        ChapterInput(chapter_id=7, title="2.2 登录", text="登录失败次数限制"),
        ChapterInput(chapter_id=9, title="2.3 安全", text="登录失败次数限制"),
    ]

    entities = extract_entities(chapters)

    assert len(entities) == 1
    assert entities[0].chapter_id == 7
    assert entities[0].chapter_title == "2.2 登录"


def test_extract_entities_carries_diff_summary():
    chapters = [
        ChapterInput(
            chapter_id=3, title="2.4 支付", text="支持分期付款", diff_summary="+ 支持分期付款"
        )
    ]

    entity = extract_entities(chapters)[0]

    assert entity.diff_summary == "+ 支持分期付款"
    assert entity.excerpt == "支持分期付款"


def test_normalize_entity_name_handles_numbering():
    assert normalize_entity_name("2.1.3 支持扫码登录") == "支持扫码登录"
    assert normalize_entity_name("（2）支持扫码登录") == "支持扫码登录"
    assert normalize_entity_name("三、支持扫码登录") == "支持扫码登录"
    # 纯数字不是编号时不误伤：'3 次锁定' 前面没有分隔符要求时保持原样
    assert normalize_entity_name("连续 3 次锁定账号") == "连续 3 次锁定账号"


# ---------------------------------------------------------------- 候选装配（DB）
def test_build_candidates_from_db(db):
    admin = make_user(db)
    project = make_project(db)
    auth = make_function(
        db,
        project,
        admin,
        module_name="认证模块",
        function_name="账号密码登录",
        point_name="扫码登录按钮",
    )
    auth["function"].description = "用户名/密码登录"
    auth["function"].constraints = "连续输错 5 次锁定"
    auth["function"].source_chapter_title = "2.1 账号体系"
    auth["point"].description = "扫码入口"
    auth["point"].source_chapter_id = 9001
    ops = make_function(
        db, project, admin, module_name="运维模块", function_name="数据库账号口令"
    )
    db.flush()

    candidates = build_candidates(db, project_id=project.id)
    by_key = {(item.target_type, item.target_id): item for item in candidates}

    function_candidate = by_key[("function", auth["function"].id)]
    assert function_candidate.module_name == "认证模块"
    assert function_candidate.function_name == ""
    assert function_candidate.source_chapter == "2.1 账号体系"
    # 结构化字段优先于 description（12.7 口径）
    assert function_candidate.description == "连续输错 5 次锁定"

    point_candidate = by_key[("feature_point", auth["point"].id)]
    assert point_candidate.function_name == "账号密码登录"
    assert point_candidate.module_name == "认证模块"
    assert point_candidate.source_chapter == "章节 #9001"
    assert point_candidate.is_entry is True  # 「扫码登录按钮」

    ops_candidate = by_key[("function", ops["function"].id)]
    assert ops_candidate.is_ops_side is True


def test_build_candidates_is_sorted(db):
    admin = make_user(db)
    project = make_project(db)
    make_function(
        db, project, admin, module_name="模块甲", function_name="功能甲", point_name="点甲"
    )
    db.flush()

    candidates = build_candidates(db, project_id=project.id)

    keys = [(item.target_type, item.target_id) for item in candidates]
    assert keys == sorted(keys)


# ---------------------------------------------------------------- 编排（MockProvider）
def _run(entities, candidates=CANDIDATES, queue=None, **kwargs):
    provider = MockProvider(queue=queue)
    return provider, run_match(
        provider=provider,
        entities=entities,
        candidates=candidates,
        system_prompt="[MATCH_SYSTEM] 你是测试基线匹配助手。",
        user_prompt="[MATCH_USER] 请判断。",
        **kwargs,
    )


def test_run_match_default_mock_is_new():
    """Mock 默认判新增：不加 MATCH 分支时这里会全被护栏丢弃（F20 的回归防线）。"""
    provider, result = _run([ENTITY])

    assert len(provider.calls) == 1
    assert len(result.outcomes) == 1
    assert result.outcomes[0].category == "new"
    assert result.discarded == []


def test_run_match_with_modify_queue():
    queue = [json.dumps(_payload(match="modify"))]

    _, result = _run([ENTITY], queue=queue)

    assert result.outcomes[0].category == "changed"
    assert result.stats["match_changed_count"] == 1


def test_run_match_bad_json_only_drops_that_entity():
    """单实体失败只丢该条，其余继续（plan §5.3）。"""
    queue = ["这不是 JSON", json.dumps(_payload(match="depend", matched_target_id=13))]

    _, result = _run([ENTITY, ENTITY], queue=queue)
    # 注意：两个实体同名——真实链路不会这样用；这里只为验证「坏一条不拖垮整轮」
    assert len(result.outcomes) == 1
    assert result.outcomes[0].category == "affected"
    assert [item.code for item in result.discarded] == [MATCH_BAD_OUTPUT]


def test_run_match_caps_entities_at_100():
    entities = [
        RequirementEntity(entity_type="function", name=f"实体{i:03d}", chapter_id=1)
        for i in range(MAX_ENTITIES + 1)
    ]

    provider, result = _run(entities)

    assert len(provider.calls) == MAX_ENTITIES
    assert result.stats["match_entity_count"] == MAX_ENTITIES
    assert result.stats["match_entity_truncated"] is True


def test_run_match_stats_counts_categories():
    queue = [
        json.dumps(_payload(match="modify")),
        json.dumps(_payload(match="depend", matched_target_id=13)),
        json.dumps(
            _payload(match="null", impact_level="none", matched_target_id=None)
        ),
    ]
    entities = [
        RequirementEntity(entity_type="function", name=f"实体{i}", chapter_id=1)
        for i in range(3)
    ]

    _, result = _run(entities, queue=queue)

    assert result.stats["match_new_count"] == 1
    assert result.stats["match_changed_count"] == 1
    assert result.stats["match_affected_count"] == 1
    assert result.stats["match_candidate_count"] == 2
    assert result.stats["match_discarded_count"] == 0


def test_run_match_does_not_write_run_log(db):
    """**15.5 期 T256.1 · P0-3 修正**：`run_match` **不再**写留痕。

    留痕从 `run_match` **上移到 `execute_match_run`**——因为语义补全
    （T256.2）发生在 `run_match` **返回之后**，留痕若还在 `run_match` 里写，
    那次补全调用就**进不了 `call_count`**（差值天然含「匹配 N 次 + 补全 1 次」）。

    **spec §7.1 #3 登记的测试改写**：本用例由
    `test_run_match_writes_run_log` 改名而来——语义从「写了留痕」
    翻转为「**不写**留痕」。配套的新用例
    `test_execute_match_run_writes_run_log`（在 `test_match_semantic.py`）
    断言「`execute_match_run` 在补全之后写**一条**留痕」。
    """
    provider = MockProvider()
    run_match(
        provider=provider,
        entities=[ENTITY],
        candidates=CANDIDATES,
        system_prompt="[MATCH_SYSTEM] 你是测试基线匹配助手。",
        user_prompt="[MATCH_USER] 请判断。",
    )

    row = db.scalar(
        select(LLMRunLog).where(LLMRunLog.task_type == MATCH_RUN_LOG_TASK_TYPE)
    )

    assert row is None, "run_match 不该再写留痕（留痕上移到 execute_match_run）"


def test_run_match_progress_callback_reports_each_entity():
    seen = []
    entities = [
        RequirementEntity(entity_type="function", name=f"实体{i}", chapter_id=1)
        for i in range(3)
    ]

    _run(entities, progress_callback=lambda done, total: seen.append((done, total)))

    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_candidates_filtered_per_entity_before_call():
    """AC-379 的编排层证据：运维侧候选在**调模型之前**被剔除并留痕。"""
    ops = make_candidate(target_type="function", target_id=30, name="数据库口令")
    provider = MockProvider()

    run_match(
        provider=provider,
        entities=[ENTITY],
        candidates=[LOGIN, ops],
        system_prompt="[MATCH_SYSTEM] 你是测试基线匹配助手。",
        user_prompt="[MATCH_USER] 请判断。",
    )

    prompt = provider.calls[0].user
    assert "数据库口令" not in prompt
    assert "账号密码登录" in prompt


def test_match_candidate_type_is_used():
    """候选排序键与过滤函数共用同一个类型，避免出现两套候选结构。"""
    assert isinstance(LOGIN, MatchCandidate)
