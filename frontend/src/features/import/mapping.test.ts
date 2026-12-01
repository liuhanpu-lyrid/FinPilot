import { describe, expect, it } from 'vitest'

import {
  categoryPatch,
  formatCommitSummary,
  previewPageBounds,
  requiredMappingMissing,
  suggestColumnMapping,
} from './mapping.ts'

describe('CSV import wizard helpers', () => {
  it('suggests known headers without mapping an unrelated column', () => {
    expect(
      suggestColumnMapping([
        'Date',
        'Description',
        'Amount',
        'Merchant',
        'external_id',
        'kind',
        'refund_reference',
        'notes',
      ]),
    ).toEqual({
      date_column: 'Date',
      description_column: 'Description',
      amount_column: 'Amount',
      merchant_column: 'Merchant',
      external_id_column: 'external_id',
      kind_column: 'kind',
      refund_reference_column: 'refund_reference',
    })
  })

  it('requires date, description, and amount before preview', () => {
    expect(requiredMappingMissing({ date_column: 'date' })).toEqual(['description_column', 'amount_column'])
    expect(requiredMappingMissing({ date_column: 'date', description_column: 'description', amount_column: 'amount' })).toEqual([])
  })

  it('pages across the whole batch', () => {
    expect(previewPageBounds(1, 20, 45)).toEqual({ canPrevious: false, canNext: true })
    expect(previewPageBounds(2, 20, 45)).toEqual({ canPrevious: true, canNext: true })
    expect(previewPageBounds(3, 20, 45)).toEqual({ canPrevious: true, canNext: false })
  })

  it('clears a category when the blank option is chosen', () => {
    expect(categoryPatch('')).toEqual({ clear_category: true })
    expect(categoryPatch('cat-expense-dining')).toEqual({ chosen_category_id: 'cat-expense-dining' })
  })

  it('formats the commit result from the returned counts', () => {
    expect(formatCommitSummary({ inserted: 4, excluded: 1, invalid: 1, total: 6 })).toBe(
      'Inserted 4, excluded 1, invalid 1. Total 6.',
    )
  })
})
