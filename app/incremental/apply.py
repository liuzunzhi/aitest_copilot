"""产出段引擎（第三期 · T80）。

把第二遍的裁决结果落成 04 的基线标签，并准备一份待审核快照。

四个入口按「先算 → 再删旧 → 再写新」串起来：

    targets = collect_labelable(decisions, conflicts)   # 纯函数，不碰库
    revision = resolve_revision(...)                    # 复用或新建 submitted
    clear_previous(...)                                 # 逻辑清除本分析上一轮标签
    result = write_labels(...)                          # 写 baseline_labels + 映射

红线（违反即返工）：

- 不物理删除任何标签行：重跑只把本分析上一轮的生效标签置 ``cleared``；
- 不写 ``unchanged`` 标签，也不处理 ``new`` 冲突（没有基线实体）；
- 不自动创建功能 / 功能点；
- 不自动批准快照，只建 / 复用 ``status='submitted'`` 的记录；
- 只调用 04 的既有方法（``clear_label`` / 模型），不改 ``app/baselines``。
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.baselines import service as baseline_service
from app.common.errors import (
    AppError,
    DuplicateLabel,
    LLMCallFailed,
    LLMOutputInvalid,
)
from app.llm.json_utils import parse_llm_json
from app.llm.schemas import LLMRequest
from app.models.baseline import (
    BaselineFeaturePoint,
    BaselineFunction,
    BaselineLabel,
    BaselineModule,
    BaselineRevision,
)
from app.models.incremental import (
    APPLIED_LABEL_TYPES,
    IncrementalAnalysis,
    IncrementalLabel,
)
from app.models.user import User

# 重跑产出时旧标签的清除原因，与 spec-phase3 §5.4 一致
CLEAR_REASON = "misjudged"


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@dataclass(frozen=True)
class LabelableTarget:
    """一条可落标签的目标。

    `source` 记录它来自裁决还是冲突，方便排查；`source_id` 是对应行 id
    （第二遍引擎的待落库对象没有 id，此时为 None）。
    """

    target_type: str
    target_id: int
    target_name: str
    label_type: str
    source: str
    source_id: int | None = None


@dataclass
class WriteResult:
    """一次写标签的结果。`skipped_missing` 用于回填 ``apply_stats``。"""

    labels: list[BaselineLabel] = field(default_factory=list)
    skipped_missing: list[LabelableTarget] = field(default_factory=list)

    @property
    def label_count(self) -> int:
        return len(self.labels)


# ------------------------------------------------------------ T303a 字段级回写
#
# 18 期 B1=C：apply 时聚合 1 次模型抽取四字段，代码只做白名单校验、归一化
# 比较、事务与审计。**不重试、不按行循环**（R42）。

WRITEBACK_FIELDS = (
    "constraints",
    "expected_results",
    "function_desc",
    "api_info",
)
_WRITEBACK_FIELD_SET = frozenset(WRITEBACK_FIELDS)
_WRITEBACK_FIELD_MAX_LENGTH = 500

# 前缀与语义补全共享 `[MATCH_SEMANTIC]`：MockProvider 对未知前缀会回落到
# 「第一遍结论」默认响应，导致旧端点用例在接入 provider 后整批失败。
# 这里用同一前缀 + `[MATCH_WRITEBACK]` 子标记，真实模型看到的仍是完整的
# 回写抽取提示，Mock 默认响应 `[]` 合法表示「本次无可回写字段」。
WRITEBACK_SYSTEM_PREFIX = "[MATCH_SEMANTIC] [MATCH_WRITEBACK]"

# 19 期 T307：四字段统一「保留原值 + 换行追加 + 逐行去重」——
# 不再有「整段覆盖」语义，所以只剩这一个原因。
WRITEBACK_REASON_CONFLICT = "append_conflict"

# ------------------------------------------------------------ T306 语义校验
#
# `api_info` 的四段结构（接口路径 / 请求方式 / 请求数据 / 返回数据）是
# **抽取契约与校验判据的同一处定义**（19 期 F2）：
#   - `API_INFO_SEGMENTS` 喂给 `WRITEBACK_SYSTEM_PROMPT` → 模型知道要输出什么；
#   - 同一组段名喂给 `_is_api_info_block` → 代码判定「是不是这个结构」。
# 两处分开写就会出现「模型自由输出 → 校验大面积不过 → 整批 409 不可用」。
API_INFO_SEGMENTS: tuple[str, ...] = (
    "接口路径",
    "请求方式",
    "请求数据",
    "返回数据",
)

# 各段的示例值（只进 prompt，不参与判定）。
_API_INFO_SEGMENT_EXAMPLES: dict[str, str] = {
    "接口路径": "/api/user/login",
    "请求方式": "POST",
    "请求数据": "username、password",
    "返回数据": "code、data",
}

# prompt 里那段「四段结构」正文——由上面的常量生成，与判据同源。
_API_INFO_CONTRACT_LINES: str = "\n".join(
    f"  {segment}：{_API_INFO_SEGMENT_EXAMPLES[segment]}"
    for segment in API_INFO_SEGMENTS
)

WRITEBACK_SYSTEM_PROMPT = f"""{WRITEBACK_SYSTEM_PREFIX} 你是需求变更字段回写抽取助手。给定一批本次【应用变更】的目标实体、原文上下文、diff 增删行与目标当前四字段，抽取本次变更确实需要写回基线的字段。

要求：
- 只允许输出以下四个字段：constraints（约束条件）、expected_results（预期结果）、function_desc（功能描述）、api_info（接口信息）；
- **只输出本次变更确实涉及的字段**；未涉及的字段不要输出，不要整条覆盖；不要输出 description / ui_elements / name 等其他字段；
- 字段值必须是非空字符串；不要把现有值原样抄回来凑数；
- 不要修改目标类型与 id，只能使用输入清单中出现的 target_type / target_id；
- **api_info 必须是「接口信息四段结构」：四段各占一行、顺序不限，但四段必须齐全**，格式逐字如下：
{_API_INFO_CONTRACT_LINES}
  四段之外不要写任何其它文字（不要写说明、不要写 Markdown 代码块）；**约束类句子不要写进 api_info**（如「登录失败响应应包含剩余失败次数」这类句子应写进 constraints）；
- 只输出 JSON 数组，不要输出任何解释或 Markdown；没有可回写字段时输出空数组 []。

输出格式：
[
  {{"target_type": "function", "target_id": 1, "fields": {{"constraints": "字段内容"}}}}
]"""


class MatchWritebackConflict(AppError):
    """回写内容与现有内容不同，未确认前整批不写（409）。"""

    status_code = 409
    code = "MATCH_WRITEBACK_CONFLICT"


class MatchWritebackFieldMismatch(AppError):
    """回写字段语义校验不过（`api_info` 不是四段结构），整批不写（409）。

    **与 `MATCH_WRITEBACK_CONFLICT` 是两回事**：那条是「内容与现有值不同，
    确认后可追加」；这条是「内容根本不是这个字段该有的结构」——没有可追加
    的语义，确认多少次都没用，所以**不给二次确认**（前端呈单列说明块）。
    """

    status_code = 409
    code = "MATCH_WRITEBACK_FIELD_MISMATCH"


# 语义校验不过时的原因文案（直接进 409 detail，前端单列说明块展示）。
# **用中文整句而不是机器码**：这条原因是「结构不对」的完整解释，
# 不是一个可枚举的小集合，前端不需要再维护一张映射表。
WRITEBACK_REASON_FIELD_MISMATCH = (
    "接口信息必须是四段结构（接口路径 / 请求方式 / 请求数据 / 返回数据），"
    "本次抽取的内容不是该结构"
)

# 一行里的「段名 + 分隔符」：
# - 段名**由 `API_INFO_SEGMENTS` 生成**（与抽取契约同源，改一处两处一起变）；
# - 分隔符容忍全角冒号 / 半角冒号 / 全角等号 / 半角等号。
_API_INFO_LABEL_RE = re.compile(
    rf"(?P<label>{'|'.join(API_INFO_SEGMENTS)})\s*[：:=＝]"
)

# 行首允许的项目符号 / 序号前缀（模型常加 `-` / `1.` / `•`）。
_API_INFO_LINE_PREFIX_RE = re.compile(r"(?:[-*•]|\d+[.、)])$")


def _is_api_info_block(text: str | None) -> bool:
    """判断一段文本是不是 `api_info` 的四段结构（纯函数、零模型调用）。

    判据（与 `WRITEBACK_SYSTEM_PROMPT` 里的抽取契约同源 —— spec §3.2 F2）：
    - **四段齐全**：接口路径 / 请求方式 / 请求数据 / 返回数据 各出现一次，
      缺一不可；
    - **容忍顺序**：四段的先后次序不限；
    - **容忍全半角标点**：段名后的分隔符可以是 `：` / `:` / `＝` / `=`；
    - **四段之外不许有别的文字**：约束类句子（如「登录失败响应应包含剩余
      失败次数」）不是四段结构，因此被判否。

    **只判结构，不判语义**（验证约定 §8：模型负责语义判断与内容生成，
    代码只做边界校验与兜底）。任何一条不满足 → 判否 → 调用方整批 409
    不写（见 `MatchWritebackFieldMismatch`）。
    """
    if not text or not str(text).strip():
        return False
    normalized = str(text).replace("\r\n", "\n").replace("\r", "\n")
    labels: list[str] = []
    for raw_line in normalized.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        matches = list(_API_INFO_LABEL_RE.finditer(line))
        if not matches:
            # 段外文字（约束类句子 / 说明文字）→ 不是四段结构
            return False
        head = line[: matches[0].start()].strip()
        if head and not _API_INFO_LINE_PREFIX_RE.fullmatch(head):
            # 段名之前还有别的字 → 不是四段结构
            return False
        for index, match in enumerate(matches):
            label = match.group("label")
            if label in labels:
                # 同段重复 → 结构不唯一，判否
                return False
            tail = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(line)
            )
            value = line[match.end() : tail].strip().strip("；;，,、").strip()
            if not value:
                # 段内容为空 → 四段不齐全，判否
                return False
            labels.append(label)
    return sorted(labels) == sorted(API_INFO_SEGMENTS)


# 字段级语义校验规则：**只对 `api_info` 有结构判据**（D4 / D5）。
# 其余三个字段是自由文本，代码不做语义主判（验证约定 §8：模型负责语义
# 判断与内容生成，代码只做边界校验与兜底）。
WRITEBACK_SEMANTIC_RULES: dict[str, Callable[[str], bool]] = {
    "api_info": _is_api_info_block,
}


def find_writeback_field_mismatches(
    extracted: dict[tuple[str, int], dict[str, str]],
) -> list[dict]:
    """逐 target 逐字段做语义校验，返回被拦明细（空列表 = 全部通过）。

    **只校验本次抽取出来的待写值**（存量值不校验 —— 存量自由文本不该被
    本期规则打回，D5 ③）。明细三键：`field`（被拦字段）/ `reason`（原因，
    中文）/ `text`（原句），前端按单列说明块展示。
    """
    blocked: list[dict] = []
    for fields in extracted.values():
        for field_name in WRITEBACK_FIELDS:
            value = fields.get(field_name)
            if value is None:
                continue
            rule = WRITEBACK_SEMANTIC_RULES.get(field_name)
            if rule is None:
                continue
            if rule(value):
                continue
            blocked.append(
                {
                    "field": field_name,
                    "reason": WRITEBACK_REASON_FIELD_MISMATCH,
                    "text": value,
                }
            )
    return blocked


# 19 期 T307：`MATCH_WRITEBACK_CONFIRM_REQUIRED` **退役**（不再抛出）——
# 四字段都是「保留原值 + 追加」，没有「覆盖确认」这种语义，冲突一律走
# `MATCH_WRITEBACK_CONFLICT`（确认后追加）。


@dataclass(frozen=True)
class WritebackFieldPlan:
    field: str
    action: str
    existing: str
    incoming: str
    final: str | None = None
    reason: str | None = None
    truncated: bool = False


def _clip_keep_original(
    existing_text: str, appended_lines: list[str]
) -> tuple[str, bool]:
    """500 截断**保原值优先**：原值逐字保留，只从追加部分尾部截。

    返回 ``(final, truncated)``；``truncated=True`` 表示追加内容被截过
    （字段名进 `writeback_truncated_fields`，AC-540）。

    - 原值一条都不动（`existing_text` 逐字进结果，连换行都不重新排版）；
    - 超限时只从 `appended_text` 的尾部切；
    - 原值本身已占满 500 → 追加内容整段丢弃（原值仍逐字保留）。
    """
    appended_text = "\n".join(appended_lines)
    if not appended_text:
        return existing_text, False
    if existing_text:
        separator = "" if existing_text.endswith("\n") else "\n"
        prefix = f"{existing_text}{separator}"
    else:
        prefix = ""
    combined = f"{prefix}{appended_text}"
    limit = _WRITEBACK_FIELD_MAX_LENGTH
    if len(combined) <= limit:
        return combined, False
    budget = limit - len(prefix)
    if budget <= 0:
        return existing_text, True
    return f"{prefix}{appended_text[:budget]}", True


def normalize_writeback_lines(text: str | None) -> list[str]:
    """归一化文本比较口径：CRLF→LF、逐行 trim、去空行、行内空白折叠。"""
    if not text:
        return []
    normalized = str(text).replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    for raw in normalized.split("\n"):
        line = raw.strip()
        if not line:
            continue
        lines.append(re.sub(r"[ \t\f\v]+", " ", line))
    return lines


def _ordered_unique(lines: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for line in lines:
        if line in seen:
            continue
        seen.add(line)
        result.append(line)
    return result


def plan_writeback_field(
    field: str,
    existing: str | None,
    incoming: str,
    *,
    confirmed: bool,
) -> WritebackFieldPlan:
    """单字段文本比较：空直写 / 相同去重 / 不同需 confirm；确认后追加。

    **四字段一视同仁**（19 期 T307 / D3）：`function_desc` 也走
    「保留原值 + 换行追加 + 逐行去重」——原值永不丢（R46）；500 截断
    保原值优先（`_clip_keep_original`）。
    """
    existing_text = existing or ""
    existing_lines = normalize_writeback_lines(existing_text)
    incoming_lines = _ordered_unique(normalize_writeback_lines(incoming))

    if not incoming_lines:
        return WritebackFieldPlan(field, "dedupe", existing_text, incoming)
    if not existing_lines:
        final, truncated = _clip_keep_original("", incoming_lines)
        return WritebackFieldPlan(
            field, "write", existing_text, incoming, final=final, truncated=truncated
        )
    if set(incoming_lines).issubset(set(existing_lines)):
        return WritebackFieldPlan(field, "dedupe", existing_text, incoming)
    if not confirmed:
        return WritebackFieldPlan(
            field,
            "confirm",
            existing_text,
            incoming,
            reason=WRITEBACK_REASON_CONFLICT,
        )

    seen = set(existing_lines)
    appended = [line for line in incoming_lines if line not in seen]
    if not appended:
        return WritebackFieldPlan(field, "dedupe", existing_text, incoming)
    final, truncated = _clip_keep_original(existing_text, appended)
    return WritebackFieldPlan(
        field, "write", existing_text, incoming, final=final, truncated=truncated
    )


def plan_writeback(
    targets: dict[tuple[str, int], BaselineFunction | BaselineFeaturePoint],
    extracted: dict[tuple[str, int], dict[str, str]],
    *,
    confirm: bool = False,
    confirm_fields: list[str] | None = None,
) -> tuple[
    dict[tuple[str, int], dict[str, str]],
    list[dict],
    list[str],
]:
    """把模型抽取结果与目标当前值比较，返回 (待写, 冲突, 被截断字段名)。

    T307 起**没有「待确认覆盖」这种冲突**：四字段一律「保留原值 + 追加」，
    不同且未确认 → `conflicts`（409 `MATCH_WRITEBACK_CONFLICT`，确认后追加）。
    被截断（超 500）的字段名进 `truncated_fields`（→ `writeback_truncated_fields`）。
    """
    confirm_set = set(confirm_fields or [])
    planned: dict[tuple[str, int], dict[str, str]] = {}
    conflicts: list[dict] = []
    truncated_fields: list[str] = []

    for key, fields in extracted.items():
        target = targets.get(key)
        if target is None:
            continue
        for field_name in WRITEBACK_FIELDS:
            if field_name not in fields:
                continue
            incoming = fields[field_name]
            existing = getattr(target, field_name) or ""
            confirmed = bool(confirm) and (
                not confirm_set or field_name in confirm_set
            )
            decision = plan_writeback_field(
                field_name, existing, incoming, confirmed=confirmed
            )
            if decision.action == "write" and decision.final is not None:
                planned.setdefault(key, {})[field_name] = decision.final
                if decision.truncated and field_name not in truncated_fields:
                    truncated_fields.append(field_name)
            elif decision.action == "confirm":
                conflicts.append(
                    {
                        "field": field_name,
                        "existing": decision.existing,
                        "incoming": decision.incoming,
                        "reason": decision.reason,
                    }
                )
    return planned, conflicts, truncated_fields


def extract_raw_context(context_text: str | None) -> str:
    """从 `context_text` JSON 信封里取 raw_context（读侧容错）。"""
    if not context_text:
        return ""
    try:
        payload = json.loads(context_text)
    except (TypeError, ValueError):
        return str(context_text)
    if isinstance(payload, dict):
        return str(payload.get("raw_context") or "")
    return str(context_text)


def extract_diff_added_removed(diff_excerpt: str | None) -> tuple[str, str]:
    """从 `diff_excerpt` JSON 里提取新增行 / 删除行文本。"""
    if not diff_excerpt:
        return "", ""
    try:
        payload = json.loads(diff_excerpt)
    except (TypeError, ValueError):
        return str(diff_excerpt), ""
    if not isinstance(payload, dict):
        return "", ""

    added: list[str] = []
    removed: list[str] = []
    hunks = payload.get("hunks")
    if isinstance(hunks, list):
        for hunk in hunks:
            if not isinstance(hunk, dict):
                continue
            kind = hunk.get("kind")
            lines = hunk.get("lines")
            if not isinstance(lines, list):
                continue
            if kind == "added":
                added.extend(str(line) for line in lines)
            elif kind == "removed":
                removed.extend(str(line) for line in lines)

    segments = payload.get("segments")
    if isinstance(segments, list):
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            kind = segment.get("kind")
            if kind in ("added", "changed"):
                added.append(str(segment.get("new_segment") or ""))
            if kind in ("removed", "changed"):
                removed.append(str(segment.get("old_segment") or ""))

    return "\n".join(line for line in added if line), "\n".join(
        line for line in removed if line
    )


def _coerce_target_id(value) -> int:
    if isinstance(value, bool):
        raise LLMOutputInvalid("回写抽取输出非法：target_id 不是整数")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    raise LLMOutputInvalid("回写抽取输出非法：target_id 不是整数")


def parse_writeback_output(
    content: str,
    *,
    requested_keys: set[tuple[str, int]],
) -> dict[tuple[str, int], dict[str, str]]:
    """校验模型抽取输出：根结构、目标白名单、四字段白名单、非空字符串。"""
    data = parse_llm_json(content)

    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict) and set(data) == {"items"}:
        if not isinstance(data["items"], list):
            raise LLMOutputInvalid("回写抽取输出非法：items 不是数组")
        entries = data["items"]
    elif isinstance(data, dict):
        entries = [data]
    else:
        raise LLMOutputInvalid("回写抽取输出非法：根结构不是对象或数组")

    result: dict[tuple[str, int], dict[str, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise LLMOutputInvalid("回写抽取输出非法：条目不是对象")
        keys = set(entry)
        if keys != {"target_type", "target_id", "fields"}:
            raise LLMOutputInvalid("回写抽取输出非法：条目字段不符合契约")
        target_type = entry.get("target_type")
        if target_type not in ("function", "feature_point"):
            raise LLMOutputInvalid("回写抽取输出非法：target_type 非法")
        target_id = _coerce_target_id(entry.get("target_id"))
        key = (str(target_type), target_id)
        if key not in requested_keys:
            raise LLMOutputInvalid("回写抽取输出非法：返回了未请求的目标")
        if key in result:
            raise LLMOutputInvalid("回写抽取输出非法：同一目标重复输出")

        fields = entry.get("fields")
        if not isinstance(fields, dict):
            raise LLMOutputInvalid("回写抽取输出非法：fields 不是对象")
        unknown = set(fields) - _WRITEBACK_FIELD_SET
        if unknown:
            raise LLMOutputInvalid("回写抽取输出非法：包含白名单外字段")

        cleaned: dict[str, str] = {}
        for field_name in WRITEBACK_FIELDS:
            if field_name not in fields:
                continue
            value = fields[field_name]
            if not isinstance(value, str) or not value.strip():
                raise LLMOutputInvalid("回写抽取输出非法：字段值不是非空字符串")
            cleaned[field_name] = value.strip()
        if cleaned:
            result[key] = cleaned
    return result


def extract_writeback_fields(
    provider,
    *,
    inputs: list[dict],
) -> dict[tuple[str, int], dict[str, str]]:
    """一次模型调用抽取四字段（≤1 次/apply、不重试、不按行循环）。"""
    requested_keys = {
        (str(item["target_type"]), int(item["target_id"])) for item in inputs
    }
    request = LLMRequest(
        system=WRITEBACK_SYSTEM_PROMPT,
        user=json.dumps(inputs, ensure_ascii=False),
        # 19 期 T316a（AC-541 / D13）：去掉显式 `temperature=0.0` —— 默认 `None` =
        # 不传该键（「仅推导链路显式传 0」），回写抽取请求体与改造前逐字节一致。
    )
    try:
        response = provider.chat(request)
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - 统一转成明确的模型调用错误
        raise LLMCallFailed("回写字段抽取调用失败") from exc

    content = getattr(response, "content", None)
    if not isinstance(content, str):
        raise LLMOutputInvalid("回写抽取输出非法：缺少响应内容")
    return parse_writeback_output(content, requested_keys=requested_keys)


def load_active_targets(
    session: Session,
    *,
    project_id: int,
    keys: list[tuple[str, int]],
) -> dict[tuple[str, int], BaselineFunction | BaselineFeaturePoint]:
    """按 (target_type, target_id) 取 project 内仍 active 的可写目标。"""
    function_ids = {tid for ttype, tid in keys if ttype == "function"}
    point_ids = {tid for ttype, tid in keys if ttype == "feature_point"}
    targets: dict[tuple[str, int], BaselineFunction | BaselineFeaturePoint] = {}

    if function_ids:
        functions = session.scalars(
            select(BaselineFunction)
            .join(BaselineModule, BaselineModule.id == BaselineFunction.module_id)
            .where(
                BaselineFunction.id.in_(function_ids),
                BaselineFunction.project_id == project_id,
                BaselineFunction.status == "active",
                BaselineModule.status == "active",
            )
        ).all()
        targets.update({("function", int(row.id)): row for row in functions})

    if point_ids:
        points = session.scalars(
            select(BaselineFeaturePoint)
            .join(BaselineFunction, BaselineFunction.id == BaselineFeaturePoint.function_id)
            .join(BaselineModule, BaselineModule.id == BaselineFunction.module_id)
            .where(
                BaselineFeaturePoint.id.in_(point_ids),
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFunction.status == "active",
                BaselineModule.status == "active",
            )
        ).all()
        targets.update({("feature_point", int(row.id)): row for row in points})

    return targets


# ------------------------------------------------------------ 收集


def collect_labelable(decisions, conflicts) -> list[LabelableTarget]:
    """按 spec §5.1 规则表挑出要落标签的目标（纯函数）。

    - 裁决只收 ``changed`` / ``affected``，``unchanged`` 不落标签；
    - 冲突只收 ``status='confirmed'`` 且 ``resolved_label_type`` 是变更类；
      待裁决 / 已驳回 / 裁决为 ``unchanged`` / ``new``（无 ``target_id``）都不收；
    - 同一目标只留第一条：第二遍保证一个目标只出现在裁决或冲突之一，
      这里再做一次兜底，裁决优先，避免同一目标写两条标签。
    """
    targets: list[LabelableTarget] = []
    seen: set[tuple[str, int]] = set()

    for row in decisions:
        if row.decision not in APPLIED_LABEL_TYPES:
            continue
        key = (row.target_type, row.target_id)
        if key in seen:
            continue
        seen.add(key)
        targets.append(
            LabelableTarget(
                target_type=row.target_type,
                target_id=row.target_id,
                target_name=row.target_name,
                label_type=row.decision,
                source="decision",
                source_id=getattr(row, "id", None),
            )
        )

    for row in conflicts:
        if row.status != "confirmed":
            continue
        if row.resolved_label_type not in APPLIED_LABEL_TYPES:
            continue
        # `new` 没有基线实体，target_id 为空
        if row.target_id is None:
            continue
        key = (row.target_type, row.target_id)
        if key in seen:
            continue
        seen.add(key)
        targets.append(
            LabelableTarget(
                target_type=row.target_type,
                target_id=row.target_id,
                target_name=row.target_name,
                label_type=row.resolved_label_type,
                source="conflict",
                source_id=getattr(row, "id", None),
            )
        )

    return targets


# ------------------------------------------------------------ 快照


def resolve_revision(
    session: Session,
    *,
    project_id: int,
    actor: User,
    analysis: IncrementalAnalysis,
    force_new: bool = False,
) -> BaselineRevision:
    """给标签找一份待审核快照：项目内已有 submitted 就复用，否则新建。

    18 期 T303a：`force_new=True` 时**强制新建**一份 submitted 快照，
    不复用 / 不覆盖既有 submitted（如 18652）。新行同样不填
    ``version_no`` / ``structure_json`` / 各级计数——这些由 04 的审核通过
    流程（``approve_review``）填写，产出段不自动批准。
    """
    if not force_new:
        revision = session.scalar(
            select(BaselineRevision)
            .where(
                BaselineRevision.project_id == project_id,
                BaselineRevision.status == "submitted",
            )
            .order_by(BaselineRevision.id.desc())
        )
        if revision is not None:
            return revision

    revision = BaselineRevision(
        project_id=project_id,
        status="submitted",
        submitted_by=actor.id,
        submitted_at=_now(),
        review_comment=f"增量分析 #{analysis.id} 产出",
    )
    session.add(revision)
    session.flush()
    return revision


# ------------------------------------------------------------ 逻辑清除


def clear_previous(
    session: Session, *, analysis: IncrementalAnalysis, actor: User
) -> int:
    """逻辑清除本分析上一轮产出的生效标签，返回清除条数。

    走 04 的 ``clear_label``（自带 ``baseline.label.clear`` 审计与
    ``misjudged`` 语义），标签行**不删除**，只置 ``cleared``。
    清除后 ``active_key`` 变 NULL，新一轮同键标签不会撞唯一索引。
    """
    label_ids = list(
        session.scalars(
            select(BaselineLabel.id)
            .join(
                IncrementalLabel,
                IncrementalLabel.baseline_label_id == BaselineLabel.id,
            )
            .where(
                IncrementalLabel.analysis_id == analysis.id,
                BaselineLabel.status == "active",
            )
            .order_by(BaselineLabel.id)
        ).all()
    )
    cleared = 0
    for label_id in label_ids:
        baseline_service.clear_label(
            session,
            project_id=analysis.project_id,
            label_id=label_id,
            actor=actor,
            clear_reason=CLEAR_REASON,
            clear_note=None,
        )
        cleared += 1
    return cleared


# ------------------------------------------------------------ 写标签


def _valid_target_ids(
    session: Session, *, project_id: int, targets: list[LabelableTarget]
) -> set[tuple[str, int]]:
    """当前结构里仍可打标的目标（功能 / 功能点，且所属模块未归档）。"""
    function_ids = {
        item.target_id for item in targets if item.target_type == "function"
    }
    point_ids = {
        item.target_id for item in targets if item.target_type == "feature_point"
    }
    valid: set[tuple[str, int]] = set()

    if function_ids:
        rows = session.scalars(
            select(BaselineFunction.id)
            .join(BaselineModule, BaselineModule.id == BaselineFunction.module_id)
            .where(
                BaselineFunction.id.in_(function_ids),
                BaselineFunction.project_id == project_id,
                BaselineFunction.status == "active",
                BaselineModule.status == "active",
            )
        ).all()
        valid.update(("function", int(row)) for row in rows)

    if point_ids:
        rows = session.scalars(
            select(BaselineFeaturePoint.id)
            .join(BaselineFunction, BaselineFunction.id == BaselineFeaturePoint.function_id)
            .join(BaselineModule, BaselineModule.id == BaselineFunction.module_id)
            .where(
                BaselineFeaturePoint.id.in_(point_ids),
                BaselineFeaturePoint.project_id == project_id,
                BaselineFeaturePoint.status == "active",
                BaselineFunction.status == "active",
                BaselineModule.status == "active",
            )
        ).all()
        valid.update(("feature_point", int(row)) for row in rows)

    return valid


def _insert_label(
    session: Session,
    *,
    project_id: int,
    revision_id: int,
    target: LabelableTarget,
    analysis: IncrementalAnalysis,
    actor: User,
) -> BaselineLabel:
    """插入一条基线标签；同键生效标签已存在时抛 04 的 `DUPLICATE_LABEL`。

    用 SAVEPOINT 包住插入：唯一索引冲突只回滚这一条，
    不影响同一个事务里前面已写的标签。
    """
    label = BaselineLabel(
        project_id=project_id,
        revision_id=revision_id,
        target_type=target.target_type,
        target_id=target.target_id,
        label_type=target.label_type,
        source_analysis_id=analysis.id,
        confirmed_by=actor.id,
    )
    try:
        with session.begin_nested():
            session.add(label)
            session.flush()
    except IntegrityError as exc:
        if label in session:
            session.expunge(label)
        if exc.orig.args[0] == 1062:
            raise DuplicateLabel(
                f"「{target.target_name}」在同一快照下已有同类型生效标签"
            ) from exc
        raise
    return label


def write_labels(
    session: Session,
    *,
    analysis: IncrementalAnalysis,
    revision_id: int,
    targets: list[LabelableTarget],
    actor: User,
) -> WriteResult:
    """逐条写 ``baseline_labels`` + ``incremental_labels`` 映射。

    - 目标已删除或所属模块已归档 → 跳过并记入 ``skipped_missing``，不报错；
    - 标签带 ``source_analysis_id``，与映射表形成双向可追溯；
    - 不写 ``unchanged``（入参含非变更类直接拒绝，属调用方 bug）。
    """
    result = WriteResult()
    valid = _valid_target_ids(
        session, project_id=analysis.project_id, targets=targets
    )

    written: set[tuple[str, int, str]] = set()
    for target in targets:
        if target.label_type not in APPLIED_LABEL_TYPES:
            raise ValueError(f"产出段不写 {target.label_type} 标签")
        if (target.target_type, target.target_id) not in valid:
            result.skipped_missing.append(target)
            continue
        key = (target.target_type, target.target_id, target.label_type)
        if key in written:
            continue
        written.add(key)

        label = _insert_label(
            session,
            project_id=analysis.project_id,
            revision_id=revision_id,
            target=target,
            analysis=analysis,
            actor=actor,
        )
        session.add(
            IncrementalLabel(
                analysis_id=analysis.id,
                baseline_label_id=label.id,
                revision_id=revision_id,
                target_type=target.target_type,
                target_id=target.target_id,
                label_type=target.label_type,
            )
        )
        session.flush()
        result.labels.append(label)

    return result


__all__ = [
    "API_INFO_SEGMENTS",
    "CLEAR_REASON",
    "WRITEBACK_FIELDS",
    "WRITEBACK_SEMANTIC_RULES",
    "LabelableTarget",
    "MatchWritebackConflict",
    "MatchWritebackFieldMismatch",
    "WriteResult",
    "clear_previous",
    "collect_labelable",
    "extract_diff_added_removed",
    "extract_raw_context",
    "extract_writeback_fields",
    "find_writeback_field_mismatches",
    "load_active_targets",
    "normalize_writeback_lines",
    "parse_writeback_output",
    "plan_writeback",
    "plan_writeback_field",
    "resolve_revision",
    "write_labels",
]
