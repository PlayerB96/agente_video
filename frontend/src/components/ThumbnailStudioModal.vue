<script setup lang="ts">
import {
  Download,
  Image as ImageIcon,
  Loader2,
  Sparkles,
  Trash2,
  Upload,
  Video,
} from '@lucide/vue'
import { computed, ref, watch } from 'vue'
import { ApiError, withAuthToken } from '@/services/api'
import {
  clearThumbnailDraft,
  getThumbnailDraft,
  saveThumbnailDraft,
  type SubjectMode,
} from '@/services/thumbnailDrafts'
import {
  deleteRenderThumbnail,
  generateRenderThumbnail,
  suggestRenderThumbnailTexts,
} from '@/services/thumbnails'
import type { IllustrationPosition, RenderItem, ThumbnailTemplate } from '@/types/flow'

const props = defineProps<{
  render: RenderItem
}>()

const emit = defineEmits<{
  updated: [render: RenderItem]
  deleted: [renderId: number]
}>()

const VERTICAL_PLATFORMS = new Set(['youtube_shorts', 'tiktok', 'instagram_reels'])

const TEMPLATE_OPTIONS: { key: ThumbnailTemplate; label: string; hint: string }[] = [
  { key: 'split_highlight', label: 'Cara', hint: 'Cara mirando a cámara, a pantalla completa, con texto grande.' },
  { key: 'alert_banner', label: 'Anuncio', hint: 'Tu cara y las herramientas que nombras en el video.' },
  { key: 'clean_center', label: 'Impacto', hint: 'Cara más pequeña, titular claro y un trozo del código.' },
  { key: 'frame_classic', label: 'Gráfico', hint: 'Titular, tarjeta y tu cara mirando a cámara.' },
]

const POSITION_OPTIONS: { key: IllustrationPosition; label: string }[] = [
  { key: 'bottom_left', label: 'Abajo izq.' },
  { key: 'top_left', label: 'Arriba izq.' },
  { key: 'center_left', label: 'Centro izq.' },
  { key: 'top_right', label: 'Arriba der.' },
  { key: 'bottom_right', label: 'Abajo der.' },
]

const ACCENT_SWATCHES = ['#FACC15', '#EF4444', '#10B981', '#38BDF8', '#F97316']

const template = ref<ThumbnailTemplate>('split_highlight')
const headline = ref('')
const subjectMode = ref<SubjectMode>('frame')
const timestampSec = ref(1.0)
const removeBg = ref(true)
const showLogo = ref(true)
const useFrameBg = ref(false)
const accentColor = ref('#FACC15')
const illustrationPosition = ref<IllustrationPosition>('bottom_left')
const illustrationScalePct = ref(24)
const showExtras = ref(false)

const subjectFile = ref<File | null>(null)
const subjectPreviewUrl = ref<string | null>(null)
const illustrationFile = ref<File | null>(null)
const illustrationPreviewUrl = ref<string | null>(null)

const suggestions = ref<string[]>([])
const isSuggesting = ref(false)
const isGenerating = ref(false)
const isDeleting = ref(false)
const errorMessage = ref<string | null>(null)
const currentThumbUrl = ref<string | null>(null)

const isFrameClassic = computed(() => template.value === 'frame_classic')
const canGenerate = computed(() => !isGenerating.value && headline.value.trim().length > 0)

const isShorts = computed(() => {
  const item = props.render
  if (item.platform && VERTICAL_PLATFORMS.has(item.platform)) return true
  if (item.kind === 'long_form') return false
  if (item.platform === 'youtube_landscape') return false
  return item.kind === 'clip' && item.end_sec - item.start_sec <= 60
})

const thumbSizeLabel = computed(() =>
  isShorts.value ? '1080×1920 · vista YouTube 2:3' : '1280×720',
)
const mediaAspectClass = computed(() => (isShorts.value ? 'aspect-[2/3]' : 'aspect-video'))
const mediaFitClass = computed(() => (isShorts.value ? 'object-cover object-center' : 'object-contain'))

function persistDraft(): void {
  saveThumbnailDraft(props.render.id, {
    subjectFile: subjectFile.value,
    illustrationFile: illustrationFile.value,
    subjectMode: subjectMode.value,
  })
}

function setSubjectFile(file: File | null): void {
  if (subjectPreviewUrl.value) URL.revokeObjectURL(subjectPreviewUrl.value)
  subjectFile.value = file
  subjectPreviewUrl.value = file ? URL.createObjectURL(file) : null
  persistDraft()
}

function setIllustrationFile(file: File | null): void {
  if (illustrationPreviewUrl.value) URL.revokeObjectURL(illustrationPreviewUrl.value)
  illustrationFile.value = file
  illustrationPreviewUrl.value = file ? URL.createObjectURL(file) : null
  showExtras.value = Boolean(file) || showExtras.value
  persistDraft()
}

function applyDraft(renderId: number): void {
  if (subjectPreviewUrl.value) URL.revokeObjectURL(subjectPreviewUrl.value)
  if (illustrationPreviewUrl.value) URL.revokeObjectURL(illustrationPreviewUrl.value)

  const draft = getThumbnailDraft(renderId)
  if (!draft) {
    subjectMode.value = 'frame'
    subjectFile.value = null
    subjectPreviewUrl.value = null
    illustrationFile.value = null
    illustrationPreviewUrl.value = null
    showExtras.value = false
    return
  }

  subjectMode.value = draft.subjectMode
  subjectFile.value = draft.subjectFile
  subjectPreviewUrl.value = draft.subjectFile ? URL.createObjectURL(draft.subjectFile) : null
  illustrationFile.value = draft.illustrationFile
  illustrationPreviewUrl.value = draft.illustrationFile
    ? URL.createObjectURL(draft.illustrationFile)
    : null
  showExtras.value = Boolean(draft.illustrationFile)
}

watch(
  () => props.render,
  (item, prev) => {
    const sameRender = Boolean(prev && item.id === prev.id)
    errorMessage.value = null
    currentThumbUrl.value = item.thumbnail_url

    // El listado se refresca solo; no hay que pisar la plantilla que el usuario acaba de elegir.
    if (sameRender) return

    const duration = Math.max(1, item.end_sec - item.start_sec)

    const cfg = item.thumbnail_config
    template.value = cfg?.template ?? 'split_highlight'
    headline.value = cfg?.headline ?? shortHeadline(item.title)
    timestampSec.value = Math.min(duration, cfg?.timestamp_sec ?? Math.min(2, duration / 2))
    removeBg.value = cfg?.remove_bg ?? true
    showLogo.value = cfg?.show_logo ?? true
    illustrationPosition.value = cfg?.illustration_position ?? 'bottom_left'
    illustrationScalePct.value = cfg?.illustration_scale_pct ?? 24
    accentColor.value = cfg?.accent_color ?? (template.value === 'alert_banner' ? '#EF4444' : '#FACC15')

    suggestions.value = []
    applyDraft(item.id)
    useFrameBg.value = cfg?.use_frame_bg ?? (subjectMode.value === 'upload')
  },
  { immediate: true },
)

watch(subjectMode, (mode, prev) => {
  // Con foto/logo propio: fondo del short y sin rembg (deforma logos/iconos).
  if (mode === 'upload' && prev === 'frame') {
    useFrameBg.value = true
    removeBg.value = false
  }
  persistDraft()
})

function handleSubjectFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  setSubjectFile(input.files?.[0] ?? null)
}

function handleIllustrationFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  setIllustrationFile(input.files?.[0] ?? null)
}

function clearIllustration(): void {
  setIllustrationFile(null)
}

function shortHeadline(title: string): string {
  const words = title.replace(/[¿?¡!]/g, ' ').trim().split(/\s+/).filter(Boolean)
  return words.slice(0, 6).join(' ').toUpperCase()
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
  if (isSuggesting.value) return
  isSuggesting.value = true
  errorMessage.value = null
  try {
    const res = await suggestRenderThumbnailTexts(props.render.id)
    suggestions.value = res.suggestions
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudieron sugerir titulares'
  } finally {
    isSuggesting.value = false
  }
}

async function handleGenerate(): Promise<void> {
  if (!canGenerate.value) return
  if (subjectMode.value === 'upload' && !subjectFile.value) {
    errorMessage.value = 'Selecciona una foto o cambia a fotograma del video'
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
      removeBg: subjectMode.value === 'upload' ? false : removeBg.value,
      showLogo: showLogo.value,
      useFrameBg: useFrameBg.value,
      illustrationPosition: illustrationPosition.value,
      illustrationScalePct: illustrationScalePct.value,
      accentColor: accentColor.value,
      subjectImage: subjectMode.value === 'upload' ? subjectFile.value : null,
      illustrationImage: illustrationFile.value,
    })
    currentThumbUrl.value = updated.thumbnail_url
    persistDraft()
    emit('updated', updated)
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo generar la miniatura'
  } finally {
    isGenerating.value = false
  }
}

async function handleDelete(): Promise<void> {
  if (isDeleting.value) return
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

defineExpose({ clearDraft: () => clearThumbnailDraft(props.render.id) })
</script>

<template>
  <div class="space-y-3">
    <p class="text-[11px] text-zinc-500">
      {{ thumbSizeLabel }} · usa <code class="text-amber-300">*palabra*</code> para resaltar
    </p>

    <div class="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:gap-5">
      <div class="space-y-3 lg:col-span-7">
        <div class="space-y-1.5">
          <span class="text-[11px] font-medium text-zinc-400">Plantilla</span>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="item in TEMPLATE_OPTIONS"
              :key="item.key"
              type="button"
              class="rounded-md border px-3 py-1.5 text-xs font-medium transition-colors"
              :class="
                template === item.key
                  ? 'border-emerald-500/70 bg-emerald-500/15 text-emerald-200'
                  : 'border-zinc-800 bg-zinc-900 text-zinc-400 hover:border-zinc-700 hover:text-zinc-200'
              "
              @click="selectTemplate(item.key)"
            >
              {{ item.label }}
            </button>
          </div>
          <p class="text-[11px] text-zinc-500">
            {{ TEMPLATE_OPTIONS.find((item) => item.key === template)?.hint }}
          </p>
        </div>

        <div class="space-y-1.5">
          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] font-medium text-zinc-400">Titular</span>
            <button
              type="button"
              class="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-400 hover:text-emerald-300 disabled:opacity-40"
              :disabled="isSuggesting"
              @click="requestSuggestions"
            >
              <Loader2 v-if="isSuggesting" class="h-3 w-3 animate-spin" />
              <Sparkles v-else class="h-3 w-3" />
              Sugerir
            </button>
          </div>
          <input
            v-model="headline"
            type="text"
            maxlength="90"
            placeholder="Ej. LO *PRIMERO* QUE MIRO"
            class="w-full rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:border-emerald-500/60 focus:outline-none"
          />
          <div v-if="suggestions.length > 0" class="flex flex-wrap gap-1.5">
            <button
              v-for="item in suggestions"
              :key="item"
              type="button"
              class="rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-[11px] text-zinc-300 hover:border-emerald-500/50 hover:text-emerald-300"
              @click="headline = item"
            >
              {{ item }}
            </button>
          </div>
        </div>

        <div class="space-y-2">
          <div class="flex items-center justify-between gap-2">
            <span class="text-[11px] font-medium text-zinc-400">Imagen</span>
            <div class="inline-flex rounded-md border border-zinc-800 bg-zinc-950 p-0.5 text-[11px]">
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded px-2 py-1"
                :class="subjectMode === 'frame' ? 'bg-emerald-500/20 text-emerald-300' : 'text-zinc-500'"
                @click="subjectMode = 'frame'"
              >
                <Video class="h-3 w-3" />
                Video
              </button>
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded px-2 py-1"
                :class="subjectMode === 'upload' ? 'bg-emerald-500/20 text-emerald-300' : 'text-zinc-500'"
                @click="subjectMode = 'upload'"
              >
                <Upload class="h-3 w-3" />
                Foto
              </button>
            </div>
          </div>

          <div v-if="subjectMode === 'upload'" class="space-y-2">
            <label
              class="flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-dashed px-3 py-2 text-xs hover:border-emerald-500/50"
              :class="
                subjectFile
                  ? 'border-emerald-500/40 bg-emerald-950/20 text-emerald-200'
                  : 'border-zinc-700 bg-zinc-900/50 text-zinc-300'
              "
            >
              <span class="truncate">{{ subjectFile ? subjectFile.name : 'Elegir foto…' }}</span>
              <span class="text-[11px] text-zinc-500">{{ subjectFile ? 'Cambiar' : 'Subir' }}</span>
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
              alt="Vista previa de la foto que irá en la miniatura"
              class="rounded-lg border border-zinc-800 bg-zinc-100 object-contain"
              :class="isShorts ? 'mx-auto h-28 w-auto' : 'h-20 w-full'"
            />
            <p v-else class="text-[11px] text-amber-400/90">
              Sube una foto y pulsa Generar. Se guarda en este navegador al cerrar el modal (no en R2).
            </p>
          </div>
          <p v-else class="text-[11px] text-zinc-500">
            Se elige el fotograma más nítido donde sales en el video y se recorta tu cara.
          </p>
        </div>

        <label
          class="flex cursor-pointer items-center justify-between gap-3 rounded-lg border px-3 py-2.5 transition-colors"
          :class="
            useFrameBg
              ? 'border-emerald-500/50 bg-emerald-950/25'
              : 'border-zinc-800 bg-zinc-900/50 hover:border-zinc-700'
          "
        >
          <div class="min-w-0">
            <p class="text-xs font-medium text-zinc-100">Fotograma de fondo</p>
            <p class="text-[10px] leading-snug text-zinc-500">
              Pon una escena de tu Short detrás del logo/foto.
            </p>
          </div>
          <input v-model="useFrameBg" type="checkbox" class="h-4 w-4 shrink-0 accent-emerald-500" />
        </label>

        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
          <label
            class="inline-flex items-center gap-2 text-xs text-zinc-300"
            :class="isFrameClassic || subjectMode === 'upload' ? 'opacity-40' : ''"
            title="Solo para fotos de persona. En logos/iconos deforma la imagen."
          >
            <input
              v-model="removeBg"
              type="checkbox"
              class="h-3.5 w-3.5 accent-emerald-500"
              :disabled="isFrameClassic || subjectMode === 'upload'"
            />
            Quitar fondo
            <span class="text-[10px] text-zinc-500">(solo persona)</span>
          </label>
          <label class="inline-flex items-center gap-2 text-xs text-zinc-300">
            <input v-model="showLogo" type="checkbox" class="h-3.5 w-3.5 accent-emerald-500" />
            Mostrar logo
          </label>
          <div class="inline-flex items-center gap-1.5">
            <span class="text-[11px] text-zinc-500">Color</span>
            <button
              v-for="color in ACCENT_SWATCHES"
              :key="color"
              type="button"
              class="h-4 w-4 rounded-full border"
              :class="accentColor === color ? 'border-white' : 'border-zinc-700'"
              :style="{ backgroundColor: color }"
              :aria-label="`Color ${color}`"
              @click="accentColor = color"
            />
            <input
              v-model="accentColor"
              type="color"
              class="h-5 w-6 cursor-pointer rounded border border-zinc-700 bg-transparent"
            />
          </div>
        </div>

        <div class="border-t border-zinc-900 pt-2">
          <button
            type="button"
            class="text-[11px] font-medium text-zinc-500 hover:text-zinc-300"
            @click="showExtras = !showExtras"
          >
            {{ showExtras ? 'Ocultar extras' : 'Añadir icono (opcional)' }}
          </button>

          <div v-if="showExtras" class="mt-2 space-y-2">
            <div class="flex items-center gap-2">
              <label
                class="flex min-w-0 flex-1 cursor-pointer items-center justify-between gap-2 rounded-lg border border-dashed border-zinc-700 bg-zinc-900/40 px-3 py-2 text-xs text-zinc-300 hover:border-emerald-500/50"
              >
                <span class="truncate">{{ illustrationFile ? illustrationFile.name : 'PNG transparente…' }}</span>
                <span class="shrink-0 text-[11px] text-zinc-500">Subir</span>
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  class="sr-only"
                  @change="handleIllustrationFileChange"
                />
              </label>
              <button
                v-if="illustrationFile"
                type="button"
                class="text-[11px] text-rose-400 hover:underline"
                @click="clearIllustration"
              >
                Quitar
              </button>
            </div>
            <div v-if="illustrationFile" class="flex flex-wrap items-center gap-3">
              <select
                v-model="illustrationPosition"
                class="rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1.5 text-[11px] text-zinc-300"
              >
                <option v-for="pos in POSITION_OPTIONS" :key="pos.key" :value="pos.key">
                  {{ pos.label }}
                </option>
              </select>
              <label class="inline-flex items-center gap-2 text-[11px] text-zinc-500">
                Tamaño
                <input
                  v-model.number="illustrationScalePct"
                  type="range"
                  min="10"
                  max="48"
                  step="2"
                  class="w-24 accent-emerald-500"
                />
                {{ illustrationScalePct }}%
              </label>
            </div>
          </div>
        </div>
      </div>

      <div class="flex flex-col gap-3 lg:col-span-5">
        <div class="flex flex-wrap items-center gap-2">
          <button
            type="button"
            class="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-40 sm:flex-none"
            :disabled="!canGenerate"
            @click="handleGenerate"
          >
            <Loader2 v-if="isGenerating" class="h-3.5 w-3.5 animate-spin" />
            <Sparkles v-else class="h-3.5 w-3.5" />
            {{ currentThumbUrl ? 'Regenerar' : 'Generar' }}
          </button>
          <a
            v-if="currentThumbUrl"
            :href="downloadHref(currentThumbUrl)"
            :download="`miniatura-${render.id}.png`"
            :target="currentThumbUrl.startsWith('/') ? undefined : '_blank'"
            :rel="currentThumbUrl.startsWith('/') ? undefined : 'noopener'"
            class="inline-flex items-center gap-1 rounded-lg border border-zinc-700 px-2.5 py-2 text-xs text-zinc-200 hover:bg-zinc-900"
            title="Descargar PNG"
          >
            <Download class="h-3.5 w-3.5" />
            PNG
          </a>
          <button
            v-if="currentThumbUrl"
            type="button"
            class="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 px-2.5 py-2 text-xs text-rose-300 hover:bg-rose-950/40 disabled:opacity-40"
            :disabled="isDeleting || isGenerating"
            title="Eliminar miniatura"
            @click="handleDelete"
          >
            <Loader2 v-if="isDeleting" class="h-3.5 w-3.5 animate-spin" />
            <Trash2 v-else class="h-3.5 w-3.5" />
          </button>
        </div>

        <div :class="isShorts ? 'mx-auto w-full max-w-[240px]' : 'w-full'">
          <div
            class="relative flex w-full items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900"
            :class="mediaAspectClass"
          >
            <img
              v-if="currentThumbUrl"
              :src="mediaUrl(currentThumbUrl)"
              :alt="`Miniatura de ${render.title}`"
              class="h-full w-full"
              :class="mediaFitClass"
            />
            <div v-else class="space-y-1 p-5 text-center text-xs text-zinc-500">
              <ImageIcon class="mx-auto h-6 w-6 text-zinc-600" />
              <p>Sin miniatura aún</p>
            </div>
            <div
              v-if="isGenerating"
              class="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-black/65"
            >
              <Loader2 class="h-5 w-5 animate-spin text-emerald-400" />
              <span class="text-[11px] text-zinc-200">Buscando tu cara en el video…</span>
            </div>
          </div>
          <p v-if="isShorts" class="mt-2 text-center text-[10px] leading-snug text-zinc-500">
            Así se ve en el canal de YouTube. El PNG se guarda en 9:16 y YouTube recorta arriba y abajo.
          </p>
        </div>

        <p
          v-if="errorMessage"
          class="rounded-lg border border-rose-500/30 bg-rose-950/30 p-2 text-xs text-rose-200"
        >
          {{ errorMessage }}
        </p>
      </div>
    </div>
  </div>
</template>
