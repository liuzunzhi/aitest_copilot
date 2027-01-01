"""长耗时任务的进度快照（12.9 期 · T170）。

覆盖两块：
1. `app/common/progress.py` 的存储行为（进程内存 + 锁 + TTL + 上界）；
2. `run_document_derive()` 的接线（进度随章节推进、终态正确、
   **不碰业务表、不动事务边界**）。

**进度是进程内存**——用例之间会串，所以本文件有一个
autouse 夹具在每个用例前后把存储清空。
"""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.baselines import service as baseline_service
from app.common import progress as progress_store
from app.llm.mock import MockProvider
from app.llm.provider import get_provider
from app.main import app as fastapi_app
from app.models.baseline_derive import BaselineDerive
from tests.incremental.helpers import make_document_version


@pytest.fixture(autouse=True)
def _clear_progress_store():
    """进度存进程内存——每个用例前后清空，避免用例之间串状态。"""
    progress_store.clear_all()
    yield
    progress_store.clear_all()


@pytest.fixture
def provider() -> MockProvider:
    mock = MockProvider()
    fastapi_app.dependency_overrides[get_provider] = lambda: mock
    return mock


# ------------------------------------------------------------ 存储行为


def test_start_creates_running_snapshot():
    """`start()` 写初始快照——轮询第一次就能拿到东西，不返回 404。"""
    snapshot = progress_store.start(
        "task-1", task_type="baseline_derive", project_id=7, total=12
    )

    assert snapshot.task_id == "task-1"
    assert snapshot.status == progress_store.STATUS_RUNNING
    assert snapshot.total == 12
    assert snapshot.completed == 0
    assert snapshot.logs == ()
    assert snapshot.current_chapter_title is None
    assert snapshot.started_at is not None
    assert snapshot.is_terminal is False


def test_update_appends_line_and_advances_completed():
    """每章一行，`completed` 跟着章节序号走。"""
    progress_store.start("task-1", task_type="baseline_derive", project_id=7, total=12)

    snapshot = progress_store.update(
        "task-1",
        project_id=7,
        line=progress_store.ProgressLogLine(
            index=3,
            total=12,
            title="4.2 登录失败次数限制",
            level=2,
            new_modules=1,
            new_functions=2,
            new_points=0,
        ),
    )

    assert snapshot is not None
    assert snapshot.completed == 3
    assert snapshot.current_chapter_title == "4.2 登录失败次数限制"
    assert len(snapshot.logs) == 1
    assert snapshot.logs[0].index == 3
    assert snapshot.logs[0].new_modules == 1
    assert snapshot.logs[0].new_functions == 2


def test_update_unknown_task_returns_none():
    """任务不存在 → 返回 `None`（调用方据此判断「不是我的任务」）。"""
    assert (
        progress_store.update(
            "missing",
            project_id=7,
            line=progress_store.ProgressLogLine(
                index=1,
                total=1,
                title="x",
                level=1,
                new_modules=0,
                new_functions=0,
                new_points=0,
            ),
        )
        is None
    )


def test_update_other_project_returns_none():
    """**项目隔离**：别人的 task_id 写不进来。"""
    progress_store.start("task-1", task_type="baseline_derive", project_id=7, total=1)

    result = progress_store.update(
        "task-1",
        project_id=999,
        line=progress_store.ProgressLogLine(
            index=1,
            total=1,
            title="x",
            level=1,
            new_modules=0,
            new_functions=0,
            new_points=0,
        ),
    )

    assert result is None
    # 原快照没被改动
    assert progress_store.get("task-1", project_id=7).completed == 0


def test_get_other_project_returns_none():
    """读也隔离：跨项目读不到（避免泄露任务存在性）。"""
    progress_store.start("task-1", task_type="baseline_derive", project_id=7, total=1)

    assert progress_store.get("task-1", project_id=7) is not None
    assert progress_store.get("task-1", project_id=999) is None
    assert progress_store.get("missing", project_id=7) is None


def test_finish_sets_terminal_state():
    """终态带上错误码与错误信息——前端要能看到「为什么失败」。"""
    progress_store.start("task-1", task_type="baseline_derive", project_id=7, total=3)

    snapshot = progress_store.finish(
        "task-1",
        project_id=7,
        status=progress_store.STATUS_FAILED,
        error_code="LLM_OUTPUT_INVALID",
        error_message="模型返回不是合法的推导结果",
    )

    assert snapshot.status == progress_store.STATUS_FAILED
    assert snapshot.is_terminal is True
    assert snapshot.error_code == "LLM_OUTPUT_INVALID"
    assert snapshot.error_message == "模型返回不是合法的推导结果"
    assert snapshot.finished_at is not None


def test_finish_rejects_non_terminal_status():
    """`finish()` 只接受终态——`running` 不是终态。"""
    progress_store.start("task-1", task_type="baseline_derive", project_id=7, total=1)

    with pytest.raises(ValueError):
        progress_store.finish(
            "task-1",
            project_id=7,
            status=progress_store.STATUS_RUNNING,
        )


def test_log_lines_are_capped():
    """日志条数有上界——极端文档（上千章）不能把内存打满。"""
    progress_store.start("task-1", task_type="baseline_derive", project_id=7, total=9999)

    for index in range(1, progress_store.MAX_LOG_LINES + 20):
        progress_store.update(
            "task-1",
            project_id=7,
            line=progress_store.ProgressLogLine(
                index=index,
                total=9999,
                title=f"第 {index} 章",
                level=1,
                new_modules=0,
                new_functions=0,
                new_points=0,
            ),
        )

    snapshot = progress_store.get("task-1", project_id=7)
    assert len(snapshot.logs) == progress_store.MAX_LOG_LINES
    # 只保留最近的
    assert snapshot.logs[-1].index == progress_store.MAX_LOG_LINES + 19


def test_purge_expired_removes_old_terminal_snapshots():
    """过期终态快照自动清理；运行中的**不**清。"""
    old = progress_store.start(
        "old", task_type="baseline_derive", project_id=7, total=1
    )
    progress_store.finish(
        "old", project_id=7, status=progress_store.STATUS_SUCCEEDED
    )
    progress_store.start("live", task_type="baseline_derive", project_id=7, total=1)

    future = old.updated_at + timedelta(
        seconds=progress_store.TERMINAL_TTL_SECONDS + 60
    )
    removed = progress_store.purge_expired(now=future)

    assert removed == 1
    assert progress_store.get("old", project_id=7) is None
    # 运行中的任务不受影响
    assert progress_store.get("live", project_id=7) is not None


# ------------------------------------------------- 服务层接线


def _run_derive(db, project, admin, provider, *, progress_task_id=None, chapters=None):
    """直接调服务层（不走 HTTP——`progress_task_id` 的 HTTP 契约是 T171 的事）。"""
    from app.models.incremental import PromptTemplate

    template = db.scalar(
        select(PromptTemplate).where(PromptTemplate.task_type == "document_parse")
    )
    assert template is not None
    document, version, _ = make_document_version(
        db, project, admin, chapters=chapters or [("登录", "账号密码登录")]
    )
    return baseline_service.run_document_derive(
        db,
        project_id=project.id,
        actor=admin,
        document_id=document.id,
        document_version_id=version.id,
        template_id=template.id,
        provider=provider,
        progress_task_id=progress_task_id,
    )


def test_ac_274_service_writes_progress_per_chapter(db, project, admin, provider):
    """服务层接上回调后，进度随章节推进。"""
    import json

    provider.queue = [
        json.dumps(
            {
                "modules": [
                    {
                        "name": "用户登录",
                        "description": "d",
                        "functions": [
                            {"name": "账号登录", "description": "d", "feature_points": []}
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {
                "modules": [
                    {
                        "name": "支付",
                        "description": "d",
                        "functions": [
                            {"name": "下单", "description": "d", "feature_points": []}
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
    ]

    _run_derive(
        db,
        project,
        admin,
        provider,
        progress_task_id="task-1",
        chapters=[("1.1 引言", "背景介绍"), ("2.1 登录", "账号密码登录")],
    )

    snapshot = progress_store.get("task-1", project_id=project.id)
    assert snapshot is not None
    assert snapshot.status == progress_store.STATUS_SUCCEEDED
    assert snapshot.total == 2
    assert snapshot.completed == 2
    assert len(snapshot.logs) == 2
    assert [line.title for line in snapshot.logs] == ["1.1 引言", "2.1 登录"]
    assert snapshot.logs[0].new_modules == 1
    assert snapshot.logs[1].new_modules == 1


def test_ac_274_service_marks_failed_progress(db, project, admin, provider):
    """推导失败 → 进度终态是 `failed`，错误码与业务记录一致。"""
    # 18 期 T299a：坏 JSON 重试 1 次；连续两次坏才整次失败（全无产出）。
    provider.queue = ["这不是 JSON", "仍不是 JSON"]

    with pytest.raises(Exception):
        _run_derive(db, project, admin, provider, progress_task_id="task-2")

    snapshot = progress_store.get("task-2", project_id=project.id)
    assert snapshot is not None
    assert snapshot.status == progress_store.STATUS_FAILED
    assert snapshot.error_code == "LLM_OUTPUT_INVALID"

    # 业务记录也是同一个错误码
    derive = db.scalar(select(BaselineDerive).order_by(BaselineDerive.id.desc()))
    assert derive.status == "failed"
    assert derive.error_code == snapshot.error_code


def test_no_progress_task_id_means_no_snapshot(db, project, admin, provider):
    """不传 `progress_task_id` → **不写进度**（旧调用方零行为变化）。"""
    import json

    provider.queue = [json.dumps({"modules": []}, ensure_ascii=False)]

    _run_derive(db, project, admin, provider)

    # 不传 task_id → 一个快照都没有
    assert progress_store.get("task-1", project_id=project.id) is None
    assert progress_store.get("task-2", project_id=project.id) is None


def test_progress_does_not_touch_business_table(db, project, admin, provider):
    """**进度不进业务表**——`stats` 里不能多出进度字段。"""
    import json

    provider.queue = [
        json.dumps(
            {
                "modules": [
                    {
                        "name": "用户登录",
                        "description": "d",
                        "functions": [
                            {"name": "账号登录", "description": "d", "feature_points": []}
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        )
    ]

    _run_derive(db, project, admin, provider, progress_task_id="task-3")

    derive = db.scalar(select(BaselineDerive).order_by(BaselineDerive.id.desc()))
    assert derive.status == "succeeded"
    # 业务统计只有这些键，没有进度相关的
    assert set(derive.stats) == {
        "chapter_count",
        "processed_count",
        "candidate_count",
        "module_count",
        "function_count",
        "feature_point_count",
        "skipped_chapters",
        # 18 期 T299a / AC-512：部分失败统计字段
        "failed_chapters",
        "partial_failure",
        # 19 期 T317 / AC-531：跨章上下文是否被 25% 预算截断（可选字段，非进度字段）
        "context_truncated",
        # 19 期 T318 / AC-533：阶段 2 全局归并是否降级 + 原因（可选字段，非进度字段）
        "merge_skipped",
        "merge_skip_reason",
    }
