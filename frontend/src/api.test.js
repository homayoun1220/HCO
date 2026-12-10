import { describe, expect, it } from 'vitest'
import { bindingFor, rememberBinding } from './api'

describe('challenge bindings', () => {
  it('remembers the signed binding of an issued challenge', () => {
    const binding = { payload: { tag: 'abc', typ: 'hco.challenge.v1' }, kid: 'k', sig: 's' }
    rememberBinding({ challenge_id: 'abc', binding })
    expect(bindingFor('abc')).toEqual(binding)
    expect(bindingFor('unknown')).toBeNull()
  })

  it('ignores responses without a binding and keeps the map bounded', () => {
    rememberBinding({ challenge_id: 'none' })
    expect(bindingFor('none')).toBeNull()
    for (let i = 0; i < 250; i++) rememberBinding({ challenge_id: `c${i}`, binding: { i } })
    expect(bindingFor('c0')).toBeNull()
    expect(bindingFor('c249')).toEqual({ i: 249 })
  })
})
