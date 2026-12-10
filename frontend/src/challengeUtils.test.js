import { describe, expect, it } from 'vitest'
import { isChallengeDataReady } from './challengeUtils'

describe('isChallengeDataReady', () => {
  it('accepts complete data for every family', () => {
    expect(isChallengeDataReady('perceptual', { original_b64: 'x', options: ['a'] })).toBe(true)
    expect(isChallengeDataReady('reasoning', { sequence: [1, 2, 3, 4] })).toBe(true)
    expect(
      isChallengeDataReady('attention', { waypoints: [{}], stop_time: 0, canvas_size: { w: 1, h: 1 } }),
    ).toBe(true)
    expect(isChallengeDataReady('biometric', { phrase: 'blue tree seven' })).toBe(true)
  })

  it('rejects missing fields, empty arrays and bad input', () => {
    expect(isChallengeDataReady('perceptual', { original_b64: 'x', options: [] })).toBe(false)
    expect(isChallengeDataReady('reasoning', {})).toBe(false)
    expect(isChallengeDataReady('attention', { waypoints: [{}], canvas_size: {} })).toBe(false)
    expect(isChallengeDataReady('biometric', { phrase: null })).toBe(false)
    expect(isChallengeDataReady('unknown', { phrase: 'x' })).toBe(false)
    expect(isChallengeDataReady(null, {})).toBe(false)
    expect(isChallengeDataReady('reasoning', null)).toBe(false)
  })
})
