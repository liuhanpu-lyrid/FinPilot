/** @vitest-environment jsdom */
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { describe, expect, it } from 'vitest'

import { EvidenceCards, ReplyText } from './EvidenceCards.tsx'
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

describe('advisor evidence cards', () => {
  it('renders the service amount and keeps reply markup as text', () => {
    const container = document.createElement('div')
    document.body.appendChild(container)
    const root = createRoot(container)
    act(() => {
      root.render(
        <div>
          <ReplyText text="<script>alert(1)</script> The model said HK$9.99." />
          <EvidenceCards evidence={[evidence]} />
        </div>,
      )
    })
    expect(container.querySelector('script')).toBeNull()
    expect(container.textContent).toContain('<script>alert(1)</script>')
    expect(container.querySelector('[data-testid="evidence-amount"]')?.textContent).toBe('HK$1,200.00')
    root.unmount()
    container.remove()
  })
})
