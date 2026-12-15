import request from './request'

export interface SecurityPolicy {
  id: string
  name: string
  permission: string
  effect: 'allow' | 'deny'
  priority: number
  enabled: boolean
  description?: string
  resources?: string[]
  created_at?: string
}

export interface SecurityEvent {
  id: string
  event_type: string
  severity: 'critical' | 'high' | 'medium' | 'low'
  source: string
  description: string
  created_at: string
  details?: Record<string, any>
}

export interface SecuritySummary {
  total_events: number
  critical_count: number
  high_count: number
  medium_count?: number
  low_count?: number
  by_severity?: Record<string, number>
  by_type?: Record<string, number>
  by_source?: Record<string, number>
  policies_count?: number
  injection_blocked?: number
  owasp_coverage?: number
}

export interface GuardrailConfig {
  prompt_injection_detection: boolean
  data_leakage_protection: boolean
  harmful_content_filter: boolean
  pii_masking: boolean
  output_length_limit: number
  blocked_topics?: string[]
}

export interface OwaspItem {
  id: string
  name: string
  status: 'covered' | 'partial' | 'planned'
  description?: string
}

export interface PromptInjectionResult {
  safe: boolean
  blocked: boolean
  risk_level: 'low' | 'medium' | 'high'
  detected_patterns: string[]
}

// 策略 CRUD —— 后端返回 {policies,total}
export async function getSecurityPolicies(): Promise<{ policies: SecurityPolicy[]; total: number }> {
  return request.get('/security/policies')
}

export async function createSecurityPolicy(data: Partial<SecurityPolicy> & { resources?: string[] }) {
  // 后端 PolicyRuleCreate 要求 resources: list[str]，缺省给 ["*"]
  return request.post('/security/policies', {
    resources: ['*'],
    priority: 100,
    effect: 'deny',
    ...data,
  })
}

export async function getSecurityPolicy(policyId: string) {
  return request.get<SecurityPolicy>(`/security/policies/${policyId}`)
}

export async function updateSecurityPolicy(policyId: string, data: Partial<SecurityPolicy>) {
  return request.put<SecurityPolicy>(`/security/policies/${policyId}`, data)
}

export async function deleteSecurityPolicy(policyId: string) {
  return request.delete(`/security/policies/${policyId}`)
}

// 后端 toggle 把 enabled 当 query 参数，不是 body
export async function toggleSecurityPolicy(policyId: string, enabled = true) {
  return request.post(`/security/policies/${policyId}/toggle`, null, {
    params: { enabled },
  })
}

// 安全事件 —— 后端返回 {events,total,page,limit}
export async function getSecurityEvents(params?: {
  page?: number
  limit?: number
  severity?: string
  event_type?: string
}): Promise<{ events: SecurityEvent[]; total: number }> {
  return request.get('/security/events', { params })
}

export async function getSecurityEventSummary() {
  return request.get<SecuritySummary>('/security/events/summary')
}

export async function getSecurityEvent(eventId: string) {
  return request.get<SecurityEvent>(`/security/events/${eventId}`)
}

// 防护配置
export async function getGuardrails() {
  return request.get<GuardrailConfig>('/security/guardrails')
}

export async function updateGuardrails(data: Partial<GuardrailConfig>) {
  return request.put<{ message: string; config: GuardrailConfig }>('/security/guardrails', data)
}

// OWASP Top 10 —— 后端返回 {owasp_top10,coverage}
export async function getOwaspTop10(): Promise<{ owasp_top10: OwaspItem[]; coverage: Record<string, number> }> {
  return request.get('/security/owasp-top10')
}

// 注入测试 —— 后端把 payload 当裸 query 参数 (str)，返回 {safe,blocked,risk_level,detected_patterns}
export async function testPromptInjection(payload: string): Promise<PromptInjectionResult> {
  return request.post('/security/test/prompt-injection', null, {
    params: { payload },
  })
}
