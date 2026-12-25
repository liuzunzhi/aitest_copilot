"""匹配模板 Prompt 与后端清洗规则的**双向对齐**（15.5 期 T255 · AC-425 / AC-429；16 期 T274 · AC-471 / AC-480）。

| AC | 断言要点 |
|---|---|
| **AC-425** | `NOISE_RULE_CODES`（后端正则兜底）与模板 Prompt 的标题类关键词**双向包含**——删掉任一规则码或任一关键词，用例必须变红 |
| **AC-429** | 执行迁移 `0040` 后，模板 `version_no` 由 1 变 2 且 `system_prompt` 含【实体抽取口径】段；`downgrade` 后回到 1 且正文还原 |
| **AC-471** | 执行迁移 `0042` 后，模板 `version_no` = **3** 且正文含 `matched_target_id` / `matched_target_type` 两个契约键 |
| **AC-480** | `0042` 的降级**还原到 V2（不是 V1）**——V2 含 15.5 期的抽取口径段；降回 V1 会悄悄改变匹配行为 |

**逐字锚点分两类处理**（16 期 T274 · 改迁移文件的必答题）

| 类别 | 用例 | 处理 |
|---|---|---|
| 钉「历史迁移常量之间一致性」 | `test_ac_429_v1_constant_matches_0037_seed` / `test_ac_429_v2_is_v1_plus_section` | **不动**——`0037` / `0040` 零改动，这两条**应当仍然绿** |
| 钉「当前库状态」 | `test_ac_429_template_version_is_3` / `test_ac_471_db_prompt_matches_v3_constant` | 随 `0042` 升版同步 |
| 钉「`0040` 的降级行为」 | `test_downgrade_*` / `test_upgrade_*` / 往返用例 | **改指 `0042`**——正文升 V3 后 `0040` 的护栏会抛错（那是**预期行为**：它是历史快照） |

**为什么这两条必须钉住**

15.5 期的清洗是**双防线**（spec §3.6）：

| 防线 | 位置 | 漏了会怎样 |
|---|---|---|
| 前置口径 | Prompt 的【实体抽取口径】段 | 模型不听话 → 标题 / 表头 / 图注照样进库 |
| 确定性兜底 | `classify_noise` 的 6 条规则 | 规则没覆盖 → 由 Prompt 兜住 |

**任何一条都不许单独承担**。所以两边的对应关系必须**双向包含**：
- 后端加了新规则码但 Prompt 没提 → 模型照样产出那种垃圾；
- Prompt 提了新关键词但后端没规则 → 模型不产出，但正则也不兜底（口径漂移）。

**判据必须自包含**（`specs/验证约定.md` §3.8 铁律二）：
期望的规则码与关键词在本文件里**写死字面量**，
**不是**从被测模块的常量导出——否则删掉一个规则码时，
对应用例也跟着「消失」（用例数静默变少而全绿）。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.incremental.match_context import NOISE_RULE_CODES
from app.models.incremental import PromptTemplate

ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------- 期望值（写死字面量）

# 后端的 6 个规则码（顺序即判定顺序）。
EXPECTED_NOISE_RULE_CODES = (
    "CAPTION_NUMBERED",
    "CAPTION_NEAR_IMAGE",
    "CODE_BLOCK_LEAD",
    "TABLE_SEPARATOR",
    "TABLE_HEADER",
    "LIST_INTRO",
)

# Prompt 里必须出现的**标题类关键词**（每条对应一类会被清洗的行）。
#
# **判据自包含**：这份清单写死在这里，不从 `match_context` 导出——
# 删掉任一关键词时对应用例会红（而不是「用例跟着消失」）。
EXPECTED_PROMPT_KEYWORDS = (
    "表X",
    "图X",
    "插图X",
    "示意图X",
    "流程图X",
    "代码块X",
    "清单X",
    "图注",
    "表格分隔行",
    "表头行",
    "代码块说明行",
)

MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"


def _load_migration(module_name: str, filename: str):
    """按文件路径加载迁移模块（迁移目录不是包，不能直接 import）。"""
    path = ROOT / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def migration_0040():
    """迁移 `0040` 的模块（纯函数部分用来测护栏，不碰库）。"""
    return _load_migration("m0040", "0040_match_prompt_extract_rules.py")


@pytest.fixture(scope="module")
def migration_0037():
    """迁移 `0037` 的模块（取 V1 正文的权威来源）。"""
    return _load_migration("m0037", "0037_incremental_match_results.py")


@pytest.fixture(scope="module")
def migration_0042():
    """迁移 `0042` 的模块（取 V3 正文的权威来源——历史快照/降级护栏用）。"""
    return _load_migration("m0042", "0042_match_template_v3.py")


@pytest.fixture(scope="module")
def migration_0044():
    """迁移 `0044` 的模块（取 V4 正文的权威来源——**当前库的正文由它承载**，17 期 T284）。"""
    return _load_migration("m0044", "0044_templates_v4_field_split.py")


def _template(db: Session) -> PromptTemplate:
    row = db.scalar(
        select(PromptTemplate).where(PromptTemplate.name == MATCH_TEMPLATE_NAME)
    )
    assert row is not None, f"匹配模板 {MATCH_TEMPLATE_NAME!r} 不存在"
    return row


# ---------------------------------------------------------------- AC-425 双向对齐


def test_ac_425_noise_rule_codes_are_exact():
    """后端规则码**逐条**与期望一致（顺序也钉死——顺序即判定优先级）。"""
    assert NOISE_RULE_CODES == EXPECTED_NOISE_RULE_CODES


def test_ac_425_prompt_contains_every_noise_rule_code(db: Session):
    """AC-425 正向：模板 Prompt **包含每一个规则码**。

    删掉任一规则码 → 本用例变红。
    """
    prompt = _template(db).system_prompt

    missing = [code for code in EXPECTED_NOISE_RULE_CODES if code not in prompt]
    assert not missing, f"Prompt 里缺这些规则码：{missing}"


def test_ac_425_prompt_contains_every_title_keyword(db: Session):
    """AC-425 正向：模板 Prompt **包含每一个标题类关键词**。

    删掉任一关键词 → 本用例变红。
    """
    prompt = _template(db).system_prompt

    missing = [word for word in EXPECTED_PROMPT_KEYWORDS if word not in prompt]
    assert not missing, f"Prompt 里缺这些关键词：{missing}"


def test_ac_425_prompt_has_no_unknown_rule_code(db: Session):
    """AC-425 反向：Prompt 里**不许出现未知规则码**。

    Prompt 提了后端不认的规则码 → 两边口径漂移（模型按不存在的规则收敛）。
    """
    prompt = _template(db).system_prompt

    found = [
        token
        for token in _rule_code_tokens(prompt)
        if token not in EXPECTED_NOISE_RULE_CODES
    ]
    assert not found, f"Prompt 里出现了未知规则码：{found}"


def test_ac_425_every_rule_code_has_a_matching_prompt_line(db: Session):
    """每个规则码在 Prompt 里都**独占一行**（不是混在一长句里）。

    独占一行 → 人能读得懂「这条规则对应哪个码」，
    也让「删一行」的变异能被断言抓到。
    """
    prompt = _template(db).system_prompt
    lines = prompt.splitlines()

    for code in EXPECTED_NOISE_RULE_CODES:
        assert any(
            line.strip().startswith(f"- {code}：") for line in lines
        ), f"规则码 {code} 没有独占一行的说明"


def _rule_code_tokens(prompt: str) -> list[str]:
    """从 Prompt 里抠出**形如规则码**的 token（全大写 + 下划线）。"""
    tokens = set()
    for line in prompt.splitlines():
        stripped = line.strip()
        if not stripped.startswith("- "):
            continue
        head = stripped[2:].split("：", 1)[0].split(":", 1)[0].strip()
        if head and head.replace("_", "").isupper() and head.isascii():
            tokens.add(head)
    return sorted(tokens)


# ---------------------------------------------------------------- AC-429 迁移升版


def test_ac_429_migration_is_at_least_0040(db: Session):
    """迁移 `0040` **已应用**（用「不低于」口径，后续期加迁移也不会红）。"""
    from tests.common.migration_head import assert_migration_at_least

    assert_migration_at_least(db, "0040")


def test_ac_429_template_version_is_3(db: Session):
    """匹配模板版本：**不低于 4**（`0042` 升到 3；17 期 `0044` 再把 3 升到 **4**）。"""
    template = _template(db)

    assert template.version_no >= 4


def test_ac_429_prompt_contains_extract_rules_section(db: Session):
    """AC-429：`system_prompt` 含【实体抽取口径】段。"""
    prompt = _template(db).system_prompt

    assert "【实体抽取口径】" in prompt
    assert "【后端清洗规则码】" in prompt


def test_ac_429_prompt_keeps_prefix_verbatim(db: Session):
    """前缀 `[MATCH_SYSTEM]` **逐字不变**（Mock 按前缀分流）。"""
    prompt = _template(db).system_prompt

    assert prompt.startswith("[MATCH_SYSTEM]")


def test_ac_429_v1_constant_matches_0037_seed(db: Session, migration_0037, migration_0040):
    """`0040` 里的 V1 正文与 `0037` 播种的那份**逐字一致**。

    **两份常量各写一份**（刻意不 import 0037）：迁移文件是**历史快照**，
    改 0037 会连带改 0040 —— 那等于让历史迁移跟着漂。
    这条断言就是那根「防漂移」的钉子。
    """
    assert migration_0040.MATCH_SYSTEM_PROMPT_V1 == migration_0037.MATCH_SYSTEM_PROMPT


def test_ac_429_v2_is_v1_plus_section(db: Session, migration_0040):
    """V2 = V1 **追加**抽取口径段（V1 的匹配规则一个字都没改）。"""
    v2 = migration_0040.MATCH_SYSTEM_PROMPT_V2

    assert v2.startswith(migration_0040.MATCH_SYSTEM_PROMPT_V1)
    assert migration_0040.EXTRACT_RULES_SECTION in v2


def test_ac_471_db_prompt_matches_v3_constant(db: Session, migration_0044):
    """库里的正文 = 迁移 `0044` 的 V4 常量（17 期 T284：V3 → V4 正文真的落地了）。

    **指向 `0044` 而不是 `0042`**：正文已升到 V4，`0042` 的 V3 常量是历史快照
    （`0042` 零改动——它降级时还原的正是那个 V3）。
    """
    template = _template(db)

    assert template.system_prompt == migration_0044.MATCH_SYSTEM_PROMPT_V4


# ---------------------------------------------------------------- 迁移护栏（纯函数）
#
# ⚠️ **钉的是 `0042`（当前 head）的护栏**，不是 `0040` 的——
# 模板正文已升到 V3，`0040` 的升版 / 降级护栏在 V3 上**会抛错**（那是**预期行为**：
# `0040` 是历史快照，只在旧版本区间内有效）。
# `0040` 自身的常量一致性由上面两条用例钉住（**它零改动**）。


def test_upgrade_is_idempotent(migration_0042):
    """已是 V3 时**幂等**：版本号不会推到 4。"""
    version, prompt = migration_0042.compute_match_upgrade(
        3, migration_0042.MATCH_SYSTEM_PROMPT_V3
    )

    assert version == 3
    assert prompt == migration_0042.MATCH_SYSTEM_PROMPT_V3


def test_upgrade_refuses_manually_edited_prompt(migration_0042):
    """正文被人手工改过 → **拒绝改写**（不让管理员的编辑无声消失）。"""
    with pytest.raises(RuntimeError) as excinfo:
        migration_0042.compute_match_upgrade(
            2, "[MATCH_SYSTEM] 管理员自己改过的正文"
        )

    assert "拒绝" in str(excinfo.value)


def test_downgrade_refuses_when_version_is_not_3(migration_0042):
    """降级护栏：`version_no` 不是 3 → **拒绝降级**。

    管理员把模板改成了别的版本后，用 V2 覆盖会静默抹掉他的编辑。
    """
    with pytest.raises(RuntimeError) as excinfo:
        migration_0042.compute_match_downgrade(
            2, migration_0042.MATCH_SYSTEM_PROMPT_V2
        )

    assert "拒绝降级" in str(excinfo.value)


def test_downgrade_refuses_when_prompt_was_edited(migration_0042):
    """正文不是 V3（被人改过）→ **拒绝降级**。"""
    with pytest.raises(RuntimeError) as excinfo:
        migration_0042.compute_match_downgrade(
            3, "[MATCH_SYSTEM] 管理员自己改过的正文"
        )

    assert "拒绝" in str(excinfo.value)


def test_downgrade_restores_v2(migration_0042):
    """正常路径：V3 → **V2**，版本号回 2（**不是 V1**）。"""
    version, prompt = migration_0042.compute_match_downgrade(
        3, migration_0042.MATCH_SYSTEM_PROMPT_V3
    )

    assert version == 2
    assert prompt == migration_0042.MATCH_SYSTEM_PROMPT_V2


def test_0040_downgrade_still_works_after_0042_downgrade(migration_0040, migration_0042):
    """`0042` 降级后，`0040` 的降级护栏**仍然成立**（C7 / R4）。

    `0040` 的降级护栏要求 `version_no == 2` 且正文 == `0040` 的 V2 常量。
    `0042` 若把正文还原到 **V1**（而不是 V2），这里就会抛错 → `0041 → 0040`
    的降级链断掉 → 迁移往返验证过不了。
    """
    version, prompt = migration_0042.compute_match_downgrade(
        3, migration_0042.MATCH_SYSTEM_PROMPT_V3
    )

    # `0042` 降级后的状态，正是 `0040` 降级护栏期待的「旧版本区间」
    assert version == 2
    assert prompt == migration_0040.MATCH_SYSTEM_PROMPT_V2
    # `0040` 的降级护栏接受它（不抛错）
    down_version, down_prompt = migration_0040.compute_downgrade(version, prompt)
    assert down_version == 1
    assert down_prompt == migration_0040.MATCH_SYSTEM_PROMPT_V1


# ---------------------------------------------------------------- 迁移往返（真跑）


def test_ac_480_downgrade_upgrade_round_trip(
    migration_0040, migration_0042, migration_0044
):
    """`downgrade 0042 → 0041` → `upgrade head` 往返后，模板**回到 V3 / version_no=3**。

    **真跑迁移**：用**子进程**跑 `alembic`（父进程里跑会污染全局 logging）。

    **为什么必须用子进程**：`migrations/env.py` 里有 `fileConfig(config.config_file_name)`
    ——它按 `alembic.ini` **重置整个 logging 配置**，且 `disable_existing_loggers`
    默认是 `True`。在父进程里跑一次 alembic，`app.incremental.match_context`
    的 logger 就被**禁用**了，后续用例的 `caplog` 断言（如 AC-422 的
    「保守回退必须打 WARNING」）会**假红**——一个用例污染另一个用例。

    ⚠️ **跑之前必须确认库里是 V3**：本用例**假定**迁移已应用
    （`test_ac_429_template_version_is_3` 钉住这个前提）。

    **AC-480 的关键断言**：降级后正文 == **`0040` 的 V2 常量（不是 V1）**——
    降回 V1 会**悄悄改变匹配行为**（丢掉 15.5 期的抽取口径段）。
    """
    import os
    import subprocess
    import sys

    env = {**os.environ}
    env.setdefault(
        "DB_DSN",
        "mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/"
        "aitest_copilot_clean?charset=utf8mb4",
    )

    def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

    from app.common.db import get_engine

    engine = get_engine()
    with engine.connect() as connection:
        current = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalar()
    # **用「不低于」口径**（`tests/common/migration_head.py` 的统一约定）：
    # 本用例要断言的是「`0042` 已应用」，**不是**「全局 head 恰好是 0042」。
    # 写死等值 = 每加一期迁移就要手改这里（15.6 期加 `0041` 时它就红了）
    # ——它测的根本不是自己的业务，而是全局迁移指针。
    assert int(current) >= 42, f"库里 head 是 {current}，本用例假定 0042 已应用"

    down = _alembic("downgrade", "0041")
    assert down.returncode == 0, f"downgrade 失败：{down.stdout}\n{down.stderr}"

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT version_no, system_prompt FROM prompt_templates "
                "WHERE name = :name"
            ),
            {"name": MATCH_TEMPLATE_NAME},
        ).first()
    assert row is not None
    # **AC-480：降级还原到 V2（`version_no == 2`），正文逐字等于 `0040` 的 V2 常量**
    assert int(row[0]) == 2
    assert str(row[1]) == migration_0040.MATCH_SYSTEM_PROMPT_V2
    # 明确断言「不是 V1」（V1 不含 15.5 期的抽取口径段）
    assert str(row[1]) != migration_0040.MATCH_SYSTEM_PROMPT_V1

    up = _alembic("upgrade", "head")
    assert up.returncode == 0, f"upgrade 失败：{up.stdout}\n{up.stderr}"

    with engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT version_no, system_prompt FROM prompt_templates "
                "WHERE name = :name"
            ),
            {"name": MATCH_TEMPLATE_NAME},
        ).first()
    assert row is not None
    # 17 期 T284：`upgrade head` 走到 `0044` → 模板回到 **V4 / version_no=4**
    assert int(row[0]) == 4
    assert str(row[1]) == migration_0044.MATCH_SYSTEM_PROMPT_V4
