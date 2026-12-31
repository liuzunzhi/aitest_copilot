"""迁移 `0046` 的用例（19 期 T309 · AC-534 / AC-538 / AC-539）。

| AC | 断言要点 |
|---|---|
| **AC-534** | 推导模板升 V6：规则 13 追加句 + 【空模块禁止】段；**V5 原句逐字保留**；降级逐字还原 V5（== `0045` 的 V5 常量，单测钉住）；`0045` 及更早迁移零改动 |
| **AC-538** | `downgrade 0045`：`baseline_field_provenance` 表消失、`baseline_derives.call_count` 列消失、模板正文逐字还原 V5、`version_no=5`、其余表结构不变 |
| **AC-539** | 新库 `upgrade head`：表建成（11 列 / 2 索引 / 3 CHECK，逐列中文 COMMENT）+ `call_count` 默认 0 + 模板 `version_no=6` 含 V6 追加句 |

**判据自包含**（`specs/验证约定.md` §3.8 铁律二）：期望的表名 / 列名 / 列注释 / CHECK 名 /
追加句**写死在本文件里**，不是从迁移模块常量导出——否则改坏迁移时对应用例也跟着「消失」。
"""

from __future__ import annotations

import ast
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from app.common.db import get_engine
from app.models.baseline import BaselineFieldProvenance
from app.models.baseline_derive import BaselineDerive

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_FILE = "0046_baseline_field_provenance_and_derive_v6.py"

PROVENANCE_TABLE = "baseline_field_provenance"
DERIVES_TABLE = "baseline_derives"
DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"
CALL_COUNT_COMMENT = "一次推导的模型调用总数（阶段1 章数 + 阶段2 归并 1 次）"

# ---------------------------------------------------------------- 期望值（写死字面量）

# 11 列：列名 → (COLUMN_TYPE, IS_NULLABLE, COLUMN_COMMENT)
EXPECTED_COLUMNS: dict[str, tuple[str, str, str]] = {
    "id": ("bigint unsigned", "NO", "主键"),
    "project_id": ("bigint unsigned", "NO", "所属项目"),
    "target_type": ("varchar(16)", "NO", "目标实体类型 function/feature_point"),
    "target_id": ("bigint unsigned", "NO", "目标实体主键"),
    "field_name": ("varchar(32)", "NO", "被写入字段"),
    "content_fragment": (
        "varchar(500)",
        "NO",
        "本次实际写入的文本片段（截断后）",
    ),
    "source_type": (
        "varchar(32)",
        "NO",
        "来源类型 incremental_writeback/derive/manual",
    ),
    "source_document_id": ("bigint unsigned", "YES", "来源文档"),
    "source_document_version_id": ("bigint unsigned", "YES", "来源文档版本"),
    "source_analysis_id": ("bigint unsigned", "YES", "来源增量分析批次（回写填）"),
    "written_at": ("datetime(3)", "NO", "写入时间"),
}

EXPECTED_INDEXES: dict[str, tuple[str, ...]] = {
    "PRIMARY": ("id",),
    "idx_bfp_target": ("project_id", "target_type", "target_id"),
    "idx_bfp_analysis": ("source_analysis_id",),
}

EXPECTED_CHECKS = {"ck_bfp_target_type", "ck_bfp_field", "ck_bfp_source_type"}

# V6 只追加这两处（写死字面量）
V6_RULE13_APPEND = (
    "**接口章抽出的功能，即使名称写成中文业务名（上传文件 / 移动文件 / 搜索文件），"
    "其接口信息也必须并入对应业务功能，不得独立成功能**"
)
V6_EMPTY_MODULE_SECTION = (
    "\n\n【空模块禁止】同一业务域只保留一个模块名；"
    "某模块下若最终没有任何功能，不要输出该模块。"
)

# V5 规则 1~13 的关键锚点（写死；证明 V5 原句在 V6 里逐字保留）
EXPECTED_V5_RULE_ANCHORS = (
    "1. 只抽正文里明确写到的内容，不要臆造、不要补全常识；",
    "2. 章节是背景介绍、没有可抽取的功能时，输出 {\"modules\": []}；",
    "3. 名称用文档里的原词，不要改写；",
    "4. ui_elements 填界面上的具体控件（输入框、按钮、列表、图标等）；",
    "5. constraints 填限制条件（仅支持什么、有哪些限制）；",
    "6. expected_results 填操作后的预期结果；",
    "12. 【字段分工】",
    "13. 【接口信息】",
    "**接口本身不独立成功能**",
    "不要拿它当模块。",
)


# ---------------------------------------------------------------- 工具


def _load_migration(module_name: str, filename: str):
    path = ROOT / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def m0046():
    return _load_migration("m0046", MIGRATION_FILE)


@pytest.fixture(scope="module")
def m0045():
    """`0045` 的模块（V5 正文的权威来源——本迁移要逐字对齐它）。"""
    return _load_migration(
        "m0045", "0045_derive_template_v5_field_examples.py"
    )


def _dsn() -> str:
    return get_engine().url.render_as_string(hide_password=False)


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    """子进程跑 alembic（铁律八：父进程跑会污染全局 logging）。"""
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(ROOT),
        env={**os.environ, "DB_DSN": _dsn()},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _table_exists(table: str) -> bool:
    with get_engine().connect() as connection:
        count = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table"
            ),
            {"table": table},
        ).scalar()
    return bool(int(count or 0))


def _columns(table: str) -> dict[str, dict]:
    """读 `information_schema.COLUMNS`（短连接，不压事务 MDL）。"""
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_COMMENT "
                "FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table"
            ),
            {"table": table},
        ).all()
    return {
        str(name): {
            "type": str(column_type),
            "nullable": str(nullable),
            "default": default,
            "comment": str(comment),
        }
        for name, column_type, nullable, default, comment in rows
    }


def _indexes(table: str) -> dict[str, tuple[str, ...]]:
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "SELECT INDEX_NAME, COLUMN_NAME FROM information_schema.STATISTICS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table "
                "ORDER BY INDEX_NAME, SEQ_IN_INDEX"
            ),
            {"table": table},
        ).all()
    result: dict[str, list[str]] = {}
    for index_name, column_name in rows:
        result.setdefault(str(index_name), []).append(str(column_name))
    return {name: tuple(cols) for name, cols in result.items()}


def _checks(table: str) -> dict[str, str]:
    """CHECK 约束名 → CHECK 子句。"""
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "SELECT tc.CONSTRAINT_NAME, cc.CHECK_CLAUSE "
                "FROM information_schema.TABLE_CONSTRAINTS tc "
                "JOIN information_schema.CHECK_CONSTRAINTS cc "
                "  ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA "
                " AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME "
                "WHERE tc.TABLE_SCHEMA = DATABASE() AND tc.TABLE_NAME = :table "
                "  AND tc.CONSTRAINT_TYPE = 'CHECK'"
            ),
            {"table": table},
        ).all()
    return {str(name): str(clause) for name, clause in rows}


def _foreign_key_count(table: str) -> int:
    with get_engine().connect() as connection:
        count = connection.execute(
            text(
                "SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table "
                "  AND CONSTRAINT_TYPE = 'FOREIGN KEY'"
            ),
            {"table": table},
        ).scalar()
    return int(count or 0)


def _read_template_from_db(name: str) -> tuple[int, str] | None:
    with get_engine().connect() as connection:
        row = connection.execute(
            text(
                "SELECT version_no, system_prompt FROM prompt_templates "
                "WHERE name = :name"
            ),
            {"name": name},
        ).first()
    if row is None:
        return None
    return int(row[0]), str(row[1])


def _all_op_calls() -> set[str]:
    """迁移文件里**任意函数**调用的 `op.*` 方法名集合（含抽出的建表辅助函数）。"""
    source = (ROOT / "migrations" / "versions" / MIGRATION_FILE).read_text(
        encoding="utf-8-sig"
    )
    tree = ast.parse(source)
    calls: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "op"
        ):
            calls.add(node.func.attr)
    return calls


# ---------------------------------------------------------------- 迁移图 / 静态


def test_0046_revision_and_down_revision(m0046):
    """`0046` 的 `revision` / `down_revision` 写死（链：`0045` → `0046`）。"""
    assert m0046.revision == "0046"
    assert m0046.down_revision == "0045"


def test_0046_ddl_symmetric_and_no_alter_existing_columns():
    """upgrade 建表 + 加列；downgrade 删列 + 删表；**零 `alter_column`**（不动既有列）。"""
    calls = _all_op_calls()
    for call_name in (
        "create_table",
        "create_index",
        "add_column",
        "drop_column",
        "drop_table",
        "execute",
    ):
        assert call_name in calls, f"`0046` 应调用 op.{call_name}"

    source = (ROOT / "migrations" / "versions" / MIGRATION_FILE).read_text(
        encoding="utf-8-sig"
    )
    assert "op.alter_column" not in source, "`0046` 不应改既有列（零变更既有表其它列）"
    # 建 / 删配对（同一张表 / 同一列）
    assert "op.create_table(" in source and "op.drop_table(" in source
    assert "op.add_column(" in source and "op.drop_column(" in source


# ---------------------------------------------------------------- AC-534 模板 V6


def test_ac_534_v5_copy_matches_0045(m0046, m0045):
    """防漂移钉子：本文件的 V5 副本与 `0045` 的 V5 常量**逐字一致**。"""
    assert m0046.DERIVE_SYSTEM_PROMPT_V5 == m0045.DERIVE_SYSTEM_PROMPT_V5


def test_ac_534_derive_v6_only_appends_two_places(m0046):
    """AC-534：V6 只追加「规则 13 追加句 + 【空模块禁止】段」，V5 原句逐字保留。"""
    v5 = m0046.DERIVE_SYSTEM_PROMPT_V5
    v6 = m0046.DERIVE_SYSTEM_PROMPT_V6

    assert v6.startswith("[DERIVE_SYSTEM]")
    assert len(v6) > len(v5)

    # 两处追加都在 V6 里（字面量写死）
    assert V6_RULE13_APPEND in v6
    assert V6_EMPTY_MODULE_SECTION in v6
    assert V6_RULE13_APPEND not in v5, "V5 不应已含规则 13 追加句"
    assert "【空模块禁止】" not in v5, "V5 不应已含【空模块禁止】"

    # 把两处追加删掉 → 必须与 V5 逐字相等（证明只追加、不改写）
    stripped = v6.replace(V6_RULE13_APPEND, "", 1).replace(
        V6_EMPTY_MODULE_SECTION, "", 1
    )
    assert stripped == v5, "V6 除了两处追加之外还改动了 V5 原句"

    # V5 规则原句逐字在 V6 里
    for anchor in EXPECTED_V5_RULE_ANCHORS:
        assert anchor in v5, f"V5 缺规则锚点：{anchor[:40]}"
        assert anchor in v6, f"V6 丢了/改写了 V5 原句：{anchor[:40]}"


def test_ac_534_derive_v6_rules_1_to_13_stay_numbered_in_sequence(m0046):
    """规则 1~13 在 V6 里编号连续且顺序不变。"""
    v6 = m0046.DERIVE_SYSTEM_PROMPT_V6
    positions: list[int] = []
    for number in range(1, 14):
        match = re.search(rf"^{number}\. ", v6, flags=re.M)
        assert match is not None, f"V6 找不到规则 {number}."
        positions.append(match.start())
    assert positions == sorted(positions), "规则 1~13 顺序被打乱"


def test_ac_534_derive_v6_rule13_append_after_original_sentence(m0046):
    """追加句接在规则 13 原句之后（同一行），不是另起一段。"""
    v6 = m0046.DERIVE_SYSTEM_PROMPT_V6
    assert f"不要拿它当模块。{V6_RULE13_APPEND}" in v6


# ---------------------------------------------------------------- 纯函数：升版 / 降级 / 幂等 / 护栏


def test_derive_upgrade_v5_to_v6(m0046):
    version, prompt = m0046.compute_derive_upgrade(5, m0046.DERIVE_SYSTEM_PROMPT_V5)

    assert version == 6
    assert prompt == m0046.DERIVE_SYSTEM_PROMPT_V6


def test_derive_upgrade_is_idempotent(m0046):
    version, prompt = m0046.compute_derive_upgrade(6, m0046.DERIVE_SYSTEM_PROMPT_V6)

    assert version == 6
    assert prompt == m0046.DERIVE_SYSTEM_PROMPT_V6


def test_derive_upgrade_refuses_manually_edited_prompt(m0046):
    with pytest.raises(RuntimeError) as excinfo:
        m0046.compute_derive_upgrade(5, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_derive_upgrade_refuses_when_version_is_not_5(m0046):
    with pytest.raises(RuntimeError) as excinfo:
        m0046.compute_derive_upgrade(4, m0046.DERIVE_SYSTEM_PROMPT_V5)

    assert "不是 5" in str(excinfo.value)


def test_derive_downgrade_restores_v5(m0046, m0045):
    """AC-538：降级**逐字还原 `0045` 的 V5 常量**（不是 V4）。"""
    version, prompt = m0046.compute_derive_downgrade(
        6, m0046.DERIVE_SYSTEM_PROMPT_V6
    )

    assert version == 5
    assert prompt == m0045.DERIVE_SYSTEM_PROMPT_V5


def test_derive_downgrade_refuses_when_version_is_not_6(m0046):
    with pytest.raises(RuntimeError) as excinfo:
        m0046.compute_derive_downgrade(5, m0046.DERIVE_SYSTEM_PROMPT_V5)

    assert "拒绝降级" in str(excinfo.value)


def test_derive_downgrade_refuses_when_prompt_was_edited(m0046):
    with pytest.raises(RuntimeError) as excinfo:
        m0046.compute_derive_downgrade(6, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


# ---------------------------------------------------------------- AC-539 新结构（head）


def test_ac_539_provenance_table_columns_comments_and_flags():
    """AC-539：表存在；11 列类型 / 可空 / 注释逐字一致；无外键、无软删列、不绑 revision。"""
    assert _table_exists(PROVENANCE_TABLE), f"缺表 {PROVENANCE_TABLE}"

    columns = _columns(PROVENANCE_TABLE)
    assert set(columns) == set(EXPECTED_COLUMNS), (
        f"列集合不符：多 {sorted(set(columns) - set(EXPECTED_COLUMNS))}，"
        f"少 {sorted(set(EXPECTED_COLUMNS) - set(columns))}"
    )
    for name, (column_type, nullable, comment) in EXPECTED_COLUMNS.items():
        actual = columns[name]
        assert actual["type"] == column_type, f"{name} 类型应为 {column_type}，实际 {actual['type']}"
        assert actual["nullable"] == nullable, f"{name} 可空性应为 {nullable}，实际 {actual['nullable']}"
        assert actual["comment"] == comment, f"{name} 注释应为 {comment!r}，实际 {actual['comment']!r}"

    # 不加外键、不加软删列、不绑 revision_id（spec §4.1）
    assert _foreign_key_count(PROVENANCE_TABLE) == 0, "不得建外键"
    assert "revision_id" not in columns, "不得绑 revision_id"
    assert "deleted_at" not in columns and "is_deleted" not in columns, "不得加软删列"


def test_ac_539_provenance_table_indexes():
    """AC-539：两个索引（target 三列 / analysis 单列）+ 主键。"""
    indexes = _indexes(PROVENANCE_TABLE)
    assert indexes == EXPECTED_INDEXES, f"索引不符：{indexes}"


def test_ac_539_provenance_table_check_constraints():
    """AC-539：三条 CHECK；`ck_bfp_field` 含 `'description'` + 四字段（D15-2 细化）。"""
    checks = _checks(PROVENANCE_TABLE)
    assert set(checks) == EXPECTED_CHECKS, f"CHECK 约束不符：{sorted(checks)}"

    field_clause = checks["ck_bfp_field"]
    for field in ("constraints", "expected_results", "function_desc", "api_info", "description"):
        assert field in field_clause, f"ck_bfp_field 缺 {field}"

    assert "function" in checks["ck_bfp_target_type"]
    assert "feature_point" in checks["ck_bfp_target_type"]
    for source_type in ("derive", "incremental_writeback", "manual"):
        assert source_type in checks["ck_bfp_source_type"]


def test_ac_539_derives_call_count_column_default_zero():
    """AC-539：`baseline_derives.call_count` 存在、INT UNSIGNED NOT NULL DEFAULT 0、注释逐字一致。"""
    columns = _columns(DERIVES_TABLE)
    assert "call_count" in columns, "缺 baseline_derives.call_count 列"
    info = columns["call_count"]
    assert info["type"] == "int unsigned", f"call_count 类型：{info['type']}"
    assert info["nullable"] == "NO"
    assert str(info["default"]) == "0", f"call_count 默认值应为 0，实际 {info['default']!r}"
    assert info["comment"] == CALL_COUNT_COMMENT

    # ORM 与迁移一致（alembic check 零漂移的前提）
    orm_column = BaselineDerive.__table__.c.call_count
    assert orm_column.comment == CALL_COUNT_COMMENT
    assert str(orm_column.server_default.arg) == "0"

    # 新表 ORM 与迁移列集合一致
    assert {c.name for c in BaselineFieldProvenance.__table__.columns} == set(
        EXPECTED_COLUMNS
    )


def test_ac_539_head_derive_template_is_v6(m0046):
    """AC-539：head 上推导模板 `version_no == 6` 且正文 == V6（含两句追加）。"""
    derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
    assert derive is not None, f"模板 {DERIVE_TEMPLATE_NAME!r} 不存在"
    assert derive[0] == 6, f"推导模板 version_no 应为 6，实际 {derive[0]}"
    assert derive[1] == m0046.DERIVE_SYSTEM_PROMPT_V6
    assert V6_RULE13_APPEND in derive[1]
    assert "【空模块禁止】" in derive[1]


# ---------------------------------------------------------------- AC-538 真跑往返


def test_ac_538_round_trip_restores_v5_and_drops_ddl(m0046, m0045):
    """真跑 `downgrade 0045` → 表消失 / 列消失 / 模板逐字还原 V5
    → `upgrade head` → 表回来 / 列回来 / 模板回到 V6。"""
    try:
        down = _alembic("downgrade", "0045")
        assert down.returncode == 0, f"downgrade 失败：\n{down.stdout}\n{down.stderr}"

        assert not _table_exists(PROVENANCE_TABLE), "downgrade 后表应消失"
        assert "call_count" not in _columns(DERIVES_TABLE), "downgrade 后 call_count 应消失"

        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None
        assert derive[0] == 5, f"降级后推导模板 version_no 应为 5，实际 {derive[0]}"
        assert derive[1] == m0045.DERIVE_SYSTEM_PROMPT_V5, (
            "降级后推导模板正文 != `0045` 的 V5 常量"
        )
        print("[断言] downgrade 0045：表消失 / call_count 消失 / 模板逐字还原 V5（version_no=5）")

        up = _alembic("upgrade", "head")
        assert up.returncode == 0, f"upgrade 失败：\n{up.stdout}\n{up.stderr}"

        assert _table_exists(PROVENANCE_TABLE), "upgrade head 后表应回来"
        assert "call_count" in _columns(DERIVES_TABLE), "upgrade head 后 call_count 应回来"
        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None
        assert derive[0] == 6, f"升级 head 后推导模板 version_no 应为 6，实际 {derive[0]}"
        assert derive[1] == m0046.DERIVE_SYSTEM_PROMPT_V6
        print("[断言] upgrade head：表与 call_count 回来；推导模板回到 V6（version_no=6）")
    finally:
        # 无论断言成不成都把库拉回 head（中途失败不能让后续用例跑在 0045 上）
        _alembic("upgrade", "head")
