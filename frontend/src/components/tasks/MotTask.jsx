import { useEffect, useRef, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { promptText } from './taskText'
import { useTaps } from './useTaps'

// Multiple-object tracking: cue (targets highlighted) -> motion from server
// keyframes -> select phase (tap the targets). Submits after `select` picks.
export default function MotTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const canvasRef = useRef(null)
  const { record, taps } = useTaps(challengeData)
  const [phase, setPhase] = useState('cue')
  const [picked, setPicked] = useState([])
  const sentRef = useRef(false)
  const { frames, fps, cue_ms: cueMs, track_ms: trackMs, radius, cued, canvas } = challengeData

  useEffect(() => {
    sentRef.current = false
    setPicked([])
    setPhase('cue')
    let raf
    const start = performance.now()
    const ctx = canvasRef.current.getContext('2d')
    const draw = (positions, highlight, picks = []) => {
      ctx.fillStyle = '#12121a'
      ctx.fillRect(0, 0, canvas.w, canvas.h)
      positions.forEach(([x, y], i) => {
        ctx.beginPath()
        ctx.arc(x, y, radius, 0, Math.PI * 2)
        ctx.fillStyle = highlight.includes(i) ? '#00d4aa' : picks.includes(i) ? '#ffca28' : '#9aa0b4'
        ctx.fill()
      })
    }
    const tick = () => {
      const el = performance.now() - start
      if (el < cueMs) {
        draw(frames[0], cued)
      } else if (el < cueMs + trackMs) {
        setPhase((p) => (p === 'cue' ? 'track' : p))
        const f = ((el - cueMs) / 1000) * fps
        const i = Math.min(Math.floor(f), frames.length - 2)
        const a = Math.min(f - i, 1)
        draw(frames[i].map(([x, y], k) => [x + (frames[i + 1][k][0] - x) * a, y + (frames[i + 1][k][1] - y) * a]), [])
      } else {
        draw(frames[frames.length - 1], [])
        setPhase('select')
        return
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [challengeData])

  useEffect(() => {
    if (phase !== 'select') return
    const ctx = canvasRef.current.getContext('2d')
    ctx.fillStyle = '#12121a'
    ctx.fillRect(0, 0, canvas.w, canvas.h)
    frames[frames.length - 1].forEach(([x, y], i) => {
      ctx.beginPath()
      ctx.arc(x, y, radius, 0, Math.PI * 2)
      ctx.fillStyle = picked.includes(i) ? '#ffca28' : '#9aa0b4'
      ctx.fill()
    })
  }, [phase, picked, frames, radius, canvas])

  const onPointerDown = (e) => {
    if (disabled || phase !== 'select' || sentRef.current) return
    const tap = record(e, canvasRef.current)
    const final = frames[frames.length - 1]
    let best = -1
    let bestD = radius * 1.8
    final.forEach(([x, y], i) => {
      const d = Math.hypot(x - tap.x, y - tap.y)
      if (d <= bestD) {
        best = i
        bestD = d
      }
    })
    if (best < 0 || picked.includes(best)) return
    const next = [...picked, best]
    setPicked(next)
    if (next.length >= challengeData.select) {
      sentRef.current = true
      onSubmit({ taps: taps() })
    }
  }

  return (
    <div className="w-full max-w-md mx-auto flex flex-col items-center gap-4">
      <p className="text-center text-lg font-medium" dir="auto" data-testid="task-prompt">
        {phase === 'cue'
          ? t('tasks.mot.cue', { n: challengeData.select })
          : phase === 'select'
            ? promptText(t, challengeData)
            : t('tasks.mot.track')}
      </p>
      <canvas
        ref={canvasRef}
        width={canvas.w}
        height={canvas.h}
        onPointerDown={onPointerDown}
        className="w-full aspect-square rounded-xl border border-[#2a2a38] touch-none"
      />
      {phase === 'select' && (
        <p dir="auto" className="text-sm text-gray-400">
          {picked.length} / {challengeData.select}
        </p>
      )}
    </div>
  )
}
