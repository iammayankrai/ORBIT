import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { AnimatePresence, motion, useMotionValueEvent, useScroll } from 'framer-motion'
import { Menu, X } from 'lucide-react'
import Button from '../ui/Button.jsx'
import Logo from './Logo.jsx'
import ThemeToggle from './ThemeToggle.jsx'
import Magnetic from '../../motion/Magnetic.jsx'
import { useMotionPhase } from '../../motion/MotionProvider.jsx'
import ScrollProgress from '../../motion/ScrollProgress.jsx'
import { EASE_OUT, SPRING_SOFT } from '../../motion/tokens.js'

const LINKS = [
  { label: 'Services', id: 'services' },
  { label: 'Live demos', id: 'lab' },
  { label: 'Dashboards', id: 'demos' },
  { label: 'Process', id: 'process' },
  { label: 'Work', id: 'work' },
  { label: 'FAQ', id: 'faq' },
]

// Which landing section is currently in the middle of the screen.
function useActiveSection() {
  const [active, setActive] = useState(null)
  useEffect(() => {
    const seen = new Map()
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => seen.set(e.target.id, e.isIntersecting))
        const current = LINKS.find((l) => seen.get(l.id))
        setActive(current?.id ?? null)
      },
      { rootMargin: '-45% 0px -50% 0px' },
    )
    const watch = () => LINKS.forEach((l) => document.getElementById(l.id) && observer.observe(document.getElementById(l.id)))
    watch()
    // Sections mount with the lazy page, so look again shortly after.
    const t = setTimeout(watch, 600)
    return () => {
      clearTimeout(t)
      observer.disconnect()
    }
  }, [])
  return active
}

export default function Navbar() {
  const { pathname } = useLocation()
  const { heroReady } = useMotionPhase()
  const { scrollY } = useScroll()
  const [hidden, setHidden] = useState(false)
  const [scrolled, setScrolled] = useState(false)
  // The section links, on screens too narrow to show them in the bar.
  const [menu, setMenu] = useState(false)
  const active = useActiveSection()
  const home = pathname === '/'

  useEffect(() => {
    if (!menu) return undefined
    const onKey = (e) => e.key === 'Escape' && setMenu(false)
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [menu])

  // Tuck away while reading downward, come back the moment the user scrolls up.
  useMotionValueEvent(scrollY, 'change', (y) => {
    const prev = scrollY.getPrevious() ?? 0
    setScrolled(y > 24)
    if (y < 140) setHidden(false)
    else if (y > prev + 4) {
      setHidden(true)
      setMenu(false)
    }
    else if (y < prev - 4) setHidden(false)
  })

  return (
    <motion.header
      className={`glass fixed inset-x-0 top-0 z-50 h-[60px] border-b transition-[border-color] duration-500 ${scrolled ? 'border-line' : 'border-transparent'}`}
      initial={{ y: '-100%' }}
      animate={{ y: !heroReady ? '-100%' : hidden && !menu ? '-100%' : 0 }}
      transition={{ duration: 0.7, ease: EASE_OUT }}
    >
      {home && <ScrollProgress />}
      <div className="mx-auto flex h-full max-w-7xl items-center justify-between gap-4 px-5 sm:px-8">
        <Link to="/" aria-label="Orbit home">
          <Logo />
        </Link>
        <nav aria-label="Primary" className="hidden items-center gap-1 lg:flex">
          {LINKS.map((l) => {
            const on = home && active === l.id
            return (
              <Link key={l.id} to={`/#${l.id}`} className={`relative rounded-full px-3.5 py-1.5 text-[14px] font-medium transition-colors duration-300 ${on ? 'text-ink' : 'text-ink-soft hover:text-ink'}`}>
                {on && <motion.span layoutId="nav-pill" className="absolute inset-0 rounded-full bg-card-alt" transition={SPRING_SOFT} />}
                <span className="relative">{l.label}</span>
              </Link>
            )
          })}
        </nav>
        <div className="flex items-center gap-2.5">
          <ThemeToggle />
          <Magnetic>
            <Button to="/#contact" size="sm">
              Start a project
            </Button>
          </Magnetic>
          <button
            type="button"
            aria-label={menu ? 'Close menu' : 'Open menu'}
            aria-expanded={menu}
            aria-controls="nav-menu"
            onClick={() => setMenu((m) => !m)}
            className="flex h-9 w-9 items-center justify-center rounded-full border border-line text-ink-soft transition-colors hover:border-line-strong hover:text-ink lg:hidden"
          >
            {menu ? <X size={17} aria-hidden="true" /> : <Menu size={17} aria-hidden="true" />}
          </button>
        </div>
      </div>
      <AnimatePresence>
        {menu && (
          <motion.nav
            id="nav-menu"
            aria-label="Sections"
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.25, ease: EASE_OUT }}
            className="absolute inset-x-0 top-full border-b border-line bg-paper shadow-lift lg:hidden"
          >
            <ul className="mx-auto flex max-w-7xl flex-col px-5 py-2 sm:px-8">
              {LINKS.map((l) => (
                <li key={l.id} className="border-b border-line last:border-b-0">
                  <Link to={`/#${l.id}`} onClick={() => setMenu(false)} className={`block py-3 text-[16px] font-medium ${home && active === l.id ? 'text-ink' : 'text-ink-soft hover:text-ink'}`}>
                    {l.label}
                  </Link>
                </li>
              ))}
            </ul>
          </motion.nav>
        )}
      </AnimatePresence>
    </motion.header>
  )
}
