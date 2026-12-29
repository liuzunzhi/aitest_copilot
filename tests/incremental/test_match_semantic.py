"""新增类实体的 **AI 语义补全**（15.5 期 T256.2 · AC-426 / AC-427）。

| AC | 断言要点 |
|---|---|
| **AC-426** | 新增实体是接口路径（`/file/share/create`）且无描述 → `context_text.ai_status='generated'`、`ai_description` 非空，且对应草稿的 `description` = 该描述 |
| **AC-427** | 补全调用失败 / 返回非 JSON → 全部待补全实体 `ai_status='unavailable'`、`ai_description` = 固定兜底文案，且**匹配结果行数与其它字段不受影响** |

**另外钉住的判据**：

| 项 | 判据 |
|---|---|
| **只调 1 次** | 整批补全**只发一次**请求（100 个实体 = +1 次调用，不是 +100） |
| **留痕含补全**（P0-3） | `llm_run_logs` 该轮 `call_count` = **匹配调用数 + 1**；全库该分析**只有一条** `incremental_match` 留痕 |
| **`run_match` 不写留痕** | 只调 `run_match`（不传 session）后，库里**无**新增 `incremental_match` 行 |
| **失败不阻断** | provider 抛错 → `ai_status='unavailable'` + 兜底文案 + **结果行数不变** |
| **护栏四类** | index 越界 / 返回非数组 / 描述为空 / 正常路径——**逐条**覆盖 |
| **无真实网络** | 一律用 `MockProvider`（零 socket）——**绝不真连网** |

**触发判据**（spec §3.7）：新增类 **且**（接口路径 **或** 表格行）**且**
自带描述里没有可用的中文说明。普通中文功能名（`回收站列表`）**不触发**——
模型补不出比原文更好的话。
"""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.incremental.match_semantic import (
    DESCRIPTION_MAX_LENGTH,
    FALLBACK_DESCRIPTION,
    MATCH_SEMANTIC_PREFIX,
    NEAR_SYNONYM_HINTS,
    SemanticItem,
    build_semantic_prompt,
    complete_descriptions,
    complete_details,
    has_usable_description,
    should_complete,
    table_row_description,
    validate_module_name,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalMatchResult
from app.models.llm import LLMRunLog
from tests.incremental import helpers as H
from tests.incremental.test_match_api import (
    _baseline_function,
    _match_analysis,
    _run,
    _url,
)

# ---------------------------------------------------------------- 判据（写死字面量）


def _paragraph(text: str) -> str:
    """一段普通正文（**不是**接口路径、也不是表格行）。"""
    return text


# ---------------------------------------------------------------- 纯函数：触发判据


def test_should_complete_for_interface_path():
    """接口路径 → **要补全**（它本身没有业务描述）。"""
    assert should_complete("/file/share/create", "") is True


def test_should_complete_for_table_row_without_description():
    """表格行且末列**没有业务描述** → **要补全**。

    末列是 `新增`（品类词）或 `变更类型`（列名）时都算「没有描述」——
    它们描述的是「变更类型」，不是「这个接口是干什么的」。
    """
    assert should_complete("接口路径", "/file/recycle/list | POST | 新增") is True
    assert should_complete("接口路径", "/file/recycle/list | POST | 变更类型") is True
    assert should_complete("接口路径", "/file/recycle/list | POST | 说明") is True


def test_ac_493_plain_chinese_name_triggers_completion():
    """17 期 AC-493（推翻 16 期 N1）：普通中文功能名 → **也进补全清单**。

    补全本来就是整批 1 次调用；放宽只增 item 数、不增调用次数。
    """
    assert should_complete("回收站列表", "回收站列表支持批量删除") is True


def test_ac_493_table_row_with_chinese_description_also_triggers():
    """17 期 AC-493：表格行已有中文 → 同样进补全清单（新增类实体全量）。"""
    excerpt = "/file/recycle/list | POST | 新增 | 分页查询回收站文件列表"
    assert should_complete("接口路径", excerpt) is True


def test_has_usable_description_rules():
    """「有没有可用描述」的判据（接口路径**永远没有**描述）。"""
    assert has_usable_description("/file/share/create", "") is False
    assert has_usable_description("回收站列表", "回收站列表支持批量删除") is True
    assert has_usable_description(
        "接口路径", "/file/recycle/list | POST | 新增 | 分页查询回收站文件列表"
    ) is True
    # **通用品类词不算描述**
    assert has_usable_description("接口路径", "/file/recycle/list | POST | 新增") is False


def test_table_row_description_takes_last_cell():
    """表格行的可用描述 = **末列**（用途通常在最后一列）。"""
    assert (
        table_row_description("/file/recycle/list | POST | 新增 | 分页查询回收站")
        == "分页查询回收站"
    )
    assert table_row_description("没有竖线的正文") == ""


# ---------------------------------------------------------------- 纯函数：护栏


class _BoomProvider:
    """调用就抛异常的供应商（模拟模型服务挂了）。"""

    name = "boom"

    def __init__(self) -> None:
        self.calls = []

    def chat(self, req):
        self.calls.append(req)
        raise RuntimeError("模型服务挂了")


class _EchoProvider:
    """把预设内容原样返回的供应商。"""

    name = "echo"

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls = []

    def chat(self, req):
        self.calls.append(req)
        from app.llm.schemas import LLMResponse, TokenUsage

        return LLMResponse(
            content=self.content,
            usage=TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            model=self.name,
            raw={},
        )


ITEMS = [
    SemanticItem(index=0, entity_name="/file/share/create", raw_context="接口 /file/share/create"),
    SemanticItem(index=1, entity_name="/file/recycle/list", raw_context="接口 /file/recycle/list"),
]


def test_complete_descriptions_normal_path():
    """正常路径：按 index 回填描述。"""
    provider = _EchoProvider(
        json.dumps(
            [
                {"index": 0, "description": "新建分享链接，支持设置有效期"},
                {"index": 1, "description": "分页查询回收站文件列表"},
            ]
        )
    )

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result[0] == "新建分享链接，支持设置有效期"
    assert result[1] == "分页查询回收站文件列表"
    assert len(provider.calls) == 1, "整批只调一次"


def test_complete_descriptions_drops_out_of_range_index():
    """index 越界 → **丢该条**，其余照常（不整批失败）。"""
    provider = _EchoProvider(
        json.dumps(
            [
                {"index": 0, "description": "有效描述"},
                {"index": 99, "description": "越界描述"},
                {"index": -1, "description": "负数越界"},
            ]
        )
    )

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result[0] == "有效描述"
    assert result[1] is None
    # **键集必须与传入的 items 一致**——越界的 index 不能凭空多出键
    # （只断言「值是 None」抓不到「写到了 result[99]」这种变异）。
    assert set(result) == {0, 1}
    assert result.get(99) is None
    assert result.get(-1) is None


def test_complete_descriptions_handles_non_array_payload():
    """返回**不是数组** → 全部 `None`（整批降级）。"""
    provider = _EchoProvider(json.dumps({"index": 0, "description": "不是数组"}))

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result == {0: None, 1: None}


def test_complete_descriptions_handles_broken_json():
    """返回**坏 JSON** → 全部 `None`（整批降级，不抛）。"""
    provider = _EchoProvider("这不是 JSON")

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result == {0: None, 1: None}


def test_complete_descriptions_rejects_empty_description():
    """描述为空串 / 非字符串 → 该条 `None`。"""
    provider = _EchoProvider(
        json.dumps(
            [
                {"index": 0, "description": "   "},
                {"index": 1, "description": 123},
            ]
        )
    )

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result[0] is None
    assert result[1] is None


def test_complete_descriptions_truncates_long_description():
    """超长描述 → 截断到 200 字。"""
    provider = _EchoProvider(
        json.dumps([{"index": 0, "description": "描" * 500}])
    )

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert len(result[0]) == DESCRIPTION_MAX_LENGTH


def test_complete_descriptions_swallows_provider_error():
    """provider 抛异常 → **全部 `None`，不抛**（补全失败不拖垮整轮）。"""
    provider = _BoomProvider()

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result == {0: None, 1: None}


def test_complete_descriptions_keeps_first_valid_on_duplicate_index():
    """重复 index → **第一条有效值胜出**。"""
    provider = _EchoProvider(
        json.dumps(
            [
                {"index": 0, "description": "第一条"},
                {"index": 0, "description": "第二条"},
            ]
        )
    )

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result[0] == "第一条"


def test_complete_descriptions_with_empty_items_does_not_call():
    """没有待补全实体 → **不调模型**（省一次调用）。"""
    provider = _EchoProvider("[]")

    result = complete_descriptions(provider=provider, items=[])

    assert result == {}
    assert provider.calls == []


def test_semantic_prefix_parity_with_mock():
    """`mock.py` 里的前缀与本模块**逐字一致**（两处各有一份字面量）。"""
    from app.llm import mock as mock_module

    assert mock_module.MATCH_SEMANTIC_SYSTEM_PREFIX == MATCH_SEMANTIC_PREFIX


def test_mock_semantic_branch_returns_array():
    """Mock 的 `[MATCH_SEMANTIC]` 分支返回**空数组**（Mock 说不了业务语义）。"""
    from app.llm.mock import MockProvider
    from app.llm.schemas import LLMRequest

    provider = MockProvider()
    content = provider.chat(
        LLMRequest(system=f"{MATCH_SEMANTIC_PREFIX} 你是助手。", user="u")
    ).content

    assert json.loads(content) == []


# ---------------------------------------------------------------- 落库（AC-426 / AC-427）


def _interface_path_chain(client: TestClient, db: Session):
    """一个章节里放着**接口路径**（触发语义补全）。"""
    return _match_analysis(
        client,
        db,
        chapters=[("3.2 接口变更", "/file/share/create")],
    )


def _new_rows(db: Session, analysis_id: int) -> list[IncrementalMatchResult]:
    return list(
        db.scalars(
            select(IncrementalMatchResult).where(
                IncrementalMatchResult.analysis_id == analysis_id,
                IncrementalMatchResult.category == "new",
            )
        ).all()
    )


def test_ac_426_new_row_gets_generated_description(client: TestClient, db: Session):
    """AC-426：接口路径且无描述 → `ai_status='generated'`、`ai_description` 非空。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        ),
        json.dumps(
            [
                {
                    "index": 0,
                    "description": "新建分享链接，支持设置有效期与访问密码",
                }
            ]
        ),
    ]

    _run(db, chain, analysis_id, queue=queue)

    rows = _new_rows(db, analysis_id)
    assert rows
    payload = json.loads(rows[0].context_text)
    assert payload["ai_status"] == "generated"
    assert payload["ai_description"] == "新建分享链接，支持设置有效期与访问密码"


def test_ac_426_draft_description_comes_from_ai(client: TestClient, db: Session):
    """AC-426：对应草稿的 `description` = 该描述。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        ),
        json.dumps(
            [{"index": 0, "description": "新建分享链接，支持设置有效期与访问密码"}]
        ),
    ]

    _run(db, chain, analysis_id, queue=queue)

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts
    assert drafts[0].description == "新建分享链接，支持设置有效期与访问密码"


def test_ac_427_provider_error_falls_back(client: TestClient, db: Session):
    """AC-427：补全调用失败 → `unavailable` + 固定兜底文案。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        ),
        "这不是 JSON",
    ]

    _run(db, chain, analysis_id, queue=queue)

    rows = _new_rows(db, analysis_id)
    assert rows
    payload = json.loads(rows[0].context_text)
    assert payload["ai_status"] == "unavailable"
    assert payload["ai_description"] == FALLBACK_DESCRIPTION


def test_ac_427_failure_does_not_change_row_count(client: TestClient, db: Session):
    """AC-427：补全失败**不影响**结果行数与其它字段。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        ),
        "这不是 JSON",
    ]

    _run(db, chain, analysis_id, queue=queue)

    rows = _new_rows(db, analysis_id)
    assert len(rows) == 1
    row = rows[0]
    # 其它字段**不受影响**
    assert row.category == "new"
    assert row.entity_name == "/file/share/create"
    assert row.reasons == ["新接口"]
    assert row.confidence == 0.5
    # 原文上下文仍在
    payload = json.loads(row.context_text)
    assert payload["raw_context"]


def test_ac_427_failed_completion_still_writes_draft(
    client: TestClient, db: Session
):
    """AC-427：补全失败**照样落草稿**（草稿的描述 = 兜底文案）。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        ),
        "这不是 JSON",
    ]

    _run(db, chain, analysis_id, queue=queue)

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts
    assert drafts[0].description == FALLBACK_DESCRIPTION


def test_ac_493_plain_chinese_entity_is_completed(client: TestClient, db: Session):
    """17 期 AC-493：普通中文功能名也进补全清单（`ai_status='generated'`）。

    整批仍只 **1 次**补全调用（匹配 1 次 + 补全 1 次 = 2 次，R24）。
    """
    chain, analysis_id = _match_analysis(
        client, db, chapters=[("3.2 接口变更", "回收站列表支持批量删除")]
    )
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新功能"],
            }
        ),
        json.dumps(
            [{"index": 0, "description": "回收站列表支持批量删除", "module_name": ""}]
        ),
    ]

    _summary, provider, _analysis, _m = _run(db, chain, analysis_id, queue=queue)

    rows = _new_rows(db, analysis_id)
    assert rows
    payload = json.loads(rows[0].context_text)
    assert payload["ai_status"] == "generated"
    assert payload["ai_description"] == "回收站列表支持批量删除"
    # 匹配 1 次 + 整批补全 1 次
    assert len(provider.calls) == 2

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts
    assert drafts[0].description == "回收站列表支持批量删除"


# ---------------------------------------------------------------- 留痕（P0-3）


def test_execute_match_run_writes_run_log(client: TestClient, db: Session):
    """**P0-3**：留痕由 `execute_match_run` 写，且 `call_count` **含补全调用**。

    **spec §7.1 #3 登记的新用例**（原 `test_run_match_writes_run_log`
    改写成了「`run_match` **不再**写留痕」，见 `test_matcher_guards.py`）。

    判据：`call_count` = **匹配调用数 + 补全调用数**，
    且该分析**只有一条** `incremental_match` 留痕。
    """
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        ),
        json.dumps([{"index": 0, "description": "新建分享链接"}]),
    ]

    _summary, provider, _analysis, _m = _run(db, chain, analysis_id, queue=queue)

    # 匹配 1 次 + 补全 1 次 = 2 次模型调用
    assert len(provider.calls) == 2

    logs = list(
        db.scalars(
            select(LLMRunLog).where(
                LLMRunLog.task_type == "incremental_match",
                LLMRunLog.analysis_id == analysis_id,
            )
        ).all()
    )
    assert len(logs) == 1, "整轮只该有一条 incremental_match 留痕"
    assert logs[0].call_count == 2
    assert logs[0].status == "succeeded"


def test_run_match_alone_writes_no_run_log(db: Session):
    """**P0-3**：只调 `run_match` → 库里**无** `incremental_match` 留痕。"""
    from app.incremental.matcher import run_match
    from app.llm.mock import MockProvider

    provider = MockProvider()
    run_match(
        provider=provider,
        entities=[],
        candidates=[],
        system_prompt="[MATCH_SYSTEM] 你是助手。",
        user_prompt="[MATCH_USER] 请判断。",
    )

    count = db.scalar(
        select(func.count())
        .select_from(LLMRunLog)
        .where(LLMRunLog.task_type == "incremental_match")
    )

    assert count == 0


def test_semantic_completion_is_called_once_per_batch(
    client: TestClient, db: Session
):
    """**整批只调 1 次**（N 个实体 ≠ N 次调用）。"""
    chapter_text = "\n".join(
        [f"/file/share/create{i}" for i in range(5)]
    )
    chain, analysis_id = _match_analysis(
        client, db, chapters=[("3.2 接口变更", chapter_text)]
    )
    _baseline_function(db, chain)
    queue = [
        json.dumps(
            {
                "match": "null",
                "has_history": False,
                "impact_level": "none",
                "confidence": 0.5,
                "reasons": ["新接口"],
            }
        )
        for _ in range(5)
    ]
    queue.append(json.dumps([{"index": 0, "description": "新建分享链接"}]))

    _summary, provider, _analysis, _m = _run(db, chain, analysis_id, queue=queue)

    # 5 次匹配 + **1 次**补全
    assert len(provider.calls) == 6


def test_ac_493_paragraph_entity_triggers_completion():
    """17 期 AC-493：普通段落实体同样进补全清单（新增类实体全量）。"""
    assert should_complete("回收站列表", _paragraph("回收站列表支持批量删除")) is True


# ---------------------------------------------------------------- 17 期 T290：AC-493 / AC-494


def test_ac_493_semantic_items_include_all_new_entities():
    """`_semantic_items`：新增类实体全量进清单（普通中文名也在内）；非新增类不进来。"""
    from types import SimpleNamespace

    from app.incremental.match_prompt import RequirementEntity
    from app.incremental.service import _semantic_items

    entities = [
        RequirementEntity(
            entity_type="function", name=name, chapter_id=1, excerpt=name, context=name
        )
        for name in ("令牌安全", "回收站列表支持批量删除", "/file/share/create")
    ]
    outcomes = [
        SimpleNamespace(category="new", entity_name=entity.name)
        for entity in entities
    ] + [SimpleNamespace(category="changed", entity_name="变更实体")]

    items, index_by_name = _semantic_items(entities, outcomes)

    assert [item.entity_name for item in items] == [
        "令牌安全",
        "回收站列表支持批量删除",
        "/file/share/create",
    ]
    assert index_by_name == {
        "令牌安全": 0,
        "回收站列表支持批量删除": 1,
        "/file/share/create": 2,
    }


def test_ac_494_prompt_contains_baseline_module_names_and_wording():
    """补全 Prompt 保留基线已有模块名清单 + 按业务域/原文原词约束（18 期 T301 改口径）。"""
    items = [SemanticItem(index=0, entity_name="/file/share/create", raw_context="接口")]

    prompt = build_semantic_prompt(items, existing_module_names=["登录", "上传"])

    assert "## 基线已有模块名（仅供参考，不强制复用）" in prompt
    assert "- 登录" in prompt
    assert "- 上传" in prompt
    assert "## 模块名用词约束" in prompt
    # 18 期 T301 / AC-514：模型主判断 + 代码兜底，不再「优先复用」
    assert "优先复用" not in prompt
    assert "按业务域判断归属" in prompt
    assert "业务归属明确且与基线已有模块同域时才复用" in prompt
    assert "不得因名称相近硬挂已有模块" in prompt
    assert "必须使用需求文档原文里的原词" in prompt
    assert "不得近义改写" in prompt
    assert "分享≠共享" in prompt  # 来自有限枚举 NEAR_SYNONYM_HINTS（可读提示辅助）

    # 不传该参数 → 输出与改前一致（不出现新两段）
    legacy = build_semantic_prompt(items)
    assert "## 基线已有模块名" not in legacy
    assert "## 模块名用词约束" not in legacy


def test_ac_494_complete_details_passes_module_names_and_calls_once():
    """`complete_details` 把基线模块名清单带进 Prompt，仍**整批 1 次调用**（R24）。"""
    provider = _EchoProvider(
        json.dumps([{"index": 0, "description": "新建分享链接", "module_name": "登录"}])
    )

    result = complete_details(
        provider=provider, items=ITEMS, existing_module_names=["登录", "上传"]
    )

    assert len(provider.calls) == 1
    prompt = provider.calls[0].user
    assert "## 基线已有模块名（仅供参考，不强制复用）" in prompt
    assert "- 登录" in prompt
    assert "## 模块名用词约束" in prompt
    assert "优先复用" not in prompt
    assert result[0]["module_name"] == "登录"


def test_ac_494_near_synonym_table_is_limited_enum():
    """近义词表只做有限枚举（偏差 4），不做泛化。"""
    assert NEAR_SYNONYM_HINTS == (("分享", "共享"), ("登陆", "登录"), ("帐号", "账号"))


def test_ac_494_validate_module_name_reuse_existing_or_in_document():
    """18 期 T301 / AC-514：仅原文出现才保留；基线已有模块名不再自动放行；否则丢弃。"""
    document_text = "3.1 文件分享\n文件分享支持创建链接与访问控制"

    # 基线已有模块名但不在文档原文里 → 不再自动放行（模型主判断 + 代码兜底）
    assert (
        validate_module_name(
            "登录", document_text=document_text, existing_module_names=["登录"]
        )
        is None
    )
    # 文档原文出现（子串匹配，不改词边界）→ 保留（文件分享原词可用）
    assert (
        validate_module_name(
            "文件分享", document_text=document_text, existing_module_names=[]
        )
        == "文件分享"
    )
    # 近义改写（原文写「分享」写成「共享」）→ 丢弃（由原文校验承担，不靠近义词表）
    assert (
        validate_module_name(
            "文件共享", document_text=document_text, existing_module_names=[]
        )
        is None
    )
    # 分享类不挂「文件传输列表」：即使它是基线已有模块名，原文不出现也丢弃
    assert (
        validate_module_name(
            "文件传输列表",
            document_text=document_text,
            existing_module_names=["文件传输列表"],
        )
        is None
    )
    # 文档原文与基线里都没有 → 丢弃
    assert (
        validate_module_name(
            "不存在的模块", document_text=document_text, existing_module_names=["登录"]
        )
        is None
    )
    # 非字符串 / 空 → None
    assert validate_module_name(123, document_text=document_text) is None
    assert validate_module_name("   ", document_text=document_text) is None


def _analysis_with_selected_chapters(
    client: TestClient, db: Session, *, chapters, selected_indexes
):
    """建结构 + 文档 + 分析记录（只把 `selected_indexes` 的章节作为分析根）。"""
    chain = H.build_chain(db, chapters=chapters)
    headers = H.login(client, chain["admin"])
    response = client.post(
        H.BASE.format(project_id=chain["project"].id) + "/match-analyses",
        json={
            "baseline_revision_id": chain["revision"].id,
            "chapter_ids": [chain["chapters"][i].id for i in selected_indexes],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return chain, response.json()["analysis_id"]


def _match_new_null() -> str:
    return json.dumps(
        {
            "match": "null",
            "has_history": False,
            "impact_level": "none",
            "confidence": 0.5,
            "reasons": ["新接口"],
        }
    )


def test_ac_494_original_validation_uses_full_document_not_only_selected_chapter(
    client: TestClient, db: Session
):
    """原文校验范围 = **整份文档全文**（含未选中章节）：未选中章节里的模块名不被误丢弃。"""
    chain, analysis_id = _analysis_with_selected_chapters(
        client,
        db,
        chapters=[
            ("3.1 文件分享", "文件分享支持创建链接"),
            ("3.2 接口变更", "/file/share/create"),
        ],
        selected_indexes=[1],  # 只选 3.2；模块名「文件分享」只在未选中的 3.1
    )
    _baseline_function(db, chain)
    queue = [
        _match_new_null(),
        json.dumps(
            [
                {
                    "index": 0,
                    "description": "新建分享链接",
                    "module_name": "文件分享",
                }
            ]
        ),
    ]

    _run(db, chain, analysis_id, queue=queue)

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts
    assert drafts[0].parent_module_name == "文件分享"
    assert drafts[0].module_name_source == "ai_suggested"


def test_ac_494_near_synonym_module_name_is_discarded_on_flow(
    client: TestClient, db: Session
):
    """模型给「文件共享」（原文只有「文件分享」）→ 丢弃该模块名，草稿 `parent_module_name` 留空。"""
    chain, analysis_id = _analysis_with_selected_chapters(
        client,
        db,
        chapters=[("3.2 接口变更", "/file/share/create")],
        selected_indexes=[0],
    )
    _baseline_function(db, chain)
    queue = [
        _match_new_null(),
        json.dumps(
            [
                {
                    "index": 0,
                    "description": "新建分享链接",
                    "module_name": "文件共享",
                }
            ]
        ),
    ]

    _run(db, chain, analysis_id, queue=queue)

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts
    assert drafts[0].parent_module_name is None
    assert drafts[0].module_name_source is None


def test_ac_514_share_entity_not_attached_to_existing_file_transfer_module_on_flow(
    client: TestClient, db: Session
):
    """AC-514 负例：分享类不挂基线已有「文件传输列表」——原文不出现即丢弃（不再因已有放行）。"""
    chain, analysis_id = _analysis_with_selected_chapters(
        client,
        db,
        chapters=[("3.1 文件分享", "/file/share/create")],
        selected_indexes=[0],
    )
    H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="文件传输列表",
        function_name="列表查询",
    )
    db.flush()
    queue = [
        _match_new_null(),
        json.dumps(
            [
                {
                    "index": 0,
                    "description": "新建分享链接",
                    "module_name": "文件传输列表",
                }
            ]
        ),
    ]

    _run(db, chain, analysis_id, queue=queue)

    drafts = list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )
    assert drafts
    assert drafts[0].parent_module_name is None
    assert drafts[0].module_name_source is None
