import { useEffect, useRef, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { promptText } from './taskText'
import { useTaps } from './useTaps'

// Reaction: after a random foreperiod a cue appears. Tap a green cue fast;
// leave a red (no-go) cue alone. Taps are recorded from the start, so a tap
// before the cue counts as anticipation. Auto-submits when the window closes.
export default function ReactionTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const boxRef = useRef(null)
  const { record, taps } = useTaps(challengeData)
  const [shown, setShown] = useState(false)
  const [done, setDone] = useState(false)
  const sentRef = useRef(false)
  const { foreperiod_ms: fp, window_ms: windowMs, cue, canvas } = challengeData

  const send = () => {
    if (sentRef.current) return
    sentRef.current = true
    setDone(true)
    onSubmit({ taps: taps() })
  }

  useEffect(() => {
    sentRef.current = false
    setShown(false)
    setDone(false)
    const a = setTimeout(() => setShown(true), fp)
    const b = setTimeout(send, fp + windowMs + 50)
    return () => {
      clearTimeout(a)
      clearTimeout(b)
    }
  }, [challengeData])

  const onPointerDown = (e) => {
    if (disabled || sentRef.current) return
    record(e, boxRef.current)
    send() // first tap ends the trial (early taps fail as anticipation)
  }

  return (
    <div className="w-full max-w-md mx-auto flex flex-col items-center gap-4">
      <p className="text-center text-lg font-medium" dir="auto" data-testid="task-prompt">
        {promptText(t, challengeData)}
      </p>
      <div
        ref={boxRef}
        onPointerDown={onPointerDown}
        className="relative w-full aspect-square rounded-xl bg-[#12121a] border border-[#2a2a38] touch-none select-none"
      >
        {!shown && !done && (
          <span className="absolute inset-0 flex items-center justify-center text-gray-500">{t('tasks.reaction.wait')}</span>
        )}
        {shown && !done && (
          <span
            className={`absolute rounded-full ${cue.kind === 'go' ? 'bg-[#66bb6a]' : 'bg-danger'}`}
            style={{
              left: `${((cue.x - cue.r) / canvas.w) * 100}%`,
              top: `${((cue.y - cue.r) / canvas.h) * 100}%`,
              width: `${((2 * cue.r) / canvas.w) * 100}%`,
              height: `${((2 * cue.r) / canvas.h) * 100}%`,
            }}
          />
        )}
      </div>
    </div>
  )
}
