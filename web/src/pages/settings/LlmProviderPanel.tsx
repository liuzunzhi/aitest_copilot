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
  // 12.11 期：开关的正向语义（**与后端字段相反**）。
  // 后端存的是 `disable_thinking`（true = 关闭思维链），
  // 但 UI 上说「关闭思维链 = 开启开关」要转两次弯，极易误操作。
  // 所以表单用正向的 `thinking_enabled`：开 = 开启思维链，关 = 关闭思维链，
  // 提交时取反写回 `disable_thinking`（见 submit / openEdit）。
  thinking_enabled: boolean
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
  // 默认**关闭思维链**（极速）：正向开关为 false，
  // 提交时取反 → `disable_thinking=true`，新建配置落库为 1。
  // 与后端 `ProviderCreate.disable_thinking=True` 的默认值一致，
  // 不存在「前端显示已关闭、直连 API 却落 0」的漂移。
  thinking_enabled: false,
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
      // 后端 `disable_thinking` → UI 正向开关**取反**
      thinking_enabled: !row.disable_thinking,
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
      // UI 正向开关 → 后端 `disable_thinking` **取反**
      disable_thinking: !values.thinking_enabled,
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
            name="thinking_enabled"
            label="思维链 (Thinking)"
            valuePropName="checked"
            extra="打开 = 开启思维链（较慢）；关闭 = 关闭思维链（极速）。如果是推理模型（如 MiniMax-M3、DeepSeek-R1），在做格式抽取时建议关闭以提升速度；普通模型保持关闭即可。"
          >
            <Switch
              checkedChildren="开启"
              unCheckedChildren="关闭"
              data-testid="llm-provider-form-thinking"
            />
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
