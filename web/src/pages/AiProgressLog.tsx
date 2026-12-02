/**
 * 长耗时 AI 任务的**进度日志窗口**（12.9 期）。
 *
 * 纯展示：数据全部由父组件传入，本组件**不发任何请求**。
 *
 * **只滚自己，绝不碰 `window`**（12.8 期 T162.5 踩过的坑）：
 * 那一版用 `scrollIntoView` 把面板拉进视口 → **整页被拽回顶部、左树一起滚走**，
 * 用户反而看不见刚点的是哪个节点，当场被打回。
 * 这里只对**滚动容器自己**写 `scrollTop`。
 *
 * **自动滚底 + 暂停**：
 * 新行出现时滚到底部；但用户一旦**主动往上滑**就暂停——
 * 否则用户想回看第 2 章时会被一直拽回底部。
 * 「主动」用「滚到底部之外」判定：程序滚底也会离开底部，
 * 所以要用一个标记把程序滚动与用户滚动区分开。
 */

import { useCallback, useEffect, useRef } from 'react'
import { Typography } from 'antd'
import type { AiProgressLogLine, AiProgressStatus } from './aiProgress'
import {
  buildProgressSummary,
  formatProgressLine,
  isTerminalStatus,
} from './aiProgress'

interface Props {
  /** 已完成的进度行（按顺序）。 */
  logs: AiProgressLogLine[]
  /** 当前状态——决定末尾是否显示结论行。 */
  status: AiProgressStatus
  /** 总章数。 */
  total: number
  /** 已完成章数。 */
  completed: number
  /** 失败原因（仅 `status === 'failed'` 时展示）。 */
  errorMessage?: string | null
  /** 容器 testid。 */
  testId?: string
}

export default function AiProgressLog({
  logs,
  status,
  total,
  completed,
  errorMessage,
  testId = 'ai-progress-log',
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null)
  /**
   * 用户是否主动往上滑过。
   *
   * `true` → 暂停自动滚动；用户自己滚回底部 → 恢复。
   */
  const pausedRef = useRef(false)
  /**
   * 程序自己滚底时置位，用来把「程序滚动」和「用户滚动」区分开——
   * 否则程序每次滚底都会被误判成「用户往上滑」，自动滚动随即失效。
   */
  const autoScrollRef = useRef(false)

  const scrollToBottom = useCallback(() => {
    const box = scrollRef.current
    if (!box) return
    autoScrollRef.current = true
    box.scrollTop = box.scrollHeight
    autoScrollRef.current = false
  }, [])

  /**
   * 用户滚动 → 判断是不是「往上滑」。
   *
   * 用 `onScroll` 而不是 `onWheel`：`onScroll` 在任何滚动方式下都触发，
   * 拖动滚动条、键盘、触摸都能覆盖到。
   *
   * 判定用「离底部还有距离」而不是「scrollTop 变小了」——
   * 后者在程序滚底时也会成立，会把自动滚动误杀。
   */
  const handleScroll = useCallback(() => {
    const box = scrollRef.current
    if (!box) return
    if (autoScrollRef.current) return
    const distanceToBottom = box.scrollHeight - box.scrollTop - box.clientHeight
    if (distanceToBottom > 8) {
      // 离开底部 → 用户想往上翻，暂停自动滚动
      pausedRef.current = true
    } else if (pausedRef.current) {
      // 回到底部 → 恢复自动滚动
      pausedRef.current = false
    }
  }, [])

  // 行数变化 → 自动滚到底（除非用户已暂停）。
  //
  // 依赖用 `logs.length` 而不是 `logs` 本身：数组每次轮询都是新引用，
  // 用 `logs` 会导致每次父组件重渲染都重跑这个 effect。
  useEffect(() => {
    if (pausedRef.current) return
    scrollToBottom()
  }, [logs.length, scrollToBottom])

  const failed = status === 'failed'
  const finished = isTerminalStatus(status)

  return (
    <div
      style={{
        border: '1px solid #f0f0f0',
        borderRadius: 6,
        overflow: 'hidden',
      }}
    >
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        data-testid={testId}
        style={{
          // 12.8 期 T162.5 的定稿：`maxHeight` + `overflowY` 让它**自己**成为
          // 滚动容器。缺一不可——没有 `overflowY` 就不是滚动容器，
          // 写 `scrollTop` 是空操作；没有 `maxHeight` 就永远不会滚。
          maxHeight: 220,
          overflowY: 'auto',
          padding: '8px 12px',
          background: '#fafafa',
        }}
      >
        {logs.length === 0 ? (
          <Typography.Text type="secondary" data-testid={`${testId}-empty`}>
            准备中…
          </Typography.Text>
        ) : (
          logs.map((line) => (
            <div
              key={`${line.index}-${line.title}`}
              data-testid={`${testId}-line-${line.index}`}
              style={{
                fontFamily: 'monospace',
                fontSize: 12,
                lineHeight: '20px',
                // 层级只做缩进，不参与文案（标题自带 `4.2` 这样的编号）
                paddingLeft: Math.max(0, (line.level - 1) * 12),
                color: line.skipped_reason ? '#8c8c8c' : '#262626',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-all',
              }}
              title={line.title}
            >
              {formatProgressLine(line)}
            </div>
          ))
        )}
      </div>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 8,
          padding: '6px 12px',
          borderTop: '1px solid #f0f0f0',
          background: '#fff',
        }}
      >
        <Typography.Text
          type="secondary"
          style={{ fontSize: 12 }}
          data-testid={`${testId}-status`}
        >
          {buildProgressSummary(total, completed)}
        </Typography.Text>
        {failed && errorMessage ? (
          <Typography.Text
            type="danger"
            style={{ fontSize: 12 }}
            data-testid={`${testId}-error`}
          >
            {errorMessage}
          </Typography.Text>
        ) : finished ? (
          <Typography.Text
            type="secondary"
            style={{ fontSize: 12 }}
            data-testid={`${testId}-done`}
          >
            已完成
          </Typography.Text>
        ) : null}
      </div>
    </div>
  )
}
