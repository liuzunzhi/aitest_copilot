import {
  Alert,
  App as AntdApp,
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tooltip,
  Typography,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { TableRowSelection } from 'antd/es/table/interface'
import type { HTMLAttributes } from 'react'
import { useCallback, useEffect, useState } from 'react'

import {
  adoptNewDraft,
  fetchNewDrafts,
  listBaselineFunctions,
  listBaselineModules,
  skipNewDraft,
  updateNewDraft,
} from '../api'
import type { NewDraft } from '../api'
import { errorMessage } from '../api/client'
import ChapterPicker from './ChapterPicker'
import {
  LABEL_META,
  NEW_DRAFT_ENTITY_META,
  NEW_DRAFT_SOURCE_META,
  labelTag,
  newDraftEntityTag,
} from './incrementalMeta'

interface Props {
  projectId: number
  analysisId: number
  /** 草稿归属的文档 / 版本——章节选择器要用。 */
  documentId: number
  documentVersionId: number
  /** 编辑 / 采纳 / 丢弃的权限（访客不可操作）。 */
  canWrite: boolean
  /** 采纳或丢弃成功后通知外层刷新（结论总览的统计要跟着变）。 */
  onChanged?: () => void
}

/** 标签下拉的四类（spec §6.4：`new`/`changed`/`affected`/`unchanged`）。 */
const LABEL_OPTIONS = Object.entries(LABEL_META).map(([value, meta]) => ({
  value,
  label: meta.label,
}))

/** 采纳时要选的父级。 */
type ParentOption = { value: number; label: string }

/**
 * 待处理新增草稿面板（13 期 T201）。
 *
 * **草稿不是结论行**：它没有 `target_id`，所以走「采纳进基线」（建实体）
 * 而不是「评审回写」（打标签）。两条路径见 spec §3.11，**不得混用**。
 *
 * **只列 `pending`**：已采纳 / 已丢弃的草稿是审计痕迹，不该继续占着
 * 待办列表（用户看的是「还需要我决定什么」）。
 */
export default function NewDraftPanel({
  projectId,
  analysisId,
  documentId,
  documentVersionId,
  canWrite,
  onChanged,
}: Props) {
  const { message } = AntdApp.useApp()

  const [drafts, setDrafts] = useState<NewDraft[]>([])
  // 初值 `true`：挂载后立刻要拉一次列表，这样 effect 里不必先置 loading
  const [loading, setLoading] = useState(true)
  const [selectedIds, setSelectedIds] = useState<number[]>([])

  // 编辑弹窗
  const [editing, setEditing] = useState<NewDraft | null>(null)
  const [saving, setSaving] = useState(false)
  const [editForm] = Form.useForm()
  const [editChapterId, setEditChapterId] = useState<number | null>(null)

  // 采纳弹窗（单条）
  const [adopting, setAdopting] = useState<NewDraft | null>(null)
  const [parentOptions, setParentOptions] = useState<ParentOption[]>([])
  const [parentLoading, setParentLoading] = useState(false)
  const [parentId, setParentId] = useState<number | null>(null)
  const [adoptSubmitting, setAdoptSubmitting] = useState(false)

  // 批量采纳（同类型一起，用一个父级）
  const [batchAdopting, setBatchAdopting] = useState(false)
  const [batchParentId, setBatchParentId] = useState<number | null>(null)
  const [batchSubmitting, setBatchSubmitting] = useState(false)

  const [busyId, setBusyId] = useState<number | null>(null)

  /** 落一次列表数据 + 修掉已消失的勾选（采纳 / 丢弃后旧 id 不再存在）。 */
  const applyItems = useCallback((items: NewDraft[]) => {
    setDrafts(items)
    const alive = new Set(items.map((item) => item.id))
    setSelectedIds((current) => current.filter((id) => alive.has(id)))
  }, [])

  /**
   * 首次加载。
   *
   * **不在 effect 体内同步 `setState`**（`react/set-state-in-effect`）：
   * 所有状态更新都发生在 `await` 之后。`loading` 初值就是 `true`，
   * 所以这里不需要先置 `true`。
   */
  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const page = await fetchNewDrafts(projectId, analysisId, {
          status: 'pending',
          page_size: 200,
        })
        if (!cancelled) applyItems(page.items)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [analysisId, applyItems, message, projectId])

  /** 用户操作后的刷新（不在 effect 里，可以正常置 loading）。 */
  const reload = useCallback(async () => {
    setLoading(true)
    try {
      const page = await fetchNewDrafts(projectId, analysisId, {
        status: 'pending',
        page_size: 200,
      })
      applyItems(page.items)
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [analysisId, applyItems, message, projectId])

  /** 按草稿实体类型取「可选的父级」。 */
  const loadParents = useCallback(
    async (entityType: string): Promise<ParentOption[]> => {
      if (entityType === 'function') {
        const page = await listBaselineModules(projectId, {
          status: 'active',
          page_size: 200,
        })
        return page.items.map((item) => ({ value: item.id, label: item.name }))
      }
      if (entityType === 'feature_point') {
        const page = await listBaselineFunctions(projectId, {
          status: 'active',
          page_size: 200,
        })
        return page.items.map((item) => ({
          value: item.id,
          label: `${item.module_name} / ${item.name}`,
        }))
      }
      // 流程场景没有父级
      return []
    },
    [projectId],
  )

  async function openEdit(draft: NewDraft) {
    setEditing(draft)
    setEditChapterId(draft.source_chapter_id)
    editForm.setFieldsValue({
      name: draft.name,
      description: draft.description ?? '',
      label_type: draft.label_type,
    })
  }

  async function submitEdit() {
    if (!editing) return
    try {
      const values = await editForm.validateFields()
      setSaving(true)
      await updateNewDraft(projectId, editing.id, {
        name: values.name,
        description: values.description ? values.description : null,
        source_chapter_id: editChapterId,
        label_type: values.label_type,
      })
      message.success('草稿已更新')
      setEditing(null)
      await reload()
      onChanged?.()
    } catch (error) {
      if (error && typeof error === 'object' && 'errorFields' in error) return
      message.error(errorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  async function openAdopt(draft: NewDraft) {
    setAdopting(draft)
    setParentId(null)
    setParentLoading(true)
    setParentOptions([])
    try {
      setParentOptions(await loadParents(draft.entity_type))
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setParentLoading(false)
    }
  }

  async function submitAdopt() {
    if (!adopting) return
    // 功能 / 功能点必须有父级；流程场景没有
    if (adopting.entity_type !== 'process_scenario' && parentId === null) {
      message.warning('请选择所属父级')
      return
    }
    setAdoptSubmitting(true)
    try {
      const result = await adoptNewDraft(projectId, adopting.id, {
        parent_id: adopting.entity_type === 'process_scenario' ? null : parentId,
      })
      message.success(`已采纳「${result.entity_name}」进基线`)
      setAdopting(null)
      await reload()
      onChanged?.()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setAdoptSubmitting(false)
    }
  }

  async function openBatchAdopt() {
    const chosen = drafts.filter((item) => selectedIds.includes(item.id))
    if (!chosen.length) return
    const types = new Set(chosen.map((item) => item.entity_type))
    if (types.size > 1) {
      message.warning('批量采纳要求所选草稿类型一致，请分批处理')
      return
    }
    const entityType = chosen[0].entity_type
    setBatchAdopting(true)
    setBatchParentId(null)
    setParentLoading(true)
    setParentOptions([])
    try {
      setParentOptions(await loadParents(entityType))
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setParentLoading(false)
    }
  }

  async function submitBatchAdopt() {
    const chosen = drafts.filter((item) => selectedIds.includes(item.id))
    if (!chosen.length) return
    const needsParent = chosen[0].entity_type !== 'process_scenario'
    if (needsParent && batchParentId === null) {
      message.warning('请选择所属父级')
      return
    }
    setBatchSubmitting(true)
    let ok = 0
    let failed = 0
    try {
      // 逐条调（后端没有批量采纳接口）：一条失败不影响其余，最后汇总
      for (const draft of chosen) {
        try {
          await adoptNewDraft(projectId, draft.id, {
            parent_id: needsParent ? batchParentId : null,
          })
          ok += 1
        } catch {
          failed += 1
        }
      }
      if (ok) message.success(`已采纳 ${ok} 条草稿进基线`)
      if (failed) message.warning(`${failed} 条采纳失败（可能同名或父级已归档）`)
      setBatchAdopting(false)
      setSelectedIds([])
      await reload()
      onChanged?.()
    } finally {
      setBatchSubmitting(false)
    }
  }

  async function skip(draft: NewDraft) {
    setBusyId(draft.id)
    try {
      await skipNewDraft(projectId, draft.id)
      message.success('已丢弃该草稿')
      setSelectedIds((current) => current.filter((id) => id !== draft.id))
      await reload()
      onChanged?.()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setBusyId(null)
    }
  }

  async function batchSkip() {
    const chosen = drafts.filter((item) => selectedIds.includes(item.id))
    if (!chosen.length) return
    setBatchSubmitting(true)
    let failed = 0
    try {
      for (const draft of chosen) {
        try {
          await skipNewDraft(projectId, draft.id)
        } catch {
          failed += 1
        }
      }
      if (failed) {
        message.warning(`${failed} 条丢弃失败`)
      } else {
        message.success(`已丢弃 ${chosen.length} 条草稿`)
      }
      setSelectedIds([])
      await reload()
      onChanged?.()
    } finally {
      setBatchSubmitting(false)
    }
  }

  const rowSelection: TableRowSelection<NewDraft> = {
    selectedRowKeys: selectedIds,
    onChange: (keys) => setSelectedIds(keys as number[]),
  }

  const columns: ColumnsType<NewDraft> = [
    {
      title: '名称',
      dataIndex: 'name',
      render: (value: string, row) => (
        <Tooltip title={row.rationale ?? undefined}>
          <Typography.Text>{value}</Typography.Text>
        </Tooltip>
      ),
    },
    {
      title: '类型',
      dataIndex: 'entity_type',
      width: 100,
      render: (value: string) => newDraftEntityTag(value),
    },
    {
      title: '标签',
      dataIndex: 'label_type',
      width: 100,
      render: (value: string) => labelTag(value),
    },
    {
      title: '归属章节',
      dataIndex: 'source_chapter_title',
      width: 160,
      render: (value: string | null) =>
        value ? (
          <Typography.Text>{value}</Typography.Text>
        ) : (
          <Typography.Text type="secondary">未指定章节</Typography.Text>
        ),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 90,
      render: (value: number | null) => (value === null ? '—' : value.toFixed(2)),
    },
    {
      title: '来源',
      dataIndex: 'source',
      width: 110,
      render: (value: string) => NEW_DRAFT_SOURCE_META[value]?.label ?? value,
    },
    {
      title: '操作',
      key: 'actions',
      width: 200,
      render: (_: unknown, row) => (
        <Space size={4}>
          <Button
            size="small"
            type="link"
            disabled={!canWrite}
            data-testid={`new-draft-edit-btn-${row.id}`}
            onClick={() => void openEdit(row)}
          >
            编辑
          </Button>
          <Button
            size="small"
            type="link"
            disabled={!canWrite}
            data-testid={`new-draft-adopt-btn-${row.id}`}
            onClick={() => void openAdopt(row)}
          >
            采纳
          </Button>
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
              loading={busyId === row.id}
              disabled={!canWrite}
              data-testid={`new-draft-skip-btn-${row.id}`}
            >
              丢弃
            </Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }} data-testid="new-draft-section">
      <Space wrap>
        <Typography.Text strong>待处理新增草稿（{drafts.length}）</Typography.Text>
        <Button
          size="small"
          disabled={!canWrite || !selectedIds.length}
          data-testid="new-draft-batch-adopt-btn"
          onClick={() => void openBatchAdopt()}
        >
          批量采纳({selectedIds.length})
        </Button>
        <Popconfirm
          title={`丢弃选中的 ${selectedIds.length} 条草稿？`}
          okText="丢弃"
          okButtonProps={{ danger: true }}
          cancelText="取消"
          disabled={!canWrite || !selectedIds.length}
          onConfirm={() => void batchSkip()}
        >
          <Button size="small" danger disabled={!canWrite || !selectedIds.length}>
            批量丢弃({selectedIds.length})
          </Button>
        </Popconfirm>
        <Button
          size="small"
          disabled={!selectedIds.length}
          onClick={() => setSelectedIds([])}
        >
          清空选择
        </Button>
      </Space>

      <Alert
        type="info"
        showIcon
        message="草稿是「AI 识别出、基线库里还没有」的实体。采纳会创建正式基线实体；丢弃只标记状态，行仍保留。"
      />

      <Table<NewDraft>
        size="small"
        rowKey="id"
        loading={loading}
        dataSource={drafts}
        columns={columns}
        rowSelection={rowSelection}
        pagination={false}
        data-testid="new-draft-table"
        // 行锚点：e2e 用 `new-draft-row-{id}` 定位具体某一行。
        // TS 的 `HTMLAttributes` 不带 `data-*` 索引签名（JSX 里允许是因为
        // 带连字符的属性名走特例），对象字面量要显式断言一下。
        onRow={(row) =>
          ({
            'data-testid': `new-draft-row-${row.id}`,
          }) as HTMLAttributes<HTMLElement>
        }
        locale={{ emptyText: '本次分析未识别出新增基线实体。' }}
      />

      {/* 编辑弹窗：四个字段（名称 / 描述 / 归属章节 / 标签） */}
      <Modal
        open={Boolean(editing)}
        title="编辑草稿"
        okText="保存"
        cancelText="取消"
        confirmLoading={saving}
        destroyOnHidden
        onCancel={() => setEditing(null)}
        onOk={() => void submitEdit()}
        data-testid="new-draft-edit-modal"
      >
        <Form form={editForm} layout="vertical">
          <Form.Item
            name="name"
            label="名称"
            rules={[{ required: true, message: '请输入实体名称' }]}
          >
            <Input maxLength={128} />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={3} maxLength={500} showCount />
          </Form.Item>
          <Form.Item label="归属章节">
            <ChapterPicker
              projectId={projectId}
              documentId={documentId}
              versionId={documentVersionId}
              mode="single"
              value={editChapterId}
              onChange={(value) => setEditChapterId(value as number | null)}
              testId="new-draft-chapter-picker"
            />
          </Form.Item>
          <Form.Item name="label_type" label="标签">
            <Select options={LABEL_OPTIONS} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 采纳弹窗：先选父级再调接口 */}
      <Modal
        open={Boolean(adopting)}
        title="采纳进基线"
        okText="采纳"
        cancelText="取消"
        confirmLoading={adoptSubmitting}
        destroyOnHidden
        onCancel={() => setAdopting(null)}
        onOk={() => void submitAdopt()}
        data-testid="new-draft-adopt-modal"
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Typography.Text>
            {adopting
              ? `将「${adopting.name}」创建为${
                  NEW_DRAFT_ENTITY_META[adopting.entity_type]?.label ??
                  adopting.entity_type
                }`
              : ''}
          </Typography.Text>
          {adopting?.entity_type === 'process_scenario' ? (
            <Typography.Text type="secondary">
              流程场景没有父级，确认后直接创建。
            </Typography.Text>
          ) : (
            <Select
              style={{ width: '100%' }}
              loading={parentLoading}
              placeholder={
                adopting?.entity_type === 'function' ? '选择所属模块' : '选择所属功能'
              }
              options={parentOptions}
              value={parentId ?? undefined}
              onChange={(value) => setParentId(value)}
              showSearch
              optionFilterProp="label"
              data-testid="new-draft-adopt-parent"
            />
          )}
        </Space>
      </Modal>

      {/* 批量采纳弹窗 */}
      <Modal
        open={batchAdopting}
        title="批量采纳进基线"
        okText="全部采纳"
        cancelText="取消"
        confirmLoading={batchSubmitting}
        destroyOnHidden
        onCancel={() => setBatchAdopting(false)}
        onOk={() => void submitBatchAdopt()}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Typography.Text>共 {selectedIds.length} 条草稿</Typography.Text>
          {parentOptions.length ? (
            <Select
              style={{ width: '100%' }}
              loading={parentLoading}
              placeholder="选择统一父级"
              options={parentOptions}
              value={batchParentId ?? undefined}
              onChange={(value) => setBatchParentId(value)}
              showSearch
              optionFilterProp="label"
            />
          ) : (
            <Typography.Text type="secondary">
              流程场景没有父级，确认后直接创建。
            </Typography.Text>
          )}
        </Space>
      </Modal>
    </Space>
  )
}
