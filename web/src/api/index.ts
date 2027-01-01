import { client } from './client'

export interface Project {
  id: number
  name: string
  description: string | null
  status: string
  role?: string
}

export interface Member {
  user_id: number
  username: string
  role: string
  joined_at: string
}

export interface Overview {
  member_count: number
  document_count: number
  baseline_count: number
  latest_execution: unknown | null
}

/** 工作台待办计数（PRD 2.3.1）。三项构成测试主链路的待评审队列。 */
export interface Todos {
  pending_baseline_reviews: number
  pending_test_point_reviews: number
  pending_test_case_reviews: number
  total: number
}

export interface Application {
  id: number
  project?: { id: number; name: string }
  applicant?: { id: number; username: string }
  reason: string
  desired_role: string
  status: string
  created_at: string
  reviewer?: { id: number; username: string } | null
  reviewed_at: string | null
  reject_reason: string | null
  closed_reason: string | null
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface Me {
  id: number
  username: string
  global_role: string
  must_change_password: boolean
}

export interface AdminUser {
  id: number
  username: string
  email: string | null
  phone: string | null
  status: string
  global_role: string
  created_at: string
}

export async function login(username: string, password: string): Promise<string> {
  const { data } = await client.post<{ access_token: string }>('/auth/login', {
    username,
    password,
  })
  return data.access_token
}

export async function logout(): Promise<void> {
  await client.post('/auth/logout')
}

export async function fetchMe(): Promise<Me> {
  const { data } = await client.get<Me>('/auth/me')
  return data
}

export async function listMyProjects(): Promise<Project[]> {
  const { data } = await client.get<Project[]>('/projects')
  return data
}

export async function listAvailableProjects(): Promise<Project[]> {
  const { data } = await client.get<Project[]>('/projects/available')
  return data
}

export async function createProject(name: string, description: string | null): Promise<Project> {
  const { data } = await client.post<Project>('/projects', { name, description })
  return data
}

export async function updateProject(
  projectId: number,
  changes: { name?: string; description?: string | null },
): Promise<Project> {
  const { data } = await client.patch<Project>(`/projects/${projectId}`, changes)
  return data
}

export async function archiveProject(projectId: number): Promise<void> {
  await client.post(`/projects/${projectId}/archive`)
}

export async function fetchOverview(projectId: number): Promise<Overview> {
  const { data } = await client.get<Overview>(`/projects/${projectId}/overview`)
  return data
}

export async function fetchTodos(projectId: number): Promise<Todos> {
  const { data } = await client.get<Todos>(`/projects/${projectId}/todos`)
  return data
}

export async function listMembers(projectId: number): Promise<Member[]> {
  const { data } = await client.get<Member[]>(`/projects/${projectId}/members`)
  return data
}

export async function addMember(projectId: number, userId: number, role: string): Promise<Member> {
  const { data } = await client.post<Member>(`/projects/${projectId}/members`, {
    user_id: userId,
    role,
  })
  return data
}

export async function updateMemberRole(
  projectId: number,
  userId: number,
  role: string,
): Promise<Member> {
  const { data } = await client.patch<Member>(`/projects/${projectId}/members/${userId}`, { role })
  return data
}

export async function removeMember(projectId: number, userId: number): Promise<void> {
  await client.delete(`/projects/${projectId}/members/${userId}`)
}

export async function listProjectApplications(
  projectId: number,
  params: { status?: string; page?: number; page_size?: number },
): Promise<Page<Application>> {
  const { data } = await client.get<Page<Application>>(`/projects/${projectId}/applications`, {
    params,
  })
  return data
}

export async function listMyApplications(
  params: { status?: string; page?: number; page_size?: number },
): Promise<Page<Application>> {
  const { data } = await client.get<Page<Application>>('/applications/mine', { params })
  return data
}

export async function listAllApplications(params: {
  project_id?: number
  status?: string
  applicant_id?: number
  page?: number
  page_size?: number
}): Promise<Page<Application>> {
  const { data } = await client.get<Page<Application>>('/admin/applications', { params })
  return data
}

export async function approveApplication(
  projectId: number,
  applicationId: number,
  role?: string,
): Promise<void> {
  await client.post(`/projects/${projectId}/applications/${applicationId}/approve`, { role })
}

export async function rejectApplication(
  projectId: number,
  applicationId: number,
  reason: string,
): Promise<void> {
  await client.post(`/projects/${projectId}/applications/${applicationId}/reject`, { reason })
}

export async function submitApplication(
  projectId: number,
  reason: string,
  desiredRole: string,
): Promise<void> {
  await client.post(`/projects/${projectId}/applications`, {
    reason,
    desired_role: desiredRole,
  })
}

export interface DocVersion {
  id: number
  version_no: number
  status: string
  chapter_count: number
  file_name: string
  file_size: number
  created_at: string
}

export interface DocumentItem {
  id: number
  name: string
  created_at: string
  version_count: number
  pending_count: number
  active_version: DocVersion | null
}

export interface Chapter {
  id: number
  seq: number
  level: number
  title: string
  content: string
  char_count: number
  children: Chapter[]
}

export interface Baseline {
  id: number
  version_no: number
  chapter_count: number
  created_at: string
  document_id: number
  document_name: string
  document_version_no: number
}

export async function listDocuments(projectId: number): Promise<DocumentItem[]> {
  const { data } = await client.get<DocumentItem[]>(`/projects/${projectId}/documents`)
  return data
}

export async function uploadDocument(
  projectId: number,
  file: File,
  documentId?: number,
): Promise<{ document: { id: number; name: string; version_count: number }; version: DocVersion }> {
  const body = new FormData()
  body.append('file', file)
  // 带 documentId 表示给已有文档追加版本，否则新建文档
  if (documentId !== undefined) body.append('document_id', String(documentId))
  const { data } = await client.post(`/projects/${projectId}/documents`, body)
  return data
}

export async function listVersions(projectId: number, documentId: number): Promise<DocVersion[]> {
  const { data } = await client.get<DocVersion[]>(
    `/projects/${projectId}/documents/${documentId}/versions`,
  )
  return data
}

export async function listChapters(
  projectId: number,
  documentId: number,
  versionId: number,
): Promise<Chapter[]> {
  const { data } = await client.get<Chapter[]>(
    `/projects/${projectId}/documents/${documentId}/versions/${versionId}/chapters`,
  )
  return data
}

export async function activateVersion(
  projectId: number,
  documentId: number,
  versionId: number,
): Promise<{ version: DocVersion; baseline: Baseline }> {
  const { data } = await client.post(
    `/projects/${projectId}/documents/${documentId}/versions/${versionId}/activate`,
  )
  return data
}

export async function voidVersion(
  projectId: number,
  documentId: number,
  versionId: number,
): Promise<DocVersion> {
  const { data } = await client.post<DocVersion>(
    `/projects/${projectId}/documents/${documentId}/versions/${versionId}/void`,
  )
  return data
}

export async function listBaselines(projectId: number): Promise<Baseline[]> {
  const { data } = await client.get<Baseline[]>(`/projects/${projectId}/baselines`)
  return data
}

/** 下载要带 Bearer 头，只能走 XHR 取 blob，再用临时链接落盘。 */
export async function downloadVersion(
  projectId: number,
  documentId: number,
  versionId: number,
): Promise<{ blob: Blob; fileName: string }> {
  const response = await client.get(
    `/projects/${projectId}/documents/${documentId}/versions/${versionId}/download`,
    { responseType: 'blob' },
  )
  const disposition = String(response.headers['content-disposition'] ?? '')
  const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)?.[1]
  const plain = disposition.match(/filename="?([^";]+)"?/i)?.[1]
  return {
    blob: response.data as Blob,
    fileName: encoded ? decodeURIComponent(encoded) : (plain ?? '原文档'),
  }
}

export async function listUsers(): Promise<AdminUser[]> {
  const { data } = await client.get<AdminUser[]>('/admin/users')
  return data
}

export async function updateUserRole(
  userId: number,
  globalRole: string,
): Promise<{ id: number; username: string; global_role: string }> {
  const { data } = await client.patch<{ id: number; username: string; global_role: string }>(
    `/admin/users/${userId}/role`,
    { global_role: globalRole },
  )
  return data
}

/* ---------------------------------------------------------- 功能基线（04） */

export type LabelType = 'new' | 'changed' | 'affected' | 'unchanged'

/** 模块/功能的状态筛选：在用 / 归档 / 全部（默认在用）。 */
export type BaselineStatusFilter = 'active' | 'archived' | 'all'

export type ClearReason =
  | 'requirement_done'
  | 'requirement_cancelled'
  | 'misjudged'
  | 'baseline_adjusted'
  | 'backtrace_override'
  | 'other'

export interface BaselineModule {
  id: number
  name: string
  description: string | null
  /** 12.7 期：三个结构化字段。`description` 语义为「补充说明」。 */
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
  /** 17 期：字段分工两列（功能描述 / 接口信息）。 */
  function_desc: string | null
  api_info: string | null
  sort_order: number
  source_type: string
  status: string
  function_count: number
  created_at: string
}

export interface BaselineFunction {
  id: number
  module_id: number
  module_name: string
  name: string
  description: string | null
  /** 12.7 期：三个结构化字段。`description` 语义为「补充说明」。 */
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
  /** 17 期：字段分工两列（功能描述 / 接口信息）。 */
  function_desc: string | null
  api_info: string | null
  version_no: number
  source_type: string
  status: string
  moved_from_module_id: number | null
  source_document_id: number | null
  source_version_id: number | null
  source_chapter_id: number | null
  source_chapter_title: string | null
  source_method: string | null
  source_analysis_id: number | null
  label_types: LabelType[]
  feature_point_count: number
  feature_point_label_count: number
  created_at: string
}

export interface BaselineFeaturePoint {
  id: number
  function_id: number
  name: string
  description: string | null
  /** 12.7 期：三个结构化字段。`description` 语义为「补充说明」。 */
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
  /** 17 期：字段分工两列（功能描述 / 接口信息）。 */
  function_desc: string | null
  api_info: string | null
  source_type: string
  status: string
  /**
   * 12.8 期：来源追溯字段（只读）。
   * 功能点层的【来源】气泡要靠它们拿「出自哪份文档」与「怎么生成的」。
   */
  source_document_id: number | null
  source_method: string | null
  label_types: LabelType[]
  created_at: string
}

export interface BaselineLabel {
  id: number
  revision_id: number
  target_type: 'function' | 'feature_point'
  target_id: number
  label_type: LabelType
  status: 'active' | 'cleared'
  confirmed_by: number
  confirmed_at: string
  cleared_by: number | null
  cleared_at: string | null
  clear_reason: ClearReason | null
  clear_note: string | null
}

export interface BaselineRevision {
  id: number
  version_no: number | null
  status: 'draft' | 'submitted' | 'approved' | 'rejected'
  module_count: number
  function_count: number
  feature_point_count: number
  label_count: number
  submitted_by: number | null
  submitted_at: string | null
  reviewed_by: number | null
  reviewed_at: string | null
  review_comment: string | null
  created_at: string
}

export interface BaselineRevisionDetail extends BaselineRevision {
  structure: Array<{
    id: number
    name: string
    functions: Array<{
      id: number
      name: string
      feature_points: Array<{ id: number; name: string }>
    }>
  }> | null
}

export interface RetentionCandidate {
  id: number
  version_no: number
  referenced_count: number
  refs: Array<{
    target_id: number
    target_name?: string
    source_type: string
    label_type?: string
    source_analysis_id?: number
  }>
  created_at: string
}

export interface Retention {
  max_count: number | null
  enabled: boolean
  snapshot_count: number
  keep_count: number | null
  candidates: RetentionCandidate[]
  warnings: string[]
}

export interface DeleteResult {
  deleted: boolean
  warning: string | null
  cleared_label_count: number
}

const BASELINES = (projectId: number) => `/projects/${projectId}/baselines`

export async function listBaselineModules(
  projectId: number,
  params?: { status?: BaselineStatusFilter; page?: number; page_size?: number },
): Promise<Page<BaselineModule>> {
  const { data } = await client.get<Page<BaselineModule>>(
    `${BASELINES(projectId)}/modules`,
    { params },
  )
  return data
}

/**
 * 字段级来源一条（19 期 T310b；后端 `FieldProvenanceOut` 9 键逐字相等）。
 *
 * `content_fragment` = 本次实际写入的片段（截断后），不是字段全量；
 * `source_type` 19 期只出现 `incremental_writeback`。
 */
export interface FieldProvenance {
  target_type: string
  target_id: number
  field_name: string
  content_fragment: string
  source_type: string
  source_document_id: number | null
  source_document_version_id: number | null
  source_analysis_id: number | null
  written_at: string
}

/**
 * 字段级来源列表（`GET .../baselines/field-provenance`，19 期 T310a 读端点）。
 *
 * **不套分页信封**：直接返回数组；后端按 `written_at` / `id` 升序。
 */
export async function fetchFieldProvenance(
  projectId: number,
  targetType: 'function' | 'feature_point',
  targetId: number,
): Promise<FieldProvenance[]> {
  const { data } = await client.get<FieldProvenance[]>(
    `${BASELINES(projectId)}/field-provenance`,
    { params: { target_type: targetType, target_id: targetId } },
  )
  return data
}

export async function createBaselineModule(
  projectId: number,
  body: {
    name: string
    description?: string | null
    function_desc?: string | null
    ui_elements?: string | null
    constraints?: string | null
    api_info?: string | null
    expected_results?: string | null
    sort_order?: number
  },
): Promise<BaselineModule> {
  const { data } = await client.post<BaselineModule>(
    `${BASELINES(projectId)}/modules`,
    body,
  )
  return data
}

export async function updateBaselineModule(
  projectId: number,
  moduleId: number,
  body: {
    name?: string
    description?: string | null
    function_desc?: string | null
    ui_elements?: string | null
    constraints?: string | null
    api_info?: string | null
    expected_results?: string | null
    sort_order?: number
    status?: 'active' | 'archived'
  },
): Promise<BaselineModule> {
  const { data } = await client.patch<BaselineModule>(
    `${BASELINES(projectId)}/modules/${moduleId}`,
    body,
  )
  return data
}

export async function deleteBaselineModule(
  projectId: number,
  moduleId: number,
): Promise<DeleteResult> {
  const { data } = await client.delete<DeleteResult>(
    `${BASELINES(projectId)}/modules/${moduleId}`,
  )
  return data
}

export async function migrateBaselineFunctions(
  projectId: number,
  moduleId: number,
  targetModuleId: number,
  functionIds: number[],
): Promise<BaselineFunction[]> {
  const { data } = await client.post<BaselineFunction[]>(
    `${BASELINES(projectId)}/modules/${moduleId}/migrate`,
    { target_module_id: targetModuleId, function_ids: functionIds },
  )
  return data
}

export async function listBaselineFunctions(
  projectId: number,
  params?: {
    module_id?: number
    source_type?: string
    label_type?: string
    keyword?: string
    revision_id?: number
    status?: BaselineStatusFilter
    page?: number
    page_size?: number
  },
): Promise<Page<BaselineFunction>> {
  const { data } = await client.get<Page<BaselineFunction>>(
    `${BASELINES(projectId)}/functions`,
    { params },
  )
  return data
}

export async function createBaselineFunction(
  projectId: number,
  body: {
    module_id: number
    name: string
    description?: string | null
    function_desc?: string | null
    ui_elements?: string | null
    constraints?: string | null
    api_info?: string | null
    expected_results?: string | null
  },
): Promise<BaselineFunction> {
  const { data } = await client.post<BaselineFunction>(
    `${BASELINES(projectId)}/functions`,
    body,
  )
  return data
}

export async function updateBaselineFunction(
  projectId: number,
  functionId: number,
  body: {
    name?: string
    description?: string | null
    function_desc?: string | null
    ui_elements?: string | null
    constraints?: string | null
    api_info?: string | null
    expected_results?: string | null
    status?: string
  },
): Promise<BaselineFunction> {
  const { data } = await client.patch<BaselineFunction>(
    `${BASELINES(projectId)}/functions/${functionId}`,
    body,
  )
  return data
}

export async function deleteBaselineFunction(
  projectId: number,
  functionId: number,
): Promise<DeleteResult> {
  const { data } = await client.delete<DeleteResult>(
    `${BASELINES(projectId)}/functions/${functionId}`,
  )
  return data
}

export async function listBaselineFeaturePoints(
  projectId: number,
  functionId: number,
): Promise<BaselineFeaturePoint[]> {
  const { data } = await client.get<BaselineFeaturePoint[]>(
    `${BASELINES(projectId)}/functions/${functionId}/feature-points`,
  )
  return data
}

export async function createBaselineFeaturePoint(
  projectId: number,
  functionId: number,
  body: {
    name: string
    description?: string | null
    function_desc?: string | null
    ui_elements?: string | null
    constraints?: string | null
    api_info?: string | null
    expected_results?: string | null
  },
): Promise<BaselineFeaturePoint> {
  const { data } = await client.post<BaselineFeaturePoint>(
    `${BASELINES(projectId)}/functions/${functionId}/feature-points`,
    body,
  )
  return data
}

export async function updateBaselineFeaturePoint(
  projectId: number,
  pointId: number,
  body: {
    name?: string
    description?: string | null
    function_desc?: string | null
    ui_elements?: string | null
    constraints?: string | null
    api_info?: string | null
    expected_results?: string | null
    status?: string
  },
): Promise<BaselineFeaturePoint> {
  const { data } = await client.patch<BaselineFeaturePoint>(
    `${BASELINES(projectId)}/feature-points/${pointId}`,
    body,
  )
  return data
}

export async function deleteBaselineFeaturePoint(
  projectId: number,
  pointId: number,
): Promise<DeleteResult> {
  const { data } = await client.delete<DeleteResult>(
    `${BASELINES(projectId)}/feature-points/${pointId}`,
  )
  return data
}

export async function listBaselineLabels(
  projectId: number,
  params?: {
    target_type?: string
    target_id?: number
    revision_id?: number
    status?: 'active' | 'cleared' | 'all'
    page?: number
    page_size?: number
  },
): Promise<Page<BaselineLabel>> {
  const { data } = await client.get<Page<BaselineLabel>>(`${BASELINES(projectId)}/labels`, {
    params,
  })
  return data
}

export async function createBaselineLabel(
  projectId: number,
  body: {
    revision_id?: number | null
    target_type: 'function' | 'feature_point'
    target_id: number
    label_type: LabelType
  },
): Promise<BaselineLabel> {
  const { data } = await client.post<BaselineLabel>(`${BASELINES(projectId)}/labels`, body)
  return data
}

export async function clearBaselineLabel(
  projectId: number,
  labelId: number,
  body: { clear_reason: ClearReason; clear_note?: string | null },
): Promise<BaselineLabel> {
  const { data } = await client.post<BaselineLabel>(
    `${BASELINES(projectId)}/labels/${labelId}/clear`,
    body,
  )
  return data
}

export async function listBaselineRevisions(
  projectId: number,
  params?: { status?: string; page?: number; page_size?: number },
): Promise<Page<BaselineRevision>> {
  const { data } = await client.get<Page<BaselineRevision>>(
    `${BASELINES(projectId)}/revisions`,
    { params },
  )
  return data
}

export async function fetchBaselineRevision(
  projectId: number,
  revisionId: number,
): Promise<BaselineRevisionDetail> {
  const { data } = await client.get<BaselineRevisionDetail>(
    `${BASELINES(projectId)}/revisions/${revisionId}`,
  )
  return data
}

export async function deleteBaselineRevision(
  projectId: number,
  revisionId: number,
): Promise<DeleteResult> {
  const { data } = await client.delete<DeleteResult>(
    `${BASELINES(projectId)}/revisions/${revisionId}`,
  )
  return data
}

export async function submitBaselineReview(
  projectId: number,
  comment?: string | null,
): Promise<BaselineRevision> {
  const { data } = await client.post<BaselineRevision>(
    `${BASELINES(projectId)}/reviews/submit`,
    { comment },
  )
  return data
}

export async function approveBaselineReview(
  projectId: number,
  revisionId: number,
  comment?: string | null,
  items?: BaselineReviewItemDecision[] | null,
): Promise<BaselineRevision> {
  const { data } = await client.post<BaselineRevision>(
    `${BASELINES(projectId)}/reviews/${revisionId}/approve`,
    { comment, items: items ?? undefined },
  )
  return data
}

export async function rejectBaselineReview(
  projectId: number,
  revisionId: number,
  comment: string,
): Promise<BaselineRevision> {
  const { data } = await client.post<BaselineRevision>(
    `${BASELINES(projectId)}/reviews/${revisionId}/reject`,
    { comment },
  )
  return data
}

// ------------------------------------------------------- 分点审核（T97）

export type ReviewEntityType = 'module' | 'function' | 'feature_point'
export type ReviewDecisionValue = 'pending' | 'approved' | 'rejected'

export interface BaselineReviewItemDecision {
  entity_type: ReviewEntityType
  entity_id: number
  decision: ReviewDecisionValue
  comment?: string | null
}

export interface BaselineReviewStats {
  total: number
  approved: number
  rejected: number
  pending: number
}

export interface BaselineReviewItem {
  id: number
  entity_type: ReviewEntityType
  entity_id: number
  entity_name: string
  decision: ReviewDecisionValue
  comment: string | null
  decided_by: number | null
  decided_at: string | null
}

export interface BaselineReviewItems {
  revision_id: number
  round_id: number
  round_no: number
  status: string
  items: BaselineReviewItem[]
  stats: BaselineReviewStats
}

export interface BaselineReviewTreeNode {
  entity_type: ReviewEntityType
  entity_id: number
  name: string
  description: string | null
  source_type: string | null
  version_no: number | null
  decision: ReviewDecisionValue
  comment: string | null
  children: BaselineReviewTreeNode[]
}

export interface BaselineReviewTree {
  revision_id: number
  round_id: number
  round_no: number
  status: string
  tree: BaselineReviewTreeNode[]
  stats: BaselineReviewStats
}

export interface BaselineReviewDecideResult {
  updated: number
  stats: BaselineReviewStats
}

export async function fetchBaselineReviewTree(
  projectId: number,
  revisionId: number,
): Promise<BaselineReviewTree> {
  const { data } = await client.get<BaselineReviewTree>(
    `${BASELINES(projectId)}/reviews/${revisionId}/tree`,
  )
  return data
}

export async function fetchBaselineReviewItems(
  projectId: number,
  revisionId: number,
): Promise<BaselineReviewItems> {
  const { data } = await client.get<BaselineReviewItems>(
    `${BASELINES(projectId)}/reviews/${revisionId}/items`,
  )
  return data
}

export async function decideBaselineReview(
  projectId: number,
  revisionId: number,
  items: BaselineReviewItemDecision[],
): Promise<BaselineReviewDecideResult> {
  const { data } = await client.post<BaselineReviewDecideResult>(
    `${BASELINES(projectId)}/reviews/${revisionId}/decide`,
    { items },
  )
  return data
}

export async function fetchRetention(projectId: number): Promise<Retention> {
  const { data } = await client.get<Retention>(`${BASELINES(projectId)}/retention`)
  return data
}

export async function updateRetention(
  projectId: number,
  maxCount: number | null,
): Promise<Retention> {
  const { data } = await client.patch<Retention>(`${BASELINES(projectId)}/retention`, {
    max_count: maxCount,
  })
  return data
}

/* ------------------------------------------------ 从文档推导基线（04 补期） */

export type DeriveStatus = 'running' | 'succeeded' | 'failed'
export type DeriveCandidateStatus = 'pending' | 'adopted' | 'skipped'
export type DeriveCandidateType = 'module' | 'function' | 'feature_point'

export interface BaselineDeriveStats {
  chapter_count: number
  processed_count: number
  candidate_count: number
  module_count: number
  function_count: number
  feature_point_count: number
  skipped_chapters: Array<{ chapter_id: number; reason: string }>
  /** 18 期 T299b / AC-512：单章坏 JSON 重试仍失败的部分失败统计（与后端 DeriveStats 同步）。 */
  failed_chapters?: number
  partial_failure?: boolean
  /**
   * 19 期 T318d / AC-533（D14）：阶段 2 全局归并降级标记 + 原因原值。
   * 原因由前端做中文映射（R19，不露原码）。
   */
  merge_skipped?: boolean
  merge_skip_reason?: string | null
}

export interface BaselineDeriveCandidate {
  id: number
  parent_id: number | null
  entity_type: DeriveCandidateType
  name: string
  description: string | null
  /** 12.7 期：三个结构化字段（此前 TS 类型缺失，17 期 T285b 补齐以对齐 DeriveCandidateOut）。 */
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
  /** 17 期：字段分工两列（功能描述 / 接口信息）。 */
  function_desc: string | null
  api_info: string | null
  source_chapter_title: string | null
  confidence: number | null
  rationale: string | null
  status: DeriveCandidateStatus
  children?: BaselineDeriveCandidate[] | null
}

export interface BaselineDerive {
  id: number
  provider: string
  status: DeriveStatus
  document_id: number
  document_version_id: number
  template_id: number
  stats: BaselineDeriveStats | null
  error_code: string | null
  error_message: string | null
  started_at: string | null
  finished_at: string | null
  created_at: string
}

export interface BaselineDeriveDetail extends BaselineDerive {
  document_name: string | null
  candidates: BaselineDeriveCandidate[]
}

/* ------------------------------------------- 长耗时任务的进度（12.9） */

export type DeriveProgressStatus = 'running' | 'succeeded' | 'failed'

export interface DeriveProgressLog {
  index: number
  total: number
  title: string
  level: number
  new_modules: number
  new_functions: number
  new_points: number
  /** 跳过原因（后端常量原值），null 表示这一章正常处理完了。 */
  skipped_reason: string | null
}

export interface DeriveProgress {
  task_id: string
  task_type: string
  status: DeriveProgressStatus
  total: number
  completed: number
  current_chapter_title: string | null
  logs: DeriveProgressLog[]
  error_code: string | null
  error_message: string | null
  started_at: string | null
  finished_at: string | null
}

export interface DeriveAdoptItem {
  candidate_id: number
  action: 'reuse' | 'create' | 'skip'
  name?: string | null
  existing_entity_id?: number | null
}

export interface DeriveAdoptCounts {
  modules: number
  functions: number
  feature_points: number
}

export interface DeriveAdoptResult {
  derive_id: number
  adopted_count: number
  created: DeriveAdoptCounts
  reused: DeriveAdoptCounts
  skipped: DeriveAdoptCounts
  items: Array<{
    candidate_id: number
    entity_type: string
    entity_id: number | null
    name: string
    action: string
  }>
}

const DERIVES = (projectId: number) => `${BASELINES(projectId)}/derive`

export async function runBaselineDerive(
  projectId: number,
  payload: {
    document_id: number
    document_version_id: number
    template_id: number
    /**
     * 12.9 期：进度任务键。**可选**——不传就不写进度（旧调用方零行为变化）。
     *
     * 前端用 `crypto.randomUUID()` 生成并随请求带上，
     * 这样「发起推导」一次往返就能开始轮询。
     */
    progress_task_id?: string
  },
): Promise<BaselineDeriveDetail> {
  const { data } = await client.post<BaselineDeriveDetail>(DERIVES(projectId), payload)
  return data
}

/**
 * 读一次长耗时推导的进度（12.9 期）。
 *
 * **任务不存在 / 不属于本项目 → 404**：调用方据此停止轮询，
 * 但**不要**中断正在进行的推导请求——推导本身仍在后端跑着。
 */
export async function fetchDeriveProgress(
  projectId: number,
  taskId: string,
): Promise<DeriveProgress> {
  const { data } = await client.get<DeriveProgress>(
    `${DERIVES(projectId)}/progress`,
    { params: { task_id: taskId } },
  )
  return data
}

export async function listBaselineDerives(
  projectId: number,
  params?: { page?: number; page_size?: number },
): Promise<Page<BaselineDerive>> {
  const { data } = await client.get<Page<BaselineDerive>>(DERIVES(projectId), { params })
  return data
}

export async function getBaselineDerive(
  projectId: number,
  deriveId: number,
): Promise<BaselineDeriveDetail> {
  const { data } = await client.get<BaselineDeriveDetail>(
    `${DERIVES(projectId)}/${deriveId}`,
  )
  return data
}

export async function adoptBaselineDerive(
  projectId: number,
  deriveId: number,
  candidates: DeriveAdoptItem[],
): Promise<DeriveAdoptResult> {
  const { data } = await client.post<DeriveAdoptResult>(
    `${DERIVES(projectId)}/${deriveId}/adopt`,
    { candidates },
  )
  return data
}

export async function deleteBaselineDeriveCandidate(
  projectId: number,
  deriveId: number,
  candidateId: number,
): Promise<DeleteResult> {
  const { data } = await client.delete<DeleteResult>(
    `${DERIVES(projectId)}/${deriveId}/candidates/${candidateId}`,
  )
  return data
}

/* ---------------------------------------------------------- 增量分析（05） */

/**
 * 分析状态。
 *
 * `partial` = 部分成功（12.10 期 T181.5 单章容错）：
 * 至少一章成功、至少一章失败。已有结论有效，可以继续跑第二遍。
 */
export type IncrementalAnalysisStatus =
  | 'pending'
  | 'running'
  | 'succeeded'
  | 'partial'
  | 'failed'

/** 第一遍结论只允许 changed / affected / unchanged（`new` 由后端丢弃）。 */
export type IncrementalLabelType = 'changed' | 'affected' | 'unchanged'

export interface DiscardedConclusion {
  chapter_id: number
  chapter_title: string
  target_type: 'function' | 'feature_point'
  target_id: number
  /** 目标当前名称（后端读时联表）；目标已删除时为 null，前端回退成 `功能 #id`。 */
  target_name?: string | null
  label_type: string
  code: string
}

export interface AnalysisStats {
  chapter_count: number
  conclusion_count: number
  discarded_count: number
  dropped_new_count: number
  discarded: DiscardedConclusion[]
  /** 本次可对照的基线目标条数（12.10 期）；旧记录没有这个键。 */
  baseline_target_count?: number
  /**
   * 12.10 期 T181.5：单章容错的失败章节清单（`status='partial'` 时有值）。
   *
   * 旧记录没有这两个键，前端按缺省处理。
   */
  failed_chapters?: FailedChapter[]
  failed_chapter_count?: number
  /** 失败时记录卡住的那一章（spec §4.2.1） */
  failed_chapter_id?: number
  failed_chapter_title?: string | null
  /**
   * 14 期 T223：1 跳引用上下文是否生效（全局开关）。
   *
   * **开关状态也进统计**：否则「开关关着」与「开关开着但没找到引用章节」
   * 在统计上长得一模一样（都是 0），排查时无从下手。
   */
  context_enabled?: boolean
  /** 实际装进 prompt 的引用章节数。 */
  context_chapters?: number
  /**
   * 14 期 T223：引用章节**数量**超上限被截（`max_chapters`）。
   *
   * 与 `context_budget_truncated` **分层**：一个是「装不全」，一个是「装不下」。
   */
  context_count_truncated?: boolean
  /**
   * 14 期 T223：上下文**预算**不够，装了一部分。
   *
   * 与 `context_count_truncated` 可同时为真（先按数量取前 N，再按预算装入）。
   */
  context_budget_truncated?: boolean
  /** 14 期 T223：R 非空但一个都没装上（预算为 0）→ 本章完全没有上下文。 */
  context_dropped?: boolean
  /** 14 期 T224：被串味校验丢弃的结论条数。 */
  context_leak?: number
}

/** 12.10 期 T181.5：单个失败章节的留痕。 */
export interface FailedChapter {
  chapter_id: number
  chapter_title: string
  /** 失败原因码（`LLM_OUTPUT_INVALID` / `LLM_CALL_FAILED`）。 */
  code: string | null
  message: string | null
}

export interface IncrementalAnalysis {
  id: number
  project_id: number
  template_id: number
  template_name: string | null
  template_version: number
  provider: string
  baseline_revision_id: number
  /** 形如 v1.0，由后端拼好 */
  baseline_revision_version: string | null
  document_id: number
  document_name: string | null
  document_version_id: number
  document_version_no: number | null
  split_granularity: string
  status: IncrementalAnalysisStatus
  error_code: string | null
  error_message: string | null
  stats: AnalysisStats | null
  started_at: string | null
  finished_at: string | null
  // ---- 第二遍（第二期）。null 表示未执行，不是失败 ----
  second_pass_template_id: number | null
  second_pass_status: SecondPassStatus | null
  second_pass_stats: SecondPassStats | null
  second_pass_error_code: string | null
  second_pass_error_message: string | null
  second_pass_started_at: string | null
  second_pass_finished_at: string | null
  created_by: number
  created_at: string
}

export interface IncrementalConclusion {
  id: number
  analysis_id: number
  chapter_id: number
  chapter_title: string
  target_type: 'function' | 'feature_point'
  target_id: number
  /** 目标当前名称（后端读时联表）；目标已删除时为 null，前端回退成 `功能 #id`。 */
  target_name?: string | null
  label_type: IncrementalLabelType
  confidence: number | null
  rationale: string | null
  created_at: string
}

const INCREMENTAL = (projectId: number) => `/projects/${projectId}/incremental`

export async function listIncrementalAnalyses(
  projectId: number,
  params?: { status?: string; page?: number; page_size?: number },
): Promise<Page<IncrementalAnalysis>> {
  const { data } = await client.get<Page<IncrementalAnalysis>>(
    `${INCREMENTAL(projectId)}/analyses`,
    { params },
  )
  return data
}

/**
 * 发起分析。本期后端同步跑完第一遍才返回，失败时抛 `LLM_CALL_FAILED` 等错误码；
 * 记录本身已落库为 `failed`，调用方刷新列表即可看到。
 */
export async function createIncrementalAnalysis(
  projectId: number,
  body: {
    template_id: number
    baseline_revision_id: number
    document_version_id: number
    split_granularity?: string
  },
): Promise<IncrementalAnalysis> {
  const { data } = await client.post<IncrementalAnalysis>(
    `${INCREMENTAL(projectId)}/analyses`,
    body,
  )
  return data
}

export async function fetchIncrementalAnalysis(
  projectId: number,
  analysisId: number,
): Promise<IncrementalAnalysis> {
  const { data } = await client.get<IncrementalAnalysis>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}`,
  )
  return data
}

export async function listIncrementalConclusions(
  projectId: number,
  analysisId: number,
  params?: {
    chapter_id?: number
    target_type?: 'function' | 'feature_point'
    page?: number
    page_size?: number
  },
): Promise<Page<IncrementalConclusion>> {
  const { data } = await client.get<Page<IncrementalConclusion>>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/conclusions`,
    { params },
  )
  return data
}

/* ---------------------------------------------- 增量分析第二期（第二遍） */

/** 第二遍状态：NULL（未执行）/ running / succeeded / failed。 */
export type SecondPassStatus = 'running' | 'succeeded' | 'failed'

/** 裁决只有三值，`new` 不落裁决表，只进冲突队列。 */
export type DecisionType = 'changed' | 'affected' | 'unchanged'

export type ConflictType = 'conflict' | 'possible_impact' | 'new'

export type ConflictStatus = 'pending' | 'confirmed' | 'rejected'

export interface SecondPassStats {
  template_id: number
  template_version: number
  /** 恒为 mock（本期零真实网络请求）。 */
  provider: string
  chapter_link_count: number
  point_count: number
  decision_count: number
  new_count: number
  conflict_count: number
  propagated_count: number
  failed_target_type?: string | null
  failed_target_id?: number | null
}

export interface IncrementalDecision {
  id: number
  analysis_id: number
  target_type: 'function' | 'feature_point'
  target_id: number
  target_name: string
  decision: DecisionType
  confidence: number | null
  rationale: string | null
  evidence: {
    chapter_ids?: number[]
    conclusion_ids?: number[]
    propagated_from?: number[]
  } | null
  created_at: string
}

export interface ConflictCandidate {
  label_type: string
  confidence?: number | null
  rationale?: string | null
  /** `point_pass` 表示来自 2b-2；`chapter:{id}` 表示来自图传播。 */
  source: string
}

export interface IncrementalConflict {
  id: number
  analysis_id: number
  target_type: 'function' | 'feature_point'
  /** `new` 没有基线 id，为 NULL。 */
  target_id: number | null
  target_name: string
  conflict_type: ConflictType
  candidates: ConflictCandidate[]
  status: ConflictStatus
  resolved_label_type: DecisionType | null
  resolved_by: number | null
  resolved_at: string | null
  created_at: string
}

/** 章节引用图的一条边。 */
export interface ChapterLink {
  id: number
  version_id: number
  from_chapter_id: number
  from_chapter_title: string | null
  to_chapter_id: number | null
  to_chapter_title: string | null
  link_type: 'references' | 'depends_on' | 'mentions_entity'
  entity: string | null
  confidence: number | null
  /** `rule` = 正则抽取；`manual` = 人工补链；`ai` = AI 分析产出。 */
  source: 'rule' | 'manual' | 'ai'
  /**
   * 生命周期：`pending` 待评审 / `approved` 已生效 / `voided` 已作废。
   *
   * 只有 AI 产出的边会是 `pending`——人工边与规则边天然已生效。
   * **待评审的边不参与增量分析的图传播**，采纳后才生效。
   *
   * `voided`（14 期 T213）：软作废，**行仍在表里**（可追溯），
   * 但不参与任何消费计算，列表默认也会返回它。
   */
  status: 'pending' | 'approved' | 'voided'
  /** AI 给出的分析理由（详情弹窗展示）；其它来源为 null。 */
  rationale: string | null
  created_by: number
  created_at: string
  // ---- 14 期 T213：编辑与作废留痕（存量行为 null）----
  /** 最后一次编辑人；没被编辑过则 null。 */
  updated_by: number | null
  /** 最后一次编辑时间；没被编辑过则 null。 */
  updated_at: string | null
  /** 作废人；没被作废过则 null。 */
  voided_by: number | null
  /** 作废时间；没被作废过则 null。 */
  voided_at: string | null
  /** 作废原因（可选）；没被作废过则 null。 */
  void_reason: string | null
}

/**
 * 一条引用边的修改记录（14 期 T215）。
 *
 * 读的是后端审计表，字段与 `audit_logs` 对齐。
 */
export interface ChapterLinkHistory {
  id: number
  /**
   * 审计动作：`document.chapter_link.create` / `.approve` / `.update` / `.delete`。
   *
   * `.delete` 是**旧 action 名**，14 期起删除语义变成「软作废」，
   * 但审计 action 名沿用旧的（既有审计统计口径零变化）。
   */
  action: string
  actor_id: number | null
  /** 操作人用户名；后端一次查完，不做 N+1。 */
  actor_name: string | null
  /** 变更前的内容；`create` 时为 null（之前没有这条边）。 */
  before_data: Record<string, unknown> | null
  /** 变更后的内容。 */
  after_data: Record<string, unknown> | null
  /** 作废原因（只有作废动作有）。 */
  reason: string | null
  created_at: string
}

/** AI 分析引用关系的结果。 */
export interface ChapterLinkAnalyzeResult {
  links: ChapterLink[]
  analyzed_count: number
  discarded_count: number
  chapter_count: number
  provider: string
  /** `full` = 整篇一次调用；`chunked` = 两阶段分块映射。 */
  mode: 'full' | 'chunked'
  /**
   * 12.10 期 T181.5：**有一部分完成、但不是全部**。
   *
   * 典型场景：两阶段路径的阶段二（全局比对）超时，阶段一已得的摘要保留。
   * 前端据此给 warning 级提示，**不红字崩盘**。
   */
  partial?: boolean
  /** 降级原因（可读文案，来自后端）。 */
  degraded_reason?: string | null
  /** 被跳过的分块数（某块失败只跳该块，不整次失败）。 */
  skipped_block_count?: number
  /** 阶段一产出的章节摘要数（降级时这部分成果没丢）。 */
  brief_count?: number
}

/**
 * 触发第二遍。后端同步跑完才返回，失败时抛
 * `SECOND_PASS_NOT_READY` / `SECOND_PASS_TEMPLATE_MISSING` /
 * `SECOND_PASS_CONFLICTS_PENDING` / `LLM_OUTPUT_INVALID` 等错误码。
 */
export async function runIncrementalSecondPass(
  projectId: number,
  analysisId: number,
): Promise<IncrementalAnalysis> {
  const { data } = await client.post<IncrementalAnalysis>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/second-pass`,
  )
  return data
}

export async function listIncrementalDecisions(
  projectId: number,
  analysisId: number,
  params?: {
    target_type?: 'function' | 'feature_point'
    decision?: DecisionType
    page?: number
    page_size?: number
  },
): Promise<Page<IncrementalDecision>> {
  const { data } = await client.get<Page<IncrementalDecision>>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/decisions`,
    { params },
  )
  return data
}

export async function listIncrementalConflicts(
  projectId: number,
  analysisId: number,
  params?: {
    status?: ConflictStatus
    conflict_type?: ConflictType
    page?: number
    page_size?: number
  },
): Promise<Page<IncrementalConflict>> {
  const { data } = await client.get<Page<IncrementalConflict>>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/conflicts`,
    { params },
  )
  return data
}

/** 人工裁决。只改冲突行，不写基线标签（产出段是下一期的事）。 */
export async function resolveIncrementalConflict(
  projectId: number,
  analysisId: number,
  conflictId: number,
  body: { decision: 'confirmed' | 'rejected'; label_type?: DecisionType },
): Promise<IncrementalConflict> {
  const { data } = await client.post<IncrementalConflict>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/conflicts/${conflictId}/resolve`,
    body,
  )
  return data
}

const CHAPTER_LINKS = (projectId: number, documentId: number, versionId: number) =>
  `/projects/${projectId}/documents/${documentId}/versions/${versionId}/links`

export async function listChapterLinks(
  projectId: number,
  documentId: number,
  versionId: number,
  params?: { link_type?: ChapterLink['link_type']; source?: ChapterLink['source'] },
): Promise<ChapterLink[]> {
  const { data } = await client.get<ChapterLink[]>(
    CHAPTER_LINKS(projectId, documentId, versionId),
    { params },
  )
  return data
}

/** 手动补一条引用边。目标二选一：`to_chapter_id` 或 `entity`。 */
export async function createChapterLink(
  projectId: number,
  documentId: number,
  versionId: number,
  body: {
    from_chapter_id: number
    link_type: ChapterLink['link_type']
    to_chapter_id?: number | null
    entity?: string | null
  },
): Promise<ChapterLink> {
  const { data } = await client.post<ChapterLink>(
    CHAPTER_LINKS(projectId, documentId, versionId),
    body,
  )
  return data
}

/** 按规则重抽引用图（幂等，人工边不受影响）。 */
export async function extractChapterLinks(
  projectId: number,
  documentId: number,
  versionId: number,
): Promise<ChapterLink[]> {
  const { data } = await client.post<ChapterLink[]>(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/extract`,
  )
  return data
}

/**
 * AI 分析引用关系。后端**同步**调用大模型，可能耗时较久。
 * 产出的边落库为 `source='ai'`；人工边与规则边不受影响。
 */
export async function analyzeChapterLinks(
  projectId: number,
  documentId: number,
  versionId: number,
): Promise<ChapterLinkAnalyzeResult> {
  const { data } = await client.post<ChapterLinkAnalyzeResult>(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/analyze`,
  )
  return data
}

/** 删一条引用边。三种来源的边都可删。 */
export async function deleteChapterLink(
  projectId: number,
  documentId: number,
  versionId: number,
  linkId: number,
): Promise<void> {
  await client.delete(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/${linkId}`,
  )
}

/**
 * 采纳一条待评审的引用边（`pending → approved`）。
 *
 * **幂等**：已生效的边再调一次返回 200，不报错。
 */
export async function approveChapterLink(
  projectId: number,
  documentId: number,
  versionId: number,
  linkId: number,
): Promise<ChapterLink> {
  const { data } = await client.post<ChapterLink>(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/${linkId}/approve`,
  )
  return data
}

/**
 * 批量采纳（**整批原子**：任一条不存在就整批 404，不部分成功）。
 * 空数组会被后端拒成 400，前端应拦住空选。
 */
export async function approveChapterLinksBatch(
  projectId: number,
  documentId: number,
  versionId: number,
  linkIds: number[],
): Promise<{ approved_count: number }> {
  const { data } = await client.post<{ approved_count: number }>(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/approve-batch`,
    { link_ids: linkIds },
  )
  return data
}

/**
 * 编辑一条引用边——**只允许改关系类型**（14 期 T215）。
 *
 * 源章节 / 目标章节 / 置信度**不可编辑**：两端章节错了请作废后重新新增。
 * 后端对多传字段返 400 `CHAPTER_LINK_FIELD_NOT_EDITABLE`。
 */
export async function updateChapterLink(
  projectId: number,
  documentId: number,
  versionId: number,
  linkId: number,
  body: { link_type: ChapterLink['link_type'] },
): Promise<ChapterLink> {
  const { data } = await client.patch<ChapterLink>(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/${linkId}`,
    body,
  )
  return data
}

/**
 * 取一条边的修改记录（**时间倒序**，最新的在最上面）。
 *
 * 记录覆盖创建 / 采纳 / 编辑 / 作废四类动作，**成员可读**。
 */
export async function getChapterLinkHistory(
  projectId: number,
  documentId: number,
  versionId: number,
  linkId: number,
): Promise<ChapterLinkHistory[]> {
  const { data } = await client.get<ChapterLinkHistory[]>(
    `${CHAPTER_LINKS(projectId, documentId, versionId)}/${linkId}/history`,
  )
  return data
}

/* ---------------------------------------------- 增量分析第三期（产出段） */

/** 产出一行映射：`id` 是映射行 id，`baseline_label_id` 指向基线标签。 */
export interface AppliedLabel {
  id: number
  baseline_label_id: number
  revision_id: number
  target_type: 'function' | 'feature_point'
  target_id: number
  target_name: string | null
  /** 产出段只写 changed / affected，不写 unchanged。 */
  label_type: 'changed' | 'affected'
  status: 'active' | 'cleared'
  cleared_by: number | null
  cleared_at: string | null
  clear_reason: string | null
}

/** 产出统计；`apply_stats` 为空表示还没跑过产出段。 */
export interface ApplyStats {
  revision_id: number
  revision_status: string
  label_count: number
  changed_count: number
  affected_count: number
  skipped_missing_count: number
  skipped_new_count: number
  unchanged_count: number
  conflict_label_count: number
  /**
   * 14 期 T221-3（D7）：**图谱扩散自动打标**的受影响标签条数。
   *
   * **只在产出跑完后有值**（`apply_stats` 是产出结果）。
   * 产出**前**的「预计写入 N 条」要用 `GET /impact` 的渠道 C 实体数——
   * 两者可能不等（目标在产出前被归档 → 实际少写）。
   */
  diffusion_count: number
  /**
   * 14 期 T221-3（D7）：**自动打标开关的状态**（不是「本次写了几条」）。
   *
   * 与 `diffusion_count` **解耦**：
   * - 开关开着但这次 0 命中 → `auto_affected=true` + `diffusion_count=0`
   *   （前端要说「开关开着，这次没有扩散出的受影响实体」）；
   * - 开关关着 → `auto_affected=false`（前端要说「本次不会自动打标」）。
   *
   * 混用会让前端在「开着但 0 命中」时误报「功能没生效」。
   */
  auto_affected: boolean
}

/** `apply` 与 `applied-labels` 共用的响应形状。 */
export interface ApplyResult {
  analysis_id: number
  /** NULL = 从未应用；running / succeeded / failed。 */
  apply_status: 'running' | 'succeeded' | 'failed' | null
  apply_revision_id: number | null
  apply_stats: ApplyStats | null
  labels: AppliedLabel[]
  /** 本次产出的标签当前全部被清除时置真（记录本身不删除）。 */
  revoked: boolean
}

/**
 * 应用产出：把第二遍裁决落成基线标签 + 待审核快照，同步跑完返回。
 * 失败时抛 `APPLY_NOT_READY` / `APPLY_CONFLICTS_PENDING` /
 * `APPLY_NO_LABELABLE_TARGET` 等错误码。
 */
export async function runIncrementalApply(
  projectId: number,
  analysisId: number,
): Promise<ApplyResult> {
  const { data } = await client.post<ApplyResult>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/apply`,
  )
  return data
}

export async function listAppliedLabels(
  projectId: number,
  analysisId: number,
): Promise<ApplyResult> {
  const { data } = await client.get<ApplyResult>(
    `${INCREMENTAL(projectId)}/analyses/${analysisId}/applied-labels`,
  )
  return data
}

/* ------------------------------------ 变更波及分析（13 期 · T197 ~ T199） */

/**
 * 种子来源：结论 / 草稿 / 历史合并。
 *
 * **14 期 T220 删掉 `manual`**：手动选种子通道整个移除（AC-351）——
 * 种子只由这三条通道进来。
 */
export type ImpactSeedSource = 'analysis' | 'draft' | 'history'

/** 实体映射通道：结论通道（保留原标签）/ 归属兜底通道（标签恒为未变更）。 */
/**
 * 实体映射通道（13 期）。
 *
 * - `conclusions`：通道 A，本轮结论直接命中的实体（保留原标签）；
 * - `fallback`：通道 B，归属种子 / 未变章节的实体（标签恒 `unchanged`）；
 * - `diffusion`：**渠道 C**（14 期 T221-3），归属**被路径命中**章节的实体
 *   （标签 `affected`）——这批是「图谱扩散自动打标」的来源。
 *
 * `diffusion` 是后端 `DIFFUSION_SOURCE` 的字面量，**必须对上**——
 * 对不上时前端会把它当未知值原样显示成英文。
 */
export type ImpactEntitySource = 'conclusions' | 'fallback' | 'diffusion'

/** 路径置信度分档。**由后端算好**，前端只渲染 Tag。 */
export type ImpactStrength = 'strong' | 'medium' | 'weak'

/** 草稿实体类型。 */
export type NewDraftEntityType = 'function' | 'feature_point' | 'process_scenario'

/** 草稿来源：第一遍识别 / 第二遍识别。 */
export type NewDraftSource = 'first_pass' | 'second_pass'

/** 草稿生命周期：待处理 / 已采纳 / 已丢弃。 */
export type NewDraftStatus = 'pending' | 'adopted' | 'skipped'

/** 一个种子章节。 */
export interface ImpactSeed {
  chapter_id: number
  chapter_title: string
  source: ImpactSeedSource
  /** 该章节内命中的实体标签集合。 */
  labels: string[]
}

/** 路径上的一条边。`source` 仅供展示，**不参与置信度计算**。 */
export interface ImpactEdge {
  link_type: string
  confidence: number
  rationale: string | null
  source: string
}

/** 一条从种子出发的扩散路径。 */
export interface ImpactPath {
  from_chapter_id: number
  from_chapter_title: string
  to_chapter_id: number
  to_chapter_title: string
  hops: number
  path_confidence: number
  strength: ImpactStrength
  chain: ImpactEdge[]
}

/**
 * 基线实体**原有内容**四段（13.5 期 T204 / AC-331）。
 *
 * **只读联表**、不落库、**不含章节正文**（D1 拍板）。
 * 四段全空 / 目标查不到时外层 `baseline_content` 给 `null`。
 */
export interface BaselineContent {
  description: string | null
  ui_elements: string | null
  constraints: string | null
  expected_results: string | null
}

/** 受影响实体清单里的一行。 */
export interface ImpactEntity {
  target_type: 'function' | 'feature_point'
  target_id: number
  target_name: string
  label_type: string
  source: ImpactEntitySource
  chapter_id: number
  chapter_title: string
  hops: number
  path_confidence: number
  strength: ImpactStrength
  /** 溯源章节路径（含种子与命中章节）。 */
  via_chapters: number[]
  /**
   * 判定依据（13.5 期 T204）：通道 A 是模型原文，通道 B 是引擎生成的扩散说明。
   */
  rationale: string | null
  /** 基线实体原有内容四段；查不到 / 全空时为 `null`。 */
  baseline_content: BaselineContent | null
}

/** 扫描统计。 */
export interface ImpactStats {
  seed_count: number
  path_count: number
  entity_count: number
  max_hops: number
}

/** `GET /impact` 的响应。**只读**，不落库。 */
export interface IncrementalImpactResult {
  seeds: ImpactSeed[]
  paths: ImpactPath[]
  entities: ImpactEntity[]
  stats: ImpactStats
}

/** 变更实体清单里的一行（**通道 A**：有 `target_id`，可评审回写）。 */
export interface ChangedEntity {
  target_type: 'function' | 'feature_point'
  target_id: number
  target_name: string | null
  label_type: string
  chapter_id: number
  chapter_title: string
  confidence: number | null
  rationale: string | null
}

/** 变更实体清单的分页信封（**独立分页**，不复用抽屉那个 200 条数组）。 */
export interface ChangedEntityPage {
  items: ChangedEntity[]
  total: number
  page: number
  page_size: number
}

/** 一条草稿（**通道 B**：没有 `target_id`，走「采纳」路径）。 */
export interface NewDraft {
  id: number
  analysis_id: number | null
  document_id: number | null
  document_version_id: number | null
  source_chapter_id: number | null
  source_chapter_title: string | null
  entity_type: NewDraftEntityType
  name: string
  description: string | null
  parent_hint: string | null
  /**
   * 功能草稿的**归属模块名**（15 期 T246）。
   *
   * **可为空**——为空表示「模型在基线里找不到对应模块」，
   * 这时「所属模块」**留空交给用户填**（而不是硬凑一个旧模块）。
   */
  parent_module_name: string | null
  /**
   * 归属模块名的**来源标记**（15.6 期 T268.2 · F-1）。
   *
   * | 值 | 含义 |
   * |---|---|
   * | `null` | 草稿创建时**没有**模块名（模型没给、用户也没选） |
   * | `ai_suggested` | **模型顺带返回**了模块名（AI 推导） |
   * | `confirmed` | **用户采纳时**选了 / 输入了模块名 |
   *
   * **没有 `user_typed`**（评审修订 P2-6）：采纳时无法区分「选的」还是
   * 「输入的」，草稿行本就**没有模块名编辑能力**。
   */
  module_name_source: 'ai_suggested' | 'confirmed' | null
  label_type: string
  confidence: number | null
  rationale: string | null
  suspected_target_type: string | null
  suspected_target_id: number | null
  source: NewDraftSource
  status: NewDraftStatus
  adopted_entity_type: string | null
  adopted_entity_id: number | null
  /**
   * 产生这条草稿的**匹配结果行 id**（15.5 期 T257.1）。
   *
   * **为 `null`** = 这条草稿来自 15.5 之前（迁移 0039 才加的列），
   * 没有原文上下文 → 前端【详情】按钮**禁用**。
   */
  source_match_result_id: number | null
  created_at: string
}

/** 草稿列表的分页信封。 */
export interface NewDraftPage {
  items: NewDraft[]
  total: number
  page: number
  page_size: number
}

/** 冲突 / 待确认条目（T303c：`match-results/apply` 的 409 detail 与回写结果共用形状）。 */
export interface WritebackConflictItem {
  field: string
  existing: string
  incoming: string
  reason: string
}

/** 评审回写的结果（T303c：`match-results/apply` 追加 4 个顶层扁平回写字段）。 */
export interface ImpactReviewResult {
  reviewed_count: number
  /** 目标已归档而跳过的条数（**不是错误**）。 */
  skipped_missing: number
  /** 本次实际回写的字段名列表（仅 changed/affected 命中的变更字段）。 */
  writeback_written_fields: string[]
  writeback_conflicts: WritebackConflictItem[]
  writeback_needs_confirm: WritebackConflictItem[]
  /** 本次 apply 的模型抽取调用次数（≤1；0 变更 0 次）。 */
  writeback_model_call_count: number
  /** 本次写入的字段级来源行数（19 期 T310b；0 = 未写入任何字段）。 */
  writeback_provenance_count: number
  /** 有写入时的来源分析批次 id；无写入为 null。 */
  writeback_source_analysis_id: number | null
  /** 被 500 字符截断的字段名（空数组 = 未截断）。 */
  writeback_truncated_fields: string[]
}

/** 结清本轮变更的结果。 */
export interface ImpactSettleResult {
  analysis_id: number
  settled_at: string
  archived_conclusions: number
  cleared_labels: number
}

/** 波及分析相关路径。 */
const IMPACT = (projectId: number) => `${INCREMENTAL(projectId)}/analyses`
const NEW_DRAFTS = (projectId: number) => `${INCREMENTAL(projectId)}/new-drafts`

/**
 * 实时扫描波及面（**只读**）。
 *
 * `max_hops` 越界由**后端钳制**（1~3），前端不用先校验；
 * `chapter_ids` 是手动补充的种子章节（逗号分隔的章节 id），
 * 非法值后端静默忽略。
 */
export async function fetchIncrementalImpact(
  projectId: number,
  analysisId: number,
  params?: {
    max_hops?: number
    chapter_ids?: string
    include_history?: boolean
  },
): Promise<IncrementalImpactResult> {
  const { data } = await client.get<IncrementalImpactResult>(
    `${IMPACT(projectId)}/${analysisId}/impact`,
    { params },
  )
  return data
}

/** 变更实体清单（**独立分页**）。 */
export async function fetchChangedEntities(
  projectId: number,
  analysisId: number,
  params?: { page?: number; page_size?: number; label_type?: string },
): Promise<ChangedEntityPage> {
  const { data } = await client.get<ChangedEntityPage>(
    `${IMPACT(projectId)}/${analysisId}/changed-entities`,
    { params },
  )
  return data
}

/**
 * 评审回写：把勾选的实体写成基线标签。
 *
 * **不幂等**：重复评审同一目标 → 409 `DUPLICATE_LABEL`。
 * 目标已归档 → 计入 `skipped_missing`，不报错。
 */
export async function reviewImpactEntities(
  projectId: number,
  analysisId: number,
  items: { target_type: string; target_id: number; label_type: string }[],
): Promise<ImpactReviewResult> {
  const { data } = await client.post<ImpactReviewResult>(
    `${IMPACT(projectId)}/${analysisId}/impact/review`,
    { items },
  )
  return data
}

/**
 * 【结清本轮变更】：归档本轮结论 + 逻辑清除本轮回写的标签。
 *
 * **限管理员**（非管理员 → 403 `NOT_PROJECT_ADMIN`）。
 * **幂等**：结清两次 → 第二次两个计数都是 0。
 */
export async function settleIncrementalRound(
  projectId: number,
  analysisId: number,
): Promise<ImpactSettleResult> {
  const { data } = await client.post<ImpactSettleResult>(
    `${IMPACT(projectId)}/${analysisId}/settle`,
  )
  return data
}

/** 草稿列表（分页，可按状态筛）。 */
export async function fetchNewDrafts(
  projectId: number,
  analysisId: number,
  params?: { status?: NewDraftStatus; page?: number; page_size?: number },
): Promise<NewDraftPage> {
  const { data } = await client.get<NewDraftPage>(
    `${IMPACT(projectId)}/${analysisId}/new-drafts`,
    { params },
  )
  return data
}

/**
 * 编辑草稿：改名 / 改描述 / 改归属章节 / 改标签。
 *
 * **只传要改的字段**——没传的保持原值。
 * 已采纳 / 已丢弃的草稿 → 409 `NEW_DRAFT_NOT_EDITABLE`。
 */
export async function updateNewDraft(
  projectId: number,
  draftId: number,
  body: {
    name?: string
    description?: string | null
    source_chapter_id?: number | null
    label_type?: string
  },
): Promise<NewDraft> {
  const { data } = await client.patch<NewDraft>(
    `${NEW_DRAFTS(projectId)}/${draftId}`,
    body,
  )
  return data
}

/**
 * 采纳草稿进基线：创建真实实体 + 写标签。
 *
 * `parentId` 是**父级 id**（功能 → 模块，功能点 → 功能）；流程场景忽略它。
 * 同名实体 → 409 `NEW_DRAFT_DUPLICATE`；已采纳再采纳 → 409
 * `NEW_DRAFT_NOT_EDITABLE`。
 *
 * **`parentModuleName`（15 期 T246）**：父级**也可以按名字给**——
 * **同名模块复用，不存在就自动建一个同名新模块**再挂上去。
 * 这是「全新模块里的新功能」能落地的兜底。
 */
export async function adoptNewDraft(
  projectId: number,
  draftId: number,
  body: {
    parent_id?: number | null
    parent_module_name?: string | null
    /**
     * **人工调整（15.6 期 T268.3.2 · D15）**：覆盖「实体名」与「实体描述」。
     *
     * **语义**（plan §2.7.2 的覆盖语义表）：
     * - `null` / `undefined` / `''` → **不覆盖**（沿用草稿行的值）；
     * - 非空字符串 → **覆盖**。
     *
     * **为什么空串也是「不覆盖」**：用户在弹窗里**清空**输入框就是传空串——
     * 若当「覆盖成空」，建出来的实体名会是**空的**（静默的数据损坏）。
     */
    name?: string | null
    description?: string | null
  },
): Promise<{
  id: number
  status: string
  adopted_entity_type: string
  adopted_entity_id: number
  entity_name: string
  label_type: string
}> {
  const { data } = await client.post(
    `${NEW_DRAFTS(projectId)}/${draftId}/adopt`,
    body,
  )
  return data
}

/** 丢弃草稿（`status='skipped'`，**行不删**）。幂等：已跳过再跳是空操作。 */
export async function skipNewDraft(projectId: number, draftId: number): Promise<NewDraft> {
  const { data } = await client.post<NewDraft>(`${NEW_DRAFTS(projectId)}/${draftId}/skip`)
  return data
}

/* ------------------------------ 增量分析·精准比对（15 期 T239） */

/**
 * 匹配结果类别。**主表只有 changed / affected**（AC-394）——
 * `new` 只出现在 Tab ②（草稿通道）。
 */
export type MatchCategory = 'new' | 'changed' | 'affected'

/** 影响等级。**与 category 正交**（spec §3.8）：一个 modify 可以是 low。 */
export type MatchImpactLevel = 'none' | 'low' | 'medium' | 'high'

/** 扩散方向：下游（被引用方）/ 上游（引用方）。 */
export type MatchDirection = 'downstream' | 'upstream'

/** 新链路的统计条（**数字全部来自后端**，前端不自己算）。 */
export interface MatchStats {
  analysis_id: number
  /** 分析根章节数。 */
  root_count: number
  /** 扩散命中的章节数（根 + 下游 + 上游）。 */
  scope_count: number
  entity_count: number
  new_count: number
  changed_count: number
  affected_count: number
  low_confidence_count: number
  discarded_count: number
  diff_degraded_count: number
  upstream_truncated: boolean
  entity_truncated: boolean
  graph_snapshot_missing: boolean
}

/** 匹配结果列表里的一行（主表 8 列的数据源）。 */
export interface MatchEntity {
  id: number
  analysis_id: number
  root_chapter_id: number
  root_chapter_title: string | null
  entity_type: 'function' | 'feature_point'
  entity_name: string
  matched_target_type: 'function' | 'feature_point' | null
  matched_target_id: number | null
  /** 匹配到的基线实体名；目标已删除时为 `null`。 */
  matched_target_name: string | null
  category: MatchCategory
  impact_level: MatchImpactLevel
  confidence: number
  /** 模型逐条理由（原文）。 */
  reasons: string[]
  /** 证据段 JSON 字符串（详情抽屉②解析它）。 */
  diff_excerpt: string | null
  /** 传导链路（**只存章节 id**，前端用章节树拼可读链）。 */
  graph_path: number[] | null
  /** L2 护栏的改判 / 剔除留痕。 */
  guard_note: string | null
  /** 低于后端下发的阈值 → 待人工确认。 */
  low_confidence: boolean
  /** 17 期 T291：是否被人工改判过（有改判痕迹 → 操作列显示【撤销改判】）。 */
  overridden: boolean
  /** 17 期 T291：护栏提示是否已处理（改判后为 true，护栏 Tag 不再显示）。 */
  guard_handled: boolean
  created_at: string
}

/** 单条匹配结果详情（详情抽屉的数据源）。 */
/**
 * 候选清单里的一条（15.6 期 T262）。
 *
 * **字段集冻结**（后端 `match_context.serialize_candidates` 手写 9 个字段）：
 * 「模型这一轮**实际看到**的候选基线实体」。
 */
export interface MatchCandidateSnapshotItem {
  target_type: string
  target_id: number
  name: string
  description: string
  function_name: string
  module_name: string
  source_chapter: string
  /** 入口类预标记（L2 护栏用，后端算好）。 */
  is_entry: boolean
  /** 运维侧词预标记（L2 护栏用，后端算好）。 */
  is_ops_side: boolean
}

/**
 * 传导链的**一跳**（15.6 期 T262）。
 *
 * `confidence` 是「**从分析根到这一跳**」的**累计连乘值**——
 * **不是**这一跳那条边的单边置信度；末位恰等于整条链的连乘值。
 */
export interface MatchHopConfidence {
  chapter_id: number
  confidence: number
  /** 该链的方向（`downstream` 根→章 / `upstream` 引用方→根）。 */
  direction: string
}

export interface MatchEntityDetail extends MatchEntity {
  baseline_revision_id: number
  baseline_revision_version: string | null
  document_name: string | null
  document_version_no: number | null
  /**
   * **原文上下文**（15.5 期 T254 采集 · T256 补全）。
   *
   * 命中行 ±3 行的原文；表格行以 `【表头】` 开头。
   * **解析失败时后端整段透出原文**（读侧容错，绝不 500）。
   */
  raw_context: string
  /** **AI 语义补全**的描述（≤200 字）。 */
  ai_description: string
  /**
   * 补全状态：`generated`（补出来了）/ `unavailable`（问了但没补出，
   * 带固定兜底文案）/ `skipped`（压根没问模型）。
   */
  ai_status: string
  /**
   * **模型这一轮看到的候选清单**（15.6 期 T262）。
   *
   * 按 `analysis_id` 查（**一轮一份**）；查不到 → `[]`。
   */
  candidate_snapshot: MatchCandidateSnapshotItem[]
  /**
   * **命中行在 `raw_context` 块内**的 1-based 行号（15.6 期 T262）。
   *
   * **不是原文行号**——`raw_context` 是重组过的文本（表头被挪到最前）。
   * 定位不到 → `null`（前端不高亮）。
   */
  hit_line_index: number | null
  /**
   * **逐跳置信度**（15.6 期 T262）：与 `graph_path` **逐位对应**；
   * 无扩散 → `null`（**不是空数组**）。
   */
  hop_confidence: MatchHopConfidence[] | null
  /**
   * **逐跳标红阈值**（闸② 实际生效值，**后端下发**，15.6 期 T262）。
   *
   * 下游 = 配置值或 `null`（不标红）；上游 = `0.5`。
   * **与行级 `low_confidence_threshold`（0.7）不是一个数**，别混。
   */
  path_confidence_threshold: number | null
  /**
   * 原文窗口范围（`{start, end}`，**原文**坐标系）。
   *
   * **与 `hit_line_index` 不是同一个坐标系**：
   * 前端高亮用 `hit_line_index`，**不用**这个。
   */
  context_lines: { start: number; end: number } | null
}

/** 章节树的一个节点（左树）。 */
export interface MatchChapterNode {
  id: number
  title: string
  level: number
  children: MatchChapterNode[]
  /** 是否被选为本次**分析根**（`◉根` 徽标）。 */
  is_root: boolean
  /** 扩散方向；没被扩散命中时为 `null`。 */
  direction: MatchDirection | null
  /** 扩散跳数（徽标**只标跳数不标数量**）。 */
  hops: number
  /** 该章命中实体的**类别聚合**（派生展示，只读）。 */
  categories: MatchCategory[]
}

/**
 * 批次状态（15.5 期 T248 · D6 状态机）。
 *
 * `pending` = 已建未跑 / `running` = 正在跑 / `succeeded` = 跑完 /
 * `failed` = 跑挂（结果行 0 行，整批回滚）。
 */
export type MatchBatchStatus = 'pending' | 'running' | 'succeeded' | 'failed'

/**
 * 一个**批次**（= 一次【开始分析】= 一条 `incremental_analyses`）。
 *
 * **批次号由后端编**（B1、B2…，按同范围内 `analysis_id` 升序）——
 * 前端不自己算，两端各算一次早晚对不上。
 */
export interface MatchBatch {
  analysis_id: number
  batch_no: number
  created_at: string
  finished_at: string | null
  status: MatchBatchStatus
  root_chapter_ids: number[]
  root_count: number
  /** 该批次 `active` 结果行数（**含 `new`**）。 */
  active_count: number
  error_code: string | null
  error_message: string | null
}

/** 批次列表的分页信封。 */
export interface MatchBatchPage {
  items: MatchBatch[]
  total: number
  page: number
  page_size: number
}

/**
 * 累加视图里一个实体在**历史各批次**的轨迹。
 *
 * **含 `new`**：「B1 变更 → B2 新增 → B3 变更」是用户判断
 * 「这个实体到底怎么了」的唯一依据。
 */
export interface MatchBatchTrace {
  analysis_id: number
  batch_no: number
  category: MatchCategory
  created_at: string
}

/**
 * 累加视图的一行（**跨批次去重后的代表实体**）。
 *
 * **代表行 = 该实体在范围内 `analysis_id` 最大（最新）的那一次判定**。
 */
export interface MatchAggregateRow {
  entity_type: 'function' | 'feature_point'
  entity_name: string
  latest_result_id: number
  /** 代表行所属的批次（详情抽屉按它查，**不是**当前树上的批次）。 */
  latest_analysis_id: number
  category: MatchCategory
  impact_level: MatchImpactLevel
  confidence: number
  low_confidence: boolean
  matched_target_type: 'function' | 'feature_point' | null
  matched_target_id: number | null
  matched_target_name: string | null
  reasons: string[]
  guard_note: string | null
  graph_path: number[] | null
  source_document_id: number
  source_document_name: string | null
  source_document_version_id: number
  /** **【来源版本】**（D8）：`V{version_no}`。 */
  source_document_version_label: string | null
  source_chapter_id: number
  source_chapter_title: string | null
  /** 该实体在范围内出现过的批次数。 */
  batch_count: number
  /** 历史轨迹（**含 `new`**）。 */
  batches: MatchBatchTrace[]
}

/** 累加视图的统计（**新键**，不写回 `analysis.stats`）。 */
export interface MatchAggregateStats {
  /** 去重后（展示过滤）的实体数——**必须等于 `total`**。 */
  deduped_count: number
  changed_count: number
  affected_count: number
  low_confidence_count: number
  /** 范围内的批次数。 */
  batch_count: number
  /** 去重**前**的原始行数（**含 `new`**）。 */
  deduped_from: number
}

/** 累加视图响应（`GET /match-aggregate`）。 */
export interface MatchAggregatePage {
  items: MatchAggregateRow[]
  stats: MatchAggregateStats
  /** 低置信阈值**由后端下发**（前端不硬编码 0.70）。 */
  low_confidence_threshold: number
  total: number
  page: number
  page_size: number
}

/** 章节树响应（`GET /scope-tree`）。 */
export interface MatchScopeTree {
  analysis_id: number
  document_id: number
  document_version_id: number
  baseline_revision_id: number
  baseline_revision_version: string | null
  document_name: string | null
  document_version_no: number | null
  root_chapter_ids: number[]
  chapters: MatchChapterNode[]
  stats: MatchStats
  /**
   * 低置信阈值**由后端下发**（spec §3.10）——前端不硬编码 0.70，
   * 否则 UI 的筛选与后端的标记会漂移。
   */
  low_confidence_threshold: number
}

/** 建分析记录的响应（`POST /match-analyses`）。 */
export interface MatchAnalysisCreated {
  analysis_id: number
  status: string
  baseline_revision_id: number
  document_id: number
  document_version_id: number
  root_chapter_ids: number[]
  template_name: string | null
}

/** 异步匹配的启动响应（**立即返回**，不等匹配完成）。 */
export interface MatchScopeRunResult {
  analysis_id: number
  task_id: string | null
  status: string
}

/** 进度查询的响应。 */
export interface MatchProgress {
  task_id: string
  task_type: string
  status: 'running' | 'succeeded' | 'failed'
  total: number
  completed: number
  current_chapter_title: string | null
  logs: { index: number; total: number; title: string; level: number }[]
  error_code: string | null
  error_message: string | null
  started_at: string | null
  finished_at: string | null
}

/**
 * 一条**模型运行留痕**（`llm_run_logs` 的一行）。
 *
 * **记的是「模型调用」，不是「用户操作」**——一条 = 一次任务
 * （一次匹配的全程），不是一次 HTTP 调用。表里没有 Prompt 正文 /
 * 模型原文 / token 金额。
 */
export interface MatchRunLog {
  id: number
  task_type: string
  provider_name: string
  model: string
  template_version: number | null
  call_count: number
  latency_ms: number
  status: 'succeeded' | 'failed'
  error_code: string | null
  error_message: string | null
  created_at: string
}

/** 运行留痕的分页信封（**独立分页**，不复用通用 `Page<T>`）。 */
export interface MatchRunLogPage {
  items: MatchRunLog[]
  total: number
  page: number
  page_size: number
}

const MATCH = (projectId: number) => `${INCREMENTAL(projectId)}/match-analyses`
const MATCH_ANALYSES = (projectId: number) => `${INCREMENTAL(projectId)}/analyses`

/**
 * 建一条新链路的分析记录（**只建记录，不跑第一遍**）。
 *
 * **模板由后端按名字取**，前端没有选择权——选错模板会让旧引擎拿
 * `{"match": ...}` 去校验 `{"conclusions": ...}` 根结构，整章失败。
 */
export async function createMatchAnalysis(
  projectId: number,
  body: { baseline_revision_id: number; chapter_ids: number[] },
): Promise<MatchAnalysisCreated> {
  const { data } = await client.post<MatchAnalysisCreated>(
    MATCH(projectId),
    body,
  )
  return data
}

/**
 * 异步跑匹配：**立即返回** `task_id`，后台线程执行。
 *
 * `chapter_ids` / `baseline_revision_id` 省略 → 沿用分析记录上的值。
 */
export async function runScopeMatch(
  projectId: number,
  analysisId: number,
  body: {
    chapter_ids?: number[]
    baseline_revision_id?: number
    progress_task_id?: string
  },
): Promise<MatchScopeRunResult> {
  const { data } = await client.post<MatchScopeRunResult>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/scope-run`,
    body,
  )
  return data
}

/** 读一次匹配进度。**404 → 前端显示「进度不可用」并停止轮询**（不中断后台匹配）。 */
export async function fetchScopeProgress(
  projectId: number,
  analysisId: number,
  taskId: string,
): Promise<MatchProgress> {
  const { data } = await client.get<MatchProgress>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/scope-progress`,
    { params: { task_id: taskId } },
  )
  return data
}

/** 匹配结果列表（主表数据源）。**只含 changed / affected**（AC-394）。 */
export async function fetchMatchResults(
  projectId: number,
  analysisId: number,
  params?: {
    category?: string
    impact_level?: string
    chapter_id?: number
    page?: number
    page_size?: number
  },
): Promise<Page<MatchEntity>> {
  const { data } = await client.get<Page<MatchEntity>>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/match-results`,
    { params },
  )
  return data
}

/** 单条匹配结果详情（详情抽屉数据源）。 */
export async function fetchMatchResult(
  projectId: number,
  analysisId: number,
  resultId: number,
): Promise<MatchEntityDetail> {
  const { data } = await client.get<MatchEntityDetail>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/match-results/${resultId}`,
  )
  return data
}

/** 章节树 + 类别聚合 + 扩散徽标（左树数据源）。 */
export async function fetchScopeTree(
  projectId: number,
  analysisId: number,
): Promise<MatchScopeTree> {
  const { data } = await client.get<MatchScopeTree>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/scope-tree`,
  )
  return data
}

/**
 * 一个**已分析章节**（15.5 期 T251 · spec §5.3）。
 *
 * **只统计 `status='succeeded'` 的批次**（口径 B）：失败批次的**结果行是
 * 0 行**（整批回滚）——标「已分析」却拿不出结果，用户只会以为数据丢了。
 */
export interface MatchAnalyzedChapter {
  chapter_id: number
  /** 该章被几个**成功批次**选为分析根。 */
  batch_count: number
  /** 那些批次里**最晚**的时间。 */
  last_analyzed_at: string
}

/** 已分析章节的分页信封（本端点不分页，`page=1`、`page_size=len(items)`）。 */
export interface MatchAnalyzedChapterPage {
  items: MatchAnalyzedChapter[]
  total: number
  page: number
  page_size: number
}

/**
 * 本轮分析的**模型运行留痕**（`llm_run_logs`）。
 *
 * **不是用户操作审计**——审计记的是「谁在何时做了什么」，这里记的是
 * 「这轮匹配调了几次模型、耗时多久、失败没有」。一条 = 一次任务。
 */
export async function fetchMatchRunLogs(
  projectId: number,
  analysisId: number,
  params?: { page?: number; page_size?: number },
): Promise<MatchRunLogPage> {
  const { data } = await client.get<MatchRunLogPage>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/run-logs`,
    { params },
  )
  return data
}

/**
 * **批次列表**（15.5 期 T248 · AC-408）。
 *
 * **一个批次 = 一次【开始分析】**。页面挂载时拉它，
 * **默认选中最新的 `succeeded` 批次**（AC-430）。
 *
 * **两个查询参数都可选**：不传 → 返回该项目**全部**匹配批次。
 */
export async function fetchMatchBatches(
  projectId: number,
  params?: {
    document_version_id?: number
    baseline_revision_id?: number
    page?: number
    page_size?: number
  },
): Promise<MatchBatchPage> {
  const { data } = await client.get<MatchBatchPage>(
    `${INCREMENTAL(projectId)}/match-batches`,
    { params },
  )
  return data
}

/**
 * **累加视图**（15.5 期 T249 · AC-409 ~ AC-412）。
 *
 * **只读**：跨批次混选固化会产生「部分冲突整批 409」且归属不清（D2）——
 * 累加视图**不允许**勾选固化，只能「前往该批次」。
 *
 * **两个查询参数都可选**：不传 → 聚合该项目全部匹配批次的结果。
 */
export async function fetchMatchAggregate(
  projectId: number,
  params?: {
    document_version_id?: number
    baseline_revision_id?: number
    category?: string
    impact_level?: string
    keyword?: string
    page?: number
    page_size?: number
  },
): Promise<MatchAggregatePage> {
  const { data } = await client.get<MatchAggregatePage>(
    `${INCREMENTAL(projectId)}/match-aggregate`,
    { params },
  )
  return data
}

/**
 * **已分析章节**（15.5 期 T251 · AC-416 / AC-417）。
 *
 * 左树角标「已分析 ×N」的数据源：**只统计 `succeeded` 的批次**（口径 B）。
 *
 * **`document_version_id` 可选**：不传 → 返回该项目全部版本的已分析章节。
 */
export async function fetchAnalyzedChapters(
  projectId: number,
  params?: { document_version_id?: number },
): Promise<MatchAnalyzedChapterPage> {
  const { data } = await client.get<MatchAnalyzedChapterPage>(
    `${INCREMENTAL(projectId)}/match-analyzed-chapters`,
    { params },
  )
  return data
}

/**
 * 【应用变更】：把勾选的匹配行写成基线标签 + 字段级回写。
 *
 * **不幂等**：同一目标重复固化 → 409 `DUPLICATE_LABEL`。
 * 回写内容与现有内容不同 → 409 `MATCH_WRITEBACK_CONFLICT`（带 `confirm=true` 重提确认）；
 * 字段语义校验不过 → 409 `MATCH_WRITEBACK_FIELD_MISMATCH`（整批不写，无二次确认）。
 * 响应含 7 个 `writeback_*` 字段（19 期 T310b 再追加 provenance 计数 / 来源分析批次 /
 * 被截断字段名）。
 */
export async function applyMatchResults(
  projectId: number,
  analysisId: number,
  items: { target_type: string; target_id: number; label_type: string }[],
  options?: { confirm?: boolean; confirm_fields?: string[] },
): Promise<ImpactReviewResult> {
  const { data } = await client.post<ImpactReviewResult>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/match-results/apply`,
    { items, ...(options ?? {}) },
  )
  return data
}

/**
 * 【撤销】的结果（15.6 期 T266 · AC-437）。
 *
 * **响应极简**：撤销后前端要做的只是**刷新主表**（该行会消失），
 * **不渲染标签对象**——与 `apply` 的 `ImpactReviewResult` 同款极简。
 */
export interface MatchRevokeResult {
  revoked: boolean
  /** 被撤销的匹配结果行 id。 */
  result_id: number
  /** 被清除的基线标签 id（排障用）。 */
  label_id: number
}

/**
 * 【撤销】一条匹配结果：标签失效（`cleared`）+ 结果行归档（`archived`）。
 *
 * **不幂等**：重复撤销 → **409 `LABEL_ALREADY_CLEARED`**。
 */
export async function revokeMatchResult(
  projectId: number,
  analysisId: number,
  resultId: number,
): Promise<MatchRevokeResult> {
  const { data } = await client.post<MatchRevokeResult>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/match-results/${resultId}/revoke`,
  )
  return data
}

/**
 * 【人工改判】入参（17 期 T291 · AC-495）。
 *
 * `target_type` 只允许基线功能 / 功能点；`note` 可选（≤500 字）。
 */
export interface MatchOverrideIn {
  target_type: 'function' | 'feature_point'
  target_id: number
  note?: string | null
}

/**
 * 【人工改判】结果（17 期 T291 · AC-495）。
 *
 * **只回结果**：改判后该行自动勾选是前端行为（D11）；后端不做勾选状态持久化。
 */
export interface MatchOverrideOut {
  overridden: boolean
  result_id: number
  target_type: 'function' | 'feature_point'
  target_id: number
  target_name: string
}

/**
 * 【撤销改判】结果（17 期 T291 · AC-502）。
 *
 * 还原后的目标原样回给前端（原目标为空时三字段为 `null`）。
 */
export interface MatchOverrideRevertOut {
  reverted: boolean
  result_id: number
  target_type: 'function' | 'feature_point' | null
  target_id: number | null
  target_name: string | null
}

/**
 * 【人工改判】把一条匹配结果的指向改成人工指定的基线实体（17 期 T291）。
 *
 * **只改结论行**：原值留痕（`overridden_from`）、`category` 不改、
 * **已固化标签不动**；目标必须同项目基线 + 同版本（跨项目 / 跨版本 → 400
 * `INVALID_MATCH_OVERRIDE`）。
 */
export async function overrideMatchResult(
  projectId: number,
  analysisId: number,
  resultId: number,
  payload: MatchOverrideIn,
): Promise<MatchOverrideOut> {
  const { data } = await client.post<MatchOverrideOut>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/match-results/${resultId}/override`,
    payload,
  )
  return data
}

/**
 * 【撤销改判】还原 `matched_target_*` + 清空 4 个留痕列（17 期 T291 · AC-502）。
 *
 * **不幂等**：没有改判痕迹时 → 409 `MATCH_OVERRIDE_MISSING`。
 */
export async function revertMatchOverride(
  projectId: number,
  analysisId: number,
  resultId: number,
): Promise<MatchOverrideRevertOut> {
  const { data } = await client.delete<MatchOverrideRevertOut>(
    `${MATCH_ANALYSES(projectId)}/${analysisId}/match-results/${resultId}/override`,
  )
  return data
}

/* -------------------------------------- 系统设置：大模型配置（06） */

export type LlmProviderStatus = 'active' | 'disabled'

export interface LlmProvider {
  id: number
  name: string
  provider_type: string
  base_url: string
  model: string
  /** 只有掩码（形如 `sk-****1234`），后端不返回明文也不返回密文。 */
  api_key_masked: string
  timeout_seconds: number
  status: LlmProviderStatus
  is_default: boolean
  /** 12.11 期：关闭推理模型的思维链。后端默认关。 */
  disable_thinking: boolean
  /** 12.11 期：输出 token 上界。`null` = 不限制。 */
  max_tokens: number | null
  last_test_status: 'succeeded' | 'failed' | null
  last_test_at: string | null
  last_test_error: string | null
  created_at: string
  updated_at: string
}

export interface LlmProviderPayload {
  name: string
  base_url: string
  /** 新建必填；编辑时留空表示「不修改现有 Key」。 */
  api_key?: string
  model: string
  timeout_seconds?: number
  status?: LlmProviderStatus
  is_default?: boolean
  /** 12.11 期：不传 = 不动；新建时后端默认关。 */
  disable_thinking?: boolean
  /** 12.11 期：**显式传 `null` 才会清空上界**（不传 = 保持原值）。 */
  max_tokens?: number | null
}

export interface LlmProviderTestResult {
  ok: boolean
  latency_ms: number
  model: string | null
  message: string
}

export async function listLlmProviders(): Promise<LlmProvider[]> {
  const { data } = await client.get<LlmProvider[]>('/admin/llm-providers')
  return data
}

export async function createLlmProvider(
  payload: LlmProviderPayload,
): Promise<LlmProvider> {
  const { data } = await client.post<LlmProvider>('/admin/llm-providers', payload)
  return data
}

export async function updateLlmProvider(
  providerId: number,
  payload: Partial<LlmProviderPayload>,
): Promise<LlmProvider> {
  const { data } = await client.put<LlmProvider>(
    `/admin/llm-providers/${providerId}`,
    payload,
  )
  return data
}

/** 连通性测试：失败也返回 200 + `ok=false`，不是异常。 */
export async function testLlmProvider(
  providerId: number,
): Promise<LlmProviderTestResult> {
  const { data } = await client.post<LlmProviderTestResult>(
    `/admin/llm-providers/${providerId}/test`,
  )
  return data
}

/* -------------------------------------- 系统设置：提示词模板（06） */

/** 模板列表项：不含 Prompt 正文。 */
export interface PromptTemplateBrief {
  id: number
  name: string
  task_type: string
  description: string | null
  version_no: number
  status: 'active' | 'disabled'
  updated_at: string
}

/** 模板详情：列表项 + 完整正文。 */
export interface PromptTemplateDetail extends PromptTemplateBrief {
  system_prompt: string
  user_prompt: string
  created_at: string
}

export interface PromptTemplateUpdatePayload {
  name?: string
  description?: string
  system_prompt?: string
  user_prompt?: string
  status?: 'active' | 'disabled'
}

/** 只读模板项：普通成员可见的元信息，没有正文。 */
export interface AvailablePromptTemplate {
  id: number
  name: string
  task_type: string
  version_no: number
  description: string | null
}

export async function listPromptTemplates(params?: {
  task_type?: string
  status?: string
  page?: number
  page_size?: number
}): Promise<Page<PromptTemplateBrief>> {
  const { data } = await client.get<Page<PromptTemplateBrief>>(
    '/admin/prompt-templates',
    { params },
  )
  return data
}

export async function fetchPromptTemplate(
  templateId: number,
): Promise<PromptTemplateDetail> {
  const { data } = await client.get<PromptTemplateDetail>(
    `/admin/prompt-templates/${templateId}`,
  )
  return data
}

/** 编辑模板。**只有正文变化时后端才会把版本号 +1。** */
export async function updatePromptTemplate(
  templateId: number,
  payload: PromptTemplateUpdatePayload,
): Promise<PromptTemplateDetail> {
  const { data } = await client.put<PromptTemplateDetail>(
    `/admin/prompt-templates/${templateId}`,
    payload,
  )
  return data
}

/** 可用模板列表（登录即可）：只返回 active，且不含正文。 */
export async function listAvailablePromptTemplates(
  taskType?: string,
): Promise<AvailablePromptTemplate[]> {
  const { data } = await client.get<{ items: AvailablePromptTemplate[] }>(
    '/prompt-templates',
    { params: taskType ? { task_type: taskType } : undefined },
  )
  return data.items
}

/* ------------------------------------------------------ 测试点分析（07） */

export type TestPointAnalysisStatus = 'pending' | 'running' | 'succeeded' | 'failed'
export type TestPointStatus = 'pending' | 'approved' | 'rejected'
export type TestPointPriority = 'high' | 'medium' | 'low'
export type TestPointTargetType = 'function' | 'feature_point'
export type TestPointSourceType = 'llm' | 'manual'

/** 丢弃明细：只留痕，不写业务表。 */
export interface TestPointDiscard {
  chapter_id: number
  chapter_title: string
  name: string
  target_type?: string
  target_id?: number
  code: string
}

export interface TestPointStats {
  chapter_count: number
  processed_count: number
  test_point_count: number
  discarded_count: number
  skipped_empty_count: number
  discarded: TestPointDiscard[]
}

export interface TestPointAnalysis {
  id: number
  project_id: number
  template_id: number
  template_name: string | null
  template_version: number
  provider: string
  /** 作为依据的增量分析记录；没有则为 null。 */
  analysis_id: number | null
  baseline_revision_id: number | null
  document_id: number | null
  document_name: string | null
  document_version_id: number | null
  status: TestPointAnalysisStatus
  error_code: string | null
  error_message: string | null
  stats: TestPointStats | null
  started_at: string | null
  finished_at: string | null
  created_by: number
  created_at: string
}

export interface TestPointAnalysisDetail extends TestPointAnalysis {
  points: TestPoint[]
}

export interface TestPoint {
  id: number
  project_id: number
  /** 来源生成记录；手工新增为 null。 */
  analysis_id: number | null
  name: string
  target_type: TestPointTargetType
  target_id: number
  /** 落库快照——目标后来改名、被删，历史测试点仍对得上原文。 */
  target_name: string
  priority: TestPointPriority
  precondition: string | null
  verification: string | null
  chapter_id: number | null
  chapter_title: string | null
  source_label_id: number | null
  source_conclusion_id: number | null
  status: TestPointStatus
  reviewed_by: number | null
  reviewed_at: string | null
  review_comment: string | null
  /** 依赖的基线标签被清除后置真，只提示复核，不改内容。 */
  needs_review: boolean
  needs_review_reason: string | null
  needs_review_at: string | null
  source_type: TestPointSourceType
  created_by: number
  created_at: string
  updated_at: string
}

export interface TestPointAnalysisPayload {
  template_id: number
  analysis_id?: number | null
  baseline_revision_id?: number | null
  document_id?: number | null
  document_version_id?: number | null
  chapter_ids?: number[] | null
}

export interface TestPointPayload {
  name: string
  target_type: TestPointTargetType
  target_id: number
  priority?: TestPointPriority
  precondition?: string | null
  verification?: string | null
  chapter_id?: number | null
}

/** 手工改：只接受这 4 个字段，传别的会 400 `TEST_POINT_INVALID`。 */
export interface TestPointUpdatePayload {
  name?: string
  priority?: TestPointPriority
  precondition?: string | null
  verification?: string | null
}

const TEST_POINTS = (projectId: number) => `/projects/${projectId}/test-points`

export async function listTestPointAnalyses(
  projectId: number,
  params?: { page?: number; page_size?: number },
): Promise<Page<TestPointAnalysis>> {
  const { data } = await client.get<Page<TestPointAnalysis>>(
    `${TEST_POINTS(projectId)}/analyses`,
    { params },
  )
  return data
}

/** 发起生成。后端同步跑完才返回，响应直接带上产出的测试点。 */
export async function createTestPointAnalysis(
  projectId: number,
  payload: TestPointAnalysisPayload,
): Promise<TestPointAnalysisDetail> {
  const { data } = await client.post<TestPointAnalysisDetail>(
    `${TEST_POINTS(projectId)}/analyses`,
    payload,
  )
  return data
}

export async function fetchTestPointAnalysis(
  projectId: number,
  analysisId: number,
): Promise<TestPointAnalysisDetail> {
  const { data } = await client.get<TestPointAnalysisDetail>(
    `${TEST_POINTS(projectId)}/analyses/${analysisId}`,
  )
  return data
}

export async function listTestPointAnalysisPoints(
  projectId: number,
  analysisId: number,
): Promise<TestPoint[]> {
  const { data } = await client.get<TestPoint[]>(
    `${TEST_POINTS(projectId)}/analyses/${analysisId}/points`,
  )
  return data
}

/** 删除生成记录，连带删除它产出的测试点；已有评审通过的点会 409。 */
export async function deleteTestPointAnalysis(
  projectId: number,
  analysisId: number,
): Promise<void> {
  await client.delete(`${TEST_POINTS(projectId)}/analyses/${analysisId}`)
}

export async function listTestPoints(
  projectId: number,
  params?: {
    status?: TestPointStatus
    target_type?: TestPointTargetType
    target_id?: number
    analysis_id?: number
    page?: number
    page_size?: number
  },
): Promise<Page<TestPoint>> {
  const { data } = await client.get<Page<TestPoint>>(`${TEST_POINTS(projectId)}/points`, {
    params,
  })
  return data
}

export async function createTestPoint(
  projectId: number,
  payload: TestPointPayload,
): Promise<TestPoint> {
  const { data } = await client.post<TestPoint>(`${TEST_POINTS(projectId)}/points`, payload)
  return data
}

export async function fetchTestPoint(projectId: number, pointId: number): Promise<TestPoint> {
  const { data } = await client.get<TestPoint>(`${TEST_POINTS(projectId)}/points/${pointId}`)
  return data
}

export async function updateTestPoint(
  projectId: number,
  pointId: number,
  payload: TestPointUpdatePayload,
): Promise<TestPoint> {
  const { data } = await client.patch<TestPoint>(
    `${TEST_POINTS(projectId)}/points/${pointId}`,
    payload,
  )
  return data
}

export async function deleteTestPoint(projectId: number, pointId: number): Promise<void> {
  await client.delete(`${TEST_POINTS(projectId)}/points/${pointId}`)
}

export async function reviewTestPoint(
  projectId: number,
  pointId: number,
  payload: { action: 'approve' | 'reject'; comment?: string | null },
): Promise<TestPoint> {
  const { data } = await client.post<TestPoint>(
    `${TEST_POINTS(projectId)}/points/${pointId}/review`,
    payload,
  )
  return data
}

/* ------------------------------------------------------ 测试用例分析（08） */

export type TestCaseAnalysisStatus = 'pending' | 'running' | 'succeeded' | 'failed'
export type TestCaseStatus = 'pending' | 'approved' | 'rejected'
export type TestCasePriority = 'high' | 'medium' | 'low'
export type TestCaseType = 'functional' | 'api' | 'ui'
export type TestCaseSourceType = 'llm' | 'manual'

/** 丢弃明细：只留痕，不写业务表。 */
export interface TestCaseDiscard {
  test_point_id: number
  test_point_name: string
  title: string
  code: string
}

export interface TestCaseStats {
  test_point_count: number
  case_count: number
  step_count: number
  discarded_count: number
  discarded: TestCaseDiscard[]
}

export interface TestCaseAnalysis {
  id: number
  project_id: number
  template_id: number
  template_name: string | null
  template_version: number
  provider: string
  /** 作为依据的测试点批次；没有则为 null。 */
  test_point_analysis_id: number | null
  chapter_ids: number[] | null
  status: TestCaseAnalysisStatus
  error_code: string | null
  error_message: string | null
  stats: TestCaseStats | null
  started_at: string | null
  finished_at: string | null
  created_by: number
  created_at: string
}

export interface TestCaseStep {
  step_no: number
  action: string
  expected: string
}

export interface TestCase {
  id: number
  project_id: number
  /** 来源生成记录；手工新增为 null。 */
  analysis_id: number | null
  test_point_id: number
  /** 落库快照——测试点后来改名、被删，历史用例仍对得上原文。 */
  test_point_name: string
  title: string
  case_type: TestCaseType
  priority: TestCasePriority
  precondition: string | null
  target_type: string
  target_id: number
  target_name: string
  chapter_id: number | null
  chapter_title: string | null
  status: TestCaseStatus
  reviewed_by: number | null
  reviewed_at: string | null
  review_comment: string | null
  source_type: TestCaseSourceType
  /** 源测试点变了或被删 → 待复核。读时派生，不落库。 */
  needs_review: boolean
  needs_review_reason: string | null
  needs_review_ack_at: string | null
  created_by: number
  created_at: string
  updated_at: string
  steps: TestCaseStep[]
}

export interface TestCaseAnalysisDetail extends TestCaseAnalysis {
  cases: TestCase[]
}

export interface TestCaseAnalysisPayload {
  template_id: number
  /** 显式指定测试点：严格模式，任一不满足就 400。 */
  test_point_ids?: number[] | null
  chapter_ids?: number[] | null
  target_type?: string | null
  target_id?: number | null
  test_point_analysis_id?: number | null
}

export interface TestCasePayload {
  test_point_id: number
  title: string
  case_type?: TestCaseType
  priority?: TestCasePriority
  precondition?: string | null
  steps?: Array<{ action: string; expected?: string | null }>
}

/** 手工改：只接受这 4 个字段，传别的会 400 `TEST_CASE_INVALID`。 */
export interface TestCaseUpdatePayload {
  title?: string
  case_type?: TestCaseType
  priority?: TestCasePriority
  precondition?: string | null
}

const TEST_CASES = (projectId: number) => `/projects/${projectId}/test-cases`

export async function listTestCaseAnalyses(
  projectId: number,
  params?: { page?: number; page_size?: number },
): Promise<Page<TestCaseAnalysis>> {
  const { data } = await client.get<Page<TestCaseAnalysis>>(
    `${TEST_CASES(projectId)}/analyses`,
    { params },
  )
  return data
}

/** 发起生成。后端同步跑完才返回，响应直接带上产出的用例。 */
export async function createTestCaseAnalysis(
  projectId: number,
  payload: TestCaseAnalysisPayload,
): Promise<TestCaseAnalysisDetail> {
  const { data } = await client.post<TestCaseAnalysisDetail>(
    `${TEST_CASES(projectId)}/analyses`,
    payload,
  )
  return data
}

export async function fetchTestCaseAnalysis(
  projectId: number,
  analysisId: number,
): Promise<TestCaseAnalysisDetail> {
  const { data } = await client.get<TestCaseAnalysisDetail>(
    `${TEST_CASES(projectId)}/analyses/${analysisId}`,
  )
  return data
}

/** 删除生成记录，连带删除它产出的用例；已有评审通过的用例会 409。 */
export async function deleteTestCaseAnalysis(
  projectId: number,
  analysisId: number,
): Promise<void> {
  await client.delete(`${TEST_CASES(projectId)}/analyses/${analysisId}`)
}

export async function listTestCases(
  projectId: number,
  params?: {
    status?: TestCaseStatus
    test_point_id?: number
    target_type?: string
    target_id?: number
    analysis_id?: number
    needs_review?: boolean
    page?: number
    page_size?: number
  },
): Promise<Page<TestCase>> {
  const { data } = await client.get<Page<TestCase>>(`${TEST_CASES(projectId)}/cases`, {
    params,
  })
  return data
}

export async function createTestCase(
  projectId: number,
  payload: TestCasePayload,
): Promise<TestCase> {
  const { data } = await client.post<TestCase>(`${TEST_CASES(projectId)}/cases`, payload)
  return data
}

export async function fetchTestCase(projectId: number, caseId: number): Promise<TestCase> {
  const { data } = await client.get<TestCase>(`${TEST_CASES(projectId)}/cases/${caseId}`)
  return data
}

export async function updateTestCase(
  projectId: number,
  caseId: number,
  payload: TestCaseUpdatePayload,
): Promise<TestCase> {
  const { data } = await client.patch<TestCase>(
    `${TEST_CASES(projectId)}/cases/${caseId}`,
    payload,
  )
  return data
}

export async function deleteTestCase(projectId: number, caseId: number): Promise<void> {
  await client.delete(`${TEST_CASES(projectId)}/cases/${caseId}`)
}

/** 整体覆盖步骤——序号由服务端按数组顺序重排。 */
export async function replaceTestCaseSteps(
  projectId: number,
  caseId: number,
  steps: Array<{ action: string; expected?: string | null }>,
): Promise<TestCase> {
  const { data } = await client.put<TestCase>(
    `${TEST_CASES(projectId)}/cases/${caseId}/steps`,
    { steps },
  )
  return data
}

export async function reviewTestCase(
  projectId: number,
  caseId: number,
  payload: { action: 'approve' | 'reject'; comment?: string | null },
): Promise<TestCase> {
  const { data } = await client.post<TestCase>(
    `${TEST_CASES(projectId)}/cases/${caseId}/review`,
    payload,
  )
  return data
}

/** 确认已复核：刷新源测试点快照，之后不再提示。 */
export async function ackTestCase(projectId: number, caseId: number): Promise<TestCase> {
  const { data } = await client.post<TestCase>(
    `${TEST_CASES(projectId)}/cases/${caseId}/ack`,
  )
  return data
}

/** 导出 Excel：下载要带 Bearer 头，走 XHR 取 blob。 */
export async function exportTestCases(
  projectId: number,
  params?: {
    status?: TestCaseStatus
    test_point_id?: number
    target_type?: string
    target_id?: number
    analysis_id?: number
  },
): Promise<{ blob: Blob; fileName: string }> {
  const response = await client.get(`${TEST_CASES(projectId)}/cases/export`, {
    params,
    responseType: 'blob',
  })
  const disposition = String(response.headers['content-disposition'] ?? '')
  const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)?.[1]
  const plain = disposition.match(/filename="?([^";]+)"?/i)?.[1]
  return {
    blob: response.data as Blob,
    fileName: encoded ? decodeURIComponent(encoded) : (plain ?? '测试用例.xlsx'),
  }
}

/* ------------------------------------------------------ 自动化执行（09） */

export type AutomationFramework = 'pytest' | 'playwright'
export type AutomationAssetStatus = 'active' | 'archived'
export type AutomationScanStatus = 'new' | 'existing'
export type AutomationRunStatus = 'running' | 'succeeded' | 'failed'
export type AutomationResult = 'passed' | 'failed' | 'skipped'

/** 扫描清单里的一项（还没入库）。 */
export interface ScannedAsset {
  file_path: string
  name: string
  framework: AutomationFramework
  parse_confidence: number
  detected_cases: number
  status: AutomationScanStatus
  existing_asset_id: number | null
  low_confidence: boolean
}

/** 扫描结果。`root` 只是**相对展示名**（后端绝不返回绝对路径）。 */
export interface ScanResult {
  root: string
  directory: string
  scanned_files: number
  matched: number
  skipped: number
  assets: ScannedAsset[]
}

/** 一个自动化资产。 */
export interface AutomationAsset {
  id: number
  project_id: number
  name: string
  file_path: string
  framework: AutomationFramework
  source: string
  parse_confidence: number | null
  detected_cases: number
  linked_case_id: number | null
  /** 关联用例的**当前**名称。 */
  linked_case_title: string | null
  /** 关联的用例已被 08 物理删除。 */
  linked_case_deleted: boolean
  status: AutomationAssetStatus
  created_by: number
  created_at: string
}

/** 入库结果里的一项。 */
export interface CreatedAssetItem {
  file_path: string
  asset_id: number | null
  skipped: boolean
  reason: string | null
}

export interface AssetsCreateResult {
  created: number
  skipped: number
  items: CreatedAssetItem[]
}

/** 一条明细的追溯链——全部来自 08 已落库的用例快照。 */
export interface AutomationTraceability {
  linked_case_id: number | null
  case_title: string | null
  test_point_name: string | null
  target_name: string | null
  chapter_title: string | null
  /** 关联的用例已被 08 物理删除 → 只显示执行时的快照。 */
  source_case_deleted: boolean
}

/** 一条执行明细（粒度是**资产**，不是 pytest 的测试函数）。 */
export interface AutomationRunItem {
  asset_id: number
  file_path: string | null
  framework: AutomationFramework | null
  result: AutomationResult
  duration_ms: number | null
  error: string | null
  traceability: AutomationTraceability
}

/** 统计按**资产**维度，与明细行数始终一致。 */
export interface AutomationRunStats {
  total: number
  passed: number
  failed: number
  skipped: number
}

/**
 * 一次执行记录。
 *
 * `status` 表达「系统是否正常完成执行」：
 * `succeeded` = pytest 进程**正常跑完**（**哪怕 exit_code 是 1**——
 * 那只是「有测试失败」，是业务结果）；`failed` = 跑不起来，此时 `error` 非空。
 * **用例结果看 `items[].result`，两者不能混。**
 */
export interface AutomationRun {
  id: number
  project_id: number
  framework: AutomationFramework
  status: AutomationRunStatus
  exit_code: number | null
  stats: AutomationRunStats | null
  error: string | null
  started_at: string | null
  finished_at: string | null
  duration_ms: number | null
  created_by: number
  created_at: string
  items: AutomationRunItem[]
}

/** 单次报告：比列表多一份 `log`（执行输出）。 */
export interface AutomationRunReport extends AutomationRun {
  log: string | null
}

const AUTOMATION = (projectId: number) => `/projects/${projectId}/automation`

/** 扫描目录。**只出清单，不入库**——入库是另一个动作（人工确认）。 */
export async function scanAutomationAssets(
  projectId: number,
  directory: string,
): Promise<ScanResult> {
  const { data } = await client.post<ScanResult>(`${AUTOMATION(projectId)}/scan`, {
    directory,
  })
  return data
}

export async function listAutomationAssets(
  projectId: number,
  params?: {
    framework?: AutomationFramework
    status?: AutomationAssetStatus
    linked_case_id?: number
    page?: number
    page_size?: number
  },
): Promise<Page<AutomationAsset>> {
  const { data } = await client.get<Page<AutomationAsset>>(`${AUTOMATION(projectId)}/assets`, {
    params,
  })
  return data
}

/** 人工确认后批量入库。置信度与用例数由服务端重扫重算，不采信前端传值。 */
export async function createAutomationAssets(
  projectId: number,
  assets: Array<{
    file_path: string
    name?: string | null
    framework: AutomationFramework
    parse_confidence?: number | null
    detected_cases?: number | null
    skip?: boolean
  }>,
): Promise<AssetsCreateResult> {
  const { data } = await client.post<AssetsCreateResult>(`${AUTOMATION(projectId)}/assets`, {
    assets,
  })
  return data
}

export async function fetchAutomationAsset(
  projectId: number,
  assetId: number,
): Promise<AutomationAsset> {
  const { data } = await client.get<AutomationAsset>(
    `${AUTOMATION(projectId)}/assets/${assetId}`,
  )
  return data
}

/** 改资产（项目管理员）：关联 / 解绑用例、归档 / 恢复、刷新用例数。 */
export async function updateAutomationAsset(
  projectId: number,
  assetId: number,
  payload: {
    linked_case_id?: number | null
    status?: AutomationAssetStatus
    detected_cases?: number | null
  },
): Promise<AutomationAsset> {
  const { data } = await client.patch<AutomationAsset>(
    `${AUTOMATION(projectId)}/assets/${assetId}`,
    payload,
  )
  return data
}

/** 触发执行（**项目管理员**）。后端同步跑完才返回。 */
export async function createAutomationRun(
  projectId: number,
  assetIds: number[],
): Promise<AutomationRun> {
  const { data } = await client.post<AutomationRun>(`${AUTOMATION(projectId)}/runs`, {
    asset_ids: assetIds,
  })
  return data
}

export async function listAutomationRuns(
  projectId: number,
  params?: { page?: number; page_size?: number },
): Promise<Page<AutomationRun>> {
  const { data } = await client.get<Page<AutomationRun>>(`${AUTOMATION(projectId)}/runs`, {
    params,
  })
  return data
}

/** 单次报告：明细 + 追溯链 + 统计 + 日志。 */
export async function fetchAutomationRunReport(
  projectId: number,
  runId: number,
): Promise<AutomationRunReport> {
  const { data } = await client.get<AutomationRunReport>(
    `${AUTOMATION(projectId)}/runs/${runId}`,
  )
  return data
}

/* ------------------------------------------------------ 流程基线（10） */

export type ProcessSourceType = 'manual' | 'document_derived'
export type ProcessStatus = 'active' | 'archived'
export type ProcessTargetType = 'function' | 'feature_point'
export type ProcessRevisionStatus = 'submitted' | 'approved' | 'rejected'

/** 一步操作。`step_no` 由服务端按数组顺序重排——前端不发。 */
export interface ProcessStep {
  step_no: number
  action: string
  expected: string
}

/**
 * 一条关联（场景 ↔ 功能基线）。
 *
 * `target_id` 是**逻辑引用**（不建外键），`target_name` 是**落库时的名称快照**——
 * 目标被 04 物理删除后链接行仍在，读取时返回快照名并标「目标已删除」。
 */
export interface ProcessLink {
  target_type: ProcessTargetType
  target_id: number
  target_name: string
  target_deleted: boolean
}

/**
 * 一个业务场景。
 *
 * **来源追溯 6 列**在 `source_type='manual'` 时**全为 null**（PRD：
 * 手工添加不做追溯要求）。
 */
export interface ProcessScenario {
  id: number
  project_id: number
  name: string
  description: string | null
  precondition: string | null
  source_type: ProcessSourceType
  status: ProcessStatus
  /** 场景自身的修订次数，**不是**快照版本号。 */
  version_no: number
  source_document_id: number | null
  source_version_id: number | null
  source_chapter_id: number | null
  source_chapter_title: string | null
  source_method: string | null
  source_analysis_id: number | null
  created_by: number
  created_at: string
  updated_at: string
  step_count: number
  link_count: number
  steps: ProcessStep[]
  links: ProcessLink[]
}

/** 批量新建里的一个场景（手工添加 / 反推候选采纳共用）。 */
export interface ProcessScenarioCreate {
  name: string
  description?: string | null
  precondition?: string | null
  source_type?: ProcessSourceType
  status?: ProcessStatus | null
  /** 文档反推来源的**三元组**（`document_derived` 时必填且自洽）。 */
  source_document_id?: number | null
  source_version_id?: number | null
  source_chapter_id?: number | null
  source_chapter_title?: string | null
  source_method?: string | null
  steps?: Array<{ action: string; expected?: string | null }>
  links?: Array<{ target_type: ProcessTargetType; target_id: number }>
}

export interface ProcessScenarioCreatedItem {
  index: number
  id: number
  name: string
  source_type: ProcessSourceType
  version_no: number
  step_count: number
  link_count: number
}

export interface ProcessScenarioCreated {
  created: number
  items: ProcessScenarioCreatedItem[]
}

/** 反推候选里的一步。 */
export interface ProcessDerivedStep {
  action: string
  expected: string
}

/** 反推候选里的一条关联建议。 */
export interface ProcessDerivedLink {
  target_type: ProcessTargetType
  target_id: number
  target_name: string
}

/** 一个候选场景（**尚未落库**，所以没有 id）。 */
export interface ProcessDerivedScenario {
  name: string
  description: string | null
  precondition: string | null
  confidence: number | null
  rationale: string | null
  source_chapter_id: number | null
  source_chapter_title: string | null
  steps: ProcessDerivedStep[]
  links: ProcessDerivedLink[]
}

/** 反推响应。**不写表**——候选只是临时草稿。 */
export interface ProcessDeriveResult {
  chapter_count: number
  processed_count: number
  candidate_count: number
  skipped_chapters: Array<{ chapter_id: number; reason: string }>
  scenarios: ProcessDerivedScenario[]
}

/** 一份快照（列表项）。`version_no` 在审核中 / 已驳回时为 null。 */
export interface ProcessRevision {
  id: number
  project_id: number
  version_no: number | null
  status: ProcessRevisionStatus
  scenario_count: number
  step_count: number
  link_count: number
  submitted_by: number | null
  submitted_at: string | null
  reviewed_by: number | null
  reviewed_at: string | null
  review_comment: string | null
  created_at: string
}

/** 快照详情：同时给 `draft_snapshot` 与 `structure_json` 的**原文**。 */
export interface ProcessRevisionDetail extends ProcessRevision {
  draft_snapshot: string | null
  structure_json: string | null
}

const PROCESS_BASELINES = (projectId: number) =>
  `/projects/${projectId}/process-baselines`

export async function listProcessScenarios(
  projectId: number,
  params?: {
    keyword?: string
    source_type?: ProcessSourceType
    status?: ProcessStatus | 'all'
    page?: number
    page_size?: number
  },
): Promise<Page<ProcessScenario>> {
  const { data } = await client.get<Page<ProcessScenario>>(
    `${PROCESS_BASELINES(projectId)}/scenarios`,
    { params },
  )
  return data
}

/** **批量**新建场景。任一条校验失败 → 整批拒，不半批。 */
export async function createProcessScenarios(
  projectId: number,
  scenarios: ProcessScenarioCreate[],
): Promise<ProcessScenarioCreated> {
  const { data } = await client.post<ProcessScenarioCreated>(
    `${PROCESS_BASELINES(projectId)}/scenarios`,
    { scenarios },
  )
  return data
}

export async function fetchProcessScenario(
  projectId: number,
  scenarioId: number,
): Promise<ProcessScenario> {
  const { data } = await client.get<ProcessScenario>(
    `${PROCESS_BASELINES(projectId)}/scenarios/${scenarioId}`,
  )
  return data
}

/** 改场景元数据。来源追溯 6 列**只读**——传了也不写。 */
export async function updateProcessScenario(
  projectId: number,
  scenarioId: number,
  payload: {
    name?: string
    description?: string | null
    precondition?: string | null
    status?: ProcessStatus
  },
): Promise<ProcessScenario> {
  const { data } = await client.patch<ProcessScenario>(
    `${PROCESS_BASELINES(projectId)}/scenarios/${scenarioId}`,
    payload,
  )
  return data
}

export async function deleteProcessScenario(
  projectId: number,
  scenarioId: number,
): Promise<void> {
  await client.delete(`${PROCESS_BASELINES(projectId)}/scenarios/${scenarioId}`)
}

/** 整体覆盖步骤——序号由服务端按数组顺序重排，**前端不发 `step_no`**。 */
export async function replaceProcessSteps(
  projectId: number,
  scenarioId: number,
  steps: Array<{ action: string; expected?: string | null }>,
): Promise<ProcessScenario> {
  const { data } = await client.put<ProcessScenario>(
    `${PROCESS_BASELINES(projectId)}/scenarios/${scenarioId}/steps`,
    { steps },
  )
  return data
}

/** 整体覆盖关联（**空数组合法** = 清空关联）。 */
export async function replaceProcessLinks(
  projectId: number,
  scenarioId: number,
  links: Array<{ target_type: ProcessTargetType; target_id: number }>,
): Promise<ProcessScenario> {
  const { data } = await client.put<ProcessScenario>(
    `${PROCESS_BASELINES(projectId)}/scenarios/${scenarioId}/links`,
    { links },
  )
  return data
}

/** 文档反推（**同步**执行，响应直接带候选）。**不写表**。 */
export async function runProcessDerive(
  projectId: number,
  payload: { document_id: number; document_version_id: number; template_id: number },
): Promise<ProcessDeriveResult> {
  const { data } = await client.post<ProcessDeriveResult>(
    `${PROCESS_BASELINES(projectId)}/derive`,
    payload,
  )
  return data
}

export async function listProcessRevisions(
  projectId: number,
  params?: {
    status?: ProcessRevisionStatus | 'all'
    page?: number
    page_size?: number
  },
): Promise<Page<ProcessRevision>> {
  const { data } = await client.get<Page<ProcessRevision>>(
    `${PROCESS_BASELINES(projectId)}/revisions`,
    { params },
  )
  return data
}

export async function fetchProcessRevision(
  projectId: number,
  revisionId: number,
): Promise<ProcessRevisionDetail> {
  const { data } = await client.get<ProcessRevisionDetail>(
    `${PROCESS_BASELINES(projectId)}/revisions/${revisionId}`,
  )
  return data
}

/** 提交审核（**提交即冻结** `draft_snapshot`）。 */
export async function submitProcessReview(
  projectId: number,
  comment?: string | null,
): Promise<ProcessRevision> {
  const { data } = await client.post<ProcessRevision>(
    `${PROCESS_BASELINES(projectId)}/reviews/submit`,
    { comment },
  )
  return data
}

/** 审核通过：`structure_json` 原样转正 + 分配版本号。 */
export async function approveProcessReview(
  projectId: number,
  revisionId: number,
  comment?: string | null,
): Promise<ProcessRevision> {
  const { data } = await client.post<ProcessRevision>(
    `${PROCESS_BASELINES(projectId)}/reviews/${revisionId}/approve`,
    { comment },
  )
  return data
}

/** 审核驳回。**意见必填**，不占版本号。 */
export async function rejectProcessReview(
  projectId: number,
  revisionId: number,
  comment: string,
): Promise<ProcessRevision> {
  const { data } = await client.post<ProcessRevision>(
    `${PROCESS_BASELINES(projectId)}/reviews/${revisionId}/reject`,
    { comment },
  )
  return data
}

/** 可关联的功能基线目标（功能 / 功能点）——只列**在用**的。 */
export interface ProcessLinkableTarget {
  target_type: ProcessTargetType
  target_id: number
  target_name: string
  /** 展示用前缀：模块 / 上级功能。 */
  label: string
}

/**
 * 场景关联编辑器的可选目标清单。
 *
 * 复用 04 的只读查询（`listBaselineFunctions` / `listBaselineFeaturePoints`），
 * **只取在用的**——归档的目标关联时会被服务端拒（400）。
 */
export async function listProcessLinkableTargets(
  projectId: number,
): Promise<ProcessLinkableTarget[]> {
  const fnPage = await listBaselineFunctions(projectId, {
    status: 'active',
    page_size: 200,
  })
  const functions = fnPage.items
  const pointLists = await Promise.all(
    functions.map((fn) => listBaselineFeaturePoints(projectId, fn.id)),
  )
  const rows: ProcessLinkableTarget[] = []
  functions.forEach((fn, index) => {
    rows.push({
      target_type: 'function',
      target_id: fn.id,
      target_name: fn.name,
      label: `${fn.module_name} / ${fn.name}`,
    })
    pointLists[index]
      .filter((point) => point.status === 'active')
      .forEach((point) => {
        rows.push({
          target_type: 'feature_point',
          target_id: point.id,
          target_name: point.name,
          label: `${fn.module_name} / ${fn.name} / ${point.name}`,
        })
      })
  })
  return rows
}
