/** 功能基线的详情面板：选中节点后展示它的完整画像（描述 / 来源 / 标签 / 版本）。
 *
 * **这个面板不自己发请求**——数据全部来自父组件（`ProjectBaselineTree`）已有的
 * state（`modules` / `functions` / `points`），只有「来源文档」的 id → 文档名
 * 映射由父组件查好后以 `documentNames` 传入。
 *
 * **为什么用 `Descriptions` 的 `items` 而不是 `children`**：
 * antd 6 的 `Descriptions` 把 children 走 `toArray(childNodes).map(node => ({...node.props}))`
 * 转换（`es/descriptions/hooks/useItems.js`），**自定义子组件或 fragment 会导致
 * 渲染异常**（拿不到 `label` / `children`）。`items` 是官方推荐写法，
 * 且 `children` 在 antd 6 已标 `@deprecated`。
 *
 * **为什么「描述」排在第一行且 span=2**：
 * antd 6 的 `useRow` 在一行内 `span` 之和超过 `column` 时会打 dev 警告
 * （`Sum of column 'span' in a line not match 'column'`）。描述是整行内容，
 * 放第一位时它单独占满一行（`count` 正好等于 `column`，不触发警告），
 * 后面的字段两两成行，最后一行不足时 antd 会自动把末项的 span 补满。
 */

import { Descriptions, Empty, Space, Tag, Tooltip, Typography } from 'antd'
import type { DescriptionsItemType } from 'antd/es/descriptions'
import type {
  BaselineFeaturePoint,
  BaselineFunction,
  BaselineModule,
  LabelType,
} from '../api'
import { LABEL_TYPE_META } from './baselineMeta'
import StructuredPointList from './StructuredPointList'
import BaselineSourceTraceButton from './BaselineSourceTraceButton'
import { pickSourceTrace } from './baselineSourceTrace'
import type { SourceTraceFields } from './baselineSourceTrace'

/** 被选中的树节点。
 *
 * **类型定义在本文件里**（而不是树节点渲染文件）：详情面板是「被选中对象」的
 * 消费方，由它定义输入契约，树节点渲染只负责把原始对象挂到节点上。
 */
export type BaselineNodeEntity =
  | { kind: 'module'; module: BaselineModule }
  | { kind: 'function'; fn: BaselineFunction; movedFromName?: string }
  | {
      kind: 'feature_point'
      point: BaselineFeaturePoint
      functionId: number
      functionName?: string
    }

/** 来源类型 → 中文（AC-63：来源只展示，不可编辑）。 */
const SOURCE_TYPE_LABELS: Record<string, string> = {
  manual: '手工添加',
  document_derived: '文档解析',
}

/** 来源方式 → 中文（追溯字段，不暴露枚举原值）。 */
const SOURCE_METHOD_META: Record<string, string> = {
  baseline_reverse: '文档反推',
  incremental_new: '增量分析新增',
}

interface Props {
  /** 当前选中的节点；`null` 表示未选中。 */
  selected: BaselineNodeEntity | null
  /** 文档 id → 文档名（业务名称）。取不到的名字不会展示，避免暴露内部 id。 */
  documentNames: Record<number, string>
}

/** 状态 → 中文。 */
function statusText(status: string): string {
  if (status === 'active') return '在用'
  if (status === 'archived') return '归档'
  return status
}

/**
 * 描述正文：**完整展示，不截断**。
 *
 * 用户诉求是"完全看不到我之前填写的描述"——截断等于没解决。
 * 长描述靠换行展示（`pre-wrap`），不靠省略号。
 */
function DescriptionText({ description }: { description: string | null }) {
  if (!description) {
    return <Typography.Text type="secondary">未填写描述</Typography.Text>
  }
  return (
    <Typography.Paragraph
      style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}
      data-testid="baseline-detail-description"
    >
      {description}
    </Typography.Paragraph>
  )
}

/**
 * 结构化字段的值：**完整展示，不截断**。
 *
 * 与 `DescriptionText` 同款——「界面元素」可能是一长串控件名，
 * 截断等于没解决。
 *
 * **为什么不用 `Tag`**：Tag 适合短标签（类型、状态），
 * 三字段的值可能是一整句（「点击登录能成功」），Tag 会挤成一行省略。
 * label 用 `Descriptions` 自带的样式即可。
 *
 * **为什么单独一个组件而不是复用 `DescriptionText`**：
 * `DescriptionText` 的空值分支显示「未填写描述」，
 * 而三字段的空值分支是「整行不显示」——语义不同。
 *
 * **12.8 期**：值改成走 `StructuredPointList`——能拆成多条时逐条带序号渲染，
 * 拆不出时**维持原来的单行纯文本**（保住既有 e2e 的逐字断言）。
 */
function StructuredText({
  value,
  testId,
  slug,
}: {
  value: string
  testId: string
  /** 字段短名，用于拼分点容器的 testid。 */
  slug: string
}) {
  return <StructuredPointList value={value} testId={testId} slug={slug} />
}

/** 三个结构化字段的 label 与 testid 后缀（12.7 期）。
 *
 * **与后端 `app/incremental/context.py` 的 `STRUCTURED_LABELS` 保持一致**——
 * 同一套展示名，前端详情面板与模型 prompt 里说的是同一种东西。
 *
 * **12.8 期**：多一个 `slug`——分点容器的 testid 用它（`baseline-detail-points-ui-elements`）。
 */
const STRUCTURED_META = [
  {
    key: 'ui_elements',
    label: '界面元素',
    testId: 'baseline-detail-ui-elements',
    slug: 'ui-elements',
  },
  {
    key: 'constraints',
    label: '约束条件',
    testId: 'baseline-detail-constraints',
    slug: 'constraints',
  },
  {
    key: 'expected_results',
    label: '预期结果',
    testId: 'baseline-detail-expected-results',
    slug: 'expected-results',
  },
] as const

/** 三个结构化字段的详情行。**值为空则整行不显示**。
 *
 * 与「来源文档查不到就不显示那一行」是同一条口径（spec §3.4）：
 * 留一行空行会让人误以为"系统没加载出来"。
 */
function structuredItems(entity: {
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
}): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = []
  for (const meta of STRUCTURED_META) {
    const value = entity[meta.key]
    if (!value) continue
    items.push({
      key: meta.key,
      label: meta.label,
      children: <StructuredText value={value} testId={meta.testId} slug={meta.slug} />,
    })
  }
  return items
}

/**
 * 树节点上的描述摘要：**单行截断**，Tooltip 看全文。
 *
 * **完整描述在右侧详情面板**——树上只做"扫一眼知道有没有写描述"，
 * 不塞全文（节点上已经有 4~6 个 Tag，再塞全文会把树撑爆）。
 *
 * **取值优先级（12.7 期）**：`description` > （界面元素 + 约束条件）。
 * 用户填了新字段但没填 `description` 时，树上仍要能看出
 * 「这个节点有结构化描述」——否则新功能在树上完全看不出来。
 *
 * **为什么用 `Typography.Text` 的 `ellipsis` 而不是手写 `textOverflow`**：
 * antd 自带的实现会给宿主元素加 `ant-typography-ellipsis-single-line` 类，
 * 并配 `overflow: hidden` + `whiteSpace: nowrap` + `textOverflow: ellipsis`
 * ——手写容易漏掉这些类，导致样式与其它 antd 文本不一致。
 *
 * **为什么显式套一层 `Tooltip`**：antd 6 的 ellipsis 内置 Tooltip 只在
 * **确实溢出**时才启用（`isEllipsis` 为真），不溢出时不会出现提示。
 * 这里显式套 Tooltip，保证「摘要被截断时能看全文」这个行为是确定的。
 * rc-tooltip 用 `cloneElement` 实现（`@rc-component/tooltip/es/Tooltip.js`），
 * **不会多出 DOM 包裹层**——树节点的 DOM 结构不受影响，既有 e2e 定位不受干扰。
 */
export function DescriptionBrief({
  description,
  type,
  id,
  structured,
}: {
  description: string | null
  type: string
  id: number
  /** 12.7 期：结构化字段摘要（界面元素 + 约束条件）。`description` 为空时用它。 */
  structured?: string | null
}) {
  const text = description || structured
  if (!text) return null
  return (
    <Tooltip title={text}>
      <Typography.Text
        type="secondary"
        ellipsis
        style={{ maxWidth: 240 }}
        data-testid={`baseline-node-desc-${type}-${id}`}
      >
        {text}
      </Typography.Text>
    </Tooltip>
  )
}

/** 标签区：功能级 / 功能点级通用，互不汇总（AC-66）。 */
function LabelTags({ types }: { types: LabelType[] }) {
  if (!types.length) {
    return <Typography.Text type="secondary">无</Typography.Text>
  }
  return (
    <Space size={4} wrap data-testid="baseline-detail-labels">
      {types.map((type) => (
        <Tag key={type} color={LABEL_TYPE_META[type].color}>
          {LABEL_TYPE_META[type].label}
        </Tag>
      ))}
    </Space>
  )
}

/**
 * 把「补充说明」追加为表格最后一行的整行单元格。
 *
 * **为什么要做奇偶补齐**：antd 6 的 `useRow` 按 `span` 累加填行，
 * 若当前行已有 1 格、下一个又是 `span: 2`，`count` 会超过 `column` →
 * 打 dev 警告（`Sum of column 'span' in a line not match 'column'`），
 * 并且**把这一项的 span 压成 1**，长文本被挤进半宽单元格。
 *
 * 所以先看现有项数是奇是偶：奇数说明最后一项独占半行，把它也撑满，
 * 让「补充说明」能干净地从新一行开始。偶数则直接追加。
 */
function appendDescription(
  items: DescriptionsItemType[],
  description: string | null,
): DescriptionsItemType[] {
  if (items.length % 2 === 1) {
    const last = items[items.length - 1]
    items[items.length - 1] = { ...last, span: 2 }
  }
  items.push({
    key: 'desc',
    label: '补充说明',
    span: 2,
    children: <DescriptionText description={description} />,
  })
  return items
}

/** 模块详情。 */
function moduleItems(module: BaselineModule): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = [
    {
      key: 'source',
      label: '来源类型',
      children: SOURCE_TYPE_LABELS[module.source_type] ?? module.source_type,
    },
    { key: 'count', label: '功能数', children: module.function_count },
    { key: 'sort', label: '排序', children: module.sort_order },
    { key: 'status', label: '状态', children: statusText(module.status) },
    {
      key: 'created',
      label: '创建时间',
      children: new Date(module.created_at).toLocaleString(),
    },
  ]
  // 12.7 期：三个结构化字段（值为空则整行不显示）
  items.push(...structuredItems(module))
  // 补充说明固定在表格最下方
  return appendDescription(items, module.description)
}

/**
 * 功能的来源追溯块。
 *
 * **内部主键一律不展示**（`ui-internal-id-hiding` 准则）：
 * - `source_document_id` → 转成文档业务名称；查不到就**不显示这一行**，
 *   绝不显示 `文档 #14` 这种裸 id；
 * - `source_chapter_id` → 不展示（`source_chapter_title` 已承载章节身份）；
 * - `source_version_id` → 不展示（`active_version` 只有当前活跃版本，对不上会误导）；
 * - `source_analysis_id` → 不展示（内部 id，且本期无写入方）。
 */
function functionSourceItems(
  fn: BaselineFunction,
  documentNames: Record<number, string>,
): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = [
    {
      key: 'source',
      label: '来源类型',
      children: SOURCE_TYPE_LABELS[fn.source_type] ?? fn.source_type,
    },
  ]

  const documentName =
    fn.source_document_id !== null ? documentNames[fn.source_document_id] : undefined
  if (documentName) {
    items.push({
      key: 'doc',
      label: '来源文档',
      children: (
        <span data-testid="baseline-detail-source-document">{documentName}</span>
      ),
    })
  }
  if (fn.source_chapter_title) {
    items.push({
      key: 'chapter',
      label: '来源章节',
      children: (
        <span data-testid="baseline-detail-source-chapter">
          {fn.source_chapter_title}
        </span>
      ),
    })
  }
  if (fn.source_method) {
    items.push({
      key: 'method',
      label: '来源方式',
      children: SOURCE_METHOD_META[fn.source_method] ?? fn.source_method,
    })
  }
  return items
}

/** 功能详情。 */
function functionItems(
  fn: BaselineFunction,
  documentNames: Record<number, string>,
  movedFromName: string | undefined,
): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = [
    // 版本放最上：一眼看出这是第几版
    { key: 'version', label: '版本', children: `第 ${fn.version_no} 版` },
    { key: 'module', label: '所属模块', children: fn.module_name },
    { key: 'labels', label: '标签', children: <LabelTags types={fn.label_types} /> },
  ]
  if (movedFromName) {
    items.push({ key: 'moved', label: '来自模块', children: movedFromName })
  }
  // 12.7 期：三个结构化字段（值为空则整行不显示）
  items.push(...structuredItems(fn))
  items.push(
    { key: 'status', label: '状态', children: statusText(fn.status) },
    {
      key: 'created',
      label: '创建时间',
      children: new Date(fn.created_at).toLocaleString(),
    },
  )
  items.push(...functionSourceItems(fn, documentNames))
  // 补充说明固定在表格最下方
  return appendDescription(items, fn.description)
}

/** 功能点详情。 */
function pointItems(
  point: BaselineFeaturePoint,
  functionName: string | undefined,
): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = [
    { key: 'function', label: '所属功能', children: functionName ?? '—' },
  ]
  // 12.7 期：三个结构化字段（值为空则整行不显示）
  items.push(...structuredItems(point))
  items.push(
    {
      key: 'source',
      label: '来源类型',
      children: SOURCE_TYPE_LABELS[point.source_type] ?? point.source_type,
    },
    { key: 'labels', label: '标签', children: <LabelTags types={point.label_types} /> },
    { key: 'status', label: '状态', children: statusText(point.status) },
    {
      key: 'created',
      label: '创建时间',
      children: new Date(point.created_at).toLocaleString(),
    },
  )
  // 补充说明固定在表格最下方
  return appendDescription(items, point.description)
}

export default function BaselineDetailPanel({ selected, documentNames }: Props) {
  if (!selected) {
    return (
      <div data-testid="baseline-detail-panel">
        <Empty
          data-testid="baseline-detail-empty"
          description="在左侧选择一个模块、功能或功能点，这里会显示它的完整详情"
          image={Empty.PRESENTED_IMAGE_SIMPLE}
        />
      </div>
    )
  }

  let title: string
  let items: DescriptionsItemType[]
  /** 【来源】按钮的气泡数据（12.8 期）。模块层没有追溯列，字段全空。 */
  let traceFields: SourceTraceFields
  if (selected.kind === 'module') {
    title = selected.module.name
    items = moduleItems(selected.module)
    traceFields = pickSourceTrace(selected.module)
  } else if (selected.kind === 'function') {
    title = selected.fn.name
    items = functionItems(selected.fn, documentNames, selected.movedFromName)
    traceFields = pickSourceTrace(selected.fn)
  } else {
    title = selected.point.name
    items = pointItems(selected.point, selected.functionName)
    traceFields = pickSourceTrace(selected.point)
  }

  return (
    <div data-testid="baseline-detail-panel">
      {/* 标题行：左边标题、右边【来源】按钮。
          按钮是标题的**兄弟节点**（不塞进 Title 里）——
          `baseline-detail-title` 被既有 e2e 用 `to_have_text(名字)` 精确断言。 */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 8,
        }}
      >
        <Typography.Title
          level={5}
          style={{ marginTop: 0, marginBottom: 8 }}
          data-testid="baseline-detail-title"
        >
          {title}
        </Typography.Title>
        <BaselineSourceTraceButton entity={traceFields} documentNames={documentNames} />
      </div>
      <Descriptions size="small" column={2} bordered items={items} />
    </div>
  )
}
