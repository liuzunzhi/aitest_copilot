import { Button, Empty, Input, Space, Tag, Tooltip, Tree, Typography } from 'antd'
import type { DataNode } from 'antd/es/tree'
import type { MouseEvent } from 'react'
import { useMemo } from 'react'

import type { MatchChapterNode } from '../api'
import {
  MATCH_CATEGORY_META,
  diffusionBadge,
  sortCategories,
} from './matchMeta'

interface Props {
  /** 章节树（来自 `GET /scope-tree`）。 */
  chapters: MatchChapterNode[]
  /** 已勾选的章节 id（分析根）。受控。 */
  checkedIds: number[]
  /** 勾选变化（父级持有勾选状态——它要拿去建分析记录）。 */
  onCheckedChange: (ids: number[]) => void
  /** 单击节点标题 = 只选这一章（与复选框**两个手势分开**）。 */
  onSelectOnly?: (chapterId: number) => void
  /** 搜索关键词（父级持有——搜索时**保持勾选状态**）。 */
  keyword: string
  onKeywordChange: (value: string) => void
  /**
   * **已分析章节**的角标数据（15.5 期 T252 · AC-418）。
   *
   * `chapter_id → 分析次数`（口径 B：只统计 `succeeded` 的批次）。
   *
   * **只标分析根**（该章在**某个成功批次**里被选为分析根）——
   * 扩散命中的章节**不标**（那不是「分析过的章节」，是「被影响到的章节」）。
   *
   * **判定不看 `is_root`**：`is_root` 是**当前批次**的分析根，
   * 而角标是**跨批次**的事实——某章上一批跑过、这一批没勾，
   * 它仍然「已分析 ×1」。所以按角标数据本身判定。
   */
  analyzedCounts?: Record<number, number>
}

/**
 * 挡掉「点角标 = 勾选」的副作用。
 *
 * **为什么必须挡**：rc-tree 把勾选处理挂在**标题容器**上
 * （`TreeNode.js` 的 `onSelectorClick` 绑在 `.ant-tree-title` 上），
 * 所以点标题里的任何元素——包括只读的类别角标——都会**冒泡**到容器，
 * 把复选框切掉。这直接违反 AC-371「类别角标**只读**，点击不改变勾选状态」。
 *
 * **只挡角标，不挡标题**：点标题 = 单选（另一个手势），那是设计要的。
 *
 * **15 期 T239 踩过这个坑**（15.5 期 T252 沿用同一个 `stopTreeToggle`）：
 * 「已分析」角标也必须挡——否则点一下角标就把勾选切了，
 * 用户会发现「我只是看了眼角标，范围却变了」。
 */
function stopTreeToggle(event: MouseEvent) {
  event.stopPropagation()
  event.preventDefault()
}

/**
 * 树节点的展示内容。
 *
 * **写成返回 JSX 的普通函数，不是组件**：本文件只导出默认组件，
 * 不导出其他组件——`react/only-export-components` 才不会报 warning
 * （12.8 期 `baselineTreeNodes.tsx` 踩过这个坑）。
 */
function nodeTitle(node: MatchChapterNode, analyzedCount: number | undefined) {
  const badge = diffusionBadge(node.is_root, node.direction, node.hops)
  const categories = sortCategories(node.categories)
  // **已分析过 → 标题轻微置灰**（spec §3.4）。
  //
  // **置灰 ≠ 禁用**：勾选框**仍可点**（重复勾选 = 新批次，AC-418）。
  // 置灰只是「这章跑过了」的视觉提示——不置灰的话用户会重复跑同一批章，
  // 白等一轮。
  const analyzed = Boolean(analyzedCount)
  return (
    // **不用 antd `Space wrap`**：它会把每个子元素拆成独立的 flex 项，
    // 窄容器里「标题 / 徽标 / 角标」会各占一行。改成 `inline-flex` +
    // `flex-wrap` 让它们**挤在标题后面**，只在真的放不下时才换行。
    <span
      style={{
        display: 'inline-flex',
        flexWrap: 'wrap',
        alignItems: 'center',
        gap: 4,
        // 标题过长时**自己省略**，别把徽标挤到下一行
        maxWidth: '100%',
      }}
      data-testid={`match-tree-node-${node.id}`}
    >
      <Typography.Text
        ellipsis={{ tooltip: node.title }}
        style={{ maxWidth: 200, flexShrink: 0, opacity: analyzed ? 0.55 : 1 }}
        data-testid={`match-tree-title-${node.id}`}
      >
        {node.title}
      </Typography.Text>

      {/* 扩散徽标：`◉根` / 下游 N 跳 / 上游 N 跳（**只标跳数不标数量**） */}
      {badge ? (
        <Tag
          color="blue"
          style={{ marginInlineEnd: 0 }}
          data-testid={`match-tree-badge-${node.id}`}
          onClick={stopTreeToggle}
        >
          {badge}
        </Tag>
      ) : null}

      {/*
        **已分析角标**（15.5 期 T252 · AC-418）：
        「已分析 ×N」——N = 该章被几个**成功批次**选为分析根。

        **只标分析根**（`is_root`）：扩散命中的章节**不标**——
        那不是「分析过的章节」，是「被影响到的章节」。

        **点它不改勾选**（`stopTreeToggle`）：角标是只读展示。
      */}
      {analyzedCount ? (
        <Tooltip
          title={`该章节已成功分析 ${analyzedCount} 次；可以再次勾选发起新的一批`}
        >
          <Tag
            color="default"
            style={{ marginInlineEnd: 0 }}
            data-testid={`match-analyzed-badge-${node.id}`}
            onClick={stopTreeToggle}
          >
            {`已分析 ×${analyzedCount}`}
          </Tag>
        </Tooltip>
      ) : null}

      {/* 类别角标：**派生展示，只读**（AC-371）——点它不改变勾选状态 */}
      {categories.map((category) => (
        <Tooltip
          key={category}
          title="派生展示：该章节下命中实体的类别，不能在这里直接修改"
        >
          <Tag
            color={MATCH_CATEGORY_META[category]?.color ?? 'default'}
            style={{ marginInlineEnd: 0 }}
            data-testid={`match-tree-tag-${node.id}-${category}`}
            onClick={stopTreeToggle}
          >
            {MATCH_CATEGORY_META[category]?.label ?? category}
          </Tag>
        </Tooltip>
      ))}
    </span>
  )
}

/**
 * 按关键词过滤章节树（**保持勾选状态**，AC-370）。
 *
 * **命中节点的祖先要保留**：否则用户搜「登录」会把父章节也滤掉，
 * 树变成一堆孤儿节点。**命中节点的子树也保留**——父节点命中说明
 * 「这一整段都相关」。
 */
function filterTree(
  nodes: MatchChapterNode[],
  keyword: string,
): MatchChapterNode[] {
  const needle = keyword.trim().toLowerCase()
  if (!needle) return nodes
  const kept: MatchChapterNode[] = []
  for (const node of nodes) {
    const children = filterTree(node.children, keyword)
    const selfHit = node.title.toLowerCase().includes(needle)
    if (selfHit || children.length > 0) {
      kept.push({ ...node, children })
    }
  }
  return kept
}

/**
 * 把节点树转成 antd `Tree` 的 `treeData`。
 *
 * **节点上挂 `data-testid`（`match-tree-item-{id}`）**：rc-tree 会把
 * treeData 节点上的 `data-*` 属性透传到渲染出来的 `.ant-tree-treenode` 根节点上，
 * 而**勾选状态只体现在那个根节点的 `aria-checked` 上**——
 * 没有这个 testid 就只能靠爬 DOM 找树节点，红线不允许。
 *
 * **已分析角标直接按 `analyzedCounts` 判定，不看 `node.is_root`**：
 *
 * - `is_root` 是**当前批次**的分析根，而角标是**跨批次**的事实——
 *   某章上一批跑过、这一批没勾，它仍然「已分析 ×1」；
 * - 「只标分析根、不标扩散命中」这个约束由**后端数据源**保证：
 *   `GET /match-analyzed-chapters` 只返回**成功批次的 `root_chapter_ids`**，
 *   扩散命中的章节根本不在里面。前端不需要（也不该）再用 `is_root` 二次过滤。
 */
function toTreeData(
  nodes: MatchChapterNode[],
  analyzedCounts: Record<number, number>,
): DataNode[] {
  return nodes.map((node) => ({
    key: node.id,
    title: nodeTitle(node, analyzedCounts[node.id]),
    'data-testid': `match-tree-item-${node.id}`,
    children: node.children.length
      ? toTreeData(node.children, analyzedCounts)
      : undefined,
  }))
}

/**
 * 可勾选的章节树（新链路左树）。
 *
 * **两种手势严格分开**（spec §3.3）：
 *
 * | 用户意图 | 交互 |
 * |---|---|
 * | 多选（纳入分析根） | **复选框**勾选（父子级联） |
 * | 单选（只看这一章） | **单击节点标题** |
 *
 * 合成一个手势会让用户误勾——「我想看看这一章」却把范围改了。
 *
 * **徽标语义**：`◉根` 是**分析输入范围**，**不是**「用户断言这章变了」
 * （14 期已删除的「手动种子」语义，本期是全新语义）。
 */
export default function MatchChapterTree({
  chapters,
  checkedIds,
  onCheckedChange,
  onSelectOnly,
  keyword,
  onKeywordChange,
  analyzedCounts = {},
}: Props) {
  const visible = useMemo(() => filterTree(chapters, keyword), [chapters, keyword])
  const treeData = useMemo(
    () => toTreeData(visible, analyzedCounts),
    [visible, analyzedCounts],
  )

  // 树里**当前可见**的章节 id（搜索时只对可见的做全选 / 反选 / 清空）
  const visibleIds = useMemo(() => {
    const ids: number[] = []
    const walk = (nodes: MatchChapterNode[]) => {
      for (const node of nodes) {
        ids.push(node.id)
        walk(node.children)
      }
    }
    walk(visible)
    return ids
  }, [visible])

  const checkedSet = useMemo(() => new Set(checkedIds), [checkedIds])

  function toggleAll() {
    const allChecked = visibleIds.every((id) => checkedSet.has(id))
    onCheckedChange(allChecked ? [] : visibleIds)
  }

  function invert() {
    const next = visibleIds.filter((id) => !checkedSet.has(id))
    onCheckedChange(next)
  }

  function clear() {
    onCheckedChange([])
  }

  if (!chapters.length) {
    return (
      <div data-testid="match-tree">
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="没有可分析的章节（先选一份生效的文档版本）"
          data-testid="match-tree-empty"
        />
      </div>
    )
  }

  return (
    <div data-testid="match-tree">
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        <Space size={4} wrap>
          <Button size="small" data-testid="match-tree-select-all" onClick={toggleAll}>
            全选
          </Button>
          <Button size="small" data-testid="match-tree-invert" onClick={invert}>
            反选
          </Button>
          <Button size="small" data-testid="match-tree-clear" onClick={clear}>
            清空
          </Button>
          <Input.Search
            allowClear
            size="small"
            placeholder="搜索章节"
            style={{ width: 160 }}
            value={keyword}
            onChange={(event) => onKeywordChange(event.target.value)}
            data-testid="match-tree-search"
          />
        </Space>

        <div
          data-testid="match-tree-scroll"
          style={{
            // **左树独立滚动**（T245）：长树必须**自己**滚，
            // 不能把整页撑长——否则右侧主表被推到屏幕外，
            // 用户每勾一个章节都要滚回上面看勾没勾上。
            //
            // **maxHeight + overflowY 缺一不可**：没有 `overflowY` 就不是滚动容器，
            // 写 `scrollTop` 是空操作；没有 `maxHeight` 就永远不会滚。
            maxHeight: 'calc(100vh - 320px)',
            overflowY: 'auto',
            minHeight: 160,
          }}
        >
          <Tree
            checkable
            selectable={Boolean(onSelectOnly)}
            defaultExpandAll
            treeData={treeData}
            checkedKeys={checkedIds}
            onCheck={(keys) => {
              // antd 的 onCheck 在父子级联时会传 `{checked, halfChecked}`，
              // 这里只取「全选中的」那半——半选不是分析根。
              const list = Array.isArray(keys) ? keys : keys.checked
              onCheckedChange(list.map((key) => Number(key)))
            }}
            onSelect={(keys) => {
              if (!keys.length || !onSelectOnly) return
              onSelectOnly(Number(keys[0]))
            }}
          />
        </div>

        {/* 类别角标是派生展示，必须说清怎么改（spec §6.3 逐字文案） */}
        <Typography.Paragraph
          type="secondary"
          style={{ fontSize: 12, marginBottom: 0 }}
          data-testid="match-tree-hint"
        >
          章节上的类别是派生展示（来自该章节下的基线实体），不能直接改；要改请到基线管理打标，或在结果表勾选后点【应用变更】。
        </Typography.Paragraph>
      </Space>
    </div>
  )
}
