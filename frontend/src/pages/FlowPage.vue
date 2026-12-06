<script setup lang="ts">
import {
  BrainCircuit,
  CheckCircle2,
  Circle,
  Download,
  FileAudio,
  Film,
  Flag,
  Loader2,
  Play,
  RotateCcw,
  Scissors,
  SlidersHorizontal,
  Sparkles,
  Subtitles,
  Terminal,
  Upload,
  XCircle,
  Zap,
} from '@lucide/vue'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import type { Component } from 'vue'
import { RouterLink } from 'vue-router'
import { ApiError } from '@/services/api'
import { createFlowUploadRun, getFlowDetail, listActiveFlows, openFlowEvents } from '@/services/flows'
import type {
  FlowEvent,
  FlowMode,
  FlowSegment,
  FramingMode,
  LongTransition,
  NodeKey,
  NodeState,
  PlatformKey,
  RenderEventData,
  RunStatus,
} from '@/types/flow'

interface FlowNode {
  key: NodeKey
  label: string
  category: string
  description: string
  icon: Component
  secondaryIcon?: Component
  isStart?: boolean
  isEnd?: boolean
}

interface LogEntry {
  time: string
  node: string
  message: string
  level: 'info' | 'error' | 'success'
}

const flowNodes: FlowNode[] = [
  {
    key: 'start',
    label: 'Inicio',
    category: 'TRIGGER',
    description: 'Recibe el video .mp4 y las instrucciones del usuario.',
    icon: Zap,
    isStart: true,
  },
  {
    key: 'ytdlp',
    label: 'Fuente MP4',
    category: 'INGESTA',
    description: 'Valida y prepara el video .mp4 cargado.',
    icon: Download,
  },
  {
    key: 'whisper',
    label: 'Whisper',
    category: 'MCP',
    description: 'Transcribe con whisper.cpp vía MakeMyClip.',
    icon: FileAudio,
  },
  {
    key: 'openai',
    label: 'OpenAI Agent',
    category: 'IA',
    description: 'Elige los fragmentos a cortar según las instrucciones.',
    icon: BrainCircuit,
  },
  {
    key: 'render',
    label: 'FFmpeg',
    category: 'RENDER',
    description: 'Corta y codifica cada clip en MP4.',
    icon: Scissors,
    secondaryIcon: Film,
  },
  {
    key: 'end',
    label: 'Fin',
    category: 'SALIDA',
    description: 'Deja los clips disponibles en Renders.',
    icon: Flag,
    isEnd: true,
  },
]

const NODE_LABELS = Object.fromEntries(flowNodes.map((node) => [node.key, node.label])) as Record<NodeKey, string>

const MAX_CLIPS_OPTIONS = [1, 2, 3, 4, 5]
const TERMINAL_STATUSES: RunStatus[] = ['completed', 'failed']
const LAST_RUN_STORAGE_KEY = 'agente_video_last_run_id'

interface PlatformOption {
  key: PlatformKey
  label: string
  ratio: string
  hint: string
}

const PLATFORM_OPTIONS: PlatformOption[] = [
  { key: 'youtube_shorts', label: 'YouTube Shorts', ratio: '9:16', hint: '1080×1920 · 20–58s' },
  { key: 'tiktok', label: 'TikTok', ratio: '9:16', hint: '1080×1920 · 15–55s' },
  { key: 'instagram_reels', label: 'Instagram Reels', ratio: '9:16', hint: '1080×1920 · 15–60s' },
  { key: 'youtube_landscape', label: 'YouTube', ratio: '16:9', hint: '1920×1080 · 45–180s' },
  { key: 'square', label: 'Cuadrado', ratio: '1:1', hint: '1080×1080 · 20–60s' },
]

interface PromptPreset {
  id: string
  label: string
  prompt: string
}

const PROMPT_PRESETS: PromptPreset[] = [
  {
    id: 'viral-hook',
    label: 'Gancho viral',
    prompt:
      'Encuentra los momentos más impactantes o sorprendentes del curso. Empieza cada clip en la frase que engancha en los primeros 3 segundos y termina cuando la idea esté completa. Cada clip debe entenderse sin contexto.',
  },
  {
    id: 'practical-tips',
    label: 'Consejos prácticos',
    prompt:
      'Extrae solo los consejos, trucos o recomendaciones accionables del curso. Cada clip debe ser un consejo completo con su explicación clara y directa, sin mencionar otros temas.',
  },
  {
    id: 'topic-summary',
    label: 'Resumen por temas',
    prompt:
      'Divide el video del curso en temas distintos y genera un clip por cada tema importante, sin solapamientos ni repetir ideas. Prioriza el concepto principal sobre las digresiones.',
  },
  {
    id: 'funny-moments',
    label: 'Momentos divertidos',
    prompt:
      'Detecta momentos chistosos, comentarios espontáneos, anécdotas entretenidas o reacciones naturales del presentador que funcionen bien como clips cortos virales en TikTok y Shorts.',
  },
  {
    id: 'memorable-quotes',
    label: 'Frases memorables',
    prompt:
      'Selecciona las frases más memorables, citas potentes o ideas originales del curso. Cada clip debe ser breve, enfocado en una sola idea y con un título que resuma la frase.',
  },
  {
    id: 'conclusions',
    label: 'Conclusiones',
    prompt:
      'Toma solo las conclusiones, resúmenes o cierres clave del video donde se sintetiza lo aprendido y el valor principal para la audiencia.',
  },
]

const FLOW_MODE_OPTIONS: { key: FlowMode; label: string }[] = [
  { key: 'clips', label: 'Clips' },
  { key: 'long_form', label: 'Video largo' },
]

const MODE_HINTS: Record<FlowMode, string> = {
  clips: 'Varios clips cortos optimizados para cada plataforma.',
  long_form: 'Un solo video editado con segmentos en orden, transiciones y capítulos.',
}

const TARGET_MINUTES_OPTIONS = [5, 10, 15]

const TRANSITION_OPTIONS: { key: LongTransition; label: string }[] = [
  { key: 'cut', label: 'Corte directo' },
  { key: 'crossfade', label: 'Fundido cruzado (0.5 s)' },
  { key: 'fade_black', label: 'Fundido a negro (0.5 s)' },
]

const LONG_PROMPT_PRESETS: PromptPreset[] = [
  {
    id: 'key-moments',
    label: 'Momentos clave',
    prompt:
      'Selecciona las partes más importantes del video del curso y únelas en orden cronológico. Prioriza explicaciones completas, conceptos clave y ejemplos prácticos. Evita silencios, repeticiones y digresiones.',
  },
  {
    id: 'chapters',
    label: 'Por capítulos',
    prompt:
      'Divide el video del curso en capítulos temáticos claros y elige el mejor fragmento de cada tema. Cada segmento debe empezar en la introducción del tema y terminar cuando la idea esté completa.',
  },
  {
    id: 'essentials',
    label: 'Lo esencial',
    prompt:
      'Crea una versión compacta del curso que conserve solo lo esencial: definiciones, pasos y conclusiones. Elimina saludos, pausas, repeticiones y contenido que no aporte al aprendizaje.',
  },
]

const selectedVideo = ref<File | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)
const activePresetId = ref<string | null>('viral-hook')
const instructions = ref(PROMPT_PRESETS[0].prompt)
const maxClips = ref(3)
const platform = ref<PlatformKey>('youtube_shorts')
const framingMode = ref<FramingMode>('blur_bg')
const burnSubtitles = ref(true)
const applyBrandConfig = ref(true)
const flowMode = ref<FlowMode>('clips')
const targetMinutes = ref<number>(10)
const transition = ref<LongTransition>('cut')
const runMode = ref<FlowMode>('clips')
const segments = ref<FlowSegment[]>([])
const formError = ref<string | null>(null)

const showFramingSelector = computed(() => platform.value !== 'youtube_landscape')
const isLongForm = computed(() => flowMode.value === 'long_form')
const activePresets = computed(() => (isLongForm.value ? LONG_PROMPT_PRESETS : PROMPT_PRESETS))
const activeModeHint = computed(() => MODE_HINTS[flowMode.value])

function selectFlowMode(mode: FlowMode): void {
  if (flowMode.value === mode) return
  flowMode.value = mode
  // Si el texto venía de una sugerencia del otro modo, se reemplaza por una del modo activo.
  const otherPresets = mode === 'long_form' ? PROMPT_PRESETS : LONG_PROMPT_PRESETS
  if (activePresetId.value !== null && otherPresets.some((p) => p.id === activePresetId.value)) {
    applyPreset(activePresets.value[0])
  }
}

function nodeDescription(node: FlowNode): string {
  if (flowMode.value !== 'long_form') return node.description
  if (node.key === 'openai') return 'Elige los segmentos en orden cronológico que forman el video largo.'
  if (node.key === 'render') return 'Une los segmentos en un solo video con transiciones, subtítulos y capítulos.'
  if (node.key === 'end') return 'Deja el video largo disponible en Renders.'
  return node.description
}

function applyPreset(preset: PromptPreset): void {
  activePresetId.value = preset.id
  instructions.value = preset.prompt
}

function handleInstructionsInput(): void {
  const match = activePresets.value.find((p) => p.prompt === instructions.value)
  activePresetId.value = match?.id ?? null
}

const runId = ref<string | null>(null)
const runStatus = ref<RunStatus | 'idle'>('idle')
const runError = ref<string | null>(null)
const isSubmitting = ref(false)

const nodeStates = reactive<Record<NodeKey, NodeState>>(
  Object.fromEntries(flowNodes.map((node) => [node.key, 'idle'])) as Record<NodeKey, NodeState>,
)
const nodeMessages = reactive<Record<NodeKey, string>>(
  Object.fromEntries(flowNodes.map((node) => [node.key, ''])) as Record<NodeKey, string>,
)
const nodeDurations = reactive<Partial<Record<NodeKey, number>>>({})

const selectedNodeKey = ref<NodeKey>('start')
const logs = ref<LogEntry[]>([])
const renders = ref<RenderEventData[]>([])

let source: EventSource | null = null

const isRunning = computed(() => runStatus.value === 'pending' || runStatus.value === 'running')
const canStart = computed(() => !isRunning.value && !isSubmitting.value)

const completedCount = computed(() => flowNodes.filter((node) => nodeStates[node.key] === 'done').length)
const progressPercent = computed(() => Math.round((completedCount.value / flowNodes.length) * 100))

const flowStateLabel = computed(() => {
  if (runStatus.value === 'completed') return 'Completado'
  if (runStatus.value === 'failed') return 'Falló'
  if (isRunning.value) return 'Ejecutando flujo...'
  return 'Listo para iniciar'
})

const selectedNode = computed(() => flowNodes.find((node) => node.key === selectedNodeKey.value) ?? flowNodes[0])

function nowStamp(): string {
  return new Date().toLocaleTimeString('es-PE', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function closeStream(): void {
  if (source !== null) {
    source.close()
    source = null
  }
}

function resetCanvas(): void {
  closeStream()
  for (const node of flowNodes) {
    nodeStates[node.key] = 'idle'
    nodeMessages[node.key] = ''
    delete nodeDurations[node.key]
  }
  logs.value = []
  renders.value = []
  segments.value = []
  runError.value = null
  selectedNodeKey.value = 'start'
}

function pushLog(node: NodeKey | null, message: string, level: LogEntry['level'] = 'info'): void {
  logs.value.push({ time: nowStamp(), node: node ? NODE_LABELS[node] : 'Flujo', message, level })
}

function applyEvent(event: FlowEvent): void {
  if (event.type === 'run') {
    runStatus.value = event.status
    if (event.status === 'failed') {
      runError.value = event.error ?? 'La ejecución falló'
      pushLog(null, runError.value, 'error')
    }
    if (event.status === 'completed') {
      pushLog(null, 'Flujo finalizado con éxito. Clips disponibles en Renders.', 'success')
    }
    if (TERMINAL_STATUSES.includes(event.status)) {
      closeStream()
    }
    return
  }

  if (event.type === 'step') {
    nodeStates[event.node_key] = event.status
    nodeMessages[event.node_key] = event.message
    if (event.status === 'done' && event.node_key === 'openai' && runMode.value === 'long_form') {
      void loadSegments()
    }
    if (event.duration_ms !== undefined) {
      nodeDurations[event.node_key] = event.duration_ms
    }
    if (event.status === 'running') {
      selectedNodeKey.value = event.node_key
    }
    pushLog(event.node_key, event.message, event.status === 'error' ? 'error' : event.status === 'done' ? 'success' : 'info')
    return
  }

  if (event.type === 'progress') {
    // Progreso frecuente: se refleja en el nodo sin llenar el log.
    const label = runMode.value === 'long_form' ? 'Video' : `Clip ${event.clip_index}/${event.clip_total}`
    nodeMessages[event.node_key] = `${label} · ${Math.round(event.percent)}%`
    return
  }

  if (!renders.value.some((item) => item.id === event.render.id)) {
    renders.value.push(event.render)
  }
  pushLog('render', `Clip listo: ${event.render.title}`, 'success')
}

async function loadSegments(): Promise<void> {
  if (runId.value === null) return
  try {
    const detail = await getFlowDetail(runId.value)
    segments.value = detail.segments
  } catch {
    // La lista de segmentos es informativa; si falla no interrumpe la ejecución.
  }
}

function handleConnectionError(): void {
  if (TERMINAL_STATUSES.includes(runStatus.value as RunStatus)) {
    closeStream()
    return
  }
  pushLog(null, 'Se perdió la conexión con el servidor. Reintenta o revisa el backend.', 'error')
  closeStream()
}

function handleFileChange(event: Event): void {
  formError.value = null
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (!file) {
    selectedVideo.value = null
    return
  }
  const isMp4Name = file.name.toLowerCase().endsWith('.mp4')
  const isMp4Type = !file.type || file.type === 'video/mp4'
  if (!isMp4Name || !isMp4Type) {
    selectedVideo.value = null
    input.value = ''
    formError.value = 'Solo se permiten archivos de video en formato .mp4'
    return
  }
  selectedVideo.value = file
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

async function startFlow(): Promise<void> {
  formError.value = null
  const file = selectedVideo.value
  const text = instructions.value.trim()

  if (!file) {
    formError.value = 'Selecciona un video en formato .mp4 para iniciar'
    return
  }
  if (!file.name.toLowerCase().endsWith('.mp4')) {
    formError.value = 'Solo se permiten archivos de video en formato .mp4'
    return
  }
  if (text.length < 5) {
    formError.value = 'Escribe instrucciones de al menos 5 caracteres'
    return
  }

  resetCanvas()
  isSubmitting.value = true
  try {
    const run = await createFlowUploadRun({
      video: file,
      instructions: text,
      maxClips: maxClips.value,
      platform: platform.value,
      framingMode: framingMode.value,
      burnSubtitles: burnSubtitles.value,
      applyBrandConfig: applyBrandConfig.value,
      mode: flowMode.value,
      targetMinutes: targetMinutes.value as 5 | 10 | 15,
      transition: transition.value,
    })
    runId.value = run.id
    runStatus.value = run.status
    runMode.value = run.mode
    sessionStorage.setItem(LAST_RUN_STORAGE_KEY, run.id)
    pushLog(null, `Ejecución ${run.id.slice(0, 8)} creada (${file.name})`)
    source = openFlowEvents(run.id, applyEvent, handleConnectionError)
  } catch (error) {
    formError.value = error instanceof ApiError ? error.message : 'No se pudo iniciar el flujo'
    runStatus.value = 'idle'
  } finally {
    isSubmitting.value = false
  }
}

function resetFlow(): void {
  resetCanvas()
  runId.value = null
  runStatus.value = 'idle'
  sessionStorage.removeItem(LAST_RUN_STORAGE_KEY)
}

async function restoreRun(): Promise<void> {
  try {
    const active = await listActiveFlows()
    const targetId = active[0]?.id ?? sessionStorage.getItem(LAST_RUN_STORAGE_KEY)
    if (!targetId) {
      return
    }
    const detail = await getFlowDetail(targetId)
    resetCanvas()
    runId.value = detail.run.id
    runStatus.value = detail.run.status
    runError.value = detail.run.error
    instructions.value = detail.run.instructions
    maxClips.value = detail.run.max_clips
    platform.value = detail.run.platform
    framingMode.value = detail.run.framing_mode
    burnSubtitles.value = detail.run.burn_subtitles
    applyBrandConfig.value = detail.run.apply_brand_config
    flowMode.value = detail.run.mode
    runMode.value = detail.run.mode
    transition.value = detail.run.transition
    if (detail.run.target_minutes !== null) {
      targetMinutes.value = detail.run.target_minutes
    }
    segments.value = detail.segments
    handleInstructionsInput()
    sessionStorage.setItem(LAST_RUN_STORAGE_KEY, detail.run.id)

    for (const step of detail.steps) {
      nodeStates[step.node_key] = step.status
      nodeMessages[step.node_key] = step.message
      if (step.duration_ms !== null) {
        nodeDurations[step.node_key] = step.duration_ms
      }
      if (step.status === 'running') {
        selectedNodeKey.value = step.node_key
      }
    }

    if (!TERMINAL_STATUSES.includes(detail.run.status)) {
      source = openFlowEvents(detail.run.id, applyEvent, handleConnectionError)
    } else {
      for (const step of detail.steps) {
        pushLog(step.node_key, step.message, step.status === 'error' ? 'error' : step.status === 'done' ? 'success' : 'info')
      }
    }
  } catch {
    sessionStorage.removeItem(LAST_RUN_STORAGE_KEY)
  }
}

function nodeCardClasses(key: NodeKey): string {
  const state = nodeStates[key]
  const ring = selectedNodeKey.value === key ? 'ring-1 ring-zinc-500/50' : ''

  if (state === 'running') return `border-sky-400 bg-sky-950/30 shadow-lg shadow-sky-500/10 ring-2 ring-sky-400/40`
  if (state === 'done') return `border-emerald-500/70 bg-emerald-950/20 ${ring}`
  if (state === 'error') return `border-rose-500/70 bg-rose-950/25 ${ring}`
  return `border-zinc-800 bg-zinc-900/90 hover:border-zinc-700 ${ring}`
}

function dotClasses(key: NodeKey): string {
  const state = nodeStates[key]
  if (state === 'done') return 'bg-emerald-400'
  if (state === 'running') return 'bg-sky-400'
  if (state === 'error') return 'bg-rose-400'
  return 'bg-zinc-600'
}

function connectorClasses(prev: NodeKey, next: NodeKey): string {
  if (nodeStates[prev] === 'error' || nodeStates[next] === 'error') return 'bg-rose-500/70'
  if (nodeStates[prev] === 'done' && nodeStates[next] === 'running') return 'bg-sky-400 animate-pulse'
  if (nodeStates[prev] === 'done' && nodeStates[next] === 'done') return 'bg-emerald-500'
  if (nodeStates[prev] === 'done') return 'bg-emerald-500/70'
  return 'bg-zinc-800'
}

function formatSeconds(value: number): string {
  const minutes = Math.floor(value / 60)
  const seconds = Math.floor(value % 60)
  return `${minutes}:${String(seconds).padStart(2, '0')}`
}

function logClasses(level: LogEntry['level']): string {
  if (level === 'error') return 'text-rose-300'
  if (level === 'success') return 'text-emerald-300'
  return 'text-zinc-300'
}

onMounted(() => {
  void restoreRun()
})

onUnmounted(() => {
  closeStream()
})
</script>

<template>
  <div class="mx-auto w-full max-w-[1680px] space-y-5">
    <div class="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
      <div>
        <h2 class="text-lg font-semibold text-zinc-100">Flujo de automatización</h2>
        <p class="text-sm text-zinc-400">
          Carga un video .mp4, define las instrucciones e inicia. Cada nodo se actualiza en vivo.
        </p>
      </div>

      <button
        type="button"
        class="inline-flex items-center gap-2 self-start rounded-lg border border-zinc-800 bg-zinc-900 px-3.5 py-2 text-sm font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-40 md:self-auto"
        :disabled="isRunning || runStatus === 'idle'"
        @click="resetFlow"
      >
        <RotateCcw class="h-4 w-4" />
        <span>Nuevo flujo</span>
      </button>
    </div>

    <form
      class="grid grid-cols-1 gap-4 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 md:grid-cols-12"
      @submit.prevent="startFlow"
    >
      <div class="flex flex-col gap-2 md:col-span-12 md:flex-row md:items-center md:justify-between">
        <div class="inline-flex w-fit rounded-lg border border-zinc-800 bg-zinc-950 p-1" role="tablist">
          <button
            v-for="option in FLOW_MODE_OPTIONS"
            :key="option.key"
            type="button"
            role="tab"
            :aria-selected="flowMode === option.key"
            class="inline-flex items-center gap-2 rounded-md px-3 py-1.5 text-xs font-medium transition-colors disabled:opacity-40"
            :class="
              flowMode === option.key ? 'bg-emerald-500/15 text-emerald-300' : 'text-zinc-400 hover:text-zinc-100'
            "
            :disabled="isRunning"
            @click="selectFlowMode(option.key)"
          >
            <component :is="option.key === 'clips' ? Scissors : Film" class="h-3.5 w-3.5" />
            {{ option.label }}
          </button>
        </div>
        <p class="text-xs text-zinc-500">{{ activeModeHint }}</p>
      </div>

      <div class="space-y-1.5 md:col-span-7">
        <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Video fuente (.mp4)</span>
        <label
          class="flex cursor-pointer items-center justify-between gap-3 rounded-lg border border-dashed border-zinc-700 bg-zinc-950 px-3.5 py-2.5 text-sm transition-colors hover:border-emerald-500/60"
          :class="isRunning ? 'pointer-events-none opacity-60' : ''"
        >
          <span class="flex min-w-0 items-center gap-2.5">
            <Upload class="h-4 w-4 shrink-0 text-emerald-400" />
            <span v-if="selectedVideo" class="truncate text-zinc-100">
              {{ selectedVideo.name }}
              <span class="ml-1.5 font-mono text-xs text-zinc-500">({{ formatFileSize(selectedVideo.size) }})</span>
            </span>
            <span v-else class="truncate text-zinc-500">Seleccionar archivo .mp4...</span>
          </span>
          <span class="shrink-0 rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs font-medium text-zinc-300">
            Examinar
          </span>
          <input
            ref="fileInputRef"
            type="file"
            accept=".mp4,video/mp4"
            class="sr-only"
            :disabled="isRunning"
            @change="handleFileChange"
          />
        </label>
      </div>

      <label v-if="!isLongForm" class="space-y-1.5 md:col-span-2">
        <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Clips</span>
        <select
          v-model.number="maxClips"
          class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2.5 text-sm text-zinc-100 focus:border-emerald-500/60 focus:outline-none"
          :disabled="isRunning"
        >
          <option v-for="option in MAX_CLIPS_OPTIONS" :key="option" :value="option">{{ option }}</option>
        </select>
      </label>

      <label v-else class="space-y-1.5 md:col-span-2">
        <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Duración objetivo</span>
        <select
          v-model.number="targetMinutes"
          class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2.5 text-sm text-zinc-100 focus:border-emerald-500/60 focus:outline-none"
          :disabled="isRunning"
        >
          <option v-for="option in TARGET_MINUTES_OPTIONS" :key="option" :value="option">{{ option }} min</option>
        </select>
      </label>

      <div class="flex items-end md:col-span-3">
        <button
          type="submit"
          class="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-50"
          :disabled="!canStart"
        >
          <Loader2 v-if="isSubmitting || isRunning" class="h-4 w-4 animate-spin" />
          <Play v-else class="h-4 w-4" />
          <span>{{ isRunning ? 'Ejecutando...' : 'Iniciar flujo' }}</span>
        </button>
      </div>

      <div class="grid grid-cols-1 gap-3 md:col-span-12 md:grid-cols-12">
        <label v-if="!isLongForm" class="space-y-1.5 md:col-span-4">
          <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Plataforma y formato</span>
          <select
            v-model="platform"
            class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 focus:border-emerald-500/60 focus:outline-none"
            :disabled="isRunning"
          >
            <option v-for="item in PLATFORM_OPTIONS" :key="item.key" :value="item.key">
              {{ item.label }} ({{ item.ratio }}) — {{ item.hint }}
            </option>
          </select>
        </label>

        <label v-else class="space-y-1.5 md:col-span-4">
          <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Transición entre segmentos</span>
          <select
            v-model="transition"
            class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 focus:border-emerald-500/60 focus:outline-none"
            :disabled="isRunning"
          >
            <option v-for="option in TRANSITION_OPTIONS" :key="option.key" :value="option.key">
              {{ option.label }}
            </option>
          </select>
        </label>

        <label v-if="showFramingSelector && !isLongForm" class="space-y-1.5 md:col-span-3">
          <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Encuadre vertical</span>
          <select
            v-model="framingMode"
            class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 focus:border-emerald-500/60 focus:outline-none"
            :disabled="isRunning"
          >
            <option value="blur_bg">Fondo difuminado (pantalla/código)</option>
            <option value="center_crop">Recorte centrado (llena 9:16)</option>
          </select>
        </label>

        <div
          class="grid grid-cols-1 gap-2 sm:grid-cols-2"
          :class="showFramingSelector && !isLongForm ? 'md:col-span-5' : 'md:col-span-8'"
        >
          <div class="flex items-end">
            <label
              class="flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-200 select-none"
              :class="isRunning ? 'pointer-events-none opacity-60' : 'hover:border-zinc-700'"
            >
              <span class="flex items-center gap-2 text-xs font-medium">
                <Subtitles class="h-4 w-4 text-emerald-400" />
                <span>Subtítulos</span>
              </span>
              <input
                v-model="burnSubtitles"
                type="checkbox"
                class="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-emerald-500"
                :disabled="isRunning"
              />
            </label>
          </div>

          <div class="flex items-end">
            <label
              class="flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-200 select-none"
              :class="isRunning ? 'pointer-events-none opacity-60' : 'hover:border-zinc-700'"
            >
              <span class="flex items-center gap-1.5 text-xs font-medium">
                <SlidersHorizontal class="h-4 w-4 text-emerald-400" />
                <span>Marca y reglas</span>
                <RouterLink
                  to="/configuraciones"
                  class="text-[10px] text-emerald-400 underline hover:text-emerald-300"
                  @click.stop
                >
                  editar
                </RouterLink>
              </span>
              <input
                v-model="applyBrandConfig"
                type="checkbox"
                class="h-4 w-4 rounded border-zinc-700 bg-zinc-900 accent-emerald-500"
                :disabled="isRunning"
              />
            </label>
          </div>
        </div>
      </div>

      <div class="space-y-2 md:col-span-12">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-zinc-400">
            <Sparkles class="h-3.5 w-3.5 text-emerald-400" />
            <span>{{ isLongForm ? 'Sugerencias para video largo' : 'Sugerencias de prompt para cursos' }}</span>
          </span>
          <span class="text-[11px] text-zinc-500">Haz clic para rellenar y edita a tu gusto</span>
        </div>

        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="preset in activePresets"
            :key="preset.id"
            type="button"
            class="rounded-full border px-3 py-1 text-xs font-medium transition-colors disabled:opacity-40"
            :class="
              activePresetId === preset.id
                ? 'border-emerald-500/60 bg-emerald-500/15 text-emerald-300'
                : 'border-zinc-800 bg-zinc-950 text-zinc-300 hover:border-zinc-700 hover:text-zinc-100'
            "
            :disabled="isRunning"
            @click="applyPreset(preset)"
          >
            {{ preset.label }}
          </button>
        </div>
      </div>

      <label class="space-y-1.5 md:col-span-12">
        <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">Instrucciones</span>
        <textarea
          v-model="instructions"
          rows="4"
          placeholder="Describe qué momentos extraer, el tono, la duración deseada o cualquier indicación para el agente..."
          class="w-full resize-y rounded-lg border border-zinc-800 bg-zinc-950 px-3.5 py-2.5 text-sm leading-relaxed text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500/60 focus:outline-none [color-scheme:dark] [scrollbar-color:#3f3f46_#09090b] [scrollbar-width:thin]"
          :disabled="isRunning"
          required
          @input="handleInstructionsInput"
        />
      </label>

      <p v-if="formError" class="md:col-span-12 text-xs text-rose-300">{{ formError }}</p>
    </form>

    <div class="relative overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950">
      <svg class="pointer-events-none absolute inset-0 h-full w-full opacity-35" aria-hidden="true">
        <defs>
          <pattern id="n8n-dot-grid" width="20" height="20" patternUnits="userSpaceOnUse">
            <circle cx="2" cy="2" r="1" fill="#3f3f46" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#n8n-dot-grid)" />
      </svg>

      <div
        class="relative z-10 flex flex-col gap-2 border-b border-zinc-800/80 bg-zinc-950/80 px-5 py-3 md:flex-row md:items-center md:justify-between"
      >
        <div class="flex items-center gap-3">
          <span
            class="h-2.5 w-2.5 rounded-full"
            :class="
              runStatus === 'failed'
                ? 'bg-rose-400'
                : isRunning
                  ? 'bg-sky-400 animate-pulse'
                  : runStatus === 'completed'
                    ? 'bg-emerald-400'
                    : 'bg-zinc-600'
            "
          />
          <span class="text-xs font-medium text-zinc-200">{{ flowStateLabel }}</span>
          <span class="text-xs text-zinc-500">{{ completedCount }} / {{ flowNodes.length }} nodos</span>
          <span v-if="runId" class="font-mono text-[11px] text-zinc-600">{{ runId.slice(0, 8) }}</span>
        </div>

        <div class="flex items-center gap-3">
          <div class="h-1.5 w-36 overflow-hidden rounded-full bg-zinc-800">
            <div
              class="h-full rounded-full transition-all duration-300"
              :class="runStatus === 'failed' ? 'bg-rose-400' : isRunning ? 'bg-sky-400' : 'bg-emerald-400'"
              :style="{ width: `${progressPercent}%` }"
            />
          </div>
          <span class="w-9 text-right font-mono text-xs text-zinc-400">{{ progressPercent }}%</span>
        </div>
      </div>

      <div
        class="relative z-10 overflow-x-auto p-4 md:p-5 [color-scheme:dark] [scrollbar-color:#3f3f46_#09090b] [scrollbar-width:thin]"
      >
        <div class="flex flex-col gap-3 lg:min-w-max lg:flex-row lg:items-center lg:gap-0">
          <template v-for="(node, idx) in flowNodes" :key="node.key">
            <button
              type="button"
              class="relative w-full rounded-xl border p-3 text-left transition-all duration-200 focus:outline-none lg:w-40"
              :class="nodeCardClasses(node.key)"
              @click="selectedNodeKey = node.key"
            >
              <span
                v-if="!node.isStart"
                class="absolute -left-1.5 top-1/2 hidden h-2.5 w-2.5 -translate-y-1/2 rounded-full border-2 border-zinc-950 lg:block"
                :class="dotClasses(node.key)"
              />
              <span
                v-if="!node.isEnd"
                class="absolute -right-1.5 top-1/2 hidden h-2.5 w-2.5 -translate-y-1/2 rounded-full border-2 border-zinc-950 lg:block"
                :class="dotClasses(node.key)"
              />

              <div class="mb-2 flex items-center justify-between gap-1.5">
                <span class="rounded bg-zinc-800/90 px-1.5 py-0.5 text-[9px] font-semibold tracking-wider text-zinc-400">
                  {{ node.category }}
                </span>
                <Loader2 v-if="nodeStates[node.key] === 'running'" class="h-3.5 w-3.5 animate-spin text-sky-400" />
                <CheckCircle2 v-else-if="nodeStates[node.key] === 'done'" class="h-3.5 w-3.5 text-emerald-400" />
                <XCircle v-else-if="nodeStates[node.key] === 'error'" class="h-3.5 w-3.5 text-rose-400" />
                <Circle v-else class="h-3 w-3 text-zinc-600" />
              </div>

              <div class="flex items-center gap-2 text-zinc-100">
                <div
                  class="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border"
                  :class="
                    node.isStart
                      ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                      : node.isEnd
                        ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                        : 'border-zinc-700 bg-zinc-950 text-zinc-200'
                  "
                >
                  <component :is="node.icon" class="h-3.5 w-3.5" />
                </div>
                <div class="min-w-0">
                  <p class="truncate text-xs font-semibold">{{ node.label }}</p>
                  <p v-if="nodeDurations[node.key] !== undefined" class="font-mono text-[10px] text-emerald-400">
                    {{ ((nodeDurations[node.key] ?? 0) / 1000).toFixed(1) }}s
                  </p>
                  <p v-else-if="nodeStates[node.key] === 'running'" class="text-[10px] text-sky-300">Procesando...</p>
                  <p v-else-if="nodeStates[node.key] === 'error'" class="text-[10px] text-rose-300">Error</p>
                  <p v-else class="text-[10px] text-zinc-500">En espera</p>
                </div>
              </div>

              <p class="mt-2 line-clamp-2 text-[11px] leading-snug text-zinc-400">{{ node.description }}</p>
            </button>

            <div v-if="idx < flowNodes.length - 1" class="flex shrink-0 items-center justify-center lg:w-6">
              <div
                class="h-4 w-0.5 transition-colors duration-300 lg:h-0.5 lg:w-full"
                :class="connectorClasses(node.key, flowNodes[idx + 1].key)"
              />
            </div>
          </template>
        </div>
      </div>
    </div>

    <div class="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <div class="space-y-2 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
        <p class="text-xs font-medium uppercase tracking-wider text-zinc-400">Nodo seleccionado</p>
        <div class="flex items-center gap-2 text-zinc-100">
          <component :is="selectedNode.icon" class="h-4 w-4 text-emerald-400" />
          <h3 class="text-sm font-semibold">{{ selectedNode.label }}</h3>
          <span class="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-400">{{ selectedNode.category }}</span>
        </div>
        <p class="text-xs text-zinc-400">{{ nodeDescription(selectedNode) }}</p>
        <p class="pt-1 text-xs text-zinc-500">
          Estado:
          <strong class="text-zinc-200">{{ nodeStates[selectedNode.key] }}</strong>
        </p>
        <p v-if="nodeMessages[selectedNode.key]" class="text-xs text-zinc-300">
          {{ nodeMessages[selectedNode.key] }}
        </p>
        <p v-if="runError" class="rounded-md border border-rose-500/30 bg-rose-950/30 p-2 text-xs text-rose-200">
          {{ runError }}
        </p>
      </div>

      <div class="space-y-3 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 lg:col-span-2">
        <div class="flex items-center justify-between">
          <div class="flex items-center gap-2 text-zinc-200">
            <Terminal class="h-4 w-4 text-emerald-400" />
            <h3 class="text-xs font-medium uppercase tracking-wider text-zinc-300">Registro en vivo</h3>
          </div>
          <span class="text-[11px] text-zinc-500">{{ logs.length }} eventos</span>
        </div>

        <div
          v-if="logs.length === 0"
          class="rounded-lg border border-zinc-800/80 bg-zinc-950/70 p-4 text-xs text-zinc-500"
        >
          Completa el formulario e inicia el flujo para ver el recorrido en vivo.
        </div>

        <div
          v-else
          class="max-h-36 space-y-1.5 overflow-y-auto rounded-lg border border-zinc-800/80 bg-zinc-950/80 p-3 font-mono text-xs [color-scheme:dark] [scrollbar-color:#3f3f46_#09090b] [scrollbar-width:thin]"
        >
          <div v-for="(entry, i) in logs" :key="i" class="flex items-start gap-2.5">
            <span class="shrink-0 text-zinc-500">{{ entry.time }}</span>
            <span class="shrink-0 text-emerald-400">[{{ entry.node }}]</span>
            <span :class="logClasses(entry.level)">{{ entry.message }}</span>
          </div>
        </div>

        <div v-if="segments.length > 0" class="space-y-2">
          <p class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">
            Segmentos del video largo ({{ segments.length }})
          </p>
          <ul class="space-y-1.5">
            <li
              v-for="segment in segments"
              :key="segment.order_index"
              class="flex items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2 text-xs"
            >
              <span class="truncate text-zinc-200">{{ segment.order_index }}. {{ segment.title }}</span>
              <span class="shrink-0 font-mono text-zinc-500">
                {{ formatSeconds(segment.start_sec) }} – {{ formatSeconds(segment.end_sec) }}
              </span>
            </li>
          </ul>
        </div>

        <div v-if="renders.length > 0" class="space-y-2">
          <p class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">
            {{ runMode === 'long_form' ? 'Video generado' : 'Clips generados' }}
          </p>
          <ul class="space-y-1.5">
            <li
              v-for="clip in renders"
              :key="clip.id"
              class="flex items-center justify-between gap-3 rounded-lg border border-zinc-800 bg-zinc-950/70 px-3 py-2 text-xs"
            >
              <span class="truncate text-zinc-200">{{ clip.title }}</span>
              <span class="shrink-0 font-mono text-zinc-500">
                {{ formatSeconds(clip.start_sec) }} – {{ formatSeconds(clip.end_sec) }}
              </span>
            </li>
          </ul>
          <RouterLink to="/renders" class="inline-block text-xs font-medium text-emerald-400 hover:text-emerald-300">
            Ver y descargar en Renders →
          </RouterLink>
        </div>
      </div>
    </div>
  </div>
</template>
