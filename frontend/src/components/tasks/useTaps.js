import { useCallback, useEffect, useRef } from 'react'

// Records taps in the task's canvas coordinates, timed from when the task was
// shown. Answer format sent to the server: {taps: [{t, x, y}]}.
export function useTaps(challengeData) {
  const startRef = useRef(performance.now())
  const tapsRef = useRef([])

  useEffect(() => {
    startRef.current = performance.now()
    tapsRef.current = []
  }, [challengeData])

  const elapsed = useCallback(() => performance.now() - startRef.current, [])

  const record = useCallback(
    (event, element) => {
      const rect = element.getBoundingClientRect()
      const { w, h } = challengeData.canvas
      const tap = {
        t: Math.round(elapsed()),
        x: ((event.clientX - rect.left) / rect.width) * w,
        y: ((event.clientY - rect.top) / rect.height) * h,
      }
      tapsRef.current = [...tapsRef.current, tap]
      return tap
    },
    [challengeData, elapsed],
  )

  // A tap at canvas coordinates, for keyboard input (same answer format).
  const recordAt = useCallback(
    (x, y) => {
      const tap = { t: Math.round(elapsed()), x, y }
      tapsRef.current = [...tapsRef.current, tap]
      return tap
    },
    [elapsed],
  )

  return { record, recordAt, taps: () => tapsRef.current, elapsed }
}

