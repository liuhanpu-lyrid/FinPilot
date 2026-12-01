export type CategorySpend = {
  category_id: string
  name: string
  gross_expense_cents: number
  refunds_cents: number
  net_expense_cents: number
}

export type BudgetAlert = {
  category_id: string
  category_name: string
  status: 'warning' | 'at_limit' | 'over_budget'
  spent_cents: number
  limit_cents: number
  usage_percent: string
}

export type CoverageNotice = {
  month: string
  month_ended: boolean
  qualified: boolean
  unconfirmed_count: number
  applicable_count: number
}

export type ActiveGoalSummary = {
  id: string
  name: string
  state: 'active' | 'completed' | 'overdue' | 'archived'
  deadline_on: string
  target_cents: number
  allocated_cents: number
  remaining_cents: number
  completion_percent: string
  required_per_month_cents: number | null
}

export type DashboardOverview = {
  month: string
  currency: string
  month_partial: boolean
  income_cents: number
  gross_expense_cents: number
  refunds_cents: number
  net_expense_cents: number
  surplus_cents: number
  tracked_balance_cents: number
  balance_as_of: string
  balance_scope: 'current'
  spending_by_category: CategorySpend[]
  budget_alerts: BudgetAlert[]
  coverage: CoverageNotice
  active_goals: ActiveGoalSummary[]
}

export type TrendReport = {
  end_month: string
  months: number
  items: {
    month: string
    partial: boolean
    income_cents: number
    gross_expense_cents: number
    net_expense_cents: number
    surplus_cents: number
  }[]
}

export type BudgetItem = {
  id: string
  month: string
  category_id: string
  category_name: string
  limit_cents: number
  spent_cents: number
  remaining_cents: number
  usage_percent: string
  status: 'normal' | 'warning' | 'at_limit' | 'over_budget'
}

export type BudgetList = {
  month: string
  items: BudgetItem[]
}

export type CoverageAccount = {
  account_id: string
  account_name: string
  status: string
  confirmed_at: string | null
}

export type CoverageReport = {
  month: string
  month_ended: boolean
  qualified: boolean
  applicable: CoverageAccount[]
  not_applicable: { account_id: string; account_name: string; reason: string }[]
}
