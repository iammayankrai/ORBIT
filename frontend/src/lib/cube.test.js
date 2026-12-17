import { describe, expect, it } from 'vitest'
import {
  ROWS_MEASURE,
  aggregate,
  buildCube,
  compare,
  defaultRange,
  findDim,
  findMeasure,
  groupBy,
  makeMask,
  pickPrimary,
  priorWindow,
  rangePresets,
  realMeasures,
  rowsIn,
  shiftMonths,
  timeSeries,
  toCsv,
  maskedIndexes,
} from './cube.js'
import { buildInsights } from './insights.js'

const day = (y, m, d) => Date.UTC(y, m - 1, d) / 86_400_000

// One row per day for 2024, alternating North / South. Revenue is 100 a day
// in the first half of the year and 200 a day in the second half.
function dailyDataset() {
  const start = day(2024, 1, 1)
  const n = 366
  const dates = Array.from({ length: n }, (_, i) => start + i)
  const revenue = dates.map((d) => (d < day(2024, 7, 1) ? 100 : 200))
  return {
    mode: 'rows',
    n,
    total_rows: n,
    date: { name: 'Date', values: dates },
    measures: [
      { name: 'Revenue', role: 'revenue', unit: 'currency', agg: 'sum', values: revenue },
      { name: 'Rating', role: 'measure', unit: 'number', agg: 'avg', values: dates.map((_, i) => (i % 2 ? 4 : 2)) },
    ],
    dimensions: [{ name: 'Region', role: 'region', dict: ['North', 'South'], codes: dates.map((_, i) => i % 2) }],
    extras: [],
    columns: [
      { name: 'Date', kind: 'date' },
      { name: 'Region', kind: 'dimension' },
      { name: 'Revenue', kind: 'measure' },
    ],
    profile: [],
  }
}

function tiny(overrides = {}) {
  return {
    mode: 'rows',
    n: 4,
    total_rows: 4,
    date: null,
    measures: [{ name: 'Sales', role: 'revenue', unit: 'currency', agg: 'sum', values: [10, null, 30, 40] }],
    dimensions: [{ name: 'Team', role: 'entity', dict: ['A', null], codes: [0, 0, 1, -1] }],
    extras: [{ name: 'Note', values: ['plain', 'has,comma', 'has "quote"', null] }],
    columns: [
      { name: 'Team', kind: 'dimension' },
      { name: 'Sales', kind: 'measure' },
      { name: 'Note', kind: 'text' },
    ],
    profile: [],
    ...overrides,
  }
}

describe('buildCube', () => {
  it('adds a row-count measure and labels blank categories', () => {
    const cube = buildCube(tiny())
    expect(cube.measures.at(-1).name).toBe(ROWS_MEASURE)
    expect(realMeasures(cube).map((m) => m.name)).toEqual(['Sales'])
    expect(findDim(cube, 'Team').dict).toEqual(['A', '(blank)'])
    expect(Number.isNaN(findMeasure(cube, 'Sales').values[1])).toBe(true)
  })

  it('reads the date span and spacing', () => {
    const cube = buildCube(dailyDataset())
    expect(cube.dateMin).toBe(day(2024, 1, 1))
    expect(cube.dateMax).toBe(day(2024, 12, 31))
    expect(cube.granularity).toBe(1)
  })

  it('prefers an actual over a planned measure as the primary', () => {
    const ds = tiny({
      measures: [
        { name: 'Planned Qty', role: 'quantity', unit: 'number', agg: 'sum', values: [1, 1, 1, 1] },
        { name: 'Actual Qty', role: 'quantity', unit: 'number', agg: 'sum', values: [1, 1, 1, 1] },
      ],
    })
    expect(pickPrimary(buildCube(ds)).name).toBe('Actual Qty')
  })
})

describe('aggregation', () => {
  it('sums, skipping missing values', () => {
    const cube = buildCube(tiny())
    expect(aggregate(cube, makeMask(cube, null), findMeasure(cube, 'Sales'))).toBe(80)
  })

  it('averages by row, not by group', () => {
    const cube = buildCube(dailyDataset())
    expect(aggregate(cube, makeMask(cube, null), findMeasure(cube, 'Rating'))).toBe(3)
  })

  it('computes a ratio measure from its parts', () => {
    const ds = tiny({
      measures: [{ name: 'Unit Price', role: 'measure', unit: 'currency', agg: 'ratio', factor: 1, num: 'Value', den: 'Qty', values: [5, 5, 10, 10], num_values: [10, 20, 30, 40], den_values: [2, 4, 3, 1] }],
    })
    const cube = buildCube(ds)
    expect(aggregate(cube, makeMask(cube, null), findMeasure(cube, 'Unit Price'))).toBe(10) // 100 / 10, not the mean of the rows
  })

  it('scales a sample back up for totals but not for averages', () => {
    const ds = tiny({ mode: 'sampled', total_rows: 40, measures: [{ name: 'Sales', role: 'revenue', unit: 'currency', agg: 'sum', values: [10, 10, 10, 10] }, { name: 'Score', role: 'measure', unit: 'number', agg: 'avg', values: [1, 2, 3, 4] }] })
    const cube = buildCube(ds)
    const mask = makeMask(cube, null)
    expect(aggregate(cube, mask, findMeasure(cube, 'Sales'))).toBe(400)
    expect(aggregate(cube, mask, findMeasure(cube, 'Score'))).toBe(2.5)
    expect(rowsIn(cube, mask)).toBe(40)
  })

  it('counts the rows a summarised line stands for', () => {
    const cube = buildCube(tiny({ mode: 'summarised', total_rows: 100, weights: [10, 20, 30, 40] }))
    expect(rowsIn(cube, makeMask(cube, { dims: { Team: new Set([0]) } }))).toBe(30)
  })

  it('takes the latest snapshot, not the sum of every snapshot', () => {
    const ds = tiny({
      date: { name: 'Month', values: [day(2024, 1, 1), day(2024, 2, 1), day(2024, 2, 1), day(2024, 1, 1)] },
      measures: [{ name: 'Stock', role: 'quantity', unit: 'number', agg: 'snapshot', values: [5, 7, 9, 100] }],
      dimensions: [],
    })
    const cube = buildCube(ds)
    expect(aggregate(cube, makeMask(cube, null), findMeasure(cube, 'Stock'))).toBe(16) // February only
  })

  it('groups by a dimension, largest first, leaving out rows with no category', () => {
    const cube = buildCube(tiny())
    const groups = groupBy(cube, makeMask(cube, null), findDim(cube, 'Team'), findMeasure(cube, 'Sales'))
    expect(groups.map((g) => [g.name, g.value])).toEqual([
      ['(blank)', 30],
      ['A', 10],
    ])
  })
})

describe('filters', () => {
  it('combines a date range with category filters', () => {
    const cube = buildCube(dailyDataset())
    const january = [day(2024, 1, 1), day(2024, 1, 31)]
    expect(rowsIn(cube, makeMask(cube, { range: january, dims: {} }))).toBe(31)
    const north = { range: january, dims: { Region: new Set([0]) } }
    expect(rowsIn(cube, makeMask(cube, north))).toBe(16)
    // A chart filtering on its own dimension still shows every member.
    expect(rowsIn(cube, makeMask(cube, north, { skipDim: 'Region' }))).toBe(31)
  })
})

describe('periods', () => {
  it('keeps a month end a month end when shifting', () => {
    expect(shiftMonths(day(2024, 3, 31), -1)).toBe(day(2024, 2, 29))
    expect(shiftMonths(day(2024, 1, 15), 1)).toBe(day(2024, 2, 15))
  })

  it('compares whole months with the months before them', () => {
    const cube = buildCube(dailyDataset())
    const prior = priorWindow(cube, { range: [day(2024, 10, 1), day(2024, 12, 31)] })
    expect(prior.range).toEqual([day(2024, 7, 1), day(2024, 9, 30)])
    expect(prior.coverage).toBe(1)
  })

  it('compares any other range with the same number of days before it', () => {
    const cube = buildCube(dailyDataset())
    const prior = priorWindow(cube, { range: [day(2024, 3, 10), day(2024, 3, 19)] })
    expect(prior.range).toEqual([day(2024, 2, 29), day(2024, 3, 9)])
  })

  it('opens on the latest half of a one-year file', () => {
    const cube = buildCube(dailyDataset())
    expect(defaultRange(cube)).toEqual([day(2024, 7, 1), day(2024, 12, 31)])
    expect(rangePresets(cube).map((p) => p.id)).toEqual(['all', '6m', '3m', '1m'])
  })

  it('reports the change against the previous period', () => {
    const cube = buildCube(dailyDataset())
    const result = compare(cube, { range: defaultRange(cube), dims: {} }, findMeasure(cube, 'Revenue'))
    expect(result.current).toBe(184 * 200)
    expect(result.prior).toBe(182 * 100)
    expect(result.delta).toBeCloseTo(((184 * 200 - 182 * 100) / (182 * 100)) * 100)
  })

  it('makes no comparison when the data does not cover the previous period', () => {
    const cube = buildCube(dailyDataset())
    const result = compare(cube, { range: [day(2024, 1, 1), day(2024, 6, 30)], dims: {} }, findMeasure(cube, 'Revenue'))
    expect(result.prior).toBeNull()
    expect(result.delta).toBeNull()
  })
})

describe('time series', () => {
  it('buckets by month and flags a month the range only partly covers', () => {
    const cube = buildCube(dailyDataset())
    const range = [day(2024, 11, 1), day(2024, 12, 15)]
    const series = timeSeries(cube, makeMask(cube, { range, dims: {} }), findMeasure(cube, 'Revenue'), 'month', range)
    expect(series.map((p) => p.value)).toEqual([30 * 200, 15 * 200])
    expect(series[0].partial).toBeNull()
    expect(series[1].partial).toEqual({ from: day(2024, 12, 1), to: day(2024, 12, 15) })
  })
})

describe('toCsv', () => {
  it('quotes commas and quotes, and leaves missing cells empty', () => {
    const cube = buildCube(tiny())
    const mask = makeMask(cube, null)
    expect(toCsv(cube, maskedIndexes(mask)).split('\n')).toEqual(['Team,Sales,Note', 'A,10,plain', 'A,,"has,comma"', '(blank),30,"has ""quote"""', ',40,'])
  })
})

describe('buildInsights', () => {
  it('leads with the headline change and never repeats itself', () => {
    const cube = buildCube(dailyDataset())
    const insights = buildInsights(cube, { range: defaultRange(cube), dims: {} }, findMeasure(cube, 'Revenue'))
    expect(insights[0].type).toBe('positive')
    expect(insights[0].text).toMatch(/^Revenue is .* up /)
    expect(new Set(insights.map((i) => i.text)).size).toBe(insights.length)
    expect(insights.length).toBeLessThanOrEqual(7)
  })

  it('treats a rising cost as bad news', () => {
    const ds = dailyDataset()
    ds.measures[0] = { ...ds.measures[0], name: 'Cost', role: 'cost' }
    const cube = buildCube(ds)
    expect(buildInsights(cube, { range: defaultRange(cube), dims: {} }, findMeasure(cube, 'Cost'))[0].type).toBe('negative')
  })

  it('falls back to a plain total when there is nothing to compare with', () => {
    const cube = buildCube(tiny())
    const insights = buildInsights(cube, { range: null, dims: {} }, findMeasure(cube, 'Sales'))
    expect(insights[0].text).toMatch(/^Sales totals /)
  })
})
