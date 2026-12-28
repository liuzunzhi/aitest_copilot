import {
  Alert,
  Descriptions,
  Drawer,
  Space,
  Spin,
  Tag,
  Typography,
} from 'antd'
import { useEffect, useState } from 'react'

import { fetchMatchResult } from '../api'
import type {
  MatchCandidateSnapshotItem,
  MatchEntity,
  MatchEntityDetail,
  MatchHopConfidence,
} from '../api'
import { errorMessage } from '../api/client'
import {
  MATCH_CATEGORY_META,
  MATCH_DEGRADED_REASON_LABEL,
  MATCH_DIFF_UNAVAILABLE_LABEL,
  MATCH_ENTITY_TYPE_LABEL,
  MATCH_IMPACT_META,
  buildChapterChain,
  matchedTargetLabel,
  parseDiffExcerpt,
  splitGuardNotes,
} from './matchMeta'
import type { MatchDiffExcerpt, MatchDiffHunk } from './matchMeta'

interface Props {
  open: boolean
  projectId: number
  analysisId: number | null
  /** 当前查看的匹配行（列表接口已原样透传 reasons / diff_excerpt / graph_path）。 */
  row: MatchEntity | null
  /** 章节 id → 标题（由章节树拼；断链时降级 `章节 #id`）。 */
  chapterTitles: Record<number, string>
  onClose: () => void
}

/** 行级 hunk 的行首符号（`+` / `-` / 空格）。 */
const HUNK_PREFIX: Record<string, string> = {
  added: '+ ',
  removed: '- ',
  context: '  ',
}

/** hunk 的浅色底：只做行级标记，**不做字符级高亮**（spec §3.7）。 */
const HUNK_BACKGROUND: Record<string, string | undefined> = {
  added: '#f6ffed',
  removed: '#fff1f0',
  context: undefined,
}

function hunkTitle(hunk: MatchDiffHunk): string {
  if (hunk.kind === 'added') return `新增（第 ${hunk.new_start ?? '?'} 行起）`
  if (hunk.kind === 'removed') return `删除（原第 ${hunk.old_start ?? '?'} 行起）`
  return `上下文（第 ${hunk.new_start ?? '?'} 行起）`
}

/**
 * 证据段（抽屉 ②）：行级 hunks；降级 / 定位不到时**必须显示提示而非空白**（spec §3.7）。
 */
function EvidenceSection({ evidence }: { evidence: MatchDiffExcerpt | null }) {
  if (!evidence) {
    return (
      <Typography.Text type="secondary" data-testid="match-trace-evidence-empty">
        该行没有比对证据（新增类没有基线侧正文，或该实体未匹配到基线）
      </Typography.Text>
    )
  }

  const unavailable = evidence.diff_source === 'unavailable'
  const changedHunks = evidence.hunks.filter(
    (hunk) => hunk.kind === 'added' || hunk.kind === 'removed',
  )

  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      {evidence.degraded ? (
        <Alert
          type="warning"
          showIcon
          data-testid="match-trace-evidence-degraded"
          message={
            MATCH_DEGRADED_REASON_LABEL[evidence.degraded_reason ?? ''] ??
            '正文超长，已降级为段落比对'
          }
          description={`按段比对：新增 / 变更 ${evidence.added_count} 段，删除 ${evidence.removed_count} 段。降级只降低展示精度，判定结论不受影响。`}
        />
      ) : null}

      {unavailable ? (
        <Alert
          type="info"
          showIcon
          data-testid="match-trace-evidence-unavailable"
          message={
            MATCH_DIFF_UNAVAILABLE_LABEL[evidence.unavailable_reason ?? ''] ??
            '定位不到基线侧正文，本轮没有比对证据'
          }
        />
      ) : null}

      {evidence.hunks.map((hunk, index) => (
        <div
          key={`hunk-${index}`}
          data-testid={`match-trace-hunk-${index}`}
          style={{
            border: '1px solid #f0f0f0',
            borderRadius: 4,
            overflow: 'hidden',
          }}
        >
          <Typography.Text type="secondary" style={{ fontSize: 12, padding: '2px 8px' }}>
            {hunkTitle(hunk)}
          </Typography.Text>
          <div
            style={{
              fontFamily: 'monospace',
              fontSize: 12,
              lineHeight: '20px',
              maxHeight: 220,
              overflowY: 'auto',
              background: '#fafafa',
            }}
          >
            {(hunk.lines ?? []).map((line, lineIndex) => (
              <div
                key={lineIndex}
                style={{
                  background: HUNK_BACKGROUND[hunk.kind],
                  padding: '0 8px',
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-all',
                }}
              >
                {HUNK_PREFIX[hunk.kind] ?? '  '}
                {line || ' '}
              </div>
            ))}
          </div>
        </div>
      ))}

      {evidence.segments.map((segment, index) => (
        <div
          key={`segment-${index}`}
          data-testid={`match-trace-segment-${index}`}
          style={{ border: '1px solid #f0f0f0', borderRadius: 4, padding: 8 }}
        >
          <Tag color={segment.kind === 'removed' ? 'red' : 'green'}>
            {segment.kind === 'removed' ? '消失段' : segment.kind === 'added' ? '新增段' : '变更段'}
          </Tag>
          {segment.old_segment ? (
            <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', margin: '4px 0 0' }}>
              <Typography.Text type="secondary">基线：</Typography.Text>
              {segment.old_segment}
            </Typography.Paragraph>
          ) : null}
          {segment.new_segment ? (
            <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', margin: '4px 0 0' }}>
              <Typography.Text type="secondary">文档：</Typography.Text>
              {segment.new_segment}
            </Typography.Paragraph>
          ) : null}
        </div>
      ))}

      {!unavailable && !evidence.degraded && changedHunks.length === 0 ? (
        <Typography.Text type="secondary" data-testid="match-trace-evidence-identical">
          两段正文逐行相同，没有差异
        </Typography.Text>
      ) : null}
    </Space>
  )
}

/**
 * ③段的「需求侧原文」块（15.6 期 T263 · AC-440 / P0-2）。
 *
 * **命中行高亮只用 `hit_line_index`**（= 命中行在 `raw_context` **块内**的
 * 1-based 行号）——**不用** `context_lines.start` / `.end`：
 * 那是**原文**的窗口范围，与 `raw_context`（重组过的文本：表头被挪到最前、
 * 可能被长度截断）**不是同一个坐标系**（P0-1 / P0-2）。
 *
 * `hit_line_index` 为 `null`（定位不到）→ **不高亮**（不猜）。
 */
function RawContextBlock({
  rawContext,
  hitLineIndex,
}: {
  rawContext: string
  hitLineIndex: number | null
}) {
  if (!rawContext) {
    return (
      <Typography.Text type="secondary" data-testid="match-trace-context-empty">
        无上下文（该批次之前的结果）
      </Typography.Text>
    )
  }

  const lines = rawContext.split('\n')
  /** 块内行号是 1-based → 数组下标要减一；`null` / 越界都不高亮。 */
  const hitLine =
    hitLineIndex != null && hitLineIndex >= 1 && hitLineIndex <= lines.length
      ? hitLineIndex - 1
      : null

  return (
    <div
      data-testid="match-trace-context-raw"
      style={{
        fontFamily: 'monospace',
        fontSize: 12,
        lineHeight: '20px',
        background: '#fafafa',
        border: '1px solid #f0f0f0',
        borderRadius: 4,
        maxHeight: 220,
        overflowY: 'auto',
      }}
    >
      {lines.map((line, index) => (
        <div
          key={index}
          data-testid={
            index === hitLine ? 'match-trace-context-hit-line' : undefined
          }
          style={{
            background: index === hitLine ? '#fffbe6' : undefined,
            padding: '0 8px',
            whiteSpace: 'pre-wrap',
            wordBreak: 'break-all',
          }}
        >
          {line || ' '}
        </div>
      ))}
    </div>
  )
}

/** 候选清单 Tag 的未知类型兜底文案（18 期 T296 · AC-507 / R39）。 */
const CANDIDATE_UNKNOWN_TARGET_LABEL = '其他 · 未知实体'

/**
 * 候选清单一行 Tag 的中文可读名（18 期 T296 · AC-507）。
 *
 * 复用 `matchMeta.MATCH_ENTITY_TYPE_LABEL` 类型词典；**未知类型兜底只在本组件本地做**
 * （不改全局 `matchMeta.matchedTargetLabel`），固定显示「其他 · 未知实体」。
 */
function candidateTargetLabel(item: MatchCandidateSnapshotItem): string {
  const typeLabel = MATCH_ENTITY_TYPE_LABEL[item.target_type]
  if (!typeLabel) return CANDIDATE_UNKNOWN_TARGET_LABEL
  return `${typeLabel} · ${item.name || '未知实体'}`
}

/**
 * ③段的「模型这一轮看到的候选清单」（15.6 期 T263 · AC-445）。
 *
 * **默认折叠**——80 条全展开会把抽屉撑爆（性能 + 可读性双输）；
 * 展开后**命中的那条高亮**（`(target_type, target_id)` 与该行
 * `matched_target_*` 相同——**不按名字**，名字会重复）。
 *
 * **存量批次**（没有清单存档）→ 显示「本批无候选清单存档」**空态**，不报错。
 */
function CandidateSnapshotBlock({
  candidates,
  matchedTargetType,
  matchedTargetId,
}: {
  candidates: MatchCandidateSnapshotItem[]
  matchedTargetType: string | null
  matchedTargetId: number | null
}) {
  const [expanded, setExpanded] = useState(false)

  if (!candidates.length) {
    return (
      <Typography.Text type="secondary" data-testid="match-trace-candidates-empty">
        本批无候选清单存档
      </Typography.Text>
    )
  }

  const isHit = (item: MatchCandidateSnapshotItem) =>
    matchedTargetType != null &&
    matchedTargetId != null &&
    item.target_type === matchedTargetType &&
    item.target_id === matchedTargetId

  return (
    <Space direction="vertical" size={8} style={{ width: '100%' }}>
      <Typography.Link
        data-testid="match-trace-candidates-toggle"
        onClick={() => setExpanded((value) => !value)}
      >
        {`模型这一轮看到的候选清单（${candidates.length} 条）· ${expanded ? '收起' : '展开'}`}
      </Typography.Link>
      <Typography.Text
        type="secondary"
        style={{ fontSize: 12 }}
        data-testid="match-trace-candidate-count"
      >
        {`共 ${candidates.length} 条`}
      </Typography.Text>
      {expanded ? (
        <div
          data-testid="match-trace-candidates-list"
          style={{
            maxHeight: 260,
            overflowY: 'auto',
            border: '1px solid #f0f0f0',
            borderRadius: 4,
          }}
        >
          {candidates.map((item) => (
            <div
              key={`${item.target_type}-${item.target_id}`}
              data-testid={`match-trace-candidate-${item.target_type}-${item.target_id}`}
              style={{
                padding: '4px 8px',
                background: isHit(item) ? '#f6ffed' : undefined,
                borderBottom: '1px solid #fafafa',
              }}
            >
              <Space size={4} wrap>
                <Tag color="geekblue">
                  {candidateTargetLabel(item)}
                </Tag>
                {item.description ? (
                  <Typography.Text type="secondary">
                    {item.description}
                  </Typography.Text>
                ) : null}
                {isHit(item) ? (
                  <Tag color="green" data-testid="match-trace-candidate-hit">
                    命中
                  </Tag>
                ) : null}
              </Space>
              <Typography.Text
                type="secondary"
                style={{ fontSize: 12, display: 'block', marginTop: 2 }}
              >
                {[
                  item.function_name ? `所属功能：${item.function_name}` : '',
                  item.module_name ? `所属模块：${item.module_name}` : '',
                  item.source_chapter ? `溯源章节：${item.source_chapter}` : '',
                  `入口类：${item.is_entry ? '是' : '否'}`,
                  `运维侧词：${item.is_ops_side ? '是' : '否'}`,
                ]
                  .filter(Boolean)
                  .join('；')}
              </Typography.Text>
            </div>
          ))}
        </div>
      ) : null}
    </Space>
  )
}

/**
 * ④段「传导链路」的逐跳置信度（15.6 期 T264 · AC-446）。
 *
 * **两条阈值不许混**（spec §6.4 / D3b）：
 * - `low_confidence_threshold`（0.70）= **行级**置信度 → 主表「⚠ 待人工确认」；
 * - `path_confidence_threshold`（闸②）= **路径**置信度 → 这里某跳标红。
 *
 * **阈值由后端下发**（前端零硬编码）：下游 = 配置值或 `None`、上游 = `0.50`。
 * **`None` 时一律不标红**——「没设阈值」不是「设成 0」（标红全部）。
 *
 * **逐跳明细与链逐位对应**（AC-442）：`hop_confidence[i].chapter_id == chain[i].id`。
 * 长度对不上（存量行 / 脏数据）→ **只按能对上的那几跳渲染**，不猜。
 */
function PathChainSection({
  chain,
  hopConfidence,
  pathConfidenceThreshold,
}: {
  chain: ReturnType<typeof buildChapterChain>
  hopConfidence: MatchHopConfidence[] | null
  pathConfidenceThreshold: number | null
}) {
  if (!chain.length) {
    return (
      <Typography.Text type="secondary">
        没有经过图扩散（分析根直接命中）
      </Typography.Text>
    )
  }

  /** 按**位置**取逐跳置信度（与链逐位对应，AC-442）。 */
  const confidenceAt = (index: number): number | null => {
    const item = hopConfidence?.[index]
    if (!item) return null
    // **章节 id 对不上就不取**——位置对不上说明数据错位，宁可不给也不给错的。
    if (item.chapter_id !== chain[index]?.id) return null
    return item.confidence
  }

  return (
    <Space wrap size={6}>
      {chain.map((hop, index) => {
        const confidence = confidenceAt(index)
        /**
         * **低于阈值才标红**——阈值 `None`（没设阈值）→ **一律不标红**。
         * 判据是**严格小于**（与引擎侧闸② 的 `>=` 过滤口径一致：
         * 恰好等于阈值的路径**会被保留** → 不该标红）。
         */
        const isLow =
          confidence != null &&
          pathConfidenceThreshold != null &&
          confidence < pathConfidenceThreshold
        return (
          <span
            key={`${hop.id}-${index}`}
            data-testid={`match-trace-hop-${index}`}
            title={`章节 #${hop.id}`}
          >
            <Tag color={hop.fallback ? 'default' : 'blue'}>
              {index === 0 ? '起点' : `第 ${index} 跳`}
            </Tag>
            {hop.title}
            {confidence != null ? (
              <Typography.Text
                data-testid={`match-trace-hop-confidence-${index}`}
                className={isLow ? 'match-trace-hop-low' : undefined}
                style={
                  isLow
                    ? { color: '#cf1322', marginLeft: 4, fontWeight: 600 }
                    : { marginLeft: 4 }
                }
              >
                {confidence.toFixed(2)}
              </Typography.Text>
            ) : null}
            {index < chain.length - 1 ? (
              <Typography.Text type="secondary" style={{ margin: '0 4px' }}>
                →
              </Typography.Text>
            ) : null}
          </span>
        )
      })}
    </Space>
  )
}

/**
 * 详情抽屉四段（15 期 T240 · AC-396 / AC-397）。
 *
 * **四段全部平铺、不折叠**（spec §3.2）：① 判定摘要（`summary`）/ ② 证据
 * （`evidence`，降级与定位不到都给提示）/ ③ 上下文（`context`）/ ④ 传导链路
 * （`path`，断链降级 `章节 #id`）。
 *
 * **数据来源**：打开时拉 `GET /match-results/{id}`（比列表多给锚定版本）；
 * 拉取失败时**回退列表行**并显式提示——列表行本就带 reasons / diff_excerpt /
 * graph_path，不会白屏。
 */
export default function MatchTraceDrawer({
  open,
  projectId,
  analysisId,
  row,
  chapterTitles,
  onClose,
}: Props) {
  // 父组件按行 `key` 重挂载；这里不在 effect 里同步重置 state（避免 lint 警告）。
  const [detail, setDetail] = useState<MatchEntityDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    if (!open || !row || analysisId == null) return
    let cancelled = false
    void (async () => {
      try {
        const payload = await fetchMatchResult(projectId, analysisId, row.id)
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
  }, [open, row, projectId, analysisId])

  const data = detail ?? row
  /** 锚定信息只有详情接口带；回退列表行时为 `undefined`（用 `Partial` 表达）。 */
  const meta: Partial<MatchEntityDetail> = detail ?? row ?? {}
  const evidence = data ? parseDiffExcerpt(data.diff_excerpt) : null
  const guardNotes = data ? splitGuardNotes(data.guard_note) : []
  const chain = data ? buildChapterChain(data.graph_path, chapterTitles) : []
  const chapterTitle =
    data && chapterTitles[data.root_chapter_id]
      ? chapterTitles[data.root_chapter_id]
      : data
        ? `章节 #${data.root_chapter_id}`
        : '—'

  return (
    <Drawer
      title={data ? `判定详情 · ${data.entity_name}` : '判定详情'}
      width={920}
      open={open}
      onClose={onClose}
      data-testid="match-trace-drawer"
    >
      {data ? (
        <Spin spinning={loading}>
          <Space direction="vertical" size={20} style={{ width: '100%' }}>
            {loadError ? (
              <Alert
                type="warning"
                showIcon
                data-testid="match-trace-load-error"
                message={`详情加载失败：${loadError}（以下为列表中的摘要）`}
              />
            ) : null}

            {/* ① 判定摘要 */}
            <div data-testid="match-trace-section-summary">
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                ① 判定摘要
              </Typography.Title>
              <Descriptions size="small" column={2} bordered>
                <Descriptions.Item label="需求实体">
                  <Space size={4}>
                    <Tag color="geekblue">
                      {MATCH_ENTITY_TYPE_LABEL[data.entity_type] ?? data.entity_type}
                    </Tag>
                    {data.entity_name}
                  </Space>
                </Descriptions.Item>
                <Descriptions.Item label="匹配类别">
                  <Tag color={MATCH_CATEGORY_META[data.category]?.color ?? 'default'}>
                    {MATCH_CATEGORY_META[data.category]?.label ?? data.category}
                  </Tag>
                </Descriptions.Item>
                <Descriptions.Item label="影响等级">
                  <Tag color={MATCH_IMPACT_META[data.impact_level]?.color ?? 'default'}>
                    {MATCH_IMPACT_META[data.impact_level]?.label ?? data.impact_level}
                  </Tag>
                </Descriptions.Item>
                <Descriptions.Item label="置信度">
                  <Space size={4}>
                    {data.confidence.toFixed(2)}
                    {data.low_confidence ? <Tag color="warning">待人工确认</Tag> : null}
                  </Space>
                </Descriptions.Item>
                <Descriptions.Item label="匹配到的基线" span={2}>
                  {matchedTargetLabel(
                    data.matched_target_type,
                    data.matched_target_id,
                    data.matched_target_name,
                  )}
                </Descriptions.Item>
              </Descriptions>

              <Typography.Title level={5}>模型判定理由</Typography.Title>
              {data.reasons.length ? (
                data.reasons.map((reason, index) => (
                  <Typography.Paragraph
                    key={`reason-${index}`}
                    style={{ whiteSpace: 'pre-wrap', marginBottom: 6 }}
                  >
                    {reason}
                  </Typography.Paragraph>
                ))
              ) : (
                <Typography.Text type="secondary">模型没有给出理由</Typography.Text>
              )}

              <Typography.Title level={5}>护栏留痕（改判 / 提示 / 剔除）</Typography.Title>
              {guardNotes.length ? (
                guardNotes.map((note) => (
                  <Typography.Paragraph
                    key={note.code}
                    data-testid={`match-trace-guard-${note.code}`}
                    style={{ marginBottom: 4 }}
                  >
                    <Tag color="purple">留痕</Tag>
                    {note.label}
                  </Typography.Paragraph>
                ))
              ) : (
                <Typography.Text type="secondary">无护栏留痕</Typography.Text>
              )}
            </div>

            {/* ② 证据 */}
            <div data-testid="match-trace-section-evidence">
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                ② 证据（变更前后对比）
              </Typography.Title>
              <EvidenceSection evidence={evidence} />
            </div>

            {/* ③ 上下文（15.6 期 T263：需求侧原文 + 候选清单）*/}
            <div data-testid="match-trace-section-context">
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                ③ 上下文
              </Typography.Title>
              <Descriptions size="small" column={1} bordered>
                <Descriptions.Item label="需求章节">{chapterTitle}</Descriptions.Item>
                <Descriptions.Item label="匹配到的基线">
                  {matchedTargetLabel(
                    data.matched_target_type,
                    data.matched_target_id,
                    data.matched_target_name,
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="本轮锚定">
                  {`《${meta.document_name ?? '—'}》V${meta.document_version_no ?? '—'} ⟷ 基线 ${meta.baseline_revision_version ?? '—'}`}
                </Descriptions.Item>
              </Descriptions>
              {evidence?.summary ? (
                <Typography.Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
                  <Typography.Text type="secondary">章节比对摘要：</Typography.Text>
                  {evidence.summary}
                </Typography.Paragraph>
              ) : null}

              <Typography.Title level={5}>需求侧原文</Typography.Title>
              <RawContextBlock
                rawContext={meta.raw_context ?? ''}
                hitLineIndex={meta.hit_line_index ?? null}
              />

              <Typography.Title level={5}>候选清单</Typography.Title>
              <CandidateSnapshotBlock
                candidates={meta.candidate_snapshot ?? []}
                matchedTargetType={data.matched_target_type}
                matchedTargetId={data.matched_target_id}
              />
            </div>

            {/* ④ 传导链路（15.6 期 T264：逐跳置信度 + 低于闸② 标红）*/}
            <div data-testid="match-trace-section-path">
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                ④ 传导链路
              </Typography.Title>
              <PathChainSection
                chain={chain}
                hopConfidence={meta.hop_confidence ?? null}
                pathConfidenceThreshold={meta.path_confidence_threshold ?? null}
              />
            </div>
          </Space>
        </Spin>
      ) : null}
    </Drawer>
  )
}
