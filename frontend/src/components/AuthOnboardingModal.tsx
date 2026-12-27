import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, Check, FileUp, LogOut, Plus, ShieldCheck, Sparkles, Trash2, UserPlus } from 'lucide-react'
import { apiForm, apiJson, asRecord, getField, type JsonRecord } from '../api/client'
import { useSession, type AuthUser } from '../context/SessionContext'
import { Badge, Modal, Spinner } from './ui'

type GoalDraft = {
  title: string
  target_amount: string
  monthly_pledge: string
}

const DEFAULT_CATEGORIES = ['Chai & Snacks', 'PG / Rent', 'Swiggy / Zomato', 'Auto & Metro', 'Books & Courses']

export function AuthOnboardingModal({
  open,
  initialMode = 'register',
  onClose,
}: {
  open: boolean
  initialMode?: 'register' | 'login' | 'edit'
  onClose: () => void
}) {
  const { currentUser, setAuthenticatedSession, refreshAuthUser, logoutToDemo, bumpLedgerVersion, notify } = useSession()
  const [mode, setMode] = useState<'register' | 'login' | 'edit'>(initialMode)
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  // Step 1 fields
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [monthlyBudget, setMonthlyBudget] = useState('15000')
  const [bankBalance, setBankBalance] = useState('8000')
  const [cashBalance, setCashBalance] = useState('1200')
  const [emergencyReserve, setEmergencyReserve] = useState('1500')

  // Step 2 fields
  const [goals, setGoals] = useState<GoalDraft[]>([
    { title: 'New Laptop', target_amount: '45000', monthly_pledge: '2000' },
  ])
  const [categories, setCategories] = useState<string[]>(DEFAULT_CATEGORIES)
  const [newCategory, setNewCategory] = useState('')

  // Step 3 fields (optional statement / UPI screenshot upload)
  const [uploadFile, setUploadFile] = useState<File | null>(null)
  const [uploadResult, setUploadResult] = useState<string>('')

  const wasOpenRef = useRef(false)

  useEffect(() => {
    const justOpened = open && !wasOpenRef.current
    wasOpenRef.current = open
    if (!justOpened) return

    setError('')
    setUploadFile(null)
    setUploadResult('')
    if (currentUser && initialMode === 'edit') {
      setMode('edit')
      setStep(1)
      setName(currentUser.name || '')
      setMonthlyBudget(String(currentUser.profile?.monthly_budget ?? 15000))
      setBankBalance(String(currentUser.profile?.bank_balance ?? 8000))
      setCashBalance(String(currentUser.profile?.cash_balance ?? 1200))
      setEmergencyReserve(String(currentUser.profile?.emergency_reserve ?? 1500))
      setCategories(currentUser.custom_categories?.length ? currentUser.custom_categories : DEFAULT_CATEGORIES)
    } else {
      setMode(initialMode === 'login' ? 'login' : 'register')
      setStep(1)
    }
  }, [open, initialMode, currentUser])

  const addCategoryChip = () => {
    const cleaned = newCategory.trim()
    if (!cleaned) return
    if (!categories.some((c) => c.toLowerCase() === cleaned.toLowerCase())) {
      setCategories((prev) => [...prev, cleaned])
    }
    setNewCategory('')
  }

  const removeCategoryChip = (target: string) => {
    setCategories((prev) => prev.filter((c) => c !== target))
  }

  const updateGoal = (idx: number, field: keyof GoalDraft, value: string) => {
    setGoals((prev) => prev.map((g, i) => (i === idx ? { ...g, [field]: value } : g)))
  }

  const addGoalRow = () => {
    setGoals((prev) => [...prev, { title: '', target_amount: '', monthly_pledge: '' }])
  }

  const removeGoalRow = (idx: number) => {
    setGoals((prev) => prev.filter((_, i) => i !== idx))
  }

  const handleLogin = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const res = await apiJson<{ access_token: string; user: AuthUser }>('/auth/login', {
        email: email.trim(),
        password,
      })
      setAuthenticatedSession(res.access_token, res.user)
      notify({ title: `Welcome back, ${res.user.name.split(' ')[0]}!`, message: 'Your personal pocket ledger is loaded.', tone: 'success' })
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not sign in. Please check your credentials.')
    } finally {
      setBusy(false)
    }
  }

  const handleStep1Submit = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (mode === 'edit' && currentUser) {
        await apiJson('/auth/onboarding', {
          name: name.trim() || currentUser.name,
          monthly_budget: Number(monthlyBudget) || 0,
          bank_balance: Number(bankBalance) || 0,
          cash_balance: Number(cashBalance) || 0,
          emergency_reserve: Number(emergencyReserve) || 0,
        }, 'PUT')
        await refreshAuthUser()
        bumpLedgerVersion()
        setStep(2)
      } else {
        const res = await apiJson<{ access_token: string; user: AuthUser }>('/auth/register', {
          name: name.trim(),
          email: email.trim(),
          password,
          monthly_budget: Number(monthlyBudget) || 0,
          bank_balance: Number(bankBalance) || 0,
          cash_balance: Number(cashBalance) || 0,
          emergency_reserve: Number(emergencyReserve) || 0,
        })
        setAuthenticatedSession(res.access_token, res.user)
        notify({ title: 'Account created!', message: 'Now personalize your goals and categories.', tone: 'success' })
        setStep(2)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save your profile.')
    } finally {
      setBusy(false)
    }
  }

  const handleStep2Submit = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const validGoals = goals
        .map((g) => ({
          title: g.title.trim(),
          target_amount: Number(g.target_amount),
          monthly_pledge: Number(g.monthly_pledge) || 0,
        }))
        .filter((g) => g.title && Number.isFinite(g.target_amount) && g.target_amount > 0)

      await apiJson('/auth/onboarding', {
        custom_categories: categories,
        goals: validGoals,
      }, 'PUT')
      await refreshAuthUser()
      bumpLedgerVersion()
      setStep(3)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save goals & categories.')
    } finally {
      setBusy(false)
    }
  }

  const handleStep3Upload = async () => {
    if (!uploadFile) {
      onClose()
      return
    }
    setError('')
    setBusy(true)
    try {
      const form = new FormData()
      form.append('file', uploadFile)
      form.append('account', 'bank')
      form.append('auto_save', 'true')
      const res = await apiForm<JsonRecord>('/ingest/receipt', form)
      const rec = asRecord(res)
      const savedTxns = getField<unknown[]>(rec, 'saved_transactions')
      const count = Array.isArray(savedTxns) && savedTxns.length > 0 ? savedTxns.length : 1
      setUploadResult(`Imported ${count} transaction${count > 1 ? 's' : ''} with PII scrubbed!`)
      bumpLedgerVersion()
      notify({ title: 'Statement / receipt imported', message: 'Your live dashboard is updated.', tone: 'success' })
      window.setTimeout(() => onClose(), 700)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not parse that file. You can skip and add items later.')
    } finally {
      setBusy(false)
    }
  }

  const modalTitle =
    mode === 'login'
      ? 'Sign in to Kharcha'
      : mode === 'edit'
        ? 'Personalize your pocket'
        : 'Create your Kharcha profile'

  return (
    <Modal open={open} title={modalTitle} onClose={onClose} className="onboarding-modal">
      {mode !== 'edit' && step === 1 && (
        <div className="pill-tabs onboarding-mode-tabs">
          <button
            type="button"
            className={`pill-tab ${mode === 'register' ? 'pill-tab-active' : ''}`}
            onClick={() => { setMode('register'); setError('') }}
          >
            <UserPlus size={13} /> Create My Profile
          </button>
          <button
            type="button"
            className={`pill-tab ${mode === 'login' ? 'pill-tab-active' : ''}`}
            onClick={() => { setMode('login'); setError('') }}
          >
            Sign In
          </button>
        </div>
      )}

      {mode === 'login' ? (
        <form className="onboarding-form" onSubmit={handleLogin}>
          <p className="onboarding-sub">Sign in to access your private ledger, goals, and synced Call Kharcha voice memory.</p>
          <label className="field-label">
            <span>Email</span>
            <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@college.edu" />
          </label>
          <label className="field-label">
            <span>Password</span>
            <input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" />
          </label>
          {error && <p className="inline-error">{error}</p>}
          <button className="button button-primary button-wide" type="submit" disabled={busy}>
            {busy ? <Spinner label="Signing in…" /> : <>Sign in <ArrowRight size={15} /></>}
          </button>
        </form>
      ) : (
        <>
          <div className="wizard-steps" aria-label="Onboarding progress">
            <span className={`wizard-step ${step === 1 ? 'wizard-step-active' : step > 1 ? 'wizard-step-done' : ''}`}>1. Balances</span>
            <span className={`wizard-step ${step === 2 ? 'wizard-step-active' : step > 2 ? 'wizard-step-done' : ''}`}>2. Goals &amp; Tags</span>
            <span className={`wizard-step ${step === 3 ? 'wizard-step-active' : ''}`}>3. Import (Optional)</span>
          </div>

          {step === 1 && (
            <form className="onboarding-form" onSubmit={handleStep1Submit}>
              <div className="field-grid-2">
                <label className="field-label">
                  <span>Your Name</span>
                  <input type="text" required value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Siddharth" />
                </label>
                {mode === 'register' && (
                  <label className="field-label">
                    <span>Email</span>
                    <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
                  </label>
                )}
              </div>
              {mode === 'register' && (
                <label className="field-label">
                  <span>Password (min 6 characters)</span>
                  <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Choose a password" />
                </label>
              )}
              <div className="field-grid-2">
                <label className="field-label">
                  <span>Monthly Budget (₹)</span>
                  <input type="number" min="0" step="100" value={monthlyBudget} onChange={(e) => setMonthlyBudget(e.target.value)} />
                </label>
                <label className="field-label">
                  <span>Emergency Reserve (₹)</span>
                  <input type="number" min="0" step="100" value={emergencyReserve} onChange={(e) => setEmergencyReserve(e.target.value)} />
                </label>
                <label className="field-label">
                  <span>Bank / UPI Balance (₹)</span>
                  <input type="number" min="0" step="100" value={bankBalance} onChange={(e) => setBankBalance(e.target.value)} />
                </label>
                <label className="field-label">
                  <span>Cash in Wallet (₹)</span>
                  <input type="number" min="0" step="50" value={cashBalance} onChange={(e) => setCashBalance(e.target.value)} />
                </label>
              </div>
              {error && <p className="inline-error">{error}</p>}
              <div className="onboarding-actions">
                {mode === 'edit' && currentUser && (
                  <button
                    type="button"
                    className="button button-secondary"
                    onClick={() => { logoutToDemo(); onClose() }}
                  >
                    <LogOut size={14} /> Log out
                  </button>
                )}
                <button className="button button-primary button-wide" type="submit" disabled={busy}>
                  {busy ? <Spinner label="Saving profile…" /> : <>Continue to Goals <ArrowRight size={15} /></>}
                </button>
              </div>
            </form>
          )}

          {step === 2 && (
            <form className="onboarding-form" onSubmit={handleStep2Submit}>
              <div className="onboarding-block">
                <div className="onboarding-block-head">
                  <strong>Savings Goals</strong>
                  <button type="button" className="filter-pill" onClick={addGoalRow}>
                    <Plus size={12} /> Add goal
                  </button>
                </div>
                {goals.map((g, idx) => (
                  <div className="goal-draft-row" key={idx}>
                    <input
                      type="text"
                      placeholder="Goal title (e.g. Goa Trip)"
                      value={g.title}
                      onChange={(e) => updateGoal(idx, 'title', e.target.value)}
                    />
                    <input
                      type="number"
                      min="1"
                      placeholder="Target ₹"
                      value={g.target_amount}
                      onChange={(e) => updateGoal(idx, 'target_amount', e.target.value)}
                    />
                    <input
                      type="number"
                      min="0"
                      placeholder="Monthly ₹"
                      value={g.monthly_pledge}
                      onChange={(e) => updateGoal(idx, 'monthly_pledge', e.target.value)}
                    />
                    {goals.length > 1 && (
                      <button type="button" className="icon-button" onClick={() => removeGoalRow(idx)} aria-label="Remove goal">
                        <Trash2 size={14} />
                      </button>
                    )}
                  </div>
                ))}
              </div>

              <div className="onboarding-block">
                <strong>Custom Spend Categories</strong>
                <div className="sample-chips">
                  {categories.map((cat) => (
                    <span className="file-chip" key={cat}>
                      <span>{cat}</span>
                      <button type="button" onClick={() => removeCategoryChip(cat)} aria-label={`Remove ${cat}`}>×</button>
                    </span>
                  ))}
                </div>
                <div className="chip-add-row">
                  <input
                    type="text"
                    value={newCategory}
                    onChange={(e) => setNewCategory(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); addCategoryChip() } }}
                    placeholder="Add custom tag (e.g. Gym, Mess Fees)"
                  />
                  <button type="button" className="button button-secondary" onClick={addCategoryChip}>
                    <Plus size={14} /> Add
                  </button>
                </div>
              </div>

              {error && <p className="inline-error">{error}</p>}
              <div className="onboarding-actions">
                <button type="button" className="button button-secondary" onClick={() => setStep(3)}>
                  Skip step
                </button>
                <button className="button button-primary" type="submit" disabled={busy}>
                  {busy ? <Spinner label="Saving…" /> : <>Save &amp; Continue <ArrowRight size={15} /></>}
                </button>
              </div>
            </form>
          )}

          {step === 3 && (
            <div className="onboarding-form">
              <div className="onboarding-upload-card">
                <Badge color="mint"><ShieldCheck size={12} /> PII-SCRUBBED DOCUMENT AI</Badge>
                <h3>Import a Bank PDF or UPI Screenshot</h3>
                <p>Optionally upload a recent UPI receipt or PDF statement to pre-populate your ledger. PAN, IFSC, UTR, and account numbers are scrubbed automatically.</p>
                <label className="upload-drop-label">
                  <FileUp size={16} />
                  <span>{uploadFile ? uploadFile.name : 'Choose PDF statement or UPI screenshot'}</span>
                  <input
                    type="file"
                    accept=".pdf,application/pdf,image/png,image/jpeg,image/webp"
                    onChange={(e) => {
                      setUploadFile(e.target.files?.[0] || null)
                      setUploadResult('')
                      setError('')
                    }}
                  />
                </label>
                {uploadResult && <p className="confirmed"><Check size={14} /> {uploadResult}</p>}
              </div>
              {error && <p className="inline-error">{error}</p>}
              <div className="onboarding-actions">
                <button type="button" className="button button-secondary" onClick={onClose} disabled={busy}>
                  Skip for now
                </button>
                <button type="button" className="button button-primary" onClick={() => void handleStep3Upload()} disabled={busy}>
                  {busy ? <Spinner label="Extracting…" /> : uploadFile ? <><Sparkles size={14} /> Import &amp; Finish</> : 'Finish & Open Dashboard'}
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </Modal>
  )
}
