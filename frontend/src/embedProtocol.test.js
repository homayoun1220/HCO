import { describe, expect, it } from 'vitest'
import {
  actualParentOrigin,
  isWidgetMessage,
  makeMessage,
  normalizeOrigin,
  parentMatches,
  parseEmbedParams,
  resultKey,
} from './embedProtocol'

const good = '?sitekey=site_0123456789abcdef01234567&identity=0xAbC123&origin=https%3A%2F%2Fshop.example&wid=w_12345678&lang=es'

describe('embed params', () => {
  it('accepts a well-formed query', () => {
    expect(parseEmbedParams(good)).toMatchObject({
      origin: 'https://shop.example', identity: '0xAbC123', lang: 'es', errors: [],
    })
  })

  it('rejects bad origins, identities, site keys and widget ids', () => {
    const p = parseEmbedParams('?sitekey=nope&identity=has space&origin=javascript:alert(1)&wid=x')
    expect(p.errors.sort()).toEqual(['identity', 'origin', 'sitekey', 'wid'])
  })

  it('normalizes origins and refuses paths', () => {
    expect(normalizeOrigin('https://Shop.Example:443')).toBe('https://shop.example')
    expect(normalizeOrigin('http://localhost:9000/')).toBe('http://localhost:9000')
    expect(normalizeOrigin('https://shop.example/path')).toBeNull()
    expect(normalizeOrigin('ftp://shop.example')).toBeNull()
    expect(normalizeOrigin('')).toBeNull()
  })
})

describe('parent origin check', () => {
  it('prefers ancestorOrigins, falls back to the referrer', () => {
    expect(actualParentOrigin({ ancestorOrigins: ['https://a.example'] }, 'https://b.example/x')).toBe('https://a.example')
    expect(actualParentOrigin({ ancestorOrigins: [] }, 'https://b.example/page?q=1')).toBe('https://b.example')
    expect(actualParentOrigin({}, '')).toBeNull()
  })

  it('refuses a widget framed by another site', () => {
    expect(parentMatches('https://shop.example', 'https://evil.example')).toBe(false)
    expect(parentMatches('https://shop.example', 'https://shop.example')).toBe(true)
    expect(parentMatches('https://shop.example', null)).toBe(true)
  })
})

describe('messages', () => {
  const frame = {}
  const ctx = { hcoOrigin: 'https://hco.example', frameWindow: frame, wid: 'w_12345678' }
  const msg = makeMessage('w_12345678', 'success', { token: 't' })

  it('accepts our iframe only', () => {
    expect(isWidgetMessage({ origin: 'https://hco.example', source: frame, data: msg }, ctx)).toBe(true)
    expect(isWidgetMessage({ origin: 'https://evil.example', source: frame, data: msg }, ctx)).toBe(false)
    expect(isWidgetMessage({ origin: 'https://hco.example', source: {}, data: msg }, ctx)).toBe(false)
    expect(isWidgetMessage({ origin: 'https://hco.example', source: frame, data: { ...msg, wid: 'other' } }, ctx)).toBe(false)
    expect(isWidgetMessage({ origin: 'https://hco.example', source: frame, data: 'string' }, ctx)).toBe(false)
  })

  it('cannot be spoofed by payload fields', () => {
    expect(makeMessage('w', 'success', { source: 'x', wid: 'y', type: 'z' })).toMatchObject({ source: 'hco-widget', wid: 'w', type: 'success' })
  })
})

describe('result text', () => {
  it('maps results to messages', () => {
    expect(resultKey({ attestation: {} })).toBe('widget.success')
    expect(resultKey({ reason: 'channel_cap' })).toBe('widget.capped')
    expect(resultKey({ reason: 'late' })).toBe('widget.late')
    expect(resultKey({ accepted: true })).toBe('widget.progress')
    expect(resultKey({ accepted: false, reason: 'incorrect' })).toBe('widget.again')
    expect(resultKey(null)).toBe('widget.error')
  })
})
