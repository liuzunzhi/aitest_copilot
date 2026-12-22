"""16 期 T272：实体短名抽取兜底纯函数（AC-474 / AC-475 / AC-479）。

| AC | 断言要点 |
|---|---|
| **AC-479** | 短名 = **第一个中文句号前的小标题**（「登录失败。同一账号连续失败5次锁定15分钟…」→「**登录失败**」），**不是**「首句截断 N 字」；表格行取**首列**（「/login \| POST \| 修改 \| …」→「**/login**」） |
| **AC-475** | **抽不出不猜**：「变更前」/「变更后」（文档结构标记）→「强制HTTPS需要在部署侧配置证书与跳转规则…」（没有小标题结构）→ 一律返回 `None`，**不产出垃圾短名** |
| **AC-474** | 抽出的短名 **≤ 20 字**；纯函数**不吞正文**（短名是原文的子串，整段正文仍由调用方带进 `excerpt` / `context`） |

**14 个真实实体名**取自开发库 `aitest_copilot_v2` 的 **analysis 13388**
（`incremental_analyses.stats.match_discarded[*].entity_name`，逐字复制）：
这是 15.6 期收官后用户试用真实文档（Matrix 系统需求变更说明书V1.1.docx）
那一轮落库的**原样**实体名——**每条都是「整段正文」**（CHAR_LENGTH 35~61）。

**为什么这 14 条能钉住口径**：它们同时覆盖了三种形态——
①「小标题。正文」的中文正文（6 条）；②表格行（4 条）；
③**反例**（4 条：2 条文档结构标记 + 2 条没有小标题结构的长句）。
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.match_context import (
    ChapterInput,
    extract_entities,
    extract_short_name,
)
from app.models.incremental import IncrementalMatchResult
from tests.incremental.test_match_api import (
    _baseline_function,
    _match_analysis,
    _run,
)

# ---------------------------------------------------------------- 真实数据（analysis 13388）

# 「小标题。正文」形态——短名 = 第一个中文句号前的那几个字
REAL_CJK_HEADINGS = [
    (
        "传输层。全站启用HTTPS并强制跳转，会话Cookie增加Secure与SameSite属性，与6.1的HTTPOnly…",
        "传输层",
    ),
    (
        "登录失败。同一账号连续失败5次锁定15分钟，同一IP每小时失败20次触发限流；锁定与限流状态在登录接口返回剩余次数与剩余…",
        "登录失败",
    ),
    (
        "扫码登录。二维码有效期120秒且仅可使用一次，登录确认与原发起会话绑定，确认成功后原会话失效；新增状态轮询接口，便于前端…",
        "扫码登录",
    ),
    (
        "会话管理。30分钟无操作自动超时，超时后需重新登录；新增退出登录接口，退出时服务端销毁会话并清理Cookie，避免共用机…",
        "会话管理",
    ),
    (
        "密码与找回。密码长度不少于8位且同时包含字母与数字；找回密码令牌一次性使用、有效期30分钟，验证通过后原密码立即失效。",
        "密码与找回",
    ),
    (
        "上传侧校验。所有上传入口校验扩展名白名单与MIME，拒绝可执行类型；路径参数做规范化校验，阻止“../”目录穿越。",
        "上传侧校验",
    ),
]

# 表格行形态——短名 = 首列（接口路径）
REAL_TABLE_ROWS = [
    ("/login | POST | 修改 | 返回增加remain_attempts、lock_seconds、captch…", "/login"),
    ("/qrlogin | POST | 修改 | 二维码改为一次性令牌，返回增加qr_token、qr_expire", "/qrlogin"),
    ("/qrlogin/status | GET | 新增 | 轮询扫码状态：waiting、scanned、confirme…", "/qrlogin/status"),
    ("/logout | POST | 新增 | 销毁会话并清理Cookie", "/logout"),
]

# 反例——**抽不出就返回 None**（不猜）
REAL_UNUSABLE = [
    # 文档结构标记（「变更前 / 变更后」说明的是"文档怎么写"，不是"功能叫什么"）
    "变更前。2.3定义扫码登录、账号密码登录与手机号找回密码三条路径；6.1提到登录重置sessionID、token校验、…",
    "变更后。在不改变三条登录路径的前提下，补充传输层强制、失败锁定与限流、扫码一次性校验、会话超时与退出、密码与找回令牌规则…",
    # 没有「小标题。正文」结构 → 整段太长 → 抽不出
    "新增tbl_login_attempt记录失败计数与锁定状态。此处选择用MySQL计数而不引入Redis，是为避免偏离2…",
    "强制HTTPS需要在部署侧配置证书与跳转规则，涉及2.2运行环境的部署说明，实施阶段需同步更新部署手册，见Q4。",
]

# 14 条全集（analysis 13388 的 14 个实体名，逐字）
REAL_ENTITY_NAMES = (
    [name for name, _ in REAL_CJK_HEADINGS]
    + [name for name, _ in REAL_TABLE_ROWS]
    + REAL_UNUSABLE
)


# ---------------------------------------------------------------- AC-479 短名的正确形态


@pytest.mark.parametrize("text,expected", REAL_CJK_HEADINGS)
def test_ac_479_short_name_is_the_heading_before_the_first_period(text: str, expected: str):
    """AC-479：短名 = **第一个中文句号前的小标题**。"""
    assert extract_short_name(text) == expected


@pytest.mark.parametrize("text,expected", REAL_TABLE_ROWS)
def test_ac_479_table_row_takes_the_first_column(text: str, expected: str):
    """AC-479：表格行取**首列**（接口路径本身就是好名字）。"""
    assert extract_short_name(text) == expected


def test_ac_479_short_name_is_not_the_first_sentence_truncated():
    """AC-479：短名**不是**「首句截断 N 字」。"""
    text = (
        "登录失败。同一账号连续失败5次锁定15分钟，同一IP每小时失败20次触发限流；"
        "锁定与限流状态在登录接口返回剩余次数与剩余…"
    )
    short = extract_short_name(text)
    assert short == "登录失败"
    assert short != text[:20]
    # 首句截断会给出「登录失败。同一账号连续失败5次锁定15分钟」这种带句号的垃圾
    assert "。" not in short


def test_ac_479_ascii_period_does_not_split():
    """AC-479：**只按中文句号「。」切**——「6.1」「sessionID」里的 ASCII 句点不是句号。"""
    text = "传输层。全站启用HTTPS并强制跳转，会话Cookie增加Secure与SameSite属性，与6.1的HTTPOnly…"
    assert extract_short_name(text) == "传输层"


def test_ac_479_svg_style_tag_is_not_a_short_name():
    """AC-479：纯符号 / 标签碎片抽不出（宁可留原名，不产出垃圾）。"""
    assert extract_short_name("</p><span>登录</span>") is None


# ---------------------------------------------------------------- AC-475 抽不出不猜


@pytest.mark.parametrize("text", REAL_UNUSABLE)
def test_ac_475_returns_none_instead_of_guessing(text: str):
    """AC-475：抽不出 → 返回 `None`（**不产出垃圾短名**）。"""
    assert extract_short_name(text) is None


def test_ac_475_structure_marker_is_not_a_function_name():
    """AC-475：「变更前 / 变更后」是**文档结构标记**，不是功能名 → 不采纳。"""
    assert (
        extract_short_name("变更前。在不改变三条登录路径的前提下，补充传输层强制、失败锁定与限流…")
        is None
    )
    assert (
        extract_short_name("变更后。2.3定义扫码登录、账号密码登录与手机号找回密码三条路径…") is None
    )


def test_ac_475_empty_and_symbol_only_input():
    """AC-475：空串 / 纯符号 → `None`（不炸）。"""
    assert extract_short_name("") is None
    assert extract_short_name("   ") is None
    assert extract_short_name("……") is None


# ---------------------------------------------------------------- AC-474 长度 / 不吞正文 / 幂等


def test_ac_474_short_name_length_within_limit():
    """AC-474：抽出的短名 **≤ 20 字**。"""
    for text in REAL_ENTITY_NAMES:
        short = extract_short_name(text)
        if short is None:
            continue
        assert len(short) <= 20, f"短名超长：{short}"


def test_ac_474_short_name_keeps_the_original_text_intact():
    """AC-474：纯函数**不吞正文**——短名是原文子串，整段正文仍在原处。"""
    for text in REAL_ENTITY_NAMES:
        short = extract_short_name(text)
        if short is None:
            continue
        assert short in text
        # 正文仍在（未被就地改写）
        assert len(text) >= len(short)


def test_ac_479_extraction_is_idempotent():
    """AC-479：短名抽取**幂等**——同一段正文两次抽结果相同；短名再抽一次还是它自己。"""
    for text in REAL_ENTITY_NAMES:
        first = extract_short_name(text)
        second = extract_short_name(text)
        assert first == second
        if first is not None:
            assert extract_short_name(first) == first


# ---------------------------------------------------------------- T273 接入（extract_entities）

# T273 端到端的输入：14 条真实实体名整段落进一个章节（逐行一条）
T273_BODY_TEXT = "\n".join(REAL_ENTITY_NAMES)


def test_t273_extract_entities_converges_long_names_to_short_names():
    """AC-474 / AC-479：`extract_entities` 把**超长整段正文**收敛为短名。"""
    chapters = [ChapterInput(chapter_id=1, title="3.7 登录增强", text=T273_BODY_TEXT)]

    by_name = {entity.name: entity for entity in extract_entities(chapters)}

    for expected in ("传输层", "登录失败", "扫码登录", "会话管理", "密码与找回", "上传侧校验"):
        assert expected in by_name, f"缺短名候选：{expected}"
        assert len(expected) <= 20
    # 表格行 → 首列接口路径
    for expected in ("/login", "/qrlogin", "/qrlogin/status", "/logout"):
        assert expected in by_name, f"缺短名候选：{expected}"
    # 所有收敛出的短名都 ≤ 20 字
    for name in ("传输层", "登录失败", "扫码登录", "会话管理", "密码与找回", "上传侧校验"):
        assert len(name) <= 20
        assert by_name[name].name_converged is True


def test_t273_extract_entities_keeps_body_text_when_name_converged():
    """AC-474：短名进 `name`，**整段正文仍在** `excerpt` / `context`（信息不丢）。"""
    chapters = [ChapterInput(chapter_id=1, title="3.7 登录增强", text=T273_BODY_TEXT)]

    by_name = {entity.name: entity for entity in extract_entities(chapters)}
    entity = by_name["登录失败"]

    assert "同一账号连续失败5次锁定15分钟" in entity.excerpt
    assert "同一账号连续失败5次锁定15分钟" in entity.context
    assert entity.name in entity.excerpt


def test_t273_extract_entities_unconverged_keeps_original_name_and_marks():
    """AC-475：抽不出短名的长正文 → **保留原名 + 标记「未收敛」**（不猜）。"""
    chapters = [ChapterInput(chapter_id=1, title="3.7 登录增强", text=T273_BODY_TEXT)]

    entities = extract_entities(chapters)
    unconverged = [entity for entity in entities if entity.name_converged is False]

    assert len(unconverged) >= 1
    names = {entity.name for entity in unconverged}
    assert any(name.startswith("变更前") for name in names)
    assert any(name.startswith("强制HTTPS需要") for name in names)
    # 原名是「整段正文」——保留了原样，未被截成垃圾短名
    for entity in unconverged:
        assert len(entity.name) > 20
        assert entity.name in entity.excerpt


def test_t273_already_short_names_are_untouched():
    """短名本来就 ≤ 20 字 → **原样保留**（不改变既有口径）。"""
    chapters = [ChapterInput(chapter_id=1, title="2.1 登录", text="账号密码登录。")]

    entity = extract_entities(chapters)[0]

    assert entity.name == "账号密码登录。"
    assert entity.name_converged is True


def test_t273_persisted_entity_name_short_and_body_in_context_text(
    client: TestClient, db: Session
):
    """AC-474 落库：`entity_name` ≤ 20 字，整段正文可在 `context_text` 里查到。"""
    text = "\n".join(
        [
            "登录失败。同一账号连续失败5次锁定15分钟，同一IP每小时失败20次触发限流；锁定与限流状态在登录接口返回剩余次数与剩余…",
            "会话管理。30分钟无操作自动超时，超时后需重新登录；新增退出登录接口，退出时服务端销毁会话并清理Cookie，避免共用机…",
        ]
    )
    chain, analysis_id = _match_analysis(client, db, chapters=[("3.7 登录增强", text)])
    _baseline_function(db, chain)
    _run(db, chain, analysis_id)

    rows = list(
        db.scalars(
            select(IncrementalMatchResult).where(
                IncrementalMatchResult.analysis_id == analysis_id
            )
        ).all()
    )
    row = next(r for r in rows if r.entity_name == "登录失败")
    assert len(row.entity_name) <= 20
    payload = json.loads(row.context_text)
    assert "同一账号连续失败5次锁定15分钟" in payload["raw_context"]

