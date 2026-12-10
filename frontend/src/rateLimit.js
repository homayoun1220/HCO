// HTTP 429 handling: parse Retry-After, announce rate limits to the UI, and
// build the "try again in N seconds" message.

export const DEFAULT_RETRY_SECONDS = 30
export const rateLimitEvents = new EventTarget()

export function isRateLimited(error) {
  return error?.response?.status === 429
}

// Retry-After is either delay-seconds or an HTTP date (RFC 9110).
export function retryAfterSeconds(error, now = Date.now()) {
  const headers = error?.response?.headers ?? {}
  const raw = typeof headers.get === 'function' ? headers.get('retry-after') : headers['retry-after'] ?? headers['Retry-After']
  if (raw == null || raw === '') return DEFAULT_RETRY_SECONDS
  const text = String(raw).trim()
  if (/^\d+$/.test(text)) return Math.max(1, parseInt(text, 10))
  const date = Date.parse(text)
  if (!Number.isNaN(date)) return Math.max(1, Math.ceil((date - now) / 1000))
  return DEFAULT_RETRY_SECONDS
}

export function rateLimitMessage(t, seconds) {
  return t('rateLimit.message', { s: seconds })
}

// Error text for a failed request: the rate-limit message for 429, else the fallback.
export function errorText(t, error, fallbackKey) {
  return isRateLimited(error) ? rateLimitMessage(t, retryAfterSeconds(error)) : t(fallbackKey)
}

export function notifyRateLimit(seconds) {
  rateLimitEvents.dispatchEvent(new CustomEvent('ratelimit', { detail: { seconds } }))
}

export function installRateLimitInterceptor(client) {
  client.interceptors.response.use(undefined, (error) => {
    if (isRateLimited(error)) notifyRateLimit(retryAfterSeconds(error))
    return Promise.reject(error)
  })
  return client
}
