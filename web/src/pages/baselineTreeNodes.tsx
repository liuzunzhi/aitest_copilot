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
import type { MenuProps } from 'antd'
import {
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
type OpAction = 'add-function' | 'add-point' | 'rename' | 'migrate' | 'archive' | 'labels' | 'delete'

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
  onRenameModule: (module: BaselineModule) => void
  onMigrateModule: (module: BaselineModule) => void
  onToggleArchive: (module: BaselineModule) => void
  onDeleteModule: (module: BaselineModule) => void
  onAddPoint: (fn: BaselineFunction) => void
  onOpenLabels: (target: LabelTarget) => void
  onDeleteFunction: (fn: BaselineFunction) => void
  onDeletePoint: (point: BaselineFeaturePoint, functionId: number) => void
}

export function buildBaselineTreeData(options: BaselineTreeNodeOptions): BaselineDataNode[] {
  const {
    modules,
    visibleFunctions,
    points,
    canWrite,
    onAddFunction,
    onRenameModule,
    onMigrateModule,
    onToggleArchive,
    onDeleteModule,
    onAddPoint,
    onOpenLabels,
    onDeleteFunction,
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
        key: 'rename',
        icon: <EditOutlined />,
        label: opLabel('rename', 'module', module.id, '重命名'),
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
      icon: <FolderOutlined />,
      title: renderNodeTitle({
        type: 'module',
        id: module.id,
        canWrite,
        items: moduleOps,
        onAction: (action) => {
          if (action === 'add-function') onAddFunction(module)
          else if (action === 'rename') onRenameModule(module)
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
            icon: <FileTextOutlined />,
            title: renderNodeTitle({
              type: 'function',
              id: fn.id,
              canWrite,
              items: functionOps,
              onAction: (action) => {
                if (action === 'add-point') onAddPoint(fn)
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
                  <Tag color="blue">第 {fn.version_no} 版</Tag>
                  {/* AC-63：来源只展示，不可编辑。功能层保留（功能点是它的子级，不重复） */}
                  <Tag color={fn.source_type === 'manual' ? 'default' : 'cyan'}>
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
                icon: <FileOutlined />,
                title: renderNodeTitle({
                  type: 'feature_point',
                  id: point.id,
                  canWrite,
                  items: pointOps,
                  onAction: (action) => {
                    if (action === 'labels') {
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
