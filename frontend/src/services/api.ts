const TOKEN_KEY = 'agente_video_token'

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

function authHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const headers: Record<string, string> = { Accept: 'application/json', ...extra }
  const token = getToken()
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }
  return headers
}

/** Añade access_token a URLs de media/SSE (video, img, EventSource). */
export function withAuthToken(url: string): string {
  const token = getToken()
  if (!token || !url.startsWith('/api/')) {
    return url
  }
  if (url.includes('access_token=')) {
    return url
  }
  const sep = url.includes('?') ? '&' : '?'
  return `${url}${sep}access_token=${encodeURIComponent(token)}`
}

function handleUnauthorized(status: number): void {
  if (status !== 401) return
  localStorage.removeItem(TOKEN_KEY)
  if (window.location.pathname !== '/login') {
    window.location.assign('/login')
  }
}

async function extractErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') {
      return body.detail
    }
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((item: { loc?: unknown[]; msg?: string }) => {
          const field = item.loc?.slice(1).join('.') ?? ''
          return field ? `${field}: ${item.msg ?? 'inválido'}` : (item.msg ?? 'inválido')
        })
        .join(' · ')
    }
  } catch {
    // Respuesta sin JSON: se usa el mensaje genérico.
  }
  return `Error HTTP ${response.status}`
}

async function parseOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    handleUnauthorized(response.status)
    throw new ApiError(response.status, await extractErrorMessage(response))
  }
  return (await response.json()) as T
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(path, { headers: authHeaders() })
  return parseOrThrow<T>(response)
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  })
  return parseOrThrow<T>(response)
}

export async function apiPut<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(path, {
    method: 'PUT',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify(body),
  })
  return parseOrThrow<T>(response)
}

export async function apiPostForm<T>(path: string, formData: FormData): Promise<T> {
  const response = await fetch(path, {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  })
  return parseOrThrow<T>(response)
}

export async function apiDelete(path: string): Promise<void> {
  const response = await fetch(path, {
    method: 'DELETE',
    headers: authHeaders(),
  })
  if (!response.ok) {
    handleUnauthorized(response.status)
    throw new ApiError(response.status, await extractErrorMessage(response))
  }
}
