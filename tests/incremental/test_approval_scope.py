"""AC-279 · 「审核生效集合」口径：被驳回的出局，没审过的保留。

**为什么单开一个文件**：这是 12.10 期修的那个 BUG 的根因所在。
改造前 `approved_entities()` 只收「最近一轮 approved 轮次里的条目」，
等于把「没审过」当成「被驳回」——真实事故：项目 37281 有 28 个 active 功能，
模型只看到 1 条，于是把 6 个无关章节全部硬套到同一个目标上
（见 `specs/12.10-incremental-match-fix/spec.md` §1.2）。

这些用例锁死三件事，任何人把口径改回「只认最近一轮」，这里必红：

1. 被任何一轮明确驳回的实体 → 出局（连同其子孙）；
2. 从未进入任何轮次的实体 → **保留**；
3. 项目没有任何审核轮次 → 返回 `None`（不过滤）。
"""

from sqlalchemy.orm import Session

from app.baselines.approval import approved_entities
from app.incremental.context import baseline_index
from app.models.baseline import BaselineFeaturePoint, BaselineFunction, BaselineModule
from app.models.baseline_review import BaselineReviewItem, BaselineReviewRound
from tests.incremental import helpers as H


def _structure(db: Session, project, user, *, function_names: list[str]) -> dict:
    """一个模块 + 若干功能（每个功能带一个功能点）。"""
    module = BaselineModule(
        project_id=project.id, name="登录模块", created_by=user.id
    )
    db.add(module)
    db.flush()

    entries = []
    for name in function_names:
        function = BaselineFunction(
            project_id=project.id,
            module_id=module.id,
            name=name,
            created_by=user.id,
        )
        db.add(function)
        db.flush()
        point = BaselineFeaturePoint(
            project_id=project.id,
            function_id=function.id,
            name=f"{name}·功能点",
            created_by=user.id,
        )
        db.add(point)
        db.flush()
        entries.append({"function": function, "point": point})
    return {"module": module, "entries": entries}


def _round(db: Session, project, revision, user, *, round_no: int = 1) -> BaselineReviewRound:
    row = BaselineReviewRound(
        project_id=project.id,
        revision_id=revision.id,
        round_no=round_no,
        status="approved",
        submitted_by=user.id,
    )
    db.add(row)
    db.flush()
    return row


def _item(
    db: Session,
    project,
    revision,
    review_round: BaselineReviewRound,
    entity_type: str,
    entity,
    decision: str,
) -> BaselineReviewItem:
    row = BaselineReviewItem(
        project_id=project.id,
        revision_id=revision.id,
        round_id=review_round.id,
        entity_type=entity_type,
        entity_id=entity.id,
        entity_name=entity.name,
        decision=decision,
    )
    db.add(row)
    db.flush()
    return row


def test_ac_279_rejected_out_never_reviewed_kept(db: Session):
    """驳回的出局；同一模块里没被任何轮次覆盖的实体保留。"""
    user = H.make_user(db)
    project = H.make_project(db)
    chain = _structure(db, project, user, function_names=["用户扫码登录", "账号密码登录", "短信验证码登录"])
    kept, rejected, untouched = chain["entries"]
    revision = H.make_revision(db, project)
    review_round = _round(db, project, revision, user)

    _item(db, project, revision, review_round, "module", chain["module"], "approved")
    _item(db, project, revision, review_round, "function", kept["function"], "approved")
    _item(db, project, revision, review_round, "feature_point", kept["point"], "approved")
    _item(db, project, revision, review_round, "function", rejected["function"], "rejected")

    allowed = approved_entities(db, project.id)
    assert allowed is not None
    assert ("function", kept["function"].id) in allowed
    assert ("function", rejected["function"].id) not in allowed
    # 核心断言：从未进入任何轮次的实体必须保留（改造前会被误杀）
    assert ("function", untouched["function"].id) in allowed
    assert ("feature_point", untouched["point"].id) in allowed

    # 父被驳回 → 子自动出局（该功能点本身没被决策过）
    index = baseline_index(db, project_id=project.id)
    assert ("feature_point", rejected["point"].id) not in index
    assert ("feature_point", untouched["point"].id) in index


def test_ac_279_rejected_module_excludes_children(db: Session):
    """驳回模块 → 模块下功能、功能点全部出局，即便它们自身被批准过。"""
    user = H.make_user(db)
    project = H.make_project(db)
    chain = _structure(db, project, user, function_names=["上传", "下载"])
    first, second = chain["entries"]
    revision = H.make_revision(db, project)
    review_round = _round(db, project, revision, user)

    _item(db, project, revision, review_round, "module", chain["module"], "rejected")
    _item(db, project, revision, review_round, "function", first["function"], "approved")
    _item(db, project, revision, review_round, "feature_point", first["point"], "approved")
    _item(db, project, revision, review_round, "function", second["function"], "approved")

    allowed = approved_entities(db, project.id)
    assert allowed == set()

    index = baseline_index(db, project_id=project.id)
    assert index == {}


def test_ac_279_no_review_round_returns_none(db: Session):
    """项目从未提交过审核 → 返回 None（不过滤），手工基线不会被清空。"""
    user = H.make_user(db)
    project = H.make_project(db)
    H.make_function(db, project, user, point_name="二维码")

    assert approved_entities(db, project.id) is None
    assert len(baseline_index(db, project_id=project.id)) == 2


def test_ac_279_pending_is_not_rejected(db: Session):
    """`pending`（还没审）不等于被驳回 → 保留。"""
    user = H.make_user(db)
    project = H.make_project(db)
    chain = _structure(db, project, user, function_names=["待审功能"])
    entry = chain["entries"][0]
    revision = H.make_revision(db, project)
    review_round = _round(db, project, revision, user)
    _item(db, project, revision, review_round, "function", entry["function"], "pending")

    allowed = approved_entities(db, project.id)
    assert ("function", entry["function"].id) in allowed


def test_ac_279_rejection_survives_later_round(db: Session):
    """多轮审核：前一轮驳回的不会被后一轮"没覆盖"洗白；后一轮没覆盖的也不出局。"""
    user = H.make_user(db)
    project = H.make_project(db)
    chain = _structure(db, project, user, function_names=["功能一", "功能二", "功能三"])
    first, second, third = chain["entries"]

    revision_one = H.make_revision(db, project, version_no=0)
    round_one = _round(db, project, revision_one, user, round_no=1)
    _item(db, project, revision_one, round_one, "module", chain["module"], "approved")
    _item(db, project, revision_one, round_one, "function", first["function"], "approved")
    _item(db, project, revision_one, round_one, "function", second["function"], "rejected")

    revision_two = H.make_revision(db, project, version_no=1)
    round_two = _round(db, project, revision_two, user, round_no=2)
    _item(db, project, revision_two, round_two, "function", first["function"], "approved")

    allowed = approved_entities(db, project.id)
    assert ("function", first["function"].id) in allowed
    assert ("function", second["function"].id) not in allowed
    # 第二轮完全没提功能三：它只是"没审"，不是"被驳回"
    assert ("function", third["function"].id) in allowed
