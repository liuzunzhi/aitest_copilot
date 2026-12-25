"""迁移 `0043` 的用例（17 期 T283 · AC-483 / AC-504）。

| AC | 断言要点 |
|---|---|
| **AC-483** | `function_desc` / `api_info` 在 4 张表上存在（可空、无 `server_default`）；存量行恒 `NULL` |
| **AC-504** | `0043` 只加 12 列（结构 8 + 改判 4）、**零模板变更**；downgrade 断言**列没了**；再 upgrade 回来 |

**判据自包含**（`specs/验证约定.md` §3.8 铁律二）：期望的列名 / 注释写死在本文件里，
**不是**从迁移模块常量导出——否则删掉一列时对应用例也跟着「消失」。
"""

from __future__ import annotations

import ast
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.common.db import get_engine
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineModule,
)
from tests.baselines.helpers import add_member, make_project, make_user

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_FILE = "0043_field_split_and_override.py"

# ---------------------------------------------------------------- 期望值（写死字面量）

STRUCTURE_TABLES = (
    "baseline_modules",
    "baseline_functions",
    "baseline_feature_points",
    "baseline_derive_candidates",
)
STRUCTURE_COLUMNS = ("function_desc", "api_info")
OVERRIDE_TABLE = "incremental_match_results"
OVERRIDE_COLUMNS = (
    "overridden_from",
    "override_note",
    "overridden_at",
    "overridden_by",
)

# 12 个新列与注释（与 ORM `comment=` 逐字一致）
EXPECTED_COMMENTS = {
    "function_desc": "功能描述",
    "api_info": "接口信息",
    "overridden_from": "改判前的原目标（JSON：type/id）",
    "override_note": "人工改判说明",
    "overridden_at": "改判时间",
    "overridden_by": "改判操作人 id",
}


# ---------------------------------------------------------------- 工具


def _load_migration():
    path = ROOT / "migrations" / "versions" / MIGRATION_FILE
    spec = importlib.util.spec_from_file_location("m0043", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _dsn() -> str:
    """当前测试库的 DSN（必须是测试实际连的那个库，不写死库名）。"""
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


def _column_info(table: str) -> dict[str, dict]:
    """读 `information_schema.COLUMNS`（用短连接，不在事务里压着 MDL）。"""
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "SELECT COLUMN_NAME, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_COMMENT "
                "FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = :table"
            ),
            {"table": table},
        ).all()
    return {
        name: {
            "nullable": is_nullable,
            "default": default,
            "comment": comment,
        }
        for name, is_nullable, default, comment in rows
    }


def _new_columns_by_table() -> dict[str, tuple[str, ...]]:
    mapping = {table: STRUCTURE_COLUMNS for table in STRUCTURE_TABLES}
    mapping[OVERRIDE_TABLE] = OVERRIDE_COLUMNS
    return mapping


def _op_calls(func_name: str) -> list[str]:
    """迁移文件里某个函数调用的 `op.*` 方法名列表。"""
    source = (ROOT / "migrations" / "versions" / MIGRATION_FILE).read_text(
        encoding="utf-8-sig"
    )
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == func_name:
            calls: list[str] = []
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and isinstance(sub.func.value, ast.Name)
                    and sub.func.value.id == "op"
                ):
                    calls.append(sub.func.attr)
            return calls
    return []


# ---------------------------------------------------------------- 迁移图 / 职责单一


def test_0043_revision_and_down_revision():
    """`0043` 的 `revision` / `down_revision` 写死（本 Task 结束时 head 是 0043）。"""
    module = _load_migration()

    assert module.revision == "0043"
    assert module.down_revision == "0042"


def test_0043_is_twelve_add_columns_only():
    """AC-504：`0043` 只加 12 列——upgrade 只有 add_column，downgrade 只有 drop_column。"""
    assert set(_op_calls("upgrade")) == {"add_column"}
    assert set(_op_calls("downgrade")) == {"drop_column"}

    module = _load_migration()
    # 4 张结构表 × 2 列 + 改判留痕 4 列 = 12
    assert len(module.STRUCTURE_TABLES) * len(module.STRUCTURE_COLUMNS) + len(
        module.OVERRIDE_COLUMNS
    ) == 12


def test_0043_has_no_template_changes():
    """AC-504：`0043` 零模板变更（不出现 `prompt_templates` 的 UPDATE）。"""
    source = (ROOT / "migrations" / "versions" / MIGRATION_FILE).read_text(
        encoding="utf-8-sig"
    )

    assert "prompt_templates" not in source
    assert "UPDATE" not in source.upper()


# ---------------------------------------------------------------- AC-483 列存在 / 可空 / 无默认值


@pytest.mark.parametrize("table", (*STRUCTURE_TABLES, OVERRIDE_TABLE))
def test_ac_483_columns_are_nullable_without_default(table: str):
    """12 列全部可空、无 `server_default`、注释与 ORM 逐字一致。"""
    info = _column_info(table)
    expected_columns = _new_columns_by_table()[table]

    for column in expected_columns:
        assert column in info, f"{table} 缺列 {column}"
        assert info[column]["nullable"] == "YES", f"{table}.{column} 应可空"
        assert info[column]["default"] is None, (
            f"{table}.{column} 不应有默认值（会回填假值）：{info[column]['default']!r}"
        )
        assert info[column]["comment"] == EXPECTED_COMMENTS[column], (
            f"{table}.{column} 注释漂移：{info[column]['comment']!r}"
        )


def test_ac_483_legacy_rows_keep_new_columns_null(
    db: Session,
):
    """存量行（只填必需字段）新列恒 `NULL` —— 零回填。"""
    user = make_user(db)
    project = make_project(db)
    add_member(db, project, user, "project_admin")

    module = BaselineModule(
        project_id=project.id, name="存量模块", created_by=user.id
    )
    db.add(module)
    db.flush()
    function = BaselineFunction(
        project_id=project.id,
        module_id=module.id,
        name="存量功能",
        created_by=user.id,
    )
    db.add(function)
    db.flush()
    point = BaselineFeaturePoint(
        project_id=project.id,
        function_id=function.id,
        name="存量功能点",
        created_by=user.id,
    )
    db.add(point)
    db.flush()

    for row in (module, function, point):
        assert row.function_desc is None, f"{type(row).__name__}.function_desc 应恒为 NULL"
        assert row.api_info is None, f"{type(row).__name__}.api_info 应恒为 NULL"


# ---------------------------------------------------------------- AC-504 迁移往返（真跑）


def test_ac_504_round_trip_drops_and_restores_twelve_columns():
    """真跑 `downgrade 0042` → 12 列都没了 → `upgrade head` → 12 列回来。"""
    try:
        down = _alembic("downgrade", "0042")
        assert down.returncode == 0, f"downgrade 失败：\n{down.stdout}\n{down.stderr}"

        for table, columns in _new_columns_by_table().items():
            info = _column_info(table)
            for column in columns:
                assert column not in info, f"downgrade 后 {table}.{column} 仍在"
            # 既有列原样保留（只删 12 个新列，不误伤）
            if table == OVERRIDE_TABLE:
                assert "entity_name" in info, f"downgrade 误删了 {table}.entity_name"
                assert "matched_target_id" in info, (
                    f"downgrade 误删了 {table}.matched_target_id"
                )
            else:
                assert "description" in info, f"downgrade 误删了 {table}.description"
                assert "ui_elements" in info, f"downgrade 误删了 {table}.ui_elements"
        print("[断言] downgrade 0042：12 个新列全部消失、既有列保留")

        up = _alembic("upgrade", "head")
        assert up.returncode == 0, f"upgrade 失败：\n{up.stdout}\n{up.stderr}"

        for table, columns in _new_columns_by_table().items():
            info = _column_info(table)
            for column in columns:
                assert column in info, f"upgrade 后 {table}.{column} 没回来"
                assert info[column]["nullable"] == "YES"
                assert info[column]["default"] is None
        print("[断言] upgrade head：12 个新列原样回来（仍可空、无默认值）")
    finally:
        # 无论断言成不成都把库拉回 head（中途失败不能让后续用例跑在 0042 上）
        _alembic("upgrade", "head")


def test_ac_483_alembic_check_has_no_drift_on_new_columns():
    """本次 12 列零漂移（ORM 的 `comment=` 与迁移逐字一致）。

    仓库有一批既有的历史注释漂移，`alembic check` 的 exit code 恒非 0 →
    用 `scripts/check_migration.py` 只复核本次的 12 列（精确粒度，既有漂移不误报）。
    """
    columns: list[str] = []
    for table, names in _new_columns_by_table().items():
        columns.extend(f"{table}.{name}" for name in names)

    result = subprocess.run(
        [
            sys.executable,
            "scripts/check_migration.py",
            "--skip-upgrade",
            *[arg for column in columns for arg in ("--column", column)],
        ],
        cwd=str(ROOT),
        env={**os.environ, "DB_DSN": _dsn()},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    assert result.returncode == 0, (
        f"本次 12 列有结构漂移：\n{result.stdout}\n{result.stderr}"
    )
    assert "零漂移" in result.stdout
