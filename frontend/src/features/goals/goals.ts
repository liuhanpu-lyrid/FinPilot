import { apiRequest } from '../../services/api.ts'
import type { CashflowForecast, GoalDetail, GoalList, SimulationResult } from '../../types/planning.ts'

export function goalsKey(includeArchived: boolean): readonly ['goals', boolean] {
  return ['goals', includeArchived]
}

export function goalDetailKey(goalId: string): readonly ['goals', 'detail', string] {
  return ['goals', 'detail', goalId]
}

export function forecastKey(horizon: number): readonly ['forecasts', number] {
  return ['forecasts', horizon]
}

export function fetchGoals(includeArchived: boolean): Promise<GoalList> {
  return apiRequest<GoalList>(`/api/v1/goals?include_archived=${includeArchived ? 'true' : 'false'}`)
}

export function fetchGoal(goalId: string): Promise<GoalDetail> {
  return apiRequest<GoalDetail>(`/api/v1/goals/${goalId}`)
}

export function fetchForecast(horizon: number): Promise<CashflowForecast> {
  return apiRequest<CashflowForecast>(`/api/v1/forecasts/cashflow?horizon_months=${horizon}`)
}

export function simulateSavings(body: {
  target_cents: number
  already_allocated_cents: number
  duration_months: number
  monthly_income_adjustment_cents: number
  monthly_expense_reductions_cents: Record<string, number>
}): Promise<SimulationResult> {
  return apiRequest<SimulationResult>('/api/v1/goals/simulate', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}
