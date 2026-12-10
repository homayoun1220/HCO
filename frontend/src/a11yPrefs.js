// Accessibility preferences for the public self-test and the widget.
//   motion:  'system' (follow prefers-reduced-motion) | 'reduce' | 'full'
//   palette: 'default' | 'safe' (colour-blind-safe, Okabe-Ito)
//   screenReader: true -> text-only tasks
export const A11Y_STORAGE_KEY = 'hco_a11y'
export const DEFAULT_PREFS = { motion: 'system', palette: 'default', screenReader: false }

export function loadPrefs(storage) {
  try {
    const raw = JSON.parse(storage?.getItem(A11Y_STORAGE_KEY) || '{}')
    return {
      motion: ['system', 'reduce', 'full'].includes(raw.motion) ? raw.motion : 'system',
      palette: raw.palette === 'safe' ? 'safe' : 'default',
      screenReader: raw.screenReader === true,
    }
  } catch {
    return { ...DEFAULT_PREFS }
  }
}

export function savePrefs(storage, prefs) {
  try {
    storage?.setItem(A11Y_STORAGE_KEY, JSON.stringify(prefs))
  } catch {
    /* private mode */
  }
}

export function reducesMotion(prefs, systemPrefersReduced) {
  return prefs.motion === 'reduce' || (prefs.motion === 'system' && Boolean(systemPrefersReduced))
}

// Options sent with POST /api/session/start (mode self_test): the server
// leaves out families that need what the person asked to avoid.
export function sessionAccessibility(prefs, systemPrefersReduced) {
  return {
    reduced_motion: reducesMotion(prefs, systemPrefersReduced),
    color_safe: prefs.palette === 'safe',
    screen_reader: prefs.screenReader,
  }
}
