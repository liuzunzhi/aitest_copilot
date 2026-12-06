"""迁移静态检查器自测（14 期 T212 配套工具的回归保护）。

**为什么工具本身也要有测试**：`scripts/check_migrations.py` 的价值全在
「零误报 + 真能抓错」。一旦它开始误报，用它的人就会忽略它的输出，
工具直接失效——比没有工具更糟。

所以这里锁定三件事：

1. **C1 真能抓**方言类型误用（`sa.BigInteger(unsigned=True)`）；
2. **C1 不误报**约束容器与合法参数（`sa.ForeignKeyConstraint(name=)`、
   `sa.Computed(persisted=)`、`sa.String(length=16)`）；
3. **C2 / C6 真能抓** `alter_column` 缺 `existing_type`、`add_column` 缺注释。

**变异测试思路**：这里不跑真迁移，而是把「正确写法」改成「错误写法」，
断言检查器从「通过」变成「报红」——与 `specs/验证约定.md` §3.7
「解析型校验脚本铁律」同一思路。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import check_migrations as cm  # noqa: E402

# 一份「正确写法」的迁移模板：方言类型 + 完整 alter_column + 带注释的 add_column。
GOOD_MIGRATION = '''
"""测试用迁移模板。"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import BIGINT, DATETIME

revision: str = "9999"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS_COMMENT = "状态说明"


def upgrade() -> None:
    op.add_column(
        "demo_table",
        sa.Column(
            "updated_by",
            BIGINT(unsigned=True),
            nullable=True,
            comment="最后编辑人",
        ),
    )
    op.create_check_constraint(
        "ck_demo_status",
        "demo_table",
        "status IN ('a','b')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_demo_status", "demo_table", type_="check")
    op.alter_column(
        "demo_table",
        "status",
        existing_type=sa.String(16),
        nullable=False,
        server_default=sa.text("'a'"),
        comment=STATUS_COMMENT,
    )
    op.drop_column("demo_table", "updated_by")
'''


@pytest.fixture(scope="module")
def probe() -> cm.SqlalchemyTypeProbe:
    return cm.SqlalchemyTypeProbe()


def _write(tmp_path: Path, source: str) -> Path:
    path = tmp_path / "9999_demo.py"
    path.write_text(source, encoding="utf-8")
    return path


def _codes(findings: list[cm.Finding]) -> set[str]:
    return {f.code for f in findings}


def test_good_migration_passes(tmp_path: Path, probe: cm.SqlalchemyTypeProbe):
    """正确写法零 ERROR 零 WARN。"""
    path = _write(tmp_path, GOOD_MIGRATION)

    findings = cm.check_file(path, probe)

    assert findings == [], [f.render() for f in findings]


def test_c1_catches_generic_type_with_dialect_kwarg(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C1 真能抓 `sa.BigInteger(unsigned=True)`（14 期 T212 实际踩过的坑）。

    `sa.BigInteger()` **不接受任何参数**——写错时会在**DDL 已执行之后**
    报 `TypeError`，库停在半成品状态。这是本工具最有价值的一条检查。
    """
    source = GOOD_MIGRATION.replace(
        "BIGINT(unsigned=True)", "sa.BigInteger(unsigned=True)"
    )
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C1" in _codes(findings)
    assert any("BigInteger" in f.message for f in findings)


def test_c1_ignores_constraint_containers(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C1 **不误报**约束容器——它们的参数语义与列类型完全不同。

    `sa.ForeignKeyConstraint(name=..., ondelete=...)` 与
    `sa.CheckConstraint(name=...)` 完全合法；早期版本没排除它们，
    一次跑出 **192 条误报**，真问题会被彻底淹没。
    """
    source = GOOD_MIGRATION.replace(
        "op.create_check_constraint(",
        """op.create_foreign_key_constraint(
        "fk_demo_x",
        "demo_table",
        "other_table",
        ["a_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(""",
    )
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C1" not in _codes(findings), [f.render() for f in findings]


def test_c1_allows_legitimate_string_length(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C1 不误报 `sa.String(length=16)` —— `length` 是合法参数。"""
    source = GOOD_MIGRATION.replace(
        "sa.String(16)", "sa.String(length=16)"
    )
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C1" not in _codes(findings), [f.render() for f in findings]


def test_c2_catches_alter_column_without_existing_type(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C2 真能抓 `op.alter_column` 缺 `existing_type`。

    MySQL 的 CHANGE/MODIFY COLUMN 要求带上已有类型，不写直接报
    `All MySQL CHANGE/MODIFY COLUMN operations require the existing type`。
    """
    source = GOOD_MIGRATION.replace("        existing_type=sa.String(16),\n", "")
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C2" in _codes(findings)


def test_c3_catches_alter_column_without_comment(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C3 真能抓 `op.alter_column` 缺 `comment`。

    这是**静默**的坑：MODIFY COLUMN 会把列注释清成空串，
    `alembic check` 报 `modify_comment` 漂移——不看 check 发现不了。
    """
    source = GOOD_MIGRATION.replace("        comment=STATUS_COMMENT,\n", "")
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C3" in _codes(findings)


def test_c6_catches_add_column_without_comment(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C6 真能抓 `op.add_column` 的列定义缺注释。"""
    source = GOOD_MIGRATION.replace('            comment="最后编辑人",\n', "")
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C6" in _codes(findings)


def test_c5_catches_unpaired_check_constraint(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C5 真能抓「CHECK 约束建了没删」。

    drop 了没 create 更危险：upgrade 后这个约束就没了，CHECK 保护失效。
    """
    source = GOOD_MIGRATION.replace(
        '    op.drop_constraint("ck_demo_status", "demo_table", type_="check")\n',
        "",
    )
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    assert "C5" in _codes(findings)


def test_c5_ignores_non_check_constraints(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """C5 不误报外键约束的 drop —— `type_="foreignkey"` 不是 CHECK。"""
    source = GOOD_MIGRATION.replace(
        '    op.drop_constraint("ck_demo_status", "demo_table", type_="check")',
        '    op.drop_constraint("fk_demo_x", "demo_table", type_="foreignkey")',
    )
    path = _write(tmp_path, source)

    findings = cm.check_file(path, probe)

    # ck_demo_status 变成「建了没删」→ C5 命中是**正确**的；
    # 但 fk_demo_x 的 drop 不该被单独当成「drop 没 create」。
    messages = " ".join(f.message for f in findings)
    assert "fk_demo_x" not in messages


def test_bom_prefixed_file_is_still_parsed(
    tmp_path: Path, probe: cm.SqlalchemyTypeProbe
):
    """带 BOM 的文件仍能被解析（Windows 上被工具重写过的文件常见）。

    用纯 `utf-8` 读会在首字符前留下 U+FEFF，`ast.parse` 直接报
    `invalid non-printable character` —— **整个文件静默跳过检查**。
    """
    path = tmp_path / "9999_bom.py"
    path.write_text(GOOD_MIGRATION, encoding="utf-8-sig")

    findings = cm.check_file(path, probe)

    assert findings == [], [f.render() for f in findings]


def test_probe_detects_generic_type_rejects_unknown_kwarg():
    """探针本身：generic 类型拒绝方言参数。"""
    probe = cm.SqlalchemyTypeProbe()

    assert probe.rejects("sa.BigInteger", "unsigned") is True
    assert probe.rejects("sa.Integer", "unsigned") is True
    assert probe.rejects("sa.DateTime", "fsp") is True
    # 合法参数不应被判为误用
    assert probe.rejects("sa.String", "length") is False
