import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { AnimatePresence, motion, useInView, useScroll, useTransform } from 'framer-motion'
import { ArrowRight, ArrowUpRight, Filter, GitCompare, Grid3x3, Plus, ShieldCheck, Sparkles, Table2 } from 'lucide-react'
import { DemoArt } from '../components/home/art.jsx'
import ContactPanel from '../components/home/ContactPanel.jsx'
import HeroStage from '../components/home/HeroStage.jsx'
import { ServiceDetail, ServiceOrbit } from '../components/home/ServiceOrbit.jsx'
import UploadPanel from '../components/home/UploadPanel.jsx'
import Lab from '../components/lab/Lab.jsx'
import { LinkedinIcon } from '../components/layout/BrandIcons.jsx'
import Button from '../components/ui/Button.jsx'
import { FOUNDER } from '../config/brand.js'
import { DEMOS, FAQS, STORIES } from '../config/demos.js'
import { ENGAGEMENT, LAB, SERVICES, STACK } from '../config/services.js'
import founderPhoto from '../assets/mayank-rai.jpg'
import { usePrefersReducedMotion } from '../motion/hooks.js'
import Magnetic from '../motion/Magnetic.jsx'
import Marquee from '../motion/Marquee.jsx'
import { useMotionPhase } from '../motion/MotionProvider.jsx'
import OrbitRings from '../motion/OrbitRings.jsx'
import Parallax from '../motion/Parallax.jsx'
import { Reveal, RevealGroup, RevealItem } from '../motion/Reveal.jsx'
import { scrollToTarget } from '../motion/scroll.js'
import Spotlight from '../motion/Spotlight.jsx'
import SplitReveal from '../motion/SplitReveal.jsx'
import usePointerDepth from '../motion/usePointerDepth.js'
import { EASE_OUT, SPRING_SOFT } from '../motion/tokens.js'
import { wakeBackend } from '../services/dataService.js'

const Section = ({ id, className = '', children }) => (
  <section id={id} className={`scroll-mt-20 ${className}`}>
    <div className="mx-auto max-w-7xl px-5 sm:px-8">{children}</div>
  </section>
)

// -------------------------------------------------------------------------
// Hero
// -------------------------------------------------------------------------

// One piece of hero copy: rises and fades once the opening sequence releases.
function HeroItem({ ready, delay = 0, className = '', children }) {
  const reduced = usePrefersReducedMotion()
  if (reduced) return <div className={className}>{children}</div>
  return (
    <motion.div className={className} initial={{ opacity: 0, y: 20 }} animate={ready ? { opacity: 1, y: 0 } : { opacity: 0, y: 20 }} transition={{ duration: 0.9, ease: EASE_OUT, delay }}>
      {children}
    </motion.div>
  )
}

// The second line of the headline: what Orbit builds, one thing at a time.
const BUILDS = ['AI agents.', 'chatbots.', 'voice agents.', 'WhatsApp bots.', 'n8n workflows.', 'websites.', 'SaaS products.', 'CRM tools.', 'dashboards.']
const HEADLINE = 'Orbit builds AI agents, chatbots, voice agents, WhatsApp automation, n8n workflows, websites, SaaS products, CRM tools and dashboards.'

function Rotator({ play }) {
  const reduced = usePrefersReducedMotion()
  const [i, setI] = useState(0)
  useEffect(() => {
    if (!play || reduced) return undefined
    const timer = setInterval(() => setI((n) => (n + 1) % BUILDS.length), 2300)
    return () => clearInterval(timer)
  }, [play, reduced])
  return (
    <span className="relative block h-[1.16em] overflow-hidden text-accent" aria-hidden="true">
      <AnimatePresence initial={false}>
        <motion.span key={i} className="absolute inset-x-0 top-0 whitespace-nowrap leading-[1.12]" initial={{ y: '100%', opacity: 0 }} animate={{ y: 0, opacity: 1 }} exit={{ y: '-100%', opacity: 0 }} transition={{ duration: 0.75, ease: EASE_OUT }}>
          {BUILDS[i]}
        </motion.span>
      </AnimatePresence>
    </span>
  )
}

function Hero() {
  const { heroReady } = useMotionPhase()
  const reduced = usePrefersReducedMotion()
  const ref = useRef(null)
  const pointer = usePointerDepth(ref)

  // As the hero scrolls away the copy lifts and fades while the windows
  // trail behind it - the first "section transition" of the page.
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end start'] })
  const copyY = useTransform(scrollYProgress, [0, 1], [0, reduced ? 0 : -80])
  const copyOpacity = useTransform(scrollYProgress, [0, 0.75], [1, reduced ? 1 : 0.1])
  const stageY = useTransform(scrollYProgress, [0, 1], [0, reduced ? 0 : 100])

  return (
    <section ref={ref} className="relative overflow-hidden pb-10 pt-28 sm:pt-36">
      <div aria-hidden="true" className="pointer-events-none absolute inset-x-0 top-0 h-[620px]">
        <div className="glow-drift h-full w-full" style={{ background: 'radial-gradient(60% 55% at 50% 0%, color-mix(in srgb, var(--accent) 18%, transparent), transparent 70%)' }} />
      </div>
      <OrbitRings />
      <div className="relative mx-auto max-w-7xl px-5 text-center sm:px-8">
        <motion.div style={{ y: copyY, opacity: copyOpacity }}>
          <HeroItem ready={heroReady} delay={0.05}>
            <p className="mx-auto inline-flex items-center gap-2 rounded-full border border-line bg-card px-4 py-1.5 text-[12.5px] font-medium text-ink-soft">
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-positive" /> AI · automation · web · data — live demos below
            </p>
          </HeroItem>
          <h1 aria-label={HEADLINE} className="display mx-auto mt-7 max-w-4xl text-[clamp(38px,8vw,104px)] text-ink">
            <SplitReveal as="span" text="Orbit builds" play={heroReady} delay={0.15} blur={9} duration={1.05} stagger={0.075} className="block" />
            <HeroItem ready={heroReady} delay={0.45}>
              <Rotator play={heroReady} />
            </HeroItem>
          </h1>
          <HeroItem ready={heroReady} delay={0.85}>
            <p className="mx-auto mt-5 max-w-2xl text-[17px] leading-relaxed text-ink-soft sm:text-[18px]">One studio for the whole job: AI agents and chatbots, voice and WhatsApp automation, websites and SaaS products, CRM tools, data engineering and Power BI — designed, built and supported end to end.</p>
          </HeroItem>
          <HeroItem ready={heroReady} delay={0.97} className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Magnetic>
              <Button to="/#contact" size="lg">
                Start a project <ArrowRight size={16} aria-hidden="true" className="transition-transform duration-300 group-hover:translate-x-1" />
              </Button>
            </Magnetic>
            <Magnetic>
              <Button to="/#lab" size="lg" variant="secondary">
                Try the live demos
              </Button>
            </Magnetic>
          </HeroItem>
        </motion.div>
        <motion.div style={{ y: stageY }}>
          <HeroStage ready={heroReady} pointer={pointer} />
        </motion.div>
      </div>
    </section>
  )
}

// -------------------------------------------------------------------------
// Services: the orbit selector
// -------------------------------------------------------------------------

function Services({ onDemo, onBrief }) {
  const reduced = usePrefersReducedMotion()
  const ref = useRef(null)
  const inView = useInView(ref, { amount: 0.3 })
  const [selected, setSelected] = useState(SERVICES[0].id)
  // The selection walks through the services by itself until the visitor
  // picks one; it waits while the pointer is over the section.
  const [auto, setAuto] = useState(true)
  const [hover, setHover] = useState(false)
  const service = SERVICES.find((s) => s.id === selected)

  useEffect(() => {
    if (!auto || hover || !inView || reduced) return undefined
    const timer = setInterval(() => setSelected((id) => SERVICES[(SERVICES.findIndex((s) => s.id === id) + 1) % SERVICES.length].id), 4200)
    return () => clearInterval(timer)
  }, [auto, hover, inView, reduced])

  const pick = (id) => {
    setAuto(false)
    setSelected(id)
  }

  return (
    <Section id="services" className="overflow-x-clip py-20 sm:py-28">
      <div className="flex flex-col justify-between gap-8 lg:flex-row lg:items-end">
        <div>
          <Reveal>
            <p className="eyebrow">Services</p>
          </Reveal>
          <SplitReveal text="Everything a business needs built, in one orbit." className="display mt-4 max-w-3xl text-[clamp(36px,5.4vw,68px)] text-ink text-balance" />
        </div>
        <Reveal delay={0.15} className="max-w-sm">
          <p className="text-[15.5px] leading-relaxed text-ink-soft">Eleven services that fit together — the agent that answers, the workflow behind it, the app your team uses and the numbers that show it working. Pick one to see what it covers.</p>
        </Reveal>
      </div>

      <div ref={ref} onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)} className="mt-14 grid items-center gap-12 lg:grid-cols-[1fr_1.05fr] lg:gap-16">
        <Reveal y={40}>
          <ServiceOrbit selected={selected} onSelect={pick} />
        </Reveal>
        <Reveal delay={0.1}>
          <ServiceDetail service={service} onDemo={onDemo} onBrief={onBrief} />
        </Reveal>
      </div>

      <RevealGroup className="mt-12 flex flex-wrap gap-2 border-t border-line pt-8" stagger={0.03}>
        {SERVICES.map((s) => {
          const on = s.id === selected
          return (
            <RevealItem key={s.id} y={14} scale={1} duration={0.6}>
              <button type="button" aria-pressed={on} onClick={() => pick(s.id)} className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-2 text-[13.5px] font-medium transition-colors duration-300 ${on ? 'border-ink bg-ink text-paper' : 'border-line-strong bg-card text-ink-soft hover:border-ink/40 hover:text-ink'}`}>
                <s.icon size={15} aria-hidden="true" style={on ? undefined : { color: s.color }} /> {s.short}
              </button>
            </RevealItem>
          )
        })}
      </RevealGroup>
    </Section>
  )
}

// -------------------------------------------------------------------------
// The demo lab
// -------------------------------------------------------------------------

function LabSection({ tab, onTab, onBrief }) {
  return (
    <Section id="lab" className="py-20 sm:py-24">
      <div className="flex flex-col justify-between gap-8 lg:flex-row lg:items-end">
        <div>
          <Reveal>
            <p className="eyebrow">Live demos</p>
          </Reveal>
          <SplitReveal text="Don’t read about it. Try it." className="display mt-4 max-w-2xl text-[clamp(36px,5.4vw,68px)] text-ink text-balance" />
        </div>
        <Reveal delay={0.15} className="max-w-sm">
          <p className="text-[15.5px] leading-relaxed text-ink-soft">Six small working versions of what gets built — chat to the bot, tap through the WhatsApp flow, listen in on a call, run a workflow, watch an agent think, move deals around a pipeline.</p>
        </Reveal>
      </div>
      <Reveal y={40} className="mt-12">
        <Lab tab={tab} onTab={onTab} onBrief={onBrief} />
      </Reveal>
    </Section>
  )
}

// -------------------------------------------------------------------------
// Demos
// -------------------------------------------------------------------------

function DemoCard({ demo, index }) {
  return (
    <RevealItem rotate={index % 2 ? 2.5 : -2.5} y={70} className="h-full">
      <Spotlight
        as={Link}
        to={`/dashboard?demo=${demo.id}`}
        className="group flex h-full flex-col overflow-hidden rounded-3xl border border-line bg-card transition-[transform,border-color,box-shadow] duration-500 ease-[var(--ease-out)] hover:-translate-y-1.5 hover:border-line-strong hover:shadow-lift"
      >
        <div className="aspect-[16/10] overflow-hidden border-b border-line">
          <div className="h-full w-full transition-transform duration-700 ease-[var(--ease-out)] group-hover:scale-[1.06]">
            <DemoArt kind={demo.kind} color={demo.color} />
          </div>
        </div>
        <div className="flex flex-1 flex-col p-6">
          <div className="flex items-center justify-between gap-3">
            <span className="eyebrow">{demo.domain}</span>
            <span className="inline-flex items-center gap-1 text-[12.5px] font-medium text-accent-dark">
              Live Demo <ArrowUpRight size={14} className="transition-transform duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
            </span>
          </div>
          <h3 className="mt-3 text-[22px] font-semibold tracking-tight text-ink">{demo.title}</h3>
          <p className="mt-2 flex-1 text-[14.5px] leading-relaxed text-ink-soft">{demo.blurb}</p>
          <ul className="mt-5 flex flex-wrap gap-x-4 gap-y-1 border-t border-line pt-4 font-mono text-[11.5px] uppercase tracking-wide text-ink-faint">
            {demo.stats.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      </Spotlight>
    </RevealItem>
  )
}

function Demos() {
  return (
    <Section id="demos" className="py-20 sm:py-28">
      <div className="flex flex-col justify-between gap-8 lg:flex-row lg:items-end">
        <div>
          <Reveal>
            <p className="eyebrow">Data, Power BI & SaaS — fully working</p>
          </Reveal>
          <SplitReveal text="Six live dashboards. Or bring your own data." className="display mt-4 max-w-2xl text-[clamp(36px,5.4vw,68px)] text-ink text-balance" />
        </div>
        <Reveal delay={0.15} className="max-w-sm">
          <p className="text-[15.5px] leading-relaxed text-ink-soft">This part is not a simulation. Each card opens a complete analytics workspace on synthetic data — filter it, compare periods, check data quality and ask it questions in plain English.</p>
          <div className="mt-5 flex flex-wrap gap-3">
            <Button to="/#upload" size="sm">
              Upload your data
            </Button>
            <Button to="/#capabilities" size="sm" variant="secondary">
              What it can do
            </Button>
          </div>
        </Reveal>
      </div>
      <RevealGroup className="mt-14 grid gap-5 sm:grid-cols-2 lg:grid-cols-3" stagger={0.09}>
        {DEMOS.map((d, i) => (
          <DemoCard key={d.id} demo={d} index={i} />
        ))}
      </RevealGroup>

      <Reveal y={36} className="mt-8">
        <div className="grid items-center gap-8 rounded-3xl border border-line bg-card p-6 sm:p-8 lg:grid-cols-[1fr_1.1fr]">
          <div>
            <p className="eyebrow">Bring your own</p>
            <h3 className="display mt-3 text-[clamp(26px,3.2vw,40px)] leading-[1.05] text-ink text-balance">Drop in an Excel or CSV and get the same workspace on your numbers.</h3>
            <p className="mt-3 max-w-md text-[14.5px] leading-relaxed text-ink-soft">No account. The file is cleaned, profiled and charted in seconds — and you can delete it from the server whenever you like.</p>
          </div>
          <UploadPanel id="upload" />
        </div>
      </Reveal>
    </Section>
  )
}

// -------------------------------------------------------------------------
// Statement: the words light up one by one as you scroll through the section
// -------------------------------------------------------------------------

const STATEMENT = 'Most businesses do not need another tool. They need the work done — the call answered, the lead routed, the report sent. Orbit builds the agents, automations and software that do it.'

function StatementWord({ word, progress, range }) {
  const opacity = useTransform(progress, range, [0.14, 1])
  return (
    <>
      <motion.span style={{ opacity }}>{word}</motion.span>{' '}
    </>
  )
}

function Statement() {
  const ref = useRef(null)
  const reduced = usePrefersReducedMotion()
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start start', 'end end'] })
  const words = STATEMENT.split(' ')

  if (reduced) {
    return (
      <Section className="py-24">
        <p className="display mx-auto max-w-5xl text-center text-[clamp(30px,4.6vw,60px)] text-ink text-balance">{STATEMENT}</p>
      </Section>
    )
  }
  return (
    <section ref={ref} className="relative h-[190svh] sm:h-[230svh]" aria-label="Orbit in one sentence">
      <div className="sticky top-0 flex h-svh items-center">
        <div className="mx-auto max-w-7xl px-5 sm:px-8">
          <p className="eyebrow text-center">Why Orbit</p>
          <p className="display mx-auto mt-6 max-w-5xl text-center text-[clamp(30px,4.8vw,64px)] text-ink text-balance">
            {words.map((w, i) => {
              const start = (i / words.length) * 0.82 + 0.04
              return <StatementWord key={i} word={w} progress={scrollYProgress} range={[start, start + 0.1]} />
            })}
          </p>
        </div>
      </div>
    </section>
  )
}

// -------------------------------------------------------------------------
// Process
// -------------------------------------------------------------------------

const TERMINAL = [
  ['$', 'orbit ship lead-desk', 'cmd'],
  ['✓', 'connected: web form · CRM · WhatsApp · calendar', 'ok'],
  ['✓', 'agent tools registered · guardrails on', 'ok'],
  ['✓', 'test conversations passed', 'ok'],
  ['→', 'deploying workflow and dashboard…', 'run'],
  ['✓', 'live — monitoring and alerts on', 'ok'],
]

function Terminal() {
  return (
    <div className="overflow-hidden rounded-2xl border border-line-strong bg-[#0b0a09] shadow-lift" aria-hidden="true">
      <div className="flex items-center gap-1.5 border-b border-white/10 px-4 py-2.5">
        <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" />
        <span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" />
        <span className="ml-3 font-mono text-[11.5px] text-white/40">orbit — delivery</span>
      </div>
      <RevealGroup className="flex flex-col gap-2.5 p-5 font-mono text-[13px] leading-relaxed" stagger={0.42} delay={0.35}>
        {TERMINAL.map(([sym, text, kind], i) => (
          <RevealItem key={i} as="p" y={0} scale={1} duration={0.45} className="flex gap-3 text-[#f5f2eb]">
            <span className={kind === 'ok' ? 'text-[#43c28d]' : kind === 'run' ? 'text-[#f2b632]' : 'text-white/40'}>{sym}</span>
            <span className={kind === 'cmd' ? 'text-[#f5f2eb]' : 'text-white/75'}>{text}</span>
          </RevealItem>
        ))}
        <RevealItem as="p" y={0} scale={1} className="flex gap-3 text-white/40">
          <span>$</span>
          <span className="inline-block h-4 w-2 animate-pulse bg-white/60" />
        </RevealItem>
      </RevealGroup>
    </div>
  )
}

function StepRow({ step, index, progress, total }) {
  const at = (index + 0.4) / total
  const opacity = useTransform(progress, [at - 0.14, at], [0.38, 1])
  const dot = useTransform(progress, [at - 0.06, at], [0, 1])
  return (
    <li className="relative grid grid-cols-[48px_1fr] gap-4 border-t border-line py-5 pl-6">
      <motion.span style={{ scale: dot, opacity: dot }} className="absolute -left-[5px] top-[30px] h-[9px] w-[9px] rounded-full bg-accent shadow-[0_0_0_4px_color-mix(in_srgb,var(--accent)_25%,transparent)]" />
      <motion.span style={{ opacity }} className="font-mono text-[13px] text-accent-dark">
        {step.n}
      </motion.span>
      <motion.div style={{ opacity }}>
        <h3 className="text-[18px] font-semibold tracking-tight text-ink">{step.t}</h3>
        <p className="mt-1 text-[14.5px] leading-relaxed text-ink-soft">{step.d}</p>
      </motion.div>
    </li>
  )
}

function Process() {
  const listRef = useRef(null)
  const { scrollYProgress } = useScroll({ target: listRef, offset: ['start 0.75', 'end 0.55'] })
  return (
    <Section id="process" className="py-20 sm:py-24">
      <div className="grid items-center gap-14 lg:grid-cols-[1fr_1.05fr]">
        <div>
          <Reveal>
            <p className="eyebrow">How a project runs</p>
          </Reveal>
          <SplitReveal text="From first call to something running — and looked after." className="display mt-4 text-[clamp(36px,5vw,62px)] text-ink text-balance" />
          <ol ref={listRef} className="relative mt-10 flex flex-col">
            <span aria-hidden="true" className="absolute bottom-0 left-0 top-0 w-px bg-line" />
            <motion.span aria-hidden="true" style={{ scaleY: scrollYProgress }} className="absolute bottom-0 left-0 top-0 w-px origin-top bg-accent" />
            {ENGAGEMENT.map((s, i) => (
              <StepRow key={s.n} step={s} index={i} total={ENGAGEMENT.length} progress={scrollYProgress} />
            ))}
          </ol>
        </div>
        <Parallax distance={28} scaleFrom={0.9}>
          <Terminal />
          <RevealGroup className="mt-4 grid grid-cols-3 gap-3 text-center" delay={0.5}>
            {[['Scoped', 'in writing'], ['Demoed', 'every iteration'], ['Supported', 'after launch']].map(([a, b]) => (
              <RevealItem key={a} y={20} className="rounded-xl border border-line bg-card px-3 py-3">
                <p className="text-[14px] font-semibold text-ink">{a}</p>
                <p className="mt-0.5 font-mono text-[10.5px] uppercase tracking-wide text-ink-faint">{b}</p>
              </RevealItem>
            ))}
          </RevealGroup>
        </Parallax>
      </div>
    </Section>
  )
}

// -------------------------------------------------------------------------
// Capabilities
// -------------------------------------------------------------------------

const CAPS = [
  { icon: Filter, t: 'Cross-filter everything', d: 'Click a bar, a slice or a legend entry and every chart, KPI and insight re-computes — no reload.' },
  { icon: GitCompare, t: 'Period-over-period', d: 'Every KPI is compared with the equally long period before it, with the dashed trend overlay to match.' },
  { icon: Grid3x3, t: 'Heatmaps & movers', d: 'See which region, product or manager is gaining or losing — by month, against the last period.' },
  { icon: ShieldCheck, t: 'Data health score', d: 'Completeness, duplicates and anomalies scored for the whole file, with a profile of every column.' },
  { icon: Sparkles, t: 'Ask in plain English', d: 'Questions are answered from the data first; AI is only used to phrase the explanation.' },
  { icon: Table2, t: 'Explore & export rows', d: 'Search, sort and page through the underlying rows, then export exactly what the filters show.' },
]

function Capabilities() {
  return (
    <Section id="capabilities" className="py-20 sm:py-24">
      <Reveal>
        <p className="eyebrow">Inside the analytics workspace</p>
      </Reveal>
      <SplitReveal text="A real workspace, not a screenshot of one." className="display mt-4 max-w-3xl text-[clamp(36px,5vw,62px)] text-ink text-balance" />
      <RevealGroup className="mt-12 grid gap-px overflow-hidden rounded-3xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-3" stagger={0.07}>
        {CAPS.map((c) => (
          <RevealItem key={c.t} y={32} scale={1} className="bg-card">
            <Spotlight className="group h-full p-7">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent-soft text-accent-dark transition-transform duration-500 ease-[var(--ease-out)] group-hover:-translate-y-1 group-hover:rotate-[-6deg] group-hover:scale-110">
                <c.icon size={19} aria-hidden="true" />
              </span>
              <h3 className="mt-5 text-[18px] font-semibold tracking-tight text-ink">{c.t}</h3>
              <p className="mt-2 text-[14.5px] leading-relaxed text-ink-soft">{c.d}</p>
            </Spotlight>
          </RevealItem>
        ))}
      </RevealGroup>
    </Section>
  )
}

// -------------------------------------------------------------------------
// Stories (work behind Orbit)
// -------------------------------------------------------------------------

function Stories() {
  return (
    <Section id="work" className="py-20 sm:py-24">
      <Reveal>
        <p className="eyebrow">Work</p>
      </Reveal>
      <SplitReveal text="Real projects behind the demos." className="display mt-4 max-w-3xl text-[clamp(36px,5vw,62px)] text-ink text-balance" />
      <Reveal delay={0.1}>
        <p className="mt-5 max-w-xl text-[15.5px] leading-relaxed text-ink-soft">Orbit grew out of years of building enterprise dashboards, data pipelines, reporting applications and AI assistants. Each project below links to the demo that shows the idea in action.</p>
      </Reveal>
      <div className="mt-12 border-b border-line">
        {STORIES.map((s) => (
          <Reveal key={s.id} y={36}>
            <Spotlight
              as={Link}
              to={`/dashboard?demo=${s.demo}`}
              className="group relative grid gap-5 py-8 transition-[padding,background-color] duration-500 ease-[var(--ease-out)] hover:bg-card/60 md:grid-cols-[70px_1.1fr_1.4fr_210px] md:items-start md:gap-8 md:px-4 md:hover:pl-7"
            >
              <motion.span aria-hidden="true" className="absolute left-0 right-0 top-0 h-px origin-left bg-line-strong" initial={{ scaleX: 0 }} whileInView={{ scaleX: 1 }} viewport={{ once: true }} transition={{ duration: 1.2, ease: EASE_OUT }} />
              <span className="font-mono text-[13px] text-ink-faint transition-colors duration-300 group-hover:text-accent-dark">{s.index}</span>
              <div>
                <h3 className="text-[24px] font-semibold tracking-tight text-ink">{s.title}</h3>
                <p className="mt-1.5 font-mono text-[11.5px] uppercase tracking-wide text-ink-faint">{s.tag}</p>
              </div>
              <div>
                <p className="text-[15px] leading-relaxed text-ink-soft">{s.text}</p>
                <ul className="mt-4 flex flex-wrap gap-2">
                  {s.stack.map((t) => (
                    <li key={t} className="rounded-full border border-line px-3 py-1 text-[12px] text-ink-soft transition-colors duration-300 group-hover:border-line-strong">
                      {t}
                    </li>
                  ))}
                </ul>
              </div>
              <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-[13.5px] font-medium text-accent-dark">
                {s.cta} <ArrowUpRight size={15} className="transition-transform duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
              </span>
            </Spotlight>
          </Reveal>
        ))}
      </div>
    </Section>
  )
}

// -------------------------------------------------------------------------
// FAQ + closing
// -------------------------------------------------------------------------

function FaqItem({ item, open, onToggle, id }) {
  return (
    <RevealItem y={24} scale={1} duration={0.8} className="py-5">
      <h3>
        <button type="button" aria-expanded={open} aria-controls={`${id}-panel`} id={`${id}-btn`} onClick={onToggle} className="group flex w-full items-center justify-between gap-6 text-left text-[17px] font-medium text-ink">
          <span className="transition-colors duration-300 group-hover:text-accent-dark">{item.q}</span>
          <motion.span animate={{ rotate: open ? 45 : 0 }} transition={SPRING_SOFT} className="shrink-0 text-ink-faint">
            <Plus size={20} aria-hidden="true" />
          </motion.span>
        </button>
      </h3>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div id={`${id}-panel`} role="region" aria-labelledby={`${id}-btn`} initial={{ height: 0, opacity: 0 }} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.5, ease: EASE_OUT }} className="overflow-hidden">
            <p className="max-w-2xl pt-3 text-[15px] leading-relaxed text-ink-soft">{item.a}</p>
          </motion.div>
        )}
      </AnimatePresence>
    </RevealItem>
  )
}

function Faq() {
  const [open, setOpen] = useState(null)
  return (
    <Section id="faq" className="py-20 sm:py-24">
      <div className="grid gap-12 lg:grid-cols-[1fr_1.6fr]">
        <div>
          <Reveal>
            <p className="eyebrow">Frequently asked</p>
          </Reveal>
          <SplitReveal text="Common questions." className="display mt-4 text-[clamp(36px,5vw,58px)] text-ink" />
        </div>
        <RevealGroup className="divide-y divide-line border-y border-line" stagger={0.06}>
          {FAQS.map((f, i) => (
            <FaqItem key={f.q} id={`faq-${i}`} item={f} open={open === i} onToggle={() => setOpen(open === i ? null : i)} />
          ))}
        </RevealGroup>
      </div>
    </Section>
  )
}

// -------------------------------------------------------------------------
// Stack
// -------------------------------------------------------------------------

function Stack() {
  return (
    <Section id="stack" className="py-20 sm:py-24">
      <Reveal>
        <p className="eyebrow">Stack</p>
      </Reveal>
      <SplitReveal text="The tools behind the work." className="display mt-4 max-w-3xl text-[clamp(36px,5vw,62px)] text-ink text-balance" />
      <RevealGroup className="mt-12 grid gap-px overflow-hidden rounded-3xl border border-line bg-line sm:grid-cols-2 lg:grid-cols-4" stagger={0.07}>
        {STACK.map((g, gi) => (
          <RevealItem key={g.group} y={32} scale={1} className="bg-card">
            <Spotlight className="h-full p-7">
              <p className="font-mono text-[12px] text-ink-faint tabular">0{gi + 1}</p>
              <h3 className="mt-2 text-[19px] font-semibold tracking-tight text-ink">{g.group}</h3>
              <ul className="mt-5 flex flex-col">
                {g.items.map((t) => (
                  <li key={t} className="border-t border-line py-2.5 text-[14.5px] text-ink-soft">
                    {t}
                  </li>
                ))}
              </ul>
            </Spotlight>
          </RevealItem>
        ))}
      </RevealGroup>
    </Section>
  )
}

// -------------------------------------------------------------------------
// Contact
// -------------------------------------------------------------------------

function Contact({ picked, onToggle }) {
  return (
    <Section id="contact" className="py-20 sm:py-24">
      <Parallax distance={0} scaleFrom={0.93}>
        <div className="relative overflow-hidden rounded-[2rem] border border-line bg-card px-6 py-14 sm:px-12 sm:py-16">
          <div aria-hidden="true" className="glow-drift pointer-events-none absolute -right-24 -top-24 h-72 w-72 rounded-full opacity-60 blur-3xl" style={{ background: 'color-mix(in srgb, var(--accent) 30%, transparent)' }} />
          <div className="relative grid items-start gap-12 lg:grid-cols-[1fr_1.1fr]">
            <div>
              <Reveal>
                <p className="eyebrow">Start a project</p>
              </Reveal>
              <SplitReveal text="Tell Orbit what you want built." className="display mt-4 text-[clamp(38px,5.6vw,72px)] text-ink text-balance" />
              <Reveal delay={0.1}>
                <p className="mt-5 max-w-md text-[16px] leading-relaxed text-ink-soft">Pick the services, add a line about the work and send it. You get a reply with questions or a proposed scope — no forms to chase, no sales script.</p>
              </Reveal>
              <Reveal delay={0.2} className="mt-8 flex items-center gap-4 rounded-2xl border border-line bg-paper/60 p-4">
                <img src={founderPhoto} alt={FOUNDER.name} className="h-14 w-14 rounded-full border border-line object-cover" />
                <div className="min-w-0">
                  <p className="text-[14.5px] font-semibold text-ink">Built by {FOUNDER.name}</p>
                  <p className="text-[12.5px] leading-snug text-ink-faint">{FOUNDER.tagline}</p>
                  <p className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12.5px] font-medium">
                    <a href={FOUNDER.portfolio} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent-dark hover:underline">
                      Portfolio <ArrowUpRight size={12} aria-hidden="true" />
                    </a>
                    <a href={FOUNDER.linkedin} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-accent-dark hover:underline">
                      <LinkedinIcon size={12} /> LinkedIn
                    </a>
                  </p>
                </div>
              </Reveal>
            </div>
            <Reveal delay={0.15} y={36}>
              <ContactPanel picked={picked} onToggle={onToggle} />
            </Reveal>
          </div>
        </div>
      </Parallax>
    </Section>
  )
}

export default function Home() {
  // The demo the lab is showing, and the services ticked in the brief. Both
  // live here so a service can open "its" demo, and a demo can start a brief.
  const [labTab, setLabTab] = useState(LAB[0].id)
  const [picked, setPicked] = useState([])

  useEffect(() => {
    // Start waking the free-tier backend while the visitor reads the page.
    wakeBackend()
  }, [])

  const openDemo = useCallback((service) => {
    if (service.demo === 'dashboards') return scrollToTarget('#demos')
    setLabTab(service.demo)
    return scrollToTarget('#lab')
  }, [])

  const startBrief = useCallback((serviceId) => {
    setPicked((p) => (p.includes(serviceId) ? p : [...p, serviceId]))
    scrollToTarget('#contact')
  }, [])

  const togglePicked = useCallback((id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id])), [])

  return (
    <>
      <Hero />
      <Marquee items={SERVICES.map((s) => s.short)} />
      <Services onDemo={openDemo} onBrief={startBrief} />
      <LabSection tab={labTab} onTab={setLabTab} onBrief={startBrief} />
      <Demos />
      <Capabilities />
      <Statement />
      <Process />
      <Stack />
      <Stories />
      <Faq />
      <Contact picked={picked} onToggle={togglePicked} />
    </>
  )
}
