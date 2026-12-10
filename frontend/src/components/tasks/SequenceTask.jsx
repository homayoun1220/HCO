import { useEffect, useRef, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { useA11y } from '../../A11yContext'
import { promptText } from './taskText'
import { useTaps } from './useTaps'
import { isActivateKey } from './keyboardCursor'

// Sequence memory: cells flash in order, then the player taps them back.
export default function SequenceTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const gridRef = useRef(null)
  const { record, recordAt, taps } = useTaps(challengeData)
  const { sequence, grid, flash_ms: flashMs, gap_ms: gapMs } = challengeData
  const [lit, setLit] = useState(null)
  const [playing, setPlaying] = useState(true)
  const [count, setCount] = useState(0)
  const sentRef = useRef(false)

  useEffect(() => {
    sentRef.current = false
    setCount(0)
    setPlaying(true)
    const timers = []
    sequence.forEach((cell, i) => {
      timers.push(setTimeout(() => setLit(cell), i * (flashMs + gapMs) + 400))
      timers.push(setTimeout(() => setLit(null), i * (flashMs + gapMs) + 400 + flashMs))
    })
    timers.push(setTimeout(() => setPlaying(false), sequence.length * (flashMs + gapMs) + 400))
    return () => timers.forEach(clearTimeout)
  }, [challengeData])

  const onPointerDown = (e) => {
    if (disabled || playing || sentRef.current) return
    const tap = record(e, gridRef.current)
    const size = challengeData.canvas.w / grid
    afterTap(Math.floor(tap.y / size) * grid + Math.floor(tap.x / size))
  }

  // Keyboard: each cell is a button; Enter/Space taps its centre.
  const onCellKey = (e, i) => {
    if (!isActivateKey(e.key)) return
    e.preventDefault()
    if (disabled || playing || sentRef.current) return
    const size = challengeData.canvas.w / grid
    recordAt(((i % grid) + 0.5) * size, (Math.floor(i / grid) + 0.5) * size)
    afterTap(i)
  }

  const afterTap = (cell) => {
    setLit(cell)
    setTimeout(() => setLit((c) => (c === cell ? null : c)), 150)
    const n = count + 1
    setCount(n)
    if (n >= sequence.length) {
      sentRef.current = true
      onSubmit({ taps: taps() })
    }
  }

  return (
    <div className="w-full max-w-sm mx-auto flex flex-col items-center gap-4">
      <p className="text-center text-lg font-medium" dir="auto" data-testid="task-prompt">
        {playing ? t('tasks.sequence.watch') : promptText(t, challengeData)}
      </p>
      <div
        ref={gridRef}
        onPointerDown={onPointerDown}
        className="grid w-full aspect-square gap-2 touch-none"
        style={{ gridTemplateColumns: `repeat(${grid}, 1fr)` }}
      >
        {Array.from({ length: grid * grid }, (_, i) => (
          <div
            key={i}
            role="button"
            tabIndex={playing ? -1 : 0}
            aria-disabled={playing || disabled}
            aria-label={t('tasks.a11y.cell', { r: Math.floor(i / grid) + 1, c: (i % grid) + 1 })}
            onKeyDown={(e) => onCellKey(e, i)}
            className={`rounded-lg transition-colors duration-75 ${lit === i ? 'bg-accent' : 'bg-[#2a2a38]'}`}
          />
        ))}
      </div>
      {!playing && (
        <p dir="auto" className="text-sm text-gray-400">
          {count} / {sequence.length}
        </p>
      )}
    </div>
  )
}
