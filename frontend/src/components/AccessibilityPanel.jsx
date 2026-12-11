import { useId } from 'react'
import { useA11y } from '../A11yContext'
import { useT } from '../i18n/LanguageContext'

// Accessibility options on the self-test intro. They change the look
// (palette, motion) and which tasks the server schedules.
export default function AccessibilityPanel({ families }) {
  const t = useT()
  const { prefs, setPrefs, reduceMotion, systemReducedMotion } = useA11y()
  const ids = { motion: useId(), palette: useId(), sr: useId() }

  const excluded = (families ?? [])
    .filter((f) => (f.modes ?? []).includes('self_test'))
    .filter((f) => {
      const a = f.accessibility ?? {}
      return (reduceMotion && !a.motion_free) || (prefs.palette === 'safe' && !a.color_independent) || (prefs.screenReader && !a.screen_reader)
    })
    .map((f) => t(`tasks.families.${f.name}`))

  const toggleMotion = (on) => setPrefs({ motion: on === systemReducedMotion ? 'system' : on ? 'reduce' : 'full' })

  return (
    <section className="mb-8 rounded-xl border border-[#2a2a38] bg-card/60 p-4" aria-labelledby={`${ids.motion}-title`} data-testid="a11y-panel">
      <h2 id={`${ids.motion}-title`} className="text-lg font-semibold mb-3">{t('selftest.a11y.title')}</h2>
      <Option id={ids.motion} checked={reduceMotion} onChange={toggleMotion} label={t('selftest.a11y.motion')} hint={t('selftest.a11y.motionHint')} />
      <Option id={ids.palette} checked={prefs.palette === 'safe'} onChange={(on) => setPrefs({ palette: on ? 'safe' : 'default' })}
        label={t('selftest.a11y.palette')} hint={t('selftest.a11y.paletteHint')} />
      <Option id={ids.sr} checked={prefs.screenReader} onChange={(on) => setPrefs({ screenReader: on })}
        label={t('selftest.a11y.screenReader')} hint={t('selftest.a11y.screenReaderHint')} />
      <p className="text-sm text-gray-400 mt-3">{t('selftest.a11y.keyboard')}</p>
      {excluded.length > 0 && (
        <p className="text-sm text-gray-300 mt-2" role="status" data-testid="a11y-excluded">
          {t('selftest.a11y.excluded', { list: excluded.join(', ') })}
        </p>
      )}
      <p className="text-xs text-gray-500 mt-2">{t('selftest.a11y.notAccessible')}</p>
    </section>
  )
}

function Option({ id, checked, onChange, label, hint }) {
  return (
    <div className="flex items-start gap-3 py-1.5">
      <input
        id={id}
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        aria-describedby={`${id}-hint`}
        className="mt-1 h-5 w-5 accent-accent shrink-0"
      />
      <label htmlFor={id} className="text-sm">
        <span className="font-medium text-white">{label}</span>
        <span id={`${id}-hint`} className="block text-gray-400">
          {hint}
        </span>
      </label>
    </div>
  )
}
