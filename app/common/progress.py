"""长耗时 AI 任务的进度快照（12.9 期）。

**为什么单独一个模块**：进度是「过程性、只读、事后即弃」的信息——
推导成功时它没有价值（前端直接拿最终结果），推导失败时它只用来
告诉用户「卡在哪一章」。

**它绝不进业务表、绝不进业务事务**：
`flush()` 不是 `commit()`，整次推导从头到尾一个事务，
所以「给 `baseline_derives` 加一列 `progress`，每章 update 一次」这条
看似直观的路线，在 REPEATABLE-READ 下轮询接口**根本读不到**；
要读到就必须逐章提交，而那会破坏「推导失败整批回滚」的既有语义。

**因此进度有独立的生命周期**：独立的存储、独立的写入路径，
与业务事务彻底解耦。本模块**不接收 `Session`**——
这是「解耦」的结构性保证，不是靠自觉。

**已知代价**（如实记录，不是 bug）：
- **进程重启丢失**：后端重启 → 快照清空 → 轮询拿到「任务不存在」。
- **多 worker 失效**：`--workers > 1` 时推导在 worker A、轮询可能落到
  worker B，B 的内存里没有这个任务。本项目当前是**单进程 uvicorn**
  （`scripts/run_e2e.py` / `start_dev.bat` 都没有 `--workers`），够用；
  真要多 worker，把这里的存储实现换成 Redis 即可，**调用方不用动**。
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

# 进度行条数上界：极端文档（上千章）不能把内存打满。
MAX_LOG_LINES = 500

# 终态快照保留时长（秒）。过了就自动清掉，避免历史快照无限堆积。
TERMINAL_TTL_SECONDS = 1800

STATUS_RUNNING = "running"
STATUS_SUCCEEDED = "succeeded"
STATUS_FAILED = "failed"

TERMINAL_STATUSES = frozenset({STATUS_SUCCEEDED, STATUS_FAILED})


def _now() -> datetime:
    """当前 UTC 时间（带时区）。

    进度快照**不落库**，时间只用于前端展示与 TTL 判断，
    所以这里保留 tzinfo——不像业务表那样要转 naive。
    """
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class ProgressLogLine:
    """一章的进度行。"""

    index: int
    total: int
    title: str
    level: int
    new_modules: int
    new_functions: int
    new_points: int
    skipped_reason: str | None = None


@dataclass(frozen=True)
class ProgressSnapshot:
    """一次长耗时任务的进度快照。**不可变**——更新即整体替换。

    不可变的好处：读操作**完全不需要加锁**（拿到的一定是完整快照），
    只有写路径（读-改-写）才需要锁。
    """

    task_id: str
    task_type: str
    project_id: int
    status: str
    total: int
    completed: int
    current_chapter_title: str | None
    logs: tuple[ProgressLogLine, ...] = ()
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES


# 进程内存储。**只在内存里**——进程重启即丢（见模块 docstring 的代价说明）。
_snapshots: dict[str, ProgressSnapshot] = {}

# 保护「读-改-写」。单个 dict 操作本身是原子的，
# 但「取出旧快照 → 构造新快照 → 写回」不是，必须加锁。
_lock = threading.Lock()


def start(
    task_id: str,
    *,
    task_type: str,
    project_id: int,
    total: int,
) -> ProgressSnapshot:
    """开始一个任务。**先写初始快照**，这样轮询第一次就能拿到东西。"""
    now = _now()
    snapshot = ProgressSnapshot(
        task_id=task_id,
        task_type=task_type,
        project_id=project_id,
        status=STATUS_RUNNING,
        total=total,
        completed=0,
        current_chapter_title=None,
        logs=(),
        started_at=now,
        updated_at=now,
    )
    with _lock:
        _snapshots[task_id] = snapshot
    return snapshot


def update(
    task_id: str,
    *,
    project_id: int,
    line: ProgressLogLine,
) -> ProgressSnapshot | None:
    """追加一章的进度行。

    任务不存在 → 返回 `None`（调用方据此判断「这任务不是我的」或「已过期」）。
    """
    with _lock:
        current = _snapshots.get(task_id)
        if current is None or current.project_id != project_id:
            return None

        logs = current.logs + (line,)
        if len(logs) > MAX_LOG_LINES:
            # 只保留最近 MAX_LOG_LINES 条——前端看的是「最近在做什么」。
            logs = logs[-MAX_LOG_LINES:]

        snapshot = replace(
            current,
            completed=line.index,
            current_chapter_title=line.title or current.current_chapter_title,
            logs=logs,
            updated_at=_now(),
        )
        _snapshots[task_id] = snapshot
        return snapshot


def finish(
    task_id: str,
    *,
    project_id: int,
    status: str,
    error_code: str | None = None,
    error_message: str | None = None,
) -> ProgressSnapshot | None:
    """写终态。`status` 必须是 `succeeded` / `failed`。"""
    if status not in TERMINAL_STATUSES:
        raise ValueError(f"终态只能是 {sorted(TERMINAL_STATUSES)}，收到 {status!r}")

    with _lock:
        current = _snapshots.get(task_id)
        if current is None or current.project_id != project_id:
            return None

        now = _now()
        snapshot = replace(
            current,
            status=status,
            error_code=error_code,
            error_message=error_message,
            finished_at=now,
            updated_at=now,
        )
        _snapshots[task_id] = snapshot
        return snapshot


def get(task_id: str, *, project_id: int) -> ProgressSnapshot | None:
    """读快照。**项目不匹配也返回 `None`**——避免泄露别的项目的任务存在性。"""
    with _lock:
        snapshot = _snapshots.get(task_id)
        if snapshot is None or snapshot.project_id != project_id:
            return None
        return snapshot


def clear(task_id: str) -> None:
    """删掉一个快照（测试与手动清理用）。"""
    with _lock:
        _snapshots.pop(task_id, None)


def clear_all() -> None:
    """清空全部快照（测试隔离用）。"""
    with _lock:
        _snapshots.clear()


def purge_expired(now: datetime | None = None) -> int:
    """清掉过期的终态快照，返回清理条数。

    终态快照超过 `TERMINAL_TTL_SECONDS` 就没有意义了——前端早就拿到最终结果。
    """
    moment = now or _now()
    with _lock:
        expired = [
            task_id
            for task_id, snapshot in _snapshots.items()
            if snapshot.is_terminal
            and snapshot.updated_at is not None
            and (moment - snapshot.updated_at).total_seconds() > TERMINAL_TTL_SECONDS
        ]
        for task_id in expired:
            _snapshots.pop(task_id, None)
    return len(expired)


__all__ = [
    "MAX_LOG_LINES",
    "STATUS_FAILED",
    "STATUS_RUNNING",
    "STATUS_SUCCEEDED",
    "TERMINAL_STATUSES",
    "TERMINAL_TTL_SECONDS",
    "ProgressLogLine",
    "ProgressSnapshot",
    "clear",
    "clear_all",
    "finish",
    "get",
    "purge_expired",
    "start",
    "update",
]
