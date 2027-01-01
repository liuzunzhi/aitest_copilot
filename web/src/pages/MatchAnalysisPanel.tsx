import {
  App as AntdApp,
  Alert,
  Button,
  Card,
  Input,
  Modal,
  Progress,
  Segmented,
  Select,
  Space,
  Statistic,
  Tag,
  Tabs,
  Tooltip,
  Typography,
} from 'antd'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import {
  applyMatchResults,
  createMatchAnalysis,
  fetchAnalyzedChapters,
  fetchBaselineRevision,
  fetchMatchAggregate,
  fetchMatchBatches,
  fetchMatchResults,
  fetchScopeProgress,
  fetchScopeTree,
  listAppliedLabels,
  listBaselineFeaturePoints,
  listBaselineFunctions,
  listBaselineRevisions,
  listChapters,
  listDocuments,
  overrideMatchResult,
  revokeMatchResult,
  revertMatchOverride,
  runScopeMatch,
} from '../api'
import type {
  AppliedLabel,
  BaselineRevision,
  Chapter,
  DocumentItem,
  MatchAggregateRow,
  MatchBatch,
  MatchChapterNode,
  MatchEntity,
  MatchProgress,
  MatchScopeTree,
  WritebackConflictItem,
} from '../api'
import { errorCode, errorDetail, errorMessage } from '../api/client'
import MatchChapterTree from './MatchChapterTree'
import MatchDiscardedPanel from './MatchDiscardedPanel'
import MatchEntityTable from './MatchEntityTable'
import MatchNewDraftPanel from './MatchNewDraftPanel'
import MatchProgressLog from './MatchProgressLog'
import MatchRunLogDrawer from './MatchRunLogDrawer'
import MatchTraceDrawer from './MatchTraceDrawer'
import {
  MATCH_DUPLICATE_LABEL_HINT,
  downloadMatchCsv,
  matchedTargetLabel,
  reviewedTargetKey,
  toAggregateTableRow,
  toTableRow,
} from './matchMeta'
import type { MatchTableRow } from './matchMeta'

interface Props {
  projectId: number
  /** 项目管理员才能发起分析（后端 403 `NOT_PROJECT_ADMIN`）。 */
  canWrite: boolean
}

/**
 * **批次状态** → 中文（15.5 期 T250 · AC-403）。
 *
 * **必须有「未开始 / 进行中」两档**：状态标签读批次真实状态后，
 * `pending` / `running` 的批次**不再显示「已完成」**——这正是 AC-403
 * 要防的（用户以为跑完了，其实压根没跑）。
 */
const MATCH_BATCH_STATUS_LABEL: Record<string, string> = {
  pending: '未开始',
  running: '进行中',
  succeeded: '已完成',
  failed: '失败',
}

/** 批次状态的 Tag 配色。 */
const MATCH_BATCH_STATUS_COLOR: Record<string, string> = {
  pending: 'default',
  running: 'processing',
  succeeded: 'success',
  failed: 'error',
}

/** 轮询间隔（毫秒）。 */
const PROGRESS_POLL_INTERVAL = 1000
/**
 * 轮询上限（毫秒）——超过就当「进度不可用」，不无限等。
 *
 * **60 分钟**（15.5 期 T247 · D1）：算式见 spec §8——
 * 实测 15 实体 / 253s ≈ 17s/实体，`MAX_ENTITIES=100` → 100 × 17s ≈ 28.3 分钟，
 * 加语义补全 20~60s ≈ 29.3 分钟。**原 3 分钟（180_000）会把一次成功的真实
 * LLM 运行判成「失败」**，用户看到的是「分析失败」+ 上一轮结果被清空。
 *
 * 60 分钟留约 2 倍余量，慢模型（>34s/实体）也不会误判。
 *
 * **这个字面量被 `tests/e2e/test_match_poll_timeout.py` 锁死**——
 * 改回 180_000 / 1_800_000 必红。
 */
const PROGRESS_POLL_TIMEOUT = 3_600_000
/** 连续轮询失败多少次才放弃（网络抖动不该让进度条消失）。 */
const MAX_POLL_FAILURES = 3
/** 结果刷新重试次数（等后端把这一批提交完）。 */
const RESULT_RETRY_ATTEMPTS = 5
/** 结果刷新重试间隔（毫秒）。 */
const RESULT_RETRY_DELAY = 400

/**
 * 轮询上限的**唯一注入机制**（15.5 期 T247 · P0-5）：URL 参数 `?pollTimeoutMs=`。
 *
 * **只在 e2e / DEV 环境生效**（生产构建里 `import.meta.env.DEV` 为 false，
 * 参数被忽略）。**不使用 `window.__xxx__` 全局变量**——那类全局在
 * 生产构建里也留着，是个随时会被人误用的后门。
 *
 * 缺省一律走常量 `PROGRESS_POLL_TIMEOUT`（3_600_000）。
 */
function resolvePollTimeout(): number {
  if (!import.meta.env.DEV) return PROGRESS_POLL_TIMEOUT
  const raw = new URLSearchParams(window.location.search).get('pollTimeoutMs')
  if (!raw) return PROGRESS_POLL_TIMEOUT
  const parsed = Number.parseInt(raw, 10)
  if (!Number.isFinite(parsed) || parsed <= 0) return PROGRESS_POLL_TIMEOUT
  return parsed
}

/** 从 `scope-tree` 的嵌套章节树里收集分析根章节 id（`is_root` 为真）。 */
function collectRootChapterIds(nodes: MatchChapterNode[]): number[] {
  return nodes.flatMap((node) => [
    ...(node.is_root ? [node.id] : []),
    ...collectRootChapterIds(node.children),
  ])
}

/** 回写字段名 → 中文（R19：界面不露 `constraints` 这类内部字段名）。 */
const WRITEBACK_FIELD_LABEL: Record<string, string> = {
  constraints: '约束条件',
  expected_results: '预期结果',
  function_desc: '功能描述',
  api_info: '接口信息',
}

function writebackFieldLabel(field: string): string {
  return WRITEBACK_FIELD_LABEL[field] ?? '其他字段'
}

/** 回写冲突原因 → 中文说明（19 期 T307 起只剩 `append_conflict`）。 */
const WRITEBACK_REASON_LABEL: Record<string, string> = {
  append_conflict: '与已有内容不同，确认后将追加到已有内容末尾（逐行去重，原有内容保留）',
}

function writebackReasonText(reason: string): string {
  return WRITEBACK_REASON_LABEL[reason] ?? '与已有内容不同，确认后追加写入'
}

/** 待二次确认的回写条目（409 detail / 响应 `writeback_conflicts`）。 */
interface ApplyItem {
  target_type: string
  target_id: number
  label_type: string
}

interface PendingWritebackConfirm {
  analysisId: number
  items: ApplyItem[]
  conflicts: WritebackConflictItem[]
}

/**
 * 回写字段语义校验被拦明细（19 期 T306/T308 · 409 `MATCH_WRITEBACK_FIELD_MISMATCH`）。
 *
 * 后端 `detail` 三键：`field`（被拦字段）/ `reason`（中文原因）/ `text`（原句）。
 */
interface WritebackMismatchItem {
  field: string
  reason: string
  text: string
}

/**
 * 回写文本行归一化 —— 与后端 `normalize_writeback_lines` 同口径
 * （CRLF→LF、逐行 trim、去空行、行内连续空白折叠）。
 */
function writebackNormalizedLines(text: string | null | undefined): string[] {
  if (!text) return []
  return String(text)
    .replace(/\r\n/g, '\n')
    .replace(/\r/g, '\n')
    .split('\n')
    .map((line) => line.replace(/[ \t\f\v]+/g, ' ').trim())
    .filter((line) => line.length > 0)
}

/**
 * 二次确认里的「新增 N 行」：追加行（逐行去重、剔除已有行）。
 *
 * 口径与后端 `plan_writeback_field` 的 `appended` 一致——界面上说的
 * 「新增 N 行」必须就是确认后真正追加的那几行。
 */
function writebackAddedLines(existing: string, incoming: string): string[] {
  const existingLines = new Set(writebackNormalizedLines(existing))
  const seen = new Set<string>()
  const added: string[] = []
  for (const line of writebackNormalizedLines(incoming)) {
    if (existingLines.has(line) || seen.has(line)) continue
    seen.add(line)
    added.push(line)
  }
  return added
}

/** 改判弹窗下拉的一个选项（基线功能 / 功能点）。 */
interface OverrideOption {
  key: string
  targetType: 'function' | 'feature_point'
  targetId: number
  label: string
}

/**
 * 取改判目标下拉（17 期 T292 · D10 前端过滤）。
 *
 * **第一优先**：`fetchBaselineRevision(projectId, baseline_revision_id)` 的
 * 冻结 `structure` —— 只列**本项目 + 本版本**的基线实体（D10 前端过滤）。
 * **降级**：存量 revision 没冻结结构（`structure` 为空）→ 列出本项目
 * active 功能 + 功能点（与后端 D10 的降级口径一致）；后端仍会 400 兜底。
 */
async function loadOverrideOptions(
  projectId: number,
  revisionId: number | null,
): Promise<{ options: OverrideOption[]; frozen: boolean }> {
  const options: OverrideOption[] = []
  if (revisionId != null) {
    try {
      const revision = await fetchBaselineRevision(projectId, revisionId)
      if (revision.structure?.length) {
        for (const module of revision.structure) {
          for (const fn of module.functions) {
            options.push({
              key: `function:${fn.id}`,
              targetType: 'function',
              targetId: fn.id,
              label: `功能 · ${module.name} / ${fn.name}`,
            })
            for (const point of fn.feature_points) {
              options.push({
                key: `feature_point:${point.id}`,
                targetType: 'feature_point',
                targetId: point.id,
                label: `功能点 · ${module.name} / ${fn.name} / ${point.name}`,
              })
            }
          }
        }
      }
    } catch {
      // 冻结结构取不到 → 走下面的降级分支
    }
  }
  if (options.length) return { options, frozen: true }

  const page = await listBaselineFunctions(projectId, { page_size: 200 })
  const pointLists = await Promise.all(
    page.items.map((fn) =>
      listBaselineFeaturePoints(projectId, fn.id).catch(() => []),
    ),
  )
  page.items.forEach((fn, index) => {
    options.push({
      key: `function:${fn.id}`,
      targetType: 'function',
      targetId: fn.id,
      label: `功能 · ${fn.module_name} / ${fn.name}`,
    })
    for (const point of pointLists[index]) {
      options.push({
        key: `feature_point:${point.id}`,
        targetType: 'feature_point',
        targetId: point.id,
        label: `功能点 · ${fn.module_name} / ${fn.name} / ${point.name}`,
      })
    }
  })
  return { options, frozen: false }
}

/**
 * 新链路页面骨架：顶部按钮链 + 左树 + 右主表（15 期 T239）。
 *
 * **页面只有三层**（spec §3.2）：
 *
 * | 层 | 内容 |
 * |---|---|
 * | 顶部 | 标题 + 版本对照 + 状态 + 按钮链 + 统计条 + **一条**提示条 |
 * | 左 | 可勾选章节树（分析根） |
 * | 右 | 主表（8 列；累加视图 10 列） |
 *
 * **为什么只有一条提示条**：当前旧页面有 5 处提示（spec §3.2），
 * 分散在各处等于没有提示。终局只保留一条全局的「这一轮的健康度」。
 *
 * **基线快照必须让用户选**（spec §3.11 / P1-13）：不能自动取「最新 approved」——
 * 同一项目可能有多份 approved 快照，用户要能明确知道「我这次比的是哪一版基线」。
 */
export default function MatchAnalysisPanel({ projectId, canWrite }: Props) {
  const { message, modal } = AntdApp.useApp()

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
   * **本轮 changed+affected 总数**（18 期 T304 / AC-517 · D2=B）——来自
   * `GET /match-results` 分页信封的 `total`，**不是 `rows.length`**（rows 是分页结果）。
   * 只用于顶部「本轮已评审 X 条 / 共 Y 条」的分母，与主表同源。
   */
  const [snapshotTotal, setSnapshotTotal] = useState(0)
  /**
   * **批次列表**（15.5 期 T248 / T250）。
   *
   * **页面挂载时拉它**，默认选中**最新的 `succeeded` 批次**（AC-430）——
   * 「刷新后仍显示空批次」的根治点。
   */
  const [batches, setBatches] = useState<MatchBatch[]>([])
  /** 当前选中的批次 id（**批次视图**的数据源）。 */
  const [selectedBatchId, setSelectedBatchId] = useState<number | null>(null)
  /**
   * **视图模式**（15.5 期 T250）。
   *
   * `batch` = 当前批次的结果；`aggregate` = 跨批次去重聚合（**只读**）。
   */
  const [viewMode, setViewMode] = useState<'batch' | 'aggregate'>('batch')
  /** 累加视图的行（**与批次视图分开存**——切视图不清空另一侧）。 */
  const [aggregateRows, setAggregateRows] = useState<MatchAggregateRow[]>([])
  /** 累加视图的统计（**数字全部来自后端**）。 */
  const [aggregateStats, setAggregateStats] = useState<{
    deduped_count: number
    changed_count: number
    affected_count: number
    low_confidence_count: number
    batch_count: number
    deduped_from: number
  } | null>(null)
  /** 累加视图的加载态（**与批次视图的 `loading` 分开**）。 */
  const [aggregateLoading, setAggregateLoading] = useState(false)
  /**
   * **本轮产出的标签列表**（15.6 期 T267 · AC-447）——`GET .../applied-labels`
   * 的 `labels`（含已清除的历史行）。
   *
   * 「已固化」的判定口径是 `status === 'active'`（**不是** `revoked`）：
   * 撤销后标签变 `cleared` → 自动从计数与行级 Tag 里消失，但行仍在列表里
   * （映射是历史，AC-436）。
   */
  const [appliedLabels, setAppliedLabels] = useState<AppliedLabel[]>([])
  /**
   * **已分析章节**的角标数据（15.5 期 T252 · AC-418）。
   *
   * `chapter_id → 分析次数`（口径 B：只统计 `succeeded` 的批次）。
   *
   * **单独一个 state**（不塞进 `tree`）：角标是**跨批次**的
   * （「这一章一共跑过几次」），而 `tree` 是**当前批次**的。
   */
  const [analyzedCounts, setAnalyzedCounts] = useState<Record<number, number>>({})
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
  /** 字段级回写冲突二次确认弹窗（确认仅对本次清单有效；只由 CONFLICT 触发）。 */
  const [writebackConfirm, setWritebackConfirm] =
    useState<PendingWritebackConfirm | null>(null)
  /**
   * 字段语义校验被拦说明块（19 期 T308 · AC-522）。
   *
   * 与 `writebackConfirm` **互斥**：`MATCH_WRITEBACK_FIELD_MISMATCH` 不是
   * 「确认后就能写」的冲突——没有可确认的语义，只单列说明（不弹二次确认）。
   */
  const [writebackMismatch, setWritebackMismatch] = useState<
    WritebackMismatchItem[] | null
  >(null)
  /**
   * 详情抽屉当前查看的行。
   *
   * **类型是 `MatchTableRow`**（不是 `MatchEntity`）：累加视图的行是
   * 归一化后的形状，两者字段兼容（`MatchTableRow` 是 `MatchEntity` 的超集）。
   */
  const [traceRow, setTraceRow] = useState<MatchTableRow | null>(null)
  // ---- 17 期 T292 · 人工改判弹窗（D11：勾选态由本面板管理）----
  /** 改判弹窗当前操作的行（`null` = 弹窗关闭）。 */
  const [overrideRow, setOverrideRow] = useState<MatchTableRow | null>(null)
  /** 改判目标下拉（只列本项目 / 本版本；见 `loadOverrideOptions`）。 */
  const [overrideOptions, setOverrideOptions] = useState<OverrideOption[]>([])
  /** 下拉数据源是否是**冻结结构**（`false` = 走了本项目降级分支）。 */
  const [overrideFrozen, setOverrideFrozen] = useState(true)
  const [overrideOptionsLoading, setOverrideOptionsLoading] = useState(false)
  /** 选中的目标（`targetType:targetId`）。 */
  const [overrideTargetKey, setOverrideTargetKey] = useState<string | null>(null)
  const [overrideNote, setOverrideNote] = useState('')
  const [overrideSubmitting, setOverrideSubmitting] = useState(false)
  /**
   * 改判前该行的勾选态（17 期 T292 · D11）：撤销改判时**恢复原勾选态**。
   * **仅内存**——后端只返回结果、不持久化勾选态；刷新页面后清空属正常。
   */
  const selectionBeforeOverrideRef = useRef<Map<number, boolean>>(new Map())
  /**
   * 下拉选项的**稳定引用**（17 期 T292b）：每次渲染新建 `{value,label}[]`
   * 会反复触发 antd 虚拟列表重算 → 选项元素闪断；`useMemo` 固定引用。
   */
  const overrideSelectOptions = useMemo(
    () =>
      overrideOptions.map((item) => ({
        value: item.key,
        label: item.label,
      })),
    [overrideOptions],
  )
  /** 运行留痕抽屉是否打开（查 `llm_run_logs`——模型调用留痕）。 */
  const [runLogOpen, setRunLogOpen] = useState(false)
  /** 最近一次进度快照（`null` = 还没开始轮询）。 */
  const [progress, setProgress] = useState<MatchProgress | null>(null)
  /**
   * 进度任务**尚未初始化**（后端 404）。
   *
   * **这不是错误**：后台线程要先把分析记录读完才开始写快照，
   * 第一次轮询很可能早于快照诞生。**静默显示「正在初始化」**，
   * 绝不能报红字、更不能因此停轮询。
   */
  const [progressInitializing, setProgressInitializing] = useState(false)
  /** 轮询超时 → 「进度不可用」（**不中断**后台匹配）。 */
  const [progressUnavailable, setProgressUnavailable] = useState(false)
  /**
   * 【刷新结果】按钮是否可见（15.5 期 T247 · AC-401）。
   *
   * **与 `progressUnavailable` 分开**：后者的语义是「进度看不到」
   * （后台可能还在跑），而本状态是「这一轮已经结束得不明不白，
   * 需要用户手动拉一次结果」——**匹配失败**也属于这一类。
   */
  const [refreshAvailable, setRefreshAvailable] = useState(false)
  /** 轮询定时器 id（**必须 `useRef`**：cleanup 要能拿到同一个 id）。 */
  const pollTimerRef = useRef<number | null>(null)
  /** 轮询截止时间（毫秒时间戳）。 */
  const pollDeadlineRef = useRef(0)
  /** 连续轮询失败计数（达到 `MAX_POLL_FAILURES` 才放弃）。 */
  const pollFailureRef = useRef(0)
  /**
   * 本轮分析 id（**`useRef` 而不是 state**）。
   *
   * **为什么**：轮询成功后要拿它去刷新结果，而 `loadAnalysis` 会
   * `setState`——若把 id 放进 state，刷新又会触发重渲染 → 又触发轮询回调。
   * 用 ref 读值不订阅变化，天然避开自激循环。
   */
  const runningAnalysisIdRef = useRef<number | null>(null)
  /** 轮询请求是否在途（防重叠轮询重复触发终态处理）。 */
  const pollInFlightRef = useRef(false)
  /** 本轮分析是否已处理过终态（单次的完成/失败只处理、只刷新一次）。 */
  const finishHandledRef = useRef(false)
  /** 批次加载序号：快速切换时丢弃过期响应，避免旧批次覆盖新批次。 */
  const batchLoadSeqRef = useRef(0)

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
    async (analysisId: number, isStale?: () => boolean) => {
      const scopeTree = await fetchScopeTree(projectId, analysisId)
      if (isStale?.()) return scopeTree
      setTree(scopeTree)
      const page = await fetchMatchResults(projectId, analysisId, {
        page_size: 200,
      })
      if (isStale?.()) return scopeTree
      setRows(page.items)
      setSnapshotTotal(page.total)
      return scopeTree
    },
    [projectId],
  )

  /**
   * 载入**已分析章节**的角标数据（15.5 期 T252 · AC-418）。
   *
   * **失败不打断页面**：角标只是提示，取不到就当「都没分析过」——
   * 用户仍然能正常发起分析。**绝不因为角标失败而让整页白屏**。
   *
   * **范围**：按**当前批次的文档版本**过滤——「已分析」说的是
   * 「这一版文档里这章跑过几次」，跨版本混在一起没有意义
   * （换了文档版本，正文都变了，之前那次不算数）。
   */
  const loadAnalyzedChapters = useCallback(
    async (versionId: number | null) => {
      try {
        const page = await fetchAnalyzedChapters(
          projectId,
          versionId == null ? undefined : { document_version_id: versionId },
        )
        const counts: Record<number, number> = {}
        for (const item of page.items) counts[item.chapter_id] = item.batch_count
        setAnalyzedCounts(counts)
      } catch {
        // **角标取不到就当「没分析过」**——不打断页面。
        setAnalyzedCounts({})
      }
    },
    [projectId],
  )

  /**
   * 拉一次**本轮产出标签**（15.6 期 T267 · AC-447，**零新端点**）。
   *
   * 数据源是既有的 `GET .../applied-labels`（`listAppliedLabels` 早已定义、
   * 本期才接线）。顶部「已评审」提示条与行级【已固化】Tag **共用这一份数据**
   * ——统计条与主表必须同源（15.5 T250 踩过「两条统计条自相矛盾」）。
   *
   * **失败不打断页面**：标签只是「已评审」展示，取不到就当 0 条——
   * 主表与固化流程照常可用。
   */
  const loadAppliedLabels = useCallback(
    async (analysisId: number) => {
      try {
        const result = await listAppliedLabels(projectId, analysisId)
        setAppliedLabels(result.labels)
      } catch {
        setAppliedLabels([])
      }
    },
    [projectId],
  )

  /** 当前批次的分析 id（`tree` 未载入时为 `null`）。 */
  const currentAnalysisId = tree?.analysis_id ?? null

  // 切批次 / 跑完刷新 / 撤销重载 → `tree.analysis_id` 变 → 重新拉已评审数据。
  // 放在 async IIFE 里等一拍再 setState：避免 `react(set-state-in-effect)` 警告。
  useEffect(() => {
    if (currentAnalysisId == null) return
    void (async () => {
      await loadAppliedLabels(currentAnalysisId)
    })()
  }, [currentAnalysisId, loadAppliedLabels])

  /**
   * **默认批次** = **最新的 `succeeded` 批次**（15.5 期 T250 · AC-430）。
   *
   * **为什么不能取「最新那条」**：最新那条可能是 `failed`（结果行 0 行）
   * 或 `pending`（还没跑）——默认选它，用户一进页面看到的就是**空表**，
   * 还会以为「分析记录消失了」（这正是 15 期那个 Bug 的现场）。
   *
   * **全无成功批次才回落到最新一条**，并让状态标签显示「未开始 / 进行中 /
   * 失败」——**绝不显示「已完成」**（AC-403）。
   *
   * **`batches` 已按 `analysis_id` 倒序**（后端排的），所以「第一个
   * `succeeded`」就是「最新的成功批次」。
   */
  const pickDefaultBatch = useCallback(
    (list: MatchBatch[]): MatchBatch | null => {
      if (!list.length) return null
      return list.find((item) => item.status === 'succeeded') ?? list[0]
    },
    [],
  )

  /**
   * 重拉**批次列表**（18 期 T295 · AC-506）。
   *
   * `selectAnalysisId` 非空时选中该批次（本轮刚创建 / 刚跑完的 analysis）。
   * **失败不打断本轮流程**：批次列表只是切换入口，拿不到时保留旧列表。
   */
  const refreshBatches = useCallback(
    async (selectAnalysisId?: number | null): Promise<MatchBatch[]> => {
      try {
        const page = await fetchMatchBatches(projectId)
        setBatches(page.items)
        if (
          selectAnalysisId != null &&
          page.items.some((item) => item.analysis_id === selectAnalysisId)
        ) {
          setSelectedBatchId(selectAnalysisId)
        }
        return page.items
      } catch {
        return []
      }
    },
    [projectId],
  )

  /**
   * 载入**累加视图**（跨批次去重聚合，只读）。
   *
   * **范围用「当前批次」的版本 + 基线快照**（spec §6.3）：累加视图是
   * 「这一版文档 × 这一版基线」下所有批次的结果——换批次就换范围。
   */
  const loadAggregate = useCallback(async () => {
    if (!tree) return
    setAggregateLoading(true)
    try {
      const payload = await fetchMatchAggregate(projectId, {
        document_version_id: tree.document_version_id,
        baseline_revision_id: tree.baseline_revision_id,
        page_size: 200,
      })
      setAggregateRows(payload.items)
      setAggregateStats(payload.stats)
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setAggregateLoading(false)
    }
  }, [projectId, tree, message])

  /**
   * 载入结果，**必要时重试**（等后端把这一批提交完）。
   *
   * **为什么必须重试**：后台线程用 `session_scope` **独立事务**，
   * 进度快照写「succeeded」发生在**提交之前**——从快照看终态到
   * 数据真正可读，中间有一个窗口。此时去读 `scope-tree` 会拿到
   * **上一轮的旧数据**（统计条实体数不变、主表还是老行），
   * 用户看到的现象就是「分析完了但结果没变，只能手动 F5」。
   *
   * **判据用「实体数变了没」**：终态快照带着本轮的实体总数，
   * 只要读回来的实体数与它一致，就说明这一批已经可读了。
   *
   * **期望值的口径是 `snapshot.total`（本轮实体总数）**，不是
   * `snapshot.completed`（15.5 期 T247 · P2-1）——终态时两者相等，
   * 但 `total` 才是「这一批应该有多少行」的稳定定义。
   *
   * **等值不是「已提交」的唯一信号**：有丢弃时结果行数天然小于
   * `total`（被丢弃的实体不落行），所以**不等不算失败**——
   * 重试只是**有限兜底**（最多 5 次 × 400ms），取最后一次读到的结果，
   * **绝不因不等而报错**。「已提交」的真正保证是 D6 的状态落库
   * （`succeeded` 在提交之后才写）与 15 期的进度终态后置写。
   */
  const loadAnalysisWithRetry = useCallback(
    async (analysisId: number, expectedEntityCount?: number) => {
      let lastTree: MatchScopeTree | null = null
      for (let attempt = 0; attempt < RESULT_RETRY_ATTEMPTS; attempt += 1) {
        const scopeTree = await loadAnalysis(analysisId)
        lastTree = scopeTree
        if (
          expectedEntityCount === undefined ||
          scopeTree.stats.entity_count === expectedEntityCount
        ) {
          return scopeTree
        }
        // 还没提交完 → 等一拍再读
        await new Promise((resolve) => window.setTimeout(resolve, RESULT_RETRY_DELAY))
      }
      // 重试用尽：返回最后一次读到的（**不抛错**——有旧数据总比白屏好）
      return lastTree as MatchScopeTree
    },
    [loadAnalysis],
  )

  /**
   * 一轮匹配跑完（成功 / 失败）→ 拉结果 + 收起 loading。
   *
   * **必须等后端提交完再拉**：后台线程用独立事务，匹配结束到
   * `session_scope` 提交之间有极短窗口——此刻去读 `scope-tree` /
   * `match-results` 会拿到**上一轮的旧数据**，用户看到的现象就是
   * 「分析完了但结果没变，只能手动 F5」。所以这里**重试几次**，
   * 直到结果确实变了或重试用尽。
   *
   * **失败时绝不拉结果**（15.5 期 T247 · AC-400）：失败轮的结果行是
   * 0 行（整批回滚），此时再拉一次 `scope-tree` / `match-results`
   * 只会把**上一轮的成功结果换成空表**——用户看到的现象就是
   * 「3.1 的记录整个消失」。失败只弹错误，主表与统计条**保持原样**。
   */
  const finishRun = useCallback(
    async (
      analysisId: number,
      status: MatchProgress['status'],
      errorText: string | null,
      expectedEntityCount?: number,
    ) => {
      try {
        if (status === 'failed') {
          // **失败不覆盖**（AC-400）：不发任何 scope-tree / match-results 请求，
          // 主表行数与统计条数字与失败前完全一致。
          // 【刷新结果】按钮同时出现——用户想自己拉一次由他决定。
          setRefreshAvailable(true)
          message.error(errorText || '匹配执行失败')
          return
        }
        const scopeTree = await loadAnalysisWithRetry(
          analysisId,
          expectedEntityCount,
        )
        // **重拉批次列表并选本轮 analysis**（18 期 T295 · AC-506）：
        // 历史上只在挂载拉一次，分析结束后下拉还是旧的（新建项目 0 批次时
        // 下拉永久禁用、跑完第二轮也看不到 B1）。这里在终态刷新一次入口。
        await refreshBatches(analysisId)
        // 本轮结束后，上一批的勾选行 / 详情抽屉 / 改判弹窗不应残留（R38）。
        setSelectedRowIds([])
        setTraceRow(null)
        setOverrideRow(null)
        message.success(`分析完成，产出 ${scopeTree.stats.entity_count} 个实体`)
        // **刷新已分析角标**（15.5 期 T252 · AC-418）：
        // 这一轮跑完了 → 左树角标要从「已分析 ×1」变成「×2」。
        // **只在成功后刷**：失败轮**不计入**口径 B，刷了也是白刷。
        void loadAnalyzedChapters(scopeTree.document_version_id)
      } catch (error) {
        message.error(errorMessage(error))
      } finally {
        setRunning(false)
        setLoading(false)
      }
    },
    [loadAnalysisWithRetry, refreshBatches, message, loadAnalyzedChapters],
  )

  /**
   * 【刷新结果】——轮询放弃 / 匹配失败后手动拉一次结果。
   *
   * **只在「这一轮结束得不明不白」时出现**：轮询超时 / 连续失败 / 匹配失败。
   * 普通状态下不出现——轮询正常时结果会自动刷新，常驻一个「刷新」按钮
   * 只会诱导用户去点它。
   *
   * **拉的是哪一批**：优先用**本轮正在跑**的分析 id（`runningAnalysisIdRef`），
   * 回落到当前树上那一条。原实现里「放弃轮询后自动 `loadAnalysis(analysisId)`」
   * 拉的就是这一批——本改动只是把它从**自动**改成**用户手动触发**。
   *
   * **刷成功后清掉「进度不可用」**：刚拿到结果，「进度不可用」已经是过期状态，
   * 留着会让进度区残留一条红字（T247 前台核对第 4 处）。
   */
  const refreshResults = useCallback(async () => {
    const analysisId = runningAnalysisIdRef.current ?? tree?.analysis_id ?? null
    if (analysisId == null) return
    setLoading(true)
    try {
      await loadAnalysis(analysisId)
      setProgressUnavailable(false)
      message.success('已刷新结果')
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [loadAnalysis, message, tree?.analysis_id])

  /**
   * 读一次进度。
   *
   * **404 → 「正在初始化」，继续轮询**（15 期 T245）：
   * 后台线程要先把分析记录读完才开始写快照，第一次轮询很可能
   * **早于**快照诞生。此时把 404 当成「进度不可用」并**停掉轮询**，
   * 用户就永远看不到进度、也等不到自动刷新——这正是「手动 F5」的由来。
   * 现在改成：404 → 静默显示「正在初始化」→ **继续轮询**。
   *
   * **其他异常**（网络抖动 / 5xx）→ 连续 3 次才放弃，放弃后
   * **绝不重载结果**（15.5 期 T247 · AC-401）：只显示【刷新结果】，
   * 由用户决定什么时候拉一次。自动重载会把「当前这一批还没跑完」
   * 的空结果盖掉上一轮的成功结果——原 Bug 的第二个触发路径。
   */
  const pollOnce = useCallback(
    async (analysisId: number, taskId: string) => {
      // **在途保护 + 单次完成**（18 期 T295 · AC-506 / R38）：
      // 轮询间隔可能短于一次请求耗时；没有在途保护时多个请求会同时
      // 读到终态 → finishRun 重复执行 → 批次列表重复刷新。
      if (pollInFlightRef.current || finishHandledRef.current) return
      pollInFlightRef.current = true
      try {
        if (Date.now() > pollDeadlineRef.current) {
          stopPolling()
          finishHandledRef.current = true
          setProgressUnavailable(true)
          setRefreshAvailable(true)
          setRunning(false)
          setLoading(false)
          return
        }
        try {
          const snapshot = await fetchScopeProgress(projectId, analysisId, taskId)
          if (finishHandledRef.current) return
          setProgress(snapshot)
          setProgressInitializing(false)
          setProgressUnavailable(false)
          pollFailureRef.current = 0
          if (snapshot.status === 'running') return
          stopPolling()
          if (finishHandledRef.current) return
          finishHandledRef.current = true
          await finishRun(
            analysisId,
            snapshot.status,
            snapshot.error_message,
            snapshot.total,
          )
        } catch (error) {
          if (finishHandledRef.current) return
          // **404 = 任务还没初始化** → 静默「正在初始化」，**继续轮询**。
          if (errorCode(error) === 'INCREMENTAL_ANALYSIS_NOT_FOUND') {
            setProgressInitializing(true)
            return
          }
          pollFailureRef.current += 1
          if (pollFailureRef.current < MAX_POLL_FAILURES) return
          stopPolling()
          finishHandledRef.current = true
          setProgressUnavailable(true)
          setRefreshAvailable(true)
          setRunning(false)
          setLoading(false)
          // **不重载结果**（AC-401）：【刷新结果】按钮由用户点。
        }
      } finally {
        pollInFlightRef.current = false
      }
    },
    [projectId, stopPolling, finishRun],
  )

  /** 启动轮询：先立即读一次，再按固定间隔读。 */
  const beginPolling = useCallback(
    (analysisId: number, taskId: string) => {
      stopPolling()
      pollInFlightRef.current = false
      finishHandledRef.current = false
      pollDeadlineRef.current = Date.now() + resolvePollTimeout()
      pollTimerRef.current = window.setInterval(() => {
        void pollOnce(analysisId, taskId)
      }, PROGRESS_POLL_INTERVAL)
      void pollOnce(analysisId, taskId)
    },
    [pollOnce, stopPolling],
  )

  /**
   * 打开页面时载入**批次列表**并选中**默认批次**（15.5 期 T250 · AC-430）。
   *
   * **为什么改用批次列表**：后端新加了 `GET /match-batches`（T248），
   * 它**只含匹配模板的批次**（旧链路的记录不可见——AC-398）且带
   * **真实状态**（`pending` / `running` / `succeeded` / `failed`）。
   * 原实现走 `GET /analyses` + 前端按 `template_name` 过滤——那**拿不到状态**
   * （`AnalysisOut.status` 是旧链路的语义），也没法「默认选最新 succeeded」。
   *
   * **批次列表为空**（第一次用）→ 静默降级为空页面。
   */
  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const page = await fetchMatchBatches(projectId)
        if (cancelled) return
        setBatches(page.items)
        const target = pickDefaultBatch(page.items)
        if (!target) return
        setSelectedBatchId(target.analysis_id)
        // 分析根从**章节树**取（`root_chapter_ids` 不在旧链路的 `AnalysisOut` 里）
        const scopeTree = await loadAnalysis(target.analysis_id)
        if (cancelled) return
        // **基线快照 / 文档版本取自 scope-tree**（批次列表不带这两个字段）
        setRevisionId(scopeTree.baseline_revision_id)
        setVersionId(scopeTree.document_version_id)
        // **必须递归**：`scope-tree` 的 `chapters` 是嵌套结构，只筛顶层会把
        // 子章节全部漏掉（顶层通常只有文档标题那一章，正文全在子章节里）。
        setCheckedChapterIds(collectRootChapterIds(scopeTree.chapters))
        // **已分析角标**（15.5 期 T252）：按当前批次的文档版本拉。
        // **放在最后**：它只是提示，取不到也不该影响前面的结果展示。
        void loadAnalyzedChapters(scopeTree.document_version_id)
      } catch {
        // 没有历史批次是正常状态（第一次用）——静默降级为空页面
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, loadAnalysis, pickDefaultBatch, loadAnalyzedChapters])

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
   * **批次下拉的选项**（15.5 期 T250）。
   *
   * **标签里带状态**：用户一眼能看出哪个批次跑完了、哪个挂了——
   * 只写「B2」的话，选错批次只能等主表空着才发现。
   */
  const batchOptions = useMemo(
    () =>
      batches.map((batch) => ({
        value: batch.analysis_id,
        label: `B${batch.batch_no} · ${MATCH_BATCH_STATUS_LABEL[batch.status] ?? batch.status} · ${batch.active_count} 个`,
      })),
    [batches],
  )

  /**
   * **当前批次**（状态标签的数据源）。
   *
   * **状态标签读批次真实状态**（AC-403）：不再用「`tree` 非空就算已完成」
   * ——那是 15 期的旧口径，`pending` 的批次也会被标成「已完成」。
   */
  const currentBatch = useMemo(
    () => batches.find((item) => item.analysis_id === selectedBatchId) ?? null,
    [batches, selectedBatchId],
  )

  /**
   * **切换批次**（spec §6.3）：`loadAnalysis(选中 analysis_id)`。
   *
   * **切回旧批次能恢复旧结果**（AC-402）——这就是「批次视图」的语义：
   * 每一批的结果都留着，随时能翻回去看。
   */
  const selectBatch = useCallback(
    async (analysisId: number) => {
      const seq = batchLoadSeqRef.current + 1
      batchLoadSeqRef.current = seq
      setSelectedBatchId(analysisId)
      setLoading(true)
      // **切批次必须重置属于上一批的状态**（18 期 T295 · AC-506 / R38）：
      // 勾选行 / 详情抽屉 / 改判弹窗 / 已评审标签都随批次重载，
      // 只改下拉值会把上一批的勾选与已评审残留到新批次。
      setSelectedRowIds([])
      setTraceRow(null)
      setOverrideRow(null)
      setAppliedLabels([])
      try {
        const scopeTree = await loadAnalysis(
          analysisId,
          () => batchLoadSeqRef.current !== seq,
        )
        if (batchLoadSeqRef.current !== seq) return
        setRevisionId(scopeTree.baseline_revision_id)
        setVersionId(scopeTree.document_version_id)
        // 章节勾选按新批次的分析根恢复（不是沿用上一批的勾选）。
        setCheckedChapterIds(collectRootChapterIds(scopeTree.chapters))
        // **批次切换后刷新角标**（15.5 期 T252）：不同批次可能锚在
        // **不同的文档版本**上——换了版本，「已分析」的章节集合也不同。
        void loadAnalyzedChapters(scopeTree.document_version_id)
      } catch (error) {
        if (batchLoadSeqRef.current === seq) message.error(errorMessage(error))
      } finally {
        if (batchLoadSeqRef.current === seq) setLoading(false)
      }
    },
    [loadAnalysis, message, loadAnalyzedChapters],
  )

  /**
   * **切换视图**（批次视图 ⇄ 累加视图）。
   *
   * **两套数据分开存**（plan §2.8）：切视图**不清空**另一侧的数据——
   * 来回切不重复请求（除非批次变了，累加范围也变了）。
   */
  const switchView = useCallback(
    (mode: 'batch' | 'aggregate') => {
      setViewMode(mode)
      if (mode === 'aggregate') void loadAggregate()
    },
    [loadAggregate],
  )

  /**
   * **「前往该批次」**（累加视图行内入口，AC-413）。
   *
   * 切回**批次视图**并定位到那一批——累加视图是只读的，想固化必须回到
   * 具体批次去勾选（跨批次混选会 409，归属不清，D2）。
   */
  const goToBatch = useCallback(
    async (analysisId: number) => {
      setViewMode('batch')
      await selectBatch(analysisId)
    },
    [selectBatch],
  )

  /** 主表行（**按当前视图**取数据源，两种视图归一化成同一形状）。 */
  const tableRows = useMemo<MatchTableRow[]>(
    () =>
      viewMode === 'aggregate'
        ? aggregateRows.map(toAggregateTableRow)
        : rows.map(toTableRow),
    [viewMode, aggregateRows, rows],
  )

  /**
   * **生效的已固化标签**（15.6 期 T267 · AC-447）——只算 `status === 'active'`。
   *
   * 口径是 `active` 条数，**不是** `labels.length`（含已清除的历史行）：
   * 撤销后标签变 `cleared`，已评审数必须跟着减。
   */
  const activeReviewedLabels = useMemo(
    () => appliedLabels.filter((item) => item.status === 'active'),
    [appliedLabels],
  )

  /**
   * **行级【已固化】的匹配集合**（`reviewedTargetKey` → 集合）。
   *
   * **累加视图返回空集合**（D8：跨批次无单一归属）——行级 Tag 与顶部提示条
   * 一起只在批次视图出现；提示条另由 `viewMode === 'batch'` 控制渲染。
   */
  const reviewedKeys = useMemo<ReadonlySet<string>>(() => {
    const keys = new Set<string>()
    if (viewMode !== 'batch') return keys
    for (const item of activeReviewedLabels) {
      const key = reviewedTargetKey(item.target_type, item.target_id)
      if (key !== null) keys.add(key)
    }
    return keys
  }, [activeReviewedLabels, viewMode])

  /**
   * **已评审命中行数**（18 期 T304 / AC-517 · D2=B / M4）。
   *
   * 行粒度对齐：分子 = `rows` 中目标命中 active 标签集合的行数——
   * 共享目标的多条 affected 行**都计入**（不再用 active 标签去重数）；
   * 累加视图返回 0（该条不显示）。
   */
  const reviewedRowCount = useMemo(() => {
    if (viewMode !== 'batch') return 0
    let count = 0
    for (const row of rows) {
      const key = reviewedTargetKey(
        row.matched_target_type,
        row.matched_target_id,
      )
      if (key !== null && reviewedKeys.has(key)) count += 1
    }
    return count
  }, [rows, reviewedKeys, viewMode])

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
    setRefreshAvailable(false)
    setProgressInitializing(true)
    pollFailureRef.current = 0
    try {
      const created = await createMatchAnalysis(projectId, {
        baseline_revision_id: revisionId,
        chapter_ids: checkedChapterIds,
      })
      runningAnalysisIdRef.current = created.analysis_id
      // **创建后立刻重拉批次列表并选中本轮 analysis**（T295 · AC-506）：
      // 新建项目 0 批次时，下拉曾因只在挂载拉一次而永久禁用；创建后
      // 列表里马上出现当前批次，下拉即可用（跑完终态再刷一次状态）。
      void refreshBatches(created.analysis_id)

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
      setProgressInitializing(false)
    }
  }

  /**
   * 提交【应用变更】（18 期 T303b · AC-516；19 期 T308 按 B5 改两码分支）。
   *
   * - 正常 200：提示「已应用 N 条变更并回写字段 X（模型调用 M 次）」，
   *   消费 4 个顶层扁平 `writeback_*` 字段；
   * - **`MATCH_WRITEBACK_CONFLICT`**（或响应带 `writeback_conflicts`）：
   *   内容与现有不同 → **本次整批尚未写入** → 弹二次确认（新增行 +
   *   原有内容保留）；确认后带 `confirm=true`（+ `confirm_fields`）重提；
   * - **`MATCH_WRITEBACK_FIELD_MISMATCH`**：字段语义校验不过 → 整批不写、
   *   **没有可确认的语义** → 只呈**单列说明块**（不弹二次确认）；
   * - `MATCH_WRITEBACK_CONFIRM_REQUIRED` **已退役**（后端不再返回）。
   */
  async function submitApply(
    analysisId: number,
    items: ApplyItem[],
    options?: { confirm?: boolean; confirm_fields?: string[] },
  ) {
    setApplying(true)
    try {
      const result = await applyMatchResults(projectId, analysisId, items, options)
      const conflicts = [
        ...(result.writeback_conflicts ?? []),
        ...(result.writeback_needs_confirm ?? []),
      ]
      if (conflicts.length) {
        setWritebackMismatch(null)
        setWritebackConfirm({ analysisId, items, conflicts })
        return
      }
      // 成功 = 本批已写入 → 旧说明块一并收起
      setWritebackMismatch(null)
      const labels = (result.writeback_written_fields ?? []).map(writebackFieldLabel)
      let text = `已应用 ${result.reviewed_count} 条变更`
      if (result.skipped_missing) {
        text += `，跳过 ${result.skipped_missing} 条（目标已归档）`
      }
      if (labels.length) {
        text += `并回写字段 ${labels.join('、')}（模型调用 ${result.writeback_model_call_count} 次）`
      }
      message.success(text)
      // 19 期 T312（AC-527 / D7）：**写入成功**后通知基线页静默刷新。
      // 事件名与 `ProjectBaselineTree.tsx` 的订阅常量一致（3 文件限额内不新增共享模块）。
      // 409 冲突（上面 return 的 conflicts 分支）/ 失败（catch）都不派发。
      window.dispatchEvent(
        new CustomEvent('baseline:writeback-applied', {
          detail: { projectId, analysisId },
        }),
      )
      // 固化成功后清空主表勾选：同一批再点一次必然 409（标签已存在），
      // 留着勾选只会诱导用户点出冲突。
      setSelectedRowIds([])
      // **刷新已评审展示**（15.6 期 T267）：刚固化的行要立刻出现【已固化】
      // Tag、顶部计数跟着涨——不刷新用户会以为固化没生效。
      await loadAppliedLabels(analysisId)
    } catch (error) {
      const code = errorCode(error)
      // 分支一：内容与现有不同 → 二次确认弹窗（确认后可追加）
      if (code === 'MATCH_WRITEBACK_CONFLICT') {
        const detail = errorDetail(error)
        const conflicts = Array.isArray(detail)
          ? (detail as WritebackConflictItem[])
          : []
        if (conflicts.length) {
          setWritebackMismatch(null)
          setWritebackConfirm({ analysisId, items, conflicts })
          return
        }
        message.error(errorMessage(error))
        return
      }
      // 分支二：字段语义校验不过 → 单列说明块（**不弹二次确认**）
      if (code === 'MATCH_WRITEBACK_FIELD_MISMATCH') {
        const detail = errorDetail(error)
        const mismatches = Array.isArray(detail)
          ? (detail as WritebackMismatchItem[])
          : []
        if (mismatches.length) {
          setWritebackConfirm(null)
          setWritebackMismatch(mismatches)
          return
        }
        message.error(errorMessage(error))
        return
      }
      // **409 必须说清「本批未写入任何标签」**（spec §6.3 逐字 / AC-390）：
      // 通用报错会让用户以为「冲突那条没进去、其它几条进去了」。
      if (code === 'DUPLICATE_LABEL') {
        message.error(MATCH_DUPLICATE_LABEL_HINT)
      } else {
        message.error(errorMessage(error))
      }
    } finally {
      setApplying(false)
    }
  }

  async function applyChanges() {
    if (!tree) return
    const selected = rows.filter((row) => selectedRowIds.includes(row.id))
    if (!selected.length) {
      message.warning('请先勾选要固化的行')
      return
    }
    await submitApply(
      tree.analysis_id,
      selected.map((row) => ({
        target_type: row.matched_target_type ?? 'function',
        target_id: row.matched_target_id ?? 0,
        label_type: row.category,
      })),
    )
  }

  /** 二次确认后带 `confirm=true`（+ 本次冲突字段）重提。 */
  async function confirmWriteback() {
    const pending = writebackConfirm
    if (!pending) return
    const fields = Array.from(
      new Set(pending.conflicts.map((item) => item.field).filter(Boolean)),
    )
    // **确认仅对本次清单有效**：先关弹窗再重提；若又出现新冲突会再次弹出。
    setWritebackConfirm(null)
    await submitApply(pending.analysisId, pending.items, {
      confirm: true,
      ...(fields.length ? { confirm_fields: fields } : {}),
    })
  }

  /**
   * 【撤销】一条匹配结论（15.6 期 T266 · AC-437）。
   *
   * **二次确认是硬要求**：撤销 = 标签失效（`cleared`）+ 结果行归档
   * （`archived`）——**不可逆**（行不再回到主表）。没有确认等于没有后悔药。
   *
   * **弹窗必须列出实体名与匹配到的基线**：用户点【撤销】时看到的是
   * 一行表格，**记不住是哪一行**——不列出上下文，他只能凭印象点确认。
   *
   * **默认原因 = 误判**（后端 `CLEAR_REASONS` 的 `misjudged`）：
   * 「撤销」这个动作本身就意味着「模型判错了」——不需要用户再选一次原因。
   *
   * **用 `modal.confirm` 而不是行内 `Popconfirm`**：与 12.8 期 T164 的
   * 归档/删除二次确认同款（`ProjectBaselineTree.tsx`）——
   * 居中确认框能完整列出实体名与基线名，气泡挂不下这些内容。
   *
   * **成功后刷新主表**：撤销后该行 `archived` → **退出主表**（后端
   * `list_match_results` 只收 `status='active'`）。不刷新的话那一行
   **还留在屏幕上**——用户会以为撤销失败了。
   */
  const confirmRevoke = useCallback(
    (row: MatchTableRow) => {
      const analysisId = row.analysis_id
      modal.confirm({
        title: `撤销「${row.entity_name}」的匹配结论？`,
        content: (
          <div data-testid="match-revoke-confirm-body">
            <p>撤销后：</p>
            <ul>
              <li>
                该行的判定结论**作废**（不再出现在主表与累加视图）；
              </li>
              <li>
                已应用的标签**失效**（原因：误判），历史记录仍可查。
              </li>
            </ul>
            <p>
              匹配到的基线：<strong>{matchedTargetLabel(
                row.matched_target_type,
                row.matched_target_id,
                row.matched_target_name,
              )}</strong>
            </p>
          </div>
        ),
        okText: '撤销',
        cancelText: '取消',
        okButtonProps: { danger: true },
        onOk: async () => {
          try {
            await revokeMatchResult(projectId, analysisId, row.id)
            message.success('已撤销 1 条')
            // **刷新主表**：撤销后该行退出主表，不刷新它还留在屏幕上。
            await loadAnalysis(analysisId)
            // **刷新已评审展示**（15.6 期 T267）：标签已 `cleared` →
            // 计数减一、该行【已固化】Tag 消失（行本身也不在主表了）。
            await loadAppliedLabels(analysisId)
          } catch (error) {
            // **409 `LABEL_ALREADY_CLEARED`**：撤销**不幂等**——
            // 标签已清 → 再撤的前提不成立。要说清「已经被撤销过」。
            if (errorCode(error) === 'LABEL_ALREADY_CLEARED') {
              message.error('该行已被撤销过了')
            } else {
              message.error(errorMessage(error))
            }
            throw error
          }
        },
      })
    },
    [loadAnalysis, loadAppliedLabels, message, modal, projectId],
  )

  /**
   * 打开【改判】弹窗（17 期 T292 · AC-495 / D10 / D11）。
   *
   * 下拉数据源：锚定基线版本的冻结结构（只列本项目 / 本版本）；
   * 无冻结结构时降级为本项目 active 实体（与后端口径一致）。
   */
  const openOverrideModal = useCallback(
    async (row: MatchTableRow) => {
      setOverrideRow(row)
      setOverrideTargetKey(null)
      setOverrideNote('')
      setOverrideOptions([])
      setOverrideFrozen(true)
      setOverrideOptionsLoading(true)
      try {
        const { options, frozen } = await loadOverrideOptions(
          projectId,
          tree?.baseline_revision_id ?? null,
        )
        setOverrideOptions(options)
        setOverrideFrozen(frozen)
      } catch (error) {
        message.error(errorMessage(error))
      } finally {
        setOverrideOptionsLoading(false)
      }
    },
    [message, projectId, tree],
  )

  /** 提交改判：成功后**自动勾选该行**（D11）；并刷新主表与已评审展示。 */
  const submitOverride = useCallback(async () => {
    if (!overrideRow || !overrideTargetKey) return
    const option = overrideOptions.find((item) => item.key === overrideTargetKey)
    if (!option) return
    // **改判前记录原勾选态**（D11：撤销改判时恢复）
    selectionBeforeOverrideRef.current.set(
      overrideRow.id,
      selectedRowIds.includes(overrideRow.id),
    )
    setOverrideSubmitting(true)
    try {
      await overrideMatchResult(
        projectId,
        overrideRow.analysis_id,
        overrideRow.id,
        {
          target_type: option.targetType,
          target_id: option.targetId,
          note: overrideNote.trim() ? overrideNote.trim() : null,
        },
      )
      message.success('已改判')
      // **D11**：改判成功 → 该行自动勾选（用户改判就是想固化到新目标）
      setSelectedRowIds((prev) =>
        prev.includes(overrideRow.id) ? prev : [...prev, overrideRow.id],
      )
      setOverrideRow(null)
      // **刷新主表**：目标名 / `overridden` / `guard_handled` 都要立刻反映
      await loadAnalysis(overrideRow.analysis_id)
      await loadAppliedLabels(overrideRow.analysis_id)
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setOverrideSubmitting(false)
    }
  }, [
    loadAnalysis,
    loadAppliedLabels,
    message,
    overrideNote,
    overrideOptions,
    overrideRow,
    overrideTargetKey,
    projectId,
    selectedRowIds,
  ])

  /**
   * 【撤销改判】恢复改判前的目标（17 期 T292 · AC-502 / D11）。
   *
   * **与【撤销】严格区分**：撤销改判只还原 `matched_target_*` + 清留痕，
   * **不动已固化标签**；撤销 = 标签失效 + 行归档（不可逆）。
   * 成功后按 `selectionBeforeOverrideRef` **恢复原勾选态**。
   */
  const confirmRevertOverride = useCallback(
    (row: MatchTableRow) => {
      modal.confirm({
        title: `撤销对「${row.entity_name}」的改判？`,
        content: (
          <div data-testid="match-override-revert-confirm-body">
            <p>撤销改判后：</p>
            <ul>
              <li>
                匹配到的基线<strong>恢复为改判前的目标</strong>；
              </li>
              <li>
                已应用的标签<strong>不受影响</strong>（不失效、不归档）——与【撤销】不同。
              </li>
            </ul>
          </div>
        ),
        okText: '撤销改判',
        cancelText: '取消',
        onOk: async () => {
          try {
            await revertMatchOverride(projectId, row.analysis_id, row.id)
            message.success('已撤销改判')
            const wasSelected = selectionBeforeOverrideRef.current.get(row.id)
            if (wasSelected !== undefined) {
              setSelectedRowIds((prev) => {
                const has = prev.includes(row.id)
                if (wasSelected && !has) return [...prev, row.id]
                if (!wasSelected && has) return prev.filter((id) => id !== row.id)
                return prev
              })
              selectionBeforeOverrideRef.current.delete(row.id)
            }
            await loadAnalysis(row.analysis_id)
          } catch (error) {
            message.error(errorMessage(error))
            throw error
          }
        },
      })
    },
    [loadAnalysis, message, modal, projectId],
  )

  function exportCsv() {
    if (!tree) return
    // **导出的是「当前视图」的行**：累加视图下导出的是聚合结果。
    downloadMatchCsv(
      viewMode === 'aggregate'
        ? aggregateRows.map(toAggregateTableRow)
        : rows,
      viewMode === 'aggregate'
        ? `精准比对-累加视图-${tree.document_version_id}.csv`
        : `精准比对-分析${tree.analysis_id}.csv`,
    )
  }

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
              {/*
                **状态标签读批次真实状态**（15.5 期 T250 · AC-403）：
                不再用「`tree` 非空就算已完成」——`pending` / `running` 的批次
                也会有 `tree`，标成「已完成」就是骗人。

                **失败时 Tooltip 显示 `error_message`**（spec §6.3）：
                光标一个「失败」用户不知道哪儿挂了。
              */}
              {currentBatch ? (
                <Tooltip title={currentBatch.error_message ?? undefined}>
                  <Tag
                    color={MATCH_BATCH_STATUS_COLOR[currentBatch.status] ?? 'default'}
                    data-testid="match-status"
                  >
                    {MATCH_BATCH_STATUS_LABEL[currentBatch.status] ?? currentBatch.status}
                  </Tag>
                </Tooltip>
              ) : null}
            </Space>

            <Space size={8} wrap>
              {/*
                **批次下拉**（15.5 期 T250 · AC-402 / AC-430）：
                每一批的结果都留着，随时能翻回去看。

                **默认选中的那条**由 `pickDefaultBatch` 定（最新 succeeded）。
              */}
              <Select
                style={{ width: 260 }}
                placeholder="选择批次"
                value={selectedBatchId}
                onChange={(value) => void selectBatch(value)}
                disabled={batches.length === 0}
                options={batchOptions}
                data-testid="match-batch-select"
              />
              {/*
                **视图切换**（15.5 期 T250 · AC-413）：
                批次视图 = 单批结果（可固化）；累加视图 = 跨批次去重（**只读**）。
              */}
              <Segmented
                value={viewMode}
                onChange={(value) => switchView(value as 'batch' | 'aggregate')}
                options={[
                  { label: '批次视图', value: 'batch' },
                  { label: '累加视图', value: 'aggregate' },
                ]}
                data-testid="match-view-switch"
              />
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
                disabled={!canWrite || running}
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
              <Button
                disabled={!tree}
                onClick={() => setRunLogOpen(true)}
                data-testid="match-run-log-btn"
              >
                运行留痕
              </Button>
              {/*
                【刷新结果】（15.5 期 T247 · AC-401）：**只在「这一轮结束得
                不明不白」时出现**——轮询超时 / 连续失败 / 匹配失败。

                **为什么不在普通状态下出现**：轮询正常时结果会自动刷新，
                常驻一个「刷新」按钮只会诱导用户点它（点了会重置当前视图的
                加载态）。它在这三种场景下才是**唯一**的补救手段。

                **它拉的是哪一批**：优先本轮正在跑的分析 id，回落到当前树上
                那一条（批次下拉是 T250 的活，本期不动）。
              */}
              {refreshAvailable ? (
                <Button
                  loading={loading}
                  onClick={refreshResults}
                  data-testid="match-refresh-btn"
                >
                  刷新结果
                </Button>
              ) : null}
            </Space>
          </Space>

          {/* ---- 统计条：数字全部来自后端 ---- */}
          {/*
            **累加视图下不显示批次统计条**（15.5 期 T250）：
            两条统计条并排会自相矛盾——批次的「实体 1 个」与聚合的
            「去重后实体 2 个」放在一起，用户会以为数据对不上。

            **统计条必须与主表同源**（与 T249 的「`total` 与 `stats` 同源」
            同一原则）：批次视图的主表是单批结果，就配批次统计条；
            累加视图的主表是聚合结果，就配聚合统计条。
          */}
          {tree && viewMode === 'batch' ? (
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

          {/*
            **累加视图的统计条**（15.5 期 T250）：**另一套数字**——
            批次视图的「实体数」是这一批的，累加视图的是**去重后**的。
            两套口径混在一处会让人以为「实体变少了」。

            **`deduped_from` 是「合并前」的原始行数**（含 `new`），
            与 `deduped_count` 一起看才知道「合并掉了多少」。
          */}
          {viewMode === 'aggregate' && aggregateStats ? (
            <Space size={24} wrap data-testid="match-aggregate-stats">
              <Statistic
                title="去重后实体"
                value={aggregateStats.deduped_count}
                suffix="个"
              />
              <Statistic title="变更" value={aggregateStats.changed_count} />
              <Statistic title="受影响" value={aggregateStats.affected_count} />
              <Statistic
                title="低置信"
                value={aggregateStats.low_confidence_count}
                suffix="条"
              />
              <Statistic title="批次" value={aggregateStats.batch_count} suffix="个" />
              <Statistic
                title="合并前行"
                value={aggregateStats.deduped_from}
                suffix="行"
              />
            </Space>
          ) : null}

          {/*
            **聚合范围标签**（spec §6.2 · `match-aggregate-scope`）：
            累加视图聚合的是「哪一版文档 × 哪一版基线」——不标出来，
            用户会以为聚合的是整个项目的历史。
          */}
          {viewMode === 'aggregate' && tree ? (
            <Tag data-testid="match-aggregate-scope">
              {`聚合范围：《${tree.document_name ?? '—'}》V${tree.document_version_no ?? '—'} ⟷ 基线 ${tree.baseline_revision_version ?? '—'}`}
            </Tag>
          ) : null}

          {/* ---- 提示条：只有一条 ---- */}
          {hint ? (
            <Alert type="info" showIcon message={hint} data-testid="match-hint" />
          ) : null}

          {/* ---- 异步进度（T240）+ 实时日志面板（T245）---- */}
          {running || progress || progressUnavailable || progressInitializing ? (
            <Space
              direction="vertical"
              size={8}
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
              ) : null}
              {/*
                **实时日志面板**（T245）：进度行由后端 `progress.update` 实时推送，
                这里只负责渲染 + 自动滚底。

                **404（任务未初始化）不报错**：面板显示「正在初始化」，
                轮询继续——这是「不弹红字」的实现点。
              */}
              {!progressUnavailable ? (
                <MatchProgressLog
                  progress={progress}
                  initializing={progressInitializing}
                />
              ) : null}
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
            analyzedCounts={analyzedCounts}
          />
        </Card>

        <Card size="small" style={{ flex: 1, minWidth: 0 }}>
          {/*
            三大 Tab（spec 裁决 ②）：实体匹配结果 / 新增实体 / 丢弃与过滤。
            （19 期 T315 · AC-530 / D10：Tab ③ 已改名「丢弃与过滤」）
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
                    {/*
                      **本轮已评审提示条**（15.6 期 T267 · AC-447 / D8；
                      18 期 T304 / AC-517 改 D2=B 行粒度）：
                      - N = 主表 `rows` 中目标命中 active 标签集合的行数
                        （复用 `reviewedTargetKey`；共享目标的 affected 行也计入，
                        不再用 active 标签去重数）；
                      - M = `snapshotTotal`（`GET /match-results` 分页信封 `total`，
                        即 changed+affected 总数；**不用 `rows.length`**——rows 为分页结果）。
                      **只在批次视图显示**：累加视图跨批次，「已评审」没有单一归属。
                      它挂在主表顶部（Tab ① 内），不是第二条统计条。
                    */}
                    {viewMode === 'batch' && tree ? (
                      <Space
                        size={12}
                        align="center"
                        data-testid="match-reviewed-banner"
                      >
                        <Typography.Text>
                          {`本轮已评审 ${reviewedRowCount} 条 / 共 ${snapshotTotal} 条`}
                        </Typography.Text>
                        <Progress
                          percent={
                            snapshotTotal
                              ? Math.round(
                                  (reviewedRowCount / snapshotTotal) * 100,
                                )
                              : 0
                          }
                          size="small"
                          showInfo={false}
                          style={{ width: 160, margin: 0 }}
                        />
                      </Space>
                    ) : null}
                    {/*
                      **累加视图已知限制**（17 期 T292）：聚合接口
                      `MatchAggregateRowOut` 不下发改判标识（≠ 批次视图的
                      `MatchEntityOut`），累加行上的改判标识恒为 false →
                      **改判只在批次视图可用**（另登 18 期评估）。
                    */}
                    {viewMode === 'aggregate' ? (
                      <Alert
                        type="info"
                        showIcon
                        message="改判只在批次视图可用：累加视图是跨批次聚合，不支持改判 / 撤销改判"
                        data-testid="match-aggregate-override-tip"
                      />
                    ) : null}
                    {/*
                      19 期 T308 · 回写字段语义校验被拦说明块（AC-522 / D5）：
                      `MATCH_WRITEBACK_FIELD_MISMATCH` 不是「可确认覆盖」的冲突——
                      内容根本不是该字段该有的结构，确认多少次都没用 →
                      **单列说明块**（被拦字段 / 原因 / 原句），**不弹二次确认**，
                      也**不提供「确认写入」**。
                    */}
                    {writebackMismatch?.length ? (
                      <Alert
                        type="warning"
                        showIcon
                        message="回写内容不符合字段要求，本次整批未写入任何字段、标签或快照"
                        data-testid="match-writeback-mismatch-block"
                        description={
                          <Space
                            direction="vertical"
                            size={6}
                            style={{ width: '100%' }}
                          >
                            {writebackMismatch.map((item, index) => (
                              <div
                                key={`${item.field}-${index}`}
                                data-testid={`match-writeback-mismatch-item-${index}`}
                              >
                                <div>
                                  被拦字段：
                                  <strong
                                    data-testid={`match-writeback-mismatch-field-${index}`}
                                  >
                                    {writebackFieldLabel(item.field)}
                                  </strong>
                                </div>
                                <div data-testid={`match-writeback-mismatch-reason-${index}`}>
                                  {item.reason}
                                </div>
                                <div>
                                  原句：
                                  <span
                                    data-testid={`match-writeback-mismatch-text-${index}`}
                                    style={{ whiteSpace: 'pre-wrap' }}
                                  >
                                    {item.text}
                                  </span>
                                </div>
                              </div>
                            ))}
                            <div>
                              <Button
                                size="small"
                                onClick={() => setWritebackMismatch(null)}
                                data-testid="match-writeback-mismatch-block-ok"
                              >
                                知道了
                              </Button>
                            </div>
                          </Space>
                        }
                      />
                    ) : null}
                    <MatchEntityTable
                      rows={tableRows}
                      loading={viewMode === 'aggregate' ? aggregateLoading : loading}
                      lowConfidenceThreshold={tree?.low_confidence_threshold}
                      selectedIds={selectedRowIds}
                      onSelectedChange={setSelectedRowIds}
                      onOpenDetail={setTraceRow}
                      onRevoke={confirmRevoke}
                      onOverride={(row) => void openOverrideModal(row)}
                      onRevertOverride={confirmRevertOverride}
                      reviewedKeys={reviewedKeys}
                      readOnly={viewMode === 'aggregate'}
                      onGoToBatch={viewMode === 'aggregate' ? (id) => void goToBatch(id) : undefined}
                    />
                    <Space>
                      {/*
                        **【应用变更】在累加视图里禁用**（AC-413 / R13）：
                        跨批次混选固化会 409（归属不清，D2）。

                        **Tooltip 必须挂在 `span` 上**：antd 的 disabled 按钮
                        不派发鼠标事件，Tooltip 直接挂按钮会永远不弹。
                      */}
                      <Tooltip
                        title={
                          viewMode === 'aggregate'
                            ? '累加视图是只读的：请切到批次视图，在具体批次里勾选要固化的行'
                            : undefined
                        }
                      >
                        <span>
                          <Button
                            type="primary"
                            loading={applying}
                            disabled={
                              viewMode === 'aggregate' ||
                              !tree ||
                              !selectedRowIds.length
                            }
                            onClick={applyChanges}
                            data-testid="match-apply-btn"
                          >
                            应用变更 ({selectedRowIds.length})
                          </Button>
                        </span>
                      </Tooltip>
                      <Button
                        disabled={viewMode === 'aggregate' || !selectedRowIds.length}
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
                  <Space direction="vertical" size={8} style={{ width: '100%' }}>
                    {/*
                      **累加视图下的提示条**（15.5 期 T250 · N11）：
                      新增类**不进跨批次聚合**（最新批次判 `new` 的实体
                      整条不出现在累加视图里）——不说清楚，用户会以为
                      「新增实体没被合并」。

                      **只加提示条，不改草稿面板本身**（R16）：
                      `MatchNewDraftPanel.tsx` 的 diff 只含详情按钮 /
                      描述回显 / 提示条，**无 `aggregate` 字样**。
                    */}
                    {viewMode === 'aggregate' ? (
                      <Alert
                        type="info"
                        showIcon
                        message="新增实体按批次查看，不做跨批次聚合"
                        data-testid="match-aggregate-tip"
                      />
                    ) : null}
                    <MatchNewDraftPanel
                      key={`drafts-${tree.analysis_id}`}
                      projectId={projectId}
                      analysisId={tree.analysis_id}
                      canWrite={canWrite}
                      chapterTitles={chapterTitles}
                    />
                  </Space>
                ) : null,
              },
              {
                key: 'discarded',
                label: (
                  <span data-testid="match-tab-discarded">丢弃与过滤</span>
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

      {/* 17 期 T292 · 改判弹窗（AC-495 / D10 / D11） */}
      <Modal
        open={overrideRow !== null}
        title={overrideRow ? `改判「${overrideRow.entity_name}」的目标` : '改判'}
        okText="确认改判"
        cancelText="取消"
        confirmLoading={overrideSubmitting}
        okButtonProps={{ disabled: !overrideTargetKey }}
        onOk={() => void submitOverride()}
        onCancel={() => setOverrideRow(null)}
        destroyOnHidden
      >
        <div data-testid="match-override-modal-body">
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Typography.Text type="secondary">
              {overrideFrozen
                ? '只列出本次分析锚定基线版本（本项目）的基线实体'
                : '该基线版本未冻结结构，已列出本项目全部基线实体'}
            </Typography.Text>
            {overrideRow ? (
              <div>
                <Typography.Text type="secondary">
                  改判前匹配到的基线：
                </Typography.Text>{' '}
                <Typography.Text data-testid="match-override-current-target">
                  {matchedTargetLabel(
                    overrideRow.matched_target_type,
                    overrideRow.matched_target_id,
                    overrideRow.matched_target_name,
                  )}
                </Typography.Text>
              </div>
            ) : null}
            <div data-testid="match-override-target-select">
              <Select
                showSearch
                optionFilterProp="label"
                style={{ width: '100%' }}
                placeholder="选择改判到的基线功能 / 功能点"
                loading={overrideOptionsLoading}
                value={overrideTargetKey ?? undefined}
                onChange={(value: string) => setOverrideTargetKey(value)}
                options={overrideSelectOptions}
                notFoundContent={
                  overrideOptionsLoading
                    ? '加载中…'
                    : '本版本没有可选基线实体'
                }
              />
            </div>
            <Input.TextArea
              data-testid="match-override-note"
              placeholder="改判说明（可选，最多 500 字）"
              maxLength={500}
              rows={2}
              value={overrideNote}
              onChange={(event) => setOverrideNote(event.target.value)}
            />
            <Typography.Text type="secondary">
              改判只改匹配结论的指向，不影响已应用的标签；撤销改判可恢复原目标。
            </Typography.Text>
          </Space>
        </div>
      </Modal>

      {/*
        19 期 T308 · 回写二次确认弹窗（AC-520 / AC-523）：
        **只由 `MATCH_WRITEBACK_CONFLICT` / 响应 `writeback_conflicts` 触发**。
        四字段统一「保留原值 + 追加」——没有「覆盖」语义（D3）。
        每字段展示：原有内容（显式「原有内容保留」）+ 新增 N 行（`+` 前缀 + 浅色底）。
        `MATCH_WRITEBACK_CONFIRM_REQUIRED` 已退役（不再有该分支的标题）。
        testid：`match-writeback-confirm-modal/cancel/ok` 零改名。
      */}
      <Modal
        open={writebackConfirm !== null}
        title="确认追加回写内容并应用？"
        onCancel={() => {
          if (!applying) setWritebackConfirm(null)
        }}
        destroyOnHidden
        footer={[
          <Button
            key="cancel"
            onClick={() => setWritebackConfirm(null)}
            disabled={applying}
            data-testid="match-writeback-confirm-cancel"
          >
            取消
          </Button>,
          <Button
            key="ok"
            type="primary"
            loading={applying}
            onClick={() => void confirmWriteback()}
            data-testid="match-writeback-confirm-ok"
          >
            确认写入
          </Button>,
        ]}
      >
        <div data-testid="match-writeback-confirm-modal">
          <Space direction="vertical" size={8} style={{ width: '100%' }}>
            <Typography.Text type="secondary">
              本次回写的内容与现有内容不同，尚未写入任何标签或字段；确认后会在原有内容末尾追加新增行（原有内容保留）。
            </Typography.Text>
            {writebackConfirm?.conflicts.map((item, index) => {
              const addedLines = writebackAddedLines(item.existing, item.incoming)
              return (
                <div
                  key={`${item.field}-${index}`}
                  data-testid={`match-writeback-conflict-item-${index}`}
                  style={{
                    border: '1px solid #f0f0f0',
                    borderRadius: 6,
                    padding: 8,
                  }}
                >
                  <div>
                    字段：
                    <strong data-testid={`match-writeback-conflict-field-${index}`}>
                      {writebackFieldLabel(item.field)}
                    </strong>
                  </div>
                  <div>
                    <Tag
                      color="default"
                      data-testid="match-writeback-confirm-keep-original"
                    >
                      原有内容保留
                    </Tag>
                    <span
                      data-testid={`match-writeback-conflict-existing-${index}`}
                      style={{ whiteSpace: 'pre-wrap' }}
                    >
                      {item.existing || '（空）'}
                    </span>
                  </div>
                  <div>{`新增 ${addedLines.length} 行：`}</div>
                  <div
                    data-testid={`match-writeback-confirm-added-${index}`}
                    style={{
                      background: '#f6ffed',
                      border: '1px solid #d9f7be',
                      borderRadius: 4,
                      padding: '4px 8px',
                      whiteSpace: 'pre-wrap',
                    }}
                  >
                    {addedLines.map((line, lineIndex) => (
                      <div key={lineIndex}>{`+ ${line}`}</div>
                    ))}
                  </div>
                  <Typography.Text type="secondary">
                    {writebackReasonText(item.reason)}
                  </Typography.Text>
                </div>
              )
            })}
          </Space>
        </div>
      </Modal>

      {/*
        换行即重挂载：抽屉内部状态不跨行复用（也避免在 effect 里重置 state）。

        **`analysisId` 用行自带的 `analysis_id`**（AC-414）：
        累加视图里这一行来自**最新批次**，不是当前树上那一条——
        用 `tree.analysis_id` 会查到别的批次的结果（或 404）。

        **批次视图下行自带的 `analysis_id` 就是当前批次**，两者一致，
        所以这一处改动对批次视图**零影响**。
      */}
      <MatchTraceDrawer
        key={traceRow?.id ?? 'match-trace-closed'}
        open={traceRow !== null}
        projectId={projectId}
        analysisId={traceRow?.analysis_id ?? null}
        row={traceRow}
        chapterTitles={chapterTitles}
        onClose={() => setTraceRow(null)}
      />

      {/* 运行留痕抽屉：查 `llm_run_logs`（模型调用留痕），不是用户操作审计 */}
      <MatchRunLogDrawer
        open={runLogOpen}
        projectId={projectId}
        analysisId={tree?.analysis_id ?? null}
        onClose={() => setRunLogOpen(false)}
      />
    </div>
  )
}
