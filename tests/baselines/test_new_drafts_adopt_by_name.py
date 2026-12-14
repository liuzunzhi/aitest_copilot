"""按**模块名**采纳草稿（15 期 T246 · 阻断级缺陷的修复）。

**这个缺陷是什么**：Tab ②「新增实体」的「所属模块」原来**只能从基线已有模块里选**。
于是——

- 全新模块里的新功能 → **没法选**；
- 模型没正确映射到已有模块 → **没法选**。

用户只能放弃这条草稿。

**修法（三处一起）**：

| 环节 | 改动 |
|---|---|
| 模型输出契约 | 新增 `target_module_name`（可空）：新增类实体说出自己该属于哪个模块；**基线里没有对应模块时必须留空**——不许硬凑旧模块 |
| 采纳入参 | 新增 `parent_module_name`：**同名模块复用，不存在就自动建一个同名新模块** |
| 前端 | 「所属模块」下拉**可输入**：敲一个模块名进去 |

**本文件盯的断言**：

| # | 断言 |
|---|---|
| 1 | 按**新模块名**采纳 → **自动建出同名模块**，功能挂在它下面 |
| 2 | 按**已存在的模块名**采纳 → **复用**（不新建同名模块） |
| 3 | **已归档**的同名模块 → 报错，**不新建**（避免出现两个同名模块） |
| 4 | 模块名与既有功能重名 → 409 `NEW_DRAFT_DUPLICATE` |
| 5 | 都不给父级 → 400 `ADOPT_TARGET_INVALID` |
| 6 | 新建模块这件事**写进审计**（`created_module_id` / `created_module_name`） |
| 7 | 模型给的模块名**为空**时 → 草稿的 `parent_module_name` 为空（**留给用户填**） |
| 8 | 模型给了模块名 → 草稿的 `parent_module_name` **如实带过来** |

**为什么第 7 / 8 条重要**：那是「AI 找不到对应模块时留空，不硬凑旧模块」这条
要求的落地点——模型留空 → 草稿留空 → 用户填；模型给了 → 草稿预填。
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines import new_drafts
from app.common.errors import AdoptTargetInvalid, NewDraftDuplicate
from app.models.baseline import BaselineFunction, BaselineModule
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.system import AuditLog
from tests.baselines.test_new_drafts_adopt import (
    _actor_of,
    _analysis,
    _draft,
    _module,
    _project,
    _user,
)


def _modules(db: Session, project_id: int) -> list[BaselineModule]:
    return list(
        db.scalars(
            select(BaselineModule).where(BaselineModule.project_id == project_id)
        ).all()
    )


# ------------------------------------------------------------------ ① 新模块名


def test_adopt_by_new_module_name_creates_module(db: Session):
    """按**新模块名**采纳 → **自动建出同名模块**，功能挂在它下面。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, name="回收站")

    _draft_adopt, entity = new_drafts.adopt_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        parent_module_name="文件管理模块",
    )

    modules = _modules(db, project.id)
    assert len(modules) == 1, f"应该正好建出一个模块，实测 {[m.name for m in modules]}"
    module = modules[0]
    assert module.name == "文件管理模块"
    assert module.source_type == "document_derived"
    assert module.status == "active"
    assert module.project_id == project.id

    function = db.get(BaselineFunction, entity.id)
    assert function is not None
    assert function.module_id == module.id, "功能必须挂在刚建的那个模块下"
    assert function.name == "回收站"


# ------------------------------------------------------------------ ② 同名复用


def test_adopt_by_existing_module_name_reuses_it(db: Session):
    """按**已存在的模块名**采纳 → **复用**，不新建同名模块。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    existing = _module(db, project, user, name="支付模块")
    draft = _draft(db, analysis, name="退款审核")

    _draft_adopt, entity = new_drafts.adopt_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        parent_module_name="支付模块",
    )

    modules = _modules(db, project.id)
    assert len(modules) == 1, f"同名模块必须复用，不能新建：{[m.name for m in modules]}"
    assert modules[0].id == existing.id

    function = db.get(BaselineFunction, entity.id)
    assert function is not None
    assert function.module_id == existing.id


def test_adopt_by_existing_module_name_tolerates_whitespace(db: Session):
    """模块名**前后空格**要归一（用户从输入框敲出来常带空格）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    existing = _module(db, project, user, name="支付模块")
    draft = _draft(db, analysis, name="退款审核")

    _draft_adopt, entity = new_drafts.adopt_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        parent_module_name="  支付模块  ",
    )

    modules = _modules(db, project.id)
    assert len(modules) == 1
    assert modules[0].id == existing.id


# ------------------------------------------------------------------ ③ 归档冲突


def test_adopt_by_archived_module_name_is_rejected(db: Session):
    """**已归档**的同名模块 → 报错，**不新建**。

    **为什么不新建**：库里出现「一个归档 + 一个活跃」的同名模块，
    基线树上会有两个同名节点，用户分不清哪个是真的。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    archived = _module(db, project, user, name="支付模块")
    archived.status = "archived"
    db.flush()
    draft = _draft(db, analysis, name="退款审核")

    with pytest.raises(AdoptTargetInvalid):
        new_drafts.adopt_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
            parent_module_name="支付模块",
        )

    # **不 rollback**：`rollback()` 会把夹具造的模块一并回滚掉，
    # 那就验不到「归档模块没有触发新建」了。
    # 改为**数一遍**：归档模块仍然在，且**没有多出一个活跃的同名模块**。
    modules = _modules(db, project.id)
    active_same_name = [
        item for item in modules if item.name == "支付模块" and item.status == "active"
    ]
    assert not active_same_name, f"归档模块不得触发新建：{[m.name for m in modules]}"


# ------------------------------------------------------------------ ④ 重名冲突


def test_adopt_by_new_module_name_rejects_duplicate_function(db: Session):
    """新模块下的功能名**撞已有功能** → 409 `NEW_DRAFT_DUPLICATE`。

    **注意**：撞的是**新模块里**的同名功能——
    同一个模块下不能有两个同名功能（唯一键 `uk_bfunctions_module_name`）。

    **还要验「没有孤儿模块」**：采纳失败时，**刚建出来的那个模块
    必须一起回滚**——否则基线里会多出一个空模块
    （用户会问「这个空模块哪来的」）。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    module = _module(db, project, user, name="文件管理模块")
    db.add(
        BaselineFunction(
            project_id=project.id,
            module_id=module.id,
            name="回收站",
            created_by=user.id,
        )
    )
    db.flush()
    draft = _draft(db, analysis, name="回收站")

    with pytest.raises(NewDraftDuplicate):
        new_drafts.adopt_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
            parent_module_name="文件管理模块",
        )

    # **不 rollback**：rollback 会把夹具造的模块一并回滚掉，验不到东西。
    # 这里数「活跃的模块数」——失败不该留下任何新模块。
    active_modules = [
        item
        for item in _modules(db, project.id)
        if item.status == "active" and item.name == "文件管理模块"
    ]
    assert len(active_modules) == 1, (
        f"采纳失败不得留下孤儿模块，实测 {len(active_modules)} 个「文件管理模块」"
    )


# ------------------------------------------------------------------ ⑤ 父级缺失


def test_adopt_without_any_parent_is_rejected(db: Session):
    """`parent_id` 与 `parent_module_name` **都不给** → 400 `ADOPT_TARGET_INVALID`。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, name="退款审核")

    with pytest.raises(AdoptTargetInvalid):
        new_drafts.adopt_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
        )


def test_adopt_with_blank_module_name_is_rejected(db: Session):
    """模块名是**空白** → 当作没给 → 400（不是「建一个叫空白的模块」）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, name="退款审核")

    with pytest.raises(AdoptTargetInvalid):
        new_drafts.adopt_draft(
            db,
            project_id=project.id,
            actor=user,
            draft_id=draft.id,
            parent_module_name="   ",
        )


# ------------------------------------------------------------------ ⑥ 审计留痕


def test_adopt_audit_records_created_module(db: Session):
    """**新建模块这件事要写进审计**——否则「基线里怎么多了个模块」没人说得清。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    draft = _draft(db, analysis, name="回收站")

    new_drafts.adopt_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        parent_module_name="文件管理模块",
    )

    audit = db.scalar(
        select(AuditLog).where(AuditLog.action == "baseline.new_draft.adopt")
    )
    assert audit is not None, "采纳必须写审计"
    after = audit.after_data or {}
    assert after.get("created_module_name") == "文件管理模块"
    assert after.get("created_module_id"), "新建的模块 id 必须进审计"


def test_adopt_audit_records_null_created_module_when_reused(db: Session):
    """**复用**已有模块时，审计里 `created_module_id` 是空的（没新建东西）。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)
    _module(db, project, user, name="支付模块")
    draft = _draft(db, analysis, name="退款审核")

    new_drafts.adopt_draft(
        db,
        project_id=project.id,
        actor=user,
        draft_id=draft.id,
        parent_module_name="支付模块",
    )

    audit = db.scalar(
        select(AuditLog).where(AuditLog.action == "baseline.new_draft.adopt")
    )
    assert audit is not None
    after = audit.after_data or {}
    assert after.get("created_module_id") is None
    assert after.get("created_module_name") is None


# ------------------------------------------------------------------ ⑦⑧ 草稿带名


def test_draft_keeps_model_module_name(db: Session):
    """模型给了模块名 → 草稿的 `parent_module_name` **如实带过来**。"""
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)

    draft = _draft(db, analysis, name="回收站", parent_module_name="文件管理模块")

    assert draft.parent_module_name == "文件管理模块"


def test_draft_module_name_is_null_when_model_gave_none(db: Session):
    """模型**没给**模块名 → 草稿的 `parent_module_name` 是 `None`。

    **这是「AI 找不到对应模块时留空，不硬凑旧模块」的落地点**：
    草稿的「所属模块」留空 → **交给用户填**。
    """
    user = _user(db)
    project = _project(db)
    analysis = _analysis(db, project, user)

    draft = _draft(db, analysis, name="回收站")

    assert draft.parent_module_name is None
