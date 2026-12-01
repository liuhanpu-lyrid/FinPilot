import { formatHkd } from '../../utils/money.ts'

const WARNING_LABELS: Record<string, string> = {
  insufficient_data: 'Not enough confirmed history to calculate a savings capacity.',
  low_confidence: 'Only one or two eligible months are available, so this result is low confidence.',
  negative_savings_capacity: 'The historical savings capacity is negative.',
  mid_month_opening_excluded: 'A month was excluded because an account opened during that month.',
  unconfirmed_months_excluded: 'An unconfirmed month was left out of the three-month window.',
  no_applicable_account: 'A month has no account that was open for the entire month.',
  confirmed_zero_activity_included: 'A confirmed month with no income, expense, or refund is included as zero.',
  partial_current_month_assumed_zero: 'Cash flow before the first forecast month is assumed to be zero.',
  allocation_exceeds_tracked_balance:
    'Allocated savings are higher than the tracked account balance. Allocations are reservations, not cash.',
  goals_compete_for_capacity: 'These goals can each fit the shared capacity alone, but together they do not.',
  overdue_goals_excluded: 'Overdue goals are excluded from the monthly requirement total.',
  feasibility_is_not_a_guarantee: 'Feasibility is a historical comparison, not a guarantee.',
}

const MISSING_REASONS: Record<string, string> = {
  unconfirmed: 'unconfirmed',
  mid_month_opening: 'an account opened during the month',
  no_applicable_account: 'no account was open for the whole month',
}

export function progressWidth(completionPercent: string): number {
  const value = Number(completionPercent)
  if (!Number.isFinite(value) || value <= 0) {
    return 0
  }
  return Math.min(100, value)
}

export function stateLabel(state: string): string {
  switch (state) {
    case 'active':
      return 'Active'
    case 'completed':
      return 'Completed'
    case 'overdue':
      return 'Overdue'
    case 'archived':
      return 'Archived'
    default:
      return state
  }
}

export function warningLabel(code: string): string {
  return WARNING_LABELS[code] ?? code
}

export function missingReason(reason: string): string {
  return MISSING_REASONS[reason] ?? reason
}

export function confidenceLabel(confidence: 'low' | 'medium' | null, status: string): string {
  if (status === 'insufficient_data' || confidence === null) {
    return 'Insufficient data'
  }
  if (confidence === 'low') {
    return 'Low confidence'
  }
  return 'Medium confidence'
}

export function moneyOrUnavailable(cents: number | null): string {
  if (cents === null) {
    return 'Not available'
  }
  return formatHkd(cents)
}

export function feasibilityLabel(feasible: boolean | null): string {
  if (feasible === null) {
    return 'Not available'
  }
  return feasible ? 'Feasible on this historical mean' : 'Not feasible on this historical mean'
}
