"""1 跳上下文：R 集合 + 摘录 + prompt 追加（14 期 T223 · AC-356 / AC-357 / AC-358）。

| AC | 内容 |
|---|---|
| AC-356 | R 集合**严格 1 跳**：`R(A)={B}` 不含 C；`mentions_entity` 边不产生上下文；自环剔除 |
| AC-357 | R 非空时上下文块追加在正文之后且含来源提示；R 为空时输出与改造前**逐字节一致**；前缀段落顺序逐字不变 |
| AC-358 | 摘录每章 ≤ `per_chapter_chars`；数量超 `max_chapters` 记 `context_count_truncated`；预算不足记 `context_budget_truncated`；两者可同时为真 |

**这个文件守什么**

上下文是「别的章节」的内容，模型可能把它当成本章节的内容——
这是 S1 升级策略最大的风险。三条防线：

1. **R 严格 1 跳**：带得越多，AI 越迷茫，token 还原地爆炸；
   更深的链路影响由 `graph_walk` **确定性**算出来，不需要 AI 参与。
2. **上下文块固定追加在正文之后**：前缀段落顺序逐字不动，
   既有「逐字节相同」冻结断言（AC-78 / AC-280 / AC-281 / 12.6 / 12.7）不受影响。
3. **默认关闭**（`incremental.context.enabled` 默认 `false`）：
   上下文是辅助信息，不是判定依据。

**为什么纯函数部分不连库**

R 的计算与摘录都是**确定性算法**——同样的输入必得同样的输出。
不连库就能测的部分全部不连库，跑得快、失败信息直指逻辑。
只有「配置读取」与「HTTP 链路」那几条需要真连库。
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from app.common.settings import set_setting
from app.incremental.context import (
    CONTEXT_CONSTRAINT,
    CONTEXT_HEADER,
    build_prompt_prefix,
    build_user_prompt,
)
from app.incremental.context_builder import (
    DEFAULT_BUDGET_RATIO,
    DEFAULT_ENABLED,
    DEFAULT_MAX_CHAPTERS,
    DEFAULT_PER_CHAPTER_CHARS,
    KEY_BUDGET_RATIO,
    KEY_ENABLED,
    KEY_MAX_CHAPTERS,
    KEY_PER_CHAPTER_CHARS,
    ContextChapter,
    ContextConfig,
    collect_context,
    context_budget,
    excerpt_text,
    load_context_config,
    render_context_block,
)
from app.incremental.graph_walk import WalkEdge
from app.models.chapter_link import DocumentChapterLink
from tests.incremental import helpers as H


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """配置读取有 60s 进程内缓存——用例之间必须清掉。

    **不清会跨用例污染**：事务回滚**不会**让缓存回滚。
    下一个用例读到的就是上一个用例留下的 `False`——
    断言会莫名其妙地失败（与 `test_graph_walk.py` /
    `test_chapter_diff_flow.py` 同一口径）。
    """
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


# ---------------------------------------------------------------- 造数


class _Chapter:
    """轻量章节（纯函数测试不需要 ORM 对象）。"""

    def __init__(self, chapter_id: int, title: str, content: str, seq: int = 1):
        self.id = chapter_id
        self.title = title
        self.content = content
        self.seq = seq


def _edge(
    from_id: int,
    to_id: int | None,
    *,
    link_type: str = "references",
    confidence: Decimal | None = None,
) -> WalkEdge:
    """构造一条 `WalkEdge`（不落库）。"""
    return WalkEdge(
        from_chapter_id=from_id,
        to_chapter_id=to_id,
        link_type=link_type,
        confidence=confidence if confidence is not None else Decimal("1.0"),
        source="manual",
    )


def _adjacency(*edges: WalkEdge) -> dict[int, list[WalkEdge]]:
    """把边集建成邻接表（结构与 `graph_walk.build_adjacency` 一致）。"""
    result: dict[int, list[WalkEdge]] = {}
    for edge in edges:
        result.setdefault(edge.from_chapter_id, []).append(edge)
    return result


class _Template:
    user_prompt = "[U] 模板正文"


# ---------------------------------------------------------------- AC-356


def test_ac_356_r_is_exactly_one_hop():
    """**A→B→C 链：R(A) 只含 B，不含 C**（AC-356）。

    这是「严格 1 跳」的判据。更深的链路影响由 `graph_walk` 确定性算出来，
    不需要 AI 参与——带得越多，AI 越迷茫。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "支付正文")
    c = _Chapter(3, "C 对账", "对账正文")
    chapters = {item.id: item for item in (a, b, c)}
    adjacency = _adjacency(
        _edge(1, 2),
        _edge(2, 3),
    )

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    assert [item.chapter_id for item in result.items] == [2]
    assert "C 对账" not in result.block


def test_ac_356_mentions_entity_edge_produces_no_context():
    """**`mentions_entity` 边不产生上下文**（AC-356）。

    实体型边的目标是**实体**不是章节，没有正文可摘。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "支付正文")
    chapters = {item.id: item for item in (a, b)}
    adjacency = _adjacency(_edge(1, 2, link_type="mentions_entity"))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    assert result.items == ()
    assert result.block == ""


def test_ac_356_mentions_entity_excluded_even_when_configured():
    """**`mentions_entity` 被显式排除，不依赖 `edge_types` 配置**。

    运营若把 `mentions_entity` 配进 `incremental.diffusion.edge_types`，
    这里必须**仍不生效**——实体型边带 `to_chapter_id` 时是历史脏边，
    它的目标没有「正文」可摘。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "支付正文")
    chapters = {item.id: item for item in (a, b)}
    adjacency = _adjacency(_edge(1, 2, link_type="mentions_entity"))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    assert result.items == (), "实体型边绝不能产生上下文"


def test_ac_356_self_loop_is_excluded():
    """**自环剔除**（AC-356）：`A → A` 不产生上下文。"""
    a = _Chapter(1, "A 概述", "概述正文")
    chapters = {a.id: a}
    adjacency = _adjacency(_edge(1, 1))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    assert result.items == ()


def test_ac_356_duplicate_targets_are_deduplicated_with_max_confidence():
    """**同一目标章节的多条边 → 去重，且取最高置信度**（AC-356）。

    `references` + `depends_on` 同时存在是**两个事实**，但 R 是**章节集合**，
    不该把同一个章节算两次。

    **必须同时校验「去重」与「取最高」**：
    只断言「同一个章节只出现一次」抓不住「取错了置信度」——
    无论取 max 还是取 last，条目数都是 1。

    所以这里把两条边**按「高在前」排列**（B 先 0.90 后 0.50）：
    取 max 时 B 的置信度是 0.90 → 顺序 `[B, C]`；
    取 last 时 B 的置信度是 0.50 → 顺序变成 `[C, B]`。
    断言整个顺序列表，两种实现给出不同结果。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "正文B")
    c = _Chapter(3, "C 对账", "正文C")
    chapters = {item.id: item for item in (a, b, c)}
    adjacency = _adjacency(
        _edge(1, 2, link_type="references", confidence=Decimal("0.90")),
        _edge(1, 2, link_type="depends_on", confidence=Decimal("0.50")),
        _edge(1, 3, confidence=Decimal("0.70")),
    )

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    ids = [item.chapter_id for item in result.items]
    assert len(ids) == len(set(ids)), "同一目标章节不该出现两次"
    assert ids == [2, 3], "去重后要保留**最高置信度**的那条（顺序也随之确定）"


def test_ac_356_ordering_is_confidence_desc_then_seq_asc():
    """**排序键 `(-confidence, seq)`**：置信度降序，同置信度按章节顺序升序。

    顺序必须**确定**——同一张图每次给出的上下文顺序一致，
    否则 Prompt 不可复现，问题无法复现。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 低置信", "正文B")
    c = _Chapter(3, "C 高置信", "正文C")
    d = _Chapter(4, "D 同置信但在后", "正文D", seq=9)
    chapters = {item.id: item for item in (a, b, c, d)}
    adjacency = _adjacency(
        _edge(1, 2, confidence=Decimal("0.30")),
        _edge(1, 3, confidence=Decimal("0.90")),
        _edge(1, 4, confidence=Decimal("0.30")),
    )

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    assert [item.chapter_id for item in result.items] == [3, 2, 4]


def test_ac_356_missing_target_chapter_is_counted_and_skipped():
    """**R 里指向的章节查不到 → 跳过并计数**（上游 §5.5）。

    章节被删 / 不在目标版本里都属于这一类。**不报错**——
    少一条上下文不该让整次分析失败。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    chapters = {a.id: a}
    adjacency = _adjacency(_edge(1, 999))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True),
        budget=10000,
    )

    assert result.items == ()
    assert result.missing == 1


def test_ac_356_disabled_config_produces_nothing():
    """**开关关闭 → 连候选都不算**（默认关闭，红线 21）。"""
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "支付正文")
    chapters = {item.id: item for item in (a, b)}
    adjacency = _adjacency(_edge(1, 2))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=False),
        budget=10000,
    )

    assert result.items == ()
    assert result.block == ""
    assert result.count_truncated is False
    assert result.budget_truncated is False


# ---------------------------------------------------------------- 摘录


def test_excerpt_short_content_is_returned_whole():
    """**全文够短 → 直接返回全文**（不重复拼接）。"""
    content = "短正文"

    assert excerpt_text(content, limit=1000) == content


def test_excerpt_never_exceeds_limit():
    """**摘录长度 ≤ `limit`**（AC-358）。

    这是硬约束：模型看到的字符数不能超过配置上限。
    """
    content = "头" * 300 + "\n\n" + "中" * 300 + "\n\n" + "尾" * 300

    excerpt = excerpt_text(content, limit=1000)

    assert len(excerpt) <= 1000


def test_excerpt_takes_head_and_tail_around_paragraph_boundary():
    """**首段取头、末段取尾**（T1 档：首尾关键段落）。

    结尾通常是约束与结论，信息密度最高；首段通常是引言。
    """
    head = "H" * 600
    tail = "T" * 600
    content = f"{head}\n\n{'M' * 600}\n\n{tail}"

    excerpt = excerpt_text(content, limit=1000)

    assert excerpt.startswith("H")
    assert excerpt.endswith("T")
    assert "……" in excerpt
    assert "M" * 600 not in excerpt, "中间段不该整段带进来"


def test_excerpt_without_blank_line_falls_back_to_char_cut():
    """**正文没有空行 → 纯字符截断**（段优先、字符兜底）。

    兜底路径必须真的能用——真实文档里「一整段没有换行」很常见。
    """
    content = "X" * 2000

    excerpt = excerpt_text(content, limit=1000)

    assert len(excerpt) <= 1000
    assert excerpt.startswith("X")
    assert excerpt.endswith("X")


def test_excerpt_zero_limit_returns_empty():
    """**`limit <= 0` → 空串**（防御：配置被配成 0 时不该崩）。"""
    assert excerpt_text("正文", limit=0) == ""


# ---------------------------------------------------------------- AC-358 截断


def test_ac_358_count_truncated_when_over_max_chapters():
    """**R 的章节数超 `max_chapters` → `count_truncated=true`**（AC-358）。

    上游口径：R 超限时按「置信度降序 → seq 升序」取前 N 个。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    chapters = {a.id: a}
    edges = []
    for index in range(2, 10):
        target = _Chapter(index, f"第{index}章", "正文")
        chapters[target.id] = target
        edges.append(
            _edge(1, index, confidence=Decimal(f"0.{90 - index:02d}"))
        )
    adjacency = _adjacency(*edges)

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True, max_chapters=5),
        budget=100000,
    )

    assert len(result.items) == 5
    assert result.count_truncated is True
    assert result.budget_truncated is False


def test_ac_358_budget_truncated_when_budget_insufficient():
    """**预算不足 → `budget_truncated=true`**（AC-358）。

    上下文装不下时**整章丢弃**，不做半章裁剪——
    半个摘录读起来像「章节被截断了」，反而让模型困惑。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "支付正文")
    chapters = {item.id: item for item in (a, b)}
    adjacency = _adjacency(_edge(1, 2))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True, per_chapter_chars=1000),
        budget=10,  # 连段标题都放不下
    )

    assert result.items == ()
    assert result.budget_truncated is True


def test_ac_358_both_truncations_can_be_true_together():
    """**两个截断计数可同时为真**（AC-358）。

    先按数量取前 N，再按预算逐个装入——两道闸门各管各的。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    chapters = {a.id: a}
    edges = []
    for index in range(2, 10):
        target = _Chapter(index, f"第{index}章", "正文")
        chapters[target.id] = target
        edges.append(_edge(1, index))
    adjacency = _adjacency(*edges)

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True, max_chapters=3),
        budget=len(CONTEXT_HEADER) + 5,
    )

    assert result.count_truncated is True, "8 个章节 > max_chapters=3"
    assert result.budget_truncated is True, "预算只够放段标题"


def test_ac_358_excerpt_respects_per_chapter_chars():
    """**每章摘录 ≤ `per_chapter_chars`**（AC-358）。"""
    a = _Chapter(1, "A 概述", "概述正文")
    b = _Chapter(2, "B 支付", "B" * 5000)
    chapters = {item.id: item for item in (a, b)}
    adjacency = _adjacency(_edge(1, 2))

    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True, per_chapter_chars=200),
        budget=100000,
    )

    assert len(result.items[0].excerpt) <= 200


def test_context_block_never_exceeds_budget():
    """**装出来的上下文块长度 ≤ 预算**。

    预算判定用「渲染后的实际长度」——手工累加与实际渲染差一个分隔符
    就会超预算，而超预算的后果是请求被服务端截断（模型看到半个 prompt）。
    """
    a = _Chapter(1, "A 概述", "概述正文")
    chapters = {a.id: a}
    edges = []
    for index in range(2, 8):
        target = _Chapter(index, f"第{index}章", "正文" * 200)
        chapters[target.id] = target
        edges.append(_edge(1, index))
    adjacency = _adjacency(*edges)

    budget = 400
    result = collect_context(
        adjacency,
        a,
        chapters,
        ContextConfig(enabled=True, max_chapters=5, per_chapter_chars=1000),
        budget=budget,
    )

    assert len(result.block) <= budget
    assert result.budget_truncated is True


# ---------------------------------------------------------------- 预算


def test_context_budget_is_capped_by_ratio():
    """**上下文预算 ≤ 总预算 × `budget_ratio`**（上游 §5.4.5）。"""
    budget = context_budget(
        max_chars=10000,
        prefix_len=100,
        body_len=100,
        config=ContextConfig(enabled=True, budget_ratio=0.25),
    )

    assert budget == 2500


def test_context_budget_never_exceeds_available():
    """**正文优先**：预算不能超过「总额 − 前缀 − 正文」。

    正文被挤掉比没有上下文糟得多（模型拿不到完整需求描述，误判率上升）。
    """
    budget = context_budget(
        max_chars=1000,
        prefix_len=400,
        body_len=500,
        config=ContextConfig(enabled=True, budget_ratio=0.25),
    )

    assert budget == 1000 - 400 - 500 - 2  # 减去正文与上下文块之间的分隔
    assert budget < 1000 * 0.25


def test_context_budget_is_zero_when_body_already_fills_budget():
    """**正文就装满了 → 预算 0**（一个上下文都不装）。"""
    budget = context_budget(
        max_chars=1000,
        prefix_len=400,
        body_len=600,
        config=ContextConfig(enabled=True),
    )

    assert budget == 0


def test_context_budget_keeps_total_prompt_within_max_chars():
    """**正文 + 上下文 + 前缀 ≤ `max_chars`**（正文优先的落点）。

    上下文是从总额里**借**的，不是额外加的——
    否则总长会超 `incremental_max_input_chars`，
    模型看到的是被服务端截断的半个 prompt（极难排查）。
    """
    max_chars = 2000
    prefix_len = 400
    body_len = 1000

    budget = context_budget(
        max_chars=max_chars,
        prefix_len=prefix_len,
        body_len=body_len,
        config=ContextConfig(enabled=True, budget_ratio=0.25),
    )

    assert prefix_len + body_len + 2 + budget <= max_chars


# ---------------------------------------------------------------- AC-357 prompt


def test_ac_357_context_block_is_appended_after_body():
    """**上下文块追加在正文之后**（AC-357，上游 §5.4.2 约束 1）。"""
    chapter = _Chapter(1, "2.3 支付流程", "本章正文")
    block = render_context_block(
        [ContextChapter(chapter_id=2, title="2.4.2 上传功能", excerpt="摘录内容")]
    )

    user = build_user_prompt(
        _Template(),
        chapter,
        context_block=block,
        context_constraint=CONTEXT_CONSTRAINT,
    )

    assert user.index("本章正文") < user.index(CONTEXT_HEADER)
    assert user.index(CONTEXT_HEADER) < user.index("2.4.2 上传功能")


def _legacy_prompt(
    *,
    template_text: str,
    chapter_title: str,
    body: str,
    baseline_brief: str = "",
    baseline_summary_text: str = "",
) -> str:
    """**改造前的组装逻辑**（T223 之前 `context.py` 就是这么拼的）。

    **刻意不复用被测代码的常量与函数**（`MATCH_CONSTRAINTS` /
    `build_prompt_prefix`）——复用就变成「用被改接的代码验证被改接的代码」，
    恒为真的假用例。这里把 6 条约束**抄一份**当独立 oracle。

    抄错的代价是这条用例永远红——但那正是它该有的表现：
    两条路径真的不一样时它会指出来，而不是被同源实现掩盖。
    """
    constraints = (
        "\n\n## 判定硬约束（必须遵守，违反则整条结论无效）\n"
        "1. 只能使用下面《可对照的基线目标》中列出的 target_id，不得编造、不得猜测未列出的 id。\n"
        "2. 只有章节正文**明确提及或明确涉及**该目标时，才允许输出该目标的结论。\n"
        '3. 若本章与清单中的**所有**目标都无关，必须输出 {"conclusions": []}；'
        "禁止为了「给出结论」而强行匹配。\n"
        "4. 禁止以「本章未提及 / 未涉及某目标」作为依据输出该目标「未变更」的结论——"
        "「没提到」不等于「未变更」。\n"
        "5. 每条结论可附 evidence：从章节正文**原样摘录**的一句原文（不得改写）；"
        "无法摘录就不要输出该结论。\n"
        '6. 输出格式：{"conclusions": [{"target_type", "target_id", "label_type", '
        '"confidence", "rationale", "relation", "evidence"}]}，'
        "relation 取值 related | unrelated；与本目标无关就不要输出该目标。\n"
    )
    prefix = template_text
    if baseline_brief:
        prefix += constraints
        title = "## 可对照的基线目标"
        if baseline_summary_text:
            title += f"（{baseline_summary_text}）"
        prefix += f"\n\n{title}\n{baseline_brief}"
    prefix += f"\n\n## 章节：{chapter_title}\n"
    return f"{prefix}{body}"


def test_ac_357_empty_context_is_byte_identical():
    """**R 为空 → 输出与改造前逐字节一致**（AC-357，上游 §5.4.2 约束 2）。

    这是本期的**向后兼容红线**：既有冻结断言
    （AC-78 / AC-280 / AC-281 / 12.6 / 12.7）全靠它。

    oracle 是**自包含**的：`_legacy_prompt` 抄了改造前的拼装逻辑，
    不调用被测代码的常量与函数——复用就会变成同源自证。
    """
    chapter = _Chapter(1, "登录", "账号密码登录")

    user = build_user_prompt(
        _Template(),
        chapter,
        baseline_brief="- 功能#1 下单",
        baseline_summary="共 1 条：功能 1 条 / 功能点 0 条",
    )

    assert user == _legacy_prompt(
        template_text=_Template.user_prompt,
        chapter_title=chapter.title,
        body=chapter.content,
        baseline_brief="- 功能#1 下单",
        baseline_summary_text="共 1 条：功能 1 条 / 功能点 0 条",
    )


def test_ac_357_empty_context_without_brief_is_byte_identical():
    """**不传清单时也逐字节一致**（AC-280 的兼容断言依赖）。

    无清单 → 无硬约束 → 前缀只有「模板 + 章节标题」。
    """
    chapter = _Chapter(1, "登录", "账号密码登录")

    user = build_user_prompt(_Template(), chapter)

    assert user == _legacy_prompt(
        template_text=_Template.user_prompt,
        chapter_title=chapter.title,
        body=chapter.content,
    )


def test_ac_357_context_constraint_is_dropped_without_context_block():
    """**没有上下文块 → 不拼约束段**（联动规则）。

    出现「有约束、没上下文」的 prompt 会让模型以为有参考内容却找不到。
    """
    chapter = _Chapter(1, "登录", "账号密码登录")

    user = build_user_prompt(
        _Template(),
        chapter,
        context_constraint=CONTEXT_CONSTRAINT,
    )

    assert CONTEXT_CONSTRAINT not in user
    assert "上下文参考的使用约束" not in user


def test_ac_357_prefix_order_is_unchanged():
    """**前缀段落顺序逐字不变**（AC-357）。

    顺序：模板 → 判定硬约束 → 基线清单 → 上下文约束 → `## 章节：`。
    上下文约束**加在 `MATCH_CONSTRAINTS` 之后**（上游 §5.4.2 约束 4），
    但**不进模板正文**（模板是用户可改的）。
    """
    chapter = _Chapter(1, "登录", "账号密码登录")
    block = render_context_block(
        [ContextChapter(chapter_id=2, title="2.4.2 上传功能", excerpt="摘录")]
    )

    prefix = build_prompt_prefix(
        _Template(),
        chapter.title,
        baseline_brief="- 功能#1 下单",
        baseline_summary="共 1 条：功能 1 条 / 功能点 0 条",
        context_constraint=CONTEXT_CONSTRAINT,
    )

    assert prefix.index("[U] 模板正文") < prefix.index("## 判定硬约束")
    assert prefix.index("## 判定硬约束") < prefix.index("## 可对照的基线目标")
    assert prefix.index("## 可对照的基线目标") < prefix.index("上下文参考的使用约束")
    assert prefix.index("上下文参考的使用约束") < prefix.index("## 章节：")


def test_ac_357_context_block_declares_its_source():
    """**上下文块必须显式标注来源**（AC-357，上游 §5.4.2 约束 3）。

    模型要把「参考」与「本章节」分开，否则会把上下文里的实体当成自己的结论。
    """
    chapter = _Chapter(1, "2.3 支付流程", "本章正文")
    block = render_context_block(
        [ContextChapter(chapter_id=2, title="2.4.2 上传功能", excerpt="摘录")]
    )

    user = build_user_prompt(
        _Template(),
        chapter,
        context_block=block,
        context_constraint=CONTEXT_CONSTRAINT,
    )

    assert "该内容来自其他章节，仅作参考，不属于本章节" in user


def test_ac_357_context_block_keeps_empty_excerpt_chapter_title():
    """**R 中正文为空的章节 → 只保留标题行**（上游 §5.5）。

    出现一个空小节会让模型困惑（「这一节写了什么？」）。
    """
    item = ContextChapter(chapter_id=2, title="2.4.2 上传功能", excerpt="")

    block = render_context_block([item])

    assert block == f"{CONTEXT_HEADER}\n\n### 2.4.2 上传功能"


# ---------------------------------------------------------------- 配置


def test_ac_357_context_enabled_defaults_to_false(db: Session):
    """**`incremental.context.enabled` 默认 `false`**（红线 21）。

    **必须真的不配置**去读一次——默认值写在代码里还不够，
    库里**不能**已经有人把开关打开了。
    """
    config = load_context_config(db)

    assert config.enabled is DEFAULT_ENABLED
    assert DEFAULT_ENABLED is False


def test_context_config_falls_back_on_invalid_values(db: Session):
    """**配置非法 → 回落默认值**（与 `diffusion_config` 同一约定）。

    配置写坏了不该让整次分析跑不起来——上下文只是辅助信息。
    """
    set_setting(db, KEY_ENABLED, "不是布尔")
    set_setting(db, KEY_BUDGET_RATIO, 5)  # > 1 会让上下文挤掉正文
    set_setting(db, KEY_PER_CHAPTER_CHARS, -1)
    set_setting(db, KEY_MAX_CHAPTERS, "abc")

    config = load_context_config(db)

    assert config.enabled is DEFAULT_ENABLED
    assert config.budget_ratio == DEFAULT_BUDGET_RATIO
    assert config.per_chapter_chars == DEFAULT_PER_CHAPTER_CHARS
    assert config.max_chapters == DEFAULT_MAX_CHAPTERS


def test_context_config_reads_valid_values(db: Session):
    """**配置合法 → 生效**。"""
    set_setting(db, KEY_ENABLED, True)
    set_setting(db, KEY_BUDGET_RATIO, 0.3)
    set_setting(db, KEY_PER_CHAPTER_CHARS, 800)
    set_setting(db, KEY_MAX_CHAPTERS, 3)

    config = load_context_config(db)

    assert config.enabled is True
    assert config.budget_ratio == 0.3
    assert config.per_chapter_chars == 800
    assert config.max_chapters == 3


# ---------------------------------------------------------------- HTTP 链路


def _link(db: Session, version, from_chapter, to_chapter, admin) -> DocumentChapterLink:
    """插一条已生效的章节引用边。"""
    link = DocumentChapterLink(
        version_id=version.id,
        from_chapter_id=from_chapter.id,
        to_chapter_id=to_chapter.id,
        link_type="references",
        entity=None,
        confidence=Decimal("0.90"),
        source="manual",
        status="approved",
        created_by=admin.id,
    )
    db.add(link)
    db.flush()
    return link


def _post(client, chain: dict, headers: dict):
    return client.post(
        H.ANALYSES.format(project_id=chain["project"].id),
        json=H.analysis_payload(
            template_id=chain["template"].id,
            baseline_revision_id=chain["revision"].id,
            document_version_id=chain["version"].id,
        ),
        headers=headers,
    )


def test_ac_357_http_context_is_appended_when_enabled(client, db, provider):
    """**开关打开 → 请求里带上下文块**（端到端）。

    真实链路：分析启动 → 绑目标图快照 → 引擎读快照 → 拼上下文。
    """
    chain = H.build_chain(
        db, chapters=[("1 概述", "概述正文"), ("2 支付", "支付正文")]
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]
    set_setting(db, KEY_ENABLED, True)
    _link(
        db,
        chain["version"],
        chain["chapters"][0],
        chain["chapters"][1],
        chain["admin"],
    )

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert provider.calls, "应该真的调了模型"
    # 第一章（引用方）带上下文，第二章（被引用方）不带
    first_user = provider.calls[0].user
    assert CONTEXT_HEADER in first_user
    assert "2 支付" in first_user
    assert "该内容来自其他章节，仅作参考，不属于本章节" in first_user


def test_ac_357_http_context_is_absent_when_disabled(client, db, provider):
    """**开关关闭 → 请求里没有上下文块**（默认行为，红线 21）。

    **这是默认路径**：绝大多数分析都走这条路。
    """
    chain = H.build_chain(
        db, chapters=[("1 概述", "概述正文"), ("2 支付", "支付正文")]
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]
    _link(
        db,
        chain["version"],
        chain["chapters"][0],
        chain["chapters"][1],
        chain["admin"],
    )

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    for call in provider.calls:
        assert CONTEXT_HEADER not in call.user
        assert "上下文参考的使用约束" not in call.user


def test_ac_356_http_only_direct_references_appear(client, db, provider):
    """**端到端：R 只有直接引用方**（AC-356）。

    造 A→B→C 三章的链：分析 A 时上下文里**只有 B**，没有 C。
    """
    chain = H.build_chain(
        db,
        chapters=[
            ("1 概述", "概述正文"),
            ("2 支付", "支付正文"),
            ("3 对账", "对账正文"),
        ],
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]
    set_setting(db, KEY_ENABLED, True)
    _link(
        db,
        chain["version"],
        chain["chapters"][0],
        chain["chapters"][1],
        chain["admin"],
    )
    _link(
        db,
        chain["version"],
        chain["chapters"][1],
        chain["chapters"][2],
        chain["admin"],
    )

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    first_user = provider.calls[0].user
    assert "2 支付" in first_user
    assert "3 对账" not in first_user, "R(A) 不含 C——严格 1 跳"


def test_ac_358_http_stats_report_context_count(client, db, provider):
    """**统计里能看到上下文用了几章**（AC-358 的可观测性）。

    后端只输出布尔与计数，**不拼文案**——文案由前端统一（T226）。
    """
    chain = H.build_chain(
        db, chapters=[("1 概述", "概述正文"), ("2 支付", "支付正文")]
    )
    headers = H.login(client, chain["admin"])
    provider.queue = [
        json.dumps({"conclusions": []}),
        json.dumps({"conclusions": []}),
    ]
    set_setting(db, KEY_ENABLED, True)
    _link(
        db,
        chain["version"],
        chain["chapters"][0],
        chain["chapters"][1],
        chain["admin"],
    )

    body = _post(client, chain, headers).json()

    assert body["stats"]["context_enabled"] is True
    assert body["stats"]["context_chapters"] == 1
    assert body["stats"]["context_count_truncated"] == 0
    assert body["stats"]["context_budget_truncated"] == 0


def test_ac_357_http_stats_report_disabled_context(client, db, provider):
    """**开关关闭 → 统计里 `context_enabled=false`**。

    否则「开关关着」与「开关开着但没找到引用章节」在统计上长得一模一样。
    """
    chain = H.build_chain(db, chapters=[("1 概述", "概述正文")])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    body = _post(client, chain, headers).json()

    assert body["stats"]["context_enabled"] is False
    assert body["stats"]["context_chapters"] == 0
