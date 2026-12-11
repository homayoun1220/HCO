import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import en from './en'
import es from './es'

export const LANG_STORAGE_KEY = 'hco_lang'
export const LANGUAGES = {
  en: { code: 'en', label: 'English', flagSrc: '/flags/gb.svg', translations: en },
  es: { code: 'es', label: 'Español', flagSrc: '/flags/es.svg', translations: es },
}

const TRANSLATIONS = { en, es }

export const PUBLIC_LANGUAGES = {
  en: { code: 'en', label: 'English' },
  es: { code: 'es', label: 'Español' },
}
export const PUBLIC_LANG_STORAGE_KEY = 'hco_public_lang'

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

// Set <html lang> while mounted; restore the previous value after.
function useDocumentLanguage(code) {
  useEffect(() => {
    const el = document.documentElement
    const prev = el.lang
    el.lang = code
    return () => {
      el.lang = prev
    }
  }, [code])
}

function fixedValue(code, setLang) {
  return {
    lang: code,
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

// Stored public choice, then the study's choice, otherwise English.
export function initialPublicLang(storage) {
  const stored = storage?.getItem(PUBLIC_LANG_STORAGE_KEY)
  if (PUBLIC_LANGUAGES[stored]) return stored
  const study = storage?.getItem(LANG_STORAGE_KEY)
  if (study === 'en' || study === 'es') return study
  return 'en'
}

// Language of the public pages (self-test, results, leaderboard): en or es,
// stored apart from the study's choice so study pages stay as they are.
export function PublicLanguageProvider({ children }) {
  const [code, setCode] = useState(() => {
    try {
      return initialPublicLang(localStorage)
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
