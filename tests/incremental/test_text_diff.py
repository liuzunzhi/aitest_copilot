"""行级文本 Diff + 超长文本降级（15 期 T231 · AC-385 / AC-386）。

| AC | 内容 |
|---|---|
| AC-385 | ≤ 2000 字 → 产出**行级 hunks**（含 `+行` / `-行` / 上下文行），`degraded=False` |
| AC-386 | > 2000 字 → **降级为段落截取比对**：`degraded=True` + `degraded_reason='text_too_long'`，**不输出字符级高亮**，该条**仍然产出结论** |

**这个文件守什么**

本期有两条核心防御机制，它们**失败时都不会报错**——只会「安静地变慢」
或「安静地降级」：

1. **超 2000 字必须降级**（AC-386）：`difflib.SequenceMatcher` 在长文本上是
   **O(n²)**。不降级 → 一个请求占住 worker 几十秒 → **整个后端被拖住**。
   症状是「页面卡住」，不是「报错」，事后极难定位；
2. **降级路径不得调用 `SequenceMatcher`**：这是上条的实现手段。
   降级逻辑里只要有一行 `SequenceMatcher` 漏进来，风险就回来了，
   而且**没有任何测试会红**——除非专门断言它没被调用。

所以本文件的核心断言是那条「**负向断言**」：

```python
monkeypatch.setattr(difflib, "SequenceMatcher", _boom)
# 降级路径必须照常返回 —— 证明它根本没碰 SequenceMatcher
```

**为什么断言「不调用」而不是「调用得很快」**

「快」是性能指标，测试环境不稳定；「不调用」是**行为契约**，
可以用 monkeypatch 把 `SequenceMatcher` 换成会抛异常的假实现来精确断言。

**纯函数优先**：本模块不连库、不调模型，全部用例都是纯函数调用，
跑得快、失败信息直指逻辑。**零 DB 依赖**（唯一需要 `db` 的是配置读侧）。
"""

from __future__ import annotations

import difflib

import pytest

from app.incremental import text_diff
from app.incremental.text_diff import (
    CONTEXT_LINES,
    DEFAULT_DIFF_TEXT_LIMIT,
    DEGRADED_REASON_TEXT_TOO_LONG,
    HUNK_ADDED,
    HUNK_CONTEXT,
    HUNK_REMOVED,
    MIN_DIFF_TEXT_LIMIT,
    SEGMENT_ADDED,
    SEGMENT_CHANGED,
    SEGMENT_REMOVED,
    diff_text,
    diff_text_summary,
    split_lines,
    split_segments,
)


# ---------------------------------------------------------------- 辅助


def _boom(*args, **kwargs):
    """替换 `SequenceMatcher` 用：一旦被调用就炸。"""
    raise AssertionError("降级路径不得调用 SequenceMatcher（O(n²) 风险）")


def _long_text(marker: str, *, lines: int = 300) -> str:
    """造一段**确定超过 2000 字**的文本。

    **为什么要显式保证长度**：每行 6 个字 × 300 行 = 1800 字 —— **不超阈值**，
    测试会「意外地」走行级路径，断言降级的用例就永远红不了。
    这里每行 10 个字，300 行 = 3000 字，稳定超过 2000。
    """
    return f"{marker}段落内容填充\n" * lines


def _kinds(result) -> list[str]:
    return [hunk.kind for hunk in result.hunks]


def _changed_lines(result, kind: str) -> list[str]:
    """取出所有指定类型的 hunk 的行（拼接）。"""
    out: list[str] = []
    for hunk in result.hunks:
        if hunk.kind == kind:
            out.extend(hunk.lines)
    return out


# ---------------------------------------------------------------- 常量契约


def test_constants_are_literal():
    """**字面量断言**：常量被改坏时这条用例必须报红（验证约定 §3.8 铁律二）。

    判据必须与被测对象**解耦**：只断言 `DEFAULT_DIFF_TEXT_LIMIT == 2000`
    而不断言 `== DEFAULT_DIFF_TEXT_LIMIT`——后者会让「改常量」与
    「改判据」同步发生，永远绿（假绿）。
    """
    assert DEFAULT_DIFF_TEXT_LIMIT == 2000
    assert MIN_DIFF_TEXT_LIMIT == 500
    assert DEGRADED_REASON_TEXT_TOO_LONG == "text_too_long"
    assert HUNK_ADDED == "added"
    assert HUNK_REMOVED == "removed"
    assert HUNK_CONTEXT == "context"
    assert CONTEXT_LINES == 2


# ---------------------------------------------------------------- 切分


def test_split_lines_keeps_blank_lines():
    """行切分**保留空行**（空行是段落边界的一部分）。"""
    assert split_lines("a\n\nb") == ["a", "", "b"]


def test_split_lines_handles_empty():
    """空文本 → 空列表（不炸）。"""
    assert split_lines("") == []
    assert split_lines(None) == []


def test_split_lines_normalizes_crlf():
    """`\\r\\n` 与 `\\n` 切出同样的行（同一份文档不该 diff 出差异）。"""
    assert split_lines("a\r\nb") == split_lines("a\nb")


def test_split_segments_splits_on_blank_lines():
    """段切分按**空行**切（段是语义单元）。"""
    assert split_segments("第一段\n第二行\n\n第二段") == ["第一段\n第二行", "第二段"]


def test_split_segments_ignores_trailing_blank_lines():
    """末尾空行不产生空段。"""
    assert split_segments("只有一段\n\n\n") == ["只有一段"]


# ---------------------------------------------------------------- AC-385


def test_ac_385_short_text_produces_line_hunks():
    """**AC-385**：短文本 → 行级 hunks，`degraded=False`。

    场景：基线侧旧正文 vs 目标侧新正文，改了一行、加了一行。
    """
    old = "第一行\n第二行\n第三行"
    new = "第一行\n第二行改\n第三行\n新增第四行"

    result = diff_text(old, new)

    assert result.degraded is False
    assert result.degraded_reason is None
    assert result.hunks, "短文本必须产出行级 hunks"
    assert result.segments == (), "未降级时不应有段级差异"

    added = _changed_lines(result, HUNK_ADDED)
    assert "第二行改" in added
    assert "新增第四行" in added
    assert HUNK_ADDED in _kinds(result)
    assert HUNK_REMOVED in _kinds(result), "改写一行应同时报删除旧行与新增新行"


def test_ac_385_removed_lines_are_reported():
    """**AC-385**：删除的行也要报出来（`-行`）。"""
    result = diff_text("第一行\n要被删掉的行\n第三行", "第一行\n第三行")

    assert result.degraded is False
    assert "要被删掉的行" in _changed_lines(result, HUNK_REMOVED)
    assert result.removed_count == 1


def test_ac_385_context_lines_are_present():
    """**AC-385**：hunks 含**上下文行**（未变行）。"""
    old = "\n".join(f"第{i}行" for i in range(1, 11))
    new = old.replace("第5行", "第5行改了")

    result = diff_text(old, new)

    assert HUNK_CONTEXT in _kinds(result)
    assert result.has_changes is True


def test_ac_385_identical_text_has_no_change():
    """两段相同 → 无变更（`has_changes=False`）。"""
    result = diff_text("一样的\n内容", "一样的\n内容")

    assert result.degraded is False
    assert result.has_changes is False
    assert result.added_count == 0
    assert result.removed_count == 0


def test_ac_385_empty_old_text_counts_as_all_added():
    """旧文本为空 → 全部算新增（基线侧定位不到时的常见形态）。"""
    result = diff_text("", "新的一行\n新的一行二")

    assert result.degraded is False
    assert result.added_count == 2
    assert result.has_changes is True


def test_ac_385_empty_new_text_counts_as_all_removed():
    """新文本为空 → 全部算删除。"""
    result = diff_text("旧的一行\n旧的二行", "")

    assert result.degraded is False
    assert result.removed_count == 2


def test_ac_385_both_empty_is_not_degraded():
    """两端都空 → 不降级、无变更。"""
    result = diff_text("", "")

    assert result.degraded is False
    assert result.has_changes is False


def test_ac_385_exactly_at_limit_is_not_degraded():
    """**恰好等于阈值** → 不降级（阈值是「超过」才降级，不是「达到」）。

    **注意**：新端的内容改动必须**不增加长度**——否则新端就超过阈值了，
    测试会「意外地」降级，测的就不是「恰好等于阈值」这个边界了。
    """
    text = "字" * DEFAULT_DIFF_TEXT_LIMIT

    # 同长度但内容不同（把最后一个字换掉）
    new_text = text[:-1] + "改"
    assert len(new_text) == DEFAULT_DIFF_TEXT_LIMIT

    result = diff_text(text, new_text)

    assert result.degraded is False
    assert result.has_changes is True


def test_ac_385_one_char_over_limit_degrades():
    """**超过阈值 1 个字** → 降级（边界另一侧）。"""
    text = "字" * DEFAULT_DIFF_TEXT_LIMIT

    result = diff_text(text, text + "改")

    assert result.degraded is True
    assert result.degraded_reason == DEGRADED_REASON_TEXT_TOO_LONG


# ---------------------------------------------------------------- 确定性


def test_diff_is_deterministic():
    """**同一个输入调两次结果逐字节相同**（纯函数性）。

    模型 prompt 要可复现——diff 不确定，prompt 就不确定，
    问题无法复现。
    """
    old = "第一行\n第二行\n第三行"
    new = "第一行\n改过的第二行\n第三行\n第四行"

    first = diff_text(old, new)
    second = diff_text(old, new)

    assert first.to_dict() == second.to_dict()
    assert diff_text_summary(first) == diff_text_summary(second)


# ---------------------------------------------------------------- AC-386


def test_ac_386_long_text_degrades_to_paragraph_compare():
    """**AC-386**：超过 2000 字 → 降级为段落截取比对。

    `degraded=True` + `degraded_reason='text_too_long'`，
    产出**段级**差异（不是行级 hunks）。
    """
    old = _long_text("旧")
    new = _long_text("新")

    result = diff_text(old, new)

    assert result.degraded is True
    assert result.degraded_reason == DEGRADED_REASON_TEXT_TOO_LONG
    assert result.hunks == (), "降级时不应产出行级 hunks"
    assert result.segments, "降级时必须产出段级差异"
    assert SEGMENT_CHANGED in {s.kind for s in result.segments}


def test_ac_386_degraded_path_never_calls_sequence_matcher(monkeypatch):
    """**AC-386 的核心**：降级路径**不得调用 `SequenceMatcher`**。

    这是 O(n²) 风险的**唯一**防线。把它换成会抛异常的假实现，
    降级路径必须照常返回 —— 证明它根本没碰 `SequenceMatcher`。

    （把「不调用」写成「调用得很快」是**假绿**：性能指标在测试环境不稳定，
    且真出问题时这条用例不会红。）
    """
    monkeypatch.setattr(difflib, "SequenceMatcher", _boom)

    long_old = _long_text("旧")
    long_new = _long_text("新")

    result = diff_text(long_old, long_new)

    assert result.degraded is True
    assert result.degraded_reason == DEGRADED_REASON_TEXT_TOO_LONG
    assert result.segments


def test_ac_386_degraded_when_only_old_side_is_long(monkeypatch):
    """**任一端超长即降级**（不只是新端）。"""
    monkeypatch.setattr(difflib, "SequenceMatcher", _boom)

    result = diff_text("旧" * 3000, "新的一行")

    assert result.degraded is True
    assert result.degraded_reason == DEGRADED_REASON_TEXT_TOO_LONG


def test_ac_386_degraded_when_only_new_side_is_long(monkeypatch):
    """**任一端超长即降级**（不只是旧端）。"""
    monkeypatch.setattr(difflib, "SequenceMatcher", _boom)

    result = diff_text("旧的一行", "新" * 3000)

    assert result.degraded is True


def test_ac_386_degraded_still_yields_conclusion():
    """**降级不降判定能力**：降级后**仍然产出结论**。

    spec §3.7 硬约束②：降级只降**展示精度**，不降**判定能力**——
    匹配判定用的是「命中段落摘录」，不是 hunks。
    """
    old = "登录流程\n\n失败重试三次\n\n锁定十五分钟"
    new = "登录流程\n\n失败重试五次\n\n锁定三十分钟"
    # 把两端都撑到阈值以上，逼出降级
    old_long = old + _long_text("填充")
    new_long = new + _long_text("填充")

    result = diff_text(old_long, new_long)

    assert result.degraded is True
    # 降级后仍然能回答「有没有变」
    assert result.has_changes is True
    assert result.added_count > 0 or result.removed_count > 0


def test_ac_386_degraded_has_no_character_level_highlight():
    """**降级不输出字符级高亮**——段级差异里没有「字符级」字段。

    断言的是**结构**：降级结果的 dict 里只有段级字段，
    不含任何字符级高亮结构（hunks 为空）。
    """
    old = _long_text("旧")
    new = _long_text("新")

    payload = diff_text(old, new).to_dict()

    assert payload["hunks"] == []
    assert payload["segments"], "降级结果必须有段级差异"
    for segment in payload["segments"]:
        assert set(segment) == {
            "kind",
            "old_segment",
            "new_segment",
            "old_index",
            "new_index",
        }, "降级结果里不得出现字符级高亮字段"


def test_ac_386_degraded_counts_are_segment_level():
    """降级路径下 `added_count` / `removed_count` 的口径是**段数**。

    场景：3 段里**前 2 段**变了（第 3 段两边相同），
    所以段级差异数是 2 而不是 3。
    """
    old = "段一\n\n段二\n\n段三"
    new = "段一改\n\n段二改\n\n段三"
    old_long = old + _long_text("填充")
    new_long = new + _long_text("填充")

    result = diff_text(old_long, new_long)

    assert result.degraded is True
    # 前 2 段变了（段级），第 3 段与全部填充段一致
    assert result.added_count == 2
    assert result.removed_count == 2
    assert sum(1 for s in result.segments if s.kind == SEGMENT_CHANGED) == 2


def test_ac_386_short_text_still_uses_sequence_matcher():
    """**反向用例**：短文本**确实**走 `SequenceMatcher`（行级 LCS）。

    没有这条，降级用例里的「不调用」就可能是**因为根本没实现行级 diff**，
    而不是「降级时特意避开了它」——那是一种「假绿」。
    """
    calls: list[object] = []
    original = difflib.SequenceMatcher

    def _spy(*args, **kwargs):
        calls.append(args)
        return original(*args, **kwargs)

    monkey = pytest.MonkeyPatch()
    monkey.setattr(difflib, "SequenceMatcher", _spy)
    try:
        result = diff_text("第一行\n第二行", "第一行\n改过的第二行")
    finally:
        monkey.undo()

    assert result.degraded is False
    assert calls, "短文本必须调用 SequenceMatcher（行级 LCS）"
    assert result.has_changes is True


# ---------------------------------------------------------------- 摘要


def test_summary_marks_degraded():
    """降级摘要**必须带降级标记**（不能让人误以为有行级 hunks）。"""
    result = diff_text(_long_text("旧"), _long_text("新"))

    summary = diff_text_summary(result)

    assert "降级" in summary
    assert DEGRADED_REASON_TEXT_TOO_LONG in summary


def test_summary_reports_no_change():
    """无变更 → 摘要明说「无差异」。"""
    result = diff_text("一样的", "一样的")

    assert "无差异" in diff_text_summary(result)


def test_summary_truncates_long_hunks():
    """超长 hunk 在摘要里被截断（不让它挤掉 prompt 预算）。"""
    long_line = "很长的内容" * 50
    result = diff_text(f"第一行\n{long_line}", f"第一行\n{long_line}改")

    summary = diff_text_summary(result, max_lines=2)

    assert "本行共" in summary, "单行超长时必须按字符截断（prompt 预算是按字符算的）"


def test_summary_truncates_many_lines():
    """行数超限时也要截断（防「改了 300 行」灌满 prompt）。"""
    old = "\n".join(f"第{i}行" for i in range(1, 21))
    new = "\n".join(f"第{i}行改了" for i in range(1, 21))

    result = diff_text(old, new)
    summary = diff_text_summary(result, max_lines=3)

    assert "共" in summary, "行数超限必须截断"


# ---------------------------------------------------------------- 上下文裁剪


def test_context_is_trimmed_for_long_documents():
    """变更行前后**只留 2 行上下文**（否则 hunks 会把整篇文档灌进去）。"""
    old = "\n".join(f"第{i}行" for i in range(1, 41))
    new = old.replace("第20行", "第20行改了")

    result = diff_text(old, new)

    context_lines = sum(len(h.lines) for h in result.hunks if h.kind == HUNK_CONTEXT)
    # 40 行文档只有 1 处变更 → 上下文行数应当远小于全文
    assert context_lines < 20, f"上下文未裁剪：{context_lines} 行"


def test_small_document_keeps_all_context():
    """小文档（整体都短）→ 上下文全保留，不塞「…」截断符。"""
    result = diff_text("第一行\n第二行\n第三行", "第一行\n改第二行\n第三行")

    for hunk in result.hunks:
        assert "…" not in hunk.lines


def test_hunk_line_numbers_are_one_based():
    """行号 **1 起**（给人看的定位信息）。"""
    result = diff_text("第一行\n第二行\n第三行", "第一行\n改第二行\n第三行")

    changed = [h for h in result.hunks if h.is_change]
    assert changed
    assert changed[0].old_start >= 1
    assert changed[0].new_start >= 1


def test_to_dict_is_json_serializable():
    """`to_dict()` 的结果可直接 JSON 序列化（要写进 JSON 列）。"""
    import json

    result = diff_text("第一行\n第二行", "第一行\n改第二行")

    payload = json.loads(json.dumps(result.to_dict(), ensure_ascii=False))

    assert payload["degraded"] is False
    assert payload["hunks"]


# ---------------------------------------------------------------- 阈值参数


def test_custom_text_limit_is_respected():
    """`text_limit` 由调用方传入（纯函数不自己读配置）。"""
    result = diff_text("a" * 100, "b" * 100, text_limit=50)

    assert result.degraded is True
    assert result.degraded_reason == DEGRADED_REASON_TEXT_TOO_LONG


def test_custom_text_limit_large_keeps_line_level():
    """阈值放大 → 同一段文本走行级路径（证明降级确实由阈值决定）。"""
    result = diff_text("a" * 100, "b" * 100, text_limit=500)

    assert result.degraded is False
    assert result.hunks


def test_module_exposes_expected_public_api():
    """**对外契约**：模块导出清单固定（调用方按这些名字用）。"""
    for name in [
        "diff_text",
        "diff_text_summary",
        "split_lines",
        "split_segments",
        "DiffHunk",
        "SegmentDiff",
        "TextDiffResult",
        "KEY_DIFF_TEXT_LIMIT",
        "DEFAULT_DIFF_TEXT_LIMIT",
        "MIN_DIFF_TEXT_LIMIT",
        "DEGRADED_REASON_TEXT_TOO_LONG",
    ]:
        assert name in text_diff.__all__, f"缺少导出：{name}"
        assert hasattr(text_diff, name), f"缺少实现：{name}"
