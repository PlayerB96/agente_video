<script setup lang="ts">
import { computed } from 'vue'

import type { ComponentStatusKind } from '@/types/system'

const props = defineProps<{
  status: ComponentStatusKind
}>()

const badgeConfig = computed(() => {
  switch (props.status) {
    case 'ok':
      return {
        label: 'Activo',
        classes: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
      }
    case 'unconfigured':
      return {
        label: 'Sin configurar',
        classes: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
      }
    case 'missing':
      return {
        label: 'Faltante',
        classes: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
      }
    case 'degraded':
      return {
        label: 'Degradado',
        classes: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
      }
  }
})
</script>

<template>
  <span
    class="inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium"
    :class="badgeConfig.classes"
  >
    {{ badgeConfig.label }}
  </span>
</template>
