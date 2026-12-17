import { useMemo, useState } from 'react'
import { AlertTriangle, CheckCircle2, ChevronDown, CircleAlert, Download, Info, Loader2, Wrench, XCircle } from 'lucide-react'
import { aggregate, fullMask } from '../../lib/cube.js'
import { fmtInt, fmtPct, fmtValue } from '../../lib/fmt.js'
import { exportCleaned } from '../../services/dataService.js'
import { Card, CardHeader, Eyebrow, Segmented, Select } from '../ui/primitives.jsx'
import { HealthRing } from './Overview.jsx'

// Status is never colour alone: every state carries an icon and a word.
const STATUS = {
  pass: { icon: CheckCircle2, tone: 'text-positive', label: 'Passed' },
  warn: { icon: AlertTriangle, tone: 'text-warning', label: 'Check' },
  fail: { icon: XCircle, tone: 'text-negative', label: 'Failed' },
  info: { icon: Info, tone: 'text-ink-faint', label: 'Note' },
}
const SEVERITY = {
  high: { icon: XCircle, tone: 'text-negative', label: 'High' },
  medium: { icon: AlertTriangle, tone: 'text-warning', label: 'Medium' },
  low: { icon: CircleAlert, tone: 'text-ink-faint', label: 'Low' },
}
const grade = (score) => (score >= 85 ? 'strong' : score >= 65 ? 'fair' : 'needs attention')

function Chip({ children, mono = false }) {
  return <span className={`inline-block max-w-full truncate rounded-md border border-line bg-card-alt px-1.5 py-0.5 text-[11px] text-ink-soft ${mono ? 'font-mono' : ''}`}>{children}</span>
}

function Switch({ checked, onChange, disabled, label }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative h-5 w-9 shrink-0 rounded-full border transition-colors disabled:opacity-50 ${checked ? 'border-accent bg-accent' : 'border-line-strong bg-card-alt'}`}
    >
      <span className={`absolute top-[1px] h-4 w-4 rounded-full bg-card shadow-sm transition-[left] ${checked ? 'left-[17px]' : 'left-[1px]'}`} />
    </button>
  )
}

// -------------------------------------------------------------------------
// Health: the score and the four dimensions behind it
// -------------------------------------------------------------------------

function HealthCard({ health }) {
  const improved = health.score_before != null && health.score_before !== health.score
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-5">
        <div className="flex items-center gap-4">
          <HealthRing score={health.score} size={96} />
          <div>
            <h3 className="text-[16px] font-semibold tracking-tight text-ink">Data health: {grade(health.score)}</h3>
            <p className="mt-1 text-[13px] text-ink-soft">
              {improved ? (
                <>
                  Was <span className="font-semibold tabular text-ink">{health.score_before}</span> as uploaded, before cleaning.
                </>
              ) : (
                'Nothing needed repairing.'
              )}
            </p>
            <p className="mt-1 text-[12px] text-ink-faint tabular">
              {fmtInt(health.rows_analyzed)} rows · {fmtInt(health.columns_detected)} columns{health.date_span_label ? ` · ${health.date_span_label}` : ''}
            </p>
          </div>
        </div>
        <dl className="grid min-w-[260px] flex-1 gap-x-6 gap-y-3 sm:grid-cols-2">
          {(health.dimensions ?? []).map((d) => (
            <div key={d.id} title={d.question}>
              <div className="flex items-baseline justify-between gap-2 text-[12.5px]">
                <dt className="text-ink-soft">{d.label}</dt>
                <dd className="tabular text-ink">
                  <span className="font-semibold">{d.score}</span>
                  {d.score_before !== d.score && <span className="text-ink-faint"> · was {d.score_before}</span>}
                </dd>
              </div>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-card-alt" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={d.score} aria-label={d.label}>
                <div className="h-full rounded-full bg-accent" style={{ width: `${d.score}%` }} />
              </div>
            </div>
          ))}
        </dl>
      </div>
    </Card>
  )
}

// -------------------------------------------------------------------------
// How the file was read
// -------------------------------------------------------------------------

function FileCard({ ingest, cleaning, source, onOptions, busy }) {
  const [state, setState] = useState({ busy: false, error: '' })
  if (!ingest) return null

  async function download() {
    setState({ busy: true, error: '' })
    try {
      const blob = await exportCleaned(source)
      const a = document.createElement('a')
      a.href = URL.createObjectURL(blob)
      a.download = `${(source.file?.name ?? source.sampleId ?? 'dataset').replace(/\.[^.]+$/, '')}-cleaned.csv`
      a.click()
      URL.revokeObjectURL(a.href)
      setState({ busy: false, error: '' })
    } catch (err) {
      setState({ busy: false, error: err.message || 'The download failed. Please try again.' })
    }
  }

  const facts = [
    ['Format', ingest.file_type === 'demo' ? 'Demo dataset' : `.${ingest.file_type}`],
    ingest.encoding && ['Encoding', ingest.encoding],
    ingest.delimiter && ['Delimiter', ingest.delimiter],
    ['Header row', `Line ${ingest.header_row + 1}`],
    ['Rows read', fmtInt(ingest.rows_read)],
    cleaning && ['Rows after cleaning', fmtInt(cleaning.rows_after)],
  ].filter(Boolean)

  return (
    <Card className="p-5">
      <CardHeader
        title="How the file was read"
        sub="Detected automatically"
        right={
          <button type="button" onClick={download} disabled={state.busy} className="inline-flex items-center gap-1.5 rounded-full border border-line-strong bg-card px-3 py-1 text-[12px] font-medium text-ink hover:border-ink/40 disabled:opacity-60">
            {state.busy ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Download size={13} aria-hidden="true" />} Cleaned CSV
          </button>
        }
      />
      {ingest.truncated && (
        <p className="mt-3 flex gap-2 rounded-xl bg-negative/10 px-3 py-2 text-[12.5px] leading-snug text-ink" role="alert">
          <XCircle size={15} className="mt-0.5 shrink-0 text-negative" aria-hidden="true" />
          <span>
            Only the first {fmtInt(ingest.rows_read)} of {ingest.rows_in_file_exact ? '' : 'about '}
            {fmtInt(ingest.rows_in_file)} rows were analysed (the limit is {fmtInt(ingest.row_limit)}). Totals understate the full file.
          </span>
        </p>
      )}
      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-3">
        {facts.map(([k, v]) => (
          <div key={k}>
            <dt className="text-[11.5px] text-ink-faint">{k}</dt>
            <dd className="font-medium text-ink tabular">{v}</dd>
          </div>
        ))}
        {ingest.sheets?.length > 0 && (
          <div>
            <dt className="text-[11.5px] text-ink-faint">Sheet</dt>
            <dd className="mt-0.5">
              {ingest.sheets.length > 1 && source.file ? (
                <span className={busy ? 'pointer-events-none opacity-60' : ''}>
                  <Select label="Sheet to analyse" value={ingest.sheet} onChange={(sheet) => onOptions({ sheet })} options={ingest.sheets.map((s) => ({ value: s, label: s }))} />
                </span>
              ) : (
                <span className="font-medium text-ink">{ingest.sheet}</span>
              )}
            </dd>
          </div>
        )}
      </dl>
      {ingest.notes?.length > 0 && (
        <ul className="mt-3 flex flex-col gap-1 text-[12px] text-ink-soft">
          {ingest.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      {state.error && (
        <p className="mt-3 text-[12px] text-negative" role="alert">
          {state.error}
        </p>
      )}
    </Card>
  )
}

// -------------------------------------------------------------------------
// Cleaning log, with a switch per step
// -------------------------------------------------------------------------

function CleaningCard({ cleaning, onOptions, busy, error }) {
  const [open, setOpen] = useState(null)
  if (!cleaning) return null
  const applied = cleaning.steps.filter((s) => s.enabled && s.found > 0)
  const sub = applied.length ? `${fmtInt(cleaning.values_changed)} values repaired · ${fmtInt(cleaning.rows_removed)} rows removed` : 'Nothing needed repairing'
  return (
    <Card className="p-5">
      <CardHeader title="Automatic cleaning" sub={sub} right={busy && <span className="inline-flex items-center gap-1.5 text-[12px] text-ink-faint"><Loader2 size={13} className="animate-spin" aria-hidden="true" /> Re-analysing…</span>} />
      {error && (
        <p className="mt-3 rounded-xl bg-negative/10 px-3 py-2 text-[12.5px] text-ink" role="alert">
          {error}
        </p>
      )}
      <ul className="mt-3 divide-y divide-line">
        {cleaning.steps.map((s) => {
          const expanded = open === s.id
          const count = s.found ? `${fmtInt(s.found)} ${s.unit === 'rows' ? (s.found === 1 ? 'row' : 'rows') : s.found === 1 ? 'value' : 'values'}` : null
          return (
            <li key={s.id} className="py-2.5">
              <div className="flex items-start gap-3">
                <span className="mt-0.5">
                  <Switch checked={s.enabled} disabled={busy} label={s.label} onChange={(v) => onOptions({ cleaning: { [s.id]: v } })} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <p className="text-[13px] font-medium text-ink">{s.label}</p>
                    <p className="text-[12px] tabular text-ink-soft">{count ? (s.enabled ? `${count} fixed` : `${count} found · not fixed`) : <span className="text-ink-faint">nothing found</span>}</p>
                  </div>
                  <p className="mt-0.5 text-[12px] leading-snug text-ink-faint">{s.note ?? s.description}</p>
                  {s.details.length > 0 && (
                    <button type="button" onClick={() => setOpen(expanded ? null : s.id)} aria-expanded={expanded} className="mt-1 inline-flex items-center gap-1 text-[12px] font-medium text-accent-dark hover:underline">
                      {expanded ? 'Hide' : 'Show'} details <ChevronDown size={12} aria-hidden="true" className={expanded ? 'rotate-180' : ''} />
                    </button>
                  )}
                  {expanded && (
                    <ul className="mt-2 flex flex-col gap-2">
                      {s.details.map((d, i) => (
                        <li key={`${d.column}-${i}`} className="rounded-lg bg-card-alt/60 px-2.5 py-2 text-[12px]">
                          <p className="text-ink">
                            <span className="font-medium">{d.column ?? 'Whole rows'}</span> <span className="tabular text-ink-faint">· {fmtInt(d.count)}</span>
                          </p>
                          {d.examples.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {d.examples.map((e) => (
                                <Chip key={e} mono>
                                  {e}
                                </Chip>
                              ))}
                            </div>
                          )}
                          {d.note && <p className="mt-1 text-ink-faint">{d.note}</p>}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

// -------------------------------------------------------------------------
// KPI validation
// -------------------------------------------------------------------------

const AGG_LABEL = { sum: 'Sum', avg: 'Average', snapshot: 'Latest balance', ratio: 'Ratio of totals' }

function ValidationCard({ validation, cube }) {
  // The browser's own figure for each measure, over every row it holds, set
  // against the server's exact value: a third, independent calculation.
  const rows = useMemo(() => {
    if (!validation) return []
    const mask = fullMask(cube)
    return validation.measures.map((m) => {
      const measure = cube.measures.find((x) => x.name === m.name)
      const local = measure ? aggregate(cube, mask, measure) : null
      // Values reach the browser rounded to 2 decimals, so allow for that.
      const tolerance = m.agg === 'avg' ? 0.006 : 0.006 * m.rows_used + Math.abs(m.value) * 1e-9
      const gap = local == null ? null : Math.abs(local - m.value)
      return { ...m, local, exact: !cube.sampled && gap != null && gap <= tolerance, gapPct: gap != null && m.value ? (gap / Math.abs(m.value)) * 100 : 0 }
    })
  }, [validation, cube])
  if (!validation) return null

  const head = STATUS[validation.status] ?? STATUS.info
  const allExact = rows.every((r) => r.exact)
  return (
    <Card className="p-5">
      <CardHeader title="KPI validation" sub={`Confidence: ${validation.confidence}`} />
      <p className="mt-3 flex gap-2 text-[13px] leading-snug text-ink-soft">
        <head.icon size={16} className={`mt-0.5 shrink-0 ${head.tone}`} aria-hidden="true" />
        <span>{validation.summary}</span>
      </p>
      <ul className="mt-3 divide-y divide-line">
        {validation.checks.map((c) => {
          const st = STATUS[c.status] ?? STATUS.info
          return (
            <li key={c.id} className="flex gap-2.5 py-2.5">
              <st.icon size={15} className={`mt-0.5 shrink-0 ${st.tone}`} aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-[13px] font-medium text-ink">
                  {c.label} <span className="sr-only">— {st.label}</span>
                </p>
                <p className="mt-0.5 text-[12px] leading-snug text-ink-soft">{c.detail}</p>
              </div>
            </li>
          )
        })}
      </ul>

      {rows.length > 0 && (
        <>
          <Eyebrow className="mb-2 mt-5">Exact totals vs. this dashboard</Eyebrow>
          <div className="scroll-thin overflow-x-auto rounded-xl border border-line">
            <table className="w-full min-w-[460px] border-collapse text-[12.5px]">
              <thead className="bg-card-alt text-ink-soft">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">Measure</th>
                  <th className="px-3 py-2 text-left font-semibold">Method</th>
                  <th className="px-3 py-2 text-right font-semibold">Exact (full file)</th>
                  <th className="px-3 py-2 text-right font-semibold">Dashboard</th>
                  <th className="px-3 py-2 text-left font-semibold">Result</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.name} className="border-t border-line">
                    <td className="max-w-[180px] truncate px-3 py-2 text-ink" title={r.name}>
                      {r.name}
                    </td>
                    <td className="px-3 py-2 text-ink-soft" title={r.formula ?? undefined}>
                      {AGG_LABEL[r.agg] ?? r.agg}
                      {r.formula && <span className="block text-[11px] text-ink-faint">{r.formula}</span>}
                    </td>
                    <td className="px-3 py-2 text-right tabular text-ink" title={String(r.value)}>
                      {fmtValue(r.value, r.unit)}
                    </td>
                    <td className="px-3 py-2 text-right tabular text-ink" title={r.local == null ? '' : String(r.local)}>
                      {r.local == null ? '—' : fmtValue(r.local, r.unit)}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2">
                      {r.exact ? (
                        <span className="inline-flex items-center gap-1 text-ink-soft">
                          <CheckCircle2 size={13} className="text-positive" aria-hidden="true" /> Match
                        </span>
                      ) : cube.sampled ? (
                        <span className="inline-flex items-center gap-1 text-ink-soft" title="The dashboard estimates this from a sample of the rows.">
                          <Info size={13} className="text-ink-faint" aria-hidden="true" /> Estimate, {fmtPct(r.gapPct, r.gapPct < 1 ? 2 : 1)} off
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-ink">
                          <XCircle size={13} className="text-negative" aria-hidden="true" /> Differs by {fmtPct(r.gapPct, 2)}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-[11.5px] leading-relaxed text-ink-faint">
            {cube.sampled
              ? `The dashboard holds a random sample of ${fmtInt(cube.n)} of ${fmtInt(cube.totalRows)} rows, so its figures are estimates; the exact column is computed on the server from every row.`
              : allExact && cube.summarised
                ? `Each figure was calculated three times — twice on the server by different methods, once in your browser from the ${fmtInt(cube.totalRows)} rows summarised into ${fmtInt(cube.n)} lines — and all three agree.`
                : allExact
                ? 'Each figure was calculated three times — twice on the server by different methods, once in your browser — and all three agree.'
                : 'A figure that differs here means the dashboard and the server disagree. Please report it.'}
          </p>
        </>
      )}
    </Card>
  )
}

// -------------------------------------------------------------------------
// Issues
// -------------------------------------------------------------------------

function IssuesCard({ issues, cleaning, onOptions, busy }) {
  const open = issues.filter((i) => i.status === 'open')
  const fixed = issues.filter((i) => i.status === 'fixed')
  const [view, setView] = useState(open.length ? 'open' : 'fixed')
  const [limit, setLimit] = useState(12)
  const list = view === 'open' ? open : view === 'fixed' ? fixed : issues
  const stepLabel = (id) => cleaning?.steps.find((s) => s.id === id)?.label

  return (
    <Card className="p-5">
      <CardHeader
        title="Issues found"
        sub={`${open.length} open · ${fixed.length} fixed automatically`}
        right={
          <Segmented
            label="Which issues to show"
            value={view}
            onChange={(v) => {
              setView(v)
              setLimit(12)
            }}
            options={[
              { value: 'open', label: `Open ${open.length}` },
              { value: 'fixed', label: `Fixed ${fixed.length}` },
              { value: 'all', label: 'All' },
            ]}
          />
        }
      />
      {list.length === 0 ? (
        <p className="py-8 text-center text-[13px] text-ink-faint">{view === 'open' ? 'No open issues — nothing left that needs your attention.' : 'Nothing here.'}</p>
      ) : (
        <ul className="mt-3 divide-y divide-line">
          {list.slice(0, limit).map((i) => {
            const sev = i.status === 'fixed' ? { icon: CheckCircle2, tone: 'text-positive', label: 'Fixed' } : SEVERITY[i.severity]
            return (
              <li key={`${i.id}-${i.status}`} className="flex gap-3 py-3">
                <span className={`flex w-[74px] shrink-0 items-start gap-1.5 pt-0.5 text-[11.5px] font-medium text-ink-soft`}>
                  <sev.icon size={14} className={`shrink-0 ${sev.tone}`} aria-hidden="true" /> {sev.label}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[13px] text-ink">
                    <span className="font-medium">{i.title}</span>
                    {i.column && <span className="text-ink-faint"> · {i.column}</span>}
                  </p>
                  <p className="mt-0.5 text-[12px] leading-snug text-ink-soft">{i.detail}</p>
                  {i.examples.length > 0 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {i.examples.map((e) => (
                        <Chip key={e} mono>
                          {e}
                        </Chip>
                      ))}
                    </div>
                  )}
                </div>
                {i.status === 'open' && i.fix && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onOptions({ cleaning: { [i.fix]: true } })}
                    title={`Switch on "${stepLabel(i.fix) ?? i.fix}"`}
                    className="inline-flex h-fit shrink-0 items-center gap-1 rounded-full border border-line-strong bg-card px-2.5 py-1 text-[12px] font-medium text-ink hover:border-ink/40 disabled:opacity-50"
                  >
                    <Wrench size={12} aria-hidden="true" /> Fix
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
      {list.length > limit && (
        <button type="button" onClick={() => setLimit(limit + 25)} className="mt-2 text-[12.5px] font-medium text-accent-dark hover:underline">
          Show {Math.min(25, list.length - limit)} more of {list.length}
        </button>
      )}
    </Card>
  )
}

// -------------------------------------------------------------------------
// Column profiles
// -------------------------------------------------------------------------

const KIND_LABEL = { date: 'Date', date2: 'Date', measure: 'Measure', dimension: 'Category', id: 'Identifier', text: 'Text' }

function ColumnCard({ p, unit, openIssues }) {
  const fmt = (v) => fmtValue(v, unit ?? 'number')
  const maxHist = Math.max(...(p.hist ?? [1]), 1)
  const maxTop = Math.max(...(p.top ?? []).map((t) => t.count), 1)
  const extra = p.kind === 'measure' && p.hist ? [p.zeros > 0 && `${fmtInt(p.zeros)} zeros`, p.negatives > 0 && `${fmtInt(p.negatives)} negative`].filter(Boolean) : []
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 truncate text-[13.5px] font-semibold text-ink" title={p.name}>
          {p.name}
        </p>
        <span className="shrink-0 rounded-full border border-line px-2 py-0.5 text-[10.5px] font-medium text-ink-faint">{KIND_LABEL[p.kind] ?? p.kind}</span>
      </div>
      <div className="mt-3">
        <div className="mb-1 flex justify-between text-[11.5px] text-ink-faint">
          <span>Complete</span>
          <span className="tabular">{fmtPct(100 - p.missing_pct)}</span>
        </div>
        <div className="h-1.5 overflow-hidden rounded-full bg-card-alt">
          <div className="h-full rounded-full bg-accent" style={{ width: `${100 - p.missing_pct}%` }} />
        </div>
      </div>
      <p className="mt-2 text-[11.5px] text-ink-faint">
        <span className="tabular">{fmtInt(p.distinct)}</span> distinct values{p.missing > 0 && <> · <span className="tabular">{fmtInt(p.missing)}</span> blank</>}
        {extra.map((e) => ` · ${e}`)}
      </p>
      {openIssues > 0 && (
        <p className="mt-1.5 flex items-center gap-1 text-[11.5px] text-ink-soft">
          <AlertTriangle size={12} className="text-warning" aria-hidden="true" /> {openIssues} open {openIssues === 1 ? 'issue' : 'issues'}
        </p>
      )}

      {p.kind === 'measure' && p.hist && (
        <>
          <div className="mt-3 flex h-12 items-end gap-[2px]" aria-hidden="true">
            {p.hist.map((h, i) => (
              <span key={i} className="flex-1 rounded-t-[2px] bg-accent/70" style={{ height: `${Math.max((h / maxHist) * 100, 3)}%` }} />
            ))}
          </div>
          <dl className="mt-2 grid grid-cols-4 gap-1 text-[11px]">
            {[['Min', p.min], ['Median', p.median], ['Mean', p.mean], ['Max', p.max]].map(([k, v]) => (
              <div key={k}>
                <dt className="text-ink-faint">{k}</dt>
                <dd className="truncate font-medium text-ink tabular" title={String(v)}>{fmt(v)}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {p.kind !== 'measure' && p.min && (
        <p className="mt-3 text-[12px] text-ink-soft tabular">
          {p.min} → {p.max}
        </p>
      )}
      {p.top && (
        <ul className="mt-3 flex flex-col gap-1.5">
          {p.top.map((t) => (
            <li key={t.value} className="grid grid-cols-[minmax(0,1fr)_60px_auto] items-center gap-2 text-[11.5px]">
              <span className="truncate text-ink-soft" title={t.value}>{t.value}</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-card-alt">
                <span className="block h-full rounded-full bg-accent/70" style={{ width: `${(t.count / maxTop) * 100}%` }} />
              </span>
              <span className="text-ink-faint tabular">{fmtInt(t.count)}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

// -------------------------------------------------------------------------
// The tab
// -------------------------------------------------------------------------

export function QualityTab({ cube, analysis, source, onOptions, busy, error }) {
  const issues = useMemo(() => analysis.quality?.issues ?? [], [analysis])
  const unitOf = (name) => cube.measures.find((m) => m.name === name)?.unit
  const openByColumn = useMemo(() => {
    const out = {}
    for (const i of issues) if (i.status === 'open' && i.column && i.kind !== 'constant') out[i.column] = (out[i.column] ?? 0) + 1
    return out
  }, [issues])

  return (
    <div className="flex flex-col gap-5">
      <HealthCard health={analysis.health} />
      <div className="grid items-start gap-5 xl:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-5">
          <FileCard ingest={analysis.ingest} cleaning={analysis.cleaning} source={source} onOptions={onOptions} busy={busy} />
          <CleaningCard cleaning={analysis.cleaning} onOptions={onOptions} busy={busy} error={error} />
        </div>
        <div className="flex min-w-0 flex-col gap-5">
          <ValidationCard validation={analysis.validation} cube={cube} />
        </div>
      </div>
      <IssuesCard key={issues.length} issues={issues} cleaning={analysis.cleaning} onOptions={onOptions} busy={busy} />
      <div>
        <Eyebrow className="mb-3">Every column</Eyebrow>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {cube.profile.map((p) => (
            <ColumnCard key={p.name} p={p} unit={unitOf(p.name)} openIssues={openByColumn[p.name] ?? 0} />
          ))}
        </div>
      </div>
    </div>
  )
}
