// The logic behind the demo lab on the landing page. Every demo there is a
// simulation on made-up data - no model, no network - so what it does is
// decided here, in plain functions that can be tested.

// -------------------------------------------------------------------------
// Chatbot: a support assistant for a fictional furniture shop
// -------------------------------------------------------------------------

export const SHOP = 'Juniper Home'

const ORDERS = {
  4821: { item: 'Oak dining table', status: 'Out for delivery', eta: 'today, 2–5 pm' },
  5310: { item: 'Linen sofa, 3-seater', status: 'Being prepared', eta: 'ships in 2 days' },
  6077: { item: 'Reading lamp', status: 'Delivered', eta: 'last Friday' },
}

export const CHAT_START = {
  text: `Hi! I'm the ${SHOP} assistant. I can track an order, explain delivery and returns, or book a showroom visit.`,
  chips: ['Track order 4821', 'What is your return policy?', 'Book a showroom visit', 'Talk to a person'],
}

// A reply to one customer message: { text, chips?, source?, handoff? }.
// `source` names where the answer came from, as a real assistant would log.
export function botReply(message) {
  const text = String(message ?? '').trim()
  const lower = text.toLowerCase()
  if (!text) return { text: 'Type a question, or pick one of the suggestions.', chips: CHAT_START.chips }

  // A 4-digit number is an order number only when the message is about an
  // order, or is nothing but the number (as offered in the suggestions) -
  // never a year, a price or a quantity in some other question.
  const aboutOrder = /\b(order|orders|track|tracking|parcel|package|shipment)\b/.test(lower) || /\bwhere(?:'s| is) my\b/.test(lower)
  const order = lower.match(/^#?\s*(\d{4})$/) ?? (aboutOrder ? lower.match(/\b(\d{4})\b/) : null)
  if (order || aboutOrder) {
    if (!order) return { text: 'Sure — what is the 4-digit order number?', chips: ['4821', '5310', '6077'] }
    const found = ORDERS[order[1]]
    if (!found) return { text: `I can't find order ${order[1]}. Check the number on your confirmation email, or I can pass you to a person.`, chips: ['Talk to a person', 'Track order 4821'] }
    return { text: `Order ${order[1]} — ${found.item}. Status: ${found.status} (${found.eta}).`, source: 'Order system', chips: ['Change delivery slot', 'What is your return policy?'] }
  }
  if (/\b(human|person|agent|someone|representative|call me)\b/.test(lower)) {
    return { text: 'Of course. I have passed this conversation to the support team — someone will reply here shortly, and they can see everything above.', source: 'Help desk', handoff: true }
  }
  if (/\b(return|refund|exchange|send back)\b/.test(lower)) {
    return { text: 'You can return most items within 30 days if they are unused. Made-to-order pieces can be cancelled until production starts. Refunds go back to the original payment method.', source: 'Returns policy', chips: ['Start a return', 'Talk to a person'] }
  }
  if (/\b(deliver|delivery|shipping|ship|slot)\b/.test(lower)) {
    return { text: 'Delivery is free over ₹15,000 and takes 3–7 working days; large furniture comes with two-person delivery and assembly. You can move your slot up to 24 hours before.', source: 'Delivery policy', chips: ['Track order 4821', 'Book a showroom visit'] }
  }
  // A slot picked from the suggestions ("Saturday 11 am"): the message is
  // the slot. A weekday inside a question ("Are you open on Sunday?") is not.
  if (/^(mon|tues|wednes|thurs|fri|satur|sun)day\b[\w\s:.]{0,12}$/.test(lower)) {
    return { text: `Booked: ${text.replace(/^\w/, (c) => c.toUpperCase())} with a design advisor. A confirmation is on its way to your phone.`, source: 'Calendar', chips: ['Track order 4821'] }
  }
  if (/\b(book|visit|appointment|showroom|come in|store|address|located|location|open|hours|timings)\b/.test(lower)) {
    return { text: 'The showroom is open 10 am–8 pm every day. I can hold a slot with a design advisor — which suits you?', source: 'Calendar', chips: ['Saturday 11 am', 'Sunday 4 pm'] }
  }
  if (/\b(price|prices|cost|how much|discount|offer|under|budget|cheap|cheaper)\b|₹/.test(lower)) {
    return { text: 'Prices are on each product page and include taxes. There is 10% off your first order with the code shown at checkout.', source: 'Catalogue', chips: ['Book a showroom visit', 'Talk to a person'] }
  }
  if (/\b(hi|hello|hey|namaste|good (morning|evening|afternoon))\b/.test(lower)) {
    return { text: 'Hello! What can I help you with?', chips: CHAT_START.chips }
  }
  if (/\b(thanks|thank you|great|perfect)\b/.test(lower)) {
    return { text: 'Happy to help. Anything else?', chips: ['Track order 4821', 'Book a showroom visit'] }
  }
  return { text: "I'm not sure about that one, so I won't guess. I can track an order, explain delivery and returns, book a showroom visit — or pass you to a person.", chips: CHAT_START.chips }
}

// -------------------------------------------------------------------------
// WhatsApp automation: a menu-driven clinic assistant
// -------------------------------------------------------------------------

// Each step: what the business sends, the buttons offered, and what the
// automation did behind the scenes (`log`).
export const WA_FLOW = {
  start: {
    bot: ['Hello 👋 This is Greenleaf Clinic.', 'How can we help today?'],
    options: [
      { label: 'Book an appointment', to: 'book' },
      { label: 'My test report', to: 'report' },
      { label: 'Talk to the front desk', to: 'desk' },
    ],
    log: ['Recognised the number: returning patient', 'Sent the main menu'],
  },
  book: {
    bot: ['Sure. Which doctor would you like to see?'],
    options: [
      { label: 'Dr. Mehta — General', to: 'slot' },
      { label: 'Dr. Iyer — Skin', to: 'slot' },
    ],
    log: ['Fetched the doctors on duty this week'],
  },
  slot: {
    bot: ['These slots are free tomorrow:'],
    options: [
      { label: '10:30 am', to: 'booked' },
      { label: '4:00 pm', to: 'booked' },
    ],
    log: ['Read free slots from the clinic calendar'],
  },
  booked: {
    bot: ['✅ Booked for tomorrow. We will send a reminder 2 hours before.', 'Reply CHANGE any time to reschedule.'],
    options: [{ label: 'Back to menu', to: 'start' }],
    log: ['Created the appointment in the calendar', 'Scheduled a reminder message', 'Updated the patient record'],
  },
  report: {
    bot: ['Your blood test report from 12 May is ready.', '📄 Report_12May.pdf', 'The doctor has added a note: all values in range.'],
    options: [
      { label: 'Book a follow-up', to: 'book' },
      { label: 'Back to menu', to: 'start' },
    ],
    log: ['Verified the patient by phone number', 'Fetched the report from the lab system', 'Sent the document'],
  },
  desk: {
    bot: ['Connecting you to the front desk. They can see this chat, so you will not need to repeat yourself.'],
    options: [{ label: 'Back to menu', to: 'start' }],
    log: ['Assigned the chat to a staff member', 'Notified the front desk'],
  },
}

export const waStep = (id) => WA_FLOW[id] ?? WA_FLOW.start

// -------------------------------------------------------------------------
// Voice agent: a recorded-style call, line by line
// -------------------------------------------------------------------------

// `capture` is a detail the agent pulls out of what was said; `action` is
// something it does in another system while the call is going on.
export const CALL = [
  { who: 'agent', text: 'Thanks for calling Northgate Dental. How can I help?' },
  { who: 'caller', text: "Hi, I need to move my cleaning appointment. It's this Thursday.", capture: ['Reason', 'Reschedule cleaning'] },
  { who: 'agent', text: 'No problem. Can I take your name and date of birth to find the booking?' },
  { who: 'caller', text: 'Priya Nair, 14th of March 1991.', capture: ['Caller', 'Priya Nair'], action: 'Found the booking: Thu 10:00, cleaning' },
  { who: 'agent', text: 'Got it, Priya — Thursday at 10. When would suit you better?' },
  { who: 'caller', text: 'Any time next Tuesday afternoon?', capture: ['Preferred time', 'Tue afternoon'], action: 'Checked the calendar: Tue 2:30 and 4:15 free' },
  { who: 'agent', text: 'I have 2:30 or 4:15 on Tuesday. Which one?' },
  { who: 'caller', text: '4:15 works.', capture: ['New slot', 'Tue 4:15 pm'], action: 'Moved the appointment to Tue 4:15' },
  { who: 'agent', text: "Done — you're booked for Tuesday at 4:15. I've sent a text to confirm. Anything else?", action: 'Sent the confirmation SMS' },
  { who: 'caller', text: "No, that's all. Thank you!" },
  { who: 'agent', text: 'You are welcome. Goodbye!', action: 'Saved the call summary to the patient record' },
]

// How long a line stays "being spoken", from its length.
export const speakMs = (text) => Math.min(3200, 700 + text.length * 32)

// Everything known after the first `n` lines of the call.
export function callState(n) {
  const lines = CALL.slice(0, Math.max(0, n))
  return {
    lines,
    captured: lines.filter((l) => l.capture).map((l) => l.capture),
    actions: lines.filter((l) => l.action).map((l) => l.action),
    done: n >= CALL.length,
  }
}

// -------------------------------------------------------------------------
// Workflow automation: lead intake -> enrich -> score -> route
// -------------------------------------------------------------------------

export const LEADS = [
  { id: 'a', name: 'Rhea Kapoor', company: 'Vertex Logistics', employees: 420, budget: 1500000, message: 'We need a WhatsApp bot for delivery updates, ideally live this quarter.' },
  { id: 'b', name: 'Sam Dsouza', company: 'Dsouza Bakes', employees: 6, budget: 40000, message: 'Just exploring what a chatbot could do for a small bakery.' },
  { id: 'c', name: 'Anil Verma', company: 'Kiran Textiles', employees: 85, budget: 400000, message: 'Looking for a sales dashboard and a monthly report by email.' },
]

// A deterministic stand-in for the "AI: score & classify" step.
export function scoreLead(lead) {
  let score = 20
  const reasons = []
  if (lead.employees >= 200) {
    score += 30
    reasons.push('large company')
  } else if (lead.employees >= 50) {
    score += 18
    reasons.push('mid-size company')
  }
  if (lead.budget >= 1000000) {
    score += 30
    reasons.push('budget stated, high')
  } else if (lead.budget >= 200000) {
    score += 18
    reasons.push('budget stated')
  }
  if (/\b(this quarter|urgent|asap|this month|live)\b/i.test(lead.message)) {
    score += 20
    reasons.push('clear timeline')
  }
  if (/\b(exploring|just looking|curious)\b/i.test(lead.message)) {
    score -= 10
    reasons.push('early stage')
  }
  score = Math.max(0, Math.min(100, score))
  const tier = score >= 70 ? 'hot' : score >= 45 ? 'warm' : 'nurture'
  return { score, tier, reasons }
}

const topicOf = (message) => (/whatsapp|chatbot|bot/i.test(message) ? 'Chatbot / WhatsApp' : /dashboard|report|power bi|data/i.test(message) ? 'Data & BI' : 'General')

// The nodes of the workflow, where each sits on the canvas (0-100 units),
// and which nodes it leads to.
export const FLOW_NODES = [
  { id: 'trigger', label: 'New lead', sub: 'Web form', x: 11, y: 50, next: ['enrich'] },
  { id: 'enrich', label: 'Enrich', sub: 'Company data', x: 30, y: 50, next: ['score'] },
  { id: 'score', label: 'AI: score', sub: 'Classify & rank', x: 49, y: 50, next: ['crm', 'sequence'] },
  { id: 'crm', label: 'Create deal', sub: 'CRM', x: 69, y: 24, next: ['notify'] },
  { id: 'notify', label: 'Notify sales', sub: 'Chat message', x: 89, y: 24, next: [] },
  { id: 'sequence', label: 'Email sequence', sub: 'Nurture', x: 69, y: 76, next: ['sheet'] },
  { id: 'sheet', label: 'Log row', sub: 'Sheet', x: 89, y: 76, next: [] },
]

// The steps a lead takes through the workflow, each with what the node
// produced: [{ node, output }].
export function runWorkflow(lead) {
  const { score, tier, reasons } = scoreLead(lead)
  const steps = [
    { node: 'trigger', output: `${lead.name}, ${lead.company}` },
    { node: 'enrich', output: `${lead.employees} employees · topic: ${topicOf(lead.message)}` },
    { node: 'score', output: `Score ${score}/100 → ${tier}${reasons.length ? ` (${reasons.join(', ')})` : ''}` },
  ]
  if (tier === 'nurture') {
    steps.push({ node: 'sequence', output: 'Added to the 4-email introduction sequence' }, { node: 'sheet', output: 'Logged for a check-in in 30 days' })
  } else {
    steps.push({ node: 'crm', output: `Deal created · ₹${lead.budget.toLocaleString('en-IN')} · stage: ${tier === 'hot' ? 'Qualified' : 'New'}` }, { node: 'notify', output: tier === 'hot' ? 'Sales pinged: call within the hour' : 'Sales pinged: follow up today' })
  }
  return steps
}

// -------------------------------------------------------------------------
// AI agent: recorded traces of an agent working through a task
// -------------------------------------------------------------------------

// kind: 'plan' (what it intends), 'tool' (a call it makes), 'result' (what
// came back), 'answer' (what it tells the person).
export const AGENT_TASKS = [
  {
    id: 'drop',
    title: 'Why did West region revenue drop last month?',
    trace: [
      { kind: 'plan', text: 'Compare West with the month before, then break the change down by category and by customer.' },
      { kind: 'tool', text: "query_sales(region='West', months=2)" },
      { kind: 'result', text: 'April ₹48.2 L → May ₹39.6 L (−17.8%)' },
      { kind: 'tool', text: "breakdown(region='West', by='category')" },
      { kind: 'result', text: 'Furniture −₹7.9 L · Lighting −₹0.9 L · Decor +₹0.2 L' },
      { kind: 'tool', text: "breakdown(region='West', category='Furniture', by='customer')" },
      { kind: 'result', text: 'Two accounts placed no order in May: Arcadia Interiors, Blue Door Homes' },
      { kind: 'answer', text: 'West fell 17.8% (₹8.6 L). Almost all of it is Furniture, and within that two regular accounts — Arcadia Interiors and Blue Door Homes — placed no order in May. Worth a call to both before the month closes.' },
    ],
  },
  {
    id: 'invoice',
    title: 'Chase the invoices that are more than 30 days overdue',
    trace: [
      { kind: 'plan', text: 'List overdue invoices, skip any with an open dispute, draft a reminder for each and queue them for approval.' },
      { kind: 'tool', text: 'list_invoices(overdue_days__gt=30)' },
      { kind: 'result', text: '6 invoices · ₹11.4 L outstanding' },
      { kind: 'tool', text: "check_disputes(invoice_ids=[…])" },
      { kind: 'result', text: '1 invoice has an open dispute — excluded' },
      { kind: 'tool', text: 'draft_reminders(count=5, tone="polite, firm")' },
      { kind: 'result', text: '5 drafts written, each quoting its invoice number and due date' },
      { kind: 'answer', text: 'Five reminders are drafted and waiting for your approval — nothing has been sent. One invoice is under dispute and was left out; I have flagged it to accounts.' },
    ],
  },
  {
    id: 'onboard',
    title: 'Set up the new hire starting Monday',
    trace: [
      { kind: 'plan', text: 'Read the offer record, create the accounts the role needs, book the first-week sessions and send a welcome note.' },
      { kind: 'tool', text: "get_employee(start_date='Monday')" },
      { kind: 'result', text: 'Neha Joshi · Analyst · Finance · reports to R. Shah' },
      { kind: 'tool', text: "create_accounts(role='Analyst', team='Finance')" },
      { kind: 'result', text: 'Email, chat and reporting access created · laptop request raised' },
      { kind: 'tool', text: 'schedule(sessions=["Orientation", "Finance systems", "1:1 with manager"])' },
      { kind: 'result', text: '3 sessions booked in the first week' },
      { kind: 'answer', text: 'Neha is set up: accounts created, three first-week sessions booked and a welcome email scheduled for Monday 9 am. The laptop request needs IT approval — I have sent it to them.' },
    ],
  },
]

// -------------------------------------------------------------------------
// CRM: a small sales pipeline
// -------------------------------------------------------------------------

// `chance` is how likely a deal in that stage is to close, for the forecast.
export const STAGES = [
  { id: 'new', label: 'New', chance: 0.1 },
  { id: 'qualified', label: 'Qualified', chance: 0.35 },
  { id: 'proposal', label: 'Proposal', chance: 0.65 },
  { id: 'won', label: 'Won', chance: 1 },
]

export const DEALS = [
  { id: 1, name: 'Vertex Logistics', owner: 'AK', value: 1500000, stage: 'qualified' },
  { id: 2, name: 'Kiran Textiles', owner: 'RS', value: 400000, stage: 'new' },
  { id: 3, name: 'Greenleaf Clinic', owner: 'AK', value: 650000, stage: 'proposal' },
  { id: 4, name: 'Northgate Dental', owner: 'MP', value: 280000, stage: 'won' },
  { id: 5, name: 'Juniper Home', owner: 'RS', value: 900000, stage: 'proposal' },
  { id: 6, name: 'Dsouza Bakes', owner: 'MP', value: 40000, stage: 'new' },
  { id: 7, name: 'Arcadia Interiors', owner: 'AK', value: 520000, stage: 'qualified' },
]

const stageIndex = (id) => STAGES.findIndex((s) => s.id === id)

// A new list with one deal moved to `stage` (a stage id) or one step
// forward / back (`+1` / `-1`). Unknown deals and stages change nothing.
export function moveDeal(deals, dealId, stage) {
  return deals.map((d) => {
    if (d.id !== dealId) return d
    const target = typeof stage === 'number' ? stageIndex(d.stage) + stage : stageIndex(stage)
    if (target < 0 || target >= STAGES.length) return d
    return { ...d, stage: STAGES[target].id }
  })
}

export function addDeal(deals, name, value) {
  const clean = String(name ?? '').trim()
  const amount = Math.round(Number(value))
  if (!clean || !Number.isFinite(amount) || amount <= 0) return deals
  const id = deals.reduce((m, d) => Math.max(m, d.id), 0) + 1
  return [...deals, { id, name: clean.slice(0, 40), owner: 'You', value: amount, stage: 'new' }]
}

// Totals per stage, the open pipeline, a forecast weighted by each stage's
// chance of closing, and the share of the total value already won.
export function pipelineStats(deals) {
  const byStage = STAGES.map((s) => {
    const inStage = deals.filter((d) => d.stage === s.id)
    return { ...s, count: inStage.length, value: inStage.reduce((sum, d) => sum + d.value, 0) }
  })
  const total = byStage.reduce((sum, s) => sum + s.value, 0)
  const won = byStage.find((s) => s.id === 'won').value
  return {
    byStage,
    open: total - won,
    won,
    forecast: Math.round(byStage.reduce((sum, s) => sum + s.value * s.chance, 0)),
    wonShare: total ? won / total : 0,
  }
}

// ₹15,00,000 -> "₹15 L"; smaller amounts in thousands.
export function inr(value) {
  if (value >= 10000000) return `₹${(value / 10000000).toFixed(value % 10000000 ? 1 : 0)} Cr`
  if (value >= 100000) return `₹${(value / 100000).toFixed(value % 100000 ? 1 : 0)} L`
  if (value >= 1000) return `₹${Math.round(value / 1000)}k`
  return `₹${value}`
}

// -------------------------------------------------------------------------
// Contact: turn the brief form into an email
// -------------------------------------------------------------------------

export function briefMailto(email, { name, services, message }) {
  const picked = services?.length ? services.join(', ') : 'Not sure yet'
  const subject = `Project enquiry${name?.trim() ? ` — ${name.trim()}` : ''}`
  const body = [`Hi,`, '', `I'm interested in: ${picked}`, '', message?.trim() || '(Tell us a little about what you need.)', '', name?.trim() ? `— ${name.trim()}` : ''].join('\n').trimEnd()
  return `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
}
