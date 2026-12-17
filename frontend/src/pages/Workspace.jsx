import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { LayoutGroup, motion } from 'framer-motion'
import OrbitMark from '../motion/OrbitMark.jsx'
import { EASE_OUT, SPRING_SOFT } from '../motion/tokens.js'
import { AlertTriangle, Check, Layers, LayoutDashboard, LineChart, Loader2, Sparkles, Swords, Table2, ShieldCheck, Trash2, Upload } from 'lucide-react'
import Logo from '../components/layout/Logo.jsx'
import ThemeToggle from '../components/layout/ThemeToggle.jsx'
import Button from '../components/ui/Button.jsx'
import { Select } from '../components/ui/primitives.jsx'
import FilterBar from '../components/workspace/FilterBar.jsx'
import Overview from '../components/workspace/Overview.jsx'
import { QualityTab } from '../components/workspace/Quality.jsx'
import { ArenaTab } from '../components/workspace/Arena.jsx'
import { AskTab, BreakdownTab, DataTab, TrendsTab, suggestedQuestions } from '../components/workspace/Tabs.jsx'
import { DEMOS, demoById } from '../config/demos.js'
import { defaultRange, findMeasure, makeMask, pickPrimary, realMeasures, rowsIn } from '../lib/cube.js'
import { fmtInt } from '../lib/fmt.js'
import { useDataset } from '../state/DatasetContext.jsx'
import { savedSession } from '../services/dataService.js'

const TABS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'trends', label: 'Trends', icon: LineChart },
  { id: 'breakdown', label: 'Breakdown', icon: Layers },
  { id: 'data', label: 'Data', icon: Table2 },
  { id: 'quality', label: 'Quality', icon: ShieldCheck },
  { id: 'ask', label: 'Ask AI', icon: Sparkles },
  { id: 'arena', label: 'Arena', icon: Swords },
]

const STEPS = ['Uploading your file…', 'Reading the dataset…', 'Detecting columns…', 'Building the dashboard…']

// `progress` is the real upload fraction (null for demos, which upload
// nothing). The first step follows it; the rest advance on a timer because
// the server reports no progress while it works.
function LoadingScreen({ label, progress }) {
  const uploading = progress != null && progress < 1
  const [ticks, setStep] = useState(0)
  const step = uploading ? 0 : Math.max(ticks, progress != null ? 1 : 0)
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const t = setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 900)
    const s = setTimeout(() => setSlow(true), 7000)
    return () => {
      clearInterval(t)
      clearTimeout(s)
    }
  }, [])
  return (
    <div className="flex min-h-[calc(100svh-3.5rem)] items-center justify-center px-6">
      <div className="w-full max-w-md rounded-3xl border border-line bg-card p-8 text-center shadow-card-lg" role="status" aria-live="polite">
        <span className="mx-auto flex h-16 w-16 items-center justify-center">
          <OrbitMark size={64} mode="loop" />
        </span>
        <p className="mt-3 text-[17px] font-semibold text-ink">Building the dashboard</p>
        <p className="mt-1 truncate text-[13px] text-ink-faint">{label}</p>
        <ul className="mx-auto mt-6 flex max-w-[260px] flex-col gap-2.5 text-left">
          {STEPS.map((s, i) => (
            <li key={s} className={`flex items-center gap-2.5 text-[13.5px] transition-opacity ${i <= step ? 'opacity-100' : 'opacity-30'}`}>
              {i < step ? <Check size={15} className="text-positive" aria-hidden="true" /> : i === step ? <Loader2 size={15} className="animate-spin text-accent" aria-hidden="true" /> : <span className="h-[15px] w-[15px]" />}
              <span className={i === step ? 'text-ink' : 'text-ink-soft'}>
                {s}
                {i === 0 && uploading && <span className="tabular text-ink-faint"> {Math.round(progress * 100)}%</span>}
              </span>
            </li>
          ))}
        </ul>
        {slow && <p className="mt-6 rounded-xl bg-card-alt px-4 py-3 text-[12.5px] leading-relaxed text-ink-soft">The free analysis server was asleep and is waking up. This can take up to a minute the first time.</p>}
      </div>
    </div>
  )
}

function ErrorScreen({ message, onRetry }) {
  return (
    <div className="flex min-h-[calc(100svh-3.5rem)] items-center justify-center px-6">
      <div className="w-full max-w-md rounded-3xl border border-line bg-card p-8 text-center shadow-card-lg" role="alert">
        <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-negative/10 text-negative">
          <AlertTriangle size={22} aria-hidden="true" />
        </span>
        <p className="mt-4 text-[17px] font-semibold text-ink">We couldn’t build that dashboard</p>
        <p className="mt-2 text-[13.5px] leading-relaxed text-ink-soft">{message}</p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          {onRetry && <Button onClick={onRetry}>Try again</Button>}
          <Button to="/#upload" variant="secondary">
            Back to upload
          </Button>
        </div>
      </div>
    </div>
  )
}

// Deletes the visitor's upload from the server. Shown for uploads only - a
// demo is not theirs to remove.
function RemoveFile({ onForget }) {
  const [state, setState] = useState('idle') // idle | busy | failed
  const remove = async () => {
    if (!window.confirm('Remove this file from the server? The dashboard will close; you can upload the file again at any time.')) return
    setState('busy')
    try {
      await onForget()
    } catch {
      setState('failed')
    }
  }
  return (
    <Button size="sm" variant="secondary" onClick={remove} disabled={state === 'busy'} title={state === 'failed' ? 'Could not reach the server — the file has not been removed. Try again.' : 'Delete this file from the server now'}>
      {state === 'busy' ? <Loader2 size={14} className="animate-spin" aria-hidden="true" /> : <Trash2 size={14} className={state === 'failed' ? 'text-negative' : undefined} aria-hidden="true" />}
      <span className="hidden lg:inline">{state === 'failed' ? 'Retry remove' : 'Remove file'}</span>
      <span className="sr-only lg:hidden">Remove file</span>
    </Button>
  )
}

function TopBar({ label, onFile, demoId, onDemo, cube, onForget }) {
  const inputRef = useRef(null)
  return (
    <motion.header className="glass fixed inset-x-0 top-0 z-50 h-14 border-b border-line" initial={{ y: '-100%' }} animate={{ y: 0 }} transition={{ duration: 0.7, ease: EASE_OUT }}>
      <div className="mx-auto flex h-full max-w-[1600px] items-center gap-3 px-4 sm:px-6">
        <Link to="/" aria-label="Orbit home" className="shrink-0">
          <Logo />
        </Link>
        <span className="hidden h-5 w-px bg-line sm:block" aria-hidden="true" />
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="eyebrow hidden sm:inline">Dataset</span>
          <span className="min-w-0 truncate rounded-full border border-line bg-card px-3 py-1 text-[12.5px] font-medium text-ink" title={label}>
            {label}
          </span>
          {cube && (
            <span className="hidden text-[12px] text-ink-faint tabular md:inline">
              {fmtInt(cube.totalRows)} rows · {cube.columns.length} columns
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <div className="hidden sm:block">
            <Select label="Switch demo" value={demoId ?? ''} onChange={onDemo} options={[...(demoId ? [] : [{ value: '', label: 'Your file' }]), ...DEMOS.map((d) => ({ value: d.id, label: d.title }))]} />
          </div>
          <input ref={inputRef} type="file" accept=".csv,.xlsx,.xls" className="sr-only" onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} />
          <Button size="sm" variant="secondary" onClick={() => inputRef.current?.click()}>
            <Upload size={14} aria-hidden="true" /> <span className="hidden sm:inline">Upload</span>
          </Button>
          {onForget && <RemoveFile onForget={onForget} />}
          <ThemeToggle />
        </div>
      </div>
    </motion.header>
  )
}

function Dashboard({ analysis, cube, source, label, demoId, onFile, onDemo, onForget, onOptions, refreshing, refreshError }) {
  const primary = useMemo(() => pickPrimary(cube), [cube])
  const measures = useMemo(() => realMeasures(cube), [cube])
  const [filters, setFilters] = useState(() => ({ range: defaultRange(cube), dims: {} }))
  const [tab, setTab] = useState('overview')
  const [measureName, setMeasureName] = useState(primary.name)
  // Re-analysing (a cleaning step toggled, another sheet) swaps the cube
  // under a dashboard that stays mounted. Filters hold row codes from the
  // old cube, so they start over.
  const [seenCube, setSeenCube] = useState(cube)
  if (seenCube !== cube) {
    setSeenCube(cube)
    setFilters({ range: defaultRange(cube), dims: {} })
    if (!cube.measures.some((m) => m.name === measureName)) setMeasureName(primary.name)
  }
  const openIssues = analysis.health.issues_open ?? 0
  const ingest = analysis.ingest
  const [userGrain, setUserGrain] = useState(null)
  const measure = findMeasure(cube, measureName)
  const rowCount = useMemo(() => (seenCube === cube ? rowsIn(cube, makeMask(cube, filters)) : cube.totalRows), [cube, filters, seenCube])

  const toggleDim = useCallback((dimName, code) => {
    setFilters((f) => {
      const next = new Set(f.dims[dimName] ?? [])
      if (next.has(code)) next.delete(code)
      else next.add(code)
      const dims = { ...f.dims }
      if (next.size) dims[dimName] = next
      else delete dims[dimName]
      return { ...f, dims }
    })
  }, [])

  useEffect(() => {
    document.title = `${label} — Orbit`
    return () => {
      document.title = 'Orbit — AI Agents, Automation, Websites & Data'
    }
  }, [label])

  const common = { cube, filters, measure, setMeasure: setMeasureName }

  return (
    <>
      <TopBar label={label} cube={cube} demoId={demoId} onDemo={onDemo} onFile={onFile} onForget={source?.useSample ? null : onForget} />
      <div className="pt-14">
        <FilterBar cube={cube} filters={filters} onChange={setFilters} rowCount={rowCount} />
        <div className="mx-auto flex max-w-[1600px] flex-col gap-0 md:flex-row">
          <nav aria-label="Dashboard sections" className="no-scrollbar sticky top-14 z-20 flex gap-1 overflow-x-auto border-b border-line bg-paper px-4 py-2 md:top-[calc(3.5rem+var(--filter-h,3.4rem)+0.5rem)] md:h-fit md:w-52 md:shrink-0 md:flex-col md:self-start md:border-b-0 md:bg-transparent md:px-4 md:py-5 sm:px-6">
            <LayoutGroup id="workspace-tabs">
              {TABS.map((t) => {
                const active = tab === t.id
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTab(t.id)}
                    aria-current={active ? 'page' : undefined}
                    className={`relative flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2 text-[13.5px] font-medium transition-colors duration-300 ${active ? 'text-paper' : 'text-ink-soft hover:bg-card hover:text-ink'}`}
                  >
                    {active && <motion.span layoutId="tab-pill" className="absolute inset-0 rounded-xl bg-ink" transition={SPRING_SOFT} />}
                    <t.icon size={16} aria-hidden="true" className="relative" />
                    <span className="relative">{t.label}</span>
                    {t.id === 'quality' && openIssues > 0 && (
                      <span className={`relative ml-auto rounded-full px-1.5 text-[11px] font-semibold tabular ${active ? 'bg-paper/20 text-paper' : 'bg-card-alt text-ink-soft'}`} title={`${openIssues} open data quality issues`}>
                        {openIssues}
                      </span>
                    )}
                  </button>
                )
              })}
            </LayoutGroup>
            <div className="mt-6 hidden rounded-xl border border-line bg-card p-3 text-[12px] leading-relaxed text-ink-faint md:block">
              <p className="font-medium text-ink">Tip</p>
              <p className="mt-1">Click any bar, slice or KPI to filter the whole dashboard. Switch the measure from the KPI cards.</p>
            </div>
          </nav>
          <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 md:pl-2">
            {ingest?.truncated && tab !== 'quality' && (
              <p className="mb-4 flex items-start gap-2 rounded-xl border border-line bg-card px-3.5 py-2.5 text-[13px] leading-snug text-ink" role="alert">
                <AlertTriangle size={15} className="mt-0.5 shrink-0 text-negative" aria-hidden="true" />
                <span>
                  This file is larger than the analysis limit: only the first {fmtInt(ingest.rows_read)} of {ingest.rows_in_file_exact ? '' : 'about '}
                  {fmtInt(ingest.rows_in_file)} rows are included, so totals understate the full file.{' '}
                  <button type="button" onClick={() => setTab('quality')} className="font-medium text-accent-dark hover:underline">
                    Details
                  </button>
                </span>
              </p>
            )}
            <motion.div key={tab} initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease: EASE_OUT }}>
            {tab === 'overview' && <Overview cube={cube} analysis={analysis} filters={filters} measure={measure} primary={primary} measures={measures} setMeasure={setMeasureName} userGrain={userGrain} setUserGrain={setUserGrain} toggleDim={toggleDim} />}
            {tab === 'trends' && <TrendsTab {...common} />}
            {tab === 'breakdown' && <BreakdownTab {...common} />}
            {tab === 'data' && <DataTab cube={cube} filters={filters} label={label} />}
            {tab === 'quality' && <QualityTab cube={cube} analysis={analysis} source={source} onOptions={onOptions} busy={refreshing} error={refreshError} />}
            {tab === 'ask' && <AskTab cube={cube} source={source} measure={measure} />}
            {tab === 'arena' && <ArenaTab source={source} questions={suggestedQuestions(cube, measure)} />}
            </motion.div>
          </main>
        </div>
      </div>
    </>
  )
}

export default function Workspace() {
  const { status, analysis, cube, source, label, error, progress, refreshing, refreshError, loadSample, loadFile, resume, updateOptions, forget } = useDataset()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const demo = params.get('demo')

  // Opening /dashboard?demo=… (or switching demos) loads that dataset. A
  // direct visit with nothing loaded and no demo goes back to the upload box.
  const loadedDemo = source?.useSample ? source.sampleId : null
  useEffect(() => {
    if (demo && demoById(demo) && status !== 'loading' && !(loadedDemo === demo && status !== 'idle')) {
      loadSample(demo, demoById(demo).title)
    }
  }, [demo]) // eslint-disable-line react-hooks/exhaustive-deps

  const onDemo = useCallback((id) => id && setParams({ demo: id }), [setParams])
  const onFile = useCallback(
    (file) => {
      setParams({}, { replace: true })
      loadFile(file)
    },
    [loadFile, setParams],
  )

  // A reload of the dashboard with an upload open: the file is gone from
  // the browser, so ask the server for it by the id kept for this tab.
  const [resuming, setResuming] = useState(() => status === 'idle' && !demo && savedSession() != null)
  useEffect(() => {
    if (!resuming) return
    let live = true
    Promise.resolve(resume()).finally(() => live && setResuming(false))
    return () => {
      live = false
    }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  if (status === 'idle' && !demo && !resuming) return <Navigate to="/#upload" replace />

  const shellLabel = status === 'ready' ? label : demoById(demo)?.title ?? label ?? 'Dataset'
  const demoId = status === 'ready' && source?.useSample ? source.sampleId : demo && demoById(demo) ? demo : null

  return (
    <div className="min-h-svh bg-paper">
      {status === 'ready' && analysis ? (
        <Dashboard key={analysis.dataset_name + (source?.useSample ? source.sampleId : 'file')} analysis={analysis} cube={cube} source={source} label={shellLabel} demoId={demoId} onFile={onFile} onDemo={onDemo} onForget={forget} onOptions={updateOptions} refreshing={refreshing} refreshError={refreshError} />
      ) : (
        <>
          <TopBar label={shellLabel} cube={null} demoId={demoId} onDemo={onDemo} onFile={onFile} />
          <div className="pt-14">
            {status === 'error' ? (
              <ErrorScreen message={error} onRetry={source ? () => (source.useSample ? loadSample(source.sampleId, shellLabel) : navigate('/#upload')) : null} />
            ) : (
              <LoadingScreen label={shellLabel} progress={source?.file ? (progress ?? 0) : null} />
            )}
          </div>
        </>
      )}
    </div>
  )
}
