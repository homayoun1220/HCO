import { useCallback, useEffect, useState } from 'react'

// Keyboard alternative for tap boards: arrow keys move a cursor over the
// board in canvas coordinates (Shift = fine steps), Enter or Space taps there.
const MOVES = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }

export function moveCursor(cursor, key, fine, w, h) {
  const d = MOVES[key]
  if (!d) return null
  const step = (fine ? 1 / 48 : 1 / 16) * Math.min(w, h)
  const start = cursor ?? { x: w / 2, y: h / 2 }
  const clamp = (v, max) => Math.min(max, Math.max(0, v))
  return { x: clamp(start.x + d[0] * step, w), y: clamp(start.y + d[1] * step, h) }
}

export function isActivateKey(key) {
  return key === 'Enter' || key === ' ' || key === 'Spacebar'
}

export function useKeyboardCursor({ w, h, enabled, onActivate, resetKey }) {
  const [cursor, setCursor] = useState(null)
  useEffect(() => setCursor(null), [resetKey])

  const onKeyDown = useCallback(
    (e) => {
      if (!enabled) return
      if (isActivateKey(e.key)) {
        e.preventDefault()
        onActivate(cursor ?? { x: w / 2, y: h / 2 })
        return
      }
      const next = moveCursor(cursor, e.key, e.shiftKey, w, h)
      if (next) {
        e.preventDefault()
        setCursor(next)
      }
    },
    [enabled, cursor, w, h, onActivate],
  )
  return { cursor, onKeyDown }
}

// Crosshair shown where the keyboard cursor is.
export function CursorMark({ cursor, w, h }) {
  if (!cursor) return null
  return (
    <span
      aria-hidden="true"
      data-testid="keyboard-cursor"
      className="absolute w-10 h-10 -ml-5 -mt-5 pointer-events-none rounded-full border-2 border-dashed border-white mix-blend-difference"
      style={{ left: `${(cursor.x / w) * 100}%`, top: `${(cursor.y / h) * 100}%` }}
    />
  )
}
