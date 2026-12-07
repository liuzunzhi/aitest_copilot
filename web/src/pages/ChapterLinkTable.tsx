import { Button, Popconfirm, Space, Table, Tooltip, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { TableRowSelection } from 'antd/es/table/interface'

import type { ChapterLink } from '../api'
import { linkSourceTag, linkTypeTag } from './incrementalMeta'

interface Props {
  links: ChapterLink[]
  /**
   * 待评审区多一个「采纳」按钮，已生效区多一个「编辑」按钮，作废区两者都没有。
   *
   * 三区共用同一套列定义——只有操作列和提示文案有差异。
   */
  mode: 'pending' | 'effective' | 'voided'
  canWrite: boolean
  /** 首次加载 / reload 时的表格骨架。 */
  loading: boolean
  deletingId: number | null
  approvingId: number | null
  /** 编辑中的行；用于给「编辑」按钮加 loading。 */
  editingId?: number | null
  /** 待评审区的勾选配置；已生效区不传（不可多选）。 */
  rowSelection?: TableRowSelection<ChapterLink>
  emptyText: string
  onDetail: (link: ChapterLink) => void
  onDelete: (link: ChapterLink) => void
  onApprove: (link: ChapterLink) => void
  /**
   * 点「编辑」时回调。**不传则不渲染编辑按钮**——
   * 访客本来就没有写权限，编辑按钮对他们是无意义的摆设。
   */
  onEdit?: (link: ChapterLink) => void
}

/** 操作列宽度：待评审区有「采纳 + 编辑 + 删除」，其余区少一个按钮。 */
const ACTION_WIDTH: Record<Props['mode'], number> = {
  pending: 250,
  effective: 180,
  voided: 90,
}

/**
 * 引用边表格（待评审区 / 已生效区 / 已作废区**共用**同一套列定义）。
 *
 * 抽成独立组件而不是在抽屉里写三份 `columns`：
 * 三个区只有「操作列多几个按钮」这一个差异，
 * 写多份列定义迟早漂移（负例：12 期在来源列上踩过三元表达式的坑）。
 */
export default function ChapterLinkTable({
  links,
  mode,
  canWrite,
  loading,
  deletingId,
  approvingId,
  editingId,
  rowSelection,
  emptyText,
  onDetail,
  onDelete,
  onApprove,
  onEdit,
}: Props) {
  // 「作废原因」列只在该区有作废行时才出现——
  // 待评审区 / 已生效区永远没有作废行，挂一列全是「—」纯属噪音。
  const hasVoided = links.some((item) => item.status === 'voided')

  const columns: ColumnsType<ChapterLink> = [
    {
      title: '源章节',
      dataIndex: 'from_chapter_title',
      render: (value: string | null) => value ?? '—',
    },
    {
      title: '类型',
      dataIndex: 'link_type',
      width: 100,
      render: (value: string) => linkTypeTag(value),
    },
    {
      title: '目标',
      key: 'target',
      render: (_: unknown, row) =>
        row.to_chapter_id !== null ? (
          (row.to_chapter_title ?? `章节 #${row.to_chapter_id}`)
        ) : (
          <Typography.Text>实体「{row.entity}」</Typography.Text>
        ),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 84,
      render: (value: number | null) => (value === null ? '—' : value.toFixed(2)),
    },
    {
      title: '来源',
      dataIndex: 'source',
      width: 76,
      render: (value: string) => linkSourceTag(value),
    },
    ...(hasVoided
      ? ([
          {
            title: '作废原因',
            dataIndex: 'void_reason',
            width: 180,
            render: (value: string | null, row: ChapterLink) =>
              value ? (
                <Tooltip title={`作废于 ${row.voided_at ? new Date(row.voided_at).toLocaleString() : '—'}`}>
                  <Typography.Text type="secondary">{value}</Typography.Text>
                </Tooltip>
              ) : (
                <Typography.Text type="secondary">未填写</Typography.Text>
              ),
          },
        ] as ColumnsType<ChapterLink>)
      : []),
    {
      title: '操作',
      key: 'action',
      width: ACTION_WIDTH[mode],
      render: (_: unknown, row) =>
        // 访客没有操作列内容（AC-238：采纳 / 详情 / 删除都只给项目管理员）
        canWrite ? (
          <Space size={4}>
            <Button
              size="small"
              data-testid={`chapter-link-detail-btn-${row.id}`}
              onClick={() => onDetail(row)}
            >
              详情
            </Button>
            {mode === 'pending' ? (
              <Button
                size="small"
                type="primary"
                loading={approvingId === row.id}
                data-testid={`chapter-link-approve-btn-${row.id}`}
                onClick={() => onApprove(row)}
              >
                采纳
              </Button>
            ) : null}
            {/* 编辑：只允许改关系类型。**作废行不可编辑**（后端返 409）。 */}
            {onEdit && (mode === 'pending' || mode === 'effective') ? (
              <Button
                size="small"
                loading={editingId === row.id}
                data-testid={`chapter-link-edit-btn-${row.id}`}
                onClick={() => onEdit(row)}
              >
                编辑
              </Button>
            ) : null}
            {/* 删除（软作废）：**作废行没有这个按钮**——
                再作废一次后端会返 409，给个必然失败的按钮没用。 */}
            {mode === 'voided' ? null : (
              <Popconfirm
                title={
                  mode === 'pending'
                    ? '确认删除这条待评审的引用关系？'
                    : '确认删除这条引用关系？'
                }
                okText="删除"
                cancelText="取消"
                description={
                  row.source === 'rule'
                    ? '删除后再次「按规则重抽」会重新生成这条关系。'
                    : undefined
                }
                onConfirm={() => onDelete(row)}
              >
                <Button
                  size="small"
                  danger
                  loading={deletingId === row.id}
                  data-testid={`chapter-link-delete-btn-${row.id}`}
                >
                  删除
                </Button>
              </Popconfirm>
            )}
          </Space>
        ) : null,
    },
  ]

  return (
    <Table<ChapterLink>
      size="small"
      rowKey="id"
      columns={columns}
      dataSource={links}
      pagination={false}
      loading={loading}
      rowSelection={rowSelection}
      locale={{ emptyText }}
      // **作废行整行置灰**：它是历史痕迹，不该和有效关系长得一样。
      // 用 opacity 而不是改文字色——Tag / 按钮有各自的配色，改色会串。
      onRow={(row) =>
        row.status === 'voided' ? { style: { opacity: 0.55 } } : {}
      }
      data-testid={
        mode === 'pending'
          ? 'chapter-link-pending-table'
          : mode === 'effective'
            ? 'chapter-link-effective-table'
            : 'chapter-link-voided-table'
      }
    />
  )
}
