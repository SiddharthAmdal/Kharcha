import { createElement, useEffect } from 'react'
import { apiJson, DEMO_USER_ID } from '../api/client'
import { useSession } from '../context/SessionContext'

const SARVAM_RUNTIME_PREFIX = 'https://apps.sarvam.ai/api/app-runtime/'

export function SarvamVoiceWidget() {
  const { currentUser, bumpLedgerVersion } = useSession()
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

  // Upstream bug in @sarvam/voice-agents-embed@1.0.0: the widget destructures `baseUrl`
  // from attributes but never forwards it to the internal SDK call, so it always fetches
  // `https://apps.sarvam.ai/api/app-runtime/...` directly. Rewrite only those runtime URLs
  // to our server-side passthrough (`normalizedEndpoint`) so X-API-Key stays strictly server-side.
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
        return originalFetch(rewrittenUrl, { ...init, headers: nextHeaders })
      }
      return originalFetch(input, init)
    }
    return () => {
      window.fetch = originalFetch
    }
  }, [normalizedEndpoint])

  // Refresh active-caller TTL on widget click, and refresh dashboard/ledger shortly after interaction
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
        window.setTimeout(() => bumpLedgerVersion(), 1200)
      }
    }
    window.addEventListener('pointerdown', handlePointerDown)
    window.addEventListener('pointerup', handlePointerUp)
    return () => {
      window.removeEventListener('pointerdown', handlePointerDown)
      window.removeEventListener('pointerup', handlePointerUp)
    }
  }, [bumpLedgerVersion])

  // @sarvam/voice-agents-embed@1.0.0 requires a non-empty `api-key` attribute before rendering.
  // We pass a non-secret placeholder here; the fetch rewrite strips it and our FastAPI
  // Level 1 passthrough at `/api/sarvam/{path:path}` injects the real key server-side.
  return createElement('sarvam-widget', {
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
  })
}
