import { useCallback, useEffect, useState } from 'react'
import {
  App as AntdApp,
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Typography,
} from 'antd'

import {
  createLlmProvider,
  listLlmProviders,
  testLlmProvider,
  updateLlmProvider,
} from '../../api'
import type { LlmProvider, LlmProviderPayload } from '../../api'
import { errorMessage } from '../../api/client'
import { buildProviderColumns } from './llmProviderColumns'

interface FormValues {
  name: string
  base_url: string
  api_key?: string
  model: string
  timeout_seconds: number
  status: 'active' | 'disabled'
  is_default: boolean
  // 12.11 期：关闭推理模型的思维链（默认关）与输出 token 上界（null = 不限制）
  disable_thinking: boolean
  max_tokens: number | null
}

const DEFAULT_VALUES: FormValues = {
  name: '',
  base_url: '',
  api_key: '',
  model: '',
  timeout_seconds: 60,
  status: 'active',
  is_default: false,
  // **与后端默认值保持一致（都是关）**：不一致会出现「前端没勾、实际存了 1」
  disable_thinking: false,
  max_tokens: null,
}

export default function LlmProviderPanel() {
  const { message } = AntdApp.useApp()
  const [form] = Form.useForm<FormValues>()

  const [rows, setRows] = useState<LlmProvider[]>([])
  const [loading, setLoading] = useState(false)
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<LlmProvider | null>(null)
  const [saving, setSaving] = useState(false)
  const [testingId, setTestingId] = useState<number | null>(null)
  const [defaultingId, setDefaultingId] = useState<number | null>(null)

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      setRows(await listLlmProviders())
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [message])

  useEffect(() => {
    void reload()
  }, [reload])

  function openCreate() {
    setEditing(null)
    form.setFieldsValue(DEFAULT_VALUES)
    setOpen(true)
  }

  function openEdit(row: LlmProvider) {
    setEditing(row)
    form.setFieldsValue({
      name: row.name,
      base_url: row.base_url,
      // Key 不回显：留空表示不修改
      api_key: '',
      model: row.model,
      timeout_seconds: row.timeout_seconds,
      status: row.status,
      is_default: row.is_default,
      disable_thinking: row.disable_thinking,
      max_tokens: row.max_tokens,
    })
    setOpen(true)
  }

  async function submit() {
    let values: FormValues
    try {
      values = await form.validateFields()
    } catch {
      return
    }
    if (!editing && !values.api_key?.trim()) {
      message.error('API Key 不能为空')
      return
    }

    const payload: LlmProviderPayload = {
      name: values.name,
      base_url: values.base_url,
      model: values.model,
      timeout_seconds: values.timeout_seconds,
      status: values.status,
      is_default: values.is_default,
      disable_thinking: values.disable_thinking,
      // **清空输入框 → 显式传 null**（= 回到不限制）。
      // 传 undefined 会被 JSON.stringify 丢掉，后端当成「没传」而不做修改——
      // 那样用户就永远清不掉上界。
      max_tokens: values.max_tokens ?? null,
    }
    if (values.api_key?.trim()) {
      payload.api_key = values.api_key
    }

    setSaving(true)
    try {
      if (editing) {
        await updateLlmProvider(editing.id, payload)
        message.success('配置已更新')
      } else {
        await createLlmProvider(payload)
        message.success('配置已创建')
      }
      setOpen(false)
      await reload()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setSaving(false)
    }
  }

  async function runTest(row: LlmProvider) {
    setTestingId(row.id)
    try {
      // 失败也是 200 + ok=false，这里按结果展示而不是当异常
      const result = await testLlmProvider(row.id)
      if (result.ok) {
        message.success(`连通正常（${result.latency_ms}ms）`)
      } else {
        message.warning(`连通失败：${result.message}`)
      }
      await reload()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setTestingId(null)
    }
  }

  async function makeDefault(row: LlmProvider) {
    setDefaultingId(row.id)
    try {
      await updateLlmProvider(row.id, { is_default: true })
      message.success(`已把「${row.name}」设为默认配置`)
      await reload()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setDefaultingId(null)
    }
  }

  // 列定义在 `llmProviderColumns.tsx`——纯渲染逻辑，抽出去压住 400 行阈值；
  // 状态（testingId / defaultingId）与事件仍在主文件编排，通过 handlers 传入。
  const columns = buildProviderColumns({
    testingId,
    defaultingId,
    onEdit: openEdit,
    onTest: runTest,
    onMakeDefault: makeDefault,
  })

  return (
    <div>
      <Space style={{ marginBottom: 16, width: '100%', justifyContent: 'space-between' }}>
        <Typography.Text type="secondary">
          没有默认配置时，增量分析会退化成内置 Mock（零真实网络请求）。
        </Typography.Text>
        <Button
          type="primary"
          data-testid="llm-provider-create-btn"
          onClick={openCreate}
        >
          新建配置
        </Button>
      </Space>

      <Table<LlmProvider>
        rowKey="id"
        columns={columns}
        dataSource={rows}
        loading={loading}
        pagination={false}
        locale={{ emptyText: '还没有大模型配置' }}
        data-testid="llm-provider-table"
      />

      <Modal
        title={editing ? '编辑大模型配置' : '新建大模型配置'}
        open={open}
        onCancel={() => setOpen(false)}
        // 表单常驻挂载，openEdit / openCreate 的 setFieldsValue 才能生效
        forceRender
        footer={[
          <Button key="cancel" onClick={() => setOpen(false)}>
            取消
          </Button>,
          <Button
            key="ok"
            type="primary"
            loading={saving}
            data-testid="llm-provider-submit"
            onClick={submit}
          >
            保存
          </Button>,
        ]}
      >
        <Form form={form} layout="vertical" initialValues={DEFAULT_VALUES}>
          <Form.Item
            name="name"
            label="配置名"
            rules={[{ required: true, message: '请填写配置名' }]}
          >
            <Input placeholder="如：DeepSeek 生产" data-testid="llm-provider-form-name" />
          </Form.Item>
          <Form.Item
            name="base_url"
            label="Base URL"
            rules={[{ required: true, message: '请填写 Base URL' }]}
          >
            <Input
              placeholder="https://api.deepseek.com/v1"
              data-testid="llm-provider-form-base-url"
            />
          </Form.Item>
          <Form.Item
            name="api_key"
            label="API Key"
            extra={editing ? `当前：${editing.api_key_masked}，留空表示不修改` : '只以密文落库，页面上只显示掩码'}
          >
            <Input.Password
              placeholder={editing ? '留空表示不修改' : 'sk-...'}
              autoComplete="new-password"
              data-testid="llm-provider-form-api-key"
            />
          </Form.Item>
          <Form.Item
            name="model"
            label="模型名"
            rules={[{ required: true, message: '请填写模型名' }]}
          >
            <Input placeholder="deepseek-chat" data-testid="llm-provider-form-model" />
          </Form.Item>
          <Form.Item
            name="timeout_seconds"
            label="超时（秒）"
            rules={[{ required: true, message: '请填写超时' }]}
          >
            <InputNumber
              min={1}
              max={300}
              style={{ width: '100%' }}
              data-testid="llm-provider-form-timeout"
            />
          </Form.Item>
          <Form.Item
            name="disable_thinking"
            label="关闭思维链"
            valuePropName="checked"
            extra="推理模型（MiniMax-M3 / DeepSeek-R1 等）做结构化抽取时建议开启，否则思维链会撑爆超时。普通模型无需开启。"
          >
            <Switch data-testid="llm-provider-form-thinking" />
          </Form.Item>
          <Form.Item
            name="max_tokens"
            label="输出 token 上界"
            extra="留空表示不限制。设置后能防止单次输出失控烧光超时预算。"
          >
            <InputNumber
              min={1}
              precision={0}
              style={{ width: '100%' }}
              placeholder="留空 = 不限制"
              data-testid="llm-provider-form-max-tokens"
            />
          </Form.Item>
          <Form.Item name="status" label="状态">
            <Select
              options={[
                { value: 'active', label: '启用' },
                { value: 'disabled', label: '停用' },
              ]}
              data-testid="llm-provider-form-status"
            />
          </Form.Item>
          <Form.Item
            name="is_default"
            label="设为默认"
            valuePropName="checked"
            extra="设为默认会自动取消其它配置的默认标记"
          >
            <Switch data-testid="llm-provider-form-default" />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
