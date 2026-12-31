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

import { Descriptions, Empty, Space, Tag, Typography } from 'antd'
import type { DescriptionsItemType } from 'antd/es/descriptions'
import { useEffect, useMemo, useState } from 'react'
import { useParams } from 'react-router-dom'
import { fetchFieldProvenance, listDocuments } from '../api'
import type {
  BaselineFeaturePoint,
  BaselineFunction,
  BaselineModule,
  FieldProvenance,
  LabelType,
} from '../api'
import { LABEL_TYPE_META } from './baselineMeta'
import { formatSnapshotVersion } from './baselineShared'
import StructuredPointList from './StructuredPointList'
import type { ProvenanceLineAnnotation } from './StructuredPointList'
import BaselineSourceTraceButton from './BaselineSourceTraceButton'
import { pickSourceTrace } from './baselineSourceTrace'
import type { SourceTraceFields } from './baselineSourceTrace'

/** 按字段分组的行级来源标注（键 = 行文本，值 = 来源）。 */
type ProvenanceByField = Record<
  string,
  Record<string, ProvenanceLineAnnotation>
>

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
  /**
   * 17 期（17-14）：当前生效 revision 的版本号（`v1.n` 的 n）。
   * 由父组件统一取 `revisions[0].version_no`（列表已按 `status:'approved'` 过滤）；
   * **无 approved revision → `null`** → `formatSnapshotVersion` 显示「待分配」。
   * 三层共用同一个值。
   */
  revisionVersionNo: number | null | undefined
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
  field,
  annotations,
}: {
  value: string
  testId: string
  /** 字段短名，用于拼分点容器的 testid。 */
  slug: string
  /** 后端字段名（`field_name`），用于拼 provenance testid。 */
  field: string
  /** 19 期 T311：该字段的行级来源标注；无 provenance 时为 undefined。 */
  annotations?: Record<string, ProvenanceLineAnnotation>
}) {
  return (
    <StructuredPointList
      value={value}
      testId={testId}
      slug={slug}
      field={field}
      annotations={annotations}
    />
  )
}

/** 结构化字段的 label 与 testid 后缀。
 *
 * **与后端 `app/incremental/context.py` 的 `STRUCTURED_LABELS` 保持一致**——
 * 同一套展示名，前端详情面板与模型 prompt 里说的是同一种东西。
 *
 * 17 期（17-14）：新增「功能描述」「接口信息」两行，**顺序按字段分工口径**：
 * 功能描述 → 界面元素 → 约束条件 → 接口信息 → 预期结果。
 * 既有 testid（ui-elements / constraints / expected-results）**零改名**。
 */
const STRUCTURED_META = [
  {
    key: 'function_desc',
    label: '功能描述',
    testId: 'baseline-detail-function-desc',
    slug: 'function-desc',
  },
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
    key: 'api_info',
    label: '接口信息',
    testId: 'baseline-detail-api-info',
    slug: 'api-info',
  },
  {
    key: 'expected_results',
    label: '预期结果',
    testId: 'baseline-detail-expected-results',
    slug: 'expected-results',
  },
] as const

/** 三层公共字段（17-14：模块 / 功能 / 功能点共用同一套公共行）。 */
interface CommonDetailFields {
  function_desc: string | null
  ui_elements: string | null
  constraints: string | null
  api_info: string | null
  expected_results: string | null
  description: string | null
  label_types?: LabelType[]
  status: string
  created_at: string
  source_type: string
}

/** 三层公共行（顺序固定，spec §6.2）：
 * 功能描述 → 界面元素 → 约束条件 → 接口信息 → 预期结果 → 补充说明
 * → 基线版本 → 标签 → 状态 → 创建时间 → 来源类型。
 *
 * 结构化字段**值为空则整行不显示**（与既有口径一致）；
 * 「补充说明」固定显示（空值展示「未填写描述」，既有 e2e 依赖 `baseline-detail-description`）。
 */
function commonItems(
  entity: CommonDetailFields,
  revisionVersionNo: number | null | undefined,
  provenanceByField: ProvenanceByField,
): DescriptionsItemType[] {
  const items: DescriptionsItemType[] = []
  for (const meta of STRUCTURED_META) {
    const value = entity[meta.key]
    if (!value) continue
    // 19 期 T313a（AC-528 / D8）：字段**有 provenance** → 标签旁标「已回写」；
    // 无 provenance（推导 / 人工 / 存量）不标、不显示「未知来源」。
    const writtenBack = Boolean(provenanceByField[meta.key])
    items.push({
      key: meta.key,
      label: writtenBack ? (
        <span style={{ whiteSpace: 'nowrap' }}>
          {meta.label}
          <Tag
            color="success"
            style={{ marginInlineEnd: 0, marginInlineStart: 4 }}
            data-testid={`baseline-detail-written-back-${meta.key}`}
          >
            已回写
          </Tag>
        </span>
      ) : (
        meta.label
      ),
      children: (
        <StructuredText
          value={value}
          testId={meta.testId}
          slug={meta.slug}
          field={meta.key}
          annotations={provenanceByField[meta.key]}
        />
      ),
    })
  }
  // 补充说明（整行）：奇偶补齐，避免 antd Descriptions 的 span 行错位告警
  if (items.length % 2 === 1) {
    items[items.length - 1] = { ...items[items.length - 1], span: 2 }
  }
  items.push({
    key: 'desc',
    label: '补充说明',
    span: 2,
    children: <DescriptionText description={entity.description} />,
  })
  items.push(
    {
      key: 'revision',
      label: '基线版本',
      children: (
        <span data-testid="baseline-detail-revision-version">
          {formatSnapshotVersion(revisionVersionNo)}
        </span>
      ),
    },
    { key: 'labels', label: '标签', children: <LabelTags types={entity.label_types ?? []} /> },
    { key: 'status', label: '状态', children: statusText(entity.status) },
    {
      key: 'created',
      label: '创建时间',
      children: new Date(entity.created_at).toLocaleString(),
    },
    {
      key: 'source',
      label: '来源类型',
      children: SOURCE_TYPE_LABELS[entity.source_type] ?? entity.source_type,
    },
  )
  return items
}

/**
 * 树节点上的描述摘要 —— **12.8 期 T164 已删除**。
 *
 * 用户 2026-12-01 要求「树上不要显示 description 或长摘要文字，保持绝对清爽，
 * 看详情去右侧面板」。摘要组件连同它的 testid `baseline-node-desc-*` 一起下线，
 * 节点定位改用 `baseline-node-{type}-{id}`（见 `baselineTreeNodes.tsx`）。
 */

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

/** 模块详情：公共行 + 层级专属行（功能数 / 排序）。 */
function moduleItems(
  module: BaselineModule,
  revisionVersionNo: number | null | undefined,
  provenanceByField: ProvenanceByField,
): DescriptionsItemType[] {
  const items = commonItems(module, revisionVersionNo, provenanceByField)
  items.push(
    { key: 'count', label: '功能数', children: module.function_count },
    { key: 'sort', label: '排序', children: module.sort_order },
  )
  return items
}

/**
 * 功能的来源追溯块（层级专属，公共行里的「来源类型」已由 `commonItems` 统一）。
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
  const items: DescriptionsItemType[] = []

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

/** 功能详情：公共行 + 层级专属行（所属模块 / 来自模块 + 来源追溯）。 */
function functionItems(
  fn: BaselineFunction,
  documentNames: Record<number, string>,
  movedFromName: string | undefined,
  revisionVersionNo: number | null | undefined,
  provenanceByField: ProvenanceByField,
): DescriptionsItemType[] {
  const items = commonItems(fn, revisionVersionNo, provenanceByField)
  items.push({ key: 'module', label: '所属模块', children: fn.module_name })
  if (movedFromName) {
    items.push({ key: 'moved', label: '来自模块', children: movedFromName })
  }
  items.push(...functionSourceItems(fn, documentNames))
  return items
}

/** 功能点详情：公共行 + 层级专属行（所属功能）。 */
function pointItems(
  point: BaselineFeaturePoint,
  functionName: string | undefined,
  revisionVersionNo: number | null | undefined,
  provenanceByField: ProvenanceByField,
): DescriptionsItemType[] {
  const items = commonItems(point, revisionVersionNo, provenanceByField)
  items.push({ key: 'function', label: '所属功能', children: functionName ?? '—' })
  return items
}

export default function BaselineDetailPanel({
  selected,
  documentNames,
  revisionVersionNo,
}: Props) {
  // ---- 19 期 T311 · 字段级来源（AC-525）----
  // 选中 function / feature_point 时查 `field-provenance`（模块层没有 provenance）。
  // `projectId` 取自路由 `/projects/:id`（本面板只在该路由下渲染，不改 props 契约）。
  const routeParams = useParams()
  const projectId = Number(routeParams.id)
  const targetType: 'function' | 'feature_point' | null =
    selected === null || selected.kind === 'module'
      ? null
      : selected.kind === 'function'
        ? 'function'
        : 'feature_point'
  const targetId =
    selected === null || selected.kind === 'module'
      ? null
      : selected.kind === 'function'
        ? selected.fn.id
        : selected.point.id
  const targetKey =
    targetType !== null && targetId !== null
      ? `${targetType}:${targetId}`
      : null
  /** 已取回的 provenance —— 按目标键存，切换实体时旧数据不会闪到新实体上。 */
  const [provenanceState, setProvenanceState] = useState<{
    key: string
    rows: FieldProvenance[]
  } | null>(null)

  useEffect(() => {
    if (!projectId || targetType === null || targetId === null) return
    let cancelled = false
    const key = `${targetType}:${targetId}`
    fetchFieldProvenance(projectId, targetType, targetId)
      .then((rows) => {
        if (!cancelled) setProvenanceState({ key, rows })
      })
      .catch(() => {
        // 读失败不阻断详情展示：按「无 provenance」处理（不显示来源标）
        if (!cancelled) setProvenanceState({ key, rows: [] })
      })
    return () => {
      cancelled = true
    }
  }, [projectId, targetType, targetId])

  /**
   * 回写 provenance 的文档 id → 文档名（本地补查）。
   *
   * 父组件的 `documentNames` 只在「存在文档推导来源」时才拉
   * （手工建的功能 + 回写 provenance 的组合下它是空的）——
   * 这里按 provenance 里实际出现的 `source_document_id` 补查一次，
   * 查不到就不显示文档名（**不显示裸 id、不显示「未知文档」**）。
   */
  const [provenanceDocNames, setProvenanceDocNames] = useState<
    Record<number, string>
  >({})

  useEffect(() => {
    if (provenanceState === null || !projectId) return
    const missing = provenanceState.rows.some(
      (row) =>
        row.source_document_id !== null &&
        documentNames[row.source_document_id] === undefined,
    )
    if (!missing) return
    let cancelled = false
    listDocuments(projectId)
      .then((docs) => {
        if (cancelled) return
        const resolved: Record<number, string> = {}
        for (const doc of docs) resolved[doc.id] = doc.name
        setProvenanceDocNames(resolved)
      })
      .catch(() => undefined)
    return () => {
      cancelled = true
    }
  }, [provenanceState, documentNames, projectId])

  const provenanceByField = useMemo<ProvenanceByField>(() => {
    const out: ProvenanceByField = {}
    if (provenanceState === null || provenanceState.key !== targetKey) return out
    const docNames = { ...documentNames, ...provenanceDocNames }
    for (const row of provenanceState.rows) {
      // 19 期只写回写来源；推导 / 人工不写行级 provenance（沿用实体级来源气泡）
      if (row.source_type !== 'incremental_writeback') continue
      const lines = String(row.content_fragment ?? '')
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter((line) => line.length > 0)
      if (!lines.length) continue
      const annotation: ProvenanceLineAnnotation = {
        documentName:
          row.source_document_id !== null
            ? (docNames[row.source_document_id] ?? null)
            : null,
        analysisId: row.source_analysis_id,
        writtenAt: row.written_at,
      }
      const bucket = (out[row.field_name] ??= {})
      for (const line of lines) bucket[line] = annotation
    }
    return out
  }, [provenanceState, targetKey, documentNames, provenanceDocNames])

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
    items = moduleItems(selected.module, revisionVersionNo, provenanceByField)
    traceFields = pickSourceTrace(selected.module)
  } else if (selected.kind === 'function') {
    title = selected.fn.name
    items = functionItems(
      selected.fn,
      documentNames,
      selected.movedFromName,
      revisionVersionNo,
      provenanceByField,
    )
    traceFields = pickSourceTrace(selected.fn)
  } else {
    title = selected.point.name
    items = pointItems(
      selected.point,
      selected.functionName,
      revisionVersionNo,
      provenanceByField,
    )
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
