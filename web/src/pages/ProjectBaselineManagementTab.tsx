import {
  App as AntdApp,
  Button,
  Card,
  Popconfirm,
  Space,
  Tabs,
  Typography,
} from 'antd'
import { useEffect, useState } from 'react'

import { listIncrementalAnalyses, settleIncrementalRound } from '../api'
import type { IncrementalAnalysis } from '../api'
import { errorMessage } from '../api/client'
import ProjectBaselineSnapshots from './ProjectBaselineSnapshots'
import ProjectBaselineTree from './ProjectBaselineTree'
import ProjectProcessBaselineTab from './ProjectProcessBaselineTab'

interface Props {
  projectId: number
  /** 写入口限项目管理员（后端 403 NOT_PROJECT_ADMIN）。 */
  canManage: boolean
}

/**
 * 增量变更结清（13 期 T203 · spec §6.5）。
 *
 * **入口放在基线管理**：结清是**基线维护动作**（归档本轮结论 + 清除本轮
 * 评审回写的标签），不是分析动作——用户明确要求入口在基线管理界面。
 *
 * **「本轮」= 最近一次跑出结果的分析**（`succeeded` / `partial`）：
 * 结清针对的是一条具体分析记录，但基线管理页没有「当前分析」上下文，
 * 所以取最近一条有结果的。卡片上把分析编号与文档版本写出来，避免用户
 * 不知道自己在结清哪一轮。
 *
 * **`canManage` 不满足时整个组件不挂载**：连分析列表都不拉，
 * 非管理员不会看到任何结清痕迹（前后端双重把关）。
 */
function IncrementalSettleCard({ projectId }: { projectId: number }) {
  const { message } = AntdApp.useApp()
  const [analysis, setAnalysis] = useState<IncrementalAnalysis | null>(null)
  const [loading, setLoading] = useState(true)
  const [settling, setSettling] = useState(false)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const page = await listIncrementalAnalyses(projectId, { page_size: 20 })
        if (!cancelled) {
          setAnalysis(
            page.items.find(
              (item) => item.status === 'succeeded' || item.status === 'partial',
            ) ?? null,
          )
        }
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, message])

  async function settle() {
    if (!analysis) return
    setSettling(true)
    try {
      const result = await settleIncrementalRound(projectId, analysis.id)
      message.success(
        `已结清：归档 ${result.archived_conclusions} 条结论，` +
          `清除 ${result.cleared_labels} 条标签`,
      )
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setSettling(false)
    }
  }

  // 没有跑出结果的分析就没什么可结清的——不占位，也不弹假按钮
  if (loading || !analysis) return null

  return (
    <Card
      size="small"
      title="增量变更结清"
      data-testid="incremental-settle-card"
    >
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        <Typography.Text type="secondary">
          结清会归档本轮增量结论，并逻辑清除本轮评审回写的基线标签；
          人工打的历史标签与草稿不受影响。
        </Typography.Text>
        <Space wrap>
          <Typography.Text data-testid="incremental-settle-target">
            本轮：分析 #{analysis.id} · {analysis.document_name ?? '—'} · V
            {analysis.document_version_no ?? '—'}
          </Typography.Text>
          <Popconfirm
            title="结清本轮变更"
            description="将归档本轮增量结论并清除本轮回写的基线标签，确认？"
            okText="结清"
            cancelText="取消"
            okButtonProps={{ danger: true }}
            onConfirm={() => void settle()}
          >
            <Button danger loading={settling} data-testid="baseline-settle-btn">
              结清本轮变更
            </Button>
          </Popconfirm>
        </Space>
      </Space>
    </Card>
  )
}

/**
 * 「基线管理」Tab 的**二级子菜单**外壳。
 *
 * PRD 2.4.2 里「功能基线」与「流程基线」是基线管理下的**并列子菜单**，
 * 所以这里用二级 `Tabs` 而不是纵向堆叠。
 *
 * **`defaultActiveKey="function"`**：现有用户路径不变——
 * 进来还是先看到功能基线。
 *
 * **功能基线面板的渲染逻辑一个字节都不改**：照抄原来
 * `ProjectDetailPage.tsx` 里的 `<Space direction="vertical">` +
 * `<Card title="功能基线结构">` + `ProjectBaselineTree` +
 * `ProjectBaselineSnapshots`——e2e 的
 * `TAB_ANCHORS["基线管理"] = "baseline-keyword"` 依赖它。
 *
 * **顶层 Tab 是 8 个**（11 期 T124 起由 10 个收敛为 8 个）：antd `Tabs` 的
 * 非活动面板是**懒渲染**，内层二级 Tabs 在 e2e 计数时**尚未挂载**，
 * 所以顶层计数要限定 `get_by_role("tablist").first`（AC-212）。
 */
export default function ProjectBaselineManagementTab({ projectId, canManage }: Props) {
  return (
    <Tabs
      defaultActiveKey="function"
      data-testid="process-baseline-subtab"
      items={[
        {
          key: 'function',
          label: (
            <span data-testid="process-baseline-subtab-function">功能基线</span>
          ),
          children: (
            <Space direction="vertical" size={16} style={{ width: '100%' }}>
              <Card title="功能基线结构" size="small">
                <ProjectBaselineTree projectId={projectId} canWrite={canManage} />
              </Card>
              <ProjectBaselineSnapshots projectId={projectId} canWrite={canManage} />
              {/* 13 期：结清限管理员（非管理员连容器都不挂载）。
                  容器是**同步**渲染的，卡片内部的「分析列表」是异步的——
                  e2e 断言容器才会立刻生效，等不到异步请求回来也不会假绿。 */}
              {canManage ? (
                <div data-testid="incremental-settle-section">
                  <IncrementalSettleCard projectId={projectId} />
                </div>
              ) : null}
            </Space>
          ),
        },
        {
          key: 'process',
          label: (
            <span data-testid="process-baseline-subtab-process">流程基线</span>
          ),
          children: (
            <ProjectProcessBaselineTab projectId={projectId} canManage={canManage} />
          ),
        },
      ]}
    />
  )
}
