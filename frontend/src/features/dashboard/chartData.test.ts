import { describe, expect, it } from 'vitest'

import { grossExpenseSlices, nextMonthStart, previousMonth, usageLabel } from './chartData.ts'

describe('dashboard display helpers', () => {
  it('keeps only positive gross expense in the chart', () => {
    expect(
      grossExpenseSlices([
        { name: 'Dining', gross_expense_cents: 85000 },
        { name: 'Refunded', gross_expense_cents: 0 },
      ]),
    ).toEqual([{ name: 'Dining', gross_expense_cents: 85000 }])
  })

  it('shows the usage percentage returned by the API', () => {
    expect(usageLabel('85.00')).toBe('85.00%')
  })

  it('builds an exclusive month end for category drill-down', () => {
    expect(nextMonthStart('2026-09')).toBe('2026-10-01')
    expect(nextMonthStart('2026-12')).toBe('2027-01-01')
    expect(previousMonth('2026-12')).toBe('2026-11')
    expect(previousMonth('2026-01')).toBe('2025-12')
  })
})
