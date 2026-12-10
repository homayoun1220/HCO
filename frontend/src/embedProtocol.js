// Protocol between the embed widget iframe (/embed) and the embedding page
// (public/widget/v1.js). Messages: { source: 'hco-widget', v: 1, wid, type, ... }.
// The iframe posts only to the claimed parent origin; the parent accepts only
// messages from the HCO origin, from its own iframe, with its widget id.

export const MESSAGE_SOURCE = 'hco-widget'
export const PROTOCOL_VERSION = 1
const IDENTITY_RE = /^[A-Za-z0-9._:@-]{1,128}$/
const WID_RE = /^[A-Za-z0-9_-]{8,64}$/

export function normalizeOrigin(value) {
  if (typeof value !== 'string' || !value) return null
  let url
  try {
    url = new URL(value)
  } catch {
    return null
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
  if ((url.pathname && url.pathname !== '/') || url.search || url.hash || url.username || url.password) return null
  return url.origin
}

// Parse and validate the iframe's query string.
export function parseEmbedParams(search) {
  const q = new URLSearchParams(search)
  const origin = normalizeOrigin(q.get('origin'))
  const identity = q.get('identity') || ''
  const siteKey = q.get('sitekey') || ''
  const wid = q.get('wid') || ''
  const lang = q.get('lang') || 'en'
  const family = q.get('family') || null
  const errors = []
  if (!origin) errors.push('origin')
  if (!IDENTITY_RE.test(identity)) errors.push('identity')
  if (!/^site_[0-9a-f]{24}$/.test(siteKey)) errors.push('sitekey')
  if (!WID_RE.test(wid)) errors.push('wid')
  return { origin, identity, siteKey, wid, lang, family, errors }
}

// The parent's real origin as far as the browser tells us: ancestorOrigins
// (Chromium, Safari, recent Firefox) or the referrer's origin. null = unknown.
export function actualParentOrigin(loc, referrer) {
  const ancestors = loc?.ancestorOrigins
  if (ancestors && ancestors.length) return ancestors[0]
  if (referrer) {
    try {
      return new URL(referrer).origin
    } catch {
      return null
    }
  }
  return null
}

// May this iframe talk to `claimed`? False when the browser shows the parent
// is somewhere else (another site framing the widget with a borrowed site key).
export function parentMatches(claimed, actual) {
  return actual == null || actual === claimed
}

export function makeMessage(wid, type, payload = {}) {
  return { ...payload, source: MESSAGE_SOURCE, v: PROTOCOL_VERSION, wid, type }
}

// Parent side: is `event` a genuine message from our widget iframe?
export function isWidgetMessage(event, { hcoOrigin, frameWindow, wid }) {
  const d = event?.data
  return Boolean(
    event &&
      event.origin === hcoOrigin &&
      (!frameWindow || event.source === frameWindow) &&
      d &&
      typeof d === 'object' &&
      d.source === MESSAGE_SOURCE &&
      d.v === PROTOCOL_VERSION &&
      d.wid === wid,
  )
}

// Text key for a widget answer result.
export function resultKey(result) {
  if (!result) return 'widget.error'
  if (result.attestation) return 'widget.success'
  if (result.reason === 'channel_cap') return 'widget.capped'
  if (result.reason === 'late') return 'widget.late'
  if (result.accepted) return 'widget.progress'
  return 'widget.again'
}
