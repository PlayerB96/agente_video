import { apiGet } from '@/services/api'
import type { HealthResponse } from '@/types/system'

export function fetchSystemHealth(): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/api/health')
}
