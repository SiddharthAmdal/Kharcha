import { useEffect, useState, type FormEvent } from 'react'
import { AlertTriangle, Bot, Brain, HeartHandshake, Send, ShieldCheck, Sparkles, Volume2 } from 'lucide-react'
import { api, apiForm, apiJson, asRecord, displayText, getField } from '../api/client'
import type { AssistantResponse } from '../api/types'
import { useSession } from '../context/SessionContext'
import { AudioButton, Badge, Card, Eyebrow, Money, Spinner } from '../components/ui'
import { RegretRadarPill } from '../components/RegretRadarPill'
import { VoiceRecorder } from '../components/VoiceRecorder'

const starters = ['Can I afford ₹3,500 sneakers?', 'Roast my Swiggy spends', 'What have I regretted?']
const personas = [
  { id: 'strict_ca', label: 'Strict CA', tagline: 'Receipts. Budgets. No excuses.', symbol: '₹', color: 'lavender' },
  { id: 'desi_mom', label: 'Desi Mom', tagline: 'Beta, this is not how savings work.', symbol: '✿', color: 'saffron' },
  { id: 'brutal_honest', label: 'Brutally Honest Friend', tagline: 'You know I love you. Still… no.', symbol: '!', color: 'mint' },
]

function answerText(value: unknown) {
  return displayText(getField(value, 'answer', 'roast', 'response', 'message', 'text', 'reply'), 'Kharcha got a response, but no reply text was included.')
}

export default function AskPage() {
  const { notify, language, ledgerVersion, chatMessages: messages, setChatMessages: setMessages, latestRoast: roast, setLatestRoast: setRoast } = useSession()
  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [roastBusy, setRoastBusy] = useState(false)
  const [persona, setPersona] = useState('strict_ca')
  const [regrets, setRegrets] = useState<unknown>(null)

  useEffect(() => {
    void api('/insights/regrets').then(setRegrets).catch(() => setRegrets(null))
  }, [ledgerVersion])

  const ask = async (prompt: string, voiceFile?: File) => {
    if (!prompt.trim() && !voiceFile) return
    const visiblePrompt = prompt.trim() || 'Voice question (Saaras v4)'
    const historyPayload = messages.slice(-6).map((m) => ({ role: m.role, content: m.text }))
    setMessages((current) => [...current, { role: 'user', text: visiblePrompt }])
    setQuestion('')
    setAsking(true)
    try {
      const result: AssistantResponse = voiceFile
        ? await (() => {
            const form = new FormData()
            form.append('audio', voiceFile)
            form.append('language_code', language)
            if (historyPayload.length) form.append('conversation_history_json', JSON.stringify(historyPayload))
            return apiForm<AssistantResponse>('/assistant/voice', form)
          })()
        : await apiJson<AssistantResponse>('/assistant/query', {
            query: prompt.trim(),
            conversation_history: historyPayload,
            language_code: language,
            include_tts: true,
          })
      const record = asRecord(result)
      const langTag = displayText(getField(record, 'language_code'), language)
      const badgeParts = ['SARVAM 105B']
      if (voiceFile) badgeParts.unshift('SAARAS V4')
      if (langTag !== 'en-IN') badgeParts.push(`MAYURA · ${langTag}`)
      if (getField(record, 'audio_base64')) badgeParts.push('BULBUL V4')

      setMessages((current) => [
        ...current,
        {
          role: 'assistant',
          text: answerText(result),
          audio: typeof getField(record, 'audio_base64') === 'string' ? getField<string>(record, 'audio_base64') : undefined,
          badge: badgeParts.join(' · '),
        },
      ])
    } catch (error) {
      setMessages((current) => [...current, { role: 'assistant', text: `I couldn't reach your money snapshot just now. ${error instanceof Error ? error.message : 'Please try again.'}` }])
    } finally {
      setAsking(false)
    }
  }

  const submitQuestion = (event: FormEvent) => { event.preventDefault(); void ask(question) }

  const makeRoast = async () => {
    setRoastBusy(true)
    setRoast(null)
    try {
      setRoast(await apiJson<AssistantResponse>('/assistant/roast', {
        tone: persona,
        language_code: language,
        include_tts: true,
      }))
    } catch (error) {
      notify({ title: 'The roast room is taking a chai break', message: error instanceof Error ? error.message : 'Try again.', tone: 'error' })
    } finally {
      setRoastBusy(false)
    }
  }

  const roastData = asRecord(roast)
  const roastCut = displayText(getField(roastData, 'actionable_cut'), '')
  const roastLang = displayText(getField(roastData, 'language_code'), language)
  const regretData = asRecord(regrets)
  const regretTotal = Number(regretData.regret_total || 0)
  const regretCount = Number(regretData.regret_count || 0)

  return <div className="page-stack">
    <div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-dot mint" /> YOUR SNAPSHOT. STRAIGHT ANSWERS.</div><h1>Ask <span className="accent-underline">Kharcha.</span></h1><p>Grounded in your ledger, not internet money advice.</p></div><Badge color="mint"><ShieldCheck size={13} /> YOUR DATA ONLY</Badge></div>
    {regretTotal > 0 && (
      <div
        className="regret-memory-banner"
        title="Kharcha remembers your flagged regrets and cites them when warning you about new impulse purchases."
      >
        <AlertTriangle size={15} />
        <span><strong>Regret Memory active:</strong> <Money value={regretTotal} /> across {regretCount} regretted buy{regretCount === 1 ? '' : 's'} — Kharcha uses this to warn you before future impulse buys.</span>
      </div>
    )}
    <div className="ask-grid">
      <Card className="chat-card">
        <div className="section-head"><div><Eyebrow icon={<Bot size={14} />}>MONEY QUESTIONS, NO SIDE-EYE</Eyebrow><h2>Ask your co-pilot</h2></div><Badge color="indigo">SNAPSHOT GROUNDED</Badge></div>
        <div className="starter-prompts"><span>Try asking</span>{starters.map((prompt) => <button className="starter-chip" key={prompt} onClick={() => void ask(prompt)}>{prompt}<span>↗</span></button>)}</div>
        <div className="chat-window" aria-live="polite">
          {!messages.length && <div className="chat-empty"><span className="bot-spark"><Sparkles size={19} /></span><strong>Let's make money make sense.</strong><p>Ask about your spending, a purchase or a goal. Answers are based on the live SQLite snapshot connected to this session.</p></div>}
          {messages.map((message, index) => <div className={`chat-message message-${message.role}`} key={index}><span className="message-avatar">{message.role === 'user' ? 'A' : <Bot size={15} />}</span><div className="message-bubble"><p>{message.text}</p>{message.badge && <div style={{ marginTop: 6 }}><Badge color="lavender">{message.badge}</Badge></div>}{message.audio && <AudioButton audioBase64={message.audio} label="Listen to answer" />}</div></div>)}
          {asking && <div className="chat-message message-assistant"><span className="message-avatar"><Bot size={15} /></span><div className="message-bubble"><Spinner label="Checking your snapshot…" /></div></div>}
        </div>
        <form className="chat-compose" onSubmit={submitQuestion}><input className="field" value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask about your money…" /><VoiceRecorder onRecording={(file) => void ask('', file)} label="Ask by voice" maxSeconds={30} /><button className="send-button" type="submit" disabled={!question.trim() || asking} aria-label="Send question"><Send size={17} /></button></form>
        <RegretRadarPill input={question} />
        <p className="grounding-note"><ShieldCheck size={13} /> Not a general finance oracle. Zero LLM arithmetic — every number comes from SQLite.</p>
      </Card>

      <Card className="roast-card">
        <div className="section-head"><div><Eyebrow icon={<Brain size={14} />}>THE SPENDING ROAST ARENA</Eyebrow><h2>Roast my spending.</h2></div><span className="roast-flame">✺</span></div>
        <p className="card-subtext">Pick your truth-teller. Powered by your real Silent Leaks & SQLite ledger.</p>
        <div className="persona-stack">{personas.map((option) => <button className={`persona-card ${persona === option.id ? 'persona-active' : ''}`} key={option.id} onClick={() => setPersona(option.id)}><span className={`persona-symbol persona-${option.color}`}>{option.symbol}</span><span><strong>{option.label}</strong><small>{option.tagline}</small></span><span className="persona-radio" /></button>)}</div>
        <button className="button button-primary button-wide roast-cta" onClick={() => void makeRoast()} disabled={roastBusy}>{roastBusy ? <Spinner label="Auditing your leaks…" /> : <>Give me the truth <HeartHandshake size={16} /></>}</button>
        {Boolean(roast) && <div className="roast-result">
          <div className="roast-result-head">
            <Badge color="saffron">{personas.find((item) => item.id === persona)?.label}</Badge>
            <Badge color="lavender">{roastLang !== 'en-IN' ? `MAYURA · ${roastLang}` : 'TOKEN FACTORY'}</Badge>
          </div>
          <p className="roast-quote">“{answerText(roast)}”</p>
          {roastCut && <p className="preview-meta" style={{ marginBottom: 10 }}><strong>Actionable cut:</strong> {roastCut}</p>}
          <div className="roast-result-foot">
            <span><Volume2 size={14} /> Leak-aware · {displayText(getField(roastData, 'model_used'), 'glm5.3-flash')}</span>
            <AudioButton audioBase64={typeof getField(roastData, 'audio_base64') === 'string' ? getField<string>(roastData, 'audio_base64') : undefined} label="Hear this roast" />
          </div>
        </div>}
        <div className="model-footer"><Badge color="ink">TOKEN FACTORY · GLM 5.3 FLASH</Badge><span>Friendly fire, grounded in real leaks</span></div>
      </Card>
    </div>
  </div>
}
