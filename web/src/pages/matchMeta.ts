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
 * **优先显示名字**：目标已删除时名字查不到 → 回退成 `功能 #id`
 * （裸 id 只在名字取不到时出现，不作为常态）。
 */
export function matchedTargetLabel(
  targetType: string | null | undefined,
  targetId: number | null | undefined,
  targetName: string | null | undefined,
): string {
  if (targetType == null || targetId == null) return '—'
  const typeLabel = MATCH_ENTITY_TYPE_LABEL[targetType] ?? targetType
  return targetName ? `${typeLabel} · ${targetName}` : `${typeLabel} #${targetId}`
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
