import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { analyzeDataset, forgetDataset, savedSession, saveSession } from '../services/dataService.js'
import { buildCube } from '../lib/cube.js'

const DatasetContext = createContext(null)

const EMPTY = { status: 'idle', analysis: null, cube: null, source: null, label: '', error: '', progress: null, refreshing: false, refreshError: '' }

const fileKey = (s) => (s.file ? `f:${s.file.name}:${s.file.size}:${s.file.lastModified}` : `id:${s.datasetId}`)
const sourceKey = (s) => `${s.useSample ? `s:${s.sampleId}` : fileKey(s)}|${s.sheet ?? ''}|${JSON.stringify(s.cleaning ?? {})}`

// Holds the one dataset the visitor is currently looking at - whether it is
// a bundled demo or a file they uploaded - plus the in-browser cube built
// from it, and the options (cleaning steps, sheet) it was analysed with.
export function DatasetProvider({ children }) {
  const [state, setState] = useState(EMPTY)
  const requestId = useRef(0)
  const inflight = useRef(null)
  const current = useRef(EMPTY)
  useEffect(() => {
    current.current = state
  }, [state])

  // `keep` re-analyses the dataset already on screen (a cleaning step was
  // toggled, another sheet picked): the dashboard stays up while it runs and
  // survives a failure.
  const load = useCallback((source, label, { keep = false } = {}) => {
    // A second request for the very same thing while one is running (React
    // StrictMode's double effect, a double click) shares the first.
    const key = sourceKey(source)
    if (inflight.current?.key === key) return inflight.current.promise

    const id = ++requestId.current
    const onProgress = (fraction) => id === requestId.current && setState((s) => (s.progress === fraction ? s : { ...s, progress: fraction }))
    if (keep) setState((s) => ({ ...s, refreshing: true, refreshError: '' }))
    else setState({ ...EMPTY, status: 'loading', label, source })

    const promise = (async () => {
      try {
        const analysis = await analyzeDataset(source, { onProgress: keep ? undefined : onProgress })
        if (id !== requestId.current) return null
        if (!analysis?.dataset) {
          throw new Error('The analysis server is being updated. Please try again in a minute.')
        }
        const cube = buildCube(analysis.dataset)
        // Remember the server's handle so follow-ups skip the upload, and
        // which sheet was actually read.
        const next = source.useSample ? source : { ...source, datasetId: analysis.dataset_id ?? null, sheet: analysis.ingest?.sheet ?? source.sheet }
        setState({ ...EMPTY, status: 'ready', analysis, cube, source: next, label: analysis.dataset_name })
        // What a reload needs to get this dashboard back (uploads only: a
        // demo is already named by the URL).
        saveSession(next.useSample ? null : { datasetId: next.datasetId, name: analysis.dataset_name, sheet: next.sheet ?? null, cleaning: next.cleaning ?? null })
        return analysis
      } catch (err) {
        if (id !== requestId.current) return null
        if (!keep && err.status === 410 && !source.useSample && !source.file) {
          // A resumed upload the server no longer has, and no file here to
          // send again: start over at the upload box.
          saveSession(null)
          setState(EMPTY)
          return null
        }
        const message = err.message || 'Something went wrong. Please try again.'
        if (keep) setState((s) => ({ ...s, refreshing: false, refreshError: message }))
        else setState({ ...EMPTY, status: 'error', label, source, error: message })
        return null
      } finally {
        if (inflight.current?.key === key) inflight.current = null
      }
    })()
    inflight.current = { key, promise }
    return promise
  }, [])

  const loadSample = useCallback((sampleId, label) => load({ useSample: true, sampleId }, label ?? sampleId), [load])
  const loadFile = useCallback((file) => load({ file }, file.name), [load])

  // After a page reload the file is gone from the browser, but the server
  // still holds the upload under its id: open it from there.
  const resume = useCallback(() => {
    const saved = savedSession()
    if (!saved) return null
    const source = { datasetId: saved.datasetId }
    if (saved.sheet) source.sheet = saved.sheet
    if (saved.cleaning) source.cleaning = saved.cleaning
    return load(source, saved.name ?? 'Your file')
  }, [load])

  // Change how the current dataset is prepared: { cleaning: { stepId: bool } }
  // and/or { sheet }.
  const updateOptions = useCallback(
    ({ cleaning, sheet }) => {
      const { source, label, status } = current.current
      if (!source || status !== 'ready') return null
      const next = { ...source }
      if (cleaning) next.cleaning = { ...source.cleaning, ...cleaning }
      if (sheet && sheet !== source.sheet) {
        next.sheet = sheet
        next.datasetId = null // the server keeps one parsed sheet, not the workbook
      }
      return load(next, label, { keep: true })
    },
    [load],
  )

  const reset = useCallback(() => {
    requestId.current++
    inflight.current = null
    saveSession(null)
    setState(EMPTY)
  }, [])

  // Delete the upload from the server, then start over. Throws if the server
  // could not be reached: the file is then still there, and the dashboard
  // stays open so the visitor can try again.
  const forget = useCallback(async () => {
    await forgetDataset(current.current.source)
    reset()
  }, [reset])

  const value = useMemo(() => ({ ...state, loadSample, loadFile, resume, updateOptions, reset, forget }), [state, loadSample, loadFile, resume, updateOptions, reset, forget])
  return <DatasetContext.Provider value={value}>{children}</DatasetContext.Provider>
}

export const useDataset = () => useContext(DatasetContext)
