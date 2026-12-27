export type JsonRecord = Record<string, unknown>

const DEFAULT_API_BASE = import.meta.env.DEV ? 'http://127.0.0.1:8000/api/v1' : '/api/v1'
const rawBase = (import.meta.env.VITE_API_BASE_URL || DEFAULT_API_BASE).replace(/\/$/, '')
export const API_BASE_URL = rawBase.endsWith('/api/v1') ? rawBase : `${rawBase}/api/v1`
export const DEMO_USER_ID = 'kharcha_demo_user'
const AUTH_TOKEN_KEY = 'kharcha.authToken'

export function getAuthToken(): string | null {
  try {
    const token = localStorage.getItem(AUTH_TOKEN_KEY)
    return token && token.trim() ? token.trim() : null
  } catch {
    return null
  }
}

export function setAuthToken(token: string | null) {
  try {
    if (token && token.trim()) {
      localStorage.setItem(AUTH_TOKEN_KEY, token.trim())
    } else {
      localStorage.removeItem(AUTH_TOKEN_KEY)
    }
  } catch {
    /* ignore storage errors */
  }
}

export function getDemoSessionId() {
  return DEMO_USER_ID
}

export class ApiError extends Error {
  status: number
  code?: string
  details?: unknown

  constructor(message: string, status: number, code?: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

type RequestOptions = {
  method?: string
  body?: unknown
  headers?: HeadersInit
  signal?: AbortSignal
}

export async function api<T = JsonRecord>(path: string, options: RequestOptions = {}): Promise<T> {
  const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData
  const headers = new Headers(options.headers)
  const token = getAuthToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  } else {
    headers.set('X-Demo-Session', getDemoSessionId())
  }
  if (options.body !== undefined && !isForm && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path.startsWith('/') ? path : `/${path}`}`, {
      method: options.method || (options.body === undefined ? 'GET' : 'POST'),
      headers,
      body: options.body === undefined ? undefined : isForm ? options.body as FormData : JSON.stringify(options.body),
      signal: options.signal,
      credentials: 'include',
      cache: 'no-store',
    })
  } catch (error) {
    const message = error instanceof Error ? error.message : 'Network connection failed'
    throw new ApiError(`${message}. Check the Kharcha API connection and try again.`, 0, 'NETWORK_ERROR')
  }
  const contentType = response.headers.get('content-type') || ''
  const payload: unknown = contentType.includes('application/json')
    ? await response.json().catch(() => null)
    : await response.text().catch(() => '')
  if (!response.ok) {
    const body = (payload && typeof payload === 'object' ? payload : {}) as JsonRecord
    const code = String(body.error ?? body.code ?? body.error_code ?? '') || undefined
    const detail = body.message ?? body.detail ?? body.error
    const message = code === 'PII_DETECTED' || code === 'RAW_STATEMENT_REJECTED'
      ? 'This looks like a raw bank statement with sensitive details. Please redact it locally or upload a receipt/UPI screenshot instead.'
      : typeof detail === 'string' ? detail : `Request failed (${response.status})`
    throw new ApiError(message, response.status, code, payload)
  }
  return payload as T
}

export function apiJson<T = JsonRecord>(path: string, body: unknown, method = 'POST') {
  return api<T>(path, { method, body })
}

export function apiForm<T = JsonRecord>(path: string, form: FormData, method = 'POST') {
  // Let the browser set the multipart boundary; never supply Content-Type here.
  return api<T>(path, { method, body: form })
}

export function asRecord(value: unknown): JsonRecord {
  return value && typeof value === 'object' && !Array.isArray(value) ? value as JsonRecord : {}
}

export function getField<T = unknown>(value: unknown, ...keys: string[]): T | undefined {
  const record = asRecord(value)
  for (const key of keys) {
    if (record[key] !== undefined && record[key] !== null) return record[key] as T
  }
  return undefined
}

export function getList(value: unknown, ...keys: string[]): unknown[] {
  if (Array.isArray(value)) return value
  const found = getField<unknown>(value, ...keys)
  return Array.isArray(found) ? found : []
}

export function displayText(value: unknown, fallback = '—'): string {
  if (typeof value === 'string' && value.trim()) return value
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return fallback
}

export function formatINR(value: unknown, compact = false): string {
  if (value === undefined || value === null || value === '') return '—'
  const numeric = typeof value === 'number' ? value : Number(value)
  if (!Number.isFinite(numeric)) return displayText(value)
  return new Intl.NumberFormat('en-IN', {
    style: 'currency', currency: 'INR', maximumFractionDigits: 0,
    notation: compact && Math.abs(numeric) >= 100000 ? 'compact' : 'standard',
  }).format(numeric)
}
