import { useEffect, useRef } from 'react'
import { motion, useInView } from 'framer-motion'
import { Check, PhoneCall, PhoneOff } from 'lucide-react'
import { CALL, callState, speakMs } from '../../lib/lab.js'
import { EASE_OUT } from '../../motion/tokens.js'
import { Restart } from './Frame.jsx'
import useStepper from './useStepper.js'

// Line i appears once line i-1 has been "spoken".
const delayOf = (i) => (i === 0 ? 700 : speakMs(CALL[i - 1].text))
const BARS = Array.from({ length: 28 }, (_, i) => 0.35 + (((i * 53) % 17) / 17) * 0.65)

// A phone call played back line by line: who is speaking, the transcript,
// and - on the right - what the agent captured and did while it happened.
export default function VoiceDemo() {
  const ref = useRef(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const { step, running, done, replay } = useStepper(CALL.length, delayOf, inView)
  const { lines, captured, actions } = callState(step)
  const speaking = running && lines.length ? lines[lines.length - 1].who : null
  const listRef = useRef(null)

  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [step])

  return (
    <div ref={ref} className="grid gap-5 md:grid-cols-[1.25fr_1fr]">
      <div className="overflow-hidden rounded-2xl border border-line-strong bg-paper">
        <div className="flex items-center gap-3 border-b border-line px-4 py-3">
          <span className={`relative flex h-10 w-10 items-center justify-center rounded-full text-white ${done ? 'bg-ink-faint' : 'bg-positive'}`}>
            {!done && <span className="absolute inset-0 animate-ping rounded-full bg-positive/40" aria-hidden="true" />}
            {done ? <PhoneOff size={17} aria-hidden="true" /> : <PhoneCall size={17} className="relative" aria-hidden="true" />}
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[14px] font-semibold text-ink">Northgate Dental — AI receptionist</p>
            <p className="text-[12px] text-ink-faint">{done ? 'Call ended' : speaking === 'agent' ? 'Agent speaking…' : speaking === 'caller' ? 'Listening to the caller…' : 'Connecting…'}</p>
          </div>
          <Restart onClick={replay} label="Replay" disabled={step === 0} />
        </div>

        {/* Waveform: accent while the agent speaks, orange for the caller */}
        <div className="wave flex h-16 items-center justify-center gap-[3px] border-b border-line bg-card-alt px-4" data-on={Boolean(speaking)} aria-hidden="true">
          {BARS.map((h, i) => (
            <span key={i} className="wave-bar w-[4px] rounded-full transition-colors duration-300" style={{ height: `${h * 100}%`, '--i': i, background: speaking === 'caller' ? 'var(--s2)' : speaking === 'agent' ? 'var(--accent)' : 'var(--line-strong)' }} />
          ))}
        </div>

        <div ref={listRef} data-lenis-prevent className="scroll-thin flex h-[236px] flex-col gap-2.5 overflow-y-auto px-4 py-4" aria-live="polite">
          {lines.map((l, i) => (
            <motion.div key={i} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease: EASE_OUT }} className="grid grid-cols-[52px_1fr] gap-2 text-[13.5px] leading-relaxed">
              <span className={`pt-0.5 font-mono text-[10.5px] uppercase tracking-wide ${l.who === 'agent' ? 'text-accent-dark' : 'text-ink-faint'}`}>{l.who}</span>
              <span className={l.who === 'agent' ? 'text-ink' : 'text-ink-soft'}>{l.text}</span>
            </motion.div>
          ))}
        </div>
        <div className="h-1 bg-line">
          <div className="h-full bg-accent transition-[width] duration-500 ease-[var(--ease-out)]" style={{ width: `${(step / CALL.length) * 100}%` }} />
        </div>
      </div>

      <div className="flex flex-col gap-4">
        <div className="rounded-2xl border border-line bg-paper p-5">
          <p className="eyebrow">Captured from the call</p>
          <dl className="mt-3 flex min-h-[124px] flex-col gap-2">
            {captured.map(([k, v]) => (
              <motion.div key={k} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.45, ease: EASE_OUT }} className="flex items-baseline justify-between gap-3 border-b border-line pb-2 text-[13.5px]">
                <dt className="text-ink-faint">{k}</dt>
                <dd className="text-right font-medium text-ink">{v}</dd>
              </motion.div>
            ))}
            {!captured.length && <p className="text-[13px] text-ink-faint">Details appear here as the caller says them.</p>}
          </dl>
        </div>
        <div className="flex-1 rounded-2xl border border-line bg-paper p-5">
          <p className="eyebrow">Done during the call</p>
          <ul className="mt-3 flex flex-col gap-2">
            {actions.map((a) => (
              <motion.li key={a} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.45, ease: EASE_OUT }} className="flex items-start gap-2.5 text-[13.5px] leading-snug text-ink-soft">
                <Check size={15} className="mt-0.5 shrink-0 text-positive" aria-hidden="true" /> {a}
              </motion.li>
            ))}
            {!actions.length && <li className="text-[13px] text-ink-faint">Calendar and record updates appear here.</li>}
          </ul>
        </div>
      </div>
    </div>
  )
}
