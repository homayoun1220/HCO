import { describe, expect, it } from 'vitest'
import { NAV_LINKS, STUDY_ENTRY, demoUrl, studyRedirect } from './routes'

describe('studyRedirect', () => {
  it('sends Prolific links on / to the study entry with the query intact', () => {
    expect(studyRedirect('?PROLIFIC_PID=abc&STUDY_ID=s1')).toBe(`${STUDY_ENTRY}?PROLIFIC_PID=abc&STUDY_ID=s1`)
    expect(studyRedirect('?prolific_pid=abc')).toBe(`${STUDY_ENTRY}?prolific_pid=abc`)
    expect(studyRedirect('?STUDY_ID=s1')).toBe(`${STUDY_ENTRY}?STUDY_ID=s1`)
  })
  it('leaves ordinary visitors on the home page', () => {
    expect(studyRedirect('')).toBeNull()
    expect(studyRedirect(undefined)).toBeNull()
    expect(studyRedirect('?utm_source=x')).toBeNull()
  })
})

describe('demoUrl', () => {
  it('needs a valid site key', () => {
    expect(demoUrl('', 'en')).toBeNull()
    expect(demoUrl('site_bad', 'en')).toBeNull()
    expect(demoUrl('site_4179e994a1afc75b0f63944e', 'en')).toBe('/demo/airdrop.html?sitekey=site_4179e994a1afc75b0f63944e')
    expect(demoUrl('site_4179e994a1afc75b0f63944e', 'es')).toBe('/demo/airdrop.html?sitekey=site_4179e994a1afc75b0f63944e&lang=es')
  })
})

describe('navigation', () => {
  it('lists the public pages and never admin or the study', () => {
    expect(NAV_LINKS.map((l) => l.to)).toEqual(['/', '/test', '/leaderboard', '/widget-demo', '/developers'])
    expect(NAV_LINKS.some((l) => /admin|study/.test(l.to))).toBe(false)
  })
})
