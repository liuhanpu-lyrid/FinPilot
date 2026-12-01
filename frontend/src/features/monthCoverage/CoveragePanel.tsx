import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useState } from 'react'

import { previousMonth } from '../dashboard/chartData.ts'
import { invalidateFinance } from '../finance/invalidation.ts'
import { ApiError, apiRequest } from '../../services/api.ts'
import type { CoverageReport, DashboardOverview } from '../../types/analytics.ts'

export function CoveragePanel(): ReactNode {
  const queryClient = useQueryClient()
  const [month, setMonth] = useState('')
  const [error, setError] = useState<string | null>(null)
  const current = useQuery({
    queryKey: ['dashboard', ''],
    queryFn: () => apiRequest<DashboardOverview>('/api/v1/dashboard/overview'),
  })
  const selected = month || (current.data ? previousMonth(current.data.month) : '')
  const coverage = useQuery({
    queryKey: ['coverage', selected],
    enabled: selected.length > 0,
    queryFn: () => apiRequest<CoverageReport>(`/api/v1/coverage?month=${selected}`),
  })
  const updateCoverage = useMutation({
    mutationFn: (input: { accountId: string; status: 'confirmed' | 'unconfirmed' }) =>
      apiRequest(`/api/v1/coverage/${input.accountId}/${selected}`, {
        method: 'PUT',
        body: JSON.stringify({ status: input.status }),
      }),
    onSuccess: async () => {
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not update coverage'),
  })

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <h2 className="text-lg font-semibold">Month coverage</h2>
      <p className="mt-2 text-sm text-slate-600">
        Confirmation is explicit. A month is complete only after every account that was open for the whole month is confirmed.
      </p>
      <label className="mt-4 block text-sm">
        Month
        <input
          className="mt-1 rounded border border-slate-300 px-3 py-2"
          type="month"
          value={selected}
          onChange={(event) => setMonth(event.target.value)}
        />
      </label>
      {coverage.isPending && selected ? <p className="mt-3">Loading coverage...</p> : null}
      {coverage.isError ? (
        <p className="mt-3 text-danger" role="alert">
          Coverage could not be loaded.
        </p>
      ) : null}
      {error ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {coverage.data ? (
        <>
          <p className="mt-3 text-sm">
            {coverage.data.qualified ? 'This month is confirmed for every applicable account.' : 'This month is not fully confirmed.'}
            {coverage.data.month_ended ? '' : ' The month has not ended, so it cannot be confirmed.'}
          </p>
          {coverage.data.applicable.length === 0 ? (
            <p className="mt-3 text-sm text-slate-600">No account was open for this entire month.</p>
          ) : null}
          <ul className="mt-3 divide-y divide-slate-200">
            {coverage.data.applicable.map((account) => (
              <li key={account.account_id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <span>
                  {account.account_name} · {account.status}
                </span>
                <button
                  className="rounded border border-slate-300 px-3 py-1 disabled:opacity-60"
                  type="button"
                  disabled={!coverage.data?.month_ended || updateCoverage.isPending}
                  onClick={() =>
                    updateCoverage.mutate({
                      accountId: account.account_id,
                      status: account.status === 'confirmed' ? 'unconfirmed' : 'confirmed',
                    })
                  }
                >
                  {account.status === 'confirmed' ? 'Unconfirm' : 'Confirm'}
                </button>
              </li>
            ))}
          </ul>
          {coverage.data.not_applicable.length > 0 ? (
            <ul className="mt-3 space-y-1 text-sm text-slate-600">
              {coverage.data.not_applicable.map((account) => (
                <li key={account.account_id}>
                  {account.account_name} is not applicable ({account.reason === 'opens_during_month' ? 'opened during the month' : 'not open yet'}).
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : null}
    </section>
  )
}
