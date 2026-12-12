"""丢弃明细落 `stats`（15 期 T241 · Tab ③ 的数据源）。

**为什么单独一个文件**：T234 只把「丢弃条数」写进 `stats`，Tab ③ 只能显示
「丢了 N 条」，看不到「哪条、为什么丢」——可解释性等于没有。T241 把
`DiscardRecord.to_dict()` 逐条落进 `stats.match_discarded`，本文件守住三件事：

1. **明细真的落了**（码 / 实体名 / 原因三字段齐）；
2. **候选侧剔除与判定侧丢弃都在**（两条产生路径都覆盖）；
3. **上限截断有留痕**（`match_discarded_truncated`），避免 `stats` JSON 列被撑爆。

不改既有断言：`test_matcher_guards.py` 的 `match_discarded_count` 口径不变。
"""

import json

from app.incremental import matcher
from app.incremental.match_prompt import RequirementEntity, make_candidate
from app.incremental.matcher import (
    MATCH_CANDIDATE_OPS_SIDE,
    MATCH_TARGET_OUT_OF_CANDIDATES,
    run_match,
)
from app.llm.mock import MockProvider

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


def test_candidate_side_discards_are_persisted_too():
    """候选侧剔除（运维侧词）也进明细——两条产生路径都要覆盖。"""
    result = _run([_response()], candidates=[OPS_SIDE, LOGIN])

    codes = [item["code"] for item in result.stats["match_discarded"]]
    assert MATCH_CANDIDATE_OPS_SIDE in codes
    ops_detail = next(
        item for item in result.stats["match_discarded"] if item["code"] == MATCH_CANDIDATE_OPS_SIDE
    )
    assert ops_detail["entity_name"] == "扫码登录"
    assert ops_detail["target_id"] == 99
    # 正常命中不受影响
    assert len(result.outcomes) == 1


def test_no_discard_yields_empty_detail_list():
    """没有丢弃时明细是空列表，不是缺键（前端不用判空键）。"""
    result = _run([_response()])

    assert result.stats["match_discarded_count"] == 0
    assert result.stats["match_discarded"] == []
    assert result.stats["match_discarded_truncated"] is False


def test_discarded_details_are_capped_with_truncation_flag():
    """超过上限 → 明细截断到上限条数，并置 `match_discarded_truncated=True`。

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

    assert result.stats["match_discarded_count"] == len(entities) * len(ops_candidates)
    assert len(result.stats["match_discarded"]) == matcher.MAX_DISCARDED_DETAILS
    assert result.stats["match_discarded_truncated"] is True
