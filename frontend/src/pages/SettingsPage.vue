<script setup lang="ts">
import {
  BellRing,
  Check,
  Image as ImageIcon,
  Loader2,
  Palette,
  Play,
  Plus,
  Save,
  Sparkles,
  Subtitles,
  Trash2,
  Upload,
} from '@lucide/vue'
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ApiError, withAuthToken } from '@/services/api'
import {
  createKeywordRule,
  deleteChannelLogo,
  deleteKeywordRule,
  getSettingsBundle,
  updateBrandSettings,
  updateKeywordRule,
  uploadChannelLogo,
  uploadRuleAsset,
} from '@/services/settings'
import type {
  BrandSettingsUpdatePayload,
  KeywordRule,
  LogoPosition,
  RuleActionType,
  RuleAnimation,
  RulePosition,
} from '@/types/settings'

const isLoading = ref(false)
const isHydrating = ref(true)
const errorMessage = ref<string | null>(null)

// Estado por sección: Logo y canal (guardado manual con confirmación inline)
const isSavingChannel = ref(false)
const isUploadingLogo = ref(false)
const channelFeedback = ref<string | null>(null)
const channelError = ref<string | null>(null)
let channelFeedbackTimer: ReturnType<typeof setTimeout> | null = null

// Estado por sección: Subtítulos, tipografía y colores (guardado automático)
const typographyStatus = ref<'idle' | 'saving' | 'saved' | 'error'>('idle')
const typographyError = ref<string | null>(null)
let typographyDebounceTimer: ReturnType<typeof setTimeout> | null = null
let typographySavedTimer: ReturnType<typeof setTimeout> | null = null

// Estado por tarjeta de regla (confirmación inline dentro de cada regla)
const savingRuleId = ref<number | null>(null)
const ruleFeedback = reactive<Record<number, string>>({})
const ruleErrors = reactive<Record<number, string>>({})
const ruleFeedbackTimers = new Map<number, ReturnType<typeof setTimeout>>()

const availableFonts = ref<string[]>(['DejaVu Sans', 'Cantarell', 'Comfortaa'])
const logoUrl = ref<string | null>(null)
const rules = ref<KeywordRule[]>([])

const DEFAULT_BRAND: BrandSettingsUpdatePayload = {
  channel_name: 'Mi Canal',
  channel_handle: '@micanal',
  logo_position: 'top_right',
  logo_scale_pct: 14,
  logo_opacity: 0.9,
  logo_always_visible: false,
  font_family: 'DejaVu Sans',
  font_size_vertical: 46,
  font_size_horizontal: 40,
  text_color: '#FFFFFF',
  outline_color: '#000000',
  primary_color: '#10B981',
  accent_color: '#F59E0B',
  banner_bg_color: '#09090B',
}

const brand = reactive<BrandSettingsUpdatePayload>({ ...DEFAULT_BRAND })
// Copia de lo último confirmado en servidor para guardar cada sección sin pisar borradores de la otra.
let persistedBrand: BrandSettingsUpdatePayload = { ...DEFAULT_BRAND }

const previewFormat = ref<'vertical' | 'horizontal'>('vertical')
const previewSampleSubtitle = ref('Así se verán tus subtítulos con la tipografía y colores elegidos.')
const activePreviewRule = ref<KeywordRule | null>(null)
const previewSubscribed = ref(false)
const previewBellActive = ref(false)
const previewAnimKey = ref(0)
let previewTimer: ReturnType<typeof setTimeout> | null = null
let previewSubTimer: ReturnType<typeof setTimeout> | null = null
let previewBellTimer: ReturnType<typeof setTimeout> | null = null

const LOGO_POSITIONS: Array<{ value: LogoPosition; label: string }> = [
  { value: 'top_left', label: 'Superior izquierda' },
  { value: 'top_right', label: 'Superior derecha' },
  { value: 'bottom_left', label: 'Inferior izquierda' },
  { value: 'bottom_right', label: 'Inferior derecha' },
]

const ACTION_TYPES: Array<{ value: RuleActionType; label: string }> = [
  { value: 'youtube_subscribe', label: 'Tarjeta YouTube (Logo + Suscribirse + Campana)' },
  { value: 'cta_banner', label: 'Banner CTA (texto + logo)' },
  { value: 'image_overlay', label: 'Ilustración o emoji PNG' },
  { value: 'logo_pop', label: 'Destacar logo del canal' },
]

const RULE_POSITIONS: Array<{ value: RulePosition; label: string }> = [
  { value: 'top', label: 'Arriba' },
  { value: 'center', label: 'Centro' },
  { value: 'bottom', label: 'Abajo' },
]

const RULE_ANIMATIONS: Array<{ value: RuleAnimation; label: string }> = [
  { value: 'slide_up', label: 'Deslizar hacia arriba' },
  { value: 'pop', label: 'Rebote (Pop)' },
  { value: 'fade', label: 'Fundido (Fade)' },
]

function showChannelFeedback(message: string): void {
  if (channelFeedbackTimer !== null) clearTimeout(channelFeedbackTimer)
  channelFeedback.value = message
  channelFeedbackTimer = setTimeout(() => {
    channelFeedback.value = null
    channelFeedbackTimer = null
  }, 2600)
}

function showRuleFeedback(ruleId: number, message: string): void {
  const existing = ruleFeedbackTimers.get(ruleId)
  if (existing !== undefined) clearTimeout(existing)
  ruleFeedback[ruleId] = message
  const timer = setTimeout(() => {
    delete ruleFeedback[ruleId]
    ruleFeedbackTimers.delete(ruleId)
  }, 2600)
  ruleFeedbackTimers.set(ruleId, timer)
}

const isChannelDirty = computed(() => {
  return (
    brand.channel_name !== persistedBrand.channel_name ||
    brand.channel_handle !== persistedBrand.channel_handle ||
    brand.logo_position !== persistedBrand.logo_position ||
    brand.logo_scale_pct !== persistedBrand.logo_scale_pct ||
    brand.logo_opacity !== persistedBrand.logo_opacity ||
    brand.logo_always_visible !== persistedBrand.logo_always_visible
  )
})

function toMediaUrl(url: string | null | undefined): string | null {
  if (!url) return null
  return url.startsWith('/') ? withAuthToken(url) : url
}

async function loadSettings(): Promise<void> {
  isLoading.value = true
  isHydrating.value = true
  errorMessage.value = null
  try {
    const bundle = await getSettingsBundle()
    availableFonts.value = bundle.available_fonts
    logoUrl.value = toMediaUrl(bundle.brand.logo_url)
    const loaded: BrandSettingsUpdatePayload = {
      channel_name: bundle.brand.channel_name,
      channel_handle: bundle.brand.channel_handle,
      logo_position: bundle.brand.logo_position,
      logo_scale_pct: bundle.brand.logo_scale_pct,
      logo_opacity: bundle.brand.logo_opacity,
      logo_always_visible: bundle.brand.logo_always_visible,
      font_family: bundle.brand.font_family,
      font_size_vertical: bundle.brand.font_size_vertical,
      font_size_horizontal: bundle.brand.font_size_horizontal,
      text_color: bundle.brand.text_color,
      outline_color: bundle.brand.outline_color,
      primary_color: bundle.brand.primary_color,
      accent_color: bundle.brand.accent_color,
      banner_bg_color: bundle.brand.banner_bg_color,
    }
    Object.assign(brand, loaded)
    persistedBrand = { ...loaded }
    rules.value = bundle.rules
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudieron cargar las configuraciones'
  } finally {
    isLoading.value = false
    // Espera al siguiente tick para que el watcher de autoguardado no se dispare por la carga inicial.
    setTimeout(() => {
      isHydrating.value = false
    }, 0)
  }
}

async function saveChannelSection(): Promise<void> {
  isSavingChannel.value = true
  channelError.value = null
  const payload: BrandSettingsUpdatePayload = {
    ...persistedBrand,
    channel_name: brand.channel_name,
    channel_handle: brand.channel_handle,
    logo_position: brand.logo_position,
    logo_scale_pct: brand.logo_scale_pct,
    logo_opacity: brand.logo_opacity,
    logo_always_visible: brand.logo_always_visible,
  }
  try {
    const saved = await updateBrandSettings(payload)
    logoUrl.value = toMediaUrl(saved.logo_url)
    persistedBrand = { ...payload }
    showChannelFeedback('Guardado')
  } catch (error) {
    channelError.value = error instanceof ApiError ? error.message : 'No se pudo guardar la configuración del canal'
  } finally {
    isSavingChannel.value = false
  }
}

async function saveTypographySection(): Promise<void> {
  typographyStatus.value = 'saving'
  typographyError.value = null
  if (typographySavedTimer !== null) {
    clearTimeout(typographySavedTimer)
    typographySavedTimer = null
  }
  const payload: BrandSettingsUpdatePayload = {
    ...persistedBrand,
    font_family: brand.font_family,
    font_size_vertical: brand.font_size_vertical,
    font_size_horizontal: brand.font_size_horizontal,
    text_color: brand.text_color,
    outline_color: brand.outline_color,
    primary_color: brand.primary_color,
    accent_color: brand.accent_color,
    banner_bg_color: brand.banner_bg_color,
  }
  try {
    await updateBrandSettings(payload)
    persistedBrand = { ...payload }
    typographyStatus.value = 'saved'
    typographySavedTimer = setTimeout(() => {
      if (typographyStatus.value === 'saved') typographyStatus.value = 'idle'
      typographySavedTimer = null
    }, 2200)
  } catch (error) {
    typographyStatus.value = 'error'
    typographyError.value = error instanceof ApiError ? error.message : 'No se pudieron guardar los cambios'
  }
}

function scheduleTypographyAutoSave(): void {
  if (isHydrating.value) return
  if (typographyDebounceTimer !== null) clearTimeout(typographyDebounceTimer)
  typographyStatus.value = 'saving'
  typographyDebounceTimer = setTimeout(() => {
    typographyDebounceTimer = null
    void saveTypographySection()
  }, 400)
}

watch(
  () => [
    brand.font_family,
    brand.font_size_vertical,
    brand.font_size_horizontal,
    brand.text_color,
    brand.outline_color,
    brand.primary_color,
    brand.accent_color,
    brand.banner_bg_color,
  ],
  () => {
    scheduleTypographyAutoSave()
  },
)

async function handleLogoUpload(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  isUploadingLogo.value = true
  channelError.value = null
  try {
    const saved = await uploadChannelLogo(file)
    logoUrl.value = toMediaUrl(saved.logo_url)
    showChannelFeedback('Logo actualizado')
  } catch (error) {
    channelError.value = error instanceof ApiError ? error.message : 'Error al subir el logo'
  } finally {
    isUploadingLogo.value = false
    input.value = ''
  }
}

async function handleLogoDelete(): Promise<void> {
  isUploadingLogo.value = true
  channelError.value = null
  try {
    const saved = await deleteChannelLogo()
    logoUrl.value = toMediaUrl(saved.logo_url)
    showChannelFeedback('Logo eliminado')
  } catch {
    channelError.value = 'No se pudo eliminar el logo'
  } finally {
    isUploadingLogo.value = false
  }
}

async function addRule(preset?: {
  keywords: string
  action_type: RuleActionType
  display_text: string
  animation: RuleAnimation
  duration_sec?: number
}): Promise<void> {
  errorMessage.value = null
  try {
    const created = await createKeywordRule({
      enabled: true,
      keywords: preset?.keywords ?? 'suscríbete, suscribete',
      action_type: preset?.action_type ?? 'youtube_subscribe',
      display_text: preset?.display_text ?? '¡SUSCRÍBETE AL CANAL!',
      position: 'bottom',
      duration_sec: preset?.duration_sec ?? 3.5,
      animation: preset?.animation ?? 'slide_up',
    })
    rules.value.push(created)
    triggerRulePreview(created)
    showRuleFeedback(created.id, 'Creada')
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo crear la regla'
  }
}

async function saveRule(rule: KeywordRule): Promise<void> {
  savingRuleId.value = rule.id
  delete ruleErrors[rule.id]
  try {
    const updated = await updateKeywordRule(rule.id, {
      enabled: rule.enabled,
      keywords: rule.keywords,
      action_type: rule.action_type,
      display_text: rule.display_text,
      position: rule.position,
      duration_sec: rule.duration_sec,
      animation: rule.animation,
    })
    const idx = rules.value.findIndex((r) => r.id === rule.id)
    if (idx >= 0) rules.value[idx] = updated
    showRuleFeedback(rule.id, 'Guardado')
  } catch (error) {
    ruleErrors[rule.id] = error instanceof ApiError ? error.message : 'No se pudo guardar la regla'
  } finally {
    savingRuleId.value = null
  }
}

async function removeRule(rule: KeywordRule): Promise<void> {
  delete ruleErrors[rule.id]
  try {
    await deleteKeywordRule(rule.id)
    rules.value = rules.value.filter((r) => r.id !== rule.id)
    if (activePreviewRule.value?.id === rule.id) {
      activePreviewRule.value = null
    }
  } catch (error) {
    ruleErrors[rule.id] = error instanceof ApiError ? error.message : 'No se pudo eliminar la regla'
  }
}

async function handleRuleAssetUpload(rule: KeywordRule, event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  savingRuleId.value = rule.id
  delete ruleErrors[rule.id]
  try {
    const updated = await uploadRuleAsset(rule.id, file)
    const idx = rules.value.findIndex((r) => r.id === rule.id)
    if (idx >= 0) rules.value[idx] = updated
    triggerRulePreview(updated)
    showRuleFeedback(rule.id, 'Imagen guardada')
  } catch (error) {
    ruleErrors[rule.id] = error instanceof ApiError ? error.message : 'Error al subir la ilustración'
  } finally {
    savingRuleId.value = null
    input.value = ''
  }
}

function clearPreviewTimers(): void {
  if (previewTimer !== null) clearTimeout(previewTimer)
  if (previewSubTimer !== null) clearTimeout(previewSubTimer)
  if (previewBellTimer !== null) clearTimeout(previewBellTimer)
  previewTimer = null
  previewSubTimer = null
  previewBellTimer = null
}

let audioCtx: AudioContext | null = null

function getAudioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  if (audioCtx === null) {
    const Ctor = window.AudioContext
    if (!Ctor) return null
    audioCtx = new Ctor()
  }
  if (audioCtx.state === 'suspended') {
    void audioCtx.resume()
  }
  return audioCtx
}

function playTone(
  ctx: AudioContext,
  startOffsetSec: number,
  durSec: number,
  freqStart: number,
  freqEnd: number,
  peakGain: number,
): void {
  const t0 = ctx.currentTime + startOffsetSec
  const osc = ctx.createOscillator()
  const gain = ctx.createGain()
  osc.type = 'sine'
  osc.frequency.setValueAtTime(freqStart, t0)
  if (freqEnd !== freqStart) {
    osc.frequency.exponentialRampToValueAtTime(Math.max(40, freqEnd), t0 + durSec)
  }
  gain.gain.setValueAtTime(0.0001, t0)
  gain.gain.linearRampToValueAtTime(peakGain, t0 + 0.006)
  gain.gain.exponentialRampToValueAtTime(0.0001, t0 + durSec)
  osc.connect(gain)
  gain.connect(ctx.destination)
  osc.start(t0)
  osc.stop(t0 + durSec + 0.01)
}

function playPreviewSound(actionType: RuleActionType, totalMs: number): void {
  const ctx = getAudioContext()
  if (!ctx) return
  if (actionType === 'youtube_subscribe') {
    const totalSec = totalMs / 1000
    // Pop inicial
    playTone(ctx, 0.03, 0.11, 320, 640, 0.16)
    // Clic en "Suscribirse"
    const clickT = totalSec * 0.36
    playTone(ctx, clickT, 0.045, 1400, 520, 0.24)
    playTone(ctx, clickT + 0.01, 0.06, 900, 1200, 0.12)
    // Campanita
    const bellT = totalSec * 0.62
    playTone(ctx, bellT, 0.36, 1568, 1568, 0.18)
    playTone(ctx, bellT, 0.25, 3136, 3136, 0.09)
    playTone(ctx, bellT + 0.14, 0.34, 1568, 1568, 0.13)
    playTone(ctx, bellT + 0.14, 0.22, 3136, 3136, 0.06)
  } else if (actionType === 'cta_banner') {
    // Chime ascendente para Comenta / banners CTA
    playTone(ctx, 0.02, 0.18, 587.3, 620, 0.18)
    playTone(ctx, 0.11, 0.32, 880, 880, 0.2)
    playTone(ctx, 0.11, 0.22, 1760, 1760, 0.07)
  }
}

function triggerRulePreview(rule: KeywordRule): void {
  clearPreviewTimers()
  previewSubscribed.value = false
  previewBellActive.value = false
  activePreviewRule.value = { ...rule }
  previewAnimKey.value += 1
  const totalMs = Math.max(1800, Math.round(rule.duration_sec * 1000))
  playPreviewSound(rule.action_type, totalMs)
  if (rule.action_type === 'youtube_subscribe') {
    previewSubTimer = setTimeout(() => {
      previewSubscribed.value = true
    }, Math.round(totalMs * 0.38))
    previewBellTimer = setTimeout(() => {
      previewBellActive.value = true
    }, Math.round(totalMs * 0.62))
  }
  previewTimer = setTimeout(() => {
    activePreviewRule.value = null
    previewSubscribed.value = false
    previewBellActive.value = false
  }, totalMs)
}

const previewLogoPositionClasses = computed(() => {
  switch (brand.logo_position) {
    case 'top_left':
      return 'top-3 left-3'
    case 'top_right':
      return 'top-3 right-3'
    case 'bottom_left':
      return 'bottom-3 left-3'
    case 'bottom_right':
      return 'bottom-3 right-3'
  }
})

const previewSubtitleStyle = computed(() => {
  const scaledSize =
    previewFormat.value === 'vertical'
      ? Math.max(11, Math.round(brand.font_size_vertical * 0.28))
      : Math.max(11, Math.round(brand.font_size_horizontal * 0.34))
  return {
    fontFamily: `"${brand.font_family}", sans-serif`,
    fontSize: `${scaledSize}px`,
    color: brand.text_color,
    textShadow: `0 0 3px ${brand.outline_color}, 1px 1px 2px ${brand.outline_color}, -1px -1px 2px ${brand.outline_color}`,
  }
})

const previewRulePositionClass = computed(() => {
  const pos = activePreviewRule.value?.position ?? 'bottom'
  if (pos === 'top') return 'top-10'
  if (pos === 'center') return 'top-1/2 -translate-y-1/2'
  return 'bottom-20'
})

const previewRuleAnimationClass = computed(() => {
  const anim = activePreviewRule.value?.animation ?? 'fade'
  if (anim === 'slide_up') return 'preview-anim-slide'
  if (anim === 'pop') return 'preview-anim-pop'
  return 'preview-anim-fade'
})

onMounted(() => {
  void loadSettings()
})

onUnmounted(() => {
  clearPreviewTimers()
  if (channelFeedbackTimer !== null) clearTimeout(channelFeedbackTimer)
  if (typographyDebounceTimer !== null) clearTimeout(typographyDebounceTimer)
  if (typographySavedTimer !== null) clearTimeout(typographySavedTimer)
  for (const timer of ruleFeedbackTimers.values()) clearTimeout(timer)
  ruleFeedbackTimers.clear()
})
</script>

<template>
  <div class="mx-auto w-full max-w-[1680px] space-y-5">
    <div>
      <h2 class="text-lg font-semibold text-zinc-100">Configuraciones de marca y edición</h2>
      <p class="text-sm text-zinc-400">
        Personaliza la identidad de tu canal, subtítulos, paleta de colores y acciones animadas por palabra clave.
      </p>
    </div>

    <p v-if="errorMessage" class="rounded-lg border border-rose-500/30 bg-rose-950/30 p-3 text-xs text-rose-200">
      {{ errorMessage }}
    </p>

    <div class="grid grid-cols-1 gap-6 lg:grid-cols-12">
      <!-- Columna izquierda: controles -->
      <div class="space-y-5 lg:col-span-7">
        <!-- 1. Identidad y logo del canal (guardado manual con confirmación inline) -->
        <section class="space-y-4 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div class="flex items-center gap-2 text-zinc-100">
                <ImageIcon class="h-4 w-4 text-emerald-400" />
                <h3 class="text-sm font-semibold">Canal y logo</h3>
              </div>
              <p class="mt-0.5 text-[11px] text-zinc-500">
                Usado en la marca de agua fija y en la tarjeta animada de YouTube.
              </p>
            </div>

            <div class="flex items-center gap-2">
              <span
                v-if="channelFeedback"
                class="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300"
              >
                <Check class="h-3 w-3" />
                <span>{{ channelFeedback }}</span>
              </span>

              <button
                type="button"
                class="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition disabled:opacity-40"
                :class="
                  isChannelDirty
                    ? 'border-emerald-500/60 bg-emerald-500/20 text-emerald-200 hover:bg-emerald-500/30'
                    : 'border-emerald-500/30 bg-emerald-950/40 text-emerald-300 hover:bg-emerald-950/70'
                "
                :disabled="isSavingChannel || isLoading"
                @click="saveChannelSection"
              >
                <Loader2 v-if="isSavingChannel" class="h-3.5 w-3.5 animate-spin" />
                <Save v-else class="h-3.5 w-3.5" />
                <span>Guardar</span>
              </button>
            </div>
          </div>

          <p v-if="channelError" class="rounded-lg border border-rose-500/30 bg-rose-950/30 px-2.5 py-1.5 text-xs text-rose-200">
            {{ channelError }}
          </p>

          <div class="flex flex-wrap items-center gap-4">
            <div
              class="flex h-16 w-16 items-center justify-center overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950"
            >
              <img v-if="logoUrl" :src="logoUrl" alt="Logo del canal" class="max-h-14 max-w-14 object-contain" />
              <span v-else class="text-[11px] text-zinc-600">Sin logo</span>
            </div>

            <div class="flex flex-wrap items-center gap-2">
              <label
                class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-950 px-3 py-1.5 text-xs font-medium text-zinc-200 hover:border-emerald-500/60"
              >
                <Loader2 v-if="isUploadingLogo" class="h-3.5 w-3.5 animate-spin" />
                <Upload v-else class="h-3.5 w-3.5 text-emerald-400" />
                <span>{{ logoUrl ? 'Cambiar logo' : 'Subir logo (PNG/WebP)' }}</span>
                <input type="file" accept=".png,.webp,.jpg,.jpeg,image/*" class="sr-only" @change="handleLogoUpload" />
              </label>

              <button
                v-if="logoUrl"
                type="button"
                class="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-950/30 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-950/60"
                @click="handleLogoDelete"
              >
                <Trash2 class="h-3.5 w-3.5" />
                <span>Quitar</span>
              </button>
            </div>
          </div>

          <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label class="space-y-1">
              <span class="text-[11px] uppercase tracking-wider text-zinc-400">Nombre del canal</span>
              <input
                v-model="brand.channel_name"
                type="text"
                placeholder="Ej. Bryan Tech"
                class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
              />
            </label>
            <label class="space-y-1">
              <span class="text-[11px] uppercase tracking-wider text-zinc-400">Handle o subtítulo</span>
              <input
                v-model="brand.channel_handle"
                type="text"
                placeholder="@bryantech"
                class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
              />
            </label>
          </div>

          <div class="space-y-3 rounded-lg border border-zinc-800/80 bg-zinc-950/50 p-3">
            <label class="flex cursor-pointer items-center gap-2 text-xs text-zinc-200 select-none">
              <input v-model="brand.logo_always_visible" type="checkbox" class="h-4 w-4 accent-emerald-500" />
              <span>Mostrar logo fijo como marca de agua durante todo el video</span>
            </label>

            <div class="grid grid-cols-1 gap-3 sm:grid-cols-3" :class="{ 'opacity-50': !brand.logo_always_visible }">
              <label class="space-y-1">
                <span class="text-[11px] uppercase tracking-wider text-zinc-400">Posición</span>
                <select
                  v-model="brand.logo_position"
                  class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
                >
                  <option v-for="pos in LOGO_POSITIONS" :key="pos.value" :value="pos.value">{{ pos.label }}</option>
                </select>
              </label>

              <label class="space-y-1">
                <span class="flex justify-between text-[11px] uppercase tracking-wider text-zinc-400">
                  <span>Tamaño</span>
                  <span class="font-mono text-zinc-300">{{ brand.logo_scale_pct }}%</span>
                </span>
                <input v-model.number="brand.logo_scale_pct" type="range" min="5" max="35" class="w-full accent-emerald-500" />
              </label>

              <label class="space-y-1">
                <span class="flex justify-between text-[11px] uppercase tracking-wider text-zinc-400">
                  <span>Opacidad</span>
                  <span class="font-mono text-zinc-300">{{ Math.round(brand.logo_opacity * 100) }}%</span>
                </span>
                <input
                  v-model.number="brand.logo_opacity"
                  type="range"
                  min="0.1"
                  max="1"
                  step="0.05"
                  class="w-full accent-emerald-500"
                />
              </label>
            </div>
          </div>
        </section>

        <!-- 2. Subtítulos, tipografía y colores (guardado automático sin botón) -->
        <section class="space-y-4 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div class="flex items-center gap-2 text-zinc-100">
                <Subtitles class="h-4 w-4 text-emerald-400" />
                <h3 class="text-sm font-semibold">Subtítulos, tipografía y colores</h3>
              </div>
              <p class="mt-0.5 text-[11px] text-zinc-500">
                La fuente se aplica a subtítulos, banners CTA y tarjeta de YouTube. Los cambios se guardan automáticamente.
              </p>
            </div>

            <span
              v-if="typographyStatus === 'saving'"
              class="inline-flex items-center gap-1 rounded-md border border-zinc-700 bg-zinc-950 px-2 py-1 text-[11px] text-zinc-300"
            >
              <Loader2 class="h-3 w-3 animate-spin text-emerald-400" />
              <span>Guardando...</span>
            </span>
            <span
              v-else-if="typographyStatus === 'saved'"
              class="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300"
            >
              <Check class="h-3 w-3" />
              <span>Guardado</span>
            </span>
          </div>

          <p
            v-if="typographyError"
            class="rounded-lg border border-rose-500/30 bg-rose-950/30 px-2.5 py-1.5 text-xs text-rose-200"
          >
            {{ typographyError }}
          </p>

          <!-- Sub-grupo: Subtítulos (fuente, tamaños y colores de subtítulo) -->
          <div class="space-y-3 rounded-lg border border-zinc-800/80 bg-zinc-950/50 p-3">
            <span class="block text-[11px] font-medium uppercase tracking-wider text-zinc-400">
              Subtítulos y tipografía global
            </span>

            <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <label class="space-y-1">
                <span class="text-[11px] uppercase tracking-wider text-zinc-400">Fuente</span>
                <select
                  v-model="brand.font_family"
                  class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
                >
                  <option v-for="font in availableFonts" :key="font" :value="font">{{ font }}</option>
                </select>
              </label>

              <label class="space-y-1">
                <span class="flex justify-between text-[11px] uppercase tracking-wider text-zinc-400">
                  <span>Tamaño 9:16</span>
                  <span class="font-mono text-zinc-300">{{ brand.font_size_vertical }}px</span>
                </span>
                <input
                  v-model.number="brand.font_size_vertical"
                  type="range"
                  min="24"
                  max="76"
                  class="w-full accent-emerald-500"
                />
              </label>

              <label class="space-y-1">
                <span class="flex justify-between text-[11px] uppercase tracking-wider text-zinc-400">
                  <span>Tamaño 16:9</span>
                  <span class="font-mono text-zinc-300">{{ brand.font_size_horizontal }}px</span>
                </span>
                <input
                  v-model.number="brand.font_size_horizontal"
                  type="range"
                  min="24"
                  max="72"
                  class="w-full accent-emerald-500"
                />
              </label>
            </div>

            <div class="grid grid-cols-2 gap-2.5">
              <label class="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs">
                <input v-model="brand.text_color" type="color" class="h-5 w-5 cursor-pointer bg-transparent" />
                <span class="text-zinc-300">Texto de subtítulo</span>
              </label>
              <label class="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs">
                <input v-model="brand.outline_color" type="color" class="h-5 w-5 cursor-pointer bg-transparent" />
                <span class="text-zinc-300">Borde de subtítulo</span>
              </label>
            </div>
          </div>

          <!-- Sub-grupo: Colores de banners CTA y acentos de marca -->
          <div class="space-y-2.5 rounded-lg border border-zinc-800/80 bg-zinc-950/50 p-3">
            <span class="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-zinc-400">
              <Palette class="h-3.5 w-3.5 text-emerald-400" />
              <span>Colores de banners CTA y acentos</span>
            </span>

            <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <label class="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs">
                <input v-model="brand.primary_color" type="color" class="h-5 w-5 cursor-pointer bg-transparent" />
                <span class="text-zinc-300">Primario (borde)</span>
              </label>
              <label class="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs">
                <input v-model="brand.accent_color" type="color" class="h-5 w-5 cursor-pointer bg-transparent" />
                <span class="text-zinc-300">Texto del banner</span>
              </label>
              <label class="flex items-center gap-2 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs">
                <input v-model="brand.banner_bg_color" type="color" class="h-5 w-5 cursor-pointer bg-transparent" />
                <span class="text-zinc-300">Fondo del banner</span>
              </label>
            </div>
          </div>
        </section>

        <!-- 3. Reglas por palabra clave (guardado por regla con confirmación inline en cada tarjeta) -->
        <section class="space-y-4 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2 text-zinc-100">
              <Sparkles class="h-4 w-4 text-emerald-400" />
              <h3 class="text-sm font-semibold">Reglas por palabra clave</h3>
            </div>
            <div class="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                class="rounded-md border border-red-500/40 bg-red-950/40 px-2.5 py-1 text-[11px] font-medium text-red-200 hover:bg-red-950/70"
                @click="
                  addRule({
                    keywords: 'suscríbete, suscribete, suscríbanse, canal',
                    action_type: 'youtube_subscribe',
                    display_text: 'Suscribirse',
                    animation: 'slide_up',
                    duration_sec: 3.5,
                  })
                "
              >
                + Suscríbete (YouTube)
              </button>
              <button
                type="button"
                class="rounded-md border border-zinc-800 bg-zinc-950 px-2.5 py-1 text-[11px] text-zinc-300 hover:border-emerald-500/50"
                @click="
                  addRule({
                    keywords: 'comenta, comentarios, dime abajo',
                    action_type: 'cta_banner',
                    display_text: 'DÉJAME TU COMENTARIO',
                    animation: 'pop',
                    duration_sec: 3.0,
                  })
                "
              >
                + Comenta
              </button>
              <button
                type="button"
                class="inline-flex items-center gap-1 rounded-md border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-xs font-medium text-emerald-300 hover:bg-emerald-500/25"
                @click="addRule()"
              >
                <Plus class="h-3.5 w-3.5" />
                <span>Nueva regla</span>
              </button>
            </div>
          </div>

          <div
            v-if="rules.length === 0"
            class="rounded-lg border border-dashed border-zinc-800 bg-zinc-950/60 p-5 text-center text-xs text-zinc-500"
          >
            Aún no tienes reglas. Crea una con <strong>+ Suscríbete</strong> o <strong>+ Comenta</strong> para probarla en la vista previa.
          </div>

          <div v-else class="space-y-3">
            <article
              v-for="rule in rules"
              :key="rule.id"
              class="space-y-3 rounded-lg border border-zinc-800 bg-zinc-950/80 p-3"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <label class="flex cursor-pointer items-center gap-2 text-xs font-medium text-zinc-200">
                  <input v-model="rule.enabled" type="checkbox" class="h-4 w-4 accent-emerald-500" />
                  <span>Regla #{{ rule.id }}</span>
                </label>

                <div class="flex items-center gap-1.5">
                  <span
                    v-if="ruleFeedback[rule.id]"
                    class="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/15 px-2 py-1 text-[11px] font-medium text-emerald-300"
                  >
                    <Check class="h-3 w-3" />
                    <span>{{ ruleFeedback[rule.id] }}</span>
                  </span>

                  <button
                    type="button"
                    class="inline-flex items-center gap-1 rounded-md border border-sky-500/30 bg-sky-950/40 px-2 py-1 text-[11px] font-medium text-sky-300 hover:bg-sky-950/70"
                    @click="triggerRulePreview(rule)"
                  >
                    <Play class="h-3 w-3" />
                    <span>Probar</span>
                  </button>
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-950/40 px-2 py-1 text-[11px] font-medium text-emerald-300 hover:bg-emerald-950/70 disabled:opacity-40"
                    :disabled="savingRuleId === rule.id"
                    @click="saveRule(rule)"
                  >
                    <Loader2 v-if="savingRuleId === rule.id" class="h-3 w-3 animate-spin" />
                    <Save v-else class="h-3 w-3" />
                    <span>Guardar</span>
                  </button>
                  <button
                    type="button"
                    class="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-950/30 px-2 py-1 text-[11px] font-medium text-rose-300 hover:bg-rose-950/60"
                    @click="removeRule(rule)"
                  >
                    <Trash2 class="h-3 w-3" />
                  </button>
                </div>
              </div>

              <p
                v-if="ruleErrors[rule.id]"
                class="rounded-md border border-rose-500/30 bg-rose-950/30 px-2.5 py-1.5 text-[11px] text-rose-200"
              >
                {{ ruleErrors[rule.id] }}
              </p>

              <div class="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-400">Palabras clave (separadas por coma)</span>
                  <input
                    v-model="rule.keywords"
                    type="text"
                    class="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-100"
                    placeholder="suscríbete, suscribete"
                  />
                </label>

                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-400">Acción</span>
                  <select
                    v-model="rule.action_type"
                    class="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-100"
                  >
                    <option v-for="act in ACTION_TYPES" :key="act.value" :value="act.value">{{ act.label }}</option>
                  </select>
                </label>

                <label v-if="rule.action_type === 'cta_banner'" class="space-y-1 sm:col-span-2">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-400">Texto del banner</span>
                  <input
                    v-model="rule.display_text"
                    type="text"
                    class="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-100"
                    placeholder="¡SUSCRÍBETE AL CANAL!"
                  />
                </label>

                <div v-if="rule.action_type === 'image_overlay'" class="flex items-center gap-3 sm:col-span-2">
                  <img
                    v-if="rule.asset_url"
                    :src="rule.asset_url"
                    alt="Asset regla"
                    class="h-10 w-10 rounded border border-zinc-800 bg-zinc-900 object-contain"
                  />
                  <label
                    class="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-200 hover:border-emerald-500/60"
                  >
                    <Upload class="h-3.5 w-3.5 text-emerald-400" />
                    <span>{{ rule.asset_url ? 'Cambiar ilustración/emoji PNG' : 'Subir ilustración o emoji PNG' }}</span>
                    <input
                      type="file"
                      accept=".png,.webp,.jpg,.jpeg,image/*"
                      class="sr-only"
                      @change="handleRuleAssetUpload(rule, $event)"
                    />
                  </label>
                </div>
              </div>

              <div class="grid grid-cols-3 gap-2">
                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-400">Posición</span>
                  <select
                    v-model="rule.position"
                    class="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-zinc-100"
                  >
                    <option v-for="pos in RULE_POSITIONS" :key="pos.value" :value="pos.value">{{ pos.label }}</option>
                  </select>
                </label>

                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-400">Animación</span>
                  <select
                    v-model="rule.animation"
                    class="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-zinc-100"
                  >
                    <option v-for="anim in RULE_ANIMATIONS" :key="anim.value" :value="anim.value">{{ anim.label }}</option>
                  </select>
                </label>

                <label class="space-y-1">
                  <span class="text-[10px] uppercase tracking-wider text-zinc-400">Duración (s)</span>
                  <input
                    v-model.number="rule.duration_sec"
                    type="number"
                    min="0.8"
                    max="10"
                    step="0.5"
                    class="w-full rounded-md border border-zinc-800 bg-zinc-900 px-2 py-1 text-xs text-zinc-100"
                  />
                </label>
              </div>
            </article>
          </div>
        </section>
      </div>

      <!-- Columna derecha: Previsualización en vivo -->
      <div class="lg:col-span-5">
        <div class="sticky top-6 space-y-3 rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
          <div class="flex items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-semibold text-zinc-100">Previsualización en vivo</h3>
              <p class="text-[11px] text-zinc-400">Pulsa «Probar» en cualquier regla para ver su animación.</p>
            </div>
            <div class="inline-flex rounded-lg border border-zinc-800 bg-zinc-950 p-0.5 text-xs">
              <button
                type="button"
                class="rounded-md px-2.5 py-1 font-medium transition"
                :class="previewFormat === 'vertical' ? 'bg-zinc-800 text-zinc-100' : 'text-zinc-400'"
                @click="previewFormat = 'vertical'"
              >
                9:16
              </button>
              <button
                type="button"
                class="rounded-md px-2.5 py-1 font-medium transition"
                :class="previewFormat === 'horizontal' ? 'bg-zinc-800 text-zinc-100' : 'text-zinc-400'"
                @click="previewFormat = 'horizontal'"
              >
                16:9
              </button>
            </div>
          </div>

          <div class="flex justify-center">
            <div
              class="relative overflow-hidden rounded-xl border border-zinc-700 bg-gradient-to-b from-zinc-900 via-zinc-950 to-black shadow-2xl transition-all"
              :class="previewFormat === 'vertical' ? 'aspect-[9/16] w-64' : 'aspect-video w-full'"
            >
              <!-- Simulación de frame de curso -->
              <div
                class="absolute inset-x-3 top-1/2 -translate-y-1/2 rounded-lg border border-zinc-800/80 bg-zinc-900/90 p-3 text-center"
              >
                <p class="text-[10px] font-mono uppercase tracking-wider text-zinc-500">Frame de tu curso</p>
                <div class="mt-2 space-y-1.5">
                  <div class="mx-auto h-1.5 w-3/4 rounded bg-zinc-800" />
                  <div class="mx-auto h-1.5 w-1/2 rounded bg-zinc-800" />
                </div>
              </div>

              <!-- Logo fijo -->
              <img
                v-if="logoUrl && brand.logo_always_visible"
                :src="logoUrl"
                alt="Logo preview"
                class="pointer-events-none absolute object-contain"
                :class="previewLogoPositionClasses"
                :style="{ width: `${brand.logo_scale_pct}%`, opacity: brand.logo_opacity }"
              />

              <!-- Acción disparada en vivo -->
              <div
                v-if="activePreviewRule"
                :key="previewAnimKey"
                class="pointer-events-none absolute inset-x-4 flex flex-col items-center gap-1.5"
                :class="[previewRulePositionClass, previewRuleAnimationClass]"
              >
                <div
                  v-if="activePreviewRule.action_type === 'youtube_subscribe'"
                  class="flex w-full max-w-[235px] items-center justify-between gap-2 rounded-2xl border border-zinc-200 bg-white px-2.5 py-2 text-zinc-900 shadow-2xl"
                  :style="{ fontFamily: `&quot;${brand.font_family}&quot;, sans-serif` }"
                >
                  <div class="flex min-w-0 items-center gap-2">
                    <div
                      class="flex h-9 w-9 shrink-0 items-center justify-center overflow-hidden rounded-full bg-zinc-100 ring-1 ring-zinc-200"
                    >
                      <img v-if="logoUrl" :src="logoUrl" alt="Logo" class="h-full w-full object-cover" />
                      <span
                        v-else
                        class="flex h-full w-full items-center justify-center text-xs font-bold text-white"
                        :style="{ backgroundColor: brand.primary_color }"
                      >
                        {{ (brand.channel_name || 'C').slice(0, 1).toUpperCase() }}
                      </span>
                    </div>
                    <div class="min-w-0 leading-tight">
                      <p class="truncate text-[11px] font-bold text-zinc-900">{{ brand.channel_name || 'Mi Canal' }}</p>
                      <p class="truncate text-[9px] text-zinc-500">{{ brand.channel_handle || '@micanal' }}</p>
                    </div>
                  </div>
                  <div class="flex shrink-0 items-center gap-1">
                    <span
                      class="rounded-full px-2.5 py-1 text-[10px] font-bold transition-all duration-200"
                      :class="previewSubscribed ? 'bg-zinc-200 text-zinc-900' : 'bg-red-600 text-white'"
                    >
                      {{ previewSubscribed ? 'Suscrito' : 'Suscribirse' }}
                    </span>
                    <BellRing
                      v-if="previewSubscribed"
                      class="h-4 w-4 transition-all"
                      :class="previewBellActive ? 'text-zinc-900 preview-bell-ring' : 'text-zinc-400'"
                    />
                  </div>
                </div>
                <img
                  v-else-if="activePreviewRule.action_type === 'image_overlay' && activePreviewRule.asset_url"
                  :src="activePreviewRule.asset_url"
                  alt="Ilustración preview"
                  class="h-16 w-16 object-contain drop-shadow-lg"
                />
                <img
                  v-else-if="activePreviewRule.action_type === 'logo_pop' && logoUrl"
                  :src="logoUrl"
                  alt="Logo pop preview"
                  class="h-16 w-16 object-contain drop-shadow-lg"
                />
                <div
                  v-else-if="activePreviewRule.action_type === 'cta_banner'"
                  class="flex items-center gap-2 rounded-lg border-2 px-3 py-1.5 shadow-xl"
                  :style="{
                    backgroundColor: brand.banner_bg_color,
                    borderColor: brand.primary_color,
                    color: brand.accent_color,
                    fontFamily: `&quot;${brand.font_family}&quot;, sans-serif`,
                  }"
                >
                  <img v-if="logoUrl" :src="logoUrl" alt="Logo" class="h-5 w-5 object-contain" />
                  <span class="text-xs font-bold tracking-wide">
                    {{ activePreviewRule.display_text || '¡SUSCRÍBETE!' }}
                  </span>
                </div>
              </div>

              <!-- Subtítulo de muestra -->
              <div
                class="pointer-events-none absolute inset-x-3 text-center font-bold leading-snug"
                :class="previewFormat === 'vertical' ? 'bottom-8' : 'bottom-4'"
                :style="previewSubtitleStyle"
              >
                {{ previewSampleSubtitle }}
              </div>
            </div>
          </div>

          <input
            v-model="previewSampleSubtitle"
            type="text"
            class="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-1.5 text-xs text-zinc-300"
            placeholder="Texto de prueba para subtítulo..."
          />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
@keyframes previewFade {
  0% {
    opacity: 0;
  }
  15% {
    opacity: 1;
  }
  85% {
    opacity: 1;
  }
  100% {
    opacity: 0;
  }
}

@keyframes previewSlideUp {
  0% {
    opacity: 0;
    transform: translateY(20px);
  }
  18% {
    opacity: 1;
    transform: translateY(0);
  }
  85% {
    opacity: 1;
    transform: translateY(0);
  }
  100% {
    opacity: 0;
    transform: translateY(-6px);
  }
}

@keyframes previewPop {
  0% {
    opacity: 0;
    transform: scale(0.7);
  }
  16% {
    opacity: 1;
    transform: scale(1.08);
  }
  28% {
    transform: scale(1);
  }
  85% {
    opacity: 1;
    transform: scale(1);
  }
  100% {
    opacity: 0;
    transform: scale(0.92);
  }
}

.preview-anim-fade {
  animation: previewFade 2.5s ease-in-out forwards;
}

.preview-anim-slide {
  animation: previewSlideUp 2.5s ease-out forwards;
}

.preview-anim-pop {
  animation: previewPop 2.5s ease-out forwards;
}

@keyframes bellRing {
  0%,
  100% {
    transform: rotate(0deg);
  }
  20% {
    transform: rotate(18deg);
  }
  40% {
    transform: rotate(-16deg);
  }
  60% {
    transform: rotate(12deg);
  }
  80% {
    transform: rotate(-8deg);
  }
}

.preview-bell-ring {
  animation: bellRing 0.55s ease-in-out 2;
}
</style>
