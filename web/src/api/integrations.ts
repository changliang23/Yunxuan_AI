import request from './request'

export interface IntegrationOverview {
  jira: { connected: boolean; config?: Record<string, any> }
  confluence: { connected: boolean; config?: Record<string, any> }
  zentao: { connected: boolean; config?: Record<string, any> }
  git: { connected: boolean; config?: Record<string, any> }
  ci_cd: { connected: boolean; config?: Record<string, any> }
}

export interface JiraConfig {
  provider: string
  base_url: string
  username: string
  api_token: string
  timeout: number
  default_project: string
  default_issue_type: string
  default_priority: string
  story_issue_type: string
  bug_issue_type: string
  task_issue_type: string
  subtask_issue_type: string
  epic_issue_type: string
  todo_status: string
  in_progress_status: string
  done_status: string
  blocked_status: string
  bug_default_priority: string
}

export interface ConfluenceConfig {
  provider: string
  base_url: string
  username: string
  api_token: string
  timeout: number
  context_path: string
  default_space: string
  default_parent_page_id: string
  enabled: boolean
  report_title_prefix: string
}

export interface ZentaoConfig {
  base_url: string
  username: string
  password: string
  timeout: number
  default_product: string
  default_project: string
  default_execution: string
  default_story_pri: number
  default_task_pri: number
  bug_default_severity: number
  bug_default_pri: number
  doc_default_type: string
  enabled: boolean
}

export interface GitConfig {
  remote_url: string
  token: string
  branch_prefix: string
}

export interface CiCdConfig {
  platform: string
  workflow_name: string
  trigger_token: string
}

export interface TestManagementConfig {
  enabled: boolean
  provider: string
  default_product: string
  default_version: string
  default_build: string
  default_category: string
}

export interface IntegrationTestResult {
  name: string
  connected: boolean
  message?: string
}

// 总览 —— 后端返回 {integrations:[{name,enabled,connected,config}],total}，这里归一化为按 name 索引
export async function getIntegrationsOverview(): Promise<IntegrationOverview> {
  const res: any = await request.get('/integrations')
  const list = res?.integrations || []
  const out: any = {}
  for (const item of list) {
    out[item.name] = { connected: item.connected, enabled: item.enabled, config: item.config }
  }
  return out as IntegrationOverview
}

// 测试连接
export async function testIntegration(name: string) {
  return request.post<IntegrationTestResult>(`/integrations/test?name=${encodeURIComponent(name)}`)
}

// Jira
export async function getJiraConfig() {
  return request.get<JiraConfig>('/integrations/jira/config')
}

export async function updateJiraConfig(data: Partial<JiraConfig>) {
  return request.put<{ success: boolean; message: string }>('/integrations/jira/config', data)
}

// Confluence
export async function getConfluenceConfig() {
  return request.get<ConfluenceConfig>('/integrations/confluence/config')
}

export async function updateConfluenceConfig(data: Partial<ConfluenceConfig>) {
  return request.put<{ success: boolean; message: string }>('/integrations/confluence/config', data)
}

// 禅道
export async function getZentaoConfig() {
  return request.get<ZentaoConfig>('/integrations/zentao/config')
}

export async function updateZentaoConfig(data: Partial<ZentaoConfig>) {
  return request.put<{ success: boolean; message: string }>('/integrations/zentao/config', data)
}

// Git
export async function getGitConfig() {
  return request.get<GitConfig>('/integrations/git/config')
}

export async function updateGitConfig(data: Partial<GitConfig>) {
  return request.put<{ success: boolean; message: string }>('/integrations/git/config', data)
}

// CI/CD
export async function getCiCdConfig() {
  return request.get<CiCdConfig>('/integrations/ci-cd/config')
}

export async function updateCiCdConfig(data: Partial<CiCdConfig>) {
  return request.put<{ success: boolean; message: string }>('/integrations/ci-cd/config', data)
}

// 测试管理
export async function getTestManagementConfig() {
  return request.get<TestManagementConfig>('/integrations/test-management/config')
}

export async function updateTestManagementConfig(data: Partial<TestManagementConfig>) {
  return request.put<{ success: boolean; message: string }>('/integrations/test-management/config', data)
}

// Jira
export interface JiraProject {
  key: string
  name: string
  id: string
}

export interface JiraIssue {
  key: string
  summary: string
  status: string
  assignee?: string
  created?: string
}

export async function getJiraProjects() {
  return request.get<{ projects: JiraProject[]; total: number }>('/integrations/jira/projects')
}

export async function getJiraIssue(issueKey: string) {
  return request.get<JiraIssue>(`/integrations/jira/issues/${issueKey}`)
}

export async function createJiraIssue(data: {
  project_key: string
  summary: string
  description?: string
  issue_type?: string
}) {
  return request.post('/integrations/jira/issues', data)
}

// Confluence
export interface ConfluenceSpace {
  key: string
  name: string
  id: string
}

export async function getConfluenceSpaces() {
  return request.get<{ spaces: ConfluenceSpace[]; total: number }>('/integrations/confluence/spaces')
}

export async function createConfluencePage(data: {
  space_key: string
  title: string
  content: string
  parent_id?: string
}) {
  return request.post('/integrations/confluence/pages', data)
}

// 禅道
export async function getZentaoProducts() {
  return request.get('/integrations/zentao/products')
}
