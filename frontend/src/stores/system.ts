import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { fetchSystemHealth } from '@/services/health'
import type { HealthResponse } from '@/types/system'

export const useSystemStore = defineStore('system', () => {
  const health = ref<HealthResponse | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  const isHealthy = computed(() => health.value?.status === 'ok')

  async function refreshHealth(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      health.value = await fetchSystemHealth()
    } catch (err) {
      error.value = err instanceof Error ? err.message : 'No se pudo conectar con la API'
    } finally {
      loading.value = false
    }
  }

  return {
    health,
    loading,
    error,
    isHealthy,
    refreshHealth,
  }
})
