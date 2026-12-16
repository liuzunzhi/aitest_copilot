import {
  Alert,
  Drawer,
  Empty,
  Space,
  Spin,
  Tag,
  Typography,
} from 'antd'
import { useEffect, useState } from 'react'

import { fetchMatchResult } from '../api'
import type { MatchEntityDetail } from '../api'
import { errorMessage } from '../api/client'
import { MATCH_CATEGORY_META, MATCH_ENTITY_TYPE_LABEL } from './matchMeta'

interface Props {
  open: boolean
  projectId: number
  analysisId: number | null
  /** 草稿名（抽屉标题）。 */
  draftName: string
  /**
   * 匹配结果行 id（草稿**回指**的那条）。
   *
   * **为 `null` 时抽屉不该被打开**——调用方负责禁用按钮
   * （存量草稿来自 15.5 之前，没有原文上下文）。
   */
  resultId: number | null
  onClose: () => void
}

/**
 * 补全状态 → 展示口径（15.5 期 T257 · AC-428）。
 *
 * | `ai_status` | 展示 |
 * |---|---|
 * | `generated` | AI 描述正文（正常） |
 * | `unavailable` | **橙色 Alert**（兜底文案），**不是空白** |
 * | `skipped` | 占位文案（压根没问模型，不该显示成「补不出来」） |
 */
const AI_STATUS_LABEL: Record<string, string> = {
  generated: 'AI 推导',
  unavailable: 'AI 推导（未补出）',
  skipped: '未触发补全',
}

/**
 * 草稿详情抽屉（15.5 期 T257 · AC-428）。
 *
 * **三段平铺，不折叠**（spec §6.2 的 testid 清单）：
 * ① `match-draft-detail-raw`（原文上下文）/ ② `-ai`（AI 语义补全）/
 * ③ `-judge`（模型判定理由）。
 *
 * **数据来源**：打开时拉 `GET /match-results/{id}`（草稿回指的那条结果行），
 * 拿 `raw_context` / `ai_description` / `ai_status` 与 `reasons`。
 *
 * **空态必须有占位文案**：读侧容错允许三段全空（存量行 / 坏信封），
 * **空白会让用户以为「页面坏了」**（spec §10 风险「JSON 信封解析失败 → 详情抽屉空白」）。
 */
export default function MatchDraftDetailDrawer({
  open,
  projectId,
  analysisId,
  draftName,
  resultId,
  onClose,
}: Props) {
  const [detail, setDetail] = useState<MatchEntityDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || resultId == null || analysisId == null) return
    let cancelled = false
    void (async () => {
      try {
        const payload = await fetchMatchResult(projectId, analysisId, resultId)
        if (!cancelled) setDetail(payload)
      } catch (error) {
        if (!cancelled) setLoadError(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [open, resultId, projectId, analysisId])

  const rawContext = detail?.raw_context ?? ''
  const aiDescription = detail?.ai_description ?? ''
  const aiStatus = detail?.ai_status ?? 'skipped'
  const reasons = detail?.reasons ?? []

  return (
    <Drawer
      title={`草稿详情 · ${draftName}`}
      width={920}
      open={open}
      onClose={onClose}
      data-testid="match-draft-detail-drawer"
    >
      <Spin spinning={loading}>
        <Space direction="vertical" size={20} style={{ width: '100%' }}>
          {loadError ? (
            <Alert
              type="warning"
              showIcon
              data-testid="match-draft-detail-load-error"
              message={`详情加载失败：${loadError}`}
            />
          ) : null}

          {/* ① 原文上下文 */}
          <div data-testid="match-draft-detail-raw">
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              ① 原文上下文
            </Typography.Title>
            {rawContext ? (
              <div
                style={{
                  fontFamily: 'monospace',
                  fontSize: 12,
                  lineHeight: '20px',
                  maxHeight: 260,
                  overflowY: 'auto',
                  background: '#fafafa',
                  border: '1px solid #f0f0f0',
                  borderRadius: 4,
                  padding: '8px 12px',
                  // **保留原文的换行与表格竖线**：上下文是**逐行原文**，
                  // 折叠成一行会让表格行看不出列对应关系。
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-all',
                }}
              >
                {rawContext}
              </div>
            ) : (
              <Typography.Text type="secondary">本条没有原文上下文</Typography.Text>
            )}
          </div>

          {/* ② AI 语义补全 */}
          <div data-testid="match-draft-detail-ai">
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              ② AI 语义补全
            </Typography.Title>
            {aiStatus === 'unavailable' ? (
              // **兜底态必须是橙色 Alert，不能是空白**（AC-428 硬要求）：
              // 「模型没补出来」是有信息量的结论，用户要能一眼看到。
              <Alert
                type="warning"
                showIcon
                data-testid="match-draft-detail-ai-unavailable"
                message={aiDescription || '原文档未提供业务描述，建议人工核实'}
                description="这不是匹配失败——只是模型没能从原文里推导出业务描述，请人工核实后填写。"
              />
            ) : aiStatus === 'generated' && aiDescription ? (
              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                <Tag color="blue">{AI_STATUS_LABEL.generated}</Tag>
                <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0 }}>
                  {aiDescription}
                </Typography.Paragraph>
              </Space>
            ) : (
              <Space direction="vertical" size={4}>
                <Tag>{AI_STATUS_LABEL.skipped}</Tag>
                <Typography.Text type="secondary">
                  {aiStatus === 'skipped'
                    ? '本条未触发 AI 补全（实体名本身是中文描述，无需补全）'
                    : '本条没有 AI 补全描述'}
                </Typography.Text>
              </Space>
            )}
          </div>

          {/* ③ 模型判定理由 */}
          <div data-testid="match-draft-detail-judge">
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              ③ 模型判定理由
            </Typography.Title>
            {detail ? (
              <Space size={4} style={{ marginBottom: 8 }}>
                <Tag>{MATCH_ENTITY_TYPE_LABEL[detail.entity_type] ?? detail.entity_type}</Tag>
                <Tag color={MATCH_CATEGORY_META[detail.category]?.color ?? 'default'}>
                  {MATCH_CATEGORY_META[detail.category]?.label ?? detail.category}
                </Tag>
                <Typography.Text type="secondary">
                  {`置信度 ${detail.confidence.toFixed(2)}`}
                </Typography.Text>
              </Space>
            ) : null}
            {reasons.length ? (
              reasons.map((reason, index) => (
                <Typography.Paragraph
                  key={`reason-${index}`}
                  style={{ whiteSpace: 'pre-wrap', marginBottom: 6 }}
                >
                  {reason}
                </Typography.Paragraph>
              ))
            ) : (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="模型没有给出判定理由"
              />
            )}
          </div>
        </Space>
      </Spin>
    </Drawer>
  )
}
