import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  api,
  apiJson,
  asRecord,
  DEMO_USER_ID,
  getAuthToken,
  getField,
  getList,
  setAuthToken,
  type JsonRecord,
} from '../api/client'
import type { LanguagesResponse } from '../api/types'
import type { RegretRecord } from '../utils/regretRadar'

export type Language = { code: string; name: string; nativeName?: string }
export type ToastItem = { id: number; title: string; message?: string; tone: 'success' | 'error' | 'info' }
export type ChatMessage = { role: 'user' | 'assistant'; text: string; audio?: string; badge?: string }

export type AuthProfileSummary = {
  monthly_budget: number
  bank_balance: number
  cash_balance: number
  emergency_reserve: number
  preferred_language: string
  goals_count: number
}

export type AuthUser = {
  id: string
  email: string
  name: string
  custom_categories: string[]
  created_at?: string
  profile?: AuthProfileSummary | null
}

type SessionContextValue = {
  sessionId: string
  currentUser: AuthUser | null
  authLoading: boolean
  setAuthenticatedSession: (token: string, user: AuthUser) => void
  refreshAuthUser: () => Promise<void>
  logoutToDemo: () => void
  language: string
  languages: Language[]
  setLanguage: (code: string) => Promise<void>
  notify: (toast: Omit<ToastItem, 'id'>) => void
  apiOnline: boolean
  setApiOnline: (value: boolean) => void
  chatMessages: ChatMessage[]
  setChatMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>
  latestRoast: unknown
  setLatestRoast: (value: unknown) => void
  clearSessionStorage: () => void
  ledgerVersion: number
  bumpLedgerVersion: () => void
  regretItems: RegretRecord[]
}

const fallbackLanguages: Language[] = [
  { code: 'en-IN', name: 'English', nativeName: 'English' },
  { code: 'hi-IN', name: 'Hindi', nativeName: 'हिन्दी' },
  { code: 'ta-IN', name: 'Tamil', nativeName: 'தமிழ்' },
  { code: 'te-IN', name: 'Telugu', nativeName: 'తెలుగు' },
  { code: 'kn-IN', name: 'Kannada', nativeName: 'ಕನ್ನಡ' },
  { code: 'ml-IN', name: 'Malayalam', nativeName: 'മലയാളം' },
  { code: 'mr-IN', name: 'Marathi', nativeName: 'मराठी' },
  { code: 'bn-IN', name: 'Bengali', nativeName: 'বাংলা' },
  { code: 'gu-IN', name: 'Gujarati', nativeName: 'ગુજરાતી' },
  { code: 'pa-IN', name: 'Punjabi', nativeName: 'ਪੰਜਾਬੀ' },
  { code: 'od-IN', name: 'Odia', nativeName: 'ଓଡ଼ିଆ' },
]

const Context = createContext<SessionContextValue | null>(null)

function initialLanguage() {
  try { return localStorage.getItem('kharcha.language') || 'en-IN' }
  catch { return 'en-IN' }
}

function chatStorageKey(scopeId: string) {
  return `kharcha.chat.${scopeId}`
}

function roastStorageKey(scopeId: string) {
  return `kharcha.roast.${scopeId}`
}

function loadStoredChat(scopeId: string): ChatMessage[] {
  try {
    const raw = localStorage.getItem(chatStorageKey(scopeId))
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function loadStoredRoast(scopeId: string): unknown {
  try {
    const raw = localStorage.getItem(roastStorageKey(scopeId))
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null)
  const [authLoading, setAuthLoading] = useState<boolean>(() => Boolean(getAuthToken()))
  const sessionId = currentUser?.id || DEMO_USER_ID

  const [language, setLanguageState] = useState(initialLanguage)
  const [languages, setLanguages] = useState(fallbackLanguages)
  const [apiOnline, setApiOnline] = useState(false)
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>(() => loadStoredChat(DEMO_USER_ID))
  const [latestRoast, setLatestRoastState] = useState<unknown>(() => loadStoredRoast(DEMO_USER_ID))
  const [ledgerVersion, setLedgerVersion] = useState(0)
  const [regretItems, setRegretItems] = useState<RegretRecord[]>([])
  const lastFocusSyncRef = useRef<number>(0)

  const notify = useCallback((toast: Omit<ToastItem, 'id'>) => {
    const id = Date.now() + Math.random()
    setToasts((current) => [...current, { ...toast, id }])
    window.setTimeout(() => setToasts((current) => current.filter((item) => item.id !== id)), 4600)
  }, [])

  const bumpLedgerVersion = useCallback(() => {
    setLedgerVersion((v) => v + 1)
  }, [])

  // Reload chat & roast history cleanly whenever active user/demo scope switches
  useEffect(() => {
    setChatMessages(loadStoredChat(sessionId))
    setLatestRoastState(loadStoredRoast(sessionId))
  }, [sessionId])

  useEffect(() => {
    try {
      // Omit large base64 audio strings from localStorage so quota never overflows
      const compact = chatMessages.slice(-40).map(({ role, text, badge }) => ({ role, text, badge }))
      localStorage.setItem(chatStorageKey(sessionId), JSON.stringify(compact))
    } catch { /* ignore storage quota */ }
  }, [chatMessages, sessionId])

  const setLatestRoast = useCallback((value: unknown) => {
    setLatestRoastState(value)
    try {
      if (value && typeof value === 'object') {
        const copy = { ...(value as Record<string, unknown>) }
        delete copy.audio_base64
        localStorage.setItem(roastStorageKey(sessionId), JSON.stringify(copy))
      } else {
        localStorage.removeItem(roastStorageKey(sessionId))
      }
    } catch { /* ignore */ }
  }, [sessionId])

  const clearSessionStorage = useCallback(() => {
    setChatMessages([])
    setLatestRoastState(null)
    try {
      localStorage.removeItem(chatStorageKey(sessionId))
      localStorage.removeItem(roastStorageKey(sessionId))
      localStorage.removeItem('kharcha.clonedVoiceId')
      localStorage.removeItem('kharcha.clonedVoiceLabel')
    } catch { /* ignore */ }
  }, [sessionId])

  const syncActiveCaller = useCallback(() => {
    void apiJson('/voice-tools/active-caller', {}).catch(() => { /* best-effort handoff */ })
  }, [])

  const refreshAuthUser = useCallback(async () => {
    const token = getAuthToken()
    if (!token) {
      setCurrentUser(null)
      setAuthLoading(false)
      return
    }
    setAuthLoading(true)
    try {
      const data = await api<{ user: AuthUser }>('/auth/me')
      if (data?.user?.id) {
        setCurrentUser(data.user)
        if (data.user.profile?.preferred_language) {
          setLanguageState(data.user.profile.preferred_language)
        }
        syncActiveCaller()
      } else {
        setAuthToken(null)
        setCurrentUser(null)
      }
    } catch {
      setAuthToken(null)
      setCurrentUser(null)
    } finally {
      setAuthLoading(false)
    }
  }, [syncActiveCaller])

  const setAuthenticatedSession = useCallback((token: string, user: AuthUser) => {
    setAuthToken(token)
    setCurrentUser(user)
    if (user.profile?.preferred_language) {
      setLanguageState(user.profile.preferred_language)
    }
    setLedgerVersion((v) => v + 1)
    syncActiveCaller()
  }, [syncActiveCaller])

  const logoutToDemo = useCallback(() => {
    void apiJson('/auth/logout', {}).catch(() => { /* best-effort server handoff clear */ })
    setAuthToken(null)
    setCurrentUser(null)
    try {
      localStorage.removeItem('kharcha.clonedVoiceId')
      localStorage.removeItem('kharcha.clonedVoiceLabel')
    } catch { /* ignore */ }
    setLedgerVersion((v) => v + 1)
    syncActiveCaller()
    notify({ title: 'Logged out', message: 'Switched back to Aarav’s demo ledger.', tone: 'info' })
  }, [notify, syncActiveCaller])

  useEffect(() => {
    void refreshAuthUser()
  }, [refreshAuthUser])

  // Auto-sync dashboard/shield/ledger on window focus (e.g. right after a Call Kharcha session)
  useEffect(() => {
    const onFocus = () => {
      const now = Date.now()
      if (now - lastFocusSyncRef.current > 3000) {
        lastFocusSyncRef.current = now
        setLedgerVersion((v) => v + 1)
      }
    }
    window.addEventListener('focus', onFocus)
    return () => window.removeEventListener('focus', onFocus)
  }, [])

  useEffect(() => {
    api<JsonRecord>('/insights/regrets')
      .then((data) => {
        const recent = getList(data, 'recent_regrets')
        const parsed: RegretRecord[] = recent
          .map((entry) => {
            const r = asRecord(entry)
            return {
              transaction_id: r.transaction_id ? String(r.transaction_id) : undefined,
              merchant: String(r.merchant || ''),
              amount: Number(r.amount || 0),
              category: r.category ? String(r.category) : undefined,
              date: r.date ? String(r.date) : undefined,
              note: typeof r.note === 'string' ? r.note : null,
            }
          })
          .filter((item) => item.merchant && item.amount > 0)
        setRegretItems(parsed)
      })
      .catch(() => setRegretItems([]))
  }, [sessionId, ledgerVersion])

  useEffect(() => {
    api<LanguagesResponse>('/languages')
      .then((data) => {
        const items = getList(data, 'languages', 'items', 'data')
        const mapped = items.map((item) => {
          if (typeof item === 'string') return { code: item, name: item }
          const row = asRecord(item)
          return {
            code: String(getField(row, 'code', 'language_code', 'locale') || ''),
            name: String(getField(row, 'name', 'label', 'language_name') || ''),
            nativeName: String(getField(row, 'native_name', 'nativeName') || ''),
          }
        }).filter((item) => item.code && item.name)
        if (mapped.length) {
          const merged = new Map(fallbackLanguages.map((item) => [item.code, item]))
          mapped.forEach((item) => {
            const known = merged.get(item.code)
            merged.set(item.code, { ...known, ...item, name: item.name === item.code && known ? known.name : item.name, nativeName: item.nativeName || known?.nativeName })
          })
          setLanguages([...merged.values()])
        }
        setApiOnline(true)
      })
      .catch(() => setApiOnline(false))
  }, [])

  const setLanguage = useCallback(async (code: string) => {
    await apiJson<JsonRecord>('/profile/language', { preferred_language: code }, 'PATCH')
    setLanguageState(code)
    try { localStorage.setItem('kharcha.language', code) } catch { /* private browsing */ }
    notify({ title: 'Language updated', message: languages.find((item) => item.code === code)?.name, tone: 'success' })
  }, [languages, notify])

  const value = useMemo(
    () => ({
      sessionId,
      currentUser,
      authLoading,
      setAuthenticatedSession,
      refreshAuthUser,
      logoutToDemo,
      language,
      languages,
      setLanguage,
      notify,
      apiOnline,
      setApiOnline,
      chatMessages,
      setChatMessages,
      latestRoast,
      setLatestRoast,
      clearSessionStorage,
      ledgerVersion,
      bumpLedgerVersion,
      regretItems,
    }),
    [
      sessionId,
      currentUser,
      authLoading,
      setAuthenticatedSession,
      refreshAuthUser,
      logoutToDemo,
      language,
      languages,
      setLanguage,
      notify,
      apiOnline,
      chatMessages,
      latestRoast,
      setLatestRoast,
      clearSessionStorage,
      ledgerVersion,
      bumpLedgerVersion,
      regretItems,
    ],
  )

  return <Context.Provider value={value}>
    {children}
    <div className="toast-stack" aria-live="polite" aria-atomic="false">
      {toasts.map((toast) => <div className={`toast toast-${toast.tone}`} key={toast.id}>
        <span className="toast-dot" />
        <div><strong>{toast.title}</strong>{toast.message && <p>{toast.message}</p>}</div>
      </div>)}
    </div>
  </Context.Provider>
}

export function useSession() {
  const value = useContext(Context)
  if (!value) throw new Error('useSession must be used inside SessionProvider')
  return value
}
