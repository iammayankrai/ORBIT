import { useCallback, useEffect, useRef, useState } from 'react'
import { motion, useInView } from 'framer-motion'
import { Brain, FileText, Sparkles, Wrench } from 'lucide-react'
import { AGENT_TASKS } from '../../lib/lab.js'
import { EASE_OUT } from '../../motion/tokens.js'
import Frame, { Restart, Typing } from './Frame.jsx'
import useStepper from './useStepper.js'

const KIND = {
  plan: { icon: Brain, label: 'Plan', tone: 'text-ink-faint' },
  tool: { icon: Wrench, label: 'Tool call', tone: 'text-accent-dark' },
  result: { icon: FileText, label: 'Result', tone: 'text-positive' },
  answer: { icon: Sparkles, label: 'Answer', tone: 'text-accent-dark' },
}
const PAUSE = { plan: 900, tool: 800, result: 1000, answer: 1200 }

function Trace({ task, active }) {
  const delayOf = useCallback((i) => PAUSE[task.trace[i].kind], [task])
  const { step, running, replay } = useStepper(task.trace.length, delayOf, active)
  const listRef = useRef(null)

  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [step])

  return (
    <Frame title="agent — run trace" right={<Restart onClick={replay} label="Run again" disabled={running || step === 0} />}>
      <div className="border-b border-line px-4 py-3">
        <p className="eyebrow">Task</p>
        <p className="mt-1 text-[15px] font-medium text-ink">{task.title}</p>
      </div>
      <ol ref={listRef} data-lenis-prevent className="scroll-thin flex h-[330px] flex-col gap-3 overflow-y-auto px-4 py-4" aria-live="polite">
        {task.trace.slice(0, step).map((s, i) => {
          const { icon: Icon, label, tone } = KIND[s.kind]
          const answer = s.kind === 'answer'
          return (
            <motion.li key={i} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.45, ease: EASE_OUT }} className={`grid grid-cols-[26px_1fr] gap-3 ${answer ? 'rounded-xl border border-accent/40 bg-accent-soft p-3.5' : ''}`}>
              <span className={`mt-0.5 flex h-[26px] w-[26px] items-center justify-center rounded-lg border border-line bg-card ${tone}`}>
                <Icon size={14} aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <p className={`font-mono text-[10.5px] uppercase tracking-wide ${tone}`}>{label}</p>
                <p className={`mt-0.5 break-words leading-relaxed ${s.kind === 'tool' ? 'font-mono text-[12.5px] text-ink' : answer ? 'text-[14.5px] text-ink' : 'text-[13.5px] text-ink-soft'}`}>{s.text}</p>
              </div>
            </motion.li>
          )
        })}
        {running && (
          <li className="pl-[38px]">
            <Typing />
          </li>
        )}
      </ol>
    </Frame>
  )
}

// An agent working through a task: its plan, each tool it calls, what came
// back, and the answer. The traces are recorded examples on made-up data.
export default function AgentDemo() {
  const ref = useRef(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const [taskId, setTaskId] = useState(AGENT_TASKS[0].id)
  const task = AGENT_TASKS.find((t) => t.id === taskId)

  return (
    <div ref={ref} className="grid gap-5 md:grid-cols-[1fr_1.7fr]">
      <div>
        <p className="eyebrow">Give the agent a task</p>
        <div className="mt-3 flex flex-col gap-2">
          {AGENT_TASKS.map((t) => (
            <button key={t.id} type="button" aria-pressed={t.id === taskId} onClick={() => setTaskId(t.id)} className={`rounded-xl border px-3.5 py-3 text-left text-[13.5px] leading-snug transition-colors ${t.id === taskId ? 'border-accent bg-accent-soft text-ink' : 'border-line bg-paper text-ink-soft hover:border-line-strong hover:text-ink'}`}>
              {t.title}
            </button>
          ))}
        </div>
        <p className="mt-4 text-[13px] leading-relaxed text-ink-faint">Every step is logged: what the agent planned, which tool it called and what came back. Anything that sends, pays or deletes waits for a person to approve.</p>
      </div>
      <Trace key={taskId} task={task} active={inView} />
    </div>
  )
}
