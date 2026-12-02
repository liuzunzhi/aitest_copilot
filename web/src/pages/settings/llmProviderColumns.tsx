import { Button, Space, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'

import type { LlmProvider } from '../../api'

/** 状态码 → 中文。表格列用它，避免字面量散落。 */
export const STATUS_LABELS: Record<string, string> = {
  active: '启用',
  disabled: '已停用',
}

export interface ProviderColumnHandlers {
  /** 正在测试连通性的行 id（用于按钮 loading）。 */
  testingId: number | null
  /** 正在设为默认的行 id（用于按钮 loading）。 */
  defaultingId: number | null
  onEdit: (row: LlmProvider) => void
  onTest: (row: LlmProvider) => void
  onMakeDefault: (row: LlmProvider) => void
}

/**
 * 大模型配置表格的列定义。
 *
 * **为什么单独一个文件**：`LlmProviderPanel.tsx` 已接近 400 行的组件阈值
 * （`specs/验证约定.md` §4.4），而列定义是**纯渲染**逻辑——
 * 抽出来既压住行数，也不把状态编排搬走（handlers 由主文件传入）。
 *
 * 所有 `data-testid` 与拆分前**逐字一致**：e2e 依赖它们，改名等于打断前台用例。
 */
export function buildProviderColumns(
  handlers: ProviderColumnHandlers,
): ColumnsType<LlmProvider> {
  const { testingId, defaultingId, onEdit, onTest, onMakeDefault } = handlers

  return [
    {
      title: '名称',
      dataIndex: 'name',
      render: (name: string, row) => (
        <Space size={4}>
          <Typography.Text data-testid={`llm-provider-name-${row.id}`}>{name}</Typography.Text>
          {row.is_default ? <Tag color="gold">默认</Tag> : null}
        </Space>
      ),
    },
    {
      title: '接口地址 / 模型',
      key: 'endpoint',
      render: (_: unknown, row) => (
        <span>
          {row.base_url}
          <br />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {row.model}
          </Typography.Text>
        </span>
      ),
    },
    {
      title: 'API Key',
      dataIndex: 'api_key_masked',
      width: 150,
      render: (masked: string, row) => (
        <Typography.Text code data-testid={`llm-provider-masked-${row.id}`}>
          {masked}
        </Typography.Text>
      ),
    },
    {
      title: '超时',
      dataIndex: 'timeout_seconds',
      width: 90,
      render: (value: number) => `${value} 秒`,
    },
    {
      // 12.11 期：推理模型的思维链开关。
      // 列标题写「思维链」而不是「关闭思维链」，值用「已关闭 / 未关闭」——
      // 避免出现「关闭思维链：是」这种双重否定的读法。
      title: '思维链',
      dataIndex: 'disable_thinking',
      width: 100,
      render: (disabled: boolean, row) => (
        <span data-testid={`llm-provider-thinking-${row.id}`}>
          {/* 已关闭 = 结构化抽取的常规态，用灰色；未关闭（思维链开着、较慢）才用蓝色提示 */}
          {disabled ? <Tag>已关闭</Tag> : <Tag color="blue">未关闭</Tag>}
        </span>
      ),
    },
    {
      // 12.11 期：输出 token 上界。`null` 是「不限制」这个真语义，不能显示成 0。
      title: '输出上界',
      dataIndex: 'max_tokens',
      width: 110,
      render: (value: number | null, row) => (
        <span data-testid={`llm-provider-max-tokens-${row.id}`}>
          {value == null ? (
            <Typography.Text type="secondary">不限制</Typography.Text>
          ) : (
            `${value} tokens`
          )}
        </span>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (status: string) => (
        <Tag color={status === 'active' ? 'success' : 'default'}>
          {STATUS_LABELS[status] ?? status}
        </Tag>
      ),
    },
    {
      title: '最近测试',
      key: 'last_test',
      width: 170,
      render: (_: unknown, row) => {
        if (!row.last_test_status) {
          return <Typography.Text type="secondary">未测试</Typography.Text>
        }
        const failed = row.last_test_status === 'failed'
        return (
          <span data-testid={`llm-provider-last-test-${row.id}`}>
            <Tag color={failed ? 'error' : 'success'}>{failed ? '失败' : '正常'}</Tag>
            <Typography.Text type={failed ? 'danger' : 'secondary'} style={{ fontSize: 12 }}>
              {failed ? row.last_test_error ?? '—' : '—'}
            </Typography.Text>
          </span>
        )
      },
    },
    {
      title: '操作',
      key: 'actions',
      width: 260,
      render: (_: unknown, row) => (
        <Space size={4}>
          <Button
            size="small"
            data-testid={`llm-provider-edit-${row.id}`}
            onClick={() => onEdit(row)}
          >
            编辑
          </Button>
          <Button
            size="small"
            loading={testingId === row.id}
            data-testid={`llm-provider-test-${row.id}`}
            onClick={() => onTest(row)}
          >
            测试连通性
          </Button>
          {row.is_default ? null : (
            <Button
              size="small"
              type="link"
              loading={defaultingId === row.id}
              data-testid={`llm-provider-default-${row.id}`}
              onClick={() => onMakeDefault(row)}
            >
              设为默认
            </Button>
          )}
        </Space>
      ),
    },
  ]
}
