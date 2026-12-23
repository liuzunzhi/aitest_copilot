import { Alert, Collapse, Space, Table, Tag, Tooltip, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useState } from 'react'

import { fetchIncrementalAnalysis } from '../api'
import { errorMessage } from '../api/client'

interface Props {
  projectId: number
  analysisId: number
}

/** 一条丢弃明细（后端 `matcher.DiscardRecord.to_dict()` + 读侧注入的 `target_name`）。 */
interface MatchDiscardedItem {
  code: string
  entity_type: string
  /** 被丢弃的**需求侧实体名**（Tab ③ 的「目标名」列）。 */
  entity_name: string
  /** 判定指向的基线目标（越界时可能是模型瞎编的 id）。 */
  target_type: string | null
  target_id: number | null
  reason: string
  /** 16 期 T278：读侧补的目标实体名；查不到为 null（前端显示「—」）。 */
  target_name?: string | null
}

/**
 * 新链路写在 `incremental_analyses.stats` 里的丢弃明细。
 *
 * **为什么从 stats 读**：丢弃是「没落库的判定痕迹」，没有独立表；
 * 后端在 `matcher._stats()` 里把它随统计一起落 JSON，读侧复用既有
 * `GET /analyses/{id}`（端点零改动）。
 *
 * **16 期 T278 拆两类**（AC-477）：`match_discarded` 只放**实体丢弃**（真失败），
 * 候选剔除（正常过滤）另放 `match_filtered`，各带计数与截断标记。
 */
interface MatchDiscardedStats {
  match_discarded?: MatchDiscardedItem[]
  match_discarded_truncated?: boolean
  match_discarded_count?: number
  match_filtered?: MatchDiscardedItem[]
  match_filtered_truncated?: boolean
  match_filtered_count?: number
}

/** 每页条数（16 期 T279 · AC-467：25 条 → 2 页）。 */
const PAGE_SIZE = 20
/** 后端明细封顶值（`matcher.MAX_DISCARDED_DETAILS`）。 */
const DETAIL_CAP = 200
/** 「原因」列固定宽（AC-468：单行省略，不把表格撑开）。 */
const REASON_COLUMN_WIDTH = 320

/**
 * 丢弃码 → 中文（16 期 T279 · AC-465）。
 *
 * 原码不丢：悬浮 Tooltip 里可见。未知码**原样显示**（不吞信息）。
 */
const CODE_LABELS: Record<string, string> = {
  MATCH_TARGET_OUT_OF_CANDIDATES: '目标不在候选清单',
  MATCH_CONTRADICTORY: '判定自相矛盾',
  MATCH_NO_REASON: '未给出理由',
  MATCH_LOW_CONFIDENCE: '置信度偏低',
  MATCH_BAD_OUTPUT: '模型输出不可用',
  MATCH_CANDIDATE_OPS_SIDE: '运维侧候选（同名不同域）',
  MATCH_CANDIDATE_ENTRY: '入口/页面类候选降权',
}

/** 目标类型 → 中文（「判定结果」列）。 */
const TARGET_TYPE_LABELS: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
}

function codeLabel(code: string): string {
  return CODE_LABELS[code] ?? code
}

/**
 * 「判定结果」列（16 期 T279 · AC-466）：
 * 读侧补的 `target_name` 优先（`功能「账号密码登录」`），查不到显示「—」。
 */
function targetLabel(item: MatchDiscardedItem): string {
  if (item.target_type == null || item.target_id == null) return '—'
  if (!item.target_name) return '—'
  const typeLabel = TARGET_TYPE_LABELS[item.target_type] ?? item.target_type
  return `${typeLabel}「${item.target_name}」`
}

/** 构造明细表列；`tidPrefix` 区分主表与候选剔除表（避免 testid 撞车）。 */
function buildColumns(tidPrefix: string): ColumnsType<MatchDiscardedItem> {
  return [
    {
      title: '丢弃原因',
      dataIndex: 'code',
      width: 220,
      render: (value: string, _row, index) => (
        // 中文 + 悬浮看原码（AC-465）
        <Tooltip title={value}>
          <Tag color="volcano" data-testid={`${tidPrefix}-code-${index}`}>
            {codeLabel(value)}
          </Tag>
        </Tooltip>
      ),
    },
    {
      // 不设 width：tableLayout=fixed 下由这一列吸收剩余宽度，其余列宽保持稳定
      title: '目标名',
      dataIndex: 'entity_name',
      render: (value: string) => (
        <Tooltip title={value}>
          <Typography.Text ellipsis style={{ maxWidth: 220, display: 'inline-block' }}>
            {value}
          </Typography.Text>
        </Tooltip>
      ),
    },
    {
      title: '判定结果',
      key: 'target',
      width: 200,
      render: (_: unknown, row) => (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {targetLabel(row)}
        </Typography.Text>
      ),
    },
    {
      title: '原因',
      dataIndex: 'reason',
      width: REASON_COLUMN_WIDTH,
      render: (value: string, _row, index) => {
        const text = value || '—'
        return (
          // 单行省略 + 悬浮看全文（AC-468）
          <Tooltip title={text}>
            <span
              data-testid={`${tidPrefix}-reason-${index}`}
              style={{
                display: 'inline-block',
                maxWidth: REASON_COLUMN_WIDTH - 24,
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                verticalAlign: 'bottom',
              }}
            >
              {text}
            </span>
          </Tooltip>
        )
      },
    },
  ]
}

/**
 * Tab ③「未命中与丢弃」：逐条展示丢弃原因 / 目标名 / 判定结果（15 期 T241；16 期 T279 改版）。
 *
 * **16 期 T279 的四件事**：
 * - **两类分离**（AC-478）：默认只列**实体丢弃**（真失败）；候选剔除（正常过滤）
 *   折叠成一条汇总「本轮过滤候选 N 次」；
 * - **丢弃码中文化**（AC-465）：中文 + 悬浮看原码；
 * - **判定结果可读**（AC-466）：读侧补的实体名，查不到显示「—」；
 * - **分页 + 原因列单行省略**（AC-467 / AC-468 / AC-476）：每页 20 条，
 *   截断时提示条写「仅展示前 200 条」（与表格总条数一致）。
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

  // 实体丢弃（真失败，默认列出）
  const items = stats?.match_discarded ?? []
  const truncated = stats?.match_discarded_truncated === true
  const count = stats?.match_discarded_count ?? items.length
  // 候选剔除（正常过滤，折叠成汇总）
  const filteredItems = stats?.match_filtered ?? []
  const filteredTruncated = stats?.match_filtered_truncated === true
  const filteredCount = stats?.match_filtered_count ?? filteredItems.length

  const pagination = {
    pageSize: PAGE_SIZE,
    showSizeChanger: false,
    showTotal: (total: number) => `共 ${total} 条`,
  }
  const columns = buildColumns('match-discarded')
  const filteredColumns = buildColumns('match-filtered')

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
              truncated ? `（仅展示前 ${DETAIL_CAP} 条）` : ''
            }`}
          />
        )}
        <Table<MatchDiscardedItem>
          rowKey={(_, index) => String(index ?? 0)}
          columns={columns}
          dataSource={items}
          loading={loading}
          pagination={pagination}
          tableLayout="fixed"
          size="small"
          locale={{ emptyText: '本轮没有被丢弃的条目' }}
          data-testid="match-discarded-table"
        />
        {filteredCount > 0 ? (
          <Collapse
            size="small"
            items={[
              {
                key: 'filtered',
                label: (
                  <span data-testid="match-discarded-filtered-summary">
                    本轮过滤候选 {filteredCount} 次
                    {filteredTruncated ? `（仅展示前 ${DETAIL_CAP} 条）` : ''}
                  </span>
                ),
                children: (
                  <Table<MatchDiscardedItem>
                    rowKey={(_, index) => String(index ?? 0)}
                    columns={filteredColumns}
                    dataSource={filteredItems}
                    pagination={pagination}
                    tableLayout="fixed"
                    size="small"
                    locale={{ emptyText: '本轮没有被过滤的候选' }}
                    data-testid="match-filtered-table"
                  />
                ),
              },
            ]}
          />
        ) : null}
      </Space>
    </div>
  )
}
