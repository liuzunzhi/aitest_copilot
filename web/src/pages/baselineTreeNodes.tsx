/** 基线树的节点渲染：把树的 title JSX 从容器里搬出来。
 *
 * **12.8 期 T164 · 视觉大瘦身**（用户 2026-12-01 提）：
 * - 三级各配图标（模块=文件夹 / 功能=文档 / 功能点=文件），层级靠缩进 + 图标；
 * - 树上**不再显示** `description` / 结构化字段摘要——想看详情去右侧面板；
 * - 功能点不再重复挂「手工 / 文档解析」来源 Tag（父功能已经表达过一次）；
 * - 原本铺在节点上的 9 类文字按钮全部收进**悬浮才显形**的 `⋯` 下拉菜单。
 *
 * **testid 口径**（T164 起）：
 * - 节点标题：`baseline-node-{type}-{id}`（`type` = `module` / `function` / `feature_point`）
 * - `⋯` 触发器：`baseline-ops-{type}-{id}`
 * - 菜单项：`baseline-op-{action}-{type}-{id}`
 *
 * 为什么菜单项也要挂 testid：`Dropdown` 的菜单项靠 `label` 渲染，
 * 挂 `data-testid` 是唯一稳定定位方式——按文字定位在中文里太容易撞词
 * （「删除」在三级菜单里都有）。
 */

import { Button, Dropdown, Space, Tag, Typography } from 'antd'
import type { MenuProps, TreeNodeProps } from 'antd'
import {
  CaretDownFilled,
  DeleteOutlined,
  EditOutlined,
  FileOutlined,
  FileTextOutlined,
  FolderOutlined,
  InboxOutlined,
  MoreOutlined,
  PlusOutlined,
  SwapOutlined,
  TagOutlined,
} from '@ant-design/icons'
import type { DataNode } from 'antd/es/tree'
import type { ReactNode } from 'react'
import type {
  BaselineFeaturePoint,
  BaselineFunction,
  BaselineModule,
  LabelType,
} from '../api'
import { LABEL_TYPE_META } from './baselineMeta'
import type { BaselineNodeEntity } from './BaselineDetailPanel'
import type { LabelTarget } from './baselineShared'
import './baselineTree.css'

/**
 * 树节点：在 antd 的 `DataNode` 上挂一个 `entity` 字段。
 *
 * **为什么要挂而不是反解 key**：key 的格式是 `m-{id}` / `f-{id}` / `p-{id}`，
 * 但 `p-{id}` **不带 functionId**——从 key 反解功能点要去 `points` 里 O(n) 扫一遍。
 * 直接把原始对象挂上去，点节点时 O(1) 就能拿到，详情面板也不用再查一遍。
 */
export interface BaselineDataNode extends DataNode {
  /** 原始数据对象：详情面板直接用，不用反解 key。 */
  entity?: BaselineNodeEntity
}

/** 标签类型 → Tag 列表（功能级 / 功能点级通用，互不汇总）。 */
export function labelTags(types: LabelType[]) {
  if (!types.length) return null
  return (
    <Space size={4} wrap>
      {types.map((type) => (
        <Tag key={type} color={LABEL_TYPE_META[type].color}>
          {LABEL_TYPE_META[type].label}
        </Tag>
      ))}
    </Space>
  )
}

/** 节点操作的类型集合（与菜单项的 key 一一对应）。 */
type NodeType = 'module' | 'function' | 'feature_point'
type OpAction =
  | 'add-function'
  | 'add-point'
  | 'rename'
  | 'edit'
  | 'migrate'
  /** 19 期 T314（AC-529 / D9）：功能节点「迁移到…」（单功能迁移）。 */
  | 'migrate-function'
  | 'archive'
  | 'labels'
  | 'delete'

/**
 * 节点标题容器 + `⋯` 操作菜单（**返回 JSX 的普通函数，不是组件**）。
 *
 * **为什么不写成 `<NodeTitle />` 组件**：本文件还要导出
 * `buildBaselineTreeData` / `labelTags` 两个非组件，一旦这里声明了组件，
 * oxlint 的 `react/only-export-components` 会报「组件与工具函数混在一个文件」，
 * 破坏 Fast Refresh。写成返回 JSX 的函数即可，行为完全一样。
 *
 * **`stopPropagation` 有两处，缺一不可**：
 * ① 包住 `⋯` 的 `<span>` 上——否则点「⋯」会同时选中该节点；
 * ② 菜单项 `onClick` 的 `domEvent` 上——菜单是 portal 到 body 的，
 * 但它是在节点内部触发的，不拦会顺带改变选中态。
 */
function renderNodeTitle({
  type,
  id,
  canWrite,
  items,
  onAction,
  children,
}: {
  type: NodeType
  id: number
  canWrite: boolean
  items: MenuProps['items']
  onAction: (action: OpAction) => void
  children: ReactNode
}) {
  return (
    <div className="baseline-node-title" data-testid={`baseline-node-${type}-${id}`}>
      {children}
      {canWrite && (
        <span
          className="baseline-node-ops"
          onClick={(event) => event.stopPropagation()}
        >
          <Dropdown
            trigger={['click']}
            placement="bottomRight"
            menu={{
              items,
              onClick: ({ key, domEvent }) => {
                domEvent.stopPropagation()
                onAction(key as OpAction)
              },
            }}
          >
            <Button
              type="text"
              size="small"
              icon={<MoreOutlined />}
              aria-label="更多操作"
              data-testid={`baseline-ops-${type}-${id}`}
            />
          </Dropdown>
        </span>
      )}
    </div>
  )
}

/** 菜单项文字（带 testid，便于 e2e 精确定位）。 */
function opLabel(action: OpAction, type: NodeType, id: number, text: string) {
  return <span data-testid={`baseline-op-${action}-${type}-${id}`}>{text}</span>
}

/**
 * 展开开关（switcher）的渲染器——**给展开箭头挂 testid 的唯一入口**。
 *
 * **背景**：rc-tree 的展开箭头是它**内部生成**的
 * `<span class="ant-tree-switcher">`，业务侧拿不到这个元素，
 * e2e 只能去爬 `.ant-tree-switcher` 这种脆弱的 DOM 路径。
 *
 * **为什么 `switcherIcon` 是唯一入口**：antd 的 `Tree` 把 `switcherIcon`
 * 透传给 rc-tree；rc-tree 渲染 switcher 时把节点 props 交给它
 * （`switcherIcon({ ...props, isLeaf })`），**props 里带 `eventKey`**，
 * 所以能从 key 反解出真实主键来拼 testid。
 *
 * **testid 里的数字是后端返回的真实主键**：key 的格式是
 * `m-{id}` / `f-{id}` / `p-{id}`，前缀就是层级，数字就是主键。
 *
 * **为什么要自己画图标而不是用 antd 默认的**：
 * antd 默认的 switcher 也是一枚 `CaretDownFilled`（靠 CSS `transform` 翻转），
 * 这里用同一枚图标 + 同一个 class，视觉与原来**完全一致**，
 * 只是额外挂上 `data-testid`——`@ant-design/icons` 的 `AntdIcon`
 * 会把 `restProps` 透传到外层 `<span>`，所以 `data-*` 能落到 DOM 上。
 *
 * **叶子节点不画图标**：rc-tree 对叶子会渲染 `-switcher-noop`（不可点），
 * 这里返回 `null` 让它保持空占位，与原来的视觉一致。
 */
export function renderBaselineSwitcher(props: TreeNodeProps) {
  // **叶子节点不画图标**：rc-tree 对叶子渲染的是
  // `<span class="ant-tree-switcher ant-tree-switcher-noop">`（不可点，
  // `cursor: unset`）。antd 默认给它一个**空**的图标位，
  // 这里返回 `null` 保持完全一致——叶子（功能点）不该出现展开箭头。
  if (props.isLeaf) return null
  // **必须用 `eventKey`，不能用 `key`**：React 的 `key` 是特殊的
  // 协调键，**不会出现在 props 里**（rc-tree 是
  // `createElement(TreeNode, { ...props, key })` 传的，组件内部读不到）。
  // rc-tree 通过 `getTreeNodeProps` 把 key 以 `eventKey` 的名字传下来。
  const key = String(props.eventKey ?? '')
  // key 前缀就是层级：`m` = 模块 / `f` = 功能 / `p` = 功能点
  const type = key.startsWith('m-')
    ? 'module'
    : key.startsWith('f-')
      ? 'function'
      : 'feature_point'
  const id = key.slice(2)
  return (
    <CaretDownFilled
      data-testid={`tree-expand-${type}-${id}`}
      // **用标准 ARIA 属性暴露展开状态**：e2e 要判断「这个节点是不是
      // 已经展开了」（已展开再点一次会折叠，是反效果）。
      // 不用 `.ant-tree-switcher_open` 这类 antd 内部类名——
      // 它是实现细节，antd 改版就废。
      aria-expanded={Boolean(props.expanded)}
    />
  )
}

/**
 * 构造树的 treeData。
 *
 * 节点上的按钮只负责 `stopPropagation` + 调回调，
 * 表单重置 / 弹窗开关都在容器里做（容器包一层 handler 再传进来）。
 * **归档与删除的二次确认也在容器里**（T164）——节点只发意图，不做确认。
 */
export interface BaselineTreeNodeOptions {
  modules: BaselineModule[]
  visibleFunctions: BaselineFunction[]
  points: Record<number, BaselineFeaturePoint[]>
  canWrite: boolean
  onAddFunction: (module: BaselineModule) => void
  /** 编辑模块（原名「重命名」，T168 起升级为能改全部字段的编辑弹窗）。 */
  onEditModule: (module: BaselineModule) => void
  onMigrateModule: (module: BaselineModule) => void
  onToggleArchive: (module: BaselineModule) => void
  onDeleteModule: (module: BaselineModule) => void
  onAddPoint: (fn: BaselineFunction) => void
  /** 编辑功能（T168 新增——此前功能层只能删、不能改）。 */
  onEditFunction: (fn: BaselineFunction) => void
  /** 19 期 T314（AC-529 / D9）：把**单个功能**迁移到别的模块（弹窗单功能模式）。 */
  onMigrateFunction: (fn: BaselineFunction) => void
  onOpenLabels: (target: LabelTarget) => void
  onDeleteFunction: (fn: BaselineFunction) => void
  /** 编辑功能点（T168 新增）。 */
  onEditPoint: (point: BaselineFeaturePoint, functionId: number) => void
  onDeletePoint: (point: BaselineFeaturePoint, functionId: number) => void
}

export function buildBaselineTreeData(options: BaselineTreeNodeOptions): BaselineDataNode[] {
  const {
    modules,
    visibleFunctions,
    points,
    canWrite,
    onAddFunction,
    onEditModule,
    onMigrateModule,
    onToggleArchive,
    onDeleteModule,
    onAddPoint,
    onEditFunction,
    onMigrateFunction,
    onOpenLabels,
    onDeleteFunction,
    onEditPoint,
    onDeletePoint,
  } = options

  return modules.map((module) => {
    const moduleOps: MenuProps['items'] = [
      {
        key: 'add-function',
        icon: <PlusOutlined />,
        label: opLabel('add-function', 'module', module.id, '新增功能'),
      },
      {
        // T168：原名「重命名」，升级成能改 name / 补充说明 / 三字段的「编辑」
        key: 'edit',
        icon: <EditOutlined />,
        label: opLabel('edit', 'module', module.id, '编辑'),
      },
      {
        key: 'migrate',
        icon: <SwapOutlined />,
        label: opLabel('migrate', 'module', module.id, '迁移功能'),
      },
      { type: 'divider' },
      {
        key: 'archive',
        icon: <InboxOutlined />,
        label: opLabel(
          'archive',
          'module',
          module.id,
          module.status === 'archived' ? '取消归档' : '归档',
        ),
      },
      {
        key: 'delete',
        danger: true,
        icon: <DeleteOutlined />,
        label: opLabel('delete', 'module', module.id, '删除'),
      },
    ]

    return {
      key: `m-${module.id}`,
      entity: { kind: 'module', module },
      // 三级用不同图标区分层级（T164）；`Tree` 要开 `showIcon` 才渲染
      // **图标也挂 testid**（T167）：e2e 要断言「三级各有图标」，
      // 原来只能数 `.ant-tree-iconEle`——那是 antd 内部类名。
      icon: <FolderOutlined data-testid={`baseline-icon-module-${module.id}`} />,
      title: renderNodeTitle({
        type: 'module',
        id: module.id,
        canWrite,
        items: moduleOps,
        onAction: (action) => {
          if (action === 'add-function') onAddFunction(module)
          else if (action === 'edit') onEditModule(module)
          else if (action === 'migrate') onMigrateModule(module)
          else if (action === 'archive') onToggleArchive(module)
          else if (action === 'delete') onDeleteModule(module)
        },
        children: (
          <>
            <Typography.Text strong className="baseline-node-name">
              {module.name}
            </Typography.Text>
            <Tag>{module.function_count} 个功能</Tag>
          </>
        ),
      }),
      children: visibleFunctions
        .filter((fn) => fn.module_id === module.id)
        .map((fn) => {
          const children = points[fn.id]
          const functionOps: MenuProps['items'] = [
            {
              key: 'add-point',
              icon: <PlusOutlined />,
              label: opLabel('add-point', 'function', fn.id, '新增功能点'),
            },
            {
              // T168：功能层此前只能删不能改，补上编辑入口
              key: 'edit',
              icon: <EditOutlined />,
              label: opLabel('edit', 'function', fn.id, '编辑'),
            },
            {
              // 19 期 T314（AC-529 / D9）：功能级「迁移到…」（只迁这一个功能）
              key: 'migrate-function',
              icon: <SwapOutlined />,
              // testid 口径：`baseline-op-migrate-function-{id}`（action=`migrate`、type=`function`）
              label: opLabel('migrate', 'function', fn.id, '迁移到…'),
            },
            {
              key: 'labels',
              icon: <TagOutlined />,
              label: opLabel('labels', 'function', fn.id, '标签'),
            },
            { type: 'divider' },
            {
              key: 'delete',
              danger: true,
              icon: <DeleteOutlined />,
              label: opLabel('delete', 'function', fn.id, '删除'),
            },
          ]

          return {
            key: `f-${fn.id}`,
            entity: {
              kind: 'function',
              fn,
              movedFromName:
                fn.moved_from_module_id !== null
                  ? modules.find((m) => m.id === fn.moved_from_module_id)?.name
                  : undefined,
            },
            icon: <FileTextOutlined data-testid={`baseline-icon-function-${fn.id}`} />,
            title: renderNodeTitle({
              type: 'function',
              id: fn.id,
              canWrite,
              items: functionOps,
              onAction: (action) => {
                if (action === 'add-point') onAddPoint(fn)
                else if (action === 'edit') onEditFunction(fn)
                else if (action === 'migrate-function') onMigrateFunction(fn)
                else if (action === 'labels') {
                  onOpenLabels({
                    targetType: 'function',
                    targetId: fn.id,
                    name: fn.name,
                  })
                } else if (action === 'delete') onDeleteFunction(fn)
              },
              children: (
                <>
                  <Typography.Text className="baseline-node-name">
                    {fn.name}
                  </Typography.Text>
                  {/* 17 期（17-14 / AC-491）：下掉「第 N 版」Tag —— 三层统一看详情面板的「基线版本」 */}
                  {/* AC-63：来源只展示，不可编辑。功能层保留（功能点是它的子级，不重复） */}
                  <Tag
                    color={fn.source_type === 'manual' ? 'default' : 'cyan'}
                    // T167：来源 Tag 挂 testid——e2e 原来按
                    // `.ant-tree-treenode` + 文本「手工」去猜是哪一行。
                    data-testid={`baseline-source-tag-function-${fn.id}`}
                  >
                    {fn.source_type === 'manual' ? '手工' : '文档解析'}
                  </Tag>
                  {fn.moved_from_module_id && (
                    // AC-65：迁移过的功能保留来源模块
                    <Tag color="purple">
                      来自{modules.find((m) => m.id === fn.moved_from_module_id)?.name ?? '原模块'}
                    </Tag>
                  )}
                  {labelTags(fn.label_types)}
                  {fn.feature_point_label_count > 0 && !fn.label_types.length && (
                    <Tag color="warning">
                      功能点有 {fn.feature_point_label_count} 个标签
                    </Tag>
                  )}
                </>
              ),
            }),
            isLeaf: Boolean(children) && children.length === 0,
            children: children?.map((point) => {
              const pointOps: MenuProps['items'] = [
                {
                  // T168：功能点此前只能打标 / 删，补上编辑入口
                  key: 'edit',
                  icon: <EditOutlined />,
                  label: opLabel('edit', 'feature_point', point.id, '编辑'),
                },
                {
                  key: 'labels',
                  icon: <TagOutlined />,
                  label: opLabel('labels', 'feature_point', point.id, '标签'),
                },
                { type: 'divider' },
                {
                  key: 'delete',
                  danger: true,
                  icon: <DeleteOutlined />,
                  label: opLabel('delete', 'feature_point', point.id, '删除'),
                },
              ]

              return {
                key: `p-${point.id}`,
                entity: {
                  kind: 'feature_point',
                  point,
                  functionId: fn.id,
                  functionName: fn.name,
                },
                icon: <FileOutlined data-testid={`baseline-icon-feature_point-${point.id}`} />,
                title: renderNodeTitle({
                  type: 'feature_point',
                  id: point.id,
                  canWrite,
                  items: pointOps,
                  onAction: (action) => {
                    if (action === 'edit') onEditPoint(point, fn.id)
                    else if (action === 'labels') {
                      onOpenLabels({
                        targetType: 'feature_point',
                        targetId: point.id,
                        name: point.name,
                      })
                    } else if (action === 'delete') onDeletePoint(point, fn.id)
                  },
                  children: (
                    <>
                      <Typography.Text type="secondary" className="baseline-node-name">
                        {point.name}
                      </Typography.Text>
                      {/*
                        T164：**不再显示**来源 Tag。
                        功能行已经标了「手工 / 文档解析」，功能点每个再挂一遍
                        就是纯噪音（用户原话：「不要每个都重复挂这个绿 Tag」）。
                        需要精确来源时看右侧详情面板。
                      */}
                      {labelTags(point.label_types)}
                    </>
                  ),
                }),
              }
            }),
          }
        }),
    }
  })
}
