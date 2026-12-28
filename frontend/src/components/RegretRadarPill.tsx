import { useMemo } from 'react'
import { AlertTriangle } from 'lucide-react'
import { formatINR } from '../api/client'
import { useSession } from '../context/SessionContext'
import { matchRegretRadar } from '../utils/regretRadar'

export function RegretRadarPill({ input }: { input: string }) {
  const { regretItems } = useSession()
  const hit = useMemo(() => matchRegretRadar(input, regretItems), [input, regretItems])

  if (!hit) return null

  const { latestMatch, matchCount, totalAmount } = hit
  const snippet = latestMatch.note
    ? ` ("${latestMatch.note.length > 48 ? `${latestMatch.note.slice(0, 47)}…` : latestMatch.note}")`
    : ''

  return (
    <div className="regret-radar-pill" role="status" aria-live="polite">
      <AlertTriangle size={13} className="regret-radar-icon" />
      <span>
        <strong>Regret Radar</strong> ·{' '}
        {matchCount === 1
          ? `You regretted ${formatINR(latestMatch.amount)} on ${latestMatch.merchant} recently${snippet}`
          : `You regretted ${formatINR(totalAmount)} across ${matchCount} similar buys — latest: ${latestMatch.merchant} (${formatINR(latestMatch.amount)})${snippet}`}
      </span>
    </div>
  )
}
