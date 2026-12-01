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
 */

import { Typography } from 'antd'
import { parseStructuredPoints } from './structuredPoints'

/** 序号胶囊配色（对齐用户截图）。 */
const BADGE_BG = '#FBE3C9'
/** 数字色比截图略深：浅底 + 浅字对比度不足（< 3:1），弱视场景读不清。 */
const BADGE_COLOR = '#A8631B'
const BADGE_SIZE = 18

interface Props {
  /** 字段值原文。 */
  value: string
  /** 既有 testid（`baseline-detail-ui-elements` 等），**不能改**。 */
  testId: string
  /** 字段短名（`ui-elements` / `constraints` / `expected-results`），用于拼子 testid。 */
  slug: string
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
export default function StructuredPointList({ value, testId, slug }: Props) {
  const items = parseStructuredPoints(value)

  if (items.length < 2) {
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
        {items.map((item, index) => (
          <div
            key={`${slug}-${index}`}
            data-testid={`baseline-detail-point-${slug}-${index + 1}`}
            style={{ display: 'flex', alignItems: 'flex-start', gap: 8 }}
          >
            <span
              aria-hidden="true"
              data-testid={`baseline-detail-point-no-${slug}-${index + 1}`}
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
            <span style={{ flex: 1, whiteSpace: 'pre-wrap' }}>{item}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
