"""迁移 `0033` 的数据库层断言（13 期 T188 · `baseline_new_drafts`）。

覆盖：表真的建出来了；26 列的列名集合与 spec §4.1 一致；
4 个 CHECK 分别拒绝非法值（MySQL 3819）；`status` 默认 `'pending'`、
`label_type` 默认 `'new'`；4 个索引都在；`analysis_id` 外键带 CASCADE。

`0033 → 0032 → 0033` 的往返不在这里跑——迁移在独立事务里执行，
与 `db` 夹具的嵌套事务会互相干扰；往返由 T188 的验证命令实跑。

**15 期 T246 改了列数**：新增 `parent_module_name`（迁移 0038），
23 列 → 24 列。

**15.5 期 T253 又改了列数**：新增 `source_match_result_id`（迁移 0039），
24 列 → 25 列。

**15.6 期 T268 再改了列数**：新增 `module_name_source`（迁移 0041），
25 列 → 26 列。
"""

import uuid

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.common.db import get_engine
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.project import Project
from app.models.user import User
from tests.common.migration_head import assert_migration_at_least

TABLE = "baseline_new_drafts"

EXPECTED_COLUMNS = {
    "id",
    "project_id",
    "analysis_id",
    "document_id",
    "document_version_id",
    "source_chapter_id",
    "source_chapter_title",
    "entity_type",
    "name",
    "description",
    "parent_hint",
    # 15 期 T246：功能草稿的归属模块名（可为空 = 留给用户填）
    "parent_module_name",
    "label_type",
    "confidence",
    "rationale",
    "suspected_target_type",
    "suspected_target_id",
    # 15.5 期 T253：草稿回指产生它的匹配结果行（不建外键）
    "source_match_result_id",
    # 15.6 期 T268：所属模块名的来源（ai_suggested / confirmed / NULL）
    "module_name_source",
    "source",
    "status",
    "adopted_entity_type",
    "adopted_entity_id",
    "created_by",
    "created_at",
    "updated_at",
}


@pytest.fixture(scope="module")
def engine() -> Engine:
    """只读用的引擎：结构断言不写入，也不吃 `db` 夹具的事务。"""
    return get_engine()


def _checks(engine: Engine) -> dict[str, str]:
    return {
        item["name"]: str(item["sqltext"]).lower()
        for item in inspect(engine).get_check_constraints(TABLE)
    }


def _columns(engine: Engine) -> dict[str, dict]:
    return {item["name"]: item for item in inspect(engine).get_columns(TABLE)}


def _make_draft(db: Session, **overrides: object) -> BaselineNewDraft:
    """造一条草稿行（默认值合法），供 CHECK 与默认值断言使用。"""
    user = User(username=f"bnewd-{uuid.uuid4().hex[:10]}", password_hash="x" * 60)
    db.add(user)
    db.flush()
    project = Project(name=f"草稿项目-{uuid.uuid4().hex[:6]}")
    db.add(project)
    db.flush()

    payload: dict[str, object] = {
        "project_id": project.id,
        "entity_type": "function",
        "name": "扫码登录",
        "source": "first_pass",
        "created_by": user.id,
    }
    payload.update(overrides)
    row = BaselineNewDraft(**payload)  # type: ignore[arg-type]
    db.add(row)
    db.flush()
    return row


def test_ac_301_table_exists(engine: Engine):
    """`baseline_new_drafts` 表真的建出来了。"""
    names = set(inspect(engine).get_table_names())
    assert TABLE in names


def test_ac_301_table_has_exactly_26_columns(engine: Engine):
    """表结构与 spec §4.1 的字段表**逐列一致**（26 列）。

    用「列名集合相等」而不是「列数相等」——
    集合相等能同时锁住「不多不少」和「没有拼错名字」。

    **这里保持严格相等是对的**（与「既有表加列」的情形不同）：
    `baseline_new_drafts` 是 13 期**新建**的表，此后只加过 15 期 T246 的
    `parent_module_name`（迁移 0038）、15.5 期 T253 的
    `source_match_result_id`（迁移 0039）与 **15.6 期 T268** 的
    `module_name_source`（迁移 0041）三列。
    如果将来给它加列，这条断言转红正是**想要的效果**——
    提醒人同步更新 spec §4.1 的字段表。
    真正脆弱的是「既有表加列」场景（见
    `tests/incremental/test_chapter_link_review_migration.py`，
    那里已改成子集口径）。
    """
    columns = _columns(engine)
    assert set(columns) == EXPECTED_COLUMNS
    assert len(EXPECTED_COLUMNS) == 26


def test_ac_301_status_defaults_to_pending(engine: Engine):
    """`status` 默认 `'pending'`（新建草稿即待处理）。"""
    default = _columns(engine)["status"].get("default")
    assert default is not None
    assert "'pending'" in str(default)


def test_ac_301_label_type_defaults_to_new(engine: Engine):
    """`label_type` 默认 `'new'`（草稿天然是「新增」语义）。"""
    default = _columns(engine)["label_type"].get("default")
    assert default is not None
    assert "'new'" in str(default)


def test_ac_301_indexes_exist(engine: Engine):
    """4 个索引都在（列表页按项目 / 分析 / 章节 / 状态过滤）。"""
    names = {item["name"] for item in inspect(engine).get_indexes(TABLE)}
    assert {
        "idx_bnewd_project",
        "idx_bnewd_analysis",
        "idx_bnewd_chapter",
        "idx_bnewd_status",
    } <= names


def test_ac_301_analysis_fk_cascades(engine: Engine):
    """`analysis_id` 外键指向 `incremental_analyses` 且带 CASCADE。

    分析记录被删时草稿跟着删——草稿**只对那一次分析有意义**。
    """
    fks = {
        item["name"]: item
        for item in inspect(engine).get_foreign_keys(TABLE)
        if item["referred_table"] == "incremental_analyses"
    }
    assert fks, "应存在指向 incremental_analyses 的外键"
    fk = next(iter(fks.values()))
    assert fk["referred_columns"] == ["id"]
    assert fk["options"].get("ondelete") == "CASCADE"


def test_ac_301_no_foreign_key_on_trace_columns(engine: Engine):
    """溯源三列**不建外键**（文档 / 版本 / 章节）。

    它们只是溯源快照；建外键会让「删文档版本」被草稿行挡住
    （与 `baseline_functions.source_document_id` 的既有做法一致）。
    """
    referred = {
        item["referred_table"] for item in inspect(engine).get_foreign_keys(TABLE)
    }
    assert "documents" not in referred
    assert "document_versions" not in referred
    assert "document_chapters" not in referred


def test_ac_301_no_foreign_key_on_source_match_result_id(engine: Engine):
    """**15.5 期 T253**：`source_match_result_id` **不建外键**。

    **为什么**：匹配结果行会被**归档 / 清理**，草稿要能活得更久。
    建外键会让「清理结果行」被草稿阻塞（MySQL 1451
    「Cannot delete or update a parent row」）。

    **外键的语义是「父子同生共死」**，而这里的关系是**溯源指引**——
    结果行没了，草稿仍然要能读（只是「原文上下文」那一段降级为空）。
    与 `incremental_match_results.draft_id` / `matched_target_id` 同款处理
    （迁移 0037 已明确：多态 / 溯源列一律不建外键）。
    """
    referred = {
        item["referred_table"] for item in inspect(engine).get_foreign_keys(TABLE)
    }
    assert "incremental_match_results" not in referred, (
        f"source_match_result_id 不该建外键，实际外键指向：{referred}"
    )


def test_ac_301_defaults_are_applied_on_insert(db: Session):
    """不显式给 `status` / `label_type`，插入后拿到服务端默认值。"""
    row = _make_draft(db)
    assert row.status == "pending"
    assert row.label_type == "new"
    assert row.id is not None


@pytest.mark.parametrize(
    ("column", "value", "check_name"),
    [
        ("entity_type", "module", "ck_bnewd_entity_type"),
        ("label_type", "deleted", "ck_bnewd_label_type"),
        ("source", "manual", "ck_bnewd_source"),
        ("status", "rejected", "ck_bnewd_status"),
    ],
)
def test_ac_301_check_constraints_reject_illegal_values(
    db: Session, column: str, value: str, check_name: str
):
    """4 个 CHECK 分别拒绝非法值（MySQL 3819），不是「只写 ORM 不管库」。"""
    with pytest.raises(OperationalError) as exc:
        _make_draft(db, **{column: value})
    assert exc.value.orig.args[0] == 3819
    assert check_name in str(exc.value.orig.args[1])
    db.rollback()


def test_ac_301_check_constraints_exist(engine: Engine):
    """4 个 CHECK 都落到了库里（不是只写在 ORM 元数据里）。"""
    checks = _checks(engine)
    assert {
        "ck_bnewd_entity_type",
        "ck_bnewd_label_type",
        "ck_bnewd_source",
        "ck_bnewd_status",
    } <= set(checks)


def test_migration_head_is_0035(db: Session):
    """迁移 `0035`（引用图软作废层）**已应用**。

    用「不低于」而不是「等于」——新增迁移后本断言依然成立。
    详见 `tests/common/migration_head.py`。
    """
    assert_migration_at_least(db, "0035")
