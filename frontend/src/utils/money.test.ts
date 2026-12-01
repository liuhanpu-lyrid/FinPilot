import { describe, expect, it } from 'vitest'

import { decimalToCents, formatHkd } from './money.ts'

describe('HKD cents formatting', () => {
  it('formats signed cent values with two decimal places', () => {
    expect(formatHkd(265000)).toBe('HK$2,650.00')
    expect(formatHkd(-32050)).toBe('-HK$320.50')
    expect(formatHkd(0)).toBe('HK$0.00')
  })

  it('parses decimal strings without binary fractions', () => {
    expect(decimalToCents('-320.50')).toBe(-32050)
    expect(decimalToCents('15000')).toBe(1500000)
    expect(decimalToCents('.50')).toBe(50)
  })

  it('rejects more than two decimal places', () => {
    expect(() => decimalToCents('1.234')).toThrow(/two decimal places/)
  })
})