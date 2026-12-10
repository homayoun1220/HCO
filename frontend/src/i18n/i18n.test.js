import { describe, expect, it } from 'vitest'
import en from './en'
import es from './es'
import fa from './fa'
import {
  LANGUAGES,
  PUBLIC_LANGUAGES,
  PUBLIC_LANG_STORAGE_KEY,
  initialPublicLang,
  textDirection,
  translate,
} from './LanguageContext'

// Namespaces shown on the public self-test, results, leaderboard and widget.
const PUBLIC_NAMESPACES = ['selftest', 'leaderboard', 'tasks', 'perceptual', 'reasoning', 'timer', 'error', 'rateLimit', 'widget', 'publicLang']

function leaves(obj, prefix = '') {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === 'object' && !Array.isArray(v) ? leaves(v, `${prefix}${k}.`) : [[`${prefix}${k}`, v]],
  )
}
const placeholders = (v) => (Array.isArray(v) ? v.join(' ') : String(v)).match(/\{\{\w+\}\}/g)?.sort() ?? []

describe.each([['es', es], ['fa', fa]])('%s covers the public pages', (code, pack) => {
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
  it('the study still offers English and Spanish only', () => {
    expect(Object.keys(LANGUAGES)).toEqual(['en', 'es'])
    expect(Object.keys(PUBLIC_LANGUAGES)).toEqual(['en', 'es', 'fa'])
  })

  it('Persian is right-to-left', () => {
    expect(textDirection('fa')).toBe('rtl')
    expect(textDirection('en')).toBe('ltr')
    expect(textDirection('xx')).toBe('ltr')
  })

  it('translates Persian and falls back to English for study-only keys', () => {
    expect(translate('fa', 'widget.success')).toBe('برای این ساعت تأیید شد.')
    expect(translate('fa', 'consent.title')).toBe(translate('en', 'consent.title'))
    expect(translate('fa', 'widget.progress', { passed: 1, quota: 2 })).toBe('1 از 2 معما حل شد')
  })

  it('picks the public language: stored, then study choice, then browser', () => {
    const store = (o) => ({ getItem: (k) => o[k] ?? null })
    expect(initialPublicLang(store({ [PUBLIC_LANG_STORAGE_KEY]: 'fa', hco_lang: 'es' }), 'en-US')).toBe('fa')
    expect(initialPublicLang(store({ hco_lang: 'es' }), 'fa-IR')).toBe('es')
    expect(initialPublicLang(store({}), 'fa-IR')).toBe('fa')
    expect(initialPublicLang(store({}), 'es-ES')).toBe('es')
    expect(initialPublicLang(store({ [PUBLIC_LANG_STORAGE_KEY]: 'xx' }), 'de')).toBe('en')
    expect(initialPublicLang(null, undefined)).toBe('en')
  })
})
