import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowUp, CheckCircle2, Loader2, Swords, Trophy } from 'lucide-react'
import { arenaBattle, arenaVote, getArena } from '../../services/dataService.js'
import { fmtInt } from '../../lib/fmt.js'
import { Card, CardHeader, Eyebrow } from '../ui/primitives.jsx'

const MAX_LENGTH = 300
const VOTES = [
  { id: 'a', label: 'A is better' },
  { id: 'tie', label: 'Tie' },
  { id: 'both_bad', label: 'Both are bad' },
  { id: 'b', label: 'B is better' },
]
const PROVIDER = { gemini: 'Google', anthropic: 'Anthropic', openai: 'OpenAI-compatible', template: 'Built in' }
const seconds = (ms) => (ms == null ? '—' : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`)

function Setup({ status }) {
  return (
    <Card className="p-6">
      <CardHeader title="The arena needs at least two models" sub={`${status?.contestants ?? 0} available right now`} />
      <p className="mt-3 max-w-2xl text-[13px] leading-relaxed text-ink-soft">
        Two models answer each question side by side, so the server needs a second contestant. Set <code className="font-mono text-[12px]">ARENA_MODELS</code> on the backend to a comma-separated list such as{' '}
        <code className="font-mono text-[12px]">gemini:gemini-1.5-flash,anthropic:claude-opus-5-5</code>, with the matching API key for each provider (<code className="font-mono text-[12px]">GEMINI_API_KEY</code>,{' '}
        <code className="font-mono text-[12px]">ANTHROPIC_API_KEY</code>, <code className="font-mono text-[12px]">OPENAI_API_KEY</code>), and restart it. Orbit’s own template answer competes as a baseline, so one model is enough to start.
      </p>
    </Card>
  )
}

function AnswerCard({ side, answer, reveal, picked }) {
  const check = reveal?.check
  return (
    <div className={`flex min-w-0 flex-col rounded-2xl border bg-card p-5 ${picked ? 'border-accent ring-1 ring-accent' : 'border-line'}`}>
      <div className="flex items-center justify-between gap-2">
        <Eyebrow>Model {side.toUpperCase()}</Eyebrow>
        {picked && (
          <span className="inline-flex items-center gap-1 text-[11.5px] font-medium text-ink-soft">
            <CheckCircle2 size={13} className="text-accent" aria-hidden="true" /> Your pick
          </span>
        )}
      </div>
      <p className="mt-3 flex-1 text-[15.5px] leading-relaxed text-ink">{answer.text}</p>
      {reveal && (
        <div className="mt-4 border-t border-line pt-3">
          <p className="text-[14px] font-semibold text-ink">{reveal.label}</p>
          <p className="mt-0.5 text-[12px] text-ink-faint tabular">
            {PROVIDER[reveal.provider] ?? reveal.provider} · answered in {seconds(reveal.latency_ms)}
          </p>
          <p className="mt-2 flex items-start gap-1.5 text-[12px] leading-snug text-ink-soft">
            {check.grounded ? <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-positive" aria-hidden="true" /> : <AlertTriangle size={13} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />}
            <span>
              {check.checked === 0
                ? 'Quoted no numbers.'
                : check.grounded
                  ? `All ${check.checked} numbers it quoted are in the data it was given.`
                  : `Quoted ${check.unknown.length === 1 ? 'a number' : 'numbers'} not found in the data it was given: ${check.unknown.join(', ')}.`}
            </span>
          </p>
        </div>
      )}
    </div>
  )
}

function Leaderboard({ status }) {
  const rows = status.leaderboard
  return (
    <Card className="p-5">
      <CardHeader title="Leaderboard" sub={`${fmtInt(status.votes)} ${status.votes === 1 ? 'vote' : 'votes'} so far · resets when the server restarts`} right={<Trophy size={16} className="text-ink-faint" aria-hidden="true" />} />
      <div className="scroll-thin mt-4 overflow-x-auto rounded-xl border border-line">
        <table className="w-full min-w-[620px] border-collapse text-[12.5px]">
          <thead className="bg-card-alt text-ink-soft">
            <tr>
              <th className="px-3 py-2 text-left font-semibold">#</th>
              <th className="px-3 py-2 text-left font-semibold">Model</th>
              <th className="px-3 py-2 text-right font-semibold" title="Elo-style rating: every model starts at 1000 and gains or loses points with each vote.">Rating</th>
              <th className="px-3 py-2 text-right font-semibold">Battles</th>
              <th className="px-3 py-2 text-right font-semibold" title="Wins, plus half of ties, out of decided battles.">Win rate</th>
              <th className="px-3 py-2 text-right font-semibold" title="Share of its answers in which every quoted number was found in the data it was given.">Numbers grounded</th>
              <th className="px-3 py-2 text-right font-semibold">Avg time</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c, i) => (
              <tr key={c.id} className="border-t border-line">
                <td className="px-3 py-2 text-ink-faint tabular">{i + 1}</td>
                <td className="max-w-[240px] px-3 py-2">
                  <span className="block truncate font-medium text-ink" title={c.label}>{c.label}</span>
                  <span className="text-[11px] text-ink-faint">
                    {PROVIDER[c.provider] ?? c.provider}
                    {c.errors > 0 && ` · ${c.errors} failed ${c.errors === 1 ? 'call' : 'calls'}`}
                  </span>
                </td>
                <td className="px-3 py-2 text-right font-semibold text-ink tabular">{c.battles ? c.rating : '—'}</td>
                <td className="px-3 py-2 text-right text-ink tabular">{fmtInt(c.battles)}</td>
                <td className="px-3 py-2 text-right text-ink tabular">{c.win_pct == null ? '—' : `${c.win_pct.toFixed(0)}%`}</td>
                <td className="px-3 py-2 text-right text-ink tabular">{c.grounded_pct == null ? '—' : `${c.grounded_pct.toFixed(0)}%`}</td>
                <td className="px-3 py-2 text-right text-ink tabular">{seconds(c.avg_latency_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {status.votes < 20 && <p className="mt-2 text-[11.5px] text-ink-faint">With this few votes the order is mostly chance — ratings settle after a few dozen.</p>}
    </Card>
  )
}

export function ArenaTab({ source, questions }) {
  const [status, setStatus] = useState(null)
  const [statusError, setStatusError] = useState('')
  const [input, setInput] = useState('')
  const [phase, setPhase] = useState('idle') // idle | asking | voting | sending | revealed
  const [battle, setBattle] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    getArena()
      .then((s) => live && setStatus(s))
      .catch((e) => live && setStatusError(e.message))
    return () => {
      live = false
    }
  }, [])

  async function ask(question) {
    const q = question.trim()
    if (!q || phase === 'asking' || phase === 'sending') return
    setInput('')
    setError('')
    setBattle(null)
    setResult(null)
    setPhase('asking')
    try {
      setBattle(await arenaBattle({ ...source, question: q }))
      setPhase('voting')
    } catch (e) {
      setError(e.message || 'Something went wrong. Please try again.')
      setPhase('idle')
    }
  }

  async function vote(choice) {
    setError('')
    setPhase('sending')
    try {
      const r = await arenaVote(battle.battle_id, choice)
      setResult(r)
      setStatus(r)
      setPhase('revealed')
    } catch (e) {
      setError(e.message || 'Your vote could not be recorded.')
      setPhase('voting')
    }
  }

  if (statusError) return <Card className="p-10 text-center text-[14px] text-ink-soft">{statusError}</Card>
  if (!status) {
    return (
      <Card className="flex items-center justify-center gap-2 p-10 text-[14px] text-ink-soft">
        <Loader2 size={16} className="animate-spin" aria-hidden="true" /> Loading the arena…
      </Card>
    )
  }
  if (!status.enabled) return <Setup status={status} />

  const busy = phase === 'asking' || phase === 'sending'
  return (
    <div className="flex flex-col gap-5">
      <Card className="p-5 sm:p-6">
        <div className="flex items-center gap-2">
          <Swords size={17} className="text-accent" aria-hidden="true" />
          <h3 className="text-[16px] font-semibold tracking-tight text-ink">Model arena</h3>
        </div>
        <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-ink-soft">
          Ask a question. Orbit works out the numbers, then two of the {status.contestants} models explain them without knowing they’re being compared — and without you knowing which is which. Vote, and the names are revealed.
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            ask(input)
          }}
          className="relative mt-4"
        >
          <label htmlFor="arena-input" className="sr-only">
            Ask a question about your data
          </label>
          <input
            id="arena-input"
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value.slice(0, MAX_LENGTH))}
            placeholder="Ask a question about your data…"
            disabled={busy}
            className="w-full rounded-full border border-line bg-card py-3 pl-5 pr-14 text-[14.5px] text-ink placeholder:text-ink-faint focus-visible:border-accent disabled:opacity-60"
          />
          <button type="submit" disabled={busy || !input.trim()} aria-label="Start a comparison" className="absolute right-2 top-1/2 flex h-8 w-8 -translate-y-1/2 items-center justify-center rounded-full bg-ink text-paper transition-opacity disabled:opacity-30">
            <ArrowUp size={16} />
          </button>
        </form>
        <div className="mt-3 flex flex-wrap gap-2">
          {questions.map((q) => (
            <button key={q} type="button" disabled={busy} onClick={() => ask(q)} className="rounded-full border border-line bg-card px-3.5 py-1.5 text-[12.5px] text-ink-soft transition-colors hover:border-line-strong hover:text-ink disabled:opacity-50">
              {q}
            </button>
          ))}
        </div>
        {error && (
          <p className="mt-4 flex items-start gap-2 rounded-xl bg-warning/10 px-3.5 py-2.5 text-[13px] text-ink" role="alert">
            <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" /> {error}
          </p>
        )}
      </Card>

      {phase === 'asking' && (
        <Card className="flex items-center justify-center gap-2 p-10 text-[14px] text-ink-soft" role="status">
          <Loader2 size={16} className="animate-spin" aria-hidden="true" /> Two models are answering…
        </Card>
      )}

      {battle && (
        <div className="flex flex-col gap-4" aria-live="polite">
          <div>
            <p className="text-[15px] font-medium text-ink">“{battle.question}”</p>
            {battle.metrics?.length > 0 && (
              <dl className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-[12.5px]">
                <dt className="sr-only">The numbers both models were given</dt>
                {battle.metrics.map((m) => (
                  <dd key={m.label} className="text-ink-faint">
                    {m.label}: <span className="font-semibold text-ink tabular">{m.value}</span>
                  </dd>
                ))}
              </dl>
            )}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <AnswerCard side="a" answer={battle.a} reveal={result?.reveal.a} picked={result?.choice === 'a'} />
            <AnswerCard side="b" answer={battle.b} reveal={result?.reveal.b} picked={result?.choice === 'b'} />
          </div>
          {phase !== 'revealed' ? (
            <div role="group" aria-label="Which answer is better?" className="flex flex-wrap items-center justify-center gap-2">
              {VOTES.map((v) => (
                <button key={v.id} type="button" disabled={phase === 'sending'} onClick={() => vote(v.id)} className={`rounded-full border px-4 py-2 text-[13px] font-medium transition-colors disabled:opacity-50 ${v.id === 'a' || v.id === 'b' ? 'border-ink bg-ink text-paper hover:opacity-90' : 'border-line-strong bg-card text-ink hover:border-ink/40'}`}>
                  {v.label}
                </button>
              ))}
            </div>
          ) : (
            <p className="text-center text-[13px] text-ink-soft">
              {result.choice === 'tie' ? 'Recorded as a tie.' : result.choice === 'both_bad' ? 'Recorded: neither answer was good enough.' : `Vote recorded for ${result.reveal[result.choice].label}.`} Ask another question to keep going.
            </p>
          )}
        </div>
      )}

      <Leaderboard status={status} />
    </div>
  )
}
