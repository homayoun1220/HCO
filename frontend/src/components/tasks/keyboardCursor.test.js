import { describe, expect, it } from 'vitest'
import { isActivateKey, moveCursor } from './keyboardCursor'

describe('keyboard cursor', () => {
  it('starts in the centre and moves in steps', () => {
    expect(moveCursor(null, 'ArrowRight', false, 320, 320)).toEqual({ x: 180, y: 160 })
    expect(moveCursor({ x: 10, y: 10 }, 'ArrowUp', true, 480, 480)).toEqual({ x: 10, y: 0 })
  })
  it('stays on the board', () => {
    expect(moveCursor({ x: 0, y: 0 }, 'ArrowLeft', false, 100, 100)).toEqual({ x: 0, y: 0 })
    expect(moveCursor({ x: 100, y: 100 }, 'ArrowDown', false, 100, 100)).toEqual({ x: 100, y: 100 })
  })
  it('ignores other keys and knows activation keys', () => {
    expect(moveCursor(null, 'a', false, 100, 100)).toBeNull()
    expect(isActivateKey('Enter')).toBe(true)
    expect(isActivateKey(' ')).toBe(true)
    expect(isActivateKey('Tab')).toBe(false)
  })
})
