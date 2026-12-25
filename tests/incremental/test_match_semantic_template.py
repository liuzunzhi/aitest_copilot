"""**F-1：AI 推导所属模块**（15.6 期 T268.1 · AC-450 / AC-451 / AC-452）。

| AC | 断言要点 |
|---|---|
| **AC-450** | 语义补全的模型输出含 `module_name` → 草稿行的 `parent_module_name` 被预填、`module_name_source='ai_suggested'` |
| **AC-451** | 一条 `module_name_source='ai_suggested'` 的草稿被**采纳** → `module_name_source` 变 `'confirmed'` |
| **AC-452** | 用户采纳时选了 / 输入了模块名（不论来自 AI 推导还是用户自己填）→ 最终 `module_name_source == 'confirmed'` |

**另外钉住的判据**：

| 项 | 判据 |
|---|---|
| **不增加调用次数** | 语义补全仍**每批 1 次调用**（`module_name` 是**同一次调用的副产物**，不是多一次） |
| **`complete_descriptions` 薄包装** | 既有 10 条纯函数用例**零改动**仍绿（返回形状仍是 `{index: 描述}`） |
| **取值优先级** | `module_name`（语义补全）> `target_module_name`（匹配侧）> `None` |
| **`null` 是三态之一** | 模型没给模块名 → `module_name_source` 是 `None`（**不是** `ai_suggested`） |
| **无 `user_typed`** | 状态机只有 `null` / `ai_suggested` / `confirmed`（评审修订 P2-6） |
| **`update_draft` 零改动** | 编辑草稿**不改** `module_name_source`（它本来就不处理模块名） |

**为什么 `module_name` 与 `target_module_name` 是两件事**：

| 字段 | 谁给的 | 说的是什么 |
|---|---|---|
| `target_module_name` | **匹配侧**（模型判「新增」时说的） | 「这个新实体属于哪个模块」 |
| `module_name` | **语义补全侧**（补描述时顺带说的） | 「这个实体的业务用途 + 归属模块」 |

**取值优先级**：`module_name` 优先；它为空则回落 `target_module_name`；
都为空 → `None`（交给用户填）。
"""

import json

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.baselines import new_drafts
from app.incremental.match_semantic import (
    SemanticItem,
    complete_details,
    complete_descriptions,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import IncrementalMatchResult, PromptTemplate
from app.models.user import User
from tests.incremental import helpers as H
from tests.incremental.test_match_api import (
    _baseline_function,
    _match_analysis,
    _run,
)

# ---------------------------------------------------------------- 判据（写死字面量）

SOURCE_AI_SUGGESTED = "ai_suggested"
SOURCE_CONFIRMED = "confirmed"


# ---------------------------------------------------------------- 纯函数：输出契约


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


def test_complete_details_returns_description_and_module_name():
    """`complete_details` 返回 `{index: {"description":…, "module_name":…}}`。"""
    provider = _EchoProvider(
        json.dumps(
            [
                {"index": 0, "description": "新建分享链接", "module_name": "分享模块"},
                {"index": 1, "description": "查询回收站列表", "module_name": "文件管理"},
            ]
        )
    )

    result = complete_details(provider=provider, items=ITEMS)

    assert result[0]["description"] == "新建分享链接"
    assert result[0]["module_name"] == "分享模块"
    assert result[1]["description"] == "查询回收站列表"
    assert result[1]["module_name"] == "文件管理"
    # **整批只调一次**——`module_name` 是同一次调用的副产物
    assert len(provider.calls) == 1


def test_complete_details_module_name_is_optional():
    """`module_name` **可缺省**：模型没给 → `None`（不报错、不猜）。"""
    provider = _EchoProvider(
        json.dumps([{"index": 0, "description": "新建分享链接"}])
    )

    result = complete_details(provider=provider, items=ITEMS)

    assert result[0]["description"] == "新建分享链接"
    assert result[0]["module_name"] is None


def test_complete_details_normalizes_invalid_module_name():
    """`module_name` 非字符串 / 空串 / 纯空白 → **归一化成 `None`**。"""
    provider = _EchoProvider(
        json.dumps(
            [
                {"index": 0, "description": "有效", "module_name": 123},
                {"index": 1, "description": "有效", "module_name": "   "},
            ]
        )
    )

    result = complete_details(provider=provider, items=ITEMS)

    assert result[0]["module_name"] is None
    assert result[1]["module_name"] is None


def test_complete_details_keeps_existing_guards():
    """**既有护栏逐字保留**：index 越界丢弃 / 坏 JSON 全 `None` / 描述空 → 该条降级。"""
    provider = _EchoProvider("这不是 JSON")

    result = complete_details(provider=provider, items=ITEMS)

    assert result[0]["description"] is None
    assert result[0]["module_name"] is None
    assert result[1]["description"] is None
    # **键集必须与传入的 items 一致**（越界 index 不能凭空多出键）
    assert set(result) == {0, 1}


def test_complete_descriptions_is_thin_wrapper():
    """`complete_descriptions` 是**薄包装**：只回 `{index: description}`。

    **既有用例零改动的保证**（T268 的核心约束之一）。
    """
    provider = _EchoProvider(
        json.dumps(
            [{"index": 0, "description": "新建分享链接", "module_name": "分享模块"}]
        )
    )

    result = complete_descriptions(provider=provider, items=ITEMS)

    assert result == {0: "新建分享链接", 1: None}
    assert isinstance(result[0], str), "薄包装必须回**字符串**，不是 dict"


def test_complete_details_empty_items_does_not_call():
    """没有待补全实体 → **不调模型**（省一次调用）。"""
    provider = _EchoProvider("[]")

    result = complete_details(provider=provider, items=[])

    assert result == {}
    assert provider.calls == []


# ---------------------------------------------------------------- G-2：模板进表（T269）


def _semantic_template_row(db: Session):
    """库里那条语义补全模板（**按名字取**——名字是稳定契约）。"""
    from app.incremental.match_semantic import SEMANTIC_TEMPLATE_NAME

    row = db.scalar(
        select(PromptTemplate).where(PromptTemplate.name == SEMANTIC_TEMPLATE_NAME)
    )
    assert row is not None, "迁移 0041 应播种这条模板"
    return row


def test_ac_453_template_body_is_read_from_db(db: Session):
    """**AC-453**：读侧取的是**库里模板的正文**（不是模块常量）。

    **这条是 G-2 的核心**：正文从**代码常量**搬进了**模板表**——
    读侧必须真的从库里读，否则「改表即生效」就是空话。
    """
    from app.incremental.match_semantic import (
        MATCH_SEMANTIC_SYSTEM_PROMPT,
        load_semantic_template,
    )

    template = _semantic_template_row(db)

    assert load_semantic_template(db) == template.system_prompt
    # **库里正文与模块常量逐字一致**（AC-454 的防漂移钉子）——
    # T269 把「加 `module_name` 后的正文」迁进了表，两处必须一致。
    assert template.system_prompt == MATCH_SEMANTIC_SYSTEM_PROMPT
    # **前缀一字不动**（Mock 按 `startswith` 分流）
    assert template.system_prompt.startswith("[MATCH_SEMANTIC]")


def test_ac_453_modified_template_takes_effect_without_release(
    client: TestClient, db: Session
):
    """**AC-453 核心**：改了库里的正文 → 跑匹配 → **补全用的是改后的**（不发版）。

    **怎么验「用的是改后的」**：把模板正文**改成一个带自定义标记的版本**
    → 跑匹配 → 断言**模型收到的 system prompt 里含那个标记**。

    **为什么标记要看 system 而不是看结果**：Mock 按 `startswith` 分流，
    改前缀会破坏分流 → **标记放在**首行**之后**（正文里加一行说明）。
    """
    from app.incremental import match_semantic

    template = _semantic_template_row(db)
    original = template.system_prompt
    marker = "【本次由管理员改过的 Prompt】"
    template.system_prompt = original.replace(
        "要求：", f"{marker}\n要求：", 1
    )
    db.flush()
    db.commit()

    try:
        chain, analysis_id = _interface_path_chain(client, db)
        _baseline_function(db, chain)

        _summary, provider, _analysis, _m = _run(
            db, chain, analysis_id, queue=_match_queue("分享模块")
        )

        # **模型收到的 system prompt 含管理员改的那个标记**
        semantic_calls = [
            call
            for call in provider.calls
            if call.system.startswith("[MATCH_SEMANTIC]")
        ]
        assert semantic_calls, "没调到语义补全"
        assert marker in semantic_calls[0].system, (
            f"补全用的不是改后的 Prompt：{semantic_calls[0].system[:120]!r}"
        )
        # **模块常量没被动**（改表不改代码）
        assert marker not in match_semantic.MATCH_SEMANTIC_SYSTEM_PROMPT
        print("[断言] AC-453：改表即生效（模型收到的是改后的 Prompt）")
    finally:
        # **还原**（库里是**共享的**测试数据，不还原会污染后面的用例）
        template.system_prompt = original
        db.flush()
        db.commit()


def test_ac_453_missing_template_falls_back_to_constant(db: Session):
    """**模板缺失 → 回落模块常量 + 不抛**（降级不拖垮整轮）。

    **怎么制造「缺失」**：把模板行的 `status` 改成 `disabled`——
    `load_semantic_template` 只取 `active` 的 → **读不到**（等价于缺失）。
    """
    from app.incremental.match_semantic import (
        MATCH_SEMANTIC_SYSTEM_PROMPT,
        load_semantic_template,
    )

    template = _semantic_template_row(db)
    original_status = template.status
    template.status = "disabled"
    db.flush()

    try:
        # **不抛异常** + **回落模块常量**
        assert load_semantic_template(db) == MATCH_SEMANTIC_SYSTEM_PROMPT
        print("[断言] 模板停用 → 回落模块常量（不抛）")
    finally:
        template.status = original_status
        db.flush()
        db.commit()


def test_ac_453_disabled_template_falls_back_to_constant(db: Session):
    """**模板停用 → 回落模块常量 + 不抛**（`downgrade` 就是这么停用的）。"""
    from app.incremental.match_semantic import (
        MATCH_SEMANTIC_SYSTEM_PROMPT,
        load_semantic_template,
    )

    template = _semantic_template_row(db)
    original_status = template.status
    template.status = "disabled"
    db.flush()
    db.commit()

    try:
        assert load_semantic_template(db) == MATCH_SEMANTIC_SYSTEM_PROMPT
    finally:
        template.status = original_status
        db.flush()
        db.commit()


def test_ac_453_match_run_survives_missing_template(
    client: TestClient, db: Session
):
    """**模板停用时，整轮匹配照常跑完**（不 500、结果行照落）。

    **为什么必须单独钉**：降级路径的**真正风险**不是「读模板」那一步抛不抛，
    而是**整轮匹配会不会挂**——语义补全是匹配的一环，
    它降级不该拖垮整轮（spec D7「补全失败绝不阻断匹配」）。
    """
    template = _semantic_template_row(db)
    original_status = template.status
    template.status = "disabled"
    db.flush()
    db.commit()

    try:
        chain, analysis_id = _interface_path_chain(client, db)
        _baseline_function(db, chain)

        summary, provider, _analysis, _m = _run(
            db, chain, analysis_id, queue=_match_queue()
        )

        # **结果行照落**
        assert summary.result_count > 0
        rows = db.scalars(
            select(IncrementalMatchResult).where(
                IncrementalMatchResult.analysis_id == analysis_id,
                IncrementalMatchResult.category == "new",
            )
        ).all()
        assert rows
        # **调用次数不变**（匹配 1 次 + 补全 1 次 = 2 次）
        assert len(provider.calls) == 2
        print("[断言] 模板停用 → 整轮匹配照常跑完（结果行照落 + 调用次数不变）")
    finally:
        template.status = original_status
        db.flush()
        db.commit()


def test_load_semantic_template_reads_the_single_row(db: Session):
    """**同名只有一行**（唯一键保证）+ **改那一行的正文 → 读侧立刻读到改后的**。

    **为什么是这条而不是「取版本号最高」**：
    `prompt_templates` 的唯一键 `uk_ptemplates_type_name` = `(task_type, name)`
    → **同名只可能有一行**；`version_no` 的真实语义是**就地自增**
    （`template_service.update_template` 改正文时 `version_no += 1`，
    **不新增行**）——**「同名多版」在当前表结构下不存在**。

    → **「改表即生效」的真正含义**：管理员在系统设置里改正文
    → **那一行的 `system_prompt` 变了** → 读侧**立刻读到改后的**。
    """
    from app.incremental.match_semantic import (
        SEMANTIC_TEMPLATE_NAME,
        load_semantic_template,
    )

    rows = list(
        db.scalars(
            select(PromptTemplate).where(
                PromptTemplate.name == SEMANTIC_TEMPLATE_NAME
            )
        ).all()
    )
    # **同名只有一行**（唯一键 `(task_type, name)` 钉着）
    assert len(rows) == 1, f"同名模板应只有 1 行，实际 {len(rows)} 行"
    row = rows[0]

    original = row.system_prompt
    marker = "【读侧立刻读到的新正文】"
    row.system_prompt = original + marker
    db.flush()

    try:
        loaded = load_semantic_template(db)
        assert loaded.endswith(marker), f"读侧没读到改后的正文：{loaded[-40:]!r}"
        print("[断言] 同名只有一行 + 改那一行 → 读侧立刻读到改后的")
    finally:
        row.system_prompt = original
        db.flush()
        db.commit()


# ---------------------------------------------------------------- 落库（AC-450）


def _interface_path_chain(client: TestClient, db: Session):
    """一个章节里放着**接口路径**（触发语义补全）。"""
    return _match_analysis(
        client,
        db,
        chapters=[("3.2 接口变更", "/file/share/create")],
    )


def _match_queue(module_name: str | None = "分享模块") -> list[str]:
    """Mock 队列：匹配那一次 + 补全那一次（**补全顺带返回模块名**）。"""
    match_payload = {
        "match": "null",
        "has_history": False,
        "impact_level": "none",
        "confidence": 0.5,
        "reasons": ["新接口"],
    }
    semantic_entry: dict = {"index": 0, "description": "新建分享链接，支持设置有效期"}
    if module_name is not None:
        semantic_entry["module_name"] = module_name
    return [json.dumps(match_payload), json.dumps([semantic_entry])]


def _drafts(db: Session, analysis_id: int) -> list[BaselineNewDraft]:
    return list(
        db.scalars(
            select(BaselineNewDraft).where(
                BaselineNewDraft.analysis_id == analysis_id
            )
        ).all()
    )


def test_ac_450_draft_gets_ai_suggested_module_name(client: TestClient, db: Session):
    """AC-450：模型给了模块名 → 草稿 `parent_module_name` 预填 + `module_name_source='ai_suggested'`。

    17 期 T290 / AC-494 新增「原文校验 + 基线已有模块名复用」：
    这里先建一个同名基线模块「分享模块」，让模型给的模块名走**复用已有模块名**通路。
    """
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="分享模块",
        function_name="分享",
    )

    _run(db, chain, analysis_id, queue=_match_queue("分享模块"))

    drafts = _drafts(db, analysis_id)
    assert drafts
    draft = drafts[0]
    assert draft.parent_module_name == "分享模块"
    assert draft.module_name_source == SOURCE_AI_SUGGESTED


def test_ac_450_module_name_absent_leaves_source_null(client: TestClient, db: Session):
    """AC-450 的第三态：模型**没给**模块名 → `module_name_source` 是 `None`。

    **不是** `ai_suggested`——「模型没推导」与「模型推导了」是两回事。
    """
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)

    _run(db, chain, analysis_id, queue=_match_queue(module_name=None))

    drafts = _drafts(db, analysis_id)
    assert drafts
    draft = drafts[0]
    assert draft.module_name_source is None
    # **没有模块名可回落** → `parent_module_name` 也空着（交给用户填）
    assert draft.parent_module_name is None


def test_ac_450_semantic_completion_still_one_call(client: TestClient, db: Session):
    """**不增加调用次数**：补全仍每批 1 次（`module_name` 是副产物）。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)

    _summary, provider, _analysis, _m = _run(
        db, chain, analysis_id, queue=_match_queue("分享模块")
    )

    # 匹配 1 次 + 补全 1 次 = 2 次（**没有**多一次专门问模块名）
    assert len(provider.calls) == 2


def test_ac_450_module_name_falls_back_to_target_module_name(
    client: TestClient, db: Session
):
    """**取值优先级**：语义补全没给 → 回落匹配侧的 `target_module_name`。"""
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)

    # 匹配那一次**带** `target_module_name`（15 期 T246 的匹配侧模块名）
    match_payload = {
        "match": "null",
        "has_history": False,
        "impact_level": "none",
        "confidence": 0.5,
        "reasons": ["新接口"],
        "target_module_name": "匹配侧模块",
    }
    _run(
        db,
        chain,
        analysis_id,
        queue=[
            json.dumps(match_payload),
            json.dumps([{"index": 0, "description": "新建分享链接"}]),
        ],
    )

    rows = db.scalars(
        select(IncrementalMatchResult).where(
            IncrementalMatchResult.analysis_id == analysis_id,
            IncrementalMatchResult.category == "new",
        )
    ).all()
    assert rows
    assert rows[0].target_module_name == "匹配侧模块"

    drafts = _drafts(db, analysis_id)
    assert drafts
    assert drafts[0].parent_module_name == "匹配侧模块"


def test_ac_450_semantic_module_name_wins_over_target_module_name(
    client: TestClient, db: Session
):
    """**取值优先级**：两个模块名都有 → **语义补全侧（`module_name`）优先**。

    **两个都存在**才钉得住优先级——只测「回落」测不出「谁优先」。
    """
    chain, analysis_id = _interface_path_chain(client, db)
    _baseline_function(db, chain)
    # 17 期 T290 / AC-494：语义侧模块名需通过原文校验（或是既有基线模块名）
    H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name="语义补全侧模块",
        function_name="语义补全侧",
    )

    match_payload = {
        "match": "null",
        "has_history": False,
        "impact_level": "none",
        "confidence": 0.5,
        "reasons": ["新接口"],
        "target_module_name": "匹配侧模块",
    }
    _run(
        db,
        chain,
        analysis_id,
        queue=[
            json.dumps(match_payload),
            json.dumps(
                [
                    {
                        "index": 0,
                        "description": "新建分享链接",
                        "module_name": "语义补全侧模块",
                    }
                ]
            ),
        ],
    )

    drafts = _drafts(db, analysis_id)
    assert drafts
    assert drafts[0].parent_module_name == "语义补全侧模块"
    # **模型给了模块名** → 来源标记是 `ai_suggested`
    assert drafts[0].module_name_source == SOURCE_AI_SUGGESTED


# ---------------------------------------------------------------- 采纳（AC-451 / AC-452）


def _draft_with_source(db: Session, *, source: str | None) -> tuple[BaselineNewDraft, User]:
    """造一条**带 `module_name_source`** 的草稿（直接赋值，与写路径同款手法）。

    **必须挂分析记录**——采纳功能草稿要写 `new` 标签，标签要求有
    `source_analysis_id` 可挂（否则报 `AdoptTargetInvalid`）。
    """
    chain = H.build_chain(db)
    analysis = H.make_analysis(db, chain)
    draft = new_drafts.create_draft(
        db,
        project_id=chain["project"].id,
        actor=chain["admin"],
        payload={
            "entity_type": "function",
            "name": "回收站",
            "source": "first_pass",
            "label_type": "new",
            "parent_module_name": "文件管理模块",
            "analysis_id": analysis.id,
            "document_id": analysis.document_id,
            "document_version_id": analysis.document_version_id,
        },
    )
    draft.module_name_source = source
    db.flush()
    return draft, chain["admin"]


def test_ac_451_adopt_confirms_ai_suggested_source(db: Session):
    """AC-451：采纳一条 `ai_suggested` 的草稿 → `module_name_source` 变 `'confirmed'`。"""
    draft, actor = _draft_with_source(db, source=SOURCE_AI_SUGGESTED)
    draft_id = draft.id
    project_id = draft.project_id

    new_drafts.adopt_draft(
        db,
        project_id=project_id,
        actor=actor,
        draft_id=draft_id,
        parent_module_name="文件管理模块",
    )
    db.flush()

    fresh = db.get(BaselineNewDraft, draft_id)
    assert fresh is not None
    assert fresh.module_name_source == SOURCE_CONFIRMED


def test_ac_452_adopt_confirms_user_picked_module(db: Session):
    """AC-452：用户自己选 / 输入了模块名 → 最终也是 `'confirmed'`。

    **三态里没有 `user_typed`**（评审修订 P2-6）——
    采纳时无法区分「选的」还是「输入的」，所以只落 `confirmed`。
    """
    draft, actor = _draft_with_source(db, source=None)
    draft_id = draft.id
    project_id = draft.project_id

    new_drafts.adopt_draft(
        db,
        project_id=project_id,
        actor=actor,
        draft_id=draft_id,
        parent_module_name="用户自己填的模块",
    )
    db.flush()

    fresh = db.get(BaselineNewDraft, draft_id)
    assert fresh is not None
    assert fresh.module_name_source == SOURCE_CONFIRMED


def test_ac_452_update_draft_does_not_change_module_name_source(db: Session):
    """`update_draft` **零改动**：编辑草稿**不碰** `module_name_source`。

    **P2-6 的落点**：草稿行本就**没有模块名编辑能力**，
    「`PATCH` 拒绝改已 confirmed 的模块名」是在防一个**不存在的漏洞**。
    """
    draft, actor = _draft_with_source(db, source=SOURCE_AI_SUGGESTED)

    new_drafts.update_draft(
        db,
        project_id=draft.project_id,
        actor=actor,
        draft_id=draft.id,
        payload={"name": "回收站列表"},
    )
    db.flush()

    fresh = db.get(BaselineNewDraft, draft.id)
    assert fresh is not None
    assert fresh.name == "回收站列表"
    # **来源标记逐字不变**——`update_draft` 不管这个字段
    assert fresh.module_name_source == SOURCE_AI_SUGGESTED
