import { useEffect, useState } from 'react'
import { useT } from '../i18n/LanguageContext'
import { rateLimitEvents, rateLimitMessage } from '../rateLimit'

// Fixed banner shown after any HTTP 429, counting down the Retry-After time.
export default function RateLimitBanner() {
  const t = useT()
  const [until, setUntil] = useState(0)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    const onLimit = (e) => {
      const end = Date.now() + e.detail.seconds * 1000
      setUntil((u) => Math.max(u, end))
      setNow(Date.now())
    }
    rateLimitEvents.addEventListener('ratelimit', onLimit)
    return () => rateLimitEvents.removeEventListener('ratelimit', onLimit)
  }, [])

  useEffect(() => {
    if (until <= now) return undefined
    const id = setInterval(() => setNow(Date.now()), 250)
    return () => clearInterval(id)
  }, [until, now])

  const remaining = Math.ceil((until - now) / 1000)
  if (remaining <= 0) return null
  return (
    <div
      role="alert"
      data-testid="rate-limit-banner"
      className="fixed top-3 left-1/2 -translate-x-1/2 z-50 max-w-[92vw] rounded-xl border border-danger/40 bg-[#2a1416] px-4 py-3 text-sm text-white shadow-lg"
    >
      {rateLimitMessage(t, remaining)}
    </div>
  )
}
