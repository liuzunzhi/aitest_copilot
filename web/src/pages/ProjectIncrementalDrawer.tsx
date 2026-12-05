import {
  Alert,
  App as AntdApp,
  Descriptions,
  Drawer,
  Space,
  Table,
  Tabs,
  Typography,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useState } from 'react'

import { fetchChangedEntities } from '../api'
import type {
  ChangedEntity,
  DiscardedConclusion,
  IncrementalAnalysis,
  IncrementalConclusion,
} from '../api'
import { errorMessage } from '../api/client'
import IncrementalApply from './IncrementalApply'
import IncrementalImpactPanel from './IncrementalImpactPanel'
import IncrementalSecondPass from './IncrementalSecondPass'
import NewDraftPanel from './NewDraftPanel'
import {
  DISCARD_LABELS,
  GRANULARITY_LABEL,
  TEMPLATE_LABEL,
  labelTag,
  secondPassStatusTag,
  statusTag,
  targetLabel,
} from './incrementalMeta'

interface Props {
  open: boolean
  analysis: IncrementalAnalysis | null
  conclusions: IncrementalConclusion[]
  loading: boolean
  /** 触发第二遍与裁决限项目管理员。 */
  canWrite: boolean
  /** 访客（`role='guest'`）：不渲染波及分析 Tab，也不拉变更实体 / 草稿清单。 */
  isGuest: boolean
  onClose: () => void
  /** 第二遍跑完后刷新父级持有的分析详情。 */
  onRefresh: () => void
}

/**
 * 【本次变更实体清单】（13 期 T202）。
 *
 * **独立分页**：不复用抽屉父级那个 `page_size=200` 的结论数组——
 * 结论表是「第一遍落库的全部结论」，实体清单是「本次要纳入回归范围的实体」，
 * 两者口径不同，共用一个数组迟早一边改了另一边没改（spec F16）。
 */
function ChangedEntitySection({
  projectId,
  analysisId,
}: {
  projectId: number
  analysisId: number
}) {
  const { message } = AntdApp.useApp()
  const [items, setItems] = useState<ChangedEntity[]>([])
  const [total, setTotal] = useState(0)
  // 初值 `true`：挂载后立刻要拉一次，effect 里不必先置 loading
  const [loading, setLoading] = useState(true)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const result = await fetchChangedEntities(projectId, analysisId, {
          page,
          page_size: pageSize,
        })
        if (!cancelled) {
          setItems(result.items)
          setTotal(result.total)
        }
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, analysisId, page, pageSize, message])

  function changePage(nextPage: number, nextSize: number) {
    setLoading(true)
    setPage(nextPage)
    setPageSize(nextSize)
  }

  const columns: ColumnsType<ChangedEntity> = [
    {
      title: '基线名称',
      key: 'target',
      render: (_, row) => (
        <span title={`#${row.target_id}`}>
          {targetLabel(row.target_type, row.target_id, row.target_name)}
        </span>
      ),
    },
    {
      title: '标签',
      dataIndex: 'label_type',
      width: 90,
      render: (value: string) => labelTag(value),
    },
    { title: '章节', dataIndex: 'chapter_title', width: 160 },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 90,
      render: (value: number | null) => (value === null ? '—' : value.toFixed(2)),
    },
    {
      title: '理由',
      dataIndex: 'rationale',
      render: (value: string | null) => value ?? '—',
    },
  ]

  return (
    <Table<ChangedEntity>
      size="small"
      rowKey={(row) => `${row.target_type}-${row.target_id}`}
      columns={columns}
      dataSource={items}
      loading={loading}
      pagination={{
        current: page,
        pageSize,
        total,
        size: 'small',
        showSizeChanger: true,
        onChange: changePage,
      }}
      locale={{ emptyText: '本次分析未识别出变更基线实体' }}
      data-testid="incremental-changed-entity-table"
    />
  )
}

/** 一次分析的详情抽屉：结论总览 + 变更波及分析两个 Tab。 */
export default function ProjectIncrementalDrawer({
  open,
  analysis,
  conclusions,
  loading,
  canWrite,
  isGuest,
  onClose,
  onRefresh,
}: Props) {
  const conclusionColumns: ColumnsType<IncrementalConclusion> = [
    { title: '章节', dataIndex: 'chapter_title' },
    {
      title: '目标',
      dataIndex: 'target_id',
      width: 220,
      // 12.10 期：名称优先，ID 只在 tooltip 里（用户要求「不许显示裸 ID」）
      render: (targetId: number, row) => (
        <span
          data-testid={`incremental-conclusion-target-${row.id}`}
          title={`#${targetId}`}
        >
          {targetLabel(row.target_type, targetId, row.target_name)}
        </span>
      ),
    },
    {
      title: '标签',
      dataIndex: 'label_type',
      width: 90,
      render: (labelType: string) => labelTag(labelType),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 90,
      render: (value: number | null) => (value === null ? '—' : value.toFixed(2)),
    },
    { title: '理由', dataIndex: 'rationale', render: (value: string | null) => value ?? '—' },
  ]

  const discardedColumns: ColumnsType<DiscardedConclusion> = [
    { title: '章节', dataIndex: 'chapter_title' },
    {
      title: '目标',
      dataIndex: 'target_id',
      width: 220,
      render: (targetId: number, row) => (
        <span title={`#${targetId}`}>
          {targetLabel(row.target_type, targetId, row.target_name)}
        </span>
      ),
    },
    {
      title: '原标签',
      dataIndex: 'label_type',
      width: 90,
      render: (labelType: string) => labelTag(labelType),
    },
    { title: '丢弃原因', dataIndex: 'code', render: (code: string) => DISCARD_LABELS[code] ?? code },
  ]

  const stats = analysis?.stats
  // 12.10 期 T181.5：失败章节的标题（部分成功时告诉用户哪些没跑成）
  const failedChapterTitles = (stats?.failed_chapters ?? []).map(
    (item) => item.chapter_title,
  )

  const overviewTab = analysis ? (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Descriptions size="small" column={2} bordered>
        <Descriptions.Item label="状态">{statusTag(analysis.status)}</Descriptions.Item>
        <Descriptions.Item label="切分粒度">
          {analysis.split_granularity === 'chapter'
            ? GRANULARITY_LABEL
            : analysis.split_granularity}
        </Descriptions.Item>
        <Descriptions.Item label="模板">
          {analysis.template_name ?? TEMPLATE_LABEL}
        </Descriptions.Item>
        <Descriptions.Item label="供应商">{analysis.provider}</Descriptions.Item>
        <Descriptions.Item label="基线快照">
          {analysis.baseline_revision_version ?? '—'}
        </Descriptions.Item>
        <Descriptions.Item label="文档版本">
          {analysis.document_name ?? '—'} · V{analysis.document_version_no ?? '—'}
        </Descriptions.Item>
        <Descriptions.Item label="章节数">{stats?.chapter_count ?? 0}</Descriptions.Item>
        {stats?.baseline_target_count !== undefined ? (
          <Descriptions.Item label="可对照目标">
            <span data-testid="incremental-baseline-target-count">
              {stats.baseline_target_count} 条
            </span>
          </Descriptions.Item>
        ) : null}
        <Descriptions.Item label="结论 / 丢弃">
          {stats?.conclusion_count ?? 0} / {stats?.discarded_count ?? 0}
        </Descriptions.Item>
        <Descriptions.Item label="发起时间">
          {new Date(analysis.created_at).toLocaleString()}
        </Descriptions.Item>
        <Descriptions.Item label="结束时间">
          {analysis.finished_at ? new Date(analysis.finished_at).toLocaleString() : '—'}
        </Descriptions.Item>
        <Descriptions.Item label="第二遍">
          {secondPassStatusTag(analysis.second_pass_status)}
        </Descriptions.Item>
        <Descriptions.Item label="第二遍结束时间">
          {analysis.second_pass_finished_at
            ? new Date(analysis.second_pass_finished_at).toLocaleString()
            : '—'}
        </Descriptions.Item>
      </Descriptions>

      {analysis.status === 'failed' ? (
        <Alert
          type="error"
          showIcon
          data-testid="incremental-failure-alert"
          message={analysis.error_message ?? analysis.error_code ?? '分析失败'}
          description={
            stats?.failed_chapter_title
              ? `失败章节：${stats.failed_chapter_title}；已完成章节的结论已保留。`
              : '已完成章节的结论已保留，可先排查模板或模型返回。'
          }
        />
      ) : null}

      {analysis.status === 'partial' ? (
        <Alert
          type="warning"
          showIcon
          data-testid="incremental-partial-alert"
          message={
            analysis.error_message ??
            `${stats?.failed_chapter_count ?? 0} 个章节分析失败，其余章节的结论已保留`
          }
          description={
            failedChapterTitles.length
              ? `未完成的章节：${failedChapterTitles.join('、')}。可稍后重新发起分析补全。`
              : '已完成章节的结论已保留，可继续执行第二遍。'
          }
        />
      ) : null}

      <div data-testid="incremental-changed-entities">
        <Typography.Title level={5} style={{ marginTop: 0 }}>
          本次变更实体清单
        </Typography.Title>
        {isGuest ? (
          // 访客调这两个接口会被后端拒绝（403 GUEST_NOT_ALLOWED），
          // 与其让用户看到报错，不如直接说明权限边界。
          <Typography.Text type="secondary">
            访客无权限查看变更实体清单与新增草稿。
          </Typography.Text>
        ) : (
          <Space direction="vertical" size={16} style={{ width: '100%' }}>
            <div>
              <Typography.Text strong>已识别变更实体</Typography.Text>
              <ChangedEntitySection
                projectId={analysis.project_id}
                analysisId={analysis.id}
              />
            </div>
            <NewDraftPanel
              projectId={analysis.project_id}
              analysisId={analysis.id}
              documentId={analysis.document_id}
              documentVersionId={analysis.document_version_id}
              canWrite={!isGuest}
              onChanged={onRefresh}
            />
          </Space>
        )}
      </div>

      <div>
        <Typography.Title level={5} style={{ marginTop: 0 }}>
          局部结论
        </Typography.Title>
        <Table<IncrementalConclusion>
          size="small"
          rowKey="id"
          columns={conclusionColumns}
          dataSource={conclusions}
          pagination={false}
          loading={loading}
          locale={{ emptyText: '本次分析没有可落库的结论' }}
          data-testid="incremental-conclusion-table"
        />
      </div>

      {stats?.discarded?.length ? (
        <div>
          <Typography.Title level={5} style={{ marginTop: 0 }}>
            丢弃明细
          </Typography.Title>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
            丢弃的结论只留痕，不写业务表；其中「新增」由第二遍统一处理。
          </Typography.Paragraph>
          <Table<DiscardedConclusion>
            size="small"
            rowKey={(row) => `${row.chapter_id}-${row.target_type}-${row.target_id}-${row.code}`}
            columns={discardedColumns}
            dataSource={stats.discarded}
            pagination={false}
            data-testid="incremental-discarded-table"
          />
        </div>
      ) : null}

      <IncrementalSecondPass
        projectId={analysis.project_id}
        analysis={analysis}
        canWrite={canWrite}
        onChanged={onRefresh}
      />

      <IncrementalApply
        projectId={analysis.project_id}
        analysis={analysis}
        canWrite={canWrite}
        onChanged={onRefresh}
      />
    </Space>
  ) : null

  const tabItems = analysis
    ? [
        {
          key: 'overview',
          label: <span data-testid="incremental-tab-overview">结论总览</span>,
          children: overviewTab,
        },
        // 访客不渲染波及分析：这些端点对访客一律 403（spec §3.6）
        ...(isGuest
          ? []
          : [
              {
                key: 'impact',
                label: <span data-testid="incremental-tab-impact">变更波及分析</span>,
                children: (
                  <IncrementalImpactPanel analysis={analysis} canWrite />
                ),
              },
            ]),
      ]
    : []

  return (
    <Drawer
      title={analysis ? `分析记录 #${analysis.id}` : '分析记录'}
      width={920}
      open={open}
      onClose={onClose}
      loading={loading}
    >
      {analysis ? (
        <Tabs
          defaultActiveKey="overview"
          items={tabItems}
          data-testid="incremental-drawer-tabs"
        />
      ) : null}
    </Drawer>
  )
}
