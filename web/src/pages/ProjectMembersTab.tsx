import { useState } from 'react'
import {
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
} from 'antd'
import type { ColumnsType } from 'antd/es/table'

import type { Application, Member } from '../api'

const PROJECT_ROLE_LABELS: Record<string, string> = {
  project_admin: '项目管理员',
  member: '成员',
  guest: '访客',
}

/**
 * 审批通过时可授予的角色白名单——必须与后端
 * `app/projects/apply_service.py` 的 `GRANTABLE_ROLES` 逐字一致，
 * 否则前端能选、后端报 INVALID_ROLE_ASSIGNMENT。
 */
const GRANTABLE_ROLES = ['project_admin', 'member', 'guest'] as const

const APPLICATION_STATUS_LABELS: Record<string, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已驳回',
  withdrawn: '已撤回',
  closed: '已关闭',
}

const STATUS_COLORS: Record<string, string> = {
  pending: 'orange',
  approved: 'green',
  rejected: 'red',
  withdrawn: 'default',
  closed: 'default',
}

interface Props {
  members: Member[]
  applications: Application[]
  /** 写入口限项目管理员（后端 403 NOT_PROJECT_ADMIN）。 */
  canManage: boolean
  /** 返回 true 表示添加成功——失败时弹窗保持打开（原行为）。 */
  onSubmitAddMember: (userId: number, role: string) => Promise<boolean>
  onChangeRole: (member: Member, role: string) => Promise<void>
  onRemoveMember: (member: Member) => Promise<void>
  /** 审批通过申请：role 为授予的角色（后端 approve 必填）。返回 false 表示失败，弹窗保持打开。 */
  onApproveApplication: (application: Application, role: string) => Promise<boolean>
  /** 驳回申请：reason 为驳回理由（后端 reject 必填）。返回 false 表示失败，弹窗保持打开。 */
  onRejectApplication: (application: Application, reason: string) => Promise<boolean>
}

/**
 * 「成员」Tab 的**二级子菜单**外壳。
 *
 * 「申请」原先是第 6 个顶层 Tab，11 期把它合并进「成员」——
 * PRD 里「成员」与「申请」本来就是同一件事的两面（谁能进项目 / 谁想进项目），
 * 拆成两个顶层 Tab 反而割裂。
 *
 * **`defaultActiveKey="members"`**：现有用户路径不变——
 * 进来还是先看到成员列表（`member-table` 在 `test_smoke.py` /
 * `test_projects_ui.py` / `test_access_ui.py` 三处被直接断言可见）。
 *
 * **子 Tab label 用 `data-testid` 包裹**：antd 两层 `Tabs` 都用 `role="tab"`，
 * 且 Playwright 的 `get_by_role(name=)` 默认是**子串匹配**——
 * 顶层「成员」与内层「成员列表」名字互相包含，e2e 必须用
 * `get_by_test_id` 精确定位子 Tab（照抄 `process-baseline-subtab-*` 的做法）。
 *
 * **顶层 Tab 仍然是 8 个**：内层二级 Tabs 在 e2e 计数时**不计入顶层**——
 * 断言顶层要写 `get_by_role("tablist").first.get_by_role("tab")`。
 *
 * **受控组件**：`members` / `applications` 与所有写操作由父组件持有
 * （`canManage` 依赖 `myRole`，而 `myRole` 来自 `members`），
 * 这里只负责渲染与交互，避免重复请求成员列表。
 */
export default function ProjectMembersTab({
  members,
  applications,
  canManage,
  onSubmitAddMember,
  onChangeRole,
  onRemoveMember,
  onApproveApplication,
  onRejectApplication,
}: Props) {
  const [adding, setAdding] = useState(false)
  const [form] = Form.useForm<{ user_id: number; role: string }>()
  // 审批弹窗状态：正在审批 / 正在驳回的申请 + 驳回理由草稿
  const [approving, setApproving] = useState<Application | null>(null)
  const [approveRole, setApproveRole] = useState<string>('member')
  const [rejecting, setRejecting] = useState<Application | null>(null)
  const [rejectReason, setRejectReason] = useState('')
  const [rejectError, setRejectError] = useState('')

  const memberColumns: ColumnsType<Member> = [
    { title: '用户名', dataIndex: 'username' },
    {
      title: '角色',
      dataIndex: 'role',
      width: 200,
      render: (role: string, member) =>
        canManage ? (
          <Select
            size="small"
            value={role}
            style={{ width: 140 }}
            onChange={(value) => onChangeRole(member, value)}
            options={Object.entries(PROJECT_ROLE_LABELS).map(([value, label]) => ({
              value,
              label,
            }))}
          />
        ) : (
          (PROJECT_ROLE_LABELS[role] ?? role)
        ),
    },
    {
      title: '加入时间',
      dataIndex: 'joined_at',
      width: 200,
      render: (value: string) => new Date(value).toLocaleString(),
    },
    ...(canManage
      ? [
          {
            title: '操作',
            key: 'actions',
            width: 100,
            render: (_: unknown, member: Member) => (
              <Popconfirm
                title="确认移除该成员？"
                okText="移除"
                cancelText="取消"
                onConfirm={() => onRemoveMember(member)}
              >
                <Button size="small" danger>
                  移除
                </Button>
              </Popconfirm>
            ),
          },
        ]
      : []),
  ]

  const applicationColumns: ColumnsType<Application> = [
    {
      title: '申请人',
      dataIndex: 'applicant',
      render: (applicant: Application['applicant']) => applicant?.username ?? '—',
    },
    { title: '申请理由', dataIndex: 'reason' },
    {
      title: '期望角色',
      dataIndex: 'desired_role',
      width: 120,
      render: (role: string) => PROJECT_ROLE_LABELS[role] ?? role,
    },
    {
      title: '状态',
      dataIndex: 'status',
      width: 100,
      render: (status: string) => (
        <Tag color={STATUS_COLORS[status] ?? 'default'}>
          {APPLICATION_STATUS_LABELS[status] ?? status}
        </Tag>
      ),
    },
    // 审批写操作仅项目管理员可用（后端 approve / reject 要求 project_admin）
    ...(canManage
      ? [
          {
            title: '操作',
            key: 'actions',
            width: 160,
            render: (_: unknown, application: Application) =>
              application.status === 'pending' ? (
                <Space>
                  <Button
                    size="small"
                    type="primary"
                    data-testid="application-approve"
                    onClick={() => {
                      // 默认按申请的期望角色预选，管理员可在弹窗里改
                      setApproveRole(
                        (GRANTABLE_ROLES as readonly string[]).includes(
                          application.desired_role,
                        )
                          ? application.desired_role
                          : 'member',
                      )
                      setApproving(application)
                    }}
                  >
                    通过
                  </Button>
                  <Button
                    size="small"
                    danger
                    data-testid="application-reject"
                    onClick={() => {
                      setRejectReason('')
                      setRejectError('')
                      setRejecting(application)
                    }}
                  >
                    驳回
                  </Button>
                </Space>
              ) : (
                '—'
              ),
          },
        ]
      : []),
  ]

  async function submitAddMember() {
    const values = await form.validateFields()
    const ok = await onSubmitAddMember(values.user_id, values.role)
    // 失败时弹窗保持打开（用户能直接改值重试）——与原实现一致
    if (!ok) return
    setAdding(false)
    form.resetFields()
  }

  async function submitApprove() {
    if (!approving) return
    const ok = await onApproveApplication(approving, approveRole)
    // 失败时弹窗保持打开（用户能直接改角色重试）——与 onSubmitAddMember 一致
    if (!ok) return
    setApproving(null)
  }

  async function submitReject() {
    if (!rejecting) return
    // 后端 reject 的 reason 必填——前端先拦一道，避免提交空理由
    const reason = rejectReason.trim()
    if (!reason) {
      setRejectError('请填写驳回理由')
      return
    }
    const ok = await onRejectApplication(rejecting, reason)
    if (!ok) return
    setRejecting(null)
    setRejectReason('')
    setRejectError('')
  }

  return (
    <div>
      <Tabs
        defaultActiveKey="members"
        data-testid="project-members-subtab"
        items={[
          {
            key: 'members',
            label: <span data-testid="project-members-subtab-members">成员列表</span>,
            children: (
              <div>
                {canManage ? (
                  <Space style={{ marginBottom: 16 }}>
                    <Button type="primary" onClick={() => setAdding(true)}>
                      添加成员
                    </Button>
                  </Space>
                ) : null}
                <Table<Member>
                  rowKey="user_id"
                  columns={memberColumns}
                  dataSource={members}
                  pagination={false}
                  data-testid="member-table"
                />
              </div>
            ),
          },
          {
            key: 'applications',
            label: (
              <span data-testid="project-members-subtab-applications">加入申请</span>
            ),
            children: (
              <Table<Application>
                rowKey="id"
                columns={applicationColumns}
                dataSource={applications}
                pagination={false}
                data-testid="application-table"
              />
            ),
          },
        ]}
      />

      <Modal
        open={adding}
        title="添加成员"
        onCancel={() => setAdding(false)}
        onOk={submitAddMember}
        okText="添加"
        cancelText="取消"
        okButtonProps={{ 'data-testid': 'modal-ok' }}
        destroyOnHidden
      >
        <Form form={form} layout="vertical" initialValues={{ role: 'member' }} requiredMark={false}>
          <Form.Item
            name="user_id"
            label="用户 ID"
            rules={[{ required: true, message: '请输入用户 ID' }]}
          >
            <InputNumber min={1} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="role" label="角色" rules={[{ required: true }]}>
            <Select
              options={Object.entries(PROJECT_ROLE_LABELS).map(([value, label]) => ({
                value,
                label,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* 审批通过：需要确认授予的角色（后端 approve 的 role 必填且有白名单） */}
      <Modal
        open={approving !== null}
        title="通过加入申请"
        okText="确认通过"
        cancelText="取消"
        okButtonProps={{ 'data-testid': 'application-approve-ok' }}
        onCancel={() => setApproving(null)}
        onOk={submitApprove}
        destroyOnHidden
      >
        <Form layout="vertical" requiredMark={false}>
          <Form.Item label="申请人">
            {approving?.applicant?.username ?? '—'}
          </Form.Item>
          <Form.Item label="申请理由">
            {approving?.reason || '—'}
          </Form.Item>
          <Form.Item label="期望角色">
            {approving ? (PROJECT_ROLE_LABELS[approving.desired_role] ?? approving.desired_role) : '—'}
          </Form.Item>
          <Form.Item label="授予角色" required>
            <Select
              value={approveRole}
              onChange={setApproveRole}
              data-testid="application-approve-role"
              options={GRANTABLE_ROLES.map((value) => ({
                value,
                label: PROJECT_ROLE_LABELS[value],
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* 驳回：后端 reject 的 reason 必填 */}
      <Modal
        open={rejecting !== null}
        title="驳回加入申请"
        okText="确认驳回"
        cancelText="取消"
        okButtonProps={{ 'data-testid': 'application-reject-ok' }}
        onCancel={() => {
          setRejecting(null)
          setRejectReason('')
          setRejectError('')
        }}
        onOk={submitReject}
        destroyOnHidden
      >
        <Form layout="vertical" requiredMark={false}>
          <Form.Item label="申请人">
            {rejecting?.applicant?.username ?? '—'}
          </Form.Item>
          <Form.Item
            label="驳回理由"
            required
            validateStatus={rejectError ? 'error' : undefined}
            help={rejectError || undefined}
          >
            <Input.TextArea
              rows={3}
              value={rejectReason}
              data-testid="application-reject-reason"
              placeholder="请填写驳回理由"
              onChange={(event) => {
                setRejectReason(event.target.value)
                if (rejectError) setRejectError('')
              }}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
