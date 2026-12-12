import {
  App as AntdApp,
  Alert,
  Button,
  Card,
  Dropdown,
  Progress,
  Select,
  Space,
  Statistic,
  Tag,
  Tabs,
  Typography,
} from 'antd'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  applyMatchResults,
  createMatchAnalysis,
  fetchMatchResults,
  fetchScopeProgress,
  fetchScopeTree,
  listBaselineRevisions,
  listChapters,
  listDocuments,
  listIncrementalAnalyses,
  runScopeMatch,
} from '../api'
import type {
  BaselineRevision,
  Chapter,
  DocumentItem,
  MatchChapterNode,
  MatchEntity,
  MatchProgress,
  MatchScopeTree,
} from '../api'
import { errorCode, errorMessage } from '../api/client'
import MatchChapterTree from './MatchChapterTree'
import MatchDiscardedPanel from './MatchDiscardedPanel'
import MatchEntityTable from './MatchEntityTable'
import MatchNewDraftPanel from './MatchNewDraftPanel'
import MatchTraceDrawer from './MatchTraceDrawer'
import { MATCH_DUPLICATE_LABEL_HINT, downloadMatchCsv } from './matchMeta'

interface Props {
  projectId: number
  /** 项目管理员才能发起分析（后端 403 `NOT_PROJECT_ADMIN`）。 */
  canWrite: boolean
}

/**
 * 匹配模板名（**名称是稳定契约**，spec §5.4）。
 *
 * **为什么按名字过滤而不是 id**：id 是自增的，迁移播种顺序一变就错。
 */
const MATCH_TEMPLATE_NAME = '增量分析·匹配助手·防呆'

/** 轮询间隔（毫秒）。 */
const PROGRESS_POLL_INTERVAL = 1000
/** 轮询上限（毫秒）——超过就当「进度不可用」，不无限等。 */
const PROGRESS_POLL_TIMEOUT = 180_000

/**
 * 新链路页面骨架：顶部按钮链 + 左树 + 右主表（15 期 T239）。
 *
 * **页面只有三层**（spec §3.2）：
 *
 * | 层 | 内容 |
 * |---|---|
 * | 顶部 | 标题 + 版本对照 + 状态 + 按钮链 + 统计条 + **一条**提示条 |
 * | 左 | 可勾选章节树（分析根） |
 * | 右 | 主表（8 列） |
 *
 * **为什么只有一条提示条**：当前旧页面有 5 处提示（spec §3.2），
 * 分散在各处等于没有提示。终局只保留一条全局的「这一轮的健康度」。
 *
 * **基线快照必须让用户选**（spec §3.11 / P1-13）：不能自动取「最新 approved」——
 * 同一项目可能有多份 approved 快照，用户要能明确知道「我这次比的是哪一版基线」。
 */
export default function MatchAnalysisPanel({ projectId, canWrite }: Props) {
  const { message } = AntdApp.useApp()

  const [revisions, setRevisions] = useState<BaselineRevision[]>([])
  const [revisionId, setRevisionId] = useState<number | null>(null)
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [versionId, setVersionId] = useState<number | null>(null)
  /** 版本 id → 章节树（按版本号存，章节由 `chapterNodes` 派生）。 */
  const [chaptersByVersion, setChaptersByVersion] = useState<
    Record<number, Chapter[]>
  >({})
  const [tree, setTree] = useState<MatchScopeTree | null>(null)
  const [rows, setRows] = useState<MatchEntity[]>([])
  /**
   * **左树**勾选的章节 id（= 本次分析根）。
   *
   * **与主表的勾选状态必须分开**（T242 偏差 #45）：两者 id 空间不同
   * （章节 id vs 匹配结果行 id），共用一个 state 会导致——
   * 勾主表一行就把左树的勾选冲掉（`setCheckedIds` 被主表覆盖），
   * 左树「全选」又会把主表勾选清空。**固化流程（勾选 → 应用变更）直接失效**。
   */
  const [checkedChapterIds, setCheckedChapterIds] = useState<number[]>([])
  /** **主表**勾选的匹配结果行 id（= 待固化的行）。 */
  const [selectedRowIds, setSelectedRowIds] = useState<number[]>([])
  const [keyword, setKeyword] = useState('')
  const [loading, setLoading] = useState(false)
  const [running, setRunning] = useState(false)
  const [applying, setApplying] = useState(false)
  /** 详情抽屉当前查看的行。 */
  const [traceRow, setTraceRow] = useState<MatchEntity | null>(null)
  /** 最近一次进度快照（`null` = 还没开始轮询）。 */
  const [progress, setProgress] = useState<MatchProgress | null>(null)
  /** 进度 404 / 超时 → 「进度不可用」（**不中断**后台匹配）。 */
  const [progressUnavailable, setProgressUnavailable] = useState(false)
  /** 轮询定时器 id（**必须 `useRef`**：cleanup 要能拿到同一个 id）。 */
  const pollTimerRef = useRef<number | null>(null)
  /** 轮询截止时间（毫秒时间戳）。 */
  const pollDeadlineRef = useRef(0)

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
  }, [])

  // 组件卸载（含 StrictMode 的双跑 cleanup）→ 一定停掉轮询。
  useEffect(() => stopPolling, [stopPolling])

  // ---- 基线快照下拉（**必须让用户选**）----
  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const page = await listBaselineRevisions(projectId, {
          status: 'approved',
          page_size: 200,
        })
        if (cancelled) return
        setRevisions(page.items)
      } catch {
        // 快照取不到不打断页面——提示条会说明「还没有审核通过的基线快照」
        if (!cancelled) setRevisions([])
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId])

  // ---- 文档版本下拉（**也是用户选**：左树要按目标版本的章节渲染）----
  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const list = await listDocuments(projectId)
        if (cancelled) return
        setDocuments(list)
        const active = list.find((item) => item.active_version)?.active_version
        if (active) setVersionId(active.id)
      } catch {
        if (!cancelled) setDocuments([])
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId])

  // ---- 左树章节：按选中的版本拉（**复用既有 `listChapters` 接口，零新增后端**）----
  //
  // **按版本号存**而不是存「当前章节」：这样同步的 setState 就没必要了
  // （`setChapters([])` 写在 effect 里会触发 `set-state-in-effect` 警告），
  // 章节由 `chapterNodes` 从 map 里**派生**出来。
  useEffect(() => {
    if (versionId == null) return
    const document = documents.find((item) => item.active_version?.id === versionId)
    if (!document) return
    let cancelled = false
    void (async () => {
      try {
        const list = await listChapters(projectId, document.id, versionId)
        if (cancelled) return
        setChaptersByVersion((prev) => ({ ...prev, [versionId]: list }))
      } catch {
        if (!cancelled) return
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, documents, versionId])

  const stats = tree?.stats

  /** 载入一次分析的结果（树 + 主表）。 */
  const loadAnalysis = useCallback(
    async (analysisId: number) => {
      const scopeTree = await fetchScopeTree(projectId, analysisId)
      setTree(scopeTree)
      const page = await fetchMatchResults(projectId, analysisId, {
        page_size: 200,
      })
      setRows(page.items)
      return scopeTree
    },
    [projectId],
  )

  /** 一轮匹配跑完（成功 / 失败）→ 拉结果 + 收起 loading。 */
  const finishRun = useCallback(
    async (
      analysisId: number,
      status: MatchProgress['status'],
      errorText: string | null,
    ) => {
      try {
        const scopeTree = await loadAnalysis(analysisId)
        if (status === 'failed') {
          message.error(errorText || '匹配执行失败')
        } else {
          message.success(`分析完成，产出 ${scopeTree.stats.entity_count} 个实体`)
        }
      } catch (error) {
        message.error(errorMessage(error))
      } finally {
        setRunning(false)
        setLoading(false)
      }
    },
    [loadAnalysis, message],
  )

  /**
   * 读一次进度。
   *
   * **404 → 进度不可用**（12.9 期既有口径）：进程重启会丢内存快照。
   * 此时**只停轮询**，后台正在跑的匹配不受影响；顺手尽力刷新一次结果，
   * 拿不到就保持当前表格（**不弹错**——进度丢了不是结果丢了）。
   */
  const pollOnce = useCallback(
    async (analysisId: number, taskId: string) => {
      if (Date.now() > pollDeadlineRef.current) {
        stopPolling()
        setProgressUnavailable(true)
        setRunning(false)
        setLoading(false)
        return
      }
      try {
        const snapshot = await fetchScopeProgress(projectId, analysisId, taskId)
        setProgress(snapshot)
        setProgressUnavailable(false)
        if (snapshot.status === 'running') return
        stopPolling()
        await finishRun(analysisId, snapshot.status, snapshot.error_message)
      } catch {
        stopPolling()
        setProgressUnavailable(true)
        setRunning(false)
        setLoading(false)
        void loadAnalysis(analysisId).catch(() => undefined)
      }
    },
    [projectId, stopPolling, finishRun, loadAnalysis],
  )

  /** 启动轮询：先立即读一次，再按固定间隔读。 */
  const beginPolling = useCallback(
    (analysisId: number, taskId: string) => {
      stopPolling()
      pollDeadlineRef.current = Date.now() + PROGRESS_POLL_TIMEOUT
      pollTimerRef.current = window.setInterval(() => {
        void pollOnce(analysisId, taskId)
      }, PROGRESS_POLL_INTERVAL)
      void pollOnce(analysisId, taskId)
    },
    [pollOnce, stopPolling],
  )

  /**
   * 打开页面时载入**最近一次新链路分析**（旧链路的记录不可见——AC-398）。
   *
   * **为什么按模板名过滤**：后端 `GET /analyses` **零改动**（spec §5.4），
   * 新旧链路的记录混在一起；前端按 `template_name` 过滤是唯一零破坏的解法。
   */
  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const page = await listIncrementalAnalyses(projectId, { page_size: 100 })
        const latest = page.items.find(
          (item) => item.template_name === MATCH_TEMPLATE_NAME,
        )
        if (!latest || cancelled) return
        setRevisionId(latest.baseline_revision_id)
        setVersionId(latest.document_version_id)
        // 分析根从**章节树**取（`root_chapter_ids` 不在旧链路的 `AnalysisOut` 里）
        const scopeTree = await loadAnalysis(latest.id)
        if (cancelled) return
        // **必须递归**：`scope-tree` 的 `chapters` 是嵌套结构，只筛顶层会把
        // 子章节全部漏掉（顶层通常只有文档标题那一章，正文全在子章节里）。
        const collectRoots = (nodes: MatchChapterNode[]): number[] =>
          nodes.flatMap((node) => [
            ...(node.is_root ? [node.id] : []),
            ...collectRoots(node.children),
          ])
        setCheckedChapterIds(collectRoots(scopeTree.chapters))
      } catch {
        // 没有历史分析是正常状态（第一次用）——静默降级为空页面
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, loadAnalysis])

  const revisionOptions = useMemo(
    () =>
      revisions.map((revision) => ({
        value: revision.id,
        label: `v1.${revision.version_no}`,
      })),
    [revisions],
  )

  const versionOptions = useMemo(
    () =>
      documents
        .filter((document) => document.active_version)
        .map((document) => ({
          value: document.active_version!.id,
          label: `${document.name} · V${document.active_version!.version_no}`,
        })),
    [documents],
  )

  /**
   * 把 `listChapters` 的树转成左树节点（**分析前**没有类别聚合与扩散徽标）。
   *
   * **为什么两套节点结构**：分析跑完后，徽标与类别角标来自
   * `GET /scope-tree`（后端算好，含图扩散）；分析前还没有这些信息，
   * 用同一个组件渲染「只有标题」的节点即可——**组件零分支**。
   */
  const chapterNodes = useMemo<MatchChapterNode[]>(() => {
    if (tree) return tree.chapters
    const source = versionId == null ? [] : chaptersByVersion[versionId] ?? []
    const toNodes = (nodes: Chapter[]): MatchChapterNode[] =>
      nodes.map((node) => ({
        id: node.id,
        title: node.title,
        level: node.level,
        children: toNodes(node.children ?? []),
        is_root: false,
        direction: null,
        hops: 0,
        categories: [],
      }))
    return toNodes(source)
  }, [chaptersByVersion, tree, versionId])

  /** 章节 id → 标题（详情抽屉④把 `graph_path` 的裸 id 拼成可读链）。 */
  const chapterTitles = useMemo<Record<number, string>>(() => {
    const map: Record<number, string> = {}
    const walk = (nodes: MatchChapterNode[]) => {
      for (const node of nodes) {
        map[node.id] = node.title
        walk(node.children)
      }
    }
    walk(chapterNodes)
    return map
  }, [chapterNodes])

  const hint = useMemo(() => {
    if (!tree) return null
    const parts = [
      `本次锚定基线 **${tree.baseline_revision_version ?? '—'}** · 文档 **V${tree.document_version_no ?? '—'}**（${tree.document_name ?? '—'}）。`,
    ]
    parts.push(
      '实体的**新增 / 变更 / 受影响**由大模型按「防呆匹配规则」判定；置信度低于阈值的行标为待人工确认，不会自动写入基线标签。',
    )
    if (stats?.graph_snapshot_missing) {
      parts.push('**章节引用图快照缺失**，本轮只做了逐章比对，没有做图扩散。')
    }
    if (stats?.diff_degraded_count) {
      parts.push(`有 ${stats.diff_degraded_count} 章正文过长，diff 已降级为段落比对。`)
    }
    if (stats?.upstream_truncated) {
      parts.push('上游命中章节数超过上限，已截断。')
    }
    if (stats?.entity_truncated) {
      parts.push('实体数超过上限，已截断。')
    }
    return parts.join(' ')
  }, [tree, stats])

  async function startAnalysis() {
    if (revisionId == null) {
      message.warning('请先选择要对比的基线快照')
      return
    }
    if (!checkedChapterIds.length) {
      message.warning('请在左侧勾选章节作为分析根后再开始分析')
      return
    }
    setRunning(true)
    setLoading(true)
    setProgress(null)
    setProgressUnavailable(false)
    try {
      const created = await createMatchAnalysis(projectId, {
        baseline_revision_id: revisionId,
        chapter_ids: checkedChapterIds,
      })

      // 异步跑匹配：立即返回，进度靠轮询；轮询结束再拉结果。
      const taskId = `match-${created.analysis_id}-${Date.now()}`
      await runScopeMatch(projectId, created.analysis_id, {
        progress_task_id: taskId,
      })
      beginPolling(created.analysis_id, taskId)
    } catch (error) {
      message.error(errorMessage(error))
      setRunning(false)
      setLoading(false)
    }
  }

  async function applyChanges() {
    if (!tree) return
    const selected = rows.filter((row) => selectedRowIds.includes(row.id))
    if (!selected.length) {
      message.warning('请先勾选要固化的行')
      return
    }
    setApplying(true)
    try {
      const result = await applyMatchResults(
        projectId,
        tree.analysis_id,
        selected.map((row) => ({
          target_type: row.matched_target_type ?? 'function',
          target_id: row.matched_target_id ?? 0,
          label_type: row.category,
        })),
      )
      message.success(
        `已应用 ${result.reviewed_count} 条变更${
          result.skipped_missing ? `，跳过 ${result.skipped_missing} 条（目标已归档）` : ''
        }`,
      )
      // 固化成功后清空主表勾选：同一批再点一次必然 409（标签已存在），
      // 留着勾选只会诱导用户点出冲突。
      setSelectedRowIds([])
    } catch (error) {
      // **409 必须说清「本批未写入任何标签」**（spec §6.3 逐字 / AC-390）：
      // 通用报错会让用户以为「冲突那条没进去、其它几条进去了」。
      if (errorCode(error) === 'DUPLICATE_LABEL') {
        message.error(MATCH_DUPLICATE_LABEL_HINT)
      } else {
        message.error(errorMessage(error))
      }
    } finally {
      setApplying(false)
    }
  }

  function exportCsv() {
    if (!tree) return
    downloadMatchCsv(rows, `精准比对-分析${tree.analysis_id}.csv`)
  }

  const moreItems = [
    { key: 'export', label: '⬇ 导出 CSV' },
    { key: 'traces', label: '查看运行留痕' },
  ]

  return (
    <div data-testid="match-panel">
      {/* ---- 顶部：标题 + 版本对照 + 状态 + 按钮链 ---- */}
      <Card size="small" style={{ marginBottom: 12 }}>
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Space wrap style={{ width: '100%', justifyContent: 'space-between' }}>
            <Space size={8} wrap>
              <Typography.Text strong>
                增量分析 · 精准比对
              </Typography.Text>
              <Typography.Text type="secondary">
                {tree
                  ? `《${tree.document_name ?? '—'}》V${tree.document_version_no ?? '—'} ⟷ 生效基线 ${tree.baseline_revision_version ?? '—'}`
                  : '尚未开始分析'}
              </Typography.Text>
              {tree ? (
                <Tag color="success" data-testid="match-status">
                  已完成
                </Tag>
              ) : null}
            </Space>

            <Space size={8} wrap>
              <Select
                style={{ width: 200 }}
                placeholder="选择审核通过的基线快照"
                value={revisionId}
                onChange={setRevisionId}
                disabled={!canWrite || revisions.length === 0}
                options={revisionOptions}
                showSearch
                optionFilterProp="label"
                data-testid="match-revision-select"
              />
              <Select
                style={{ width: 220 }}
                placeholder="选择生效的文档版本"
                value={versionId}
                onChange={setVersionId}
                disabled={!canWrite || versionOptions.length === 0}
                options={versionOptions}
                showSearch
                optionFilterProp="label"
                data-testid="match-version-select"
              />
              <Button
                type="primary"
                loading={running}
                disabled={!canWrite}
                onClick={startAnalysis}
                data-testid="match-create-btn"
              >
                开始分析
              </Button>
              <Button
                disabled={!tree}
                onClick={exportCsv}
                data-testid="match-export-btn"
              >
                ⬇ 导出 CSV
              </Button>
              <Dropdown
                menu={{
                  items: moreItems,
                  onClick: (info) => {
                    if (info.key === 'export') exportCsv()
                  },
                }}
              >
                <Button data-testid="match-more-btn">⋯ 更多 ▾</Button>
              </Dropdown>
            </Space>
          </Space>

          {/* ---- 统计条：数字全部来自后端 ---- */}
          {tree ? (
            <Space size={24} wrap data-testid="match-stats">
              <Statistic title="分析根" value={stats?.root_count ?? 0} suffix="章" />
              <Statistic title="扩散命中" value={stats?.scope_count ?? 0} suffix="章" />
              <Statistic title="实体" value={stats?.entity_count ?? 0} suffix="个" />
              <Statistic title="新增" value={stats?.new_count ?? 0} />
              <Statistic title="变更" value={stats?.changed_count ?? 0} />
              <Statistic title="受影响" value={stats?.affected_count ?? 0} />
              <Statistic title="低置信" value={stats?.low_confidence_count ?? 0} suffix="条" />
            </Space>
          ) : null}

          {/* ---- 提示条：只有一条 ---- */}
          {hint ? (
            <Alert type="info" showIcon message={hint} data-testid="match-hint" />
          ) : null}

          {/* ---- 异步进度（T240）：轮询到终态才收 ---- */}
          {running || progress || progressUnavailable ? (
            <Space
              direction="vertical"
              size={4}
              style={{ width: '100%' }}
              data-testid="match-progress"
            >
              <Progress
                percent={
                  progress && progress.total > 0
                    ? Math.min(
                        100,
                        Math.round((progress.completed / progress.total) * 100),
                      )
                    : 0
                }
                size="small"
                status={
                  progressUnavailable
                    ? 'exception'
                    : progress?.status === 'failed'
                      ? 'exception'
                      : progress?.status === 'succeeded'
                        ? 'success'
                        : 'active'
                }
              />
              {progressUnavailable ? (
                <Typography.Text
                  type="warning"
                  data-testid="match-progress-unavailable"
                >
                  进度不可用（后台匹配仍在继续，完成后可刷新查看结果）
                </Typography.Text>
              ) : (
                <Typography.Text type="secondary">
                  {`已完成 ${progress?.completed ?? 0}/${progress?.total ?? 0} 个实体`}
                  {progress?.current_chapter_title
                    ? ` · 当前：${progress.current_chapter_title}`
                    : ''}
                </Typography.Text>
              )}
            </Space>
          ) : null}
        </Space>
      </Card>

      {/* ---- 左树 + 右主表 ---- */}
      <Space align="start" size={12} style={{ width: '100%' }}>
        <Card size="small" style={{ width: 380, flexShrink: 0 }}>
          <MatchChapterTree
            chapters={chapterNodes}
            checkedIds={checkedChapterIds}
            onCheckedChange={setCheckedChapterIds}
            keyword={keyword}
            onKeywordChange={setKeyword}
          />
        </Card>

        <Card size="small" style={{ flex: 1, minWidth: 0 }}>
          {/*
            三大 Tab（spec 裁决 ②）：实体匹配结果 / 新增实体 / 未命中与丢弃。
            **两个固化按钮不合并**（R14）：主表的是【应用变更】，
            Tab ② 的是【采纳并写入基线】，testid 也不同。
          */}
          <Tabs
            data-testid="match-tabs"
            items={[
              {
                key: 'entities',
                label: (
                  <span data-testid="match-tab-entities">实体匹配结果</span>
                ),
                children: (
                  <Space direction="vertical" size={8} style={{ width: '100%' }}>
                    <MatchEntityTable
                      rows={rows}
                      loading={loading}
                      lowConfidenceThreshold={tree?.low_confidence_threshold ?? 0.7}
                      selectedIds={selectedRowIds}
                      onSelectedChange={setSelectedRowIds}
                      onOpenDetail={setTraceRow}
                    />
                    <Space>
                      <Button
                        type="primary"
                        loading={applying}
                        disabled={!tree || !selectedRowIds.length}
                        onClick={applyChanges}
                        data-testid="match-apply-btn"
                      >
                        应用变更 ({selectedRowIds.length})
                      </Button>
                      <Button
                        disabled={!selectedRowIds.length}
                        onClick={() => setSelectedRowIds([])}
                        data-testid="match-clear-selection-btn"
                      >
                        清空选择
                      </Button>
                    </Space>
                  </Space>
                ),
              },
              {
                key: 'drafts',
                label: <span data-testid="match-tab-drafts">新增实体</span>,
                disabled: !tree,
                children: tree ? (
                  <MatchNewDraftPanel
                    key={`drafts-${tree.analysis_id}`}
                    projectId={projectId}
                    analysisId={tree.analysis_id}
                    canWrite={canWrite}
                    chapterTitles={chapterTitles}
                  />
                ) : null,
              },
              {
                key: 'discarded',
                label: (
                  <span data-testid="match-tab-discarded">未命中与丢弃</span>
                ),
                disabled: !tree,
                children: tree ? (
                  <MatchDiscardedPanel
                    key={`discarded-${tree.analysis_id}`}
                    projectId={projectId}
                    analysisId={tree.analysis_id}
                  />
                ) : null,
              },
            ]}
          />
        </Card>
      </Space>

      {/* 换行即重挂载：抽屉内部状态不跨行复用（也避免在 effect 里重置 state） */}
      <MatchTraceDrawer
        key={traceRow?.id ?? 'match-trace-closed'}
        open={traceRow !== null}
        projectId={projectId}
        analysisId={tree?.analysis_id ?? null}
        row={traceRow}
        chapterTitles={chapterTitles}
        onClose={() => setTraceRow(null)}
      />
    </div>
  )
}
