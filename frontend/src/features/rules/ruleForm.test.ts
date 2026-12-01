import { describe, expect, it } from 'vitest'

import { validateRuleForm } from './ruleForm.ts'

describe('validateRuleForm', () => {
  it('accepts a trimmed keyword and a whole-number priority', () => {
    expect(
      validateRuleForm({
        merchant_pattern: '  Night Market  ',
        category_id: 'cat-expense-dining',
        priority: ' 10 ',
      }),
    ).toEqual({
      merchant_pattern: 'Night Market',
      category_id: 'cat-expense-dining',
      priority: 10,
    })
  })

  it('rejects a blank keyword, a missing category, a fractional priority, and an overlong keyword', () => {
    expect(() =>
      validateRuleForm({ merchant_pattern: '   ', category_id: 'cat', priority: '1' }),
    ).toThrow(/Keyword is required/)
    expect(() =>
      validateRuleForm({ merchant_pattern: 'Cafe', category_id: '', priority: '1' }),
    ).toThrow(/Choose a category/)
    expect(() =>
      validateRuleForm({ merchant_pattern: 'Cafe', category_id: 'cat', priority: '1.5' }),
    ).toThrow(/whole number/)
    expect(() =>
      validateRuleForm({ merchant_pattern: 'a'.repeat(121), category_id: 'cat', priority: '0' }),
    ).toThrow(/120 characters/)
  })
})
