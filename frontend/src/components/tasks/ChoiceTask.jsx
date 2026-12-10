import { useEffect, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { promptText } from './taskText'

// Generic multiple-choice task: optional stimulus images (optionally shown only
// for `exposure_ms`), a prompt, and text or image options. Answer: {choice: i}.
export default function ChoiceTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const exposure = challengeData?.exposure_ms
  const [exposed, setExposed] = useState(!exposure)
  const [selected, setSelected] = useState(null)

  useEffect(() => {
    setSelected(null)
    if (!exposure) {
      setExposed(true)
      return undefined
    }
    setExposed(false)
    const id = setTimeout(() => setExposed(true), exposure)
    return () => clearTimeout(id)
  }, [challengeData, exposure])

  if (!challengeData) return null
  const images = challengeData.images ?? []
  const options = challengeData.options ?? []
  const imageOptions = options.some((o) => o.image)
  const showStimulus = !exposure || !exposed
  const showQuestion = !exposure || exposed
  const cols = options.length <= 4 ? 'grid-cols-2' : options.length <= 9 ? 'grid-cols-3' : 'grid-cols-4'

  const choose = (idx) => {
    if (disabled || selected !== null) return
    setSelected(idx)
    onSubmit({ choice: idx })
  }

  return (
    <div className="w-full max-w-xl mx-auto flex flex-col items-center gap-5">
      {showQuestion && (
        <p className="text-center text-lg font-medium text-white" dir="auto" data-testid="task-prompt">
          {promptText(t, challengeData)}
        </p>
      )}

      {challengeData.stimulus?.type === 'word' && (
        <p
          className="text-5xl md:text-6xl font-black tracking-wide uppercase py-6"
          style={{ color: `rgb(${challengeData.stimulus.ink_rgb.join(',')})` }}
          data-testid="stroop-word"
        >
          {t(`tasks.colors.${challengeData.stimulus.word}`)}
        </p>
      )}

      {images.length > 0 && (
        <div className={`flex gap-3 justify-center w-full ${images.length > 1 ? 'flex-row' : ''}`}>
          {images.map((b64, i) => (
            <div
              key={i}
              className="rounded-xl overflow-hidden border border-[#2a2a38] bg-[#12121a] flex-1 max-w-[320px] aspect-square"
            >
              {showStimulus ? (
                <img
                  src={`data:image/png;base64,${b64}`}
                  alt=""
                  draggable={false}
                  className="w-full h-full object-contain select-none"
                />
              ) : (
                <div className="w-full h-full flex items-center justify-center text-gray-600 text-sm">
                  {t('tasks.hidden')}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {showQuestion && (
        <div className={imageOptions ? `grid ${cols} gap-2 w-full` : 'flex flex-wrap justify-center gap-3 w-full'}>
          {options.map((opt, idx) => (
            <button
              key={idx}
              type="button"
              disabled={disabled}
              onClick={() => choose(idx)}
              className={`rounded-xl border-2 transition-colors ${
                selected === idx ? 'border-accent bg-accent/10' : 'border-[#2a2a38] hover:border-accent/60'
              } ${imageOptions ? 'p-1 aspect-square bg-[#12121a]' : 'min-w-[4.5rem] px-5 py-3 text-lg font-semibold bg-card'} ${
                disabled ? 'opacity-60' : ''
              }`}
            >
              {opt.image ? (
                <img src={`data:image/png;base64,${opt.image}`} alt={`${idx + 1}`} className="w-full h-full object-contain" draggable={false} />
              ) : opt.color_key ? (
                t(`tasks.colors.${opt.color_key}`)
              ) : opt.label_key ? (
                t(`tasks.labels.${opt.label_key}`)
              ) : (
                opt.label
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
