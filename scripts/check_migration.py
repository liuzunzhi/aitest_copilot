"""迁移结构复核：只报「本次涉及的表 / 列 / 索引」的结构漂移。

**这个脚本解决两个真踩过的坑**（13 期 T193）：

1. **探针脚本误连业务库执行 DDL** —— 为了确认 MySQL 上 `drop_constraint`
   的行为，直接对 `aitest_copilot_clean` 执行了 `op.drop_index`，
   把唯一索引真删了，正式迁移随之报 1091。
   → 改完迁移必须**复核结构**，不能只看「迁移跑通了」。

2. **`alter_column` 重置未显式指定的属性** —— MySQL 的 `MODIFY COLUMN`
   是全量替换语义：`add_column` 设的列注释会被 `alter_column` 清成空串，
   `alembic check` 报 `modify_comment` 漂移。

**为什么不直接看 `alembic check` 的 exit code**

仓库里有一批**既有历史漂移**（`automation_assets` / `document_chapter_links` /
`documents` / `test_points` 等旧表），`alembic check` 对它们会一直报错，
exit code 恒为 1。直接拿 exit code 当判据等于没用。

**为什么不按表过滤**：同一张表可能既有历史漂移又有本期新增漂移。
以 `incremental_conclusions` 为例，`chapter_title` 的注释是**历史遗留**
（只写在 ORM、`0013` 迁移没写），而 `0034` 改的是 `status` 列——
按表过滤会把历史漂移误判成本次新增。

所以用**三种精确粒度**（可混用）：

| 参数 | 匹配对象 | 适用场景 |
|---|---|---|
| `--column TABLE.COLUMN` | 某一列（`'t.c'` 或 `'t', 'c'` 两种渲染） | 改既有表的列（T193 的 `status`） |
| `--name NAME` | 任意标识（索引 / 唯一键 / CHECK 名） | 改索引或约束（`uk_iconclusions_unique`） |
| `--table TABLE` | 整表 | **只用于新表**（表刚建，任何漂移都是本次的） |

**既有漂移不会误报**：`2026-12-04` 实跑确认，`incremental_conclusions.chapter_title`
是历史漂移；用 `--column incremental_conclusions.status` 不会命中它。

用法（DSN 从当前环境继承，与 alembic 一致：`DB_DSN` 环境变量优先于 `.env`）：

    .\\.venv\\Scripts\\python.exe scripts\\check_migration.py --column incremental_conclusions.status
    .\\.venv\\Scripts\\python.exe scripts\\check_migration.py --column a.b --name uk_xxx
    .\\.venv\\Scripts\\python.exe scripts\\check_migration.py --table new_table
    .\\.venv\\Scripts\\python.exe scripts\\check_migration.py --column a.b --skip-upgrade

退出码：0 = 本次目标零漂移；1 = 有漂移或执行失败。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 用 `python -m alembic` 而不是 .venv\\Scripts\\alembic.exe：
# 不写死虚拟环境路径，换机器 / 换 Python 版本都不用改。
PYTHON = sys.executable

# `alembic check` 检出差异时的固定文案（用来区分「是漂移」还是「执行出错」）。
DRIFT_MARKER = "New upgrade operations detected"

# 汇总行的前缀：这些行把**所有**漂移挤在一行里（既有 + 本次），
# 不能当作「本次新增」的确凿证据，只作兜底提示。
_SUMMARY_PREFIXES = ("ERROR", "FAILED")


def run_alembic(*args: str) -> subprocess.CompletedProcess[str]:
    """跑一条 alembic 命令，环境变量原样继承（含 `DB_DSN`）。"""
    return subprocess.run(
        [PYTHON, "-m", "alembic", *args],
        cwd=str(ROOT),
        env={**os.environ},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _markers(args: argparse.Namespace) -> dict[str, list[str]]:
    """每个检查目标 → 它在 alembic 输出里的匹配串。

    返回 `dict[标签, (匹配串列表, 是否允许汇总行命中)]`。

    **为什么要「是否允许汇总行命中」**（14 期 T212 实跑踩到的坑）：

    alembic check 的输出分两种：

    - **具体行**：`Detected column comment 'test_cases.updated_at'` —— 带表名前缀，
      可以精确定位；
    - **汇总行**：`ERROR ... [('modify_comment', None, 'test_cases', 'updated_at', ...)]`
      —— 把**所有**漂移挤在一行里。

    原来的实现对 `--name updated_at` 用 `'{name}'` 匹配，于是**汇总行**里
    任何一处提到 `updated_at` 都会命中 —— 而 `test_cases.updated_at` 是
    **历史漂移**，与本次改动无关，却让复核脚本报 FAIL，误导人去查
    根本不相关的东西。

    所以规则是：

    | 目标写法 | 具体行 | 汇总行 | 理由 |
    |---|---|---|---|
    | `--column TABLE.COLUMN` | 匹配 | 匹配 | 汇总行形态 `'<table>', '<col>'` 能定位 |
    | `--name TABLE.NAME` | 匹配 | 匹配 | 同上 |
    | `--name NAME`（无表名） | 匹配 | **不匹配** | 汇总行里无法判断属于哪张表，必然误报 |
    """
    targets: dict[str, tuple[list[str], bool]] = {}
    for column in args.column:
        if "." not in column:
            raise SystemExit(f"--column 必须写成 TABLE.COLUMN，收到：{column}")
        table, col = column.rsplit(".", 1)
        # 两种渲染形态都要匹配：
        #   Detected column comment 'incremental_conclusions.status'
        #   ('modify_comment', None, 'incremental_conclusions', 'status', ...)
        targets[f"列 {column}"] = (
            [f"'{table}.{col}'", f"'{table}', '{col}'"],
            True,
        )
    for name in args.name:
        # **支持 `TABLE.NAME` 限定**（14 期 T212 实跑踩到的坑）。
        #
        # 原来只匹配 `'{name}'`，于是 `--name updated_at` 会命中
        # `test_cases.updated_at` —— 那是**历史漂移**，与本次改动无关，
        # 却让复核脚本报 FAIL，误导人去查根本不相关的东西。
        #
        # 限定写法 `--name document_chapter_links.updated_at` 只匹配
        # 带表名前缀的形态，天然不会跨表误命中。
        if "." in name:
            table, ident = name.rsplit(".", 1)
            targets[f"标识 {name}"] = (
                [f"'{table}.{ident}'", f"'{table}', '{ident}'"],
                True,
            )
        else:
            # 不带表名限定：只认具体行（`'test_cases.updated_at'` 里的
            # 点分形态不会被 `'{name}'` 命中），汇总行一律不认。
            targets[f"标识 {name}"] = ([f"'{name}'"], False)
    for table in args.table:
        # 带引号匹配，避免 `idx_iconclusions_analysis` 这类名字误命中。
        targets[f"整表 {table}"] = ([f"'{table}'", f"'{table}."], True)
    return targets


def _match(output: str, markers: list[str]) -> tuple[list[str], list[str]]:
    """返回 (具体行, 汇总行)。

    具体行 = alembic 逐个打印的 `Detected ...` 行（精确、可读）；
    汇总行 = `ERROR / FAILED` 打头、把全部漂移挤在一起的那行（只作兜底）。
    """
    detail: list[str] = []
    summary: list[str] = []
    for line in output.splitlines():
        text = line.strip()
        if not text or not any(marker in text for marker in markers):
            continue
        if text.startswith(_SUMMARY_PREFIXES):
            summary.append(text)
        else:
            detail.append(text)
    return detail, summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="迁移结构复核（只报本次涉及的表/列/索引，既有历史漂移不误报）"
    )
    parser.add_argument(
        "--column",
        action="append",
        default=[],
        metavar="TABLE.COLUMN",
        help="本次改动的列，如 incremental_conclusions.status（可重复）",
    )
    parser.add_argument(
        "--name",
        action="append",
        default=[],
        metavar="NAME",
        help="本次改动的索引 / 唯一键 / CHECK 名（可重复）",
    )
    parser.add_argument(
        "--table",
        action="append",
        default=[],
        metavar="TABLE",
        help="整表检查，**只用于新表**（既有表会有历史漂移误报，可重复）",
    )
    parser.add_argument(
        "--skip-upgrade",
        action="store_true",
        help="跳过 `alembic upgrade head`（库已在 head 时用）",
    )
    args = parser.parse_args()

    if not (args.column or args.name or args.table):
        parser.error("至少给一个 --column / --name / --table")

    targets = _markers(args)
    dsn_hint = os.environ.get("DB_DSN", "（未设置，将读 .env）")
    print(f"[ .. ] 目标库 DSN：{dsn_hint}")

    if not args.skip_upgrade:
        print("[ .. ] alembic upgrade head")
        upgraded = run_alembic("upgrade", "head")
        if upgraded.returncode != 0:
            print(upgraded.stdout)
            print(upgraded.stderr)
            print("[FAIL] 迁移升级失败，先修迁移再谈结构复核")
            return 1
        print("[ OK ] 已到 head")

    print("[ .. ] alembic check")
    checked = run_alembic("check")
    output = f"{checked.stdout}\n{checked.stderr}"

    # 区分「有结构漂移」与「执行本身出错」（连不上库 / 配置炸了）。
    has_drift = DRIFT_MARKER in output
    if checked.returncode != 0 and not has_drift:
        print(output[-3000:])
        print("[FAIL] alembic check 执行失败（不是结构漂移，是环境或配置问题）")
        return 1

    failures = 0
    for label, (markers, allow_summary) in targets.items():
        detail, summary = _match(output, markers)
        if detail:
            failures += 1
            print(f"[FAIL] {label} 有结构漂移：")
            for line in detail[:5]:
                print(f"       {line[:300]}")
            if len(detail) > 5:
                print(f"       ……（共 {len(detail)} 行命中）")
        elif summary and allow_summary:
            # 只在汇总行里出现：几乎不可能是「本次新增」，
            # 但保守起见仍提示，让人去看完整的 alembic check 输出。
            failures += 1
            print(f"[FAIL] {label} 在汇总行里出现（疑似漂移，请看完整输出）")
        elif summary:
            # 汇总行命中但**不允许**汇总行判定（无表名限定的 `--name`）：
            # 汇总行把**所有**漂移挤在一起，无法判断这条属于哪张表——
            # 报 FAIL 会误导人去查不相关的东西。给出提示但不计入失败。
            print(
                f"[WARN] {label} 只在汇总行里出现，无法确认归属表 —— "
                f"请改用 `--name TABLE.{label.split()[-1]}` 精确复核（本次不计入失败）"
            )
        else:
            print(f"[ OK ] {label} 与 ORM 一致（无漂移）")

    print()
    if failures:
        print(f"结论：{failures} 个目标有漂移。")
        print("     重点查 alter_column 是否重复给了 existing_type / server_default / comment")
        print("     （MySQL 的 MODIFY COLUMN 会重置未显式指定的属性，见验证约定 §3.6）")
        return 1

    print("结论：本次涉及的表 / 列 / 索引结构零漂移（既有历史漂移不影响判定）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
