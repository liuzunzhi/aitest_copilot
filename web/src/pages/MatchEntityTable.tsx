import { Button, Space, Table, Tag, Tooltip, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import type { TableRowSelection } from 'antd/es/table/interface'

import {
  MATCH_CATEGORY_META,
  MATCH_ENTITY_TYPE_LABEL,
  MATCH_GUARD_TAG,
  MATCH_IMPACT_META,
  MATCH_IMPACT_ORDER,
  batchTraceLabel,
  collapseReason,
  guardNoteSource,
  guardNoteTooltip,
  matchedTargetLabel,
  reviewedTargetKey,
} from './matchMeta'
import type { MatchTableRow } from './matchMeta'

interface Props {
  /** 主表行（**批次视图 / 累加视图归一化后**的同一形状）。 */
  rows: MatchTableRow[]
  loading: boolean
  /**
   * 低置信阈值（**由后端下发**，spec §3.10）。
   *
   * **可以是 `undefined`**（15.6 期 T264 · R17）：树还没加载时**没有阈值**——
   * **不兜底常量**（前端零硬编码 `0.5` / `0.7`）。没有阈值就**一律不标红**，
   * 不拿「猜的阈值」判用户的结论。
   */
  lowConfidenceThreshold?: number
  /** 已勾选的行 id（受控）。 */
  selectedIds: number[]
  onSelectedChange: (ids: number[]) => void
  /** 点【详情】→ 打开详情抽屉（T240 实现）。 */
  onOpenDetail?: (row: MatchTableRow) => void
  /**
   * 点【撤销】→ 撤销这一行的匹配结论（15.6 期 T266 · AC-437）。
   *
   * **累加视图下不可用**：累加视图是**跨批次**的聚合，一行不属于任何单一
   * 批次 → 没有「这一批的映射行」可撤（撤销的语义是「撤掉这一轮产出」）。
   */
  onRevoke?: (row: MatchTableRow) => void
  /**
   * 点【改判】→ 打开改判弹窗（17 期 T292 · AC-495）。
   *
   * **只在批次视图渲染**（`readOnly` 下不渲染）：累加视图跨批次无单一归属，
   * 且聚合接口不下发改判标识——**改判只在批次视图可用**（已知限制，18 期评估）。
   */
  onOverride?: (row: MatchTableRow) => void
  /**
   * 点【撤销改判】→ 恢复改判前的目标（17 期 T292 · AC-502）。
   *
   * **仅 `row.overridden === true` 时渲染**，与【撤销】（结论作废 + 标签失效）
   * 严格区分：撤销改判**不动已固化标签**。
   */
  onRevertOverride?: (row: MatchTableRow) => void
  /**
   * **已固化目标键集合**（15.6 期 T267 · AC-448）：
   * `reviewedTargetKey(target_type, target_id)` 的集合，来自本批
   * `applied-labels` 里 `status === 'active'` 的标签行。
   *
   * 命中就给该行标一个【已固化】Tag。**只有批次视图才有值**——
   * 累加视图跨批次无单一归属（D8），调用方传空集合，不在表格里再判视图。
   */
  reviewedKeys?: ReadonlySet<string>
  /**
   * **累加视图 = 只读**（15.5 期 T250 · AC-413 / R13）。
   *
   * **跨批次混选固化会 409**（D2）：「部分冲突整批 409」且归属不清——
   * 一行属于 B1、另一行属于 B2，固化到哪个基线快照都说不过去。
   *
   * **禁用行复选框 + 表头全选框**：只禁行内的不够——表头全选还能把
   * 整页勾上，用户会以为能固化。
   */
  readOnly?: boolean
  /** 累加视图的行内入口：跳到该行所属批次（切回批次视图并定位）。 */
  onGoToBatch?: (analysisId: number) => void
}

/**
 * 主表垂直内边距的**局部覆盖**（R11：行高 ≤ 40px）。
 *
 * `size="small"` 的单元格上下各 8px，叠加「操作」列的 small 按钮（24px）
 * 后整行是 41px——刚好越过红线。把上下内边距收到 4px 后行高 33px，
 * 且只作用于本表（类名限定），不影响其它表格。
 */
const COMPACT_ROW_CSS = `
.match-entity-table .ant-table-tbody > tr > td {
  padding-top: 4px !important;
  padding-bottom: 4px !important;
}
`

/**
 * 判定理由列的**固定宽度**（spec §3.9 第 1 条）。
 *
 * **列宽不允许自适应撑开**：自适应 = 行高不可控 = 表格高度乱跳。
 */
const REASON_COLUMN_WIDTH = 260

/**
 * 【来源批次】列宽。
 *
 * **必须放得下表头四字 + 一个 `B{n}` 标签**——窄了表头会折成两行，
 * 表格高度乱跳（与「判定理由不撑行高」同一类毛病）。
 */
const SOURCE_BATCH_COLUMN_WIDTH = 100

/** 【来源版本】列宽（`V{n}` 标签，4 字表头）。 */
const SOURCE_VERSION_COLUMN_WIDTH = 90

/**
 * 【操作】列宽（15.6 期 T266 → 17 期 T292）。
 *
 * 15.6 期：两个按钮（【详情】【撤销】）→ 150px；
 * **17 期 T292 加【改判】【撤销改判】** → 最多**四个**按钮同列：
 * `详情`（约 52）+ `改判`（约 52）+ `撤销改判`（约 76）+ `撤销`（约 52）
 * + 间距 4×3=12 + 单元格左右内边距 16 ≈ 260px。
 *
 * **列宽必须放得下表头「操作」二字 + 一行按钮**：窄了表头会折成两行、
 * 行高失控（15 期 T239 实测踩过）。**总宽同步进 `TABLE_TOTAL_WIDTH`**
 * ——窄视口下由表格自身横向滚动吸收，不许撑破页面。
 */
const ACTION_COLUMN_WIDTH = 260

/** 【提示】列宽（18 期 T298 · AC-510：建议人工确认 / 置信度偏低 / 已人工改判）。 */
const HINT_COLUMN_WIDTH = 120

/**
 * 表格总宽（各列宽之和 + 行首复选框列）。
 *
 * **给 `scroll.x` 用**：表格窄于这个值时**横向滚动**，而不是压缩列宽——
 * 压缩会让「实体名称」「匹配到的基线」折行，行高失控。
 */
const TABLE_TOTAL_WIDTH =
  240 +
  90 +
  110 +
  100 +
  220 +
  REASON_COLUMN_WIDTH +
  100 +
  HINT_COLUMN_WIDTH +
  ACTION_COLUMN_WIDTH +
  60

/** 累加视图的总宽（多出【来源批次】【来源版本】两列）。 */
const AGGREGATE_TABLE_TOTAL_WIDTH =
  TABLE_TOTAL_WIDTH + SOURCE_BATCH_COLUMN_WIDTH + SOURCE_VERSION_COLUMN_WIDTH

/**
 * 判定理由单元格。
 *
 * **单行省略**（spec §3.9 第 2 条）：`maxWidth: 240px` + `white-space: nowrap`
 * + `overflow: hidden` + `text-overflow: ellipsis`。
 *
 * **不用 Popover**（第 3 条）：长表格里鼠标一移开内容就消失。
 * 完整内容在详情抽屉里平铺。
 */
function ReasonCell({
  row,
  onOpenDetail,
}: {
  row: MatchTableRow
  onOpenDetail?: (row: MatchTableRow) => void
}) {
  const text = collapseReason(row.reasons)
  if (!text) return <Typography.Text type="secondary">—</Typography.Text>
  return (
    <Tooltip title="点击查看完整判定理由">
      <Typography.Text
        ellipsis
        style={{
          maxWidth: REASON_COLUMN_WIDTH - 20,
          display: 'inline-block',
          whiteSpace: 'nowrap',
          cursor: onOpenDetail ? 'pointer' : 'default',
        }}
        data-testid={`match-entity-reason-${row.id}`}
        onClick={() => onOpenDetail?.(row)}
      >
        {text}
      </Typography.Text>
    </Tooltip>
  )
}

/**
 * 匹配结果主表（8 列；累加视图 10 列）。
 *
 * **列的语义分工**（spec §3.5 / §3.8）：
 *
 * | # | 列 | 为什么这样 |
 * |---|---|---|
 * | 1 | 实体名称 | 需求侧实体名 + 类型 Tag |
 * | 2 | 类别 | **定性语义** → Tag（语义色） |
 * | 3 | 影响等级 | **有序量级** → 独立列、可排序（灰阶 + high 标红） |
 * | 4 | 置信度 | 可排序；低于阈值标黄 |
 * | 5 | 匹配到的基线 | 名字优先（裸 id 只作兜底） |
 * | 6 | 判定理由 | **单行截断**，绝不撑行高 |
 * | 7 | 来源 | 判定主体（模型判定 / 已人工改判） |
 * | 8 | 提示 | 建议人工确认 / 置信度偏低 / 已人工改判 |
 * | 9 | 操作 | 【详情】 |
 *
 * **类别与影响等级是两套色系**（spec §3.8）：类别用语义色（绿 / 橙 / 蓝），
 * 影响等级用中性灰阶 + high 标红——混用会让「变更-high」与「受影响-high」
 * 在视觉上打架。
 *
 * **累加视图多两列**（15.5 期 T250）：【来源批次】（`B{n}` + 轨迹 Tooltip）
 * 与【来源版本】（`V{n}`，D8）。**只有累加视图才有**——批次视图里
 * 整页同一批次、同一版本，两列全是重复信息。
 */
export default function MatchEntityTable({
  rows,
  loading,
  lowConfidenceThreshold,
  selectedIds,
  onSelectedChange,
  onOpenDetail,
  onRevoke,
  onOverride,
  onRevertOverride,
  reviewedKeys,
  readOnly = false,
  onGoToBatch,
}: Props) {
  const rowSelection: TableRowSelection<MatchTableRow> = {
    selectedRowKeys: selectedIds,
    onChange: (keys) => onSelectedChange(keys.map((key) => Number(key))),
    // **只读态：行复选框 + 表头全选框全禁**（AC-413）。
    // 只禁行内的不够——表头全选还能把整页勾上。
    ...(readOnly
      ? {
          getCheckboxProps: () => ({ disabled: true }),
          getTitleCheckboxProps: () => ({ disabled: true }),
        }
      : {}),
  }

  const columns: ColumnsType<MatchTableRow> = [
    {
      title: '实体名称',
      dataIndex: 'entity_name',
      width: 240,
      render: (value: string, row) => {
        const reviewedKey = reviewedTargetKey(
          row.matched_target_type,
          row.matched_target_id,
        )
        const reviewed = reviewedKey !== null && (reviewedKeys?.has(reviewedKey) ?? false)
        return (
          <Space size={4}>
            <Tag color="geekblue">
              {MATCH_ENTITY_TYPE_LABEL[row.entity_type] ?? row.entity_type}
            </Tag>
            <span data-testid={`match-entity-name-${row.id}`}>{value}</span>
            {/*
              **行级【已应用】Tag**（15.6 期 T267 · AC-448；19 期 T313a · AC-528 / D8 改文案 + Tooltip）：
              命中口径是 `applied-labels` 里 `status === 'active'` 的
              `(target_type, target_id)`（spec §6.6）——**不是** `revoked` 标志。
              撤销后标签变 `cleared` → 集合里没有它 → Tag 自动消失。
              **只改文案与 Tooltip，命中口径与进度条 X/Y 一律不动。**
            */}
            {reviewed ? (
              <Tooltip title="匹配结论已应用（标签生效）；字段内容是否回写见基线详情">
                <Tag color="success" data-testid={`match-entity-reviewed-${row.id}`}>
                  已应用
                </Tag>
              </Tooltip>
            ) : null}
          </Space>
        )
      },
    },
    {
      title: '类别',
      dataIndex: 'category',
      width: 90,
      render: (category: string) => (
        <Tag
          color={MATCH_CATEGORY_META[category]?.color ?? 'default'}
          data-testid={`match-entity-category-${category}`}
        >
          {MATCH_CATEGORY_META[category]?.label ?? category}
        </Tag>
      ),
    },
    {
      title: '影响等级',
      dataIndex: 'impact_level',
      // **列宽必须放得下「影响等级」四字 + 排序图标**——窄了表头会折成两行，
      // 表格高度乱跳（与「判定理由不撑行高」同一类毛病）。
      width: 110,
      sorter: (a, b) =>
        (MATCH_IMPACT_ORDER[a.impact_level] ?? 0) -
        (MATCH_IMPACT_ORDER[b.impact_level] ?? 0),
      render: (level: string) => (
        <Tag color={MATCH_IMPACT_META[level]?.color ?? 'default'}>
          {MATCH_IMPACT_META[level]?.label ?? level}
        </Tag>
      ),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 100,
      sorter: (a, b) => a.confidence - b.confidence,
      render: (confidence: number, row) => {
        const text = confidence.toFixed(2)
        // 阈值**用后端下发的那个**（spec §3.10）：不用行上的 `low_confidence`
        // 标记——那个是后端在落库时算的，前端要能按同一个阈值自行判断
        // （筛选器「仅看待人工确认」用的是阈值，不是标记）。
        //
        // **阈值还没下发时（`undefined`）不标红**（15.6 期 T264 · R17）：
        // 前端**不兜底常量**——用猜的阈值判用户的结论，比不判更糟。
        if (
          lowConfidenceThreshold != null &&
          confidence < lowConfidenceThreshold
        ) {
          return (
            <Tag color="warning" data-testid={`match-entity-lowconf-${row.id}`}>
              ⚠ {text}
            </Tag>
          )
        }
        return <span>{text}</span>
      },
    },
    {
      title: '匹配到的基线',
      key: 'matched',
      width: 220,
      render: (_: unknown, row) => (
        <span data-testid={`match-entity-target-${row.id}`}>
          {matchedTargetLabel(
            row.matched_target_type,
            row.matched_target_id,
            row.matched_target_name,
          )}
        </span>
      ),
    },
    {
      title: '判定理由',
      key: 'reason',
      width: REASON_COLUMN_WIDTH,
      render: (_: unknown, row) => <ReasonCell row={row} onOpenDetail={onOpenDetail} />,
    },
    {
      title: '来源',
      key: 'source',
      width: 100,
      // **18 期 T298 · AC-510：来源列固定展示判定主体**——
      // 模型给出结论 = 「模型判定」；人工改判后（`guard_handled`）= 「已人工改判」。
      // 护栏提示 / 低置信不再占用来源列，统一挪到独立【提示】列。
      render: (_: unknown, row) => {
        if (row.guard_handled) {
          return (
            <Tooltip title="已人工改判：护栏提示已处理">
              <Tag
                color={MATCH_GUARD_TAG.handled.color}
                data-testid={`match-entity-overridden-${row.id}`}
              >
                {MATCH_GUARD_TAG.handled.label}
              </Tag>
            </Tooltip>
          )
        }
        return (
          <Tag color={MATCH_GUARD_TAG.none.color}>
            {MATCH_GUARD_TAG.none.label}
          </Tag>
        )
      },
    },
    {
      title: '提示',
      key: 'hint',
      width: HINT_COLUMN_WIDTH,
      // **独立【提示】列**（T298）：建议人工确认 / 置信度偏低 / 已人工改判；
      // 无留痕显示 `—`。Tooltip 只中文说明（不露原码，原码留库）。
      render: (_: unknown, row) => {
        if (row.guard_handled) {
          return (
            <span data-testid={`match-entity-hint-${row.id}`}>
              <Tooltip title="已人工改判：护栏提示已处理">
                <Tag color={MATCH_GUARD_TAG.handled.color}>
                  {MATCH_GUARD_TAG.handled.label}
                </Tag>
              </Tooltip>
            </span>
          )
        }
        const source = guardNoteSource(row.guard_note)
        if (source === 'none') {
          return <span data-testid={`match-entity-hint-${row.id}`}>—</span>
        }
        const meta = MATCH_GUARD_TAG[source]
        const tip = guardNoteTooltip(row.guard_note)
        const tag = <Tag color={meta.color}>{meta.label}</Tag>
        return (
          <span data-testid={`match-entity-hint-${row.id}`}>
            {tip ? <Tooltip title={tip}>{tag}</Tooltip> : tag}
          </span>
        )
      },
    },
    // ---- 累加视图专属两列（批次视图不渲染）----
    ...(readOnly
      ? ([
          {
            title: '来源批次',
            key: 'sourceBatch',
            width: SOURCE_BATCH_COLUMN_WIDTH,
            render: (_: unknown, row: MatchTableRow) => (
              <Space size={4}>
                <Tooltip title={batchTraceLabel(row.batches)}>
                  <Tag
                    color="blue"
                    data-testid={`match-row-batch-${row.id}`}
                  >
                    {row.source_batch_label ?? '—'}
                  </Tag>
                </Tooltip>
                {onGoToBatch ? (
                  <Button
                    size="small"
                    type="link"
                    style={{ padding: 0 }}
                    onClick={() => onGoToBatch(row.analysis_id)}
                    data-testid={`match-go-batch-${row.id}`}
                  >
                    前往
                  </Button>
                ) : null}
              </Space>
            ),
          },
          {
            title: '来源版本',
            key: 'sourceVersion',
            width: SOURCE_VERSION_COLUMN_WIDTH,
            render: (_: unknown, row: MatchTableRow) => (
              <Tag data-testid={`match-row-version-${row.id}`}>
                {row.source_version_label ?? '—'}
              </Tag>
            ),
          },
        ] as ColumnsType<MatchTableRow>)
      : []),
    {
      title: '操作',
      key: 'actions',
      width: ACTION_COLUMN_WIDTH,
      render: (_: unknown, row) => (
        <Space size={4}>
          <Button
            size="small"
            data-testid={`match-entity-detail-${row.id}`}
            onClick={() => onOpenDetail?.(row)}
          >
            详情
          </Button>
          {/*
            **【改判】【撤销改判】**（17 期 T292 · AC-495 / AC-502）：
            - 【改判】：始终可点（已改判行也可再改判 / 同目标幂等）；
            - 【撤销改判】：**仅 `row.overridden` 时渲染**，非 danger 色
              ——它只恢复目标、**不动已固化标签**，与【撤销】不是同一件事；
            - 累加视图（`readOnly`）下两个都不渲染（已知限制：改判只在批次视图）。
          */}
          {onOverride && !readOnly ? (
            <Button
              size="small"
              data-testid={`match-entity-override-${row.id}`}
              onClick={() => onOverride(row)}
            >
              改判
            </Button>
          ) : null}
          {onRevertOverride && !readOnly && row.overridden ? (
            <Button
              size="small"
              data-testid={`match-entity-override-revert-${row.id}`}
              onClick={() => onRevertOverride(row)}
            >
              撤销改判
            </Button>
          ) : null}
          {/*
            **【撤销】与【详情】位置分离、文案不同**（R21）：
            两个按钮挤在一起会让用户误点——【撤销】是**不可逆**的动作
            （标签失效 + 行归档），误点的代价远大于【详情】。

            **累加视图下不渲染**（AC-413 / D7）：累加视图是跨批次聚合，
            一行不属于任何单一批次 → 没有「这一批的映射行」可撤。

            **守卫只看 `readOnly`（单一出处）**：调用方**不要**再靠
            「不传 `onRevoke`」来表达只读——那会形成**双重防御**：
            守卫写在两处，哪一处写错都可能被另一处掩盖（变异测试实测：
            去掉这里的 `!readOnly` 而调用方仍然不传 → 用例全绿，**钉不住**）。
          */}
          {onRevoke && !readOnly ? (
            <Button
              size="small"
              danger
              data-testid={`match-entity-revoke-${row.id}`}
              onClick={() => onRevoke(row)}
            >
              撤销
            </Button>
          ) : null}
        </Space>
      ),
    },
  ]

  return (
    <>
      <style>{COMPACT_ROW_CSS}</style>
      <Table<MatchTableRow>
        rowKey="id"
        className="match-entity-table"
        columns={columns}
        dataSource={rows}
        loading={loading}
        rowSelection={rowSelection}
        pagination={false}
        size="small"
        // **列宽固定 + 横向滚动**，不让表格自己压缩列宽：
        // 压缩会让「实体名称」「匹配到的基线」折行，行高失控；
        // 而「判定理由」列必须**恰好 260px**（spec §3.9 第 1 条），
        // 压缩列宽等于把「判定理由不撑爆行高」这条约束架空。
        scroll={{ x: readOnly ? AGGREGATE_TABLE_TOTAL_WIDTH : TABLE_TOTAL_WIDTH }}
        locale={{ emptyText: '还没有匹配结果' }}
        data-testid="match-entity-table"
      />
    </>
  )
}
