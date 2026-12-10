import { Alert, Button, Popover, Space, Table, Tooltip, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { TableRowSelection } from 'antd/es/table/interface'
import type { HTMLAttributes } from 'react'
import { useMemo, useState } from 'react'

import type { BaselineContent, ImpactEntity } from '../api'
import {
  IMPACT_ENTITY_SOURCE_META,
  LABEL_META,
  STRENGTH_META,
  impactEntitySourceTag,
  labelTag,
  strengthTag,
  targetLabel,
} from './incrementalMeta'

/**
 * 四个标签的业务释义（spec §3.2，用户要求写进前端 tooltip）。
 *
 * **不改 `LABEL_META`**：那里只管「标签 → 中文 + 颜色」，
 * 释义是另一个维度（同一个标签在草稿列与实体列都要能看解释）。
 */
const LABEL_HINTS: Record<string, string> = {
  new: '新增实体，基线原本不存在（无基线 id，不能评审回写）',
  changed: '实体自身内容发生修改，需要重新核对功能描述',
  affected: '实体自身内容无变化，仅被关联变更牵连，需要重新验证功能行为',
  unchanged: '不在本次增量结论内，仅图谱链路扩散连带带出的归属实体（默认不勾选）',
}

interface Props {
  entities: ImpactEntity[]
  loading: boolean
  /** 评审回写（普通成员及以上可用；访客看不到整个面板）。 */
  canWrite: boolean
  /** 评审提交中（父级持有，避免重复点击）。 */
  reviewing?: boolean
  /** 评审通过：把勾选行交给父级调接口（父级负责重扫）。 */
  onReview: (selected: ImpactEntity[]) => Promise<void> | void
  /**
   * 要聚焦的章节 id（13.5 期 T207 树 → 表联动）。
   *
   * **只用于高亮 + 定位**，不改变筛选——筛选是标签墙的事。
   */
  focusChapterId?: number | null
  /** 行被点击（表 → 树联动）。 */
  onRowFocus?: (row: ImpactEntity) => void
  /**
   * 章节 id → 标题（可读章节名用；13.5 期 T208 传 `buildTitleMap` 的结果）。
   *
   * **不传则「传导路径」列降级成裸 id**——调用方忘了传也不该崩。
   */
  titleMap?: Map<number, string>
  /**
   * 章节 id → 传导链（从种子到该章节的章节 id 序列）。
   *
   * **值为 `null` 表示回溯断链**（AC-336）：此时降级显示
   * `via_chapters` 的原始两段 id，并把裸 id 放进 `title` 属性供排障。
   */
  chainMap?: Map<number, number[] | null>
  /**
   * 待处理的「基线外新实体」草稿数（13.5 期 T210 / AC-332）。
   *
   * 数据来自**既有** `GET /new-drafts?status=pending` 的 `total`，
   * 本组件只负责展示，不自己拉——面板已经有一份扫描数据，
   * 再拉一次会让「哪个数才是准的」说不清。
   */
  draftCount?: number
  /**
   * 「去处理」：把跳转请求上抛（单 Tab 后改为滚动定位到草稿面板）。
   *
   * **跳转本身在抽屉里**；本组件只发事件。
   */
  onGoToDrafts?: () => void
  /**
   * 打开只读溯源详情（14 期 T226 / AC-362）。
   *
   * **本组件只发事件**：溯源抽屉由父级持有（它还要传 `paths` / `titleMap`）。
   */
  onOpenTrace?: (row: ImpactEntity) => void
  /**
   * 导出文件名里的分析 id（14 期 T226 / AC-363）。
   *
   * **只用于文件名**，不参与数据。缺省时用「影响实体清单」。
   */
  analysisId?: number
}

/**
 * 409 冲突提示文案（13.5 期 T207 / AC-337 / spec §3.2.1）。
 *
 * **逐字锁定**，不得改写——它是 AC 的一部分。
 *
 * **为什么必须有**：手工打标（基线管理）与评审回写（这里）写的是**同一张表**，
 * 同一实体同一基线版本同类型只能有一条生效标签，撞了就是 409。
 * 用户在点按钮之前没机会读文档，所以提示必须**前置到动作发生前**。
 */
const DUPLICATE_LABEL_HINT =
  '提示：同一实体同一基线版本不可重复打相同类型标签；若已在基线管理手工打标，再次评审回写将返回 409 冲突。'

function rowKeyOf(row: ImpactEntity): string {
  return `${row.target_type}-${row.target_id}`
}

/**
 * CSV 单个字段的转义（14 期 T226 / AC-363）。
 *
 * **不做转义 = CSV 结构坏掉**：理由里有逗号 / 引号 / 换行时，
 * Excel 会把一行读成多行、列全部错位——用户看到的是一张乱表，
 * 比不导出更糟。
 *
 * 规则（RFC 4180）：
 * - 含 `,` `"` 换行 时整体加双引号；
 * - 字段内的 `"` 翻倍（`""`）；
 * - 换行统一成 `\r\n`（Excel 的行结束符）。
 */
function csvCell(value: string | number | null | undefined): string {
  const text = value === null || value === undefined ? '' : String(value)
  const normalized = text.replace(/\r\n|\r|\n/g, '\r\n')
  if (/[",\r\n]/.test(normalized)) {
    return `"${normalized.replace(/"/g, '""')}"`
  }
  return normalized
}

/**
 * 导出 CSV（14 期 T226 / AC-363）。
 *
 * **导出的是「当前筛选结果的全量」，不是当前页**——
 * antd Table 的分页只是显示层的切片，导出必须给完整清单。
 *
 * **章节列导出可读标题**（与表格里的「传导路径 / 溯源章节路径」两列一致）：
 * 导出的是给人看的清单，裸 id 对用户没有意义；查不到标题时降级 `章节 #id`
 * （与表格同一口径，不静默丢信息）。
 *
 * **加 UTF-8 BOM**（`\uFEFF`）：否则 Excel 打开中文列名是乱码。
 * 这是 Windows Excel + UTF-8 无 BOM 的老问题，浏览器里看不出来，
 * 一落到用户手上就是「导出一堆乱码」。
 *
 * **BOM 写成 `\uFEFF` 转义而不是字面量**：字面量在源码里**不可见**，
 * diff 看不到、编辑器一保存就可能悄悄丢掉——那种 bug 极难排查。
 */
function downloadCsv(
  rows: ImpactEntity[],
  fileName: string,
  titleMap?: Map<number, string>,
) {
  const titleOf = (id: number): string => {
    const title = titleMap?.get(id)
    return title && title.trim() ? title : `章节 #${id}`
  }
  const header = [
    '基线名称',
    '实体标签',
    '置信度',
    '强度',
    '传导路径',
    '溯源章节路径',
    '判定理由',
    '来源通道',
  ]
  const lines = rows.map((row) =>
    [
      targetLabel(row.target_type, row.target_id, row.target_name),
      LABEL_META[row.label_type]?.label ?? row.label_type,
      row.path_confidence.toFixed(2),
      STRENGTH_META[row.strength]?.label ?? row.strength,
      row.via_chapters.map(titleOf).join(' → '),
      row.hops === 0
        ? `种子章节 · ${row.chapter_title || titleOf(row.chapter_id)}`
        : `第 ${row.hops} 跳 · ${row.via_chapters.map(titleOf).join(' → ')}`,
      row.rationale ?? '',
      IMPACT_ENTITY_SOURCE_META[row.source]?.label ?? row.source,
    ]
      .map(csvCell)
      .join(','),
  )
  const csv = [header.map(csvCell).join(','), ...lines].join('\r\n')
  const blob = new Blob(['\uFEFF', csv], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = fileName
  anchor.click()
  URL.revokeObjectURL(url)
}

/**
 * 「基线原有内容」四段的显示顺序与中文名（AC-331）。
 *
 * 顺序按用户理解实体的自然顺序排：先看是什么 → 看界面 → 看限制 → 看预期。
 */
const BASELINE_FIELD_LABELS: { key: keyof BaselineContent; label: string }[] = [
  { key: 'description', label: '功能描述' },
  { key: 'ui_elements', label: 'UI 元素' },
  { key: 'constraints', label: '约束条件' },
  { key: 'expected_results', label: '预期结果' },
]

/**
 * 章节 id → 可读标题（AC-330）。
 *
 * **查不到才降级 `章节 #id`**——裸 id 不作主文案，但排障时要能拿到，
 * 所以调用方仍会把原始 id 放进 tooltip。
 */
function chapterTitlesOf(ids: number[], titleMap?: Map<number, string>): string[] {
  return ids.map((id) => {
    const title = titleMap?.get(id)
    return title && title.trim() ? title : `章节 #${id}`
  })
}

/**
 * 受影响实体清单（13 期 T202）。
 *
 * **`unchanged` 可见但不可勾选**（spec §3.2 / §6.2）：用户需要知道
 * 「图谱把哪些实体带出来了」才能判断漏判，但它不进评审范围 ——
 * 勾上再被后端拒（`unchanged` 不是合法评审标签）比直接禁用更糟。
 *
 * **「忽略」只在前端移出待评审列表，不落库**（spec §3.4）：
 * 忽略是「我现在不想看这条」，不是「我判定它没影响」。
 */
export default function ImpactEntityTable({
  entities,
  loading,
  canWrite,
  reviewing = false,
  onReview,
  focusChapterId = null,
  onRowFocus,
  titleMap,
  chainMap,
  draftCount = 0,
  onGoToDrafts,
  onOpenTrace,
  analysisId,
}: Props) {
  const [selectedKeys, setSelectedKeys] = useState<string[]>([])
  // 忽略集合只在前端生效：`Set` 放 state 里必须换新实例才会触发渲染
  const [ignoredKeys, setIgnoredKeys] = useState<Set<string>>(new Set())

  const rows = useMemo(
    () => entities.filter((row) => !ignoredKeys.has(rowKeyOf(row))),
    [entities, ignoredKeys],
  )

  // 可评审集合：`unchanged` 之外的行。选中 id 必须仍在集合内（重扫后旧 id 会消失）
  const reviewableKeys = useMemo(
    () => new Set(rows.filter((row) => row.label_type !== 'unchanged').map(rowKeyOf)),
    [rows],
  )
  const activeKeys = useMemo(
    () => selectedKeys.filter((key) => reviewableKeys.has(key)),
    [selectedKeys, reviewableKeys],
  )

  const rowSelection: TableRowSelection<ImpactEntity> = {
    selectedRowKeys: activeKeys,
    onChange: (keys) => setSelectedKeys(keys as string[]),
    getCheckboxProps: (row) => ({ disabled: row.label_type === 'unchanged' }),
  }

  function ignoreOne(row: ImpactEntity) {
    setIgnoredKeys((current) => new Set(current).add(rowKeyOf(row)))
    setSelectedKeys((current) => current.filter((key) => key !== rowKeyOf(row)))
  }

  function ignoreSelected() {
    setIgnoredKeys((current) => {
      const next = new Set(current)
      for (const key of activeKeys) next.add(key)
      return next
    })
    setSelectedKeys([])
  }

  async function submitReview() {
    const chosen = rows.filter((row) => activeKeys.includes(rowKeyOf(row)))
    if (!chosen.length) return
    await onReview(chosen)
    setSelectedKeys([])
  }

  /**
   * 高亮行的 class（**与复选框语义分离**）。
   *
   * **两套勾选不能混**：
   * - 复选框 = 「这条要评审回写」——会**写库**；
   * - 行高亮 = 「我在看这条」——**纯前端视觉**，不写库。
   *
   * 混在一起会让用户以为「高亮 = 已勾选」，进而误提交。
   */
  const focusedRowKey = useMemo(() => {
    if (focusChapterId === null) return null
    const hit = rows.find((row) => row.chapter_id === focusChapterId)
    return hit ? rowKeyOf(hit) : null
  }, [focusChapterId, rows])

  const rowClassName = useMemo(
    () => (row: ImpactEntity) =>
      focusedRowKey !== null && rowKeyOf(row) === focusedRowKey
        ? 'impact-entity-row-focused'
        : '',
    [focusedRowKey],
  )

  const columns: ColumnsType<ImpactEntity> = [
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
      title: '实体标签',
      dataIndex: 'label_type',
      width: 110,
      render: (value: string) => (
        <Tooltip title={LABEL_HINTS[value] ?? value}>{labelTag(value)}</Tooltip>
      ),
    },
    {
      title: '置信度',
      dataIndex: 'path_confidence',
      width: 130,
      render: (value: number, row) => (
        <Space size={4}>
          <span>{value.toFixed(2)}</span>
          {strengthTag(row.strength)}
        </Space>
      ),
    },
    {
      title: '传导路径',
      key: 'chain',
      width: 240,
      /**
       * **可读章节名链**（13.5 期 T208 / AC-336）。
       *
       * **两种形态必须可区分**：
       * - 回溯成功 → `2.1 概述 → 2.2 支付流程`（可读标题链）；
       * - 回溯断链 → `#12 → #30`（**裸 id**，tooltip 里也保留裸 id 供排障）。
       *
       * 断链时**不硬拼短链**——拼出来的链会让用户以为该实体是从某个种子扩散来的。
       */
      render: (_, row) => {
        const chain = chainMap?.get(row.chapter_id)
        const rawIds = row.via_chapters.join('→')
        if (!chain || chain.length === 0) {
          // 断链降级：裸 id 形态（与可读形态在视觉上可区分）
          return (
            <Tooltip title={`#${rawIds}`}>
              <Typography.Text type="secondary">
                #{rawIds}
              </Typography.Text>
            </Tooltip>
          )
        }
        const titles = chain.map(
          (id) => titleMap?.get(id) ?? `章节 #${id}`,
        )
        return (
          <Tooltip title={titles.join(' → ')}>
            <Typography.Text>{titles.join(' → ')}</Typography.Text>
          </Tooltip>
        )
      },
    },
    {
      title: '溯源章节路径',
      key: 'via',
      width: 210,
      /**
       * **可读章节名链**（13.5 期 T209 / AC-330）。
       *
       * 裸 id 只留在 tooltip 里（12.10 期起的「不许显示裸 ID」口径）：
       * 悬停看到的是同一份可读链 + 原始 id 行，排障仍能拿到。
       */
      render: (_, row) => {
        const titles = chapterTitlesOf(row.via_chapters, titleMap)
        const text =
          row.hops === 0
            ? `种子章节 · ${titles[0] ?? '—'}`
            : `第 ${row.hops} 跳 · ${titles.join(' → ')}`
        return (
          <Tooltip
            title={
              <div>
                <div>{text}</div>
                <div>#{row.via_chapters.join('→')}</div>
              </div>
            }
          >
            <Typography.Text
              ellipsis
              style={{ maxWidth: 190, display: 'inline-block' }}
            >
              {text}
            </Typography.Text>
          </Tooltip>
        )
      },
    },
    {
      title: '判定理由',
      key: 'reason',
      width: 240,
      /**
       * 判定依据 Popover（13.5 期 T209 / AC-331），**三段**：
       *
       * 1. 判定依据：`rationale`（通道 A 是模型原文，通道 B 是引擎生成句）；
       * 2. 基线原有内容：`baseline_content` 四段，**空段不显示**，
       *    整段为 `null` 时整个分段不显示；
       * 3. 传导来源：章节路径 + 跳数 + 强度。
       *
       * 列里只放省略号文本（模型 rationale 可能上千字），
       * 完整内容在 Popover 里限高滚动。
       */
      render: (_, row) => {
        const titles = chapterTitlesOf(row.via_chapters, titleMap)
        const segments = BASELINE_FIELD_LABELS.flatMap(({ key, label }) => {
          const value = row.baseline_content?.[key]
          return value && value.trim() ? [{ key, label, value }] : []
        })
        return (
          <Popover
            placement="topLeft"
            title="判定理由"
            // AC-331 的触发动词是「点击」；长文本要滚动，点击比悬浮更稳
            trigger="click"
            content={
              <div style={{ maxWidth: 420, maxHeight: 280, overflow: 'auto' }}>
                <Typography.Text strong>判定依据</Typography.Text>
                <div style={{ whiteSpace: 'pre-wrap', margin: '4px 0 10px' }}>
                  {row.rationale || '无'}
                </div>

                {segments.length ? (
                  <>
                    <Typography.Text strong>基线原有内容</Typography.Text>
                    <div style={{ margin: '4px 0 10px' }}>
                      {segments.map(({ key, label, value }) => (
                        <div key={key} style={{ whiteSpace: 'pre-wrap' }}>
                          <Typography.Text type="secondary">
                            {label}：
                          </Typography.Text>
                          {value}
                        </div>
                      ))}
                    </div>
                  </>
                ) : null}

                <Typography.Text strong>传导来源</Typography.Text>
                <div style={{ marginTop: 4 }}>
                  <div style={{ whiteSpace: 'pre-wrap' }}>
                    <Typography.Text type="secondary">章节路径：</Typography.Text>
                    {titles.join(' → ')}
                  </div>
                  <div>
                    <Typography.Text type="secondary">跳数：</Typography.Text>
                    {row.hops === 0 ? '种子章节' : `第 ${row.hops} 跳`}
                  </div>
                  <div>
                    <Typography.Text type="secondary">强度：</Typography.Text>
                    {strengthTag(row.strength)}
                  </div>
                </div>
              </div>
            }
          >
            <Typography.Text
              ellipsis
              style={{ maxWidth: 220, display: 'inline-block', cursor: 'pointer' }}
              data-testid={`impact-entity-reason-${row.target_type}-${row.target_id}`}
            >
              {row.rationale || '无'}
            </Typography.Text>
          </Popover>
        )
      },
    },
    {
      title: '来源通道',
      dataIndex: 'source',
      width: 130,
      render: (value: string) => impactEntitySourceTag(value),
    },
    {
      title: '操作',
      key: 'actions',
      width: 140,
      render: (_, row) => (
        <Space size={4}>
          {/*
            溯源入口（14 期 T226 / AC-362）。

            **用按钮而不是「点行」**：行点击已经绑给了树联动
            （`onRowFocus` → 高亮章节树），再叠一个「点行打开抽屉」
            会让同一个手势有两套含义，用户猜不到点行会发生什么。

            **读操作，不按 `canWrite` 隐藏**：溯源详情只读、不写库。
            （访客整段看不到本面板——父级 `isGuest ? null : <波及面板>`——
            所以这里的「读操作」指的是**成员之间的可读性**，
            不是「访客也能用」。）
          */}
          {onOpenTrace ? (
            <Button
              size="small"
              type="link"
              data-testid={`impact-trace-open-${row.target_type}-${row.target_id}`}
              onClick={() => onOpenTrace(row)}
            >
              溯源
            </Button>
          ) : null}
          <Button
            size="small"
            type="link"
            data-testid={`impact-row-ignore-btn-${row.target_type}-${row.target_id}`}
            onClick={() => ignoreOne(row)}
          >
            忽略
          </Button>
        </Space>
      ),
    },
  ]

  /**
   * 空态文案（13.5 期 T210 / AC-332）。
   *
   * **三种情形分开说**：
   * - 有实体但被筛掉了 → 这是筛选结果，不是「没识别出」；
   * - 真没有实体、但有草稿 → 指路到草稿面板；
   * - 两者都没有 → 明确说「都没识别出」。
   */
  const emptyText = useMemo(() => {
    if (entities.length > 0) return '当前筛选条件下没有匹配的受影响实体'
    return draftCount > 0
      ? '基线外新实体见新增草稿面板'
      : '本次未识别出变更实体，也未识别出基线外新实体'
  }, [entities.length, draftCount])

  return (
    <div data-testid="impact-entities-section">
      {/* AC-332：先解释「这张表为什么没有 new」，再给出路（可点计数条） */}
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 8 }}
        data-testid="impact-entity-scope-hint"
        message="本表只含基线内实体（变更 / 受影响 / 未变更）。基线外新实体在【结论总览 · 新增草稿】面板，需人工采纳后才进入基线。"
      />
      <Typography.Link
        data-testid="impact-draft-count"
        disabled={draftCount === 0}
        style={{ display: 'inline-block', marginBottom: 8 }}
        onClick={() => {
          if (draftCount > 0) onGoToDrafts?.()
        }}
      >
        {draftCount > 0
          ? `本次识别出 ${draftCount} 个基线外新实体 → 去处理`
          : '本次未识别出基线外新实体'}
      </Typography.Link>
      <Space wrap style={{ marginBottom: 8 }}>
        <Typography.Text strong>受影响实体（{rows.length}）</Typography.Text>
        <Typography.Text type="secondary">已选 {activeKeys.length} 条</Typography.Text>
        {/*
          导出 CSV（14 期 T226 / AC-363）。

          **导出的是「当前筛选结果的全量」，不是当前页**——
          antd Table 的分页只是显示层的切片。

          **不受复选框选中状态影响**：「导出」= 「给我看这份清单」，
          不是「导出我勾的那几条」——勾选是给「评审通过」用的。

          **不在 `canWrite` 分支里，但也不是「访客也能导出」**：
          访客整段拿不到本组件（父级 `ProjectIncrementalDrawer` 是
          `isGuest ? null : <波及面板>`），导出按钮**根本不在访客的 DOM 里**。
          真正的权限边界由后端 403 兜住，这里只是**读操作不写库**，
          所以不按 `canWrite` 隐藏——成员能导出，访客连面板都看不到。
          （偏差 #121：旧注释写「访客也能导出（只读操作）」与实际渲染条件矛盾。）
        */}
        <Button
          size="small"
          disabled={rows.length === 0}
          data-testid="impact-export-button"
          onClick={() =>
            downloadCsv(
              rows,
              analysisId
                ? `影响实体清单-${analysisId}.csv`
                : '影响实体清单.csv',
              titleMap,
            )
          }
        >
          导出 CSV
        </Button>
        {canWrite ? (
          <>
            {/* AC-337：409 冲突提示挂在**按钮**上（不是每行）——
                提示跟着「写」动作走，每行都挂会变成视觉噪音。 */}
            <Tooltip title={DUPLICATE_LABEL_HINT}>
              <span>
                <Button
                  type="primary"
                  size="small"
                  loading={reviewing}
                  disabled={activeKeys.length === 0}
                  data-testid="impact-review-btn"
                  onClick={() => void submitReview()}
                >
                  评审通过({activeKeys.length})
                </Button>
              </span>
            </Tooltip>
            <Button
              size="small"
              disabled={activeKeys.length === 0}
              data-testid="impact-ignore-btn"
              onClick={ignoreSelected}
            >
              忽略({activeKeys.length})
            </Button>
          </>
        ) : null}
        <Button
          size="small"
          disabled={activeKeys.length === 0}
          data-testid="impact-clear-selection-btn"
          onClick={() => setSelectedKeys([])}
        >
          清空选择
        </Button>
      </Space>

      <Table<ImpactEntity>
        size="small"
        rowKey={rowKeyOf}
        loading={loading}
        dataSource={rows}
        columns={columns}
        rowSelection={canWrite ? rowSelection : undefined}
        pagination={{ pageSize: 10, size: 'small' }}
        data-testid="impact-entity-table"
        // 高亮行 = 树联动定位（纯视觉，与复选框的「评审回写」语义分离）
        rowClassName={rowClassName}
        // 行锚点：e2e 用 `impact-entity-row-{type}-{id}` 定位具体某一行
        onRow={(row) =>
          ({
            'data-testid': `impact-entity-row-${row.target_type}-${row.target_id}`,
            onClick: () => onRowFocus?.(row),
            style: { cursor: onRowFocus ? 'pointer' : undefined },
          }) as HTMLAttributes<HTMLElement>
        }
        locale={{ emptyText }}
      />
    </div>
  )
}
