import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ArrowDownLeft, ArrowUpRight, Check, FileImage, HandCoins, Mic2, ReceiptText, RefreshCw, ScanLine, Send, Users } from 'lucide-react'
import { api, apiForm, apiJson, asRecord, displayText, getField, getList } from '../api/client'
import type { CashCheckinResponse, DashboardResponse, ReceiptIngestResponse, SplitLedgerResponse, SplitResponse } from '../api/types'
import { useSession } from '../context/SessionContext'
import { Badge, Card, EmptyState, Eyebrow, Money, Spinner } from '../components/ui'
import { RegretRadarPill } from '../components/RegretRadarPill'
import { VoiceRecorder } from '../components/VoiceRecorder'

export default function SpeakPage() {
  const { notify, bumpLedgerVersion, ledgerVersion } = useSession()
  const [cashText, setCashText] = useState('')
  const [cashAudio, setCashAudio] = useState<File | null>(null)
  const [cashPreview, setCashPreview] = useState<unknown>(null)
  const [cashItemAccounts, setCashItemAccounts] = useState<Record<number, 'bank' | 'cash'>>({})
  const [cashBusy, setCashBusy] = useState(false)
  const [cashBalance, setCashBalance] = useState<number | undefined>(undefined)
  const [receiptFile, setReceiptFile] = useState<File | null>(null)
  const [receiptPreview, setReceiptPreview] = useState<unknown>(null)
  const [receiptBusy, setReceiptBusy] = useState(false)
  const [sampleBusy, setSampleBusy] = useState(false)
  const [sampleRedactionBanner, setSampleRedactionBanner] = useState('')
  const [splitText, setSplitText] = useState('')
  const [splitPreview, setSplitPreview] = useState<unknown>(null)
  const [splits, setSplits] = useState<unknown[]>([])
  const [splitBusy, setSplitBusy] = useState(false)

  const loadLedger = useCallback(async () => {
    const [dashResult, splitResult] = await Promise.allSettled([
      api<DashboardResponse>('/dashboard'),
      api<SplitLedgerResponse>('/splits'),
    ])
    if (dashResult.status === 'fulfilled') {
      const snap = asRecord(getField(dashResult.value, 'snapshot') || dashResult.value)
      const cb = Number(getField(snap, 'cash_balance'))
      if (Number.isFinite(cb)) setCashBalance(cb)
    }
    if (splitResult.status === 'fulfilled') {
      const openList = getList(splitResult.value, 'open_splits', 'splits', 'items', 'data')
      setSplits(openList)
    }
  }, [])
  useEffect(() => { void loadLedger() }, [loadLedger, ledgerVersion])

  const parseCash = async (event?: FormEvent) => {
    event?.preventDefault()
    if (!cashText.trim() && !cashAudio) return notify({ title: 'Add what you spent', message: 'Type a note or record a voice entry.', tone: 'info' })
    setCashBusy(true)
    try {
      const result = cashAudio
        ? (() => {
            const form = new FormData()
            form.append('audio', cashAudio)
            if (cashText.trim()) form.append('text', cashText.trim())
            return apiForm<CashCheckinResponse>('/cash/checkin/parse', form)
          })()
        : apiJson<CashCheckinResponse>('/cash/checkin/parse', { text: cashText.trim() })
      const resolved = await result
      setCashPreview(resolved)
      const parsedList = getList(asRecord(resolved), 'parsed_items', 'items')
      const initialAccounts: Record<number, 'bank' | 'cash'> = {}
      parsedList.forEach((entry, idx) => {
        const acc = String(getField(entry, 'account') || 'cash').toLowerCase()
        initialAccounts[idx] = acc === 'bank' ? 'bank' : 'cash'
      })
      setCashItemAccounts(initialAccounts)
    } catch (error) {
      notify({ title: 'Could not parse that check-in', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setCashBusy(false)
    }
  }

  const confirmCash = async () => {
    if (!cashPreview) return
    const rec = asRecord(cashPreview)
    const rawItems = getList(rec, 'parsed_items', 'items')
    const items = rawItems.map((entry, idx) => {
      const r = asRecord(entry)
      const chosenAccount = cashItemAccounts[idx] ?? (String(r.account || 'cash').toLowerCase() === 'bank' ? 'bank' : 'cash')
      return {
        date: String(r.date || new Date().toISOString().slice(0, 10)),
        account: chosenAccount,
        type: String(r.type || 'expense'),
        category: String(r.category || 'other'),
        amount: Number(r.amount || 0),
        merchant: String(r.merchant || 'Cash Expense'),
        description: r.description ? String(r.description) : undefined,
        date_confirmed: r.date_confirmed !== false,
      }
    }).filter((i) => i.amount > 0)
    const actualCash = rec.detected_actual_cash_on_hand !== undefined && rec.detected_actual_cash_on_hand !== null
      ? Number(rec.detected_actual_cash_on_hand)
      : null

    setCashBusy(true)
    try {
      await apiJson('/cash/checkin/confirm', {
        items,
        actual_cash_on_hand: actualCash,
      })
      setCashPreview(null)
      setCashText('')
      setCashAudio(null)
      await loadLedger()
      bumpLedgerVersion()
      notify({ title: 'Cash check-in saved', message: actualCash !== null ? 'Items + explicit wallet reconciliation logged.' : 'Your cash ledger is up to date.', tone: 'success' })
    } catch (error) {
      notify({ title: 'Could not save this entry', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setCashBusy(false)
    }
  }

  const scanReceipt = async (event: FormEvent) => {
    event.preventDefault()
    if (!receiptFile) return
    setReceiptBusy(true)
    try {
      const form = new FormData()
      form.append('file', receiptFile)
      form.append('auto_save', 'false')
      setReceiptPreview(await apiForm<ReceiptIngestResponse>('/ingest/receipt', form))
    } catch (error) {
      notify({ title: 'Receipt scan failed', message: error instanceof Error ? error.message : 'Try a receipt or UPI screenshot.', tone: 'error' })
    } finally {
      setReceiptBusy(false)
    }
  }

  const confirmReceipt = async () => {
    const rec = asRecord(receiptPreview)
    const extractedList = getList(rec, 'extracted_items')
    const rowsToSave = extractedList.length ? extractedList : [rec.extracted || rec]
    setReceiptBusy(true)
    try {
      for (const entry of rowsToSave) {
        const ext = asRecord(entry)
        const amt = Number(ext.amount || 0)
        if (amt <= 0) continue
        await apiJson('/transactions', {
          date: String(ext.date || new Date().toISOString().slice(0, 10)),
          account: String(ext.account || 'bank'),
          type: String(ext.type || 'expense'),
          category: String(ext.category || 'other'),
          amount: amt,
          merchant: String(ext.merchant || 'Scanned Receipt'),
          raw_description: ext.raw_ocr_text_redacted ? String(ext.raw_ocr_text_redacted).slice(0, 480) : 'PII-scrubbed document',
          date_confirmed: ext.date_confirmed !== false,
          source: isPdfStatement ? 'statement' : 'receipt_ocr',
        })
      }
      setReceiptPreview(null)
      setReceiptFile(null)
      await loadLedger()
      bumpLedgerVersion()
      notify({
        title: rowsToSave.length > 1 ? `${rowsToSave.length} statement transactions added` : 'Receipt added',
        message: 'Balances and Expenses Made updated live.',
        tone: 'success',
      })
    } catch (error) {
      notify({ title: 'Could not add this document', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setReceiptBusy(false)
    }
  }

  const runSampleStatementPreset = async () => {
    setSampleBusy(true)
    setSampleRedactionBanner('')
    try {
      // Simulate raw Indian statement lines containing dummy PAN, IFSC, and 12-digit UTR — scrubbed locally in browser before upload
      const rawSampleRows = [
        { date: new Date().toISOString().slice(0, 10), type: 'DEBIT', amount: 199.0, desc: 'UPI/SPOTIFY INDIA/ABCDE1234F/HDFC0001234/987654321012' },
        { date: new Date().toISOString().slice(0, 10), type: 'DEBIT', amount: 340.0, desc: 'UPI/SWIGGY INSTAMART/PAN ABCDE1234F/UTR 445566778899' },
        { date: new Date().toISOString().slice(0, 10), type: 'CREDIT', amount: 120.0, desc: 'UPI/ZOMATO REFUND/IFSC HDFC0001234/REF1234567890' },
      ]
      const maskPiiLocally = (text: string) =>
        text
          .replace(/\b[A-Z]{5}[0-9]{4}[A-Z]\b/g, '[MASKED_PAN]')
          .replace(/\b[A-Z]{4}0[A-Z0-9]{6}\b/g, '[MASKED_IFSC]')
          .replace(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, '[MASKED_EMAIL]')
          .replace(/(?<!\d)\d{10,}(?!\d)/g, '[MASKED_ID]')
      const redactedRows = rawSampleRows.map((row) => ({
        ...row,
        desc: maskPiiLocally(row.desc),
      }))
      const res = await apiJson('/ingest/statement', {
        source_label: 'judge_sample_statement_redacted.csv',
        rows: redactedRows,
      })
      const imported = Number(getField(res, 'imported_count') || redactedRows.length)
      setSampleRedactionBanner(`Browser PII Guard masked dummy PAN (ABCDE1234F), IFSC (HDFC0001234) & UTRs locally, then imported ${imported} rows via Sarvam Prism + 105B.`)
      await loadLedger()
      bumpLedgerVersion()
      notify({ title: 'Sample statement ingested!', message: `${imported} PII-scrubbed rows added to your live ledger.`, tone: 'success' })
    } catch (error) {
      notify({ title: 'Sample statement failed', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setSampleBusy(false)
    }
  }

  const parseSplit = async (event?: FormEvent) => {
    event?.preventDefault()
    if (!splitText.trim()) return
    setSplitBusy(true)
    try {
      setSplitPreview(await apiJson<SplitResponse>('/splits/parse', { text: splitText.trim() }))
    } catch (error) {
      notify({ title: 'Could not parse the split', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setSplitBusy(false)
    }
  }

  const confirmSplit = async () => {
    if (!splitPreview) return
    const rec = asRecord(splitPreview)
    const rawSplits = getList(rec, 'parsed_splits', 'splits', 'people', 'items')
    const items = rawSplits.map((entry) => {
      const r = asRecord(entry)
      return {
        person_name: String(r.person_name || r.name || 'Friend'),
        amount: Number(r.amount || 0),
        direction: String(r.direction || 'owed_to_you') === 'you_owe' ? 'you_owe' : 'owed_to_you',
        description: r.description ? String(r.description) : undefined,
      }
    }).filter((s) => s.amount > 0)
    if (!items.length) return notify({ title: 'No valid splits found', message: 'Try rephrasing with names and rupee amounts.', tone: 'info' })

    setSplitBusy(true)
    try {
      await apiJson('/splits/confirm', { items })
      setSplitPreview(null)
      setSplitText('')
      await loadLedger()
      bumpLedgerVersion()
      notify({ title: 'Split saved to Udhaar ledger', tone: 'success' })
    } catch (error) {
      notify({ title: 'Could not save this split', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setSplitBusy(false)
    }
  }

  const settle = async (entry: unknown) => {
    const id = String(getField(entry, 'id', 'split_id') || '')
    try {
      await apiJson(`/splits/${encodeURIComponent(id)}/settle`, {}, 'PATCH')
      await loadLedger()
      bumpLedgerVersion()
      notify({ title: 'Settled up!', tone: 'success' })
    } catch (error) {
      notify({ title: 'Could not settle that split', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    }
  }

  const cashRecord = asRecord(cashPreview)
  const cashItems = getList(cashRecord, 'parsed_items', 'items')
  const receiptRecord = asRecord(receiptPreview)
  const receiptItems = getList(receiptRecord, 'extracted_items')
  const receiptExtractedList = receiptItems.length ? receiptItems : (receiptRecord.extracted ? [receiptRecord.extracted] : [])
  const isPdfStatement = Boolean(receiptRecord.is_pdf_statement)
  const splitRecord = asRecord(splitPreview)
  const parsedSplits = getList(splitRecord, 'parsed_splits', 'splits', 'people', 'items')

  const owedToYou = splits.filter((entry) => String(getField(entry, 'direction') || 'owed_to_you').toLowerCase() === 'owed_to_you')
  const youOwe = splits.filter((entry) => String(getField(entry, 'direction') || '').toLowerCase() === 'you_owe')
  const sampleText = (text: string) => { setCashText(text); setCashAudio(null); setCashPreview(null) }

  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-dot indigo" /> TALK IT. LOG IT. MOVE ON.</div><h1>Speak & <span className="accent-underline">log.</span></h1><p>Cash, receipts and “I got this one” — all in one place.</p></div><Badge color="indigo"><Mic2 size={13} /> SAARAS V4 · HINGLISH</Badge></div>
    <div className="speak-grid">
      <Card className="cash-card">
        <div className="section-head"><div><Eyebrow icon={<HandCoins size={14} />}>QUICK CASH CHECK-IN</Eyebrow><h2>What went out?</h2></div><Badge color="mint">CASH WALLET</Badge></div>
        <form onSubmit={parseCash}>
          <div className="voice-entry-row"><VoiceRecorder onRecording={(file) => { setCashAudio(file); notify({ title: 'Voice note ready', message: 'Tap “Hear my spend” to parse it via Saaras v4.', tone: 'info' }) }} label="Tap to speak" maxSeconds={30} /><span className="or-divider">or type it</span></div>
          {cashAudio && <div className="file-chip"><Mic2 size={14} /> {cashAudio.name}<button type="button" onClick={() => setCashAudio(null)}>×</button></div>}
          <textarea className="field textarea cash-textarea" value={cashText} onChange={(e) => setCashText(e.target.value)} placeholder="Kal shaam ko auto mein 120 gaya aur chai samosa pe 80, wallet mein 600 bacha hai…" rows={3} />
          <RegretRadarPill input={cashText} />
          <div className="sample-chips"><button type="button" className="sample-chip" onClick={() => sampleText('Kal shaam ko auto mein 120 gaya aur chai samosa pe 80 kharch hua, abhi wallet mein 600 bacha hai')}>“Auto ₹120 + chai ₹80, wallet ₹600”</button><button type="button" className="sample-chip" onClick={() => sampleText('Auto ₹80 cash')}>“Auto ₹80 cash”</button></div>
          <button type="submit" className="button button-primary button-wide" disabled={cashBusy}>{cashBusy ? <Spinner label="Listening closely…" /> : <>Hear my spend <ArrowUpRight size={16} /></>}</button>
        </form>
        {Boolean(cashPreview) && <div className="preview-box">
          <div className="preview-head"><strong>Parsed preview ({cashItems.length} item{cashItems.length === 1 ? '' : 's'})</strong><Badge color="mint">SAARAS V4 · 105B</Badge></div>
          {cashItems.map((it, idx) => {
            const acc = cashItemAccounts[idx] ?? (String(getField(it, 'account') || 'cash').toLowerCase() === 'bank' ? 'bank' : 'cash')
            return <div className="preview-facts" key={idx} style={{ alignItems: 'center' }}>
              <span>{displayText(getField(it, 'merchant'), 'Spend')} ({displayText(getField(it, 'category'), 'other')})</span>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <button
                  type="button"
                  className={`filter-pill ${acc === 'bank' ? 'filter-pill-active' : ''}`}
                  onClick={() => setCashItemAccounts((prev) => ({ ...prev, [idx]: acc === 'bank' ? 'cash' : 'bank' }))}
                  title="Click to switch between Bank / UPI and Cash"
                >
                  {acc === 'bank' ? 'Bank / UPI' : 'Cash'}
                </button>
                <Money value={getField(it, 'amount')} />
              </span>
            </div>
          })}
          {Boolean(cashRecord.reconciliation_note) && <p className="preview-meta">{displayText(cashRecord.reconciliation_note)}</p>}
          <div className="button-row"><button className="button button-mint" onClick={() => void confirmCash()} disabled={cashBusy}><Check size={15} /> Confirm to ledger</button><button className="text-button" onClick={() => setCashPreview(null)}>Edit note</button></div>
        </div>}
        <div className="reconcile-row"><RefreshCw size={14} /><span>Tracked cash wallet</span><span className="reconcile-value">{cashBalance !== undefined ? 'Live SQLite balance' : 'Waiting for ledger'}</span><Money value={cashBalance} /></div>
      </Card>

      <Card className="receipt-card">
        <div className="section-head"><div><Eyebrow icon={<ScanLine size={14} />}>DOCUMENT AI · RECEIPTS & PDF STATEMENTS</Eyebrow><h2>Scan receipt or PDF</h2></div><span className="receipt-sticker"><ReceiptText size={19} /></span></div>
        <p className="card-subtext">Upload a UPI screenshot, shop receipt, or PDF bank statement. PII is scrubbed automatically before saving.</p>
        <form onSubmit={scanReceipt}>
          <label className={`drop-zone ${receiptFile ? 'drop-has-file' : ''}`} onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); const file = event.dataTransfer.files[0]; if (file && (file.type.startsWith('image/') || file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf'))) setReceiptFile(file); else if (file) notify({ title: 'Choose a PDF or image', message: 'Accepts PDF bank statements, receipts, and UPI screenshots.', tone: 'info' }) }}><input type="file" accept=".pdf,application/pdf,image/png,image/jpeg,image/webp,image/*" onChange={(e) => setReceiptFile(e.target.files?.[0] || null)} /><span className="drop-icon"><FileImage size={20} /></span><strong>{receiptFile ? receiptFile.name : 'Drop a PDF or image, or browse'}</strong><small>PDF, PNG, JPG, WEBP · UPI screenshots & bank statements</small></label>
          <button type="submit" className="button button-secondary button-wide" disabled={!receiptFile || receiptBusy}>{receiptBusy ? <Spinner label="Reading document…" /> : <>Extract transactions <ScanLine size={15} /></>}</button>
        </form>
        <div className="judge-preset-wrap">
          <button
            type="button"
            className="button button-mint button-small button-wide"
            onClick={() => void runSampleStatementPreset()}
            disabled={sampleBusy}
          >
            {sampleBusy ? <Spinner label="Scrubbing PAN/IFSC & parsing…" /> : <>Try Sample Statement (with dummy PAN/IFSC) <ArrowUpRight size={14} /></>}
          </button>
          {sampleRedactionBanner && <p className="sample-redaction-note"><Check size={13} /> {sampleRedactionBanner}</p>}
        </div>
        {Boolean(receiptPreview) && receiptExtractedList.length > 0 && <div className="preview-box">
          <div className="preview-head"><strong>{isPdfStatement ? `${receiptExtractedList.length} statement rows found` : 'Looks right?'}</strong><Badge color="mint">DOCUMENT AI · PII-SCRUBBED</Badge></div>
          <div className="split-people">
            {receiptExtractedList.slice(0, 8).map((entry, idx) => {
              const ext = asRecord(entry)
              return <div className="person-row" key={idx}>
                <span>
                  {displayText(ext.merchant, 'Merchant')} · {displayText(ext.category, 'other')}
                  {ext.date_confirmed === false ? ' · (date unclear)' : ` · ${displayText(ext.date, '')}`}
                </span>
                <Money value={ext.amount} />
              </div>
            })}
          </div>
          {receiptExtractedList.length > 8 && <p className="preview-meta">+{receiptExtractedList.length - 8} more rows will be imported</p>}
          <button className="button button-mint button-wide" onClick={() => void confirmReceipt()} disabled={receiptBusy}><Check size={15} /> {receiptExtractedList.length > 1 ? `Confirm all ${receiptExtractedList.length} rows to ledger` : 'Confirm to ledger'}</button>
        </div>}
        <div className="privacy-note"><span>✳</span><span>Processed in-memory via Sarvam Document AI; PAN, IFSC, UTR & account numbers are scrubbed.</span></div>
      </Card>

      <Card className="split-compose-card">
        <div className="section-head"><div><Eyebrow icon={<Users size={14} />}>UDHAAR / SPLIT THE BILL</Eyebrow><h2>Who owes who?</h2></div><Badge color="saffron">NO AWKWARD TEXTS</Badge></div>
        <form onSubmit={parseSplit}>
          <div className="split-input-row">
            <textarea className="field textarea" value={splitText} onChange={(e) => setSplitText(e.target.value)} placeholder="Kabir ko 200 dene hain pizza ke aur Ananya owes me 500 for movie…" rows={3} />
            <VoiceRecorder onRecording={(file) => { setSplitBusy(true); const form = new FormData(); form.append('audio', file); void apiForm('/splits/parse', form).then(setSplitPreview).catch((error) => notify({ title: 'Could not parse voice split', message: error instanceof Error ? error.message : 'Try typing it.', tone: 'error' })).finally(() => setSplitBusy(false)) }} label="Record" maxSeconds={30} />
          </div>
          <div className="sample-chips"><button type="button" className="sample-chip" onClick={() => setSplitText('Kabir ko 200 dene hain pizza ke aur Ananya owes me 500 for movie tickets')}>“Kabir ko ₹200 dene hain, Ananya owes ₹500”</button></div>
          <button type="submit" className="button button-primary" disabled={splitBusy || !splitText.trim()}>{splitBusy ? <Spinner label="Making sense…" /> : <>Preview split <Send size={15} /></>}</button>
        </form>
        {Boolean(splitPreview) && <div className="preview-box">
          <div className="preview-head"><strong>Split preview</strong><Badge color="saffron">READ-ONLY</Badge></div>
          <p className="preview-meta">{displayText(getField(splitRecord, 'transcript'), 'Review people and amounts below before saving.')}</p>
          <div className="split-people">{parsedSplits.map((person, index) => <div className="person-row" key={index}><span>{displayText(getField(person, 'person_name', 'name'), 'Friend')} · {String(getField(person, 'direction')) === 'you_owe' ? 'you owe' : 'owes you'}</span><Money value={getField(person, 'amount')} /></div>)}</div>
          <button className="button button-mint" onClick={() => void confirmSplit()} disabled={splitBusy}><Check size={15} /> Confirm ledger</button>
        </div>}
      </Card>

      <Card className="split-ledger-card">
        <div className="section-head"><div><Eyebrow icon={<Users size={14} />}>YOUR UDHAAR LEDGER</Eyebrow><h2>Friendly reminders, zero drama.</h2></div><span className="ledger-count">{splits.length}</span></div>
        <div className="ledger-columns">
          <div className="ledger-column owed-column">
            <h3><ArrowDownLeft size={15} /> People owe you</h3>
            {owedToYou.length ? owedToYou.map((entry, index) => <div className="iou-row" key={String(getField(entry, 'id') || index)}><span className="avatar-dot">{displayText(getField(entry, 'person_name', 'name'), 'F').charAt(0)}</span><div><strong>{displayText(getField(entry, 'person_name', 'name'), 'Friend')}</strong><small>{displayText(getField(entry, 'description', 'note'), 'Split bill')}</small></div><Money value={getField(entry, 'amount')} /><button className="button button-small button-mint" onClick={() => void settle(entry)}>Settle up</button></div>) : <EmptyState title="Nobody owes you yet" detail="Parsed splits will appear here once confirmed." />}
          </div>
          <div className="ledger-column you-owe-column">
            <h3><ArrowUpRight size={15} /> You owe</h3>
            {youOwe.length ? youOwe.map((entry, index) => <div className="iou-row" key={String(getField(entry, 'id') || index)}><span className="avatar-dot avatar-orange">{displayText(getField(entry, 'person_name', 'name'), 'F').charAt(0)}</span><div><strong>{displayText(getField(entry, 'person_name', 'name'), 'Friend')}</strong><small>{displayText(getField(entry, 'description', 'note'), 'Split bill')}</small></div><Money value={getField(entry, 'amount')} /><button className="button button-small button-secondary" onClick={() => void settle(entry)}>Settle up</button></div>) : <EmptyState title="You're all clear" detail="Your share of a split bill will show up here." />}
          </div>
        </div>
      </Card>
    </div>
  </div>
}
