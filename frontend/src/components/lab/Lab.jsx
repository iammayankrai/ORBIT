import { AnimatePresence, LayoutGroup, motion } from 'framer-motion'
import { ArrowRight, Bot, MessageCircle, MessagesSquare, PhoneCall, SquareKanban, Workflow } from 'lucide-react'
import { LAB } from '../../config/services.js'
import { EASE_OUT, SPRING_SOFT } from '../../motion/tokens.js'
import Button from '../ui/Button.jsx'
import AgentDemo from './AgentDemo.jsx'
import ChatbotDemo from './ChatbotDemo.jsx'
import CrmDemo from './CrmDemo.jsx'
import VoiceDemo from './VoiceDemo.jsx'
import WhatsAppDemo from './WhatsAppDemo.jsx'
import WorkflowDemo from './WorkflowDemo.jsx'

const VIEW = {
  chatbot: { icon: MessagesSquare, Demo: ChatbotDemo },
  whatsapp: { icon: MessageCircle, Demo: WhatsAppDemo },
  voice: { icon: PhoneCall, Demo: VoiceDemo },
  workflow: { icon: Workflow, Demo: WorkflowDemo },
  agent: { icon: Bot, Demo: AgentDemo },
  crm: { icon: SquareKanban, Demo: CrmDemo },
}

// The demo lab: one tab per kind of solution, each a small working
// simulation. `tab` is controlled by the page so a service card can open
// "its" demo; `onBrief(serviceId)` starts a project brief for that service.
export default function Lab({ tab, onTab, onBrief }) {
  const current = LAB.find((t) => t.id === tab) ?? LAB[0]
  const { Demo } = VIEW[current.id]

  return (
    <div className="overflow-hidden rounded-3xl border border-line bg-card shadow-card">
      <div role="tablist" aria-label="Live demos" className="no-scrollbar flex gap-1 overflow-x-auto border-b border-line p-2">
        <LayoutGroup id="lab-tabs">
          {LAB.map((t) => {
            const Icon = VIEW[t.id].icon
            const on = t.id === current.id
            return (
              <button key={t.id} type="button" role="tab" id={`lab-tab-${t.id}`} aria-selected={on} aria-controls="lab-panel" onClick={() => onTab(t.id)} className={`relative flex shrink-0 items-center gap-2 rounded-2xl px-4 py-2.5 text-[13.5px] font-medium transition-colors duration-300 ${on ? 'text-paper' : 'text-ink-soft hover:text-ink'}`}>
                {on && <motion.span layoutId="lab-pill" className="absolute inset-0 rounded-2xl bg-ink" transition={SPRING_SOFT} />}
                <Icon size={16} className="relative" aria-hidden="true" />
                <span className="relative whitespace-nowrap">{t.label}</span>
              </button>
            )
          })}
        </LayoutGroup>
      </div>

      <div id="lab-panel" role="tabpanel" aria-labelledby={`lab-tab-${current.id}`} className="min-h-[520px] p-4 sm:p-6">
        <AnimatePresence mode="wait" initial={false}>
          <motion.div key={current.id} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }} transition={{ duration: 0.35, ease: EASE_OUT }}>
            <Demo />
          </motion.div>
        </AnimatePresence>
      </div>

      <div className="flex flex-col gap-4 border-t border-line bg-card-alt px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <p className="max-w-2xl text-[13.5px] leading-relaxed text-ink-soft">
          {current.note} <span className="text-ink-faint">A simulation on made-up data — a real build connects to your own systems.</span>
        </p>
        <Button size="sm" className="shrink-0 self-start sm:self-auto" onClick={() => onBrief(current.service)}>
          Build this for my business <ArrowRight size={14} aria-hidden="true" className="transition-transform duration-300 group-hover:translate-x-1" />
        </Button>
      </div>
    </div>
  )
}
