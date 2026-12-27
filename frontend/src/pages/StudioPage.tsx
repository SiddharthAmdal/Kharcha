import { useEffect, useState, type FormEvent } from 'react'
import { AudioLines, Check, CircleUserRound, Mic2, RotateCcw, Save, SlidersHorizontal, Sparkles, Trash2, TrendingUp, Upload } from 'lucide-react'
import { api, apiForm, apiJson, asRecord, displayText, getField, getList } from '../api/client'
import type { DashboardResponse, SimulationResponse, VoiceCloneResponse } from '../api/types'
import { useSession } from '../context/SessionContext'
import { Badge, Card, Eyebrow, Money, ProgressBar, Spinner } from '../components/ui'
import { VoiceRecorder } from '../components/VoiceRecorder'

function savedValue(key: string) {
  try { return localStorage.getItem(key) }
  catch { return null }
}

export default function StudioPage() {
  const { notify, language, ledgerVersion } = useSession()
  const [label, setLabel] = useState('Future Me')
  const [voiceFile, setVoiceFile] = useState<File | null>(null)
  const [voiceId, setVoiceId] = useState<string | null>(() => savedValue('kharcha.clonedVoiceId'))
  const [voiceName, setVoiceName] = useState(() => savedValue('kharcha.clonedVoiceLabel') || '')
  const [voiceBusy, setVoiceBusy] = useState(false)
  const [primaryGoalId, setPrimaryGoalId] = useState<string>('goal_laptop_01')
  const [foodCut, setFoodCut] = useState(300)
  const [monthlySip, setMonthlySip] = useState(500)
  const [simulation, setSimulation] = useState<unknown>(null)
  const [simBusy, setSimBusy] = useState(false)

  useEffect(() => {
    void Promise.allSettled([
      api('/profile'),
      api<DashboardResponse>('/dashboard'),
    ]).then(([profRes, dashRes]) => {
      if (profRes.status === 'fulfilled') {
        const p = asRecord(profRes.value)
        const cid = p.cloned_voice_id ? String(p.cloned_voice_id) : null
        const cname = p.cloned_voice_name ? String(p.cloned_voice_name) : ''
        setVoiceId(cid)
        setVoiceName(cname)
        try {
          if (cid) {
            localStorage.setItem('kharcha.clonedVoiceId', cid)
            localStorage.setItem('kharcha.clonedVoiceLabel', cname)
          } else {
            localStorage.removeItem('kharcha.clonedVoiceId')
            localStorage.removeItem('kharcha.clonedVoiceLabel')
          }
        } catch { /* optional */ }
      }
      if (dashRes.status === 'fulfilled') {
        const goals = getList(dashRes.value, 'goals_summary')
        const firstId = goals[0] ? String(getField(goals[0], 'id') || '') : ''
        if (firstId) setPrimaryGoalId(firstId)
      }
    })
  }, [ledgerVersion])

  const cloneVoice = async (event: FormEvent) => {
    event.preventDefault()
    if (!voiceFile) return notify({ title: 'Add a consented voice clip', message: 'Record or upload a 10–15 second voice sample to continue.', tone: 'info' })
    setVoiceBusy(true)
    try {
      const form = new FormData()
      form.append('audio', voiceFile)
      form.append('name', label.trim() || 'Future Me')
      form.append('language_code', language)
      const result: VoiceCloneResponse = await apiForm<VoiceCloneResponse>('/voice/clone', form)
      const id = String(getField(result, 'cloned_voice_id', 'voice_id', 'id') || '')
      const savedName = displayText(getField(result, 'cloned_voice_name'), label)
      if (id) {
        setVoiceId(id)
        setVoiceName(savedName)
        try {
          localStorage.setItem('kharcha.clonedVoiceId', id)
          localStorage.setItem('kharcha.clonedVoiceLabel', savedName)
        } catch { /* browser storage is optional */ }
      }
      notify({ title: 'Cloned voice saved', message: `${savedName} is ready for Impulse Shield warnings.`, tone: 'success' })
      setVoiceFile(null)
    } catch (error) {
      notify({ title: 'Could not save this voice', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setVoiceBusy(false)
    }
  }

  const deleteVoice = async () => {
    if (!voiceId) return
    setVoiceBusy(true)
    try {
      await api('/voice/clone', { method: 'DELETE' })
      setVoiceId(null)
      setVoiceName('')
      try {
        localStorage.removeItem('kharcha.clonedVoiceId')
        localStorage.removeItem('kharcha.clonedVoiceLabel')
      } catch { /* browser storage is optional */ }
      notify({ title: 'Voice clone removed', message: 'Switched back to Bulbul v4 Flash.', tone: 'success' })
    } catch (error) {
      notify({ title: 'Could not remove voice clone', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setVoiceBusy(false)
    }
  }

  const runSimulation = async () => {
    setSimBusy(true)
    setSimulation(null)
    try {
      const monthlySavingsAdded = Math.max(100, foodCut * 4 + monthlySip)
      const result = await apiJson<SimulationResponse>('/simulate', {
        scenario_type: 'spending_reduction',
        params: {
          category: 'food_dining',
          reduction_amount: monthlySavingsAdded,
          horizon_months: 6,
          redirect_to_goal_id: primaryGoalId,
        },
      })
      setSimulation(result)
    } catch (error) {
      notify({ title: 'Could not run the what-if', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setSimBusy(false)
    }
  }

  const sim = asRecord(simulation)
  const projected = asRecord(sim.projected)
  const goalImpact = asRecord(projected.goal_impact)
  const timelineLabel = goalImpact.months_after !== undefined
    ? `${goalImpact.months_after} months to goal (${goalImpact.months_saved} months faster)`
    : projected.monthly_savings_unlocked !== undefined
      ? `Unlocks ₹${Math.round(Number(projected.monthly_savings_unlocked)).toLocaleString('en-IN')}/month`
      : undefined

  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-dot orange" /> BUILD YOUR OWN SAFETY NET</div><h1>Voice & <span className="accent-underline">what-if.</span></h1><p>A kinder warning. A clearer path to the thing you want.</p></div><Badge color="saffron"><AudioLines size={13} /> CONTENT STUDIO</Badge></div>
    <div className="studio-grid">
      <Card className="clone-card">
        <div className="studio-card-heading"><span className="studio-icon voice-icon"><Mic2 size={19} /></span><div><Eyebrow>FUTURE-SELF / MOM MODE</Eyebrow><h2>Voice Clone Studio</h2></div></div>
        <p className="card-subtext">A gentle nudge in a familiar voice. Only record someone who has clearly said yes.</p>
        <div className="consent-strip"><span className="consent-check"><Check size={13} /></span><span>Consent comes first. Your clip is processed in-memory only when you create the voice clone.</span></div>
        <form className="clone-form" onSubmit={cloneVoice}>
          <label className="field-label">Voice label<input className="field" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Future Siddharth or Mom" required /></label>
          <div className="record-voice-row"><VoiceRecorder onRecording={(file) => { setVoiceFile(file); notify({ title: 'Voice sample ready', message: 'Review consent, then save the clone.', tone: 'info' }) }} label="Record 10–15 sec" maxSeconds={15} /><span className="or-divider">or</span><label className="button button-secondary upload-button"><Upload size={15} /> Upload clip<input type="file" accept="audio/*" onChange={(e) => setVoiceFile(e.target.files?.[0] || null)} /></label></div>
          {voiceFile && <div className="file-chip"><AudioLines size={14} />{voiceFile.name}<button type="button" onClick={() => setVoiceFile(null)}>×</button></div>}
          <label className="check-row consent-check-row"><input type="checkbox" required /><span>I have permission to use this voice recording.</span></label>
          <button className="button button-primary button-wide" type="submit" disabled={voiceBusy || !voiceFile}>{voiceBusy ? <Spinner label="Cloning voice…" /> : <><Save size={15} /> Save consented voice</>}</button>
        </form>
        {voiceId && <div className="voice-saved"><div className="voice-avatar"><CircleUserRound size={22} /></div><div className="voice-saved-copy"><strong>{voiceName || 'Saved voice'}</strong><small>Active for Impulse Shield warnings · {voiceId.slice(0, 14)}…</small></div><button className="icon-button danger-icon" onClick={() => void deleteVoice()} aria-label="Delete voice clone" disabled={voiceBusy}><Trash2 size={16} /></button></div>}
        <div className="voice-model-row"><Badge color="lavender">VOICE BY CONTENT STUDIO</Badge><span>Auto-falls back to Bulbul v4 Flash if unset</span></div>
      </Card>

      <Card className="simulate-card">
        <div className="studio-card-heading"><span className="studio-icon simulate-icon"><SlidersHorizontal size={19} /></span><div><Eyebrow>NO MAGIC. JUST MATH.</Eyebrow><h2>What if you…</h2></div></div>
        <p className="card-subtext">Small moves, shown against your real savings goal.</p>
        <div className="slider-block"><div className="slider-label"><span>Cut food delivery by</span><strong><Money value={foodCut} /> <small>/ week</small></strong></div><input type="range" min="0" max="2000" step="100" value={foodCut} onChange={(e) => setFoodCut(Number(e.target.value))} aria-label="Cut food delivery by this much each week" /><div className="slider-scale"><span>₹0</span><span>₹2,000</span></div></div>
        <div className="slider-block"><div className="slider-label"><span>Add a monthly savings boost of</span><strong><Money value={monthlySip} /> <small>/ month</small></strong></div><input type="range" min="0" max="5000" step="250" value={monthlySip} onChange={(e) => setMonthlySip(Number(e.target.value))} aria-label="Add this much monthly savings" /><div className="slider-scale"><span>₹0</span><span>₹5,000</span></div></div>
        <button className="button button-primary button-wide" onClick={() => void runSimulation()} disabled={simBusy}>{simBusy ? <Spinner label="Doing the maths…" /> : <>Show me the timeline <TrendingUp size={16} /></>}</button>
        {Boolean(simulation) && <div className="simulation-result">
          <div className="simulation-result-top"><Eyebrow icon={<Sparkles size={14} />}>DETERMINISTIC WHAT-IF</Eyebrow><Badge color="mint">YOUR GOAL</Badge></div>
          <h3>{displayText(goalImpact.goal_title, 'Savings goal timeline')}</h3>
          <p className="sim-timeline">{timelineLabel || 'Projection ready'}</p>
          {projected.cumulative_savings !== undefined && <div className="sim-projection"><span>6-month savings unlocked</span><Money value={projected.cumulative_savings} /></div>}
          {projected.new_safe_to_spend !== undefined && <div className="sim-projection"><span>New Safe-to-Spend</span><Money value={projected.new_safe_to_spend} /></div>}
          <ProgressBar value={goalImpact.months_before && goalImpact.months_after ? Math.min(100, Math.round((Number(goalImpact.months_saved || 0) / Number(goalImpact.months_before)) * 100)) : undefined} color="mint" />
          {Boolean(sim.summary_text) && <p className="sim-message">{displayText(sim.summary_text)}</p>}
        </div>}
        <div className="sim-foot"><RotateCcw size={13} /><span>No transfers happen here. This is a pure deterministic projection.</span></div>
      </Card>
    </div>
    <Card className="future-note"><div className="future-spark">✳</div><div><Eyebrow>THE POINT ISN'T TO SPEND NOTHING.</Eyebrow><h2>It's to say yes to what matters more.</h2><p>Every nudge in Kharcha is here to help you make that call for yourself.</p></div><span className="future-arrow">↗</span></Card>
  </div>
}
