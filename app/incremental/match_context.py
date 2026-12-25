"""需求侧实体抽取 + 候选基线清单装配（15 期 T234）。

**需求侧实体怎么抽（规则抽取，不额外调模型）**

新链路每次分析要回答「这条新需求相对基线的哪个功能改了什么」。
需求侧的「实体」= **章节里的命中段落**：按行切开，剥掉列表符号 / 编号 /
标题井号，太短的（< 4 字，多是「登录」这种标签词或表格残片）跳过，
同一实体名在多个章节出现只留**首次出现**那一条（P1-5 裁决：
唯一键不含 `root_chapter_id`，跨章重复只落一行）。

**为什么不做「一次模型抽取全部实体」**：那会多一类 Prompt 契约、
多一条 `MockProvider` 分支、多一轮失败面；而匹配本身已经是逐实体调用，
把实体抽取做成确定性规则，处理 100 条实体的成本就是纯 CPU。

**候选基线清单怎么来（复用旧链路的既有口径，不新写过滤）**

- 实体集合与「审核驳回 / 归档模块」过滤：直接用
  `context.baseline_index`（12.10 期修好的 `approved_entities` 口径）；
- 所属功能 / 所属模块：直接用 `context.baseline_parents`；
- 溯源章节：读基线实体自己的 `source_chapter_title`（查不到时降级成
  `章节 #id`，与前端拼可读链的口径一致）。

**入口类 / 运维侧词标记**：由 `match_prompt.make_candidate` 在装配阶段算好
（词表定义在 `match_prompt.py`，与 L2 护栏同源）。

---

## 15.5 期 T254：图表 / 代码块标题清洗 + 原文上下文采集

**病根**（spec §1.2）：真实文档的 13369 批次里，`表6 CB-02接口变更`、
`接口名 | 方法 | 变更类型 | 说明` 这些**标题 / 表头整行**被当成了实体，
草稿 `description` 又是空的——用户看到的是「断章取义、无描述」。

**六条规则（顺序固定、命中即返回）**：

```
CAPTION_NUMBERED → CAPTION_NEAR_IMAGE → CODE_BLOCK_LEAD
→ TABLE_SEPARATOR → TABLE_HEADER → LIST_INTRO
```

**两条钉死的口径**：

1. **清洗只跳实体、不删行**（spec §3.5 · R14）：命中噪声的行**只是不抽实体**，
   `lines` 全程**只读**——邻接判定（图注 / 代码块）必须在**原始行数组 +
   原始下标**上做，先删行再判邻接会让图注「跳到」三行外的正文上；
2. **保守回退**（AC-422）：某章清洗后实体数 0 而原始行本来能产出实体时，
   回退成未清洗结果并打 `WARNING`——宁可脏，不可空。

**上下文采集**：`build_context` 取命中行 **±3 行**（原始行），
表格行再向上找最近表头并前置 `【表头】` 标注。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.incremental.context import BaselineTarget, baseline_index, baseline_parents
from app.incremental.match_prompt import MatchCandidate, RequirementEntity, make_candidate
from app.models.baseline import BaselineFeaturePoint, BaselineFunction

logger = logging.getLogger(__name__)

# 实体名太短基本不是「功能实体」：标签词、表格残片、单个动词
MIN_ENTITY_NAME_LENGTH = 4
# 实体名上限（`incremental_match_results.entity_name` 是 VARCHAR(255)，
# 但 Prompt 里一条实体占一行，太长会把候选清单挤下去）
ENTITY_NAME_MAX_LENGTH = 60

# 行首的列表符号 / 编号 / 标题井号：`- xxx`、`1. xxx`、`2.1 xxx`、`（2）xxx`、`三、xxx`、`## xxx`
_LEADING_NOISE = re.compile(
    r"^(?:#+\s*|[-*•·+]\s*|[0-9]+(?:\.[0-9]+)+[.、)]?\s*"
    r"|[0-9]+[.、)]\s*|[（(][0-9]+[)）]\s*|[一二三四五六七八九十]+[、.]\s*)+"
)

# ---------------------------------------------------------------- 清洗规则（15.5 期 T254）

# 六条规则的**规则码**（顺序即判定顺序）。
#
# **T255 的 Prompt 对齐单测按这份清单双向核对**——规则码删一个、
# Prompt 里的关键词就对不上，两边都会红。
NOISE_RULE_CODES: tuple[str, ...] = (
    "CAPTION_NUMBERED",
    "CAPTION_NEAR_IMAGE",
    "CODE_BLOCK_LEAD",
    "TABLE_SEPARATOR",
    "TABLE_HEADER",
    "LIST_INTRO",
)

# 规则 1 · 编号图注：`表6` / `图3` / `图 3-1` / `插图5` / `示意图2` /
# `流程图 1` / `代码块3` / `清单2 接口列表`。
#
# **标签词后必须紧跟数字**：`清单如下：`（无数字）不算编号图注，
# 它归规则 6（列表引导语）；`清单2如下：` 则由规则 1 先命中（AC-423）。
_CAPTION_LABEL = (
    r"(?:示意图|流程图|插图|代码块|清单|图例|时序图|表|图)"
)
_CAPTION_NUMBERED_RE = re.compile(
    rf"^{_CAPTION_LABEL}\s*\d+(?:\s*[-–—]\s*\d+)*"
)

# 规则 2 · 邻接图片占位符的短图注。
#
# **长度上限是「< 20」不是「<= 20」**（spec §3.5 写死 `< 20`），
# 差一个字符就会让 `图1 系统架构`（8 字）之外的长说明行漏进来。
CAPTION_MAX_LENGTH = 20
# 邻接距离：原始行距 **≤ 2 行**（空行照占一格，只是不阻断扫描）。
# 隔 3 行的图注**不算邻接**——那多半是正文里的另一个实体。
CAPTION_NEIGHBOR_MAX_DISTANCE = 2
# 图类关键词：命中任一即认为「这行是图注」；或整行**以「图」结尾**。
FIGURE_KEYWORDS: tuple[str, ...] = ("图", "示意", "流程", "架构", "图例")
# 图片占位符：Markdown 的 `![alt](path)` 与 HTML 的 `<img ...>`。
_IMAGE_PLACEHOLDER_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<img\b[^>]*>", re.IGNORECASE)

# 规则 3 · 代码块说明行：`代码块` / `示例` / `示例如下` / `如下代码` /
# `代码示例如下` 开头，**且下一非空行是代码块起始**。
#
# **只跨空行、不跨内容行**：`示例：` 后面接正文时**不清洗**——
# 由 Prompt 兜底（spec §3.6 的双防线互补）。
_CODE_LEAD_PREFIXES: tuple[str, ...] = (
    "代码示例如下",
    "代码块",
    "如下代码",
    "示例如下",
    "示例",
)
_CODE_FENCE_RE = re.compile(r"^(?:```|~~~)")

# 规则 4 · 表格分隔行：`|---|---|` / `| :--- | ---: |` / `---`。
_TABLE_SEPARATOR_CELL_RE = re.compile(r"^\s*:?-+:?\s*$")
_TABLE_SEPARATOR_ONLY_RE = re.compile(r"^-{3,}$")

# 规则 5 · 表头行：含 **≥2 个 `|`** 且**每格 ≤ 8 字**。
#
# 「每格 ≤ 8 字」是区分「表头」与「数据行」的唯一依据：
# `接口名 | 方法 | 变更类型 | 说明` 是表头，
# `/file/recycle/list | POST | 新增 | 分页查询回收站` 是数据行。
TABLE_HEADER_MAX_CELL_LENGTH = 8
TABLE_HEADER_MIN_PIPES = 2

# 规则 6 · 列表引导语：`清单如下：` / `接口清单：` / `变更如下：`。
_LIST_INTRO_KEYWORDS: tuple[str, ...] = ("清单", "列表", "如下", "所示")
LIST_INTRO_MAX_LENGTH = 20

# 上下文采集：命中行 ±3 行（原始行），总长 ≤ 2000 字。
CONTEXT_WINDOW = 3
CONTEXT_MAX_LENGTH = 2000
# 向上找表头的最大行数（表头就在分隔行上面一行，够用）。
CONTEXT_HEADER_SEARCH_LINES = 10
# 表头在正文里的标注前缀（前端与用例按它识别「这是表头行」）。
TABLE_HEADER_PREFIX = "【表头】"


@dataclass(frozen=True)
class ChapterInput:
    """一个**勾选的分析根章节**：正文 + 该章的 diff 摘要（可为空）。

    `diff_summary` 是 `text_diff.diff_text_summary` 的产物；
    定位不到基线侧正文（AC-387）或走降级路径时仍可能有值，
    没有就为空字符串——空则 Prompt 里整行不出现。
    """

    chapter_id: int
    title: str
    text: str
    diff_summary: str = ""


def normalize_entity_name(line: str) -> str:
    """去掉行首列表符号 / 编号 / 标题井号，压平空白并截断。"""
    text = _LEADING_NOISE.sub("", line.strip())
    text = " ".join(text.split())
    if len(text) > ENTITY_NAME_MAX_LENGTH:
        text = f"{text[:ENTITY_NAME_MAX_LENGTH]}…"
    return text


def _looks_like_text(name: str) -> bool:
    """至少含一个中文字或字母数字，避免纯标点 / 纯符号被当成实体。"""
    return any(char.isalnum() or "\u4e00" <= char <= "\u9fff" for char in name)


# ---------------------------------------------------------------- 短名抽取（16 期 T272 · S6'）

# **病根**：章节正文一个自然段 = 一行 = 一个「实体」，
# 而 `normalize_entity_name` 只按 `ENTITY_NAME_MAX_LENGTH`（60）截断 →
# 实测 `entity_name` 的 `CHAR_LENGTH` 是 **48 ~ 61**（整段正文）。
# 后果有两条：**表格被撑爆**（问题 2.3 / 2.4）与**模型读不出「哪条功能」**（问题 2.1）。
#
# **抽法**（实测 14 个真实实体名的离线模拟定死，spec §1.4）：
#
# ```
# 「小标题。正文」  「登录失败。同一账号连续失败5次锁定15分钟…」
#                    → 「登录失败」          ← **第一个中文句号前的那几个字**
# 表格行            「/login | POST | 修改 | …」
#                    → 「/login」            ← **首列**（接口路径本身就是好名字）
# ```
#
# **不是**「首句截断 N 字」——那会得到「登录失败。同一账号连续失败5次锁定15分钟」
# 这种带句号的垃圾。**只按中文句号「。」切**：ASCII 句点（「6.1」「sessionID」里的）
# 不是句号。
#
# **抽不出就返回 `None`，绝不猜**（AC-475）：调用方保留原名 + 标记「未收敛」。
SHORT_NAME_MAX_LENGTH = 20
SHORT_NAME_MIN_LENGTH = 2

# **业务词表**：短名必须命中其一（动词 / 业务名词）才算「功能名」。
#
# **为什么要有这张表**：「变更前」「变更后」是**文档结构标记**（说明"文档怎么写"），
# 不是"功能叫什么"——短名化后变成无意义实体。它们**不含任何业务词** → 不采纳。
#
# **宁可抽不出来，也不产出垃圾短名**（同 N10 的保守口径：宁可漏合，不可错合）。
SHORT_NAME_BUSINESS_WORDS: tuple[str, ...] = (
    "登录",
    "登出",
    "会话",
    "密码",
    "验证码",
    "令牌",
    "找回",
    "扫码",
    "二维码",
    "上传",
    "下载",
    "传输",
    "加密",
    "解密",
    "签名",
    "脱敏",
    "校验",
    "验证",
    "文件",
    "附件",
    "图片",
    "回收站",
    "分享",
    "导入",
    "导出",
    "用户",
    "账号",
    "角色",
    "权限",
    "菜单",
    "组织",
    "部门",
    "数据",
    "报表",
    "统计",
    "日志",
    "审计",
    "配置",
    "设置",
    "查询",
    "列表",
    "详情",
    "分页",
    "排序",
    "筛选",
    "审批",
    "审核",
    "订单",
    "商品",
    "库存",
    "支付",
    "退款",
    "发票",
    "项目",
    "任务",
    "计划",
    "通知",
    "消息",
    "邮件",
    "短信",
    "接口",
    "管理",
    "运营",
    "维护",
    "监控",
    "告警",
)

# 接口路径形态：`/login`、`/qrlogin/status` —— **本身就是好名字**，不查业务词表。
_SHORT_NAME_PATH_RE = re.compile(r"^/[A-Za-z0-9_\-/]*$")

# 标签 / 模板残留（`<p>`、`{placeholder}`）——**不是名字**。
_SHORT_NAME_MARKUP_CHARS: tuple[str, ...] = ("<", ">", "{", "}")


def _short_name_candidate(text: str) -> str | None:
    """短名的**候选**（还没过可用性判据）。

    表格行取**首列**；其余按**第一个中文句号**切。
    """
    stripped = (text or "").strip()
    if not stripped:
        return None
    if "|" in stripped:
        cells = [cell.strip() for cell in stripped.split("|")]
        candidate = next((cell for cell in cells if cell), "")
    else:
        candidate = stripped
    head, separator, _ = candidate.partition("。")
    if separator:
        candidate = head.strip()
    # 去掉末尾的省略号与标点（「传输层。」→ 已被句号切走；这里兜住无句号的行）
    candidate = candidate.rstrip("…").rstrip(".。；;，,、 ").strip()
    return candidate or None


def extract_short_name(text: str) -> str | None:
    """从一段正文里抽「短名」；**抽不出返回 `None`**（不猜，AC-475）。

    **纯函数**：只读入参、不改入参——整段正文仍由调用方带进 `excerpt` / `context`
    （信息不丢，AC-474）。

    三道判据（顺序即判定顺序）：

    1. **长度**：`SHORT_NAME_MIN_LENGTH` ~ `SHORT_NAME_MAX_LENGTH`（2 ~ 20 字）；
    2. **不是标签残留**：含 `<` `>` `{` `}` → 不采纳；
    3. **可用性**：命中 `SHORT_NAME_BUSINESS_WORDS` 任一业务词，
       **或**本身就是接口路径形态（`/login`）→ 才采纳。
    """
    candidate = _short_name_candidate(text)
    if candidate is None:
        return None
    if not SHORT_NAME_MIN_LENGTH <= len(candidate) <= SHORT_NAME_MAX_LENGTH:
        return None
    if any(char in candidate for char in _SHORT_NAME_MARKUP_CHARS):
        return None
    if _SHORT_NAME_PATH_RE.match(candidate):
        return candidate
    if any(word in candidate for word in SHORT_NAME_BUSINESS_WORDS):
        return candidate
    return None


# ---------------------------------------------------------------- 清洗判定（15.5 期 T254）


def _is_table_separator(text: str) -> bool:
    """规则 4：表格**分隔行**（`|---|---|` / `| :--- | ---: |` / `---`）。"""
    if _TABLE_SEPARATOR_ONLY_RE.match(text):
        return True
    if "|" not in text:
        return False
    cells = [cell.strip() for cell in text.split("|") if cell.strip()]
    if not cells:
        return False
    return all(_TABLE_SEPARATOR_CELL_RE.match(cell) for cell in cells)


def _is_table_header(text: str) -> bool:
    """规则 5：**表头行**——含 ≥2 个 `|` 且**每格 ≤ 8 字**。

    「每格 ≤ 8 字」是区分「表头」与「数据行」的唯一依据：
    `接口名 | 方法 | 变更类型 | 说明` 是表头，
    `/file/recycle/list | POST | 新增 | 分页查询回收站` 是数据行。
    """
    if text.count("|") < TABLE_HEADER_MIN_PIPES:
        return False
    cells = [cell.strip() for cell in text.split("|") if cell.strip()]
    if len(cells) < 2:
        return False
    if any(len(cell) > TABLE_HEADER_MAX_CELL_LENGTH for cell in cells):
        return False
    # 纯符号格（`---`）不算表头——那是分隔行。
    return any(_looks_like_text(cell) for cell in cells)


def _is_list_intro(text: str) -> bool:
    """规则 6：**列表引导语**——短行 + 以冒号收尾 + 含引导词。

    **必须以冒号收尾**：`回收站列表` 本身含「列表」，
    但它不是引导语——没有冒号就不是「下面要列清单了」。
    """
    if len(text) > LIST_INTRO_MAX_LENGTH:
        return False
    if not text.endswith(("：", ":")):
        return False
    return any(keyword in text for keyword in _LIST_INTRO_KEYWORDS)


def _has_figure_keyword(text: str) -> bool:
    """是否含图类关键词（`图` / `示意` / `流程` / `架构` / `图例`）。

    **「以『图』结尾」已被「含『图』」覆盖**——两者都不满足时
    短文本一律**保留**（误杀比漏杀更贵：真功能名会被丢掉）。
    """
    return any(keyword in text for keyword in FIGURE_KEYWORDS)


def _near_image_placeholder(lines: Sequence[str], index: int) -> bool:
    """命中行前后是否**邻接图片占位符**。

    **跨行上限 = 2 行**（原始行距）：隔 3 行的图注**不算邻接**——
    那多半是正文里的另一个实体，不是这张图的标题。
    空行**不阻断扫描**（占位符与图注之间常隔一个空行）。
    """
    for direction in (-1, 1):
        for step in range(1, CAPTION_NEIGHBOR_MAX_DISTANCE + 1):
            position = index + direction * step
            if position < 0 or position >= len(lines):
                break
            candidate = (lines[position] or "").strip()
            if not candidate:
                continue
            if _IMAGE_PLACEHOLDER_RE.search(candidate):
                return True
            break  # 内容行阻断（不跨内容行）
    return False


def _next_non_empty_is_code_block(lines: Sequence[str], index: int) -> bool:
    """规则 3：下一非空行**是不是代码块起始**。

    **只跨空行、不跨内容行**：`示例：` 后面接正文时**不清洗**
    （由 Prompt 兜底——spec §3.6 的双防线互补）。
    """
    for position in range(index + 1, len(lines)):
        candidate = (lines[position] or "").strip()
        if not candidate:
            continue
        return bool(_CODE_FENCE_RE.match(candidate))
    return False


def classify_noise(lines: Sequence[str], index: int) -> str | None:
    """判定某一行是不是「**不该抽成实体**」的噪声行。

    **规则顺序固定、命中即返回**（spec §3.5）：

    ```
    CAPTION_NUMBERED → CAPTION_NEAR_IMAGE → CODE_BLOCK_LEAD
    → TABLE_SEPARATOR → TABLE_HEADER → LIST_INTRO
    ```

    `清单2如下：` 同时命中规则 1 与规则 6 → **返回 `CAPTION_NUMBERED`**
    （AC-423 钉死）。

    **返回规则码 ≠ 删行**：命中行只是「不抽实体」，
    `lines` 全程**只读**——邻接判定必须在原始行数组 + 原始下标上做。
    """
    if index < 0 or index >= len(lines):
        return None
    text = (lines[index] or "").strip()
    if not text:
        return None

    # 规则 1：编号图注（`表6` / `图 3-1` / `清单2 接口列表` …）
    if _CAPTION_NUMBERED_RE.match(text):
        return "CAPTION_NUMBERED"

    # 规则 2：邻接图片占位符的短图注（**须含图类关键词**）
    if (
        len(text) < CAPTION_MAX_LENGTH
        and _has_figure_keyword(text)
        and _near_image_placeholder(lines, index)
    ):
        return "CAPTION_NEAR_IMAGE"

    # 规则 3：代码块说明行（**下一非空行必须是代码块起始**）
    if any(text.startswith(prefix) for prefix in _CODE_LEAD_PREFIXES):
        if _next_non_empty_is_code_block(lines, index):
            return "CODE_BLOCK_LEAD"

    # 规则 4：表格分隔行
    if _is_table_separator(text):
        return "TABLE_SEPARATOR"

    # 规则 5：表头行
    if _is_table_header(text):
        return "TABLE_HEADER"

    # 规则 6：列表引导语
    if _is_list_intro(text):
        return "LIST_INTRO"

    return None


# ---------------------------------------------------------------- 上下文采集


def _find_table_header_above(lines: Sequence[str], index: int) -> int | None:
    """向上找最近的**表头行**下标（找不到返回 `None`）。

    表头就在分隔行上面一行；最多向上找 `CONTEXT_HEADER_SEARCH_LINES` 行。
    """
    lower = max(0, index - CONTEXT_HEADER_SEARCH_LINES)
    for position in range(index - 1, lower - 1, -1):
        candidate = (lines[position] or "").strip()
        if candidate and _is_table_header(candidate):
            return position
    return None


def build_context(lines: Sequence[str], index: int) -> tuple[str, int, int]:
    """采集命中行的**原文上下文**（`±3 行`）——**兼容层**（只给原文与窗口范围）。

    **新代码请用 `build_context_detail`**：它多返回**命中行在 `raw_context`
    块内的 1-based 行号**（`hit_line_index`）。

    **为什么留这个兼容层**：`build_context` 是 15.5 期（T254）的既有接口，
    既有测试与调用方按 3 元组解包——改成 4 元组会让**既有测试全红**
    （R19「既有测试只改 1 条」）。命中行号由**同一个函数**算出
    （**唯一出处**，不复制公式），两个入口共用它。
    """
    text, start, end, _hit_index = build_context_detail(lines, index)
    return text, start, end


def build_context_detail(lines: Sequence[str], index: int) -> tuple[str, int, int, int]:
    """采集命中行的**原文上下文**（`±3 行`）+ **块内命中行号**。

    返回 `(raw_context, start_line, end_line, hit_line_index)`，行号 **1-based**。

    - 窗口取 **原始行**（含被清洗的行——R14：清洗不删行）；
    - 命中行含 `|` → 向上找最近表头，前置 `【表头】` 标注，
      并把表头行**从窗口里挪到最前面**（不重复出现，表头行仍可见）；
    - 总长 ≤ `CONTEXT_MAX_LENGTH`（2000 字）。

    **`hit_line_index` = 命中行在 `raw_context` 块里的 1-based 行号**
    （**不是**原文行号——`raw_context` 是**重组过的文本**：
    表头被挪到最前、原表头行被跳过 → 两个坐标系**不是一回事**）。

    **统一公式，表格行无需特判**：构造 `parts` 时顺手记下命中行落在第几段
    → 表头 `append` 在最前，命中行的段号**自动 +1**。
    命中行被 `CONTEXT_MAX_LENGTH` 截断掉 → **`0`**（定位不到，前端不高亮）。
    """
    total = len(lines)
    if total == 0 or index < 0 or index >= total:
        return "", 0, 0, 0

    start = max(0, index - CONTEXT_WINDOW)
    end = min(total, index + CONTEXT_WINDOW + 1)
    hit = lines[index] or ""

    header_index: int | None = None
    if "|" in hit:
        header_index = _find_table_header_above(lines, index)

    parts: list[str] = []
    if header_index is not None:
        parts.append(TABLE_HEADER_PREFIX + (lines[header_index] or "").strip())
    # **命中行落在 `parts` 的第几段**（1-based）——表格行时自动 +1（表头占第 1 段）。
    hit_part_index = 0
    for offset in range(start, end):
        if header_index is not None and offset == header_index:
            continue
        if offset == index:
            hit_part_index = len(parts) + 1
        parts.append((lines[offset] or "").strip())

    text = "\n".join(parts)
    if len(text) > CONTEXT_MAX_LENGTH:
        text = text[:CONTEXT_MAX_LENGTH]
        # **命中行可能被截断掉**（定位不到 → 0，前端不高亮）。
        # 判据：按**原始分段**算出命中段的结束位置，与截断后的长度比。
        if hit_part_index:
            prefix_len = len("\n".join(parts[: hit_part_index - 1]))
            hit_start = prefix_len + 1 if hit_part_index > 1 else 0
            hit_end = hit_start + len(parts[hit_part_index - 1])
            if hit_end > len(text):
                hit_part_index = 0
    return text, start + 1, end, hit_part_index


def _chapter_entities(
    chapter: ChapterInput,
    lines: list[str],
    *,
    min_name_length: int,
    cleaned_counts: dict[str, int] | None,
    filter_noise: bool,
) -> list[RequirementEntity]:
    """抽一章的实体（`filter_noise=False` 时**不清洗**——保守回退用）。"""
    entities: list[RequirementEntity] = []
    for index, raw_line in enumerate(lines):
        if filter_noise:
            code = classify_noise(lines, index)
            if code is not None:
                if cleaned_counts is not None:
                    cleaned_counts[code] = cleaned_counts.get(code, 0) + 1
                continue
        name = normalize_entity_name(raw_line)
        if len(name) < min_name_length or not _looks_like_text(name):
            continue
        # **16 期 T273 · S6'**：实体名从「整段正文」收敛为**短名**（AC-474 / AC-475 / AC-479）。
        #
        # **只对超长名（> 20 字）做收敛**：本来就是短名的行（「账号密码登录。」）
        # **原样保留**——它们已经是可读的功能名，改动只会让既有口径漂移。
        # 短名抽不出时**不猜**：保留原名 + 标记「未收敛」（`name_converged=False`）。
        # 整段正文仍在 `excerpt` / `context`（`context` 落 `context_text` 信封）。
        name_converged = True
        if len(name) > SHORT_NAME_MAX_LENGTH:
            short = extract_short_name(name)
            if short is not None:
                name = short
            else:
                name_converged = False
        context, context_start, context_end, hit_index = build_context_detail(
            lines, index
        )
        entities.append(
            RequirementEntity(
                entity_type="function",
                name=name,
                chapter_id=chapter.chapter_id,
                chapter_title=chapter.title,
                # 摘录就是这一行本身；行内多余空白压平（Prompt 里一条一行）
                excerpt=" ".join(raw_line.split()),
                diff_summary=chapter.diff_summary,
                context=context,
                context_start=context_start,
                context_end=context_end,
                # **块内命中行号**（15.6 期 T261 · P0-2）：前端高亮用它，
                # **不用** `context_lines`（那是原文窗口范围）。
                hit_line_index=hit_index,
                # **16 期 T273**：抽不出短名时保留原名并标记「未收敛」
                name_converged=name_converged,
            )
        )
    return entities


def extract_entities(
    chapters: Iterable[ChapterInput],
    *,
    min_name_length: int = MIN_ENTITY_NAME_LENGTH,
    cleaned_counts: dict[str, int] | None = None,
) -> list[RequirementEntity]:
    """从勾选章节里抽取需求侧实体（确定性顺序，跨章按名字去重）。

    同一实体名在多个章节出现时只保留**第一次**出现的那条，
    `chapter_id` 即该实体首次出现的根章节（P1-5：这就是 `root_chapter_id`）。

    **清洗**（15.5 期 T254）：命中噪声规则的行**不抽实体**，
    但**不删行**——它们仍参与上下文采集（R14）。
    `cleaned_counts` 传入一个 dict 时，会按**规则码**累计清洗命中数
    （落进 `stats.match_cleaned_count`）。

    **保守回退**（AC-422）：某章清洗后实体数 0、而原始行本来能产出实体时，
    **回退**成未清洗结果并打 `WARNING`——宁可脏，不可空。
    """
    seen: set[tuple[str, str]] = set()
    entities: list[RequirementEntity] = []
    for chapter in chapters:
        lines = (chapter.text or "").splitlines()
        picked = _chapter_entities(
            chapter,
            lines,
            min_name_length=min_name_length,
            cleaned_counts=cleaned_counts,
            filter_noise=True,
        )
        if not picked:
            fallback = _chapter_entities(
                chapter,
                lines,
                min_name_length=min_name_length,
                cleaned_counts=None,
                filter_noise=False,
            )
            if fallback:
                logger.warning(
                    "章节 %s 清洗后实体数为 0，已回退为未清洗结果"
                    "（回退实体 %s 条）",
                    chapter.chapter_id,
                    len(fallback),
                )
                picked = fallback
        for entity in picked:
            key = ("function", entity.name)
            if key in seen:
                continue
            seen.add(key)
            entities.append(entity)
    return entities


def _candidate_description(target: BaselineTarget) -> str:
    """候选的描述文本：**结构化字段优先**（17 期加入功能描述 / 接口信息），
    全空才回退 `description`。

    12.7 期把 `description` 降级成「补充说明」后，约束条件 / 预期结果
    才是判断「参数阈值类改动」的关键证据；17 期把新两列也纳入候选描述
    （spec §5.4：候选清单带 `function_desc` / `api_info`）；全空时再退回描述，
    保证存量对象（未补录结构化字段）仍然有上下文。
    """
    parts = [
        value
        for value in (
            target.function_desc,
            target.ui_elements,
            target.constraints,
            target.api_info,
            target.expected_results,
        )
        if value
    ]
    if parts:
        return "；".join(parts)
    return target.description or ""


def _parent_names(parents: Iterable) -> tuple[str, str]:
    """把 `baseline_parents` 的上下文拆成 `(所属功能, 所属模块)`（缺失为空串）。"""
    function_name = ""
    module_name = ""
    for parent in parents:
        if getattr(parent, "label", "") == "所属功能":
            function_name = parent.name
        elif getattr(parent, "label", "") == "所属模块":
            module_name = parent.name
    return function_name, module_name


def _source_chapters(
    session: Session, keys: Iterable[tuple[str, int]]
) -> dict[tuple[str, int], str]:
    """批量查基线实体自己的溯源章节（两次 `IN`，不做 N+1）。"""
    function_ids = [entity_id for kind, entity_id in keys if kind == "function"]
    point_ids = [entity_id for kind, entity_id in keys if kind == "feature_point"]

    sources: dict[tuple[str, int], str] = {}
    if function_ids:
        rows = session.execute(
            select(
                BaselineFunction.id,
                BaselineFunction.source_chapter_title,
                BaselineFunction.source_chapter_id,
            ).where(BaselineFunction.id.in_(function_ids))
        ).all()
        for entity_id, title, chapter_id in rows:
            sources[("function", entity_id)] = title or (
                f"章节 #{chapter_id}" if chapter_id is not None else ""
            )
    if point_ids:
        rows = session.execute(
            select(
                BaselineFeaturePoint.id,
                BaselineFeaturePoint.source_chapter_title,
                BaselineFeaturePoint.source_chapter_id,
            ).where(BaselineFeaturePoint.id.in_(point_ids))
        ).all()
        for entity_id, title, chapter_id in rows:
            sources[("feature_point", entity_id)] = title or (
                f"章节 #{chapter_id}" if chapter_id is not None else ""
            )
    return sources


def build_candidates(session: Session, *, project_id: int) -> list[MatchCandidate]:
    """装配候选基线清单（按 `(target_type, target_id)` 确定性排序）。"""
    index = baseline_index(session, project_id=project_id)
    if not index:
        return []
    parents = baseline_parents(session, project_id=project_id)
    sources = _source_chapters(session, index.keys())

    candidates = []
    for (target_type, target_id), target in index.items():
        function_name, module_name = _parent_names(parents.get((target_type, target_id), ()))
        candidates.append(
            make_candidate(
                target_type=target_type,
                target_id=target_id,
                name=target.name,
                description=_candidate_description(target),
                function_name=function_name,
                module_name=module_name,
                source_chapter=sources.get((target_type, target_id), ""),
            )
        )
    candidates.sort(key=lambda item: (item.target_type, item.target_id))
    return candidates


def serialize_candidates(candidates: Sequence[MatchCandidate]) -> str:
    """把候选清单序列化成**存档格式**的 JSON 字符串（15.6 期 T260 · D12）。

    **手写 9 个字段，不用 `dataclasses.asdict`**（plan §2.2.2）：
    存档格式是**冻结**的——将来 `MatchCandidate` 加字段，
    **历史行的解读口径不变**（`asdict` 会让格式跟着对象漂）。

    字段与 `MatchCandidate` **逐字对齐**（含 L2 预标记 `is_entry` /
    `is_ops_side`——前端不必再判断）：

    ```
    target_type / target_id / name / description /
    function_name / module_name / source_chapter / is_entry / is_ops_side
    ```

    **不裁剪**：这是「模型这一轮**实际看到**的清单」的存档，
    裁剪了就答不上「模型当时看到了什么」。
    """
    payload = [
        {
            "target_type": item.target_type,
            "target_id": item.target_id,
            "name": item.name,
            "description": item.description,
            "function_name": item.function_name,
            "module_name": item.module_name,
            "source_chapter": item.source_chapter,
            "is_entry": item.is_entry,
            "is_ops_side": item.is_ops_side,
        }
        for item in candidates
    ]
    return json.dumps(payload, ensure_ascii=False)


__all__ = [
    "CAPTION_MAX_LENGTH",
    "CONTEXT_MAX_LENGTH",
    "CONTEXT_WINDOW",
    "ENTITY_NAME_MAX_LENGTH",
    "MIN_ENTITY_NAME_LENGTH",
    "NOISE_RULE_CODES",
    "TABLE_HEADER_PREFIX",
    "ChapterInput",
    "build_context",
    "build_context_detail",
    "build_candidates",
    "classify_noise",
    "extract_entities",
    "normalize_entity_name",
    "serialize_candidates",
]
