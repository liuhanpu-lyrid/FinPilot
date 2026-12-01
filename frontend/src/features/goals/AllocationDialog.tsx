import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { invalidateFinance } from '../finance/invalidation.ts'
import { ApiError, apiRequest } from '../../services/api.ts'
import { formatHkd, decimalToCents } from '../../utils/money.ts'
import { fetchGoal, goalDetailKey } from './goals.ts'

type AllocationDialogProps = {
  goalId: string
  goalName: string
  onClose: () => void
}

export function AllocationDialog({ goalId, goalName, onClose }: AllocationDialogProps): ReactNode {
  const queryClient = useQueryClient()
  const [amount, setAmount] = useState('')
  const [allocatedOn, setAllocatedOn] = useState('')
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)
  const detail = useQuery({
    queryKey: goalDetailKey(goalId),
    queryFn: () => fetchGoal(goalId),
  })
  const save = useMutation({
    mutationFn: (body: { delta_cents: number; allocated_on: string; note: string | null }) =>
      apiRequest(`/api/v1/goals/${goalId}/allocations`, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: async () => {
      setAmount('')
      setNote('')
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not save the allocation'),
  })

  return (
    <div className="mt-4 rounded border border-slate-200 p-4">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-base font-semibold">Allocation history · {goalName}</h3>
        <button className="text-sm underline" type="button" onClick={onClose}>
          Close
        </button>
      </div>
      <p className="mt-1 text-sm text-slate-600">A reservation changes the goal only. It does not post a transaction.</p>
      {detail.isPending ? <p className="mt-3">Loading history...</p> : null}
      {detail.isError ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          Allocation history could not be loaded.
        </p>
      ) : null}
      {detail.data ? (
        <ul className="mt-3 divide-y divide-slate-200 text-sm">
          {detail.data.allocations.map((entry) => (
            <li key={entry.id ?? 'initial'} className="py-2">
              <p>
                {entry.allocated_on} · {entry.source} · {formatHkd(entry.delta_cents)}
              </p>
              {entry.note ? <p className="text-slate-600">{entry.note}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
      <form
        className="mt-4 grid gap-3 md:grid-cols-3"
        onSubmit={(event: FormEvent<HTMLFormElement>) => {
          event.preventDefault()
          try {
            save.mutate({
              delta_cents: decimalToCents(amount),
              allocated_on: allocatedOn,
              note: note.trim() === '' ? null : note,
            })
          } catch (reason) {
            setError(reason instanceof Error ? reason.message : 'Enter a valid amount')
          }
        }}
      >
        <label className="text-sm">
          Adjustment (HK$)
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={amount}
            onChange={(event) => setAmount(event.target.value)}
            inputMode="decimal"
            required
          />
        </label>
        <label className="text-sm">
          Date
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            type="date"
            value={allocatedOn}
            onChange={(event) => setAllocatedOn(event.target.value)}
            required
          />
        </label>
        <label className="text-sm">
          Note
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={note}
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
        <button
          className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60 md:col-span-3"
          type="submit"
          disabled={save.isPending}
        >
          {save.isPending ? 'Saving...' : 'Save allocation'}
        </button>
      </form>
      {error ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  )
}
