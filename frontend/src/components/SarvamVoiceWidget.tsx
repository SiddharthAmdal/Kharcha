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
  const [attentionPulse, setAttentionPulse] = useState(false)
  const [syncEvents, setSyncEvents] = useState<string[]>([])
  const lastSigRef = useRef<LiveSnapshotSig | null>(null)
  const hostRef = useRef<HTMLDivElement | null>(null)
  const attentionTimerRef = useRef<number | null>(null)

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

  // Style the shadow-DOM widget in Kharcha's high-contrast neo-brutalist theme
  useEffect(() => {
    const injectShadowTheme = () => {
      const widget = hostRef.current?.querySelector('sarvam-widget') as (HTMLElement & { shadowRoot: ShadowRoot | null }) | null
      const sr = widget?.shadowRoot
      if (!sr) return false
      let style = sr.querySelector('style[data-kharcha-widget-theme]') as HTMLStyleElement | null
      if (!style) {
        style = document.createElement('style')
        style.setAttribute('data-kharcha-widget-theme', '1')
        sr.appendChild(style)
      }
      style.textContent = `
        @keyframes kharcha-ambient-pulse {
          0%, 100% {
            box-shadow: 6px 6px 0 #ff6b35, 0 0 0 0 rgba(255, 107, 53, 0.36);
          }
          50% {
            box-shadow: 6px 6px 0 #ff6b35, 0 0 0 10px rgba(255, 107, 53, 0);
          }
        }
        @keyframes kharcha-attention-bounce {
          0%, 100% { transform: translateY(0) scale(1); }
          20% { transform: translateY(-10px) scale(1.03); }
          45% { transform: translateY(0) scale(1); }
          70% { transform: translateY(-6px) scale(1.02); }
        }
        #sarvam-widget-container [role="dialog"],
        #sarvam-widget-container > div > div {
          background: #FFF7E6 !important;
          border: 2.5px solid #18181b !important;
          border-radius: 16px !important;
          box-shadow: 6px 6px 0 #ff6b35 !important;
          transition: transform 0.16s ease, box-shadow 0.16s ease !important;
        }
        :host(:not([data-call-active="true"])) #sarvam-widget-container > div > div {
          animation: kharcha-ambient-pulse 2.8s ease-in-out infinite !important;
        }
        :host([data-attention="true"]) #sarvam-widget-container > div > div,
        :host([data-attention="true"]) #sarvam-widget-container > div > button {
          animation: kharcha-attention-bounce 0.75s ease-in-out 2 !important;
          box-shadow: 6px 6px 0 #ff6b35, 0 0 0 6px rgba(255, 107, 53, 0.45) !important;
        }
        #sarvam-widget-container button:not([aria-label*="close" i]):not([aria-label*="collapse" i]):not([aria-label*="minimize" i]) {
          background: #ff6b35 !important;
          color: #ffffff !important;
          border: 2px solid #18181b !important;
          box-shadow: 3px 3px 0 #18181b !important;
          font-weight: 700 !important;
          transition: transform 0.14s ease, box-shadow 0.14s ease, background 0.14s ease !important;
        }
        #sarvam-widget-container button:not([aria-label*="close" i]):not([aria-label*="collapse" i]):not([aria-label*="minimize" i]):hover {
          background: #f25a24 !important;
          transform: translate(-2px, -2px) !important;
          box-shadow: 5px 5px 0 #18181b !important;
        }
        #sarvam-widget-container button:not([aria-label*="close" i]):not([aria-label*="collapse" i]):not([aria-label*="minimize" i]):active {
          transform: translate(2px, 2px) !important;
          box-shadow: none !important;
        }
        @media (prefers-reduced-motion: reduce) {
          :host(:not([data-call-active="true"])) #sarvam-widget-container > div > div,
          :host([data-attention="true"]) #sarvam-widget-container > div > div,
          :host([data-attention="true"]) #sarvam-widget-container > div > button {
            animation: none !important;
          }
        }
      `
      return true
    }

    if (injectShadowTheme()) return
    const timer = window.setInterval(() => {
      if (injectShadowTheme()) window.clearInterval(timer)
    }, 500)
    return () => window.clearInterval(timer)
  }, [activeUserId])

  // Sync live state flags onto <sarvam-widget> DOM attributes without remounting
  useEffect(() => {
    const widget = hostRef.current?.querySelector('sarvam-widget')
    if (!widget) return
    widget.setAttribute('data-call-active', callActive ? 'true' : 'false')
    widget.setAttribute('data-attention', attentionPulse ? 'true' : 'false')
  }, [callActive, attentionPulse, activeUserId])

  // Top-bar "Call Kharcha" eye-level trigger: clicks the Shadow DOM CTA or falls back to a 1.5s attention bounce
  useEffect(() => {
    const triggerAttention = () => {
      setAttentionPulse(true)
      if (attentionTimerRef.current) window.clearTimeout(attentionTimerRef.current)
      attentionTimerRef.current = window.setTimeout(() => {
        setAttentionPulse(false)
      }, 1500)
    }

    const handleTrigger = () => {
      void apiJson('/voice-tools/active-caller', {}).catch(() => { /* best-effort handoff */ })
      const widget = hostRef.current?.querySelector('sarvam-widget') as (HTMLElement & { shadowRoot: ShadowRoot | null }) | null
      const sr = widget?.shadowRoot
      if (sr) {
        const buttons = Array.from(sr.querySelectorAll('button'))
        const primaryBtn =
          buttons.find((btn) => /call|begin|start|kharcha|talk/i.test(btn.textContent || '')) ||
          buttons.find((btn) => !/close|collapse|minimize/i.test(btn.getAttribute('aria-label') || ''))
        if (primaryBtn) {
          primaryBtn.click()
          return
        }
      }
      triggerAttention()
    }

    window.addEventListener('kharcha-trigger-call', handleTrigger)
    return () => {
      window.removeEventListener('kharcha-trigger-call', handleTrigger)
      if (attentionTimerRef.current) window.clearTimeout(attentionTimerRef.current)
    }
  }, [])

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
        className={`voice-widget-host ${callActive ? 'voice-widget-elevated' : ''} ${attentionPulse ? 'voice-widget-attention' : ''}`}
      >
        {!callActive && (
          <div
            className={`voice-eyebrow-badge ${attentionPulse ? 'voice-eyebrow-attention' : ''}`}
            aria-hidden="true"
          >
            <span className="voice-eyebrow-dot" />
            <span>LIVE VOICE CO-PILOT · TALK NOW</span>
          </div>
        )}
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
