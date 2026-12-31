/**
 * 结构化字段的**分点渲染**：序号胶囊 + 逐条正文。
 *
 * 12.8 期：`ui_elements` / `constraints` / `expected_results` 从「一整块文本」
 * 变成「逐条带序号」，视觉对齐用户截图（浅橙底圆形序号 + 正文）。
 *
 * **为什么不写进 `BaselineDetailPanel.tsx`**：那个文件已 423 行，
 * 再塞解析 + 样式会破 400 行阈值（`specs/验证约定.md` §4.3）。
 *
 * **为什么序号是纯视觉（`aria-hidden`）**：序号胶囊里的「1」对读屏器是噪声
 * ——读屏器读成「1 支持点击上传按钮上传文件」会让人以为正文里有个数字。
 * 序号由视觉承载，语义交给正文。
 *
 * **19 期 T311（AC-525）**：接受逐行来源标注 `annotations`——
 * 行文本命中 `content_fragment` 的行 → 浅绿底 + 左侧竖线 + 回写来源标。
 * **没有 provenance 时不传 `annotations`**：渲染与 12.8 期**逐字一致**
 * （既有 e2e 的 `to_have_text` 精确断言不受影响）。
 */

import { Tooltip, Typography } from 'antd'
import type { CSSProperties } from 'react'
import { formatTraceTime } from './baselineSourceTrace'
import { parseStructuredPoints } from './structuredPoints'

/** 序号胶囊配色（对齐用户截图）。 */
const BADGE_BG = '#FBE3C9'
/** 数字色比截图略深：浅底 + 浅字对比度不足（< 3:1），弱视场景读不清。 */
const BADGE_COLOR = '#A8631B'
const BADGE_SIZE = 18

/** 回写行高亮：浅绿底 + 左侧竖线（AC-525 · spec §6）。 */
const WRITEBACK_LINE_STYLE: CSSProperties = {
  background: '#f6ffed',
  borderLeft: '3px solid #52c41a',
  padding: '2px 6px',
  borderRadius: 2,
}

/**
 * 行级来源标注（19 期 T311 · AC-525）。
 *
 * 由 `BaselineDetailPanel` 按字段传进来（键 = `content_fragment` 的行文本）。
 * **只有回写来源**（`incremental_writeback`）才有行级标；推导 / 人工 / 存量
 * 没有 provenance → 不传、不标、也不显示「未知来源」。
 */
export interface ProvenanceLineAnnotation {
  /** 来源文档名；查不到为 `null`（不显示文档名，也不露内部 id）。 */
  documentName: string | null
  /** 分析批次 id —— 界面写成「分析 #13396」（按 18 期口径可读）。 */
  analysisId: number | null
  /** 写入时间（ISO 字符串；hover 展示）。 */
  writtenAt: string
}

/**
 * 回写来源标：默认「《文档名》· 回写」（文档名查不到时只显示「回写」），
 * hover 展示「分析 #<id> · 时间」。
 */
function ProvenanceBadge({
  annotation,
  field,
  index,
}: {
  annotation: ProvenanceLineAnnotation
  field: string
  index: number
}) {
  const label = annotation.documentName
    ? `《${annotation.documentName}》· 回写`
    : '回写'
  const hoverParts: string[] = []
  if (annotation.analysisId !== null) {
    hoverParts.push(`分析 #${annotation.analysisId}`)
  }
  const time = annotation.writtenAt ? formatTraceTime(annotation.writtenAt) : ''
  if (time) hoverParts.push(time)

  return (
    <Tooltip title={hoverParts.join(' · ') || undefined}>
      <span
        data-testid={`baseline-provenance-badge-${field}-${index}`}
        style={{
          marginLeft: 6,
          padding: '0 6px',
          borderRadius: 4,
          background: '#e6f4ff',
          border: '1px solid #91caff',
          color: '#0958d9',
          fontSize: 12,
          whiteSpace: 'nowrap',
        }}
      >
        {label}
      </span>
    </Tooltip>
  )
}

interface Props {
  /** 字段值原文。 */
  value: string
  /** 既有 testid（`baseline-detail-ui-elements` 等），**不能改**。 */
  testId: string
  /** 字段短名（`ui-elements` / `constraints` / `expected-results`），用于拼子 testid。 */
  slug: string
  /**
   * 19 期 T311：本字段的行级来源标注（键 = 行文本 `.trim()`）。
   * 无 provenance 时不传 → 渲染与旧版逐字一致。
   */
  annotations?: Record<string, ProvenanceLineAnnotation>
  /** 后端字段名（`field_name`，如 `constraints`），用于拼 provenance testid。 */
  field?: string
}

/**
 * 结构化字段的值渲染。
 *
 * **两条分支**：
 * - 条目 ≥ 2 → 分点列表（序号胶囊 + 逐条正文）；
 * - 条目 < 2 → **维持 12.7 的单行纯文本**。
 *
 * 第二条分支是**保命**的：12.7 期那 4 条既有 e2e 用
 * `to_have_text("用户名输入框、密码输入框、登录按钮")` 做**逐字**断言，
 * 一旦外层多包一个序号就会失配。详见 `structuredPoints.ts` 的说明。
 */
export default function StructuredPointList({
  value,
  testId,
  slug,
  annotations,
  field,
}: Props) {
  const items = parseStructuredPoints(value)

  if (items.length < 2) {
    const annotation = annotations?.[value.trim()]
    if (annotation && field) {
      // 单行带来源标：`testId` 元素仍是整段文本容器（既有断言兼容），
      // 高亮落在内层 `baseline-provenance-line-*` 上，来源标是它的兄弟节点。
      return (
        <div data-testid={testId} style={{ whiteSpace: 'pre-wrap' }}>
          <span
            data-testid={`baseline-provenance-line-${field}-1`}
            style={{ ...WRITEBACK_LINE_STYLE, whiteSpace: 'pre-wrap' }}
          >
            {value}
          </span>
          <ProvenanceBadge annotation={annotation} field={field} index={1} />
        </div>
      )
    }
    return (
      <Typography.Text style={{ whiteSpace: 'pre-wrap' }} data-testid={testId}>
        {value}
      </Typography.Text>
    )
  }

  return (
    <div data-testid={testId}>
      <div
        data-testid={`baseline-detail-points-${slug}`}
        style={{ display: 'flex', flexDirection: 'column', gap: 6 }}
      >
        {items.map((item, index) => {
          const annotation = annotations?.[item.trim()]
          const lineNo = index + 1
          return (
            <div
              key={`${slug}-${index}`}
              data-testid={`baseline-detail-point-${slug}-${lineNo}`}
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                gap: 8,
                ...(annotation ? WRITEBACK_LINE_STYLE : {}),
              }}
            >
              <span
                aria-hidden="true"
                data-testid={`baseline-detail-point-no-${slug}-${lineNo}`}
                style={{
                  flex: `0 0 ${BADGE_SIZE}px`,
                  width: BADGE_SIZE,
                  height: BADGE_SIZE,
                  lineHeight: `${BADGE_SIZE}px`,
                  borderRadius: '999px',
                  background: BADGE_BG,
                  color: BADGE_COLOR,
                  fontSize: 12,
                  textAlign: 'center',
                }}
              >
                {index + 1}
              </span>
              <span
                data-testid={
                  annotation && field
                    ? `baseline-provenance-line-${field}-${lineNo}`
                    : undefined
                }
                style={{ flex: 1, whiteSpace: 'pre-wrap' }}
              >
                {item}
              </span>
              {annotation && field ? (
                <ProvenanceBadge
                  annotation={annotation}
                  field={field}
                  index={lineNo}
                />
              ) : null}
            </div>
          )
        })}
      </div>
    </div>
  )
}
