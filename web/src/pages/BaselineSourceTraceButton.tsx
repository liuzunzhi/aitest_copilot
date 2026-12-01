/**
 * 详情面板标题行右侧的【来源】按钮（12.8 期）。
 *
 * **为什么单独一个文件**：`BaselineDetailPanel.tsx` 原本 418 行，
 * 加上这个按钮的渲染 + 长注释会到 514 行——破了 400 行的拆分阈值
 * （`specs/验证约定.md` §4.3），也超出了本期 spec §8 承诺的 450 行。
 * 按钮是**纯展示**，与面板的表格渲染无关，拆出去正合适。
 */

import { Button, Tooltip } from 'antd'
import { buildSourceTooltip } from './baselineSourceTrace'
import type { SourceTraceFields } from './baselineSourceTrace'

interface Props {
  /** 气泡数据（三层实体都有，只是可能为空）。 */
  entity: SourceTraceFields
  /** 文档 id → 文档名。取不到的名字不会展示，避免暴露内部 id。 */
  documentNames: Record<number, string>
}

/**
 * 【来源】按钮 + 黑气泡。
 *
 * **悬浮显示一句话溯源**——一句话讲清「这东西哪来的」，
 * 而面板表格里的「来源类型 / 来源文档 / 来源章节 / 来源方式」四行给的是
 * **结构化追溯键**。两者粒度不同，**并存**（不是替换关系）：
 * 删掉那四行会直接破坏 12.6 期 e2e 的三条既有断言。
 *
 * **为什么按钮在标题行而不是表格里**：`baseline-detail-title` 的 testid
 * 被既有 e2e 用 `to_have_text(名字)` 精确断言，按钮一旦塞进标题元素里，
 * 文本就变成「账号密码登录来源」而失配。所以按钮是标题的**兄弟节点**。
 *
 * **Tooltip 的气泡懒挂载**（rc-tooltip 默认 `forceRender=false`）：
 * 未悬浮时不在 DOM 里——这样面板的 `inner_text()` 不会多出气泡文案，
 * 也不会撞上「面板内无裸 id」的既有断言。
 */
export default function BaselineSourceTraceButton({ entity, documentNames }: Props) {
  const text = buildSourceTooltip(entity, documentNames)
  return (
    <Tooltip
      /**
       * `topRight`：气泡右边缘对齐按钮右边缘、向上展开。
       *
       * **为什么不用默认的 `top`**（居中对齐）：按钮贴着详情面板的右边缘，
       * 居中展开会让气泡右半截跑出视口（1600 宽下实测被裁）。
       */
      placement="topRight"
      title={
        /**
         * `maxWidth: 240` + `display: inline-block`：长文案在气泡内折行。
         *
         * antd 只在 `title` 传**字符串**时才套默认的 `maxWidth: 250px`；
         * 传 React 节点就得自己限宽，否则「由《…》文档推导生成 · …」
         * 会拉成一整行、把气泡顶出屏幕。
         */
        <span
          data-testid="baseline-detail-source-tooltip"
          style={{ display: 'inline-block', maxWidth: 240 }}
        >
          {text}
        </span>
      }
    >
      <Button
        size="small"
        color="primary"
        variant="outlined"
        aria-label="查看来源"
        data-testid="baseline-detail-source-btn"
      >
        来源
      </Button>
    </Tooltip>
  )
}
