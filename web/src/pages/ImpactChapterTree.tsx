import { Empty, Space, Tag, Tooltip, Tree, Typography } from 'antd'
import type { DataNode } from 'antd/es/tree'
import { useMemo } from 'react'

import type { Chapter } from '../api'
import { LABEL_META, labelTag, strengthTag } from './incrementalMeta'
import { impactSeedBadgeTag } from './incrementalMeta'
import type { ChapterAggregate } from './impactChapterIndex'
import { computeVisibleChapters } from './impactChapterIndex'

interface Props {
  /** 章节树（嵌套结构，来自 `listChapters`）。 */
  chapters: Chapter[]
  /** 章节 id → 聚合信息（来自 `buildChapterIndex`）。 */
  aggregateMap: Map<number, ChapterAggregate>
  /** 受控选中（章节 id）。 */
  selectedKeys?: number[]
  /** 受控展开（章节 id 字符串）。 */
  expandedKeys?: string[]
  onSelect?: (chapterId: number) => void
  /** 是否显示勾选框（勾中 = 手动补充种子）。 */
  checkable?: boolean
  /** 勾选的章节 id（受控）。 */
  checkedKeys?: number[]
  onCheck?: (chapterIds: number[]) => void
  /**
   * 当前生效的**标签筛选**（多选，AND 关系）。
   *
   * 非空时，**不含这些标签的章节会被隐藏**（连同其子树）。
   */
  activeLabels?: string[]
}

/**
 * 把章节树转成 antd `Tree` 的 `treeData`，带上展示信息。
 *
 * **筛选隐藏的节点直接不返回**（而不是渲染成空标题）——
 * 隐藏节点的子树里可能还有该显示的章节（父节点自己没标签的情况）。
 */
function toTreeData(
  chapters: Chapter[],
  aggregateMap: Map<number, ChapterAggregate>,
  visible: Map<number, boolean>,
  checkedSet: Set<number>,
): DataNode[] {
  const build = (nodes: Chapter[]): DataNode[] =>
    nodes
      .filter((node) => visible.get(node.id) !== false)
      .map((node) => {
        const aggregate = aggregateMap.get(node.id)
        const children = build(node.children ?? [])
        // 自动种子（analysis / draft）**不允许再手动勾选**：
        // manual 的优先级只会把来源角标覆盖成「手动补充」，没有功能收益。
        // 例外：已经被勾上的（理论只在切换代码前存在）仍可取消，避免勾不回来。
        const autoSeed =
          aggregate?.seedSource === 'analysis' || aggregate?.seedSource === 'draft'
        const locked = autoSeed && !checkedSet.has(node.id)
        return {
          key: node.id,
          title: (
            <NodeTitle
              chapterId={node.id}
              chapterTitle={node.title}
              aggregate={aggregate}
              locked={locked}
            />
          ),
          disableCheckbox: locked,
          children: children.length ? children : undefined,
        }
      })
  return build(chapters)
}

/**
 * 节点标题：`[标题] [实体标签组] [波及徽标] [种子来源角标]`。
 *
 * **标题优先用章节树自带的 `chapterTitle`**（13.5.1 修复）：
 * 聚合索引里的 `title` 只收录种子与路径终点，其他章节会是空串——
 * 之前优先读索引，导致大量章节退化成 `章节 #id`。
 *
 * **写成返回 JSX 的普通函数，不是组件**：本文件只导出默认组件，
 * 不导出其他组件——`react/only-export-components` 才不会报 warning
 * （12.8 期 `baselineTreeNodes.tsx` 踩过这个坑）。
 */
function NodeTitle({
  chapterId,
  chapterTitle,
  aggregate,
  locked,
}: {
  chapterId: number
  chapterTitle: string
  aggregate: ChapterAggregate | undefined
  locked: boolean
}) {
  const labels = aggregate?.labels ?? []
  const isSeed = aggregate?.seedSource != null
  const hops = aggregate?.hops ?? 0
  const title = chapterTitle?.trim() || aggregate?.title || `章节 #${chapterId}`

  const content = (
    <Space size={4} wrap data-testid={`impact-chapter-tree-node-${chapterId}`}>
      <Typography.Text>{title}</Typography.Text>

      {/* 实体标签组：该章节下命中实体的标签（派生展示，不可改） */}
      {labels.map((label) => (
        <Tooltip
          key={label}
          title="派生展示：该章节下基线实体的标签，不能在这里直接修改"
        >
          {labelTag(label, {
            'data-testid': `impact-chapter-tree-tag-${chapterId}-${label}`,
            'aria-label': `派生标签 ${LABEL_META[label]?.label ?? label}`,
          })}
        </Tooltip>
      ))}

      {/* 波及徽标：种子 / 第 N 跳 + 强度 */}
      {isSeed ? (
        <Tag color="blue" data-testid={`impact-chapter-tree-badge-${chapterId}`}>
          种子
        </Tag>
      ) : hops > 0 ? (
        <Tag
          color="default"
          data-testid={`impact-chapter-tree-badge-${chapterId}`}
        >
          第 {hops} 跳
          {aggregate?.strength ? strengthTag(aggregate.strength) : null}
        </Tag>
      ) : null}

      {/* 种子来源角标：区分「人工干预」与「自动分析」 */}
      {aggregate?.seedSource ? (
        <Tag
          color="purple"
          data-testid={`impact-chapter-tree-seed-badge-${chapterId}`}
        >
          {impactSeedBadgeTag(aggregate.seedSource)}
        </Tag>
      ) : null}
    </Space>
  )

  // 自动种子被锁勾选：悬停标题说明原因，否则用户只会看到「灰掉的框」
  return locked ? (
    <Tooltip title="该章节已自动识别为种子，无需手动补充">
      {content}
    </Tooltip>
  ) : (
    content
  )
}

/**
 * 带标签的章节树（13.5 期 T206）。
 *
 * **为什么不复用 `ChapterPicker.tsx`**（plan §2.9）：那个组件的职责是
 * 「勾选章节当手动种子」，语义单一、接口干净。本组件要渲染标签组、
 * 波及徽标、来源角标，还要接筛选与联动——塞进 `ChapterPicker`
 * 会把它变成「什么都能干」的组件。
 *
 * **节点上的标签是派生展示**（spec §3.1）：标签属于基线实体，不属于章节。
 * 树上的标签 = 该章节下实体的标签聚合，**只能读、不能改**。
 */
export default function ImpactChapterTree({
  chapters,
  aggregateMap,
  selectedKeys = [],
  expandedKeys,
  onSelect,
  checkable = false,
  checkedKeys = [],
  onCheck,
  activeLabels = [],
}: Props) {
  const visible = useMemo(
    () => computeVisibleChapters(chapters, aggregateMap, activeLabels),
    [chapters, aggregateMap, activeLabels],
  )

  const treeData = useMemo(
    () =>
      toTreeData(
        chapters,
        aggregateMap,
        visible,
        new Set(checkedKeys),
      ),
    [chapters, aggregateMap, visible, checkedKeys],
  )

  if (!treeData.length) {
    // 筛空的**文案要区分**「本来就没章节」与「筛完没东西」——
    // 后者不是数据丢了，是筛选条件太窄。
    return (
      <div data-testid="impact-chapter-tree">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={
            activeLabels.length
              ? '没有符合筛选条件的章节'
              : '该文档版本没有章节'
          }
          data-testid="impact-chapter-tree-empty"
        />
      </div>
    )
  }

  return (
    <div data-testid="impact-chapter-tree">
      {/* AC-335：章节上的标签是**派生展示**，必须说清怎么改。
          用户看到标签会以为「勾了章节 = 打了标签」——
          实际写入通道只有两条：基线管理给实体打标 / 实体表勾选后【评审通过】。 */}
      <Typography.Paragraph
        type="secondary"
        style={{ fontSize: 12, marginBottom: 8 }}
        data-testid="impact-chapter-tree-hint"
      >
        章节上的标签是派生展示（来自该章节下的基线实体），不能直接修改；要改标签请到基线管理给功能/功能点打标，或在下方实体表勾选后点【评审通过】。
      </Typography.Paragraph>
      <Tree
        checkable={checkable}
        selectable={onSelect !== undefined}
        defaultExpandAll
        treeData={treeData}
        selectedKeys={selectedKeys}
        expandedKeys={expandedKeys}
        checkedKeys={checkable ? checkedKeys : undefined}
        onSelect={(keys) => {
          if (!keys.length) return
          onSelect?.(Number(keys[0]))
        }}
        onCheck={(checked) => {
          const keys = Array.isArray(checked) ? checked : checked.checked
          onCheck?.(keys.map((key) => Number(key)))
        }}
      />
    </div>
  )
}
