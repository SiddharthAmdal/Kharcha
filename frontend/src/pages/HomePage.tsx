import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertTriangle, ArrowDownRight, ArrowUpRight, Calendar, Camera, Check, Clock3, Coins, Flame, Heart, ReceiptText, Shield, Sparkles, Trophy, Wallet } from 'lucide-react'
import { api, apiForm, apiJson, asRecord, displayText, getField, getList } from '../api/client'
import type { DashboardResponse, LeaksResponse, PurchaseAssessmentResponse, ShieldResponse } from '../api/types'
import { useSession } from '../context/SessionContext'
import { AudioButton, Badge, Card, Countdown, EmptyState, Eyebrow, LoadingRows, Money, Modal, ProbabilityMeter, ProgressBar, Spinner } from '../components/ui'
import { RegretRadarPill } from '../components/RegretRadarPill'
import { VoiceRecorder } from '../components/VoiceRecorder'
import { getGoalIcon, getGoalSubtitle } from '../utils/goalIcon'

function toPercent(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value)) return value <= 1 && value >= 0 ? value * 100 : value
  if (typeof value === 'string' && value.trim()) {
    const parsed = Number(value.replace('%', ''))
    if (Number.isFinite(parsed)) return value.includes('%') ? parsed : parsed <= 1 && parsed >= 0 ? parsed * 100 : parsed
  }
  return undefined
}

type LeakDisplayRow = { id: string; title: string; description: string; amount: number }

function normalizeLeaks(payload: unknown): LeakDisplayRow[] {
  const rec = asRecord(payload)
  const directList = getList(rec, 'insights', 'leaks', 'items', 'data')
  if (directList.length) {
    return directList.map((entry, idx) => ({
      id: String(getField(entry, 'id') || idx),
      title: displayText(getField(entry, 'title', 'name', 'merchant', 'label'), 'Spending pattern'),
      description: displayText(getField(entry, 'description', 'detail', 'subtitle'), ''),
      amount: Number(getField(entry, 'amount', 'total_amount', 'monthly_amount') || 0),
    }))
  }

  const rows: LeakDisplayRow[] = []
  const late = asRecord(rec.late_night_spends)
  if (Number(late.count || 0) > 0) {
    const merchants = Array.isArray(late.merchants) ? late.merchants.join(', ') : 'Late-night orders'
    rows.push({
      id: 'late_night',
      title: `Late-night orders (${late.count})`,
      description: `23:00–03:00 · ${merchants}`,
      amount: Number(late.total_amount || 0),
    })
  }
  const recurring = asRecord(rec.recurring_leaks)
  if (Number(recurring.count || 0) > 0) {
    const items = Array.isArray(recurring.items) ? recurring.items.map((i) => asRecord(i).merchant).filter(Boolean).join(', ') : 'Subscriptions'
    rows.push({
      id: 'recurring',
      title: `Recurring leaks (${recurring.count} plans)`,
      description: `${items} · ~₹${Math.round(Number(recurring.estimated_annual_total || 0)).toLocaleString('en-IN')}/yr`,
      amount: Number(recurring.estimated_monthly_total || 0),
    })
  }
  const micro = asRecord(rec.micro_spend_leaks)
  if (Number(micro.count || 0) > 0) {
    const merchants = Array.isArray(micro.merchants) ? micro.merchants.slice(0, 3).join(', ') : 'Small food & snack orders'
    rows.push({
      id: 'micro',
      title: `Small snack & food orders (${micro.count})`,
      description: `Under ₹250 each · ${merchants}`,
      amount: Number(micro.total_amount || 0),
    })
  }
  return rows
}

export default function HomePage() {
  const { notify, setApiOnline, language, ledgerVersion, bumpLedgerVersion, currentUser } = useSession()
  const [dashboard, setDashboard] = useState<unknown>(null)
  const [leaks, setLeaks] = useState<LeakDisplayRow[]>([])
  const [anomalies, setAnomalies] = useState<unknown[]>([])
  const [regrets, setRegrets] = useState<unknown>(null)
  const [personality, setPersonality] = useState<unknown>(null)
  const [shield, setShield] = useState<unknown[]>([])
  const [regretDraftId, setRegretDraftId] = useState<string | null>(null)
  const [regretNoteDraft, setRegretNoteDraft] = useState('')
  const [regretBusyId, setRegretBusyId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [trueSafe, setTrueSafe] = useState(false)
  const [item, setItem] = useState('')
  const [price, setPrice] = useState('')
  const [category, setCategory] = useState('electronics')
  const [image, setImage] = useState<File | null>(null)
  const [clonedVoice, setClonedVoice] = useState(false)
  const [assessing, setAssessing] = useState(false)
  const [assessment, setAssessment] = useState<unknown>(null)
  const [parking, setParking] = useState(false)
  const [overrideItem, setOverrideItem] = useState<unknown>(null)
  const [overrideBusy, setOverrideBusy] = useState(false)
  const [excuse, setExcuse] = useState('')
  const [excuseAudio, setExcuseAudio] = useState<File | null>(null)
  const [resisting, setResisting] = useState<string | null>(null)

  // Expenses Made + Date Backlog state
  const [expenseView, setExpenseView] = useState<'confirmed' | 'backlog'>('confirmed')
  const [expenseRange, setExpenseRange] = useState<'today' | 'week' | 'month' | 'all'>('all')
  const [expenseDate, setExpenseDate] = useState('')
  const [expenseCategory, setExpenseCategory] = useState<string>('all')
  const [expenses, setExpenses] = useState<unknown[]>([])
  const [backlogCount, setBacklogCount] = useState(0)
  const [expensesLoading, setExpensesLoading] = useState(false)
  const [backlogDates, setBacklogDates] = useState<Record<string, string>>({})
  const [confirmingDateId, setConfirmingDateId] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    const [dashResult, leakResult, shieldResult, regretResult, personalityResult] = await Promise.allSettled([
      api<DashboardResponse>('/dashboard'),
      api<LeaksResponse>('/insights/leaks'),
      api<ShieldResponse>('/shield'),
      api('/insights/regrets'),
      api(`/insights/personality?language_code=${encodeURIComponent(language)}`),
    ])
    if (dashResult.status === 'fulfilled') {
      setDashboard(dashResult.value)
      setApiOnline(true)
    } else {
      setDashboard(null)
      setLoadError(dashResult.reason instanceof Error ? dashResult.reason.message : 'Dashboard data is unavailable.')
      setApiOnline(false)
    }
    setLeaks(leakResult.status === 'fulfilled' ? normalizeLeaks(leakResult.value) : [])
    setAnomalies(leakResult.status === 'fulfilled' ? getList(leakResult.value, 'anomalies') : [])
    setRegrets(regretResult.status === 'fulfilled' ? regretResult.value : null)
    setPersonality(personalityResult.status === 'fulfilled' ? personalityResult.value : null)
    const allShield = shieldResult.status === 'fulfilled' ? getList(shieldResult.value, 'items', 'shield_items', 'active_items', 'data') : []
    const activeShield = allShield.filter((entry) => {
      const st = String(getField(entry, 'status') || 'cooling_off').toLowerCase()
      return st === 'cooling_off' || st === 'still_considering'
    })
    setShield(activeShield)
    setLoading(false)
  }, [setApiOnline, language])

  useEffect(() => { void refresh() }, [refresh, ledgerVersion])

  const loadExpenses = useCallback(async () => {
    setExpensesLoading(true)
    try {
      const params = new URLSearchParams()
      params.set('include_duplicates', 'false')
      params.set('limit', '50')
      if (expenseView === 'backlog') {
        params.set('needs_date_confirmation', 'true')
      } else {
        params.set('needs_date_confirmation', 'false')
        if (expenseDate) params.set('date', expenseDate)
        else if (expenseRange !== 'all') params.set('range', expenseRange)
        if (expenseCategory !== 'all') params.set('category', expenseCategory)
      }
      const data = await api(`/transactions?${params.toString()}`)
      const rec = asRecord(data)
      const list = getList(rec, 'items').filter((t) => {
        const tp = String(getField(t, 'type') || 'expense').toLowerCase()
        return tp === 'expense' || tp === 'bill_payment'
      })
      setExpenses(list)
      setBacklogCount(Number(rec.backlog_count || 0))
    } catch {
      setExpenses([])
    } finally {
      setExpensesLoading(false)
    }
  }, [expenseView, expenseDate, expenseRange, expenseCategory])

  useEffect(() => { void loadExpenses() }, [loadExpenses, ledgerVersion])

  const saveRegretToggle = async (txnId: string, nextRegret: boolean, note?: string) => {
    setRegretBusyId(txnId)
    try {
      const res = await apiJson(`/transactions/${encodeURIComponent(txnId)}/regret`, {
        is_regretted: nextRegret,
        regret_note: nextRegret ? (note ?? '').trim() || undefined : undefined,
      }, 'PATCH')
      const summary = getField(res, 'regret_summary')
      if (summary) setRegrets(summary)
      setRegretDraftId(null)
      setRegretNoteDraft('')
      await Promise.all([loadExpenses(), refresh()])
      bumpLedgerVersion()
      notify({
        title: nextRegret ? 'Logged in Regret Memory' : 'Regret removed',
        message: nextRegret ? 'Kharcha will use this to warn you before future impulse buys.' : undefined,
        tone: nextRegret ? 'info' : 'success',
      })
    } catch (error) {
      notify({ title: 'Could not update regret', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setRegretBusyId(null)
    }
  }

  const confirmBacklogDate = async (txnId: string, fallbackDate: string) => {
    const chosenDate = backlogDates[txnId] || fallbackDate || new Date().toISOString().slice(0, 10)
    setConfirmingDateId(txnId)
    try {
      await apiJson(`/transactions/${encodeURIComponent(txnId)}/date`, { date: chosenDate }, 'PATCH')
      notify({ title: 'Expense date confirmed', message: `Moved to Confirmed Expenses (${chosenDate}).`, tone: 'success' })
      await Promise.all([refresh(), loadExpenses()])
    } catch (error) {
      notify({ title: 'Could not confirm date', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setConfirmingDateId(null)
    }
  }

  const dash = asRecord(dashboard)
  const snap = asRecord(getField(dash, 'snapshot') || dash)
  const goalsList = getList(dash, 'goals_summary')
  const goal = asRecord(goalsList[0] || getField(dash, 'primary_savings_goal', 'savings_goal', 'goal'))
  const safeValue = trueSafe
    ? getField(dash, 'true_safe_to_spend_after_splits') ?? getField(snap, 'safe_to_spend')
    : getField(snap, 'safe_to_spend')
  const savingsTarget = getField(goal, 'target_amount', 'target', 'goal_amount')
  const savingsCurrent = getField(goal, 'current_amount', 'saved_amount', 'current')
  const goalPercent = toPercent(getField(goal, 'progress_percent', 'progress', 'percentage'))
    ?? (typeof savingsCurrent === 'number' && typeof savingsTarget === 'number' && savingsTarget > 0 ? Math.min(100, (savingsCurrent / savingsTarget) * 100) : undefined)

  const assess = async (event: FormEvent) => {
    event.preventDefault()
    if (!image && (!item.trim() || !price)) return
    setAssessing(true)
    setAssessment(null)
    try {
      let result: unknown
      if (image) {
        const form = new FormData()
        form.append('image', image)
        if (item.trim()) form.append('item_name', item.trim())
        if (price) form.append('amount', price)
        form.append('category', category)
        form.append('language_code', language)
        form.append('include_tts', 'true')
        form.append('use_cloned_voice', String(clonedVoice))
        result = await apiForm<PurchaseAssessmentResponse>('/purchase/assess', form)
      } else {
        result = await apiJson<PurchaseAssessmentResponse>('/purchase/assess', {
          item_name: item.trim(),
          amount: Number(price),
          category,
          language_code: language,
          include_tts: true,
          use_cloned_voice: clonedVoice,
        })
      }
      setAssessment(result)
      notify({ title: 'Impulse check is in', message: 'A little pause can protect a big goal.', tone: 'success' })
      void refresh()
    } catch (error) {
      notify({ title: 'Could not assess this buy', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setAssessing(false)
    }
  }

  const parkInShield = async () => {
    const rec = asRecord(assessment)
    const assessmentId = String(getField(rec, 'assessment_id', 'id') || '')
    if (!assessmentId) return
    setParking(true)
    try {
      await apiJson('/shield', { assessment_id: assessmentId, notes: 'Parked for 48-hour cool-down' })
      notify({ title: 'Locked in 48-Hour Shield', message: 'Come back in 48 hours with fresh eyes.', tone: 'success' })
      await refresh()
    } catch (error) {
      notify({ title: 'Could not park in shield', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setParking(false)
    }
  }

  const resist = async (entry: unknown) => {
    const id = String(getField(entry, 'id', 'item_id', 'impulse_id') || '')
    if (!id) return notify({ title: 'Missing shield item ID', message: 'Refresh your dashboard and try again.', tone: 'error' })
    const goalId = String(getField(goal, 'id', 'goal_id') || '')
    setResisting(id)
    try {
      await apiJson(`/impulse/${encodeURIComponent(id)}/resist`, { boost_goal_id: goalId || null })
      notify({ title: 'You resisted. Big win!', message: 'Your savings goal just got boosted.', tone: 'success' })
      document.documentElement.classList.add('celebrate')
      window.setTimeout(() => document.documentElement.classList.remove('celebrate'), 1100)
      await refresh()
    } catch (error) {
      notify({ title: 'Could not update the shield', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setResisting(null)
    }
  }

  const submitOverride = async (event: FormEvent) => {
    event.preventDefault()
    if (!overrideItem) return
    const row = asRecord(overrideItem)
    const id = String(getField(row, 'assessment_id', 'id', 'purchase_assessment_id') || '')
    if (!id) return notify({ title: 'Assessment ID missing', message: 'Please rerun the purchase check first.', tone: 'error' })
    setOverrideBusy(true)
    try {
      let result: unknown
      if (excuseAudio) {
        const form = new FormData()
        form.append('audio', excuseAudio)
        if (excuse.trim()) form.append('reason_text', excuse.trim())
        form.append('language_code', language)
        form.append('include_tts', 'true')
        form.append('use_cloned_voice', String(clonedVoice))
        result = await apiForm(`/purchase/${encodeURIComponent(id)}/override`, form)
      } else {
        result = await apiJson(`/purchase/${encodeURIComponent(id)}/override`, {
          reason_text: excuse.trim(),
          language_code: language,
          include_tts: true,
          use_cloned_voice: clonedVoice,
        })
      }
      setAssessment(result)
      setOverrideItem(null)
      setExcuse('')
      setExcuseAudio(null)
      notify({ title: 'Reality check updated via Sarvam Dictate & Prism', tone: 'success' })
    } catch (error) {
      notify({ title: 'Could not re-check that purchase', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setOverrideBusy(false)
    }
  }

  // Normalize both PurchaseAssessResponse and PurchaseOverrideResponse into the same result card
  const result = asRecord(assessment)
  const excuseEval = asRecord(result.excuse_evaluation)
  const probs = asRecord(result.probabilities || excuseEval.updated_probabilities)
  const mathObj = asRecord(result.affordability_math)
  const explObj = asRecord(result.explanation)

  const verdict = displayText(
    getField(result, 'recommendation', 'verdict', 'decision') || getField(excuseEval, 'updated_recommendation'),
    '',
  ).toUpperCase()
  const buyProbability = toPercent(probs.BUY ?? getField(result, 'buy_probability'))
  const waitProbability = toPercent(probs.WAIT ?? getField(result, 'wait_probability'))
  const avoidProbability = toPercent(probs.AVOID ?? getField(result, 'avoid_probability'))
  const shortfallVal = getField(mathObj, 'shortfall_beyond_safe') ?? getField(result, 'shortfall')
  const audio = getField<string>(result, 'audio_base64', 'audio')
  const voiceSource = displayText(getField(result, 'voice_source'), '')
  const resultLang = displayText(getField(result, 'language_code'), language)
  const isAvoid = verdict.includes('AVOID')
  const verdictTone = isAvoid ? 'red' : verdict.includes('BUY') ? 'mint' : 'sun'
  const explanation = displayText(
    getField(result, 'coach_response')
      || (explObj.headline ? `${explObj.headline} ${explObj.reasoning || ''}`.trim() : undefined)
      || getField(result, 'coaching_message', 'message'),
    '',
  )
  const canPark = Boolean(getField(result, 'assessment_id')) && !result.excuse_evaluation

  const regretData = asRecord(regrets)
  const regretTotal = Number(regretData.regret_total || 0)
  const regretCount = Number(regretData.regret_count || 0)
  const personData = asRecord(personality)
  const personTraits = getList(personData, 'traits').map((t) => String(t))
  const heroFirstName = currentUser?.name?.split(' ')[0] || 'Aarav'

  return <div className="page-stack">
    <div className="page-heading">
      <div><div className="eyebrow"><span className="eyebrow-dot orange" /> YOUR MONEY, YOUR CALL</div><h1>Hey, {heroFirstName} <span className="wave">✳</span></h1><p>A little clarity today. A bigger yes to your future.</p></div>
      <Badge color="mint" className="page-live"><span className="live-dot" /> {currentUser ? 'Privacy-first · personal ledger' : 'Privacy-first · demo wallet'}</Badge>
    </div>

    <div className="home-grid">
      <Card className="hero-card">
        <div className="hero-top"><Eyebrow icon={<Wallet size={14} />}>SAFE TO SPEND · THIS MONTH</Eyebrow><span className="hero-deco">₹</span></div>
        <div className="hero-value"><Money value={safeValue} className="hero-money" /></div>
        <div className="hero-balances">
          <div className="hero-balance-pill"><span><Wallet size={12} /> Bank / UPI</span><Money value={getField(snap, 'bank_balance')} /></div>
          <div className="hero-balance-pill"><span><Coins size={12} /> Cash Wallet</span><Money value={getField(snap, 'cash_balance')} /></div>
        </div>
        <p className="hero-note">
          {snap.safe_per_day !== undefined
            ? `About ₹${Math.round(Number(snap.safe_per_day)).toLocaleString('en-IN')}/day left after ₹${Math.round(Number(snap.reserved_commitments || 0)).toLocaleString('en-IN')} bills & ₹${Math.round(Number(snap.emergency_reserve || 0)).toLocaleString('en-IN')} reserve.`
            : 'Your next chai is covered. Your future, too.'}
        </p>
        <div className="hero-toggle-row">
          <span>
            True Safe-to-Spend{' '}
            <span className="toggle-sub">
              {trueSafe
                ? `Owed to you: +₹${Math.round(Number(dash.total_owed_to_you || 0)).toLocaleString('en-IN')} · You owe: -₹${Math.round(Number(dash.total_you_owe || 0)).toLocaleString('en-IN')} · Net: ${Number(dash.net_split_balance || 0) >= 0 ? '+' : '-'}₹${Math.abs(Math.round(Number(dash.net_split_balance || 0))).toLocaleString('en-IN')}`
                : 'include friend splits'}
            </span>
          </span>
          <button className={`switch ${trueSafe ? 'on' : ''}`} role="switch" aria-checked={trueSafe} onClick={() => setTrueSafe((value) => !value)}><span /></button>
        </div>
        <div className="hero-foot"><Badge color="cream">{trueSafe ? 'SPLITS INCLUDED' : 'BEFORE SPLITS'}</Badge><span className="hero-foot-note">100% deterministic SQLite math</span></div>
        {loading && <div className="hero-loader"><LoadingRows count={2} /></div>}
        {!loading && !dashboard && <p className="inline-api-note">{loadError || 'Connect your demo API to see your real numbers.'}</p>}
      </Card>

      <Card className="goal-card">
        {(() => {
          const goalTitle = displayText(getField(goal, 'title', 'name', 'label'), 'Your savings goal')
          return (
            <>
              <div className="goal-top"><Eyebrow icon={<Sparkles size={14} />}>BIG DREAM ENERGY</Eyebrow><Badge color="saffron">PRIMARY GOAL</Badge></div>
              <div className="goal-title-row"><h2>{goalTitle}</h2><span className="goal-emoji" aria-hidden="true">{getGoalIcon(goalTitle)}</span></div>
              <div className="goal-amounts"><Money value={savingsCurrent} /><span>of</span><Money value={savingsTarget} /></div>
              <ProgressBar value={goalPercent} color="orange" label="Primary savings goal progress" />
              <div className="goal-foot"><span>{goalPercent === undefined ? 'Waiting for goal progress' : `${Math.round(goalPercent)}% there`}</span><span>{getGoalSubtitle(goalTitle)}</span></div>
            </>
          )
        })()}
      </Card>

      <Card className="saved-card">
        <div className="saved-icon"><Trophy size={20} /></div>
        <div className="saved-content">
          <Eyebrow>MONEY SAVED BY RESISTING</Eyebrow>
          <Money value={getField(dash, 'money_saved_by_resisting')} className="saved-value" />
          <span className="saved-count">{displayText(getField(dash, 'impulses_dodged_count'), '0')} impulse buys dodged</span>
        </div>
        <div className="saved-stamp">NICE<br />ONE!</div>
      </Card>

      <Card className="leaks-card">
        <div className="section-head"><div><Eyebrow icon={<Flame size={14} />}>THE SNEAKY STUFF</Eyebrow><h2>Silent leak alerts</h2></div><Badge color="red">NO JUDGEMENT</Badge></div>
        {loading ? <LoadingRows count={2} /> : leaks.length ? <div className="leak-list">{leaks.slice(0, 4).map((entry, index) => <div className="leak-row" key={entry.id}><span className={`leak-icon leak-${index % 3}`}>{index % 3 === 0 ? '◷' : index % 3 === 1 ? '↻' : '·'}</span><span className="leak-text"><strong>{entry.title}</strong><small>{entry.description}</small></span><span className="leak-amount"><Money value={entry.amount} /></span></div>)}</div> : <EmptyState title="No leaks spotted yet" detail={loadError ? 'Connect to your demo API to scan your spending patterns.' : 'Your real leak insights will show up here once the API has data.'} />}
        {anomalies.length > 0 && (
          <div className="anomaly-block">
            <div className="anomaly-head">
              <strong><AlertTriangle size={13} /> Unusual Spikes &amp; Anomalies</strong>
              <Badge color="saffron">{anomalies.length} FLAGGED</Badge>
            </div>
            <div className="anomaly-list">
              {anomalies.slice(0, 3).map((item, idx) => {
                const a = asRecord(item)
                return (
                  <div className="anomaly-row" key={String(a.transaction_id || idx)}>
                    <div className="anomaly-copy">
                      <strong>{displayText(a.merchant, 'Spike')}</strong>
                      <small>{displayText(a.reason, 'Unusual transaction')}</small>
                    </div>
                    <div className="anomaly-right">
                      <Badge color={String(a.direction) === 'credit' ? 'mint' : 'red'}>{displayText(a.multiplier, '2')}x</Badge>
                      <Money value={a.amount} />
                    </div>
                  </div>
                )
              })}
            </div>
          </div>
        )}
        <div className="model-footer"><Badge color="ink">SILENT LEAK &amp; ANOMALY DETECTOR</Badge><span>Spotted in your own spending data</span></div>
      </Card>

      <Card className="impulse-card">
        <div className="impulse-header"><div><Eyebrow icon={<Heart size={14} />}>PAUSE BEFORE THE PAY</Eyebrow><h2>Should I buy this?</h2><p>Zero judgement. Just your goals in the room.</p></div><div className="sticker-coin">₹<span>hmm?</span></div></div>
        <form className="assess-form" onSubmit={assess}>
          <label className="field-label">What caught your eye?<input className="field" value={item} onChange={(e) => setItem(e.target.value)} placeholder="Sony WH-CH520 Headphones" required={!image} /></label>
          <RegretRadarPill input={item} />
          <div className="form-row">
            <label className="field-label">Price<input className="field rupee-input" inputMode="numeric" type="number" min="1" step="1" value={price} onChange={(e) => setPrice(e.target.value)} placeholder="₹ 2500" required={!image} /></label>
            <label className="field-label">Category<select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="electronics">Electronics / Tech</option>
              <option value="food_dining">Food & Dining</option>
              <option value="shopping">Shopping</option>
              <option value="transport">Travel / Transport</option>
              <option value="entertainment">Entertainment</option>
              <option value="other">Other</option>
            </select></label>
          </div>
          <label className="upload-mini"><Camera size={16} /><span>{image ? image.name : 'Add a product/cart screenshot (Document AI)'}</span><input type="file" accept="image/*" onChange={(e) => setImage(e.target.files?.[0] || null)} /></label>
          <label className="check-row"><input type="checkbox" checked={clonedVoice} onChange={(e) => setClonedVoice(e.target.checked)} /><span>Warn me in my cloned voice</span><Badge color="lavender">CONTENT STUDIO</Badge></label>
          <button className="button button-primary button-wide" disabled={assessing}>{assessing ? <Spinner label="Checking your numbers…" /> : <>Convince me <ArrowUpRight size={16} /></>}</button>
        </form>
        {Boolean(assessment) && <div className="assessment-result">
          <div className="result-title">
            <div>
              <Eyebrow icon={<Sparkles size={13} />}>SARVAM PRISM {resultLang !== 'en-IN' ? `· MAYURA (${resultLang})` : ''}</Eyebrow>
              <h3>Here's the vibe check</h3>
            </div>
            <Badge color={verdictTone}>{verdict || 'CHECKED'}</Badge>
          </div>
          {(buyProbability !== undefined || waitProbability !== undefined || avoidProbability !== undefined) ? <div className="prob-grid"><ProbabilityMeter value={buyProbability} tone="mint" label="BUY" /><ProbabilityMeter value={waitProbability} tone="sun" label="WAIT" /><ProbabilityMeter value={avoidProbability} tone="red" label="AVOID" /></div> : <EmptyState title="Verdict received" detail="Probability scores were not included with this API response." />}
          {Number(shortfallVal || 0) > 0 && <div className="shortfall-note"><AlertTriangle size={14} /><span>Exceeds Safe-to-Spend by <Money value={shortfallVal} /></span></div>}
          {explanation && <p className="coach-copy">“{explanation}”</p>}
          <div className="result-actions">
            <AudioButton audioBase64={audio} label={voiceSource === 'cloned_voice' ? 'Play cloned voice' : 'Play Bulbul v4 warning'} />
            {canPark && <button className="button button-mint button-small" onClick={() => void parkInShield()} disabled={parking}>{parking ? <Spinner label="Parking…" /> : <>Park in 48h Shield</>}</button>}
            <button className="text-button" onClick={() => { setOverrideItem(assessment); setExcuse(''); setExcuseAudio(null) }}>Convince me first →</button>
          </div>
        </div>}
      </Card>

      <Card className="shield-card">
        <div className="section-head"><div><Eyebrow icon={<Shield size={14} />}>ACTIVE 48-HOUR IMPULSE SHIELD</Eyebrow><h2>Let it cool. Let it go?</h2></div><Badge color="indigo">{shield.length} IN THE WAIT ZONE</Badge></div>
        {loading ? <LoadingRows count={2} /> : shield.length ? <div className="shield-list">{shield.map((entry, index) => {
          const id = String(getField(entry, 'id', 'item_id', 'impulse_id') || index)
          return <div className="shield-row" key={id}>
            <span className="shield-time"><Clock3 size={15} /></span>
            <div className="shield-item">
              <strong>{displayText(getField(entry, 'item_name', 'name', 'title'), 'Something you were eyeing')}</strong>
              <small><Countdown expiresAt={getField(entry, 'cooling_off_until', 'expires_at')} hoursRemaining={getField(entry, 'hours_remaining')} fallback="Cooling down" /></small>
            </div>
            <div className="shield-price">
              <Money value={getField(entry, 'amount', 'price')} />
              <button className="button button-mint button-small" onClick={() => void resist(entry)} disabled={resisting === id}>{resisting === id ? <Spinner label="Boosting…" /> : <>I resisted → Boost Goal <ArrowDownRight size={14} /></>}</button>
            </div>
          </div>
        })}</div> : <EmptyState title="Your shield is quiet" detail="Park an impulse check above and it will cool down here for 48 hours." />}
        <div className="shield-footer"><span>Every “not today” is a “yes” to something bigger.</span><span className="sparkle-asterisk">✳</span></div>
      </Card>
    </div>

    {Boolean(personData.archetype_name) && (
      <Card className="personality-card">
        <div className="section-head">
          <div className="personality-title">
            <span className="personality-emoji" aria-hidden="true">{displayText(personData.badge_emoji, '✨')}</span>
            <div>
              <Eyebrow icon={<Sparkles size={13} />}>FINANCIAL PERSONALITY · LEDGER ARCHETYPE</Eyebrow>
              <h2>{displayText(personData.archetype_name)}</h2>
              <p className="personality-tagline">{displayText(personData.tagline)}</p>
            </div>
          </div>
          <Badge color={Number(personData.risk_score || 0) >= 60 ? 'red' : Number(personData.risk_score || 0) >= 40 ? 'saffron' : 'mint'}>
            RISK SCORE {displayText(personData.risk_score, '0')}/100
          </Badge>
        </div>
        <div className="personality-traits">
          {personTraits.slice(0, 3).map((trait, i) => (
            <div className="personality-trait" key={i}><span>0{i + 1}</span><p>{trait}</p></div>
          ))}
        </div>
        {Boolean(personData.roast_one_liner) && (
          <p className="personality-roast">“{displayText(personData.roast_one_liner)}”</p>
        )}
      </Card>
    )}

    <Card className="expenses-section">
      <div className="section-head">
        <div>
          <Eyebrow icon={<ReceiptText size={14} />}>LIVE LEDGER · DETERMINISTIC SQLITE</Eyebrow>
          <h2>Expenses Made</h2>
          {regretTotal > 0 && (
            <div
              className="regret-memory-pill"
              title="Kharcha injects your Regret Memory into future impulse checks, Call Kharcha voice warnings, and roasts."
            >
              <AlertTriangle size={12} />
              <span><strong>Regret Memory:</strong> <Money value={regretTotal} /> across {regretCount} buy{regretCount === 1 ? '' : 's'} · used to warn you before future impulse buys</span>
            </div>
          )}
        </div>
        <div className="expenses-tabs">
          <button
            type="button"
            className={`pill-tab ${expenseView === 'confirmed' ? 'pill-tab-active' : ''}`}
            onClick={() => setExpenseView('confirmed')}
          >
            Confirmed Expenses
          </button>
          <button
            type="button"
            className={`pill-tab ${expenseView === 'backlog' ? 'pill-tab-active' : ''}`}
            onClick={() => setExpenseView('backlog')}
          >
            Date Backlog {backlogCount > 0 && <Badge color="saffron">{backlogCount}</Badge>}
          </button>
        </div>
      </div>

      {expenseView === 'confirmed' && (
        <div className="expenses-controls">
          <div className="expenses-filters">
            {([
              ['today', 'Today'],
              ['week', 'This Week'],
              ['month', 'This Month'],
              ['all', 'All'],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`filter-pill ${!expenseDate && expenseRange === key ? 'filter-pill-active' : ''}`}
                onClick={() => { setExpenseDate(''); setExpenseRange(key) }}
              >
                {label}
              </button>
            ))}
            <input
              type="date"
              className="date-filter-input"
              value={expenseDate}
              onChange={(e) => setExpenseDate(e.target.value)}
              aria-label="Filter expenses by exact date"
            />
          </div>
          <div className="expenses-filters">
            {[
              ['all', 'All Categories'],
              ['food_dining', 'Food'],
              ['transport', 'Transport'],
              ['groceries', 'Groceries'],
              ['electronics', 'Electronics'],
              ['shopping', 'Shopping'],
              ['academics', 'Academics'],
              ['rent_utilities', 'Utilities'],
            ].map(([catKey, catLabel]) => (
              <button
                key={catKey}
                type="button"
                className={`filter-pill ${expenseCategory === catKey ? 'filter-pill-active' : ''}`}
                onClick={() => setExpenseCategory(catKey)}
              >
                {catLabel}
              </button>
            ))}
          </div>
        </div>
      )}

      {expensesLoading ? (
        <LoadingRows count={3} />
      ) : expenses.length ? (
        <div className="expenses-list">
          {expenses.map((entry, idx) => {
            const r = asRecord(entry)
            const txnId = String(r.id || idx)
            const acct = String(r.account || 'bank').toLowerCase() === 'cash' ? 'Cash' : 'Bank / UPI'
            const cat = String(r.category || 'other').replace(/_/g, ' ')
            const txnDate = String(r.date || new Date().toISOString().slice(0, 10))
            const isRegretted = Boolean(r.is_regretted)
            const regretNote = typeof r.regret_note === 'string' ? r.regret_note : ''
            const editingRegret = regretDraftId === txnId
            return (
              <div className={`expense-row ${isRegretted ? 'expense-row-regretted' : ''}`} key={txnId}>
                <div className="expense-main">
                  <strong>{displayText(r.merchant, 'Expense')}</strong>
                  <div className="expense-meta">
                    <Badge color="cream">{cat}</Badge>
                    <Badge color={acct === 'Cash' ? 'saffron' : 'indigo'}>{acct}</Badge>
                    <span><Calendar size={11} style={{ display: 'inline', marginRight: 3 }} />{txnDate}</span>
                    {isRegretted && regretNote && <span className="regret-note-tag">“{regretNote}”</span>}
                  </div>
                  {editingRegret && (
                    <div className="regret-note-inline">
                      <input
                        type="text"
                        className="date-filter-input"
                        value={regretNoteDraft}
                        onChange={(e) => setRegretNoteDraft(e.target.value)}
                        placeholder="Why did you regret it? (optional)"
                      />
                      <button
                        type="button"
                        className="button button-small button-primary"
                        disabled={regretBusyId === txnId}
                        onClick={() => void saveRegretToggle(txnId, true, regretNoteDraft)}
                      >
                        {regretBusyId === txnId ? <Spinner label="Saving…" /> : 'Save regret'}
                      </button>
                      <button type="button" className="text-button" onClick={() => setRegretDraftId(null)}>Cancel</button>
                    </div>
                  )}
                </div>
                <div className="expense-right">
                  <Money value={r.amount} />
                  {expenseView === 'confirmed' && (
                    <button
                      type="button"
                      className={`regret-toggle-btn ${isRegretted ? 'regret-toggle-active' : ''}`}
                      disabled={regretBusyId === txnId}
                      onClick={() => {
                        if (isRegretted) {
                          void saveRegretToggle(txnId, false)
                        } else {
                          setRegretDraftId(txnId)
                          setRegretNoteDraft(regretNote || '')
                        }
                      }}
                      title={isRegretted ? 'Click to unmark regret' : 'Mark as regretted purchase'}
                    >
                      {regretBusyId === txnId ? '…' : isRegretted ? 'Regretted ✓' : 'Regret'}
                    </button>
                  )}
                  {expenseView === 'backlog' && (
                    <div className="backlog-inline">
                      <input
                        type="date"
                        className="date-filter-input"
                        value={backlogDates[txnId] ?? txnDate}
                        onChange={(e) => setBacklogDates((prev) => ({ ...prev, [txnId]: e.target.value }))}
                        aria-label={`Confirm date for ${displayText(r.merchant, 'expense')}`}
                      />
                      <button
                        type="button"
                        className="button button-mint button-small"
                        disabled={confirmingDateId === txnId}
                        onClick={() => void confirmBacklogDate(txnId, txnDate)}
                      >
                        {confirmingDateId === txnId ? <Spinner label="Saving…" /> : <><Check size={13} /> Confirm date</>}
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      ) : (
        <EmptyState
          title={expenseView === 'backlog' ? 'No unconfirmed dates' : 'No expenses match these filters'}
          detail={
            expenseView === 'backlog'
              ? 'Voice notes or receipts without a clear date appear here until you confirm their date.'
              : 'Try switching the date range to This Month or All, or log a spend in Speak & Log.'
          }
        />
      )}
    </Card>

    <Modal open={Boolean(overrideItem)} title="Convince Me First" onClose={() => setOverrideItem(null)} className="narrow-modal">
      <form className="modal-form" onSubmit={submitOverride}>
        <p className="modal-intro">No shame—make your case. Voice excuses are transcribed with <strong>Sarvam Dictate</strong> using your goals & merchants as keyterms.</p>
        <label className="field-label">Your reason<textarea className="field textarea" value={excuse} onChange={(e) => setExcuse(e.target.value)} placeholder="I need these headphones for placement interviews…" required={!excuseAudio} rows={4} /></label>
        <div className="voice-entry-row"><VoiceRecorder onRecording={(file) => { setExcuseAudio(file); notify({ title: 'Voice excuse ready', message: 'Re-check when you are ready.', tone: 'info' }) }} label="Record your reason" maxSeconds={30} /><span className="or-divider">or upload</span></div>
        <label className="upload-mini"><Camera size={15} /><span>{excuseAudio ? excuseAudio.name : 'Choose an audio file'}</span><input type="file" accept="audio/*" onChange={(e) => setExcuseAudio(e.target.files?.[0] || null)} /></label>
        <button className="button button-primary button-wide" type="submit" disabled={overrideBusy}>{overrideBusy ? <Spinner label="Re-evaluating…" /> : <>Re-check my case <ArrowUpRight size={15} /></>}</button>
      </form>
    </Modal>
  </div>
}
