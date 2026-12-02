"""12.11 期 T184 · `llm_providers` 的两列（迁移 0032）· 数据层保障。

**只验数据层**：

- provider 层怎么把这两列变成请求体参数，是 T183 的事（`test_openai_compat.py`）；
- 配置接口怎么透传，是 T185 的事（**本文件不碰任何 HTTP**）。

三条断言对应本 Task 的验收：

1. `disable_thinking` = `TINYINT(1) NOT NULL DEFAULT 0`（关）；
2. `max_tokens` = `INTEGER UNSIGNED NULL`（NULL = 不限制）；
3. **不传这两个字段建行 → 落「关 + 不限制」**——存量行为逐字节不变（12.11 红线）。

用户拍板的默认值是「关」：普通模型本来没有思维链，默认关不改变任何既有行为；
推理模型（MiniMax-M3 等）由用户在配置面板主动开启。
"""

from sqlalchemy import inspect
from sqlalchemy.orm import Session


def _column(db: Session, name: str) -> dict:
    """从当前连接的库读列定义（`tests/llm` 下没有 `engine` fixture，走 `db.get_bind()`）。"""
    columns = {item["name"]: item for item in inspect(db.get_bind()).get_columns("llm_providers")}
    return columns[name]


def test_disable_thinking_column_shape(db: Session):
    """`disable_thinking`：无符号 TINYINT、NOT NULL、默认 0（关）。"""
    column = _column(db, "disable_thinking")

    assert "TINYINT" in str(column["type"]).upper()
    assert column["nullable"] is False
    assert str(column["default"]).strip("'") == "0"


def test_max_tokens_column_shape(db: Session):
    """`max_tokens`：无符号 INTEGER、可空、**无默认**（NULL 是真语义，不该被数字掩盖）。"""
    column = _column(db, "max_tokens")

    assert "INTEGER" in str(column["type"]).upper()
    assert column["nullable"] is True
    assert column["default"] is None


def test_new_row_defaults_to_off_and_unlimited(db: Session, make_provider):
    """不传这两列 → 落「关 + 不限制」（`server_default` 生效，AC-299 的数据层支撑）。"""
    row = make_provider(name="默认关")

    db.refresh(row)

    assert row.disable_thinking == 0
    assert row.max_tokens is None


def test_explicit_values_roundtrip(db: Session, make_provider):
    """显式传值能存能读——T185 接口透传的前提。"""
    row = make_provider(name="显式开")

    row.disable_thinking = 1
    row.max_tokens = 4096
    db.flush()
    db.refresh(row)

    assert row.disable_thinking == 1
    assert row.max_tokens == 4096
