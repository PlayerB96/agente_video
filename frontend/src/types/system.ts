export type ComponentStatusKind = 'ok' | 'degraded' | 'missing' | 'unconfigured'

export interface ComponentCheck {
  status: ComponentStatusKind
  detail: string
}

export interface HealthResponse {
  status: 'ok' | 'degraded'
  app_name: string
  version: string
  environment: string
  components: Record<string, ComponentCheck>
}
