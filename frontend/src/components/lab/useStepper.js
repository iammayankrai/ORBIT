import { useCallback, useEffect, useState } from 'react'

// Walks through a scripted demo one step at a time. `step` is how many steps
// have been shown; step `i` appears `delayOf(i)` ms after the one before it.
// It waits until `active` is true (the demo is on screen), and `replay()`
// starts it over. `delayOf` must be a stable function.
export default function useStepper(total, delayOf, active = true) {
  const [step, setStep] = useState(0)
  const running = active && step < total

  useEffect(() => {
    if (!running) return undefined
    const timer = setTimeout(() => setStep((s) => s + 1), delayOf(step))
    return () => clearTimeout(timer)
  }, [running, step, delayOf])

  const replay = useCallback(() => setStep(0), [])
  return { step, running, done: step >= total, replay }
}
