import { Alert, Button, Collapse, Space, Table, Tag, Tooltip, Typography } from 'antd'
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
/** 「类型」列固定宽（19 期 T315 · AC-530 / D10：实体丢弃 / 候选过滤）。 */
const TYPE_COLUMN_WIDTH = 104
/** 「丢弃原因」列固定宽。 */
const CODE_COLUMN_WIDTH = 220
/** 「判定结果」列固定宽。 */
const TARGET_RESULT_COLUMN_WIDTH = 200
/** 「原因」列固定宽（AC-468：单行省略，不把表格撑开）。 */
const REASON_COLUMN_WIDTH = 320
/**
 * 「目标名」列**显式宽**（17 期 T293 · AC-499）。
 *
 * 旧实现不设 width（留给它吸收剩余宽度）+ 单元格 `inline-block maxWidth:220`
 * → 窄视口下实际列宽 < 220，但 `inline-block` 仍按 220 渲染 → **压到「判定结果」列上**。
 * 现在列宽固定 240、单元格按列宽做 `block + ellipsis`，两列不再重叠。
 */
const TARGET_NAME_COLUMN_WIDTH = 240
/**
 * 表格总宽（= 四列显式宽之和）。
 *
 * **必须配 `maxWidth` + `overflowX:auto` 一起用**（17 期 T293 · AC-499 实测）：
 * 四列都显式设宽后，若表格仍按 `width:100%` 铺满宽屏容器，多出来的宽度会**按比例
 * 摊给每一列**（实测 1680 视口下「原因」列从 320 涨到 396 → 既有 AC-468 断言红）。
 * 给表格 `maxWidth` = 总宽 + `overflowX:auto`：宽屏保持各列恰好固定宽，窄屏在
 * 表格自身内部横向滚动（不把右卡片撑宽、不撑破页面、两列不重叠）。
 */
const DISCARDED_TABLE_MAX_WIDTH =
  TYPE_COLUMN_WIDTH +
  CODE_COLUMN_WIDTH +
  TARGET_NAME_COLUMN_WIDTH +
  TARGET_RESULT_COLUMN_WIDTH +
  REASON_COLUMN_WIDTH

/**
 * 表格行的「类型」（19 期 T315 · AC-530 / D10）。
 *
 * - `discarded`：实体丢弃（真失败，`match_discarded`）——顶部「本轮丢弃 N 条」只算这一类；
 * - `filtered`：候选过滤（正常过滤，`match_filtered`）——**只追加展示，不混进丢弃计数**。
 */
type DiscardedRowKind = 'discarded' | 'filtered'
type DiscardedRow = MatchDiscardedItem & { kind?: DiscardedRowKind }

const KIND_LABELS: Record<DiscardedRowKind, string> = {
  discarded: '实体丢弃',
  filtered: '候选过滤',
}

/** 给行打上类型标记（`match_filtered` 行不落 `match_discarded` 的计数口径）。 */
function withKind(
  items: MatchDiscardedItem[],
  kind: DiscardedRowKind,
): DiscardedRow[] {
  return items.map((item) => ({ ...item, kind }))
}

/**
 * 丢弃码 → 中文（16 期 T279 · AC-465）。
 *
 * 原码不丢：留库不动；**界面只显示中文**（17 期 T293 · 17-9 / R19）——
 * 未知码给中文兜底，不把 `MATCH_*` 内部码直接摆上界面。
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

/**
 * 丢弃码 → Tooltip 中文说明（17 期 T293 · 17-9）。
 *
 * **不挂原码**：旧实现 Tooltip 直接 `title={value}`（显示 `MATCH_*`）。
 */
const CODE_TOOLTIPS: Record<string, string> = {
  MATCH_TARGET_OUT_OF_CANDIDATES:
    '模型指到了本轮候选清单以外的基线实体，已丢弃（建议人工核对指向）',
  MATCH_CONTRADICTORY: '模型给出的类别与目标自相矛盾，已丢弃',
  MATCH_NO_REASON: '模型没有给出判定理由，已丢弃',
  MATCH_LOW_CONFIDENCE: '置信度低于阈值，已丢弃（交人工确认）',
  MATCH_BAD_OUTPUT: '模型输出结构不合法，已丢弃',
  MATCH_CANDIDATE_OPS_SIDE:
    '候选命中运维侧词（同名不同域），属正常过滤，不影响结论',
  MATCH_CANDIDATE_ENTRY: '入口 / 页面类候选降权，属正常过滤，不影响结论',
}

/** 未知丢弃码的中文兜底（R19：不把原码摆上界面）。 */
const UNKNOWN_CODE_LABEL = '其他原因（未识别）'
const UNKNOWN_CODE_TOOLTIP = '未识别的内部原因码，原码已保留在分析记录中'

/** 目标类型 → 中文（「判定结果」列）。 */
const TARGET_TYPE_LABELS: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
}

function codeLabel(code: string): string {
  return CODE_LABELS[code] ?? UNKNOWN_CODE_LABEL
}

function codeTooltip(code: string): string {
  return CODE_TOOLTIPS[code] ?? UNKNOWN_CODE_TOOLTIP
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
function buildColumns(tidPrefix: string): ColumnsType<DiscardedRow> {
  return [
    {
      // 19 期 T315（AC-530 / D10）：合并两类后靠「类型」列区分（不露英文原值）
      title: '类型',
      key: 'kind',
      width: TYPE_COLUMN_WIDTH,
      render: (_: unknown, row, index) => {
        const kind: DiscardedRowKind = row.kind === 'filtered' ? 'filtered' : 'discarded'
        return (
          <Tag
            color={kind === 'filtered' ? 'default' : 'volcano'}
            data-testid={`${tidPrefix}-type-tag-${index}`}
          >
            {KIND_LABELS[kind]}
          </Tag>
        )
      },
    },
    {
      title: '丢弃原因',
      dataIndex: 'code',
      width: CODE_COLUMN_WIDTH,
      render: (value: string, _row, index) => (
        // 中文 + 悬浮中文说明（17 期 T293 / 17-9：不挂原码）
        <Tooltip title={codeTooltip(value)}>
          <Tag color="volcano" data-testid={`${tidPrefix}-code-${index}`}>
            {codeLabel(value)}
          </Tag>
        </Tooltip>
      ),
    },
    {
      // 17 期 T293 · AC-499：**显式 width** + 单元格按列宽做 block 省略
      // （去掉旧实现的 inline-block + maxWidth:220 冲突）
      title: '目标名',
      dataIndex: 'entity_name',
      width: TARGET_NAME_COLUMN_WIDTH,
      render: (value: string, _row, index) => (
        <Tooltip title={value}>
          <span
            data-testid={`${tidPrefix}-name-${index}`}
            style={{
              display: 'block',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {value}
          </span>
        </Tooltip>
      ),
    },
    {
      title: '判定结果',
      key: 'target',
      width: TARGET_RESULT_COLUMN_WIDTH,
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
 * Tab ③「丢弃与过滤」：逐条展示丢弃原因 / 目标名 / 判定结果（15 期 T241；16 期 T279 改版）。
 *
 * **19 期 T315（AC-530 / D10）**：Tab ③ 改名「丢弃与过滤」；主表新增「类型」列
 * （实体丢弃 / 候选过滤）；**有实体丢弃时**主表 = 实体丢弃行 + 候选过滤行追加展示
 * （顶部「本轮丢弃 N 条」仍只算实体丢弃）；**实体丢弃为 0** 时主表不追加、呈空态
 * 摘要「本轮无实体丢弃；候选过滤 N 条（已折叠，展开查看）」+ 展开入口；折叠区保留。
 *
 * **16 期 T279 的四件事**：
 * - **两类分离**（AC-478）：默认只列**实体丢弃**（真失败）；候选剔除（正常过滤）
 *   折叠成一条汇总「本轮过滤候选 N 次」；
 * - **丢弃码中文化**（AC-465）：中文 + 悬浮中文说明（17-9 起不露原码）；
 * - **判定结果可读**（AC-466）：读侧补的实体名，查不到显示「—」；
 * - **分页 + 原因列单行省略**（AC-467 / AC-468 / AC-476）：每页 20 条，
 *   截断时提示条写「仅展示前 200 条」（与表格总条数一致）。
 *
 * **17 期 T293（17-17）**：
 * - **文案解释**（AC-498）：顶部 Alert 补「本轮无判定失败 / 判定失败」+
 *   「正常过滤」口径句（`filteredCount === 0` 时不显示过滤句）；空态文案区分
 *   「无判定失败」与「过滤候选已折叠」；
 * - **列宽**（AC-499）：「目标名」列显式 240 + 单元格 block 省略，窄视口不与
 *   「判定结果」列重叠；
 * - **17-9**：丢弃码 Tooltip 改挂中文说明（不露原码，原码留库）。
 */
export default function MatchDiscardedPanel({ projectId, analysisId }: Props) {
  const [stats, setStats] = useState<MatchDiscardedStats | null>(null)
  // 初值 `true`：effect 里不写 `setLoading(true)`（避免 set-state-in-effect 警告）
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  /** 折叠区（候选过滤明细）展开态：空态摘要的「展开查看」入口点开它（AC-530）。 */
  const [filteredOpen, setFilteredOpen] = useState<string[]>([])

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

  // 19 期 T315（AC-530 / D10）：主表合并两类——**有实体丢弃时**候选过滤行追加展示
  // （类型列区分；顶部计数仍只算实体丢弃）；实体丢弃为 0 时主表不追加、呈空态摘要。
  const mergedRows: DiscardedRow[] =
    items.length > 0
      ? [...withKind(items, 'discarded'), ...withKind(filteredItems, 'filtered')]
      : []
  const filteredRows: DiscardedRow[] = withKind(filteredItems, 'filtered')

  // ---- 17 期 T293 · AC-498：解释「丢弃」与「正常过滤」不是同一回事 ----
  // 旧文案只写数字：表格空 + 下方折叠写「本轮过滤候选 250 次」→ 用户以为
  // 「明明有数据怎么说没丢弃」。口径说明必须常驻。
  // **边界**：`filteredCount === 0` 时不渲染第二句（「0 次 = …」读起来怪）。
  const summaryMessage = `本轮丢弃 ${count} 条${
    truncated ? `（仅展示前 ${DETAIL_CAP} 条）` : ''
  }${count === 0 ? '（本轮无判定失败）' : '（判定失败，详见下表）'}`
  const filteredExplain =
    filteredCount > 0
      ? `本轮过滤候选 ${filteredCount} 次（正常过滤：候选未进入给模型看的清单，不影响结论；${filteredCount} = 实体数 × 每实体被剔候选数）`
      : null
  // 19 期 T315（AC-530）：空态摘要——`候选过滤 N 条` 的 N 与折叠区「本轮过滤候选 N 次」
  // 同源（同一个 `filteredCount`）；展开入口点开即展开下方既有折叠区明细。
  const emptyText = (
    <div data-testid="match-discarded-empty">
      <span>
        {filteredCount > 0
          ? `本轮无实体丢弃；候选过滤 ${filteredCount} 条（已折叠，展开查看）${
              filteredTruncated ? `（仅展示前 ${DETAIL_CAP} 条）` : ''
            }`
          : '本轮无实体丢弃'}
      </span>
      {filteredCount > 0 ? (
        <Button
          type="link"
          size="small"
          data-testid="match-discarded-filtered-expand"
          onClick={() => setFilteredOpen(['filtered'])}
        >
          展开查看
        </Button>
      ) : null}
    </div>
  )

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
            message={summaryMessage}
            description={filteredExplain}
          />
        )}
        <Table<DiscardedRow>
          rowKey={(_, index) => String(index ?? 0)}
          columns={columns}
          dataSource={mergedRows}
          loading={loading}
          pagination={pagination}
          tableLayout="fixed"
          style={{
            maxWidth: DISCARDED_TABLE_MAX_WIDTH,
            overflowX: 'auto',
          }}
          size="small"
          locale={{ emptyText }}
          data-testid="match-discarded-table"
        />
        {filteredCount > 0 ? (
          <Collapse
            size="small"
            activeKey={filteredOpen}
            onChange={(keys) =>
              setFilteredOpen(Array.isArray(keys) ? keys : [keys])
            }
            items={[
              {
                key: 'filtered',
                label: (
                  <span data-testid="match-discarded-filtered-summary">
                    本轮过滤候选 {filteredCount} 次（正常过滤，不影响结论）
                    {filteredTruncated ? `（仅展示前 ${DETAIL_CAP} 条）` : ''}
                  </span>
                ),
                children: (
                  <Table<DiscardedRow>
                    rowKey={(_, index) => String(index ?? 0)}
                    columns={filteredColumns}
                    dataSource={filteredRows}
                    pagination={pagination}
                    tableLayout="fixed"
                    style={{
                      maxWidth: DISCARDED_TABLE_MAX_WIDTH,
                      overflowX: 'auto',
                    }}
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
