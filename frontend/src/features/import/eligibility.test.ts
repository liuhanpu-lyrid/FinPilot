import { describe, expect, it } from 'vitest'

import { commitBlockers } from './eligibility.ts'

describe('commitBlockers', () => {
  it('allows a batch whose invalid rows are already excluded', () => {
    expect(
      commitBlockers({
        commit_eligible: true,
        unresolved_duplicate_count: 0,
        unresolved_type_count: 0,
        invalid_selected_count: 0,
        invalid_rows: 3,
      }),
    ).toEqual([])
  })

  it('reports unresolved issues even when they are outside the current page', () => {
    expect(
      commitBlockers({
        commit_eligible: false,
        unresolved_duplicate_count: 0,
        unresolved_type_count: 1,
        invalid_selected_count: 0,
        invalid_rows: 0,
      }),
    ).toEqual(['1 unresolved transaction types'])
  })
})