// Decorative, content-free previews for the hero: a chat and a workflow,
// drawn in the same window frame as the dashboard preview they sit beside.

function Window({ children, className = '' }) {
  return (
    <div aria-hidden="true" className={`overflow-hidden rounded-2xl border border-line-strong bg-card shadow-lift ${className}`}>
      <div className="flex items-center gap-1.5 border-b border-line bg-card-alt px-3 py-2">
        <span className="h-2 w-2 rounded-full bg-negative/70" />
        <span className="h-2 w-2 rounded-full bg-warning/80" />
        <span className="h-2 w-2 rounded-full bg-positive/80" />
        <span className="ml-3 h-4 w-28 rounded-full bg-line" />
      </div>
      {children}
    </div>
  )
}

const BUBBLES = [
  ['bot', 64],
  ['me', 42],
  ['bot', 78],
  ['bot', 50],
  ['me', 34],
  ['bot', 70],
]

export function ChatPreview({ className = '' }) {
  return (
    <Window className={className}>
      <div className="flex flex-col gap-2.5 p-4">
        {BUBBLES.map(([who, w], i) => (
          <span key={i} className={`flex h-7 items-center rounded-2xl px-3 ${who === 'me' ? 'self-end rounded-br-md' : 'self-start rounded-bl-md border border-line'}`} style={{ width: `${w}%`, background: who === 'me' ? 'var(--s7)' : 'var(--card-alt)' }}>
            <span className="h-1.5 w-full rounded-full" style={{ background: who === 'me' ? 'rgb(255 255 255 / 0.55)' : 'var(--line-strong)' }} />
          </span>
        ))}
        <span className="mt-1 flex h-8 items-center gap-2 rounded-full border border-line px-3">
          <span className="h-1.5 flex-1 rounded-full bg-line" />
          <span className="h-4 w-4 rounded-full" style={{ background: 'var(--s7)' }} />
        </span>
      </div>
    </Window>
  )
}

const NODES = [
  [10, 50, 'var(--s4)'],
  [38, 50, 'var(--s4)'],
  [66, 24, 'var(--s3)'],
  [66, 76, 'var(--line-strong)'],
  [90, 24, 'var(--s3)'],
]
const LINKS = ['M10 50 H38', 'M38 50 C52 50, 52 24, 66 24', 'M38 50 C52 50, 52 76, 66 76', 'M66 24 H90']

export function FlowPreview({ className = '' }) {
  return (
    <Window className={className}>
      <div className="relative h-[214px]" style={{ backgroundImage: 'radial-gradient(var(--line) 1px, transparent 1px)', backgroundSize: '14px 14px' }}>
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full">
          {LINKS.map((d, i) => (
            <path key={d} d={d} fill="none" stroke={i === 2 ? 'var(--line-strong)' : 'var(--s4)'} strokeWidth="2" strokeDasharray={i === 2 ? undefined : '6 5'} className={i === 2 ? '' : 'flow-edge'} vectorEffect="non-scaling-stroke" />
          ))}
        </svg>
        {NODES.map(([x, y, color], i) => (
          <span key={i} className="absolute flex h-10 w-[21%] -translate-x-1/2 -translate-y-1/2 items-center gap-1.5 rounded-lg border border-line-strong bg-card px-2" style={{ left: `${x}%`, top: `${y}%` }}>
            <span className="h-3.5 w-3.5 shrink-0 rounded" style={{ background: color }} />
            <span className="h-1.5 flex-1 rounded-full bg-line-strong" />
          </span>
        ))}
      </div>
    </Window>
  )
}
