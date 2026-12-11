import { describe, expect, it } from 'vitest'
import { captureProlific, loadProlific, readProlificParams } from './prolific'

const mem = () => {
  const m = new Map()
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)) }
}

describe('Prolific parameters', () => {
  it('reads all three, in either case', () => {
    expect(readProlificParams('?PROLIFIC_PID=a&STUDY_ID=b&SESSION_ID=c')).toEqual({ prolificPid: 'a', studyId: 'b', sessionId: 'c' })
    expect(readProlificParams('?prolific_pid=a&study_id=b&session_id=c')).toEqual({ prolificPid: 'a', studyId: 'b', sessionId: 'c' })
    expect(readProlificParams('')).toEqual({ prolificPid: '', studyId: '', sessionId: '' })
  })

  it('keeps them for the tab and lets a new URL win', () => {
    const s = mem()
    captureProlific('?PROLIFIC_PID=a&STUDY_ID=b&SESSION_ID=c', s)
    expect(captureProlific('', s)).toEqual({ prolificPid: 'a', studyId: 'b', sessionId: 'c' })
    expect(captureProlific('?PROLIFIC_PID=z', s)).toEqual({ prolificPid: 'z', studyId: '', sessionId: '' })
    expect(loadProlific(s).prolificPid).toBe('z')
  })

  it('does not store anything without parameters', () => {
    const s = mem()
    captureProlific('?utm_source=x', s)
    expect(s.getItem('hco_prolific')).toBeNull()
  })
})
