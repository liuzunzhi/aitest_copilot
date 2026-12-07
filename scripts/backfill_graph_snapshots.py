"""存量基线的图快照回填（14 期 T217）。

**为什么需要回填**

14 期给 `baseline_snapshots` 加了 `graph_snapshot_id`，但**存量基线快照**
（0036 之前创建的）这个列是 NULL——它们的图快照从来不存在。

不回填的后果：那些基线对应的增量分析**永远走不了快照路径**
（要么读不到快照降级成 legacy，要么直接报错）。回填让存量数据也能享受
「历史可追溯」。

**为什么幂等**

回填脚本会被反复跑（补数据、修 bug 后重跑）。它靠 `create_or_reuse`
的**同 hash 复用**实现幂等：第二次跑时 hash 相同 → 复用已有快照 →
不新增行 → `graph_snapshot_id` 指向同一条。

**回填的是哪个版本的图**

`baseline_snapshots.version_id` 指向的那个文档版本的**当前**活跃边。

⚠️ **这里有一个诚实的局限**：存量基线快照是「当时」建的，
但我们无法知道**当时**的图长什么样（边可能已被编辑 / 作废）。
所以回填只能拿到**现在的图**。

这是**有意的取舍**：宁可让存量快照反映「当前图」，
也不要凭空编造一个假的「历史图」——后者会让历史分析得出错误结论，
而且用户看不出它是假的。存量分析的降级行为由 T221 负责
（`snapshot_missing` / `legacy` 提示）。

**用法**

```powershell
# 默认：处理开发库（.env 的 DB_DSN）
.\\.venv\\Scripts\\python.exe scripts\\backfill_graph_snapshots.py

# 指定库（DSN 从环境变量读，与 alembic 一致）
$env:DB_DSN="mysql+pymysql://aitest:aitestpass123@127.0.0.1:3306/aitest_copilot_clean?charset=utf8mb4"
.\\.venv\\Scripts\\python.exe scripts\\backfill_graph_snapshots.py

# 只看不写（预演）
.\\.venv\\Scripts\\python.exe scripts\\backfill_graph_snapshots.py --dry-run
```

退出码：0 = 全部成功；1 = 有失败。
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.common.db import session_scope  # noqa: E402
from app.common.graph_snapshot import (  # noqa: E402
    content_hash,
    create_or_reuse,
    load_active_edges,
)
from app.models.chapter_graph import ChapterGraphSnapshot  # noqa: E402
from app.models.document import BaselineSnapshot  # noqa: E402


def backfill_snapshots(
    session, *, dry_run: bool = False
) -> tuple[int, int, int]:
    """回填全部缺 `graph_snapshot_id` 的基线快照（**核心逻辑**）。

    返回 `(处理数, 新建快照数, 复用快照数)`。

    **只处理 `graph_snapshot_id IS NULL` 的行**——已有绑定的跳过，
    这样脚本可以反复跑（幂等），也不会覆盖已有的绑定。

    **幂等的第二层保证**：`create_or_reuse` 按 `(version_id, content_hash)`
    查已有快照。同一版本跑第二次时 hash 相同 → 复用 → 不新增行。

    **事务由调用方控制**——这里只 flush 不 commit（与
    `app/common/audit.py` 同一约定）。测试可以直接传自己的 session。
    """
    created = 0
    reused = 0
    processed = 0

    rows = session.scalars(
        select(BaselineSnapshot)
        .where(BaselineSnapshot.graph_snapshot_id.is_(None))
        .order_by(BaselineSnapshot.id)
    ).all()

    for baseline in rows:
        processed += 1
        edges = load_active_edges(session, version_id=baseline.version_id)
        digest = content_hash(edges)
        # 先看有没有同 hash 的快照——用来区分「新建」与「复用」
        existing = session.scalar(
            select(ChapterGraphSnapshot).where(
                ChapterGraphSnapshot.version_id == baseline.version_id,
                ChapterGraphSnapshot.content_hash == digest,
            )
        )
        if dry_run:
            # **预演模式绝不写库**——不能调 `create_or_reuse`
            # （它会真的 INSERT 快照行，事务提交后就留下了数据）。
            print(
                f"[ .. ] 基线 #{baseline.id}（版本 {baseline.version_id}）"
                f"→ 图快照 hash {digest[:12]}…（{len(edges)} 条边，"
                f"{'复用已有' if existing is not None else '将新建'}）"
            )
            if existing is None:
                created += 1
            else:
                reused += 1
            continue

        snapshot = create_or_reuse(
            session,
            project_id=baseline.project_id,
            version_id=baseline.version_id,
            created_by=baseline.created_by,
            edges=edges,
        )
        if existing is None:
            created += 1
        else:
            reused += 1
        baseline.graph_snapshot_id = snapshot.id

    session.flush()
    return processed, created, reused


def backfill(*, dry_run: bool = False) -> tuple[int, int, int]:
    """开自己的会话跑回填（脚本入口用）。"""
    with session_scope() as session:
        return backfill_snapshots(session, dry_run=dry_run)


def main() -> int:
    parser = argparse.ArgumentParser(description="存量基线的章节引用图快照回填（幂等）")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将要做什么，不写库",
    )
    args = parser.parse_args()

    dsn = os.environ.get("DB_DSN", "（未设置，将读 .env）")
    print(f"[ .. ] 目标库 DSN：{dsn}")
    if args.dry_run:
        print("[ .. ] 预演模式：不写库")

    try:
        processed, created, reused = backfill(dry_run=args.dry_run)
    except Exception as error:  # noqa: BLE001 - 脚本入口需要把异常变成退出码
        print(f"[FAIL] 回填失败：{error}")
        return 1

    print(
        f"[ OK ] 处理 {processed} 条基线快照"
        f"（新建图快照 {created} 条，复用 {reused} 条）"
    )
    if args.dry_run:
        print("[ .. ] 预演模式，未写库")
    return 0


if __name__ == "__main__":
    sys.exit(main())
