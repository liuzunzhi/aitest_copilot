"""迁移文件静态检查：**不连库、不执行 DDL**，纯 AST 分析。

**这个脚本解决什么**

14 期 T212 实跑时连续踩到 4 个坑，其中 3 个属于「工具缺陷」——
它们每次都会被重新踩一遍，因为没有任何机制在提交前拦住它们：

| 坑 | 表现 | 后果 |
|---|---|---|
| **方言类型误用** | `sa.BigInteger(unsigned=True)` | `TypeError: BigInteger() takes no arguments`，**且报错发生在 DDL 已执行之后**（MySQL DDL 非事务）→ 库停在半成品状态，得手工回滚重跑 |
| **`alter_column` 属性重置** | 漏 `existing_type` / `comment` / `server_default` | 报 `All MySQL CHANGE/MODIFY COLUMN operations require the existing type`；漏 `comment` 则是**静默**把列注释清成空串 |
| **CHECK 约束配对缺失** | 只 `drop_constraint` 没 `create`，或反之 | upgrade / downgrade 不对称，回滚时才炸 |

**为什么用 AST 而不是正则**

正则会被注释、字符串、换行格式骗过去。AST 看的是**真正的调用**，
误报率接近零，且能在提交前秒级跑完（35 个迁移文件 < 0.5 秒）。

**为什么不用「跑一遍迁移试试」**

迁移是**非事务 DDL**——跑失败时库已经改了一半。静态检查是唯一的
「跑之前就知道对不对」的时机。

检查项
------

| # | 检查 | 级别 |
|---|---|---|
| C1 | generic 类型带非白名单参数（`sa.BigInteger(unsigned=True)`） | ERROR |
| C2 | `op.alter_column` 缺 `existing_type` | ERROR |
| C3 | `op.alter_column` 缺 `comment` | WARN |
| C4 | `op.alter_column` 缺 `server_default` | WARN |
| C5 | CHECK 约束在同一文件内 drop / create 不配对 | WARN |
| C6 | `op.add_column` 缺 `comment` | WARN |

C1 / C2 是 ERROR（必炸）；C3 ~ C6 是 WARN（可能静默出问题）。

**C1 的判定方式不是硬编码名单**：脚本在运行时**真实构造**每个
`sa.*` 类型、试着用非白名单参数实例化，捕获 `TypeError` 即判定
「这个类型不吃这个参数」。这样 SQLAlchemy 升级导致行为变化时，
判定也跟着变，不会写死名单过期。

**白名单**：`length`（`String` / `Enum` / `ARRAY` 等有长度概念的类型）、
`fsp`（MySQL 方言的 `DATETIME(fsp=3)`）、`timezone`、`as_uuid`、`dimensions`。
其余参数一律不允许出现在 `sa.*` generic 类型上。

用法：

    .\\.venv\\Scripts\\python.exe scripts\\check_migrations.py
    .\\.venv\\Scripts\\python.exe scripts\\check_migrations.py --strict   # WARN 也算失败

退出码：0 = 无 ERROR（`--strict` 下要求连 WARN 都没有）；1 = 有问题。

**这个脚本不替代 `check_migration.py`**：
- 本脚本 = **迁移文件写得对不对**（跑之前）
- `check_migration.py` = **迁移后的库结构与 ORM 一不一致**（跑之后）
"""

from __future__ import annotations

import argparse
import ast
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = ROOT / "migrations" / "versions"

# `sa.*` generic 类型上**允许**出现的参数。
# 理由：`length` 是长度语义（String/Enum/ARRAY），
# `fsp` / `timezone` 是 MySQL 方言的时间精度语义，
# 其余都是「方言专属」——generic 类型不接受，必须用 `sqlalchemy.dialects.mysql` 的。
ALLOWED_TYPE_KWARGS = frozenset(
    {
        "length",
        "fsp",
        "timezone",
        "as_uuid",
        "dimensions",
    }
)

# `op.alter_column` 三个必须显式重复的属性（MySQL MODIFY COLUMN 是全量替换语义）。
ALTER_COLUMN_REQUIRED = ("existing_type",)
ALTER_COLUMN_RECOMMENDED = ("comment", "server_default")

# `op.add_column` 建议给注释——列注释是库结构里唯一的说明。
ADD_COLUMN_RECOMMENDED = ("comment",)


def _relative(path: Path) -> str:
    """尽量给出仓库内的相对路径；不在仓库内时给绝对路径。

    `path.relative_to(ROOT)` 在仓库外的路径上会抛 `ValueError`
    （测试用 `tmp_path` 就在仓库外），所以必须先判断。
    """
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


@dataclass(frozen=True)
class Finding:
    """一条检查结论。"""

    level: str  # ERROR / WARN
    code: str  # C1 / C2 ...
    path: str  # 相对路径
    line: int
    message: str

    def render(self) -> str:
        return f"[{self.level:5}] {self.code} {self.path}:{self.line} {self.message}"


def _dotted(node: ast.AST) -> str:
    """把 `a.b.c` 形式的节点还原成点分字符串；还原不了返回空串。"""
    parts: list[str] = []
    current = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if isinstance(current, ast.Name):
        parts.append(current.id)
        return ".".join(reversed(parts))
    return ""


def _kwarg_names(call: ast.Call) -> set[str]:
    """调用里的关键字参数名（`**kwargs` 展开的不算——无法静态判定）。"""
    return {kw.arg for kw in call.keywords if kw.arg is not None}


def _positional_types(call: ast.Call) -> list[str]:
    """调用里按位置传入的类型表达式（`sa.Column("x", sa.String(16))` 的第二个参数）。"""
    return [_dotted(arg) for arg in call.args[1:]]


class SqlalchemyTypeProbe:
    """运行时探测 `sa.*` **列类型**到底吃哪些参数。

    **不硬编码名单**——SQLAlchemy 升级后某个类型的签名变了，
    这里的判定跟着变，不会出现「名单过期导致误报/漏报」。

    **只管列类型**：`sa.ForeignKeyConstraint` / `sa.CheckConstraint` /
    `sa.PrimaryKeyConstraint` / `sa.UniqueConstraint` 是**约束容器**，
    它们的参数（`name` / `ondelete` / `referential_action` …）与列类型
    完全两套语义，绝不能混判——否则 192 条误报能把真问题淹掉。
    """

    # SQLAlchemy 的约束容器 / 列构造器：参数语义与列类型完全两套，绝不能混判——
    # 否则误报能把真问题淹掉（实测 `sa.ForeignKeyConstraint(name=)` 会产出 192 条误报）。
    CONSTRAINT_CONTAINERS = frozenset(
        {
            "sa.Column",
            "sa.Constraint",
            "sa.ForeignKeyConstraint",
            "sa.PrimaryKeyConstraint",
            "sa.UniqueConstraint",
            "sa.CheckConstraint",
            "sa.Computed",
            "sa.Identity",
            "sa.Index",
            "sa.table",
            "sa.text",
            "sa.func",
        }
    )

    def __init__(self) -> None:
        import sqlalchemy as sa

        self._sa = sa
        self._cache: dict[str, bool] = {}

    def is_type_like(self, type_path: str) -> bool:
        """是否是一个「列类型」构造器（而不是约束容器 / 辅助函数）。

        判定方式：`sa.X` 是**类**且**不是**约束容器。
        不靠 `__visit_name__`（它是 `'big_integer'` 这类类型名，不是 `'type'`）。
        """
        if type_path in self.CONSTRAINT_CONTAINERS:
            return False
        parts = type_path.split(".")
        if len(parts) != 2 or parts[0] != "sa":
            # 不是 `sa.X` 形态（自定义类型 / 别名），不判定。
            return False
        target = getattr(self._sa, parts[1], None)
        if target is None:
            return False
        # 列类型是类；`sa.text` / `sa.func` 是函数（已在容器名单里挡掉）
        return isinstance(target, type)

    def rejects(self, type_path: str, kwarg: str) -> bool:
        """该列类型是否**不接受**这个参数。"""
        key = f"{type_path}.{kwarg}"
        if key in self._cache:
            return self._cache[key]

        parts = type_path.split(".")
        target = getattr(self._sa, parts[1], None)
        if target is None:
            self._cache[key] = False
            return False

        try:
            target(**{kwarg: True})
        except TypeError:
            # 不接受 → 判定为「误用」
            self._cache[key] = True
        except Exception:
            # 其它异常（如 Enum 缺必填参数）说明参数本身不是问题
            self._cache[key] = False
        else:
            self._cache[key] = False
        return self._cache[key]


class MigrationVisitor(ast.NodeVisitor):
    """走一遍迁移文件的 AST，收集违规点。"""

    def __init__(self, path: Path, probe: SqlalchemyTypeProbe) -> None:
        self.path = path
        self.rel = _relative(path)
        self.probe = probe
        self.findings: list[Finding] = []
        # CHECK 约束名的建/删记录，用来判配对
        self._check_created: dict[str, int] = {}
        self._check_dropped: dict[str, int] = {}

    def _report(
        self, level: str, code: str, node: ast.AST, message: str
    ) -> None:
        self.findings.append(
            Finding(
                level=level,
                code=code,
                path=self.rel,
                line=getattr(node, "lineno", 0),
                message=message,
            )
        )

    # ---------------------------------------------------------- 类型误用

    def _check_type_call(self, node: ast.Call) -> None:
        """`sa.X(...)` 的参数检查（只对**列类型**判定，约束容器不判）。"""
        path = _dotted(node.func)
        if not path.startswith("sa."):
            return
        if not self.probe.is_type_like(path):
            return
        for kwarg in sorted(_kwarg_names(node)):
            if kwarg in ALLOWED_TYPE_KWARGS:
                continue
            if self.probe.rejects(path, kwarg):
                self._report(
                    "ERROR",
                    "C1",
                    node,
                    f"{path}(...) 不接受参数 `{kwarg}=` —— "
                    f"方言专属参数必须用 sqlalchemy.dialects.mysql 的类型"
                    f"（如 BIGINT(unsigned=True) / INTEGER(unsigned=True)）",
                )

    def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
        self._check_type_call(node)
        self._check_op_call(node)
        self.generic_visit(node)

    # ---------------------------------------------------------- op.* 调用

    def _check_op_call(self, node: ast.Call) -> None:
        func = _dotted(node.func)
        if not func.startswith("op."):
            return
        kwargs = _kwarg_names(node)

        if func == "op.alter_column":
            for required in ALTER_COLUMN_REQUIRED:
                if required not in kwargs:
                    self._report(
                        "ERROR",
                        "C2",
                        node,
                        f"op.alter_column 缺 `{required}=` —— MySQL 的 "
                        f"MODIFY COLUMN 要求带上已有类型，不写直接报错；"
                        f"且前序 DDL 已执行（MySQL DDL 非事务），库会停在半成品状态",
                    )
            for recommended in ALTER_COLUMN_RECOMMENDED:
                if recommended not in kwargs:
                    self._report(
                        "WARN",
                        "C3" if recommended == "comment" else "C4",
                        node,
                        f"op.alter_column 缺 `{recommended}=` —— MySQL 的 "
                        f"MODIFY COLUMN 是全量替换语义，未显式指定的属性会被重置"
                        f"（漏 comment 会静默把列注释清成空串）",
                    )

        elif func == "op.add_column":
            # `comment` 写在**列定义**上（`sa.Column(..., comment=...)`），
            # 不是 `add_column` 的参数——判错位置会全是误报。
            if not self._column_defs_have_comment(node):
                self._report(
                    "WARN",
                    "C6",
                    node,
                    "op.add_column 的列定义缺 `comment=` —— "
                    "库结构里唯一的说明就是列注释，缺了后人看不懂这列是干什么的",
                )

        elif func == "op.create_check_constraint":
            name = self._first_str_arg(node)
            if name:
                self._check_created[name] = node.lineno

        elif func == "op.drop_constraint":
            # 只有 `type_="check"` 才是 CHECK 约束；`type_="foreignkey"` 等
            # 是外键，不参与 C5 配对判定。
            if self._constraint_type(node) != "check":
                return
            name = self._first_str_arg(node)
            if name:
                self._check_dropped[name] = node.lineno

    @staticmethod
    def _constraint_type(node: ast.Call) -> str:
        """`op.drop_constraint(..., type_="check")` 的 `type_` 值。"""
        for kw in node.keywords:
            if kw.arg == "type_" and isinstance(kw.value, ast.Constant):
                return str(kw.value.value)
        return ""

    @staticmethod
    def _column_defs_have_comment(node: ast.Call) -> bool:
        """`op.add_column` 传进来的列定义里有没有 `comment=`。

        两种写法都算有：
        - `op.add_column(t, sa.Column("x", sa.String(8), comment="…"))`
        - `op.add_column(t, sa.Column("x", sa.String(8)), comment="…")`
        """
        # 写法二：comment 直接挂在 add_column 上
        if "comment" in _kwarg_names(node):
            return True
        # 写法一：comment 挂在内部的 sa.Column 上
        for arg in node.args[1:]:
            if isinstance(arg, ast.Call):
                for kw in arg.keywords:
                    if kw.arg == "comment":
                        return True
        return False

    @staticmethod
    def _first_str_arg(node: ast.Call) -> str | None:
        """取第一个位置参数（约束名 / 表名）。"""
        if node.args and isinstance(node.args[0], ast.Constant):
            value = node.args[0].value
            if isinstance(value, str):
                return value
        return None

    # ---------------------------------------------------------- CHECK 配对

    def finalize(self) -> None:
        """文件看完后判 CHECK 约束的建/删是否配对。

        只在**同一个文件内**判——跨文件配对是正常的
        （`0028` 建、`0035` 改）。
        """
        for name, line in sorted(self._check_created.items()):
            if name not in self._check_dropped:
                self.findings.append(
                    Finding(
                        level="WARN",
                        code="C5",
                        path=self.rel,
                        line=line,
                        message=(
                            f"CHECK 约束 `{name}` 在本文件里 create 了但没 drop —— "
                            f"downgrade 时它会原样留着，与新加的同名约束冲突"
                        ),
                    )
                )

        for name, line in sorted(self._check_dropped.items()):
            if name not in self._check_created:
                self.findings.append(
                    Finding(
                        level="WARN",
                        code="C5",
                        path=self.rel,
                        line=line,
                        message=(
                            f"CHECK 约束 `{name}` 在本文件里 drop 了但没 create —— "
                            f"upgrade 后这个约束就没了，CHECK 保护失效"
                        ),
                    )
                )


def check_file(path: Path, probe: SqlalchemyTypeProbe) -> list[Finding]:
    """检查单个迁移文件。"""
    try:
        # `utf-8-sig`：Windows 上被记事本 / PowerShell 重写过的文件会带 BOM，
        # 用纯 `utf-8` 读会在首字符前留下 U+FEFF，导致 ast.parse 直接报
        # "invalid non-printable character" —— **整个文件静默跳过检查**。
        source = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        return [
            Finding(
                level="ERROR",
                code="C0",
                path=_relative(path),
                line=0,
                message=f"文件读取失败：{exc}",
            )
        ]
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        return [
            Finding(
                level="ERROR",
                code="C0",
                path=_relative(path),
                line=exc.lineno or 0,
                message=f"文件语法错误，无法解析：{exc.msg}",
            )
        ]
    visitor = MigrationVisitor(path, probe)
    visitor.visit(tree)
    visitor.finalize()
    return visitor.findings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="迁移文件静态检查（不连库、不执行 DDL）"
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="WARN 也算失败（CI 用）",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="只检查指定文件（默认检查 migrations/versions 下全部）",
    )
    args = parser.parse_args()

    if args.paths:
        targets = [Path(p).resolve() for p in args.paths]
        missing = [p for p in targets if not p.is_file()]
        if missing:
            for p in missing:
                print(f"[FAIL] 文件不存在：{p}")
            return 1
    else:
        if not MIGRATIONS_DIR.is_dir():
            print(f"[FAIL] 迁移目录不存在：{MIGRATIONS_DIR}")
            return 1
        targets = sorted(MIGRATIONS_DIR.glob("*.py"))

    probe = SqlalchemyTypeProbe()
    findings: list[Finding] = []
    for path in targets:
        findings.extend(check_file(path, probe))

    errors = [f for f in findings if f.level == "ERROR"]
    warns = [f for f in findings if f.level == "WARN"]

    print(f"[ .. ] 扫描 {len(targets)} 个迁移文件")
    for finding in findings:
        print(finding.render())

    print()
    print(f"结论：{len(errors)} 个 ERROR，{len(warns)} 个 WARN")
    if errors:
        print("     ERROR 必炸（方言类型误用 / alter_column 缺 existing_type）。")
        return 1
    if warns and args.strict:
        print("     --strict 模式：WARN 也算失败。")
        return 1
    if warns:
        print("     WARN 是「可能静默出问题」，建议一并修掉。")
        return 0
    print("     迁移文件静态检查全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
