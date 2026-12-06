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
  listChapters,
  reviewImpactEntities,
} from '../api'
import type {
  Chapter,
  ImpactEntity,
  IncrementalAnalysis,
  IncrementalImpactResult,
} from '../api'
import { errorMessage } from '../api/client'
import ImpactChapterTree from './ImpactChapterTree'
import ImpactEntityTable from './ImpactEntityTable'
import {
  IMPACT_SEED_BADGE_META,
  LABEL_META,
  impactSeedSourceTag,
  linkSourceTag,
  linkTypeTag,
  strengthTag,
} from './incrementalMeta'
import {
  buildChapterIndex,
  filterEntitiesByLabels,
  findChapterParentChain,
} from './impactChapterIndex'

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

/** 可筛选的实体标签（**不含 `new`**：`new` 不在实体表里，见 spec §3.6）。 */
const FILTERABLE_LABELS = ['changed', 'affected', 'unchanged']

/**
 * 筛选标签的**语义色**（选中态用 `variant="filled"`，色相不变）。
 *
 * **为什么不用 `CheckableTag`**：它没有 `color` 属性（选中态只有
 * `ant-tag-checkable-checked` 的主色样式），四个语义标签会**全变成主色**——
 * 「变更」和「未变更」就分不出来了。
 *
 * **改用 antd v6 的 `variant`**：未选中 = `outlined`（描边）、
 * 选中 = `filled`（实心），**语义色始终保留**——
 * 一眼能看出「哪些标签正在生效」。
 */
const FILTER_LABEL_COLOR: Record<string, string> = {
  changed: 'orange',
  affected: 'blue',
  unchanged: 'default',
}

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

  // ---- 13.5 期 T207：标签墙筛选 + 树/表双向联动 ----
  /** 章节树（`listChapters` 的嵌套结构）。 */
  const [chapters, setChapters] = useState<Chapter[]>([])
  /** 选中的实体标签（**AND 关系**，多选）。 */
  const [activeLabels, setActiveLabels] = useState<string[]>([])
  /** 选中的种子来源（**AND 关系**，多选）。 */
  const [activeSeedSources, setActiveSeedSources] = useState<string[]>([])
  /** 树 → 表：要聚焦的章节。 */
  const [focusChapterId, setFocusChapterId] = useState<number | null>(null)
  /** 表 → 树：要高亮的章节（与 `focusChapterId` 分开，避免互相覆盖）。 */
  const [highlightChapterId, setHighlightChapterId] = useState<number | null>(null)
  /** 树的展开状态（受控：表 → 树联动时要补祖先链）。 */
  const [treeExpandedKeys, setTreeExpandedKeys] = useState<string[]>([])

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
        const [, functions, chapterTree] = await Promise.all([
          loadScan(),
          listBaselineFunctions(projectId, { status: 'active', page_size: 1 }),
          // 章节树：13.5 期 T207 的树要显示标签与徽标，需要完整章节结构
          listChapters(projectId, analysis.document_id, analysis.document_version_id),
        ])
        if (cancelled) return
        setHasAssets(functions.total > 0)
        setChapters(chapterTree)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [loadScan, projectId, message, analysis.document_id, analysis.document_version_id])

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

  // ---- 13.5 期 T207：筛选与联动 ----

  /**
   * 切换一个标签的筛选状态（**多选、AND 关系**）。
   *
   * 再点一次 = 取消该标签的筛选。
   */
  function toggleLabel(label: string) {
    setActiveLabels((current) =>
      current.includes(label)
        ? current.filter((item) => item !== label)
        : [...current, label],
    )
  }

  /** 切换一个种子来源的筛选状态（多选、AND 关系）。 */
  function toggleSeedSource(source: string) {
    setActiveSeedSources((current) =>
      current.includes(source)
        ? current.filter((item) => item !== source)
        : [...current, source],
    )
  }

  /**
   * 树 → 表：点树节点 → 实体表聚焦该章节。
   *
   * **不清空筛选**——用户点树是想「看这一章」，不是「改筛选条件」。
   */
  function focusChapter(chapterId: number) {
    setFocusChapterId(chapterId)
  }

  /**
   * 表 → 树：点实体行 → 树上对应章节高亮 + **展开它的父级链**。
   *
   * **为什么要补祖先链**：antd `Tree` 的受控 `expandedKeys` 不会自动展开
   * 父级——不补的话目标节点藏在折叠的父级里，用户看不到「高亮在哪」。
   */
  function focusRow(row: ImpactEntity) {
    setHighlightChapterId(row.chapter_id)
    const chain = findChapterParentChain(chapters, row.chapter_id)
    setTreeExpandedKeys((current) => {
      const next = new Set(current)
      for (const id of chain) next.add(String(id))
      return [...next]
    })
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

  /**
   * 章节聚合索引（13.5 期 T205）：树节点要显示标签 + 徽标，
   * 实体表要显示可读章节名，都从这份索引取。
   */
  const aggregateMap = useMemo(() => buildChapterIndex(data), [data])

  /** 按标签筛选后的实体（**AND 关系**；未筛选时原样返回）。 */
  const filteredEntities = useMemo(
    () => filterEntitiesByLabels(entities, activeLabels),
    [entities, activeLabels],
  )

  /** 实际出现的种子来源（有章节才有值）——筛选下拉只列这些。 */
  const presentSeedSources = useMemo(() => {
    const sources = new Set<string>()
    for (const seed of seeds) sources.add(seed.source)
    return [...sources]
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
      {/* ---- 标签墙（可点选筛选）---- */}
      <div>
        <Typography.Text strong>按标签筛选</Typography.Text>
        <Space wrap size={6} style={{ marginLeft: 8 }} data-testid="impact-filter-labels">
          {FILTERABLE_LABELS.map((label) => {
            const active = activeLabels.includes(label)
            return (
              <Tag
                key={label}
                color={FILTER_LABEL_COLOR[label] ?? LABEL_META[label]?.color ?? 'default'}
                variant={active ? 'filled' : 'outlined'}
                onClick={() => toggleLabel(label)}
                data-testid={`impact-filter-tag-${label}`}
                style={{ cursor: 'pointer' }}
                aria-pressed={active}
              >
                {LABEL_META[label]?.label ?? label}
              </Tag>
            )
          })}
          {presentSeedSources.map((source) => {
            const active = activeSeedSources.includes(source)
            return (
              <Tag
                key={source}
                color={IMPACT_SEED_BADGE_META[source]?.color ?? 'default'}
                variant={active ? 'filled' : 'outlined'}
                onClick={() => toggleSeedSource(source)}
                data-testid={`impact-filter-seed-${source}`}
                style={{ cursor: 'pointer' }}
                aria-pressed={active}
              >
                {IMPACT_SEED_BADGE_META[source]?.label ?? source}
              </Tag>
            )
          })}
        </Space>
        {(activeLabels.length > 0 || activeSeedSources.length > 0) ? (
          <Typography.Text type="secondary" style={{ marginLeft: 8 }}>
            已筛选{activeLabels.length + activeSeedSources.length}项，再点一次取消
          </Typography.Text>
        ) : null}
      </div>

      <Space wrap size={12}>
        <Typography.Text strong>手动补充种子章节</Typography.Text>
        <div style={{ minWidth: 320, maxHeight: 260, overflow: 'auto' }}>
          <ImpactChapterTree
            chapters={chapters}
            aggregateMap={aggregateMap}
            selectedKeys={highlightChapterId !== null ? [highlightChapterId] : []}
            expandedKeys={treeExpandedKeys.length ? treeExpandedKeys : undefined}
            onSelect={focusChapter}
            checkable
            checkedKeys={manualChapterIds}
            onCheck={(ids) => changeManualChapters(ids)}
            activeLabels={activeLabels}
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

          {filteredEntities.length || entities.length ? (
            <ImpactEntityTable
              entities={filteredEntities}
              loading={loading}
              canWrite={canWrite}
              reviewing={reviewing}
              onReview={handleReview}
              focusChapterId={focusChapterId}
              onRowFocus={focusRow}
            />
          ) : null}
        </>
      )}
    </Space>
  )
}
