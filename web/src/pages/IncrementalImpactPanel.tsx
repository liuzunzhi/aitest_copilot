import {
  Alert,
  App as AntdApp,
  Popover,
  Select,
  Space,
  Spin,
  Switch,
  Table,
  Tag,
  Typography,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useCallback, useEffect, useMemo, useState } from 'react'

import {
  fetchIncrementalImpact,
  fetchNewDrafts,
  listBaselineFunctions,
  listChapters,
  reviewImpactEntities,
} from '../api'
import type {
  Chapter,
  ImpactEntity,
  ImpactPath,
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
  buildTitleMap,
  filterAutoSeedIds,
  filterEntitiesByLabels,
  findChapterParentChain,
} from './impactChapterIndex'

interface Props {
  analysis: IncrementalAnalysis
  /** 评审回写（普通成员及以上可用；访客看不到本面板）。 */
  canWrite: boolean
  /**
   * 「去处理」跳转（13.5 期 T210 / AC-332）：切到【结论总览 · 新增草稿】。
   *
   * Tab 是抽屉管的——面板只发事件，不自己改路由。
   */
  onGoToDrafts?: () => void
  /**
   * 扫描统计上报（13.5 期 T211 / plan §2.7 决策 A）。
   *
   * 引导条在【结论总览】Tab，只有抽屉能同时看到两边；
   * 实体数与草稿数都从这里交出去，**抽屉不再单独发扫描 / 草稿请求**。
   */
  onStatsChange?: (stats: { entityCount: number; draftCount: number }) => void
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
export default function IncrementalImpactPanel({
  analysis,
  canWrite,
  onGoToDrafts,
  onStatsChange,
}: Props) {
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
  /** 表的展开状态（受控：表 → 树联动时要补祖先链）。 */
  const [treeExpandedKeys, setTreeExpandedKeys] = useState<string[]>([])
  /**
   * 要高亮的**链路行**（13.5 期 T208 表 → 链路联动）。
   *
   * key 形如 `{from}-{to}`；`null` 表示没有高亮行。
   */
  const [focusPathKey, setFocusPathKey] = useState<string | null>(null)

  /**
   * 待处理草稿数（13.5 期 T210 / AC-332 / AC-334）。
   *
   * **复用既有端点** `GET /new-drafts?status=pending` 的 `total`：
   * 只取 1 条（`page_size: 1`）就够拿总数，零新增端点。
   */
  const [draftCount, setDraftCount] = useState(0)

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
        const [, functions, chapterTree, drafts] = await Promise.all([
          loadScan(),
          listBaselineFunctions(projectId, { status: 'active', page_size: 1 }),
          // 章节树：13.5 期 T207 的树要显示标签与徽标，需要完整章节结构
          listChapters(projectId, analysis.document_id, analysis.document_version_id),
          // T210：草稿计数复用既有端点，只取 1 条拿 total
          fetchNewDrafts(projectId, analysisId, { status: 'pending', page_size: 1 }),
        ])
        if (cancelled) return
        setHasAssets(functions.total > 0)
        setChapters(chapterTree)
        setDraftCount(drafts.total)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [loadScan, projectId, analysisId, message, analysis.document_id, analysis.document_version_id])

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
    // 表 → 链路：高亮「到达该实体所在章节」的那条链路。
    // 种子（hops=0）没有入边，`via_chapters` 只有自己 → 不高亮链路。
    if (row.hops > 0 && row.via_chapters.length >= 2) {
      setFocusPathKey(
        `${row.via_chapters[row.via_chapters.length - 2]}-${row.chapter_id}`,
      )
    } else {
      setFocusPathKey(null)
    }
  }

  /**
   * 链路 → 表：点链路行 → 实体表聚焦该路径的**终点章节**。
   *
   * 为什么聚焦终点：`paths` 的语义是「从 A 扩散到 B」，
   * 受影响实体归属于 **B**（A 是传导来源）。
   */
  function focusPath(path: ImpactPath) {
    setFocusChapterId(path.to_chapter_id)
    setFocusPathKey(`${path.from_chapter_id}-${path.to_chapter_id}`)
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
  /**
   * 章节 id → 标题（实体表「传导路径 / 溯源」列用，13.5 期 T208）。
   */
  const titleMap = useMemo(() => buildTitleMap(data), [data])
  /**
   * 章节 id → 传导链（`null` = 回溯断链）。
   *
   * 直接用索引里的 `chain`：它已经是 `traceChain` 的结果（成功是链、断链是 `null`），
   * 另算一遍会多一次回溯、还可能和后端口径漂移。
   */
  const chainMap = useMemo(() => {
    const map = new Map<number, number[] | null>()
    for (const [chapterId, aggregate] of aggregateMap) {
      map.set(chapterId, aggregate.chain)
    }
    return map
  }, [aggregateMap])

  /**
   * 把「波及实体数 + 待处理草稿数」上报给抽屉的引导条（13.5 期 T211）。
   *
   * **草稿数一并上报**：T210 已在这个面板里取过 `GET /new-drafts` 的 `total`，
   * 让抽屉再发一次同样的请求既重复又可能两个数不一致。
   */
  useEffect(() => {
    if (!data) return
    onStatsChange?.({ entityCount: data.stats.entity_count, draftCount })
  }, [data, draftCount, onStatsChange])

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

  /**
   * 链路表列（13.5 期 T208）。
   *
   * **逐跳明细放 Popover**（D3 拍板）：Collapse 的非活动面板不渲染子节点，
   * e2e 必须先点开才能断言（13 期 §8.4 的坑）。表格 + Popover 让
   * 「链路总览」默认可见，明细按需展开。
   */
  const pathColumns: ColumnsType<ImpactPath> = [
    {
      title: '起点章节',
      dataIndex: 'from_chapter_title',
      render: (value: string) => value || '—',
    },
    {
      title: '终点章节',
      dataIndex: 'to_chapter_title',
      render: (value: string) => value || '—',
    },
    {
      title: '跳数',
      dataIndex: 'hops',
      width: 80,
      render: (value: number) => `第 ${value} 跳`,
    },
    {
      title: '强度',
      dataIndex: 'strength',
      width: 80,
      render: (value: string) => strengthTag(value),
    },
    {
      title: '置信度',
      dataIndex: 'path_confidence',
      width: 90,
      render: (value: number) => value.toFixed(2),
    },
    {
      title: '明细',
      key: 'detail',
      width: 80,
      /**
       * 逐跳明细：边类型 / 来源 / 置信度 / 理由（理由为空显示「无」，
       * 与 12.5 期口径一致）。
       */
      render: (_, path) => (
        <Popover
          title="逐跳明细"
          content={
            <Space direction="vertical" size={4} style={{ maxWidth: 420 }}>
              {path.chain.length ? (
                path.chain.map((edge, index) => (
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
                ))
              ) : (
                <Typography.Text type="secondary">无逐跳明细</Typography.Text>
              )}
            </Space>
          }
        >
          <Typography.Link
            data-testid={`impact-path-detail-${path.from_chapter_id}-${path.to_chapter_id}`}
          >
            查看
          </Typography.Link>
        </Popover>
      ),
    },
  ]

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
        <Space direction="vertical" size={2}>
          <Typography.Text strong>章节与派生标签</Typography.Text>
          {/* 勾选语义必须在**动手之前**讲清：勾选不是「打标签」，是「补种子」 */}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            勾选章节 = 把它加入本次扫描的种子（优先于自动识别）；取消勾选即恢复自动结果。
          </Typography.Text>
        </Space>
        <div style={{ minWidth: 320, maxHeight: 260, overflow: 'auto' }}>
          <ImpactChapterTree
            chapters={chapters}
            aggregateMap={aggregateMap}
            selectedKeys={highlightChapterId !== null ? [highlightChapterId] : []}
            expandedKeys={treeExpandedKeys.length ? treeExpandedKeys : undefined}
            onSelect={focusChapter}
            checkable
            checkedKeys={manualChapterIds}
            // 自动种子不能被手动补充覆盖；勾父级时的**级联**也在这里兜住。
            onCheck={(ids) => changeManualChapters(filterAutoSeedIds(ids, aggregateMap))}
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
              {/* 容器 testid 沿用旧名 `impact-paths-collapse`（D3 硬约束）：
                  13 期 e2e 用它定位，改名会破既有用例。 */}
              <div data-testid="impact-paths-collapse">
                <Table<ImpactPath>
                  size="small"
                  rowKey={(path) =>
                    `${path.from_chapter_id}-${path.to_chapter_id}`
                  }
                  columns={pathColumns}
                  dataSource={paths}
                  pagination={false}
                  data-testid="impact-path-table"
                  rowClassName={(path) =>
                    focusPathKey ===
                    `${path.from_chapter_id}-${path.to_chapter_id}`
                      ? 'impact-entity-row-focused'
                      : ''
                  }
                  onRow={(path) => ({
                    'data-testid': `impact-path-row-${path.from_chapter_id}-${path.to_chapter_id}`,
                    onClick: () => focusPath(path),
                    style: { cursor: 'pointer' },
                  })}
                />
              </div>
            </div>
          ) : null}

          {/* T210：即使实体为空也要渲染实体表——空态文案要区分
              「都没有」与「只是基线外新实体，见草稿面板」，
              而这两种情形只能由表内的说明条 + 计数条说清楚。 */}
          {emptyText ? null : (
            <ImpactEntityTable
              entities={filteredEntities}
              loading={loading}
              canWrite={canWrite}
              reviewing={reviewing}
              onReview={handleReview}
              focusChapterId={focusChapterId}
              onRowFocus={focusRow}
              titleMap={titleMap}
              chainMap={chainMap}
              draftCount={draftCount}
              onGoToDrafts={onGoToDrafts}
            />
          )}
        </>
      )}
    </Space>
  )
}
