"""大模型配置：关闭思维链开关 + 输出 token 上界（12.11 期 T184）

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-02

给 `llm_providers` 加两列：

1. `disable_thinking`（`TINYINT(1) NOT NULL DEFAULT 0`）——关闭推理模型的思维链；
2. `max_tokens`（`INTEGER UNSIGNED NULL`）——输出 token 上界，NULL 表示不限制。

**为什么需要这两列**：12.11 期实测（2026-12-02）引用图 AI 分析 504，
根因是 MiniMax-M3 这类**推理模型**的 `<think>` 思维链烧光了整个超时预算——
3885 字符的 prompt 跑满 60 秒、输出 27359 字符，其中 99% 是思维链，
JSON 答案一个字都没写。加 `thinking:{"type":"disabled"}` 后 5.7 秒返回。
provider 层（T183）已支持这两个参数，本迁移把它们落到配置里，
让「按配置生效」成为可能（T185 才把它接到接口上）。

**为什么默认值是 0（关）**：用户拍板。普通模型本来就没有思维链，
默认关掉不会改变任何既有行为；推理模型属于少数派，且用户最清楚自己在用什么，
由他在配置面板里主动勾选更合适——**避免「静默改变模型输出质量」**。

**为什么 `disable_thinking` 可以一步加 NOT NULL**（与 0028 的坑不同）：

0028 踩的是 **`alter_column` 收紧**——把已有列从可空改成 NOT NULL，
若表里存在 NULL 行，MySQL 直接报 1138。那里的对策才是「先可空 → 回填 → 收紧」。

这里是从无到有 `add_column` 且**带 `server_default=0`**：
MySQL 会用默认值回填**当时已有的所有行**，加列那一刻列里就不可能有 NULL，
所以一步 NOT NULL 是安全的。存量配置读出来就是 `disable_thinking = 0`
——**存量行为逐字节不变**（12.11 期红线）。

**`max_tokens` 保持可空**：NULL 的语义是「不限制」，
provider 层（`OpenAICompatProvider`）对 `None` 的处理就是**不发这个键**，
与改造前的请求体逐字节一致。不给它 `server_default` 也是这个原因——
NULL 是真语义，不该被某个数字掩盖。

**downgrade 直接删两列**：这两列都是本期新增的纯加法字段，
没有其他表 / 索引 / 约束引用它们，删掉不会留下孤儿数据。
（与 `0028` 那种「先删残留行再动结构」不同——那里删的是**行**，
这里删的是**列**，列一删数据自然跟着没了。）
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ① 关闭思维链：NOT NULL + server_default 回填存量行为 0（关）
    op.add_column(
        "llm_providers",
        sa.Column(
            "disable_thinking",
            mysql.TINYINT(unsigned=True),
            nullable=False,
            server_default=sa.text("0"),
            comment="关闭推理模型的思维链（结构化 JSON 任务用）",
        ),
    )

    # ② 输出 token 上界：可空，NULL = 不限制（请求体不发 max_tokens）
    op.add_column(
        "llm_providers",
        sa.Column(
            "max_tokens",
            mysql.INTEGER(unsigned=True),
            nullable=True,
            comment="输出 token 上界；NULL 表示不限制",
        ),
    )


def downgrade() -> None:
    op.drop_column("llm_providers", "max_tokens")
    op.drop_column("llm_providers", "disable_thinking")
