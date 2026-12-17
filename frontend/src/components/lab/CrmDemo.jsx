import { useState } from 'react'
import { LayoutGroup, motion } from 'framer-motion'
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react'
import { DEALS, STAGES, addDeal, inr, moveDeal, pipelineStats } from '../../lib/lab.js'
import { SPRING_SOFT } from '../../motion/tokens.js'
import { Restart } from './Frame.jsx'

function Stat({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-line bg-paper px-3.5 py-3">
      <p className="font-mono text-[10.5px] uppercase tracking-wide text-ink-faint">{label}</p>
      <p className="mt-1 text-[20px] font-semibold tracking-tight text-ink tabular">{value}</p>
      <p className="text-[11.5px] text-ink-faint">{hint}</p>
    </div>
  )
}

// A working sales pipeline: drag a deal to another stage (or use its
// arrows), add a lead, and the totals and forecast follow.
export default function CrmDemo() {
  const [deals, setDeals] = useState(DEALS)
  const [over, setOver] = useState(null)
  const [name, setName] = useState('')
  const [value, setValue] = useState('')
  const stats = pipelineStats(deals)

  function add(e) {
    e.preventDefault()
    const next = addDeal(deals, name, value)
    if (next === deals) return
    setDeals(next)
    setName('')
    setValue('')
  }

  return (
    <div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Open pipeline" value={inr(stats.open)} hint={`${deals.length - stats.byStage[3].count} deals in play`} />
        <Stat label="Weighted forecast" value={inr(stats.forecast)} hint="value × chance to close" />
        <Stat label="Won" value={inr(stats.won)} hint={`${stats.byStage[3].count} deal${stats.byStage[3].count === 1 ? '' : 's'} closed`} />
        <Stat label="Won share" value={`${Math.round(stats.wonShare * 100)}%`} hint="of total value" />
      </div>

      <div data-lenis-prevent className="scroll-thin mt-4 overflow-x-auto">
        <LayoutGroup id="crm">
          <div className="grid min-w-[660px] grid-cols-4 gap-3">
            {stats.byStage.map((stage, si) => (
              <div
                key={stage.id}
                onDragOver={(e) => {
                  e.preventDefault()
                  setOver(stage.id)
                }}
                onDragLeave={() => setOver((o) => (o === stage.id ? null : o))}
                onDrop={(e) => {
                  e.preventDefault()
                  setOver(null)
                  const id = Number(e.dataTransfer.getData('text/plain'))
                  if (id) setDeals((d) => moveDeal(d, id, stage.id))
                }}
                className={`flex min-h-[250px] flex-col rounded-2xl border p-2.5 transition-colors duration-200 ${over === stage.id ? 'border-accent bg-accent-soft' : 'border-line bg-card-alt'}`}
              >
                <div className="flex items-baseline justify-between gap-2 px-1.5 pb-2.5 pt-1">
                  <p className="text-[13px] font-semibold text-ink">
                    {stage.label} <span className="ml-1 font-normal text-ink-faint tabular">{stage.count}</span>
                  </p>
                  <p className="font-mono text-[11px] text-ink-faint tabular">{inr(stage.value)}</p>
                </div>
                <div className="flex flex-1 flex-col gap-2">
                  {deals
                    .filter((d) => d.stage === stage.id)
                    .map((d) => (
                      <motion.div key={d.id} layout layoutId={`deal-${d.id}`} transition={SPRING_SOFT} draggable onDragStart={(e) => e.dataTransfer.setData('text/plain', String(d.id))} className="cursor-grab rounded-xl border border-line bg-card p-2.5 shadow-card active:cursor-grabbing">
                        <p className="truncate text-[13px] font-semibold text-ink">{d.name}</p>
                        <div className="mt-1.5 flex items-center justify-between gap-2">
                          <span className={`text-[13px] tabular ${stage.id === 'won' ? 'font-semibold text-positive' : 'text-ink-soft'}`}>{inr(d.value)}</span>
                          <span className="flex items-center gap-1">
                            <button type="button" aria-label={`Move ${d.name} back a stage`} disabled={si === 0} onClick={() => setDeals((all) => moveDeal(all, d.id, -1))} className="flex h-6 w-6 items-center justify-center rounded-md border border-line text-ink-soft transition-colors hover:border-line-strong hover:text-ink disabled:opacity-25">
                              <ChevronLeft size={13} aria-hidden="true" />
                            </button>
                            <button type="button" aria-label={`Move ${d.name} forward a stage`} disabled={si === STAGES.length - 1} onClick={() => setDeals((all) => moveDeal(all, d.id, +1))} className="flex h-6 w-6 items-center justify-center rounded-md border border-line text-ink-soft transition-colors hover:border-accent hover:text-accent-dark disabled:opacity-25">
                              <ChevronRight size={13} aria-hidden="true" />
                            </button>
                          </span>
                        </div>
                      </motion.div>
                    ))}
                </div>
              </div>
            ))}
          </div>
        </LayoutGroup>
      </div>

      <form onSubmit={add} className="mt-4 flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor="crm-name">
          Company name
        </label>
        <input id="crm-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={40} placeholder="New lead — company name" className="min-w-[180px] flex-1 rounded-full border border-line bg-paper px-4 py-2 text-[13.5px] text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none" />
        <label className="sr-only" htmlFor="crm-value">
          Deal value in rupees
        </label>
        <input id="crm-value" value={value} onChange={(e) => setValue(e.target.value.replace(/[^\d]/g, ''))} inputMode="numeric" maxLength={9} placeholder="Value ₹" className="w-[130px] rounded-full border border-line bg-paper px-4 py-2 text-[13.5px] text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none" />
        <button type="submit" disabled={!name.trim() || !Number(value)} className="inline-flex items-center gap-1.5 rounded-full bg-ink px-4 py-2 text-[13px] font-medium text-paper transition-opacity disabled:opacity-40">
          <Plus size={14} aria-hidden="true" /> Add lead
        </button>
        <Restart onClick={() => setDeals(DEALS)} label="Reset" disabled={deals === DEALS} />
      </form>
    </div>
  )
}
