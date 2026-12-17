import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { CheckCheck, Zap } from 'lucide-react'
import { waStep } from '../../lib/lab.js'
import { EASE_OUT } from '../../motion/tokens.js'
import { Restart, Typing } from './Frame.jsx'

const opening = () => {
  const step = waStep('start')
  return { step: 'start', chat: step.bot.map((text) => ({ from: 'biz', text })), log: step.log }
}

// A phone on the left, what the automation did on the right. Tapping a reply
// button moves through the flow in lib/lab.js.
export default function WhatsAppDemo() {
  const [state, setState] = useState(opening)
  const [typing, setTyping] = useState(false)
  const listRef = useRef(null)
  const timer = useRef(0)

  useEffect(() => () => clearTimeout(timer.current), [])
  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [state.chat, typing])

  function choose(option) {
    if (typing) return
    setState((s) => ({ ...s, chat: [...s.chat, { from: 'me', text: option.label }] }))
    setTyping(true)
    timer.current = setTimeout(() => {
      const next = waStep(option.to)
      setState((s) => ({ step: option.to, chat: [...s.chat, ...next.bot.map((text) => ({ from: 'biz', text }))], log: [...s.log, ...next.log] }))
      setTyping(false)
    }, 800)
  }

  function restart() {
    clearTimeout(timer.current)
    setTyping(false)
    setState(opening())
  }

  const options = typing ? [] : waStep(state.step).options

  return (
    <div className="grid items-start gap-5 md:grid-cols-[290px_1fr]">
      {/* The phone */}
      <div className="mx-auto w-full max-w-[290px] overflow-hidden rounded-[2rem] border-[6px] border-ink/85 bg-paper shadow-lift">
        <div className="flex items-center gap-2.5 bg-positive px-3.5 py-2.5 text-white">
          <span className="flex h-8 w-8 items-center justify-center rounded-full bg-white/20 text-[13px] font-bold">G</span>
          <div className="min-w-0">
            <p className="truncate text-[13.5px] font-semibold leading-tight">Greenleaf Clinic</p>
            <p className="text-[11px] leading-tight text-white/80">Business account</p>
          </div>
        </div>
        <div ref={listRef} data-lenis-prevent className="no-scrollbar flex h-[290px] flex-col gap-1.5 overflow-y-auto bg-card-alt px-2.5 py-3" aria-live="polite">
          {state.chat.map((m, i) => (
            <motion.p key={i} initial={{ opacity: 0, y: 8, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.3, ease: EASE_OUT }} className={`max-w-[84%] rounded-xl px-2.5 py-1.5 text-[13px] leading-snug text-ink shadow-sm ${m.from === 'me' ? 'self-end rounded-tr-sm bg-positive/25' : 'self-start rounded-tl-sm bg-card'}`}>
              {m.text}
              {m.from === 'me' && <CheckCheck size={13} className="ml-1.5 inline-block align-[-2px] text-accent" aria-label="Read" />}
            </motion.p>
          ))}
          {typing && (
            <div className="self-start rounded-xl rounded-tl-sm bg-card px-3 py-2.5 shadow-sm">
              <Typing />
            </div>
          )}
        </div>
        <div className="flex min-h-[112px] flex-col justify-end gap-1.5 border-t border-line bg-paper px-2.5 py-2.5">
          {options.map((o) => (
            <button key={o.label} type="button" onClick={() => choose(o)} className="rounded-lg border border-line bg-card px-3 py-1.5 text-center text-[13px] font-medium text-accent-dark transition-colors hover:border-accent hover:bg-accent-soft">
              {o.label}
            </button>
          ))}
        </div>
      </div>

      {/* What happened behind the scenes */}
      <div className="rounded-2xl border border-line bg-paper p-5">
        <div className="flex items-center justify-between gap-3">
          <p className="eyebrow flex items-center gap-2">
            <Zap size={13} className="text-warning" aria-hidden="true" /> What the automation did
          </p>
          <Restart onClick={restart} disabled={state.chat.length <= 2} />
        </div>
        <ol className="mt-4 flex flex-col gap-2.5">
          <AnimatePresence initial={false}>
            {state.log.map((line, i) => (
              <motion.li key={`${i}-${line}`} initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.45, ease: EASE_OUT, delay: 0.08 * Math.max(0, i - (state.log.length - 3)) }} className="flex items-start gap-3 text-[14px] leading-snug text-ink-soft">
                <span className="mt-0.5 font-mono text-[11px] tabular text-ink-faint">{String(i + 1).padStart(2, '0')}</span>
                <span>{line}</span>
              </motion.li>
            ))}
          </AnimatePresence>
        </ol>
        <p className="mt-5 border-t border-line pt-4 text-[13px] leading-relaxed text-ink-faint">Tap the reply buttons on the phone. Each tap is a message from the customer; the list above is what the workflow does in the clinic’s calendar, lab system and patient records — no staff involved until someone asks for the front desk.</p>
      </div>
    </div>
  )
}
