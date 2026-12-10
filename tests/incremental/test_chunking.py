"""超长章节切分 + 块级合并去重（14 期 T225 · AC-361）。

| AC | 内容 |
|---|---|
| AC-361 | 按语义边界切分并带 overlap；块级结果按规则合并去重；`truncated_chapters` / `skipped_oversize` / `boundary_noise` 统计正确 |

**这个文件守什么**

改造前正文超预算时是**静默截断尾巴**——模型只看到半个需求，
判定直接失真，而统计里什么都看不到。T225 把「不可见的截断」
变成「可见的分块 + 统计」。

**四条红线**：

1. **切分不能丢内容**（段落 / 标题 / 表格 / 代码块都完整）；
2. **受保护单元不可切断**（表格 / 代码块不跨块断开）；
3. **合并的标签优先级不因分块失真**（`changed > affected > unchanged > new`，
   **不按置信度**——块 2 的 0.9 是「我对没变很确定」，不是「我对变了很确定」）；
4. **降级必须留痕**（`truncated_chapters` / `skipped_oversize` / `boundary_noise`）。

**纯函数优先**：切分与合并都不连库、不调模型，
跑得快、失败信息直指逻辑；只有「配置读取」与「HTTP 链路」需要真连库。
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.settings import set_setting
from app.incremental.chunking import (
    DEFAULT_BLOCK_BUDGET_RATIO,
    DEFAULT_MAX_BLOCKS,
    DEFAULT_OVERLAP_RATIO,
    KEY_BLOCK_BUDGET_RATIO,
    KEY_MAX_BLOCKS,
    KEY_OVERLAP_RATIO,
    Chunk,
    ChunkItem,
    SplitConfig,
    is_boundary_noise,
    load_split_config,
    merge_chunk_items,
    split_chapter,
)
from app.incremental.context import BaselineTarget
from app.incremental.engine import _process_chapter_chunked
from app.models.baseline_new_drafts import BaselineNewDraft
from tests.incremental import helpers as H


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """配置读取有 60s 进程内缓存——用例之间必须清掉。

    **不清会跨用例污染**：事务回滚**不会**让缓存回滚。
    """
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


# ---------------------------------------------------------------- 造数


def _paragraphs(count: int, *, body_len: int = 100, label: str = "段") -> str:
    """造 `count` 个段落，每段约 `body_len` 字（段间一个空行）。"""
    parts = []
    for index in range(count):
        head = f"{label}{index}："
        parts.append(head + "内" * max(0, body_len - len(head)))
    return "\n\n".join(parts)


def _content_of(chunks) -> str:
    """把所有块的内容拼起来（用于「没丢内容」断言）。"""
    return "".join(chunk.body for chunk in chunks)


# ---------------------------------------------------------------- 配置


def test_split_config_defaults_are_upstream_values():
    """默认值 = 上游 §5.8 的口径（0.8 / 0.1 / 20）。"""
    config = SplitConfig()

    assert config.block_budget_ratio == DEFAULT_BLOCK_BUDGET_RATIO
    assert config.overlap_ratio == DEFAULT_OVERLAP_RATIO
    assert config.max_blocks == DEFAULT_MAX_BLOCKS
    # **字面量断言**：常量被改坏时这条用例必须报红（验证约定 §3.8 铁律二）
    assert DEFAULT_BLOCK_BUDGET_RATIO == 0.8
    assert DEFAULT_OVERLAP_RATIO == 0.1
    assert DEFAULT_MAX_BLOCKS == 20


def test_split_config_reads_valid_values(db: Session):
    """配置能读到（`system_settings`）。"""
    set_setting(db, KEY_BLOCK_BUDGET_RATIO, 0.5)
    set_setting(db, KEY_OVERLAP_RATIO, 0.05)
    set_setting(db, KEY_MAX_BLOCKS, 7)

    config = load_split_config(db)

    assert config.block_budget_ratio == 0.5
    assert config.overlap_ratio == 0.05
    assert config.max_blocks == 7


def test_split_config_falls_back_on_invalid_values(db: Session):
    """**配置非法一律回落默认值**（读侧永远有兜底，不让分析失败）。"""
    set_setting(db, KEY_BLOCK_BUDGET_RATIO, 3.0)
    set_setting(db, KEY_OVERLAP_RATIO, -1)
    set_setting(db, KEY_MAX_BLOCKS, 0)

    config = load_split_config(db)

    assert config.block_budget_ratio == DEFAULT_BLOCK_BUDGET_RATIO
    assert config.overlap_ratio == DEFAULT_OVERLAP_RATIO
    assert config.max_blocks == DEFAULT_MAX_BLOCKS


# ---------------------------------------------------------------- 切分


def test_ac_361_split_prefers_paragraph_boundary():
    """**空行边界优先**：块在段落末尾断开，不在段落中间断开。

    段落是「原子」：能整段装下就整段装。
    """
    content = _paragraphs(10, body_len=100)

    result = split_chapter(content, budget=400, config=SplitConfig())

    assert len(result.chunks) >= 3
    for chunk in result.chunks:
        tail = content[chunk.own_end : chunk.own_end + 2]
        assert tail == "" or tail.startswith("\n\n"), (
            f"块在段落中间断开了：尾部是 {tail!r}"
        )


def test_ac_361_heading_is_never_left_dangling_at_block_end():
    """**标题不悬空**：块的最后一行不会是一个标题。

    标题后面必须跟着它的内容——否则下一块的模型看到的是
    「## 2.1 支付流程」却不知道这一节讲了什么。
    """
    content = (
        "## A 概述\n"
        + _paragraphs(3, body_len=100, label="A")
        + "\n\n## B 支付\n"
        + _paragraphs(3, body_len=100, label="B")
    )

    result = split_chapter(content, budget=420, config=SplitConfig())

    assert len(result.chunks) >= 2
    for chunk in result.chunks:
        last_line = content[chunk.own_start : chunk.own_end].strip().splitlines()[-1]
        assert not last_line.startswith("#"), f"标题悬空在块尾：{last_line!r}"


def test_ac_361_oversized_paragraph_is_split_at_sentence_boundary():
    """**段落太长 → 降级到句号边界**（不是硬切）。"""
    body = "。".join(f"这是第{i}句话的内容" for i in range(200))
    content = f"## 概述\n{body}。"

    result = split_chapter(content, budget=300, config=SplitConfig())

    assert len(result.chunks) >= 3
    for chunk in result.chunks:
        text = content[chunk.own_start : chunk.own_end]
        # 块尾要么是句末标点，要么落在段落/标题边界
        assert text.rstrip().endswith(("。", "！", "？", "；")), (
            f"块尾不是句末：{text[-30:]!r}"
        )


def test_ac_361_hard_split_when_no_boundary_exists():
    """**全文没有换行也没有句号 → 硬切**，但**内容一个字都不能丢**。"""
    content = "内" * 2000

    result = split_chapter(content, budget=500, config=SplitConfig())

    assert len(result.chunks) >= 4
    # 所有块的内容拼起来 == 原文（硬切不丢内容，只是把同一段切开）
    assert _content_of(result.chunks).replace("内", "") == ""
    assert "内" * 2000 == "".join(
        content[chunk.own_start : chunk.own_end] for chunk in result.chunks
    )


def test_ac_361_split_keeps_all_content():
    """**切分不丢内容**：原文的每一行都能在块里找到。"""
    content = "## A 概述\n" + _paragraphs(8, body_len=120) + "\n\n## B 支付\n" + _paragraphs(
        8, body_len=120
    )

    result = split_chapter(content, budget=500, config=SplitConfig())

    joined = _content_of(result.chunks)
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        assert stripped in joined, f"这一行在切分后不见了：{stripped!r}"


def test_ac_361_table_is_never_cut_across_blocks():
    """**表格不被从中间切断**（受保护单元）。"""
    table = (
        "| 字段 | 说明 |\n"
        "| --- | --- |\n"
        "| user_id | 用户标识 |\n"
        "| name | 用户名 |\n"
        "| email | 邮箱 |"
    )
    content = _paragraphs(4, body_len=200) + "\n\n" + table + "\n\n" + _paragraphs(
        4, body_len=200
    )

    result = split_chapter(content, budget=600, config=SplitConfig())

    holders = [
        chunk
        for chunk in result.chunks
        if "| user_id | 用户标识 |" in chunk.body
    ]
    assert holders, "表格应该完整出现在某个块里"
    # 表格的行不分散在多个块里
    for row in ("| user_id | 用户标识 |", "| --- | --- |", "| email | 邮箱 |"):
        holders = [chunk for chunk in result.chunks if row in chunk.body]
        assert len(holders) == 1, f"表格行 {row!r} 分散在 {len(holders)} 个块里"


def test_ac_361_code_block_is_never_cut_across_blocks():
    """**代码块不被从中间切断**（受保护单元）。"""
    code = "```python\ndef pay():\n    return 1\n```"
    content = _paragraphs(4, body_len=200) + "\n\n" + code + "\n\n" + _paragraphs(
        4, body_len=200
    )

    result = split_chapter(content, budget=600, config=SplitConfig())

    holders = [chunk for chunk in result.chunks if "def pay():" in chunk.body]
    assert len(holders) == 1, "代码块必须完整落在同一个块里"
    assert "```python" in holders[0].body
    assert holders[0].body.count("```") == 2


def test_ac_361_oversized_table_is_degraded_by_lines():
    """**单个表格超预算 → 按行降级**（首尾若干行 + 省略标记，不切断某一行）。"""
    rows = "\n".join(f"| col{i} | 值{i} |" for i in range(80))
    table = f"| 字段 | 说明 |\n| --- | --- |\n{rows}"
    content = table

    result = split_chapter(content, budget=400, config=SplitConfig())

    assert len(result.chunks) == 1, "降级后的表格仍然只占一个块"
    body = result.chunks[0].body
    assert "中间已省略" in body
    # 每一行都完整（没有半行）
    for line in body.splitlines():
        if line.startswith("|"):
            assert line.endswith("|"), f"表格行被切断了：{line!r}"
    assert len(body) <= 400


def test_ac_361_overlap_is_within_budget():
    """**overlap ≤ 10% 预算**（上游 §5.3）。"""
    content = _paragraphs(12, body_len=200)

    result = split_chapter(content, budget=1000, config=SplitConfig())

    overlap_budget = int(1000 * DEFAULT_OVERLAP_RATIO)
    assert len(result.chunks) >= 3
    for previous, current in zip(result.chunks, result.chunks[1:]):
        overlap = previous.own_end - current.visible_start
        assert 0 <= overlap <= overlap_budget, (
            f"overlap {overlap} 超出预算 {overlap_budget}"
        )


def test_ac_361_overlap_repeats_last_paragraph():
    """**overlap 把上一块的尾巴重复到下一块开头**（模型看得见接缝）。"""
    content = _paragraphs(6, body_len=200)

    result = split_chapter(content, budget=700, config=SplitConfig())

    previous, current = result.chunks[0], result.chunks[1]
    tail = content[previous.own_end - 50 : previous.own_end]
    assert tail in current.body, "上一块的结尾没有出现在下一块里"


def test_ac_361_overlap_is_zero_for_protected_unit():
    """**受保护单元不做字符级截断**（宁可 overlap = 0）。"""
    table = "| 字段 | 说明 |\n| --- | --- |\n" + "\n".join(
        f"| col{i} | 值{i} |" for i in range(30)
    )
    content = _paragraphs(3, body_len=200) + "\n\n" + table + "\n\n" + _paragraphs(
        3, body_len=200
    )

    result = split_chapter(content, budget=600, config=SplitConfig())

    for previous, current in zip(result.chunks, result.chunks[1:]):
        if previous.own_end == content.index(table) + len(table):
            assert current.visible_start == current.own_start, (
                "表格后面不该有字符级 overlap"
            )


def test_ac_361_max_blocks_truncates_and_counts():
    """**块数超上限 → 只送前 N 块，其余丢弃并留痕**（`skipped_oversize`）。"""
    content = _paragraphs(200, body_len=200)

    result = split_chapter(content, budget=300, config=SplitConfig())

    assert len(result.chunks) == DEFAULT_MAX_BLOCKS
    assert result.dropped_blocks > 0
    assert result.truncated is True


def test_ac_361_chunk_bodies_never_exceed_budget():
    """**块内容永远不超预算**（超了就会被服务端截断，模型看到半个 prompt）。"""
    content = _paragraphs(40, body_len=300)

    result = split_chapter(content, budget=800, config=SplitConfig())

    for chunk in result.chunks:
        assert len(chunk.body) <= 800, f"块超预算：{len(chunk.body)}"


# ---------------------------------------------------------------- 合并去重


def _item(target_id: int, label: str, *, confidence: str | None, rationale: str, index: int):
    return ChunkItem(
        target_type="function",
        target_id=target_id,
        label_type=label,
        confidence=Decimal(confidence) if confidence is not None else None,
        rationale=rationale,
        chunk_index=index,
    )


def test_ac_361_merge_uses_label_priority_not_confidence():
    """**标签按优先级取，不按置信度**（AC-361 合并规则）。

    块 1 判 `changed`（0.8），块 2 判 `unchanged`（0.9）→
    合并结果是 **`changed` / 0.8**。

    为什么不信 0.9：块 2 的 0.9 是「我对『没变』很确定」，
    不是「我对『变了』很确定」。跨标签取 max 是把两件事混为一谈。
    """
    merged = merge_chunk_items(
        [
            _item(1, "changed", confidence="0.80", rationale="正文改成支持邮箱", index=0),
            _item(1, "unchanged", confidence="0.90", rationale="本段未描述该功能", index=1),
        ]
    )

    assert len(merged) == 1
    assert merged[0].label_type == "changed"
    assert merged[0].confidence == Decimal("0.80")
    assert merged[0].rationale == "正文改成支持邮箱"


def test_ac_361_merge_label_priority_order_is_fixed():
    """**优先级顺序固定**：changed > affected > unchanged > new。"""
    order = ("changed", "affected", "unchanged", "new")

    merged = merge_chunk_items(
        [
            _item(1, "new", confidence="0.99", rationale="新发现", index=0),
            _item(1, "unchanged", confidence="0.99", rationale="没变", index=1),
            _item(1, "affected", confidence="0.10", rationale="受影响", index=2),
            _item(1, "changed", confidence="0.10", rationale="变了", index=3),
        ]
    )

    assert len(merged) == 1
    assert merged[0].label_type == "changed"


def test_ac_361_merge_same_label_prefers_longest_rationale():
    """**同标签取「证据最完整」的一条**（理由最长；同长取置信度更高）。"""
    merged = merge_chunk_items(
        [
            _item(1, "changed", confidence="0.90", rationale="短", index=0),
            _item(1, "changed", confidence="0.10", rationale="很长很详细的理由", index=1),
        ]
    )

    assert len(merged) == 1
    assert merged[0].rationale == "很长很详细的理由"
    assert merged[0].confidence == Decimal("0.10")


def test_ac_361_merge_is_deterministic_for_equal_rationales():
    """**理由一样长 → 取置信度更高的；再一样 → 取块序号更小的**（可复现）。"""
    merged = merge_chunk_items(
        [
            _item(1, "changed", confidence="0.60", rationale="一样的理由", index=3),
            _item(1, "changed", confidence="0.70", rationale="一样的理由", index=1),
            _item(1, "changed", confidence="0.70", rationale="一样的理由", index=2),
        ]
    )

    assert len(merged) == 1
    assert merged[0].confidence == Decimal("0.70")
    assert merged[0].chunk_index == 1


def test_ac_361_merge_result_is_unique_by_target():
    """**合并后 `(target_type, target_id)` 唯一**（与章节级结论同构）。"""
    merged = merge_chunk_items(
        [
            _item(1, "changed", confidence="0.8", rationale="甲", index=0),
            _item(1, "changed", confidence="0.8", rationale="乙", index=1),
            _item(2, "affected", confidence="0.8", rationale="丙", index=2),
            _item(1, "unchanged", confidence="0.8", rationale="丁", index=3),
        ]
    )

    keys = [(item.target_type, item.target_id) for item in merged]
    assert len(keys) == len(set(keys)) == 2


def test_ac_361_merge_keeps_distinct_targets_apart():
    """**不同目标不合并**（别把两个功能点并成一条）。"""
    merged = merge_chunk_items(
        [
            _item(1, "changed", confidence="0.8", rationale="甲", index=0),
            _item(2, "changed", confidence="0.8", rationale="乙", index=0),
        ]
    )

    assert len(merged) == 2
    assert {item.target_id for item in merged} == {1, 2}


def test_ac_361_merge_key_includes_target_type():
    """**合并键必须含 `target_type`**（`function#1` 与 `feature_point#1` 是两个东西）。

    两张表的 id 空间独立——`function#1` 与 `feature_point#1` **不是同一个实体**。
    合并键少一层 → 两者被并成一条 → 落库撞唯一键 / 挂错实体。

    与 DB 唯一键口径一致：
    `incremental_conclusions` 的唯一键是
    `(analysis_id, chapter_id, target_type, target_id, status)`。
    """
    merged = merge_chunk_items(
        [
            ChunkItem(
                target_type="function",
                target_id=1,
                label_type="changed",
                confidence=Decimal("0.8"),
                rationale="功能甲",
                chunk_index=0,
            ),
            ChunkItem(
                target_type="feature_point",
                target_id=1,
                label_type="changed",
                confidence=Decimal("0.9"),
                rationale="功能点乙",
                chunk_index=1,
            ),
        ]
    )

    assert len(merged) == 2, "不同 target_type 的同号目标不能被合并"
    assert {(item.target_type, item.target_id) for item in merged} == {
        ("function", 1),
        ("feature_point", 1),
    }


# ---------------------------------------------------------------- 边界噪声


def test_ac_361_boundary_noise_is_detected_when_evidence_spans_cut():
    """**引文跨切分点 → 边界噪声**（模型只看到半截，另一半是自己补的）。"""
    content = "前半段内容在这里结束" + "补" * 200 + "后半段内容从这里开始"

    assert is_boundary_noise(
        evidence="前半段内容在这里结束补补补补补补补补补补补补补补补补补补补补",
        chunk_body="前半段内容在这里结束",
        chapter_content=content,
    )


def test_ac_361_evidence_covered_by_overlap_is_not_noise():
    """**overlap 完整覆盖的引文不算噪声**（短句跨切分点也不误伤）。"""
    content = "前半段内容在这里结束" + "补" * 200 + "后半段内容从这里开始"

    assert not is_boundary_noise(
        evidence="前半段内容在这里结束",
        chunk_body="前半段内容在这里结束补补补补",
        chapter_content=content,
    )


def test_ac_361_fabricated_evidence_is_not_boundary_noise():
    """**编造的引文不算边界噪声**（那是另一条防线 `EVIDENCE_INVALID` 的事）。"""
    content = "正常正文内容"

    assert not is_boundary_noise(
        evidence="这句话根本不在原文里",
        chunk_body="正常正文内容",
        chapter_content=content,
    )


def test_ac_361_empty_evidence_is_not_boundary_noise():
    """**没给引文 → 不判噪声**（没有可判定信息）。"""
    assert not is_boundary_noise(
        evidence=None,
        chunk_body="正文",
        chapter_content="正文",
    )


# ---------------------------------------------------------------- HTTP 链路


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


def _oversized_content() -> str:
    """造一个**确定超预算**的章节（30 段 × 600 字 ≈ 18000 字）。"""
    return _paragraphs(30, body_len=600)


def test_ac_361_http_long_chapter_is_split_into_several_calls(client, db, provider):
    """**超长章节 → 切成多块，逐块送模型**（端到端）。"""
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []}) for _ in range(40)]

    response = _post(client, chain, headers)

    assert response.status_code == 201, response.text
    assert len(provider.calls) >= 2, "超长章节应该被切成多块分别送模型"
    for call in provider.calls:
        assert "第" in call.user and "段）" in call.user, "块标记没进 prompt"


def test_ac_361_http_chunk_stats_are_visible(client, db, provider):
    """**切分统计进 `stats`**（可观测：用户能看到这章被切了）。"""
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []}) for _ in range(40)]

    body = _post(client, chain, headers).json()

    stats = body["stats"]
    assert stats["chunked_chapters"] == 1
    assert stats["chunk_blocks"] >= 2
    assert stats["truncated_chapters"] == 0
    assert stats["skipped_oversize"] == 0
    assert stats["boundary_noise"] == 0
    assert stats["failed_block_count"] == 0


def test_ac_361_http_truncated_chapter_is_counted(client, db, provider):
    """**单个表格超预算 → 按行降级 → 该章计入 `truncated_chapters`**。

    降级是「有损」的（中间几行被省略），必须在统计里看得见——
    否则用户以为模型看到了完整表格。
    """
    rows = "\n".join(f"| col{index} | 值{index} |" for index in range(2000))
    table = f"| 字段 | 说明 |\n| --- | --- |\n{rows}"
    chain = H.build_chain(db, chapters=[("1 超长表章", table)])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []}) for _ in range(40)]

    body = _post(client, chain, headers).json()

    stats = body["stats"]
    assert stats["chunked_chapters"] == 1
    assert stats["truncated_chapters"] == 1, "降级必须留痕"
    # 降级标记进了 prompt（模型知道这段被截了）
    assert any("中间已省略" in call.user for call in provider.calls)


def test_ac_361_http_skipped_oversize_is_counted(client, db, provider):
    """**块数超上限 → 只送前 N 块，其余计入 `skipped_oversize`**。

    丢块是「有损」的，必须在统计里看得见。
    """
    content = _paragraphs(400, body_len=500)
    chain = H.build_chain(db, chapters=[("1 巨长章", content)])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []}) for _ in range(80)]

    body = _post(client, chain, headers).json()

    stats = body["stats"]
    assert stats["chunk_blocks"] == DEFAULT_MAX_BLOCKS, "只送前 N 块"
    assert stats["skipped_oversize"] > 0, "被丢掉的块必须计数"
    # 丢块了 → 该章也算「被截断」
    assert stats["truncated_chapters"] == 1


def test_ac_361_http_normal_chapter_is_not_split(client, db, provider):
    """**普通章节不进切分路径**（一次调用，行为与改造前一致）。"""
    chain = H.build_chain(db, chapters=[("1 概述", "概述正文")])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    body = _post(client, chain, headers).json()

    assert len(provider.calls) == 1
    assert body["stats"]["chunked_chapters"] == 0
    assert body["stats"]["chunk_blocks"] == 0


def test_ac_361_http_block_failure_does_not_lose_other_blocks(client, db, provider):
    """**单块失败不影响其他块**（上游 §5.6：已成功的块不能消失）。"""
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    # 第一块返回非法 JSON，其余块正常
    provider.queue = ["这不是 JSON"] + [
        json.dumps({"conclusions": []}) for _ in range(40)
    ]

    body = _post(client, chain, headers).json()

    stats = body["stats"]
    assert stats["failed_block_count"] == 1
    assert stats["failed_block_count"] < stats["chunk_blocks"]
    # 其它块成功了 → 整次不是 failed
    assert body["status"] in ("succeeded", "partial")


# ---------------------------------------------------------------- 端到端：合并去重


def _conclusion(
    target_id: int,
    label_type: str,
    *,
    confidence: float,
    rationale: str,
    evidence: str | None = None,
) -> dict:
    """构造一条 Mock 结论。"""
    item = {
        "target_type": "function",
        "target_id": target_id,
        "label_type": label_type,
        "confidence": confidence,
        "rationale": rationale,
    }
    if evidence is not None:
        item["evidence"] = evidence
    return item


def _list_conclusions(client, chain: dict, headers: dict, analysis_id: int) -> dict:
    """读这条分析的结论列表（POST 响应体里**没有**结论，要单独查）。"""
    response = client.get(
        H.ANALYSES.format(project_id=chain["project"].id)
        + f"/{analysis_id}/conclusions",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_ac_361_http_merged_conclusion_is_unique_by_target(client, db, provider):
    """**合并后 `(target_type, target_id)` 唯一**（不重不漏）。"""
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id
    # 每个块都判同一个目标 `changed` → 合并后必须只剩一条
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "changed",
                        confidence=0.8,
                        rationale="正文有改动",
                    )
                ]
            }
        )
        for _ in range(40)
    ]

    body = _post(client, chain, headers).json()

    assert body["status"] in ("succeeded", "partial")
    assert body["stats"]["chunk_blocks"] >= 2, "前提：确实切成了多块"
    # **只落一条**——不合并就会撞 `incremental_conclusions` 唯一键
    assert body["stats"]["conclusion_count"] == 1
    listing = _list_conclusions(client, chain, headers, body["id"])
    assert listing["total"] == 1


def test_ac_361_http_merge_prefers_changed_over_unchanged(client, db, provider):
    """**跨块标签冲突按优先级取**：`changed` 胜过 `unchanged`。

    块 1 判 `changed`（0.8）、块 2 判 `unchanged`（0.9）→
    合并结果必须是 **`changed` / 0.8**。

    **不按置信度**：块 2 的 0.9 是「我对『没变』很确定」，
    不是「我对『变了』很确定」。
    """
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "changed",
                        confidence=0.8,
                        rationale="正文改成支持邮箱登录",
                    )
                ]
            }
        )
    ]
    provider.queue += [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "unchanged",
                        confidence=0.9,
                        rationale="本段没有提到该功能",
                    )
                ]
            }
        )
        for _ in range(40)
    ]

    body = _post(client, chain, headers).json()

    assert body["stats"]["conclusion_count"] == 1
    listing = _list_conclusions(client, chain, headers, body["id"])
    assert listing["total"] == 1
    conclusion = listing["items"][0]
    assert conclusion["label_type"] == "changed", (
        f"标签应按优先级取 changed，实际 {conclusion['label_type']!r}"
    )
    assert conclusion["confidence"] == 0.8, (
        f"置信度应取胜出标签那一组的值，实际 {conclusion['confidence']!r}"
    )


def test_ac_361_http_discarded_is_not_inflated_by_block_count(client, db, provider):
    """**同一目标的丢弃记录不被块数放大**（`discarded_count` 去重）。"""
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    # 每个块都判一个**越界**目标（id 不在基线索引里）
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        999999,
                        "changed",
                        confidence=0.8,
                        rationale="正文有改动",
                    )
                ]
            }
        )
        for _ in range(40)
    ]

    body = _post(client, chain, headers).json()

    stats = body["stats"]
    assert stats["chunk_blocks"] >= 2, "前提：确实切成了多块"
    # **同一个目标 + 同一个原因码 → 只算一次**
    assert stats["discarded_count"] == 1, (
        f"丢弃计数被块数放大了：{stats['discarded_count']}"
    )
    assert stats["discarded"][0]["target_id"] == 999999


def test_ac_361_engine_boundary_noise_draft_is_dropped(client, db, provider):
    """**跨块拼出的引文 → `new` 草稿被丢弃并计数**（边界噪声）。

    **判据三条同时成立才算噪声**（§2.7）：

    | # | 条件 |
    |---|---|
    | ① | 引文**在原文里存在**（不在 → 是编造，交给 `EVIDENCE_INVALID`） |
    | ② | 引文**不在本块里**（在本块 → 模型看得到，不是拼出来的） |
    | ③ | 引文非空 |

    这里**直接构造块**（不走切分）：块 1 只含前半段、块 2 只含后半段，
    引文横跨两块的接缝 → 条件②成立 → 判噪声。
    """
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id

    chapter = chain["chapters"][0]
    template = chain["template"]
    index = {("function", target_id): BaselineTarget(name="下单")}
    # 引文横跨接缝：在原文里存在，但**任何一块都装不下完整的它**
    evidence = "内" * 300
    chapter.content = "内" * 300 + "中" + "内" * 300
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "new",
                        confidence=0.8,
                        rationale="这是一个新增功能",
                        evidence=evidence,
                    )
                ]
            }
        )
    ]

    result = _process_chapter_chunked(
        chapter=chapter,
        template=template,
        provider=provider,
        index=index,
        chapter_count=1,
        max_chars=8000,
        chunks=[
            Chunk(
                index=1,
                body="内" * 150,
                heading="",
                own_start=0,
                own_end=150,
                visible_start=0,
                visible_end=150,
            ),
            Chunk(
                index=2,
                body="内" * 150,
                heading="",
                own_start=451,
                own_end=601,
                visible_start=301,
                visible_end=601,
            ),
        ],
    )

    # 引文在原文里存在（条件①）→ 是「拼出来的」而不是「编造的」
    assert evidence in chapter.content
    assert result.boundary_noise == 1
    # 草稿**没有生成**（被判噪声的那条）
    assert result.new_drafts == []
    codes = [item["code"] for item in result.discarded]
    assert "INCREMENTAL_BOUNDARY_NOISE" in codes, codes


def test_ac_361_engine_overlap_covered_evidence_is_not_noise(client, db, provider):
    """**反向用例**：overlap 完整覆盖的引文**不算**边界噪声（不误伤）。

    条件②不成立（引文在本块里）→ 不是噪声 → 草稿正常生成。
    """
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id

    chapter = chain["chapters"][0]
    template = chain["template"]
    index = {("function", target_id): BaselineTarget(name="下单")}
    evidence = "内" * 100
    chapter.content = "内" * 600
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "new",
                        confidence=0.8,
                        rationale="这是一个新增功能",
                        evidence=evidence,
                    )
                ]
            }
        )
    ]

    result = _process_chapter_chunked(
        chapter=chapter,
        template=template,
        provider=provider,
        index=index,
        chapter_count=1,
        max_chars=8000,
        chunks=[
            Chunk(
                index=1,
                body="内" * 300,
                heading="",
                own_start=0,
                own_end=300,
                visible_start=0,
                visible_end=300,
            )
        ],
    )

    assert result.boundary_noise == 0, "引文在本块里，不该判成边界噪声"
    assert len(result.new_drafts) == 1, "合法的 `new` 草稿不该被误杀"


def test_ac_361_engine_conclusion_wins_suppresses_new_draft(client, db, provider):
    """**结论胜出时对应草稿不生成**（§2.8 · `new_suppressed`）。

    同一个目标：块 1 判 `changed`（结论）、块 2 判 `new`（草稿）。
    `new` 在标签优先级里排最后 → **结论胜出 → 草稿被抑制**。
    """
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id

    chapter = chain["chapters"][0]
    template = chain["template"]
    index = {("function", target_id): BaselineTarget(name="下单")}
    chapter.content = "内" * 600
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "changed",
                        confidence=0.8,
                        rationale="正文有改动",
                    )
                ]
            }
        ),
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "new",
                        confidence=0.8,
                        rationale="这是一个新增功能",
                    )
                ]
            }
        ),
    ]

    result = _process_chapter_chunked(
        chapter=chapter,
        template=template,
        provider=provider,
        index=index,
        chapter_count=1,
        max_chars=8000,
        chunks=[
            Chunk(
                index=1,
                body="内" * 300,
                heading="",
                own_start=0,
                own_end=300,
                visible_start=0,
                visible_end=300,
            ),
            Chunk(
                index=2,
                body="内" * 300,
                heading="",
                own_start=300,
                own_end=600,
                visible_start=300,
                visible_end=600,
            ),
        ],
    )

    # 结论留下（`changed` 优先级高于 `new`）
    assert len(result.conclusions) == 1
    assert result.conclusions[0].label_type == "changed"
    # 对应草稿被抑制，不生成
    assert result.new_drafts == []
    assert result.new_suppressed == 1


def test_ac_361_engine_evidence_must_be_in_chunk_body(client, db, provider):
    """**引文必须能在「模型看到的那块」里找到**（不是整章）。

    切块后模型只看到块正文——引文在**整章**里能找到但**不在本块**里，
    说明模型引用了它没看到的内容 → 引文无效（`EVIDENCE_INVALID`）。

    这条防线是 §2.7 边界噪声判据②的**通用版**：
    边界噪声是它的特例（`new` 草稿不走引文校验，才需要独立防线）。
    """
    chain = H.build_chain(db, chapters=[("1 超长章", _oversized_content())])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id

    chapter = chain["chapters"][0]
    template = chain["template"]
    index = {("function", target_id): BaselineTarget(name="下单")}
    # 引文在**整章**里存在，但**不在任何一个块里**（块只装前半段）
    chapter.content = "内" * 600 + "中" + "内" * 600
    evidence = "内" * 300 + "中"
    assert evidence in chapter.content
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "changed",
                        confidence=0.8,
                        rationale="正文有改动",
                        evidence=evidence,
                    )
                ]
            }
        )
    ]

    result = _process_chapter_chunked(
        chapter=chapter,
        template=template,
        provider=provider,
        index=index,
        chapter_count=1,
        max_chars=8000,
        chunks=[
            Chunk(
                index=1,
                body="内" * 300,
                heading="",
                own_start=0,
                own_end=300,
                visible_start=0,
                visible_end=300,
            )
        ],
    )

    assert result.conclusions == [], "引文不在本块里 → 不该落库"
    codes = [item["code"] for item in result.discarded]
    assert "INCREMENTAL_MATCH_EVIDENCE_INVALID" in codes, codes


def test_ac_361_http_boundary_noise_is_counted(client, db, provider):
    """**跨块引文 → `new` 草稿被丢弃，统计里 `boundary_noise` 可见**（端到端）。

    **引文取章节开头的一段**：第 1 块看得见（它在可见区间里），
    但第 2 块起的可见区间只有 overlap（几百字）——**装不下这 500 字**。
    → 引文在原文里存在、却不在本块里 → 判边界噪声。

    **反向用例**在下面 `test_ac_361_engine_overlap_covered_evidence_is_not_noise`。
    """
    content = _oversized_content()
    chain = H.build_chain(db, chapters=[("1 超长章", content)])
    headers = H.login(client, chain["admin"])
    target_id = chain["structure"]["function"].id
    # 引文取**章节开头的 500 字**（`_parse_conclusion` 会把引文截到 500 字）
    long_evidence = content[:500]
    assert long_evidence in content
    provider.queue = [
        json.dumps(
            {
                "conclusions": [
                    _conclusion(
                        target_id,
                        "new",
                        confidence=0.8,
                        rationale="这是一个新增功能",
                        evidence=long_evidence,
                    )
                ]
            }
        )
        for _ in range(40)
    ]

    body = _post(client, chain, headers).json()

    stats = body["stats"]
    assert stats["chunk_blocks"] >= 2, "前提：确实切成了多块"
    assert stats["boundary_noise"] >= 1, "跨块引文应该被判为边界噪声"
    # 丢弃原因码是独立的一条（用户要能区分「边界噪声」与「引文编造」）
    codes = [item["code"] for item in stats["discarded"]]
    assert "INCREMENTAL_BOUNDARY_NOISE" in codes, codes
    # **只有第 1 块的草稿留下**：第 1 块**看得见**这段引文
    # （引文在它的可见区间里）→ 不是噪声、不是编造 → 合法草稿。
    # 第 2 块起只带 overlap，装不下这 500 字 → 判噪声、丢弃。
    drafts = db.scalars(
        select(BaselineNewDraft).where(
            BaselineNewDraft.analysis_id == body["id"]
        )
    ).all()
    assert len(drafts) == 1, "只有看得见引文的那一块能留下草稿"
    assert drafts[0].status == "pending"


def test_ac_361_http_normal_chapter_prompt_has_no_chunk_marker(client, db, provider):
    """**普通章节的 prompt 不含块标记**（逐字节不变的直接证据）。

    普通章节走既有路径，`body=None` → `build_user_prompt` 的输出
    与改造前完全一致。
    """
    chain = H.build_chain(db, chapters=[("1 概述", "概述正文")])
    headers = H.login(client, chain["admin"])
    provider.queue = [json.dumps({"conclusions": []})]

    _post(client, chain, headers)

    assert len(provider.calls) == 1
    user = provider.calls[0].user
    assert "已拆分为" not in user, "普通章节不该有块标记"
    assert "概述正文" in user

