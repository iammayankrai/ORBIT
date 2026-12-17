import { useMemo, useRef, useState } from 'react'
import { motion, useInView } from 'framer-motion'
import { Check, Loader2, Play } from 'lucide-react'
import { FLOW_NODES, LEADS, inr, runWorkflow } from '../../lib/lab.js'
import { EASE_OUT } from '../../motion/tokens.js'
import useStepper from './useStepper.js'

const delayOf = (i) => (i === 0 ? 500 : 900)
const NODE = Object.fromEntries(FLOW_NODES.map((n) => [n.id, n]))
const EDGES = FLOW_NODES.flatMap((n) => n.next.map((to) => ({ from: n.id, to })))

const curve = (a, b) => {
  const mid = (a.x + b.x) / 2
  return `M ${a.x} ${a.y} C ${mid} ${a.y}, ${mid} ${b.y}, ${b.x} ${b.y}`
}

// One run of the workflow for one lead. Keyed by lead (and run number) in
// the parent, so choosing another lead starts a fresh run.
function Run({ lead, active, onAgain }) {
  const steps = useMemo(() => runWorkflow(lead), [lead])
  const { step, running, done } = useStepper(steps.length, delayOf, active)
  const path = steps.map((s) => s.node)
  const finished = new Set(path.slice(0, step))
  const current = running ? path[step] : null

  const stateOf = (id) => (finished.has(id) ? 'done' : id === current ? 'running' : done && !path.includes(id) ? 'skipped' : 'idle')
  const edgeOn = (e) => (finished.has(e.from) && (finished.has(e.to) || current === e.to))

  return (
    <>
      <div data-lenis-prevent className="scroll-thin overflow-x-auto rounded-2xl border border-line-strong bg-paper">
        <div className="relative h-[250px] min-w-[660px]" style={{ backgroundImage: 'radial-gradient(var(--line) 1px, transparent 1px)', backgroundSize: '18px 18px' }}>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full" aria-hidden="true">
            {EDGES.map((e) => {
              const on = edgeOn(e)
              return <path key={`${e.from}-${e.to}`} d={curve(NODE[e.from], NODE[e.to])} fill="none" vectorEffect="non-scaling-stroke" strokeWidth={on ? 2.25 : 1.5} stroke={on ? 'var(--accent)' : 'var(--line-strong)'} className={on ? 'flow-edge' : ''} strokeDasharray={on ? '6 5' : undefined} style={{ transition: 'stroke 0.4s' }} />
            })}
          </svg>
          {FLOW_NODES.map((n) => {
            const s = stateOf(n.id)
            return (
              <motion.div
                key={n.id}
                animate={{ scale: s === 'running' ? 1.06 : 1, opacity: s === 'skipped' ? 0.38 : 1 }}
                transition={{ duration: 0.4, ease: EASE_OUT }}
                className={`absolute w-[112px] -translate-x-1/2 -translate-y-1/2 rounded-xl border bg-card px-2.5 py-2 shadow-card transition-colors duration-300 ${s === 'running' ? 'border-accent' : s === 'done' ? 'border-positive/60' : 'border-line-strong'}`}
                style={{ left: `${n.x}%`, top: `${n.y}%` }}
              >
                <div className="flex items-center justify-between gap-1.5">
                  <p className="truncate text-[12.5px] font-semibold text-ink">{n.label}</p>
                  {s === 'running' && <Loader2 size={13} className="shrink-0 animate-spin text-accent" aria-hidden="true" />}
                  {s === 'done' && <Check size={13} className="shrink-0 text-positive" aria-hidden="true" />}
                </div>
                <p className="truncate font-mono text-[10px] uppercase tracking-wide text-ink-faint">{n.sub}</p>
              </motion.div>
            )
          })}
        </div>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-[1fr_1.4fr]">
        <div className="rounded-2xl border border-line bg-paper p-4">
          <p className="eyebrow">Incoming lead</p>
          <p className="mt-2 text-[14.5px] font-semibold text-ink">
            {lead.name} · {lead.company}
          </p>
          <p className="mt-1 text-[13.5px] leading-relaxed text-ink-soft">“{lead.message}”</p>
          <p className="mt-2 font-mono text-[11px] uppercase tracking-wide text-ink-faint">
            {lead.employees} employees · budget {inr(lead.budget)}
          </p>
        </div>
        <div className="rounded-2xl border border-line bg-paper p-4">
          <div className="flex items-center justify-between gap-3">
            <p className="eyebrow">Run log</p>
            <button type="button" onClick={onAgain} disabled={running} className="inline-flex items-center gap-1.5 rounded-full bg-ink px-3 py-1 text-[12px] font-medium text-paper transition-opacity disabled:opacity-40">
              <Play size={11} aria-hidden="true" /> {running ? 'Running…' : 'Run again'}
            </button>
          </div>
          <ol className="mt-3 flex min-h-[132px] flex-col gap-1.5" aria-live="polite">
            {steps.slice(0, step).map((s) => (
              <motion.li key={s.node} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease: EASE_OUT }} className="grid grid-cols-[104px_1fr] gap-2 text-[13px] leading-snug">
                <span className="truncate font-mono text-[11px] uppercase tracking-wide text-accent-dark">{NODE[s.node].label}</span>
                <span className="text-ink-soft">{s.output}</span>
              </motion.li>
            ))}
          </ol>
        </div>
      </div>
    </>
  )
}

// A node-based automation: pick a lead and watch it get enriched, scored
// and routed. The three sample leads take different branches.
export default function WorkflowDemo() {
  const ref = useRef(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const [leadId, setLeadId] = useState(LEADS[0].id)
  const [run, setRun] = useState(0)
  const lead = LEADS.find((l) => l.id === leadId)

  return (
    <div ref={ref}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <span className="eyebrow mr-1">Send a lead through</span>
        {LEADS.map((l) => (
          <button
            key={l.id}
            type="button"
            aria-pressed={l.id === leadId}
            onClick={() => {
              setLeadId(l.id)
              setRun((r) => r + 1)
            }}
            className={`rounded-full border px-3.5 py-1.5 text-[13px] font-medium transition-colors ${l.id === leadId ? 'border-ink bg-ink text-paper' : 'border-line-strong bg-card text-ink-soft hover:text-ink'}`}
          >
            {l.company}
          </button>
        ))}
      </div>
      <Run key={`${leadId}-${run}`} lead={lead} active={inView} onAgain={() => setRun((r) => r + 1)} />
    </div>
  )
}
