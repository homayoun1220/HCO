import { describe, expect, it } from 'vitest'
import { translate } from '../i18n/LanguageContext'
import { cardFamilies, cardLines, verdict, winsAgainstAi } from './results'

const t = (k, v) => translate('en', k, v)

const results = {
  overall: { score: 23, tau_h: 3, accuracy: 0.84, percentile: 71.4 },
  families: [
    { family: 'reasoning', trials: 5, accuracy: 0.8, tau_h: 2, ai: { tau_h: 11 }, human_ahead: false },
    { family: 'mot', trials: 4, accuracy: 1, tau_h: 2, ai: { tau_h: 1 }, human_ahead: true },
    { family: 'stroop', trials: 5, accuracy: 0.6, tau_h: 1, ai: null, human_ahead: null },
    { family: 'odd_one_out', trials: 0, accuracy: null, tau_h: null, ai: null, human_ahead: null },
  ],
}

describe('self-test results helpers', () => {
  it('computes verdicts and wins over measured families only', () => {
    expect(results.families.map(verdict)).toEqual(['ai', 'human', null, null])
    expect(winsAgainstAi(results)).toEqual({ wins: 1, total: 2 })
  })

  it('card text has scores but no identifiers', () => {
    const lines = cardLines(results, t)
    expect(lines).toEqual([
      'Human vs AI — HCO self-test',
      'Score 23 · τh 3 · 84% correct',
      'Better than 71% of people',
      'Beat the best AI on 1 of 2 measured tasks',
    ])
    const text = JSON.stringify(lines)
    expect(text).not.toMatch(/session|[0-9a-f]{8}-/i)
  })

  it('omits percentile when there is not enough data', () => {
    const lines = cardLines({ ...results, overall: { ...results.overall, percentile: null } }, t)
    expect(lines.some((l) => l.startsWith('Better than'))).toBe(false)
  })

  it('lists only played families on the card', () => {
    expect(cardFamilies(results, t).map((f) => f.name)).toEqual(['Number sequences', 'Track the dots', 'Colour conflict'])
  })
})
