import request from './request'

export interface SystemInfo {
  name: string
  version: string
  architecture: {
    layers: string[]
    agents: string[]
  }
  llm: {
    provider: string
    model: string
    temperature: number
  }
  workflow: Record<string, boolean>
  observability: Record<string, any>
  integrations: Record<string, boolean>
}

export interface SystemConfig {
  llm: {
    provider: string
    model: string
    base_url: string
    temperature: number
    max_tokens: number
  }
  database: {
    url: string
    type: string
  }
  vector_db: {
    provider: string
    collection: string
  }
  security: {
    enabled: boolean
    default_role: string
  }
  workflow: {
    hitl_checkpoints: string[]
    max_iterations: number
    auto_approve: boolean
  }
}

export interface HealthResponse {
  status: string
  service: string
}

export async function getSystemInfo() {
  return request.get<SystemInfo>('/system/info')
}

export async function healthCheck() {
  return request.get<HealthResponse>('/system/health')
}

export async function getSystemConfig() {
  return request.get<SystemConfig>('/system/config')
}

// 兼容旧名
export const getConfig = getSystemConfig
