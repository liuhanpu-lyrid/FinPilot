import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { ConfirmDialog } from '../../components/ui/ConfirmDialog.tsx'
import { ApiError, apiRequest } from '../../services/api.ts'
import type { MerchantRule } from '../../types/imports.ts'
import type { Category } from '../../types/ledger.ts'
import { validateRuleForm } from './ruleForm.ts'

export function MerchantRules({ categories }: { categories: Category[] }): ReactNode {
  const queryClient = useQueryClient()
  const rules = useQuery({
    queryKey: ['merchant-rules'],
    queryFn: () => apiRequest<MerchantRule[]>('/api/v1/merchant-rules'),
  })
  const [pattern, setPattern] = useState('')
  const [categoryId, setCategoryId] = useState('')
  const [priority, setPriority] = useState('0')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [pendingRuleId, setPendingRuleId] = useState<string | null>(null)
  const [editPattern, setEditPattern] = useState('')
  const [editCategoryId, setEditCategoryId] = useState('')
  const [editPriority, setEditPriority] = useState('0')
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function refreshRules(): Promise<void> {
    await queryClient.invalidateQueries({ queryKey: ['merchant-rules'] })
  }

  const createRule = useMutation({
    mutationFn: (body: { merchant_pattern: string; category_id: string; priority: number }) =>
      apiRequest('/api/v1/merchant-rules', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: async () => {
      setPattern('')
      setMessage('Rule saved.')
      setError(null)
      await refreshRules()
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not save the rule')
    },
  })

  const updateRule = useMutation({
    mutationFn: (input: { id: string; body: Record<string, unknown> }) =>
      apiRequest(`/api/v1/merchant-rules/${input.id}`, { method: 'PATCH', body: JSON.stringify(input.body) }),
    onSuccess: async () => {
      setEditingId(null)
      setMessage('Rule updated.')
      setError(null)
      await refreshRules()
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not update the rule')
    },
  })

  const removeRule = useMutation({
    mutationFn: (id: string) => apiRequest(`/api/v1/merchant-rules/${id}`, { method: 'DELETE' }),
    onSuccess: async () => {
      setEditingId(null)
      setMessage('Rule deleted. Existing manual classifications were not changed.')
      setError(null)
      await refreshRules()
    },
    onError: (reason: unknown) => {
      setMessage(null)
      setError(reason instanceof ApiError ? reason.message : 'Could not delete the rule')
    },
  })

  function submitCreate(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    try {
      createRule.mutate(validateRuleForm({ merchant_pattern: pattern, category_id: categoryId, priority }))
    } catch (reason) {
      setMessage(null)
      setError(reason instanceof Error ? reason.message : 'Could not save the rule')
    }
  }

  function submitEdit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault()
    if (!editingId) return
    try {
      const values = validateRuleForm({
        merchant_pattern: editPattern,
        category_id: editCategoryId,
        priority: editPriority,
      })
      updateRule.mutate({ id: editingId, body: values })
    } catch (reason) {
      setMessage(null)
      setError(reason instanceof Error ? reason.message : 'Could not update the rule')
    }
  }

  function beginEdit(rule: MerchantRule): void {
    setEditingId(rule.id)
    setEditPattern(rule.merchant_pattern)
    setEditCategoryId(rule.category_id)
    setEditPriority(String(rule.priority))
    setError(null)
  }

  const pendingRule = rules.data?.find((rule) => rule.id === pendingRuleId)

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      {pendingRule ? (
        <ConfirmDialog
          title="Delete merchant rule"
          message={`Delete merchant rule "${pendingRule.merchant_pattern}"? Existing classifications stay unchanged.`}
          confirmLabel="Delete"
          onCancel={() => setPendingRuleId(null)}
          onConfirm={() => {
            const id = pendingRule.id
            setPendingRuleId(null)
            removeRule.mutate(id)
          }}
        />
      ) : null}
      <h2 className="text-lg font-semibold">Merchant rules</h2>
      <p className="mt-2 text-sm text-slate-600">
        User rules override built-in keywords. Manual categories are never overwritten.
      </p>
      <form className="mt-4 grid gap-3 md:grid-cols-4" onSubmit={submitCreate}>
        <label className="text-sm">
          Keyword
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={pattern}
            onChange={(event) => setPattern(event.target.value)}
            maxLength={120}
            required
          />
        </label>
        <label className="text-sm md:col-span-2">
          Category
          <select
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={categoryId}
            onChange={(event) => setCategoryId(event.target.value)}
            required
          >
            <option value="">Select</option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name} ({category.direction})
              </option>
            ))}
          </select>
        </label>
        <label className="text-sm">
          Priority
          <input
            className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
            value={priority}
            onChange={(event) => setPriority(event.target.value)}
            inputMode="numeric"
            required
          />
        </label>
        <button
          className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white md:col-span-4 disabled:opacity-60"
          type="submit"
          disabled={createRule.isPending}
        >
          {createRule.isPending ? 'Saving...' : 'Add rule'}
        </button>
      </form>
      {message ? <p className="mt-3 text-sm text-teal">{message}</p> : null}
      {error ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
      {rules.isPending ? <p className="mt-3">Loading rules...</p> : null}
      {rules.isError ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          Merchant rules could not be loaded.
        </p>
      ) : null}
      {rules.data && rules.data.length === 0 ? (
        <p className="mt-3 text-sm text-slate-600">No user rules yet. Built-in keywords still apply.</p>
      ) : null}
      {rules.data && rules.data.length > 0 ? (
        <ul className="mt-3 divide-y divide-slate-200">
          {rules.data.map((rule) => {
            const category = categories.find((item) => item.id === rule.category_id)
            return (
              <li key={rule.id} className="py-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="font-medium">
                      {rule.merchant_pattern} · priority {rule.priority} · {rule.is_active ? 'active' : 'inactive'}
                    </p>
                    <p className="text-slate-600">
                      {category ? `${category.name} (${category.direction})` : rule.category_id}
                    </p>
                  </div>
                  <div className="flex gap-2">
                    <button className="rounded border border-slate-300 px-3 py-1" type="button" onClick={() => beginEdit(rule)}>
                      Edit
                    </button>
                    <button
                      className="rounded border border-slate-300 px-3 py-1 disabled:opacity-60"
                      type="button"
                      disabled={updateRule.isPending}
                      onClick={() => updateRule.mutate({ id: rule.id, body: { is_active: !rule.is_active } })}
                    >
                      {rule.is_active ? 'Disable' : 'Enable'}
                    </button>
                    <button
                      className="rounded border border-danger px-3 py-1 text-danger disabled:opacity-60"
                      type="button"
                      disabled={removeRule.isPending}
                      onClick={() => setPendingRuleId(rule.id)}
                    >
                      Delete
                    </button>
                  </div>
                </div>
                {editingId === rule.id ? (
                  <form className="mt-3 grid gap-3 md:grid-cols-4" onSubmit={submitEdit}>
                    <label className="text-sm">
                      Keyword
                      <input
                        className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
                        value={editPattern}
                        onChange={(event) => setEditPattern(event.target.value)}
                        maxLength={120}
                        required
                      />
                    </label>
                    <label className="text-sm md:col-span-2">
                      Category
                      <select
                        className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
                        value={editCategoryId}
                        onChange={(event) => setEditCategoryId(event.target.value)}
                        required
                      >
                        <option value="">Select</option>
                        {categories.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.name} ({item.direction})
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="text-sm">
                      Priority
                      <input
                        className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
                        value={editPriority}
                        onChange={(event) => setEditPriority(event.target.value)}
                        inputMode="numeric"
                        required
                      />
                    </label>
                    <div className="flex gap-2 md:col-span-4">
                      <button
                        className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
                        type="submit"
                        disabled={updateRule.isPending}
                      >
                        {updateRule.isPending ? 'Saving...' : 'Save rule'}
                      </button>
                      <button className="rounded border border-slate-300 px-4 py-2 text-sm" type="button" onClick={() => setEditingId(null)}>
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : null}
              </li>
            )
          })}
        </ul>
      ) : null}
    </section>
  )
}
