import { useEffect, useState } from 'react'
import { App as AntdApp, Form, Modal, Select, Typography } from 'antd'

import { updateChapterLink } from '../api'
import type { ChapterLink } from '../api'
import { errorMessage } from '../api/client'

interface Props {
  projectId: number
  documentId: number
  versionId: number
  /** 为 `null` 时弹窗关闭。 */
  link: ChapterLink | null
  onClose: () => void
  /** 编辑成功后回调（父级据此刷新列表）。 */
  onUpdated: (link: ChapterLink) => void
}

/** 类型下拉的选项——与补链表单用同一套文案。 */
const LINK_TYPE_OPTIONS = [
  { value: 'references', label: '引用', description: 'A 章节提到「见 B 章节」' },
  { value: 'depends_on', label: '依赖', description: 'A 章节的实现依赖 B 章节' },
  { value: 'mentions_entity', label: '相关', description: 'A 章节提到某个功能点或术语' },
]

/**
 * 编辑引用边弹窗（14 期 T215）——**只能改关系类型**。
 *
 * **为什么只有一个可编辑项**：用户诉求是「类型写错了要能改」。
 * 源章节 / 目标章节改了等于**换了一条边**（那是作废后重新新增的事），
 * 置信度是 AI 给的评估值，也不是人能拍板的。
 *
 * **为什么不做「禁用输入框」**：把端点显示成只读输入框，用户会以为
 * 「差一点就能改」——底部那行说明才是真正的引导。
 *
 * **类型与目标形态必须匹配**（后端 400 `INVALID_CHAPTER_LINK`）：
 * 章节型边不能改成 `mentions_entity`（那会落成脏边）。
 * 前端据此**直接不给选**——让用户少走一趟 400。
 */
export default function ChapterLinkEditModal({
  projectId,
  documentId,
  versionId,
  link,
  onClose,
  onUpdated,
}: Props) {
  const { message } = AntdApp.useApp()
  const [saving, setSaving] = useState(false)
  const [form] = Form.useForm<{ link_type: ChapterLink['link_type'] }>()

  // 目标形态决定可选的类型：章节型边只有两种，实体型边只有一种
  const isChapterTarget = link?.to_chapter_id !== null && link?.to_chapter_id !== undefined
  const allowedTypes = isChapterTarget
    ? LINK_TYPE_OPTIONS.filter((option) => option.value !== 'mentions_entity')
    : LINK_TYPE_OPTIONS.filter((option) => option.value === 'mentions_entity')

  useEffect(() => {
    if (!link) return
    form.setFieldsValue({ link_type: link.link_type })
  }, [link, form])

  async function submit() {
    if (!link) return
    try {
      const values = await form.validateFields()
      setSaving(true)
      const updated = await updateChapterLink(projectId, documentId, versionId, link.id, {
        link_type: values.link_type,
      })
      message.success('已更新关系类型')
      onUpdated(updated)
      onClose()
    } catch (error) {
      if (error && typeof error === 'object' && 'errorFields' in error) return
      message.error(errorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Modal
      title="编辑引用关系"
      open={link !== null}
      onCancel={onClose}
      onOk={() => void submit()}
      confirmLoading={saving}
      okText="保存"
      cancelText="取消"
      okButtonProps={{ 'data-testid': 'chapter-link-edit-confirm-btn' }}
      width={480}
      destroyOnHidden
    >
      <div data-testid="chapter-link-edit-modal">
        <Form form={form} layout="vertical">
          <Form.Item
            name="link_type"
            label="关系类型"
            rules={[{ required: true, message: '请选择关系类型' }]}
            extra={
              isChapterTarget
                ? '引用 —— A 提到「见 B」/ 依赖 —— A 的实现依赖 B'
                : '相关 —— A 提到某个功能点或术语'
            }
          >
            <Select
              placeholder="请选择引用关系类型"
              options={allowedTypes}
              optionRender={(option) => (
                <div style={{ lineHeight: 1.4 }}>
                  <div>{option.data.label}</div>
                  <div style={{ fontSize: 12, color: 'rgba(0,0,0,0.45)' }}>
                    {option.data.description}
                  </div>
                </div>
              )}
              data-testid="chapter-link-edit-type-select"
            />
          </Form.Item>
        </Form>
        <Typography.Text type="secondary" data-testid="chapter-link-edit-hint">
          只能修改关系类型。源章节、目标章节或置信度错了，请作废这条关系后重新新增。
        </Typography.Text>
      </div>
    </Modal>
  )
}
