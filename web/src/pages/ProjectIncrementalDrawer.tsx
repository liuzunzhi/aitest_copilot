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
import { useCallback, useEffect, useState } from 'react'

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

/** 抽屉内的两个 Tab（13.5 期 T211：物理顺序与默认落点解耦）。 */
type DrawerTabKey = 'overview' | 'impact'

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
  const analysisId = analysis?.id ?? null

  /**
   * Tab 受控状态（13.5 期 T211）。
   *
   * **带上 analysisId**：换一条分析记录时不需要 effect 复位——
   * 记录变了就视为没选过，自动落回「结论总览」（spec §3.7 默认落点不变）。
   */
  const [tabState, setTabState] = useState<{
    analysisId: number | null
    key: DrawerTabKey
  }>({ analysisId: null, key: 'overview' })
  const activeTab: DrawerTabKey =
    analysisId !== null && tabState.analysisId === analysisId
      ? tabState.key
      : 'overview'

  /**
   * 波及分析的统计（**只承载引导条要的波及实体数 + 草稿数**）。
   *
   * 同 Tab 的「待裁决冲突数」走独立状态（评审 P1-4），不混进这里。
   */
  const [impactStats, setImpactStats] = useState<{
    analysisId: number
    entityCount: number
    draftCount: number
  } | null>(null)
  const [pendingConflictCount, setPendingConflictCount] = useState(0)

  const currentImpactStats =
    analysisId !== null && impactStats?.analysisId === analysisId
      ? impactStats
      : null

  const switchTab = useCallback((key: DrawerTabKey) => {
    setTabState((current) => ({
      analysisId: analysisId ?? current.analysisId,
      key,
    }))
  }, [analysisId])

  const handleStatsChange = useCallback(
    (stats: { entityCount: number; draftCount: number }) => {
      if (analysisId === null) return
      setImpactStats({ analysisId, ...stats })
    },
    [analysisId],
  )

  const handlePendingCountChange = useCallback((count: number) => {
    setPendingConflictCount(count)
  }, [])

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
      {/* 引导条（13.5 期 T211 / D2 拍板）：放在【结论总览】Tab 顶部，
          不做抽屉全局横幅——它是「这一页该怎么看」的提示。 */}
      <Alert
        type="info"
        showIcon
        data-testid="impact-overview-guide"
        message="建议先确认波及范围，再看产出"
        description={
          <Space direction="vertical" size={2}>
            <span data-testid="impact-overview-guide-numbers">
              波及实体 {currentImpactStats ? `${currentImpactStats.entityCount} 个` : '—'} ·
              待处理草稿 {currentImpactStats ? `${currentImpactStats.draftCount} 个` : '—'} ·
              待裁决冲突 {pendingConflictCount} 条
              {currentImpactStats || isGuest
                ? null
                : '（打开 ① 变更波及分析后自动更新）'}
            </span>
            <span>
              变更实体清单 / 新增草稿 / 局部结论由第一遍分析<Typography.Text strong>自动产出</Typography.Text>
              ；第二遍裁决与「应用产出」需要你<Typography.Text strong>点按钮触发</Typography.Text>。
            </span>
          </Space>
        }
      />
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
        onPendingCountChange={handlePendingCountChange}
      />

      <IncrementalApply
        projectId={analysis.project_id}
        analysis={analysis}
        canWrite={canWrite}
        onChanged={onRefresh}
      />
    </Space>
  ) : null

  /**
   * Tab 物理顺序：**变更波及分析在前**（13.5 期 T211 / AC-333）。
   *
   * **默认落点仍是「结论总览」**（`activeTab` 初值 + 记录切换复位规则），
   * 顺序只表达「建议先看哪一步」，不改用户落点——5 个既有 e2e 都盯着
   * `incremental-conclusion-table`，换落点会让它们全部失效。
   */
  const tabItems = analysis
    ? [
        // 访客不渲染波及分析：这些端点对访客一律 403（spec §3.6）
        ...(isGuest
          ? []
          : [
              {
                key: 'impact',
                label: (
                  <span data-testid="incremental-tab-impact">① 变更波及分析</span>
                ),
                children: (
                  <IncrementalImpactPanel
                    analysis={analysis}
                    canWrite
                    onStatsChange={handleStatsChange}
                    onGoToDrafts={() => switchTab('overview')}
                  />
                ),
              },
            ]),
        {
          key: 'overview',
          label: (
            <span data-testid="incremental-tab-overview">
              {isGuest ? '结论总览与产出' : '② 结论总览与产出'}
            </span>
          ),
          children: overviewTab,
        },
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
          activeKey={activeTab}
          onChange={(key) => switchTab(key as DrawerTabKey)}
          items={tabItems}
          data-testid="incremental-drawer-tabs"
        />
      ) : null}
    </Drawer>
  )
}
