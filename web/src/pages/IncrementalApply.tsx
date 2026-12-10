import { useCallback, useEffect, useState } from 'react'
import { App as AntdApp, Alert, Button, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'

import {
  fetchIncrementalImpact,
  listAppliedLabels,
  runIncrementalApply,
} from '../api'
import type { AppliedLabel, ApplyResult, ClearReason, IncrementalAnalysis } from '../api'
import { errorMessage } from '../api/client'
import { CLEAR_REASON_META } from './baselineMeta'
import { TARGET_LABELS, labelTag } from './incrementalMeta'

interface Props {
  projectId: number
  analysis: IncrementalAnalysis
  /** 触发产出限项目管理员（后端 403 NOT_PROJECT_ADMIN）。 */
  canWrite: boolean
  /** 产出后刷新父级持有的分析详情。 */
  onChanged: () => void
}

const APPLY_STATUS_META: Record<string, { label: string; color: string }> = {
  running: { label: '执行中', color: 'processing' },
  succeeded: { label: '成功', color: 'success' },
  failed: { label: '失败', color: 'error' },
}

function applyStatusTag(status: ApplyResult['apply_status']) {
  if (!status) return <Tag color="default">未应用</Tag>
  const meta = APPLY_STATUS_META[status] ?? { label: status, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/** 产出区块：状态 + 触发 + 产出标签表 + 「结论已全部撤销」提示。 */
export default function IncrementalApply({ projectId, analysis, canWrite, onChanged }: Props) {
  const { message, modal } = AntdApp.useApp()
  const [result, setResult] = useState<ApplyResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [applying, setApplying] = useState(false)
  const [failure, setFailure] = useState<string | null>(null)

  const reload = useCallback(async () => {
    setLoading(true)
    try {
      setResult(await listAppliedLabels(projectId, analysis.id))
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [projectId, analysis.id, message])

  useEffect(() => {
    void reload()
  }, [reload])

  const stats = result?.apply_stats
  const canTrigger = canWrite && analysis.second_pass_status === 'succeeded'

  /**
   * **预计**会被自动打标的受影响实体数（14 期 T226 / 偏差 #70 / AC-367）。
   *
   * **为什么是「预计」而不是准确值**：`apply_stats.diffusion_count`
   * 是**产出跑完后**才有的统计，而确认弹窗在**产出之前**弹出。
   * 要拿到准确的 N 只能新加一个后端端点（超出本期范围）。
   *
   * **数据源 = `GET /impact` 的渠道 C 实体数**（`source='diffusion'`）——
   * 那正是产出阶段会自动打标的**同一批**实体。
   *
   * **两者可能不等**：目标在产出前被归档 → 实际少写。
   * 所以文案说的是「**预计**」，不是「将写入 N 条」（后者会被当成承诺）。
   *
   * **null = 还没算出来**（请求失败 / 尚未加载 / 没权限）：
   * 此时**不显示数字**，只说「数量待统计」——
   * 宁可少说，也不能说错（说「不会自动写入」是**事实错误**：
   * 开关状态只有产出后才知道）。
   */
  const [estimatedDiffusion, setEstimatedDiffusion] = useState<number | null>(null)

  /**
   * **只对能产出的人拉预估数**。
   *
   * 访客调 `GET /impact` 会拿到 403（spec §3.6）——
   * 无意义的失败请求 + 控制台报错，不如不发。
   */
  useEffect(() => {
    if (!canWrite) return
    let cancelled = false
    void (async () => {
      try {
        const scan = await fetchIncrementalImpact(projectId, analysis.id)
        if (cancelled) return
        const count = scan.entities.filter(
          (entity) => entity.source === 'diffusion',
        ).length
        setEstimatedDiffusion(count)
      } catch {
        // 算不出预估数**不该阻断产出**——数字只是提示，不是前置校验。
        if (!cancelled) setEstimatedDiffusion(null)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, analysis.id, canWrite])

  /**
   * 二次确认（13.5 期 T211 / AC-333 / plan §2.8；14 期 T226 改文案）。
   *
   * **恒显、只提醒、不阻断**：本期没有任何载体记录「本轮是否已评审过」，
   * 所以文案写成「无论评审与否都成立」的形态，不做状态判断。
   *
   * **14 期 T226 修正（偏差 #70）**：旧文案写的是「**不包含**图谱扩散出的
   * 受影响实体」——**这句话在 T221-3 之后是错的**：渠道 C 的 `affected`
   * 现在会被**自动写入**。留着会让用户以为产出不含受影响标签，
   * 从而做出错误决策（比如先去手工评审一遍）。
   */
  function confirmThenTrigger() {
    modal.confirm({
      title: '确认应用产出？',
      content: (
        <div data-testid="impact-apply-confirm">
          <Space direction="vertical" size={4}>
            <span>
              本次产出将写入第二遍的变更裁决，并把
              <Typography.Text strong>
                {estimatedDiffusion === null
                  ? '图谱扩散自动打标出的受影响标签'
                  : `预计 ${estimatedDiffusion} 条图谱扩散自动打标出的受影响标签`}
              </Typography.Text>
              一并写入。
            </span>
            <span>
              产出后仍可在【基线管理】中调整；撤销只清除标签、保留记录。
            </span>
          </Space>
        </div>
      ),
      okText: '继续产出',
      cancelText: '取消',
      // 返回 Promise：请求期间弹窗保持 loading，不会重复点
      onOk: () => trigger(),
    })
  }

  async function trigger() {
    setApplying(true)
    setFailure(null)
    try {
      const fresh = await runIncrementalApply(projectId, analysis.id)
      setResult(fresh)
      message.success(`产出完成：写入 ${fresh.apply_stats?.label_count ?? 0} 条标签`)
      onChanged()
    } catch (error) {
      setFailure(errorMessage(error))
      message.error(errorMessage(error))
      // 后端失败时已把 apply_status 置 failed，刷新让状态可见
      await reload()
      onChanged()
    } finally {
      setApplying(false)
    }
  }

  const columns: ColumnsType<AppliedLabel> = [
    {
      title: '目标',
      key: 'target',
      render: (_: unknown, row) => (
        <span>
          {row.target_name ?? '—'}
          <Typography.Text type="secondary">
            {' '}
            {TARGET_LABELS[row.target_type] ?? row.target_type} #{row.target_id}
          </Typography.Text>
        </span>
      ),
    },
    {
      title: '标签',
      dataIndex: 'label_type',
      width: 90,
      render: (value: string) => labelTag(value),
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 170,
      render: (value: string, row) =>
        value === 'active' ? (
          <Tag color="success">生效</Tag>
        ) : (
          <Tag>
            已清除 · {CLEAR_REASON_META[(row.clear_reason ?? 'other') as ClearReason] ?? row.clear_reason}
          </Tag>
        ),
    },
    {
      title: '清除记录',
      key: 'cleared',
      width: 220,
      render: (_: unknown, row) =>
        row.cleared_at ? (
          <Typography.Text type="secondary">
            {row.cleared_by === null ? '—' : `用户 #${row.cleared_by}`} ·{' '}
            {new Date(row.cleared_at).toLocaleString()}
          </Typography.Text>
        ) : (
          '—'
        ),
    },
    {
      title: '快照',
      dataIndex: 'revision_id',
      width: 90,
      render: (value: number) => `#${value}`,
    },
  ]

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <div>
        <Space size={12} wrap>
          <Typography.Text strong>应用产出</Typography.Text>
          {applyStatusTag(result?.apply_status ?? null)}
          {canTrigger ? (
            <Button
              type="primary"
              size="small"
              loading={applying}
              data-testid="incremental-apply-btn"
              onClick={confirmThenTrigger}
            >
              {result?.apply_status ? '重跑产出' : '应用产出'}
            </Button>
          ) : null}
        </Space>
        <Typography.Paragraph type="secondary" style={{ marginTop: 8, marginBottom: 0 }}>
          把第二遍的变更 / 受影响结论落成基线标签，并准备一份待审核快照；审核通过仍走基线管理流程。
        </Typography.Paragraph>
        {!canWrite ? (
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            只有项目管理员可以应用产出，你可以查看产出标签。
          </Typography.Paragraph>
        ) : null}
        {canWrite && analysis.second_pass_status !== 'succeeded' ? (
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
            第二遍成功后才能应用产出。
          </Typography.Paragraph>
        ) : null}
      </div>

      {failure ? (
        <Alert
          type="error"
          showIcon
          data-testid="incremental-apply-failure-alert"
          message="产出失败"
          description={failure}
        />
      ) : null}

      {result?.revoked ? (
        <Alert
          type="warning"
          showIcon
          data-testid="incremental-apply-revoked"
          message="结论已全部撤销"
          description="本次产出的标签已全部被人工清除，记录保留可追溯。"
        />
      ) : null}

      {stats ? (
        <Typography.Text type="secondary" data-testid="incremental-apply-stats">
          产出 {stats.label_count} 条（变更 {stats.changed_count} / 受影响{' '}
          {stats.affected_count}）· 跳过目标缺失 {stats.skipped_missing_count} · 新增跳过{' '}
          {stats.skipped_new_count} · 未变更 {stats.unchanged_count} · 冲突落标{' '}
          {stats.conflict_label_count} · 快照 #{stats.revision_id}（{stats.revision_status}）
          {/*
            14 期 T221-3 / D7：图谱扩散自动打标数与**开关状态**分开展示。

            **开关状态单独显示**：开关开着但这次 0 命中时，
            只显示「自动打标 0 条」会让用户误以为「功能没生效」。
          */}
          {stats.auto_affected
            ? ` · 图谱扩散自动打标 ${stats.diffusion_count} 条`
            : ' · 本次未启用图谱扩散自动打标'}
        </Typography.Text>
      ) : null}

      <Table<AppliedLabel>
        size="small"
        rowKey="id"
        columns={columns}
        dataSource={result?.labels ?? []}
        pagination={false}
        loading={loading}
        locale={{ emptyText: '还没有产出标签' }}
        data-testid="incremental-applied-label-table"
      />
    </Space>
  )
}
