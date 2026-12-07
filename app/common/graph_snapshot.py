"""章节引用图的 COW 快照服务（14 期 T217）。

**为什么是中立模块**

`documents`（基线确认时建快照）与 `incremental`（分析启动时建 / 复用快照）
都要用这套服务。放在 `app/common/` 下只依赖 `app/models/chapter_graph.py`，
避免形成 `documents → incremental` 的**反向依赖**（架构红线）。

**四块能力**

| 函数 | 作用 |
|---|---|
| `canonical_rows` | 把边集归一成**确定性顺序**的字典列表 |
| `content_hash` | 归一后的 SHA-256 指纹（同图必同 hash） |
| `create_or_reuse` | 建快照；同版本同 hash **复用**已有的 |
| `load_snapshot_edges` | 一次查完快照的边（禁止 N+1） |

**`content_hash` 为什么必须归一**

同一张图可能被不同的 SQL 读出来——查询顺序不同、`NULL` 与空串混用、
`Decimal('0.8')` 与 `Decimal('0.80')` 写法不同。直接对查询结果算 hash
会算出不同的值，「同 hash 复用快照」就永远命中不了，快照会越建越多。

归一的三个要点：

1. **排序**：按语义键 `(from_chapter_id, link_type, to_chapter_id, entity)` 升序，
   空值归一（`to_chapter_id=None → -1`、`entity=None → ""`）。
   **不得**用 `id` 或查询返回顺序——id 是自增的，插入顺序变了 hash 就变。
2. **空值**：统一 JSON `null`，不混用 `"NULL"` / 空串 / 缺字段。
3. **置信度**：固定 `f"{value:.2f}"`。

**置信度为什么必须固定两位小数**（真坑）

`str(Decimal('0.8'))` 是 `'0.8'`，`str(Decimal('0.80'))` 是 `'0.80'`——
同一个语义两种写法，hash 会不同。而 `DECIMAL(3,2)` 存进去读出来
**总是**两位（`0.80`），但**手工构造**的 `Decimal` 不一定。
统一 `f"{value:.2f}"` 让两种写法收敛到同一个字符串。

**`Decimal` 不能直接进 `json.dumps`**

`json.dumps(Decimal('0.8'))` 抛 `TypeError: Object of type Decimal is not
JSON serializable`。所以必须先转字符串——这也是第 3 点要固定两位的原因。

**复用口径**（14 期 D4）

「同版本 + 同 hash → 复用同一条快照」。复用查的是 **`(version_id, content_hash)`**
而不是「该版本最新的快照」——按 hash 查才认得出「图没变」。

**为什么快照表不加唯一键**

并发创建时两个事务会同时查到「没有可复用的快照」→ 都去建 → 若有唯一键就撞 1062
让其中一个事务整体失败。**不建唯一键 + 允许重复**是最稳的：
多建一条快照只是浪费一行空间，而撞唯一键是让用户的请求失败。

**事务边界**：本模块**只 add + flush，绝不 commit**——事务由调用方控制
（与 `app/common/audit.py` 同一约定）。审计与业务必须同一事务。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.chapter_graph import ChapterGraphSnapshot, ChapterGraphSnapshotEdge
from app.models.chapter_link import DocumentChapterLink

# 快照里**只复制**已生效的边。
# `voided`（软作废）与 `pending`（待评审）都不是有效事实，不进快照。
SNAPSHOT_SOURCE_STATUS = "approved"

# `content_hash` 的**格式版本**。格式上线后不得静默修改——
# 改了会让旧快照的 hash 全部对不上，复用逻辑失效。
# 必须改时在这里加 `v2:` 前缀。
CONTENT_HASH_VERSION = "v1"


@dataclass(frozen=True)
class SnapshotEdge:
    """快照里的一条边（**轻量**视图）。

    `confidence` 保留 `None`——**归一（NULL → 1.0）是消费侧的事**
    （`graph_walk` 在遍历时处理），快照要忠实记录「当时那个值」。
    """

    from_chapter_id: int
    to_chapter_id: int | None
    entity: str | None
    link_type: str
    confidence: Decimal | None
    source: str
    source_link_id: int | None = None


def _confidence_text(value: Decimal | None) -> str | None:
    """置信度 → 两位小数的字符串；`None` 保持 `None`。

    **固定两位**是关键：`Decimal('0.8')` 与 `Decimal('0.80')` 必须收敛到同一串。
    """
    if value is None:
        return None
    return f"{value:.2f}"


def canonical_rows(edges: list[SnapshotEdge]) -> list[dict]:
    """把边集归一成**确定性顺序**的字典列表。

    **排序键**：`(from_chapter_id, link_type, to_chapter_id, entity)`，
    空值归一（`to_chapter_id=None → -1`、`entity=None → ""`）。

    **为什么用语义键而不是 `id`**：`id` 是自增的，边的插入顺序一变 hash 就变——
    而「同一张图」与「边的插入顺序」无关。
    """
    rows = [
        {
            "from_chapter_id": edge.from_chapter_id,
            "to_chapter_id": edge.to_chapter_id,
            "entity": edge.entity,
            "link_type": edge.link_type,
            "confidence": _confidence_text(edge.confidence),
            "source": edge.source,
        }
        for edge in edges
    ]
    rows.sort(
        key=lambda row: (
            row["from_chapter_id"],
            row["link_type"],
            -1 if row["to_chapter_id"] is None else row["to_chapter_id"],
            "" if row["entity"] is None else row["entity"],
        )
    )
    return rows


def content_hash(edges: list[SnapshotEdge]) -> str:
    """图内容的确定性 SHA-256 指纹。

    **同图必同 hash**：不同查询顺序、含 `NULL` 置信度、
    `Decimal('0.8')` 与 `Decimal('0.80')` 写法不同，都算出同一个值。

    序列化用 `json.dumps(rows, sort_keys=True, ensure_ascii=False,
    separators=(",", ":"))`——`sort_keys` 保证键序固定，
    `ensure_ascii=False` 让中文实体名按原样编码（不会因转义而变 hash）。
    """
    payload = json.dumps(
        canonical_rows(edges),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_active_edges(
    session: Session, *, version_id: int
) -> list[SnapshotEdge]:
    """读某版本的**活跃边**（`status='approved'`），转成 `SnapshotEdge`。

    **一次查完**（`ORDER BY id` 保证同库多次读取顺序一致），
    不做 N+1。

    只取 `approved`：`pending`（待评审）不是有效事实，
    `voided`（软作废）已经退出活跃图。
    """
    rows = session.scalars(
        select(DocumentChapterLink)
        .where(
            DocumentChapterLink.version_id == version_id,
            DocumentChapterLink.status == SNAPSHOT_SOURCE_STATUS,
        )
        .order_by(DocumentChapterLink.id)
    ).all()
    return [
        SnapshotEdge(
            from_chapter_id=row.from_chapter_id,
            to_chapter_id=row.to_chapter_id,
            entity=row.entity,
            link_type=row.link_type,
            confidence=row.confidence,
            source=row.source,
            source_link_id=row.id,
        )
        for row in rows
    ]


def create_or_reuse(
    session: Session,
    *,
    project_id: int,
    version_id: int,
    created_by: int,
    edges: list[SnapshotEdge] | None = None,
) -> ChapterGraphSnapshot:
    """建快照；**同版本同 hash 复用**已有的（14 期 D4）。

    `edges` 不传则从库里读该版本的活跃边。

    **只 add + flush，不 commit**——事务由调用方控制
    （基线确认要在同一事务里把 `graph_snapshot_id` 写进 `baseline_snapshots`；
    分析启动要在同一事务里写 `baseline_graph_snapshot_id` / `target_graph_snapshot_id`）。

    **复用查的是 `(version_id, content_hash)`**：按 hash 查才认得出「图没变」，
    「该版本最新的快照」认不出。
    """
    if edges is None:
        edges = load_active_edges(session, version_id=version_id)

    digest = content_hash(edges)

    existing = session.scalar(
        select(ChapterGraphSnapshot).where(
            ChapterGraphSnapshot.version_id == version_id,
            ChapterGraphSnapshot.content_hash == digest,
        )
    )
    if existing is not None:
        return existing

    snapshot = ChapterGraphSnapshot(
        project_id=project_id,
        version_id=version_id,
        edge_count=len(edges),
        content_hash=digest,
        created_by=created_by,
    )
    session.add(snapshot)
    session.flush()

    session.add_all(
        [
            ChapterGraphSnapshotEdge(
                snapshot_id=snapshot.id,
                source_link_id=edge.source_link_id,
                from_chapter_id=edge.from_chapter_id,
                to_chapter_id=edge.to_chapter_id,
                entity=edge.entity,
                link_type=edge.link_type,
                confidence=edge.confidence,
                source=edge.source,
            )
            for edge in edges
        ]
    )
    session.flush()
    return snapshot


def load_snapshot_edges(
    session: Session, snapshot_id: int
) -> list[SnapshotEdge]:
    """取一个快照里的全部边（**单条 select**，禁止 N+1）。

    `graph_walk` 与 `context_builder` 都消费这个结果——
    两者都需要「整个快照的边集」，逐条查会变成 N+1。

    **按 `id` 排序**：让同一快照每次读出来的顺序一致，
    免得下游遍历顺序随机影响输出顺序。
    """
    rows = session.scalars(
        select(ChapterGraphSnapshotEdge)
        .where(ChapterGraphSnapshotEdge.snapshot_id == snapshot_id)
        .order_by(ChapterGraphSnapshotEdge.id)
    ).all()
    return [
        SnapshotEdge(
            from_chapter_id=row.from_chapter_id,
            to_chapter_id=row.to_chapter_id,
            entity=row.entity,
            link_type=row.link_type,
            confidence=row.confidence,
            source=row.source,
            source_link_id=row.source_link_id,
        )
        for row in rows
    ]


__all__ = [
    "CONTENT_HASH_VERSION",
    "SNAPSHOT_SOURCE_STATUS",
    "SnapshotEdge",
    "canonical_rows",
    "content_hash",
    "create_or_reuse",
    "load_active_edges",
    "load_snapshot_edges",
]
