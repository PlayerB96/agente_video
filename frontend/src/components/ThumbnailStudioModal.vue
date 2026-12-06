<script setup lang="ts">
import {
  Download,
  Image as ImageIcon,
  Layers,
  Loader2,
  Scissors,
  Sparkles,
  Trash2,
  Upload,
  Video,
  X,
} from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { ApiError, withAuthToken } from '@/services/api'
import {
  deleteRenderThumbnail,
  generateRenderThumbnail,
  suggestRenderThumbnailTexts,
} from '@/services/thumbnails'
import type { IllustrationPosition, RenderItem, ThumbnailTemplate } from '@/types/flow'

const props = defineProps<{
  render: RenderItem | null
}>()

const emit = defineEmits<{
  close: []
  updated: [render: RenderItem]
  deleted: [renderId: number]
}>()

interface TemplateOption {
  key: ThumbnailTemplate
  label: string
  hint: string
}

const TEMPLATE_OPTIONS: TemplateOption[] = [
  { key: 'split_highlight', label: 'Impacto dividido', hint: 'Titular a la izquierda + sujeto recortado a la derecha' },
  { key: 'alert_banner', label: 'Alerta / Impacto', hint: 'Bloque rojo de alto contraste + espacio para ilustración' },
  { key: 'clean_center', label: 'Foco central', hint: 'Sujeto recortado centrado con brillo de marca' },
  { key: 'frame_classic', label: 'Fotograma clásico', hint: 'Fotograma completo del video con viñeta oscura' },
]

const POSITION_OPTIONS: { key: IllustrationPosition; label: string }[] = [
  { key: 'bottom_left', label: 'Abajo izquierda' },
  { key: 'top_left', label: 'Arriba izquierda' },
  { key: 'center_left', label: 'Centro izquierda' },
  { key: 'top_right', label: 'Arriba derecha' },
  { key: 'bottom_right', label: 'Abajo derecha' },
]

const ACCENT_SWATCHES = ['#FACC15', '#EF4444', '#10B981', '#38BDF8', '#F97316']

const template = ref<ThumbnailTemplate>('split_highlight')
const headline = ref('')
const subjectMode = ref<'frame' | 'upload'>('frame')
const timestampSec = ref(1.0)
const videoDuration = ref(10.0)
const removeBg = ref(true)
const showLogo = ref(true)
const accentColor = ref('#FACC15')
const illustrationPosition = ref<IllustrationPosition>('bottom_left')
const illustrationScalePct = ref(24)

const subjectFile = ref<File | null>(null)
const subjectPreviewUrl = ref<string | null>(null)
const illustrationFile = ref<File | null>(null)
const illustrationPreviewUrl = ref<string | null>(null)

const previewVideoRef = ref<HTMLVideoElement | null>(null)
const suggestions = ref<string[]>([])
const isSuggesting = ref(false)
const isGenerating = ref(false)
const isDeleting = ref(false)
const errorMessage = ref<string | null>(null)
const currentThumbUrl = ref<string | null>(null)

const isFrameClassic = computed(() => template.value === 'frame_classic')
const canGenerate = computed(() => !isGenerating.value && headline.value.trim().length > 0)

function clearLocalPreviews(): void {
  if (subjectPreviewUrl.value) {
    URL.revokeObjectURL(subjectPreviewUrl.value)
    subjectPreviewUrl.value = null
  }
  if (illustrationPreviewUrl.value) {
    URL.revokeObjectURL(illustrationPreviewUrl.value)
    illustrationPreviewUrl.value = null
  }
}

watch(
  () => props.render,
  (item) => {
    clearLocalPreviews()
    subjectFile.value = null
    illustrationFile.value = null
    suggestions.value = []
    errorMessage.value = null
    if (!item) return

    const duration = Math.max(1, item.end_sec - item.start_sec)
    videoDuration.value = Math.round(duration * 10) / 10
    currentThumbUrl.value = item.thumbnail_url

    const cfg = item.thumbnail_config
    template.value = cfg?.template ?? 'split_highlight'
    headline.value = cfg?.headline ?? item.title.toUpperCase().slice(0, 48)
    timestampSec.value = Math.min(videoDuration.value, cfg?.timestamp_sec ?? Math.min(2, duration / 2))
    removeBg.value = cfg?.remove_bg ?? true
    showLogo.value = cfg?.show_logo ?? true
    illustrationPosition.value = cfg?.illustration_position ?? 'bottom_left'
    illustrationScalePct.value = cfg?.illustration_scale_pct ?? 24
    accentColor.value = cfg?.accent_color ?? (template.value === 'alert_banner' ? '#EF4444' : '#FACC15')
    subjectMode.value = 'frame'
  },
  { immediate: true },
)

function handleVideoMetadata(): void {
  const el = previewVideoRef.value
  if (!el || !Number.isFinite(el.duration) || el.duration <= 0) return
  videoDuration.value = Math.max(0.5, Math.round(el.duration * 10) / 10)
  if (timestampSec.value > videoDuration.value) {
    timestampSec.value = Math.max(0, Math.round((videoDuration.value / 2) * 10) / 10)
  }
  el.currentTime = timestampSec.value
}

function seekVideoFrame(): void {
  const el = previewVideoRef.value
  if (el) {
    el.currentTime = timestampSec.value
  }
}

function handleSubjectFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (subjectPreviewUrl.value) URL.revokeObjectURL(subjectPreviewUrl.value)
  subjectFile.value = file
  subjectPreviewUrl.value = file ? URL.createObjectURL(file) : null
}

function handleIllustrationFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0] ?? null
  if (illustrationPreviewUrl.value) URL.revokeObjectURL(illustrationPreviewUrl.value)
  illustrationFile.value = file
  illustrationPreviewUrl.value = file ? URL.createObjectURL(file) : null
}

function clearIllustration(): void {
  if (illustrationPreviewUrl.value) URL.revokeObjectURL(illustrationPreviewUrl.value)
  illustrationFile.value = null
  illustrationPreviewUrl.value = null
}

function selectTemplate(key: ThumbnailTemplate): void {
  template.value = key
  if (key === 'alert_banner' && accentColor.value === '#FACC15') {
    accentColor.value = '#EF4444'
  } else if (key === 'split_highlight' && accentColor.value === '#EF4444') {
    accentColor.value = '#FACC15'
  }
}

async function requestSuggestions(): Promise<void> {
  if (!props.render || isSuggesting.value) return
  isSuggesting.value = true
  errorMessage.value = null
  try {
    const res = await suggestRenderThumbnailTexts(props.render.id)
    suggestions.value = res.suggestions
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudieron sugerir titulares con IA'
  } finally {
    isSuggesting.value = false
  }
}

async function handleGenerate(): Promise<void> {
  if (!props.render || !canGenerate.value) return
  if (subjectMode.value === 'upload' && !subjectFile.value) {
    errorMessage.value = 'Selecciona una foto propia o cambia a "Fotograma del video"'
    return
  }
  isGenerating.value = true
  errorMessage.value = null
  try {
    const updated = await generateRenderThumbnail({
      renderId: props.render.id,
      template: template.value,
      headline: headline.value.trim(),
      timestampSec: timestampSec.value,
      removeBg: removeBg.value,
      showLogo: showLogo.value,
      illustrationPosition: illustrationPosition.value,
      illustrationScalePct: illustrationScalePct.value,
      accentColor: accentColor.value,
      subjectImage: subjectMode.value === 'upload' ? subjectFile.value : null,
      illustrationImage: illustrationFile.value,
    })
    currentThumbUrl.value = updated.thumbnail_url
    emit('updated', updated)
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo generar la miniatura'
  } finally {
    isGenerating.value = false
  }
}

async function handleDelete(): Promise<void> {
  if (!props.render || isDeleting.value) return
  isDeleting.value = true
  errorMessage.value = null
  try {
    await deleteRenderThumbnail(props.render.id)
    currentThumbUrl.value = null
    emit('deleted', props.render.id)
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo eliminar la miniatura'
  } finally {
    isDeleting.value = false
  }
}

function mediaUrl(url: string | null | undefined): string {
  if (!url) return ''
  return url.startsWith('/') ? withAuthToken(url) : url
}

function downloadHref(url: string): string {
  if (!url.startsWith('/')) return url
  return withAuthToken(`${url}${url.includes('?') ? '&' : '?'}download=1`)
}
</script>

<template>
  <Teleport to="body">
    <div
      v-if="render"
      class="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-3 backdrop-blur-xs md:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="thumb-studio-title"
      @click.self="emit('close')"
    >
      <div
        class="flex max-h-[92vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950 shadow-2xl"
      >
        <div class="flex items-center justify-between gap-3 border-b border-zinc-800 px-5 py-3.5">
          <div class="min-w-0">
            <div class="flex items-center gap-2">
              <ImageIcon class="h-4 w-4 text-emerald-400" />
              <h3 id="thumb-studio-title" class="truncate text-sm font-semibold text-zinc-100">
                Estudio de miniatura · {{ render.title }}
              </h3>
              <span
                v-if="render.kind === 'long_form'"
                class="rounded border border-violet-500/40 bg-violet-950/50 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-violet-300"
              >
                Video largo
              </span>
            </div>
            <p class="text-[11px] text-zinc-400">
              Miniatura 1280×720 asociada al render #{{ render.id }}. Usa <code class="text-amber-300">*palabra*</code>
              para resaltar bloques.
            </p>
          </div>
          <button
            type="button"
            class="rounded-md p-1.5 text-zinc-400 hover:bg-zinc-900 hover:text-zinc-100"
            aria-label="Cerrar estudio"
            @click="emit('close')"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="grid flex-1 grid-cols-1 gap-5 overflow-y-auto p-5 lg:grid-cols-12">
          <!-- Controles -->
          <div class="space-y-4 lg:col-span-6">
            <div class="space-y-1.5">
              <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">1. Plantilla</span>
              <div class="grid grid-cols-2 gap-2">
                <button
                  v-for="item in TEMPLATE_OPTIONS"
                  :key="item.key"
                  type="button"
                  class="rounded-lg border p-2.5 text-left transition-colors"
                  :class="
                    template === item.key
                      ? 'border-emerald-500/70 bg-emerald-500/10 text-zinc-100'
                      : 'border-zinc-800 bg-zinc-900/60 text-zinc-300 hover:border-zinc-700'
                  "
                  @click="selectTemplate(item.key)"
                >
                  <p class="text-xs font-semibold">{{ item.label }}</p>
                  <p class="mt-0.5 text-[10px] leading-snug text-zinc-400">{{ item.hint }}</p>
                </button>
              </div>
            </div>

            <div class="space-y-1.5">
              <div class="flex items-center justify-between gap-2">
                <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">2. Titular</span>
                <button
                  type="button"
                  class="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-950/40 px-2 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-950/70 disabled:opacity-40"
                  :disabled="isSuggesting"
                  @click="requestSuggestions"
                >
                  <Loader2 v-if="isSuggesting" class="h-3 w-3 animate-spin" />
                  <Sparkles v-else class="h-3 w-3" />
                  <span>Sugerir con IA</span>
                </button>
              </div>
              <input
                v-model="headline"
                type="text"
                maxlength="90"
                placeholder="Ej. LO *PRIMERO* QUE MIRO"
                class="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500/60 focus:outline-none"
              />
              <div v-if="suggestions.length > 0" class="flex flex-wrap gap-1.5 pt-1">
                <button
                  v-for="item in suggestions"
                  :key="item"
                  type="button"
                  class="rounded-full border border-zinc-700 bg-zinc-900 px-2.5 py-1 text-[11px] text-zinc-200 hover:border-emerald-500/60 hover:text-emerald-300"
                  @click="headline = item"
                >
                  {{ item }}
                </button>
              </div>
            </div>

            <div class="space-y-2 rounded-xl border border-zinc-800 bg-zinc-900/40 p-3">
              <div class="flex items-center justify-between gap-2">
                <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">
                  3. Persona / imagen principal
                </span>
                <div class="inline-flex rounded-md border border-zinc-800 bg-zinc-950 p-0.5 text-[11px]">
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 rounded px-2 py-1"
                    :class="subjectMode === 'frame' ? 'bg-emerald-500/20 text-emerald-300' : 'text-zinc-400'"
                    @click="subjectMode = 'frame'"
                  >
                    <Video class="h-3 w-3" />
                    Fotograma
                  </button>
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 rounded px-2 py-1"
                    :class="subjectMode === 'upload' ? 'bg-emerald-500/20 text-emerald-300' : 'text-zinc-400'"
                    @click="subjectMode = 'upload'"
                  >
                    <Upload class="h-3 w-3" />
                    Foto propia
                  </button>
                </div>
              </div>

              <div v-if="subjectMode === 'frame'" class="space-y-2">
                <video
                  ref="previewVideoRef"
                  class="aspect-video w-full rounded-lg border border-zinc-800 bg-black object-contain"
                  muted
                  playsinline
                  preload="metadata"
                  :src="mediaUrl(render.url)"
                  @loadedmetadata="handleVideoMetadata"
                />
                <div class="flex items-center gap-3">
                  <input
                    v-model.number="timestampSec"
                    type="range"
                    min="0"
                    :max="videoDuration"
                    step="0.2"
                    class="flex-1 accent-emerald-500"
                    @input="seekVideoFrame"
                  />
                  <span class="w-16 text-right font-mono text-xs text-zinc-300">{{ timestampSec.toFixed(1) }}s</span>
                </div>
              </div>

              <div v-else class="space-y-2">
                <label
                  class="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-dashed border-zinc-700 bg-zinc-950 px-3 py-2 text-xs text-zinc-300 hover:border-emerald-500/60"
                >
                  <span class="truncate">{{ subjectFile ? subjectFile.name : 'Subir foto (PNG, JPG o WebP)...' }}</span>
                  <span class="rounded bg-zinc-900 px-2 py-0.5 text-[11px] text-zinc-400">Examinar</span>
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    class="sr-only"
                    @change="handleSubjectFileChange"
                  />
                </label>
                <img
                  v-if="subjectPreviewUrl"
                  :src="subjectPreviewUrl"
                  alt="Vista previa sujeto"
                  class="h-28 w-full rounded-lg border border-zinc-800 bg-zinc-950 object-contain"
                />
              </div>

              <div class="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-2">
                <label
                  class="flex cursor-pointer items-center justify-between rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs text-zinc-200"
                  :class="isFrameClassic ? 'opacity-40' : ''"
                >
                  <span class="flex items-center gap-1.5">
                    <Scissors class="h-3.5 w-3.5 text-emerald-400" />
                    Recortar fondo (Nivel 2)
                  </span>
                  <input
                    v-model="removeBg"
                    type="checkbox"
                    class="h-4 w-4 accent-emerald-500"
                    :disabled="isFrameClassic"
                  />
                </label>

                <label
                  class="flex cursor-pointer items-center justify-between rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs text-zinc-200"
                >
                  <span class="flex items-center gap-1.5">
                    <Layers class="h-3.5 w-3.5 text-emerald-400" />
                    Logo de marca
                  </span>
                  <input v-model="showLogo" type="checkbox" class="h-4 w-4 accent-emerald-500" />
                </label>
              </div>
            </div>

            <div class="space-y-2 rounded-xl border border-zinc-800 bg-zinc-900/40 p-3">
              <div class="flex items-center justify-between">
                <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">
                  4. Ilustración / icono opcional y color de resalte
                </span>
                <button
                  v-if="illustrationFile"
                  type="button"
                  class="text-[11px] text-rose-400 hover:underline"
                  @click="clearIllustration"
                >
                  Quitar ilustración
                </button>
              </div>

              <label
                class="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-dashed border-zinc-700 bg-zinc-950 px-3 py-2 text-xs text-zinc-300 hover:border-emerald-500/60"
              >
                <span class="truncate">
                  {{ illustrationFile ? illustrationFile.name : 'Subir ilustración o icono (PNG con fondo transparente)...' }}
                </span>
                <span class="rounded bg-zinc-900 px-2 py-0.5 text-[11px] text-zinc-400">Examinar</span>
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  class="sr-only"
                  @change="handleIllustrationFileChange"
                />
              </label>

              <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-500">Posición ilustración</span>
                  <select
                    v-model="illustrationPosition"
                    class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200"
                  >
                    <option v-for="pos in POSITION_OPTIONS" :key="pos.key" :value="pos.key">{{ pos.label }}</option>
                  </select>
                </label>
                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-500">
                    Tamaño ilustración ({{ illustrationScalePct }}%)
                  </span>
                  <input
                    v-model.number="illustrationScalePct"
                    type="range"
                    min="10"
                    max="48"
                    step="2"
                    class="mt-2 w-full accent-emerald-500"
                  />
                </label>
              </div>

              <div class="flex flex-wrap items-center gap-2 pt-1">
                <span class="text-[10px] uppercase tracking-wider text-zinc-500">Color de resalte:</span>
                <button
                  v-for="color in ACCENT_SWATCHES"
                  :key="color"
                  type="button"
                  class="h-5 w-5 rounded-full border-2"
                  :class="accentColor === color ? 'border-white scale-110' : 'border-zinc-700'"
                  :style="{ backgroundColor: color }"
                  :aria-label="`Usar color ${color}`"
                  @click="accentColor = color"
                />
                <input
                  v-model="accentColor"
                  type="color"
                  class="h-6 w-8 cursor-pointer rounded border border-zinc-700 bg-transparent"
                />
              </div>
            </div>
          </div>

          <!-- Resultado / Vista previa -->
          <div class="flex flex-col justify-between gap-4 lg:col-span-6">
            <div class="space-y-2.5">
              <div class="flex items-center justify-between">
                <span class="text-[11px] font-medium uppercase tracking-wider text-zinc-400">
                  Vista previa final (1280×720)
                </span>
                <span v-if="isGenerating" class="text-[11px] text-emerald-400">
                  Recortando sujeto y componiendo...
                </span>
              </div>

              <div
                class="relative flex aspect-video w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900"
              >
                <img
                  v-if="currentThumbUrl"
                  :src="mediaUrl(currentThumbUrl)"
                  :alt="`Miniatura de ${render.title}`"
                  class="h-full w-full object-contain"
                />
                <div v-else class="space-y-2 p-6 text-center text-xs text-zinc-500">
                  <ImageIcon class="mx-auto h-7 w-7 text-zinc-600" />
                  <p>Aún no has generado la miniatura para este video.</p>
                  <p class="text-[11px] text-zinc-600">
                    Ajusta la plantilla, el titular y el fotograma, y pulsa «Generar miniatura».
                  </p>
                </div>

                <div
                  v-if="isGenerating"
                  class="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/65 backdrop-blur-xs"
                >
                  <Loader2 class="h-6 w-6 animate-spin text-emerald-400" />
                  <span class="text-xs font-medium text-zinc-200">Procesando miniatura...</span>
                </div>
              </div>

              <p
                v-if="errorMessage"
                class="rounded-lg border border-rose-500/30 bg-rose-950/30 p-2.5 text-xs text-rose-200"
              >
                {{ errorMessage }}
              </p>
            </div>

            <div class="flex flex-wrap items-center justify-between gap-2 border-t border-zinc-800 pt-4">
              <div class="flex items-center gap-2">
                <a
                  v-if="currentThumbUrl"
                  :href="downloadHref(currentThumbUrl)"
                  :download="`miniatura-${render.id}.png`"
                  :target="currentThumbUrl.startsWith('/') ? undefined : '_blank'"
                  :rel="currentThumbUrl.startsWith('/') ? undefined : 'noopener'"
                  class="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 px-3 py-2 text-xs font-medium text-zinc-100 hover:bg-zinc-800"
                >
                  <Download class="h-3.5 w-3.5" />
                  Descargar PNG
                </a>

                <button
                  v-if="currentThumbUrl"
                  type="button"
                  class="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-950/30 px-3 py-2 text-xs font-medium text-rose-300 hover:bg-rose-950/60 disabled:opacity-40"
                  :disabled="isDeleting || isGenerating"
                  @click="handleDelete"
                >
                  <Loader2 v-if="isDeleting" class="h-3.5 w-3.5 animate-spin" />
                  <Trash2 v-else class="h-3.5 w-3.5" />
                  Eliminar miniatura
                </button>
              </div>

              <button
                type="button"
                class="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-40"
                :disabled="!canGenerate"
                @click="handleGenerate"
              >
                <Loader2 v-if="isGenerating" class="h-4 w-4 animate-spin" />
                <Sparkles v-else class="h-4 w-4" />
                <span>{{ currentThumbUrl ? 'Regenerar miniatura' : 'Generar miniatura' }}</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>
