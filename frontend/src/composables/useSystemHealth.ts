import { onMounted } from 'vue'
import { storeToRefs } from 'pinia'

import { useSystemStore } from '@/stores/system'

export function useSystemHealth() {
  const store = useSystemStore()
  const { health, loading, error, isHealthy } = storeToRefs(store)

  onMounted(() => {
    if (!store.health && !store.loading) {
      void store.refreshHealth()
    }
  })

  return {
    health,
    loading,
    error,
    isHealthy,
    refreshHealth: store.refreshHealth,
  }
}
