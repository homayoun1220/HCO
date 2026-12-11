import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { MotionConfig } from 'framer-motion'
import { DEFAULT_PREFS, loadPrefs, reducesMotion, savePrefs } from './a11yPrefs'

const A11yContext = createContext({
  prefs: DEFAULT_PREFS,
  setPrefs: () => {},
  reduceMotion: false,
  safePalette: false,
  systemReducedMotion: false,
  // false outside the provider: study pages keep their original behaviour
  // (no keyboard hints, no digit shortcuts).
  active: false,
})

function useSystemReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)'
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && window.matchMedia?.(query).matches)
  useEffect(() => {
    const mq = window.matchMedia?.(query)
    if (!mq) return undefined
    const on = () => setReduced(mq.matches)
    mq.addEventListener?.('change', on)
    return () => mq.removeEventListener?.('change', on)
  }, [])
  return Boolean(reduced)
}

// Public pages and the widget: applies the person's accessibility
// preferences (classes on <html>, framer-motion reduced motion) while
// mounted. `persist={false}` (widget) never writes to storage.
export function A11yProvider({ children, persist = true, initial }) {
  const system = useSystemReducedMotion()
  const [prefs, setPrefsState] = useState(() => initial ?? (persist ? loadPrefs(window.localStorage) : DEFAULT_PREFS))
  const setPrefs = useCallback(
    (next) => {
      setPrefsState((prev) => {
        const value = typeof next === 'function' ? next(prev) : { ...prev, ...next }
        if (persist) savePrefs(window.localStorage, value)
        return value
      })
    },
    [persist],
  )
  const reduceMotion = reducesMotion(prefs, system)
  const safePalette = prefs.palette === 'safe'

  useEffect(() => {
    const cl = document.documentElement.classList
    cl.add('hco-public')
    cl.toggle('hco-reduce-motion', reduceMotion)
    cl.toggle('hco-palette-safe', safePalette)
    return () => {
      cl.remove('hco-public', 'hco-reduce-motion', 'hco-palette-safe')
    }
  }, [reduceMotion, safePalette])

  const value = useMemo(
    () => ({ prefs, setPrefs, reduceMotion, safePalette, systemReducedMotion: system, active: true }),
    [prefs, setPrefs, reduceMotion, safePalette, system],
  )
  return (
    <A11yContext.Provider value={value}>
      <MotionConfig reducedMotion={reduceMotion ? 'always' : 'never'}>{children}</MotionConfig>
    </A11yContext.Provider>
  )
}

export function useA11y() {
  return useContext(A11yContext)
}
