"""章节引用图模型层（12-chapter-link-ai T129 / AC-224；14 期 T212 扩三态）。

验证 `document_chapter_links.source` 扩 `'ai'` 后的数据库层保障：
`source='ai'` 可写、非法值仍被 CHECK 拒（3819）、目标二选一的 CHECK 仍生效。

14 期新增：三态 `status`（含 `voided`）可写、非法状态仍被 CHECK 拒。
"""

import pytest
from decimal import Decimal
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models.chapter_link import (
    CHAPTER_LINK_STATUSES,
    DocumentChapterLink,
)
from tests.incremental import helpers


def _chain(db: Session):
    """造一条章节引用边所需的完整外键链。"""
    admin = helpers.make_user(db)
    project = helpers.make_project(db)
    helpers.add_member(db, project, admin, "project_admin")
    document, version, rows = helpers.make_document_version(
        db, project, admin, chapters=[("1 概述", "总览"), ("2 登录", "登录流程")]
    )
    return admin, version, rows


def _link(db: Session, version, rows, admin, *, source: str, **overrides) -> DocumentChapterLink:
    """插入一条边（不 commit，交由 db 夹具回滚）。"""
    params = {
        "version_id": version.id,
        "from_chapter_id": rows[0].id,
        "to_chapter_id": rows[1].id,
        "link_type": "references",
        "entity": None,
        "confidence": None,
        "source": source,
        "status": "approved",
        "created_by": admin.id,
    }
    params.update(overrides)
    link = DocumentChapterLink(**params)
    db.add(link)
    db.flush()
    return link


def test_source_ai_is_accepted(db: Session):
    """`source='ai'` 可写入（0026 扩了 ck_chlinks_source）。"""
    admin, version, rows = _chain(db)

    link = _link(db, version, rows, admin, source="ai")

    assert link.id is not None
    assert link.source == "ai"


def test_source_rule_and_manual_still_accepted(db: Session):
    """既有 `rule` / `manual` 不受影响。

    注意：14 期起 `uk_chlinks_to_chapter` **不再是唯一键**（改普通索引，
    判重下沉到服务层），所以这里同源同类型同目标的两条边也能共存——
    但那是**服务层要拦**的事，不是数据库层的事。本用例保留不同 `link_type`
    以避免依赖服务层行为（服务层判重在 T213 落地）。
    """
    admin, version, rows = _chain(db)

    assert _link(db, version, rows, admin, source="rule", link_type="references").source == "rule"
    assert _link(db, version, rows, admin, source="manual", link_type="depends_on").source == "manual"


def test_unknown_source_rejected(db: Session):
    """扩枚举不是放开口子：非法 source 仍被 CHECK 拒（3819）。"""
    admin, version, rows = _chain(db)

    with pytest.raises(OperationalError) as exc:
        _link(db, version, rows, admin, source="bogus")
    assert exc.value.orig.args[0] == 3819
    assert "ck_chlinks_source" in str(exc.value.orig.args[1])
    db.rollback()


def test_target_check_still_enforced(db: Session):
    """`ck_chlinks_target` 二选一仍生效：同时给 to_chapter_id 与 entity 被拒。"""
    admin, version, rows = _chain(db)

    with pytest.raises(OperationalError) as exc:
        _link(db, version, rows, admin, source="ai", entity="退款")
    assert exc.value.orig.args[0] == 3819
    assert "ck_chlinks_target" in str(exc.value.orig.args[1])
    db.rollback()


def test_ai_edge_can_carry_confidence(db: Session):
    """AI 边可带置信度（人工边是 NULL，AI 边是模型给的值）。"""
    admin, version, rows = _chain(db)

    link = _link(db, version, rows, admin, source="ai", confidence=Decimal("0.85"))

    assert link.confidence == Decimal("0.85")


# ---------------------------------------------------------------- 14 期 T212 / AC-338


def test_ac_338_statuses_contain_voided():
    """三态常量：待评审 / 已生效 / 已作废。"""
    assert CHAPTER_LINK_STATUSES == ("pending", "approved", "voided")


def test_ac_338_voided_status_is_accepted(db: Session):
    """`status='voided'` 可写入（14 期软作废）。"""
    admin, version, rows = _chain(db)

    link = _link(db, version, rows, admin, source="manual", status="voided")

    assert link.id is not None
    assert link.status == "voided"


def test_ac_338_unknown_status_rejected(db: Session):
    """扩枚举不是放开口子：非法 status 仍被 CHECK 拒（3819）。"""
    admin, version, rows = _chain(db)

    with pytest.raises(OperationalError) as exc:
        _link(db, version, rows, admin, source="manual", status="bogus")
    assert exc.value.orig.args[0] == 3819
    assert "ck_chlinks_status" in str(exc.value.orig.args[1])
    db.rollback()


def test_ac_338_voided_columns_default_to_null(db: Session):
    """存量行不会被新列污染：编辑与作废留痕字段初始为 NULL。

    语义：这条边没被编辑过（`updated_*` 为 NULL），也没被作废过
    （`voided_*` 为 NULL）。
    """
    admin, version, rows = _chain(db)

    link = _link(db, version, rows, admin, source="rule")

    assert link.updated_by is None
    assert link.updated_at is None
    assert link.voided_by is None
    assert link.voided_at is None
    assert link.void_reason is None


def test_ac_338_same_pair_can_coexist_after_unique_key_dropped(db: Session):
    """唯一键降为普通索引后，同源同类型同目标的两条边**能共存**。

    这是本期 D1 的直接后果：判重从数据库层下沉到服务层
    （T213 落地 409 `DUPLICATE_CHAPTER_LINK`）。
    本用例锁住「数据库层不再拦」，避免有人误以为唯一键还在。
    """
    admin, version, rows = _chain(db)

    first = _link(db, version, rows, admin, source="rule")
    second = _link(db, version, rows, admin, source="manual")

    assert first.id != second.id
    assert first.from_chapter_id == second.from_chapter_id
    assert first.link_type == second.link_type
    assert first.to_chapter_id == second.to_chapter_id
