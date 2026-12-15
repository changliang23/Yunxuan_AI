import request from './request'

export interface MetricsResponse {
  total_requests: number
  total_tokens: number
  avg_latency_ms: number
  error_rate: number
  workflow_success_rate: number
  tool_execution_count: number
}

export async function getMetrics() {
  return request.get<MetricsResponse>('/observability/metrics')
}

export interface LatencyBucket {
  hour: string
  avg_latency_ms: number
  count: number
}

export async function getLatencyTrend() {
  return request.get<{ buckets: LatencyBucket[] }>('/observability/latency-trend')
}

export interface TokenBucket {
  day: string
  total_tokens: number
  prompt_tokens: number
  completion_tokens: number
}

export async function getTokenTrend() {
  return request.get<{ buckets: TokenBucket[] }>('/observability/token-trend')
}

export async function searchTraces(params: Record<string, any>) {
  return request.get('/observability/traces', { params })
}

export async function getTraceDetail(traceId: string) {
  return request.get(`/observability/traces/${traceId}`)
}

export async function getLogs(params: Record<string, any>) {
  return request.get('/observability/logs', { params })
}

export async function getTrajectory(workflowId: string) {
  return request.get(`/observability/trajectory/${workflowId}`)
}

export async function getTracingBackends() {
  return request.get('/observability/backends')
}

export interface LangfuseSummary {
  configured: boolean
  reachable?: boolean
  days: number
  start_date?: string
  end_date?: string
  total_prompt_tokens: number
  total_completion_tokens: number
  total_tokens: number
  total_cost: number
  models: Array<{
    model: string
    prompt_tokens: number
    completion_tokens: number
    total_tokens: number
    cost: number
  }>
  dashboard_url?: string
  detail?: string
}

export async function getLangfuseSummary(days = 7) {
  return request.get<LangfuseSummary>('/observability/langfuse/summary', { params: { days } })
}

export async function getLangfuseHealth() {
  return request.get('/observability/langfuse/health')
}
