import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AlertCircle, Check, LoaderCircle, Play, StopCircle, X } from 'lucide-react'
import { formatINR } from '../api/client'

export function Card({ children, className = '', id }: { children: ReactNode; className?: string; id?: string }) {
  return <section id={id} className={`paper-card ${className}`}>{children}</section>
}

export function Eyebrow({ children, icon }: { children: ReactNode; icon?: ReactNode }) {
  return <div className="eyebrow">{icon}{children}</div>
}

export function Badge({ children, color = 'ink', className = '' }: { children: ReactNode; color?: string; className?: string }) {
  return <span className={`badge badge-${color} ${className}`}>{children}</span>
}

export function Money({ value, className = '', compact = false }: { value: unknown; className?: string; compact?: boolean }) {
  return <span className={`money ${className}`}>{formatINR(value, compact)}</span>
}

export function LoadingRows({ count = 3 }: { count?: number }) {
  return <div className="loading-rows" aria-label="Loading data">{Array.from({ length: count }, (_, i) => <span key={i} />)}</div>
}

export function EmptyState({ title, detail, icon }: { title: string; detail: string; icon?: ReactNode }) {
  return <div className="empty-state">{icon || <AlertCircle size={17} />}<div><strong>{title}</strong><p>{detail}</p></div></div>
}

export function ProgressBar({ value, color = 'mint', label }: { value?: number; color?: string; label?: string }) {
  const safe = typeof value === 'number' && Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : undefined
  return <div className="progress-wrap" aria-label={label || (safe === undefined ? 'Progress unavailable' : `${Math.round(safe)} percent complete`)}>
    <div className="progress-track"><div className={`progress-fill fill-${color}`} style={{ width: `${safe ?? 0}%` }} /></div>
    {safe !== undefined && <span className="progress-value">{Math.round(safe)}%</span>}
  </div>
}

export function Countdown({ expiresAt, hoursRemaining, fallback = 'Cooling down' }: { expiresAt?: unknown; hoursRemaining?: unknown; fallback?: string }) {
  const deadline = useRef<number | undefined>(undefined)
  if (deadline.current === undefined) {
    const parsedExpiry = typeof expiresAt === 'string' ? Date.parse(expiresAt) : Number.NaN
    const remainingHours = Number(hoursRemaining)
    deadline.current = Number.isFinite(parsedExpiry) ? parsedExpiry : Number.isFinite(remainingHours) ? Date.now() + remainingHours * 3600000 : undefined
  }
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (deadline.current === undefined) return
    const timer = window.setInterval(() => setNow(Date.now()), 30000)
    return () => window.clearInterval(timer)
  }, [])
  if (deadline.current === undefined) return <>{fallback}</>
  const remaining = Math.max(0, deadline.current - now)
  if (remaining === 0) return <>Ready for a fresh look</>
  const hours = Math.floor(remaining / 3600000)
  const minutes = Math.floor((remaining % 3600000) / 60000)
  return <>{hours}h {minutes}m remaining</>
}

export function ProbabilityMeter({ value, tone, label }: { value?: number; tone: string; label: string }) {
  const safe = typeof value === 'number' && Number.isFinite(value) ? Math.min(100, Math.max(0, value)) : undefined
  return <div className="prob-item">
    <div className={`prob-donut donut-${tone}`} style={{ '--prob': `${safe ?? 0}%` } as React.CSSProperties}>
      <span>{safe === undefined ? '—' : `${Math.round(safe)}%`}</span>
    </div>
    <span className="prob-label">{label}</span>
  </div>
}

export function Spinner({ label = 'Working…' }: { label?: string }) {
  return <span className="spinner-inline"><LoaderCircle className="spin" size={16} />{label}</span>
}

export function Modal({ open, title, onClose, children, className = '' }: { open: boolean; title: string; onClose: () => void; children: ReactNode; className?: string }) {
  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    document.body.classList.add('modal-open')
    return () => { window.removeEventListener('keydown', onKey); document.body.classList.remove('modal-open') }
  }, [open, onClose])
  if (!open) return null
  return <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className={`modal-panel ${className}`} role="dialog" aria-modal="true" aria-label={title}>
      <div className="modal-head"><h2>{title}</h2><button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button></div>
      {children}
    </section>
  </div>
}

export function AudioButton({ audioBase64, label = 'Play audio' }: { audioBase64?: string; label?: string }) {
  const [playing, setPlaying] = useState(false)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const play = async () => {
    if (!audioBase64) return
    if (playing) { audioRef.current?.pause(); audioRef.current = null; setPlaying(false); return }
    try {
      const audio = new Audio(`data:audio/wav;base64,${audioBase64}`)
      audioRef.current = audio
      audio.onended = () => setPlaying(false)
      audio.onerror = () => setPlaying(false)
      await audio.play()
      setPlaying(true)
    } catch { setPlaying(false) }
  }
  useEffect(() => () => { audioRef.current?.pause() }, [])
  return <button className={`button ${playing ? 'button-playing' : 'button-secondary'}`} disabled={!audioBase64} onClick={play}>
    {playing ? <StopCircle size={16} /> : <Play size={16} fill="currentColor" />}{playing ? 'Stop audio' : label}
  </button>
}

export function Confirmed() {
  return <span className="confirmed"><Check size={14} /> Saved</span>
}
