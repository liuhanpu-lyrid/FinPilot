import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { invalidateFinance } from '../finance/invalidation.ts'
import { ApiError, apiRequest } from '../../services/api.ts'
import type { GoalView } from '../../types/planning.ts'
import { centsToDecimal, decimalToCents } from '../../utils/money.ts'

type GoalFormProps = {
  goal?: GoalView
  onClose: () => void
}

export function GoalForm({ goal, onClose }: GoalFormProps): ReactNode {
  const queryClient = useQueryClient()
  const [name, setName] = useState(goal?.name ?? '')
  const [target, setTarget] = useState(goal ? centsToDecimal(goal.target_cents) : '')
  const [initial, setInitial] = useState('')
  const [schedule, setSchedule] = useState<'duration' | 'deadline'>(goal ? 'deadline' : 'duration')
  const [duration, setDuration] = useState('6')
  const [deadline, setDeadline] = useState(goal?.deadline_on ?? '')
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiRequest(goal ? `/api/v1/goals/${goal.id}` : '/api/v1/goals', {
        method: goal ? 'PATCH' : 'POST',
        body: JSON.stringify(body),
      }),
    onSuccess: async () => {
      setError(null)
      await invalidateFinance(queryClient)
      onClose()
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not save the goal'),
  })

  return (
    <form
      className="mt-4 grid gap-3 rounded border border-slate-200 p-4 md:grid-cols-2"
      onSubmit={(event: FormEvent<HTMLFormElement>) => {
        event.preventDefault()
        try {
          const targetCents = decimalToCents(target || '0')
          if (targetCents <= 0) {
            setError('Enter a target greater than zero')
            return
          }
          const body: Record<string, unknown> = { name, target_cents: targetCents }
          if (goal) {
            body.deadline_on = deadline
          } else if (schedule === 'duration') {
            const months = Number(duration)
            if (!Number.isInteger(months) || months < 1 || months > 36) {
              setError('Duration must be a whole number from 1 to 36')
              return
            }
            body.duration_months = months
            body.initial_allocated_cents = initial.trim() === '' ? 0 : decimalToCents(initial)
          } else {
            body.deadline_on = deadline
            body.initial_allocated_cents = initial.trim() === '' ? 0 : decimalToCents(initial)
          }
          save.mutate(body)
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : 'Check the amounts')
        }
      }}
    >
      <h3 className="text-base font-semibold md:col-span-2">{goal ? `Edit ${goal.name}` : 'New savings goal'}</h3>
      <label className="text-sm">
        Name
        <input
          className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
          value={name}
          onChange={(event) => setName(event.target.value)}
          required
        />
      </label>
      <label className="text-sm">
        Target (HK$)
        <input
          className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
          value={target}
          onChange={(event) => setTarget(event.target.value)}
          inputMode="decimal"
          required
        />
      </label>
      {goal ? null : (
        <label className="text-sm">
          Already allocated (HK$)
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={initial}
            onChange={(event) => setInitial(event.target.value)}
            inputMode="decimal"
            placeholder="0.00"
          />
        </label>
      )}
      {goal ? (
        <label className="text-sm">
          Deadline
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            type="date"
            value={deadline}
            onChange={(event) => setDeadline(event.target.value)}
            required
          />
        </label>
      ) : (
        <fieldset className="text-sm md:col-span-2">
          <legend>Schedule</legend>
          <div className="mt-2 flex flex-wrap gap-4">
            <label>
              <input
                className="mr-2"
                type="radio"
                name="schedule"
                checked={schedule === 'duration'}
                onChange={() => setSchedule('duration')}
              />
              Duration in months
            </label>
            <label>
              <input
                className="mr-2"
                type="radio"
                name="schedule"
                checked={schedule === 'deadline'}
                onChange={() => setSchedule('deadline')}
              />
              Deadline date
            </label>
          </div>
          {schedule === 'duration' ? (
            <label className="mt-3 block">
              Months (1–36)
              <input
                className="mt-1 w-full rounded border border-slate-300 px-3 py-2 md:w-40"
                type="number"
                min={1}
                max={36}
                step={1}
                value={duration}
                onChange={(event) => setDuration(event.target.value)}
                required
              />
            </label>
          ) : (
            <label className="mt-3 block">
              Deadline
              <input
                className="mt-1 w-full rounded border border-slate-300 px-3 py-2 md:w-56"
                type="date"
                value={deadline}
                onChange={(event) => setDeadline(event.target.value)}
                required
              />
            </label>
          )}
        </fieldset>
      )}
      {error ? (
        <p className="text-sm text-danger md:col-span-2" role="alert">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2 md:col-span-2">
        <button className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60" type="submit" disabled={save.isPending}>
          {save.isPending ? 'Saving...' : 'Save goal'}
        </button>
        <button className="rounded border border-slate-300 px-4 py-2 text-sm" type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  )
}
