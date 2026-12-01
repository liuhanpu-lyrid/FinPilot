import { useMutation, useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useEffect, useRef, useState } from 'react'

import { ApiError, apiRequest } from '../../services/api.ts'
import type { Category, CategoryList } from '../../types/ledger.ts'
import type { SimulationResult } from '../../types/planning.ts'
import { decimalToCents, formatHkd } from '../../utils/money.ts'
import { confidenceLabel, feasibilityLabel, moneyOrUnavailable, warningLabel } from './display.ts'
import { fetchGoals, goalsKey, simulateSavings } from './goals.ts'

export function SavingsSimulator(): ReactNode {
  const goals = useQuery({
    queryKey: goalsKey(false),
    queryFn: () => fetchGoals(false),
  })
  const categories = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest<CategoryList>('/api/v1/categories?direction=expense'),
  })
  const [target, setTarget] = useState('20000.00')
  const [allocated, setAllocated] = useState('0.00')
  const [duration, setDuration] = useState('6')
  const [income, setIncome] = useState('0.00')
  const [categoryId, setCategoryId] = useState('')
  const [reduction, setReduction] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<SimulationResult | null>(null)
  const seen = useRef(goals.dataUpdatedAt)
  useEffect(() => {
    if (seen.current !== goals.dataUpdatedAt) {
      seen.current = goals.dataUpdatedAt
      setResult(null)
    }
  }, [goals.dataUpdatedAt])
  const run = useMutation({
    mutationFn: simulateSavings,
    onSuccess: (next) => {
      setError(null)
      setResult(next)
    },
    onError: (reason: unknown) => {
      setResult(null)
      setError(reason instanceof ApiError ? reason.message : 'The simulation could not be run')
    },
  })

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <h2 className="text-lg font-semibold">What-if savings simulator</h2>
      <p className="mt-2 text-sm text-slate-600">
        This compares the historical baseline with an adjusted scenario. Running it does not save a goal or change the ledger.
      </p>
      <form
        className="mt-4 grid gap-3 md:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault()
          try {
            const months = Number(duration)
            if (!Number.isInteger(months) || months < 1 || months > 36) {
              setError('Duration must be a whole number from 1 to 36')
              return
            }
            if (reduction.trim() !== '' && categoryId === '') {
              setError('Choose an expense category for the reduction')
              return
            }
            const reductions: Record<string, number> = {}
            if (categoryId !== '' && reduction.trim() !== '') {
              const reductionCents = decimalToCents(reduction)
              if (reductionCents <= 0) {
                setError('Enter a positive expense reduction or leave it blank')
                return
              }
              reductions[categoryId] = reductionCents
            }
            run.mutate({
              target_cents: decimalToCents(target),
              already_allocated_cents: decimalToCents(allocated),
              duration_months: months,
              monthly_income_adjustment_cents: decimalToCents(income),
              monthly_expense_reductions_cents: reductions,
            })
          } catch (reason) {
            setError(reason instanceof Error ? reason.message : 'Check the amounts')
          }
        }}
      >
        <MoneyField label="Target (HK$)" value={target} onChange={setTarget} />
        <MoneyField label="Already allocated (HK$)" value={allocated} onChange={setAllocated} />
        <label className="text-sm">
          Duration (months)
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            type="number"
            min={1}
            max={36}
            step={1}
            value={duration}
            onChange={(event) => setDuration(event.target.value)}
            required
          />
        </label>
        <MoneyField label="Monthly income adjustment (HK$)" value={income} onChange={setIncome} />
        <label className="text-sm">
          Expense category
          <select
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={categoryId}
            onChange={(event) => setCategoryId(event.target.value)}
          >
            <option value="">No category reduction</option>
            {categories.data?.items
              .filter((category: Category) => category.direction === 'expense')
              .map((category) => (
                <option key={category.id} value={category.id}>
                  {category.name}
                </option>
              ))}
          </select>
        </label>
        <MoneyField label="Monthly expense reduction (HK$)" value={reduction} onChange={setReduction} required={false} />
        <button
          className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60 md:col-span-2"
          type="submit"
          disabled={run.isPending}
        >
          {run.isPending ? 'Calculating...' : 'Run simulation (nothing is saved)'}
        </button>
      </form>
      {error ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {result ? <SimulationComparison result={result} /> : null}
    </section>
  )
}

function MoneyField({
  label,
  value,
  onChange,
  required = true,
}: {
  label: string
  value: string
  onChange: (value: string) => void
  required?: boolean
}): ReactNode {
  return (
    <label className="text-sm">
      {label}
      <input
        className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        inputMode="decimal"
        required={required}
      />
    </label>
  )
}

function SimulationComparison({ result }: { result: SimulationResult }): ReactNode {
  return (
    <div className="mt-4">
      <p className="text-sm">
        {confidenceLabel(result.confidence, result.status)} · {result.sample_size} eligible month
        {result.sample_size === 1 ? '' : 's'}
        {result.data_period ? ` · ${result.data_period.start_month} to ${result.data_period.end_month}` : ''}
      </p>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <div className="rounded border border-slate-200 p-3 text-sm">
          <h3 className="font-semibold">Baseline</h3>
          <p className="mt-2">Historical capacity {moneyOrUnavailable(result.historical_capacity_cents)}</p>
          <p>Mean income {moneyOrUnavailable(result.mean_income_cents)}</p>
        </div>
        <div className="rounded border border-slate-200 p-3 text-sm">
          <h3 className="font-semibold">Adjusted scenario</h3>
          <p className="mt-2">Adjusted capacity {moneyOrUnavailable(result.adjusted_capacity_cents)}</p>
          <p>Required per month {formatHkd(result.required_per_month_cents)}</p>
          <p>Monthly gap {moneyOrUnavailable(result.monthly_gap_cents)}</p>
          <p>Estimated total savings {moneyOrUnavailable(result.estimated_total_savings_cents)}</p>
          <p>{feasibilityLabel(result.feasible)}</p>
          {result.target_met ? <p>The allocated amount already covers the target.</p> : null}
        </div>
      </div>
      {result.category_baselines.some((item) => item.reduction_cap_cents > 0) ? (
        <ul className="mt-3 text-sm text-slate-600">
          {result.category_baselines
            .filter((item) => item.reduction_cap_cents > 0)
            .map((item) => (
              <li key={item.category_id}>
                {item.category_name} reduction cap {formatHkd(item.reduction_cap_cents)}
              </li>
            ))}
        </ul>
      ) : null}
      {result.warnings.length > 0 ? (
        <ul className="mt-3 space-y-1 text-sm">
          {result.warnings.map((warning) => (
            <li key={warning}>{warningLabel(warning)}</li>
          ))}
        </ul>
      ) : null}
      <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-600">
        {result.assumptions.map((assumption) => (
          <li key={assumption}>{assumption}</li>
        ))}
      </ul>
    </div>
  )
}
