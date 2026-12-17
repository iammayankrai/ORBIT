import { describe, expect, it } from 'vitest'
import { AGENT_TASKS, CALL, DEALS, FLOW_NODES, LEADS, STAGES, WA_FLOW, addDeal, botReply, briefMailto, callState, inr, moveDeal, pipelineStats, runWorkflow, scoreLead, waStep } from './lab.js'
import { SERVICES } from '../config/services.js'

describe('chatbot', () => {
  it('looks an order up by its number and names its source', () => {
    const reply = botReply('Track order 4821')
    expect(reply.text).toMatch(/Oak dining table/)
    expect(reply.source).toBe('Order system')
  })

  it('asks for the number when there is none, and admits an unknown one', () => {
    expect(botReply('where is my order?').text).toMatch(/order number/)
    expect(botReply('order 9999').text).toMatch(/can't find order 9999/)
  })

  it('hands over to a person on request', () => {
    expect(botReply('Talk to a person').handoff).toBe(true)
  })

  it('only treats a number as an order number when the message is about an order', () => {
    expect(botReply('5310').text).toMatch(/Linen sofa/) // a bare number, as offered in the suggestions
    expect(botReply('#6077').text).toMatch(/Reading lamp/)
    expect(botReply('Where is my parcel? It is 4821').text).toMatch(/Oak dining table/)
    expect(botReply('Where is your showroom?').text).toMatch(/10 am–8 pm/)
    expect(botReply('Where is your store located?').text).toMatch(/10 am–8 pm/)
    expect(botReply('Do you deliver to Pune in 2025?').text).toMatch(/Delivery is free over/)
    expect(botReply('Do you have anything under ₹4000?').text).toMatch(/Prices are on each product page/)
    expect(botReply('where is my order?').text).toMatch(/4-digit order number/)
  })

  it('books a slot only when the message is a slot, not any sentence with a weekday', () => {
    expect(botReply('Saturday 11 am').text).toMatch(/^Booked: Saturday 11 am/)
    expect(botReply('sunday at 4pm').text).toMatch(/^Booked: Sunday at 4pm/)
    const open = botReply('Are you open on Sunday?')
    expect(open.text).not.toMatch(/Booked/)
    expect(open.text).toMatch(/10 am–8 pm every day/)
    expect(botReply('Do you deliver on Saturday?').text).toMatch(/Delivery is free over/)
  })

  it('does not guess at questions it has no answer for', () => {
    const reply = botReply('what is the meaning of life')
    expect(reply.text).toMatch(/won't guess/)
    expect(reply.chips.length).toBeGreaterThan(0)
  })

  it('every suggestion it offers leads to a real answer', () => {
    const seen = new Set()
    const queue = ['hello']
    while (queue.length) {
      const next = queue.pop()
      if (seen.has(next)) continue
      seen.add(next)
      const reply = botReply(next)
      expect(reply.text, next).toBeTruthy()
      if (next !== 'hello') expect(reply.text, next).not.toMatch(/won't guess/)
      queue.push(...(reply.chips ?? []))
    }
    expect(seen.size).toBeGreaterThan(8)
  })
})

describe('whatsapp flow', () => {
  it('every button leads to a step that exists, and every step can get back to the menu', () => {
    for (const [id, step] of Object.entries(WA_FLOW)) {
      expect(step.bot.length, id).toBeGreaterThan(0)
      expect(step.log.length, id).toBeGreaterThan(0)
      for (const option of step.options) expect(WA_FLOW[option.to], `${id} -> ${option.to}`).toBeDefined()
    }
    const reachesStart = (id, seen = new Set()) => id === 'start' || (!seen.has(id) && WA_FLOW[id].options.some((o) => reachesStart(o.to, new Set([...seen, id]))))
    for (const id of Object.keys(WA_FLOW)) expect(reachesStart(id), id).toBe(true)
    expect(waStep('nonsense')).toBe(WA_FLOW.start)
  })
})

describe('voice call', () => {
  it('builds up what was captured and done as the call goes on', () => {
    expect(callState(0)).toEqual({ lines: [], captured: [], actions: [], done: false })
    const mid = callState(4)
    expect(mid.captured).toEqual([
      ['Reason', 'Reschedule cleaning'],
      ['Caller', 'Priya Nair'],
    ])
    expect(mid.actions).toHaveLength(1)
    const end = callState(CALL.length)
    expect(end.done).toBe(true)
    expect(end.captured.map((c) => c[0])).toEqual(['Reason', 'Caller', 'Preferred time', 'New slot'])
    expect(end.actions.at(-1)).toMatch(/call summary/)
  })
})

describe('workflow', () => {
  it('scores and routes each sample lead differently', () => {
    const [big, small, mid] = LEADS.map(scoreLead)
    expect(big.tier).toBe('hot')
    expect(small.tier).toBe('nurture')
    expect(mid.tier).toBe('warm')
    expect(big.score).toBeGreaterThan(mid.score)
    expect(mid.score).toBeGreaterThan(small.score)
  })

  it('follows edges that exist on the canvas, to the end of a branch', () => {
    const byId = Object.fromEntries(FLOW_NODES.map((n) => [n.id, n]))
    for (const lead of LEADS) {
      const path = runWorkflow(lead).map((s) => s.node)
      expect(path[0]).toBe('trigger')
      for (let i = 1; i < path.length; i++) expect(byId[path[i - 1]].next, `${lead.id}: ${path[i - 1]} -> ${path[i]}`).toContain(path[i])
      expect(byId[path.at(-1)].next).toEqual([])
    }
    expect(runWorkflow(LEADS[0]).map((s) => s.node)).toContain('crm')
    expect(runWorkflow(LEADS[1]).map((s) => s.node)).toContain('sequence')
  })
})

describe('agent traces', () => {
  it('start with a plan, pair every tool call with a result and end with an answer', () => {
    for (const task of AGENT_TASKS) {
      const kinds = task.trace.map((s) => s.kind)
      expect(kinds[0], task.id).toBe('plan')
      expect(kinds.at(-1), task.id).toBe('answer')
      kinds.forEach((kind, i) => kind === 'tool' && expect(kinds[i + 1], `${task.id} step ${i}`).toBe('result'))
    }
  })
})

describe('crm pipeline', () => {
  it('moves a deal by one stage or to a named stage, and stops at the ends', () => {
    const stageOf = (deals, id) => deals.find((d) => d.id === id).stage
    expect(stageOf(moveDeal(DEALS, 2, +1), 2)).toBe('qualified')
    expect(stageOf(moveDeal(DEALS, 2, -1), 2)).toBe('new') // already first
    expect(stageOf(moveDeal(DEALS, 4, +1), 4)).toBe('won') // already last
    expect(stageOf(moveDeal(DEALS, 2, 'won'), 2)).toBe('won')
    expect(moveDeal(DEALS, 2, 'nonsense')).toEqual(DEALS)
    expect(moveDeal(DEALS, 999, +1)).toEqual(DEALS)
    expect(stageOf(DEALS, 2)).toBe('new') // the original list is untouched
  })

  it('adds a lead to the first stage and ignores an empty or invalid one', () => {
    const next = addDeal(DEALS, '  Blue Door Homes ', '250000')
    expect(next).toHaveLength(DEALS.length + 1)
    expect(next.at(-1)).toMatchObject({ id: 8, name: 'Blue Door Homes', value: 250000, stage: 'new' })
    expect(addDeal(DEALS, '', 100)).toBe(DEALS)
    expect(addDeal(DEALS, 'X', 'abc')).toBe(DEALS)
    expect(addDeal(DEALS, 'X', -5)).toBe(DEALS)
  })

  it('totals each stage and weights the forecast by its chance of closing', () => {
    const stats = pipelineStats(DEALS)
    const total = DEALS.reduce((s, d) => s + d.value, 0)
    expect(stats.byStage.map((s) => s.id)).toEqual(STAGES.map((s) => s.id))
    expect(stats.byStage.reduce((s, x) => s + x.count, 0)).toBe(DEALS.length)
    expect(stats.won).toBe(280000)
    expect(stats.open).toBe(total - 280000)
    expect(stats.forecast).toBe(Math.round(440000 * 0.1 + 2020000 * 0.35 + 1550000 * 0.65 + 280000))
    expect(stats.wonShare).toBeCloseTo(280000 / total)
    // Winning a deal moves value from open to won; the total is unchanged.
    const after = pipelineStats(moveDeal(DEALS, 3, 'won'))
    expect(after.won).toBe(280000 + 650000)
    expect(after.open + after.won).toBe(total)
    expect(after.forecast).toBeGreaterThan(stats.forecast)
    expect(pipelineStats([]).wonShare).toBe(0)
  })

  it('formats rupees in lakh and crore', () => {
    expect([inr(1500000), inr(650000), inr(40000), inr(12500000), inr(20000000), inr(500)]).toEqual(['₹15 L', '₹6.5 L', '₹40k', '₹1.3 Cr', '₹2 Cr', '₹500'])
  })
})

describe('brief email', () => {
  it('carries the chosen services and the message, safely encoded', () => {
    const link = briefMailto('hello@example.com', { name: 'Asha & Co', services: ['AI chatbots', 'Websites'], message: 'Need a bot?\nBy June.' })
    expect(link.startsWith('mailto:hello@example.com?subject=')).toBe(true)
    const params = new URLSearchParams(link.split('?')[1])
    expect(params.get('subject')).toBe('Project enquiry — Asha & Co')
    expect(params.get('body')).toContain("I'm interested in: AI chatbots, Websites")
    expect(params.get('body')).toContain('Need a bot?\nBy June.')
  })

  it('still makes a sensible email from an empty form', () => {
    const params = new URLSearchParams(briefMailto('a@b.co', { name: '', services: [], message: '' }).split('?')[1])
    expect(params.get('subject')).toBe('Project enquiry')
    expect(params.get('body')).toContain('Not sure yet')
  })
})

describe('services', () => {
  it('have unique ids and point at demos that exist', () => {
    const labTabs = ['chatbot', 'whatsapp', 'voice', 'workflow', 'agent', 'crm']
    expect(new Set(SERVICES.map((s) => s.id)).size).toBe(SERVICES.length)
    for (const s of SERVICES) {
      expect(s.points.length, s.id).toBeGreaterThanOrEqual(3)
      expect([...labTabs, 'dashboards', null], s.id).toContain(s.demo)
    }
  })
})
