// Prolific URL parameters (PROLIFIC_PID, STUDY_ID, SESSION_ID). Read from the
// entry URL and kept in sessionStorage for this tab, so they survive the
// language page, in-app navigation and reloads until the session starts.

const STORAGE_KEY = 'hco_prolific'

const PARAMS = {
  prolificPid: ['PROLIFIC_PID', 'prolific_pid'],
  studyId: ['STUDY_ID', 'study_id'],
  sessionId: ['SESSION_ID', 'session_id'],
}

const EMPTY = { prolificPid: '', studyId: '', sessionId: '' }

export function readProlificParams(search) {
  const q = new URLSearchParams(search || '')
  const out = { ...EMPTY }
  for (const [field, names] of Object.entries(PARAMS)) {
    for (const n of names) {
      const v = (q.get(n) || '').trim()
      if (v) {
        out[field] = v.slice(0, 128)
        break
      }
    }
  }
  return out
}

export function hasProlificParams(p) {
  return Boolean(p && (p.prolificPid || p.studyId || p.sessionId))
}

function storage() {
  try {
    return globalThis.sessionStorage ?? null
  } catch {
    return null
  }
}

export function saveProlific(p, store = storage()) {
  if (!store || !hasProlificParams(p)) return
  try {
    store.setItem(STORAGE_KEY, JSON.stringify({ ...EMPTY, ...p }))
  } catch {
    /* private mode */
  }
}

export function loadProlific(store = storage()) {
  try {
    const raw = store?.getItem(STORAGE_KEY)
    return raw ? { ...EMPTY, ...JSON.parse(raw) } : { ...EMPTY }
  } catch {
    return { ...EMPTY }
  }
}

// Parameters in the URL win; otherwise what this tab saved earlier.
export function captureProlific(search, store = storage()) {
  const fromUrl = readProlificParams(search)
  if (hasProlificParams(fromUrl)) {
    saveProlific(fromUrl, store)
    return fromUrl
  }
  return loadProlific(store)
}
