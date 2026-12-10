import { Tag } from 'antd'

import type { IncrementalAnalysis } from '../api'

/** 模板下拉已改为动态拉取（T87），这里只保留历史记录缺名字时的兜底文案。 */
export const TEMPLATE_LABEL = '增量分析·第一遍·章节局部'
export const GRANULARITY_LABEL = '按章节（chapter）'

export const STATUS_META: Record<string, { label: string; color: string }> = {
  pending: { label: '排队中', color: 'default' },
  running: { label: '执行中', color: 'processing' },
  succeeded: { label: '成功', color: 'success' },
  // 12.10 期 T181.5：部分成功——已有结论有效，只是有章节没跑成。
  // 用 warning 色，不用 error：它不是失败，不该红字吓用户。
  partial: { label: '部分成功', color: 'warning' },
  failed: { label: '失败', color: 'error' },
}

/** 第二遍状态：`null` 表示「未执行」，不是失败。 */
export const SECOND_PASS_STATUS_META: Record<string, { label: string; color: string }> = {
  running: { label: '执行中', color: 'processing' },
  succeeded: { label: '成功', color: 'success' },
  failed: { label: '失败', color: 'error' },
}

export const LABEL_META: Record<string, { label: string; color: string }> = {
  changed: { label: '变更', color: 'orange' },
  affected: { label: '受影响', color: 'blue' },
  unchanged: { label: '未变更', color: 'default' },
  new: { label: '新增', color: 'green' },
}

export const TARGET_LABELS: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
}

export const CONFLICT_TYPE_META: Record<string, { label: string; color: string }> = {
  conflict: { label: '证据冲突', color: 'orange' },
  possible_impact: { label: '可能连带', color: 'purple' },
  new: { label: '新增', color: 'green' },
}

export const CONFLICT_STATUS_META: Record<string, { label: string; color: string }> = {
  pending: { label: '待裁决', color: 'default' },
  confirmed: { label: '已确认', color: 'success' },
  rejected: { label: '已驳回', color: 'default' },
}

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

/** 丢弃标识 → 中文（只出现在 stats.discarded，不会作为 HTTP 错误码）。 */
export const DISCARD_LABELS: Record<string, string> = {
  INCREMENTAL_TARGET_OUT_OF_BASELINE: '目标不在基线内',
  INCREMENTAL_LABEL_NEW_DROPPED: '第一遍返回「新增」',
  // 12.10 期：落库前的三条防呆（engine._guard_code）
  INCREMENTAL_MATCH_UNRELATED: '与本章无关 / 没提到该目标',
  INCREMENTAL_MATCH_EVIDENCE_INVALID: '引文与章节原文对不上',
}

/**
 * 【目标】列的展示文案（12.10 期）。
 *
 * **有名字就显示名字，ID 只进 `title` tooltip**——用户明确要求「不许显示裸 ID」，
 * 但排障 / 测试还需要能拿到 id，所以不彻底删掉。
 * 名字为空（目标已被删除）时回退成 `功能 #10096`，不退化成空白。
 */
export function targetLabel(
  targetType: string,
  targetId: number,
  targetName?: string | null,
) {
  const label = TARGET_LABELS[targetType] ?? targetType
  return targetName ? `${label} · ${targetName}` : `${label} #${targetId}`
}

export function statusTag(status: IncrementalAnalysis['status'] | string) {
  const meta = STATUS_META[status] ?? { label: status, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/**
 * 实体标签的 Tag。
 *
 * **13.5 期 T206 加了可选 `tagProps`**：章节树节点要在标签上挂
 * `data-testid` 与 `aria-label`，但**不能**在调用处再套一层 `<Tag>`
 * ——那会渲染成「Tag 套 Tag」，样式与 DOM 都多一层。
 * 可选参数保证既有 5 处调用点**零改动**。
 */
export function labelTag(
  labelType: string,
  tagProps?: { 'data-testid'?: string; 'aria-label'?: string },
) {
  const meta = LABEL_META[labelType] ?? { label: labelType, color: 'default' }
  return (
    <Tag color={meta.color} {...tagProps}>
      {meta.label}
    </Tag>
  )
}

export function secondPassStatusTag(status: string | null | undefined) {
  if (!status) return <Tag color="default">未执行</Tag>
  const meta = SECOND_PASS_STATUS_META[status] ?? { label: status, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

export function conflictTypeTag(conflictType: string) {
  const meta = CONFLICT_TYPE_META[conflictType] ?? { label: conflictType, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

export function conflictStatusTag(status: string) {
  const meta = CONFLICT_STATUS_META[status] ?? { label: status, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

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

/* ------------------------------------ 变更波及分析（13 期） */

/**
 * 种子来源（13 期）。
 *
 * `manual` 是用户手动勾选的章节——它在优先级里最高（`manual` > `draft` >
 * `analysis` > `history`），所以颜色给得最醒目。
 */
export const IMPACT_SEED_SOURCE_META: Record<string, { label: string; color: string }> = {
  analysis: { label: '变更源', color: 'orange' },
  draft: { label: '新增草稿', color: 'green' },
  manual: { label: '手动补充', color: 'purple' },
  history: { label: '历史合并', color: 'default' },
}

/**
 * 种子来源角标（13.5 期 T206，章节树节点用）。
 *
 * **与 `IMPACT_SEED_SOURCE_META` 的区别**：那套是「通道名」（变更源 / 新增草稿），
 * 给标签墙用；这套是「**人工干预 vs 自动分析**」的角标，给章节树节点用——
 * 用户在树上要一眼分出「这一章是我手动勾的」还是「AI 认出来的」。
 *
 * **配色口径**：`manual` 给紫色（最醒目，人工干预要突出）；`analysis` 给默认色
 * （AI 识别是常态，不该抢戏）；`draft` 绿色；`history` 灰色。
 */
export const IMPACT_SEED_BADGE_META: Record<string, { label: string; color: string }> = {
  analysis: { label: 'AI 识别', color: 'default' },
  draft: { label: '新增草稿', color: 'green' },
  manual: { label: '手动补充', color: 'purple' },
  history: { label: '历史合并', color: 'default' },
}

/**
 * 实体映射通道（13 期）。
 *
 * `fallback` 是「归属兜底通道」——实体不是这轮分析认定的，只是它的
 * `source_chapter_id` 落在被波及的章节里。标签恒为「未变更」，
 * **默认不勾选**（用户要知道图谱带出了什么，但不该纳入评审范围）。
 *
 * `diffusion` 是**渠道 C**（14 期 T221-3 / D7）：实体归属**被路径命中**的章节
 * ——本章自身没有变更，是被上游章节经引用图传导过来的，标签 `affected`。
 * **这批是产出阶段自动打标的来源**（`apply_stats.diffusion_count` 统计的就是它），
 * 所以配色与 `fallback` 区分开——用户要一眼看出「哪些是自动打的」。
 */
export const IMPACT_ENTITY_SOURCE_META: Record<string, { label: string; color: string }> = {
  conclusions: { label: '结论通道', color: 'blue' },
  fallback: { label: '归属兜底通道', color: 'default' },
  diffusion: { label: '图谱扩散通道', color: 'cyan' },
}

/**
 * 路径置信度分档（13 期）。
 *
 * **阈值由后端算**（0.80 / 0.50），前端只渲染——避免前后端两套阈值漂移。
 */
export const STRENGTH_META: Record<string, { label: string; color: string }> = {
  strong: { label: '强', color: 'red' },
  medium: { label: '中', color: 'orange' },
  weak: { label: '弱', color: 'default' },
}

/** 草稿来源（13 期）。 */
export const NEW_DRAFT_SOURCE_META: Record<string, { label: string; color: string }> = {
  first_pass: { label: '第一遍识别', color: 'blue' },
  second_pass: { label: '第二遍识别', color: 'cyan' },
}

/** 草稿生命周期（13 期）。 */
export const NEW_DRAFT_STATUS_META: Record<string, { label: string; color: string }> = {
  pending: { label: '待处理', color: 'default' },
  adopted: { label: '已采纳', color: 'success' },
  skipped: { label: '已丢弃', color: 'default' },
}

/** 草稿实体类型（13 期）。 */
export const NEW_DRAFT_ENTITY_META: Record<string, { label: string; color: string }> = {
  function: { label: '功能', color: 'blue' },
  feature_point: { label: '功能点', color: 'cyan' },
  process_scenario: { label: '流程场景', color: 'purple' },
}

/** 强度标签（强 / 中 / 弱）。 */
export function strengthTag(strength: string) {
  const meta = STRENGTH_META[strength] ?? { label: strength, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/** 种子来源标签（变更源 / 新增草稿 / 手动补充 / 历史合并）。 */
export function impactSeedSourceTag(source: string) {
  const meta = IMPACT_SEED_SOURCE_META[source] ?? { label: source, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/**
 * 种子来源角标（13.5 期 T206）：「手动补充 / AI 识别 / 新增草稿 / 历史合并」。
 *
 * **与 `impactSeedSourceTag` 的区别**：那套给标签墙（通道名），
 * 这套给章节树节点（人工干预 vs 自动分析的区分）。
 */
export function impactSeedBadgeTag(source: string) {
  const meta = IMPACT_SEED_BADGE_META[source] ?? { label: source, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/** 实体通道标签（结论通道 / 归属兜底通道）。 */
export function impactEntitySourceTag(source: string) {
  const meta = IMPACT_ENTITY_SOURCE_META[source] ?? { label: source, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/** 草稿状态标签（待处理 / 已采纳 / 已丢弃）。 */
export function newDraftStatusTag(status: string) {
  const meta = NEW_DRAFT_STATUS_META[status] ?? { label: status, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}

/** 草稿实体类型标签（功能 / 功能点 / 流程场景）。 */
export function newDraftEntityTag(entityType: string) {
  const meta = NEW_DRAFT_ENTITY_META[entityType] ?? { label: entityType, color: 'default' }
  return <Tag color={meta.color}>{meta.label}</Tag>
}
