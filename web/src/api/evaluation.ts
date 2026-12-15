import request from './request'

export interface EvaluationRequest {
  level: string
  target: string
  workflow_id?: string
  metrics?: string[]
}

export interface EvaluationResponse {
  eval_id: string
  level: string
  status: string
  metrics: Record<string, number>
  overall_score: number
  summary: string
}

export async function runEvaluation(data: EvaluationRequest) {
  return request.post<EvaluationResponse>('/evaluation/run', data, { timeout: 120000 })
}

export async function getHierarchicalEvaluation(target = 'default', workflowId = '') {
  return request.get('/evaluation/hierarchical', { params: { target, workflow_id: workflowId } })
}

export interface EvaluationWorkflow {
  workflow_id: string
  title: string
  status: string
  overall_score: number | null
  created_at: string
}

export async function listEvaluationWorkflows() {
  return request.get<{ workflows: EvaluationWorkflow[] }>('/evaluation/workflows')
}

export async function listMetrics(level?: string) {
  return request.get('/evaluation/metrics', { params: { level } })
}

export async function getEvaluationHistory(page = 1, pageSize = 20) {
  return request.get('/evaluation/history', {
    params: { page, page_size: pageSize },
  })
}

export interface GoldenCase {
  id: string
  input: string
  expected_output: string
  category: string
  source?: string
  created_at?: string
}

export interface GoldenDatasetResponse {
  path: string
  delta_tolerance: number
  description: string
  total: number
  categories: Record<string, number>
  items: GoldenCase[]
}

export async function getGoldenDataset(page = 1, pageSize = 20, category?: string) {
  return request.get<GoldenDatasetResponse>('/evaluation/golden-dataset', {
    params: { page, page_size: pageSize, category },
  })
}

export async function addGoldenCase(data: { input: string; expected_output: string; category: string }) {
  return request.post<{ success: boolean; case: GoldenCase; total: number }>('/evaluation/golden-dataset', data)
}

export async function updateGoldenCase(caseId: string, data: Partial<{ input: string; expected_output: string; category: string }>) {
  return request.put<{ success: boolean; case: GoldenCase }>(`/evaluation/golden-dataset/${caseId}`, data)
}

export async function deleteGoldenCase(caseId: string) {
  return request.delete<{ success: boolean; total: number }>(`/evaluation/golden-dataset/${caseId}`)
}

export async function importGoldenBatch(cases: Array<Record<string, any>>, source = 'import') {
  return request.post<{ success: boolean; added: number; total: number }>('/evaluation/golden-dataset/import/batch', { cases, source })
}

export async function importGoldenFromFile(file: File) {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('filename', file.name)
  return request.post<{ success: boolean; added: number; total: number; filename: string }>(
    '/evaluation/golden-dataset/import/file',
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } },
  )
}

export async function importGoldenFromContext(limit = 20, category = '知识库') {
  return request.post<{ success: boolean; added: number; total: number }>('/evaluation/golden-dataset/import/context', null, {
    params: { limit, category },
  })
}

export async function getLLMJudgeConfig() {
  return request.get('/evaluation/llm-judge')
}

export interface LLMJudgeRunRequest {
  target_description: string
  criterion?: string
  context?: string
}

export interface LLMJudgeResult {
  name: string
  score: number
  passed: boolean
  reasoning: string
  from_llm: boolean
}

export interface LLMJudgeRecord {
  judge_id: string
  target_description: string
  criterion: string
  results: LLMJudgeResult[]
  avg_score: number
  passed: boolean
  created_at: string
}

export async function runLLMJudge(data: LLMJudgeRunRequest) {
  return request.post<LLMJudgeRecord>('/evaluation/llm-judge/run', data)
}

export async function getLLMJudgeHistory(page = 1, pageSize = 20) {
  return request.get<{ records: LLMJudgeRecord[]; total: number }>('/evaluation/llm-judge/history', {
    params: { page, page_size: pageSize },
  })
}
