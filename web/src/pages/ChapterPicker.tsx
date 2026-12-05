import { Empty, Spin, Tree, Typography } from 'antd'
import type { DataNode } from 'antd/es/tree'
import { useEffect, useMemo, useState } from 'react'

import { listChapters } from '../api'
import type { Chapter } from '../api'
import { errorMessage } from '../api/client'

interface Props {
  projectId: number
  documentId: number
  versionId: number
  /**
   * `single` = 单选（草稿的「归属章节」）；
   * `multiple` = 多选（波及分析的「手动补充种子」）。
   */
  mode: 'single' | 'multiple'
  /** 单选时是章节 id（或 null）；多选时是 id 数组。 */
  value?: number | number[] | null
  onChange?: (value: number | number[] | null) => void
  disabled?: boolean
  testId?: string
}

/**
 * 章节树选择器（13 期 T201）。
 *
 * **为什么单独抽出来**：草稿面板的「改归属章节」要单选，波及分析面板的
 * 「手动补充种子」要多选。两处都用章节树，写两份迟早早退。
 *
 * **为什么不用 `Select` 拍平**：章节是三层结构（章 → 节 → 小节），
 * 拍平成下拉后层级只能靠缩进空格硬撑（`ChapterLinkDrawer` 就是这么做的），
 * 用户看不出自己选的是「2.1 的第三节」还是「2 的第三节」。树形能直接看出层级。
 *
 * **数据源 `listChapters`**：返回的是**嵌套**结构（`Chapter.children`），
 * 正好是 antd `Tree` 要的形状，只需把 `id/title` 改成 `key/title`。
 */
function toTreeData(chapters: Chapter[]): DataNode[] {
  return chapters.map((chapter) => ({
    key: chapter.id,
    title: chapter.title,
    children: chapter.children?.length ? toTreeData(chapter.children) : undefined,
  }))
}

export default function ChapterPicker({
  projectId,
  documentId,
  versionId,
  mode,
  value,
  onChange,
  disabled = false,
  testId,
}: Props) {
  const [chapters, setChapters] = useState<Chapter[]>([])
  // 初值 `true`：挂载后立刻要拉一次章节树，effect 里就不必先置 loading
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  /**
   * 拉章节树。
   *
   * **不在 effect 体内同步 `setState`**（`react/set-state-in-effect`）：
   * 所有状态更新都在 `await` 之后发生。
   */
  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const rows = await listChapters(projectId, documentId, versionId)
        if (!cancelled) setChapters(rows)
      } catch (err) {
        if (!cancelled) setError(errorMessage(err))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [documentId, projectId, versionId])

  const treeData = useMemo(() => toTreeData(chapters), [chapters])

  if (loading) {
    return <Spin size="small" data-testid={testId} />
  }
  if (error) {
    return (
      <Typography.Text type="danger" data-testid={testId}>
        {error}
      </Typography.Text>
    )
  }
  if (!treeData.length) {
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description="该文档版本没有章节"
        data-testid={testId}
      />
    )
  }

  if (mode === 'multiple') {
    const checkedKeys = Array.isArray(value) ? value : []
    return (
      <Tree
        checkable
        selectable={false}
        defaultExpandAll
        disabled={disabled}
        treeData={treeData}
        checkedKeys={checkedKeys}
        // antd 的 `onCheck` 可能是数组，也可能是 `{checked, halfChecked}`。
        // 这里只要「被勾上的 id」——半选的父节点**不收**：
        // 半选意味着「只选了它的一部分子章节」，把它算成种子会让波及面虚大。
        onCheck={(checked) => {
          const keys = Array.isArray(checked) ? checked : checked.checked
          onChange?.(keys.map((key) => Number(key)))
        }}
        data-testid={testId}
      />
    )
  }

  const selectedKeys = typeof value === 'number' ? [value] : []
  return (
    <Tree
      selectable
      defaultExpandAll
      disabled={disabled}
      treeData={treeData}
      selectedKeys={selectedKeys}
      // 再点一次已选中的节点 → 取消选择（`selected` 为空数组）
      onSelect={(keys) => {
        const next = keys.length ? Number(keys[0]) : null
        onChange?.(next)
      }}
      data-testid={testId}
    />
  )
}
