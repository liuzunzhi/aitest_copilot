"""匹配 Prompt 装配 + `MockProvider` 匹配分支（15 期 T233）。

**这个文件守什么**

1. **三段顺序固定**：`## 新需求实体` → `## 候选基线功能列表` → `## 输出要求`，
   标题逐字断言。顺序错了模型先看候选再看实体，判定依据就倒过来了。
2. **L2 词表逐条有单测**（spec §5.7 风险 7：词表过宽会误伤正常业务词）：
   约束词 9 条 / 运维侧词 7 条 / 入口词 4 条，**每条都断言命中**，
   以及正常业务名**不**命中。
3. **候选清单确定性排序**：同一份数据给两次（含倒序输入）装配结果
   逐字节相同——否则 Prompt 漂移会让留痕与回归都变得不可比对。
4. **Mock 新分支可用且不扰旧**：`[MATCH_SYSTEM]` 返回匹配契约；
   既有分支的默认响应逐字节不变（R19 的行为侧证据，字节侧证据看 `git diff`）。

**为什么候选要带 `入口类` / `运维侧词` 两个标记**：它们是 T234 的 L2 护栏
判据（AC-379 / AC-380），在装配阶段就算好、渲染给模型看；护栏直接读
这两个字段，而不是自己再判一遍——两处各自判定必然漂移。
"""

import importlib.util
import json
import re
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.incremental.match_prompt import (
    CANDIDATE_DESCRIPTION_LIMIT,
    CONSTRAINT_KEYWORDS,
    ENTITY_EXCERPT_LIMIT,
    ENTRY_KEYWORDS,
    MATCH_SYSTEM_PREFIX,
    MATCH_USER_PREFIX,
    OPS_SIDE_KEYWORDS,
    OUTPUT_REQUIREMENT,
    MatchCandidate,
    RequirementEntity,
    build_match_user_prompt,
    build_system_prompt,
    candidate_sort_key,
    has_constraint_keyword,
    is_entry_name,
    is_ops_side_text,
    make_candidate,
)
from app.llm.mock import (
    CHAPTER_LINK_DEFAULT_RESPONSE,
    CHAPTER_LINK_SYSTEM_PREFIX,
    DERIVE_DEFAULT_RESPONSE,
    DERIVE_SYSTEM_PREFIX,
    MATCH_DEFAULT_RESPONSE as MOCK_MATCH_DEFAULT_RESPONSE,
    MockProvider,
    PROCESS_BASELINE_DEFAULT_RESPONSE,
    PROCESS_BASELINE_SYSTEM_PREFIX,
    SECOND_PASS_DEFAULT_RESPONSE,
    SECOND_PASS_SYSTEM_PREFIX,
    TEST_CASE_DEFAULT_RESPONSE,
    TEST_CASE_SYSTEM_PREFIX,
    TEST_POINT_DEFAULT_RESPONSE,
    TEST_POINT_SYSTEM_PREFIX,
)
from app.llm.schemas import LLMRequest

# 数据库模板里的 user_prompt（0037 迁移播种的那一条），逐字取自迁移。
TEMPLATE_USER_PROMPT = (
    "[MATCH_USER] 请对照下面的「新需求实体」与「候选基线功能列表」，"
    "判断新需求修改/扩展/依赖于哪个现有功能。"
)

ENTITY = RequirementEntity(
    entity_type="function",
    name="登录失败次数限制",
    chapter_id=22,
    chapter_title="2.2 登录方式",
    excerpt="连续输错 5 次锁定账号 30 分钟。",
    diff_summary="+ 连续输错 5 次锁定账号 30 分钟",
)

CANDIDATE = make_candidate(
    target_type="function",
    target_id=12,
    name="账号密码登录",
    description="用户名/密码登录，支持手机号",
    function_name="账号登录",
    module_name="认证模块",
    source_chapter="2.1 账号体系",
)


def _build(candidates=None, entity=ENTITY, user_prompt=TEMPLATE_USER_PROMPT):
    return build_match_user_prompt(
        user_prompt,
        entity=entity,
        candidates=[CANDIDATE] if candidates is None else candidates,
    )


def _chat(system: str) -> str:
    return MockProvider().chat(LLMRequest(system=system, user="u")).content


# ---------------------------------------------------------------- 迁移 0042 常量（两处同构的对照物）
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
def migration_0042():
    """迁移 `0042` 的模块（匹配模板 V3 正文的权威来源）。"""
    return _load_migration("m0042", "0042_match_template_v3.py")


# ---------------------------------------------------------------- 契约键（判据自包含 · 写死字面量）
# `OUTPUT_REQUIREMENT` 必须有的 8 个键（5 个基础键 + 16 期 S5 的两个新键 + 15 期 T246 的模块名）。
EXPECTED_OUTPUT_CONTRACT_KEYS = (
    "match",
    "has_history",
    "impact_level",
    "confidence",
    "reasons",
    "matched_target_id",
    "matched_target_type",
    "target_module_name",
)

# 模板正文（模板 V3）的输出契约键（**不含** `target_module_name`）。
EXPECTED_TEMPLATE_CONTRACT_KEYS = (
    "match",
    "has_history",
    "impact_level",
    "confidence",
    "reasons",
    "matched_target_id",
    "matched_target_type",
)

# 登记在册的「只在 OUTPUT_REQUIREMENT 出现、模板正文从没加过」的既有差异（15 期 T246）：
# `target_module_name` 当年只补了末尾段，没进模板正文——不是本期漂移，故显式登记。
EXPECTED_OUTPUT_ONLY_CONTRACT_KEYS = ("target_module_name",)

_CONTRACT_KEY_PATTERN = re.compile(r'"([a-z_]+)"\s*:')


def _contract_keys(text: str) -> set[str]:
    """抽出文本里形如 JSON 键的 token（`"key":`）。"""
    return set(_CONTRACT_KEY_PATTERN.findall(text))


# ---------------------------------------------------------------- 前缀
def test_match_prefixes_are_literal():
    """前缀是 Mock 分流与留痕的锚点，字面量不许被「优化」。"""
    assert MATCH_SYSTEM_PREFIX == "[MATCH_SYSTEM]"
    assert MATCH_USER_PREFIX == "[MATCH_USER]"


def test_match_prefix_parity_with_mock():
    """`mock.py` 里的前缀与本模块**逐字一致**。

    两处各有一份字面量（`app/llm/` 不反向依赖 `app/incremental/`），
    这份断言就是防漂移的那根钉子。
    """
    from app.llm import mock as mock_module

    assert mock_module.MATCH_SYSTEM_PREFIX == MATCH_SYSTEM_PREFIX


# ---------------------------------------------------------------- 三段装配
def test_user_prompt_starts_with_match_user_prefix():
    """装配结果以模板的 user_prompt 开头（即 `[MATCH_USER]` 打头）。"""
    prompt = _build()

    assert prompt.startswith(MATCH_USER_PREFIX)
    assert prompt.startswith(TEMPLATE_USER_PROMPT)


def test_sections_are_in_fixed_order():
    """三段标题与顺序固定，且各出现一次。"""
    prompt = _build()
    headings = ["## 新需求实体", "## 候选基线功能列表", "## 输出要求"]

    positions = [prompt.index(heading) for heading in headings]
    assert positions == sorted(positions)
    for heading in headings:
        assert prompt.count(heading) == 1


def test_entity_block_renders_all_fields():
    prompt = _build()

    assert "- 名称：登录失败次数限制" in prompt
    assert "- 类型：功能" in prompt
    assert "- 所属章节：2.2 登录方式" in prompt
    assert "- 命中段落摘录：连续输错 5 次锁定账号 30 分钟。" in prompt
    assert "- 变更摘要：+ 连续输错 5 次锁定账号 30 分钟" in prompt


def test_entity_without_diff_summary_omits_line():
    """无 diff 摘要时**整行不出现**（不写「变更摘要：（无）」）。"""
    entity = RequirementEntity(
        entity_type="feature_point",
        name="扫码登录",
        chapter_id=23,
        chapter_title="2.3 扫码",
        excerpt="新增扫码登录入口。",
    )

    prompt = _build(entity=entity)

    assert "- 变更摘要：" not in prompt
    assert "- 类型：功能点" in prompt


def test_entity_without_excerpt_renders_placeholder():
    entity = RequirementEntity(entity_type="function", name="空摘录", chapter_id=1)

    prompt = _build(entity=entity)

    assert "- 命中段落摘录：（无）" in prompt


def test_entity_without_chapter_title_falls_back_to_id():
    entity = RequirementEntity(entity_type="function", name="无标题", chapter_id=77)

    prompt = _build(entity=entity)

    assert "- 所属章节：章节 #77" in prompt


def test_candidate_line_contains_all_fields():
    prompt = _build()

    assert "- [功能 #12] 账号密码登录 —— 用户名/密码登录，支持手机号" in prompt
    assert "所属功能：账号登录" in prompt
    assert "所属模块：认证模块" in prompt
    assert "溯源章节：2.1 账号体系" in prompt
    assert "入口类：否" in prompt
    assert "运维侧词：否" in prompt


def test_candidate_flags_are_rendered():
    candidates = [
        make_candidate(
            target_type="function", target_id=3, name="收藏夹入口", description="页面入口"
        ),
        make_candidate(
            target_type="function", target_id=4, name="Session攻击防护", description=""
        ),
    ]

    prompt = _build(candidates=candidates)

    assert "入口类：是" in prompt
    assert "运维侧词：是" in prompt


def test_empty_candidates_render_placeholder():
    prompt = _build(candidates=[])

    assert "## 候选基线功能列表\n- （无候选基线）" in prompt


def test_output_requirement_contract_is_tail():
    """「## 输出要求」在**末尾**（模型对末尾格式要求服从度最高）。"""
    prompt = _build()

    assert prompt.endswith(OUTPUT_REQUIREMENT)
    assert "只输出 JSON，不要其他内容" in prompt
    for key in EXPECTED_OUTPUT_CONTRACT_KEYS:
        assert f'"{key}"' in prompt


def test_output_requirement_contract_keys_are_exact():
    """`OUTPUT_REQUIREMENT` 的键集合**逐键**钉死（含 S5 的两个新键）。"""
    assert _contract_keys(OUTPUT_REQUIREMENT) == set(EXPECTED_OUTPUT_CONTRACT_KEYS)


def test_output_requirement_explains_how_to_fill_matched_target_id():
    """填法说明与模板正文同构（AC-471）：必须从候选清单里选 id，给不出就判 null。"""
    assert "必须从候选清单里选 id" in OUTPUT_REQUIREMENT
    assert "给不出就判 null" in OUTPUT_REQUIREMENT


def test_two_places_share_the_same_contract_keys(migration_0042):
    """**两处同构**（防漂移钉子）：`OUTPUT_REQUIREMENT` ↔ 模板 V3 正文的契约键一致。

    两处刻意各写一份：模板正文（System）给规则，`OUTPUT_REQUIREMENT`
    （user prompt 末尾段）再重复一遍提高服从度（见 `match_prompt.py` 注释）。
    **只改一处 → 模型行为取决于哪一段生效 → 不确定**（spec §3.3 D12）；
    所以这里钉住两处键集合的一致性（当前**没有**其他用例钉这条）。

    - 模板的契约键必须**全部**出现在末尾段（少一个 = 只改一处）；
    - 末尾段多出来的键**只能是登记在册的既有差异**（`target_module_name`，T246）。
    """
    template_keys = _contract_keys(migration_0042.MATCH_SYSTEM_PROMPT_V3)
    output_keys = _contract_keys(OUTPUT_REQUIREMENT)

    assert template_keys == set(EXPECTED_TEMPLATE_CONTRACT_KEYS)
    assert output_keys == set(EXPECTED_OUTPUT_CONTRACT_KEYS)
    assert template_keys <= output_keys
    assert output_keys - template_keys == set(EXPECTED_OUTPUT_ONLY_CONTRACT_KEYS)


def test_user_prompt_is_stable_across_calls():
    """同一输入装配两次**逐字节相同**（无时间戳 / 无随机序）。"""
    assert _build() == _build()


def test_candidate_order_is_deterministic():
    """倒序输入 → 渲染结果与正序完全一致。"""
    candidate_a = make_candidate(target_type="function", target_id=12, name="乙")
    candidate_b = make_candidate(target_type="feature_point", target_id=5, name="甲")
    candidate_c = make_candidate(target_type="function", target_id=7, name="丙")

    forward = _build(candidates=[candidate_a, candidate_b, candidate_c])
    backward = _build(candidates=[candidate_c, candidate_b, candidate_a])

    assert forward == backward
    # 排序键 = (target_type, target_id)：feature_point 在前，function 按 id 升序
    assert forward.index("[功能点 #5] 甲") < forward.index("[功能 #7] 丙")
    assert forward.index("[功能 #7] 丙") < forward.index("[功能 #12] 乙")


def test_candidate_sort_key_is_type_then_id():
    first = make_candidate(target_type="function", target_id=9, name="x")
    second = make_candidate(target_type="function", target_id=10, name="y")

    assert candidate_sort_key(first) == ("function", 9)
    assert sorted([second, first], key=candidate_sort_key) == [first, second]


def test_candidate_description_is_clipped():
    """超长描述截断并加省略号——否则 N 个候选会把命中摘录挤出预算。"""
    candidate = make_candidate(
        target_type="function", target_id=1, name="长描述", description="描" * 500
    )

    prompt = _build(candidates=[candidate])
    line = next(item for item in prompt.splitlines() if item.startswith("- [功能 #1]"))

    assert "…" in line
    rendered = line.split(" —— ", 1)[1].split("（", 1)[0]
    assert len(rendered) == CANDIDATE_DESCRIPTION_LIMIT + 1  # 截断后补一个省略号


def test_entity_excerpt_is_clipped():
    entity = RequirementEntity(
        entity_type="function", name="长摘录", chapter_id=1, excerpt="段" * 900
    )

    prompt = _build(entity=entity)
    line = next(item for item in prompt.splitlines() if item.startswith("- 命中段落摘录："))

    assert line.endswith("…")
    assert len(line) == len("- 命中段落摘录：") + ENTITY_EXCERPT_LIMIT + 1


def test_whitespace_is_collapsed():
    """换行 / 连续空格压平成单空格，避免多行摘录撑乱三段结构。"""
    entity = RequirementEntity(
        entity_type="function",
        name="多行",
        chapter_id=1,
        excerpt="第一行\n\n第二行\t第三行",
    )

    prompt = _build(entity=entity)

    assert "- 命中段落摘录：第一行 第二行 第三行" in prompt


# ---------------------------------------------------------------- L2 词表
# **判据必须自包含**：参数化用这里写死的字面量，**不是**从被测模块的常量导出。
# 否则删掉一个词表项时，对应用例也跟着「消失」——用例数静默变少而全绿，
# 这是词表类单测最典型的假绿（T233 变异测试实测踩中过）。
EXPECTED_CONSTRAINT_KEYWORDS = (
    "次数",
    "上限",
    "时长",
    "阈值",
    "有效期",
    "频率",
    "重试",
    "超时",
    "锁定",
)
EXPECTED_OPS_SIDE_KEYWORDS = (
    "数据库",
    "口令",
    "运维",
    "session",
    "防护",
    "入侵",
    "漏洞",
)
EXPECTED_ENTRY_KEYWORDS = ("入口", "页面", "按钮", "列表页")


def test_word_lists_are_exact():
    """三份词表**逐字**与 spec §3.2.1 一致（增删改任一项都必须先改这份断言）。"""
    assert CONSTRAINT_KEYWORDS == EXPECTED_CONSTRAINT_KEYWORDS
    assert OPS_SIDE_KEYWORDS == EXPECTED_OPS_SIDE_KEYWORDS
    assert ENTRY_KEYWORDS == EXPECTED_ENTRY_KEYWORDS


@pytest.mark.parametrize("keyword", EXPECTED_CONSTRAINT_KEYWORDS)
def test_each_constraint_keyword_hits(keyword):
    """约束词逐条命中（AC-378 的判据来源）。"""
    assert has_constraint_keyword(f"登录失败{keyword}限制") is True


def test_constraint_keyword_absent():
    assert has_constraint_keyword("账号密码登录") is False
    assert has_constraint_keyword(None) is False


@pytest.mark.parametrize("keyword", EXPECTED_OPS_SIDE_KEYWORDS)
def test_each_ops_side_keyword_hits(keyword):
    """运维侧词逐条命中（AC-379 的判据来源）。"""
    assert is_ops_side_text(f"{keyword}账号") is True


def test_ops_side_is_case_insensitive():
    assert is_ops_side_text("SESSION攻击防护") is True
    assert is_ops_side_text("session 固定") is True
    assert is_ops_side_text(None) is False


@pytest.mark.parametrize("keyword", EXPECTED_ENTRY_KEYWORDS)
def test_each_entry_keyword_hits(keyword):
    """入口类词逐条命中（AC-380 的判据来源）。"""
    assert is_entry_name(f"收藏夹{keyword}") is True


def test_entry_predicate_only_looks_at_name():
    """描述里顺嘴提「页面」不算入口——只看名称。"""
    candidate = make_candidate(
        target_type="function", target_id=8, name="商品收藏", description="收藏页面"
    )

    assert candidate.is_entry is False


def test_business_candidate_not_flagged():
    """正常业务候选**不得**被误标（词表过宽是本期的已知风险）。"""
    candidate = make_candidate(
        target_type="function", target_id=9, name="账号密码登录", description="用户名/密码"
    )

    assert candidate.is_entry is False
    assert candidate.is_ops_side is False


def test_make_candidate_marks_ops_side_from_description():
    """运维侧词可能只出现在描述里（名称很干净）。"""
    candidate = make_candidate(
        target_type="function", target_id=10, name="账号体系", description="数据库账号口令"
    )

    assert candidate.is_ops_side is True


# ---------------------------------------------------------------- Mock 分支
def test_mock_match_branch_returns_match_contract():
    payload = json.loads(_chat(f"{MATCH_SYSTEM_PREFIX} 你是测试基线匹配助手。"))

    assert payload["match"] == "null"
    assert payload["has_history"] is False
    assert payload["impact_level"] == "none"
    assert payload["confidence"] == 0.5
    assert payload["reasons"] == ["mock 默认结果"]


def test_mock_match_default_response_is_valid_json():
    payload = json.loads(MOCK_MATCH_DEFAULT_RESPONSE)

    assert set(payload) == {"match", "has_history", "impact_level", "confidence", "reasons"}
    # 默认判新增：impact_level 必须同步为 none（否则撞「自相矛盾」护栏）
    assert payload["match"] == "null"
    assert payload["impact_level"] == "none"


def test_mock_queue_takes_precedence_over_match_branch():
    provider = MockProvider(queue=['{"match": "modify", "has_history": true}'])

    content = provider.chat(LLMRequest(system=MATCH_SYSTEM_PREFIX, user="u")).content

    assert json.loads(content)["match"] == "modify"


def test_mock_legacy_branches_unchanged():
    """既有分支的默认响应逐字节不变（R19 的行为侧证据）。"""
    legacy = [
        (SECOND_PASS_SYSTEM_PREFIX, SECOND_PASS_DEFAULT_RESPONSE),
        (DERIVE_SYSTEM_PREFIX, DERIVE_DEFAULT_RESPONSE),
        (TEST_POINT_SYSTEM_PREFIX, TEST_POINT_DEFAULT_RESPONSE),
        (TEST_CASE_SYSTEM_PREFIX, TEST_CASE_DEFAULT_RESPONSE),
        (PROCESS_BASELINE_SYSTEM_PREFIX, PROCESS_BASELINE_DEFAULT_RESPONSE),
        (CHAPTER_LINK_SYSTEM_PREFIX, CHAPTER_LINK_DEFAULT_RESPONSE),
    ]

    for prefix, expected in legacy:
        assert _chat(f"{prefix} 任意内容") == expected


def test_mock_unknown_prefix_still_falls_back():
    """新分支是 `startswith` 追加的一条，不影响兜底分支。"""
    assert _chat("任意未知的系统提示词") == '{"conclusions": []}'


def test_mock_records_match_request():
    provider = MockProvider()

    provider.chat(LLMRequest(system=MATCH_SYSTEM_PREFIX, user="u"))

    assert len(provider.calls) == 1
    assert provider.calls[0].system.startswith(MATCH_SYSTEM_PREFIX)


# ---------------------------------------------------------------- 系统提示词
def test_system_prompt_is_template_verbatim():
    """系统提示词原样取自数据库模板，代码里不复制一份。"""
    template = SimpleNamespace(system_prompt=f"{MATCH_SYSTEM_PREFIX} 你是测试基线匹配助手。")

    assert build_system_prompt(template) == template.system_prompt


def test_match_candidate_is_frozen():
    """候选是**不可变快照**：装配后改字段会静默改 Prompt，必须禁止。"""
    with pytest.raises(FrozenInstanceError):
        CANDIDATE.name = "改名"  # type: ignore[misc]


def test_dataclass_equality_is_value_based():
    same = MatchCandidate(
        target_type=CANDIDATE.target_type,
        target_id=CANDIDATE.target_id,
        name=CANDIDATE.name,
        description=CANDIDATE.description,
        function_name=CANDIDATE.function_name,
        module_name=CANDIDATE.module_name,
        source_chapter=CANDIDATE.source_chapter,
    )

    assert same == CANDIDATE
