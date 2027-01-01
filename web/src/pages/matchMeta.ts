/**
 * 新链路（精准比对）的纯函数（15 期 T239）。
 *
 * **为什么单独一个模块**：标签映射、理由折叠、CSV 导出、树聚合都是
 * **纯计算**——把它们放在组件里会让组件既长又难测。本模块只导纯函数，
 * 组件只负责渲染。
 *
 * **两个硬约束在这里落地**：
 *
 * 1. **判定理由不撑爆行高**（spec §3.9）：理由折叠成单行（换行 / 连续空白
 *    压成一个空格），长度上限 1000 字符——不折叠的话 `ellipsis` 对多行文本失效；
 * 2. **「评审回写」词汇零残留**（R13）：本模块只说「应用变更」/「固化到基线」。
 */

import type {
  MatchAggregateRow,
  MatchBatchTrace,
  MatchEntity,
} from '../api'

/** 匹配类别 → 中文 + 配色。**语义色**（绿 / 橙 / 蓝），spec §3.8。 */
export const MATCH_CATEGORY_META: Record<string, { label: string; color: string }> = {
  new: { label: '新增', color: 'green' },
  changed: { label: '变更', color: 'orange' },
  affected: { label: '受影响', color: 'blue' },
}

/**
 * 影响等级 → 中文 + 配色。**中性灰阶 + high 单独标红**（spec §3.8）。
 *
 * **与类别的配色必须区分**：两套色系混用会让「变更-high」与「受影响-high」
 * 在视觉上打架。`none` 显示 `—`（它只用于新增类）。
 */
export const MATCH_IMPACT_META: Record<string, { label: string; color: string }> = {
  none: { label: '—', color: 'default' },
  low: { label: '低', color: 'default' },
  medium: { label: '中', color: 'default' },
  high: { label: '高', color: 'red' },
}

/** 影响等级的**排序权重**（可排序量级）。 */
export const MATCH_IMPACT_ORDER: Record<string, number> = {
  none: 0,
  low: 1,
  medium: 2,
  high: 3,
}

/** 实体类型 → 中文。 */
export const MATCH_ENTITY_TYPE_LABEL: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
}

/** 扩散方向 → 徽标文案（**只标跳数不标数量**，闸④）。 */
export const MATCH_DIRECTION_LABEL: Record<string, string> = {
  downstream: '下游',
  upstream: '上游',
}

/** 判定理由的字符上限（spec §3.9 第 6 条）。 */
export const MATCH_REASON_MAX_LENGTH = 1000

/**
 * 409 冲突的提示文案（spec §6.3 **逐字**）。
 *
 * **为什么必须逐字**：AC-390 的核心语义是「**本批未写入任何标签**」——
 * 用户勾了 5 条、其中 1 条冲突时，不说清楚他会以为另外 4 条已经进去了
 * （spec §5.7 风险 18）。通用的「已有同类型标签」只回答了「为什么失败」，
 * 没回答「写进去了没有」。
 *
 * **不用 `api/client.ts` 的全局错误码映射**：那个映射是**旧轨共用**的，
 * 改它会连带改掉旧页面的提示——本期红线要求旧组件零改动（R3）。
 * 新页面自己按错误码分流，旧页面维持原样。
 */
export const MATCH_DUPLICATE_LABEL_HINT =
  '该实体在同一基线版本下已有同类型标签，本批未写入任何标签，请先到基线管理清除后重试。'

/**
 * 把模型的逐条理由折成**单行**（spec §3.9 第 5 条）。
 *
 * **必须折叠**：理由原文可能带换行 / 连续空白，而 `ellipsis` 对多行文本
 * **失效**——多行文字会把行高撑开，表格高度乱跳。
 *
 * 折叠口径：`" ".join(text.split())`——换行、制表符、连续空格全部压成
 * 单个空格。超过上限截断并加省略号。
 */
export function collapseReason(reasons: string[] | null | undefined): string {
  if (!reasons || reasons.length === 0) return ''
  const joined = reasons
    .map((item) => (item ?? '').split(/\s+/).filter(Boolean).join(' '))
    .filter(Boolean)
    .join('；')
  if (!joined) return ''
  return joined.length > MATCH_REASON_MAX_LENGTH
    ? `${joined.slice(0, MATCH_REASON_MAX_LENGTH)}…`
    : joined
}

/**
 * 「匹配到的基线」列的文案（spec §3.5 第 5 列）。
 *
 * **优先显示名字**：目标已删除时名字查不到 → 回退 `—`
 * （19 期 T321a / 17-10：不把裸 `功能 #id` / `章节 #id` 摆上界面，R19）。
 */
export function matchedTargetLabel(
  targetType: string | null | undefined,
  targetId: number | null | undefined,
  targetName: string | null | undefined,
): string {
  if (targetType == null || targetId == null) return '—'
  const readableName = (targetName ?? '').trim()
  if (!readableName) return '—'
  const typeLabel = MATCH_ENTITY_TYPE_LABEL[targetType] ?? targetType
  return `${typeLabel} · ${readableName}`
}

/**
 * 「已固化」目标键（15.6 期 T267 · AC-448）。
 *
 * `applied-labels` 的标签行与主表行的**匹配口径**：`(target_type, target_id)`
 * 与行上的 `matched_target_(type,id)` 相等（spec §6.6）。
 *
 * **放在本模块是因为两侧都要用**（面板建集合、表格查成员）——各写一份
 * 分隔符 / 字段顺序，改了一处另一处就静默不匹配（Tag 消失但不报错）。
 * 任一字段缺失 → 返回 `null`（不参与匹配，**不能**拼出 `null:1` 这种假键）。
 */
export function reviewedTargetKey(
  targetType: string | null | undefined,
  targetId: number | null | undefined,
): string | null {
  if (targetType == null || targetId == null) return null
  return `${targetType}:${targetId}`
}

/** 树节点的扩散徽标文案。根 → `◉根`；扩散命中 → `下游 N 跳` / `上游 N 跳`。 */
export function diffusionBadge(
  isRoot: boolean,
  direction: string | null | undefined,
  hops: number,
): string | null {
  if (isRoot) return '◉根'
  if (!direction) return null
  const label = MATCH_DIRECTION_LABEL[direction] ?? direction
  return `${label} ${hops} 跳`
}

/**
 * 类别聚合的展示顺序（spec §3.3 徽标词典：新增 / 变更 / 受影响）。
 *
 * **固定顺序**——同一个集合每次渲染顺序一致，树不会在刷新时跳动。
 */
export function sortCategories(categories: string[] | null | undefined): string[] {
  const order = ['new', 'changed', 'affected']
  const list = categories ?? []
  return [...list].sort(
    (a, b) =>
      (order.indexOf(a) === -1 ? 99 : order.indexOf(a)) -
      (order.indexOf(b) === -1 ? 99 : order.indexOf(b)),
  )
}

/**
 * CSV 单个字段的转义（RFC 4180）。
 *
 * **不做转义 = CSV 结构坏掉**：理由里有逗号 / 引号 / 换行时，
 * Excel 会把一行读成多行、列全部错位。
 */
export function csvCell(value: string | number | null | undefined): string {
  const text = value === null || value === undefined ? '' : String(value)
  const normalized = text.replace(/\r\n|\r|\n/g, '\r\n')
  if (/[",\r\n]/.test(normalized)) {
    return `"${normalized.replace(/"/g, '""')}"`
  }
  return normalized
}

/* ------------------------------------------------------------ 详情抽屉（T240） */

/**
 * 行级差异的一处（`diff_excerpt.hunks[]`）。
 *
 * **字段全部可选**：`diff_excerpt` 是后端序列化后的 JSON 字符串，
 * 老数据 / 手工造数可能缺字段——缺了就按空处理，不让抽屉整块崩掉。
 */
export interface MatchDiffHunk {
  kind: string
  lines?: string[]
  old_start?: number
  new_start?: number
  old_count?: number
  new_count?: number
}

/** 降级路径下的段级差异（`diff_excerpt.segments[]`）。 */
export interface MatchDiffSegment {
  kind: string
  old_segment?: string
  new_segment?: string
  old_index?: number
  new_index?: number
}

/** `diff_excerpt` 反序列化后的证据段（详情抽屉 ②）。 */
export interface MatchDiffExcerpt {
  /** `available`（定位得到基线侧正文）/ `unavailable`（定位不到）。 */
  diff_source: string
  unavailable_reason: string | null
  hunks: MatchDiffHunk[]
  segments: MatchDiffSegment[]
  degraded: boolean
  degraded_reason: string | null
  old_line_count: number
  new_line_count: number
  added_count: number
  removed_count: number
  summary: string
}

/** 定位不到基线侧正文的原因 → 中文（AC-387 的三个原因）。 */
export const MATCH_DIFF_UNAVAILABLE_LABEL: Record<string, string> = {
  no_source_version: '基线实体没有来源版本（手工创建），无法定位旧正文',
  no_source_chapter: '基线实体没有来源章节，无法定位旧正文',
  baseline_chapter_missing: '基线侧章节正文已不存在，无法比对',
}

/** 降级原因 → 中文（spec §3.7）。 */
export const MATCH_DEGRADED_REASON_LABEL: Record<string, string> = {
  text_too_long: '正文超过阈值，已降级为段落比对',
}

/**
 * L2 护栏留痕码 → 中文（`guard_note` 用 `;` 连接多个码）。
 *
 * **文案只说事实**：低置信不是丢弃，是「标记待人工确认」。
 *
 * **15.5 hotfix**：约束词护栏从「改判」降级为「仅提示」——
 * `constraint_keyword_hint` 是**提示**（不改判），`forced_modify_by_constraint_keyword`
 * 是**改判**（hotfix 之前的历史留痕，库里仍有这样的行）。
 * 两者**必须分开渲染**：把提示说成「护栏改判」会让用户以为结论被改过。
 */
export const MATCH_GUARD_NOTE_LABEL: Record<string, string> = {
  constraint_keyword_hint:
    '约束词提示：含约束词（有效期 / 次数 / 上限…），可能是已有功能的规则改动，建议人工确认',
  forced_modify_by_constraint_keyword:
    '约束词护栏：参数 / 阈值类实体强制改判为「变更」',
  MATCH_LOW_CONFIDENCE: '低置信：低于阈值，仅标记待人工确认，不自动写入基线',
}

/**
 * 主表【来源】列的标签（`guard_note` 有值时显示什么）。
 *
 * **为什么要分三类**：留痕**不等于**改判——
 * - `forced_modify_by_constraint_keyword`：护栏**真的改判了** → 紫色「护栏改判」；
 * - `constraint_keyword_hint`：护栏**只提示**（15.5 hotfix） → 橙色「护栏提示」；
 * - `MATCH_LOW_CONFIDENCE`：**低置信标记**，没改判 → 黄色「待人工确认」；
 * - 都没有 → 灰色「模型判定」。
 *
 * **混成一种会让用户误判结论的来源**：看到「护栏改判」他会以为
 * 模型判的东西被程序动了——但低置信 / 提示都**没动**结论。
 */
export type MatchGuardSource = 'none' | 'forced' | 'hint' | 'lowconf'

export function guardNoteSource(
  note: string | null | undefined,
): MatchGuardSource {
  if (!note) return 'none'
  const codes = note.split(';').map((item) => item.trim())
  // **优先级：改判 > 提示 > 低置信**——改判是最需要被看见的那件事。
  if (codes.includes('forced_modify_by_constraint_keyword')) return 'forced'
  if (codes.includes('constraint_keyword_hint')) return 'hint'
  if (codes.includes('MATCH_LOW_CONFIDENCE')) return 'lowconf'
  return 'none'
}

/**
 * 来源 / 提示两列的 Tag 文案（17 期 T292 · D8 ③ / 17-8；18 期 T298 拆两列）。
 *
 * **18 期 T298 · AC-510**：来源列固定「模型判定」/「已人工改判」；
 * 提示列单独显示：
 * - `forced`：「护栏改判」；
 * - `hint`：「建议人工确认」（实体含规则类信号）；
 * - `lowconf`：「置信度偏低」（模型自己没把握）；
 * - `handled`：「已人工改判」（人工改判后护栏提示已处理）。
 *
 * **护栏提示「建议人工确认」与低置信「置信度偏低」必须区分**：
 * 前者是「实体含规则类信号」，后者是「模型自己没把握」——成因不同，
 * 合并会丢信息。
 *
 * 原 `guard_note` 原码**留库不动**，只是不再上界面。
 */
export const MATCH_GUARD_TAG: Record<
  MatchGuardSource | 'handled',
  { label: string; color: string }
> = {
  forced: { label: '护栏改判', color: 'purple' },
  hint: { label: '建议人工确认', color: 'orange' },
  lowconf: { label: '置信度偏低', color: 'warning' },
  none: { label: '模型判定', color: 'default' },
  handled: { label: '已人工改判', color: 'blue' },
}

/** 未知留痕码的**中文兜底**（17-8：不把原码直接摆上界面）。 */
export const MATCH_GUARD_UNKNOWN_LABEL = '系统提示留痕'

/**
 * Tooltip 用的纯中文说明（17 期 T292 · 17-8）。
 *
 * **不露原码**：把 `guard_note` 逐条翻成 `MATCH_GUARD_NOTE_LABEL`，
 * 多条用「；」拼接；无留痕返回 `undefined`（不挂 Tooltip）。
 * 原码仍留库，排障查详情抽屉 / 数据库。
 */
export function guardNoteTooltip(
  note: string | null | undefined,
): string | undefined {
  const labels = splitGuardNotes(note).map((item) => item.label)
  return labels.length ? labels.join('；') : undefined
}

/**
 * 把 `guard_note` 拆成逐条留痕。
 *
 * **未知码给中文兜底、不显示裸码**（17 期 T292 · R19）：留痕条目不丢
 * （仍占一条），只是展示文案不把 `MATCH_*` 之类的内部码摆上界面；
 * 排障仍可用 `code` 定位（`match-trace-guard-{code}` testid 不变）。
 */
export function splitGuardNotes(
  note: string | null | undefined,
): { code: string; label: string }[] {
  if (!note) return []
  return note
    .split(';')
    .map((item) => item.trim())
    .filter(Boolean)
    .map((code) => ({
      code,
      label: MATCH_GUARD_NOTE_LABEL[code] ?? MATCH_GUARD_UNKNOWN_LABEL,
    }))
}

/**
 * 解析 `diff_excerpt`（存的是 JSON 字符串，schema 见 anchor.build_diff_excerpt）。
 *
 * **解析失败返回 `null` 而不是抛错**：这是展示层，一条坏数据不该让抽屉白屏。
 */
export function parseDiffExcerpt(
  raw: string | null | undefined,
): MatchDiffExcerpt | null {
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>
    if (!parsed || typeof parsed !== 'object') return null
    return {
      diff_source: parsed.diff_source === 'unavailable' ? 'unavailable' : 'available',
      unavailable_reason:
        typeof parsed.unavailable_reason === 'string'
          ? parsed.unavailable_reason
          : null,
      hunks: Array.isArray(parsed.hunks) ? (parsed.hunks as MatchDiffHunk[]) : [],
      segments: Array.isArray(parsed.segments)
        ? (parsed.segments as MatchDiffSegment[])
        : [],
      degraded: parsed.degraded === true,
      degraded_reason:
        typeof parsed.degraded_reason === 'string' ? parsed.degraded_reason : null,
      old_line_count: Number(parsed.old_line_count ?? 0),
      new_line_count: Number(parsed.new_line_count ?? 0),
      added_count: Number(parsed.added_count ?? 0),
      removed_count: Number(parsed.removed_count ?? 0),
      summary: typeof parsed.summary === 'string' ? parsed.summary : '',
    }
  } catch {
    return null
  }
}

/** 传导链路的一跳（章节 id → 可读标题）。 */
export interface MatchChainHop {
  id: number
  title: string
  /** 标题查不到 → 降级显示 `—`（不露裸 `章节 #id`，R19）。 */
  fallback: boolean
}

/**
 * `graph_path`（只存章节 id，spec §4.1）→ 可读章节名链。
 *
 * **断链时降级**：章节改名 / 删除后标题查不到 → 显示 `—`
 * （19 期 T321a / 17-10：不露裸 `章节 #id`，R19）。
 */
export function buildChapterChain(
  ids: number[] | null | undefined,
  chapterTitles: Record<number, string>,
): MatchChainHop[] {
  if (!ids || !ids.length) return []
  return ids.map((id) => {
    const title = chapterTitles[id]
    const readable = title && title.trim() ? title : ''
    return {
      id,
      title: readable || '—',
      fallback: !readable,
    }
  })
}

/**
 * 导出 CSV（spec §3.5 表头筛选行的【⬇ 导出当前筛选】）。
 *
 * **导出的是「当前筛选结果的全量」，不是当前页**——antd Table 的分页
 * 只是显示层的切片。
 *
 * **加 UTF-8 BOM**（`\uFEFF`）：否则 Excel 打开中文列名是乱码。
 * BOM 写成转义而不是字面量——字面量在源码里不可见，编辑器一保存就可能丢掉。
 */
export function downloadMatchCsv(
  rows: {
    entity_name: string
    entity_type: string
    category: string
    impact_level: string
    confidence: number
    matched_target_name: string | null
    matched_target_type: string | null
    matched_target_id: number | null
    reasons: string[]
    root_chapter_title: string | null
    guard_note: string | null
  }[],
  fileName: string,
): void {
  const header = [
    '实体名称',
    '实体类型',
    '类别',
    '影响等级',
    '置信度',
    '匹配到的基线',
    '判定理由',
    '所属章节',
    '护栏留痕',
  ]
  const lines = rows.map((row) =>
    [
      row.entity_name,
      MATCH_ENTITY_TYPE_LABEL[row.entity_type] ?? row.entity_type,
      MATCH_CATEGORY_META[row.category]?.label ?? row.category,
      MATCH_IMPACT_META[row.impact_level]?.label ?? row.impact_level,
      row.confidence.toFixed(2),
      matchedTargetLabel(
        row.matched_target_type,
        row.matched_target_id,
        row.matched_target_name,
      ),
      collapseReason(row.reasons),
      row.root_chapter_title ?? '—',
      row.guard_note ?? '',
    ]
      .map(csvCell)
      .join(','),
  )
  const csv = [header.map(csvCell).join(','), ...lines].join('\r\n')
  const blob = new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = fileName
  anchor.click()
  URL.revokeObjectURL(url)
}

/**
 * **主表的一行**（15.5 期 T250）：批次视图与累加视图**共用**这一个形状。
 *
 * **为什么要归一化**：两种视图的数据源字段名不一样（批次视图是
 * `analysis_id` / `root_chapter_title`，累加视图是
 * `latest_analysis_id` / `source_chapter_title`）——不归一化就得在
 * 表格里写一堆三元判断，每个列都得判一次「我现在在哪个视图」。
 *
 * **归一化后表结构完全一致**，表格组件**不需要知道自己在哪个视图**。
 *
 * **字段类型与 `MatchEntity` 保持一致**（不是 `string`）：详情抽屉
 * `MatchTraceDrawer` 的 `row` prop 类型是 `MatchEntity`——类型放宽成
 * `string` 会让抽屉传不过去。
 */
export interface MatchTableRow {
  /** 行 id（批次视图 = 结果行 id；累加视图 = `latest_result_id`）。 */
  id: number
  /**
   * 该行**所属批次**。
   *
   * **详情抽屉按它查**（AC-414）：累加视图里这一行来自**最新批次**，
   * 不是当前树上那一条。
   */
  analysis_id: number
  root_chapter_id: number
  root_chapter_title: string | null
  entity_type: MatchEntity['entity_type']
  entity_name: string
  matched_target_type: MatchEntity['matched_target_type']
  matched_target_id: number | null
  matched_target_name: string | null
  category: MatchEntity['category']
  impact_level: MatchEntity['impact_level']
  confidence: number
  reasons: string[]
  diff_excerpt: string | null
  graph_path: number[] | null
  guard_note: string | null
  low_confidence: boolean
  /** 17 期 T291：是否被人工改判过（有改判痕迹 → 操作列显示【撤销改判】）。 */
  overridden: boolean
  /** 17 期 T291：护栏提示是否已处理（改判后为 true，护栏 Tag 不再显示）。 */
  guard_handled: boolean
  created_at: string
  /** 【来源批次】列的值（`B{n}`）；批次视图里恒为 `null`（不显示该列）。 */
  source_batch_label: string | null
  /** 【来源版本】列的值（`V{n}`，D8）；批次视图里恒为 `null`（不显示该列）。 */
  source_version_label: string | null
  /** 累加视图的历史轨迹（**含 `new`**）；批次视图里为空数组。 */
  batches: MatchBatchTrace[]
}

/** 批次视图的一行 → 主表行。 */
export function toTableRow(row: MatchEntity): MatchTableRow {
  return {
    id: row.id,
    analysis_id: row.analysis_id,
    root_chapter_id: row.root_chapter_id,
    root_chapter_title: row.root_chapter_title,
    entity_type: row.entity_type,
    entity_name: row.entity_name,
    matched_target_type: row.matched_target_type,
    matched_target_id: row.matched_target_id,
    matched_target_name: row.matched_target_name,
    category: row.category,
    impact_level: row.impact_level,
    confidence: row.confidence,
    reasons: row.reasons,
    diff_excerpt: row.diff_excerpt,
    graph_path: row.graph_path,
    guard_note: row.guard_note,
    low_confidence: row.low_confidence,
    // 17 期 T291：人工改判标识由 `MatchEntityOut` 下发，**原样透传**
    overridden: row.overridden,
    guard_handled: row.guard_handled,
    created_at: row.created_at,
    source_batch_label: null,
    source_version_label: null,
    batches: [],
  }
}

/**
 * 累加视图的一行 → 主表行。
 *
 * **来源批次标签**取轨迹里**最后一个**（= 最新批次，代表行就来自那一批）。
 *
 * **来源版本标签**直接用后端下发的 `source_document_version_label`
 * （`V{n}`）——前端不自己拼 `V`，避免与后端口径漂移（D8）。
 */
export function toAggregateTableRow(row: MatchAggregateRow): MatchTableRow {
  const latest = row.batches.length ? row.batches[row.batches.length - 1] : null
  return {
    id: row.latest_result_id,
    analysis_id: row.latest_analysis_id,
    root_chapter_id: row.source_chapter_id,
    root_chapter_title: row.source_chapter_title,
    entity_type: row.entity_type,
    entity_name: row.entity_name,
    matched_target_type: row.matched_target_type,
    matched_target_id: row.matched_target_id,
    matched_target_name: row.matched_target_name,
    category: row.category,
    impact_level: row.impact_level,
    confidence: row.confidence,
    reasons: row.reasons,
    // **累加视图没有 `diff_excerpt`**（后端聚合接口不返回该列）——
    // 详情抽屉会自己去拉单条详情，那里有完整证据段。
    diff_excerpt: null,
    graph_path: row.graph_path,
    guard_note: row.guard_note,
    low_confidence: row.low_confidence,
    // 17 期 T292：**已知限制**——累加接口（`MatchAggregateRowOut`）不下发改判标识，
    // 累加视图恒为 false；**改判只在批次视图可用**（另登 18 期评估：需给聚合
    // 接口补字段 + 契约 37→38，且聚合行改判语义有歧义）。
    overridden: false,
    guard_handled: false,
    created_at: latest?.created_at ?? '',
    source_batch_label: latest ? `B${latest.batch_no}` : null,
    source_version_label: row.source_document_version_label,
    batches: row.batches,
  }
}

/**
 * 批次轨迹的**可读文案**：`B1 变更 → B2 新增`。
 *
 * **必须含 `new`**（AC-412）：「B1 变更 → B2 新增 → B3 变更」是用户
 * 判断「这个实体到底怎么了」的唯一依据——少了 `new` 那段，用户看到的
 * 就是「凭空多了一次变更」。
 */
export function batchTraceLabel(batches: MatchBatchTrace[]): string {
  return batches
    .map(
      (item) =>
        `B${item.batch_no} ${MATCH_CATEGORY_META[item.category]?.label ?? item.category}`,
    )
    .join(' → ')
}
