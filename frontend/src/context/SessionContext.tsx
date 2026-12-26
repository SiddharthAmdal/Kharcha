import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, apiJson, asRecord, getDemoSessionId, getField, getList, type JsonRecord } from '../api/client'
import type { LanguagesResponse } from '../api/types'

export type Language = { code: string; name: string; nativeName?: string }
export type ToastItem = { id: number; title: string; message?: string; tone: 'success' | 'error' | 'info' }
export type ChatMessage = { role: 'user' | 'assistant'; text: string; audio?: string; badge?: string }

type SessionContextValue = {
  sessionId: string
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

function chatStorageKey(sessionId: string) {
  return `kharcha.chat.${sessionId}`
}

function roastStorageKey(sessionId: string) {
  return `kharcha.roast.${sessionId}`
}

function loadStoredChat(sessionId: string): ChatMessage[] {
  try {
    const raw = localStorage.getItem(chatStorageKey(sessionId))
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function loadStoredRoast(sessionId: string): unknown {
  try {
    const raw = localStorage.getItem(roastStorageKey(sessionId))
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const sessionId = useMemo(() => getDemoSessionId(), [])
  const [language, setLanguageState] = useState(initialLanguage)
  const [languages, setLanguages] = useState(fallbackLanguages)
  const [apiOnline, setApiOnline] = useState(false)
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const [chatMessages, setChatMessages] = useState<ChatMessage[]>(() => loadStoredChat(sessionId))
  const [latestRoast, setLatestRoastState] = useState<unknown>(() => loadStoredRoast(sessionId))
  const [ledgerVersion, setLedgerVersion] = useState(0)

  const notify = useCallback((toast: Omit<ToastItem, 'id'>) => {
    const id = Date.now() + Math.random()
    setToasts((current) => [...current, { ...toast, id }])
    window.setTimeout(() => setToasts((current) => current.filter((item) => item.id !== id)), 4600)
  }, [])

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

  const bumpLedgerVersion = useCallback(() => {
    setLedgerVersion((v) => v + 1)
  }, [])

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
    }),
    [sessionId, language, languages, setLanguage, notify, apiOnline, chatMessages, latestRoast, setLatestRoast, clearSessionStorage, ledgerVersion, bumpLedgerVersion],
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
