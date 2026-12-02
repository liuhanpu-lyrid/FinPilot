import { describe, expect, it } from 'vitest'

import { composerEnabled, displayReply, evidenceAmount, isProviderFailure, originLabel, showsToolFallback, visibleWarnings } from './display.ts'
import type { EvidenceItem } from './types.ts'

const evidence: EvidenceItem = {
  id: 'ev_1',
  source_tool: 'get_financial_snapshot',
  metric: 'net_expense_cents',
  amount_cents: 120000,
  unit: 'hkd_cents',
  currency: 'HKD',
  period_start: '2026-11-01',
  period_end_exclusive: '2026-12-01',
  period_label: 'statement_period',
  origin: 'ledger',
  confidence: 'actual',
  text_value: null,
  assumptions: [],
  warnings: [],
}

describe('advisor evidence display', () => {
  it('formats the card from integer cents', () => {
    expect(evidenceAmount(evidence)).toBe('HK$1,200.00')
    expect(evidenceAmount({ ...evidence, amount_cents: null })).toBe('Insufficient data')
    expect(originLabel('historical_estimate')).toBe('Historical estimate')
  })

  it('keeps the composer closed without a configured model', () => {
    expect(composerEnabled('not_configured', false)).toBe(false)
    expect(composerEnabled('configured', true)).toBe(false)
    expect(composerEnabled('configured', false)).toBe(true)
  })

  it('shows a tool fallback only after successful evidence exists', () => {
    const claim = 'The model wording did not match the tool results, so the amounts below come directly from the financial services.'
    expect(showsToolFallback('fallback', [])).toBe(false)
    expect(showsToolFallback('fallback', [{ ...evidence, amount_cents: null }])).toBe(false)
    expect(showsToolFallback('unavailable', [evidence, evidence])).toBe(false)
    expect(showsToolFallback('fallback', [evidence])).toBe(true)
    expect(displayReply(`${claim}\nNo financial tool returned evidence.`, false)).toBe(
      'No financial tool returned evidence.',
    )
    expect(visibleWarnings([claim], false)).toEqual([])
    expect(isProviderFailure('unavailable', 'provider_unavailable')).toBe(true)
    expect(isProviderFailure('grounded', 'completed')).toBe(false)
  })
})
