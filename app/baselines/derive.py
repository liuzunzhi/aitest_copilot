"""从文档推导基线的引擎（T89）。

**纯逻辑 + provider 注入**：不查默认配置、不建记录、不落库。
服务层负责校验、建 `baseline_derives`、把结果写进候选表。

三件事：

1. **Prompt 组装**：模板正文 + 文档信息 + 已有基线结构 + 章节正文。
   已有结构这一段不能省——不给它，模型每次把整份文档重新抽一遍，
   多次推导会产生大量重复候选。
2. **输出校验**：根结构必须是 `{"modules": [...]}`，坏 JSON 整次失败；
   单个候选名字为空 / 超长只丢弃该候选，不失败（这是"建议"不是"结论"）。
3. **跨章节合并**：同名模块 / 功能 / 功能点按名字合并，
   `source_chapter_id` 取第一次出现的章节——不合并必然撞结构表唯一索引。

12.9 期加了一条**可选**的进度回调 `on_chapter`：每章处理完抛一次
`ChapterProgress`，让长耗时推导能被前端看见「正在解析第几章」。
不传回调时行为与从前**逐字节一致**；回调**不传 `session`**，引擎仍是纯函数。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.errors import LLMOutputInvalid
from app.incremental.context import BASELINE_BRIEF_MAX_RATIO
from app.llm.json_utils import parse_llm_json
from app.llm.provider import LLMProvider
from app.llm.schemas import LLMRequest
from app.models.baseline import BaselineFeaturePoint, BaselineFunction, BaselineModule
from app.models.incremental import PromptTemplate

MAX_NAME_LEN = 128
MAX_DESCRIPTION_LEN = 500
MAX_RATIONALE_LEN = 1000

EMPTY_CHAPTER_REASON = "empty_content"
NO_STRUCTURE_REASON = "no_structured_content"
# 18 期 T299a / AC-511 / AC-512：单章 JSON / 根结构坏输出重试 1 次仍失败后的跳过原因。
LLM_OUTPUT_INVALID_REASON = "llm_output_invalid"

# 19 期 T316b（AC-541 / D13 / R49）：推导链路**显式固定温度 = 0**，换可复现。
# 这是 `openai_compat.py`「默认不传 temperature」取舍的**局部例外**（仅推导链路）；
# 值同时写进 `baseline.derive.run` 审计的 `temperature`，两处共用这一个常量。
DERIVE_TEMPERATURE = 0

# 19 期 T317（AC-531 / P2-1-A / S7）：跨章上下文**独立预算上限** = `max_chars` 的 25%。
# 上下文（相邻章标题 + 完整三层功能列表）先按该上限**尾部截断**并注明「已省略 N 项」，
# 剩余预算保底给章节正文（「正文优先」口径保持现状不变）。
CONTEXT_BUDGET_RATIO = 0.25

# 17 期 T288（D9）：疑似跳转标记（只落 rationale 文本前缀；不加列、不进契约）。
SUSPECTED_JUMP_PREFIX = "【疑似跳转】"
SUSPECTED_JUMP_EXPECTED_PREFIXES = ("跳转至", "跳转到", "进入")

# 16 期 T276（S1 / D2 / D3）：模块 / 功能名归一化用的**类型后缀词表**（spec §3.1）。
# 顺序：**长的在前**（「功能模块」先于「功能」「模块」），匹配到第一个即停。
TYPE_SUFFIXES: tuple[str, ...] = (
    "功能模块",
    "功能界面",
    "功能",
    "模块",
    "界面",
    "页面",
    "系统",
    "管理",
    "平台",
)


def normalize_name(name: str) -> str:
    """把候选名归一化到「**核心名**」（纯函数，**幂等**）：循环剥掉末尾的类型后缀。

    spec §3.1 的三层归并判据里，本函数承担**第 1 层**（剥后缀 → 核心名相同即合并）
    与 **D3「归并后取核心名」**：

    - 「登录功能模块」/「登录功能界面」/「登录」→ 核心名全等「登录」；
    - 「文件分享」vs「文件分享功能」→ 都归一成「文件分享」（**第 2 层「前缀/超集」
      的代表样例由第 1 层直接覆盖**——「功能」本来就是类型后缀）。

    **只做「整段等于后缀」的剥离，不做「包含即剥」**（保守原则：宁可漏合，不可错合）：
    「系统设置」以「设置」结尾、不以「系统」结尾 → 原样不动。

    **循环剥离**是为了幂等（AC-461）：「登录功能模块页面」一轮剥「页面」→
    「登录功能模块」，再一轮剥「功能模块」→「登录」；只剥一次的话
    `normalize_name(normalize_name(x)) != normalize_name(x)`。
    剥完会变空串时**不剥**（「平台」「管理」这种纯后缀词保留原样）。

    ⚠️ **不做「任意前缀即合并」**（例如「登录」vs「登录日志」不合并）——
    那不是「剥后缀」，会引入错合；要放宽须先改 spec §3.1 的判据。
    """
    text = (name or "").strip()
    while True:
        for suffix in TYPE_SUFFIXES:
            if text.endswith(suffix) and len(text) > len(suffix):
                text = text[: -len(suffix)].strip()
                break
        else:
            return text


@dataclass
class CandidateNode:
    """候选树节点。落库时由服务层递归展开。"""

    entity_type: str
    name: str
    description: str | None = None
    # 12.7 期：三个结构化字段（界面元素 / 约束条件 / 预期结果）。
    # 多数基线是从文档推导出来的——让模型直接输出三字段，
    # 新基线一创建就是结构化的，这是「提升比对准确率」的主路径。
    ui_elements: str | None = None
    constraints: str | None = None
    expected_results: str | None = None
    # 17 期：字段分工两列（功能描述 / 接口信息）。
    function_desc: str | None = None
    api_info: str | None = None
    # 17 期 T287（D7）：跨模块迁移的**原模块标识**（候选树内留痕）。
    # 引擎只有模块名、没有 DB id，这里记原模块名。
    # ⚠️ 候选表 `baseline_derive_candidates` 没有该列（0043 未加、R32 禁加列）→
    # 目前只在内存候选树留痕、单测可断言；采纳时写入
    # `baseline_functions.moved_from_module_id` 的 DB 落库不在 T287，另登 18 期评估。
    moved_from_module_id: str | None = None
    confidence: Decimal | None = None
    rationale: str | None = None
    source_chapter_id: int | None = None
    source_chapter_title: str | None = None
    children: list["CandidateNode"] = field(default_factory=list)


@dataclass
class ChapterProgress:
    """单章处理完后的进度快照。**只读观测，不含业务语义。**

    12.9 期：长耗时推导要让前端看得见「正在解析第几章」，
    这里把每章的处理结果抛给调用方。**不传 `session`**——
    引擎保持纯函数（照抄 10 期 `tests/process_baselines/test_derive.py:211`
    的结构性口径），进度怎么存是调用方的事。

    `new_*` 是「**本章新增**」而不是「本章抽出」——
    跨章节同名模块按名字合并，只有第一次出现才算新增。
    """

    index: int
    total: int
    title: str
    level: int
    new_modules: int
    new_functions: int
    new_points: int
    skipped_reason: str | None = None


@dataclass
class DeriveResult:
    """一次推导的引擎产出。"""

    chapter_count: int
    processed_count: int
    skipped_chapters: list[dict]
    modules: list[CandidateNode]
    # 19 期 T317（AC-531 / S7）：本次推导是否有任一章的跨章上下文被预算截断
    # （落到 `baseline_derives.stats` / `baseline.derive.run` 审计，可核；不破坏既有字段）。
    context_truncated: bool = False

    @property
    def module_count(self) -> int:
        return len(self.modules)

    @property
    def function_count(self) -> int:
        return sum(len(module.children) for module in self.modules)

    @property
    def feature_point_count(self) -> int:
        return sum(
            len(function.children)
            for module in self.modules
            for function in module.children
        )


def flatten_chapters(chapters: list[dict]) -> list[dict]:
    """把章节树按前序展开成一维列表。"""
    flat: list[dict] = []
    for chapter in chapters:
        flat.append(chapter)
        flat.extend(flatten_chapters(chapter.get("children") or []))
    return flat


def render_existing_brief(
    session: Session, *, project_id: int, max_chars: int | None = None
) -> str:
    """当前结构的名称清单，给模型「避免重复抽取」用。

    只给名称、不给 id：这份清单的用途是告诉模型"这些已经存在"，
    不是让它产出可落库的引用。排序稳定，保证同一份 Prompt 可复现。
    """
    modules = session.scalars(
        select(BaselineModule)
        .where(
            BaselineModule.project_id == project_id,
            BaselineModule.status == "active",
        )
        .order_by(BaselineModule.sort_order, BaselineModule.id)
    ).all()
    if not modules:
        return "（无）"

    module_ids = [module.id for module in modules]
    functions = session.scalars(
        select(BaselineFunction)
        .where(
            BaselineFunction.project_id == project_id,
            BaselineFunction.status == "active",
            BaselineFunction.module_id.in_(module_ids),
        )
        .order_by(BaselineFunction.id)
    ).all()
    points_by_function: dict[int, list[str]] = {}
    if functions:
        points = session.scalars(
            select(BaselineFeaturePoint)
            .where(
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFeaturePoint.function_id.in_([f.id for f in functions]),
            )
            .order_by(BaselineFeaturePoint.id)
        ).all()
        for point in points:
            points_by_function.setdefault(point.function_id, []).append(point.name)

    functions_by_module: dict[int, list[BaselineFunction]] = {}
    for function in functions:
        functions_by_module.setdefault(function.module_id, []).append(function)

    lines: list[str] = []
    for module in modules:
        lines.append(f"- 模块：{module.name}")
        for function in functions_by_module.get(module.id, []):
            point_names = points_by_function.get(function.id, [])
            suffix = f"（功能点：{'、'.join(point_names)}）" if point_names else ""
            lines.append(f"  - 功能：{function.name}{suffix}")

    if max_chars is not None:
        budget = max(0, int(max_chars * BASELINE_BRIEF_MAX_RATIO))
        kept: list[str] = []
        used = 0
        for line in lines:
            cost = len(line) + 1
            if used + cost > budget:
                break
            kept.append(line)
            used += cost
        omitted = len(lines) - len(kept)
        if omitted:
            kept.append(f"- （其余 {omitted} 行已有结构已省略）")
        lines = kept

    return "\n".join(lines)


def _render_produced_items(structure: Sequence[dict]) -> list[str]:
    """把已产出的三层功能列表摊成短名行（模块 → 功能 → 功能点，每行一个短名）。"""
    lines: list[str] = []
    for module in structure:
        module_name = str(module.get("name") or "").strip()
        if not module_name:
            continue
        lines.append(f"- 模块：{module_name}")
        for function in module.get("functions") or []:
            function_name = str(function.get("name") or "").strip()
            if not function_name:
                continue
            lines.append(f"  - 功能：{function_name}")
            for raw_point in function.get("feature_points") or []:
                point_name = str(raw_point or "").strip()
                if point_name:
                    lines.append(f"    - 功能点：{point_name}")
    return lines


def _render_chapter_context(
    *,
    chapter_title: str,
    prev_chapter_title: str | None,
    next_chapter_title: str | None,
    produced_structure: Sequence[dict],
    max_chars: int | None = None,
) -> tuple[str, bool]:
    """渲染跨章上下文（【相邻章标题】+【已产出的功能结构（三层）】）。

    19 期 T317（AC-531 / P2-1-A）：上下文含**模块 → 功能 → 功能点三层完整列表**（每行短名）。
    `max_chars` 非空时按独立上限截断：
    - **相邻章标题优先保留**（先占头部）；
    - 功能列表从**尾部**截，并注明「（其余 N 项已省略）」；
    - 返回 `(文本, 是否截断)`。
    """
    header = [
        "## 相邻章标题",
        f"- 上一章：{prev_chapter_title or '（无）'}",
        f"- 本章：{chapter_title}",
        f"- 下一章：{next_chapter_title or '（无）'}",
        "",
        "## 已产出的功能结构（模块 → 功能 → 功能点；本次推导到目前为止）",
    ]
    items = _render_produced_items(produced_structure) or ["- （无）"]
    full = "\n".join(header + items)
    if max_chars is None or len(full) <= max_chars:
        return full, False

    # 先给「相邻章标题」头部占位（优先保留）；连头部都放不下时按上限逐字截断
    head_len = len("\n".join(header)) + 1
    if head_len >= max_chars:
        return full[:max_chars], True

    kept: list[str] = []
    used = head_len
    total_items = len(items)
    for index, line in enumerate(items):
        remaining_after = total_items - index - 1
        # 为尾部「已省略 N 项」说明行预留空间（还有剩余项时才需要）
        reserve = (
            len(f"\n- （其余 {remaining_after} 项已省略）") if remaining_after > 0 else 0
        )
        cost = len(line) + 1 + reserve
        if used + cost > max_chars:
            break
        kept.append(line)
        used += len(line) + 1

    omitted = total_items - len(kept)
    if omitted > 0:
        note = f"- （其余 {omitted} 项已省略）"
        # 省略说明行放不下时，再从尾部丢已保留项，直到放得下（头部不动）
        while kept and used + len(note) + 1 > max_chars:
            dropped = kept.pop()
            used -= len(dropped) + 1
            omitted += 1
            note = f"- （其余 {omitted} 项已省略）"
        if used + len(note) + 1 <= max_chars:
            kept.append(note)
    rendered = "\n".join(header + kept)
    if len(rendered) > max_chars:
        return rendered[:max_chars], True
    return rendered, True


def build_user_prompt(
    template: PromptTemplate,
    *,
    document_name: str,
    version_no: int,
    existing_brief: str,
    chapter_title: str,
    chapter_content: str,
    max_chars: int | None = None,
    prev_chapter_title: str | None = None,
    next_chapter_title: str | None = None,
    produced_structure: Sequence[dict] | None = None,
) -> str:
    """组装用户提示词。超长时**只截断章节正文**，前缀保持不变。

    17 期 T288：新增可选上下文参数（相邻章标题 / 已产出结构）。
    **不传上下文参数时输出与改前逐字节一致**（有回归断言钉住）。
    19 期 T317（AC-531）：上下文有**独立上限** `int(total * 0.25)`（先尾部截断并注明
    省略数量），剩余预算保底给章节正文；**正文优先口径保持现状不变**。
    """
    prompt, _truncated = _build_user_prompt(
        template,
        document_name=document_name,
        version_no=version_no,
        existing_brief=existing_brief,
        chapter_title=chapter_title,
        chapter_content=chapter_content,
        max_chars=max_chars,
        prev_chapter_title=prev_chapter_title,
        next_chapter_title=next_chapter_title,
        produced_structure=produced_structure,
    )
    return prompt


def _build_user_prompt(
    template: PromptTemplate,
    *,
    document_name: str,
    version_no: int,
    existing_brief: str,
    chapter_title: str,
    chapter_content: str,
    max_chars: int | None = None,
    prev_chapter_title: str | None = None,
    next_chapter_title: str | None = None,
    produced_structure: Sequence[dict] | None = None,
) -> tuple[str, bool]:
    """`build_user_prompt` 的内部实现：返回 `(prompt, context_truncated)`。"""
    context_enabled = (
        produced_structure is not None
        or prev_chapter_title is not None
        or next_chapter_title is not None
    )
    base_prefix = template.user_prompt.rstrip()
    base_prefix += (
        "\n\n## 文档信息\n"
        f"- 文档名：{document_name}\n"
        f"- 版本：v{version_no}"
        "\n\n## 已有基线结构（避免重复抽取）\n"
        f"{existing_brief}"
    )
    tail = f"\n\n## 章节：{chapter_title}\n"
    context_section = ""
    context_truncated = False
    if context_enabled:
        # 19 期 T317（AC-531）：上下文独立上限 = total 的 25%（total = max_chars）
        context_cap = (
            int(max_chars * CONTEXT_BUDGET_RATIO) if max_chars is not None else None
        )
        context_section, context_truncated = _render_chapter_context(
            chapter_title=chapter_title,
            prev_chapter_title=prev_chapter_title,
            next_chapter_title=next_chapter_title,
            produced_structure=produced_structure or [],
            max_chars=context_cap,
        )
    no_context_prefix = f"{base_prefix}{tail}"
    if not context_section:
        prefix = no_context_prefix
        if max_chars is None or len(prefix) + len(chapter_content) <= max_chars:
            return f"{prefix}{chapter_content}", context_truncated
        remaining = max(0, max_chars - len(prefix))
        return f"{prefix}{chapter_content[:remaining]}", context_truncated

    prefix = f"{base_prefix}\n\n{context_section}{tail}"
    if max_chars is None or len(prefix) + len(chapter_content) <= max_chars:
        return f"{prefix}{chapter_content}", context_truncated

    # 超限：正文优先（现状口径不变）——先尝试保住完整正文，只压缩上下文
    # （扣掉上下文段前的分隔符 `\n\n` 两个字符，保证拼完不超预算）
    room = max_chars - len(no_context_prefix) - len(chapter_content) - 2
    if room > 0:
        trimmed = context_section[:room]
        prefix = f"{base_prefix}\n\n{trimmed}{tail}"
        if len(prefix) + len(chapter_content) <= max_chars:
            return f"{prefix}{chapter_content}", True
    # 上下文让位（丢弃），正文再按既有逻辑截断
    prefix = no_context_prefix
    if len(prefix) + len(chapter_content) <= max_chars:
        return f"{prefix}{chapter_content}", True
    remaining = max(0, max_chars - len(prefix))
    return f"{prefix}{chapter_content[:remaining]}", True


def parse_modules(content: str) -> list[dict]:
    """把模型输出解析成模块列表。

    只放宽"怎么读 JSON"（复用 `parse_llm_json`），
    不放宽"根结构必须是 `{modules: [...]}`"——不是这个结构就是坏输出。

    17 期：输出契约扩到 5 个字段（`description` / `ui_elements` / `constraints` /
    `expected_results` / `function_desc` / `api_info` 中 `ui_elements` 起的三字段
    与本次两字段由 `_normalize_node` 统一读取）。
    """
    payload = parse_llm_json(content)
    if not isinstance(payload, dict):
        raise LLMOutputInvalid("模型返回不是合法的推导结果")
    modules = payload.get("modules")
    if not isinstance(modules, list):
        raise LLMOutputInvalid("模型返回缺少 modules 列表")

    normalized: list[dict] = []
    for module in modules:
        node = _normalize_node(module, "module")
        if node is None:
            continue
        node["functions"] = _normalize_children(module.get("functions"), "function")
        normalized.append(node)
    return normalized


def _normalize_children(raw: Any, child_type: str) -> list[dict]:
    if not isinstance(raw, list):
        return []
    children: list[dict] = []
    for item in raw:
        node = _normalize_node(item, child_type)
        if node is None:
            continue
        if child_type == "function":
            node["feature_points"] = _normalize_children(
                item.get("feature_points"), "feature_point"
            )
        children.append(node)
    return children


def _normalize_node(raw: Any, entity_type: str) -> dict | None:
    """校验单个候选。名字为空 / 超长 → 丢弃该候选，不失败。"""
    if not isinstance(raw, dict):
        return None
    name = raw.get("name")
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or len(name) > MAX_NAME_LEN:
        return None

    description = _clip(raw.get("description"), MAX_DESCRIPTION_LEN)
    rationale = _clip(raw.get("rationale"), MAX_RATIONALE_LEN)
    return {
        "entity_type": entity_type,
        "name": name,
        "description": description,
        # 12.7 期：三个结构化字段。复用 `_clip`——规则与 `description`
        # 完全一致（strip → 空串转 None → 截断到 500）。
        "ui_elements": _clip(raw.get("ui_elements"), MAX_DESCRIPTION_LEN),
        "constraints": _clip(raw.get("constraints"), MAX_DESCRIPTION_LEN),
        "expected_results": _clip(raw.get("expected_results"), MAX_DESCRIPTION_LEN),
        # 17 期：字段分工两列。复用 `_clip`——规则与 `description` 完全一致
        # （strip → 空串转 None → 截断到 500），超长截断不报错。
        "function_desc": _clip(raw.get("function_desc"), MAX_DESCRIPTION_LEN),
        "api_info": _clip(raw.get("api_info"), MAX_DESCRIPTION_LEN),
        "confidence": _to_confidence(raw.get("confidence")),
        "rationale": rationale,
    }


def _clip(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    return text[:limit]


def _to_confidence(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    number = min(1.0, max(0.0, number))
    return Decimal(f"{number:.2f}")


class _MergedTree:
    """跨章节合并器：同名模块 / 功能 / 功能点只留一条。

    16 期 T277（S1 / D1~D5）：**模块键与功能键改用 `normalize_name` 归一化**
    （「登录功能模块」「登录功能界面」「登录」是同一个键「登录」）——
    合并键就是**核心名**，落到候选上的 `name` 也是它（D3）；
    **功能点层不参与改名**（D5：按原名精确去重，只保挂载层级）。
    """

    def __init__(self) -> None:
        self.modules: dict[str, CandidateNode] = {}

    def add(
        self,
        modules: list[dict],
        *,
        chapter_id: int | None,
        chapter_title: str | None,
    ) -> None:
        for raw in modules:
            module_name = normalize_name(raw["name"])
            module = self.modules.get(module_name)
            if module is None:
                module = CandidateNode(
                    entity_type="module",
                    name=module_name,
                    description=raw["description"],
                    ui_elements=raw["ui_elements"],
                    constraints=raw["constraints"],
                    expected_results=raw["expected_results"],
                    function_desc=raw["function_desc"],
                    api_info=raw["api_info"],
                    confidence=raw["confidence"],
                    rationale=raw["rationale"],
                    source_chapter_id=chapter_id,
                    source_chapter_title=chapter_title,
                )
                self.modules[module_name] = module
            else:
                _fill_missing(module, raw)

            functions = {child.name: child for child in module.children}
            for raw_function in raw["functions"]:
                function_name = normalize_name(raw_function["name"])
                function = functions.get(function_name)
                if function is None:
                    function = CandidateNode(
                        entity_type="function",
                        name=function_name,
                        description=raw_function["description"],
                        ui_elements=raw_function["ui_elements"],
                        constraints=raw_function["constraints"],
                        expected_results=raw_function["expected_results"],
                        function_desc=raw_function["function_desc"],
                        api_info=raw_function["api_info"],
                        confidence=raw_function["confidence"],
                        rationale=raw_function["rationale"],
                        source_chapter_id=chapter_id,
                        source_chapter_title=chapter_title,
                    )
                    module.children.append(function)
                    functions[function_name] = function
                else:
                    _fill_missing(function, raw_function)

                points = {child.name for child in function.children}
                for raw_point in raw_function.get("feature_points") or []:
                    if raw_point["name"] in points:
                        continue
                    function.children.append(
                        CandidateNode(
                            entity_type="feature_point",
                            name=raw_point["name"],
                            description=raw_point["description"],
                            ui_elements=raw_point["ui_elements"],
                            constraints=raw_point["constraints"],
                            expected_results=raw_point["expected_results"],
                            function_desc=raw_point["function_desc"],
                            api_info=raw_point["api_info"],
                            confidence=raw_point["confidence"],
                            rationale=raw_point["rationale"],
                            source_chapter_id=chapter_id,
                            source_chapter_title=chapter_title,
                        )
                    )
                    points.add(raw_point["name"])

    def to_list(self) -> list[CandidateNode]:
        return list(self.modules.values())


def _produced_structure(tree: _MergedTree) -> list[dict]:
    """已产出结构的「模块 → 功能 → 功能点」三层快照（供跨章上下文渲染）。

    19 期 T317（AC-531 / P2-1-A）：上下文不再只给模块名，而是**完整三层列表**
    （每行短名）；本函数只做结构投影，渲染与预算截断在 `_render_chapter_context`。
    """
    return [
        {
            "name": module.name,
            "functions": [
                {
                    "name": function.name,
                    "feature_points": [point.name for point in function.children],
                }
                for function in module.children
            ],
        }
        for module in tree.to_list()
    ]


def _fill_missing(node: CandidateNode, raw: dict) -> None:
    """合并时只补空缺，不改已有值——第一次出现的内容优先。"""
    if node.description is None:
        node.description = raw["description"]
    # 12.7 期：三个结构化字段同样「只补空缺」。
    # 跨章节合并时，第一次出现的章节的内容优先——与 `description` 同口径。
    if node.ui_elements is None:
        node.ui_elements = raw["ui_elements"]
    if node.constraints is None:
        node.constraints = raw["constraints"]
    if node.expected_results is None:
        node.expected_results = raw["expected_results"]
    # 17 期：字段分工两列同样「只补空缺」。
    if node.function_desc is None:
        node.function_desc = raw["function_desc"]
    if node.api_info is None:
        node.api_info = raw["api_info"]
    if node.confidence is None:
        node.confidence = raw["confidence"]
    if node.rationale is None:
        node.rationale = raw["rationale"]


# ---------------------------------------------------------------- 17 期 T287：同域归并（兜底）


# 17 期 17-12：同域映射表（**有限枚举，不泛化**）。
#
# **定位是兜底**：推导模板 V4 的规则 13（模型侧「接口不独立成功能」）才是主路径；
# 下面的映射表 + 归并纯函数只在模型没归对时兜底（零额外模型调用）。
# 18 期将用真实文档重跑，再评估这套兜底是否需要缩窄。
DOMAIN_ALIAS: dict[str, str] = {
    "login": "登录",
    "qrlogin": "二维码登录",
    "file/upload": "上传",
    "file/download": "下载",
    "file/newDir": "新建文件夹",
    "file/movefile": "移动文件",
    "file/delfile": "删除文件",
    "file/search": "搜索文件",
}

_DOMAIN_BUSINESS_NAMES = frozenset(DOMAIN_ALIAS.values())


def _path_key(name: str) -> str:
    """接口路径名 → 映射表键（去首尾 `/`、去 query / fragment）。"""
    path = (name or "").strip().split("?")[0].split("#")[0].rstrip("/")
    return path.lstrip("/")


def _path_first_segment(name: str) -> str:
    key = _path_key(name)
    return key.split("/")[0] if key else ""


def _looks_like_api_path(name: str) -> bool:
    """功能名是不是「接口路径形态」（以 `/` 开头、非空、不含空格）。"""
    text = (name or "").strip()
    return text.startswith("/") and len(text) > 1 and " " not in text


def is_interface_function(node: CandidateNode) -> bool:
    """步骤 1：识别「接口型功能」（spec §3.3）。

    四个条件全部满足才算：
    1. 功能名是接口路径形态（`/xxx/yyy`）；
    2. `api_info` 非空；
    3. 有功能点（接口章抽出的接口通常带一个功能点）；
    4. 其核心名**不在**同域映射表的「业务功能」侧。
    """
    if node.entity_type != "function":
        return False
    if not _looks_like_api_path(node.name):
        return False
    if not (node.api_info or "").strip():
        return False
    if not node.children:
        return False
    if normalize_name(node.name) in _DOMAIN_BUSINESS_NAMES:
        return False
    return True


def _merge_api_info(existing: str | None, incoming: str | None) -> str | None:
    """接口信息并入：多接口时**多组四段、组间用换行分隔**（spec §3.3，按 S-1 口径）。"""
    existing_text = (existing or "").strip()
    incoming_text = (incoming or "").strip()
    if not incoming_text:
        return existing
    if not existing_text:
        return incoming_text
    if incoming_text in existing_text:
        return existing_text
    return f"{existing_text}\n{incoming_text}"


def _find_business_function(
    interface_module: CandidateNode,
    interface_fn: CandidateNode,
    modules: list[CandidateNode],
) -> tuple[CandidateNode, CandidateNode] | None:
    """步骤 2：按判据 ① → ② → ③ 的顺序找业务功能候选（spec §3.3）。"""
    first_segment = _path_first_segment(interface_fn.name)

    # 判据 ①（最严 · 同模块内）：接口路径首段与业务功能核心名字面相同
    for candidate in interface_module.children:
        if candidate is interface_fn or is_interface_function(candidate):
            continue
        if normalize_name(candidate.name) == first_segment:
            return interface_module, candidate

    # 判据 ②（为主 · 显式有限枚举映射；可跨模块 → 先走 D7）
    mapped = DOMAIN_ALIAS.get(_path_key(interface_fn.name))
    if mapped:
        ordered_modules = [interface_module] + [
            module for module in modules if module is not interface_module
        ]
        for module in ordered_modules:
            for candidate in module.children:
                if candidate is interface_fn or is_interface_function(candidate):
                    continue
                if mapped in normalize_name(candidate.name):
                    return module, candidate

    # 判据 ③（为辅 · **同模块内才判**）：功能点里的业务词与业务功能核心名双向包含
    for candidate in interface_module.children:
        if candidate is interface_fn or is_interface_function(candidate):
            continue
        candidate_core = normalize_name(candidate.name)
        if not candidate_core:
            continue
        for point in interface_fn.children:
            point_name = (point.name or "").strip()
            if not point_name:
                continue
            if point_name in candidate_core or candidate_core in point_name:
                return interface_module, candidate

    return None


def _point_parents(modules: list[CandidateNode]) -> tuple[int, dict[int, CandidateNode]]:
    """当前树的功能点总数 + 每个功能点的父功能（按对象身份）。"""
    total = 0
    parents: dict[int, CandidateNode] = {}
    for module in modules:
        for function in module.children:
            for point in function.children:
                total += 1
                parents[id(point)] = function
    return total, parents


def merge_same_domain_functions(
    modules: list[CandidateNode],
) -> list[CandidateNode]:
    """17 期 T287（17-12）：同域归并后处理（**兜底**，纯函数，零模型调用）。

    对每个「接口型功能」按 spec §3.3 的步骤 1 ~ 5 处理：

    - 步骤 1：识别接口型功能（`is_interface_function`）；
    - 步骤 2：按判据 ① → ② → ③ 找业务功能；全不命中 → 不归并；
    - 步骤 3：不同模块 → **先按 D7 跨模块迁移**（接口型功能 + 其功能点整体迁到业务功能所在模块）；
    - 步骤 4：同模块内归并——业务功能名不变；接口型功能的 `api_info` 并入
      （多组四段用换行分隔）；功能点挂到业务功能下；从候选树移除接口型功能节点；
      走过步骤 3 的，在业务功能上记 `moved_from_module_id`（原模块名，仅内存留痕）；
    - 步骤 5：落地前保险——归并后功能点总数变化 / 功能点父功能改变（除父功能改名外）
      → **整对回滚，不归并**。

    **只走「接口型 → 业务型」单向**：业务功能永不被迁走。
    归并**不换挂功能点**（迁移是功能整体位移，功能点始终与父功能同模块 → 16 期 R13 仍成立）。
    """
    interface_pairs = [
        (module, function)
        for module in modules
        for function in list(module.children)
        if is_interface_function(function)
    ]

    for source_module, interface_fn in interface_pairs:
        # 已被前面的归并处理掉（防御）
        if not any(
            child is interface_fn
            for module in modules
            for child in module.children
        ):
            continue

        target = _find_business_function(source_module, interface_fn, modules)
        if target is None:
            continue
        target_module, business_fn = target

        # 步骤 5 保险的「归并前」快照
        before_total, before_parents = _point_parents(modules)

        # 保存回滚现场
        original_source_children = list(source_module.children)
        old_business_api = business_fn.api_info
        old_business_children = list(business_fn.children)
        old_business_moved = business_fn.moved_from_module_id
        migrated = target_module is not source_module

        # 步骤 3：D7 跨模块迁移（功能整体位移：接口型功能 + 其功能点一起走）
        if migrated:
            source_module.children = [
                child for child in source_module.children if child is not interface_fn
            ]
            target_module.children.append(interface_fn)

        # 步骤 4：同模块内归并
        business_fn.api_info = _merge_api_info(
            business_fn.api_info, interface_fn.api_info
        )
        existing_point_names = {point.name for point in business_fn.children}
        for point in interface_fn.children:
            if point.name in existing_point_names:
                continue
            business_fn.children.append(point)
            existing_point_names.add(point.name)
        # 从候选树移除接口型功能节点（「归并成一条」）
        current_module = target_module if migrated else source_module
        current_module.children = [
            child for child in current_module.children if child is not interface_fn
        ]
        if migrated and business_fn.moved_from_module_id is None:
            # 仅候选树内存留痕（原模块名）；DB 落库不在 T287（见 CandidateNode 注释）
            business_fn.moved_from_module_id = source_module.name

        # 步骤 5：落地前最后一道保险
        after_total, after_parents = _point_parents(modules)
        ok = after_total == before_total
        if ok:
            for point_id, parent_before in before_parents.items():
                parent_after = after_parents.get(point_id)
                if parent_after is None:
                    ok = False
                    break
                if parent_after is parent_before:
                    continue
                # 允许：接口型功能的功能点挂到被归并的业务功能下（接口型功能被并入 / 改名）
                if parent_before is interface_fn and parent_after is business_fn:
                    continue
                ok = False
                break

        if not ok:
            # 整对回滚，不归并
            if migrated:
                target_module.children = [
                    child for child in target_module.children if child is not interface_fn
                ]
            source_module.children = original_source_children
            business_fn.api_info = old_business_api
            business_fn.children = old_business_children
            business_fn.moved_from_module_id = old_business_moved

    return modules


# ---------------------------------------------------------------- 17 期 T288：疑似跳转标记（D9）


def _is_blank(value: str | None) -> bool:
    return not (value or "").strip()


def _looks_like_suspected_jump(node: CandidateNode) -> bool:
    """疑似跳转兜底的三条件（**极窄 · 缺一不标**，spec §3.4）：

    1. `expected_results` 以「跳转至 / 跳转到 / 进入」开头；
    2. `description` / `function_desc` / `api_info` **全空**；
    3. **无任何功能点**。
    """
    if node.entity_type != "function":
        return False
    expected = (node.expected_results or "").strip()
    if not expected.startswith(SUSPECTED_JUMP_EXPECTED_PREFIXES):
        return False
    if not (
        _is_blank(node.description)
        and _is_blank(node.function_desc)
        and _is_blank(node.api_info)
    ):
        return False
    if node.children:
        return False
    return True


def mark_suspected_jumps(modules: list[CandidateNode]) -> list[CandidateNode]:
    """17 期 T288（D9）：疑似跳转兜底——只给 `rationale` 加 `【疑似跳转】` 前缀。

    - **不加列、不进契约、不自动归并 / 不丢弃**：候选照常返回给用户；
    - 模型原文保留在前缀后面；超长仍按 `MAX_RATIONALE_LEN` 截断（前缀优先保留）。
    """
    for module in modules:
        for function in module.children:
            if function.entity_type != "function":
                continue
            if not _looks_like_suspected_jump(function):
                continue
            original = function.rationale or ""
            if original.startswith(SUSPECTED_JUMP_PREFIX):
                continue
            function.rationale = f"{SUSPECTED_JUMP_PREFIX}{original}"[:MAX_RATIONALE_LEN]
    return modules


# ---------------------------------------------------------------- 18 期 T300：跳转预期下沉（AC-513）

# 模块级 expected_results 拆句分隔符：中文分号 / 英文分号 / 换行。
_JUMP_EXPECTATION_SPLIT_RE = re.compile(r"[；;\r\n]+")
# 「进入/打开 … 界面/页面」型跳转句（「跳转」另行按子串判断）。
_ENTER_OPEN_PAGE_RE = re.compile(r"(进入|打开).*(界面|页面)")


def _is_jump_expectation(sentence: str) -> bool:
    """跳转句判据（R43）：含「跳转」或匹配「进入/打开…界面/页面」。"""
    return "跳转" in sentence or bool(_ENTER_OPEN_PAGE_RE.search(sentence))


def _append_unique_lines(existing: str | None, additions: Sequence[str]) -> str | None:
    """把 `additions` 逐行追加到 `existing`（换行分隔、按行去重、保留原有内容）。"""
    original = existing or ""
    existing_normalized = {
        line.strip() for line in original.splitlines() if line.strip()
    }
    new_lines: list[str] = []
    for line in additions:
        text = line.strip()
        if not text or text in existing_normalized:
            continue
        new_lines.append(text)
        existing_normalized.add(text)
    if not new_lines:
        return existing
    if original.strip():
        base = original.rstrip("\n")
        return f"{base}\n" + "\n".join(new_lines)
    return "\n".join(new_lines)


def sink_jump_expectations(modules: list[CandidateNode]) -> list[CandidateNode]:
    """18 期 T300 / AC-513：模块级跳转预期下沉（**模型主判（模板规则 10）+ 代码兜底**）。

    定位（R43/R44）：模型按推导模板规则 10 主判跳转归属，并把「跳转至…」写进
    `expected_results`；本函数**只在模型把跳转句留在模块级时做确定性兜底**，
    不是代码主逻辑，也**不调用模型、不查库、不引用已入库基线功能 id**。

    落点：`derive.py` 后处理（归并 / 疑似跳转之后），作用于
    **候选树同模块的全部候选功能**（`module.children` 里的 function 节点）。

    规则：
    1. 模块级 `expected_results` 按 `；` / `;` / 换行拆句；
    2. 跳转句 = 含「跳转」或匹配「进入/打开…界面/页面」；
    3. 跳转句换行追加到本模块**全部候选功能**的 `expected_results`
       （逐行去重，保留原有内容，如「登录成功，进入系统。」）；
    4. 非跳转句留在模块级；模块级 `expected_results` 保留不清空
       （拆分后仅剩跳转句时**原样保留**）；
    5. 无关模块（无跳转句 / 无候选功能）**逐字不变**；不创建独立跳转功能。
    """
    for module in modules:
        raw_expected = module.expected_results
        if not raw_expected or not raw_expected.strip():
            continue
        sentences = [
            part.strip()
            for part in _JUMP_EXPECTATION_SPLIT_RE.split(raw_expected)
            if part.strip()
        ]
        if not sentences:
            continue
        jump_sentences: list[str] = []
        non_jump_sentences: list[str] = []
        seen_jump: set[str] = set()
        for sentence in sentences:
            if _is_jump_expectation(sentence):
                if sentence not in seen_jump:
                    jump_sentences.append(sentence)
                    seen_jump.add(sentence)
            else:
                non_jump_sentences.append(sentence)
        if not jump_sentences:
            # 无关模块：整个模块逐字不变（负例）。
            continue
        functions = [
            child for child in module.children if child.entity_type == "function"
        ]
        if not functions:
            # 没有候选功能可承接：模块级保持原样，不清空。
            continue
        for function in functions:
            function.expected_results = _append_unique_lines(
                function.expected_results, jump_sentences
            )
        if non_jump_sentences:
            # 非跳转句留模块级；模块级永不置空。
            module.expected_results = "；".join(non_jump_sentences)
        # else：拆分后仅剩跳转句 → 模块级原样保留（不清空）。
    return modules


def _notify(
    on_chapter: Callable[[ChapterProgress], None] | None,
    progress: ChapterProgress,
) -> None:
    """调用进度回调。**没传回调就什么都不做**——行为与从前逐字节一致。"""
    if on_chapter is not None:
        on_chapter(progress)


def _tree_size(tree: _MergedTree) -> tuple[int, int, int]:
    """合并树的当前规模：模块数 / 功能数 / 功能点数。**只读，不改树。**

    12.9 期用来算「本章新增了几个」：合并前后各取一次，差值就是增量。
    `_MergedTree.add()` 的合并语义（同名只留一条、只补空缺）**完全不受影响**。
    """
    modules = len(tree.modules)
    functions = 0
    points = 0
    for module in tree.modules.values():
        functions += len(module.children)
        for function in module.children:
            points += len(function.children)
    return modules, functions, points


def run_derive(
    *,
    provider: LLMProvider,
    template: PromptTemplate,
    document_name: str,
    version_no: int,
    chapters: list[dict],
    existing_brief: str,
    max_chars: int | None = None,
    on_chapter: Callable[[ChapterProgress], None] | None = None,
) -> DeriveResult:
    """逐章节调用模型并合并候选。

    - `char_count == 0` 的章节**不调模型**，记 `empty_content`；
    - 模型返回 `{"modules": []}` 不算失败，记 `no_structured_content`；
    - 坏 JSON / 根结构不对（`LLMOutputInvalid`）→ **单章重试 1 次**；
      仍失败记 `llm_output_invalid` 并继续后续章节（18 期 T299a / AC-511 / AC-512）；
    - **仅当所有已尝试章节都没有产出**（或 provider 调用异常）才整次失败；
    - provider 异常（超时 / 鉴权 / 限流）**不重试**，直接向上抛。

    **12.9 期**：`on_chapter` 是**可选**的进度回调，每章处理完调用一次
    （空章节 / 无结构化内容的章节**也**调用，带 `skipped_reason`）。
    不传时行为与从前**逐字节一致**——这是 AC-272 的保证。

    回调**只传数据、不传 `session`**：引擎保持纯函数，
    进度往哪存是调用方的事（对齐 `incremental/engine.py` / `test_points/engine.py`
    的既有范式）。
    """
    flat = flatten_chapters(chapters)
    tree = _MergedTree()
    skipped: list[dict] = []
    processed = 0
    total = len(flat)
    # 19 期 T317（AC-531 / S7）：本次推导是否有任一章的跨章上下文被预算截断
    context_truncated = False

    for position, chapter in enumerate(flat, start=1):
        content = chapter.get("content") or ""
        if not chapter.get("char_count") or not content.strip():
            skipped.append(
                {"chapter_id": chapter["id"], "reason": EMPTY_CHAPTER_REASON}
            )
            _notify(
                on_chapter,
                ChapterProgress(
                    index=position,
                    total=total,
                    title=chapter.get("title") or "",
                    level=chapter.get("level") or 1,
                    new_modules=0,
                    new_functions=0,
                    new_points=0,
                    skipped_reason=EMPTY_CHAPTER_REASON,
                ),
            )
            continue

        prompt, chapter_context_truncated = _build_user_prompt(
            template,
            document_name=document_name,
            version_no=version_no,
            existing_brief=existing_brief,
            chapter_title=chapter["title"],
            chapter_content=content,
            max_chars=max_chars,
            # 19 期 T317（AC-531）：相邻章标题 + 已产出的完整三层功能列表（逐章滚动）
            prev_chapter_title=(
                flat[position - 2].get("title") if position > 1 else None
            ),
            next_chapter_title=(
                flat[position].get("title") if position < total else None
            ),
            produced_structure=_produced_structure(tree),
        )
        context_truncated = context_truncated or chapter_context_truncated
        request = LLMRequest(
            system=template.system_prompt,
            user=prompt,
            # 19 期 T316b（AC-541 / D13 / R49）：推导每章显式 `temperature=0`（可复现）。
            # 单章坏 JSON 的重试**复用同一个 request 对象**（R36）——重试也是 0。
            temperature=DERIVE_TEMPERATURE,
        )
        # provider 异常（超时 / 鉴权 / 限流 / 网络）**不重试**：只有 parse_modules
        # 抛出的 `LLMOutputInvalid`（JSON / 根结构错误）才进入下面的单章重试。
        response = provider.chat(request)
        processed += 1
        try:
            modules = parse_modules(response.content)
        except LLMOutputInvalid:
            # 18 期 T299a / AC-511：单章坏 JSON / 根结构错 → 同一章重试 1 次。
            # 仅捕获解析异常；重试调用的 provider 异常照旧向上抛（不吞、不再重试）。
            retry_response = provider.chat(request)
            try:
                modules = parse_modules(retry_response.content)
            except LLMOutputInvalid:
                # AC-512：重试仍坏 → 记 skipped_chapters（reason=llm_output_invalid）
                # 并继续处理后续章节；不整次回滚、不丢已产出候选。
                skipped.append(
                    {
                        "chapter_id": chapter["id"],
                        "reason": LLM_OUTPUT_INVALID_REASON,
                    }
                )
                _notify(
                    on_chapter,
                    ChapterProgress(
                        index=position,
                        total=total,
                        title=chapter.get("title") or "",
                        level=chapter.get("level") or 1,
                        new_modules=0,
                        new_functions=0,
                        new_points=0,
                        skipped_reason=LLM_OUTPUT_INVALID_REASON,
                    ),
                )
                continue
        if not modules:
            skipped.append(
                {"chapter_id": chapter["id"], "reason": NO_STRUCTURE_REASON}
            )
            _notify(
                on_chapter,
                ChapterProgress(
                    index=position,
                    total=total,
                    title=chapter.get("title") or "",
                    level=chapter.get("level") or 1,
                    new_modules=0,
                    new_functions=0,
                    new_points=0,
                    skipped_reason=NO_STRUCTURE_REASON,
                ),
            )
            continue

        before = _tree_size(tree)
        tree.add(
            modules,
            chapter_id=chapter["id"],
            chapter_title=chapter["title"],
        )
        after = _tree_size(tree)
        _notify(
            on_chapter,
            ChapterProgress(
                index=position,
                total=total,
                title=chapter.get("title") or "",
                level=chapter.get("level") or 1,
                new_modules=after[0] - before[0],
                new_functions=after[1] - before[1],
                new_points=after[2] - before[2],
                skipped_reason=None,
            ),
        )

    # AC-512：「仅全无产出 / provider 故障失败」——有章节因坏输出被跳过，
    # 且整轮没有产出任何有效模块 → 整次失败（保持旧口径：单章文档坏 JSON 仍 502）。
    has_invalid_output = any(
        item.get("reason") == LLM_OUTPUT_INVALID_REASON for item in skipped
    )
    if has_invalid_output and not tree.modules:
        raise LLMOutputInvalid("模型返回不是合法的推导结果")

    # 17 期 T287：跨章节合并后做同域归并（兜底）；模板规则 13 仍是主路径。
    modules = merge_same_domain_functions(tree.to_list())
    # 17 期 T288（D9）：归并后处理——疑似跳转只给 rationale 加前缀（不自动归并 / 不丢弃）
    modules = mark_suspected_jumps(modules)
    # 18 期 T300（AC-513）：模型主判（模板规则 10）+ 代码兜底——模块级跳转预期
    # 下沉到同模块全部候选功能（不查库、不引用已入库基线功能 id）。
    modules = sink_jump_expectations(modules)
    return DeriveResult(
        chapter_count=len(flat),
        processed_count=processed,
        skipped_chapters=skipped,
        modules=modules,
        context_truncated=context_truncated,
    )


__all__ = [
    "CONTEXT_BUDGET_RATIO",
    "CandidateNode",
    "ChapterProgress",
    "DERIVE_TEMPERATURE",
    "DOMAIN_ALIAS",
    "DeriveResult",
    "EMPTY_CHAPTER_REASON",
    "LLM_OUTPUT_INVALID_REASON",
    "NO_STRUCTURE_REASON",
    "SUSPECTED_JUMP_PREFIX",
    "TYPE_SUFFIXES",
    "build_user_prompt",
    "flatten_chapters",
    "is_interface_function",
    "mark_suspected_jumps",
    "merge_same_domain_functions",
    "normalize_name",
    "parse_modules",
    "render_existing_brief",
    "run_derive",
    "sink_jump_expectations",
]
