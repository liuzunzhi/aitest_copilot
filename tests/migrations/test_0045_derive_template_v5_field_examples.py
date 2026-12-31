"""迁移 `0045` 的用例（18 期 T297 · AC-508 / AC-509）。

| AC | 断言要点 |
|---|---|
| **AC-508** | `0045` 零 DDL、只改推导模板正文；V5 输出 JSON 示例含 `function_desc` / `api_info`；V4 规则 1~13 逐字保留；新库 up/down(0044)/up 往返；`0044` 零改动 |
| **AC-509** | 模型按 V5 输出两键 → 候选落库/采纳到基线三层往返逐字一致；详情接口返回；「功能描述」有值可见（空值隐藏）；「补充说明」顺序稳定 |

**判据自包含**（`specs/验证约定.md` §3.8 铁律二）：期望的键名 / 规则编号 / 关键短语
写死在本文件里，**不是**从迁移模块常量导出。V4 的**防漂移钉子**（`0045` 的 V4 副本
== `0044` 的 V4 常量）单独钉一条。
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

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_FILE = "0045_derive_template_v5_field_examples.py"

MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"
DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"

# `0045` 允许出现的 op.* 调用（只读 + UPDATE，零 DDL）
ALLOWED_OP_CALLS = {"get_bind", "execute"}

# 期望的 V5 输出 JSON 示例两键（写死字面量；三层对象各一次）
EXPECTED_JSON_KEYS = ('"function_desc":"..."', '"api_info":"..."')
EXPECTED_KEY_OCCURRENCES = 3

# V4 规则 1~13 的关键锚点（写死字面量，证明 V4 规则原句逐字保留）
EXPECTED_RULE_ANCHORS = (
    "1. 只抽正文里明确写到的内容，不要臆造、不要补全常识；",
    "2. 章节是背景介绍、没有可抽取的功能时，输出 {\"modules\": []}；",
    "3. 名称用文档里的原词，不要改写；",
    "4. ui_elements 填界面上的具体控件（输入框、按钮、列表、图标等）；",
    "5. constraints 填限制条件（仅支持什么、有哪些限制）；",
    "6. expected_results 填操作后的预期结果；",
    "7. description 填上面三项都装不下的补充信息（如性能要求、兼容性）；",
    "8. 正文里没提到的某一项就留空字符串，不要臆造；",
    "9. 不要输出 JSON 之外的任何内容。",
    "10. 【结果区分】",
    "11. 找回密码、验证码校验、扫码登录这类同一界面内的附属能力",
    "12. 【字段分工】",
    "13. 【接口信息】",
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
def m0045():
    return _load_migration("m0045", MIGRATION_FILE)


@pytest.fixture(scope="module")
def m0044():
    """`0044` 的模块（V4 正文的权威来源——本迁移要逐字对齐它）。"""
    return _load_migration("m0044", "0044_templates_v4_field_split.py")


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


def _read_template_from_db(name: str) -> tuple[int, str] | None:
    """用短连接读模板当前 `(version_no, system_prompt)`（不压事务 MDL）。"""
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


# ---------------------------------------------------------------- 迁移图 / 零 DDL


def test_0045_revision_and_down_revision(m0045):
    """`0045` 的 `revision` / `down_revision` 写死（链：`0044` → `0045`）。"""
    assert m0045.revision == "0045"
    assert m0045.down_revision == "0044"


def test_0045_is_prompt_body_only_zero_ddl(m0045):
    """AC-508：`0045` **零 DDL** —— upgrade / downgrade 都不调 add/drop/alter 类 op。"""
    for func_name in ("upgrade", "downgrade"):
        calls = set(_op_calls(func_name))
        assert calls, f"{func_name} 里找不到 op.* 调用"
        assert calls <= ALLOWED_OP_CALLS, (
            f"{func_name} 出现 DDL 类 op 调用：{calls - ALLOWED_OP_CALLS}"
        )

    source = (ROOT / "migrations" / "versions" / MIGRATION_FILE).read_text(
        encoding="utf-8-sig"
    )
    for forbidden in ("op.add_column", "op.drop_column", "op.alter_column", "op.create_table"):
        assert forbidden not in source, f"`0045` 不应出现 {forbidden}"


def test_0045_v4_copy_matches_0044(m0045, m0044):
    """防漂移钉子：本文件的 V4 副本与 `0044` 的 V4 常量**逐字一致**。

    （迁移文件是历史快照，不许 import 别的迁移 → 两处刻意各写一份。）
    """
    assert m0045.DERIVE_SYSTEM_PROMPT_V4 == m0044.DERIVE_SYSTEM_PROMPT_V4


# ---------------------------------------------------------------- AC-508 V5 正文


def test_ac_508_derive_v5_contains_two_keys_in_output_example(m0045, m0044):
    """V5 输出 JSON 示例补 `function_desc` / `api_info` 两键（三层对象各一次）。"""
    v4 = m0044.DERIVE_SYSTEM_PROMPT_V4
    v5 = m0045.DERIVE_SYSTEM_PROMPT_V5

    assert v5.startswith("[DERIVE_SYSTEM]")
    assert len(v5) > len(v4)

    for key in EXPECTED_JSON_KEYS:
        assert v4.count(key) == 0, f"V4 示例不应已含 {key}"
        assert v5.count(key) == EXPECTED_KEY_OCCURRENCES, (
            f"V5 输出 JSON 示例里 {key} 应出现 {EXPECTED_KEY_OCCURRENCES} 次"
            f"（模块 / 功能 / 功能点三层），实际 {v5.count(key)}"
        )


def test_ac_508_derive_v5_only_changes_output_example_and_preserves_rules(m0045, m0044):
    """R35：V5 **只改输出 JSON 示例**；V4 规则 1~13 原句逐字保留。"""
    v4 = m0044.DERIVE_SYSTEM_PROMPT_V4
    v5 = m0045.DERIVE_SYSTEM_PROMPT_V5

    # 把 V5 的示例换回 V4 的示例 → 必须与 V4 逐字相等（证明只改了示例）
    assert v5.replace(m0045.V5_OUTPUT_EXAMPLE, m0045.V4_OUTPUT_EXAMPLE) == v4

    # 规则 1~13 的完整行逐字在 V5 里（不是改写）
    for anchor in EXPECTED_RULE_ANCHORS:
        assert anchor in v4, f"V4 缺规则锚点：{anchor[:40]}"
        assert anchor in v5, f"V5 丢了/改写了 V4 规则原句：{anchor[:40]}"

    # 逐行校验：除输出示例所在行外，V4 的每个非空行都逐字存在于 V5
    for line in v4.splitlines():
        if m0045.V4_OUTPUT_EXAMPLE in line:
            continue
        stripped = line.strip()
        if stripped:
            assert stripped in v5, f"V5 丢了 V4 原行：{stripped[:50]}"


def test_ac_508_derive_v5_rules_1_to_13_are_numbered_in_sequence(m0045):
    """规则 1~13 在 V5 里编号连续且顺序不变。"""
    v5 = m0045.DERIVE_SYSTEM_PROMPT_V5
    positions: list[int] = []
    for number in range(1, 14):
        match = re.search(rf"^{number}\. ", v5, flags=re.M)
        assert match is not None, f"V5 找不到规则 {number}."
        positions.append(match.start())
    assert positions == sorted(positions), "规则 1~13 顺序被打乱"


# ---------------------------------------------------------------- 纯函数：升版 / 降级 / 幂等 / 护栏


def test_derive_upgrade_v4_to_v5(m0045):
    version, prompt = m0045.compute_derive_upgrade(4, m0045.DERIVE_SYSTEM_PROMPT_V4)

    assert version == 5
    assert prompt == m0045.DERIVE_SYSTEM_PROMPT_V5


def test_derive_upgrade_is_idempotent(m0045):
    version, prompt = m0045.compute_derive_upgrade(5, m0045.DERIVE_SYSTEM_PROMPT_V5)

    assert version == 5
    assert prompt == m0045.DERIVE_SYSTEM_PROMPT_V5


def test_derive_upgrade_refuses_manually_edited_prompt(m0045):
    with pytest.raises(RuntimeError) as excinfo:
        m0045.compute_derive_upgrade(4, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_derive_upgrade_refuses_when_version_is_not_4(m0045):
    with pytest.raises(RuntimeError) as excinfo:
        m0045.compute_derive_upgrade(6, m0045.DERIVE_SYSTEM_PROMPT_V4)

    assert "不是 4" in str(excinfo.value)


def test_derive_downgrade_restores_v4(m0045, m0044):
    """AC-508：降级**逐字还原到 `0044` 的 V4 常量**。"""
    version, prompt = m0045.compute_derive_downgrade(
        5, m0045.DERIVE_SYSTEM_PROMPT_V5
    )

    assert version == 4
    assert prompt == m0044.DERIVE_SYSTEM_PROMPT_V4


def test_derive_downgrade_refuses_when_version_is_not_5(m0045):
    with pytest.raises(RuntimeError) as excinfo:
        m0045.compute_derive_downgrade(4, m0045.DERIVE_SYSTEM_PROMPT_V4)

    assert "拒绝降级" in str(excinfo.value)


def test_derive_downgrade_refuses_when_prompt_was_edited(m0045):
    with pytest.raises(RuntimeError) as excinfo:
        m0045.compute_derive_downgrade(5, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


# ---------------------------------------------------------------- 数据库：head 是 V5，匹配模板不动


def test_ac_508_db_head_derive_is_v5_and_match_template_unchanged(m0045, m0044):
    """AC-508：匹配模板在 head 仍是 V4；推导模板保留 V5 的成果（18 期 T297）。

    19 期 T309 新增 `0046`（推导模板 V5→V6，只追加两句）后，head 上的
    推导模板是 V6、版本号 6 —— 本用例改为断言 0045 的成果（匹配模板 V4 +
    推导模板仍含 V5 输出 JSON 示例与字段分工段），精确 V5 逐字由
    `test_0046` 的 `downgrade 0045` 往返与本文件的 `upgrade 0045` 钉住。
    """
    derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
    assert derive is not None, f"模板 {DERIVE_TEMPLATE_NAME!r} 不存在"
    assert derive[0] >= 5, f"推导模板 version_no 应 ≥ 5，实际 {derive[0]}"
    assert m0045.V5_OUTPUT_EXAMPLE in derive[1], "推导模板丢了 V5 输出 JSON 示例"
    assert "12. 【字段分工】" in derive[1]
    assert "13. 【接口信息】" in derive[1]

    match = _read_template_from_db(MATCH_TEMPLATE_NAME)
    assert match is not None, f"模板 {MATCH_TEMPLATE_NAME!r} 不存在"
    assert match[0] == 4, (
        f"匹配模板不应被 0045 改动（仍应为 V4 / version_no=4），实际 {match[0]}"
    )
    assert match[1] == m0044.MATCH_SYSTEM_PROMPT_V4


# ---------------------------------------------------------------- AC-508 真跑往返


def test_ac_508_round_trip_restores_v4_then_v5(m0045, m0044):
    """真跑 `downgrade 0044` → 推导模板逐字还原 V4（匹配模板仍是 V4）
    → `upgrade 0045` → 推导模板逐字回到 V5 → `upgrade head` → 推导模板 >= V5
    （19 期 `0046` 只追加两句，V5 成果保留）。"""
    try:
        down = _alembic("downgrade", "0044")
        assert down.returncode == 0, f"downgrade 失败：\n{down.stdout}\n{down.stderr}"

        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None
        assert derive[0] == 4, f"降级后推导模板 version_no 应为 4，实际 {derive[0]}"
        assert derive[1] == m0044.DERIVE_SYSTEM_PROMPT_V4, (
            "降级后推导模板正文 != `0044` 的 V4 常量"
        )

        match = _read_template_from_db(MATCH_TEMPLATE_NAME)
        assert match is not None
        assert match[0] == 4 and match[1] == m0044.MATCH_SYSTEM_PROMPT_V4
        print("[断言] downgrade 0044：推导模板逐字还原 V4，匹配模板保持 V4")

        # 精确 V5：升到 0045（不直接 head —— head 已是 0046 的 V6）
        up = _alembic("upgrade", "0045")
        assert up.returncode == 0, f"upgrade 0045 失败：\n{up.stdout}\n{up.stderr}"

        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None
        assert derive[0] == 5, f"升级 0045 后推导模板 version_no 应为 5，实际 {derive[0]}"
        assert derive[1] == m0045.DERIVE_SYSTEM_PROMPT_V5

        match = _read_template_from_db(MATCH_TEMPLATE_NAME)
        assert match is not None
        assert match[0] == 4 and match[1] == m0044.MATCH_SYSTEM_PROMPT_V4
        print("[断言] upgrade 0045：推导模板逐字回到 V5（version_no=5），匹配模板仍为 V4")

        # 再升到 head（19 期 0046：V5→V6 只追加两句，V5 成果保留）
        head = _alembic("upgrade", "head")
        assert head.returncode == 0, f"upgrade head 失败：\n{head.stdout}\n{head.stderr}"
        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None
        assert derive[0] >= 5, f"升级 head 后推导模板 version_no 应 ≥ 5，实际 {derive[0]}"
        assert m0045.V5_OUTPUT_EXAMPLE in derive[1]
        match = _read_template_from_db(MATCH_TEMPLATE_NAME)
        assert match is not None
        assert match[0] == 4 and match[1] == m0044.MATCH_SYSTEM_PROMPT_V4
        print("[断言] upgrade head：推导模板 >= V5（V5 成果保留），匹配模板仍为 V4")
    finally:
        # 无论断言成不成都把库拉回 head（中途失败不能让后续用例跑在 0044 上）
        _alembic("upgrade", "head")
