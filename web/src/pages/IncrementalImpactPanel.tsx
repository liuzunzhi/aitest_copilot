import {
  Alert,
  App as AntdApp,
  Collapse,
  Select,
  Space,
  Spin,
  Switch,
  Tag,
  Typography,
} from 'antd'
import { useCallback, useEffect, useMemo, useState } from 'react'

import {
  fetchIncrementalImpact,
  listBaselineFunctions,
  reviewImpactEntities,
} from '../api'
import type {
  ImpactEntity,
  IncrementalAnalysis,
  IncrementalImpactResult,
} from '../api'
import { errorMessage } from '../api/client'
import ChapterPicker from './ChapterPicker'
import ImpactEntityTable from './ImpactEntityTable'
import {
  impactSeedSourceTag,
  linkSourceTag,
  linkTypeTag,
  strengthTag,
} from './incrementalMeta'

interface Props {
  analysis: IncrementalAnalysis
  /** 评审回写（普通成员及以上可用；访客看不到本面板）。 */
  canWrite: boolean
}

/** 跳数上限下拉：后端只接受 1~3（越界会钳制，前端不给越界选项）。 */
const HOP_OPTIONS = [
  { value: 1, label: '1 跳' },
  { value: 2, label: '2 跳' },
  { value: 3, label: '3 跳' },
]

/**
 * 变更波及分析面板（13 期 T202）。
 *
 * **只读**：扫描结果阅后即焚（spec §1.2），不落库。
 * 唯一的写操作是「评审通过」——把勾选实体回写成基线标签（父级接口 T198）。
 *
 * **空态按固定顺序判定**（spec §7.4 备注）：
 * 先判基线资产（没有可映射的实体，谈种子没有意义）→ 再判种子 → 最后判扩散结果。
 */
export default function IncrementalImpactPanel({ analysis, canWrite }: Props) {
  const { message } = AntdApp.useApp()
  const projectId = analysis.project_id
  const analysisId = analysis.id

  const [data, setData] = useState<IncrementalImpactResult | null>(null)
  // 项目内有没有 active 的功能（没有就无从映射受影响实体）
  const [hasAssets, setHasAssets] = useState(true)
  // 初值 `true`：挂载后立刻要拉一次扫描，effect 里不必先置 loading
  const [loading, setLoading] = useState(true)
  const [reviewing, setReviewing] = useState(false)

  const [maxHops, setMaxHops] = useState(3)
  const [includeHistory, setIncludeHistory] = useState(false)
  const [manualChapterIds, setManualChapterIds] = useState<number[]>([])

  /** 一次扫描（评审通过后也要重扫，所以抽出来）。 */
  const loadScan = useCallback(async () => {
    const scan = await fetchIncrementalImpact(projectId, analysisId, {
      max_hops: maxHops,
      include_history: includeHistory,
      chapter_ids: manualChapterIds.length ? manualChapterIds.join(',') : undefined,
    })
    setData(scan)
  }, [projectId, analysisId, maxHops, includeHistory, manualChapterIds])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const [, functions] = await Promise.all([
          loadScan(),
          listBaselineFunctions(projectId, { status: 'active', page_size: 1 }),
        ])
        if (!cancelled) setHasAssets(functions.total > 0)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [loadScan, projectId, message])

  // 用户改条件 → 重新扫描。loading 在事件里置位（effect 体内不同步 setState）
  function changeHops(value: number) {
    setLoading(true)
    setMaxHops(value)
  }

  function changeHistory(value: boolean) {
    setLoading(true)
    setIncludeHistory(value)
  }

  function changeManualChapters(value: number | number[] | null) {
    setLoading(true)
    setManualChapterIds(Array.isArray(value) ? value : [])
  }

  const reviewSelected = useCallback(
    (selected: ImpactEntity[]) =>
      reviewImpactEntities(
        projectId,
        analysisId,
        selected.map((row) => ({
          target_type: row.target_type,
          target_id: row.target_id,
          label_type: row.label_type,
        })),
      ),
    [projectId, analysisId],
  )

  async function handleReview(selected: ImpactEntity[]) {
    setReviewing(true)
    try {
      const result = await reviewSelected(selected)
      if (result.reviewed_count) {
        message.success(`已评审回写 ${result.reviewed_count} 条基线标签`)
      }
      if (result.skipped_missing) {
        message.warning(`${result.skipped_missing} 条目标已归档，已跳过`)
      }
      await loadScan()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setReviewing(false)
    }
  }

  // `?? []` 每次渲染都是新数组，必须 memo 起来——否则下面的 useMemo
  // 依赖恒变（`react-hooks(exhaustive-deps)` 会报「changes every render」）
  const seeds = useMemo(() => data?.seeds ?? [], [data])
  const paths = useMemo(() => data?.paths ?? [], [data])
  const entities = useMemo(() => data?.entities ?? [], [data])

  const seedCounts = useMemo(() => {
    const counts: Record<string, number> = {
      analysis: 0,
      draft: 0,
      manual: 0,
      history: 0,
    }
    for (const seed of seeds) {
      counts[seed.source] = (counts[seed.source] ?? 0) + 1
    }
    return counts
  }, [seeds])

  const emptyText = useMemo(() => {
    if (!hasAssets) return '当前项目暂无基线功能/流程资产，无法映射受影响实体'
    if (!seeds.length) {
      // 手动勾了章节却一个种子都没有 = 勾的都不在当前文档版本里
      if (manualChapterIds.length) return '请勾选要探测的章节。'
      return '本次增量分析未找到包含new/changed/affected基线实体的章节，无法执行变更波及分析'
    }
    if (!entities.length) return '图谱扩散扫描完成，未找到关联波及章节与基线实体'
    return null
  }, [hasAssets, seeds.length, manualChapterIds.length, entities.length])

  const pathItems = paths.map((path) => ({
    key: `${path.from_chapter_id}-${path.to_chapter_id}`,
    label: (
      <Space size={6} wrap>
        <Typography.Text strong>{path.from_chapter_title || '—'}</Typography.Text>
        <span>→</span>
        <Typography.Text strong>{path.to_chapter_title || '—'}</Typography.Text>
        <Tag>{`第 ${path.hops} 跳`}</Tag>
        {strengthTag(path.strength)}
        <Typography.Text type="secondary">
          {path.path_confidence.toFixed(2)}
        </Typography.Text>
      </Space>
    ),
    // 逐跳明细：边类型 / 置信度 / 理由（理由为空显示「无」，与 12.5 期口径一致）
    children: (
      <Space direction="vertical" size={4} style={{ width: '100%' }}>
        {path.chain.map((edge, index) => (
          <Space
            key={`${index}-${edge.link_type}-${edge.confidence}`}
            size={6}
            wrap
          >
            <span>第 {index + 1} 跳</span>
            {linkTypeTag(edge.link_type)}
            {linkSourceTag(edge.source)}
            <Typography.Text type="secondary">
              置信 {edge.confidence.toFixed(2)}
            </Typography.Text>
            <Typography.Text type="secondary">
              理由：{edge.rationale ?? '无'}
            </Typography.Text>
          </Space>
        ))}
      </Space>
    ),
  }))

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }} data-testid="impact-panel">
      <Space wrap size={12}>
        <Typography.Text strong>手动补充种子章节</Typography.Text>
        <div style={{ minWidth: 260, maxHeight: 220, overflow: 'auto' }}>
          <ChapterPicker
            projectId={projectId}
            documentId={analysis.document_id}
            versionId={analysis.document_version_id}
            mode="multiple"
            value={manualChapterIds}
            onChange={changeManualChapters}
            testId="impact-chapter-tree"
          />
        </div>
        <Space size={6}>
          <Typography.Text>跳数上限</Typography.Text>
          <Select<number>
            style={{ width: 90 }}
            value={maxHops}
            options={HOP_OPTIONS}
            onChange={changeHops}
            data-testid="impact-hops-select"
          />
        </Space>
        <Space size={6}>
          <Switch
            checked={includeHistory}
            onChange={changeHistory}
            data-testid="impact-history-switch"
          />
          <Typography.Text>含历史分析</Typography.Text>
        </Space>
      </Space>

      <Typography.Text type="secondary" data-testid="impact-seed-summary">
        种子：结论 {seedCounts.analysis} 个 · 草稿 {seedCounts.draft} 个 · 手动补充{' '}
        {seedCounts.manual} 个
        {includeHistory ? ` · 历史合并 ${seedCounts.history} 个` : ''}
      </Typography.Text>

      {seeds.length ? (
        <Space wrap size={6} data-testid="impact-seed-list">
          {seeds.map((seed) => (
            <span key={seed.chapter_id} data-testid={`impact-seed-${seed.chapter_id}`}>
              <Tag>{seed.chapter_title || `#${seed.chapter_id}`}</Tag>
              {impactSeedSourceTag(seed.source)}
            </span>
          ))}
        </Space>
      ) : null}

      {loading && !data ? (
        <Spin />
      ) : (
        <>
          {emptyText ? (
            <Alert type="info" showIcon message={emptyText} data-testid="impact-empty" />
          ) : null}

          {paths.length ? (
            <div data-testid="impact-paths-section">
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                章节链路（{paths.length}）
              </Typography.Title>
              <Collapse
                size="small"
                items={pathItems}
                data-testid="impact-paths-collapse"
              />
            </div>
          ) : null}

          {entities.length ? (
            <ImpactEntityTable
              entities={entities}
              loading={loading}
              canWrite={canWrite}
              reviewing={reviewing}
              onReview={handleReview}
            />
          ) : null}
        </>
      )}
    </Space>
  )
}
