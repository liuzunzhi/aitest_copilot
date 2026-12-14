import {
  Alert,
  Descriptions,
  Drawer,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from 'antd'
import { useEffect, useState } from 'react'

import { fetchMatchRunLogs } from '../api'
import type { MatchRunLog } from '../api'
import { errorMessage } from '../api/client'

interface Props {
  open: boolean
  projectId: number
  analysisId: number | null
  onClose: () => void
}

/** 毫秒 → 人话（`1.2 秒` / `350 毫秒`）。 */
function formatLatency(ms: number): string {
  if (ms < 1000) return `${ms} 毫秒`
  return `${(ms / 1000).toFixed(1)} 秒`
}

/**
 * 模型运行留痕抽屉（15 期 T245）。
 *
 * **它查的是 `llm_run_logs`（模型调用留痕），不是 `audit_logs`（用户操作审计）**：
 * - 模型调用留痕：本轮调了几次模型、耗时多久、失败没有——**成本与排查用**；
 * - 用户操作审计：谁在何时做了什么操作——**责任追溯用**。
 *
 * **一条 = 一次任务**（一次匹配的全程），不是一次 HTTP 调用，
 * 所以列表通常是**一条**而不是「每个实体一条」。
 */
export default function MatchRunLogDrawer({
  open,
  projectId,
  analysisId,
  onClose,
}: Props) {
  const [rows, setRows] = useState<MatchRunLog[]>([])
  /**
   * 加载态。
   *
   * **初值 `true`**（T201 起立下的规矩）：`useEffect` 里**只**在异步请求
   * 完成后调 `setState`——同步调 `setLoading(true)` 会触发
   * `react(set-state-in-effect)` 告警。
   */
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || analysisId == null) return
    let cancelled = false
    void (async () => {
      try {
        const page = await fetchMatchRunLogs(projectId, analysisId, {
          page_size: 50,
        })
        if (!cancelled) {
          setRows(page.items)
          setLoadError(null)
        }
      } catch (error) {
        if (!cancelled) setLoadError(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [open, projectId, analysisId])

  return (
    <Drawer
      title="运行留痕（模型调用）"
      width={920}
      open={open}
      onClose={onClose}
      data-testid="match-run-log-drawer"
    >
      <Space direction="vertical" size={16} style={{ width: '100%' }}>
        <Alert
          type="info"
          showIcon
          message="这里记的是本轮分析的模型调用（次数 / 耗时 / 状态），不是用户操作审计。"
          description="一条留痕 = 一次任务（一次匹配的全程），不是一次 HTTP 调用。"
        />

        {loadError ? (
          <Alert
            type="warning"
            showIcon
            data-testid="match-run-log-error"
            message={`留痕加载失败：${loadError}`}
          />
        ) : null}

        <Spin spinning={loading}>
          <Table
            size="small"
            rowKey="id"
            dataSource={rows}
            pagination={false}
            locale={{ emptyText: '本轮分析还没有模型调用留痕' }}
            data-testid="match-run-log-table"
            columns={[
              {
                title: '任务类型',
                dataIndex: 'task_type',
                key: 'task_type',
                render: (value: string) => (
                  <Tag color="blue" data-testid={`match-run-log-task-${value}`}>
                    {value}
                  </Tag>
                ),
              },
              {
                title: '模型配置',
                dataIndex: 'provider_name',
                key: 'provider',
                render: (value: string, row: MatchRunLog) => (
                  <Descriptions
                    size="small"
                    column={1}
                    items={[
                      { key: 'p', label: '配置', children: value },
                      { key: 'm', label: '模型', children: row.model },
                    ]}
                  />
                ),
              },
              {
                title: '调用次数',
                dataIndex: 'call_count',
                key: 'call_count',
                align: 'right',
              },
              {
                title: '耗时',
                dataIndex: 'latency_ms',
                key: 'latency_ms',
                align: 'right',
                render: (value: number) => formatLatency(value),
              },
              {
                title: '状态',
                dataIndex: 'status',
                key: 'status',
                render: (value: string) => (
                  <Tag
                    color={value === 'succeeded' ? 'green' : 'red'}
                    data-testid={`match-run-log-status-${value}`}
                  >
                    {value === 'succeeded' ? '成功' : '失败'}
                  </Tag>
                ),
              },
              {
                title: '错误',
                dataIndex: 'error_message',
                key: 'error',
                render: (value: string | null, row: MatchRunLog) =>
                  value ? (
                    <Typography.Text type="danger" style={{ fontSize: 12 }}>
                      {`${row.error_code ?? ''} ${value}`.trim()}
                    </Typography.Text>
                  ) : (
                    '—'
                  ),
              },
            ]}
          />
        </Spin>
      </Space>
    </Drawer>
  )
}
