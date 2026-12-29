import { useEffect, useState, type FormEvent } from 'react'
import { AudioLines, Check, CircleUserRound, Copy, Mic2, RotateCcw, Save, Shuffle, SlidersHorizontal, Sparkles, Trash2, TrendingUp, Upload } from 'lucide-react'
import { api, apiForm, apiJson, asRecord, displayText, getField, getList } from '../api/client'
import type { DashboardResponse, SimulationResponse, VoiceCloneResponse } from '../api/types'
import { useSession } from '../context/SessionContext'
import { Badge, Card, Eyebrow, Money, ProgressBar, Spinner } from '../components/ui'
import { VoiceRecorder } from '../components/VoiceRecorder'

function savedValue(key: string) {
  try { return localStorage.getItem(key) }
  catch { return null }
}

const TELEPROMPTER_SCRIPTS: Record<'future_me' | 'desi_mom', string[]> = {
  future_me: [
    'Hey, stop for two seconds before you hit pay. Remember how badly you wanted that goal? Check your Safe-to-Spend first—your future self is literally counting on this decision.',
    'Pause right here. You worked too hard to stay on budget this month just to blow it on a 2-minute impulse. Park it in the 48-hour shield and thank yourself later.',
  ],
  desi_mom: [
    'Beta, phone rakho aur pehle ghar ka khana khao! Roz roz late-night Swiggy aur impulse shopping se savings nahi banti—paise ped pe nahi ugte!',
    'Suno beta, har flash sale zaroori nahi hoti! Pehle apna Safe-to-Spend dekho, warna mahine ke end mein phir bolna padega ki pocket khali ho gaya.',
  ],
}

export default function StudioPage() {
  const { notify, language, ledgerVersion } = useSession()
  const [label, setLabel] = useState('Future Me')
  const [scriptMode, setScriptMode] = useState<'future_me' | 'desi_mom'>('future_me')
  const [scriptIdx, setScriptIdx] = useState(0)
  const [copiedScript, setCopiedScript] = useState(false)
  const [voiceFile, setVoiceFile] = useState<File | null>(null)
  const [voiceId, setVoiceId] = useState<string | null>(() => savedValue('kharcha.clonedVoiceId'))
  const [voiceName, setVoiceName] = useState(() => savedValue('kharcha.clonedVoiceLabel') || '')
  const [voiceBusy, setVoiceBusy] = useState(false)
  const [primaryGoalId, setPrimaryGoalId] = useState<string>('goal_laptop_01')
  const [foodCut, setFoodCut] = useState(300)
  const [monthlySip, setMonthlySip] = useState(500)
  const [simulation, setSimulation] = useState<unknown>(null)
  const [simBusy, setSimBusy] = useState(false)
  const [forecast, setForecast] = useState<unknown>(null)
  const [activeForecastKey, setActiveForecastKey] = useState<string>('cut_leaks')

  useEffect(() => {
    void Promise.allSettled([
      api('/profile'),
      api<DashboardResponse>('/dashboard'),
      api('/insights/forecast'),
    ]).then(([profRes, dashRes, forecastRes]) => {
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
      if (forecastRes.status === 'fulfilled') {
        setForecast(forecastRes.value)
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
          <div className="teleprompter-card">
            <div className="teleprompter-head">
              <strong>Sample script to read (10–15 sec)</strong>
              <div className="teleprompter-tabs">
                <button
                  type="button"
                  className={`filter-pill ${scriptMode === 'future_me' ? 'filter-pill-active' : ''}`}
                  onClick={() => { setScriptMode('future_me'); setScriptIdx(0); setLabel('Future Me') }}
                >
                  Future Me
                </button>
                <button
                  type="button"
                  className={`filter-pill ${scriptMode === 'desi_mom' ? 'filter-pill-active' : ''}`}
                  onClick={() => { setScriptMode('desi_mom'); setScriptIdx(0); setLabel('Desi Mom') }}
                >
                  Desi Mom
                </button>
              </div>
            </div>
            <p className="teleprompter-quote">
              “{TELEPROMPTER_SCRIPTS[scriptMode][scriptIdx % TELEPROMPTER_SCRIPTS[scriptMode].length]}”
            </p>
            <div className="teleprompter-actions">
              <button
                type="button"
                className="text-button"
                onClick={() => setScriptIdx((i) => (i + 1) % TELEPROMPTER_SCRIPTS[scriptMode].length)}
              >
                <Shuffle size={12} /> Shuffle line
              </button>
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  const txt = TELEPROMPTER_SCRIPTS[scriptMode][scriptIdx % TELEPROMPTER_SCRIPTS[scriptMode].length]
                  void navigator.clipboard?.writeText(txt).then(() => {
                    setCopiedScript(true)
                    window.setTimeout(() => setCopiedScript(false), 1600)
                  })
                }}
              >
                {copiedScript ? <><Check size={12} /> Copied</> : <><Copy size={12} /> Copy</>}
              </button>
            </div>
          </div>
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

    {(() => {
      const fData = asRecord(forecast)
      const scenarios = getList(fData, 'scenarios').map((s) => asRecord(s))
      const selected = scenarios.find((s) => String(s.scenario_key) === activeForecastKey) || scenarios[0]
      if (!scenarios.length || !selected) return null
      return (
        <Card className="forecast-card">
          <div className="section-head">
            <div>
              <Eyebrow icon={<TrendingUp size={14} />}>30 / 60 / 90-DAY DETERMINISTIC FORECAST</Eyebrow>
              <h2>Where your balance heads next.</h2>
            </div>
            <Badge color="mint">ZERO LLM MATH</Badge>
          </div>
          <div className="forecast-tabs">
            {scenarios.map((sc) => {
              const key = String(sc.scenario_key)
              return (
                <button
                  key={key}
                  type="button"
                  className={`pill-tab ${String(selected.scenario_key) === key ? 'pill-tab-active' : ''}`}
                  onClick={() => setActiveForecastKey(key)}
                >
                  {displayText(sc.label)}
                  {Number(sc.days_saved_on_goal || 0) > 0 && (
                    <Badge color="mint">-{displayText(sc.days_saved_on_goal)}d</Badge>
                  )}
                </button>
              )
            })}
          </div>
          <p className="card-subtext" style={{ marginTop: 8 }}>{displayText(selected.description)}</p>
          <div className="forecast-grid">
            <div className="forecast-metric"><span>30-Day Balance</span><Money value={selected.day_30} /></div>
            <div className="forecast-metric"><span>60-Day Balance</span><Money value={selected.day_60} /></div>
            <div className="forecast-metric"><span>90-Day Balance</span><Money value={selected.day_90} /></div>
            <div className="forecast-metric"><span>Runway</span><strong>{displayText(selected.runway_days, '0')} days</strong></div>
          </div>
          <div className="forecast-goal-strip">
            <span>
              <strong>Monthly boost:</strong> +<Money value={selected.monthly_savings_delta} />/mo
              {selected.top_goal_name ? ` · ${displayText(selected.top_goal_name)} ETA: ${selected.top_goal_eta_days ?? '—'} days` : ''}
            </span>
            {Number(selected.days_saved_on_goal || 0) > 0 && (
              <Badge color="saffron">SAVES {displayText(selected.days_saved_on_goal)} DAYS ON GOAL</Badge>
            )}
          </div>
        </Card>
      )
    })()}

    <Card className="future-note"><div className="future-spark">✳</div><div><Eyebrow>THE POINT ISN'T TO SPEND NOTHING.</Eyebrow><h2>It's to say yes to what matters more.</h2><p>Every nudge in Kharcha is here to help you make that call for yourself.</p></div><span className="future-arrow">↗</span></Card>
  </div>
}
