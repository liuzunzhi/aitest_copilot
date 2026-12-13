import { Tag } from 'antd'

/**
 * 章节引用图的标签映射（**12.5 期章节引用图专用**）。
 *
 * **15 期 T244 旧轨退役时清理过一轮**：本文件原先还兼管增量分析旧轨的
 * 一堆映射表（分析状态 / 第二遍状态 / 实体标签 / 冲突 / 波及种子 / 波及实体 /
 * 路径强度 / 草稿来源与状态 / 丢弃码 / 目标类型），删掉旧轨组件后**全部零消费方**，
 * 已一并删除（见 `specs/15-incremental-analysis-refactor/tasks.md` §6 偏差 #56）。
 *
 * **保留本文件的原因**：章节引用图（12.5 期）的标签组件与审计文案
 * 仍要翻成中文——它与增量分析旧轨**无关**，不能跟着一起删。
 *
 * **消费方**：`ChapterLinkTable.tsx` / `ChapterLinkDetailModal.tsx`。
 */

/** 引用边的类型。 */
export const LINK_TYPE_META: Record<string, { label: string; color: string }> = {
  references: { label: '引用', color: 'blue' },
  depends_on: { label: '依赖', color: 'purple' },
  mentions_entity: { label: '提及实体', color: 'default' },
}

/** 引用边的来源。`ai` 是 12 期新增的 AI 分析产出。 */
export const LINK_SOURCE_META: Record<string, { label: string; color: string }> = {
  rule: { label: '规则', color: 'default' },
  manual: { label: '人工', color: 'green' },
  ai: { label: 'AI', color: 'cyan' },
}

/**
 * 引用边的生命周期（12.5 期）。
 *
 * **与 `source` 是两个正交维度**：`source` 说「谁产生的」，
 * `status` 说「人认可了没」。只有 AI 产出的边会是 `pending`。
 */
export const LINK_STATUS_META: Record<string, { label: string; color: string }> = {
  pending: { label: '待评审', color: 'orange' },
  approved: { label: '已生效', color: 'success' },
  // 14 期 T213：软作废。行仍在表里（历史痕迹），但不再是有效引用关系。
  // 用灰色——它不是错误，也不是待办，只是一条「已结束」的记录。
  voided: { label: '已作废', color: 'default' },
}

/**
 * 审计动作 → 中文（14 期 T215 修改记录区）。
 *
 * **`.delete` 是旧 action 名**：14 期起删除语义变成「软作废」，
 * 但审计 action 名沿用旧的（既有审计统计口径零变化），
 * 所以这里也照旧翻成「作废」，不能翻成「删除」——
 * 用户看到「删除」会以为行没了，实际行还在。
 */
export const LINK_AUDIT_ACTION_META: Record<string, string> = {
  'document.chapter_link.create': '创建',
  'document.chapter_link.approve': '采纳',
  'document.chapter_link.update': '编辑类型',
  'document.chapter_link.delete': '作废',
  'document.chapter_link.analyze': 'AI 分析',
}

/** 引用类型标签。 */
export function linkTypeTag(linkType: string) {
  const meta = LINK_TYPE_META[linkType] ?? { label: linkType, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/**
 * 来源标签。**必须用映射表，不能用三元表达式**——
 * 三元表达式会把新增的 `ai` 误显示成「人工」（12 期新增 `source='ai'` 时踩过）。
 */
export function linkSourceTag(source: string) {
  const meta = LINK_SOURCE_META[source] ?? { label: source, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/** 生命周期标签：待评审 / 已生效。同样走映射表，不用三元表达式。 */
export function linkStatusTag(status: string) {
  const meta = LINK_STATUS_META[status] ?? { label: status, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}
