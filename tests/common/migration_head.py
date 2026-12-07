"""迁移 head 断言的**统一口径**（14 期 T212 基建重构）。

**这个文件解决什么**

「迁移 head 是 XXXX」这个断言散落在 7 个测试文件里，每加一期迁移就要
**手改 7 处**。14 期 T212 加 `0035` 时，7 处里有 6 处是写死等值，
全部转红——它们测的**根本不是自己的业务**，而是全局迁移指针。

历史上已经有人踩过这个坑并给出正解：
`tests/automation/test_migration.py` 早就写着「不低于 `0024`」
（09 期 T111 的注释里明确说了「10 期建了 `0025` 之后它必然失效」）。

**为什么之前没有收口**：正解只在那一个文件里，其余 6 处仍是等值断言。
本期把正解抽成公共函数，7 处全部改用它。

**为什么用「不低于」而不是「等于」**

| 写法 | 语义 | 新增迁移时 |
|---|---|---|
| `== "0035"` | 「此刻的 head 恰好是 0035」 | **必然失效**（要手改 7 处） |
| `>= 24` | 「0024 已应用」 | **永远有效** |

后者才是这些用例真正想断言的事实——它们所在模块的迁移**已经落地**。
「当前 head 到底是多少」由 `tests/common/test_migration_head.py`
一处断言即可（那是另一件事，见下）。

**迁移版本号是零填充的四位数字串**（`0035`），
所以「不低于」用**整数比较**：`int("0035") >= 35`。
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session


def read_migration_head(db: Session) -> str:
    """读库里的当前迁移 head（形如 `"0035"`）。"""
    row = db.execute(text("SELECT version_num FROM alembic_version")).first()
    assert row is not None, "alembic_version 表为空 —— 库还没跑过迁移？"
    return str(row[0])


def assert_migration_at_least(db: Session, revision: str) -> None:
    """断言「指定迁移**已应用**」。

    与写死等值的区别：这个断言在**后续期新增迁移后依然成立**，
    不会每加一期迁移就红一片。

    ```python
    def test_migration_head_is_0035(db: Session):
        assert_migration_at_least(db, "0035")
    ```
    """
    head = read_migration_head(db)
    # 迁移版本号是零填充数字串（"0035"），转 int 才能比大小
    assert int(head) >= int(revision), (
        f"迁移 head 是 {head}，低于期望的 {revision} —— "
        f"该模块的迁移尚未应用？"
    )
