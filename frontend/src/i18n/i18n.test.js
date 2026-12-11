import { describe, expect, it } from 'vitest'
import en from './en'
import es from './es'
import {
  LANGUAGES,
  PUBLIC_LANGUAGES,
  PUBLIC_LANG_STORAGE_KEY,
  initialPublicLang,
  translate,
} from './LanguageContext'

// Namespaces shown on the public self-test, results, leaderboard and widget.
const PUBLIC_NAMESPACES = ['site', 'selftest', 'leaderboard', 'tasks', 'perceptual', 'reasoning', 'timer', 'error', 'rateLimit', 'widget', 'publicLang']

function leaves(obj, prefix = '') {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' && !Array.isArray(v) ? leaves(v, `${prefix}${k}.`) : [[`${prefix}${k}`, v]],
  )
}
const placeholders = (v) => (Array.isArray(v) ? v.join(' ') : String(v)).match(/\{\{\w+\}\}/g)?.sort() ?? []

describe.each([['es', es]])('%s covers the public pages', (code, pack) => {
  for (const ns of PUBLIC_NAMESPACES) {
    it(`${ns}: every key, same placeholders`, () => {
      for (const [key, value] of leaves(en[ns], `${ns}.`)) {
        const other = key.split('.').reduce((o, k) => o?.[k], pack)
        expect(other, `${code} missing ${key}`).toBeDefined()
        expect(placeholders(other), key).toEqual(placeholders(value))
        if (Array.isArray(value)) expect(other.length, key).toBe(value.length)
      }
    })
  }
})

describe('languages', () => {
  it('the study and the public pages offer English and Spanish only', () => {
    expect(Object.keys(LANGUAGES)).toEqual(['en', 'es'])
    expect(Object.keys(PUBLIC_LANGUAGES)).toEqual(['en', 'es'])
  })

  it('falls back to English for unknown languages, including Persian', () => {
    expect(translate('fa', 'widget.success')).toBe(translate('en', 'widget.success'))
    expect(translate('xx', 'widget.progress', { passed: 1, quota: 2 })).toBe(translate('en', 'widget.progress', { passed: 1, quota: 2 }))
  })

  it('picks the public language: stored, then study choice, then English', () => {
    const store = (o) => ({ getItem: (k) => o[k] ?? null })
    expect(initialPublicLang(store({ [PUBLIC_LANG_STORAGE_KEY]: 'es', hco_lang: 'en' }))).toBe('es')
    expect(initialPublicLang(store({ hco_lang: 'es' }))).toBe('es')
    expect(initialPublicLang(store({}))).toBe('en')
    // A Persian choice stored before fa was removed falls back to English.
    expect(initialPublicLang(store({ [PUBLIC_LANG_STORAGE_KEY]: 'fa' }))).toBe('en')
    expect(initialPublicLang(store({ [PUBLIC_LANG_STORAGE_KEY]: 'xx' }))).toBe('en')
    expect(initialPublicLang(null)).toBe('en')
  })
})
