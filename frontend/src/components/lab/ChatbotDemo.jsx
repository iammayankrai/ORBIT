import { useEffect, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import { Bot, Send, UserRound } from 'lucide-react'
import { CHAT_START, SHOP, botReply } from '../../lib/lab.js'
import { EASE_OUT } from '../../motion/tokens.js'
import Frame, { Restart, Typing } from './Frame.jsx'

const FIRST = [{ from: 'bot', ...CHAT_START }]

// A website support assistant you can actually type to. Replies come from
// lib/lab.js (rules, not a model) and say which system they were read from.
export default function ChatbotDemo() {
  const [messages, setMessages] = useState(FIRST)
  const [typing, setTyping] = useState(false)
  const [draft, setDraft] = useState('')
  const listRef = useRef(null)
  const timer = useRef(0)

  useEffect(() => () => clearTimeout(timer.current), [])
  useEffect(() => {
    const el = listRef.current
    if (el) el.scrollTop = el.scrollHeight
  }, [messages, typing])

  function send(text) {
    const clean = text.trim()
    if (!clean || typing) return
    setDraft('')
    setMessages((m) => [...m, { from: 'user', text: clean }])
    setTyping(true)
    timer.current = setTimeout(() => {
      setMessages((m) => [...m, { from: 'bot', ...botReply(clean) }])
      setTyping(false)
    }, 700)
  }

  function restart() {
    clearTimeout(timer.current)
    setTyping(false)
    setMessages(FIRST)
  }

  const last = messages[messages.length - 1]
  const chips = !typing && last.from === 'bot' ? (last.chips ?? []) : []

  return (
    <Frame title={`${SHOP.toLowerCase().replace(' ', '')}.example — support chat`} right={<Restart onClick={restart} disabled={messages.length === 1} />}>
      <div className="flex items-center gap-3 border-b border-line px-4 py-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-full bg-accent text-white">
          <Bot size={18} aria-hidden="true" />
        </span>
        <div className="min-w-0">
          <p className="text-[14px] font-semibold text-ink">{SHOP} assistant</p>
          <p className="flex items-center gap-1.5 text-[12px] text-ink-faint">
            <span className="h-1.5 w-1.5 rounded-full bg-positive" /> Online · answers from the shop’s own content
          </p>
        </div>
      </div>

      <div ref={listRef} data-lenis-prevent className="scroll-thin flex h-[300px] flex-col gap-3 overflow-y-auto px-4 py-4" aria-live="polite">
        {messages.map((m, i) => (
          <motion.div key={i} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease: EASE_OUT }} className={`flex max-w-[86%] flex-col ${m.from === 'user' ? 'items-end self-end' : 'items-start self-start'}`}>
            <p className={`rounded-2xl px-3.5 py-2.5 text-[14px] leading-relaxed ${m.from === 'user' ? 'rounded-br-md bg-ink text-paper' : 'rounded-bl-md border border-line bg-card text-ink'}`}>{m.text}</p>
            {m.source && <p className="mt-1 font-mono text-[10.5px] uppercase tracking-wide text-ink-faint">Source · {m.source}</p>}
            {m.handoff && (
              <p className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-warning/15 px-3 py-1 text-[12px] font-medium text-ink">
                <UserRound size={13} aria-hidden="true" /> Handed to a person, with this chat attached
              </p>
            )}
          </motion.div>
        ))}
        {typing && (
          <div className="self-start rounded-2xl rounded-bl-md border border-line bg-card px-3.5 py-3">
            <Typing />
          </div>
        )}
      </div>

      <div className="border-t border-line px-4 py-3">
        <div className="flex min-h-[30px] flex-wrap gap-2">
          {chips.map((c) => (
            <button key={c} type="button" onClick={() => send(c)} className="rounded-full border border-line-strong bg-card px-3 py-1 text-[12.5px] font-medium text-ink transition-colors hover:border-accent hover:text-accent-dark">
              {c}
            </button>
          ))}
        </div>
        <form
          className="mt-2.5 flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            send(draft)
          }}
        >
          <label className="sr-only" htmlFor="lab-chat-input">
            Message the assistant
          </label>
          <input id="lab-chat-input" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={200} autoComplete="off" placeholder="Ask about an order, delivery, returns…" className="min-w-0 flex-1 rounded-full border border-line bg-card px-4 py-2 text-[14px] text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none" />
          <button type="submit" disabled={!draft.trim() || typing} aria-label="Send" className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-accent text-white transition-transform hover:scale-105 active:scale-95 disabled:opacity-40">
            <Send size={15} aria-hidden="true" />
          </button>
        </form>
      </div>
    </Frame>
  )
}
