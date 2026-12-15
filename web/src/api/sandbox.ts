import request from './request'

export interface SandboxStatus {
  status: 'running' | 'stopped' | 'error'
  backend: 'docker' | 'local' | 'none'
  containers_running: number
  total_containers: number
  version?: string
}

export interface SandboxConfig {
  enabled: boolean
  backend: 'docker' | 'local'
  cpu_limit: number
  memory_limit_mb: number
  timeout_seconds: number
  network_enabled: boolean
  workdir: string
}

export interface SandboxTestResult {
  success: boolean
  duration_ms: number
  output?: string
  error?: string
}

export async function getSandboxStatus() {
  return request.get<SandboxStatus>('/sandbox/status')
}

export async function getSandboxConfig() {
  return request.get<SandboxConfig>('/sandbox/config')
}

export async function updateSandboxConfig(config: Partial<SandboxConfig>) {
  return request.put<SandboxConfig>('/sandbox/config', config)
}

export async function testSandbox() {
  return request.post<SandboxTestResult>('/sandbox/test')
}
