<script setup lang="ts">
import { ExternalLink, Link2, Loader2, TvMinimalPlay, Unlink } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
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
      <p class="text-sm text-zinc-400">
        Vincula tus cuentas para publicar desde Renders más adelante. En esta fase solo se conecta YouTube.
      </p>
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
      class="rounded-xl border border-amber-500/30 bg-amber-950/20 p-4 text-xs leading-relaxed text-amber-100"
    >
      <p class="font-semibold text-amber-200">OAuth de YouTube no está configurado</p>
      <p class="mt-1.5 text-amber-100/90">
        {{ youtubeStatus.message }}
      </p>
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
          Genera
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">TOKEN_ENCRYPTION_KEY</code>
          con Fernet y completa
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">GOOGLE_CLIENT_ID</code>
          /
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">GOOGLE_CLIENT_SECRET</code>
          en
          <code class="rounded bg-zinc-950/60 px-1.5 py-0.5 font-mono text-[11px]">.env</code>.
        </li>
        <li>Reinicia el backend y vuelve a esta página.</li>
      </ol>
    </div>

    <article class="max-w-xl overflow-hidden rounded-xl border border-zinc-800 bg-zinc-900/50">
      <div class="flex items-center gap-3 border-b border-zinc-800 px-4 py-3">
        <div
          class="flex h-10 w-10 items-center justify-center rounded-lg border border-rose-500/30 bg-rose-950/40 text-rose-400"
        >
          <TvMinimalPlay class="h-5 w-5" />
        </div>
        <div class="min-w-0 flex-1">
          <h3 class="text-sm font-semibold text-zinc-100">YouTube</h3>
          <p class="text-[11px] text-zinc-500">Google OAuth · scope de lectura y subida</p>
        </div>
        <span
          class="rounded px-2 py-0.5 text-[10px] font-semibold uppercase"
          :class="
            youtubeAccount
              ? 'bg-emerald-500/15 text-emerald-300'
              : 'bg-zinc-950 text-zinc-500'
          "
        >
          {{ youtubeAccount ? 'Conectado' : 'Sin vincular' }}
        </span>
      </div>

      <div class="space-y-3 p-4">
        <div v-if="isLoading" class="flex items-center gap-2 text-xs text-zinc-400">
          <Loader2 class="h-4 w-4 animate-spin" />
          Cargando...
        </div>

        <div v-else-if="youtubeAccount" class="flex items-start gap-3">
          <img
            v-if="youtubeAccount.avatar_url"
            :src="youtubeAccount.avatar_url"
            :alt="youtubeAccount.display_name"
            class="h-12 w-12 rounded-full border border-zinc-700 object-cover"
          />
          <div
            v-else
            class="flex h-12 w-12 items-center justify-center rounded-full border border-zinc-700 bg-zinc-950 text-zinc-500"
          >
            <TvMinimalPlay class="h-5 w-5" />
          </div>
          <div class="min-w-0 flex-1">
            <p class="truncate text-sm font-medium text-zinc-100">{{ youtubeAccount.display_name }}</p>
            <p class="truncate text-xs text-zinc-400">
              {{ youtubeAccount.handle || youtubeAccount.external_account_id }}
            </p>
            <a
              v-if="youtubeAccount.channel_url"
              :href="youtubeAccount.channel_url"
              target="_blank"
              rel="noopener"
              class="mt-1 inline-flex items-center gap-1 text-[11px] text-emerald-400 hover:text-emerald-300"
            >
              Ver canal
              <ExternalLink class="h-3 w-3" />
            </a>
          </div>
        </div>

        <p v-else class="text-xs text-zinc-400">
          Conecta tu canal para poder compartir renders en una siguiente fase.
        </p>

        <div class="flex flex-wrap gap-2 pt-1">
          <button
            v-if="!youtubeAccount"
            type="button"
            class="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-40"
            :disabled="isConnecting || !youtubeStatus?.configured"
            @click="connectYouTube"
          >
            <Loader2 v-if="isConnecting" class="h-3.5 w-3.5 animate-spin" />
            <Link2 v-else class="h-3.5 w-3.5" />
            Conectar YouTube
          </button>

          <button
            v-else
            type="button"
            class="inline-flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-950/30 px-3.5 py-2 text-xs font-medium text-rose-300 hover:bg-rose-950/60 disabled:opacity-40"
            :disabled="disconnectingId === youtubeAccount.id"
            @click="disconnect(youtubeAccount)"
          >
            <Loader2 v-if="disconnectingId === youtubeAccount.id" class="h-3.5 w-3.5 animate-spin" />
            <Unlink v-else class="h-3.5 w-3.5" />
            Desconectar
          </button>
        </div>
      </div>
    </article>

    <div class="grid max-w-xl gap-3 sm:grid-cols-2">
      <div class="rounded-xl border border-dashed border-zinc-800 bg-zinc-900/20 p-4 opacity-60">
        <p class="text-sm font-medium text-zinc-300">TikTok</p>
        <p class="mt-1 text-[11px] text-zinc-500">Próximamente</p>
      </div>
      <div class="rounded-xl border border-dashed border-zinc-800 bg-zinc-900/20 p-4 opacity-60">
        <p class="text-sm font-medium text-zinc-300">Instagram</p>
        <p class="mt-1 text-[11px] text-zinc-500">Próximamente (Business/Creator)</p>
      </div>
    </div>
  </div>
</template>
