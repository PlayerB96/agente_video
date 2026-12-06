import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

import { fetchMe, login as loginRequest } from '@/services/auth'
import type { AuthUser } from '@/types/auth'

const TOKEN_KEY = 'agente_video_token'

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))
  const user = ref<AuthUser | null>(null)
  const bootstrapped = ref(false)

  const isAuthenticated = computed(() => Boolean(token.value))

  function setSession(accessToken: string, nextUser: AuthUser): void {
    token.value = accessToken
    user.value = nextUser
    localStorage.setItem(TOKEN_KEY, accessToken)
  }

  function clearSession(): void {
    token.value = null
    user.value = null
    localStorage.removeItem(TOKEN_KEY)
  }

  async function login(username: string, password: string): Promise<void> {
    const response = await loginRequest(username, password)
    setSession(response.access_token, response.user)
  }

  function logout(): void {
    clearSession()
  }

  async function bootstrap(): Promise<void> {
    if (!token.value) {
      bootstrapped.value = true
      return
    }
    try {
      user.value = await fetchMe()
    } catch {
      clearSession()
    } finally {
      bootstrapped.value = true
    }
  }

  return {
    token,
    user,
    bootstrapped,
    isAuthenticated,
    login,
    logout,
    bootstrap,
  }
})
