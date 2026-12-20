<script setup lang="ts">
import { ExternalLink, Link2, Loader2, Unlink } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import YouTubeLogo from '@/components/icons/YouTubeLogo.vue'
import { ApiError } from '@/services/api'
import {
  disconnectSocialAccount,
  getYouTubeOAuthStatus,
  listSocialAccounts,
  startYouTubeConnect,
} from '@/services/social'
import type { SocialAccount, YouTubeOAuthStatus } from '@/types/social'

const route = useRoute()
const router = useRouter()

const accounts = ref<SocialAccount[]>([])
const youtubeStatus = ref<YouTubeOAuthStatus | null>(null)
const isLoading = ref(false)
const isConnecting = ref(false)
const disconnectingId = ref<number | null>(null)
const errorMessage = ref<string | null>(null)
const successMessage = ref<string | null>(null)

const youtubeAccount = computed(() => accounts.value.find((item) => item.provider === 'youtube') ?? null)
const youtubeConnected = computed(() => youtubeAccount.value?.status === 'connected')
const youtubeStatusLabel = computed(() => {
  if (youtubeAccount.value?.status === 'revoked') return 'Revocado'
  if (youtubeAccount.value?.status === 'expired') return 'Expirado'
  return youtubeConnected.value ? 'Conectado' : 'Revisar'
})

async function loadAll(): Promise<void> {
  isLoading.value = true
  errorMessage.value = null
  try {
    const [accountItems, status] = await Promise.all([listSocialAccounts(), getYouTubeOAuthStatus()])
    accounts.value = accountItems
    youtubeStatus.value = status
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudieron cargar las redes'
  } finally {
    isLoading.value = false
  }
}

async function connectYouTube(): Promise<void> {
  if (isConnecting.value) return
  isConnecting.value = true
  errorMessage.value = null
  try {
    const { auth_url: authUrl } = await startYouTubeConnect()
    window.location.assign(authUrl)
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo iniciar la conexión con YouTube'
    isConnecting.value = false
  }
}

async function disconnect(account: SocialAccount): Promise<void> {
  if (disconnectingId.value !== null) return
  disconnectingId.value = account.id
  errorMessage.value = null
  try {
    await disconnectSocialAccount(account.id)
    accounts.value = accounts.value.filter((item) => item.id !== account.id)
    successMessage.value = 'Cuenta de YouTube desconectada'
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo desconectar la cuenta'
  } finally {
    disconnectingId.value = null
  }
}

function readCallbackQuery(): void {
  const connected = typeof route.query.connected === 'string' ? route.query.connected : null
  const error = typeof route.query.error === 'string' ? route.query.error : null
  if (connected === 'youtube') {
    successMessage.value = 'YouTube vinculado correctamente'
  }
  if (error) {
    errorMessage.value = decodeURIComponent(error)
  }
  if (connected || error) {
    void router.replace({ path: '/redes', query: {} })
  }
}

onMounted(() => {
  readCallbackQuery()
  void loadAll()
})
</script>

<template>
  <div class="mx-auto w-full max-w-[1680px] space-y-5">
    <div>
      <h2 class="text-lg font-semibold text-zinc-100">Redes</h2>
      <p class="text-sm text-zinc-400">Vincula tus cuentas para publicar desde Renders.</p>
    </div>

    <p
      v-if="successMessage"
      class="rounded-lg border border-emerald-500/30 bg-emerald-950/30 p-3 text-xs text-emerald-200"
    >
      {{ successMessage }}
    </p>
    <p v-if="errorMessage" class="rounded-lg border border-rose-500/30 bg-rose-950/30 p-3 text-xs text-rose-200">
      {{ errorMessage }}
    </p>

    <div
      v-if="youtubeStatus && !youtubeStatus.configured"
      class="max-w-xl rounded-xl border border-amber-500/30 bg-amber-950/20 p-4 text-xs leading-relaxed text-amber-100"
    >
      <p class="font-semibold text-amber-200">OAuth de YouTube no está configurado</p>
      <p class="mt-1.5 text-amber-100/90">{{ youtubeStatus.message }}</p>
      <ol class="mt-3 list-decimal space-y-1 pl-4 text-amber-100/80">
        <li>Crea un proyecto en Google Cloud Console y habilita YouTube Data API v3.</li>
        <li>Credenciales → OAuth client ID → tipo Aplicación web.</li>
        <li>
          URI de redirección:
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px] text-amber-50">
            {{ youtubeStatus.redirect_uri }}
          </code>
        </li>
        <li>
          Completa
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">GOOGLE_CLIENT_*</code>
          y
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">TOKEN_ENCRYPTION_KEY</code>
          en
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">.env</code>.
        </li>
      </ol>
    </div>

    <!-- YouTube: fila compacta -->
    <article
      class="flex max-w-xl flex-wrap items-center gap-3 rounded-xl border border-zinc-800 bg-zinc-900/50 px-3 py-2.5"
    >
      <YouTubeLogo :size="22" class="shrink-0" />

      <div v-if="isLoading" class="flex min-w-0 flex-1 items-center gap-2 text-xs text-zinc-400">
        <Loader2 class="h-3.5 w-3.5 animate-spin" />
        Cargando...
      </div>

      <template v-else-if="youtubeAccount">
        <img
          v-if="youtubeAccount.avatar_url"
          :src="youtubeAccount.avatar_url"
          :alt="youtubeAccount.display_name"
          class="h-8 w-8 shrink-0 rounded-full border border-zinc-700 object-cover"
        />
        <div
          v-else
          class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-zinc-700 bg-zinc-950"
        >
          <YouTubeLogo :size="14" />
        </div>

        <div class="min-w-0 flex-1">
          <div class="flex min-w-0 items-center gap-2">
            <p class="truncate text-sm font-medium text-zinc-100">{{ youtubeAccount.display_name }}</p>
            <span
              class="shrink-0 rounded px-1.5 py-0.5 text-[9px] font-semibold uppercase"
              :class="
                youtubeConnected
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'bg-amber-500/15 text-amber-300'
              "
            >
              {{ youtubeStatusLabel }}
            </span>
          </div>
          <p class="truncate text-[11px] text-zinc-500">
            {{ youtubeAccount.handle || youtubeAccount.external_account_id }}
          </p>
          <p v-if="!youtubeConnected" class="mt-1 text-[11px] text-amber-200/90">
            El permiso de YouTube caducó. Vuelve a conectar la cuenta para publicar.
          </p>
        </div>

        <div class="flex shrink-0 items-center gap-1.5">
          <button
            v-if="!youtubeConnected"
            type="button"
            class="inline-flex items-center gap-1 rounded-md bg-[#FF0000] px-2 py-1.5 text-[11px] font-semibold text-white hover:bg-[#e60000] disabled:opacity-40"
            :disabled="isConnecting || !youtubeStatus?.configured"
            @click="connectYouTube"
          >
            <Loader2 v-if="isConnecting" class="h-3 w-3 animate-spin" />
            <Link2 v-else class="h-3 w-3" />
            Reconectar
          </button>
          <a
            v-if="youtubeAccount.channel_url"
            :href="youtubeAccount.channel_url"
            target="_blank"
            rel="noopener"
            class="inline-flex items-center gap-1 rounded-md border border-zinc-800 bg-zinc-950 px-2 py-1.5 text-[11px] text-zinc-300 hover:border-zinc-600 hover:text-zinc-100"
          >
            Canal
            <ExternalLink class="h-3 w-3" />
          </a>
          <button
            type="button"
            class="inline-flex items-center gap-1 rounded-md border border-rose-500/30 bg-rose-950/30 px-2 py-1.5 text-[11px] font-medium text-rose-300 hover:bg-rose-950/60 disabled:opacity-40"
            :disabled="disconnectingId === youtubeAccount.id"
            @click="disconnect(youtubeAccount)"
          >
            <Loader2 v-if="disconnectingId === youtubeAccount.id" class="h-3 w-3 animate-spin" />
            <Unlink v-else class="h-3 w-3" />
            Salir
          </button>
        </div>
      </template>

      <template v-else>
        <div class="min-w-0 flex-1">
          <p class="text-sm font-medium text-zinc-100">YouTube</p>
          <p class="text-[11px] text-zinc-500">Sin vincular · lectura y subida</p>
        </div>
        <button
          type="button"
          class="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-[#FF0000] px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-[#e60000] disabled:opacity-40"
          :disabled="isConnecting || !youtubeStatus?.configured"
          @click="connectYouTube"
        >
          <Loader2 v-if="isConnecting" class="h-3.5 w-3.5 animate-spin" />
          <Link2 v-else class="h-3.5 w-3.5" />
          Conectar
        </button>
      </template>
    </article>

    <div class="grid max-w-xl gap-2 sm:grid-cols-2">
      <div class="rounded-lg border border-dashed border-zinc-800 bg-zinc-900/20 px-3 py-2.5 opacity-55">
        <p class="text-xs font-medium text-zinc-300">TikTok</p>
        <p class="text-[10px] text-zinc-500">Próximamente</p>
      </div>
      <div class="rounded-lg border border-dashed border-zinc-800 bg-zinc-900/20 px-3 py-2.5 opacity-55">
        <p class="text-xs font-medium text-zinc-300">Instagram</p>
        <p class="text-[10px] text-zinc-500">Próximamente</p>
      </div>
    </div>
  </div>
</template>
