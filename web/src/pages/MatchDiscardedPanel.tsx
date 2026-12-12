import { Alert, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useState } from 'react'

import { fetchIncrementalAnalysis } from '../api'
import { errorMessage } from '../api/client'

interface Props {
  projectId: number
  analysisId: number
}

/** 一条丢弃明细（后端 `matcher.DiscardRecord.to_dict()` 原样落 `stats`）。 */
interface MatchDiscardedItem {
  code: string
  entity_type: string
  /** 被丢弃的**需求侧实体名**（Tab ③ 的「目标名」列）。 */
  entity_name: string
  /** 判定指向的基线目标（越界时可能是模型瞎编的 id）。 */
  target_type: string | null
  target_id: number | null
  reason: string
}

/**
 * 新链路写在 `incremental_analyses.stats` 里的丢弃明细（T241）。
 *
 * **为什么从 stats 读**：丢弃是「没落库的判定痕迹」，没有独立表；
 * 后端在 `matcher._stats()` 里把它随统计一起落 JSON，读侧复用既有
 * `GET /analyses/{id}`（端点零改动）。
 */
interface MatchDiscardedStats {
  match_discarded?: MatchDiscardedItem[]
  match_discarded_truncated?: boolean
  match_discarded_count?: number
}

function targetLabel(item: MatchDiscardedItem): string {
  if (item.target_type == null || item.target_id == null) return '—'
  return `${item.target_type} #${item.target_id}`
}

/**
 * Tab ③「未命中与丢弃」：逐条展示丢弃码 / 目标名 / 原因（15 期 T241）。
 *
 * **为什么要逐条而不是只给条数**：用户看到「丢了 27 条」无法判断是模型乱答、
 * 候选被收窄，还是运维侧词被剔除——三种原因的处置动作完全不同。
 * 明细里的 `reason` 就是后端护栏写下的原话。
 */
export default function MatchDiscardedPanel({ projectId, analysisId }: Props) {
  const [stats, setStats] = useState<MatchDiscardedStats | null>(null)
  // 初值 `true`：effect 里不写 `setLoading(true)`（避免 set-state-in-effect 警告）
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const analysis = await fetchIncrementalAnalysis(projectId, analysisId)
        if (cancelled) return
        // `AnalysisStats` 是旧链路的类型，新键只在本面板消费——局部窄化，不改 API 层
        setStats((analysis.stats ?? null) as unknown as MatchDiscardedStats | null)
        setError(null)
      } catch (err) {
        if (!cancelled) setError(errorMessage(err))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, analysisId])

  const items = stats?.match_discarded ?? []
  const truncated = stats?.match_discarded_truncated === true
  const count = stats?.match_discarded_count ?? items.length

  const columns: ColumnsType<MatchDiscardedItem> = [
    {
      title: '丢弃码',
      dataIndex: 'code',
      width: 260,
      render: (value: string, _row, index) => (
        <Tag color="volcano" data-testid={`match-discarded-code-${index}`}>
          {value}
        </Tag>
      ),
    },
    {
      title: '目标名',
      dataIndex: 'entity_name',
      width: 240,
      render: (value: string) => (
        <Typography.Text ellipsis style={{ maxWidth: 220, display: 'inline-block' }}>
          {value}
        </Typography.Text>
      ),
    },
    {
      title: '被判目标',
      key: 'target',
      width: 160,
      render: (_: unknown, row) => (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {targetLabel(row)}
        </Typography.Text>
      ),
    },
    {
      title: '原因',
      dataIndex: 'reason',
      render: (value: string) => <span>{value || '—'}</span>,
    },
  ]

  return (
    <div data-testid="match-discarded-panel">
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        {error ? (
          <Alert type="error" showIcon message={`丢弃明细加载失败：${error}`} />
        ) : (
          <Alert
            type="info"
            showIcon
            data-testid="match-discarded-summary"
            message={`本轮丢弃 ${count} 条${
              truncated ? '（明细超过 200 条，仅展示前 200 条）' : ''
            }`}
          />
        )}
        <Table<MatchDiscardedItem>
          rowKey={(_, index) => String(index ?? 0)}
          columns={columns}
          dataSource={items}
          loading={loading}
          pagination={false}
          size="small"
          locale={{ emptyText: '本轮没有被丢弃的条目' }}
          data-testid="match-discarded-table"
        />
      </Space>
    </div>
  )
}
