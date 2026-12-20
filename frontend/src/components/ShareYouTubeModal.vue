<script setup lang="ts">
import { ExternalLink, Loader2, Sparkles, Upload, X } from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { ApiError, withAuthToken } from '@/services/api'
import { listSocialAccounts } from '@/services/social'
import {
  isYouTubePublished,
  markRenderYouTubePublished,
  shareRenderToYouTube,
  suggestYouTubeShare,
} from '@/services/youtubeShare'
import type { RenderItem } from '@/types/flow'
import type { SocialAccount } from '@/types/social'
import type { PrivacyStatus, ShareFormat, YouTubeShareResult } from '@/types/youtubeShare'

const props = defineProps<{
  render: RenderItem | null
}>()

const emit = defineEmits<{
  close: []
  published: [render: RenderItem]
}>()

const accounts = ref<SocialAccount[]>([])
const accountId = ref<number | null>(null)
const shareFormat = ref<ShareFormat>('video')
const privacy = ref<PrivacyStatus>('private')
const title = ref('')
const description = ref('')
const tagsText = ref('')
const isLoadingAccounts = ref(false)
const isSuggesting = ref(false)
const isSharing = ref(false)
const isMarking = ref(false)
const errorMessage = ref<string | null>(null)
const result = ref<YouTubeShareResult | null>(null)

const youtubeAccount = computed(
  () => accounts.value.find((item) => item.provider === 'youtube') ?? null,
)
const youtubeReady = computed(() => youtubeAccount.value?.status === 'connected')
const alreadyPublished = computed(() => (props.render ? isYouTubePublished(props.render) : false))
const canPublish = computed(
  () =>
    youtubeReady.value &&
    !isSharing.value &&
    !isMarking.value &&
    !isSuggesting.value &&
    Boolean(title.value.trim()) &&
    Boolean(description.value.trim()) &&
    !result.value &&
    !alreadyPublished.value,
)

const durationSec = computed(() => {
  if (!props.render) return 0
  return Math.max(0, props.render.end_sec - props.render.start_sec)
})

const durationLabel = computed(() => formatDuration(durationSec.value))

const isShortsPreview = computed(() => shareFormat.value === 'shorts')

/** YouTube Shorts: vertical/cuadrado y ≤ 3 minutos (180 s). */
const SHORTS_MAX_SEC = 180

const shortsTooLong = computed(
  () => shareFormat.value === 'shorts' && durationSec.value > SHORTS_MAX_SEC,
)

const thumbSrc = computed(() => {
  const url = props.render?.thumbnail_url
  if (!url) return ''
  return url.startsWith('/') ? withAuthToken(url) : url
})

function formatDuration(totalSec: number): string {
  const sec = Math.max(0, Math.round(totalSec))
  const hours = Math.floor(sec / 3600)
  const minutes = Math.floor((sec % 3600) / 60)
  const seconds = sec % 60
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
  }
  return `${minutes}:${String(seconds).padStart(2, '0')}`
}

function defaultFormat(item: RenderItem): ShareFormat {
  const duration = item.end_sec - item.start_sec
  // YouTube Shorts: vertical/cuadrado y ≤ 3 minutos.
  if (duration > SHORTS_MAX_SEC) return 'video'
  if (item.platform === 'youtube_shorts') return 'shorts'
  if (item.platform === 'tiktok' || item.platform === 'instagram_reels') return 'shorts'
  if (item.kind === 'clip' && duration <= 60) return 'shorts'
  return 'video'
}

function parseTags(raw: string): string[] {
  return raw
    .split(/[,\n]+/)
    .map((tag) => tag.trim().replace(/^#/, ''))
    .filter(Boolean)
    .slice(0, 15)
}

async function loadAccounts(): Promise<void> {
  isLoadingAccounts.value = true
  errorMessage.value = null
  try {
    accounts.value = await listSocialAccounts()
    const yt = accounts.value.find((item) => item.provider === 'youtube')
    accountId.value = yt?.id ?? null
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudieron cargar las cuentas'
  } finally {
    isLoadingAccounts.value = false
  }
}

async function generateSeo(): Promise<void> {
  if (!props.render || isSuggesting.value) return
  isSuggesting.value = true
  errorMessage.value = null
  try {
    const draft = await suggestYouTubeShare(props.render.id, shareFormat.value)
    title.value = draft.title
    description.value = draft.description
    tagsText.value = draft.tags.join(', ')
    shareFormat.value = draft.suggested_format
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo generar el SEO'
  } finally {
    isSuggesting.value = false
  }
}

async function publish(): Promise<void> {
  if (!props.render || accountId.value === null || !canPublish.value) return
  isSharing.value = true
  errorMessage.value = null
  result.value = null
  try {
    result.value = await shareRenderToYouTube(props.render.id, {
      account_id: accountId.value,
      format: shareFormat.value,
      title: title.value.trim(),
      description: description.value.trim(),
      tags: parseTags(tagsText.value),
      privacy_status: privacy.value,
    })
    emit('published', {
      ...props.render,
      youtube_video_id: result.value.video_id,
      youtube_url: result.value.watch_url,
      youtube_published_at: new Date().toISOString(),
    })
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo publicar en YouTube'
  } finally {
    isSharing.value = false
  }
}

async function markAlreadyPublished(): Promise<void> {
  if (!props.render || isMarking.value || isSharing.value) return
  isMarking.value = true
  errorMessage.value = null
  try {
    const updated = await markRenderYouTubePublished(props.render.id, {
      watch_url: result.value?.watch_url ?? null,
      video_id: result.value?.video_id ?? null,
    })
    emit('published', updated)
  } catch (error) {
    errorMessage.value =
      error instanceof ApiError ? error.message : 'No se pudo marcar como publicado'
  } finally {
    isMarking.value = false
  }
}

watch(
  () => props.render,
  async (item) => {
    result.value = null
    errorMessage.value = null
    title.value = item?.title ?? ''
    description.value = ''
    tagsText.value = ''
    privacy.value = 'private'
    if (item) {
      shareFormat.value = defaultFormat(item)
      await loadAccounts()
      if (youtubeReady.value) {
        await generateSeo()
      }
    }
  },
  { immediate: true },
)
</script>

<template>
  <Teleport to="body">
    <div
      v-if="render"
      class="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-xs md:p-6"
      role="dialog"
      aria-modal="true"
      @click.self="emit('close')"
    >
      <div
        class="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950 shadow-2xl"
      >
        <div class="flex items-center justify-between gap-3 border-b border-zinc-800 px-5 py-3.5">
          <div class="min-w-0">
            <h2 class="truncate text-sm font-semibold text-zinc-100">Compartir en YouTube</h2>
            <p class="truncate text-[11px] text-zinc-500">{{ render.title }}</p>
          </div>
          <button
            type="button"
            class="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            aria-label="Cerrar"
            @click="emit('close')"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="space-y-4 overflow-y-auto p-5">
          <p
            v-if="errorMessage"
            class="rounded-lg border border-rose-500/30 bg-rose-950/40 px-3 py-2 text-xs text-rose-200"
          >
            {{ errorMessage }}
          </p>

          <div
            v-if="result"
            class="rounded-lg border border-emerald-500/30 bg-emerald-950/30 px-3 py-3 text-xs text-emerald-100"
          >
            <p class="font-semibold text-emerald-200">Publicado en YouTube</p>
            <a
              :href="result.watch_url"
              target="_blank"
              rel="noopener"
              class="mt-1 inline-flex items-center gap-1 text-emerald-300 hover:text-emerald-200"
            >
              Ver video
              <ExternalLink class="h-3 w-3" />
            </a>
            <p v-if="result.thumbnail_uploaded" class="mt-1 text-emerald-100/70">
              Miniatura personalizada aplicada.
            </p>
            <p v-else class="mt-1 text-amber-100/90">
              El video se subió, pero la miniatura no.
              {{
                result.thumbnail_error
                  || 'En Shorts YouTube solo la aplica tras procesar el video; también puede exigir canal verificado.'
              }}
            </p>
          </div>

          <div v-if="isLoadingAccounts" class="flex items-center gap-2 text-xs text-zinc-400">
            <Loader2 class="h-4 w-4 animate-spin" />
            Cargando cuentas...
          </div>

          <div
            v-else-if="!youtubeAccount"
            class="rounded-xl border border-amber-500/30 bg-amber-950/20 p-4 text-xs text-amber-100"
          >
            <p class="font-semibold text-amber-200">No hay cuenta de YouTube vinculada</p>
            <p class="mt-1 text-amber-100/80">Conéctala primero en Redes para poder publicar.</p>
            <RouterLink
              to="/redes"
              class="mt-3 inline-flex rounded-lg bg-emerald-500 px-3 py-1.5 text-[11px] font-semibold text-zinc-950 hover:bg-emerald-400"
              @click="emit('close')"
            >
              Ir a Redes
            </RouterLink>
          </div>

          <div
            v-else-if="!youtubeReady"
            class="rounded-xl border border-amber-500/30 bg-amber-950/20 p-4 text-xs text-amber-100"
          >
            <p class="font-semibold text-amber-200">El acceso a YouTube expiró</p>
            <p class="mt-1 text-amber-100/80">
              El canal {{ youtubeAccount.display_name || youtubeAccount.handle }} sigue guardado, pero Google ya no acepta el permiso. Vuelve a conectarlo en Redes.
            </p>
            <RouterLink
              to="/redes"
              class="mt-3 inline-flex rounded-lg bg-emerald-500 px-3 py-1.5 text-[11px] font-semibold text-zinc-950 hover:bg-emerald-400"
              @click="emit('close')"
            >
              Reconectar en Redes
            </RouterLink>
          </div>

          <template v-else-if="youtubeReady">
            <div
              class="grid gap-4"
              :class="isShortsPreview ? 'md:grid-cols-[120px_1fr]' : 'md:grid-cols-[160px_1fr]'"
            >
              <div class="space-y-2">
                <p class="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">Miniatura</p>
                <div
                  class="mx-auto flex w-full items-center justify-center overflow-hidden rounded-lg border border-zinc-800 bg-zinc-900"
                  :class="isShortsPreview ? 'aspect-[2/3] max-w-[120px]' : 'aspect-video'"
                >
                  <img
                    v-if="thumbSrc"
                    :src="thumbSrc"
                    alt="Miniatura"
                    class="h-full w-full"
                    :class="isShortsPreview ? 'object-cover object-center' : 'object-contain'"
                  />
                  <span v-else class="px-2 text-center text-[10px] text-zinc-600">Sin miniatura</span>
                </div>
                <p class="text-[10px] text-zinc-500">
                  Canal: {{ youtubeAccount.display_name || youtubeAccount.handle }}
                </p>
                <p class="text-[10px] text-zinc-500">Duración {{ durationLabel }}</p>
                <p
                  class="text-[10px] font-medium"
                  :class="alreadyPublished ? 'text-emerald-300' : 'text-amber-200'"
                >
                  {{ alreadyPublished ? 'Publicado' : 'Sin publicar' }}
                </p>
              </div>

              <div class="space-y-3">
                <p
                  v-if="isSuggesting"
                  class="rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-[11px] text-zinc-300"
                >
                  Generando título, descripción y etiquetas…
                </p>
                <div class="flex flex-wrap gap-2">
                  <button
                    type="button"
                    class="rounded-lg px-3 py-1.5 text-[11px] font-semibold"
                    :class="
                      shareFormat === 'shorts'
                        ? 'bg-emerald-500 text-zinc-950'
                        : 'border border-zinc-700 bg-zinc-900 text-zinc-300'
                    "
                    @click="shareFormat = 'shorts'"
                  >
                    Shorts
                  </button>
                  <button
                    type="button"
                    class="rounded-lg px-3 py-1.5 text-[11px] font-semibold"
                    :class="
                      shareFormat === 'video'
                        ? 'bg-emerald-500 text-zinc-950'
                        : 'border border-zinc-700 bg-zinc-900 text-zinc-300'
                    "
                    @click="shareFormat = 'video'"
                  >
                    Video normal
                  </button>
                  <button
                    type="button"
                    class="ml-auto inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-1.5 text-[11px] font-medium text-zinc-200 hover:bg-zinc-800 disabled:opacity-40"
                    :disabled="isSuggesting"
                    @click="generateSeo"
                  >
                    <Loader2 v-if="isSuggesting" class="h-3.5 w-3.5 animate-spin" />
                    <Sparkles v-else class="h-3.5 w-3.5" />
                    Generar con IA
                  </button>
                </div>

                <p
                  v-if="shortsTooLong"
                  class="rounded-lg border border-amber-500/30 bg-amber-950/30 px-3 py-2 text-[11px] leading-relaxed text-amber-100"
                >
                  Este clip dura <span class="font-semibold">{{ durationLabel }}</span>. YouTube Shorts
                  admite máximo <span class="font-semibold">3:00</span>. Aunque pongas #Shorts, lo
                  clasificará como video normal. Usa un clip ≤ 3 min o publícalo como video.
                </p>

                <label class="block space-y-1">
                  <span class="text-[11px] font-medium text-zinc-300">Privacidad</span>
                  <select
                    v-model="privacy"
                    class="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 outline-none focus:ring-2 focus:ring-emerald-500/40"
                  >
                    <option value="private">Privado</option>
                    <option value="unlisted">No listado</option>
                    <option value="public">Público</option>
                  </select>
                </label>

                <label class="block space-y-1">
                  <span class="text-[11px] font-medium text-zinc-300">Título</span>
                  <input
                    v-model="title"
                    type="text"
                    maxlength="100"
                    class="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 outline-none focus:ring-2 focus:ring-emerald-500/40"
                    :disabled="isSuggesting"
                  />
                </label>

                <label class="block space-y-1">
                  <span class="text-[11px] font-medium text-zinc-300">Descripción</span>
                  <textarea
                    v-model="description"
                    rows="8"
                    maxlength="5000"
                    class="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:opacity-70"
                    :placeholder="isSuggesting ? 'Generando descripción…' : 'Descripción del video'"
                    :disabled="isSuggesting"
                  />
                </label>

                <label class="block space-y-1">
                  <span class="text-[11px] font-medium text-zinc-300">Etiquetas (separadas por coma)</span>
                  <input
                    v-model="tagsText"
                    type="text"
                    class="w-full rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 outline-none focus:ring-2 focus:ring-emerald-500/40 disabled:opacity-70"
                    :placeholder="isSuggesting ? 'Generando etiquetas…' : 'curso, tutorial, php...'"
                    :disabled="isSuggesting"
                  />
                </label>
              </div>
            </div>
          </template>
        </div>

        <div
          v-if="youtubeAccount"
          class="flex flex-wrap items-center justify-end gap-2 border-t border-zinc-800 px-5 py-3"
        >
          <button
            type="button"
            class="rounded-lg border border-zinc-700 px-3 py-2 text-xs text-zinc-300 hover:bg-zinc-900"
            @click="emit('close')"
          >
            Cerrar
          </button>
          <button
            v-if="youtubeReady && render && !alreadyPublished && !result"
            type="button"
            class="rounded-lg border border-zinc-600 px-3 py-2 text-xs text-zinc-300 hover:bg-zinc-900 disabled:opacity-40"
            :disabled="isMarking || isSharing || isSuggesting"
            title="Úsalo solo si este video ya está en tu canal y no quieres volver a subirlo"
            @click="markAlreadyPublished"
          >
            <Loader2 v-if="isMarking" class="mr-1 inline h-3.5 w-3.5 animate-spin" />
            Marcar como publicado
          </button>
          <button
            v-if="youtubeReady"
            type="button"
            class="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-40"
            :disabled="!canPublish"
            @click="publish"
          >
            <Loader2 v-if="isSharing || isSuggesting" class="h-3.5 w-3.5 animate-spin" />
            <Upload v-else class="h-3.5 w-3.5" />
            {{ isSharing ? 'Subiendo...' : isSuggesting ? 'Preparando...' : 'Publicar' }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>
