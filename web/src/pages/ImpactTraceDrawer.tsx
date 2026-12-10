import { Descriptions, Drawer, Empty, Space, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useMemo } from 'react'

import type { ImpactEntity, ImpactPath } from '../api'
import {
  impactEntitySourceTag,
  labelTag,
  linkSourceTag,
  linkTypeTag,
  strengthTag,
  targetLabel,
} from './incrementalMeta'

interface Props {
  open: boolean
  /** 当前查看的实体；`null` 时抽屉不渲染内容。 */
  entity: ImpactEntity | null
  /** 扫描结果的路径全集（面板已经持有，不额外请求）。 */
  paths: ImpactPath[]
  /** 章节 id → 标题（`buildTitleMap` 的结果）；查不到时降级成「章节 #id」。 */
  titleMap?: Map<number, string>
  onClose: () => void
}

/**
 * 「基线原有内容」四段的显示顺序与中文名。
 *
 * **与 `ImpactEntityTable` 同一口径**（AC-331）：先看是什么 → 看界面 → 看限制 → 看预期。
 * 空段**不显示**——显示「未填写」会让用户误以为「这个功能没有约束」。
 */
const BASELINE_FIELD_LABELS: { key: keyof NonNullable<ImpactEntity['baseline_content']>; label: string }[] = [
  { key: 'description', label: '功能描述' },
  { key: 'ui_elements', label: 'UI 元素' },
  { key: 'constraints', label: '约束条件' },
  { key: 'expected_results', label: '预期结果' },
]

/**
 * 章节 id → 可读标题（查不到才降级 `章节 #id`）。
 *
 * 裸 id 不作主文案（12.10 期起的「不许显示裸 ID」口径），但排障要能拿到——
 * 所以调用方仍会把原始 id 放进 tooltip。
 */
function chapterTitle(id: number, titleMap?: Map<number, string>): string {
  const title = titleMap?.get(id)
  return title && title.trim() ? title : `章节 #${id}`
}

/**
 * 只读溯源详情（14 期 T226 / AC-362）。
 *
 * **它替代的是「独立链路区」**（14 期 D3 拍板删除双 Tab 与独立链路区）：
 * 原来那条链路区永远显示**全部**路径，跟用户正在看哪条实体**没关系**；
 * 现在改成「点实体行 → 打开这个抽屉 → 只看这一条实体的来龙去脉」。
 *
 * **三条硬约束**：
 *
 * 1. **只读**：本抽屉**不提供任何写操作**——不打标签、不评审、不撤销。
 *    写操作留在实体表（评审通过 / 忽略 / 导出）；
 * 2. **`impact-paths-collapse` testid 挂在本抽屉的「传导路径」容器上**
 *    （spec「testid 契约」：被删除交互对应的 testid 迁到新容器）。
 *    **实体是种子章节时也要渲染这个区块**（只是内容换成「无传导路径」）——
 *    整块不渲染会让 testid 定位不到，e2e 无从断言；
 * 3. **不引入新依赖**（N6 红线）：只用 antd 既有组件。
 */
export default function ImpactTraceDrawer({
  open,
  entity,
  paths,
  titleMap,
  onClose,
}: Props) {
  /**
   * 当前实体所在章节的**相关路径**。
   *
   * **取「与该章有关的所有路径」，不只取入边**：
   * - 该章是路径**终点** → 实体是被传导过来的（受影响实体）；
   * - 该章是路径**起点** → 实体是扩散源（种子章节里的实体）。
   *
   * **为什么不能只取入边**：种子章节里的实体（`hops=0`）**没有入边**
   * ——只取入边的话，「本实体位于种子章节，无传导路径」会对**一半以上的实体**
   * 成立，而用户真正想看的是「我这个变更传到了哪里」。
   *
   * **多条都展示**：一个中间章节可能被多条路径命中，全部列出来
   * （按置信度降序）——用户要看到全部传导路径，不是「最好的那条」。
   */
  const relatedPaths = useMemo(() => {
    if (!entity) return []
    return paths
      .filter(
        (item) =>
          item.to_chapter_id === entity.chapter_id ||
          item.from_chapter_id === entity.chapter_id,
      )
      .sort((a, b) => b.path_confidence - a.path_confidence)
  }, [entity, paths])

  /**
   * 可读的章节名链（`via_chapters` → 标题链）。
   *
   * 断链时 `via_chapters` 只有两段裸 id——这里照旧降级显示，
   * 并把原始 id 放在次行（排障用）。
   */
  const viaTitles = useMemo(() => {
    if (!entity) return []
    return entity.via_chapters.map((id) => chapterTitle(id, titleMap))
  }, [entity, titleMap])

  /** 基线原有内容的非空段（空段不显示）。 */
  const baselineSegments = useMemo(() => {
    if (!entity?.baseline_content) return []
    return BASELINE_FIELD_LABELS.flatMap(({ key, label }) => {
      const value = entity.baseline_content?.[key]
      return value && value.trim() ? [{ key, label, value }] : []
    })
  }, [entity])

  /** 逐跳明细表（`path.chain`）。种子章节没有逐跳明细。 */
  const chainColumns: ColumnsType<ImpactPath['chain'][number]> = [
    {
      title: '跳',
      key: 'hop',
      width: 60,
      render: (_, __, index) => `第 ${index + 1} 跳`,
    },
    {
      title: '关系类型',
      dataIndex: 'link_type',
      width: 100,
      render: (value: string) => linkTypeTag(value),
    },
    {
      title: '来源',
      dataIndex: 'source',
      width: 100,
      render: (value: string) => linkSourceTag(value),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 90,
      render: (value: number) => value.toFixed(2),
    },
    {
      title: '理由',
      dataIndex: 'rationale',
      render: (value: string | null) => value ?? '无',
    },
  ]

  return (
    <Drawer
      title={
        entity
          ? `溯源详情 · ${targetLabel(entity.target_type, entity.target_id, entity.target_name)}`
          : '溯源详情'
      }
      width={720}
      open={open}
      onClose={onClose}
      data-testid="impact-trace-drawer"
    >
      {entity ? (
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <Descriptions size="small" column={2} bordered>
            <Descriptions.Item label="实体标签">
              {labelTag(entity.label_type)}
            </Descriptions.Item>
            <Descriptions.Item label="来源通道">
              {impactEntitySourceTag(entity.source)}
            </Descriptions.Item>
            <Descriptions.Item label="路径置信度">
              {entity.path_confidence.toFixed(2)}
            </Descriptions.Item>
            <Descriptions.Item label="强度">
              {strengthTag(entity.strength)}
            </Descriptions.Item>
            <Descriptions.Item label="所属章节" span={2}>
              {chapterTitle(entity.chapter_id, titleMap)}
            </Descriptions.Item>
          </Descriptions>

          {/*
            传导路径区块。

            **testid 沿用旧名 `impact-paths-collapse`**（C4 红线：既有 testid
            一个不删，被删除交互对应的 testid 迁到新容器）——
            旧名带 "collapse" 是 13.5 期改成表格前的历史包袱，但改名会破既有用例。

            **没有相关路径时也要渲染这个区块**（只是内容换成提示）：
            整块不渲染 → testid 定位不到 → e2e 无从断言。
          */}
          <div data-testid="impact-paths-collapse">
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              传导路径
            </Typography.Title>
            {relatedPaths.length ? (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                {relatedPaths.map((item) => (
                  <Space
                    key={`${item.from_chapter_id}-${item.to_chapter_id}`}
                    direction="vertical"
                    size={6}
                    style={{ width: '100%' }}
                  >
                    <Space wrap size={8}>
                      <Typography.Text strong>
                        {chapterTitle(item.from_chapter_id, titleMap)} →{' '}
                        {chapterTitle(item.to_chapter_id, titleMap)}
                      </Typography.Text>
                      <Tag>第 {item.hops} 跳</Tag>
                      <Tag>置信 {item.path_confidence.toFixed(2)}</Tag>
                      {strengthTag(item.strength)}
                    </Space>
                    {item.chain.length ? (
                      <Table<ImpactPath['chain'][number]>
                        size="small"
                        rowKey={(_, index) => String(index ?? 0)}
                        columns={chainColumns}
                        dataSource={item.chain}
                        pagination={false}
                        data-testid="impact-trace-chain-table"
                      />
                    ) : (
                      <Typography.Text type="secondary">无逐跳明细</Typography.Text>
                    )}
                  </Space>
                ))}
              </Space>
            ) : (
              <Typography.Text type="secondary" data-testid="impact-trace-no-path">
                本实体所在章节没有传导路径
              </Typography.Text>
            )}
          </div>

          <div>
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              溯源章节路径
            </Typography.Title>
            <Typography.Paragraph style={{ marginBottom: 4 }}>
              {entity.hops === 0
                ? `种子章节 · ${viaTitles[0] ?? '—'}`
                : `第 ${entity.hops} 跳 · ${viaTitles.join(' → ')}`}
            </Typography.Paragraph>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              #{entity.via_chapters.join('→')}
            </Typography.Text>
          </div>

          <div>
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              判定依据
            </Typography.Title>
            <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', marginBottom: 0 }}>
              {entity.rationale || '无'}
            </Typography.Paragraph>
          </div>

          {baselineSegments.length ? (
            <div>
              <Typography.Title level={5} style={{ marginTop: 0 }}>
                基线原有内容
              </Typography.Title>
              {baselineSegments.map(({ key, label, value }) => (
                <Typography.Paragraph
                  key={key}
                  style={{ whiteSpace: 'pre-wrap', marginBottom: 4 }}
                >
                  <Typography.Text type="secondary">{label}：</Typography.Text>
                  {value}
                </Typography.Paragraph>
              ))}
            </div>
          ) : null}

          {!entity.rationale && !baselineSegments.length && !relatedPaths.length ? (
            <Empty description="该实体没有可展示的溯源信息" />
          ) : null}
        </Space>
      ) : null}
    </Drawer>
  )
}
