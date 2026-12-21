"""**D15 · 人工调整**——采纳时覆盖草稿的 `name` / `description`
（15.6 期 T268.3.1 · **AC-458 的后端侧**）。

**背景**：AI 推导**大体没问题，但细节可能不对**——「AI 推导给的是
**默认值**，不是**不可改的答案**」。用户在**采纳弹窗**里改完再采纳，
建出来的实体必须是**改后的值**。

| AC | 断言要点 |
|---|---|
| **AC-458**（后端侧） | 采纳时传了 `name` / `description` → **实体是改后的值**；**没传** → 实体仍是**草稿行的值** |

**另外钉住的判据**：

| 项 | 判据 |
|---|---|
| **既有调用逐字不变** | **不传覆盖参数** → 实体名 / 描述 = 草稿行的值（**默认 `None` = 不覆盖**） |
| **空串 = 不覆盖** | `name=""` / `description=""` → **不覆盖**（不是「覆盖成空」）——**空串是「没改」的表达** |
| **重名检查用覆盖后的名字** | 改名后与既有功能重名 → **409 `NEW_DRAFT_DUPLICATE`**（**用 `draft.name` 查重会漏检**） |
| **草稿行不改** | 覆盖后**草稿行的 `name` 仍是原值**——「AI 推的 vs 人改的」两件事分开留痕 |
| **三条路径都支持** | 功能 / 功能点 / 流程场景——**三处都要传覆盖参数**（漏一处 → 那条路径不生效） |
| **`update_draft` 零改动** | 覆盖**不走 `update_draft`**（Z16 / N11 / R24 只锁它） |
"""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines import new_drafts
from app.common.errors import NewDraftDuplicate
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from app.models.process_baseline import ProcessBaseline
from tests.baselines.test_new_drafts_adopt import (
    _analysis,
    _draft,
    _function,
    _module,
    _project,
    _user,
)


# ---------------------------------------------------------------- 工具


def _adopt(db: Session, draft, actor, *, parent_id=None, **overrides):
    """采纳一条草稿（**默认不传覆盖参数** → 既有调用口径）。"""
    return new_drafts.adopt_draft(
        db,
        project_id=draft.project_id,
        actor=actor,
        draft_id=draft.id,
        parent_id=parent_id,
        **overrides,
    )


def _functions(db: Session, project_id: int) -> list[BaselineFunction]:
    return list(
        db.scalars(
            select(BaselineFunction).where(BaselineFunction.project_id == project_id)
        ).all()
    )


# ---------------------------------------------------------------- AC-458：覆盖生效


def test_ac_458_adopt_with_name_override_creates_entity_with_new_name(db: Session):
    """AC-458：传了 `name` → **实体是改后的名**（不是草稿行的旧名）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    _adopt(
        db,
        draft,
        user,
        parent_id=module.id,
        name="退款审核（人工改过名）",
    )
    db.commit()

    functions = _functions(db, project.id)
    assert len(functions) == 1
    assert functions[0].name == "退款审核（人工改过名）"
    # **草稿行不改**——「AI 推的 vs 人改的」两件事分开留痕
    fresh = db.get(type(draft), draft.id)
    assert fresh is not None
    assert fresh.name == "退款审核"


def test_ac_458_adopt_with_description_override(db: Session):
    """AC-458：传了 `description` → **实体是改后的描述**。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    _adopt(
        db,
        draft,
        user,
        parent_id=module.id,
        description="人工改过的业务用途说明",
    )
    db.commit()

    functions = _functions(db, project.id)
    assert len(functions) == 1
    assert functions[0].description == "人工改过的业务用途说明"


def test_ac_458_no_override_keeps_draft_values(db: Session):
    """**既有调用逐字不变**：不传覆盖参数 → 实体名 / 描述 = **草稿行的值**。

    **这是「既有调用零改动」的钉子**——三个参数默认 `None`，
    15 期 T246 的 `parent_id` / `parent_module_name` 路径行为不变。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    _adopt(db, draft, user, parent_id=module.id)
    db.commit()

    functions = _functions(db, project.id)
    assert len(functions) == 1
    assert functions[0].name == "退款审核"
    # **草稿的 description 是 `_draft` 造的默认文案**
    assert functions[0].description == draft.description


def test_ac_458_empty_string_override_is_treated_as_no_override(db: Session):
    """**空串 = 不覆盖**（不是「覆盖成空」）。

    **为什么**：前端弹窗里用户**清空**输入框 → 传空串；
    若后端把空串当「覆盖成空」，用户的实体名会**变成空**——
    **静默的数据损坏**。空串一律按「没改」处理。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    _adopt(db, draft, user, parent_id=module.id, name="", description="   ")
    db.commit()

    functions = _functions(db, project.id)
    assert len(functions) == 1
    assert functions[0].name == "退款审核"
    assert functions[0].description == draft.description


# ---------------------------------------------------------------- 重名检查用覆盖后的名字


def test_ac_458_duplicate_check_uses_overridden_name(db: Session):
    """**重名检查用「覆盖后的名字」**——改名后与既有功能重名 → **409**。

    **为什么这条最重要**：重名检查原本查的是 `draft.name`——
    若覆盖后**仍查 `draft.name`**，则「把草稿改成既有功能的名字」会被**漏检**
    → 建出**两个同名功能**（基线里同名功能会让后续检索出歧义）。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    # 既有功能叫「退款审核」
    _function(db, project, module, user, name="退款审核")
    # 草稿叫别的名字
    draft = _draft(db, analysis, name="退款流程")
    db.commit()

    with pytest.raises(NewDraftDuplicate):
        _adopt(db, draft, user, parent_id=module.id, name="退款审核")
    db.rollback()

    # **没有建出第二个同名功能**
    assert len(_functions(db, project.id)) == 1


def test_ac_458_duplicate_check_still_uses_draft_name_without_override(db: Session):
    """**不覆盖时重名检查照旧**（既有行为逐字不变）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    _function(db, project, module, user, name="退款审核")
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    with pytest.raises(NewDraftDuplicate):
        _adopt(db, draft, user, parent_id=module.id)
    db.rollback()

    assert len(_functions(db, project.id)) == 1


# ---------------------------------------------------------------- 三条路径都支持


def test_ac_458_override_applies_to_feature_point(db: Session):
    """**功能点路径**也要支持覆盖（**三处都要传**，漏一处 → 那条路径不生效）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    function = _function(db, project, module, user)
    draft = _draft(db, analysis, entity_type="feature_point", name="退款二次确认")
    db.commit()

    _adopt(
        db,
        draft,
        user,
        parent_id=function.id,
        name="退款二次确认（改过）",
        description="改过的说明",
    )
    db.commit()

    points = list(
        db.scalars(
            select(BaselineFeaturePoint).where(
                BaselineFeaturePoint.project_id == project.id
            )
        ).all()
    )
    assert len(points) == 1
    assert points[0].name == "退款二次确认（改过）"
    assert points[0].description == "改过的说明"


def test_ac_458_override_applies_to_process_scenario(db: Session):
    """**流程场景路径**也要支持覆盖。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, entity_type="process_scenario", name="对账流程")
    db.commit()

    _adopt(
        db,
        draft,
        user,
        name="对账流程（改过）",
        description="改过的说明",
    )
    db.commit()

    scenarios = list(
        db.scalars(
            select(ProcessBaseline).where(ProcessBaseline.project_id == project.id)
        ).all()
    )
    assert len(scenarios) == 1
    assert scenarios[0].name == "对账流程（改过）"
    assert scenarios[0].description == "改过的说明"


def test_ac_458_duplicate_check_for_feature_point_uses_overridden_name(db: Session):
    """**功能点路径的重名检查**也要用覆盖后的名字。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    function = _function(db, project, module, user)
    # **既有功能点**（不是功能——功能点是挂在功能下的）
    existing_point = BaselineFeaturePoint(
        project_id=project.id,
        function_id=function.id,
        name="已存在的功能点",
        created_by=user.id,
    )
    db.add(existing_point)
    db.flush()
    draft = _draft(db, analysis, entity_type="feature_point", name="新功能点")
    db.commit()

    with pytest.raises(NewDraftDuplicate):
        _adopt(
            db,
            draft,
            user,
            parent_id=function.id,
            name="已存在的功能点",
        )
    db.rollback()

    points = list(
        db.scalars(
            select(BaselineFeaturePoint).where(
                BaselineFeaturePoint.project_id == project.id
            )
        ).all()
    )
    assert len(points) == 1, "不能建出第二个同名功能点"


# ---------------------------------------------------------------- 审计留痕


def test_ac_458_audit_records_draft_name_to_entity_name_difference(db: Session):
    """**审计要记「草稿行名 → 实体名」的差异**（人工调整必须留痕）。

    **为什么**：草稿行保留 AI 推导的原值（不覆盖）→
    **实体用的是人改的值**——这俩不一样，**审计里必须看得出**，
    否则事后没人说得清「这个功能为什么叫这个名字」。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    _adopt(db, draft, user, parent_id=module.id, name="退款审核（人工改过名）")
    db.commit()

    from app.models.system import AuditLog

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "baseline.new_draft.adopt",
            AuditLog.target_id == draft.id,
        )
    )
    assert audit is not None
    before = audit.before_data or {}
    after = audit.after_data or {}
    assert before.get("name") == "退款审核"
    # **差异在审计里看得见**
    assert after.get("entity_name") == "退款审核（人工改过名）"
    assert after.get("draft_name") == "退款审核"
    # **改名了** → 两值不等
    assert after.get("entity_name") != after.get("draft_name")


def test_ac_458_audit_records_same_name_when_not_overridden(db: Session):
    """**没改名时**两个名字相同（审计里也在，但不构成差异）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user)
    draft = _draft(db, analysis, name="退款审核")
    db.commit()

    _adopt(db, draft, user, parent_id=module.id)
    db.commit()

    from app.models.system import AuditLog

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "baseline.new_draft.adopt",
            AuditLog.target_id == draft.id,
        )
    )
    assert audit is not None
    after = audit.after_data or {}
    assert after.get("entity_name") == "退款审核"
    assert after.get("draft_name") == "退款审核"


# ---------------------------------------------------------------- 审计记「模块名 A → B」


def test_ac_458_audit_records_module_name_difference(db: Session):
    """**审计要记「草稿行的模块名 → 实际落库的模块名」**（T268.3.2）。

    **为什么这条必须有**：用户在采纳弹窗里改了归属模块
    （AI 推的模块名不一定对）→ 这是「**归属关系**」的变更 →
    审计里必须看得出「模块名从 A 变成了 B」。

    **光记实体名不够**：实体名改了、模块名没改是一回事；
    模块名改了、实体名没改是**另一回事**——后者改的是**归属关系**。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    # **草稿行的模块名 = AI 推的「支付模块」**
    draft = _draft(db, analysis, name="退款审核", parent_module_name="支付模块")
    db.commit()

    # **采纳时改成「结算模块」（不存在 → 自动新建）**
    _adopt(
        db,
        draft,
        user,
        parent_module_name="结算模块",
    )
    db.commit()

    from app.models.system import AuditLog

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "baseline.new_draft.adopt",
            AuditLog.target_id == draft.id,
        )
    )
    assert audit is not None
    after = audit.after_data or {}
    # **草稿行的是「模型当时推的」**
    assert after.get("draft_module_name") == "支付模块"
    # **实际落库的是「最终归属的」**
    assert after.get("parent_module_name") == "结算模块"
    # **改了 → 两值不等**（审计里看得出差异）
    assert after.get("parent_module_name") != after.get("draft_module_name")


def test_ac_458_audit_records_same_module_name_when_unchanged(db: Session):
    """**模块名没改**时两个值相同（审计里也在，但不构成差异）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user, name="支付模块")
    draft = _draft(db, analysis, name="退款审核", parent_module_name="支付模块")
    db.commit()

    _adopt(db, draft, user, parent_id=module.id)
    db.commit()

    from app.models.system import AuditLog

    audit = db.scalar(
        select(AuditLog).where(
            AuditLog.action == "baseline.new_draft.adopt",
            AuditLog.target_id == draft.id,
        )
    )
    assert audit is not None
    after = audit.after_data or {}
    assert after.get("draft_module_name") == "支付模块"
    assert after.get("parent_module_name") == "支付模块"


# ---------------------------------------------------------------- 新建模块路径（15 期 T246）


def test_ac_458_override_works_with_module_name_path(db: Session):
    """覆盖参数与 15 期 T246 的「按模块名采纳」**同时生效**（两条路径互不干扰）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, name="回收站")
    db.commit()

    _adopt(
        db,
        draft,
        user,
        parent_module_name="文件管理模块",
        name="回收站（改过）",
    )
    db.commit()

    modules = list(
        db.scalars(
            select(BaselineModule).where(BaselineModule.project_id == project.id)
        ).all()
    )
    assert len(modules) == 1
    assert modules[0].name == "文件管理模块"
    functions = _functions(db, project.id)
    assert len(functions) == 1
    assert functions[0].name == "回收站（改过）"
    assert functions[0].module_id == modules[0].id
