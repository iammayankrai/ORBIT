import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { motion } from 'framer-motion'
import { ArrowUpRight } from 'lucide-react'
import { BRAND_NAME, FOUNDER } from '../../config/brand.js'
import { DEMOS } from '../../config/demos.js'
import { SERVICES } from '../../config/services.js'
import { usePrefersReducedMotion } from '../../motion/hooks.js'
import { RevealGroup, RevealItem } from '../../motion/Reveal.jsx'
import { EASE_OUT } from '../../motion/tokens.js'
import { LinkedinIcon } from './BrandIcons.jsx'
import Logo from './Logo.jsx'

// The giant wordmark: each letter rises into place when the footer scrolls
// into view.
function Wordmark({ text }) {
  const reduced = usePrefersReducedMotion()
  return (
    <p aria-hidden="true" className="display pointer-events-none mt-16 flex select-none justify-center overflow-hidden pb-[0.08em] text-[clamp(80px,22vw,300px)] leading-[0.8] text-ink/[0.045]">
      {text.split('').map((ch, i) => (
        <motion.span key={i} className="inline-block" initial={reduced ? false : { y: '105%' }} whileInView={{ y: 0 }} viewport={{ once: true, margin: '0px 0px -5% 0px' }} transition={{ duration: 1.1, ease: EASE_OUT, delay: i * 0.07 }}>
          {ch}
        </motion.span>
      ))}
    </p>
  )
}

// The footer is "revealed" from behind the page (sticky under <main>) only
// when it fits in the window: a footer taller than the screen would keep its
// top rows - the links - behind the page for good.
function useFitsWindow(ref) {
  const [fits, setFits] = useState(false)
  useEffect(() => {
    const el = ref.current
    const check = () => setFits(el.offsetHeight <= window.innerHeight)
    // A ResizeObserver reports once as soon as it starts observing.
    const observer = new ResizeObserver(check)
    observer.observe(el)
    window.addEventListener('resize', check)
    return () => {
      observer.disconnect()
      window.removeEventListener('resize', check)
    }
  }, [ref])
  return fits
}

export default function Footer() {
  const ref = useRef(null)
  const reveal = useFitsWindow(ref)
  return (
    <footer ref={ref} data-reveal={reveal} className={`relative overflow-hidden border-t border-line bg-card ${reveal ? 'md:sticky md:bottom-0 md:z-0' : ''}`}>
      <div className="mx-auto max-w-7xl px-5 pb-10 pt-16 sm:px-8">
        <RevealGroup className="grid gap-12 sm:grid-cols-2 lg:grid-cols-[1.3fr_1.2fr_1fr_1fr]" stagger={0.08}>
          <RevealItem y={28} scale={1}>
            <Logo />
            <p className="mt-4 max-w-xs text-[14px] leading-relaxed text-ink-soft">AI agents, automation, websites, SaaS, CRM tools and data — designed, built and supported end to end.</p>
            <a href={FOUNDER.linkedin} target="_blank" rel="noreferrer" aria-label="LinkedIn" className="mt-5 inline-flex rounded-full border border-line p-2 text-ink-soft transition-[color,border-color,transform] duration-300 hover:-translate-y-0.5 hover:border-line-strong hover:text-ink">
              <LinkedinIcon size={16} />
            </a>
          </RevealItem>
          <RevealItem y={28} scale={1}>
            <h3 className="eyebrow mb-4">Services</h3>
            <ul className="grid grid-cols-2 gap-x-4 gap-y-2.5">
              {SERVICES.map((s) => (
                <li key={s.id}>
                  <Link to="/#services" title={s.title} className="inline-block text-[14px] text-ink-soft transition-[color,transform] duration-300 hover:translate-x-1 hover:text-ink">
                    {s.short}
                  </Link>
                </li>
              ))}
            </ul>
          </RevealItem>
          <RevealItem y={28} scale={1}>
            <h3 className="eyebrow mb-4">Live dashboards</h3>
            <ul className="flex flex-col gap-2.5">
              {DEMOS.map((d) => (
                <li key={d.id}>
                  <Link to={`/dashboard?demo=${d.id}`} className="inline-block text-[14px] text-ink-soft transition-[color,transform] duration-300 hover:translate-x-1 hover:text-ink">
                    {d.title}
                  </Link>
                </li>
              ))}
            </ul>
          </RevealItem>
          <RevealItem y={28} scale={1}>
            <h3 className="eyebrow mb-4">Explore</h3>
            <ul className="flex flex-col gap-2.5 text-[14px] text-ink-soft">
              {[['Live demos', '/#lab'], ['Upload your data', '/#upload'], ['How a project runs', '/#process'], ['Work', '/#work'], ['FAQ', '/#faq'], ['Start a project', '/#contact']].map(([l, to]) => (
                <li key={to}>
                  <Link to={to} className="inline-block transition-[color,transform] duration-300 hover:translate-x-1 hover:text-ink">
                    {l}
                  </Link>
                </li>
              ))}
            </ul>
            <h3 className="eyebrow mb-4 mt-8">Built by</h3>
            <p className="text-[14px] font-medium text-ink">{FOUNDER.name}</p>
            <p className="mt-1 text-[13px] leading-relaxed text-ink-soft">{FOUNDER.tagline}</p>
            <a href={FOUNDER.portfolio} target="_blank" rel="noreferrer" className="group mt-4 inline-flex items-center gap-1 text-[14px] font-medium text-accent-dark hover:underline">
              Portfolio <ArrowUpRight size={14} className="transition-transform duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" />
            </a>
          </RevealItem>
        </RevealGroup>
        <Wordmark text={BRAND_NAME.toLowerCase()} />
        <div className="mt-6 flex flex-col gap-2 border-t border-line pt-6 text-[12.5px] text-ink-faint sm:flex-row sm:items-center sm:justify-between">
          <p>
            © {new Date().getFullYear()} {BRAND_NAME}. All demo data is synthetic.
          </p>
          <p className="font-mono text-[11.5px] uppercase tracking-wider">AI · Automation · Web · Data</p>
        </div>
      </div>
    </footer>
  )
}
