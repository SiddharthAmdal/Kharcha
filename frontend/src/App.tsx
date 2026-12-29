import { useEffect, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import {
  AudioLines,
  BookOpenText,
  Bot,
  ChevronDown,
  Clock3,
  Home,
  Languages,
  LogOut,
  Mic2,
  RefreshCw,
  RotateCcw,
  UserCircle2,
} from 'lucide-react'
import { api, apiJson, asRecord, displayText, getField } from './api/client'
import type { WeeklyBriefResponse } from './api/types'
import { useSession } from './context/SessionContext'
import { AuthOnboardingModal } from './components/AuthOnboardingModal'
import { KharchaMark } from './components/KharchaMark'
import { SarvamVoiceWidget } from './components/SarvamVoiceWidget'
import { AudioButton, Badge, Modal, Spinner } from './components/ui'
import HomePage from './pages/HomePage'
import SpeakPage from './pages/SpeakPage'
import AskPage from './pages/AskPage'
import StudioPage from './pages/StudioPage'

const navItems = [
  { path: '/', label: 'Home', short: 'Home', icon: Home, end: true },
  { path: '/speak', label: 'Speak & Log', short: 'Log', icon: Mic2 },
  { path: '/ask', label: 'Ask Kharcha', short: 'Ask', icon: Bot },
  { path: '/studio', label: 'Voice & What-if', short: 'Studio', icon: AudioLines },
]

function Layout() {
  const location = useLocation()
  const {
    language,
    languages,
    setLanguage,
    notify,
    apiOnline,
    sessionId,
    currentUser,
    logoutToDemo,
    clearSessionStorage,
    bumpLedgerVersion,
  } = useSession()
  const [briefOpen, setBriefOpen] = useState(false)
  const [brief, setBrief] = useState<unknown>(null)
  const [briefBusy, setBriefBusy] = useState(false)
  const [resetBusy, setResetBusy] = useState(false)
  const [authModalOpen, setAuthModalOpen] = useState(false)
  const [authModalMode, setAuthModalMode] = useState<'register' | 'login' | 'edit'>('register')

  useEffect(() => {
    const listener = (event: Event) => {
      const detail = (event as CustomEvent<string>).detail
      notify({ title: 'Quick heads-up', message: detail, tone: 'info' })
    }
    window.addEventListener('kharcha-toast', listener)
    return () => window.removeEventListener('kharcha-toast', listener)
  }, [notify])

  const openBriefing = async () => {
    setBriefOpen(true); setBriefBusy(true); setBrief(null)
    try {
      const result = await api<WeeklyBriefResponse>(`/briefing/weekly?language_code=${encodeURIComponent(language)}&include_tts=true`)
      setBrief(result)
    } catch (error) { notify({ title: 'Weekly brief is not available yet', message: error instanceof Error ? error.message : 'Check your API connection.', tone: 'error' }) }
    finally { setBriefBusy(false) }
  }

  const resetDemo = async () => {
    if (!window.confirm('Reset this demo profile? This will clear its demo activity.')) return
    setResetBusy(true)
    try {
      await apiJson('/demo/reset', {})
      await apiJson('/voice-tools/active-caller', {}).catch(() => {})
      clearSessionStorage()
      notify({ title: 'Demo reset', message: 'Refreshing Aarav’s dashboard…', tone: 'success' })
      window.setTimeout(() => window.location.reload(), 450)
    }
    catch (error) { notify({ title: 'Could not reset the demo', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' }); setResetBusy(false) }
  }

  const chooseLanguage = async (event: React.ChangeEvent<HTMLSelectElement>) => {
    const next = event.target.value
    try { await setLanguage(next) }
    catch (error) { notify({ title: 'Could not change language', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' }) }
  }

  const openAuthModal = (mode: 'register' | 'login' | 'edit') => {
    setAuthModalMode(mode)
    setAuthModalOpen(true)
  }

  const handleManualSync = () => {
    bumpLedgerVersion()
    notify({ title: 'Synced live ledger', message: 'Pulled latest balances, shield items, and splits.', tone: 'info' })
  }

  const triggerCallKharcha = () => {
    window.dispatchEvent(new CustomEvent('kharcha-trigger-call'))
  }

  const briefRecord = asRecord(brief)
  const digest = getField(briefRecord, 'digest_payload', 'digest', 'summary')
  const script = getField(briefRecord, 'script', 'grounded_script', 'spoken_script', 'text')
  const briefAudio = getField<string>(briefRecord, 'audio_base64')
  const briefLang = displayText(getField(briefRecord, 'language_code'), language)
  const briefVoiceSource = displayText(getField(briefRecord, 'voice_source'), 'bulbul')
  const routeTitle = navItems.find((item) => item.path === location.pathname)?.label || 'Kharcha'
  const firstName = currentUser?.name?.split(' ')[0]

  return <div className="app-shell">
    <header className="topbar">
      <NavLink className="brand-lockup" to="/" aria-label="Kharcha home"><span className="brand-mark-wrap"><KharchaMark /></span><span className="brand-name">kharcha<span className="brand-period">.</span><small>pocket co-pilot</small></span></NavLink>
      <div className="topbar-right">
        {currentUser ? (
          <>
            <button
              type="button"
              className="account-pill-btn"
              onClick={() => openAuthModal('edit')}
              title="Edit profile, goals & categories"
            >
              <Badge color="lavender" className="demo-badge"><span className="live-dot" /> <strong>{firstName}</strong></Badge>
            </button>
            <button type="button" className="reset-button" onClick={logoutToDemo} title="Log out and switch back to Aarav (Demo)">
              <LogOut size={14} /><span>Log out</span>
            </button>
          </>
        ) : (
          <>
            <Badge color={apiOnline ? 'mint' : 'saffron'} className="demo-badge"><span className="live-dot" /> <strong>Aarav (Demo)</strong></Badge>
            <button type="button" className="button button-secondary account-cta-btn" onClick={() => openAuthModal('register')}>
              <UserCircle2 size={14} /><span>My Account / Sign Up</span>
            </button>
          </>
        )}
        <label className="language-picker" aria-label="Choose language"><Languages size={15} /><select value={language} onChange={chooseLanguage}>{languages.map((item) => <option key={item.code} value={item.code}>{item.nativeName && item.nativeName !== item.name ? `${item.name} · ${item.nativeName}` : item.name}</option>)}</select><ChevronDown size={13} /></label>
        <button type="button" className="button call-topbar-btn" onClick={triggerCallKharcha} title="Talk to Call Kharcha voice co-pilot"><span aria-hidden="true">📞</span><span>Call Kharcha</span></button>
        <button className="button button-secondary briefing-button" onClick={() => void openBriefing()}><BookOpenText size={15} /><span>Play weekly brief</span></button>
        <button type="button" className="reset-button sync-button" onClick={handleManualSync} title="Refresh live ledger (syncs Call Kharcha updates)"><RefreshCw size={14} /><span>Sync</span></button>
        {!currentUser && (
          <button className="reset-button" onClick={() => void resetDemo()} disabled={resetBusy}>{resetBusy ? <Spinner label="Resetting…" /> : <><RotateCcw size={14} /><span>Reset demo</span></>}</button>
        )}
      </div>
    </header>
    <div className="workspace">
      <aside className="sidebar">
        <div className="sidebar-cap"><span>YOUR POCKET</span><span className="sidebar-kicker">ISSUE NO. 01</span></div>
        <nav className="side-nav" aria-label="Main navigation">{navItems.map(({ path, label, icon: Icon, end }) => <NavLink key={path} to={path} end={end} className={({ isActive }) => `nav-link ${isActive ? 'nav-link-active' : ''}`}><span className="nav-icon"><Icon size={17} /></span><span>{label}</span>{path === '/' && <span className="nav-new">NOW</span>}</NavLink>)}</nav>
        <div className="sidebar-separator" />
        <div className="sidebar-callout"><span className="callout-doodle">✳</span><strong>Small wins<br />add up.</strong><p>A little less “oops”, a little more “I got this”.</p><NavLink to="/studio">Plan your next yes <span>↗</span></NavLink></div>
        <div className="sidebar-session"><span className={`connection-dot ${apiOnline ? 'connected' : ''}`} /><span>{currentUser ? `Signed in · ${firstName}` : apiOnline ? 'Connected to demo API' : 'Waiting for demo API'}</span><span className="session-short">{sessionId.slice(-5).toUpperCase()}</span></div>
      </aside>
      <main className="main-content"><div className="mobile-page-context"><span>YOUR POCKET /</span> {routeTitle}</div><nav className="mobile-tabbar" aria-label="Main navigation">{navItems.map(({ path, short, icon: Icon, end }) => <NavLink key={path} to={path} end={end} className={({ isActive }) => `mobile-tab ${isActive ? 'mobile-tab-active' : ''}`}><Icon size={15} /><span>{short}</span></NavLink>)}</nav><Routes><Route path="/" element={<HomePage />} /><Route path="/speak" element={<SpeakPage />} /><Route path="/ask" element={<AskPage />} /><Route path="/studio" element={<StudioPage />} /><Route path="*" element={<HomePage />} /></Routes><footer className="app-footer"><span>Made for the money you actually have.</span><span className="footer-right">Kharcha <span>✳</span> {currentUser ? `Personal ledger · ${currentUser.name}` : 'Demo profile · Aarav'}</span></footer></main>
    </div>
    <SarvamVoiceWidget />

    <AuthOnboardingModal
      open={authModalOpen}
      initialMode={authModalMode}
      onClose={() => setAuthModalOpen(false)}
    />

    <Modal open={briefOpen} title="Your week, in a chai break." onClose={() => setBriefOpen(false)} className="brief-modal">
      {briefBusy ? <div className="modal-loading"><Spinner label="Gathering your week…" /></div> : brief ? <div className="brief-content"><div className="brief-meta"><Badge color="saffron"><Clock3 size={12} /> WEEKLY POCKET BRIEF</Badge><Badge color="lavender">{briefLang !== 'en-IN' ? `MAYURA · ${briefLang}` : 'SARVAM 105B'} · {briefVoiceSource === 'cloned_voice' ? 'CONTENT STUDIO' : 'BULBUL V4'}</Badge></div><pre className="digest-payload">{typeof digest === 'string' ? digest : JSON.stringify(digest || { note: 'Digest details were not included in this response.' }, null, 2)}</pre><div className="brief-script"><div className="brief-script-label"><BookOpenText size={14} /> GROUNDED SCRIPT</div><p>{displayText(script, 'The grounded script was not included in this response.')}</p></div><AudioButton audioBase64={briefAudio} label="Play this week's brief" /></div> : <div className="modal-loading"><p>Connect to your demo API to generate a weekly brief.</p></div>}
    </Modal>
  </div>
}

export default function App() {
  return <BrowserRouter><Layout /></BrowserRouter>
}
