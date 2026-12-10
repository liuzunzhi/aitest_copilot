import {
  Alert,
  App as AntdApp,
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
  fetchNewDrafts,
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
import ImpactTraceDrawer from './ImpactTraceDrawer'
import {
  IMPACT_SEED_BADGE_META,
  LABEL_META,
  impactSeedSourceTag,
} from './incrementalMeta'
import {
  buildChapterIndex,
  buildTitleMap,
  filterEntitiesByLabels,
  findChapterParentChain,
} from './impactChapterIndex'

interface Props {
  analysis: IncrementalAnalysis
  /** 评审回写（普通成员及以上可用；访客看不到本面板）。 */
  canWrite: boolean
  /**
   * 「去处理」跳转（13.5 期 T210 / AC-332）。
   *
   * **14 期 T226 改为滚动定位**：单 Tab 之后草稿面板与本面板**同页共存**，
   * 不再需要切 Tab —— 抽屉收到事件后滚到草稿面板即可。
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
  /** 分析统计（上下文截断标记从这里取）。 */
  const stats = analysis.stats

  const [data, setData] = useState<IncrementalImpactResult | null>(null)
  // 项目内有没有 active 的功能（没有就无从映射受影响实体）
  const [hasAssets, setHasAssets] = useState(true)
  // 初值 `true`：挂载后立刻要拉一次扫描，effect 里不必先置 loading
  const [loading, setLoading] = useState(true)
  const [reviewing, setReviewing] = useState(false)

  const [maxHops, setMaxHops] = useState(3)
  const [includeHistory, setIncludeHistory] = useState(false)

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
   * 待查看溯源的实体（14 期 T226 / AC-362）。
   *
   * **`null` = 抽屉关闭**。抽屉内容是**只读**的，
   * 本面板是它的持有者——因为抽屉要传 `paths` / `titleMap`，
   * 这两份数据都在本面板手里。
   */
  const [traceEntity, setTraceEntity] = useState<ImpactEntity | null>(null)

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
    })
    setData(scan)
  }, [projectId, analysisId, maxHops, includeHistory])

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
   *
   * **14 期 T226：不再高亮链路行**——独立链路区已删（14 期 D3），
   * 链路改由溯源抽屉展示，没有「链路行」可高亮了。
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
      return '本次增量分析未找到包含new/changed/affected基线实体的章节，无法执行变更波及分析'
    }
    if (!entities.length) return '图谱扩散扫描完成，未找到关联波及章节与基线实体'
    return null
  }, [hasAssets, seeds.length, entities.length])

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }} data-testid="impact-panel">
      {/*
        上下文截断的统一提示（14 期 T226 / 上游 §5.4.5）。

        **两个布尔合并成一条文案**（上游 §7.1 固定口径）：
        `context_count_truncated`（数量超上限）与 `context_budget_truncated`
        （预算不够）**任一为真**就显示同一条——
        不为每个字段各写一套，也不只判断其中一个。

        **放在面板顶部**（不是实体表里）：这两个标记是**整次分析**的状态，
        放在某张表上方会让人误以为「只是这张表被截断了」。

        **文案逐字固定**（上游 §7.1）：前端不得为两个字段分别写提示。
      */}
      {stats?.context_count_truncated || stats?.context_budget_truncated ? (
        <Alert
          type="warning"
          showIcon
          data-testid="impact-context-truncated"
          message="因上下文长度限制，部分引用章节参考信息已被截断"
        />
      ) : null}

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
          {/*
            14 期 T226：章节树改为**只读**（D3 拍板删除手动选种子）。
            点树节点仍是「聚焦该章节的实体」——那不是改扫描范围，是定位。
          */}
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            点章节可定位该章的实体；本次扫描范围由分析结果自动确定。
          </Typography.Text>
        </Space>
        <div style={{ minWidth: 320, maxHeight: 260, overflow: 'auto' }}>
          <ImpactChapterTree
            chapters={chapters}
            aggregateMap={aggregateMap}
            selectedKeys={highlightChapterId !== null ? [highlightChapterId] : []}
            expandedKeys={treeExpandedKeys.length ? treeExpandedKeys : undefined}
            onSelect={focusChapter}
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
        种子：结论 {seedCounts.analysis} 个 · 草稿 {seedCounts.draft} 个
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

          {/*
            T210：即使实体为空也要渲染实体表——空态文案要区分
            「都没有」与「只是基线外新实体，见草稿面板」，
            而这两种情形只能由表内的说明条 + 计数条说清楚。
          */}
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
              onOpenTrace={setTraceEntity}
              analysisId={analysisId}
            />
          )}
        </>
      )}

      {/*
        只读溯源详情（14 期 T226 / AC-362）。

        **抽屉放在面板外层**（不是实体表内部）：它要传 `paths` 与
        `titleMap`——这两份都在本面板手里，放这里最省事。

        **`impact-paths-collapse` testid 已迁到该抽屉内**（C4 红线：
        被删除交互对应的 testid 迁到新容器）。
      */}
      <ImpactTraceDrawer
        open={traceEntity !== null}
        entity={traceEntity}
        paths={paths}
        titleMap={titleMap}
        onClose={() => setTraceEntity(null)}
      />
    </Space>
  )
}
