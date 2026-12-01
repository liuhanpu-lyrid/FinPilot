export type GoalState = 'active' | 'completed' | 'overdue' | 'archived'

export type AllocationEntry = {
  id: string | null
  source: 'initial' | 'adjustment'
  allocated_on: string
  delta_cents: number
  note: string | null
  created_at: string | null
}

export type GoalView = {
  id: string
  name: string
  target_cents: number
  initial_allocated_cents: number
  duration_months: number
  created_on: string
  deadline_on: string
  stored_status: 'active' | 'completed' | 'archived'
  as_of: string
  remaining_months: number
  overdue: boolean
  state: GoalState
  allocated_cents: number
  remaining_cents: number
  completion_percent: string
  required_per_month_cents: number | null
  feasible_alone: boolean | null
}

export type GoalDetail = GoalView & {
  allocations: AllocationEntry[]
}

export type BasisMonth = {
  month: string
  income_cents: number
  net_expense_cents: number
  surplus_cents: number
  confirmed_zero_activity: boolean
}

export type MissingMonth = {
  month: string
  reason: 'unconfirmed' | 'mid_month_opening' | 'no_applicable_account'
}

export type Portfolio = {
  as_of: string
  active_required_per_month_cents: number
  shared_capacity_cents: number | null
  confidence: 'low' | 'medium' | null
  sample_size: number
  status: 'ok' | 'insufficient_data'
  aggregate_gap_cents: number | null
  jointly_feasible: boolean | null
  overdue_goal_ids: string[]
  total_allocated_cents: number
  tracked_balance_cents: number
  allocation_exceeds_balance: boolean
  window_months: string[]
  basis_months: BasisMonth[]
  missing_months: MissingMonth[]
  assumptions: string[]
  warnings: string[]
}

export type GoalList = {
  goals: GoalView[]
  portfolio: Portfolio
}

export type ForecastMonth = {
  month: string
  expected_surplus_cents: number
  projected_balance_cents: number
}

export type CashflowForecast = {
  as_of: string
  method: 'historical_mean_v1'
  horizon_months: number
  status: 'ok' | 'insufficient_data'
  confidence: 'low' | 'medium' | null
  sample_size: number
  window_months: string[]
  basis_months: BasisMonth[]
  missing_months: MissingMonth[]
  mean_surplus_cents: number | null
  opening_balance_cents: number
  forecast_start_month: string
  months: ForecastMonth[] | null
  assumptions: string[]
  warnings: string[]
}

export type CategoryBaseline = {
  category_id: string
  category_name: string
  mean_net_expense_cents: number
  reduction_cap_cents: number
}

export type SimulationResult = {
  target_cents: number
  already_allocated_cents: number
  remaining_cents: number
  duration_months: number
  required_per_month_cents: number
  target_met: boolean
  status: 'ok' | 'insufficient_data'
  confidence: 'low' | 'medium' | null
  sample_size: number
  basis_months: BasisMonth[]
  missing_months: MissingMonth[]
  data_period: { start_month: string; end_month: string } | null
  historical_capacity_cents: number | null
  mean_income_cents: number | null
  category_baselines: CategoryBaseline[]
  monthly_income_adjustment_cents: number
  monthly_expense_reductions_cents: Record<string, number>
  adjusted_capacity_cents: number | null
  monthly_gap_cents: number | null
  projected_additional_savings_cents: number | null
  estimated_total_savings_cents: number | null
  feasible: boolean | null
  assumptions: string[]
  warnings: string[]
}
