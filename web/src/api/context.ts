import request from './request'

export interface ContextDoc {
  id: string
  title: string
  content?: string
  source: string
  chunks?: number
  chunk_count?: number
  status: 'completed' | 'processing' | 'pending' | 'failed'
  created_at: string
  updated_at?: string
  url?: string
  metadata?: Record<string, any>
}

export interface ContextStats {
  total_documents: number
  total_chunks: number
  by_source: Record<string, number>
  by_status: Record<string, number>
  qdrant_connected?: boolean
  qdrant_vectors_count?: number
  qdrant_dimension?: number
  qdrant_by_source?: Record<string, number>
  qdrant_dashboard_url?: string
  qdrant_error?: string
  total_docs?: number
  vector_dimension?: number
  total_size_bytes?: number
  collections?: string[]
  sources?: Record<string, number>
}

export interface SearchResult {
  id: string
  title: string
  content: string
  score: number
  source: string
  chunk_index: number
  metadata?: Record<string, any>
}

export interface RagConfig {
  chunk_size: number
  chunk_overlap: number
  min_chunk_size: number
  default_top_k: number
  default_score_threshold: number
  embedding_model: string
  embedding_provider: string
  embedding_dimension: number
  embedding_is_mock: boolean
  vector_store_provider: string
  vector_db: string
  qdrant_mode: string
  qdrant_url: string
  qdrant_path: string
  qdrant_collection: string
  qdrant_distance: string
  qdrant_api_key?: string
  // 兼容字段
  top_k?: number
  score_threshold?: number
  dimension?: number
}

export interface CollectionInfo {
  name: string
  doc_count: number
  chunk_count: number
  created_at: string
}

// 文档 CRUD
export async function getDocuments(params?: { page?: number; page_size?: number; source?: string }) {
  return request.get<{ items: ContextDoc[]; total: number }>('/context', { params })
}

export async function createDocument(data: { title: string; content: string; source?: string; collection?: string }) {
  return request.post<ContextDoc>('/context', data)
}

export async function getDocument(docId: string) {
  return request.get<ContextDoc>(`/context/${docId}`)
}

export async function deleteDocument(docId: string) {
  return request.delete(`/context/${docId}`)
}

// 上传文件
export async function uploadDocument(file: File, collection?: string) {
  const formData = new FormData()
  formData.append('file', file)
  if (collection) formData.append('collection', collection)
  return request.post<ContextDoc>('/context/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

// 搜索 —— 后端返回 {query,results,total,search_time_ms}
export async function searchContext(
  query: string,
  params?: { top_k?: number; collection?: string; threshold?: number },
): Promise<{ results: SearchResult[]; total: number; query: string; search_time_ms?: number; error?: string }> {
  return request.post('/context/search', { query, ...params })
}

// 集合
export async function getCollections() {
  return request.get<CollectionInfo[]>('/context/collections')
}

// 统计
export async function getContextStats() {
  return request.get<ContextStats>('/context/stats')
}

// 配置
export async function getContextConfig() {
  return request.get<RagConfig>('/context/config')
}

// 重建索引 —— 后端 collection 是 query 参数
export async function reindexContext(collection?: string) {
  return request.post('/context/reindex', null, { params: { collection } })
}

// Qdrant 相关
export interface QdrantHealth {
  connected: boolean
  mode: string
  version?: string
  error?: string
}

export interface QdrantCollectionInfo {
  name: string
  vectors_count: number
  dimension: number
  distance: string
  status: string
  mode: string
  path?: string
  url?: string
  dashboard_url?: string
}

export interface QdrantSourceGroup {
  source: string
  count: number
}

export async function getQdrantHealth() {
  return request.get<QdrantHealth>('/context/qdrant/health')
}

export async function getQdrantCollection() {
  return request.get<QdrantCollectionInfo>('/context/qdrant/collection')
}

export async function getQdrantSources() {
  return request.get<{ groups: QdrantSourceGroup[]; total: number }>('/context/qdrant/sources')
}

export async function getQdrantDocuments(limit = 50) {
  return request.get<{ documents: any[]; total: number }>('/context/qdrant/documents', { params: { limit } })
}

// Qdrant 配置更新
export interface QdrantConfigData {
  mode: string
  url: string
  api_key: string
  collection: string
  path: string
  distance: string
}

export async function updateQdrantConfig(data: Partial<QdrantConfigData>) {
  return request.put('/context/config/qdrant', data)
}

// 测试 Qdrant 连接
export async function testQdrantConnection(data: {
  mode: string
  url: string
  api_key: string
  collection: string
  path?: string
}) {
  return request.post<{
    connected: boolean
    collections?: string[]
    collection_exists?: boolean
    error?: string
  }>('/context/qdrant/test-connection', data)
}

// Qdrant 数据迁移
export async function migrateQdrantData(data: {
  source_mode: string
  target_url: string
  target_api_key: string
  target_collection: string
  overwrite: boolean
}) {
  return request.post<{
    success: boolean
    migrated?: number
    total?: number
    elapsed_seconds?: number
    message?: string
    error?: string
  }>('/context/qdrant/migrate', data)
}

// ============================================================
//  LLM 配置
// ============================================================

export interface LLMConfigData {
  provider: string
  base_url: string
  api_key: string
  model: string
  temperature: number
  max_tokens: number
}

export async function getLLMConfig() {
  return request.get<LLMConfigData>('/context/config/llm')
}

export async function updateLLMConfig(data: Partial<LLMConfigData>) {
  return request.put<{ message: string; model?: string }>('/context/config/llm', data)
}
