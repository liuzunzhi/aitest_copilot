"""迁移 `0034` 的数据库层断言（13 期 T193 · `incremental_conclusions` 归档状态）。

覆盖五件事：

1. 迁移 head == `0034`；
2. `status` 列存在、默认 `'active'`、NOT NULL；
3. `ck_iconclusions_status` 拒绝非法值（MySQL 3819）；
4. **同键不同 `status` 可共存**（唯一键加了 `status` 列）；
5. **归档后重跑不撞键**（plan §8 坑 1）——归档行留着当痕迹，
   新行照常写入。

`0034 → 0033 → 0034` 的往返不在这里跑——迁移在独立事务里执行，
与 `db` 夹具的嵌套事务会互相干扰；往返由 T193 的验证命令实跑。
"""

import uuid
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.common.db import get_engine
from app.models.baseline import BaselineRevision
from app.models.document import Document, DocumentChapter, DocumentVersion
from app.models.incremental import (
    CONCLUSION_STATUSES,
    IncrementalAnalysis,
    IncrementalConclusion,
    PromptTemplate,
)
from app.models.project import Project
from app.models.user import User

TABLE = "incremental_conclusions"


@pytest.fixture(scope="module")
def engine() -> Engine:
    """只读用的引擎：结构断言不写入，也不吃 `db` 夹具的事务。"""
    return get_engine()


def _columns(engine: Engine) -> dict[str, dict]:
    return {item["name"]: item for item in inspect(engine).get_columns(TABLE)}


def _checks(engine: Engine) -> dict[str, str]:
    return {
        item["name"]: str(item["sqltext"]).lower()
        for item in inspect(engine).get_check_constraints(TABLE)
    }


# ------------------------------------------------------------------ 造数


def _chain(db: Session) -> dict:
    user = User(username=f"arch-{uuid.uuid4().hex[:10]}", password_hash="x" * 60)
    db.add(user)
    db.flush()
    project = Project(name=f"归档项目-{uuid.uuid4().hex[:6]}")
    db.add(project)
    db.flush()

    template = db.scalar(
        select(PromptTemplate).where(
            PromptTemplate.task_type == "incremental",
            PromptTemplate.name == "增量分析·第一遍·章节局部",
        )
    )
    assert template is not None, "迁移 0013 应播种一条 incremental 模板"

    revision = BaselineRevision(project_id=project.id, status="approved")
    db.add(revision)
    db.flush()

    document = Document(project_id=project.id, name="支付需求", created_by=user.id)
    db.add(document)
    db.flush()
    version = DocumentVersion(
        document_id=document.id,
        version_no=1,
        status="active",
        file_name="支付需求.md",
        file_path="var/uploads/1/1.md",
        file_size=128,
        sha256="a" * 64,
        chapter_count=1,
        uploaded_by=user.id,
    )
    db.add(version)
    db.flush()
    chapter = DocumentChapter(
        version_id=version.id,
        parent_id=None,
        seq=1,
        level=1,
        title="登录",
        content="账号密码登录",
        char_count=6,
    )
    db.add(chapter)
    db.flush()

    analysis = IncrementalAnalysis(
        project_id=project.id,
        template_id=template.id,
        template_version=template.version_no,
        baseline_revision_id=revision.id,
        document_id=document.id,
        document_version_id=version.id,
        status="succeeded",
        created_by=user.id,
    )
    db.add(analysis)
    db.flush()
    return {
        "user": user,
        "project": project,
        "chapter": chapter,
        "analysis": analysis,
    }


def _conclusion(
    db: Session,
    chain: dict,
    *,
    status: str = "active",
    target_id: int = 1,
    label_type: str = "changed",
) -> IncrementalConclusion:
    conclusion = IncrementalConclusion(
        analysis_id=chain["analysis"].id,
        chapter_id=chain["chapter"].id,
        chapter_title=chain["chapter"].title,
        target_type="function",
        target_id=target_id,
        label_type=label_type,
        confidence=Decimal("0.80"),
        rationale="登录流程有改动",
        status=status,
    )
    db.add(conclusion)
    db.flush()
    return conclusion


# ------------------------------------------------------------------ 结构


def test_migration_head_is_0035(db: Session):
    """迁移 head 是 `0035`（0029 表结构层 + 0030 推导模板层 + 0031 增量「部分成功」状态层
    + 0032 大模型配置思维链/上界层 + 0033 草稿表层 + 0034 结论归档层
    + 0035 引用图软作废层）。"""
    row = db.execute(text("SELECT version_num FROM alembic_version")).first()
    assert row is not None
    assert row[0] == "0035"


def test_status_column_exists_and_defaults_to_active(engine: Engine):
    """`status` 列存在、默认 `'active'`、NOT NULL。"""
    columns = _columns(engine)
    assert "status" in columns
    column = columns["status"]
    assert column["nullable"] is False
    default = column.get("default")
    assert default is not None
    assert "'active'" in str(default)


def test_status_check_constraint_exists(engine: Engine):
    """`ck_iconclusions_status` 落到了库里（不是只写在 ORM 元数据里）。"""
    checks = _checks(engine)
    assert "ck_iconclusions_status" in checks
    assert "'active'" in checks["ck_iconclusions_status"]
    assert "'archived'" in checks["ck_iconclusions_status"]


def test_status_check_rejects_illegal_value(db: Session):
    """CHECK 拒绝非法值（MySQL 3819）——不是「只写 ORM 不管库」。"""
    chain = _chain(db)

    with pytest.raises(OperationalError) as exc:
        _conclusion(db, chain, status="deleted")
    assert exc.value.orig.args[0] == 3819
    assert "ck_iconclusions_status" in str(exc.value.orig.args[1])
    db.rollback()


def test_unique_key_includes_status(engine: Engine):
    """唯一键 `uk_iconclusions_unique` **含 `status` 列**（五列）。

    这是本期改动的**核心**：不含 `status` 的话，归档行与重跑产生的新行
    会撞 1062（spec §4.2 / F11）。
    """
    indexes = {
        item["name"]: item for item in inspect(engine).get_indexes(TABLE)
    }
    assert "uk_iconclusions_unique" in indexes
    unique = indexes["uk_iconclusions_unique"]
    assert unique["unique"] is True
    assert list(unique["column_names"]) == [
        "analysis_id",
        "chapter_id",
        "target_type",
        "target_id",
        "status",
    ]


def test_conclusion_statuses_constant_matches_db():
    """ORM 常量与库里的 CHECK 一致（两处不能各写一份）。"""
    assert CONCLUSION_STATUSES == ("active", "archived")


# ------------------------------------------------------------------ 行为


def test_same_key_different_status_can_coexist(db: Session):
    """同键不同 `status` 可共存（唯一键加了 `status` 的直接后果）。"""
    chain = _chain(db)
    active = _conclusion(db, chain, status="active")
    archived = _conclusion(db, chain, status="archived")

    assert active.id is not None
    assert archived.id is not None
    assert active.id != archived.id


def test_same_key_same_status_still_conflicts(db: Session):
    """同键**同** `status` 仍然撞 1062（唯一键没被削弱）。"""
    chain = _chain(db)
    _conclusion(db, chain, status="active")

    with pytest.raises(IntegrityError) as exc:
        _conclusion(db, chain, status="active")
    assert exc.value.orig.args[0] == 1062
    assert "uk_iconclusions_unique" in str(exc.value.orig.args[1])
    db.rollback()


def test_rerun_after_archive_does_not_conflict(db: Session):
    """**归档后重跑不撞键**（plan §8 坑 1）。

    场景：结清把上一轮的结论行标成 `archived`（**行仍在**，是审计痕迹），
    随后重跑同一分析、同一章节、同一目标 → 必须能再写一行 `active`。
    四列唯一键下这里会撞 1062。
    """
    chain = _chain(db)
    archived = _conclusion(db, chain, status="archived")

    rerun = _conclusion(db, chain, status="active")

    assert rerun.id is not None
    assert rerun.id != archived.id
    # 归档行**仍在**（不物理删除）
    assert db.get(IncrementalConclusion, archived.id) is not None


def test_default_status_is_active_on_insert(db: Session):
    """不显式给 `status`，插入后拿到服务端默认值 `'active'`。"""
    chain = _chain(db)
    row = IncrementalConclusion(
        analysis_id=chain["analysis"].id,
        chapter_id=chain["chapter"].id,
        chapter_title=chain["chapter"].title,
        target_type="function",
        target_id=999,
        label_type="affected",
    )
    db.add(row)
    db.flush()
    assert row.status == "active"
