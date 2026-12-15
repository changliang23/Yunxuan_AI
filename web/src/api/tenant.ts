import request from './request'

export interface TenantInfo {
  id: number
  name: string
  slug: string
  plan: string
  monthly_token_quota: number
  monthly_workflow_quota: number
  created_at: string
}

export interface TenantUser {
  id: number
  username: string
  display_name: string
  email: string
  role: string
  tenant_id: number
}

export interface TenantConfigItem {
  key: string
  is_secret: boolean
  value: string
}

export const listTenants = () =>
  request.get<TenantInfo[]>('/tenants')

export const createTenant = (data: {
  name: string
  slug: string
  plan?: string
  monthly_token_quota?: number
  monthly_workflow_quota?: number
}) => request.post<{ id: number; slug: string; name: string }>('/tenants', data)

export const listTenantUsers = (tenantId: number) =>
  request.get<TenantUser[]>(`/tenants/${tenantId}/users`)

export const createTenantUser = (tenantId: number, data: {
  username: string
  password: string
  display_name?: string
  email?: string
  role?: string
  tenant_id?: number
}) => request.post<{ id: number; username: string; role: number }>(`/tenants/${tenantId}/users`, data)

export const listTenantConfigs = (tenantId: number) =>
  request.get<TenantConfigItem[]>(`/tenants/${tenantId}/config`)

export const setTenantConfig = (tenantId: number, data: {
  key: string
  value: string
  is_secret?: boolean
}) => request.put<{ ok: boolean }>(`/tenants/${tenantId}/config`, data)
