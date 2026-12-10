import axios from 'axios'
import { describe, expect, it, vi } from 'vitest'
import { translate } from './i18n/LanguageContext'
import {
  DEFAULT_RETRY_SECONDS,
  errorText,
  installRateLimitInterceptor,
  isRateLimited,
  rateLimitEvents,
  rateLimitMessage,
  retryAfterSeconds,
} from './rateLimit'

const err = (status, headers = {}) => ({ response: { status, headers } })
const tEn = (k, v) => translate('en', k, v)
const tEs = (k, v) => translate('es', k, v)

describe('retryAfterSeconds', () => {
  it('reads delay-seconds', () => {
    expect(retryAfterSeconds(err(429, { 'retry-after': '12' }))).toBe(12)
    expect(retryAfterSeconds(err(429, { 'Retry-After': '3' }))).toBe(3)
    expect(retryAfterSeconds(err(429, { 'retry-after': '0' }))).toBe(1)
  })

  it('reads an HTTP date', () => {
    const now = Date.parse('Thu, 10 Dec 2026 12:00:00 GMT')
    expect(retryAfterSeconds(err(429, { 'retry-after': 'Thu, 10 Dec 2026 12:00:45 GMT' }), now)).toBe(45)
  })

  it('supports AxiosHeaders objects', () => {
    const headers = new axios.AxiosHeaders({ 'Retry-After': '7' })
    expect(retryAfterSeconds(err(429, headers))).toBe(7)
  })

  it('falls back when missing or invalid', () => {
    expect(retryAfterSeconds(err(429))).toBe(DEFAULT_RETRY_SECONDS)
    expect(retryAfterSeconds(err(429, { 'retry-after': 'soon' }))).toBe(DEFAULT_RETRY_SECONDS)
    expect(retryAfterSeconds(undefined)).toBe(DEFAULT_RETRY_SECONDS)
  })
})

describe('messages', () => {
  it('says how long to wait, in both languages', () => {
    expect(rateLimitMessage(tEn, 12)).toBe('Too many requests. Please try again in 12 seconds.')
    expect(rateLimitMessage(tEs, 12)).toContain('12 segundos')
  })

  it('uses the rate-limit text only for 429', () => {
    expect(isRateLimited(err(429))).toBe(true)
    expect(isRateLimited(err(500))).toBe(false)
    expect(errorText(tEn, err(429, { 'retry-after': '5' }), 'selftest.error')).toBe(
      'Too many requests. Please try again in 5 seconds.',
    )
    expect(errorText(tEn, err(500), 'selftest.error')).toBe(translate('en', 'selftest.error'))
  })
})

describe('installRateLimitInterceptor', () => {
  const clientReturning = (status, headers) =>
    installRateLimitInterceptor(
      axios.create({
        adapter: async (config) => {
          const response = { status, statusText: '', headers, config, data: {} }
          if (status >= 400) {
            throw new axios.AxiosError('fail', 'ERR_BAD_RESPONSE', config, null, response)
          }
          return response
        },
      }),
    )

  it('announces 429 with the server-provided wait and still rejects', async () => {
    const seen = vi.fn()
    const handler = (e) => seen(e.detail.seconds)
    rateLimitEvents.addEventListener('ratelimit', handler)
    await expect(clientReturning(429, { 'retry-after': '9' }).get('/x')).rejects.toMatchObject({
      response: { status: 429 },
    })
    await expect(clientReturning(500, {}).get('/x')).rejects.toBeTruthy()
    await clientReturning(200, {}).get('/x')
    rateLimitEvents.removeEventListener('ratelimit', handler)
    expect(seen).toHaveBeenCalledTimes(1)
    expect(seen).toHaveBeenCalledWith(9)
  })
})
