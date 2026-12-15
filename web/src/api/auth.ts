import request from './request'

export interface UserInfo {
  username: string
  role: string
  email: string
  display_name: string
}

export interface LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
}

export async function login(username: string, password: string) {
  const formData = new FormData()
  formData.append('username', username)
  formData.append('password', password)
  return request.post<LoginResponse>('/auth/token', formData)
}

export async function getCurrentUser() {
  return request.get<UserInfo>('/auth/me')
}

export async function logout() {
  return request.post('/auth/logout')
}
