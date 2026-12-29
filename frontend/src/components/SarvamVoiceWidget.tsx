import { createElement, useCallback, useEffect, useRef, useState } from 'react'
import { CheckCircle2, Radio, RefreshCw, X } from 'lucide-react'
import { api, apiJson, asRecord, DEMO_USER_ID, formatINR, getField, getList } from '../api/client'
import type { DashboardResponse } from '../api/types'
import { useSession } from '../context/SessionContext'

const SARVAM_RUNTIME_PREFIX = 'https://apps.sarvam.ai/api/app-runtime/'

type LiveSnapshotSig = {
  safeToSpend: number
  bankBalance: number
  cashBalance: number
  shieldCount: number
  owedToYou: number
  youOwe: number
  latestTxnId: string
}

function extractSnapshotSig(data: unknown): LiveSnapshotSig | null {
  const dash = asRecord(data)
  const snap = asRecord(getField(dash, 'snapshot') || dash)
  const safe = Number(getField(snap, 'safe_to_spend'))
  if (!Number.isFinite(safe)) return null
  const shield = asRecord(getField(dash, 'shield_summary'))
  const txns = getList(dash, 'recent_transactions')
  const latestTxnId = txns[0] ? String(getField(txns[0], 'id') || '') : ''
  return {
    safeToSpend: safe,
    bankBalance: Number(getField(snap, 'bank_balance') || 0),
    cashBalance: Number(getField(snap, 'cash_balance') || 0),
    shieldCount: Number(getField(shield, 'active_cooling_count') || 0),
    owedToYou: Number(getField(dash, 'total_owed_to_you') || 0),
    youOwe: Number(getField(dash, 'total_you_owe') || 0),
    latestTxnId,
  }
}

export function SarvamVoiceWidget() {
  const { currentUser, bumpLedgerVersion, notify } = useSession()
  const [callActive, setCallActive] = useState(false)
  const [syncEvents, setSyncEvents] = useState<string[]>([])
  const lastSigRef = useRef<LiveSnapshotSig | null>(null)
  const hostRef = useRef<HTMLDivElement | null>(null)

  const sessionEndpoint =
    (import.meta.env.VITE_SARVAM_SESSION_ENDPOINT as string | undefined)?.trim() || '/api/sarvam/'
  const normalizedEndpoint = sessionEndpoint.endsWith('/') ? sessionEndpoint : `${sessionEndpoint}/`
  const appId =
    (import.meta.env.VITE_SARVAM_APP_ID as string | undefined)?.trim() ||
    (import.meta.env.VITE_SARVAM_AGENT_APP_ID as string | undefined)?.trim() ||
    'Kharcha-Co--ab64af69-2539'
  const orgId =
    (import.meta.env.VITE_SARVAM_ORG_ID as string | undefined)?.trim() ||
    '01a2a74b-84a1-7316-bd14-d54a1318bc6f'
  const workspaceId =
    (import.meta.env.VITE_SARVAM_WORKSPACE_ID as string | undefined)?.trim() ||
    '01a2a74b-84ab-7381-88f8-cc2f7bd45d62'
  const activeUserId = currentUser?.id || DEMO_USER_ID
  const buttonText =
    (import.meta.env.VITE_SARVAM_BUTTON_TEXT as string | undefined)?.trim() ||
    'Call Kharcha'
  const interactionType =
    (import.meta.env.VITE_SARVAM_INTERACTION_TYPE as string | undefined)?.trim() ||
    'call'
  const logoUrl =
    (import.meta.env.VITE_SARVAM_LOGO_URL as string | undefined)?.trim() ||
    '/favicon.png'

  const pollAndSync = useCallback(async (silentBaseline = false) => {
    try {
      const data = await api<DashboardResponse>('/dashboard')
      const next = extractSnapshotSig(data)
      if (!next) return
      const prev = lastSigRef.current
      lastSigRef.current = next
      if (silentBaseline || !prev) return

      const diffs: string[] = []
      if (Math.abs(next.safeToSpend - prev.safeToSpend) >= 0.01) {
        diffs.push(`Safe-to-Spend → ${formatINR(next.safeToSpend)}`)
      }
      if (next.shieldCount !== prev.shieldCount) {
        diffs.push(`Impulse Shield → ${next.shieldCount} active`)
      }
      if (Math.abs(next.owedToYou - prev.owedToYou) >= 0.01 || Math.abs(next.youOwe - prev.youOwe) >= 0.01) {
        diffs.push('Udhaar splits updated')
      }
      if (next.latestTxnId !== prev.latestTxnId && !diffs.length) {
        diffs.push('Ledger transactions updated')
      }

      if (diffs.length) {
        const msg = diffs.join(' · ')
        setSyncEvents((existing) => [msg, ...existing].slice(0, 4))
        bumpLedgerVersion()
        notify({ title: 'Synced update from Call Kharcha', message: msg, tone: 'success' })
      }
    } catch {
      /* ignore transient poll error */
    }
  }, [bumpLedgerVersion, notify])

  // Style the shadow-DOM widget in Kharcha's neo-brutalist theme so it stands out cleanly
  useEffect(() => {
    const injectShadowTheme = () => {
      const widget = hostRef.current?.querySelector('sarvam-widget') as (HTMLElement & { shadowRoot: ShadowRoot | null }) | null
      const sr = widget?.shadowRoot
      if (!sr) return false
      if (!sr.querySelector('style[data-kharcha-widget-theme]')) {
        const style = document.createElement('style')
        style.setAttribute('data-kharcha-widget-theme', '1')
        style.textContent = `
          #sarvam-widget-container button,
          #sarvam-widget-container [role="dialog"],
          #sarvam-widget-container > div > div {
            border: 2px solid #18181b !important;
            box-shadow: 4px 4px 0 #ff6b35 !important;
          }
        `
        sr.appendChild(style)
      }
      return true
    }

    if (injectShadowTheme()) return
    const timer = window.setInterval(() => {
      if (injectShadowTheme()) window.clearInterval(timer)
    }, 500)
    return () => window.clearInterval(timer)
  }, [activeUserId])

  // Upstream bug in @sarvam/voice-agents-embed@1.0.0: rewrite runtime fetch URLs to our
  // same-origin server passthrough AND detect when a live call starts (without remounting widget).
  useEffect(() => {
    const originalFetch = window.fetch.bind(window)
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl =
        typeof input === 'string'
          ? input
          : input instanceof URL
            ? input.toString()
            : input.url
      if (rawUrl.startsWith(SARVAM_RUNTIME_PREFIX)) {
        const rewrittenUrl = `${normalizedEndpoint}${rawUrl.slice(SARVAM_RUNTIME_PREFIX.length)}`
        const nextHeaders = new Headers(
          init?.headers ?? (input instanceof Request ? input.headers : undefined)
        )
        nextHeaders.delete('X-API-Key')
        nextHeaders.delete('x-api-key')

        // Signed WebSocket URL fetch indicates a live Call Kharcha session is starting
        if (rawUrl.includes('/url')) {
          setSyncEvents([])
          setCallActive(true)
          void pollAndSync(true)
        }
        return originalFetch(rewrittenUrl, { ...init, headers: nextHeaders })
      }
      return originalFetch(input, init)
    }
    return () => {
      window.fetch = originalFetch
    }
  }, [normalizedEndpoint, pollAndSync])

  // Poll dashboard every 3s strictly while callActive is true; pause completely when idle
  useEffect(() => {
    if (!callActive) return
    const id = window.setInterval(() => {
      void pollAndSync(false)
    }, 3000)
    return () => window.clearInterval(id)
  }, [callActive, pollAndSync])

  // Refresh active-caller TTL on widget interaction & trigger immediate sync on pointerup
  useEffect(() => {
    const handlePointerDown = (event: Event) => {
      const target = event.target as HTMLElement | null
      if (target && target.tagName?.toLowerCase() === 'sarvam-widget') {
        void apiJson('/voice-tools/active-caller', {}).catch(() => { /* best-effort handoff */ })
      }
    }
    const handlePointerUp = (event: Event) => {
      const target = event.target as HTMLElement | null
      if (target && target.tagName?.toLowerCase() === 'sarvam-widget') {
        window.setTimeout(() => {
          void pollAndSync(false)
          bumpLedgerVersion()
        }, 1200)
      }
    }
    window.addEventListener('pointerdown', handlePointerDown)
    window.addEventListener('pointerup', handlePointerUp)
    return () => {
      window.removeEventListener('pointerdown', handlePointerDown)
      window.removeEventListener('pointerup', handlePointerUp)
    }
  }, [bumpLedgerVersion, pollAndSync])

  const exitSpotlight = () => {
    setCallActive(false)
    void pollAndSync(false)
    bumpLedgerVersion()
  }

  return (
    <>
      {callActive && (
        <>
          <div className="voice-spotlight-backdrop" aria-hidden="true" onClick={exitSpotlight} />
          <aside className="voice-spotlight-panel" role="status" aria-live="polite">
            <div className="voice-spotlight-head">
              <span className="voice-live-indicator">
                <span className="voice-pulse-dot" />
                <Radio size={14} />
                <strong>Live Call Active · Listening &amp; Syncing</strong>
              </span>
              <div className="voice-spotlight-controls">
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => void pollAndSync(false)}
                >
                  <RefreshCw size={12} /> Sync now
                </button>
                <button
                  type="button"
                  className="icon-button"
                  onClick={exitSpotlight}
                  aria-label="Close call spotlight"
                  title="Minimize spotlight"
                >
                  <X size={16} />
                </button>
              </div>
            </div>
            <p className="voice-spotlight-sub">
              Ask Kharcha to check affordability, log or delete a voice expense, add a friend split, or lock an item in your 48-hour Impulse Shield. Your dashboard updates automatically every 3 seconds.
            </p>
            {syncEvents.length > 0 && (
              <div className="voice-live-feed">
                {syncEvents.map((ev, idx) => (
                  <div className="voice-live-event" key={idx}>
                    <CheckCircle2 size={13} />
                    <span>{ev}</span>
                  </div>
                ))}
              </div>
            )}
          </aside>
        </>
      )}
      <div
        ref={hostRef}
        className={`voice-widget-host ${callActive ? 'voice-widget-elevated' : ''}`}
      >
        {createElement('sarvam-widget', {
          key: activeUserId,
          'base-url': normalizedEndpoint,
          'session-endpoint': normalizedEndpoint,
          'api-key': 'server-proxy',
          'app-id': appId,
          'org-id': orgId,
          'workspace-id': workspaceId,
          'user-id': activeUserId,
          'button-text': buttonText,
          'interaction-type': interactionType,
          'logo-url': logoUrl,
          position: 'bottom-right',
        })}
      </div>
    </>
  )
}
