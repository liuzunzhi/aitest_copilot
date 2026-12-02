/** 「从文档推导基线」：选文档 / 版本 / 模板，同步跑模型。 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Form, Modal, Select, Typography, message } from 'antd'
import {
  fetchDeriveProgress,
  listAvailablePromptTemplates,
  listDocuments,
  listVersions,
  runBaselineDerive,
} from '../api'
import type {
  AvailablePromptTemplate,
  BaselineDeriveDetail,
  DeriveProgress,
  DocVersion,
  DocumentItem,
} from '../api'
import { errorCode, errorMessage } from '../api/client'
import AiProgressLog from './AiProgressLog'
import type { AiProgressLogLine, AiProgressStatus } from './aiProgress'

/** 轮询间隔（毫秒）。日志本就一章几秒，2 秒足够。 */
const POLL_INTERVAL_MS = 2000

/** 连续轮询失败多少次后放弃（网络抖动不该让进度条消失）。 */
const MAX_POLL_FAILURES = 3

interface Props {
  open: boolean
  projectId: number
  onClose: () => void
  onDerived: (detail: BaselineDeriveDetail) => void
}

export default function BaselineDeriveModal({
  open,
  projectId,
  onClose,
  onDerived,
}: Props) {
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [versions, setVersions] = useState<DocVersion[]>([])
  const [templates, setTemplates] = useState<AvailablePromptTemplate[]>([])
  const [documentId, setDocumentId] = useState<number | undefined>()
  const [versionId, setVersionId] = useState<number | undefined>()
  const [templateId, setTemplateId] = useState<number | undefined>()
  const [loading, setLoading] = useState(false)
  /** 12.9 期：最近一次轮询到的进度快照。 */
  const [progress, setProgress] = useState<DeriveProgress | null>(null)
  /** 进度不可用（后端重启 / 任务不存在）——显示降级文案，不再轮询。 */
  const [progressUnavailable, setProgressUnavailable] = useState(false)

  /**
   * 轮询定时器 id。
   *
   * **必须用 `useRef` 存**：React 18 StrictMode 下 effect 会「挂载 → 卸载 → 再挂载」
   * （`web/src/main.tsx:12`），用 state 存 timer id 会有闭包过期问题，
   * 且 cleanup 拿到的可能是旧值 → 定时器清不掉 → 轮询频率翻倍。
   */
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  /** 当前这轮推导的进度任务键。 */
  const taskIdRef = useRef<string | null>(null)

  const reset = useCallback(() => {
    setDocumentId(undefined)
    setVersionId(undefined)
    setTemplateId(undefined)
    setVersions([])
    setProgress(null)
    setProgressUnavailable(false)
  }, [])

  useEffect(() => {
    if (!open) return
    reset()
    Promise.all([
      listDocuments(projectId),
      listAvailablePromptTemplates('document_parse'),
    ])
      .then(([docs, items]) => {
        setDocuments(docs)
        setTemplates(items)
        setTemplateId(items[0]?.id)
      })
      .catch((error) => message.error(errorMessage(error)))
  }, [open, projectId, reset])

  const changeDocument = useCallback(
    async (value: number | undefined) => {
      setDocumentId(value)
      setVersionId(undefined)
      setVersions([])
      if (!value) return
      try {
        const list = await listVersions(projectId, value)
        const active = list.filter((item) => item.status === 'active')
        setVersions(active)
        setVersionId(active[0]?.id)
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId],
  )

  /**
   * 停掉轮询。**幂等**——StrictMode 双跑下 cleanup 可能被调多次。
   */
  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
  }, [])

  // 组件卸载 / 弹窗关闭 → 必须停掉定时器，
  // 否则关掉弹窗后还在发请求（后端日志噪音、e2e 也会被干扰）。
  useEffect(() => stopPolling, [stopPolling])

  /**
   * 发起一次轮询。
   *
   * **404 → 停止轮询但绝不中断 POST**：
   * 进度查不到只说明「后端重启了 / 任务过期」，推导本身**仍在后端跑着**，
   * 中断它等于白跑一次模型。
   */
  const startPolling = useCallback(
    (taskId: string) => {
      taskIdRef.current = taskId
      let failures = 0

      const tick = async () => {
        try {
          const snapshot = await fetchDeriveProgress(projectId, taskId)
          // 上一轮推导的残留响应（用户重新发起了）→ 丢弃，
          // 否则旧快照会覆盖新一轮的进度。
          if (taskIdRef.current !== taskId) return
          failures = 0
          setProgress(snapshot)
          if (snapshot.status !== 'running') {
            // 终态 → 不用再轮询了（POST 那边也会很快返回）
            stopPolling()
          }
        } catch (error) {
          if (taskIdRef.current !== taskId) return
          // 404 = 进度任务不存在（后端重启 / 已过期）→ 降级，不再轮询。
          // **不中断 POST**——推导还在后端跑。
          if (errorCode(error) === 'BASELINE_DERIVE_NOT_FOUND') {
            setProgressUnavailable(true)
            stopPolling()
            return
          }
          failures += 1
          if (failures >= MAX_POLL_FAILURES) {
            setProgressUnavailable(true)
            stopPolling()
          }
        }
      }

      stopPolling()
      pollTimerRef.current = setInterval(() => void tick(), POLL_INTERVAL_MS)
    },
    [projectId, stopPolling],
  )

  const submit = useCallback(async () => {
    if (!documentId || !versionId || !templateId) {
      message.warning('请选择需求文档、版本和提示词模板')
      return
    }
    setLoading(true)
    setProgress(null)
    setProgressUnavailable(false)
    // 前端生成任务键：随请求带过去，后端就能把进度写到「这一个任务」名下。
    const taskId =
      typeof crypto !== 'undefined' && 'randomUUID' in crypto
        ? crypto.randomUUID()
        : `derive-${projectId}-${Date.now()}`
    startPolling(taskId)
    try {
      const detail = await runBaselineDerive(projectId, {
        document_id: documentId,
        document_version_id: versionId,
        template_id: templateId,
        progress_task_id: taskId,
      })
      message.success('推导完成，请确认候选')
      stopPolling()
      onClose()
      onDerived(detail)
    } catch (error) {
      stopPolling()
      message.error(errorMessage(error))
    } finally {
      setLoading(false)
    }
  }, [
    documentId,
    onClose,
    onDerived,
    projectId,
    startPolling,
    stopPolling,
    templateId,
    versionId,
  ])

  return (
    <Modal
      open={open}
      title="从文档推导基线"
      okText="开始推导"
      cancelText="取消"
      confirmLoading={loading}
      onOk={() => void submit()}
      onCancel={() => {
        if (!loading) onClose()
      }}
      maskClosable={!loading}
      closable={!loading}
      destroyOnClose
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="推导结果是候选草稿，确认采纳后才会进入基线结构。"
      />
      <Form layout="vertical">
        <Form.Item label="需求文档" required>
          <Select
            placeholder="选择项目内的文档"
            data-testid="derive-document"
            value={documentId}
            onChange={(value) => void changeDocument(value)}
            options={documents.map((item) => ({
              value: item.id,
              label: item.name,
            }))}
          />
        </Form.Item>
        <Form.Item label="文档版本" required>
          <Select
            placeholder={documentId ? '选择生效版本' : '请先选择文档'}
            data-testid="derive-version"
            value={versionId}
            disabled={!documentId}
            onChange={(value) => setVersionId(value)}
            options={versions.map((item) => ({
              value: item.id,
              label: `v${item.version_no}`,
            }))}
          />
        </Form.Item>
        <Form.Item label="提示词模板" required>
          <Select
            placeholder="选择文档推导模板"
            data-testid="derive-template"
            value={templateId}
            onChange={(value) => setTemplateId(value)}
            options={templates.map((item) => ({
              value: item.id,
              label: item.name,
            }))}
          />
        </Form.Item>
      </Form>
      {loading && (
        <div style={{ marginTop: 12 }}>
          {progressUnavailable ? (
            <Typography.Text
              type="secondary"
              data-testid="derive-progress-unavailable"
            >
              进度不可用，正在等待结果…
            </Typography.Text>
          ) : (
            <AiProgressLog
              testId="derive-progress-log"
              logs={(progress?.logs ?? []) as AiProgressLogLine[]}
              status={(progress?.status ?? 'running') as AiProgressStatus}
              total={progress?.total ?? 0}
              completed={progress?.completed ?? 0}
              errorMessage={progress?.error_message ?? null}
            />
          )}
        </div>
      )}
    </Modal>
  )
}
