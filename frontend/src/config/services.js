import { Bot, Boxes, Database, Globe, LifeBuoy, MessageCircle, MessagesSquare, Network, PhoneCall, SquareKanban, Workflow } from 'lucide-react'

// Everything Orbit offers. One entry drives the services selector, the footer
// list, the marquee and the brief builder in the contact section.
//
//   demo  which live demo shows the idea: a tab id of the demo lab (see
//         components/lab), 'dashboards' for the analytics workspace, or null.
//   ring  which orbit the service sits on in the selector (0 inner, 1 outer).
export const SERVICES = [
  {
    id: 'agents',
    icon: Bot,
    title: 'AI agent development',
    short: 'AI agents',
    blurb: 'Agents that plan, call your tools and APIs, and finish multi-step work — with logs you can read and a person in the loop where it matters.',
    points: ['Tool-using agents on your APIs and databases', 'Answers grounded in your documents and data', 'Guardrails, tracing and test conversations', 'MCP servers that expose your systems safely'],
    stack: ['LLM APIs', 'MCP', 'Python', 'FastAPI'],
    demo: 'agent',
    ring: 0,
    color: 'var(--s1)',
  },
  {
    id: 'automation',
    icon: Workflow,
    title: 'Business process & AI workflow automation',
    short: 'Process automation',
    blurb: 'The repetitive work between your tools — intake, routing, approvals, follow-ups, reporting — mapped, automated and monitored.',
    points: ['Process mapping before anything is built', 'AI steps for reading, classifying and drafting', 'Approvals and exceptions routed to a person', 'Run history and alerts when something fails'],
    stack: ['n8n', 'Webhooks', 'REST APIs', 'Power Automate'],
    demo: 'workflow',
    ring: 1,
    color: 'var(--s4)',
  },
  {
    id: 'chatbots',
    icon: MessagesSquare,
    title: 'AI chatbot development',
    short: 'AI chatbots',
    blurb: 'Website and in-app assistants that answer from your own content, look things up in your systems and hand over to a person cleanly.',
    points: ['Answers from your FAQs, policies and catalogue', 'Order, booking and account look-ups', 'Human handover with the conversation attached', 'Analytics on what customers actually ask'],
    stack: ['LLM APIs', 'React', 'FastAPI', 'PostgreSQL'],
    demo: 'chatbot',
    ring: 0,
    color: 'var(--s7)',
  },
  {
    id: 'voice',
    icon: PhoneCall,
    title: 'AI voice agents & telephony',
    short: 'Voice agents',
    blurb: 'Phone agents that pick up, understand the caller, book or update what is needed and pass the call on when they should.',
    points: ['Inbound and outbound call flows', 'Live transcript with the details captured', 'Calendar, CRM and ticket updates during the call', 'Warm transfer to a person, with a summary'],
    stack: ['Speech-to-text', 'Text-to-speech', 'Telephony / SIP', 'LLM APIs'],
    demo: 'voice',
    ring: 1,
    color: 'var(--s2)',
  },
  {
    id: 'whatsapp',
    icon: MessageCircle,
    title: 'WhatsApp Business automation & chatbots',
    short: 'WhatsApp automation',
    blurb: 'Order updates, bookings, reminders and support on the channel your customers already use — menus, free text and a person when needed.',
    points: ['Menus, quick replies and free-text understanding', 'Order tracking, bookings and reminders', 'Broadcasts and follow-ups on approved templates', 'Every chat logged against the contact'],
    stack: ['WhatsApp Business API', 'n8n', 'LLM APIs', 'Webhooks'],
    demo: 'whatsapp',
    ring: 0,
    color: 'var(--s3)',
  },
  {
    id: 'n8n',
    icon: Network,
    title: 'n8n workflow automation',
    short: 'n8n workflows',
    blurb: 'Workflows built in n8n that connect your forms, CRM, inbox, sheets and AI steps — readable, versioned and yours to keep.',
    points: ['Self-hosted or cloud n8n set-up', 'Custom nodes and API integrations', 'Error handling, retries and alerts', 'Documented so your team can extend it'],
    stack: ['n8n', 'JavaScript', 'REST APIs', 'Webhooks'],
    demo: 'workflow',
    ring: 1,
    color: 'var(--s6)',
  },
  {
    id: 'web',
    icon: Globe,
    title: 'Website development',
    short: 'Websites',
    blurb: 'Fast, well-built marketing sites and web apps in React — designed, animated and deployed, like the one you are reading.',
    points: ['React and modern JavaScript', 'Motion and interaction that serve the content', 'Responsive, accessible, quick to load', 'Deployed with a pipeline you can maintain'],
    stack: ['React', 'JavaScript', 'Vite', 'Tailwind CSS'],
    demo: null,
    ring: 0,
    color: 'var(--s5)',
  },
  {
    id: 'saas',
    icon: Boxes,
    title: 'SaaS development & AI platform engineering',
    short: 'SaaS & AI platforms',
    blurb: 'Products from first screen to production: sign-in, data model, APIs, the AI layer, rate limits, storage and deployment.',
    points: ['Product front end and API back end', 'AI features with cost and abuse controls', 'Authentication, roles and data isolation', 'Tests, CI and a deployment you can scale'],
    stack: ['React', 'FastAPI', 'PostgreSQL', 'LLM APIs'],
    demo: 'dashboards',
    ring: 1,
    color: 'var(--s1)',
  },
  {
    id: 'crm',
    icon: SquareKanban,
    title: 'CRM & internal tools',
    short: 'CRM tools',
    blurb: 'Pipelines, lead tracking and admin tools shaped around how your team actually works — instead of bending the team to a tool.',
    points: ['Lead and deal pipelines with your stages', 'Search, tables, exports and admin controls', 'Automations on every stage change', 'Sign-in with your organisation account'],
    stack: ['React', 'FastAPI', 'SQL', 'Entra ID'],
    demo: 'crm',
    ring: 0,
    color: 'var(--s4)',
  },
  {
    id: 'data',
    icon: Database,
    title: 'Data engineering & Power BI',
    short: 'Data & Power BI',
    blurb: 'Pipelines, data models and dashboards that give every team one consistent set of numbers — from raw source data to decisions.',
    points: ['SQL, SSIS and ETL pipelines', 'Data models and DAX measures', 'Power BI dashboards and paginated reports', 'Gateway, scheduled and incremental refresh'],
    stack: ['Power BI', 'DAX', 'SQL Server', 'Python'],
    demo: 'dashboards',
    ring: 1,
    color: 'var(--s3)',
  },
  {
    id: 'support',
    icon: LifeBuoy,
    title: 'Support & maintenance',
    short: 'Support',
    blurb: 'What gets built stays looked after: monitoring, fixes, updates and the small improvements that come up once people use it.',
    points: ['Monitoring and alerts', 'Bug fixes and dependency updates', 'Changes as your process changes', 'Handover notes and training'],
    stack: ['Monitoring', 'CI', 'Documentation'],
    demo: null,
    ring: 1,
    color: 'var(--s2)',
  },
]

export const serviceById = (id) => SERVICES.find((s) => s.id === id)

// The tools behind the work, grouped the way the services are.
export const STACK = [
  { group: 'AI & agents', items: ['Claude', 'Gemini', 'OpenAI-compatible APIs', 'MCP', 'Retrieval', 'Guardrails & evaluation'] },
  { group: 'Automation', items: ['n8n', 'WhatsApp Business API', 'Webhooks', 'REST APIs', 'Power Automate', 'Scheduled jobs'] },
  { group: 'Web & product', items: ['React', 'JavaScript', 'Vite', 'Tailwind CSS', 'FastAPI', 'Python'] },
  { group: 'Data & BI', items: ['Power BI', 'DAX', 'SQL Server', 'PostgreSQL', 'SSIS / ETL', 'pandas'] },
]

// How an engagement runs.
export const ENGAGEMENT = [
  { n: '01', t: 'Discover', d: 'A short call and a look at the process, the data and the tools you already use.' },
  { n: '02', t: 'Design', d: 'A written scope: what gets built, what it connects to and how you will know it works.' },
  { n: '03', t: 'Build', d: 'Working software in short iterations, with something you can click at every step.' },
  { n: '04', t: 'Launch', d: 'Deployed on your accounts, documented and handed over to your team.' },
  { n: '05', t: 'Support', d: 'Monitoring, fixes and improvements once real people are using it.' },
]

// The interactive demos in the lab, in tab order. `service` is the service
// each one stands for (used by "Build this for my business").
export const LAB = [
  { id: 'chatbot', label: 'AI chatbot', service: 'chatbots', note: 'Type a question or tap a suggestion. The assistant answers from the shop’s own content, looks orders up, and hands over to a person when asked.' },
  { id: 'whatsapp', label: 'WhatsApp automation', service: 'whatsapp', note: 'Tap the reply buttons on the phone and watch what the automation does in the clinic’s systems.' },
  { id: 'voice', label: 'Voice agent', service: 'voice', note: 'A call played back line by line: the transcript, the details the agent captures and what it updates while the caller is still on the line.' },
  { id: 'workflow', label: 'Workflow automation', service: 'automation', note: 'Send three different leads through the same workflow. Each is enriched, scored and routed down a different branch.' },
  { id: 'agent', label: 'AI agent', service: 'agents', note: 'Give the agent a task and read its trace: the plan, every tool call, what came back and the final answer.' },
  { id: 'crm', label: 'CRM pipeline', service: 'crm', note: 'Drag a deal to another stage or use its arrows, add a lead, and the totals and forecast follow.' },
]
