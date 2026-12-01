import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

import { grossExpenseSlices, nextMonthStart, usageLabel } from '../features/dashboard/chartData.ts'
import { stateLabel } from '../features/goals/display.ts'
import { apiRequest } from '../services/api.ts'
import type { DashboardOverview, TrendReport } from '../types/analytics.ts'
import { formatHkd } from '../utils/money.ts'

const CHART_COLORS = ['#0f766e', '#0f2744', '#b45309', '#1d4ed8', '#7c3aed', '#be123c', '#0369a1', '#3f6212']

export function DashboardPage(): ReactNode {
  const [month, setMonth] = useState('')
  const overview = useQuery({
    queryKey: ['dashboard', month],
    queryFn: () => apiRequest<DashboardOverview>(`/api/v1/dashboard/overview${month ? `?month=${month}` : ''}`),
  })
  const selectedMonth = month || overview.data?.month || ''
  const trends = useQuery({
    queryKey: ['analytics', 'trends', selectedMonth],
    enabled: selectedMonth.length > 0,
    queryFn: () => apiRequest<TrendReport>(`/api/v1/analytics/trends?months=6&end_month=${selectedMonth}`),
  })
  const slices = grossExpenseSlices(overview.data?.spending_by_category ?? []).map((category) => ({
    name: category.name,
    value: category.gross_expense_cents,
  }))

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="text-2xl font-semibold">Dashboard</h1>
            <p className="mt-1 text-sm text-slate-600">Figures come from the ledger. The balance is current, not the selected month.</p>
          </div>
          <label className="text-sm">
            Month
            <input
              className="mt-1 block rounded border border-slate-300 px-3 py-2"
              type="month"
              value={selectedMonth}
              onChange={(event) => setMonth(event.target.value)}
            />
          </label>
        </div>
        {overview.isPending ? <p className="mt-4">Loading dashboard...</p> : null}
        {overview.isError ? (
          <p className="mt-4 text-danger" role="alert">
            Dashboard could not be loaded.
          </p>
        ) : null}
        {overview.data ? (
          <>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <Metric label="Income" value={formatHkd(overview.data.income_cents)} />
              <Metric label="Gross expense" value={formatHkd(overview.data.gross_expense_cents)} />
              <Metric label="Refunds" value={formatHkd(overview.data.refunds_cents)} />
              <Metric label="Signed net expense" value={formatHkd(overview.data.net_expense_cents)} />
              <Metric label="Surplus" value={formatHkd(overview.data.surplus_cents)} />
              <Metric
                label={`Current balance as of ${overview.data.balance_as_of}`}
                value={formatHkd(overview.data.tracked_balance_cents)}
              />
            </div>
            <p className="mt-3 text-sm text-slate-600">
              {overview.data.month_partial ? `${overview.data.month} is still in progress. ` : ''}
              {overview.data.coverage.qualified
                ? 'Every applicable account has confirmed this month.'
                : `${overview.data.coverage.unconfirmed_count} of ${overview.data.coverage.applicable_count} applicable accounts still need confirmation.`}
            </p>
          </>
        ) : null}
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border border-slate-200 bg-white p-6">
          <h2 className="text-lg font-semibold">Gross expense by category</h2>
          {slices.length === 0 ? <p className="mt-3 text-sm text-slate-600">No gross expense in this month.</p> : null}
          {slices.length > 0 ? (
            <div className="mt-3 h-64">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie data={slices} dataKey="value" nameKey="name" innerRadius={48} outerRadius={80}>
                    {slices.map((slice, index) => (
                      <Cell key={slice.name} fill={CHART_COLORS[index % CHART_COLORS.length]} />
                    ))}
                  </Pie>
                  <Tooltip formatter={(value) => formatHkd(Number(value))} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          ) : null}
          {overview.data && overview.data.spending_by_category.length > 0 ? (
            <ul className="mt-3 space-y-2 text-sm">
              {overview.data.spending_by_category.map((category) => (
                <li key={category.category_id} className="flex flex-wrap items-center justify-between gap-2">
                  <Link
                    className="underline"
                    to={`/transactions?category_id=${category.category_id}&start_date=${overview.data.month}-01&end_date=${nextMonthStart(overview.data.month)}`}
                  >
                    {category.name}
                  </Link>
                  <span>
                    Gross {formatHkd(category.gross_expense_cents)} · Refunds {formatHkd(category.refunds_cents)} · Net{' '}
                    {formatHkd(category.net_expense_cents)}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </div>
        <div className="rounded-lg border border-slate-200 bg-white p-6">
          <h2 className="text-lg font-semibold">Six-month trend</h2>
          {trends.isPending ? <p className="mt-3">Loading trends...</p> : null}
          {trends.isError ? (
            <p className="mt-3 text-danger" role="alert">
              Trends could not be loaded.
            </p>
          ) : null}
          {trends.data && trends.data.items.every((item) => item.income_cents === 0 && item.gross_expense_cents === 0) ? (
            <p className="mt-3 text-sm text-slate-600">No posted income or gross expense in this range.</p>
          ) : null}
          {trends.data && trends.data.items.some((item) => item.income_cents !== 0 || item.gross_expense_cents !== 0) ? (
            <div className="mt-3 h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={trends.data.items}>
                  <XAxis dataKey="month" />
                  <YAxis tickFormatter={(value: number) => formatHkd(value)} width={90} />
                  <Tooltip formatter={(value) => formatHkd(Number(value))} />
                  <Bar dataKey="income_cents" name="Income" fill="#0f766e" />
                  <Bar dataKey="gross_expense_cents" name="Gross expense" fill="#0f2744" />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : null}
          {trends.data ? (
            <ul className="mt-3 space-y-1 text-sm text-slate-600">
              {trends.data.items.map((item) => (
                <li key={item.month}>
                  {item.month}
                  {item.partial ? ' partial' : ''}: signed net {formatHkd(item.net_expense_cents)}, surplus {formatHkd(item.surplus_cents)}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-lg font-semibold">Budget alerts</h2>
        {overview.data && overview.data.budget_alerts.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">No budget is at the warning threshold this month.</p>
        ) : null}
        {overview.data && overview.data.budget_alerts.length > 0 ? (
          <ul className="mt-3 space-y-2 text-sm">
            {overview.data.budget_alerts.map((alert) => (
              <li key={alert.category_id}>
                <Link className="underline" to="/budgets">
                  {alert.category_name}
                </Link>{' '}
                {alert.status} · {usageLabel(alert.usage_percent)} · spent {formatHkd(alert.spent_cents)} of {formatHkd(alert.limit_cents)}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-lg font-semibold">Savings goals</h2>
        {overview.data && overview.data.active_goals.length === 0 ? (
          <p className="mt-3 text-sm text-slate-600">No savings goals yet.</p>
        ) : null}
        {overview.data && overview.data.active_goals.length > 0 ? (
          <ul className="mt-3 space-y-2 text-sm">
            {overview.data.active_goals.map((goal) => (
              <li key={goal.id}>
                <Link className="underline" to="/budgets">
                  {goal.name}
                </Link>{' '}
                · Status: {stateLabel(goal.state)} · {usageLabel(goal.completion_percent)} · remaining {formatHkd(goal.remaining_cents)}
                {goal.required_per_month_cents === null
                  ? ' · No monthly requirement'
                  : ` · ${formatHkd(goal.required_per_month_cents)} per month`}
              </li>
            ))}
          </ul>
        ) : null}
      </section>
    </div>
  )
}

function Metric({ label, value }: { label: string; value: string }): ReactNode {
  return (
    <div className="rounded border border-slate-200 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-lg font-semibold">{value}</p>
    </div>
  )
}
