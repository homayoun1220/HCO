// Pure helpers for the self-test results page and the shareable card.

export function verdict(fam) {
  if (fam.human_ahead == null) return null
  if (fam.ai && fam.tau_h === fam.ai.tau_h) return 'tie'
  return fam.human_ahead ? 'human' : 'ai'
}

export function winsAgainstAi(results) {
  const measured = results.families.filter((f) => verdict(f) !== null)
  return { wins: measured.filter((f) => verdict(f) === 'human').length, total: measured.length }
}

// Text of the shareable card. Deliberately contains scores only: no session
// id, nickname, date or anything else that could identify the player.
export function cardLines(results, t) {
  const o = results.overall
  const lines = [
    t('selftest.results.cardTitle'),
    t('selftest.results.cardScore', {
      score: o.score,
      tau: o.tau_h ?? '–',
      acc: o.accuracy == null ? 0 : Math.round(o.accuracy * 100),
    }),
  ]
  if (o.percentile != null) lines.push(t('selftest.results.percentileValue', { p: Math.round(o.percentile) }))
  const { wins, total } = winsAgainstAi(results)
  if (total > 0) lines.push(t('selftest.results.cardWins', { wins, total }))
  return lines
}

export function cardFamilies(results, t) {
  return results.families
    .filter((f) => f.trials > 0)
    .map((f) => ({
      name: t(`tasks.families.${f.family}`),
      accuracy: f.accuracy ?? 0,
      you: f.tau_h,
      ai: f.ai?.tau_h ?? null,
    }))
}
