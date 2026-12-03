"""AC-286 / AC-287 / AC-288 · 结论与丢弃明细的目标名（后端联表，读时注入）。

**为什么必须有**：用户截图里【目标】列显示 `功能 #10096`，看不出是「用户扫码登录」。
名字由后端补（`plan.md` §3.3 的四条理由），且**不落库**——
目标后来改名 / 被删时，历史记录不该被冻在旧名字上。

三条断言：

- AC-286：`GET /conclusions` 的每项都有 `target_name`，值等于基线里的当前名称；
- AC-287：目标被删除后返回 `null`（接口仍 200，不报错）；
- AC-288：详情 `stats.discarded[]` 也有 `target_name`，且**没有写回数据库**。

全部走 `MockProvider`，**不产生任何真实网络请求**。
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.baseline import BaselineFunction
from app.models.incremental import IncrementalAnalysis
from tests.incremental import helpers as H

TARGET_NAME = "用户扫码登录"


def _chain(db: Session):
    """1 个模块 + 1 个功能 + 1 个功能点（索引共 2 条可对照目标）。"""
    chain = H.build_chain(
        db,
        chapters=[
            ("4.1 短信验证码登录", "登录功能新增短信验证码登录方式。"),
            ("4.2 登录失败次数限制", "账号密码连续失败后触发锁定限制。"),
            ("4.3 账号注销", "新增账号注销入口。"),
        ],
        with_function=False,
    )
    structure = H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="登录模块",
        function_name=TARGET_NAME,
        point_name="二维码入口",
    )
    chain["structure"] = structure
    chain["function_id"] = structure["function"].id
    return chain


def _run(client: TestClient, chain: dict, provider, per_chapter: list[dict]) -> dict:
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps(payload) for payload in per_chapter]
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


def _mixed_payloads(chain: dict) -> list[dict]:
    """三章：一条正常结论 + 一条防呆丢弃（目标存在，用于验 `target_name`）+ 一条越界丢弃。

    第二章原为 `new` 丢弃；13 期 T191 起 `new` 改落草稿表、不再进 `discarded`，
    这里换成「未涉及」理由触发的 `INCREMENTAL_MATCH_UNRELATED`——
    目标仍是**真实存在**的功能，AC-288「已知目标出名字」的覆盖不变。
    """
    return [
        {
            "conclusions": [
                {
                    "target_type": "function",
                    "target_id": chain["function_id"],
                    "label_type": "changed",
                    "confidence": 0.9,
                    "rationale": "新增短信验证码登录方式。",
                }
            ]
        },
        {
            "conclusions": [
                {
                    "target_type": "function",
                    "target_id": chain["function_id"],
                    "label_type": "unchanged",
                    "confidence": 0.8,
                    "rationale": "章节未涉及账号注销能力。",
                }
            ]
        },
        {
            "conclusions": [
                {
                    "target_type": "function",
                    "target_id": 999999,
                    "label_type": "changed",
                    "confidence": 0.7,
                    "rationale": "不存在的目标。",
                }
            ]
        },
    ]


# ---------------------------------------------------------------- AC-286


def test_ac_286_conclusions_carry_target_name(client, db, provider):
    """结论列表每项有 target_name，等于基线里的当前名称。"""
    chain = _chain(db)
    body = _run(client, chain, provider, _mixed_payloads(chain))
    headers = H.login(client, chain["admin"])

    listing = client.get(
        H.ANALYSES.format(project_id=chain["project"].id)
        + f"/{body['id']}/conclusions",
        headers=headers,
    )

    assert listing.status_code == 200, listing.text
    items = listing.json()["items"]
    assert len(items) == 1
    assert items[0]["target_id"] == chain["function_id"]
    assert items[0]["target_name"] == TARGET_NAME


def test_ac_286_feature_point_also_gets_name(client, db, provider):
    """功能点同样出名字（不只是功能）。"""
    chain = _chain(db)
    point_id = chain["structure"]["point"].id
    payloads = [
        {
            "conclusions": [
                {
                    "target_type": "feature_point",
                    "target_id": point_id,
                    "label_type": "changed",
                    "confidence": 0.9,
                    "rationale": "二维码入口新增刷新。",
                }
            ]
        }
    ]
    body = _run(client, chain, provider, payloads)
    headers = H.login(client, chain["admin"])

    items = client.get(
        H.ANALYSES.format(project_id=chain["project"].id)
        + f"/{body['id']}/conclusions",
        headers=headers,
    ).json()["items"]

    assert items[0]["target_name"] == "二维码入口"


# ---------------------------------------------------------------- AC-287


def test_ac_287_deleted_target_returns_null_name(client, db, provider):
    """目标被删除 → `target_name` 为 null，接口仍 200，前端回退成 `功能 #id`。"""
    chain = _chain(db)
    body = _run(client, chain, provider, _mixed_payloads(chain))
    headers = H.login(client, chain["admin"])

    # 先删功能点（FK 指向功能），再删功能——库里确实存在「目标被删、结论留着」的历史
    db.delete(chain["structure"]["point"])
    db.flush()
    db.delete(db.get(BaselineFunction, chain["function_id"]))
    db.flush()

    listing = client.get(
        H.ANALYSES.format(project_id=chain["project"].id)
        + f"/{body['id']}/conclusions",
        headers=headers,
    )

    assert listing.status_code == 200, listing.text
    assert listing.json()["items"][0]["target_name"] is None


# ---------------------------------------------------------------- AC-288


def test_ac_288_discarded_rows_carry_target_name(client, db, provider):
    """详情里的丢弃明细：存在的目标出名字，越界 id 为 null。"""
    chain = _chain(db)
    body = _run(client, chain, provider, _mixed_payloads(chain))
    headers = H.login(client, chain["admin"])

    detail = client.get(
        H.ANALYSES.format(project_id=chain["project"].id) + f"/{body['id']}",
        headers=headers,
    )

    assert detail.status_code == 200, detail.text
    discarded = detail.json()["stats"]["discarded"]
    assert len(discarded) == 2
    by_target = {row["target_id"]: row for row in discarded}
    assert by_target[chain["function_id"]]["target_name"] == TARGET_NAME
    assert by_target[999999]["target_name"] is None


def test_ac_288_target_name_is_not_written_back(client, db, provider):
    """名字是读时注入，**不落库**：库里 `stats.discarded[]` 不能有 `target_name`。"""
    chain = _chain(db)
    body = _run(client, chain, provider, _mixed_payloads(chain))
    headers = H.login(client, chain["admin"])

    client.get(
        H.ANALYSES.format(project_id=chain["project"].id) + f"/{body['id']}",
        headers=headers,
    )

    stored = db.get(IncrementalAnalysis, body["id"]).stats
    assert stored is not None
    assert all("target_name" not in row for row in stored["discarded"])


def test_ac_288_stats_records_baseline_target_count(client, db, provider):
    """清单规模进 `stats`：本次可对照目标 2 条（1 功能 + 1 功能点）。"""
    chain = _chain(db)
    body = _run(client, chain, provider, _mixed_payloads(chain))
    headers = H.login(client, chain["admin"])

    detail = client.get(
        H.ANALYSES.format(project_id=chain["project"].id) + f"/{body['id']}",
        headers=headers,
    ).json()

    assert detail["stats"]["baseline_target_count"] == 2
