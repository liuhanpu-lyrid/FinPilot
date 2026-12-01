import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { FormEvent, ReactNode } from 'react'
import { useState } from 'react'

import { ApiError, apiRequest } from '../../services/api.ts'
import type { AccountList, CategoryList } from '../../types/ledger.ts'
import type { CommitSummary, ImportBatch } from '../../types/imports.ts'
import { formatHkd } from '../../utils/money.ts'
import { commitBlockers } from './eligibility.ts'
import {
  IMPORT_MAPPING_FIELDS,
  categoryPatch,
  formatCommitSummary,
  previewPageBounds,
  requiredMappingMissing,
  suggestColumnMapping,
} from './mapping.ts'

type Step = 'upload' | 'map' | 'review' | 'result'

export function ImportWizard(): ReactNode {
  const queryClient = useQueryClient()
  const accounts = useQuery({
    queryKey: ['accounts'],
    queryFn: () => apiRequest<AccountList>('/api/v1/accounts'),
  })
  const categories = useQuery({
    queryKey: ['categories'],
    queryFn: () => apiRequest<CategoryList>('/api/v1/categories'),
  })
  const [open, setOpen] = useState(false)
  const [step, setStep] = useState<Step>('upload')
  const [accountId, setAccountId] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [headers, setHeaders] = useState<string[]>([])
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [batch, setBatch] = useState<ImportBatch | null>(null)
  const [summary, setSummary] = useState<CommitSummary | null>(null)
  const [error, setError] = useState<string | null>(null)

  function reset(message?: string): void {
    setStep('upload')
    setFile(null)
    setHeaders([])
    setMapping({})
    setBatch(null)
    setSummary(null)
    setError(message ?? null)
  }

  const inspect = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('Choose a CSV file')
      const body = new FormData()
      body.set('file', file)
      return apiRequest<{ headers: string[] }>('/api/v1/imports/inspect', { method: 'POST', body })
    },
    onSuccess: (result) => {
      setHeaders(result.headers)
      setMapping(suggestColumnMapping(result.headers))
      setStep('map')
      setError(null)
    },
    onError: (reason: unknown) => setError(reason instanceof Error ? reason.message : 'Could not inspect the file'),
  })

  const preview = useMutation({
    mutationFn: async () => {
      if (!file || !accountId) throw new Error('Choose an account and a file')
      const body = new FormData()
      body.set('file', file)
      body.set('account_id', accountId)
      for (const [field] of IMPORT_MAPPING_FIELDS) {
        if (mapping[field]) body.set(field, mapping[field])
      }
      if (batch && batch.status === 'preview') body.set('cancel_batch_id', batch.id)
      return apiRequest<ImportBatch>('/api/v1/imports/preview', { method: 'POST', body })
    },
    onSuccess: (result) => {
      setBatch(result)
      setStep('review')
      setError(null)
    },
    onError: (reason: unknown) => setError(reason instanceof Error ? reason.message : 'Could not preview the file'),
  })

  const loadPage = useMutation({
    mutationFn: (nextPage: number) =>
      apiRequest<ImportBatch>(`/api/v1/imports/${batch?.id}?page=${nextPage}&page_size=${batch?.page_size ?? 20}`),
    onSuccess: (result) => setBatch(result),
  })

  const patchRow = useMutation({
    mutationFn: async (input: { rowId: string; body: Record<string, unknown> }) => {
      if (!batch) throw new Error('No preview is open')
      await apiRequest(`/api/v1/imports/${batch.id}/rows/${input.rowId}`, {
        method: 'PATCH',
        body: JSON.stringify(input.body),
      })
      return apiRequest<ImportBatch>(`/api/v1/imports/${batch.id}?page=${batch.page}&page_size=${batch.page_size}`)
    },
    onSuccess: (result) => setBatch(result),
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Could not update the row'),
  })

  const revalidate = useMutation({
    mutationFn: async () => {
      if (!batch) throw new Error('No preview is open')
      await apiRequest(`/api/v1/imports/${batch.id}/revalidate`, { method: 'POST' })
      return apiRequest<ImportBatch>(`/api/v1/imports/${batch.id}?page=${batch.page}&page_size=${batch.page_size}`)
    },
    onSuccess: (result) => {
      setBatch(result)
      setError(null)
    },
  })

  const commit = useMutation({
    mutationFn: () =>
      apiRequest<CommitSummary>(`/api/v1/imports/${batch?.id}/commit`, {
        method: 'POST',
        body: JSON.stringify({ confirm: true }),
      }),
    onSuccess: async (result) => {
      setSummary(result)
      setStep('result')
      setError(null)
      await queryClient.invalidateQueries({ queryKey: ['transactions'] })
      await queryClient.invalidateQueries({ queryKey: ['accounts'] })
    },
    onError: (reason: unknown) => setError(reason instanceof ApiError ? reason.message : 'Commit failed'),
  })

  if (!open) {
    return (
      <button className="rounded border border-teal px-4 py-2 text-sm font-semibold text-teal" type="button" onClick={() => setOpen(true)}>
        Import CSV
      </button>
    )
  }

  const blockers = batch ? commitBlockers(batch) : []

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Import CSV</h2>
        <button className="text-sm underline" type="button" onClick={() => { setOpen(false); reset() }}>
          Close
        </button>
      </div>
      <p className="mt-2 text-sm text-slate-600">
        Suspected transfers are not posted from a CSV. Exclude them and record the pair with Add transfer. Invalid rows stay excluded and do not block valid rows.
      </p>
      {error ? <p className="mt-3 text-sm text-danger" role="alert">{error}</p> : null}

      {step === 'upload' ? (
        <form
          className="mt-4 grid gap-3 md:grid-cols-2"
          onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            inspect.mutate()
          }}
        >
          <label className="text-sm">
            Account
            <select className="mt-1 w-full rounded border border-slate-300 px-3 py-2" value={accountId} onChange={(event) => setAccountId(event.target.value)} required>
              <option value="">Select</option>
              {accounts.data?.accounts.filter((account) => account.is_active).map((account) => (
                <option key={account.id} value={account.id}>{account.name}</option>
              ))}
            </select>
          </label>
          <label className="text-sm">
            CSV file
            <input
              className="mt-1 w-full"
              type="file"
              accept=".csv,text/csv"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              required
            />
          </label>
          <button className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white md:col-span-2 disabled:opacity-60" type="submit" disabled={inspect.isPending}>
            {inspect.isPending ? 'Checking file...' : 'Inspect headers'}
          </button>
        </form>
      ) : null}

      {step === 'map' ? (
        <form
          className="mt-4 grid gap-3 md:grid-cols-2"
          onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            if (requiredMappingMissing(mapping).length > 0) {
              setError('Map the date, description, and amount columns before preview.')
              return
            }
            preview.mutate()
          }}
        >
          {IMPORT_MAPPING_FIELDS.map(([field, label]) => (
            <label key={field} className="text-sm">
              {label}
              <select
                className="mt-1 w-full rounded border border-slate-300 px-3 py-2"
                value={mapping[field] ?? ''}
                onChange={(event) => setMapping((current) => ({ ...current, [field]: event.target.value }))}
                required={field === 'date_column' || field === 'description_column' || field === 'amount_column'}
              >
                <option value="">Not mapped</option>
                {headers.map((header) => <option key={header} value={header}>{header}</option>)}
              </select>
            </label>
          ))}
          <button className="rounded bg-teal px-4 py-2 text-sm font-semibold text-white md:col-span-2 disabled:opacity-60" type="submit" disabled={preview.isPending}>
            {preview.isPending ? 'Building preview...' : 'Preview rows'}
          </button>
        </form>
      ) : null}

      {step === 'review' && batch ? (
        <div className="mt-4 space-y-3">
          <p className="text-sm">
            {batch.total_rows} rows, {batch.included_rows} included, {batch.invalid_rows} invalid, {batch.excluded_rows} excluded.
            {batch.reupload_warning ? ' This file hash was uploaded for the account before.' : ''}
          </p>
          {blockers.length > 0 ? <p className="text-sm text-warning">{blockers.join('; ')}. These counts cover the whole batch.</p> : null}
          <div className="flex gap-2">
            <button className="rounded border px-3 py-1 text-sm" type="button" onClick={() => revalidate.mutate()}>Revalidate</button>
            <button
              className="rounded bg-teal px-3 py-1 text-sm font-semibold text-white disabled:opacity-60"
              type="button"
              disabled={!batch.commit_eligible || commit.isPending}
              onClick={() => commit.mutate()}
            >
              {commit.isPending ? 'Committing...' : 'Commit import'}
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b text-slate-500">
                  <th className="py-2 pr-3">Row</th>
                  <th className="py-2 pr-3">Date</th>
                  <th className="py-2 pr-3">Description</th>
                  <th className="py-2 pr-3">Amount</th>
                  <th className="py-2 pr-3">State</th>
                  <th className="py-2">Decision</th>
                </tr>
              </thead>
              <tbody>
                {batch.rows.map((row) => (
                  <tr key={row.id} className="border-b border-slate-100">
                    <td className="py-2 pr-3">{row.row_no}</td>
                    <td className="py-2 pr-3">{row.parsed_date ?? 'Invalid'}</td>
                    <td className="py-2 pr-3">{row.parsed_description}</td>
                    <td className="py-2 pr-3">{row.parsed_amount_cents === null ? 'Invalid' : formatHkd(row.parsed_amount_cents)}</td>
                    <td className="py-2 pr-3">{row.review_state} {row.error_codes.join(', ')}</td>
                    <td className="py-2">
                      {row.review_state === 'possible_duplicate' ? (
                        <span className="flex gap-2">
                          <button type="button" className="underline" onClick={() => patchRow.mutate({ rowId: row.id, body: { duplicate_decision: 'include' } })}>Include</button>
                          <button type="button" className="underline" onClick={() => patchRow.mutate({ rowId: row.id, body: { duplicate_decision: 'exclude' } })}>Exclude</button>
                        </span>
                      ) : null}
                      {row.review_state === 'needs_confirmation' ? (
                        <span className="flex gap-2">
                          <button type="button" className="underline" onClick={() => patchRow.mutate({ rowId: row.id, body: { chosen_kind: 'income' } })}>Treat as income</button>
                          <button type="button" className="underline" onClick={() => patchRow.mutate({ rowId: row.id, body: { included: false } })}>Exclude</button>
                        </span>
                      ) : null}
                      {row.review_state === 'ready' ? (
                        <button type="button" className="underline" onClick={() => patchRow.mutate({ rowId: row.id, body: { included: !row.included } })}>
                          {row.included ? 'Exclude' : 'Include'}
                        </button>
                      ) : null}
                      {row.review_state === 'error' ? <span>Excluded</span> : null}
                      {(row.chosen_kind ?? row.suggested_kind) === 'refund' ? (
                        <span className="mt-1 block text-slate-500">Uses the original expense category</span>
                      ) : (
                        <select
                          className="mt-1 block rounded border px-2 py-1"
                          value={row.chosen_category_id ?? row.suggested_category_id ?? ''}
                          onChange={(event) => patchRow.mutate({ rowId: row.id, body: categoryPatch(event.target.value) })}
                        >
                          <option value="">Category</option>
                          {categories.data?.items.map((category) => (
                            <option key={category.id} value={category.id}>{category.name} ({category.direction})</option>
                          ))}
                        </select>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex gap-3 text-sm">
            <button className="rounded border px-3 py-1 disabled:opacity-50" type="button" disabled={!previewPageBounds(batch.page, batch.page_size, batch.row_total).canPrevious} onClick={() => loadPage.mutate(batch.page - 1)}>Previous</button>
            <span>Page {batch.page}</span>
            <button className="rounded border px-3 py-1 disabled:opacity-50" type="button" disabled={!previewPageBounds(batch.page, batch.page_size, batch.row_total).canNext} onClick={() => loadPage.mutate(batch.page + 1)}>Next</button>
          </div>
        </div>
      ) : null}

      {step === 'result' && summary ? (
        <div className="mt-4 text-sm">
          <p>{formatCommitSummary(summary)}</p>
          <button className="mt-3 underline" type="button" onClick={() => reset()}>Import another file</button>
        </div>
      ) : null}
    </section>
  )
}
