// @vitest-environment jsdom
//
// Mounts the real landing page (with the navbar and footer around it) and
// uses it the way a visitor would: picks services, opens every demo and
// clicks through each one, fills in the brief.
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MotionGlobalConfig } from 'framer-motion'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// The first test mounts the whole page cold (every module transformed on
// first import), which can pass Vitest's 5 s default on a slow machine.
vi.setConfig({ testTimeout: 30_000 })
import Footer from '../components/layout/Footer.jsx'
import Navbar from '../components/layout/Navbar.jsx'
import { LAB, SERVICES } from '../config/services.js'
import { CALL } from '../lib/lab.js'
import { DatasetProvider } from '../state/DatasetContext.jsx'
import Home from './Home.jsx'

// Animations finish at once, so the tests see where things end up.
MotionGlobalConfig.skipAnimations = true

class InstantObserver {
  constructor(callback) {
    this.callback = callback
  }
  observe(target) {
    // Everything counts as on screen.
    this.callback([{ target, isIntersecting: true, intersectionRatio: 1 }], this)
  }
  unobserve() {}
  disconnect() {}
}

// Not in jsdom; every browser the site supports has it.
class InstantResizeObserver {
  constructor(callback) {
    this.callback = callback
  }
  observe(target) {
    this.callback([{ target }], this)
  }
  unobserve() {}
  disconnect() {}
}

let errors
beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('IntersectionObserver', InstantObserver)
  vi.stubGlobal('ResizeObserver', InstantResizeObserver)
  vi.stubGlobal('matchMedia', (query) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} }))
  vi.stubGlobal('fetch', () => Promise.resolve({ ok: true, json: async () => ({}), headers: { get: () => null } }))
  window.scrollTo = vi.fn()
  errors = vi.spyOn(console, 'error').mockImplementation(() => {})
})

afterEach(() => {
  cleanup()
  // React reports render and key problems through console.error.
  expect(errors.mock.calls.map((c) => String(c[0]))).toEqual([])
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

const tick = (ms) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)))

async function mount() {
  render(
    <MemoryRouter>
      <DatasetProvider>
        <Navbar />
        <Home />
        <Footer />
      </DatasetProvider>
    </MemoryRouter>,
  )
  await tick(50)
}

const section = (id) => within(document.getElementById(id))

async function openDemo(label) {
  fireEvent.click(section('lab').getByRole('tab', { name: label }))
  await tick(50)
  return within(document.getElementById('lab-panel'))
}

describe('landing page', () => {
  it('renders every section, and every in-page link points at one', async () => {
    await mount()
    expect(screen.getByRole('heading', { level: 1 }).getAttribute('aria-label')).toMatch(/^Orbit builds AI agents, chatbots/)
    for (const id of ['services', 'lab', 'demos', 'upload', 'capabilities', 'process', 'stack', 'work', 'faq', 'contact']) expect(document.getElementById(id), id).not.toBeNull()

    const targets = [...document.querySelectorAll('a[href^="/#"]')].map((a) => a.getAttribute('href').slice(2))
    expect(targets.length).toBeGreaterThan(10)
    for (const id of new Set(targets)) expect(document.getElementById(id), `link to #${id}`).not.toBeNull()

    // All eleven services are offered, and all six dashboards.
    for (const s of SERVICES) expect(section('services').getByRole('button', { name: s.short })).toBeTruthy()
    expect(document.querySelectorAll('a[href^="/dashboard?demo="]').length).toBeGreaterThanOrEqual(6)
  })

  it('menu button: opens the section links, closes on a pick and on Escape', async () => {
    await mount()
    const button = screen.getByRole('button', { name: 'Open menu' })
    expect(button.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(button)
    await tick(50)
    const menu = screen.getByRole('navigation', { name: 'Sections' })
    const links = within(menu).getAllByRole('link')
    expect(links.map((a) => a.getAttribute('href'))).toEqual(['/#services', '/#lab', '/#demos', '/#process', '/#work', '/#faq'])
    fireEvent.click(within(menu).getByRole('link', { name: 'Live demos' }))
    await tick(400)
    expect(screen.queryByRole('navigation', { name: 'Sections' })).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'Open menu' }))
    await tick(50)
    expect(screen.getByRole('button', { name: 'Close menu' }).getAttribute('aria-expanded')).toBe('true')
    fireEvent.keyDown(window, { key: 'Escape' })
    await tick(400)
    expect(screen.queryByRole('navigation', { name: 'Sections' })).toBeNull()
  })

  it('walks through the services by itself until one is picked', async () => {
    await mount()
    const services = section('services')
    expect(services.getByRole('heading', { level: 3 }).textContent).toBe(SERVICES[0].title)
    await tick(4300)
    expect(services.getByRole('heading', { level: 3 }).textContent).toBe(SERVICES[1].title)

    fireEvent.click(services.getByRole('button', { name: 'CRM tools' }))
    await tick(50)
    expect(services.getByRole('heading', { level: 3 }).textContent).toBe('CRM & internal tools')
    await tick(9000)
    expect(services.getByRole('heading', { level: 3 }).textContent).toBe('CRM & internal tools')
    // The orbit and the chip row are two views of the same selection.
    expect(services.getByRole('button', { name: 'CRM & internal tools' }).getAttribute('aria-pressed')).toBe('true')
  })

  it('opens a service’s demo, and starts a brief for it', async () => {
    await mount()
    const services = section('services')
    fireEvent.click(services.getByRole('button', { name: 'AI voice agents & telephony' }))
    await tick(50)
    fireEvent.click(services.getByRole('button', { name: /Try the live demo/ }))
    await tick(50)
    expect(section('lab').getByRole('tab', { name: 'Voice agent' }).getAttribute('aria-selected')).toBe('true')
    expect(window.scrollTo).toHaveBeenCalled()

    fireEvent.click(services.getByRole('button', { name: /Discuss this service/ }))
    await tick(50)
    const contact = section('contact')
    expect(contact.getByRole('button', { name: 'Voice agents' }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(contact.getByRole('button', { name: 'Websites' }))
    fireEvent.change(contact.getByLabelText('Your name or company'), { target: { value: 'Asha' } })
    fireEvent.change(contact.getByLabelText('What would you like built?'), { target: { value: 'A booking line.' } })
    const href = contact.getByRole('link', { name: /Send the brief by email/ }).getAttribute('href')
    const body = new URLSearchParams(href.split('?')[1]).get('body')
    expect(href.startsWith('mailto:')).toBe(true)
    expect(body).toContain("I'm interested in: Voice agents, Websites")
    expect(body).toContain('A booking line.')
  })

  it('“Build this for my business” ticks the service the open demo stands for', async () => {
    await mount()
    await openDemo('CRM pipeline')
    fireEvent.click(section('lab').getByRole('button', { name: /Build this for my business/ }))
    await tick(50)
    expect(section('contact').getByRole('button', { name: 'CRM tools' }).getAttribute('aria-pressed')).toBe('true')
  })
})

describe('demo lab', () => {
  it('has a working demo behind every tab', async () => {
    await mount()
    const marker = { chatbot: 'Juniper Home assistant', whatsapp: 'Greenleaf Clinic', voice: 'Northgate Dental — AI receptionist', workflow: 'Send a lead through', agent: 'Give the agent a task', crm: 'Open pipeline' }
    for (const tab of LAB) {
      const panel = await openDemo(tab.label)
      expect(panel.getByText(marker[tab.id]), tab.id).toBeTruthy()
    }
  })

  it('chatbot: answers a suggestion, a typed question, and hands over', async () => {
    await mount()
    const panel = await openDemo('AI chatbot')
    fireEvent.click(panel.getByRole('button', { name: 'Track order 4821' }))
    expect(panel.getByRole('status', { name: 'Typing' })).toBeTruthy()
    await tick(800)
    expect(panel.getByText(/Oak dining table/)).toBeTruthy()
    expect(panel.getByText('Source · Order system')).toBeTruthy()

    fireEvent.change(panel.getByLabelText('Message the assistant'), { target: { value: 'can I talk to a human' } })
    fireEvent.click(panel.getByRole('button', { name: 'Send' }))
    await tick(800)
    expect(panel.getByText(/Handed to a person/)).toBeTruthy()

    fireEvent.click(panel.getByRole('button', { name: 'Restart' }))
    expect(panel.queryByText(/Oak dining table/)).toBeNull()
  })

  it('whatsapp: books an appointment and logs what was done', async () => {
    await mount()
    const panel = await openDemo('WhatsApp automation')
    for (const label of ['Book an appointment', 'Dr. Mehta — General', '10:30 am']) {
      fireEvent.click(panel.getByRole('button', { name: label }))
      await tick(900)
    }
    expect(panel.getByText(/Booked for tomorrow/)).toBeTruthy()
    expect(panel.getByText('Created the appointment in the calendar')).toBeTruthy()
    fireEvent.click(panel.getByRole('button', { name: 'Back to menu' }))
    await tick(900)
    expect(panel.getByRole('button', { name: 'My test report' })).toBeTruthy()
  })

  it('voice: plays the call to the end, capturing details on the way', async () => {
    await mount()
    const panel = await openDemo('Voice agent')
    expect(panel.queryByText('Priya Nair')).toBeNull()
    for (let i = 0; i < CALL.length + 2; i++) await tick(3300)
    expect(panel.getByText('You are welcome. Goodbye!')).toBeTruthy()
    expect(panel.getByText('Call ended')).toBeTruthy()
    expect(panel.getByText('Priya Nair')).toBeTruthy()
    expect(panel.getByText('Tue 4:15 pm')).toBeTruthy()
    expect(panel.getByText('Sent the confirmation SMS')).toBeTruthy()

    fireEvent.click(panel.getByRole('button', { name: 'Replay' }))
    await tick(50)
    expect(panel.queryByText('Call ended')).toBeNull()
  })

  it('workflow: routes different leads down different branches', async () => {
    await mount()
    const panel = await openDemo('Workflow automation')
    for (let i = 0; i < 7; i++) await tick(1000)
    expect(panel.getByText(/Score \d+\/100 → hot/)).toBeTruthy()
    expect(panel.getByText(/Sales pinged: call within the hour/)).toBeTruthy()

    fireEvent.click(panel.getByRole('button', { name: 'Dsouza Bakes' }))
    for (let i = 0; i < 7; i++) await tick(1000)
    expect(panel.getByText(/→ nurture/)).toBeTruthy()
    expect(panel.getByText('Added to the 4-email introduction sequence')).toBeTruthy()
    expect(panel.queryByText(/Sales pinged/)).toBeNull()
  })

  it('agent: shows the plan, the tool calls and the answer', async () => {
    await mount()
    const panel = await openDemo('AI agent')
    for (let i = 0; i < 10; i++) await tick(1300)
    expect(panel.getByText(/^Compare West with the month before/)).toBeTruthy()
    expect(panel.getByText("query_sales(region='West', months=2)")).toBeTruthy()
    expect(panel.getByText(/Worth a call to both/)).toBeTruthy()

    fireEvent.click(panel.getByRole('button', { name: /Chase the invoices/ }))
    for (let i = 0; i < 10; i++) await tick(1300)
    expect(panel.getByText(/nothing has been sent/)).toBeTruthy()
    expect(panel.queryByText(/Worth a call to both/)).toBeNull()
  })

  it('crm: moving and adding deals updates the totals', async () => {
    await mount()
    const panel = await openDemo('CRM pipeline')
    expect(panel.getByText('₹40.1 L')).toBeTruthy() // open pipeline
    expect(panel.getByText('₹20.4 L')).toBeTruthy() // weighted forecast

    fireEvent.click(panel.getByRole('button', { name: 'Move Kiran Textiles forward a stage' }))
    await tick(50)
    expect(panel.getByText('₹21.4 L')).toBeTruthy()

    fireEvent.change(panel.getByLabelText('Company name'), { target: { value: 'Blue Door Homes' } })
    fireEvent.change(panel.getByLabelText('Deal value in rupees'), { target: { value: '5,00,000' } })
    fireEvent.click(panel.getByRole('button', { name: /Add lead/ }))
    await tick(50)
    expect(panel.getByText('Blue Door Homes')).toBeTruthy()
    expect(panel.getByText('₹45.1 L')).toBeTruthy()

    fireEvent.click(panel.getByRole('button', { name: 'Reset' }))
    await tick(50)
    expect(panel.queryByText('Blue Door Homes')).toBeNull()
    expect(panel.getByText('₹40.1 L')).toBeTruthy()
  })
})
