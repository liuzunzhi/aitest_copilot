import {
  App as AntdApp,
  Button,
  Input,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useMemo, useState } from 'react'

import {
  adoptNewDraft,
  fetchNewDrafts,
  listBaselineModules,
  skipNewDraft,
  updateNewDraft,
} from '../api'
import type { BaselineModule, NewDraft } from '../api'
import { errorMessage } from '../api/client'

interface Props {
  projectId: number
  analysisId: number
  /** 采纳是写操作（成员即可），这里沿用页面既有的管理员口径。 */
  canWrite: boolean
  /** 章节 id → 标题（行内编辑「归属章节」的选项）。 */
  chapterTitles: Record<number, string>
}

/** 单行编辑态（**同一时刻只编辑一行**：多行同时编辑会让「保存」归属不清）。 */
interface EditingState {
  id: number
  name: string
  description: string
  sourceChapterId: number | null
}

const ENTITY_TYPE_LABEL: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
  process_scenario: '流程场景',
}

/**
 * Tab ②「新增实体」：匹配阶段判为 `new` 的实体队列（15 期 T241 · AC-391 / R14）。
 *
 * **写路径零新建**：采纳走既有 `POST /new-drafts/{id}/adopt`
 * （建实体 + 写 `new` 标签 + 审计都在那一条链路上）。
 *
 * **为什么每行都要选「所属模块」**：功能草稿必须挂在模块下，后端 `parent_id`
 * 缺省会直接 400 `ADOPT_TARGET_INVALID`。把选择放在行内（而不是全局一个），
 * 是因为同一批新增实体可能属于不同模块。
 *
 * **行内编辑**：草稿名 / 描述 / 归属章节复用既有 `PATCH /new-drafts/{id}`；
 * 保存后重新拉列表（**不刷新页面**），保证看到的是后端真实值。
 *
 * **「丢弃」入口**（T244 旧轨退役时补齐）：旧轨草稿面板的三个动作
 * ——编辑 / 采纳 / **丢弃**——在新链路**一个都不能少**，
 * 否则模型误判的新增实体无法标为「已跳过」，草稿会永远挂在待处理队列里。
 */
export default function MatchNewDraftPanel({
  projectId,
  analysisId,
  canWrite,
  chapterTitles,
}: Props) {
  const { message } = AntdApp.useApp()

  const [drafts, setDrafts] = useState<NewDraft[]>([])
  const [modules, setModules] = useState<BaselineModule[]>([])
  // 初值 `true`：effect 里不写 `setLoading(true)`（避免 set-state-in-effect 警告）
  const [loading, setLoading] = useState(true)
  const [adopting, setAdopting] = useState(false)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [editing, setEditing] = useState<EditingState | null>(null)
  /** 正在丢弃的草稿 id（**行级 loading**，避免整表转圈）。 */
  const [skippingId, setSkippingId] = useState<number | null>(null)
  /** 草稿 id → 采纳时挂的父级（模块 / 功能）id。 */
  const [parents, setParents] = useState<Record<number, number | undefined>>({})
  /** 递增触发重拉（保存 / 采纳后刷新列表，**不刷新页面**）。 */
  const [reloadToken, setReloadToken] = useState(0)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const [page, modulePage] = await Promise.all([
          fetchNewDrafts(projectId, analysisId, {
            status: 'pending',
            page_size: 200,
          }),
          listBaselineModules(projectId, { page_size: 200 }),
        ])
        if (cancelled) return
        setDrafts(page.items)
        setModules(modulePage.items)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, analysisId, message, reloadToken])

  function refresh() {
    setLoading(true)
    setReloadToken((value) => value + 1)
  }

  const moduleOptions = useMemo(
    () => modules.map((item) => ({ value: item.id, label: item.name })),
    [modules],
  )

  const chapterOptions = useMemo(
    () =>
      Object.entries(chapterTitles).map(([id, title]) => ({
        value: Number(id),
        label: title,
      })),
    [chapterTitles],
  )

  function beginEdit(row: NewDraft) {
    setEditing({
      id: row.id,
      name: row.name,
      description: row.description ?? '',
      sourceChapterId: row.source_chapter_id,
    })
  }

  async function saveEditing() {
    if (!editing) return
    const name = editing.name.trim()
    if (!name) {
      message.warning('草稿名不能为空')
      return
    }
    try {
      await updateNewDraft(projectId, editing.id, {
        name,
        description: editing.description.trim() || null,
        source_chapter_id: editing.sourceChapterId,
      })
      message.success('已保存')
      setEditing(null)
      refresh()
    } catch (error) {
      message.error(errorMessage(error))
    }
  }

  async function adoptSelected() {
    const items = drafts.filter((draft) => selectedIds.includes(draft.id))
    if (!items.length) {
      message.warning('请先勾选要采纳的草稿')
      return
    }
    const missing = items.filter(
      (draft) => draft.entity_type === 'function' && !parents[draft.id],
    )
    if (missing.length) {
      message.warning(`有 ${missing.length} 条功能草稿未选择「所属模块」`)
      return
    }
    setAdopting(true)
    let succeeded = 0
    const failures: string[] = []
    for (const draft of items) {
      try {
        await adoptNewDraft(projectId, draft.id, {
          parent_id: parents[draft.id] ?? null,
        })
        succeeded += 1
      } catch (error) {
        failures.push(`${draft.name}：${errorMessage(error)}`)
      }
    }
    setAdopting(false)
    if (succeeded) message.success(`已采纳并写入基线 ${succeeded} 条`)
    if (failures.length) message.error(failures[0])
    setSelectedIds([])
    refresh()
  }

  /**
   * 丢弃一条草稿（**T244 旧轨退役时补齐**）。
   *
   * **为什么必须有**：旧轨草稿面板有「编辑 / 采纳 / **丢弃**」三个动作，
   * 退役后新链路 Tab ② 若只留前两个，**丢弃能力就丢了**——
   * 用户没法把模型误判的新增实体标成「已跳过」，草稿会永远挂在待处理队列里。
   *
   * **复用既有端点** `POST /new-drafts/{id}/skip`（`status='skipped'`，行不删），
   * **零新增后端**。
   */
  async function skip(draft: NewDraft) {
    setSkippingId(draft.id)
    try {
      await skipNewDraft(projectId, draft.id)
      message.success('已丢弃该草稿')
      setSelectedIds((current) => current.filter((id) => id !== draft.id))
      refresh()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setSkippingId(null)
    }
  }

  const columns: ColumnsType<NewDraft> = [
    {
      title: '草稿名',
      key: 'name',
      width: 220,
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Input
            value={editing.name}
            onChange={(event) =>
              setEditing({ ...editing, name: event.target.value })
            }
            data-testid={`match-draft-name-${row.id}`}
          />
        ) : (
          <span data-testid={`match-draft-title-${row.id}`}>{row.name}</span>
        ),
    },
    {
      title: '类型',
      dataIndex: 'entity_type',
      width: 90,
      render: (value: string) => (
        <Tag>{ENTITY_TYPE_LABEL[value] ?? value}</Tag>
      ),
    },
    {
      title: '归属章节',
      key: 'chapter',
      width: 190,
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Select
            style={{ width: '100%' }}
            value={editing.sourceChapterId ?? undefined}
            placeholder="选择章节"
            options={chapterOptions}
            showSearch
            optionFilterProp="label"
            onChange={(value) =>
              setEditing({ ...editing, sourceChapterId: value })
            }
            data-testid={`match-draft-chapter-${row.id}`}
          />
        ) : (
          <span>
            {row.source_chapter_title ??
              (row.source_chapter_id != null
                ? chapterTitles[row.source_chapter_id] ?? `章节 #${row.source_chapter_id}`
                : '—')}
          </span>
        ),
    },
    {
      title: '所属模块',
      key: 'parent',
      width: 170,
      render: (_: unknown, row) => (
        <Select
          style={{ width: '100%' }}
          value={parents[row.id]}
          placeholder="选择模块"
          options={moduleOptions}
          showSearch
          optionFilterProp="label"
          onChange={(value) =>
            setParents((prev) => ({ ...prev, [row.id]: value }))
          }
          disabled={!canWrite || row.entity_type !== 'function'}
          data-testid={`match-draft-parent-${row.id}`}
        />
      ),
    },
    {
      title: '描述',
      key: 'description',
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Input.TextArea
            autoSize={{ minRows: 1, maxRows: 3 }}
            value={editing.description}
            onChange={(event) =>
              setEditing({ ...editing, description: event.target.value })
            }
            data-testid={`match-draft-desc-${row.id}`}
          />
        ) : (
          <Typography.Text
            type={row.description ? undefined : 'secondary'}
            ellipsis
            style={{ maxWidth: 320, display: 'inline-block' }}
          >
            {row.description || '—'}
          </Typography.Text>
        ),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 90,
      render: (value: number | null) => (value == null ? '—' : value.toFixed(2)),
    },
    {
      title: '操作',
      key: 'actions',
      width: 170,
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Space size={4}>
            <Button
              size="small"
              type="link"
              onClick={saveEditing}
              data-testid={`match-draft-save-${row.id}`}
            >
              保存
            </Button>
            <Button size="small" type="link" onClick={() => setEditing(null)}>
              取消
            </Button>
          </Space>
        ) : (
          <Space size={4}>
            <Button
              size="small"
              disabled={!canWrite}
              onClick={() => beginEdit(row)}
              data-testid={`match-draft-edit-${row.id}`}
            >
              编辑
            </Button>
            {/* 丢弃（**T244 补齐旧轨的丢弃能力**，见上面 skip() 的注释） */}
            <Popconfirm
              title="丢弃这条草稿？"
              description="丢弃后该草稿不会再出现在待处理列表，行仍保留可追溯。"
              okText="丢弃"
              okButtonProps={{ danger: true }}
              cancelText="取消"
              disabled={!canWrite}
              onConfirm={() => void skip(row)}
            >
              <Button
                size="small"
                type="link"
                danger
                loading={skippingId === row.id}
                disabled={!canWrite}
                data-testid={`match-draft-skip-${row.id}`}
              >
                丢弃
              </Button>
            </Popconfirm>
          </Space>
        ),
    },
  ]

  return (
    <div data-testid="match-drafts-panel">
      <Table<NewDraft>
        rowKey="id"
        columns={columns}
        dataSource={drafts}
        loading={loading}
        pagination={false}
        size="small"
        rowSelection={{
          selectedRowKeys: selectedIds,
          onChange: (keys) => setSelectedIds(keys.map((key) => Number(key))),
        }}
        locale={{ emptyText: '本轮没有待处理的新增实体' }}
        data-testid="match-draft-table"
      />
      <Space style={{ marginTop: 8 }}>
        <Button
          type="primary"
          loading={adopting}
          disabled={!canWrite || !selectedIds.length}
          onClick={adoptSelected}
          data-testid="match-adopt-btn"
        >
          采纳并写入基线 ({selectedIds.length})
        </Button>
        <Button
          disabled={!selectedIds.length}
          onClick={() => setSelectedIds([])}
          data-testid="match-draft-clear-btn"
        >
          清空选择
        </Button>
      </Space>
    </div>
  )
}
