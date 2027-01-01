"""15.6 期「证据与纠错」——迁移 `0041` 的数据库层断言（T259 · AC-454 / AC-455 / AC-456）

本文件在后续 Task 里继续生长（**各自独立类 / 函数，不合并**）：

| Task | 覆盖 |
|---|---|
| **T259**（本文件当前部分） | AC-454 / AC-455 / AC-456 —— 迁移 `0041` |
| **T260**（本文件当前部分） | AC-439 —— 候选清单**每轮一份**落库（含重跑替换） |
| T261 / T262 | AC-440 ~ AC-444（两列落库 / 详情端点） |

**AC-454**：`upgrade` 后模板 `version_no=1` 且 `system_prompt` 与 15.5 期模块常量
`MATCH_SEMANTIC_SYSTEM_PROMPT` **逐字一致**（迁移文件里是**逐字副本**——两处各写
一份，本文件钉住「两处一致」；抄错一个字就红）。

**AC-455**：**真跑** `downgrade 0040` → 三组列与新表全部消失，**但草稿行 / 结果行 /
批次行一个不少**（只丢证据，不丢业务数据）→ 再 `upgrade head` 回来。

**AC-456**：`scripts/check_migration.py` 对 0041 的五个目标**零漂移**。

**两个实施口径（与 AC 原文的差异已登记 tasks.md §6.2 偏差 #7）**：

1. `downgrade` 对语义补全模板是 **`status='disabled'` 停用（不是物理删行）**——
   与 `0037` 同款：物理删会被 `incremental_analyses.template_id` 的外键挡住（1451），
   停用对读侧等价（模板下拉 / 调用只取 `active`）。所以 AC-454 的
   「模板行消失」按**停用**落地，用例断言 `status == 'disabled'`。
2. 迁移往返**必须用子进程**跑 alembic（`验证约定` §3.6 铁律八：父进程里跑
   `fileConfig` 会重置全局 logging，污染后续用例的 `caplog`）。

**为什么业务行用 `session_scope()` 真提交**：alembic 在子进程里是**另一条连接**，
`db` 夹具的嵌套事务里造的行它看不见（也拿不到）——「downgrade 后行还在」只能
拿**已提交**的行来断言。用例结束在 `finally` 里清掉这些行并保证库回到 head。
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.common.db import get_engine, session_scope
from app.incremental import match_context, match_prompt
from app.incremental.match_semantic import (
    MATCH_SEMANTIC_PREFIX,
    MATCH_SEMANTIC_SYSTEM_PROMPT,
)
from app.models.baseline_new_drafts import BaselineNewDraft
from app.models.incremental import (
    IncrementalMatchCandidate,
    IncrementalMatchResult,
    PromptTemplate,
)
from tests.common.migration_head import assert_migration_at_least
from tests.incremental import helpers as H

ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------- 期望值（写死字面量）

SEMANTIC_TEMPLATE_NAME = "增量分析·语义补全·防呆"
MATCH_TEMPLATE_NAME = "增量分析·匹配助手·防呆"

NEW_TABLE = "incremental_match_candidates"
RESULT_NEW_COLUMNS = ("hop_confidence", "hit_line_index")
DRAFT_NEW_COLUMN = "module_name_source"
UNIQUE_KEY = "incremental_match_results.uk_imatchresults_unique"

# 模板首行前缀（Mock 按 `startswith` 分流，一字不能改）
EXPECTED_PREFIX = "[MATCH_SEMANTIC]"


# ---------------------------------------------------------------- 迁移模块 / 子进程工具


def _load_migration(filename: str = "0041_match_evidence_and_remedy.py"):
    """按文件路径加载迁移模块（`migrations/versions` 不是包，不能直接 import）。"""
    path = ROOT / "migrations" / "versions" / filename
    spec = importlib.util.spec_from_file_location("m0041", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def migration_0041():
    """迁移 `0041` 的模块（取逐字副本常量做防漂移断言）。"""
    return _load_migration()


def _dsn() -> str:
    """当前测试库的 DSN（**必须是测试实际连的那个库**，不写死库名）。"""
    return get_engine().url.render_as_string(hide_password=False)


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    """子进程跑 alembic（铁律八：父进程跑会污染全局 logging）。"""
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(ROOT),
        env={**os.environ, "DB_DSN": _dsn()},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _template(db: Session, name: str) -> PromptTemplate:
    row = db.scalar(select(PromptTemplate).where(PromptTemplate.name == name))
    assert row is not None, f"模板 {name!r} 不存在"
    return row


# ---------------------------------------------------------------- AC-454 模板播种


def test_ac_454_migration_at_least_0041(db: Session) -> None:
    """迁移 `0041` **已应用**（「不低于」口径，后续期加迁移也不会红）。"""
    assert_migration_at_least(db, "0041")


def test_ac_454_template_seeded_version_1_and_verbatim_prompt(db: Session) -> None:
    """AC-454：`upgrade` 后模板 `version_no=1` 且正文与模块常量**逐字一致**。"""
    template = _template(db, SEMANTIC_TEMPLATE_NAME)

    assert template.task_type == "incremental", "D11：复用既有枚举，不改 CHECK"
    assert template.status == "active"
    assert template.version_no == 1
    assert template.system_prompt == MATCH_SEMANTIC_SYSTEM_PROMPT
    assert template.system_prompt.startswith(MATCH_SEMANTIC_PREFIX)
    assert template.system_prompt.startswith(EXPECTED_PREFIX)
    # user_prompt 是 NOT NULL —— 占位串非空（语义补全的 user prompt 由代码现拼）
    assert template.user_prompt.strip()


def test_ac_454_migration_constant_copy_matches_module_constant(migration_0041) -> None:
    """迁移文件里的逐字副本 == 模块常量（防漂移钉子：抄错一个字就红）。"""
    assert migration_0041.MATCH_SEMANTIC_SYSTEM_PROMPT == MATCH_SEMANTIC_SYSTEM_PROMPT


def test_ac_454_semantic_template_does_not_overwrite_match_template(db: Session) -> None:
    """语义补全模板是**新增行**——既有的匹配模板原样还在（name 前缀区分）。"""
    match_template = _template(db, MATCH_TEMPLATE_NAME)

    assert match_template.status == "active"
    assert match_template.system_prompt.startswith("[MATCH_SYSTEM]")
    assert match_template.system_prompt != MATCH_SEMANTIC_SYSTEM_PROMPT


def test_ac_454_context_text_comment_is_new_wording() -> None:
    """`context_text` 列注释已是 D2 新口径（**所有类别都写**）。"""
    with get_engine().connect() as connection:
        comment = connection.execute(
            text(
                "SELECT COLUMN_COMMENT FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA = DATABASE() "
                "AND TABLE_NAME = 'incremental_match_results' "
                "AND COLUMN_NAME = 'context_text'"
            )
        ).scalar()
    assert comment and "所有类别都写" in str(comment), f"注释未更新：{comment!r}"


# ---------------------------------------------------------------- AC-455 迁移往返（真跑）


def _seed_committed_business_rows() -> dict:
    """真提交三类业务行：**批次（分析记录） / 结果行 / 草稿行**。

    金额（证据侧）也带一点：结果行写 `context_text`、草稿行写 name——
    往返后要逐字还在（证明 `MODIFY COLUMN` / `ADD COLUMN` 没动到数据）。
    """
    with session_scope() as session:
        admin = H.make_user(session)
        project = H.make_project(session)
        H.add_member(session, project, admin, "project_admin")
        template = H.seed_template(session)
        revision = H.make_revision(session, project)
        document, version, chapter_rows = H.make_document_version(
            session, project, admin, chapters=[("1 概述", "会员中心总览")]
        )
        analysis = H.make_analysis(
            session,
            {
                "admin": admin,
                "project": project,
                "template": template,
                "revision": revision,
                "document": document,
                "version": version,
            },
        )
        result = IncrementalMatchResult(
            analysis_id=analysis.id,
            root_chapter_id=chapter_rows[0].id,
            entity_type="function",
            entity_name="账号密码登录",
            category="changed",
            impact_level="high",
            confidence=Decimal("0.90"),
            reasons=["正文有改动"],
            context_text='{"raw_context": "账号密码登录", "ai_status": "skipped"}',
        )
        session.add(result)
        session.flush()
        draft = BaselineNewDraft(
            project_id=project.id,
            analysis_id=analysis.id,
            entity_type="function",
            name="扫码登录",
            source="first_pass",
            created_by=admin.id,
        )
        session.add(draft)
        session.flush()
        return {
            "user_id": admin.id,
            "project_id": project.id,
            "revision_id": revision.id,
            "document_id": document.id,
            "version_id": version.id,
            "chapter_id": chapter_rows[0].id,
            "analysis_id": analysis.id,
            "result_id": result.id,
            "draft_id": draft.id,
        }


def _cleanup_committed_rows(ctx: dict) -> None:
    """清掉本用例真提交的行（按外键顺序删；会话结束也会兜底清一次）。"""
    with session_scope() as session:
        for table, column, key in (
            ("incremental_match_candidates", "analysis_id", "analysis_id"),
            ("incremental_match_results", "id", "result_id"),
            ("baseline_new_drafts", "id", "draft_id"),
            ("incremental_analyses", "id", "analysis_id"),
            ("document_chapters", "id", "chapter_id"),
            ("document_versions", "id", "version_id"),
            ("documents", "id", "document_id"),
            ("baseline_revisions", "id", "revision_id"),
            ("project_members", "project_id", "project_id"),
            ("projects", "id", "project_id"),
            ("users", "id", "user_id"),
        ):
            session.execute(
                text(f"DELETE FROM {table} WHERE {column} = :value"),
                {"value": ctx[key]},
            )


def _count(connection, table: str, id_value: int) -> int:
    return int(
        connection.execute(
            text(f"SELECT COUNT(*) FROM {table} WHERE id = :id"), {"id": id_value}
        ).scalar()
        or 0
    )


def test_ac_455_downgrade_drops_evidence_keeps_business_rows() -> None:
    """AC-455 + AC-454 的 downgrade 段：**真跑** `downgrade 0040` → 再 `upgrade head`。"""
    ctx = _seed_committed_business_rows()
    try:
        # ---- ① downgrade 0040 ----
        down = _alembic("downgrade", "0040")
        assert down.returncode == 0, f"downgrade 失败：\n{down.stdout}\n{down.stderr}"

        with get_engine().connect() as connection:
            inspector = inspect(connection)
            # 新表消失
            assert NEW_TABLE not in set(inspector.get_table_names())
            # 结果行两列 + 草稿列消失
            result_columns = {
                item["name"]
                for item in inspector.get_columns("incremental_match_results")
            }
            for column in RESULT_NEW_COLUMNS:
                assert column not in result_columns, f"downgrade 后 {column} 仍在"
            draft_columns = {
                item["name"] for item in inspector.get_columns("baseline_new_drafts")
            }
            assert DRAFT_NEW_COLUMN not in draft_columns, "downgrade 后 module_name_source 仍在"

            # **业务行一个不少**（批次 / 结果 / 草稿）
            assert _count(connection, "incremental_analyses", ctx["analysis_id"]) == 1
            assert _count(connection, "incremental_match_results", ctx["result_id"]) == 1
            assert _count(connection, "baseline_new_drafts", ctx["draft_id"]) == 1
            # 数据内容逐字还在（只丢证据结构，不丢数据）
            result_row = connection.execute(
                text(
                    "SELECT entity_name, context_text FROM incremental_match_results "
                    "WHERE id = :id"
                ),
                {"id": ctx["result_id"]},
            ).first()
            assert result_row is not None
            assert result_row[0] == "账号密码登录"
            assert (
                result_row[1]
                == '{"raw_context": "账号密码登录", "ai_status": "skipped"}'
            )
            draft_name = connection.execute(
                text("SELECT name FROM baseline_new_drafts WHERE id = :id"),
                {"id": ctx["draft_id"]},
            ).scalar()
            assert draft_name == "扫码登录"
            # **模板是停用、不是物理删**（实施口径，见文件头）
            template_status = connection.execute(
                text("SELECT status FROM prompt_templates WHERE name = :name"),
                {"name": SEMANTIC_TEMPLATE_NAME},
            ).scalar()
            assert template_status == "disabled", (
                f"downgrade 后模板应停用（status=disabled），实际：{template_status!r}"
            )
            print("[断言] downgrade 0040：三组结构消失、模板停用、三行业务行原样仍在")

        # ---- ② upgrade head 回来 ----
        up = _alembic("upgrade", "head")
        assert up.returncode == 0, f"upgrade 失败：\n{up.stdout}\n{up.stderr}"

        with get_engine().connect() as connection:
            inspector = inspect(connection)
            assert NEW_TABLE in set(inspector.get_table_names())
            result_columns = {
                item["name"]
                for item in inspector.get_columns("incremental_match_results")
            }
            for column in RESULT_NEW_COLUMNS:
                assert column in result_columns, f"upgrade 后 {column} 没回来"
            draft_columns = {
                item["name"] for item in inspector.get_columns("baseline_new_drafts")
            }
            assert DRAFT_NEW_COLUMN in draft_columns
            # 业务行仍在 + 新列对存量行为 NULL（可空，不回填）
            assert _count(connection, "incremental_analyses", ctx["analysis_id"]) == 1
            assert _count(connection, "incremental_match_results", ctx["result_id"]) == 1
            assert _count(connection, "baseline_new_drafts", ctx["draft_id"]) == 1
            new_values = connection.execute(
                text(
                    "SELECT hop_confidence, hit_line_index FROM incremental_match_results "
                    "WHERE id = :id"
                ),
                {"id": ctx["result_id"]},
            ).first()
            assert new_values is not None and new_values[0] is None and new_values[1] is None
            draft_source = connection.execute(
                text("SELECT module_name_source FROM baseline_new_drafts WHERE id = :id"),
                {"id": ctx["draft_id"]},
            ).scalar()
            assert draft_source is None, "存量草稿的新列应保持 NULL（不回填）"
            # 模板被 upsert 回 active / version 1 / 逐字正文
            template_row = connection.execute(
                text(
                    "SELECT status, version_no, system_prompt FROM prompt_templates "
                    "WHERE name = :name"
                ),
                {"name": SEMANTIC_TEMPLATE_NAME},
            ).first()
            assert template_row is not None
            assert template_row[0] == "active"
            assert int(template_row[1]) == 1
            assert str(template_row[2]) == MATCH_SEMANTIC_SYSTEM_PROMPT
            print("[断言] upgrade head：三组结构回来、存量行保留、模板回到 active/v1")
    finally:
        # **无论断言成不成都把库拉回 head**（中途失败不能让后续用例跑在 0040 上）
        _alembic("upgrade", "head")
        _cleanup_committed_rows(ctx)


# ---------------------------------------------------------------- AC-456 结构零漂移


@pytest.mark.parametrize(
    "args",
    [
        ("--table", NEW_TABLE),
        ("--column", "incremental_match_results.hop_confidence"),
        ("--column", "incremental_match_results.hit_line_index"),
        ("--column", "baseline_new_drafts.module_name_source"),
        ("--name", UNIQUE_KEY),
    ],
    ids=[
        "new_table",
        "hop_confidence",
        "hit_line_index",
        "module_name_source",
        "unique_key",
    ],
)
def test_ac_456_check_migration_reports_no_drift(args: tuple[str, str]) -> None:
    """AC-456：`check_migration.py` 对 0041 的每个目标都报**零漂移**。"""
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_migration.py"), *args],
        cwd=str(ROOT),
        env={**os.environ, "DB_DSN": _dsn()},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert completed.returncode == 0, (
        f"check_migration {args} 失败：\n{completed.stdout}\n{completed.stderr}"
    )
    assert "与 ORM 一致（无漂移）" in completed.stdout, (
        f"check_migration {args} 输出缺「零漂移」标记：\n{completed.stdout}"
    )


# ---------------------------------------------------------------- AC-439 候选清单落库（每轮一份）

# **存档格式冻结**：9 个字段，一个不多一个不少（plan §2.2.2）。
CANDIDATE_PAYLOAD_FIELDS = {
    "target_type",
    "target_id",
    "name",
    "description",
    "function_name",
    "module_name",
    "source_chapter",
    "is_entry",
    "is_ops_side",
}


def _create_analysis(client: TestClient, db: Session, chain: dict) -> int:
    """建一条新链路分析记录（走 T235 的端点）。"""
    headers = H.login(client, chain["admin"])
    response = client.post(
        H.BASE.format(project_id=chain["project"].id) + "/match-analyses",
        json={
            "baseline_revision_id": chain["revision"].id,
            "chapter_ids": [chapter.id for chapter in chain["chapters"]],
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["analysis_id"]


def _run_match(db: Session, chain: dict, analysis_id: int, *, queue=None):
    """跑一轮匹配（走 `execute_match_run`，与 T237 同款）。"""
    from app.incremental import service as inc_service
    from app.llm.mock import MockProvider

    analysis = inc_service.load_analysis(
        db, project_id=chain["project"].id, analysis_id=analysis_id
    )
    return inc_service.execute_match_run(
        db, analysis=analysis, provider=MockProvider(queue=queue)
    )


def _candidate_rows(db: Session, analysis_id: int) -> list[IncrementalMatchCandidate]:
    """本分析的候选清单存档行（`expire_all` 后重读，避免命中会话缓存）。"""
    db.expire_all()
    return list(
        db.scalars(
            select(IncrementalMatchCandidate).where(
                IncrementalMatchCandidate.analysis_id == analysis_id
            )
        )
    )


def _match_payload(function_id: int) -> str:
    """Mock 回一条「命中该基线功能」的结论。"""
    return json.dumps(
        {
            "match": "depend",
            "matched_target_type": "function",
            "matched_target_id": function_id,
            "impact_level": "low",
            "confidence": 0.9,
            "reasons": ["同一功能"],
        }
    )


def test_ac_439_candidate_snapshot_saved_once_per_run(
    client: TestClient, db: Session
) -> None:
    """AC-439：一轮匹配 → 清单表**恰好 1 行**，且内容与本轮候选一致。"""
    chain = H.build_chain(db, chapters=[("1 支付", "下单。")])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)

    _run_match(db, chain, analysis_id, queue=[_match_payload(function.id)])

    rows = _candidate_rows(db, analysis_id)
    assert len(rows) == 1, f"一轮一份：清单表应恰好 1 行，实际 {len(rows)} 行"
    row = rows[0]

    candidates = match_context.build_candidates(db, project_id=chain["project"].id)
    assert row.candidate_count == len(candidates), "candidate_count 必须等于本轮候选数"
    payload = json.loads(row.payload)
    assert len(payload) == row.candidate_count, "payload 数组长度必须等于 candidate_count"

    # **字段齐全**：每条恰好 9 个字段（存档格式冻结）
    for item in payload:
        assert set(item) == CANDIDATE_PAYLOAD_FIELDS, f"字段集漂移：{sorted(item)}"

    # **与 Prompt 同源**：存档里的每个值与 `MatchCandidate` 逐字一致
    by_id = {candidate.target_id: candidate for candidate in candidates}
    for item in payload:
        candidate = by_id[item["target_id"]]
        assert item["target_type"] == candidate.target_type
        assert item["name"] == candidate.name
        assert item["description"] == candidate.description
        assert item["function_name"] == candidate.function_name
        assert item["module_name"] == candidate.module_name
        assert item["source_chapter"] == candidate.source_chapter
        assert item["is_entry"] == candidate.is_entry
        assert item["is_ops_side"] == candidate.is_ops_side

    # **存储量**：不是「每行一份」的成千条副本
    assert len(row.payload.encode("utf-8")) <= 400 * max(row.candidate_count, 1)


def test_ac_439_snapshot_agrees_with_prompt_render(
    client: TestClient, db: Session
) -> None:
    """存档 = 模型这一轮**实际看到**的清单（与 `_render_candidate` 同一份数据）。"""
    chain = H.build_chain(db, chapters=[("1 支付", "下单。")])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)

    _run_match(db, chain, analysis_id, queue=[_match_payload(function.id)])

    rows = _candidate_rows(db, analysis_id)
    assert len(rows) == 1
    payload = json.loads(rows[0].payload)
    candidates = match_context.build_candidates(db, project_id=chain["project"].id)
    by_id = {candidate.target_id: candidate for candidate in candidates}

    assert payload, "本轮有基线功能 → 清单不应为空"
    for item in payload:
        line = match_prompt._render_candidate(by_id[item["target_id"]])
        assert item["name"] in line, f"存档名字不在 Prompt 行里：{line}"
        assert f"入口类：{'是' if item['is_entry'] else '否'}" in line
        assert f"运维侧词：{'是' if item['is_ops_side'] else '否'}" in line


def test_ac_439_rerun_replaces_snapshot(client: TestClient, db: Session) -> None:
    """**重跑同一分析**：清单表仍是 **1 行**（旧行被替换，不是追加、也不是 1062）。"""
    chain = H.build_chain(db, chapters=[("1 支付", "下单。")])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    payload = _match_payload(function.id)

    _run_match(db, chain, analysis_id, queue=[payload])
    first = _candidate_rows(db, analysis_id)
    assert len(first) == 1
    first_count = first[0].candidate_count

    # 追加一条基线功能 → 候选清单变长（重跑后存档必须跟着变）
    H.make_function(
        db,
        chain["project"],
        chain["admin"],
        module_name=f"追加模块-{uuid.uuid4().hex[:6]}",
        function_name="追加功能",
    )
    db.flush()

    _run_match(db, chain, analysis_id, queue=[payload])

    rows = _candidate_rows(db, analysis_id)
    assert len(rows) == 1, f"重跑后仍应恰好 1 行，实际 {len(rows)} 行"
    assert rows[0].candidate_count == first_count + 1, "重跑后存档必须是新一轮的清单"
    assert len(json.loads(rows[0].payload)) == rows[0].candidate_count


def test_ac_439_snapshot_saved_even_with_zero_candidates(
    client: TestClient, db: Session
) -> None:
    """**零候选也存一行**（`candidate_count=0`）——「这一轮看到的清单是空的」也要留痕。"""
    chain = H.build_chain(db, chapters=[("1 支付", "下单。")], with_function=False)
    analysis_id = _create_analysis(client, db, chain)

    _run_match(db, chain, analysis_id)

    rows = _candidate_rows(db, analysis_id)
    assert len(rows) == 1, "零候选也要留一行存档（每轮一份）"
    assert rows[0].candidate_count == 0
    assert json.loads(rows[0].payload) == []


# ---------------------------------------------------------------- T261 落库（context_text / hit_line_index / hop_confidence）

TEXT_PLAIN = "\n".join(
    [
        "第一行正文",
        "第二行正文",
        "账号密码登录",
        "第四行正文",
        "第五行正文",
    ]
)

TEXT_TABLE = "\n".join(
    [
        "接口名 | 方法 | 变更类型 | 说明",
        "|---|---|---|---|",
        "/file/recycle/list | POST | 新增 | 分页查询回收站",
    ]
)


def _result_rows(db: Session, analysis_id: int) -> list[IncrementalMatchResult]:
    """本分析的结果行（`expire_all` 后重读）。"""
    db.expire_all()
    return list(
        db.scalars(
            select(IncrementalMatchResult).where(
                IncrementalMatchResult.analysis_id == analysis_id
            )
        )
    )


def _run_with_text(
    client: TestClient, db: Session, *, text: str, match: str = "modify"
) -> tuple[dict, int, list[IncrementalMatchResult]]:
    """建一条分析并跑一轮匹配（`match` 决定类别：`modify` / `depend`）。"""
    chain = H.build_chain(db, chapters=[("1 支付", text)])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    payload = json.dumps(
        {
            "match": match,
            "matched_target_type": "function",
            "matched_target_id": function.id,
            "impact_level": "low",
            "confidence": 0.9,
            "reasons": ["同一功能"],
        }
    )
    _run_match(db, chain, analysis_id, queue=[payload])
    return chain, analysis_id, _result_rows(db, analysis_id)


def test_ac_440_changed_row_writes_context_text(client: TestClient, db: Session) -> None:
    """AC-440（D2 放宽）：`changed` 行的 `context_text` **非空**，AI 两段恒空。"""
    _chain, _analysis_id, rows = _run_with_text(client, db, text=TEXT_PLAIN)

    changed_rows = [row for row in rows if row.category == "changed"]
    assert changed_rows, "Mock 的 modify 结论应产出 changed 行"
    for row in changed_rows:
        payload = json.loads(row.context_text)
        assert payload["raw_context"], "changed 行的 raw_context 应非空"
        assert "账号密码登录" in payload["raw_context"]
        assert payload["ai_description"] == ""
        assert payload["ai_status"] == "skipped"
        assert payload["context_lines"]["start"] >= 1
        assert payload["context_lines"]["end"] >= payload["context_lines"]["start"]


def test_ac_441_affected_row_writes_context_text(
    client: TestClient, db: Session
) -> None:
    """AC-441：`affected` 行的 `context_text` **非空**（与 `changed` 同口径）。"""
    _chain, _analysis_id, rows = _run_with_text(client, db, text=TEXT_PLAIN, match="depend")

    affected_rows = [row for row in rows if row.category == "affected"]
    assert affected_rows, "Mock 的 depend 结论应产出 affected 行"
    for row in affected_rows:
        payload = json.loads(row.context_text)
        assert payload["raw_context"]
        assert payload["ai_description"] == ""
        assert payload["ai_status"] == "skipped"


def test_ac_440_hit_line_index_points_to_hit_line_in_block(
    client: TestClient, db: Session
) -> None:
    """AC-440 / P0-2：`hit_line_index` 指向 **`raw_context` 块内**的命中行。"""
    _chain, _analysis_id, rows = _run_with_text(client, db, text=TEXT_PLAIN)

    row = next(row for row in rows if row.entity_name == "账号密码登录")
    assert row.hit_line_index, "命中行号应非空（定位不到才是 0 → 落库为 NULL）"
    payload = json.loads(row.context_text)
    block_lines = payload["raw_context"].split("\n")
    assert 1 <= row.hit_line_index <= len(block_lines)
    assert block_lines[row.hit_line_index - 1].strip() == "账号密码登录"


def test_ac_440_hit_line_index_for_table_row(client: TestClient, db: Session) -> None:
    """**表格行**的命中行号（表头被挪到最前 → 偏移与普通行不同，P0-2 的关键）。

    块内构成：`【表头】…` / `|---|---|` / 命中行 → 命中行在**第 3 段**
    （表头占第 1 段；分隔行仍在窗口里——清洗不删行，R14）。
    """
    _chain, _analysis_id, rows = _run_with_text(client, db, text=TEXT_TABLE)

    row = next(
        row for row in rows if row.entity_name.startswith("/file/recycle/list")
    )
    payload = json.loads(row.context_text)
    block_lines = payload["raw_context"].split("\n")
    assert block_lines[0].startswith("【表头】"), "表格行的块首行是【表头】"
    assert row.hit_line_index == 3, "命中行在【表头】与分隔行之后（第 3 段）"
    assert "/file/recycle/list" in block_lines[row.hit_line_index - 1]


def test_ac_440_hit_line_index_is_not_context_lines_start(
    client: TestClient, db: Session
) -> None:
    """**两个坐标系不能混**：`hit_line_index` ≠ `context_lines.start`。"""
    _chain, _analysis_id, rows = _run_with_text(client, db, text=TEXT_PLAIN)

    row = next(row for row in rows if row.entity_name == "账号密码登录")
    payload = json.loads(row.context_text)
    assert payload["context_lines"]["start"] == 1, "原文窗口从第 1 行开始"
    assert row.hit_line_index == 3, "块内命中行是第 3 段（≠ 原文行号）"


def test_ac_440_hit_line_index_is_null_when_truncated(
    client: TestClient, db: Session
) -> None:
    """**命中行被 `CONTEXT_MAX_LENGTH` 截断掉 → `hit_line_index` 落 `NULL`**。

    定位不到就不能给前端一个假行号（前端会高亮错行）。
    """
    long_line = "填" * 2500
    _chain, _analysis_id, rows = _run_with_text(
        client, db, text=f"{long_line}\n账号密码登录"
    )

    row = next(row for row in rows if row.entity_name == "账号密码登录")
    assert row.hit_line_index is None, "定位不到时应落 NULL（不是 0、不是假行号）"
    payload = json.loads(row.context_text)
    assert len(payload["raw_context"]) < 2500, "上下文确实被截断了"


def test_ac_443_no_diffusion_means_null_hop_confidence(
    client: TestClient, db: Session
) -> None:
    """AC-443：没有扩散 → `graph_path` 与 `hop_confidence` **都是 `None`**。

    **不是空数组**——空数组会被前端当成「有扩散但 0 跳」。
    """
    _chain, _analysis_id, rows = _run_with_text(client, db, text=TEXT_PLAIN)

    for row in rows:
        assert row.graph_path is None
        assert row.hop_confidence is None


def test_ac_442_hop_confidence_aligns_with_graph_path(
    client: TestClient, db: Session
) -> None:
    """AC-442：逐跳数组与 `graph_path` **逐位对应**（落库侧）。

    本用例**不依赖真实图快照**——直接改写 `scope.hops_for` 的返回，
    验证「落库时逐位对齐」这条契约（引擎侧口径见 `test_graph_walk.py`）。
    """
    from app.incremental import service as inc_service

    chain = H.build_chain(
        db, chapters=[("1 支付", TEXT_PLAIN), ("2 空章", "")]
    )
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)

    root_chapter_id = int(chain["chapters"][0].id)
    hit_chapter_id = int(chain["chapters"][1].id)
    hops = (
        {
            "chapter_id": root_chapter_id,
            "confidence": Decimal("1.0"),
            "direction": "downstream",
        },
        {
            "chapter_id": hit_chapter_id,
            "confidence": Decimal("0.85"),
            "direction": "downstream",
        },
    )
    original = inc_service.match_scope.expand_scope

    def _fake_expand_scope(session, **kwargs):
        scope = original(session, **kwargs)
        object.__setattr__(
            scope,
            "downstream_paths",
            {hit_chapter_id: (root_chapter_id, hit_chapter_id)},
        )
        object.__setattr__(scope, "downstream_hops", {hit_chapter_id: hops})
        return scope

    inc_service.match_scope.expand_scope = _fake_expand_scope
    try:
        _run_match(
            db,
            chain,
            analysis_id,
            queue=[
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
            ],
        )
    finally:
        inc_service.match_scope.expand_scope = original

    rows = _result_rows(db, analysis_id)
    row = next(item for item in rows if item.hop_confidence is not None)
    # 19 期 T320（17-1 / 17-7）：扩散命中章的结果行落点 = 命中章，链含根 → 命中章
    assert row.root_chapter_id == hit_chapter_id
    assert row.graph_path == [root_chapter_id, hit_chapter_id]
    assert len(row.hop_confidence) == len(row.graph_path)
    assert [item["chapter_id"] for item in row.hop_confidence] == row.graph_path
    assert row.hop_confidence[0]["confidence"] == 1.0
    assert row.hop_confidence[1]["confidence"] == 0.85
    assert {item["direction"] for item in row.hop_confidence} == {"downstream"}
    # 直接命中根章的行仍在（落归属章、无传导链）
    root_row = next(item for item in rows if item.root_chapter_id == root_chapter_id)
    assert root_row.graph_path is None
    assert root_row.hop_confidence is None


# ---------------------------------------------------------------- T262 详情端点 5 个字段

def _detail_url(chain: dict, analysis_id: int, result_id: int) -> str:
    return (
        f"{H.BASE.format(project_id=chain['project'].id)}"
        f"/analyses/{analysis_id}/match-results/{result_id}"
    )


def _detail(
    client: TestClient, db: Session, chain: dict, analysis_id: int, result_id: int
) -> dict:
    """拉一条结果行的详情（**真实端点**）。"""
    headers = H.login(client, chain["admin"])
    response = client.get(_detail_url(chain, analysis_id, result_id), headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_ac_440_detail_endpoint_returns_five_new_fields(
    client: TestClient, db: Session
) -> None:
    """AC-440 / T262：详情响应含 **5 个新字段**（P0-1：`context_lines` 必须返回）。"""
    chain = H.build_chain(db, chapters=[("1 支付", TEXT_PLAIN)])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    _run_match(
        db,
        chain,
        analysis_id,
        queue=[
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
        ],
    )
    rows = _result_rows(db, analysis_id)
    payload = _detail(client, db, chain, analysis_id, rows[0].id)

    for field in (
        "candidate_snapshot",
        "hit_line_index",
        "hop_confidence",
        "path_confidence_threshold",
        "context_lines",
    ):
        assert field in payload, f"详情响应缺字段 {field}"
    # **P0-1**：`context_lines` **非空且有 start / end**
    assert payload["context_lines"] is not None
    assert payload["context_lines"]["start"] >= 1
    assert payload["context_lines"]["end"] >= payload["context_lines"]["start"]
    # 命中行号与块内行号一致
    assert payload["hit_line_index"] == rows[0].hit_line_index
    # 无扩散 → `hop_confidence` 是 `None`（不是 `[]`）
    assert payload["hop_confidence"] is None
    assert payload["path_confidence_threshold"] is None


def test_ac_439_detail_candidate_snapshot_is_same_for_rows(
    client: TestClient, db: Session
) -> None:
    """R16：同分析的**两条**结果行的 `candidate_snapshot` **逐字节相同**。"""
    chain = H.build_chain(
        db, chapters=[("1 支付", "账号密码登录。\n支付回调处理。")]
    )
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    _run_match(
        db,
        chain,
        analysis_id,
        queue=[
            json.dumps(
                {
                    "match": "modify",
                    "matched_target_type": "function",
                    "matched_target_id": function.id,
                    "impact_level": "low",
                    "confidence": 0.9,
                    "reasons": ["同一功能"],
                }
            ),
            json.dumps(
                {
                    "match": "modify",
                    "matched_target_type": "function",
                    "matched_target_id": function.id,
                    "impact_level": "low",
                    "confidence": 0.9,
                    "reasons": ["同一功能"],
                }
            ),
        ],
    )
    rows = _result_rows(db, analysis_id)
    assert len(rows) >= 2, "本用例需要至少两条结果行"

    first = _detail(client, db, chain, analysis_id, rows[0].id)
    second = _detail(client, db, chain, analysis_id, rows[1].id)

    assert first["candidate_snapshot"], "本轮有基线功能 → 清单不应为空"
    assert first["candidate_snapshot"] == second["candidate_snapshot"]
    # 清单里每条恰好 9 个字段（存档格式冻结）
    for item in first["candidate_snapshot"]:
        assert set(item) == {
            "target_type",
            "target_id",
            "name",
            "description",
            "function_name",
            "module_name",
            "source_chapter",
            "is_entry",
            "is_ops_side",
        }


def test_ac_444_detail_tolerates_broken_envelope(
    client: TestClient, db: Session
) -> None:
    """AC-444 / 读侧容错：坏信封 → `context_lines` 给 `None`，**绝不 500**。"""
    chain = H.build_chain(db, chapters=[("1 支付", TEXT_PLAIN)])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    _run_match(
        db,
        chain,
        analysis_id,
        queue=[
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
        ],
    )
    rows = _result_rows(db, analysis_id)
    row = next(item for item in rows if item.context_text)
    row.context_text = "{这不是合法 JSON"
    db.flush()

    payload = _detail(client, db, chain, analysis_id, row.id)

    assert payload["context_lines"] is None, "坏信封 → context_lines 给 None"
    assert payload["raw_context"] == "{这不是合法 JSON"


def test_ac_444_detail_tolerates_missing_context_text(
    client: TestClient, db: Session
) -> None:
    """AC-444：存量行 `context_text IS NULL` → `context_lines` 为 `None`，**不报错**。"""
    chain = H.build_chain(db, chapters=[("1 支付", TEXT_PLAIN)])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    _run_match(
        db,
        chain,
        analysis_id,
        queue=[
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
        ],
    )
    rows = _result_rows(db, analysis_id)
    row = rows[0]
    row.context_text = None
    db.flush()

    payload = _detail(client, db, chain, analysis_id, row.id)

    assert payload["context_lines"] is None
    assert payload["raw_context"] == ""
    assert payload["ai_status"] == "skipped"


def test_ac_443_detail_returns_null_hop_confidence_without_diffusion(
    client: TestClient, db: Session
) -> None:
    """AC-443：详情里 `hop_confidence` 为 **`None`**（前端据此显示「没有经过图扩散」）。"""
    chain = H.build_chain(db, chapters=[("1 支付", TEXT_PLAIN)])
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    _run_match(
        db,
        chain,
        analysis_id,
        queue=[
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
        ],
    )
    rows = _result_rows(db, analysis_id)

    payload = _detail(client, db, chain, analysis_id, rows[0].id)

    assert payload["hop_confidence"] is None
    assert payload["path_confidence_threshold"] is None


def test_ac_443_detail_threshold_follows_direction(
    client: TestClient, db: Session
) -> None:
    """D3b：`path_confidence_threshold` 按**方向**取闸② 实际值（上游 = `0.50`）。

    下游默认阈值是 `None`（不标红），上游固定 `0.50`——
    **不是**行级的 `0.70`（那是另一个数，管另一件事）。
    """
    from app.incremental import service as inc_service

    chain = H.build_chain(
        db, chapters=[("1 支付", TEXT_PLAIN), ("2 引用方", "")]
    )
    function = chain["structure"]["function"]
    analysis_id = _create_analysis(client, db, chain)
    root_chapter_id = int(chain["chapters"][0].id)
    upstream_chapter_id = int(chain["chapters"][1].id)
    original = inc_service.match_scope.expand_scope

    def _fake_expand_scope(session, **kwargs):
        scope = original(session, **kwargs)
        # 19 期 T320（17-1 / 17-7）：上游命中章的链是「引用方 → 根」，落点 = 引用方章
        object.__setattr__(
            scope,
            "upstream_paths",
            {upstream_chapter_id: (upstream_chapter_id, root_chapter_id)},
        )
        object.__setattr__(
            scope,
            "upstream_hops",
            {
                upstream_chapter_id: (
                    {
                        "chapter_id": upstream_chapter_id,
                        "confidence": Decimal("0.80"),
                        "direction": "upstream",
                    },
                    {
                        "chapter_id": root_chapter_id,
                        "confidence": Decimal("1.0"),
                        "direction": "upstream",
                    },
                )
            },
        )
        return scope

    inc_service.match_scope.expand_scope = _fake_expand_scope
    try:
        _run_match(
            db,
            chain,
            analysis_id,
            queue=[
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
            ],
        )
    finally:
        inc_service.match_scope.expand_scope = original

    rows = _result_rows(db, analysis_id)
    row = next(item for item in rows if item.hop_confidence is not None)
    payload = _detail(client, db, chain, analysis_id, row.id)

    assert payload["hop_confidence"] is not None
    assert payload["path_confidence_threshold"] == 0.5, "上游闸② 固定 0.50"
    assert payload["path_confidence_threshold"] != 0.7, "不是行级阈值 0.70"
