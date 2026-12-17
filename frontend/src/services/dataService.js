import { useEffect, useState } from 'react'
import { API_BASE_URL } from './api.js'

const SLOW = 'The analysis server took too long to respond. It may be waking up — please try again in a moment.'
const OFFLINE = 'Could not reach the analysis server. Check your connection and try again.'

// `reference` is the id the server logged an unexpected failure under; it is
// shown so the visitor can quote it when reporting the problem.
function httpError(status, { detail, reference } = {}) {
  const message = detail || `Request failed with ${status}`
  const error = new Error(reference ? `${message} (Reference: ${reference})` : message)
  error.status = status
  return error
}

async function request(path, { method = 'GET', body, timeoutMs, blob = false }) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeoutMs)
  try {
    const res = await fetch(`${API_BASE_URL}${path}`, { method, body, signal: controller.signal })
    if (!res.ok) {
      const data = await res.json().catch(() => ({}))
      throw httpError(res.status, data)
    }
    if (blob) {
      const data = await res.blob()
      // A re-uploaded file comes back with a new dataset id in a header.
      const id = res.headers.get('X-Dataset-Id')
      if (id) data.datasetId = id
      return data
    }
    return await res.json().catch(() => ({}))
  } catch (err) {
    if (err.name === 'AbortError') throw new Error(SLOW)
    if (err instanceof TypeError) throw new Error(OFFLINE)
    throw err
  } finally {
    clearTimeout(timer)
  }
}

// fetch() can't report upload progress, and a 25 MB spreadsheet on a slow
// connection needs it - so uploads go through XMLHttpRequest.
function upload(path, body, { timeoutMs, onProgress }) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE_URL}${path}`)
    xhr.responseType = 'json'
    xhr.timeout = timeoutMs
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress?.(e.loaded / e.total)
    xhr.upload.onload = () => onProgress?.(1)
    xhr.onload = () => {
      const data = xhr.response ?? {}
      if (xhr.status >= 200 && xhr.status < 300) resolve(data)
      else reject(httpError(xhr.status, data))
    }
    xhr.ontimeout = () => reject(new Error(SLOW))
    xhr.onerror = () => reject(new Error(OFFLINE))
    xhr.send(body)
  })
}

// `source` names the dataset a request is about:
//   { useSample: true, sampleId }       a bundled demo
//   { file, datasetId?, sheet? }        an upload
//   { datasetId, sheet? }               an upload resumed after a page reload:
//                                       the browser no longer has the file
// plus an optional `cleaning` map of { stepId: boolean } overrides.
//
// An upload is parsed once; the server answers with a `datasetId` that every
// later request (cleaning toggles, questions, export) sends instead of the
// file. The server keeps the upload for a limited time (see the backend's
// dataset store), so when it answers 410 Gone we transparently fall back to
// sending the file again.
// The newest dataset id the server gave for each uploaded File. The id in
// `source` is the one /analyze returned; if it expires, the next request
// re-uploads the file and the server hands back a new id, remembered here so
// later requests don't re-upload again.
const latestIds = new WeakMap()
const idFor = (source) => (source.file && latestIds.get(source.file)) || source.datasetId

// The upload on screen, remembered for this tab only, so a reload can ask the
// server for it again by id. Only the id and how it was prepared are kept -
// never the data. Storage can be blocked; then a reload simply starts over.
const SESSION_KEY = 'orbit.dataset'
export function savedSession() {
  try {
    const saved = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null')
    return saved?.datasetId ? saved : null
  } catch {
    return null
  }
}
export function saveSession(session) {
  try {
    if (session?.datasetId) sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
    else sessionStorage.removeItem(SESSION_KEY)
  } catch {
    /* storage blocked */
  }
}

function formFor(source, useId) {
  const form = new FormData()
  if (source.useSample) {
    form.append('use_sample', 'true')
    if (source.sampleId) form.append('sample_id', source.sampleId)
  } else if (useId) {
    form.append('dataset_id', idFor(source))
  } else if (source.file) {
    form.append('file', source.file)
  }
  if (source.sheet) form.append('sheet', source.sheet)
  if (source.cleaning && Object.keys(source.cleaning).length) form.append('cleaning', JSON.stringify(source.cleaning))
  return form
}

async function withDataset(source, send) {
  const canUseId = !source.useSample && Boolean(idFor(source))
  if (canUseId) {
    try {
      return await send(formFor(source, true), false)
    } catch (err) {
      if (err.status !== 410 || !source.file) throw err
    }
  }
  const result = await send(formFor(source, false), !source.useSample)
  const newId = result?.dataset_id ?? result?.datasetId
  if (source.file && newId) {
    latestIds.set(source.file, newId)
    // The file was sent again mid-session: a reload must use the new id.
    const saved = savedSession()
    if (saved && saved.datasetId !== newId) saveSession({ ...saved, datasetId: newId })
  }
  return result
}

// Deletes the upload from the server now, instead of leaving it to expire.
// The id travels in the request body, never in the URL.
export async function forgetDataset(source) {
  const id = source && !source.useSample ? idFor(source) : null
  if (!id) return
  const body = new FormData()
  body.append('dataset_id', id)
  await request('/data/forget', { method: 'POST', body, timeoutMs: 30_000 })
  if (source.file) latestIds.delete(source.file)
}

// Generous timeouts: the free-tier backend can need ~a minute to wake from
// sleep, and a large upload takes a while on a slow connection.
export function analyzeDataset(source, { onProgress } = {}) {
  return withDataset(source, (body, sendsFile) =>
    sendsFile ? upload('/data/analyze', body, { timeoutMs: 240_000, onProgress }) : request('/data/analyze', { method: 'POST', body, timeoutMs: 90_000 }),
  )
}

export function askQuestion({ question, ...source }) {
  return withDataset(source, (body, sendsFile) => {
    body.append('question', question)
    return request('/data/ask', { method: 'POST', body, timeoutMs: sendsFile ? 120_000 : 45_000 })
  })
}

// The whole cleaned dataset as a CSV blob (every row, not the dashboard sample).
export function exportCleaned(source) {
  return withDataset(source, (body, sendsFile) => request('/data/export', { method: 'POST', body, timeoutMs: sendsFile ? 240_000 : 120_000, blob: true }))
}

// Model arena: status + leaderboard, a blind two-model comparison, and a vote.
export function getArena() {
  return request('/arena', { timeoutMs: 60_000 })
}

export function arenaBattle({ question, ...source }) {
  return withDataset(source, (body, sendsFile) => {
    body.append('question', question)
    return request('/arena/battle', { method: 'POST', body, timeoutMs: sendsFile ? 150_000 : 75_000 })
  })
}

export function arenaVote(battleId, choice) {
  const body = new FormData()
  body.append('battle_id', battleId)
  body.append('choice', choice)
  return request('/arena/vote', { method: 'POST', body, timeoutMs: 30_000 })
}

// Fire-and-forget ping used on the landing page so a sleeping free-tier
// backend starts waking up before the visitor clicks a demo.
export function wakeBackend() {
  request('/data/samples', { timeoutMs: 60_000 }).catch(() => {})
}

// What the server accepts. Fetched once; these defaults stand in until it
// answers (and if it never does - the server enforces the real limit anyway).
const DEFAULT_LIMITS = { max_upload_mb: 25, max_rows: 300_000, max_dashboard_rows: 60_000 }
let limitsPromise = null
export function getLimits() {
  limitsPromise ??= request('/data/limits', { timeoutMs: 60_000 })
    .then((l) => ({ ...DEFAULT_LIMITS, ...l }))
    .catch(() => {
      limitsPromise = null
      return DEFAULT_LIMITS
    })
  return limitsPromise
}

export function useLimits() {
  const [limits, setLimits] = useState(DEFAULT_LIMITS)
  useEffect(() => {
    let live = true
    getLimits().then((l) => live && setLimits(l))
    return () => {
      live = false
    }
  }, [])
  return limits
}
