import request from './request'

export interface TestProduct {
  id: number
  name: string
  description: string
}

export interface TestCategory {
  id: number
  name: string
  description: string
}

export interface TestCase {
  id: number
  summary: string
  priority: string
  status: string
  category: string
  product: string
  author: string
}

export interface TestPlan {
  id: number
  name: string
  product_id: number
  product_version: string
  type: string
}

export interface TestRun {
  id: number
  summary: string
  plan_id: number
  build: string
  status: string
}

export interface TestMgmtStatus {
  enabled: boolean
  provider: string
  connected: boolean
  product_count: number
  message: string
}

export async function getTestMgmtStatus() {
  return request.get<TestMgmtStatus>('/test-management/status')
}

export async function getTestProducts() {
  return request.get<{ products: TestProduct[]; total: number }>('/test-management/products')
}

export async function getTestCategories(productId: number) {
  return request.get<{ categories: TestCategory[]; total: number }>(
    `/test-management/categories?product_id=${productId}`
  )
}

export async function searchTestCases(params: {
  product_id?: number
  category_id?: number
  keyword?: string
  page?: number
  page_size?: number
}) {
  return request.get<{ items: TestCase[]; total: number; page: number; page_size: number }>(
    '/test-management/cases',
    { params }
  )
}

export async function getTestPlans(productId?: number) {
  const url = productId
    ? `/test-management/plans?product_id=${productId}`
    : '/test-management/plans'
  return request.get<{ items: TestPlan[]; total: number }>(url)
}

export async function getTestRuns(planId?: number) {
  const url = planId
    ? `/test-management/runs?plan_id=${planId}`
    : '/test-management/runs'
  return request.get<{ items: TestRun[]; total: number }>(url)
}
