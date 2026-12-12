import { Button, Space, Table, Tag, Tooltip, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { TableRowSelection } from 'antd/es/table/interface'

import type { MatchEntity } from '../api'
import {
  MATCH_CATEGORY_META,
  MATCH_ENTITY_TYPE_LABEL,
  MATCH_IMPACT_META,
  MATCH_IMPACT_ORDER,
  collapseReason,
  matchedTargetLabel,
} from './matchMeta'

interface Props {
  /** 匹配结果行（**只有 changed / affected**）。 */
  rows: MatchEntity[]
  loading: boolean
  /** 低置信阈值（**由后端下发**，spec §3.10）。 */
  lowConfidenceThreshold: number
  /** 已勾选的行 id（受控）。 */
  selectedIds: number[]
  onSelectedChange: (ids: number[]) => void
  /** 点【详情】→ 打开详情抽屉（T240 实现）。 */
  onOpenDetail?: (row: MatchEntity) => void
}

/**
 * 主表垂直内边距的**局部覆盖**（R11：行高 ≤ 40px）。
 *
 * `size="small"` 的单元格上下各 8px，叠加「操作」列的 small 按钮（24px）
 * 后整行是 41px——刚好越过红线。把上下内边距收到 4px 后行高 33px，
 * 且只作用于本表（类名限定），不影响其它表格。
 */
const COMPACT_ROW_CSS = `
.match-entity-table .ant-table-tbody > tr > td {
  padding-top: 4px !important;
  padding-bottom: 4px !important;
}
`

/**
 * 判定理由列的**固定宽度**（spec §3.9 第 1 条）。
 *
 * **列宽不允许自适应撑开**：自适应 = 行高不可控 = 表格高度乱跳。
 */
const REASON_COLUMN_WIDTH = 260

/**
 * 表格总宽（各列宽之和 + 行首复选框列）。
 *
 * **给 `scroll.x` 用**：表格窄于这个值时**横向滚动**，而不是压缩列宽——
 * 压缩会让「实体名称」「匹配到的基线」折行，行高失控。
 */
const TABLE_TOTAL_WIDTH = 240 + 90 + 110 + 100 + 220 + REASON_COLUMN_WIDTH + 100 + 90 + 60

/**
 * 判定理由单元格。
 *
 * **单行省略**（spec §3.9 第 2 条）：`maxWidth: 240px` + `white-space: nowrap`
 * + `overflow: hidden` + `text-overflow: ellipsis`。
 *
 * **不用 Popover**（第 3 条）：长表格里鼠标一移开内容就消失。
 * 完整内容在详情抽屉里平铺。
 */
function ReasonCell({
  row,
  onOpenDetail,
}: {
  row: MatchEntity
  onOpenDetail?: (row: MatchEntity) => void
}) {
  const text = collapseReason(row.reasons)
  if (!text) return <Typography.Text type="secondary">—</Typography.Text>
  return (
    <Tooltip title="点击查看完整判定理由">
      <Typography.Text
        ellipsis
        style={{
          maxWidth: REASON_COLUMN_WIDTH - 20,
          display: 'inline-block',
          whiteSpace: 'nowrap',
          cursor: onOpenDetail ? 'pointer' : 'default',
        }}
        data-testid={`match-entity-reason-${row.id}`}
        onClick={() => onOpenDetail?.(row)}
      >
        {text}
      </Typography.Text>
    </Tooltip>
  )
}

/**
 * 匹配结果主表（8 列）。
 *
 * **列的语义分工**（spec §3.5 / §3.8）：
 *
 * | # | 列 | 为什么这样 |
 * |---|---|---|
 * | 1 | 实体名称 | 需求侧实体名 + 类型 Tag |
 * | 2 | 类别 | **定性语义** → Tag（语义色） |
 * | 3 | 影响等级 | **有序量级** → 独立列、可排序（灰阶 + high 标红） |
 * | 4 | 置信度 | 可排序；低于阈值标黄 |
 * | 5 | 匹配到的基线 | 名字优先（裸 id 只作兜底） |
 * | 6 | 判定理由 | **单行截断**，绝不撑行高 |
 * | 7 | 来源 | 命中渠道 |
 * | 8 | 操作 | 【详情】 |
 *
 * **类别与影响等级是两套色系**（spec §3.8）：类别用语义色（绿 / 橙 / 蓝），
 * 影响等级用中性灰阶 + high 标红——混用会让「变更-high」与「受影响-high」
 * 在视觉上打架。
 */
export default function MatchEntityTable({
  rows,
  loading,
  lowConfidenceThreshold,
  selectedIds,
  onSelectedChange,
  onOpenDetail,
}: Props) {
  const rowSelection: TableRowSelection<MatchEntity> = {
    selectedRowKeys: selectedIds,
    onChange: (keys) => onSelectedChange(keys.map((key) => Number(key))),
  }

  const columns: ColumnsType<MatchEntity> = [
    {
      title: '实体名称',
      dataIndex: 'entity_name',
      width: 240,
      render: (value: string, row) => (
        <Space size={4}>
          <Tag color="geekblue">
            {MATCH_ENTITY_TYPE_LABEL[row.entity_type] ?? row.entity_type}
          </Tag>
          <span data-testid={`match-entity-name-${row.id}`}>{value}</span>
        </Space>
      ),
    },
    {
      title: '类别',
      dataIndex: 'category',
      width: 90,
      render: (category: string) => (
        <Tag
          color={MATCH_CATEGORY_META[category]?.color ?? 'default'}
          data-testid={`match-entity-category-${category}`}
        >
          {MATCH_CATEGORY_META[category]?.label ?? category}
        </Tag>
      ),
    },
    {
      title: '影响等级',
      dataIndex: 'impact_level',
      // **列宽必须放得下「影响等级」四字 + 排序图标**——窄了表头会折成两行，
      // 表格高度乱跳（与「判定理由不撑行高」同一类毛病）。
      width: 110,
      sorter: (a, b) =>
        (MATCH_IMPACT_ORDER[a.impact_level] ?? 0) -
        (MATCH_IMPACT_ORDER[b.impact_level] ?? 0),
      render: (level: string) => (
        <Tag color={MATCH_IMPACT_META[level]?.color ?? 'default'}>
          {MATCH_IMPACT_META[level]?.label ?? level}
        </Tag>
      ),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 100,
      sorter: (a, b) => a.confidence - b.confidence,
      render: (confidence: number, row) => {
        const text = confidence.toFixed(2)
        // 阈值**用后端下发的那个**（spec §3.10）：不用行上的 `low_confidence`
        // 标记——那个是后端在落库时算的，前端要能按同一个阈值自行判断
        // （筛选器「仅看待人工确认」用的是阈值，不是标记）。
        if (confidence < lowConfidenceThreshold) {
          return (
            <Tag color="warning" data-testid={`match-entity-lowconf-${row.id}`}>
              ⚠ {text}
            </Tag>
          )
        }
        return <span>{text}</span>
      },
    },
    {
      title: '匹配到的基线',
      key: 'matched',
      width: 220,
      render: (_: unknown, row) => (
        <span data-testid={`match-entity-target-${row.id}`}>
          {matchedTargetLabel(
            row.matched_target_type,
            row.matched_target_id,
            row.matched_target_name,
          )}
        </span>
      ),
    },
    {
      title: '判定理由',
      key: 'reason',
      width: REASON_COLUMN_WIDTH,
      render: (_: unknown, row) => <ReasonCell row={row} onOpenDetail={onOpenDetail} />,
    },
    {
      title: '来源',
      key: 'source',
      width: 100,
      render: (_: unknown, row) =>
        row.guard_note ? (
          <Tooltip title={row.guard_note}>
            <Tag color="purple">护栏改判</Tag>
          </Tooltip>
        ) : (
          <Tag color="default">模型判定</Tag>
        ),
    },
    {
      title: '操作',
      key: 'actions',
      width: 90,
      render: (_: unknown, row) => (
        <Button
          size="small"
          data-testid={`match-entity-detail-${row.id}`}
          onClick={() => onOpenDetail?.(row)}
        >
          详情
        </Button>
      ),
    },
  ]

  return (
    <>
      <style>{COMPACT_ROW_CSS}</style>
      <Table<MatchEntity>
        rowKey="id"
        className="match-entity-table"
        columns={columns}
        dataSource={rows}
        loading={loading}
        rowSelection={rowSelection}
        pagination={false}
        size="small"
        // **列宽固定 + 横向滚动**，不让表格自己压缩列宽：
        // 压缩会让「实体名称」「匹配到的基线」折行，行高失控；
        // 而「判定理由」列必须**恰好 260px**（spec §3.9 第 1 条），
        // 压缩列宽等于把「判定理由不撑爆行高」这条约束架空。
        scroll={{ x: TABLE_TOTAL_WIDTH }}
        locale={{ emptyText: '还没有匹配结果' }}
        data-testid="match-entity-table"
      />
    </>
  )
}
