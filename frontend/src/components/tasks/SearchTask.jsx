import { useCallback, useId, useRef, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { useA11y } from '../../A11yContext'
import { promptText } from './taskText'
import { useTaps } from './useTaps'
import { CursorMark, useKeyboardCursor } from './keyboardCursor'

// Visual search: tap the target in the image. Only the first tap counts.
export default function SearchTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const { active: a11yActive } = useA11y()
  const boxRef = useRef(null)
  const { record, recordAt, taps } = useTaps(challengeData)
  const [mark, setMark] = useState(null)
  const hintId = useId()

  const onPointerDown = (e) => {
    if (disabled || mark) return
    const tap = record(e, boxRef.current)
    setMark(tap)
    onSubmit({ taps: taps() })
  }

  const { w, h } = challengeData.canvas
  const onKeyboardTap = useCallback(
    ({ x, y }) => {
      if (disabled || mark) return
      setMark(recordAt(x, y))
      onSubmit({ taps: taps() })
    },
    [disabled, mark, recordAt, onSubmit, taps],
  )
  const { cursor, onKeyDown } = useKeyboardCursor({ w, h, enabled: !disabled && !mark, onActivate: onKeyboardTap, resetKey: challengeData })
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
        className="relative w-full aspect-square rounded-xl overflow-hidden border border-[#2a2a38] touch-none cursor-crosshair"
      >
        <img src={`data:image/png;base64,${challengeData.images[0]}`} alt="" draggable={false} className="w-full h-full select-none" />
        {mark && (
          <span
            className="absolute w-8 h-8 -ml-4 -mt-4 rounded-full border-2 border-accent pointer-events-none"
            style={{ left: `${(mark.x / w) * 100}%`, top: `${(mark.y / h) * 100}%` }}
          />
        )}
        {!mark && <CursorMark cursor={cursor} w={w} h={h} />}
      </div>
      {a11yActive && (
        <p id={hintId} dir="auto" className="text-xs text-gray-500 text-center">
          {t('tasks.a11y.boardHint')}
        </p>
      )}
    </div>
  )
}
