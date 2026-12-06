<script setup lang="ts">
import {
  Activity,
  Clapperboard,
  Film,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Share2,
  SlidersHorizontal,
  Workflow,
} from '@lucide/vue'
import { computed, ref } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'

import { useSystemHealth } from '@/composables/useSystemHealth'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const { health, loading, isHealthy, refreshHealth } = useSystemHealth()

const isSidebarCollapsed = ref(false)

const navItems = [
  { name: 'summary', to: '/', label: 'Resumen', icon: Activity },
  { name: 'flow', to: '/flujo', label: 'Flujo', icon: Workflow },
  { name: 'renders', to: '/renders', label: 'Renders', icon: Film },
  { name: 'social', to: '/redes', label: 'Redes', icon: Share2 },
  { name: 'settings', to: '/configuraciones', label: 'Configuraciones', icon: SlidersHorizontal },
]

const headerTitle = computed(() => (route.meta.title as string | undefined) ?? 'Resumen')
const headerSubtitle = computed(
  () => (route.meta.subtitle as string | undefined) ?? 'Video AI Agent',
)

function toggleSidebar(): void {
  isSidebarCollapsed.value = !isSidebarCollapsed.value
}

function logout(): void {
  auth.logout()
  void router.push({ name: 'login' })
}
</script>

<template>
  <div class="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col lg:flex-row">
    <aside
      class="w-full border-b lg:border-b-0 lg:border-r border-zinc-800 bg-zinc-900/50 p-3 flex flex-col gap-5 transition-all duration-200 shrink-0"
      :class="isSidebarCollapsed ? 'lg:w-16' : 'lg:w-64'"
    >
      <div
        class="flex items-center gap-2.5 px-1"
        :class="isSidebarCollapsed ? 'lg:justify-center lg:px-0' : ''"
      >
        <div class="h-9 w-9 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
          <Clapperboard class="h-5 w-5" />
        </div>
        <div v-if="!isSidebarCollapsed" class="min-w-0">
          <p class="text-sm font-semibold tracking-tight text-zinc-100 truncate">Video AI Agent</p>
          <p class="text-xs text-zinc-400 truncate">Automatización de video</p>
        </div>
      </div>

      <nav class="flex flex-row lg:flex-col gap-1 overflow-x-auto [color-scheme:dark] [scrollbar-color:#3f3f46_#09090b] [scrollbar-width:thin]">
        <RouterLink
          v-for="item in navItems"
          :key="item.name"
          :to="item.to"
          :title="isSidebarCollapsed ? item.label : undefined"
          class="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition whitespace-nowrap"
          :class="[
            isSidebarCollapsed ? 'lg:justify-center lg:px-2' : '',
            route.name === item.name
              ? 'bg-zinc-800 text-zinc-100 font-medium'
              : 'text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200',
          ]"
        >
          <component :is="item.icon" class="h-4 w-4 shrink-0" />
          <span :class="isSidebarCollapsed ? 'lg:hidden' : ''">{{ item.label }}</span>
        </RouterLink>
      </nav>
    </aside>

    <div class="flex-1 flex flex-col min-w-0">
      <header class="h-16 border-b border-zinc-800 bg-zinc-950/80 px-4 md:px-8 flex items-center justify-between gap-4">
        <div class="flex items-center gap-3">
          <button
            type="button"
            class="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-zinc-700 bg-zinc-900 text-zinc-200 hover:bg-zinc-800 hover:text-white transition shrink-0"
            :title="isSidebarCollapsed ? 'Expandir menú' : 'Colapsar menú'"
            :aria-label="isSidebarCollapsed ? 'Expandir menú' : 'Colapsar menú'"
            @click="toggleSidebar"
          >
            <PanelLeftOpen v-if="isSidebarCollapsed" class="h-4 w-4" />
            <PanelLeftClose v-else class="h-4 w-4" />
          </button>

          <div>
            <h1 class="text-base font-semibold text-zinc-100">{{ headerTitle }}</h1>
            <p class="text-xs text-zinc-400">{{ headerSubtitle }}</p>
          </div>
        </div>

        <div class="flex items-center gap-3">
          <span
            class="inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium"
            :class="
              isHealthy
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-zinc-700 bg-zinc-900 text-zinc-400'
            "
          >
            <span
              class="h-2 w-2 rounded-full"
              :class="isHealthy ? 'bg-emerald-400' : 'bg-zinc-500'"
            />
            <span>{{ health ? `API v${health.version}` : 'Verificando API...' }}</span>
          </span>

          <button
            type="button"
            class="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-50"
            :disabled="loading"
            @click="refreshHealth"
          >
            <RefreshCw class="h-3.5 w-3.5" :class="{ 'animate-spin': loading }" />
            <span>Actualizar</span>
          </button>

          <div class="hidden items-center gap-2 sm:flex">
            <span class="max-w-[9rem] truncate text-xs text-zinc-400" :title="auth.user?.username">
              {{ auth.user?.username }}
            </span>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:bg-zinc-800"
              title="Cerrar sesión"
              @click="logout"
            >
              <LogOut class="h-3.5 w-3.5" />
              Salir
            </button>
          </div>
        </div>
      </header>

      <main class="flex-1 p-4 md:p-6">
        <RouterView />
      </main>
    </div>
  </div>
</template>
