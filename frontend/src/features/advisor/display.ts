import { formatHkd } from '../../utils/money.ts'
import type { EvidenceItem } from './types.ts'

const METRIC_LABELS: Record<string, string> = {
  income_cents: 'Income',
  gross_expense_cents: 'Gross expense',
  refunds_cents: 'Refunds',
  net_expense_cents: 'Signed net expense',
  surplus_cents: 'Surplus',
  tracked_balance_cents: 'Tracked balance',
  current_balance_cents: 'Current balance',
  transfer_in_cents: 'Transfer in',
  transfer_out_cents: 'Transfer out',
  category_gross_expense_cents: 'Category gross expense',
  category_net_expense_cents: 'Category signed net expense',
  merchant_gross_expense_cents: 'Merchant gross expense',
  merchant_net_expense_cents: 'Merchant signed net expense',
  month_net_expense_cents: 'Month signed net expense',
  budget_limit_cents: 'Budget limit',
  budget_spent_cents: 'Budget spent',
  budget_remaining_cents: 'Budget remaining',
  required_per_month_cents: 'Required per month',
  historical_capacity_cents: 'Historical capacity',
  adjusted_capacity_cents: 'Adjusted capacity',
  monthly_gap_cents: 'Monthly gap',
  aggregate_gap_cents: 'Shared monthly gap',
  shared_capacity_cents: 'Shared capacity',
  active_required_per_month_cents: 'Active goals required per month',
  mean_surplus_cents: 'Historical mean surplus',
  opening_balance_cents: 'Opening tracked balance',
  expected_surplus_cents: 'Expected surplus',
  projected_balance_cents: 'Projected balance',
  reduction_cap_cents: 'Reduction cap',
  transaction_amount_cents: 'Transaction amount',
  target_cents: 'Target',
  allocated_cents: 'Allocated',
  remaining_cents: 'Remaining',
}

export function metricLabel(metric: string): string {
  return METRIC_LABELS[metric] ?? metric
}

export function originLabel(origin: EvidenceItem['origin']): string {
  switch (origin) {
    case 'ledger':
      return 'Ledger fact'
    case 'user_assumption':
      return 'Your assumption'
    case 'historical_estimate':
      return 'Historical estimate'
    case 'simulation':
      return 'Simulation'
  }
}

export function confidenceLabel(confidence: string): string {
  switch (confidence) {
    case 'actual':
      return 'Actual ledger'
    case 'low':
      return 'Low confidence'
    case 'medium':
      return 'Medium confidence'
    case 'insufficient':
      return 'Insufficient data'
    default:
      return 'Not a statistical confidence'
  }
}

export function periodText(item: EvidenceItem): string {
  if (item.period_start && item.period_end_exclusive) {
    return `${item.period_start} to ${item.period_end_exclusive} (end exclusive)`
  }
  return item.period_label ?? ''
}

export function evidenceAmount(item: EvidenceItem): string | null {
  if (item.unit !== 'hkd_cents') {
    return null
  }
  if (item.amount_cents === null) {
    return 'Insufficient data'
  }
  return formatHkd(item.amount_cents)
}

export function composerEnabled(availability: 'not_configured' | 'configured' | undefined, pending: boolean): boolean {
  return availability === 'configured' && !pending
}

const TOOL_CLAIM = 'The model wording did not match the tool results, so the amounts below come directly from the financial services.'

type ClaimEvidence = {
  unit: string
  amount_cents: number | null
  text_value: string | null
}

export function showsToolFallback(groundingStatus: string, evidence: ClaimEvidence[]): boolean {
  if (groundingStatus !== 'fallback') {
    return false
  }
  return evidence.some((item) => (item.unit === 'hkd_cents' && item.amount_cents !== null) || Boolean(item.text_value))
}

export function displayReply(text: string, showClaim: boolean): string {
  if (showClaim || !text.includes(TOOL_CLAIM)) {
    return text
  }
  return text
    .split(TOOL_CLAIM)
    .join('')
    .replace(/\n{3,}/g, '\n\n')
    .trim()
}

export function visibleWarnings(warnings: string[], showClaim: boolean): string[] {
  if (showClaim) {
    return warnings
  }
  return warnings.filter((warning) => !warning.includes('tool results'))
}

export function isProviderFailure(groundingStatus: string, turnStatus: string): boolean {
  return groundingStatus === 'unavailable' || turnStatus === 'provider_unavailable'
}
