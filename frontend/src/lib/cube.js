// The in-browser analytics engine behind the dashboard workspace.
//
// The backend ships a dataset once, in a compact columnar layout. Everything
// the dashboard shows after that - KPIs, trends, breakdowns, cross-filtering,
// period comparison - is computed here, instantly, with no further requests.
//
// A "filter state" is { range: [loDay, hiDay] | null, dims: { [dimName]: Set<code> } }
// where days are epoch days (days since 1970-01-01).

import { bucketLabel, fmtDay, fmtIso } from './fmt.js'

export const ROWS_MEASURE = 'Records'
const GRAINS = [
  { id: 'day', size: 1 },
  { id: 'week', size: 7 },
  { id: 'month', size: 30 },
  { id: 'quarter', size: 91 },
  { id: 'year', size: 365 },
]

// -------------------------------------------------------------------------
// Building
// -------------------------------------------------------------------------

const toFloats = (list) => Float64Array.from(list, (v) => (v == null ? NaN : v))

// The server sends the data in one of three modes (see build_dataset_payload):
//   rows       - every row of the file;
//   summarised - one line per (day, category combination), each carrying a
//                row count ("weight") and per-measure sums - exact for every
//                figure the dashboard computes;
//   sampled    - a random sample of rows; additive figures are scaled back
//                up and are estimates.
export function buildCube(ds) {
  const n = ds.n
  const mode = ds.mode ?? (ds.sampled ? 'sampled' : 'rows')
  const scale = mode === 'sampled' && ds.total_rows > n ? ds.total_rows / n : 1
  const weights = ds.weights ? toFloats(ds.weights) : null
  const dates = ds.date ? toFloats(ds.date.values) : null

  const measures = ds.measures.map((m) => ({
    name: m.name,
    role: m.role,
    unit: m.unit,
    agg: m.agg,
    // Ratio measures (Unit Price = PO Value / Order Qty) are factor x sum(num) / sum(den).
    ratio: m.agg === 'ratio' ? { num: toFloats(m.num_values), den: toFloats(m.den_values), factor: m.factor, numName: m.num, denName: m.den } : null,
    // How many rows each value stands for - only needed to average a summarised line.
    counts: m.counts ? toFloats(m.counts) : null,
    scale: m.agg === 'avg' || m.agg === 'ratio' ? 1 : scale,
    values: toFloats(m.values),
  }))
  // Always-available row count, so even a file with no numeric columns has
  // something to chart.
  measures.push({ name: ROWS_MEASURE, role: 'count', unit: 'number', agg: 'sum', scale, synthetic: true, values: weights ?? new Float64Array(n).fill(1) })

  const dimensions = ds.dimensions.map((d) => ({
    name: d.name,
    role: d.role,
    dict: d.dict.map((s) => s ?? '(blank)'),
    codes: Int32Array.from(d.codes),
  }))

  let dateMin = null
  let dateMax = null
  let granularity = 1
  let stamps = null
  if (dates) {
    stamps = Float64Array.from(new Set(Array.from(dates).filter((v) => v === v))).sort()
    if (stamps.length) {
      dateMin = stamps[0]
      dateMax = stamps[stamps.length - 1]
      let minStep = Infinity
      for (let i = 1; i < stamps.length; i++) minStep = Math.min(minStep, stamps[i] - stamps[i - 1])
      granularity = Number.isFinite(minStep) ? minStep : 1
    }
  }
  // Business-day data (no Saturday or Sunday anywhere): a week that ends on
  // Friday is complete.
  const weekdaysOnly = granularity === 1 && stamps != null && stamps.length >= 20 && !stamps.some(isWeekend)

  return {
    n,
    mode,
    totalRows: ds.total_rows ?? n,
    sampled: mode === 'sampled',
    summarised: mode === 'summarised',
    scale,
    weights,
    dates,
    stamps,
    dateName: ds.date?.name ?? null,
    dateMin,
    dateMax,
    granularity,
    weekdaysOnly,
    measures,
    dimensions,
    extras: ds.extras,
    columns: ds.columns,
    profile: ds.profile,
    bucketCache: new Map(),
  }
}

export const hasDates = (cube) => cube.dates != null && cube.dateMin != null
export const realMeasures = (cube) => cube.measures.filter((m) => !m.synthetic)
export const findMeasure = (cube, name) => cube.measures.find((m) => m.name === name) ?? cube.measures[0]
export const findDim = (cube, name) => cube.dimensions.find((d) => d.name === name)

// Lower is better for these — drives colouring of deltas and insight tone.
const LOWER_IS_BETTER = /cost|delay|reject|downtime|exit|absence|overdue|outstanding|aged|attrition|turnaround|days to|expense|defect|return/i
export const lowerIsBetter = (m) => m.role === 'cost' || LOWER_IS_BETTER.test(m.name)

const ROLE_PRIORITY = ['revenue', 'profit', 'quantity', 'cost']
// "Planned Qty" is a target, not the thing that actually happened.
const NOT_ACTUAL = /plan|budget|target|forecast|opening|reorder/i
export function pickPrimary(cube) {
  const real = realMeasures(cube)
  for (const role of ROLE_PRIORITY) {
    const same = real.filter((x) => x.role === role)
    const m = same.find((x) => !NOT_ACTUAL.test(x.name)) ?? same[0]
    if (m) return m
  }
  return real.find((x) => !NOT_ACTUAL.test(x.name)) ?? real[0] ?? cube.measures[0]
}

const DIM_PRIORITY = ['region', 'location', 'category', 'product', 'entity', 'customer', 'dimension']
export function rankedDimensions(cube) {
  return [...cube.dimensions].sort((a, b) => {
    const ra = DIM_PRIORITY.indexOf(a.role)
    const rb = DIM_PRIORITY.indexOf(b.role)
    return (ra < 0 ? 99 : ra) - (rb < 0 ? 99 : rb)
  })
}

// -------------------------------------------------------------------------
// Date ranges and the "previous period"
//
// Mirrors backend/app/services/periods.py line for line, so the dashboard
// and Ask AI always compare the same periods. Change both together.
// -------------------------------------------------------------------------

const DAY_MS = 86_400_000
const ymd = (day) => {
  const d = new Date(day * DAY_MS)
  return [d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()]
}
const daysInMonth = (y, m) => new Date(Date.UTC(y, m + 1, 0)).getUTCDate()
const monthIndex = (day) => {
  const [y, m] = ymd(day)
  return y * 12 + m
}
const isMonthStart = (day) => ymd(day)[2] === 1
const isMonthEnd = (day) => {
  const [y, m, d] = ymd(day)
  return d === daysInMonth(y, m)
}

// `day` moved by `n` calendar months. A month end stays a month end
// (31 Mar -> 28/29 Feb); other days are clamped to the target month.
export function shiftMonths(day, n) {
  const [y, m, d] = ymd(day)
  const t = new Date(Date.UTC(y, m + n, 1))
  const Y = t.getUTCFullYear()
  const M = t.getUTCMonth()
  const last = daysInMonth(Y, M)
  return Date.UTC(Y, M, isMonthEnd(day) ? last : Math.min(d, last)) / DAY_MS
}

// One date per month (or coarser): each date stands for a whole period.
export const isPeriodic = (cube) => cube.granularity >= 28
const periodMonths = (cube) => (cube.granularity >= 360 ? 12 : cube.granularity >= 85 ? 3 : 1)

// First and last date the data actually has inside [lo, hi], and how many.
function stampsIn(cube, lo, hi) {
  const s = cube.stamps
  let a = 0
  let b = s.length
  while (a < b) {
    const mid = (a + b) >> 1
    if (s[mid] < lo) a = mid + 1
    else b = mid
  }
  let i = a
  while (i < s.length && s[i] <= hi) i++
  return i > a ? { first: s[a], last: s[i - 1], count: i - a } : null
}

export function effectiveRange(cube, filters) {
  if (!hasDates(cube)) return null
  return filters?.range ?? [cube.dateMin, cube.dateMax]
}

export const spanDays = (cube) => (hasDates(cube) ? cube.dateMax - cube.dateMin + 1 : 0)
const spanMonths = (cube) => monthIndex(cube.dateMax) - monthIndex(cube.dateMin) + (isPeriodic(cube) ? periodMonths(cube) : 1)

// The latest `months` calendar months of data.
const lastMonths = (cube, months) => [shiftMonths(cube.dateMax, -months) + 1, cube.dateMax]

// The window the dashboard opens on: the latest 12 months when there are
// two years to compare, otherwise the latest half of the data in whole
// months; under ~4 months, everything.
export function defaultRange(cube) {
  if (!hasDates(cube) || spanDays(cube) < 120) return null
  const total = spanMonths(cube)
  const months = total >= 24 ? 12 : Math.floor(total / 2)
  return months >= 1 ? lastMonths(cube, months) : null
}

export function rangePresets(cube) {
  if (!hasDates(cube)) return []
  const total = spanMonths(cube)
  const out = [{ id: 'all', label: 'All', range: null }]
  for (const [id, label, months] of [
    ['12m', '12M', 12],
    ['6m', '6M', 6],
    ['3m', '3M', 3],
    ['1m', '1M', 1],
  ]) {
    if (months < total && months >= periodMonths(cube)) out.push({ id, label, range: lastMonths(cube, months) })
  }
  return out
}

// The period a range is compared with: the same span immediately before.
//   - one date per month/quarter: the same *number of periods* (6 monthly
//     snapshots vs 6, never 7);
//   - whole calendar months of daily data: the same months shifted back
//     (Oct-Dec vs Jul-Sep);
//   - anything else: the same number of days.
// `coverage` is the share of that period the data actually covers; below
// 0.9 no comparison is made.
export function priorWindow(cube, filters) {
  const r = effectiveRange(cube, filters)
  if (!r) return null
  const [lo, hi] = r
  if (isPeriodic(cube)) {
    const inside = stampsIn(cube, lo, hi)
    if (!inside) return null
    const months = monthIndex(inside.last) - monthIndex(inside.first) + periodMonths(cube)
    const range = [shiftMonths(lo, -months), shiftMonths(hi, -months)]
    return { range, coverage: (stampsIn(cube, range[0], range[1])?.count ?? 0) / inside.count }
  }
  let range
  if (isMonthStart(lo) && (isMonthEnd(hi) || hi === cube.dateMax) && hi - lo >= 27) {
    const months = monthIndex(hi) - monthIndex(lo) + 1
    range = [shiftMonths(lo, -months), shiftMonths(hi, -months)]
  } else {
    const len = hi - lo + 1
    range = [lo - len, lo - 1]
  }
  const overlap = Math.max(0, Math.min(range[1], cube.dateMax) - Math.max(range[0], cube.dateMin) + 1)
  return { range, coverage: overlap / (range[1] - range[0] + 1) }
}

// 'Jan 2025 – Dec 2025' for whole months, else '3 Mar 2025 – 31 Jul 2025'.
export function rangeLabel(range) {
  if (!range) return ''
  const [lo, hi] = range
  if (isMonthStart(lo) && isMonthEnd(hi)) {
    const a = monthLabel(lo)
    const b = monthLabel(hi)
    return a === b ? a : `${a} – ${b}`
  }
  return `${fmtDay(lo)} – ${fmtDay(hi)}`
}
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const monthLabel = (day) => {
  const [y, m] = ymd(day)
  return `${MONTHS[m]} ${y}`
}

// -------------------------------------------------------------------------
// Masks
// -------------------------------------------------------------------------

export function makeMask(cube, filters, { skipDim = null, range } = {}) {
  const { n } = cube
  const mask = new Uint8Array(n).fill(1)
  const r = range !== undefined ? range : filters?.range
  if (r && cube.dates) {
    const [lo, hi] = r
    for (let i = 0; i < n; i++) {
      const d = cube.dates[i]
      if (!(d >= lo && d <= hi)) mask[i] = 0
    }
  }
  const dimFilters = filters?.dims ?? {}
  for (const dim of cube.dimensions) {
    const sel = dimFilters[dim.name]
    if (!sel || sel.size === 0 || dim.name === skipDim) continue
    const codes = dim.codes
    for (let i = 0; i < n; i++) {
      if (mask[i] && !sel.has(codes[i])) mask[i] = 0
    }
  }
  return mask
}

export const fullMask = (cube) => new Uint8Array(cube.n).fill(1)

export function countMask(mask) {
  let c = 0
  for (let i = 0; i < mask.length; i++) c += mask[i]
  return c
}

export function hasActiveFilters(cube, filters) {
  return Object.values(filters?.dims ?? {}).some((s) => s && s.size > 0)
}

// -------------------------------------------------------------------------
// Aggregation core
// -------------------------------------------------------------------------

// keyFn(i) -> group key (or undefined to skip the row).
// snapKeyFn(i) -> which "time bucket" a row belongs to, so that snapshot
// measures (stock, headcount...) take the latest snapshot per bucket
// instead of summing every month's balance.
//
// Each accumulator holds `sum` and `count` (rows the values stand for);
// ratio measures also hold `den`.
function groupAgg(cube, mask, measure, keyFn, snapKeyFn = () => 0) {
  const vals = measure.ratio ? measure.ratio.num : measure.values
  const dens = measure.ratio?.den
  const counts = measure.counts ?? cube.weights
  const dates = cube.dates
  const snap = measure.agg === 'snapshot' && dates
  let lastBy = null
  if (snap) {
    lastBy = new Map()
    for (let i = 0; i < cube.n; i++) {
      if (!mask[i]) continue
      const v = vals[i]
      const d = dates[i]
      if (v !== v || d !== d) continue
      const sk = snapKeyFn(i)
      const cur = lastBy.get(sk)
      if (cur === undefined || d > cur) lastBy.set(sk, d)
    }
  }
  const out = new Map()
  for (let i = 0; i < cube.n; i++) {
    if (!mask[i]) continue
    const v = vals[i]
    if (v !== v) continue
    if (snap && dates[i] !== lastBy.get(snapKeyFn(i))) continue
    const k = keyFn(i)
    if (k === undefined) continue
    let acc = out.get(k)
    if (!acc) out.set(k, (acc = { sum: 0, count: 0, den: 0 }))
    acc.sum += v
    acc.count += counts ? counts[i] : 1
    if (dens) acc.den += dens[i]
  }
  return out
}

function finish(acc, measure) {
  if (!acc || acc.count === 0) return 0
  if (measure.ratio) return acc.den ? (measure.ratio.factor * acc.sum) / acc.den : 0
  if (measure.agg === 'avg') return acc.sum / acc.count
  return acc.sum * (measure.scale ?? 1)
}

export function aggregate(cube, mask, measure) {
  return finish(groupAgg(cube, mask, measure, () => 0).get(0), measure)
}

// How many rows of the original file a mask selects.
export function rowsIn(cube, mask) {
  let c = 0
  if (cube.weights) {
    for (let i = 0; i < mask.length; i++) if (mask[i]) c += cube.weights[i]
    return c
  }
  for (let i = 0; i < mask.length; i++) c += mask[i]
  return c * cube.scale
}

export function groupBy(cube, mask, dim, measure) {
  const codes = dim.codes
  const res = groupAgg(cube, mask, measure, (i) => (codes[i] < 0 ? undefined : codes[i]))
  const out = []
  for (const [code, acc] of res) out.push({ code, name: dim.dict[code], value: finish(acc, measure), count: acc.count })
  return out.sort((a, b) => b.value - a.value)
}

// -------------------------------------------------------------------------
// Time series
// -------------------------------------------------------------------------

export function allowedGrains(cube) {
  if (!hasDates(cube)) return []
  const span = spanDays(cube)
  return GRAINS.filter((g) => g.size >= cube.granularity * 0.9 && (g.id === 'day' ? span <= 400 : true) && (g.id === 'year' ? span >= 700 : true)).map((g) => g.id)
}

export function autoGrain(cube, range) {
  const span = range ? range[1] - range[0] + 1 : spanDays(cube)
  const allowed = allowedGrains(cube)
  const want = span <= 62 ? 'day' : span <= 220 ? 'week' : span <= 1200 ? 'month' : 'quarter'
  if (allowed.includes(want)) return want
  // Fall back to the finest grain the data supports.
  const order = GRAINS.map((g) => g.id)
  return allowed.find((g) => order.indexOf(g) >= order.indexOf(want)) ?? allowed[allowed.length - 1] ?? 'month'
}

function bucketStart(day, grain) {
  if (grain === 'day') return day
  if (grain === 'week') return day - ((((day + 3) % 7) + 7) % 7)
  const d = new Date(day * 86_400_000)
  const y = d.getUTCFullYear()
  const m = d.getUTCMonth()
  if (grain === 'month') return Date.UTC(y, m, 1) / 86_400_000
  if (grain === 'quarter') return Date.UTC(y, m - (m % 3), 1) / 86_400_000
  return Date.UTC(y, 0, 1) / 86_400_000
}

export function bucketKeys(cube, grain) {
  const hit = cube.bucketCache.get(grain)
  if (hit) return hit
  const keys = new Float64Array(cube.n).fill(NaN)
  const memo = new Map()
  for (let i = 0; i < cube.n; i++) {
    const d = cube.dates[i]
    if (d !== d) continue
    let k = memo.get(d)
    if (k === undefined) memo.set(d, (k = bucketStart(d, grain)))
    keys[i] = k
  }
  cube.bucketCache.set(grain, keys)
  return keys
}

// A bucket is partial when the selected range (or the data) starts or ends
// inside it - e.g. the week of 30 Dec when the data stops on 30 Dec. Its
// total is not comparable with the full buckets around it. Data with one
// date per month is never "partial" within a month: that date stands for
// the whole month.
const nextBucket = (start, grain) => {
  if (grain === 'day') return start + 1
  if (grain === 'week') return start + 7
  return shiftMonths(start, grain === 'month' ? 1 : grain === 'quarter' ? 3 : 12)
}
const GRAIN_DAYS = { day: 1, week: 7, month: 30, quarter: 91, year: 365 }

function partialSides(cube, start, grain, range) {
  const size = GRAIN_DAYS[grain]
  if (size <= cube.granularity * 1.2) return null
  const lo = Math.max(range?.[0] ?? cube.dateMin, cube.dateMin)
  const hi = Math.min(range?.[1] ?? cube.dateMax, cube.dateMax)
  const end = nextBucket(start, grain) - 1
  let head
  let tail
  if (cube.granularity === 1) {
    // Daily data: any missing day - not counting weekends when the data
    // never has a weekend date - makes the bucket partial.
    head = missingDays(cube, start, lo - 1) > 0
    tail = missingDays(cube, hi + 1, end) > 0
  } else {
    // Weekly or monthly stamps: missing more than one period's worth.
    head = lo - start >= cube.granularity + 3
    tail = end - hi >= cube.granularity + 3
  }
  return head || tail ? { from: Math.max(lo, start), to: Math.min(hi, end) } : null
}

const isWeekend = (day) => {
  const dow = (((day + 4) % 7) + 7) % 7 // 1970-01-01 was a Thursday; 0 = Sunday
  return dow === 0 || dow === 6
}
function missingDays(cube, from, to) {
  let n = 0
  for (let d = from; d <= to; d++) if (!(cube.weekdaysOnly && isWeekend(d))) n++
  return n
}

// `range`, when given, marks buckets the range only partly covers.
export function timeSeries(cube, mask, measure, grain, range) {
  if (!hasDates(cube)) return []
  const keys = bucketKeys(cube, grain)
  const res = groupAgg(
    cube,
    mask,
    measure,
    (i) => (keys[i] === keys[i] ? keys[i] : undefined),
    (i) => keys[i],
  )
  return [...res.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([key, acc]) => {
      const partial = range !== undefined ? partialSides(cube, key, grain, range) : null
      return { key, label: bucketLabel(key, grain), value: finish(acc, measure), count: acc.count, partial }
    })
}

// One series per top-N value of `dim` (+ "Other"), sharing one x axis.
export function timeSeriesBy(cube, mask, measure, dim, grain, topN = 5) {
  const total = groupBy(cube, mask, dim, measure)
  const ranked = (measure.agg === 'avg' ? [...total].sort((a, b) => b.count - a.count) : total).slice(0, topN)
  const base = timeSeries(cube, mask, measure, grain)
  const keys = base.map((p) => p.key)
  const series = []
  const chosen = new Set(ranked.map((r) => r.code))
  for (const r of ranked) {
    const sub = new Uint8Array(cube.n)
    for (let i = 0; i < cube.n; i++) sub[i] = mask[i] && dim.codes[i] === r.code ? 1 : 0
    const ts = new Map(timeSeries(cube, sub, measure, grain).map((p) => [p.key, p.value]))
    series.push({ name: r.name, values: keys.map((k) => ts.get(k) ?? 0) })
  }
  if (total.length > ranked.length && measure.agg !== 'avg') {
    const sub = new Uint8Array(cube.n)
    for (let i = 0; i < cube.n; i++) sub[i] = mask[i] && dim.codes[i] >= 0 && !chosen.has(dim.codes[i]) ? 1 : 0
    const ts = new Map(timeSeries(cube, sub, measure, grain).map((p) => [p.key, p.value]))
    series.push({ name: 'Other', values: keys.map((k) => ts.get(k) ?? 0), other: true })
  }
  return { keys, labels: base.map((p) => p.label), series }
}

// -------------------------------------------------------------------------
// Period comparison
// -------------------------------------------------------------------------

// Percentages change in points: On Time % going from 80% to 84% is +4 pts,
// not "+5%".
export const changesInPoints = (measure) => measure.unit === 'pct' || measure.unit === 'frac'

export function compare(cube, filters, measure) {
  const mask = makeMask(cube, filters)
  const current = aggregate(cube, mask, measure)
  const prior = priorWindow(cube, filters)
  if (!prior || prior.coverage < 0.9) return { current, prior: null, delta: null, points: null, priorRange: null }
  const pv = aggregate(cube, makeMask(cube, filters, { range: prior.range }), measure)
  const delta = pv !== 0 ? ((current - pv) / Math.abs(pv)) * 100 : null
  const points = changesInPoints(measure) ? (current - pv) * (measure.unit === 'frac' ? 100 : 1) : null
  return { current, prior: pv, delta, points, priorRange: prior.range }
}

// -------------------------------------------------------------------------
// Cross-tab (heatmap / matrix)
// -------------------------------------------------------------------------

export function crossTabMonthly(cube, mask, rowDim, measure, { maxRows = 8, maxCols = 12 } = {}) {
  if (!hasDates(cube)) return null
  const grain = allowedGrains(cube).includes('month') ? 'month' : autoGrain(cube, null)
  const keys = bucketKeys(cube, grain)
  const rows = groupBy(cube, mask, rowDim, measure).slice(0, maxRows)
  if (!rows.length) return null
  const rowIdx = new Map(rows.map((r, i) => [r.code, i]))
  const allKeys = [...new Set(timeSeries(cube, mask, measure, grain).map((p) => p.key))].sort((a, b) => a - b)
  const colKeys = allKeys.slice(-maxCols)
  const colIdx = new Map(colKeys.map((k, i) => [k, i]))
  const res = groupAgg(
    cube,
    mask,
    measure,
    (i) => {
      const r = rowIdx.get(rowDim.codes[i])
      const c = colIdx.get(keys[i])
      return r === undefined || c === undefined ? undefined : r * colKeys.length + c
    },
    (i) => keys[i],
  )
  const cells = new Float64Array(rows.length * colKeys.length).fill(NaN)
  let max = 0
  let min = Infinity
  for (const [k, acc] of res) {
    const v = finish(acc, measure)
    cells[k] = v
    if (v > max) max = v
    if (v < min) min = v
  }
  return { rows: rows.map((r) => r.name), cols: colKeys.map((k) => bucketLabel(k, grain)), width: colKeys.length, cells, max, min: Number.isFinite(min) ? min : 0 }
}

// Matrix: every measure by the members of one dimension.
export function matrix(cube, mask, dim, measures) {
  const byMeasure = measures.map((m) => new Map(groupBy(cube, mask, dim, m).map((g) => [g.code, g])))
  const codes = new Set()
  byMeasure.forEach((m) => m.forEach((_, code) => codes.add(code)))
  return [...codes].map((code) => ({
    code,
    name: dim.dict[code],
    values: byMeasure.map((m) => m.get(code)?.value ?? 0),
  }))
}

// -------------------------------------------------------------------------
// Table helpers
// -------------------------------------------------------------------------

export function columnAccessor(cube, col) {
  if (col.kind === 'date') return (i) => (cube.dates[i] === cube.dates[i] ? cube.dates[i] : null)
  if (col.kind === 'weight') return (i) => cube.weights[i]
  if (col.kind === 'measure') {
    const m = cube.measures.find((x) => x.name === col.name)
    if (m.ratio) {
      const { num, den, factor } = m.ratio
      // A summarised line holds sums, so its ratio is recomputed from them.
      return (i) => (cube.summarised ? (den[i] ? (factor * num[i]) / den[i] : null) : m.values[i] === m.values[i] ? m.values[i] : null)
    }
    if (m.counts) return (i) => (m.counts[i] ? m.values[i] / m.counts[i] : null)
    return (i) => (m.values[i] === m.values[i] ? m.values[i] : null)
  }
  if (col.kind === 'dimension') {
    const d = cube.dimensions.find((x) => x.name === col.name)
    return (i) => (d.codes[i] < 0 ? null : d.dict[d.codes[i]])
  }
  const e = cube.extras?.find((x) => x.name === col.name)
  return (i) => e?.values[i] ?? null
}

export function maskedIndexes(mask) {
  const out = []
  for (let i = 0; i < mask.length; i++) if (mask[i]) out.push(i)
  return out
}

export function toCsv(cube, indexes) {
  const cols = cube.columns.map((c) => ({ col: c, get: columnAccessor(cube, c) }))
  const esc = (v) => {
    if (v == null) return ''
    const s = String(v)
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  const lines = [cols.map((c) => esc(c.col.name)).join(',')]
  for (const i of indexes) {
    lines.push(cols.map(({ col, get }) => esc(col.kind === 'date' ? fmtIso(get(i)) : get(i))).join(','))
  }
  return lines.join('\n')
}
