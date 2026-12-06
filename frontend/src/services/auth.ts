import { apiGet, apiPost } from '@/services/api'
import type { AuthUser, LoginInfo, LoginResponse } from '@/types/auth'

export function getLoginInfo(): Promise<LoginInfo> {
  return apiGet<LoginInfo>('/api/auth/info')
}

export function login(username: string, password: string): Promise<LoginResponse> {
  return apiPost<LoginResponse>('/api/auth/login', { username, password })
}

export function fetchMe(): Promise<AuthUser> {
  return apiGet<AuthUser>('/api/auth/me')
}
