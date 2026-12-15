import request from './request'

export interface DemoResource {
  id: number
  workflow_id: string
  tenant_id: number
  resource_type: 'jira_issue' | 'confluence_page' | 'workspace_dir'
  external_id: string
  url: string
  summary: string
  deleted: boolean
  delete_error: string
  created_at: string
}

export interface CleanupReport {
  tenant_id: number
  jira: { deleted: number; failed: number; errors: string[] }
  confluence: { deleted: number; failed: number; errors: string[] }
  workspace: { deleted: number; failed: number; errors: string[] }
  dry_run: boolean
  planned?: string[]
}

export const listDemoResources = (params?: {
  tenant_id?: number
  workflow_id?: string
  include_deleted?: boolean
}) => request.get<{ total: number; items: DemoResource[] }>('/admin/demo/resources', { params })

export const cleanupDemo = (data: { tenant_id?: number; dry_run?: boolean }) =>
  request.post<CleanupReport>('/admin/demo/cleanup', data)
