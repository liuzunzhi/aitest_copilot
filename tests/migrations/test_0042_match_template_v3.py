"""迁移 `0042` 的**纯函数**用例（16 期 T274 · AC-471 / AC-480 / AC-481）。

| AC | 断言要点 |
|---|---|
| **AC-471** | 匹配模板 V3 正文含 `matched_target_id` / `matched_target_type` 两个键，并写清「必须从候选清单里选 id，给不出就判 null」 |
| **AC-480** | `0042` 的降级**还原到 V2（不是 V1）**——V2 含 15.5 期的抽取口径段；降回 V1 会悄悄改变匹配行为 |
| **AC-481** | `0037` / `0040` / `0030` **零改动**：本迁移的 V1 / V2 / 推导模板 V2 与它们**逐字一致** |

**为什么这些用例全是纯函数（不碰库）**

迁移文件是**历史快照**——它一旦被跑过就会把内容写进库（铁律九）。
所以护栏 / 幂等 / 降级口径这些逻辑必须能在**不连库**的情况下被钉住：
`compute_upgrade` / `compute_downgrade` 是纯函数（`0040` 的同款写法），
直接喂「当前版本 + 当前正文」就能验。

**往返的真跑**（`alembic downgrade 0041` → `upgrade head`）在
`tests/incremental/test_match_prompt_alignment.py` 的
`test_ac_429_downgrade_upgrade_round_trip`（已改指 `0042`）里做。

**判据自包含**（`specs/验证约定.md` §3.8 铁律二）：
期望的键名 / 关键短语写死在本文件里，**不是**从被测模块的常量导出——
否则删掉一个键时对应用例也跟着「消失」（用例数静默变少而全绿）。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load_migration(module_name: str, filename: str):
    """按文件路径加载迁移模块（迁移目录不是包，不能直接 import）。"""
    path = ROOT / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def m0042():
    """迁移 `0042` 的模块（纯函数部分用来测护栏，不碰库）。"""
    return _load_migration("m0042", "0042_match_template_v3.py")


@pytest.fixture(scope="module")
def m0040():
    """迁移 `0040` 的模块（V2 常量的权威来源——本迁移要逐字对齐它）。"""
    return _load_migration("m0040", "0040_match_prompt_extract_rules.py")


@pytest.fixture(scope="module")
def m0037():
    """迁移 `0037` 的模块（V1 正文的权威来源）。"""
    return _load_migration("m0037", "0037_incremental_match_results.py")


@pytest.fixture(scope="module")
def m0030():
    """迁移 `0030` 的模块（推导模板正文的权威来源）。"""
    return _load_migration("m0030", "0030_derive_structured_template.py")


# ---------------------------------------------------------------- 期望值（写死字面量）

# 输出契约必须补的两个键（AC-471）。
EXPECTED_CONTRACT_KEYS = ("matched_target_id", "matched_target_type")

# 填法说明的关键措辞：模型必须知道「id 从候选清单里选，给不出就判 null」。
EXPECTED_FILL_HINTS = ("必须从", "候选", "null")

# T273 定稿的【实体抽取口径】里的关键句（写死字面量）。
EXPECTED_SHORT_NAME_HINTS = (
    "需求实体是功能名，不是段落正文",
    "只取第一个中文句号前的小标题",
    "抽不出短名时保留原名并标记「未收敛」",
)

# 推导模板【命名口径】里的关键句（写死字面量）。
EXPECTED_NAMING_HINTS = (
    "业务概念名",
    "不要照抄章节标题",
)

# 管理员 v4 的规则 9 未吸收的 4 句 —— 已并入【命名口径】（写死字面量）。
EXPECTED_ADMIN_MERGE_HINTS = (
    "同一个业务域",
    "界面容器",
    "语义完全重复的功能只保留一条",
    "跨章节",
    "不按章节切分",
)

# 管理员 v4 的规则 10（结果区分）—— 独立规则，编号 10（写死字面量）。
EXPECTED_ADMIN_RESULT_RULE_HINTS = (
    "10.",
    "结果区分",
    "跳转",
    "expected_results",
    "登录成功，跳转至对应页面",
)

# 管理员 v4 的规则 11（同界面附属能力）—— 独立规则，编号 11（写死字面量）。
EXPECTED_ADMIN_SUB_FEATURE_HINTS = (
    "11.",
    "找回密码",
    "验证码校验",
    "扫码登录",
    "子功能",
    "不升格为独立模块",
)


# ---------------------------------------------------------------- 迁移图


def test_ac_481_revision_and_down_revision(m0042):
    """`0042` 的 `revision` / `down_revision` 写死（迁移 head 必须是 0042）。"""
    assert m0042.revision == "0042"
    assert m0042.down_revision == "0041"


def test_ac_481_historical_migrations_are_untouched(m0042, m0040, m0037, m0030):
    """AC-481：历史迁移的常量与本迁移**逐字一致**（历史迁移本身零改动）。

    - 本迁移的 V1 == `0037` 播种的正文 == `0040` 的 V1；
    - 本迁移的 V2 == `0040` 的 V2（**降级必须还原到这个**）；
    - 本迁移的推导模板 V2 == `0030` 的正文（`0030` 自己的降级靠它精确匹配）。

    这三条钉住「两处刻意各写一份、不许互相 import」的防漂移。
    """
    assert m0042.MATCH_SYSTEM_PROMPT_V1 == m0037.MATCH_SYSTEM_PROMPT
    assert m0042.MATCH_SYSTEM_PROMPT_V1 == m0040.MATCH_SYSTEM_PROMPT_V1
    assert m0042.MATCH_SYSTEM_PROMPT_V2 == m0040.MATCH_SYSTEM_PROMPT_V2
    assert m0042.DERIVE_SYSTEM_PROMPT_V2 == m0030.NEW_SYSTEM_PROMPT


def test_ac_471_v3_is_v2_plus_two_sections(m0042):
    """V3 = V2 **追加**两段（V1 的匹配规则一个字都不动）。"""
    v3 = m0042.MATCH_SYSTEM_PROMPT_V3

    assert v3.startswith(m0042.MATCH_SYSTEM_PROMPT_V2)
    assert m0042.OUTPUT_CONTRACT_SECTION in v3
    assert m0042.ENTITY_SHORT_NAME_SECTION in v3
    assert len(v3) > len(m0042.MATCH_SYSTEM_PROMPT_V2)


def test_ac_471_v3_keeps_prefix_verbatim(m0042):
    """前缀 `[MATCH_SYSTEM]` **逐字不变**（Mock 按前缀分流，改前缀 → 结果全被丢弃）。"""
    assert m0042.MATCH_SYSTEM_PROMPT_V3.startswith("[MATCH_SYSTEM]")


def test_ac_471_v3_contains_both_contract_keys(m0042):
    """AC-471：输出契约含 `matched_target_id` / `matched_target_type` 两个键。"""
    v3 = m0042.MATCH_SYSTEM_PROMPT_V3

    for key in EXPECTED_CONTRACT_KEYS:
        assert key in v3, f"V3 正文缺契约键 {key}"


def test_ac_471_v3_explains_how_to_fill_the_id(m0042):
    """AC-471：写清「必须从候选清单里选 id，给不出就判 null」。"""
    v3 = m0042.MATCH_SYSTEM_PROMPT_V3

    for hint in EXPECTED_FILL_HINTS:
        assert hint in v3, f"V3 正文缺填法说明：{hint}"
    # 「给不出就判 null」这句必须**连在一起**出现（分成两半就失去了约束力）
    assert "给不出就判 null" in v3


def test_ac_471_v3_contains_short_name_rules(m0042):
    """V3 含 T273 定稿的【实体抽取口径】（短名 / 未收敛口径）。"""
    v3 = m0042.MATCH_SYSTEM_PROMPT_V3

    for hint in EXPECTED_SHORT_NAME_HINTS:
        assert hint in v3, f"V3 正文缺抽取口径：{hint}"


def test_ac_471_derive_v3_contains_naming_rules(m0042):
    """推导模板 V3 含【命名口径】（按业务概念命名，不照抄章节标题）。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3

    for hint in EXPECTED_NAMING_HINTS:
        assert hint in v3, f"推导模板 V3 缺命名口径：{hint}"


def test_derive_v3_is_v2_plus_section(m0042):
    """推导模板 V3 = V2 **追加**【命名口径】段 + 【模块归属规则】段（原规则一个字都不动）。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3

    assert v3.startswith(m0042.DERIVE_SYSTEM_PROMPT_V2)
    assert m0042.DERIVE_NAMING_SECTION in v3
    assert m0042.DERIVE_ADMIN_RULES_SECTION in v3


def test_derive_v3_absorbs_admin_merge_rules_into_naming_section(m0042):
    """管理员规则 9 未吸收的 4 句**并入【命名口径】段**（不是另起一段）。"""
    naming = m0042.DERIVE_NAMING_SECTION

    for hint in EXPECTED_ADMIN_MERGE_HINTS:
        assert hint in naming, f"【命名口径】缺管理员归集口径：{hint}"


def test_derive_v3_keeps_admin_rules_after_naming_section(m0042):
    """规则 10 / 11 作为**独立规则并列在【命名口径】之后**，编号顺延。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3

    naming_at = v3.index(m0042.DERIVE_NAMING_SECTION)
    admin_at = v3.index(m0042.DERIVE_ADMIN_RULES_SECTION)
    assert naming_at < admin_at, "【模块归属规则】必须排在【命名口径】之后"


def test_derive_v3_contains_admin_result_distinction_rule(m0042):
    """管理员规则 10（结果区分：后续能力不归属前置操作模块）在 V3 里。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3

    for hint in EXPECTED_ADMIN_RESULT_RULE_HINTS:
        assert hint in v3, f"推导模板 V3 缺规则 10 的关键句：{hint}"


def test_derive_v3_contains_admin_sub_feature_rule(m0042):
    """管理员规则 11（同界面附属能力放模块下作为子功能）在 V3 里。"""
    v3 = m0042.DERIVE_SYSTEM_PROMPT_V3

    for hint in EXPECTED_ADMIN_SUB_FEATURE_HINTS:
        assert hint in v3, f"推导模板 V3 缺规则 11 的关键句：{hint}"


# ---------------------------------------------------------------- 匹配模板：升版


def test_match_upgrade_v2_to_v3(m0042):
    """正常路径：V2 → V3，`version_no` 2 → 3。"""
    version, prompt = m0042.compute_match_upgrade(
        2, m0042.MATCH_SYSTEM_PROMPT_V2
    )

    assert version == 3
    assert prompt == m0042.MATCH_SYSTEM_PROMPT_V3


def test_match_upgrade_is_idempotent(m0042):
    """已是 V3 时**幂等**：版本号不会推到 4。"""
    version, prompt = m0042.compute_match_upgrade(
        3, m0042.MATCH_SYSTEM_PROMPT_V3
    )

    assert version == 3
    assert prompt == m0042.MATCH_SYSTEM_PROMPT_V3


def test_match_upgrade_refuses_manually_edited_prompt(m0042):
    """正文被人手工改过 → **拒绝改写**（不让管理员的编辑无声消失）。"""
    with pytest.raises(RuntimeError) as excinfo:
        m0042.compute_match_upgrade(2, "[MATCH_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_match_upgrade_refuses_when_version_is_not_2(m0042):
    """`version_no` 不是 2 → 拒绝升版（迁移链上的版本对不上）。"""
    with pytest.raises(RuntimeError) as excinfo:
        m0042.compute_match_upgrade(5, m0042.MATCH_SYSTEM_PROMPT_V2)

    assert "不是 2" in str(excinfo.value)


# ---------------------------------------------------------------- 匹配模板：降级


def test_ac_480_downgrade_restores_v2_not_v1(m0042, m0040):
    """AC-480：降级还原到 **V2（不是 V1）**。

    **不是 V1**：V1 不含 15.5 期的抽取口径段 → 降回 V1 会**悄悄改变匹配行为**。
    且 `0040` 的降级护栏要求 `version_no == 2` 且正文 == `0040` 的 V2 常量——
    还原到 V1 会让 `0041 → 0040` 的降级链断掉。
    """
    version, prompt = m0042.compute_match_downgrade(
        3, m0042.MATCH_SYSTEM_PROMPT_V3
    )

    assert version == 2
    assert prompt == m0042.MATCH_SYSTEM_PROMPT_V2
    # **逐字等于 `0040` 的 V2 常量**（`0040` 的降级护栏按它比对）
    assert prompt == m0040.MATCH_SYSTEM_PROMPT_V2
    # 明确断言「不是 V1」
    assert prompt != m0040.MATCH_SYSTEM_PROMPT_V1


def test_match_downgrade_refuses_when_version_is_not_3(m0042):
    """降级护栏：`version_no` 不是 3 → **拒绝降级**（防覆盖人工改过的 Prompt）。"""
    with pytest.raises(RuntimeError) as excinfo:
        m0042.compute_match_downgrade(2, m0042.MATCH_SYSTEM_PROMPT_V2)

    assert "拒绝降级" in str(excinfo.value)


def test_match_downgrade_refuses_when_prompt_was_edited(m0042):
    """正文不是 V3（被人改过）→ **拒绝降级**。"""
    with pytest.raises(RuntimeError) as excinfo:
        m0042.compute_match_downgrade(3, "[MATCH_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


def test_match_downgrade_then_upgrade_round_trip(m0042):
    """降级 → 升版往返后**回到 V3**（纯函数口径，不碰库）。"""
    down_version, down_prompt = m0042.compute_match_downgrade(
        3, m0042.MATCH_SYSTEM_PROMPT_V3
    )
    up_version, up_prompt = m0042.compute_match_upgrade(down_version, down_prompt)

    assert (down_version, down_prompt) == (2, m0042.MATCH_SYSTEM_PROMPT_V2)
    assert (up_version, up_prompt) == (3, m0042.MATCH_SYSTEM_PROMPT_V3)


# ---------------------------------------------------------------- 推导模板


def test_derive_upgrade_v2_to_v3(m0042):
    """推导模板正常路径：V2 → V3，`version_no` 2 → 3。"""
    version, prompt = m0042.compute_derive_upgrade(
        2, m0042.DERIVE_SYSTEM_PROMPT_V2
    )

    assert version == 3
    assert prompt == m0042.DERIVE_SYSTEM_PROMPT_V3


def test_derive_upgrade_is_idempotent(m0042):
    """已是 V3 时**幂等**：版本号不会推到 4。"""
    version, prompt = m0042.compute_derive_upgrade(
        3, m0042.DERIVE_SYSTEM_PROMPT_V3
    )

    assert version == 3
    assert prompt == m0042.DERIVE_SYSTEM_PROMPT_V3


def test_derive_downgrade_restores_v2(m0042, m0030):
    """降级还原到 V2，且**逐字等于 `0030` 的正文**。

    `0030` 自己的降级用 `WHERE system_prompt = :new` **精确匹配**——
    差一个字 → `0030` 降级匹配不上 → 降级链断。
    """
    version, prompt = m0042.compute_derive_downgrade(
        3, m0042.DERIVE_SYSTEM_PROMPT_V3
    )

    assert version == 2
    assert prompt == m0042.DERIVE_SYSTEM_PROMPT_V2
    assert prompt == m0030.NEW_SYSTEM_PROMPT


def test_derive_downgrade_refuses_when_version_is_not_3(m0042):
    """降级护栏：`version_no` 不是 3 → **拒绝降级**。"""
    with pytest.raises(RuntimeError) as excinfo:
        m0042.compute_derive_downgrade(2, m0042.DERIVE_SYSTEM_PROMPT_V2)

    assert "拒绝降级" in str(excinfo.value)


def test_derive_downgrade_refuses_when_prompt_was_edited(m0042):
    """正文不是 V3（被人改过）→ **拒绝降级**。"""
    with pytest.raises(RuntimeError) as excinfo:
        m0042.compute_derive_downgrade(3, "[DERIVE_SYSTEM] 管理员自己改过的正文")

    assert "拒绝" in str(excinfo.value)


# ---------------------------------------------------------------- 推导模板的人工改动（覆盖）
#
# **口径变更（2026-12-23 拍板）**：开发库 `aitest_copilot_v2` 的推导模板被管理员手工改过
# （`version_no=4`，自己加了 3 条归集规则）——
# 这 3 条规则**已并入 V3 正文**（规则 9 的 4 句并入【命名口径】，规则 10 / 11 并列其后）
# → V3 是管理员版本的**超集** → 迁移**一律覆盖为 V3**（不再跳过、也不再报错）；
# 四库因此统一 `version_no=3` + 正文一致（AC-482）。


def test_derive_upgrade_overwrites_admin_edited_v4(m0042):
    """管理员改过的 v4 → **覆盖为 V3**（`version_no` 4 → 3，正文 = V3）。

    覆盖不会丢编辑：管理员那 3 条规则已在 V3 正文里。
    """
    version, prompt = m0042.compute_derive_upgrade(
        4, "[DERIVE_SYSTEM] 管理员自己改过的正文"
    )

    assert version == 3
    assert prompt == m0042.DERIVE_SYSTEM_PROMPT_V3


def test_derive_upgrade_has_no_skip_helper(m0042):
    """「跳过护栏」已删除（`derive_is_manually_edited` 不再存在）。"""
    assert not hasattr(m0042, "derive_is_manually_edited")
