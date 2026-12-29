"""新增类实体的 **AI 语义补全**（15.5 期 T256.2 · spec §3.7 · AC-426 / AC-427）。

**为什么要有它**

15.5 期之前，新增类实体只有「名字 + 理由」两样东西：
`/file/recycle/list` 这样一条接口，用户看不懂它到底是干什么的；
草稿的 `description` **完全为空**（spec F9）。
本模块给这些实体补一句**人话**（「分页查询回收站文件列表，返回文件列表与总数」），
写进 `context_text.ai_description`，并由 `materialize_new_drafts`
回填到草稿的 `description`。

**每批只调 1 次（不是逐条调）**

100 个实体逐条调 = +100 次调用，必超时。
所以把所有待补全实体**编号成一个清单**，一次调用要求返回
`[{"index": 0, "description": "..."}, ...]`。

**全护栏 + 不抛出**

模型输出**什么都不保证**：可能返回非数组、index 越界、描述不是字符串、
空字符串、重复 index，或干脆抛异常。本模块的处理原则：

| 情况 | 处理 |
|---|---|
| 调用抛异常 | 全部 `None` → 兜底文案，`ai_status='unavailable'` |
| 解析失败 / 不是数组 | 全部 `None` → 兜底文案 |
| `index` 越界 | **丢该条**（其余照常） |
| `index` 不是整数 | 丢该条 |
| `description` 不是字符串 / 空 | 该条 `None` |
| 重复 `index` | **第一条有效值胜出**（后一条丢弃） |
| 描述超长 | 截断到 `DESCRIPTION_MAX_LENGTH`（200 字） |

**任何异常都在这里吞掉并降级**——与「单实体失败不拖垮整轮」同构。
补全失败**绝不阻断匹配**（spec D7）。

**留痕**：复用同一次 `record_run(task_type='incremental_match')`——
**不新增 `task_type`**（否则要再改 `llm_run_logs` 的 CHECK，spec N7）。
调用次数由 `execute_match_run` 的「跑前基线 / 跑完相减」差值天然含进去。

**MockProvider 分流**：前缀 `[MATCH_SEMANTIC]`（`app/llm/mock.py` 里有同名
同值的字面量，一致性由 `tests/incremental/test_match_prompt.py` 的
parity 用例钉住）。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.llm.json_utils import strip_code_fence, strip_think_block
from app.llm.schemas import LLMRequest
from app.models.incremental import PromptTemplate

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------- 常量

# 前缀（`app/llm/mock.py` 里有同名同值的字面量，两边必须同步）。
MATCH_SEMANTIC_PREFIX = "[MATCH_SEMANTIC]"

# 描述长度上限（spec §3.7：≤ 200 字）。
DESCRIPTION_MAX_LENGTH = 200

# 补全失败时的**固定兜底文案**（spec §3.7 / D7：unavailable 时用它）。
FALLBACK_DESCRIPTION = "原文档未提供业务描述，建议人工核实"

# 接口路径正则（spec §3.7 触发条件）：`/file/share/create` 这种。
_INTERFACE_PATH_RE = re.compile(r"^/[A-Za-z0-9_\-{}/]+$")

# 表格末列里的**通用品类词**——它们是「变更类型 / 状态」这类列的值，
# **不是业务描述**（`接口名 | 方法 | 变更类型 | 说明` 表格的末列可能是
# `新增` / `修改` / `删除`）。
#
# **为什么要排除**：spec §3.7 的触发条件是「该行没有可用描述」。
# `新增` 有中文但**不描述这个接口是干什么用的**——拿它当「已有描述」
# 会让补全**不触发**，用户看到的还是「新增」这种废话。
_GENERIC_CELL_VALUES = frozenset(
    {
        "新增",
        "修改",
        "变更",
        "删除",
        "调整",
        "优化",
        "新增类",
        "修改类",
        "删除类",
        "变更类",
        "无",
        "是",
        "否",
        "n/a",
        "na",
        "-",
        "--",
    }
)

# 末列**至少要有这么长**才算「业务描述」。
#
# **为什么要有长度门槛**：业务描述通常是**一句话**（「分页查询回收站文件列表」）；
# 而**列名**（`变更类型` / `说明` / `用途`）与**品类词**（`新增`）都很短。
# 列举法（`_GENERIC_CELL_VALUES`）只能覆盖已知的品类词——
# 遇到没列举过的列名就漏了。长度门槛是**兜底**：短的**一律**不算描述。
#
# 6 字是拍的：**「变更类型」4 字被挡住**，「分页查询回收站」7 字放行。
CELL_DESCRIPTION_MIN_LENGTH = 6

# 单条上下文的入 Prompt 上限（防清单把 Prompt 撑爆）。
CONTEXT_PROMPT_LIMIT = 500

# 17 期（17-15 / AC-494）：**近义词表只做有限枚举**（偏差 4 已拍板）——
# 仅作 Prompt 里的可读提示辅助，**不做泛化、不作为丢弃判据**。
# 实际「丢弃」由原文校验 `validate_module_name` 承担（文档原文不出现 → 丢弃）；
# 18 期 T301 仍不沿用 `DOMAIN_ALIAS`、不新建第二套枚举/白名单。
NEAR_SYNONYM_HINTS: tuple[tuple[str, str], ...] = (
    ("分享", "共享"),
    ("登陆", "登录"),
    ("帐号", "账号"),
)

# ---------------------------------------------------------------- Prompt

# 语义补全的 System Prompt（**模块常量**，不进 `prompt_templates`）。
#
# **为什么不放数据库模板**：模板表里放的是「匹配助手」的 Prompt
# （讲的是 modify / depend / null 的判定），语义补全问的是另一个问题。
# 新增一条模板要**加一个迁移**（0041），而本期任务清单里没有这一项——
# 「改文案不用发版」的好处在这里让位给「本期范围可控」。
# 代价登记在 tasks.md §6。
#
# **15.6 期 T268.1（F-1）**：输出契约**加 `module_name`**——
# 模型在补描述时**顺带**说出这个实体的归属模块（**同一次调用，不增加调用次数**）。
#
# ⚠️ **这条常量与迁移 `0041` 里那份逐字副本必须一致**（AC-454 的防漂移钉子）——
# 迁移是**历史快照**，不许 import 别的迁移（改模块常量会连带改历史迁移）。
# → **T269** 会把「加 `module_name` 后的正文」升版迁进 `prompt_templates`。
MATCH_SEMANTIC_SYSTEM_PROMPT = """[MATCH_SEMANTIC] 你是需求语义补全助手。给定一批新需求实体和它们的原文上下文，为每个实体补一句**业务用途**说明。

要求：
- 只描述这个实体**是干什么用的**（业务语义），不要复述原文、不要输出接口路径、不要输出字段名；
- 每条说明**一句话**，不超过 200 字；
- 原文里**没有**业务信息时（只有路径、只有表头、只有编号），description 留空字符串；
- **归属模块**：能判断出这个实体属于哪个业务模块时，在 module_name 里给出模块名；**判断不出就留空**，不要硬凑；
- 只输出 JSON 数组，不要输出任何其他内容。

输出格式：
[
  {"index": 0, "description": "这条实体的业务用途说明", "module_name": "这条实体归属的模块名"}
]"""


# 语义补全模板的**名字**（与迁移 `0041` 播种的一致）。
#
# **按名字取，不按 id**（与 `_load_match_template` 同款）：模板 id 是自增的，
# 迁移播种顺序一变就错；**名字是稳定契约**。
SEMANTIC_TEMPLATE_NAME = "增量分析·语义补全·防呆"


def load_semantic_template(session) -> str:
    """读**语义补全的 System Prompt**（G-2 · 15.6 期 T269）。

    **读侧口径**（与 `service._load_match_template` 同款）：
    `task_type='incremental'` + `name='增量分析·语义补全·防呆'` + `status='active'`。

    **缺失 / 停用 → 回落模块常量 + 记 warning，**绝不抛异常****——
    与 `load_diffusion_config` / `load_upstream_config` 同一约定：
    **Prompt 是「锦上添花」，不是「业务必需」**——
    补全失败本来就该**降级成兜底文案**（`ai_status='unavailable'`），
    **不能因为模板查不到就让整轮匹配 500**。

    **同名只有一行**：唯一键 `uk_ptemplates_type_name` = `(task_type, name)`
    → **同名不可能有多行**；`version_no` 的真实语义是**就地自增**
    （`template_service.update_template` 改正文时 `version_no += 1`，**不新增行**）。

    → **排序（`version_no` 降序）只是无害的兜底**：
    万一将来表结构放开了这个约束，它保证**读到的是最新改过的那条**。
    """
    from sqlalchemy import select

    row = session.scalar(
        select(PromptTemplate)
        .where(
            PromptTemplate.task_type == "incremental",
            PromptTemplate.name == SEMANTIC_TEMPLATE_NAME,
            PromptTemplate.status == "active",
        )
        .order_by(PromptTemplate.version_no.desc(), PromptTemplate.id.desc())
    )
    if row is None:
        logger.warning(
            "语义补全模板不存在或已停用（%s）—— 回落模块常量",
            SEMANTIC_TEMPLATE_NAME,
        )
        return MATCH_SEMANTIC_SYSTEM_PROMPT
    return row.system_prompt


@dataclass(frozen=True)
class SemanticItem:
    """一条待补全的实体。

    `index` 是**清单里的序号**（模型靠它回填），
    `entity_name` 与 `raw_context` 是给模型看的上下文。
    """

    index: int
    entity_name: str
    raw_context: str


def build_semantic_prompt(
    items: list[SemanticItem],
    *,
    existing_module_names: Sequence[str] | None = None,
) -> str:
    """装配语义补全的 user prompt（**实体清单 + 输出契约**）。

    18 期 T301（AC-514）：定位=**模型主判断 + 代码兜底**。当传入
    `existing_module_names`（即使为空列表，表示「此轮按新口径约束」）时，
    保留清单段、只改标题与措辞，追加两段：
    - `## 基线已有模块名（仅供参考，不强制复用）`
    - `## 模块名用词约束`（按业务域判断归属 / 必须用需求文档原词 / 不得近义改写）

    **不传该参数 → 输出与改前逐字节一致**（既有纯函数用例零改动）。
    """
    lines = ["## 待补全实体"]
    for item in items:
        context = " ".join((item.raw_context or "").split())
        if len(context) > CONTEXT_PROMPT_LIMIT:
            context = f"{context[:CONTEXT_PROMPT_LIMIT]}…"
        lines.append(f"- index {item.index}：{item.entity_name}")
        if context:
            lines.append(f"  原文上下文：{context}")
    if existing_module_names is not None:
        names = [name for name in existing_module_names if name]
        lines.append("## 基线已有模块名（仅供参考，不强制复用）")
        if names:
            lines.extend(f"- {name}" for name in names)
        else:
            lines.append("- （无）")
        hints = "、".join(f"{left}≠{right}" for left, right in NEAR_SYNONYM_HINTS)
        lines.append("## 模块名用词约束")
        lines.append("- 按业务域判断归属：业务归属明确且与基线已有模块同域时才复用；")
        lines.append(
            "- 新业务领域或判断不确定时，module_name 留空或按需求文档原词新建，"
            "不得因名称相近硬挂已有模块；"
        )
        lines.append(f"- 必须使用需求文档原文里的原词，不得近义改写（如：{hints}）；")
        lines.append("- 文档原文里没有对应模块原词时，module_name 留空字符串，不要硬凑。")
    lines.append(
        '## 输出要求\n只输出 JSON 数组，元素形如 '
        '{"index": 0, "description": "...", "module_name": "..."}；'
        "index 用上面给出的编号；没有业务信息时 description 留空字符串；"
        "判断不出归属模块时 module_name 留空字符串。"
    )
    return "\n".join(lines)


# ---------------------------------------------------------------- 触发判定


def _has_chinese(text: str) -> bool:
    """文本里有没有中文（用来判「有没有可用描述」）。"""
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def table_row_description(excerpt: str) -> str:
    """取表格行的**末列**文本（表格里「用途 / 说明」通常在最后一列）。

    没有 `|` → 返回空串（不是表格行）。
    """
    if "|" not in (excerpt or ""):
        return ""
    cells = (excerpt or "").split("|")
    # 末列常带一个尾随空段（`a | b |` 的末段是空）——去掉它再取末列。
    while cells and not cells[-1].strip():
        cells.pop()
    if not cells:
        return ""
    return cells[-1].strip()


def has_usable_description(entity_name: str, excerpt: str) -> bool:
    """这条实体**自带**可用描述吗（有就别让模型重复劳动）。

    | 形态 | 判据 |
    |---|---|
    | 表格行（有 `|`） | 末列有中文**且不是通用品类词** → 有描述 |
    | 普通文本 | 摘录里有中文 → 有描述 |
    | 接口路径 | 名称**全 ASCII** → **永远没有**描述 → 需要补全 |
    """
    if "|" in (excerpt or ""):
        cell = table_row_description(excerpt)
        if cell.lower() in _GENERIC_CELL_VALUES:
            return False
        # **长度门槛**：短的末列（列名 / 品类词）不算业务描述
        if len(cell) < CELL_DESCRIPTION_MIN_LENGTH:
            return False
        return _has_chinese(cell)
    if _INTERFACE_PATH_RE.match((entity_name or "").strip()):
        return False
    return _has_chinese(excerpt or "")


def should_complete(entity_name: str, excerpt: str) -> bool:
    """这条新增类实体**要不要**做语义补全？

    17 期 T290（17-15 / AC-493）：**新增类实体全量进补全清单**——
    只要实体名非空就补全（不再只认接口路径 / 表格行；推翻 16 期 N1：
    补全本来就是**整批 1 次调用**，放宽只增 item 数、不增调用次数）。

    `excerpt` 保留在签名里只为兼容既有调用方（判据不再依赖它）。
    """
    name = (entity_name or "").strip()
    return bool(name)


# ---------------------------------------------------------------- 解析护栏


def _parse_semantic_payload(content: str) -> list | None:
    """把模型输出解析成数组（**失败返回 `None`**）。

    `parse_llm_json` 的兜底是「取第一个 `{` 到最后一个 `}`」——
    那是为**对象**设计的；本模块的根是**数组**（`[{...}, {...}]`），
    所以这里**自己剥围栏 / 剥思考块后 `json.loads`**。
    """
    if not isinstance(content, str):
        return None
    text = strip_code_fence(strip_think_block(content.strip())).strip()
    try:
        payload = json.loads(text)
    except ValueError:
        return None
    return payload if isinstance(payload, list) else None


def _normalize_description(value: object) -> str | None:
    """把模型给的描述收敛成「非空字符串 / `None`」。

    - 不是字符串 → `None`（模型给了数字 / 对象 / 列表都不认）；
    - 去空白后为空 → `None`（原文没信息时模型会留空）；
    - 超长 → 截断到 `DESCRIPTION_MAX_LENGTH`。
    """
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text:
        return None
    if len(text) > DESCRIPTION_MAX_LENGTH:
        text = text[:DESCRIPTION_MAX_LENGTH]
    return text


def _normalize_module_name(value: object) -> str | None:
    """把模型给的**模块名**收敛成「非空字符串 / `None`」。

    **15.6 期 T268.1（F-1）**：`module_name` **可缺省**——
    模型判断不出归属模块时**留空**（不硬凑旧模块，这是 15 期 T246 的老规矩）。

    - 不是字符串 → `None`（模型给了数字 / 对象 / 列表都不认）；
    - 去空白后为空 → `None`。
    """
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text or None


def validate_module_name(
    module_name: object,
    *,
    document_text: str,
    existing_module_names: Sequence[str] = (),
) -> str | None:
    """18 期 T301（AC-514）：模块名**原文校验 + 丢弃**（纯函数）。

    定位：**模型主判断 + 代码兜底**——模型负责按业务域判断归属，
    这里只做最后一道原文兜底校验。

    通过条件（仅原文出现）：
    1. 模型给的模块名必须在需求文档全文原文里出现过
       → 保留（**子串匹配 `name in document_text`**，沿用现口径，不改词边界）；
    2. **不再因「基线已有模块名」自动放行**——
       `existing_module_names` 仅为调用签名兼容保留，**不参与判定**；
    3. **不沿用 17 期 `DOMAIN_ALIAS`、不新建第二套枚举 / 白名单**；
    4. 否则 → **丢弃**（返回 `None`，落草稿时 `parent_module_name` 留空，交人工填）。

    **近义词表不参与判定**（`NEAR_SYNONYM_HINTS` 只做 Prompt 可读提示）：
    「共享」若不在原文（原文写「分享」）→ 由原文校验直接丢弃；
    它不会因为「分享/共享」在近义词表里而被放行。
    """
    name = _normalize_module_name(module_name)
    if name is None:
        return None
    if name in (document_text or ""):
        return name
    return None


def complete_details(
    *,
    provider,
    items: list[SemanticItem],
    system_prompt: str | None = None,
    existing_module_names: Sequence[str] | None = None,
) -> dict[int, dict[str, str | None]]:
    """批量补全语义描述**与归属模块**（**每批 1 次调用**）。

    返回 `{index: {"description": 描述或 None, "module_name": 模块名或 None}}`——
    **键覆盖全部传入的 `items`**：补全失败的条目两个值都是 `None`
    （调用方据此写兜底文案 + `ai_status='unavailable'`）。

    **15.6 期 T268.1（F-1）**：`module_name` 是**同一次调用的副产物**——
    模型在补描述时顺带说出归属模块，**不增加调用次数**。

    **绝不抛异常**：调用失败 / 解析失败 / 输出形状不对 → 全部降级。

    **15.6 期 T269（G-2）**：`system_prompt` 默认 **`None`** →
    **回落模块常量**（本函数是**纯函数**，不连库）。
    **生产路径**（读库里的模板正文）由 `service.execute_match_run` 用
    `load_semantic_template(session)` 显式取好再传进来——
    **这样既有 10 条纯函数用例零改动**（R19），
    而**改表即生效**（AC-453）走的是生产路径。
    """
    result: dict[int, dict[str, str | None]] = {
        item.index: {"description": None, "module_name": None} for item in items
    }
    if not items:
        return result

    effective_prompt = (
        MATCH_SEMANTIC_SYSTEM_PROMPT if system_prompt is None else system_prompt
    )
    prompt = build_semantic_prompt(
        items, existing_module_names=existing_module_names
    )
    try:
        response = provider.chat(
            LLMRequest(system=effective_prompt, user=prompt)
        )
    except Exception as exc:  # noqa: BLE001 - 补全失败不拖垮整轮
        logger.warning("语义补全调用失败（全部降级为兜底文案）：%s", exc)
        return result

    payload = _parse_semantic_payload(getattr(response, "content", "") or "")
    if payload is None:
        logger.warning("语义补全返回不是 JSON 数组（全部降级为兜底文案）")
        return result

    total = len(items)
    for entry in payload:
        if not isinstance(entry, dict):
            continue
        index = entry.get("index")
        # **index 必须是整数**（`bool` 是 `int` 的子类，要单独排除）
        if isinstance(index, bool) or not isinstance(index, int):
            continue
        if not (0 <= index < total):
            continue
        if index not in result or result[index]["description"] is not None:
            # 重复 index：**第一条有效值胜出**
            continue
        description = _normalize_description(entry.get("description"))
        if description is not None:
            result[index]["description"] = description
        # **模块名跟着同一条取**（模型可能在同一条里给了两个字段）
        result[index]["module_name"] = _normalize_module_name(entry.get("module_name"))
    return result


def complete_descriptions(
    *,
    provider,
    items: list[SemanticItem],
    system_prompt: str | None = None,
) -> dict[int, str | None]:
    """批量补全语义描述（**每批 1 次调用**）。

    返回 `{index: 描述或 None}`——**键覆盖全部传入的 `items`**：
    补全失败的条目是 `None`（调用方据此写兜底文案 + `ai_status='unavailable'`）。

    **15.6 期 T268.1**：本函数现在是 `complete_details` 的**薄包装**
    （只回 `description`）——**既有 10 条纯函数用例零改动**。

    **绝不抛异常**：调用失败 / 解析失败 / 输出形状不对 → 全部 `None`。
    """
    details = complete_details(
        provider=provider, items=items, system_prompt=system_prompt
    )
    return {index: value["description"] for index, value in details.items()}


__all__ = [
    "DESCRIPTION_MAX_LENGTH",
    "FALLBACK_DESCRIPTION",
    "MATCH_SEMANTIC_PREFIX",
    "MATCH_SEMANTIC_SYSTEM_PROMPT",
    "NEAR_SYNONYM_HINTS",
    "SEMANTIC_TEMPLATE_NAME",
    "SemanticItem",
    "build_semantic_prompt",
    "complete_details",
    "complete_descriptions",
    "validate_module_name",
    "has_usable_description",
    "load_semantic_template",
    "should_complete",
    "table_row_description",
]
