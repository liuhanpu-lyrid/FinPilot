import { describe, expect, it } from 'vitest'

import { confidenceLabel, progressWidth, warningLabel } from './display.ts'

describe('goal display helpers', () => {
  it('caps the progress bar at the full width', () => {
    expect(progressWidth('0.00')).toBe(0)
    expect(progressWidth('16.67')).toBe(16.67)
    expect(progressWidth('150.00')).toBe(100)
    expect(progressWidth('nope')).toBe(0)
  })

  it('keeps warning text tied to the API code', () => {
    expect(warningLabel('low_confidence')).toContain('low confidence')
    expect(warningLabel('insufficient_data')).toContain('Not enough confirmed history')
    expect(warningLabel('custom_code')).toBe('custom_code')
    expect(confidenceLabel('low', 'ok')).toBe('Low confidence')
    expect(confidenceLabel(null, 'insufficient_data')).toBe('Insufficient data')
  })
})
