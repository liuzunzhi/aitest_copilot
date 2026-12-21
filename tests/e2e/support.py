"""e2e 数据准备。

前台用例必须与开发库隔离：e2e 后端连 `<开发库>_e2e`（见 `specs/验证约定.md`），
否则会往开发库里塞项目、申请与审计记录，把后端全量 pytest 的全局断言打红。

用户没有开放注册接口（验证码在 Redis 里），所以用户直接写库；
项目、成员、申请一律走真实 API。UI 只用来验证被检查的那一步。
"""

import os
import json
import shutil
import uuid
from pathlib import Path

from playwright.sync_api import APIRequestContext
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session

from app.common.security import hash_password
from app.models.user import User

BACKEND_URL = os.getenv("E2E_BACKEND_URL", "http://127.0.0.1:8001")
ADMIN_USERNAME = os.getenv("E2E_ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("E2E_ADMIN_PASSWORD", "Admin12345")
USER_PASSWORD = "E2ePassw0rd1"

# 自动化资产的根目录（09 期 T115）。
#
# **e2e 后端的 cwd 是仓库根**（`scripts/run_e2e.py` 用 `cwd=ROOT` 起 uvicorn），
# 而后端把 `AUTOMATION_ROOT`（默认 `var/automation`）按 cwd 解析成绝对路径——
# 所以扫描扫的就是仓库里的这个目录。不往这儿写样例文件，扫描永远返回空清单。
AUTOMATION_ROOT = Path(__file__).resolve().parents[2] / "var" / "automation"

_engine: Engine | None = None


def write_automation_samples(directory: str, files: dict[str, str]) -> Path:
    """往自动化根目录写样例资产文件，返回该子目录的绝对路径。

    `files` 每项：`{相对文件名: 文件内容}`。

    **样例文件不该留在版本库里**——`var/automation/` 已加进 `.gitignore`，
    用例收尾时再把子目录删掉（见 `remove_automation_samples`）。
    """
    target = AUTOMATION_ROOT / directory
    target.mkdir(parents=True, exist_ok=True)
    for relative, content in files.items():
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return target


def remove_automation_samples(directory: str) -> None:
    """删掉样例子目录（含 pytest 跑出来的 `__pycache__`）。"""
    shutil.rmtree(AUTOMATION_ROOT / directory, ignore_errors=True)


def _e2e_dsn() -> str:
    """优先用 E2E_DB_DSN；否则读 .env 的开发 DSN，把库名换成 `_e2e`。

    只在本模块内部用，不改 os.environ：全量 pytest 会一并 import 本模块，
    改全局 DB_DSN 会让后端用例读到 e2e 库。
    """
    explicit = os.getenv("E2E_DB_DSN")
    if explicit:
        return explicit
    env_file = Path(__file__).resolve().parents[2] / '.env'
    for line in env_file.read_text(encoding='utf-8').splitlines():
        if line.startswith('DB_DSN='):
            parts = line.split('=', 1)[1].split('/')
            parts[-1] = 'aitest_copilot_e2e?charset=utf8mb4'
            return '/'.join(parts)
    raise RuntimeError('.env 里没有 DB_DSN，无法定位 e2e 库')


def _dev_dsn() -> str:
    """开发库 DSN（`.env` 里的原始值）。

    只给「隔离守卫」用：确认 e2e 后端没有把数据写进开发库。
    """
    env_file = Path(__file__).resolve().parents[2] / '.env'
    for line in env_file.read_text(encoding='utf-8').splitlines():
        if line.startswith('DB_DSN='):
            return line.split('=', 1)[1]
    raise RuntimeError('.env 里没有 DB_DSN，无法定位开发库')


def _session() -> Session:
    global _engine
    if _engine is None:
        _engine = create_engine(_e2e_dsn(), pool_pre_ping=True, future=True)
    return Session(_engine, expire_on_commit=False)


def admin_user_id() -> int:
    """e2e 库里 **admin 的真实 id**（造数写 `created_by` 用它）。

    **为什么不能硬编码 `1`**：e2e 库是**长期库**，里面有手工维护的
    admin 账号与历史数据——`users` 表的 id 空间跟开发库完全不同
    （实测 e2e 库 admin id = 3782，`users` 表 min id 也是 3782，
    没有 id=1 的用户）。

    写死 `created_by=1` → 外键 `fk_bnewd_creator` 报 1452
    「Cannot add or update a child row: a foreign key constraint fails」。
    **这个坑已经让 2 条前台用例红了好几轮**（15.5 期 T247.1 收口）。

    **取值走库不写死**：库里换 admin 账号或重建库都不用改脚本。
    """
    session = _session()
    try:
        row = session.execute(
            text("SELECT id FROM users WHERE username = :name"),
            {"name": ADMIN_USERNAME},
        ).first()
        if row is None:
            raise RuntimeError(
                f"e2e 库里没有 {ADMIN_USERNAME} 账号——先跑一次 e2e 造数或手工建号"
            )
        return int(row[0])
    finally:
        session.close()


def cleanup_e2e_data(name_prefix: str = "e2e-") -> dict[str, int]:
    """删掉前台用例造的数据（项目名以 `e2e-` 开头，用例统一用这个前缀）。

    不清理的代价：e2e 库会越跑越大（T65 时已积到 200+ 个项目），用例变慢，
    而且 `dev_check.py` 用「admin 参与的项目集合」认库，历史数据会让判定失真。
    用户只删 `e2e-` 前缀的，`admin` 与手工造的数据不动。

    子表按外键依赖顺序删（文档章节 → 版本/标签/快照 → 结构 → 项目），
    删完把会话的外键检查恢复，不影响同连接的后续语句。
    """
    session = _session()
    counts: dict[str, int] = {}
    in_projects = "SELECT id FROM projects WHERE name LIKE :prefix"
    in_documents = (
        "SELECT d.id FROM documents d JOIN projects p ON p.id = d.project_id "
        "WHERE p.name LIKE :prefix"
    )
    statements = [
        # 10 期流程基线四表：按外键依赖倒序（快照 → 步骤 / 关联 → 场景）
        # `process_baseline_revisions` 有 project_id 直接删；
        # `process_baseline_links` / `process_baseline_steps` 有 baseline_id，
        # **要先删子表再删父表**——顺序反了会撞外键。
        (
            "process_baseline_revisions",
            f"DELETE FROM process_baseline_revisions WHERE project_id IN ({in_projects})",
        ),
        (
            "process_baseline_links",
            "DELETE FROM process_baseline_links WHERE baseline_id IN ("
            "SELECT id FROM process_baselines WHERE project_id IN ("
            f"{in_projects}))",
        ),
        (
            "process_baseline_steps",
            "DELETE FROM process_baseline_steps WHERE baseline_id IN ("
            "SELECT id FROM process_baselines WHERE project_id IN ("
            f"{in_projects}))",
        ),
        (
            "process_baselines",
            f"DELETE FROM process_baselines WHERE project_id IN ({in_projects})",
        ),
        # 09 期自动化执行三表：按外键依赖倒序（明细 → 记录 → 资产）
        (
            "automation_run_items",
            f"DELETE FROM automation_run_items WHERE project_id IN ({in_projects})",
        ),
        (
            "automation_runs",
            f"DELETE FROM automation_runs WHERE project_id IN ({in_projects})",
        ),
        (
            "automation_assets",
            f"DELETE FROM automation_assets WHERE project_id IN ({in_projects})",
        ),
        (
            "test_case_steps",
            "DELETE FROM test_case_steps WHERE case_id IN ("
            "SELECT id FROM test_cases WHERE project_id IN (" + in_projects + "))",
        ),
        (
            "test_cases",
            f"DELETE FROM test_cases WHERE project_id IN ({in_projects})",
        ),
        (
            "test_case_analyses",
            f"DELETE FROM test_case_analyses WHERE project_id IN ({in_projects})",
        ),
        (
            "test_points",
            f"DELETE FROM test_points WHERE project_id IN ({in_projects})",
        ),
        (
            "test_point_analyses",
            f"DELETE FROM test_point_analyses WHERE project_id IN ({in_projects})",
        ),
        (
            # 留痕带 project_id；不清会让 `task_type='test_point'` / `'test_case'`
            # 的数据挡住 `0022` / `0023` 降级时重建旧 CHECK（迁移往返实测）。
            "llm_run_logs",
            f"DELETE FROM llm_run_logs WHERE project_id IN ({in_projects})",
        ),
        (
            "incremental_conflicts",
            "DELETE FROM incremental_conflicts WHERE analysis_id IN ("
            "SELECT id FROM incremental_analyses WHERE project_id IN ("
            f"{in_projects}))",
        ),
        (
            "incremental_decisions",
            "DELETE FROM incremental_decisions WHERE analysis_id IN ("
            "SELECT id FROM incremental_analyses WHERE project_id IN ("
            f"{in_projects}))",
        ),
        (
            "incremental_conclusions",
            "DELETE FROM incremental_conclusions WHERE analysis_id IN ("
            "SELECT id FROM incremental_analyses WHERE project_id IN ("
            f"{in_projects}))",
        ),
        (
            # 13 期草稿表：`analysis_id` 虽有 CASCADE，但下面删分析记录时
            # 外键检查是关掉的（CASCADE 不生效），必须显式先删，否则 e2e 库越跑越大。
            "baseline_new_drafts",
            f"DELETE FROM baseline_new_drafts WHERE project_id IN ({in_projects})",
        ),
        (
            # 15.6 期候选清单存档表（T260 起每轮匹配写一行）：同上——
            # FK 是 CASCADE，但 `FOREIGN_KEY_CHECKS=0` 下 CASCADE **不生效**，
            # 必须显式先删（否则留孤儿行）。
            # **两条都要删**：① 按项目删；② 按「分析记录已不存在」删（历史孤儿行）。
            "incremental_match_candidates",
            "DELETE FROM incremental_match_candidates WHERE analysis_id IN ("
            "SELECT id FROM incremental_analyses WHERE project_id IN ("
            f"{in_projects})) OR analysis_id NOT IN (SELECT id FROM incremental_analyses)",
        ),
        (
            # 15 期匹配结果表：同上——FK 是 CASCADE，但 `FOREIGN_KEY_CHECKS=0`
            # 下 CASCADE **不生效**，必须显式先删（否则留孤儿行）。
            #
            # **两条都要删**：
            # ① 按项目删——本次 e2e 造的数据；
            # ② 按「分析记录已不存在」删——**历史孤儿行**。
            #    T239 之前的前台验证删过分析记录，却因为 CASCADE 不生效
            #    留下了 59 行孤儿（`analysis_id` 指向早已不存在的分析）。
            #    只做 ① 的话，这些行会永远留在库里（清场核对要求计数为 0）。
            "incremental_match_results",
            "DELETE FROM incremental_match_results WHERE analysis_id IN ("
            "SELECT id FROM incremental_analyses WHERE project_id IN ("
            f"{in_projects})) OR analysis_id NOT IN (SELECT id FROM incremental_analyses)",
        ),
        (
            "incremental_analyses",
            f"DELETE FROM incremental_analyses WHERE project_id IN ({in_projects})",
        ),
        (
            "document_chapter_links",
            "DELETE FROM document_chapter_links WHERE version_id IN ("
            "SELECT dv.id FROM document_versions dv WHERE dv.document_id IN ("
            f"{in_documents}))",
        ),
        (
            "document_chapters",
            "DELETE FROM document_chapters WHERE version_id IN ("
            "SELECT dv.id FROM document_versions dv WHERE dv.document_id IN ("
            f"{in_documents}))",
        ),
        ("baseline_labels", f"DELETE FROM baseline_labels WHERE project_id IN ({in_projects})"),
        ("baseline_revisions", f"DELETE FROM baseline_revisions WHERE project_id IN ({in_projects})"),
        ("baseline_snapshots", f"DELETE FROM baseline_snapshots WHERE project_id IN ({in_projects})"),
        (
            # 14 期 0036 图快照：明细 → 头。
            # 明细的 ON DELETE CASCADE 在 `FOREIGN_KEY_CHECKS=0` 时**不生效**
            # （与上面 baseline_new_drafts 同理），必须显式先删，否则 e2e 库越跑越大。
            "chapter_graph_snapshot_edges",
            "DELETE FROM chapter_graph_snapshot_edges WHERE snapshot_id IN ("
            "SELECT id FROM chapter_graph_snapshots WHERE project_id IN ("
            f"{in_projects}))",
        ),
        (
            "chapter_graph_snapshots",
            f"DELETE FROM chapter_graph_snapshots WHERE project_id IN ({in_projects})",
        ),
        (
            "baseline_derive_candidates",
            f"DELETE FROM baseline_derive_candidates WHERE project_id IN ({in_projects})",
        ),
        ("baseline_derives", f"DELETE FROM baseline_derives WHERE project_id IN ({in_projects})"),
        (
            "document_versions",
            f"DELETE FROM document_versions WHERE document_id IN ({in_documents})",
        ),
        (
            "baseline_feature_points",
            f"DELETE FROM baseline_feature_points WHERE project_id IN ({in_projects})",
        ),
        ("baseline_functions", f"DELETE FROM baseline_functions WHERE project_id IN ({in_projects})"),
        ("baseline_modules", f"DELETE FROM baseline_modules WHERE project_id IN ({in_projects})"),
        ("documents", f"DELETE FROM documents WHERE project_id IN ({in_projects})"),
        (
            "project_applications",
            f"DELETE FROM project_applications WHERE project_id IN ({in_projects})",
        ),
        ("project_members", f"DELETE FROM project_members WHERE project_id IN ({in_projects})"),
        ("audit_logs", f"DELETE FROM audit_logs WHERE project_id IN ({in_projects})"),
        ("projects", "DELETE FROM projects WHERE name LIKE :prefix"),
    ]
    try:
        session.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        for table, sql in statements:
            affected = session.execute(text(sql), {"prefix": f"{name_prefix}%"}).rowcount or 0
            if affected:
                counts[table] = affected
        session.execute(text("SET FOREIGN_KEY_CHECKS=1"))
        session.commit()
    finally:
        session.close()
    return counts


def seed_analysis_conclusions(analysis_id: int, targets: list[dict]) -> None:
    """给一次增量分析补写「局部结论」与「丢弃明细」。

    本期模型侧只有 `MockProvider`（默认返回空结论），发起分析跑不出真实结论；
    前台用例又要核对结论表 / 丢弃表的展示，所以按真实表结构直接写 e2e 库。
    只造数，不绕过任何被验证的接口——结论仍由详情 / 结论接口读出。

    `targets` 每项：
        {target_type, target_id, label_type, rationale}
        discard=True 时改成写进 `stats.discarded`，用 `code` 指定丢弃标识。
    """
    session = _session()
    try:
        analysis = session.execute(
            text(
                "SELECT document_version_id, stats FROM incremental_analyses "
                "WHERE id = :id"
            ),
            {"id": analysis_id},
        ).first()
        assert analysis is not None, f"分析记录 {analysis_id} 不存在"
        version_id, raw_stats = analysis
        chapters = session.execute(
            text(
                "SELECT id, title FROM document_chapters "
                "WHERE version_id = :version_id AND char_count > 0 ORDER BY seq"
            ),
            {"version_id": version_id},
        ).all()
        assert chapters, "生效版本没有可分析的章节"

        stats = raw_stats
        if isinstance(stats, str):
            stats = json.loads(stats or "{}")
        stats = dict(stats or {})
        conclusions: list[dict] = []
        discarded: list[dict] = []

        # 真实供应商可能已经产出过结论（Mock 时代永远为空）。
        # 补写前先清空本分析的结论行，否则会撞
        # `uk_iconclusions_unique(analysis_id, chapter_id, target_type, target_id)`，
        # 也会让「表里的行」与「stats 里的计数」对不上。
        session.execute(
            text("DELETE FROM incremental_conclusions WHERE analysis_id = :id"),
            {"id": analysis_id},
        )

        for index, target in enumerate(targets):
            chapter_id, chapter_title = chapters[index % len(chapters)]
            if target.get("discard"):
                discarded.append(
                    {
                        "chapter_id": chapter_id,
                        "chapter_title": chapter_title,
                        "target_type": target["target_type"],
                        "target_id": target["target_id"],
                        "label_type": target["label_type"],
                        "code": target.get("code", "INCREMENTAL_LABEL_NEW_DROPPED"),
                    }
                )
                continue
            session.execute(
                text(
                    "INSERT INTO incremental_conclusions (analysis_id, chapter_id,"
                    " chapter_title, target_type, target_id, label_type, confidence,"
                    " rationale, created_at) VALUES (:analysis_id, :chapter_id,"
                    " :chapter_title, :target_type, :target_id, :label_type,"
                    " :confidence, :rationale, NOW(3))"
                ),
                {
                    "analysis_id": analysis_id,
                    "chapter_id": chapter_id,
                    "chapter_title": chapter_title,
                    "target_type": target["target_type"],
                    "target_id": target["target_id"],
                    "label_type": target["label_type"],
                    "confidence": target.get("confidence", 0.9),
                    "rationale": target.get("rationale"),
                },
            )
            conclusions.append(target)

        stats["conclusion_count"] = len(conclusions)
        stats["discarded_count"] = len(discarded)
        stats["dropped_new_count"] = sum(
            1 for item in discarded if item["code"] == "INCREMENTAL_LABEL_NEW_DROPPED"
        )
        stats["discarded"] = discarded
        session.execute(
            text("UPDATE incremental_analyses SET stats = :stats WHERE id = :id"),
            {"stats": json.dumps(stats, ensure_ascii=False), "id": analysis_id},
        )
        session.commit()
    finally:
        session.close()


def seed_chapter_links(version_id: int, links: list[dict]) -> None:
    """给一个文档版本补写章节引用边。

    `links` 每项：
    `{from_chapter_id, link_type, to_chapter_id?, entity?, source?, status?, rationale?, confidence?}`

    - `source` 默认 `manual`（人工补链）；`rule` = 规则抽取；`ai` = AI 分析产出；
    - `status` 默认 `approved`（人工边 / 规则边天然已生效）；
      要造「待评审」的 AI 边显式传 `status="pending"`；
    - `rationale` 默认 None（只有 AI 边才有分析理由）。
    """
    session = _session()
    try:
        for link in links:
            session.execute(
                text(
                    "INSERT INTO document_chapter_links (version_id, from_chapter_id,"
                    " to_chapter_id, link_type, entity, confidence, source, status,"
                    " rationale, created_by, created_at) VALUES (:version_id,"
                    " :from_chapter_id, :to_chapter_id, :link_type, :entity,"
                    " :confidence, :source, :status, :rationale, :created_by, NOW(3))"
                ),
                {
                    "version_id": version_id,
                    "from_chapter_id": link["from_chapter_id"],
                    "to_chapter_id": link.get("to_chapter_id"),
                    "link_type": link.get("link_type", "references"),
                    "entity": link.get("entity"),
                    "confidence": link.get("confidence"),
                    "source": link.get("source", "manual"),
                    "status": link.get("status", "approved"),
                    "rationale": link.get("rationale"),
                    "created_by": link.get("created_by") or admin_user_id(),
                },
            )
        session.commit()
    finally:
        session.close()


def seed_impact_rows(
    analysis_id: int,
    *,
    conclusions: list[dict] | None = None,
    links: list[dict] | None = None,
    drafts: list[dict] | None = None,
    created_by: int | None = None,
) -> dict:
    """给一次增量分析补写「变更波及分析」需要的数据（13 期 T203）。

    模型侧 Mock 跑不出结论 / 章节边 / 草稿，前台用例又要核对 Tab 切换、
    链路区、实体清单、草稿区，所以按真实表结构直接写 e2e 库。
    **只造数**——评审回写、草稿采纳、结清仍走真实接口。

    - `conclusions`：`{target_type, target_id, label_type, rationale?, confidence?}`
      （章节按 `document_chapters.char_count > 0` 的顺序循环分配）
    - `links`：`{from_index, to_index, link_type?, confidence?, status?}`
      （下标指向返回的 `chapters` 列表）
    - `drafts`：`{name, entity_type?, label_type?, source?, description?,
      rationale?, confidence?, parent_hint?}`

    返回 `{"chapters": [(id, title)], "draft_ids": [...]}`。
    """
    session = _session()
    try:
        row = session.execute(
            text(
                "SELECT project_id, document_id, document_version_id FROM "
                "incremental_analyses WHERE id = :id"
            ),
            {"id": analysis_id},
        ).first()
        assert row is not None, f"分析记录 {analysis_id} 不存在"
        project_id, document_id, version_id = row
        chapters = session.execute(
            text(
                "SELECT id, title FROM document_chapters WHERE version_id = :vid "
                "AND char_count > 0 ORDER BY seq"
            ),
            {"vid": version_id},
        ).all()
        assert chapters, "生效版本没有可分析的章节"
    finally:
        session.close()

    if conclusions:
        seed_analysis_conclusions(analysis_id, conclusions)

    # **`created_by` 缺省取 admin 的真实 id**（不是硬编码 1——e2e 库的
    # `users` id 空间跟开发库不同，写死 1 会撞外键 1452）。
    if created_by is None:
        created_by = admin_user_id()

    if links:
        seed_chapter_links(
            version_id,
            [
                {
                    "from_chapter_id": chapters[item["from_index"]][0],
                    "to_chapter_id": chapters[item["to_index"]][0],
                    "link_type": item.get("link_type", "references"),
                    "confidence": item.get("confidence"),
                    "status": item.get("status", "approved"),
                    "rationale": item.get("rationale"),
                }
                for item in links
            ],
        )

    draft_ids = [
        seed_new_draft(
            project_id,
            analysis_id,
            name=item["name"],
            document_id=document_id,
            document_version_id=version_id,
            entity_type=item.get("entity_type", "function"),
            label_type=item.get("label_type", "new"),
            source=item.get("source", "first_pass"),
            description=item.get("description"),
            parent_hint=item.get("parent_hint"),
            rationale=item.get("rationale"),
            confidence=item.get("confidence"),
            created_by=created_by,
        )
        for item in (drafts or [])
    ]
    return {
        "chapters": [(int(chapter_id), str(title)) for chapter_id, title in chapters],
        "draft_ids": draft_ids,
    }


def seed_new_draft(
    project_id: int,
    analysis_id: int,
    *,
    name: str,
    document_id: int | None = None,
    document_version_id: int | None = None,
    entity_type: str = "function",
    label_type: str = "new",
    source: str = "first_pass",
    description: str | None = None,
    parent_hint: str | None = None,
    rationale: str | None = None,
    confidence: float | None = None,
    created_by: int | None = None,
) -> int:
    """补写一条待处理新增草稿（`status='pending'`），返回 id。

    **`created_by` 缺省取 admin 的真实 id**（e2e 库的 `users` id 空间
    跟开发库不同——写死 1 会撞 `fk_bnewd_creator` 外键 1452）。
    """
    if created_by is None:
        created_by = admin_user_id()
    session = _session()
    try:
        result = session.execute(
            text(
                "INSERT INTO baseline_new_drafts (project_id, analysis_id, document_id,"
                " document_version_id, entity_type, name, description, parent_hint,"
                " label_type, confidence, rationale, source, status, created_by,"
                " created_at, updated_at) VALUES (:project_id, :analysis_id,"
                " :document_id, :document_version_id, :entity_type, :name,"
                " :description, :parent_hint, :label_type, :confidence, :rationale,"
                " :source, 'pending', :created_by, NOW(3), NOW(3))"
            ),
            {
                "project_id": project_id,
                "analysis_id": analysis_id,
                "document_id": document_id,
                "document_version_id": document_version_id,
                "entity_type": entity_type,
                "name": name,
                "description": description,
                "parent_hint": parent_hint,
                "label_type": label_type,
                "confidence": confidence,
                "rationale": rationale,
                "source": source,
                "created_by": created_by,
            },
        )
        session.commit()
        return int(result.lastrowid)
    finally:
        session.close()


def conclusion_status_counts(analysis_id: int) -> dict[str, int]:
    """某次分析的结论状态分布（结清后应全部是 `archived`，且行数不变）。"""
    session = _session()
    try:
        rows = session.execute(
            text(
                "SELECT status, COUNT(*) FROM incremental_conclusions "
                "WHERE analysis_id = :id GROUP BY status"
            ),
            {"id": analysis_id},
        ).all()
        return {str(status): int(count) for status, count in rows}
    finally:
        session.close()


def function_source_method(project_id: int, name: str) -> str | None:
    """按名称查功能的来源方式（草稿采纳应写成 `incremental_new`）。"""
    session = _session()
    try:
        row = session.execute(
            text(
                "SELECT source_method FROM baseline_functions "
                "WHERE project_id = :pid AND name = :name ORDER BY id DESC LIMIT 1"
            ),
            {"pid": project_id, "name": name},
        ).first()
        return None if row is None else row[0]
    finally:
        session.close()


def seed_match_results(analysis_id: int, rows: list[dict]) -> list[int]:
    """补写新链路的匹配结果行（15 期 T242）。

    `MockProvider` 默认只判新增，主表因此**一行都没有**——
    不补写就点不到【应用变更】，固化闭环无从验证。

    **只造数**：写入走真实表结构，读走真实接口，写标签仍走真实端点。

    `rows` 每项：
        {root_chapter_id, entity_name, category, matched_target_type?,
         matched_target_id?, impact_level?, confidence?, reasons?, guard_note?,
         diff_excerpt?, graph_path?, context_text?, hit_line_index?,
         hop_confidence?}
    """
    session = _session()
    inserted: list[int] = []
    try:
        for row in rows:
            result = session.execute(
                text(
                    "INSERT INTO incremental_match_results (analysis_id, root_chapter_id,"
                    " entity_type, entity_name, matched_target_type, matched_target_id,"
                    " category, impact_level, confidence, reasons, diff_excerpt,"
                    " graph_path, guard_note, context_text, hit_line_index, hop_confidence,"
                    " status, created_at)"
                    " VALUES (:analysis_id, :root_chapter_id, :entity_type, :entity_name,"
                    " :matched_target_type, :matched_target_id, :category, :impact_level,"
                    " :confidence, :reasons, :diff_excerpt, :graph_path, :guard_note,"
                    " :context_text, :hit_line_index, :hop_confidence,"
                    " 'active', NOW(3))"
                ),
                {
                    "analysis_id": analysis_id,
                    "root_chapter_id": row["root_chapter_id"],
                    "entity_type": row.get("entity_type", "function"),
                    "entity_name": row["entity_name"],
                    "matched_target_type": row.get("matched_target_type"),
                    "matched_target_id": row.get("matched_target_id"),
                    "category": row["category"],
                    "impact_level": row.get("impact_level", "low"),
                    "confidence": row.get("confidence", 0.9),
                    "reasons": json.dumps(
                        row.get("reasons", ["同一功能的不同表述"]), ensure_ascii=False
                    ),
                    "diff_excerpt": (
                        json.dumps(row["diff_excerpt"], ensure_ascii=False)
                        if row.get("diff_excerpt")
                        else None
                    ),
                    "graph_path": (
                        json.dumps(row["graph_path"])
                        if row.get("graph_path")
                        else None
                    ),
                    "guard_note": row.get("guard_note"),
                    # **15.6 期 T263**：③段的「需求侧原文」与命中行号
                    "context_text": row.get("context_text"),
                    "hit_line_index": row.get("hit_line_index"),
                    "hop_confidence": (
                        json.dumps(row["hop_confidence"], ensure_ascii=False)
                        if row.get("hop_confidence")
                        else None
                    ),
                },
            )
            inserted.append(int(result.lastrowid))
        session.commit()
    finally:
        session.close()
    return inserted


def count_match_results() -> int:
    """匹配结果表的总行数（清场核对用：清完必须是 0）。"""
    session = _session()
    try:
        return int(
            session.execute(
                text("SELECT COUNT(*) FROM incremental_match_results")
            ).scalar()
            or 0
        )
    finally:
        session.close()


def seed_match_candidates(
    analysis_id: int,
    candidates: list[dict],
) -> None:
    """补写**候选清单存档**（15.6 期 T263 · AC-445）。

    一轮**一份**（`analysis_id` 唯一索引）——写入前先删同 `analysis_id` 的旧行
    （与后端 `execute_match_run` 的重跑语义一致）。

    **只造数**：清单是**纯派生存档**，读侧走真实接口（详情端点）。

    `candidates` 每项（**字段集与后端 `serialize_candidates` 一致，9 个**）：
        {target_type, target_id, name, description?, function_name?, module_name?,
         source_chapter?, is_entry?, is_ops_side?}
    """
    session = _session()
    try:
        session.execute(
            text(
                "DELETE FROM incremental_match_candidates WHERE analysis_id = :id"
            ),
            {"id": analysis_id},
        )
        payload = json.dumps(
            [
                {
                    "target_type": item["target_type"],
                    "target_id": item["target_id"],
                    "name": item["name"],
                    "description": item.get("description", ""),
                    "function_name": item.get("function_name", ""),
                    "module_name": item.get("module_name", ""),
                    "source_chapter": item.get("source_chapter", ""),
                    "is_entry": bool(item.get("is_entry", False)),
                    "is_ops_side": bool(item.get("is_ops_side", False)),
                }
                for item in candidates
            ],
            ensure_ascii=False,
        )
        session.execute(
            text(
                "INSERT INTO incremental_match_candidates"
                " (analysis_id, payload, candidate_count, created_at)"
                " VALUES (:analysis_id, :payload, :count, NOW(3))"
            ),
            {
                "analysis_id": analysis_id,
                "payload": payload,
                "count": len(candidates),
            },
        )
        session.commit()
    finally:
        session.close()


def mark_analysis_succeeded(analysis_id: int) -> None:
    """把一条分析记录标成**跑完了**（`succeeded` + `finished_at`）。

    **为什么造数需要它**：15.5 期 T248 起，建记录是 `pending`（D6 状态机），
    只有真正跑完 `scope-run` 才会变 `succeeded`。而 e2e 里的结果行是
    **直接 SQL 补写**的（不跑模型），状态会一直是 `pending`——
    这跟「有结果行但没跑过」是同一个不真实状态。

    真实世界里**结果行只可能来自跑完的轮次**，所以补完结果行就把状态
    一起置为 `succeeded`，让造数贴近真实。否则「增量变更结清」卡片
    （只认 `succeeded` / `partial`）会以为没什么可结清而整块不渲染。
    """
    session = _session()
    try:
        session.execute(
            text(
                "UPDATE incremental_analyses SET status = 'succeeded',"
                " finished_at = NOW(3), error_code = NULL, error_message = NULL"
                " WHERE id = :id"
            ),
            {"id": analysis_id},
        )
        session.commit()
    finally:
        session.close()


def count_labels(project_id: int, target_type: str, target_id: int) -> int:
    """某实体上的**生效**标签数（固化后应为 1，重复固化仍是 1）。"""
    session = _session()
    try:
        return int(
            session.execute(
                text(
                    "SELECT COUNT(*) FROM baseline_labels "
                    "WHERE project_id = :pid AND target_type = :tt AND target_id = :tid "
                    "AND status = 'active'"
                ),
                {"pid": project_id, "tt": target_type, "tid": target_id},
            ).scalar()
            or 0
        )
    finally:
        session.close()


def count_label_mappings(analysis_id: int) -> int:
    """某次分析写出的标签**映射行**数（AC-388：标签与映射必须成对出现）。"""
    session = _session()
    try:
        return int(
            session.execute(
                text(
                    "SELECT COUNT(*) FROM incremental_labels WHERE analysis_id = :id"
                ),
                {"id": analysis_id},
            ).scalar()
            or 0
        )
    finally:
        session.close()


def adopt_audit(project_id: int, draft_id: int) -> dict | None:
    """取一条草稿的**采纳审计行**（`action='baseline.new_draft.adopt'`）。

    **为什么直连库**：`audit_logs` **没有读端点**（只写不读）——
    要断言「审计里记了『草稿行名 → 实体名』/『模块名 A → B』」
    只能查库（与 `count_labels` / `function_source_method` 同款口径）。

    **返回**：`{before_data, after_data, action, created_at}`；
    找不到返回 `None`（调用方自己断言「必须有」）。
    """
    import json

    session = _session()
    try:
        row = session.execute(
            text(
                "SELECT action, before_data, after_data, created_at FROM audit_logs "
                "WHERE project_id = :pid AND action = 'baseline.new_draft.adopt' "
                "AND target_id = :tid ORDER BY id DESC LIMIT 1"
            ),
            {"pid": project_id, "tid": str(draft_id)},
        ).first()
        if row is None:
            return None
        before, after = row[1], row[2]
        if isinstance(before, str):
            before = json.loads(before)
        if isinstance(after, str):
            after = json.loads(after)
        return {
            "action": row[0],
            "before_data": before or {},
            "after_data": after or {},
            "created_at": row[3],
        }
    finally:
        session.close()


def label_source_analysis(label_id: int) -> dict:
    """查一条基线标签的状态与来源分析（AC-323 的间接溯源证据）。"""
    session = _session()
    try:
        row = session.execute(
            text(
                "SELECT status, target_type, target_id, label_type, source_analysis_id "
                "FROM baseline_labels WHERE id = :id"
            ),
            {"id": label_id},
        ).first()
        assert row is not None, f"标签 {label_id} 不存在"
        return {
            "status": row[0],
            "target_type": row[1],
            "target_id": row[2],
            "label_type": row[3],
            "source_analysis_id": row[4],
        }
    finally:
        session.close()


def seed_test_points(
    analysis_id: int | None,
    project_id: int,
    rows: list[dict],
    *,
    created_by: int | None = None,
) -> list[int]:
    """给一次测试点生成记录补写测试点。

    MockProvider 返回的占位 `target_id` 一定越界（不在基线清单内），
    发起生成只会得到 `succeeded` + 0 条测试点；
    前台用例又要核对「生成 → 列表 → 评审通过」的展示与操作，
    所以按真实表结构直接写 e2e 库。只造数——评审仍走真实 `review` 接口。

    `analysis_id` 传 `None` 表示「没有来源批次」——该列有外键，
    塞 0 会直接撞 1452。

    `rows` 每项：{name, target_type, target_id, target_name, priority?,
    precondition?, verification?, chapter_id?, chapter_title?, status?}
    """
    # **`created_by` 缺省取 admin 的真实 id**（e2e 库的 `users` id 空间
    # 跟开发库不同——写死 1 会撞外键 1452）。
    if created_by is None:
        created_by = admin_user_id()
    session = _session()
    inserted: list[int] = []
    try:
        for item in rows:
            result = session.execute(
                text(
                    "INSERT INTO test_points (project_id, analysis_id, name, target_type,"
                    " target_id, target_name, priority, precondition, verification,"
                    " chapter_id, chapter_title, status, source_type, created_by,"
                    " created_at, updated_at) VALUES (:project_id, :analysis_id, :name,"
                    " :target_type, :target_id, :target_name, :priority, :precondition,"
                    " :verification, :chapter_id, :chapter_title, :status, 'llm',"
                    " :created_by, NOW(3), NOW(3))"
                ),
                {
                    "project_id": project_id,
                    "analysis_id": analysis_id,
                    "name": item["name"],
                    "target_type": item["target_type"],
                    "target_id": item["target_id"],
                    "target_name": item["target_name"],
                    "priority": item.get("priority", "medium"),
                    "precondition": item.get("precondition"),
                    "verification": item.get("verification"),
                    "chapter_id": item.get("chapter_id"),
                    "chapter_title": item.get("chapter_title"),
                    "status": item.get("status", "pending"),
                    "created_by": created_by,
                },
            )
            inserted.append(int(result.lastrowid))
        session.commit()
    finally:
        session.close()
    return inserted


def seed_second_pass_rows(
    analysis_id: int,
    *,
    decisions: list[dict] | None = None,
    conflicts: list[dict] | None = None,
) -> None:
    """给一次分析补写第二遍的裁决与冲突。

    Mock 第二遍默认返回 `unchanged`，能跑出裁决，但冲突 / 新增要展示就得造数。
    只造数，不绕过被验证的接口——裁决动作仍走真实 `resolve` 接口。

    `decisions` 每项：{target_type, target_id, target_name, decision, confidence?, rationale?}
    `conflicts` 每项：{target_type, target_id, target_name, conflict_type, candidates}
    """
    session = _session()
    try:
        for item in decisions or []:
            session.execute(
                text(
                    "INSERT INTO incremental_decisions (analysis_id, target_type,"
                    " target_id, target_name, decision, confidence, rationale, evidence,"
                    " created_at) VALUES (:analysis_id, :target_type, :target_id,"
                    " :target_name, :decision, :confidence, :rationale, :evidence,"
                    " NOW(3))"
                ),
                {
                    "analysis_id": analysis_id,
                    "target_type": item["target_type"],
                    "target_id": item["target_id"],
                    "target_name": item["target_name"],
                    "decision": item.get("decision", "changed"),
                    "confidence": item.get("confidence", 0.8),
                    "rationale": item.get("rationale"),
                    "evidence": json.dumps(item.get("evidence", {}), ensure_ascii=False),
                },
            )
        for item in conflicts or []:
            session.execute(
                text(
                    "INSERT INTO incremental_conflicts (analysis_id, target_type,"
                    " target_id, target_name, conflict_type, candidates, status,"
                    " created_at) VALUES (:analysis_id, :target_type, :target_id,"
                    " :target_name, :conflict_type, :candidates, 'pending', NOW(3))"
                ),
                {
                    "analysis_id": analysis_id,
                    "target_type": item["target_type"],
                    "target_id": item.get("target_id"),
                    "target_name": item["target_name"],
                    "conflict_type": item.get("conflict_type", "conflict"),
                    "candidates": json.dumps(
                        item.get("candidates", []), ensure_ascii=False
                    ),
                },
            )
        session.commit()
    finally:
        session.close()


def seed_todo_counts(
    project_id: int,
    *,
    baseline_reviews: int = 0,
    test_points: int = 0,
    test_cases: int = 0,
    created_by: int | None = None,
) -> None:
    """给工作台待办计数造数（T110.5 · AC-193）。

    三项待办的行结构各不相同，且各有必填列（审核记录要 `status`、
    测试点要 `target_*`、用例要 `test_point_name` 与 `target_*`），
    所以分三段 INSERT 而不是拼一条通用语句。

    只造数——三项的状态变更仍走真实接口。

    **`created_by` 缺省取 admin 的真实 id**（e2e 库的 `users` id 空间
    跟开发库不同——写死 1 会撞外键 1452）。
    """
    if created_by is None:
        created_by = admin_user_id()
    session = _session()
    try:
        for _ in range(baseline_reviews):
            session.execute(
                text(
                    "INSERT INTO baseline_revisions (project_id, status, structure_json,"
                    " module_count, function_count, feature_point_count, label_count,"
                    " created_at) VALUES (:project_id, 'submitted', NULL, 0, 0, 0, 0, NOW(3))"
                ),
                {"project_id": project_id},
            )
        for index in range(test_points):
            session.execute(
                text(
                    "INSERT INTO test_points (project_id, analysis_id, name, target_type,"
                    " target_id, target_name, priority, status, source_type, created_by,"
                    " created_at, updated_at) VALUES (:project_id, NULL, :name, 'function',"
                    " 1, '功能', 'medium', 'pending', 'llm', :created_by, NOW(3), NOW(3))"
                ),
                {
                    "project_id": project_id,
                    "name": f"待评审测试点-{index}",
                    "created_by": created_by,
                },
            )
        for index in range(test_cases):
            session.execute(
                text(
                    "INSERT INTO test_cases (project_id, analysis_id, test_point_id,"
                    " test_point_name, title, case_type, priority, target_type, target_id,"
                    " target_name, status, source_type, created_by, created_at, updated_at)"
                    " VALUES (:project_id, NULL, 1, '待评审测试点', :title, 'functional',"
                    " 'medium', 'function', 1, '功能', 'pending', 'llm', :created_by,"
                    " NOW(3), NOW(3))"
                ),
                {
                    "project_id": project_id,
                    "title": f"待评审用例-{index}",
                    "created_by": created_by,
                },
            )
        session.commit()
    finally:
        session.close()


def create_user(global_role: str = "user") -> dict:
    """直接在 e2e 库里造一个可登录用户（用户名带 uuid，不撞已有数据）。"""
    payload = {
        "username": f"e2e-{uuid.uuid4().hex[:10]}",
        "password": USER_PASSWORD,
    }
    session = _session()
    try:
        user = User(
            username=payload["username"],
            password_hash=hash_password(USER_PASSWORD),
            global_role=global_role,
        )
        session.add(user)
        session.commit()
        payload["id"] = user.id
    finally:
        session.close()
    return payload


def token_for(ctx: APIRequestContext, username: str, password: str) -> str:
    response = ctx.post(
        "/api/auth/login", data={"username": username, "password": password}
    )
    assert response.ok, response.text()
    return response.json()["access_token"]


def storage_state(base_url: str, token: str) -> dict:
    """把令牌塞进 localStorage，省掉每个用例都走一遍登录表单。"""
    return {
        "cookies": [],
        "origins": [
            {
                "origin": base_url.rstrip("/"),
                "localStorage": [{"name": "aitest.token", "value": token}],
            }
        ],
    }


class Api:
    """以系统管理员身份造数；需要别的身份时用 `token_for` 换令牌。"""

    def __init__(self, ctx: APIRequestContext):
        self.ctx = ctx
        self.admin_token = token_for(ctx, ADMIN_USERNAME, ADMIN_PASSWORD)

    def _headers(self, token: str | None = None) -> dict:
        return {"Authorization": f"Bearer {token or self.admin_token}"}

    def create_project(self, name: str, description: str | None = None, token: str | None = None) -> dict:
        response = self.ctx.post(
            "/api/projects",
            data={"name": name, "description": description},
            headers=self._headers(token),
        )
        assert response.status in (200, 201), response.text()
        return response.json()

    def archive_project(self, project_id: int) -> None:
        response = self.ctx.post(
            f"/api/projects/{project_id}/archive", headers=self._headers()
        )
        assert response.ok, response.text()

    def add_member(self, project_id: int, user_id: int, role: str) -> None:
        response = self.ctx.post(
            f"/api/projects/{project_id}/members",
            data={"user_id": user_id, "role": role},
            headers=self._headers(),
        )
        assert response.status in (200, 201), response.text()

    def submit_application(
        self, project_id: int, token: str, reason: str = "e2e 前台核对"
    ) -> None:
        response = self.ctx.post(
            f"/api/projects/{project_id}/applications",
            data={"reason": reason, "desired_role": "member"},
            headers=self._headers(token),
        )
        assert response.status in (200, 201), response.text()

    def set_role(self, user_id: int, global_role: str) -> None:
        """改全局角色，用管理员令牌（AC-45 的后台动作，前台只负责展示结果）。"""
        response = self.ctx.patch(
            f"/api/admin/users/{user_id}/role",
            data={"global_role": global_role},
            headers=self._headers(),
        )
        assert response.ok, response.text()
