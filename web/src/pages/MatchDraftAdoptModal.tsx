import { useEffect, useMemo, useState } from 'react'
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

/** 「所属模块」的候选项：已有模块 + AI 推的 + 行内已选的。 */
function moduleOptions(
  draft: NewDraft,
  modules: BaselineModule[],
  current: ParentChoice,
): { value: string; label: string }[] {
  const options: { value: string; label: string }[] = modules.map((item) => ({
    value: String(item.id),
    label: item.name,
  }))
  const names = [current.moduleName, draft.parent_module_name]
  for (const raw of names) {
    const name = raw?.trim()
    if (!name) continue
    if (modules.some((item) => item.name === name)) continue
    if (options.some((item) => item.label.startsWith(name))) continue
    options.unshift({ value: `${NEW_PREFIX}${name}`, label: `${name}（将新建）` })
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
 * 采纳弹窗（15.6 期 T268.3.2 · D15「人工调整」· AC-458）。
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
 * **「AI 推导」灰字**：标在**模块名**旁——告诉用户「**这是模型推的，你可以改**」。
 * **描述**那边也有一个「AI 推导」标识，但那是 15.5 期 T257 · AC-428 的
 * **另一个东西**（描述的来源标记）——**两者不是一回事，不能复用**。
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
   * 表单当前值（**只为了判断「模块名还是不是 AI 推的那个」**）。
   *
   * **为什么用 `Form.useWatch` 盯整个表单**：字段名是**动态拼出来的**
   * （`module_0` / `module_1` …），盯具名路径盯不住 → 只能盯整个表单。
   *
   * **为什么不用 `useState` + `onValuesChange` 攒一份**：那样就得在
   * `useEffect` 里 `setState` 灌初值 → 触发 `react(set-state-in-effect)`
   * 警告（本期红线：**lint 零新增 warning**）。
   */
  const formValues = Form.useWatch((values) => values, form) as
    | Record<string, unknown>
    | undefined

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

  const draftRows = useMemo(
    () =>
      drafts.map((draft, index) => {
        const suggested = draft.parent_module_name?.trim()
        const current = formValues?.[`module_${index}`]
        const defaultValue = defaultModuleValue(draft, modules, parents)
        // **「AI 推导」灰字只在「当前值还是 AI 推的那个」时显示**——
        // 用户改了之后它就该消失（否则标着一个已经不是 AI 值的字段）。
        //
        // **`current === undefined` 也算「还是 AI 推的」**：那是
        // 「首帧还没灌默认值」的时刻（灌完才是真值）——**不能闪一下**。
        const stillAiValue =
          draft.module_name_source === 'ai_suggested' &&
          !!suggested &&
          (current === undefined || current === defaultValue)
        return { draft, index, suggested, stillAiValue }
      }),
    [drafts, formValues, modules, parents],
  )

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
            {draftRows.map(({ draft, index, suggested, stillAiValue }) => (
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
                      label={
                        <Space size={6}>
                          <span>所属模块</span>
                          {/*
                           * **「AI 推导」灰字**（**模块名的**，不是描述的那个）：
                           * 告诉用户「**这是模型推的，你可以改**」。
                           */}
                          {stillAiValue ? (
                            <Typography.Text
                              type="secondary"
                              style={{ fontSize: 12 }}
                              data-testid="match-draft-module-ai-suggested"
                            >
                              AI 推导{suggested ? `：${suggested}` : ''}
                            </Typography.Text>
                          ) : null}
                        </Space>
                      }
                      name={`module_${index}`}
                      style={{ marginBottom: 0 }}
                      rules={[
                        { required: true, message: '功能草稿必须选择所属模块' },
                      ]}
                    >
                      <Select
                        placeholder="选择或输入模块名"
                        showSearch
                        optionFilterProp="label"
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
