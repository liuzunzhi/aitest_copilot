"""迁移 `0044` 的用例（17 期 T284 · AC-484 / AC-504）。

| AC | 断言要点 |
|---|---|
| **AC-484** | 推导模板 V4 含规则 12 / 13；**规则 5 / 7 / 10 是追加句**（V3 原句逐字保留） |
| **AC-504** | `0044` 只改 2 个模板正文（**零 DDL**）；downgrade **两条独立断言**（匹配模板 == V3 / 推导模板 == V3） |

**判据自包含**（`specs/验证约定.md` §3.8 铁律二）：期望的规则短语 / 契约键写死在本文件里，
**不是**从迁移模块常量导出。V3 的**防漂移钉子**（`0044` 的 V3 副本 == `0042` 的 V3 常量）单独钉一条。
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
from sqlalchemy.orm import Session

from app.common.db import get_engine

ROOT = Path(__file__).resolve().parents[2]
MIGRATION_FILE = "0044_templates_v4_field_split.py"

MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"
DERIVE_TEMPLATE_NAME = "基线推导·文档结构抽取"

# ---------------------------------------------------------------- 期望值（写死字面量）

# 匹配模板 V4 的 8 个契约键（与 `OUTPUT_REQUIREMENT` 完全相等——T290 的钉子会用到）。
EXPECTED_CONTRACT_KEYS = {
    "match",
    "has_history",
    "impact_level",
    "confidence",
    "reasons",
    "matched_target_id",
    "matched_target_type",
    "target_module_name",
}
_CONTRACT_KEY_PATTERN = re.compile(r'"([a-z_]+)"\s*:')

# 规则 5 / 7 / 10 的 V3 原句（逐字）
V3_RULE_UI_ELEMENTS = (
    "4. ui_elements 填界面上的具体控件（输入框、按钮、列表、图标等）；"
)
V3_RULE_DESCRIPTION = (
    "7. description 填上面三项都装不下的补充信息（如性能要求、兼容性）；"
)
V3_RULE_10_RESULT_DISTINCTION = (
    "10. 【结果区分】某内容是某个操作完成之后跳转、解锁的后续能力时"
    "（例如登录成功后进入文件上传界面），该能力本身不归属登录模块；"
    "登录功能的 expected_results 填写「登录成功，跳转至对应页面」，"
    "该后续能力单独归属于它自己的模块。"
)

# 规则 5 / 7 / 10 的 V4 追加句关键措辞（写死字面量）
V4_RULE_UI_ELEMENTS_APPEND_HINT = "`function_desc` 里不要复述控件名——控件名只写在这里。"
V4_RULE_DESCRIPTION_APPEND_HINT = "**`description` 不是兜底**"
V4_RULE_RESULT_APPEND_HINT = "判断依据是**上下文里能看到上游操作**"

# 规则 12（字段分工）关键措辞
EXPECTED_RULE_12_HINTS = (
    "12. 【字段分工】",
    "function_desc",
    "业务概述",
    "操作方式",
    "价值说明",
    "不得",
    "兜底",
    "constraints",
    "不塞接口信息",
    "ui_elements",
    "expected_results",
)

# 规则 13（接口信息 + 接口不独立成功能）关键措辞（评审 S-1：四段换行、不用分号、不带编号）
EXPECTED_RULE_13_HINTS = (
    "13. 【接口信息】",
    "api_info",
    "接口路径",
    "请求方式",
    "请求数据",
    "返回数据",
    "四段各占一行",
    "用换行分隔",
    "不要用分号",
    "不要加编号",
    "接口本身不独立成功能",
    "不是模块名",
)

# 匹配模板 V4 用词约束关键措辞
EXPECTED_NAMING_HINTS = (
    "target_module_name",
    "优先复用基线已有模块名",
    "必须用需求文档原词",
    "不得近义改写",
    "填不出来就填 null",
    "必须填 null",
)

# 0044 允许出现的 op.* 调用（只读 + UPDATE，零 DDL）
ALLOWED_OP_CALLS = {"get_bind", "execute"}


# ---------------------------------------------------------------- 工具


def _load_migration(module_name: str, filename: str):
    path = ROOT / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def m0044():
    return _load_migration("m0044", MIGRATION_FILE)


@pytest.fixture(scope="module")
def m0042():
    """`0042` 的模块（V3 正文的权威来源——本迁移要逐字对齐它）。"""
    return _load_migration("m0042", "0042_match_template_v3.py")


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


def test_0044_revision_and_down_revision(m0044):
    """`0044` 的 `revision` / `down_revision` 写死（链：`0042` → `0043` → `0044`）。"""
    assert m0044.revision == "0044"
    assert m0044.down_revision == "0043"


def test_0044_is_prompt_body_only_zero_ddl(m0044):
    """AC-504：`0044` **零 DDL** —— upgrade / downgrade 都不调 add/drop/alter 类 op。"""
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
        assert forbidden not in source, f"`0044` 不应出现 {forbidden}"


def test_0044_v3_copy_matches_0042(m0044, m0042):
    """防漂移钉子：本文件的 V3 副本与 `0042` 的 V3 常量**逐字一致**。

    （迁移文件是历史快照，不许 import 别的迁移 → 两处刻意各写一份。）
    """
    assert m0044.MATCH_SYSTEM_PROMPT_V3 == m0042.MATCH_SYSTEM_PROMPT_V3
    assert m0044.DERIVE_SYSTEM_PROMPT_V3 == m0042.DERIVE_SYSTEM_PROMPT_V3


# ---------------------------------------------------------------- AC-484 推导模板 V4


def test_ac_484_derive_v4_contains_rule_12_and_13(m0044):
    """AC-484：推导模板 V4 含规则 12（字段分工）与规则 13（接口信息）。"""
    v4 = m0044.DERIVE_SYSTEM_PROMPT_V4

    for hint in EXPECTED_RULE_12_HINTS:
        assert hint in v4, f"推导模板 V4 缺规则 12 关键措辞：{hint}"
    for hint in EXPECTED_RULE_13_HINTS:
        assert hint in v4, f"推导模板 V4 缺规则 13 关键措辞：{hint}"


def test_ac_484_derive_rules_12_13_follow_rule_11(m0044):
    """规则 12 / 13 的编号接在 V3 的 11 之后（顺序：11 → 12 → 13）。"""
    v4 = m0044.DERIVE_SYSTEM_PROMPT_V4

    at_11 = v4.index("11. 找回密码")
    at_12 = v4.index("12. 【字段分工】")
    at_13 = v4.index("13. 【接口信息】")
    assert at_11 < at_12 < at_13, "规则 12 / 13 必须排在规则 11 之后且顺序正确"


def test_ac_484_derive_v3_original_sentences_preserved_verbatim(m0044, m0042):
    """R34：规则 5 / 7 / 10 是**追加句**——V3 原句在 V4 里逐字保留（不是改写）。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3
    v4 = m0044.DERIVE_SYSTEM_PROMPT_V4

    # 三条原句先确认真在 V3 里（防止测试自己写错锚点）
    for original in (
        V3_RULE_UI_ELEMENTS,
        V3_RULE_DESCRIPTION,
        V3_RULE_10_RESULT_DISTINCTION,
    ):
        assert original in v3, f"V3 正文里找不到原句：{original[:30]}…"
        assert original in v4, f"V4 改写了 V3 原句（必须逐字保留）：{original[:30]}…"

    # 追加句确实存在（原句 + 追加句）
    for hint in (
        V4_RULE_UI_ELEMENTS_APPEND_HINT,
        V4_RULE_DESCRIPTION_APPEND_HINT,
        V4_RULE_RESULT_APPEND_HINT,
    ):
        assert hint in v4, f"V4 缺追加句：{hint}"


def test_ac_484_derive_v4_starts_with_prefix_and_is_longer(m0044, m0042):
    """V4 保留 `[DERIVE_SYSTEM]` 前缀（Mock 分流锚点），且比 V3 更长（只追加）。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3
    v4 = m0044.DERIVE_SYSTEM_PROMPT_V4

    assert v4.startswith("[DERIVE_SYSTEM]")
    assert len(v4) > len(v3)
    # V3 的每一句原句都还在（逐句检查：去空行后每行都在 V4 里能找到原句前缀/整行）
    for line in v3.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # 规则 5 / 7 / 10 所在行是「原句 + 追加」，其余行必须逐字整行存在
        if stripped in (V3_RULE_UI_ELEMENTS, V3_RULE_DESCRIPTION, V3_RULE_10_RESULT_DISTINCTION):
            continue
        assert stripped in v4, f"V4 丢了 V3 原行：{stripped[:40]}…"


# ---------------------------------------------------------------- AC-484 匹配模板 V4


def test_ac_484_match_v4_is_v3_plus_naming_section(m0044, m0042):
    """匹配模板 V4 = V3 **追加**【模块名用词约束】段（V3 前缀逐字不动）。"""
    v3 = m0042.MATCH_SYSTEM_PROMPT_V3
    v4 = m0044.MATCH_SYSTEM_PROMPT_V4

    assert v4.startswith(v3)
    assert len(v4) > len(v3)
    assert v4.startswith("[MATCH_SYSTEM]")


def test_ac_484_match_v4_contains_target_module_name_key(m0044):
    """匹配模板 V4 的契约键集合 == 8 个（补上 `target_module_name`，零差集）。"""
    v4 = m0044.MATCH_SYSTEM_PROMPT_V4

    keys = set(_CONTRACT_KEY_PATTERN.findall(v4))
    assert keys == EXPECTED_CONTRACT_KEYS, f"V4 契约键不一致：{keys}"


def test_ac_484_match_v4_contains_module_naming_hints(m0044):
    """匹配模板 V4 含用词约束两条 + `target_module_name` 填法说明。"""
    v4 = m0044.MATCH_SYSTEM_PROMPT_V4

    for hint in EXPECTED_NAMING_HINTS:
        assert hint in v4, f"匹配模板 V4 缺用词约束关键措辞：{hint}"


# ---------------------------------------------------------------- 纯函数：升版 / 降级 / 幂等 / 护栏


def test_match_upgrade_v3_to_v4(m0044):
    version, prompt = m0044.compute_match_upgrade(3, m0044.MATCH_SYSTEM_PROMPT_V3)

    assert version == 4
    assert prompt == m0044.MATCH_SYSTEM_PROMPT_V4


def test_match_upgrade_is_idempotent(m0044):
    version, prompt = m0044.compute_match_upgrade(4, m0044.MATCH_SYSTEM_PROMPT_V4)

    assert version == 4
    assert prompt == m0044.MATCH_SYSTEM_PROMPT_V4


def test_match_upgrade_refuses_manually_edited_prompt(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_match_upgrade(3, "[MATCH_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_match_upgrade_refuses_when_version_is_not_3(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_match_upgrade(5, m0044.MATCH_SYSTEM_PROMPT_V3)

    assert "不是 3" in str(excinfo.value)


def test_match_downgrade_restores_v3(m0044, m0042):
    """AC-504（匹配模板独立断言）：降级**逐字还原到 `0042` 的 V3 常量**。"""
    version, prompt = m0044.compute_match_downgrade(4, m0044.MATCH_SYSTEM_PROMPT_V4)

    assert version == 3
    assert prompt == m0042.MATCH_SYSTEM_PROMPT_V3


def test_match_downgrade_refuses_when_version_is_not_4(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_match_downgrade(3, m0044.MATCH_SYSTEM_PROMPT_V3)

    assert "拒绝降级" in str(excinfo.value)


def test_match_downgrade_refuses_when_prompt_was_edited(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_match_downgrade(4, "[MATCH_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_derive_upgrade_v3_to_v4(m0044):
    version, prompt = m0044.compute_derive_upgrade(3, m0044.DERIVE_SYSTEM_PROMPT_V3)

    assert version == 4
    assert prompt == m0044.DERIVE_SYSTEM_PROMPT_V4


def test_derive_upgrade_is_idempotent(m0044):
    version, prompt = m0044.compute_derive_upgrade(4, m0044.DERIVE_SYSTEM_PROMPT_V4)

    assert version == 4
    assert prompt == m0044.DERIVE_SYSTEM_PROMPT_V4


def test_derive_upgrade_refuses_manually_edited_prompt(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_derive_upgrade(3, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_derive_downgrade_restores_v3(m0044, m0042):
    """AC-504（推导模板独立断言）：降级**逐字还原到 `0042` 的 V3 常量**。"""
    version, prompt = m0044.compute_derive_downgrade(4, m0044.DERIVE_SYSTEM_PROMPT_V4)

    assert version == 3
    assert prompt == m0042.DERIVE_SYSTEM_PROMPT_V3


def test_derive_downgrade_refuses_when_version_is_not_4(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_derive_downgrade(3, m0044.DERIVE_SYSTEM_PROMPT_V3)

    assert "拒绝降级" in str(excinfo.value)


def test_derive_downgrade_refuses_when_prompt_was_edited(m0044):
    with pytest.raises(RuntimeError) as excinfo:
        m0044.compute_derive_downgrade(4, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


# ---------------------------------------------------------------- 数据库：head 是 V4


def test_ac_484_templates_at_head_are_v4(db: Session, m0044):
    """AC-484：匹配模板在 head 仍是 V4；推导模板保留 V4 字段分工段。

    18 期 T297 新增 `0045`（推导模板 V4→V5，只改输出 JSON 示例）后，
    head 上的推导模板是 V5、版本号 5 —— 本用例改为断言 0044 的成果
    （匹配模板 V4 + 推导模板仍保留 V4 规则段），精确 V4 逐字由
    `test_0045` 的 `downgrade 0044` 往返钉住。
    """
    match = _read_template_from_db(MATCH_TEMPLATE_NAME)
    assert match is not None, f"模板 {MATCH_TEMPLATE_NAME!r} 不存在"
    assert match[0] == 4, f"匹配模板 version_no 应为 4，实际 {match[0]}"
    assert match[1] == m0044.MATCH_SYSTEM_PROMPT_V4

    derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
    assert derive is not None, f"模板 {DERIVE_TEMPLATE_NAME!r} 不存在"
    assert derive[0] >= 4, f"推导模板 version_no 应 ≥ 4，实际 {derive[0]}"
    assert m0044.DERIVE_FIELD_SPLIT_SECTION in derive[1]


# ---------------------------------------------------------------- AC-504 真跑往返 + 两条独立断言


def test_ac_504_round_trip_restores_v3_with_two_independent_assertions(m0042, m0044):
    """真跑 `downgrade 0043` → **两条独立断言**（匹配模板 == V3 / 推导模板 == V3）
    → `upgrade 0044` → 两模板回到 V4 → `upgrade head` 后匹配模板仍 V4。"""
    try:
        down = _alembic("downgrade", "0043")
        assert down.returncode == 0, f"downgrade 失败：\n{down.stdout}\n{down.stderr}"

        # 独立断言 ①：匹配模板还原到 `0042` 的 V3 常量
        match = _read_template_from_db(MATCH_TEMPLATE_NAME)
        assert match is not None
        assert match[0] == 3, f"降级后匹配模板 version_no 应为 3，实际 {match[0]}"
        assert match[1] == m0042.MATCH_SYSTEM_PROMPT_V3, (
            "降级后匹配模板正文 != `0042` 的 V3 常量"
        )

        # 独立断言 ②：推导模板还原到 `0042` 的 V3 常量
        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None
        assert derive[0] == 3, f"降级后推导模板 version_no 应为 3，实际 {derive[0]}"
        assert derive[1] == m0042.DERIVE_SYSTEM_PROMPT_V3, (
            "降级后推导模板正文 != `0042` 的 V3 常量"
        )
        print("[断言] downgrade 0043：两模板各自逐字还原到 0042 的 V3 常量")

        up = _alembic("upgrade", "0044")
        assert up.returncode == 0, f"upgrade 0044 失败：\n{up.stdout}\n{up.stderr}"

        match = _read_template_from_db(MATCH_TEMPLATE_NAME)
        assert match is not None and match[0] == 4
        assert match[1] == m0044.MATCH_SYSTEM_PROMPT_V4
        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None and derive[0] == 4
        assert derive[1] == m0044.DERIVE_SYSTEM_PROMPT_V4
        print("[断言] upgrade 0044：两模板回到 V4（version_no=4）")

        # 后续迁移（18 期 T297 的 0045）不改匹配模板；推导模板升到 V5 仍保留 V4 规则段
        head = _alembic("upgrade", "head")
        assert head.returncode == 0, f"upgrade head 失败：\n{head.stdout}\n{head.stderr}"
        match = _read_template_from_db(MATCH_TEMPLATE_NAME)
        assert match is not None and match[0] == 4
        assert match[1] == m0044.MATCH_SYSTEM_PROMPT_V4
        derive = _read_template_from_db(DERIVE_TEMPLATE_NAME)
        assert derive is not None and derive[0] >= 4
        assert m0044.DERIVE_FIELD_SPLIT_SECTION in derive[1]
        print("[断言] upgrade head：匹配模板保持 V4；推导模板保留 V4 规则段")
    finally:
        # 无论断言成不成都把库拉回 head（中途失败不能让后续用例跑在 0043 上）
        _alembic("upgrade", "head")
