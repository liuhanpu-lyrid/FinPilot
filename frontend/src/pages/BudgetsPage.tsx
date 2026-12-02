import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { ConfirmDialog } from '../components/ui/ConfirmDialog.tsx'
import { ForecastPanel } from '../features/goals/ForecastPanel.tsx'
import { GoalList } from '../features/goals/GoalList.tsx'
import { SavingsSimulator } from '../features/goals/SavingsSimulator.tsx'
import { invalidateFinance } from '../features/finance/invalidation.ts'
import { usageLabel } from '../features/dashboard/chartData.ts'
import { ApiError, apiRequest } from '../services/api.ts'
import type { BudgetList } from '../types/analytics.ts'
import type { CategoryList } from '../types/ledger.ts'
import { decimalToCents, formatHkd } from '../utils/money.ts'

export function BudgetsPage(): ReactNode {
  const queryClient = useQueryClient()
  const [month, setMonth] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [limit, setLimit] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pendingCategoryId, setPendingCategoryId] = useState<string | null>(null)
  const categories = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest<CategoryList>('/api/v1/categories?direction=expense'),
  })
  const budgets = useQuery({
    queryKey: ['budgets', month],
    enabled: month.length > 0,
    queryFn: () => apiRequest<BudgetList>(`/api/v1/budgets?month=${month}`),
  })
  const saveBudget = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/budgets/${month}/${categoryId}`, {
        method: 'PUT',
        body: JSON.stringify({ limit_cents: decimalToCents(limit) }),
      }),
    onSuccess: async () => {
      setLimit('')
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not save the budget'),
  })
  const removeBudget = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/budgets/${month}/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not delete the budget'),
  })

  const pendingBudget = budgets.data?.items.find((item) => item.category_id === pendingCategoryId)

  return (
    <div className="space-y-6">
      {pendingBudget ? (
        <ConfirmDialog
          title="Delete budget"
          message={`Delete the ${pendingBudget.category_name} budget for ${pendingBudget.month}?`}
          confirmLabel="Delete"
          onCancel={() => setPendingCategoryId(null)}
          onConfirm={() => {
            const id = pendingBudget.category_id
            setPendingCategoryId(null)
            removeBudget.mutate(id)
          }}
        />
      ) : null}
      <section className="rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-2xl font-semibold">Budgets</h1>
        <p className="mt-2 text-sm text-slate-600">
          Spent amounts use non-negative category net expense. Savings allocations are reservations and do not change this ledger.
        </p>
        <form
          className="mt-4 grid gap-3 md:grid-cols-3"
          onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            try {
              decimalToCents(limit)
            } catch (reason) {
              setError(reason instanceof Error ? reason.message : 'Invalid limit')
              return
            }
            saveBudget.mutate()
          }}
        >
          <label className="text-sm">
            Month
            <input
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              type="month"
              value={month}
              onChange={(event) => setMonth(event.target.value)}
              required
            />
          </label>
          <label className="text-sm">
            Expense category
            <select
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={categoryId}
              onChange={(event) => setCategoryId(event.target.value)}
              required
            >
              <option value="">Select</option>
              {categories.data?.items
                .filter((category) => category.direction === 'expense')
                .map((category) => (
                  <option key={category.id} value={category.id}>
                    {category.name}
                  </option>
                ))}
            </select>
          </label>
          <label className="text-sm">
            Limit (HK$)
            <input
              className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
              value={limit}
              onChange={(event) => setLimit(event.target.value)}
              inputMode="decimal"
              required
            />
          </label>
          <button
            className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white md:col-span-3 disabled:opacity-60"
            type="submit"
            disabled={saveBudget.isPending || month.length === 0}
          >
            {saveBudget.isPending ? 'Saving...' : 'Save budget'}
          </button>
        </form>
        {error ? (
          <p className="mt-3 text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        {budgets.isPending && month ? <p className="mt-4">Loading budgets...</p> : null}
        {budgets.isError ? (
          <p className="mt-4 text-danger" role="alert">
            Budgets could not be loaded.
          </p>
        ) : null}
        {budgets.data && budgets.data.items.length === 0 ? (
          <p className="mt-4 text-sm text-slate-600">No budgets for this month.</p>
        ) : null}
        {budgets.data && budgets.data.items.length > 0 ? (
          <ul className="mt-4 divide-y divide-slate-200">
            {budgets.data.items.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <p className="font-medium">
                    {item.category_name} · {item.status} · {usageLabel(item.usage_percent)}
                  </p>
                  <p className="text-slate-600">
                    Spent {formatHkd(item.spent_cents)} of {formatHkd(item.limit_cents)} · remaining {formatHkd(item.remaining_cents)}
                  </p>
                </div>
                <button
                  className="rounded border border-danger px-3 py-1 text-danger"
                  type="button"
                  onClick={() => setPendingCategoryId(item.category_id)}
                >
                  Delete
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </section>
      <GoalList />
      <SavingsSimulator />
      <ForecastPanel />
    </div>
  )
}
