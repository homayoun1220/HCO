import { describe, expect, it } from 'vitest'
import { A11Y_STORAGE_KEY, loadPrefs, reducesMotion, savePrefs, sessionAccessibility } from './a11yPrefs'

const memory = () => {
  const data = {}
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = v } }
}

describe('accessibility preferences', () => {
  it('defaults and sanitises stored values', () => {
    expect(loadPrefs(memory())).toEqual({ motion: 'system', palette: 'default', screenReader: false })
    const s = memory()
    s.setItem(A11Y_STORAGE_KEY, JSON.stringify({ motion: 'warp', palette: 'neon', screenReader: 'yes' }))
    expect(loadPrefs(s)).toEqual({ motion: 'system', palette: 'default', screenReader: false })
    s.setItem(A11Y_STORAGE_KEY, 'not json')
    expect(loadPrefs(s).motion).toBe('system')
  })

  it('round-trips', () => {
    const s = memory()
    savePrefs(s, { motion: 'reduce', palette: 'safe', screenReader: true })
    expect(loadPrefs(s)).toEqual({ motion: 'reduce', palette: 'safe', screenReader: true })
  })

  it('follows the system setting unless overridden', () => {
    expect(reducesMotion({ motion: 'system' }, true)).toBe(true)
    expect(reducesMotion({ motion: 'system' }, false)).toBe(false)
    expect(reducesMotion({ motion: 'full' }, true)).toBe(false)
    expect(reducesMotion({ motion: 'reduce' }, false)).toBe(true)
  })

  it('maps to the session options', () => {
    expect(sessionAccessibility({ motion: 'system', palette: 'safe', screenReader: false }, true)).toEqual({
      reduced_motion: true, color_safe: true, screen_reader: false,
    })
  })
})
