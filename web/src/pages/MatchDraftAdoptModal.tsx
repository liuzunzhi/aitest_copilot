import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  App as AntdApp,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Tag,
  Typography,
} from 'antd'

import type { BaselineModule, NewDraft } from '../api'
import { errorMessage } from '../api/client'

/**
 * 一条草稿在采纳弹窗里的**最终值**（15.6 期 T268.3.2 · D15「人工调整」）。
 *
 * **覆盖语义**（后端 `adopt_draft` 的覆盖参数，plan §2.7.2）：
 * `name` / `description` 传空串 = **不覆盖**（沿用草稿行的值）。
 */
export interface AdoptFormValue {
  draftId: number
  name: string
  description: string
  /** 已有模块 id（与 `moduleName` 二选一）。 */
  moduleId?: number
  /** 模块名（同名复用 / 不存在则自动新建）。 */
  moduleName?: string
}

/** 行内已选的模块（**与弹窗默认值取同一个来源**）。 */
export interface ParentChoice {
  moduleId?: number
  moduleName?: string
}

interface Props {
  open: boolean
  /** 待采纳的草稿（**可能多条**——批量采纳时逐条列出）。 */
  drafts: NewDraft[]
  /** 基线里已有的模块（下拉候选项）。 */
  modules: BaselineModule[]
  /** 行内已选的模块（草稿 id → 选择）。 */
  parents: Record<number, ParentChoice>
  onCancel: () => void
  /** 点「确认采纳」——返回的每条值都对应一条草稿。 */
  onConfirm: (values: AdoptFormValue[]) => Promise<void> | void
}

/** 实体类型 → 中文（与面板表格同一套文案）。 */
const ENTITY_TYPE_LABEL: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
  process_scenario: '流程场景',
}

/**
 * 新模块名的**值前缀**（与面板行内下拉同款）。
 *
 * **为什么要前缀**：`Select` 的 value 只能是字符串——已有模块用 id、
 * 新模块用名字，两种语义混在一个值里会分不清「这是 id 还是名字」。
 */
const NEW_PREFIX = 'new:'

/**
 * 「所属模块」下拉选项（16 期 T280）。
 *
 * `label` 是**干净名 + 独立 `Tag`**（AC-462）；`name` 是**纯文本名**——
 * `label` 变成 ReactNode 后 antd 的 `optionFilterProp="label"` 搜索会失效，
 * 改按 `optionFilterProp="name"` 过滤（见两处 Select）。
 */
export interface ModuleOption {
  value: string
  name: string
  label: ReactNode
}

/**
 * 「所属模块」选项 label（16 期 T280 · AC-462）：**干净名** + 独立 `Tag`。
 *
 * - `新建`：该模块**基线里还没有**（采纳时自动新建）；
 * - `AI 推导`：这个值来自模型给的建议名（`module_name_source='ai_suggested'`）。
 *
 * 两者是**两个独立 `Tag`**（不拼进名字）；选项被选中后，
 * option label 就是「显示值」的一部分 → 选中态同样带这两个标记。
 */
export function ModuleOptionLabel({
  name,
  isNew = false,
  isAi = false,
  testId,
  aiTestId,
}: {
  name: string
  isNew?: boolean
  isAi?: boolean
  /** 装 Tags 的容器 testid（行内 `match-draft-parent-tag-{id}` / 弹窗 `match-draft-adopt-module-tag-{id}`）。 */
  testId?: string
  /** 「AI 推导」Tag 的 testid（弹窗保留既有 `match-draft-module-ai-suggested`）。 */
  aiTestId?: string
}) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
      <span>{name}</span>
      {isNew || isAi ? (
        <span
          data-testid={testId}
          style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}
        >
          {isNew ? (
            <Tag color="blue" style={{ marginInlineEnd: 0 }}>
              新建
            </Tag>
          ) : null}
          {isAi ? (
            <Tag
              color="purple"
              style={{ marginInlineEnd: 0 }}
              data-testid={aiTestId}
            >
              AI 推导
            </Tag>
          ) : null}
        </span>
      ) : null}
    </span>
  )
}

/** 「所属模块」的候选项：已有模块 + AI 推的 + 行内已选的。 */
function moduleOptions(
  draft: NewDraft,
  modules: BaselineModule[],
  current: ParentChoice,
): ModuleOption[] {
  const suggested = draft.parent_module_name?.trim()
  const isAiSuggested = draft.module_name_source === 'ai_suggested'
  const testId = `match-draft-adopt-module-tag-${draft.id}`
  const options: ModuleOption[] = modules.map((item) => ({
    value: String(item.id),
    name: item.name,
    label: (
      <ModuleOptionLabel
        name={item.name}
        isAi={isAiSuggested && !!suggested && item.name === suggested}
        testId={testId}
        aiTestId="match-draft-module-ai-suggested"
      />
    ),
  }))
  const names = [current.moduleName, suggested]
  for (const raw of names) {
    const name = raw?.trim()
    if (!name) continue
    if (modules.some((item) => item.name === name)) continue
    if (options.some((item) => item.value === `${NEW_PREFIX}${name}`)) continue
    options.unshift({
      value: `${NEW_PREFIX}${name}`,
      name,
      label: (
        <ModuleOptionLabel
          name={name}
          isNew
          isAi={isAiSuggested && name === suggested}
          testId={testId}
          aiTestId="match-draft-module-ai-suggested"
        />
      ),
    })
  }
  return options
}

/**
 * 草稿的**模块默认值**（优先级：行内已选 > 草稿行的 AI 推导名）。
 *
 * **为什么要 AI 推导名兜底**：模型推的模块名**可能就是对的**——
 * 让用户在弹窗里**看到它**（而不是面对一个空下拉框重新敲一遍）
 * 才谈得上「调整」。**这就是 D15 的核心**：
 * AI 推的是**默认值**，不是**不可改的答案**。
 */
function defaultModuleValue(
  draft: NewDraft,
  modules: BaselineModule[],
  parents: Record<number, ParentChoice>,
): string | undefined {
  const choice = parents[draft.id]
  if (choice?.moduleName) return `${NEW_PREFIX}${choice.moduleName}`
  if (choice?.moduleId) return String(choice.moduleId)
  const suggested = draft.parent_module_name?.trim()
  if (!suggested) return undefined
  const existing = modules.find((item) => item.name === suggested)
  return existing ? String(existing.id) : `${NEW_PREFIX}${suggested}`
}

/**
 * 采纳弹窗（15.6 期 T268.3.2 · D15「人工调整」· AC-458；**16 期 T280 改呈现**）。
 *
 * **为什么是弹窗而不是行内编辑**（spec §6.7）：
 * ① 采纳**是唯一必然发生的一步**——在行内改，用户可能改了却不采纳（白改）；
 * ② 「所属模块」的行内下拉**只改前端 state**（刷新就没、也不落库）——
 *    改成「弹窗内改 + 采纳时生效」才能真正落库；
 * ③ **不碰 `update_draft`**——`adopt_draft` 加覆盖参数即可（R24 / N11 / Z16）。
 *
 * **三个可改字段**：实体名 / 实体描述 / 所属模块。
 * **默认值 = 该草稿当前的值**（不是空白）——用户**没改**就点确认 → 采纳结果
 * 与「不覆盖」逐字相同（后端把空串当「不覆盖」）。
 *
 * **16 期 T280（AC-462）**：模块名以**干净名**呈现（不带 `（将新建）`）；
 * 「新建」「AI 推导」是**两个独立 `Tag`**（放在 option label 里——选中态同样带）；
 * 原先标在字段名旁的「AI 推导：xxx」灰字**升级为独立 `Tag`**
 * （`match-draft-module-ai-suggested` 挂在 AI 推导 Tag 上，模块名本身在 Select 里）。
 */
export default function MatchDraftAdoptModal({
  open,
  drafts,
  modules,
  parents,
  onCancel,
  onConfirm,
}: Props) {
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm()
  const [submitting, setSubmitting] = useState(false)

  /**
   * 打开时把**默认值**灌进表单。
   *
   * **为什么用 `setFieldsValue` 而不是 `initialValues`**：`initialValues`
   * 只在首次挂载时生效——弹窗第二次打开时不会刷新（**改过一次的草稿
   * 再打开会带着上次的值**）。
   */
  useEffect(() => {
    if (!open) return
    const values: Record<string, unknown> = {}
    drafts.forEach((draft, index) => {
      values[`name_${index}`] = draft.name
      values[`desc_${index}`] = draft.description ?? ''
      values[`module_${index}`] = defaultModuleValue(draft, modules, parents)
    })
    form.setFieldsValue(values)
  }, [open, drafts, modules, parents, form])

  async function submit() {
    if (!drafts.length) return
    let values: Record<string, unknown>
    try {
      values = await form.validateFields()
    } catch {
      // **校验失败**：antd 已在字段下方标红，不重复弹提示。
      return
    }
    const payload: AdoptFormValue[] = drafts.map((draft, index) => {
      const raw = String(values[`module_${index}`] ?? '')
      const name = String(values[`name_${index}`] ?? '').trim()
      const description = String(values[`desc_${index}`] ?? '').trim()
      return {
        draftId: draft.id,
        // **空串 = 不覆盖**（与后端语义一致）——不能传「空」出去。
        name,
        description,
        ...(raw.startsWith(NEW_PREFIX)
          ? { moduleName: raw.slice(NEW_PREFIX.length) }
          : raw
            ? { moduleId: Number(raw) }
            : {}),
      }
    })
    setSubmitting(true)
    try {
      await onConfirm(payload)
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      title={`采纳并写入基线（${drafts.length} 条）`}
      open={open}
      onCancel={onCancel}
      onOk={() => void submit()}
      confirmLoading={submitting}
      okText="确认采纳"
      cancelText="取消"
      okButtonProps={{ 'data-testid': 'match-draft-adopt-confirm' }}
      width={640}
    >
      <div data-testid="match-draft-adopt-modal">
        <Form form={form} layout="vertical">
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            {drafts.map((draft, index) => (
              <div
                key={draft.id}
                style={{
                  border: '1px solid rgba(0,0,0,0.08)',
                  borderRadius: 6,
                  padding: 12,
                }}
              >
                <Space direction="vertical" size={8} style={{ width: '100%' }}>
                  <Space size={6}>
                    <Typography.Text strong>{draft.name}</Typography.Text>
                    <Tag>
                      {ENTITY_TYPE_LABEL[draft.entity_type] ?? draft.entity_type}
                    </Tag>
                  </Space>

                  <Form.Item
                    label="实体名"
                    name={`name_${index}`}
                    style={{ marginBottom: 0 }}
                    rules={[{ required: true, message: '实体名不能为空' }]}
                  >
                    <Input
                      placeholder="实体名"
                      data-testid={`match-draft-adopt-name-${draft.id}`}
                    />
                  </Form.Item>

                  <Form.Item
                    label="实体描述"
                    name={`desc_${index}`}
                    style={{ marginBottom: 0 }}
                  >
                    <Input.TextArea
                      autoSize={{ minRows: 1, maxRows: 3 }}
                      placeholder="实体描述"
                      data-testid={`match-draft-adopt-desc-${draft.id}`}
                    />
                  </Form.Item>

                  {/*
                   * **「所属模块」只有功能草稿需要**——
                   * 功能点的父级是**功能**、流程场景**没有父级**
                   * （与面板行内下拉的 `disabled` 口径一致）。
                   */}
                  {draft.entity_type === 'function' ? (
                    <Form.Item
                      label="所属模块"
                      name={`module_${index}`}
                      style={{ marginBottom: 0 }}
                      rules={[
                        { required: true, message: '功能草稿必须选择所属模块' },
                      ]}
                    >
                      <Select
                        placeholder="选择或输入模块名"
                        showSearch
                        // **按纯文本名过滤**（16 期 T280）：`label` 已是 ReactNode，
                        // `optionFilterProp="label"` 会退化成 "[object Object]" → 搜不到中文。
                        optionFilterProp="name"
                        options={moduleOptions(
                          draft,
                          modules,
                          parents[draft.id] ?? {},
                        )}
                        onSearch={(text) => {
                          const typed = text.trim()
                          if (!typed) return
                          form.setFieldValue(
                            [`module_${index}`],
                            `${NEW_PREFIX}${typed}`,
                          )
                        }}
                        data-testid={`match-draft-adopt-module-${draft.id}`}
                      />
                    </Form.Item>
                  ) : null}
                </Space>
              </div>
            ))}
          </Space>
        </Form>

        <Typography.Text
          type="secondary"
          style={{ display: 'block', marginTop: 12 }}
          data-testid="match-draft-adopt-hint"
        >
          未修改的字段沿用草稿里的值；清空「实体描述」等同于「不修改」。
        </Typography.Text>
      </div>
    </Modal>
  )
}
