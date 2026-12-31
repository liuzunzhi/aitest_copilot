"""核对前端类型与后端 schema 的字段名一致。

**为什么需要**：前端类型是手写的，后端 schema 是 Pydantic 定义的——
两边各写一份，字段名对不上要等到运行时才发现（前端拿到 `undefined`）。
本脚本把后端 schema 的字段集与前端 TS 类型的字段集做机器比对，
并核对前端调用的路径在后端**真的注册过**（路径写错只会在运行时 404）。

**遵守 `specs/验证约定.md` §3.7「解析型校验脚本铁律」**：

1. 解析出 0 条 = **失败**（「没找到」不等于「全都对」）；
2. 自带**期望数量**断言（`EXPECTED_*`），少了就报错；
3. 交付前必须做变异测试（故意改坏一处，确认脚本能报红）。

用法：
    python scripts/check_frontend_contract.py
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ---- 期望数量锚点（§3.7 铁律二）----
# 解析数少于这个值说明解析器瞎了，而不是「恰好都对」。
# **本期新增端点 / 类型时必须同步改这两个常量。**
EXPECTED_ENDPOINTS = 22  # 13 期 T197~T199：impact / review / changed-entities
#                        / new-drafts / patch / adopt / skip / settle
#                        + 14 期 T227 补引用边：PATCH links/{id}、GET links/{id}/history
#                        + 15 期 T243 补新链路 5 个：scope-run / scope-progress
#                        / match-results / match-results/{id} / match-results/apply
#                        + 15 期 T245 补运行留痕：GET analyses/{id}/run-logs
#                        + 15.5 期 T248/T249/T251 补 3 个：**这三个挂在
#                        /incremental/ 下、不在 /analyses/ 下**——
#                        GET match-batches / GET match-aggregate
#                        / GET match-analyzed-chapters
#                        + 15.6 期 T266 补【撤销】：POST match-results/{id}/revoke
#                        （**前端开始调它的那一刻才改**——契约脚本核对的是
#                        「**前端调用的**端点」，前端不调就数不到）
#                        + 17 期 T291 补【人工改判】：POST match-results/{id}/override
#                        （【撤销改判】是同路径的 DELETE——`frontend_calls` 只抓
#                        `client.get/post/patch`，DELETE 不计入本常量，仍是「同一资源」）
#                        + **19 期 T310b 补 1 个**：GET /projects/{id}/baselines/field-provenance
#                        （字段级来源读端点；`is_tracked_endpoint` 已纳管，21 → 22）
EXPECTED_PAIRS = 39  # + **19 期 T310b 补 1 对**：FieldProvenanceOut ↔ FieldProvenance（9 键）
#                      （PAIRS 38→39；端点 21→22 见 EXPECTED_ENDPOINTS）
#                      + **18 期 T303c 补 1 对**：ImpactReviewOut ↔ ImpactReviewResult 的 4 个
#                      `writeback_*` 顶层扁平字段（PAIRS 37→38；端点仍 21）
#                      + **17 期 T285b 补 4 对基线实体**：ModuleOut ↔ BaselineModule /
#                      FunctionOut ↔ BaselineFunction / FeaturePointOut ↔ BaselineFeaturePoint /
#                      DeriveCandidateOut ↔ BaselineDeriveCandidate（评审 M-2）
#                      —— 原 32 对：
#                      11 个实体 schema + 2 个分页信封（13.5 期 T204 加 BaselineContentOut）
#                      + 14 期 T227 补 ChapterLinkOut / ChapterLinkHistoryItem
#                      + 15 期 T243 补新链路 8 对（见 PAIRS 末尾）
#                      + 15 期 T245 补 MatchRunLogOut + MatchRunLogPageOut
#                      + **15.5 期 T258 补 6 对**：PAIRS +4（MatchBatchOut /
#                      MatchBatchTraceOut / MatchAggregateRowOut /
#                      MatchAnalyzedChapterOut）+ PAGE_PAIRS +2
#                      （MatchBatchPageOut / MatchAnalyzedChapterPageOut）
#                      + **15.6 期 T262 补 1 对**：MatchRevokeOut ↔ MatchRevokeResult
#                      （【撤销】端点；`MatchEntityDetailOut` 那组只是多 5 个**字段名**，
#                      **组数不变**——同一对）
#
# **为什么是 6 而不是 4**：spec §5 写「PAIRS +4、PAGE_PAIRS +2」，
# **实测 6 对全部字段一致**（`var/probe_pairs.py` 穷举后端 21 个 `Match*`
# schema × 前端 18 个 `Match*` 接口，逐对比对得出）。**漏配一对 = 少查一处**——
# 契约脚本的价值就在于「字段名对不上要等到运行时才发现」，
# 所以宁可**多配**（多一对 = 多一处字段核对，零成本）不可**漏配**。

# 端点 → (后端 schema 名, 前端 TS 接口名)
PAIRS = [
    ("ImpactScanOut", "IncrementalImpactResult", "seeds", "paths", "entities", "stats"),
    ("ImpactSeedOut", "ImpactSeed", "chapter_id", "chapter_title", "source", "labels"),
    (
        "ImpactPathOut",
        "ImpactPath",
        "from_chapter_id",
        "from_chapter_title",
        "to_chapter_id",
        "to_chapter_title",
        "hops",
        "path_confidence",
        "strength",
        "chain",
    ),
    (
        "ImpactEdgeOut",
        "ImpactEdge",
        "link_type",
        "confidence",
        "rationale",
        "source",
    ),
    (
        "ImpactEntityOut",
        "ImpactEntity",
        "target_type",
        "target_id",
        "target_name",
        "label_type",
        "source",
        "chapter_id",
        "chapter_title",
        "hops",
        "path_confidence",
        "strength",
        "via_chapters",
        # 13.5 期 T204：只读的判定理由 + 基线原有内容
        "rationale",
        "baseline_content",
    ),
    ("ImpactStatsOut", "ImpactStats", "seed_count", "path_count", "entity_count", "max_hops"),
    # 13.5 期 T204：基线原有内容四段（嵌套 schema）
    (
        "BaselineContentOut",
        "BaselineContent",
        "description",
        "ui_elements",
        "constraints",
        "expected_results",
    ),
    (
        "ChangedEntityOut",
        "ChangedEntity",
        "target_type",
        "target_id",
        "target_name",
        "label_type",
        "chapter_id",
        "chapter_title",
        "confidence",
        "rationale",
    ),
    (
        "NewDraftOut",
        "NewDraft",
        "id",
        "analysis_id",
        "document_id",
        "document_version_id",
        "source_chapter_id",
        "source_chapter_title",
        "entity_type",
        "name",
        "description",
        "parent_hint",
        # 15 期 T246：功能草稿的归属模块名（可为空 = 留给用户填）
        "parent_module_name",
        # 15.6 期 T268.2（F-1）：模块名的**来源标记**（三态）
        "module_name_source",
        "label_type",
        "confidence",
        "rationale",
        "suspected_target_type",
        "suspected_target_id",
        "source",
        "status",
        "adopted_entity_type",
        "adopted_entity_id",
        # 15.5 期 T257.1：草稿**回指**产生它的匹配结果行（可为空 = 存量草稿）
        "source_match_result_id",
        "created_at",
    ),
    (
        "ImpactReviewOut",
        "ImpactReviewResult",
        "reviewed_count",
        "skipped_missing",
        "writeback_written_fields",
        "writeback_conflicts",
        "writeback_needs_confirm",
        "writeback_model_call_count",
        # 19 期 T310b：apply 响应再追加 3 个具名字段（spec §5.1 ⑧）
        "writeback_provenance_count",
        "writeback_source_analysis_id",
        "writeback_truncated_fields",
    ),
    (
        "ImpactSettleOut",
        "ImpactSettleResult",
        "analysis_id",
        "settled_at",
        "archived_conclusions",
        "cleared_labels",
    ),
    # 14 期 T227：引用边编辑与修改记录（T214 / T215 新增，此前零契约覆盖）
    (
        "ChapterLinkOut",
        "ChapterLink",
        "id",
        "version_id",
        "from_chapter_id",
        "to_chapter_id",
        "link_type",
        "entity",
        "confidence",
        "source",
        "status",
        "rationale",
        "created_by",
        "created_at",
        "updated_by",
        "updated_at",
        "voided_by",
        "voided_at",
        "void_reason",
    ),
    (
        "ChapterLinkHistoryItem",
        "ChapterLinkHistory",
        "id",
        "action",
        "actor_id",
        "actor_name",
        "before_data",
        "after_data",
        "reason",
        "created_at",
    ),
    # ---- 15 期 T243：新链路（精准比对）的 8 对 ----
    # 建分析记录的响应（**只回标识字段**，匹配结果要等 scope-run 跑完才有）
    (
        "MatchAnalysisOut",
        "MatchAnalysisCreated",
        "analysis_id",
        "status",
        "baseline_revision_id",
        "document_id",
        "document_version_id",
        "root_chapter_ids",
        "template_name",
    ),
    # 异步启动的响应（**立即返回** task_id，不等匹配完成）
    ("MatchScopeRunOut", "MatchScopeRunResult", "analysis_id", "task_id", "status"),
    # 进度（**404 → 前端显示「进度不可用」并停止轮询**，不中断后台匹配）
    (
        "MatchProgressOut",
        "MatchProgress",
        "task_id",
        "task_type",
        "status",
        "total",
        "completed",
        "current_chapter_title",
        "error_code",
        "error_message",
        "started_at",
        "finished_at",
    ),
    # 统计条（**数字全部来自后端**，前端不自己算）
    (
        "MatchStatsOut",
        "MatchStats",
        "analysis_id",
        "root_count",
        "scope_count",
        "entity_count",
        "new_count",
        "changed_count",
        "affected_count",
        "low_confidence_count",
        "discarded_count",
        "diff_degraded_count",
        "upstream_truncated",
        "entity_truncated",
        "graph_snapshot_missing",
    ),
    # 主表行（**只有 changed / affected**——AC-394）
    (
        "MatchEntityOut",
        "MatchEntity",
        "id",
        "analysis_id",
        "root_chapter_id",
        "root_chapter_title",
        "entity_type",
        "entity_name",
        "matched_target_type",
        "matched_target_id",
        "matched_target_name",
        "category",
        "impact_level",
        "confidence",
        "reasons",
        "diff_excerpt",
        "graph_path",
        "guard_note",
        "low_confidence",
        "created_at",
    ),
    # 详情抽屉（**继承 MatchEntity**，多 4 个锚定字段）
    (
        "MatchEntityDetailOut",
        "MatchEntityDetail",
        "baseline_revision_id",
        "baseline_revision_version",
        "document_name",
        "document_version_no",
        # 15.5 期 T254/T256：原文上下文 + AI 语义补全三字段
        # （详情抽屉的①段 / ②段的数据源）
        "raw_context",
        "ai_description",
        "ai_status",
        # 15.6 期 T262：③段（原文高亮 + 候选清单）/ ④段（逐跳置信度）的 5 个字段
        "candidate_snapshot",
        "hit_line_index",
        "hop_confidence",
        "path_confidence_threshold",
        "context_lines",
    ),
    # 左树节点（类别角标**只读**，点它不改变勾选状态——AC-371）
    (
        "MatchChapterNodeOut",
        "MatchChapterNode",
        "id",
        "title",
        "level",
        "children",
        "is_root",
        "direction",
        "hops",
        "categories",
    ),
    # 章节树（**低置信阈值由后端下发**，前端不硬编码 0.70）
    (
        "MatchScopeTreeOut",
        "MatchScopeTree",
        "analysis_id",
        "document_id",
        "document_version_id",
        "baseline_revision_id",
        "baseline_revision_version",
        "document_name",
        "document_version_no",
        "root_chapter_ids",
        "chapters",
        "stats",
        "low_confidence_threshold",
    ),
    # 运行留痕（**模型调用留痕**，不是用户操作审计——15 期 T245）
    (
        "MatchRunLogOut",
        "MatchRunLog",
        "id",
        "task_type",
        "provider_name",
        "model",
        "template_version",
        "call_count",
        "latency_ms",
        "status",
        "error_code",
        "error_message",
        "created_at",
    ),
    # **15.6 期 T265 / T266**：【撤销】端点的响应（**极简三字段**）。
    # 后端 schema `MatchRevokeOut`（T265 加）↔ 前端接口 `MatchRevokeResult`（T266 加）。
    # **这一对是 `EXPECTED_PAIRS` 从 31 → 32 的来源**——
    # `MatchEntityDetailOut` 那组只是「多 5 个字段名」，**组数不变**（同一对）。
    (
        "MatchRevokeOut",
        "MatchRevokeResult",
        "revoked",
        "result_id",
        "label_id",
    ),
    # ---- 15.5 期 T248/T249/T251：批次 / 累加 / 已分析章节 ----
    #
    # **批次**（一个批次 = 一次【开始分析】= 一条 `incremental_analyses`）。
    # 批次号由**后端**编（前端不自己算，两端各算一次早晚对不上）。
    (
        "MatchBatchOut",
        "MatchBatch",
        "analysis_id",
        "batch_no",
        "created_at",
        "finished_at",
        "status",
        "root_chapter_ids",
        "root_count",
        "active_count",
        "error_code",
        "error_message",
    ),
    # **历史轨迹**（累加视图里一个实体在各批次的判定，**含 `new`**——
    # 「B1 变更 → B2 新增 → B3 变更」是用户判断「它到底怎么了」的唯一依据）。
    (
        "MatchBatchTraceOut",
        "MatchBatchTrace",
        "analysis_id",
        "batch_no",
        "category",
        "created_at",
    ),
    # **累加视图的一行**（跨批次去重后的代表实体）。
    (
        "MatchAggregateRowOut",
        "MatchAggregateRow",
        "entity_type",
        "entity_name",
        "latest_result_id",
        "latest_analysis_id",
        "category",
        "impact_level",
        "confidence",
        "low_confidence",
        "matched_target_type",
        "matched_target_id",
        "matched_target_name",
        "reasons",
        "guard_note",
        "graph_path",
        "source_document_id",
        "source_document_name",
        "source_document_version_id",
        # 【来源版本】的标签（`V{version_no}`，D8）
        "source_document_version_label",
        "source_chapter_id",
        "source_chapter_title",
        "batch_count",
        "batches",
    ),
    # **已分析章节**（左树「已分析 ×N」角标的数据源，
    # **只统计 `succeeded` 的批次**——口径 B）。
    (
        "MatchAnalyzedChapterOut",
        "MatchAnalyzedChapter",
        "chapter_id",
        "batch_count",
        "last_analyzed_at",
    ),
    # 17 期 T285b（评审 M-2）：基线三层 + 推导候选补进 PAIRS ——
    # 前后端各加 `function_desc` / `api_info` 两字段（前端 TS 漏改 / 改错字段名立刻报红）。
    (
        "ModuleOut",
        "BaselineModule",
        "function_desc",
        "api_info",
    ),
    (
        "FunctionOut",
        "BaselineFunction",
        "function_desc",
        "api_info",
    ),
    (
        "FeaturePointOut",
        "BaselineFeaturePoint",
        "function_desc",
        "api_info",
    ),
    (
        "DeriveCandidateOut",
        "BaselineDeriveCandidate",
        "ui_elements",
        "constraints",
        "expected_results",
        "function_desc",
        "api_info",
    ),
    # 17 期 T291：人工改判端点的响应（`POST/DELETE .../match-results/{id}/override`）。
    # 前后端同名（spec §5.2 的 `MatchOverrideIn/Out`）——前端字段名写错立刻报红。
    (
        "MatchOverrideOut",
        "MatchOverrideOut",
        "overridden",
        "result_id",
        "target_type",
        "target_id",
        "target_name",
    ),
    # 18 期 T303c（B1/M2）：`match-results/apply` 响应追加 4 个顶层扁平回写字段。
    # 既有 `ImpactReviewOut ↔ ImpactReviewResult` 对同步补字段；此处再显式登记
    # 1 对（PAIRS 37→38），删任一 `writeback_*` 锚点立刻报红。
    (
        "ImpactReviewOut",
        "ImpactReviewResult",
        "writeback_written_fields",
        "writeback_conflicts",
        "writeback_needs_confirm",
        "writeback_model_call_count",
        # 19 期 T310b：apply 响应再追加 3 个具名字段（本对锚点同步补 3 键）
        "writeback_provenance_count",
        "writeback_source_analysis_id",
        "writeback_truncated_fields",
    ),
    # 19 期 T310b：字段级来源读端点（`GET /projects/{id}/baselines/field-provenance`）。
    # 9 键逐字相等（PAIRS 38 → 39）；删任一键（前端 TS 写错名）立刻报红。
    (
        "FieldProvenanceOut",
        "FieldProvenance",
        "target_type",
        "target_id",
        "field_name",
        "content_fragment",
        "source_type",
        "source_document_id",
        "source_document_version_id",
        "source_analysis_id",
        "written_at",
    ),
]

# 请求体关键锚点（18 期 T303c）：`match-results/apply` 的 confirm / confirm_fields
# 必须同时存在于后端 `ImpactReviewIn` 与前端 `applyMatchResults` 调用参数。
REQUEST_FIELDS = (
    ("ImpactReviewIn", ("items", "confirm", "confirm_fields")),
)

# 分页信封的字段（前后端各一份，但字段名固定）
PAGE_FIELDS = ("items", "total", "page", "page_size")

# 分页信封的 (后端 schema, 前端接口) 对
PAGE_PAIRS = (
    ("ChangedEntityPageOut", "ChangedEntityPage"),
    ("NewDraftPageOut", "NewDraftPage"),
    # 15 期 T245：运行留痕分页信封（`MatchRunLogPageOut(Page[MatchRunLogOut])`）
    ("MatchRunLogPageOut", "MatchRunLogPage"),
    # 15.5 期 T248：批次列表分页信封
    ("MatchBatchPageOut", "MatchBatchPage"),
    # 15.5 期 T251：已分析章节分页信封（**端点不分页**，但信封口径统一）
    ("MatchAnalyzedChapterPageOut", "MatchAnalyzedChapterPage"),
)


# 后端 schema 的数据源（按顺序查找；**先 incremental，找不到再查 baselines**）
# —— 17 期 T285b：既有 32 对全部在 incremental/schemas.py 里，解析路径不变；
# 新分支只服务 4 对基线实体（ModuleOut / FunctionOut / FeaturePointOut / DeriveCandidateOut）。
SCHEMA_SOURCES = (
    ROOT / "app" / "incremental" / "schemas.py",
    ROOT / "app" / "baselines" / "schemas.py",
)


def _schema_definition(schema_name: str) -> tuple[str, str]:
    """按 `SCHEMA_SOURCES` 顺序找 class 定义，返回 `(base, body)`。"""
    pattern = re.compile(
        rf"^class {schema_name}\((\w+)\):(.*?)(?=^class |\Z)", re.M | re.S
    )
    for path in SCHEMA_SOURCES:
        source = path.read_text(encoding="utf-8")
        match = pattern.search(source)
        if match is not None:
            return match.group(1), match.group(2)
    raise SystemExit(f"[FAIL] 后端找不到 schema：{schema_name}")


def backend_fields(schema_name: str) -> set[str]:
    """从后端 Pydantic schema 里抠出字段名（**含继承来的字段**）。

    **必须支持继承**（15 期 T243）：`MatchEntityDetailOut(MatchEntityOut)`
    只声明 4 个增量字段，不把父类字段算进来的话——
    「前端多出 18 个字段」会**永远报红**，脚本就废了。
    """
    base, body = _schema_definition(schema_name)
    fields = {field for field in re.findall(r"^\s{4}(\w+)\s*:", body, re.M)}
    if base != "BaseModel":
        fields |= backend_fields(base)
    return fields


def frontend_fields(interface_name: str) -> set[str]:
    """从前端 TS 接口里抠出字段名（**含 `extends` 继承来的字段**）。

    **必须支持 `extends`**（15 期 T243）：`MatchEntityDetail extends MatchEntity`
    同理——不合并父接口字段的话「前端多出 18 个字段」会永远报红。
    """
    source = (ROOT / "web" / "src" / "api" / "index.ts").read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^export interface {interface_name} (?:extends (\w+) )?\{{(.*?)^\}}", re.M | re.S
    )
    match = pattern.search(source)
    if match is None:
        raise SystemExit(f"[FAIL] 前端找不到接口：{interface_name}")
    extends, body = match.group(1), match.group(2)
    fields = {field for field in re.findall(r"^\s{2}(\w+)\??\s*:", body, re.M)}
    if extends:
        fields |= frontend_fields(extends)
    return fields


def backend_paths() -> set[tuple[str, str]]:
    """后端实际注册的本期端点：`(METHOD, 路径模板)`。

    **按端点族筛，不按路径关键字拼**：引用边挂在
    `documents/{}/versions/{}/links` 下，既不在 `/incremental/` 里、
    也不含 `impact` 等关键字——用关键字筛会**静默漏掉**，而漏筛在
    输出里看不出来（脚本照样报绿）。
    """
    import sys

    sys.path.insert(0, str(ROOT))
    from app.main import app  # noqa: PLC0415 - 运行时导入，避免脚本被当成模块加载

    result: set[tuple[str, str]] = set()
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            if is_tracked_endpoint(method.upper(), path):
                result.add((method.upper(), path))
    return result


def frontend_calls() -> list[tuple[str, str]]:
    """从前端 API 函数里抠出 `(METHOD, 路径模板)`。

    **先把路径常量展开**，再归一化占位符——`${IMPACT(projectId)}` 展开成
    `/projects/{projectId}/incremental/analyses`，`${analysisId}` 展开成
    `{analysisId}`，这样才能和 OpenAPI 的路径模板直接比对。

    **筛选用「展开并归一化后」的路径**（与后端共用同一套判据
    `is_tracked_endpoint`）：模板里写的是 `${IMPACT(projectId)}` 这类常量，
    路径字面量根本不在字符串里，必须先展开。14 期 T227 起改为展开后再判——
    否则引用边（`links/{id}`）这种**不含任何关键字**的路径会被静默漏掉。
    """
    source = (ROOT / "web" / "src" / "api" / "index.ts").read_text(encoding="utf-8")
    constants = _frontend_path_constants(source)
    calls: list[tuple[str, str]] = []
    # 只看 `client.get/post/patch(...)` 紧跟的那段模板字符串
    pattern = re.compile(
        r"client\.(get|post|patch)(<[^>]*>)?\(\s*`([^`]+)`", re.M | re.S
    )
    for match in pattern.finditer(source):
        method, template = match.group(1).upper(), match.group(3)
        # `${analysisId}` → `{analysisId}`（占位名不重要，只比对层级）
        expanded = normalize_backend(_expand_constants(template, constants))
        if not is_tracked_endpoint(method, expanded):
            continue
        calls.append((method, expanded))
    return calls


def _frontend_path_constants(source: str) -> dict[str, str]:
    """抠出前端的路径常量定义：`const IMPACT = (projectId: number) => \`...\``。

    **参数个数不固定、模板可以换行**：引用边是
    `const CHAPTER_LINKS = (projectId, documentId, versionId) =>` 换行再写模板。
    只认「单参数 + 同行模板」会让这类常量展不开，展不开的路径会退化成
    `/api{X}/{X}` 然后被端点族判据静默丢掉——只表现为「少一个端点」。
    """
    pattern = re.compile(r"^const (\w+) = \(([^)]*)\) =>\s*`([^`]+)`", re.M | re.S)
    return {name: template for name, _params, template in pattern.findall(source)}


def _expand_constants(template: str, constants: dict[str, str]) -> str:
    """把模板里的 `${CONST(...)}` 换成常量定义的内容。

    **递归展开**：常量是嵌套的——`IMPACT` → `INCREMENTAL` →
    `/projects/${projectId}/incremental`。只展开一层会留下
    `${INCREMENTAL(projectId)}`，比对照不成。
    """
    for _ in range(5):  # 最多 5 层，够用且防死循环
        expanded = re.sub(r"\$\{(\w+)\([^)]*\)\}", _constant_replacer(constants), template)
        if expanded == template:
            break
        template = expanded
    # 展开完后剩下的 `${projectId}` / `${analysisId}` 是**参数占位**
    return template


def _constant_replacer(constants: dict[str, str]):
    def replace(match: re.Match) -> str:
        name = match.group(1)
        return constants.get(name, match.group(0))

    return replace


def normalize_backend(path: str) -> str:
    """路径模板归一化：占位名统一成 `{X}`，并补齐 `/api` 前缀。

    **补 `/api` 前缀**：后端 OpenAPI 里是 `/api/projects/...`，
    前端 `client` 的 baseURL 已经是 `/api`，所以前端路径里没有这一段。

    **顺序要紧**：先把 `${...}` 与 `{...}` 两种占位都换成 `{X}`，
    再补前缀——反过来会拼出 `/api{X}`。
    """
    path = re.sub(r"\$\{[^}]+\}", "{X}", path)
    path = re.sub(r"\{[^}]+\}", "{X}", path)
    if not path.startswith("/api/"):
        path = "/api" + path
    return path


# ---- 端点族判据（前后端共用同一套；14 期 T227 起按族筛）----
# 波及分析：13 期 T197~T199
_IMPACT_PATH_KEYWORDS = ("impact", "new-drafts", "settle", "changed-entities")
# 引用边编辑 / 修改记录：14 期 T214 / T215（挂在 documents 下，不在 incremental 下）
_CHAPTER_LINK_EDIT = re.compile(
    r"^/api/projects/\{X\}/documents/\{X\}/versions/\{X\}/links/\{X\}$"
)
_CHAPTER_LINK_HISTORY = re.compile(
    r"^/api/projects/\{X\}/documents/\{X\}/versions/\{X\}/links/\{X\}/history$"
)
# 15 期 T243：新链路（精准比对）的**分析端点**——挂在 `/incremental/analyses/` 下。
#
# **只收「分析端点」这 5 个**，不收建记录端点（`POST /match-analyses`）
# 与草稿端点（`/new-drafts/*`）：
# - 建记录端点的路径是 `/incremental/match-analyses`，**不含 `analyses/`**，
#   用 `analyses/` 判据天然收不到它（前后端都收不到 → 集合比对一致）；
# - 草稿端点已被 `_IMPACT_PATH_KEYWORDS` 的 `new-drafts` 收走，
#   重复收会算成两个端点。
#
# 15 期 T245：新增 `run-logs`（模型运行留痕）——同样挂在 `analyses/` 下，
# 一并进本判据（否则前后端都会漏收 → 集合一致但**漏检**，等于没查）。
#
# 15.6 期 T266：新增 `match-results/{X}/revoke`（【撤销】）。
#
# ⚠️ **`{X}` 是数字 id，不是字面量 `revoke`**（评审修订 P1-4）：
# 真实路径是 `analyses/{X}/match-results/{X}/revoke`——
# 写成 `match-results/revoke` **匹配不到** → 前后端**双双漏收** →
# 集合比对「一致」但**一个都没查**（**假绿**）。这是 P1-4 的原话。
_MATCH_ANALYSIS_PATH = re.compile(
    r"^/api/projects/\{X\}/incremental/analyses/\{X\}/"
    r"(scope-run|scope-progress|scope-tree|run-logs|match-results"
    r"|match-results/\{X\}/revoke|match-results/\{X\}/override"
    r"|match-results/\{X\}|match-results/apply)$"
)
# 15.5 期 T248/T249/T251：批次 / 累加 / 已分析章节——**挂在 `/incremental/` 下，
# 不在 `/incremental/analyses/` 下**（它们是**项目级**的，不是某一次分析的）。
#
# **必须单独收**：`_MATCH_ANALYSIS_PATH` 要求路径里有 `analyses/{X}/`，
# 这三个端点**没有**那一段 → 用旧判据**前后端都会漏收** →
# 集合比对「一致」但**一个都没查**（假绿）。这正是 §3.7 铁律一说的
# 「没找到 ≠ 全都对」。
_MATCH_PROJECT_PATH = re.compile(
    r"^/api/projects/\{X\}/incremental/"
    r"(match-batches|match-aggregate|match-analyzed-chapters)$"
)
# 19 期 T310b：字段级来源读端点——挂在 `/baselines/` 下（**不是 incremental**）。
# 基线其它端点不在契约核对范围，**只收这一个**；不纳管 → 前后端双双漏收 →
# 集合比对「一致」但一个都没查（假绿）。
_FIELD_PROVENANCE_PATH = re.compile(
    r"^/api/projects/\{X\}/baselines/field-provenance$"
)


def is_tracked_endpoint(method: str, path: str) -> bool:
    """这个端点是否属于本脚本的核对范围。

    前后端**必须用同一套判据**：两边各写一份筛法，会出现「后端筛到了、
    前端没筛到」→ 集合比对永远差一条；或者两边都筛漏 → 双双报绿。
    """
    if "/incremental/" in path and any(
        key in path for key in _IMPACT_PATH_KEYWORDS
    ):
        return True
    normalized = normalize_backend(path)
    # 15 期 T243：新链路的 5 个分析端点（**方法不限**——有 GET 也有 POST）
    if _MATCH_ANALYSIS_PATH.match(normalized):
        return True
    # 15.5 期 T248/T249/T251：批次 / 累加 / 已分析章节（**项目级**，不在 analyses 下）
    if _MATCH_PROJECT_PATH.match(normalized):
        return True
    # 19 期 T310b：字段级来源读端点（**挂在 /baselines/ 下，不在 incremental 下**）
    if _FIELD_PROVENANCE_PATH.match(normalized):
        return True
    if method == "PATCH":
        return bool(_CHAPTER_LINK_EDIT.match(normalized))
    if method == "GET":
        return bool(_CHAPTER_LINK_HISTORY.match(normalized))
    return False


def check_paths() -> int:
    """核对前端调用的路径在**后端真的存在**。

    路径写错是前端最高频的低级错误——它不报编译错，只在运行时 404。

    **空结果 = 失败**（§3.7 铁律一）：一条都没解析出来时不能返回 0，
    那说明筛选条件写错了，而不是「全都对」。
    """
    calls = frontend_calls()
    if not calls:
        print("[FAIL] 前端未解析出任何波及分析调用——筛选条件写错了？")
        return 1

    unique = {(method, template) for method, template in calls}
    if len(unique) != EXPECTED_ENDPOINTS:
        print(
            f"[FAIL] 期望解析出 {EXPECTED_ENDPOINTS} 个端点，实际 {len(unique)} 个"
            "（新增 / 删除端点时要同步改 EXPECTED_ENDPOINTS）"
        )
        return 1

    back = {(method, normalize_backend(path)) for method, path in backend_paths()}
    failures = 0
    for method, template in sorted(unique):
        if (method, template) in back:
            print(f"[ OK ] {method} {template}")
            continue
        failures += 1
        print(f"[FAIL] {method} {template} —— 后端没有这个端点")
    return failures


def check_request_fields() -> int:
    """核对请求体关键锚点（T303c：ImpactReviewIn 的 confirm / confirm_fields）。"""
    failures = 0
    source = (ROOT / "web" / "src" / "api" / "index.ts").read_text(encoding="utf-8")
    fn_match = re.search(
        r"export async function applyMatchResults\(.*?^\}", source, re.M | re.S
    )
    fn_body = fn_match.group(0) if fn_match else ""

    for schema_name, expected in REQUEST_FIELDS:
        try:
            back = backend_fields(schema_name)
        except SystemExit as exc:
            print(str(exc))
            failures += 1
            continue
        absent = [field for field in expected if field not in back]
        if absent:
            failures += 1
            print(f"[FAIL] {schema_name} 缺少请求体锚点字段：{absent}")
            continue
        print(f"[ OK ] {schema_name} 请求体锚点齐全（{', '.join(expected)}）")

    for token in ("confirm", "confirm_fields"):
        if token not in fn_body:
            failures += 1
            print(f"[FAIL] 前端 applyMatchResults 缺少请求参数锚点：{token}")
        else:
            print(f"[ OK ] 前端 applyMatchResults 含请求参数锚点：{token}")
    return failures


def main() -> int:
    failures = 0

    # 期望数量锚点（§3.7 铁律二）：清单被误删两条时立刻暴露
    expected_pairs = len(PAIRS) + len(PAGE_PAIRS)
    if expected_pairs != EXPECTED_PAIRS:
        print(
            f"[FAIL] 期望 {EXPECTED_PAIRS} 组字段比对，清单里只有 {expected_pairs} 组"
            "（改动清单时要同步改 EXPECTED_PAIRS）"
        )
        failures += 1

    for schema_name, ts_name, *expected in PAIRS:
        try:
            back = backend_fields(schema_name)
            front = frontend_fields(ts_name)
        except SystemExit as exc:
            print(str(exc))
            failures += 1
            continue

        missing = sorted(front - back)
        extra = sorted(back - front)
        if missing or extra:
            failures += 1
            print(f"[FAIL] {schema_name} ↔ {ts_name} 字段不一致")
            if missing:
                print(f"       前端多出的字段：{missing}")
            if extra:
                print(f"       后端多出的字段：{extra}")
            continue
        print(f"[ OK ] {schema_name} ↔ {ts_name}（{len(back)} 个字段一致）")

        # 额外核对：清单里点名的字段必须真的存在
        absent = [field for field in expected if field not in back]
        if absent:
            failures += 1
            print(f"[FAIL] {schema_name} 缺少约定字段：{absent}")

    # 分页信封
    for schema_name, ts_name in PAGE_PAIRS:
        back = backend_fields(schema_name)
        front = frontend_fields(ts_name)
        absent = [field for field in PAGE_FIELDS if field not in back or field not in front]
        if absent:
            failures += 1
            print(f"[FAIL] {schema_name} ↔ {ts_name} 分页字段缺失：{absent}")
            continue
        print(f"[ OK ] {schema_name} ↔ {ts_name}（分页字段一致）")

    # 请求体关键锚点
    print("\n--- 请求体锚点核对 ---")
    failures += check_request_fields()

    # 路径核对
    print("\n--- 路径核对 ---")
    failures += check_paths()

    if failures:
        print(f"\n共 {failures} 处不一致")
        return 1
    print("\n前后端字段与路径全部一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
