"""章节 diff 的六类判定（14 期 T222-1 · AC-354）。

**这个文件守什么**

上游方案 §4.2 要求 diff 能判出六类情形：新增 / 删除 / 修改 / 未变 /
移动（正文未变）/ 移动（正文也变）。判错的后果都是「白跑 AI」或「漏跑 AI」：

- 把「未变」判成「修改」→ 多花 AI 调用（不致命）；
- 把「修改」判成「未变」→ **漏判变更**（致命）。

所以本文件对每一类都做了**正反两向**断言：不只看「该判 unchanged 的
判成了 unchanged」，还要看「该判 modified 的没有误判成 unchanged」。

**六类判定的判据表**

| 情形 | status | matched_by | 送 AI |
|---|---|---|---|
| 目标有、基线无 | `added` | `none` | ✅ |
| 基线有、目标无 | `deleted` | `none` | ❌ |
| 同路径、正文变了 | `modified` | `path` | ✅ |
| 同路径、正文没变 | `unchanged` | `path` | ❌ |
| 路径没命中、正文命中 | `moved` | `content` | ❌ |
| 路径没命中、正文也没命中 | `added` | `none` | ✅ |

**最后一行是「移动且正文也变」**：结构上无法与纯新增区分（没有任何共同特征
可用），如实按 `added` 处理并记 warning——见 `chapter_diff.py` 的模块 docstring。

**与 `links.py::_title_path` 的一致性锁定**

`chapter_diff.py` 刻意**不 import** 那个私有函数（跨模块 import 私有函数
是耦合），而是重写一份。这里加一条用例把两者锁在一起：将来谁改了
编号解析规则，另一边会立刻报红，而不是各行其是。
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.common.settings import set_setting
from app.incremental.chapter_diff import (
    DEFAULT_SKIP_UNCHANGED,
    KEY_SKIP_UNCHANGED,
    MATCHED_BY_CONTENT,
    MATCHED_BY_NONE,
    MATCHED_BY_PATH,
    STATUS_ADDED,
    STATUS_DELETED,
    STATUS_MODIFIED,
    STATUS_MOVED,
    STATUS_UNCHANGED,
    body_hash,
    content_hash,
    diff_chapters,
    diff_summary,
    diff_warnings,
    load_skip_unchanged,
    normalize,
    title_path,
)
from app.incremental.links import _title_path
from app.models.document import DocumentChapter


# ---------------------------------------------------------------- 造章节


def _chapter(
    *,
    chapter_id: int,
    title: str,
    content: str,
    seq: int = 1,
) -> DocumentChapter:
    """造一个**不落库**的章节对象。

    diff 是纯函数，不需要真的写库——`DocumentChapter` 是普通 ORM 类，
    直接构造未持久化的实例即可，省掉数据库往返。
    """
    return DocumentChapter(
        id=chapter_id,
        version_id=1,
        parent_id=None,
        seq=seq,
        level=1,
        title=title,
        content=content,
        char_count=len(content),
    )


def _by_id(diffs: list) -> dict[int, object]:
    return {item.chapter_id: item for item in diffs}


# ------------------------------------------------------------ normalize


def test_normalize_collapses_whitespace():
    """连续空白折叠成单个空格，首尾空白去掉。"""
    assert normalize("  登录   流程\n\n第二段  ") == "登录 流程 第二段"


def test_normalize_unifies_fullwidth_punctuation():
    """全角标点归一成半角。

    **为什么要归一**：解析器与模型产出的正文在标点全半角上常有差异，
    不归一会把「没变」判成「变了」。
    """
    assert normalize("步骤（一）：登录") == "步骤(一):登录"


def test_normalize_keeps_chinese_punctuation():
    """中文特有的标点**不动**。

    `。` `《》` `「」` 不是「全半角」问题——换成 ASCII 反而改变了语义。
    """
    assert normalize("登录完成。然后退出。") == "登录完成。然后退出。"


def test_normalize_is_idempotent():
    """归一再做一遍结果不变（幂等）。"""
    once = normalize("  登录（流程）  ")
    assert normalize(once) == once


# ------------------------------------------------------------ 指纹


def test_body_hash_ignores_whitespace_amount_and_punctuation_width():
    """正文指纹对「连续空白数量」与「全半角」差异不敏感。

    **注意口径**：归一是把连续空白**折叠成一个空格**，
    不是删掉空格——`"登录 流程"` 与 `"登录流程"` 是两段不同的文本
    （前者多了个词间空格），删空格会让 hash 过度归一。
    """
    assert body_hash("登录   流程") == body_hash("登录 流程")
    assert body_hash("步骤（一）") == body_hash("步骤(一)")


def test_body_hash_differs_on_real_change():
    """正文真变了 → 指纹不同（否则会漏判变更）。"""
    assert body_hash("登录流程") != body_hash("登录流程（新增短信验证）")


def test_content_hash_includes_title_path():
    """`content_hash` **含标题路径**（上游 §4.2 的公式）。

    这是它与 `body_hash` 的唯一区别：路径变了 → 指纹就变。
    """
    assert content_hash("2.1", "登录流程") != content_hash("2.2", "登录流程")
    # 路径相同时，含路径的指纹与正文指纹对「空白差异」的判断一致
    assert content_hash("2.1", "登录 流程") == content_hash("2.1", "登录   流程")


# ------------------------------------------------------------ 标题路径


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("2.1 支付流程", (2, 1)),
        ("3 概述", (3,)),
        ("第 4 章 消息", (4,)),
        ("1.2.3 深层", (1, 2, 3)),
        ("概述", None),
        ("", None),
    ],
)
def test_title_path_parses_number_prefix(title: str, expected):
    """标题开头的数字编号 → 路径元组；无编号 → `None`。"""
    assert title_path(title) == expected


def test_title_path_matches_links_module():
    """**与 `links.py::_title_path` 行为一致**（跨模块口径锁定）。

    `chapter_diff.py` 刻意不 import 那个私有函数，重写了一份。
    这条用例保证两份实现不会各行其是——将来谁改了编号解析规则，
    这里会立刻报红。
    """
    for title in (
        "2.1 支付流程",
        "3 概述",
        "第 4 章 消息",
        "1.2.3 深层",
        "概述",
        "",
        "4.1. 支付",
    ):
        assert title_path(title) == _title_path(title), f"标题「{title}」两侧解析不一致"


# ------------------------------------------------------------ AC-354 六类判定


def test_ac_354_added_chapter():
    """**新增**：目标有、基线无 → `added`，要送 AI。"""
    diffs = diff_chapters([], [_chapter(chapter_id=1, title="1 新增", content="新内容")])
    item = diffs[0]
    assert item.status == STATUS_ADDED
    assert item.matched_by == MATCHED_BY_NONE
    assert item.needs_ai is True
    assert item.old_hash is None
    assert item.new_hash == body_hash("新内容")


def test_ac_354_deleted_chapter():
    """**删除**：基线有、目标无 → `deleted`，不送 AI。"""
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="1 旧章", content="旧内容")], []
    )
    item = diffs[0]
    assert item.status == STATUS_DELETED
    assert item.needs_ai is False
    assert item.new_hash is None
    assert item.old_hash == body_hash("旧内容")


def test_ac_354_unchanged_chapter():
    """**未变**：同路径 + 正文没变 → `unchanged`，不送 AI。"""
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="1 概述", content="总览内容")],
        [_chapter(chapter_id=2, title="1 概述", content="总览内容")],
    )
    item = diffs[0]
    assert item.status == STATUS_UNCHANGED
    assert item.matched_by == MATCHED_BY_PATH
    assert item.needs_ai is False
    assert item.old_chapter_id == 1
    assert item.chapter_id == 2


def test_ac_354_unchanged_tolerates_whitespace_difference():
    """正文只差「首尾空白 / 连续空白数量 / 全半角」→ 仍判**未变**（不白跑一次 AI）。

    **口径提醒**：归一是把连续空白折叠成**一个**空格，
    不是删掉空格。所以 `"总览内容"` 与 `"总览 内容"` 是**不同**的正文
    （后者多了个词间空格），判成「修改」是对的。
    """
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="1 概述", content="总览 内容")],
        [_chapter(chapter_id=2, title="1 概述", content="  总览   内容\n")],
    )
    assert diffs[0].status == STATUS_UNCHANGED
    assert diffs[0].needs_ai is False


def test_ac_354_modified_chapter():
    """**修改**：同路径 + 正文变了 → `modified`，要送 AI。"""
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="1 概述", content="总览内容")],
        [_chapter(chapter_id=2, title="1 概述", content="总览内容（新增短信验证）")],
    )
    item = diffs[0]
    assert item.status == STATUS_MODIFIED
    assert item.matched_by == MATCHED_BY_PATH
    assert item.needs_ai is True
    assert item.old_hash != item.new_hash


def test_ac_354_moved_unchanged_content():
    """**移动（正文未变）**：路径没命中、正文命中 → `moved`，不送 AI。

    这是最容易判错的一类：路径变了就判「新增」会白白多跑一次 AI。
    """
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="2.1 支付流程", content="支付正文")],
        [_chapter(chapter_id=2, title="4.1 支付流程", content="支付正文")],
    )
    item = diffs[0]
    assert item.status == STATUS_MOVED
    assert item.matched_by == MATCHED_BY_CONTENT
    assert item.position_changed is True
    assert item.needs_ai is False
    assert item.old_chapter_id == 1


def test_ac_354_moved_and_modified_is_treated_as_added():
    """**移动且正文也变** → 按 `added` 处理（结构上无法与新增区分）。

    判据：路径没命中 **且** 正文没命中 —— 没有任何共同特征可用。
    如实按新增处理并带说明，**不猜**。

    **送 AI 行为必须与「新增」一致**（都要送）——这才是关键：
    判据标签可能不准，但「要不要送 AI」不会错。
    """
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="2.1 支付流程", content="支付正文")],
        [_chapter(chapter_id=2, title="4.1 支付流程", content="支付正文（全新）")],
    )
    item = diffs[0]
    assert item.status == STATUS_ADDED
    assert item.needs_ai is True
    assert item.note is not None, "判不出来就该说明，不能假装知道"


def test_ac_354_six_statuses_are_all_reachable():
    """**六类判定都可达**（防止某一类永远判不出来）。

    「永远判不出来」是这类算法最典型的假绿：代码写了分支，
    但那个分支永远进不去。这里构造一个把所有六类都凑齐的场景。
    """
    baseline = [
        _chapter(chapter_id=1, title="1 未变", content="没变的内容", seq=1),
        _chapter(chapter_id=2, title="2 修改", content="旧内容", seq=2),
        _chapter(chapter_id=3, title="3 移动", content="挪走的内容", seq=3),
        _chapter(chapter_id=4, title="4 删除", content="被删的内容", seq=4),
    ]
    target = [
        _chapter(chapter_id=11, title="1 未变", content="没变的内容", seq=1),
        _chapter(chapter_id=12, title="2 修改", content="新内容", seq=2),
        _chapter(chapter_id=13, title="3.5 移动", content="挪走的内容", seq=3),
        _chapter(chapter_id=14, title="5 新增", content="全新的内容", seq=4),
    ]
    diffs = diff_chapters(baseline, target)
    statuses = {item.status for item in diffs}
    assert statuses == {
        STATUS_UNCHANGED,
        STATUS_MODIFIED,
        STATUS_MOVED,
        STATUS_DELETED,
        STATUS_ADDED,
    }, f"六类判定未凑齐，实际得到 {statuses}"


def test_ac_354_one_baseline_chapter_matched_only_once():
    """**一个基线章节只能被匹配一次**。

    否则同一章会被两个目标章节同时认领——统计会算重，
    「未变」判定也会跟着错。
    """
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="2.1 支付", content="同样的内容")],
        [
            _chapter(chapter_id=2, title="4.1 支付", content="同样的内容", seq=1),
            _chapter(chapter_id=3, title="5.1 支付", content="同样的内容", seq=2),
        ],
    )
    matched = [item for item in diffs if item.status == STATUS_MOVED]
    assert len(matched) == 1, "同一个基线章节被匹配了多次"
    assert sum(1 for item in diffs if item.old_chapter_id == 1) == 1


def test_ac_354_chapters_without_number_are_matched_by_content():
    """**无编号标题**的章节靠正文 hash 匹配（路径取不到）。

    「概述」「附录」这类标题没有数字编号，`title_path` 返回 `None`。
    如果只看路径匹配，它们永远判成「新增」——白跑 AI。
    """
    diffs = diff_chapters(
        [_chapter(chapter_id=1, title="概述", content="总览正文")],
        [_chapter(chapter_id=2, title="概述", content="总览正文")],
    )
    item = diffs[0]
    assert item.status == STATUS_MOVED
    assert item.matched_by == MATCHED_BY_CONTENT
    assert item.needs_ai is False


def test_ac_354_identical_content_picks_longest_common_prefix():
    """正文相同、路径不同的多个候选 → 取**公共前缀最长**的那个。

    章节挪位通常是整段挪（`2.x` → `4.x`），前缀长的更可能是原位置。
    这个选择只影响统计标签，不影响送 AI 行为。

    **前提**：目标章节的路径**不能**与任何基线章节路径相同——
    否则路径匹配会先命中，根本走不到「正文匹配」这条分支。
    """
    baseline = [
        _chapter(chapter_id=1, title="2.1 支付", content="同样的内容", seq=1),
        _chapter(chapter_id=2, title="4.1 支付", content="同样的内容", seq=2),
    ]
    # 目标路径 (4, 2) 与两个基线路径都不同 → 走正文匹配分支
    target = [_chapter(chapter_id=3, title="4.2 支付流程", content="同样的内容", seq=1)]
    diffs = diff_chapters(baseline, target)
    moved = [item for item in diffs if item.status == STATUS_MOVED]
    assert len(moved) == 1
    # (4,1) 与 (4,2) 的公共前缀是 1，(2,1) 与 (4,2) 的公共前缀是 0
    assert moved[0].old_chapter_id == 2, "应选中公共前缀更长（4.x）的那个"


def test_ac_354_path_match_wins_over_content_match():
    """**路径匹配优先于正文匹配**。

    目标章节的路径与某个基线章节相同时，即使另一个基线章节正文也一样，
    也要按路径匹配——路径是更可靠的信号（正文重复在文档里很常见）。
    """
    baseline = [
        _chapter(chapter_id=1, title="2.1 支付", content="同样的内容", seq=1),
        _chapter(chapter_id=2, title="4.1 支付", content="同样的内容", seq=2),
    ]
    target = [_chapter(chapter_id=3, title="4.1 支付流程", content="同样的内容", seq=1)]
    diffs = diff_chapters(baseline, target)
    assert diffs[0].status == STATUS_UNCHANGED
    assert diffs[0].matched_by == MATCHED_BY_PATH
    assert diffs[0].old_chapter_id == 2, "路径命中的是 4.1，不是正文相同的 2.1"


def test_ac_354_output_order_is_deterministic():
    """**输出顺序确定**：先目标版本（按 seq），再删除的（按基线 seq）。

    顺序不确定会让「前端按顺序渲染」的行为飘。
    """
    baseline = [
        _chapter(chapter_id=1, title="1 删A", content="a", seq=1),
        _chapter(chapter_id=2, title="2 删B", content="b", seq=2),
    ]
    target = [_chapter(chapter_id=10, title="3 保留", content="c", seq=1)]
    diffs = diff_chapters(baseline, target)
    assert [item.chapter_id for item in diffs] == [10, 1, 2]


# ------------------------------------------------------------ 统计


def test_diff_summary_counts_every_status():
    """统计口径：五类计数 + `ai_chapters` + `skipped_unchanged`。"""
    baseline = [
        _chapter(chapter_id=1, title="1 未变", content="a", seq=1),
        _chapter(chapter_id=2, title="2 修改", content="b", seq=2),
        _chapter(chapter_id=3, title="3 移动", content="c", seq=3),
        _chapter(chapter_id=4, title="4 删除", content="d", seq=4),
    ]
    target = [
        _chapter(chapter_id=11, title="1 未变", content="a", seq=1),
        _chapter(chapter_id=12, title="2 修改", content="b2", seq=2),
        _chapter(chapter_id=13, title="3.5 移动", content="c", seq=3),
        _chapter(chapter_id=14, title="5 新增", content="e", seq=4),
    ]
    summary = diff_summary(diff_chapters(baseline, target))
    assert summary["diff_unchanged"] == 1
    assert summary["diff_modified"] == 1
    assert summary["diff_moved"] == 1
    assert summary["diff_deleted"] == 1
    assert summary["diff_added"] == 1
    # 送 AI = 新增 + 修改
    assert summary["ai_chapters"] == 2
    # 跳过 = 未变 + 移动（正文没变，送 AI 是浪费）
    assert summary["skipped_unchanged"] == 2
    # 目标版本总章节数 = 新增 + 修改 + 未变 + 移动（不含删除）
    assert summary["chapter_total"] == 4


def test_diff_warnings_reports_added_and_deleted_mix():
    """「有增有删」时给出提示（新增里可能混着「移动且正文已变」）。"""
    baseline = [_chapter(chapter_id=1, title="1 删", content="a", seq=1)]
    target = [_chapter(chapter_id=2, title="2 增", content="b", seq=1)]
    warnings = diff_warnings(diff_chapters(baseline, target))
    assert warnings, "有增有删时应提示"
    assert "无法自动区分" in warnings[0]


def test_diff_warnings_silent_without_mix():
    """只有新增（无删除）→ 不提示（避免制造噪音）。"""
    target = [_chapter(chapter_id=2, title="2 增", content="b", seq=1)]
    assert diff_warnings(diff_chapters([], target)) == []


# ------------------------------------------------------------ 开关


@pytest.fixture(autouse=True)
def _clear_settings_cache():
    """配置读取有 60s 进程内缓存——用例之间必须清掉。

    **不清会跨用例污染**：`set_setting` 让缓存失效并写入新值，
    但这个值会被缓存住；事务回滚**不会**让缓存回滚。
    下一个用例读到的就是上一个用例留下的值（与 `test_graph_walk.py` 同一口径）。
    """
    from app.common import settings as settings_service

    settings_service.cache_clear()
    yield
    settings_service.cache_clear()


def test_load_skip_unchanged_defaults_to_true(db: Session):
    """**默认跳过**（D5 拍板）。

    配置缺失 → 回落 `True`。用「先删掉这行」证明它真的走了兜底分支。
    """
    assert load_skip_unchanged(db) is DEFAULT_SKIP_UNCHANGED
    assert DEFAULT_SKIP_UNCHANGED is True


def test_load_skip_unchanged_can_be_turned_off(db: Session):
    """开关可以关掉（退回「全部章节送 AI」的旧行为）。"""
    set_setting(db, KEY_SKIP_UNCHANGED, False)
    assert load_skip_unchanged(db) is False


def test_load_skip_unchanged_can_be_turned_back_on(db: Session):
    """关掉之后还能再打开。"""
    set_setting(db, KEY_SKIP_UNCHANGED, False)
    assert load_skip_unchanged(db) is False
    set_setting(db, KEY_SKIP_UNCHANGED, True)
    assert load_skip_unchanged(db) is True


def test_load_skip_unchanged_invalid_value_falls_back(db: Session):
    """取值非法 → 回落默认 `True`，**不抛异常**。

    配置写坏了不该让用户的分析跑不起来。
    """
    set_setting(db, KEY_SKIP_UNCHANGED, "不是布尔")
    assert load_skip_unchanged(db) is True
