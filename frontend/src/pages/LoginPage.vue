<script setup lang="ts">
import { Clapperboard, Loader2, Lock, Mail, User } from '@lucide/vue'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/services/api'
import { getLoginInfo } from '@/services/auth'
import { useAuthStore } from '@/stores/auth'
import type { LoginInfo } from '@/types/auth'

const router = useRouter()
const auth = useAuthStore()

const username = ref('')
const password = ref('')
const info = ref<LoginInfo | null>(null)
const errorMessage = ref<string | null>(null)
const isSubmitting = ref(false)
const isLoadingInfo = ref(true)

onMounted(async () => {
  try {
    info.value = await getLoginInfo()
  } catch {
    info.value = {
      registration_open: false,
      provider_contact_email: 'player.b.1996@gmail.com',
      message: 'No hay registro público. Para obtener un usuario contacta al proveedor: player.b.1996@gmail.com',
    }
  } finally {
    isLoadingInfo.value = false
  }
})

async function onSubmit(): Promise<void> {
  if (isSubmitting.value) return
  errorMessage.value = null
  isSubmitting.value = true
  try {
    await auth.login(username.value.trim(), password.value)
    await router.replace({ name: 'summary' })
  } catch (error) {
    errorMessage.value = error instanceof ApiError ? error.message : 'No se pudo iniciar sesión'
  } finally {
    isSubmitting.value = false
  }
}
</script>

<template>
  <div class="relative flex min-h-screen items-center justify-center overflow-hidden bg-zinc-950 px-4 py-10 text-zinc-100">
    <div
      class="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(16,185,129,0.12),_transparent_55%),radial-gradient(ellipse_at_bottom,_rgba(24,24,27,1),_#09090b)]"
    />

    <div class="relative w-full max-w-md space-y-5">
      <div class="flex items-center gap-3">
        <div
          class="flex h-11 w-11 items-center justify-center rounded-xl border border-emerald-500/30 bg-emerald-500/15 text-emerald-400"
        >
          <Clapperboard class="h-5 w-5" />
        </div>
        <div>
          <h1 class="text-lg font-semibold tracking-tight">Video AI Agent</h1>
          <p class="text-xs text-zinc-400">Acceso privado</p>
        </div>
      </div>

      <form
        class="space-y-4 rounded-2xl border border-zinc-800 bg-zinc-900/70 p-5 shadow-[0_20px_60px_rgba(0,0,0,0.35)] backdrop-blur"
        @submit.prevent="onSubmit"
      >
        <div>
          <h2 class="text-base font-semibold text-zinc-100">Iniciar sesión</h2>
          <p class="mt-1 text-xs text-zinc-400">Usa el usuario y la clave que te asignó el proveedor.</p>
        </div>

        <label class="block space-y-1.5">
          <span class="text-xs font-medium text-zinc-300">Usuario</span>
          <div class="relative">
            <User class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              v-model="username"
              type="text"
              autocomplete="username"
              required
              class="w-full rounded-lg border border-zinc-700 bg-zinc-950 py-2.5 pl-10 pr-3 text-sm text-zinc-100 outline-none ring-emerald-500/40 placeholder:text-zinc-600 focus:ring-2"
              placeholder="tu_usuario"
            />
          </div>
        </label>

        <label class="block space-y-1.5">
          <span class="text-xs font-medium text-zinc-300">Clave</span>
          <div class="relative">
            <Lock class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
            <input
              v-model="password"
              type="password"
              autocomplete="current-password"
              required
              class="w-full rounded-lg border border-zinc-700 bg-zinc-950 py-2.5 pl-10 pr-3 text-sm text-zinc-100 outline-none ring-emerald-500/40 placeholder:text-zinc-600 focus:ring-2"
              placeholder="••••••••"
            />
          </div>
        </label>

        <p
          v-if="errorMessage"
          class="rounded-lg border border-rose-500/30 bg-rose-950/40 px-3 py-2 text-xs text-rose-200"
        >
          {{ errorMessage }}
        </p>

        <button
          type="submit"
          class="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 py-2.5 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 disabled:opacity-50"
          :disabled="isSubmitting"
        >
          <Loader2 v-if="isSubmitting" class="h-4 w-4 animate-spin" />
          Entrar
        </button>
      </form>

      <div class="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 text-xs leading-relaxed text-zinc-400">
        <p class="font-medium text-zinc-300">¿No tienes usuario?</p>
        <p v-if="isLoadingInfo" class="mt-1">Cargando...</p>
        <template v-else>
          <p class="mt-1">
            {{ info?.message || 'No hay registro público. Contacta al proveedor.' }}
          </p>
          <a
            v-if="info?.provider_contact_email"
            :href="`mailto:${info.provider_contact_email}`"
            class="mt-2 inline-flex items-center gap-1.5 text-emerald-400 hover:text-emerald-300"
          >
            <Mail class="h-3.5 w-3.5" />
            {{ info.provider_contact_email }}
          </a>
        </template>
      </div>
    </div>
  </div>
</template>
