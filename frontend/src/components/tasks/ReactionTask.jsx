import { useEffect, useId, useRef, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { useA11y } from '../../A11yContext'
import { isActivateKey } from './keyboardCursor'
import { promptText } from './taskText'
import { useTaps } from './useTaps'

// Reaction: after a random foreperiod a cue appears. Tap a green cue fast;
// leave a red (no-go) cue alone. Taps are recorded from the start, so a tap
// before the cue counts as anticipation. Auto-submits when the window closes.
export default function ReactionTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const boxRef = useRef(null)
  const { record, recordAt, taps } = useTaps(challengeData)
  const { safePalette, active: a11yActive } = useA11y()
  const hintId = useId()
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

  // Keyboard: Space/Enter responds at the cue (or the centre before it shows,
  // which counts as anticipation, exactly like an early tap).
  const onKeyDown = (e) => {
    if (!isActivateKey(e.key)) return
    e.preventDefault()
    if (disabled || sentRef.current) return
    if (shown) recordAt(cue.x, cue.y)
    else recordAt(canvas.w / 2, canvas.h / 2)
    send()
  }

  const isGo = cue.kind === 'go'

  return (
    <div className="w-full max-w-md mx-auto flex flex-col items-center gap-4">
      <p className="text-center text-lg font-medium" dir="auto" data-testid="task-prompt">
        {promptText(t, challengeData)}
      </p>
      <div
        ref={boxRef}
        onPointerDown={onPointerDown}
        onKeyDown={onKeyDown}
        tabIndex={0}
        role="application"
        aria-label={`${t('tasks.a11y.board')}: ${promptText(t, challengeData)}`}
        aria-describedby={hintId}
        className="relative w-full aspect-square rounded-xl bg-[#12121a] border border-[#2a2a38] touch-none select-none"
      >
        {!shown && !done && (
          <span className="absolute inset-0 flex items-center justify-center text-gray-500">{t('tasks.reaction.wait')}</span>
        )}
        {shown && !done && (
          <span
            role="img"
            aria-label={t(isGo ? 'tasks.a11y.go' : 'tasks.a11y.stop')}
            className={`absolute flex items-center justify-center text-background font-black ${
              isGo ? 'bg-go rounded-full' : `bg-danger ${safePalette ? 'rounded-md' : 'rounded-full'}`
            }`}
            style={{
              left: `${((cue.x - cue.r) / canvas.w) * 100}%`,
              top: `${((cue.y - cue.r) / canvas.h) * 100}%`,
              width: `${((2 * cue.r) / canvas.w) * 100}%`,
              height: `${((2 * cue.r) / canvas.h) * 100}%`,
            }}
          >
            {safePalette && !isGo && <span aria-hidden="true" className="text-3xl leading-none">×</span>}
          </span>
        )}
      </div>
      {a11yActive && (
        <p id={hintId} dir="auto" className="text-xs text-gray-500 text-center">
          {t('tasks.a11y.reactionHint')}
        </p>
      )}
    </div>
  )
}
