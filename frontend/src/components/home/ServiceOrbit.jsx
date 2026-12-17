import { useRef } from 'react'
import { AnimatePresence, motion, useInView } from 'framer-motion'
import { ArrowRight, Check, Play } from 'lucide-react'
import { SERVICES } from '../../config/services.js'
import { EASE_OUT, SPRING_POP } from '../../motion/tokens.js'
import Button from '../ui/Button.jsx'

// Radius of each ring, as a share of the stage's width.
const RADIUS = [27, 45]
const RINGS = [0, 1].map((ring) => SERVICES.filter((s) => s.ring === ring))

// The brand idea made useful: every service is a body on one of two orbits
// around the centre. Click one to select it. The rings turn slowly and stop
// while the pointer or keyboard focus is inside.
export function ServiceOrbit({ selected, onSelect }) {
  const ref = useRef(null)
  const visible = useInView(ref, { margin: '100px' })
  const current = SERVICES.find((s) => s.id === selected) ?? SERVICES[0]
  const Icon = current.icon

  return (
    <div ref={ref} data-off={!visible} className="svc-orbit relative mx-auto aspect-square w-full max-w-[540px]">
      <div aria-hidden="true" className="absolute inset-[18%] rounded-full blur-3xl transition-colors duration-700" style={{ background: `color-mix(in srgb, ${current.color} 22%, transparent)` }} />

      {RINGS.map((items, ring) => (
        // The rings are drawing only: the outer one would otherwise sit on top
        // of the inner ring's planets and swallow their clicks.
        <div key={ring} className="svc-ring pointer-events-none absolute rounded-full border border-line-strong/70" style={{ inset: `${50 - RADIUS[ring]}%`, '--d': ring ? '150s' : '110s', '--dir': ring ? 'reverse' : 'normal' }}>
          {items.map((s, i) => {
            const angle = (i / items.length) * Math.PI * 2 + ring * 0.5
            const on = s.id === current.id
            return (
              <div key={s.id} className="pointer-events-auto absolute -translate-x-1/2 -translate-y-1/2" style={{ left: `${50 + 50 * Math.cos(angle)}%`, top: `${50 + 50 * Math.sin(angle)}%`, zIndex: on ? 2 : 1 }}>
                <button
                  type="button"
                  aria-pressed={on}
                  aria-label={s.title}
                  onClick={() => onSelect(s.id)}
                  className={`svc-planet group relative flex h-11 w-11 items-center justify-center rounded-full border transition-[background-color,border-color,color,box-shadow,scale] duration-300 sm:h-12 sm:w-12 ${on ? 'scale-[1.18] border-transparent text-white' : 'border-line-strong bg-card text-ink-soft hover:scale-110 hover:border-ink/40 hover:text-ink'}`}
                  style={{ '--d': ring ? '150s' : '110s', '--back': ring ? 'normal' : 'reverse', ...(on ? { background: s.color, boxShadow: `0 0 0 6px color-mix(in srgb, ${s.color} 22%, transparent), 0 10px 30px -8px ${s.color}` } : null) }}
                >
                  <s.icon size={19} aria-hidden="true" />
                  <span className={`pointer-events-none absolute left-1/2 top-full mt-2 -translate-x-1/2 whitespace-nowrap rounded-full border border-line bg-card px-2.5 py-0.5 text-[11.5px] font-medium text-ink shadow-card transition-opacity duration-200 ${on ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100'}`}>{s.short}</span>
                </button>
              </div>
            )
          })}
        </div>
      ))}

      {/* The centre: whatever is selected */}
      <div className="absolute inset-[36%] flex items-center justify-center rounded-full border border-line-strong bg-card shadow-lift">
        <AnimatePresence mode="wait" initial={false}>
          <motion.span key={current.id} initial={{ scale: 0.4, opacity: 0, rotate: -30 }} animate={{ scale: 1, opacity: 1, rotate: 0 }} exit={{ scale: 0.4, opacity: 0, rotate: 30 }} transition={SPRING_POP} style={{ color: current.color }}>
            <Icon className="h-9 w-9 sm:h-12 sm:w-12" strokeWidth={1.6} aria-hidden="true" />
          </motion.span>
        </AnimatePresence>
      </div>
    </div>
  )
}

// The selected service, spelled out.
export function ServiceDetail({ service, onDemo, onBrief }) {
  const index = SERVICES.indexOf(service)
  return (
    <div className="min-h-[430px]">
      <AnimatePresence mode="wait" initial={false}>
        <motion.div key={service.id} initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -12 }} transition={{ duration: 0.4, ease: EASE_OUT }}>
          <p className="font-mono text-[12px] tabular text-ink-faint">
            <span style={{ color: service.color }}>{String(index + 1).padStart(2, '0')}</span> / {String(SERVICES.length).padStart(2, '0')}
          </p>
          <h3 className="display mt-3 text-[clamp(26px,3.2vw,40px)] leading-[1.05] text-ink text-balance">{service.title}</h3>
          <p className="mt-4 max-w-xl text-[16px] leading-relaxed text-ink-soft">{service.blurb}</p>
          <ul className="mt-6 grid gap-x-6 gap-y-2.5 sm:grid-cols-2">
            {service.points.map((p) => (
              <li key={p} className="flex items-start gap-2.5 text-[14px] leading-snug text-ink">
                <Check size={16} className="mt-0.5 shrink-0" style={{ color: service.color }} aria-hidden="true" /> {p}
              </li>
            ))}
          </ul>
          <ul className="mt-6 flex flex-wrap gap-2">
            {service.stack.map((t) => (
              <li key={t} className="rounded-full border border-line px-3 py-1 font-mono text-[11.5px] text-ink-soft">
                {t}
              </li>
            ))}
          </ul>
          <div className="mt-7 flex flex-wrap gap-3">
            {service.demo && (
              <Button onClick={() => onDemo(service)}>
                <Play size={14} aria-hidden="true" /> {service.demo === 'dashboards' ? 'Open the live dashboards' : 'Try the live demo'}
              </Button>
            )}
            <Button variant="secondary" onClick={() => onBrief(service.id)}>
              Discuss this service <ArrowRight size={15} aria-hidden="true" className="transition-transform duration-300 group-hover:translate-x-1" />
            </Button>
          </div>
        </motion.div>
      </AnimatePresence>
    </div>
  )
}
