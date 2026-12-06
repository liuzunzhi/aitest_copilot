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
EXPECTED_ENDPOINTS = 8  # 13 期 T197~T199：impact / review / changed-entities
#                        / new-drafts / patch / adopt / skip / settle
EXPECTED_PAIRS = 13  # 11 个实体 schema + 2 个分页信封（13.5 期 T204 加 BaselineContentOut）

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
        "label_type",
        "confidence",
        "rationale",
        "suspected_target_type",
        "suspected_target_id",
        "source",
        "status",
        "adopted_entity_type",
        "adopted_entity_id",
        "created_at",
    ),
    ("ImpactReviewOut", "ImpactReviewResult", "reviewed_count", "skipped_missing"),
    (
        "ImpactSettleOut",
        "ImpactSettleResult",
        "analysis_id",
        "settled_at",
        "archived_conclusions",
        "cleared_labels",
    ),
]

# 分页信封的字段（前后端各一份，但字段名固定）
PAGE_FIELDS = ("items", "total", "page", "page_size")

# 分页信封的 (后端 schema, 前端接口) 对
PAGE_PAIRS = (
    ("ChangedEntityPageOut", "ChangedEntityPage"),
    ("NewDraftPageOut", "NewDraftPage"),
)


def backend_fields(schema_name: str) -> set[str]:
    """从后端 Pydantic schema 里抠出字段名。"""
    source = (ROOT / "app" / "incremental" / "schemas.py").read_text(encoding="utf-8")
    pattern = re.compile(rf"^class {schema_name}\(BaseModel\):(.*?)(?=^class |\Z)", re.M | re.S)
    match = pattern.search(source)
    if match is None:
        raise SystemExit(f"[FAIL] 后端找不到 schema：{schema_name}")
    body = match.group(1)
    return {
        field
        for field in re.findall(r"^\s{4}(\w+)\s*:", body, re.M)
    }


def frontend_fields(interface_name: str) -> set[str]:
    """从前端 TS 接口里抠出字段名。"""
    source = (ROOT / "web" / "src" / "api" / "index.ts").read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^export interface {interface_name} \{{(.*?)^\}}", re.M | re.S
    )
    match = pattern.search(source)
    if match is None:
        raise SystemExit(f"[FAIL] 前端找不到接口：{interface_name}")
    body = match.group(1)
    return {
        field
        for field in re.findall(r"^\s{2}(\w+)\??\s*:", body, re.M)
    }


def backend_paths() -> set[tuple[str, str]]:
    """后端实际注册的本期端点：`(METHOD, 路径模板)`。"""
    import sys

    sys.path.insert(0, str(ROOT))
    from app.main import app  # noqa: PLC0415 - 运行时导入，避免脚本被当成模块加载

    result: set[tuple[str, str]] = set()
    for path, operations in app.openapi()["paths"].items():
        if "/incremental/" not in path:
            continue
        if not any(
            key in path for key in ("impact", "new-drafts", "settle", "changed-entities")
        ):
            continue
        for method in operations:
            result.add((method.upper(), path))
    return result


def frontend_calls() -> list[tuple[str, str]]:
    """从前端 API 函数里抠出 `(METHOD, 路径模板)`。

    **先把路径常量展开**，再归一化占位符——`${IMPACT(projectId)}` 展开成
    `/projects/{projectId}/incremental/analyses`，`${analysisId}` 展开成
    `{analysisId}`，这样才能和 OpenAPI 的路径模板直接比对。

    **筛选靠常量名**（`IMPACT(` / `NEW_DRAFTS(`）而不是路径字面量——
    模板里写的是 `${IMPACT(projectId)}`，路径字面量根本不在字符串里。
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
        if "IMPACT(" not in template and "NEW_DRAFTS(" not in template:
            continue
        expanded = _expand_constants(template, constants)
        # `${analysisId}` → `{analysisId}`（占位名不重要，只比对层级）
        calls.append((method, normalize_backend(expanded)))
    return calls


def _frontend_path_constants(source: str) -> dict[str, str]:
    """抠出前端的路径常量定义：`const IMPACT = (projectId: number) => \`...\``。"""
    pattern = re.compile(
        r"^const (\w+) = \(\w+: number\) => `([^`]+)`", re.M | re.S
    )
    return {name: template for name, template in pattern.findall(source)}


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
