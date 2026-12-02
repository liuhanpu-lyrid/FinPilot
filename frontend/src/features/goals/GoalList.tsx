import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useState } from 'react'

import { ConfirmDialog } from '../../components/ui/ConfirmDialog.tsx'
import { invalidateFinance } from '../finance/invalidation.ts'
import { ApiError, apiRequest } from '../../services/api.ts'
import { formatHkd } from '../../utils/money.ts'
import { usageLabel } from '../dashboard/chartData.ts'
import { AllocationDialog } from './AllocationDialog.tsx'
import { feasibilityLabel, progressWidth, stateLabel } from './display.ts'
import { GoalForm } from './GoalForm.tsx'
import { fetchGoals, goalsKey } from './goals.ts'
import { PortfolioSummary } from './PortfolioSummary.tsx'
import type { GoalView } from '../../types/planning.ts'

export function GoalList(): ReactNode {
  const queryClient = useQueryClient()
  const [includeArchived, setIncludeArchived] = useState(false)
  const [creating, setCreating] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [allocationId, setAllocationId] = useState<string | null>(null)
  const [pendingStatus, setPendingStatus] = useState<{ id: string; status: 'archived' | 'active'; name: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const goals = useQuery({
    queryKey: goalsKey(includeArchived),
    queryFn: () => fetchGoals(includeArchived),
  })
  const portfolio = useQuery({
    queryKey: goalsKey(false),
    queryFn: () => fetchGoals(false),
  })
  const archive = useMutation({
    mutationFn: (input: { id: string; status: 'archived' | 'active' }) =>
      apiRequest(`/api/v1/goals/${input.id}`, { method: 'PATCH', body: JSON.stringify({ status: input.status }) }),
    onSuccess: async () => {
      setError(null)
      await invalidateFinance(queryClient)
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not update the goal'),
  })
  const editing = goals.data?.goals.find((goal) => goal.id === editingId)
  const allocating = goals.data?.goals.find((goal) => goal.id === allocationId)

  const pendingVerb = pendingStatus?.status === 'archived' ? 'Archive' : 'Reopen'

  return (
    <section className="space-y-6">
      {pendingStatus ? (
        <ConfirmDialog
          title={`${pendingVerb} goal`}
          message={`${pendingVerb} ${pendingStatus.name}?`}
          confirmLabel={pendingVerb}
          onCancel={() => setPendingStatus(null)}
          onConfirm={() => {
            const next = pendingStatus
            setPendingStatus(null)
            archive.mutate({ id: next.id, status: next.status })
          }}
        />
      ) : null}
      {portfolio.data ? <PortfolioSummary portfolio={portfolio.data.portfolio} /> : null}
      {portfolio.isPending ? <p>Loading savings capacity...</p> : null}
      {portfolio.isError ? (
        <p className="text-danger" role="alert">
          Savings capacity could not be loaded.
        </p>
      ) : null}
      <div className="rounded-lg border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Savings goals</h2>
          <button className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white" type="button" onClick={() => setCreating(true)}>
            New goal
          </button>
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeArchived} onChange={(event) => setIncludeArchived(event.target.checked)} />
          Show archived goals
        </label>
        {creating ? <GoalForm onClose={() => setCreating(false)} /> : null}
        {editing ? <GoalForm goal={editing} onClose={() => setEditingId(null)} /> : null}
        {error ? (
          <p className="mt-3 text-sm text-danger" role="alert">
            {error}
          </p>
        ) : null}
        {goals.isPending ? <p className="mt-4">Loading goals...</p> : null}
        {goals.isError ? (
          <p className="mt-4 text-danger" role="alert">
            Savings goals could not be loaded.
          </p>
        ) : null}
        {goals.data && goals.data.goals.length === 0 ? (
          <p className="mt-4 text-sm text-slate-600">No savings goals yet.</p>
        ) : null}
        <div className="mt-4 grid gap-4 lg:grid-cols-2">
          {goals.data?.goals.map((goal) => (
            <GoalCard
              key={goal.id}
              goal={goal}
              onEdit={() => {
                setCreating(false)
                setEditingId(goal.id)
              }}
              onAllocate={() => setAllocationId(goal.id)}
              onStatus={(status) => setPendingStatus({ id: goal.id, status, name: goal.name })}
            />
          ))}
        </div>
        {allocating ? (
          <AllocationDialog goalId={allocating.id} goalName={allocating.name} onClose={() => setAllocationId(null)} />
        ) : null}
      </div>
    </section>
  )
}

function GoalCard({
  goal,
  onEdit,
  onAllocate,
  onStatus,
}: {
  goal: GoalView
  onEdit: () => void
  onAllocate: () => void
  onStatus: (status: 'archived' | 'active') => void
}): ReactNode {
  const width = progressWidth(goal.completion_percent)
  return (
    <article className="rounded border border-slate-200 p-4">
      <div className="flex items-start justify-between gap-3">
        <h3 className="font-semibold">{goal.name}</h3>
        <p className={goal.state === 'overdue' ? 'text-sm font-semibold text-danger' : 'text-sm font-semibold'}>
          Status: {stateLabel(goal.state)}
        </p>
      </div>
      <p className="mt-1 text-sm text-slate-600">
        Deadline {goal.deadline_on} · {goal.remaining_months} month{goal.remaining_months === 1 ? '' : 's'} remaining
      </p>
      <div className="mt-3 h-2 rounded bg-slate-100" role="presentation">
        <div className="h-2 rounded bg-teal" style={{ width: `${width}%` }} />
      </div>
      <p className="mt-2 text-sm">{usageLabel(goal.completion_percent)} allocated</p>
      <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
        <div>
          <dt className="text-slate-500">Target</dt>
          <dd>{formatHkd(goal.target_cents)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Allocated</dt>
          <dd>{formatHkd(goal.allocated_cents)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Remaining</dt>
          <dd>{formatHkd(goal.remaining_cents)}</dd>
        </div>
        <div>
          <dt className="text-slate-500">Required per month</dt>
          <dd>{goal.required_per_month_cents === null ? 'No monthly requirement' : formatHkd(goal.required_per_month_cents)}</dd>
        </div>
      </dl>
      {goal.feasible_alone !== null ? <p className="mt-2 text-sm">{feasibilityLabel(goal.feasible_alone)}</p> : null}
      <div className="mt-3 flex flex-wrap gap-2">
        <button className="rounded border border-slate-300 px-3 py-1 text-sm" type="button" onClick={onEdit}>
          Edit
        </button>
        {goal.state === 'archived' ? null : (
          <button className="rounded border border-slate-300 px-3 py-1 text-sm" type="button" onClick={onAllocate}>
            Allocate
          </button>
        )}
        {goal.state === 'archived' ? (
          <button className="rounded border border-slate-300 px-3 py-1 text-sm" type="button" onClick={() => onStatus('active')}>
            Reopen
          </button>
        ) : (
          <button className="rounded border border-slate-300 px-3 py-1 text-sm" type="button" onClick={() => onStatus('archived')}>
            Archive
          </button>
        )}
      </div>
    </article>
  )
}
