<script setup lang="ts">
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Film,
  Image as ImageIcon,
  Loader2,
  Maximize2,
  RefreshCw,
  Share2,
  Sparkles,
  Trash2,
  X,
} from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import ShareYouTubeModal from '@/components/ShareYouTubeModal.vue'
import ThumbnailStudioModal from '@/components/ThumbnailStudioModal.vue'
import { ApiError, withAuthToken } from '@/services/api'
import { deleteRender, listActiveFlows, listRenders, openRenderEvents } from '@/services/flows'
import { clearThumbnailDraft } from '@/services/thumbnailDrafts'
import { isYouTubePublished } from '@/services/youtubeShare'
import type { ActiveFlowItem, FlowEvent, RenderItem } from '@/types/flow'

type DetailTab = 'video' | 'thumbnail'

const renders = ref<RenderItem[]>([])
const activeFlows = ref<ActiveFlowItem[]>([])
const shareRender = ref<RenderItem | null>(null)
const detailRender = ref<RenderItem | null>(null)
const detailTab = ref<DetailTab>('video')
const isLoading = ref(false)
const deletingId = ref<number | null>(null)
const pendingDelete = ref<RenderItem | null>(null)
const errorMessage = ref<string | null>(null)
// Progreso en vivo por ejecución (run_id), llegado por el stream de eventos.
const liveProgress = ref<Record<string, { index: number; total: number; percent: number }>>({})

let eventSource: EventSource | null = null
let refreshTimer: ReturnType<typeof setTimeout> | null = null
// Respaldo por si el stream se corta: recarga la lista cada 10 s mientras la vista está abierta.
let fallbackTimer: ReturnType<typeof setInterval> | null = null

const thumbnailCount = computed(() => renders.value.filter((item) => Boolean(item.thumbnail_url)).length)

const VERTICAL_PLATFORMS = new Set(['youtube_shorts', 'tiktok', 'instagram_reels'])

function isShortsRender(item: RenderItem): boolean {
  if (item.platform && VERTICAL_PLATFORMS.has(item.platform)) return true
  if (item.kind === 'long_form') return false
  if (item.platform === 'youtube_landscape') return false
  // Fallback si aún no llega platform: clips cortos se tratan como Shorts.
  return item.kind === 'clip' && item.end_sec - item.start_sec <= 60
}

function progressLabel(runId: string): string | null {
  const progress = liveProgress.value[runId]
  return progress ? `Clip ${progress.index}/${progress.total} · ${Math.round(progress.percent)}%` : null
}

function progressWidth(runId: string): string {
  return `${liveProgress.value[runId]?.percent ?? 0}%`
}

function scheduleRefresh(): void {
  if (refreshTimer !== null) return
  refreshTimer = setTimeout(() => {
    refreshTimer = null
    void loadAll(true)
  }, 250)
}

function handleLiveEvent(event: FlowEvent): void {
  if (event.type === 'progress') {
    liveProgress.value[event.run_id] = {
      index: event.clip_index,
      total: event.clip_total,
      percent: event.percent,
    }
    return
  }
  if (event.type === 'render') {
    scheduleRefresh()
    return
  }
  if (event.type === 'run') {
    if (event.status === 'completed' || event.status === 'failed') {
      delete liveProgress.value[event.run_id]
    }
    scheduleRefresh()
  }
}

async function loadAll(silent = false): Promise<void> {
  if (!silent) {
    isLoading.value = true
  }
  errorMessage.value = null
  try {
    const [renderItems, activeItems] = await Promise.all([listRenders(), listActiveFlows()])
    renders.value = renderItems
    activeFlows.value = activeItems
    if (detailRender.value) {
      detailRender.value = renderItems.find((item) => item.id === detailRender.value?.id) ?? null
    }
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudieron cargar los renders'
  } finally {
    isLoading.value = false
  }
}

function requestDelete(render: RenderItem): void {
  if (deletingId.value !== null) return
  pendingDelete.value = render
}

function cancelDelete(): void {
  if (deletingId.value !== null) return
  pendingDelete.value = null
}

async function confirmDelete(): Promise<void> {
  const target = pendingDelete.value
  if (!target || deletingId.value !== null) return

  deletingId.value = target.id
  errorMessage.value = null
  try {
    await deleteRender(target.id)
    clearThumbnailDraft(target.id)
    renders.value = renders.value.filter((item) => item.id !== target.id)
    if (detailRender.value?.id === target.id) {
      detailRender.value = null
      detailTab.value = 'video'
    }
    pendingDelete.value = null
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo eliminar el render'
    pendingDelete.value = null
  } finally {
    deletingId.value = null
  }
}

function handleKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  if (pendingDelete.value) {
    cancelDelete()
    return
  }
  if (detailRender.value) {
    detailRender.value = null
    detailTab.value = 'video'
  }
}

function openDetail(render: RenderItem, tab: DetailTab = 'video'): void {
  detailRender.value = render
  detailTab.value = tab
}

function closeDetail(): void {
  detailRender.value = null
  detailTab.value = 'video'
}

function handleThumbnailUpdated(updated: RenderItem): void {
  renders.value = renders.value.map((item) => (item.id === updated.id ? updated : item))
  if (detailRender.value?.id === updated.id) {
    detailRender.value = updated
  }
}

function handleYouTubePublished(updated: RenderItem): void {
  renders.value = renders.value.map((item) => (item.id === updated.id ? { ...item, ...updated } : item))
  if (detailRender.value?.id === updated.id) {
    detailRender.value = { ...detailRender.value, ...updated }
  }
  if (shareRender.value?.id === updated.id) {
    shareRender.value = { ...shareRender.value, ...updated }
  }
}

function handleThumbnailDeleted(renderId: number): void {
  const patch = (item: RenderItem): RenderItem =>
    item.id === renderId ? { ...item, thumbnail_url: null, thumbnail_config: null } : item
  renders.value = renders.value.map(patch)
  if (detailRender.value?.id === renderId) {
    detailRender.value = patch(detailRender.value)
  }
}

function mediaUrl(url: string | null | undefined): string {
  if (!url) return ''
  return url.startsWith('/') ? withAuthToken(url) : url
}

function downloadHref(url: string): string {
  if (!url.startsWith('/')) return url
  const withDownload = `${url}${url.includes('?') ? '&' : '?'}download=1`
  return withAuthToken(withDownload)
}

function formatSourceLabel(sourceUrl: string): string {
  return sourceUrl.replace(/^upload:\/\//, '')
}

function formatSeconds(value: number): string {
  const minutes = Math.floor(value / 60)
  const seconds = Math.floor(value % 60)
  return `${minutes}:${String(seconds).padStart(2, '0')}`
}

function formatSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

const LIMA_TZ = 'America/Lima'

function parseUtcDate(iso: string): Date {
  const hasZone = /([zZ]|[+-]\d{2}:\d{2})$/.test(iso)
  return new Date(hasZone ? iso : `${iso}Z`)
}

function limaDayKey(date: Date): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: LIMA_TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date)
}

function formatDayHeading(dayKey: string, sampleDate: Date): string {
  const now = new Date()
  const todayKey = limaDayKey(now)
  const yesterdayKey = limaDayKey(new Date(now.getTime() - 24 * 60 * 60 * 1000))
  const pretty = new Intl.DateTimeFormat('es-PE', {
    timeZone: LIMA_TZ,
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(sampleDate)

  if (dayKey === todayKey) return `Hoy · ${pretty}`
  if (dayKey === yesterdayKey) return `Ayer · ${pretty}`
  return pretty
}

function formatTime(iso: string): string {
  return parseUtcDate(iso).toLocaleTimeString('es-PE', {
    timeZone: LIMA_TZ,
    hour: '2-digit',
    minute: '2-digit',
  })
}

type DayGroup = { dayKey: string; label: string; items: RenderItem[] }
type FormatGroup = {
  key: 'shorts' | 'video'
  label: string
  hint: string
  items: RenderItem[]
  days: DayGroup[]
}

function groupByDay(items: RenderItem[]): DayGroup[] {
  const groups = new Map<string, DayGroup>()
  for (const item of items) {
    const date = parseUtcDate(item.created_at)
    const key = limaDayKey(date)
    const existing = groups.get(key)
    if (existing) {
      existing.items.push(item)
    } else {
      groups.set(key, { dayKey: key, label: formatDayHeading(key, date), items: [item] })
    }
  }
  return Array.from(groups.values())
}

const formatGroups = computed((): FormatGroup[] => {
  const shorts = renders.value.filter((item) => isShortsRender(item))
  const videos = renders.value.filter((item) => !isShortsRender(item))
  const groups: FormatGroup[] = []
  if (shorts.length > 0) {
    groups.push({
      key: 'shorts',
      label: 'Shorts (vertical)',
      hint: 'Vista del canal de YouTube · proporción 2:3',
      items: shorts,
      days: groupByDay(shorts),
    })
  }
  if (videos.length > 0) {
    groups.push({
      key: 'video',
      label: 'Video normal',
      hint: 'Formato horizontal o video largo',
      items: videos,
      days: groupByDay(videos),
    })
  }
  return groups
})

const shortsCount = computed(() => formatGroups.value.find((g) => g.key === 'shorts')?.items.length ?? 0)
const videoCount = computed(() => formatGroups.value.find((g) => g.key === 'video')?.items.length ?? 0)

onMounted(() => {
  void loadAll()
  eventSource = openRenderEvents(handleLiveEvent)
  fallbackTimer = setInterval(() => {
    void loadAll(true)
  }, 10000)
  window.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  eventSource?.close()
  eventSource = null
  if (fallbackTimer !== null) clearInterval(fallbackTimer)
  if (refreshTimer !== null) clearTimeout(refreshTimer)
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <div class="mx-auto w-full max-w-[1680px] space-y-5">
    <div class="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
      <div>
        <h2 class="text-lg font-semibold text-zinc-100">Renders</h2>
        <p class="text-sm text-zinc-400">
          Vista compacta. Abre un video para reproducirlo completo y gestionar su miniatura.
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <div
          v-if="renders.length > 0"
          class="rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-1.5 font-mono text-[11px] text-zinc-400"
        >
          {{ shortsCount }} shorts · {{ videoCount }} video · {{ thumbnailCount }} con miniatura
        </div>
        <button
          type="button"
          class="inline-flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-900 px-3.5 py-2 text-sm font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-40"
          :disabled="isLoading"
          @click="loadAll()"
        >
          <Loader2 v-if="isLoading" class="h-4 w-4 animate-spin" />
          <RefreshCw v-else class="h-4 w-4" />
          <span>Actualizar</span>
        </button>
      </div>
    </div>

    <div v-if="activeFlows.length > 0" class="space-y-2.5">
      <div
        v-for="flow in activeFlows"
        :key="flow.id"
        class="flex flex-col gap-2 rounded-xl border border-sky-500/30 bg-sky-950/25 p-4 md:flex-row md:items-center md:justify-between"
      >
        <div class="flex items-start gap-3">
          <Loader2 class="mt-0.5 h-4 w-4 shrink-0 animate-spin text-sky-400" />
          <div class="space-y-0.5">
            <p class="text-sm font-medium text-sky-100">
              Compilando / renderizando video:
              <span class="font-semibold text-white">{{ formatSourceLabel(flow.source_url) }}</span>
            </p>
            <p class="text-xs text-sky-200/80">{{ progressLabel(flow.id) ?? flow.current_message }}</p>
            <div v-if="progressLabel(flow.id)" class="mt-1.5 h-1.5 w-56 overflow-hidden rounded-full bg-sky-950/80">
              <div
                class="h-full rounded-full bg-sky-400 transition-[width] duration-300"
                :style="{ width: progressWidth(flow.id) }"
              />
            </div>
          </div>
        </div>
        <div class="flex items-center gap-2 text-xs font-mono text-sky-300">
          <span class="rounded-md border border-sky-500/30 bg-sky-950/60 px-2.5 py-1">
            {{ flow.rendered_clips }} / {{ flow.max_clips }} clips listos
          </span>
          <span class="rounded-md border border-zinc-800 bg-zinc-950/70 px-2 py-1 text-zinc-400">
            {{ flow.platform }}
          </span>
        </div>
      </div>
    </div>

    <p v-if="errorMessage" class="rounded-lg border border-rose-500/30 bg-rose-950/30 p-3 text-xs text-rose-200">
      {{ errorMessage }}
    </p>

    <div
      v-else-if="!isLoading && renders.length === 0 && activeFlows.length === 0"
      class="space-y-3 rounded-2xl border border-dashed border-zinc-800 bg-zinc-900/30 p-12 text-center"
    >
      <div
        class="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-zinc-800 bg-zinc-950 text-zinc-400"
      >
        <Film class="h-5 w-5" />
      </div>
      <h3 class="text-sm font-semibold text-zinc-200">Aún no hay videos renderizados</h3>
      <p class="mx-auto max-w-md text-xs text-zinc-400">
        Inicia un flujo desde la pestaña Flujo. Cuando termine, aquí podrás abrirlo y crear su miniatura.
      </p>
    </div>

    <div v-else-if="formatGroups.length > 0" class="space-y-8">
      <section v-for="format in formatGroups" :key="format.key" class="space-y-4">
        <div class="flex flex-wrap items-end justify-between gap-2 border-b border-zinc-800 pb-2">
          <div>
            <h3 class="text-sm font-semibold text-zinc-100">{{ format.label }}</h3>
            <p class="text-[11px] text-zinc-500">{{ format.hint }}</p>
          </div>
          <span class="font-mono text-[11px] text-zinc-500">
            {{ format.items.length }} {{ format.items.length === 1 ? 'video' : 'videos' }}
          </span>
        </div>

        <div v-for="group in format.days" :key="`${format.key}-${group.dayKey}`" class="space-y-2">
          <div class="flex items-center justify-between">
            <h4 class="text-[11px] font-semibold uppercase tracking-wider text-zinc-400">{{ group.label }}</h4>
            <span class="font-mono text-[10px] text-zinc-600">
              {{ group.items.length }} {{ group.items.length === 1 ? 'video' : 'videos' }}
            </span>
          </div>

          <div
            class="grid gap-3"
            :class="
              format.key === 'shorts'
                ? 'grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6 2xl:grid-cols-7'
                : 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4'
            "
          >
            <article
              v-for="render in group.items"
              :key="`${render.run_id}-${render.id}`"
              class="group overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900/60 transition-colors hover:border-zinc-700"
              :class="format.key === 'shorts' ? 'mx-auto w-full max-w-[200px]' : ''"
            >
              <button type="button" class="relative block w-full text-left" @click="openDetail(render)">
                <div
                  class="relative w-full overflow-hidden bg-black"
                  :class="format.key === 'shorts' ? 'aspect-[2/3]' : 'aspect-video'"
                >
                  <img
                    v-if="render.thumbnail_url"
                    :src="mediaUrl(render.thumbnail_url)"
                    :alt="render.title"
                    class="absolute inset-0 h-full w-full object-cover"
                  />
                  <video
                    v-else
                    class="pointer-events-none absolute inset-0 h-full w-full"
                    :class="format.key === 'shorts' ? 'object-cover' : 'object-contain'"
                    muted
                    playsinline
                    preload="metadata"
                    :src="mediaUrl(render.url)"
                  />
                  <span
                    class="absolute inset-0 flex items-center justify-center bg-black/0 opacity-0 transition-all group-hover:bg-black/40 group-hover:opacity-100"
                  >
                    <span
                      class="inline-flex items-center gap-1 rounded-full border border-zinc-700 bg-zinc-950/90 px-2.5 py-1 text-[10px] font-medium text-zinc-100"
                    >
                      <Maximize2 class="h-3 w-3" />
                      Ver
                    </span>
                  </span>
                  <span
                    class="absolute left-1.5 top-1.5 rounded border px-1 py-0.5 text-[8px] font-semibold uppercase"
                    :class="
                      format.key === 'shorts'
                        ? 'border-rose-500/40 bg-rose-950/80 text-rose-300'
                        : 'border-sky-500/40 bg-sky-950/80 text-sky-300'
                    "
                  >
                    {{ format.key === 'shorts' ? 'Shorts' : render.kind === 'long_form' ? 'Largo' : 'Video' }}
                  </span>
                  <span
                    class="absolute right-1.5 top-1.5 inline-flex items-center gap-0.5 rounded border px-1 py-0.5 text-[8px] font-semibold uppercase"
                    :class="
                      render.thumbnail_url
                        ? 'border-emerald-500/40 bg-emerald-950/80 text-emerald-300'
                        : 'border-zinc-700 bg-zinc-950/80 text-zinc-400'
                    "
                  >
                    <ImageIcon class="h-2.5 w-2.5" />
                    {{ render.thumbnail_url ? 'Mini' : 'No' }}
                  </span>
                </div>
              </button>

              <div
                class="flex flex-col gap-1.5"
                :class="format.key === 'shorts' ? 'p-2' : 'p-2.5'"
              >
                <div class="min-w-0">
                  <h4
                    class="font-semibold text-zinc-100"
                    :class="format.key === 'shorts' ? 'line-clamp-2 text-[11px] leading-snug' : 'truncate text-xs'"
                    :title="render.title"
                  >
                    {{ render.title }}
                  </h4>
                  <p class="mt-0.5 truncate font-mono text-[9px] text-zinc-500">
                    {{ formatSeconds(render.start_sec) }}–{{ formatSeconds(render.end_sec) }} ·
                    {{ formatSize(render.size_bytes) }}
                  </p>
                </div>
                <div class="flex items-center gap-1">
                  <button
                    type="button"
                    class="inline-flex flex-1 items-center justify-center rounded-md border border-zinc-800 bg-zinc-950 px-2 py-1 text-[10px] font-medium text-zinc-200 hover:border-emerald-500/50 hover:text-emerald-300"
                    @click="openDetail(render)"
                  >
                    Abrir
                  </button>
                  <a
                    v-if="isYouTubePublished(render) && render.youtube_url"
                    :href="render.youtube_url"
                    target="_blank"
                    rel="noopener"
                    class="inline-flex flex-1 items-center justify-center gap-1 rounded-md border border-emerald-500/40 bg-emerald-950/40 px-2 py-1 text-[10px] font-medium text-emerald-300 hover:bg-emerald-950/70"
                    title="Ver en YouTube"
                  >
                    <CheckCircle2 class="h-3 w-3 shrink-0" />
                    Publicado
                    <ExternalLink class="h-2.5 w-2.5 shrink-0 opacity-70" />
                  </a>
                  <span
                    v-else-if="isYouTubePublished(render)"
                    class="inline-flex flex-1 items-center justify-center gap-1 rounded-md border border-emerald-500/40 bg-emerald-950/40 px-2 py-1 text-[10px] font-medium text-emerald-300"
                    title="Publicado en YouTube"
                  >
                    <CheckCircle2 class="h-3 w-3 shrink-0" />
                    Publicado
                  </span>
                  <button
                    v-else
                    type="button"
                    class="inline-flex flex-1 items-center justify-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-950/30 px-2 py-1 text-[10px] font-medium text-emerald-300 hover:bg-emerald-950/60"
                    title="Compartir en YouTube"
                    @click="shareRender = render"
                  >
                    <Share2 class="h-3 w-3 shrink-0" />
                    YouTube
                  </button>
                  <button
                    type="button"
                    class="inline-flex items-center justify-center rounded-md border border-rose-500/30 bg-rose-950/30 px-2 py-1 text-rose-300 hover:bg-rose-950/60 disabled:opacity-40"
                    title="Eliminar video"
                    :disabled="deletingId === render.id"
                    @click="requestDelete(render)"
                  >
                    <Loader2 v-if="deletingId === render.id" class="h-3 w-3 animate-spin" />
                    <Trash2 v-else class="h-3 w-3" />
                  </button>
                </div>
              </div>
            </article>
          </div>
        </div>
      </section>
    </div>

    <!-- Modal único: Video | Miniatura -->
    <Teleport to="body">
      <div
        v-if="detailRender"
        class="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-xs md:p-6"
        role="dialog"
        aria-modal="true"
        aria-labelledby="render-detail-title"
        @click.self="closeDetail"
      >
        <div
          class="flex max-h-[92vh] w-full flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950 shadow-2xl"
          :class="detailTab === 'thumbnail' ? 'max-w-5xl' : isShortsRender(detailRender) ? 'max-w-3xl' : 'max-w-4xl'"
        >
          <div class="flex items-start justify-between gap-3 border-b border-zinc-800 px-4 py-3">
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <h3 id="render-detail-title" class="truncate text-sm font-semibold text-zinc-100">
                  {{ detailRender.title }}
                </h3>
                <span
                  class="rounded border px-1.5 py-0.5 text-[9px] font-semibold uppercase"
                  :class="
                    isShortsRender(detailRender)
                      ? 'border-rose-500/40 bg-rose-950/50 text-rose-300'
                      : 'border-sky-500/40 bg-sky-950/50 text-sky-300'
                  "
                >
                  {{
                    isShortsRender(detailRender)
                      ? 'Shorts'
                      : detailRender.kind === 'long_form'
                        ? 'Video largo'
                        : 'Video'
                  }}
                </span>
              </div>
              <p class="mt-0.5 font-mono text-[11px] text-zinc-500">
                #{{ detailRender.id }} · {{ formatSeconds(detailRender.start_sec) }} –
                {{ formatSeconds(detailRender.end_sec) }} · {{ formatSize(detailRender.size_bytes) }} ·
                {{ formatTime(detailRender.created_at) }}
              </p>
            </div>
            <button
              type="button"
              class="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
              aria-label="Cerrar"
              @click="closeDetail"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <div class="flex items-center gap-1 border-b border-zinc-800 px-4 pt-2">
            <button
              type="button"
              class="rounded-t-md px-3 py-2 text-xs font-medium transition-colors"
              :class="
                detailTab === 'video'
                  ? 'border-b-2 border-emerald-400 text-emerald-300'
                  : 'text-zinc-500 hover:text-zinc-300'
              "
              @click="detailTab = 'video'"
            >
              Video
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-t-md px-3 py-2 text-xs font-medium transition-colors"
              :class="
                detailTab === 'thumbnail'
                  ? 'border-b-2 border-emerald-400 text-emerald-300'
                  : 'text-zinc-500 hover:text-zinc-300'
              "
              @click="detailTab = 'thumbnail'"
            >
              <Sparkles class="h-3 w-3" />
              Miniatura
              <span
                class="rounded px-1 py-0.5 text-[9px] font-semibold uppercase"
                :class="
                  detailRender.thumbnail_url
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-zinc-900 text-zinc-500'
                "
              >
                {{ detailRender.thumbnail_url ? 'Lista' : 'Pendiente' }}
              </span>
            </button>
          </div>

          <div v-if="detailTab === 'video'" class="flex-1 overflow-y-auto p-4">
            <div
              class="mx-auto w-full space-y-3"
              :class="
                isShortsRender(detailRender) && detailRender.thumbnail_url
                  ? 'max-w-3xl'
                  : isShortsRender(detailRender)
                    ? 'max-w-[280px]'
                    : 'max-w-3xl'
              "
            >
              <div
                class="gap-4"
                :class="
                  isShortsRender(detailRender) && detailRender.thumbnail_url
                    ? 'grid items-start md:grid-cols-[220px_minmax(0,280px)] md:justify-center'
                    : ''
                "
              >
                <div
                  v-if="isShortsRender(detailRender) && detailRender.thumbnail_url"
                  class="mx-auto w-full max-w-[220px] space-y-2"
                >
                  <p class="text-center text-[11px] text-zinc-400">Así se ve en el canal de YouTube</p>
                  <div class="aspect-[2/3] w-full overflow-hidden rounded-xl border border-zinc-800 bg-black">
                    <img
                      :src="mediaUrl(detailRender.thumbnail_url)"
                      :alt="`Miniatura de ${detailRender.title}`"
                      class="h-full w-full object-cover object-center"
                    />
                  </div>
                </div>
                <div class="space-y-2">
                  <p
                    v-if="isShortsRender(detailRender)"
                    class="text-center text-[11px] text-zinc-400"
                  >
                    Video del Short
                  </p>
                  <video
                    class="mx-auto w-full rounded-lg border border-zinc-800 bg-black object-contain"
                    :class="isShortsRender(detailRender) ? 'aspect-[9/16] max-h-[70vh] max-w-[280px]' : 'aspect-video'"
                    controls
                    playsinline
                    preload="metadata"
                    :poster="
                      isShortsRender(detailRender)
                        ? undefined
                        : mediaUrl(detailRender.thumbnail_url) || undefined
                    "
                    :src="mediaUrl(detailRender.url)"
                  />
                </div>
              </div>
              <div class="flex flex-wrap gap-1.5">
                <a
                  :href="downloadHref(detailRender.url)"
                  :download="`${detailRender.title}.mp4`"
                  :target="detailRender.url.startsWith('/') ? undefined : '_blank'"
                  :rel="detailRender.url.startsWith('/') ? undefined : 'noopener'"
                  class="inline-flex items-center gap-1.5 rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-[11px] font-medium text-zinc-200 hover:bg-zinc-800"
                >
                  <Download class="h-3.5 w-3.5" />
                  Descargar video
                </a>
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-950/30 px-2.5 py-1.5 text-[11px] font-medium text-emerald-300 hover:bg-emerald-950/60"
                  @click="detailTab = 'thumbnail'"
                >
                  <Sparkles class="h-3.5 w-3.5" />
                  {{ detailRender.thumbnail_url ? 'Editar miniatura' : 'Crear miniatura' }}
                </button>
                <button
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-md border border-rose-500/30 bg-rose-950/30 px-2.5 py-1.5 text-[11px] font-medium text-rose-300 hover:bg-rose-950/60 disabled:opacity-40"
                  :disabled="deletingId === detailRender.id"
                  @click="requestDelete(detailRender)"
                >
                  <Loader2 v-if="deletingId === detailRender.id" class="h-3.5 w-3.5 animate-spin" />
                  <Trash2 v-else class="h-3.5 w-3.5" />
                  Eliminar
                </button>
              </div>
            </div>
          </div>

          <div v-else class="flex-1 overflow-y-auto p-4">
            <ThumbnailStudioModal
              :render="detailRender"
              @updated="handleThumbnailUpdated"
              @deleted="handleThumbnailDeleted"
            />
          </div>
        </div>
      </div>
    </Teleport>

    <ShareYouTubeModal
      :render="shareRender"
      @close="shareRender = null"
      @published="handleYouTubePublished"
    />

    <Teleport to="body">
      <div
        v-if="pendingDelete"
        class="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-render-title"
        @click.self="cancelDelete"
      >
        <div class="w-full max-w-md rounded-2xl border border-zinc-800 bg-zinc-950 p-5 shadow-2xl">
          <div class="flex items-start justify-between gap-3">
            <div class="flex items-center gap-3">
              <div
                class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-rose-500/30 bg-rose-950/40 text-rose-400"
              >
                <AlertTriangle class="h-5 w-5" />
              </div>
              <div>
                <h3 id="delete-render-title" class="text-sm font-semibold text-zinc-100">
                  Eliminar video permanentemente
                </h3>
                <p class="text-xs text-zinc-400">También se borrará su miniatura, si tiene una.</p>
              </div>
            </div>
            <button
              type="button"
              class="rounded-lg p-1 text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200 disabled:opacity-40"
              :disabled="deletingId !== null"
              aria-label="Cerrar"
              @click="cancelDelete"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <p class="mt-4 text-xs leading-relaxed text-zinc-300">
            ¿Seguro que deseas eliminar
            <span class="font-semibold text-zinc-100">"{{ pendingDelete.title }}"</span>
            <span class="font-mono text-zinc-500">(#{{ pendingDelete.id }})</span>? Se borrará el video y su miniatura.
          </p>

          <div class="mt-5 flex items-center justify-end gap-2">
            <button
              type="button"
              class="rounded-lg border border-zinc-800 bg-zinc-900 px-3.5 py-2 text-xs font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-40"
              :disabled="deletingId !== null"
              @click="cancelDelete"
            >
              Cancelar
            </button>
            <button
              type="button"
              class="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/50 bg-rose-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-rose-500 disabled:opacity-40"
              :disabled="deletingId !== null"
              @click="confirmDelete"
            >
              <Loader2 v-if="deletingId !== null" class="h-3.5 w-3.5 animate-spin" />
              <Trash2 v-else class="h-3.5 w-3.5" />
              <span>{{ deletingId !== null ? 'Eliminando...' : 'Sí, eliminar' }}</span>
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>
