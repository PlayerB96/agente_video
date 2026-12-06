import { ApiError, apiDelete, apiGet, apiPost, apiPostForm, apiPut } from '@/services/api'
import type {
  BrandSettings,
  BrandSettingsUpdatePayload,
  KeywordRule,
  KeywordRulePayload,
  SettingsBundle,
} from '@/types/settings'

export function getSettingsBundle(): Promise<SettingsBundle> {
  return apiGet<SettingsBundle>('/api/settings')
}

export function updateBrandSettings(payload: BrandSettingsUpdatePayload): Promise<BrandSettings> {
  return apiPut<BrandSettings>('/api/settings', payload)
}

export function uploadChannelLogo(file: File): Promise<BrandSettings> {
  const formData = new FormData()
  formData.append('file', file)
  return apiPostForm<BrandSettings>('/api/settings/logo', formData)
}

export async function deleteChannelLogo(): Promise<BrandSettings> {
  // DELETE con cuerpo JSON de respuesta (apiDelete no parsea body).
  const token = localStorage.getItem('agente_video_token')
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (token) headers.Authorization = `Bearer ${token}`
  const response = await fetch('/api/settings/logo', { method: 'DELETE', headers })
  if (!response.ok) {
    throw new ApiError(response.status, `Error HTTP ${response.status}`)
  }
  return (await response.json()) as BrandSettings
}

export function createKeywordRule(payload: KeywordRulePayload): Promise<KeywordRule> {
  return apiPost<KeywordRule>('/api/settings/rules', payload)
}

export function updateKeywordRule(ruleId: number, payload: KeywordRulePayload): Promise<KeywordRule> {
  return apiPut<KeywordRule>(`/api/settings/rules/${ruleId}`, payload)
}

export function deleteKeywordRule(ruleId: number): Promise<void> {
  return apiDelete(`/api/settings/rules/${ruleId}`)
}

export function uploadRuleAsset(ruleId: number, file: File): Promise<KeywordRule> {
  const formData = new FormData()
  formData.append('file', file)
  return apiPostForm<KeywordRule>(`/api/settings/rules/${ruleId}/asset`, formData)
}
