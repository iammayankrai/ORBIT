import { useState } from 'react'
import { Check, Mail } from 'lucide-react'
import { FOUNDER } from '../../config/brand.js'
import { SERVICES } from '../../config/services.js'
import { briefMailto } from '../../lib/lab.js'
import Button from '../ui/Button.jsx'

const FIELD = 'w-full rounded-2xl border border-line bg-card px-4 py-2.5 text-[14.5px] text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none'

// A project brief in three taps: pick the services, say a line about the
// work, and it opens in the visitor's own email app, addressed and filled
// in. Nothing is sent or stored by this site.
export default function ContactPanel({ picked, onToggle }) {
  const [name, setName] = useState('')
  const [message, setMessage] = useState('')
  const services = SERVICES.filter((s) => picked.includes(s.id)).map((s) => s.short)

  return (
    <div className="rounded-[28px] border border-line-strong bg-paper/70 p-5 sm:p-7">
      <p className="eyebrow">1 · What do you need?</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {SERVICES.map((s) => {
          const on = picked.includes(s.id)
          return (
            <button key={s.id} type="button" aria-pressed={on} onClick={() => onToggle(s.id)} className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[13px] font-medium transition-colors duration-200 ${on ? 'border-accent bg-accent text-white' : 'border-line-strong bg-card text-ink-soft hover:border-ink/40 hover:text-ink'}`}>
              {on && <Check size={13} aria-hidden="true" />} {s.short}
            </button>
          )
        })}
      </div>

      <p className="eyebrow mt-6">2 · A line about the work</p>
      <label className="sr-only" htmlFor="brief-name">
        Your name or company
      </label>
      <input id="brief-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} autoComplete="name" placeholder="Your name or company" className={`${FIELD} mt-3`} />
      <label className="sr-only" htmlFor="brief-message">
        What would you like built?
      </label>
      <textarea id="brief-message" value={message} onChange={(e) => setMessage(e.target.value)} maxLength={1200} rows={4} data-lenis-prevent placeholder="What would you like built, and what does it need to connect to?" className={`${FIELD} mt-2.5 resize-none`} />

      <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-3">
        <Button href={briefMailto(FOUNDER.email, { name, services, message })} variant="accent">
          <Mail size={15} aria-hidden="true" /> Send the brief by email
        </Button>
        <p className="text-[12.5px] leading-snug text-ink-faint">
          Opens your email app, filled in.
          <br />
          Or write to{' '}
          <a href={`mailto:${FOUNDER.email}`} className="font-medium text-accent-dark hover:underline">
            {FOUNDER.email}
          </a>
        </p>
      </div>
    </div>
  )
}
