import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import en from './en'
import es from './es'
import fa from './fa'

export const LANG_STORAGE_KEY = 'hco_lang'
export const LANGUAGES = {
  en: { code: 'en', label: 'English', flagSrc: '/flags/gb.svg', translations: en },
  es: { code: 'es', label: 'Español', flagSrc: '/flags/es.svg', translations: es },
}

// All translation packs. LANGUAGES (above) lists only the study's languages;
// Persian is offered on the public self-test and the embed widget only.
const TRANSLATIONS = { en, es, fa }

export const PUBLIC_LANGUAGES = {
  en: { code: 'en', label: 'English', dir: 'ltr' },
  es: { code: 'es', label: 'Español', dir: 'ltr' },
  fa: { code: 'fa', label: 'فارسی', dir: 'rtl' },
}
export const PUBLIC_LANG_STORAGE_KEY = 'hco_public_lang'

export function textDirection(lang) {
  return PUBLIC_LANGUAGES[lang]?.dir ?? 'ltr'
}

function getNested(obj, path) {
  return path.split('.').reduce((acc, key) => acc?.[key], obj)
}

function interpolate(str, vars = {}) {
  if (!str || typeof str !== 'string') return str
  return str.replace(/\{\{(\w+)\}\}/g, (_, key) => vars[key] ?? '')
}

export function translate(lang, key, vars) {
  const pack = TRANSLATIONS[lang] ?? en
  const value = getNested(pack, key) ?? getNested(en, key) ?? key
  return interpolate(value, vars)
}

const LanguageContext = createContext(null)

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(() => {
    const stored = localStorage.getItem(LANG_STORAGE_KEY)
    return stored === 'es' ? 'es' : stored === 'en' ? 'en' : null
  })

  const setLang = useCallback((code) => {
    localStorage.setItem(LANG_STORAGE_KEY, code)
    setLangState(code)
    document.documentElement.lang = code
  }, [])

  useEffect(() => {
    if (lang) document.documentElement.lang = lang
  }, [lang])

  const t = useCallback(
    (key, vars) => translate(lang ?? 'en', key, vars),
    [lang],
  )

  const value = useMemo(
    () => ({ lang, setLang, t, hasSelectedLanguage: lang !== null }),
    [lang, setLang, t],
  )

  return (
    <LanguageContext.Provider value={value}>
      {children}
    </LanguageContext.Provider>
  )
}

// Set <html lang dir> while mounted; restore the previous values after.
function useDocumentLanguage(code) {
  useEffect(() => {
    const el = document.documentElement
    const prev = { lang: el.lang, dir: el.dir }
    el.lang = code
    el.dir = textDirection(code)
    return () => {
      el.lang = prev.lang
      el.dir = prev.dir
    }
  }, [code])
}

function fixedValue(code, setLang) {
  return {
    lang: code,
    dir: textDirection(code),
    setLang,
    t: (key, vars) => translate(code, key, vars),
    hasSelectedLanguage: true,
  }
}

// A fixed language that is not persisted: for the embed widget, whose
// language comes from the embedding page and must not change the user's
// stored preference on the HCO site.
export function StaticLanguageProvider({ lang, children }) {
  const code = PUBLIC_LANGUAGES[lang] ? lang : 'en'
  useDocumentLanguage(code)
  const value = useMemo(() => fixedValue(code, () => {}), [code])
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function initialPublicLang(storage, navigatorLanguage) {
  const stored = storage?.getItem(PUBLIC_LANG_STORAGE_KEY)
  if (PUBLIC_LANGUAGES[stored]) return stored
  const study = storage?.getItem(LANG_STORAGE_KEY)
  if (study === 'en' || study === 'es') return study
  const nav = (navigatorLanguage || '').toLowerCase()
  if (nav.startsWith('fa')) return 'fa'
  if (nav.startsWith('es')) return 'es'
  return 'en'
}

// Language of the public pages (self-test, results, leaderboard): en, es or
// fa, stored apart from the study's choice so study pages stay as they are.
export function PublicLanguageProvider({ children }) {
  const [code, setCode] = useState(() => {
    try {
      return initialPublicLang(localStorage, navigator.language)
    } catch {
      return 'en'
    }
  })
  const setLang = useCallback((next) => {
    if (!PUBLIC_LANGUAGES[next]) return
    try {
      localStorage.setItem(PUBLIC_LANG_STORAGE_KEY, next)
    } catch {
      /* private mode */
    }
    setCode(next)
  }, [])
  useDocumentLanguage(code)
  const value = useMemo(() => fixedValue(code, setLang), [code, setLang])
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useLanguage() {
  const ctx = useContext(LanguageContext)
  if (!ctx) throw new Error('useLanguage must be used within LanguageProvider')
  return ctx
}

export function useT() {
  return useLanguage().t
}

export function familyKey(family) {
  return `families.${family}`
}
