/**
 * 新链路匹配的**实时日志面板**（15 期 T245）。
 *
 * **为什么单独一个组件而不是复用 `AiProgressLog`**：
 * 12.9 期的 `AiProgressLog` 是给「从文档推导基线」用的——那一版的进度行
 * 说的是「**章**」（第 3/12 章 · 4.2 登录 → 新增 1 模块 2 功能）。
 * 新链路的进度粒度是「**实体**」（第 3/30 个实体 · 账号密码登录），
 * 文案与状态口径都不同，套用同一套「章」的说法会把用户带偏。
 * 组件**照搬既有的滚动实现**（只滚自己 / 不碰 `window`），不复用文案。
 *
 * **只滚自己，绝不碰 `window`**（12.8 期 T162.5 踩过的坑）：
 * 用 `scrollIntoView` 把面板拉进视口 → **整页被拽回顶部、左树一起滚走**。
 * 这里只对**滚动容器自己**写 `scrollTop`。
 *
 * **自动滚底 + 暂停**：新行出现时滚到底部；用户一旦**主动往上滑**就暂停——
 * 否则用户想回看第 2 个实体时会被一直拽回底部。
 */

import { useCallback, useEffect, useRef } from 'react'
import { Typography } from 'antd'

import type { MatchProgress } from '../api'

interface Props {
  /** 进度快照（`null` = 还没拿到第一份）。 */
  progress: MatchProgress | null
  /** 任务尚未初始化（后端 404）——显示「正在初始化」而不是报错。 */
  initializing: boolean
  /** 容器 testid。 */
  testId?: string
}

/**
 * 把一条进度行排成一句人话。
 *
 * **口径与后端一致**：`logs[i].index` 是「已处理到第几个实体」，
 * `title` 是那个实体的名字——它来自**规则抽取**的需求侧实体
 * （不是章节标题），所以这里不说「章」而说「实体」。
 */
function formatLine(line: MatchProgress['logs'][number]): string {
  return `第 ${line.index}/${line.total} 个实体 · ${line.title}`
}

export default function MatchProgressLog({
  progress,
  initializing,
  testId = 'match-progress-log',
}: Props) {
  const scrollRef = useRef<HTMLDivElement>(null)
  /** 用户是否主动往上滑过（`true` → 暂停自动滚动）。 */
  const pausedRef = useRef(false)
  /** 程序自己滚底时置位，用来把「程序滚动」和「用户滚动」区分开。 */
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
   * 判定用「离底部还有距离」而不是「scrollTop 变小了」——
   * 后者在程序滚底时也会成立，会把自动滚动误杀。
   */
  const handleScroll = useCallback(() => {
    const box = scrollRef.current
    if (!box) return
    if (autoScrollRef.current) return
    const distanceToBottom = box.scrollHeight - box.scrollTop - box.clientHeight
    if (distanceToBottom > 8) {
      pausedRef.current = true
    } else if (pausedRef.current) {
      pausedRef.current = false
    }
  }, [])

  const logs = progress?.logs ?? []

  // 行数变化 → 自动滚到底（除非用户已暂停）。
  //
  // 依赖用 `logs.length` 而不是 `logs` 本身：数组每次轮询都是新引用，
  // 用 `logs` 会导致每次父组件重渲染都重跑这个 effect。
  useEffect(() => {
    if (pausedRef.current) return
    scrollToBottom()
  }, [logs.length, scrollToBottom])

  const failed = progress?.status === 'failed'
  const finished = progress?.status === 'succeeded'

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
          maxHeight: 220,
          overflowY: 'auto',
          padding: '8px 12px',
          background: '#fafafa',
        }}
      >
        {initializing ? (
          <Typography.Text type="secondary" data-testid={`${testId}-initializing`}>
            正在初始化任务，进度稍后出现…
          </Typography.Text>
        ) : logs.length === 0 ? (
          <Typography.Text type="secondary" data-testid={`${testId}-empty`}>
            正在准备匹配…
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
                paddingLeft: Math.max(0, (line.level - 1) * 12),
                color: '#262626',
                whiteSpace: 'pre-wrap',
                wordBreak: 'break-all',
              }}
              title={line.title}
            >
              {formatLine(line)}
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
          {`已完成 ${progress?.completed ?? 0}/${progress?.total ?? 0} 个实体`}
        </Typography.Text>
        {failed && progress?.error_message ? (
          <Typography.Text
            type="danger"
            style={{ fontSize: 12 }}
            data-testid={`${testId}-error`}
          >
            {progress.error_message}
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
