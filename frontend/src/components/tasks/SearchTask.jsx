import { useRef, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { promptText } from './taskText'
import { useTaps } from './useTaps'

// Visual search: tap the target in the image. Only the first tap counts.
export default function SearchTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const boxRef = useRef(null)
  const { record, taps } = useTaps(challengeData)
  const [mark, setMark] = useState(null)

  const onPointerDown = (e) => {
    if (disabled || mark) return
    const tap = record(e, boxRef.current)
    setMark(tap)
    onSubmit({ taps: taps() })
  }

  const { w, h } = challengeData.canvas
  return (
    <div className="w-full max-w-md mx-auto flex flex-col items-center gap-4">
      <p className="text-center text-lg font-medium" dir="auto" data-testid="task-prompt">
        {promptText(t, challengeData)}
      </p>
      <div
        ref={boxRef}
        onPointerDown={onPointerDown}
        className="relative w-full aspect-square rounded-xl overflow-hidden border border-[#2a2a38] touch-none cursor-crosshair"
      >
        <img src={`data:image/png;base64,${challengeData.images[0]}`} alt="" draggable={false} className="w-full h-full select-none" />
        {mark && (
          <span
            className="absolute w-8 h-8 -ml-4 -mt-4 rounded-full border-2 border-accent pointer-events-none"
            style={{ left: `${(mark.x / w) * 100}%`, top: `${(mark.y / h) * 100}%` }}
          />
        )}
      </div>
    </div>
  )
}
