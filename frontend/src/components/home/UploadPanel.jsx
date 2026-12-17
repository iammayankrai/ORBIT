import { useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, UploadCloud } from 'lucide-react'
import { motion } from 'framer-motion'
import { SPRING_SOFT } from '../../motion/tokens.js'
import { useLimits } from '../../services/dataService.js'
import { useDataset } from '../../state/DatasetContext.jsx'

const ACCEPTED = ['.csv', '.xlsx', '.xls']

// Drop a file -> kick off the analysis -> jump straight into the dashboard
// workspace, which shows its own progress. Only client-side validation lives
// here; server errors are shown by the workspace.
export default function UploadPanel({ className = '', id }) {
  const { loadFile } = useDataset()
  const maxMb = useLimits().max_upload_mb
  const navigate = useNavigate()
  const inputRef = useRef(null)
  const [drag, setDrag] = useState(false)
  const [error, setError] = useState('')

  function handleFiles(list) {
    const file = list?.[0]
    if (!file) return
    if (!ACCEPTED.some((ext) => file.name.toLowerCase().endsWith(ext))) {
      setError('Please choose a .csv, .xlsx or .xls file.')
      return
    }
    if (file.size > maxMb * 1024 * 1024) {
      setError(`That file is larger than the ${maxMb} MB limit.`)
      return
    }
    setError('')
    loadFile(file)
    navigate('/dashboard')
  }

  return (
    <div id={id} className={`scroll-mt-28 ${className}`}>
      <motion.div
        animate={{ scale: drag ? 1.025 : 1 }}
        transition={SPRING_SOFT}
        role="button"
        tabIndex={0}
        aria-label="Upload an Excel or CSV file"
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          handleFiles(e.dataTransfer.files)
        }}
        className={`group flex cursor-pointer flex-col items-center gap-3 rounded-[28px] border-2 border-dashed px-8 py-9 text-center transition-all duration-200 ${drag ? 'border-accent bg-accent-soft' : 'border-line-strong bg-card/70 hover:border-accent/60 hover:bg-card'}`}
      >
        <input ref={inputRef} type="file" accept=".csv,.xlsx,.xls" className="sr-only" onChange={(e) => handleFiles(e.target.files)} />
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-accent-soft text-accent-dark transition-transform group-hover:scale-105">
          <UploadCloud size={22} aria-hidden="true" className={drag ? 'animate-bounce' : ''} />
        </span>
        <div>
          <p className="text-[17px] font-semibold text-ink">Drop an Excel or CSV here</p>
          <p className="mt-1 text-[13.5px] text-ink-faint">or click to browse · .xlsx .xls .csv · up to {maxMb} MB</p>
        </div>
        {error && (
          <motion.p initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: [-8, 7, -5, 3, 0] }} transition={{ duration: 0.5 }} className="flex items-center gap-2 rounded-full bg-negative/10 px-4 py-1.5 text-[13px] text-negative" role="alert" onClick={(e) => e.stopPropagation()}>
            <AlertTriangle size={14} aria-hidden="true" /> {error}
          </motion.p>
        )}
      </motion.div>
    </div>
  )
}
