"""15.5 期 T254：图表 / 代码块标题清洗 + 原文上下文采集（AC-419 ~ AC-424）。

| AC | 断言要点 |
|---|---|
| **AC-419** | 编号图注（`表6` / `图3` / `图 3-1` / `插图5` / `示意图2` / `流程图 1` / `代码块3` / `清单2`）全部返回 `CAPTION_NUMBERED`，且 `extract_entities` **不为它们产出实体** |
| **AC-420** | 邻接图片占位符的短图注被清洗；**①不邻接占位符**与**②邻接但不含图类关键词**的 `回收站列表` **都不被清洗**（防误杀） |
| **AC-421** | `示例：` + **下一非空行是代码块起始** → `CODE_BLOCK_LEAD`；下一非空行是正文 → **不清洗**（Prompt 兜底） |
| **AC-422** | 某章清洗后实体数 0 → **回退**为未清洗结果，并打 `WARNING` |
| **AC-423** | `清单2如下：` → `CAPTION_NUMBERED`（规则 1 先于规则 6），必须是**参数化用例** |
| **AC-424** | `category='new'` 的行落 **JSON 信封**（`raw_context` 含 ±3 行 / 表格行含 `【表头】`）；`changed/affected` 行为 `NULL`；详情端点**解析失败不 500** |

**三条钉死的口径**（spec §3.5 / §3.6 / §3.7）：

1. **清洗只跳实体、不删行**（R14）：被清洗的行**仍然出现在邻行实体的
   `raw_context` 里**——邻接判定必须在**原始行数组 + 原始下标**上做；
2. **规则顺序固定**，命中即返回（`CAPTION_NUMBERED` 必须先于 `LIST_INTRO`）；
3. **保守回退**：清洗把整章洗空时，回退未清洗结果（宁可脏，不可空）。
"""

import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.match_context import (
    NOISE_RULE_CODES,
    ChapterInput,
    build_context,
    classify_noise,
    extract_entities,
)
from app.incremental.match_semantic import FALLBACK_DESCRIPTION
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalMatchResult
from tests.incremental import helpers as H
from tests.incremental.test_match_api import (
    _baseline_function,
    _match_analysis,
    _run,
    _url,
)

# AC-419 点名的编号图注（全部 → `CAPTION_NUMBERED`）
CAPTION_LINES = [
    "表6 CB-02接口变更",
    "图3 回收站流程",
    "图 3-1 登录时序",
    "插图5",
    "示意图2",
    "流程图 1",
    "代码块3",
    "清单2 接口列表",
]


def _results_url(chain: dict, analysis_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results"
    )


def _rows(db: Session, analysis_id: int) -> list[IncrementalMatchResult]:
    return list(
        db.scalars(
            select(IncrementalMatchResult).where(
                IncrementalMatchResult.analysis_id == analysis_id
            )
        ).all()
    )


# ---------------------------------------------------------------- AC-419 编号图注


@pytest.mark.parametrize("line", CAPTION_LINES)
def test_ac_419_numbered_caption_is_noise(line: str):
    """AC-419：编号图注全部返回 `CAPTION_NUMBERED`。"""
    assert classify_noise([line], 0) == "CAPTION_NUMBERED"


def test_ac_419_extract_entities_skips_caption_lines():
    """AC-419 后半：这些行**不产出任何实体**。

    章里**必须带一行真实内容**——否则整章洗空会触发 AC-422 的
    保守回退（回退成未清洗结果），两条 AC 就会互相打架。
    """
    chapters = [
        ChapterInput(
            chapter_id=1,
            title="3.2 接口变更",
            text="\n".join([*CAPTION_LINES, "回收站列表支持批量删除"]),
        )
    ]

    assert [item.name for item in extract_entities(chapters)] == [
        "回收站列表支持批量删除"
    ]


# ---------------------------------------------------------------- AC-420 图注


def test_ac_420_caption_near_image_is_cleaned():
    """AC-420 正例：邻接图片占位符 + 含图类关键词 → 清洗。"""
    lines = ["![图 1](img/arch.png)", "系统架构图"]

    assert classify_noise(lines, 1) == "CAPTION_NEAR_IMAGE"


def test_ac_420_numbered_figure_caption_is_cleaned():
    """AC-420 正例：`图1 系统架构` 命中规则 1（编号图注）——**被清洗**即可。"""
    assert classify_noise(["图1 系统架构"], 0) == "CAPTION_NUMBERED"


def test_ac_420_short_text_without_image_neighbor_is_kept():
    """AC-420 反例 ①：**不邻接**占位符的 `回收站列表` → 不清洗。"""
    assert classify_noise(["回收站列表"], 0) is None


def test_ac_420_short_text_near_image_without_figure_keyword_is_kept():
    """AC-420 反例 ②：邻接占位符但**不含图类关键词**的 `回收站列表` → 不清洗。"""
    lines = ["![图 1](img/arch.png)", "回收站列表"]

    assert classify_noise(lines, 1) is None


def test_ac_420_caption_three_lines_away_is_kept():
    """隔 3 行的图注**不算邻接**（跨行上限 = 2 行，空行可跨）。"""
    lines = ["![图 1](img/arch.png)", "", "", "系统架构图"]

    assert classify_noise(lines, 3) is None


def test_ac_420_caption_behind_noise_line_is_kept():
    """图注与占位符之间**隔着噪声行** → 仍**不算邻接**。

    判邻接必须在**原始行数组 + 原始下标**上做（spec §3.5 钉死点 1）：
    若先删掉噪声行再判邻接，图注会「跳」到占位符旁边而被误判成图注。
    """
    lines = ["![图 1](img/arch.png)", "表6 变更清单", "", "系统架构图"]

    assert classify_noise(lines, 3) is None


# ---------------------------------------------------------------- AC-421 代码块


def test_ac_421_code_lead_before_code_block_is_cleaned():
    """AC-421 正例：`示例：` 后面是代码块起始 → `CODE_BLOCK_LEAD`。"""
    lines = ["示例：", "```", "GET /file/recycle/list"]

    assert classify_noise(lines, 0) == "CODE_BLOCK_LEAD"


def test_ac_421_code_lead_skips_blank_lines():
    """只跨**空行**、不跨内容行。"""
    lines = ["示例：", "", "", "```", "GET /file/recycle/list"]

    assert classify_noise(lines, 0) == "CODE_BLOCK_LEAD"


def test_ac_421_code_lead_without_code_block_is_kept():
    """AC-421 反例：`示例：` 后面是正文 → **不清洗**（交 Prompt 兜底）。"""
    lines = ["示例：", "新增回收站列表，支持批量删除"]

    assert classify_noise(lines, 0) is None


def test_ac_421_code_lead_does_not_cross_content_line():
    """**不跨内容行**：中间隔一段正文 → 后面的代码块不算它的代码块。"""
    lines = ["示例：", "这是一段正文说明", "```", "GET /file/recycle/list"]

    assert classify_noise(lines, 0) is None


def test_ac_421_code_lead_does_not_jump_over_noise_line():
    """代码块说明行与代码块之间**隔着噪声行**时**不算数**。

    判「下一非空行」同样必须在**原始行数组**上做——
    先删噪声行再判会让说明行**跳**到代码块上。
    """
    lines = ["示例：", "表6 变更清单", "```", "GET /file/recycle/list"]

    assert classify_noise(lines, 0) is None


# ---------------------------------------------------------------- AC-422 保守回退


def test_ac_422_falls_back_when_cleaning_empties_the_chapter(caplog):
    """AC-422：整章都被清洗 → **回退**为未清洗结果，并打 `WARNING`。"""
    text = "图3 回收站流程\n表6 CB-02接口变更\n示意图2"
    chapters = [ChapterInput(chapter_id=1, title="3.2 接口变更", text=text)]

    with caplog.at_level(logging.WARNING):
        entities = extract_entities(chapters)

    assert [item.name for item in entities] == [
        "图3 回收站流程",
        "表6 CB-02接口变更",
        "示意图2",
    ]
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings, "保守回退必须打 WARNING"
    assert "回退" in warnings[0].getMessage()


def test_ac_422_no_fallback_when_chapter_has_entities():
    """清洗后仍有实体 → **不回退**（不做无谓的二次抽取）。"""
    text = "图3 回收站流程\n回收站列表支持批量删除"
    chapters = [ChapterInput(chapter_id=1, title="3.2 接口变更", text=text)]

    entities = extract_entities(chapters)

    assert [item.name for item in entities] == ["回收站列表支持批量删除"]


# ---------------------------------------------------------------- AC-423 规则顺序


def test_ac_423_list_intro_with_number_is_caption_numbered():
    """AC-423：`清单2如下：` 双重命中 → **规则 1 先判**（`CAPTION_NUMBERED`）。"""
    assert classify_noise(["清单2如下："], 0) == "CAPTION_NUMBERED"


# -------------------------------------------------- 六条规则各 3 变体 + 反例


@pytest.mark.parametrize(
    ("case_lines", "case_index", "expected"),
    [
        # ── 规则 1：编号图注 ──
        (["表6 CB-02接口变更"], 0, "CAPTION_NUMBERED"),
        (["图 3-1 登录时序"], 0, "CAPTION_NUMBERED"),
        (["清单2 接口列表"], 0, "CAPTION_NUMBERED"),
        # ── 规则 2：邻接图片占位符的短图注 ──
        (["![图 1](img/a.png)", "系统架构图"], 1, "CAPTION_NEAR_IMAGE"),
        (["![图 1](img/a.png)", "回收站流程"], 1, "CAPTION_NEAR_IMAGE"),
        (["![图 1](img/a.png)", "接口图例"], 1, "CAPTION_NEAR_IMAGE"),
        # ── 规则 3：代码块说明行 ──
        (["示例：", "```"], 0, "CODE_BLOCK_LEAD"),
        (["代码块调用示例：", "```"], 0, "CODE_BLOCK_LEAD"),
        (["如下代码：", "```"], 0, "CODE_BLOCK_LEAD"),
        # ── 规则 4：表格分隔行 ──
        (["|---|---|"], 0, "TABLE_SEPARATOR"),
        (["---"], 0, "TABLE_SEPARATOR"),
        (["| :--- | ---: |"], 0, "TABLE_SEPARATOR"),
        # ── 规则 5：表头行（每格都短、含 ≥2 个 `|`）──
        (["接口名 | 方法 | 变更类型 | 说明"], 0, "TABLE_HEADER"),
        (["名称 | 含义 | 说明"], 0, "TABLE_HEADER"),
        (["序号 | 字段 | 必填"], 0, "TABLE_HEADER"),
        # ── 规则 6：列表引导语 ──
        (["清单如下："], 0, "LIST_INTRO"),
        (["接口清单："], 0, "LIST_INTRO"),
        (["变更如下："], 0, "LIST_INTRO"),
    ],
)
def test_classify_noise_rule_variants(case_lines, case_index, expected):  # noqa: ANN001
    """六条规则各 3 变体（规则顺序固定、命中即返回）。"""
    assert classify_noise(case_lines, case_index) == expected


@pytest.mark.parametrize(
    ("case_lines", "case_index"),
    [
        # 短功能名（不含图类关键词）→ 不是图注
        (["回收站列表"], 0),
        # 邻接占位符但不含图类关键词 → 不是图注（防误杀）
        (["![图 1](img/a.png)", "回收站列表"], 1),
        # 没有代码块 → 不是代码块说明行
        (["示例：", "新增回收站列表，支持批量删除"], 0),
        # 隔 3 行 → 不算邻接
        (["![图 1](img/a.png)", "", "", "系统架构图"], 3),
        # 长表头行（格 > 8 字）→ 是数据，不是表头
        (["接口名称 | 变更说明（包含完整业务规则与异常处理）"], 0),
    ],
)
def test_classify_noise_keeps_real_content(case_lines, case_index):  # noqa: ANN001
    """反例一律**不清洗**（误杀比漏杀更贵）。"""
    assert classify_noise(case_lines, case_index) is None


def test_noise_rule_codes_are_six():
    """规则码是**六个**且顺序固定（T255 的 Prompt 对齐按此清单核对）。"""
    assert NOISE_RULE_CODES == (
        "CAPTION_NUMBERED",
        "CAPTION_NEAR_IMAGE",
        "CODE_BLOCK_LEAD",
        "TABLE_SEPARATOR",
        "TABLE_HEADER",
        "LIST_INTRO",
    )


# ---------------------------------------------------------------- 上下文采集


def test_build_context_window_is_three_lines_each_side():
    """上下文窗口 = 命中行 **±3 行**（1-based 行号）。"""
    lines = [f"行{i}" for i in range(1, 11)]

    text, start, end = build_context(lines, 4)

    assert (start, end) == (2, 8)
    assert "行2" in text and "行8" in text
    assert "行1" not in text and "行9" not in text


def test_build_context_prepends_table_header():
    """表格行的上下文**前置 `【表头】`** 标注（表头行在分隔行上面一行）。"""
    lines = [
        "接口名 | 方法 | 变更类型 | 说明",
        "|---|---|---|---|",
        "/file/recycle/list | POST | 新增 | 分页查询回收站",
    ]

    text, start, end = build_context(lines, 2)

    assert text.startswith("【表头】接口名 | 方法 | 变更类型 | 说明")
    assert "/file/recycle/list" in text
    assert (start, end) == (1, 3)


def test_cleaned_line_stays_in_neighbour_context():
    """R14：清洗**不删行**——被清洗行的文本仍出现在邻行实体的 `raw_context`。"""
    text = "图3 回收站流程\n回收站列表支持批量删除"
    chapters = [ChapterInput(chapter_id=1, title="3.2 接口变更", text=text)]

    entities = extract_entities(chapters)

    assert len(entities) == 1
    assert "图3 回收站流程" in entities[0].context


def test_entity_carries_context_lines():
    """实体带上 `context` 与 1-based 行号（落库时写进 JSON 信封）。"""
    text = "第一行正文\n第二行正文\n回收站列表支持批量删除\n第四行正文"
    chapters = [ChapterInput(chapter_id=1, title="3.2 接口变更", text=text)]

    entity = extract_entities(chapters)[0]

    assert entity.context_start == 1
    assert entity.context_end == 4
    assert "第一行正文" in entity.context


# ---------------------------------------------------------------- AC-424 落库


def _run_new_analysis(client: TestClient, db: Session, *, text: str):
    """建一条分析记录并跑完匹配（Mock 默认判新增）。"""
    chain, analysis_id = _match_analysis(
        client, db, chapters=[("3.2 接口变更", text)]
    )
    _baseline_function(db, chain)
    _summary, _provider, analysis, _matcher = _run(db, chain, analysis_id)
    return chain, analysis_id, analysis


def test_ac_424_new_row_writes_context_envelope(client: TestClient, db: Session):
    """AC-424：新增类行落**合法 JSON 信封**，`raw_context` 含命中行 ±3 行。"""
    text = "\n".join(
        [
            "接口名 | 方法 | 变更类型 | 说明",
            "|---|---|---|---|",
            "/file/recycle/list | POST | 新增 | 分页查询回收站，返回文件列表",
            "回收站列表支持批量删除",
        ]
    )
    _chain, analysis_id, _analysis = _run_new_analysis(client, db, text=text)

    rows = _rows(db, analysis_id)
    new_rows = [row for row in rows if row.category == "new"]
    assert new_rows, "Mock 默认判新增，应有 new 行"

    for row in new_rows:
        payload = json.loads(row.context_text)
        assert set(payload) == {
            "raw_context",
            "context_lines",
            "ai_description",
            "ai_status",
            "ai_model",
        }
        assert payload["raw_context"]
        # 17 期 T290 / AC-493：新增类实体全量进补全清单（不再只认接口路径 / 表格行）；
        # Mock 默认返回 `[]` → 尝试过但补不出来 → unavailable + 固定兜底文案。
        assert payload["ai_status"] == "unavailable"
        assert payload["ai_description"] == FALLBACK_DESCRIPTION
        assert payload["ai_model"] is None
        assert payload["context_lines"]["start"] >= 1
        assert payload["context_lines"]["end"] >= payload["context_lines"]["start"]


def test_ac_424_table_row_context_starts_with_header(client: TestClient, db: Session):
    """AC-424：表格行的 `raw_context` 以 `【表头】` 开头。"""
    text = "\n".join(
        [
            "接口名 | 方法 | 变更类型 | 说明",
            "|---|---|---|---|",
            "/file/recycle/list | POST | 新增 | 分页查询回收站，返回文件列表",
        ]
    )
    _chain, analysis_id, _analysis = _run_new_analysis(client, db, text=text)

    rows = [row for row in _rows(db, analysis_id) if row.category == "new"]
    table_row = next(
        row for row in rows if row.entity_name.startswith("/file/recycle/list")
    )

    payload = json.loads(table_row.context_text)
    assert payload["raw_context"].startswith("【表头】")


def test_ac_424_changed_row_context_text_is_null(client: TestClient, db: Session):
    """**15.6 期 D2 修订**：`changed` 行的 `context_text` **不再为 `NULL`**。

    15.5 期 T254 的 P2-7「只有新增类写 `context_text`」被 **D2 推翻**
    （spec §3.0.1 第 4 条）：详情抽屉③段要展示「需求侧原文」，
    `changed` / `affected` 行同样需要 → **所有类别都写**。

    **AI 两段对非新增类恒空**：`ai_description == ""` / `ai_status == "skipped"`
    （语义补全只对新增类有意义）。
    """
    chain, analysis_id = _match_analysis(
        client, db, chapters=[("3.2 接口变更", "账号密码登录。")]
    )
    function = _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "modify",
                "matched_target_type": "function",
                "matched_target_id": function.id,
                "impact_level": "low",
                "confidence": 0.9,
                "reasons": ["同一功能"],
            }
        )
    ]
    _run(db, chain, analysis_id, queue=queue)

    rows = _rows(db, analysis_id)
    assert rows and all(row.category == "changed" for row in rows)
    for row in rows:
        payload = json.loads(row.context_text)
        assert payload["raw_context"], "changed 行的 raw_context 应非空"
        assert payload["ai_description"] == ""
        assert payload["ai_status"] == "skipped"
        assert payload["context_lines"]["start"] >= 1


def test_ac_424_detail_endpoint_returns_context_fields(
    client: TestClient, db: Session
):
    """详情端点返回 `raw_context` / `ai_description` / `ai_status`。"""
    chain, analysis_id = _match_analysis(
        client, db, chapters=[("3.2 接口变更", "回收站列表支持批量删除")]
    )
    _baseline_function(db, chain)
    _run(db, chain, analysis_id)
    headers = H.login(client, chain["admin"])

    result_id = _rows(db, analysis_id)[0].id
    response = client.get(
        f"{_results_url(chain, analysis_id)}/{result_id}", headers=headers
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["raw_context"]
    # 17 期 T290 / AC-493：普通中文新增类实体也进补全清单；
    # Mock 默认返回 `[]` → 尝试过但补不出来 → unavailable + 固定兜底文案。
    assert payload["ai_description"] == FALLBACK_DESCRIPTION
    assert payload["ai_status"] == "unavailable"


def test_ac_424_detail_endpoint_tolerates_broken_envelope(
    client: TestClient, db: Session
):
    """AC-424 读侧容错：信封**解析失败** → 返回空 `ai_description`，**绝不 500**。"""
    chain, analysis_id = _match_analysis(
        client, db, chapters=[("3.2 接口变更", "回收站列表支持批量删除")]
    )
    _baseline_function(db, chain)
    _run(db, chain, analysis_id)
    headers = H.login(client, chain["admin"])

    row = _rows(db, analysis_id)[0]
    row.context_text = "{这不是合法 JSON"
    db.flush()

    response = client.get(
        f"{_results_url(chain, analysis_id)}/{row.id}", headers=headers
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["ai_description"] == ""
    assert payload["raw_context"] == "{这不是合法 JSON"


def test_ac_424_draft_points_back_to_match_result(client: TestClient, db: Session):
    """D5：草稿回指结果行（`source_match_result_id` 与 `draft_id` 互为反向指针）。"""
    _chain, analysis_id, _analysis = _run_new_analysis(
        client, db, text="新增回收站列表功能"
    )

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts, "新增类应落草稿"

    for draft in drafts:
        assert draft.source_match_result_id is not None
        row = db.get(IncrementalMatchResult, draft.source_match_result_id)
        assert row is not None
        assert row.draft_id == draft.id


def test_stats_record_cleaned_count(client: TestClient, db: Session):
    """清洗命中按规则码进 `stats.match_cleaned_count`（只进 JSON，不改表）。"""
    _chain, analysis_id, analysis = _run_new_analysis(
        client, db, text="图3 回收站流程\n回收站列表支持批量删除"
    )

    counts = (analysis.stats or {})["match_cleaned_count"]
    assert counts["CAPTION_NUMBERED"] == 1
