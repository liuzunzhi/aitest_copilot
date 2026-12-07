import { useEffect, useState } from 'react'
import { App as AntdApp, Descriptions, Empty, Modal, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'

import { getChapterLinkHistory } from '../api'
import type { ChapterLink, ChapterLinkHistory } from '../api'
import { errorMessage } from '../api/client'
import {
  LINK_AUDIT_ACTION_META,
  LINK_TYPE_META,
  linkSourceTag,
  linkStatusTag,
  linkTypeTag,
} from './incrementalMeta'

interface Props {
  projectId: number
  documentId: number
  versionId: number
  /** 为 `null` 时弹窗关闭。 */
  link: ChapterLink | null
  onClose: () => void
}

/** 审计动作 → 中文；未知动作原样显示（后端加了新动作时不至于显示空白）。 */
function actionLabel(action: string) {
  return LINK_AUDIT_ACTION_META[action] ?? action
}

/**
 * 把审计里的类型值翻成中文——与表格「类型」列用**同一套** `LINK_TYPE_META`。
 *
 * 不翻的话用户看到的是 `references → depends_on`，得自己对照上方的类型标签
 * 才能看懂改了什么。
 */
function linkTypeText(value: unknown): string | null {
  if (typeof value !== 'string') return null
  return LINK_TYPE_META[value]?.label ?? value
}

/**
 * 从审计的 before/after 里取出「关系类型」的前后值，拼成一句人话。
 *
 * **只有 `link_type` 值得展示**：用户改的只有类型，
 * 端点 / 状态两侧本来就相同，展示出来全是噪音。
 * 拿不到类型（`create` 动作的 before 是 null）→ 返回 null，不显示这一栏。
 */
function typeChangeOf(item: ChapterLinkHistory): string | null {
  const before = linkTypeText(item.before_data?.link_type)
  const after = linkTypeText(item.after_data?.link_type)
  if (before === null && after === null) return null
  return `${before ?? '（无）'} → ${after ?? '（无）'}`
}

/**
 * 引用关系详情弹窗（12.5 期 · 可解释性）。
 *
 * 用户诉求：「AI 分析的结果必须支持查看细节……展示大模型给出的分析理由
 * （rationale）和置信度（confidence），让用户能根据理由判断是否采纳。」
 *
 * **对所有来源的边都可用**：规则边与人工边没有 `rationale`，显示「无」。
 * 只给 AI 边加按钮会让表格里有的行有、有的行没有，界面不整齐。
 *
 * **14 期 T215 加「修改记录」区**：让用户能回答
 * 「这条边什么时候被谁改过、之前是什么类型」。记录走审计表，
 * 覆盖创建 / 采纳 / 编辑 / 作废四类动作，按时间倒序。
 */
export default function ChapterLinkDetailModal({
  projectId,
  documentId,
  versionId,
  link,
  onClose,
}: Props) {
  const { message } = AntdApp.useApp()
  const [history, setHistory] = useState<ChapterLinkHistory[]>([])
  /**
   * **已加载记录所属的边 id**——用它派生 loading，而不是另开一个 `loading` state。
   *
   * 原因：`setState` 直接写在 effect 体内会触发 `react/set-state-in-effect`
   * （多一轮渲染）。`setHistory` 在 `await` 之后写没问题，
   * 但「开始加载时同步置 `loading=true`」写在 effect 开头就会中这条规则。
   * 派生写法既不触发规则，也少一个状态。
   *
   * **关闭弹窗时置回 null**：这样下次打开**同一条**边也会重新拉一次，
   * 不会先闪一遍上次的旧记录。
   */
  const [loadedLinkId, setLoadedLinkId] = useState<number | null>(null)
  const historyLoading = link !== null && loadedLinkId !== link.id

  /**
   * 拉修改记录。
   *
   * **所有 `setState` 都发生在 `await` 之后**——不在 effect 体内同步 setState。
   */
  useEffect(() => {
    if (!link) return
    let cancelled = false
    void (async () => {
      try {
        const items = await getChapterLinkHistory(
          projectId,
          documentId,
          versionId,
          link.id,
        )
        if (!cancelled) setHistory(items)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoadedLinkId(link.id)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [link, projectId, documentId, versionId, message])

  /** 关闭时把「已加载」清空——下次打开同一条边也会重新拉。 */
  function close() {
    setLoadedLinkId(null)
    setHistory([])
    onClose()
  }

  const historyColumns: ColumnsType<ChapterLinkHistory> = [
    {
      title: '时间',
      dataIndex: 'created_at',
      width: 160,
      render: (value: string) => new Date(value).toLocaleString(),
    },
    {
      title: '操作人',
      dataIndex: 'actor_name',
      width: 110,
      render: (value: string | null) => value ?? '—',
    },
    {
      title: '动作',
      dataIndex: 'action',
      width: 90,
      render: (value: string) => <Tag>{actionLabel(value)}</Tag>,
    },
    {
      title: '关系类型变化',
      key: 'typeChange',
      render: (_: unknown, row) => typeChangeOf(row) ?? '—',
    },
  ]

  return (
    <Modal
      title="引用关系详情"
      open={link !== null}
      onCancel={close}
      footer={null}
      width={720}
    >
      <div data-testid="chapter-link-detail-modal">
        {link ? (
          <>
            <Descriptions column={1} size="small" bordered>
              <Descriptions.Item label="源章节">
                {link.from_chapter_title ?? `章节 #${link.from_chapter_id}`}
              </Descriptions.Item>
              <Descriptions.Item label="目标">
                {link.to_chapter_id !== null
                  ? (link.to_chapter_title ?? `章节 #${link.to_chapter_id}`)
                  : `实体「${link.entity}」`}
              </Descriptions.Item>
              <Descriptions.Item label="关系类型">
                {linkTypeTag(link.link_type)}
              </Descriptions.Item>
              <Descriptions.Item label="来源">
                {linkSourceTag(link.source)}
              </Descriptions.Item>
              <Descriptions.Item label="状态">
                {linkStatusTag(link.status)}
              </Descriptions.Item>
              <Descriptions.Item label="置信度">
                {link.confidence === null ? '无' : link.confidence.toFixed(2)}
              </Descriptions.Item>
              <Descriptions.Item label="分析理由">
                <Typography.Paragraph
                  style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}
                  data-testid="chapter-link-detail-rationale"
                >
                  {link.rationale ?? '无'}
                </Typography.Paragraph>
              </Descriptions.Item>
            </Descriptions>

            <Typography.Title level={5} style={{ marginTop: 16, marginBottom: 8 }}>
              修改记录
            </Typography.Title>
            <Table<ChapterLinkHistory>
              size="small"
              rowKey="id"
              columns={historyColumns}
              dataSource={history}
              pagination={false}
              loading={historyLoading}
              locale={{
                emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无修改记录" />,
              }}
              data-testid="chapter-link-history-table"
            />
          </>
        ) : null}
      </div>
    </Modal>
  )
}
