// Routing helpers for the public website (pure, so they can be unit-tested).

export const STUDY_ENTRY = '/study-entry'

const PROLIFIC_PARAMS = ['PROLIFIC_PID', 'prolific_pid', 'STUDY_ID', 'study_id', 'SESSION_ID', 'session_id']

// Prolific links point at "/?PROLIFIC_PID=…&STUDY_ID=…". Since the home page
// now lives at "/", send those visitors to the study entry with the query
// string untouched, so the Prolific flow is unchanged.
export function studyRedirect(search) {
  const q = new URLSearchParams(search || '')
  return PROLIFIC_PARAMS.some((k) => q.has(k)) ? `${STUDY_ENTRY}${search.startsWith('?') ? search : `?${search}`}` : null
}

// The demo airdrop page needs a public site key, configured at build time
// (VITE_DEMO_SITEKEY). Production blocks /demo/*, so it stays unset there.
export function demoUrl(siteKey, lang) {
  if (!siteKey || !/^site_[0-9a-f]{24}$/.test(siteKey)) return null
  const q = new URLSearchParams({ sitekey: siteKey })
  if (lang && lang !== 'en') q.set('lang', lang)
  return `/demo/airdrop.html?${q}`
}

export const NAV_LINKS = [
  { to: '/', key: 'home', end: true },
  { to: '/test', key: 'test' },
  { to: '/leaderboard', key: 'leaderboard' },
  { to: '/widget-demo', key: 'demo' },
  { to: '/developers', key: 'developers' },
]
