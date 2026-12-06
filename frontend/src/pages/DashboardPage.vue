<script setup lang="ts">
import {
  BrainCircuit,
  Cpu,
  Database,
  Download,
  FileAudio,
  Film,
  Plug,
  Scissors,
  Wrench,
} from '@lucide/vue'
import { computed } from 'vue'

import StatusBadge from '@/components/StatusBadge.vue'
import { useSystemHealth } from '@/composables/useSystemHealth'

const { health, loading, error } = useSystemHealth()

const componentLabels: Record<string, { title: string; icon: typeof Database }> = {
  database: { title: 'SQLite (SQLAlchemy Async)', icon: Database },
  ffmpeg: { title: 'FFmpeg (Motor local)', icon: Film },
  whisper: { title: 'Whisper (whisper.cpp)', icon: FileAudio },
  makemyclip_mcp: { title: 'MakeMyClip (MCP)', icon: Scissors },
  openai: { title: 'OpenAI API', icon: BrainCircuit },
}

const healthCards = computed(() => {
  if (!health.value) {
    return []
  }
  return Object.entries(health.value.components).map(([key, check]) => ({
    key,
    title: componentLabels[key]?.title ?? key,
    icon: componentLabels[key]?.icon ?? Cpu,
    status: check.status,
    detail: check.detail,
  }))
})

const pipelineTools = computed(() => {
  const components = health.value?.components
  return [
    {
      name: 'MakeMyClip',
      role: 'Transcripción y timeline vía servidor MCP (stdio)',
      contract: 'app/agent/mcp/client.py',
      icon: Scissors,
      status: components?.makemyclip_mcp?.status ?? 'ok',
    },
    {
      name: 'FFmpeg',
      role: 'Corte y renderizado local en MP4',
      contract: 'app/agent/tools/ffmpeg.py',
      icon: Film,
      status: components?.ffmpeg?.status ?? 'ok',
    },
    {
      name: 'Whisper',
      role: 'Transcripción local con whisper.cpp',
      contract: 'app/agent/mcp/client.py',
      icon: FileAudio,
      status: components?.whisper?.status ?? 'ok',
    },
    {
      name: 'Ingesta MP4 / yt-dlp',
      role: 'Carga directa de .mp4 y descarga opcional',
      contract: 'app/agent/tools/ytdlp.py',
      icon: Download,
      status: 'ok' as const,
    },
  ]
})
</script>

<template>
  <div class="mx-auto w-full max-w-[1680px] space-y-8">
      <section class="space-y-4">
        <div class="flex flex-col gap-1 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 class="text-lg font-semibold text-zinc-100">Estado del sistema</h2>
            <p class="text-sm text-zinc-400">
              Diagnóstico en vivo desde <code class="text-zinc-200">GET /api/health</code>.
            </p>
          </div>
          <span
            v-if="health"
            class="text-xs text-zinc-400"
          >
            Entorno: <strong class="text-zinc-200">{{ health.environment }}</strong>
          </span>
        </div>

        <div
          v-if="error"
          class="rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-200"
        >
          {{ error }}
        </div>

        <div
          v-else-if="loading && healthCards.length === 0"
          class="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4"
        >
          <div
            v-for="item in 4"
            :key="item"
            class="h-28 rounded-xl border border-zinc-800 bg-zinc-900/50 animate-pulse"
          />
        </div>

        <div
          v-else
          class="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4"
        >
          <article
            v-for="card in healthCards"
            :key="card.key"
            class="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 flex flex-col justify-between gap-3"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="flex items-center gap-2.5 text-zinc-200">
                <component :is="card.icon" class="h-4 w-4 text-emerald-400 shrink-0" />
                <h3 class="text-sm font-medium">{{ card.title }}</h3>
              </div>
              <StatusBadge :status="card.status" />
            </div>
            <p class="text-xs text-zinc-400 break-words">{{ card.detail }}</p>
          </article>
        </div>
      </section>

      <section class="rounded-2xl border border-zinc-800 bg-zinc-900/40 p-6 space-y-6">
        <div class="space-y-1">
          <span class="inline-flex rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
            Pipeline activo
          </span>
          <h2 class="text-lg font-semibold text-zinc-100">Flujo del Video AI Agent</h2>
          <p class="text-sm text-zinc-400">
            Motores conectados en <code class="text-zinc-200">app/agent/</code> y orquestados en vivo desde la pestaña Flujo.
          </p>
        </div>

        <div class="rounded-xl border border-zinc-800 bg-zinc-950/70 p-4 flex items-start justify-between gap-3">
          <div class="flex items-start gap-3">
            <BrainCircuit class="h-5 w-5 text-emerald-400 mt-0.5 shrink-0" />
            <div>
              <h3 class="text-sm font-semibold text-zinc-100">OpenAI API — Planificador</h3>
              <p class="text-xs text-zinc-400 mt-1">
                Analiza la transcripción y devuelve los cortes en JSON estructurado (<code class="text-zinc-300">app/agent/orchestrator/planner.py</code>).
              </p>
            </div>
          </div>
          <StatusBadge v-if="health?.components.openai" :status="health.components.openai.status" />
        </div>

        <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div class="rounded-xl border border-zinc-800 bg-slate-950/80 p-4 flex items-start gap-3">
            <Plug class="h-5 w-5 text-sky-400 mt-0.5 shrink-0" />
            <div>
              <h3 class="text-sm font-semibold text-zinc-100">MCP Client</h3>
              <p class="text-xs text-zinc-400 mt-1">
                Conecta con servidores MCP externos para edición avanzada.
              </p>
            </div>
          </div>
          <div class="rounded-xl border border-zinc-800 bg-slate-950/80 p-4 flex items-start gap-3">
            <Wrench class="h-5 w-5 text-sky-400 mt-0.5 shrink-0" />
            <div>
              <h3 class="text-sm font-semibold text-zinc-100">Tool Calling</h3>
              <p class="text-xs text-zinc-400 mt-1">
                Ejecuta funciones locales de descarga, transcripción y renderizado.
              </p>
            </div>
          </div>
        </div>

        <div class="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div
            v-for="tool in pipelineTools"
            :key="tool.name"
            class="rounded-xl border border-zinc-800 bg-zinc-950/60 p-4 flex items-start justify-between gap-3"
          >
            <div class="flex items-start gap-3">
              <component :is="tool.icon" class="h-4 w-4 text-zinc-300 mt-1 shrink-0" />
              <div>
                <h3 class="text-sm font-semibold text-zinc-100">{{ tool.name }}</h3>
                <p class="text-xs text-zinc-400 mt-0.5">{{ tool.role }}</p>
                <p class="text-[11px] text-zinc-500 mt-1 font-mono">{{ tool.contract }}</p>
              </div>
            </div>
            <StatusBadge :status="tool.status" />
          </div>
        </div>
      </section>
  </div>
</template>
