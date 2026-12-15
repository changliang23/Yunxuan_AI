import request from './request'

export interface ToolInfo {
  name: string
  description: string
  permission: string
  category: string
  input_schema: Record<string, any>
  output_schema: Record<string, any>
}

export interface ToolExecuteRequest {
  tool_name: string
  parameters: Record<string, any>
  user_id?: string
  session_id?: string
}

export interface ToolExecuteResponse {
  tool_name: string
  success: boolean
  result: any
  execution_time_ms: number
  error: string | null
}

export async function listTools(category?: string, permission?: string) {
  return request.get<{ tools: ToolInfo[]; total: number }>('/tools', {
    params: { category, permission },
  })
}

export async function getTool(name: string) {
  return request.get<ToolInfo>(`/tools/${name}`)
}

export async function executeTool(data: ToolExecuteRequest) {
  return request.post<ToolExecuteResponse>('/tools/execute', data)
}

export async function getToolCategories() {
  return request.get('/tools/categories')
}

export async function testTool(name: string) {
  return request.post(`/tools/${name}/test`)
}
