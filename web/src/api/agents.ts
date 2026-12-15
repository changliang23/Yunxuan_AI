import request from './request'

export interface AgentInfo {
  name: string
  role: string
  description: string
  responsibilities: string[]
  tools: string[]
}

export interface ChatRequest {
  agent: string
  message: string
  session_id?: string
  context?: Record<string, any>
}

export interface ChatResponse {
  agent: string
  session_id: string
  response: string
  tool_calls: any[]
  tokens_used: number
}

export async function listAgents() {
  return request.get<{ agents: AgentInfo[]; total: number }>('/agents')
}

export async function getAgent(name: string) {
  return request.get<AgentInfo>(`/agents/${name}`)
}

export async function chatWithAgent(data: ChatRequest) {
  return request.post<ChatResponse>('/agents/chat', data)
}

export async function getResponsibilityMatrix() {
  return request.get('/agents/responsibility/matrix')
}
