// Test helper: runs the dashboard's own engine (frontend/src/lib/cube.js) over
// a set of filter scenarios and prints what the KPI cards and breakdowns
// would show, as JSON. Driven by tests/test_dashboard_accuracy.py.
//
//   node dashboard_engine.mjs <dir> <name>...   reads <dir>/<name>.json
import { readFileSync } from 'node:fs'

const engine = await import(new URL('../../frontend/src/lib/cube.js', import.meta.url))
const { buildCube, rangePresets, defaultRange, compare, priorWindow, realMeasures, rankedDimensions, groupBy, makeMask, rowsIn, timeSeries } = engine

const [dir, ...names] = process.argv.slice(2)
const out = {}
for (const name of names) {
  const cube = buildCube(JSON.parse(readFileSync(`${dir}/${name}.json`, 'utf8')))
  const dims = rankedDimensions(cube)
  const all = { range: null, dims: {} }
  const scenarios = [{ id: 'default', filters: { range: defaultRange(cube), dims: {} } }]
  for (const p of rangePresets(cube)) scenarios.push({ id: `preset-${p.id}`, filters: { range: p.range, dims: {} } })
  if (cube.dateMax != null && cube.granularity < 28) {
    // A range that isn't whole months, so the day-for-day rule is exercised.
    scenarios.push({ id: 'custom-days', filters: { range: [cube.dateMax - 44, cube.dateMax - 3], dims: {} } })
  }
  for (const d of dims.slice(0, 2)) {
    const top = groupBy(cube, makeMask(cube, all), d, cube.measures[cube.measures.length - 1])[0]
    if (top) scenarios.push({ id: `default+${d.name}`, filters: { range: defaultRange(cube), dims: { [d.name]: new Set([top.code]) } }, dimFilter: { [d.name]: [top.name] } })
  }
  out[name] = {
    mode: cube.mode,
    default: defaultRange(cube),
    presets: rangePresets(cube).map((p) => ({ id: p.id, range: p.range })),
    scenarios: scenarios.map((s) => {
      const mask = makeMask(cube, s.filters)
      return {
        id: s.id,
        range: s.filters.range,
        dimFilter: s.dimFilter ?? {},
        rows: rowsIn(cube, mask),
        prior: priorWindow(cube, s.filters),
        measures: realMeasures(cube).map((m) => ({ name: m.name, agg: m.agg, ...compare(cube, s.filters, m) })),
        breakdown: dims[0] ? { dim: dims[0].name, groups: realMeasures(cube).map((m) => ({ measure: m.name, rows: groupBy(cube, mask, dims[0], m).map((g) => [g.name, g.value]) })) } : null,
        partial: cube.dateMax != null ? timeSeries(cube, mask, cube.measures[0], 'week', s.filters.range ?? [cube.dateMin, cube.dateMax]).filter((p) => p.partial).map((p) => p.key) : [],
      }
    }),
  }
}
console.log(JSON.stringify(out))
