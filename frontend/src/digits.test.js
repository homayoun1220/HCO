import { describe, expect, it } from 'vitest'
import { toAsciiDigits } from './digits'

describe('toAsciiDigits', () => {
  it('converts Persian and Arabic-Indic digits', () => {
    expect(toAsciiDigits('۱۲۳۴۵۶۷۸۹۰')).toBe('1234567890')
    expect(toAsciiDigits('٤٢')).toBe('42')
    expect(toAsciiDigits('−۱۵')).toBe('-15')
  })
  it('leaves ASCII input unchanged', () => {
    expect(toAsciiDigits('42')).toBe('42')
    expect(toAsciiDigits('-7')).toBe('-7')
    expect(toAsciiDigits(undefined)).toBe('')
  })
})
