"""丢弃明细落 `stats`（15 期 T241 · Tab ③ 的数据源；16 期 T278 拆两类）。

**为什么单独一个文件**：T234 只把「丢弃条数」写进 `stats`，Tab ③ 只能显示
「丢了 N 条」，看不到「哪条、为什么丢」——可解释性等于没有。T241 把
`DiscardRecord.to_dict()` 逐条落进 `stats.match_discarded`。

**16 期 T278（AC-477 / R18）**：`match_discarded` 语义收窄为**实体丢弃**（真失败），
候选侧剔除（正常过滤）另落 `stats.match_filtered`，两类**各带计数与截断标记**、
**互不串味**；详情接口读时给两张新表顺带补 `target_name`（AC-466 的后端半边）。

本文件守住四件事：

1. **实体丢弃明细真的落了**（码 / 实体名 / 原因三字段齐）；
2. **候选剔除落 `match_filtered`**，不再混进 `match_discarded`；
3. **两类各有上限截断留痕**（`match_discarded_truncated` / `match_filtered_truncated`）；
4. **读侧补名**：新链路 `target_name` 被补上（查不到留 None），且不写回库。

不改既有断言：`test_matcher_guards.py` 的 `match_discarded_count` 口径不变。
"""

import json

from app.incremental import matcher, service
from app.incremental.match_prompt import RequirementEntity, make_candidate
from app.incremental.matcher import (
    MATCH_CANDIDATE_OPS_SIDE,
    MATCH_TARGET_OUT_OF_CANDIDATES,
    run_match,
)
from app.llm.mock import MockProvider
from app.models.incremental import IncrementalAnalysis
from tests.incremental import helpers as H

LOGIN = make_candidate(
    target_type="function",
    target_id=12,
    name="账号密码登录",
    description="用户名/密码登录",
    module_name="认证模块",
)
OPS_SIDE = make_candidate(
    target_type="function",
    target_id=99,
    name="数据库账号口令",
    description="运维侧的口令管理",
    module_name="运维模块",
)

ENTITY = RequirementEntity(
    entity_type="function",
    name="扫码登录",
    chapter_id=22,
    chapter_title="2.2 登录方式",
    excerpt="新增扫码登录入口。",
    diff_summary="+ 新增扫码登录入口",
)


def _response(**overrides) -> str:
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
    return json.dumps(payload, ensure_ascii=False)


def _run(queue: list[str], entities=None, candidates=None):
    return run_match(
        provider=MockProvider(queue=queue),
        entities=entities or [ENTITY],
        candidates=candidates or [LOGIN],
        system_prompt="[MATCH_SYSTEM] 输出 JSON",
        user_prompt="[MATCH_USER] 实体与候选",
    )


# ---------------------------------------------------------------- 明细落库


def test_discarded_detail_is_persisted_in_stats():
    """越界丢弃 → 明细含码 / 实体名 / 原因（三段式）。"""
    result = _run([_response(matched_target_id=999)])

    # ① 计数与明细行数一致
    assert result.stats["match_discarded_count"] == 1
    assert len(result.stats["match_discarded"]) == 1
    # ② 丢的是那条：码 + 实体名 + 原因都在
    detail = result.stats["match_discarded"][0]
    assert detail["code"] == MATCH_TARGET_OUT_OF_CANDIDATES
    assert detail["entity_name"] == "扫码登录"
    assert detail["target_id"] == 999
    assert detail["reason"]
    # ③ 不该丢的没丢
    assert result.outcomes == []
    assert result.stats["match_discarded_truncated"] is False
    # ④ 候选剔除那类是空的
    assert result.stats["match_filtered_count"] == 0
    assert result.stats["match_filtered"] == []
    assert result.stats["match_filtered_truncated"] is False


def test_candidate_filter_discards_go_to_match_filtered():
    """候选侧剔除（运维侧词）落 `match_filtered`，**不再**进 `match_discarded`。"""
    result = _run([_response()], candidates=[OPS_SIDE, LOGIN])

    assert result.stats["match_filtered_count"] == 1
    assert len(result.stats["match_filtered"]) == 1
    detail = result.stats["match_filtered"][0]
    assert detail["code"] == MATCH_CANDIDATE_OPS_SIDE
    assert detail["entity_name"] == "扫码登录"
    assert detail["target_id"] == 99
    assert detail["reason"]
    assert result.stats["match_filtered_truncated"] is False
    # 实体丢弃那类是空的（互不串味）
    assert result.stats["match_discarded_count"] == 0
    assert result.stats["match_discarded"] == []
    # 正常命中不受影响
    assert len(result.outcomes) == 1


def test_no_discard_yields_empty_detail_list():
    """没有丢弃时明细是空列表，不是缺键（前端不用判空键）。"""
    result = _run([_response()])

    assert result.stats["match_discarded_count"] == 0
    assert result.stats["match_discarded"] == []
    assert result.stats["match_discarded_truncated"] is False
    assert result.stats["match_filtered_count"] == 0
    assert result.stats["match_filtered"] == []
    assert result.stats["match_filtered_truncated"] is False


def test_filtered_details_are_capped_with_truncation_flag():
    """超过上限 → 候选剔除明细截断到上限条数，并置 `match_filtered_truncated=True`。

    **用候选侧剔除来堆数量**：实体上限 100，单实体判定丢弃最多 100 条；
    每条实体剔除 3 个运维侧候选 → 100 × 3 = 300 条，稳定超过上限。
    """
    ops_candidates = [
        make_candidate(
            target_type="function",
            target_id=100 + index,
            name=f"数据库口令 {index}",
            description="运维侧的口令管理",
            module_name="运维模块",
        )
        for index in range(3)
    ]
    entities = [
        RequirementEntity(
            entity_type="function",
            name=f"扫码登录 {index}",
            chapter_id=22,
            chapter_title="2.2 登录方式",
            excerpt=f"第 {index} 条需求。",
        )
        for index in range(matcher.MAX_ENTITIES)
    ]
    result = _run(
        [_response()] * len(entities),
        entities=entities,
        candidates=[*ops_candidates, LOGIN],
    )

    assert result.stats["match_filtered_count"] == len(entities) * len(ops_candidates)
    assert len(result.stats["match_filtered"]) == matcher.MAX_DISCARDED_DETAILS
    assert result.stats["match_filtered_truncated"] is True
    # 实体丢弃那类不受牵连
    assert result.stats["match_discarded_count"] == 0
    assert result.stats["match_discarded"] == []
    assert result.stats["match_discarded_truncated"] is False


# ---------------------------------------------------------------- AC-477 两类分离


def test_ac_477_two_classes_are_strictly_separated():
    """同一轮里既有候选剔除又有实体丢弃 → 两类各进各的列表、各带计数。"""
    result = _run([_response(matched_target_id=999)], candidates=[OPS_SIDE, LOGIN])

    # 实体丢弃：只含越界那条
    assert result.stats["match_discarded_count"] == 1
    assert [item["code"] for item in result.stats["match_discarded"]] == [
        MATCH_TARGET_OUT_OF_CANDIDATES
    ]
    # 候选剔除：只含运维侧那条
    assert result.stats["match_filtered_count"] == 1
    assert [item["code"] for item in result.stats["match_filtered"]] == [
        MATCH_CANDIDATE_OPS_SIDE
    ]
    # 互不串味：两类码集合不相交
    discarded_codes = {item["code"] for item in result.stats["match_discarded"]}
    filtered_codes = {item["code"] for item in result.stats["match_filtered"]}
    assert discarded_codes.isdisjoint(filtered_codes)
    # 各自计数之和 = 原合计（不丢不重）
    assert (
        result.stats["match_discarded_count"] + result.stats["match_filtered_count"]
        == len(result.discarded)
    )
    assert result.outcomes == []


def test_ac_477_filtered_rows_carry_same_detail_fields():
    """`match_filtered` 的行与 `match_discarded` 同构（前端可共用一套渲染）。"""
    result = _run([_response()], candidates=[OPS_SIDE, LOGIN])

    row = result.stats["match_filtered"][0]
    assert set(row) == {
        "code",
        "entity_type",
        "entity_name",
        "target_type",
        "target_id",
        "reason",
    }


# ---------------------------------------------------------------- AC-466 读侧补名


def test_ac_466_new_chain_lists_get_target_name(db):
    """详情读侧：`match_discarded` 与 `match_filtered` 的目标名都被补上（查不到留 None）。"""
    chain = H.build_chain(db)
    function_id = chain["structure"]["function"].id
    analysis = H.make_analysis(db, chain)
    analysis.stats = {
        "match_discarded": [
            {
                "code": MATCH_TARGET_OUT_OF_CANDIDATES,
                "entity_type": "function",
                "entity_name": "扫码登录",
                "target_type": "function",
                "target_id": function_id,
                "reason": "目标不在候选清单内",
            },
            {
                "code": MATCH_TARGET_OUT_OF_CANDIDATES,
                "entity_type": "function",
                "entity_name": "扫码登录",
                "target_type": "function",
                "target_id": 999999,
                "reason": "目标不存在",
            },
        ],
        "match_filtered": [
            {
                "code": MATCH_CANDIDATE_OPS_SIDE,
                "entity_type": "function",
                "entity_name": "扫码登录",
                "target_type": "function",
                "target_id": function_id,
                "reason": "同名不同域",
            }
        ],
    }
    db.flush()

    detail = service.get_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis.id
    )

    discarded = detail["stats"]["match_discarded"]
    assert discarded[0]["target_name"] == "下单"
    assert discarded[1]["target_name"] is None
    assert detail["stats"]["match_filtered"][0]["target_name"] == "下单"


def test_ac_466_new_chain_target_name_is_not_written_back(db):
    """名字是读时注入，**不落库**：库里 `match_*` 明细不能有 `target_name`。"""
    chain = H.build_chain(db)
    function_id = chain["structure"]["function"].id
    analysis = H.make_analysis(db, chain)
    analysis.stats = {
        "match_discarded": [
            {
                "code": MATCH_TARGET_OUT_OF_CANDIDATES,
                "entity_type": "function",
                "entity_name": "扫码登录",
                "target_type": "function",
                "target_id": function_id,
                "reason": "目标不在候选清单内",
            }
        ],
        "match_filtered": [
            {
                "code": MATCH_CANDIDATE_OPS_SIDE,
                "entity_type": "function",
                "entity_name": "扫码登录",
                "target_type": "function",
                "target_id": function_id,
                "reason": "同名不同域",
            }
        ],
    }
    db.flush()

    service.get_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis.id
    )

    stored = db.get(IncrementalAnalysis, analysis.id).stats
    assert all("target_name" not in row for row in stored["match_discarded"])
    assert all("target_name" not in row for row in stored["match_filtered"])
