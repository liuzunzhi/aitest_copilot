"""AC-283 / AC-284 / AC-285 / AC-289 · 落库前的三条防呆 + 截图场景 golden。

**这个文件锁的是 12.10 期的最后一道防线**：模型即使无视了 Prompt 的硬约束，
也不能把「无依据的匹配」写进结论表。

事故原型（分析记录 #23265）：清单只有 1 条目标「用户扫码登录」，
6 个无关章节（断点续传 / 完整性校验 / 文件下载 / 短信验证码登录 / 登录失败次数限制 / 变更概述）
全部被判给这同一个目标，理由逐条写着「章节未涉及……因此该功能未发生变更」。

三条规则（顺序与 `plan.md` §2.4 一致）：

1. `relation` 为 `unrelated` / `none` → 丢弃 `INCREMENTAL_MATCH_UNRELATED`；
2. `unchanged` / `affected` 且理由命中否定词 → 丢弃 `INCREMENTAL_MATCH_UNRELATED`；
3. 给了 `evidence` 却不是章节正文子串 → 丢弃 `INCREMENTAL_MATCH_EVIDENCE_INVALID`。

全部走 `MockProvider`，**不产生任何真实网络请求**。
"""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.engine import (
    EVIDENCE_INVALID,
    NEGATION_MARKERS,
    OUT_OF_BASELINE,
    UNRELATED_DROPPED,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalConclusion
from tests.incremental import helpers as H

TARGET_NAME = "用户扫码登录"

# 事故现场那 6 个章节（正文与目标名 / 描述无关）
INCIDENT_CHAPTERS = [
    ("1. 变更概述", "本次迭代包含用户登录主线的体验优化。"),
    ("2.1 断点续传", "文件上传新增断点续传能力，单个文件上限 100MB。"),
    ("2.2 完整性校验", "上传完成后对文件做摘要完整性校验。"),
    ("3. 文件下载", "支持区间下载，并保留下载记录。"),
    ("4.1 短信验证码登录", "登录功能新增短信验证码登录方式。"),
    ("4.2 登录失败次数限制", "账号密码连续失败后触发锁定限制。"),
]

INCIDENT_RATIONALE = "章节未涉及用户扫码登录功能，因此该功能未发生变更。"


def _chain(db: Session, *, chapters=None):
    """建链路，并把基线目标命名为事故里的「用户扫码登录」。"""
    chain = H.build_chain(db, chapters=chapters or [("2.1 断点续传", "文件上传新增断点续传能力。")], with_function=False)
    chain["structure"] = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="登录模块",
        function_name=TARGET_NAME,
    )
    chain["function_id"] = chain["structure"]["function"].id
    return chain


def _analyze(client: TestClient, chain: dict, provider, payloads: list[dict]) -> dict:
    """把 `payloads` 依次喂给每一章，返回分析记录的响应体。"""
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps(payload) for payload in payloads]
    response = client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _conclusion(
    chain: dict,
    *,
    label_type: str = "unchanged",
    rationale: str | None = "正文对登录流程有修改。",
    relation: str | None = None,
    evidence: str | None = None,
) -> dict:
    payload = {
        "conclusions": [
            {
                "target_type": "function",
                "target_id": chain["function_id"],
                "label_type": label_type,
                "confidence": 0.95,
                "rationale": rationale,
            }
        ]
    }
    item = payload["conclusions"][0]
    if relation is not None:
        item["relation"] = relation
    if evidence is not None:
        item["evidence"] = evidence
    return payload


# ---------------------------------------------------------------- AC-283


@pytest.mark.parametrize("relation", ["unrelated", "none"])
def test_ac_283_unrelated_relation_is_dropped(client, db, provider, relation):
    """模型自己声明无关 → 不落库，进丢弃明细。"""
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [_conclusion(chain, label_type="changed", rationale="新增短信验证码登录。", relation=relation)],
    )

    assert body["stats"]["conclusion_count"] == 0
    assert body["stats"]["discarded_count"] == 1
    assert body["stats"]["discarded"][0]["code"] == UNRELATED_DROPPED
    assert db.scalars(
        select(IncrementalConclusion).where(
            IncrementalConclusion.analysis_id == body["id"]
        )
    ).all() == []


def test_ac_283_missing_relation_is_treated_as_related(client, db, provider):
    """旧模板 / 既有调用不返回 relation → 视为 related，不因缺字段丢弃。"""
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [_conclusion(chain, label_type="changed", rationale="登录流程新增短信验证码。")],
    )

    assert body["stats"]["conclusion_count"] == 1
    assert body["stats"]["discarded_count"] == 0


# ---------------------------------------------------------------- AC-284


@pytest.mark.parametrize("marker", NEGATION_MARKERS)
@pytest.mark.parametrize("label_type", ["unchanged", "affected"])
def test_ac_284_negated_rationale_is_dropped(client, db, provider, marker, label_type):
    """「没提到」不是结论：命中任一否定词就丢弃（8 个词 × 2 个标签全覆盖）。"""
    chain = _chain(db)
    rationale = f"本章{marker}该功能，因此给出{label_type}结论。"

    body = _analyze(client, chain, provider, [_conclusion(chain, label_type=label_type, rationale=rationale)])

    assert body["stats"]["conclusion_count"] == 0
    assert body["stats"]["discarded_count"] == 1
    assert body["stats"]["discarded"][0]["code"] == UNRELATED_DROPPED


def test_ac_284_changed_with_negation_wording_is_kept(client, db, provider):
    """`changed` 不适用否定词规则——「原本未涉及该逻辑，本次新增」是合法理由。"""
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [
            _conclusion(
                chain,
                label_type="changed",
                rationale="基线原本未涉及该能力，本次新增断点续传。",
            )
        ],
    )

    assert body["stats"]["conclusion_count"] == 1
    assert body["stats"]["discarded_count"] == 0


def test_ac_284_positive_rationale_is_kept(client, db, provider):
    """正常理由（明确描述改动）不能被误杀。"""
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [_conclusion(chain, label_type="unchanged", rationale="章节明确说明扫码登录流程保持不变。")],
    )

    assert body["stats"]["conclusion_count"] == 1


# ---------------------------------------------------------------- AC-285


def test_ac_285_evidence_not_in_chapter_is_dropped(client, db, provider):
    """引文对不上章节原文 = 编造，丢弃（换行 / 反复空白先归一）。"""
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [
            _conclusion(
                chain,
                label_type="changed",
                rationale="新增断点续传。",
                evidence="这句话在章节正文里根本不存在。",
            )
        ],
    )

    assert body["stats"]["conclusion_count"] == 0
    assert body["stats"]["discarded"][0]["code"] == EVIDENCE_INVALID


def test_ac_285_evidence_with_whitespace_difference_is_kept(client, db, provider):
    """引文与正文只差换行 / 多空格时不能被误杀。"""
    chain = _chain(db, chapters=[("2.1 断点续传", "文件上传新增断点续传能力，\n单个文件上限 100MB。")])

    body = _analyze(
        client,
        chain,
        provider,
        [
            _conclusion(
                chain,
                label_type="changed",
                rationale="新增断点续传能力。",
                evidence="文件上传新增断点续传能力， 单个文件上限 100MB。",
            )
        ],
    )

    assert body["stats"]["conclusion_count"] == 1


def test_ac_285_evidence_absent_is_kept(client, db, provider):
    """没给 evidence 不构成丢弃理由（兼容旧模板）。"""
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [_conclusion(chain, label_type="changed", rationale="新增断点续传。")],
    )

    assert body["stats"]["conclusion_count"] == 1


# ---------------------------------------------------------------- 判定顺序


def test_out_of_baseline_still_wins_over_guards(client, db, provider):
    """越界判定仍是第一顺位：越界 + relation=unrelated 必须报 OUT_OF_BASELINE。"""
    chain = _chain(db)
    payload = {
        "conclusions": [
            {
                "target_type": "function",
                "target_id": 999999,
                "label_type": "unchanged",
                "confidence": 0.9,
                "rationale": INCIDENT_RATIONALE,
                "relation": "unrelated",
            }
        ]
    }

    body = _analyze(client, chain, provider, [payload])

    assert body["stats"]["discarded"][0]["code"] == OUT_OF_BASELINE


def test_new_label_still_wins_over_guards(client, db, provider):
    """`new` 判定仍在三条防呆之前：new + 否定式理由必须进草稿，而不是被防呆丢弃。

    13 期 T191 起 `new` 不再丢弃（改落草稿表），但**顺序不变**：
    若三条防呆跑在 new 判定之前，这条会变成 `INCREMENTAL_MATCH_UNRELATED`
    且草稿表为空——本用例同时锁住这两点。
    """
    chain = _chain(db)

    body = _analyze(
        client,
        chain,
        provider,
        [_conclusion(chain, label_type="new", rationale=INCIDENT_RATIONALE)],
    )

    assert body["stats"]["dropped_new_count"] == 0
    assert body["stats"]["discarded"] == []
    assert (
        db.scalar(
            select(IncrementalConclusion).where(
                IncrementalConclusion.analysis_id == body["id"]
            )
        )
        is None
    )

    draft = db.scalar(
        select(BaselineNewDraft).where(BaselineNewDraft.analysis_id == body["id"])
    )
    assert draft is not None
    assert draft.label_type == "new"
    assert draft.suspected_target_id == chain["function_id"]


# ---------------------------------------------------------------- AC-289


def test_ac_289_incident_replay_yields_zero_conclusions(client, db, provider):
    """golden：1 条目标 + 6 个无关章节 + 6 条「未涉及…未变更」→ 落库 0、丢弃 6。

    **这条就是 12.10 期要修的 BUG 本身**。任何人把防呆删掉 / 放宽，这里必红。
    """
    chain = _chain(db, chapters=INCIDENT_CHAPTERS)
    payloads = [
        _conclusion(chain, label_type="unchanged", rationale=INCIDENT_RATIONALE)
        for _ in INCIDENT_CHAPTERS
    ]

    body = _analyze(client, chain, provider, payloads)

    assert body["stats"]["chapter_count"] == 6
    assert body["stats"]["conclusion_count"] == 0, "6 个无关章节一条都不许落库"
    assert body["stats"]["discarded_count"] == 6
    assert {item["code"] for item in body["stats"]["discarded"]} == {UNRELATED_DROPPED}
    assert {item["chapter_id"] for item in body["stats"]["discarded"]} == {
        chapter.id for chapter in chain["chapters"]
    }

    rows = db.scalars(
        select(IncrementalConclusion).where(
            IncrementalConclusion.analysis_id == body["id"]
        )
    ).all()
    assert rows == []


def test_ac_289_incident_replay_is_deterministic(client, db, provider):
    """同一输入连跑两次，数字必须完全一致（防「靠随机碰巧过」）。"""
    chain = _chain(db, chapters=INCIDENT_CHAPTERS)
    payloads = [
        _conclusion(chain, label_type="unchanged", rationale=INCIDENT_RATIONALE)
        for _ in INCIDENT_CHAPTERS
    ]

    first = _analyze(client, chain, provider, payloads)
    second = _analyze(client, chain, provider, payloads)

    assert first["stats"]["conclusion_count"] == second["stats"]["conclusion_count"] == 0
    assert first["stats"]["discarded_count"] == second["stats"]["discarded_count"] == 6
