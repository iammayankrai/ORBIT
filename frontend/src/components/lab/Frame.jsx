import { RotateCcw } from 'lucide-react'

// The window every demo sits in: a title bar with the usual three dots, a
// title, and room on the right for a status or a restart button.
export default function Frame({ title, right, className = '', children }) {
  return (
    <div className={`flex flex-col overflow-hidden rounded-2xl border border-line-strong bg-paper shadow-card ${className}`}>
      <div className="flex items-center gap-1.5 border-b border-line bg-card-alt px-3.5 py-2.5">
        <span className="h-2.5 w-2.5 rounded-full bg-negative/70" aria-hidden="true" />
        <span className="h-2.5 w-2.5 rounded-full bg-warning/80" aria-hidden="true" />
        <span className="h-2.5 w-2.5 rounded-full bg-positive/80" aria-hidden="true" />
        <span className="ml-2.5 min-w-0 flex-1 truncate font-mono text-[11.5px] text-ink-faint">{title}</span>
        {right}
      </div>
      {children}
    </div>
  )
}

export function Restart({ onClick, label = 'Restart', disabled = false }) {
  return (
    <button type="button" onClick={onClick} disabled={disabled} className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-line bg-card px-2.5 py-1 text-[11.5px] font-medium text-ink-soft transition-colors hover:border-line-strong hover:text-ink disabled:opacity-40">
      <RotateCcw size={12} aria-hidden="true" /> {label}
    </button>
  )
}

// Three bouncing dots: "the other side is typing".
export function Typing({ className = '' }) {
  return (
    <span className={`inline-flex items-center gap-1 ${className}`} role="status" aria-label="Typing">
      {[0, 1, 2].map((i) => (
        <span key={i} className="typing-dot h-1.5 w-1.5 rounded-full bg-ink-faint" style={{ '--i': i }} />
      ))}
    </span>
  )
}
