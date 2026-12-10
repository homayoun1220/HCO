import { beforeEach, describe, expect, it } from 'vitest'
import {
  clearSession,
  clearStudyEligible,
  isStudyEligible,
  loadSession,
  markStudyEligible,
  saveSession,
} from './sessionStorage'

function memoryStorage() {
  const data = new Map()
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  }
}

describe('sessionStorage helpers', () => {
  beforeEach(() => {
    globalThis.localStorage = memoryStorage()
  })

  it('round-trips a session and clears it', () => {
    const session = { session_id: 's1', participant_id: 'p1', block_order: ['reasoning'] }
    saveSession(session)
    expect(loadSession()).toEqual(session)
    clearSession()
    expect(loadSession()).toBeNull()
  })

  it('returns null for corrupt stored JSON', () => {
    localStorage.setItem('hco_study_session', '{not json')
    expect(loadSession()).toBeNull()
  })

  it('tracks study eligibility', () => {
    expect(isStudyEligible()).toBe(false)
    markStudyEligible()
    expect(isStudyEligible()).toBe(true)
    clearStudyEligible()
    expect(isStudyEligible()).toBe(false)
  })
})
