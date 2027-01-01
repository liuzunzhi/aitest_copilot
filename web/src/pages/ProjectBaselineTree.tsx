import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { App as AntdApp, Button, Input, Select, Space, Tree, Typography, message } from 'antd'
import {
  clearBaselineLabel,
  createBaselineFeaturePoint,
  createBaselineFunction,
  createBaselineLabel,
  createBaselineModule,
  deleteBaselineFeaturePoint,
  deleteBaselineFunction,
  deleteBaselineModule,
  listBaselineFeaturePoints,
  listBaselineFunctions,
  listBaselineLabels,
  listBaselineModules,
  listBaselineRevisions,
  listDocuments,
  migrateBaselineFunctions,
  updateBaselineFeaturePoint,
  updateBaselineFunction,
  updateBaselineModule,
} from '../api'
import type {
  BaselineDeriveDetail,
  BaselineFeaturePoint,
  BaselineFunction,
  BaselineLabel,
  BaselineModule,
  BaselineRevision,
  BaselineStatusFilter,
  LabelType,
} from '../api'
import { errorCode, errorMessage } from '../api/client'
import {
  LABEL_TYPE_OPTIONS,
  SOURCE_TYPE_OPTIONS,
  STATUS_FILTER_OPTIONS,
} from './baselineMeta'
import type { LabelTarget } from './baselineShared'
import { buildBaselineTreeData, renderBaselineSwitcher } from './baselineTreeNodes'
import type { BaselineDataNode } from './baselineTreeNodes'
import BaselineDetailPanel from './BaselineDetailPanel'
import type { BaselineNodeEntity } from './BaselineDetailPanel'
import BaselineDeriveDrawer from './BaselineDeriveDrawer'
import BaselineDeriveModal from './BaselineDeriveModal'
import { BaselineTreeDialogs } from './ProjectBaselineTreeDialogs'
import type {
  ClearDialogState,
  ClearFormValues,
  FunctionDialogState,
  LabelDialogState,
  LabelFormValues,
  MigrateDialogState,
  MigrateFormValues,
  ModuleDialogState,
  NameDescFormValues,
  PointDialogState,
} from './ProjectBaselineTreeDialogs'

/**
 * 19 期 T312（AC-527 / D7）：增量分析【应用变更】成功后派发的事件名。
 *
 * 与 `MatchAnalysisPanel.tsx` 派发处一致（3 文件限额内不新增共享模块）。
 */
const BASELINE_WRITEBACK_EVENT = 'baseline:writeback-applied'

interface BaselineWritebackDetail {
  projectId?: number
  analysisId?: number
}

interface Props {
  projectId: number
  /** 写操作限项目管理员（后端 403 NOT_PROJECT_ADMIN）。 */
  canWrite: boolean
}

export default function ProjectBaselineTree({ projectId, canWrite }: Props) {
  /**
   * T164：归档 / 删除的二次确认用 `modal.confirm`。
   *
   * 从 `AntdApp.useApp()` 拿而不是用静态 `Modal.confirm`——
   * 静态方法读不到 `ConfigProvider` 的主题与中文 locale（antd v6 会告警）。
   */
  const { modal } = AntdApp.useApp()
  const [modules, setModules] = useState<BaselineModule[]>([])
  const [functions, setFunctions] = useState<BaselineFunction[]>([])
  const [revisions, setRevisions] = useState<BaselineRevision[]>([])
  const [points, setPoints] = useState<Record<number, BaselineFeaturePoint[]>>({})
  const [entityLabels, setEntityLabels] = useState<BaselineLabel[]>([])
  const [keyword, setKeyword] = useState('')
  const [labelType, setLabelType] = useState<string | undefined>()
  const [sourceType, setSourceType] = useState<string | undefined>()
  /** 归档模块保留历史但不参与默认展示（spec §2.3 第 5 条）。 */
  const [statusFilter, setStatusFilter] = useState<BaselineStatusFilter>('active')

  const [moduleModal, setModuleModal] = useState<ModuleDialogState>({ open: false })
  const [functionModal, setFunctionModal] = useState<FunctionDialogState>({ open: false })
  const [pointModal, setPointModal] = useState<PointDialogState>({ open: false })
  const [labelModal, setLabelModal] = useState<LabelDialogState>({ open: false })
  const [clearModal, setClearModal] = useState<ClearDialogState>({ open: false })
  const [migrateModal, setMigrateModal] = useState<MigrateDialogState>({ open: false })
  /** AC-64：模块下还有功能时不给删，给「迁移功能」「删除功能」两个入口。 */
  const [notEmptyModal, setNotEmptyModal] = useState<MigrateDialogState>({ open: false })

  /** 从文档推导基线：选文档弹窗 + 结果抽屉（候选草稿，确认后才进结构表）。 */
  const [deriveModalOpen, setDeriveModalOpen] = useState(false)
  const [deriveDetail, setDeriveDetail] = useState<BaselineDeriveDetail | null>(null)

  /**
   * 模块层默认展开（功能行直接可见），功能点按需懒加载：
   * 展开功能节点时 rc-tree 触发 loadData，把功能点拉回来。
   *
   * rc-tree 的 `defaultExpandAll` 只在首次渲染生效，而 treeData 是异步回来的，
   * 所以这里自己管 `expandedKeys`；用户手动收起的模块记在 collapsedRef 里，
   * reload 后不再被强行展开。
   */
  const [expandedKeys, setExpandedKeys] = useState<string[]>([])
  const collapsedRef = useRef<Set<string>>(new Set())

  /**
   * 当前选中的节点（左树 → 右侧详情面板）。`null` 表示未选中。
   *
   * antd `Tree` 的 `selectedKeys` 用**受控**写法（不是 `defaultSelectedKeys`）：
   * treeData 是异步回来的，`defaultSelectedKeys` 只在首次渲染生效，
   * 数据到位后高亮会丢——这与 `expandedKeys` 踩的是同一个坑。
   */
  const [selected, setSelected] = useState<BaselineNodeEntity | null>(null)

  /**
   * 文档 id → 文档名。详情面板展示「来源文档」时用业务名称，**不暴露内部 id**。
   *
   * 只有存在「文档推导」来源的功能时才请求（手工建的 `source_document_id` 是 null），
   * 避免无谓的 `GET /documents`。
   */
  const [documentNames, setDocumentNames] = useState<Record<number, string>>({})

  /**
   * 右侧详情面板的容器（12.8 期 T162.5）。
   *
   * 它同时是**面板自己的滚动容器**：`position: sticky` + `max-height` +
   * `overflow-y: auto`（见下方 return 里的 style）。
   */
  const panelRef = useRef<HTMLDivElement>(null)

  /**
   * 切换节点后把**面板自己**的滚动位置归零。
   *
   * **实测结论（别再改回 `scrollIntoView`）**：
   * 用开发者工具把所有元素的 `overflow` / `scrollHeight` 打了一遍，
   * 这页**没有任何内部滚动容器**——
   * `html`（`document.scrollingElement`）是唯一的滚动者，
   * 右侧 flex 容器与面板内部全是 `overflow: visible`，
   * 先祖链（`.ant-card-body` / `.ant-tabs-*` …）也全是 `visible`。
   *
   * 所以：
   * - 「给内部 div 设 `scrollTop = 0`」在**原结构下是空操作**；
   * - `scrollIntoView` 会去滚**整页**，把左侧树一起滚走——
   *   用户反而看不见自己刚点的是哪个节点（这是第一版的错误做法）。
   *
   * **现在的做法**：先让面板自己成为滚动容器
   * （容器 style 里的 `sticky` + `maxHeight` + `overflowY: auto`），
   * 于是 ① 页面向下滚时面板贴在视口里、左树照常滚，互不干扰；
   * ② 面板内容超高时在**它自己内部**滚动；
   * ③ 切换节点时只需把它的 `scrollTop` 归零，**页面纹丝不动**。
   *
   * 这里**只动 `panelRef.current.scrollTop`**，
   * 绝不碰 `window` / `document.scrollingElement`。
   */
  const resetPanelScroll = useCallback(() => {
    const panel = panelRef.current
    if (panel) panel.scrollTop = 0
  }, [])

  const reload = useCallback(async () => {
    const [modulePage, functionPage] = await Promise.all([
      listBaselineModules(projectId, {
        status: statusFilter,
        page_size: 200,
      }),
      listBaselineFunctions(projectId, {
        status: statusFilter,
        page_size: 200,
      }),
    ])
    setModules(modulePage.items)
    setFunctions(functionPage.items)
    // 模块默认展开；功能节点的展开状态跨 reload 保留
    const functionKeys = new Set(functionPage.items.map((fn) => `f-${fn.id}`))
    setExpandedKeys((prev) => {
      const next = new Set(
        prev.filter((key) => key.startsWith('f-') && functionKeys.has(key)),
      )
      for (const module of modulePage.items) {
        const key = `m-${module.id}`
        if (!collapsedRef.current.has(key)) next.add(key)
      }
      return [...next]
    })
  }, [projectId, statusFilter])

  const reloadRevisions = useCallback(async () => {
    const page = await listBaselineRevisions(projectId, {
      status: 'approved',
      page_size: 200,
    })
    setRevisions(page.items)
  }, [projectId])

  useEffect(() => {
    reload().catch((error) => message.error(errorMessage(error)))
    reloadRevisions().catch((error) => message.error(errorMessage(error)))
  }, [reload, reloadRevisions])

  /** 筛选只作用于功能层；模块骨架保留，便于看清归属。 */
  const visibleFunctions = useMemo(() => {
    const kw = keyword.trim().toLowerCase()
    return functions.filter((fn) => {
      if (sourceType && fn.source_type !== sourceType) return false
      if (labelType && !fn.label_types.includes(labelType as LabelType)) return false
      if (kw && !fn.name.toLowerCase().includes(kw)) return false
      return true
    })
  }, [functions, keyword, labelType, sourceType])

  const loadPoints = useCallback(
    async (functionId: number) => {
      if (points[functionId]) return
      try {
        const list = await listBaselineFeaturePoints(projectId, functionId)
        setPoints((prev) => ({ ...prev, [functionId]: list }))
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, points],
  )

  /**
   * 回写成功后的静默刷新（19 期 T312 · AC-527 / D7 / R48）。
   *
   * 三步缺一不可：
   * ① `setPoints({})` 清空功能点缓存——`loadPoints` 命中 `points[fnId]` 即 return，
   *    不清的话已展开功能点永远停在旧值；
   * ② `reload()` 重取模块 / 功能（标签、字段随接口刷新）；
   * ③ 只为**已展开**的功能节点重取功能点（未展开的不拉，不扩请求量）。
   *
   * **不整页 reload、不轮询、不 remount**：树组件与展开状态原地保留，刷新静默。
   */
  const refreshAfterWriteback = useCallback(async () => {
    setPoints({})
    await reload()
    const expandedFunctionIds = expandedKeys
      .filter((key) => key.startsWith('f-'))
      .map((key) => Number(key.slice(2)))
      .filter((id) => Number.isFinite(id))
    if (!expandedFunctionIds.length) return
    try {
      const lists = await Promise.all(
        expandedFunctionIds.map(async (functionId) => {
          const list = await listBaselineFeaturePoints(projectId, functionId)
          return [functionId, list] as const
        }),
      )
      setPoints((prev) => {
        const next = { ...prev }
        for (const [functionId, list] of lists) {
          // 缓存已被清空 → 回填新值；若期间已有新数据（用户刚展开 / 先到的刷新）
          // 则不覆盖，避免旧响应盖掉新值。
          if (!next[functionId]) next[functionId] = list
        }
        return next
      })
    } catch (error) {
      message.error(errorMessage(error))
    }
  }, [projectId, reload, expandedKeys])

  /** 订阅回写成功事件：只认本项目的，卸载 / 切项目时清掉监听（R48）。 */
  useEffect(() => {
    const onWritebackApplied = (event: Event) => {
      const detail = (event as CustomEvent<BaselineWritebackDetail>).detail
      if (detail?.projectId !== projectId) return
      void refreshAfterWriteback()
    }
    window.addEventListener(BASELINE_WRITEBACK_EVENT, onWritebackApplied)
    return () => {
      window.removeEventListener(BASELINE_WRITEBACK_EVENT, onWritebackApplied)
    }
  }, [projectId, refreshAfterWriteback])

  /* ------------------------------------------------------------ 标签面板 */

  const reloadLabels = useCallback(async () => {
    if (!labelModal.target) {
      setEntityLabels([])
      return
    }
    try {
      const page = await listBaselineLabels(projectId, {
        target_type: labelModal.target.targetType,
        target_id: labelModal.target.targetId,
        status: 'all',
        page_size: 200,
      })
      setEntityLabels(page.items)
    } catch (error) {
      message.error(errorMessage(error))
    }
  }, [projectId, labelModal.target])

  const openLabels = useCallback(
    async (target: LabelTarget) => {
      setLabelModal({ open: true, target })
      try {
        const page = await listBaselineLabels(projectId, {
          target_type: target.targetType,
          target_id: target.targetId,
          status: 'all',
          page_size: 200,
        })
        setEntityLabels(page.items)
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId],
  )

  /* --------------------------------------------------------------- 写操作 */

  const submitModule = useCallback(
    async (values: NameDescFormValues) => {
      try {
        if (moduleModal.editing) {
          await updateBaselineModule(projectId, moduleModal.editing.id, {
            name: values.name,
            description: values.description ?? null,
            ui_elements: values.ui_elements ?? null,
            constraints: values.constraints ?? null,
            expected_results: values.expected_results ?? null,
            // 17 期：字段分工两列
            function_desc: values.function_desc ?? null,
            api_info: values.api_info ?? null,
          })
          message.success('模块已更新')
        } else {
          await createBaselineModule(projectId, {
            name: values.name,
            description: values.description ?? null,
            ui_elements: values.ui_elements ?? null,
            constraints: values.constraints ?? null,
            expected_results: values.expected_results ?? null,
            // 17 期：字段分工两列
            function_desc: values.function_desc ?? null,
            api_info: values.api_info ?? null,
          })
          message.success('模块已创建')
        }
        setModuleModal({ open: false })
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, moduleModal.editing, reload],
  )

  const submitFunction = useCallback(
    async (values: NameDescFormValues) => {
      if (!functionModal.moduleId) return
      try {
        if (functionModal.editing) {
          await updateBaselineFunction(projectId, functionModal.editing.id, {
            name: values.name,
            description: values.description ?? null,
            ui_elements: values.ui_elements ?? null,
            constraints: values.constraints ?? null,
            expected_results: values.expected_results ?? null,
            // 17 期：字段分工两列
            function_desc: values.function_desc ?? null,
            api_info: values.api_info ?? null,
          })
          message.success('功能已更新')
        } else {
          await createBaselineFunction(projectId, {
            module_id: functionModal.moduleId,
            name: values.name,
            description: values.description ?? null,
            ui_elements: values.ui_elements ?? null,
            constraints: values.constraints ?? null,
            expected_results: values.expected_results ?? null,
            // 17 期：字段分工两列
            function_desc: values.function_desc ?? null,
            api_info: values.api_info ?? null,
          })
          message.success('功能已创建')
        }
        setFunctionModal({ open: false })
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, functionModal.moduleId, functionModal.editing, reload],
  )

  const submitPoint = useCallback(
    async (values: NameDescFormValues) => {
      if (!pointModal.functionId) return
      const functionId = pointModal.functionId
      const editing = pointModal.editing
      try {
        if (editing) {
          // T168：功能点编辑走 PATCH（此前前端只有「新增」一条路）
          await updateBaselineFeaturePoint(projectId, editing.id, {
            name: values.name,
            description: values.description ?? null,
            ui_elements: values.ui_elements ?? null,
            constraints: values.constraints ?? null,
            expected_results: values.expected_results ?? null,
            // 17 期：字段分工两列
            function_desc: values.function_desc ?? null,
            api_info: values.api_info ?? null,
          })
          message.success('功能点已更新')
        } else {
          await createBaselineFeaturePoint(projectId, functionId, {
            name: values.name,
            description: values.description ?? null,
            ui_elements: values.ui_elements ?? null,
            constraints: values.constraints ?? null,
            expected_results: values.expected_results ?? null,
            // 17 期：字段分工两列
            function_desc: values.function_desc ?? null,
            api_info: values.api_info ?? null,
          })
          message.success('功能点已创建')
        }
        setPointModal({ open: false })
        const list = await listBaselineFeaturePoints(projectId, functionId)
        setPoints((prev) => ({ ...prev, [functionId]: list }))
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, pointModal.functionId, pointModal.editing, reload],
  )

  const removeModule = useCallback(
    async (module: BaselineModule) => {
      try {
        const result = await deleteBaselineModule(projectId, module.id)
        message.success(result.warning ?? '模块已删除')
        await reload()
      } catch (error) {
        if (errorCode(error) === 'MODULE_NOT_EMPTY') {
          // 409：模块下还有功能。给两个入口而不是一句「删不掉」。
          setNotEmptyModal({ open: true, module })
          return
        }
        message.error(errorMessage(error))
      }
    },
    [projectId, reload],
  )

  /** 归档 / 取消归档：状态经 PATCH 写入，审计沿用 module.update。 */
  const toggleModuleArchive = useCallback(
    async (module: BaselineModule) => {
      const next = module.status === 'archived' ? 'active' : 'archived'
      try {
        await updateBaselineModule(projectId, module.id, { status: next })
        message.success(next === 'archived' ? '模块已归档' : '模块已取消归档')
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, reload],
  )

  /** AC-64：把模块下所有功能一并删掉，再删模块本身。 */
  const removeModuleWithFunctions = useCallback(
    async (module: BaselineModule) => {
      const children = functions.filter((fn) => fn.module_id === module.id)
      try {
        for (const fn of children) {
          await deleteBaselineFunction(projectId, fn.id)
        }
        const result = await deleteBaselineModule(projectId, module.id)
        message.success(result.warning ?? '模块已删除')
        setNotEmptyModal({ open: false })
        setPoints((prev) => {
          const next = { ...prev }
          for (const fn of children) delete next[fn.id]
          return next
        })
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, functions, reload],
  )

  const removeFunction = useCallback(
    async (fn: BaselineFunction) => {
      try {
        const result = await deleteBaselineFunction(projectId, fn.id)
        message.success(result.warning ?? '功能已删除')
        setPoints((prev) => {
          const next = { ...prev }
          delete next[fn.id]
          return next
        })
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, reload],
  )

  const removePoint = useCallback(
    async (point: BaselineFeaturePoint, functionId: number) => {
      try {
        const result = await deleteBaselineFeaturePoint(projectId, point.id)
        message.success(result.warning ?? '功能点已删除')
        const list = await listBaselineFeaturePoints(projectId, functionId)
        setPoints((prev) => ({ ...prev, [functionId]: list }))
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, reload],
  )

  /**
   * 归档 / 取消归档的**二次确认**（12.8 期 T164）。
   *
   * 用户手滑点【归档】时系统直接执行了——树的归档是不可见的「状态切换」，
   * 一点就把模块从「在用」视图里藏掉，没有确认等于没有后悔药。
   *
   * **为什么用 `modal.confirm` 而不是节点里的 `Popconfirm`**：
   * 操作已经收进 `⋯` 下拉菜单，Popconfirm 的气泡会叠在 Dropdown 上，
   * 既难点中也容易被 Dropdown 关闭时一起带走。用居中确认框最稳。
   *
   * 用 `AntdApp.useApp()` 拿 `modal`（不是静态 `Modal.confirm`）——
   * 静态方法拿不到 `ConfigProvider` 的主题与 locale 上下文，antd v6 会告警。
   */
  const confirmToggleArchive = useCallback(
    (module: BaselineModule) => {
      const archiving = module.status !== 'archived'
      modal.confirm({
        title: archiving ? `归档模块「${module.name}」？` : `取消归档「${module.name}」？`,
        content: archiving
          ? '归档后该模块在「在用」视图下不再显示（功能与功能点一并隐藏），可随时取消归档。'
          : '取消归档后该模块会重新出现在「在用」视图下。',
        okText: archiving ? '归档' : '取消归档',
        cancelText: '取消',
        onOk: () => toggleModuleArchive(module),
      })
    },
    [modal, toggleModuleArchive],
  )

  /** 删除模块的二次确认（T164：从节点 Popconfirm 搬到这里统一口径）。 */
  const confirmRemoveModule = useCallback(
    (module: BaselineModule) => {
      modal.confirm({
        title: `删除模块「${module.name}」？`,
        content: '模块下若还有功能，需要先迁移或删除功能。',
        okText: '删除',
        cancelText: '取消',
        okButtonProps: { danger: true },
        onOk: () => removeModule(module),
      })
    },
    [modal, removeModule],
  )

  /** 删除功能的二次确认（T164）。 */
  const confirmRemoveFunction = useCallback(
    (fn: BaselineFunction) => {
      modal.confirm({
        title: `删除功能「${fn.name}」？`,
        content: '功能下的功能点与标签会一并删除，删除后不可恢复。',
        okText: '删除',
        cancelText: '取消',
        okButtonProps: { danger: true },
        onOk: () => removeFunction(fn),
      })
    },
    [modal, removeFunction],
  )

  /** 删除功能点的二次确认（T164）。 */
  const confirmRemovePoint = useCallback(
    (point: BaselineFeaturePoint, functionId: number) => {
      modal.confirm({
        title: `删除功能点「${point.name}」？`,
        content: '功能点上的标签会一并清除，删除后不可恢复。',
        okText: '删除',
        cancelText: '取消',
        okButtonProps: { danger: true },
        onOk: () => removePoint(point, functionId),
      })
    },
    [modal, removePoint],
  )

  const submitLabel = useCallback(
    async (values: LabelFormValues) => {
      if (!labelModal.target) return
      try {
        await createBaselineLabel(projectId, {
          revision_id: values.revision_id ?? null,
          target_type: labelModal.target.targetType,
          target_id: labelModal.target.targetId,
          label_type: values.label_type,
        })
        message.success('标签已打上')
        setLabelModal({ open: false })
        await reload()
        await reloadLabels()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, labelModal.target, reload, reloadLabels],
  )

  const submitClear = useCallback(
    async (values: ClearFormValues) => {
      if (!clearModal.label) return
      try {
        await clearBaselineLabel(projectId, clearModal.label.id, {
          clear_reason: values.clear_reason,
          clear_note: values.clear_note ?? null,
        })
        message.success('标签已清除，历史留痕')
        setClearModal({ open: false })
        await reloadLabels()
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, clearModal.label, reload, reloadLabels],
  )

  const submitMigrate = useCallback(
    async (values: MigrateFormValues) => {
      if (!migrateModal.module) return
      try {
        await migrateBaselineFunctions(
          projectId,
          migrateModal.module.id,
          values.target_module_id,
          values.function_ids,
        )
        message.success('功能已迁移')
        setMigrateModal({ open: false })
        await reload()
      } catch (error) {
        message.error(errorMessage(error))
      }
    },
    [projectId, migrateModal.module, reload],
  )

  /* --------------------------------------------------------------- 渲染 */

  const openModuleModal = useCallback((editing?: BaselineModule) => {
    setModuleModal({ open: true, editing })
  }, [])

  const openFunctionModal = useCallback(
    (moduleId: number, editing?: BaselineFunction) => {
      setFunctionModal({ open: true, moduleId, editing })
    },
    [],
  )

  const openPointModal = useCallback(
    (functionId: number, functionName?: string, editing?: BaselineFeaturePoint) => {
      setPointModal({ open: true, functionId, functionName, editing })
    },
    [],
  )

  const openMigrateModal = useCallback((module: BaselineModule) => {
    setMigrateModal({ open: true, module })
  }, [])

  /**
   * 19 期 T314（AC-529 / D9）：功能节点「迁移到…」→ 单功能模式迁移弹窗。
   *
   * `module` 传该功能当前所属模块（标题「来自「X」」+ 目标模块选项排除它）；
   * `presetFunction` 有值 → 弹窗只选目标模块，提交 `function_ids: [fn.id]`。
   */
  const openMigrateFunctionModal = useCallback(
    (fn: BaselineFunction) => {
      const source = modules.find((module) => module.id === fn.module_id)
      if (!source) return
      setMigrateModal({ open: true, module: source, presetFunction: fn })
    },
    [modules],
  )

  const treeData = useMemo(
    () =>
      buildBaselineTreeData({
        modules,
        visibleFunctions,
        points,
        canWrite,
        onAddFunction: (module) => openFunctionModal(module.id),
        // T168：三层统一用「编辑」（原模块层的「重命名」已升级）
        onEditModule: (module) => openModuleModal(module),
        onMigrateModule: (module) => openMigrateModal(module),
        // T164：归档与三个删除全部走二次确认（节点只发意图，确认在这里做）
        onToggleArchive: confirmToggleArchive,
        onDeleteModule: confirmRemoveModule,
        onAddPoint: (fn) => openPointModal(fn.id, fn.name),
        onEditFunction: (fn) => openFunctionModal(fn.module_id, fn),
        onMigrateFunction: openMigrateFunctionModal,
        onOpenLabels: (target) => void openLabels(target),
        onDeleteFunction: confirmRemoveFunction,
        onEditPoint: (point, functionId) =>
          openPointModal(
            functionId,
            functions.find((fn) => fn.id === functionId)?.name,
            point,
          ),
        onDeletePoint: confirmRemovePoint,
      }),
    [
      modules,
      visibleFunctions,
      points,
      canWrite,
      openFunctionModal,
      openModuleModal,
      openMigrateModal,
      openMigrateFunctionModal,
      confirmToggleArchive,
      confirmRemoveModule,
      openPointModal,
      functions,
      openLabels,
      confirmRemoveFunction,
      confirmRemovePoint,
    ],
  )

  /** 选中对象 → 树节点的 key（`m-{id}` / `f-{id}` / `p-{id}`），驱动受控高亮。 */
  const selectedKey = useMemo(() => {
    if (!selected) return null
    if (selected.kind === 'module') return `m-${selected.module.id}`
    if (selected.kind === 'function') return `f-${selected.fn.id}`
    return `p-${selected.point.id}`
  }, [selected])

  /**
   * 右侧详情面板展示的对象：**每次渲染都从数据源取最新的一份**（T168）。
   *
   * **问题**：`selected` 存的是**点中那一刻的对象快照**。编辑走 PATCH 之后
   * `modules` / `functions` / `points` 被换成新对象、左侧树立刻更新，
   * 但 `selected` 仍指向旧快照——**右侧面板会一直显示编辑前的名字与描述**，
   * 用户会以为没保存成功。
   *
   * **为什么在渲染期派生，而不是用 `useEffect` 回写 `selected`**：
   * ① 派生是纯计算，不触发额外渲染；`useEffect` + `setState` 会多渲染一轮
   *    （oxlint 的 `react(set-state-in-effect)` 也会告警）；
   * ② 派生天然覆盖**所有**改数据的路径（编辑、归档后 reload、迁移后 reload），
   *    不必在每处成功回调里手动同步一次。
   *
   * `kind` / `movedFromName` / `functionId` 等上下文原样保留，
   * 只把那一份业务对象换成 id 相同的最新版。
   */
  const selectedEntity = useMemo<BaselineNodeEntity | null>(() => {
    if (!selected) return null
    if (selected.kind === 'module') {
      const fresh = modules.find((module) => module.id === selected.module.id)
      return fresh ? { ...selected, module: fresh } : selected
    }
    if (selected.kind === 'function') {
      const fresh = functions.find((fn) => fn.id === selected.fn.id)
      return fresh ? { ...selected, fn: fresh } : selected
    }
    const fresh = points[selected.functionId]?.find(
      (point) => point.id === selected.point.id,
    )
    return fresh ? { ...selected, point: fresh } : selected
  }, [selected, modules, functions, points])

  /**
   * 是否有「文档推导」来源的功能或功能点：没有就完全不发 listDocuments 请求。
   *
   * **12.8 期**：功能点也可能有文档来源（功能点层现在也返回 `source_document_id`），
   * 所以判断要兼顾**已加载的功能点**——否则「功能是手工建的、功能点由文档推导」
   * 这种边角数据下，功能点气泡会缺文档名。
   *
   * 映射本身是幂等的，最多多跑一次 `GET /documents`；正常数据下**零新增请求**。
   */
  const hasSourceDocument = useMemo(
    () =>
      functions.some((fn) => fn.source_document_id !== null) ||
      Object.values(points).some((list) =>
        list.some((point) => point.source_document_id !== null),
      ),
    [functions, points],
  )

  useEffect(() => {
    if (!hasSourceDocument) return
    let cancelled = false
    listDocuments(projectId)
      .then((docs) => {
        if (cancelled) return
        const names: Record<number, string> = {}
        for (const doc of docs) names[doc.id] = doc.name
        setDocumentNames(names)
      })
      .catch((error) => message.error(errorMessage(error)))
    return () => {
      cancelled = true
    }
  }, [projectId, hasSourceDocument])

  return (
    <div>
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search
          allowClear
          placeholder="搜索功能名"
          style={{ width: 200 }}
          data-testid="baseline-keyword"
          onSearch={setKeyword}
          onChange={(event) => {
            if (!event.target.value) setKeyword('')
          }}
        />
        <Select
          allowClear
          placeholder="标签类型"
          style={{ width: 140 }}
          data-testid="baseline-label-filter"
          value={labelType}
          onChange={(value) => setLabelType(value)}
          options={LABEL_TYPE_OPTIONS}
        />
        <Select
          allowClear
          placeholder="来源类型"
          style={{ width: 140 }}
          data-testid="baseline-source-filter"
          value={sourceType}
          onChange={(value) => setSourceType(value)}
          options={SOURCE_TYPE_OPTIONS}
        />
        {canWrite && (
          <Button type="primary" data-testid="add-module" onClick={() => openModuleModal()}>
            新增模块
          </Button>
        )}
        {canWrite && (
          <Button
            data-testid="derive-from-document"
            onClick={() => setDeriveModalOpen(true)}
          >
            从文档推导
          </Button>
        )}
        <Button onClick={() => reload().catch((error) => message.error(errorMessage(error)))}>
          刷新
        </Button>
        <Select
          data-testid="baseline-status-filter"
          style={{ width: 120 }}
          value={statusFilter}
          onChange={(value: BaselineStatusFilter) => setStatusFilter(value)}
          options={STATUS_FILTER_OPTIONS}
        />
      </Space>

      {/* 左树 + 右侧常驻详情面板（spec §6.1）。
          工具栏留在上面全宽，不进两栏——e2e 的 `_filter_select` 按
          「搜索框所在的 Space」定位筛选项，把工具栏挪进别的容器会打破它。
          宽屏并排，窄屏（容器 < 约 716px）自动上下堆叠。 */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 16,
          alignItems: 'flex-start',
          width: '100%',
        }}
      >
        <div style={{ flex: '0 0 400px', minWidth: 280, maxWidth: '100%' }}>
          {modules.length === 0 ? (
            <Typography.Text type="secondary">
              还没有模块结构。{canWrite ? '先新增模块，再在其下建功能与功能点。' : ''}
            </Typography.Text>
          ) : (
            <Tree
              treeData={treeData}
              // T167：给树挂 testid——e2e 要断言「树上没有长文本」
              // 时只能取整棵树的 inner_text，原来靠 `.ant-tree` 这个
              // antd 内部类名定位。
              data-testid="baseline-tree"
              // T164：三级节点各带图标（文件夹 / 文档 / 文件），层级更直观
              showIcon
              // T167：展开箭头挂 testid（`tree-expand-{type}-{真实主键}`），
              // e2e 不必再爬 `.ant-tree-switcher` 这种脆弱的 DOM 路径
              switcherIcon={renderBaselineSwitcher}
              selectedKeys={selectedKey ? [selectedKey] : []}
              onSelect={(keys, info) => {
                // 再点一次已选中的节点时 antd 给的是空 keys——保持当前选中不动，
                // 免得详情面板突然空掉（用户想看的是「刚才那个东西」）。
                if (!keys.length) return
                setSelected((info.node as BaselineDataNode).entity ?? null)
                // 12.8 期 T162.5：切换节点后把详情面板拉回视口顶部，
                // 否则树滚到底部时点节点，用户还得手动滚回上面才看得见详情。
                resetPanelScroll()
              }}
              expandedKeys={expandedKeys}
              onExpand={(keys) => {
                const next = keys.map((key) => key.toString())
                setExpandedKeys(next)
                // 记住用户手动收起的模块，reload 后不再强行展开
                const nextSet = new Set(next)
                for (const key of collapsedRef.current) {
                  if (key.startsWith('m-') && nextSet.has(key)) collapsedRef.current.delete(key)
                }
                for (const key of expandedKeys) {
                  if (key.startsWith('m-') && !nextSet.has(key)) collapsedRef.current.add(key)
                }
              }}
              loadData={(node) =>
                node.key.toString().startsWith('f-')
                  ? loadPoints(Number(node.key.toString().slice(2)))
                  : Promise.resolve()
              }
            />
          )}
        </div>

        <div
          ref={panelRef}
          style={{
            flex: '1 1 300px',
            minWidth: 280,
            minHeight: 200,
            // 12.8 期 T162.5：让面板自己成为滚动容器（理由见 resetPanelScroll 的注释）。
            // `sticky` + `maxHeight` + `overflowY` 三者缺一不可：
            // - sticky：页面向下滚时面板贴在视口里，左树照常滚，互不干扰；
            // - maxHeight：面板比视口还高时留出边界，否则底部内容永远够不着；
            // - overflowY：让超高内容在面板内部滚动，而不是把整页撑长。
            position: 'sticky',
            top: 8,
            alignSelf: 'flex-start',
            maxHeight: 'calc(100vh - 16px)',
            overflowY: 'auto',
          }}
        >
          <BaselineDetailPanel
            selected={selectedEntity}
            documentNames={documentNames}
            /*
             * 17 期（17-14）：三层共用同一个生效 revision 版本号。
             * `revisions` 拉取时已带 `status:'approved'` 过滤（见 reloadRevisions）→
             * 直接取 `revisions[0]`，不再二次筛；列表为空 → `null` → 面板显示「待分配」。
             */
            revisionVersionNo={revisions[0]?.version_no ?? null}
          />
        </div>
      </div>

      <BaselineDeriveModal
        open={deriveModalOpen}
        projectId={projectId}
        onClose={() => setDeriveModalOpen(false)}
        onDerived={(detail) => setDeriveDetail(detail)}
      />

      <BaselineDeriveDrawer
        open={deriveDetail !== null}
        projectId={projectId}
        detail={deriveDetail}
        onClose={() => setDeriveDetail(null)}
        onAdopted={() => {
          reload().catch((error) => message.error(errorMessage(error)))
        }}
      />

      <BaselineTreeDialogs
        canWrite={canWrite}
        modules={modules}
        functions={functions}
        revisions={revisions}
        entityLabels={entityLabels}
        moduleModal={moduleModal}
        functionModal={functionModal}
        pointModal={pointModal}
        labelModal={labelModal}
        clearModal={clearModal}
        notEmptyModal={notEmptyModal}
        migrateModal={migrateModal}
        onCancelModule={() => setModuleModal({ open: false })}
        onSubmitModule={submitModule}
        onCancelFunction={() => setFunctionModal({ open: false })}
        onSubmitFunction={submitFunction}
        onCancelPoint={() => setPointModal({ open: false })}
        onSubmitPoint={submitPoint}
        onCloseLabel={() => setLabelModal({ open: false })}
        onSubmitLabel={submitLabel}
        onClearLabel={(label) => setClearModal({ open: true, label })}
        onCancelClear={() => setClearModal({ open: false })}
        onSubmitClear={submitClear}
        onCancelNotEmpty={() => setNotEmptyModal({ open: false })}
        onMigrateFromNotEmpty={(module) => {
          setNotEmptyModal({ open: false })
          openMigrateModal(module)
        }}
        onDeleteWithFunctions={(module) => void removeModuleWithFunctions(module)}
        onCancelMigrate={() => setMigrateModal({ open: false })}
        onSubmitMigrate={submitMigrate}
      />
    </div>
  )
}
