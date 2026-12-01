/**
 * 来源溯源的气泡文案（12.8 期）。
 *
 * 详情面板标题行右侧的【来源】按钮，悬浮时展示一句话讲清「这东西哪来的」。
 *
 * **为什么单独一个文件**：`BaselineDetailPanel.tsx` 已 418 行，
 * 文案模板与时间格式化属于**纯逻辑**，混进去会破 400 行阈值
 * （`specs/验证约定.md` §4.3）。本文件无 JSX、无 React 依赖。
 */

/** 来源追溯相关的那几个字段（三层实体都有，只是可能为空）。 */
export interface SourceTraceFields {
  source_type: string
  source_document_id: number | null
  source_method: string | null
  /** 实体自身的创建时间（ISO 字符串）。 */
  created_at: string
}

/**
 * 从实体上取出溯源字段。
 *
 * **为什么要有这个函数**：三层实体的字段并不齐——
 * `BaselineModule` 表上**根本没有**追溯列（只有 `source_type`），
 * 而功能 / 功能点有。抽出来后详情面板三个分支就是同一行代码，
 * 不用各写一遍「模块传 null、功能传真值」。
 */
export function pickSourceTrace(entity: {
  source_type: string
  source_document_id?: number | null
  source_method?: string | null
  created_at: string
}): SourceTraceFields {
  return {
    source_type: entity.source_type,
    source_document_id: entity.source_document_id ?? null,
    source_method: entity.source_method ?? null,
    created_at: entity.created_at,
  }
}

/**
 * 时间格式化：`MM-DD HH:mm`（对齐截图里的 `11-10 11:32`）。
 *
 * **为什么不用 `toLocaleString()`**：它受浏览器 locale 影响，
 * 同一份数据在不同环境下格式不同，e2e 断言会因此抖动。
 * 手工拼 + 两位补零，输出是确定的。
 */
export function formatTraceTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/**
 * 生成气泡文案。
 *
 * **判定顺序是两级：先 `source_method`，再 `source_type`。**
 *
 * ⚠️ **这里不能只判 `source_type`**：`source_type` 的取值只有
 * `manual` / `document_derived`（后端 CHECK 约束写死），
 * 而 `incremental_new` 是 **`source_method`** 的取值。
 * 照字面写 `switch (source_type)` 的那个分支是**死代码**——
 * 「增量分析补充」永远不会命中。
 *
 * | 判定 | 文案 |
 * |---|---|
 * | `source_method === 'incremental_new'` | 由《文档名》增量分析补充 · 时间 |
 * | `source_type === 'document_derived'` 或 `source_method === 'baseline_reverse'` | 由《文档名》文档推导生成 · 时间 |
 * | 其他（`manual` 或字段全空） | 手工添加 |
 *
 * **取不到文档名时不带书名号**（`由文档推导生成 · 时间`）——
 * 《未知文档》会被当成真有一份叫「未知文档」的需求；
 * 而**绝不显示内部 id**（`ui-internal-id-hiding` 准则）。
 */
export function buildSourceTooltip(
  entity: SourceTraceFields,
  documentNames: Record<number, string>,
): string {
  const method = entity.source_method
  const type = entity.source_type
  const documentName =
    entity.source_document_id !== null
      ? documentNames[entity.source_document_id]
      : undefined

  if (method === 'incremental_new') {
    const time = formatTraceTime(entity.created_at)
    return documentName
      ? `由《${documentName}》增量分析补充 · ${time}`
      : `由增量分析补充 · ${time}`
  }

  if (type === 'document_derived' || method === 'baseline_reverse') {
    const time = formatTraceTime(entity.created_at)
    return documentName
      ? `由《${documentName}》文档推导生成 · ${time}`
      : `由文档推导生成 · ${time}`
  }

  return '手工添加'
}
