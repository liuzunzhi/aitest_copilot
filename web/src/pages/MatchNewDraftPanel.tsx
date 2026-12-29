import {
  Alert,
  App as AntdApp,
  Button,
  Input,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useEffect, useMemo, useState } from 'react'

import {
  adoptNewDraft,
  fetchNewDrafts,
  listBaselineModules,
  skipNewDraft,
  updateNewDraft,
} from '../api'
import type { BaselineModule, NewDraft } from '../api'
import { errorMessage } from '../api/client'
import MatchDraftAdoptModal, { ModuleOptionLabel } from './MatchDraftAdoptModal'
import type {
  AdoptFormValue,
  ModuleOption,
  ParentChoice,
} from './MatchDraftAdoptModal'
import MatchDraftDetailDrawer from './MatchDraftDetailDrawer'

interface Props {
  projectId: number
  analysisId: number
  /** 采纳是写操作（成员即可），这里沿用页面既有的管理员口径。 */
  canWrite: boolean
  /** 章节 id → 标题（行内编辑「归属章节」的选项）。 */
  chapterTitles: Record<number, string>
}

/** 单行编辑态（**同一时刻只编辑一行**：多行同时编辑会让「保存」归属不清）。 */
interface EditingState {
  id: number
  name: string
  description: string
  sourceChapterId: number | null
}

/** 18 期 T302 / AC-515：草稿视图筛选（全部 = pending + adopted 合并；后端仅支持单状态）。 */
type DraftStatusFilter = 'all' | 'pending' | 'adopted'

/** 采纳结果回执（顶部 Alert）。 */
interface AdoptReceipt {
  succeeded: number
  failed: number
  failures: string[]
}

const ENTITY_TYPE_LABEL: Record<string, string> = {
  function: '功能',
  feature_point: '功能点',
  process_scenario: '流程场景',
}

/**
 * Tab ②「新增实体」：匹配阶段判为 `new` 的实体队列（15 期 T241 · AC-391 / R14）。
 *
 * **写路径零新建**：采纳走既有 `POST /new-drafts/{id}/adopt`
 * （建实体 + 写 `new` 标签 + 审计都在那一条链路上）。
 *
 * **为什么每行都要选「所属模块」**：功能草稿必须挂在模块下，后端 `parent_id`
 * 缺省会直接 400 `ADOPT_TARGET_INVALID`。把选择放在行内（而不是全局一个），
 * 是因为同一批新增实体可能属于不同模块。
 *
 * **「所属模块」允许输入全新模块名（15 期 T246）**：
 * 原来这里只能从**基线已有模块**里选——全新模块里的新功能、
 * 或模型没正确映射到已有模块时，**用户根本没法选**（阻断级缺陷）。
 * 现在可以**直接敲一个模块名**：
 * - 输入的名字**已存在** → 采纳时**复用**那个模块；
 * - 输入的名字**不存在** → 采纳时**自动建一个同名新模块**再挂上去。
 *
 * **行内编辑**：草稿名 / 描述 / 归属章节复用既有 `PATCH /new-drafts/{id}`；
 * 保存后重新拉列表（**不刷新页面**），保证看到的是后端真实值。
 *
 * **「丢弃」入口**（T244 旧轨退役时补齐）：旧轨草稿面板的三个动作
 * ——编辑 / 采纳 / **丢弃**——在新链路**一个都不能少**，
 * 否则模型误判的新增实体无法标为「已跳过」，草稿会永远挂在待处理队列里。
 */
export default function MatchNewDraftPanel({
  projectId,
  analysisId,
  canWrite,
  chapterTitles,
}: Props) {
  const { message } = AntdApp.useApp()

  const [drafts, setDrafts] = useState<NewDraft[]>([])
  const [modules, setModules] = useState<BaselineModule[]>([])
  // 初值 `true`：effect 里不写 `setLoading(true)`（避免 set-state-in-effect 警告）
  const [loading, setLoading] = useState(true)
  const [adopting, setAdopting] = useState(false)
  const [selectedIds, setSelectedIds] = useState<number[]>([])
  const [editing, setEditing] = useState<EditingState | null>(null)
  /** 18 期 T302：默认「全部」——采纳后已采纳行留在表格里，刷新仍可见。 */
  const [statusFilter, setStatusFilter] = useState<DraftStatusFilter>('all')
  /** 18 期 T302 / AC-515：采纳成功回执（已采纳 N / 失败 M）。 */
  const [adoptReceipt, setAdoptReceipt] = useState<AdoptReceipt | null>(null)
  /** 正在丢弃的草稿 id（**行级 loading**，避免整表转圈）。 */
  const [skippingId, setSkippingId] = useState<number | null>(null)
  /** 草稿 id → 采纳时挂的父级（模块 / 功能）。 */
  const [parents, setParents] = useState<Record<number, ParentChoice>>({})
  /**
   * **待采纳的草稿**（打开采纳弹窗时的快照）。
   *
   * **为什么存快照而不是每次从 `drafts` 现取**：弹窗里用户可能**改值**，
   * 列表若在弹窗打开期间被刷新（reloadToken 变化）→ 现取会拿到**不同的行**
   * → 弹窗里的编辑对象与最终采纳的对象**对不上**。
   */
  const [adoptTargets, setAdoptTargets] = useState<NewDraft[]>([])
  /** 递增触发重拉（保存 / 采纳后刷新列表，**不刷新页面**）。 */
  const [reloadToken, setReloadToken] = useState(0)
  /**
   * 正在查看详情的草稿（**只放 id**——抽屉自己拉详情）。
   *
   * **为什么放 id 不放整行对象**：抽屉要按 `source_match_result_id`
   * 调 `GET /match-results/{id}` 取上下文——**只有列表行里那个指针**
   * 能定位到它。
   */
  const [detailDraft, setDetailDraft] = useState<NewDraft | null>(null)

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const modulePromise = listBaselineModules(projectId, { page_size: 200 })
        let items: NewDraft[]
        if (statusFilter === 'all') {
          // 18 期 T302：后端只支持单状态 → pending + adopted 两次查询后合并
          // （复用既有 `new-drafts?status=`，后端零改）。
          const [pendingPage, adoptedPage] = await Promise.all([
            fetchNewDrafts(projectId, analysisId, {
              status: 'pending',
              page_size: 200,
            }),
            fetchNewDrafts(projectId, analysisId, {
              status: 'adopted',
              page_size: 200,
            }),
          ])
          items = [...pendingPage.items, ...adoptedPage.items].sort(
            (a, b) => a.id - b.id,
          )
        } else {
          const page = await fetchNewDrafts(projectId, analysisId, {
            status: statusFilter,
            page_size: 200,
          })
          items = page.items
        }
        const modulePage = await modulePromise
        if (cancelled) return
        setDrafts(items)
        setModules(modulePage.items)
      } catch (error) {
        if (!cancelled) message.error(errorMessage(error))
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [projectId, analysisId, message, reloadToken, statusFilter])

  function refresh() {
    setLoading(true)
    setReloadToken((value) => value + 1)
  }

  function changeStatusFilter(next: DraftStatusFilter) {
    if (next === statusFilter) return
    setLoading(true)
    setStatusFilter(next)
    setSelectedIds([])
    setEditing(null)
  }

  const moduleOptions = useMemo(
    () => modules.map((item) => ({ value: item.id, label: item.name })),
    [modules],
  )
  const chapterOptions = useMemo(
    () =>
      Object.entries(chapterTitles).map(([id, title]) => ({
        value: Number(id),
        label: title,
      })),
    [chapterTitles],
  )

  /**
   * 一条草稿的「所属模块」候选项（**15 期 T246**；**16 期 T280 改干净名 + 独立 Tag**）。
   *
   * **三条来源合并**：
   * 1. **基线已有模块**（选中即复用）；
   * 2. **模型给的目标模块名**（`parent_module_name`）——它**可能不存在于基线**
   *    （模型判「新增」且找不到对应模块），显式列出来并标 **`新建`** Tag；
   * 3. **用户刚敲进去的名字**（`onSearch` 写入的那一个，同样标 `新建`）。
   *
   * **16 期 T280（AC-462）**：option label 改成**干净名**（不再拼 `（将新建）`）；
   * 「新建」与「AI 推导」是**两个独立 `Tag`**（放进 option label——
   * 选中后它同时就是「显示值」的一部分，见 `ModuleOptionLabel`）。
   *
   * **同名时只列一次**（已有模块优先）——避免同一个名字出现两项：
   * 用户选了「新建」结果后端却复用了老模块，行为不可预期。
   *
   * **value 统一是字符串**：已有模块用 id 的字符串，
   * 新模块用 `new:<名字>`——`Select` 的 value 类型单一才不会出类型坑。
   */
  function moduleOptionsFor(row: NewDraft): ModuleOption[] {
    const typed = parents[row.id]?.moduleName?.trim()
    const suggested = row.parent_module_name?.trim()
    const isAiSuggested = row.module_name_source === 'ai_suggested'
    const testId = `match-draft-parent-tag-${row.id}`
    const options: ModuleOption[] = moduleOptions.map((item) => ({
      value: String(item.value),
      name: item.label,
      label: (
        <ModuleOptionLabel
          name={item.label}
          isAi={isAiSuggested && !!suggested && item.label === suggested}
          testId={testId}
        />
      ),
    }))
    for (const name of [typed, suggested]) {
      if (!name) continue
      if (modules.some((item) => item.name === name)) continue
      if (options.some((item) => item.value === `new:${name}`)) continue
      options.unshift({
        value: `new:${name}`,
        name,
        label: (
          <ModuleOptionLabel
            name={name}
            isNew
            isAi={isAiSuggested && name === suggested}
            testId={testId}
          />
        ),
      })
    }
    return options
  }

  /**
   * 行内「所属模块」的**显示值**（**16 期 T280 · AC-463 行内预填**）。
   *
   * 优先级：**用户手动选过**（`parents[row.id]`）> **AI 建议名**（`parent_module_name`）。
   * 预填**只是默认值**：下拉仍可打开、可改选已有模块、可手输新模块名（不锁输入）。
   * 与弹窗 `defaultModuleValue` 同序；行内只改 state，
   * **落库仍只走弹窗**（15.6 期 D15 不动）。
   */
  function currentParentValue(row: NewDraft): string | undefined {
    const choice = parents[row.id]
    if (choice?.moduleName) return `new:${choice.moduleName}`
    if (choice?.moduleId) return String(choice.moduleId)
    const suggested = row.parent_module_name?.trim()
    if (!suggested) return undefined
    const existing = modules.find((item) => item.name === suggested)
    return existing ? String(existing.id) : `new:${suggested}`
  }

  /** 把候选项的 value 解析成「已有模块 id」或「新模块名」。 */
  function parseParentValue(value: string | number): ParentChoice {
    const text = String(value)
    if (text.startsWith('new:')) {
      return { moduleName: text.slice(4) }
    }
    return { moduleId: Number(value) }
  }

  function beginEdit(row: NewDraft) {
    setEditing({
      id: row.id,
      name: row.name,
      description: row.description ?? '',
      sourceChapterId: row.source_chapter_id,
    })
  }

  async function saveEditing() {
    if (!editing) return
    const name = editing.name.trim()
    if (!name) {
      message.warning('草稿名不能为空')
      return
    }
    try {
      await updateNewDraft(projectId, editing.id, {
        name,
        description: editing.description.trim() || null,
        source_chapter_id: editing.sourceChapterId,
      })
      message.success('已保存')
      setEditing(null)
      refresh()
    } catch (error) {
      message.error(errorMessage(error))
    }
  }

  /**
   * 点【采纳并写入基线】→ **先开弹窗**（15.6 期 T268.3.2 · D15）。
   *
   * **为什么不再直接采纳**：D15 要求「**采纳弹窗内可改三个字段**」——
   * AI 推的**默认值**（名字 / 描述 / 归属模块）**大概率对、细节可能不对**。
   * 直接采纳 = 用户**没机会调整**。
   *
   * **「未选所属模块」不在这里拦**：弹窗里**有下拉框**，
   * 用户可以在弹窗里选 / 改（弹窗默认值已预填 AI 推导的那个）。
   */
  function openAdoptModal() {
    const items = drafts.filter(
      (draft) =>
        draft.status === 'pending' && selectedIds.includes(draft.id),
    )
    if (!items.length) {
      message.warning('请先勾选要采纳的草稿')
      return
    }
    setAdoptTargets(items)
  }

  /**
   * 弹窗点【确认采纳】→ 逐条调采纳端点。
   *
   * **覆盖参数**（`name` / `description`）：弹窗里**没改**的字段传的就是
   * **草稿行的原值**（默认值）→ 后端拿它当覆盖值，落库结果与「不覆盖」逐字相同。
   * **清空描述** → 传空串 → 后端按「不覆盖」处理（plan §2.7.2 的覆盖语义表）。
   */
  async function confirmAdopt(values: AdoptFormValue[]) {
    setAdopting(true)
    let succeeded = 0
    const failures: string[] = []
    for (const item of values) {
      const draft = adoptTargets.find((row) => row.id === item.draftId)
      try {
        await adoptNewDraft(projectId, item.draftId, {
          // **两种形态都给**：后端 `parent_id` 优先，
          // 没有 id 时才用 `parent_module_name`（同名复用 / 不存在则自动新建）。
          parent_id: item.moduleId ?? null,
          parent_module_name: item.moduleName ?? null,
          // **人工调整**（D15）：改过的值覆盖，没改的传草稿原值。
          name: item.name,
          description: item.description,
        })
        succeeded += 1
      } catch (error) {
        failures.push(`${draft?.name ?? item.draftId}：${errorMessage(error)}`)
      }
    }
    setAdopting(false)
    // 18 期 T302 / AC-515：顶部回执（已采纳 N / 失败 M）+ 保留已采纳行可见。
    setAdoptReceipt({
      succeeded,
      failed: failures.length,
      failures,
    })
    if (succeeded) message.success(`已采纳并写入基线 ${succeeded} 条`)
    if (failures.length) message.error(failures[0])
    setSelectedIds([])
    setAdoptTargets([])
    if (succeeded > 0) {
      // 即使在「待处理」筛选下采纳，也切回「全部」让已采纳行留在表里（不空表）；
      // 刷新后默认「全部」仍可见（复用 new-drafts?status=adopted）。
      setLoading(true)
      setStatusFilter('all')
    }
    refresh()
  }

  /**
   * 丢弃一条草稿（**T244 旧轨退役时补齐**）。
   *
   * **为什么必须有**：旧轨草稿面板有「编辑 / 采纳 / **丢弃**」三个动作，
   * 退役后新链路 Tab ② 若只留前两个，**丢弃能力就丢了**——
   * 用户没法把模型误判的新增实体标成「已跳过」，草稿会永远挂在待处理队列里。
   *
   * **复用既有端点** `POST /new-drafts/{id}/skip`（`status='skipped'`，行不删），
   * **零新增后端**。
   */
  async function skip(draft: NewDraft) {
    setSkippingId(draft.id)
    try {
      await skipNewDraft(projectId, draft.id)
      message.success('已丢弃该草稿')
      setSelectedIds((current) => current.filter((id) => id !== draft.id))
      refresh()
    } catch (error) {
      message.error(errorMessage(error))
    } finally {
      setSkippingId(null)
    }
  }

  const columns: ColumnsType<NewDraft> = [
    {
      title: '草稿名',
      key: 'name',
      width: 220,
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Input
            value={editing.name}
            onChange={(event) =>
              setEditing({ ...editing, name: event.target.value })
            }
            data-testid={`match-draft-name-${row.id}`}
          />
        ) : (
          <Space size={4}>
            <span data-testid={`match-draft-title-${row.id}`}>{row.name}</span>
            {row.status === 'adopted' ? (
              <Tag
                color="default"
                style={{ opacity: 0.6 }}
                data-testid={`match-draft-adopted-${row.id}`}
              >
                已采纳
              </Tag>
            ) : null}
          </Space>
        ),
    },
    {
      title: '类型',
      dataIndex: 'entity_type',
      width: 90,
      render: (value: string) => (
        <Tag>{ENTITY_TYPE_LABEL[value] ?? value}</Tag>
      ),
    },
    {
      title: '归属章节',
      key: 'chapter',
      width: 190,
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Select
            style={{ width: '100%' }}
            value={editing.sourceChapterId ?? undefined}
            placeholder="选择章节"
            options={chapterOptions}
            showSearch
            optionFilterProp="label"
            onChange={(value) =>
              setEditing({ ...editing, sourceChapterId: value })
            }
            data-testid={`match-draft-chapter-${row.id}`}
          />
        ) : (
          <span>
            {row.source_chapter_title ??
              (row.source_chapter_id != null
                ? chapterTitles[row.source_chapter_id] ?? `章节 #${row.source_chapter_id}`
                : '—')}
          </span>
        ),
    },
    {
      title: '所属模块',
      key: 'parent',
      width: 190,
      render: (_: unknown, row) => (
        <Select
          style={{ width: '100%' }}
          // **值有两种形态**：已有模块的 id，或「用户敲的模块名」。
          // 统一用字符串承载，靠 `new:` 前缀区分两种语义
          // （见 `ParentChoice` 的注释）。
          // **16 期 T280（AC-463）**：未手选时回退 AI 建议名（预填默认值）。
          value={currentParentValue(row)}
          placeholder="选择或输入模块名"
          options={moduleOptionsFor(row)}
          showSearch
          // **按纯文本名过滤**（`options` 的默认值是 `value`；16 期 T280 起
          // `label` 已是 ReactNode，改按 `name` 过滤，否则搜不到中文）。
          optionFilterProp="name"
          // **允许输入新模块名**（15 期 T246）：
          // 用户敲的字直接作为「新建模块」的候选项补进下拉，
          // 选中它 → 采纳时后端**同名复用、不存在就自动新建**。
          onSearch={(text) => {
            const typed = text.trim()
            if (!typed) return
            setParents((prev) => ({
              ...prev,
              [row.id]: { moduleName: typed },
            }))
          }}
          onChange={(value) =>
            setParents((prev) => ({
              ...prev,
              [row.id]: parseParentValue(value),
            }))
          }
          disabled={
            !canWrite ||
            row.entity_type !== 'function' ||
            row.status === 'adopted'
          }
          data-testid={`match-draft-parent-${row.id}`}
        />
      ),
    },
    {
      title: '描述',
      key: 'description',
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Input.TextArea
            autoSize={{ minRows: 1, maxRows: 3 }}
            value={editing.description}
            onChange={(event) =>
              setEditing({ ...editing, description: event.target.value })
            }
            data-testid={`match-draft-desc-${row.id}`}
          />
        ) : (
          <Space direction="vertical" size={2} style={{ maxWidth: 320 }}>
            {/*
             * **AI 推导标识**（15.5 期 T257 · AC-428）：
             * 描述是 AI 从原文补出来的时，**灰字**显示 + 一个「AI 推导」标签，
             * 让用户一眼看出「这句不是原文里写的」。
             *
             * **不做成醒目色**：描述本身可能是**用户编辑过**的
             * （T256 只在创建时写初值，之后以用户值为准）——
             * 标成醒目色会误导用户以为「这条是 AI 的、别信」。
             */}
            <Typography.Text
              type={row.description ? undefined : 'secondary'}
              ellipsis
              style={{ display: 'inline-block' }}
              data-testid={`match-draft-description-${row.id}`}
            >
              {row.description || '—'}
            </Typography.Text>
            {row.description && row.source_match_result_id != null ? (
              <Tag color="default" style={{ marginInlineEnd: 0 }}>
                AI 推导
              </Tag>
            ) : null}
          </Space>
        ),
    },
    {
      title: '置信度',
      dataIndex: 'confidence',
      width: 90,
      render: (value: number | null) => (value == null ? '—' : value.toFixed(2)),
    },
    {
      title: '操作',
      key: 'actions',
      width: 170,
      render: (_: unknown, row) =>
        editing?.id === row.id ? (
          <Space size={4}>
            <Button
              size="small"
              type="link"
              onClick={saveEditing}
              data-testid={`match-draft-save-${row.id}`}
            >
              保存
            </Button>
            <Button size="small" type="link" onClick={() => setEditing(null)}>
              取消
            </Button>
          </Space>
        ) : (
          <Space size={4}>
            {/*
             * 【详情】（15.5 期 T257 · AC-428）：打开草稿详情抽屉。
             *
             * **存量草稿禁用 + Tooltip**：`source_match_result_id` 为 null
             * = 这条草稿来自 15.5 之前，**没有原文上下文可看**。
             *
             * **Tooltip 必须挂外层 `span`**：antd 的 `disabled` 按钮
             * **不派发鼠标事件**，直接挂在按钮上 Tooltip 永远不弹
             * （`specs/验证约定.md` §4.4.2）。
             */}
            <span>
              <Tooltip
                title={
                  row.source_match_result_id == null
                    ? '该草稿来自 15.5 之前，没有原文上下文'
                    : undefined
                }
              >
                <Button
                  size="small"
                  type="link"
                  disabled={row.source_match_result_id == null}
                  onClick={() => setDetailDraft(row)}
                  data-testid={`match-draft-detail-${row.id}`}
                >
                  详情
                </Button>
              </Tooltip>
            </span>
            <Button
              size="small"
              disabled={!canWrite || row.status === 'adopted'}
              onClick={() => beginEdit(row)}
              data-testid={`match-draft-edit-${row.id}`}
            >
              编辑
            </Button>
            {/* 丢弃（**T244 补齐旧轨的丢弃能力**，见上面 skip() 的注释） */}
            <Popconfirm
              title="丢弃这条草稿？"
              description="丢弃后该草稿不会再出现在待处理列表，行仍保留可追溯。"
              okText="丢弃"
              okButtonProps={{ danger: true }}
              cancelText="取消"
              disabled={!canWrite || row.status === 'adopted'}
              onConfirm={() => void skip(row)}
            >
              <Button
                size="small"
                type="link"
                danger
                loading={skippingId === row.id}
                disabled={!canWrite || row.status === 'adopted'}
                data-testid={`match-draft-skip-${row.id}`}
              >
                丢弃
              </Button>
            </Popconfirm>
          </Space>
        ),
    },
  ]

  return (
    <div data-testid="match-drafts-panel">
      {adoptReceipt ? (
        <div data-testid="match-draft-adopt-receipt" style={{ marginBottom: 8 }}>
          <Alert
            type={adoptReceipt.failed > 0 ? 'warning' : 'success'}
            showIcon
            closable
            onClose={() => setAdoptReceipt(null)}
            message={`已采纳 ${adoptReceipt.succeeded} 条 / 失败 ${adoptReceipt.failed} 条`}
            description={
              adoptReceipt.failures.length
                ? adoptReceipt.failures.slice(0, 3).join('；')
                : undefined
            }
          />
        </div>
      ) : null}
      <Space style={{ marginBottom: 8 }} data-testid="match-draft-status-filter">
        <Button
          size="small"
          type={statusFilter === 'all' ? 'primary' : 'default'}
          onClick={() => changeStatusFilter('all')}
          data-testid="match-draft-filter-all"
        >
          全部
        </Button>
        <Button
          size="small"
          type={statusFilter === 'pending' ? 'primary' : 'default'}
          onClick={() => changeStatusFilter('pending')}
          data-testid="match-draft-filter-pending"
        >
          待处理
        </Button>
        <Button
          size="small"
          type={statusFilter === 'adopted' ? 'primary' : 'default'}
          onClick={() => changeStatusFilter('adopted')}
          data-testid="match-draft-filter-adopted"
        >
          已采纳
        </Button>
      </Space>
      <Table<NewDraft>
        rowKey="id"
        columns={columns}
        dataSource={drafts}
        loading={loading}
        pagination={false}
        size="small"
        rowSelection={{
          selectedRowKeys: selectedIds,
          onChange: (keys) => setSelectedIds(keys.map((key) => Number(key))),
          getCheckboxProps: (row) => ({
            disabled: row.status !== 'pending',
          }),
        }}
        locale={{
          emptyText:
            statusFilter === 'adopted'
              ? '本轮没有已采纳的新增实体'
              : statusFilter === 'pending'
                ? '本轮没有待处理的新增实体'
                : '本轮没有待处理或已采纳的新增实体',
        }}
        data-testid="match-draft-table"
      />
      <Space style={{ marginTop: 8 }}>
        <Button
          type="primary"
          loading={adopting}
          disabled={!canWrite || !selectedIds.length}
          onClick={openAdoptModal}
          data-testid="match-adopt-btn"
        >
          采纳并写入基线 ({selectedIds.length})
        </Button>
        <Button
          disabled={!selectedIds.length}
          onClick={() => setSelectedIds([])}
          data-testid="match-draft-clear-btn"
        >
          清空选择
        </Button>
      </Space>

      {/*
       * 详情抽屉（15.5 期 T257 · AC-428）。
       *
       * **按 `key` 重挂载**：切草稿时组件重新挂载，
       * 抽屉里的 `detail` 状态自然清空——**不会把上一条的上下文
       * 显示成这一条的**（那种「串味」比空白更糟）。
       */}
      {/*
       * **采纳弹窗**（15.6 期 T268.3.2 · D15「人工调整」· AC-458）。
       *
       * **强制确认**：采纳是**不可逆**的写操作（草稿变 `adopted`、
       * 实体建出来、标签写下去）——没有确认等于没有后悔药（D10）。
       *
       * **弹窗里的三个字段都可改**：实体名 / 实体描述 / 所属模块。
       */}
      <MatchDraftAdoptModal
        open={adoptTargets.length > 0}
        drafts={adoptTargets}
        modules={modules}
        parents={parents}
        onCancel={() => setAdoptTargets([])}
        onConfirm={confirmAdopt}
      />

      <MatchDraftDetailDrawer
        key={detailDraft?.id ?? 'none'}
        open={detailDraft != null}
        projectId={projectId}
        analysisId={analysisId}
        draftName={detailDraft?.name ?? ''}
        resultId={detailDraft?.source_match_result_id ?? null}
        onClose={() => setDetailDraft(null)}
      />
    </div>
  )
}
