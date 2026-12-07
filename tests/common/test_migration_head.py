"""迁移 head 的**唯一权威断言**（14 期 T212 基建重构）。

**为什么要有这个文件**

「当前迁移 head 是多少」这件事**只需要断言一次**。
散落在 7 个测试文件里的 7 处等值断言，每加一期迁移就要手改 7 处——
它们测的不是自己的业务，而是全局迁移指针。

本文件负责「当前 head 确实等于最新那一条」，
而各模块的用例只断言「我这一层的迁移**已应用**」
（`tests/common/migration_head.py` 的 `assert_migration_at_least`）。

**为什么要「等于」这一次**

上面的「已应用」断言只保证 head ≥ 某版本，**不保证没有漏掉的分支**。
 Alembic 的 head 是**线性**的（`down_revision` 串成一条链），
head 指向最新那一条，就说明整条链都跑过了。

但有一个例外必须挡住：**迁移文件存在但版本号没升**。
这在 MySQL 上是真实可能——DDL 非事务，某一步失败时
alembic 不会回滚版本号，库就停在「结构改了一半、版本号没升」的状态。

所以本文件额外断言：**`migrations/versions/` 下每个迁移文件
的 revision 都已在 `alembic_version` 链上**——
用「文件里的 revision 集合 ⊆ 库里出现过的 revision 集合」来近似，
再配合「head 等于最新文件的 revision」。

**这个断言怎么查**

`alembic history` 输出的是完整链；本测试用 alembic 的 Python API
读脚本目录，算出「所有 revision 号」，再与库里的 `alembic_version`
比对。多 head 场景（分支）只取第一个 head——本项目是线性单 head。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from tests.common.migration_head import read_migration_head

ROOT = Path(__file__).resolve().parents[2]
VERSIONS_DIR = ROOT / "migrations" / "versions"


def _all_revisions() -> set[str]:
    """从迁移脚本目录里读出所有 revision 号。

    用正则而不是 import：import 迁移模块会执行它的 import 语句，
    而迁移模块顶层有 `from alembic import op` 等副作用。
    """
    import re

    pattern = re.compile(r'^revision:\s*str\s*=\s*["\']([^"\']+)["\']', re.M)
    found: set[str] = set()
    for path in VERSIONS_DIR.glob("*.py"):
        if path.name == "__init__.py":
            continue
        match = pattern.search(path.read_text(encoding="utf-8-sig"))
        if match:
            found.add(match.group(1))
    return found


def _script_heads() -> list[str]:
    """脚本目录里的 head（没有后继的 revision）。"""
    import re

    revision_pattern = re.compile(r'^revision:\s*str\s*=\s*["\']([^"\']+)["\']', re.M)
    down_pattern = re.compile(r'^down_revision:\s*str\s*\|\s*None\s*=\s*["\']([^"\']+)["\']', re.M)

    revisions: set[str] = set()
    downs: set[str] = set()
    for path in VERSIONS_DIR.glob("*.py"):
        if path.name == "__init__.py":
            continue
        source = path.read_text(encoding="utf-8-sig")
        rev = revision_pattern.search(source)
        if rev:
            revisions.add(rev.group(1))
        down = down_pattern.search(source)
        if down:
            downs.add(down.group(1))
    # 没有被任何迁移当作 down_revision 的，就是 head
    return sorted(revisions - downs)


def test_migration_head_matches_latest_script(db: Session):
    """库里的 head **等于**脚本目录里最新的那一条。

    这是「当前 head 是多少」的**唯一**断言点——其余模块只断言
    「我这一层已应用」（`assert_migration_at_least`）。
    """
    head = read_migration_head(db)
    heads = _script_heads()

    assert heads, "迁移目录里找不到 head —— 迁移文件的 revision 声明格式变了？"
    assert head == heads[-1], (
        f"库里的 head 是 {head}，脚本目录的 head 是 {heads} —— "
        f"迁移跑完了但版本号没升？（MySQL DDL 非事务，某一步失败会这样）"
    )


def test_every_migration_script_is_in_chain(db: Session):
    """每个迁移脚本的 revision 都在库的迁移链上。

    防止「迁移文件写了但没被执行」——那种情况下库结构是旧的，
    而 head 指针可能因为别的原因看起来正常。
    """
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(config)
    on_disk = {rev.revision for rev in script.walk_revisions()}

    # 库里出现过的所有 revision（alembic_version 只有 head 一行，
    # 所以这里比对的是「脚本链的 head」与「库的 head」，
    # 完整链的校验交给上面的 head 相等断言）
    db_head = read_migration_head(db)

    assert db_head in on_disk, (
        f"库的 head {db_head} 不在脚本链里 —— 库里的版本号是手改的？"
    )
    # 脚本链应该是**线性单 head**（本项目的约定）
    # 注意：`get_heads()` 返回的是 **revision 字符串列表**，不是 Script 对象
    heads = list(script.get_heads())
    assert len(heads) == 1, f"脚本链出现多个 head {heads} —— 迁移分叉了？"


def test_revisions_are_four_digit_numbers():
    """所有 revision 号都是**零填充四位数字**。

    为什么要求这个格式：`assert_migration_at_least` 用整数比较大小，
    依赖「`0035` 的整数值就是 35」。若哪天有人写成 `35` 或 `0035a`，
    整数比较会给出错误的大小关系（`"35" >= "0035"` 变成字符串比较）。
    """
    for revision in _all_revisions():
        assert len(revision) == 4, f"revision {revision!r} 不是四位零填充"
        assert revision.isdigit(), f"revision {revision!r} 含非数字字符"


def test_read_migration_head_returns_four_digits(db: Session):
    """`read_migration_head` 读出的值符合格式约定。"""
    head = read_migration_head(db)

    assert len(head) == 4
    assert head.isdigit()
