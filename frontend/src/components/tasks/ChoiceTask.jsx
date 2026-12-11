import { useEffect, useState } from 'react'
import { useT } from '../../i18n/LanguageContext'
import { useA11y } from '../../A11yContext'
import { promptText } from './taskText'
import { toAsciiDigits } from '../../digits'

// Generic multiple-choice task: optional stimulus images (optionally shown only
// for `exposure_ms`), a prompt, and text or image options. Answer: {choice: i}.
export default function ChoiceTask({ challengeData, onSubmit, disabled }) {
  const t = useT()
  const { active: a11yActive } = useA11y()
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

  // Keyboard: digit keys 1-9 pick an option (Tab + Enter also works).
  useEffect(() => {
    if (!a11yActive || !showQuestion || disabled || selected !== null) return undefined
    const onKey = (e) => {
      if (e.altKey || e.ctrlKey || e.metaKey) return
      if (e.target?.tagName === 'INPUT' || e.target?.tagName === 'TEXTAREA') return
      const n = Number(toAsciiDigits(e.key))
      if (Number.isInteger(n) && n >= 1 && n <= Math.min(9, options.length)) {
        e.preventDefault()
        choose(n - 1)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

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
              aria-label={opt.image ? t('tasks.a11y.option', { n: idx + 1, total: options.length }) : undefined}
              aria-keyshortcuts={idx < 9 ? String(idx + 1) : undefined}
              className={`rounded-xl border-2 transition-colors ${
                selected === idx ? 'border-accent bg-accent/10' : 'border-[#2a2a38] hover:border-accent/60'
              } ${imageOptions ? 'p-1 aspect-square bg-[#12121a]' : 'min-w-[4.5rem] px-5 py-3 text-lg font-semibold bg-card'} ${
                disabled ? 'opacity-60' : ''
              }`}
            >
              {opt.image ? (
                <img src={`data:image/png;base64,${opt.image}`} alt="" className="w-full h-full object-contain" draggable={false} />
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
      {a11yActive && showQuestion && options.length > 1 && (
        <p dir="auto" className="text-xs text-gray-500 text-center">
          {t('tasks.a11y.choiceHint', { n: Math.min(9, options.length) })}
        </p>
      )}
    </div>
  )
}
