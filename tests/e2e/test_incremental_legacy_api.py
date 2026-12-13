"""旧轨**专属能力**的 e2e —— 改成**后端 API 层**断言（15 期 T244 · 旧轨退役）。

**为什么这三条改成 API 层而不是删掉**：

旧轨退役的是**前端入口**（旧「增量分析」Tab + 10 个组件），
**后端 22 个既有端点一个字节没改**（spec §2.2 红线 2）。其中三个能力
**旧轨专属、新链路没有等价物**：

| 能力 | 端点 | 新链路有无等价物 |
|---|---|---|
| 第二遍裁决 | `POST /analyses/{id}/second-pass` + `GET .../decisions` | **无**（新链路没有「第二遍」阶段） |
| 冲突人工裁决 | `GET .../conflicts` + `POST .../conflicts/{id}/resolve` | **无**（新链路的护栏改判是**自动**的） |
| 第二遍只读（访客） | `GET .../decisions` | **无** |

**处置方式**：把这三条从「前端点按钮」改成「**直接打接口断言**」——
覆盖面**不丢**（端点行为仍被锁定），条数**不减少**（tasks.md §T244 红线），
也不会因为「前端入口没了」就静默删用例。

**旧用例对照**：

| 旧用例 | 新用例 | 改动 |
|---|---|---|
| `test_incremental_second_pass_ui::test_ac_89_93_second_pass_and_resolve_ui` | `test_ac_89_93_second_pass_and_resolve_api` | 前端点按钮 → 直接打接口 |
| `test_incremental_second_pass_ui::test_ac_95_guest_readonly_second_pass` | `test_ac_95_guest_readonly_second_pass_api` | 同上 |
| `test_incremental_impact_ui::test_settle_entry_hidden_for_member_ui` | `test_settle_entry_hidden_for_member_api` | 结清入口在**基线管理**页（不受旧轨退役影响），改打接口断言限管理员 |

> **结清为什么也改 API 层**：结清**入口本来就在「基线管理」Tab**
> （`ProjectBaselineManagementTab` 的 `IncrementalSettleCard`），
> 前端部分**完全不受旧轨退役影响**。但它归档的是 `incremental_conclusions`
> （**旧轨的结论表**）——新链路不写那张表。改成接口层断言，
> 既锁住「结清限管理员」，又不依赖旧轨的结论数据。

**零真实 socket**：全部走 Playwright 的 `APIRequestContext`。
"""

import pytest

from tests.e2e.helpers import unique_name as _name
from tests.e2e.incremental_helpers import (
    approve_snapshot as _approve_snapshot,
)
from tests.e2e.incremental_helpers import (
    create_function as _create_function,
)
from tests.e2e.incremental_helpers import (
    create_module as _create_module,
)
from tests.e2e.incremental_helpers import (
    upload_and_activate,
)
from tests.e2e.incremental_helpers import (
    _headers,
)
from tests.e2e.support import seed_second_pass_rows

pytestmark = pytest.mark.e2e

DOC_MD = """# 支付需求

## 1. 概述

支付支持扫码与刷卡。

## 2. 流程

下单 → 支付 → 回调。
"""


def _prepare(api, make_user, prefix: str = "legacy-api") -> dict:
    """造一个带文档 / 快照 / 分析记录的项目。"""
    project = api.create_project(_name(prefix))
    module = _create_module(api, project["id"], "支付模块")
    function = _create_function(api, project["id"], module["id"], "扫码支付")
    uploaded = upload_and_activate(api, project["id"], DOC_MD, "支付需求.md")
    revision = _approve_snapshot(api, project["id"], make_user)
    created = api.ctx.post(
        f"/api/projects/{project['id']}/incremental/analyses",
        data={
            "template_id": 1,
            "baseline_revision_id": revision["id"],
            "document_version_id": uploaded["version"]["id"],
            "split_granularity": "chapter",
        },
        headers=_headers(api),
    )
    assert created.status in (200, 201), created.text()
    analysis = created.json()
    print(
        f"[造数登记] 项目 id={project['id']}（{project['name']}）"
        f" · 分析 id={analysis['id']} —— 这几条是我造的，请勿同时操作"
    )
    return {
        "project": project,
        "module": module,
        "function": function,
        "uploaded": uploaded,
        "analysis": analysis,
    }


@pytest.mark.task("T244")
def test_ac_89_93_second_pass_and_resolve_api(api, make_user) -> None:
    """第二遍裁决 → 冲突可见 → 人工裁决 → 状态更新（**API 层**）。

    **迁移自旧轨** `test_incremental_second_pass_ui::test_ac_89_93_second_pass_and_resolve_ui`。
    旧版在旧抽屉里点【触发第二遍】/【确认冲突】；这些前端入口已随旧轨退役，
    故改为**直接打接口**——端点行为仍被完整锁定（覆盖面不丢）。
    """
    ctx = _prepare(api, make_user, "legacy-second-pass")
    project_id = ctx["project"]["id"]
    analysis_id = ctx["analysis"]["id"]

    # ---- 触发第二遍 ----
    second = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/second-pass",
        headers=_headers(api),
    )
    assert second.status == 200, second.text()
    assert second.json()["second_pass_status"] == "succeeded", second.text()
    print("[断言] 第二遍触发成功（status=succeeded）")

    # ---- 补写一条裁决 + 一条冲突（Mock 第二遍默认只产 unchanged 裁决）----
    seed_second_pass_rows(
        analysis_id,
        decisions=[
            {
                "target_type": "function",
                "target_id": ctx["function"]["id"],
                "target_name": "扫码支付",
                "decision": "changed",
                "confidence": 0.9,
                "rationale": "支付接口新增字段",
            }
        ],
        conflicts=[
            {
                "target_type": "function",
                "target_id": ctx["function"]["id"],
                "target_name": "扫码支付",
                "conflict_type": "conflict",
                "candidates": [
                    {"label_type": "changed", "source": "point_pass"},
                    {"label_type": "unchanged", "source": "point_pass"},
                ],
            },
            {
                "target_type": "feature_point",
                "target_id": None,
                "target_name": "退款审核",
                "conflict_type": "new",
                "candidates": [{"label_type": "new", "source": "point_pass"}],
            },
        ],
    )

    # ---- 裁决列表可见 ----
    decisions = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/decisions",
        headers=_headers(api),
    )
    assert decisions.status == 200, decisions.text()
    items = decisions.json()["items"]
    assert items, "应有一条裁决"
    assert items[0]["decision"] == "changed", items[0]
    print(f"[断言] 裁决列表可见（{len(items)} 条）")

    # ---- 冲突队列可见：证据冲突 + 新增 ----
    conflicts = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/conflicts",
        headers=_headers(api),
    )
    assert conflicts.status == 200, conflicts.text()
    conflict_items = conflicts.json()["items"]
    assert len(conflict_items) == 2, conflict_items
    types = {item["conflict_type"] for item in conflict_items}
    assert types == {"conflict", "new"}, types
    names = {item["target_name"] for item in conflict_items}
    assert "退款审核" in names, names
    print(f"[断言] 冲突队列可见（类型 {sorted(types)}）")

    # ---- 人工裁决第一条冲突 → 状态变 confirmed ----
    #
    # **入参是 `decision`（不是 `label_type`）**：`ConflictResolve.decision`
    # 只允许 `confirmed` / `rejected`（选哪个候选标签由 `label_type` 指定）。
    # 旧版前端是分开传两个值的，这里逐字对应。
    target = next(
        item for item in conflict_items if item["conflict_type"] == "conflict"
    )
    resolved = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}"
        f"/conflicts/{target['id']}/resolve",
        data={"decision": "confirmed", "label_type": "changed"},
        headers=_headers(api),
    )
    assert resolved.status == 200, resolved.text()
    assert resolved.json()["status"] == "confirmed", resolved.text()
    assert resolved.json()["resolved_label_type"] == "changed", resolved.text()
    print("[断言] 人工裁决成功 → status=confirmed / resolved_label_type=changed")

    # ---- 再查一次队列，确认状态已持久化 ----
    again = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/conflicts"
        "?conflict_type=conflict",
        headers=_headers(api),
    )
    assert again.status == 200, again.text()
    persisted = again.json()["items"][0]
    assert persisted["status"] == "confirmed", persisted
    print("[断言] 裁决状态已持久化")


@pytest.mark.task("T244")
def test_ac_95_guest_readonly_second_pass_api(api, make_user) -> None:
    """访客能**读**裁决，但**不能裁决**（**API 层**）。

    **迁移自旧轨** `test_incremental_second_pass_ui::test_ac_95_guest_readonly_second_pass`。
    旧版断言访客看不到【触发第二遍】按钮；这里改成接口层：
    读端点成员可读（含访客）、写端点访客 **403**。
    """
    ctx = _prepare(api, make_user, "legacy-second-guest")
    project_id = ctx["project"]["id"]
    analysis_id = ctx["analysis"]["id"]

    guest = make_user()
    api.add_member(project_id, guest["id"], "guest")

    from tests.e2e.support import USER_PASSWORD, token_for

    guest_token = token_for(api.ctx, guest["username"], USER_PASSWORD)
    guest_headers = {"Authorization": f"Bearer {guest_token}"}

    # ---- 读端点：访客可读 ----
    decisions = api.ctx.get(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/decisions",
        headers=guest_headers,
    )
    assert decisions.status == 200, decisions.text()
    print("[断言] 访客读裁决列表 → 200")

    # ---- 写端点：访客 403 ----
    trigger = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/second-pass",
        headers=guest_headers,
    )
    assert trigger.status == 403, trigger.text()
    print(f"[断言] 访客触发第二遍 → 403（code={trigger.json()['code']}）")


@pytest.mark.task("T244")
def test_settle_entry_hidden_for_member_api(api, make_user) -> None:
    """结清**限管理员**：普通成员 403（**API 层**）。

    **迁移自旧轨** `test_incremental_impact_ui::test_settle_entry_hidden_for_member_ui`。
    旧版断言「基线管理」页看不到结清按钮；结清**入口本来就在基线管理页**
    （不受旧轨退役影响），这里改成接口层断言「成员打结清端点 → 403」。
    """
    ctx = _prepare(api, make_user, "legacy-settle-member")
    project_id = ctx["project"]["id"]
    analysis_id = ctx["analysis"]["id"]

    member = make_user()
    api.add_member(project_id, member["id"], "member")

    from tests.e2e.support import USER_PASSWORD, token_for

    member_token = token_for(api.ctx, member["username"], USER_PASSWORD)

    response = api.ctx.post(
        f"/api/projects/{project_id}/incremental/analyses/{analysis_id}/settle",
        headers={"Authorization": f"Bearer {member_token}"},
    )
    assert response.status == 403, response.text()
    assert response.json()["code"] == "NOT_PROJECT_ADMIN", response.text()
    print("[断言] 普通成员结清 → 403 NOT_PROJECT_ADMIN")
