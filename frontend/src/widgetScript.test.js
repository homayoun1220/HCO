import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { parseEmbedParams } from './embedProtocol'

// Evaluate the plain script as a browser would, with a CommonJS shim to
// get its exports (no window: auto-render is skipped).
const source = readFileSync(new URL('../public/widget/v1.js', import.meta.url), 'utf8')
const shim = { exports: {} }
new Function('module', source)(shim)
const HCO = shim.exports

describe('widget script (public/widget/v1.js)', () => {
  it('builds an iframe URL the embed page accepts', () => {
    const url = HCO._frameUrl('https://hco.example', { sitekey: 'site_0123456789abcdef01234567', identity: '0xAbC', lang: 'es', family: 'reasoning' },
      'https://shop.example', 'w_0123456789ab')
    const u = new URL(url)
    expect(u.origin + u.pathname).toBe('https://hco.example/embed')
    const p = parseEmbedParams(u.search)
    expect(p.errors).toEqual([])
    expect(p).toMatchObject({ origin: 'https://shop.example', identity: '0xAbC', lang: 'es', family: 'reasoning', wid: 'w_0123456789ab' })
  })

  it('only accepts messages from its own iframe on the HCO origin', () => {
    const frame = {}
    const data = { source: 'hco-widget', v: 1, wid: 'w1', type: 'success', token: 't' }
    expect(HCO._accept({ origin: 'https://hco.example', source: frame, data }, 'https://hco.example', frame, 'w1')).toBe(true)
    expect(HCO._accept({ origin: 'https://evil.example', source: frame, data }, 'https://hco.example', frame, 'w1')).toBe(false)
    expect(HCO._accept({ origin: 'https://hco.example', source: {}, data }, 'https://hco.example', frame, 'w1')).toBe(false)
    expect(HCO._accept({ origin: 'https://hco.example', source: frame, data: { ...data, wid: 'w2' } }, 'https://hco.example', frame, 'w1')).toBe(false)
    expect(HCO._accept({ origin: 'https://hco.example', source: frame, data: { ...data, v: 2 } }, 'https://hco.example', frame, 'w1')).toBe(false)
  })

  it('exposes a render function', () => {
    expect(typeof HCO.render).toBe('function')
    expect(HCO.version).toBe(1)
  })
})
