import request from './request'

export interface WorkflowStartRequest {
  requirement: string
  workspace_dir?: string
  skip_development?: boolean
  auto_approve?: boolean
  hitl_checkpoints?: string[]
}

export interface WorkflowStartResponse {
  task_id: string
  status: string
  requirement_preview: string
}

export interface WorkflowStatus {
  task_id: string
  status: string
  current_stage: string | null
  stages_completed: string[]
  total_time_ms: number | null
  success: boolean | null
  error: string | null
  overall_score: number | null
  hitl_pending: string | null
}

export interface WorkflowListResponse {
  workflows: WorkflowStatus[]
  total: number
}

export async function startWorkflow(data: WorkflowStartRequest) {
  return request.post<WorkflowStartResponse>('/workflow/start', data)
}

export async function getWorkflowStatus(taskId: string) {
  return request.get<WorkflowStatus>(`/workflow/${taskId}/status`)
}

export async function getWorkflowResult(taskId: string) {
  return request.get(`/workflow/${taskId}/result`)
}

export async function approveWorkflow(taskId: string, approved: boolean, comment = '') {
  return request.post(`/workflow/${taskId}/approve`, { approved, comment })
}

export async function cancelWorkflow(taskId: string) {
  return request.post(`/workflow/${taskId}/cancel`)
}

export async function listWorkflows(page = 1, pageSize = 20) {
  return request.get<WorkflowListResponse>('/workflow', {
    params: { page, page_size: pageSize },
  })
}

export async function getWorkflowWorkspace(taskId: string) {
  return request.get<{ task_id: string; dir: string; files: { name: string; size: number; path: string }[] }>(
    `/workflow/${taskId}/workspace`,
  )
}

export async function getWorkflowWorkspaceFile(taskId: string, filename: string) {
  return request.get<{ name: string; path: string; content: string }>(
    `/workflow/${taskId}/workspace/${encodeURIComponent(filename)}`,
  )
}
